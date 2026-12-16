"""Wall-hosted room fireplaces. Keep room_fireplaces.js in step with this file."""
from copy import deepcopy
import math
import re

from services import twin_porch_fireplaces as porch

OPS = ('add_fireplace', 'update_fireplace', 'delete_fireplace')
FIELDS = ('host', *porch.FIELDS)
CHOOSE_WALL = 'Choose a wall for the fireplace.'
NO_ROOM = 'Put the fireplace on a wall inside a room.'
OUTSIDE_WALL = 'A flush fireplace needs an outside wall; use Breast on inside walls.'
DOES_NOT_FIT = 'The fireplace does not fit on this wall.'
OPENING = 'The fireplace overlaps a door or window.'
OTHER_FIREPLACE = 'The fireplace overlaps another fireplace.'
EPS = porch.EPS


def room_fireplace(fp):
    return {**porch.porch_fireplace(fp), 'placement': 'flush' if (fp or {}).get('placement') == 'flush' else 'breast'}


def record_error(value):
    """Reuse the porch canonical form and validation, translating only the host."""
    if not isinstance(value, dict) or set(value) - set(FIELDS) - {'id'}:
        return 'Choose valid fireplace settings.'
    host = value.get('host')
    if (not isinstance(host, dict) or set(host) != {'wall', 'side'}
            or not isinstance(host.get('wall'), str) or host.get('side') not in ('left', 'right')):
        return CHOOSE_WALL
    if not porch._number(value.get('at')):
        return 'Choose a finite fireplace position.'
    if 'id' in value and (not isinstance(value['id'], str) or not re.fullmatch(r'fire:[0-9]+', value['id'])):
        return 'Choose a fireplace id like fire:0.'
    if 'placement' in value and value['placement'] not in ('breast', 'flush'):
        return 'Choose breast or flush for the fireplace.'
    canonical = {k: deepcopy(v) for k, v in value.items() if k not in ('host', 'id', 'at', 'placement')}
    canonical['at'] = [0, 0]
    if error := porch.record_error(canonical):
        return error
    canonical.pop('at')
    canonical.update(host=deepcopy(host), at=value['at'])
    if 'id' in value:
        canonical['id'] = value['id']
    if value.get('placement') == 'flush':
        canonical['placement'] = 'flush'
    value.clear()
    value.update(canonical)
    return None


def _line(building, wall):
    if isinstance(wall.get('joints'), list) and len(wall['joints']) == 2:
        points = {j['id']: j['at'] for j in building.get('joints', [])}
        if all(j in points for j in wall['joints']):
            return [points[j] for j in wall['joints']]
    return wall.get('from'), wall.get('to')


def _inside(polygon, point):
    from services.twin_blocks import _inside as inside
    return len(polygon) >= 3 and inside(polygon, *point)


def room_fireplace_frame(building, fp):
    host = fp.get('host') or {}
    if not isinstance(host, dict):
        return None
    wall = next((w for w in building.get('walls', []) if w.get('id') == host.get('wall')
                 and w.get('state') not in ('ghost', 'proposal') and w.get('kind') != 'separator'), None)
    if wall is None or host.get('side') not in ('left', 'right') or not porch._number(fp.get('at')):
        return None
    a, b = _line(building, wall)
    if a is None or b is None or (length := math.dist(a, b)) <= EPS:
        return None
    along = [(b[i] - a[i]) / length for i in (0, 1)]
    normal = [-along[1], along[0]]
    sign = 1 if host['side'] == 'left' else -1
    inward = [sign * n + 0 for n in normal]
    thickness = wall.get('thickness', 0)
    offset = 0
    if wall.get('exterior') and not wall.get('footprint') and not wall.get('joints'):
        # Match generator.wallNormal: legacy exterior lines are outside faces.
        mid = [(a[i] + b[i]) / 2 for i in (0, 1)]
        polys = [l['outline'] for l in building.get('levels', []) if l['id'] == wall.get('level') and l.get('outline')]
        if not polys:
            polys = [r.get('polygon', []) for r in building.get('rooms', [])
                     if r.get('level') == wall.get('level') and r.get('state') not in ('ghost', 'proposal')]
        positive_out = not any(_inside(p, [mid[i] - normal[i] * .1 for i in (0, 1)]) for p in polys)
        # outward = -normal when positive_out, +normal otherwise.
        offset = (1 if positive_out else -1) * thickness / 2
    face = [a[i] + along[i] * fp['at'] + normal[i] * (offset + sign * thickness / 2) for i in (0, 1)]
    probe = [face[i] + inward[i] * .25 for i in (0, 1)]
    room = next((r for r in building.get('rooms', []) if r.get('level') == wall.get('level')
                 and r.get('state') not in ('ghost', 'proposal') and _inside(r.get('polygon', []), probe)), None)
    level = next((l for l in building.get('levels', []) if l['id'] == wall.get('level')), None)
    def clear(point):
        widths = []
        for other in building.get('walls', []):
            if (other is wall or other.get('level') != wall.get('level')
                    or other.get('state') in ('ghost', 'proposal') or other.get('kind') == 'separator'):
                continue
            c, d = _line(building, other)
            if c is not None and d is not None and min(math.dist(point, c), math.dist(point, d)) <= EPS:
                other_length = math.dist(c, d)
                if other_length <= EPS or abs(along[0] * (d[1]-c[1]) - along[1] * (d[0]-c[0])) / other_length <= 1e-4:
                    continue
                widths.append(other.get('thickness', 0) / 2)
        return max(widths, default=0)
    parsed = room_fireplace(fp)
    return dict(wall=wall, room=room, level=level, a=list(a), b=list(b), along=along, inward=inward,
                face=face, length=length, depth_ft=parsed['depth_ft'] if parsed['placement'] == 'breast' else 0,
                floor=(level or {}).get('elevation', 0) + (room or {}).get('floor_offset_ft', 0),
                exterior=wall.get('exterior', False), placement=parsed['placement'], start=clear(a), end=length-clear(b))


def _obstacles(building, fp, frame):
    """Blocked intervals; touching ends remain legal. Ignore lost records."""
    for opening in building.get('openings', []):
        if (opening.get('wall') == frame['wall']['id'] and opening.get('state') not in ('ghost', 'proposal')
                and all(porch._number(opening.get(k)) for k in ('at', 'width', 'sill'))
                and (frame['placement'] == 'flush' or opening.get('sill', 0) < (frame['level'] or {}).get('ceiling', 0))):
            yield opening['at'] - opening['width']/2, opening['at'] + opening['width']/2, OPENING
    for other in building.get('fireplaces', []):
        if other is fp or fp.get('id') is not None and other.get('id') == fp['id'] or other.get('state') in ('ghost', 'proposal'):
            continue
        host = other.get('host') or {}
        if isinstance(host, dict) and host.get('wall') == frame['wall']['id'] and (frame['placement'] == 'flush'
                or room_fireplace(other)['placement'] == 'flush' or host.get('side') == fp['host']['side']):
            if porch._number(other.get('at')):
                half = room_fireplace(other)['width_ft'] / 2
                yield other['at'] - half, other['at'] + half, OTHER_FIREPLACE


def room_fireplace_error(building, fp):
    frame = room_fireplace_frame(building, fp)
    if frame is None:
        return CHOOSE_WALL
    if frame['room'] is None:
        return NO_ROOM
    if frame['placement'] == 'flush' and not frame['exterior']:
        return OUTSIDE_WALL
    half = room_fireplace(fp)['width_ft'] / 2
    lo, hi = fp['at'] - half, fp['at'] + half
    if lo < frame['start'] - EPS or hi > frame['end'] + EPS:
        return DOES_NOT_FIT
    for start, end, words in _obstacles(building, fp, frame):
        if min(end, hi) > max(start, lo) + 1e-9:
            return words
    return None


def default_room_fireplace_at(building, wall, side='left', width=porch.WIDTH_FT[2], placement='breast'):
    wall = wall.get('id') if isinstance(wall, dict) else wall
    fp = dict(host=dict(wall=wall, side=side), at=0, width_ft=width, placement=placement)
    frame = room_fireplace_frame(building, fp)
    if frame is None:
        return None
    intervals = sorted((lo, hi) for lo, hi, _ in _obstacles(building, fp, frame))
    cursor, best = frame['start'], None
    for start, end in [*intervals, (frame['end'], frame['end'])]:
        stop = min(start, frame['end'])
        if stop-cursor >= width-EPS and (best is None or stop-cursor > best[0]):
            at = (cursor+stop)/2
            if room_fireplace_error(building, {**fp, 'at': at}) is None:
                best = stop-cursor, at
        cursor = max(cursor, end)
    return best[1] if best else None


def next_id(building):
    used = {f.get('id') for f in building.get('fireplaces', [])}
    n = 0
    while f'fire:{n}' in used:
        n += 1
    return f'fire:{n}'


def validate_target(model, op):
    building = next((b for b in model['buildings'] if b['id'] == op.get('building')), None)
    if building is None:
        porch._fail('That building is missing.')
    index = None
    if op['op'] != OPS[0]:
        index = next((i for i, f in enumerate(building.get('fireplaces', [])) if f.get('id') == op.get('fireplace')), None)
        if index is None:
            porch._fail('That fireplace is missing.')
    return building, index


def apply_op(model, op, actor='person'):
    from services.twin_model import CAPS
    from services.twin_model_ops import _person
    building, index = validate_target(model, op)
    records = deepcopy(building.get('fireplaces', []))
    kind, adding = op['op'], op['op'] == OPS[0]
    if kind == OPS[2]:
        records.pop(index)
    else:
        if kind == OPS[1] and not any(k in op for k in FIELDS):
            porch._fail('Choose fireplace settings to change.')
        if adding and len(records) >= CAPS['fireplaces']:
            porch._fail('A building can have at most 40 fireplaces.')
        record = {} if adding else {k: deepcopy(v) for k, v in records[index].items() if k in (*FIELDS, 'id')}
        record.update({k: deepcopy(op[k]) for k in FIELDS if k in op})
        if adding:
            record.update(id=op.get('id') if op.get('id') is not None else next_id(building),
                          host=deepcopy(op.get('host') if op.get('host') is not None else
                                        dict(wall=op.get('wall'), side=op.get('side') if op.get('side') is not None else 'left')))
            if any(f.get('id') == record['id'] for f in records):
                porch._fail('That fireplace id is already in use.')
        defaulting = adding and record.get('at') is None
        if defaulting:
            record['at'] = 0
        if error := record_error(record):
            porch._fail(error)
        if (adding or 'model' in op) and record.get('model') and (error := porch.model_error(record['model'])):
            porch._fail(error)
        if defaulting:
            record['at'] = default_room_fireplace_at(building, record['host']['wall'], record['host']['side'],
                                                    room_fireplace(record)['width_ft'], room_fireplace(record)['placement'])
            if record['at'] is None:
                # Give the most useful structural refusal before the no-gap refusal.
                frame = room_fireplace_frame(building, {**record, 'at': 0})
                record['at'] = frame['length']/2 if frame else 0
                porch._fail(room_fireplace_error(building, record) or DOES_NOT_FIT)
        if error := room_fireplace_error(building, record):
            porch._fail(error)
        if adding:
            _person(record)
            records.append(record)
        else:
            # Keep provenance and user-authored metadata; clear normalization's ghost.
            prior = records[index]
            prior = {k: v for k, v in prior.items() if k not in (*FIELDS, 'id', 'state', 'why', 'ghost_by', 'normalize_why')}
            record.update(prior)
            _person(record)
            records[index] = record
    building['fireplaces'] = records
    return dict(zip(OPS, ('Added the fireplace.', 'Changed the fireplace.', 'Removed the fireplace.')))[kind]


def normalize(building, notes):
    from services import twin_model
    if 'fireplaces' not in building:
        return
    records = twin_model._list(building, 'fireplaces', notes, 'fireplace')
    for record in records:
        value = {k: deepcopy(v) for k, v in record.items() if k in (*FIELDS, 'id')}
        error = record_error(value)
        if not error:
            for key in FIELDS:
                record.pop(key, None)
            record.update(value)
            error = room_fireplace_error(building, record)
        if error:
            if record.get('state') != 'ghost' or record.get('ghost_by') == 'normalize':
                record.update(state='ghost', ghost_by='normalize', why=error, normalize_why=error)
            notes.append(f"Fireplace {record['id']}: {error}")
        elif record.get('ghost_by') == 'normalize':
            record['state'] = 'settled'
            record.pop('ghost_by', None)
            own = record.pop('normalize_why', None)
            if record.get('why') == own:
                record.pop('why', None)
