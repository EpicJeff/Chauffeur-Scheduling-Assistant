"""Piece-local frames; mirror static/twin/piece_frames.js without render imports."""
import math
from services.twin_runs import run_frame, floor_piece, floor_piece_frame
from services.twin_porch_stairs import porch_stair_frame
from services.twin_porch_doors import porch_door_frame
from services.twin_porch_fireplaces import porch_fireplace_frame

PIECE_KINDS = ('run', 'porch_fireplace', 'porch_post', 'porch_stair', 'porch_door', 'stair', 'chimney')
PORCH_COLLECTIONS = dict(porch_post='columns', porch_stair='stairs', porch_door='doors', porch_fireplace='fireplaces')


def _live(p):
    return p is not None and p.get('state') not in ('ghost', 'proposal')


def _porches(b):
    from services.twin_plan import porches
    return b.get('porches_detail', []) if 'porches_detail' in b else porches(b)


def piece_record(building, ref):
    """Stable authored ids only; no mutable index-derived pick references."""
    if not isinstance(ref, dict) or ref.get('kind') not in PIECE_KINDS or not isinstance(ref.get('id'), str):
        return None
    kind = ref['kind']
    if kind in PORCH_COLLECTIONS:
        if not isinstance(ref.get('porch'), str):
            return None
        po = next((p for p in _porches(building) if p.get('id') == ref['porch']), {})
        records = po.get(PORCH_COLLECTIONS[kind], [])
    else:
        records = building.get(dict(run='runs', stair='stairs', chimney='chimneys')[kind], [])
    return next((p for p in records if p.get('id') == ref['id']), None)


def _frame(origin, axis, level):
    return dict(origin=origin, yaw_deg=math.degrees(math.atan2(axis[1], axis[0])), level=level)


def piece_frame(building, ref):
    p = piece_record(building, ref)
    if not _live(p) or not _live(building):
        return None
    first = min(building.get('levels', []), key=lambda l: l['elevation'], default={})
    kind = ref['kind']
    if kind == 'run':
        f = floor_piece_frame(building, p) if floor_piece(p) else run_frame(building, p)
        if f is None:
            return None
        # Floor piece: footprint centre. Wall run: resolved wall-face start,
        # the generator's frame; neither origin changes with run depth.
        return _frame([*(f['centre'] if floor_piece(p) else f['face']), f['floor']], f['along'],
                      (f.get('room') or f.get('wall') or {}).get('level'))
    if kind in PORCH_COLLECTIONS:
        po = next(p for p in _porches(building) if p.get('id') == ref['porch'])
        room = next((r for r in building.get('rooms', []) if r['id'] == ref['porch']), None)
        if not _live(po) or room is not None and not _live(room):
            return None
        level = (room or {}).get('level', po.get('level', first.get('id')))
        elevation = next((l.get('elevation', 0) for l in building.get('levels', []) if l['id'] == level), 0)
        floor = (po.get('floor') if po.get('floor') is not None else elevation) + (room or {}).get('floor_offset_ft', 0)
        # Post: foot centre; unchanged by size and roof-height edits.
        if kind == 'porch_post':
            return _frame([*p['at'], floor], [1, 0], level)
        side_room = room or dict(po, kind='porch', level=level)
        f = dict(porch_stair=porch_stair_frame, porch_door=porch_door_frame,
                 porch_fireplace=porch_fireplace_frame)[kind](building, side_room, p)
        # Door/stair/fireplace: side-line centre on porch floor. Width grows
        # around it and fireplace depth does not move it.
        return _frame([*[f['a'][i]+f['axis'][i]*f['length']/2 for i in (0, 1)], floor], f['axis'], level) if f else None
    if kind == 'chimney':
        # Footprint centre at building datum; independent of roof/top edits.
        return _frame([*p['at'], 0], [1, 0], first.get('id'))
    # Interior stair: first flight's foot centre, independent of riser/width.
    start, end = (p['path'][:2] if len(p.get('path', [])) >= 3 else (p.get('from'), p.get('to')))
    if not start or not end or math.dist(start, end) < 1e-9:
        return None
    elevation = next((l.get('elevation', 0) for l in building.get('levels', []) if l['id'] == p.get('level')), 0)
    return _frame([*start, elevation], [end[i]-start[i] for i in (0, 1)], p.get('level'))


def piece_vector(frame, vector):
    a = math.radians(frame['yaw_deg'])
    c, s = math.cos(a), math.sin(a)
    return [c*vector[0]-s*vector[1], s*vector[0]+c*vector[1], vector[2]]


def cascade_piece_items(before, after):
    """Delete dependents in the same transaction, including generic deletes.

    Ghost/lost pieces still have records and must retain their items.
    """
    for b in after.get('buildings', []):
        old = next((p for p in before.get('buildings', []) if p['id'] == b['id']), None)
        if old is not None and any((i.get('host') or {}).get('piece') for i in b.get('items', [])):
            prior = {i['id'] for i in b['items']}
            b['items'] = [i for i in b['items'] if not (ref := (i.get('host') or {}).get('piece'))
                          or piece_record(old, ref) is None or piece_record(b, ref) is not None]
            removed = prior - {i['id'] for i in b['items']}
            for name in ('flags', 'checked_flags'):
                if removed and name in b:
                    b[name] = [f for f in b[name] if not isinstance(f.get('piece'), str) or f['piece'] not in removed]


def reframe_piece_items(building, before, ref):
    """A merged wall can reverse its run frame without moving the actual face.

    Convert through the old plan point/normal, rather than assuming a fixed
    handedness or zero origin shift. A reversal negates both plan components.
    """
    old, new = piece_frame(before, ref), piece_frame(building, ref)
    if old is None or new is None:
        return
    inverse = dict(new, yaw_deg=-new['yaw_deg'])
    for item in building.get('items', []):
        h = item.get('host') or {}
        target = h.get('piece')
        if not isinstance(target, dict) or any(target.get(k) != ref.get(k) for k in ('kind', 'id', 'porch')):
            continue
        at, normal = piece_vector(old, h['at']), piece_vector(old, h['normal'])
        h['at'] = piece_vector(inverse, [old['origin'][i]+at[i]-new['origin'][i] for i in range(3)])
        h['normal'] = piece_vector(inverse, normal)
