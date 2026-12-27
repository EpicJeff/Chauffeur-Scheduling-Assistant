"""Check a floor's generated partitions against the ink on its registered sheets."""

from collections import defaultdict
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, replace
import math
import uuid

from shapely.geometry import LineString, Point, Polygon

from services import twin_stairs
from services.twin_joints import _MEETING_TOLERANCE


CONFIRM = .6
ADD = .8
ADD_SUPPORT = .6
ABSENT = .8
MAX_ANGLE = math.tan(math.radians(3))
ALIGNED = .1
NEAR = 1.5
JOIN = .25
DOOR_GAP = 8
ADD_GAP = 6
END_SNAP = .5
SQUARE_OVERRUN = .8
DELETED_COVERAGE = .8
MIN_QUESTION = 2
MIN_STEP = 3
MISSING_LENGTH = 8
EMPTY_WALL = 'The drawing shows no wall here. Check it.'
MISSING_WALL = 'The drawing shows a wall here that was not built.'
FLAG_SOURCE = 'drawn walls'
RESTORE_DELETED = 'Moving this wall onto the drawing would restore a deleted wall.'
RESTORE_PARTIAL = 'Moving this wall onto the drawing would restore a deleted wall along part of its length.'
RESTORE_DELETED_STEP = 'Moving this part of the wall onto the drawing would restore a deleted wall.'
BREAK_JOINT = 'Moving this wall onto the drawing would break a wall joint.'
EPS = 1e-7


def drawn_flag(level, text, point, piece=None):
    record = {'level': level, 'at': [round(v, 9) for v in point], 'text': text, 'source': FLAG_SOURCE}
    if piece is not None:
        record['piece'] = piece
    return record


@dataclass
class _Line:
    axis: int  # Coordinate perpendicular to the line.
    at: float
    lo: float
    hi: float
    thickness: float = .5
    confidence: float = 1

    @property
    def length(self):
        return self.hi - self.lo

    def point(self, along):
        return [self.at, along] if self.axis == 0 else [along, self.at]

    def segment(self):
        return LineString((self.point(self.lo), self.point(self.hi)))


@dataclass
class _Sheet:
    outline_ink: list[_Line]
    trusted_interior: list[_Line]
    fits: list[tuple[float, float]]
    clear: Callable


@dataclass
class _TipJoint:
    wall: str
    end: str | None  # None preserves contact anywhere along the two walls.
    host: str
    slack: float
    veto: str
    person_owned: bool = False
    axis_aligned: bool = False
    before_slide: LineString | None = None


def _line(piece):
    a, b = piece['from'], piece['to']
    dx, dy = abs(b[0] - a[0]), abs(b[1] - a[1])
    axis = int(dx >= dy)
    lo, hi = sorted((a[1 - axis], b[1 - axis]))
    if hi - lo <= EPS or abs(b[axis] - a[axis]) > MAX_ANGLE * (hi - lo):
        return None
    return _Line(axis, (a[axis] + b[axis]) / 2, lo, hi,
                 piece.get('thickness', .5), piece.get('confidence', 1))


def _intervals(spans, gap=0):
    merged = []
    for lo, hi in sorted(spans):
        if hi <= lo:
            continue
        if merged and lo <= merged[-1][1] + gap + EPS:
            merged[-1] = merged[-1][0], max(merged[-1][1], hi)
        else:
            merged.append((lo, hi))
    return merged


def _overlap(line, other):
    return max(0, min(line.hi, other.hi) - max(line.lo, other.lo))


def _join(rows, tolerance=JOIN):
    """Join door breaks without letting intermediate rows bridge parallel tracks."""
    tracks = []
    for row in sorted(rows, key=lambda r: (r.axis, r.at, r.lo, r.hi)):
        if tracks and row.axis == tracks[-1][0].axis and row.at - tracks[-1][0].at <= tolerance + EPS:
            tracks[-1].append(row)
        else:
            tracks.append([row])
    for track in tracks:
        axis = track[0].axis
        for lo, hi in _intervals(((r.lo, r.hi) for r in track), DOOR_GAP):
            members = [r for r in track if r.lo < hi and r.hi > lo]
            weight = sum(r.length for r in members)
            yield _Line(axis, sum(r.at * r.length for r in members) / weight, lo, hi,
                        sum(r.thickness * r.length for r in members) / weight)


def _pair_exterior(walls, rows, scale, offset, tolerance):
    pairs = []
    spans = defaultdict(list)
    for index, wall in enumerate(walls):
        for row in rows:
            distance = abs(wall.at - (row.at * scale + offset))
            overlap = _overlap(wall, row)
            if distance <= tolerance and overlap > EPS:
                pairs.append((distance, -overlap, index, row.at, wall.at))
                spans[index].append((max(wall.lo, row.lo), min(wall.hi, row.hi)))
    coverage = sum(b - a for values in spans.values() for a, b in _intervals(values))
    matches = []
    used_rows, used_walls = [], []
    for distance, overlap, _, raw, fixed in sorted(pairs):
        if any(abs(x - raw) <= JOIN for x in used_rows) or any(abs(x - fixed) <= JOIN for x in used_walls):
            continue
        matches.append((raw, fixed, -overlap))
        used_rows.append(raw)
        used_walls.append(fixed)
    return coverage, matches


def _fit(walls, rows):
    """Find the best-supported translation, then accept a small scale consensus."""
    offsets = {0.}
    offsets.update(w.at - r.at for w in walls for r in rows
                   if abs(w.at - r.at) <= 2 and _overlap(w, r) > EPS)
    # Scale error can move the far end of a long sheet by more than a foot.
    # Prefer a tight match, then use the broader support to estimate scale.
    def score(offset):
        length, pairs = _pair_exterior(walls, rows, 1, offset, .5)
        residual = sum(abs(y - x - offset) * weight for x, y, weight in pairs)
        return length, len(pairs), -residual, -abs(offset), -offset

    offset = max(offsets, key=score)
    _, pairs = _pair_exterior(walls, rows, 1, offset, 1.5)
    if len(pairs) < 3:
        return 1., offset
    xs, ys, weights = zip(*pairs)
    positions = sorted(xs)
    spread = positions[-1] - positions[0]
    if spread < 8 or min(b - a for a, b in zip(positions, positions[1:])) < max(1, .1 * spread):
        return 1., offset
    total = sum(weights)
    mean_x = sum(x * n for x, n in zip(xs, weights)) / total
    mean_y = sum(y * n for y, n in zip(ys, weights)) / total
    scale = sum(n * (x - mean_x) * (y - mean_y) for x, y, n in pairs) / sum(
        n * (x - mean_x) ** 2 for x, _, n in pairs)
    adjusted = mean_y - mean_x * scale
    if (abs(scale - 1) <= .02 + EPS and abs(mean_y - mean_x) <= 2
            and all(abs(y - scale * x - adjusted) <= JOIN for x, y, _ in pairs)):
        return scale, adjusted
    return 1., offset


def _transform(point, fits, *, inverse=False):
    return [(v - offset) / scale if inverse else v * scale + offset
            for v, (scale, offset) in zip(point, fits)]


def _ink_spans(wall, lines, tolerance):
    return _intervals(
        (max(wall.lo, r.lo), min(wall.hi, r.hi)) for r in lines
        if r.axis == wall.axis and abs(r.at - wall.at) <= tolerance + EPS)


def _supported(wall, lines, tolerance):
    return sum(b - a for a, b in _ink_spans(wall, lines, tolerance))


def _outline_parts(line, outline):
    if outline.covers(line.segment()):
        yield line
        return
    for lo, hi in _intervals(_spans(outline.intersection(line.segment()), 1 - line.axis)):
        yield replace(line, lo=lo, hi=hi)


def _inside_parts(row, outline, exterior=()):
    """Clip ink runs after subtracting any matching exterior wall spans."""
    start = row.lo
    minimum = min(1, row.length)
    for lo, hi in (*_ink_spans(row, exterior, END_SNAP), (row.hi, row.hi)):
        if lo - start + EPS >= minimum:
            run = row if start == row.lo and lo == row.hi else replace(row, lo=start, hi=lo)
            yield from (part for part in _outline_parts(run, outline) if part.length + EPS >= minimum)
        start = hi


def _prepare_sheet(rows, clear, exterior, interior, outline, footprint):
    drawn = [line for row in rows if (line := _line(row))]
    tracks = list(_join(r for r in drawn if r.confidence >= CONFIRM))
    fits = [_fit([w for w in exterior if w.axis == axis], [r for r in tracks if r.axis == axis])
            for axis in (0, 1)]
    aligned = []
    for raw in rows:
        line = _line({**raw, 'from': _transform(raw['from'], fits), 'to': _transform(raw['to'], fits)})
        if line:
            aligned.append(replace(line, thickness=line.thickness * fits[line.axis][0]))
    ext_support = list(_join(r for r in aligned if r.confidence >= CONFIRM))
    ext_total = sum(w.length for w in exterior)
    if (ext_total <= EPS
            or sum(_supported(w, ext_support, NEAR) for w in exterior) + EPS < CONFIRM * ext_total):
        return None
    edge_tolerance = outline.buffer(END_SNAP + EPS)
    outline_ink = [part for r in aligned for part in _inside_parts(r, edge_tolerance)]
    trusted = [part for r in aligned if r.confidence >= CONFIRM
               for part in _inside_parts(r, outline, exterior)]
    tracks = [r for r in _join(trusted) if footprint.covers(r.segment())]
    inner = [part for parts in interior.values() for part in parts]
    if (len(interior) >= 3 and sum(_supported(w, tracks, NEAR) for w in inner) + EPS
            < .5 * sum(w.length for w in inner)):
        return None
    return _Sheet(outline_ink, trusted, fits, clear)


def _pooled_tracks(sheets, footprint, tolerance=JOIN):
    """Coincident tracks use the datum of the sheet with the longest actual ink."""
    scored = [(_supported(track, sheet.trusted_interior, tolerance), index, track)
              for index, sheet in enumerate(sheets) for track in _join(sheet.trusted_interior, tolerance)
              if footprint.covers(track.segment())]
    preferred = []
    for _, index, track in sorted(scored, key=lambda item: (-item[0], item[1])):
        match = next((r for r, sheet in preferred if sheet != index and r.axis == track.axis
                      and abs(r.at - track.at) <= END_SNAP + EPS
                      and (_overlap(r, track) + EPS >= CONFIRM * min(r.length, track.length)
                           or (abs(r.at - track.at) <= tolerance + EPS
                               and max(r.lo, track.lo) - min(r.hi, track.hi) <= DOOR_GAP))), None)
        if match is None:
            preferred.append((track, index))
        else:
            preferred.append((replace(track, at=match.at, thickness=match.thickness), index))
    groups = defaultdict(list)
    for line, _ in preferred:
        groups[line.axis, line.at, line.thickness].append((line.lo, line.hi))
    return [line for (axis, at, thickness), spans in groups.items()
            for lo, hi in _intervals(spans, DOOR_GAP)
            if footprint.covers((line := _Line(axis, at, lo, hi, thickness)).segment())]


def _stair_areas(house, level):
    elevations = {l['id']: l.get('elevation', 0) for l in house['levels']}
    elevation = elevations[level]
    areas = []
    for stair in house.get('stairs', []):
        if stair.get('state') in ('ghost', 'proposal'):
            continue
        start = elevations.get(stair['level'])
        if stair['level'] == level:
            footprints = twin_stairs.stair_footprint(stair, start) if stair.get('path') else []
            footprints = footprints or [twin_stairs.stair_opening(stair)]
        elif start is not None and start < elevation <= stair.get('rise_to', start):
            footprints = [twin_stairs.stair_opening(stair, cut={'start': start, 'elevation': elevation})]
        else:
            continue
        areas.extend(Polygon(poly) for poly in footprints if poly)
    return areas


def _room_edge(line, a, b):
    edge = _line({'from': a, 'to': b})
    return (edge and edge.axis == line.axis and _overlap(line, edge) > EPS
            and max(abs(a[line.axis] - line.at), abs(b[line.axis] - line.at)) <= END_SNAP)


def _diagonal_room_edge(wall, a, b):
    x, y = wall['from']
    length = math.dist(wall['from'], wall['to'])
    if length <= EPS:
        return False
    dx, dy = (wall['to'][0] - x) / length, (wall['to'][1] - y) / length
    # Measure the edge along and across the wall's own axis.
    lo, hi = sorted((px - x) * dx + (py - y) * dy for px, py in (a, b))
    across_a, across_b = ((py - y) * dx - (px - x) * dy for px, py in (a, b))
    return (min(hi, length) - max(lo, 0) > EPS
            and abs(across_b - across_a) <= MAX_ANGLE * (hi - lo)
            and max(abs(across_a), abs(across_b)) <= END_SNAP)


def _person_owned(wall, line, rooms, openings):
    if (wall.get('src', {}).get('person')
            or any(o.get('src', {}).get('person') for o in openings.get(wall['id'], ()))):
        return True
    return any(_room_edge(line, a, b) if line else _diagonal_room_edge(wall, a, b)
               for room in rooms if room.get('src', {}).get('person')
               for a, b in zip(room['polygon'], room['polygon'][1:] + room['polygon'][:1]))


def _protected(wall, line, rooms, openings):
    return (wall.get('exterior') or wall.get('role') == 'roof_bounded'
            or wall.get('kind') == 'separator' or not _live(wall)
            or _person_owned(wall, line, rooms, openings))


def _joint_slack(person_owned, starting_gap):
    # Preserve any gap already present at a person's wall.
    return (starting_gap if person_owned else END_SNAP) + EPS


def _paired(walls, tracks, fixed, fixed_tracks):
    """Pick the most matches in order, then the least total sideways movement."""
    assignments = {}
    for axis in (0, 1):
        ordered = sorted(((key, line) for key, line in walls.items() if line.axis == axis),
                         key=lambda entry: (entry[1].at, entry[1].lo, entry[0]))
        candidates = {
            key: [(abs(r.at - line.at), r.at) for r in tracks
                  if r.axis == axis and abs(r.at - line.at) <= NEAR + EPS
                  and _overlap(line, r) + EPS >= .6 * line.length]
            for key, line in ordered
        }
        reserved = defaultdict(list)
        for key, options in candidates.items():
            for distance, at in options:
                if distance <= ALIGNED + EPS:
                    reserved[at].append(walls[key])
        fixed_reserved = defaultdict(list)
        for track in tracks:
            if track.axis == axis:
                fixed_reserved[track.at].extend(
                    line for line in fixed_tracks if line.axis == axis and abs(line.at - track.at) <= JOIN + EPS
                    and _overlap(line, track) + EPS >= CONFIRM * line.length)
        last_overlap = {key: max((i for i, (other, span) in enumerate(ordered)
                                  if other != key and _overlap(line, span) > EPS), default=-1)
                        for key, line in ordered}
        states = {(-math.inf, ()): (0, 0., {})}
        for index, (key, line) in enumerate(ordered):
            matches = candidates[key]
            options = [(line.at, False)]
            if key not in fixed and not any(d <= ALIGNED + EPS for d, _ in matches):
                options.extend((at, True) for _, at in matches
                               if not any(_overlap(line, other) > EPS for other in reserved[at])
                               # Let the crossing check report a move onto or through the fixed wall.
                               and not any(_overlap(line, other) > EPS
                                           and (other.at < min(line.at, at) - EPS
                                                or other.at > max(line.at, at) + EPS)
                                           for other in fixed_reserved[at]))
            new = {}
            for at, moved in options:
                for (previous, occupants), (count, cost, path) in states.items():
                    if at < previous - EPS:
                        continue
                    shared = occupants if abs(at - previous) <= EPS else ()
                    if any((moved or was_moved) and _overlap(line, walls[other]) > EPS
                           for other, was_moved in shared):
                        continue
                    score = count + moved, cost - abs(at - line.at)
                    state = at, tuple((other, shifted) for other, shifted in (*shared, (key, moved))
                                      if last_overlap[other] > index)
                    if state not in new or score > new[state][:2]:
                        new[state] = (*score, {**path, key: at} if moved else path)
            states = new
        if states:
            assignments.update(max(states.values(), key=lambda state: state[:2])[2])
    return assignments


def _room_after(poly, line, target):
    adjusted = [list(p) for p in poly]
    inserts = defaultdict(list)
    axis = line.axis
    along = 1 - axis
    for i, a in enumerate(poly):
        j = (i + 1) % len(poly)
        b = poly[j]
        if not _room_edge(line, a, b):
            continue
        for index, p, q in ((i, a, b), (j, b, a)):
            if line.lo - END_SNAP <= p[along] <= line.hi + END_SNAP:
                adjusted[index][axis] = target
            else:
                cut = line.lo if p[along] < line.lo else line.hi
                f = (cut - a[along]) / (b[along] - a[along])
                point = [a[k] + f * (b[k] - a[k]) for k in (0, 1)]
                pair = [point, _Line(axis, target, 0, 0).point(cut)]
                inserts[i].append((f, pair if p is a else pair[::-1]))
    result = []
    for i, p in enumerate(adjusted):
        result.append(p)
        for _, points in sorted(inserts[i]):
            result.extend(points)
    return result


def _segment(piece):
    return LineString((piece['from'], piece['to']))


def _live(wall):
    return wall.get('state') not in ('ghost', 'proposal')


def _blocked_parallel(wall, line, target, walls, previous):
    """A moving neighbour blocks by final overlap or a reversal of order."""
    for other in walls:
        if other is wall or not _live(other):
            continue
        track = _line(other)
        if not track or track.axis != target.axis or _overlap(target, track) <= EPS:
            continue
        old = previous.get(other['id'], track)
        if abs(track.at - old.at) <= EPS:
            if min(line.at, target.at) - EPS <= track.at <= max(line.at, target.at) + EPS:
                return True
        elif (abs(target.at - track.at) <= EPS
              or (line.at < old.at - EPS and target.at > track.at + EPS)
              or (line.at > old.at + EPS and target.at < track.at - EPS)):
            return True
    return False


def _keeps_joint(tip, before, after, other):
    point = Point(tip)
    if point.distance(after) <= EPS:
        return True
    # At a shared corner the moving wall can keep the joint by sliding
    # its own tip along the fixed wall.
    return any(point.distance(Point(a)) <= EPS and Point(b).distance(other) <= EPS
               for a, b in zip(before.coords, after.coords))


def _opening_span(segment, hit):
    half = hit.get('width', 0) / 2 - EPS
    if _live(hit) and 'at' in hit and half > 0:
        return LineString((segment.interpolate(hit['at'] - half),
                           segment.interpolate(hit['at'] + half)))


def _within_opening(tip, span):
    a, b = span.coords
    length = span.length
    if length <= EPS:
        return tip.distance(span) <= EPS / 2
    dx, dy = ((end - start) / length for start, end in zip(a, b))
    x, y = tip.x - a[0], tip.y - a[1]
    return (-EPS / 2 <= x * dx + y * dy <= length + EPS / 2
            and abs(x * dy - y * dx) <= END_SNAP + EPS)


def _tip_enters_opening(old_walls, old_hits, walls, hits, split_parent=None):
    """Return the changed wall or opening host responsible for a new overlap."""
    def touches(segment, span):
        return span is not None and (segment.intersects(span) or any(
            _within_opening(Point(tip), span) for tip in segment.coords))

    prior = {wall['id']: _segment(wall) for wall in old_walls if _live(wall)}
    final = {wall['id']: _segment(wall) for wall in walls if _live(wall)}
    spans = []
    for old_hit, hit in zip(old_hits, hits):
        host = hit.get('wall')
        if host not in final or (span := _opening_span(final[host], hit)) is None:
            continue
        old_host = prior.get(old_hit.get('wall'))
        old_span = _opening_span(old_host, old_hit) if old_host is not None else None
        spans.append((host, span, old_span, old_span is None or not span.equals_exact(old_span, EPS)))

    for key, segment in final.items():
        before = prior.get(key)
        if split_parent is not None and (key == split_parent or before is None):
            # Compare each part to the same stretch before the cut. The cut itself
            # must not turn an unchanged span into a new opening contact.
            parent = prior[split_parent]
            before = LineString([parent.interpolate(parent.project(Point(tip))) for tip in segment.coords])
        changed = not segment.equals_exact(before, EPS)
        for host, span, old_span, host_changed in spans:
            if (key != host and (changed or host_changed) and touches(segment, span)
                    and not touches(before, old_span)):
                if changed and host_changed:
                    wall_alone = touches(segment, old_span)
                    host_alone = touches(before, span)
                    # If responsibility is shared or neither move suffices on its own,
                    # keep the same preference for the wall crossing the opening.
                    if host_alone and not wall_alone:
                        return host
                return key if changed else host
    return None


def _wall_attachments(house, ids):
    """Collect wall references, including nested host and support records."""
    def references(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key in ('wall', 'wall_id') and isinstance(child, str) and child in ids:
                    yield child
                else:
                    yield from references(child)
        elif isinstance(value, list):
            for child in value:
                yield from references(child)

    attached = {wid for name, collection in house.items() if name not in ('openings', 'flags')
                for wid in references(collection)}
    for wall in house['walls']:
        if wall.get('src', {}).get('step') == 'wall_jog':
            attached.update(wid for wid, _ in wall['src'].get('joins', ()))
    return attached


def _shift_tip(wall, key, axis, at, targets, outline, stairs):
    tip = wall[key]
    opposite = wall['to' if key == 'from' else 'from']
    direction = tip[axis] - opposite[axis]
    if abs(direction) <= EPS:
        return wall, None
    factor = (at - opposite[axis]) / direction
    point = [opposite[k] + factor * (tip[k] - opposite[k]) for k in (0, 1)]
    changed = {**wall, key: point}
    before, after = _segment(wall), _segment(changed)
    if (factor <= EPS or any(Point(target).distance(after) > END_SNAP + EPS for target in targets)
            or not outline.covers(after)):
        return None, BREAK_JOINT
    if any(after.intersects(stair) and not before.intersects(stair) for stair in stairs):
        return None, 'Moving this wall onto the drawing would put it through a stair.'
    return changed, None


def _opening_positions(changes, openings, moved=None, axis=None, at=None):
    updates = []
    for old, new in changes:
        before, after = _segment(old), _segment(new)
        for hit in openings.get(old['id'], ()):
            if 'at' not in hit:
                continue
            centre = list(before.interpolate(hit['at']).coords[0])
            if old is moved:
                centre[axis] = at
            along = after.project(Point(centre))
            half = hit.get('width', 0) / 2
            if hit.get('state') != 'ghost' and (along < half - EPS or along + half > after.length + EPS):
                return None
            updated = {'at': round(along, 9)}
            if old is moved:
                for field in ('read_geometry', 'position'):
                    if field not in hit:
                        continue
                    value = deepcopy(hit[field])
                    for point in ([value] if field == 'position' else
                                  [value[key] for key in ('from', 'to') if key in value]):
                        point[axis] = at
                    updated[field] = value
            updates.append((hit, updated))
    return updates


def _shifted(wall, axis, at):
    shifted = {**wall, 'from': list(wall['from']), 'to': list(wall['to'])}
    for key in ('from', 'to'):
        shifted[key][axis] = at
    return shifted


def _joint_distance(line, other_line):
    # A near parallel face is not an end joint unless it actually
    # touches; parallel crossings are checked against the whole span.
    alongside = (line and other_line and line.axis == other_line.axis
                 and _overlap(line, other_line) > EPS)
    return EPS if alongside else END_SNAP + EPS


def _person_wall_ids(walls, lines, rooms, openings):
    return {wall['id'] for wall in walls if _live(wall)
            and _person_owned(wall, lines.get(wall['id']), rooms, openings)}


def _person_contacts(people, segments):
    return {key: sorted(person for person in people if segment.distance(segments[person]) <= EPS)
            for key, segment in segments.items() if key not in people}


def _trial_joints(walls, lines, moves, segments, person_contacts):
    tips = {wall['id']: [(end, Point(wall[end])) for end in ('from', 'to')]
            for wall in walls if wall['id'] in segments}
    contacts = {}
    for key, ends in tips.items():
        for host, segment in segments.items():
            if key == host or (key not in moves and host not in moves):
                continue
            distance = _joint_distance(lines.get(key), lines.get(host))
            if host in person_contacts.get(key, ()) or key in person_contacts.get(host, ()):
                distance = SQUARE_OVERRUN + EPS
            touching = {end: gap for end, point in ends if (gap := point.distance(segment)) <= distance}
            if touching:
                contacts[key, host] = touching
    return contacts, segments


def _broken_tip_joint(joints, walls):
    final = {wall['id']: wall for wall in walls}
    for joint in joints:
        host = final[joint.host]
        segment = _segment(host)
        if joint.end is None:
            if _segment(final[joint.wall]).distance(segment) > EPS:
                return joint.veto
            continue
        tip = final[joint.wall][joint.end]
        gap = Point(tip).distance(segment)
        if gap <= joint.slack:
            continue
        if not joint.person_owned and joint.before_slide is not None and _keeps_joint(
                tip, joint.before_slide, segment, _segment(final[joint.wall])):
            continue
        # The joint pass can close a short overrun past a perpendicular host
        # and can close an offset between the ends of parallel runs.
        if joint.axis_aligned and not joint.person_owned and gap <= SQUARE_OVERRUN + EPS:
            line = _line(host)
            if line and not line.lo + EPS < tip[1 - line.axis] < line.hi - EPS:
                continue
        return joint.veto
    return None


def _move(wall, line, at, walls, rooms, openings, protected, outline, stairs, *,
          tip_joints, person_contacts, prior_joints=None, skip=(), joint_tips=('from', 'to'), moved_by=None):
    axis = line.axis
    shifted = _shifted(wall, axis, at)
    before = _segment(wall)
    segment = _segment(shifted)
    if not outline.covers(segment):
        return 'Moving this wall onto the drawing would put it outside the floor.'
    if any(segment.intersects(stair) for stair in stairs):
        return 'Moving this wall onto the drawing would put it through a stair.'
    room_changes = []
    for room in rooms:
        if room.get('src', {}).get('person'):
            continue
        polygon = _room_after(room['polygon'], line, at)
        if polygon != room['polygon']:
            old_room, new_room = Polygon(room['polygon']), Polygon(polygon)
            if not new_room.is_valid or new_room.area + EPS < old_room.area * 2 / 3:
                return 'Moving this wall onto the drawing would distort a room.'
            room_changes.append((room, polygon))
    changes = [(wall, shifted)]
    contacts, prior_segments = prior_joints if prior_joints is not None else ({}, {})
    wall_id = wall['id']
    own_tips = [(key, Point(wall[key])) for key in joint_tips]
    for other in walls:
        if other is wall or not _live(other):
            continue
        other_id = other['id']
        if prior_joints is None and other_id in person_contacts.get(wall_id, ()):
            # A step checks the person's joints against both pieces and the branch between them.
            continue
        other_line = _line(other)
        joint_distance = _joint_distance(line, other_line)
        other_segment = _segment(other)
        person_owned = _person_owned(other, other_line, rooms, openings)
        original_ends = contacts.get((wall_id, other_id), {})
        for key, point in own_tips:
            gap = original_ends[key] if key in original_ends else point.distance(other_segment)
            if gap <= joint_distance or key in original_ends:
                tip_joints.append(_TipJoint(wall_id, key, other_id, _joint_slack(person_owned, gap),
                                            wall_id, person_owned=person_owned,
                                            axis_aligned=other_line is not None))
        if other_id in skip:
            continue
        original_branches = contacts.get((other_id, wall_id), {})
        to_move = [key for key in ('from', 'to')
                   if key in original_branches or Point(other[key]).distance(before) <= joint_distance]
        if not to_move:
            continue
        if other_id in protected or other_line is None:
            for key in to_move:
                tip = Point(other[key])
                if key in original_branches:
                    slack = _joint_slack(person_owned, original_branches[key])
                    tip_joints.append(_TipJoint(other_id, key, wall_id, slack, wall_id,
                                                person_owned=person_owned, before_slide=prior_segments[wall_id]))
                elif (tip.distance(segment) > _joint_slack(person_owned, tip.distance(before))
                      and not _keeps_joint(other[key], before, segment, other_segment)):
                    return BREAK_JOINT
            continue
        if len(to_move) != 1:
            continue
        key = to_move[0]
        changed, reason = _shift_tip(other, key, axis, at, (), outline, stairs)
        if reason:
            return reason
        if changed is other:
            continue
        if key in original_branches:
            # A carrier that moves later can bring its end back to this tip.
            tip_joints.append(_TipJoint(other_id, key, wall_id, END_SNAP + EPS, wall_id,
                                        axis_aligned=True))
        elif Point(changed[key]).distance(segment) > END_SNAP + EPS:
            return BREAK_JOINT
        changes.append((other, changed))
    opening_changes = _opening_positions(changes, openings, wall, axis, at)
    if opening_changes is None:
        return 'Moving this wall onto the drawing would leave an opening outside its wall.'
    for old, new in changes:
        if moved_by is not None and any(old[end] != new[end] for end in ('from', 'to')):
            moved_by[old['id']] = wall_id
        old.update(new)
        if prior_joints is not None:
            tip_joints.extend(_TipJoint(old['id'], None, person, EPS, wall_id)
                              for person in person_contacts.get(old['id'], ()))
    for room, polygon in room_changes:
        room['polygon'] = polygon
    for hit, updated in opening_changes:
        hit.update(updated)
    return None


def _stepped_ends(wall, line, walls, tracks):
    cuts = defaultdict(list)
    axis = line.axis
    trace = _segment(wall)
    for branch in walls:
        other = _line(branch)
        if (not other or other.axis == axis or branch.get('kind') == 'separator'
                or branch.get('state') in ('ghost', 'proposal')):
            continue
        for key in ('from', 'to'):
            tip = branch[key]
            cut = tip[1 - axis]
            if (line.lo + _MEETING_TOLERANCE + EPS < cut < line.hi - _MEETING_TOLERANCE - EPS
                    and Point(tip).distance(trace) <= END_SNAP + EPS):
                cuts[cut].append((branch, key))
    if not cuts:
        return
    for cut, at_start in ((min(cuts), True), (max(cuts), False)):
        part = replace(line, hi=cut) if at_start else replace(line, lo=cut)
        rest = replace(line, lo=cut) if at_start else replace(line, hi=cut)
        if (part.length + EPS < MIN_STEP
                or _supported(part, tracks, ALIGNED) > (1 - ABSENT) * part.length + EPS
                or _supported(rest, tracks, ALIGNED) + EPS < CONFIRM * min(rest.length, MIN_STEP)):
            continue
        options = [r for r in tracks if r.axis == axis and ALIGNED < abs(r.at - line.at) <= NEAR + EPS
                   and _overlap(r, part) + EPS >= CONFIRM * part.length]
        if options:
            target = min(options, key=lambda r: (abs(r.at - line.at), -_overlap(r, part), r.at))
            # Sliding leaning branches with the run can put their tips at
            # slightly different stations even when they share the cut.
            branches = [branch for station, ends in cuts.items()
                        if abs(station - cut) <= _MEETING_TOLERANCE + EPS for branch in ends]
            yield cut, at_start, round(target.at, 9), branches


def _step_widens_person_joint(before, after, parts, person, distance):
    for tip in map(Point, person.coords):
        gap = tip.distance(before)
        if gap <= distance and min(tip.distance(part) for part in parts) > gap + EPS:
            return True
    for old, new in zip(map(Point, before.coords), map(Point, after)):
        gap = old.distance(person)
        if gap <= distance and new.distance(person) > gap + EPS:
            return True
    return False


def _step_gap(left, right):
    return Point(left['to']), Point(right['from'])


def _spans_step(segment, gap):
    return all(point.distance(segment) <= _MEETING_TOLERANCE + EPS for point in gap)


def _split_step(wall, line, step, walls, rooms, openings, protected, outline, stairs, deleted, step_joins):
    cut, at_start, at, branches = step
    axis = line.axis
    part = replace(line, hi=cut) if at_start else replace(line, lo=cut)
    if _blocked_parallel(wall, line, replace(part, at=at), walls, {}):
        return 'Moving this part of the wall onto the drawing would cross another wall.'

    segments = {piece['id']: _segment(piece) for piece in walls if _live(piece)}
    lines = {piece['id']: _line(piece) for piece in walls}
    people = _person_wall_ids(walls, lines, rooms, openings)
    contacts = _person_contacts(people, segments)
    before = segments[wall['id']]
    along = 1 - axis
    start, end = wall['from'][along], wall['to'][along]
    station = before.length * (cut - start) / (end - start)
    point = list(before.interpolate(station).coords[0])
    hit_lists = [], []
    for hit in openings[wall['id']]:
        centre = hit.get('at', 0)
        if hit.get('state') != 'ghost' and abs(centre - station) + EPS < hit.get('width', 0) / 2:
            return 'Splitting this wall at the drawing would cut through an opening.'
        hit_lists[int(centre >= station)].append(hit)

    targets = [point, replace(line, at=at).point(cut)]
    gap = tuple(map(Point, targets))
    retained_end = wall['from' if at_start == (start > end) else 'to']
    retained = LineString((point, retained_end))
    branch_ids = {branch['id'] for branch, _ in branches}
    # A whole-run move can leave a bridge's tip at the other end of the
    # eventual step, outside the cut search on the shifted run.
    existing_bridges = {piece['id'] for piece in walls
                        if piece is not wall and piece['id'] not in branch_ids
                        and _live(piece) and piece.get('kind') != 'separator'
                        and _spans_step(segments[piece['id']], gap)}
    editable = []
    fixed_bridge = bool(existing_bridges)
    for branch, key in branches:
        opposite = branch['to' if key == 'from' else 'from']
        if (min(point[axis] for point in targets) - EPS < opposite[axis]
                < max(point[axis] for point in targets) + EPS):
            return BREAK_JOINT
        segment = segments[branch['id']]
        if branch['id'] in contacts.get(wall['id'], ()):
            fixed_bridge |= _spans_step(segment, gap)
        elif branch['id'] in protected:
            slack = _joint_slack(branch['id'] in people, gap[0].distance(segment))
            tip = Point(branch[key])
            # A branch beside the cut can keep its joint on the stationary part.
            stays = (abs(branch[key][along] - cut) > EPS
                     and tip.distance(retained) <= tip.distance(before) + EPS)
            if not stays and any(end.distance(segment) > slack for end in gap):
                return BREAK_JOINT
            fixed_bridge |= _spans_step(segment, gap)
        else:
            near, far = sorted(targets, key=lambda point: abs(point[axis] - opposite[axis]))
            editable.append((branch, key, near, far))

    # Choose the bridge before moving any tips. Prefer a branch already spanning
    # the gap, then the smallest tip move. Ties keep the geometric trial order.
    far_shifts = {}
    bridges = []
    if not fixed_bridge:
        for branch, key, _, far in editable:
            wid = branch['id']
            changed, reason = _shift_tip(branch, key, axis, far[axis], targets, outline, stairs)
            far_shifts[wid] = changed, reason
            if changed is not None and _spans_step(_segment(changed), gap):
                bridges.append((not _spans_step(segments[wid], gap),
                                abs(far[axis] - branch[key][axis]), wid))
    bridge_id = min(bridges, key=lambda bridge: bridge[:2])[2] if bridges else None
    changes = []
    for branch, key, near, _ in editable:
        wid = branch['id']
        if fixed_bridge or (bridge_id is not None and wid != bridge_id):
            changed, reason = _shift_tip(branch, key, axis, near[axis], (near,), outline, stairs)
        else:
            changed, reason = far_shifts[wid]
        if reason:
            return reason
        changes.append((branch, changed))
    opening_changes = _opening_positions(changes, openings)
    if opening_changes is None:
        return 'Moving this wall onto the drawing would leave an opening outside its wall.'

    base = wall['id'].split('~')[0]
    used = {other['id'] for other in walls}
    suffix = 2
    while f'{base}~{suffix}' in used:
        suffix += 1
    original = wall.get('read_geometry') or {end: list(wall[end]) for end in ('from', 'to')}
    child = {**wall, 'id': f'{base}~{suffix}', 'from': point, 'read_geometry': original}
    wall.update(to=point, read_geometry=original)
    index = int(at_start != (wall['from'][1 - axis] < wall['to'][1 - axis]))
    moving = (wall, child)[index]
    if deleted is not None:
        matched, coverage, _, _ = deleted(_shifted(moving, axis, at))
        if matched or coverage + EPS >= DELETED_COVERAGE:
            return RESTORE_DELETED_STEP
    for i, (piece, hits) in enumerate(zip((wall, child), hit_lists)):
        openings[piece['id']] = hits
        for hit in hits:
            hit['wall'] = piece['id']
            if i and 'at' in hit:
                hit['at'] = round(hit['at'] - station, 9)
    tip_joints = []
    reason = _move(moving, _line(moving), at, walls, rooms, openings, protected, outline, stairs,
                   tip_joints=tip_joints, person_contacts={moving['id']: people},
                   skip=branch_ids | existing_bridges,
                   joint_tips=('to' if index else 'from',))
    if reason:
        return reason
    for branch, changed in changes:
        branch.update(changed)
    for hit, updated in opening_changes:
        hit.update(updated)
    walls.append(child)
    if _broken_tip_joint(tip_joints, walls) is not None:
        return BREAK_JOINT
    final = {piece['id']: _segment(piece) for piece in walls if _live(piece)}
    candidates = [final[piece['id']] for piece in walls if piece['id'] in final and piece.get('kind') != 'separator']
    gap = _step_gap(wall, child)
    branch = next((segment for segment in candidates if _spans_step(segment, gap)), None)
    # A later cut can hand the far end of an earlier piece to its child.
    joins = [(child if left is wall else left, right) for left, right in step_joins]
    if branch is None or any(not any(_spans_step(segment, ends) for segment in candidates)
                             for ends in (_step_gap(*join) for join in joins)):
        return BREAK_JOINT
    # Only the stretch of the real branch between the two parts replaces the old span.
    bridge = LineString([branch.interpolate(branch.project(point)) for point in gap])
    parts = (final[wall['id']], final[child['id']], bridge)
    for person in people - {wall['id']}:
        distance = (SQUARE_OVERRUN + EPS if person in contacts.get(wall['id'], ())
                    else _joint_distance(line, lines[person]))
        if _step_widens_person_joint(before, (wall['from'], child['to']), parts, segments[person], distance):
            return BREAK_JOINT
    for key, touching in contacts.items():
        spans = parts if key == wall['id'] else (final[key],)
        if any(all(span.distance(final[person]) > EPS for span in spans) for person in touching):
            return BREAK_JOINT
    step_joins[:] = [*joins, (wall, child)]
    return None


def _spans(geometry, axis):
    if geometry.geom_type == 'LineString' and geometry.length > EPS:
        yield tuple(sorted((geometry.coords[0][axis], geometry.coords[-1][axis])))
    elif hasattr(geometry, 'geoms'):
        for part in geometry.geoms:
            yield from _spans(part, axis)


def _same_room(line, rooms):
    for room in rooms:
        polygon = Polygon(room['polygon'])
        if not polygon.is_valid:
            continue
        sides = []
        for sign in (-1, 1):
            trace = _Line(line.axis, line.at + sign * max(.5, line.thickness / 2 + .1), line.lo, line.hi)
            sides.append(polygon.intersection(trace.segment()))
        a, b = [_intervals(_spans(side, 1 - line.axis)) for side in sides]
        if sum(max(0, min(hi, end) - max(lo, start))
               for lo, hi in a for start, end in b) + EPS >= .8 * line.length:
            return True
    return False


def _uncovered(line, walls):
    spans = []
    for wall in walls:
        other = _line(wall)
        if other and other.axis == line.axis and abs(other.at - line.at) <= 1 + EPS:
            spans.append((max(other.lo, line.lo), min(other.hi, line.hi)))
    start = line.lo
    for lo, hi in _intervals(spans):
        if lo - start + EPS >= MISSING_LENGTH:
            yield start, lo
        start = max(start, hi)
    if line.hi - start + EPS >= MISSING_LENGTH:
        yield start, line.hi


def _landing(line, along, walls, step_ends):
    axis = line.axis
    candidates = []
    for wall in walls:
        a, b = wall['from'], wall['to']
        span = b[axis] - a[axis]
        if abs(span) <= EPS:
            continue
        fraction = (line.at - a[axis]) / span
        if -EPS <= fraction <= 1 + EPS:
            coordinate = a[1 - axis] + fraction * (b[1 - axis] - a[1 - axis])
            if abs(coordinate - along) <= 1 + EPS:
                candidates.append((abs(coordinate - along), coordinate))

    # Landing just beside a bridge tip lets the joint pass pull the bridge
    # off the other end of the step. Prefer the tip when distances nearly tie.
    nearby = []
    for end, tip in step_ends.items():
        gap = abs(tip[axis] - line.at)
        distance = abs(tip[1 - axis] - along)
        if (max(gap, abs(end[axis] - line.at)) <= _MEETING_TOLERANCE + EPS
                and distance <= 1 + EPS):
            nearby.append((distance, gap, tuple(tip)))
    candidate = min(candidates, default=None)
    tip = min(nearby, default=None)
    if tip is not None and (candidate is None or tip[0] <= candidate[0] + _MEETING_TOLERANCE + EPS):
        return list(tip[2])
    return line.point(candidate[1]) if candidate is not None else None


def _missing_part(line, sheets):
    """Trim to strong ink and require independent support on each clear sheet."""
    candidates = []
    for sheet in sheets:
        spans = _ink_spans(line, (r for r in sheet.trusted_interior if r.confidence >= ADD), END_SNAP)
        if not spans:
            continue
        part = replace(line, lo=spans[0][0], hi=spans[-1][1])
        if (part.length + EPS < MISSING_LENGTH
                or sum(hi - lo for lo, hi in spans) + EPS < ADD_SUPPORT * part.length
                or any(b[0] - a[1] > ADD_GAP + EPS for a, b in zip(spans, spans[1:]))):
            continue
        if all(_supported(part, other.trusted_interior, END_SNAP) + EPS >= ADD_SUPPORT * part.length
               for other in sheets):
            candidates.append(part)
    return max(candidates, key=lambda part: part.length, default=None)


def _beside_wall(line, walls):
    return any(other.axis == line.axis and abs(other.at - line.at) <= NEAR + EPS
               and _overlap(line, other) > MIN_STEP + EPS
               for wall in walls if (other := _line(wall)))


def _blank(line, sheets):
    readings = []
    for sheet in sheets:
        a, b = (_transform(line.point(end), sheet.fits, inverse=True) for end in (line.lo, line.hi))
        read = sheet.clear(a, b)
        readings.append((True, read) if isinstance(read, bool) else read)
    return any(complete for complete, _ in readings) and all(blank for _, blank in readings)


def check(house, level, rows, clear, *, step_id, source=None, deleted=None, additional_sheets=()):
    """Check one floor in place. ``deleted`` returns (match, cleared coverage, close coverage)."""
    result = {'notes': [], 'moved': 0, 'added': 0, 'removed': 0, 'flagged': 0}
    floor = next((l for l in house['levels'] if l['id'] == level), None)
    if floor is None:
        return result
    name = floor.get('name', level).strip().lower()
    name = name if name.startswith('the ') else f'the {name}'
    walls = [w for w in house['walls'] if w['level'] == level]
    lines = {w['id']: line for w in walls if (line := _line(w))}
    exterior = [w for w in walls if w.get('exterior') and w.get('state') not in ('ghost', 'proposal')]
    ext = [l for w in exterior if (l := _line(w))]
    interior = [w for w in walls if w['id'] in lines and not w.get('exterior') and w.get('role') != 'roof_bounded'
                and w.get('kind') != 'separator' and w.get('state') not in ('ghost', 'proposal')]
    ring = floor.get('outline') or []
    outline = Polygon(ring) if len(ring) >= 3 else Polygon()
    if outline.is_empty or not outline.is_valid:
        result['notes'].append(f'The drawing of {name} was too unclear to check the interior walls.')
        return result
    footprint = outline.buffer(EPS)
    edge_tolerance = outline.buffer(END_SNAP + EPS)

    def judged_parts(line):
        # Use the floor span where there is one, with tolerance for walls
        # running just off the boundary.
        return list(_outline_parts(line, outline)) or list(_outline_parts(line, edge_tolerance))

    inside_walls = {w['id']: parts for w in interior if (parts := judged_parts(lines[w['id']]))}
    interior = [w for w in interior if w['id'] in inside_walls]
    sheets = [sheet for page_rows, page_clear in ((rows, clear), *additional_sheets)
              if (sheet := _prepare_sheet(page_rows, page_clear, ext, inside_walls, outline, footprint))]
    if not sheets:
        result['notes'].append(f'The drawing of {name} was too unclear to check the interior walls.')
        return result

    trusted = _pooled_tracks(sheets, footprint)
    step_tracks = _pooled_tracks(sheets, footprint, ALIGNED)
    outline_ink = [row for sheet in sheets for row in sheet.outline_ink]
    rooms = [r for r in house.get('rooms', []) if r['level'] == level
             and r.get('state') not in ('ghost', 'proposal') and len(r.get('polygon', [])) >= 3]
    hits = house.get('openings', [])
    openings = defaultdict(list)
    for opening in hits:
        openings[opening.get('wall')].append(opening)
    fixed = {w['id'] for w in walls if _protected(w, lines.get(w['id']), rooms, openings)}
    stair_areas = _stair_areas(house, level)
    previous = house.get('flags', [])
    flags = [f for f in previous if f.get('source') != FLAG_SOURCE or f.get('level') != level]

    def flag(text, point, piece=None):
        record = drawn_flag(level, text, point, piece)
        if record not in flags:
            flags.append(record)
            result['flagged'] += record not in previous

    # A veto becomes a fixed wall and the remaining choices are solved again.
    # Try moves on a copy so a late veto cannot leave a partial set of moves.
    order_lines = {w['id']: lines[w['id']] for w in interior}
    fixed_tracks = [lines[w['id']] for w in walls if w['id'] in lines and _live(w)
                    and (w.get('role') == 'roof_bounded' or w.get('kind') == 'separator')]
    attached = _wall_attachments(house, {w['id'] for w in interior})
    vetoes = {}
    while True:
        protected = fixed | vetoes.keys()
        moves = _paired(order_lines, trusted, protected, fixed_tracks)
        trial_walls, trial_rooms, trial_hits = deepcopy((walls, rooms, hits))
        # Walk neighbouring runs in geometric order, independent of the read
        # order and the generated IDs.
        ordered_walls = sorted(trial_walls, key=lambda wall: (
            *sorted((tuple(wall['from']), tuple(wall['to']))), wall['id']))
        trial_openings = defaultdict(list)
        for hit in trial_hits:
            trial_openings[hit.get('wall')].append(hit)
        removed = set()
        if deleted is not None:
            deletion_veto = None
            for wall in ordered_walls:
                key = wall['id']
                if key not in moves:
                    continue
                matched, coverage, close_coverage, seen_in_read = deleted(
                    _shifted(wall, lines[key].axis, round(moves[key], 9)))
                if not matched and coverage + EPS < DELETED_COVERAGE:
                    continue
                if coverage + EPS < DELETED_COVERAGE:
                    deletion_veto = key, RESTORE_PARTIAL
                    break
                if (close_coverage + EPS < DELETED_COVERAGE or seen_in_read
                        or trial_openings.get(key) or key in attached):
                    deletion_veto = key, RESTORE_DELETED
                    break
                removed.add(key)
            if deletion_veto is not None:
                key, reason = deletion_veto
                vetoes[key] = reason, abs(moves[key] - lines[key].at)
                continue
        live_walls = [wall for wall in ordered_walls if wall['id'] not in removed]
        segments = {wall['id']: _segment(wall) for wall in live_walls if _live(wall)} if moves else {}
        people = _person_wall_ids(live_walls, lines, trial_rooms, trial_openings) if moves else set()
        person_contacts = _person_contacts(people, segments)
        prior_joints = _trial_joints(live_walls, lines, moves, segments, person_contacts)
        tip_joints = []
        moved_by = {}
        before_walls, before_hits = deepcopy((live_walls, trial_hits)) if moves and trial_hits else ((), ())
        for wall in live_walls:
            key = wall['id']
            if key not in moves:
                continue
            line = _line(wall)
            target = round(moves[key], 9)
            reason = _move(wall, line, target, live_walls, trial_rooms, trial_openings,
                           protected, footprint, stair_areas, tip_joints=tip_joints,
                           person_contacts=person_contacts, prior_joints=prior_joints, moved_by=moved_by)
            if reason:
                vetoes[key] = reason, abs(target - line.at)
                break
        else:
            # Co-moving runs can share a joint as long as their final tips still meet.
            joint_veto = _broken_tip_joint(tip_joints, live_walls)
            if joint_veto is not None:
                vetoes[joint_veto] = BREAK_JOINT, abs(moves[joint_veto] - lines[joint_veto].at)
                continue
            if before_hits and (entering := _tip_enters_opening(before_walls, before_hits, live_walls, trial_hits)):
                key = moved_by[entering]
                vetoes[key] = ('Moving this wall onto the drawing would put a wall end inside an opening.',
                               abs(moves[key] - lines[key].at))
                continue
            blocked = next((wall for wall in live_walls if wall['id'] in moves and _blocked_parallel(
                wall, lines[wall['id']], _line(wall), live_walls, lines)), None)
            if blocked is not None:
                key = blocked['id']
                vetoes[key] = ('Moving this wall onto the drawing would cross another wall.',
                               abs(moves[key] - lines[key].at))
                continue
            split = set()
            step_joins = []
            original_count = len(live_walls)
            for wall in live_walls[:original_count]:
                key = wall['id']
                if key not in order_lines or key in protected:
                    continue
                pending = [wall]
                for part in pending:
                    line = _line(part)
                    step = next(_stepped_ends(part, line, live_walls, step_tracks), None) if line else None
                    if step is None:
                        continue
                    before_walls, before_hits = deepcopy((live_walls, trial_hits)) if trial_hits else ((), ())
                    reason = _split_step(part, line, step, live_walls, trial_rooms, trial_openings,
                                         protected, footprint, stair_areas, deleted, step_joins)
                    if not reason and trial_hits and _tip_enters_opening(
                            before_walls, before_hits, live_walls, trial_hits, part['id']):
                        reason = 'Moving this part of the wall onto the drawing would put a wall end inside an opening.'
                    if reason:
                        vetoes[key] = reason, abs(step[2] - line.at)
                        break
                    pending.extend((part, live_walls[-1]))
                    split.add(key)
                if key in vetoes:
                    break
            else:
                for before, after in zip(walls, trial_walls):
                    before.update(after)
                for before, after in zip(rooms, trial_rooms):
                    before.update(after)
                openings.clear()
                for before, after in zip(hits, trial_hits):
                    before.update(after)
                    openings[before.get('wall')].append(before)
                children = live_walls[original_count:]
                attached_runs = {wid.split('~')[0] for wid in attached}
                attached.update(w['id'] for w in children if w['id'].split('~')[0] in attached_runs)
                attached.update(w['id'] for join in step_joins for w in join)
                walls.extend(children)
                house['walls'].extend(children)
                interior.extend(children)
                result['moved'] = len((moves.keys() | split) - removed)
                break

    step_gaps = [_step_gap(*join) for join in step_joins]
    for wall in interior:
        key = wall['id']
        line = _line(wall)
        if line is None or key in fixed or key in removed:
            continue
        parts = judged_parts(line)
        length = sum(part.length for part in parts)
        longest = max(parts, key=lambda part: part.length, default=line)
        centre = longest.point((longest.lo + longest.hi) / 2)
        if key in vetoes:
            reason, distance = vetoes[key]
            if (reason in (RESTORE_DELETED, RESTORE_PARTIAL, RESTORE_DELETED_STEP)
                    or (length + EPS >= MIN_QUESTION and distance > END_SNAP + EPS)):
                flag(reason, centre, key)
            continue
        if length + EPS < MIN_QUESTION:
            continue
        if sum(_supported(part, outline_ink, NEAR) for part in parts) > (1 - ABSENT) * length + EPS:
            continue
        segment = _segment(wall)
        if (not openings.get(key) and key not in attached and all(_same_room(part, rooms) for part in parts)
                and not any(_spans_step(segment, gap) for gap in step_gaps)
                and not any(segment.distance(stair) <= 1 for stair in stair_areas)
                and all(_blank(part, sheets) for part in parts)):
            removed.add(key)
        else:
            flag(EMPTY_WALL, centre, key)
    if removed:
        house['walls'][:] = [w for w in house['walls'] if w['id'] not in removed]
    result['removed'] = len(removed)

    remaining = [w for w in walls if w['id'] not in removed]
    supports = [w for w in remaining if w.get('state') not in ('ghost', 'proposal')
                and w.get('kind') != 'separator']
    step_ends = {}
    if step_gaps:
        segments = [_segment(wall) for wall in supports]
        for gap in step_gaps:
            bridges = [segment for segment in segments if _spans_step(segment, gap)]
            for end in gap:
                # Weld to the bridge tip when present, so the joint pass keeps
                # the bridge's bearing instead of pulling it off the other run.
                tips = [(end.distance(Point(p)), p) for bridge in bridges for p in bridge.coords]
                distance, tip = min(tips, default=(math.inf, tuple(end.coords[0])))
                step_ends[tuple(end.coords[0])] = tip if distance <= _MEETING_TOLERANCE + EPS else end.coords[0]
    opening_gaps = [span for host in remaining if _live(host) for hit in openings.get(host['id'], ())
                    if (span := _opening_span(_segment(host), hit)) is not None]
    # A moved hand wall still owns its original trace. Do not recover a
    # second copy from the sheet the person just corrected.
    remaining.extend({**w, **w['read_geometry']} for w in walls if w['id'] in fixed
                     and {'from', 'to'} <= (w.get('read_geometry') or {}).keys()
                     and (w.get('src', {}).get('person') or any(
                         o.get('src', {}).get('person') for o in openings.get(w['id'], ()))))
    ids = {w['id'] for w in house['walls']}
    for line in trusted:
        if not outline.covers(line.segment()):
            continue
        for lo, hi in _uncovered(line, remaining):
            part = _missing_part(replace(line, lo=lo, hi=hi), sheets)
            if part is None or _beside_wall(part, remaining):
                continue
            lo, hi = part.lo, part.hi
            a, b = _landing(line, lo, supports, step_ends), _landing(line, hi, supports, step_ends)
            ends = [[round(v, 9) for v in p] for p in
                    (a if a is not None else line.point(lo), b if b is not None else line.point(hi))]
            identity = uuid.uuid5(uuid.NAMESPACE_URL, repr((house.get('id'), level, step_id, ends))).hex
            piece = {'id': f'wall:{identity}', 'level': level, 'from': ends[0], 'to': ends[1],
                     'height': floor.get('ceiling', 9), 'thickness': min(1.2, max(.3, line.thickness)),
                     'exterior': False, 'role': 'interior', 'kind': 'solid', 'state': 'settled',
                     'src': source or {'sheet': '', 'page': 1, 'step': step_id}}
            piece['read_geometry'] = {'from': list(ends[0]), 'to': list(ends[1])}
            if piece['id'] in ids or (deleted is not None and deleted(piece)[0]):
                continue
            segment = _segment(piece)
            if _beside_wall(_line(piece) or part, remaining):
                continue
            if (a is None or b is None or b[1 - line.axis] <= a[1 - line.axis] or not footprint.covers(segment)
                    or any(segment.intersects(stair) for stair in stair_areas)
                    or any(segment.intersects(gap) for gap in opening_gaps)):
                flag(MISSING_WALL, line.point((lo + hi) / 2))
                continue
            house['walls'].append(piece)
            ids.add(piece['id'])
            remaining.append(piece)
            supports.append(piece)
            result['added'] += 1
    if flags != previous:
        house['flags'] = flags
    for key, verb, suffix in (('moved', 'Moved', ' onto the drawn ones'), ('added', 'Added', ''),
                              ('removed', 'Removed', ''), ('flagged', 'Flagged', ' for checking')):
        count = result[key]
        if count:
            noun = 'wall' if count == 1 else 'walls'
            if count == 1 and key == 'moved':
                suffix = ' onto the drawn one'
            result['notes'].append(f'{verb} {count} interior {noun} of {name}{suffix}.')
    return result
