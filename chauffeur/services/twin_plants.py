"""Household plant species: named EZ-Tree settings planted like a preset."""
import json
import logging
import math
import os
from pathlib import Path
import re
import threading
import uuid
from datetime import datetime, timezone

from services import twin_library, twin_store

_TABLE = json.loads((Path(__file__).resolve().parents[1] /
                     'static/twin/plant_options.json').read_text(encoding='utf-8'))
FIELDS = {field['path']: field for field in _TABLE['fields']}


def _leaves(value, prefix=''):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from _leaves(child, f'{prefix}{key}.')
    else:
        yield prefix[:-1], value


def clean_options(options) -> dict:
    """Validated nested options: numbers clamped into range, anything unknown refused.

    Partial input is allowed; the renderer copies these over the species' base preset.
    static/twin/plant_species.js cleanOptions() gives the same answer for the same input.
    """
    if not isinstance(options, dict):
        raise ValueError('Plant settings must be an object.')
    result = {}
    for path, value in _leaves(options):
        field = FIELDS.get(path)
        if not field:
            raise ValueError(f'Unknown plant setting: {path}.')
        if 'enum' in field:
            if value not in field['enum']:
                raise ValueError(f"{field['label']} must be one of {', '.join(field['enum'])}.")
        elif field.get('color'):
            if type(value) is not int or not 0 <= value <= 0xFFFFFF:
                raise ValueError(f"{field['label']} must be a colour from 0 to 16777215.")
        elif field.get('bool'):
            if type(value) is not bool:
                raise ValueError(f"{field['label']} must be true or false.")
        else:
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError(f"{field['label']} must be a number.")
            value = min(field['max'], max(field['min'], value))
            value = int(round(value)) if field.get('int') else float(value)
        node = result
        *parents, last = path.split('.')
        for key in parents:
            node = node.setdefault(key, {})
        node[last] = value
    return result


_LOCK = threading.RLock()
_LOG = logging.getLogger(__name__)
_FIELDS = {'name', 'kind', 'season', 'base', 'options'}
_VISUAL_FIELDS = {'base', 'kind', 'season', 'options'}


def root():
    return Path(twin_store.DATA_DIR) / 'plants'


def new_id():
    return 'plant-' + uuid.uuid4().hex[:12]


def _path(plant_id):
    if not isinstance(plant_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', plant_id):
        raise ValueError('Choose a plant species from the library.')
    return root() / f'{plant_id}.json'


def _read(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise ValueError('The plant library could not be read.') from exc


def _json(path, value):
    temp = path.with_name(f'.{path.name}-{uuid.uuid4().hex}.tmp')
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False), encoding='utf-8')
        os.replace(temp, path)
    except (OSError, ValueError) as exc:
        raise ValueError('The plant library could not be saved.') from exc
    finally:
        temp.unlink(missing_ok=True)


def _revision():
    path = root() / 'revision.json'
    value = _read(path) if path.exists() else 0
    if type(value) is not int or value < 0:
        raise ValueError('The plant library revision could not be read.')
    return value


def _publish(record):
    revision = _revision()
    _json(root() / 'revision.json', revision + 1)
    _json(_path(record['id']), record)
    return record


def _clean(fields, *, creating=False):
    if not isinstance(fields, dict):
        raise ValueError('Plant species fields must be an object.')
    allowed = _FIELDS if creating else _FIELDS | {'archived'}
    if fields.keys() - allowed:
        raise ValueError('Choose only supported plant species fields.')
    if creating and not {'name', 'kind', 'season', 'base'} <= fields.keys():
        raise ValueError('Give the plant a name, kind, season and base preset.')
    result = dict(fields)
    if 'name' in fields:
        name = fields['name']
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
            raise ValueError('Give the plant a name from 1 to 60 characters.')
        result['name'] = name.strip()
    if 'kind' in fields and fields['kind'] not in ('tree', 'shrub'):
        raise ValueError('Choose tree or shrub for the plant kind.')
    if 'season' in fields and fields['season'] not in ('deciduous', 'evergreen'):
        raise ValueError('Choose deciduous or evergreen for the plant season.')
    if 'base' in fields:
        kit = twin_library.kit('modern_farmhouse')
        if fields['base'] not in kit['shrubs'] + kit['backdrop_trees'] + kit['specimen_trees']:
            raise ValueError('Choose a plant base preset from the library.')
    if 'options' in fields or creating:
        try:
            result['options'] = clean_options(fields.get('options', {}))
        except OverflowError as exc:
            raise ValueError('Plant settings must contain finite numbers.') from exc
    if 'archived' in fields and type(fields['archived']) is not bool:
        raise ValueError('Archived must be true or false.')
    return result


def get(plant_id):
    with _LOCK:
        path = _path(plant_id)
        if not plant_id.startswith('plant-') or not path.is_file():
            raise KeyError('That plant species is missing.')
        return _read(path)


def create(fields, actor):
    with _LOCK:
        clean = _clean(fields, creating=True)
        now = datetime.now(timezone.utc).isoformat()
        return _publish(dict(clean, id=new_id(), revision=1, archived=False,
                             created=now, updated=now, by=actor))


def update(plant_id, change, actor):
    with _LOCK:
        record = get(plant_id)
        clean = _clean(change)
        if 'base' in clean and clean['base'] != record['base']:
            raise ValueError('A plant species base is fixed after creation.')
        visual_change = any(record.get(key) != value for key, value in clean.items()
                            if key in _VISUAL_FIELDS)
        record.update(clean)
        record.update(revision=record['revision'] + int(visual_change),
                      updated=datetime.now(timezone.utc).isoformat(), by=actor)
        return _publish(record)


def duplicate(plant_id, actor):
    with _LOCK:
        record = get(plant_id)
        fields = {key: record[key] for key in _FIELDS}
        fields['name'] = (record['name'] + ' copy')[:60]
        return create(fields, actor)


def archive(plant_id, archived, actor):
    return update(plant_id, {'archived': archived}, actor)


def catalogue(include_archived=False):
    with _LOCK:
        records = []
        for path in root().glob('plant-*.json'):
            try:
                record = _read(path)
                if not isinstance(record, dict) or not {'id', 'name', 'archived'} <= record.keys():
                    raise ValueError('Invalid plant species record.')
                if not isinstance(record['name'], str) or not isinstance(record['id'], str):
                    raise ValueError('Invalid plant species identity.')
                if include_archived or not record['archived']:
                    records.append(record)
            except ValueError:
                _LOG.warning('Skipping unreadable plant species record %s', path.name)
        return {'revision': _revision(), 'species': sorted(records, key=lambda record: (record['name'], record['id']))}
