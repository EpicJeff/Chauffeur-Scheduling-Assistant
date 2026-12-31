"""Storage for packed baked light layers and their published manifests."""
import json
import logging
import math
import re
import shutil
import struct
import sys
import threading
import time
import zlib
from collections import OrderedDict
from copy import deepcopy
from io import BytesIO
from pathlib import Path

from services import twin_store
from services.twin_bakes import PNG_SIGNATURE, _write

VERSION = 1
TILE = 64
MAX_UPLOAD_BYTES = 64 * 1024 * 1024
_MAX_COLUMNS = 32
_POINTS_FILE = 'points.bin'
_POINTS_MAGIC = b'BPT1'
_POINTS_HEADER = 12
_MAX_POINTS_RAW_BYTES = 512 * 1024 * 1024
_POINTS_CHUNK = 64 * 1024
_MAX_SAFE_INTEGER = 2**53 - 1
_UPLOAD_GRACE = 24 * 60 * 60
_KEY = re.compile(r'[0-9a-f]{32}')
_ID = re.compile(r'[a-z0-9][a-z0-9-]{0,63}')
_FIELDS = {'version', 'key', 'inputs', 'layout', 'page', 'pages', 'vertexPages', 'models', 'points', 'layers'}
_MODEL_FIELDS = {'id', 'first', 'count'}
_LAYER_FIELDS = {'id', 'kind', 'scale', 'tiles', 'columns', 'bytes'}
_FILL_KINDS = ('fill', 'fill-env')
_KIND_FIELDS = {'lamp': {'lamp'}, 'sun': {'direction'}, 'sky': set(), 'detail': set(),
                **{kind: set() for kind in _FILL_KINDS}}
_COLOR_CHUNKS = {b'gAMA', b'sRGB', b'iCCP', b'cHRM'}
_LOCK = threading.RLock()
_LOGGER = logging.getLogger(__name__)
_WARNED = {}
_MANIFEST_CACHE_SIZE = 8
_MANIFEST_CACHE = OrderedDict()
_CURRENT_KEY_CACHE = None


class LayerConflict(Exception):
    """The published key already has this layer file."""


def _hex(value):
    return isinstance(value, str) and bool(_KEY.fullmatch(value))


def check_key(key):
    if not _hex(key):
        raise ValueError('A baked light key must contain 32 lowercase hexadecimal characters.')


def check_layer(layer_id):
    if not isinstance(layer_id, str) or not _ID.fullmatch(layer_id):
        raise ValueError('Each baked light layer needs a valid lowercase identifier.')


def _root():
    return Path(twin_store.DATA_DIR) / 'baked'


def _finite(value):
    return type(value) in (int, float) and -sys.float_info.max <= value <= sys.float_info.max


def _whole(value, minimum=0):
    return _finite(value) and minimum <= value <= _MAX_SAFE_INTEGER and int(value) == value


def _vector(value):
    return isinstance(value, list) and len(value) == 3 and all(map(_finite, value))


def _glow_position(value):
    return _vector(value) and math.hypot(*value) <= 10000


def _valid_glow(glow):
    if not isinstance(glow, dict) or glow.keys() != {'patches', 'bulbs'}:
        return False
    patches, bulbs = glow['patches'], glow['bulbs']
    if not isinstance(patches, list) or len(patches) > 32 or not isinstance(bulbs, list) or len(bulbs) > 64:
        return False
    for patch in patches:
        if (not isinstance(patch, dict) or patch.keys() != {'position', 'normal', 'h', 'e'}
                or not _glow_position(patch['position']) or not _vector(patch['normal'])
                or not .999 <= math.hypot(*patch['normal']) <= 1.001
                or not _finite(patch['h']) or patch['h'] <= 0
                or not _vector(patch['e']) or any(value < 0 for value in patch['e'])):
            return False
    for bulb in bulbs:
        if (not isinstance(bulb, dict) or bulb.keys() != {'position', 'walls'}
                or not _glow_position(bulb['position']) or not isinstance(bulb['walls'], list)
                or len(bulb['walls']) > 2
                or any(not _vector(wall) or math.hypot(*wall) > 1 for wall in bulb['walls'])):
            return False
    return True


def validate_baked(body):
    if (not isinstance(body, dict) or not _FIELDS <= body.keys() or body.keys() - _FIELDS - {'pointRule', 'fillRule'}
            or any(name in body and (type(body[name]) is not int or body[name] != 1) for name in ('pointRule', 'fillRule'))
            or not _whole(body['version'], 1) or body['version'] != VERSION):
        raise ValueError('Upload a version 1 baked light manifest with the required fields.')
    check_key(body['key'])
    if not _hex(body['inputs']):
        raise ValueError('Baked light inputs must contain 32 lowercase hexadecimal characters.')
    layout = body['layout']
    if not isinstance(layout, str) or not 1 <= len(layout) <= 200:
        raise ValueError('The baked light layout must contain 1 to 200 characters.')
    page, pages, vertex_pages = (body[field] for field in ('page', 'pages', 'vertexPages'))
    if not _whole(page, TILE) or page % TILE:
        raise ValueError('Page dimensions must be positive multiples of 64.')
    if not _whole(pages, 1) or not _whole(vertex_pages) or not isinstance(body['layers'], list):
        raise ValueError('The manifest must list its page counts and layers.')

    models = body['models']
    if not isinstance(models, list):
        raise ValueError('The manifest must list its placed models.')
    points = body['points']
    if models:
        if (not isinstance(points, dict) or points.keys() != {'bytes', 'raw'}
                or not _whole(points['bytes'], 1) or points['bytes'] > MAX_UPLOAD_BYTES
                or not _whole(points['raw'], _POINTS_HEADER) or points['raw'] > _MAX_POINTS_RAW_BYTES):
            raise ValueError('Baked model points must list valid compressed and unpacked file sizes.')
    elif points is not None:
        raise ValueError('Baked model points require at least one model.')
    model_ids = set()
    capacity = int(vertex_pages) * int(page)**2
    end = 0
    for model in models:
        if (not isinstance(model, dict) or model.keys() != _MODEL_FIELDS
                or not isinstance(model['id'], str) or not model['id'] or model['id'] in model_ids
                or not _whole(model['first']) or not _whole(model['count'], 1)):
            raise ValueError('Each baked model needs a unique identifier and a nonempty point range.')
        first, count = int(model['first']), int(model['count'])
        if first < end or first + count > min(capacity, 2**31):
            raise ValueError('Model point ranges must ascend without overlap and fit the vertex pages.')
        end = first + count
        model_ids.add(model['id'])

    ids = set()
    singletons = set()
    across = int(page) // TILE
    for layer in body['layers']:
        kind = layer.get('kind') if isinstance(layer, dict) else None
        optional = {'power'} if kind == 'lamp' and layer.get('power') == 5 else set()
        has_glow = kind == 'lamp' and 'glow' in layer
        if has_glow:
            optional.add('glow')
        if (not isinstance(kind, str) or kind not in _KIND_FIELDS
                or layer.keys() != _LAYER_FIELDS | _KIND_FIELDS[kind] | optional):
            raise ValueError('Each baked light layer needs a valid kind and the required fields.')
        layer_id = layer['id']
        check_layer(layer_id)
        if layer_id in ids:
            raise ValueError('Each baked light layer needs a unique lowercase identifier.')
        ids.add(layer_id)
        if kind in ('sky', 'detail', *_FILL_KINDS):
            if kind in singletons:
                raise ValueError(f'A bake can have only one {kind} layer.')
            singletons.add(kind)
        if kind in _FILL_KINDS and layer_id != kind:
            raise ValueError(f'The {kind} layer needs the identifier {kind}.')
        if kind == 'lamp' and (not isinstance(layer['lamp'], str) or not layer['lamp']):
            raise ValueError('A lamp layer needs a device identifier.')
        if has_glow and not _valid_glow(layer['glow']):
            raise ValueError('Invalid baked lamp glow.')
        if kind == 'sun':
            direction = layer['direction']
            if (not isinstance(direction, list) or len(direction) != 3
                    or not all(map(_finite, direction)) or not 0.999 <= math.hypot(*direction) <= 1.001):
                raise ValueError('A sun layer needs a unit direction with three finite numbers.')
        scale, tiles, columns, size = (layer[field] for field in ('scale', 'tiles', 'columns', 'bytes'))
        if (not _finite(scale) or scale < 0 or not isinstance(tiles, list)
                or not _whole(columns) or columns > _MAX_COLUMNS or not _whole(size)
                or (not (scale and columns and size) if tiles else size != 0)):
            raise ValueError('The layer scale, tiles, columns and byte count must describe its packed picture.')
        tile_count = across**2 * (4 * int(pages) if kind == 'detail' else int(pages) + int(vertex_pages))
        previous = -1
        for tile in tiles:
            if not _whole(tile) or tile <= previous or tile >= tile_count:
                raise ValueError('Layer tiles must be in range and strictly ascending.')
            previous = tile
    return body


def _png_dimensions(header):
    if (len(header) < 33 or not header.startswith(PNG_SIGNATURE)
            or header[8:16] != b'\x00\x00\x00\x0dIHDR'):
        raise ValueError('Upload a PNG light layer with a valid header.')
    width, height, depth, color, compression, filtering, interlace = struct.unpack_from('>IIBBBBB', header, 16)
    if not (0 < width < 2**31 and 0 < height < 2**31) or (depth, color, compression, filtering, interlace) != (8, 2, 0, 0, 0):
        raise ValueError('A light layer must be an 8-bit RGB PNG without interlace.')
    return width, height


def _check_png(data):
    _png_dimensions(data)
    offset = 33
    has_image = False
    while offset + 12 <= len(data):
        size, kind = struct.unpack_from('>I4s', data, offset)
        offset += 12 + size
        if offset > len(data) or kind == b'IHDR':
            break
        if kind in _COLOR_CHUNKS:
            raise ValueError('A light layer PNG cannot contain colour management chunks.')
        if kind == b'IDAT':
            has_image = True
        if kind == b'IEND':
            if has_image and size == 0 and offset == len(data):
                return
            break
    raise ValueError('Upload a complete PNG light layer.')


def _manifest(directory):
    path = directory / 'baked.json'
    identity = None
    try:
        stat = path.stat()
        identity = (stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, stat.st_ino)
        cached = _MANIFEST_CACHE.get(path)
        if cached is not None and cached[0] == identity:
            _MANIFEST_CACHE.move_to_end(path)
            return cached[1]
        body = validate_baked(json.loads(path.read_text(encoding='utf-8')))
        if body['key'] != directory.name:
            raise ValueError('The manifest key must match its upload key.')
    except FileNotFoundError:
        _MANIFEST_CACHE.pop(path, None)
        _WARNED.pop(path, None)
        return None
    except (OSError, ValueError, RecursionError) as exc:
        _MANIFEST_CACHE.pop(path, None)
        if path not in _WARNED or _WARNED[path] != identity:
            _WARNED[path] = identity
            _LOGGER.warning('Unable to read baked light manifest %s: %s', directory.name, exc)
        return None
    _WARNED.pop(path, None)
    # Only private readers use the cached object, under the store lock.
    _MANIFEST_CACHE[path] = (identity, body)
    _MANIFEST_CACHE.move_to_end(path)
    if len(_MANIFEST_CACHE) > _MANIFEST_CACHE_SIZE:
        _MANIFEST_CACHE.popitem(last=False)
    return body


def _points_match(directory, body):
    path = directory / _POINTS_FILE
    try:
        size = path.stat().st_size
    except FileNotFoundError:
        return body['points'] is None
    except OSError:
        return False
    return body['points'] is not None and size == body['points']['bytes']


def _files_match(directory, body):
    for layer in body['layers']:
        path = directory / (layer['id'] + '.png')
        try:
            if not layer['tiles']:
                if path.exists():
                    return False
                continue
            columns = int(layer['columns'])
            rows = (len(layer['tiles']) + columns - 1) // columns
            if path.stat().st_size != layer['bytes']:
                return False
            with path.open('rb') as file:
                if _png_dimensions(file.read(33)) != (columns * TILE, rows * TILE):
                    return False
        except (OSError, ValueError):
            return False
    return True


def _complete(directory):
    body = _manifest(directory)
    global _CURRENT_KEY_CACHE
    if body is not None and _points_match(directory, body) and _files_match(directory, body):
        return body
    if _CURRENT_KEY_CACHE is not None and _CURRENT_KEY_CACHE[1] == directory.name:
        _CURRENT_KEY_CACHE = None
    return None


def _directories():
    return [path for path in _root().glob('*') if _KEY.fullmatch(path.name) and path.is_dir()]


def _newest(directories, exclude=None):
    candidates = []
    for directory in directories:
        if directory.name != exclude:
            try:
                candidates.append(((directory / 'baked.json').stat().st_mtime_ns, directory))
            except FileNotFoundError:
                continue
    for _, directory in sorted(candidates, reverse=True):
        body = _complete(directory)
        if body is not None:
            return body
    return None


def manifest(key):
    check_key(key)
    with _LOCK:
        return deepcopy(_complete(_root() / key))


def current():
    with _LOCK:
        return deepcopy(_newest(_directories()))


def current_key():
    global _CURRENT_KEY_CACHE
    with _LOCK:
        directories = _directories()
        identities = []
        for directory in directories:
            try:
                stat = (directory / 'baked.json').stat()
                identities.append((str(directory), stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, stat.st_ino))
            except FileNotFoundError:
                identities.append((str(directory), None))
        identity = tuple(sorted(identities))
        # Layer-only deletions may keep this key until a full current()/manifest()
        # check discovers the broken bake; manifest/folder changes invalidate now.
        if _CURRENT_KEY_CACHE is not None and _CURRENT_KEY_CACHE[0] == identity:
            return _CURRENT_KEY_CACHE[1]
        # An incomplete newer candidate can recover without a manifest change
        # (for example after a temporary read failure or a delayed layer).
        # Discard the previous answer before checking candidates.
        _CURRENT_KEY_CACHE = None
        newest = max(((item[1], item[0]) for item in identities if item[1] is not None),
                     default=None)
        body = _newest(directories)
        key = body['key'] if body is not None else None
        if newest is None or key == Path(newest[1]).name:
            _CURRENT_KEY_CACHE = (identity, key)
        return key


def prune_layouts(candidates):
    """Keep layouts referenced by manifests still in the baked light store."""
    with _LOCK:
        kept = {f"baked-{body['layout']}" for directory in _directories() if (body := _manifest(directory))}
        for path in candidates:
            if path.name not in kept:
                path.unlink()


def read_layer(key, layer_id):
    check_key(key)
    check_layer(layer_id)
    with _LOCK:
        directory = _root() / key
        body = _manifest(directory)
        if body is not None:
            for layer in body['layers']:
                if layer['id'] == layer_id and layer['tiles']:
                    data = (directory / f'{layer_id}.png').read_bytes()
                    if len(data) == layer['bytes']:
                        return data
                    break
        raise FileNotFoundError(layer_id)


def save_layer(key, layer_id, data):
    check_key(key)
    check_layer(layer_id)
    error = None
    try:
        _check_png(data)
    except ValueError as exc:
        error = exc
    with _LOCK:
        directory = _root() / key
        path = directory / f'{layer_id}.png'
        if (directory / 'baked.json').exists():
            body = _manifest(directory)
            if path.exists() or (body and any(layer['id'] == layer_id for layer in body['layers'])):
                raise LayerConflict('A published baked light layer cannot be replaced.')
        if error is not None:
            raise error
        _write(path, data)


def read_points(key):
    check_key(key)
    with _LOCK:
        directory = _root() / key
        body = _manifest(directory)
        if body is not None and body['points'] is not None and _points_match(directory, body):
            data = (directory / _POINTS_FILE).read_bytes()
            if len(data) == body['points']['bytes']:
                return data
        raise FileNotFoundError(_POINTS_FILE)


def _point_raw_size(file):
    inflater = zlib.decompressobj()
    size = 0
    prefix = b''
    error = 'Upload a valid compressed baked model points file.'
    try:
        while chunk := file.read(_POINTS_CHUNK):
            while chunk:
                output = inflater.decompress(chunk, min(_POINTS_CHUNK, _MAX_POINTS_RAW_BYTES - size + 1))
                size += len(output)
                if len(prefix) < len(_POINTS_MAGIC):
                    prefix += output[:len(_POINTS_MAGIC) - len(prefix)]
                if size > _MAX_POINTS_RAW_BYTES or inflater.unused_data:
                    raise ValueError(error)
                chunk = inflater.unconsumed_tail
    except zlib.error as exc:
        raise ValueError(error) from exc
    if not inflater.eof or size < _POINTS_HEADER or prefix != _POINTS_MAGIC:
        raise ValueError(error)
    return size


def save_points(key, data):
    check_key(key)
    error = None
    try:
        _point_raw_size(BytesIO(data))
    except ValueError as exc:
        error = exc
    with _LOCK:
        directory = _root() / key
        if (directory / 'baked.json').exists():
            raise LayerConflict('A published baked light points file cannot be replaced.')
        if error is not None:
            raise error
        _write(directory / _POINTS_FILE, data)


def save_manifest(key, body):
    global _CURRENT_KEY_CACHE
    check_key(key)
    validate_baked(body)
    if body['key'] != key:
        raise ValueError('The manifest key must match its upload key.')
    with _LOCK:
        directory = _root() / key
        if not _points_match(directory, body):
            raise ValueError('The baked model points file must match the manifest.')
        if body['points'] is not None:
            with (directory / _POINTS_FILE).open('rb') as file:
                raw_size = _point_raw_size(file)
            if raw_size != body['points']['raw']:
                raise ValueError('The unpacked baked model points size must match the manifest.')
        if not _files_match(directory, body):
            raise ValueError('Each packed light layer must match the file size and dimensions in the manifest.')
        directories = _directories()
        previous = _newest(directories, exclude=key)
        path = directory / 'baked.json'
        _write(path, json.dumps(body, allow_nan=False).encode())
        _MANIFEST_CACHE.pop(path, None)
        _CURRENT_KEY_CACHE = None
        from services import twin_cooked
        keep = {key, previous['key'] if previous else None} | twin_cooked.retained_baked_keys()
        cutoff = time.time() - _UPLOAD_GRACE
        for other in directories:
            if other.name in keep:
                continue
            try:
                if _complete(other) is None and other.stat().st_mtime >= cutoff:
                    continue
                shutil.rmtree(other)
            except FileNotFoundError:
                pass
            except OSError:
                _LOGGER.warning('Unable to remove old baked light files for %s.', other.name, exc_info=True)
                continue
            _MANIFEST_CACHE.pop(other / 'baked.json', None)
            _WARNED.pop(other / 'baked.json', None)
    return body
