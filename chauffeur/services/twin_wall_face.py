"""Shared wall face frames; keep static/twin/wall_face.js in step."""
import math
from services import twin_porch_fireplaces as porch
EPS = porch.EPS


def _line(wall, points):
    if isinstance(wall.get('joints'), list) and len(wall['joints']) == 2:
        if all(j in points for j in wall['joints']):
            return [points[j] for j in wall['joints']]
    return wall.get('from'), wall.get('to')


def _resolved(building):
    """Resolve once per call; walls and joints can be edited in place."""
    points = {j['id']: j['at'] for j in building.get('joints', [])}
    result = []
    for wall in building.get('walls', []):
        if wall.get('state') in ('ghost', 'proposal') or wall.get('kind') == 'separator':
            continue
        a, b = _line(wall, points)
        if a is not None and b is not None and (length := math.dist(a, b)) > EPS:
            result.append(dict(wall=wall, a=a, b=b, length=length,
                               along=[(b[i]-a[i])/length for i in (0, 1)]))
    return result


def _seg_dist(p, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    t = max(0, min(1, ((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(dx*dx+dy*dy)))
    return math.hypot(p[0]-a[0]-t*dx, p[1]-a[1]-t*dy)


def _clear(record, point, inward, resolved, include_far_side=False, outside_corners=False):
    widths = []
    outside = 0
    along = record['along']
    for other in resolved:
        if other is record or other['wall'].get('level') != record['wall'].get('level'):
            continue
        c, d = other['a'], other['b']
        if _seg_dist(point, c, d) > EPS:
            continue
        if abs(along[0]*other['along'][1]-along[1]*other['along'][0]) <= 1e-4:
            continue
        half = other['wall'].get('thickness', 0)/2  # thickness/2 assumes a square join.
        if not include_far_side and max(sum((p[i]-point[i])*inward[i] for i in (0, 1)) for p in (c, d)) <= EPS:
            if outside_corners:
                outside = max(outside, half)
            continue
        widths.append(max(0, half))
    # Near-side joins win; only a far-side-only corner extends the usable face.
    return max(widths) if widths else -outside


def _inside(polygon, point):
    from services.twin_blocks import _inside as inside
    return len(polygon) >= 3 and inside(polygon, *point)


def wall_face_frame(building, host, at, include_far_side=False, outside_corners=False):
    host = host or {}
    if not isinstance(host, dict):
        return None
    if host.get('side') not in ('left', 'right') or not porch._number(at):
        return None
    if not isinstance(host.get('wall'), str):
        return None
    resolved = _resolved(building)
    record = next((r for r in resolved if r['wall'].get('id') == host.get('wall')), None)
    if record is None:
        return None
    return _frame(building, record, host['side'], at, resolved, True, include_far_side, outside_corners)


def _frame(building, record, side, at, resolved, clear_ends=False, include_far_side=False, outside_corners=False):
    wall, a, b, length, along = (record[k] for k in ('wall', 'a', 'b', 'length', 'along'))
    normal = [-along[1]+0, along[0]+0]
    sign = 1 if side == 'left' else -1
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
    face = [a[i] + along[i] * at + normal[i] * (offset + sign * thickness / 2) for i in (0, 1)]
    probe = [face[i] + inward[i] * .25 for i in (0, 1)]
    room = next((r for r in building.get('rooms', []) if r.get('level') == wall.get('level')
                 and r.get('state') not in ('ghost', 'proposal') and _inside(r.get('polygon', []), probe)), None)
    level = next((l for l in building.get('levels', []) if l['id'] == wall.get('level')), None)
    return dict(wall=wall, room=room, level=level, a=list(a), b=list(b), along=along, inward=inward,
                normal=normal, face=face, length=length,
                floor=(level or {}).get('elevation', 0) + (room or {}).get('floor_offset_ft', 0),
                exterior=wall.get('exterior', False),
                start=(_clear(record, a, inward, resolved, include_far_side, outside_corners) if clear_ends else 0) + 0.0,
                end=(length-(_clear(record, b, inward, resolved, include_far_side, outside_corners) if clear_ends else 0)) + 0.0)


def wall_face_line(building, host, outside_corners=False):
    """Walk a continuous room face, retaining coordinates of the anchor axis."""
    if not isinstance(host, dict) or host.get('side') not in ('left', 'right'):
        return None
    if not isinstance(host.get('wall'), str):
        return None
    resolved = _resolved(building)
    record = next((r for r in resolved if r['wall'].get('id') == host.get('wall')), None)
    if record is None:
        return None
    resolved = [r for r in resolved if r['wall'].get('level') == record['wall'].get('level')]
    anchor = _frame(building, record, host['side'], 0, resolved)
    dot = lambda a,b: sum(a[i]*b[i] for i in (0,1))
    coordinate = lambda p: dot([p[i]-anchor['a'][i] for i in (0,1)], anchor['along'])
    visited = {host['wall']}
    entries = [dict(wall=host['wall'],offset_ft=0,reversed=False,side=host['side'])]
    ends, end_points = [], []
    lengths = {r['wall']['id']: r['length'] for r in resolved if isinstance(r['wall'].get('id'), str)}
    for direction in (-1,1):
        current = record
        point = anchor['a'] if direction < 0 else anchor['b']
        while True:
            found = None
            for candidate in resolved:
                wall = candidate['wall']
                if not isinstance(wall.get('id'), str) or wall.get('id') in visited or min(math.dist(point,candidate['a']),math.dist(point,candidate['b'])) > EPS:
                    continue
                far = max((candidate['a'],candidate['b']),key=lambda p:math.dist(point,p))
                if direction*(coordinate(far)-coordinate(point)) <= EPS:
                    continue
                if abs(anchor['along'][0]*candidate['along'][1]-anchor['along'][1]*candidate['along'][0]) >= 1e-3:
                    continue
                reversed_ = dot(candidate['along'], anchor['along']) < 0
                side = ('right' if host['side']=='left' else 'left') if reversed_ else host['side']
                f = _frame(building, candidate, side, 0, resolved)
                if any(abs(dot([f['face'][i]+f['along'][i]*at-anchor['face'][i] for i in (0,1)],anchor['inward'])) > 1/48 for at in (0, f['length'])):
                    continue
                blocked = False
                for other in resolved:
                    if other is current or other is candidate:
                        continue
                    if _seg_dist(point,other['a'],other['b']) <= EPS and max(
                        dot([p[i]-point[i] for i in (0,1)],anchor['inward']) for p in (other['a'],other['b'])) > EPS:
                        blocked = True
                        break
                if not blocked:
                    entry = dict(wall=wall.get('id'), offset_ft=coordinate(f['a']) + 0.0, reversed=reversed_, side=side)
                    found = candidate,entry,far
                    break
            if found is None:
                clearance = _clear(current, point, anchor['inward'], resolved, outside_corners=outside_corners)
                ends.append(coordinate(point)-direction*clearance + 0.0)
                end_points.append(list(point))
                break
            current,entry,point = found
            visited.add(entry['wall']); entries.append(entry)
    entries.sort(key=lambda e: min(e['offset_ft'],e['offset_ft']+(-1 if e['reversed'] else 1)*lengths[e['wall']]))
    return dict(walls=entries,start=ends[0],end=ends[1],a_point=end_points[0],b_point=end_points[1])


def wall_face_rects(building, level, bounds=None):
    """Solid wall rectangles between left and right faces on one level."""
    resolved = [r for r in _resolved(building) if r['wall'].get('level') == level]
    rects = []
    for record in resolved:
        if bounds is not None:
            a, b = record['a'], record['b']
            t = record['wall'].get('thickness') or 0
            if (max(a[0], b[0]) + t < bounds[0] or min(a[0], b[0]) - t > bounds[2]
                    or max(a[1], b[1]) + t < bounds[1] or min(a[1], b[1]) - t > bounds[3]):
                continue
        lf = _frame(building, record, 'left', 0, resolved)
        rf = _frame(building, record, 'right', 0, resolved)
        ax, ay = lf['along']
        length = lf['length']
        la, ra = lf['face'], rf['face']
        lb = [la[0] + ax * length, la[1] + ay * length]
        rb = [ra[0] + ax * length, ra[1] + ay * length]
        rects.append([ra, rb, lb, la])
    return rects

