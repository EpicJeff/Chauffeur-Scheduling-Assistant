"""Porch doors; geometry mirrors static/twin/porch_doors.js.

docs/design/porch-options.md, piece 2. Records live on `porches_detail[].doors`.
"""
import math
import re

from services.twin_porch_stairs import porch_stair_frame, stair_side

OPS = ('add_porch_door', 'update_porch_door', 'delete_porch_door')
FIELDS = ('at', 'width_ft', 'height_in', 'hinge', 'swing', 'model', 'materials')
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


def first_centre_on_edge(building, room, porch, edge, others):
    """Centre of the first stairs or door ('stairs' | 'doors') on `edge`, or None."""
    frame_of = porch_stair_frame if others == 'stairs' else porch_door_frame
    for item in (porch or {}).get(others, []):
        f = frame_of(building, room, item)
        if f and f['edge'] == edge:
            return [f['a'][i] + f['axis'][i] * f['length'] / 2 for i in (0, 1)]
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
