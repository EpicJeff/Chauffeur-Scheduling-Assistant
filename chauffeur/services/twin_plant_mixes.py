"""Reusable planting mixes, stored beside the household plant species library."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import logging
import math
import os
from pathlib import Path
import re
import threading
import uuid

from services import twin_imports, twin_library, twin_plants, twin_store

_TABLE = json.loads((Path(__file__).resolve().parents[1] /
                     'static/twin/plant_mix_fields.json').read_text(encoding='utf-8'))
MIX_FIELDS = {field['path']: field for field in _TABLE['mix_fields']}
ROW_FIELDS = {field['path']: field for field in _TABLE['row_fields']}
_FIELDS = {'name', 'rows', *MIX_FIELDS}
_VISUAL_FIELDS = {'rows', 'fill', 'inset_ft'}
_LOCK = threading.RLock()
_LOG = logging.getLogger(__name__)


def root():
    return Path(twin_store.DATA_DIR) / 'plant_mixes'


def new_id():
    return 'mix-' + uuid.uuid4().hex[:12]


def _path(mix_id):
    if not isinstance(mix_id, str) or not re.fullmatch(r'mix-[A-Za-z0-9_-]+', mix_id):
        raise ValueError('Choose a planting mix from the library.')
    return root() / f'{mix_id}.json'


def _read(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise ValueError('The planting mix library could not be read.') from exc


def _json(path, value):
    temp = path.with_name(f'.{path.name}-{uuid.uuid4().hex}.tmp')
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False), encoding='utf-8')
        os.replace(temp, path)
    except (OSError, ValueError) as exc:
        raise ValueError('The planting mix library could not be saved.') from exc
    finally:
        temp.unlink(missing_ok=True)


def _revision():
    path = root() / 'revision.json'
    value = _read(path) if path.exists() else 0
    if type(value) is not int or value < 0:
        raise ValueError('The planting mix library revision could not be read.')
    return value


def _publish(record):
    # Publish the invalidation first, as for species: a failed record write can
    # cause an extra refresh but can never leave readers on a stale revision.
    _json(root() / 'revision.json', _revision() + 1)
    _json(_path(record['id']), record)
    return record


def _value(field, value):
    label = field['label']
    if field.get('pair'):
        if not isinstance(value, list) or len(value) != 2:
            raise ValueError(f'{label} must contain a minimum and maximum.')
        scalar = {key: item for key, item in field.items() if key != 'pair'}
        return sorted(_value(scalar, item) for item in value)
    if field.get('bool'):
        if type(value) is not bool:
            raise ValueError(f'{label} must be true or false.')
        return value
    if 'enum' in field:
        if value not in field['enum']:
            raise ValueError(f"{label} must be one of {', '.join(field['enum'])}.")
        return value
    try:
        finite = type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        finite = False
    if not finite:
        raise ValueError(f'{label} must be a finite number.')
    value = min(field['max'], max(field['min'], value))
    return int(round(value)) if field.get('int') else float(value)


def _plant(value):
    if not isinstance(value, dict) or len(value) != 1:
        raise ValueError('Choose exactly one preset, species or imported plant for each row.')
    kind, ref = next(iter(value.items()))
    valid = False
    if isinstance(ref, str):
        if kind == 'preset':
            kit = twin_library.kit('modern_farmhouse')
            valid = ref in kit['shrubs'] + kit['backdrop_trees'] + kit['specimen_trees']
        elif kind == 'species':
            try:
                twin_plants.get(ref)
                valid = True
            except (KeyError, ValueError):
                pass
        elif kind == 'asset':
            try:
                asset = twin_imports.get(ref)
                valid = isinstance(asset, dict) and asset.get('kind') == 'plant'
            except (OSError, ValueError):
                pass
    if not valid:
        raise ValueError('Choose an existing preset, species or imported plant from the library.')
    return {kind: ref}


def _rows(rows):
    if not isinstance(rows, list) or len(rows) > 12:
        raise ValueError('A planting mix must have a list of at most 12 rows.')
    result, seen = [], set()
    for row in rows:
        if not isinstance(row, dict) or row.keys() - {'id', 'plant', *ROW_FIELDS}:
            raise ValueError('Choose only supported planting mix row fields.')
        row_id = row.get('id', 'r-' + uuid.uuid4().hex[:8])
        if not isinstance(row_id, str) or not re.fullmatch(r'r-[0-9a-f]{8}', row_id):
            raise ValueError('Give each planting mix row a valid row id.')
        if row_id in seen:
            raise ValueError('Each planting mix row must have a different id.')
        seen.add(row_id)
        clean = {'id': row_id, 'plant': _plant(row.get('plant'))}
        clean.update({key: _value(field, row.get(key, deepcopy(field['default'])))
                      for key, field in ROW_FIELDS.items()})
        result.append(clean)
    return result


def _clean(fields, *, creating=False):
    if not isinstance(fields, dict):
        raise ValueError('Planting mix fields must be an object.')
    allowed = _FIELDS if creating else _FIELDS | {'archived'}
    if fields.keys() - allowed:
        raise ValueError('Choose only supported planting mix fields.')
    if creating and 'name' not in fields:
        raise ValueError('Give the planting mix a name.')
    result = {}
    if 'name' in fields:
        name = fields['name']
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
            raise ValueError('Give the planting mix a name from 1 to 60 characters.')
        result['name'] = name.strip()
    for key, field in MIX_FIELDS.items():
        if key in fields or creating:
            result[key] = _value(field, fields.get(key, field['default']))
    if 'rows' in fields or creating:
        result['rows'] = _rows(fields.get('rows', []))
    if 'archived' in fields:
        if type(fields['archived']) is not bool:
            raise ValueError('Archived must be true or false.')
        result['archived'] = fields['archived']
    return result


def get(mix_id):
    with _LOCK:
        path = _path(mix_id)
        if not path.is_file():
            raise KeyError('That planting mix is missing.')
        return _read(path)


def create(fields, actor):
    with _LOCK:
        clean = _clean(fields, creating=True)
        now = datetime.now(timezone.utc).isoformat()
        return _publish(dict(clean, id=new_id(), revision=1, archived=False,
                             created=now, updated=now, by=actor))


def update(mix_id, change, actor):
    with _LOCK:
        record = get(mix_id)
        clean = _clean(change)
        visual = any(record.get(key) != value for key, value in clean.items() if key in _VISUAL_FIELDS)
        record.update(clean)
        record.update(revision=record['revision'] + int(visual),
                      updated=datetime.now(timezone.utc).isoformat(), by=actor)
        return _publish(record)


def duplicate(mix_id, actor):
    with _LOCK:
        record = get(mix_id)
        fields = {key: record[key] for key in _FIELDS}
        fields['name'] = (record['name'] + ' copy')[:60]
        return create(fields, actor)


def archive(mix_id, archived, actor):
    return update(mix_id, {'archived': archived}, actor)


def catalogue(include_archived=False):
    with _LOCK:
        records = []
        for path in root().glob('mix-*.json'):
            try:
                record = _read(path)
                if (not isinstance(record, dict) or not {'id', 'name', 'archived'} <= record.keys()
                        or not isinstance(record['id'], str) or not isinstance(record['name'], str)):
                    raise ValueError('Invalid planting mix record.')
                if include_archived or not record['archived']:
                    records.append(record)
            except ValueError:
                _LOG.warning('Skipping unreadable planting mix record %s', path.name)
        return {'revision': _revision(), 'mixes': sorted(records, key=lambda record: (record['name'], record['id']))}
