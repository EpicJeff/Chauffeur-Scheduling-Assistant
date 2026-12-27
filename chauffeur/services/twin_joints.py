"""Explicit, in-place joint repair for one building, in feet.

This is a publication pass, not a loader or a normalizer. Person geometry is
an anchor; read geometry may join it even when it is off the inch grid.
"""
from copy import deepcopy
from collections import Counter
import math

from services import twin_plan
from services import twin_model_graph as graph
from services.twin_model_supports import is_supported


_EPS = 1e-9
_SQUARE = math.tan(math.radians(3))
_PARALLEL = math.cos(math.radians(3))
_MEETING_TOLERANCE = .05
WALL_JOG_STEP = 'wall_jog'
FIXED_TILE_CONFIDENCE = .75
TILE_NUDGE = .5  # feet


def tentative_tile_wall(wall):
    src = wall.get('src', {})
    return (src.get('step', '').startswith('draft_tiles-') and not src.get('person')
            and wall.get('confidence', 1) < FIXED_TILE_CONFIDENCE)


def _person(piece, pinned=()):
    return bool((piece.get('src') or {}).get('person')) or piece.get('id') in pinned


def _inch(value):
    return round(value * 12) / 12


def _roundable(piece):
    # Shell dimensions come from an accepted footprint, not a drawing read.
    return not _person(piece) and (piece.get('src') or {}).get('step') != 'shell'


def _axis(wall, near=False):
    """The coordinate constant along a horizontal or vertical wall."""
    dx, dy = [abs(wall['to'][i] - wall['from'][i]) for i in (0, 1)]
    if dy <= (_SQUARE * dx if near else _EPS):
        return 1
    if dx <= (_SQUARE * dy if near else _EPS):
        return 0
    return None


def _overlap(a, b, c, d):
    return min(max(a, b), max(c, d)) - max(min(a, b), min(c, d))


def _project(point, wall, segment=False):
    a, b = wall['from'], wall['to']
    delta = [b[i] - a[i] for i in (0, 1)]
    length2 = sum(v * v for v in delta)
    t = sum((point[i] - a[i]) * delta[i] for i in (0, 1)) / length2
    if segment:
        t = max(0, min(1, t))
    projected = [a[i] + t * delta[i] for i in (0, 1)]
    return list(point) if math.dist(point, projected) <= _EPS else projected


def read_wall_part(wall):
    """Project a connected wall part back onto its observed trace."""
    read = wall.get('read_geometry') or wall
    if not {'from', 'to'} <= read.keys() or math.dist(read['from'], read['to']) <= _EPS:
        read = wall
    return {key: _project(wall[key], read, segment=True) for key in ('from', 'to')}


def keeps_direction(wall, ends):
    before = graph._delta(wall['from'], wall['to'])
    after = graph._delta(*ends)
    span = math.hypot(*before) * math.hypot(*after)
    return span > _EPS and sum(a * b for a, b in zip(before, after)) >= math.cos(math.radians(1)) * span


def offset_wall_ends(wall, key, other, other_key):
    """Whether facing, nearly parallel ends lie on distinct lines."""
    # Drawn exterior steps already have a return in the outline. A gap between
    # facade segments alone provides no evidence for a step.
    if (wall.get('exterior') and other.get('exterior')) or any(
            w.get('kind') == 'separator' or w.get('src', {}).get('step') == WALL_JOG_STEP
            for w in (wall, other)):
        return False
    a, b = wall[key], other[other_key]
    u = [wall['to' if key == 'from' else 'from'][i] - a[i] for i in (0, 1)]
    v = [other['to' if other_key == 'from' else 'from'][i] - b[i] for i in (0, 1)]
    lengths = math.hypot(*u) * math.hypot(*v)
    datum = max(.25, _thickness(wall) / 2, _thickness(other) / 2)
    return (lengths > _EPS
            and sum(x * y for x, y in zip(u, v)) <= -_PARALLEL * lengths
            and math.dist(a, _project(a, other)) > datum + _EPS
            and math.dist(b, _project(b, wall)) > datum + _EPS)


def _thickness(wall):
    return wall.get('thickness', .5 if wall.get('exterior') else .33)


def jog_separations(ends):
    """Keep the two original ends and any T's carrier tip distinct."""
    indices = {(w['id'], key): i for i, (w, key) in enumerate(ends)}
    for i, (jog, key) in enumerate(ends):
        joins = jog.get('src', {}).get('joins')
        if not joins or jog['src'].get('step') != WALL_JOG_STEP:
            continue
        side = 0 if key == 'from' else 1
        tip = indices.get(tuple(joins[side]))
        if tip is None:
            continue
        wall, wall_key = ends[tip]
        if math.dist(jog[key], wall[wall_key]) > _MEETING_TOLERANCE + _EPS:
            yield i, tip  # the jog lands inside the carrier span
        if side == 0:
            other_tip = indices.get(tuple(joins[1]))
            if other_tip is not None:
                yield tip, other_tip


def _touches_wall(point, walls, tolerance=_EPS):
    return any(math.dist(point, _project(point, wall, segment=True)) <= tolerance for wall in walls
               if math.dist(wall['from'], wall['to']) > _EPS)


def _shared_partition(ends, supports, pinned):
    """Find a real partition each offset run can meet along its own line."""
    candidates = []
    for wall in supports:
        if wall.get('kind') == 'separator' or wall.get('src', {}).get('step') == WALL_JOG_STEP:
            continue
        start, finish = wall['from'], wall['to']
        span = graph._delta(start, finish)
        landings = []
        for run, key in ends:
            point = run[key]
            far_end = run['to' if key == 'from' else 'from']
            direction = graph._delta(far_end, point)
            if abs(graph._cross(direction, span)) <= _SQUARE * math.hypot(*direction) * math.hypot(*span):
                break
            landing = graph._intersection(point, direction, start, span)
            distance = math.dist(point, landing)
            if (distance > (0 if _person(run, pinned) else 1) + _EPS
                    or not _touches_wall(landing, [wall])
                    or sum(a * b for a, b in zip(direction, graph._delta(far_end, landing))) <= _EPS):
                break
            # Do not detach a tip that already joins a different wall.
            if distance > _EPS and _touches_wall(point, [w for w in supports if w is not wall]):
                break
            landings.append((distance, landing))
        if len(landings) == 2:
            candidates.append(landings)
    best = min(candidates, key=lambda pair: sum(d for d, _ in pair), default=[])
    return [point for _, point in best]


def _join_offset_ends(ends, pairs, walls, counts, pinned):
    """Close offsets with a short wall, ending on the carrier span when possible."""
    added = []
    used = {w['id'] for w in walls}

    for _, i, j in pairs:
        first, second = sorted((ends[i], ends[j]), key=lambda end: math.dist(end[0]['from'], end[0]['to']))
        short, short_end = first
        long, long_end = second
        a, b = short[short_end], long[long_end]
        if not _MEETING_TOLERANCE < math.dist(a, b) <= 1 + _EPS:
            continue
        supports = [w for w in walls + added if w is not short and w is not long]
        landings = _shared_partition((first, second), supports, pinned)
        if landings:
            for (wall, key), landing in zip((first, second), landings):
                if math.dist(wall[key], landing) > _EPS:
                    wall[key] = landing
                    counts['corners'].add((wall['id'], key))
            continue
        a_joined, b_joined = _touches_wall(a, supports), _touches_wall(b, supports)
        if a_joined and b_joined:
            continue
        jog_id = f"{short['id'].replace('~', ':')}:jog-{short_end}"
        if jog_id in used:
            continue
        # Aim at the longer carrier, unless the other end is already on a
        # wall. Project onto the datum and extend an open run along that line.
        choices = [(long, long_end, a), (short, short_end, b)]
        if a_joined:
            choices.reverse()
        for carrier, key, point in choices:
            foot = _project(point, carrier)
            if math.dist(point, foot) <= _MEETING_TOLERANCE:
                continue
            nearest = _project(point, carrier, segment=True)
            extends = math.dist(foot, nearest) > _EPS
            if extends and (_person(carrier, pinned) or math.dist(nearest, carrier[key]) > _EPS):
                continue
            if extends:
                carrier[key] = foot
            a, b = (point, foot) if carrier is long else (foot, point)
            break
        else:
            continue
        used.add(jog_id)
        added.append({'id': jog_id, 'level': short['level'], 'from': list(a), 'to': list(b),
                      'exterior': False, 'height': min(short['height'], long['height']),
                      'thickness': min(_thickness(short), _thickness(long)), 'state': 'settled',
                      'src': {'sheet': '', 'page': 0, 'step': WALL_JOG_STEP,
                              'joins': [[short['id'], short_end], [long['id'], long_end]]}})
        counts['jogs'].add(jog_id)
    return added


class _Groups:
    """Small constraint groups, refusing incompatible fixed coordinates."""
    def __init__(self, count, fixed=None):
        self.owner = list(range(count))
        self.members = {i: {i} for i in range(count)}
        self.fixed = dict(fixed or {})

    def join(self, a, b):
        a, b = self.owner[a], self.owner[b]
        if a == b:
            return True
        if a in self.fixed and b in self.fixed and self.fixed[a] != self.fixed[b]:
            return False
        if b in self.fixed:
            self.fixed[a] = self.fixed[b]
        for i in self.members[b]:
            self.owner[i] = a
        self.members[a].update(self.members.pop(b))
        self.fixed.pop(b, None)
        return True


def _walls_on_level(walls, lower, counts, pinned):
    ends = [(w, key) for w in walls for key in ('from', 'to')]
    points = [list(w[key]) for w, key in ends]
    corners = _Groups(len(ends))
    # Keep existing joints as constraints, but only bridge genuinely open
    # ends. Otherwise a short jog's two joined corners merge into one.
    jog_ends = {i for i, (wall, _) in enumerate(ends) if wall.get('src', {}).get('step') == WALL_JOG_STEP}
    closed = {i for i, point in enumerate(points) if any(
        ends[i][0] is not ends[j][0] and math.dist(point, other) <= .05 + _EPS
        for j, other in enumerate(points))}
    pairs = sorted((math.dist(a, b), i, j) for i, a in enumerate(points)
                   for j, b in enumerate(points[:i])
                   if ends[i][0] is not ends[j][0] and
                   (math.dist(a, b) <= .05 + _EPS or
                    (math.dist(a, b) <= 1 + _EPS and
                     ((i not in closed and j not in closed)
                      or (i in jog_ends and j not in closed) or (j in jog_ends and i not in closed)))))
    offsets = [(distance, i, j) for distance, i, j in pairs
               if i not in closed and j not in closed
               and not all(_person(w, pinned) for w, _ in (ends[i], ends[j]))
               and distance > _MEETING_TOLERANCE and offset_wall_ends(*ends[i], *ends[j])]
    separate = {(i, j) for _, i, j in offsets}
    separate.update((max(i, j), min(i, j)) for i, j in jog_separations(ends))
    for _, i, j in pairs:
        a, b = corners.owner[i], corners.owner[j]
        if a == b:
            continue
        members = corners.members[a] | corners.members[b]
        # No chain of near ends may drag a distant end into a weld, or fold a
        # short wall onto itself. Distinct person corners remain distinct.
        if len({id(ends[k][0]) for k in members}) != len(members):
            continue
        if any(math.dist(points[k], points[l]) > 1 + _EPS for k in members for l in members):
            continue
        if any((max(k, l), min(k, l)) in separate for k in corners.members[a] for l in corners.members[b]):
            continue
        anchors = {tuple(points[k]) for k in members if _person(ends[k][0], pinned)}
        if len(anchors) > 1:
            continue
        corners.join(i, j)
    joined = [members for members in corners.members.values()
              if len({tuple(points[k]) for k in members}) > 1]

    diagonal = {}
    for n, wall in enumerate(walls):
        if _person(wall, pinned) or not wall.get('exterior'):
            continue
        delta = [wall['to'][i] - wall['from'][i] for i in (0, 1)]
        candidates = []
        for support in lower:
            if not support.get('exterior') or _axis(support) is not None:
                continue
            vector = [support['to'][i] - support['from'][i] for i in (0, 1)]
            cross = abs(delta[0] * vector[1] - delta[1] * vector[0])
            if cross > math.sin(math.radians(3)) * math.hypot(*delta) * math.hypot(*vector):
                continue
            projected = [_project(p, support) for p in (wall['from'], wall['to'])]
            distance = max(math.dist(p, q) for p, q in zip((wall['from'], wall['to']), projected))
            along = 0 if abs(vector[0]) >= abs(vector[1]) else 1
            if distance <= 1 + _EPS and _overlap(projected[0][along], projected[1][along], support['from'][along], support['to'][along]) > _EPS:
                candidates.append((distance, projected))
        if candidates:
            distance, projected = min(candidates, key=lambda row: row[0])
            diagonal.update({2 * n: projected[0], 2 * n + 1: projected[1]})
            if distance > _EPS:
                counts['upper'].add(id(wall))
    coordinates = []
    for axis in (0, 1):
        fixed = {i: p[axis] for i, p in enumerate(points) if _person(ends[i][0], pinned)}
        for members in corners.members.values():
            if not members.intersection(fixed):
                fixed.update({i: points[i][axis] for i in members & jog_ends})
        # A diagonal bearing line can also be off the inch grid. As with a
        # person end, the joint takes precedence over coordinate rounding.
        fixed.update({i: p[axis] for i, p in diagonal.items()})
        groups = _Groups(len(ends), fixed)
        for members in corners.members.values():
            first = min(members)
            for i in members:
                groups.join(first, i)
        for n, wall in enumerate(walls):
            if not _person(wall, pinned) and _axis(wall, near=True) == axis:
                groups.join(2 * n, 2 * n + 1)
        # Lower floors have already settled. Only the floor immediately below
        # supplies anchors, and only overlapping parallel exterior walls do.
        for n, wall in enumerate(walls):
            if _person(wall, pinned) or not wall.get('exterior') or _axis(wall, near=True) != axis:
                continue
            other = 1 - axis
            candidates = [w for w in lower if w.get('exterior') and _axis(w) == axis
                          and _overlap(w['from'][other], w['to'][other],
                                       wall['from'][other], wall['to'][other]) > _EPS
                          and max(abs(p[axis] - w['from'][axis])
                                  for p in (wall['from'], wall['to'])) <= 1 + _EPS]
            if candidates:
                support = min(candidates, key=lambda w: sum(abs(p[axis] - w['from'][axis])
                                                           for p in (wall['from'], wall['to'])))
                roots = {groups.owner[2 * n], groups.owner[2 * n + 1]}
                value = support['from'][axis]
                if all(r not in groups.fixed or groups.fixed[r] == value for r in roots):
                    for r in roots:
                        groups.fixed[r] = value
                    if any(abs(p[axis] - value) > _EPS for p in (wall['from'], wall['to'])):
                        counts['upper'].add(id(wall))
        values = {}
        for root, members in groups.members.items():
            value = sum(points[i][axis] for i in members) / len(members)
            if all(_roundable(ends[i][0]) for i in members):
                value = _inch(value)
            elif len({points[i][axis] for i in members}) == 1:
                value = points[min(members)][axis]
            values[root] = (groups.fixed[root] if root in groups.fixed else
                            value)
        coordinates.append([values[groups.owner[i]] for i in range(len(ends))])
    for i, (wall, key) in enumerate(ends):
        if not _person(wall, pinned):
            wall[key] = [coordinates[axis][i] for axis in (0, 1)]
    for members in joined:
        if len({tuple(ends[i][0][ends[i][1]]) for i in members}) == 1:
            counts['corners'].add(tuple(sorted((id(ends[i][0]), ends[i][1]) for i in members)))
    for n, wall in enumerate(walls):
        if not _person(wall, pinned) and points[2 * n:2 * n + 2] != [wall['from'], wall['to']]:
            axis = _axis(wall)
            if axis is not None and points[2 * n][axis] != points[2 * n + 1][axis]:
                counts['square'].add(id(wall))
    return _join_offset_ends(ends, offsets, walls, counts, pinned)


def _edges(section):
    x0, y0, x1, y1 = section['rect']
    return [(0, x0, y0, y1), (1, y0, x0, x1),
            (0, x1, y0, y1), (1, y1, x0, x1)]


def _bearing(building, section, edge):
    axis, _, start, end = edge
    levels = {l['id']: l for l in building.get('levels', [])}
    candidates = [w for w in building.get('walls', [])
                  if w.get('state') != 'ghost' and w.get('exterior') and _axis(w) == axis
                  and levels[w['level']]['elevation'] < section['plate']
                  and (not section.get('level') or section['level'] == w['level'])
                  and _overlap(start, end, w['from'][1 - axis], w['to'][1 - axis]) > _EPS]
    if not candidates:
        return []
    # A lower roof must not attach to a wall upstairs on the same plan line.
    distance = min(abs(levels[w['level']]['elevation'] + w['height'] - section['plate'])
                   for w in candidates)
    return [w for w in candidates
            if abs(levels[w['level']]['elevation'] + w['height'] - section['plate']) <= distance + _EPS]


def _meeting(a, b):
    for axis, line, start, end in _edges(a):
        for other_axis, other_line, c, d in _edges(b):
            if axis == other_axis and abs(line - other_line) <= _EPS and _overlap(start, end, c, d) > _EPS:
                return True
    return False


def _roof(building, counts, pinned):
    from services.twin_model_roofs import valley_edges

    sections = [s for s in building.get('roof', {}).get('sections', [])
                if s.get('state') != 'ghost' and not is_supported(s)]
    for section in sections:
        if _person(section, pinned):
            continue
        shape = section['rect']
        derived = valley_edges(section)
        bearing = section['block'] if derived else shape
        rect = [_inch(v) for v in bearing] if _roundable(section) else list(bearing)
        moved = []
        for i, edge in enumerate(_edges({'rect': bearing})):
            if i in derived:
                rect[i] = shape[i]
                continue
            axis, line, _, _ = edge
            candidates = [w for w in _bearing(building, section, edge)
                          if abs(w['from'][axis] - line) <= 1.5 + _EPS]
            if candidates:
                support = min(candidates, key=lambda w: abs(w['from'][axis] - line))
                rect[i] = support['from'][axis]
                if abs(rect[i] - line) > _EPS:
                    moved.append(i)
        if rect[0] < rect[2] and rect[1] < rect[3]:
            # A wall can catch one edge of a porch roof while moving it off
            # the porch footprint that supports the rest of the section.
            if (rect != section['rect'] and section_on_porch(building, section)
                    and not section_on_porch(building, {**section, 'rect': rect})):
                continue
            section['rect'] = rect
            if derived:
                section['valley_rect'] = list(rect)
                section['valley_edges'] = list(derived)
            counts['edges'].update((id(section), i) for i in moved)
    # Solve plate joints together, so wall-top snapping and equalising neighbours
    # cannot undo one another on the next pass.
    groups = _Groups(len(sections), {i: s['plate'] for i, s in enumerate(sections) if _person(s, pinned)})
    for i, a in enumerate(sections):
        for j, b in enumerate(sections[:i]):
            if abs(a['plate'] - b['plate']) <= .5 + _EPS and _meeting(a, b):
                # An independently supported porch plate must not set the
                # plate of a roof derived from the house's wall blocks.
                if ((a.get('block') and section_on_porch(building, b))
                        or (b.get('block') and section_on_porch(building, a))):
                    continue
                members = groups.members[groups.owner[i]] | groups.members[groups.owner[j]]
                if max(sections[k]['plate'] for k in members) - min(sections[k]['plate'] for k in members) <= .5 + _EPS:
                    groups.join(i, j)
    levels = {l['id']: l for l in building.get('levels', [])}
    for root, members in groups.members.items():
        if root in groups.fixed:
            value = groups.fixed[root]
        else:
            tops = [levels[w['level']]['elevation'] + w['height']
                    for i in members for edge in _edges(sections[i])
                    for w in _bearing(building, sections[i], edge)
                    if abs(w['from'][edge[0]] - edge[1]) <= _EPS]
            tops = [top for top in tops if all(abs(top - sections[i]['plate']) <= 1.5 + _EPS for i in members)]
            value = (min(tops, key=lambda top: sum(abs(top - sections[i]['plate']) for i in members))
                     if tops else sections[min(members)]['plate'])
        for i in members:
            if not _person(sections[i], pinned) and sections[i]['plate'] != value:
                sections[i]['plate'] = value
                counts['plates'].add(id(sections[i]))


def _awning_walls(building, awning):
    levels = {l['id']: l for l in building.get('levels', [])}
    return [w for w in building.get('walls', []) if w.get('exterior') and w.get('state') != 'ghost'
            and levels[w['level']]['elevation'] <= awning['eave'] < levels[w['level']]['elevation'] + w['height']]


def _awning_support(building, awning):
    candidates = _awning_walls(building, awning)
    existing = next((w for w in candidates if w['id'] == awning.get('wall')), None)
    if existing:
        return existing
    section = next((s for s in building.get('roof', {}).get('sections', [])
                    if s['id'] == awning.get('section')), None)
    if not section:
        return None
    ranked = []
    for wall in candidates:
        axis = _axis(wall, near=True)
        if axis is None:
            continue
        along = 1 - axis
        if min(wall['from'][along], wall['to'][along]) > awning['x0'] + _EPS or max(wall['from'][along], wall['to'][along]) < awning['x1'] - _EPS:
            continue
        line = (wall['from'][axis] + wall['to'][axis]) / 2
        # The section locates the awning's face; a projecting bay wall within
        # the roof-edge tolerance wins by proximity. Side spans run along y.
        distance = min(abs(line - section['rect'][axis]), abs(line - section['rect'][axis + 2]))
        if distance <= 1.5 + _EPS:
            front_distance = abs(line - section['rect'][1]) if axis == 1 else math.inf
            ranked.append((distance, front_distance, axis != 1, wall))
    return min(ranked, key=lambda row: row[:3])[3] if ranked else None


def _snap(building, pinned_walls, pinned_roofs, *, preserve_directions=False):
    before = deepcopy(building)
    counts = {key: set() for key in ('corners', 'square', 'upper', 'edges', 'plates', 'awnings', 'jogs', 'obsolete_jogs')}
    levels = sorted(building.get('levels', []), key=lambda l: l['elevation'])
    walls = building.get('walls', [])
    if any(w.get('src', {}).get('step') == WALL_JOG_STEP for w in walls):
        hosts = {o.get('wall') for o in building.get('openings', [])}
        for jog in walls:
            if (jog.get('src', {}).get('step') != WALL_JOG_STEP
                    or _person(jog, pinned_walls) or jog['id'] in hosts):
                continue
            supports = [w for w in walls if w['level'] == jog['level'] and w.get('state') != 'ghost'
                        and w.get('kind') != 'separator' and w.get('src', {}).get('step') != WALL_JOG_STEP]
            if not all(_touches_wall(jog[end], supports, _MEETING_TOLERANCE) for end in ('from', 'to')):
                counts['obsolete_jogs'].add(jog['id'])
        walls[:] = [w for w in walls if w['id'] not in counts['obsolete_jogs']]
    for level in levels:
        if _roundable(level):
            for key in ('outline', 'enclosed_outline'):
                if level.get(key):
                    level[key] = [[_inch(v) for v in p] for p in level[key]]
    # Resolve newly coincident constraints before publication, rather than
    # needing a second call to finish a corner exposed by squaring/rounding.
    for _ in range(len(building.get('walls', [])) + len(building.get('roof', {}).get('sections', [])) + 2):
        previous = deepcopy(building)
        lower = []
        for level in levels:
            walls = [w for w in building.get('walls', []) if w['level'] == level['id']
                     and w.get('state') != 'ghost' and not tentative_tile_wall(w)
                     and (not preserve_directions or w.get('kind') != 'separator')]
            jogs = _walls_on_level(walls, lower, counts, pinned_walls)
            if jogs:
                building['walls'].extend(jogs)
            lower = walls + jogs
        _roof(building, counts, pinned_roofs)
        if building == previous:
            break
    for awning in building.get('roof', {}).get('extensions', []):
        if awning.get('kind') == 'awning' and not _person(awning):
            support = _awning_support(building, awning)
            if support and awning.get('wall') != support['id']:
                awning['wall'] = support['id']
                counts['awnings'].add(id(awning))
    if before == building:
        return []
    phrases = {'corners': ('Joined', 'wall corner'), 'square': ('Squared', 'wall'),
               'jogs': ('Joined', 'wall offset'), 'obsolete_jogs': ('Removed', 'obsolete wall jog'),
               'upper': ('Lined up', 'upper-floor wall'), 'edges': ('Lined up', 'roof edge'),
               'plates': ('Levelled', 'roof plate'), 'awnings': ('Attached', 'awning')}
    notes = [f'{verb} {len(counts[key])} {noun}' + ('' if len(counts[key]) == 1 else 's') +
             (' with their walls.' if key == 'edges' else '.')
             for key, (verb, noun) in phrases.items() if counts[key]]
    if not notes:
        notes.append('Rounded 1 building to the nearest inch.')
    return notes


def snap(building: dict, *, fixed_walls=(), preserve_directions=False) -> list[str]:
    """Repair building joints in place; return counted, plain-sentence notes."""
    before = deepcopy(building)
    original_walls = {w['id']: w for w in before.get('walls', [])}
    centres = {}
    for opening in before.get('openings', []):
        wall = original_walls.get(opening.get('wall'))
        if wall:
            length = math.dist(wall['from'], wall['to'])
            if length > _EPS:
                centres[opening['id']] = [wall['from'][i] + opening['at'] *
                                          (wall['to'][i] - wall['from'][i]) / length for i in (0, 1)]
    pinned_walls, pinned_roofs = set(fixed_walls), set()
    if preserve_directions:
        # Already published T-splits meet fractional-foot rooms datums. An
        # inch-rounding pass would reopen those joints on the next read.
        pinned_walls.update(w['id'] for w in original_walls.values()
                            if w.get('joints') or w.get('src', {}).get('step', '').startswith('draft_rooms'))
    # Publication normalizes again. Do not let a shorter carrier silently
    # delete an existing window or door, including one placed by a person.
    while True:
        notes = _snap(building, pinned_walls, pinned_roofs, preserve_directions=preserve_directions)
        walls = {w['id']: w for w in building.get('walls', [])}
        # `at` is measured from the carrier's from end. Keep the opening's
        # world centre even when its provenance differs from the moved wall.
        # Reproject from the original centre on every retry, never cumulatively.
        for opening in building.get('openings', []):
            centre = centres.get(opening['id'])
            wall = walls.get(opening.get('wall'))
            if centre is None or wall is None:
                continue
            original = original_walls[wall['id']]
            if all(wall[key] == original[key] for key in ('from', 'to')):
                continue
            length = math.dist(wall['from'], wall['to'])
            if length > _EPS:
                at = sum((centre[i] - wall['from'][i]) * (wall['to'][i] - wall['from'][i])
                         for i in (0, 1)) / length
                opening['at'] = max(0, min(length, at))
        roofs = {s['id']: s for s in building.get('roof', {}).get('sections', [])}
        invalid = [o for o in building.get('openings', [])
                   if twin_plan._opening_error(o, walls, roofs)]
        new_walls = {o['wall'] for o in invalid if 'wall' in o} - pinned_walls
        new_walls.update(w['id'] for w in walls.values()
                         if math.dist(w['from'], w['to']) <= _EPS and w['id'] not in pinned_walls)
        if preserve_directions:
            new_walls.update(w['id'] for w in walls.values() if w['id'] in original_walls
                             and w['id'] not in pinned_walls and w.get('kind') != 'separator'
                             and not keeps_direction(original_walls[w['id']], (w['from'], w['to'])))
        new_roofs = {o['section'] for o in invalid if 'section' in o} - pinned_roofs
        if not new_walls and not new_roofs:
            return notes
        pinned_walls.update(new_walls)
        pinned_roofs.update(new_roofs)
        building.clear()
        building.update(deepcopy(before))


def _open_corners(walls, closing=None):
    ends = [(wall, key) for wall in walls for key in ('from', 'to')
            if not any(other is not wall and math.dist(wall[key], _project(wall[key], other, segment=True)) <= _EPS
                       for other in (walls if closing is None else closing))]
    # Two separated ends approaching the same intersection are one open
    # corner. Match the nearest such pair first; do not pair a wall with itself
    # or ends whose intersection is back inside either wall's span.
    pairs = []
    for i, (wall, key) in enumerate(ends):
        p = wall[key]
        u = [p[k] - wall['to' if key == 'from' else 'from'][k] for k in (0, 1)]
        for j, (other, other_key) in enumerate(ends[:i]):
            if other is wall:
                continue
            q = other[other_key]
            v = [q[k] - other['to' if other_key == 'from' else 'from'][k] for k in (0, 1)]
            delta = [q[k] - p[k] for k in (0, 1)]
            cross = u[0] * v[1] - u[1] * v[0]
            if abs(cross) > _EPS:
                t = (delta[0] * v[1] - delta[1] * v[0]) / cross
                s = (delta[0] * u[1] - delta[1] * u[0]) / cross
                if t < -_EPS or s < -_EPS:
                    continue
                distance = t * math.hypot(*u) + s * math.hypot(*v)
            else:
                if abs(delta[0] * u[1] - delta[1] * u[0]) > _EPS:
                    continue
                if sum(delta[k] * u[k] for k in (0, 1)) < -_EPS or sum(-delta[k] * v[k] for k in (0, 1)) < -_EPS:
                    continue
                distance = math.dist(p, q)
            pairs.append((distance, i, j))
    paired = set()
    count = len(ends)
    for _, i, j in sorted(pairs):
        if i not in paired and j not in paired:
            paired.update((i, j))
            count -= 1
    return count


def _bounds(building):
    points = [w[key] for w in building.get('walls', []) if w.get('exterior') and w.get('state') != 'ghost'
              for key in ('from', 'to')]
    if not points:
        points = [p for level in building.get('levels', []) for p in level.get('outline') or []]
    if not points:
        points = [s['rect'][i:i + 2] for s in building.get('roof', {}).get('sections', [])
                  if not is_supported(s) for i in (0, 2)]
    return [min((p[i] for p in points), default=0) for i in (0, 1)] + [
        max((p[i] for p in points), default=0) for i in (0, 1)]


def _side(bounds, axis, line):
    return (('left', 'right') if axis == 0 else ('front', 'rear'))[
        abs(line - bounds[axis + 2]) < abs(line - bounds[axis])]


def _awning_location(building, awning, bounds):
    section = next((s for s in building.get('roof', {}).get('sections', [])
                    if s['id'] == awning.get('section')), None)
    wall = next((w for w in building.get('walls', []) if w['id'] == awning.get('wall')), None)
    # An unassigned awning uses its section's y0 face in the renderer. Even
    # when no wall spans its eave, an opening below can still identify it.
    if wall is None and section:
        wall = next((w for w in building.get('walls', []) if w.get('exterior') and w.get('state') != 'ghost'
                     and _axis(w, near=True) == 1
                     and abs(w['from'][1] - section['rect'][1]) <= 1.5 + _EPS
                     and _overlap(w['from'][0], w['to'][0], awning['x0'], awning['x1']) > _EPS), None)
    axis = _axis(wall, near=True) if wall else None
    axis = 1 if axis is None else axis
    line = sum(wall[key][axis] for key in ('from', 'to')) / 2 if wall else section['rect'][1] if section else bounds[1]
    side = _side(bounds, axis, line)
    if wall:
        length = math.dist(wall['from'], wall['to'])
        for opening in building.get('openings', []):
            if opening.get('wall') != wall['id'] or length <= _EPS:
                continue
            along = wall['from'][1 - axis] + opening['at'] * (wall['to'][1 - axis] - wall['from'][1 - axis]) / length
            if awning['x0'] <= along <= awning['x1']:
                return f'over the {opening["kind"]} on the {side}'
    return f'on the {side}'


def _feet(value):
    return f'{value:.1f}'.removesuffix('.0')


def _edge_in_outline(edge, polygon):
    """Require strict interior coverage, including across concave recesses."""
    if len(polygon) < 3:
        return False
    axis, line, start, end = edge
    along = 1 - axis
    spans, cuts = [], [start, end]
    for a, b in zip(polygon, polygon[1:] + polygon[:1]):
        if abs(a[axis] - b[axis]) <= _EPS:
            if abs(a[axis] - line) <= _EPS:
                spans.append(sorted((a[along], b[along])))
                cuts.extend(v for v in (a[along], b[along]) if start < v < end)
        elif min(a[axis], b[axis]) <= line <= max(a[axis], b[axis]):
            v = a[along] + (b[along] - a[along]) * (line - a[axis]) / (b[axis] - a[axis])
            if start < v < end:
                cuts.append(v)

    def inside(value):
        if any(lo - _EPS <= value <= hi + _EPS for lo, hi in spans):
            return False
        point = [line, value] if axis == 0 else [value, line]
        x, y = point
        result = False
        for a, b in zip(polygon, polygon[1:] + polygon[:1]):
            if (a[1] > y) != (b[1] > y) and x < a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]):
                result = not result
        return result

    cuts = sorted(set(cuts))
    return all(inside((a + b) / 2) for a, b in zip(cuts, cuts[1:]))


def report(building: dict) -> list[str]:
    """Describe remaining open corners, unsupported roof edges and awnings."""
    messages = Counter()
    bounds = _bounds(building)

    def add(singular, plural, count=1):
        messages[singular, plural] += count

    walls = [w for w in building.get('walls', []) if w.get('exterior') and w.get('state') != 'ghost']
    for level in building.get('levels', []):
        floor = [w for w in walls if w['level'] == level['id']]
        outline = level.get('outline', [])
        edges = [{'from': a, 'to': b} for a, b in zip(outline, outline[1:] + outline[:1])]
        knees = [w for w in building.get('walls', []) if w['level'] == level['id']
                 and not w.get('exterior') and w.get('state') != 'ghost' and edges
                 and all(min(math.dist(p, _project(p, e, segment=True)) for e in edges) <= .1 + _EPS
                         for p in [w['from'], w['to'],
                                   *[[w['from'][i] + (w['to'][i] - w['from'][i]) * t / 20
                                      for i in (0, 1)] for t in range(1, 20)]])]
        corners = _open_corners(floor, floor + knees)
        if corners:
            name = level.get('name') or 'floor'
            add(f'1 outside corner on the {name} does not meet.',
                f'{{count}} outside corners on the {name} do not meet.', corners)
    sections = [s for s in building.get('roof', {}).get('sections', [])
                if s.get('state') != 'ghost' and not is_supported(s)]

    def internal(section, edge):
        axis, line, start, end = edge
        rectangles = [s['rect'] for s in sections if s is not section
                      and s['rect'][axis] - .5 - _EPS <= line <= s['rect'][axis + 2] + .5 + _EPS]
        outlines = [l.get('outline', []) for l in building.get('levels', [])]
        cuts = [start, end]
        cuts.extend(v for r in rectangles for v in (r[1 - axis] - .5, r[3 - axis] + .5)
                    if start < v < end)
        for poly in outlines:
            for a, b in zip(poly, poly[1:] + poly[:1]):
                if abs(a[axis] - b[axis]) <= _EPS:
                    continue
                if min(a[axis], b[axis]) <= line <= max(a[axis], b[axis]):
                    v = a[1 - axis] + (b[1 - axis] - a[1 - axis]) * (line - a[axis]) / (b[axis] - a[axis])
                    if start < v < end:
                        cuts.append(v)
        cuts = sorted(set(cuts))
        return all(any(r[1 - axis] - .5 - _EPS <= lo and hi <= r[3 - axis] + .5 + _EPS for r in rectangles)
                   or any(_edge_in_outline((axis, line, lo, hi), poly) for poly in outlines)
                   for lo, hi in zip(cuts, cuts[1:]))

    for section in sections:
        tops = []
        porch_supported = section_on_porch(building, section)
        for edge in _edges(section):
            axis, line, start, end = edge
            candidates = _bearing(building, section, edge)
            levels = {l['id']: l for l in building.get('levels', [])}
            tops.extend(levels[w['level']]['elevation'] + w['height'] for w in candidates
                        if abs(w['from'][axis] - line) <= _EPS)
            # Inner joins are not unsupported eaves. Their bearing walls still
            # supply plate contacts (e.g. a cross-gable on the front wall).
            # Require full coverage so partial joins cannot conceal open ends.
            if internal(section, edge) or porch_supported:
                continue
            distance = min((abs(w['from'][axis] - line) for w in candidates), default=None)
            side = _side(bounds, axis, line)
            if distance is None:
                add(f'A roof edge over the {side} has no wall beneath it.',
                    f'{{count}} roof edges over the {side} have no wall beneath them.')
            elif distance > 1 / 12 + _EPS:
                add(f'A roof edge over the {side} is {_feet(distance)} ft from any wall.',
                    f'{{count}} roof edges over the {side} are {_feet(distance)} ft from any wall.')
        if tops:
            top = min(tops, key=lambda value: abs(value - section['plate']))
            gap = section['plate'] - top
            if abs(gap) > 1 / 12 + _EPS:
                direction = 'above' if gap > 0 else 'below'
                edge = min(_edges(section), key=lambda e: (
                    min(abs(e[1] - bounds[e[0]]), abs(e[1] - bounds[e[0] + 2])), e[0] != 1))
                side = _side(bounds, edge[0], edge[1])
                add(f'A roof plate over the {side} is {_feet(abs(gap))} ft {direction} its wall tops.',
                    f'{{count}} roof plates over the {side} are {_feet(abs(gap))} ft {direction} their wall tops.')
    for awning in building.get('roof', {}).get('extensions', []):
        if awning.get('kind') == 'awning' and not any(w['id'] == awning.get('wall') for w in _awning_walls(building, awning)):
            location = _awning_location(building, awning, bounds)
            add(f'The awning {location} has no wall to hang from.',
                f'{{count}} awnings {location} have no wall to hang from.')
    return [singular if count == 1 else plural.replace('{count}', str(count))
            for (singular, plural), count in messages.items()]


def section_on_porch(building, section):
    return (bool(twin_plan.porches(building)) and section_outside_outline(building, section)
            and porch_supports_section(building, section))


def section_outside_outline(building, section):
    """True when less than half the roof lies inside each floor's outline."""
    x0, y0, x1, y1 = section['rect']
    # Cell centres avoid counting a shared boundary as occupied room area.
    nx, ny = [max(1, min(64, math.ceil(span))) for span in (x1 - x0, y1 - y0)]
    samples = [[x0 + (i + .5) * (x1 - x0) / nx, y0 + (j + .5) * (y1 - y0) / ny]
               for i in range(nx) for j in range(ny)]
    def within(p, polygon):
        x, y = p
        inside = False
        for a, b in zip(polygon, polygon[1:] + polygon[:1]):
            if (a[1] > y) != (b[1] > y) and x < a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]):
                inside = not inside
            if math.dist(p, _project(p, {'from': a, 'to': b}, segment=True)) <= 1e-6:
                return True
        return inside
    return all(sum(within(p, level.get('outline', [])) for p in samples) < len(samples) / 2
               for level in building.get('levels', []))


def porch_supports_section(building, section):
    """Use the draft's porch polygon/column support rule for a roof rectangle."""
    x0, y0, x1, y1 = section['rect']
    corners = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    def in_rect(p):
        return x0 - _EPS <= p[0] <= x1 + _EPS and y0 - _EPS <= p[1] <= y1 + _EPS
    for porch in twin_plan.porches(building):
        polygon = porch.get('polygon', [])
        if polygon and all(in_rect(p) for p in polygon):
            return True
        if any(in_rect(c['at']) for c in porch.get('columns', [])):
            return True
        if polygon:
            edges = [{'from': a, 'to': b} for a, b in zip(polygon, polygon[1:] + polygon[:1])]
            samples = [p for a, b in zip(corners, corners[1:] + corners[:1])
                       for p in [[a[i] + (b[i] - a[i]) * t / max(1, math.ceil(math.dist(a, b) * 2))
                                  for i in (0, 1)] for t in range(max(1, math.ceil(math.dist(a, b) * 2)))]]
            def inside(p):
                x, y = p
                hit = False
                for a, b in zip(polygon, polygon[1:] + polygon[:1]):
                    if (a[1] > y) != (b[1] > y) and x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]:
                        hit = not hit
                return hit or any(math.dist(p, _project(p, e, segment=True)) <= _EPS for e in edges)
            if all(inside(p) for p in samples):
                return True
    return False
