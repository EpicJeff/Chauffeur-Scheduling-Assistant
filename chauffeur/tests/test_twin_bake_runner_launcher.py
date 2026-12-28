"""Launcher checks use only temporary config and a loopback HTTP stub."""
import importlib.util
from contextlib import ExitStack, closing, contextmanager, nullcontext, redirect_stderr, redirect_stdout, suppress
from http.client import HTTPConnection
import io
import json
import logging
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

spec = importlib.util.spec_from_file_location('bake_runner', Path('tools/bake_runner/bake_runner.py'))
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class LauncherTests(unittest.TestCase):
    def test_panel_tests_json_does_not_touch_chrome(self):
        config = {'url': 'http://host/', 'token': 'synthetic-private-token'}
        with tempfile.TemporaryDirectory() as tmp, patch.object(runner, 'home', return_value=Path(tmp)), \
                patch.object(runner, 'load_config', return_value=config), \
                patch.object(runner, 'runner_request', return_value=(200, b'[{"id":"test"}]')) as request, \
                patch.object(runner, 'stop_profile') as stop, patch.object(runner, 'find_chrome') as chrome, \
                patch.object(runner, 'make_logger') as logger, patch.object(runner, 'prepare_work') as prepare, \
                patch.object(runner, 'supervise') as supervise, redirect_stdout(io.StringIO()) as output:
            self.assertEqual(runner.main(['--panel-tests']), 0)
            self.assertEqual(json.loads(output.getvalue()), [{'id': 'test'}])
            request.assert_called_once_with(config, 'api/house/panel-tests')
            for untouched in (stop, chrome, logger, prepare, supervise):
                untouched.assert_not_called()

    def test_panel_tests_failure_never_echoes_token(self):
        config = {'url': 'http://host/', 'token': 'synthetic-private-token'}
        for code, body in [(401, b''), (None, b''), (200, b'not JSON'),
                           (200, b'["synthetic-private-token"]')]:
            with self.subTest(code=code, body=body), patch.object(runner, 'runner_request', return_value=(code, body)), \
                    redirect_stderr(io.StringIO()) as errors, redirect_stdout(io.StringIO()) as output:
                self.assertEqual(runner.panel_tests(config), 1)
                self.assertNotIn(config['token'], errors.getvalue() + output.getvalue())
                self.assertEqual(output.getvalue(), '')

    def test_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'config.json'
            for value in ({}, {'url': 'http://host/'}, {'url': 'ftp://host/', 'token': 'test'},
                          {'url': 'http://host', 'token': 'test'}, {'url': 'http://host/', 'token': ''}):
                path.write_text(json.dumps(value), encoding='utf-8')
                with self.assertRaises(ValueError):
                    runner.load_config(path)
            value = {'url': 'http://host/ingress/', 'token': 'synthetic'}
            path.write_text(json.dumps(value), encoding='utf-8')
            self.assertEqual(runner.load_config(path), value)

    def test_chrome_resolution(self):
        with tempfile.TemporaryDirectory() as tmp:
            chrome = Path(tmp) / 'Google/Chrome/Application/chrome.exe'
            chrome.parent.mkdir(parents=True)
            chrome.touch()
            self.assertEqual(runner.find_chrome({}, {'PROGRAMFILES': tmp}), chrome)
            self.assertEqual(runner.find_chrome({'chrome': str(chrome)}, {}), chrome)
            with self.assertRaises(FileNotFoundError):
                runner.find_chrome({'chrome': str(chrome.parent / 'missing')}, {})

    def test_exact_args(self):
        profile = Path('scratch/profile')
        args = runner.chrome_args(Path('chrome.exe'), {'url': 'https://host/prefix/', 'token': 'a+b/c'}, profile, 'desktop', 'once-code')
        self.assertNotIn('a+b/c', ' '.join(args))
        self.assertNotIn('a%2Bb%2Fc', ' '.join(args))
        self.assertEqual(args, ['chrome.exe', '--headless=new', '--use-angle=d3d11',
            '--enable-gpu-rasterization', '--ignore-gpu-blocklist', '--disable-background-timer-throttling',
            '--disable-renderer-backgrounding', '--no-first-run', '--disk-cache-size=805306368',
            '--user-data-dir=' + str(profile),
            'https://host/prefix/house/twin/bake-runner?runner_code=once-code&runner=desktop'])

    def test_blender_probe_checks_the_explicit_path_with_a_long_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            blender = Path(tmp) / 'blender.exe'
            blender.touch()
            with patch.object(runner.subprocess, 'run', return_value=Mock(stdout=b'Blender 5.2', returncode=0)) as probe:
                self.assertEqual(runner.main(['--find-blender=' + str(blender)]), 1)
                probe.return_value.stdout = b'Blender 5.3'
                self.assertEqual(runner.main(['--find-blender=' + str(blender)]), 0)
            self.assertEqual(probe.call_args.args[0], [str(blender.resolve()), '--version'])
            self.assertEqual(probe.call_args.kwargs['timeout'], 60)

    def test_installer_reuses_saved_paths_and_validates_candidates(self):
        script = Path('tools/bake_runner/install.ps1').read_text(encoding='utf-8')
        save = script.index('[IO.File]::WriteAllText($configPath')
        self.assertLess(script.index('$previous.blender'), script.index("Read-Host 'Path to Blender"))
        self.assertLess(script.index('$previous.chrome'), save)
        self.assertLess(script.index('$config.chrome = $chrome'), save)
        self.assertIn('"--find-blender=$candidate"', script)
        self.assertIn('Blender 5.3 or newer could not be verified.', script)
        self.assertIn('The saved Blender could not be verified.', script)
        self.assertIn('(Resolve-Path -LiteralPath $candidate).ProviderPath', script)

    def test_blender_is_probed_for_each_bridge_start(self):
        config = {'url': 'http://host/', 'token': 'synthetic'}
        with tempfile.TemporaryDirectory() as tmp, patch.object(runner, 'home', return_value=Path(tmp)), \
                patch.object(runner, 'load_config', return_value=config), patch.object(runner, 'stop_profile'), \
                patch.object(runner, 'find_chrome', return_value='chrome'), patch.object(runner, 'make_logger'), \
                patch.object(runner, 'find_blender', side_effect=[None, 'blender']) as probe, \
                patch.object(runner, 'serve_bridge') as serve, patch.object(runner, 'supervise', return_value=0) as supervise:
            self.assertEqual(runner.main(['--once']), 0)
            probe.assert_not_called()
            factory = supervise.call_args.kwargs['bridge_factory']
            with patch.object(runner, 'prepare_work') as prepare:
                factory()
                factory()
                self.assertEqual(prepare.call_count, 2)
            self.assertEqual([call.args[2] for call in serve.call_args_list], [None, 'blender'])

    def test_idle_bridge_restarts_chrome(self):
        bridge = Mock()
        bridge.page_is_idle.return_value = True
        first, second = Mock(), Mock()
        first.wait.side_effect = [runner.subprocess.TimeoutExpired('chrome', 1), 0]
        second.wait.side_effect = [KeyboardInterrupt, 0]
        with patch.object(runner, 'launch_code', return_value=('code', 200, True)) as launch, \
                patch.object(runner.subprocess, 'Popen', side_effect=[first, second]), \
                patch.object(runner, 'chrome_job'), patch.object(runner.time, 'sleep') as sleep:
            runner.supervise(Mock(), Mock(), {}, bridge_factory=lambda: nullcontext(bridge))
        first.terminate.assert_called_once()
        self.assertEqual(launch.call_count, 2)
        sleep.assert_called_once_with(10)

    def test_slow_bridge_start_gets_a_fresh_launch_code(self):
        clock = [0]

        @contextmanager
        def factory():
            clock[0] += 45
            yield bridge

        bridge = Mock()
        process = Mock()
        process.wait.return_value = 0
        command = Mock(return_value=['chrome'])
        with patch.object(runner.time, 'monotonic', side_effect=lambda: clock[0]), \
                patch.object(runner.subprocess, 'Popen', return_value=process) as start, \
                patch.object(runner, 'chrome_job'), \
                patch.object(runner, 'launch_code', side_effect=[
                    ('old', 200, True), ('fresh', 200, True), ('old', 200, True), (None, None, False)]):
            self.assertEqual(runner.supervise(command, Mock(), {}, once=True, bridge_factory=factory), 0)
            command.assert_called_once_with('fresh', bridge)
            # The app went away meanwhile: Chrome must not start with a dead code.
            log = Mock()
            self.assertEqual(runner.supervise(command, log, {}, once=True, bridge_factory=factory), 1)
            log.error.assert_called_once_with('The app stopped answering while the bake bridge started.')
            start.assert_called_once()

    def test_redacts_token(self):
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.addFilter(runner.SecretFilter('a+b/c'))
        logger = logging.getLogger('test.runner'); logger.handlers = [handler]; logger.setLevel(logging.INFO)
        logger.info('bad %s %s', 'a+b/c', 'a%2Bb%2Fc')
        self.assertNotIn('a+b/c', stream.getvalue())
        self.assertNotIn('a%2Bb%2Fc', stream.getvalue())

    def test_backoff_and_once(self):
        self.assertEqual([runner.restart_delay(i) for i in range(8)], [10, 20, 40, 80, 160, 300, 300, 300])
        process = unittest.mock.Mock(); process.wait.return_value = 3
        with patch.object(runner.subprocess, 'Popen', return_value=process) as start, patch.object(runner.time, 'sleep') as sleep, patch.object(runner, 'launch_code', return_value=('one-code', 200, False)), patch.object(runner, 'chrome_job'):
            self.assertEqual(runner.supervise(lambda code: ['chrome', code], logging.getLogger('test'), {}, once=True), 3)
            start.assert_called_once(); sleep.assert_not_called()
        sleeps = []
        def stop_after_delays(seconds):
            sleeps.append(seconds)
            if len(sleeps) == 8:
                raise KeyboardInterrupt
        with patch.object(runner.subprocess, 'Popen', return_value=process), patch.object(runner.time, 'monotonic', return_value=0), patch.object(runner.time, 'sleep', side_effect=stop_after_delays), patch.object(runner, 'launch_code', return_value=('one-code', 200, False)), patch.object(runner, 'chrome_job'):
            with self.assertRaises(KeyboardInterrupt):
                runner.supervise(lambda code: ['chrome', code], logging.getLogger('test'), {})
        self.assertEqual(sleeps, [10, 20, 40, 80, 160, 300, 300, 300])

    def test_job_object_assigned_and_closed_by_supervisor(self):
        kernel = Mock()
        kernel.CreateJobObjectW.return_value = 123
        process = Mock(_handle=456)
        process.wait.return_value = 0
        events = []
        kernel.AssignProcessToJobObject.side_effect = lambda *a: events.append('assign') or 1
        process.wait.side_effect = lambda: events.append('wait') or 0
        def limits(handle, kind, pointer, size):
            self.assertEqual(handle, 123)
            self.assertEqual(kind, 9)
            self.assertEqual(pointer._obj.Basic.LimitFlags, 0x2000)
            return 1
        kernel.SetInformationJobObject.side_effect = limits
        with patch.object(runner.os, 'name', 'nt'), patch.object(runner.ctypes, 'WinDLL', return_value=kernel, create=True), patch.object(runner.subprocess, 'Popen', return_value=process), patch.object(runner, 'launch_code', return_value=('one-code', 200, False)):
            self.assertEqual(runner.supervise(lambda code: ['chrome', code], Mock(), {}, once=True), 0)
        kernel.CreateJobObjectW.assert_called_once_with(None, None)
        kernel.AssignProcessToJobObject.assert_called_once_with(123, 456)
        kernel.CloseHandle.assert_called_once_with(123)
        self.assertEqual(events, ['assign', 'wait'])

    def test_exact_profile_filter_and_cleanup(self):
        profile = r'C:\Users\test\Runner Home\profile'
        for argument in ['"--user-data-dir=' + profile + '"', '--user-data-dir="' + profile + '"']:
            self.assertTrue(runner.profile_matches('chrome.exe ' + argument + ' --headless', profile))
        self.assertTrue(runner.profile_matches('chrome --user-data-dir=C:\\runner\\profile', r'c:\runner\profile'))
        for line in ['chrome --user-data-dir="' + profile + '-other"',
                     'chrome --other-user-data-dir="' + profile + '"',
                     'chrome https://host/?--user-data-dir=' + profile, 'chrome --user-data-dir=C:\\other\\profile', None]:
            self.assertFalse(runner.profile_matches(line, profile), line)
        rows = [{'ProcessId': 11, 'CommandLine': 'chrome "--user-data-dir=' + profile + '"'},
                {'ProcessId': 12, 'CommandLine': 'chrome "--user-data-dir=' + profile + '-other"'}]
        with patch.object(runner.os, 'name', 'nt'), patch.object(runner.subprocess, 'CREATE_NO_WINDOW', 0, create=True), patch.object(runner.subprocess, 'run', side_effect=[Mock(stdout=json.dumps(rows)), Mock()]) as call:
            runner.stop_profile(profile)
        self.assertEqual(call.call_count, 2)
        self.assertEqual(call.call_args.args[0], ['taskkill.exe', '/PID', '11', '/T', '/F'])

    def test_waits_for_app_before_each_launch(self):
        events = []
        checks = iter([(None, None, False), (None, 401, False), ('first-code', 200, False),
                       (None, None, False), ('second-code', 200, True)])
        def check(*args):
            value = next(checks); events.append(('check', value)); return value
        def launch(*args, **kwargs):
            events.append(('launch', args[0][-1]))
            if len([e for e in events if e[0] == 'launch']) == 2:
                raise KeyboardInterrupt
            return Mock(wait=lambda: 0)
        with patch.object(runner, 'launch_code', side_effect=check), patch.object(runner, 'chrome_job'), patch.object(runner.subprocess, 'Popen', side_effect=launch), patch.object(runner.time, 'sleep') as sleep, patch.object(runner.time, 'monotonic', return_value=0):
            runner.supervise(lambda code: ['chrome', code], Mock(), {})
        self.assertEqual(events, [('check', (None, None, False)), ('check', (None, 401, False)), ('check', ('first-code', 200, False)), ('launch', 'first-code'), ('check', (None, None, False)), ('check', ('second-code', 200, True)), ('launch', 'second-code')])
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [10, 60, 40, 80])

    def test_supervisor_negotiates_bridge_and_closes_it_with_chrome(self):
        events = []
        bridge = object()

        @contextmanager
        def factory():
            events.append('open')
            try:
                yield bridge
            finally:
                events.append('close')

        command = Mock(return_value=['chrome'])
        process = Mock()
        process.wait.side_effect = lambda **_: events.append('exit') or 0
        with patch.object(runner, 'launch_code', side_effect=[('old', 200, False), ('new', 200, True)]), \
                patch.object(runner.subprocess, 'Popen', return_value=process), patch.object(runner, 'chrome_job'):
            runner.supervise(command, Mock(), {}, once=True, bridge_factory=factory)
            command.assert_called_once_with('old')
            self.assertEqual(events, ['exit'])
            events.clear()
            command.reset_mock()
            runner.supervise(command, Mock(), {}, once=True, bridge_factory=factory)
            command.assert_called_once_with('new', bridge)
            self.assertEqual(events, ['open', 'exit', 'close'])

    def test_launch_code_http_status_is_logged(self):
        for status in (401, 404, 405, 500):
            logger = Mock()
            with patch.object(runner, 'launch_code', return_value=(None, status, False)), patch.object(runner.time, 'sleep', side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    runner.supervise(Mock(), logger, {})
            logger.info.assert_any_call('Runner token refused (HTTP 401)' if status == 401 else
                                       f'Bake runner check failed: HTTP {status}')

    def test_startup_cleanup_and_config_free_stop(self):
        directory = Path(tempfile.gettempdir()) / 'synthetic-runner'
        config = {'url': 'http://host/', 'token': 'synthetic'}
        with patch.object(runner, 'home', return_value=directory), patch.object(runner, 'load_config', return_value=config) as load, patch.object(runner, 'stop_profile') as stop, patch.object(runner, 'find_chrome', return_value='chrome'), patch.object(runner, 'make_logger'), patch.object(runner, 'supervise', return_value=0) as supervise:
            self.assertEqual(runner.main(['--once']), 0)
            stop.assert_called_once_with(directory / 'profile')
            supervise.assert_called_once()
            load.reset_mock(); stop.reset_mock()
            self.assertEqual(runner.main(['--stop-profile']), 0)
            stop.assert_called_once_with(directory / 'profile')
            load.assert_not_called()

    def test_check_200_and_401(self):
        class Handler(BaseHTTPRequestHandler):
            code = 200
            def do_GET(self):
                self.server.seen = (self.path, self.headers.get('X-Runner-Token'), self.headers.get('User-Agent'))
                self.send_response(self.code); self.end_headers()
            def log_message(self, *args):
                pass
        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
            try:
                config = {'url': f'http://127.0.0.1:{server.server_port}/ingress/', 'token': 'synthetic'}
                self.assertEqual(runner.check(config), 0)
                self.assertEqual(server.seen, ('/ingress/api/house/bake-queue', 'synthetic', 'ChauffeurBakeRunner/1.0'))
                Handler.code = 401
                self.assertEqual(runner.check(config), 1)
            finally:
                server.shutdown(); thread.join()


    def test_launch_code_post_and_failures(self):
        class Handler(BaseHTTPRequestHandler):
            code = 200
            payload = {'code': 'a' * 32}
            def do_POST(self):
                self.server.seen = (self.path, self.headers.get('X-Runner-Token'), self.headers.get('User-Agent'))
                self.send_response(self.code); self.end_headers()
                self.wfile.write(json.dumps(self.payload).encode())
            def log_message(self, *args):
                pass
        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
            try:
                config = {'url': f'http://127.0.0.1:{server.server_port}/prefix/', 'token': 'synthetic'}
                self.assertEqual(runner.launch_code(config), ('a' * 32, 200, False))
                self.assertEqual(server.seen, ('/prefix/api/house/bake-queue/launch-code', 'synthetic', 'ChauffeurBakeRunner/1.0'))
                Handler.payload = {'code': 'a' * 32, 'bridge': True}
                self.assertEqual(runner.launch_code(config), ('a' * 32, 200, True))
                Handler.payload = {'code': 'bad code'}
                self.assertEqual(runner.launch_code(config), (None, 200, False))
                Handler.code = 401
                self.assertEqual(runner.launch_code(config), (None, 401, False))
            finally:
                server.shutdown(); thread.join()
        with patch.object(runner, 'urlopen', side_effect=OSError('offline')):
            self.assertEqual(runner.launch_code(config), (None, None, False))
        with patch.object(runner, 'runner_request', return_value=(200, b'invalid JSON')):
            self.assertEqual(runner.launch_code(config), (None, 200, False))

    def test_install_checks_before_registration(self):
        script = Path('tools/bake_runner/install.ps1').read_text(encoding='utf-8')
        check = script.index('& $python $launcher --check')
        refuse = script.index("throw 'The connection check failed. Check the URL and token.'")
        self.assertLess(script.index('Copy-Item'), check)
        self.assertLess(check, refuse)
        self.assertLess(refuse, script.index('Register-ScheduledTask'))

    def test_startup_cleanup_failure_is_logged_and_supervision_continues(self):
        directory = Path(tempfile.gettempdir()) / 'synthetic-runner'
        config = {'url': 'http://host/', 'token': 'synthetic'}
        for error in (OSError('CIM failed'), ValueError('bad JSON'), RuntimeError('unexpected')):
            logger = Mock()
            with patch.object(runner, 'home', return_value=directory), patch.object(runner, 'load_config', return_value=config), patch.object(runner, 'stop_profile', side_effect=error), patch.object(runner, 'find_chrome', return_value='chrome'), patch.object(runner, 'make_logger', return_value=logger), patch.object(runner, 'supervise', return_value=0) as supervise:
                self.assertEqual(runner.main(['--once']), 0)
            logger.error.assert_called_once_with('Could not clean up an old runner Chrome')
            supervise.assert_called_once()

    def test_explicit_stop_profile_failure_stays_nonzero(self):
        directory = Path(tempfile.gettempdir()) / 'synthetic-runner'
        for error in (OSError('CIM failed'), ValueError('bad JSON'), runner.subprocess.CalledProcessError(1, 'synthetic')):
            with patch.object(runner, 'home', return_value=directory), patch.object(runner, 'stop_profile', side_effect=error), patch.object(runner, 'load_config') as load, patch.object(runner, 'supervise') as supervise:
                self.assertEqual(runner.main(['--stop-profile']), 1)
            load.assert_not_called()
            supervise.assert_not_called()

    def test_job_containment_and_start_failures_have_distinct_logs(self):
        for containment in (False, True):
            process, logger = Mock(), Mock()
            with patch.object(runner, 'launch_code', return_value=('one-code', 200, False)), patch.object(runner.subprocess, 'Popen', side_effect=None if containment else OSError('start failed'), return_value=process), patch.object(runner, 'chrome_job', side_effect=OSError('containment failed')):
                self.assertEqual(runner.supervise(lambda code: ['chrome', code], logger, {}, once=True), 1)
            logger.error.assert_called_once_with('Could not contain Chrome in a job object' if containment else 'Chrome could not start')
            self.assertEqual(process.terminate.call_count, int(containment))
            self.assertEqual(process.wait.call_count, int(containment))


STAND_IN = r'''
import json, sys, time
from pathlib import Path
scene = json.loads((Path(sys.argv[1]) / 'scene.json').read_bytes())
out = Path(sys.argv[2])
print(scene['private'], file=sys.stderr, flush=True)
(out / 'bake-details.json').write_text(json.dumps({'private': scene['private']}))
mode = scene['mode']
if mode in ('silence', 'cancel'):
    time.sleep(30)
if mode == 'failure':
    print(json.dumps({'step': 'failed', 'error': 'A test layer failed.'}), flush=True)
    sys.exit(1)
for i, name in enumerate(('sky', 'fill', 'fill-env', 'detail')):
    print(json.dumps({'step': 'pack layer', 'layer': name}), flush=True)
    (out / (name + '.png')).write_bytes(b'png')
(out / 'points.bin').write_bytes(b'point data')
(out / 'baked.json').write_text(json.dumps({'key': 'd' * 32, 'points': {'bytes': 10},
    'layers': [{'id': 'empty', 'bytes': 0}, *[{'id': n, 'bytes': 3} for n in ('sky', 'fill', 'fill-env', 'detail')]]}))
print(json.dumps({'step': 'writing manifest'}), flush=True)
'''


@contextmanager
def receiver():
    class Handler(BaseHTTPRequestHandler):
        def do_PUT(self):
            body = self.rfile.read(int(self.headers['Content-Length']))
            server.calls.append((self.path, self.headers.get('X-Runner-Token'), body))
            status = server.answers.pop(0) if server.answers else 200
            if status is None:
                self.connection.shutdown(socket.SHUT_RDWR)
                return
            if server.accept:
                try:
                    server.accept(self.path, body)
                except Exception as error:
                    server.error = error
                    status = 400
            self.send_response(status)
            self.end_headers()

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        server.calls, server.answers, server.accept, server.error = [], [], None, None
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .05})
        thread.start()
        try:
            yield server, {'url': f'http://127.0.0.1:{server.server_port}/prefix/', 'token': 'synthetic-upload-token'}
        finally:
            server.shutdown()
            thread.join()


class BridgeTests(unittest.TestCase):
    job = '/jobs/' + 'a' * 16

    def request(self, bridge, method, path, body=None, **headers):
        if isinstance(body, dict):
            body = json.dumps(body).encode()
        headers = {'Origin': bridge.origin, 'X-Bridge-Secret': bridge.secret, **headers}
        with closing(HTTPConnection('127.0.0.1', bridge.port, timeout=30)) as connection:
            connection.request(method, path, body, headers)
            with connection.getresponse() as response:
                data = response.read()
                return response.status, json.loads(data) if data else None, response.headers

    @contextmanager
    def fake_bridge(self, mode='success', **options):
        with tempfile.TemporaryDirectory() as tmp, receiver() as (server, config):
            work = Path(tmp) / 'work'
            runner.prepare_work(work)
            script = Path(tmp) / 'stand_in.py'
            script.write_text(STAND_IN, encoding='utf-8')
            popen = runner.subprocess.Popen

            def spawn(command, **kwargs):
                return popen([sys.executable, str(script), command[-3], command[-1]], **kwargs)

            options.setdefault('retry_pauses', (0, 0))
            with patch.object(runner.subprocess, 'Popen', side_effect=spawn), \
                    runner.serve_bridge(config, work, sys.executable, **options) as bridge:
                files = dict.fromkeys(runner.SCENE_FILES, b'fixture')
                files['scene.json'] = json.dumps(dict(lamps=[], suns=[], mode=mode,
                                                      private='synthetic scene name')).encode()
                yield bridge, server, files

    def begin(self, bridge, files):
        body = {'files': {name: len(data) for name, data in files.items()}}
        self.assertEqual(self.request(bridge, 'POST', self.job, body)[0], 201)
        for name, data in files.items():
            self.assertEqual(self.request(bridge, 'PUT', self.job + '/' + name, data)[0], 204)
        self.assertEqual(self.request(bridge, 'POST', self.job + '/bake')[0], 202)

    def wait_for(self, bridge, state, timeout=45):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            status, job, _ = self.request(bridge, 'GET', self.job)
            self.assertEqual(status, 200)
            if job['state'] == state:
                return job
            self.assertNotEqual(job['state'], 'failed', job)
            time.sleep(.05)
        self.fail(f'Timed out waiting for {state}; last state was {job["state"]}.')

    def test_bridge_cors_credentials_and_scene_contract(self):
        with self.fake_bridge() as (bridge, _, files):
            status, identity, _ = self.request(bridge, 'GET', '/')
            self.assertEqual(status, 200)
            from services import twin_bake_queue
            self.assertEqual(identity, {'baker': 'ready', 'scripts': twin_bake_queue.baker_scripts(), 'job': None})
            self.assertEqual(len(bridge.secret), 43)
            args = runner.chrome_args('chrome', bridge.config, 'profile', 'pc', 'code', bridge)
            self.assertIn(f'&bridge={bridge.port}&bridge_secret={bridge.secret}', args[-1])
            self.assertTrue('--disable-features=LocalNetworkAccessChecks' in args)
            self.assertFalse(runner.BridgeServer.allow_reuse_address)
            self.assertEqual(self.request(bridge, 'GET', '/', **{'X-Bridge-Secret': 'wrong'})[0], 403)
            status, _, headers = self.request(bridge, 'GET', '/', Origin='https://other.invalid')
            self.assertEqual(status, 403)
            self.assertIsNone(headers.get('Access-Control-Allow-Origin'))
            status, _, headers = self.request(bridge, 'OPTIONS', self.job, **{'X-Bridge-Secret': ''})
            self.assertEqual(status, 204)
            self.assertEqual(headers.get('Access-Control-Allow-Origin'), bridge.origin)
            self.assertEqual(headers.get('Access-Control-Allow-Private-Network'), 'true')
            self.assertEqual(self.request(bridge, 'OPTIONS', '/', Origin='null')[0], 403)
            size = {name: len(data) for name, data in files.items()}
            self.assertEqual(self.request(bridge, 'POST', self.job, {'files': {**size, '../other': 1}})[0], 400)
            self.assertEqual(self.request(bridge, 'POST', self.job, {'files': {**size, 'pos.f32': 2**31}})[0], 413)
            self.assertEqual(self.request(bridge, 'POST', self.job, {'files': size})[0], 201)
            self.assertEqual(self.request(bridge, 'POST', '/jobs/' + 'b' * 16, {'files': size})[0], 409)
            self.assertEqual(self.request(bridge, 'PUT', self.job + '/other', b'x')[0], 400)
            self.assertEqual(self.request(bridge, 'PUT', self.job + '/pos.f32', b'x')[0], 400)
            self.assertEqual(self.request(bridge, 'POST', self.job + '/bake')[0], 409)
            self.assertEqual(self.request(bridge, 'POST', self.job + '/upload')[0], 409)
            self.assertEqual(self.request(bridge, 'DELETE', self.job)[0], 204)
            self.assertEqual(self.request(bridge, 'DELETE', self.job)[0], 204)
            self.assertEqual(self.request(bridge, 'GET', self.job)[0], 404)

    @unittest.skipUnless(os.name == 'nt', 'Windows holds open files against deletion')
    def test_locked_files_do_not_block_done_delete_reuse_or_startup(self):
        ident = self.job.rsplit('/', 1)[-1]
        logger = Mock()
        size = {name: 7 for name in runner.SCENE_FILES}
        with self.fake_bridge(logger=logger) as (bridge, _, files):
            self.begin(bridge, files)
            self.wait_for(bridge, 'baked')
            leftover = bridge.job.folder
            with (bridge.job.scene / 'pos.f32').open('rb'):
                self.request(bridge, 'POST', self.job + '/upload')
                self.assertEqual(self.wait_for(bridge, 'done')['state'], 'done')
                self.assertEqual(self.request(bridge, 'DELETE', self.job)[0], 204)
                self.assertEqual(self.request(bridge, 'POST', self.job, {'files': size})[0], 201)
                self.assertNotEqual(bridge.job.folder, leftover)
            self.assertEqual(self.request(bridge, 'PUT', self.job + '/pos.f32', b'fixture')[0], 204)
            with (bridge.job.scene / 'pos.f32').open('rb'):
                self.assertEqual(self.request(bridge, 'DELETE', self.job)[0], 204)
                self.assertIsNone(bridge.job)
            runner.prepare_work(bridge.directory, logger=logger)
            self.assertEqual(list(bridge.directory.iterdir()), [])

        with tempfile.TemporaryDirectory() as tmp, ExitStack() as held:
            work = Path(tmp)
            logger.reset_mock()
            with runner.serve_bridge({'url': 'http://host/', 'token': 'test'}, work, 'blender', logger=logger) as bridge:
                bridge.start(ident, {'files': size})
                locked = bridge.job.scene / 'pos.f32'
                locked.touch()
                held.enter_context(locked.open('rb'))
            logger.warning.assert_called_once_with('The PC could not remove temporary bake files.')
            logger.reset_mock()
            runner.prepare_work(work, logger=logger)
            logger.warning.assert_called_once_with('The PC could not remove temporary bake files.')
            self.assertTrue(locked.exists())
            held.close()
            runner.prepare_work(work, logger=logger)
            self.assertEqual(list(work.iterdir()), [])

    def test_refused_put_waits_for_the_declared_body(self):
        with self.fake_bridge() as (bridge, _, _), closing(HTTPConnection('127.0.0.1', bridge.port, timeout=5)) as conn:
            conn.request('PUT', self.job + '/pos.f32', headers={
                'Origin': bridge.origin, 'X-Bridge-Secret': bridge.secret, 'Content-Length': '2097152',
            })
            conn.sock.settimeout(.2)
            with self.assertRaises(TimeoutError):
                conn.sock.recv(1, socket.MSG_PEEK)
            conn.sock.settimeout(5)
            conn.send(b'x' * 2097152)
            with conn.getresponse() as response:
                self.assertEqual(response.status, 404)
                self.assertEqual(json.loads(response.read())['error'], 'That bake job is gone.')

    def test_cancel_and_shutdown_interrupt_refused_puts(self):
        for cancel in (True, False):
            with self.subTest(cancel=cancel), closing(HTTPConnection('127.0.0.1', 0, timeout=2)) as conn:
                draining = threading.Event()
                original_drain = runner.BridgeHandler.drain_put

                def drain(handler):
                    draining.set()
                    original_drain(handler)

                with patch.object(runner.BridgeHandler, 'drain_put', drain), self.fake_bridge() as (bridge, _, _):
                    conn.port = bridge.port
                    conn.request('PUT', self.job + '/pos.f32', headers={
                        'Origin': bridge.origin, 'X-Bridge-Secret': bridge.secret, 'Content-Length': '2097152',
                    })
                    self.assertTrue(draining.wait(2))
                    if cancel:
                        self.assertEqual(self.request(bridge, 'DELETE', self.job)[0], 204)
                        with suppress(ConnectionResetError):
                            self.assertEqual(conn.sock.recv(1), b'')
                if not cancel:
                    with suppress(ConnectionResetError):
                        self.assertEqual(conn.sock.recv(1), b'')

    def test_upload_pauses_are_cancellable_and_errors_keep_their_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            file = directory / 'test.png'
            file.write_bytes(b'png')
            bridge = runner.BakeBridge({'url': 'http://host/', 'token': 'test'}, directory, None)
            self.assertEqual(bridge.retry_pauses, (10, 30, 60, 60, 60, 60))
            job = runner.BridgeJob('a' * 16, directory, {})
            job.status['bakedKey'] = 'd' * 32
            connection = Mock()
            with patch.object(runner, 'HTTPConnection', return_value=connection) as connect, \
                    patch.object(job.cancelled, 'wait', side_effect=[False, True]) as wait:
                connection.connect.side_effect = TimeoutError
                bridge.upload_file(job, file)
                self.assertEqual([call.args for call in wait.call_args_list], [(10,), (30,)])
                self.assertEqual(connect.call_count, 2)
                self.assertLess(connect.call_args.kwargs['timeout'], 60)

            connection.reset_mock(side_effect=True)
            connection.send.side_effect = ConnectionResetError
            connection.getresponse.return_value = nullcontext(Mock(status=413))
            with patch.object(runner, 'HTTPConnection', return_value=connection) as connect:
                with self.assertRaisesRegex(runner.BridgeError, 'HTTP 413'):
                    bridge.upload_file(job, file)
                connect.assert_called_once()
                connection.sock.settimeout.assert_called_once_with(60)


    def test_exhausted_upload_retries_have_final_messages(self):
        cases = [
            (True, 'The PC could not reach the app to upload the baked lighting. Bake again.'),
            (False, 'The app could not accept the baked lighting upload; bake again.'),
        ]
        for refused, message in cases:
            with self.subTest(refused=refused), tempfile.TemporaryDirectory() as tmp:
                directory = Path(tmp)
                file = directory / 'test.png'
                file.write_bytes(b'png')
                bridge = runner.BakeBridge({'url': 'http://host/', 'token': 'test'}, directory, None,
                                           retry_pauses=(.001, .001))
                job = runner.BridgeJob('a' * 16, directory, {})
                job.status['bakedKey'] = 'd' * 32
                connection = Mock()
                if refused:
                    connection.connect.side_effect = ConnectionRefusedError
                else:
                    connection.getresponse.return_value = nullcontext(Mock(status=503))
                with patch.object(runner, 'HTTPConnection', return_value=connection) as connect:
                    with self.assertRaises(runner.BridgeError) as raised:
                        bridge.upload_file(job, file)
                    self.assertEqual(raised.exception.status, 409)
                    self.assertEqual(str(raised.exception), message)
                    self.assertEqual(connect.call_count, len(bridge.retry_pauses) + 1)

    def test_idle_limit_counts_authorised_requests(self):
        with self.fake_bridge(page_idle_timeout=10) as (bridge, _, files):
            size = {name: len(data) for name, data in files.items()}
            with patch.object(runner.time, 'monotonic', return_value=100) as now:
                self.assertFalse(bridge.page_is_idle())
                self.assertEqual(self.request(bridge, 'POST', self.job, {'files': size})[0], 201)
                now.return_value = 109
                self.assertEqual(self.request(bridge, 'GET', '/')[0], 200)
                now.return_value = 111
                self.assertFalse(bridge.page_is_idle())
                now.return_value = 118
                self.assertEqual(self.request(bridge, 'GET', '/', **{'X-Bridge-Secret': 'wrong'})[0], 403)
                now.return_value = 119
                self.assertTrue(bridge.page_is_idle())

    def test_upload_bytes_keep_the_page_alive_without_another_request(self):
        with self.fake_bridge(page_idle_timeout=10) as (bridge, _, files), \
                closing(HTTPConnection('127.0.0.1', bridge.port, timeout=2)) as conn, \
                patch.object(runner.time, 'monotonic', return_value=100) as now:
            size = {name: len(data) for name, data in files.items()}
            self.assertEqual(self.request(bridge, 'POST', self.job, {'files': size})[0], 201)
            headers_seen = threading.Event()
            bytes_seen = threading.Event()
            activity = bridge.activity

            def record_activity():
                activity()
                if headers_seen.is_set():
                    bytes_seen.set()
                else:
                    headers_seen.set()

            with patch.object(bridge, 'activity', side_effect=record_activity):
                conn.request('PUT', self.job + '/pos.f32', headers={
                    'Origin': bridge.origin, 'X-Bridge-Secret': bridge.secret, 'Content-Length': '7',
                })
                self.assertTrue(headers_seen.wait(2))
                now.return_value = 109
                conn.send(b'f')
                self.assertTrue(bytes_seen.wait(2))
                now.return_value = 111
                self.assertFalse(bridge.page_is_idle())
                conn.send(b'ixture')
                with conn.getresponse() as response:
                    self.assertEqual(response.status, 204)

    def test_missing_blender_and_fresh_chrome_secret(self):
        with tempfile.TemporaryDirectory() as tmp, receiver() as (_, config):
            work = Path(tmp)
            with runner.serve_bridge(config, work, None) as bridge:
                first = bridge.secret
                self.assertEqual(self.request(bridge, 'GET', '/')[1]['baker'], 'no-blender')
            with runner.serve_bridge(config, work, None) as bridge:
                self.assertNotEqual(bridge.secret, first)

    def test_connection_outage_recovers_after_four_attempts(self):
        with self.fake_bridge(retry_pauses=(0, 0, 0, 0, 0, 0)) as (bridge, receiver, files):
            self.begin(bridge, files)
            self.wait_for(bridge, 'baked')
            original = runner.HTTPConnection
            attempts = []
            def connect(*args, **kwargs):
                attempts.append(1)
                connection = original(*args, **kwargs)
                if len(attempts) <= 4:
                    connection.connect = lambda: (_ for _ in ()).throw(ConnectionRefusedError())
                return connection
            with patch.object(runner, 'HTTPConnection', side_effect=connect):
                self.assertEqual(self.request(bridge, 'POST', self.job + '/upload')[0], 202)
                self.wait_for(bridge, 'done')
            self.assertEqual(len(attempts), 10)
            self.assertEqual([path.rsplit('/', 1)[-1] for path, _, _ in receiver.calls],
                             ['sky.png', 'fill.png', 'fill-env.png', 'detail.png', 'points.bin', 'd' * 32])

    def test_success_retry_file_order_and_no_private_logs(self):
        logs = io.StringIO()
        with redirect_stderr(logs), self.fake_bridge() as (bridge, receiver, files):
            receiver.answers[:] = [None, 503, 409]  # Stored, answer lost, then a hiccup.
            self.begin(bridge, files)
            baked = self.wait_for(bridge, 'baked')
            self.assertEqual((baked['done'], baked['total'], baked['bakedKey']), (4, 4, 'd' * 32))
            self.assertEqual(self.request(bridge, 'POST', self.job + '/upload')[0], 202)
            done = self.wait_for(bridge, 'done')
            self.assertEqual((done['done'], done['total']), (6, 6))
            paths = [path.rsplit('/', 1)[-1] for path, _, _ in receiver.calls]
            self.assertEqual(paths, ['sky.png'] * 3 + ['fill.png', 'fill-env.png', 'detail.png', 'points.bin', 'd' * 32])
            self.assertEqual(set(receiver.calls[:3]), {receiver.calls[0]})
            self.assertTrue(all(token == bridge.config['token'] for _, token, _ in receiver.calls))
            self.assertEqual(list(bridge.directory.iterdir()), [])
            for value in (bridge.secret, bridge.config['token'], 'synthetic scene name'):
                self.assertNotIn(value, logs.getvalue())

    def test_upload_conflict_without_lost_response_fails(self):
        with self.fake_bridge() as (bridge, receiver, files):
            receiver.answers[:] = [503, 409]
            self.begin(bridge, files)
            self.wait_for(bridge, 'baked')
            self.request(bridge, 'POST', self.job + '/upload')
            result = self.wait_for(bridge, 'failed')
            self.assertIn('HTTP 409', result['error'])
            self.assertEqual(len(receiver.calls), 2)
            self.assertEqual([file.name for file in bridge.directory.iterdir()], ['bake-details.json'])

    def test_blender_failure_silence_cancel_and_chrome_exit(self):
        for mode, error in [('failure', 'A test layer failed.'),
                            ('silence', 'Blender stopped reporting progress. Bake again.')]:
            # The stand-in can need seconds to start on a full PC, and must write its details first.
            silent = 8 if mode == 'silence' else 40
            with self.subTest(mode=mode), self.fake_bridge(mode, silent_timeout=silent) as (bridge, _, files):
                self.begin(bridge, files)
                self.assertEqual(self.wait_for(bridge, 'failed')['error'], error)
                self.assertEqual([file.name for file in bridge.directory.iterdir()], ['bake-details.json'])
        for delete in (True, False):
            with self.fake_bridge('cancel') as (bridge, _, files):
                self.begin(bridge, files)
                work = bridge.directory
                job = bridge.job
                if delete:
                    self.assertEqual(self.request(bridge, 'DELETE', self.job)[0], 204)
                    self.assertEqual(list(work.iterdir()), [])
            self.assertFalse(job.worker.is_alive())
            self.assertFalse(job.folder.exists())

    def test_output_size_is_checked_before_any_upload(self):
        with self.fake_bridge() as (bridge, receiver, files):
            with patch.object(runner, 'MAX_UPLOAD_BYTES', 40):
                self.begin(bridge, files)
                self.assertIn('64 MB', self.wait_for(bridge, 'failed')['error'])
            self.assertEqual(receiver.calls, [])

    @unittest.skipUnless(os.environ.get('BLENDER'), 'set BLENDER to exercise the real baker through the bridge')
    def test_real_blender_bridge_and_manifest(self):
        from baked_cycles_fixture import fixture, panel
        from services import twin_baked, twin_store

        with tempfile.TemporaryDirectory() as tmp, receiver() as (server, config):
            directory = Path(tmp)
            work = directory / 'work'
            runner.prepare_work(work)
            scene = fixture(directory, 'fixture', panel(0, 0, 0, 1), [(0, 8, 8)])
            files = {file.name: file.read_bytes() for file in scene.iterdir()}

            def store(path, body):
                key, *name = path.split('/baked/', 1)[1].split('/')
                if not name:
                    twin_baked.save_manifest(key, json.loads(body))
                else:
                    twin_baked.save_layer(key, name[0].removesuffix('.png'), body)

            started = time.monotonic()
            blender = runner.find_blender({'blender': os.environ['BLENDER']})
            self.assertIsNotNone(blender)
            with patch.object(twin_store, 'DATA_DIR', tmp), patch.dict(os.environ, OPTIX_CACHE_PATH=tmp), \
                    runner.serve_bridge(config, work, blender) as bridge:
                server.accept = store
                self.begin(bridge, files)
                ready = self.wait_for(bridge, 'baked', timeout=max(1, 58 - (time.monotonic() - started)))
                self.assertEqual(self.request(bridge, 'POST', self.job + '/upload')[0], 202)
                try:
                    self.wait_for(bridge, 'done', timeout=max(1, 59 - (time.monotonic() - started)))
                except AssertionError:
                    if server.error:
                        raise server.error
                    raise
                self.assertIsNone(server.error)
                self.assertIsNotNone(twin_baked.manifest(ready['bakedKey']))
                self.assertLess(time.monotonic() - started, 60)
                print(f'Real Blender bake and upload finished in {time.monotonic() - started:.1f} s.')


if __name__ == '__main__':
    unittest.main(verbosity=2)
