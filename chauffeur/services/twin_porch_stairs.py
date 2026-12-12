"""Porch stair records and edits; geometry mirrors static/twin/porch_stairs.js."""
from copy import deepcopy
import math
import re

from services.twin_fixtures import _building_base
from services.twin_register import to_world
from services.twin_terrain import ground_at, segment_intersection

OPS = ('add_porch_stair', 'update_porch_stair', 'delete_porch_stair')
FIELDS = ('at', 'width_ft', 'riser_in', 'tread_in', 'treads', 'rail', 'materials')
EPS = 1e-6
OPEN = 'Put the stairs on an open side of the porch.'
ID = re.compile(r'pstair:[\s\S]{0,113}\Z')


def stair_ref(porch, index):
    return porch['stairs'][index].get('id') or f"pstair:{porch['id']}:{index}"


def room_side(room, edge):
    polygon = (room or {}).get('polygon', [])
    if len(polygon) < 3 or type(edge) is not int or not 0 <= edge < len(polygon):
        return None
    a, b = polygon[edge], polygon[(edge + 1) % len(polygon)]
    length = math.dist(a, b)
    if length < EPS:
        return None
    axis = [(b[i] - a[i]) / length for i in (0, 1)]
    ccw = sum(p[0]*q[1] - q[0]*p[1] for p, q in zip(polygon, polygon[1:] + polygon[:1])) > 0
    out = [axis[1], -axis[0]] if ccw else [-axis[1], axis[0]]
    return dict(edge=edge, a=list(a), b=list(b), axis=axis, out=out, length=length,
                middle=[(a[i] + b[i]) / 2 for i in (0, 1)])


def _dot(a, b):
    return sum(a[i]*b[i] for i in (0, 1))


def open_spans(building, room, edge):
    """Uncovered intervals at least 2 ft long, measured from room_side's a."""
    side = room_side(room, edge)
    if side is None:
        return []
    if room.get('kind') != 'porch':
        return [[0, side['length']]]
    covered = []
    joints = {j['id']: j['at'] for j in building.get('joints', [])}
    for wall in building.get('walls', []):
        if (wall.get('level') != room.get('level') or wall.get('kind') == 'separator'
                or wall.get('state') in ('ghost', 'proposal')):
            continue
        ends = ([joints.get(j) for j in wall['joints']] if 'joints' in wall
                else [wall.get('from'), wall.get('to')])
        if len(ends) != 2 or any(p is None for p in ends):
            continue
        vectors = [[p[i] - side['a'][i] for i in (0, 1)] for p in ends]
        if any(abs(_dot(v, side['out'])) > 1e-3 for v in vectors):
            continue
        lo, hi = sorted(_dot(v, side['axis']) for v in vectors)
        lo, hi = max(0, lo), min(side['length'], hi)
        if hi > lo:
            covered.append((lo, hi))
    spans, cursor = [], 0
    for start, end in sorted(covered) + [(side['length'], side['length'])]:
        if start - cursor >= 2 - EPS:
            spans.append([cursor, start])
        cursor = max(cursor, end)
    return spans


def is_house_side(building, room, edge):
    """A house side has no uncovered interval large enough for stairs."""
    return bool(room_side(room, edge) and room.get('kind') == 'porch' and not open_spans(building, room, edge))


def side_handle_edges(building, room):
    if not room or room.get('state') in ('ghost', 'proposal'):
        return []
    return [i for i in range(len(room.get('polygon', []))) if room_side(room, i)
            and (room.get('kind') != 'porch' or not is_house_side(building, room, i))]


def stair_side(building, room, stair):
    best = None
    for edge in side_handle_edges(building, room):
        side = room_side(room, edge)
        for span in open_spans(building, room, edge):
            along = max(span[0], min(span[1], _dot([stair['at'][i]-side['a'][i] for i in (0, 1)], side['axis'])))
            foot = [side['a'][i] + side['axis'][i]*along for i in (0, 1)]
            distance = math.dist(stair['at'], foot)
            if distance <= 1 + EPS and (best is None or distance < best['distance']):
                best = dict(side, along=along, distance=distance, span=span)
    return best


def porch_stair_frame(building, room, stair):
    side = stair_side(building, room, stair)
    if side is None:
        return None
    width = min(side['span'][1]-side['span'][0], max(2, 4 if stair.get('width_ft') is None else stair['width_ft']))
    start = max(side['span'][0], min(side['span'][1]-width, side['along']-width/2))
    return dict(edge=side['edge'], a=[side['a'][i]+side['axis'][i]*start for i in (0, 1)],
                axis=side['axis'], out=side['out'], length=width, start=start, span=side['span'])


def _flight_low(model, building, frame, top0):
    """Mirror flightLow/groundSamples over the lot-space top edge, just outside."""
    angle = math.radians(building.get('rotation', 0))
    c, s = math.cos(angle), math.sin(angle)
    def rotate(p):
        return [c*p[0] - s*p[1], s*p[0] + c*p[1]]
    a = to_world(building, frame['a'])
    axis, out = rotate(frame['axis']), rotate(frame['out'])
    start = [a[i] + out[i]*1e-5 for i in (0, 1)]
    end = [a[i] + axis[i]*frame['length'] + out[i]*1e-5 for i in (0, 1)]
    length = math.dist(start, end)
    pads = model.get('site', {}).get('terraces', [])
    cuts = [0, 1]
    if length:
        cuts.extend(d/length for d in range(1, math.ceil(length)))
        for layer in pads:
            polygon = layer['polygon']
            for p, q in zip(polygon, polygon[1:] + polygon[:1]):
                hit = segment_intersection(start, end, p, q)
                if hit is not None:
                    t = math.dist(start, hit)/length
                    cuts.extend((max(0, t-1e-7), min(1, t+1e-7)))
    return min([top0] + [ground_at(pads, [start[i] + (end[i]-start[i])*t for i in (0, 1)], model.get('site', {}).get('grade_marks')) for t in cuts])


def porch_stair_footprint(building, room, stair, porch=None, ground_height=None, *, model=None):
    """Flight rectangle in local feet, using the rendered base and lot ground.

    An explicit ground sample overrides the terrain lookup. Without a model,
    the lot is flat. Keep the riser count and (count - 1) outer treads in step
    with stairFlight and porch_stairs.js; one riser has no run.
    """
    frame = porch_stair_frame(building, room, stair)
    if frame is None:
        return None
    porch = porch or room
    level = next((l for l in building.get('levels', []) if l['id'] == room.get('level')), {})
    floor = porch.get('floor')
    floor = (level.get('elevation', 0) if floor is None else floor) + room.get('floor_offset_ft', 0)
    model = model or {}
    top0 = _building_base(model, building) + floor
    if ground_height is None:
        ground_height = _flight_low(model, building, frame, top0)
    drop = max(0, top0 - ground_height)
    count = max(1, math.ceil(drop / (stair.get('riser_in', 7) / 12)))
    run = (count - 1) * stair.get('tread_in', 11) / 12
    def point(u, v):
        return [frame['a'][i] + frame['axis'][i]*u + frame['out'][i]*v for i in (0, 1)]
    return [point(0, 0), point(frame['length'], 0), point(frame['length'], run), point(0, run)]


def _footprints_overlap(a, b):
    # Separating axes for oriented flight rectangles. Edge contact is safe.
    for polygon in (a, b):
        for p, q in zip(polygon, polygon[1:] + polygon[:1]):
            length = math.dist(p, q)
            if length <= EPS:  # A zero-area flight has no interior to overlap.
                return False
            axis = [-(q[1]-p[1])/length, (q[0]-p[0])/length]
            first, second = ([_dot(v, axis) for v in points] for points in (a, b))
            if min(max(first), max(second)) - max(min(first), min(second)) <= EPS:
                return False
    return True


def porch_stair_overlap_error(building, room, porch, *, model=None):
    footprints = [f for stair in porch.get('stairs', [])
                  if (f := porch_stair_footprint(building, room, stair, porch, model=model)) is not None]
    if any(_footprints_overlap(f, other) for i, f in enumerate(footprints) for other in footprints[:i]):
        return 'Those stairs would run into each other.'


def split_span_error(building, wall, point):
    """A split must not cut a stair's authored top span, in either winding."""
    positions = {j['id']: j['at'] for j in building['joints']}
    a, b = (positions[j] for j in wall['joints'])
    for room in building.get('rooms', []):
        if room.get('kind') != 'porch' or room.get('level') != wall['level']:
            continue
        porch = next((p for p in building.get('porches_detail', []) if p.get('id') == room['id']), {})
        for stair in porch.get('stairs', []):
            side = stair_side(building, room, stair)
            if side is None or any(abs(_dot([p[i]-side['a'][i] for i in (0, 1)], side['out'])) > EPS for p in (a, b)):
                continue
            along = _dot([point[i]-side['a'][i] for i in (0, 1)], side['axis'])
            if abs(along-side['along']) < stair.get('width_ft', 4)/2 - EPS:
                return 'Move or narrow the stairs first.'


def _fail(words):
    from services.twin_model_ops import Refused
    raise Refused(words)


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
        _fail('Choose a settled porch; ghost and proposal porches cannot edit stairs.')
    index = None
    if op['op'] != 'add_porch_stair':
        index = next((i for i in range(len((detail or {}).get('stairs', []))) if stair_ref(detail, i) == op.get('stair')), None)
        if index is None:
            _fail('That stair is missing.')
    return building, detail, room, index


def _materials(value, allowed):
    from services.twin_library import normalize_material_slot
    if 'materials' not in value:
        return None
    slots = value['materials']
    if not isinstance(slots, dict) or set(slots) - allowed:
        return 'Choose null or a Library material for each stair material slot.'
    try:
        slots = {k: normalize_material_slot(v) for k, v in slots.items()}
    except ValueError:
        return 'Choose null or a Library material for each stair material slot.'
    slots = {k: v for k, v in slots.items() if v is not None}
    if slots:
        value['materials'] = slots
    else:
        value.pop('materials')


def record_error(value):
    from services.twin_terrain import number
    if not isinstance(value, dict):
        return 'Choose valid stair settings.'
    at = value.get('at')
    if not isinstance(at, (list, tuple)) or len(at) != 2 or not all(number(v) for v in at):
        return 'Choose a finite stair position.'
    if 'id' in value and (not isinstance(value['id'], str) or not ID.fullmatch(value['id'])):
        return 'Choose a stair id starting with pstair: and at most 120 characters.'
    for field, default, low, high, label, unit in (
            ('width_ft', 4, 2, 40, 'width', 'feet'), ('riser_in', 7, 4, 8, 'rise', 'in'),
            ('tread_in', 11, 9, 24, 'run', 'in')):
        value.setdefault(field, default)
        if not number(value[field]) or not low <= value[field] <= high:
            return f'Choose a stair {label} from {low} to {high} {unit}.'
    value.setdefault('treads', True)
    if type(value['treads']) is not bool:
        return 'Choose whether to add stair treads.'
    error = _materials(value, {'riser', 'tread'})
    if error:
        return error
    if value.get('rail', False) is None:
        value.pop('rail')
    if 'rail' in value:
        rail = value['rail']
        if not isinstance(rail, dict) or rail.get('style') not in ('pickets', 'cable', 'panel'):
            return 'Choose pickets, cable or panel for the railing.'
        rail.setdefault('height_in', 36)
        if not number(rail['height_in']) or not 24 <= rail['height_in'] <= 48:
            return 'Choose a railing height from 24 to 48 in.'
        return _materials(rail, {'rail'})


def mint_stairs(detail):
    used = {stair_ref(detail, i) for i in range(len(detail.get('stairs', [])))}
    if len(used) != len(detail.get('stairs', [])):
        _fail('That stair id is already in use.')
    for i, stair in enumerate(detail.get('stairs', [])):
        stair.setdefault('id', stair_ref(detail, i))


def next_id(detail, building):
    used = _used_ids(building)
    used.update(stair_ref(detail, i) for i in range(len(detail.get('stairs', []))))
    n = len(detail.get('stairs', []))
    while f"pstair:{detail['id']}:{n}" in used:
        n += 1
    return f"pstair:{detail['id']}:{n}"


def first_centre_on_edge(building, room, porch, edge, others):
    """First opposite piece's frame centre; door widths mirror porch_door()."""
    for item in (porch or {}).get(others, []):
        if others == 'doors':
            width = item.get('width_ft')
            width = min(6, max(2, width)) if type(width) in (int, float) and math.isfinite(width) else 3
            item = dict(item, width_ft=width)
        frame = porch_stair_frame(building, room, item)
        if frame and frame['edge'] == edge:
            return [frame['a'][i] + frame['axis'][i] * frame['length'] / 2 for i in (0, 1)]
    return None


def centred_placement(building, room, edge, centre, width, intervals):
    """Fit symmetrically in the free gap at centre, or retain the caller's fallback."""
    if centre is None:
        return None
    side = room_side(room, edge)
    along = sum((centre[i] - side['a'][i]) * side['axis'][i] for i in (0, 1))
    for lo, hi in open_spans(building, room, edge):
        if not lo <= along <= hi:
            continue
        for start, end in intervals:
            if start <= along <= end:
                return None
            if end < along:
                lo = max(lo, end)
            if start > along:
                hi = min(hi, start)
        gap = 2 * min(along - lo, hi - along)
        if gap >= 2 - EPS:
            fitted = max(2, min(width, gap))
            if not any(along + fitted/2 > start + 1e-9 and along - fitted/2 < end - 1e-9
                       for start, end in intervals):
                return centre, fitted
    return None


def default_at(building, room, records, width):
    """Centre on the longest gap left by the existing stairs' frames."""
    sides = [room_side(room, edge) for edge in side_handle_edges(building, room)]
    if not sides:
        _fail(OPEN)
    frames = [frame for stair in records if (frame := porch_stair_frame(building, room, stair))]
    best = None
    for side in sides:
        intervals = sorted((f['start'], f['start'] + f['length']) for f in frames if f['edge'] == side['edge'])
        for lo, hi in open_spans(building, room, side['edge']):
            cursor = lo
            for start, end in intervals + [(hi, hi)]:
                stop = min(start, hi)
                gap = stop - cursor
                if gap >= 2 - EPS and (best is None or gap > best[0]):
                    best = gap, side, (cursor + stop) / 2
                cursor = max(cursor, end)
    if best is None:
        _fail('Those stairs overlap other stairs on this porch.')
    gap, side, along = best
    spans = open_spans(building, room, side['edge'])
    middle, middle_width = side['length']/2, min(width, side['length'])
    # Keep fully open sides' established gap placement. On a partly covered
    # side, retain its original middle when the whole stair still fits there.
    if (spans != [[0, side['length']]]
            and any(middle-middle_width/2 >= lo and middle+middle_width/2 <= hi for lo, hi in spans)
            and not any(f['edge'] == side['edge'] and middle+middle_width/2 > f['start']+1e-9
                        and middle-middle_width/2 < f['start']+f['length']-1e-9 for f in frames)):
        along = middle
    return [side['a'][i] + side['axis'][i]*along for i in (0, 1)], max(2, min(width, gap))


def _used_ids(building):
    return {stair_ref(p, i) for p in building.get('porches_detail', [])
            if isinstance(p, dict) and isinstance(p.get('id'), str)
            for i in range(len(p.get('stairs', [])))}


def apply_op(model, op, actor='person'):
    from services.twin_model_ops import _person
    from services.twin_plan import _polygon
    building, detail, room, index = validate_target(model, op)
    kind = op['op']
    adding = kind == 'add_porch_stair'
    if kind == 'update_porch_stair' and not any(k in op for k in FIELDS):
        _fail('Choose stair settings to change.')
    # Resolve and validate in a private detail before changing the model.
    candidate = deepcopy(detail) if detail is not None else dict(
        id=room['id'], level=room['level'], polygon=deepcopy(room['polygon']),
        floor=next(l['elevation'] for l in building['levels'] if l['id'] == room['level']), columns=[])
    if room is None and not _polygon(candidate.get('polygon')):
        _fail('That porch is missing.')
    room = room or dict(candidate, kind='porch')
    mint_stairs(candidate)
    records = candidate.setdefault('stairs', [])
    if kind == 'delete_porch_stair':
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
        if adding and record['id'] in _used_ids(building):
            _fail('That stair id is already in use.')
        if defaulting:
            record['at'], record['width_ft'] = default_at(building, room, records, record['width_ft'])
            chosen = stair_side(building, room, record)
            if chosen:
                centre = first_centre_on_edge(building, room, candidate, chosen['edge'], 'doors')
                frames = [f for s in records if (f := porch_stair_frame(building, room, s)) and f['edge'] == chosen['edge']]
                placement = centred_placement(building, room, chosen['edge'], centre, record['width_ft'],
                                              [(f['start'], f['start'] + f['length']) for f in frames])
                if placement:
                    record['at'], record['width_ft'] = placement
        side = stair_side(building, room, record)
        if side is None:
            _fail(OPEN)
        record['at'] = [side['a'][i] + side['axis'][i]*side['along'] for i in (0, 1)]
        frame = porch_stair_frame(building, room, record)
        for i, other in enumerate(records):
            other_frame = porch_stair_frame(building, room, other)
            if i == index or not other_frame or other_frame['edge'] != frame['edge']:
                continue
            if min(frame['start']+frame['length'], other_frame['start']+other_frame['length']) > max(frame['start'], other_frame['start']) + 1e-9:
                _fail('Those stairs overlap other stairs on this porch.')
        if adding:
            records.append(record)
        else:
            records[index] = record
    from services.twin_porch_fireplaces import porch_fireplace_overlap_error
    if kind != 'delete_porch_stair' and (error := porch_fireplace_overlap_error(building, room, candidate)):
        _fail(error)
    _person(candidate)
    if detail is None:
        building.setdefault('porches_detail', []).append(candidate)
    else:
        detail.clear()
        detail.update(candidate)
    return {'add_porch_stair': 'Added the stairs.', 'update_porch_stair': 'Changed the stairs.',
            'delete_porch_stair': 'Removed the stairs.'}[kind]


def normalize(porch_detail, room, building, notes):
    from services.twin_plan import _polygon
    if (not isinstance(porch_detail, dict) or not isinstance(porch_detail.get('id'), str)
            or 'stairs' not in porch_detail):
        return
    if room is None and _polygon(porch_detail.get('polygon')):
        room = dict(porch_detail, kind='porch')
    records = porch_detail['stairs']
    if not isinstance(records, list):
        porch_detail['stairs'] = []
        notes.append('Dropped invalid porch stairs list.')
        return
    kept, used = [], set()
    for index, record in enumerate(records):
        error = record_error(record)
        ref = (record.get('id') or f"pstair:{porch_detail['id']}:{index}") if isinstance(record, dict) else None
        if not error and ref in used:
            error = 'duplicate stair id'
        if error:
            notes.append(f'Dropped porch stair {index}: {error}')
            continue
        used.add(ref)
        kept.append(record)
        if room is not None and stair_side(building, room, record) is None:
            notes.append(f'Porch stair {ref} is lost: more than 1 ft from an open side.')
    porch_detail['stairs'] = kept
