"""Roof areas and hosted cross gables, adapted to the section renderer."""

from copy import deepcopy
import math

from services import twin_blocks, twin_joints, twin_roof_issues
from services.twin_model_supports import is_supported, carry_fields, wall_axis


_EPS = 1e-8
_SIDES = ('y0', 'x1', 'y1', 'x0')

DORMER_LOST = 'This dormer lost its roof; place it again.'
DORMER_SPLIT = 'Your dormer edit could not be kept because its roof is now separate roofs.'
DORMER_LOSS_TEXTS = (DORMER_LOST, DORMER_SPLIT)


def is_dormer_loss(flag, dormer_id):
    return flag.get('piece') == dormer_id and flag.get('text') in DORMER_LOSS_TEXTS


def dormer_loss(building, dormer_id):
    """A loss keeps its reason even if its warning was acknowledged."""
    return next((flag for name in ('checked_flags', 'flags') for flag in building.get(name, [])
                 if is_dormer_loss(flag, dormer_id)), None)


def clear_dormer_loss(building, dormer_id):
    for name in ('flags', 'checked_flags'):
        if name in building:
            building[name] = [flag for flag in building[name] if not is_dormer_loss(flag, dormer_id)]


def walled_gable_end_choices(section, building):
    """Same rectangular rake/open-porch contract as roof_box_contract.js."""
    eps = 1e-5  # Same plan-space tolerance as porch_beams.js.
    if section.get('roof_frame'):
        frame = section['roof_frame']
        c, s = math.cos(-frame['angle']), math.sin(-frame['angle'])
        ox, oy = frame['origin']
        def point(p):
            x, y = p[0]-ox, p[1]-oy
            return [ox+c*x-s*y, oy+s*x+c*y]
        def piece(p):
            return {**p, **({'polygon': [point(v) for v in p['polygon']]} if p.get('polygon') else {})}
        local = {**building, 'joints': [{**j, 'at': point(j['at'])} for j in building.get('joints', [])],
                 'porch': piece(building['porch']) if building.get('porch') else None,
                 'rooms': [piece(p) for p in building.get('rooms', [])],
                 'walls': [{**w, **({key: point(w[key]) for key in ('from', 'to')} if 'from' in w else {})} for w in building.get('walls', [])]}
        for key in ('porches', 'porches_detail'):
            if key in building:
                local[key] = None if building[key] is None else [piece(p) for p in building[key]]
        return walled_gable_end_choices({**section, 'roof_frame': None}, local)
    if is_supported(section) or 'rect' not in section:
        return {}
    kind = section.get('kind')
    if kind == 'shed':
        sides = ('y0', 'y1') if section.get('low_side', 'y0')[0] == 'x' else ('x0', 'x1')
    elif kind in ('gable', 'hip'):
        ridge = section.get('ridge', 'x')
        sides = [side for side in (ridge+'0', ridge+'1') if section.get('ends', {}).get(side, kind) in ('gable', 'clip')]
    else:
        return {}
    porches = list(building.get('porches') if building.get('porches') is not None else building.get('porches_detail') or [])
    alias = building.get('porch')
    if alias and not any(p.get('id') == alias.get('id') if p.get('id') and alias.get('id')
                         else p.get('polygon') == alias.get('polygon') for p in porches):
        porches.insert(0, alias)
    for room in building.get('rooms', []):
        if room.get('kind') == 'porch' and not any(p.get('id') == room.get('id') for p in porches):
            porches.append(room)
    choices = {}
    for side in sides:
        axis = 0 if side[0] == 'x' else 1
        other = 1-axis
        edge = section['rect'][axis + (2 if side[1] == '1' else 0)]
        open_side = False
        for porch in porches:
            if porch.get('state') in ('ghost', 'proposal') or not porch.get('polygon'):
                continue
            owner = next((r for r in building.get('rooms', []) if r.get('id') == porch.get('id') and r.get('kind') == 'porch'), porch)
            level = owner.get('level') or porch.get('level') or next(iter(building.get('levels', [])), {}).get('id')
            lv = next((l for l in building.get('levels', []) if l.get('id') == level), {})
            if owner.get('state') in ('ghost', 'proposal') or section.get('state') in ('ghost', 'proposal'):
                continue
            if section['plate'] <= lv.get('elevation', 0)+.5:
                continue
            if section.get('level'):
                if section['level'] != level:
                    continue
            elif lv and ('ceiling' not in lv or not lv.get('elevation', 0)+.5 < section['plate'] <= lv.get('elevation', 0)+lv['ceiling']+2):
                continue
            for a, c in _segments(porch['polygon']):
                if abs(a[axis]-c[axis]) > eps or abs(a[axis]-edge) > 1+eps:
                    continue
                lo = max(min(a[other], c[other]), section['rect'][other])
                hi = min(max(a[other], c[other]), section['rect'][other+2])
                spans = [(lo, hi)] if hi > lo+eps else []
                for wall in building.get('walls', []):
                    if wall.get('state') in ('ghost', 'proposal') or wall.get('level') != level or wall.get('kind') in ('porch', 'separator'):
                        continue
                    p, q = wall.get('from'), wall.get('to')
                    if p is None or q is None:
                        joints = {j['id']:j['at'] for j in building.get('joints', [])}
                        p, q = [joints[j] for j in wall['joints']]
                    if abs(p[axis]-q[axis]) > eps or abs(p[axis]-a[axis]) > (wall.get('thickness', .5)/2+.05):
                        continue
                    start, end = sorted((p[other],q[other]))
                    spans = [(l,h) for low,high in spans for l,h in ((low,min(high,start)),(max(low,end),high)) if h>l+eps]
                if spans:
                    open_side = True
        choices[side] = ['open', *(['closed'] if open_side else []), *([] if kind == 'shed' else ['pent'])]
    return choices


def gable_end_edit(section, building, value):
    if not isinstance(value, dict) or not value:
        raise ValueError('Gable ends must name a rake side and Open, Closed or Closed with roof across.')
    choices = walled_gable_end_choices(section, building)
    if any(side not in choices or style not in choices[side] for side, style in value.items()):
        raise ValueError('Closed needs an open porch rake side; a roof across needs a walled gable or clipped end.')
    result = {**section.get('gable_ends', {}), **value}
    return {side: style for side, style in result.items() if style != 'open' and style in choices.get(side, [])}


def _segments(area):
    return list(zip(area, area[1:] + area[:1]))


def _edge(a, b):
    axis = 0 if abs(a[0] - b[0]) <= _EPS else 1
    return axis, a[axis], min(a[1 - axis], b[1 - axis]), max(a[1 - axis], b[1 - axis])


def _metadata(piece, excluded):
    return {key: deepcopy(value) for key, value in piece.items() if key not in excluded}


def valley_extended(piece, rect):
    """An end derived from the wing remains movable while its rectangle is unchanged."""
    derived = piece.get('valley_rect')
    return (bool(piece.get('block')) and isinstance(derived, (list, tuple)) and len(derived) == 4
            and all(isinstance(b, (int, float)) and abs(a - b) <= 1e-6 for a, b in zip(rect, derived)))


def valley_edges(section):
    """Indices of solved valley ends on a section with an intact mark."""
    rect = section['rect']
    if not valley_extended(section, rect):
        return ()
    along = int(section.get('ridge') == 'y')
    ends = (along, along + 2)
    recorded = section.get('valley_edges')
    if isinstance(recorded, (list, tuple)):
        return tuple(i for i in ends if i in recorded)
    block = section['block']
    return tuple(i for i in ends if (rect[i] - block[i]) * (-1 if i == along else 1) > _EPS)


def ownership_rect(section):
    return section['block'] if valley_extended(section, section['rect']) else section['rect']


def choice_block(section):
    block = section.get('block')
    rect = ownership_rect(section)
    if (block and not section.get('dormer_of')
            and ('valley_rect' not in section or valley_extended(section, section['rect']))
            and max(abs(a - b) for a, b in zip(rect, block)) <= 1):
        return block
    return None


def from_section(section: dict) -> dict:
    """Convert a rectangular section without changing its drawn roof planes."""
    # gambrel remains section metadata in both directions, as do material and
    # support choices; the edge pitches describe only the upper slopes.
    roof = _metadata(section, {'rect', 'ends', 'pitches', 'low_side', 'dormer_of', 'plane_edges',
                               'gutters', 'downspouts'})
    if 'plane_edges' in section and 'plane_materials' in roof:
        # A section becomes a canonical rectangle, whose edge order may differ
        # from the authored area's (and whose other sections have other edges).
        refs = roof['plane_materials']
        roof['plane_materials'] = {str(i): deepcopy(refs[str(section['plane_edges'][side])])
                                  for i, side in enumerate(_SIDES)
                                  if str(section['plane_edges'].get(side)) in refs}
        if not roof['plane_materials']:
            roof.pop('plane_materials')
    x0, y0, x1, y1 = section['rect']
    roof['area'] = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    kind = section['kind']
    ridge = section.get('ridge', 'x')
    ends = (ridge + '0', ridge + '1')
    pitches = section.get('pitches') or {}
    roof['edges'] = []
    for index, side in enumerate(_SIDES):
        setting = 'sloped'
        if kind == 'shed':
            setting = 'sloped' if side == section['low_side'] else 'gable'
        elif kind in ('gable', 'hip') and side in ends:
            setting = section.get('ends', {}).get(side, kind)
            if setting == 'hip':
                setting = 'sloped'
        roof['edges'].append({'setting': setting,
                              'pitch': 0 if kind == 'flat' else pitches.get(side, section['pitch'])})
        authored = section.get('edges', [])
        if isinstance(authored, list) and index < len(authored) and isinstance(authored[index], dict):
            roof['edges'][-1].update(_metadata(authored[index], {'gutters', 'downspouts', 'setting', 'pitch'}))
        if section.get('gutters', {}).get(side) is True:
            roof['edges'][-1]['gutter'] = True
        if side in section.get('downspouts', {}):
            roof['edges'][-1]['downspouts'] = deepcopy(section['downspouts'][side])
    closed = {str(i): 'closed' for i in range(4) if section.get('ends', {}).get(str(i)) == 'closed'}
    if closed: roof['ends'] = closed
    return roof


def _rectangles(area):
    if len(area) < 4 or any(
            (abs(a[0] - b[0]) > _EPS and abs(a[1] - b[1]) > _EPS)
            or math.dist(a, b) <= _EPS for a, b in _segments(area)):
        raise ValueError('Roof areas must have square corners.')
    xs = sorted({p[0] for p in area})
    ys = sorted({p[1] for p in area})
    cells = {(i, j) for i in range(len(xs) - 1) for j in range(len(ys) - 1)
             if twin_blocks._inside(area, (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2)}
    seeds = twin_blocks._partition(cells, xs, ys)
    pending = [(xs.index(r[0]), ys.index(r[1]), xs.index(r[2]), ys.index(r[3])) for r in seeds]
    seen, maximal = set(), set()
    while pending:
        rect = pending.pop()
        if rect in seen:
            continue
        seen.add(rect)
        i0, j0, i1, j1 = rect
        extensions = []
        for candidate in ((i0 - 1, j0, i1, j1), (i0, j0 - 1, i1, j1),
                          (i0, j0, i1 + 1, j1), (i0, j0, i1, j1 + 1)):
            a, b, c, d = candidate
            if (0 <= a < c < len(xs) and 0 <= b < d < len(ys)
                    and all((i, j) in cells for i in range(a, c) for j in range(b, d))):
                extensions.append(candidate)
        if extensions:
            pending.extend(extensions)
        else:
            maximal.add(rect)
    return [[xs[a], ys[b], xs[c], ys[d]] for a, b, c, d in sorted(maximal)]


def _rectangle_edge_indices(roof, rect):
    """Map each section side to its authored area edge, or None for an interior side."""
    x0, y0, x1, y1 = rect
    points = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    result = {}
    for side, (a, b) in zip(_SIDES, _segments(points)):
        axis, line, start, end = _edge(a, b)
        candidates = []
        for i, (p, q) in enumerate(_segments(roof['area'])):
            other, value, lo, hi = _edge(p, q)
            overlap = min(end, hi) - max(start, lo)
            if axis == other and abs(value - line) <= _EPS and overlap > _EPS:
                candidates.append((overlap, -i))
        # Extended rectangles normally meet a boundary on all four sides.
        result[side] = -max(candidates)[1] if candidates else None
    return result


def _rectangle_edges(roof, rect):
    return {side: roof['edges'][index] if index is not None else {
        'setting': 'sloped', 'pitch': roof.get('pitch', 8)}
        for side, index in _rectangle_edge_indices(roof, rect).items()}


def _section(roof, rect, edges):
    section = _metadata(roof, {'area', 'edges', 'kind', 'pitch', 'ridge'})
    section.update(rect=list(rect), roof=roof['id'])
    sloped = {side: e.get('pitch', roof.get('pitch', 8)) for side, e in edges.items()
              if e['setting'] != 'gable'}
    gables = [side for side, e in edges.items() if e['setting'] in ('gable', 'clip', 'clipped')]
    ridge = (gables[0][0] if gables else roof.get('ridge')) or (
        'x' if rect[2] - rect[0] >= rect[3] - rect[1] else 'y')
    if len(sloped) == 4 and all(abs(p) <= _EPS for p in sloped.values()):
        section.update(kind='flat', pitch=0)
        return section
    if len(sloped) == 1:
        side, pitch = next(iter(sloped.items()))
        section.update(kind='shed', low_side=side, pitch=pitch)
        return section
    kind = 'gable' if gables else 'hip'
    across = ('y0', 'y1') if ridge == 'x' else ('x0', 'x1')
    # Schema 2 can label the same mixed-end planes either hip or gable.
    # Retain that source label only while it still describes these planes.
    if roof.get('kind') in ('gable', 'hip') and all(edges[s]['setting'] == 'sloped' for s in across):
        kind = roof['kind']
    section.update(kind=kind, ridge=ridge,
                   pitch=roof.get('pitch', next(iter(sloped.values()), 8)))
    section['ends'] = {side: ('hip' if edges[side]['setting'] == 'sloped' else
                              'clip' if edges[side]['setting'] in ('clip', 'clipped') else 'gable')
                       for side in (ridge + '0', ridge + '1')}
    if sloped and (len(set(sloped.values())) > 1 or any(p != section['pitch'] for p in sloped.values())):
        section['pitches'] = sloped
    elif sloped:
        section['pitch'] = next(iter(sloped.values()))
    return section


def eave_edge_indices(roof: dict) -> set[int]:
    """Authored indices of the actual horizontal eaves, matching gutters.js.

    Resolve through the same partition and plane_edges as the flat view; a
    sloped label alone does not make a shed's high side an eave.
    """
    result = set()
    for section in to_sections(roof):
        for side, index in section['plane_edges'].items():
            if index is None or roof['edges'][index]['setting'] != 'sloped':
                continue
            kind = section['kind']
            if (kind == 'flat' or kind == 'shed' and section['low_side'] == side
                    or kind in ('hip', 'gable') and (side[0] != section['ridge']
                        or section.get('ends', {}).get(side, kind) == 'hip')):
                result.add(index)
    return result


def to_sections(roof: dict) -> list[dict]:
    """Extend partition rectangles to the boundary, inheriting edge settings."""
    rectangles = _rectangles(roof['area'])
    sections = []
    for i, rect in enumerate(rectangles):
        edges = _rectangle_edges(roof, rect)
        section = _section(roof, rect, edges)
        # Keep opt-in edge data without adding fields to legacy flat sections.
        known = {'setting', 'pitch', 'wall', 'wall_offset', 'gutter', 'downspouts', 'gutter_ack'}
        if any(set(e) - known for e in edges.values()):
            section['edges'] = [deepcopy(edges[side]) for side in _SIDES]
        section['plane_edges'] = _rectangle_edge_indices(roof, rect)
        carry_fields(roof, section, overwrite=True)
        if 'edges' in section:
            corners = [[rect[0], rect[1]], [rect[2], rect[1]], [rect[2], rect[3]], [rect[0], rect[3]]]
            for index, side in enumerate(_SIDES):
                origin = section['plane_edges'][side]
                if origin is None:
                    continue
                axis = _edge(*_segments(roof['area'])[origin])[0]
                for key, coordinate in (('wall_offset', axis), ('wall_along_offset', 1-axis)):
                    value = section['edges'][index].get(key)
                    if type(value) in (int, float):
                        section['edges'][index][key] = value + corners[index][coordinate] - roof['area'][origin][coordinate]
        for field, key in (('gutters', 'gutter'), ('downspouts', 'downspouts')):
            values = {side: deepcopy(roof['edges'][index][key])
                      for side, index in section['plane_edges'].items()
                      if index is not None and key in roof['edges'][index]
                      and (roof['edges'][index][key] is True if key == 'gutter'
                           else isinstance(roof['edges'][index][key], list))}
            if values:
                section[field] = values
        section['id'] = roof['id'] if len(rectangles) == 1 else f"{roof['id']}~{i + 1}"
        sections.append(section)
    return sections


def _wall_lines(walls, joints):
    points = {j['id']: j['at'] for j in joints} if isinstance(joints, list) else joints
    result = []
    for wall in walls:
        ids = wall.get('joints', [])
        if len(ids) == 2 and all(j in points for j in ids):
            result.append(dict(wall, **{'from': points[ids[0]], 'to': points[ids[1]]}))
    return result


def attach_edges(roof: dict, walls: list, joints) -> dict:
    """Record wall references and signed offsets, leaving migrated areas fixed."""
    roof = deepcopy(roof)
    roof['edges'] = [deepcopy(edge) for edge in roof['edges']]
    lines = _wall_lines(walls, joints)
    if is_supported(roof):
        host = roof.get('host')
        roof.pop('host', None)
        candidates = []
        for i, (a, b) in enumerate(_segments(roof['area'])):
            axis, line, start, end = _edge(a, b)
            for wall in lines:
                if wall.get('level') != roof.get('level') or wall_axis(wall['from'], wall['to']) != axis:
                    continue
                named = ((isinstance(host, dict) and host.get('wall') == wall['id'] and host.get('edge') == i)
                         or roof['edges'][i].get('wall') == wall['id'])
                overlap = twin_joints._overlap(start, end, wall['from'][1-axis], wall['to'][1-axis])
                distance = abs(wall['from'][axis] - line)
                if named or (wall.get('exterior') and wall.get('state') != 'ghost'
                             and overlap > _EPS
                             and distance <= roof.get('overhang', 1) + .5 + _EPS):
                    candidates.append((not named, distance, -overlap, i, wall['id'], axis, line, wall))
        if candidates:
            _, _, _, i, _, axis, line, wall = min(candidates, key=lambda c: c[:5])
            roof['host'] = {'wall': wall['id'], 'edge': i}
            roof['edges'][i].update(wall=wall['id'], wall_offset=line-wall['from'][axis],
                                   wall_along_offset=roof['area'][i][1-axis]-wall['from'][1-axis])
        return roof
    # The caller has resolved the bearing level (R10). This API has no level
    # elevations; neutral heights let _bearing apply its plan-line, storey,
    # exterior and settled-wall filters without inventing floor elevations.
    floor = roof['plate'] - 1
    building = {'levels': [{'id': lid, 'elevation': floor} for lid in {w['level'] for w in lines}],
                'walls': [dict(w, height=1) for w in lines]}
    for edge, (a, b) in zip(roof['edges'], _segments(roof['area'])):
        axis, line, start, end = _edge(a, b)
        candidates = [w for w in twin_joints._bearing(building, roof, (axis, line, start, end))
                      if abs(w['from'][axis] - line) <= roof['overhang'] + .5 + _EPS]
        if candidates:
            wall = min(candidates, key=lambda w: (abs(w['from'][axis] - line),
                        -twin_joints._overlap(start, end, w['from'][1 - axis], w['to'][1 - axis]), w['id']))
            edge.update(wall=wall['id'], wall_offset=line - wall['from'][axis])
        else:
            edge.pop('wall', None)
            edge.pop('wall_offset', None)
    return roof


def follow_walls(roof: dict, walls: list, joints, previous=None) -> dict:
    """Keep each attached edge's original offset as its wall line moves."""
    roof = deepcopy(roof)
    lines = {w['id']: w for w in _wall_lines(walls, joints)}
    if is_supported(roof):
        host = roof.get('host', {})
        wall = lines.get(host.get('wall'))
        index = host.get('edge')
        if wall is not None and wall.get('level') != roof.get('level'):
            roof.pop('host', None)
            return roof
        if wall is not None and type(index) is int and 0 <= index < len(roof['area']):
            a, b = _segments(roof['area'])[index]
            axis, line, _, _ = _edge(a, b)
            if wall_axis(wall['from'], wall['to']) == axis:
                turn_shift = [0, 0]
                old_wall = next((w for w in _wall_lines(previous['walls'], previous['joints']) if w['id'] == wall['id']), None) if previous else None
                def tangent(w):
                    return math.atan2(w['to'][1]-w['from'][1], w['to'][0]-w['from'][0])
                # Modulo pi makes the direction independent of joint order.
                turn = (tangent(wall)-tangent(old_wall)+math.pi/2) % math.pi-math.pi/2 if old_wall else 0
                if abs(turn) > _EPS:
                    roof.setdefault('roof_frame', dict(origin=[(a[k]+b[k])/2 for k in (0, 1)], angle=0))
                    roof['roof_frame']['angle'] += turn
                    origin = roof['roof_frame']['origin']
                    c, s = math.cos(turn), math.sin(turn)
                    x, y = [origin[k]-old_wall['from'][k] for k in (0, 1)]
                    turn_shift = [c*x-s*y-x, s*x+c*y-y]
                    for point in roof['support'].get('at', {}).values():
                        x, y = [point[k]-origin[k] for k in (0, 1)]
                        point[:] = [origin[0]+c*x-s*y, origin[1]+s*x+c*y]
                edge = roof['edges'][index]
                delta = [0, 0]
                delta[axis] = wall['from'][axis] + edge.get('wall_offset', 0) - line
                delta[1-axis] = wall['from'][1-axis] + edge.get('wall_along_offset', a[1-axis]-wall['from'][1-axis]) - a[1-axis]
                for k in (0, 1):
                    delta[k] += turn_shift[k]
                for key, k in (('wall_offset', axis), ('wall_along_offset', 1-axis)):
                    if key in edge:
                        edge[key] += turn_shift[k]
                for point in roof['area']:
                    for k in (0, 1):
                        point[k] += delta[k]
                for point in roof['support'].get('at', {}).values():
                    for k in (0, 1):
                        point[k] += delta[k]
                if roof.get('roof_frame'):
                    for k in (0, 1):
                        roof['roof_frame']['origin'][k] += delta[k]
        return roof
    for i, (edge, (a, b)) in enumerate(zip(roof['edges'], _segments(deepcopy(roof['area'])))):
        wall = lines.get(edge.get('wall'))
        if wall is None or 'wall_offset' not in edge:
            continue
        axis, _, _, _ = _edge(a, b)
        if twin_joints._axis(wall) != axis:
            continue
        value = wall['from'][axis] + edge['wall_offset']
        roof['area'][i][axis] = value
        roof['area'][(i + 1) % len(roof['area'])][axis] = value
    return roof


def dormer_from_section(section: dict, parent_roof: dict) -> dict:
    """Locate a stored cross gable along its parent's eave."""
    axis = 0 if section['ridge'] == 'x' else 1
    rect = section['rect']
    centre = (rect[1 - axis] + rect[3 - axis]) / 2
    candidates = []
    for i, (a, b) in enumerate(_segments(parent_roof['area'])):
        other, line, lo, hi = _edge(a, b)
        if other == axis and lo - _EPS <= centre <= hi + _EPS:
            distance = min(abs(line - rect[axis]), abs(line - rect[axis + 2]))
            candidates.append((distance, i, a, b))
    if not candidates:
        raise ValueError('The dormer needs a roof edge beneath it.')
    _, edge, a, b = min(candidates)
    direction = 1 if b[1 - axis] > a[1 - axis] else -1
    dormer = _metadata(section, {'rect', 'kind', 'ridge', 'dormer_of', 'level', 'plate'})
    dormer.update(roof=parent_roof['id'], edge=edge, at=(centre - a[1 - axis]) * direction,
                  width=rect[3 - axis] - rect[1 - axis],
                  plate_offset=section['plate'] - parent_roof['plate'])
    return dormer


def dormer_sections(dormer: dict, roof: dict) -> list[dict]:
    """Run a cross gable from the hosted eave to the main roof's crest."""
    a, b = _segments(roof['area'])[dormer['edge']]
    length = math.dist(a, b)
    tangent = [(b[i] - a[i]) / length for i in (0, 1)]
    centre = [a[i] + tangent[i] * dormer['at'] for i in (0, 1)]
    orientation = sum(p[0] * q[1] - p[1] * q[0] for p, q in _segments(roof['area']))
    sign = 1 if orientation > 0 else -1
    inward = [-tangent[1] * sign, tangent[0] * sign]
    axis = 0 if abs(inward[0]) > .5 else 1
    parents = [s for s in to_sections(roof)
               if all(s['rect'][i] - _EPS <= centre[i] <= s['rect'][i + 2] + _EPS for i in (0, 1))]
    if not parents:
        return []
    parent = max(parents, key=lambda s: twin_blocks._area(s['rect']))
    far = parent['rect'][axis + 2] if inward[axis] > 0 else parent['rect'][axis]
    depth = abs(far - centre[axis])
    planes = [(p[0] * inward[0] + p[1] * inward[1],
               p[0] * centre[0] + p[1] * centre[1] + p[2]) for p in twin_roof_issues._planes(parent)]
    stops = {0, depth}
    for i, (slope, height) in enumerate(planes):
        for other_slope, other_height in planes[i + 1:]:
            if abs(slope - other_slope) > _EPS:
                at = (other_height - height) / (slope - other_slope)
                if 0 <= at <= depth:
                    stops.add(at)
    depth = max(stops, key=lambda t: (min(s * t + h for s, h in planes), -t))
    end = centre[axis] + inward[axis] * depth
    rect = [0, 0, 0, 0]
    rect[axis], rect[axis + 2] = sorted((centre[axis], end))
    rect[1 - axis] = centre[1 - axis] - dormer['width'] / 2
    rect[3 - axis] = centre[1 - axis] + dormer['width'] / 2
    section = _metadata(dormer, {'roof', 'edge', 'at', 'width', 'plate_offset'})
    section.update(kind='gable', ridge='xy'[axis], rect=rect, dormer_of=list(parent['rect']),
                   plate=roof['plate'] + dormer.get('plate_offset', 0),
                   overhang=dormer.get('overhang', roof['overhang']), roof=roof['id'])
    if 'level' in roof:
        section['level'] = roof['level']
    if 'support' in roof:
        section['support'] = deepcopy(roof['support'])
    return [section]
