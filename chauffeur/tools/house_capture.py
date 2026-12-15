"""Pictures and cost numbers of a real house export in the 3D house viewer.

Run from chauffeur/:

    E:/repositories/Chauffeur/venv/Scripts/python.exe tools/house_capture.py --house <export.json> --out <dir>
        [--tier high|low] [--views a,b,...] [--settle SECONDS] [--clock ISO]

The house is a Chauffeur house file (Download in the editor's Saves). It goes into
a fresh scratch data dir (never the live one) through the app's own upload and
load, the app is served on a free port, and installed Chrome opens /house/twin
at 1600 x 1000 with ?tier=<tier>&test=1, signed in as a parent.

Before any picture the tool waits until renderer.info.programs.length has not
changed for 60 s on high (15 s on low; --settle overrides), and after each camera
move it waits about 9 s. The clock is pinned (--clock) so before and after sets
share the same sun, and the sun's shadow map is redrawn for that clock at once
(the viewer otherwise redraws it at most once a minute, so a short capture kept
the shadows of the page's real time; after dark that blacked out the roofs).

Library materials and models use their real catalogue files, cached only in the
fresh TEMP data directory. Internet access is needed for the first downloads;
the ordinary viewer fallback applies if a catalogue asset cannot be fetched.

Writes <out>/<view>.png per view and <out>/cost.json: draws and triangles for one
frame of the default overview (the whole frame, every pass, and the beauty pass
alone), the shader program count once settled, and a forced page rebuild time
(the page does not expose buildTwin's own time).

Views are building-local feet, z up from the building's base (see
tests/house_editor_model_harness.py, look_at). Add a view to VIEWS to use it.
"""
import argparse
import json
import os
import sys
import tempfile
import time
from urllib.request import urlopen

CHAUFFEUR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE_BASE_FT = 3.25

# name -> (building id, eye, target); None is the page's own opening view.
VIEWS = {
    'overview': None,
    'pool-house': ('pool-house', (-15.0, -50.0, 55.0), (18.0, 10.0, 8.0)),
    'patio-join-outside': ('pool-house', (37.0, -17.0, 25.0), (31.0, 6.0, 11.0)),
    'patio-join-under': ('pool-house', (37.5, 4.0, 4.5), (30.5, 14.0, 12.0)),
    'front-porch-roofs': ('main-house', (27.0, -20.0, 38.0), (25.0, 13.0, 16.0)),
    'garage-valley': ('main-house', (82.0, -22.0, 58.0), (48.0, 22.0, 18.0)),
    'office-wall': ('main-house', (100.0, 48.0, 22.0), (59.0, 49.0, 17.0)),
    'front-bay': ('main-house', (78.0, -30.0, 30.0), (48.0, 1.0, 16.0)),
    # The upper gable's dormer from the street.
    'dormer-outside': ('main-house', (25.7, -20.0, 40.0), (25.7, 18.0, 23.0)),
    # The dormer's east cheek where it comes down to the lower front roof.
    'dormer-cheek-east': ('main-house', (48.0, -4.0, 36.0), (30.0, 16.0, 22.0)),
    'dormer-cheek-close': ('main-house', (38.0, 6.0, 28.0), (31.5, 15.0, 21.0)),
    # The back porch roof and its posts.
    'back-porch-roof': ('main-house', (22.0, 88.0, 32.0), (22.0, 62.0, 15.0)),
    'back-porch-corner': ('main-house', (42.0, 74.0, 28.0), (31.0, 55.0, 15.0)),
    # Upper-floor rooms whose flat ceilings step where the roof comes down.
    'upper-ceiling-east': ('main-house', (25.0, 17.0, 16.5), (39.0, 27.0, 19.5)),
    'upper-ceiling-north': ('main-house', (39.0, 17.0, 16.0), (39.5, 34.0, 19.5)),
    'upper-ceiling-hall': ('main-house', (16.0, 33.0, 16.5), (39.0, 37.0, 19.5)),
    # The raised foundation and revised wall bounds move the local Z/Y
    # origins. Preserve the source-frame cameras and 5.5 ft street eye height;
    # aim the garage close-up 6 ft farther back with its translated roof.
    'tpl-front': ('house', (3.0, -112.0, 5.5 - TEMPLATE_BASE_FT), (3.0, -11.0, 13.0 - TEMPLATE_BASE_FT)),
    'tpl-front-left': ('house', (-30.0, -67.0, 5.5 - TEMPLATE_BASE_FT), (17.0, -13.0, 17.0 - TEMPLATE_BASE_FT)),
    'tpl-garage': ('house', (-42.0, -72.0, 5.5 - TEMPLATE_BASE_FT), (-19.0, -7.0, 8.0 - TEMPLATE_BASE_FT)),
    'tpl-rear-right': ('house', (95.0, 78.0, 30.0 - TEMPLATE_BASE_FT), (3.0, 3.0, 14.0 - TEMPLATE_BASE_FT)),
}
# Close-ups sit inside the orbit limits a viewer level sets; lift them for the shot.
# The place markers (3D icons and their DOM labels) draw through walls; hide them too.
CLOSE_UP_JS = '''() => { const view = window.__twin, c = view.controls;
    c.minDistance = 0; c.maxDistance = Infinity; c.minPolarAngle = 0; c.maxPolarAngle = Math.PI;
    view.scene.traverse(o => { if (o.name === 'level-targets') o.visible = false; }); }'''
HIDE_MARKERS_CSS = '.twin-level-targets { display: none !important; }'
SETTLE_SECONDS = {'high': 60.0, 'low': 15.0}
MOVE_WAIT_SECONDS = 9.0
DEFAULT_CLOCK = '2026-10-01T17:00:00Z'
# Pins the sky, the sun and the sun's shadow map to the capture clock.
PIN_CLOCK_JS = '(iso) => window.__twin.setClock(iso, {shadows: true})'
VIEWPORT = {'width': 1600, 'height': 1000}
# Headless Chrome needs the GPU asked for; D3D11 is the ANGLE backend the owner's Chrome uses.
GPU_ARGS = ['--use-angle=d3d11', '--enable-gpu', '--ignore-gpu-blocklist']


def view_list(text):
    names = [name.strip() for name in text.split(',') if name.strip()]
    unknown = [name for name in names if name not in VIEWS]
    if unknown or not names:
        raise argparse.ArgumentTypeError(f'unknown view(s) {", ".join(unknown) or "(none)"}; choose from {", ".join(VIEWS)}')
    return names


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description='Capture a house export in the 3D house viewer.')
    parser.add_argument('--house', required=True, help='a Chauffeur house file (JSON)')
    parser.add_argument('--out', required=True, help='folder for <view>.png and cost.json')
    parser.add_argument('--tier', choices=('high', 'low'), default='high')
    parser.add_argument('--views', type=view_list, default=list(VIEWS), help='comma list: ' + ','.join(VIEWS))
    parser.add_argument('--settle', type=float, default=None,
                        help='seconds the program count must hold still (default 60 high, 15 low)')
    parser.add_argument('--clock', default=DEFAULT_CLOCK, help='ISO time the sky and sun use')
    parser.add_argument('--headed', action='store_true', help='show the browser window')
    return parser.parse_args(argv)


def scratch_data_dir():
    """A fresh, empty data dir in the system temp folder; the environment's CHAUFFEUR_DATA_DIR is never used."""
    return tempfile.mkdtemp(prefix='chauffeur_house_capture_')


def capture_library(library):
    """Use catalogue bytes in the isolated cache, not the live-test beige JPEGs.

    The shared test harness replaces the Library downloader for offline tests.
    A visual proof must use the ordinary vetted Library URLs and failure path.
    This still writes only into this capture's fresh TEMP data directory.
    """
    library._urlopen = urlopen


def _ha_areas(node, found):
    """Every non-empty ha_area string in the model (rooms and yard rooms)."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == 'ha_area' and isinstance(value, str) and value:
                found.add(value)
            else:
                _ha_areas(value, found)
    elif isinstance(node, list):
        for value in node:
            _ha_areas(value, found)
    return found


def _wait_programs(page, seconds, cap=900.0):
    """Wait until the program count holds still for `seconds`; returns (count, waited seconds)."""
    start = time.time()
    last, since = None, time.time()
    while True:
        count = page.evaluate('() => window.__twin.renderer3.info.programs.length')
        if count != last:
            last, since = count, time.time()
        elif time.time() - since >= seconds:
            return count, round(time.time() - start, 1)
        if time.time() - start > cap:
            print(f'  programs still changing after {cap:.0f} s; going on at {count}')
            return count, round(time.time() - start, 1)
        page.wait_for_timeout(1000)


def main(argv=None):
    args = parse_args(argv)
    with open(args.house, 'rb') as f:
        house_bytes = f.read()
    os.environ['CHAUFFEUR_DATA_DIR'] = scratch_data_dir()
    os.environ.pop('HA_BASE_URL', None)
    sys.path.insert(0, CHAUFFEUR)
    sys.path.insert(0, os.path.join(CHAUFFEUR, 'tests'))
    import house_editor_model_harness as H
    import house_ha_fake

    areas = sorted(_ha_areas(json.loads(house_bytes.decode('utf-8')).get('model'), set()))
    house_ha_fake.FakeHA(areas=[{'area_id': a, 'name': a, 'floor_id': 'ground'} for a in areas],
                         floors=[{'floor_id': 'ground', 'name': 'Ground floor', 'level': 0}], devices=[]).install()

    def seed():
        from services import storage, twin_house_saves, twin_library
        capture_library(twin_library)
        storage.patch_settings({'auth_enforce': True})
        storage.add_member(dict(H.PARENT))
        storage.set_member_password(H.PARENT['id'], 'correct horse battery staple')
        H.STATE['token'] = storage.create_member_token(H.PARENT['id'])
        saved = twin_house_saves.upload(house_bytes, H.PARENT['id'])
        twin_house_saves.load(saved['save']['id'])

    served = H.serve(seed_fn=seed)
    if served is None:
        return 2
    os.makedirs(args.out, exist_ok=True)
    settle_for = args.settle if args.settle is not None else SETTLE_SECONDS[args.tier]
    from playwright.sync_api import sync_playwright
    cost = {'tier': args.tier, 'clock': args.clock, 'viewport': VIEWPORT}
    errors = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel='chrome', headless=not args.headed, args=GPU_ARGS)
            page = browser.new_page(viewport=VIEWPORT)
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('console', lambda m: m.type == 'error' and errors.append(m.text))
            H.signed_in(page)
            opened = time.time()
            H.goto_retry(page, served.url(f'house/twin?tier={args.tier}&test=1'))
            try:
                page.wait_for_function('() => window.__twin && window.__twin.ready === true', timeout=300000)
            except Exception:
                print('  the viewer never became ready:', page.evaluate(
                    '() => ({twin: !!window.__twin, ready: window.__twin && window.__twin.ready, url: location.href,'
                    ' text: document.body.innerText.slice(0, 300)})'))
                print('  page errors:', H.unexpected(errors)[:10])
                raise
            cost['ready_s'] = round(time.time() - opened, 1)
            page.evaluate(PIN_CLOCK_JS, args.clock)
            programs, waited = _wait_programs(page, settle_for)
            cost.update(programs=programs, settle_s=waited, gpu=page.evaluate('() => window.__twin.renderer || null'))
            H.settle(page, 3)
            frame = page.evaluate('''() => {
                const info = window.__twin.renderer3.info, beauty = window.__twin.stats();
                return {draws: info.render.calls, triangles: info.render.triangles,
                        beauty_draws: beauty.drawCalls, beauty_triangles: beauty.triangles,
                        geometries: info.memory.geometries, textures: info.memory.textures};
            }''')
            cost.update(frame)
            print(f'  settled: {programs} programs after {waited} s; {frame["draws"]} draws, {frame["triangles"]} triangles')
            hidden = False
            # The overview is the untouched opening view, so it goes first.
            for name in sorted(args.views, key=lambda n: VIEWS[n] is not None):
                spec = VIEWS[name]
                if spec is not None:
                    bid, eye, target = spec
                    if not hidden:
                        page.add_style_tag(content=HIDE_MARKERS_CSS)
                        hidden = True
                    page.evaluate(CLOSE_UP_JS)
                    H.look_at(page, bid, eye, target)
                    page.wait_for_timeout(int(MOVE_WAIT_SECONDS * 1000))
                path = os.path.join(args.out, f'{name}.png')
                page.screenshot(path=path)
                print('  wrote', path)
            cost['programs_after_views'] = page.evaluate('() => window.__twin.renderer3.info.programs.length')
            cost['rebuild_ms'] = page.evaluate('''async () => {
                const view = window.__twin, start = performance.now();
                await view.rebuild(view.plan, {force: true});
                return Math.round(performance.now() - start);
            }''')
            browser.close()
    finally:
        served.stop()
    cost['page_errors'] = H.unexpected(errors)[:20]
    with open(os.path.join(args.out, 'cost.json'), 'w', encoding='utf-8') as f:
        json.dump(cost, f, indent=2)
    print(json.dumps({k: v for k, v in cost.items() if k != 'page_errors'}))
    return 0


if __name__ == '__main__':
    sys.exit(main())
