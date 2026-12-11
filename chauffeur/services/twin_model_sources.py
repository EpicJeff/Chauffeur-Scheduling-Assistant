"""Bounded, server-side model catalogues and one serial staging worker.

All HTTP passes through replaceable `_urlopen`; source URLs and every redirect
must stay on public library hosts. Tokens never accompany media requests.
"""
from __future__ import annotations

from copy import deepcopy
import io
import json
import queue
import re
import shutil
import socket
import threading
import time
import uuid
import zipfile
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from services import net_guard, storage, twin_imports, twin_materials, twin_material_sources as materials
from services.twin_material_sources import (CHUNK, DEADLINE_S, MAX_REDIRECTS, SOCKET_TIMEOUT_S,
                                          SEARCH_TTL_S, MAX_SEARCH_BYTES, MAX_THUMB_BYTES, _read)

SOURCES = ('sketchfab', 'polyhaven')
# Keep the entire host policy here: suffixes are label-boundary matched.
HOSTS = {'polyhaven': {'suffix': ('polyhaven.com', 'polyhaven.org')},
         'sketchfab': {'suffix': ('sketchfab.com',),
                       'exact': ('sketchfab-prod-media.s3.amazonaws.com',)}}
UNREACHABLE = 'Online model libraries are not reachable.'
TOKEN_REFUSED = 'Sketchfab refused the token. Check it in the Online tab.'
USER_AGENT = 'Chauffeur-HomeAssistant-addon/1.0 (household model library)'
POLYHAVEN_ASSETS = 'https://api.polyhaven.com/assets?t=models'
SKETCHFAB = 'https://api.sketchfab.com/v3'
CC0 = {'label': 'CC0', 'url': 'https://creativecommons.org/publicdomain/zero/1.0/'}
CHIPS = {'doors': 'door', 'windows': 'window', 'furniture': 'furniture', 'lamps': 'lamp', 'plants': 'plant'}
MAX_QUEUED = 10
MAX_JOBS_KEPT = 50
MAX_ARCHIVE_ENTRIES = 256
STAGING_TTL_S = 3600

_now = time.monotonic
_resolve = socket.getaddrinfo
_CACHE_LOCK = threading.Lock()
_SEARCH = {}
_THUMB_URLS = {}
_JOBS_LOCK = threading.RLock()
_JOBS = {}
_QUEUE = queue.Queue()  # Admission counts live queued jobs, not cancelled queue entries.
_WORKER = None
_SWEPT = False

UnknownSource = materials.UnknownSource
DownloadError = materials.DownloadError
Busy = materials.Busy


class Unreachable(Exception):
    """A catalogue is offline or has an unreadable answer."""


def _source(source):
    if source not in SOURCES:
        raise UnknownSource('No such online library.')
    return source


def _source_id(source_id):
    if not isinstance(source_id, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,99}', source_id):
        raise UnknownSource('No such model in that library.')
    return source_id


def sources_root() -> Path:
    return twin_imports.root().parent / 'model_sources'


def staging_root() -> Path:
    return sources_root() / 'staging'


def token_set() -> bool:
    return bool(storage.get_settings().get('sketchfab_api_token'))


def set_token(text):
    if not isinstance(text, str) or len(text) > 4096 or '\r' in text or '\n' in text:
        raise ValueError('Paste a Sketchfab API token on one line.')
    storage.patch_settings({'sketchfab_api_token': text.strip()})


def _check_url(url, source):
    parts = urlsplit(url)
    host = (parts.hostname or '').lower()
    policy = HOSTS.get(source, {})
    allowed = (host in policy.get('exact', ())
               or any(host == h or host.endswith('.' + h) for h in policy.get('suffix', ())))
    if (parts.scheme != 'https' or parts.username or parts.password
            or not allowed):
        raise DownloadError("That address is not one of the library's own.")
    return url


def _check_public(url):
    return net_guard.check_public(url, error=DownloadError, resolver=_resolve)


class _GuardedRedirect(HTTPRedirectHandler):
    max_redirections = MAX_REDIRECTS

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        source = getattr(req, 'chauffeur_source', None)
        hops = getattr(req, 'chauffeur_hops', 0) + 1
        if hops > MAX_REDIRECTS:
            raise DownloadError('The library redirected too many times.')
        _check_url(newurl, source)
        _check_public(newurl)
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            new.remove_header('Authorization')
            new.chauffeur_source = source
            new.chauffeur_hops = hops
        return new


def _guarded_urlopen(request, timeout):
    _check_url(request.full_url, getattr(request, 'chauffeur_source', None))
    _check_public(request.full_url)
    return build_opener(_GuardedRedirect).open(request, timeout=timeout)


_urlopen = _guarded_urlopen


def _stream(url, source, *, cap, deadline, sink, on_bytes=None, token=None, check=None):
    _check_url(url, source)
    if _now() > deadline:
        raise DownloadError('The download took longer than 3 minutes.')
    request = Request(url, headers={'User-Agent': USER_AGENT})
    request.chauffeur_source = source
    if token:
        # Only the fixed Sketchfab download API may receive this credential.
        if source != 'sketchfab' or not url.startswith(SKETCHFAB + '/models/') or not url.endswith('/download'):
            raise DownloadError('The token can only be sent to Sketchfab.')
        request.add_unredirected_header('Authorization', 'Token ' + token)
    with _urlopen(request, timeout=max(1, min(SOCKET_TIMEOUT_S, deadline - _now()))) as response:
        read, received = _read(response), 0
        while True:
            if check:
                check()
            chunk = read(CHUNK)
            if _now() > deadline:
                raise DownloadError('The download took longer than 3 minutes.')
            if not chunk:
                return received
            received += len(chunk)
            if received > cap:
                raise DownloadError('The download is larger than the model import size limit.')
            if on_bytes:
                on_bytes(len(chunk))
            sink(chunk)


def _bytes(url, source, *, cap=MAX_SEARCH_BYTES, deadline=None, **kwargs):
    out = bytearray()
    _stream(url, source, cap=cap, deadline=_now() + 30 if deadline is None else deadline,
            sink=out.extend, **kwargs)
    return bytes(out)


def _json(url, source, **kwargs):
    data = json.loads(_bytes(url, source, **kwargs).decode('utf-8'))
    if not isinstance(data, dict):
        raise DownloadError('The library sent an answer that could not be read.')
    return data


def _clear_caches():
    with _CACHE_LOCK:
        _SEARCH.clear()
        _THUMB_URLS.clear()


def _cached(key, load):
    now = _now()
    with _CACHE_LOCK:
        hit = _SEARCH.get(key)
        if hit and hit[0] > now:
            return deepcopy(hit[1])
    value = load()
    with _CACHE_LOCK:
        for old in [k for k, (expires, _) in _SEARCH.items() if expires <= now]:
            del _SEARCH[old]
        if len(_SEARCH) >= 64:
            del _SEARCH[next(iter(_SEARCH))]
        _SEARCH[key] = (now + SEARCH_TTL_S, deepcopy(value))
    return value


def _polyhaven_assets():
    return _cached(('polyhaven',), lambda: _json(POLYHAVEN_ASSETS, 'polyhaven'))


def _names(rows):
    return [str(row.get('name', '')) if isinstance(row, dict) else str(row) for row in rows or []]


def _row(source, sid, asset):
    _source_id(sid)
    if source == 'sketchfab':
        images = (asset.get('thumbnails') or {}).get('images') or []
        big = [im for im in images if (im.get('width') or 0) >= 200 and im.get('url')]
        usable = [im for im in images if im.get('url')]
        thumb = (min(big, key=lambda im: im['width']) if big else
                 max(usable, key=lambda im: im.get('width') or 0) if usable else {}).get('url')
        archive = (asset.get('archives') or {}).get('glb') or (asset.get('archives') or {}).get('gltf') or {}
        licence = asset.get('license') or {}
        if (licence.get('url') or '').startswith('http://creativecommons.org/'):
            licence = {**licence, 'url': 'https://' + licence['url'][7:]}
        author = (asset.get('user') or {}).get('displayName') or ''
        page = asset.get('viewerUrl') or f'https://sketchfab.com/3d-models/{sid}'
        triangles, size = asset.get('faceCount'), archive.get('size')
    else:
        thumb, licence = asset.get('thumbnail_url'), CC0
        author = ', '.join((asset.get('authors') or {}).keys())
        page, triangles, size = f'https://polyhaven.com/a/{sid}', asset.get('polycount'), None
    if thumb:
        with _CACHE_LOCK:
            _THUMB_URLS[(source, sid)] = thumb
    return dict(source=source, source_id=sid, name=asset.get('name') or sid, author=author,
                licence={'label': licence.get('label') or '', 'url': licence.get('url')},
                thumbnail=f'api/house/models/sources/{source}/{sid}/thumb', page=page,
                triangles=triangles, bytes=size, tags=_names(asset.get('tags')),
                categories=_names(asset.get('categories')))


def search(source, query='', chip=None, cursor=None):
    _source(source)
    query = (query or '').strip()[:200] or CHIPS.get((chip or '').lower(), '')
    if cursor and len(cursor) > 2048:
        raise ValueError('That page cursor is too long.')
    if source == 'polyhaven':
        try:
            offset = int(cursor or 0)
            if offset < 0:
                raise ValueError()
        except ValueError:
            raise ValueError('Choose a valid catalogue page.') from None
    try:
        if source == 'sketchfab':
            url = SKETCHFAB + '/search?type=models&downloadable=true&count=24&q=' + quote(query, safe='')
            if cursor:
                url += '&cursor=' + quote(cursor, safe='')
            data = _cached(('sketchfab', query, cursor), lambda: _json(url, source))
            return {'results': [_row(source, a['uid'], a) for a in data.get('results') or []],
                    'cursor': (data.get('cursors') or {}).get('next')}
        words = query.lower().split()
        rows = []
        for sid, asset in _polyhaven_assets().items():
            haystack = ' '.join([asset.get('name') or ''] + _names(asset.get('tags')) + _names(asset.get('categories'))).lower()
            if all(word in haystack for word in words):
                rows.append(_row(source, sid, asset))
        rows.sort(key=lambda r: (r['name'].lower(), r['source_id']))
        return {'results': rows[offset:offset + 24], 'cursor': str(offset + 24) if offset + 24 < len(rows) else None}
    except Exception as exc:
        raise Unreachable(UNREACHABLE) from exc


def thumbnail(source, source_id):
    _source(source); _source_id(source_id)
    path = sources_root() / 'thumbs' / f'{source}-{source_id}.png'
    if path.is_file() and time.time() - path.stat().st_mtime < SEARCH_TTL_S:
        return path.read_bytes()
    try:
        with _CACHE_LOCK:
            url = _THUMB_URLS.get((source, source_id))
        if not url:
            asset = (_json(f'{SKETCHFAB}/models/{source_id}', source) if source == 'sketchfab'
                     else _polyhaven_assets().get(source_id))
            if asset is None:
                raise UnknownSource('No such model in that library.')
            _row(source, source_id, asset)
            with _CACHE_LOCK:
                url = _THUMB_URLS[(source, source_id)]
        from PIL import Image
        data = _bytes(url, source, cap=MAX_THUMB_BYTES)
        with Image.open(io.BytesIO(data)) as im:
            if im.width * im.height > 4096 * 4096:
                raise ValueError('Thumbnail too large.')
            im.thumbnail((256, 256))
            out = io.BytesIO()
            im.convert('RGBA' if 'A' in im.getbands() else 'RGB').save(out, format='PNG')
        encoded = out.getvalue()
        twin_materials._atomic(path, encoded)
        return encoded
    except UnknownSource:
        raise
    except Exception as exc:
        raise Unreachable(UNREACHABLE) from exc


def _cleanup(job_id):
    shutil.rmtree(staging_root() / job_id, ignore_errors=True)


def _sweep(startup=False):
    """Called under the jobs lock. No process can resume a previous process's job."""
    if startup and staging_root().is_dir():
        for folder in staging_root().iterdir():
            if folder.is_dir() and folder.name not in _JOBS:
                shutil.rmtree(folder, ignore_errors=True)
    for jid, j in list(_JOBS.items()):
        if j['state'] == 'done' and (j['claimed'] or _now() - j['finished'] >= STAGING_TTL_S):
            _cleanup(jid)
            del _JOBS[jid]


def _ensure_worker():
    global _WORKER, _SWEPT
    with _JOBS_LOCK:
        _sweep(startup=not _SWEPT)
        _SWEPT = True
        if _WORKER is None or not _WORKER.is_alive():
            _WORKER = threading.Thread(target=_work, name='model-downloads', daemon=True)
            _WORKER.start()


def start_download(source, source_id, actor):
    _source(source); _source_id(source_id)
    if source == 'sketchfab' and not token_set():
        raise ValueError('Add your Sketchfab API token first.')
    _ensure_worker()
    jid = uuid.uuid4().hex
    with _JOBS_LOCK:
        if sum(j['state'] == 'queued' and not j['cancelled'] for j in _JOBS.values()) >= MAX_QUEUED:
            raise Busy(f'{MAX_QUEUED} downloads are already waiting. Try again when some finish.')
        for old in [k for k, j in _JOBS.items() if j['state'] in ('done', 'failed')]:
            if len(_JOBS) < MAX_JOBS_KEPT:
                break
            _cleanup(old)
            del _JOBS[old]
        _JOBS[jid] = dict(state='queued', message='Waiting to download.', received=0, total=0,
                          files=[], main=None, source=None, claimed=False, cancelled=False)
        _QUEUE.put_nowait((jid, source, source_id, actor))
    return jid


def job(job_id):
    with _JOBS_LOCK:
        _sweep()
        j = _JOBS[job_id]
        return deepcopy({k: j[k] for k in ('state', 'message', 'received', 'total', 'files', 'main', 'source')})


def staged_file(job_id, name) -> Path:
    with _JOBS_LOCK:
        _sweep()
        j = _JOBS[job_id]
        if j['state'] != 'done' or j['claimed'] or name not in [f['name'] for f in j['files']]:
            raise KeyError(name)
        path = staging_root() / job_id / name
        if not path.is_file():
            raise KeyError(name)
        return path


def cancel(job_id):
    with _JOBS_LOCK:
        j = _JOBS[job_id]
        j.update(cancelled=True, state='failed', message='Download cancelled.', files=[], main=None)
        _cleanup(job_id)


def claim(job_id):
    with _JOBS_LOCK:
        _sweep()
        if not isinstance(job_id, str) or job_id not in _JOBS:
            raise ValueError('Choose a finished, unclaimed online download.')
        j = _JOBS[job_id]
        if j['state'] != 'done' or j['claimed']:
            raise ValueError('Choose a finished, unclaimed online download.')
        j['claimed'] = True
        source = deepcopy(j['source'])
        _cleanup(job_id)
        return source


class _Budget:
    def __init__(self, jid):
        self.jid, self.deadline = jid, _now() + DEADLINE_S
        self.cap = twin_imports.limit_mb() * 1024 * 1024
        self.received = 0

    def check(self):
        with _JOBS_LOCK:
            if _JOBS[self.jid]['cancelled']:
                raise DownloadError('Download cancelled.')

    def count(self, n):
        self.check()
        self.received += n
        if self.received > self.cap:
            raise DownloadError('The download is larger than the model import size limit.')
        with _JOBS_LOCK:
            j = _JOBS[self.jid]
            j.update(received=self.received, total=max(j['total'], self.received))

    def json(self, url, source, token=None):
        self.check()
        return _json(url, source, cap=min(self.cap, MAX_SEARCH_BYTES), deadline=self.deadline,
                     on_bytes=self.count, check=self.check, token=token)

    def declared(self, entries):
        declared = sum(max(0, e.get('size') or 0) for _, e in entries)
        if self.received + declared > self.cap:
            raise DownloadError('The download is larger than the model import size limit.')
        with _JOBS_LOCK:
            _JOBS[self.jid]['total'] = self.received + declared

    def fetch(self, source, name, entry):
        with _JOBS_LOCK:
            self.check()
            target = staging_root() / self.jid / name
            target.parent.mkdir(parents=True, exist_ok=True)
            out = target.open('wb')
        with out:
            size = _stream(entry['url'], source, cap=self.cap, deadline=self.deadline, sink=out.write,
                           on_bytes=self.count, check=self.check)
        return {'name': name, 'size': size}


def _relative(name):
    if not isinstance(name, str):
        raise DownloadError('Use relative model resource filenames.')
    try:
        return twin_imports.path_name(name)
    except ValueError as exc:
        raise DownloadError('Use relative model resource filenames.') from exc


def _archive(path, cap):
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        if len(entries) > MAX_ARCHIVE_ENTRIES:
            raise DownloadError('The archive has too many entries (over 256).')
        if sum(e.file_size for e in entries) > 2 * cap:
            raise DownloadError('The archive is too large when expanded.')
        for entry in entries:
            if materials._unsafe(entry.filename):
                raise DownloadError('The archive contains an unsafe path.')
            # Also reject encoded traversal, drive paths and ambiguous local names.
            try:
                _relative(entry.filename.rstrip('/'))
            except ValueError as exc:
                raise DownloadError('The archive contains an unsafe path.') from exc


def _run(jid, source, sid, actor):
    budget = _Budget(jid)
    if source == 'sketchfab':
        asset = budget.json(f'{SKETCHFAB}/models/{sid}', source)
        token = storage.get_settings().get('sketchfab_api_token') or ''
        if not token:
            raise DownloadError('Add your Sketchfab API token first.')
        try:
            answer = budget.json(f'{SKETCHFAB}/models/{sid}/download', source, token=token)
        except HTTPError as exc:
            if exc.code in (401, 403):
                raise DownloadError(TOKEN_REFUSED) from None
            raise
        fmt = 'glb' if answer.get('glb') else 'gltf'
        selected = answer.get(fmt)
        if not isinstance(selected, dict) or not selected.get('url'):
            raise DownloadError('That model is no longer available to download.')
        main = 'model.glb' if fmt == 'glb' else 'model.zip'
        entries = [(main, selected)]
    else:
        asset = _polyhaven_assets()[sid]
        answer = budget.json(f'https://api.polyhaven.com/files/{sid}', source)
        selected = ((answer.get('gltf') or {}).get('1k') or {}).get('gltf')
        if not isinstance(selected, dict) or not selected.get('url'):
            raise DownloadError('That model has no 1k glTF download.')
        main = _relative(unquote(urlsplit(selected['url']).path.rsplit('/', 1)[-1]))
        if not main.lower().endswith('.gltf'):
            raise DownloadError('The library did not provide a glTF model.')
        entries = [(main, selected)]
        for name, entry in (selected.get('include') or {}).items():
            safe = _relative(name)
            if safe != name or safe == main:
                raise DownloadError('Use distinct relative model resource filenames.')
            entries.append((safe, entry))
    budget.declared(entries)
    for _, entry in entries:
        _check_url(entry['url'], source)
    row = _row(source, sid, asset)
    provenance = dict(site=source, id=sid, name=row['name'], author=row['author'],
                      licence=row['licence'], page=row['page'])
    with _JOBS_LOCK:
        _JOBS[jid]['source'] = provenance
    files = [budget.fetch(source, name, entry) for name, entry in entries]
    if main.endswith('.zip'):
        _archive(staging_root() / jid / main, budget.cap)
    budget.check()
    return files, main


def _message(exc):
    if isinstance(exc, DownloadError):
        return str(exc)
    if isinstance(exc, zipfile.BadZipFile):
        return 'The archive is damaged.'
    if isinstance(exc, (json.JSONDecodeError, UnicodeDecodeError, KeyError, TypeError)):
        return 'The library sent an answer that could not be read.'
    if isinstance(exc, (OSError, Unreachable)):
        return UNREACHABLE
    return 'The download failed.'


def _work():
    while True:
        jid, source, sid, actor = _QUEUE.get()
        try:
            with _JOBS_LOCK:
                _sweep()
                if jid not in _JOBS or _JOBS[jid]['cancelled']:
                    continue
                _JOBS[jid].update(state='running', message='Downloading model.')
            try:
                files, main = _run(jid, source, sid, actor)
                with _JOBS_LOCK:
                    if _JOBS[jid]['cancelled']:
                        raise DownloadError('Download cancelled.')
                    _JOBS[jid].update(state='done', message='Ready to import.', files=files, main=main,
                                     finished=_now(), total=_JOBS[jid]['received'])
            except Exception as exc:
                with _JOBS_LOCK:
                    # A cancelled job may have been pruned while its socket closed.
                    if jid in _JOBS:
                        _JOBS[jid].update(state='failed', message=_message(exc), files=[], main=None)
                    _cleanup(jid)
                # Do not log upstream errors: they can include tokens or signed URLs.
        finally:
            _QUEUE.task_done()
