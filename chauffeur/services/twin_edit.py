"""Shared, pure house edits and their append-only storage boundary."""

from copy import deepcopy
import math
import re

from services.twin_timing import timed as _edit_timed
from services import twin_joints, twin_place, twin_plan, twin_register
from services.twin_model_supports import CHOICE_FIELDS, carry_fields, edge_pairs
from services.twin_model_roofs import choice_block, valley_extended


EDITABLE = {
    'wall': ('height', 'thickness', 'exterior', 'cladding_split'),
    'opening': ('width', 'sill', 'head', 'kind', 'panels', 'at', 'shutters', 'unit_widths', 'unit_types', 'transom'),
    'room': ('name', 'ha_area', 'floor_offset_ft', 'flat_ceiling', 'porch_beam'),
    'porch': ('flat_ceiling', 'porch_beam'),
    'roof': ('kind', 'pitch', 'plate', 'overhang', 'ridge', 'low_side', 'ends', 'gable_ends', 'gambrel'),
    'chimney': ('at', 'size_ft', 'top_ft', 'material', 'cap'),
    'building': ('name', 'position', 'rotation', 'base'),
    'level': ('name', 'elevation', 'ceiling', 'cladding_split'),
}
_OPENING_KINDS = ('window', 'door', 'slider', 'bifold', 'passage', 'garage')


def _number(value, label, minimum=None, maximum=None, positive=False):
    # Check the bound before isfinite, which converts ints to float and can
    # overflow on an LLM's arbitrarily large integer.
    if (type(value) not in (int, float) or not -1e5 <= value <= 1e5
            or not math.isfinite(value)
            or (positive and value <= 0)
            or (minimum is not None and value < minimum)
            or (maximum is not None and value > maximum)):
        raise ValueError(f'Invalid {label}.')
    return value


def _point(value, label):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f'{label} needs two coordinates.')
    return [_number(v, label) for v in value]


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{label} must be nonempty text.')
    return value


def _entries(plan):
    """Yield kind, piece, building and containing list, without global id maps."""
    for building in plan['buildings']:
        yield 'building', building, building, plan['buildings']
        for name, kind in (('levels', 'level'), ('walls', 'wall'),
                           ('openings', 'opening'), ('rooms', 'room'),
                           ('stairs', 'stair'), ('fireplaces', 'room_fireplace'), ('runs', 'run'), ('fixtures', 'fixture'),
                           ('lights', 'light'), ('chimneys', 'chimney')):
            for piece in building.get(name, []):
                if name == 'lights' and piece.get('surface'):
                    continue  # The anchor below owns this read fixture's tombstone.
                yield kind, piece, building, building[name]
        room_ids = {room['id'] for room in building.get('rooms', [])}
        # Room-less porch ids share the legacy _find namespace with other pieces.
        for piece in building.get('porches', []):
            if piece.get('id') not in room_ids:
                yield 'porch', piece, building, building['porches']
        for piece in building.get('anchors', []):
            if piece.get('surface'):
                yield 'fixture', piece, building, building['anchors']
        for piece in building['roof']['sections']:
            yield 'roof', piece, building, building['roof']['sections']


def _find(plan, piece_id, building=None, kind=None):
    _text(piece_id, 'Piece id')
    if building is not None:
        _text(building, 'Building id')
    matches = [entry for entry in _entries(plan)
               if entry[1].get('id') == piece_id
               and (building is None or entry[2].get('id') == building)
               and (kind is None or entry[0] == kind)]
    if not matches:
        raise ValueError(f'Unknown piece {piece_id}.')
    if len(matches) != 1:
        raise ValueError(f'Piece {piece_id} is ambiguous; name its building.')
    return matches[0]


def _mark(piece):
    src = piece.get('src') or {}
    piece['src'] = {'person': True, **{k: src[k] for k in ('sheet', 'page') if k in src}}


FIELD_LABELS = {
    'gambrel': 'Gambrel', 'break_ft': 'Break height', 'lower_pitch': 'Lower pitch',
    'cladding_split': 'Lower cladding', 'shutters': 'Shutters', 'top_ft': 'Height above roof',
    'sides': 'Porch sides', 'doors': 'Porch door', 'fireplaces': 'Porch fireplace',
    'ha_area': 'Home Assistant area', 'low_side': 'Low side', 'at': 'Distance along the wall',
    'sill': 'Height above floor', 'head': 'Top of opening', 'plate': 'Wall height under the roof',
    'base': 'Height above ground', 'elevation': 'Height above ground', 'flat_ceiling': 'Flat ceiling', 'porch_beam': 'Beam', 'gable_ends': 'Ends',
}


def _floor_name(level, building):
    if level.get('name'):
        return level['name']
    levels = sorted(building.get('levels', []), key=lambda row: row.get('elevation', 0))
    return f'Floor {levels.index(level) + 1}' if level in levels else 'floor'


def _label(kind, piece, building=None):
    """Plain identity shared by edit summaries and the editor's About prompt."""
    if kind == 'run' and piece.get('kind') == 'island':
        return 'an island'
    if kind == 'run' and piece.get('kind') == 'bath_floor':
        return 'a tub'
    if kind == 'run' and piece.get('kind') == 'bath':
        return 'a bathroom run'
    if piece.get('name'):
        return f'the {piece["name"]}'
    building = building or {}
    if kind == 'level':
        return f'the {_floor_name(piece, building)}'
    level_id = piece.get('level')
    if kind == 'opening':
        wall = next((w for w in building.get('walls', []) if w['id'] == piece.get('wall')), {})
        section = next((s for s in building.get('roof', {}).get('sections', []) if s['id'] == piece.get('section')), {})
        level_id = wall.get('level', section.get('level', level_id))
    level = next((l for l in building.get('levels', []) if l['id'] == level_id), {})
    floor = _floor_name(level, building)
    if kind == 'wall':
        points = [p for w in building.get('walls', []) for p in (w['from'], w['to'])]
        if piece.get('exterior') and points:
            x0, y0 = [min(p[i] for p in points) for i in (0, 1)]
            x1, y1 = [max(p[i] for p in points) for i in (0, 1)]
            a, b = piece['from'], piece['to']
            side = ('front' if max(abs(p[1] - y0) for p in (a, b)) < .1 else
                    'back' if max(abs(p[1] - y1) for p in (a, b)) < .1 else
                    'left' if max(abs(p[0] - x0) for p in (a, b)) < .1 else
                    'right' if max(abs(p[0] - x1) for p in (a, b)) < .1 else None)
            if side:
                return f'the {floor} {side} wall'
        return f'a {floor} wall'
    if kind == 'opening':
        name = {'slider': 'sliding door', 'bifold': 'folding door', 'garage': 'garage door',
                'passage': 'open passage'}.get(piece.get('kind'), piece.get('kind', 'opening'))
        return f'a {floor} {name}'
    return {'roof': 'a roof section', 'building': 'the house', 'level': 'the floor',
            'room': 'a room', 'stair': 'a staircase', 'room_fireplace': 'a fireplace', 'run': 'a kitchen run',
            'fixture': 'a fixture', 'light': 'a light'}.get(kind, 'a piece')


def _wall(building, opening):
    wall = next((w for w in building['walls'] if w['id'] == opening.get('wall')), None)
    if wall is None:
        raise ValueError('This opening must reference a wall to slide along it.')
    return wall


def _wall_vector(wall):
    dx, dy = [wall['to'][i] - wall['from'][i] for i in (0, 1)]
    length = math.hypot(dx, dy)
    return [dx / length, dy / length], length


def _opening_valid(building, piece):
    from services.twin_floors import opening_reference
    wall = next((w for w in building['walls'] if w['id'] == piece.get('wall')), None)
    reference = opening_reference(building, wall, piece['at'])[0] if wall else 0
    reason = twin_plan._opening_error(
        piece, {w['id']: w for w in building['walls']},
        {s['id']: s for s in building['roof']['sections']}, reference)
    if reason:
        raise ValueError(f'Invalid opening: {reason}.')


def _ha_area(value, ha_catalogue=None):
    from services import twin_ha
    if not isinstance(value, str):
        raise ValueError('ha_area must be text.')
    if not value:
        return ''
    areas = (ha_catalogue if ha_catalogue is not None else twin_ha.safe_catalogue()).get('areas', [])
    if not areas:
        return value
    resolved = twin_ha.resolve_area(value, areas)
    if resolved is None:
        raise ValueError('Pick an area from Home Assistant.')
    return resolved


def _set(kind, piece, building, field, value, ha_catalogue=None):
    if kind not in EDITABLE or field not in EDITABLE[kind]:
        raise ValueError(f'Cannot set {field} on a {kind}.')
    previous = deepcopy(piece) if kind == 'opening' else None
    if kind == 'opening' and field in ('unit_widths', 'unit_types', 'transom'):
        from services.twin_window_packages import validate
        candidate = {**piece, field: deepcopy(value)}
        validate(candidate)
        value = candidate[field]
    elif field in ('gambrel', 'cladding_split', 'shutters'):
        from services import twin_house_pieces as details
        if field == 'gambrel':
            details.gambrel({**piece, field: value})
        elif field == 'shutters':
            details.shutters({**piece, field: value})
        else:
            # An explicit null opts out; the marker removes an override so the
            # floor default applies again. Both use the ordinary set/history op.
            if kind == 'wall' and value == {'inherit': True}:
                if field not in piece:
                    raise ValueError('Nothing changed')
                piece.pop(field)
                _mark(piece)
                return
            if kind == 'wall' and not piece.get('exterior') and value is not None:
                raise ValueError('Lower cladding belongs to outside walls.')
            value = details.cladding(value)
            if kind == 'level':
                if piece.get('materials', {}).get(field) == value and (value is not None or field not in piece.get('materials', {})):
                    raise ValueError('Nothing changed')
                if value is None:
                    piece.get('materials', {}).pop(field, None)
                else:
                    piece.setdefault('materials', {})[field] = value
                _mark(piece)
                return
    elif field == 'ha_area':
        value = _ha_area(value, ha_catalogue)
    elif field == 'floor_offset_ft':
        from services.twin_floors import offset_error
        reason = offset_error(value)
        if reason:
            raise ValueError(reason)
    elif field == 'name':
        if not isinstance(value, str):
            raise ValueError(f'{field} must be text.')
    elif field == 'position':
        value = _point(value, field)
    elif field in ('exterior', 'flat_ceiling', 'porch_beam'):
        if field == 'porch_beam' and kind == 'room' and piece.get('kind') != 'porch':
            raise ValueError('Choose a porch for its Beam switch.')
        if type(value) is not bool:
            raise ValueError(f'{field} must be true or false.')
    elif field == 'gable_ends':
        from services.twin_model_roofs import gable_end_edit
        value = gable_end_edit(piece, building, value)
    elif field == 'ends':
        allowed = (f"{piece.get('ridge')}0", f"{piece.get('ridge')}1")
        if (piece['kind'] not in ('gable', 'hip') or not isinstance(value, dict)
                or any(end not in allowed or style not in ('gable', 'hip', 'clip')
                       for end, style in value.items())):
            raise ValueError('Roof ends must be gable, hip or clipped gable on the ridge ends.')
        for opening in building['openings']:
            if opening.get('section') == piece['id'] and 'gable' in opening:
                end = f"{piece['ridge']}{0 if opening['gable'] == 'front' else 1}"
                if value.get(end, piece['kind']) == 'hip':
                    raise ValueError('A window sits in that gable; move or delete it first.')
    elif field in ('kind', 'ridge', 'low_side'):
        choices = (_OPENING_KINDS if kind == 'opening' else
                   ('hip', 'gable', 'shed', 'flat') if field == 'kind' else
                   ('x', 'y') if field == 'ridge' else ('x0', 'x1', 'y0', 'y1'))
        if value not in choices:
            raise ValueError(f'Invalid {field}.')
    elif field == 'panels':
        from services.twin_objects import opening_panels
        value = opening_panels(piece, value)
    else:
        _number(value, field)
        if field in ('height', 'thickness', 'width', 'head', 'plate', 'ceiling'):
            _number(value, field, positive=True)
        elif field in ('at', 'sill', 'overhang'):
            _number(value, field, minimum=0, maximum=4 if field == 'overhang' else None)
        elif field == 'pitch':
            _number(value, field, minimum=0 if piece['kind'] == 'flat' else 1,
                    maximum=0 if piece['kind'] == 'flat' else 24)
        elif field == 'base':
            _number(value, field, minimum=-50, maximum=50)
        elif field == 'rotation':
            value %= 360
            value = 0 if value == 360 else value
    unchanged = (
        (field not in piece if value is True else piece.get(field) is False)
        if field in ('flat_ceiling', 'porch_beam') else piece.get(field, {} if field == 'gable_ends' else None) == value and field != 'ha_area'
    )
    if kind == 'wall' and piece.get('exterior') and field == 'cladding_split' and field not in piece and value is None:
        unchanged = False
    if unchanged:
        raise ValueError('Nothing changed')
    old_roof = deepcopy(piece) if kind == 'roof' and field == 'kind' else None
    if field in ('flat_ceiling', 'porch_beam') and value is True or field == 'gable_ends' and not value or field == 'gambrel' and value is None:
        piece.pop(field, None)
    else:
        piece[field] = deepcopy(value)
    if kind == 'roof':
        closed = {k:v for k,v in piece.get('ends', {}).items() if k.isdigit()}
        if field == 'ridge' and piece.get('ends'):
            piece['ends'] = {f'{value}{end[-1]}': style for end, style in piece['ends'].items() if not end.isdigit()}
        if field == 'pitch':
            piece['pitch_source'] = 'person'
            piece.pop('pitches', None)
        # A kind switch needs usable directions without an intermediate bad roof.
        if field == 'kind':
            if value in ('shed', 'flat') or (value == 'hip' and piece.get('ends')
                                           and all(end == 'gable' for end in piece['ends'].values())):
                piece.pop('ends', None)
            if value in ('hip', 'gable'):
                piece.setdefault('ridge', 'y')
            elif value == 'shed':
                piece.setdefault('low_side', 'x0')
            piece['pitch'] = 0 if value == 'flat' else max(1, piece['pitch'])
            # Kinds and individual ends use the same window-bearing gable rule.
            for opening in building['openings']:
                if opening.get('section') != piece['id'] or 'gable' not in opening:
                    continue
                end = f"{old_roof.get('ridge')}{0 if opening['gable'] == 'front' else 1}"
                if (old_roof.get('ends', {}).get(end, old_roof['kind']) in ('gable', 'clip')
                        and (value in ('shed', 'flat') or piece.get('ends', {}).get(end, value) == 'hip')):
                    raise ValueError('A window sits in that gable; move or delete it first.')
        if closed: piece['ends'] = {**piece.get('ends', {}), **closed}
        from services.twin_house_pieces import gambrel
        gambrel(piece)
        _choose_roof(building, piece)
    if kind == 'opening':
        if field == 'kind' and value == 'door' and 'panels' in piece:
            from services.twin_objects import opening_panels
            opening_panels(piece, piece['panels'])
        if field == 'kind' and value != 'window':
            for window_field in ('shutters', 'window_type', 'grille', 'grille_rows', 'grille_cols', 'unit_widths', 'unit_types', 'transom'):
                piece.pop(window_field, None)
        from services.twin_house_pieces import shutters
        shutters(piece)
        from services.twin_window_packages import reconcile
        reconcile(piece, previous, {field: value})
        _opening_valid(building, piece)
    elif kind == 'wall':
        for opening in building['openings']:
            if opening.get('wall') == piece['id']:
                _opening_valid(building, opening)
    _mark(piece)
    if kind == 'building' and field in ('position', 'rotation'):
        piece['position_from'] = 'person'
        twin_place.clear_lot_tie_shift(piece)


def _transform(piece, transform):
    def point(value):
        return _point(transform(value), 'Transformed point')

    for field in ('from', 'to', 'position'):
        if field in piece:
            piece[field] = point(piece[field])
    if isinstance(piece.get('at'), (list, tuple)):
        piece['at'] = point(piece['at'])
    for field in ('polygon', 'points', 'polyline'):
        if field in piece:
            piece[field] = [point(p) for p in piece[field]]
    if 'rect' in piece:
        x0, y0, x1, y1 = piece['rect']
        points = [point(p) for p in ((x0, y0), (x0, y1), (x1, y0), (x1, y1))]
        piece['rect'] = [min(p[0] for p in points), min(p[1] for p in points),
                         max(p[0] for p in points), max(p[1] for p in points)]


def _shift_gables(building, section, old_rect):
    axis = 0 if section['ridge'] == 'y' else 1
    field = 'y' if section['ridge'] == 'x' else 'x'
    delta = section['rect'][axis] - old_rect[axis]
    for opening in building['openings']:
        if 'gable' in opening and opening.get('section') == section['id'] and delta:
            opening[field] = _number(opening[field] + delta, f'Gable opening {field}')
            _mark(opening)


def _removed(before, after):
    identities = {(b['id'], kind, p['id']) for kind, p, b, _ in _entries(after) if 'id' in p}
    # Legacy fixtures and lights need not have ids. Match those by value so a
    # level deletion still records each one, including identical instances.
    unkeyed = [(b['id'], kind, p) for kind, p, b, _ in _entries(after) if 'id' not in p]
    removed = []
    for kind, piece, building, _ in _entries(before):
        if 'id' in piece:
            if (building['id'], kind, piece['id']) in identities:
                continue
        elif (building['id'], kind, piece) in unkeyed:
            unkeyed.remove((building['id'], kind, piece))
            continue
        removed.append((kind, piece, building))
    return removed


def _new_id(plan, building, kind):
    used = {p['id'] for k, p, b, _ in _entries(plan) if k == kind and b is building}
    n = 1
    while f'{kind}-{n}' in used:
        n += 1
    return f'{kind}-{n}'


def _wall_length(wall):
    length = math.dist(wall['from'], wall['to'])
    if not 0.5 <= length <= 1e4:
        raise ValueError('A wall must be between 0.5 and 10000 feet long.')


def _registration(value):
    if not isinstance(value, dict):
        raise ValueError('A registration must be an object.')
    return twin_register.make(_number(value.get('scale'), 'scale', positive=True),
                              _number(value.get('angle'), 'angle'),
                              _point(value.get('origin_px'), 'origin_px'),
                              _point(value.get('offset'), 'offset'))


def _register(plan, edit):
    source = _text(edit.get('source'), 'Source')
    page = edit.get('page')
    _number(page, 'Page', positive=True)
    if type(page) is not int or page < 1:
        raise ValueError('Page must be a positive integer.')
    level = _text(edit.get('level'), 'Level')
    if edit.get('from_reg') is None:
        raise ValueError('No registration on file for this sheet yet')
    old, new = _registration(edit.get('from_reg')), _registration(edit.get('reg'))
    if old == new:
        raise ValueError('Nothing changed')
    scale = _number(new['scale'] / old['scale'], 'Registration scale ratio', positive=True)

    def transform(point):
        return _point(twin_register.apply(new, twin_register.invert(old, point)),
                      'Registered point')

    selected = []
    for kind, piece, building, _ in _entries(plan):
        if edit.get('building') is not None and building.get('id') != edit['building']:
            continue
        src = piece.get('src') or {}
        piece_level = piece.get('level')
        if kind == 'opening' and 'wall' in piece:
            piece_level = _wall(building, piece)['level']
        elif kind == 'opening' and 'gable' in piece:
            section = next(s for s in building['roof']['sections'] if s['id'] == piece['section'])
            piece_level = section.get('level')
        if src.get('sheet') == source and src.get('page') == page and piece_level == level:
            selected.append((kind, piece, building))
    selected = [s for s in selected if s[0] != 'porch']
    # Capture centres before transforming walls; an opening may have different provenance.
    centres = {}
    moved_openings = set()
    for kind, piece, building in selected:
        if kind == 'opening' and 'wall' in piece:
            wall = _wall(building, piece)
            unit, _ = _wall_vector(wall)
            centre = [wall['from'][i] + unit[i] * piece['at'] for i in (0, 1)]
            centres[id(piece)] = transform(centre)
            if centres[id(piece)] != centre:
                moved_openings.add(id(piece))
    for kind, piece, building in selected:
        if kind != 'opening':
            original = deepcopy(piece)
            _transform(piece, transform)
            if kind == 'roof' and piece.get('ridge') in ('x', 'y'):
                _shift_gables(building, piece, original['rect'])
            if piece != original:
                _mark(piece)
    for kind, piece, building in selected:
        if kind == 'opening':
            original = deepcopy(piece)
            if 'wall' in piece:
                wall = _wall(building, piece)
                unit, _ = _wall_vector(wall)
                piece['at'] = _number(sum((centres[id(piece)][i] - wall['from'][i]) * unit[i]
                                         for i in (0, 1)), 'Opening at')
            piece['width'] = _number(piece['width'] * scale, 'Opening width', positive=True)
            from services.twin_window_packages import rescale
            rescale(piece, original['width'])
            _opening_valid(building, piece)
            if piece != original or id(piece) in moved_openings:
                _mark(piece)
    floor = next((l for b in plan['buildings'] if edit.get('building') in (None, b['id'])
                  for l in b['levels'] if l['id'] == level), {})
    return f'Lined up the drawing for {floor.get("name") or "the floor"}'


def _detail_summary(kind, piece, building, field, value):
    label = _label(kind, piece, building)
    if field == 'gambrel':
        label = label.removeprefix('the ')
        return (f"Gambrel added to {label} (break {value['break_ft']:g} ft, lower pitch {value['lower_pitch']:g})"
                if value else f'Gambrel removed from {label}')
    if field == 'cladding_split' and kind == 'level' and value is None:
        return f'{label.removeprefix("the ")} lower cladding default removed'
    return f'{_value_words(field, value)} on {label}'


def _value_words(field, value):
    if field == 'unit_widths':
        if value is None:
            return 'Equal units'
        mid = len(value) // 2
        sides = [v for i, v in enumerate(value) if i != mid]
        if len(value) >= 3 and len(value) % 2 and max(sides) - min(sides) <= .006 * (len(value) - 1) + .005:
            return f'Wide centre, {value[mid]:g} ft'
        return 'Custom unit widths'
    if field == 'unit_types':
        from services.twin_objects import SCHEMA
        if value and len(value) % 2 and value[len(value) // 2] and all(v is None for i, v in enumerate(value) if i != len(value) // 2):
            return SCHEMA['opening']['window_type']['labels'][value[len(value) // 2]] + ' centre'
        return 'Custom unit types' if value and any(value) else 'Same window types'
    if field == 'transom':
        return f"Transom {value['height_ft']:g} ft, {value['grille']}" if value else 'No transom'
    if field == 'cladding_split':
        if value == {'inherit': True}:
            return 'Lower cladding: floor default'
        if value is None:
            return 'No lower cladding'
        material = value['material'].get('name') or value['material'].get('id', 'material').replace('_', ' ').replace('-', ' ').capitalize()
        return f"Lower cladding: {material}, {value['height_ft']:g} ft"
    if field == 'gambrel':
        return (f"Gambrel on (break {value['break_ft']:g} ft, lower pitch {value['lower_pitch']:g})"
                if value else 'Gambrel off')
    if field == 'shutters':
        from services.twin_objects import SCHEMA
        return f"{SCHEMA['shutter_styles'][value['style']]} shutters" if value else 'No shutters'
    if field in ('ends', 'gable_ends'):
        sides = {'x0': 'left', 'x1': 'right', 'y0': 'front', 'y1': 'back'}
        styles = {'gable': 'gable', 'hip': 'hip', 'clip': 'clipped gable', 'closed': 'closed', 'pent': 'closed with roof across', 'open': 'open'}
        return ', '.join(f'{sides[end]} {styles[style]}' for end, style in value.items()) or 'the roof defaults'
    if field == 'ridge':
        return {'x': 'left to right', 'y': 'front to back'}.get(value, value)
    if field == 'low_side':
        return {'x0': 'left', 'x1': 'right', 'y0': 'front', 'y1': 'back'}.get(value, value)
    if field == 'kind':
        return {'slider': 'sliding door', 'bifold': 'folding door', 'passage': 'open passage',
                'garage': 'garage door', 'shed': 'one slope'}.get(value, value)
    if field == 'rotation':
        return f'{value:g}°'
    if field == 'pitch':
        return f'{value:g} in 12'
    if field == 'position':
        return ', '.join(twin_register.feet_inches(v) for v in value)
    if type(value) is bool:
        return 'yes' if value else 'no'
    if field in ('panels',):
        return str(value)
    if type(value) in (int, float):
        return twin_register.feet_inches(value)
    return value


def _choose_roof(building, piece):
    block = choice_block(piece)
    if (not block
            or not (piece.get('src', {}).get('step') == 'roof_blocks'
                    or piece.get('src', {}).get('person'))):
        return False
    roof = building['roof']
    choice = {k: deepcopy(piece[k]) for k in
              ('kind', 'ridge', 'ends', 'pitch', 'plate', 'overhang', 'low_side', *CHOICE_FIELDS) if k in piece}
    choice.update(rect=deepcopy(block), src={'person': True})
    def same_rect(rect):
        return bool(rect and len(rect) == 4
                    and max(abs(a - b) for a, b in zip(rect, block)) <= 1)
    roof['choices'] = [c for c in twin_plan._roof_entries(roof, 'choices') if not same_rect(c['rect'])] + [choice]
    roof['flags'] = [f for f in twin_plan._roof_entries(roof, 'flags') if not same_rect(f['block_rect'])]
    return True


def _apply_legacy(plan, edit, ha_catalogue=None):
    """Return an edited, normalized copy and plain summary; never write storage."""
    if not isinstance(edit, dict):
        raise ValueError('An edit must be an object.')
    result, _ = twin_plan.normalize(plan)
    before = deepcopy(result)
    added = None
    op, scope = edit.get('op'), edit.get('building')
    if scope is not None:
        _find(result, scope, kind='building')
    if op == 'registration':
        summary = _register(result, edit)
    elif op == 'accept':
        ids = edit.get('pieces')
        if not isinstance(ids, list) or not ids:
            raise ValueError('Accept needs a list of piece ids.')
        for pid in ids:
            kind, piece, building, _ = _find(result, pid, scope)
            if kind == 'porch':
                raise ValueError('Cannot accept a room-less porch.')
            if kind == 'roof':
                _choose_roof(building, piece)
            if kind == 'opening':
                reason = twin_plan._opening_error(piece, {w['id']: w for w in building['walls']},
                                                  {s['id']: s for s in building['roof']['sections']})
                if reason:
                    noun = {'window': 'window', 'door': 'door', 'slider': 'sliding door',
                            'garage_door': 'garage door', 'passage': 'passage'}.get(piece.get('kind'), 'opening')
                    detail = {
                        'outside the wall span': 'does not fit on its wall. Move it onto the wall or delete it.',
                        'head is above the wall height': 'is taller than its wall. Lower its top or delete it.',
                        'outside the roof gable span': 'does not fit on its gable. Move it onto the gable or delete it.',
                    }.get(reason, 'could not be accepted. Adjust it or delete it.')
                    raise ValueError(f'This {noun} {detail}')
            if piece.get('state', 'settled') != 'settled':
                piece['state'] = 'settled'
                _mark(piece)
        summary = f'Accepted {len(ids)} piece' + ('' if len(ids) == 1 else 's')
    elif op == 'add_wall':
        _, level, building, _ = _find(result, edit.get('level'), scope, 'level')
        start, end = _point(edit.get('from'), 'from'), _point(edit.get('to'), 'to')
        _wall_length({'from': start, 'to': end})
        added = ('wall', _new_id(result, building, 'wall'), building['id'])
        building['walls'].append({'id': added[1], 'level': level['id'], 'from': start, 'to': end,
                                  'height': level['ceiling'], 'thickness': 0.33,
                                  'exterior': False, 'state': 'settled', 'src': {'person': True}})
        if len(building['walls']) > twin_plan.CAPS['walls']:
            raise ValueError('The building has too many walls.')
        summary = f'Added a wall on {_floor_name(level, building)}'
    elif op == 'add_opening':
        _, wall, building, _ = _find(result, edit.get('wall'), scope, 'wall')
        _wall_length(wall)
        kind = edit.get('kind')
        if kind not in _OPENING_KINDS:
            raise ValueError('Invalid opening kind.')
        default_width = min(4 if kind == 'window' else 3, math.dist(wall['from'], wall['to']))
        added = ('opening', _new_id(result, building, 'opening'), building['id'])
        piece = {'id': added[1], 'wall': wall['id'], 'kind': kind,
                 'at': _number(edit.get('at'), 'at', minimum=0),
                 'width': _number(edit.get('width', default_width), 'width', positive=True),
                 'sill': min(2, wall['height'] / 3) if kind == 'window' else 0,
                 'head': min(7, wall['height']), 'state': 'settled', 'src': {'person': True}}
        name = {'slider': 'sliding door', 'bifold': 'folding door', 'garage': 'garage door', 'passage': 'passage'}.get(kind, kind)
        if twin_plan._opening_error(piece, {w['id']: w for w in building['walls']}, {}) == 'outside the wall span':
            raise ValueError(f'The {name} does not fit on that wall there. Pick a longer stretch of wall.')
        _opening_valid(building, piece)
        building['openings'].append(piece)
        if len(building['openings']) > twin_plan.CAPS['openings']:
            raise ValueError('The building has too many openings.')
        summary = f'Added a {name} to {_label("wall", wall, building)}'
    elif op in ('set', 'move', 'rotate', 'delete'):
        pid = scope if op == 'rotate' else edit.get('piece')
        kind, piece, building, owner = _find(result, pid, scope,
                                             'building' if op == 'rotate' else None)
        label = _label(kind, piece, building)
        if op == 'set':
            field = edit.get('field')
            removed_shutters = kind == 'opening' and field == 'kind' and edit.get('value') != 'window' and bool(piece.get('shutters'))
            _set(kind, piece, building, field, edit.get('value'), ha_catalogue)
            field_label = FIELD_LABELS.get(field, field.capitalize()).lower()
            value = piece.get(field, True) if field in ('flat_ceiling', 'porch_beam') else piece.get(field, {}) if field == 'gable_ends' else piece.get('materials', {}).get(field) if field == 'cladding_split' and kind == 'level' else piece.get(field)
            if field == 'cladding_split' and kind == 'wall' and field not in piece:
                value = {'inherit': True}
            summary = (_detail_summary(kind, piece, building, field, value) if field in ('gambrel', 'cladding_split', 'shutters', 'unit_widths', 'unit_types', 'transom')
                       else f'Set {label}\'s {field_label} to {_value_words(field, value)}')
            if removed_shutters:
                summary += ' (shutters removed)'
        elif op == 'rotate':
            about = _point(edit['about'], 'about') if 'about' in edit else None
            fixed = twin_register.to_world(building, about) if about is not None else None
            _set(kind, piece, building, 'rotation', edit.get('to'))
            if about is not None:
                turned = twin_register.to_world(building, about)
                piece['position'] = _point([piece['position'][i] + fixed[i] - turned[i]
                                             for i in (0, 1)], 'position')
            summary = f'Turned {label} to {piece["rotation"]:g}°'
        elif op == 'delete':
            owner.remove(piece)
            summary = f'Removed {label}'
        else:
            dx, dy = _point(edit.get('by'), 'by')
            original = deepcopy(piece)
            if kind == 'opening':
                wall = _wall(building, piece)
                unit, length = _wall_vector(wall)
                at = max(piece['width'] / 2, min(length - piece['width'] / 2,
                         piece['at'] + dx * unit[0] + dy * unit[1]))
                dx, dy = [(at - piece['at']) * v for v in unit]
                piece['at'] = at
            elif kind in ('wall', 'room', 'roof', 'building', 'stair', 'fixture', 'light'):
                old_rect = deepcopy(piece.get('rect'))
                _transform(piece, lambda p: [p[0] + dx, p[1] + dy])
                if kind == 'roof' and piece.get('ridge') in ('x', 'y'):
                    _shift_gables(building, piece, old_rect)
            else:
                raise ValueError(f'Cannot move a {kind}.')
            if piece == original:
                raise ValueError('Nothing changed')
            _mark(piece)
            if kind == 'building':
                piece['position_from'] = 'person'
                twin_place.clear_lot_tie_shift(piece)
            direction = ('toward the rear' if dy >= 0 else 'toward the front') if abs(dy) >= abs(dx) else (
                'to the right' if dx >= 0 else 'to the left')
            summary = f'Moved {label} {twin_register.feet_inches(math.hypot(dx, dy))} {direction}'
    else:
        raise ValueError(f'Unknown edit operation {op}.')
    normalized, _ = twin_plan.normalize(result)
    # Edits must never silently discard a piece as a side effect of bad input.
    if op not in ('delete', 'add_wall', 'add_opening') and twin_plan.diff_paths(result, normalized):
        raise ValueError('The edit would create invalid geometry or dimensions.')
    if added is not None:
        added_kind, added_id, added_building = added
        if not any(k == added_kind and p['id'] == added_id and b['id'] == added_building
                   for k, p, b, _ in _entries(normalized)):
            raise ValueError('The added piece did not survive normalization.')
    if not twin_plan.diff_paths(before, normalized):
        raise ValueError('Nothing changed')
    if op == 'delete':
        counts = {}
        for removed_kind, removed_piece, removed_building in _removed(before, normalized):
            if (removed_kind, removed_piece.get('id'), removed_building['id']) == (kind, piece['id'], building['id']):
                continue
            counts[removed_kind] = counts.get(removed_kind, 0) + 1
        if counts:
            summary += ' and ' + ', '.join(
                f'{count} {name}' + ('' if count == 1 else 's') for name, count in counts.items())
            summary += ' on it' if kind in ('wall', 'roof') else ' in it'
    # Compare buildings after the edit, rather than relying on optional scope:
    # accept and registration may edit more than one building, and a deletion
    # may have removed the very piece used to find the owning building.
    originals = {b['id']: b for b in before['buildings']}
    for edited_building in normalized['buildings']:
        if edited_building != originals.get(edited_building['id']):
            twin_joints.snap(edited_building)
    return normalized, summary


@_edit_timed('apply')
def apply_model(model, edit, validated=None, ha_catalogue=None, *, _normalized=None, _batch_inplace=False, _column_changes=None, _bed_notes=None, _bath_replaced=None):
    """Translate the old editor vocabulary at the connected-model boundary."""
    from services import twin_model_ops as ops, twin_model_bridge as bridge
    from services import twin_model_hosts as hosts, twin_model_roofs as roofs, twin_model, twin_objects

    if not isinstance(edit, dict):
        raise ValueError('An edit must be an object.')
    op = edit.get('op')
    if op == 'batch':
        return ops.apply_batch(model, edit, ha_catalogue=ha_catalogue,
                               _normalized=_normalized, apply_member=apply_model, _column_changes=_column_changes, _bed_notes=_bed_notes)
    if (op == 'set' and edit.get('field') == 'ha_area' or op == 'place_device'
            or edit.get('list') == 'yard_rooms' and 'ha_area' in edit) and ha_catalogue is None:
        from services import twin_ha
        ha_catalogue = twin_ha.safe_catalogue()
    if op == 'delete' and 'piece' in edit:
        anchors = [(b, a) for b in model['buildings'] for a in b.get('anchors', [])
                   if a['id'] == edit['piece'] and (not edit.get('building') or b['id'] == edit['building'])]
        if len(anchors) == 1:
            return ops.apply(model, {**edit, 'building': anchors[0][0]['id'], 'id': edit['piece']}, _normalized=_normalized, _batch_inplace=_batch_inplace, _bath_replaced=_bath_replaced)
    # A flag_ok set names a building's check, not a piece, so it carries no id.
    if (op in ops.MORE_OPS and (op not in ('set', 'add_opening') or 'id' in edit
                                or op == 'set' and edit.get('field') == 'flag_ok'
                                or op == 'add_opening' and ('panels' in edit or any(field in edit for field in twin_objects.SCHEMA['opening'])))
            or op in ('move_joint', 'move_joints', 'move_wall', 'move_room', 'split_wall', 'draw_room', 'split_room')
            or op == 'delete' and 'id' in edit):
        return ops.apply(model, edit, ha_catalogue=ha_catalogue, _normalized=_normalized, _batch_inplace=_batch_inplace, _bed_notes=_bed_notes, _bath_replaced=_bath_replaced)

    flat = bridge.flatten(model)
    checked = deepcopy(edit)
    legacy, summary = validated[:2] if validated is not None else _apply_legacy(flat, checked, ha_catalogue)
    comparison = validated[2] if validated is not None else flat
    scope = edit.get('building')
    if op in ('move', 'set', 'delete', 'rotate', 'add_wall', 'add_opening'):
        pid = (scope if op == 'rotate' else edit.get('level') if op == 'add_wall'
               else edit.get('wall') if op == 'add_opening' else edit.get('piece'))
        kind, piece, flat_building, _ = _find(flat, pid, scope)
        bid = flat_building['id']
        translated = {**checked, 'building': bid, 'id': pid}
        if op == 'add_opening':
            # pid is the legacy host wall, not the new opening's identity.
            # Explicit create ids already take the direct op path above.
            translated.pop('id', None)
        if op == 'move' and kind in ('wall', 'room', 'building', 'opening'):
            by = _point(edit.get('by'), 'by')
            if kind == 'building':
                translated.update(op='move_building', to=[piece['position'][i] + by[i] for i in (0, 1)])
            elif kind == 'opening':
                _, moved, _, _ = _find(legacy, pid, bid)
                translated.update(op='move_hosted', at=moved['at'])
            else:
                translated.update(op='move_' + kind)
                translated[kind] = pid
            result, _ = ops.apply(model, translated, _normalized=_normalized, _batch_inplace=_batch_inplace, _bath_replaced=_bath_replaced)
            return result, summary
        if op == 'rotate':
            translated.update(op='rotate_building', rotation=edit.get('to'))
            if 'about' in edit:
                translated['about'] = twin_register.to_world(flat_building, edit['about'])
            result, _ = ops.apply(model, translated, _normalized=_normalized, _batch_inplace=_batch_inplace, _bath_replaced=_bath_replaced)
            return result, summary
        if op in ('add_wall', 'add_opening') or op == 'set' and (kind != 'roof' or edit.get('field') == 'gambrel'):
            result, _ = ops.apply(model, translated, ha_catalogue=ha_catalogue, _normalized=_normalized, _batch_inplace=_batch_inplace, _bath_replaced=_bath_replaced)
            return result, summary
        if op == 'delete' and kind == 'run':
            result, _ = ops.apply(model, dict(op='delete_run', building=bid, run=pid),
                                  _normalized=_normalized, _batch_inplace=_batch_inplace, _bath_replaced=_bath_replaced)
            return result, summary
        if op == 'delete' and kind == 'room_fireplace':
            result, _ = ops.apply(model, dict(op='delete_fireplace', building=bid, fireplace=pid),
                                  _normalized=_normalized, _batch_inplace=_batch_inplace, _bath_replaced=_bath_replaced)
            return result, summary
        if op == 'delete' and kind in ('wall', 'room', 'opening', 'roof', 'porch'):
            # The legacy delete explicitly removes its dependants. New model
            # deletes retain lost hosts as ghosts, preserving the new UI's path.
            result, words = ops.apply(model, translated, _normalized=_normalized, _batch_inplace=_batch_inplace, _bath_replaced=_bath_replaced)
            if kind == 'porch' or (kind == 'roof' and words.startswith('Deleted the roof and its solar zones.')):
                summary = words
            building = next(b for b in result['buildings'] if b['id'] == bid)
            removed = {p['id'] for _, p, b in _removed(flat, legacy) if b['id'] == bid}
            for anchor in building.get('anchors', []):
                if anchor['id'] in removed:
                    ops.release_anchor_device(building, anchor, hosts.snapshot(building))
            for name in ('openings', 'anchors', 'items', 'dormers', 'stairs'):
                building[name] = [p for p in building.get(name, []) if p['id'] not in removed]
            building['flags'] = [f for f in building['flags'] if not isinstance(f.get('piece'), str)
                                 or f['piece'] not in removed]
            return result, summary

    # Registration and legacy section operations already have validated geometry.
    # Apply only their changed pieces; never re-read over person-owned geometry.
    result = model if _batch_inplace else deepcopy(model)
    rebuilt, _ = bridge.assemble(legacy)
    remaining_buildings = {b['id'] for b in legacy['buildings']}
    result['buildings'] = [b for b in result['buildings'] if b['id'] in remaining_buildings]
    for building in result['buildings']:
        prior = deepcopy(building) if _batch_inplace else next(b for b in model['buildings'] if b['id'] == building['id'])
        old_flat = next(b for b in comparison['buildings'] if b['id'] == building['id'])
        new_flat = next(b for b in legacy['buildings'] if b['id'] == building['id'])
        fresh = next(b for b in rebuilt['buildings'] if b['id'] == building['id'])
        before = hosts.snapshot(building)
        placed_hosts = []
        if op == 'delete':
            removed = {p['id'] for _, p, b in _removed(comparison, legacy)
                       if b['id'] == building['id'] and 'id' in p}
            for anchor in building.get('anchors', []):
                if anchor['id'] in removed:
                    ops.release_anchor_device(building, anchor, before)
            for name in ('walls', 'rooms', 'roofs', 'dormers', 'openings', 'anchors', 'items', 'levels', 'stairs'):
                building[name] = [p for p in building.get(name, []) if p['id'] not in removed]
        remaining_flags = new_flat['roof'].get('flags', [])
        building['flags'] = [f for f in building['flags'] if 'block_rect' not in f
                             or any(g.get('block_rect') == f['block_rect'] for g in remaining_flags)]
        changed_roofs = {p['id'] for p in new_flat['roof']['sections']
                         if p != next((q for q in old_flat['roof']['sections'] if q['id'] == p['id']), None)}
        for name in ('roofs', 'dormers'):
            for piece in building.get(name, []):
                if piece['id'] not in changed_roofs:
                    continue
                replacement = next((p for p in fresh[name] if p['id'] == piece['id']), None)
                if replacement is not None:
                    if name == 'roofs':
                        carry_fields(piece, replacement)
                        for target_index, source_index in edge_pairs(piece, replacement):
                            edge, old_edge = replacement['edges'][target_index], piece['edges'][source_index]
                            a, b = roofs._segments(replacement['area'])[target_index]
                            c, d = roofs._segments(piece['area'])[source_index]
                            axis = 0 if abs(a[0] - b[0]) < 1e-9 else 1
                            if 'wall' in old_edge:
                                edge.update(wall=old_edge['wall'],
                                            wall_offset=old_edge.get('wall_offset', 0) + a[axis] - c[axis])
                                if 'wall_along_offset' in old_edge:
                                    edge['wall_along_offset'] = old_edge['wall_along_offset'] + a[1-axis] - c[1-axis]
                    piece.clear()
                    piece.update(deepcopy(replacement))
                    _mark(piece)
        for name, source_name in (('openings', 'openings'), ('rooms', 'rooms'), ('levels', 'levels'),
                                   ('anchors', 'lights'), ('items', 'fixtures'), ('stairs', 'stairs')):
            old = {p.get('id', i): p for i, p in enumerate(old_flat.get(source_name, []))}
            changed = {p.get('id', i) for i, p in enumerate(new_flat.get(source_name, []))
                       if p != old.get(p.get('id', i))}
            for index, piece in enumerate(building.get(name, [])):
                if piece['id'] in changed or index in changed:
                    replacement = next((p for p in fresh.get(name, []) if p['id'] == piece['id']), None)
                    if replacement is not None:
                        if name in ('openings', 'anchors', 'items'):
                            placed_hosts.append((piece, replacement))
                        else:
                            piece.update(deepcopy(replacement))
                            _mark(piece)
        if op == 'registration':
            points = {j['id']: j for j in building['joints']}
            old_walls = {w['id']: w for w in old_flat['walls']}
            for wall in new_flat['walls']:
                if wall != old_walls.get(wall['id']):
                    connected = next((w for w in building['walls'] if w['id'] == wall['id']), None)
                    if connected:
                        for jid, key in zip(connected['joints'], ('from', 'to')):
                            points[jid]['at'] = deepcopy(wall[key])
                        _mark(connected)
        notes = twin_model.derive(building)
        notes.extend(hosts.follow(building, before))
        # Explicitly registered hosts already use the new sheet coordinates;
        # following their old surface as well would apply its scale twice.
        for piece, replacement in placed_hosts:
            piece.update(deepcopy(replacement))
            _mark(piece)
        if op == 'accept':
            for pid in edit['pieces']:
                if scope is not None and scope != building['id']:
                    continue
                try:
                    kind, piece = ops._piece(building, pid)
                except ops.Refused:
                    continue
                if kind == 'opening':
                    hosts.rehost(building, pid, hosts._host(piece, True))
                piece['state'] = 'settled'
                _mark(piece)
        ops._follow_dormers(building, before)
        ops._follow_roof_points(building, prior)
        ops._follow_roof_extensions(building, prior)
        ops.solar_clear(building, prior)
    from services import twin_fixtures
    if not _batch_inplace:
        twin_fixtures.follow_host_moves(model, result)
    return result, summary


def _legacy_flat(model, original):
    """Project migration-only splits back into an older flat caller's wall ids."""
    from services import twin_model_bridge as bridge
    flat = bridge.flatten(model)
    for building in flat['buildings']:
        source = next(b for b in original['buildings'] if b['id'] == building['id'])
        if 'joints' in source:
            continue
        old_ids = {w['id'] for w in source['walls']}
        hidden = {w['id'] for w in building['walls'] if w.get('kind') == 'separator'
                  and w.get('src', {}).get('step') == 'migration' and w['id'] not in old_ids}
        building['walls'] = [w for w in building['walls'] if w['id'] not in hidden]
        for old in source['walls']:
            parts = [w for w in building['walls'] if w['id'] == old['id']
                     or w['id'] not in old_ids and w['id'].startswith(old['id'] + '~')]
            if len(parts) < 2:
                continue
            unit, _ = _wall_vector(old)
            parts.sort(key=lambda w: sum((w['from'][i] - old['from'][i]) * unit[i] for i in (0, 1)))
            a, b = parts[0]['from'], parts[-1]['to']
            length = math.dist(a, b)
            if length == 0 or any(abs((p[0] - a[0]) * (b[1] - a[1]) -
                                     (p[1] - a[1]) * (b[0] - a[0])) > 1e-6
                                  for part in parts for p in (part['from'], part['to'])):
                continue
            merged = deepcopy(parts[0])
            merged.update(id=old['id'], **{'from': a, 'to': b})
            for key in ('joints', 'footprint'):
                merged.pop(key, None)
            if any(p.get('src', {}).get('person') for p in parts):
                _mark(merged)
            by_id = {p['id']: p for p in parts}
            for opening in building['openings']:
                part = by_id.get(opening.get('wall'))
                if part is not None:
                    direction, _ = _wall_vector(part)
                    point = [part['from'][i] + direction[i] * opening['at'] for i in (0, 1)]
                    opening.update(wall=old['id'], at=sum((point[i] - a[i]) * (b[i] - a[i])
                                                        for i in (0, 1)) / length)
            building['walls'] = [w for w in building['walls'] if w['id'] not in by_id] + [merged]
        source_walls = {w['id']: w for w in source['walls']}
        order = {w['id']: i for i, w in enumerate(source['walls'])}
        for wall in building['walls']:
            old = source_walls.get(wall['id'], {})
            for key in ('joints', 'footprint', 'kind'):
                if key not in old:
                    wall.pop(key, None)
        building['walls'].sort(key=lambda w: order.get(w['id'], len(order)))
        # This projection is for callers that still own flat geometry. Model
        # saves retain the full joint graph and separator flags.
        building.pop('joints', None)
    return flat


def apply(plan, edit):
    """Edit through the model, returning the caller's schema and plain words."""
    from services import twin_model_bridge as bridge, twin_model
    if not isinstance(edit, dict):
        raise ValueError('An edit must be an object.')
    if plan.get('schema') == twin_model.SCHEMA:
        return apply_model(plan, edit)
    legacy = None
    if edit.get('op') in ('move', 'rotate', 'registration', 'accept', 'add_wall', 'add_opening') or (
            edit.get('op') in ('set', 'delete') and 'piece' in edit):
        checked = deepcopy(edit)
        legacy = (*_apply_legacy(plan, checked), plan)
    model, _ = bridge.assemble(plan)
    result, summary = apply_model(model, edit, validated=legacy)
    flat = _legacy_flat(result, plan)
    # Old callers still display the legacy roof-choice cards. Choices here are
    # a compatibility projection; the model keeps ownership on the roof itself.
    if (edit.get('op') == 'set' and 'piece' in edit) or edit.get('op') == 'accept':
        legacy, _ = _apply_legacy(plan, edit)
        for building in flat['buildings']:
            old = next(b for b in legacy['buildings'] if b['id'] == building['id'])
            if 'choices' in old['roof']:
                building['roof']['choices'] = deepcopy(old['roof']['choices'])
    return flat, summary


def _beside_live_wall(piece, building):
    from services import twin_build

    length = math.dist(piece['from'], piece['to'])
    spans = (twin_build._wall_span_on_trace(piece, w, twin_build._WALL_TOLERANCE, length)
             for w in building['walls'] if w.get('state') != 'ghost' and w.get('kind') != 'separator'
             and twin_build._same_wall_type(w, piece))
    return any(span is not None and span[1] - span[0] >= twin_build._WALL_TOLERANCE for span in spans)


def _tombstone(kind, piece, building):
    geometry = {k: deepcopy(piece[k]) for k in
                ('from', 'to', 'polygon', 'rect', 'position', 'at', 'points', 'polyline') if k in piece}
    level = piece['id'] if kind == 'level' else piece.get('level')
    if kind == 'opening':
        if 'wall' in piece:
            wall = _wall(building, piece)
            unit, _ = _wall_vector(wall)
            geometry = {key: [wall['from'][i] + unit[i] * distance for i in (0, 1)]
                        for key, distance in (('from', piece['at'] - piece['width'] / 2),
                                              ('to', piece['at'] + piece['width'] / 2))}
            level = wall['level']
        else:
            section = next(s for s in building['roof']['sections'] if s['id'] == piece['section'])
            axis = 0 if section['ridge'] == 'y' else 1
            field = 'y' if section['ridge'] == 'x' else 'x'
            edge = section['rect'][(1 - axis) + (0 if piece['gable'] == 'front' else 2)]
            geometry = {key: ([distance, edge] if axis == 0 else [edge, distance])
                        for key, distance in (('from', piece[field] - piece['width'] / 2),
                                              ('to', piece[field] + piece['width'] / 2))}
            level = section.get('level')
    record = {'kind': kind, 'level': level, 'geometry': geometry,
              'building': building['id'],
              'read_geometry': deepcopy(piece.get('read_geometry') or geometry),
              'src': deepcopy(piece.get('src') or {})}
    if kind == 'roof' and valley_extended(piece, piece['rect']):
        record['read_geometry'] = {'rect': deepcopy(piece['block'])}
    if kind == 'opening':
        record['opening_kind'] = piece.get('kind')
    if (kind == 'wall' and piece.get('state') == 'ghost'
            and record['src'].get('step', '').startswith('draft_rooms') and _beside_live_wall(piece, building)):
        # A room read that was refused, not the wall that stands there.
        record['refused_read'] = True
    elif kind == 'wall':
        base, suffix, _ = piece['id'].partition('~')
        if suffix or any(w['level'] == level and w['id'].startswith(base + '~') for w in building['walls']):
            record.update(wall_run=base, read_geometry=twin_joints.read_wall_part(piece))
    return record


# Caches the model derives from walls and joints (a person never edits them),
# and provenance marks (who owns a piece is not a reader's error).
_DERIVED_PATH = re.compile(r'(^|\.)(rooms\[[^\]]+\]\.(polygon|joints)|porches\[[^\]]+\]\.polygon|porches_detail|joints|walls\[[^\]]+\]\.footprint|src)(\[|\.|$)')


def _derived_path(path):
    return bool(_DERIVED_PATH.search(path))


def save(edit, actor_id, reason='', generation=None):
    """Edit the latest round, preserving provenance, history and P0 fix kinds."""
    from services import twin_store

    if not isinstance(reason, str):
        raise ValueError('The reason must be text.')
    if not isinstance(edit, dict):
        raise ValueError('An edit must be an object.')
    edit = deepcopy(edit)
    members = edit.get('ops') if edit.get('op') == 'batch' else [edit]
    members = members if isinstance(members, list) else []
    ha_catalogue = None
    if any(isinstance(member, dict) and (
            member.get('op') == 'set' and member.get('field') == 'ha_area'
            or member.get('op') == 'place_device'
            or member.get('op') in ('add_anchor', 'add_equipment') and member.get('device')
            or member.get('list') == 'yard_rooms' and 'ha_area' in member) for member in members):
        from services import twin_ha
        ha_catalogue = twin_ha.safe_catalogue()
    # Same lock order as update_current/start_over. Keep the snapshot, new round,
    # fixes and ancillary metadata together against other readers and writers.
    with twin_store.LIFECYCLE, twin_store._LOCK:
        from services import twin_model, twin_model_bridge, twin_model_ops
        from services.twin_street_houses import workspace, workspace_ready, RESET_MESSAGE
        # A workspace edit must say which house it was made for.
        if workspace.get() and (generation is None or not workspace_ready(workspace.get())):
            raise twin_store.StaleGeneration(RESET_MESSAGE)
        if generation is not None:
            if type(generation) is not int:
                raise ValueError('The generation must be a whole number.')
            if generation != twin_store._state()['generation']:
                raise twin_store.StaleGeneration(
                    RESET_MESSAGE if workspace.get()
                    else 'The house was started over. Discard this result.')
        current = twin_store.current_model()
        if current is None:
            raise ValueError('Build a house before editing it.')
        before = twin_store.current(model=current)
        for index, member in enumerate(members):
            if isinstance(member, dict) and member.get('op') == 'registration':
                try:
                    member['from_reg'] = twin_store.registration(member.get('source'), member.get('page'), member.get('level'))
                    if member['from_reg'] is None:
                        raise ValueError('No registration on file for this sheet yet')
                    member['reg'] = _registration(member.get('reg'))
                    twin_store._source_page(twin_store._state(), member.get('source'), member.get('page'))
                except ValueError as exc:
                    if edit.get('op') == 'batch':
                        raise twin_model_ops.BatchRefused(index, member, exc) from exc
                    raise
        # A model update_model just published is already normalized: skip the second pass.
        preserve_polygons = twin_model_ops.normalization_preserves_room_polygons(edit)
        building_ids = twin_model_ops.normalization_buildings(edit, current)
        normalized = ((deepcopy(current), []) if twin_store.current_is_normalized()
                      else twin_model.normalize(current, preserve_room_polygons=preserve_polygons, building_ids=building_ids))
        column_changes = []
        bed_notes = []
        model, summary = apply_model(current, edit, ha_catalogue=ha_catalogue, _normalized=normalized, _column_changes=column_changes, _bed_notes=bed_notes)
        if model == current and (edit.get('op') == 'set_roof_support' or twin_model_ops.roof_support_noop(current, edit)
                                 or edit.get('op') in ('pin_mower_gps', 'pin_cleaner_map') and edit.get('auto') is True):
            round_id = twin_store._state()['current']
            return {'round': round_id, 'lighting': twin_store.round_lighting(round_id), 'summary': summary,
                    'model': current, 'normalized': twin_store.current_is_normalized()}
        after = twin_model_bridge.flatten(model)
        # The fix log compares against the house as every op sees it (normalized),
        # so a pass's own re-derive is never logged as the person's fix.
        # Usually the stored model is already normalized, so its flat view is `before`; a
        # copy, because _apply_legacy below may work on `before`.
        logged_before = (deepcopy(before) if normalized[0] == current
                         else twin_model_bridge.flatten(normalized[0]))
        place_row = None
        for index, member in enumerate(members):
            if not isinstance(member, dict) or member.get('op') != 'set' or member.get('field') != 'name':
                continue
            # A later selected deletion can remove a renamed room or piece.
            # Only building names have registry metadata to publish; identify
            # that kind on the same original used by batch preflight.
            kind, piece, building, _ = _find(before if edit.get('op') == 'batch' else after,
                                            member.get('piece', member.get('id')), member.get('building'))
            if kind == 'building':
                if edit.get('op') == 'batch':
                    try:
                        # Check this member's own value against the original
                        # registry, even when a later rename overwrites it.
                        twin_store._update_place_building(twin_store._state(), building['id'], {'name': member.get('value')})
                        kind, piece, building, _ = _find(after, member.get('piece', member.get('id')), member.get('building'))
                    except ValueError as exc:
                        raise twin_model_ops.BatchRefused(index, member, exc) from exc
                # Validate the registry name before publishing, and carry the
                # private snapshot into this same edit's metadata save.
                if place_row is None:
                    place_row = twin_store._state()
                try:
                    record = twin_store._update_place_building(place_row, building['id'], {'name': piece['name']})
                except ValueError as exc:
                    if edit.get('op') == 'batch':
                        raise twin_model_ops.BatchRefused(index, member, exc) from exc
                    raise
                piece['name'] = record['name']
                old_name = next(b['name'] for b in before['buildings'] if b['id'] == building['id'])
                if len(members) == 1:
                    summary = f'Renamed {old_name} to {piece["name"]}'
        deletion_after = (_apply_legacy(before, edit)[0]
                          if edit.get('op') == 'delete' and 'piece' in edit else after)
        tombstones = ([_tombstone(*entry) for entry in _removed(before, deletion_after)]
                      if any(isinstance(member, dict) and member.get('op') == 'delete' for member in members) else [])
        changes = [{'path': path, 'kind': twin_store._fix_kind(path),
                    'before': twin_store._leaf(logged_before, path), 'after': twin_store._leaf(after, path),
                    'reason': reason.strip() or summary, 'actor_id': actor_id}
                   for path in twin_plan.diff_paths(logged_before, after)
                   if twin_store._fix_kind(path) is not None and not _derived_path(path)]
        # Following is derived. Batch column edits were observed inside the
        # successful compose; never replay an edit just to describe its log.
        if any(m.get('op') in twin_model_ops.twin_porch_posts.FOLLOW_OPS for m in members) or column_changes:
            changes = [c for c in changes if '.columns[' not in c['path']]
            for prior, current_flat in column_changes:
                for path in twin_plan.diff_paths(prior,current_flat):
                    if '.columns[' not in path or _derived_path(path):
                        continue
                    old_value, new_value = twin_store._leaf(prior,path), twin_store._leaf(current_flat,path)
                    if isinstance(old_value,dict) and isinstance(old_value.get('id'),str):
                        # Minted metadata did not exist on the person's old
                        # column. Keep the before value faithful to that round.
                        raw = twin_store._leaf(logged_before,path)
                        if raw is None:
                            old_value = {k:v for k,v in old_value.items() if k != 'id'}
                    changes.append({'path':path,'kind':twin_store._fix_kind(path),
                                    'before':old_value,'after':new_value,
                                    'reason':reason.strip() or summary,'actor_id':actor_id})
        # An id-less first deletion uses its old index. Its replacement at that
        # index is not an after value for the removed row.
        post_deletes = [m for m in members if isinstance(m,dict) and m.get('op') == 'delete_porch_post']
        if not column_changes:
            for change in changes:
                if change['before'] is not None and re.search(r'\.columns\[[^\]]+\]$',change['path']) and any(
                        f"buildings[id={m['building']}].porches[id={m['porch']}].columns[" in change['path'] for m in post_deletes):
                    change['after'] = None
        def metadata(row):
            if place_row is not None:
                row['place'], row['page_roles'] = place_row['place'], place_row['page_roles']
                row['sources'] = place_row['sources']
        round_id, written_model, published_normalized = twin_store.update_model(
            lambda current: model, 'edit', note=summary, changes=changes, generation=generation,
            state_mutator=metadata, return_model=True, preserve_room_polygons=preserve_polygons,
            building_ids=building_ids)
        for tombstone in tombstones:
            twin_store.add_tombstone({**tombstone, 'round': round_id})
        for member in members:
            if isinstance(member, dict) and member.get('op') == 'registration':
                member['reg']['source'] = 'person'
                twin_store.set_registration(member['source'], member['page'], member['level'], member['reg'])
        return {'round': round_id, 'lighting': twin_store.round_lighting(round_id),
                'summary': summary, 'model': written_model, 'normalized': published_normalized,
                **({'bed_note': ' '.join(bed_notes)} if bed_notes else {})}
