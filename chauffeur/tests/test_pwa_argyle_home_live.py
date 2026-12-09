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
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import wave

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


def _silent_wav(ms=120, rate=8000):
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b'\x00\x00' * int(rate * ms / 1000))
    return buf.getvalue()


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
    card_stays_out = os.environ.get('CARD_STAYS_OUTPUT')
    if card_stays_out:
        Path(card_stays_out).mkdir(parents=True, exist_ok=True)
    try:
        with served.browser(
            reduced_motion='reduce',
            has_touch=True,
            launch_args=[
                '--use-fake-ui-for-media-stream',
                '--use-fake-device-for-media-stream',
                '--autoplay-policy=no-user-gesture-required',
            ],
        ) as page:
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

            # Greeting card visible with Argyle's line; clutter hidden by default
            assert page.locator('#pwa-home .ah-greeting-line').is_visible()
            assert not page.locator('#pwa-home .ah-why-row').is_visible(), 'why row visible at rest'
            assert not page.locator('#pwa-home .ah-date').is_visible(), 'date visible at rest'
            assert not page.locator('#pwa-home .ah-dots').is_visible(), 'dots visible at rest'
            assert not page.locator('#pwa-home .ah-carousel-peek').is_visible(), 'carousel peek visible at rest'
            assert not page.locator('#pwa-home .ah-tray').is_visible(), 'shortcuts tray visible at rest'
            assert not page.locator('#pwa-home .ah-chips').is_visible(), 'chips visible at rest'
            assert not page.locator('#pwa-home .ah-about').is_visible(), 'legacy About bar visible'
            assert page.locator('#pwa-home .ah-carousel-active').is_visible()
            orb_box = page.locator('#pwa-home .ah-orb-hero').bounding_box()
            assert orb_box and round(orb_box['width']) == 76 and round(orb_box['height']) == 76, orb_box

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

            # Greeting card expand button opens sheet via keyboard Enter, reveals "Why this card:",
            # survives onBriefUpdated(), and Escape returns focus to the expand button.
            g_expand = page.locator('#pwa-home .ah-carousel .ah-card-expand')
            assert g_expand.is_visible(), 'greeting expand button not visible'
            g_expand_box = g_expand.bounding_box()
            assert g_expand_box and round(g_expand_box['width']) >= 44 and round(g_expand_box['height']) >= 44, g_expand_box
            assert (g_expand.get_attribute('aria-label') or '').strip(), 'greeting expand button missing aria-label'
            g_expand.focus()
            page.keyboard.press('Enter')
            page.wait_for_selector('#pwa-home .ah-sheet-overlay', state='visible', timeout=5000)
            sheet_why = page.locator('#pwa-home .ah-sheet-why')
            assert sheet_why.is_visible(), 'greeting why line not visible in expanded sheet'
            assert sheet_why.inner_text().strip().startswith('Why this card: '), sheet_why.inner_text()
            page.evaluate('PwaHome.onBriefUpdated()')
            page.wait_for_timeout(80)
            assert page.locator('#pwa-home .ah-sheet-overlay').is_visible(), 'greeting sheet closed on same-candidate onBriefUpdated'
            assert sheet_why.is_visible(), 'greeting why line disappeared after onBriefUpdated'
            for theme in ('light', 'dark'):
                page.evaluate('applyTheme(' + json.dumps(theme) + ')')
                page.wait_for_timeout(100)
                assert_skin(page, '#pwa-home .ah-sheet', 'argyle-home-greeting-sheet-why-' + theme)
                shot(output, f'argyle-home-greeting-sheet-why-{theme}.png', page)
            page.evaluate("applyTheme('light')")
            page.wait_for_timeout(100)
            page.keyboard.press('Escape')
            page.wait_for_selector('#pwa-home .ah-sheet-overlay', state='hidden', timeout=5000)
            assert page.evaluate("document.activeElement === document.querySelector('#pwa-home .ah-carousel .ah-card-expand')"), 'Escape did not return focus to greeting expand button'

            # 3. "my day" instant card (no DM POST); asked text faint in field; summary clip -> sheet open/close
            dm_posts = []
            page.on('request', lambda req: dm_posts.append(req.url)
                    if req.method == 'POST' and '/channels/' in req.url else None)
            page.locator('#pwa-home .ah-input').fill('my day')
            page.locator('#pwa-home .ah-input').press('Enter')
            page.wait_for_function("document.getElementById('pwa-home').dataset.mode === 'answer'", timeout=5000)
            # iOS zooms the page on focus of a text field under 16px, asked line or not.
            ask_px = page.evaluate("getComputedStyle(document.querySelector('#pwa-home .ah-input')).fontSize")
            assert ask_px == '16px', f'ask field font is {ask_px}; iOS zooms under 16px'
            compact_box = page.locator('#pwa-home .ah-orb-compact').bounding_box()
            assert compact_box and round(compact_box['width']) == 48 and round(compact_box['height']) == 48, compact_box
            assert not dm_posts, f'instant "my day" hit DM: {dm_posts}'
            assert not page.locator('#pwa-home .ah-you-row').is_visible(), 'you bubble visible'
            assert page.locator('#pwa-home .ah-asked-faint').is_visible(), 'asked faint text missing'
            assert page.locator('#pwa-home .ah-asked-faint').inner_text().strip() == 'my day'
            assert page.locator('#pwa-home .ah-card-host').is_visible()
            page.wait_for_selector('#pwa-home .ah-card-host .ah-summary-day', timeout=10000)
            assert not page.locator('#pwa-home .ah-card-host .ah-fallback-card').count()
            assert page.locator('#myday-content .pwa-brief-schedule').count() == 1
            # A real refresh updates the day summary and keeps just one schedule copy.
            page.evaluate('pwaRenderBrief(true)')
            page.wait_for_selector('#pwa-home .ah-card-host .ah-summary-day .pwa-agenda-row', timeout=10000)
            assert page.locator('.pwa-brief-schedule').count() == 1
            assert_skin(page, '#pwa-home', 'argyle-home-myday-light')
            shot(output, 'argyle-home-myday-light.png', page)
            page.evaluate("applyTheme('dark')")
            page.wait_for_timeout(120)
            assert_skin(page, '#pwa-home', 'argyle-home-myday-dark')
            shot(output, 'argyle-home-myday-dark.png', page)
            page.evaluate("applyTheme('light')")
            page.wait_for_timeout(120)

            # Summary card is never clipped; Show all button (>=44px) mounts full surface in sheet via Enter/Space,
            # returns focus and summary on Escape/x, and live brief refreshes land in the open sheet.
            assert not page.evaluate("document.querySelector('#pwa-home .ah-card-host')?.classList.contains('is-clipped')"), 'summary host should not be clipped'
            a_expand = page.locator('#pwa-home .ah-answer-card-frame .ah-card-expand')
            assert a_expand.is_visible(), 'summary Show all button not visible'
            assert a_expand.get_attribute('aria-label') == 'Show all of Your day', a_expand.get_attribute('aria-label')
            a_expand_box = a_expand.bounding_box()
            assert a_expand_box and round(a_expand_box['width']) >= 44 and round(a_expand_box['height']) >= 44, a_expand_box
            for theme in ('light', 'dark'):
                page.evaluate('applyTheme(' + json.dumps(theme) + ')')
                page.wait_for_timeout(100)
                assert_skin(page, '#pwa-home', 'argyle-home-summary-expand-' + theme)
                shot(output, f'argyle-home-summary-expand-{theme}.png', page)
            page.evaluate("applyTheme('light')")
            page.wait_for_timeout(100)

            a_expand.focus()
            page.keyboard.press('Enter')
            page.wait_for_selector('#pwa-home .ah-sheet-overlay', state='visible', timeout=5000)
            page.wait_for_selector('#pwa-home .ah-sheet-body .pwa-brief-schedule', timeout=5000)
            assert not page.locator('#pwa-home .ah-sheet-why').is_visible(), 'answer sheet should not show greeting why line'
            page.keyboard.press('Escape')
            page.wait_for_selector('#pwa-home .ah-sheet-overlay', state='hidden', timeout=5000)
            assert page.locator('#pwa-home .ah-card-host .ah-summary-day').is_visible(), 'Escape did not restore day summary'
            assert page.locator('#myday-content .pwa-brief-schedule').count() == 1, 'Escape did not return full day to My Day'
            assert page.evaluate("document.activeElement === document.querySelector('#pwa-home .ah-answer-card-frame .ah-card-expand')"), 'Escape did not return focus to answer expand button'

            # Space opens sheet too; live pwaRenderBrief(true) refreshes inside the open sheet
            page.keyboard.press('Space')
            page.wait_for_selector('#pwa-home .ah-sheet-overlay', state='visible', timeout=5000)
            page.evaluate('pwaRenderBrief(true)')
            page.wait_for_selector('#pwa-home .ah-sheet-body .pwa-brief-schedule .pwa-brief-day', timeout=10000)
            assert page.locator('#pwa-home .ah-sheet-overlay').is_visible(), 'sheet closed during live brief refresh'
            assert page.evaluate("document.querySelector('#pwa-home .ah-card-host').childElementCount === 0"), 'summary host not empty while sheet is open after refresh'
            assert page.locator('.pwa-brief-schedule').count() == 1, 'live brief refresh duplicated schedule'
            for theme in ('light', 'dark'):
                page.evaluate('applyTheme(' + json.dumps(theme) + ')')
                page.wait_for_timeout(100)
                assert_skin(page, '#pwa-home .ah-sheet', 'argyle-home-sheet-refreshed-' + theme)
                shot(output, f'argyle-home-sheet-refreshed-{theme}.png', page)
            page.evaluate("applyTheme('light')")
            page.wait_for_timeout(100)
            page.locator('#pwa-home .ah-sheet-close').click()
            page.wait_for_selector('#pwa-home .ah-sheet-overlay', state='hidden', timeout=5000)
            assert page.locator('#pwa-home .ah-card-host .ah-summary-day').is_visible(), 'refreshed day summary did not return on close'
            assert page.evaluate("document.activeElement === document.querySelector('#pwa-home .ah-answer-card-frame .ah-card-expand')"), 'Close button did not return focus to answer expand button'

            # Tap-anywhere on non-interactive summary heading opens bottom sheet with full day; x returns summary
            page.locator('#pwa-home .ah-card-host .ah-summary-day .ah-summary-head').click()
            page.wait_for_selector('#pwa-home .ah-sheet-overlay', state='visible', timeout=5000)
            page.wait_for_selector('#pwa-home .ah-sheet-body .pwa-brief-schedule', timeout=5000)
            # Day sheet repeats "Your day": title stays for screen readers (focused, sr-only) and x stays visible
            day_sheet_title = page.evaluate("""() => {
                const t = document.querySelector('#pwa-home .ah-sheet-title');
                const r = t.getBoundingClientRect();
                return {
                    text: t.textContent.trim(),
                    srOnly: t.classList.contains('ah-sr-only'),
                    focused: document.activeElement === t,
                    w: Math.round(r.width),
                    h: Math.round(r.height),
                };
            }""")
            assert day_sheet_title['srOnly'] and day_sheet_title['focused'] and day_sheet_title['w'] <= 2 and day_sheet_title['h'] <= 2, f'day sheet title should be sr-only focus target: {day_sheet_title}'
            assert page.locator('#pwa-home .ah-sheet-close').is_visible(), 'sheet close x missing'
            for theme in ('light', 'dark'):
                page.evaluate('applyTheme(' + json.dumps(theme) + ')')
                page.wait_for_timeout(100)
                assert_skin(page, '#pwa-home .ah-sheet', 'argyle-home-sheet-' + theme)
                shot(output, f'argyle-home-sheet-{theme}.png', page)
            page.evaluate("applyTheme('light')")
            page.wait_for_timeout(100)
            page.locator('#pwa-home .ah-sheet-close').click()
            page.wait_for_selector('#pwa-home .ah-sheet-overlay', state='hidden', timeout=5000)
            assert page.locator('#pwa-home .ah-card-host .ah-summary-day').is_visible(), 'sheet close did not restore day summary'

            # 3b. At 360x780 with 6 upcoming rows (+ 1 earlier): compact single-line rows (52-60px),
            # capped at 4 + "2 more", card bottom and Show all sit fully above the ask field,
            # and tall/keyboard-open content scrolls clear above the ask field.
            page.set_viewport_size({'width': 360, 'height': 780})
            page.evaluate("""(day) => {
                window.pwaNow = () => new Date(day + 'T09:00:00');
                const dayEl = document.querySelector('#myday-content .pwa-brief-day');
                if (!dayEl) return;
                const row = (kind, start, end, title, place, meta, state) =>
                    `<div class="pwa-agenda-row" data-kind="${kind}" data-start="${day}T${start}" data-end="${day}T${end}" data-title="${title}" data-place="${place}" data-meta="${meta}" data-state="${state}" data-primary="void(0)">${title}</div>`;
                dayEl.innerHTML =
                    row('drive', '08:15:00', '08:30:00', 'Early dropoff', 'School', '15m drive', 'past')
                    + row('event', '09:00:00', '10:00:00', 'Moonkite team practice', 'Pretend Meadow', 'Until 10:00 AM', 'upcoming')
                    + row('drive', '10:12:00', '10:24:00', 'Drive home', 'Demo home', '12m drive', 'upcoming')
                    + row('event', '12:30:00', '13:30:00', 'Midday library pickup', 'Town library', 'Until 1:30 PM', 'upcoming')
                    + row('drive', '16:38:00', '16:50:00', 'Drive to Make-believe craft studio', 'Make-believe craft studio', '12m drive', 'upcoming')
                    + row('event', '17:00:00', '18:00:00', 'Paper comet workshop', 'Make-believe craft studio', 'Until 6:00 PM', 'upcoming')
                    + row('drive', '18:12:00', '18:24:00', 'Drive home', 'Demo home', '12m drive', 'upcoming');
            }""", DAY)
            page.wait_for_selector('#pwa-home .ah-summary-day .ah-summary-more-btn', state='visible', timeout=5000)
            for theme in ('light', 'dark'):
                page.evaluate('applyTheme(' + json.dumps(theme) + ')')
                page.wait_for_timeout(120)
                day_fit = page.evaluate("""() => {
                    const host = document.querySelector('#pwa-home .ah-card-host');
                    const expand = document.querySelector('#pwa-home .ah-answer-card-frame .ah-card-expand');
                    const dock = document.querySelector('#pwa-home .ah-dock');
                    const bottom = document.querySelector('#pwa-home .ah-bottom');
                    const scroller = document.querySelector('#pwa-home .ah-view-answer');
                    const rows = [...document.querySelectorAll('#pwa-home .ah-summary-day .ah-day-upcoming .pwa-agenda-row')];
                    const more = document.querySelector('#pwa-home .ah-summary-day .ah-summary-more-btn');
                    const rowHeights = rows.map(r => Math.round(r.getBoundingClientRect().height));
                    const titleStyle = rows[0] ? getComputedStyle(rows[0].querySelector('.pwa-row-main')) : null;
                    const metaStyle = rows[0] ? getComputedStyle(rows[0].querySelector('.pwa-row-meta')) : null;
                    return {
                        rowCount: rows.length,
                        rowHeights,
                        moreText: more ? more.textContent.trim() : '',
                        hostBottom: host.getBoundingClientRect().bottom,
                        expandBottom: expand.getBoundingClientRect().bottom,
                        expandVisible: !expand.hidden,
                        dockTop: dock.getBoundingClientRect().top,
                        bottomTop: bottom.getBoundingClientRect().top,
                        hasScrollMore: scroller.classList.contains('has-scroll-more'),
                        padBottom: parseFloat(getComputedStyle(scroller).paddingBottom),
                        dockHeight: dock.getBoundingClientRect().height,
                        titleNowrap: titleStyle ? (titleStyle.whiteSpace === 'nowrap' && titleStyle.textOverflow === 'ellipsis') : false,
                        metaNowrap: metaStyle ? (metaStyle.whiteSpace === 'nowrap' && metaStyle.textOverflow === 'ellipsis') : false,
                    };
                }""")
                assert day_fit['rowCount'] == 4, f'day cap failed ({theme}): {day_fit}'
                assert day_fit['moreText'] == '2 more', f'day more button wrong ({theme}): {day_fit}'
                assert all(48 <= h <= 64 for h in day_fit['rowHeights']), f'compact row height out of range ({theme}): {day_fit}'
                assert day_fit['titleNowrap'] and day_fit['metaNowrap'], f'single-line ellipsis missing ({theme}): {day_fit}'
                assert day_fit['expandVisible'] is True, f'Show all hidden ({theme}): {day_fit}'
                assert day_fit['hostBottom'] <= day_fit['dockTop'] + 0.5, f'card host runs under ask field ({theme}): {day_fit}'
                assert day_fit['expandBottom'] <= day_fit['dockTop'] + 0.5, f'Show all runs under ask field ({theme}): {day_fit}'
                assert day_fit['expandBottom'] <= day_fit['bottomTop'] + 0.5, f'Show all runs under bottom bar ({theme}): {day_fit}'
                assert day_fit['hasScrollMore'] is False, f'Show all faded by scroll mask at rest ({theme}): {day_fit}'
                assert day_fit['padBottom'] >= day_fit['dockHeight'] + 14, f'scroll bottom padding too small ({theme}): {day_fit}'
                assert_skin(page, '#pwa-home', f'argyle-home-day-6rows-360-{theme}')

            # Clicking "2 more" opens the full Show all sheet
            page.evaluate("applyTheme('light')")
            page.locator('#pwa-home .ah-summary-day .ah-summary-more-btn').click()
            page.wait_for_selector('#pwa-home .ah-sheet-overlay', state='visible', timeout=5000)
            page.wait_for_selector('#pwa-home .ah-sheet-body .pwa-brief-schedule', timeout=5000)
            page.locator('#pwa-home .ah-sheet-close').click()
            page.wait_for_selector('#pwa-home .ah-sheet-overlay', state='hidden', timeout=5000)

            # Keyboard-open (300px) on answer view: answer view scrolls and bottom padding clears Show all above ask/tray
            kb_scroll = page.evaluate("""() => new Promise(resolve => {
                const input = document.querySelector('#pwa-home .ah-input');
                input.focus();
                Object.defineProperty(window.visualViewport, 'height', { configurable: true, get: () => 480 });
                Object.defineProperty(window.visualViewport, 'offsetTop', { configurable: true, get: () => 0 });
                window.visualViewport.dispatchEvent(new Event('resize'));
                requestAnimationFrame(() => requestAnimationFrame(() => {
                    const scroller = document.querySelector('#pwa-home .ah-view-answer');
                    const bottom = document.querySelector('#pwa-home .ah-bottom');
                    const dock = document.querySelector('#pwa-home .ah-dock');
                    const expand = document.querySelector('#pwa-home .ah-answer-card-frame .ah-card-expand');
                    scroller.scrollTop = scroller.scrollHeight;
                    const out = {
                        scrollable: scroller.scrollHeight > scroller.clientHeight,
                        scrollerBottom: scroller.getBoundingClientRect().bottom,
                        bottomTop: bottom.getBoundingClientRect().top,
                        dockTop: dock.getBoundingClientRect().top,
                        expandBottom: expand.getBoundingClientRect().bottom,
                        padBottom: parseFloat(getComputedStyle(scroller).paddingBottom),
                        dockHeight: dock.getBoundingClientRect().height,
                    };
                    delete window.visualViewport.height;
                    delete window.visualViewport.offsetTop;
                    window.visualViewport.dispatchEvent(new Event('resize'));
                    input.blur();
                    resolve(out);
                }));
            })""")
            assert kb_scroll['scrollable'] is True, f'answer view did not scroll with keyboard open: {kb_scroll}'
            assert kb_scroll['scrollerBottom'] <= kb_scroll['bottomTop'] + 0.5, f'scroller ran behind bottom bar: {kb_scroll}'
            assert kb_scroll['expandBottom'] <= kb_scroll['bottomTop'] + 0.5, f'Show all stayed under tray/ask after scroll: {kb_scroll}'
            assert kb_scroll['padBottom'] >= kb_scroll['dockHeight'] + 14, f'keyboard bottom padding too small: {kb_scroll}'
            page.evaluate('delete window.pwaNow; pwaRenderBrief(true);')
            page.set_viewport_size({'width': 390, 'height': 844})
            page.wait_for_timeout(120)

            # Unplanned Dinner hides Show all
            def stub_unplanned_meal(route):
                route.fulfill(json={'date': DAY, 'planned': False, 'dishes': [], 'hands_on_mins': None})
            page.route('**/api/argyle/meal*', stub_unplanned_meal)
            page.locator('#pwa-home .ah-input').fill("What's for dinner?")
            page.locator('#pwa-home .ah-input').press('Enter')
            page.wait_for_selector('#pwa-home .ah-meal-empty', state='visible', timeout=5000)
            page.wait_for_timeout(100)
            assert not page.locator('#pwa-home .ah-answer-card-frame .ah-card-expand').is_visible(), 'unplanned Dinner should hide Show all'
            page.unroute('**/api/argyle/meal*', stub_unplanned_meal)

            # 4. Full app via App icon button and Back returns to Argyle home
            page.locator('#pwa-home .ah-fullapp-btn').click()
            page.wait_for_function("PwaHome.isOpen() === false", timeout=5000)
            assert not page.locator('#pwa-home').is_visible(), 'Argyle home stayed visible after App button'
            assert page.locator('#pwa-tab-bar').is_visible(), 'tab bar did not return in full app'
            assert page.locator('#myday-content .pwa-brief-schedule').count() == 1

            page.go_back()
            page.wait_for_function("PwaHome.isOpen() === true", timeout=5000)
            assert page.locator('#pwa-home').is_visible(), 'Back did not return to Argyle home'
            assert not page.locator('#pwa-tab-bar').is_visible(), 'tab bar visible after Back to Argyle home'

            # 4b. Tray on focus -> keyboard visualViewport rides above 300px keyboard -> tap Chores chip -> dismiss
            assert not page.locator('#pwa-home .ah-tray').is_visible()
            page.locator('#pwa-home .ah-input').focus()
            page.wait_for_selector('#pwa-home .ah-tray', state='visible', timeout=5000)
            assert page.locator('#pwa-home .ah-chips').is_visible()

            # VisualViewport keyboard simulation at 390x844 (544px visible -> 300px keyboard)
            kb_metrics = page.evaluate("""() => new Promise(resolve => {
                Object.defineProperty(window.visualViewport, 'height', { configurable: true, get: () => 544 });
                Object.defineProperty(window.visualViewport, 'offsetTop', { configurable: true, get: () => 0 });
                window.visualViewport.dispatchEvent(new Event('resize'));
                requestAnimationFrame(() => requestAnimationFrame(() => {
                    const home = document.getElementById('pwa-home');
                    const tray = document.querySelector('#pwa-home .ah-tray').getBoundingClientRect();
                    const dock = document.querySelector('#pwa-home .ah-dock').getBoundingClientRect();
                    const stage = document.querySelector('#pwa-home .ah-view-greeting').getBoundingClientRect();
                    resolve({
                        kb: home.style.getPropertyValue('--ah-kb').trim(),
                        kbClass: home.classList.contains('ah-kb-open'),
                        trayBottom: tray.bottom,
                        dockTop: dock.top,
                        dockBottom: dock.bottom,
                        stageBottom: stage.bottom,
                        trayTop: tray.top,
                    });
                }));
            })""")
            assert kb_metrics['kb'] == '300px' and kb_metrics['kbClass'] is True, f'keyboard var/class missing: {kb_metrics}'
            assert kb_metrics['trayBottom'] <= kb_metrics['dockTop'] + 0.5, f'tray overlaps dock: {kb_metrics}'
            assert kb_metrics['dockBottom'] <= 544 + 1, f'dock sits under 300px keyboard: {kb_metrics}'
            assert kb_metrics['stageBottom'] <= kb_metrics['trayTop'] + 0.5, f'stage overlaps tray: {kb_metrics}'
            page.evaluate("""() => {
                delete window.visualViewport.height;
                delete window.visualViewport.offsetTop;
                window.visualViewport.dispatchEvent(new Event('resize'));
            }""")
            page.wait_for_function("document.getElementById('pwa-home').style.getPropertyValue('--ah-kb').trim() === '0px'", timeout=3000)

            for theme in ('light', 'dark'):
                page.evaluate('applyTheme(' + json.dumps(theme) + ')')
                page.wait_for_timeout(100)
                assert_skin(page, '#pwa-home', 'argyle-home-tray-focus-' + theme)
                shot(output, f'argyle-home-tray-focus-{theme}.png', page)
            page.evaluate("applyTheme('light')")
            page.wait_for_timeout(100)
            page.locator('#pwa-home .ah-chip[data-ask="Chores"]').click()
            page.wait_for_selector('#pwa-home .ah-summary-chores', timeout=10000)
            page.wait_for_selector('#pwa-home .ah-tray', state='hidden', timeout=5000)
            assert page.locator('#chores-content').count() == 1
            assert page.locator('#pwa-home .ah-summary-chores .pwa-seg').count() == 0, 'chores summary should have no tabs'
            assert not page.locator('#pwa-home .ah-card-host .ah-fallback-card').count()
            assert_skin(page, '#pwa-home', 'argyle-home-chores-light')
            shot(output, 'argyle-home-chores-light.png', page)

            # Dismiss by swipe down -> bare state (never recent view), dismissed card first in tray strip
            page.evaluate("""() => {
                const host = document.querySelector('#pwa-home .ah-card-host');
                const mk = (type, x, y) => {
                    const e = new Event(type, { bubbles: true, cancelable: true });
                    const pt = [{ identifier: 0, target: host, clientX: x, pageX: x, screenX: x, clientY: y, pageY: y, screenY: y }];
                    const list = type === 'touchend' ? [] : pt.slice();
                    const withItem = a => Object.assign(a, { item: i => a[i] || null });
                    Object.defineProperty(e, 'touches', { value: withItem(list) });
                    Object.defineProperty(e, 'targetTouches', { value: withItem(list.slice()) });
                    Object.defineProperty(e, 'changedTouches', { value: withItem(pt) });
                    host.dispatchEvent(e);
                };
                mk('touchstart', 190, 320);
                mk('touchend', 192, 420);
            }""")
            page.wait_for_function("document.getElementById('pwa-home').dataset.mode === 'greeting' && !document.getElementById('pwa-home').dataset.activeCard", timeout=5000)
            assert not page.locator('#pwa-home .ah-view-recent').is_visible(), 'recent view opened after dismiss'
            assert page.locator('#pwa-home .ah-input').get_attribute('placeholder') == 'Ask Argyle…'
            assert not page.locator('#pwa-home .ah-about-clear').is_visible()
            assert page.locator('#chores-container > #chores-content').count() == 1
            page.locator('#pwa-home .ah-input').focus()
            page.wait_for_selector('#pwa-home .ah-tray-tiles .ah-recent-tile', state='visible', timeout=5000)
            assert page.locator('#pwa-home .ah-tray-tiles .ah-recent-tile').first.get_attribute('data-card') == 'chores'
            page.locator('#pwa-home .ah-input').blur()
            page.wait_for_selector('#pwa-home .ah-tray', state='hidden', timeout=5000)

            # The real DM response path draws renderCard, and its Approve tap
            # still posts the proposal's own action in both home and Messages.
            replies = []
            proposal_posts = []
            page.route('**/api/channels/dm', lambda r: r.fulfill(json={'id':'home-test-dm'}))
            page.route('**/api/channels/home-test-dm/messages?*', lambda r: r.fulfill(json=replies))
            def answer(r):
                replies[:] = [
                    {'id':'home-user', 'sender_member_id':'avery', 'body':'Please help'},
                    {'id':'home-answer', 'sender_member_id':'argyle', 'body':'Please check this.',
                     'card': {'kind':'action_proposal', 'proposal_id':'home-proposal', 'status':'proposed',
                              'title':'Demo proposal', 'action_label':'Change', 'actions':[
                                  {'act':'approve','label':'Approve','style':'primary'},
                                  {'act':'dismiss','label':'Dismiss','style':'secondary'}]}}]
                r.fulfill(json=replies[0])
            page.route('**/api/channels/home-test-dm/messages', answer)
            def proposal(r):
                proposal_posts.append(r.request.post_data_json)
                r.fulfill(json={'status':'success'})
            page.route('**/api/action-proposals/home-proposal/act', proposal)
            page.locator('#pwa-home .ah-input').fill('Please help with a decision')
            with page.expect_response('**/api/channels/home-test-dm/messages'):
                page.locator('#pwa-home .ah-input').press('Enter')
            # Streams are stubbed out here, so deliver the channel event the app's stream would send.
            page.wait_for_timeout(100)
            page.evaluate("PwaHome.onStream('home-test-dm')")
            page.wait_for_selector('#pwa-home .ah-card-host button:has-text("Approve")', timeout=10000)
            for theme in ('light', 'dark'):
                page.evaluate('applyTheme(' + json.dumps(theme) + ')')
                page.wait_for_timeout(80)
                assert_skin(page, '#pwa-home', 'argyle-home-proposal-' + theme, raised='#pwa-home .ah-card-host')
                shot(output, 'argyle-home-proposal-' + theme + '.png', page)
            page.locator('#pwa-home .ah-card-host button:has-text("Approve")').click()
            page.wait_for_timeout(200)
            assert proposal_posts, 'Approve did not post its existing handler'

            # A phone handoff is one large, real anchor below the reply.
            phone_action = {'kind': 'route', 'label': 'Directions to Pretend Meadow',
                            'url': 'https://waze.com/ul?q=Pretend%20Meadow&navigate=yes'}
            def phone_answer(r):
                replies[:] = [
                    {'id': 'phone-user', 'sender_member_id': 'avery', 'body': 'Navigate to practice'},
                    {'id': 'phone-answer', 'sender_member_id': 'argyle', 'body': 'Your directions are ready.',
                     'device_action': phone_action},
                ]
                r.fulfill(json=replies[0])
            page.unroute('**/api/channels/home-test-dm/messages', answer)
            page.route('**/api/channels/home-test-dm/messages', phone_answer)
            page.locator('#pwa-home .ah-input').fill('Navigate to practice')
            with page.expect_response('**/api/channels/home-test-dm/messages'):
                page.locator('#pwa-home .ah-input').press('Enter')
            page.wait_for_timeout(100)
            page.evaluate("PwaHome.onStream('home-test-dm')")
            button = page.locator('#pwa-home .pwa-phone-action')
            button.wait_for(state='visible')
            assert button.count() == 1
            assert button.get_attribute('href') == phone_action['url']
            assert button.get_attribute('target') is None, 'maps should open from the same-page tap'
            assert button.inner_text().strip().endswith(phone_action['label'])
            bounds = button.bounding_box()
            assert bounds and bounds['height'] >= 48 and bounds['width'] >= 300, bounds
            for theme in ('light', 'dark'):
                page.evaluate('applyTheme(' + json.dumps(theme) + ')')
                assert_skin(page, '#pwa-home', 'argyle-phone-action-' + theme)
                shot(output, 'argyle-phone-action-' + theme + '.png', page)
            page.evaluate("applyTheme('light')")

            # 5. Built card reply -> Keep -> kept chip -> reopen calls refresh -> long-press removes
            built_card = {
                'kind': 'built_card',
                'header': {
                    'label': 'This week',
                    'title': 'Before the moonkite trip',
                    'line': 'Three open items and two rides left.',
                },
                'parts': [
                    {'type': 'number', 'value': '3', 'caption': 'open items left', 'bind': '0:count'},
                    {'type': 'facts', 'rows': [
                        {'label': 'Avery', 'value': '2 drives · 48 min', 'member': 'avery'},
                        {'label': 'Jordan', 'value': '1 drive · 24 min', 'member': 'jordan'},
                    ]},
                    {'type': 'list', 'items': [
                        {'text': 'Water the moonflowers', 'ref': {'kind': 'chore', 'id': 'demo-chore-0'}},
                        {'text': 'Pack rain coats'},
                    ]},
                    {'type': 'times', 'rows': [
                        {'time': '2:00 PM', 'title': 'Cloud orchestra'},
                        {'time': '5:00 PM', 'title': 'Paper comet workshop'},
                    ]},
                    {'type': 'people', 'members': ['avery', 'pip']},
                    {'type': 'note', 'text': 'Leave five minutes early for bridge traffic.'},
                ],
                'buttons': [
                    {'kind': 'open_card', 'label': 'Open lists', 'card': 'lists', 'params': {}},
                    {'kind': 'reply', 'label': 'Who is driving?', 'text': "Who's driving"},
                ],
                'sources': [{'tool': 'get_household_tasks', 'args': {}}],
                'as_of': NOW.isoformat(timespec='seconds'),
            }
            page.unroute('**/api/channels/home-test-dm/messages')
            def built_answer(r):
                replies[:] = [
                    {'id': 'home-user-2', 'sender_member_id': 'avery', 'body': 'What is left before the trip?'},
                    {'id': 'home-answer-2', 'sender_member_id': 'argyle',
                     'body': 'Here is what is left before the moonkite trip.',
                     'card': built_card},
                ]
                r.fulfill(json=replies[0])
            page.route('**/api/channels/home-test-dm/messages', built_answer)
            page.locator('#pwa-home .ah-input').fill('What is left before the trip?')
            with page.expect_response('**/api/channels/home-test-dm/messages'):
                page.locator('#pwa-home .ah-input').press('Enter')
            page.wait_for_timeout(100)
            page.evaluate("PwaHome.onStream('home-test-dm')")
            page.wait_for_selector('#pwa-home .ah-card-host .ah-built-card', timeout=10000)
            assert page.locator('#pwa-home .ah-bc-title').inner_text().strip() == 'Before the moonkite trip'
            assert page.locator('#pwa-home .ah-bc-tick').count() == 1
            assert page.locator('#pwa-home .ah-bc-asof').inner_text().strip().startswith('as of ')
            assert page.locator('#pwa-home .ah-bc-keep-btn').inner_text().strip() == 'Keep'

            # Ellipsis CSS on .ah-input (and ::placeholder) and .ah-asked-faint so long placeholders/asks don't clip mid-word
            ellipsis_css = page.evaluate("""() => {
                const inpEl = document.querySelector('#pwa-home .ah-input');
                const inp = getComputedStyle(inpEl);
                const ph = getComputedStyle(inpEl, '::placeholder');
                const faint = getComputedStyle(document.querySelector('#pwa-home .ah-asked-faint'));
                return {
                    inp: { textOverflow: inp.textOverflow, overflow: inp.overflow, whiteSpace: inp.whiteSpace },
                    ph: { textOverflow: ph.textOverflow, overflow: ph.overflow, whiteSpace: ph.whiteSpace },
                    faint: { textOverflow: faint.textOverflow, overflow: faint.overflow, whiteSpace: faint.whiteSpace },
                };
            }""")
            assert ellipsis_css['inp']['textOverflow'] == 'ellipsis' and ellipsis_css['inp']['overflow'] in ('hidden', 'clip') and ellipsis_css['inp']['whiteSpace'] == 'nowrap', f'input ellipsis styles missing: {ellipsis_css}'
            assert ellipsis_css['ph']['textOverflow'] == 'ellipsis' and ellipsis_css['ph']['overflow'] in ('hidden', 'clip'), f'placeholder ellipsis styles missing: {ellipsis_css}'
            assert ellipsis_css['faint']['textOverflow'] == 'ellipsis' and ellipsis_css['faint']['overflow'] == 'hidden' and ellipsis_css['faint']['whiteSpace'] == 'nowrap', f'faint ellipsis styles missing: {ellipsis_css}'

            for theme in ('light', 'dark'):
                page.evaluate('applyTheme(' + json.dumps(theme) + ')')
                page.wait_for_timeout(120)
                assert_skin(page, '#pwa-home', 'argyle-home-built-' + theme)
                shot(output, 'argyle-home-built-' + theme + '.png', page)
            page.set_viewport_size({'width': 360, 'height': 780})
            page.wait_for_timeout(120)
            assert_skin(page, '#pwa-home', 'argyle-home-built-dark-360')
            page.evaluate("applyTheme('light')")
            page.wait_for_timeout(120)
            assert_skin(page, '#pwa-home', 'argyle-home-built-light-360')
            page.set_viewport_size({'width': 390, 'height': 844})
            page.wait_for_timeout(100)

            # Keep -> real POST /api/me/kept_cards -> button turns to "Kept" & kept chip/tile appear in tray
            with page.expect_response('**/api/me/kept_cards') as keep_resp:
                page.locator('#pwa-home .ah-bc-keep-btn').click()
            assert keep_resp.value.status == 200
            page.wait_for_function("document.querySelector('#pwa-home .ah-bc-keep-btn')?.textContent === 'Kept'", timeout=5000)
            page.locator('#pwa-home .ah-input').focus()
            page.wait_for_selector('#pwa-home .ah-chip-kept', state='visible', timeout=5000)
            assert 'Before the moonkite trip' in page.locator('#pwa-home .ah-chip-kept').first.inner_text()
            page.wait_for_selector('#pwa-home .ah-kept-tile', state='visible', timeout=5000)
            for theme in ('light', 'dark'):
                page.evaluate('applyTheme(' + json.dumps(theme) + ')')
                page.wait_for_timeout(100)
                assert_skin(page, '#pwa-home', 'argyle-home-kept-tray-' + theme)
            page.evaluate("applyTheme('light')")
            page.wait_for_timeout(100)

            # Reopen via kept chip -> draws immediately and POSTs refresh
            with page.expect_response('**/api/me/kept_cards/*/refresh') as refresh_resp:
                page.locator('#pwa-home .ah-chip-kept').first.click()
            assert refresh_resp.value.status == 200
            page.wait_for_selector('#pwa-home .ah-card-host .ah-built-card', timeout=5000)

            # Long-press kept chip in tray (500ms) -> opens confirm sheet -> Remove sends DELETE
            page.locator('#pwa-home .ah-input').focus()
            page.wait_for_selector('#pwa-home .ah-chip-kept', state='visible', timeout=5000)
            chip = page.locator('#pwa-home .ah-chip-kept').first
            box = chip.bounding_box()
            assert box, 'kept chip has no bounding box'
            page.mouse.move(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
            page.mouse.down()
            page.wait_for_timeout(600)
            page.mouse.up()
            page.wait_for_selector('.pwa-prompt-overlay .pwa-sheet', state='visible', timeout=5000)
            assert 'Remove this card?' in page.locator('.pwa-prompt-overlay .pwa-sheet').inner_text()
            for theme in ('light', 'dark'):
                page.evaluate('applyTheme(' + json.dumps(theme) + ')')
                page.wait_for_timeout(100)
                assert_skin(page, '.pwa-prompt-overlay .pwa-sheet', 'argyle-home-remove-sheet-' + theme)
            page.evaluate("applyTheme('light')")
            page.wait_for_timeout(100)
            with page.expect_response('**/api/me/kept_cards/*') as del_resp:
                page.locator('.pwa-prompt-overlay [data-yes]').click()
            assert del_resp.value.request.method == 'DELETE' and del_resp.value.status == 200
            page.wait_for_function("document.querySelectorAll('#pwa-home .ah-chip-kept').length === 0", timeout=5000)
            assert storage.list_kept_cards('avery') == []

            # 6. About in the field: placeholder + in-field x with a card, gone after x, and ask omits context
            page.locator('#pwa-home .ah-input').focus()
            page.wait_for_selector('#pwa-home .ah-chip[data-ask="Chores"]', state='visible', timeout=5000)
            page.locator('#pwa-home .ah-chip[data-ask="Chores"]').click()
            page.wait_for_selector('#pwa-home .ah-summary-chores', timeout=10000)
            assert not page.locator('#pwa-home .ah-about').is_visible(), 'legacy About bar should stay hidden'
            assert page.locator('#pwa-home .ah-input').get_attribute('placeholder') == 'Ask about chores…'
            clear_btn = page.locator('#pwa-home .ah-about-clear')
            assert clear_btn.is_visible(), 'in-field clear x not visible with Chores card up'
            assert clear_btn.get_attribute('aria-label') == 'Stop asking about this card'
            clear_box = clear_btn.bounding_box()
            assert clear_box and round(clear_box['width']) >= 44 and round(clear_box['height']) >= 44, clear_box

            posted_bodies = []
            page.unroute('**/api/channels/home-test-dm/messages')
            offer_card = {
                'kind': 'app_card',
                'card': 'day',
                'params': {'date': DAY},
                'title': 'Your day',
                'offer': {
                    'label': 'Ask Jordan to cover practice?',
                    'action_type': 'ask_deal',
                    'summary': 'Ask Jordan to cover Moonkite team practice',
                    'payload': {'event_id': 'demo-0-0'},
                },
            }

            def offer_dm_answer(r):
                body_json = r.request.post_data_json
                posted_bodies.append(body_json)
                replies[:] = [
                    {'id': f'home-user-t11-{len(posted_bodies)}', 'sender_member_id': 'avery',
                     'body': body_json.get('body', '')},
                    {'id': f'home-answer-t11-{len(posted_bodies)}', 'sender_member_id': 'argyle',
                     'body': 'Jordan looks free to help with practice.',
                     'card': offer_card},
                ]
                r.fulfill(json=replies[0])

            page.route('**/api/channels/home-test-dm/messages', offer_dm_answer)

            # Clear About context with x -> hidden, placeholder resets, next ask sends NO context
            clear_btn.click()
            page.wait_for_selector('#pwa-home .ah-about-clear', state='hidden', timeout=5000)
            assert page.locator('#pwa-home .ah-input').get_attribute('placeholder') == 'Ask Argyle…'
            page.locator('#pwa-home .ah-input').fill('Can Jordan cover practice?')
            with page.expect_response('**/api/channels/home-test-dm/messages'):
                page.locator('#pwa-home .ah-input').press('Enter')
            assert 'context' not in posted_bodies[-1], f'context sent after x clear: {posted_bodies[-1]}'

            # 7. Offer suggestion: line + offer button + quiet see-link -> sheet -> stubbed /api/me/card_offer -> outcome
            page.wait_for_timeout(100)
            page.evaluate("PwaHome.onStream('home-test-dm')")
            page.wait_for_selector('#pwa-home .ah-beat-offer .ah-offer-btn', state='visible', timeout=10000)
            assert page.locator('#pwa-home .ah-beat-offer .ah-offer-btn').inner_text().strip() == 'Ask Jordan to cover practice?'
            assert page.locator('#pwa-home .ah-see-card-link').is_visible(), 'see-card link missing on offer suggestion'
            assert not page.locator('#pwa-home .ah-card-host').is_visible(), 'card host should be tucked behind see-link while offer is pending'
            # New card on screen brought About placeholder + x back
            assert page.locator('#pwa-home .ah-about-clear').is_visible()
            assert page.locator('#pwa-home .ah-input').get_attribute('placeholder') == 'Ask about your day…'
            for theme in ('light', 'dark'):
                page.evaluate('applyTheme(' + json.dumps(theme) + ')')
                page.wait_for_timeout(100)
                assert_skin(page, '#pwa-home', 'argyle-home-offer-btn-' + theme)
                shot(output, 'argyle-home-offer-btn-' + theme + '.png', page)
            page.evaluate("applyTheme('light')")
            page.wait_for_timeout(100)

            # Tapping see <title> > opens the bottom sheet with the mounted day card
            page.locator('#pwa-home .ah-see-card-link').click()
            page.wait_for_selector('#pwa-home .ah-sheet-overlay', state='visible', timeout=5000)
            assert page.locator('#pwa-home .ah-sheet-body .pwa-brief-schedule').is_visible()
            page.locator('#pwa-home .ah-sheet-close').click()
            page.wait_for_selector('#pwa-home .ah-sheet-overlay', state='hidden', timeout=5000)

            offer_posts = []
            def stub_card_offer(r):
                payload = r.request.post_data_json
                offer_posts.append(payload)
                outcome = {'status': 'done', 'message': 'Asked Jordan to cover practice.', 'proposal_id': 'prop-live-1'}
                updated = dict(offer_card, offer=dict(offer_card['offer'], outcome=outcome))
                r.fulfill(json={'outcome': outcome, 'card': updated})

            page.route('**/api/me/card_offer', stub_card_offer)
            with page.expect_response('**/api/me/card_offer') as offer_resp:
                page.locator('#pwa-home .ah-beat-offer .ah-offer-btn').click()
            assert offer_resp.value.status == 200
            assert len(offer_posts) == 1 and offer_posts[0]['message_id'] == f'home-answer-t11-{len(posted_bodies)}'
            page.wait_for_selector('#pwa-home .ah-beat-offer .ah-offer-outcome.is-done', state='visible', timeout=5000)
            assert page.locator('#pwa-home .ah-beat-offer .ah-offer-btn').count() == 0
            assert page.locator('#pwa-home .ah-beat-offer .ah-offer-outcome').inner_text().strip() == 'Asked Jordan to cover practice.'
            assert not page.locator('#pwa-home .ah-see-card-link').is_visible()
            assert page.locator('#pwa-home .ah-card-host').is_visible()
            for theme in ('light', 'dark'):
                page.evaluate('applyTheme(' + json.dumps(theme) + ')')
                page.wait_for_timeout(100)
                assert_skin(page, '#pwa-home', 'argyle-home-offer-done-' + theme)
                shot(output, 'argyle-home-offer-done-' + theme + '.png', page)
            page.evaluate("applyTheme('light')")
            page.wait_for_timeout(100)

            # 8. Notification landing: /app?card=day&card_date=<today> with Argyle home on -> card up, URL stripped
            page.goto(served.url(f'app?card=day&card_date={DAY}&keep=1#notif'), wait_until='domcontentloaded')
            page.wait_for_selector('#pwa-home[data-mode="answer"]', state='visible', timeout=10000)
            page.wait_for_selector('#pwa-home .ah-card-host .ah-summary-day', timeout=10000)
            assert (page.locator('#pwa-home .ah-beat-label').text_content() or '').strip() == 'From a notification'
            assert not page.locator('#pwa-home .ah-beat-label').is_visible()
            assert page.locator('#pwa-home .ah-about-clear').is_visible()
            assert page.locator('#pwa-home .ah-input').get_attribute('placeholder') == 'Ask about your day…'
            landed_loc = page.evaluate('({search: location.search, hash: location.hash, recent: PwaHome.recent().map(r => r.card)})')
            assert landed_loc['search'] == '?keep=1', f'card params not stripped: {landed_loc}'
            assert landed_loc['hash'] == '#notif', f'hash lost: {landed_loc}'
            assert 'day' in landed_loc['recent'], f'notification card missing from recent: {landed_loc}'
            for theme in ('light', 'dark'):
                page.evaluate('applyTheme(' + json.dumps(theme) + ')')
                page.wait_for_timeout(100)
                assert_skin(page, '#pwa-home', 'argyle-home-notif-' + theme)
                shot(output, 'argyle-home-notif-' + theme + '.png', page)
            page.evaluate("applyTheme('light')")

            # 9. Conversation-mode follow-up listen keeps the card on screen (390 & 360, light & dark)
            # Keep the fake mic from auto-finishing on Chromium's synthetic tone while checking themes/viewports.
            page.evaluate("""() => {
                if (window.ChauffeurPhoneVoice) {
                    window.ChauffeurPhoneVoice.PAUSE_MS = 60000;
                    window.ChauffeurPhoneVoice.NO_SPEECH_MS = 60000;
                }
            }""")
            voice_log = {'starts': 0, 'cancels': 0, 'runs': 0, 'speeches': 0}
            voice_wav = _silent_wav(120)
            replies[:] = []
            held_speech = []

            def _measure_answer_layout():
                return page.evaluate("""() => {
                    const rect = sel => {
                        const el = document.querySelector(sel);
                        if (!el) return null;
                        const r = el.getBoundingClientRect();
                        return {top: r.top, height: r.height};
                    };
                    return {
                        card: rect('#pwa-home .ah-view-answer .ah-card-host'),
                        chores: rect('#pwa-home .ah-card-host .ah-summary-chores'),
                        beat: rect('#pwa-home .ah-beat-text'),
                        asked: rect('#pwa-home .ah-asked-faint'),
                    };
                }""")

            def stub_voice(route):
                url = route.request.url
                if url.endswith('/api/app-voice/start'):
                    voice_log['starts'] += 1
                    req_id = f'voice-live-{voice_log["starts"]}'
                    route.fulfill(json={
                        'request_id': req_id,
                        'channel': {'id': 'home-test-dm', 'member_ids': ['avery', 'argyle']},
                    })
                elif url.endswith('/audio'):
                    route.fulfill(json={'transcript': 'Show my chores'})
                elif url.endswith('/run'):
                    voice_log['runs'] += 1
                    replies[:] = [
                        {'id': 'voice-u1', 'sender_member_id': 'avery', 'body': 'Show my chores'},
                        {'id': 'voice-a1', 'sender_member_id': 'argyle',
                         'body': 'Here are your chores.',
                         'card': {'kind': 'app_card', 'card': 'chores', 'params': {}, 'title': 'Chores'}},
                    ]
                    route.fulfill(json={
                        'reply': 'Here are your chores.',
                        'speech': 'I put that on your screen.',
                        'speech_safe': False,
                        'continue_conversation': True,
                        'channel_id': 'home-test-dm',
                        'request_id': f'voice-live-{voice_log["starts"]}',
                    })
                elif url.endswith('/speech'):
                    voice_log['speeches'] += 1
                    held_speech.append(route)
                elif url.endswith('/cancel'):
                    voice_log['cancels'] += 1
                    route.fulfill(json={'status': 'stopped'})
                else:
                    route.continue_()

            page.route('**/api/app-voice/**', stub_voice)
            page.locator('#pwa-home .ah-mic-btn').click()
            page.wait_for_selector('#pwa-home[data-mode="listening"]', state='visible', timeout=10000)
            page.wait_for_function(
                "!document.querySelector('#pwa-home .ah-listen-send')?.disabled",
                timeout=10000,
            )
            page.locator('#pwa-home .ah-listen-send').click()

            # Wait for the card reply BEFORE the automatic conversation-mode follow-up listen starts
            page.wait_for_selector('#pwa-home[data-mode="answer"]', state='visible', timeout=10000)
            page.wait_for_selector('#pwa-home .ah-card-host .ah-summary-chores', state='visible', timeout=10000)
            page.wait_for_function(
                "() => (document.querySelector('#pwa-home .ah-beat-text')?.textContent || '').trim() === 'Here are your chores.'"
                " && (document.querySelector('#pwa-home .ah-asked-faint')?.textContent || '').trim() === 'Show my chores'",
                timeout=10000,
            )
            assert not page.locator('#pwa-home .ah-inline-listen').is_visible(), 'inline strip visible before continuation'

            view_matrix = (
                ({'width': 390, 'height': 844}, 'light'),
                ({'width': 390, 'height': 844}, 'dark'),
                ({'width': 360, 'height': 780}, 'light'),
            )
            before_rects = {}
            for vp, theme in view_matrix:
                page.set_viewport_size(vp)
                page.evaluate('applyTheme(' + json.dumps(theme) + ')')
                page.wait_for_timeout(120)
                before_rects[(vp['width'], theme)] = _measure_answer_layout()

            page.set_viewport_size({'width': 390, 'height': 844})
            page.evaluate("applyTheme('light')")
            page.wait_for_timeout(80)
            assert held_speech, 'expected /speech request before continuation'
            held_speech.pop(0).fulfill(status=200, content_type='audio/wav', body=voice_wav)

            # Now wait for the automatic conversation-mode follow-up listen
            page.wait_for_function(
                "window.ChauffeurPhoneVoice && window.ChauffeurPhoneVoice.state === 'listening'"
                " && window.ChauffeurPhoneVoice.continuing === true",
                timeout=10000,
            )
            page.wait_for_selector('#pwa-home .ah-inline-listen', state='visible', timeout=5000)
            assert voice_log['starts'] == 2 and voice_log['speeches'] == 1, voice_log
            assert page.evaluate("document.getElementById('pwa-home').dataset.mode") == 'answer'
            assert not page.locator('#pwa-home .ah-view-listening').is_visible()
            assert page.locator('#pwa-home .ah-card-host .ah-summary-chores').is_visible()
            assert page.locator('#pwa-home .ah-inline-listen-status').inner_text().strip() == 'Listening…'
            assert page.locator('#pwa-home .ah-asked-faint').inner_text().strip() == 'Show my chores'
            for sel in ('#pwa-home .ah-inline-listen-cancel', '#pwa-home .ah-inline-listen-send'):
                b = page.locator(sel).bounding_box()
                assert b and round(b['height']) >= 44 and round(b['width']) >= 44, (sel, b)

            # Check contrast, overflow, positions & stills across 390 light/dark and 360 light while listening
            during_rects = {}
            for vp, theme, sname in (
                ({'width': 390, 'height': 844}, 'light', 'card-listening-390-light.png'),
                ({'width': 390, 'height': 844}, 'dark', 'card-listening-390-dark.png'),
                ({'width': 360, 'height': 780}, 'light', 'card-listening-360-light.png'),
            ):
                page.set_viewport_size(vp)
                page.evaluate('applyTheme(' + json.dumps(theme) + ')')
                page.wait_for_timeout(120)
                assert page.locator('#pwa-home .ah-card-host .ah-summary-chores').is_visible()
                assert page.locator('#pwa-home .ah-inline-listen').is_visible()
                during_rects[(vp['width'], theme)] = _measure_answer_layout()
                assert_skin(page, '#pwa-home', f'card-stays-listening-{vp["width"]}-{theme}')
                shot(card_stays_out, sname, page)

            # Cancel keeps the card visible and hides the strip
            page.set_viewport_size({'width': 390, 'height': 844})
            page.evaluate("applyTheme('light')")
            page.wait_for_timeout(80)
            page.locator('#pwa-home .ah-inline-listen-cancel').click()
            page.wait_for_selector('#pwa-home .ah-inline-listen', state='hidden', timeout=5000)
            assert page.evaluate("document.getElementById('pwa-home').dataset.mode") == 'answer'
            assert page.locator('#pwa-home .ah-card-host .ah-summary-chores').is_visible()
            assert page.locator('#pwa-home .ah-asked-faint').inner_text().strip() == 'Show my chores'
            assert voice_log['cancels'] >= 1, voice_log

            after_rects = {}
            for vp, theme, sname in (
                ({'width': 390, 'height': 844}, 'light', 'card-after-cancel-390-light.png'),
                ({'width': 390, 'height': 844}, 'dark', 'card-after-cancel-390-dark.png'),
                ({'width': 360, 'height': 780}, 'light', 'card-after-cancel-360-light.png'),
            ):
                page.set_viewport_size(vp)
                page.evaluate('applyTheme(' + json.dumps(theme) + ')')
                page.wait_for_timeout(120)
                assert page.locator('#pwa-home .ah-card-host .ah-summary-chores').is_visible()
                assert not page.locator('#pwa-home .ah-inline-listen').is_visible()
                after_rects[(vp['width'], theme)] = _measure_answer_layout()
                assert_skin(page, '#pwa-home', f'card-stays-after-cancel-{vp["width"]}-{theme}')
                shot(card_stays_out, sname, page)

            if card_stays_out:
                print('  card-stays rects:', json.dumps({
                    f'{w}-{t}': {
                        'before': before_rects[(w, t)],
                        'during': during_rects[(w, t)],
                        'after': after_rects[(w, t)],
                    }
                    for vp, t in view_matrix for w in (vp['width'],)
                }))

            for vp, theme in view_matrix:
                key = (vp['width'], theme)
                for part in ('card', 'chores', 'beat', 'asked'):
                    b_rect = before_rects[key][part]
                    d_rect = during_rects[key][part]
                    a_rect = after_rects[key][part]
                    assert b_rect and d_rect and a_rect, (key, part, b_rect, d_rect, a_rect)
                    for metric in ('top', 'height'):
                        vals = (b_rect[metric], d_rect[metric], a_rect[metric])
                        assert max(vals) - min(vals) <= 1.0, (
                            f'{key} {part}.{metric} shifted across before/during/after: '
                            f'before={vals[0]:.2f}, during={vals[1]:.2f}, after={vals[2]:.2f}'
                        )

            # Hold-to-talk on the compact orb still opens the full listening view unchanged
            page.set_viewport_size({'width': 390, 'height': 844})
            page.evaluate("applyTheme('light')")
            page.wait_for_timeout(80)
            page.evaluate("""() => {
                const orb = document.querySelector('#pwa-home .ah-orb-compact');
                const e = new PointerEvent('pointerdown', { bubbles: true, pointerId: 11, isPrimary: true, button: 0 });
                orb.dispatchEvent(e);
            }""")
            page.wait_for_selector('#pwa-home[data-mode="listening"]', state='visible', timeout=5000)
            page.wait_for_function(
                "!document.querySelector('#pwa-home .ah-listen-send')?.disabled",
                timeout=10000,
            )
            assert page.locator('#pwa-home .ah-view-listening').is_visible()
            assert not page.locator('#pwa-home .ah-inline-listen').is_visible()
            for vp, theme, sname in (
                ({'width': 390, 'height': 844}, 'light', 'hold-listening-390-light.png'),
                ({'width': 390, 'height': 844}, 'dark', 'hold-listening-390-dark.png'),
                ({'width': 360, 'height': 780}, 'light', 'hold-listening-360-light.png'),
            ):
                page.set_viewport_size(vp)
                page.evaluate('applyTheme(' + json.dumps(theme) + ')')
                page.wait_for_timeout(120)
                assert_skin(page, '#pwa-home', f'hold-listening-{vp["width"]}-{theme}')
                shot(card_stays_out, sname, page)
            page.set_viewport_size({'width': 390, 'height': 844})
            page.evaluate("applyTheme('light')")
            page.locator('#pwa-home .ah-listen-cancel').click()
            page.wait_for_selector('#pwa-home[data-mode="answer"]', state='visible', timeout=5000)
            page.unroute('**/api/app-voice/**', stub_voice)

            errors = list(served.errors())
            assert not errors and not failed_assets and not bad_responses, (errors, failed_assets, bad_responses)
            print('  ok    test_pwa_argyle_home_live')
    finally:
        served.stop()


if __name__ == '__main__':
    run()
