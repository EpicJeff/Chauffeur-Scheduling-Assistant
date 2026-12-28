"""Check real Argyle replies, capture them read-only, and compare finished runs.

Run from chauffeur/. Credentials and results must live outside this repository.
An existing --out/index.json with --compare selects offline comparison only;
otherwise the asks run first, followed by comparison. Exit 1 means a failed ask
or capture, 2 means invalid arguments/setup. No live service is started here.
"""
import argparse
from contextlib import contextmanager, ExitStack
from datetime import datetime
import getpass
import html
import json
from pathlib import Path
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

APP = Path(__file__).resolve().parents[1]
REPO = APP.parent
sys.path.insert(0, str(APP))
from services.app_cards import CARD_IDS

ASK_FILE = Path(__file__).with_name('argyle_live_asks.json')
DEFAULT_BASE = 'http://192.168.68.121:8000/'
EXPECT_KEYS = {'card_kind', 'card', 'parts', 'device_action', 'skipped_any', 'no_card', 'params', 'audio',
               'reply_not', 'reply_max', 'card_not', 'empty_ok', 'agree', 'tool', 'action'}
WAIVED_CARD_KEYS = {'card_kind', 'card', 'params', 'parts', 'agree'}
SAFE_ID = re.compile(r'^[a-z0-9][a-z0-9_-]*$')
CARD_EMPTY = ('All caught up', 'Nothing scheduled', 'Nothing else scheduled', 'nothing on', 'nothing else on')
CARD_UNSETTLED = {
    'Loading family day…', 'Loading your day…', 'Loading family week…', 'Loading your week…',
    'Loading drives…', 'Loading chores…', 'Could not load family day.', 'Could not load your day.',
    'Could not load these days.', 'Could not load this day.', 'Could not load chores.',
}
REPLY_EMPTY = re.compile(
    r"\b(?:all caught up|nothing (?:else )?(?:(?:is |to be )?scheduled|planned|on|to do)|"
    r"(?:no|zero|isn't any|aren't any|don't have any) (?:chores|events|appointments|activities|plans|drives|tasks)|"
    r"(?:don't have|isn't|aren't) anything (?:scheduled|planned|on)|"
    r"(?:schedule|calendar|day|week) is (?:clear|empty))\b", re.I)
REPLY_ITEMS = re.compile(
    r"\b(?:[1-9]\d*|one|two|three|four|five|six|seven|eight|nine|ten)\s+"
    r"(?:chores?|events?|appointments?|activities|activity|plans?|drives?|tasks?)\b|"
    r"(?:^|[.!?]\s+)(?:today,?\s+)?(?:you(?:'ve| have)|we(?:'ve| have)|there (?:is|are)|there's)\s+"
    r"(?!(?:nothing|no|zero|a clear|an empty)\b)\w|"
    r"(?:^|\n)\s*(?:[-*•]|\d+\.)\s+\S", re.I)
CLOCK = re.compile(r'(?<![\w:])(?:(\d{1,2})(?::([0-5]\d))?\s*([ap])\.?m\.?|'
                   r'([01]?\d|2[0-3]):([0-5]\d)|(noon|midnight))(?![\w:])', re.I)


def outside_repo(value):
    path = Path(value).expanduser().resolve()
    if path == REPO or REPO in path.parents:
        raise ValueError('Token and output paths must be outside the repository.')
    return path


def clean_base(value):
    parts = urlsplit(value)
    if (parts.scheme not in ('http', 'https') or not parts.netloc or
            parts.username or parts.password or parts.query or parts.fragment):
        raise ValueError('Base must be an HTTP(S) app URL without credentials, query or fragment.')
    origin = urlsplit(normalized_origin(value))
    return urlunsplit((origin.scheme, origin.netloc, parts.path.rstrip('/') + '/', '', ''))


def normalized_origin(value):
    parts = urlsplit(value)
    scheme, host, port = parts.scheme.lower(), parts.hostname.lower(), parts.port
    if ':' in host:  # IPv6 hosts need brackets in an origin.
        host = '[' + host + ']'
    if port is not None and (scheme, port) not in (('http', 80), ('https', 443)):
        host += ':' + str(port)
    return scheme + '://' + host


def validate_asks(rows):
    seen = set()
    if not isinstance(rows, list) or not rows:
        raise ValueError('Ask file must be a nonempty list.')
    for row in rows:
        if not isinstance(row, dict) or not {'id', 'ask', 'expect'} <= set(row) or set(row) - {'id', 'ask', 'expect', 'voice'}:
            raise ValueError('Each ask needs id, ask and expect.')
        if 'voice' in row and type(row['voice']) is not bool:
            raise ValueError('voice must be a boolean.')
        identifier, ask, expect = row['id'], row['ask'], row['expect']
        if not isinstance(identifier, str) or not SAFE_ID.fullmatch(identifier) or identifier in seen:
            raise ValueError('Ask ids must be unique safe filenames.')
        seen.add(identifier)
        if not isinstance(ask, str) or not 1 <= len(ask.strip()) <= 2000:
            raise ValueError('Ask text must contain 1 to 2000 characters.')
        if not isinstance(expect, dict) or set(expect) - EXPECT_KEYS:
            raise ValueError('Unknown expectation key.')
        if 'card_kind' in expect and expect['card_kind'] not in ('app_card', 'built_card'):
            raise ValueError('Invalid card_kind.')
        for key in ('card', 'device_action'):
            if key in expect and not isinstance(expect[key], str):
                raise ValueError(f'{key} must be a string.')
        for key in ('parts', 'skipped_any'):
            if key in expect and (not isinstance(expect[key], list) or not expect[key] or
                    any(not isinstance(x, str) or not x for x in expect[key])):
                raise ValueError(f'{key} must be a nonempty list of strings.')
        for key in ('reply_not', 'empty_ok'):
            if key in expect and (not isinstance(expect[key], list) or not expect[key] or
                    any(not isinstance(phrase, str) or not phrase.strip() for phrase in expect[key])):
                raise ValueError(f'{key} must be a nonempty list of phrases.')
        if 'reply_max' in expect and (type(expect['reply_max']) is not int or expect['reply_max'] < 1):
            raise ValueError('reply_max must be a positive integer.')
        if 'card_not' in expect and expect['card_not'] not in CARD_IDS:
            raise ValueError('card_not must name an app card.')
        if 'agree' in expect and expect['agree'] is not True:
            raise ValueError('agree must be true.')
        if 'no_card' in expect and expect['no_card'] is not True:
            raise ValueError('no_card must be true.')
        if 'audio' in expect and expect['audio'] is not True:
            raise ValueError('audio must be true.')
        if 'params' in expect and not isinstance(expect['params'], dict):
            raise ValueError('params must be an object (a subset of the card params; null means absent).')
    return rows


def load_asks():
    return validate_asks(json.loads(ASK_FILE.read_text(encoding='utf-8')))


def names(rows):
    return sorted({r['name'] for r in rows or [] if isinstance(r, dict) and isinstance(r.get('name'), str)})


def summarize(payload):
    reply = payload.get('reply') or {}
    card = reply.get('card') or {}
    action = reply.get('device_action') or {}
    params = card.get('params', {})
    if not isinstance(params, dict):
        raise TypeError('Invalid card params')
    return {'card_kind': card.get('kind'), 'card': card.get('card'),
            'params': params,
            'parts': sorted({p['type'] for p in card.get('parts', [])
                             if isinstance(p, dict) and isinstance(p.get('type'), str)}),
            'device_action': action.get('kind'), 'skipped': names(payload.get('skipped')),
            'tools': names(payload.get('tools'))}


def contains_phrase(text, phrase):
    def normalized(value):
        return ' '.join(value.casefold().replace('’', "'").split())
    return bool(re.search(r'(?<!\w)' + re.escape(normalized(phrase)) + r'(?!\w)', normalized(text)))


def clock_times(text):
    times = set()
    for hour, minute, meridiem, hour24, minute24, named in CLOCK.findall(text.casefold()):
        if meridiem and 1 <= int(hour) <= 12:
            times.add((int(hour) % 12 + 12 * (meridiem == 'p'), int(minute or 0)))
        elif hour24:
            times.add((int(hour24), int(minute24)))
        elif named:
            times.add((12 if named == 'noon' else 0, 0))
    return times


def agreement_problem(reply, card_text, *, has_rows=False, partial=False):
    """Return a reason without echoing the household's text."""
    if not card_text.strip():
        return 'no drawn card text was available'
    if any(line.strip() in CARD_UNSETTLED for line in card_text.splitlines()):
        return 'card did not finish loading'
    reply = reply.replace('’', "'")
    reply_times, card_times = clock_times(reply), clock_times(card_text)
    card_lists_items = has_rows or bool(card_times)
    card_empty = not card_lists_items and any(contains_phrase(card_text, phrase) for phrase in CARD_EMPTY)
    reply_empty = bool(REPLY_EMPTY.search(reply))
    reply_lists_items = bool(reply_times or REPLY_ITEMS.search(reply))
    if reply_empty and not reply_lists_items and card_lists_items:
        return 'reply says nothing is scheduled or open, but the card lists items'
    if card_empty and reply_lists_items:
        return 'card says nothing is scheduled or open, but the reply lists items'
    if not partial and reply_times - card_times:
        return 'reply gives a clock time missing from the card'
    return None


def score(payload, expect, *, drawn_card=None, no_shots=False, notes=None):
    if not isinstance(payload, dict) or payload.get('error') or not isinstance(payload.get('reply'), dict):
        return 'error', 'Check endpoint failed or returned no reply.'
    try:
        got = summarize(payload)
    except (TypeError, AttributeError):
        return 'error', 'Check endpoint returned an invalid reply.'
    reply_text = payload['reply'].get('body') or ''
    if not isinstance(reply_text, str):
        return 'error', 'Check endpoint returned invalid reply text.'
    empty = (not payload['reply'].get('card') and not clock_times(reply_text)
             and any(contains_phrase(reply_text, phrase) for phrase in expect.get('empty_ok', [])))
    if empty and notes is not None:
        notes.append('empty day, card waived')
    failures = []
    for key, wanted in expect.items():
        if key in ('tool', 'action'):
            calls = payload.get('tools') or []
            if not any(isinstance(c, dict) and c.get('name') == expect.get('tool') and
                       (c.get('args') or c.get('arguments') or {}).get('action') == expect.get('action') for c in calls):
                failures.append(key + ': expected tool action was not called')
            continue
        if key == 'empty_ok' or (empty and key in WAIVED_CARD_KEYS):
            continue
        if key == 'agree':
            if no_shots:
                if notes is not None:
                    notes.append('agree unchecked with --no-shots')
            else:
                card = drawn_card or {}
                problem = agreement_problem(reply_text, card.get('card_text', ''),
                                            has_rows=card.get('has_rows', False), partial=card.get('partial', False))
                if problem:
                    failures.append(f'agree: {problem}')
            continue
        if key == 'reply_not':
            matched = [phrase for phrase in wanted if contains_phrase(reply_text, phrase)]
            if matched:
                failures.append(f'reply_not: forbidden phrases matched {json.dumps(matched)}')
            continue
        if key == 'reply_max':
            if len(reply_text) > wanted:
                failures.append(f'reply_max: expected at most {wanted} characters, got {len(reply_text)}')
            continue
        if key == 'card_not':
            if got['card_kind'] == 'app_card' and got['card'] == wanted:
                failures.append(f'card_not: got forbidden app card {json.dumps(wanted)}')
            continue
        if key == 'audio':
            voice = payload.get('voice') or {}
            ok = (isinstance(voice, dict) and isinstance(voice.get('audio_type'), str)
                  and voice['audio_type'].startswith('audio/')
                  and type(voice.get('audio_bytes')) is int and voice['audio_bytes'] > 0)
            if not ok:
                reason = voice.get('audio_error', 'No playable audio') if isinstance(voice, dict) else 'Invalid voice result'
                failures.append(f'audio: {reason}')
            continue
        elif key == 'parts':
            ok = set(wanted) <= set(got['parts'])
        elif key == 'skipped_any':
            ok = any(name.startswith(prefix) for name in got['skipped'] for prefix in wanted)
        elif key == 'no_card':
            ok = not wanted or not payload['reply'].get('card')
        elif key == 'params':
            ok = all((name not in got['params'] if value is None else
                      name in got['params'] and got['params'][name] == value)
                     for name, value in wanted.items())
        else:
            ok = got.get(key) == wanted
        if not ok:
            actual = bool(payload['reply'].get('card')) if key == 'no_card' else got.get(key, got['skipped'])
            failures.append(f'{key}: expected {json.dumps(wanted)}, got {json.dumps(actual)}')
    return ('fail', '\n'.join(failures)) if failures else ('pass', '')


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # Never forward a member token to a redirect target.


def request_json(base, path, body, token=None):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['X-Member-Token'] = token
    request = Request(urljoin(base, path), data=json.dumps(body).encode('utf-8'),
                      headers=headers, method='POST')
    try:
        with build_opener(NoRedirect()).open(request, timeout=180) as response:
            payload = json.load(response)
        if not isinstance(payload, dict):
            raise ValueError('Invalid response.')
        return payload
    except HTTPError as exc:
        code = exc.code
        exc.close()
        return {'error': f'HTTP {code}'}
    except (URLError, OSError, ValueError):
        # Exception messages and response bodies may contain secrets.
        return {'error': 'Request failed or response was not valid JSON.'}


def redact(value, secret):
    """Defence against a server echoing a credential into an otherwise valid reply."""
    if isinstance(value, str):
        return value.replace(secret, '[redacted]') if secret else value
    if isinstance(value, list):
        return [redact(x, secret) for x in value]
    if isinstance(value, dict):
        return {redact(k, secret): redact(v, secret) for k, v in value.items()}
    return value


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


class CaptureGate:
    """One route owns the fake DM, write guard and header-only authentication.

    Do not reuse demo.argyle_reply: it also replaces live maps with demo art.
    Query authentication generated by the deployed image helpers is removed
    before the request leaves the browser, then supplied in the header instead.
    """
    def __init__(self, base, token, sample, blocked):
        self.base, self.token, self.sample, self.blocked = base, token, sample, blocked
        self.origin = normalized_origin(base)
        self.dm_path = urlsplit(urljoin(base, 'api/channels/dm')).path
        self.messages_path = urlsplit(urljoin(base, 'api/channels/live-check-dm/messages')).path

    def __call__(self, route):
        request = route.request
        parts = urlsplit(request.url)
        live = normalized_origin(request.url) == self.origin
        if live and parts.path == self.dm_path:
            return route.fulfill(json={'id': 'live-check-dm'})
        if live and parts.path == self.messages_path:
            return route.fulfill(json=[self.sample['user'], self.sample['reply']]
                                 if request.method == 'GET' else self.sample['user'])
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            self.blocked.append({'method': request.method, 'path': redact(parts.path, self.token)})
            return route.abort()
        original_query = parse_qsl(parts.query, keep_blank_values=True)
        query = [(k, v) for k, v in original_query
                 if k.lower() not in ('member_token', 'token', 'x-member-token') and self.token not in v]
        # Preserve signatures/encoding on unrelated external image URLs.
        url = urlunsplit(parts._replace(query=urlencode(query))) if query != original_query else request.url
        if self.token in parts.path or (not live and self.token in request.url):
            return route.abort()
        headers = {k: v for k, v in request.headers.items()
                   if k.lower() not in ('x-member-token', 'authorization')}
        if live:
            headers['X-Member-Token'] = self.token
        return route.continue_(url=url, headers=headers)


class CaptureError(Exception):
    def __init__(self, stage):
        self.stage = stage
        super().__init__('Argyle home did not open for this member' if stage == 'open-home'
                         else f'Capture failed at {stage}; browser verification required.')


@contextmanager
def capture_browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome')
        try:
            yield browser
        finally:
            browser.close()


ANSWER_READY = '''s => {
    const root = document.querySelector('#pwa-home');
    if (!root || root.dataset.mode !== 'answer') return false;
    if (s.card?.kind === 'app_card') return root.dataset.activeCard === s.card.card;
    if (s.card?.kind === 'built_card') return root.dataset.activeCard === 'built_card';
    if (s.device_action) return !!root.querySelector('.pwa-phone-action');
    const body = String(s.body || '').trim();
    return !!body && [...root.querySelectorAll('.ah-beat-text, .ah-bubble-body')].some(el => {
        const text = el.textContent.trim();
        return el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden'
            && text !== 'Thinking…'
            && text !== "I can't reach Argyle right now. The chips still work."
            && (text === body || text.includes(body.slice(0, 40)));
    });
}'''


def capture(base, identity, row, payload, out, browser):
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    from tools import demo_capture as demo

    # prepare() freezes a demo household clock and installs demo credentials;
    # only its localStorage identity keys are appropriate on the live app.
    settings = {'chauffeur_member_id': identity['member_id'],
                'chauffeur_member_token': identity['token'],
                'chauffeur_member_token_for': identity['member_id'],
                'chauffeur_view': 'myday', 'chauffeur_theme': 'light'}
    sample = {'prompt': row['ask'],
              'user': {'id': 'live-check-user', 'sender_member_id': identity['member_id'], 'body': row['ask']},
              'reply': dict(payload['reply'], sender_member_id='argyle')}
    blocked = row['blocked_writes']
    stage = 'navigate'
    try:
        with browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2,
                is_mobile=True, has_touch=True, color_scheme='light', service_workers='block') as context:
            # Install before navigation/injection; fake DM writes never hit the network.
            context.route('**/*', CaptureGate(base, identity['token'], sample, blocked))
            origin = normalized_origin(base)
            context.add_init_script('''if (location.origin === ''' + json.dumps(origin) + ''') {
                const settings = ''' + json.dumps(settings) + ''';
                for (const [k, v] of Object.entries(settings)) localStorage.setItem(k, v);
            }''')
            page = context.new_page()
            page.set_default_timeout(30000)
            page.set_default_navigation_timeout(30000)
            page.goto(urljoin(base, 'app'), wait_until='domcontentloaded', timeout=demo.READY_TIMEOUT)
            stage = 'open-home'
            # /app loads its member data asynchronously. Wait for that identity
            # before opening home without changing the member's preference.
            page.wait_for_function('''() => window.PwaHome
                && typeof selectedMemberId !== 'undefined' && selectedMemberId
                && typeof membersData !== 'undefined'
                && membersData.some(m => m.id === selectedMemberId)''')
            if not page.locator('#pwa-home').is_visible():
                page.evaluate('() => window.PwaHome && window.PwaHome.open()')
            demo._wait_surface(page, 'argyle-home')
            stage = 'ask'
            demo.pull_argyle_reply(page, sample, force_reply=True)
            stage = 'wait-answer'
            page.wait_for_function(ANSWER_READY, arg=payload['reply'])
            stage = 'wait-images'
            page.wait_for_function('''() => {
                const host = document.querySelector('#pwa-home .ah-card-host');
                return (!host || host.hidden || host.children.length > 0)
                    && [...document.querySelectorAll('#pwa-home img')].every(i => i.complete);
            }''')
            stage = 'wait-card'
            try:
                page.wait_for_function('''() => !document.querySelector(
                    '#pwa-home .ah-card-host [role=status]')''', timeout=15000)
            except PlaywrightTimeoutError:
                row['warnings'].append('card still loading')
            demo._settle(page)
            if (payload['reply'].get('card') or {}).get('kind') == 'app_card':
                fallback = page.locator('#pwa-home .ah-card-host .ah-fallback-card').count() > 0
                row['got']['fallback'] = fallback
            if row['expect'].get('agree'):
                stage = 'read-card'
                host = page.locator('#pwa-home .ah-card-host')
                if host.is_visible():
                    row['got'].update(host.evaluate('''host => ({
                        card_text: host.innerText,
                        has_rows: !!host.querySelector('.ah-day-upcoming [data-kind], .ah-chore-row'),
                        partial: [...host.querySelectorAll('[data-ah-more], button.ah-day-earlier')]
                            .some(button => button.getClientRects().length > 0),
                    })'''))
            filename = row['id'] + '.png'
            stage = 'screenshot'
            page.screenshot(path=str(out / filename), full_page=False, animations='disabled')
            return filename
    except Exception:
        # Never propagate browser exception text: it can contain URLs or tokens.
        raise CaptureError(stage) from None


def write_indexes(out, rows):
    write_json(out / 'index.json', rows)
    def packed(value):
        return json.dumps(value, ensure_ascii=False)
    def md(value):
        return str(value).replace('|', '\\|').replace('\n', '<br>')
    lines = ['# Argyle live check', '', '| id / ask | expected | got | result / reason | Notes | picture |',
             '| --- | --- | --- | --- | --- | --- |']
    body = []
    for row in rows:
        picture = row['picture']
        label = row['id'] + ': ' + row['ask']
        status = row['result'] + ('\n' + row['reason'] if row['reason'] else '')
        notes = '\n'.join(row.get('warnings', []) + [
            'Blocked write: ' + write['method'] + ' ' + urlsplit(write['path']).path
            for write in row.get('blocked_writes', [])])
        lines.append('| ' + ' | '.join(md(v) for v in (label, packed(row['expect']), packed(row['got']),
            status, notes, f'![{row["id"]}]({picture})' if picture else '—')) + ' |')
        fields = [label, packed(row['expect']), packed(row['got']), status, notes]
        cells = ''.join('<td>' + html.escape(v) + '</td>' for v in fields)
        image = f'<img width="390" src="{html.escape(picture, quote=True)}" alt="{html.escape(row["id"])}">' if picture else '—'
        body.append('<tr>' + cells + '<td>' + image + '</td></tr>')
    (out / 'index.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    (out / 'index.html').write_text(html_page('Argyle live check',
        '<table><thead><tr><th>Ask</th><th>Expected</th><th>Got</th><th>Result / reason</th>'
        '<th>Notes</th><th>Picture</th></tr></thead><tbody>' + ''.join(body) + '</tbody></table>'), encoding='utf-8')


def html_page(title, body):
    return ('<!doctype html><html lang="en"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>' + html.escape(title) + '</title><style>'
            'body{font:15px system-ui;margin:24px}table{border-collapse:collapse}th,td{'
            'border:1px solid #ccc;padding:10px;vertical-align:top;white-space:pre-wrap}'
            'img{max-width:390px;height:auto}th{background:#eee}</style><h1>' +
            html.escape(title) + '</h1>' + body + '</html>')


def run_checks(base, identity, asks, out, no_shots=False):
    out = outside_repo(out)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    browser, browser_failed = None, False
    with ExitStack() as stack:
        for ask in asks:
            body = {'ask': ask['ask']}
            if ask.get('voice'):
                body['voice'] = True
            payload = redact(request_json(base, 'api/argyle/check', body, identity['token']), identity['token'])
            write_json(out / (ask['id'] + '.json'), payload)
            try:
                got = summarize(payload)
            except (TypeError, AttributeError):
                got = summarize({})
            row = dict(ask, got=got, picture=None, blocked_writes=[], warnings=[])
            capture_error = None
            if not no_shots and isinstance(payload.get('reply'), dict):
                try:
                    if browser is None:
                        if browser_failed:
                            raise CaptureError('navigate')
                        # One attempt per run, even if Chrome cannot launch.
                        browser_failed = True
                        browser = stack.enter_context(capture_browser())
                    row['picture'] = capture(base, identity, row, payload, out, browser)
                except Exception as error:
                    # Only our fixed stage labels may reach an output artifact.
                    capture_error = error if isinstance(error, CaptureError) else CaptureError('navigate')
            result, reason = score(payload, ask['expect'], drawn_card=got, no_shots=no_shots, notes=row['warnings'])
            if capture_error:
                result = 'error'
                row['capture_stage'] = capture_error.stage
                reason = '\n'.join(filter(None, [reason, str(capture_error)]))
            elif got.get('fallback') and result != 'error':
                result = 'fail'
                reason = '\n'.join(filter(None, [reason, 'card fell back to Open in the app']))
            row.update(result=result, reason=reason)
            row = redact(row, identity['token'])
            rows.append(row)
            print(f'{row["id"]}: {row["result"]}')
    write_indexes(out, rows)
    return rows


def finished_rows(folder):
    rows = json.loads((folder / 'index.json').read_text(encoding='utf-8'))
    if not isinstance(rows, list) or any(not isinstance(r, dict) or
            not isinstance(r.get('id'), str) or not SAFE_ID.fullmatch(r['id']) or
            r.get('result') not in ('pass', 'fail', 'error') for r in rows):
        raise ValueError('Comparison needs finished run index files.')
    if len({r['id'] for r in rows}) != len(rows):
        raise ValueError('Duplicate ids in run index.')
    return {r['id']: r for r in rows}


def picture_path(folder, row):
    name = row.get('picture')
    if not name:
        return None
    path = (folder / name).resolve()
    if path.parent != folder or path.suffix.lower() != '.png':
        raise ValueError('Run pictures must be PNGs directly inside their run folder.')
    return path if path.is_file() else None


def compare_runs(before, after):
    left, right = finished_rows(before), finished_rows(after)
    paired = sorted(left.keys() & right.keys())
    try:
        from PIL import Image, ImageDraw
        pillow = True
    except ImportError:
        pillow = False
    rows = []
    for identifier in paired:
        cells, paths = [], []
        for folder, data in ((before, left[identifier]), (after, right[identifier])):
            path = picture_path(folder, data)
            paths.append(path)
            label = data['result'] + ('\n' + data.get('reason', '') if data.get('reason') else '')
            # File URIs keep the HTML usable across drives and escape household paths.
            picture = f'<img width="390" src="{html.escape(path.as_uri(), quote=True)}" alt="{identifier}">' if path else 'No picture'
            cells.append('<td>' + html.escape(label) + '<br>' + picture + '</td>')
        rows.append('<tr><th>' + html.escape(identifier) + '</th>' + ''.join(cells) + '</tr>')
        if pillow and all(paths):
            with Image.open(paths[0]) as a, Image.open(paths[1]) as b:
                combined = Image.new('RGB', (a.width + b.width, max(a.height, b.height) + 40), 'white')
                combined.paste(a.convert('RGB'), (0, 40))
                combined.paste(b.convert('RGB'), (a.width, 40))
                ImageDraw.Draw(combined).text((4, 4), f'{identifier} | before: {left[identifier]["result"]} | after: {right[identifier]["result"]}', fill='black')
                combined.save(after / f'compare-{identifier}.png')
    write_json(after / 'compare.json', {'paired': paired, 'pillow': pillow})
    (after / 'compare.html').write_text(html_page('Argyle before / after',
        f'<p>Pillow: {"present" if pillow else "absent (HTML only)"}</p>'
        '<table><thead><tr><th>Ask id</th><th>Before</th><th>After</th></tr></thead><tbody>' +
        ''.join(rows) + '</tbody></table>'), encoding='utf-8')
    print(f'Compared {len(paired)} asks; Pillow {"present" if pillow else "absent (HTML only)"}.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--token-file', required=True)
    parser.add_argument('--base', help=f'App URL (token file base, or {DEFAULT_BASE})')
    parser.add_argument('--out', default='E:/repositories/Chauffeur-live-checks/' + datetime.now().strftime('%Y%m%d-%H%M'))
    parser.add_argument('--only', help='Comma-separated ask ids')
    parser.add_argument('--compare', help='Earlier finished run; existing --out means compare only')
    parser.add_argument('--no-shots', action='store_true')
    parser.add_argument('--sign-in', action='store_true')
    args = parser.parse_args(argv)
    try:
        token_file, out = outside_repo(args.token_file), outside_repo(args.out)
        if out == token_file or out in token_file.parents:
            raise ValueError('Token file must be outside the output folder.')
        before = outside_repo(args.compare) if args.compare else None
        if before == out:
            raise ValueError('Before and after folders must differ.')
        if before:
            finished_rows(before)  # Validate before any sign-in or live request.
        if (out / 'index.json').exists():
            if before:
                compare_runs(before, out)
                return 0
            raise ValueError('Output already contains a finished run; choose a new folder.')
        asks = load_asks()
        if args.only:
            selected = set(args.only.split(','))
            if selected - {r['id'] for r in asks}:
                raise ValueError('Unknown --only ask id.')
            asks = [r for r in asks if r['id'] in selected]
        if args.sign_in:
            base = clean_base(args.base or DEFAULT_BASE)
            login = request_json(base, 'api/account/login', {'email': input('Email: '), 'password': getpass.getpass('Password: ')})
            identity = {'token': login.get('token'), 'member_id': (login.get('member') or {}).get('id'), 'base': base}
            if not identity['token'] or not identity['member_id']:
                raise ValueError('Sign-in failed.')
            token_file.parent.mkdir(parents=True, exist_ok=True)
            write_json(token_file, identity)
        else:
            identity = json.loads(token_file.read_text(encoding='utf-8'))
            base = clean_base(args.base or identity.get('base') or DEFAULT_BASE)
        if not all(isinstance(identity.get(k), str) and identity[k] for k in ('token', 'member_id')):
            raise ValueError('Token file needs token and member_id.')
        rows = run_checks(base, identity, asks, out, args.no_shots)
        if before:
            compare_runs(before, out)
        return 0 if all(r['result'] == 'pass' for r in rows) else 1
    except (OSError, ValueError, TypeError, AttributeError):
        # Never print supplied paths, file contents, HTTP bodies or exception text.
        print('Invalid arguments, credentials, run files or output path; check the CLI contract.', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
