"""Shared wall face frames; keep static/twin/wall_face.js in step."""
import math
from services import twin_porch_fireplaces as porch
EPS = porch.EPS


def _line(building, wall):
    if isinstance(wall.get('joints'), list) and len(wall['joints']) == 2:
        points = {j['id']: j['at'] for j in building.get('joints', [])}
        if all(j in points for j in wall['joints']):
            return [points[j] for j in wall['joints']]
    return wall.get('from'), wall.get('to')


def _inside(polygon, point):
    from services.twin_blocks import _inside as inside
    return len(polygon) >= 3 and inside(polygon, *point)


def wall_face_frame(building, host, at):
    host = host or {}
    if not isinstance(host, dict):
        return None
    wall = next((w for w in building.get('walls', []) if w.get('id') == host.get('wall')
                 and w.get('state') not in ('ghost', 'proposal') and w.get('kind') != 'separator'), None)
    if wall is None or host.get('side') not in ('left', 'right') or not porch._number(at):
        return None
    a, b = _line(building, wall)
    if a is None or b is None or (length := math.dist(a, b)) <= EPS:
        return None
    along = [(b[i] - a[i]) / length for i in (0, 1)]
    normal = [-along[1]+0, along[0]+0]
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
    face = [a[i] + along[i] * at + normal[i] * (offset + sign * thickness / 2) for i in (0, 1)]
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
                if max(sum((p[i]-point[i])*inward[i] for i in (0,1)) for p in (c,d)) <= EPS:
                    continue
                if other_length <= EPS or abs(along[0] * (d[1]-c[1]) - along[1] * (d[0]-c[0])) / other_length <= 1e-4:
                    continue
                widths.append(other.get('thickness', 0) / 2)
        return max(widths, default=0)
    return dict(wall=wall, room=room, level=level, a=list(a), b=list(b), along=along, inward=inward,
                normal=normal, face=face, length=length,
                floor=(level or {}).get('elevation', 0) + (room or {}).get('floor_offset_ft', 0),
                exterior=wall.get('exterior', False), start=clear(a), end=length-clear(b))


def wall_face_line(building, host):
    """Walk a continuous room face, retaining coordinates of the anchor axis."""
    anchor = wall_face_frame(building, host, 0)
    if anchor is None:
        return None
    dot = lambda a,b: sum(a[i]*b[i] for i in (0,1))
    coordinate = lambda p: dot([p[i]-anchor['a'][i] for i in (0,1)], anchor['along'])
    frames = []
    for wall in building.get('walls', []):
        if wall.get('level') != anchor['wall'].get('level'):
            continue
        f = wall_face_frame(building, dict(wall=wall['id'],side=host['side']), 0)
        if f is None:
            continue
        reversed_ = dot(f['along'],anchor['along']) < 0
        side = ('right' if host['side']=='left' else 'left') if reversed_ else host['side']
        if reversed_:
            f = wall_face_frame(building, dict(wall=wall['id'],side=side), 0)
        frames.append((f, dict(wall=wall['id'],offset_ft=coordinate(f['a']),reversed=reversed_,side=side)))
    visited = {host['wall']}
    entries = [dict(wall=host['wall'],offset_ft=0,reversed=False,side=host['side'])]
    ends = []
    for direction in (-1,1):
        current = anchor
        point = anchor['a'] if direction < 0 else anchor['b']
        while True:
            found = None
            for f,entry in frames:
                if entry['wall'] in visited or min(math.dist(point,f['a']),math.dist(point,f['b'])) > EPS:
                    continue
                far = max((f['a'],f['b']),key=lambda p:math.dist(point,p))
                if direction*(coordinate(far)-coordinate(point)) <= EPS:
                    continue
                if abs(anchor['along'][0]*f['along'][1]-anchor['along'][1]*f['along'][0]) >= 1e-3:
                    continue
                if abs(dot([f['face'][i]-anchor['face'][i] for i in (0,1)],anchor['inward'])) > 1/48:
                    continue
                blocked = False
                for other,_ in frames:
                    if other['wall']['id'] in (current['wall']['id'],entry['wall']):
                        continue
                    if min(math.dist(point,other['a']),math.dist(point,other['b'])) <= EPS and max(
                        dot([p[i]-point[i] for i in (0,1)],anchor['inward']) for p in (other['a'],other['b'])) > EPS:
                        blocked = True
                        break
                if not blocked:
                    found = f,entry,far
                    break
            if found is None:
                at_a = math.dist(point,current['a']) <= EPS
                clearance = current['start'] if at_a else current['length']-current['end']
                ends.append(coordinate(point)-direction*clearance)
                break
            current,entry,point = found
            visited.add(entry['wall']); entries.append(entry)
    entries.sort(key=lambda e: min(e['offset_ft'],e['offset_ft']+(-1 if e['reversed'] else 1)*next(f['length'] for f,v in frames if v['wall']==e['wall'])))
    return dict(walls=entries,start=ends[0],end=ends[1])

