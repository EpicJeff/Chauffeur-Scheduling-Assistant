"""Natural-ground elevation layers, mirrored by static/twin/grade_marks.js."""
import math


def _finite(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def grade_mark_error(mark):
    if not isinstance(mark, dict) or mark.get('kind') not in ('point', 'line'):
        return 'Choose an elevation point or line.'
    points = mark.get('points')
    if not isinstance(points, list) or (len(points) != 1 if mark['kind'] == 'point' else not 2 <= len(points) <= 50):
        return 'Use one point for an elevation point or 2 to 50 points for an elevation line.'
    if any(not isinstance(p, list) or len(p) != 2 or not all(_finite(v) for v in p) for p in points):
        return 'Use finite lot coordinates for each elevation point.'
    heights, blends = mark.get('heights'), mark.get('blends')
    if not isinstance(heights, list) or not isinstance(blends, list) or len(heights) != len(points) or len(blends) != len(points):
        return 'Give each elevation point one height and one blend distance.'
    if any(not _finite(h) or not -50 <= h <= 50 for h in heights):
        return 'Choose elevation heights from -50 to 50 feet.'
    if any(not _finite(w) or not .5 <= w <= 100 for w in blends):
        return 'Choose elevation blends from 0.5 to 100 feet.'
    return None


def _smooth(t):
    t = min(1, max(0, t))
    return t*t*(3-2*t)


def apply_grade_marks(marks, p, height):
    if not marks:
        return height
    boxes = []
    x0 = y0 = math.inf
    x1 = y1 = -math.inf
    for mark in marks:
        points, reach = mark['points'], max(mark['blends'])
        box = (min(q[0] for q in points)-reach, min(q[1] for q in points)-reach,
               max(q[0] for q in points)+reach, max(q[1] for q in points)+reach)
        boxes.append(box)
        x0, y0, x1, y1 = min(x0, box[0]), min(y0, box[1]), max(x1, box[2]), max(y1, box[3])
    if p[0] < x0 or p[0] > x1 or p[1] < y0 or p[1] > y1:
        return height
    for mark, box in zip(marks, boxes):
        points, heights, blends = mark['points'], mark['heights'], mark['blends']
        if p[0] < box[0] or p[0] > box[2] or p[1] < box[1] or p[1] > box[3]:
            continue
        if mark['kind'] == 'point':
            d = math.hypot(p[0]-points[0][0], p[1]-points[0][1])
            if d < blends[0]:
                height += _smooth(1-d/blends[0])*(heights[0]-height)
            continue
        band = total = weighted = 0
        boundary, boundary_height = math.inf, 0
        for i, (a, b) in enumerate(zip(points, points[1:])):
            dx, dy = b[0]-a[0], b[1]-a[1]
            length2 = dx*dx+dy*dy
            t = min(1, max(0, ((p[0]-a[0])*dx+(p[1]-a[1])*dy)/length2)) if length2 else 0
            d = math.hypot(p[0]-a[0]-t*dx, p[1]-a[1]-t*dy)
            width = blends[i]+t*(blends[i+1]-blends[i])
            if d >= width:
                continue
            h, w = heights[i]+t*(heights[i+1]-heights[i]), _smooth(1-d/width)
            band = max(band, w)
            if d < 1e-9:
                if d < boundary:
                    boundary, boundary_height = d, h
            else:
                u = (w/d)**2
                total += u
                weighted += u*h
        if band:
            height += band*((boundary_height if boundary < math.inf else weighted/total)-height)
    return height
