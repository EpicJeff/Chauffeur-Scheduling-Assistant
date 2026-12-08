"""Argyle home screen in the served PWA (Playwright, demo data, light & dark).

Covers (docs/design/argyle-home-plan.md Task 3):
  * switch off by default -> today's app unchanged, More shows "Argyle home"
    at the top with the orb tile and "New" pill;
  * switch on in Profile -> POST /api/me/argyle_home persists, Argyle home
    opens with no tab bar, greeting card + Argyle's line + "Why this card";
  * "my day" instant card via chip or text input (no DM POST);
  * open full app via "App" button (tab bar returns) and hardware Back returns
    to Argyle home;
  * contrast >= 4.5:1 and zero horizontal overflow via tests/pwa_vocab_checks.py
    in both light and dark themes (390x844 and 360x780).

Run (from chauffeur/, HA_BASE_URL unset):
    python tests/test_pwa_argyle_home_live.py
Optional PWA_REVIEW_OUTPUT writes screenshots for visual inspection.
"""
import atexit
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'chauffeur'))
sys.path.insert(0, str(ROOT / 'chauffeur' / 'tests'))
DATA = tempfile.mkdtemp(prefix='chauffeur_argyle_home_live_')
os.environ['CHAUFFEUR_DATA_DIR'] = DATA
atexit.register(lambda: shutil.rmtree(DATA, ignore_errors=True))

from live_app import live_app  # noqa: E402
from pwa_vocab_checks import assert_skin  # noqa: E402
from services import ha_api, storage  # noqa: E402
from tools import demo_seed  # noqa: E402

NOW = demo_seed.demo_morning()
DAY = NOW.strftime('%Y-%m-%d')


def seed():
    data = demo_seed.household(NOW.date())
    storage.patch_settings({'auth_enforce': True, 'home_location': 'Demo home',
                            'calendar_metadata': data['calendars']})
    for m in data['members']:
        storage.add_member(m)
    for d in data['drivers']:
        storage.add_driver(d)
    for p in data['passengers']:
        storage.add_passenger(p)
    return data


def shot(output, name, page):
    if output:
        page.wait_for_timeout(200)
        Path(output, name).write_bytes(page.screenshot())


def boot(served, page, data):
    failed_assets = []
    bad_responses = []
    page.on('requestfailed', lambda req: failed_assets.append(
        (req.url, req.failure)) if req.resource_type in ('script', 'stylesheet') else None)
    page.on('response', lambda res: failed_assets.append(
        (res.url, res.status)) if res.request.resource_type in ('script', 'stylesheet')
        and res.status >= 400 else None)
    page.on('response', lambda res: bad_responses.append(
        (res.status, res.url.split('?')[0])) if res.status >= 400 else None)

    page.set_viewport_size({'width': 390, 'height': 844})
    page.clock.set_fixed_time(NOW)
    page.route('**/api/schedule?*', lambda r: r.fulfill(json=data['schedule']))
    page.route('**/api/stream*', lambda r: r.fulfill(status=204, body=''))
    page.route('**/api/v2/chat/stream*', lambda r: r.fulfill(status=204, body=''))
    page.route('**/api/messages/stream*', lambda r: r.fulfill(status=204, body=''))
    page.route('**/api/weather/now*', lambda r: r.fulfill(status=200, content_type='application/json', body='null'))

    member_id = 'avery'
    token = storage.create_member_token(member_id)
    values = {
        'chauffeur_member_id': member_id,
        'chauffeur_driver_id': 'd0',
        'chauffeur_member_token': token,
        'chauffeur_member_token_for': member_id,
        'chauffeur_view': 'myday',
        'chauffeur_theme': 'light',
    }
    page.add_init_script(
        'Object.entries(' + json.dumps(values) + ').forEach(([k,v])=>localStorage.setItem(k,v));'
    )
    page.goto(served.url('app'), wait_until='domcontentloaded')
    page.wait_for_timeout(400)
    if page.locator('#pin-modal-skip').is_visible():
        page.locator('#pin-modal-skip').click()
    page.wait_for_selector('#screen-schedule:not(.hidden)', timeout=10000)
    page.wait_for_function('membersData.length > 0', timeout=10000)
    page.wait_for_function(
        "() => !!document.querySelector('#myday-content .pwa-brief-greet') && !!document.querySelector('#myday-content .pwa-brief-day')",
        timeout=10000,
    )
    return failed_assets, bad_responses


def run():
    ha_api.get_states = lambda *a, **kw: []
    ha_api.get_state = lambda *a, **kw: None
    import main

    @asynccontextmanager
    async def isolated_lifespan(app):
        yield
    main.app.router.lifespan_context = isolated_lifespan

    seeded = {}

    def _seed():
        seeded.update(seed())

    served = live_app(_seed)
    if served is None:
        return
    output = os.environ.get('PWA_REVIEW_OUTPUT')
    if output:
        Path(output).mkdir(parents=True, exist_ok=True)
    try:
        with served.browser(reduced_motion='reduce', has_touch=True) as page:
            failed_assets, bad_responses = boot(served, page, seeded)

            # 1. Switch off by default -> today's app unchanged, tab bar visible
            assert page.locator('#pwa-tab-bar').is_visible(), 'tab bar missing when argyle_home is off'
            assert page.evaluate('window.PwaHome && PwaHome.isOpen()') is False

            # Check More shows Argyle home row at the top with orb tile and New pill
            page.locator('#tab-more').click()
            page.wait_for_selector('#pwa-feature-list [data-feature="argyle-home"]', timeout=5000)
            first_feature = page.evaluate(
                "document.querySelector('#pwa-feature-list .pwa-feature')?.dataset.feature"
            )
            assert first_feature == 'argyle-home', f'Argyle home not first in More: {first_feature}'
            assert page.locator('#pwa-feature-list [data-feature="argyle-home"] .ah-new-pill').inner_text().strip() == 'New'
            assert_skin(page, '#pwa-more-container', 'more-with-argyle-home', title='#pwa-more-title')
            shot(output, 'more-argyle-home-light.png', page)

            page.locator('#tab-myday').click()
            page.wait_for_function("currentView === 'myday'")

            # 2. Switch on in Profile -> persists and opens Argyle home
            page.locator('#pwa-identity').click()
            page.wait_for_selector('#pwa-profile [data-feature="argyle-home"]', state='visible', timeout=5000)
            assert_skin(page, '#pwa-profile', 'profile-with-argyle-home')
            page.locator('#pwa-profile [data-feature="argyle-home"]').click()
            page.wait_for_selector('#pwa-home', state='visible', timeout=5000)
            assert page.evaluate("PwaHome.isOpen()") is True
            assert not page.locator('#pwa-tab-bar').is_visible(), 'tab bar visible while Argyle home is open'
            assert storage.get_member('avery').get('argyle_home') is True, 'argyle_home did not persist'

            # Greeting card visible with Argyle's line and short "Why: ..." reason
            assert page.locator('#pwa-home .ah-greeting-line').is_visible()
            assert page.locator('#pwa-home .ah-why-text').is_visible()
            why_text = page.locator('#pwa-home .ah-why-text').inner_text().strip()
            assert why_text.startswith('Why: '), f'unexpected why text: {why_text!r}'
            greeting_line = page.locator('#pwa-home .ah-greeting-line').inner_text().strip()
            assert greeting_line not in why_text, f'why repeated greeting line: {why_text!r} vs {greeting_line!r}'
            assert page.locator('#pwa-home .ah-carousel-active').is_visible()
            orb_box = page.locator('#pwa-home .ah-orb-hero').bounding_box()
            assert orb_box and round(orb_box['width']) == 84 and round(orb_box['height']) == 84, orb_box

            # Contrast check in light (390 and 360) and dark (390)
            assert_skin(page, '#pwa-home', 'argyle-home-greeting-light')
            shot(output, 'argyle-home-greeting-light.png', page)

            page.set_viewport_size({'width': 360, 'height': 780})
            page.wait_for_timeout(120)
            assert_skin(page, '#pwa-home', 'argyle-home-greeting-light-360')
            page.set_viewport_size({'width': 390, 'height': 844})

            page.evaluate("applyTheme('dark')")
            page.wait_for_timeout(120)
            assert_skin(page, '#pwa-home', 'argyle-home-greeting-dark')
            shot(output, 'argyle-home-greeting-dark.png', page)
            page.evaluate("applyTheme('light')")
            page.wait_for_timeout(120)

            # 3. "my day" instant card (no DM POST)
            dm_posts = []
            page.on('request', lambda req: dm_posts.append(req.url)
                    if req.method == 'POST' and '/channels/' in req.url else None)
            page.locator('#pwa-home .ah-input').fill('my day')
            page.locator('#pwa-home .ah-input').press('Enter')
            page.wait_for_function("document.getElementById('pwa-home').dataset.mode === 'answer'", timeout=5000)
            compact_box = page.locator('#pwa-home .ah-orb-compact').bounding_box()
            assert compact_box and round(compact_box['width']) == 52 and round(compact_box['height']) == 52, compact_box
            assert not dm_posts, f'instant "my day" hit DM: {dm_posts}'
            assert page.locator('#pwa-home .ah-card-host').is_visible()
            assert_skin(page, '#pwa-home', 'argyle-home-myday-light')
            shot(output, 'argyle-home-myday-light.png', page)
            page.evaluate("applyTheme('dark')")
            page.wait_for_timeout(120)
            assert_skin(page, '#pwa-home', 'argyle-home-myday-dark')
            shot(output, 'argyle-home-myday-dark.png', page)
            page.evaluate("applyTheme('light')")
            page.wait_for_timeout(120)

            # 4. Full app via "App" button and Back returns to Argyle home
            page.locator('#pwa-home .ah-fullapp-btn').click()
            page.wait_for_function("PwaHome.isOpen() === false", timeout=5000)
            assert not page.locator('#pwa-home').is_visible(), 'Argyle home stayed visible after App button'
            assert page.locator('#pwa-tab-bar').is_visible(), 'tab bar did not return in full app'

            page.go_back()
            page.wait_for_function("PwaHome.isOpen() === true", timeout=5000)
            assert page.locator('#pwa-home').is_visible(), 'Back did not return to Argyle home'
            assert not page.locator('#pwa-tab-bar').is_visible(), 'tab bar visible after Back to Argyle home'

            errors = list(served.errors())
            assert not errors and not failed_assets and not bad_responses, (errors, failed_assets, bad_responses)
            print('  ok    test_pwa_argyle_home_live')
    finally:
        served.stop()


if __name__ == '__main__':
    run()
