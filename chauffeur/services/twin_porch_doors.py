"""Porch doors; geometry mirrors static/twin/porch_doors.js.

docs/design/porch-options.md, piece 2. Records live on `porches_detail[].doors`.
"""
from copy import deepcopy
import math
import re

from services.twin_porch_stairs import stair_side, _fail, room_side, side_handle_edges, open_spans
from services.twin_porch_stairs import first_centre_on_edge, centred_placement

OPS = ('add_porch_door', 'update_porch_door', 'delete_porch_door')
from services import twin_objects

FIELDS = ('at', 'width_ft', 'height_in', 'hinge', 'swing', 'model', 'materials', *twin_objects.LOOK_FIELDS)
WIDTH_FT = (2, 6, 3)
HEIGHT_IN = (72, 96, 80)
HINGES = ('left', 'right')
SWINGS = ('out', 'in')
SLOTS = ('frame', 'screen')
DOUBLE_OVER_FT = 4
EPS = 1e-6
ID = re.compile(r'pdoor:[\s\S]{0,114}\Z')


def _number(v):
    return type(v) in (int, float) and math.isfinite(v)


def door_ref(porch, index):
    return porch['doors'][index].get('id') or f"pdoor:{porch['id']}:{index}"


def porch_door(door):
    """The door record with defaults; out-of-range numbers clamp, as porchDoor()."""
    door = door or {}
    def clamp(v, r):
        return min(r[1], max(r[0], v)) if _number(v) else r[2]
    return {**door, 'width_ft': clamp(door.get('width_ft'), WIDTH_FT),
            'height_in': clamp(door.get('height_in'), HEIGHT_IN),
            'hinge': door.get('hinge') if door.get('hinge') in HINGES else 'left',
            'swing': door.get('swing') if door.get('swing') in SWINGS else 'out',
            'materials': {'frame': None, 'screen': None, **(door.get('materials') or {})}}


def porch_door_frame(building, room, door):
    side = stair_side(building, room, door)
    if side is None:
        return None
    d = porch_door(door)
    width = min(side['span'][1] - side['span'][0], d['width_ft'])
    start = max(side['span'][0], min(side['span'][1] - width, side['along'] - width / 2))
    return dict(edge=side['edge'], a=[side['a'][i] + side['axis'][i]*start for i in (0, 1)],
                axis=side['axis'], out=side['out'], length=width, start=start, span=side['span'],
                height_ft=d['height_in'] / 12, double=width > DOUBLE_OVER_FT + EPS,
                hinge=d['hinge'], swing=d['swing'])


def door_gaps(building, room, porch):
    """{edge: [[start, end], ...]} the porch's doors take."""
    gaps = {}
    for door in (porch or {}).get('doors', []):
        frame = porch_door_frame(building, room, door)
        if frame is not None:
            gaps.setdefault(frame['edge'], []).append([frame['start'], frame['start'] + frame['length']])
    return gaps


def porch_door_overlap_error(building, room, porch):
    frames = [f for d in (porch or {}).get('doors', []) if (f := porch_door_frame(building, room, d))]
    for i, f in enumerate(frames):
        for o in frames[:i]:
            if o['edge'] == f['edge'] and min(f['start'] + f['length'], o['start'] + o['length']) > max(f['start'], o['start']) + 1e-9:
                return 'Those doors overlap another door on this porch.'
    return None


def record_error(value):
    """Canonicalise a door record in place; return the refusal words or None.

    Stored form: at always (and id once minted); width_ft, height_in, hinge and
    swing only when they differ from the default; model only when set;
    materials only with at least one Library slot.
    """
    from services.twin_library import normalize_material_slot
    if not isinstance(value, dict) or set(value) - set(FIELDS) - {'id'}:
        return 'Choose valid door settings.'
    at = value.get('at')
    if not isinstance(at, (list, tuple)) or len(at) != 2 or not all(_number(v) for v in at):
        return 'Choose a finite door position.'
    value['at'] = list(at)
    if 'id' in value and (not isinstance(value['id'], str) or not ID.fullmatch(value['id'])):
        return 'Choose a door id starting with pdoor: and at most 120 characters.'
    for field, (low, high, default), label, unit in (
            ('width_ft', WIDTH_FT, 'width', 'ft'), ('height_in', HEIGHT_IN, 'height', 'in')):
        if field in value:
            if not _number(value[field]) or not low <= value[field] <= high:
                return f'Choose a door {label} from {low} to {high} {unit}.'
            if value[field] == default:
                value.pop(field)
    for field, allowed, words in (('hinge', HINGES, 'Choose a left or right hinge.'),
                                  ('swing', SWINGS, 'Choose whether the door swings out or in.')):
        if field in value:
            if value[field] not in allowed:
                return words
            if value[field] == allowed[0]:
                value.pop(field)
    try:
        twin_objects.validate_copy_look_fields(value)
    except ValueError as exc:
        return str(exc)
    if 'model' in value:
        if value['model'] is None:
            value.pop('model')
        elif not isinstance(value['model'], str) or not value['model'] or len(value['model']) > 200:
            return 'Choose a Library model for the door.'
    if 'materials' in value:
        slots = value['materials']
        if not isinstance(slots, dict) or set(slots) - set(SLOTS):
            return 'Choose null or a Library material for each door material slot.'
        try:
            slots = {k: normalize_material_slot(v) for k, v in slots.items()}
        except ValueError:
            return 'Choose null or a Library material for each door material slot.'
        slots = {k: v for k, v in slots.items() if v is not None}
        if slots:
            value['materials'] = slots
        else:
            value.pop('materials')
    return None

OPEN = 'Put the door on an open side of the porch.'


def validate_target(model, op):
    building = next((b for b in model['buildings'] if b['id'] == op.get('building')), None)
    if building is None:
        _fail('That building is missing.')
    detail = next((p for p in building.get('porches_detail', [])
                   if isinstance(p, dict) and isinstance(p.get('id'), str) and p['id'] == op.get('porch')), None)
    room = next((r for r in building.get('rooms', []) if r['id'] == op.get('porch') and r.get('kind') == 'porch'), None)
    if detail is None and room is None:
        _fail('That porch is missing.')
    if any(p and p.get('state') in ('ghost', 'proposal') for p in (detail, room)):
        _fail('Choose a settled porch; ghost and proposal porches cannot edit doors.')
    index = None
    if op['op'] != 'add_porch_door':
        index = next((i for i in range(len((detail or {}).get('doors', []))) if door_ref(detail, i) == op.get('door')), None)
        if index is None:
            _fail('That door is missing.')
    return building, detail, room, index


def mint_doors(detail):
    used = {door_ref(detail, i) for i in range(len(detail.get('doors', [])))}
    if len(used) != len(detail.get('doors', [])):
        _fail('That door id is already in use.')
    for i, door in enumerate(detail.get('doors', [])):
        door.setdefault('id', door_ref(detail, i))


def next_id(detail, building):
    used = _used_ids(building)
    used.update(door_ref(detail, i) for i in range(len(detail.get('doors', []))))
    n = len(detail.get('doors', []))
    while f"pdoor:{detail['id']}:{n}" in used:
        n += 1
    return f"pdoor:{detail['id']}:{n}"


def _used_ids(building):
    return {door_ref(p, i) for p in building.get('porches_detail', [])
            if isinstance(p, dict) and isinstance(p.get('id'), str)
            for i in range(len(p.get('doors', [])))}


def model_error(value):
    from services import twin_model_records
    try:
        record = twin_model_records.get(value)
        if not (record.get('kind') == 'door' or record.get('kind') == 'furniture'
                and (record.get('object_kind') == 'door' or record.get('category') == 'door')):
            return 'Choose a door model.'
    except (KeyError, ValueError):
        return 'Choose a Library door model.'


def default_at(building, room, porch, width, edge=None):
    # Use the stairs' established longest-gap placement over door-width frames.
    if edge is not None:
        if type(edge) is not int or edge not in side_handle_edges(building, room):
            _fail(OPEN)
        sides = [edge]
    else:
        sides = side_handle_edges(building, room)
    frames = door_gaps(building, room, porch)
    best = None
    for side_edge in sides:
        side = room_side(room, side_edge)
        for lo, hi in open_spans(building, room, side_edge):
            cursor = lo
            for start, end in sorted(frames.get(side_edge, [])) + [(hi, hi)]:
                gap = min(start, hi) - cursor
                if gap >= 2 - EPS and (best is None or gap > best[0]):
                    best = gap, side, (cursor + min(start, hi)) / 2
                cursor = max(cursor, end)
    if not sides:
        _fail(OPEN)
    if best is None:
        _fail('Those doors overlap another door on this porch.')
    gap, side, along = best
    spans = open_spans(building, room, side['edge'])
    middle, fitted = side['length']/2, min(width, side['length'])
    if (spans != [[0, side['length']]]
            and any(middle-fitted/2 >= lo and middle+fitted/2 <= hi for lo, hi in spans)
            and not any(middle+fitted/2 > lo+1e-9 and middle-fitted/2 < hi-1e-9
                        for lo, hi in frames.get(side['edge'], []))):
        along = middle
    at = [side['a'][i] + side['axis'][i]*along for i in (0, 1)]
    centre = first_centre_on_edge(building, room, porch, side['edge'], 'stairs')
    placement = centred_placement(building, room, side['edge'], centre, width, frames.get(side['edge'], []))
    if placement:
        return placement
    return at, max(2, min(width, gap))


def apply_op(model, op, actor='person'):
    from services.twin_model_ops import _person
    from services.twin_plan import _polygon
    building, detail, room, index = validate_target(model, op)
    kind = op['op']
    adding = kind == 'add_porch_door'
    if kind == 'update_porch_door' and not any(k in op for k in FIELDS):
        _fail('Choose door settings to change.')
    # Resolve and validate in a private detail before changing the model.
    candidate = deepcopy(detail) if detail is not None else dict(
        id=room['id'], level=room['level'], polygon=deepcopy(room['polygon']),
        floor=next(l['elevation'] for l in building['levels'] if l['id'] == room['level']), columns=[])
    if room is None and not _polygon(candidate.get('polygon')):
        _fail('That porch is missing.')
    room = room or dict(candidate, kind='porch')
    mint_doors(candidate)
    records = candidate.setdefault('doors', [])
    if kind == 'delete_porch_door':
        records.pop(index)
    else:
        record = {} if adding else deepcopy(records[index])
        record.update({k: deepcopy(op[k]) for k in FIELDS if k in op})
        if adding:
            record['id'] = op['id'] if op.get('id') is not None else next_id(candidate, building)
        defaulting = adding and record.get('at') is None
        if defaulting:
            record['at'] = [0, 0]  # Validate settings before choosing a span and clamping width.
        error = record_error(record)
        if error:
            _fail(error)
        if (adding or 'model' in op) and record.get('model'):
            error = model_error(record['model'])
            if error:
                _fail(error)
        if adding and record['id'] in _used_ids(building):
            _fail('That door id is already in use.')
        if defaulting:
            record['at'], width = default_at(building, room, candidate, porch_door(record)['width_ft'], op.get('edge'))
            record['width_ft'] = width
            record_error(record)
        side = stair_side(building, room, record)
        if side is None:
            _fail(OPEN)
        record['at'] = [side['a'][i] + side['axis'][i]*side['along'] for i in (0, 1)]
        frame = porch_door_frame(building, room, record)
        for i, other in enumerate(records):
            other_frame = porch_door_frame(building, room, other)
            if i == index or not other_frame or other_frame['edge'] != frame['edge']:
                continue
            if min(frame['start']+frame['length'], other_frame['start']+other_frame['length']) > max(frame['start'], other_frame['start']) + 1e-9:
                _fail('Those doors overlap another door on this porch.')
        if adding:
            records.append(record)
        else:
            records[index] = record
    from services.twin_porch_fireplaces import porch_fireplace_overlap_error
    if kind != 'delete_porch_door' and (error := porch_fireplace_overlap_error(building, room, candidate)):
        _fail(error)
    _person(candidate)
    if detail is None:
        building.setdefault('porches_detail', []).append(candidate)
    else:
        detail.clear()
        detail.update(candidate)
    return {'add_porch_door': 'Added the porch door.', 'update_porch_door': 'Changed the porch door.',
            'delete_porch_door': 'Removed the porch door.'}[kind]


def normalize(porch_detail, room, building, notes):
    from services.twin_plan import _polygon
    if (not isinstance(porch_detail, dict) or not isinstance(porch_detail.get('id'), str)
            or 'doors' not in porch_detail):
        return
    if room is None and _polygon(porch_detail.get('polygon')):
        room = dict(porch_detail, kind='porch')
    records = porch_detail['doors']
    if not isinstance(records, list):
        porch_detail['doors'] = []
        notes.append('Dropped invalid porch doors list.')
        return
    kept, used = [], set()
    for index, record in enumerate(records):
        error = record_error(record)
        ref = (record.get('id') or f"pdoor:{porch_detail['id']}:{index}") if isinstance(record, dict) else None
        if not error and ref in used:
            error = 'duplicate door id'
        if error:
            notes.append(f'Dropped porch door {index}: {error}')
            continue
        used.add(ref)
        kept.append(record)
        if room is not None and stair_side(building, room, record) is None:
            notes.append(f'Porch door {ref} is lost: more than 1 ft from an open side.')
    porch_detail['doors'] = kept
