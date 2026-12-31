"""Compatibility boundary between flat reads and the connected house model."""

from collections import defaultdict
from copy import deepcopy
import math

from services import twin_joints, twin_model, twin_model_graph as graph
from services import twin_model_hosts as hosts, twin_model_roofs as roofs, twin_plan
from services import twin_porches, twin_terrain
from services.twin_model_supports import (
    ROOF_FIELDS, CHOICE_FIELDS, carry_fields, edge_pairs, is_supported, _edge_rows, _matching_edge,
)


_EPS = 1e-6
_READ_WELD = .1 + _EPS
_ROOM_CLOSURES = ('rooms', 'migration', 'rooms_verify', 'rooms_corner')
_SEPARATOR = 'I added an invisible wall here to keep two rooms apart; check it.'


def _migrate_extensions(value):
    for building in value.get('buildings', []):
        roof = building.get('roof', {})
        for extensions in (building.get('extensions', []), roof.get('extensions', []) if isinstance(roof, dict) else []):
            if isinstance(extensions, list) and any(isinstance(e, dict) and e.get('kind') in ('awning', 'shed_continuation') for e in extensions):
                from services.twin_awning_migration import migrate_awnings
                return migrate_awnings(value)
    return value, []


def _person(piece):
    return piece.get('src', {}).get('person') is True


def _segments(poly):
    return zip(poly, poly[1:] + poly[:1])


def _line(wall, joints):
    return [joints[j] for j in wall['joints']]


def _flat_wall(wall, joints):
    return {**deepcopy(wall), 'from': list(joints[wall['joints'][0]]),
            'to': list(joints[wall['joints'][1]])}


def _near_wall(a, b):
    return min(max(math.dist(a['from'], b['from']), math.dist(a['to'], b['to'])),
               max(math.dist(a['from'], b['to']), math.dist(a['to'], b['from']))) <= 1


def _wall_overlap(a, b):
    p, q = a['from'], a['to']
    length = math.dist(p, q)
    if length <= _EPS:
        return False
    direction = [(q[i] - p[i]) / length for i in (0, 1)]
    ends = [b['from'], b['to']]
    if any(abs((r[0] - p[0]) * direction[1] - (r[1] - p[1]) * direction[0]) >= 1
           for r in ends):
        return False
    lo, hi = sorted(sum((r[i] - p[i]) * direction[i] for i in (0, 1)) for r in ends)
    return min(length, hi) - max(0, lo) > length / 2


def _proposal(building, kind, piece, against):
    piece = deepcopy(piece)
    piece['id'] = piece['id'].removesuffix(':proposal') + ':proposal'
    piece['state'] = 'proposal'
    proposal = {'id': piece['id'], 'kind': kind, 'against': against['id'], 'piece': piece}
    if proposal not in building['proposals']:
        building['proposals'].append(proposal)


def _wall_slice(wall, lo, hi):
    part = deepcopy(wall)
    for key, t in (('from', lo), ('to', hi)):
        part[key] = [wall['from'][i] + (wall['to'][i] - wall['from'][i]) * t for i in (0, 1)]
    return part


def _walls(building, incoming, previous, replaced, *, preserve_read_perimeter=False):
    old_joints = {j['id']: j['at'] for j in previous.get('joints', [])}
    # A person's piece that arrives still marked as theirs is the caller's own
    # version of it (a build carries it through a new frame or level names):
    # it is pinned as it arrives. Only reads are checked against it.
    mine = [deepcopy(w) for w in incoming if _person(w)]
    ids = {w['id'] for w in mine}
    pinned = mine + [_flat_wall(w, old_joints) for w in previous.get('walls', [])
                     if _person(w) and w['id'] not in ids]
    old_walls = [_flat_wall(w, old_joints) for w in previous.get('walls', [])]
    perimeter = [w for w in incoming if w.get('state') != 'ghost'
                 and w.get('src', {}).get('step') == 'draft'
                 and (w.get('exterior') or w.get('role') == 'roof_bounded')]
    live = []
    for wall in incoming:
        if _person(wall):
            continue
        if (preserve_read_perimeter and wall.get('src', {}).get('step', '').startswith('draft_rooms')
                and (wall.get('exterior') or wall.get('role') == 'roof_bounded')):
            anchors = [w for w in perimeter if w['level'] == wall['level']]
            if anchors:
                if _coverage(wall['from'], wall['to'], anchors, wall['level'], tolerance=.05, min_gap=.05):
                    anchor = min(anchors, key=lambda w: sum(math.dist(wall[k], twin_joints._project(
                        wall[k], w, segment=True)) for k in ('from', 'to')))
                    _proposal(building, 'wall', wall, anchor)
                continue
        old = next((w for w in old_walls if w['id'] == wall['id']), None)
        # Before R37 every migration separator was flagged at creation.
        if old and old.get('kind') == 'separator' and old.get('flagged',
                old.get('src', {}).get('step') == 'migration'):
            wall['flagged'] = True
        same_level = [p for p in pinned if p['level'] == wall['level']]
        exact = next((p for p in same_level if p['id'] == wall['id']), None)
        siblings = [w for w in old_walls if w['level'] == wall['level']
                    and w['id'].split('~')[0] == wall['id'].split('~')[0]]
        if exact and len(siblings) == 1:
            replaced.append(wall)
            if not _near_wall(wall, exact):
                _proposal(building, 'wall', wall, exact)
            continue
        identity = [p for p in same_level if p['id'].split('~')[0] == wall['id'].split('~')[0]]
        if exact:
            identity = [exact] + [p for p in identity if p is not exact]
        if identity:
            length2 = math.dist(wall['from'], wall['to']) ** 2
            cuts = []
            for person in identity:
                ends = sorted(sum((r[i] - wall['from'][i]) * (wall['to'][i] - wall['from'][i])
                                  for i in (0, 1)) / length2 for r in (person['from'], person['to']))
                lo, hi = max(0, ends[0]), min(1, ends[1])
                if hi - lo <= _EPS:
                    continue
                part = _wall_slice(wall, lo, hi)
                replaced.append(part)
                cuts.append((lo, hi))
                if not _near_wall(part, person):
                    _proposal(building, 'wall', part, person)
            end = 0
            for lo, hi in sorted(cuts) + [(1, 1)]:
                if lo - end > _EPS:
                    part = _wall_slice(wall, end, lo)
                    sibling = next((w for w in old_walls if not _person(w) and w['level'] == part['level']
                                    and w['id'].split('~')[0] == part['id'].split('~')[0]
                                    and _near_wall(part, w)), None)
                    if sibling:
                        part['id'] = sibling['id']
                    elif any(p['id'] == part['id'] for p in pinned + live):
                        suffix = 2
                        while any(p['id'] == f"{wall['id']}~{suffix}" for p in pinned + live):
                            suffix += 1
                        part['id'] = f"{wall['id']}~{suffix}"
                    live.append(part)
                end = max(end, hi)
            continue
        if any(_near_wall(wall, p) for p in same_level):
            continue
        against = next((p for p in same_level if _wall_overlap(wall, p)), None)
        if against is not None:
            _proposal(building, 'wall', wall, against)
            replaced.append(wall)
        else:
            live.append(wall)
    walls = pinned + live
    # Reuse closure walls across raw reads, including their migration identities.
    for wall in previous.get('walls', []):
        if wall.get('kind') != 'separator' or any(w['id'] == wall['id'] for w in walls):
            continue
        piece = _flat_wall(wall, old_joints)
        if piece.get('src', {}).get('step') == 'migration':
            piece.setdefault('flagged', True)
        if _coverage(piece['from'], piece['to'], walls, piece['level']):
            walls.append(piece)
    return walls


def _coverage(a, b, walls, level, *, tolerance=1, min_gap=1):
    """Intervals along a stored edge covered by the union of nearby walls."""
    length = math.dist(a, b)
    if length <= _EPS:
        return []
    ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
    intervals = []
    for wall in walls:
        if wall['level'] != level or wall.get('state') == 'ghost' or twin_joints.tentative_tile_wall(wall):
            continue
        p, q = wall['from'], wall['to']
        px, py, qx, qy = p[0] - a[0], p[1] - a[1], q[0] - a[0], q[1] - a[1]
        if max(abs(px * uy - py * ux), abs(qx * uy - qy * ux)) > tolerance + _EPS:
            continue
        lo, hi = sorted((px * ux + py * uy, qx * ux + qy * uy))
        if hi > 0 and lo < length:
            intervals.append((max(0, lo), min(length, hi)))
    uncovered, end = [], 0
    for lo, hi in sorted(intervals):
        if lo - end > _EPS:
            uncovered.append((end, lo))
        end = max(end, hi)
    if length - end > _EPS:
        uncovered.append((end, length))
    # An end gap shorter than the weld tolerance is already within a foot of
    # the covering segment. A wholly uncovered short edge still needs a wall.
    return [(lo, hi) for lo, hi in uncovered
            if hi - lo > _EPS and (hi - lo >= min_gap or not intervals)]


def _displace_derived(rooms):
    """A read or person room laid over a Room the model only derived takes
    that region: the derived record would otherwise claim it by its joint
    cycle and park the named room in an unclosed flag."""
    named = [r for r in rooms if not twin_model.derived_room(r)
             and r.get('state') not in ('ghost', 'proposal') and twin_plan._polygon(r.get('polygon'))]
    kept = []
    for room in rooms:
        if twin_model.derived_room(room) and twin_plan._polygon(room.get('polygon')):
            area = twin_model._area(room['polygon'])
            if any(other.get('level') == room.get('level')
                   and twin_model._overlap(room['polygon'], other['polygon']) > area / 2
                   for other in named):
                continue
        kept.append(room)
    return kept


def _separators(building, walls, rooms, *, migration, replaced=(), usable_gaps=None):
    rooms = [r for r in rooms if r.get('state') not in ('ghost', 'proposal')
             and twin_plan._polygon(r.get('polygon'))]
    boundaries = [{'level': r['level'], 'from': a, 'to': b}
                  for r in rooms for a, b in _segments(r['polygon'])]
    # Old automatic closures have no purpose once their read rooms disappear.
    if usable_gaps is None:
        walls[:] = [w for w in walls if w.get('kind') != 'separator'
                    or _person(w) or w.get('src', {}).get('step') not in (*_ROOM_CLOSURES, 'porch')
                    or (w.get('src', {}).get('step') == 'rooms_corner' and any(
                        b['level'] == w['level'] and any(math.dist(p, q) <= _EPS for p in (b['from'], b['to'])
                                                       for q in (w['from'], w['to'])) for b in boundaries))
                    or not _coverage(w['from'], w['to'], boundaries, w['level'])]
    ids = {w['id'] for w in walls}
    added = {}
    for room in rooms:
        if twin_model.derived_room(room):
            # Invisible walls keep read and named rooms; a Room the model only
            # derived goes with the walls that made it.
            continue
        for a, b in _segments(room['polygon']):
            length = math.dist(a, b)
            gaps = (_coverage(a, b, walls + list(replaced), room['level']) if usable_gaps is None
                    else usable_gaps(a, b, room['level']))
            for lo, hi in gaps:
                ends = [[a[i] + (b[i] - a[i]) * t / length for i in (0, 1)] for t in (lo, hi)]
                wid = f'separator-{len(ids) + 1}'
                while wid in ids:
                    wid += ':'
                ids.add(wid)
                wall = {'id': wid, 'level': room['level'], 'from': ends[0], 'to': ends[1],
                        'kind': 'separator', 'thickness': 0, 'exterior': False,
                        'src': {'sheet': '', 'page': 0,
                                'step': 'porch' if room.get('kind') == 'porch' else 'migration' if migration else 'rooms'},
                        'height': next(l['ceiling'] for l in building['levels'] if l['id'] == room['level'])}
                walls.append(wall)
                if room.get('kind') != 'porch':
                    neighbours = [r for r in rooms if r is not room and r['level'] == room['level']
                                  and any(not _coverage(*ends, [{'level': room['level'], 'from': p, 'to': q}],
                                                        room['level']) for p, q in _segments(r['polygon']))]
                    names = [room.get('name', 'Room'), neighbours[0].get('name', 'Room') if neighbours else 'Room']
                    text = (_SEPARATOR if 'Room' in names else
                            f'I added an invisible wall here to keep the {names[0]} and the {names[1]} apart; check it.')
                    wall['flagged'] = True
                    added.setdefault(room['level'], []).append((wall, text))
    for lid, pieces in added.items():
        wall, text = pieces[0]
        if len(pieces) > 1:
            name = next(l.get('name') or 'same floor' for l in building['levels'] if l['id'] == lid)
            text = f'I added {len(pieces)} invisible walls on the {name} to keep rooms apart; check them.'
        building['flags'].append({'level': lid, 'at': [(a + b) / 2 for a, b in zip(wall['from'], wall['to'])],
                                  'text': text, 'piece': wall['id'],
                                  'separators': [w['id'] for w, _ in pieces]})


def _meets(p, q, a, b):
    """Segments pq and ab touch or cross."""
    def side(o, s, t):
        value = (s[0] - o[0]) * (t[1] - o[1]) - (s[1] - o[1]) * (t[0] - o[0])
        return 0 if abs(value) <= _EPS else (1 if value > 0 else -1)
    def within(o, s, t):
        return all(min(o[i], s[i]) - _EPS <= t[i] <= max(o[i], s[i]) + _EPS for i in (0, 1))
    d1, d2, d3, d4 = side(a, b, p), side(a, b, q), side(p, q, a), side(p, q, b)
    if d1 * d2 < 0 and d3 * d4 < 0:
        return True
    return ((d1 == 0 and within(a, b, p)) or (d2 == 0 and within(a, b, q))
            or (d3 == 0 and within(p, q, a)) or (d4 == 0 and within(p, q, b)))


def _parallel(wall, other):
    a, b = ([w['to'][i] - w['from'][i] for i in (0, 1)] for w in (wall, other))
    length = math.hypot(*a) * math.hypot(*b)
    return length > _EPS and abs(sum(x * y for x, y in zip(a, b))) >= .99 * length


def _parallel_offset(wall, other):
    return (_parallel(wall, other)
            and math.dist(wall['from'], twin_joints._project(wall['from'], other)) > graph._TOL)


def _rounding_at_joint(point, wall, end):
    """Allow a saved joint's decimal rounding without undoing a rooms datum."""
    foot = twin_joints._project(point, wall)
    off = math.dist(point, foot)
    if off <= _EPS:
        return True
    far = wall['to' if end == 'from' else 'from']
    # Each end can use at most a quarter degree of angular budget. Keep the
    # rounding allowance small even on long walls.
    return off <= min(.004, .004 * math.dist(foot, far))


def _crossing_landing(point, wall, other):
    start, finish = other['from'], other['to']
    axis = graph._delta(wall['from'], wall['to'])
    span = graph._delta(start, finish)
    if abs(graph._cross(axis, span)) <= _EPS * math.hypot(*axis) * math.hypot(*span):
        return None
    landing = graph._intersection(point, axis, start, span)
    if twin_joints._touches_wall(landing, [other], _EPS):
        return landing
    return None


def _backs_along_wall(point, landing, wall):
    far = max((wall['from'], wall['to']), key=lambda end: math.dist(point, end))
    return (math.dist(landing, twin_joints._project(landing, wall)) <= _EPS
            and sum(a * b for a, b in zip(graph._delta(point, landing), graph._delta(point, far))) > _EPS)


def _crossing_hits(point, wall, solids):
    hits = []
    for other in solids:
        if other is not wall and (landing := _crossing_landing(point, wall, other)) is not None:
            distance = math.dist(point, landing)
            if distance <= 1 + _EPS:
                hits.append((distance, landing))
    return hits


def _near_segment(point, wall, distance):
    x, y = point
    (ax, ay), (bx, by) = wall['from'], wall['to']
    return (min(ax, bx) - distance <= x <= max(ax, bx) + distance
            and min(ay, by) - distance <= y <= max(ay, by) + distance)


def _touches_other(point, wall, solids, tolerance):
    return any(other is not wall and _near_segment(point, other, tolerance)
               and twin_joints._touches_wall(point, [other], tolerance) for other in solids)


def _trim_read_overshoots(walls, openings, old_openings):
    """Trim free read tails before closing rooms or making connectors."""
    solids = {}
    for wall in walls:
        if (wall.get('kind') != 'separator' and wall.get('state') != 'ghost'
                and not twin_joints.tentative_tile_wall(wall)):
            solids.setdefault(wall['level'], []).append(wall)
    hosted = {}
    for opening in openings:
        hosted.setdefault(opening.get('wall'), []).append(opening)
    protected = {o.get('wall') for o in openings + old_openings if _person(o)}
    for group in solids.values():
        for wall in group:
            if (wall.get('exterior') or _person(wall) or wall['id'] in protected
                    or not wall.get('src', {}).get('step', '').startswith('draft_rooms')):
                continue
            cuts = {}
            for end in ('from', 'to'):
                point = wall[end]
                if _touches_other(point, wall, group, _EPS) or any(
                        other is not wall and math.dist(point, other[key]) <= 1 + _EPS
                        and not _touches_other(other[key], other, group, _EPS)
                        for other in group for key in ('from', 'to')):
                    continue
                hits = [(distance, landing) for distance, landing in _crossing_hits(point, wall, group)
                        if graph._interior_parameter(landing, wall['from'], wall['to'], tolerance=_EPS) is not None]
                if not hits:
                    continue
                cuts[end] = min(hits)
            length = math.dist(wall['from'], wall['to'])
            start, a = cuts.get('from', (0, wall['from']))
            tail, b = cuts.get('to', (0, wall['to']))
            fixtures = hosted.get(wall['id'], [])
            if start + tail >= length - _EPS or any(
                    o['at'] - o['width'] / 2 < start - _EPS
                    or o['at'] + o['width'] / 2 > length - tail + _EPS for o in fixtures):
                continue
            wall['from'], wall['to'] = a, b
            for opening in fixtures:
                opening['at'] -= start


def _weld_read_tips(solids, open_tip, tip_cache):
    """Close inch-scale gaps, preferring joins on the original wall lines."""
    tips = [(wall, end) for wall in solids if not _person(wall) and not wall.get('exterior')
            for end in ('from', 'to') if open_tip(wall, end)]
    originals = {w['id']: dict(w) for w, _ in tips}
    pairs = []
    for i, (wall, end) in enumerate(tips):
        for j, (other, key) in enumerate(tips[:i]):
            if wall is other or math.dist(wall[end], other[key]) > _READ_WELD:
                continue
            axis, span = (graph._delta(w['from'], w['to']) for w in (wall, other))
            if abs(graph._cross(axis, span)) > _EPS * math.hypot(*axis) * math.hypot(*span):
                point = graph._intersection(wall[end], axis, other[key], span)
            elif math.dist(wall[end], twin_joints._project(wall[end], other)) <= _EPS:
                point = [(a + b) / 2 for a, b in zip(wall[end], other[key])]
            else:
                continue
            distance = max(math.dist(wall[end], point), math.dist(other[key], point))
            if distance <= _READ_WELD:
                pairs.append((distance, i, j, point))
    joined = set()
    for _, i, j, point in sorted(pairs):
        if i in joined or j in joined:
            continue
        if all(twin_joints.keeps_direction(originals[w['id']], [point if k == end else w[k] for k in ('from', 'to')])
               for w, end in (tips[i], tips[j])):
            for w, end in (tips[i], tips[j]):
                w[end] = point
            joined.update((i, j))
    tip_cache.clear()

    moves = []
    for wall in solids:
        if _person(wall) or wall.get('exterior'):
            continue
        ends = [wall['from'], wall['to']]
        for index, end in enumerate(('from', 'to')):
            tip = ends[index]
            if not open_tip(wall, end):
                continue
            hits = []
            for other in solids:
                if other is wall or not _near_segment(tip, other, _READ_WELD) or _parallel_offset(wall, other):
                    continue
                crossing = _crossing_landing(tip, wall, other)
                nearest = twin_joints._project(tip, other, segment=True)
                for priority, point in enumerate((crossing, nearest)):
                    if point is None:
                        continue
                    distance = math.dist(tip, point)
                    proposed = list(ends)
                    proposed[index] = point
                    if (distance <= _READ_WELD and twin_joints.keeps_direction(wall, proposed)
                            and not _backs_along_wall(tip, point, wall)):
                        hits.append((priority, distance, point))
            if hits:
                ends[index] = min(hits)[2]
        if twin_joints.keeps_direction(originals.get(wall['id'], wall), ends):
            moves.append((wall, ends))
    for wall, ends in moves:
        wall['from'], wall['to'] = ends


def _land_rounded_tips(walls, points, pinned):
    """Land rounded T joints, including those shared with another arm or closure."""
    live = [w for w in walls if w.get('state') != 'ghost' and not twin_joints.tentative_tile_wall(w)]
    fixed = pinned | {j for w in walls if _person(w) or w.get('exterior') for j in w['joints']}
    users = defaultdict(list)
    for wall in live:
        if wall['kind'] != 'separator':
            for jid in wall['joints']:
                users[jid].append(wall)
    retired = set()
    for _ in range(4):
        solids = [{**w, 'from': points[w['joints'][0]], 'to': points[w['joints'][1]]}
                  for w in live if w['kind'] != 'separator']
        landings = defaultdict(list)
        for jid in users:
            if jid in fixed:
                continue
            tip = points[jid]
            hits = []
            for other in solids:
                if jid in other['joints'] or not _near_segment(tip, other, _EPS):
                    continue
                if graph._interior_parameter(tip, other['from'], other['to'], tolerance=_EPS) is None:
                    continue
                point = twin_joints._project(tip, other, segment=True)
                distance = math.dist(point, tip)
                if distance <= _EPS:
                    hits.append((distance, other['id'], point))
            if hits:
                _, carrier, point = min(hits)
                landings[carrier].append((jid, point))

        moves, welds = {}, {}
        for tips in landings.values():
            for index, (jid, point) in enumerate(tips):
                if jid in welds:
                    continue
                for other, landing in tips[index + 1:]:
                    # Independent rounding can put the two arms up to twice
                    # the landing tolerance apart on the same carrier.
                    if (other in welds or math.dist(points[jid], points[other]) > 2 * _EPS
                            or any(other in w['joints'] for w in users[jid])):
                        continue
                    midpoint = [(a + b) / 2 for a, b in zip(point, landing)]
                    if all(math.dist(points[j], midpoint) <= 2 * _EPS for j in (jid, other)):
                        welds[other] = jid
                        point = midpoint
                        break
                if math.dist(points[jid], point) > graph._EPS:
                    moves[jid] = point
        if not moves and not welds:
            break
        for wall in solids:
            pair = [welds.get(j, j) for j in wall['joints']]
            ends = [moves.get(j, points[j]) for j in pair]
            if not twin_joints.keeps_direction(wall, ends):
                for jid in pair:
                    moves.pop(jid, None)
                for jid in wall['joints']:
                    welds.pop(jid, None)
        if not moves and not welds:
            break
        for jid, point in moves.items():
            points[jid][:] = point
        if welds:
            for wall in walls:
                wall['joints'] = [welds.get(j, j) for j in wall['joints']]
            walls[:] = [wall for wall in walls if wall['joints'][0] != wall['joints'][1]]
            for old in welds:
                points.pop(old)
            retired.update(welds)
            live = [wall for wall in live if wall['joints'][0] != wall['joints'][1]]
            users = defaultdict(list)
            for wall in live:
                if wall['kind'] != 'separator':
                    for jid in wall['joints']:
                        users[jid].append(wall)
    return retired


def _join_read_closures(group, closures):
    """Carry read T-junctions to the intersection of their settled lines."""
    moves = []
    for wall, read, _ in closures:
        ends = []
        for key in ('from', 'to'):
            tip = read[key]
            hits = []
            for other, original, _ in closures:
                if (other is wall or _parallel(wall, other) or not _near_segment(tip, original, _EPS)
                        or not twin_joints._touches_wall(tip, [original], _EPS)):
                    continue
                axis = graph._delta(wall['from'], wall['to'])
                span = graph._delta(other['from'], other['to'])
                point = graph._intersection(wall[key], axis, other['from'], span)
                if math.dist(tip, point) > math.sqrt(2) + _EPS:
                    continue
                # Prefer the shifted boundary at a T where two near-parallel
                # spans start on the same read line.
                hits.append((not twin_joints._touches_wall(point, [other], _EPS), math.dist(wall[key], point), point))
            ends.append(min(hits)[2] if hits else wall[key])
        if twin_joints.keeps_direction(wall, ends):
            moves.append((wall, ends))
    for wall, ends in moves:
        wall['from'], wall['to'] = ends

    used = {wall['id'] for wall in group}
    for wall, read, far in closures:
        if far is None:
            continue
        key = ('from', 'to')[far]
        point, corner = wall[key], read[key]
        if math.dist(point, corner) <= _EPS:
            continue
        # Follow the settled cross wall back to the read datum if the T
        # itself moved. A diagonal jog here could enclose a tiny triangle.
        axis = graph._delta(read['from'], read['to'])
        normal = [-axis[1], axis[0]]
        landing = graph._intersection(point, normal, read['from'], axis)
        if math.dist(landing, corner) > _EPS:
            if _touches_other(landing, wall, group, _EPS):
                corner = landing
            elif _touches_other(point, wall, group, _EPS):
                continue
        if not _touches_other(corner, wall, group, _EPS):
            continue  # A dangling return creates a false missing-wall flag.
        if not _coverage(point, corner, group, wall['level'], tolerance=_EPS, min_gap=_EPS):
            continue
        wid = f"{wall['id']}:corner"
        while wid in used:
            wid += ':'
        used.add(wid)
        group.append({**wall, 'id': wid, 'from': point, 'to': corner,
                      'src': {**wall['src'], 'step': 'rooms_corner'}})


def _network(building, walls, previous, *, read_closures=False, preserve_directions=False):
    """Weld per storey, reserving previous identities and all pinned positions."""
    previous_joints = previous.get('joints', [])
    old_walls = {w['id']: w for w in previous.get('walls', [])}
    pinned = {j for w in previous.get('walls', []) if _person(w) for j in w['joints']}
    pinned.update(j['id'] for j in previous_joints if _person(j))
    live_tiles = {w['id'] for w in walls if w.get('src', {}).get('step', '').startswith('draft_tiles-')}
    retired_tile_joints, retained_joints = set(), set()
    tentative_joints, confirmed_joints = set(), set()
    for wall in old_walls.values():
        (tentative_joints if twin_joints.tentative_tile_wall(wall) else confirmed_joints).update(wall['joints'])
        if wall['id'] not in live_tiles and wall.get('src', {}).get('step', '').startswith('draft_tiles-'):
            retired_tile_joints.update(wall['joints'])
        else:
            retained_joints.update(wall['joints'])
    correctable_joints = retired_tile_joints - retained_joints
    tentative_joints -= confirmed_joints
    closure_joints = {j for w in old_walls.values() if read_closures and w.get('kind') == 'separator'
                      and w.get('src', {}).get('step') in (*_ROOM_CLOSURES, 'joint') for j in w['joints']}
    used = {j['id'] for j in previous_joints}
    building['joints'], building['walls'] = [], []
    counter = 0
    for level in building['levels']:
        lid = level['id']
        group = [w for w in walls if w['level'] == lid]
        keep_lines = preserve_directions and any(w.get('src', {}).get('step', '').startswith('draft_rooms')
                                                 and w.get('state') != 'ghost' for w in group)
        if keep_lines:
            group = [dict(w) for w in group]

        def room_closure(wall):
            return (read_closures and wall.get('kind') == 'separator'
                    and wall.get('src', {}).get('step') in _ROOM_CLOSURES)

        solids = [w for w in group if w.get('kind') != 'separator' and w.get('state') != 'ghost'
                  and not twin_joints.tentative_tile_wall(w)]

        tip_cache = {}

        def open_tip(wall, end):
            key = (wall['id'], end)
            if key not in tip_cache:
                tip_cache[key] = not _touches_other(wall[end], wall, solids, _EPS if keep_lines else graph._TOL)
            return tip_cache[key]

        def nearest(point, wall, carriers, *, short_only=False, skip_open_tips=False, keep_offsets=False):
            hits = []
            for other in carriers:
                if other is wall or not _near_segment(point, other, 1 + _EPS):
                    continue
                a, b = other['from'], other['to']
                if short_only and _meets(wall['from'], wall['to'], a, b):
                    continue  # an overshoot already crosses it (R15)
                length2 = sum((b[t] - a[t]) ** 2 for t in (0, 1))
                if length2 <= _EPS:
                    continue
                at = max(0, min(1, sum((point[t] - a[t]) * (b[t] - a[t]) for t in (0, 1)) / length2))
                q = [a[t] + at * (b[t] - a[t]) for t in (0, 1)]
                distance = math.dist(point, q)
                if distance > 1 + _EPS:
                    continue
                if keep_offsets and _parallel_offset(wall, other):
                    continue
                if skip_open_tips and at in (0, 1) and open_tip(other, 'from' if at == 0 else 'to'):
                    continue
                hits.append((distance, q))
            return min(hits) if hits else None

        if keep_lines:
            _weld_read_tips(solids, open_tip, tip_cache)
            tip_cache.clear()

        # Separator ends on the interior of an existing wall need a T-joint,
        # rather than a second, almost parallel room boundary.
        closures = []
        for wall in group:
            step = wall.get('src', {}).get('step')
            if wall.get('kind') != 'separator' or _person(wall) or step in ('rooms_verify', 'rooms_corner') or (
                    read_closures and step == 'joint'):
                continue
            ends = [wall['from'], wall['to']]
            read_ends = ends
            far = None
            if keep_lines and room_closure(wall):
                # Carry an invisible continuation onto the nearby solid's
                # datum. Both ends move together, even at a perimeter T.
                options = [w for w in solids if _parallel(wall, w)
                           and min(math.dist(p, w[key]) for p in ends for key in ('from', 'to')) <= 1 + _EPS]
                if options:
                    carrier = min(options, key=lambda w: max(math.dist(p, twin_joints._project(p, w)) for p in ends))
                    projected = [twin_joints._project(p, carrier) for p in ends]
                    if (graph._TOL - _EPS <= max(math.dist(p, q) for p, q in zip(ends, projected)) <= 1 + _EPS
                            and twin_joints.keeps_direction(wall, projected)):
                        far = max(range(2), key=lambda k: math.dist(
                            ends[k], twin_joints._project(ends[k], carrier, segment=True)))
                        ends = projected
            adjusted = list(ends)
            for k in (0, 1):
                line = {**wall, 'from': ends[0], 'to': ends[1]}
                hit = nearest(ends[k], wall, solids, skip_open_tips=room_closure(wall))
                if keep_lines and room_closure(wall):
                    joints = _crossing_hits(ends[k], line, solids)
                    if joints:
                        hit = min(joints)
                    elif hit and hit[0] > graph._TOL:
                        hit = None
                if hit and (not keep_lines or room_closure(wall) or twin_joints._touches_wall(hit[1], [line], _EPS)):
                    adjusted[k] = hit[1]
            if sum(a * b for a, b in zip(graph._delta(*ends), graph._delta(*adjusted))) > _EPS ** 2:
                wall['from'], wall['to'] = adjusted
                if keep_lines and room_closure(wall):
                    closures.append((wall, {**wall, 'from': read_ends[0], 'to': read_ends[1]}, far))
        _join_read_closures(group, closures)
        # A read wall's open end on a stored room's outline, within the foot
        # that counts that room's edge as walled (R1), is joined to the wall it
        # nearly meets by an invisible connector: the room closes and the read
        # wall stays as read. A connector stays while it still joins the two.
        outlines = [r['polygon'] for r in building.get('rooms', []) if r.get('level') == lid
                    and r.get('state') not in ('ghost', 'proposal') and not twin_model.derived_room(r)
                    and twin_plan._polygon(r.get('polygon'))]

        def on_outline(point):
            tolerance = _READ_WELD if keep_lines else graph._TOL
            return any(math.dist(point, a) <= tolerance
                       or graph._interior_parameter(point, a, b, tolerance=tolerance) is not None
                       for polygon in outlines for a, b in _segments(polygon))

        room_edges = [w for w in group if room_closure(w)]
        group = [w for w in group if w.get('src', {}).get('step') != 'joint'
                 or (any(math.dist(w['from'], solid[key]) <= graph._TOL
                         and not _backs_along_wall(w['from'], w['to'], solid)
                         for solid in solids for key in ('from', 'to'))
                     and twin_joints._touches_wall(w['to'], solids + room_edges, graph._TOL))]
        connected_tips = {tuple(w[end]) for w in group if w.get('src', {}).get('step') == 'joint'
                          for end in (('from', 'to') if keep_lines else ('from',))}
        connectors = []
        for wall in solids:
            if _person(wall):
                continue
            for k, key in enumerate(('from', 'to')):
                point = wall[key]
                if (read_closures or keep_lines) and (tuple(point) in connected_tips or not open_tip(wall, key)):
                    continue
                if keep_lines and _touches_other(point, wall, room_edges, _EPS):
                    continue
                # Connect short reads to a separator without bending either
                # segment. A parallel separator cannot extend this wall's run.
                hit = nearest(point, wall, room_edges, short_only=True, keep_offsets=True)
                if not hit and on_outline(point) and (keep_lines or not any(
                        math.dist(point, w[end]) < 1 for w in group if w is not wall
                        and w.get('state') != 'ghost' and not twin_joints.tentative_tile_wall(w)
                        for end in ('from', 'to'))):
                    hit = nearest(point, wall, solids, short_only=True, keep_offsets=keep_lines)
                if not hit and keep_lines:
                    # Away from a room outline, a short wall can still join
                    # another tip, including an already welded corner.
                    tips = [(distance, other[end]) for other in solids
                            if other is not wall
                            for end in ('from', 'to') if (distance := math.dist(point, other[end])) <= 1 + _EPS
                            and not _parallel_offset(wall, other)]
                    hit = min(tips, default=None)
                if (hit and hit[0] > (_EPS if read_closures or keep_lines else graph._TOL)
                        and not _backs_along_wall(point, hit[1], wall)):
                    connectors.append({'id': f"{wall['id']}:joint-{k + 1}", 'level': lid,
                                       'from': list(point), 'to': hit[1], 'kind': 'separator',
                                       'thickness': 0, 'exterior': False, 'height': wall.get('height'),
                                       'src': {'sheet': '', 'page': 0, 'step': 'joint'}})
                    if keep_lines:
                        connected_tips.update((tuple(point), tuple(hit[1])))
        group.extend(connectors)
        points = [w[key] for w in group for key in ('from', 'to')]
        ends = [(w, key) for w in group for key in ('from', 'to')]
        tentative = {i for i, (wall, _) in enumerate(ends) if twin_joints.tentative_tile_wall(wall)}
        closure_positions = {tuple(point) for point, (wall, _) in zip(points, ends)
                             if room_closure(wall) or (read_closures and wall.get('src', {}).get('step') == 'joint')}
        # A persisted T-split also leaves solid wall ends at a closure's joint.
        # Those ends must not weld to a nearby, previously open wall tip.
        anchored = {i for i, point in enumerate(points) if tuple(point) in closure_positions}
        separate = [(i, i + 1) for i in range(0, len(points), 2)]
        separate.extend(twin_joints.jog_separations(ends))
        if not keep_lines:
            solid_ids = {w['id'] for w in solids}
            open_tips = {i for i, (wall, end) in enumerate(ends)
                         if read_closures and wall['id'] in solid_ids and open_tip(wall, end)}
            for i, point in enumerate(points):
                for j in range(i):
                    if not _EPS < math.dist(point, points[j]) < 1:
                        continue
                    closure_offset = ((i in anchored and j in open_tips) or (j in anchored and i in open_tips)
                                      or ((i in anchored or j in anchored)
                                          and _parallel_offset(ends[i][0], ends[j][0])))
                    if (closure_offset or i in tentative or j in tentative
                            or twin_joints.offset_wall_ends(*ends[i], *ends[j])):
                        separate.append((i, j))
        positions, indices = graph.weld(points, tol=_EPS if keep_lines else 1, separate=separate)
        # Retain the jog's surveyed placement when nearby ends join it. Its
        # previous joint identity is available to the group that owns it.
        jog_anchors, prior_jog_owners = {}, {}
        for i, (wall, key) in enumerate(ends):
            if wall.get('src', {}).get('step') != twin_joints.WALL_JOG_STEP:
                continue
            owner = indices[i]
            jog_anchors.setdefault(owner, points[i])
            old_wall = old_walls.get(wall['id'])
            if old_wall:
                side = 0 if key == 'from' else 1
                prior_jog_owners[old_wall['joints'][side]] = owner
        ids, claimed = [], set()
        for index, point in enumerate(positions):
            members = [i for i, owner in enumerate(indices) if owner == index]
            tile_tip = all(i in tentative for i in members)
            closure_tip = any(i in anchored for i in members)
            rooms_tip = any(ends[i][0].get('src', {}).get('step', '').startswith('draft_rooms') for i in members)
            point = list(jog_anchors.get(index, point))
            candidates = [j for j in previous_joints if j.get('level') == lid and j['id'] not in claimed
                          and prior_jog_owners.get(j['id'], index) == index
                          and (not (closure_tip or j['id'] in closure_joints) or math.dist(j['at'], point) <= _EPS)
                          and (math.dist(j['at'], point) <= _EPS or (not tile_tip and (
                              j['id'] not in tentative_joints or (rooms_tip and j['id'] in correctable_joints))))
                          and any(math.dist(j['at'], points[i]) < 1 for i in members)]
            if candidates:
                old = min(candidates, key=lambda j: (j['id'] not in pinned, math.dist(j['at'], point), j['id']))
                jid = old['id']
                # A reread can extend an old open tip onto a wall. Reuse its
                # joint ID without moving the new T back off the carrier.
                loses_t = jid not in pinned and math.dist(point, old['at']) > _EPS and any(
                    w.get('kind') != 'separator' and w.get('state') != 'ghost'
                    and not twin_joints.tentative_tile_wall(w)
                    and graph._interior_parameter(point, w['from'], w['to'],
                                                  tolerance=_EPS if keep_lines else graph._TOL) is not None
                    and not twin_joints._touches_wall(old['at'], [w], _EPS if keep_lines else .05)
                    for w in group)
                # A rooms correction can reuse the joint identity from a
                # tile wall while the confirmed reading supplies its position.
                rooms_correction = jid in correctable_joints and rooms_tip
                on_datums = not keep_lines or all(_rounding_at_joint(old['at'], *ends[i]) for i in members)
                if on_datums and (jid in pinned or (index not in jog_anchors and not loses_t and not rooms_correction)):
                    point = list(old['at'])
                claimed.add(jid)
                joint = dict(deepcopy(old), at=point)
                joint.pop('derived', None)
            else:
                counter += 1
                jid = f'joint-{counter}'
                while jid in used:
                    counter += 1
                    jid = f'joint-{counter}'
                joint = {'id': jid, 'level': lid, 'at': point}
            used.add(jid)
            ids.append(jid)
            building['joints'].append(joint)
        joint_points = {j['id']: j['at'] for j in building['joints'] if j['level'] == lid}
        level_start = len(building['walls'])
        for i, wall in enumerate(group):
            pair = [ids[indices[2 * i]], ids[indices[2 * i + 1]]]
            if math.dist(*(joint_points[j] for j in pair)) <= _EPS:
                continue
            piece = {k: deepcopy(v) for k, v in wall.items() if k not in ('from', 'to', 'footprint')}
            piece['joints'] = pair
            piece.setdefault('kind', 'solid')
            piece.setdefault('thickness', .5 if piece.get('exterior') else .33)
            if piece['kind'] == 'separator':
                piece['thickness'] = 0
            building['walls'].append(piece)
        if keep_lines:
            level_walls = building['walls'][level_start:]
            retired = _land_rounded_tips(level_walls, joint_points, pinned)
            if retired:
                building['walls'][level_start:] = level_walls
                building['joints'] = [j for j in building['joints'] if j['id'] not in retired]
    if preserve_directions:
        building['walls'] = graph.dedupe_separators(building['walls'])


def _bearing_level(building, plate):
    candidates = [l for l in building['levels']
                  if l['elevation'] + .5 < plate <= l['elevation'] + l.get('ceiling', 9) + 2]
    return max(candidates, key=lambda l: l['elevation'])['id'] if candidates else None


def _roof_form(roof):
    return [(s['rect'], s['kind'], s.get('ridge'), s.get('ends'), s.get('pitches'),
             s['pitch'], s['plate'], s['overhang'],
             *[s.get(k) for k in ROOF_FIELDS],
             [e.get('overhang_ft') for e in s.get('edges', [{} for _ in range(4)])]) for s in roofs.to_sections(roof)]


def _roof_ownership_area(roof):
    if roofs.valley_extended(roof, twin_model._bounds(roof['area'])) and len(roof['area']) == 4:
        return _roof_block_area(roof['block'])
    return roof['area']


def _roof_block_area(rect):
    x0, y0, x1, y1 = rect
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _roof_replaces(pinned, roof, area):
    if pinned['id'] == roof['id']:
        return True
    if is_supported(pinned) or is_supported(roof):
        return False
    own, other = pinned.get('block'), roof.get('block')
    if own and other and twin_model._overlap(_roof_block_area(own), _roof_block_area(other)) <= _EPS:
        # An edge dragged onto a neighbouring block only replaces that
        # block's roof if the authored area covers the whole block roof.
        actual = roof['area']
        return twin_model._overlap(pinned['area'], actual) >= twin_model._area(actual) - _EPS
    return twin_model._overlap(_roof_ownership_area(pinned), area) >= twin_model._area(area) * .5


def _dormer_sections(dormer, parent):
    edge = dormer.get('edge')
    if (parent is None or type(edge) is not int or not 0 <= edge < len(parent['area'])
            or not twin_plan._number(dormer.get('at'))
            or not 0 <= dormer['at'] <= math.dist(parent['area'][edge], parent['area'][(edge + 1) % len(parent['area'])])):
        return []
    return roofs.dormer_sections(dormer, parent)


def _split_dormer_block(dormer, old_roof, new_roofs):
    if not _person(dormer) or not (old_roof and old_roof.get('block')):
        return None
    old_sections = _dormer_sections(dormer, old_roof)
    if not old_sections:
        return None
    old = old_roof['block']
    blocks = [r for r in new_roofs if r.get('block') and not is_supported(r)
              and all(old[i] - 1 <= r['block'][i] and r['block'][i + 2] <= old[i + 2] + 1 for i in (0, 1))]
    if len(blocks) < 2 or any(max(abs(a - b) for a, b in zip(r['block'], old)) <= 1 for r in blocks):
        return None
    footprint = old_sections[0]['rect']

    def overlap(roof):
        rect = roof['block']
        return math.prod(max(0, min(rect[i + 2], footprint[i + 2]) - max(rect[i], footprint[i]))
                         for i in (0, 1))

    block = max(blocks, key=overlap)
    return block if overlap(block) > 0 else None


def _rebuilt_roof_edge(old, new, index):
    """Find the corresponding oriented edge when a saved roof is rebuilt."""
    if (old is None or new is None or old['area'] == new['area']
            or type(index) is not int or not 0 <= index < len(old['area'])):
        return None
    try:
        target = _matching_edge(_edge_rows(old)[index], _edge_rows(new))
    except ValueError:
        return None
    if target is None:
        return None
    before = roofs._segments(old['area'])[index]
    after = roofs._segments(new['area'])[target]
    if min(math.dist(*before), math.dist(*after)) <= _EPS:
        return None
    return target, before, after


def _carry_downspouts(old, new):
    # Explicit overrides on a person-owned roof carry their old fractions
    # through the flat build. Implicit automatic outlets have no saved list.
    if not _person(old) or old['area'] == new['area']:
        return
    for index, edge in enumerate(old['edges']):
        entries = edge.get('downspouts')
        if not entries or not (matched := _rebuilt_roof_edge(old, new, index)):
            continue
        target, before, after = matched
        current = new['edges'][target]
        if current.get('downspouts') != entries or hosts._edge_translated(before, after):
            continue
        old_length, length = math.dist(*before), math.dist(*after)
        moved = []
        for entry in entries:
            fraction = entry['at'] if isinstance(entry, dict) else entry
            try:
                at = hosts._at({'at': fraction * old_length}, before, after, 0, clearance=0, fixed=True)
            except ValueError:
                # Keep the stored override when its former spot is off the eave.
                moved.append(deepcopy(entry))
            else:
                moved.append({**entry, 'at': at / length} if isinstance(entry, dict) else at / length)
        current['downspouts'] = moved


def _roofs(building, flat_roof, previous, cached_dormers, notes, *, migration=False):
    pinned = [deepcopy(r) for r in previous.get('roofs', []) if _person(r)]
    building['roofs'] = list(pinned)
    sections = deepcopy(flat_roof.get('sections', []))
    old_dormers = {d['id']: d for d in previous.get('dormers', [])}
    old_roofs = {r['id']: r for r in previous.get('roofs', [])}
    for section in sections:
        dormer = old_dormers.get(section['id'])
        parent = old_roofs.get(dormer.get('roof')) if dormer else None
        if parent is not None:
            # Older edits labelled a dormer with its parent's block instead.
            section.setdefault('dormer_of', list(twin_model._bounds(parent['area'])))
            section.pop('block', None)
    for section in sections:
        if section.get('dormer_of') or section.get('state') == 'proposal':
            continue
        supported = is_supported(old_roofs.get(section['id'], section))
        choice = next((c for c in flat_roof.get('choices', [])
                       if is_supported(c) == supported
                       and all(abs(a - b) <= 1 for a, b in zip(roofs.ownership_rect(section), c['rect']))), None)
        if choice is not None and not migration:
            # A person's block choice that arrives in the flat plan is applied
            # to its section. On migration the section already holds it (R14).
            for key in ('kind', 'ridge', 'ends', 'pitch', 'pitches', 'plate', 'overhang', 'low_side', *CHOICE_FIELDS):
                if key in choice:
                    section[key] = deepcopy(choice[key])
        roof = roofs.from_section(section)
        # Geometry may be re-read independently of person-set support fields.
        old = old_roofs.get(roof['id'])
        if old is not None:
            carry_fields(old, roof, overwrite=True)
            if is_supported(roof) and not roof.get('level') and old.get('level'):
                roof['level'] = old['level']
            if choice is not None:
                for key in ROOF_FIELDS:
                    if key in choice:
                        roof[key] = deepcopy(choice[key])
                for edge, chosen in zip(roof['edges'], choice.get('edges', [])):
                    if 'overhang_ft' in chosen:
                        edge['overhang_ft'] = deepcopy(chosen['overhang_ft'])
        roof.setdefault('overhang', 1)
        if not roof.get('level'):
            roof['level'] = (min(building['levels'], key=lambda l: l['elevation'])['id']
                             if is_supported(roof) and building['levels']
                             else _bearing_level(building, roof['plate']))
        if choice is not None:
            roof['src'] = {**roof.get('src', {}), 'person': True}
        area = _roof_ownership_area(roof)
        against = next((p for p in pinned if _roof_replaces(p, roof, area)), None)
        if against is not None:
            if choice is None or migration or _roof_form(roof) == _roof_form(against):
                if _roof_form(roof) != _roof_form(against):
                    _proposal(building, 'roof', roof, against)
                continue
            # The person's new choice replaces their earlier roof there.
            building['roofs'].remove(against)
        old = next((r for r in previous.get('roofs', []) if r['id'] == roof['id']), None)
        if old is None:
            roof = roofs.attach_edges(roof, building['walls'], building['joints'])
        else:
            # A detached edge stays detached through a flat build write (R23).
            for target_index, source_index in edge_pairs(old, roof):
                edge, was = roof['edges'][target_index], old['edges'][source_index]
                for key in ('wall', 'wall_offset', 'wall_along_offset'):
                    if key in was:
                        edge[key] = was[key]
                if 'wall_along_offset' in was:
                    axis = roofs._edge(*roofs._segments(roof['area'])[target_index])[0]
                    edge['wall_along_offset'] += roof['area'][target_index][1-axis] - old['area'][source_index][1-axis]
        building['roofs'].append(roof)
    building['dormers'] = [deepcopy(d) for d in previous.get('dormers', []) if _person(d)]
    # A lost dormer has no drawable section, but its record still crosses the
    # flat boundary so it can be placed again on a later save.
    section_ids = {s['id'] for s in sections if s.get('dormer_of')}
    building['dormers'].extend(deepcopy(d) for d in cached_dormers
                               if d['id'] not in section_ids
                               and not any(p['id'] == d['id'] for p in building['dormers']))
    for section in sections:
        if not section.get('dormer_of') or any(d['id'] == section['id'] for d in building['dormers']):
            continue
        target = section['dormer_of']
        # The dormer's own roof first; else the roof whose outline its label
        # names, within the foot a build's snap may move a roof edge.
        known = old_dormers.get(section['id'], {}).get('roof')
        parent = next((r for r in building['roofs'] if r['id'] == known), None)
        if parent is None:
            gaps = [(max(abs(a - b) for a, b in zip(twin_model._bounds(r['area']), target)), r['id'], r)
                    for r in building['roofs'] if is_supported(r) == is_supported(section)]
            parent = min((g for g in gaps if g[0] <= 1), default=(None, None, None), key=lambda g: g[:2])[2]
        if parent is not None:
            try:
                building['dormers'].append(roofs.dormer_from_section(section, parent))
                continue
            except ValueError:
                pass
        # Retain the complete failed read so placing it again loses no data.
        building['dormers'].append(dict(deepcopy(section), state='ghost'))
    by_id = {r['id']: r for r in building['roofs']}
    for roof_id in old_roofs.keys() & by_id.keys():
        _carry_downspouts(old_roofs[roof_id], by_id[roof_id])
    for dormer in building['dormers']:
        parent = by_id.get(dormer.get('roof'))
        old_parent = old_roofs.get(dormer.get('roof'))
        original = old_dormers.get(dormer['id'])
        fits = True
        if original and _person(original) and dormer.get('state') != 'ghost':
            matched = _rebuilt_roof_edge(old_parent, parent, dormer.get('edge'))
            if matched and twin_plan._number(dormer.get('at')) and twin_plan._number(dormer.get('width')):
                edge, before, after = matched
                try:
                    at = hosts._at(dormer, before, after, dormer['width'], clearance=0, fixed=True)
                except ValueError:
                    fits = False
                else:
                    dormer.update(edge=edge, at=at)
        if fits and _dormer_sections(dormer, parent):
            if dormer.get('state') != 'ghost':
                roofs.clear_dormer_loss(building, dormer['id'])
            continue
        if previous_loss := roofs.dormer_loss(building, dormer['id']):
            dormer['state'], dormer['why'] = 'ghost', previous_loss['text']
            continue
        block = _split_dormer_block(original or dormer, old_parent, building['roofs'])
        text = roofs.DORMER_SPLIT if block else roofs.DORMER_LOST
        dormer['state'], dormer['why'] = 'ghost', text
        at = twin_model._centroid(parent['area']) if parent else [0, 0]
        level = parent.get('level') if parent else dormer.get('level')
        if block:
            rect = block['block']
            at = [(rect[i] + rect[i + 2]) / 2 for i in (0, 1)]
            level = block['level']
        flag = {'text': text, 'at': at, 'piece': dormer['id'], 'level': level}
        if flag not in building['flags']:
            building['flags'].append(flag)
            notes.append(text)
    for flag in flat_roof.get('flags', []):
        x0, y0, x1, y1 = flag['block_rect']
        converted = {**deepcopy(flag), 'at': [(x0 + x1) / 2, (y0 + y1) / 2]}
        existing = next((f for f in building['flags'] if f.get('text') == converted['text'] and f.get('at') == converted['at']), None)
        if existing is None:
            building['flags'].append(converted)
        else:
            existing['block_rect'] = deepcopy(flag['block_rect'])


def _openings(building, incoming, previous, read_walls):
    current_geometry, previous_geometry = hosts.snapshot(building), hosts.snapshot(previous)
    read_geometry = deepcopy(current_geometry)
    for wall in read_walls:
        if wall.get('state') != 'ghost':
            read_geometry['walls'][wall['id']] = {'a': wall['from'], 'b': wall['to'],
                                                 'level': wall['level'], 'thickness': wall.get('thickness', 0)}
    roof_ids = {r['id']: r for r in building['roofs']}
    pieces = [_flat_opening(o, roof_ids) for o in incoming]
    # As with walls, a person's opening that arrives still marked as theirs is
    # the caller's version (a build carries it onto a replacement carrier).
    mine = [p for p in pieces if _person(p)]
    ids = {p['id'] for p in mine}
    pinned = mine + [deepcopy(o) for o in previous.get('openings', []) if _person(o) and o['id'] not in ids]
    building['openings'] = list(pinned)

    def where(p):
        geometry = read_geometry if p['id'] in ids else previous_geometry
        return hosts._point(geometry, hosts._host(p, True))

    for piece in pieces:
        if _person(piece):
            continue
        identity = next((p for p in pinned if p['id'].split('~')[0] == piece['id'].split('~')[0]), None)

        def distance(p):
            try:
                return math.dist(hosts._point(read_geometry, hosts._host(piece, True)), where(p))
            except ValueError:
                return math.inf

        if identity is not None:
            if distance(identity) >= 1:
                _proposal(building, 'opening', piece, identity)
            continue

        def same_host(p):
            return ((piece.get('wall') is not None and piece.get('wall') == p.get('wall'))
                    or (piece.get('gable') is not None and piece.get('gable') == p.get('gable')))
        if any(distance(p) < 1 for p in pinned):
            continue
        against = next((p for p in pinned if same_host(p)
                        and min(piece['at'] + piece['width'] / 2, p['at'] + p['width'] / 2)
                        - max(piece['at'] - piece['width'] / 2, p['at'] - p['width'] / 2)
                        > piece['width'] / 2), None)
        if against is not None:
            _proposal(building, 'opening', piece, against)
        else:
            building['openings'].append(piece)


def _flat_opening(opening, roof_ids):
    piece = deepcopy(opening)
    if isinstance(piece.get('gable'), str):
        roof = roof_ids.get(piece.get('section'))
        if roof:
            # Section ends run from the lower to the higher ridge coordinate.
            axis = 0 if roof.get('ridge') == 'x' else 1
            value = min(p[axis] for p in roof['area']) if piece['gable'] == 'front' else max(p[axis] for p in roof['area'])
            edge = next(i for i, (a, b) in enumerate(_segments(roof['area']))
                        if abs(a[axis] - value) < _EPS and abs(b[axis] - value) < _EPS)
            a, b = list(_segments(roof['area']))[edge]
            centre = piece.get('y' if axis == 0 else 'x', (a[1 - axis] + b[1 - axis]) / 2)
            piece['at'] = abs(centre - a[1 - axis])
            piece['gable'] = {'roof': roof['id'], 'edge': edge}
        else:
            piece['gable'] = {'roof': piece.get('section'), 'edge': 0}
            piece.setdefault('at', 0)
    return piece


def _surface_host(building, point, level, kind):
    for room in building['rooms']:
        if room['level'] != level or room.get('state') in ('ghost', 'proposal'):
            continue
        # A tiny square also counts boundary points without another polygon API.
        x, y = point
        sample = [[x - _EPS, y - _EPS], [x + _EPS, y - _EPS],
                  [x + _EPS, y + _EPS], [x - _EPS, y + _EPS]]
        if twin_model._overlap(room['polygon'], sample) > 0:
            x0, y0, x1, y1 = twin_model._bounds(room['polygon'])
            return {kind: room['id'], 'u': (x - x0) / (x1 - x0), 'v': (y - y0) / (y1 - y0)}
    return None


def _fixture_host(building, piece, geometry=None):
    point, level, surface = piece['at'], piece['level'], piece['surface']
    if surface in ('ceiling', 'floor'):
        return _surface_host(building, point, level, surface)
    if surface != 'wall':
        return None
    geometry = geometry if geometry is not None else hosts.snapshot(building)
    candidates, named = [], []
    room_host = _surface_host(building, point, level, 'floor')
    room = geometry['rooms'].get((room_host or {}).get('floor'))
    for wid, wall in geometry['walls'].items():
        if wall['level'] != level:
            continue
        a, b = wall['a'], wall['b']
        length = math.dist(a, b)
        dx, dy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        at = max(0, min(length, (point[0] - a[0]) * dx + (point[1] - a[1]) * dy))
        side = 'left' if (point[1] - a[1]) * dx - (point[0] - a[0]) * dy >= 0 else 'right'
        host = {'wall': wid, 'side': side, 'at': at, 'z': 3.5}
        projected = [a[0] + dx * at, a[1] + dy * at]
        gap = math.dist(projected, point)
        if gap > 2:
            continue
        if wid == piece.get('wall') or wid.split('~')[0] == piece.get('wall'):
            named.append((gap, wid, host))
        if room and any(not _coverage(a, b, [{'from': c, 'to': d, 'level': level}], level)
                        for c, d in _segments(room['polygon'])):
            candidates.append((gap, wid, host))
    return min(named or candidates, default=(None, None, None), key=lambda c: c[:2])[2]


def _read_fixtures(building, fixtures):
    geometry = hosts.snapshot(building)
    person_spots = []
    for anchor in building['anchors']:
        if _person(anchor) and twin_model._host_error(anchor.get('host'), building) is None:
            surface = hosts._surface(geometry, anchor['host'])
            if surface:
                person_spots.append((surface.get('level'), hosts._point(geometry, anchor['host'])[:2]))
    # A rooms read can replace the draft's derived room. Recover generated
    # anchors from their read coordinates; a person's chosen host stays theirs.
    lost = [p for p in building['anchors'] if not _person(p) and 'surface' in p and 'at' in p
            and twin_model._host_error(p.get('host'), building) is not None]
    lost_ids = {p['id'] for p in lost}
    building['anchors'] = [p for p in building['anchors'] if p['id'] not in lost_ids]
    for index, detail in enumerate([*fixtures, *lost]):
        piece = deepcopy(detail)
        piece.setdefault('id', f'fixtures-{index + 1}')
        building['flags'] = [f for f in building['flags']
                             if not (isinstance(f.get('piece'), dict)
                                     and f['piece'].get('fixture', {}).get('id') == piece['id'])]
        if any(p['id'] == piece['id'] for p in building['anchors']):
            continue
        piece['src'] = piece.get('src') or {'sheet': '', 'page': 0, 'step': 'draft'}
        piece['kind'] = twin_plan.fixture_kind(piece['kind'])
        host = _fixture_host(building, piece, geometry)
        if (host is None or twin_model._host_error(host, building) is not None
                or piece['kind'] not in ('light', 'switch', 'outlet', 'fan', 'camera', 'sensor')):
            text = (f"This fixture has an unknown kind ({detail['kind']}); choose its kind."
                    if piece['kind'] not in ('light', 'switch', 'outlet', 'fan', 'camera', 'sensor')
                    else f"This {detail['kind']} has no valid surface; place it again.")
            flag = {'level': piece['level'], 'at': list(piece['at']), 'text': text,
                    'piece': {'fixture': piece}}
            if flag not in building['flags']:
                building['flags'].append(flag)
            continue
        point = hosts._point(geometry, host)
        occupied = any(level == piece['level'] and math.dist(point[:2], spot) <= .5
                       for level, spot in person_spots)
        if not occupied:
            piece['host'] = host
            piece.setdefault('offset', 0)
            piece.setdefault('device', None)
            building['anchors'].append(piece)


def _details(building, flat, previous):
    for name in ('anchors', 'items', 'stairs'):
        pinned = [deepcopy(p) for p in previous.get(name, []) if _person(p)]
        ids = {p['id'] for p in pinned}
        building[name] = pinned + [deepcopy(p) for p in flat.get(name, []) if p.get('id') not in ids]
    pinned = {p['id']: deepcopy(p) for p in previous.get('devices', []) if _person(p)}
    building['devices'] = [pinned.pop(p['id'], deepcopy(p))
                           for p in flat.get('devices', previous.get('devices', []))]
    building['devices'].extend(pinned.values())
    _read_fixtures(building, [p for p in flat.get('fixtures', []) if 'rect' not in p])
    for name, target, surface in (('lights', 'anchors', 'ceiling'), ('fixtures', 'items', 'floor')):
        for index, detail in enumerate(flat.get(name, [])):
            if name == 'fixtures' and 'rect' not in detail:
                continue
            piece = deepcopy(detail)
            piece.setdefault('id', f'{name}-{index + 1}')
            if any(p['id'] == piece['id'] for p in building[target]):
                continue
            if name == 'lights':
                point = piece['at']
                piece.update(kind='light', offset=0, device=None)
            else:
                x0, y0, x1, y1 = piece['rect']
                point = [(x0 + x1) / 2, (y0 + y1) / 2]
                piece.setdefault('asset', piece.get('kind', 'fixture'))
                piece.setdefault('rotation', 0)
                piece.setdefault('scale', piece.get('size', max(x1 - x0, y1 - y0)))
            host = _surface_host(building, point, piece['level'], surface)
            if host is not None:
                piece['host'] = host
            else:
                piece.update(host={}, state='ghost', position=list(point))
                text = f"This {piece.get('kind', piece.get('asset', 'item'))} lost its surface; place it again."
                piece['why'] = text
                building['flags'].append({'level': piece['level'], 'at': list(point),
                                          'text': text, 'piece': piece['id']})
            building[target].append(piece)


_RESTORE_OVERLAP = 0.5  # sq ft; rounding slivers between neighbours stay below it


def _crosses_room(wall, room):
    """A wall along the boundary or touching a corner leaves the interior intact."""
    a, b = wall['from'], wall['to']
    length = math.dist(a, b)
    if length <= _EPS:
        return False
    polygon = room['polygon']
    edges = list(_segments(polygon))
    cuts = sorted([0, 1] + [math.dist(a, hit) / length for c, d in edges
                            if (hit := twin_terrain.segment_intersection(a, b, c, d)) is not None])
    for lo, hi in zip(cuts, cuts[1:]):
        if hi - lo <= _EPS:
            continue
        point = [x + (y - x) * (lo + hi) / 2 for x, y in zip(a, b)]
        if twin_terrain.inside(polygon, point) and all(twin_terrain.distance(point, c, d) > _EPS for c, d in edges):
            return True
    return False


def _read_rooms(rooms, walls, replaced):
    valid = [r for r in rooms if r.get('state') not in ('ghost', 'proposal')
             and not twin_model.derived_room(r) and twin_plan._polygon(r.get('polygon'))]
    read = [r for r in valid if r.get('src', {}).get('step', '').startswith('draft_rooms') and not _person(r)]
    person_walls = [w for w in walls if _person(w) and w.get('state') != 'ghost']
    crossed = {r['id'] for r in read if any(w['level'] == r['level'] and _crosses_room(w, r)
                                           for w in person_walls)}
    usable = [r for r in read if r['id'] not in crossed
              and not any(w['level'] == r['level'] and not _coverage(a, b, [w], r['level'])
                         for w in replaced for a, b in _segments(r['polygon']))
              and not any(other is not r and other['level'] == r['level']
                          and twin_model._overlap(r['polygon'], other['polygon']) > _RESTORE_OVERLAP
                          for other in valid)]
    return usable, {r['id'] for r in read}


def _read_faces(building, levels, *, preserve_read_lines):
    faces = {}
    joints = {j['id']: j['at'] for j in building['joints']}
    for level in levels:
        live = [w for w in building['walls'] if w['level'] == level and w.get('state') != 'ghost'
                and not twin_joints.tentative_tile_wall(w)]
        points = {j: joints[j] for w in live for j in w['joints']}
        keep_lines = preserve_read_lines and any(w.get('src', {}).get('step', '').startswith('draft_rooms') for w in live)
        tolerance = graph._EPS if keep_lines else graph._TOL
        split_points, split_walls = graph.split_crossings(points, live, tolerance=tolerance)
        faces[level] = [face for face in graph.regions(split_points, split_walls)
                        if twin_plan._polygon(face['polygon'])]
    return faces


def _same_read_network(walls, building, previous):
    """Reuse the surveyed joints when a build republishes the same geometry."""
    if {l['id'] for l in building['levels']} != {l['id'] for l in previous.get('levels', [])}:
        return False
    rooms = {r['id']: (r['level'], r['polygon'], r.get('state')) for r in building['rooms']}
    if rooms != {r['id']: (r['level'], r['polygon'], r.get('state')) for r in previous.get('rooms', [])}:
        return False
    if any(twin_model._flag_room(f) for f in previous.get('flags', []) if f.get('text') == twin_model.NOT_CLOSED):
        return False
    joints = {j['id']: j['at'] for j in previous.get('joints', [])}
    old = {w['id']: {**w, 'from': joints[w['joints'][0]], 'to': joints[w['joints'][1]]}
           for w in previous.get('walls', [])}
    return {w['id']: {k: v for k, v in w.items() if k not in ('joints', 'footprint')} for w in walls} == {
        wid: {k: v for k, v in w.items() if k != 'joints'} for wid, w in old.items()}


def _drop_redundant_closures(building, rooms, faces):
    """Remove duplicate boundary paths around slivers beside a read room."""
    removable = {frozenset(w['joints']): w for w in building['walls']
                 if w.get('kind') == 'separator' and not _person(w)
                 and w.get('src', {}).get('step') in (*_ROOM_CLOSURES, 'joint')}
    if not removable:
        return
    dropped = set()
    for level, regions in faces.items():
        edges = {frozenset(pair) for face in regions if face['area'] >= 2 for pair in _segments(face['joints'])}
        for face in regions:
            if face['area'] >= 2 or any(r['level'] == level and twin_model._area(r['polygon']) < 2
                                       and twin_model._overlap(face['polygon'], r['polygon']) > _EPS for r in rooms):
                continue
            candidates = [removable[edge] for pair in _segments(face['joints'])
                          if (edge := frozenset(pair)) in edges and edge in removable]
            if candidates:
                # Keep the separation drawn on the read line where possible.
                remove = min(candidates, key=lambda w: w['src']['step'] not in ('rooms_corner', 'joint'))
                dropped.add(remove['id'])
    if dropped:
        building['walls'] = [w for w in building['walls'] if w['id'] not in dropped]


def _close_read_rooms(building, walls, old, rooms, *, migration, preserve_read_lines):
    """Close read edges that have no wall in the same line or on a closed face."""
    def add_missing(rooms, faces, *, verify=False):
        joints = {j['id']: j['at'] for j in building['joints']}
        connected = [_flat_wall(w, joints) for w in building['walls']]
        face_edges = [{'level': level, 'from': a, 'to': b} for level, regions in faces.items()
                      for face in regions for a, b in _segments(face['polygon'])]
        original_count = len(walls)

        def usable_gaps(a, b, level):
            # An edge of a different face may hide a gap on the read boundary.
            # Once a room is known to be open, look for joins at graph tolerance.
            tolerance = graph._TOL if verify else 1
            if not _coverage(a, b, face_edges, level, tolerance=tolerance, min_gap=tolerance):
                return []
            return _coverage(a, b, connected + walls[original_count:], level,
                             tolerance=graph._TOL, min_gap=graph._TOL)

        _separators(building, walls, rooms, migration=migration, usable_gaps=usable_gaps)
        if len(walls) > original_count:
            if verify and preserve_read_lines:
                for wall in walls[original_count:]:
                    wall['src']['step'] = 'rooms_verify'
            _network(building, walls, old, read_closures=True, preserve_directions=preserve_read_lines)
            return True
        return False

    # Match each face to its strongest read. A face spanning several reads
    # cannot stand in for all of them, even if its edges look covered.
    def unclosed(faces):
        closed = set()
        for level, regions in faces.items():
            local = [(r, twin_model._area(r['polygon'])) for r in rooms if r['level'] == level]
            for face in regions:
                for room, area in local:
                    overlap = twin_model._overlap(face['polygon'], room['polygon'])
                    if overlap > max(face['area'], area) / 2:
                        closed.add(room['id'])
                        break
        return [r for r in rooms if r['id'] not in closed]

    levels = {r['level'] for r in rooms}
    faces = _read_faces(building, levels, preserve_read_lines=preserve_read_lines)
    missing = unclosed(faces) if preserve_read_lines else rooms
    added = bool(missing) and add_missing(missing, faces)
    if added:
        faces = _read_faces(building, levels, preserve_read_lines=preserve_read_lines)
    if added or not preserve_read_lines:
        missing = unclosed(faces)
    if missing and add_missing(missing, faces, verify=True) and preserve_read_lines:
        faces = _read_faces(building, levels, preserve_read_lines=preserve_read_lines)
    if preserve_read_lines:
        _drop_redundant_closures(building, rooms, faces)


def _restore_polygons(building, stored, replaced):
    derived = {}
    for room in building['rooms']:
        polygon = stored.get(room['id'])
        # A derived Room's outline is only the walls' cache: never an older one.
        if not twin_plan._polygon(polygon) or twin_model.derived_room(room):
            continue
        # A reread's cached boundary cannot undo a person's moved partition.
        moved_boundary = any(w['level'] == room['level'] and
                             not _coverage(a, b, [w], room['level'])
                             for a, b in _segments(polygon) for w in replaced)
        if (not moved_boundary and twin_model._overlap(polygon, room['polygon']) + _EPS
                >= twin_model._area(room['polygon']) * .25):
            derived[room['id']] = room['polygon']
            room['polygon'] = deepcopy(polygon)
    # A stored outline that lies over a neighbour would draw two floors on one
    # patch; that room shows its derived region, the one every edit keeps.
    # Rooms over a derived neighbour yield first (until nothing changes), so a
    # room that only touched such a stored outline keeps its own.
    def over(room, others):
        return any(other is not room and other['level'] == room['level']
                   and twin_plan._polygon(other.get('polygon'))
                   and twin_model._overlap(room['polygon'], other['polygon']) > _RESTORE_OVERLAP
                   for other in others)

    while True:
        changed = True
        while changed:
            changed = False
            fixed = [r for r in building['rooms'] if r['id'] not in derived]
            for room in building['rooms']:
                if room['id'] in derived and over(room, fixed):
                    room['polygon'] = derived.pop(room['id'])
                    changed = True
        # Two stored outlines over each other: both show their regions.
        stored_over = [r for r in building['rooms'] if r['id'] in derived and over(r, building['rooms'])]
        if not stored_over:
            break
        for room in stored_over:
            room['polygon'] = derived.pop(room['id'])


def _separator_flags(building):
    flags = [f for f in building['flags'] if f.get('text', '').startswith('I added ')
             and 'invisible wall' in f.get('text', '')]
    building['flags'] = [f for f in building['flags'] if f not in flags]
    joints = {j['id']: j['at'] for j in building['joints']}
    separators = [w for w in building['walls'] if w.get('kind') == 'separator'
                  and w.get('src', {}).get('step') in _ROOM_CLOSURES]
    for old in flags:
        members = old.get('separators')
        pieces = [w for w in separators if w['level'] == old.get('level')
                  and (any(w['id'] == wid or w['id'].startswith(wid + '~') for wid in members)
                       if members is not None else w.get('src', {}).get('step') == 'migration')]
        if not pieces:
            continue
        for wall in pieces:
            wall['flagged'] = True
        text = _SEPARATOR if ' invisible walls on the ' in old['text'] else old['text']
        if len(pieces) > 1:
            level = next(l for l in building['levels'] if l['id'] == old['level'])
            text = f"I added {len(pieces)} invisible walls on the {level.get('name') or 'same floor'} to keep rooms apart; check them."
        a, b = _line(pieces[0], joints)
        building['flags'].append({**old, 'at': [(x + y) / 2 for x, y in zip(a, b)],
                                  'text': text, 'piece': pieces[0]['id'],
                                  'separators': [w['id'] for w in pieces]})
    for level in building['levels']:
        pieces = [w for w in separators if w['level'] == level['id'] and not w.get('flagged')]
        if not pieces:
            continue
        for wall in pieces:
            wall['flagged'] = True
        text = (_SEPARATOR if len(pieces) == 1 else
                f"I added {len(pieces)} invisible walls on the {level.get('name') or 'same floor'} to keep rooms apart; check them.")
        a, b = _line(pieces[0], joints)
        building['flags'].append({'level': level['id'], 'at': [(x + y) / 2 for x, y in zip(a, b)],
                                  'text': text, 'piece': pieces[0]['id'],
                                  'separators': [w['id'] for w in pieces]})


def assemble(flat: dict, previous: dict | None = None, *, preserve_read_rooms=False,
             preserve_read_lines=False, preserve_joint_order=False) -> tuple[dict, list[str]]:
    """Migrate a flat read, preserving person-owned pieces from the last model."""
    flat, migration_notes = _migrate_extensions(flat)
    flat = deepcopy(flat)
    if flat.get('units') != 'ft':
        raise ValueError('Twin plan units must be ft.')
    notes = list(migration_notes)
    room_reads = {}
    flat['solar_source_building'] = (previous or {}).get('solar_source_building', flat.get('solar_source_building'))
    flat['solar_source_roof'] = (previous or {}).get('solar_source_roof', flat.get('solar_source_roof'))
    flat['ha_display'] = (previous or {}).get('ha_display', flat.get('ha_display'))
    # Flat drawing reads do not own entity-authored emitters. In particular,
    # twin_plan.normalize has already stripped these connected-model fields.
    # Keep these authored: assemble feeds persistence, not just HTTP responses.
    # Fresh model frames are attached only to outbound response copies.
    for key in ('light_fixtures', 'light_fixtures_meta', 'camera_views', 'climate_zones', 'effect_fixtures'):
        if key in (previous or {}):
            flat[key] = deepcopy(previous[key])
    old_buildings = {b['id']: b for b in (previous or {}).get('buildings', [])}
    for building in flat.get('buildings', []):
        old = old_buildings.get(building['id'], {})
        source = deepcopy(building)
        if old.get('foundation_src', {}).get('person'):
            building['foundation'] = deepcopy(old['foundation'])
            building['foundation_src'] = deepcopy(old['foundation_src'])
        building['solar_zones'] = deepcopy(old.get('solar_zones', source.get('solar_zones', [])))
        if 'runs' in old or 'runs' in source:
            building['runs'] = deepcopy(old.get('runs', source.get('runs', [])))
        if 'fireplaces' in old or 'fireplaces' in source:
            building['fireplaces'] = deepcopy(old.get('fireplaces', source.get('fireplaces', [])))
        building['proposals'] = deepcopy(old.get('proposals', source.get('proposals', [])))
        for proposal in building['proposals']:
            proposal['id'] = proposal['piece']['id']
        building['flags'] = deepcopy(source.get('flags', old.get('flags', [])))
        building['checked_flags'] = deepcopy(old.get('checked_flags', source.get('checked_flags', [])))
        building['rooms'] = deepcopy(source.get('rooms', []))
        mine = {r['id'] for r in building['rooms'] if _person(r)}
        for room in old.get('rooms', []):
            if _person(room) and room['id'] not in mine:
                building['rooms'] = [r for r in building['rooms'] if r['id'] != room['id']] + [deepcopy(room)]
        porches = deepcopy(twin_plan.porches(source))
        building['porches_detail'] = porches
        for index, porch in enumerate(porches):
            porch.setdefault('id', f'porch-{index + 1}')
            room = {k: deepcopy(v) for k, v in porch.items() if k in ('id', 'polygon', 'src', 'state')}
            room.update(kind='porch', name=porch.get('name', 'Porch'),
                        level=porch.get('level', building['levels'][0]['id']))
            room['foundation'] = deepcopy(porch.get('foundation', twin_porches.DEFAULT))
            if not any(r['id'] == room['id'] for r in building['rooms']):
                building['rooms'].append(room)
            else:
                existing = next(r for r in building['rooms'] if r['id'] == room['id'])
                existing.setdefault('foundation', room['foundation'])
        building['rooms'] = _displace_derived(building['rooms'])
        replaced = []
        walls = _walls(building, source.get('walls', []), old, replaced,
                       preserve_read_perimeter=preserve_read_lines)
        reuse_network = (preserve_read_lines and preserve_read_rooms and bool(old.get('walls'))
                         and _same_read_network(walls, building, old))
        if preserve_read_lines and not reuse_network:
            _trim_read_overshoots(walls, source.get('openings', []), old.get('openings', []))
        # Only displaced reads suppress closure; an unchanged person's wall
        # already covers the boundary itself.
        replaced = [w for w in replaced if _coverage(w['from'], w['to'], walls, w['level'])]
        usable, graph_rooms = (_read_rooms(building['rooms'], walls, replaced)
                               if preserve_read_rooms else ([], set()))
        if reuse_network:
            building['joints'] = deepcopy(old['joints'])
            building['walls'] = deepcopy(old['walls'])
        else:
            _separators(building, walls, building['rooms'], migration=previous is None, replaced=replaced)
            _network(building, walls, old, read_closures=bool(graph_rooms), preserve_directions=preserve_read_lines)
            if usable:
                _close_read_rooms(building, walls, old, usable, migration=previous is None,
                                  preserve_read_lines=preserve_read_lines)
        _roofs(building, source.get('roof', {}), old, source.get('dormers', []), notes,
               migration=previous is None)
        building['extensions'] = deepcopy(source.get('roof', {}).get('extensions', []))
        _openings(building, source.get('openings', []), old, source.get('walls', []))
        building['anchors'], building['items'] = [], []
        before = hosts.snapshot(building)
        ghosts = [r for r in building['rooms'] if r.get('state') == 'ghost']
        building['rooms'] = [r for r in building['rooms'] if r.get('state') != 'ghost']
        stored_polygons = {r['id']: r.get('polygon') for r in building['rooms'] if r['id'] not in graph_rooms}
        room_reads[building['id']] = (ghosts, replaced)
        notes.extend(twin_model.derive(building, preserve_read_lines=preserve_read_lines))
        # A derived Room whose walls were replaced leaves no unclosed-room flag:
        # no wall is missing, the walls changed.
        building['flags'] = [f for f in building['flags'] if f.get('text') != twin_model.NOT_CLOSED
                             or not twin_model.derived_room(twin_model._flag_room(f))]
        _restore_polygons(building, stored_polygons, replaced)
        _details(building, source, old)
        # Keep an invalid read at its location rather than invoking the editing clamp.
        geometry = hosts.snapshot(building)
        for opening in building['openings']:
            host = hosts._host(opening, True)
            available = hosts._available(geometry, host, 'gable' in opening)
            line = hosts._line(geometry, host) if available else None
            fits = line is not None and (opening['at'] - opening['width'] / 2 >= -_EPS
                                         and opening['at'] + opening['width'] / 2 <= math.dist(*line) + _EPS)
            if not available or not fits:
                hosts._lost(building, opening, host, before, notes, fits=not available)
                opening.setdefault('position', next(f['at'] for f in building['flags']
                                                     if f.get('piece') == opening['id']))
        for key in ('roof', 'lights', 'fixtures', 'porch', 'porches'):
            building.pop(key, None)
        building.setdefault('stairs', [])
    normalized, validation_notes = twin_model.normalize(flat, preserve_read_lines=preserve_read_lines)
    sources = {b['id']: b for b in flat['buildings']}
    for building in normalized['buildings']:
        source = sources[building['id']]
        ghosts, replaced = room_reads[building['id']]
        polygons = {r['id']: r.get('polygon') for r in source['rooms']}
        _restore_polygons(building, polygons, replaced)
        building['rooms'].extend(deepcopy(ghosts))
        if preserve_read_lines:
            building['walls'] = graph.dedupe_separators(building['walls'])
        _separator_flags(building)
        live_ids = {p['id'] for name in ('walls', 'rooms', 'roofs', 'dormers', 'openings', 'anchors', 'items', 'devices', 'stairs')
                    for p in building.get(name, [])}
        building['flags'] = [f for f in building['flags'] if not isinstance(f.get('piece'), str)
                             or f['piece'] in live_ids]
        if preserve_joint_order:
            old = old_buildings.get(building['id'], {}).get('joints', [])
            # Reconstructing the same T joints from a whole-wall read can
            # discover them in a different order. Preserve the saved order.
            if {j['id']: j for j in old} == {j['id']: j for j in building['joints']}:
                building['joints'] = deepcopy(old)
    # The bridge must not rewrite site facts while changing the building schema.
    normalized['site'] = deepcopy(flat.get('site', {}))
    fire = normalized['site'].get('fire_pit')
    for pit in fire if isinstance(fire, list) else [fire] if isinstance(fire, dict) else []:
        if isinstance(pit, dict):
            pit.setdefault('shape', 'round')
    return normalized, notes + validation_notes


def flatten(model: dict) -> dict:
    """Return renderer-compatible schema 2 geometry and connected-model extras."""
    model, _ = _migrate_extensions(model)
    flat = deepcopy(model)
    flat['schema'] = twin_plan.SCHEMA
    for building in flat.get('buildings', []):
        building['walls'] = [w for w in building.get('walls', []) if w.get('state') != 'proposal']
        points = {j['id']: j['at'] for j in building.get('joints', [])}
        for level in building['levels']:
            joints = {j['id']: j['at'] for j in building['joints'] if j['level'] == level['id']}
            walls = [w for w in building['walls'] if w['level'] == level['id']]
            derived, split = graph.split_crossings(joints, [w for w in walls if w.get('state') != 'ghost'])
            for jid, at in derived.items():
                if jid not in joints:
                    building['joints'].append({'id': jid, 'level': level['id'], 'at': at, 'derived': True})
            footprints = graph.footprints(joints, walls)
            split_footprints = graph.footprints(derived, split)
            # T-junctions affect the faces even though the read's wall stays whole.
            runs, owner = {}, None
            wall_ids = {w['id'] for w in walls}
            for part in split:
                if part['id'] in wall_ids:
                    owner = part['id']
                if part['id'] in split_footprints:
                    runs.setdefault(owner, []).append(split_footprints[part['id']])
            for wid, parts in runs.items():
                footprints[wid] = [parts[0][0], parts[-1][1], parts[-1][2], parts[0][3]]
            for wall in walls:
                wall.update({'from': list(points[wall['joints'][0]]), 'to': list(points[wall['joints'][1]])})
                if wall['id'] in footprints:
                    wall['footprint'] = footprints[wall['id']]
        roof_by_id = {r['id']: r for r in building.get('roofs', []) if r.get('state') != 'proposal'}
        sections = [s for roof in roof_by_id.values() for s in roofs.to_sections(roof)]
        for dormer in building.get('dormers', []):
            if dormer.get('state') not in ('ghost', 'proposal') and dormer.get('roof') in roof_by_id:
                sections.extend(_dormer_sections(dormer, roof_by_id[dormer['roof']]))
        for section in sections:
            if section.get('ends') and all(style == section['kind'] for style in section['ends'].values()):
                section.pop('ends')
        building['roof'] = {'sections': sections, 'extensions': deepcopy(building.get('extensions', [])),
                            'flags': [{k: deepcopy(v) for k, v in f.items() if k != 'at'}
                                      for f in building.get('flags', []) if 'block_rect' in f]}
        choices = [{**{k: deepcopy(s[k]) for k in ('kind', 'ridge', 'ends', 'pitch', 'plate',
                                                    'overhang', 'low_side', *CHOICE_FIELDS) if k in s},
                    'rect': deepcopy(block), 'src': {'person': True}}
                   for s in sections if s.get('src', {}).get('person') and (block := roofs.choice_block(s))]
        if choices:
            # Legacy cards read choices; ownership remains the schema-3 truth.
            building['roof']['choices'] = choices
        openings = []
        for opening in building.get('openings', []):
            if opening.get('state') == 'proposal':
                continue
            wall = next((w for w in building['walls'] if w['id'] == opening.get('wall')), None)
            if wall is not None and twin_plan._number(opening.get('at')):
                from services.twin_floors import opening_reference
                reference, step = opening_reference(building, wall, opening['at'])
                if reference:
                    opening['floor_reference_ft'] = reference
                else:
                    opening.pop('floor_reference_ft', None)
                if step:
                    opening['step_down_ft'] = step
                else:
                    opening.pop('step_down_ft', None)
            if isinstance(opening.get('gable'), dict):
                host = opening['gable']
                roof = roof_by_id.get(host.get('roof'))
                if roof is not None and type(host.get('edge')) is int and 0 <= host['edge'] < len(roof['area']):
                    a, b = list(_segments(roof['area']))[host['edge']]
                    length = math.dist(a, b)
                    axis = 0 if abs(a[0] - b[0]) < _EPS else 1
                    point = [a[i] + (b[i] - a[i]) * opening['at'] / length for i in (0, 1)]
                    section = next((s for s in sections if s.get('roof') == roof['id']
                                    and all(s['rect'][i] - _EPS <= point[i] <= s['rect'][i + 2] + _EPS for i in (0, 1))), None)
                    opening.update(gable='front' if a[axis] == min(p[axis] for p in roof['area']) else 'rear',
                                   section=section['id'] if section else roof['id'])
                    opening['y' if axis == 0 else 'x'] = point[1 - axis]
            openings.append(opening)
        building['openings'] = openings
        building['lights'], building['fixtures'] = [], []
        geometry = hosts.snapshot(building)
        for name, target in (('anchors', 'lights'), ('items', 'fixtures')):
            for piece in building.get(name, []):
                if name == 'anchors' and piece.get('kind') != 'light':
                    continue
                if name == 'items' and 'rect' not in piece:
                    continue
                detail = deepcopy(piece)
                surface = hosts._surface(geometry, piece.get('host', {}))
                if surface is not None:
                    detail['level'] = surface.get('level')
                try:
                    point = hosts.world_point(building, piece['host'], piece.get('offset', 0))[:2]
                except ValueError:
                    point = piece.get('position', piece.get('at'))
                if point is None:
                    continue
                if name == 'anchors':
                    detail['at'] = list(point)
                else:
                    x0, y0, x1, y1 = detail['rect']
                    width, depth = x1 - x0, y1 - y0
                    detail['rect'] = [point[0] - width / 2, point[1] - depth / 2,
                                      point[0] + width / 2, point[1] + depth / 2]
                building[target].append(detail)
        building['porches'] = deepcopy(building.get('porches_detail', []))
        # The room owns person edits; the detail supplies the read columns and
        # deck height. Never let a stale detail undo a foundation shelf edit.
        for room in building['rooms']:
            if room.get('kind') != 'porch' or room.get('state') == 'ghost' or not twin_plan._polygon(room.get('polygon')):
                continue
            porch = next((p for p in building['porches'] if p.get('id') == room['id']), None)
            if porch is None:
                porch = {'id': room['id'], 'floor': next(l['elevation'] for l in building['levels'] if l['id'] == room['level']), 'columns': []}
                building['porches'].append(porch)
            porch['foundation'] = deepcopy(room.get('foundation', twin_porches.DEFAULT))
            porch.update(polygon=deepcopy(room['polygon']), level=room['level'])
    return flat
