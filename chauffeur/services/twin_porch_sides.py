"""Porch sides (open, railing, screened); mirrors static/twin/porch_sides.js.

docs/design/porch-options.md, piece 1. Records live on
`porches_detail[].sides`; a legacy `screened: true` reads as screened.
"""
from copy import deepcopy
import math

from services.twin_porch_stairs import (
    open_spans, porch_stair_frame, room_side, side_handle_edges)

TYPES = ('open', 'railing', 'screened')
OPS = ('update_porch_sides',)
LOWERS = ('pickets', 'cable', 'panel', 'knee_wall', 'screen')
RAIL_LOWERS = ('pickets', 'cable', 'panel')
SLOTS = ('frame', 'screen', 'lower', 'knee')
FIELDS = ('type', 'rail_in', 'lower', 'skip', 'materials')
RAIL_IN = (24, 42, 36)
ATTACH_FT = 1
MIN_RUN_FT = 0.25
EPS = 1e-6


def _dot(a, b):
    return a[0]*b[0] + a[1]*b[1]


def _empty_slots():
    return {k: None for k in SLOTS}


def porch_sides(porch):
    """The porch's sides with defaults, as porchSides() reads them."""
    raw = (porch or {}).get('sides')
    if isinstance(raw, dict) and raw.get('type') in TYPES:
        lowers = RAIL_LOWERS if raw['type'] == 'railing' else LOWERS
        rail = raw.get('rail_in')
        rail = min(RAIL_IN[1], max(RAIL_IN[0], rail)) if _number(rail) else RAIL_IN[2]
        skip = [list(p) for p in raw.get('skip') or []
                if isinstance(p, (list, tuple)) and len(p) == 2 and all(_number(v) for v in p)]
        return dict(type=raw['type'], rail_in=rail, lower=raw.get('lower') if raw.get('lower') in lowers else 'pickets',
                    skip=skip, materials={**_empty_slots(), **(raw.get('materials') or {})})
    legacy = (porch or {}).get('screened') is True
    return dict(type='screened' if legacy else 'open', rail_in=RAIL_IN[2],
                lower='screen' if legacy else 'pickets', skip=[], materials=_empty_slots())


def _number(v):
    return type(v) in (int, float) and math.isfinite(v)


def record_error(value):
    """Canonicalise a sides record in place; return the refusal words or None.

    Stored form: type always; rail_in, lower and skip only when they differ
    from the default; materials only with at least one Library slot.
    """
    from services.twin_library import normalize_material_slot
    if not isinstance(value, dict) or set(value) - set(FIELDS):
        return 'Choose valid porch side settings.'
    if value.get('type') not in TYPES:
        return 'Choose Open, Railing or Screened for the porch sides.'
    if 'rail_in' in value:
        if not _number(value['rail_in']) or not RAIL_IN[0] <= value['rail_in'] <= RAIL_IN[1]:
            return f'Choose a rail height from {RAIL_IN[0]} to {RAIL_IN[1]} in.'
        if value['rail_in'] == RAIL_IN[2]:
            value.pop('rail_in')
    if 'lower' in value:
        lowers = RAIL_LOWERS if value['type'] == 'railing' else LOWERS
        if value['lower'] not in lowers:
            return ('Choose pickets, cable or panel for the railing.' if value['type'] == 'railing'
                    else 'Choose pickets, cable, panel, a knee wall or screen below the rail.')
        if value['lower'] == 'pickets':
            value.pop('lower')
    if 'skip' in value:
        skip = value['skip']
        if (not isinstance(skip, list) or len(skip) > 64
                or not all(isinstance(p, (list, tuple)) and len(p) == 2 and all(_number(v) for v in p) for p in skip)):
            return 'Choose the sides to leave open as points on the porch outline.'
        value['skip'] = [list(p) for p in skip]
        if not value['skip']:
            value.pop('skip')
    if 'materials' in value:
        slots = value['materials']
        if not isinstance(slots, dict) or set(slots) - set(SLOTS):
            return 'Choose null or a Library material for each porch side material slot.'
        try:
            slots = {k: normalize_material_slot(v) for k, v in slots.items()}
        except ValueError:
            return 'Choose null or a Library material for each porch side material slot.'
        slots = {k: v for k, v in slots.items() if v is not None}
        if slots:
            value['materials'] = slots
        else:
            value.pop('materials')
    return None


def skip_edge(building, room, point):
    """The open side a skip point marks (nearest within 1 ft), or None when lost."""
    best = None
    for edge in side_handle_edges(building, room):
        side = room_side(room, edge)
        along = max(0, min(side['length'], _dot([point[i]-side['a'][i] for i in (0, 1)], side['axis'])))
        foot = [side['a'][i] + side['axis'][i]*along for i in (0, 1)]
        distance = math.dist(point, foot)
        if distance <= ATTACH_FT + EPS and (best is None or distance < best[1]):
            best = edge, distance
    return None if best is None else best[0]


def skip_point(room, edge):
    side = room_side(room, edge)
    return None if side is None else side['middle']


def side_gaps(building, room, porch):
    """{edge: [[start, end], ...]} cut out of each side: stairs, doors and fireplaces.

    Stairs under a door cut nothing: the side runs up to the door's jambs.
    """
    from services.twin_porch_doors import door_gaps
    from services.twin_porch_fireplaces import fireplace_gaps
    doors, gaps = door_gaps(building, room, porch), {}
    for stair in (porch or {}).get('stairs', []):
        frame = porch_stair_frame(building, room, stair)
        if frame is None:
            continue
        span = [frame['start'], frame['start'] + frame['length']]
        if any(min(hi, span[1]) > max(lo, span[0]) + 1e-9 for lo, hi in doors.get(frame['edge'], [])):
            continue
        gaps.setdefault(frame['edge'], []).append(span)
    for edge, spans in doors.items():
        gaps.setdefault(edge, []).extend(spans)
    for edge, spans in fireplace_gaps(building, room, porch).items():
        gaps.setdefault(edge, []).extend(spans)
    return gaps


def side_runs(building, room, porch):
    """[{edge, from, to}] where side parts are built; empty for an open porch."""
    sides = porch_sides(porch)
    if sides['type'] == 'open' or not room or room.get('state') in ('ghost', 'proposal'):
        return []
    skipped = {e for e in (skip_edge(building, room, p) for p in sides['skip']) if e is not None}
    gaps, runs = side_gaps(building, room, porch), []
    for edge in side_handle_edges(building, room):
        if edge in skipped:
            continue
        cut = sorted(gaps.get(edge, []))
        for lo, hi in open_spans(building, room, edge):
            cursor = lo
            for start, end in cut + [[hi, hi]]:
                stop = min(start, hi)
                if stop - cursor >= MIN_RUN_FT - EPS:
                    runs.append(dict(edge=edge, **{'from': cursor, 'to': stop}))
                cursor = max(cursor, min(end, hi))
    return runs


def with_sides(porch, value):
    """A copy of the porch detail with `value` as its sides; drops legacy `screened`."""
    out = deepcopy(porch)
    out.pop('screened', None)
    if value.get('type') == 'open' and len(value) == 1:
        out.pop('sides', None)
    else:
        out['sides'] = value
    return out


def validate_target(model, op):
    from services.twin_porch_stairs import _fail
    building = next((b for b in model['buildings'] if b['id'] == op.get('building')), None)
    if building is None:
        _fail('That building is missing.')
    detail = next((p for p in building.get('porches_detail', [])
                   if isinstance(p, dict) and p.get('id') == op.get('porch')), None)
    room = next((r for r in building.get('rooms', [])
                 if r['id'] == op.get('porch') and r.get('kind') == 'porch'), None)
    if detail is None and room is None:
        _fail('That porch is missing.')
    if any(p and p.get('state') in ('ghost', 'proposal') for p in (detail, room)):
        _fail('Choose a settled porch; ghost and proposal porches cannot edit sides.')
    return building, detail, room


def apply_op(model, op, actor='person'):
    from services.twin_model_ops import _person
    from services.twin_porch_stairs import _fail
    from services.twin_plan import _polygon
    building, detail, room = validate_target(model, op)
    if not any(k in op for k in FIELDS):
        _fail('Choose porch side settings to change.')
    candidate = deepcopy(detail) if detail is not None else dict(
        id=room['id'], level=room['level'], polygon=deepcopy(room['polygon']),
        floor=next(l['elevation'] for l in building['levels'] if l['id'] == room['level']), columns=[])
    if room is None and not _polygon(candidate.get('polygon')):
        _fail('That porch is missing.')
    room = room or dict(candidate, kind='porch')
    value = porch_sides(candidate)
    value.update({k: deepcopy(op[k]) for k in FIELDS if k in op})
    if op.get('type') == 'railing' and 'lower' not in op and value['lower'] not in RAIL_LOWERS:
        value.pop('lower')
    error = record_error(value)
    if error:
        _fail(error)
    if 'skip' in value:
        seen, skip = set(), []
        for point in value['skip']:
            edge = skip_edge(building, room, point)
            if edge is not None and edge not in seen:
                seen.add(edge)
                skip.append(point)
        value['skip'] = skip
        if not value['skip']:
            value.pop('skip')
    candidate = with_sides(candidate, value)
    _person(candidate)
    if detail is None:
        building.setdefault('porches_detail', []).append(candidate)
    else:
        detail.clear()
        detail.update(candidate)
    return 'Changed the porch sides.'


def normalize(detail):
    """Canonicalise a stored record without allowing bad data to break load."""
    if not isinstance(detail, dict) or 'sides' not in detail:
        return
    value = deepcopy(detail['sides'])
    if record_error(value):
        detail.pop('sides')
        return
    canonical = with_sides(detail, value)
    detail.clear()
    detail.update(canonical)
