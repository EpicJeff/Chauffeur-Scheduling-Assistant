"""Ordinary authored house details; no renderer or neighbourhood dependencies."""
from copy import deepcopy
import math
import re

OPS = ('add_chimney', 'update_chimney', 'delete_chimney')
CHIMNEY_FIELDS = ('at', 'size_ft', 'top_ft', 'material', 'cap')


def number(v):
    return type(v) in (int, float) and -1e5 <= v <= 1e5 and math.isfinite(v)


def gambrel(section):
    value = section.get('gambrel')
    if value is None:
        return
    if (section.get('kind') != 'gable' or not isinstance(value, dict)
            or set(value) != {'break_ft', 'lower_pitch'}
            or not number(value['break_ft']) or not 1 <= value['break_ft'] <= 12
            or not number(value['lower_pitch']) or not 8 <= value['lower_pitch'] <= 30):
        raise ValueError('Gambrel needs a gable, Break height from 1 to 12 ft and Lower pitch from 8 to 30 /12.')
    from services.twin_model_supports import is_supported
    if is_supported(section):
        raise ValueError('Gambrel is not available on supported porch roofs.')
    sides = ('x0', 'x1') if section.get('ridge') == 'y' else ('y0', 'y1')
    if any(not number((section.get('pitches') or {}).get(side, section.get('pitch', 8)))
           or (section.get('pitches') or {}).get(side, section.get('pitch', 8)) < 1 for side in sides):
        raise ValueError('Gambrel upper pitches must be at least 1 /12.')
    if any(value['lower_pitch'] <= (section.get('pitches') or {}).get(side, section.get('pitch', 8)) for side in sides):
        raise ValueError('Gambrel Lower pitch must be greater than both upper pitches.')
    if any(section.get('ends', {}).get(section.get('ridge', 'x') + str(i), 'gable') != 'gable' for i in (0, 1)):
        raise ValueError('A gambrel needs two gable ends; remove the hip or clipped end first.')


def cladding(value):
    if value is None:
        return None
    if (not isinstance(value, dict) or set(value) != {'height_ft', 'material'}
            or not number(value['height_ft']) or not .5 <= value['height_ft'] <= 30):
        raise ValueError('Lower cladding needs a material and a height from 0.5 to 30 ft.')
    from services.twin_library import normalize_material_slot
    material = normalize_material_slot(value['material'])
    if material is None:
        raise ValueError('Choose a material for Lower cladding.')
    return dict(height_ft=value['height_ft'], material=material)


def shutters(piece):
    from services.twin_objects import SCHEMA
    value = piece.get('shutters')
    if value is not None and (piece.get('kind') != 'window' or not isinstance(value, dict)
            or set(value) - {'style', 'width_ft', 'dogs'}
            or not isinstance(value.get('style'), str) or value['style'] not in SCHEMA['shutter_styles']
            or value.get('width_ft') is not None and (not number(value['width_ft']) or not .75 <= value['width_ft'] <= 4)
            or 'dogs' in value and type(value['dogs']) is not bool):
        raise ValueError('Shutters belong to windows; choose a style, a width from 0.75 to 4 ft, and dogs on or off.')


def chimney(record, building):
    if (not isinstance(record, dict) or set(record) - set(CHIMNEY_FIELDS) - {'id', 'src', 'state', 'height'}
            or not isinstance(record.get('id'), str) or not re.fullmatch(r'[A-Za-z0-9_.:~-]{1,120}', record['id'])):
        raise ValueError('Choose a unique chimney id.')
    at, size = record.get('at'), record.get('size_ft', [3, 3])
    if not isinstance(at, (list, tuple)) or len(at) != 2 or not all(number(v) for v in at):
        raise ValueError('Choose a finite chimney position.')
    if not isinstance(size, (list, tuple)) or len(size) != 2 or not all(number(v) and 1.5 <= v <= 8 for v in size):
        raise ValueError('Chimney Width and Depth must be from 1.5 to 8 ft.')
    if not number(record.get('top_ft', 3)) or not 1 <= record.get('top_ft', 3) <= 10:
        raise ValueError('Height above roof must be from 1 to 10 ft.')
    if 'height' in record and (not number(record['height']) or not 0 < record['height'] <= 60):
        raise ValueError('An authored chimney height must be greater than 0 ft and at most 60 ft.')
    if type(record.get('cap', True)) is not bool:
        raise ValueError('Chimney Cap must be on or off.')
    from services.twin_terrain import footprint, inside
    poly = footprint({**building, 'position': [0, 0], 'rotation': 0})
    def distance(a, b):
        d = [b[i] - a[i] for i in (0, 1)]
        t = max(0, min(1, sum((at[i]-a[i])*d[i] for i in (0, 1)) / (sum(v*v for v in d) or 1)))
        return math.dist(at, [a[i]+t*d[i] for i in (0, 1)])
    if not poly or not inside(poly, at) and min(distance(a, poly[(i+1) % len(poly)]) for i, a in enumerate(poly)) > 3:
        raise ValueError('Place the chimney inside the building or within 3 ft of an outside wall.')
    if 'material' in record:
        from services.twin_library import normalize_material_slot
        material = normalize_material_slot(record['material'])
        if material is None:
            record.pop('material')
        else:
            record['material'] = material


def validate_building(building):
    for wall in building.get('walls', []):
        if 'cladding_split' in wall:
            if not wall.get('exterior') and wall['cladding_split'] is not None:
                raise ValueError('Lower cladding belongs to outside walls.')
            wall['cladding_split'] = cladding(wall['cladding_split'])
    for level in building.get('levels', []):
        if isinstance(level.get('materials'), dict) and 'cladding_split' in level['materials']:
            level['materials']['cladding_split'] = cladding(level['materials']['cladding_split'])
    for opening in building.get('openings', []):
        shutters(opening)
        from services.twin_window_packages import validate
        validate(opening)
    for section in building.get('roof', {}).get('sections', []):
        gambrel(section)
    if 'chimneys' in building:
        if not isinstance(building['chimneys'], list) or len(building['chimneys']) > 100:
            raise ValueError('Choose at most 100 chimneys for a building.')
        used = {p.get('id') for name, rows in building.items() if name != 'chimneys' and isinstance(rows, list)
                for p in rows if isinstance(p, dict)}
        for record in building['chimneys']:
            chimney(record, building)
            if record['id'] in used:
                raise ValueError('That chimney id is already in use.')
            used.add(record['id'])


def apply_op(model, op, actor='person'):
    building = next((b for b in model['buildings'] if b['id'] == op.get('building')), None)
    if building is None:
        raise ValueError('That building is missing.')
    rows = building.get('chimneys', [])
    index = next((i for i, p in enumerate(rows) if p['id'] == op.get('chimney', op.get('id'))), None)
    adding = op['op'] == 'add_chimney'
    if not adding and index is None:
        raise ValueError('That chimney is missing.')
    if op['op'] == 'delete_chimney':
        rows.pop(index)
        return 'Removed the chimney.'
    if not adding and not any(k in op for k in CHIMNEY_FIELDS):
        raise ValueError('Choose chimney settings to change.')
    record = {} if adding else deepcopy(rows[index])
    record.update({k: deepcopy(op[k]) for k in CHIMNEY_FIELDS if k in op})
    if adding:
        n = len(rows)
        used = {p.get('id') for values in building.values() if isinstance(values, list) for p in values if isinstance(p, dict)}
        while f'chimney:{n}' in used:
            n += 1
        record['id'] = op.get('id', f'chimney:{n}')
        if record['id'] in used:
            raise ValueError('That chimney id is already in use.')
    chimney(record, building)
    if actor == 'person':
        record['src'] = {'person': True}
    if adding:
        building.setdefault('chimneys', []).append(record)
    else:
        rows[index] = record
    return 'Added the chimney.' if adding else 'Changed the chimney.'
