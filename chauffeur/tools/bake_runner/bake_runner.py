"""Run the GPU bake page in a dedicated Chrome profile (standard library only)."""
import argparse
from collections import deque
from contextlib import ExitStack, contextmanager
import ctypes
from hashlib import sha256
from http.client import HTTPConnection, HTTPSConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import ntpath
from pathlib import Path
import socket
import sys
import re
import secrets
import shutil
import subprocess
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen

BAKER = Path(__file__).resolve().parent / 'baked'
SCENE_FILES = frozenset({'scene.json', 'pos.f32', 'nor.f32', 'uv.f32', 'mat.u16', 'chart.i32', 'point.i32'})
MAX_SCENE_BYTES = 1024**3
MAX_UPLOAD_BYTES = 64 * 1024**2
CHUNK = 256 * 1024
UPLOAD_CONNECT_TIMEOUT = 3
# Seconds. A launch code lives for 60, and looking for Blender on a busy PC can take that long.
CODE_REFRESH = 20
# The app checks and stores a whole layer before it answers, on a PC that may be busy.
UPLOAD_TIMEOUT = 60
CLEANUP_WARNING = 'The PC could not remove temporary bake files.'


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
    for field in ('chrome', 'blender'):
        if config.get(field) is not None and not isinstance(config[field], str):
            raise ValueError(f'Config {field} must be a path.')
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


def chrome_args(chrome, config, profile, hostname, code, bridge=None):
    # This profile belongs only to the runner. Never reuse a person's Chrome
    # profile: its device identity could hide a revoked runner credential.
    query = {'runner_code': code, 'runner': hostname}
    bridge_flags = []
    if bridge is not None:
        query.update(bridge=bridge.port, bridge_secret=bridge.secret)
        # This dedicated runner profile opens only the app.
        bridge_flags.append('--disable-features=LocalNetworkAccessChecks')
    return [str(chrome), '--headless=new', '--use-angle=d3d11', '--enable-gpu-rasterization',
            '--ignore-gpu-blocklist', '--disable-background-timer-throttling',
            '--disable-renderer-backgrounding', '--no-first-run', '--disk-cache-size=805306368',
            '--user-data-dir=' + str(profile), *bridge_flags,
            urljoin(config['url'], 'house/twin/bake-runner') + '?' + urlencode(query)]


def find_blender(config, environ=None):
    environ = os.environ if environ is None else environ
    if config.get('blender'):
        paths = [Path(config['blender'])]
    elif environ.get('PROGRAMFILES'):
        base = Path(environ['PROGRAMFILES']) / 'Blender Foundation'
        paths = sorted(base.glob('Blender */blender.exe'), reverse=True,
                       key=lambda path: tuple(map(int, re.findall(r'\d+', path.parent.name))))
    else:
        paths = []
    for path in paths:
        if not path.is_file():
            continue
        try:
            result = subprocess.run([str(path.resolve()), '--version'], capture_output=True, timeout=60,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except (OSError, subprocess.SubprocessError):
            continue
        version = re.search(rb'^Blender (\d+)\.(\d+)', result.stdout, re.M)
        if result.returncode == 0 and version and tuple(map(int, version.groups())) >= (5, 3):
            return path.resolve()
    return None


def baker_scripts(folder=BAKER):
    digest = sha256()
    for file in sorted(folder.glob('*.py'), key=lambda file: file.name):
        digest.update(file.name.encode('utf-8') + b'\0')
        digest.update(file.read_bytes().replace(b'\r\n', b'\n') + b'\0')
    return digest.hexdigest()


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


class BridgeError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class BridgeJob:
    def __init__(self, job_id, folder, files):
        self.folder = folder
        self.files = files
        self.received = set()
        self.receiving = set()
        self.cancelled = threading.Event()
        self.worker = None
        self.upload = None
        self.outputs = []
        self.status = dict(id=job_id, state='receiving', done=0, total=len(files), bakedKey=None, error=None)

    @property
    def scene(self):
        return self.folder / 'scene'

    @property
    def output(self):
        return self.folder / 'output'


def prepare_work(directory, logger=None):
    logger = logger if logger is not None else logging.getLogger(__name__)
    failed = False
    try:
        directory.mkdir(parents=True, exist_ok=True)
        for path in directory.iterdir():
            if re.fullmatch(r'[0-9a-f]{16}(?:-[0-9a-f]{16})?', path.name):
                try:
                    shutil.rmtree(path)
                except OSError:
                    failed = True
    except OSError:
        failed = True
    if failed:
        logger.warning(CLEANUP_WARNING)


def app_origin(url):
    parsed = urlsplit(url)
    host = parsed.hostname.encode('idna').decode('ascii')
    if ':' in host:
        host = '[' + host + ']'
    default_port = 443 if parsed.scheme == 'https' else 80
    port = f':{parsed.port}' if parsed.port not in (None, default_port) else ''
    return f'{parsed.scheme}://{host}{port}'


def stop_socket(connection):
    if connection is not None:
        try:
            connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


class BakeBridge:
    def __init__(self, config, directory, blender, scripts=BAKER, silent_timeout=20 * 60,
                 retry_pauses=(10, 30, 60, 60, 60, 60), page_idle_timeout=10 * 60, logger=None):
        self.config = config
        self.directory = directory
        self.blender = blender
        self.scripts = scripts
        self.digest = baker_scripts(scripts)
        self.origin = app_origin(config['url'])
        self.secret = secrets.token_urlsafe(32)
        self.silent_timeout = silent_timeout
        self.retry_pauses = retry_pauses
        self.page_idle_timeout = page_idle_timeout
        self.last_activity = time.monotonic()
        self.logger = logger if logger is not None else logging.getLogger(__name__)
        self.lock = threading.Condition()
        self.job = None
        self.put_connections = {}
        self.closed = False

    def activity(self):
        with self.lock:
            self.last_activity = time.monotonic()

    def page_is_idle(self):
        with self.lock:
            return (self.job is not None and self.job.status['state'] in ('receiving', 'baking', 'baked', 'uploading')
                    and time.monotonic() - self.last_activity >= self.page_idle_timeout)

    def status(self):
        with self.lock:
            return {'baker': 'ready' if self.blender else 'no-blender', 'scripts': self.digest,
                    'job': self.job.status.copy() if self.job else None}

    def start(self, ident, body):
        files = body.get('files') if isinstance(body, dict) else None
        if (not isinstance(files, dict) or not SCENE_FILES <= files.keys() <= SCENE_FILES | {'points.bin'}
                or any(type(size) is not int or size < 0 for size in files.values()) or not files['scene.json']):
            raise BridgeError(400, 'Declare the scene export files and their byte sizes.')
        if sum(files.values()) > MAX_SCENE_BYTES:
            raise BridgeError(413, 'A scene export can be at most 1 GB.')
        with self.lock:
            if self.closed or (self.job and (self.job.cancelled.is_set()
                                            or self.job.status['state'] not in ('done', 'failed'))):
                raise BridgeError(409, 'The bridge is already handling a bake job.')
            if not self.blender:
                raise BridgeError(409, 'Blender 5.3 or newer is required for a Baked bake.')
            if shutil.disk_usage(self.directory).free < sum(files.values()):
                raise BridgeError(507, 'The PC is out of room for the scene export.')
            folder = self.directory / ident
            try:
                folder.mkdir()
            except FileExistsError:
                # A previous run can leave files locked by another process.
                folder = self.directory / f'{ident}-{secrets.token_hex(8)}'
                folder.mkdir()
            job = BridgeJob(ident, folder, files)
            job.scene.mkdir(parents=True)
            self.job = job
            self.last_activity = time.monotonic()

    def lookup(self, ident):
        if not self.job or self.job.status['id'] != ident:
            raise BridgeError(404, 'That bake job is gone.')
        return self.job

    def receive(self, ident, name, length, read, connection):
        with self.lock:
            job = self.lookup(ident)
            if name not in job.files:
                raise BridgeError(400, 'That is not a declared scene export file.')
            if (job.status['state'] != 'receiving' or job.cancelled.is_set()
                    or name in job.receiving or connection not in self.put_connections):
                raise BridgeError(409, 'The bridge cannot receive that file now.')
            if length != job.files[name]:
                raise BridgeError(400, 'The file size must match the scene declaration.')
            job.receiving.add(name)
        # Keep any previously received copy intact if this request stops early.
        file = job.scene / name
        pending = file.with_suffix(file.suffix + '.tmp')
        try:
            with pending.open('wb') as output:
                while length:
                    try:
                        chunk = read(min(length, CHUNK))
                    except OSError:
                        chunk = b''
                    if not chunk or job.cancelled.is_set():
                        raise BridgeError(400, 'The scene file upload stopped early.')
                    output.write(chunk)
                    length -= len(chunk)
            pending.replace(file)
            with self.lock:
                job.received.add(name)
                job.status['done'] = len(job.received)
        finally:
            try:
                pending.unlink(missing_ok=True)
            finally:
                with self.lock:
                    job.receiving.remove(name)
                    self.lock.notify_all()

    def launch(self, ident, action):
        with self.lock:
            job = self.lookup(ident)
            before, after, target = {'bake': ('receiving', 'baking', self.bake),
                                     'upload': ('baked', 'uploading', self.upload)}[action]
            if job.status['state'] != before or job.cancelled.is_set():
                raise BridgeError(409, 'The bake job is in the wrong state for that action.')
            if action == 'bake':
                if job.receiving or job.received != job.files.keys():
                    raise BridgeError(409, 'Send all the scene files before starting Blender.')
                try:
                    scene = json.loads((job.scene / 'scene.json').read_bytes())
                    lamps, suns = scene['lamps'], scene['suns']
                    if not isinstance(lamps, list) or not isinstance(suns, list):
                        raise ValueError
                    total = len(lamps) + len(suns) + 4  # Sky, both fills and detail.
                except (ValueError, KeyError, TypeError, RecursionError):
                    raise BridgeError(400, 'The scene export could not be read.') from None
                job.output.mkdir(exist_ok=True)
            else:
                total = len(job.outputs)
            job.status.update(state=after, done=0, total=total)
            job.worker = threading.Thread(target=self.run, args=(job, target), daemon=True)
            job.worker.start()

    def delete(self, ident):
        with self.lock:
            for connection, target in list(self.put_connections.items()):
                if target == ident:
                    self.put_connections.pop(connection)
                    stop_socket(connection)
            job = self.job
            if job is None or job.status['id'] != ident:
                return
            job.cancelled.set()
            if job.upload:
                stop_socket(job.upload.sock)
            self.lock.wait_for(lambda: not job.receiving)
        if job.worker:
            job.worker.join()
        with self.lock:
            if self.job is job:
                self.clean(job)
                self.job = None

    def clean(self, job, failed=False):
        incomplete = False
        try:
            if failed:
                detail = self.directory / 'bake-details.json'
                source = job.output / 'bake-details.json'
                if source.is_file():
                    source.replace(detail)
                else:
                    detail.unlink(missing_ok=True)
        except OSError:
            incomplete = True
        try:
            if job.folder.exists():
                shutil.rmtree(job.folder)
        except OSError:
            incomplete = True
        if incomplete:
            self.logger.warning(CLEANUP_WARNING)

    def run(self, job, target):
        error = None
        result = None
        try:
            result = target(job)
        except BridgeError as exc:
            error = str(exc)
        except Exception:
            # Filesystem and process errors may include private paths.
            error = 'The PC could not finish the baked lighting job.'
        with self.lock:
            if job.cancelled.is_set():
                return  # DELETE or Chrome shutdown owns cleanup.
            if error or result is None:
                self.clean(job, failed=bool(error))
            if error:
                job.status.update(state='failed', error=error)
            elif result is not None:
                key, job.outputs = result
                job.status.update(state='baked', bakedKey=key, done=job.status['total'])
            else:
                job.status.update(state='done', done=job.status['total'])

    def bake(self, job):
        args = [str(self.blender), '--background', '--factory-startup', '--python-exit-code', '1',
                '--python', str(self.scripts / 'bake_layers.py'), '--', '--scene', str(job.scene), '--out', str(job.output)]
        flags = getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0) | getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=flags,
                                   env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
        close_job = None
        readers = []
        last_line = time.monotonic()
        last_step = None
        public_error = None
        packed = set()
        stderr_tail = deque(maxlen=12)

        def read_progress():
            nonlocal last_line, last_step, public_error
            while line := process.stdout.readline(8192):
                with self.lock:
                    if line.endswith(b'\n'):
                        last_line = time.monotonic()
                    try:
                        event = json.loads(line)
                    except (ValueError, RecursionError):
                        continue
                    if not isinstance(event, dict):
                        continue
                    last_step = event.get('step')
                    if last_step == 'pack layer' and isinstance(event.get('layer'), str):
                        packed.add(event['layer'])
                        job.status['done'] = min(len(packed), job.status['total'])
                    if last_step == 'failed' and isinstance(event.get('error'), str):
                        public_error = ' '.join(event['error'].split())[:300]

        def drain_stderr():
            while line := process.stderr.readline(4096):
                stderr_tail.append(line)

        try:
            close_job = chrome_job(process)
            for reader in (read_progress, drain_stderr):
                thread = threading.Thread(target=reader, daemon=True)
                thread.start()
                readers.append(thread)
            while process.poll() is None:
                if job.cancelled.wait(0.1):
                    return
                with self.lock:
                    if time.monotonic() - last_line >= self.silent_timeout:
                        raise BridgeError(409, 'Blender stopped reporting progress. Bake again.')
        finally:
            if close_job:
                close_job()
            if process.poll() is None:
                process.kill()
            process.wait()
            for thread in readers:
                thread.join()
            process.stdout.close()
            process.stderr.close()
        if process.returncode or last_step != 'writing manifest':
            raise BridgeError(409, public_error or 'Blender stopped before finishing the bake.')
        return baked_outputs(job.output)

    def upload(self, job):
        for file in job.outputs:
            if job.cancelled.is_set():
                return
            self.upload_file(job, file)
            with self.lock:
                job.status['done'] += 1

    def upload_file(self, job, file):
        key = job.status['bakedKey']
        name = '' if file.name == 'baked.json' else '/' + file.name
        url = urlsplit(urljoin(self.config['url'], f'api/house/baked/{key}{name}'))
        lost_answer = False
        all_server_errors = True
        for pause in (0, *self.retry_pauses):
            if pause and job.cancelled.wait(pause):
                return
            connection_class = HTTPSConnection if url.scheme == 'https' else HTTPConnection
            connection = connection_class(url.hostname, url.port, timeout=UPLOAD_CONNECT_TIMEOUT)
            sent = False
            with self.lock:
                if job.cancelled.is_set():
                    return
                job.upload = connection
            try:
                connection.connect()
                if job.cancelled.is_set():
                    return
                connection.sock.settimeout(UPLOAD_TIMEOUT)
                connection.putrequest('PUT', url.path)
                connection.putheader('X-Runner-Token', self.config['token'])
                connection.putheader('User-Agent', 'ChauffeurBakeRunner/1.0')
                connection.putheader('Content-Length', str(file.stat().st_size))
                connection.putheader('Content-Type', 'application/json' if not name else 'application/octet-stream')
                with file.open('rb') as source:
                    try:
                        connection.endheaders()
                        while chunk := source.read(CHUNK):
                            if job.cancelled.is_set():
                                return
                            connection.send(chunk)
                            self.activity()
                        sent = True
                    except OSError:
                        # The app may already have sent a refusal before closing its read side.
                        if job.cancelled.is_set():
                            return
                with connection.getresponse() as response:
                    status = response.status
                if 200 <= status < 300 or (status == 409 and lost_answer):
                    return
                if not 500 <= status < 600:
                    raise BridgeError(409, f'The app refused the baked lighting upload (HTTP {status}).')
            except (OSError, HTTPException):
                all_server_errors = False
                lost_answer = lost_answer or sent
            finally:
                with self.lock:
                    connection.close()
                    job.upload = None
        message = ('The app could not accept the baked lighting upload; bake again.' if all_server_errors
                   else 'The PC could not reach the app to upload the baked lighting. Bake again.')
        raise BridgeError(409, message)


def baked_outputs(directory):
    manifest = directory / 'baked.json'
    try:
        if manifest.stat().st_size > MAX_UPLOAD_BYTES:
            raise BridgeError(413, 'A baked light file exceeds the 64 MB upload limit.')
        body = json.loads(manifest.read_bytes())
        key = body['key']
        if not re.fullmatch(r'[0-9a-f]{32}', key):
            raise ValueError
        files = {}
        for layer in body['layers']:
            if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,63}', layer['id']):
                raise ValueError
            if layer['bytes']:
                file = directory / (layer['id'] + '.png')
                if file in files:
                    raise ValueError
                files[file] = layer['bytes']
        if body['points'] is not None:
            files[directory / 'points.bin'] = body['points']['bytes']
        for file, size in files.items():
            actual = file.stat().st_size
            if actual > MAX_UPLOAD_BYTES:
                raise BridgeError(413, 'A baked light file exceeds the 64 MB upload limit.')
            if type(size) is not int or not 0 < size == actual:
                raise ValueError
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        raise BridgeError(409, 'Blender did not write a complete set of baked lighting files.') from None
    return key, [*files, manifest]


class BridgeHandler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(15)
        super().setup()

    def log_message(self, *_):
        pass

    def reply(self, status, body=None):
        data = b'' if body is None else json.dumps(body).encode('utf-8')
        self.send_response(status)
        if self.headers.get('Origin') == self.server.bridge.origin:
            self.send_header('Access-Control-Allow-Origin', self.server.bridge.origin)
            self.send_header('Vary', 'Origin')
            if self.command == 'OPTIONS' and status == 204:
                self.send_header('Access-Control-Allow-Methods', 'GET, POST, PUT, DELETE, OPTIONS')
                self.send_header('Access-Control-Allow-Headers', 'Content-Type, X-Bridge-Secret')
                self.send_header('Access-Control-Allow-Private-Network', 'true')
        self.send_header('Cache-Control', 'no-store')
        if body is not None:
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        if data:
            self.wfile.write(data)

    def length(self):
        values = self.headers.get_all('Content-Length', [])
        if (len(values) != 1 or not re.fullmatch(r'[0-9]{1,12}', values[0])
                or self.headers.get('Transfer-Encoding')):
            raise BridgeError(400, 'Send one valid Content-Length.')
        return int(values[0])

    def read_put(self, size, *, active=True):
        chunk = self.rfile.read1(min(size, self.put_remaining))
        self.put_remaining -= len(chunk)
        if chunk and active:
            self.server.bridge.activity()
        return chunk

    def drain_put(self):
        try:
            if self.put_remaining is None:
                self.put_remaining = min(self.length(), MAX_SCENE_BYTES)
            while self.put_remaining and self.read_put(CHUNK, active=False):
                pass
        except (BridgeError, OSError, ValueError):
            pass

    def dispatch(self):
        bridge = self.server.bridge
        if self.headers.get_all('Origin') != [bridge.origin]:
            raise BridgeError(403, 'This origin cannot use the bake bridge.')
        if self.command == 'OPTIONS':
            return 204, None
        proof = self.headers.get_all('X-Bridge-Secret', [])
        if len(proof) != 1 or not secrets.compare_digest(proof[0].encode('utf-8'), bridge.secret.encode('ascii')):
            raise BridgeError(403, 'The bake bridge secret was refused.')
        bridge.activity()
        if self.path == '/' and self.command == 'GET':
            return 200, bridge.status()
        match = re.fullmatch(r'/jobs/([0-9a-f]{16})(?:/([^/]+))?', self.path)
        if not match:
            raise BridgeError(404, 'That bake bridge route does not exist.')
        ident, tail = match.groups()
        if self.command == 'GET' and tail is None:
            with bridge.lock:
                return 200, bridge.lookup(ident).status.copy()
        if self.command == 'DELETE' and tail is None:
            bridge.delete(ident)
            return 204, None
        if self.command == 'PUT' and tail:
            length = self.length()
            self.put_remaining = min(length, MAX_SCENE_BYTES)
            bridge.receive(ident, tail, length, self.read_put, self.connection)
            return 204, None
        if self.command == 'POST' and tail is None:
            length = self.length()
            if length > 4096:
                raise BridgeError(413, 'The scene file declaration is too large.')
            try:
                raw = self.rfile.read(length)
                if len(raw) != length:
                    raise ValueError
                body = json.loads(raw)
            except (ValueError, RecursionError, TimeoutError):
                raise BridgeError(400, 'Send a valid scene file declaration.') from None
            bridge.start(ident, body)
            return 201, None
        if self.command == 'POST' and tail in ('bake', 'upload'):
            bridge.launch(ident, tail)
            return 202, None
        raise BridgeError(404, 'That bake bridge route does not exist.')

    def handle_bridge(self):
        bridge = self.server.bridge
        is_put = self.command == 'PUT'
        if is_put:
            self.put_remaining = None
            match = re.match(r'/jobs/([0-9a-f]{16})(?:/|$)', self.path)
            with bridge.lock:
                if bridge.closed:
                    return
                bridge.put_connections[self.connection] = match[1] if match else None
        try:
            try:
                status, body = self.dispatch()
            except BridgeError as exc:
                status, body = exc.status, {'error': str(exc)}
            except OSError:
                status, body = 507, {'error': 'The PC could not store the temporary bake files.'}
            if is_put and status >= 400:
                self.drain_put()
            self.reply(status, body)
        except OSError:
            pass  # The browser can close a request during cancel or restart.
        finally:
            if is_put:
                with bridge.lock:
                    bridge.put_connections.pop(self.connection, None)

    do_OPTIONS = do_GET = do_POST = do_PUT = do_DELETE = handle_bridge


class BridgeServer(ThreadingHTTPServer):
    allow_reuse_address = False

    def handle_error(self, *_):
        pass  # Tracebacks from HTTP handlers may contain local details.


@contextmanager
def serve_bridge(config, directory, blender, **options):
    bridge = BakeBridge(config, directory, blender, **options)
    with BridgeServer(('127.0.0.1', 0), BridgeHandler) as server:
        server.bridge = bridge
        bridge.port = server.server_port
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .1}, daemon=True)
        thread.start()
        try:
            yield bridge
        finally:
            with bridge.lock:
                bridge.closed = True
                current = bridge.job
                for connection in bridge.put_connections:
                    stop_socket(connection)
            if current:
                bridge.delete(current.status['id'])
            server.shutdown()
            thread.join()


def wait_for_chrome(process, bridge, logger):
    if bridge is None:
        return process.wait()
    while True:
        try:
            return process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            if bridge.page_is_idle():
                logger.info('The bake runner page stopped responding. Restarting Chrome.')
                process.terminate()
                return process.wait()


def supervise(args, logger, config, once=False, bridge_factory=None):
    attempt = 0
    while True:
        while True:
            code, status, bridge_supported = launch_code(config)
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
        bridge_stack = None
        containing = False
        started = time.monotonic()
        try:
            bridge = None
            if bridge_factory and bridge_supported:
                bridge_stack = ExitStack()
                try:
                    bridge = bridge_stack.enter_context(bridge_factory())
                except OSError:
                    logger.error('Could not start the local bake bridge. Lightmap baking is still available.')
            if time.monotonic() - started > CODE_REFRESH:
                code, _, _ = launch_code(config)
                if not code:
                    logger.error('The app stopped answering while the bake bridge started.')
            if code:
                command = args(code, bridge) if bridge else args(code)
                logger.info('Starting Chrome bake runner')
                # Chrome can print its startup URL on stderr; never retain it.
                process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                containing = True
                close_job = chrome_job(process)
                containing = False
                code = wait_for_chrome(process, bridge, logger)
                logger.info('Chrome exited with status %s', code)
            else:
                code = 1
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
            if bridge_stack:
                bridge_stack.close()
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
            result = json.loads(body)
            code = result.get('code')
            if isinstance(code, str) and re.fullmatch(r'[A-Za-z0-9_-]{32}', code):
                # Older servers would log unfamiliar launch query parameters.
                return code, status, result.get('bridge') is True
        except (ValueError, AttributeError):
            pass
    return None, status, False


def check(config, logger=None):
    report = logger.info if logger else print
    code, _ = runner_request(config, 'api/house/bake-queue')
    if code == 200:
        report('Bake runner check: OK (HTTP 200).')
        return 0
    report(f'Bake runner check failed: HTTP {code}.' if code else 'Bake runner check failed: app unreachable.')
    return 1


def panel_tests(config):
    code, body = runner_request(config, 'api/house/panel-tests')
    if code == 200:
        try:
            runs = json.loads(body)
            if not isinstance(runs, list):
                raise ValueError()
            output = json.dumps(runs, allow_nan=False)
            # Even a misbehaving server must not echo the saved credential.
            if config['token'] in output or quote(config['token'], safe='') in output:
                raise ValueError()
            print(output)
            return 0
        except (ValueError, TypeError):
            print('Panel tests could not be read: invalid response.', file=sys.stderr)
            return 1
    print(f'Panel tests could not be read: HTTP {code}.' if code else
          'Panel tests could not be read: app unreachable.', file=sys.stderr)
    return 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--once', action='store_true', help='Run one foreground Chrome session without restarting.')
    parser.add_argument('--check', action='store_true', help='Check the app URL and credential without starting Chrome.')
    parser.add_argument('--panel-tests', action='store_true', help='Print saved panel tests as JSON without touching Chrome.')
    parser.add_argument('--find-blender', nargs='?', const='', metavar='PATH',
                        help='Check an explicit path or Program Files for Blender 5.3 or newer.')
    parser.add_argument('--stop-profile', action='store_true', help='Stop only Chrome using the runner profile, without reading config.')
    args = parser.parse_args(argv)
    if args.panel_tests and (args.stop_profile or args.find_blender is not None or args.once or args.check):
        parser.error('--panel-tests must be used on its own.')
    try:
        if args.find_blender is not None:
            return 0 if find_blender({'blender': args.find_blender}) else 1
        directory = home()
        if args.stop_profile:
            stop_profile(directory / 'profile')
            return 0
        config = load_config(directory / 'config.json')
        if args.panel_tests:
            return panel_tests(config)
        if args.check:
            return check(config)
        logger = make_logger(directory, config['token'])
        try:
            stop_profile(directory / 'profile')
        except Exception:
            logger.error('Could not clean up an old runner Chrome')
        chrome = find_chrome(config)
        work = directory / 'work'
        prepare_work(work, logger=logger)

        def command(code, bridge=None):
            return chrome_args(chrome, config, directory / 'profile', socket.gethostname(), code, bridge)

        def bridge_factory():
            prepare_work(work, logger=logger)
            return serve_bridge(config, work, find_blender(config), logger=logger)

        return supervise(command, logger, config, once=args.once,
                         bridge_factory=bridge_factory)
    except (ValueError, OSError, KeyError, subprocess.SubprocessError):
        # Do not print raw JSON/OS errors: they may contain config contents.
        print('Bake runner could not load its config or find Chrome. Check config.json and README.md.')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
