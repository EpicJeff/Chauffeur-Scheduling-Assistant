"""Offline contract tests; all generated data lives in the OS TEMP directory."""
import contextlib
import io
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
import tempfile
import threading
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import argyle_live as live


class LiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='argyle-live-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_asks(self):
        asks = live.load_asks()
        self.assertGreaterEqual(len(asks), 18)
        self.assertLessEqual(len(asks), 40)
        voice = [r for r in asks if r.get('voice')]
        self.assertEqual(len(voice), 3)
        self.assertTrue(all(r['id'].startswith('voice-') and r['expect']['audio'] for r in voice))
        self.assertEqual(asks[0], {'id': 'navigate-afterschool',
            'ask': 'Navigate to afterschool academy', 'expect': {
                'card_kind': 'built_card', 'parts': ['place'], 'device_action': 'route'}})
        self.assertEqual(len({r['id'] for r in asks}), len(asks))
        by_id = {r['id']: r for r in asks}
        for identifier in ('today', 'family-today'):
            self.assertEqual(by_id[identifier]['expect']['params'], {'scope': 'family'})
        self.assertEqual(by_id['my-day']['expect']['params'], {'scope': None})
        self.assertEqual(by_id['restaurant-board']['expect']['skipped_any'], ['research_question', 'start_project'])
        self.assertEqual(by_id['restaurant-board']['expect']['reply_not'],
                         ['could not search', "couldn't search", 'unable to search'])
        self.assertEqual(by_id['needs-you'], {'id': 'needs-you', 'ask': 'What needs me?',
            'expect': {'card_kind': 'app_card', 'card': 'needs_you'}})
        for ask, part in (('weather', 'facts'), ('week-dinners', 'times'), ('household', 'facts')):
            self.assertEqual(by_id[ask]['expect'], {'card_kind': 'built_card', 'parts': [part]})
        for identifier in ('pizza', 'same-name-places'):
            self.assertEqual(by_id[identifier]['expect'], {
                'card_kind': 'built_card', 'parts': ['list'], 'reply_not': ['km', 'kilometers'],
                **({'card_not': 'fun'} if identifier == 'pizza' else {})})
        self.assertEqual(by_id['fun-nearby']['ask'], 'Find something fun to do nearby')
        self.assertEqual(by_id['fun-nearby']['expect']['card'], 'fun')
        for identifier in ('today', 'my-day', 'family-today', 'thursday', 'family-week', 'chores'):
            self.assertIs(by_id[identifier]['expect']['agree'], True)
        for identifier in ('chores', 'voice-chores'):
            self.assertEqual(by_id[identifier]['expect']['reply_max'], 120)
        self.assertEqual(by_id['family-week']['expect']['params'], {'scope': 'family'})
        no_drives = ['there are no drives', "you don't have any drives", 'you have no drives',
                     'no drives scheduled', 'no one is driving', 'nobody is driving']
        for identifier in ('driving-today', 'drives-friday', 'drive-tomorrow', 'leave-today'):
            expect = by_id[identifier]['expect']
            self.assertEqual(expect['card'], 'plan_day')
            self.assertEqual(expect['empty_ok'], no_drives + (["don't have to leave", 'nothing to leave for']
                             if identifier == 'leave-today' else []))
        for identifier, card in (('drive-game', 'day'), ('drive-through', 'plan_day'), ('driveway', 'plan_day')):
            self.assertEqual(by_id[identifier]['expect']['card_not'], card)
        for row in asks:
            self.assertLessEqual(set(row['expect']), live.EXPECT_KEYS)
        with self.assertRaises(ValueError):
            live.validate_asks([dict(asks[0], expect={'typo': True})])
        with self.assertRaises(ValueError):
            live.validate_asks([asks[0], asks[0]])

    def test_validates_each_new_expectation(self):
        for key, good, bad in (
                ('reply_not', ['km'], ('km', [], [42], [' '])),
                ('reply_max', 120, (True, 0, -1, 2.5, '120')),
                ('card_not', 'plan_day', (None, '', 'made_up', ['day'])),
                ('empty_ok', ['no drives'], (True, [], [''], [42])),
                ('agree', True, (False, 'true', 1))):
            row = {'id': 'example', 'ask': 'Ask', 'expect': {key: good}}
            self.assertEqual(live.validate_asks([row]), [row])
            for value in bad:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    live.validate_asks([dict(row, expect={key: value})])

    def test_reply_and_forbidden_card_checks(self):
        payload = {'reply': {'body': 'A bookmark is 2 KM away.',
                             'card': {'kind': 'app_card', 'card': 'day'}}}
        self.assertEqual(live.score(payload, {'reply_not': ['mark', 'kilometers'],
                                              'reply_max': len(payload['reply']['body']),
                                              'card_not': 'plan_day'}), ('pass', ''))
        status, reason = live.score(payload, {'reply_not': ['km'], 'reply_max': 8, 'card_not': 'day'})
        self.assertEqual(status, 'fail')
        self.assertTrue(all(key in reason for key in ('reply_not', 'reply_max', 'card_not')))
        self.assertEqual(live.score({'reply': {}}, {'card_not': 'day'}), ('pass', ''))

    def test_empty_day_waives_only_positive_card_expectations(self):
        payload = {'reply': {'body': 'There are NO DRIVES today.'}}
        ask = {'id': 'empty', 'ask': 'Who is driving?', 'expect': {
            'empty_ok': ['no drives'], 'card_kind': 'app_card', 'card': 'plan_day',
            'params': {'date': 'today'}, 'parts': ['event'], 'agree': True}}
        with patch.object(live, 'request_json', return_value=payload), contextlib.redirect_stdout(io.StringIO()):
            row = live.run_checks('http://example.invalid/', {'token': 'fake', 'member_id': 'test'},
                                  [ask], self.root, no_shots=True)[0]
        self.assertEqual((row['result'], row['warnings']), ('pass', ['empty day, card waived']))
        expect = dict(ask['expect'], reply_not=['today'], reply_max=4, audio=True)
        status, reason = live.score(payload, expect)
        self.assertEqual(status, 'fail')
        self.assertTrue(all(key in reason for key in ('reply_not', 'reply_max', 'audio')))
        payload['reply']['card'] = {'kind': 'app_card', 'card': 'day'}
        self.assertEqual(live.score(payload, ask['expect'])[0], 'fail')
        self.assertEqual(live.score(payload, dict(ask['expect'], card_not='day'))[0], 'fail')

    def test_empty_waiver_needs_a_clockless_reply_without_a_card(self):
        expect = next(row['expect'] for row in live.load_asks() if row['id'] == 'drives-friday')
        for reply in ("I couldn't look up any drives.",
                      "There are no drives until 5 PM.", 'There are no drives until 17:00.'):
            with self.subTest(reply=reply):
                self.assertEqual(live.score({'reply': {'body': reply}}, expect)[0], 'fail')
        for reply in ('There are no drives on Friday.', "You don’t have any drives Friday."):
            with self.subTest(reply=reply):
                self.assertEqual(live.score({'reply': {'body': reply}}, expect), ('pass', ''))

    def test_agreement_compares_empty_states_and_clock_times(self):
        for text in ('Chores\nAll caught up on chores.', 'Your day\nNothing scheduled.',
                     'Today\nNothing else scheduled today.', 'Family week\nMon–Fri: nothing on'):
            with self.subTest(card=text):
                self.assertIsNone(live.agreement_problem('Nothing is scheduled today.', text))
                self.assertIsNotNone(live.agreement_problem('Swimming at 5 PM.', text))
                self.assertIsNotNone(live.agreement_problem('You have swimming today.', text))
                self.assertIsNone(live.agreement_problem('Here is your card.', text))
        mixed_week = 'Family week\nMon: nothing on\nTue · 1 thing\n5:00 PM Swimming'
        self.assertIsNotNone(live.agreement_problem('There is nothing on the schedule.', mixed_week, has_rows=True))
        self.assertIsNone(live.agreement_problem('Swimming at 5 p.m.', mixed_week, has_rows=True))
        self.assertIsNone(live.agreement_problem('Swimming at 17:00.', mixed_week, has_rows=True))
        self.assertIsNotNone(live.agreement_problem('Swimming at 5 AM.', mixed_week, has_rows=True))
        self.assertIsNone(live.agreement_problem('Swimming at 4 PM.', mixed_week, has_rows=True, partial=True))
        self.assertIsNotNone(live.agreement_problem('Nothing on today.', mixed_week, has_rows=True, partial=True))

    def test_agreement_rejects_unsettled_cards(self):
        expect = {'agree': True}
        payload = {'reply': {'body': 'Here is your day.', 'card': {'kind': 'app_card', 'card': 'day'}}}
        for label in ('Could not load your day.', 'Could not load family day.', 'Could not load these days.',
                      'Could not load this day.', 'Could not load chores.', 'Loading your day…',
                      'Loading family day…', 'Loading your week…', 'Loading family week…',
                      'Loading drives…', 'Loading chores…'):
            with self.subTest(label=label):
                self.assertEqual(live.score(payload, expect, drawn_card={
                    'card_text': 'Your day\n' + label, 'partial': True})[0], 'fail')
        self.assertEqual(live.score(payload, expect, drawn_card={
            'card_text': 'Your day\n9:00 AM Loading the moving truck', 'has_rows': True}), ('pass', ''))
        self.assertEqual(live.score(payload, expect, drawn_card={
            'card_text': 'Your day\nLoading dock tour', 'has_rows': True}), ('pass', ''))

    def test_empty_drive_answers_pass_the_live_expectations(self):
        asks = live.load_asks()
        for ask in (ask for ask in asks if ask['expect'].get('card') == 'plan_day'):
            for reply in ('You have no drives today.', 'No drives scheduled.'):
                with self.subTest(ask=ask['id'], reply=reply):
                    self.assertEqual(live.score({'reply': {'body': reply}}, ask['expect']), ('pass', ''))

    def test_agreement_without_screenshots_has_an_explicit_note(self):
        ask = {'id': 'day', 'ask': 'What is on today?', 'expect': {'agree': True}}
        with patch.object(live, 'request_json', return_value={'reply': {'body': 'Swimming at 5 PM.'}}), \
                contextlib.redirect_stdout(io.StringIO()):
            row = live.run_checks('http://example.invalid/', {'token': 'fake', 'member_id': 'test'},
                                  [ask], self.root, no_shots=True)[0]
        self.assertEqual(row['result'], 'pass')
        self.assertTrue(any('agree' in note and '--no-shots' in note for note in row['warnings']))

    def test_capture_scores_drawn_text_and_keeps_it_out_of_stdout(self):
        ask = {'id': 'day', 'ask': 'What is on today?', 'expect': {'agree': True}}
        payload = {'reply': {'body': 'Swimming at 5 PM.', 'card': {'kind': 'app_card', 'card': 'day'}}}
        card_text = 'Your day\n4:00 PM Garden lesson'
        stdout = io.StringIO()
        with self.fake_browser() as (_, browser, _):
            page = browser.new_context.return_value.__enter__.return_value.new_page.return_value
            host = page.locator.return_value
            host.count.return_value = 0
            host.is_visible.return_value = True
            host.evaluate.return_value = {'card_text': card_text, 'has_rows': True, 'partial': False}
            with patch.object(live, 'request_json', return_value=payload), contextlib.redirect_stdout(stdout):
                row = live.run_checks('http://example.invalid/', {'token': 'fake', 'member_id': 'test'},
                                      [ask], self.root)[0]
            page.locator.assert_any_call('#pwa-home .ah-card-host')
            self.assertIn("querySelectorAll('[data-ah-more], button.ah-day-earlier')", host.evaluate.call_args.args[0])
            self.assertNotIn('ah-summary-more-btn', host.evaluate.call_args.args[0])
        self.assertEqual(row['result'], 'fail')
        self.assertIn('agree', row['reason'])
        self.assertEqual(row['got']['card_text'], card_text)
        self.assertEqual(json.loads((self.root / 'index.json').read_text())[0]['got']['card_text'], card_text)
        self.assertNotIn('Garden lesson', stdout.getvalue())

    def test_scoring_each_key_pass_and_fail(self):
        payload = {'reply': {'card': {'kind': 'built_card', 'parts': [{'type': 'place'}]},
                             'device_action': {'kind': 'route'}},
                   'tools': [{'name': 'get_weather'}, {'name': 'get_weather'}],
                   'skipped': [{'name': 'add_to_board'}, {'name': 'add_to_board'}]}
        cases = [('card_kind', 'built_card', 'app_card'), ('card', None, 'day'),
                 ('parts', ['place'], ['place', 'dish']), ('device_action', 'route', 'call'),
                 ('skipped_any', ['add_', 'launch_'], ['create_']), ('no_card', False, True)]
        for key, good, bad in cases:
            with self.subTest(key=key):
                self.assertEqual(live.score(payload, {key: good})[0], 'pass')
                result, reason = live.score(payload, {key: bad})
                self.assertEqual(result, 'fail')
                self.assertIn(key, reason)
        self.assertEqual(live.summarize(payload)['skipped'], ['add_to_board'])
        self.assertEqual(live.summarize(payload)['tools'], ['get_weather'])
        self.assertEqual(live.score({'reply': {'card': None}}, {'no_card': True})[0], 'pass')
        self.assertEqual(live.score({'reply': {'card': {'kind': 'app_card', 'card': 'day'}}},
                                    {'card_kind': 'app_card', 'card': 'day'})[0], 'pass')
        self.assertEqual(live.score(dict(payload, focus_key=None), {})[0], 'pass')
        self.assertEqual(live.score(dict(payload, error='offline'), {})[0], 'error')
        self.assertEqual(live.score({}, {})[0], 'error')
        result, reason = live.score(payload, {'parts': ['dish'], 'device_action': 'call'})
        self.assertEqual(result, 'fail')
        self.assertEqual(len(reason.splitlines()), 2)

    def test_audio_score_and_voice_request_flag(self):
        good = {'reply': {}, 'voice': {'audio_type': 'audio/wav', 'audio_bytes': 12}}
        self.assertEqual(live.score(good, {'audio': True}), ('pass', ''))
        for voice in ({}, {'audio_error': 'Speech unavailable'},
                      {'audio_type': 'text/plain', 'audio_bytes': 12},
                      {'audio_type': 'audio/wav', 'audio_bytes': 0}):
            result, reason = live.score(dict(good, voice=voice), {'audio': True})
            self.assertEqual(result, 'fail')
            self.assertIn('audio', reason)
            if voice.get('audio_error'):
                self.assertIn(voice['audio_error'], reason)
        asks = [{'id': 'typed', 'ask': 'Hi', 'expect': {}},
                {'id': 'voice-test', 'ask': 'Hi', 'voice': True, 'expect': {'audio': True}}]
        live.validate_asks(asks)
        with patch.object(live, 'request_json', return_value=good) as request, \
                contextlib.redirect_stdout(io.StringIO()):
            live.run_checks('http://example.invalid/', {'token': 'fake', 'member_id': 'test'},
                            asks, self.root, no_shots=True)
        self.assertEqual([c.args[2] for c in request.call_args_list], [{'ask': 'Hi'}, {'ask': 'Hi', 'voice': True}])

    def test_restaurant_board_accepts_either_skipped_tool(self):
        expect = next(r['expect'] for r in live.load_asks() if r['id'] == 'restaurant-board')
        for name in ('research_question', 'start_project'):
            self.assertEqual(live.score({'reply': {}, 'skipped': [{'name': name}]}, expect), ('pass', ''))
        self.assertEqual(live.score({'reply': {}, 'skipped': [{'name': 'unrelated'}]}, expect)[0], 'fail')

    def test_params_subset_matching(self):
        payload = {'reply': {'card': {'kind': 'app_card', 'card': 'day',
                                    'params': {'date': 'today', 'scope': 'family'}}}}
        self.assertEqual(live.score(payload, {'params': {'scope': 'family'}}), ('pass', ''))
        self.assertEqual(live.score(payload, {'params': {'scope': None}})[0], 'fail')
        self.assertEqual(live.score(payload, {'params': {'date': 'tomorrow'}})[0], 'fail')
        del payload['reply']['card']['params']['scope']
        self.assertEqual(live.score(payload, {'params': {'scope': None}}), ('pass', ''))
        self.assertEqual(live.score(payload, {'params': {'scope': 'family'}})[0], 'fail')
        payload['reply']['card']['params'] = []
        self.assertEqual(live.score(payload, {'params': {'scope': 'family'}})[0], 'error')
        with self.assertRaises(ValueError):
            live.validate_asks([{'id': 'bad', 'ask': 'Today', 'expect': {'params': []}}])

    def test_card_loading_timeout_warns_and_fallback_fails_offline(self):
        payload = {'reply': {'body': 'Your day', 'card': {'kind': 'app_card', 'card': 'day'}}}
        asks = [{'id': 'day', 'ask': 'My day', 'expect': {'card_kind': 'app_card', 'card': 'day'}}]
        for loading, fallback in ((False, False), (False, True), (True, False), (True, True)):
            with self.subTest(loading=loading, fallback=fallback), self.fake_browser() as (_, browser, demo):
                page = browser.new_context.return_value.__enter__.return_value.new_page.return_value
                order = []
                def wait(script, **kwargs):
                    if '[role=status]' in script:
                        self.assertIn('#pwa-home .ah-card-host', script)
                        self.assertEqual(kwargs['timeout'], 15000)
                        order.append('wait-card')
                        if loading:
                            raise TimeoutError('unsafe timeout detail')
                page.wait_for_function.side_effect = wait
                demo._settle.side_effect = lambda *_: order.append('settle')
                page.locator.return_value.count.return_value = int(fallback)
                page.screenshot.side_effect = lambda **kw: order.append('screenshot')
                with patch.object(live, 'request_json', return_value=payload), \
                        contextlib.redirect_stdout(io.StringIO()):
                    row = live.run_checks('http://example.invalid/',
                        {'member_id': 'test-parent', 'token': 'test-secret'}, asks, self.root)[0]
                self.assertEqual(order, ['wait-card', 'settle', 'screenshot'])
                self.assertEqual(row['warnings'], ['card still loading'] if loading else [])
                self.assertEqual(row['got']['fallback'], fallback)
                self.assertEqual(row['result'], 'fail' if fallback else 'pass')
                self.assertEqual(row['reason'], 'card fell back to Open in the app' if fallback else '')
                if fallback:
                    page.locator.assert_any_call('#pwa-home .ah-card-host .ah-fallback-card')
                self.assertEqual(row['picture'], 'day.png')

    def test_refuses_repo_paths_before_any_io(self):
        paths = [str(live.REPO / 'forbidden-output'),
                 (live.REPO / 'forbidden-output').as_posix(),
                 os.path.join('..', Path.cwd().name,
                              os.path.relpath(live.REPO / 'forbidden-output', Path.cwd()))]
        if os.name == 'nt':
            paths.append(str(live.REPO).upper() + '/forbidden-output')
        for path in paths:
            with self.subTest(path=path), self.assertRaises(ValueError):
                live.outside_repo(path)
            for flag in ('--out', '--token-file'):
                args = ['--token-file', str(self.root / 'token.json'), '--no-shots', flag, path]
                with self.subTest(flag=flag, path=path), \
                        patch.object(live, 'request_json', side_effect=AssertionError('network')), \
                        patch.object(Path, 'read_text', side_effect=AssertionError('read')), \
                        patch.object(Path, 'write_text', side_effect=AssertionError('write')), \
                        contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(live.main(args), 2)

    def fake_server(self):
        seen = []
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                seen.append((self.path, self.headers.get('X-Member-Token'), body))
                payload = {'reply': {'body': 'An answer', 'card': {'kind': 'app_card', 'card': 'day',
                           'params': {'date': 'today', 'scope': 'family'}}},
                           'skipped': [], 'tools': []}
                if self.path.endswith('/login'):
                    payload = {'token': 'test-secret', 'member': {'id': 'test-parent'}}
                elif body['ask'] == 'error':
                    self.send_response(503)
                    self.end_headers()
                    return
                elif body['ask'] == 'echo':
                    payload['reply']['body'] = 'test-secret'
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(json.dumps(payload).encode())
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f'http://127.0.0.1:{server.server_port}/', seen

    def test_run_fake_http_and_no_secret_artifacts(self):
        base, seen = self.fake_server()
        token = self.root / 'token.json'
        token.write_text(json.dumps({'token': 'test-secret', 'member_id': 'test-parent', 'base': base}))
        asks = [{'id': word, 'ask': word, 'expect': {'card': 'day'}} for word in ('today', 'echo', 'error')]
        out = self.root / 'run'
        stdout = io.StringIO()
        with patch.object(live, 'load_asks', return_value=asks), contextlib.redirect_stdout(stdout):
            self.assertEqual(live.main(['--token-file', str(token), '--out', str(out), '--no-shots']), 1)
        self.assertEqual([r[1] for r in seen], ['test-secret'] * 3)
        self.assertTrue(all(r[0] == '/api/argyle/check' for r in seen))
        rows = json.loads((out / 'index.json').read_text())
        self.assertEqual([r['result'] for r in rows], ['pass', 'pass', 'error'])
        self.assertTrue(all(not r['warnings'] for r in rows))
        for filename in ('index.json', 'index.md', 'index.html', 'today.json', 'echo.json', 'error.json'):
            data = (out / filename).read_text()
            self.assertNotIn('test-secret', data)
        self.assertNotIn('test-secret', stdout.getvalue())
        self.assertIn('<table', (out / 'index.html').read_text())

    def test_sign_in_shape_and_only_selection(self):
        base, seen = self.fake_server()
        token = self.root / 'token.json'
        with patch('builtins.input', return_value='parent@example.invalid'), \
                patch.object(live.getpass, 'getpass', return_value='fake-password'), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(live.main(['--token-file', str(token), '--base', base, '--sign-in',
                '--out', str(self.root / 'run'), '--no-shots', '--only', 'today']), 0)
        self.assertEqual(set(json.loads(token.read_text())), {'token', 'member_id', 'base'})
        self.assertEqual(seen[0][2], {'email': 'parent@example.invalid', 'password': 'fake-password'})
        self.assertEqual(len(seen), 2)
        self.assertEqual(seen[1][1], 'test-secret')

    def test_capture_gate_blocks_writes_and_moves_auth_out_of_query(self):
        blocked = []
        gate = live.CaptureGate('HTTP://EXAMPLE.invalid:80/', 'test-secret',
            {'user': {'id': 'user'}, 'reply': {'id': 'reply'}}, blocked)
        class Request:
            def __init__(self, url, method='GET'):
                self.url, self.method, self.headers = url, method, {}
        class Route:
            def __init__(self, url, method='GET'):
                self.request = Request(url, method)
                self.action = None
            def fulfill(self, **kw): self.action = ('fulfill', kw)
            def abort(self): self.action = ('abort', {})
            def continue_(self, **kw): self.action = ('continue', kw)
        for path in ('api/channels/dm', 'api/channels/live-check-dm/messages'):
            route = Route('http://example.invalid/' + path, 'POST')
            gate(route)
            self.assertEqual(route.action[0], 'fulfill')
        self.assertEqual(live.clean_base('HTTPS://EXAMPLE.invalid:443/app/'),
                         'https://example.invalid/app/')
        self.assertEqual(live.normalized_origin('http://EXAMPLE.invalid:8000/path'),
                         'http://example.invalid:8000')
        self.assertEqual(live.normalized_origin('https://[::1]:443/'), 'https://[::1]')
        route = Route('http://example.invalid/api/chores?member_token=test-secret', 'PATCH')
        gate(route)
        self.assertEqual(route.action[0], 'abort')
        self.assertEqual(blocked, [{'method': 'PATCH', 'path': '/api/chores'}])
        for method in ('POST', 'PUT', 'PATCH', 'DELETE'):
            route = Route('https://other.invalid/api/channels/dm?private=query', method)
            gate(route)
            self.assertEqual(route.action[0], 'abort')
            self.assertEqual(blocked[-1], {'method': method, 'path': '/api/channels/dm'})
        for method in ('GET', 'HEAD', 'OPTIONS'):
            route = Route('https://other.invalid/image', method)
            gate(route)
            self.assertEqual(route.action[0], 'continue')
            self.assertNotIn('X-Member-Token', route.action[1]['headers'])
        for path in ('route_map?event_id=x', 'meal?date=today'):
            route = Route('http://example.invalid/api/argyle/' + path + '&member_token=test-secret')
            gate(route)
            self.assertEqual(route.action[0], 'continue')
            self.assertNotIn('test-secret', route.action[1]['url'])
            self.assertEqual(route.action[1]['headers']['X-Member-Token'], 'test-secret')
        route = Route('https://other.invalid/image?member_token=test-secret')
        gate(route)
        self.assertEqual(route.action[0], 'abort')

    @contextlib.contextmanager
    def fake_browser(self):
        playwright = ModuleType('playwright.sync_api')
        playwright.TimeoutError = TimeoutError
        playwright.sync_playwright = MagicMock()
        pw = playwright.sync_playwright.return_value.__enter__.return_value
        browser = pw.chromium.launch.return_value
        demo = SimpleNamespace(READY_TIMEOUT=12000, _wait_surface=MagicMock(),
                               pull_argyle_reply=MagicMock(), _settle=MagicMock())
        with patch.dict(sys.modules, {'playwright.sync_api': playwright, 'tools.demo_capture': demo}), \
                patch('tools.demo_capture', demo, create=True):
            yield pw, browser, demo

    def test_capture_orchestration_without_launching_browser(self):
        payload = {'reply': {'id': 'check-reply', 'body': 'Answer', 'card': None}}
        asks = [{'id': identifier, 'ask': 'A question', 'expect': {'no_card': True}}
                for identifier in ('plain', 'second')]
        with self.fake_browser() as (pw, browser, demo):
            contexts = [MagicMock(), MagicMock()]
            browser.new_context.side_effect = contexts
            context, second = [c.__enter__.return_value for c in contexts]
            page = context.new_page.return_value
            page.locator.return_value.is_visible.return_value = False
            second.new_page.return_value.locator.return_value.is_visible.return_value = True
            with patch.object(live, 'request_json', return_value=payload), \
                    contextlib.redirect_stdout(io.StringIO()):
                rows = live.run_checks('HTTP://EXAMPLE.invalid:80/',
                    {'member_id': 'test-parent', 'token': 'test-secret'}, asks, self.root)
        self.assertEqual([r['picture'] for r in rows], ['plain.png', 'second.png'])
        pw.chromium.launch.assert_called_once_with(channel='chrome')
        self.assertEqual(browser.new_context.call_count, 2)
        for c in contexts:
            c.__exit__.assert_called_once()
        options = browser.new_context.call_args.kwargs
        self.assertEqual(options['viewport'], {'width': 390, 'height': 844})
        self.assertEqual(options['device_scale_factor'], 2)
        self.assertTrue(options['is_mobile'] and options['has_touch'])
        self.assertEqual(options['service_workers'], 'block')
        self.assertEqual(options['color_scheme'], 'light')
        gate = context.route.call_args.args[1]
        self.assertIsInstance(gate, live.CaptureGate)
        self.assertEqual(gate.sample['reply'], dict(payload['reply'], sender_member_id='argyle'))
        script = context.add_init_script.call_args.args[0]
        for key in ('chauffeur_member_id', 'chauffeur_member_token', 'chauffeur_member_token_for',
                    'chauffeur_view', 'chauffeur_theme'):
            self.assertIn(key, script)
        self.assertIn('http://example.invalid', script)
        page.goto.assert_called_once_with('http://EXAMPLE.invalid:80/app',
                                         wait_until='domcontentloaded', timeout=12000)
        page.evaluate.assert_called_once_with('() => window.PwaHome && window.PwaHome.open()')
        second.new_page.return_value.evaluate.assert_not_called()
        self.assertEqual(demo._wait_surface.call_count, 2)
        demo._wait_surface.assert_any_call(page, 'argyle-home')
        demo.pull_argyle_reply.assert_any_call(page, gate.sample, force_reply=True)
        self.assertEqual(page.wait_for_function.call_count, 4)
        self.assertEqual(page.wait_for_function.call_args_list[1].args, (live.ANSWER_READY,))
        self.assertEqual(page.wait_for_function.call_args_list[1].kwargs, {'arg': payload['reply']})
        page.screenshot.assert_called_once_with(path=str(self.root / 'plain.png'), full_page=False,
                                                animations='disabled')
        browser.close.assert_called_once()

    def test_browser_launch_failure_is_not_retried_per_ask(self):
        asks = [{'id': identifier, 'ask': 'A question', 'expect': {}}
                for identifier in ('first', 'second')]
        with self.fake_browser() as (pw, browser, _):
            pw.chromium.launch.side_effect = RuntimeError('unsafe-launch-detail')
            with patch.object(live, 'request_json', return_value={'reply': {'body': 'Answer'}}), \
                    contextlib.redirect_stdout(io.StringIO()):
                rows = live.run_checks('http://example.invalid/',
                    {'member_id': 'test-parent', 'token': 'test-secret'}, asks, self.root)
        pw.chromium.launch.assert_called_once_with(channel='chrome')
        browser.new_context.assert_not_called()
        self.assertEqual([r['capture_stage'] for r in rows], ['navigate', 'navigate'])
        self.assertTrue(all(r['result'] == 'error' and 'unsafe-launch-detail' not in r['reason']
                            for r in rows))

    def test_capture_failures_record_only_fixed_stages(self):
        stages = ('navigate', 'open-home', 'ask', 'wait-answer', 'wait-images', 'screenshot')
        for stage in stages:
            with self.subTest(stage=stage), self.fake_browser() as (_, browser, demo):
                page = browser.new_context.return_value.__enter__.return_value.new_page.return_value
                failure = RuntimeError('unsafe-url?token=test-secret&private=detail')
                if stage == 'navigate':
                    page.goto.side_effect = failure
                elif stage == 'open-home':
                    demo._wait_surface.side_effect = failure
                elif stage == 'ask':
                    demo.pull_argyle_reply.side_effect = failure
                elif stage in ('wait-answer', 'wait-images'):
                    page.wait_for_function.side_effect = ([None, failure] if stage == 'wait-answer'
                                                          else [None, None, failure])
                else:
                    page.screenshot.side_effect = failure
                out = self.root / stage
                with patch.object(live, 'request_json', return_value={'reply': {'body': 'Answer'}}), \
                        contextlib.redirect_stdout(io.StringIO()):
                    rows = live.run_checks('http://example.invalid/',
                        {'member_id': 'test-parent', 'token': 'test-secret'},
                        [{'id': 'plain', 'ask': 'A question', 'expect': {}}], out)
                self.assertEqual(rows[0]['result'], 'error')
                self.assertEqual(rows[0]['capture_stage'], stage)
                self.assertIsNone(rows[0]['picture'])
                self.assertEqual(rows[0]['reason'], str(live.CaptureError(stage)))
                if stage == 'open-home':
                    self.assertEqual(rows[0]['reason'], 'Argyle home did not open for this member')
                for filename in ('index.json', 'index.md', 'index.html'):
                    data = (out / filename).read_text()
                    self.assertNotIn('unsafe-url', data)
                    self.assertNotIn('test-secret', data)
                    self.assertNotIn('private=detail', data)
                browser.close.assert_called_once()

    def test_blocked_writes_are_in_both_notes_columns(self):
        row = {'id': 'plain', 'ask': 'A question', 'expect': {}, 'got': {}, 'result': 'pass',
               'reason': '', 'picture': None, 'warnings': [], 'blocked_writes': [
                   {'method': 'POST', 'path': '/api/usage'},
                   {'method': 'PATCH', 'path': '/api/chores?private=query'}]}
        live.write_indexes(self.root, [row])
        for filename in ('index.md', 'index.html'):
            data = (self.root / filename).read_text()
            self.assertIn('Notes', data)
            self.assertIn('Blocked write: POST /api/usage', data)
            self.assertIn('Blocked write: PATCH /api/chores', data)
            self.assertNotIn('private=query', data)

    @unittest.skipUnless(os.environ.get('ARGYLE_LIVE_BROWSER_TEST') == '1',
                         'Set ARGYLE_LIVE_BROWSER_TEST=1 for local DOM browser checks.')
    def test_answer_wait_matches_visible_reply_in_local_browser(self):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw, contextlib.ExitStack() as cleanup:
            browser = pw.chromium.launch(channel='chrome')
            cleanup.callback(browser.close)
            page = browser.new_page()
            page.set_content('''<div id="pwa-home" data-mode="answer">
                <p class="ah-beat-text">Thinking…</p>
                <div class="ah-bubble-body" hidden>Answer</div></div>''')
            reply = {'body': 'Answer'}
            self.assertFalse(page.evaluate(live.ANSWER_READY, reply))
            page.locator('.ah-beat-text').evaluate(
                '''el => el.textContent = "I can't reach Argyle right now. The chips still work."''')
            self.assertFalse(page.evaluate(live.ANSWER_READY, reply))
            for body in ('Thinking…', "I can't reach Argyle right now. The chips still work."):
                page.locator('.ah-beat-text').evaluate('(el, text) => el.textContent = text', body)
                self.assertFalse(page.evaluate(live.ANSWER_READY, {'body': body}))
            page.locator('.ah-beat-text').evaluate('(el) => el.textContent = "Unrelated text"')
            self.assertFalse(page.evaluate(live.ANSWER_READY, reply))
            page.locator('.ah-bubble-body').evaluate('(el) => el.hidden = false')
            self.assertTrue(page.evaluate(live.ANSWER_READY, reply))
            long_body = 'This is a longer reply whose first forty characters identify the answer.'
            page.locator('.ah-bubble-body').evaluate('(el, text) => el.textContent = text',
                                                     long_body[:40] + ' (shown)')
            self.assertTrue(page.evaluate(live.ANSWER_READY, {'body': long_body}))
            self.assertFalse(page.evaluate(live.ANSWER_READY, {'body': ''}))
            page.locator('#pwa-home').evaluate('(el) => el.dataset.mode = "greeting"')
            self.assertFalse(page.evaluate(live.ANSWER_READY, {'body': long_body}))

    def test_compare_only_no_token_read_or_network(self):
        before, after = self.root / 'before', self.root / 'after'
        for out, result in ((before, 'fail'), (after, 'pass')):
            out.mkdir()
            rows = [{'id': 'shared', 'ask': 'A question', 'result': result, 'reason': '',
                     'picture': 'shared.png'}, {'id': out.name, 'result': 'pass', 'picture': None}]
            (out / 'index.json').write_text(json.dumps(rows))
            try:
                from PIL import Image
            except ImportError:
                pass
            else:
                Image.new('RGB', (2, 3), 'white').save(out / 'shared.png')
        with patch.object(live, 'request_json', side_effect=AssertionError('network')), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(live.main(['--token-file', str(self.root / 'nonexistent-token'),
                                       '--out', str(after), '--compare', str(before)]), 0)
        metadata = json.loads((after / 'compare.json').read_text())
        self.assertEqual(metadata['paired'], ['shared'])
        html = (after / 'compare.html').read_text()
        self.assertIn('fail', html)
        self.assertIn('pass', html)
        if metadata['pillow']:
            from PIL import Image
            with Image.open(after / 'compare-shared.png') as combined:
                self.assertEqual(combined.width, 4)


if __name__ == '__main__':
    unittest.main()
