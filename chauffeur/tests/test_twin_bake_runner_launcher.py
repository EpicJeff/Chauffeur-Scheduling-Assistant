"""Launcher checks use only temporary config and a loopback HTTP stub."""
import importlib.util
import io
import json
import logging
from pathlib import Path
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch, Mock

spec = importlib.util.spec_from_file_location('bake_runner', Path('tools/bake_runner/bake_runner.py'))
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class LauncherTests(unittest.TestCase):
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
        with patch.object(runner.subprocess, 'Popen', return_value=process) as start, patch.object(runner.time, 'sleep') as sleep, patch.object(runner, 'launch_code', return_value=('one-code', 200)), patch.object(runner, 'chrome_job'):
            self.assertEqual(runner.supervise(lambda code: ['chrome', code], logging.getLogger('test'), {}, once=True), 3)
            start.assert_called_once(); sleep.assert_not_called()
        sleeps = []
        def stop_after_delays(seconds):
            sleeps.append(seconds)
            if len(sleeps) == 8:
                raise KeyboardInterrupt
        with patch.object(runner.subprocess, 'Popen', return_value=process), patch.object(runner.time, 'monotonic', return_value=0), patch.object(runner.time, 'sleep', side_effect=stop_after_delays), patch.object(runner, 'launch_code', return_value=('one-code', 200)), patch.object(runner, 'chrome_job'):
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
        with patch.object(runner.os, 'name', 'nt'), patch.object(runner.ctypes, 'WinDLL', return_value=kernel, create=True), patch.object(runner.subprocess, 'Popen', return_value=process), patch.object(runner, 'launch_code', return_value=('one-code', 200)):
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
        checks = iter([(None, None), (None, 401), ('first-code', 200), (None, None), ('second-code', 200)])
        def check(*args):
            value = next(checks); events.append(('check', value)); return value
        def launch(*args, **kwargs):
            events.append(('launch', args[0][-1]))
            if len([e for e in events if e[0] == 'launch']) == 2:
                raise KeyboardInterrupt
            return Mock(wait=lambda: 0)
        with patch.object(runner, 'launch_code', side_effect=check), patch.object(runner, 'chrome_job'), patch.object(runner.subprocess, 'Popen', side_effect=launch), patch.object(runner.time, 'sleep') as sleep, patch.object(runner.time, 'monotonic', return_value=0):
            runner.supervise(lambda code: ['chrome', code], Mock(), {})
        self.assertEqual(events, [('check', (None, None)), ('check', (None, 401)), ('check', ('first-code', 200)), ('launch', 'first-code'), ('check', (None, None)), ('check', ('second-code', 200)), ('launch', 'second-code')])
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [10, 60, 40, 80])

    def test_launch_code_http_status_is_logged(self):
        for status in (401, 404, 405, 500):
            logger = Mock()
            with patch.object(runner, 'launch_code', return_value=(None, status)), patch.object(runner.time, 'sleep', side_effect=KeyboardInterrupt):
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
                self.assertEqual(runner.launch_code(config), ('a' * 32, 200))
                self.assertEqual(server.seen, ('/prefix/api/house/bake-queue/launch-code', 'synthetic', 'ChauffeurBakeRunner/1.0'))
                Handler.payload = {'code': 'bad code'}
                self.assertEqual(runner.launch_code(config), (None, 200))
                Handler.code = 401
                self.assertEqual(runner.launch_code(config), (None, 401))
            finally:
                server.shutdown(); thread.join()
        with patch.object(runner, 'urlopen', side_effect=OSError('offline')):
            self.assertEqual(runner.launch_code(config), (None, None))
        with patch.object(runner, 'runner_request', return_value=(200, b'invalid JSON')):
            self.assertEqual(runner.launch_code(config), (None, 200))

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
            with patch.object(runner, 'launch_code', return_value=('one-code', 200)), patch.object(runner.subprocess, 'Popen', side_effect=None if containment else OSError('start failed'), return_value=process), patch.object(runner, 'chrome_job', side_effect=OSError('containment failed')):
                self.assertEqual(runner.supervise(lambda code: ['chrome', code], logger, {}, once=True), 1)
            logger.error.assert_called_once_with('Could not contain Chrome in a job object' if containment else 'Chrome could not start')
            self.assertEqual(process.terminate.call_count, int(containment))
            self.assertEqual(process.wait.call_count, int(containment))


if __name__ == '__main__':
    unittest.main(verbosity=2)
