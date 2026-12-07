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
SPECIES_WIDTH_MM = {
    'kentucky_bluegrass': 3, 'perennial_ryegrass': 3, 'fine_fescue': 1, 'tall_fescue': 6,
    'bermuda': 2, 'zoysia': 3, 'st_augustine': 9, 'centipede': 4,
}


def species_width_mm(type_id):
    type_id = type_id if isinstance(type_id, str) else None
    type_id = FIELDS['lawn']['type'].get('aliases', {}).get(type_id, type_id)
    return SPECIES_WIDTH_MM.get(type_id, SPECIES_WIDTH_MM['kentucky_bluegrass'])


def _finite(value):
    try:
        return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)
    except OverflowError:
        return False


def migrate_lawn_look(values, type_id=None):
    """Mirror grass_field.migrateLawnLook, including JS rounding (ties up)."""
    out = dict(values)
    for old, new, gain, places in (
        ('density', 'blades_per_sqft', 600, 1),
        ('scale', 'width_mm', species_width_mm(out.get('type', type_id)), 100),
    ):
        value = out.pop(old, None)
        if _finite(value) and not _finite(out.get(new)):
            spec = FIELDS['lawn'][new]
            scaled = float(value) * gain * places
            # Clamp before rounding infinities produced by large finite inputs.
            out[new] = min(spec['max'], max(spec['min'],
                math.floor(scaled + .5) / places if math.isfinite(scaled) else scaled))
    return out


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
    if part == 'lawn':
        for name in ('density', 'scale', 'blades_per_sqft', 'width_mm', 'blades_near_ft', 'blades_far_ft'):
            if name in values and values[name] is not None and not _finite(values[name]):
                label = FIELDS['lawn'].get(name, {}).get('label', name.capitalize())
                raise ValueError(f'{label} has an invalid value.')
        values = migrate_lawn_look(values)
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
            if part == 'lawn' and name in ('blades_near_ft', 'blades_far_ft'):
                clean = math.floor(clean * 10 + .5) / 10
            out[name] = clean
    if part == 'lawn' and 'blades_near_ft' in out and 'blades_far_ft' in out:
        out['blades_far_ft'] = max(out['blades_far_ft'], math.ceil(out['blades_near_ft'] * 15 - 1e-9) / 10)
    return out


def apply(site, part, values, *, replace=False):
    """Merge (or replace) one part's look on the site. A None value clears that
    field; an empty part and an empty look are removed so the plan stays as before."""
    # Validate the request before using any of its values as a mapping.
    normalize(part, values)
    if part == 'lawn' and any(key in values for key in ('blades_near_ft', 'blades_far_ft')):
        if (not all(key in values for key in ('blades_near_ft', 'blades_far_ft')) or
                (values['blades_near_ft'] is None) != (values['blades_far_ft'] is None)):
            raise ValueError('Send both grass distances as numbers, or both as Auto.')
    look = dict(site.get('look') or {})
    current = {} if replace else dict(look.get(part) or {})
    if part == 'lawn':
        current = normalize(part, migrate_lawn_look(current))
        legacy = values
        values = migrate_lawn_look(values, current.get('type'))
        for old, new in (('density', 'blades_per_sqft'), ('scale', 'width_mm')):
            if old in legacy and legacy[old] is None and new not in values:
                values[new] = None
    clean = normalize(part, values)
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
