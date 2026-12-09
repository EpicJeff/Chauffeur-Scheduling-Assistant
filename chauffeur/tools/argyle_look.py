"""Render demo eval replies on Argyle home and score their compact look.

Run from chauffeur/: python tools/argyle_look.py --eval <eval.json> --out <folder>
--key-file <file> [--no-map]. --stub fixes scores at 4; it still renders shots.
The render subprocess uses demo_capture's isolation, seed and quiet local app.
Only the parent reads the key and calls vision; the key never enters the demo DB,
worker environment, arguments, screenshots or reports.
"""
import argparse
import base64
from datetime import datetime
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_MODEL = 'gemini-3.8-flash'  # services/model_pools.py flash / vision pool
SCORE_KEYS = ('leads_with_answer', 'uses_media', 'no_wall_of_text',
              'action_visible', 'nothing_clipped', 'overall')
# Verbatim excerpt from docs/design/argyle-cards-fit.md, design-owned parts rule 4.
RUBRIC = '''"A look critic in the loop. The eval renders every answer's compact card at
390x844, screenshots it, and a vision model scores it against a short rubric
(leads with the answer, uses the image or map that exists, no wall of text,
action visible, nothing clipped)."

Judge the compact answer on Argyle home, including the ask field and visible
actions. Score each item from 1 (fails) to 5 (excellent): leads_with_answer,
uses_media, no_wall_of_text, action_visible, nothing_clipped, and overall.
Use 4 as passing. When no image fits, media is not required. In no-map mode,
the drawn pin-and-line placeholder counts as appropriate media. Do not reward
an opened full card or a greeting in place of the asked answer.
Return JSON only with those six integer scores and a short string note.
'''


def parse_scores(raw):
    """Never retain a raw model response (it may echo request material)."""
    try:
        text = raw.strip()
        if text.startswith('```'):
            text = re.sub(r'^```(?:json)?\s*', '', text, flags=re.I)
            text = re.sub(r'\s*```$', '', text)
        data = json.loads(text)
        if not isinstance(data, dict) or not isinstance(data.get('note'), str):
            raise ValueError()
        if any(type(data.get(k)) is not int or not 1 <= data[k] <= 5 for k in SCORE_KEYS):
            raise ValueError()
        return {k: data[k] for k in (*SCORE_KEYS, 'note')}
    except (ValueError, TypeError, AttributeError):
        return {'error': 'invalid vision scores: expected six integers 1-5 and a note'}


def shot_plan(rows, only=''):
    from tools.demo_seed import demo_morning
    wanted = set(only.split(',')) if only else None
    plan = []
    for index, row in enumerate(rows):
        if wanted and row['id'] not in wanted:
            continue
        reply = row.get('reply')
        if not isinstance(reply, dict):
            # Old results kept only a card bool and cannot be faithfully rendered.
            if row.get('card') or row.get('device_action'):
                raise ValueError('eval rows need full reply payloads; rerun argyle_eval.py')
            continue
        if not reply.get('card') and not reply.get('device_action'):
            continue
        safe_id = re.sub(r'[^a-zA-Z0-9_-]', '-', str(row['id']))[:80]
        for width, height in ((390, 844), (360, 780)):
            for theme in ('light', 'dark'):
                plan.append(dict(id=row['id'], ask=row.get('ask') or 'Show the demo card',
                                 reply=reply, member_id=row.get('member_id') or 'avery',
                                 capture_time=row.get('capture_time') or demo_morning().isoformat(),
                                 width=width, height=height, theme=theme,
                                 screenshot=f'shots/{index:03d}-{safe_id}-{width}x{height}-{theme}.png'))
    return plan


def vision_scores(screenshot, key, model, *, no_map=False):
    """Same Gemini REST/inline_data style as services/llm.py, no storage import."""
    payload = {
        'contents': [{'role': 'user', 'parts': [
            {'text': RUBRIC + ('\nMap mode: no-map.' if no_map else '\nMap mode: demo-map.')},
            {'inline_data': {'mime_type': 'image/png',
                             'data': base64.b64encode(Path(screenshot).read_bytes()).decode('ascii')}},
        ]}],
        'generationConfig': {'temperature': 0, 'responseMimeType': 'application/json'},
    }
    model = model.removeprefix('models/')
    request = urllib.request.Request(
        f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent',
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json', 'x-goog-api-key': key}, method='POST')
    with urllib.request.urlopen(request, timeout=90) as response:
        data = json.load(response)
    raw = ''.join(p.get('text', '') for p in data.get('candidates', [{}])[0].get('content', {}).get('parts', []))
    return parse_scores(raw)


def summary(rows):
    scored = [r['overall'] for r in rows if not r.get('error') and 'overall' in r]
    return dict(scored=len(scored), min_overall=min(scored) if scored else None,
                under_4=sum(s < 4 for s in scored), errors=sum(bool(r.get('error')) for r in rows))


def markdown(rows, map_mode):
    totals = summary(rows)
    def cell(value):
        return str(value).replace('|', '/').replace('\n', ' ').replace('\r', ' ')
    ordered = sorted(rows, key=lambda r: (0 if r.get('overall', 5) < 4 else 1,
                                          r.get('overall', 6)))
    out = ['# Argyle compact card look', '', f'Map mode: {map_mode}.', '',
           f"{totals['scored']} shots scored; minimum {totals['min_overall']}; "
           f"{totals['under_4']} under 4; {totals['errors']} errors.", '',
           '| ask | viewport | theme | answer | media | text | action | clipping | overall | note / error | screenshot |',
           '|---|---|---|---|---|---|---|---|---|---|---|']
    for r in ordered:
        out.append('| ' + ' | '.join(cell(x) for x in (
            r['id'], f"{r['width']}x{r['height']}", r['theme'],
            *(r.get(k, '-') for k in SCORE_KEYS), r.get('error') or r.get('note', ''),
            f"[shot]({r['screenshot']})")) + ' |')
    return '\n'.join(out) + '\n'


def _capture_look_pages(served, data, token, out, plan, no_map):
    """Each viewport/theme gets a fresh context, page and image cache."""
    from tools import demo_capture as demo
    from tools.demo_seed import DEMO_TIMEZONE
    from tools.demo_rich_art import rich_part_art
    import house_editor_model_harness as H
    results = []
    with demo._open_browser(served, launch_args=H.GPU_ARGS, service_workers='block') as desktop:
        for shot in plan:
            result = {k: shot[k] for k in ('id', 'width', 'height', 'theme', 'screenshot')}
            try:
                with desktop.context.browser.new_context(
                        viewport={'width': shot['width'], 'height': shot['height']},
                        device_scale_factor=2, is_mobile=True, has_touch=True,
                        color_scheme=shot['theme'], reduced_motion='reduce',
                        timezone_id=DEMO_TIMEZONE, service_workers='block') as phone:
                    page = phone.new_page()
                    try:
                        member_id = shot['member_id']
                        demo.prepare(page, served, data, token, member_id=member_id,
                                     member_token=data['look_tokens'][member_id], theme=shot['theme'])
                        page.route('**/api/argyle/meal?*', lambda r: r.fulfill(json=data['argyle_home_meal']))
                        if data.get('look_board'):
                            board = data['look_board']
                            # seed_board allocates fresh IDs; its invented image IDs are stable.
                            page.route('**/api/projects/*/boards/*/image/*', lambda r: r.continue_(url=served.url(
                                f"api/projects/{board['project_id']}/boards/{board['board_id']}/image/"
                                + r.request.url.rsplit('/', 1)[-1])))
                        def asset(route):
                            name = route.request.url.rsplit('/', 1)[-1]
                            if name not in ('dish.svg', 'board.svg', 'avatar.svg'):
                                return route.abort()
                            route.fulfill(body=rich_part_art(name), content_type='image/svg+xml')
                        page.route('https://demo.invalid/rich/*', asset)
                        sample = dict(prompt=shot['ask'],
                                      user=dict(id='demo-look-user', sender_member_id=member_id, body=shot['ask']),
                                      reply=dict(shot['reply'], id='demo-look-reply', sender_member_id='argyle'))
                        with demo.argyle_reply(page, sample, no_map=no_map, start=False):
                            demo.navigate(page, served, 'argyle-home', 'app')
                            demo.pull_argyle_reply(page, sample, force_reply=True)
                            page.wait_for_function('''s => {
                                const root = document.querySelector('#pwa-home');
                                if (!root || root.dataset.mode !== 'answer') return false;
                                if (s.card?.kind === 'app_card') return root.dataset.activeCard === s.card.card;
                                if (s.card?.kind === 'built_card') return root.dataset.activeCard === 'built_card';
                                return !!root.querySelector('.pwa-phone-action');
                            }''', arg=shot['reply'])
                            # Wait for mounted app summaries and images, without opening Show all.
                            page.wait_for_function('''() => {
                                const host = document.querySelector('#pwa-home .ah-card-host');
                                return (!host || host.hidden || host.children.length > 0)
                                  && [...document.querySelectorAll('#pwa-home img')].every(i => i.complete);
                            }''')
                            demo._settle(page)
                            demo._assert_household(shot['id'], data)
                            page.screenshot(path=str(out / shot['screenshot']), full_page=False, animations='disabled')
                    finally:
                        page.close()
            except Exception as exc:
                result['error'] = f'render failed: {type(exc).__name__}'
            results.append(result)
    return results


def _render_worker(plan, out, no_map):
    from tools import demo_capture as demo, demo_seed
    from tools.demo_isolation import fresh_data_folder, worker_isolation, fixed_clock
    directory = fresh_data_folder()
    with worker_isolation(directory, out, permanent=True) as guard:
        now = datetime.fromisoformat(plan[0]['capture_time'])
        data, _ = demo_seed.seed(now.date())
        # The same invented project and board are available to live card builders.
        if any(s['id'] in ('look-board', 'look-projects') for s in plan):
            data['look_board'] = demo_seed.seed_board()
        from services import storage
        for member in data['members']:
            storage.update_member(member['id'], {'argyle_home': True})
        data['look_tokens'] = {m['id']: storage.create_member_token(m['id']) for m in data['members']}
        data.update(capture_time=now.isoformat(), _isolation=guard)
        with demo.serve_demo(data, now) as (served, token):
            with fixed_clock(now):
                rows = _capture_look_pages(served, data, token, out, plan, no_map)
        (out / 'render.json').write_text(json.dumps(rows, indent=2), encoding='utf8')


def render_shots(plan, out, no_map=False):
    """Key-free subprocess under demo isolation; scratch lives in TEMP."""
    if not plan:
        return []
    from tools.demo_isolation import worker_environment
    from tools.demo_capture import process_tree, _resume_worker
    # No input/key paths are handed to the worker, only the selected demo replies.
    with tempfile.TemporaryDirectory(prefix='argyle_look_') as scratch:
        scratch = Path(scratch)
        data, stage = scratch / 'chauffeur_demo_look', scratch / 'stage'
        data.mkdir()
        (stage / 'shots').mkdir(parents=True)
        source = scratch / 'plan.json'
        source.write_text(json.dumps(plan), encoding='utf8')
        cmd = [sys.executable, '-I', '-B', str(Path(__file__).resolve()), '--render-plan', str(source), '--out', str(stage)]
        if no_map:
            cmd.append('--no-map')
        with process_tree() as assign:
            process = subprocess.Popen(cmd, cwd=ROOT, env=worker_environment(data),
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       start_new_session=os.name != 'nt', creationflags=0x4 if os.name == 'nt' else 0)
            try:
                if assign:
                    assign(process)
                _resume_worker(process)
                code = process.wait(timeout=max(120, len(plan) * 45))
            except subprocess.TimeoutExpired:
                code = 1
            finally:
                if os.name != 'nt':
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                elif process.poll() is None:
                    process.kill()
                process.wait(timeout=5)
        if code or not (stage / 'render.json').exists():
            return [{k: s[k] for k in ('id', 'width', 'height', 'theme', 'screenshot')} |
                    {'error': 'isolated render worker failed or timed out'} for s in plan]
        rows = json.loads((stage / 'render.json').read_text(encoding='utf8'))
        import shutil
        (out / 'shots').mkdir(exist_ok=True)
        for file in (stage / 'shots').glob('*.png'):
            shutil.copyfile(file, out / 'shots' / file.name)
        return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--eval')
    ap.add_argument('--out', required=True)
    ap.add_argument('--key-file')
    ap.add_argument('--model', default=DEFAULT_MODEL)
    ap.add_argument('--only', default='')
    ap.add_argument('--stub', action='store_true')
    ap.add_argument('--no-map', action='store_true')
    ap.add_argument('--pace', type=float, default=6)
    ap.add_argument('--render-plan', help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    out = Path(args.out).resolve()
    if args.render_plan:
        plan = json.loads(Path(args.render_plan).read_text(encoding='utf8'))
        _render_worker(plan, out, args.no_map)
        return 0
    if not args.eval or (not args.stub and not args.key_file):
        ap.error('--eval and either --key-file or --stub are required')
    # Even when passed accidentally, a stub run never reads a key.
    key = Path(args.key_file).read_text(encoding='utf8').strip() if not args.stub else None
    if not args.stub and not key:
        ap.error('key file is empty')
    source = json.loads(Path(args.eval).read_text(encoding='utf8'))
    plan = shot_plan(source['rows'] if isinstance(source, dict) else source, args.only)
    out.mkdir(parents=True, exist_ok=True)
    rows = render_shots(plan, out, no_map=args.no_map)
    for row in rows:
        if row.get('error'):
            continue
        if args.stub:
            row.update(dict.fromkeys(SCORE_KEYS, 4), note='Stub scores; no vision model called.')
            continue
        for attempt in range(3):
            if attempt:
                time.sleep(125)  # same free-tier retry interval as argyle_eval.py
            try:
                result = vision_scores(out / row['screenshot'], key, args.model, no_map=args.no_map)
            except Exception as exc:
                result = {'error': f'vision request failed: {type(exc).__name__}'}
            if not result.get('error'):
                break
        row.update(result)
        time.sleep(args.pace)
    # Serialize only scores and rendering metadata, never eval replies or a key.
    if key:
        def redact(value):
            if isinstance(value, str):
                return value.replace(key, '[redacted]')
            if isinstance(value, list):
                return [redact(v) for v in value]
            if isinstance(value, dict):
                return {k: redact(v) for k, v in value.items()}
            return value
        rows = redact(rows)
    mode = 'no-map' if args.no_map else 'demo-map'
    totals = summary(rows)
    (out / 'look.json').write_text(json.dumps(dict(map_mode=mode, stub=args.stub, model=args.model,
                                                  totals=totals, rows=rows), indent=2), encoding='utf8')
    (out / 'look.md').write_text(markdown(rows, mode), encoding='utf8')
    print(f"{totals['scored']} rows scored; min overall {totals['min_overall']}; {totals['under_4']} under 4; {totals['errors']} errors")
    return 0


if __name__ == '__main__':
    sys.exit(main())
