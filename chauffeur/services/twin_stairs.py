"""Plan-foot stair holes and stacking rules, mirrored by twin_ceilings/local_ops."""
import math

FLOOR_SLAB_FT = 0.8
HEADROOM_FT = 80 / 12
SOLID_ABOVE = 'Use closed or open for a stair above another flight.'
FOOT_OVER = 'The foot of this stair is over the opening below.'
RAILING_DEFAULTS = {'look': 'wood_spindles', 'left': 'auto', 'right': 'auto', 'guard': True}
RAILING_MESSAGE = 'Choose a railing look and sides.'
PATH_SHAPE = 'Give an L or U stair 3 to 5 points.'
PATH_TURN = 'Each turn of the stair must be 90 degrees.'
PATH_SHORT = 'Make each leg of the stair longer than its landings.'
PATH_RISERS = 'Add more rise or fewer turns.'
PATH_CROSS = 'The stair would cross itself.'
PATH_DRAG = 'Drag the landings to reshape an L or U stair.'
AUTO_PATH = 'Auto width works on straight stairs only.'


def stair_width_levels(building, stair):
    """Levels whose wall geometry can affect this flight."""
    levels = {stair['level']}
    target, rise = stair.get('to_level'), stair.get('rise_to')
    if isinstance(target, str):
        levels.add(target)
    elif type(rise) in (int, float) and math.isfinite(rise):
        levels.update(l['id'] for l in building.get('levels', [])
                      if abs(l['elevation'] - rise) <= 1e-6)
    return levels


def fit_stair_width(building, stair):
    """Fit a straight flight to nearby faces; return a stable, conservative fit."""
    if (stair.get('path') or not stair.get('from') or not stair.get('to')
            or ('to_level' in stair and not isinstance(stair['to_level'], str))
            or ('rise_to' in stair and (type(stair['rise_to']) not in (int, float)
                                      or not math.isfinite(stair['rise_to'])))):
        return None
    a, b = stair['from'], stair['to']
    length = math.dist(a, b)
    if length <= 1e-6:
        return None
    u = [(b[i] - a[i]) / length for i in (0, 1)]
    n = [-u[1], u[0]]
    levels = stair_width_levels(building, stair)
    from services.twin_model_ops import _positions
    positions = _positions(building)
    width = stair['width']
    for _ in range(3):
        sides = {}
        for wall in building.get('walls', []):
            if (wall.get('state') in ('ghost', 'proposal') or wall.get('kind') == 'separator'
                    or wall.get('level') not in levels):
                continue
            ends = [positions.get(j) for j in wall.get('joints', [])]
            if len(ends) != 2 or any(p is None for p in ends):
                continue
            p, q = ends
            size = math.dist(p, q)
            if size <= 1e-6 or abs(sum((q[i] - p[i]) * u[i] for i in (0, 1)) / size) < math.cos(math.pi / 18) - 1e-10:
                continue
            along = [sum((r[i] - a[i]) * u[i] for i in (0, 1)) for r in ends]
            lo, hi = max(0, min(along)), min(length, max(along))
            if hi - lo <= 1e-6:
                continue
            lateral = [sum((r[i] - a[i]) * n[i] for i in (0, 1)) for r in ends]
            offsets = [lateral[0] + (lateral[1] - lateral[0]) * (t - along[0]) / (along[1] - along[0])
                       for t in (lo, hi)]
            # The closest point in the overlapping run owns the clearance, not
            # the midpoint of a possibly much longer, slightly angled wall.
            if min(offsets) <= 0 <= max(offsets):
                continue
            d = min(offsets, key=abs)
            thickness = wall.get('thickness')
            if thickness is None:
                thickness = .5 if wall.get('exterior') else .33
            face = d - math.copysign(thickness / 2, d)
            if abs(face) < 1e-6 or face * d <= 0:
                continue
            side = 1 if face > 0 else -1
            sides[side] = min(sides.get(side, math.inf), abs(face))
        clear = sides.get(1, math.inf) + sides.get(-1, math.inf)
        if not sides or clear < 2:
            break
        snug = clear > 8
        if not snug:
            width, shift = math.floor(clear * 1e6) / 1e6, (sides[1] - sides[-1]) / 2
        else:
            side = min(sides, key=lambda s: (sides[s], -s))
            gap = sides[side] - width / 2
            if gap > 4:
                break
            shift = side * gap
        a = [round(a[i] + n[i] * shift, 6) for i in (0, 1)]
        b = [round(b[i] + n[i] * shift, 6) for i in (0, 1)]
        # A snug may expose the other wall after moving off its centreline.
        if not snug or abs(shift) <= 1e-6:
            break
    result = {'width': width, 'from': a, 'to': b}
    if (abs(width - stair['width']) <= 1e-6
            and all(abs(result[k][i] - stair[k][i]) <= 1e-6 for k in ('from', 'to') for i in (0, 1))):
        return None
    return result


def _path_distance(a, b):
    # Match JS's explicit operations. Language hypot implementations can differ
    # by one ulp, which changes the winner of an exactly tied riser remainder.
    dx, dy = b[0]-a[0], b[1]-a[1]
    return math.sqrt(dx*dx + dy*dy)


def stair_path_shape_problem(path):
    """Only the persisted shape/turn contract, independent of rise and pitch."""
    if (not isinstance(path, (list, tuple)) or not 2 <= len(path) <= 5
            or any(not isinstance(p, (list, tuple)) or len(p) != 2
                   or any(type(v) not in (int, float) or not math.isfinite(v) for v in p) for p in path)):
        return PATH_SHAPE
    directions = []
    for a, b in zip(path, path[1:]):
        size = _path_distance(a, b)
        if size <= 1e-6:
            return PATH_TURN
        directions.append([(b[k] - a[k]) / size for k in (0, 1)])
    if any(abs(sum(a[k] * b[k] for k in (0, 1))) > 1e-6 for a, b in zip(directions, directions[1:])):
        return PATH_TURN
    return None


def move_stair_path(stair, a, b):
    """Rigid endpoint edit; callers own the failure policy (refuse or defer)."""
    old_a, old_b = stair['from'], stair['to']
    old_size, size = _path_distance(old_a, old_b), _path_distance(a, b)
    if abs(size - old_size) > 1e-6 or old_size <= 1e-6:
        return None
    x, y = [(old_b[k] - old_a[k]) / old_size for k in (0, 1)]
    u, v = [(b[k] - a[k]) / size for k in (0, 1)]
    c, s = x*u + y*v, x*v - y*u
    return [[a[0] + c*(p[0]-old_a[0]) - s*(p[1]-old_a[1]),
             a[1] + s*(p[0]-old_a[0]) + c*(p[1]-old_a[1])] for p in stair['path']]


def _clip_footprint(a, b):
    """Intersection of two clockwise convex footprints."""
    if len(a) < 3 or len(b) < 3:
        return []
    poly = b
    for i, p in enumerate(a):
        q = a[(i+1) % len(a)]
        def distance(r):
            return (q[1]-p[1])*(r[0]-p[0]) - (q[0]-p[0])*(r[1]-p[1])
        out = []
        for j, x in enumerate(poly):
            y = poly[(j+1) % len(poly)]
            dx, dy = distance(x), distance(y)
            if dx >= 0:
                out.append(x)
            if (dx >= 0) != (dy >= 0):
                out.append([x[k] + (y[k]-x[k])*dx/(dx-dy) for k in (0, 1)])
        poly = out
    return poly


def _path_overlap(a, b):
    """Area of two clockwise convex footprints, mirrored without THREE in JS."""
    poly = _clip_footprint(a, b)
    return abs(sum(p[0]*poly[(i+1) % len(poly)][1] - p[1]*poly[(i+1) % len(poly)][0]
                   for i, p in enumerate(poly))) / 2


def _flight_axis(stair):
    a, b = stair['from'], stair['to']
    length = math.dist(a, b)
    u, v = ((q - p) / length for p, q in zip(a, b))

    def chart(point):
        x, y = (q - p for p, q in zip(a, point))
        return x * u + y * v, y * u - x * v

    return length, (u, v), chart


def stacked_overlap(lower, upper):
    """Shared footprint spanning at least 3 ft along and 1 ft across each run."""
    overlap = _clip_footprint(stair_opening(lower), stair_opening(upper))
    if not overlap:
        return []
    for stair in (lower, upper):
        _, _, chart = _flight_axis(stair)
        along, across = zip(*(chart(p) for p in overlap))
        if max(along) - min(along) < 3 - 1e-9 or max(across) - min(across) < 1 - 1e-9:
            return []
    return overlap


def stacked_headroom(lower, upper, lower_base, upper_base, overlap):
    """Minimum upper underside clearance across the lower treads in the overlap."""
    length, (ux, uy), lower_chart = _flight_axis(lower)
    upper_length, _, upper_chart = _flight_axis(upper)
    count, upper_count = (max(1, round(s['risers'])) for s in (lower, upper))
    rise, upper_rise = lower['rise_to'] - lower_base, upper['rise_to'] - upper_base
    pitch, upper_step = upper_rise / upper_length, upper_rise / upper_count
    half = lower['width'] / 2 + 1e-9
    # A closed underside slopes between treads. Its lowest point on each
    # clipped tread is the point nearest the upper flight's foot.
    overlap = [lower_chart(p) for p in overlap]
    a = lower['from']
    headroom = math.inf
    nosing = 1 / 12 if lower.get('style') == 'closed' else 0
    for i in range(count):
        start = i * length / count - nosing
        end = length if i == count - 1 else (i + 1) * length / count - nosing
        clipped = _clip_footprint([(start, half), (end, half), (end, -half), (start, -half)], overlap)
        if not clipped or max(p[0] for p in clipped) - min(p[0] for p in clipped) <= 1e-9:
            continue
        along = min(upper_chart((a[0] + ux*x - uy*y, a[1] + uy*x + ux*y))[0] for x, y in clipped)
        if upper.get('style') == 'open':
            index = max(0, min(upper_count - 1, math.floor(along * upper_count / upper_length + 1e-9)))
            underside = (index + 1) * upper_step - min(.15, upper_step / 3)
        elif (upper.get('style') == 'solid'
              or ('style' not in upper and upper.get('src', {}).get('person'))):
            underside = 0
        else:
            # Match the closed flight's clipped soffit in twin_stairs.js.
            underside = max(0, upper_step + pitch * (along + 1/12) - 11/12 * math.hypot(1, pitch))
        tread = lower_base + rise * (i + 1) / count
        headroom = min(headroom, upper_base + underside - tread)
    return headroom


def _stair_path(stair, start, check_pitch=True):
    path = stair.get('path')
    if path is not None:
        problem = stair_path_shape_problem(path)
        if problem:
            return None, problem
    rise = stair['rise_to'] - start
    if rise <= 0:
        return None, 'The stair must reach above its starting level.'
    n = stair.get('risers') or 0
    if n <= 0:
        n = math.ceil(rise / (7.5 / 12))
    if path is None or len(path) < 3:
        return {'flights': [{'leg': 0, 'from': stair['from'], 'to': stair['to'],
                            'length': _path_distance(stair['from'], stair['to']), 'risers': n,
                            'base': start, 'top': stair['rise_to']}], 'landings': []}, None
    half, legs = stair['width']/2, []
    for i, (a, b) in enumerate(zip(path, path[1:])):
        size = _path_distance(a, b)
        direction = [(b[k]-a[k])/size for k in (0, 1)]
        first, last = (0 if i == 0 else half), (0 if i == len(path)-2 else half)
        length = size-first-last
        if length < -1e-6 or (i in (0, len(path)-2) and length <= 1e-6):
            return None, PATH_SHORT
        legs.append({'leg': i, 'from': [a[k]+direction[k]*first for k in (0, 1)],
                     'to': [b[k]-direction[k]*last for k in (0, 1)], 'length': length, 'dir': direction})
    if any(a['length'] <= 1e-6 and b['length'] <= 1e-6 for a, b in zip(legs, legs[1:])):
        return None, PATH_SHORT
    # A switchback's middle leg spans a level half landing, also with a well.
    half_landing = (len(legs) == 3 and sum(legs[0]['dir'][k]*legs[2]['dir'][k] for k in (0,1)) < -1+1e-6)
    flights = [{k:v for k,v in leg.items() if k != 'dir'} for leg in legs
               if leg['length'] > 1e-6 and not (half_landing and leg['leg'] == 1)]
    if n < len(flights):
        return None, PATH_RISERS
    total = sum(f['length'] for f in flights)
    targets = [n*f['length']/total for f in flights]
    shares = [max(1, math.floor(t+1e-9)) for t in targets]
    while sum(shares) < n:
        index = max(range(len(shares)), key=lambda i: (targets[i]-shares[i], -i))
        shares[index] += 1
    while sum(shares) > n:
        index = min((i for i in range(len(shares)) if shares[i] > 1), key=lambda i: (targets[i]-shares[i], -i))
        shares[index] -= 1
    step, used = (stair['rise_to']-start)/n, 0
    for f, share in zip(flights, shares):
        f.update(risers=share, base=start+step*used, top=start+step*(used+share))
        used += share
    landings, raw = [], []
    for i in range(1, len(path)-1):
        d = legs[i-1]['dir']
        at = path[i]
        polygon = [[at[0]+d[0]*u-d[1]*v, at[1]+d[1]*u+d[0]*v]
                   for u,v in [(-half,half),(half,half),(half,-half),(-half,-half)]]
        top = next(f['top'] for f in reversed(flights) if f['leg'] < i)
        raw.append({'polygon':polygon, 'top':top, 'legs':[i-1,i]})
    # Check the unmerged path first: successive zero legs may otherwise hide a crossing.
    pieces = []
    for leg in legs:
        if leg['length'] > 1e-6:
            pieces.append(stair_opening({**stair, 'path':None, 'from':leg['from'], 'to':leg['to']}))
        if leg['leg'] < len(raw):
            pieces.append(raw[leg['leg']]['polygon'])
    if any(_path_overlap(a,b) > 1e-6 for i,a in enumerate(pieces) for b in pieces[i+2:]):
        return None, PATH_CROSS
    if not _stair_outline(stair, pieces):
        return None, 'The stair cannot loop back onto itself.'
    i = 0
    while i < len(raw):
        if i+1 < len(raw) and (legs[i+1]['length'] <= 1e-6 or half_landing):
            direction = legs[i+1]['dir']
            a = [path[i+1][k]-direction[k]*half for k in (0,1)]
            b = [path[i+2][k]+direction[k]*half for k in (0,1)]
            landings.append({'polygon':stair_opening({**stair,'path':None,'from':a,'to':b}),
                             'top':raw[i]['top'], 'legs':[i,i+2]})
            i += 2
        else:
            landings.append(raw[i])
            i += 1
    for f in flights if check_pitch else ():
        rise = f['risers']*step
        if rise > f['length']+1e-9:
            return None, 'Make the stair longer (maximum pitch is 45 degrees).'
        if rise < f['length']*math.tan(math.radians(20))-1e-9:
            return None, 'Make the stair shorter (minimum pitch is 20 degrees).'
    return {'flights':flights, 'landings':landings}, None


def stair_flights(stair, start):
    return _stair_path(stair, start)[0]


def stair_path_problem(stair, start):
    return _stair_path(stair, start)[1]


def stair_footprint(stair, start):
    result = stair_flights(stair, start)
    if result is None:
        return []
    pieces = [(f['leg']*2, stair_opening({**stair, 'path':None, 'from':f['from'], 'to':f['to']})) for f in result['flights']]
    pieces += [(l['legs'][0]*2+1, l['polygon']) for l in result['landings']]
    return [poly for _,poly in sorted(pieces, key=lambda p:p[0])]


def stair_railing(value):
    """Validate a whole railing value, filling only omitted keys."""
    if not isinstance(value, dict) or value.keys() - RAILING_DEFAULTS.keys():
        raise ValueError(RAILING_MESSAGE)
    railing = {**RAILING_DEFAULTS, **value}
    if (not isinstance(railing['look'], str)
            or railing['look'] not in ('posts', 'wood_spindles', 'metal_spindles', 'knee_wall')
            or any(not isinstance(railing[side], str) or railing[side] not in ('auto', 'wall', 'open', 'none')
                   for side in ('left', 'right'))
            or type(railing['guard']) is not bool):
        raise ValueError(RAILING_MESSAGE)
    return railing


def _stair_outline(stair, pieces, inset=0):
    """Square erosion of the rectangle union, mirrored by stairOutline in JS."""
    origin, next_point = stair['path'][:2]
    size = _path_distance(origin, next_point)
    d = [(next_point[k]-origin[k])/size for k in (0, 1)]
    rects = []
    for poly in pieces:
        if len(poly) < 3:
            continue
        local = [[(p[0]-origin[0])*d[0]+(p[1]-origin[1])*d[1],
                  -(p[0]-origin[0])*d[1]+(p[1]-origin[1])*d[0]] for p in poly]
        rects.append([min(p[0] for p in local), min(p[1] for p in local),
                      max(p[0] for p in local), max(p[1] for p in local)])
    def unique(values):
        ordered = sorted(values)
        return [v for i,v in enumerate(ordered) if not i or v-ordered[i-1] > 1e-8]
    xs = unique([v for r in rects for v in (r[0]-inset,r[0]+inset,r[2]-inset,r[2]+inset)])
    ys = unique([v for r in rects for v in (r[1]-inset,r[1]+inset,r[3]-inset,r[3]+inset)])
    cells = set()
    for i in range(len(xs)-1):
        for j in range(len(ys)-1):
            x,y = (xs[i]+xs[i+1])/2, (ys[j]+ys[j+1])/2
            covered = (sum(max(0,min(x+inset,r[2])-max(x-inset,r[0])) *
                           max(0,min(y+inset,r[3])-max(y-inset,r[1])) for r in rects) >= 4*inset*inset*(1-1e-8)
                       if inset > 0 else any(r[0]<x<r[2] and r[1]<y<r[3] for r in rects))
            if covered:
                cells.add((i,j))
    edges = {}
    for i,j in sorted(cells):
        if (i-1,j) not in cells: edges[(i,j)] = (i,j+1)
        if (i,j+1) not in cells: edges[(i,j+1)] = (i+1,j+1)
        if (i+1,j) not in cells: edges[(i+1,j+1)] = (i+1,j)
        if (i,j-1) not in cells: edges[(i+1,j)] = (i,j)
    if not edges:
        return []
    first = at = min(edges)
    ring = []
    while True:
        ring.append(at)
        at = edges.pop(at, None)
        if at is None: return []
        if at == first: break
    if edges:
        return []
    corners = []
    for k,p in enumerate(ring):
        a,b = ring[k-1],ring[(k+1)%len(ring)]
        if (p[0]-a[0])*(b[1]-p[1]) != (p[1]-a[1])*(b[0]-p[0]):
            i,j = p
            corners.append([origin[0]+d[0]*xs[i]-d[1]*ys[j], origin[1]+d[1]*xs[i]+d[0]*ys[j]])
    return corners


def stair_opening(stair, inset=0, cut=None):
    if len(stair.get('path') or ()) >= 3:
        resolved = _stair_path(stair, cut['start'] if cut else min(0, stair['rise_to']-1), False)[0]
        if not resolved:
            return []
        ordered = [(f['leg']*2, f, None) for f in resolved['flights']]
        ordered += [(l['legs'][0]*2+1, None, l) for l in resolved['landings']]
        pieces, needed = [], not cut or stair.get('opening') != 'headroom'
        for _,f,l in sorted(ordered, key=lambda p:p[0]):
            if f:
                if not needed and cut and f['top']+HEADROOM_FT+FLOOR_SLAB_FT <= cut['elevation']:
                    continue
                piece = stair_opening({**stair, 'path':None, 'from':f['from'], 'to':f['to'],
                                       'risers':f['risers'], 'rise_to':f['top']},
                                      cut={**cut, 'start':f['base']} if not needed and cut else None)
                if piece:
                    needed = True
                    pieces.append(piece)
            elif needed or l['top']+HEADROOM_FT+FLOOR_SLAB_FT > cut['elevation']:
                needed = True
                pieces.append(l['polygon'])
        return _stair_outline(stair, pieces, inset)
    dx, dy = (stair['to'][i] - stair['from'][i] for i in (0, 1))
    run = math.hypot(dx, dy)
    rise = stair['rise_to'] - cut['start'] if cut else 0
    u0 = 0
    if stair.get('opening') == 'headroom' and cut and run > 0 and rise > 0 and stair.get('risers', 0) > 0:
        step, pitch = rise / stair['risers'], rise / run
        nosing = 1 / 12 if stair.get('style') == 'closed' else 0
        u0 = max(0, min(run, (cut['elevation'] - FLOOR_SLAB_FT - HEADROOM_FT - cut['start'] - step) / pitch - nosing))
    if not (run - u0 > 2 * inset and stair['width'] > 2 * inset):
        return []
    nx, ny = -dy / run * (stair['width'] / 2 - inset), dx / run * (stair['width'] / 2 - inset)
    a = [stair['from'][0] + dx / run * (u0 + inset), stair['from'][1] + dy / run * (u0 + inset)]
    b = [stair['to'][0] - dx / run * inset, stair['to'][1] - dy / run * inset]
    return [[a[0] + nx, a[1] + ny], [b[0] + nx, b[1] + ny],
            [b[0] - nx, b[1] - ny], [a[0] - nx, a[1] - ny]]


def pair_blocked(building, stair, other, rule):
    from services.twin_model import _overlap
    if stair['id'] == other['id'] or any(s.get('state') in ('ghost', 'proposal') for s in (stair, other)):
        return False
    levels = {l['id']: l['elevation'] for l in building['levels']}
    start, below = levels.get(stair['level']), levels.get(other['level'])
    if start is None or below is None or not below < start <= other['rise_to']:
        return False
    holes = [stair_opening(other, cut={'start': below, 'elevation': start})]
    if not any(holes):
        return False
    if rule == 'solid':
        if stair.get('style', 'solid') != 'solid':
            return False
        footprints = stair_footprint(stair, start)
    else:
        resolved = stair_flights(stair, start)
        if not resolved:
            return False
        flight = resolved['flights'][0]
        first = {**stair, 'path':None, 'from':flight['from'], 'to': [flight['from'][i] +
                 (flight['to'][i] - flight['from'][i]) / flight['risers'] for i in (0, 1)]}
        footprints = [stair_opening(first)]
    return any(poly and hole and _overlap(poly, hole) > 1e-6 for poly in footprints for hole in holes)


def stacking_problem(building, previous=None):
    old = {s['id']: s for s in (previous or {}).get('stairs', [])}

    def unchanged(stair):
        before = old.get(stair['id'])
        if before is None:
            return False
        def geometry(b, s):
            return [s.get(k) for k in ('level', 'from', 'to', 'width', 'rise_to', 'risers', 'path')] + [
                s.get('style', 'solid'), s.get('opening', 'full'), s.get('state', 'settled'),
                next((l['elevation'] for l in b['levels'] if l['id'] == s['level']), None)]
        return geometry(building, stair) == geometry(previous, before)

    for rule, message in (('solid', SOLID_ABOVE), ('foot', FOOT_OVER)):
        for stair in building.get('stairs', []):
            for other in building.get('stairs', []):
                if not pair_blocked(building, stair, other, rule):
                    continue
                # Like the local wall check, an already broken pair does not
                # block unrelated edits to an older plan.
                if (unchanged(stair) and unchanged(other)
                        and pair_blocked(previous, old[stair['id']], old[other['id']], rule)):
                    continue
                return message
    return None
