"""Terrain invariants shared by reads and connected-model operations."""
import math
from services import twin_pad_surface
from services.twin_grade_marks import apply_grade_marks


def number(v):
    return type(v) in (int, float) and -1e5 <= v <= 1e5 and math.isfinite(v)


def cross(a, b, c):
    return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])


def intersects(a, b, c, d):
    def on(a, b, p):
        return abs(cross(a, b, p)) < 1e-8 and all(min(a[i], b[i])-1e-8 <= p[i] <= max(a[i], b[i])+1e-8 for i in (0, 1))
    return (cross(a, b, c)*cross(a, b, d) < 0 and cross(c, d, a)*cross(c, d, b) < 0
            or any((on(a, b, c), on(a, b, d), on(c, d, a), on(c, d, b))))


def segment_intersection(a, b, c, d):
    """Point crossing, matching twin_ground.segmentIntersection (parallel -> None)."""
    v, w, q = ([end[i] - start[i] for i in (0, 1)] for start, end in ((a, b), (c, d), (a, c)))
    den = cross([0, 0], v, w)
    if abs(den) < 1e-10:
        return None
    t, u = cross([0, 0], q, w) / den, cross([0, 0], q, v) / den
    return [a[i] + t*v[i] for i in (0, 1)] if 0 <= t <= 1 and 0 <= u <= 1 else None


def pad_error(pad):
    from services import twin_plan
    poly = pad.get('polygon')
    if not twin_plan._polygon(poly) or len(poly) > 200:
        return 'Draw a pad with 3 to 200 corners.'
    if any(not number(v) for p in poly for v in p):
        return 'Use finite lot coordinates within 100000 feet.'
    for i, a in enumerate(poly):
        b = poly[(i+1) % len(poly)]
        if math.dist(a, b) < 1e-6:
            return 'Pad corners must be distinct.'
        for j in range(i+1, len(poly)):
            if j == i+1 or i == 0 and j == len(poly)-1:
                continue
            if intersects(a, b, poly[j], poly[(j+1) % len(poly)]):
                return 'Pad edges cannot cross.'
    if abs(sum(cross([0, 0], a, poly[(i+1) % len(poly)]) for i, a in enumerate(poly))) < 1e-6:
        return 'A pad must enclose an area.'
    if not number(pad.get('height')) or not -50 <= pad['height'] <= 50:
        return 'Choose a pad height from -50 to 50 feet.'
    pad.setdefault('blend', 6)
    if not number(pad['blend']) or not 0 <= pad['blend'] <= 50:
        return 'Choose a blend from 0 to 50 feet.'
    if error := twin_pad_surface.slope_error(pad):
        return error
    pad.setdefault('edges', [{'edge': 'slope'} for _ in poly])
    if (not isinstance(pad['edges'], list) or len(pad['edges']) != len(poly)
            or any(not isinstance(e, dict) or e.get('edge') not in ('sharp', 'slope') for e in pad['edges'])):
        return 'Choose slope or sharp for each pad edge.'

    def dimensions(value, specs):
        for key, default, low, high in specs:
            if default is None:
                if key not in value:
                    continue
            else:
                value.setdefault(key, default)
            if not number(value[key]) or not low <= value[key] <= high:
                return f'Choose {key} from {low} to {high} inches.'

    def materials(value, allowed):
        if 'materials' not in value:
            return None
        from services.twin_library import normalize_material_slot
        slots = value['materials']
        if not isinstance(slots, dict) or set(slots) - allowed:
            return 'Choose null or a Library material for each pad edge material slot.'
        try:
            slots = {key: normalize_material_slot(ref) for key, ref in slots.items()}
        except ValueError:
            return 'Choose null or a Library material for each pad edge material slot.'
        slots = {key: ref for key, ref in slots.items() if ref is not None}
        value['materials'] = slots
        if not slots:
            value.pop('materials')

    for edge in pad['edges']:
        if 'wall' in edge and 'stair' in edge:
            return 'Choose either a wall or a stair for each pad edge.'
        if edge['edge'] == 'slope':
            edge.pop('wall', None)
            edge.pop('stair', None)
            continue
        kind = 'wall' if 'wall' in edge else 'stair' if 'stair' in edge else None
        if kind is None:
            continue
        value = edge[kind]
        if not isinstance(value, dict):
            return 'Choose valid pad edge settings.'
        if kind == 'wall':
            if 'top' in value and value['top'] not in ('follow', 'stepped'):
                return 'Choose follow or stepped for the retaining wall top.'
            if value.get('material') not in ('stone', 'block', 'concrete', 'brick', 'timber'):
                return 'Choose stone, block, concrete, brick or timber for the retaining wall.'
            error = dimensions(value, [('thickness_in', 8, 4, 24), ('above_in', 0, 0, 36)])
            if 'cap' in value:
                if not isinstance(value['cap'], dict):
                    return 'Choose valid wall cap settings.'
                error = error or dimensions(value['cap'], [('thickness_in', 2, 1, 8), ('overhang_in', 1, 0, 6)])
        else:
            error = dimensions(value, [('riser_in', 7, 4, 8), ('tread_in', 11, 9, 24), ('above_in', None, 0, 36)])
            value.setdefault('treads', True)
            if type(value['treads']) is not bool:
                return 'Choose whether to add stair treads.'
        error = error or materials(value, {'face', 'cap'} if kind == 'wall' else {'riser', 'tread'})
        if error:
            return error
        if 'rail' in value:
            rail = value['rail']
            if not isinstance(rail, dict) or rail.get('style') not in ('pickets', 'cable', 'panel'):
                return 'Choose pickets, cable or panel for the railing.'
            error = dimensions(rail, [('height_in', 36, 24, 48)]) or materials(rail, {'rail'})
            if error:
                return error
    return None


def _foundation_materials_error(value):
    from services.twin_library import normalize_material_slot
    if 'materials' not in value:
        return None
    slots = value['materials']
    if not isinstance(slots, dict) or set(slots) - {'slab'}:
        return 'Choose a foundation slab material slot.'
    try:
        ref = normalize_material_slot(slots.get('slab'))
    except ValueError as error:
        return f'Foundation slab material: {error}'
    if ref is None:
        value.pop('materials')
    else:
        value['materials'] = {'slab': ref}
    return None


def foundation_error(value):
    if not isinstance(value, dict) or value.get('mode') not in ('auto', 'fixed'):
        return 'Choose Auto or Fixed for the foundation.'
    for field, default, low, high in (('offset_ft', 0, -50, 50), ('thickness_ft', 1, 0, 50)):
        value.setdefault(field, default)
        if not number(value[field]) or not low <= value[field] <= high:
            return f'Choose {field} from {low} to {high} feet.'
    return _foundation_materials_error(value)


def normalize_foundation(building, notes):
    value = building.setdefault('foundation', {'mode': 'fixed', 'offset_ft': 0, 'thickness_ft': 1})
    if isinstance(value, dict) and (error := _foundation_materials_error(value)):
        value.pop('materials', None)
        notes.append('Reset foundation materials: ' + error)
    error = foundation_error(value)
    if error:
        building['foundation'] = {'mode': 'fixed', 'offset_ft': 0, 'thickness_ft': 1}
        notes.append('Defaulted invalid foundation: ' + error)
    if not number(building.get('base', 0)) or not -50 <= building.get('base', 0) <= 50:
        building['base'] = 0


def footprint(b):
    levels = sorted(b.get('levels', []), key=lambda l: l['elevation'])
    poly = levels[0].get('outline', []) if levels else []
    if not poly:
        points = [p for r in b.get('rooms', []) for p in r.get('polygon', [])]
        joints = {j['id']: j['at'] for j in b.get('joints', [])}
        points += [p for w in b.get('walls', []) for p in
                   ([w['from'], w['to']] if 'from' in w else [joints[j] for j in w.get('joints', [])])]
        if not points:
            return []
        x0, y0 = [min(p[i] for p in points) for i in (0, 1)]
        x1, y1 = [max(p[i] for p in points) for i in (0, 1)]
        poly = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    a, pos = math.radians(b.get('rotation', 0)), b.get('position', [0, 0])
    return [[pos[0]+p[0]*math.cos(a)-p[1]*math.sin(a), pos[1]+p[0]*math.sin(a)+p[1]*math.cos(a)] for p in poly]


def nearest_point(p, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    length2 = dx*dx+dy*dy
    t = min(1, max(0, ((p[0]-a[0])*dx+(p[1]-a[1])*dy)/length2)) if length2 else 0
    return [a[0]+t*dx, a[1]+t*dy]


def mark_footprint_samples(poly, marks):
    """Authored peaks and nearest blend contacts; mirrored by footprintGround."""
    samples = []
    for mark in marks or ():
        reach = max(mark['blends'])
        for p in mark['points']:
            if inside(poly, p):
                samples.append(p)
            for c, d in zip(poly, poly[1:]+poly[:1]):
                q = nearest_point(p, c, d)
                if math.dist(p, q) <= reach:
                    samples.append(q)
        for a, b in zip(mark['points'], mark['points'][1:]):
            for c, d in zip(poly, poly[1:]+poly[:1]):
                q = nearest_point(c, a, b)
                if math.dist(c, q) <= reach:
                    samples.append(c)
                    if inside(poly, q):
                        samples.append(q)
                hit = segment_intersection(a, b, c, d)
                if hit is not None:
                    samples.append(hit)
    return samples


def crossing_error(model):
    site = model.get('site', {})
    pads, marks = site.get('terraces', []), site.get('grade_marks')
    if not pads and not marks:
        return None
    for b in model.get('buildings', []):
        if b.get('foundation', {}).get('mode') == 'auto':
            continue
        if (b.get('base', 0) >= 0 and all(twin_pad_surface.height_range(p)[1] <= b.get('base', 0) for p in pads)
                and all(max(m['heights']) <= b.get('base', 0) for m in marks or ())):
            continue
        poly = footprint(b)
        if len(poly) < 3:
            continue
        # Check the actual surface, including blend bands and later-pad
        # precedence. A fixed plinth handles lower ground, never ground which
        # cuts above its top. Auto deliberately follows the highest sample.
        candidates = list(poly)
        for i, p in enumerate(poly):
            q = poly[(i+1) % len(poly)]
            count = max(1, math.ceil(math.dist(p, q)))
            candidates += [[p[k]+(q[k]-p[k])*j/count for k in (0, 1)] for j in range(count)]
        x0, y0 = [min(p[i] for p in poly) for i in (0, 1)]
        x1, y1 = [max(p[i] for p in poly) for i in (0, 1)]
        for x in range(math.floor(x0), math.ceil(x1)+1):
            for y in range(math.floor(y0), math.ceil(y1)+1):
                if inside(poly, [x, y]):
                    candidates.append([x, y])
        candidates += [p for pad in pads for p in pad['polygon'] if inside(poly, p)]
        candidates += mark_footprint_samples(poly, marks)
        for pad in pads:
            for i, a in enumerate(pad['polygon']):
                z = pad['polygon'][(i+1) % len(pad['polygon'])]
                for j, c in enumerate(poly):
                    d = poly[(j+1) % len(poly)]
                    v, w = [z[k]-a[k] for k in (0, 1)], [d[k]-c[k] for k in (0, 1)]
                    den = v[0]*w[1]-v[1]*w[0]
                    if abs(den) < 1e-10:
                        continue
                    delta = [c[k]-a[k] for k in (0, 1)]
                    t, u = (delta[0]*w[1]-delta[1]*w[0])/den, (delta[0]*v[1]-delta[1]*v[0])/den
                    if 0 <= t <= 1 and 0 <= u <= 1:
                        candidates.append([a[k]+t*v[k] for k in (0, 1)])
        for p in candidates:
            if ground_at(pads, p, marks) > b.get('base', 0)+1e-6:
                return ('That ground cuts through a fixed building. Choose Auto foundation or raise its fixed base first.' if marks and ground_at(pads, p) <= b.get('base', 0)+1e-6 else
                        'That pad cuts through a fixed building. Choose Auto foundation or raise its fixed base first.')
    return None


def distance(p, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    length = dx*dx+dy*dy
    t = min(1, max(0, ((p[0]-a[0])*dx+(p[1]-a[1])*dy)/length)) if length else 0
    return math.hypot(p[0]-a[0]-t*dx, p[1]-a[1]-t*dy)


def inside(poly, p):
    result = False
    for i, a in enumerate(poly):
        b = poly[(i+1) % len(poly)]
        if distance(p, a, b) < 1e-9:
            return True
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < (b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1])+a[0]:
            result = not result
    return result


def ground_at(pads, p, marks=None):
    def smooth(t):
        t = min(1, max(0, t))
        return t*t*(3-2*t)

    height = 0
    for pad in pads:
        poly = pad['polygon']
        if inside(poly, p):
            height = twin_pad_surface.surface_at(pad, p)
            continue
        blend = twin_pad_surface.max_blend(pad)
        if not blend:
            continue
        ds = [distance(p, a, poly[(i+1) % len(poly)]) for i, a in enumerate(poly)]
        edges = pad.get('edges', [{'edge': 'slope'}]*len(poly))
        nearest = min((i for i in range(len(poly)) if edges[i]['edge'] != 'sharp'), key=ds.__getitem__, default=None)
        d = ds[nearest] if nearest is not None else math.inf
        if d >= blend:
            continue
        if pad.get('rise_ft') or pad.get('blends'):
            total = weighted = weight = 0.0
            boundary, boundary_height = math.inf, 0
            for i, a in enumerate(poly):
                if edges[i]['edge'] == 'sharp' or ds[i] >= blend:
                    continue
                b = poly[(i+1) % len(poly)]
                dx, dy = b[0]-a[0], b[1]-a[1]
                length2 = dx*dx+dy*dy
                t = min(1, max(0, ((p[0]-a[0])*dx+(p[1]-a[1])*dy)/length2)) if length2 else 0
                h, width = twin_pad_surface.edge_at(pad, i, t)
                di = ds[i]
                if di >= width:
                    continue
                w = smooth(1-di/width)
                weight = max(weight, w)
                if di < 1e-9:
                    if di < boundary:
                        boundary, boundary_height = di, h
                else:
                    u = (w/di)**2
                    total += u
                    weighted += u*h
            if not weight:
                continue
            target = boundary_height if boundary < math.inf else weighted/total
        else:
            target = pad['height']
            weight = smooth(1-d/blend)
        winding = 1 if sum(cross([0, 0], a, poly[(i+1) % len(poly)]) for i, a in enumerate(poly)) > 0 else -1
        for i, a in enumerate(poly):
            if edges[i]['edge'] != 'sharp':
                continue
            b = poly[(i+1) % len(poly)]
            inward = winding*cross(a, b, p)/math.dist(a, b)
            # Match twin_ground.js: a continuous sharp-corner taper which
            # reaches full weight at slope boundaries, even on concave pads.
            clearance = max(0, inward) + max(0, ds[i]-d)
            weight *= smooth(clearance/d)
        height += weight*(target-height)
    return apply_grade_marks(marks, p, height) if marks else height


def marks_reach_edge(marks, pad, edge_index):
    """Cheap conservative reach screen, mirrored by marksReachEdge."""
    a, b = pad['polygon'][edge_index], pad['polygon'][(edge_index+1) % len(pad['polygon'])]
    for mark in marks or ():
        reach = max(mark['blends'])
        if all(min(p[j] for p in mark['points'])-reach <= max(a[j], b[j])+1e-5
               and max(p[j] for p in mark['points'])+reach >= min(a[j], b[j])-1e-5 for j in (0, 1)):
            return True
    return False


def _wall_samples(pads, pad, edge_index, marks):
    """Body cuts and their one-sided ground heights, in rendered order."""
    poly = pad['polygon']
    a, b = poly[edge_index], poly[(edge_index+1) % len(poly)]
    length = math.hypot(b[0]-a[0], b[1]-a[1])
    left = [-(b[1]-a[1])/length, (b[0]-a[0])/length]

    def sides(t):
        point = [a[j] + (b[j]-a[j])*t for j in (0, 1)]
        return [ground_at(pads, [point[j]+sign*left[j]*1e-5 for j in (0, 1)], marks) for sign in (-1, 1)]

    def difference(t):
        right, left = sides(t)
        return left-right

    cuts = [0, 1]
    d = 1
    while d < length:
        cuts.append(d/length)
        d += 1
    for layer in pads:
        for i, c in enumerate(layer['polygon']):
            hit = segment_intersection(a, b, c, layer['polygon'][(i+1) % len(layer['polygon'])])
            if hit is not None:
                cuts.append(math.hypot(hit[0]-a[0], hit[1]-a[1])/length)
    cuts.sort()
    crossings = []
    for lo, hi in zip(cuts, cuts[1:]):
        if hi-lo < 1e-8:
            continue
        epsilon = min(1e-7, (hi-lo)*1e-5)
        first = difference(lo+epsilon)
        if first*difference(hi-epsilon) >= 0:
            continue
        for _ in range(32):
            mid = (lo+hi)/2
            if first*difference(mid) > 0:
                lo = mid
            else:
                hi = mid
        crossings.append((lo+hi)/2)
    cuts = sorted(cuts+crossings)
    pairs = []
    for lo, hi in zip(cuts, cuts[1:]):
        if hi-lo < 1e-8:
            continue
        epsilon = min(1e-7, (hi-lo)*1e-5)
        pairs.append((lo, hi, sides(lo+epsilon), sides(hi-epsilon)))
    return pairs


def wall_top_segments(pads, pad, edge_index, marks=None):
    """Marked follow snap hosts use the same linear spans as the wall body."""
    wall = pad.get('edges', [])[edge_index].get('wall', {})
    if wall.get('top') == 'stepped' or not marks_reach_edge(marks, pad, edge_index):
        return None
    poly = pad['polygon']
    a, b = poly[edge_index], poly[(edge_index+1) % len(poly)]
    above = wall.get('above_in', 0)/12
    return [tuple([*[a[j]+(b[j]-a[j])*t for j in (0, 1)], max(values)+above]
                  for t, values in ((lo, at_p), (hi, at_q)))
            for lo, hi, at_p, at_q in _wall_samples(pads, pad, edge_index, marks)]


def wall_top(pads, pad, edge_index, t=0, marks=None):
    """Wall top without cap, matching rendered spans near marks, legacy elsewhere."""
    edges = pad.get('edges') or []
    wall = edges[edge_index].get('wall', {}) if edge_index < len(edges) else {}
    above = wall.get('above_in', 0)/12
    if wall.get('top') == 'stepped':
        return max(max(*at_p, *at_q) for _, _, at_p, at_q in _wall_samples(pads, pad, edge_index, marks))+above
    if marks_reach_edge(marks, pad, edge_index):
        pairs = _wall_samples(pads, pad, edge_index, marks)
        for lo, hi, at_p, at_q in pairs:
            u = (t-lo)/(hi-lo)
            if u <= 1+1e-8:
                return max(at_p)+min(1, max(0, u))*(max(at_q)-max(at_p))+above
        return max(pairs[-1][3])+above
    return twin_pad_surface.edge_at(pad, edge_index, t)[0]+above


def validate_reads(buildings, site, notes):
    # Validate marks first, including their blend from otherwise valid pads.
    if site.get('grade_marks'):
        def dropped_mark(mark, error):
            x, y = mark['points'][0]
            where = 'at' if mark['kind'] == 'point' else 'from'
            notes.append(f"Dropped elevation {mark['kind']} {where} ({x:.1f}, {y:.1f}): {error}")

        kept_marks = []
        for mark in site['grade_marks']:
            error = crossing_error({'buildings': buildings, 'site': {'grade_marks': [mark]}})
            if error:
                dropped_mark(mark, error)
            else:
                kept_marks.append(mark)
        # Individually safe blend bands can accumulate above a fixed base.
        # Remove the latest marks until the remaining prefix is safe on its own.
        while kept_marks:
            error = crossing_error({'buildings': buildings, 'site': {'grade_marks': kept_marks}})
            if not error:
                break
            dropped_mark(kept_marks.pop(), error)
        site['grade_marks'] = kept_marks
        pads = site.get('terraces', [])
        if not crossing_error({'buildings': buildings, 'site': {'terraces': pads}}):
            # Datum-only checks miss a safe mark pushing a safe pad above a base.
            # Remove individual offenders first, keeping later unrelated marks.
            if crossing_error({'buildings': buildings, 'site': {'terraces': pads, 'grade_marks': kept_marks}}):
                safe_marks = []
                for mark in kept_marks:
                    error = crossing_error({'buildings': buildings, 'site': {'terraces': pads, 'grade_marks': [mark]}})
                    if error:
                        dropped_mark(mark, error)
                    else:
                        safe_marks.append(mark)
                kept_marks = site['grade_marks'] = safe_marks
            # Remaining marks may still accumulate; keep a safe prefix.
            while kept_marks:
                error = crossing_error({'buildings': buildings, 'site': {'terraces': pads, 'grade_marks': kept_marks}})
                if not error:
                    break
                dropped_mark(kept_marks.pop(), error)
    if not crossing_error({'buildings': buildings, 'site': site}):
        return
    kept = []
    for pad in site.get('terraces', []):
        error = crossing_error({'buildings': buildings, 'site': {'terraces': kept + [pad], 'grade_marks': site.get('grade_marks')}})
        if error:
            notes.append('Dropped pad: ' + error)
        else:
            kept.append(pad)
    site['terraces'] = kept
