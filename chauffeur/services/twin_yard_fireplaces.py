"""Freestanding yard fireplaces; keep yard_fireplaces.js in step."""
from copy import deepcopy
import math
import re
from services import twin_porch_fireplaces as porch

FIELDS = tuple(k for k in porch.FIELDS if k not in ('placement', 'surround_ft')) + ('rotation', 'height_ft', 'chimney')
SETTINGS = 'Choose valid outdoor fireplace settings.'
RANGES = {'width_ft': (3, 12, 6, 'width'), 'depth_ft': (2, 6, 3, 'depth'), 'height_ft': (4, 12, 7, 'height')}


def yard_fireplace(fp):
    fp = fp or {}
    height = porch._clamp(fp.get('height_ft'), (4, 12, 7))
    return {**porch.porch_fireplace(fp), 'placement': 'freestanding',
            'depth_ft': porch._clamp(fp.get('depth_ft'), (2, 6, 3)),
            'height_ft': height, 'surround_ft': height,
            'chimney': {'height_ft': porch._clamp((fp.get('chimney') or {}).get('height_ft'), (0, 12, 5))}}


def record_error(value):
    if not isinstance(value, dict) or set(value) - {*FIELDS, 'id'}:
        return SETTINGS
    if not isinstance(value.get('at'), list) or len(value['at']) != 2 or not all(porch._number(v) for v in value['at']):
        return 'Choose a finite outdoor fireplace position.'
    if 'id' in value and (not isinstance(value['id'], str) or not re.fullmatch(r'yard_fire:[0-9]+', value['id'])):
        return 'Choose an outdoor fireplace id like yard_fire:0.'
    r = deepcopy(value)
    for key, (low, high, default, label) in RANGES.items():
        if key in r:
            if not porch._number(r[key]) or not low <= r[key] <= high:
                return f'Choose an outdoor fireplace {label} from {low} to {high} ft.'
            if r[key] == default:
                del r[key]
    if 'rotation' in r:
        if not porch._number(r['rotation']) or not 0 <= r['rotation'] <= 360:
            return 'Choose an outdoor fireplace rotation from 0 to 360 degrees.'
        r['rotation'] %= 360
        if not r['rotation']:
            del r['rotation']
    if 'chimney' in r:
        c = r['chimney']
        if not isinstance(c, dict) or set(c) - {'height_ft'}:
            return SETTINGS
        height = c.get('height_ft', 5)
        if not porch._number(height) or not 0 <= height <= 12:
            return 'Choose a chimney height from 0 to 12 ft.'
        if height == 5:
            del r['chimney']
    shared = {k: deepcopy(v) for k, v in r.items() if k in porch.FIELDS and k != 'depth_ft'}
    if error := porch.record_error(shared):
        return error
    result = {k: v for k, v in r.items() if k not in porch.FIELDS or k == 'depth_ft'}
    result.update(shared)
    value.clear()
    value.update(result)
    return None


def next_id(site):
    used = {f.get('id') for f in site.get('fireplaces', [])}
    n = 0
    while f'yard_fire:{n}' in used:
        n += 1
    return f'yard_fire:{n}'


def outline(fp, hearth=True):
    parsed = yard_fireplace(fp)
    w, d = fp.get('width_ft', 6), fp.get('depth_ft', 3)
    h = parsed['hearth'] if hearth else None
    front = d/2 + (h['depth_in']/12 if h else 0)
    half = min(parsed['firebox']['width_in']/24, w/2-porch.FIREBOX_MARGIN_FT) + 4/12
    if h and parsed['mantel'] and parsed['mantel']['style'] == 'full':
        half = max(half, min(parsed['firebox']['width_in']/24, w/2-porch.FIREBOX_MARGIN_FT) + (parsed['band_in']/12 or porch.FIREBOX_MARGIN_FT) + .5)
    a = math.radians(fp.get('rotation', 0)); c, s = math.cos(a), math.sin(a)
    points = [(-w/2,-d/2),(w/2,-d/2),(w/2,d/2),(-w/2,d/2)] if not h else [(-w/2,-d/2),(w/2,-d/2),(w/2,d/2),(half,d/2),(half,front),(-half,front),(-half,d/2),(-w/2,d/2)]
    points = [p for i, p in enumerate(points) if math.dist(p, points[i-1]) > 1e-9]
    return [[fp['at'][0]+x*c-y*s, fp['at'][1]+x*s+y*c] for x, y in points]


def building_footprint(b):
    """Lot polygon matching JS buildingFootprint (on a flattened plan)."""
    first = min(b.get('levels', []), key=lambda level: level.get('elevation', 0), default={})
    poly = first.get('outline') or []
    if len(poly) < 3:
        points = [p for r in b.get('rooms', []) if r.get('level') == first.get('id') for p in r.get('polygon', [])]
        points += [p for w in b.get('walls', []) if w.get('from') is not None for p in (w['from'], w['to'])]
        if not points:
            for section in (b.get('roof') or {}).get('sections', []):
                kind = (section.get('support') or {}).get('kind')
                if kind and kind != 'walls':
                    x, y, X, Y = section['rect']
                    points += [[x,y],[X,y],[X,Y],[x,Y]]
        if not points:
            return []
        lo = [min(p[i] for p in points) for i in (0,1)]
        hi = [max(p[i] for p in points) for i in (0,1)]
        poly = [[lo[0],lo[1]],[hi[0],lo[1]],[hi[0],hi[1]],[lo[0],hi[1]]]
    a, pos = math.radians(b.get('rotation', 0)), b.get('position', [0,0])
    c, s = math.cos(a), math.sin(a)
    return [[pos[0]+p[0]*c-p[1]*s,pos[1]+p[0]*s+p[1]*c] for p in poly]


def fit_issues(plan, fp):
    from services import twin_terrain as t
    poly = outline(fp)
    candidates = []
    for b in plan.get('buildings', []):
        shape = building_footprint(b)
        if shape:
            candidates.append((b.get('name') or 'the building', shape))
    site = plan.get('site', {})
    for kind, title in [('pool','Pool'),('fire_pit','Fire pit'),('fireplaces','Outdoor fireplace')]:
        rows = site.get(kind) or []
        for row in rows if isinstance(rows,list) else [rows]:
            if row is fp or row.get('id') is not None and row.get('id') == fp.get('id') or row.get('state') in ('ghost','proposal'):
                continue
            shape = outline(row) if kind == 'fireplaces' else row.get('polygon')
            if not shape and kind == 'fire_pit':
                shape = [[row['at'][0]+row.get('radius',2)*math.cos(i*math.pi/16),row['at'][1]+row.get('radius',2)*math.sin(i*math.pi/16)] for i in range(32)]
            if shape:
                candidates.append((row.get('name') or title,shape))
    issues = []
    for name, other in candidates:
        if any(t.inside(other,p) for p in poly) or any(t.inside(poly,p) for p in other) or any(
                t.cross(a,b,c)*t.cross(a,b,d)<0 and t.cross(c,d,a)*t.cross(c,d,b)<0
                for a,b in zip(poly,poly[1:]+poly[:1]) for c,d in zip(other,other[1:]+other[:1])):
            message = f'The fireplace overlaps {name}.'
            if not any(i['message'] == message for i in issues):
                issues.append(dict(kind='overlap',message=message))
    return issues
