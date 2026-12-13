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
from unittest.mock import patch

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
        args = runner.chrome_args(Path('chrome.exe'), {'url': 'https://host/prefix/', 'token': 'a+b/c'}, profile, 'desktop')
        self.assertEqual(args, ['chrome.exe', '--headless=new', '--use-angle=d3d11',
            '--enable-gpu-rasterization', '--ignore-gpu-blocklist', '--disable-background-timer-throttling',
            '--disable-renderer-backgrounding', '--no-first-run', '--user-data-dir=' + str(profile),
            'https://host/prefix/house/twin/bake-runner?runner_token=a%2Bb%2Fc&runner=desktop'])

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
        with patch.object(runner.subprocess, 'Popen', return_value=process) as start, patch.object(runner.time, 'sleep') as sleep:
            self.assertEqual(runner.supervise(['chrome'], logging.getLogger('test'), once=True), 3)
            start.assert_called_once(); sleep.assert_not_called()
        sleeps = []
        def stop_after_delays(seconds):
            sleeps.append(seconds)
            if len(sleeps) == 8:
                raise KeyboardInterrupt
        with patch.object(runner.subprocess, 'Popen', return_value=process), patch.object(runner.time, 'monotonic', return_value=0), patch.object(runner.time, 'sleep', side_effect=stop_after_delays):
            with self.assertRaises(KeyboardInterrupt):
                runner.supervise(['chrome'], logging.getLogger('test'))
        self.assertEqual(sleeps, [10, 20, 40, 80, 160, 300, 300, 300])

    def test_check_200_and_401(self):
        class Handler(BaseHTTPRequestHandler):
            code = 200
            def do_GET(self):
                self.server.seen = (self.path, self.headers.get('X-Runner-Token'))
                self.send_response(self.code); self.end_headers()
            def log_message(self, *args):
                pass
        with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
            try:
                config = {'url': f'http://127.0.0.1:{server.server_port}/ingress/', 'token': 'synthetic'}
                self.assertEqual(runner.check(config), 0)
                self.assertEqual(server.seen, ('/ingress/api/house/bake-queue', 'synthetic'))
                Handler.code = 401
                self.assertEqual(runner.check(config), 1)
            finally:
                server.shutdown(); thread.join()


if __name__ == '__main__':
    unittest.main(verbosity=2)
