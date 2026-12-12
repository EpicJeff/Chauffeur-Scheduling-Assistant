"""Sloped pad surface, mirroring static/twin/pad_surface.js.

A corner's height is pad['height'] + pad['rise_ft'][i]; its blend is
pad['blends'][i] or pad['blend']. Inside the outline, mean-value coordinates
(Hormann-Floater) interpolate the corners: exact at each corner, linear along
each edge, smooth inside, valid for concave outlines and either winding.
"""
import math

EPS = 1e-9


def sloped(pad):
    return isinstance(pad.get('rise_ft'), list) and any(pad['rise_ft'])


def corner_height(pad, i):
    rise = pad.get('rise_ft')
    return pad['height'] + ((rise[i] if rise and i < len(rise) else 0) or 0)


def corner_blend(pad, i):
    blends = pad.get('blends')
    if isinstance(blends, list) and i < len(blends) and blends[i] is not None:
        return blends[i]
    return pad.get('blend', 6)


def edge_at(pad, i, t):
    """(height, blend) at parameter t (0..1) along edge i."""
    j = (i+1) % len(pad['polygon'])
    h0, h1 = corner_height(pad, i), corner_height(pad, j)
    b0, b1 = corner_blend(pad, i), corner_blend(pad, j)
    return h0+(h1-h0)*t, b0+(b1-b0)*t


def max_blend(pad):
    if not isinstance(pad.get('blends'), list):
        return pad.get('blend', 6)
    return max((corner_blend(pad, i) for i in range(len(pad['polygon']))), default=0)


def height_range(pad):
    if not sloped(pad):
        return pad['height'], pad['height']
    heights = [corner_height(pad, i) for i in range(len(pad['polygon']))]
    return min(heights), max(heights)


def surface_at(pad, p):
    """Pad top at a point inside or on the outline."""
    if not sloped(pad):
        return pad['height']
    poly, (x, y) = pad['polygon'], p[:2]
    n = len(poly)
    s = [(q[0]-x, q[1]-y) for q in poly]
    r = [math.hypot(*v) for v in s]
    for i in range(n):
        if r[i] < EPS:
            return corner_height(pad, i)
    t = [0.0]*n
    for i in range(n):
        j = (i+1) % n
        area = s[i][0]*s[j][1]-s[i][1]*s[j][0]
        dot = s[i][0]*s[j][0]+s[i][1]*s[j][1]
        if abs(area) < EPS*r[i]*r[j]:
            if dot < 0:
                return edge_at(pad, i, r[i]/(r[i]+r[j]))[0]
            continue
        t[i] = (r[i]*r[j]-dot)/area
    total = weighted = 0.0
    for i in range(n):
        w = (t[i-1]+t[i])/r[i]
        total += w
        weighted += w*corner_height(pad, i)
    return weighted/total


def slope_error(pad):
    """Validate the optional per-corner arrays; None when valid."""
    n = len(pad['polygon'])

    def finite(v):
        return type(v) in (int, float) and math.isfinite(v)
    if 'rise_ft' in pad:
        rise = pad['rise_ft']
        if not isinstance(rise, list) or len(rise) != n or not all(finite(v) for v in rise):
            return 'Give a height for every pad corner.'
        if any(not -50 <= v <= 50 or not -50 <= pad['height']+v <= 50 for v in rise):
            return 'Choose pad corner heights and rises from -50 to 50 feet.'
        if not any(rise):
            pad.pop('rise_ft')
    if 'blends' in pad:
        blends = pad['blends']
        if not isinstance(blends, list) or len(blends) != n or not all(finite(v) for v in blends):
            return 'Give a blend for every pad corner.'
        if any(not 0 <= v <= 50 for v in blends):
            return 'Choose pad corner blends from 0 to 50 feet.'
    return None
