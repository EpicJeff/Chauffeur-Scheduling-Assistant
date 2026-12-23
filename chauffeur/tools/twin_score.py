"""Deterministic offline shell scorecard. Coordinates and tolerances are feet.

Roof model: reuse twin_roof_issues._planes, the Python mirror of twin_roof.js.
A section is the minimum of its signed side planes on its overhung rectangle;
the visible surface is the maximum of all covering sections, including dormers.
Gables have two slopes, hips four (with per-end overrides), sheds one, flats
one horizontal plane. A clipped end is an end slope raised by 2/3 ridge rise.
Gambrel breaks and per-side pitches are handled by the same shared helper.
Schema-3 dormers become cross-gable sections through the app's flatten helper.
Roof frames are applied before the building fit, never reduced to bounding boxes.

Fit rotation is CLOCKWISE, mapping generated LOT coordinates onto hand LOT
coordinates. Miss positions are in the hand building's local frame, after fit.
No storage services, model providers, or live house state are accessed.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
import math
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import twin_model, twin_model_bridge, twin_plan, twin_place
from services.twin_model_supports import frame_point
from services.twin_roof_issues import _planes
from services.twin_stairs import _stair_path, stair_opening

EPS = 1e-8
BARS = dict(levels=1., outline=.95, exterior_walls=.90, interior_walls=.80,
            openings=.85, rooms=.85, roofs=.90, dormers=1., porches=.85,
            stairs=1., placement=1.)


def _live(value):
    """Remove ghost pieces before normalization or derivation can use them."""
    if isinstance(value, list):
        return [_live(v) for v in value if not isinstance(v, dict) or v.get('state') != 'ghost']
    if isinstance(value, dict):
        return {k: (None if isinstance(v, dict) and v.get('state') == 'ghost' else _live(v))
                for k, v in value.items()}
    return value


def _plan(value):
    if not isinstance(value, dict):
        raise ValueError('expected a house document or plan object')
    raw = _live(deepcopy(value.get('model', value)))
    if not isinstance(raw, dict):
        raise ValueError('the house model must be an object')
    place = {b['id']: b for b in (((value.get('state') or {}).get('place') or {}).get('buildings') or [])}
    for i, b in enumerate(raw.get('buildings', [])):
        b.setdefault('id', f'building:{i+1}')
        for key in ('name', 'kind'):
            if key in place.get(b['id'], {}):
                b[key] = place[b['id']][key]
        b.setdefault('kind', twin_place._ID_KINDS.get(b['id'], 'other'))
    if raw.get('schema') == twin_model.SCHEMA:
        raw = twin_model_bridge.flatten(raw)
        for b in raw['buildings']:
            ceilings = {l['id']: l.get('ceiling', 9) for l in b['levels']}
            for w in b.get('walls', []):
                w.setdefault('height', ceilings.get(w.get('level'), 9))
    return twin_plan.normalize(raw)


def _turn(p, degrees):
    a = math.radians(degrees)
    c, s = math.cos(a), math.sin(a)
    return [c*p[0]-s*p[1], s*p[0]+c*p[1]]


def _add(a, b):
    return [a[i]+b[i] for i in (0, 1)]


def _sub(a, b):
    return [a[i]-b[i] for i in (0, 1)]


def _lot(b, p):
    return _add(_turn(p, b.get('rotation', 0)), b.get('position', [0, 0]))


def _local(b, p):
    return _turn(_sub(p, b.get('position', [0, 0])), -b.get('rotation', 0))


def _area(poly):
    return twin_model._area(poly) if len(poly) >= 3 else 0.


def _centre(poly):
    return twin_model._centroid(poly)


def _nearly_square_rectangle(outline):
    corners = twin_place.clean_outline(outline)
    if len(corners) != 4:
        return False
    edges = [_sub(b, a) for a, b in zip(corners, corners[1:] + corners[:1])]
    lengths = [math.hypot(*edge) for edge in edges]
    return (min(lengths) > EPS and max(lengths) - min(lengths) < 1.5
            and all(abs(math.fsum(x * y for x, y in zip(a, b))) <= .035 * lengths[i] * lengths[(i + 1) % 4]
                    for i, (a, b) in enumerate(zip(edges, edges[1:] + edges[:1]))))


def _iou(a, b):
    if not a or not b:
        return 0.
    overlap = twin_model._overlap(a, b)
    union = _area(a)+_area(b)-overlap
    return min(1., max(0., overlap/union)) if union > EPS else 0.


def _levels(b):
    return sorted(b.get('levels', []), key=lambda l: (l['elevation'], l['id']))


def _l1(b):
    levels = _levels(b)
    # L1 means the first above-ground floor; a basement must not own placement.
    return next((l for l in levels if l['elevation'] >= -EPS), levels[0] if levels else {})


def _fit(g, h):
    gp = _l1(g).get('outline') or []
    hp = _l1(h).get('outline') or []
    hint = (g.get('rotation', 0)-h.get('rotation', 0)) % 360
    gc, hc = _centre(gp), _centre(hp)
    if not gp or not hp:
        angle, offset, residual = 0., [0., 0.], 1.
    else:
        def candidate(angle, dx=0., dy=0.):
            offset = _add(_sub(hc, _turn(gc, -angle)), [dx, dy])
            poly = [_add(_turn(p, -angle), offset) for p in gp]
            # Areas are invariant under rigid motion; minimizing 1-IoU also
            # minimizes symmetric difference. Prefer no local reframe on ties.
            residual = 1-_iou(poly, hp)
            distance = abs((angle+180) % 360-180)
            return (round(residual, 12), distance, abs(dx)+abs(dy), angle % 360,
                    offset, residual)
        best = min(candidate(a) for a in (0, 90, 180, 270))
        coarse = best[3]
        for da in (-2, -1, -.5, 0, .5, 1, 2):
            for dx in (-1, -.5, 0, .5, 1):
                for dy in (-1, -.5, 0, .5, 1):
                    row = candidate(coarse+da, dx, dy)
                    if row[:4] < best[:4]:
                        best = row
        # Refine the coarse winner on a deterministic shrinking pattern.
        # Retain the centroid-relative shifts (offset itself changes with angle).
        base = _sub(hc, _turn(gc, -best[3]))
        x, y = _sub(best[4], base)
        step = .25
        while step >= 1/64:
            for _ in range(64):  # Bound moves even on pathological outlines.
                winner, move = best, (0, 0)
                for da in (-step, 0, step):
                    for dx in (-step, 0, step):
                        for dy in (-step, 0, step):
                            if da == dx == dy == 0:
                                continue
                            row = candidate(best[3]+da, x+dx, y+dy)
                            # Rounded ties still prefer the smaller reframe;
                            # never trade even a tiny raw residual increase.
                            if row[:4] < winner[:4] and row[5] <= best[5]:
                                winner, move = row, (dx, dy)
                if winner is best:
                    break
                best = winner
                x, y = x+move[0], y+move[1]
            step /= 2
        angle, offset, residual = best[3:]
    def forward(p):
        return _add(_turn(p, -angle), offset)
    def inverse(p):
        return _turn(_sub(p, offset), angle)
    lot_angle = (hint+angle) % 360
    lot_offset = _sub(_lot(h, offset), _turn(g.get('position', [0, 0]), -lot_angle))
    return dict(rotation=lot_angle, offset=lot_offset, residual=residual,
                residual_metric='1 - L1 outline IoU', rotation_convention='clockwise in lot frame',
                available=bool(gp and hp)), forward, inverse


def _record(piece, position=None, **fields):
    p = dict(piece)
    p.update(fields)
    p['_position'] = list(position if position is not None else piece.get('position', [0, 0]))
    return p


def _miss(piece, side, others, used_other, near=None, explain=None):
    distances = [math.dist(piece['_position'], p['_position']) for p in others]
    reason = 'no eligible one-to-one match'
    if near is not None and explain is not None:
        # Always describe values generated-first, even for a hand-side miss.
        candidates = [('_level' in piece and piece['_level'] != p.get('_level'), d, i,
                       (piece, p) if side == 'generated' else (p, piece))
                      for i, (d, p) in enumerate(zip(distances, others))
                      if not ('_level' in piece and piece['_level'] != p.get('_level') and i in used_other)
                      if near(*((piece, p) if side == 'generated' else (p, piece)))]
        if candidates:
            _, _, _, (g, h) = min(candidates, key=lambda c: c[:3])
            reason = '; '.join(explain(g, h)) or 'eligible candidate already used by one-to-one match'
    return dict(id=piece.get('id', '?'), side=side, position=piece['_position'],
                nearest_distance=min(distances) if distances else None,
                reason=reason)


def _field_errors(g, h, tolerances):
    def value(key, row):
        return format(row.get(key, 0), 'g') if key == 'risers' else str(float(row.get(key, 0)))
    return [f'{key} {value(key, g)} vs {value(key, h)}'
            for key, tolerance in tolerances.items()
            if abs(g.get(key, 0)-h.get(key, 0)) > tolerance+EPS]


def _level_errors(g, h):
    return [f"level {g.get('_level_name', g.get('level'))} vs {h.get('_level_name', h.get('level'))}"] if g['_level'] != h['_level'] else []


def _distance_errors(g, h, tolerance):
    d = math.dist(g['_position'], h['_position'])
    return [f'distance {d:.3f} ft > {tolerance:.3f} ft'] if d > tolerance+EPS else []


def _near(g, h, tolerance):
    return math.dist(g['_position'], h['_position']) <= 2*tolerance+EPS


def _prf(matches, generated, hand):
    precision = matches/generated if generated else (1. if not hand else 0.)
    recall = matches/hand if hand else 1.
    f1 = 2*precision*recall/(precision+recall) if precision+recall else 0.
    return dict(precision=precision, recall=recall, f1=f1)


def _match(gs, hs, quality, bar, worst, all_found=False, *, near=None, explain=None,
           maximize_count=False):
    """Strongest eligible pair first, with IDs as tie-breakers."""
    # near only selects counterparts for miss diagnostics.
    candidates = []
    for i, g in enumerate(gs):
        for j, h in enumerate(hs):
            q = quality(g, h)
            if q is not None:
                # Without unique IDs the tie-break depends on input order.
                candidates.append((-q, str(g.get('id', i)), str(h.get('id', j)), i, j))
    used_g, used_h, pairs = set(), set(), []
    candidates.sort()
    for _, _, _, i, j in candidates:
        if i not in used_g and j not in used_h:
            used_g.add(i)
            used_h.add(j)
            pairs.append((i, j))
    if maximize_count:
        by_generated = [[] for _ in gs]
        for _, _, _, i, j in candidates:
            by_generated[i].append(j)
        by_hand = {j: i for i, j in pairs}

        def augment(i, seen):
            for j in by_generated[i]:
                if j in seen:
                    continue
                seen.add(j)
                if j not in by_hand or augment(by_hand[j], seen):
                    by_hand[j] = i
                    return True
            return False

        for i in sorted(range(len(gs)), key=lambda i: str(gs[i].get('id', i))):
            if i not in used_g:
                augment(i, set())
        pairs = sorted(((i, j) for j, i in by_hand.items()),
                       key=lambda pair: (str(gs[pair[0]].get('id', pair[0])), str(hs[pair[1]].get('id', pair[1]))))
        used_g, used_h = {i for i, _ in pairs}, set(by_hand)
    misses = [_miss(p, side, other, used_other, near, explain) for side, rows, used, other, used_other in
              (('hand', hs, used_h, gs, used_g), ('generated', gs, used_g, hs, used_h))
              for i, p in enumerate(rows) if i not in used]
    misses.sort(key=lambda p: (-(p['nearest_distance'] if p['nearest_distance'] is not None else 1e30),
                               p['side'] != 'hand', str(p['id'])))
    stats = _prf(len(pairs), len(gs), len(hs))
    metric = stats['recall'] if all_found else stats['f1']
    return dict(**stats, metric=metric, metric_name='recall' if all_found else 'F1',
                bar=bar, **{'pass': metric+EPS >= bar}, matched=len(pairs),
                generated=len(gs), hand=len(hs), worst=misses[:worst]), pairs


def _line_measure(g, h):
    a, b, c, d = g['from'], g['to'], h['from'], h['to']
    length, other = math.dist(a, b), math.dist(c, d)
    if min(length, other) <= EPS:
        return None
    u, v = [(b[i]-a[i])/length for i in (0, 1)], [(d[i]-c[i])/other for i in (0, 1)]
    distance = max(*(abs((p[0]-a[0])*u[1]-(p[1]-a[1])*u[0]) for p in (c, d)),
                   *(abs((p[0]-c[0])*v[1]-(p[1]-c[1])*v[0]) for p in (a, b)))
    lo, hi = sorted(sum((p[i]-a[i])*u[i] for i in (0, 1)) for p in (c, d))
    shared = max(0., min(length, hi)-max(0., lo))
    return distance, shared/max(length, other)


def _line_quality(g, h, tolerance, overlap):
    measure = _line_measure(g, h)
    if measure is None:
        return None
    distance, fraction = measure
    if distance > tolerance+EPS:
        return None
    return fraction-distance/(10*tolerance) if fraction+EPS >= overlap else None


def _line_errors(g, h, tolerance, overlap):
    measure = _line_measure(g, h)
    if measure is None:
        return ['line length is zero']
    distance, fraction = measure
    return ([f'line distance {distance:.3f} ft > {tolerance:.3f} ft'] if distance > tolerance+EPS else []) + (
        [f'overlap {fraction:.3f} < {overlap:.3f}'] if fraction+EPS < overlap else [])


def _near_line(g, h, tolerance):
    measure = _line_measure(g, h)
    gap = min(math.dist(g[a], h[b]) for a in ('from', 'to') for b in ('from', 'to'))
    return measure is not None and measure[0] <= 2*tolerance+EPS and (
        measure[1] > EPS or gap <= 2*tolerance+EPS)


def _line_records(b, transform, levels):
    return [_record(w, _centre([transform(w['from']), transform(w['to'])]),
                    **{'from': transform(w['from']), 'to': transform(w['to']),
                       '_level': levels.get(w['level'])}) for w in b.get('walls', [])
            if w.get('kind') != 'separator']


def _wall_compatible(a, b):
    """Coverage is confined to a paired storey, wall class and direction."""
    return (a.get('_level') == b.get('_level')
            and bool(a.get('exterior', True)) == bool(b.get('exterior', True))
            and min(math.dist(w['from'], w['to']) for w in (a, b)) > EPS
            and abs(sum(x*y for x, y in zip(_direction(a['from'], a['to']),
                                            _direction(b['from'], b['to'])))) >= math.cos(math.radians(10))-EPS)


def _point_on_wall(point, wall, tolerance):
    """Distance to the finite segment, including the endpoint tolerance."""
    vector = _sub(wall['to'], wall['from'])
    length2 = sum(v*v for v in vector)
    if length2 <= EPS:
        return False
    t = max(0., min(1., sum(v*d for v, d in zip(vector, _sub(point, wall['from'])))/length2))
    return math.dist(point, _add(wall['from'], [v*t for v in vector])) <= tolerance+EPS


def _wall_coverage(generated, hand, tolerance, worst):
    """Quarter-foot bins, weighted by their actual length (including the tail).

    Sample each bin's midpoint so a segment split never adds endpoint weight.
    Misses are contiguous uncovered bins on a source wall, in the hand frame.
    """
    misses = []
    def covered(rows, other, side):
        total, found = 0., 0.
        for wall in rows:
            length = math.dist(wall['from'], wall['to'])
            total += length
            candidates = [w for w in other if _wall_compatible(wall, w)]
            direction = _direction(wall['from'], wall['to'])
            def point(at):
                return _add(wall['from'], [v*at for v in direction])
            start = None
            def miss(end):
                misses.append(dict(id=wall['id'], side=side, level=wall['level'],
                    position=point((start+end)/2), **{'from': point(start), 'to': point(end)},
                    length_ft=end-start,
                    reason=f'uncovered centreline stretch {end-start:.3f} ft (no same-level, same-class wall within {tolerance:g} ft and 10 deg)'))
            for index in range(math.ceil(length/.25)):
                lo, hi = index*.25, min(length, (index+1)*.25)
                hit = any(_point_on_wall(point((lo+hi)/2), w, tolerance) for w in candidates)
                if hit:
                    found += hi-lo
                    if start is not None:
                        miss(lo)
                        start = None
                elif start is None:
                    start = lo
            if start is not None:
                miss(length)
        return found, total
    gc, gt = covered(generated, hand, 'generated')
    hc, ht = covered(hand, generated, 'hand')
    precision = gc/gt if gt else (1. if not ht else 0.)
    recall = hc/ht if ht else 1.
    f1 = 2*precision*recall/(precision+recall) if precision+recall else 0.
    misses.sort(key=lambda m: (-m['length_ft'], m['side'] != 'hand', str(m['id']), m['from']))
    return dict(precision=precision, recall=recall, f1=f1, metric=f1,
                metric_name='length-weighted coverage F1', generated_length_ft=gt,
                hand_length_ft=ht, covered_generated_length_ft=gc, covered_hand_length_ft=hc,
                sample_step_ft=.25, worst=misses[:worst])


def _same_carrier(a, b, at, bt):
    """Differently split carriers must cover both openings' actual positions."""
    tolerance = .5 if a.get('exterior', True) else .75
    return (_wall_compatible(a, b) and _point_on_wall(at, b, tolerance)
            and _point_on_wall(bt, a, tolerance))


def _openings(b, transform, walls, levels):
    result = []
    sections = {s['id']: s for s in b['roof']['sections']}
    for p in b.get('openings', []):
        w = next((w for w in walls if w['id'] == p.get('wall')), None)
        if w is not None:
            length = math.dist(w['from'], w['to'])
            at = [w['from'][i]+(w['to'][i]-w['from'][i])*p['at']/length for i in (0, 1)]
            line, level, level_name = w, w['_level'], w['level']
        else:
            s = sections.get(p.get('section'))
            if not s:
                continue
            axis = 0 if s['ridge'] == 'x' else 1
            at = [0., 0.]
            at[axis] = s['rect'][axis+(2 if p['gable'] == 'rear' else 0)]
            at[1-axis] = p['y' if axis == 0 else 'x']
            a, z = list(at), list(at)
            a[1-axis], z[1-axis] = s['rect'][1-axis], s['rect'][3-axis]
            absolute_sill = s['plate'] + p['sill']
            storey = max((l for l in b['levels'] if l['elevation'] <= absolute_sill+EPS),
                         key=lambda l: l['elevation'], default=min(b['levels'], key=lambda l: l['elevation']))
            level, level_name = levels.get(storey['id']), storey['id']
            line = {'from': transform(frame_point(s, a)), 'to': transform(frame_point(s, z)),
                    '_level': level, 'exterior': True}
            at = transform(frame_point(s, at))
            p = {**p, 'sill': absolute_sill-storey['elevation'],
                 'head': s['plate']+p['head']-storey['elevation']}
        kind = 'door' if p.get('kind') in ('door', 'opening', 'passage', 'bifold', 'slider') else p.get('kind')
        result.append(_record(p, at, _line=line, _level=level, _level_name=level_name, _kind=kind))
    return result


def _opening_sizes(generated, hand, pairs, worst):
    rows, misses = [], []
    for i, j in pairs:
        a, b = generated[i], hand[j]
        errors = _field_errors(a, b, dict(width=.25, sill=.25, head=.25))
        row = dict(generated=a['id'], hand=b['id'], sized=not errors,
                   kind_exact=a['kind'] == b['kind'], generated_kind=a['kind'], hand_kind=b['kind'])
        for attr in ('width', 'sill', 'head'):
            row[attr] = dict(generated=a[attr], hand=b[attr], error_ft=a[attr]-b[attr])
        rows.append(row)
        if errors:
            misses.append(dict(id=a['id'], hand=b['id'], side='generated', position=a['_position'],
                               reason='; '.join(errors)))
    sized = sum(r['sized'] for r in rows)
    metric = sized/len(rows) if rows else 1.
    return dict(metric=metric, metric_name='fraction of FOUND pairs sized within 0.25 ft',
                matched=sized, pairs=len(rows), scored=False,
                kind_exact=sum(r['kind_exact'] for r in rows)/len(rows) if rows else None,
                comparisons=rows, worst=misses[:worst])


def _polygons(b, name, transform, levels):
    rows = twin_plan.porches(b) if name == 'porches' else b.get(name, [])
    return [_record(p, _centre([transform(v) for v in p['polygon']]),
                    polygon=[transform(v) for v in p['polygon']],
                    _level=levels.get(p.get('level'))) for p in rows
            if name != 'rooms' or p.get('kind') != 'porch']


def _direction(a, b):
    size = math.dist(a, b)
    return [(b[i]-a[i])/(size or 1) for i in (0, 1)]


def _same_direction(a, b):
    return sum(a[i]*b[i] for i in (0, 1)) >= math.cos(math.radians(2))-EPS


def _dormers(b, transform):
    result = []
    roofs = {r['id']: r for r in b.get('roofs', [])}
    for p in b.get('dormers', []):
        if p.get('state') == 'proposal':
            continue
        parent = roofs.get(p.get('roof'))
        if not parent or 'edge' not in p:
            continue
        poly = parent['area']
        a, z = poly[p['edge']], poly[(p['edge']+1) % len(poly)]
        u = _direction(a, z)
        at = _add(a, [v*p['at'] for v in u])
        sign = 1 if sum(a[0]*z[1]-z[0]*a[1] for a, z in zip(poly, poly[1:]+poly[:1])) > 0 else -1
        outward = [u[1]*sign, -u[0]*sign]
        at = frame_point(parent, at)
        end = frame_point(parent, _add(_add(a, [v*p['at'] for v in u]), outward))
        result.append(_record(p, transform(at), _direction=_direction(transform(at), transform(end))))
    ids = {p.get('id') for p in result}
    for s in b['roof']['sections']:
        if not s.get('dormer_of') or s['id'] in ids:
            continue
        axis = 0 if s['ridge'] == 'x' else 1
        rect, parent = s['rect'], s['dormer_of']
        # The exposed end lies at its parent's nearest eave, the other end
        # reaches inward to the parent crest (the app's cross-gable model).
        side = min((0, 2), key=lambda side: abs(rect[axis+side]-parent[axis+side]))
        at = [(rect[0]+rect[2])/2, (rect[1]+rect[3])/2]
        at[axis] = rect[axis+side]
        end = list(at)
        end[axis] += -1 if side == 0 else 1
        at, end = frame_point(s, at), frame_point(s, end)
        result.append(_record(s, transform(at), width=rect[3-axis]-rect[1-axis],
                              _direction=_direction(transform(at), transform(end))))
    return result


def _stairs(b, transform, levels):
    elevations = {l['id']: l['elevation'] for l in b['levels']}
    rows = []
    for s in b.get('stairs', []):
        resolved, _ = _stair_path(s, elevations[s['level']], check_pitch=False)
        if resolved:
            pieces = [stair_opening({**s, 'path': None, 'from': f['from'], 'to': f['to']})
                      for f in resolved['flights']]
            pieces += [l['polygon'] for l in resolved['landings']]
        else:
            pieces = [stair_opening(s)]
        polys = [[transform(p) for p in poly] for poly in pieces if poly]
        area = sum(_area(poly) for poly in polys)
        centre = [sum(_area(poly)*_centre(poly)[i] for poly in polys)/area
                  for i in (0, 1)] if area > EPS else [0., 0.]
        path = s.get('path') or [s['from'], s['to']]
        directions = [_direction(transform(a), transform(z)) for a, z in zip(path, path[1:])]
        rows.append(_record(s, centre,
                            _polys=polys, _directions=directions, _level=levels.get(s['level'])))
    return rows


def _roof_rows(b, transform):
    rows = []
    for s in b['roof']['sections']:
        x0, y0, x1, y1 = s['rect']
        over = s.get('overhang', 0)
        def edge(i):
            edges = s.get('edges', [])
            setting = edges[i] if isinstance(edges, list) and i < len(edges) else edges.get(str(i), edges.get(i, {})) if isinstance(edges, dict) else {}
            return setting.get('overhang_ft', over)
        bounds = [x0-edge(3), y0-edge(0), x1+edge(1), y1+edge(2)]
        poly = [[bounds[0], bounds[1]], [bounds[2], bounds[1]],
                [bounds[2], bounds[3]], [bounds[0], bounds[3]]]
        rows.append(dict(section=s, planes=_planes(s), bounds=bounds,
                         polygon=[transform(frame_point(s, p)) for p in poly]))
    return rows


def _height(rows, point):
    heights = []
    for r in rows:
        p = frame_point(r['section'], point, inverse=True)
        x0, y0, x1, y1 = r['bounds']
        if x0-EPS <= p[0] <= x1+EPS and y0-EPS <= p[1] <= y1+EPS:
            heights.append((min(a*p[0]+b*p[1]+c for a, b, c in r['planes']), r['section']['id']))
    return max(heights) if heights else (None, None)


def _roof_lines(rows, transform):
    """Informational section eaves and crest/hip intersections, in the fit frame.

    These are not the surface bar: section seams can change their piece counts.
    A ridge/hip segment is clipped where a third side plane becomes lower.
    """
    eaves, ridges = [], []
    for row in rows:
        s, planes, bounds = row['section'], row['planes'], row['bounds']
        poly = [[bounds[0], bounds[1]], [bounds[2], bounds[1]],
                [bounds[2], bounds[3]], [bounds[0], bounds[3]]]
        def line(a, b, suffix):
            a, b = transform(frame_point(s, a)), transform(frame_point(s, b))
            return _record({'id': s['id']+suffix, 'from': a, 'to': b}, _centre([a, b]))
        for i, (a, b) in enumerate(zip(poly, poly[1:]+poly[:1])):
            heights = [min(x*p[0]+y*p[1]+z for x, y, z in planes) for p in (a, b)]
            mid = [(a[k]+b[k])/2 for k in (0, 1)]
            if max(heights+[min(x*mid[0]+y*mid[1]+z for x, y, z in planes)])-min(heights) <= EPS:
                eaves.append(line(a, b, f':eave:{i}'))
        for i, p in enumerate(planes):
            for j, q in enumerate(planes[i+1:], i+1):
                a, b, c = [p[k]-q[k] for k in range(3)]
                norm = a*a+b*b
                if norm <= EPS:
                    continue
                origin, direction = [-a*c/norm, -b*c/norm], [-b, a]
                lo, hi = -math.inf, math.inf
                constraints = [(1, 0, -bounds[0]), (-1, 0, bounds[2]),
                               (0, 1, -bounds[1]), (0, -1, bounds[3])]
                constraints += [tuple(r[k]-p[k] for k in range(3)) for r in planes]
                for x, y, z in constraints:
                    slope, value = x*direction[0]+y*direction[1], x*origin[0]+y*origin[1]+z
                    if abs(slope) <= EPS:
                        if value < -EPS:
                            lo, hi = 1, 0
                            break
                    elif slope > 0:
                        lo = max(lo, -value/slope)
                    else:
                        hi = min(hi, -value/slope)
                if hi > lo+EPS and math.isfinite(lo) and math.isfinite(hi):
                    ridges.append(line(_add(origin, [v*lo for v in direction]),
                                       _add(origin, [v*hi for v in direction]), f':ridge:{i}:{j}'))
    return eaves, ridges


def _roof_score(g, h, forward, inverse, worst):
    gr, hr = _roof_rows(g, forward), _roof_rows(h, lambda p: p)
    points = [p for r in hr for p in r['polygon']]
    count = passed = 0
    misses, deltas = [], []
    if points:
        for x in range(math.floor(min(p[0] for p in points)), math.ceil(max(p[0] for p in points))):
            for y in range(math.floor(min(p[1] for p in points)), math.ceil(max(p[1] for p in points))):
                point = [x+.5, y+.5]
                hh, hid = _height(hr, point)
                if hh is None:
                    continue
                gh, gid = _height(gr, inverse(point))
                count += 1
                if gh is not None:
                    deltas.append(gh-hh)
                error = abs(gh-hh) if gh is not None else None
                if error is not None and error <= .5+EPS:
                    passed += 1
                else:
                    misses.append(dict(id=hid, generated_id=gid, side='hand', position=point,
                                       hand_height=hh, generated_height=gh, error=error,
                                       reason='missing roof' if gh is None else 'height differs by more than 0.5 ft'))
    metric = passed/count if count else (1. if not gr and not hr else 0.)
    offset = median(deltas) if deltas else None
    shifted = sum(abs(d-offset) <= .5+EPS for d in deltas) if deltas else 0
    # Use the same hand-grid denominator as the absolute surface score: an
    # absent generated roof must not look like perfect shape agreement.
    shifted_metric = shifted/count if count else metric
    coverage = len(deltas)/count if count else metric
    misses.sort(key=lambda m: (-(m['error'] if m['error'] is not None else 1e30), m['position']))
    ge, gi = _roof_lines(gr, forward)
    he, hi = _roof_lines(hr, lambda p: p)
    return dict(metric=metric, metric_name='surface fraction', bar=.90,
                **{'pass': metric+EPS >= .90}, samples=count, matched=passed,
                grid_ft=1, height_tolerance_ft=.5, worst=misses[:worst],
                surface_shifted=dict(metric=shifted_metric, offset_ft=offset, matched=shifted,
                                     samples=count, covered_samples=len(deltas)), coverage=coverage,
                eaves=_match(ge, he, lambda a, b: _line_quality(a, b, 1, .8), 0, worst,
                             near=lambda a, b: _near_line(a, b, 1),
                             explain=lambda a, b: _line_errors(a, b, 1, .8))[0],
                ridges=_match(gi, hi, lambda a, b: _line_quality(a, b, 1, .8), 0, worst,
                              near=lambda a, b: _near_line(a, b, 1),
                              explain=lambda a, b: _line_errors(a, b, 1, .8))[0])


def _level_pairs(gl, hl):
    """Pair within half a storey (4 ft), maximizing count then minimizing error.

    This scopes features only; the levels score retains its strict 0.25 ft bar.
    """
    from functools import lru_cache

    @lru_cache(None)
    def pair(i, j):
        if i == len(gl) or j == len(hl):
            return ()
        choices = [pair(i+1, j), pair(i, j+1)]
        if abs(gl[i]['elevation']-hl[j]['elevation']) <= 4+EPS:
            choices.append(((i, j),)+pair(i+1, j+1))
        return min(choices, key=lambda ps: (-len(ps), sum(abs(gl[a]['elevation']-hl[b]['elevation'])
                                                        for a, b in ps), ps))

    pairs = pair(0, 0)
    rows = [(gl[i], hl[j]) for i, j in pairs]
    rows += [(l, None) for i, l in enumerate(gl) if i not in {a for a, _ in pairs}]
    rows += [(None, l) for j, l in enumerate(hl) if j not in {b for _, b in pairs}]
    return sorted(rows, key=lambda row: (row[0] or row[1])['elevation'])


def _building(g, h, worst):
    fit, forward, inverse = _fit(g, h)
    identity = lambda p: list(p)
    gl, hl = _levels(g), _levels(h)
    level_pairs = _level_pairs(gl, hl)
    gm = {a['id']: i for i, (a, b) in enumerate(level_pairs) if a}
    hm = {b['id']: i for i, (a, b) in enumerate(level_pairs) if b}
    fs = {}
    grow = [_record(l, _centre(l.get('outline') or []), _index=gm[l['id']]) for l in gl]
    hrow = [_record(l, _centre(l.get('outline') or []), _index=hm[l['id']]) for l in hl]
    for r in grow:
        r['_position'] = forward(r['_position'])
    def level_quality(a, b):
        return 1. if a['_index'] == b['_index'] and all(abs(a[k]-b[k]) <= .25+EPS for k in ('elevation', 'ceiling')) else None
    fs['levels'], _ = _match(grow, hrow, level_quality, 1, worst,
        near=lambda a, b: a['_index'] == b['_index'],
        explain=lambda a, b: _field_errors(a, b, dict(elevation=.25, ceiling=.25)))
    fs['levels']['levels'] = [dict(generated=a['id'] if a else None, hand=b['id'] if b else None,
        elevation_error_ft=a['elevation']-b['elevation'] if a and b else None,
        ceiling_error_ft=a['ceiling']-b['ceiling'] if a and b else None) for a, b in level_pairs]
    outline_rows = []
    for a, b in level_pairs:
        # A roof-bounded hand storey has no reference footprint to score.
        info = 'hand has no outline' if a and b and not b.get('outline') else None
        if info:
            value = None
        else:
            value = _iou([forward(p) for p in (a.get('outline') or [])], b.get('outline') or []) if a and b else 0.
        outline_rows.append(dict(generated=a['id'] if a else None, hand=b['id'] if b else None,
                                 iou=value, **({'info': info} if info else {}),
                                 position=_centre(b.get('outline') or []) if b else forward(_centre(a.get('outline') or []))))
    scored_outlines = [r for r in outline_rows if r['iou'] is not None]
    metric = min((r['iou'] for r in scored_outlines), default=1. if outline_rows else 0.)
    fs['outline'] = dict(metric=metric, metric_name='minimum level IoU', bar=.95,
                         scored=bool(scored_outlines) or not outline_rows,
                         **{'pass': metric+EPS >= .95}, levels=outline_rows,
                         worst=[dict(id=r['hand'] or r['generated'], side='hand' if r['hand'] else 'generated',
                                     position=r['position'], iou=r['iou']) for r in sorted(scored_outlines, key=lambda r: r['iou']) if r['iou']+EPS < .95][:worst])
    gw, hw = _line_records(g, forward, gm), _line_records(h, identity, hm)
    for key, exterior, tolerance, overlap in [('exterior_walls', True, .5, .8), ('interior_walls', False, .75, .7)]:
        a = [w for w in gw if bool(w['exterior']) == exterior]
        b = [w for w in hw if bool(w['exterior']) == exterior]
        fs[key], pairs = _match(a, b, lambda a, b: _line_quality(a, b, tolerance, overlap) if a['_level'] == b['_level'] else None,
                                BARS[key], worst, near=lambda a, b: _near_line(a, b, tolerance),
                                explain=lambda a, b: _level_errors(a, b)+_line_errors(a, b, tolerance, overlap))
        fs[key]['segment_f1'] = fs[key]['f1']
        fs[key].update(_wall_coverage(a, b, tolerance, worst))
        fs[key]['pass'] = fs[key]['metric']+EPS >= BARS[key]
    go, ho = _openings(g, forward, gw, gm), _openings(h, identity, hw, hm)
    def opening_errors(a, b):
        errors = _level_errors(a, b)
        if a['_kind'] != b['_kind']:
            errors.append(f"kind {a['kind']} vs {b['kind']}")
        carrier = _same_carrier(a['_line'], b['_line'], a['_position'], b['_position'])
        if not carrier:
            errors.append('carrier does not cover opening position in the same wall class within tolerance and 10 deg')
        return errors+_distance_errors(a, b, 1.5)
    fs['openings'], opening_pairs = _match(go, ho,
        lambda a, b: None if opening_errors(a, b) else 1.5-math.dist(a['_position'], b['_position']),
        .85, worst, near=lambda a, b: _near(a, b, 1.5), explain=opening_errors, maximize_count=True)
    fs['opening_sizes'] = _opening_sizes(go, ho, opening_pairs, worst)
    for name, threshold in [('rooms', .7), ('porches', .8)]:
        a, b = _polygons(g, name, forward, gm), _polygons(h, name, identity, hm)
        def poly_errors(a, b):
            errors = _level_errors(a, b) if name == 'rooms' else _field_errors(a, b, dict(floor=.25))
            iou = _iou(a['polygon'], b['polygon'])
            return errors+([f'IoU {iou:.2f} < {threshold:.2f}'] if iou+EPS < threshold else [])

        def poly_explanation(generated, hand):
            errors = poly_errors(generated, hand)
            if name != 'porches' or _iou(generated['polygon'], hand['polygon']) + EPS >= threshold:
                return errors
            g_columns, h_columns = generated.get('columns', []), hand.get('columns', [])
            if not g_columns or not h_columns:
                return errors + [f"column offsets unavailable ({len(g_columns)} generated, {len(h_columns)} hand)"]
            offsets = []
            for i, column in enumerate(g_columns):
                x, y = forward(column['at'])
                other = min(h_columns, key=lambda p: math.dist([x, y], p['at']))
                dx, dy = x - other['at'][0], y - other['at'][1]
                offsets.append(f"{column.get('id', i + 1)} ({dx:+.3f}, {dy:+.3f})")
            return errors + [f"column offsets vs {hand['id']} (generated minus nearest hand, ft): " + ', '.join(offsets)]

        fs[name], pairs = _match(a, b,
            lambda a, b: None if poly_errors(a, b) else _iou(a['polygon'], b['polygon']), .85, worst,
            near=lambda a, b: name == 'porches' or _near(a, b, 1) or _iou(a['polygon'], b['polygon']) > EPS,
            explain=poly_explanation)
        if name == 'porches':
            # Column matches are confined to paired porches. Unpaired porch
            # columns remain false positives/negatives in the column score.
            paired = {(i, j) for i, j in pairs}
            def columns(rows, transform):
                return [_record(dict(p, id=p.get('id', f"{r['id']}:column:{k}")), transform(p['at']), _porch=i)
                        for i, r in enumerate(rows) for k, p in enumerate(r.get('columns', []))]
            gc, hc = columns(a, forward), columns(b, identity)
            fs[name]['columns'], _ = _match(gc, hc, lambda p, q: 1-math.dist(p['_position'], q['_position'])
                if (p['_porch'], q['_porch']) in paired and math.dist(p['_position'], q['_position']) <= 1+EPS else None, .85, worst,
                near=lambda p, q: _near(p, q, 1), explain=lambda p, q: _distance_errors(p, q, 1)+(
                    [f"porch {a[p['_porch']]['id']} vs {b[q['_porch']]['id']} not paired"]
                    if (p['_porch'], q['_porch']) not in paired else []))
            fs[name]['pass'] = fs[name]['pass'] and fs[name]['columns']['pass']
    fs['roofs'] = _roof_score(g, h, forward, inverse, worst)
    def dormer_errors(a, b):
        return _distance_errors(a, b, 1.5)+_field_errors(a, b, dict(width=1))+(
            [f"direction {a['_direction']} vs {b['_direction']}"]
            if not _same_direction(a['_direction'], b['_direction']) else [])
    fs['dormers'], _ = _match(_dormers(g, forward), _dormers(h, identity),
        lambda a, b: None if dormer_errors(a, b) else 1-math.dist(a['_position'], b['_position'])/1.5,
        1, worst, all_found=True, near=lambda a, b: _near(a, b, 1.5), explain=dormer_errors)
    def stair_iou(a, b):
        overlap = sum(twin_model._overlap(p, q) for p in a['_polys'] for q in b['_polys'])
        union = sum(_area(p) for p in a['_polys']+b['_polys'])-overlap
        return min(1., overlap/union) if union > EPS else 0.
    def stair_errors(a, b):
        errors = _level_errors(a, b)+_field_errors(a, b, dict(risers=1))
        if len(a['_directions']) != len(b['_directions']) or not all(_same_direction(x, y) for x, y in zip(a['_directions'], b['_directions'])):
            errors.append(f"direction {a['_directions']} vs {b['_directions']}")
        iou = stair_iou(a, b)
        return errors+([f'IoU {iou:.2f} < 0.60'] if iou+EPS < .6 else [])
    fs['stairs'], _ = _match(_stairs(g, forward, gm), _stairs(h, identity, hm),
        lambda a, b: None if stair_errors(a, b) else stair_iou(a, b), 1, worst, all_found=True,
        near=lambda a, b: _near(a, b, 1) or stair_iou(a, b) > EPS, explain=stair_errors)
    ground = _l1(g).get('outline') or []
    hand_ground = _l1(h).get('outline') or []
    gc, hc = _lot(g, _centre(ground)), _lot(h, _centre(hand_ground))
    hand_distance = math.dist(gc, hc)
    hand_rotation = abs(math.remainder(g['rotation'] - h['rotation'], 360))
    survey = g.get('survey_body')
    heading_ok = True
    heading_unresolved = False
    have_survey = (isinstance(survey, dict) and twin_plan._polygon(survey.get('outline'))
                   and twin_plan._number(survey.get('axis')))
    tie_shift = survey.get('lot_tie_shift') if have_survey else None
    if not twin_plan._point(tie_shift):
        tie_shift = None
    shifted_survey = bool(tie_shift and hand_ground and math.hypot(*tie_shift) > .25)
    ground_area = _area(ground)
    different_shape = (have_survey and bool(ground and hand_ground)
                       and abs(_area(survey['outline']) - ground_area) > .05 * ground_area)
    if have_survey and not (different_shape or shifted_survey):
        reference = _centre(survey['outline'])
        distance = math.dist(gc, reference)
        period = 360 if survey.get('axis_period') == 360 else 90
        local_axis = survey.get('local_axis')
        bearing = g['rotation'] + (local_axis if twin_plan._number(local_axis) else 0)
        rotation = abs(math.remainder(bearing - survey['axis'], period))
        heading_unresolved = _nearly_square_rectangle(ground) and _nearly_square_rectangle(survey['outline'])
        if not heading_unresolved:
            world = [_lot(g, p) for p in ground]
            overlap = _iou(world, survey['outline'])
            best_overlap = max(
                _iou([_add(gc, _turn(_sub(p, gc), angle)) for p in world], survey['outline'])
                for angle in (90, 180, 270))
            heading_ok = overlap + .02 + EPS >= best_overlap
        truth, have_reference = 'survey', True
    else:
        reference = hc
        distance = hand_distance
        rotation = hand_rotation
        truth, have_reference = 'hand', bool(hand_ground)
    ok = bool(ground) and have_reference and distance <= 1+EPS and rotation <= EPS and heading_ok
    reason = ('another quarter turn fits the survey heading better' if not heading_ok
              else 'centroid or rotation outside tolerance')
    fs['placement'] = dict(metric=float(ok), metric_name='placement', bar=1., **{'pass': ok},
                           distance=distance, rotation_error=rotation, truth=truth, hand_distance=hand_distance,
                           hand_rotation_error=hand_rotation, heading_unresolved=heading_unresolved,
                           generated_position=gc, hand_position=hc, reference_position=reference,
                           worst=[] if ok or not worst else [dict(id=g['id'], side='generated', position=gc,
                                                                 frame='lot', reason=reason)])
    if different_shape:
        fs['placement']['survey_shape_mismatch'] = True
    if tie_shift is not None:
        fs['placement']['lot_tie_shift'] = tie_shift
    return dict(generated=g['id'], hand=h['id'], name=h.get('name', h['id']),
                kind=h.get('kind'), status='paired', fit=fit, features=fs,
                **{'pass': all(f['pass'] for f in fs.values() if f.get('scored', True))})


def _unpaired(b, side, worst):
    # Score against an empty shell first to retain useful piece positions.
    empty = dict(id='missing', levels=[], position=[0, 0], rotation=0,
                 walls=[], openings=[], rooms=[], roof={'sections': []}, stairs=[], porches=[])
    row = _building(empty, b, worst) if side == 'hand' else _building(b, empty, worst)
    def zero(f):
        f.update(precision=0., recall=0., f1=0., metric=0., **{'pass': False})
        for key in ('columns', 'eaves', 'ridges'):
            if key in f:
                zero(f[key])
    for f in row['features'].values():
        if 'pass' in f:
            zero(f)
    roof = row['features']['roofs']
    roof['coverage'] = 0.
    roof['surface_shifted'].update(metric=0., offset_ft=None, matched=0, covered_samples=0)
    row.update(generated=None if side == 'hand' else b['id'], hand=b['id'] if side == 'hand' else None,
               name=b.get('name', b['id']), kind=b.get('kind'), fit=None,
               status='missing_generated' if side == 'hand' else 'extra_generated', **{'pass': False})
    return row


def score(generated_plan: dict, hand_plan: dict, worst=5) -> dict:
    """Normalize copies and return a JSON-safe deterministic report; no I/O."""
    worst = max(0, int(worst))
    generated, gn = _plan(generated_plan)
    hand, hn = _plan(hand_plan)
    gs, hs = generated['buildings'], hand['buildings']
    key = lambda b: (str(b.get('kind', '')), str(b.get('name', '')).casefold(), str(b.get('id', '')))
    used_g, used_h, pairs = set(), set(), []
    # Exact kind+name first across the whole set. Only then pair remaining
    # same-kind buildings in stable name/id order (ids need not match).
    for names in (True, False):
        for j in sorted(range(len(hs)), key=lambda j: key(hs[j])):
            if j in used_h:
                continue
            candidates = [i for i in range(len(gs)) if i not in used_g
                          and gs[i].get('kind') == hs[j].get('kind')
                          and (not names or str(gs[i].get('name', '')).casefold() == str(hs[j].get('name', '')).casefold())]
            if candidates:
                i = min(candidates, key=lambda i: key(gs[i]))
                used_g.add(i)
                used_h.add(j)
                pairs.append((i, j))
    rows = [_building(gs[i], hs[j], worst) for i, j in sorted(pairs, key=lambda pair: key(hs[pair[1]]))]
    rows += [_unpaired(hs[j], 'hand', worst) for j in sorted(set(range(len(hs)))-used_h, key=lambda j: key(hs[j]))]
    rows += [_unpaired(gs[i], 'generated', worst) for i in sorted(set(range(len(gs)))-used_g, key=lambda i: key(gs[i]))]
    return dict(schema='chauffeur.twin.score/1', **{'pass': bool(rows) and all(b['pass'] for b in rows)},
                position_frame='hand building local after fit, except placement (lot)',
                worst=worst, buildings=rows, normalization_notes=dict(generated=gn, hand=hn))


def format_scorecard(result) -> str:
    """Human scorecard, including fit, every metric, and located misses."""
    features = ('levels', 'outline', 'exterior_walls', 'interior_walls', 'openings', 'opening_sizes',
                'rooms', 'roofs', 'dormers', 'porches', 'stairs', 'placement')
    lines = ['Twin shell scorecard: '+('PASS' if result['pass'] else 'FAIL'), result['position_frame']]
    for b in result['buildings']:
        lines += ['', f"{b['name']} ({b['kind']}): {b['status']}"]
        if b['fit']:
            f = b['fit']
            lines.append(f"Fit: {f['rotation']:.3f} deg clockwise, offset {f['offset']}, residual {f['residual']:.6f} (1-IoU)")
        lines.append(f"{'Feature':18} {'Prec':>6} {'Recall':>6} {'F1':>6} {'Metric':>10} {'Bar':>6} {'Kind exact':>10}  Result")
        for name in features:
            f = b['features'][name]
            numbers = [f"{f[k]:.3f}" if k in f else '-' for k in ('precision', 'recall', 'f1')]
            detail = ''
            if name in ('exterior_walls', 'interior_walls'):
                detail = f"; segment_f1 {f['segment_f1']:.3f} (info)"
            if name == 'placement':
                reference = f"{f['truth']} reference"
                if f.get('survey_shape_mismatch'):
                    reference += '; survey body is a different shape'
                detail = (f"; position error {f['distance']:.3f} ft, rotation error {f['rotation_error']:.3f} deg"
                          f" ({reference}), hand distance {f['hand_distance']:.3f} ft,"
                          f" hand rotation error {f['hand_rotation_error']:.3f} deg")
                if f.get('heading_unresolved'):
                    detail += ', heading unresolved'
                if 'lot_tie_shift' in f:
                    dx, dy = f['lot_tie_shift']
                    detail += f", lot tie shift ({dx:+.3f}, {dy:+.3f}) ft"
            if name == 'roofs':
                shifted = f['surface_shifted']
                offset = f"{shifted['offset_ft']:+.3f} ft" if shifted['offset_ft'] is not None else 'unavailable'
                detail = f"; surface_shifted {shifted['metric']:.3f} (offset {offset}), coverage {f['coverage']:.3f} (info)"
            if name == 'opening_sizes' and f['pairs']:
                detail = f"; sized {f['matched']}/{f['pairs']} FOUND pairs"
            sizes = name == 'opening_sizes'
            metric_text = f"{f['metric']:10.3f}" if (sizes and f['pairs']) or f.get('scored', True) else 'not scored'
            kind_text = f"{f['kind_exact']:.3f}" if name == 'opening_sizes' and f['kind_exact'] is not None else '-'
            result_label = 'info' if sizes else 'PASS' if f['pass'] else 'FAIL'
            bar_text = '-' if sizes else f"{f['bar']:.2f}"
            lines.append(f"{name:18} {numbers[0]:>6} {numbers[1]:>6} {numbers[2]:>6} {metric_text} {bar_text:>6} {kind_text:>10}  {result_label}{detail}")
            if name == 'levels':
                for row in f['levels']:
                    if row['elevation_error_ft'] is None:
                        lines.append(f"  {row['generated']} -> {row['hand']}: unpaired level")
                    else:
                        lines.append(f"  {row['generated']} -> {row['hand']}: elevation error {row['elevation_error_ft']:+.3f} ft, ceiling error {row['ceiling_error_ft']:+.3f} ft (generated minus hand)")
            if name == 'outline':
                for row in f['levels']:
                    if row.get('info'):
                        lines.append(f"  {row['generated']} -> {row['hand']}: {row['info']} (info)")
            for m in f['worst']:
                lines.append(f"  {m['side']} {m['id']} at {m['position']}: {m.get('reason', 'outline IoU below bar')}")
            if name == 'porches':
                lines.append(f"  Columns F1: {f['columns']['f1']:.3f}")
                for m in f['columns']['worst']:
                    lines.append(f"    {m['side']} {m['id']} at {m['position']}: {m['reason']}")
            if name == 'roofs':
                lines.append(f"  Surface: {f['matched']}/{f['samples']} samples; eave F1 {f['eaves']['f1']:.3f}, ridge F1 {f['ridges']['f1']:.3f} (info)")
    for side, notes in result.get('normalization_notes', {}).items():
        # A house file carries no material library, so material resets are
        # expected noise for shell scoring; count them, list the rest (all in --json).
        material = [n for n in notes if 'material' in n.lower()]
        lines.extend(f"Normalize {side}: {note}" for note in notes if note not in material)
        if material:
            lines.append(f"Normalize {side}: {len(material)} material resets (not scored)")
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('generated')
    parser.add_argument('hand')
    parser.add_argument('--json', dest='json_out')
    parser.add_argument('--worst', type=int, default=5)
    args = parser.parse_args(argv)
    # The report must never replace either input, including symlink/hardlink
    # aliases. Do this before reading or writing any house data.
    if args.json_out:
        out = Path(args.json_out)
        for source in (Path(args.generated), Path(args.hand)):
            try:
                same = out.resolve() == source.resolve() or out.exists() and source.exists() and out.samefile(source)
            except OSError:
                same = out.absolute() == source.absolute()
            if same:
                print('twin_score: --json must not replace an input house', file=sys.stderr)
                return 2
    try:
        inputs = []
        def reject_constant(value):
            raise ValueError('House JSON must use finite numbers.')
        for path in (args.generated, args.hand):
            inputs.append(json.loads(Path(path).read_text(encoding='utf-8-sig'), parse_constant=reject_constant))
        result = score(*inputs, worst=args.worst)
    except (OSError, ValueError, TypeError, KeyError, IndexError) as exc:
        print('twin_score: '+' '.join(str(exc).splitlines()), file=sys.stderr)
        return 2
    if args.json_out:
        try:
            Path(args.json_out).write_text(json.dumps(result, indent=2, allow_nan=False)+'\n', encoding='utf-8')
        except OSError as exc:
            print('twin_score: cannot write report: '+' '.join(str(exc).splitlines()), file=sys.stderr)
            # This CLI is a report, even when the optional machine-readable
            # destination is unavailable. The complete scorecard still prints.
    print(format_scorecard(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
