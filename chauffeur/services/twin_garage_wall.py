"""Match draft garage doors to thick overhead-door runs on registered sheets."""

from collections import defaultdict
from dataclasses import dataclass
import math

from services.twin_wall_check import EPS, _intervals, drawn_flag


MOVED = 'The drawing shows this garage door on another wall, so I moved it. Check it.'
LINE = .8
COVERAGE_LINE = 2.5  # Ink of a recessed or projecting (bay) window still explains the old span.
JAMB = .5
JAMB_GAP = .3
CORNER = .5
PARALLEL = math.tan(math.radians(5))
WIDTHS = (8, 9, 10, 12, 14, 16, 18)


@dataclass(frozen=True)
class Run:
    lo: float
    hi: float
    offset: float
    thickness: float

    @property
    def length(self):
        return self.hi - self.lo

    @property
    def centre(self):
        return (self.lo + self.hi) / 2


class WallLine:
    def __init__(self, wall):
        self.wall = wall
        self.start, end = wall['from'], wall['to']
        self.length = math.dist(self.start, end)
        self.dx, self.dy = ((b - a) / self.length for a, b in zip(self.start, end))

    def point(self, at):
        return [self.start[0] + self.dx * at, self.start[1] + self.dy * at]

    def project(self, row, tolerance):
        stations, offsets = [], []
        for x, y in (row['from'], row['to']):
            x, y = x - self.start[0], y - self.start[1]
            stations.append(x * self.dx + y * self.dy)
            offsets.append(y * self.dx - x * self.dy)
        lo, hi = sorted(stations)
        if (hi <= 0 or lo >= self.length or hi - lo <= EPS
                or max(map(abs, offsets)) > tolerance + EPS
                or abs(offsets[1] - offsets[0]) > PARALLEL * (hi - lo) + EPS):
            return None
        return Run(lo, hi, sum(offsets) / 2, row.get('thickness', 0))


def size_class(width):
    if 7.5 - EPS <= width <= 11 + EPS:
        return 'single'
    if 14 - EPS <= width <= 20 + EPS:
        return 'double'
    return None


def span(opening):
    return opening['at'] - opening['width'] / 2, opening['at'] + opening['width'] / 2


def overlap(a, b):
    return max(0, min(a[1], b[1]) - max(a[0], b[0]))


def openings_overlap(a, b):
    return (a.get('wall') == b.get('wall') and overlap(span(a), span(b)) > EPS
            and min(a['head'], b['head']) - max(a['sill'], b['sill']) > EPS)


def _corner(a, b):
    # Collinear wall parts share a joint, but do not turn a corner.
    return (abs(a.dx * b.dy - a.dy * b.dx) > PARALLEL
            and min(math.dist(p, q) for p in (a.wall['from'], a.wall['to'])
                    for q in (b.wall['from'], b.wall['to'])) <= CORNER)


def _jambs(run, runs, line, neighbours):
    before = [r.thickness for r in runs if abs(r.hi - run.lo) <= JAMB_GAP
              and min(r.hi, run.lo) - max(0, r.lo) >= JAMB - EPS
              and abs(r.offset - run.offset) <= JAMB_GAP]
    after = [r.thickness for r in runs if abs(r.lo - run.hi) <= JAMB_GAP
             and min(line.length, r.hi) - max(r.lo, run.hi) >= JAMB - EPS
             and abs(r.offset - run.offset) <= JAMB_GAP]

    def corner(at):
        return any(other.length >= JAMB and any(math.dist(line.point(at), p) <= CORNER
                   for p in (other.wall['from'], other.wall['to'])) for other in neighbours)

    return before, after, (bool(before) or (abs(run.lo) <= JAMB_GAP and corner(0))) and (
        bool(after) or (abs(run.hi - line.length) <= JAMB_GAP and corner(line.length)))


def _door_runs(line, neighbours, rows, tolerance=LINE):
    runs = [run for row in rows if (run := line.project(row, tolerance))]
    for run in runs:
        if not size_class(run.length):
            continue
        before, after, has_jambs = _jambs(run, runs, line, neighbours)
        # The panel must be distinctly thicker than wall ink on its track.
        jambs = before + after
        if not jambs:
            jambs = [line.wall['thickness']]
        thickness = max(jambs)
        if run.thickness >= max(thickness + .07, thickness * 1.2) - EPS:
            yield run, has_jambs


def _coverage(line, portion, rows, tolerance, *, limit_off_wall=False):
    spans = ((max(run.lo, portion[0]), min(run.hi, portion[1]))
             for row in rows if (run := line.project(row, tolerance))
             and (not limit_off_wall or line.project(row, LINE)
                  or (run.lo >= portion[0] - 2 - EPS and run.hi <= portion[1] + 2 + EPS)))
    return sum(hi - lo for lo, hi in _intervals(spans))


def _rooms_at(line, portion, room_edges):
    return {index for index, edges in enumerate(room_edges)
            if _coverage(line, portion, edges, CORNER) + EPS >= (portion[1] - portion[0]) / 2}


def relocate(house, level, sheets, *, deleted, valid, geometry):
    """Return the original door positions vacated by unambiguous corrections."""
    doors = [o for o in house['openings'] if o['kind'] == 'garage' and o.get('state') not in ('ghost', 'proposal')
             and o.get('src', {}).get('step') == 'draft' and not o['src'].get('person')
             and size_class(o['width'])]
    if not doors or not any(sheets):
        return []
    lines = {w['id']: WallLine(w) for w in house['walls'] if w['level'] == level
             and w.get('exterior') and w.get('state') not in ('ghost', 'proposal')
             and math.dist(w['from'], w['to']) > EPS}
    neighbours = {wid: [other for other in lines.values() if _corner(line, other)]
                  for wid, line in lines.items()}
    rows_by_wall = {wid: [list(_door_runs(line, neighbours[wid], rows)) for rows in sheets]
                    for wid, line in lines.items()}
    all_rows = [row for page in sheets for row in page]
    occupied = defaultdict(list)
    for opening in house['openings']:
        if opening.get('wall') in lines and opening.get('state') not in ('ghost', 'proposal'):
            occupied[opening['wall']].append(opening)
    rings = [r['polygon'] for r in house.get('rooms', []) if r['level'] == level
             and r.get('state') not in ('ghost', 'proposal') and len(r.get('polygon', [])) >= 3]
    rooms = [[{'from': a, 'to': b} for a, b in zip(ring, ring[1:] + ring[:1])] for ring in rings]
    proposals = []
    for door in doors:
        wid = door.get('wall')
        line = lines.get(wid)
        if line is None or line.wall.get('src', {}).get('person') or deleted(door, line, span(door), original=True):
            continue
        category = size_class(door['width'])
        own_span = span(door)
        if any(size_class(run.length) == category and overlap(own_span, (run.lo, run.hi)) > EPS
               for rows in sheets for run, _ in _door_runs(line, neighbours[wid], rows, COVERAGE_LINE)):
            # A half-span overlap supports the existing door. Any smaller
            # overlap still prevents the confident contradiction needed to move it.
            continue
        if _coverage(line, own_span, all_rows, COVERAGE_LINE, limit_off_wall=True) + EPS < .7 * door['width']:
            continue
        source_rooms = _rooms_at(line, own_span, rooms)
        candidates = []
        for target_id, target in lines.items():
            if target_id == wid or target.wall.get('src', {}).get('person'):
                continue
            if not source_rooms and target not in neighbours[wid]:
                continue
            for page in rows_by_wall[target_id]:
                for run, has_jambs in page:
                    bounds = run.lo, run.hi
                    if (not has_jambs or size_class(run.length) != category
                            or (source_rooms and not source_rooms.intersection(_rooms_at(target, bounds, rooms)))
                            or any(o['kind'] != 'window' and overlap(bounds, span(o)) > EPS
                                   for o in occupied[target_id])
                            or deleted(door, target, bounds, original=False)):
                        continue
                    width = door['width'] if door.get('printed_width') else max(
                        (width for width in WIDTHS if width <= run.length + EPS), default=run.length)
                    moved = {**door, 'wall': target_id, 'at': run.centre, 'width': width}
                    if (valid(moved)
                            and not any(openings_overlap(moved, o) for o in occupied[target_id])
                            and not any(target_id == other['wall'] and abs(moved['at'] - other['at']) <= JAMB_GAP
                                        for other in candidates)):
                        candidates.append(moved)
        if len(candidates) == 1:
            proposals.append((door, candidates[0]))

    vacated = []
    for door, moved in proposals:
        if any(other is not door and openings_overlap(moved, candidate) for other, candidate in proposals):
            continue
        vacated.append(door.copy())
        door.setdefault('read_geometry', geometry(door))
        door.update({key: moved[key] for key in ('wall', 'at', 'width')})
        flags = house.setdefault('flags', [])
        flags[:] = [f for f in flags if f.get('piece') != door['id'] or f.get('text') != MOVED]
        flags.append(drawn_flag(level, MOVED, lines[door['wall']].point(door['at']), door['id']))
    return vacated
