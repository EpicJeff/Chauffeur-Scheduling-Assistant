"""Guarded, bounded page reads and their sourced provenance records."""
import json
import copy
import logging
import math
import re
import time
import uuid
import threading
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
import requests
from tinydb import Query
from services import storage, net_guard, browse, budget_guard, deletion

USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
CHALLENGE_TITLES = ('just a moment', 'attention required', 'access denied', 'are you a robot',
                    'please verify you are a human', 'checking your browser', 'pardon our interruption', 'robot or human')
CHALLENGE_TEXT = ('click the button below to continue shopping', 'enter the characters you see below',
                  "sorry, we just need to make sure you're not a robot", 'to discuss automated access to amazon data',
                  'press & hold to confirm you are a human', 'please enable cookies', 'cookies are disabled')
BLOCKED_NOTE = 'That store blocks automated readers.'
UNREADABLE_NOTE = 'The page could not be read.'
TIMEOUT_NOTE = 'The page took too long to read.'
_renderer = ContextVar('page_lookup_renderer', default=None)
_render_lock = threading.Lock()
_check_reservations = Counter()


class ReadFailure(ValueError):
    """A fixed reason whose underlying read is unsafe to cache."""
    cacheable = False


class ReadControl(Exception):
    """Lifecycle signals that every page-reader fallback must pass through."""


class ImageContentError(ValueError):
    """A permanent missing, invalid, or oversized image, safe to stop offering."""


@contextmanager
def render_scope(renderer):
    """Give a batch its own render admission rule without global monkeypatching."""
    token = _renderer.set(renderer)
    try:
        yield
    finally:
        _renderer.reset(token)


def _render(url):
    with _render_lock:
        return (_renderer.get() or browse.render_page)(url)


def check_count(mission_id):
    """Legacy lookups are checks; search-only/cache rows need an explicit flag."""
    return sum(bool(r.get('check_attempted', r.get('origin') != 'search'))
               for r in for_mission(mission_id))


def reserve_checks(mission_id, count):
    with storage.db_lock:
        cap = (storage.get_settings() or {}).get('mission_cap_lookups', 30)
        cap = 30 if cap is None else max(0, int(cap))
        admitted = min(count, max(0, cap - check_count(mission_id) - _check_reservations[mission_id]))
        if admitted:
            _check_reservations[mission_id] += admitted
        return admitted


def release_checks(mission_id, count):
    if not count:
        return
    with storage.db_lock:
        _check_reservations[mission_id] -= count
        if not _check_reservations[mission_id]:
            del _check_reservations[mission_id]

def http_url(value, base=''):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        url = urljoin(base, value.strip())
        p = urlsplit(url)
        return url if p.scheme in ('http', 'https') and p.hostname and not p.username and not p.password else None
    except ValueError:
        return None

class _Page(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.meta, self.jsonld, self.text, self.titles = {}, [], [], []
        self.tag = ''; self.script = None; self.canonical = None
        self.feed(html)
    def handle_starttag(self, tag, attrs):
        a = dict(attrs); self.tag = tag
        if tag == 'meta':
            self.meta[(a.get('property') or a.get('name') or '').lower()] = a.get('content', '')
        if tag == 'link' and 'canonical' in (a.get('rel') or '').lower().split():
            self.canonical = a.get('href')
        if tag == 'script':
            self.script = [] if (a.get('type') or '').lower() == 'application/ld+json' else False
    def handle_data(self, data):
        if isinstance(self.script, list):
            self.script.append(data)
        elif self.script is None and self.tag != 'style':
            self.text.append(data)
            if self.tag == 'title': self.titles.append(data)
    def handle_endtag(self, tag):
        if tag == 'script':
            if isinstance(self.script, list):
                try: self.jsonld.append(json.loads(''.join(self.script)))
                except (ValueError, TypeError): pass
            self.script = None
        self.tag = ''

def _product(value):
    if isinstance(value, dict):
        types = value.get('@type', [])
        if 'Product' in (types if isinstance(types, list) else [types]): return value
        value = value.values()
    elif not isinstance(value, list): return None
    for child in value:
        found = _product(child)
        if found: return found
    return None

def _has_product_data(html):
    page = _Page(html)
    return bool(_product(page.jsonld)) or any(
        key in page.meta for key in ('product:price:amount', 'product:price:currency', 'og:price:amount', 'og:price:currency'))

def _usable(data):
    return (not data['title'].strip().casefold().startswith(CHALLENGE_TITLES) and
            bool(data['title'] or data['image_url'] or data['price'] is not None))

def _is_wall(data, final_url, *, has_product_data=False):
    return (data['title'].strip().casefold().startswith(CHALLENGE_TITLES) or
            _wall_url(final_url) or
            (not has_product_data and data['price'] is None and (
                any(phrase in data['excerpt'].casefold() for phrase in CHALLENGE_TEXT))))


def _wall_url(url):
    return any(segment in ('captcha', 'validatecaptcha', 'cookiefailure.do', 'blocked')
               for segment in urlsplit(url).path.casefold().split('/'))


def failure_note(error):
    """Only closed, family-facing reasons leave a page reader."""
    from services import boards_contract as C
    note = str(error)
    if isinstance(error, (requests.Timeout, TimeoutError)):
        return TIMEOUT_NOTE
    if note in (BLOCKED_NOTE, TIMEOUT_NOTE, C.NOT_THIS_ITEM, C.NOT_IN_TIME, C.CHECKS_USED, UNREADABLE_NOTE):
        return note
    logging.getLogger(__name__).warning('Page read failed', exc_info=error)
    return UNREADABLE_NOTE


def _generic_title(data, final_url):
    def normalize(value):
        return ''.join(c for c in value.casefold().strip().removeprefix('www.') if c.isalnum())
    title = normalize(data['title'])
    host = (urlsplit(final_url).hostname or '').removeprefix('www.')
    # With no og:site_name, extract's store is the host (Old Navy -> oldnavy.com).
    return bool(title) and title in (normalize(data['store']), normalize(host), normalize(host.split('.')[0]))


def extract(html: str, base_url: str) -> dict:
    from services import page_facts
    p = _Page(html); m = p.meta; product = _product(p.jsonld) or {}
    entity = next((n for n in page_facts._nodes(p.jsonld)
                   if page_facts._types(n) & (page_facts.SCHEMA_TYPES - {'Offer', 'AggregateOffer'})), {})
    clean = lambda v, n: ' '.join(str(v or '').split())[:n]
    def images(value):
        if isinstance(value, list):
            for child in value: yield from images(child)
        else:
            url = http_url(value.get('url') if isinstance(value, dict) else value, base_url)
            if url and not urlsplit(url).path.lower().endswith('.svg'): yield url
    image = next((url for value in (product.get('image'), entity.get('image'), m.get('og:image'))
                  for url in images(value)), None)
    offer = product.get('offers') or {}
    if isinstance(offer, list): offer = offer[0] if offer else {}
    if not isinstance(offer, dict): offer = {}
    price = offer.get('price', offer.get('lowPrice'))
    currency = offer.get('priceCurrency')
    if price is None:
        for prefix in ('product:price:', 'og:price:'):
            if prefix + 'amount' in m:
                price, currency = m[prefix + 'amount'], m.get(prefix + 'currency'); break
    try:
        price = float(price)
        if not math.isfinite(price) or price <= 0: price = None
    except (ValueError, TypeError, OverflowError): price = None
    currency = clean(currency, 3).upper() or None
    if not currency or not re.fullmatch('[A-Z]{3}', currency): price = currency = None
    availability = str(offer.get('availability') or '')
    return dict(canonical=http_url(p.canonical or m.get('og:url'), base_url),
                title=clean(m.get('og:title') or ''.join(p.titles) or product.get('name') or entity.get('name'), 140),
                store=clean(m.get('og:site_name') or (urlsplit(base_url).hostname or '').removeprefix('www.'), 100),
                image_url=http_url(image, base_url), price=price, currency=currency,
                available=True if availability.endswith('InStock') else False if availability.endswith('OutOfStock') else None,
                excerpt=clean(' '.join(p.text), 300))

def fetch(url, cap, *, images=False):
    """Guard before every request, stream at most cap bytes, close every response."""
    deadline = time.monotonic() + (15 if images else 20)
    def remaining():
        seconds = deadline - time.monotonic()
        if seconds <= 0:
            raise ValueError('The image took too long to read.' if images else 'The page took too long to read.')
        return seconds
    for hop in range(6):
        remaining()
        net_guard.check_public(url)
        r = requests.get(url, headers={'User-Agent': USER_AGENT}, allow_redirects=False, timeout=min(12, remaining()), stream=True)
        try:
            remaining()
            if r.status_code in (301, 302, 303, 307, 308):
                if hop == 5: raise ValueError('The page redirected too many times.')
                url = urljoin(url, r.headers.get('Location', ''))
                continue
            if r.status_code != 200: return url, r.status_code, b''
            if images and not r.headers.get('Content-Type', '').lower().startswith('image/'):
                raise ImageContentError('That page did not return an image.')
            body = bytearray()
            for chunk in r.iter_content(chunk_size=65536):
                remaining()
                body.extend(chunk)
                if len(body) > cap:
                    raise (ImageContentError if images else ValueError)('That page is too large.')
            remaining()
            return url, r.status_code, bytes(body)
        finally:
            r.close()

def get(lookup_id):
    with storage.db_lock:
        record = storage.lookups_table.get(Query().id == lookup_id)
        if record is not None: record.pop('_page_check', None)
        return record

def for_mission(mission_id):
    with storage.db_lock:
        records = list(storage.lookups_table.search(Query().mission_id == mission_id))
        for record in records: record.pop('_page_check', None)
        return records

def delete_for_mission(mission_id, keep_ids):
    with storage.db_lock:
        storage.page_checks_table.remove(Query().mission_id == mission_id)
        return len(storage.lookups_table.remove((Query().mission_id == mission_id) & ~Query().id.one_of(list(keep_ids))))


def cacheable(payload):
    return bool(payload.get('cacheable', True) and payload.get('at') and (payload.get('note') == BLOCKED_NOTE or
                (payload.get('final_url') and not payload.get('note') and 'data' in payload)))


def cached_pages(mission_id):
    """Read-only cache snapshot; legacy embedded checks migrate at final commit."""
    from services.find_search import norm_url
    cached, cutoff = {}, time.time() - 86400
    with storage.db_lock:
        records = storage.lookups_table.search(Query().mission_id == mission_id)
        pages = storage.page_checks_table.search(Query().mission_id == mission_id)
    entries = [(r.get('_page_check') or {}, [norm_url(u) for u in (r.get('url'), r.get('final_url')) if u], r.get('fetched_at') or 0)
               for r in records]
    entries.extend((p['payload'], p['urls'], p['payload'].get('at') or 0) for p in pages)
    for payload, urls, at in sorted(entries, key=lambda e: e[2]):
        if at <= cutoff or not cacheable(payload): continue
        payload = copy.deepcopy(payload)
        if 'text' in payload: payload['text'] = payload['text'][:12000]
        for url in urls:
            if url: cached[url] = payload
    return cached


def cache_page(mission_id, urls, payload):
    """Caller holds the same lifecycle fence/transaction as lookup persistence."""
    from services.find_search import norm_url
    if not cacheable(payload): return
    payload = copy.deepcopy(payload)
    if 'text' in payload: payload['text'] = payload['text'][:12000]
    aliases = {norm_url(u) for u in urls if u}
    if payload.get('final_url'): aliases.add(norm_url(payload['final_url']))
    rows = storage.page_checks_table.search(Query().mission_id == mission_id)
    for row in rows:
        if aliases.intersection(row['urls']):
            aliases.update(row['urls'])
    storage.page_checks_table.remove(lambda p: p.get('mission_id') == mission_id and (
        aliases.intersection(p['urls']) or (p['payload'].get('at') or 0) <= time.time() - 86400))
    storage.page_checks_table.insert(dict(mission_id=mission_id, urls=sorted(aliases), payload=payload))
    def strip_legacy(record): record.pop('_page_check', None)
    storage.lookups_table.update(strip_legacy, lambda r: r.get('mission_id') == mission_id and any(
        norm_url(r.get(key) or '') in aliases for key in ('url', 'final_url')))

def page_text(html):
    from services.web import html_to_text
    return html_to_text(html)


def read_page(url: str, *, chromium: bool = True) -> tuple[str, str]:
    """Read an ordinary page; short app shells may need a guarded render."""
    from services import page_facts
    final, status, body = fetch(url, 2 * 1024 * 1024)
    if _wall_url(final): raise ValueError(BLOCKED_NOTE)
    html = body.decode('utf-8', errors='replace')
    data = extract(html, final)
    has_product_data = _has_product_data(html)
    raw_wall = _is_wall(data, final, has_product_data=has_product_data)
    generic = not has_product_data and _generic_title(data, final)
    short_shell = len(page_text(html)) < 1000 and not (page_facts.has_typed_data(html) or has_product_data)
    if raw_wall or status in (401, 403, 429) or (status == 200 and short_shell):
        # With rendering deliberately disabled, the plain wall is final evidence.
        if not chromium and raw_wall:
            raise ValueError(BLOCKED_NOTE)
        rendered_wall = rendered_rejected = False
        try:
            if not chromium: raise ValueError('The page could not be read.')
            rendered = _render(final)
            if not rendered:
                # render_page also returns None for swallowed transport/timeouts.
                # A refusal can be stated, but that ambiguous failure must retry.
                if status in (401, 403, 429): raise ReadFailure(BLOCKED_NOTE)
                raise ValueError(UNREADABLE_NOTE)
            rendered_url, rendered_html = rendered
            net_guard.check_public(rendered_url)
            if len(rendered_html.encode('utf-8')) > 2 * 1024 * 1024: raise ValueError('That page is too large.')
            candidate = extract(rendered_html, rendered_url)
            product_data = _has_product_data(rendered_html)
            typed_data = page_facts.has_typed_data(rendered_html)
            rendered_wall = _is_wall(candidate, rendered_url, has_product_data=product_data)
            readable = _usable(candidate) or len(page_text(rendered_html)) >= 1000
            if rendered_wall or not readable or (not raw_wall and status != 200 and not (
                    (typed_data and candidate['title']) or product_data or
                    (candidate['title'] and (candidate['image_url'] or candidate['price'] is not None)) or
                    len(page_text(rendered_html)) >= 1000)):
                rendered_rejected = True
                raise ValueError('The page could not be read.')
            better = raw_wall or (generic and candidate['title'] != data['title']) or (product_data and not has_product_data) or (
                (not data['title'] or candidate['title'] == data['title']) and (
                    (data['price'] is None and candidate['price'] is not None) or
                    (not data['image_url'] and bool(candidate['image_url'])) or
                    len(page_text(rendered_html)) > len(page_text(html))))
            if status != 200 or better:
                final, html, data, has_product_data = rendered_url, rendered_html, candidate, product_data
        except (budget_guard.BudgetExhausted, deletion.Cancelled, ReadControl):
            raise
        except Exception as error:
            if raw_wall or status in (401, 403, 429):
                if rendered_rejected: raise ValueError(BLOCKED_NOTE) from error
                # A raw challenge alone cannot prove Chromium would be blocked.
                # Failed/nonrun renders keep the reason but must retry later.
                raise ReadFailure(BLOCKED_NOTE) from error
            if rendered_wall and (generic or not _usable(data)): raise ValueError(BLOCKED_NOTE)
            if status != 200: raise
            if generic and short_shell and data['price'] is None and not data['image_url']:
                raise ValueError('That page shows no product.')
    elif status != 200:
        raise ValueError('The page could not be read.')
    if _is_wall(data, final, has_product_data=has_product_data): raise ValueError(BLOCKED_NOTE)
    if not _usable(data) and len(page_text(html)) < 1000: raise ValueError('The page could not be read.')
    return final, html


def look_up_page(url: str, mission_id: str, facts: list[str] | None = None) -> dict:
    from services import page_facts
    if facts is not None and (not isinstance(facts, list) or
            len(facts) > 6 or
            any(not isinstance(f, str) or not f.strip() for f in facts) or
            any(not f['key'] for f in page_facts.normalize(facts))):
        return {'status': 'error', 'note': 'Give 0 to 6 requested facts, each named using letters or numbers.'}
    cap = (storage.get_settings() or {}).get('mission_cap_lookups', 30)
    cap = 30 if cap is None else int(cap)
    reserved = reserve_checks(mission_id, 1)
    if not reserved:
        return {'status': 'error', 'note': f'This mission has used its {cap} page look-ups.'}
    try:
        final, html = read_page(url)
        data = extract(html, final)
        values = page_facts.structured(html, final)
        price, currency = page_facts.structured_price(html, final)
        if price is not None or values.get('price', '').startswith('Free'):
            data.update(price=price, currency=currency)
        wanted = page_facts.normalize(facts) if facts else page_facts.normalize(list(values))
        text = page_text(html)[:12000]
        generic = page_facts.generic(text, [f for f in wanted if f['key'] not in values], page_facts.default_call) if facts else {}
        if data['price'] is None and 'price' in generic:
            amount, code = page_facts.parse_price(generic['price']['value'], quote=generic['price']['quote'])
            if amount is not None: data.update(price=amount, currency=code)
        sourced = []
        for fact in wanted:
            key = fact['key']
            value = values.get(key, generic.get(key, {}).get('value'))
            if value is None: continue
            item = dict(key=key, label=fact['label'], value=value, source='page', url=final)
            if key in generic: item['quote'] = generic[key]['quote']
            sourced.append(item)
        record = {k: data[k] for k in ('title', 'store', 'image_url', 'price', 'currency', 'available')}
        record.update(id='lk_' + uuid.uuid4().hex[:10], mission_id=mission_id, url=url,
                      final_url=final, fetched_at=time.time(), origin='page', checked='page', check_attempted=True,
                      check_note=None, price_source='page' if data['price'] is not None else None,
                      facts=sourced, requested=[f['key'] for f in wanted],
                      requested_labels={f['key']: f['label'] for f in wanted},
                      missing=[f['key'] for f in wanted if not any(v['key'] == f['key'] for v in sourced)], find_id=None)
        payload = dict(final_url=final, data=data, text=text, values=values, generic=generic,
                       price=data['price'], currency=data['currency'], at=record['fetched_at'])
        with storage.db_lock, storage.db.transaction():
            deletion.check()
            storage.lookups_table.insert(record)
            cache_page(mission_id, [url, final], payload)
        compact = {k: record[k] for k in ('title', 'store', 'price', 'currency', 'available')}
        compact.update(lookup=record['id'], excerpt=data['excerpt'],
                       missing=[name for name, absent in (('price', record['price'] is None),
                                                         ('image', not record['image_url'])) if absent])
        return {'status': 'ok', 'lookup': compact}
    except (budget_guard.BudgetExhausted, deletion.Cancelled):
        raise
    except Exception as exc:
        # This is planner-facing advice, never a lookup record's check_note.
        return {'status': 'error', 'note': str(exc)[:250] or UNREADABLE_NOTE}
    finally:
        release_checks(mission_id, reserved)
