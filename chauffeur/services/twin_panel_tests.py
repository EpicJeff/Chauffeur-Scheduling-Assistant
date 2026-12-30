"""Bounded, measurement-only panel runs. No household or HA state is retained."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import tempfile
import threading

from services import twin_store

MAX_BYTES = 64 * 1024
STAGES = ('rest', 'orbit', 'orbit-half', 'empty', 'no-models', 'no-plants',
          'room', 'room-look', 'room-walk', 'lamp', 'home-update', 'rest-again')
STATES = ('waiting', 'running', 'finished', 'failed', 'context-lost', 'stopped')
LIGHTING = ('ready', 'partial', 'baked', 'missing', 'failed', 'offline', 'low', 'off',
            'off (Unlit)', 'loading', 'waiting for plants', 'waiting for sign-in', 'waiting for the yard')
NUMBERS = {'frames', 'median_ms', 'mean_ms', 'worst_ms', 'script_ms', 'draws', 'triangles',
           'width', 'height', 'gpu_ms', 'gpu_samples', 'warmup_ms', 'measure_ms', 'elapsed_ms', 'mixed_hidden_triangles', 'mixed_kept_triangles', 'room_content', 'updates', 'update_ms', 'update_worst_ms', 'live_updates', 'live_update_ms'}
WORK = {'reflections': {'steps', 'captures', 'swaps'},
        'sum': {'steps', 'tilesRebuilt', 'batches', 'restarts'},
        'sun': {'redraws', 'directCalls', 'directDraws', 'shadowDraws', 'shadowTriangles', 'shadowPasses'}}
_lock = threading.RLock()
LIGHTING_REASONS = {'receivers-changed', 'receivers-missing', 'models-missing',
                    'lamp-load-failed', 'lamps-missing', 'source-changed'}


def _utf8(value):
    if not isinstance(value, str):
        return False
    try:
        value.encode('utf-8')
        return True
    except UnicodeError:
        return False


def _lighting_details(value):
    _fields(value, {'reason', 'pieces', 'totalPieces', 'vertices', 'totalVertices',
                    'names', 'updating', 'tryingAgain', 'fullLow', 'lightCover', 'changed'})
    if 'changed' in value:
        _fields(value['changed'], {'gone', 'added', 'parent', 'position',
                                   'material', 'map', 'alphaMap', 'colour'})
        if any(type(count) is not int or not 1 <= count <= 2**53-1
               for count in value['changed'].values()):
            raise ValueError('Invalid lighting change count.')
    if 'reason' in value and (not _utf8(value['reason']) or not 1 <= len(value['reason']) <= 160
                              or any(ord(c) < 32 or ord(c) == 127 for c in value['reason'])):
        raise ValueError('Invalid lighting reason.')
    for key in ('pieces', 'totalPieces', 'vertices', 'totalVertices'):
        if key in value and (type(value[key]) is not int or not 0 <= value[key] <= 2**53-1):
            raise ValueError('Invalid lighting count.')
    for part, total in (('pieces', 'totalPieces'), ('vertices', 'totalVertices')):
        if part in value and (total not in value or value[part] > value[total]):
            raise ValueError('Invalid lighting totals.')
    for key in ('updating', 'tryingAgain', 'fullLow', 'lightCover'):
        if key in value and type(value[key]) is not bool:
            raise ValueError('Invalid lighting flag.')
    names = value.get('names', [])
    if not isinstance(names, list) or len(names) > 8 or any(
            not _utf8(name) or not 1 <= len(name) <= 160 or
            any(ord(c) < 32 or ord(c) == 127 for c in name) for name in names):
        raise ValueError('Invalid lighting piece names.')


def _number(value):
    if value is not None and (type(value) not in (int, float) or not 0 <= value <= 2**53-1 or not math.isfinite(value)):
        raise ValueError('Measurements must be nonnegative finite numbers or null.')


def _fields(value, allowed):
    if not isinstance(value, dict) or set(value) - set(allowed):
        raise ValueError('Unknown panel test fields.')


def _resources(row):
    if row.get('memory') is not None:
        _fields(row['memory'], {'usedJSHeapSize', 'totalJSHeapSize', 'jsHeapSizeLimit'})
        for value in row['memory'].values():
            _number(value)
    if row.get('work') is not None:
        _fields(row['work'], WORK)
        for group, values in row['work'].items():
            if values is not None:
                _fields(values, WORK[group])
                for value in values.values():
                    _number(value)

def validate(body):
    _fields(body, {'id', 'tier', 'gpu', 'state', 'stage', 'start_reason', 'load_ms',
                   'lighting_state', 'lighting_details', 'stages', 'loading', 'failure_code',
                   'neighbourhood_enabled', 'neighbourhood_showing', 'street_settled', 'plant_cards'})
    if 'plant_cards' in body and body['plant_cards'] not in ('plain', 'live-pending', 'live', 'baked'):
        raise ValueError('Invalid plant card kind.')
    for key in ('neighbourhood_enabled', 'neighbourhood_showing', 'street_settled'):
        if key in body and type(body[key]) is not bool:
            raise ValueError('Invalid neighbourhood flag.')
    if not isinstance(body.get('id'), str) or not re.fullmatch(r'[a-f0-9]{32}', body['id']):
        raise ValueError('Invalid panel test id.')
    if body.get('tier') not in ('baked', 'low', 'medium', 'high', 'max') or body.get('state') not in STATES:
        raise ValueError('Invalid panel test state or tier.')
    if body.get('stage') is not None and body['stage'] not in STAGES:
        raise ValueError('Unknown panel test stage.')
    if body.get('start_reason') not in (None, 'settled', 'timeout'):
        raise ValueError('Invalid start reason.')
    if body.get('lighting_state') is not None and body['lighting_state'] not in LIGHTING:
        raise ValueError('Invalid lighting state.')
    if 'lighting_details' in body:
        _lighting_details(body['lighting_details'])
    if body.get('failure_code') not in (None, 'stage-error', 'context-lost', 'stopped', 'baked-not-shown'):
        raise ValueError('Invalid failure code.')
    gpu = body.get('gpu')
    if gpu is not None and (not _utf8(gpu) or len(gpu) > 512 or any(ord(c) < 32 or ord(c) == 127 for c in gpu)):
        raise ValueError('Invalid GPU description.')
    _number(body.get('load_ms'))
    stages = body.get('stages')
    if not isinstance(stages, list) or len(stages) > len(STAGES):
        raise ValueError('At most twelve panel test stages are allowed.')
    seen = set()
    for row in stages:
        _fields(row, NUMBERS | {'stage', 'state', 'memory', 'work', 'settled', 'limited', 'skip_reason',
                               'lighting_state', 'lighting_details', 'neighbourhood_showing'})
        if row.get('lighting_state') is not None and row['lighting_state'] not in LIGHTING:
            raise ValueError('Invalid stage lighting state.')
        if 'lighting_details' in row:
            _lighting_details(row['lighting_details'])
        if row.get('stage') not in STAGES or row['stage'] in seen:
            raise ValueError('Unknown or duplicate stage.')
        seen.add(row['stage'])
        if row.get('state') not in ('started', 'completed', 'skipped', 'failed', 'context-lost', 'stopped'):
            raise ValueError('Invalid stage state.')
        for field in NUMBERS & row.keys():
            _number(row[field])
        for field in ('settled', 'limited', 'neighbourhood_showing'):
            if field in row and type(row[field]) is not bool:
                raise ValueError('Invalid stage flag.')
        if row.get('skip_reason') not in (None, 'no-room', 'no-baked-lamp'):
            raise ValueError('Invalid skip reason.')
        _resources(row)
    loading = body.get('loading', [])
    if not isinstance(loading, list) or len(loading) > 24:
        raise ValueError('At most 24 loading rows are allowed.')
    for row in loading:
        _fields(row, {'at_ms', 'frames', 'median_ms', 'worst_ms', 'script_ms',
                      'draws', 'triangles', 'memory', 'lighting_state', 'work', 'waiting_for'})
        if 'at_ms' not in row:
            raise ValueError('Loading timestamp required.')
        for key in ('at_ms', 'frames', 'median_ms', 'worst_ms', 'script_ms', 'draws', 'triangles'):
            if key in row:
                _number(row[key])
        if row.get('lighting_state') is not None and row['lighting_state'] not in LIGHTING:
            raise ValueError('Invalid loading lighting state.')
        waits = row.get('waiting_for', [])
        codes = {'house', 'first-picture', 'compiling', 'rebuild', 'plants', 'yard',
                 'house-settling', 'exposure', 'baked-light', 'handover', 'live-lighting', 'lighting', 'street'}
        if (not isinstance(waits, list) or len(waits) > 13
                or any(not isinstance(code, str) or code not in codes for code in waits)
                or len(set(waits)) != len(waits)):
            raise ValueError('Invalid loading wait codes.')
        _resources(row)
    return deepcopy(body)


def _path():
    return Path(twin_store.DATA_DIR) / 'house_panel_tests.json'


def _read(*, saving=False):
    try:
        value = json.loads(_path().read_text(encoding='utf-8'))
    except FileNotFoundError:
        return []
    except OSError:
        if saving:
            raise
        return []
    except (ValueError, UnicodeError, RecursionError):
        try:
            _path().replace(_path().with_name('house_panel_tests.damaged.json'))
        except OSError:
            pass  # A read-only disk must still allow the viewer to read no runs.
        return []
    rows = []
    for row in value if isinstance(value, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get('id'), str) or not re.fullmatch(r'[a-f0-9]{32}', row['id']):
            continue
        try:
            stamp = datetime.fromisoformat(row['created_at'])
            if stamp.tzinfo is None:
                continue
            # Older files must not be able to poison every JSON response.
            json.dumps(row, ensure_ascii=False, allow_nan=False).encode('utf-8')
        except (KeyError, TypeError, ValueError, UnicodeError, RecursionError):
            continue
        rows.append(row)
    return rows


def runs():
    with _lock:
        return _read()[:20]


def _version():
    # Read the add-on's source version, never a deployment or household setting.
    text = (Path(__file__).resolve().parents[1] / 'config.yaml').read_text(encoding='utf-8')
    match = re.search(r'^version:\s*[\'"]?([\w.\-]+)', text, re.MULTILINE)
    return match.group(1) if match else 'unknown'


def save(body, *, ua=''):
    value = validate(body)
    stamp = datetime.now(timezone.utc).isoformat()
    # Headers are metadata only; no request URL, identity or credential is copied.
    value.update(server_at=stamp, app_version=_version(),
                 ua=''.join(c for c in ua if ord(c) >= 32 and ord(c) != 127 and _utf8(c))[:512])
    with _lock:
        rows = _read(saving=True)
        previous = next((r for r in rows if r['id'] == value['id']), None)
        value['created_at'] = previous['created_at'] if previous else stamp
        rows = [value] + [r for r in rows if r['id'] != value['id']]
        rows.sort(key=lambda r: r['created_at'], reverse=True)
        path, temp = _path(), None
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                             prefix=path.stem + '-', suffix='.tmp', delete=False) as stream:
                temp = Path(stream.name)
                json.dump(rows[:20], stream, allow_nan=False, separators=(',', ':'))
                stream.flush()
                os.fsync(stream.fileno())
            temp.replace(path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
    return value
