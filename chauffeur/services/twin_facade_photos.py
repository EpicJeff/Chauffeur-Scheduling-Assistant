"""Pure facade geometry, labelled sketches and joint photographic metrology.

Coordinates are feet in the building's plan. Camera focal length and principal
point are pixels. A corner mark constrains a vertical line, rather than an
invented height on that line; floor/eave marks similarly constrain wall lines.
This eliminates the prototype's nuisance point coordinates from the solve.
"""
from collections import Counter
from io import BytesIO
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from services import twin_photo_metrology as metrology

FACADE_CONTRACT = 2
_ANGLES = {'front': 0, 'front-right': 42, 'right': 90, 'rear-right': 138,
           'rear': 180, 'rear-left': 222, 'left': 270, 'front-left': 318}


def _finite_number(value):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def parse_marks(answer, context):
    """One sketch/photo pair. Keep visible partial frames without inventing pixels."""
    problems = []

    def bad(path, message):
        problems.append(f'{path}: {message}')

    def known(value, ids):
        return isinstance(value, str) and value in ids

    number = _finite_number

    if not isinstance(answer, dict):
        return {}, ['facade_measure: expected an object']
    keys = ('corners', 'floors', 'eaves', 'openings')
    size = context.get('photo_size')
    if (not isinstance(size, (list, tuple)) or len(size) != 2
            or not all(number(n) and n > 0 for n in size)):
        bad('facade_measure', 'expected the photo size in context')
        return {}, problems
    walls = {w['id'] for w in context.get('walls', [])}
    corners = set(context.get('corners', []))

    def point(p):
        return (isinstance(p, list) and len(p) == 2 and all(number(n) for n in p)
                and all(-.02 * limit <= n <= 1.02 * limit for n, limit in zip(p, size)))

    out = {}
    for key in keys:
        rows = answer.get(key)
        if not isinstance(rows, list):
            bad('facade_measure.' + key, 'expected a list')
            continue
        out[key] = []
        for i, row in enumerate(rows):
            path = f'facade_measure.{key}[{i}]'
            field, ids = ('corner', corners) if key == 'corners' else ('wall', walls)
            if not isinstance(row, dict) or not known(row.get(field), ids):
                bad(path, 'dropped an unknown ' + field + ' id')
                continue
            if key != 'openings':
                points = row.get('points')
                if not isinstance(points, list) or len(points) != 2 or not all(point(p) for p in points) or points[0] == points[1]:
                    bad(path, 'expected two distinct finite photo points')
                    continue
                out[key].append({field: row[field], 'points': points})
                continue
            points = row.get('corners')
            if row.get('kind') not in ('window', 'door', 'garage') or not isinstance(points, list) or len(points) != 4:
                bad(path, 'expected an opening kind and four corners')
                continue
            kept = []
            for p in points:
                # Some models return [x,null] for an occluded corner. It is
                # missing evidence, not a pixel at y=0 and not a lost frame.
                if p is None or (isinstance(p, list) and len(p) == 2 and p[1] is None and number(p[0])):
                    kept.append(None)
                elif point(p):
                    kept.append(p)
                else:
                    break
            if len(kept) != 4 or not any(kept[j] is not None for j in (0, 3)) or not any(kept[j] is not None for j in (1, 2)):
                bad(path, 'expected finite corners on both left and right edges')
                continue
            item = {'wall': row['wall'], 'kind': row['kind'], 'corners': kept}
            if row.get('bay') is True:
                item['bay'] = True
            out[key].append(item)
    return out, problems


def _frame(wall):
    a, b = np.asarray(wall['from'], float), np.asarray(wall['to'], float)
    length = float(np.linalg.norm(b - a))
    return a, (b - a) / length, length


def _inside(point, polygon):
    x, y = point
    return sum((a[1] > y) != (b[1] > y) and x < a[0] + (y-a[1])*(b[0]-a[0])/(b[1]-a[1])
               for a, b in zip(polygon, polygon[1:] + polygon[:1])) % 2 == 1


def _cross(a, b):
    return a[0]*b[1] - a[1]*b[0]


def contexts(building):
    """Canonical outside runs, corners and drawn door references, independent of order.

    Both draft joints and the normalized from/to representation are accepted.
    Geometry stays on the drawn wall line; dimensions here are starting guesses,
    never observations used to constrain the measured plates or openings.
    """
    levels = {l['id']: {'base': float(l.get('elevation', 0)),
                        'plate': float(l.get('elevation', 0) + l.get('ceiling', 9))}
              for l in building.get('levels', [])}
    order = sorted(levels, key=lambda k: (levels[k]['base'], k))
    joints = {j['id']: j['at'] for j in building.get('joints', [])}
    originals, runs = {}, []
    for w in building.get('walls', []):
        if not w.get('exterior') or w.get('level') not in levels or w.get('state') in ('ghost', 'proposal'):
            continue
        ends = [w.get('from'), w.get('to')]
        if not all(p is not None for p in ends):
            ends = [joints.get(j) for j in w.get('joints', [])]
        if len(ends) != 2 or any(p is None for p in ends) or math.dist(*ends) < .01:
            continue
        a, b = sorted(tuple(map(float, p)) for p in ends)
        originals[w['id']] = {**w, 'from': ends[0], 'to': ends[1]}
        runs.append({'level': w['level'], 'from': a, 'to': b, 'sources': [w['id']]})
    runs.sort(key=lambda w: (order.index(w['level']), w['from'], w['to'], w['sources']))
    # A fixed ordering and canonical endpoints make all merge choices repeatable.
    changed = True
    while changed:
        changed = False
        for i, first in enumerate(runs):
            a, u, length = _frame(first)
            for j in range(i+1, len(runs)):
                second = runs[j]
                if second['level'] != first['level']:
                    continue
                points = np.array([second['from'], second['to']])
                if max(abs(_cross(u, p-a)) for p in points) > .06:
                    continue
                lo, hi = sorted((points-a) @ u)
                if min(length, hi) - max(0, lo) < -.4:
                    continue
                first.update({'from': tuple(a+u*min(0, lo)), 'to': tuple(a+u*max(length, hi)),
                              'sources': sorted(first['sources']+second['sources'])})
                runs.pop(j)
                changed = True
                break
            if changed:
                break
    runs.sort(key=lambda w: (order.index(w['level']), w['from'], w['to']))
    corners = {}
    for i, w in enumerate(runs, 1):
        w['id'], w['corners'] = f'W{i}', []
        for p in (w['from'], w['to']):
            cid = next((k for k, c in corners.items() if c['level'] == w['level'] and math.dist(p, c['at']) <= .5), None)
            if cid is None:
                cid = f'c{len(corners)+1}'
                corners[cid] = {'level': w['level'], 'at': list(p)}
            w['corners'].append(cid)

    rooms = {r.get('id', f'room{i}'): r for i, r in enumerate(sorted(building.get('rooms', []),
             key=lambda r: (r.get('level', ''), r.get('name', ''), repr(r.get('polygon', [])))))}
    lowest = order[0] if order else None
    for w in runs:
        lid = w['level']
        a, u, _ = _frame(w)
        m = (a+np.asarray(w['to']))/2
        n = np.array([-u[1], u[0]])
        level_runs = [q for q in runs if q['level'] == lid]
        degree = Counter(c for q in level_runs for c in q['corners'])
        closed = all(v == 2 for v in degree.values())
        outline = next(l.get('outline', []) for l in building['levels'] if l['id'] == lid)
        if outline or closed:
            # Ray parity over the edges also works for multiple closed loops.
            inside = (_inside(m+n*.15, outline) if outline else
                      sum((q['from'][1] > (m+n*.15)[1]) != (q['to'][1] > (m+n*.15)[1])
                          and (m+n*.15)[0] < q['from'][0] + ((m+n*.15)[1]-q['from'][1]) *
                          (q['to'][0]-q['from'][0])/(q['to'][1]-q['from'][1]) for q in level_runs) % 2)
            if inside:
                n = -n
        else:
            interior = [np.mean(r.get('polygon') or r.get('outline'), axis=0)
                        for r in rooms.values() if r.get('level') == lid and (r.get('polygon') or r.get('outline'))]
            centre = (min(interior, key=lambda p: np.linalg.norm(p-m)) if interior else
                      np.mean([q[k] for q in level_runs for k in ('from', 'to')], axis=0))
            if (centre-m) @ n > 0:
                n = -n
        w.update(normal=n.tolist(), base=levels[lid]['base'], floor_anchor=False, floor_spans=[])
        w['from'], w['to'] = list(w['from']), list(w['to'])

    doors = []
    for o in sorted(building.get('openings', []), key=lambda o: (o.get('id', ''), o.get('wall', ''),
                                                               o.get('at', 0), o.get('kind', ''))):
        original = originals.get(o.get('wall'))
        if not original or o.get('kind') not in ('door', 'slider', 'garage') or o.get('state') in ('ghost', 'proposal'):
            continue
        w = next(q for q in runs if o['wall'] in q['sources'])
        a, u, _ = _frame(original)
        centre = a+u*o.get('at', 0)
        width = o.get('width', 3)
        doors.append({'wall': w['id'], 'kind': 'door' if o['kind']=='slider' else o['kind'], 'from': (centre-u*width/2).tolist(),
                      'to': (centre+u*width/2).tolist(), 'sill': o.get('sill', 0), 'head': o.get('head', 7)})
        refs = o.get('rooms', [])
        if not refs:
            refs = [o.get(k) for k in ('room', 'room_a', 'room_b') if o.get(k)]
        adjacent = [rooms[r] for r in refs if isinstance(r, str) and r in rooms]
        if not adjacent:
            adjacent = [r for r in rooms.values() if r.get('level') == w['level']
                        and (r.get('polygon') or r.get('outline'))
                        and _inside(centre-np.asarray(w['normal'])*.5, r.get('polygon') or r['outline'])]
        may_be_garage = False
        if not adjacent:
            inside = centre-np.asarray(w['normal'])*.5
            for g in building.get('openings', []):
                gw = originals.get(g.get('wall'))
                if g.get('kind')!='garage' or not gw or gw['level']!=w['level'] or g.get('state') in ('ghost', 'proposal'):
                    continue
                run = next(q for q in runs if g['wall'] in q['sources'])
                ga, gu, _ = _frame(gw)
                offset = ga+gu*g.get('at', 0)-inside
                normal = np.asarray(run['normal'])
                if -.6 <= offset@normal <= 26 and abs(_cross(normal, offset)) <= g.get('width', 8)/2+6:
                    may_be_garage = True
                    break
        house_door = (all(r.get('kind') != 'garage' and 'garage' not in r.get('name', '').casefold() for r in adjacent)
                      if adjacent else not may_be_garage)
        if w['level'] == lowest and o['kind'] in ('door', 'slider') and house_door:
            w['floor_anchor'] = True
            origin, direction, _ = _frame(w)
            station = float((centre-origin) @ direction)
            w['floor_spans'].append([station-width/2, station+width/2])
    for w in runs:
        del w['sources']
        w['floor_spans'].sort()
    return {'walls': runs, 'corners': corners, 'levels': {k: levels[k] for k in order},
            'doors': doors, 'ground': levels[lowest]['base'] if lowest else 0, 'lowest': lowest}


def _start(context, side, size):
    pts = np.array([w[k] for w in context['walls'] for k in ('from', 'to')])
    mid = (pts.min(0)+pts.max(0))/2
    radius = max(10., np.linalg.norm(pts.max(0)-pts.min(0)))
    angle = math.radians(_ANGLES[side])
    d = np.array([math.sin(angle), -math.cos(angle)])
    return np.array([size[0], *(mid+d*radius*.9), context['ground']+5,
                     math.atan2(-d[0], -d[1]), .05, 0., size[0]/2, size[1]/2])


def _project(camera, points):
    """Batched projection; share the established yaw/pitch/roll convention."""
    forward, right, up = metrology._axes(camera[..., :7])
    delta = points-camera[..., 1:4]
    depth = np.sum(delta*forward, axis=-1)
    scale = camera[..., 0]/np.maximum(depth, .1)
    uv = np.stack([camera[..., 7]+scale*np.sum(delta*right, axis=-1),
                   camera[..., 8]-scale*np.sum(delta*up, axis=-1)], axis=-1)
    return uv, depth


def sketch(context, side):
    """PNG bytes and visible ids; perspective ray depth prevents hidden labels."""
    width, height = 1400, 900
    image = Image.new('RGB', (width, height), 'white')
    if not context['walls']:
        buffer = BytesIO()
        image.save(buffer, 'PNG')
        return buffer.getvalue(), [], []
    camera = _start(context, side, (width, height))
    camera[3] = context['ground']+14
    camera[5] = -.025
    # Fit the whole wall envelope into the sketch, independent of house size.
    envelope = [[*w[k], z] for w in context['walls'] for k in ('from', 'to')
                for z in (w['base'], context['levels'][w['level']]['plate'])]
    uv, _ = _project(camera, np.array(envelope))
    scale = min((width-140)/max(np.ptp(uv[:, 0]), 1), (height-140)/max(np.ptp(uv[:, 1]), 1))
    camera[0] *= scale
    uv, _ = _project(camera, np.array(envelope))
    camera[7:9] += np.array([width/2, height/2])-(uv.min(0)+uv.max(0))/2
    ids = np.zeros((height, width), np.int32)
    depths = np.full((height, width), np.inf)
    yy, xx = np.mgrid[:height, :width]
    fw, right, up = metrology._axes(camera[:7])
    rays = fw + (xx[..., None]-camera[7])/camera[0]*right - (yy[..., None]-camera[8])/camera[0]*up
    for i, w in enumerate(context['walls'], 1):
        a, b = np.array(w['from']), np.array(w['to'])
        n = np.array([*w['normal'], 0.])
        if (camera[1:3]-(a+b)/2) @ n[:2] <= 0:
            continue
        base, top = w['base'], context['levels'][w['level']]['plate']
        poly, _ = _project(camera, np.array([[*a, base], [*b, base], [*b, top], [*a, top]]))
        mask = Image.new('1', (width, height))
        ImageDraw.Draw(mask).polygon([tuple(p) for p in poly], fill=1)
        denominator = rays @ n
        distance = np.divide((np.array([*a, base])-camera[1:4]) @ n, denominator,
                             out=np.full_like(denominator, np.inf), where=np.abs(denominator) > 1e-9)
        take = np.asarray(mask) & (distance > 0) & (distance < depths)
        depths[take], ids[take] = distance[take], i
    raster = np.array(image)
    visible = []
    for i, w in enumerate(context['walls'], 1):
        ys, xs = np.nonzero(ids == i)
        if len(xs) < 150 or np.ptp(xs) < 10:
            continue
        visible.append(w['id'])
        raster[ids == i] = (232, 240, 252) if w['level'] == context['lowest'] else (253, 234, 211)
    image = Image.fromarray(raster)
    font = ImageFont.load_default(20)
    for i, w in enumerate(context['walls'], 1):
        if w['id'] not in visible:
            continue
        layer = image.copy()
        draw = ImageDraw.Draw(layer)
        base, top = w['base'], context['levels'][w['level']]['plate']
        a, b = w['from'], w['to']
        poly, _ = _project(camera, np.array([[*a, base], [*b, base], [*b, top], [*a, top]]))
        draw.line([tuple(p) for p in [*poly, poly[0]]], fill='navy', width=3)
        for door in context['doors']:
            if door['wall'] != w['id']:
                continue
            p, q = door['from'], door['to']
            box, _ = _project(camera, np.array([[*p, base+door['sill']], [*q, base+door['sill']],
                                              [*q, base+door['head']], [*p, base+door['head']]]))
            draw.line([tuple(p) for p in [*box, box[0]]], fill='gray', width=3)
            middle = box.mean(0)
            draw.text(tuple(middle), 'garage door' if door['kind'] == 'garage' else 'door', fill='gray', font=font, anchor='mm')
        image.paste(layer, mask=Image.fromarray(np.uint8(ids == i)*255))
    draw = ImageDraw.Draw(image)
    for i, w in enumerate(context['walls'], 1):
        if w['id'] in visible:
            ys, xs = np.nonzero(ids == i)
            p = (int(np.median(xs)), int(np.percentile(ys, 22)))
            draw.text(p, w['id'], fill='navy', font=font, anchor='mm', stroke_width=3, stroke_fill='white')
    shown = []
    for cid, c in context['corners'].items():
        mine = {i for i, w in enumerate(context['walls'], 1) if cid in w['corners'] and w['id'] in visible}
        level = context['levels'][c['level']]
        uv, _ = _project(camera, np.array([[*c['at'], (level['base']+level['plate'])/2]]))
        x, y = map(round, uv[0])
        if not (0 <= x < width and 0 <= y < height) or not mine.intersection(np.unique(ids[max(0,y-3):y+4, max(0,x-6):x+7])):
            continue
        shown.append(cid)
        draw.text((x+4, y), cid, fill='red', font=font, stroke_width=2, stroke_fill='white')
        draw.ellipse((x-3, y-3, x+3, y+3), fill='red')
    buffer = BytesIO()
    image.save(buffer, 'PNG')
    return buffer.getvalue(), visible, shown


def _intersect(camera, pixels, wall):
    fw, right, up = metrology._axes(camera[:7])
    points = np.asarray(pixels, float)
    rays = fw+(points[:, 0, None]-camera[7])/camera[0]*right-(points[:, 1, None]-camera[8])/camera[0]*up
    a, u, _ = _frame(wall)
    n = np.array(wall['normal'])
    den = rays[:, :2] @ n
    if np.any(abs(den) < 1e-7):
        raise ValueError('wall is edge-on')
    distance = ((a-camera[1:3]) @ n)/den
    xyz = camera[1:4]+distance[:, None]*rays
    return (xyz[:, :2]-a) @ u, xyz[:, 2]


class _WorkLimit(RuntimeError):
    pass


WORK_LIMIT = 1000


def _is_high(context, wall, sill, head, plate):
    """A frame whose middle is above the eave is in the gable. Upstairs frames
    often end just under the eave, so a head a few inches over it is no sign.
    On the lowest storey a head over the plate can also be a tall entry window.
    """
    return (sill+head)/2 > plate or wall['level'] == context['lowest'] and head > plate


class _Fit:
    """Small batched LM fit with no per-pixel Python in the optimization loop."""
    def __init__(self, context, photos, anchors, groups, cameras, initial=None, *, check_live=None, work=None):
        self.check_live = check_live
        self.work = work
        self.photos, self.context = photos, context
        self.pi = {p['photo']: i for i, p in enumerate(photos)}
        self.walls = {w['id']: w for w in context['walls']}
        self.values = list(np.concatenate([cameras[p['photo']] for p in photos]))
        self.ix = {}
        self.initial = initial or {}
        self.constants, self.along, self.along_ix, self.z_ix, self.depth_ix, self.normals, self.camera_ix = [], [], [], [], [], [], []
        self.lines, self.line_obs, self.line_sig, self.line_tags = [], [], [], []
        self.points, self.point_obs, self.point_sig, self.point_tags = [], [], [], []

        def variable(name, value):
            if name not in self.ix:
                self.ix[name] = len(self.values)
                self.values.append(self.initial.get(name, value))
            return self.ix[name]

        def point(photo, const, *, along=None, station=-1, z=-1, depth=-1, normal=None):
            self.constants.append(const)
            self.along.append([0., 0., 0.] if along is None else [*along, 0.])
            self.along_ix.append(station)
            self.z_ix.append(z)
            self.depth_ix.append(depth)
            self.normals.append([0., 0., 0.] if normal is None else [*normal, 0.])
            self.camera_ix.append(self.pi[photo])
            return len(self.constants)-1

        for mark in anchors:
            photo, kind, row, tag = mark['photo'], mark['kind'], mark['row'], mark['tag']
            if kind == 'corners':
                corner = context['corners'][row['corner']]
                base = context['levels'][corner['level']]['base']
                ends = [point(photo, [*corner['at'], base+z]) for z in (0, 10)]
            else:
                w = self.walls[row['wall']]
                z = variable('plate:'+w['level'], context['levels'][w['level']]['plate']) if kind == 'eaves' else -1
                ends = [point(photo, [*w[k], 0. if kind == 'eaves' else context['ground']], z=z) for k in ('from', 'to')]
            for obs in row['points']:
                self.lines.append(ends)
                self.line_obs.append(obs)
                self.line_sig.append(3*photos[self.pi[photo]]['size'][0]/1300)
                self.line_tags.append(tag)
        for group in groups:
            name, w = group['name'], self.walls[group['wall']]
            a, u, length = _frame(w)
            estimates = group['estimates']
            centre = float(np.median([e['center'] for e in estimates]))
            width = float(np.median([e['width'] for e in estimates]))
            left = variable(name+':l', centre-width/2)
            right = variable(name+':r', centre+width/2)
            sill = variable(name+':sill', np.median([e['sill'] for e in estimates]))
            head = variable(name+':head', np.median([e['head'] for e in estimates]))
            bay = any(e['row'].get('bay') is True for e in estimates)
            depth = variable(name+':depth', 1.) if bay else -1
            normal = w['normal']
            outside_right = np.array([-normal[1], normal[0]])
            left_right = (left, right) if u @ outside_right > 0 else (right, left)
            for e in estimates:
                for i, obs in enumerate(e['row']['corners']):
                    if obs is None:
                        continue
                    station = left_right[0 if i in (0, 3) else 1]
                    z = sill if i < 2 else head
                    idx = point(e['photo'], [*a, 0.], along=u, station=station, z=z, depth=depth, normal=normal)
                    self.points.append(idx)
                    self.point_obs.append(obs)
                    self.point_sig.append(3*photos[self.pi[e['photo']]]['size'][0]/1300)
                    self.point_tags.append(e['tag'])
        self.t = np.asarray(self.values, float)
        self.depth_variables = [i for name, i in self.ix.items() if name.endswith(':depth')]
        self.t0 = self.t.copy()
        self.constants = np.asarray(self.constants, float).reshape(-1, 3)
        for key in ('along', 'normals'):
            setattr(self, key, np.asarray(getattr(self, key), float).reshape(-1, 3))
        for key in ('along_ix', 'z_ix', 'depth_ix', 'camera_ix', 'lines', 'points'):
            setattr(self, key, np.asarray(getattr(self, key), int))
        self.lines = self.lines.reshape(-1, 2)
        self.line_obs = np.asarray(self.line_obs).reshape(-1, 2)
        self.point_obs = np.asarray(self.point_obs).reshape(-1, 2)
        self.line_sig = np.asarray(self.line_sig)
        self.point_sig = np.asarray(self.point_sig)
        self.sizes = np.asarray([p['size'] for p in photos], float)

    def projection(self, parameters):
        t = np.atleast_2d(parameters)
        xyz = np.broadcast_to(self.constants, (len(t), *self.constants.shape)).copy()
        xyz += (t[:, np.maximum(self.along_ix, 0)]*(self.along_ix >= 0))[..., None]*self.along
        xyz += (t[:, np.maximum(self.depth_ix, 0)]*(self.depth_ix >= 0))[..., None]*self.normals
        xyz[..., 2] += t[:, np.maximum(self.z_ix, 0)]*(self.z_ix >= 0)
        cameras = t[:, :9*len(self.photos)].reshape(len(t), len(self.photos), 9)
        return (*_project(cameras[:, self.camera_ix], xyz), cameras)

    def raw(self, t):
        uv, _, _ = self.projection(t)
        ends = uv[:, self.lines]
        v = ends[:, :, 1]-ends[:, :, 0]
        d = self.line_obs-ends[:, :, 0]
        line = (v[..., 0]*d[..., 1]-v[..., 1]*d[..., 0])/np.maximum(np.linalg.norm(v, axis=-1), 1e-8)
        point = uv[:, self.points]-self.point_obs
        return line, point

    def residual(self, parameters, robust=True):
        t = np.atleast_2d(parameters)
        line, point = self.raw(t)
        errors = np.concatenate((line/self.line_sig, (point/self.point_sig[None, :, None]).reshape(len(t), -1)), axis=1)
        if robust:
            errors = np.sign(errors)*np.sqrt(2*(np.sqrt(1+errors**2)-1))
        c = t[:, :9*len(self.photos)].reshape(len(t), len(self.photos), 9)
        priors = np.stack(((c[..., 7]-self.sizes[:, 0]/2)/60,
                           (c[..., 8]-self.sizes[:, 1]/2)/60, c[..., 6]/.03,
                           np.log(np.maximum(c[..., 0]/self.sizes[:, 0], .05))/.4,
                           (c[..., 3]-self.context['ground']-5)/4), axis=-1).reshape(len(t), -1)
        geometry = (t[:, 9*len(self.photos):]-self.t0[9*len(self.photos):])/60
        depth = self.depth_variables
        rows = [errors, priors, geometry]
        if depth:
            rows.append((t[:, depth]-1)/1.)
        result = np.concatenate(rows, axis=1)
        return result if np.ndim(parameters) == 2 else result[0]

    def solve(self, iterations=85, covariance=False, robust=True):
        t = self.t.copy()
        damping = .01
        r = self.residual(t, robust=robust)
        cost = r @ r
        for _ in range(iterations):
            if self.check_live:
                self.check_live()
            if self.work is not None:
                self.work['remaining'] -= max(1, len(t)//30)
                if self.work['remaining'] < 0:
                    raise _WorkLimit('counted fit work limit reached')
            h = 1e-5*np.maximum(1, abs(t))
            jac = (self.residual(t+np.diag(h), robust=robust)-r).T/h
            normal, gradient = jac.T @ jac, jac.T @ r
            accepted = False
            for _ in range(10):
                if self.check_live:
                    self.check_live()
                step = np.linalg.solve(normal+damping*np.diag(np.diag(normal)+1e-9), gradient)
                trial = t-step
                c = trial[:9*len(self.photos)].reshape(-1, 9)
                if (np.isfinite(trial).all() and (c[:, 0] > self.sizes[:, 0]*.1).all()
                        and (c[:, 0] < self.sizes[:, 0]*6).all() and (abs(c[:, 5]) < 1.2).all()
                        and (trial[self.depth_variables] >= 0).all()):
                    rr = self.residual(trial, robust=robust)
                    cc = rr @ rr
                    if cc < cost:
                        accepted = True
                        break
                damping *= 4
            if not accepted:
                break
            gain = cost-cc
            t, r, cost = trial, rr, cc
            damping = max(damping/5, 1e-9)
            if gain < 1e-7:
                break
        self.t = t
        self.cost = cost
        self.cov = None
        if covariance:
            raw = self.residual(t, robust=False)
            h = 1e-5*np.maximum(1, abs(t))
            jac = (self.residual(t+np.diag(h), robust=False)-raw).T/h
            dof = max(1, len(raw)-len(t))
            self.cov = np.linalg.pinv(jac.T @ jac, rcond=1e-12)*max(1., float(raw @ raw)/dof)
        return self

    def cameras(self):
        return {p['photo']: self.t[9*i:9*i+9].copy() for i, p in enumerate(self.photos)}

    def geometry(self):
        return {n: float(self.t[i]) for n, i in self.ix.items()}

    def errors(self):
        line, point = self.raw(self.t)
        errors = {}
        for tag, value, sig in zip(self.line_tags, abs(line[0]), self.line_sig):
            errors[tag] = max(errors.get(tag, 0.), float(value/sig))
        for tag, value, sig in zip(self.point_tags, np.max(abs(point[0]), axis=1), self.point_sig):
            errors[tag] = max(errors.get(tag, 0.), float(value/sig))
        return errors

    def error(self, coefficients):
        vector = np.zeros(len(self.t))
        for name, weight in coefficients.items():
            if name in self.ix:
                vector[self.ix[name]] = weight
        return float(math.sqrt(max(0., vector @ self.cov @ vector))+.1)


def _estimate(wall, row, camera, photo, tag):
    valid = [(i, p) for i, p in enumerate(row['corners']) if p is not None]
    plane = wall
    if row.get('bay') is True:
        # Start on the same one-foot depth prior as the joint fit. Backcasting
        # a projecting bay onto the wall itself can put its apparent centre
        # several feet past an end in a grazing view, or into the next window.
        offset = np.asarray(wall['normal'])
        plane = {**wall, 'from': (np.asarray(wall['from'])+offset).tolist(),
                 'to': (np.asarray(wall['to'])+offset).tolist()}
    station, z = _intersect(camera, [p for _, p in valid], plane)
    left, right = [], []
    sill, head = [], []
    for (i, _), s, h in zip(valid, station, z):
        (left if i in (0, 3) else right).append(s)
        (sill if i < 2 else head).append(h)
    ends = sorted((float(np.mean(left)), float(np.mean(right))))
    return {'photo': photo, 'row': row, 'tag': tag, 'center': sum(ends)/2,
            'width': ends[1]-ends[0], 'sill': float(np.mean(sill)) if sill else wall['base']+2,
            'head': float(np.mean(head)) if head else wall['base']+7,
            'sd': 2. if row.get('bay') is True else .5,
            'square': abs(np.dot(camera[1:3]-(np.array(wall['from'])+wall['to'])/2, wall['normal'])) /
            max(1., np.linalg.norm(camera[1:3]-(np.array(wall['from'])+wall['to'])/2)),
            'full': len(valid) == 4}


def _group(estimates, walls, rejected):
    """Match within bands, then collapse overlaps without duplicate-photo evidence."""
    groups = []
    for e in sorted(estimates, key=lambda e: (e['row']['wall'], e['row']['kind'], e['center'], e['photo'], e['tag'])):
        row = e['row']
        # The named wall gives the normal storey band; high openings
        # form a separate band so a gable cannot merge into a window below.
        w = walls[row['wall']]
        band = (w['level'], e.get('high', False))
        candidates = [g for g in groups if g['wall'] == row['wall'] and g['kind'] == row['kind'] and g['band'] == band
                      and abs(np.median([q['center'] for q in g['estimates']])-e['center']) < max(2., min(4., 2*e['sd']))
                      and e['photo'] not in [q['photo'] for q in g['estimates']]]
        if candidates:
            min(candidates, key=lambda g: abs(g['estimates'][0]['center']-e['center']))['estimates'].append(e)
        else:
            groups.append({'wall': row['wall'], 'kind': row['kind'], 'band': band, 'estimates': [e], 'spread': 0.})
    changed = True
    while changed:
        changed = False
        for i, g in enumerate(groups):
            c = float(np.median([e['center'] for e in g['estimates']]))
            width = float(np.median([e['width'] for e in g['estimates']]))
            for j in range(i+1, len(groups)):
                h = groups[j]
                if (g['wall'], g['kind'], g['band']) != (h['wall'], h['kind'], h['band']):
                    continue
                hc = float(np.median([e['center'] for e in h['estimates']]))
                hw = float(np.median([e['width'] for e in h['estimates']]))
                if min(c+width/2, hc+hw/2)-max(c-width/2, hc-hw/2) <= .5*min(width, hw):
                    continue
                merged = g['estimates']+h['estimates']
                unique = {}
                for e in sorted(merged, key=lambda e: (-e['full'], -e['square'], e['tag'])):
                    if e['photo'] in unique:
                        rejected.append({'reason': 'overlapping marks in one photo; kept the better supported frame', 'photo': e['photo'], 'wall': g['wall']})
                    else:
                        unique[e['photo']] = e
                g['estimates'] = list(unique.values())
                groups.pop(j)
                changed = True
                break
            if changed:
                break
    for i, g in enumerate(groups):
        g['name'] = f'opening{i}'
        widths = [e['width'] for e in g['estimates']]
        g['spread'] = max(widths)-min(widths)
        if g['spread'] > .75:
            full = [e for e in g['estimates'] if e['full']]
            if full:
                best = max(full, key=lambda e: (e['square'], -e['photo']))
                keep = [e for e in full if abs(e['width']-best['width']) <= .75]
                for e in g['estimates']:
                    if e not in keep:
                        rejected.append({'reason': 'width disagreement; preferred unhidden side edges and the squarest view', 'photo': e['photo'], 'wall': g['wall']})
                g['estimates'] = keep
        # Use the independently fitted anchor cameras to find an odd photo
        # before it can move its principal point to sacrifice the good anchors.
        # Two agreeing views are required; a pair alone cannot pick a winner.
        ee = g['estimates']
        if len(ee) >= 3:
            coordinates = ('sill', 'head') if any(e['row'].get('bay') is True for e in ee) else ('center', 'sill', 'head')
            vectors = np.array([[e[k] for k in coordinates] for e in ee])
            distances = np.max(abs(vectors[:, None]-vectors[None, :]), axis=-1)
            support = distances <= .75
            best = max(range(len(ee)), key=lambda j: (int(support[j].sum()), ee[j]['square'], -ee[j]['photo']))
            if support[best].sum() >= 2:
                kept = []
                for j, e in enumerate(ee):
                    if support[best, j]:
                        kept.append(e)
                    else:
                        rejected.append({'reason': 'odd photo opening disagrees with two independently anchored views',
                                         'photo': e['photo'], 'wall': g['wall']})
                g['estimates'] = kept
    return groups


def _trim_photos(photos, anchors, groups, totals, records):
    counts = Counter(a['photo'] for a in anchors)
    counts.update(e['photo'] for g in groups for e in g['estimates'])
    lost = {p['photo'] for p in photos if counts[p['photo']] < totals[p['photo']]*2/3
            or sum(a['photo'] == p['photo'] and a['kind'] != 'eaves' for a in anchors) < 3}
    for row in records:
        if row['photo'] in lost:
            row.update(used=False, reason='photo lost more than a third of its marks or has too few anchors')
    photos = [p for p in photos if p['photo'] not in lost]
    anchors = [a for a in anchors if a['photo'] not in lost]
    for g in groups:
        g['estimates'] = [e for e in g['estimates'] if e['photo'] not in lost]
    return photos, anchors, [g for g in groups if g['estimates']]


def _merge_fitted_overlaps(fit, groups, rejected):
    """Reconcile spans after the camera/depth solve, not only before matching."""
    values, errors = fit.geometry(), fit.errors()
    merged = False
    for i, g in enumerate(groups):
        name = g['name']
        left, right = sorted((values[name+':l'], values[name+':r']))
        for j in range(len(groups)-1, i, -1):
            h = groups[j]
            if (g['wall'], g['kind'], g['band']) != (h['wall'], h['kind'], h['band']):
                continue
            other = h['name']
            lo, hi = sorted((values[other+':l'], values[other+':r']))
            if min(right, hi)-max(left, lo) <= .5*min(right-left, hi-lo):
                continue
            unique = {}
            for e in sorted(g['estimates']+h['estimates'],
                            key=lambda e: (-e['full'], errors.get(e['tag'], math.inf), -e['square'], e['tag'])):
                if e['photo'] in unique:
                    rejected.append({'photo': e['photo'], 'wall': g['wall'],
                                     'reason': 'overlapping fitted openings in one photo; kept the better supported frame'})
                else:
                    unique[e['photo']] = e
            g['estimates'] = list(unique.values())
            g['spread'] = max(g['spread'], h['spread'])
            groups.pop(j)
            merged = True
    return merged


def _valid_camera(context, photo, camera):
    start = _start(context, photo['side'], photo['size'])
    points = np.array([w[k] for w in context['walls'] for k in ('from', 'to')])
    middle = (points.min(0)+points.max(0))/2
    return (np.isfinite(camera).all() and (camera[1:3]-middle) @ (start[1:3]-middle) > 0
            and math.cos(camera[4]-start[4]) > .25 and abs(camera[6]) < .35)


def _anchor_fit(context, photo, anchors, start, *, factory=_Fit):
    """A bad edge must not turn the initial pose into a false consensus.

    Clean photos take one batched fit. Only a contradictory anchor set tries
    deterministic leave-one-out hypotheses, ranked against *all* the marks.
    """
    p = photo['photo']
    fit = factory(context, [photo], anchors, [], {p: start}).solve(iterations=45)
    errors = fit.errors()
    if max(errors.values(), default=0) <= 5:
        return fit

    def rank(candidate):
        ee = candidate.errors()
        good = [value for value in ee.values() if value <= 5]
        return len(good), -float(np.mean(np.square(good))) if good else -math.inf

    best, best_rank = fit, rank(fit)
    # Try the initially suspicious marks first, but score every hypothesis on
    # the original set so dropping an easy good edge cannot win by omission.
    indices = sorted(range(len(anchors)), key=lambda i: (-errors.get(anchors[i]['tag'], 0), anchors[i]['tag']))
    for index in indices[:4]:
        subset = anchors[:index]+anchors[index+1:]
        if sum(a['kind'] != 'eaves' for a in subset) < 3:
            continue
        try:
            hypothesis = factory(context, [photo], subset, [], {p: start}).solve(iterations=45)
            if not _valid_camera(context, photo, hypothesis.cameras()[p]):
                continue
            scored = factory(context, [photo], anchors, [], hypothesis.cameras(), hypothesis.geometry())
            candidate_rank = rank(scored)
            if candidate_rank > best_rank:
                best, best_rank = scored, candidate_rank
            if best_rank[0] >= len(anchors)-1 and best_rank[1] > -.25:
                break
        except (ValueError, np.linalg.LinAlgError, FloatingPointError):
            continue
    return best


def _implausible_sills(context, estimates, *, floor_anchor=False):
    walls = {w['id']: w for w in context['walls']}
    low = [e for e in estimates if walls[e['row']['wall']]['level'] == context['lowest']]
    doors = [e['sill']-context['ground'] for e in low if e['row']['kind'] in ('door', 'slider')]
    windows = [e['sill']-context['ground'] for e in low
               if e['row']['kind'] == 'window' and not e.get('high') and not e['row'].get('bay')]
    garages = [e['sill']-context['ground'] for e in low if e['row']['kind']=='garage']
    return (not floor_anchor and any(s < -5 or s > 2.5 for s in garages)
            or bool(doors) and abs(float(np.median(doors))) > 2.5
            or len(windows) >= 2 and float(np.median(windows)) < -2.5)


def solve(context, reads, *, check_live=None):
    """Fit photos alone, match their frames, then jointly fit and reject outliers.

    All rejected observations retain a plain reason. Inputs are never changed;
    an empty or unusable set is a normal result, not an exception. Plates use
    absolute building elevations; opening sill/head use their wall's floor.
    Cameras are [focal_px, x, y, z, yaw, pitch, roll, principal_x, principal_y],
    with angles in radians and plan/elevation coordinates in feet.
    """
    result = {'photos': [], 'plates': {}, 'openings': [], 'rejected': []}
    walls = {w['id']: w for w in context['walls']}
    if not reads:
        return result
    photos, anchors, estimates, cameras = [], [], [], {}
    totals = {}
    # Shared deterministic budget: one unit per LM iteration per 30 parameters.
    # Exhaustion discards the unfinished joint result, never approximate geometry.
    # Six good photos of a large house use about 450 units, badly marked ones 770.
    work = {'remaining': WORK_LIMIT}
    def factory(*args, **kwargs):
        if check_live:
            check_live()
        return _Fit(*args, **kwargs, check_live=check_live, work=work)

    for read in sorted(reads, key=lambda r: r.get('photo', -1)):
        p = read.get('photo')
        record = {'photo': p, 'used': False, 'residual_px': None, 'camera': None}
        result['photos'].append(record)
        if not walls or read.get('side') not in _ANGLES or p in totals:
            record['reason'] = 'missing geometry, unknown side, or duplicate photo'
            continue
        size = read.get('size', [])
        if not isinstance(size, (list, tuple)) or len(size) != 2 or not all(_finite_number(n) and n > 0 for n in size):
            record['reason'] = 'invalid photo size'
            continue
        marks, problems = parse_marks(read.get('marks'), {'photo_size': size,
                               'walls': context['walls'], 'corners': list(context['corners'])})
        result['rejected'].extend({'photo': p, 'reason': problem} for problem in problems)
        photo = {'photo': p, 'side': read['side'], 'size': size}
        aa = []
        for kind in ('corners', 'floors', 'eaves'):
            for i, row in enumerate(marks.get(kind, [])):
                if kind == 'floors' and not walls[row['wall']]['floor_anchor']:
                    result['rejected'].append({'photo': p, 'reason': 'floor line is not a lowest-storey non-garage house door', 'wall': row['wall']})
                    continue
                aa.append({'photo': p, 'kind': kind, 'row': row, 'tag': (p, kind, i)})
        oo = marks.get('openings', [])
        totals[p] = len(aa)+len(oo)
        if sum(a['kind'] != 'eaves' for a in aa) < 3:
            record['reason'] = 'fewer than three corner edges and floor lines'
            continue
        try:
            camera = _start(context, read['side'], size)
            fit = _anchor_fit(context, photo, aa, camera, factory=factory)
            bad = {tag for tag, error in fit.errors().items() if error > 5}
            if bad:
                kept = [a for a in aa if a['tag'] not in bad]
                for a in aa:
                    if a['tag'] in bad:
                        result['rejected'].append({'photo': p, 'reason': 'anchor beyond five sigma', 'kind': a['kind']})
                if len(bad) > totals[p]/3 or sum(a['kind'] != 'eaves' for a in kept) < 3:
                    raise ValueError('too many inconsistent anchors')
                aa = kept
                fit = factory(context, [photo], aa, [], fit.cameras(), fit.geometry()).solve()
            camera = fit.cameras()[p]
            # A joined wall may carry both an entry and a garage door. A wall
            # flag alone must not admit the garage sill as the house's floor.
            wrong_floor = set()
            for mark in aa:
                if mark['kind'] != 'floors':
                    continue
                wall = walls[mark['row']['wall']]
                station, _ = _intersect(camera, mark['row']['points'], wall)
                if not any(lo-.5 <= float(np.mean(station)) <= hi+.5 for lo, hi in wall['floor_spans']):
                    wrong_floor.add(mark['tag'])
                    result['rejected'].append({'photo': p, 'wall': wall['id'],
                                              'reason': 'floor mark is outside the known non-garage door sill'})
            if wrong_floor:
                aa = [mark for mark in aa if mark['tag'] not in wrong_floor]
                if sum(mark['kind'] != 'eaves' for mark in aa) < 3:
                    raise ValueError('fewer than three anchors after excluding non-house floor marks')
                fit = factory(context, [photo], aa, [], fit.cameras(), fit.geometry()).solve()
                camera = fit.cameras()[p]
            if not _valid_camera(context, photo, camera) or max(fit.errors().values(), default=0) > 5:
                raise ValueError('camera fit did not settle on the named side')
            ee = []
            for i, row in enumerate(oo):
                e = _estimate(walls[row['wall']], row, camera, p, (p, 'openings', i))
                w = walls[row['wall']]
                a, u, length = _frame(w)
                if e['center'] < -.3 or e['center'] > length+.3:
                    position = a+u*e['center']
                    alternatives = []
                    for q in walls.values():
                        qa, qu, qlength = _frame(q)
                        station = (position-qa) @ qu
                        if (q['level'] == w['level'] and np.dot(w['normal'], q['normal']) > .99
                                and abs(_cross(u, qu)) < .01 and abs((qa-a) @ np.array(w['normal'])) <= 1.5
                                and -.3 <= station <= qlength+.3 and (camera[1:3]-(qa+q['to'])/2) @ np.array(q['normal']) > 0):
                            alternatives.append(q)
                    if not alternatives:
                        result['rejected'].append({'photo': p, 'wall': w['id'], 'reason': 'opening centre lies off the named wall; no facing wall spans it'})
                        continue
                    q = min(alternatives, key=lambda q: abs((np.array(q['from'])-a) @ np.array(w['normal'])))
                    row = {**row, 'wall': q['id']}
                    e = _estimate(q, row, camera, p, (p, 'openings', i))
                    result['rejected'].append({'photo': p, 'wall': w['id'], 'to_wall': q['id'], 'reason': 'moved off-wall opening to the facing wall that spans it'})
                if e['width'] <= 0 or e['head'] <= e['sill']:
                    result['rejected'].append({'photo': p, 'wall': row['wall'], 'reason': 'opening has reversed or unresolved edges'})
                    continue
                w = walls[row['wall']]
                e['high'] = _is_high(context, w, e['sill'], e['head'],
                                     fit.geometry().get('plate:'+w['level'], context['levels'][w['level']]['plate']))
                ee.append(e)
            if _implausible_sills(context, ee, floor_anchor=any(a['kind']=='floors' for a in aa)):
                raise ValueError('door sills are far from the floor')
            photos.append(photo)
            anchors.extend(aa)
            estimates.extend(ee)
            cameras[p] = camera
            record['used'] = True
        except _WorkLimit as exc:
            record['reason'] = str(exc)
            continue
        except (ValueError, np.linalg.LinAlgError, FloatingPointError) as exc:
            record['reason'] = str(exc)
    if not photos:
        return result
    groups = _group(estimates, walls, result['rejected'])
    photos, anchors, groups = _trim_photos(photos, anchors, groups, totals, result['photos'])
    if not photos:
        return result
    initial = {}
    try:
        for round_index in range(4):
            fit = factory(context, photos, anchors, groups, cameras, initial).solve()
            if _merge_fitted_overlaps(fit, groups, result['rejected']):
                cameras, initial = fit.cameras(), fit.geometry()
                photos, anchors, groups = _trim_photos(photos, anchors, groups, totals, result['photos'])
                if not photos:
                    return result
                fit = factory(context, photos, anchors, groups, cameras, initial).solve()
            errors = fit.errors()
            bad = {tag for tag, value in errors.items() if value > 5}
            if not bad or round_index == 3:
                break
            # Each source frame is one mark: one bad corner removes the entire
            # photo's opening observation, protecting the other photos' frame.
            for tag in sorted(bad):
                result['rejected'].append({'photo': tag[0], 'kind': tag[1], 'mark': tag[2], 'reason': 'whole mark beyond five sigma'})
            anchors = [a for a in anchors if a['tag'] not in bad]
            for g in groups:
                g['estimates'] = [e for e in g['estimates'] if e['tag'] not in bad]
            groups = [g for g in groups if g['estimates']]
            photos, anchors, groups = _trim_photos(photos, anchors, groups, totals, result['photos'])
            cameras, initial = fit.cameras(), fit.geometry()
            if not photos:
                return result
        # Recompute covariance at the final parameters, without robust clipping.
        fit.solve(iterations=25, covariance=True, robust=False)
        # Never publish a non-settled fit when the three rejection rounds have
        # been exhausted. Leaving a photo out is separate from dropping marks.
        for _ in range(len(photos)):
            errors = fit.errors()
            cameras = fit.cameras()
            unsettled = {tag[0] for tag, value in errors.items() if value > 5}
            unsettled.update(p['photo'] for p in photos if not _valid_camera(context, p, cameras[p['photo']]))
            impossible = set()
            for photo in photos:
                p = photo['photo']
                if p in unsettled:
                    continue
                ee = [_estimate(walls[e['row']['wall']], e['row'], cameras[p], p, e['tag'])
                      for g in groups for e in g['estimates'] if e['photo'] == p]
                for e in ee:
                    w = walls[e['row']['wall']]
                    e['high'] = _is_high(context, w, e['sill'], e['head'],
                                         fit.geometry().get('plate:'+w['level'], context['levels'][w['level']]['plate']))
                if _implausible_sills(context, ee, floor_anchor=any(a['photo']==p and a['kind']=='floors' for a in anchors)):
                    impossible.add(p)
            unsettled.update(impossible)
            if not unsettled:
                break
            for record in result['photos']:
                if record['photo'] in unsettled:
                    record.update(used=False, reason='door sills are far from the floor' if record['photo'] in impossible else 'photo fit did not settle after outlier refits')
            photos = [p for p in photos if p['photo'] not in unsettled]
            anchors = [a for a in anchors if a['photo'] not in unsettled]
            for g in groups:
                g['estimates'] = [e for e in g['estimates'] if e['photo'] not in unsettled]
            groups = [g for g in groups if g['estimates']]
            if not photos:
                return result
            fit = factory(context, photos, anchors, groups, cameras, fit.geometry()).solve(covariance=True, robust=False)
        geometry, cameras = fit.geometry(), fit.cameras()
        line, point = fit.raw(fit.t)
        by_photo = {p['photo']: [] for p in photos}
        for tag, value in zip(fit.line_tags, line[0]):
            by_photo[tag[0]].append(float(value)**2)
        for tag, value in zip(fit.point_tags, point[0]):
            by_photo[tag[0]].extend((value**2).tolist())
        for record in result['photos']:
            p = record['photo']
            if p in by_photo:
                record['camera'] = cameras[p].tolist()
                record['residual_px'] = math.sqrt(float(np.mean(by_photo[p]))) if by_photo[p] else 0.
        for lid in context['levels']:
            name = 'plate:'+lid
            if name in geometry:
                result['plates'][lid] = {'value': geometry[name],
                                        'error': fit.error({name: 1}),
                                        'photos': sorted({a['photo'] for a in anchors if a['kind']=='eaves' and walls[a['row']['wall']]['level']==lid})}
        for g in groups:
            name, w = g['name'], walls[g['wall']]
            a, u, length = _frame(w)
            l, r = geometry[name+':l'], geometry[name+':r']
            sill, head = geometry[name+':sill']-w['base'], geometry[name+':head']-w['base']
            if r <= l or head <= sill:
                result['rejected'].append({'wall': w['id'], 'reason': 'joint opening has reversed edges'})
                continue
            center = (l+r)/2
            if center < -.3 or center > length+.3:
                result['rejected'].append({'wall': w['id'], 'reason': 'joint opening lies off the wall'})
                continue
            high = _is_high(context, w, sill+w['base'], head+w['base'],
                            result['plates'].get(w['level'], {}).get('value', context['levels'][w['level']]['plate']))
            errors = {'center': fit.error({name+':l': .5, name+':r': .5}),
                      'width': max(fit.error({name+':l': -1, name+':r': 1}), g['spread'] if g['spread'] > .75 else .1),
                      'sill': fit.error({name+':sill': 1}), 'head': fit.error({name+':head': 1})}
            item = {'wall': w['id'], 'level': None if high else w['level'], 'kind': g['kind'],
                    'center': (a+u*center).tolist(), 'width': r-l, 'sill': sill, 'head': head,
                    'errors': errors, 'photos': sorted(e['photo'] for e in g['estimates']),
                    'bay': any(e['row'].get('bay') is True for e in g['estimates']), 'high': high}
            if high:
                item['storey'] = None
            if name+':depth' in geometry:
                item['depth'] = geometry[name+':depth']
            result['openings'].append(item)
        floor_photos = {a['photo'] for a in anchors if a['kind'] == 'floors'}
        suspect = {o['photos'][0] for o in result['openings']
                   if len(set(o['photos'])) == 1 and o['photos'][0] not in floor_photos
                   and o['level'] == context['lowest'] and o['kind'] == 'window'
                   and o['sill'] + walls[o['wall']]['base'] < context['ground']-.25-o['errors']['sill']}
        for o in result['openings']:
            if len(set(o['photos'])) == 1 and o['photos'][0] in suspect:
                o['heights'] = False
    except (_WorkLimit, ValueError, np.linalg.LinAlgError, FloatingPointError) as exc:
        for record in result['photos']:
            if record['used']:
                record.update(used=False, reason='joint fit failed: '+str(exc))
        result['plates'], result['openings'] = {}, []
    return result
