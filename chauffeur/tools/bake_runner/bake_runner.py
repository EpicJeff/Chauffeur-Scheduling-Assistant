"""Run the GPU bake page in a dedicated Chrome profile (standard library only)."""
import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import socket
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen


def home():
    return Path(os.environ['LOCALAPPDATA']) / 'ChauffeurBakeRunner'


def load_config(path):
    config = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if not isinstance(config, dict):
        raise ValueError('Config must be a JSON object.')
    url, token = config.get('url'), config.get('token')
    if not isinstance(url, str) or not url.endswith('/'):
        raise ValueError('Config url must end in /.')
    parsed = urlsplit(url)
    if (parsed.scheme not in ('http', 'https') or not parsed.netloc or parsed.username
            or parsed.password or parsed.query or parsed.fragment):
        raise ValueError('Config url must be an HTTP(S) app base URL without credentials or query.')
    if not isinstance(token, str) or not token.strip() or '\r' in token or '\n' in token:
        raise ValueError('Config token is required.')
    if config.get('chrome') is not None and not isinstance(config['chrome'], str):
        raise ValueError('Config chrome must be a path.')
    return config


def find_chrome(config, environ=None):
    environ = os.environ if environ is None else environ
    configured = config.get('chrome')
    paths = ([Path(configured)] if configured else []) + [
        Path(environ[name]) / 'Google/Chrome/Application/chrome.exe'
        for name in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA') if environ.get(name)]
    for path in paths:
        if path.is_file():
            return path
    raise FileNotFoundError('Chrome was not found; set chrome in config.json.')


def chrome_args(chrome, config, profile, hostname):
    # This profile belongs only to the runner. Never reuse a person's Chrome
    # profile: its device identity could hide a revoked runner credential.
    query = urlencode({'runner_token': config['token'], 'runner': hostname})
    return [str(chrome), '--headless=new', '--use-angle=d3d11', '--enable-gpu-rasterization',
            '--ignore-gpu-blocklist', '--disable-background-timer-throttling',
            '--disable-renderer-backgrounding', '--no-first-run', '--user-data-dir=' + str(profile),
            urljoin(config['url'], 'house/twin/bake-runner') + '?' + query]


class SecretFilter(logging.Filter):
    def __init__(self, token):
        super().__init__()
        self.secrets = (token, quote(token, safe=''), quote(token, safe='').replace('%20', '+'))

    def filter(self, record):
        message = record.getMessage()
        for secret in self.secrets:
            if secret:
                message = message.replace(secret, '[redacted]')
        record.msg, record.args = message, ()
        return True


def make_logger(directory, token):
    directory.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger('chauffeur.bake-runner')
    logger.setLevel(logging.INFO)
    logger.propagate = False
    handler = RotatingFileHandler(directory / 'runner.log', maxBytes=1024 * 1024, backupCount=2, encoding='utf-8')
    handler.addFilter(SecretFilter(token))
    handler.setFormatter(logging.Formatter('%(asctime)s %(message)s'))
    logger.addHandler(handler)
    return logger


def restart_delay(attempt):
    return min(10 * 2 ** min(max(0, attempt), 5), 300)


def supervise(args, logger, once=False):
    attempt = 0
    while True:
        process = None
        started = time.monotonic()
        try:
            logger.info('Starting Chrome bake runner')
            # Chrome can print its startup URL on stderr; never retain it.
            process = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            code = process.wait()
            logger.info('Chrome exited with status %s', code)
        except OSError:
            code = 1
            logger.error('Chrome could not start')
        except KeyboardInterrupt:
            if process is not None:
                process.terminate()
                process.wait()
            return 0
        if once:
            return code
        if time.monotonic() - started >= 300:
            attempt = 0
        delay = restart_delay(attempt)
        logger.info('Restarting Chrome in %s seconds', delay)
        time.sleep(delay)
        attempt += 1


def check(config):
    request = Request(urljoin(config['url'], 'api/house/bake-queue'), headers={'X-Runner-Token': config['token']})
    try:
        with urlopen(request, timeout=15) as response:
            code = response.status
    except HTTPError as error:
        code = error.code
        error.close()
    except (OSError, URLError):
        print('Bake runner check failed: URL is unreachable.')
        return 1
    if code == 200:
        print('Bake runner check: OK (HTTP 200).')
        return 0
    print(f'Bake runner check failed: HTTP {code}.')
    return 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--once', action='store_true', help='Run one foreground Chrome session without restarting.')
    parser.add_argument('--check', action='store_true', help='Check the app URL and credential without starting Chrome.')
    args = parser.parse_args(argv)
    try:
        directory = home()
        config = load_config(directory / 'config.json')
        if args.check:
            return check(config)
        logger = make_logger(directory, config['token'])
        command = chrome_args(find_chrome(config), config, directory / 'profile', socket.gethostname())
        return supervise(command, logger, once=args.once)
    except (ValueError, OSError, KeyError):
        # Do not print raw JSON/OS errors: they may contain config contents.
        print('Bake runner could not load its config or find Chrome. Check config.json and README.md.')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
