"""Run the GPU bake page in a dedicated Chrome profile (standard library only)."""
import argparse
import ctypes
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import ntpath
from pathlib import Path
import socket
import re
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


def chrome_args(chrome, config, profile, hostname, code):
    # This profile belongs only to the runner. Never reuse a person's Chrome
    # profile: its device identity could hide a revoked runner credential.
    query = urlencode({'runner_code': code, 'runner': hostname})
    return [str(chrome), '--headless=new', '--use-angle=d3d11', '--enable-gpu-rasterization',
            '--ignore-gpu-blocklist', '--disable-background-timer-throttling',
            '--disable-renderer-backgrounding', '--no-first-run', '--disk-cache-size=805306368',
            '--user-data-dir=' + str(profile),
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


def profile_matches(command_line, profile):
    """Match one whole Chrome argument, never a prefix of another profile."""
    pattern = r'(?:^|\s)(?:"--user-data-dir=([^"]*)"|--user-data-dir=(?:"([^"]*)"|(\S+)))(?=\s|$)'
    expected = ntpath.normcase(ntpath.normpath(str(profile)))
    return any(ntpath.normcase(ntpath.normpath(next(v for v in match.groups() if v is not None))) == expected
               for match in re.finditer(pattern, command_line or '', re.I))


def stop_profile(profile):
    if os.name != 'nt':
        return
    # Capture only in memory: command lines can contain short-lived launch codes.
    result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
        "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress"],
        capture_output=True, text=True, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    rows = json.loads(result.stdout or '[]')
    for row in rows if isinstance(rows, list) else [rows]:
        if row and profile_matches(row.get('CommandLine'), profile):
            subprocess.run(['taskkill.exe', '/PID', str(int(row['ProcessId'])), '/T', '/F'],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=subprocess.CREATE_NO_WINDOW)


def chrome_job(process):
    """Closing this handle (including on launcher death) kills Chrome's tree."""
    if os.name != 'nt':
        return None
    from ctypes import wintypes
    class BasicLimits(ctypes.Structure):
        _fields_ = [('ProcessTime', ctypes.c_longlong), ('JobTime', ctypes.c_longlong),
                    ('LimitFlags', wintypes.DWORD), ('MinWorkingSet', ctypes.c_size_t),
                    ('MaxWorkingSet', ctypes.c_size_t), ('ActiveProcessLimit', wintypes.DWORD),
                    ('Affinity', ctypes.c_size_t), ('PriorityClass', wintypes.DWORD),
                    ('SchedulingClass', wintypes.DWORD)]
    class IOCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in
                    ('ReadOps', 'WriteOps', 'OtherOps', 'ReadBytes', 'WriteBytes', 'OtherBytes')]
    class ExtendedLimits(ctypes.Structure):
        _fields_ = [('Basic', BasicLimits), ('IO', IOCounters), ('ProcessMemory', ctypes.c_size_t),
                    ('JobMemory', ctypes.c_size_t), ('PeakProcessMemory', ctypes.c_size_t),
                    ('PeakJobMemory', ctypes.c_size_t)]
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.SetInformationJobObject.restype = wintypes.BOOL
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    handle = kernel.CreateJobObjectW(None, None)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        limits = ExtendedLimits()
        limits.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not kernel.SetInformationJobObject(handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            raise ctypes.WinError(ctypes.get_last_error())
        if not kernel.AssignProcessToJobObject(handle, int(process._handle)):
            raise ctypes.WinError(ctypes.get_last_error())
    except Exception:
        kernel.CloseHandle(handle)
        raise
    return lambda: kernel.CloseHandle(handle)


def supervise(args, logger, config, once=False):
    attempt = 0
    while True:
        while True:
            code, status = launch_code(config)
            if code:
                break
            logger.info('Runner token refused (HTTP 401)' if status == 401 else
                        f'Bake runner check failed: HTTP {status}' if status is not None else
                        'Bake runner check failed: app unreachable or invalid response.')
            delay = 60 if status == 401 else restart_delay(attempt)
            logger.info('Retrying app in %s seconds', delay)
            time.sleep(delay)
            attempt += 1
        process = None
        close_job = None
        containing = False
        started = time.monotonic()
        try:
            logger.info('Starting Chrome bake runner')
            # Chrome can print its startup URL on stderr; never retain it.
            process = subprocess.Popen(args(code), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            containing = True
            close_job = chrome_job(process)
            containing = False
            code = process.wait()
            logger.info('Chrome exited with status %s', code)
        except OSError:
            if process is not None:
                process.terminate()
                process.wait()
            code = 1
            logger.error('Could not contain Chrome in a job object' if containing else 'Chrome could not start')
        except KeyboardInterrupt:
            if process is not None:
                process.terminate()
                process.wait()
            return 0
        finally:
            if close_job:
                close_job()
        if once:
            return code
        if time.monotonic() - started >= 300:
            attempt = 0
        delay = restart_delay(attempt)
        logger.info('Restarting Chrome in %s seconds', delay)
        time.sleep(delay)
        attempt += 1


def runner_request(config, path, method='GET'):
    request = Request(urljoin(config['url'], path), method=method,
                      headers={'X-Runner-Token': config['token'],
                               # Cloudflare (error 1010) refuses urllib's default agent.
                               'User-Agent': 'ChauffeurBakeRunner/1.0'})
    try:
        with urlopen(request, timeout=15) as response:
            return response.status, response.read()
    except HTTPError as error:
        code = error.code
        error.close()
        return code, b''
    except (OSError, URLError):
        return None, b''


def launch_code(config):
    status, body = runner_request(config, 'api/house/bake-queue/launch-code', 'POST')
    if status == 200:
        try:
            code = json.loads(body).get('code')
            if isinstance(code, str) and re.fullmatch(r'[A-Za-z0-9_-]{32}', code):
                return code, status
        except (ValueError, AttributeError):
            pass
    return None, status


def check(config, logger=None):
    report = logger.info if logger else print
    code, _ = runner_request(config, 'api/house/bake-queue')
    if code == 200:
        report('Bake runner check: OK (HTTP 200).')
        return 0
    report(f'Bake runner check failed: HTTP {code}.' if code else 'Bake runner check failed: app unreachable.')
    return 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--once', action='store_true', help='Run one foreground Chrome session without restarting.')
    parser.add_argument('--check', action='store_true', help='Check the app URL and credential without starting Chrome.')
    parser.add_argument('--stop-profile', action='store_true', help='Stop only Chrome using the runner profile, without reading config.')
    args = parser.parse_args(argv)
    try:
        directory = home()
        if args.stop_profile:
            stop_profile(directory / 'profile')
            return 0
        config = load_config(directory / 'config.json')
        if args.check:
            return check(config)
        logger = make_logger(directory, config['token'])
        try:
            stop_profile(directory / 'profile')
        except Exception:
            logger.error('Could not clean up an old runner Chrome')
        chrome = find_chrome(config)
        command = lambda code: chrome_args(chrome, config, directory / 'profile', socket.gethostname(), code)
        return supervise(command, logger, config, once=args.once)
    except (ValueError, OSError, KeyError, subprocess.SubprocessError):
        # Do not print raw JSON/OS errors: they may contain config contents.
        print('Bake runner could not load its config or find Chrome. Check config.json and README.md.')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
