"""Planar porch difference, mirrored in editor/porch_snap.js (no grid rounding)."""
import math

EPS = 1e-9


def inside(poly, p):
    x, y = p
    result = False
    for a, b in zip(poly, poly[1:] + poly[:1]):
        if (a[1] > y) != (b[1] > y) and x < a[0] + (b[0]-a[0]) * (y-a[1]) / (b[1]-a[1]):
            result = not result
    return result


def signed(poly):
    return sum(a[0]*b[1]-b[0]*a[1] for a, b in zip(poly, poly[1:]+poly[:1])) / 2


def simplify(poly):
    poly = [p for i, p in enumerate(poly) if math.dist(p, poly[i-1]) > EPS]
    while len(poly) > 2:
        keep = []
        for i, b in enumerate(poly):
            a, c = poly[i-1], poly[(i+1) % len(poly)]
            if abs((b[0]-a[0])*(c[1]-b[1])-(b[1]-a[1])*(c[0]-b[0])) > EPS:
                keep.append(b)
        if len(keep) == len(poly):
            break
        poly = keep
    return poly


def seam_points(poly, rooms):
    """Expose sub-foot wall gaps to the shared corner snap, even on long edges.

    A bay can end half a foot from the middle of a drag's far edge, with neither
    drag corner nearby. Collinear projected room corners let that whole axis
    close onto the wall; they disappear again when the boundary is traced.
    """
    result = []
    for a, b in zip(poly, poly[1:]+poly[:1]):
        vector = [b[i]-a[i] for i in (0,1)]
        length2 = sum(v*v for v in vector)
        cuts = {0.: a}
        if length2 > EPS:
            for room in rooms:
                for corner in room:
                    t = sum((corner[i]-a[i])*vector[i] for i in (0,1))/length2
                    p = [a[i]+t*vector[i] for i in (0,1)]
                    if EPS < t < 1-EPS and EPS < math.dist(p,corner) < 1:
                        cuts[t] = p
        result.extend(p for _,p in sorted(cuts.items()))
    return result


def difference(polygon, rooms):
    """Split the arrangement at every crossing, keep only exposed boundaries.

    Sampling either side also handles concave cutters, shared edges and room
    unions. Negative rings are holes, kept explicitly so callers cannot fill
    one and accidentally overlap a room.
    """
    bounds = [(min(p[i] for p in polygon), max(p[i] for p in polygon)) for i in (0, 1)]
    rooms = [r for r in rooms if all(min(p[i] for p in r) < bounds[i][1]
                                   and max(p[i] for p in r) > bounds[i][0] for i in (0, 1))]

    def occupied(p):
        return inside(polygon, p) and not any(inside(room, p) for room in rooms)

    edges = [(a, b) for poly in [polygon, *rooms] for a, b in zip(poly, poly[1:]+poly[:1])
             if math.dist(a, b) > EPS]
    boundary = {}
    cross = lambda a, b: a[0]*b[1]-a[1]*b[0]
    delta = lambda a, b: [b[i]-a[i] for i in (0, 1)]
    # Quantization is for graph keys only; exact authored/intersected coordinates
    # remain on the output. It never moves a clipping boundary into a room.
    key = lambda p: tuple(round(v * 1e8) for v in p)
    points = {}
    for a, b in edges:
        v = delta(a, b); length2 = sum(x*x for x in v)
        cuts = [0., 1.]
        for c, d in edges:
            w, between = delta(c, d), delta(a, c)
            den = cross(v, w)
            if abs(den) > EPS:
                t, u = cross(between, w)/den, cross(between, v)/den
                if -EPS <= t <= 1+EPS and -EPS <= u <= 1+EPS:
                    cuts.append(max(0., min(1., t)))
            elif abs(cross(v, between)) < EPS:
                for p in (c, d):
                    t = sum((p[i]-a[i])*v[i] for i in (0, 1))/length2
                    if 0 < t < 1:
                        cuts.append(t)
        cuts = sorted(set(cuts))
        for lo, hi in zip(cuts, cuts[1:]):
            if (hi-lo)*math.sqrt(length2) < EPS:
                continue
            p, q = (list(a) if t == 0 else list(b) if t == 1 else [a[i]+t*v[i] for i in (0, 1)]
                    for t in (lo, hi))
            middle = [(p[i]+q[i])/2 for i in (0, 1)]
            reach = min(1e-7, math.dist(p, q)*1e-4)
            n = [-v[1]/math.sqrt(length2)*reach, v[0]/math.sqrt(length2)*reach]
            left, right = (occupied([middle[i]+s*n[i] for i in (0, 1)]) for s in (1, -1))
            if left == right:
                continue
            if not left:
                p, q = q, p
            ka, kb = key(p), key(q)
            points.setdefault(ka, p); points.setdefault(kb, q)
            boundary[ka, kb] = True
    rings = []
    while boundary:
        first = next(iter(boundary)); start, current = first
        del boundary[first]
        ring = [points[start]]; previous = start
        for _ in range(len(edges)*len(edges)+1):
            if current == start:
                break
            ring.append(points[current])
            choices = [b for a, b in boundary if a == current]
            if not choices:
                raise ValueError('Draw a closed porch without crossing its edges.')
            incoming = delta(points[previous], points[current])
            def turn(end):
                outgoing = delta(points[current], points[end])
                return math.atan2(cross(incoming, outgoing), sum(a*b for a,b in zip(incoming,outgoing)))
            end = max(choices, key=turn)
            del boundary[current, end]
            previous, current = current, end
        else:
            raise ValueError('Draw a closed porch without crossing its edges.')
        ring = simplify(ring)
        if len(ring) >= 3 and abs(signed(ring)) > EPS:
            rings.append(ring)
    return rings


def too_thin(poly, host_a, host_b):
    """Check whole legs, not short facade step edges, in the host frame."""
    length = math.dist(host_a, host_b)
    u = [(host_b[i]-host_a[i])/length for i in (0, 1)]
    v = [-u[1], u[0]]
    local = [[round(sum((p[i]-host_a[i])*axis[i] for i in (0,1)), 8) for axis in (u,v)] for p in poly]
    if min(max(p[i] for p in local)-min(p[i] for p in local) for i in (0,1)) < 4-EPS:
        return True
    edges = list(zip(local, local[1:]+local[:1]))
    if any(abs(a[0]-b[0]) > EPS and abs(a[1]-b[1]) > EPS for a,b in edges):
        return False  # Angled unroofed outlines keep their existing size rule.
    for axis in (0,1):
        cuts = sorted({p[axis] for p in local})
        for lo, hi in zip(cuts, cuts[1:]):
            middle = (lo+hi)/2
            spans = sorted(a[1-axis]+(middle-a[axis])*(b[1-axis]-a[1-axis])/(b[axis]-a[axis])
                           for a,b in edges if min(a[axis],b[axis]) < middle < max(a[axis],b[axis]))
            if any(b-a < 4-EPS for a,b in zip(spans[::2],spans[1::2])):
                return True
    return False
