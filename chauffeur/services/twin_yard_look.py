"""The house's lawn and water look (plan['site']['look']).

The field table is static/twin/yard_look_fields.json, the same table as
static/twin/yard_look.js; a test keeps them equal. Stored values are only
the fields a person set, valid and clamped; a missing field is today's look.
"""
import json
import math
import re
from pathlib import Path

FIELDS = json.loads((Path(__file__).resolve().parents[1] / 'static/twin/yard_look_fields.json').read_text(encoding='utf-8'))
PARTS = ('lawn', 'water')
_HEX = re.compile(r'^#[0-9a-f]{6}$')


def _field(spec, value):
    if value is None:
        return None
    kind = spec['kind']
    if kind == 'choice':
        if not isinstance(value, str):
            return None
        value = spec.get('aliases', {}).get(value, value)
        return value if value in spec['choices'] else None
    if kind == 'bool':
        return value if isinstance(value, bool) else None
    if kind == 'color':
        text = value.strip().lower() if isinstance(value, str) else ''
        return text if _HEX.match(text) else None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        if not math.isfinite(value):
            return None
    except OverflowError:
        return None
    clamped = min(spec['max'], max(spec['min'], value))
    return math.floor(clamped + 0.5) if kind == 'int' else float(clamped)


def normalize(part, values):
    """Valid, clamped stored fields. Raises ValueError for an unknown part or field."""
    if part not in PARTS:
        raise ValueError('Choose the lawn or the water.')
    if not isinstance(values, dict):
        raise ValueError('Send the look as named values.')
    specs = FIELDS[part]
    unknown = [name for name in values if name not in specs]
    if unknown:
        raise ValueError(f'Unknown {part} look setting: {unknown[0]}.')
    out = {}
    for name, value in values.items():
        clean = _field(specs[name], value)
        if value is not None and clean is None:
            raise ValueError(f'{specs[name]["label"]} has an invalid value.')
        if clean is not None:
            out[name] = clean
    return out


def apply(site, part, values, *, replace=False):
    """Merge (or replace) one part's look on the site. A None value clears that
    field; an empty part and an empty look are removed so the plan stays as before."""
    clean = normalize(part, values)
    look = dict(site.get('look') or {})
    current = {} if replace else dict(look.get(part) or {})
    for name, value in values.items():
        if value is None:
            current.pop(name, None)
    current.update(clean)
    # The next lawn save stores a species id even if only a slider changed.
    aliases = FIELDS[part].get('type', {}).get('aliases', {})
    if isinstance(current.get('type'), str) and current['type'] in aliases:
        current['type'] = aliases[current['type']]
    if current:
        look[part] = current
    else:
        look.pop(part, None)
    if look:
        site['look'] = look
    else:
        site.pop('look', None)
    return site
