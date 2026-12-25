"""Derived Low model files and their current and previous manifests."""
import json
import logging
from pathlib import Path
import re
import struct
import threading

from services import twin_store
from services.twin_model_parts import validate_texture_density
from services.twin_bakes import _write

VERSION = 1
MAX_BYTES = 50 * 1024 * 1024
_KEY = re.compile(r'[0-9a-f]{32}')
_LOCK = threading.RLock()
_LOGGER = logging.getLogger(__name__)


class MissingLooks(ValueError):
    pass


def root():
    return Path(twin_store.DATA_DIR) / 'looks'


def check_key(key):
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise ValueError('Choose a look key with 32 lower-case hexadecimal characters.')


def _path(key):
    check_key(key)
    return root() / f'{key}.glb'


def _state():
    try:
        return json.loads((root() / 'looks.json').read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {'version': VERSION, 'looks': {}}


def manifest():
    with _LOCK:
        state = _state()
        return {'version': state['version'], 'looks': state['looks']}


def stored_keys():
    try:
        with _LOCK:
            return sorted(_state()['looks'])
    except (OSError, ValueError, KeyError, TypeError):
        return []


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


def _validate_manifest(body):
    if (not isinstance(body, dict) or set(body) != {'version', 'looks'}
            or type(body['version']) is not int or body['version'] != VERSION
            or not isinstance(body['looks'], dict)):
        raise ValueError('Upload a version 1 model look list.')
    for key, row in body['looks'].items():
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
    _validate_manifest(body)
    with _LOCK:
        missing = sum(not _path(key).is_file() for key in body['looks'])
        if missing:
            raise MissingLooks(f'Model look files missing: {missing}.')
        state = _state()
        changed = body['looks'].keys() != state['looks'].keys()
        previous = state['looks'] if changed else state.get('previous', {})
        _write(root() / 'looks.json', json.dumps({**body, 'previous': previous}, allow_nan=False).encode())
        for path in root().glob('*.glb'):
            if _KEY.fullmatch(path.stem) and path.stem not in body['looks'] and path.stem not in previous:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    _LOGGER.warning('Unable to remove obsolete model look %s', path.name, exc_info=True)
    if changed:
        twin_store.notify_change()
    return body
