"""Pure place records, validation and migration; no storage dependencies."""

from copy import deepcopy
import math
import re
from statistics import median
import uuid

from services import twin_register


KINDS = {
    'main_house': 'Main house', 'garage': 'Garage', 'adu': 'ADU or guest house',
    'pool_house': 'Pool house', 'shed': 'Shed', 'greenhouse': 'Greenhouse',
    'barn': 'Barn', 'studio': 'Studio or office', 'workshop': 'Workshop', 'other': 'Other',
}
SHELL_DEFAULT = {'storeys': 1, 'wall_height': 8, 'roof': 'gable', 'pitch': 6, 'door_side': 'front'}
KIND_SHELL = {
    'main_house': {'storeys': 2, 'wall_height': 9}, 'garage': {'wall_height': 9},
    'adu': {'wall_height': 9}, 'pool_house': {'wall_height': 9},
    'greenhouse': {'wall_height': 7, 'pitch': 8}, 'barn': {'wall_height': 12, 'pitch': 8},
    'studio': {'wall_height': 9}, 'workshop': {'wall_height': 10},
}
BUILDING_ROLES = ('floor', 'roof', 'elevation', 'other', 'skip')
LOT_ROLES = ('plot', 'survey', 'landscape', 'other', 'skip')
LOT = 'lot'
# Ids a plan's buildings may carry without a place record (read builds mint
# 'house'; the migrated household uses hyphenated ids).
_ID_KINDS = {'house': 'main_house', 'main_house': 'main_house', 'main-house': 'main_house',
             'pool_house': 'pool_house', 'pool-house': 'pool_house'}


def shell_for(kind) -> dict:
    return {**SHELL_DEFAULT, **KIND_SHELL.get(kind, {})}


def _bounded(value, low, high):
    return (type(value) in (int, float) and low <= value <= high
            and math.isfinite(value))


def check_shell(card) -> dict:
    if not isinstance(card, dict):
        raise ValueError('A shell needs its dimensions and roof shape.')
    result = {**SHELL_DEFAULT, **card}
    if type(result['storeys']) is not int or not 1 <= result['storeys'] <= 4:
        raise ValueError('Choose one to four storeys.')
    if not _bounded(result['wall_height'], 6, 20):
        raise ValueError('Wall height must be between 6 and 20 feet.')
    if result['roof'] not in ('gable', 'hip', 'shed', 'flat'):
        raise ValueError('Choose a gable, hip, shed or flat roof.')
    if not _bounded(result['pitch'], 0, 24):
        raise ValueError('Roof pitch must be between 0 and 24.')
    if result['roof'] == 'flat':
        result['pitch'] = 0
    if result['door_side'] not in ('front', 'back', 'left', 'right'):
        raise ValueError('Choose the front, back, left or right side for the door.')
    return result


def _cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(a, b, p):
    return (min(a[0], b[0]) <= p[0] <= max(a[0], b[0])
            and min(a[1], b[1]) <= p[1] <= max(a[1], b[1]))


def _intersects(a, b, c, d):
    ab_c, ab_d, cd_a, cd_b = _cross(a, b, c), _cross(a, b, d), _cross(c, d, a), _cross(c, d, b)
    return ((ab_c * ab_d < 0 and cd_a * cd_b < 0)
            or (ab_c == 0 and _on_segment(a, b, c))
            or (ab_d == 0 and _on_segment(a, b, d))
            or (cd_a == 0 and _on_segment(c, d, a))
            or (cd_b == 0 and _on_segment(c, d, b)))


def check_footprint(points) -> list:
    if not isinstance(points, (list, tuple)) or not 3 <= len(points) <= 64:
        raise ValueError('A footprint needs between 3 and 64 points.')
    if any(not isinstance(p, (list, tuple)) or len(p) != 2
           or any(not _bounded(v, -2000, 2000) for v in p) for p in points):
        raise ValueError('Footprint points must be finite and within 2000 feet of the origin.')
    result = [list(p) for p in points]
    count = len(result)
    for i, a in enumerate(result):
        b, previous = result[(i + 1) % count], result[i - 1]
        if a == b:
            raise ValueError('A footprint needs distinct neighbouring points.')
        # Adjacent edges may meet, but must not double back over each other.
        if _cross(previous, a, b) == 0 and (
                (previous[0] - a[0]) * (b[0] - a[0])
                + (previous[1] - a[1]) * (b[1] - a[1])) > 0:
            raise ValueError('A footprint cannot cross itself.')
        for j in range(i + 1, count):
            if j == i + 1 or (i == 0 and j == count - 1):
                continue
            if _intersects(a, b, result[j], result[(j + 1) % count]):
                raise ValueError('A footprint cannot cross itself.')
    area = abs(sum(p[0] * result[(i + 1) % count][1]
                   - p[1] * result[(i + 1) % count][0] for i, p in enumerate(result))) / 2
    if area < 4:
        raise ValueError('A footprint must cover at least 4 square feet.')
    return result


def shell_building(building: dict, step_id: str) -> dict:
    """Build local geometry from an accepted footprint and the shell card."""
    if not building.get('footprint'):
        raise ValueError(f"Give {building['name']} a footprint: type its size or draw it on the lot.")
    footprint = check_footprint(building['footprint'])
    card = check_shell({**shell_for(building['kind']), **building.get('shell', {})})
    height = card['wall_height']

    def piece(piece_kind, **fields):
        return {'id': f'{piece_kind}:{uuid.uuid4().hex}', 'state': 'settled',
                'src': {'sheet': '', 'page': 1, 'step': step_id}, **fields}

    levels, walls = [], []
    edges = list(zip(footprint, footprint[1:] + footprint[:1]))
    for n in range(1, card['storeys'] + 1):
        level = f'L{n}'
        levels.append({'id': level, 'name': f'Floor {n}', 'elevation': (n - 1) * height,
                       'ceiling': height, 'outline': deepcopy(footprint)})
        walls.extend(piece('wall', level=level, **{'from': list(a), 'to': list(b)},
                           thickness=0.5, height=height, exterior=True) for a, b in edges)

    # Counterclockwise edges have outward normals (dy, -dx); reverse for CW.
    winding = 1 if sum(a[0] * b[1] - b[0] * a[1] for a, b in edges) > 0 else -1
    direction = {'front': (0, -1), 'back': (0, 1), 'left': (-1, 0), 'right': (1, 0)}[card['door_side']]
    facing = [wall for wall in walls if wall['level'] == 'L1' and winding * (
        (wall['to'][1] - wall['from'][1]) * direction[0]
        - (wall['to'][0] - wall['from'][0]) * direction[1]) > 0]
    wall = max(facing, key=lambda w: math.dist(w['from'], w['to']), default=None)
    openings = []
    if wall is not None:
        length = math.dist(wall['from'], wall['to'])
        if length >= 2:
            openings.append(piece('opening', kind='door', wall=wall['id'], at=length / 2,
                                  width=min(3, length - 1), head=min(6.67, height - 0.25), sill=0))

    x0, y0 = (min(p[i] for p in footprint) for i in (0, 1))
    x1, y1 = (max(p[i] for p in footprint) for i in (0, 1))
    roof = piece('roof', kind=card['roof'], rect=[x0, y0, x1, y1],
                 ridge='x' if x1 - x0 >= y1 - y0 else 'y', pitch=card['pitch'],
                 plate=card['storeys'] * height, overhang=1, pitch_source='card')
    if card['roof'] == 'shed':
        roof['low_side'] = 'y1'
    return {**{k: building[k] for k in ('id', 'name', 'kind')},
            'position': [0, 0], 'rotation': 0, 'base': 0, 'levels': levels,
            'walls': walls, 'openings': openings, 'rooms': [], 'roof': {'sections': [roof]}}


def new_id(name, taken) -> str:
    stem = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:40].rstrip('-') or 'building'
    candidate, number = stem, 2
    while candidate == LOT or candidate in taken:
        suffix = f'-{number}'
        candidate = stem[:40 - len(suffix)].rstrip('-') + suffix
        number += 1
    return candidate


def empty_place() -> dict:
    return {'buildings': [], 'lot': {'placement': None, 'read': None}, 'photo_tags': {}}


def migrate(row: dict, plan: dict | None) -> dict:
    result = empty_place()
    planned = {b['id']: b for b in (plan or {}).get('buildings', [])}
    ids = []
    for page in row.get('page_roles', []):
        if page.get('role') != 'plot':
            bid = page.get('building', 'house')
            if bid != LOT and bid not in ids:
                ids.append(bid)
    ids.extend(bid for bid in planned if bid != LOT and bid not in ids)
    if 'house' not in ids and any(
            s['kind'] == 'drawing'
            and not any(p['source'] == s['id'] for p in row.get('page_roles', []))
            for s in row.get('sources', [])):
        ids.append('house')
    for bid in ids:
        own = planned.get(bid, {}).get('kind')
        kind = own if own in KINDS else _ID_KINDS.get(bid, 'other')
        name = planned.get(bid, {}).get('name') or (KINDS[kind] if kind != 'other' else bid)
        result['buildings'].append({
            'id': bid, 'name': name, 'kind': kind, 'footprint': None, 'footprint_from': None,
            'shell': shell_for(kind), 'shell_from': 'default',
        })
    result['photo_tags'] = {s['id']: [*ids, LOT] for s in row.get('sources', []) if s['kind'] == 'photo'}
    return result


def to_master(crop, uv) -> list:
    x0, y0, x1, y1 = crop['box']
    width, height = crop['master']
    return [(x0 + uv[0] * (x1 - x0)) * width,
            (y0 + uv[1] * (y1 - y0)) * height]


def plot_street_edge(crop, fragment, edge=None) -> list:
    """Use the chosen or read street edge, falling back to the longest edge."""
    if edge is None:
        edge = fragment.get('street_edge')
    if edge is None:
        lot = [to_master(crop, p) for p in fragment['lot']]
        i = max(range(len(lot)), key=lambda i: math.dist(lot[i], lot[(i + 1) % len(lot)]))
        edge = [i, (i + 1) % len(lot)]
    return edge


def plot_registration(crop, fragment, edge=None) -> dict:
    """Place the street on the x axis, with the lot behind it at positive y."""
    lot = [to_master(crop, p) for p in fragment['lot']]
    printed, seen = [], set()
    for row in fragment.get('edges') or []:
        if row['edge'] in seen:
            continue
        seen.add(row['edge'])
        if math.dist(lot[row['edge']], lot[(row['edge'] + 1) % len(lot)]) >= 1:
            printed.append(row)
    dim = fragment.get('scale')
    bar_scale = None
    if dim:
        try:
            bar_scale = twin_register.from_dimension(to_master(crop, dim['a']), to_master(crop, dim['b']), dim['feet'])
        except ValueError:
            if not printed:
                raise
    scale = (median(twin_register.from_dimension(lot[e['edge']], lot[(e['edge'] + 1) % len(lot)], e['feet'])
                    for e in printed) if printed else bar_scale)
    if scale is None:
        raise ValueError('A plot needs printed lot edge lengths or a scale dimension.')
    explicit_edge = edge is not None
    edge = plot_street_edge(crop, fragment, edge)
    if explicit_edge and (not isinstance(edge, list) or len(edge) != 2
            or any(type(i) is not int or not 0 <= i < len(lot) for i in edge)
            or (edge[1] - edge[0]) % len(lot) not in (1, len(lot) - 1)):
        raise ValueError('Choose two neighbouring lot corners for the street edge.')
    a, b = (lot[i] for i in edge)
    reg = twin_register.from_two_points(a, b, [0, 0], [math.dist(a, b) * scale, 0])
    edges = list(zip(lot, lot[1:] + lot[:1]))
    area2 = sum(a[0] * b[1] - b[0] * a[1] for a, b in edges)
    centre = ([sum((a[i] + b[i]) * (a[0] * b[1] - b[0] * a[1])
                   for a, b in edges) / (3 * area2) for i in (0, 1)]
              if abs(area2) >= 1e-9 else [sum(p[i] for p in lot) / len(lot) for i in (0, 1)])
    if twin_register.apply(reg, centre)[1] < 0:
        reg = twin_register.from_two_points(b, a, [0, 0], [math.dist(a, b) * scale, 0])
    if printed and bar_scale is not None:
        disagreement = abs(bar_scale / scale - 1) * 100
        if disagreement > 5 and not math.isclose(disagreement, 5, abs_tol=1e-9):
            reg['notes'] = [f'plot scale bar disagrees with printed lot edges by {disagreement:.0f}%; used the edges']
    return reg


def clean_outline(points, tol=1e-6) -> list:
    """Keep surviving vertices in order; remove duplicates and collinear spurs.

    tol uses the input frame's units. Collinearity allows one degree in either
    direction, so both straight-through vertices and reversing tips are removed.
    This is read cleanup only; check_footprint still owns strict validation.
    """
    result = [list(p) for p in points]
    while len(result) >= 3:
        for i, p in enumerate(result):
            a, b = result[i-1], result[(i+1) % len(result)]
            lengths = math.dist(a, p), math.dist(p, b)
            if min(lengths) <= tol or abs(_cross(a, p, b)) <= math.sin(math.radians(1))*lengths[0]*lengths[1]:
                result.pop(i)
                break
        else:
            break
    return result


def plot_suggestions(fragment, crop, reg) -> list[dict]:
    lot = [twin_register.apply(reg, to_master(crop, p)) for p in fragment['lot']]
    bounds = [[min(p[i] for p in lot), max(p[i] for p in lot)] for i in (0, 1)]
    suggestions = []
    for number, building in enumerate(fragment.get('buildings', []), 1):
        for outline in (building.get('body_outline'), building.get('outline')):
            try:
                pixels = clean_outline([to_master(crop, p) for p in outline])
                world = check_footprint([twin_register.apply(reg, p) for p in pixels])
                break
            except (ValueError, TypeError, KeyError, IndexError):
                continue
        else:
            # Plot read records have no warning/notes channel. One unusable
            # building must not discard the other suggestions or the strict lot.
            continue
        bands = [(sum(p[i] for p in world) / len(world) - lo) / (hi - lo) if hi > lo else .5
                 for i, (lo, hi) in enumerate(bounds)]
        horizontal = 'left' if bands[0] < 1/3 else 'right' if bands[0] > 2/3 else ''
        depth = 'front' if bands[1] < 1/3 else 'back' if bands[1] > 2/3 else ''
        where = ' '.join(filter(None, (depth, horizontal))) or 'middle'
        suggestions.append({'id': f'plot-{number}', 'outline': world, 'outline_px': pixels,
                            'size_ft': [max(p[i] for p in world) - min(p[i] for p in world) for i in (0, 1)],
                            'where': 'at the ' + where, 'name': building['name'],
                            'state': 'open', 'building': None})
    return suggestions


def enclosed_plot_outline(footprint, body, porches, move, *, survey_axis=0):
    """Trim a projection only when a drawn porch identifies the extra side."""
    from services import twin_model

    if abs(math.remainder(move['angle'] - survey_axis, 90)) > 1e-6 or len(body) < 3 or not porches:
        return footprint
    if not twin_register.has_survey_axes(footprint, survey_axis):
        return footprint
    original = footprint
    survey_frame = dict(position=[0, 0], rotation=survey_axis)
    footprint = [twin_register.to_local(survey_frame, p) for p in footprint]
    pose = dict(position=move['offset'], rotation=move['angle'])

    def in_survey(point):
        return twin_register.to_local(survey_frame, twin_register.to_world(pose, point))

    body = [in_survey(p) for p in body]
    lo = [min(p[i] for p in footprint) for i in (0, 1)]
    hi = [max(p[i] for p in footprint) for i in (0, 1)]
    body_lo = [min(p[i] for p in body) for i in (0, 1)]
    body_hi = [max(p[i] for p in body) for i in (0, 1)]
    span = [hi[i] - lo[i] for i in (0, 1)]
    body_span = [body_hi[i] - body_lo[i] for i in (0, 1)]
    extra = [span[i] - body_span[i] for i in (0, 1)]
    axis = max(range(2), key=extra.__getitem__)
    if extra[axis] <= 2 or abs(extra[1 - axis]) > 1:
        return original

    sides = set()
    for porch in porches:
        points = [in_survey(p) for p in porch['polygon']]
        centre = twin_model._centroid(points)
        if centre[axis] < body_lo[axis] and min(p[axis] for p in points) < body_lo[axis] - 1:
            sides.add(-1)
        if centre[axis] > body_hi[axis] and max(p[axis] for p in points) > body_hi[axis] + 1:
            sides.add(1)
    if len(sides) != 1:
        return original
    side = sides.pop()
    cut = hi[axis] - body_span[axis] if side == -1 else lo[axis] + body_span[axis]
    clipped = []
    for p, q in zip(footprint, footprint[1:] + footprint[:1]):
        a, b = (p[axis] - cut) * side, (q[axis] - cut) * side
        if a <= 0:
            clipped.append(p)
        if a * b < 0:
            t = a / (a - b)
            clipped.append([p[i] + t * (q[i] - p[i]) for i in (0, 1)])
    try:
        clipped = check_footprint(clean_outline(clipped))
    except ValueError:
        return original
    body_area = twin_model._area(body)
    if abs(twin_model._area(clipped) - body_area) > .1 * body_area:
        return original
    return [twin_register.to_world(survey_frame, p) for p in clipped]


def sheet_matrix(reg, crop) -> list:
    """SVG affine matrix from full-page uv, independent of the read's crop."""
    origin = twin_register.apply(reg, [0, 0])
    x = twin_register.apply(reg, [crop['master'][0], 0])
    y = twin_register.apply(reg, [0, crop['master'][1]])
    return [x[0] - origin[0], x[1] - origin[1], y[0] - origin[0], y[1] - origin[1], *origin]
