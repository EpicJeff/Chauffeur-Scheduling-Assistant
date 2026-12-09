"""Offline contract tests; all generated data lives in the OS TEMP directory."""
import contextlib
import io
import json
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
        self.assertLessEqual(len(asks), 22)
        self.assertEqual(asks[0], {'id': 'navigate-afterschool',
            'ask': 'Navigate to afterschool academy', 'expect': {
                'card_kind': 'built_card', 'parts': ['place'], 'device_action': 'route'}})
        self.assertEqual(len({r['id'] for r in asks}), len(asks))
        for row in asks:
            self.assertLessEqual(set(row['expect']), live.EXPECT_KEYS)
        with self.assertRaises(ValueError):
            live.validate_asks([dict(asks[0], expect={'typo': True})])
        with self.assertRaises(ValueError):
            live.validate_asks([asks[0], asks[0]])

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

    def test_refuses_repo_paths_before_any_io(self):
        for flag in ('--out', '--token-file'):
            args = ['--token-file', str(self.root / 'token.json'), '--no-shots']
            args += [flag, str(live.REPO / 'forbidden-output')]
            with patch.object(live, 'request_json', side_effect=AssertionError('network')), \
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
                payload = {'reply': {'body': 'An answer', 'card': {'kind': 'app_card', 'card': 'day'}},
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
        gate = live.CaptureGate('http://example.invalid/', 'test-secret',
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
        route = Route('http://example.invalid/api/chores?member_token=test-secret', 'PATCH')
        gate(route)
        self.assertEqual(route.action[0], 'abort')
        self.assertEqual(blocked, [{'method': 'PATCH', 'path': '/api/chores'}])
        for path in ('route_map?event_id=x', 'meal?date=today'):
            route = Route('http://example.invalid/api/argyle/' + path + '&member_token=test-secret')
            gate(route)
            self.assertEqual(route.action[0], 'continue')
            self.assertNotIn('test-secret', route.action[1]['url'])
            self.assertEqual(route.action[1]['headers']['X-Member-Token'], 'test-secret')
        route = Route('https://other.invalid/image?member_token=test-secret')
        gate(route)
        self.assertEqual(route.action[0], 'abort')

    def test_capture_orchestration_without_launching_browser(self):
        playwright = ModuleType('playwright.sync_api')
        playwright.sync_playwright = MagicMock()
        pw = playwright.sync_playwright.return_value.__enter__.return_value
        browser = pw.chromium.launch.return_value
        context = browser.new_context.return_value.__enter__.return_value
        page = context.new_page.return_value
        demo = SimpleNamespace(navigate=MagicMock(), pull_argyle_reply=MagicMock(), _settle=MagicMock())
        payload = {'reply': {'id': 'check-reply', 'body': 'Answer', 'card': None}}
        row = {'id': 'plain', 'ask': 'A question', 'blocked_writes': []}
        with patch.dict(sys.modules, {'playwright.sync_api': playwright, 'tools.demo_capture': demo}), \
                patch('tools.demo_capture', demo, create=True):
            self.assertEqual(live.capture('http://example.invalid/',
                {'member_id': 'test-parent', 'token': 'test-secret'}, row, payload, self.root), 'plain.png')
        pw.chromium.launch.assert_called_once_with(channel='chrome')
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
        demo.navigate.assert_called_once()
        self.assertEqual(demo.navigate.call_args.args[2:], ('argyle-home', 'app'))
        demo.pull_argyle_reply.assert_called_once_with(page, gate.sample, force_reply=True)
        self.assertEqual(page.wait_for_function.call_count, 2)
        page.screenshot.assert_called_once_with(path=str(self.root / 'plain.png'), full_page=False,
                                                animations='disabled')
        browser.close.assert_called_once()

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
