"""Household plant species: named EZ-Tree settings planted like a preset."""
import json
import math
from pathlib import Path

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
