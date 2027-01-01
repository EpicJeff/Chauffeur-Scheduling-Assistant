"""The house question card in the served phone app (Playwright, invented questions).

A notification link opens its question; one tap sends one answer and the result
stays on screen; the greeting leads with an urgent question and keeps still
while its result is being read; a PIN refusal is answered with the phone's own
PIN step. Light and dark, no sideways overflow.

Run from chauffeur/:  python tests/test_pwa_house_ask_live.py
Optional PWA_REVIEW_OUTPUT writes screenshots.
"""
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

import test_pwa_argyle_home_live as home

GARAGE = {'id': 'ask-garage', 'check_id': 'c1', 'state': 'open', 'importance': 'urgent', 'kind': 'question',
          'text': 'Every phone I can see is out and the garage door has been open 6 minutes.',
          'result': None, 'auto': False, 'answer': None, 'answered_by': None, 'opened_ts': 2, 'always_tell': True,
          'buttons': [
              {'answer': 'do', 'label': 'Close Garage door', 'effect': 'Closes it now and checks that it shut.'},
              {'answer': 'always', 'label': 'Always do this', 'effect': 'Does this now and once each time this situation returns.'},
              {'answer': 'not_now', 'label': 'Not this time', 'effect': 'Stays quiet until this situation ends.'},
              {'answer': 'never', 'label': "Don't ask again", 'effect': 'Retires this check and never asks about it again.'}]}


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def run():
    home.ha_api.get_states = lambda *a, **kw: []
    home.ha_api.get_state = lambda *a, **kw: None
    import main

    @asynccontextmanager
    async def quiet(app):
        yield
    main.app.router.lifespan_context = quiet
    seeded = {}
    served = home.live_app(lambda: seeded.update(home.seed()))
    if served is None:
        return
    output = os.environ.get('PWA_REVIEW_OUTPUT')
    if output:
        Path(output).mkdir(parents=True, exist_ok=True)
    state = {'asks': [dict(GARAGE)], 'posts': [], 'refuse': False}

    def handle(route):
        if route.request.method == 'POST':
            body = json.loads(route.request.post_data)
            assert route.request.url.split('/api/')[1] == 'house-watch/asks/'+GARAGE['id']+'/answer'
            assert body == {'answer': state.get('expected_answer','do')}
            state['posts'].append(body)
            if state['refuse']:
                state['refuse'] = False
                return route.fulfill(status=403, json={'detail': 'Enter your PIN to confirm who you are.', 'needs': 'pin'})
            state['asks'] = [{**GARAGE, 'state': 'answered', 'answer': body['answer'], 'answered_by': 'Quill', 'buttons': []}]
            return route.fulfill(json={**state['asks'][0], 'message': 'I have sent it. You will hear if it is not confirmed.'})
        return route.fulfill(json={'asks': state['asks']})

    with served.browser() as page:
        page.route('**/api/house-watch/asks**', handle)
        home.boot(served, page, seeded)

        def theme(name):
            page.evaluate("t => { localStorage.setItem('chauffeur_theme', t); document.documentElement.setAttribute('data-theme', t); }", name)

        def readable(label):
            # Colour of each button's words against the solid colour behind them.
            worst = page.evaluate('''() => { const c = document.createElement('canvas').getContext('2d', {willReadFrequently: true});
                const rgb = (...layers) => { c.fillStyle = '#808080'; c.fillRect(0, 0, 1, 1);
                    for (const l of layers) { c.fillStyle = l; c.fillRect(0, 0, 1, 1); } return [...c.getImageData(0, 0, 1, 1).data].slice(0, 3); };
                const lum = v => { const [r, g, b] = v.map(x => (x /= 255) <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4); return .2126 * r + .7152 * g + .0722 * b; };
                return Math.min(...[...document.querySelectorAll('.ah-house-answer-primary')].map(b => { const s = getComputedStyle(b);
                    const back = lum(rgb(s.backgroundColor)), front = lum(rgb(s.backgroundColor, s.color));
                    return (Math.max(back, front) + .05) / (Math.min(back, front) + .05); })); }''')
            check(worst >= 4.5, f'{label}: main button contrast {worst:.1f}')

        def open_link():
            page.goto(served.url('app?card=house_ask&card_id=ask-garage'), wait_until='domcontentloaded')
            page.wait_for_selector('.ah-house-question', state='visible', timeout=15000)
            page.wait_for_timeout(500)

        def wide(label):
            over = page.evaluate('() => document.documentElement.scrollWidth - innerWidth')
            check(over <= 0, f'{label} overflows by {over}px')

        # Without Argyle home the same link opens the question as its own screen.
        open_link()
        check(page.locator('[data-screen="house-ask"] .ah-house-answer').count() == 4, 'no question without Argyle home')
        wide('screen')
        home.shot(output, 'screen.png', page)
        page.locator('[data-screen="house-ask"] .pwa-back').click()
        page.wait_for_selector('[data-screen="house-ask"]', state='detached')
        home.storage.update_member('avery', {'argyle_home': True})

        open_link()
        check(page.locator('#pwa-home .ah-house-question').count() == 1, 'the link did not open in Argyle home')
        check('garage door has been open 6 minutes' in page.locator('.ah-house-question-text').first.inner_text(), 'question missing')
        buttons = page.locator('.ah-house-answer')
        check(buttons.count() == 4, f'{buttons.count()} buttons')
        check(all(b['height'] >= 44 for b in (buttons.nth(i).bounding_box() for i in range(4))), 'a button is too small to tap')
        wide('question')
        home.shot(output, 'ask-light.png', page)
        readable('light')
        theme('dark')
        page.wait_for_timeout(400)
        readable('dark')
        home.shot(output, 'ask-dark.png', page)
        theme('light')

        buttons.nth(0).click()
        page.wait_for_function("() => document.querySelector('.ah-house-status').textContent.includes('I have sent it')")
        check([p['answer'] for p in state['posts']] == ['do'], f'posts: {state["posts"]}')
        state['asks'][0]['result'] = 'Garage door is closed.'
        page.wait_for_function("() => document.querySelector('.ah-house-status').textContent === 'Garage door is closed.'", timeout=8000)
        home.shot(output, 'ask-result.png', page)

        # Somebody else was faster.
        state['asks'] = [{**GARAGE, 'state': 'answered', 'answer': 'do', 'answered_by': 'Testerson', 'buttons': [],
                          'result': 'Garage door is closed.'}]
        open_link()
        line = page.locator('.ah-house-status').first.inner_text()
        check(line == 'Testerson answered: said yes. Garage door is closed.', line)
        check(page.locator('.ah-house-answer').count() == 0, 'buttons left on an answered question')
        home.shot(output, 'ask-other.png', page)

        # The PIN step: the phone's own, and the answer goes once more.
        state.update(asks=[dict(GARAGE)], posts=[], refuse=True, expected_answer='always')
        open_link()
        page.evaluate("""() => { const m = membersData.find(x => x.id === selectedMemberId); m.has_pin = true;
            window.__asked = 0; ensureMemberAuth = async (member, again) => { window.__asked += again ? 1 : 0; return 'token'; }; }""")
        page.locator('.ah-house-answer').nth(1).click()
        page.wait_for_function("() => document.querySelector('.ah-house-status').textContent.includes('I have sent it')")
        check(page.evaluate('window.__asked') == 1, 'the PIN was not asked for')
        check([p['answer'] for p in state['posts']] == ['always', 'always'], f'posts: {state["posts"]}')

        # The greeting leads with it, and keeps the result on screen through a refresh.
        state.update(asks=[dict(GARAGE)], posts=[], refuse=False, expected_answer='do')
        page.goto(served.url('app'), wait_until='domcontentloaded')
        page.wait_for_function('membersData.length > 0', timeout=10000)
        page.evaluate('() => window.PwaHome.open()')
        page.wait_for_selector('.ah-greeting-card-host .ah-house-question', state='visible', timeout=15000)
        page.wait_for_timeout(600)
        wide('greeting')
        check(page.locator('.ah-greeting-line').inner_text() == 'I noticed something.', 'the greeting talks about something else')
        check(page.locator('.ah-card-expand.is-show-all:visible').count() == 0, 'a card that shows everything offers to show all')
        home.shot(output, 'greeting.png', page)
        page.locator('.ah-greeting-card-host .ah-house-answer').nth(0).click()
        page.wait_for_function("() => document.querySelector('.ah-greeting-card-host .ah-house-status')?.textContent.includes('I have sent it')")
        page.evaluate("() => { document.dispatchEvent(new Event('visibilitychange')); window.dispatchEvent(new Event('focus')); }")
        page.wait_for_timeout(800)
        check('I have sent it' in page.locator('.ah-greeting-card-host .ah-house-status').first.inner_text(), 'a refresh wiped the answer')
    print('test_pwa_house_ask_live OK')


if __name__ == '__main__':
    run()
