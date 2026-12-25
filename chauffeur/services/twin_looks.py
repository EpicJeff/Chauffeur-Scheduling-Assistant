"""Derived Low model files and their current and previous manifests."""
import json
import logging
import os
from pathlib import Path
import re
import struct
import threading
import time

from services import twin_store
from services.twin_model_parts import validate_texture_density
from services.twin_bakes import _write

VERSION = 1
MAX_BYTES = 50 * 1024 * 1024
_KEY = re.compile(r'[0-9a-f]{32}')
_LOCK = threading.RLock()
_LOGGER = logging.getLogger(__name__)
_unreadable_list = None


def root():
    return Path(twin_store.DATA_DIR) / 'looks'


def check_key(key):
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise ValueError('Choose a look key with 32 lower-case hexadecimal characters.')


def _path(key):
    check_key(key)
    return root() / f'{key}.glb'


def _state():
    global _unreadable_list
    path = root() / 'looks.json'
    stat = None
    try:
        with path.open(encoding='utf-8') as file:
            stat = os.fstat(file.fileno())
            state = json.load(file)
        if (not isinstance(state, dict) or set(state) - {'previous'} != {'version', 'looks'}
                or type(state['version']) is not int or state['version'] != VERSION):
            raise ValueError('Expected a version 1 look list.')
        _validate_rows(state['looks'])
        _validate_rows(state.get('previous', {}))
        _unreadable_list = None
        return state
    except FileNotFoundError:
        _unreadable_list = None
        return {'version': VERSION, 'looks': {}}
    except (OSError, ValueError) as exc:
        if stat is None:
            try:
                stat = path.stat()
            except OSError:
                pass
        identity = (path, stat.st_mtime_ns, stat.st_size) if stat else (path, None, None)
        if identity != _unreadable_list:
            _unreadable_list = identity
            _LOGGER.warning('Unable to read the model look list: %s', exc)
        return None


def _usable_rows(rows):
    usable = {}
    for key, row in rows.items():
        try:
            with _path(key).open('rb', buffering=0) as file:
                header = file.read(12)
                size = os.fstat(file.fileno()).st_size
        except OSError:
            continue
        if len(header) == 12 and header.startswith(b'glTF') and struct.unpack_from('<I', header, 8)[0] == size:
            usable[key] = row
    return usable


def manifest():
    with _LOCK:
        state = _state()
        return {'version': VERSION, 'looks': _usable_rows(state['looks']) if state else {}}


def stored_keys():
    return sorted(manifest()['looks'])


def read_glb(key):
    with _LOCK:
        return _path(key).read_bytes()


def save_glb(key, data):
    path = _path(key)
    if len(data) > MAX_BYTES:
        raise ValueError('A look can be at most 50 MB.')
    if len(data) < 12 or not data.startswith(b'glTF'):
        raise ValueError('Upload a binary glTF model look.')
    if struct.unpack_from('<I', data, 8)[0] != len(data):
        raise ValueError('The look file length does not match its header.')
    with _LOCK:
        _write(path, data)


def _validate_rows(rows):
    if not isinstance(rows, dict):
        raise ValueError('Upload a version 1 model look list.')
    for key, row in rows.items():
        check_key(key)
        if (not isinstance(row, dict) or set(row) - {'original_draws'} != {
                'asset', 'bytes', 'width', 'height', 'triangles', 'draws', 'density'}
                or not isinstance(row['asset'], str) or not row['asset']
                or any(type(row[k]) is not int or row[k] < 0
                       for k in ('bytes', 'width', 'height', 'triangles', 'draws'))):
            raise ValueError('Each look needs an asset, byte count, dimensions, triangle and draw counts, and density.')
        if 'original_draws' in row and (type(row['original_draws']) is not int or row['original_draws'] < 0):
            raise ValueError('The original draw count must be a nonnegative integer.')
        if row['density'] != 'auto' and validate_texture_density(row['density']) is None:
            raise ValueError('Choose Auto or a positive texture density.')


def save_manifest(body):
    if (not isinstance(body, dict) or set(body) != {'version', 'add', 'remove'}
            or type(body['version']) is not int or body['version'] != VERSION
            or not isinstance(body['remove'], list)):
        raise ValueError('Upload version 1 model look additions and removals.')
    additions, removals = body['add'], body['remove']
    _validate_rows(additions)
    for key in removals:
        check_key(key)
    removed = set(removals)
    if additions.keys() & removed:
        raise ValueError('A model look cannot be added and removed in the same save.')

    with _LOCK:
        state = _state()
        old = state['looks'] if state else {}
        looks = {key: row for key, row in old.items() if key not in removed}
        looks.update(additions)
        usable = _usable_rows(looks)
        missing = sorted(additions.keys() - usable.keys())
        for key in missing:
            del looks[key]
        changed = looks.keys() != old.keys()
        previous = old if changed else (state or {}).get('previous', {})
        _write(root() / 'looks.json', json.dumps({
            'version': VERSION, 'looks': looks, 'previous': previous,
        }, allow_nan=False).encode())
        if state is not None:
            cutoff = time.time() - 3600
            for path in root().glob('*.glb'):
                if _KEY.fullmatch(path.stem) and path.stem not in looks and path.stem not in previous:
                    try:
                        if path.stat().st_mtime < cutoff:
                            path.unlink(missing_ok=True)
                    except FileNotFoundError:
                        pass
                    except OSError:
                        _LOGGER.warning('Unable to remove obsolete model look %s', path.name, exc_info=True)
    if changed or additions:
        twin_store.notify_change()
    return {'version': VERSION, 'looks': usable, 'missing': missing}
