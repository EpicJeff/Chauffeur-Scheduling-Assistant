"""Browser tests for "What Argyle has learned" (work?tab=learned).

Runs in real Chromium at 390x844 (phone) and 1440x900 (desktop), with all
/api/house-watch* routes stubbed on plainly invented household data (Quill,
Testerson, Copper Shed, Lantern Porch, East Workshop).

Run from chauffeur/:  python tests/test_house_learned_page.py
"""
import copy
import json
import os
import sys
import tempfile
import time

os.environ.setdefault('CHAUFFEUR_DATA_DIR', tempfile.mkdtemp(prefix='house_learned_page_'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from live_app import live_app
from services import storage


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def _seed():
    storage.update_settings({'auth_enforce': False})
    storage.add_member({'id': 'quill', 'name': 'Quill', 'role': 'parent', 'color_code': '#3b82f6'})
    storage.add_member({'id': 'testerson', 'name': 'Testerson', 'role': 'parent', 'color_code': '#10b981'})


def _base_overview():
    return {
        'connected': True,
        'settings': {
            'enabled': True,
            'sensitivity': 'medium',
            'quiet_start': '22:00',
            'quiet_end': '06:00',
            'adults': False,
        },
        'started': True,
        'watcher': {'running': True, 'last_pass_ts': 1767268800, 'last_error': None, 'unread_checks': 1},
        'finder': {
            'running': False,
            'last_run_ts': 1767258000,
            'last_error': None,
            'rooms_done': 4,
            'rooms_total': 4,
            'stage': None,
            'done': 0,
            'total': 0,
            'rejected': {},
        },
        'request': None,
        'history_days': 10,
        'automatic': [dict(entity_id='light.driveway',name='Driveway camera spotlight',automatic=True,by_person=False,
                           still=['Porch lamp left on'],why='Came on and went off 14 times while every phone I can see was out.')],
        'checks': [
            {
                'id': 'chk-new-leak',
                'title': 'Cellar boiler leak',
                'question': 'The cellar boiler sensor is wet.',
                'why': 'A water leak near the boiler can flood the cellar.',
                'importance': 'urgent',
                'importance_by_person': False,
                'mode': 'ask',
                'source': 'hazard',
                'new': True,
                'for_minutes': 0,
                'always_reason': None,
                'between': None,
                'watches': ['Cellar boiler sensor is wet'],
                'action': None,
                'can_always': False,
                'replay': {'status': 'untested', 'days': 0, 'asks_count': 0, 'recent': [], 'reason': 'Hazard checks skip replay.'},
                'speaks': True,
                'silent_reason': None,
                'waiting': False,
                'always_by': None,
                'narrowed': None,
                'last': [],
            },
            {
                'id': 'chk-garage',
                'title': 'Copper Shed door open',
                'question': 'Every phone I can see is out and the Copper Shed door has been open 6 minutes.',
                'why': 'Leaving the shed door open when nobody is home leaves tools unlocked.',
                'importance': 'urgent',
                'importance_by_person': False,
                'mode': 'always',
                'source': 'model',
                'new': False,
                'for_minutes': 6,
                'always_reason': None,
                'between': {'start': '21:00', 'end': '06:00'},
                'watches': ['Copper Shed door is open', 'Every phone I can see is out'],
                'action': {'label': 'Close Copper Shed door', 'effect': 'Closes it now and checks that it shut.'},
                'can_always': True,
                'replay': {
                    'status': 'ready',
                    'days': 10,
                    'asks_count': 3,
                    'recent': [
                        {'at': '2026-12-28T18:10:00-05:00', 'until': '2026-12-28T18:22:00-05:00'},
                        {'at': '2026-12-30T09:15:00-05:00', 'until': '2026-12-30T09:24:00-05:00'},
                    ],
                    'reason': None,
                },
                'speaks': True,
                'silent_reason': None,
                'waiting': True,
                'always_by': 'Quill',
                'narrowed': 'Argyle narrowed this check.',
                'last': [
                    {
                        'opened_ts': 1767210000,
                        'state': 'answered',
                        'answer': 'always',
                        'result': 'Copper Shed door closed.',
                        'auto': True,
                        'answered_by': 'Quill',
                    },
                    {
                        'opened_ts': 1767120000,
                        'state': 'answered',
                        'answer': 'do',
                        'result': 'Copper Shed door closed.',
                        'auto': False,
                        'answered_by': 'Testerson',
                    },
                ],
            },
            {
                'id': 'chk-porch',
                'title': 'Lantern Porch heater on',
                'question': 'The Lantern Porch heater is on and nobody is detected there.',
                'why': 'Saves power when the porch is empty.',
                'importance': 'important',
                'importance_by_person': False,
                'mode': 'ask',
                'source': 'model',
                'new': False,
                'for_minutes': 20,
                'always_reason': None,
                'between': None,
                'watches': ['Lantern Porch heater is on', 'Nobody is detected in Lantern Porch'],
                'action': {'label': 'Turn off Lantern Porch heater', 'effect': 'Turns it off now.'},
                'can_always': True,
                'replay': {'status': 'ready', 'days': 10, 'asks_count': 2, 'recent': [], 'reason': None},
                'speaks': True,
                'silent_reason': None,
                'waiting': False,
                'always_by': None,
                'narrowed': None,
                'last': [],
            },
            {
                'id': 'chk-fan',
                'title': 'East Workshop fan on',
                'question': 'The East Workshop fan has been running with nobody in there.',
                'why': 'Small convenience reminder.',
                'importance': 'minor',
                'importance_by_person': False,
                'mode': 'ask',
                'source': 'model',
                'new': False,
                'for_minutes': 30,
                'always_reason': None,
                'between': None,
                'watches': ['East Workshop fan is on', 'Nobody is detected in East Workshop'],
                'action': {'label': 'Turn off East Workshop fan', 'effect': 'Turns it off now.'},
                'can_always': True,
                'replay': {'status': 'ready', 'days': 10, 'asks_count': 4, 'recent': [], 'reason': None},
                'speaks': False,
                'silent_reason': 'Above your sensitivity setting',
                'waiting': False,
                'always_by': None,
                'narrowed': None,
                'last': [],
            },
            {
                'id': 'chk-off',
                'title': 'Bramble Loft lamp on',
                'question': 'The Bramble Loft lamp is on.',
                'why': 'Left on after bedtime.',
                'importance': 'important',
                'importance_by_person': False,
                'mode': 'off',
                'source': 'model',
                'new': False,
                'for_minutes': 15,
                'always_reason': None,
                'between': None,
                'watches': ['Bramble Loft lamp is on'],
                'action': {'label': 'Turn off Bramble Loft lamp', 'effect': 'Turns it off now.'},
                'can_always': True,
                'replay': {'status': 'frequent', 'days': 10, 'asks_count': 9, 'recent': [], 'reason': None},
                'speaks': False,
                'silent_reason': 'This check is off',
                'waiting': False,
                'always_by': None,
                'narrowed': None,
                'last': [],
            },
        ],
        'places': [
            {
                'id': 'place-porch',
                'name': 'Lantern Porch',
                'outdoor': True,
                'by_person': False,
                'status': 'empty',
                'sources': [
                    {'entity_id': 'binary_sensor.porch_cam_person', 'kind': 'camera', 'name': 'Porch Camera Person', 'proven': True, 'state': 'off'},
                ],
                'signs': [{'entity_id': 'light.porch_lantern', 'name': 'Porch Lantern'}],
            },
            {
                'id': 'place-workshop',
                'name': 'East Workshop',
                'outdoor': False,
                'by_person': False,
                'status': 'occupied',
                'sources': [
                    {'entity_id': 'binary_sensor.workshop_presence', 'kind': 'presence', 'name': 'Workshop mmWave', 'proven': True, 'state': 'on'},
                    {'entity_id': 'binary_sensor.workshop_motion', 'kind': 'motion', 'name': 'Bench Motion', 'proven': False, 'state': 'off'},
                ],
                'signs': [{'entity_id': 'media_player.workshop_radio', 'name': 'Workshop Radio'}],
            },
            {
                'id': 'place-shed',
                'name': 'Copper Shed',
                'outdoor': False,
                'by_person': False,
                'status': 'unknown',
                'sources': [
                    {'entity_id': 'binary_sensor.shed_cam', 'kind': 'camera', 'name': 'Shed Camera Motion', 'proven': False, 'state': 'unavailable'},
                ],
                'signs': [],
            },
        ],
        'loose_detectors': [
            {'entity_id': 'binary_sensor.hall_motion', 'name': 'Hallway Motion', 'kind': 'motion'},
        ],
    }


def _install_stub(page, state):
    """Intercept /api/house-watch* in Playwright using mutable `state`."""
    def handle(route):
        req = route.request
        url = req.url
        path = url.split('/api/house-watch', 1)[1].split('?', 1)[0]
        method = req.method.upper()
        body = {}
        if req.post_data:
            try:
                body = json.loads(req.post_data)
            except Exception:
                body = {}
        state['calls'].append({'method': method, 'path': path, 'body': body})

        if path == '' and method == 'GET':
            state['overview_reads'] += 1
            if state.get('forbidden'):
                return route.fulfill(status=403, content_type='application/json',
                                     body=json.dumps({'detail': 'You do not have access.'}))
            return route.fulfill(status=200, content_type='application/json',
                                 body=json.dumps(state['overview']))

        handler = state.get('handler')
        if handler:
            res = handler(method, path, body, state)
            if res is not None:
                status, payload = res
                return route.fulfill(status=status, content_type='application/json',
                                     body=json.dumps(payload))

        if path == '/settings' and method == 'POST':
            state['overview']['settings'].update(body)
            return route.fulfill(status=200, content_type='application/json',
                                 body=json.dumps({'settings': state['overview']['settings']}))
        if path == '/automatic' and method == 'PUT':
            for a in state['overview']['automatic']:
                if a['entity_id']==body['entity_id']:
                    a.update(automatic=body['automatic'],by_person=True,why='You said it comes on by itself.' if body['automatic'] else 'You said to ask about this one.')
            if body.get('check_id'):
                state['overview']['checks']=[c for c in state['overview']['checks'] if c['id']!=body['check_id']]
            return route.fulfill(status=200,content_type='application/json',body=json.dumps({'message':'Saved this light.'}))
        if path == '/start' and method == 'POST':
            state['overview']['started'] = True
            return route.fulfill(status=200, content_type='application/json',
                                 body=json.dumps({'started': True}))
        if path == '/look' and method == 'POST':
            state['overview']['finder']['running'] = True
            state['overview']['finder']['stage'] = 'reading'
            return route.fulfill(status=202, content_type='application/json',
                                 body=json.dumps({'id': 'job-look', 'text': None, 'state': 'looking',
                                                  'message': 'Argyle is looking; the result will be on the page.', 'check_id': None}))
        if path == '/watch-for' and method == 'POST':
            req_obj = {'id': 'req-1', 'text': body.get('text'), 'state': 'looking',
                       'message': 'Argyle is looking; the result will be on the page.', 'check_id': None}
            state['overview']['request'] = req_obj
            return route.fulfill(status=202, content_type='application/json', body=json.dumps(req_obj))
        return route.fulfill(status=404, content_type='application/json', body=json.dumps({'detail': 'Not found'}))

    page.route('**/api/house-watch**', handle)


def _check_no_overflow(page, width, label):
    overflow = page.evaluate("""() => {
        const host = document.querySelector('[data-page-tab="learned"]');
        return host ? host.scrollWidth - host.clientWidth : 0;
    }""")
    check(overflow <= 2, f'{label} at {width}px overflows horizontally by {overflow}px')


def run_all():
    served = live_app(_seed)
    if served is None:
        return
    try:
        handle = served.browser(color_scheme='dark')
        with handle as page:
            state = {'overview': _base_overview(), 'calls': [], 'overview_reads': 0, 'forbidden': False, 'handler': None}
            _install_stub(page, state)

            # 1. 403 (non-parent) at 390 and 1440.
            state['forbidden'] = True
            for width, height in ((390, 844), (1440, 900)):
                page.set_viewport_size({'width': width, 'height': height})
                page.goto(served.url('work?tab=learned'), wait_until='domcontentloaded')
                page.wait_for_selector('[data-learned-forbidden]', state='visible')
                text = page.locator('[data-page-tab="learned"]').inner_text().strip()
                check(text == 'Only parents can see this.', f'403 at {width}px showed extra text: {text!r}')
            state['forbidden'] = False

            # 3. Each state of the strip at 390 and 1440.
            for width, height in ((390, 844), (1440, 900)):
                page.set_viewport_size({'width': width, 'height': height})

                # Disconnected
                ov = _base_overview()
                ov['connected'] = False
                ov['checks'] = []
                ov['places'] = []
                state['overview'] = ov
                page.goto(served.url('work?tab=learned'), wait_until='domcontentloaded')
                page.wait_for_selector('[data-strip-state="disconnected"]', state='visible')
                check('Home Assistant is not connected.' in page.locator('[data-learned-strip]').inner_text(),
                      'missing disconnected message')
                check(page.locator('[data-watch-for]').count() == 0, 'watch-for shown while disconnected')
                check(page.locator('[data-learned-checks]').count() == 0, 'checks shown while disconnected')
                check(page.locator('[data-learned-places]').count() == 0, 'places shown while disconnected')
                _check_no_overflow(page, width, 'disconnected')

                # Off -> click Turn on -> transitions to Looking
                ov = _base_overview()
                ov['settings']['enabled'] = False
                ov['started'] = False
                ov['checks'] = []
                ov['places'] = []
                state['overview'] = ov

                def on_turn_on(method, path, body, st):
                    if path == '/settings' and body.get('enabled') is True:
                        st['overview']['settings']['enabled'] = True
                        st['overview']['finder'].update(running=True, stage='reading', done=12, total=40, rooms_done=3, rooms_total=8)
                        return 200, {'settings': st['overview']['settings']}
                    return None

                state['handler'] = on_turn_on
                page.goto(served.url('work?tab=learned'), wait_until='domcontentloaded')
                page.wait_for_selector('[data-strip-state="off"] [data-settings-off]', state='visible')
                check('camera pictures do not' in page.locator('[data-learned-strip]').inner_text(),
                      'missing off privacy sentence')
                _check_no_overflow(page, width, 'off')
                page.click('[data-turn-on]')
                page.wait_for_selector('[data-strip-state="looking"]', state='visible')
                strip_txt = page.locator('[data-learned-strip]').inner_text()
                check('Reading device history' in strip_txt and '12 of 40' in strip_txt and '3 of 8 rooms' in strip_txt,
                      f'looking strip incomplete: {strip_txt!r}')
                _check_no_overflow(page, width, 'looking')
                state['handler'] = None

                # Ready, not started -> click Start watching -> transitions to Watching
                ov = _base_overview()
                ov['started'] = False
                state['overview'] = ov
                page.goto(served.url('work?tab=learned'), wait_until='domcontentloaded')
                page.wait_for_selector('[data-strip-state="ready"]', state='visible')
                check('Nothing is asked until you start.' in page.locator('[data-learned-strip]').inner_text(),
                      'missing ready text')
                _check_no_overflow(page, width, 'ready')
                page.click('[data-start-watching]')
                page.wait_for_selector('[data-strip-state="watching"]', state='visible')
                watch_txt = page.locator('[data-learned-strip]').inner_text()
                check('Watching 3 checks' in watch_txt, f'watching count wrong: {watch_txt!r}')
                check('Tested on 10 days of history' in watch_txt, f'history days missing: {watch_txt!r}')
                check(page.locator('[data-learned-strip] [data-look-again]').count() == 1, 'Look again now missing from strip')
                check(page.locator('[data-settings-for~="learned"] [data-look-again]').count() == 0,
                      'Look again now must not be in drawer')
                _check_no_overflow(page, width, 'watching')

            # Watcher & finder errors in plain sight
            ov = _base_overview()
            ov['watcher']['last_error'] = 'Home Assistant event stream reconnected.'
            ov['finder']['last_error'] = 'Last model call timed out.'
            state['overview'] = ov
            page.set_viewport_size({'width': 1440, 'height': 900})
            page.goto(served.url('work?tab=learned'), wait_until='domcontentloaded')
            page.wait_for_selector('[data-strip-state="watching"]', state='visible')
            strip_txt = page.locator('[data-learned-strip]').inner_text()
            check('Home Assistant event stream reconnected.' in strip_txt, 'watcher.last_error hidden')
            check('Last model call timed out.' in strip_txt, 'finder.last_error hidden')

            # Habits reuse Always permission handling and the existing Forget confirmation.
            ov = _base_overview()
            habit = copy.deepcopy(next(c for c in ov['checks'] if c['id']=='chk-porch'))
            habit.update(id='chk-habit',title='Turn off the Quill porch light at 23:10',source='habit',mode='ask',changed_ts=17,new=True,habit_offer=True,habit=dict(days=['mon','tue','wed','thu','fri'],days_done=18,days_counted=21,around='23:00',span_minutes=20))
            habit['watches'].extend(['A condition this page does not know', 'Monday to Friday nights', 'Someone leaves before 07:30 the next morning', 'Someone leaves within 30 minutes'])
            habit['replay'].update(drives_assumed=True,true_days=10,tested_days=10,reason='It asks only before a drive.',recent=[{'at':'2027-01-01T05:47:00'}])
            ov['checks'].append(habit)
            state['overview']=ov
            for width,height in ((390,844),(1440,900)):
                page.set_viewport_size(dict(width=width,height=height))
                page.goto(served.url('work?tab=learned'),wait_until='domcontentloaded')
                row=page.locator('[data-check-id="chk-habit"]')
                row.locator('[data-habit-always]').wait_for(state='visible')
                check('Done by hand on 18 of 21 days, around 23:00' in row.inner_text(),'habit evidence visible')
                groups=page.locator('[data-check-group]').evaluate_all('els => els.map(e => e.getAttribute("data-check-group"))')
                check(groups[0]=='habits','habits above importance groups')
                row.locator('[data-habit-forget]').focus()
                page.keyboard.press('Enter')
                confirm=row.locator('[data-habit-forget-confirm]')
                confirm.wait_for(state='visible')
                if os.environ.get('PWA_REVIEW_OUTPUT'):
                    page.screenshot(path=os.path.join(os.environ['PWA_REVIEW_OUTPUT'],f'no-thanks-{width}.png'))
                check(row.locator('[data-check-toggle]').get_attribute('aria-expanded')=='false','No thanks must keep details folded')
                box=confirm.bounding_box()
                check(box and box['y']+box['height']<=height,'confirmation stays in viewport')
                confirm.focus(); page.keyboard.press('Tab')
                check(row.locator('[data-habit-forget-cancel]').evaluate('e => e === document.activeElement'),'keyboard reaches Cancel')
                row.locator('[data-habit-forget-cancel]').click()
                row.locator('[data-check-toggle]').click()
                check('A condition this page does not know' in row.inner_text(),'unknown condition fallback remains readable')
                for words in ('Monday to Friday nights', 'Someone leaves before 07:30 the next morning', 'Someone leaves within 30 minutes', 'The rest of this was true on 10 of 10 days. It asks only before a drive.'):
                    check(words in row.inner_text(),'drive/habit words missing: '+words)
                check('05:47' not in row.inner_text(), 'drive replay must not show recent examples')
                row.locator('[data-check-toggle]').click()
                def stale_habit(method,path,body,st):
                    if path=='/checks/chk-habit' and method=='POST':
                        check(body.get('shown')==17,'tap must carry shown timestamp')
                        for item in st['overview']['checks']:
                            if item['id']=='chk-habit': item.update(title='Turn off the Quill porch light at 22:10',changed_ts=18)
                        return 409,{'detail':'This check just changed. Look again.'}
                    return None
                state['handler']=stale_habit
                row.locator('[data-habit-always]').click()
                row.locator('[data-row-message]').wait_for(state='visible')
                check('This check just changed. Look again.' in row.inner_text(),'stale tap explains refusal')
                page.wait_for_function("document.querySelector('[data-check-id=\"chk-habit\"]').innerText.includes('22:10')")
                check(next(c for c in ov['checks'] if c['id']=='chk-habit')['mode']=='ask','stale tap changes no mode')
                state['handler']=None
                habit.update(title='Turn off the Quill porch light at 23:10',changed_ts=17)
                _check_no_overflow(page,width,'habit offers')

            # 4. Group order, Off folded, can_always=false, waiting text, mode change + refused revert + PIN refusal + 409.
            state['overview'] = _base_overview()
            state['calls'].clear()
            page.goto(served.url('work?tab=learned'), wait_until='domcontentloaded')
            page.wait_for_selector('[data-check-group="new"]', state='visible')
            groups = page.locator('[data-check-group]').evaluate_all('els => els.map(e => e.getAttribute("data-check-group"))')
            check(groups == ['new', 'urgent', 'important', 'minor', 'off'], f'wrong group order: {groups}')
            check(page.locator('[data-check-id="chk-off"]').count() == 0, 'Off group was not folded by default')
            check(page.locator('[data-check-id="chk-new-leak"] input[value="always"]').count() == 0,
                  'Always radio rendered when can_always is false')
            check('Asks until the device has been seen in the wanted state' in
                  page.locator('[data-check-id="chk-garage"]').inner_text(), 'waiting text missing')

            # Mode change while folded -> success; then refused change -> reverts!
            def mode_handler(method, path, body, st):
                if path == '/checks/chk-porch' and method == 'POST':
                    if body.get('mode') == 'always':
                        for c in st['overview']['checks']:
                            if c['id'] == 'chk-porch':
                                c['mode'] = 'always'
                        return 200, {'check': {'id': 'chk-porch', 'mode': 'always'}, 'waiting': False,
                                     'message': 'I will do this each time this situation returns.'}
                    if body.get('mode') == 'off':
                        return 422, {'detail': 'Could not turn this off right now.'}
                if path == '/checks/chk-garage' and method == 'POST':
                    if body.get('mode') == 'off':
                        return 403, {'detail': 'Say your PIN to silence this alarm.', 'needs': 'pin'}
                    if body.get('importance') == 'minor':
                        return 409, {'detail': 'This check just changed. Look again.'}
                return None

            state['handler'] = mode_handler
            porch = page.locator('[data-check-id="chk-porch"]')
            porch.locator('label:has(input[value="always"])').click()
            porch.locator('[data-row-message]').wait_for(state='visible')
            check('I will do this each time this situation returns.' in porch.locator('[data-row-message]').inner_text(),
                  'mode reply message not shown')
            check(porch.locator('input[value="always"]').is_checked(), 'Always radio not checked after success')

            # Refused mode change goes back to 'always'
            porch.locator('label:has(input[value="off"])').click()
            page.wait_for_timeout(150)
            check('Could not turn this off right now.' in porch.locator('[data-row-message]').inner_text(),
                  'refusal detail not shown')
            check(porch.locator('input[value="always"]').is_checked(), 'refused mode did not revert to Always')
            check(not porch.locator('input[value="off"]').is_checked(), 'refused Off radio stayed checked')

            # PIN refusal on urgent check -> shows server detail, PIN guidance, and opens existing sign-in step
            garage = page.locator('[data-check-id="chk-garage"]')
            garage.locator('label:has(input[value="off"])').click()
            garage.locator('[data-signin-trigger]').wait_for(state='visible')
            pin_txt = garage.locator('[data-row-message]').inner_text()
            check('Say your PIN to silence this alarm.' in pin_txt, f'missing PIN detail: {pin_txt}')
            check('Sign in again with your password on this device, then try once more.' in pin_txt,
                  f'missing PIN guidance: {pin_txt}')
            check(garage.locator('input[value="always"]').is_checked(), 'PIN refusal did not revert mode')
            # Clicking Sign in triggers the existing adminGate sign-in overlay (without building a new one).
            garage.locator('[data-signin-trigger]').click()
            page.wait_for_timeout(100)
            gate_state = page.evaluate('() => window.__chfAdminGate ? window.__chfAdminGate.state : null')
            check(gate_state == 'sign-in', f'Sign in trigger did not open adminGate: {gate_state}')
            page.evaluate('() => { if (window.__chfAdminGate) window.__chfAdminGate.state = "in"; }')

            # Keyboard navigation on the labelled radio group (Tab/Arrow/Space)
            porch_radio_group = porch.locator('[data-mode-group]')
            check(porch_radio_group.get_attribute('role') == 'radiogroup', 'mode control is not a radiogroup')
            check(bool(porch_radio_group.get_attribute('aria-label')), 'mode radiogroup lacks aria-label')

            # Send me a test question
            def test_q_handler(method, path, body, st):
                if path == '/checks/chk-garage/test' and method == 'POST':
                    return 200, {'message': 'Test question sent.'}
                return mode_handler(method, path, body, st)

            state['handler'] = test_q_handler

            # Unfold can_always=false check -> shows why
            page.locator('[data-check-id="chk-new-leak"] [data-check-toggle]').click()
            page.locator('[data-check-id="chk-new-leak"] [data-check-details]').wait_for(state='visible')
            check('Argyle never does this by itself.' in page.locator('[data-check-id="chk-new-leak"]').inner_text(),
                  'unfolded can_always=false explanation missing')

            # 5. Unfold chk-garage, send a test question, edit hours (and get sticky "back to Ask"), then clear hours, then test 409.
            garage.locator('[data-check-toggle]').click()
            garage.locator('[data-check-details]').wait_for(state='visible')
            garage.locator('[data-check-test]').click()
            page.wait_for_timeout(120)
            check('Test question sent.' in garage.locator('[data-row-message]').inner_text(),
                  'test question confirmation missing')
            details_txt = garage.locator('[data-check-details]').inner_text()
            check('Would have asked 3 times in 10 days' in details_txt, 'replay summary missing')
            check('Automatic' in details_txt and 'Testerson' in details_txt, 'What happened history missing')
            check('Set to Always by Quill' in details_txt and 'Argyle narrowed this check.' in details_txt,
                  'always_by / narrowed missing')

            # 409 conflict on importance change reloads row and shows sentence
            reads_before_409 = state['overview_reads']
            garage.locator('[data-check-importance]').select_option('minor')
            page.wait_for_timeout(150)
            check('This check just changed. Look again.' in garage.locator('[data-row-message]').inner_text(),
                  '409 message missing')
            check(state['overview_reads'] > reads_before_409, '409 did not reload overview')

            # Edit hours -> sticky back-to-Ask message -> clear hours
            def edit_hours_handler(method, path, body, st):
                if path == '/checks/chk-garage' and method == 'POST':
                    if body.get('between') == {'start': '20:00', 'end': '07:00'}:
                        for c in st['overview']['checks']:
                            if c['id'] == 'chk-garage':
                                c['mode'] = 'ask'
                                c['between'] = {'start': '20:00', 'end': '07:00'}
                        return 200, {
                            'check': {'id': 'chk-garage', 'mode': 'ask', 'between': {'start': '20:00', 'end': '07:00'}},
                            'waiting': False,
                            'message': 'This check is back to Ask because it would act more often.',
                        }
                    if body == {'between': None}:
                        for c in st['overview']['checks']:
                            if c['id'] == 'chk-garage':
                                c['between'] = None
                        return 200, {'check': {'id': 'chk-garage', 'mode': 'ask', 'between': None},
                                     'waiting': False, 'message': 'Check updated.'}
                return None

            state['handler'] = edit_hours_handler
            garage.locator('[data-check-between-start]').fill('20:00')
            garage.locator('[data-check-between-end]').fill('07:00')
            garage.locator('[data-check-save]').click()
            garage.locator('[data-row-message][data-sticky="true"]').wait_for(state='visible')
            check('back to Ask' in garage.locator('[data-row-message]').inner_text(), 'sticky message text missing')
            # Sticky message stays until explicitly dismissed!
            page.wait_for_timeout(400)
            check(garage.locator('[data-row-message][data-sticky="true"]').is_visible(), 'sticky message vanished')
            garage.locator('[data-dismiss-message]').click()
            check(garage.locator('[data-row-message]').count() == 0, 'dismiss did not clear sticky message')

            # Clear hours
            state['calls'].clear()
            garage.locator('[data-check-clear-hours]').click()
            garage.locator('[data-row-message]').wait_for(state='visible')
            clear_posts = [c for c in state['calls'] if c['path'] == '/checks/chk-garage' and c['body'] == {'between': None}]
            check(len(clear_posts) == 1, f'clear hours did not send {{between: null}}: {state["calls"]}')
            check(garage.locator('[data-check-between-start]').input_value() == '', 'start hour not cleared')

            # 6. Forget in two taps (cancel first, then confirm).
            def forget_handler(method, path, body, st):
                if path == '/checks/chk-porch/forget' and method == 'POST':
                    st['overview']['checks'] = [c for c in st['overview']['checks'] if c['id'] != 'chk-porch']
                    return 200, {'check': {'id': 'chk-porch', 'retired': True}, 'message': 'This check is retired.'}
                return None

            state['handler'] = forget_handler
            porch.locator('[data-check-toggle]').click()
            porch.locator('[data-check-forget]').wait_for(state='visible')
            state['calls'].clear()
            porch.locator('[data-check-forget]').click()
            porch.locator('[data-check-forget-confirm]').wait_for(state='visible')
            check(porch.locator('[data-check-forget-confirm]').inner_text().strip() == 'Forget, and never ask again?',
                  'second tap label mismatch')
            check(not any(c['path'].endswith('/forget') for c in state['calls']), 'first tap posted forget!')
            porch.locator('[data-check-forget-cancel]').click()
            porch.locator('[data-check-forget]').wait_for(state='visible')
            # Now actually confirm forget
            porch.locator('[data-check-forget]').click()
            porch.locator('[data-check-forget-confirm]').click()
            page.wait_for_selector('[data-check-id="chk-porch"]', state='detached')
            page.wait_for_selector('[data-page-notice]', state='visible')
            check('This check is retired.' in page.locator('[data-page-notice]').inner_text(),
                  'retired notice missing')

            # 7. Poll during typing keeps text, open row, and scroll.
            ov = _base_overview()
            ov['request'] = {'id': 'req-poll', 'text': 'side gate', 'state': 'looking',
                             'message': 'Argyle is looking; the result will be on the page.', 'check_id': None}
            # Add extra checks so container definitely scrolls
            for i in range(18):
                ov['checks'].append({
                    **copy.deepcopy(ov['checks'][2]),
                    'id': f'chk-pad-{i}',
                    'title': f'Hallway sconce {i:02d}',
                    'importance': 'minor',
                    'new': False,
                })
            state['overview'] = ov
            state['handler'] = None
            state['overview_reads'] = 0
            page.set_viewport_size({'width': 390, 'height': 700})
            page.goto(served.url('work?tab=learned'), wait_until='domcontentloaded')
            page.wait_for_selector('[data-check-id="chk-pad-10"]', state='visible')
            # Type in watch-for
            page.fill('#learned-watch-for-input', 'tell me if the freezer warms up')
            # Open a row further down, scroll to it, and type into Wait (minutes)
            target_row = page.locator('[data-check-id="chk-pad-10"]')
            target_row.scroll_into_view_if_needed()
            target_row.locator('[data-check-toggle]').click()
            target_row.locator('[data-check-minutes]').wait_for(state='visible')
            target_row.locator('[data-check-minutes]').fill('45')
            scroll_before = page.evaluate('() => document.querySelector(".overflow-y-auto").scrollTop')
            reads_before = state['overview_reads']
            # Wait for the 3-second poll to fire while request.state === 'looking'
            page.wait_for_function('() => true')
            deadline = time.time() + 5.0
            while state['overview_reads'] <= reads_before and time.time() < deadline:
                page.wait_for_timeout(150)
            check(state['overview_reads'] > reads_before, '3s poll did not fire while request was looking')
            page.wait_for_timeout(150)
            check(page.input_value('#learned-watch-for-input') == 'tell me if the freezer warms up',
                  'poll overwrote watch-for input')
            check(target_row.locator('[data-check-details]').is_visible(), 'poll closed the open check row')
            check(target_row.locator('[data-check-minutes]').input_value() == '45',
                  'poll overwrote edited minutes field')
            scroll_after = page.evaluate('() => document.querySelector(".overflow-y-auto").scrollTop')
            check(abs(scroll_after - scroll_before) < 20,
                  f'poll moved scroll position from {scroll_before} to {scroll_after}')

            # 7b. Watch for something: submit, show looking, then done jumps to check_id.
            ov = _base_overview()
            state['overview'] = ov
            state['handler'] = None
            page.set_viewport_size({'width': 1440, 'height': 900})
            page.goto(served.url('work?tab=learned'), wait_until='domcontentloaded')
            page.wait_for_selector('#learned-watch-for-input', state='visible')
            page.fill('#learned-watch-for-input', 'Tell me if the freezer door is left open')
            page.click('[data-watch-for-submit]')
            page.wait_for_selector('[data-watch-request]', state='visible')
            check('Argyle is looking' in page.locator('[data-watch-request]').inner_text(),
                  'watch-for looking message missing')
            # Next poll returns done with check_id -> auto-opens that check
            state['overview']['request'] = {
                'id': 'req-1',
                'text': 'Tell me if the freezer door is left open',
                'state': 'done',
                'message': 'Added a check for the freezer door.',
                'check_id': 'chk-porch',
            }
            page.locator('[data-check-id="chk-porch"] [data-check-details]').wait_for(state='visible', timeout=6000)

            # A later visit does not jump to that finished request again.
            page.goto(served.url('work?tab=learned'), wait_until='domcontentloaded')
            page.wait_for_selector('[data-check-id="chk-porch"]', state='visible')
            page.wait_for_timeout(300)
            check(page.locator('[data-check-details]').count() == 0, 'a finished request unfolded its check on a new visit')

            # Coming back to the tab reads again at once, not a minute later.
            page.click('.page-tab[href*="tab=mind"]')
            reads_before = state['overview_reads']
            page.click('.page-tab[href*="tab=learned"]')
            page.wait_for_timeout(400)
            check(state['overview_reads'] > reads_before, 'returning to the tab showed stale data')

            # The keyboard can see where it is, and arrows move the mode.
            page.focus('[data-check-id="chk-porch"] input[value="ask"]')
            page.keyboard.press('Shift+Tab')
            page.keyboard.press('Tab')
            ring = page.evaluate('''() => getComputedStyle(document.activeElement.nextElementSibling).outlineStyle''')
            check(ring == 'solid', f'no focus ring on the mode control: {ring}')

            page.keyboard.press('ArrowRight')
            page.wait_for_timeout(200)
            posted = [c for c in state['calls'] if c['path'] == '/checks/chk-porch']
            check(posted and posted[-1]['body'] == {'mode': 'always'}, f'arrow key did not change the mode: {posted}')

            # A conflict shows the mode that is saved now, not the one before.
            def conflict(method, path, body, st):
                if path == '/checks/chk-porch' and method == 'POST':
                    next(c for c in st['overview']['checks'] if c['id'] == 'chk-porch')['mode'] = 'off'
                    return 409, {'detail': 'This check just changed. Look again.'}
                return None
            state['overview'] = _base_overview()
            state['handler'] = conflict
            page.goto(served.url('work?tab=learned'), wait_until='domcontentloaded')
            page.locator('[data-check-id="chk-porch"] label:has(input[value="always"])').click()
            page.click('[data-toggle-off-group]')
            page.wait_for_timeout(200)
            check(page.locator('[data-check-id="chk-porch"] input[value="off"]').is_checked(), 'conflict hid the saved mode')
            state['handler'] = None

            # A reading that lands while a setting is half changed leaves it alone.
            island = '''Alpine.$data(document.querySelector('[x-data="houseLearnedPage()"]'))'''
            state['overview'] = _base_overview()
            kept = page.evaluate('async () => { const p = ' + island + '''; p.s.house_watch_quiet_start = "21:30";
                await p.load({ silent: true }); const typed = p.s.house_watch_quiet_start;
                p.s.house_watch_quiet_start = p._savedSettings.house_watch_quiet_start; return typed; }''')
            check(kept == '21:30', f'a poll overwrote quiet hours being edited: {kept}')

            # An answer that arrives after leaving the tab changes nothing.
            state['overview']['request'] = {'id': 'late', 'text': 'x', 'state': 'done', 'message': 'Added.', 'check_id': 'chk-garage'}
            opened = page.evaluate('async () => { const p = ' + island + '''; p.openChecks = {}; p._awaitedRequestId = "late";
                const wait = p.load({ silent: true }); p.onTab("mind"); await wait;
                const open = Object.keys(p.openChecks).length; p._awaitedRequestId = null; p.onTab("learned"); return open; }''')
            check(opened == 0, 'a late reply opened a check after the tab was left')

            # Bringing the active tab into view never scrolls the page under it.
            page.set_viewport_size({'width': 390, 'height': 700})
            pulled = page.evaluate('''() => {
                const real = Element.prototype.scrollIntoView; let calls = 0;
                Element.prototype.scrollIntoView = function () { calls += 1; };
                const strip = document.querySelector('.page-tab').parentElement; strip.scrollLeft = 0;
                window.dispatchEvent(new Event('load'));
                return new Promise(done => setTimeout(() => { Element.prototype.scrollIntoView = real; done(calls); }, 200));
            }''')
            check(pulled == 0, 'showing the active tab may scroll the whole page')
            tab = page.evaluate('''() => { const a = document.querySelector('.page-tab.bg-blue-600'), b = a.parentElement;
                const x = a.getBoundingClientRect(), y = b.getBoundingClientRect(); return x.left >= y.left - 1 && x.right <= y.right + 1; }''')
            check(tab, 'the active tab is clipped on a phone')

            # 8. Places: move detector between places + sticky reverted/blind + automatic notices.
            state['overview'] = _base_overview()
            page.set_viewport_size({'width': 1440, 'height': 900})

            def place_handler(method, path, body, st):
                if path == '/places/place-shed' and method == 'POST':
                    # Move Porch Camera Person into Copper Shed
                    for p in st['overview']['places']:
                        if p['id'] == 'place-porch':
                            p['sources'] = [s for s in p['sources'] if s['entity_id'] != 'binary_sensor.porch_cam_person']
                        if p['id'] == 'place-shed':
                            p['sources'].append({
                                'entity_id': 'binary_sensor.porch_cam_person', 'kind': 'camera',
                                'name': 'Porch Camera Person', 'proven': True, 'state': 'off',
                            })
                    return 200, {
                        'place': st['overview']['places'][2],
                        'reverted': ['Lantern Porch heater on'],
                        'blind': ['Lantern Porch fan'],
                        'automatic': ['Copper Shed door open'],
                        'message': 'Place updated.',
                    }
                return None

            state['handler'] = place_handler
            page.goto(served.url('work?tab=learned'), wait_until='domcontentloaded')
            page.wait_for_selector('[data-toggle-places]', state='visible')
            check(page.locator('[data-place-id]').count() == 0, 'places were not folded initially')
            page.click('[data-toggle-places]')
            page.wait_for_selector('[data-place-id="place-shed"]', state='visible')
            places_txt = page.locator('[data-learned-places]').inner_text()
            for expected in ('Someone is there', 'Empty', 'Cannot tell', 'presence detector',
                             'camera person', 'camera motion', 'Never seen changing, so Argyle does not rely on it'):
                check(expected in places_txt, f'missing place wording {expected!r}')

            shed = page.locator('[data-place-id="place-shed"]')
            shed.locator('[data-place-edit]').click()
            shed.locator('[data-add-detector-select]').select_option('binary_sensor.porch_cam_person')
            shed.locator('[data-add-detector-btn]').click()
            check('Lantern Porch will lose this detector' in shed.inner_text(), 'missing move warning naming losing place')
            state['calls'].clear()
            shed.locator('[data-place-save]').click()
            shed.locator('[data-place-message][data-sticky="true"]').wait_for(state='visible')
            msg_txt = shed.locator('[data-place-message]').inner_text()
            check('Lantern Porch heater on' in msg_txt and 'Lantern Porch fan' in msg_txt and 'Copper Shed door open' in msg_txt,
                  f'place reply notices incomplete: {msg_txt!r}')
            place_posts = [c for c in state['calls'] if c['path'] == '/places/place-shed']
            check(len(place_posts) == 1 and any(s['entity_id'] == 'binary_sensor.porch_cam_person' for s in place_posts[0]['body']['sources']),
                  f'place POST missing moved detector: {place_posts}')

            # Automatic lights: section after Places, both correction directions,
            # inline refusal, and the button only inside an opened check row.
            for width,height in ((390,844),(1440,900)):
                ov=_base_overview()
                porch=next(c for c in ov['checks'] if c['id']=='chk-porch')
                porch['light']='light.driveway'
                porch['mode']='always' if width==390 else 'ask'
                state.update(overview=ov,handler=None)
                page.set_viewport_size({'width':width,'height':height})
                page.goto(served.url('work?tab=learned'),wait_until='domcontentloaded')
                section=page.locator('[data-learned-automatic]')
                section.wait_for(state='visible')
                check('Came on and went off 14 times while every phone I can see was out.' in section.inner_text(),'away reason missing')
                check('Argyle does not suggest checks about these being left on.' in section.inner_text(),'section promise wrong')
                check('Still on your list: Porch lamp left on.' in section.inner_text(),'remaining checks missing')
                check(page.locator('[data-check-automatic]').count()==0,'closed rows created automatic controls')
                check(page.evaluate("() => !!(document.querySelector('[data-learned-places]').compareDocumentPosition(document.querySelector('[data-learned-automatic]')) & Node.DOCUMENT_POSITION_FOLLOWING)"),'automatic section is not after Places')
                toggle=section.locator('[data-automatic-toggle]')
                check(toggle.inner_text()=='Ask about it','automatic light offers regular correction')
                def refused_toggle(method,path,body,st):
                    return (422,{'detail':'Could not save this light.'}) if path=='/automatic' else None
                state['handler']=refused_toggle
                toggle.click()
                section.locator('[data-automatic-message]').wait_for(state='visible')
                check('Could not save this light.' in section.inner_text(),'section refusal lost')
                check(toggle.inner_text()=='Ask about it','failed correction changed the toggle')
                state['handler']=None
                toggle.click()
                page.wait_for_function("document.querySelector('[data-automatic-toggle]').innerText === 'Comes on by itself'")
                check(any(c['method']=='PUT' and c['path']=='/automatic' for c in state['calls']),'correction did not PUT')
                toggle.click()
                page.wait_for_function("document.querySelector('[data-automatic-toggle]').innerText === 'Ask about it'")
                row=page.locator('[data-check-id="chk-porch"]')
                row.locator('[data-check-toggle]').click()
                button=row.locator('[data-check-automatic]')
                button.wait_for(state='visible')
                check(button.inner_text()=='It comes on by itself','row correction label')
                def refused(method,path,body,st):
                    return (422,{'detail':'Could not save this light.'}) if path=='/automatic' else None
                state['handler']=refused
                button.click()
                if porch['mode']=='always':
                    confirm=row.locator('[data-check-automatic-confirm]')
                    confirm.wait_for(state='visible')
                    check(confirm.inner_text()=='Remove this check? It is set to Always.','Always warning missing')
                    row.locator('[data-check-automatic-cancel]').click()
                    button.click()
                    confirm.click()
                row.locator('[data-row-message]').wait_for(state='visible')
                check('Could not save this light.' in row.inner_text(),'row refusal lost')
                state['handler']=None
                if porch['mode']=='always':
                    row.locator('[data-check-automatic-confirm]').click()
                else:
                    button.click()
                row.wait_for(state='detached')
                check(any(c['body'].get('check_id')=='chk-porch' for c in state['calls'] if c['path']=='/automatic'),'row correction omitted check_id')
                _check_no_overflow(page,width,'automatic lights')
            # No evidence or correction means no section.
            state['overview']['automatic']=[]
            page.goto(served.url('work?tab=learned'),wait_until='domcontentloaded')
            page.wait_for_selector('[data-learned-places]',state='visible')
            check(page.locator('[data-learned-automatic]').count()==0,'empty automatic section shown')

            # 9. Settings drawer: short keys posted to /api/house-watch/settings.
            state['handler'] = None
            state['calls'].clear()
            page.click('#page-settings-gear')
            drawer = page.locator('[data-settings-for~="learned"][data-open]')
            drawer.wait_for(state='visible')
            drawer.locator('label:has(input[value="high"])').click()
            page.wait_for_timeout(150)
            set_posts = [c for c in state['calls'] if c['path'] == '/settings']
            check(set_posts and set_posts[-1]['body'] == {'sensitivity': 'high'},
                  f'settings drawer did not POST short key: {set_posts}')
            page.click('[data-settings-for~="learned"] [aria-label="Close settings"]')

            # 10. Performance: 200 checks + 60 places opens in < 1000 ms, low DOM nodes, smooth scroll.
            big = _base_overview()
            big['checks'] = []
            imps = ('urgent', 'important', 'minor')
            modes = ('ask', 'always', 'ask', 'off')
            for i in range(200):
                m = modes[i % 4]
                big['checks'].append({
                    'id': f'big-c-{i:03d}',
                    'title': f'Testerson Check {i:03d}',
                    'question': f'Question for check {i:03d}?',
                    'why': 'Automated timing fixture.',
                    'importance': imps[i % 3],
                    'importance_by_person': False,
                    'mode': m,
                    'source': 'model',
                    'new': i < 5,
                    'for_minutes': 10,
                    'light': f'light.testerson_{i:03d}',
                    'always_reason': None,
                    'between': None,
                    'watches': [f'Sensor {i:03d} is on'],
                    'action': {'label': f'Turn off Sensor {i:03d}', 'effect': 'Turns it off now.'},
                    'can_always': True,
                    'replay': {'status': 'ready', 'days': 10, 'asks_count': 2, 'recent': [], 'reason': None},
                    'speaks': m != 'off',
                    'silent_reason': 'This check is off' if m == 'off' else None,
                    'waiting': False,
                    'always_by': 'Quill' if m == 'always' else None,
                    'narrowed': None,
                    'last': [],
                })
            big['places'] = [
                {
                    'id': f'big-p-{i:02d}',
                    'name': f'Room {i:02d}',
                    'outdoor': i % 7 == 0,
                    'by_person': False,
                    'status': ('empty', 'occupied', 'unknown')[i % 3],
                    'sources': [{'entity_id': f'binary_sensor.m_{i:02d}', 'kind': 'motion', 'name': f'Motion {i:02d}', 'proven': True, 'state': 'off'}],
                    'signs': [],
                }
                for i in range(60)
            ]
            state['overview'] = big
            page.set_viewport_size({'width': 1440, 'height': 900})
            t0 = time.perf_counter()
            page.goto(served.url('work?tab=learned'), wait_until='domcontentloaded')
            page.wait_for_selector('[data-check-id="big-c-198"]', state='visible')
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            dom_stats = page.evaluate("""() => ({
                totalNodes: document.querySelector('[data-page-tab="learned"]').querySelectorAll('*').length,
                renderedChecks: document.querySelectorAll('[data-check-id]').length,
                unfoldedDetails: document.querySelectorAll('[data-check-details]').length,
                renderedPlaces: document.querySelectorAll('[data-place-id]').length,
            })""")
            print(f'  perf 200 checks + 60 places: {elapsed_ms:.1f} ms, stats={dom_stats}')
            check(elapsed_ms < 1000.0, f'200 checks took {elapsed_ms:.1f} ms (>= 1000 ms)')
            check(dom_stats['unfoldedDetails'] == 0, 'unfolded details exist in DOM before opening')
            check(page.locator('[data-check-automatic]').count()==0,'200 closed rows created automatic buttons')
            check(dom_stats['renderedPlaces'] == 0, 'places rendered in DOM while folded')
            # Scroll to bottom cleanly
            scrolled = page.evaluate("""() => {
                const sc = document.querySelector('.overflow-y-auto');
                sc.scrollTop = sc.scrollHeight;
                return sc.scrollTop;
            }""")
            check(scrolled > 500, f'200-check list did not scroll: {scrolled}')

            # 11. Wall panel (run last because ha_theme latches panel mode per tab):
            # nothing of this page renders.
            page.set_viewport_size({'width': 1440, 'height': 900})
            page.goto(served.url('work?panel=true'), wait_until='domcontentloaded')
            page.wait_for_timeout(150)
            check(page.locator('[data-page-tab="learned"] [data-learned-strip]').count() == 0,
                  'wall panel rendered learned strip')
            check(page.locator('[data-settings-for~="learned"]').count() == 0,
                  'wall panel rendered learned settings drawer')

            errors = [e for e in handle.errors if 'Failed to load resource' not in e]
            check(not errors, f'page errors: {errors[:5]}')
    finally:
        served.stop()
    print('test_house_learned_page OK')


if __name__ == '__main__':
    run_all()
