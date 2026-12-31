"""cook.json, the list of files of one cooked house. The JavaScript twin is static/twin/cooked/format.js."""
import hashlib
import re

VERSION = 2
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 1024 * 1024 * 1024
MAX_FILES = 4096
_MAX_SAFE_INTEGER = 2**53 - 1
_FIELDS = {'version', 'key', 'baked', 'round', 'scene', 'files'}
_KEY = re.compile(r'[0-9a-f]{32}')
_FILE = re.compile(r'[0-9a-f]{64}')


def _whole(value, minimum=0):
    return type(value) is int and minimum <= value <= _MAX_SAFE_INTEGER


def _matches(pattern, value):
    return isinstance(value, str) and bool(pattern.fullmatch(value))


def check_key(key):
    if not _matches(_KEY, key):
        raise ValueError('A cooked house key must contain 32 lowercase hexadecimal characters.')


def check_file(file_id):
    if not _matches(_FILE, file_id):
        raise ValueError('A cooked file needs its SHA-256 as its name.')


def file_id(data):
    return hashlib.sha256(data).hexdigest()


def cook_key(cook):
    rows = sorted(f"{row['id']}:{row['bytes']}:{int(row['gzip'])}:{row['unpacked']}" for row in cook['files'])
    text = '\n'.join(['cook2', cook['baked'], str(cook['round']), cook['scene'], *rows])
    return hashlib.sha256(text.encode()).hexdigest()[:32]


def validate_cook(cook):
    """The server checks the list and the files. The scene inside is checked by the pages that write and read it."""
    if not isinstance(cook, dict) or cook.keys() != _FIELDS or type(cook['version']) is not int or cook['version'] != VERSION:
        raise ValueError('Upload a version 2 cooked house.')
    if (not _matches(_KEY, cook['key']) or not _matches(_KEY, cook['baked'])
            or not _matches(_FILE, cook['scene']) or not _whole(cook['round'])):
        raise ValueError('The cooked house has an invalid key.')
    files = cook['files']
    if not isinstance(files, list) or not files or len(files) > MAX_FILES:
        raise ValueError('The cooked house lists no files.')
    ids = set()
    stored_total = unpacked_total = 0
    for row in files:
        if (not isinstance(row, dict) or row.keys() != {'id', 'bytes', 'gzip', 'unpacked'} or not _matches(_FILE, row['id'])
                or row['id'] in ids or not _whole(row['bytes'], 1) or row['bytes'] > MAX_FILE_BYTES
                or type(row['gzip']) is not bool or not _whole(row['unpacked'], 1) or row['unpacked'] > MAX_FILE_BYTES
                or (row['bytes'] >= row['unpacked'] if row['gzip'] else row['bytes'] != row['unpacked'])):
            raise ValueError('The cooked house lists an invalid file.')
        ids.add(row['id'])
        stored_total += row['bytes']
        unpacked_total += row['unpacked']
        if stored_total > MAX_TOTAL_BYTES or unpacked_total > MAX_TOTAL_BYTES:
            raise ValueError('The cooked house is too large.')
    if cook['scene'] not in ids:
        raise ValueError('The cooked house does not list its scene.')
    if cook_key(cook) != cook['key']:
        raise ValueError('The cooked house does not match its key.')
    return cook


def validate_diffusers(rows, *, vertices, lamp_ids, accessor_count):
    """Validate optional draw colour ranges; accessor_count also verifies file bounds."""
    import math
    if not isinstance(rows, list):
        raise ValueError('Invalid cooked diffusers.')
    spans = []
    for row in rows:
        if not isinstance(row, dict) or row.keys() != {'lamps', 'start', 'count', 'base', 'gain'}:
            raise ValueError('Invalid cooked diffuser fields.')
        lamps, start, count, base, gain = (row[k] for k in ('lamps', 'start', 'count', 'base', 'gain'))
        if (not isinstance(lamps, list) or not lamps or any(not isinstance(k, str) or k not in lamp_ids for k in lamps)
                or len(set(lamps)) != len(lamps) or not _whole(start) or not _whole(count, 1) or start + count > vertices
                or type(gain) not in (int, float) or not math.isfinite(gain) or gain < 0
                or not isinstance(base, dict) or base.get('type') != 'Float32Array' or base.get('itemSize') != 3
                or base.get('normalized') is not False or accessor_count(base) != count
                or any(start < b and start + count > a for a, b in spans)):
            raise ValueError('Invalid cooked diffuser range.')
        spans.append((start, start + count))
    return rows
