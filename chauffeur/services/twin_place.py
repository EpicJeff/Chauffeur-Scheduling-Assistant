"""Pure place records, validation and migration; no storage dependencies."""

from copy import deepcopy
import math
import re
from statistics import median
import uuid

from shapely.geometry import Polygon, box
from shapely.ops import unary_union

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
    edge_scales = [twin_register.from_dimension(lot[e['edge']], lot[(e['edge'] + 1) % len(lot)], e['feet'])
                   for e in printed]
    scale = median(edge_scales) if edge_scales else bar_scale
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
    uncertainty = median(abs(value / scale - 1) for value in (edge_scales or [bar_scale]))
    if len(edge_scales) == 1 and bar_scale is not None:
        uncertainty = abs(bar_scale / scale - 1)
    if uncertainty > 1e-9:
        reg['scale_uncertainty'] = uncertainty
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


def survey_building(building, crop, reg, lot, street_edge):
    """Keep independent survey rings and printed dimensions in the lot frame."""
    evidence = {'scale_uncertainty': reg.get('scale_uncertainty', 0),
                'dimensions': building.get('body_dimensions', {})}
    if evidence['dimensions']:
        evidence['dimension_axis'] = reg.get('angle')
        if len(street_edge) == 2 and all(0 <= i < len(lot) for i in street_edge):
            a, b = (lot[i] for i in street_edge)
            if a != b:
                evidence['dimension_axis'] = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))
    for key in ('outline', 'body_outline'):
        try:
            pixels = [to_master(crop, p) for p in building.get(key) or []]
            evidence[key] = check_footprint([twin_register.apply(reg, p) for p in clean_outline(pixels)])
        except ValueError:
            continue
        if key == 'body_outline' and building.get('projections'):
            # Keep the original order and vertices for the reply's edge indices.
            evidence['projection_body'] = [twin_register.apply(reg, p) for p in pixels]
            evidence['projections'] = building['projections']
    if 'body_outline' in evidence:
        evidence['axis'] = twin_register.survey_axis(evidence['body_outline'], lot, street_edge)
    if building.get('lot_ties'):
        # Indices belong to this read, which can differ from the accepted lot.
        evidence['lot_ties'] = deepcopy(building['lot_ties'])
        evidence['tie_lot'] = lot
    return evidence


def accepted_survey(target, lot):
    """Use the read linked to this building, even if its accepted outline was dragged."""
    plot = lot.get('read') or {}
    if not plot or target.get('footprint_from') != 'plot' or target.get('footprint_read') != plot['id']:
        return {}
    accepted = [s for s in plot.get('suggestions', [])
                if s.get('state') == 'accepted' and s.get('building') == target['id']]
    if not accepted:
        return {}
    suggestion = next((s for s in accepted if s['id'] == target.get('footprint_suggestion')), None)
    if suggestion is None:
        suggestion = next((s for s in accepted if s['outline'] == target.get('footprint')), accepted[-1])
    # Suggestion numbers track the original read index, including skipped outlines.
    number = re.fullmatch(r'plot-([1-9]\d*)', suggestion.get('id', ''))
    buildings = (plot.get('fragment') or {}).get('buildings', [])
    if not number or int(number[1]) > len(buildings):
        return {}
    return survey_building(buildings[int(number[1]) - 1], plot['crop'], plot['registration'],
                           plot.get('lot') or [], plot.get('street_edge') or [])


def ground_level(building):
    levels = sorted(building['levels'], key=lambda level: level['elevation'])
    return next((level for level in levels if level['elevation'] >= -1e-8), levels[0])


def survey_body_area_disagrees(drawn, body):
    from services import twin_model

    body_area = twin_model._area(body)
    return abs(twin_model._area(drawn) - body_area) > .2 * body_area


def _projection_depth(outline, axis, sign, edge, start, end):
    """Farthest projection within the span of one drawn frontage."""
    along = 1 - axis
    depth = 0
    for a, b in zip(outline, outline[1:] + outline[:1]):
        lo, hi = sorted((a, b), key=lambda p: p[along])
        span = hi[along] - lo[along]
        if span <= 1e-8:
            if start < lo[along] < end:
                depth = max(depth, *(sign * (p[axis] - edge) for p in (a, b)))
            continue
        left, right = max(start, lo[along]), min(end, hi[along])
        if left < right:
            for at in (left, right):
                value = lo[axis] + (hi[axis] - lo[axis]) * ((at - lo[along]) / span)
                depth = max(depth, sign * (value - edge))
    return depth


def _printed_projection_edges(evidence, pose):
    """Resolve printed rows to body edges in the building's fitted frame."""
    body = evidence.get('projection_body') or []
    edges = list(zip(body, body[1:] + body[:1]))
    # Positive winding puts the exterior to the right of a directed edge.
    winding = 1 if sum(a[0] * b[1] - b[0] * a[1] for a, b in edges) > 0 else -1
    local = [twin_register.to_local(pose, p) for p in body]
    for i, (a, b) in enumerate(edges):
        if a == b:
            continue
        dx, dy = winding * (b[0] - a[0]), winding * (b[1] - a[1])
        # The lot frame places the street on x and the lot behind it on +y.
        side = ('right' if dy > 0 else 'left') if abs(dy) > abs(dx) else ('rear' if dx < 0 else 'front')
        for index, row in enumerate(evidence.get('projections', [])):
            if row.get('edge') == i or row.get('side') == side:
                yield index, local[i], local[(i + 1) % len(local)], winding


def _bounds(polygon):
    return [min(p[i] for p in polygon) for i in (0, 1)] + [max(p[i] for p in polygon) for i in (0, 1)]


def _frontages(pieces, edge, extent):
    axis, sign = edge % 2, 1 if edge >= 2 else -1
    inner = extent[edge]
    return [(piece, rect) for piece, rect in pieces if sign * (rect[edge] - inner) > .5
            and sign * ((rect[axis] + rect[axis + 2]) / 2 - inner) > 0]


def _printed_porch_matches(evidence, pose, body_bounds, front_porch):
    candidates = [set() for _ in evidence.get('projections', [])]
    for index, a, b, winding in _printed_projection_edges(evidence, pose):
        for edge, matches in enumerate(front_porch):
            axis, along, sign = edge % 2, 1 - edge % 2, 1 if edge >= 2 else -1
            normal = winding * (b[along] - a[along]) * (1 if axis == 0 else -1)
            if sign * normal <= abs(b[axis] - a[axis]) or abs((a[axis] + b[axis]) / 2 - body_bounds[edge]) > .5:
                continue
            for porch, rect in matches:
                if min(max(a[along], b[along]), rect[along + 2]) > max(min(a[along], b[along]), rect[along]) + .25:
                    candidates[index].add((edge, porch['id']))
    return candidates


def printed_porch_support(evidence, pose, drawn, porches, local_axis):
    """Count printed rows that identify one porch of a plausible depth."""
    if not evidence.get('projections') or not porches:
        return 0
    grid = {'position': [0, 0], 'rotation': local_axis}
    extent = _bounds([twin_register.to_local(grid, point) for point in drawn])
    bounds = {p['id']: _bounds([twin_register.to_local(grid, point) for point in p['polygon']])
              for p in porches if p.get('id')}
    front_porch = [_frontages([(dict(id=pid), rect) for pid, rect in bounds.items()], edge, extent)
                   for edge in range(4)]
    grid_pose = {**pose, 'rotation': pose['rotation'] + local_axis}
    body_bounds = _bounds([twin_register.to_local(grid_pose, point) for point in evidence['body_outline']])
    candidates = _printed_porch_matches(evidence, grid_pose, body_bounds, front_porch)
    depths = {}
    for row, matches in zip(evidence['projections'], candidates, strict=True):
        if len(matches) == 1:
            match, = matches
            depths.setdefault(match, []).append(row['feet'])
    supported = 0
    for (edge, pid), values in depths.items():
        drawn_depth = abs(bounds[pid][edge] - extent[edge])
        lo, hi = min(values), max(values)
        if drawn_depth / 2 <= lo <= hi <= 2 * drawn_depth and hi - lo <= .01:
            supported += 1
    return supported


def _tie_ring(outline, origin, nx, ny):
    """Express a ring along the lot line and inward from it, counterclockwise."""
    edges = list(zip(outline, outline[1:] + outline[:1]))
    if sum(a[0] * b[1] - b[0] * a[1] for a, b in edges) < 0:
        outline = outline[::-1]
    return [(ny * (x - origin[0]) - nx * (y - origin[1]), nx * (x - origin[0]) + ny * (y - origin[1]))
            for x, y in outline]


def _tie_facing_wall(a, b):
    # A counterclockwise ring travels forward along this side of the building.
    return b[0] - a[0] > max(1e-8, 2 * abs(b[1] - a[1]))


def _tie_steps(ring):
    """Yield each square step's position along the line and signed change in setback."""
    for i, b in enumerate(ring):
        a, c, d = ring[i-1], ring[(i+1) % len(ring)], ring[(i+2) % len(ring)]
        change = c[1] - b[1]
        rise = abs(change)
        # Require a short return between two sustained runs. A sloping or
        # jagged trace of a single flat wall alone is weak evidence of a step.
        if (rise > 1.25 and abs(c[0] - b[0]) <= rise / 2
                and b[0] - a[0] >= 4 and d[0] - c[0] >= 4
                and _tie_facing_wall(a, b) and _tie_facing_wall(c, d)):
            yield (b[0] + c[0]) / 2, change


def _tie_distance(walls, trace):
    distance = min(p[1] for p in walls)
    drawn_extent = max(p[1] for p in walls) - distance
    traced_extent = max(p[1] for p in trace) - min(p[1] for p in trace)
    misfit = abs(drawn_extent - traced_extent)
    runs = clean_outline(walls)
    nearest = [(a, b) for a, b in zip(runs, runs[1:] + runs[:1])
               if _tie_facing_wall(a, b) and min(a[1], b[1]) <= distance + 1e-8]
    if not nearest:
        return distance, misfit
    a, b = max(nearest, key=lambda wall: wall[1][0] - wall[0][0])
    start, end = a[0] - .75, b[0] + .75
    drawn_steps = list(_tie_steps(runs))
    undrawn_step = any(
        start <= at <= end
        and not any(abs(at - drawn_at) <= 3 + 1e-8 and change * drawn_change > 0
                    for drawn_at, drawn_change in drawn_steps)
        for at, change in _tie_steps(trace)
    )
    if not undrawn_step:
        return distance, misfit

    traced_distances = []
    for a, b in zip(trace, trace[1:] + trace[:1]):
        if _tie_facing_wall(a, b):
            left, right = max(a[0], start), min(b[0], end)
            if left < right:
                slope = (b[1] - a[1]) / (b[0] - a[0])
                traced_distances.extend(a[1] + slope * (at - a[0]) for at in (left, right))
    return (min(traced_distances), 0) if traced_distances else (distance, misfit)


def lot_tie_shift(drawn, pose, evidence):
    """Return the translation implied by printed setbacks to the surveyed walls."""
    lot = evidence.get('tie_lot') or []
    edges = list(zip(lot, lot[1:] + lot[:1]))
    winding = 1 if sum(a[0] * b[1] - b[0] * a[1] for a, b in edges) > 0 else -1
    walls = [twin_register.to_world(pose, point) for point in drawn]
    body = evidence.get('body_outline')
    measurements = []
    notes = []
    for row in evidence.get('lot_ties', []):
        index, feet = row['edge'], row['feet']
        if not 0 <= index < len(edges) or not _bounded(feet, 0, math.inf):
            continue
        a, b = edges[index]
        length = math.dist(a, b)
        if length <= 1e-8:
            continue
        nx, ny = winding * (a[1] - b[1]) / length, winding * (b[0] - a[0]) / length
        drawn_ring = _tie_ring(walls, a, nx, ny)
        if body:
            distance, misfit = _tie_distance(drawn_ring, _tie_ring(body, a, nx, ny))
        else:
            distance, misfit = min(p[1] for p in drawn_ring), 0
        limit = min(3, max(2, 1 + misfit + feet * evidence.get('scale_uncertainty', 0)))
        measurements.append((nx, ny, feet - distance, limit))

    # Parallel ties constrain the same translation component. Compare the
    # implied shifts before applying any, including shifts outside the limit.
    contradictory = set()
    for i, (nx, ny, shift, _) in enumerate(measurements):
        for j, (mx, my, other, _) in enumerate(measurements[:i]):
            dot = nx * mx + ny * my
            if abs(nx * my - ny * mx) <= 1e-6 and abs(shift - dot * other) > .1:
                contradictory.update((i, j))
    if contradictory:
        notes.append('Check the site survey lot ties. The printed distances contradict each other.')
    usable = []
    for i, row in enumerate(measurements):
        if i in contradictory:
            continue
        if abs(row[2]) > row[3]:
            notes.append('Check the site survey lot tie. The printed distance is too far from the fitted wall.')
        else:
            usable.append(row)
    if not usable:
        return [0, 0], list(dict.fromkeys(notes))

    nx, ny, _, _ = usable[0]
    if all(abs(nx * y - ny * x) <= 1e-6 for x, y, _, _ in usable):
        shift = sum((nx * x + ny * y) * value for x, y, value, _ in usable) / len(usable)
        delta = [nx * shift, ny * shift]
    else:
        xx = sum(x * x for x, _, _, _ in usable)
        xy = sum(x * y for x, y, _, _ in usable)
        yy = sum(y * y for _, y, _, _ in usable)
        bx = sum(x * value for x, _, value, _ in usable)
        by = sum(y * value for _, y, value, _ in usable)
        determinant = xx * yy - xy * xy
        delta = [(yy * bx - xy * by) / determinant, (xx * by - xy * bx) / determinant]
    if any(abs(x * delta[0] + y * delta[1] - value) > .1 for x, y, value, _ in usable):
        notes.append('Check the site survey lot ties. The printed distances contradict each other.')
    elif math.hypot(*delta) > max(row[3] for row in usable):
        notes.append('Check the site survey lot ties. Together they move the building too far.')
    else:
        return delta, list(dict.fromkeys(notes))
    return [0, 0], list(dict.fromkeys(notes))


def _move_projection(point, axis, sign, inner, depth, delta, setback=0):
    distance = sign * (point[axis] - inner)
    fraction = 1 if abs(distance - depth) <= setback else max(0, min(1, distance / depth))
    result = list(point)
    result[axis] += sign * delta * fraction
    return result


def _covered_porches(porch_bounds, roof_rect, edge, margin, *, inner=None, protected=(), partial=False):
    """Rank porch coverage in the drawn frame, ignoring incidental eave overlap.

    A protected porch may have been moved off the roof's outer edge by hand; it is still covered.
    """
    along, sign = 1 - edge % 2, 1 if edge >= 2 else -1
    overlaps = []
    for porch, rect in porch_bounds:
        wall = rect[edge ^ 2] if inner is None else inner
        overlap = min(rect[along + 2], roof_rect[along + 2]) - max(rect[along], roof_rect[along])
        if (overlap > 1e-6 and sign * (wall - roof_rect[edge ^ 2]) <= margin
                and (porch['id'] in protected or abs(roof_rect[edge] - rect[edge]) <= margin)):
            overlaps.append((overlap, rect[along + 2] - rect[along], porch['id']))
    overlaps.sort(key=lambda match: match[0], reverse=True)
    return [porch_id for i, (overlap, width, porch_id) in enumerate(overlaps)
            if partial or i == 0 or overlap > width / 2]


def _strip_covered(start, end, back, front, rectangles):
    """Check the union on each depth interval where roof coverage is constant."""
    if end <= start + 1e-6:
        return True
    cuts = sorted({back, front, *(d for rect in rectangles for d in rect[2:] if back < d < front)})
    for a, b in zip(cuts, cuts[1:]):
        if b - a <= 1e-6:
            continue
        depth = (a + b) / 2
        reach = start
        for left, right, inner, outer in rectangles:
            if inner <= depth <= outer and left <= reach + 1e-6:
                reach = max(reach, right)
        if reach < end - 1e-6:
            return False
    return True


def _restore_projection_depths(porches, rooms, sections, protected_porches, protected_roofs, *, source):
    key, value_key = f'{source}_depth', f'{source}_ft'
    drawn_porches = [(p, _bounds((p.get(key) or {}).get('polygon')
                               or p.get('read_geometry', {}).get('polygon') or p['polygon']))
                     for p in porches if p.get('id') and p.get('state') not in ('ghost', 'proposal')]
    for section in sections:
        saved = section.get(key)
        if not saved:
            continue
        current = section['rect']
        drawn = saved.get('rect') or section.get('read_geometry', {}).get('rect')
        delta = saved[value_key] - saved['drawn_ft']
        offsets = [-delta, -delta, delta, delta]
        edge = min(range(4), key=lambda i: abs(current[i] - drawn[i] - offsets[i])) if drawn else None
        porch_ids = saved.get('porch_ids')
        if porch_ids is None:
            # Old records either kept the first overlapping porch or omitted
            # the link altogether. Recover the full coverage when possible.
            porch_ids = (_covered_porches(drawn_porches, drawn, edge, max(.75, section.get('overhang', 0)),
                                          protected=protected_porches)
                         if edge is not None else [])
            if not porch_ids and saved.get('porch_id'):
                porch_ids = [saved['porch_id']]
        if protected_porches.intersection(porch_ids):
            saved['porch_ids'] = porch_ids
            saved.pop('porch_id', None)
            protected_roofs.add(section['id'])
            continue
        section.pop(key)
        if section['id'] in protected_roofs:
            continue
        if 'rect' in saved:
            section['rect'] = list(drawn)
        elif edge is not None:
            # Existing records only saved the depth change. Reverse it on
            # the edge where it best explains the difference from the read.
            rect = list(current)
            rect[edge] -= offsets[edge]
            section['rect'] = rect
    for porch in porches:
        saved = porch.pop(key, None)
        if not saved or porch.get('id') in protected_porches:
            continue
        polygon = saved.get('polygon') or porch.get('read_geometry', {}).get('polygon')
        if not polygon:
            continue
        columns = porch.get('columns', [])
        if 'columns' in saved:
            originals = saved['columns']
            by_id = {column['id']: column for column in originals if column.get('id')}
            for index, column in enumerate(columns):
                original = by_id.get(column.get('id'))
                if (original is None and len(columns) == len(originals) and not originals[index].get('id')
                        and (not by_id or not column.get('id'))):
                    original = originals[index]
                if original is not None:
                    column['at'] = list(original['at'])
        elif columns:
            # Older fits saved the polygon and depths but not the drawn post positions.
            original, adjusted = _bounds(polygon), _bounds(porch['polygon'])
            edge = max(range(4), key=lambda i: abs(original[i] - adjusted[i]))
            axis, sign = edge % 2, 1 if edge >= 2 else -1
            depth = saved[value_key]
            inner = adjusted[edge] - sign * depth
            for column in columns:
                column['at'] = _move_projection(column['at'], axis, sign, inner, depth,
                                                saved['drawn_ft'] - depth, max(.75, column['size']))
        porch['polygon'] = deepcopy(polygon)
        if room := rooms.get(porch.get('id')):
            room['polygon'] = deepcopy(polygon)


def clear_lot_tie_shift(building):
    """Restore the independent survey outline when a person replaces the tied pose."""
    from services.twin_plan import _point, _polygon

    body = building.get('survey_body')
    if (isinstance(body, dict) and _point(delta := body.pop('lot_tie_shift', None))
            and _polygon(body.get('outline'))):
        body['outline'] = [[x - delta[0], y - delta[1]] for x, y in body['outline']]


def apply_survey(building, evidence, pose, *, review=False):
    """Apply documented projection depths without changing the enclosed walls."""
    from services import twin_plan

    notes = []
    building['flags'] = [flag for flag in building.get('flags', []) if flag.get('source') != 'site survey']
    all_porches = twin_plan.porches(building)
    all_sections = (building.get('roof') or {}).get('sections', [])
    porch_rooms = {r['id']: r for r in building.get('rooms', []) if r.get('kind') == 'porch'}
    protected_porches = {p.get('id') for p in [*all_porches, *porch_rooms.values()] if p.get('src', {}).get('person')}
    protected_roofs = {o.get('section') for o in building.get('openings', []) if o.get('src', {}).get('person')}
    protected_roofs.update(s['id'] for s in all_sections if s.get('src', {}).get('person'))
    alias = building.get('porch')
    if alias and alias.get('src', {}).get('person'):
        protected_porches.add(alias.get('id'))
    alias_adjusted = alias and any(key in alias for key in ('survey_depth', 'photo_depth'))
    for porch in all_porches:
        if 'photo_drawn_columns' in porch and porch.get('id') not in protected_porches:
            porch['columns'] = porch.pop('photo_drawn_columns')
    for source in ('photo', 'survey'):
        _restore_projection_depths(all_porches, porch_rooms, all_sections, protected_porches, protected_roofs,
                                   source=source)
    printed_depths = {}
    notes.extend(_apply_survey_depths(building, evidence, pose, review=review, porches=all_porches,
                                     sections=all_sections, rooms=porch_rooms, printed_depths=printed_depths,
                                     protected_porches=protected_porches, protected_roofs=protected_roofs))
    notes.extend(_apply_photo_projections(building, all_porches, all_sections, porch_rooms,
                                          protected_porches, protected_roofs, printed_depths))
    if alias and alias.get('id') not in protected_porches:
        porch = next((p for p in all_porches if p.get('id') == alias.get('id')), None)
        if porch is not None and porch is not alias and (alias_adjusted or any(
                key in porch for key in ('survey_depth', 'photo_depth', 'photo_measure'))):
            alias.update(polygon=porch['polygon'], columns=porch.get('columns', []))
            for key in ('survey_depth', 'photo_depth'):
                if key in porch:
                    alias[key] = porch[key]
                else:
                    alias.pop(key, None)
    return notes


def _resize_projection(porch, rect, edge, inner, depth, projection, matches, roofs, covers, coverage,
                       edited, protected_porches, protected_roofs, rooms, source, note, flag):
    axis, along, sign = edge % 2, 1 - edge % 2, 1 if edge >= 2 else -1
    delta = projection - depth
    key, value_key = f'{source}_depth', f'{source}_ft'
    provenance = {'drawn_ft': depth, value_key: projection}

    def reach(section):
        return sign * (section['rect'][edge] - inner) + section.get('overhang', 0)

    def flag_strip(section):
        covered = max(depth, reach(section))
        strip = projection - covered
        if strip <= 1e-6:
            return
        start = max(rect[along], section['rect'][along])
        end = min(rect[along + 2], section['rect'][along + 2])
        rectangles = []
        for other, _ in covers:
            if other is section:
                continue
            eave = other.get('overhang', 0)
            rectangles.append((other['rect'][along] - eave, other['rect'][along + 2] + eave,
                               sign * (other['rect'][edge ^ 2] - inner) - eave, reach(other)))
        if not _strip_covered(start, end, covered, projection, sorted(rectangles)):
            name = porch.get('name') or porch['id']
            flag(f'Check the uncovered {strip:g} ft strip of {name} beyond the shared roof {section["id"]}.')

    held = []
    has_link = False
    for section, cover in roofs:
        linked = coverage[section['id']]
        partial = _covered_porches(matches, cover, edge, max(.75, section.get('overhang', 0)),
                                   inner=inner, protected=protected_porches, partial=True)
        if porch['id'] not in linked:
            if porch['id'] in partial:
                held.append(section)
            continue
        has_link = True
        shared_with = partial if source == 'photo' else linked
        if (section['id'] in protected_roofs or protected_porches.intersection(shared_with)
                or (source == 'photo' and section.get('survey_depth'))):
            held.append(section)
            continue
        position = cover[edge] + sign * delta
        if section['id'] in edited or sign * (position - section['rect'][edge ^ 2]) <= 1e-6:
            held.append(section)
            continue
        drawn_rect = list(section['rect'])
        section.setdefault('read_geometry', {'rect': drawn_rect})
        section['rect'] = drawn_rect[:]
        section['rect'][edge] = position
        section[key] = {**provenance, 'rect': drawn_rect, 'porch_ids': list(dict.fromkeys([*linked, *shared_with]))}
        edited.add(section['id'])
    if not has_link:
        # A roof may start well behind the wall and cover the porch incidentally.
        held.extend(section for section, cover in covers
                    if section not in held and sign * (inner - cover[edge ^ 2]) > max(.75, section.get('overhang', 0))
                    and reach(section) > .5
                    and min(cover[along + 2], rect[along + 2]) > max(cover[along], rect[along]))
    if delta > 0:
        for section in held:
            flag_strip(section)

    polygon = porch['polygon']
    porch.setdefault('read_geometry', {'polygon': polygon})
    porch['polygon'] = [_move_projection(p, axis, sign, inner, depth, delta) for p in polygon]
    if room := rooms.get(porch['id']):
        room['polygon'] = deepcopy(porch['polygon'])
    originals = []
    for column in porch.get('columns', []):
        original = {'at': list(column['at'])}
        if column.get('id'):
            original['id'] = column['id']
        originals.append(original)
        column['at'] = _move_projection(column['at'], axis, sign, inner, depth, delta, max(.75, column['size']))
    porch[key] = {**provenance, 'note': note, 'polygon': polygon, 'columns': originals}


def _apply_photo_projections(building, porches, sections, rooms, protected_porches, protected_roofs, printed_depths):
    from services import twin_porch_photos
    from services.twin_model import _centroid

    notes = []
    building['flags'] = [f for f in building['flags'] if f.get('source') != 'porch photos']
    if not any(p.get('photo_measure') for p in porches):
        return notes
    level = ground_level(building)
    visible = [p for p in porches if p.get('id') and p.get('state') not in ('ghost', 'proposal')]
    bounds = [(p, _bounds((p.get('survey_depth') or {}).get('polygon')
                          or p.get('read_geometry', {}).get('polygon') or p['polygon'])) for p in visible]
    covers = [(r, list(r['rect'])) for r in sections if r.get('state') not in ('ghost', 'proposal')]
    edited = set()
    for porch, drawn in bounds:
        measurement = porch.get('photo_measure')
        if not measurement or measurement.get('version') != twin_porch_photos.PORCH_CONTRACT:
            continue

        porch_flag = None

        def flag(text):
            nonlocal porch_flag
            notes.append(text)
            if porch_flag is None:
                porch_flag = {'text': text, 'at': _centroid(porch['polygon']),
                              'level': porch.get('level', level['id']), 'source': 'porch photos',
                              'piece': porch['id']}
                building['flags'].append(porch_flag)
            else:
                porch_flag['text'] += ' ' + text

        for note in measurement['flags']:
            flag(note)
        measured = measurement.get('depth')
        if porch['id'] in protected_porches:
            if measured or any('posts' in row for row in measurement['rows']):
                flag('Kept the porch depth and posts because a person edited this porch.')
            continue
        if measured:
            feet, error = measured['feet'], measured['error']
            edge, depth = measured['edge'], measured['drawn']
            sign = 1 if edge >= 2 else -1
            inner = drawn[edge] - sign * depth
            ids = ', '.join(measured['photos'])
            comparison = f'Photos {ids} measure {feet:g} ft (±{error:.2f} ft). Drawings show {depth:g} ft.'
            if printed := printed_depths.get(porch['id']):
                if any(abs(feet - value) > error for value in printed):
                    labels = ' or '.join(f'{value:g} ft' for value in sorted(printed))
                    flag(f'{comparison} The site survey prints {labels}. Kept the survey review outcome.')
            elif feet < depth / 2 or feet > 2 * depth:
                if abs(feet - depth) > error:
                    flag(f'{comparison} Kept the drawing because the photo depth is outside the accepted range.')
            elif abs(feet - depth) > error:
                floor = porch.get('floor', level['elevation'])
                lower_covers = [(r, rect) for r, rect in covers
                                if r.get('plate', floor + 8) <= floor + level['ceiling'] + 3
                                and sign * (rect[edge] - inner) > .5]
                matches = [(p, rect) for p, rect in bounds
                           if p.get('level', level['id']) == porch.get('level', level['id'])
                           and abs(rect[edge ^ 2] - inner) <= .35]
                roofs = [(r, (r.get('survey_depth') or r.get('photo_depth') or {}).get('rect', rect))
                         for r, rect in lower_covers]
                # A roof can cover an edited porch around a corner or off the
                # same wall line. Any substantial plan overlap protects it.
                held_roofs = protected_roofs | {r['id'] for r, rect in roofs if any(
                    p['id'] in protected_porches and p.get('level', level['id']) == porch.get('level', level['id'])
                    and all(min(rect[i + 2], box[i + 2]) - max(rect[i], box[i]) > .01 for i in (0, 1))
                    for p, box in bounds)}
                coverage = {r['id']: _covered_porches(matches, rect, edge, max(.75, r.get('overhang', 0)),
                                                     inner=inner, protected=protected_porches)
                            for r, rect in roofs}
                _resize_projection(porch, drawn, edge, inner, depth, feet, matches, roofs, lower_covers,
                                   coverage, edited, protected_porches, held_roofs, rooms, 'photo',
                                   comparison, flag)
                flag(comparison)
        before = deepcopy(porch.get('columns', []))
        if twin_porch_photos.apply_rows(porch, measurement):
            porch['photo_drawn_columns'] = before
        elif any('posts' in row for row in measurement['rows']):
            flag('Kept drawn posts because the photo rows do not fit the porch.')
    return notes


def _apply_survey_depths(building, evidence, pose, *, review, porches, sections, rooms, printed_depths,
                         protected_porches, protected_roofs):
    from services import twin_model

    notes = []
    if not evidence:
        building.pop('survey_body', None)
        return notes
    level = ground_level(building)
    drawn = level.get('outline') or []
    body = evidence.get('body_outline')
    local_axis = twin_register.survey_axis(drawn)
    if body:
        axis = evidence['axis']
        building['survey_body'] = {'outline': body, 'axis': axis if axis is not None else pose['rotation']}
        if 'lot_tie_shift' in evidence:
            building['survey_body']['lot_tie_shift'] = evidence['lot_tie_shift']
        if axis is None:
            building['survey_body']['axis_period'] = 360
        elif local_axis is not None:
            building['survey_body']['local_axis'] = local_axis
    else:
        building.pop('survey_body', None)
    if not drawn:
        return notes

    def flag(text, at, **fields):
        building['flags'].append({'text': text, 'at': at, 'level': level['id'], 'source': 'site survey', **fields})
        notes.append(text)

    extent = _bounds(drawn)
    centre = twin_model._centroid(drawn)
    for message in evidence.get('placement_review', []):
        flag(message, centre)
    if message := evidence.get('projection_review'):
        flag(message, centre)
    if dimensions := evidence.get('dimensions'):
        dimension_axis = evidence.get('dimension_axis')
        drawing_axis = local_axis or 0
        measured = _bounds([twin_register.to_local({'rotation': drawing_axis}, p) for p in drawn])
        sizes = [measured[2] - measured[0], measured[3] - measured[1]]
        names = ('width', 'depth')
        printed_sizes = [dimensions.get(name + '_ft') for name in names]
        if dimension_axis is not None:
            quarter_turns = round((dimension_axis - pose['rotation'] - drawing_axis) / 90)
            if quarter_turns % 2:
                sizes.reverse()
        else:
            # Keep the labels together. Prefer fewer discrepancies, then a smaller total error.
            def mismatch(pair):
                errors = [abs(printed - size) for printed, size in zip(printed_sizes, pair) if printed is not None]
                return sum(error > .5 for error in errors), sum(errors)

            sizes = min((sizes, sizes[::-1]), key=mismatch)
        for name, printed, dimension in zip(names, printed_sizes, sizes):
            if printed is not None and abs(printed - dimension) > .5:
                flag(f'Site survey body {name}: {printed:g} ft. Drawn outline: {dimension:g} ft. Check the footprint.',
                     centre)
    if not body:
        return notes

    body_bounds = _bounds([twin_register.to_local(pose, p) for p in body])
    outer = [twin_register.to_local(pose, p) for p in evidence.get('outline', [])]
    outer_bounds = _bounds(outer) if outer else body_bounds
    porches = [p for p in porches if p.get('id')
               and p.get('state') not in ('ghost', 'proposal') and p.get('level', level['id']) == level['id']]
    sections = [s for s in sections if s.get('state') not in ('ghost', 'proposal')
                and s.get('plate', 0) <= level['elevation'] + level['ceiling'] + 3]
    porch_bounds = [(p, _bounds(p['polygon'])) for p in porches]
    covers = [(s, list(s['rect'])) for s in sections]

    front_porch = [_frontages(porch_bounds, edge, extent) for edge in range(4)]
    rows = evidence.get('projections', [])
    candidates = _printed_porch_matches(evidence, pose, body_bounds, front_porch)
    names = {p['id']: p.get('name') or p['id'] for p in porches}
    values_by_porch = {}
    for row, matches in zip(rows, candidates, strict=True):
        printed = row['feet']
        for _, pid in matches:
            printed_depths.setdefault(pid, set()).add(printed)
        if len(matches) != 1:
            candidates_text = ', '.join(names[pid] for pid in sorted({pid for _, pid in matches}))
            detail = f'Possible porches are {candidates_text}.' if candidates_text else 'No drawn porch matched.'
            flag(f'Check the {printed:g} ft site survey projection. {detail}', centre)
            continue
        match, = matches
        values_by_porch.setdefault(match, set()).add(printed)

    edited = set()
    for edge, label in enumerate(('left', 'front', 'right', 'rear')):
        axis = edge % 2
        along = 1 - axis
        sign = 1 if edge >= 2 else -1
        inner = extent[edge]
        survey_edge = body_bounds[edge]
        projection = sign * (outer_bounds[edge] - survey_edge)
        scale_uncertainty = evidence['scale_uncertainty']

        def traced(rect):
            return _projection_depth(outer, axis, sign, survey_edge, rect[along] + .25, rect[along + 2] - .25)

        def review_trace(piece, rect, drawn_ft, values=()):
            depth = traced(rect)
            if outer and abs(depth - drawn_ft) > max(.5, depth * scale_uncertainty):
                printed_text = (' Site survey prints ' + ' or '.join(f'{ft:g} ft' for ft in sorted(values)) + '.'
                                if values else '')
                at = [0, 0]
                at[axis], at[along] = inner, (rect[along] + rect[along + 2]) / 2
                flag(f'Site survey traced projection: {depth:g} ft. Drawings show {drawn_ft:g} ft.'
                     f'{printed_text} Check the {label} side.', at, piece=piece['id'])

        matches = front_porch[edge]
        roofs = _frontages(covers, edge, extent)
        if projection > max(.5, projection * scale_uncertainty) and not any(
                (depth := traced(rect)) > max(.5, depth * scale_uncertainty) for _, rect in matches + roofs):
            at = twin_model._centroid(drawn)
            at[axis] = inner
            flag(f'Site survey shows a {projection:g} ft projection on the {label} side with no drawn porch or overhang.', at)

        coverage = {section['id']: _covered_porches(matches, cover, edge, max(.75, section.get('overhang', 0)),
                                                   inner=inner, protected=protected_porches)
                    for section, cover in roofs}
        for section, _ in roofs:
            # A roof still carrying a survey depth was kept for an edited porch. Its porches are already known.
            linked = (section.get('survey_depth') or {}).get('porch_ids', ())
            covered_ids = coverage[section['id']]
            covered_ids += [p['id'] for p, _ in matches if p['id'] in linked and p['id'] not in covered_ids]

        for porch, rect in matches:
            depth = sign * (rect[edge] - inner)
            values = []
            for value in sorted(values_by_porch.get((edge, porch['id']), ())):
                # 7.42 and 7'-5" are the same print.
                if not values or value - values[-1] > .01:
                    values.append(value)
            review_trace(porch, rect, depth, values)
            at = twin_model._centroid(porch['polygon'])
            if len(values) != 1:
                if values:
                    printed_text = ' and '.join(f'{ft:g} ft' for ft in values)
                    flag(f'Site survey depths disagree for {names[porch["id"]]}: {printed_text}. '
                         f'Kept {depth:g} ft.', at, piece=porch['id'])
                continue
            printed, = values
            if printed < depth / 2 or printed > 2 * depth:
                flag(f'Check the {printed:g} ft site survey projection for {names[porch["id"]]}. '
                     f'The drawn porch is {depth:g} ft deep.', at, piece=porch['id'])
                continue
            delta = printed - depth
            if abs(delta) <= .25 or porch['id'] in protected_porches or porch['id'] in edited:
                continue
            if review:
                flag(f'Check the {printed:g} ft site survey projection for {names[porch["id"]]}. Kept {depth:g} ft because the '
                     f"drawings and the plot plan disagree about the building's shape.", at, piece=porch['id'])
                continue
            note = f'Site survey prints {printed:g} ft for the porch depth. Drawings show {depth:g} ft.'
            _resize_projection(porch, rect, edge, inner, depth, printed, matches, roofs, covers, coverage, edited,
                               protected_porches, protected_roofs, rooms, 'survey', note,
                               lambda text: flag(text, at, piece=porch['id']))
            notes.append(note)
            edited.add(porch['id'])
        for section, rect in roofs:
            if (coverage[section['id']] or section['id'] in edited
                    or sign * (rect[edge ^ 2] - inner) > .75
                    or (depth := traced(rect)) <= max(.5, depth * scale_uncertainty)):
                continue
            review_trace(section, rect, sign * (rect[edge] - inner))
    for porch in porches:
        if saved := porch.get('survey_depth'):
            building['flags'].append({'text': saved['note'], 'at': twin_model._centroid(porch['polygon']),
                                      'level': level['id'], 'source': 'site survey', 'piece': porch['id']})
    return notes


def full_footprint_errors(outline, porches, outer, poses):
    """Score the symmetric difference in feet of area per foot of perimeter."""
    traced = Polygon(outer)
    drawn = Polygon(outline)
    if not traced.is_valid or not drawn.is_valid:
        return [0.0] * len(poses)
    pieces = [Polygon(p['polygon']) for p in porches]
    full = unary_union([drawn, *(piece for piece in pieces if piece.is_valid)])
    errors = []
    for pose in poses:
        local = Polygon([twin_register.to_local(pose, p) for p in outer])
        errors.append(local.symmetric_difference(full).area / ((local.length + full.length) / 2))
    return errors


def _trim_porch_in_notch(footprint, body, porches, pose):
    """Remove a substantially traced porch where it fills a drawn recess."""
    drawn = Polygon(body)
    original = traced = Polygon([twin_register.to_local(pose, p) for p in footprint])
    if not drawn.is_valid or not traced.is_valid:
        return footprint
    bounds = box(*drawn.bounds)
    for porch in porches:
        shape = Polygon(porch['polygon'])
        if not shape.is_valid or not bounds.covers(shape) or drawn.distance(shape) > .25:
            continue
        outside = shape.difference(drawn)
        if outside.area < 4 or traced.intersection(outside).area < .8 * outside.area:
            continue
        # Allow for roughly a foot of trace error and the shift of the rough
        # fit. Keep the drawn wall as the inside boundary of the cut.
        cut = outside.buffer(2, join_style='mitre').difference(drawn)
        trimmed = traced.difference(cut)
        if trimmed.geom_type != 'Polygon' or trimmed.is_empty or trimmed.interiors:
            continue
        try:
            ring = check_footprint(clean_outline(list(trimmed.exterior.coords)[:-1]))
        except ValueError:
            continue
        traced = Polygon(ring)
    if traced is original:
        return footprint
    return [twin_register.to_world(pose, p) for p in list(traced.exterior.coords)[:-1]]


def enclosed_plot_outline(footprint, body, porches, move, *, survey_axis=0):
    """Trim a projection only when a drawn porch identifies the extra side."""
    from services import twin_model

    if len(body) < 3 or not porches:
        return footprint
    local_axis = twin_register.survey_axis(body)
    if local_axis is None or abs(math.remainder(move['angle'] + local_axis - survey_axis, 90)) > 1e-6:
        return footprint
    if not twin_register.has_survey_axes(footprint, survey_axis):
        return footprint
    pose = dict(position=move['offset'], rotation=move['angle'])
    trimmed = _trim_porch_in_notch(footprint, body, porches, pose)
    if trimmed != footprint:
        return trimmed
    original = footprint
    survey_frame = dict(position=[0, 0], rotation=survey_axis)
    footprint = [twin_register.to_local(survey_frame, p) for p in footprint]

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
