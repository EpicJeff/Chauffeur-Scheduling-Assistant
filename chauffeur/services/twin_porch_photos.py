"""Drawn geometry and per-row consensus for photographic porch measurements."""
from collections import Counter
from heapq import merge
from itertools import combinations, groupby
import math
from statistics import median

import numpy as np

from services import twin_photo_metrology as metrology, twin_plan


_SIDES = ('left', 'front', 'right', 'rear')
PORCH_CONTRACT = 2


def _unit(vector):
    return vector / np.linalg.norm(vector)


def _side(normal):
    return _SIDES[int(np.argmax([-normal[0], -normal[1], normal[0], normal[1]]))]


def _cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def _inside(point, polygon):
    x, y = point
    return sum((a[1] > y) != (b[1] > y) and x < a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
               for a, b in zip(polygon, [*polygon[1:], *polygon[:1]])) % 2


def _normal(a, b, outline):
    tangent = _unit(b - a)
    normal = tangent[[1, 0]] * [1, -1]
    midpoint = (a + b) / 2
    inside_plus = _inside(midpoint + .5 * normal, outline)
    inside_minus = _inside(midpoint - .5 * normal, outline)
    if inside_plus == inside_minus and outline:
        if normal @ (np.mean(outline, axis=0) - midpoint) > 0:
            return -normal
    return -normal if inside_plus else normal


def _row_parts(polygon, walls):
    """Subtract backed intervals on each polygon edge, then merge straight neighbors."""
    winding = sum(_cross(a, b) for a, b in zip(polygon, np.roll(polygon, -1, axis=0)))
    rows, backed = [], []
    for index, (a, b) in enumerate(zip(polygon, np.roll(polygon, -1, axis=0))):
        length = math.dist(a, b)
        if length < .01:
            continue
        direction = (b - a) / length
        outward = (1 if winding > 0 else -1) * direction[[1, 0]] * [1, -1]
        covered = []
        for wall in walls:
            c, d = wall['a'], wall['b']
            if max(abs(_cross(direction, p - a)) for p in (c, d)) > .35:
                continue
            lo, hi = sorted((p - a) @ direction for p in (c, d))
            lo, hi = max(0., lo), min(length, hi)
            if hi - lo > .02:
                covered.append((lo, hi))
                backed.append(wall)
        cursor = 0.
        for lo, hi in [*sorted(covered), (length, length)]:
            if lo - cursor > .02:
                start, end = a + cursor * direction, a + lo * direction
                row = {'start': [index, cursor / length], 'end': [index, lo / length],
                       'a': start, 'b': end, 'normal': outward, 'direction': direction}
                rows.append(row)
            cursor = max(cursor, hi)

    def join(first, second):
        if math.dist(first['b'], second['a']) > .02 or first['direction'] @ second['direction'] < .99999:
            return False
        first.update(end=second['end'], b=second['b'])
        return True

    merged = []
    for row in rows:
        if not merged or not join(merged[-1], row):
            merged.append(row)
    if len(merged) > 1 and join(merged[-1], merged[0]):
        merged.pop(0)
    return merged, backed


def _inward_depth(row, along, polygon):
    # Where this perpendicular first leaves the polygon, including stepped porches.
    station = np.clip(along, 1e-6, row['length'] - 1e-6)
    boundary = (polygon - row['a']) @ row['direction'] - station
    setbacks = (row['a'] - polygon) @ row['normal']
    depths = []
    for i in range(len(polygon)):
        j = (i + 1) % len(polygon)
        if (boundary[i] > 0) != (boundary[j] > 0):
            depth = setbacks[i] + (setbacks[j] - setbacks[i]) * boundary[i] / (boundary[i] - boundary[j])
            if depth > 1e-6:
                depths.append(depth)
    return min(depths, default=0.)


_MAX_SETBACK = 2.


def _setback_limit(row, position, margin, polygon):
    if margin >= _MAX_SETBACK:
        return margin
    return max(margin, min(_MAX_SETBACK, _inward_depth(row, position, polygon) / 3))


def _fits_drawn_row(row, post, overhang, margin, polygon):
    return (overhang <= margin and -.15 <= post['inset']
            <= _setback_limit(row, post['position'], margin, polygon))


def _assign_drawn_posts(rows, columns, polygon):
    if not rows:
        return
    for row in rows:
        row.update(length=math.dist(row['a'], row['b']), drawn=[], unassigned=[])
    deferred = []
    for index, column in enumerate(columns):
        margin = max(.55, column['size'])
        candidates = []
        for row in rows:
            offset = np.asarray(column['at']) - row['a']
            along, inset = float(offset @ row['direction']), float(-offset @ row['normal'])
            overhang = max(0., -along, along - row['length'])
            post = {'index': index, 'position': along, 'inset': inset, 'size': column['size']}
            candidates.append((math.hypot(overhang, inset), row, post, overhang))
        _, nearest, post, overhang = min(candidates, key=lambda candidate: candidate[0])

        if not _fits_drawn_row(nearest, post, overhang, margin, polygon):
            nearest['unassigned'].append(index)
            continue
        nearest['drawn'].append(post)
        for _, row, other, overhang in candidates:
            if row is nearest or not _fits_drawn_row(row, other, overhang, margin, polygon):
                continue
            if any(math.dist(a, b) < .02
                   and math.dist(column['at'], a) <= max(_MAX_SETBACK, margin) * math.sqrt(2) + .02
                   for a in (nearest['a'], nearest['b']) for b in (row['a'], row['b'])):
                deferred.append((row, other, post, margin))
    # A secondary row must meet the first at the post, as well as at the polygon
    # corner. Use its own drawn line when known, or the common corner setback.
    insets = {id(row): median(p['inset'] for p in row['drawn']) for row in rows if row['drawn']}
    for row, other, primary, margin in deferred:
        if (max(other['inset'], primary['inset']) <= margin
                or abs(other['inset'] - insets.get(id(row), primary['inset'])) <= margin):
            row['drawn'].append(other)
    for row in rows:
        neighbors = [[other for other in rows if other is not row
                      and any(math.dist(end, p) < .02 for p in (other['a'], other['b']))]
                     for end in (row['a'], row['b'])]
        for post in row['drawn']:
            point = np.asarray(columns[post['index']]['at'])
            post['end_setbacks'] = [
                max((_setback_limit(other, (point - other['a']) @ other['direction'],
                                    max(.55, post['size']), polygon) for other in adjacent), default=0.)
                for adjacent in neighbors]


def contexts(building, *, opening_lookup=None):
    """Build the model's public context and retain 3D references for the fit."""
    levels = {level['id']: level for level in building.get('levels', [])}
    ground = min(levels.values(), key=lambda level: level['elevation']) if levels else {'id': None, 'elevation': 0}
    walls = {}
    for wall in building.get('walls', []):
        level = levels.get(wall.get('level'))
        if (not level or not wall.get('id') or not wall.get('exterior')
                or wall.get('state') in ('ghost', 'proposal')):
            continue
        a, b = [np.asarray(wall[key], dtype=float) for key in ('from', 'to')]
        if math.dist(a, b) < .01:
            continue
        normal = _normal(a, b, level.get('outline', []))
        # The renderer puts exterior wall thickness inward from the drawn line.
        # Explicit footprint walls are centered on that line instead.
        if wall.get('footprint'):
            offset = normal * wall.get('thickness', .5) / 2
            a, b = a + offset, b + offset
        floor = level['elevation']
        walls[wall['id']] = {'a': a, 'b': b, 'normal': normal, 'level': level['id'],
                             'floor': floor, 'top': floor + wall.get('height', level.get('ceiling', 8))}
    openings = []
    drawn_openings = building.get('openings', [])
    opening_ids = Counter(o.get('id') for o in drawn_openings)
    for i, opening in enumerate(drawn_openings):
        wall = walls.get(opening.get('wall'))
        if (not wall or opening.get('state') in ('ghost', 'proposal')
                or not all(key in opening for key in ('head', 'width', 'at'))):
            continue
        width, height = opening['width'], opening['head'] - opening.get('sill', 0)
        if width <= 0 or height <= 0:
            continue
        outward = wall['normal']
        right = outward[[1, 0]] * [-1, 1]
        centre = wall['a'] + _unit(wall['b'] - wall['a']) * opening['at']
        left, end = centre - right * width / 2, centre + right * width / 2
        floor = wall['floor']
        low, high = floor + opening.get('sill', 0), floor + opening['head']
        oid = opening.get('id')
        if not oid or opening_ids[oid] > 1:
            oid = f'opening-{i + 1}'
            while oid in opening_ids:
                oid += '-read'
            opening_ids[oid] = 1
        if opening_lookup is not None:
            opening_lookup[oid] = opening
        openings.append({'id': oid, 'storey': wall['level'],
                         'storey_name': levels[wall['level']].get('name') or wall['level'],
                         'side': _side(outward), 'kind': opening['kind'], 'width_in': round(width * 12, 3),
                         'height_in': round(height * 12, 3), 'normal': outward,
                         'corners': [(*left, low), (*end, low), (*end, high), (*left, high)],
                         'station': float(right @ centre),
                         'size_source': ('default head' if opening['kind'] == 'door' and opening.get('head_defaulted')
                                         else opening.get('size_source') or 'drawn')})
    for side in _SIDES:
        group = [opening for opening in openings if opening['side'] == side]
        sizes = Counter((r['width_in'], r['height_in']) for r in group)
        order = Counter()
        for opening in sorted(group, key=lambda r: r['station']):
            order[opening['storey']] += 1
            opening.update(order=order[opening['storey']],
                           same_size=sizes[opening['width_in'], opening['height_in']] > 1)

    porches = []
    drawn = twin_plan.porches(building)
    ids = {p['id'] for p in drawn if p.get('id')}
    for index, porch in enumerate(drawn):
        pid = porch.get('id')
        if not pid:
            pid = f'porch-{index + 1}'
            while pid in ids:
                pid += '-read'
            ids.add(pid)
        level = levels.get(porch.get('level'))
        if level is None:
            floor = porch.get('floor', ground['elevation'])
            level = min(levels.values(), key=lambda l: abs(l['elevation'] - floor), default=ground)
        polygon = np.asarray(porch['polygon'], dtype=float)
        rows, backed = _row_parts(polygon, [w for w in walls.values() if w['level'] == level['id']])
        columns = porch.get('columns', [])
        sides = sorted({_side(w['normal']) for w in backed} or {_side(r['normal']) for r in rows})
        _assign_drawn_posts(rows, columns, polygon)
        for row_index, row in enumerate(rows):
            posts = row['drawn']
            size = median(p['size'] for p in posts) if posts else .5
            inset = max(0., median(p['inset'] for p in posts)) if posts else size / 2
            row.update(id=row_index + 1, size=size, inset=inset)
        porches.append({'id': pid, 'name': porch.get('name') or pid, 'rows': rows, 'sides': sides,
                        'floor': porch.get('floor', level['elevation']), 'columns': columns, 'backed': backed,
                        'polygon': polygon})
    return {'openings': openings, 'porches': porches, 'walls': list(walls.values()), 'ground': ground['elevation']}


def prompt_context(context):
    return {
        'openings': [{k: v for k, v in opening.items() if k not in ('normal', 'corners', 'station')}
                     for opening in context['openings']],
        'porches': [{**{k: p[k] for k in ('id', 'name', 'sides')}, 'drawn_count': len(p['columns']),
                     'rows': [{'row': row['id'], 'side': _side(row['normal']), 'ends_ft': [row['a'].tolist(),
                                                                                         row['b'].tolist()],
                               'drawn_posts': [post['index'] + 1 for post in row['drawn']]}
                              for row in p['rows']]} for p in context['porches'] if p['rows']],
    }


def photo_selection(maps, count, context, limit):
    sides = {side for porch in context['porches'] if porch['rows'] for side in porch['sides']}

    def priority(index):
        fragment = maps[index]['fragment'] if index < len(maps) else {}
        seen = set(fragment.get('from_side', '').split('-'))
        seen.update(side for block in fragment.get('blocks', []) for side in block.get('sides', []))
        return not bool(seen & sides), index

    return sorted(range(count), key=priority)[:limit]


def _visible(camera, point, height, walls):
    start = camera.params[1:3]
    ray = point - start
    for wall in walls:
        segment = wall['b'] - wall['a']
        den = _cross(ray, segment)
        if abs(den) < 1e-6:
            continue
        offset = wall['a'] - start
        t, u = _cross(offset, segment) / den, _cross(offset, ray) / den
        z = camera.params[3] + t * (height - camera.params[3])
        if 0 < t < .999 and -.001 <= u <= 1.001 and wall['floor'] - .2 <= z <= wall['top']:
            return False
    return True


def _row_line(row):
    offset = row['inset'] * row['normal']
    return row['a'] - offset, row['b'] - offset


def _usable_position(row, hit):
    return hit['error'] <= row['length'] / 2


def _row_candidates(camera, shaft, porch, walls):
    candidates = []
    for row in porch['rows']:
        start, end = _row_line(row)
        try:
            hit = metrology.row_hit(camera, shaft, start, end)
        except ValueError:
            continue
        position, error = hit['position'], hit['error']
        if (not _usable_position(row, hit) or not -error <= position <= row['length'] + error
                or not _visible(camera, hit['xy'], porch['floor'] + 3, walls)):
            continue
        hit['rows'] = [(row, hit)]
        candidates.append(hit)
    # One shaft may be on both edges at a corner. Require the two row
    # intersections to meet at their shared, inset corner.
    for first, second in combinations(candidates, 2):
        r, s = first['rows'][0][0], second['rows'][0][0]
        if abs(r['direction'] @ s['direction']) > .1:
            continue
        corner = next((a for a in (r['a'], r['b']) for b in (s['a'], s['b']) if math.dist(a, b) < .02), None)
        if corner is None:
            continue
        inset = corner - r['inset'] * r['normal'] - s['inset'] * s['normal']
        if all(math.dist(hit['xy'], inset) <= min(hit['error'], max(r['size'], s['size']))
               for hit in (first, second)):
            combined = {**first, 'rows': [*first['rows'], *second['rows']],
                        'corner': tuple(sorted((r['id'], s['id'])))}
            return [combined, *[hit for hit in candidates if hit is not first and hit is not second]]
    return candidates


def _matches(hit, other):
    return any(a['id'] == b['id'] and abs(x['position'] - y['position']) <= math.hypot(x['error'], y['error'])
               for a, x in hit['rows'] for b, y in other['rows'])


def _assign(views):
    for view in views:
        for mark in view['marks']:
            hits = mark['candidates']
            if len(hits) == 1:
                mark['hit'] = hits[0]
                continue
            votes = set()
            for other in views:
                if other is view:
                    continue
                for observed in other['marks']:
                    pairs = [(index, candidate) for index, candidate in enumerate(hits)
                             for candidate in observed['candidates'] if _matches(candidate, hits[index])]
                    if len(pairs) != 1:
                        continue
                    index, candidate = pairs[0]
                    if sum(any(_matches(option, candidate) for option in entry['candidates'])
                           for entry in view['marks']) == 1:
                        votes.add(index)
            if len(votes) == 1:
                mark['hit'] = hits[next(iter(votes))]
            elif not votes:
                drawn = [hit for hit in hits if any(
                    abs(post['position'] - point['position']) <= point['error']
                    for row, point in hit['rows'] for post in row['drawn'])]
                if len(drawn) == 1:
                    mark['hit'] = drawn[0]


def _anchors(row):
    inset = min(row['size'] / 2, row['length'] / 2)
    return [(inset, 2, None), (row['length'] - inset, 2, None),
            *((p['position'], 1, p['index']) for p in row['drawn'])]


def _anchor(view, porch):
    # Apply a single horizontal camera-right translation. Its component along
    # each edge is the row's shift, including the opposite sign on reverse edges.
    yaw = view['camera'].params[4]
    sideways = np.array([math.cos(yaw), -math.sin(yaw)])
    data = []
    for mark in view['marks']:
        if 'hit' in mark:
            for row, hit in mark['hit']['rows']:
                data.append((row, hit, float(sideways @ row['direction']), mark['hit'].get('corner')))
    bounds = [hit['camera_error'] / abs(axis) for _, hit, axis, _ in data if abs(axis) > .01]
    bound = min(2., *bounds) if bounds else 0.
    shifts = {0., -bound, bound}
    for row, hit, axis, _ in data:
        if abs(axis) > .01:
            shifts.update(float(np.clip((target - hit['position']) / axis, -bound, bound))
                          for target, _, _ in _anchors(row))

    def score(shift):
        total = 0.
        for row, hit, axis, _ in data:
            position = hit['position'] + shift * axis
            if not -hit['error'] <= position <= row['length'] + hit['error']:
                return math.inf, abs(shift)
            # Truncated reward leaves unmatched interior posts out of the anchor.
            total += max(0., *(weight * (1 - (abs(position - target) / max(.05, hit['error'])) ** 2)
                               for target, weight, _ in _anchors(row)))
        return -total, abs(shift)

    shift = min(sorted(shifts), key=score)
    view['shift'] = shift
    positions = {row['id']: [] for row in porch['rows']}
    for row, hit, axis, corner in data:
        position = hit['position'] + shift * axis
        positions[row['id']].append({'before': hit['position'], 'position': position, 'error': hit['error'],
                                     **({'corner': corner} if corner is not None else {})})
    return positions


def _estimate(marks):
    return metrology.weighted_estimate((mark['position'], mark['error']) for mark in marks.values())


def _align(groups, number, marks):
    # Keep the best ordered path for each match count so a near tie that
    # changes the union size can be distinguished from a tie in post identity.
    paths = {(0, 0): {0: (0., None)}}
    estimates = [_estimate(group) for group in groups]
    for i in range(len(groups) + 1):
        for j in range(len(marks) + 1):
            moves = []
            if i < len(groups):
                moves.append((i + 1, j, 0, .5, (i, None)))
            if j < len(marks):
                moves.append((i, j + 1, 0, .5, (None, j)))
            if i < len(groups) and j < len(marks):
                mark = marks[j]
                position, error = estimates[i]
                distance = abs(position - mark['position']) / max(.001, math.hypot(error, mark['error']))
                if distance <= 1 and all(
                        abs(p['position'] - mark['position']) <= math.hypot(p['error'], mark['error'])
                        for p in groups[i].values()):
                    moves.append((i + 1, j + 1, 1, distance, (i, j)))
            # Future penalties depend on the indices alone, so only the two
            # best distinct counts at this cell can affect the final decision.
            options = sorted(paths[i, j].items(), key=lambda entry: entry[1][0])
            for count, (cost, path) in options[:2]:
                for a, b, matched, penalty, step in moves:
                    following = paths.setdefault((a, b), {})
                    key = count + matched
                    if key not in following or cost + penalty < following[key][0]:
                        following[key] = cost + penalty, (path, step)

    ranked = sorted(paths[len(groups), len(marks)].values(), key=lambda option: option[0])
    best, link = ranked[0]
    ambiguous = len(ranked) > 1 and ranked[1][0] - best <= .1
    path = []
    while link is not None:
        link, step = link
        path.append(step)
    merged = []
    for matched, steps in groupby(reversed(path), key=lambda step: None not in step):
        if matched:
            merged.extend({**groups[i], number: marks[j]} for i, j in steps)
        else:
            gaps = list(steps)
            merged.extend(merge((groups[i] for i, _ in gaps if i is not None),
                                ({number: marks[j]} for _, j in gaps if j is not None),
                                key=lambda group: _estimate(group)[0]))
    return merged, ambiguous


def _place_union(groups):
    estimates = [_estimate(group) for group in groups]
    positions = [p for p, _ in estimates]
    linked = set()
    for i, group in enumerate(groups):
        if len(group) != 1:
            continue
        number, mark = next(iter(group.items()))
        # Follow consecutive posts in this photo back to the nearest shared
        # post. Their measured separation does not include the camera shift.
        anchors = []
        for step in (-1, 1):
            j = i + step
            while 0 <= j < len(groups) and number in groups[j]:
                if len(groups[j]) > 1:
                    anchors.append(j)
                    break
                j += step
        if anchors:
            j = min(anchors, key=lambda j: abs(mark['position'] - groups[j][number]['position']))
            positions[i] = estimates[j][0] + mark['position'] - groups[j][number]['position']
            linked.update((i, j))
    return positions, linked


def _end_anchors(row):
    inset = min(row['size'] / 2, row['length'] / 2)
    anchors = []
    ordered = sorted(row['drawn'], key=lambda post: post['position'])
    for i, (end, fallback) in enumerate(((0., inset), (row['length'], row['length'] - inset))):
        anchor = fallback, None
        if ordered:
            drawn = ordered[0 if i == 0 else -1]
            distance = abs(drawn['position'] - end)
            distinct = len(ordered) > 1 or i == int(drawn['position'] > row['length'] / 2)
            if distinct and (distance <= row['length'] / 2 and abs(drawn['position'] - fallback) <= 3.
                             or distance <= drawn.get('end_setbacks', (0., 0.))[i]):
                anchor = drawn['position'], drawn['index']
        anchors.append(anchor)
    return anchors


def _near_end(positions, index, target, error):
    distance = abs(positions[index] - target)
    return distance <= max(error, 3.) and all(
        distance < abs(p - target) for i, p in enumerate(positions) if i != index)


def _snapped(row, groups, positions, linked, ends):
    positions = positions.copy()
    snapped = [None] * len(positions)
    claimed = set()
    candidates = []
    end_moves = []
    # End posts can use the wider end tolerance. Interior posts still need
    # agreement within mark error and keep any spacing measured together.
    if positions:
        for i, (target, drawn) in zip((0, len(positions) - 1), ends):
            if _near_end(positions, i, target, _estimate(groups[i])[1]):
                candidates.append((0, abs(positions[i] - target), i, target, -1 if drawn is None else drawn))
    end_targets = {target for target, _ in ends}
    for i, group in enumerate(groups):
        if i not in linked:
            candidates.extend((1, abs(positions[i] - target), i, target, -1 if drawn is None else drawn)
                              for target, _, drawn in _anchors(row) if target not in end_targets
                              and all(abs(mark['position'] - target) <= mark['error'] for mark in group.values()))
    for priority, distance, index, target, drawn in sorted(candidates):
        if snapped[index] is not None or target in claimed:
            continue
        if ((index and positions[index - 1] >= target)
                or (index + 1 < len(positions) and positions[index + 1] <= target)):
            continue
        if priority == 0 and distance > _estimate(groups[index])[1]:
            end_moves.append((positions[index], target))
        positions[index] = target
        snapped[index] = drawn
        claimed.add(target)
    if any(not 0 <= p <= row['length'] for p in positions) or any(a >= b for a, b in zip(positions, positions[1:])):
        return None
    result = []
    for p, index, group in zip(positions, snapped, groups):
        corners = {m['corner'] for m in group.values() if 'corner' in m}
        record = {'fraction': p / row['length']}
        if len(corners) == 1:
            record['corner'] = list(corners.pop())
        if index is not None and index >= 0:
            record['drawn'] = index
        result.append(record)
    return result, end_moves


def _depth(porch, views, result):
    candidates = []
    measured = False
    for row in porch['rows']:
        if row.get('unassigned'):
            continue
        normal = row['normal']
        if not any(normal @ wall['normal'] > .999 for wall in porch['backed']):
            continue
        depths = []
        for view in views:
            for mark in view['marks']:
                if mark.get('base') is None or 'hit' not in mark or len(mark['hit']['rows']) != 1:
                    continue
                if mark['hit']['rows'][0][0] is not row:
                    continue
                try:
                    value, error = metrology.floor_offset(view['camera'], mark['base'], porch['floor'], row['a'], normal)
                    depths.append((value + row['inset'], error, view['number']))
                except ValueError:
                    pass
        for first, second in combinations(views, 2):
            a = [p for p in first['marks'] if 'hit' in p and len(p['hit']['rows']) == 1 and p['hit']['rows'][0][0] is row]
            b = [p for p in second['marks'] if 'hit' in p and len(p['hit']['rows']) == 1 and p['hit']['rows'][0][0] is row]
            for mark in a:
                matches = [p for p in b if _matches(mark['hit'], p['hit'])]
                if len(matches) != 1 or sum(_matches(p['hit'], matches[0]['hit']) for p in a) != 1:
                    continue
                try:
                    value, error = metrology.shaft_offset(first['camera'], mark['shaft'], second['camera'],
                                                          matches[0]['shaft'], row['a'], normal)
                    depths.append((value + row['inset'], error, f'{first["number"]}/{second["number"]}'))
                except ValueError:
                    pass
        if not depths:
            continue
        measured = True
        if max(value - error for value, error, _ in depths) > min(value + error for value, error, _ in depths):
            # Multiple posts in a stepped/irregular row can supply different
            # offsets; only flag contradictions between views of an applicable depth.
            if len(porch['rows']) == 1 and len({tag for _, _, tag in depths}) > 1:
                result['flags'].append(f'{porch["name"]}: Photos give contradictory porch depths.')
            result['notes'].append(f'Row {row["id"]}: depth offsets do not agree.')
            continue
        # The depth samples share camera errors. Use the tightest consistent
        # interval without treating the others as independent measurements.
        value, error, _ = min(depths, key=lambda sample: sample[1])
        result['notes'].append(f'Row {row["id"]}: photo edge offset {value:.2f} ft ±{error:.2f} ft.')
        axis = int(np.argmax(np.abs(normal)))
        if (len(porch['rows']) != 1 or abs(normal[axis]) < .99999
                or abs(max(porch['polygon'] @ normal) - row['a'] @ normal) > .02):
            continue
        inner = max(float(w['a'] @ normal) for w in porch['backed'] if normal @ w['normal'] > .999)
        drawn = float(row['a'] @ normal - inner)
        if drawn > .1:
            candidates.append({'feet': drawn + value, 'error': error, 'photos': sorted({number for _, _, tag in depths for number in tag.split('/')}, key=int),
                               'edge': axis + (2 if normal[axis] > 0 else 0), 'drawn': drawn})
    if len(candidates) == 1:
        result['depth'] = candidates[0]
    elif not measured:
        result['notes'].append('Depth undecided. No usable floor mark or paired shaft marks.')


def _row_in_view(view, row, porch, walls):
    camera = view['camera']
    a, b = _row_line(row)
    z = porch['floor']
    if not metrology.in_frame(camera, [(*a, z), (*b, z)]):
        return False
    # Wall endpoints bound the intervals over which the set of intervening
    # walls can change, including a short return across an otherwise clear row.
    origin = camera.params[1:3]
    direction = b - a
    cuts = {0., 1.}
    for wall in walls:
        for end in (wall['a'], wall['b']):
            ray = end - origin
            denominator = _cross(direction, ray)
            if abs(denominator) > 1e-6:
                fraction = _cross(origin - a, ray) / denominator
                if 0 < fraction < 1:
                    cuts.add(float(fraction))
    ordered = sorted(cuts)
    return all(_visible(camera, a + (lo + hi) / 2 * direction, z + 3, walls)
               for lo, hi in zip(ordered, ordered[1:]))


def _resolves_end(camera, line, point, row, floor):
    shaft = metrology.project(camera.params, [(*point, floor + 1), (*point, floor + 7)], camera.size)
    try:
        return _usable_position(row, metrology.row_hit(camera, shaft, *line))
    except ValueError:
        return False


def _photo_subject(numbers):
    if len(numbers) == 1:
        return f'Photo {numbers[0]}'
    return f'Photos {", ".join(numbers[:-1])} and {numbers[-1]}'


def _post_count(count):
    return f'{count} post' if count == 1 else f'{count} posts'


def _ambiguous_rows(views, decisions, complete_views):
    decisions = {row['id']: row for row in decisions}
    held = set()
    for view in views:
        for mark in view['marks']:
            if 'hit' not in mark:
                continue
            chosen = {row['id'] for row, _ in mark['hit']['rows']}
            for candidate in mark['candidates']:
                for row, hit in candidate['rows']:
                    row_id = row['id']
                    if row_id in chosen:
                        continue
                    decision = decisions[row_id]
                    if 'posts' in decision:
                        built = [p['fraction'] * row['length'] for p in decision['posts']]
                    else:
                        built = [point['position'] for other in view['marks'] if other is not mark
                                 for edge, point in other.get('hit', {}).get('rows', []) if edge is row]
                    for post in row['drawn']:
                        position = post['position']
                        if (abs(position - hit['position']) > hit['error']
                                or any(abs(position - p) <= max(row['size'], hit['error']) for p in built)):
                            continue
                        # A clear view can independently establish absence,
                        # even if a shaft from another angle could fit here.
                        if any(not any(edge is row and abs(position - point['position']) <= point['error']
                                       for other in clear['marks'] for option in other['candidates']
                                       for edge, point in option['rows'])
                               for clear in complete_views[row_id]):
                            continue
                        held.update(chosen | {row_id})
    return held


def _porch_result(porch, views, walls):
    result = {'version': PORCH_CONTRACT, 'rows': [], 'flags': [], 'notes': []}
    changed_counts = {}
    row_flags = {}
    kept_corners = {}
    complete_views = {}
    _assign(views)
    for view in views:
        view['positions'] = _anchor(view, porch)
    for row in porch['rows']:
        row_id = row['id']
        complete_views[row_id] = []
        observations = []
        complete = set()
        clear_ends = set()
        for view in views:
            number = view['number']
            marks = sorted(view['positions'][row_id], key=lambda p: p['position'])
            observations.append((number, marks))
            unresolved = any('hit' not in p and (not p['candidates'] or any(
                r['id'] == row_id for hit in p['candidates'] for r, _ in hit['rows'])) for p in view['marks'])
            if view['hidden'] or unresolved:
                continue
            camera, z = view['camera'], porch['floor']
            line = _row_line(row)
            resolved = {i for i, point in enumerate(line) if metrology.in_frame(camera, [(*point, z)])
                        and _resolves_end(camera, line, point, row, z)}
            if resolved == {0, 1} and _row_in_view(view, row, porch, walls):
                complete.add(number)
                complete_views[row_id].append(view)
                clear_ends.update((0, 1))
            else:
                clear_ends.update(i for i in resolved if _visible(camera, line[i], z + 3, walls))
        decision = {k: row[k] for k in ('id', 'start', 'end', 'inset', 'size')}
        decision['drawn'] = [p['index'] for p in row['drawn']]
        result['rows'].append(decision)

        groups = []
        ambiguous = False
        # Use the most precise view as the initial alignment reference.
        for number, marks in sorted(observations, key=lambda view: (
                median(p['error'] for p in view[1]) if view[1] else math.inf, view[0])):
            groups, tied = _align(groups, number, marks)
            ambiguous |= tied
        numbers = [number for number, marks in observations if marks or number in complete]
        photo = _photo_subject(numbers) if numbers else None
        shows = 'shows' if len(numbers) == 1 else 'show'
        label = f'{porch["name"]} row {row_id}'
        if row.get('unassigned'):
            if views:
                source = photo or _photo_subject([view['number'] for view in views])
                count = _post_count(len(row['unassigned']))
                result['flags'].append(f'{label}: kept drawn posts. Could not assign {count} to a row. '
                                       f'{source} could not replace this row.')
            continue
        if not groups:
            if complete and row['drawn']:
                result['flags'].append(f'{label}: kept drawn posts. Drawings show {_post_count(len(row["drawn"]))}. '
                                       f'{photo} {shows} 0 posts.')
            continue
        if any(not complete.issubset(group) for group in groups):
            result['flags'].append(f'{label}: kept drawn posts. {photo} disagree.')
            continue
        if ambiguous:
            result['notes'].append(f'Row {row_id}: more than one post count fits the photo alignment.')
            continue
        positions, linked = _place_union(groups)
        ends = _end_anchors(row)
        seen_ends = {end for end, i in enumerate((0, len(groups) - 1)) if groups
                     and _near_end(positions, i, ends[end][0], _estimate(groups[i])[1])}
        if len(groups) == 1 and len(seen_ends) == 2:
            seen_ends = {min(seen_ends, key=lambda end: abs(positions[0] - ends[end][0]))}
        if (clear_ends | seen_ends != {0, 1}
                or not complete and len(groups) < len(row['drawn'])):
            result['notes'].append(f'Row {row_id}: photos do not establish the post count and both ends.')
            continue
        if any(abs(positions[i] - positions[j]) <= max(1., math.hypot(_estimate(groups[i])[1], _estimate(groups[j])[1]))
                and not groups[i].keys() & groups[j].keys()
                for i, j in combinations(range(len(groups)), 2)):
            result['notes'].append(f'Row {row_id}: no photo shows both of the nearby posts.')
            continue
        ordered = sorted(positions)
        if any(b - a + 1e-9 < row['size'] for a, b in zip(ordered, ordered[1:])):
            result['notes'].append(f'Row {row_id}: measured posts would overlap. Kept drawn posts.')
            continue
        if (snapped := _snapped(row, groups, positions, linked, ends)) is None:
            result['notes'].append(f'Row {row_id}: post positions do not fit inside the row.')
            continue
        posts, end_moves = snapped
        if any((b['fraction'] - a['fraction']) * row['length'] + 1e-9 < row['size']
               for a, b in zip(posts, posts[1:])):
            result['notes'].append(f'Row {row_id}: posts would overlap after the end snap. Kept drawn posts.')
            continue
        if end_moves and row['length'] <= 2 * max(_MAX_SETBACK, row['size']):
            fallbacks = {target for target, index in ends if index is None}
            errors = {p: _estimate(group)[1] for p, group in zip(positions, groups)}
            if any(target in fallbacks and any(abs(p - drawn['position']) <= errors[p] for drawn in row['drawn'])
                   for p, target in end_moves):
                result['notes'].append(f'Row {row_id}: end snap would move a measured drawn post. Kept drawn posts.')
                continue
        decision['posts'] = posts
        decision['photos'] = numbers
        flags = row_flags.setdefault(row_id, [])
        drawn = sorted(p['position'] for p in row['drawn'])
        if len(posts) != len(drawn):
            changed_counts[row_id] = decision
            flags.append(f'{label}: Drawings show {_post_count(len(drawn))}. '
                         f'{photo} {shows} {_post_count(len(posts))}.')
        position_details = []
        if len(posts) == len(drawn) and any(
                abs(p - d) > _estimate(group)[1] for p, d, group in zip(positions, drawn, groups)):
            before = ', '.join(f'{p:.2f}' for p in drawn)
            after = ', '.join(f'{p:.2f}' for p in positions)
            position_details.append(f'Drawings show {before} ft along the row. {photo} {shows} {after} ft.')
        position_details.extend(f'End post measured {p:.2f} ft, used {target:.2f} ft along the row.'
                                for p, target in sorted(end_moves))
        if position_details:
            flags.append(f'{label}: post positions differ. {" ".join(position_details)}')
        if not flags:
            drawn_posts = sorted(row['drawn'], key=lambda post: post['position'])
            for measured_post, drawn_post in zip(posts, drawn_posts):
                if 'corner' in measured_post:
                    kept_corners[tuple(measured_post['corner'])] = drawn_post['index']
            decision['posts'] = [{'fraction': post['position'] / row['length'], 'drawn': post['index']}
                                 for post in drawn_posts]

    # Only measured posts carry corner links. Agreeing rows keep their own drawn posts.
    for decision in result['rows']:
        for post in decision.get('posts', []):
            if 'corner' in post and 'drawn' not in post:
                drawn_index = kept_corners.get(tuple(post['corner']))
                if drawn_index is not None:
                    post['drawn'] = drawn_index

    def hold_rows(held, reason):
        for decision in result['rows']:
            row_id = decision['id']
            if row_id in held and 'posts' in decision:
                del decision['posts'], decision['photos']
                row_flags.pop(row_id, None)
                changed_counts.pop(row_id, None)
                result['notes'].append(f'Row {row_id}: {reason} Kept drawn posts.')

    def hold_overlaps():
        while (rebuilt := _rebuild_rows(porch, result)) is not None and rebuilt[1]:
            hold_rows(rebuilt[1], 'Rebuilt posts would overlap.')

    hold_overlaps()
    held = _ambiguous_rows(views, result['rows'], complete_views)
    if held:
        hold_rows(held, 'A mark also fits a drawn post elsewhere.')
        hold_overlaps()
    for flags in row_flags.values():
        result['flags'].extend(flags)
    for a, b in combinations(changed_counts.values(), 2):
        shared_drawn = set(a['drawn']) & set(b['drawn'])
        retained = {post.get('drawn') for row in (a, b) for post in row['posts']}
        corner = [post for row in (a, b) for post in row['posts'] if post.get('corner') == [a['id'], b['id']]]
        if shared_drawn - retained or len(corner) == 2 and not shared_drawn:
            result['flags'].append(f'Rows {a["id"]} and {b["id"]} share a single corner post in these counts.')
    _depth(porch, views, result)
    return result


def _neighbor_id_fit(camera, marks, refs):
    if camera.rejected:
        return []
    ordered = {(r['side'], r['storey'], r['order']): r for r in refs.values()}
    named = [refs[m['id']] for m in marks]
    pixels = np.asarray([m['corners'] for m in marks])
    world = np.asarray([r['corners'] for r in named])
    shifts = []
    for step in (-1, 1):
        neighbors = [ordered.get((r['side'], r['storey'], r['order'] + step)) for r in named]
        if any(r is None for r in neighbors):
            continue
        alternate = np.asarray([r['corners'] for r in neighbors])
        # For repeated bays, relabeling can be explained by translating the
        # solved camera. Check that alternative directly without fitting again.
        pose = camera.params.copy()
        pose[1:4] += np.median((alternate - world).reshape(-1, 3), axis=0)
        projected = metrology.project(pose, alternate.reshape(-1, 3), camera.size).reshape(pixels.shape)
        errors = np.sqrt(np.mean(np.sum((projected - pixels) ** 2, axis=-1), axis=1))
        if max(errors) <= 24 and np.sqrt(np.mean(errors ** 2)) <= camera.residual + 2:
            shifts.append(step)
    return shifts


def recommendations(context, reply, *, photo_sizes, photo_numbers, check_live=None):
    """Return porch decisions in draft polygon coordinates and private diagnostics."""
    diagnostics = [{'photo': photo_numbers[item['photo']], 'porch': item.get('porch'), 'skipped': item['reason']}
                   for item in reply['unsupported']]
    unsupported = {(item['photo'], item.get('porch')) for item in reply['unsupported']}
    refs = {r['id']: r for r in context['openings']}
    views = {p['id']: [] for p in context['porches']}
    for photo in reply['photos']:
        if check_live is not None:
            check_live()
        index = photo['photo']
        diag = {'photo': photo_numbers[index]}
        diagnostics.append(diag)
        marks = [m for m in photo['openings'] if m['id'] in refs]
        try:
            camera = metrology.solve_camera([refs[mark['id']] for mark in marks], [mark['corners'] for mark in marks],
                                            photo_sizes[index], ground=context['ground'])
        except (ValueError, np.linalg.LinAlgError) as exc:
            diag['skipped'] = str(exc)
            continue
        diag.update(camera=camera.params.tolist(), used=camera.used, rejected=camera.rejected,
                    residual_px=camera.residual, opening_errors_px=camera.opening_errors, porches={})
        if shifts := _neighbor_id_fit(camera, marks, refs):
            diag['neighbor_id_shifts'] = shifts
        for porch in context['porches']:
            row = next((p for p in photo['porches'] if p['porch'] == porch['id']), None)
            if row is None or (index, None) in unsupported or (index, porch['id']) in unsupported:
                continue
            view = {'camera': camera, 'number': photo_numbers[index], 'hidden': row['hidden_possible'], 'marks': []}
            for mark in row['posts']:
                view['marks'].append({**mark, 'candidates': _row_candidates(camera, mark['shaft'], porch, context['walls'])})
            views[porch['id']].append(view)
            diag['porches'][porch['id']] = view
    if check_live is not None:
        check_live()
    results = [_porch_result(p, views[p['id']], context['walls']) for p in context['porches']]
    for diag in diagnostics:
        for pid, view in diag.get('porches', {}).items():
            def describe(candidate):
                return [{'row': row['id'], 'position': hit['position'], 'error': hit['error']}
                        for row, hit in candidate['rows']]

            diag['porches'][pid] = {'shift': view['shift'], 'hidden_possible': view['hidden'],
                                    'posts': [{'assigned': describe(mark['hit']) if 'hit' in mark else [],
                                               'candidates': [describe(hit) for hit in mark['candidates']]}
                                              for mark in view['marks']],
                                    'rows': view['positions']}
    return results, diagnostics


def apply_rows(porch, measurement):
    """Rebuild decided rows on the current polygon using the original edge fractions."""
    rebuilt = _rebuild_rows(porch, measurement)
    if rebuilt is None or rebuilt[1]:
        return False
    porch['columns'] = rebuilt[0]
    return True


def _rebuild_rows(porch, measurement):
    if measurement.get('version') != PORCH_CONTRACT:
        return None
    rows = measurement['rows']
    decided = [row for row in rows if 'posts' in row]
    if not decided:
        return None
    polygon = np.asarray(porch['polygon'])
    drawn = porch.get('columns', [])
    if any(index >= len(drawn) for row in rows for index in row['drawn']):
        return None

    def point(key):
        index, fraction = key
        a, b = polygon[index], polygon[(index + 1) % len(polygon)]
        return a + fraction * (b - a)

    remove = {index for row in decided for index in row['drawn']}
    keep = {index for row in rows if 'posts' not in row for index in row['drawn']}
    indices = set(range(len(drawn))) - (remove - keep)
    columns = [column for index, column in enumerate(drawn) if index in indices]
    winding = sum(_cross(x, y) for x, y in zip(polygon, np.roll(polygon, -1, axis=0)))
    lines = {}
    for row in rows:
        a, b = point(row['start']), point(row['end'])
        if math.dist(a, b) <= 1e-6:
            return None
        direction = _unit(b - a)
        normal = (1 if winding > 0 else -1) * direction[[1, 0]] * [1, -1]
        # A survey resize can move the drawn line inward or outward. Keep
        # photo posts on that same line in the resized polygon.
        setbacks = [(a - drawn[index]['at']) @ normal for index in row['drawn']]
        inset = max(0., median(setbacks)) if setbacks else row['inset']
        lines[row['id']] = a, b, normal, inset

    # When two edges share a detected corner shaft, reuse its chosen drawn
    # column or intersect the inset row lines once for both decisions.
    corner_columns = {tuple(post['corner']): post['drawn'] for row in decided for post in row['posts']
                      if 'corner' in post and 'drawn' in post}
    corners = set()
    generated = {}
    for row in decided:
        a, b, normal, inset = lines[row['id']]
        for post in row['posts']:
            corner = tuple(post.get('corner', ()))
            if corner and corner in corners:
                continue
            index = corner_columns.get(corner, post.get('drawn'))
            if index is not None:
                if index not in indices:
                    columns.append(drawn[index])
                    indices.add(index)
            else:
                at = a + post['fraction'] * (b - a) - inset * normal
                if corner:
                    faces = [lines[i] for i in corner]
                    matrix = np.array([face[2] for face in faces])
                    if abs(np.linalg.det(matrix)) > .1:
                        at = np.linalg.solve(matrix, [origin @ axis - setback for origin, _, axis, setback in faces])
                    if any(math.dist(at, drawn[i]['at']) <= .15 for i in keep):
                        corners.add(corner)
                        continue
                generated[len(columns)] = row['id']
                columns.append({'at': at.tolist(), 'size': row['size']})
            if corner:
                corners.add(corner)
    overlaps = set()
    for i, row_id in generated.items():
        post = columns[i]
        for j, other in enumerate(columns):
            width = (post['size'] + other['size']) / 2
            if i != j and math.dist(post['at'], other['at']) + 1e-9 < width:
                overlaps.add(row_id)
                if j in generated:
                    overlaps.add(generated[j])
    return columns, overlaps
