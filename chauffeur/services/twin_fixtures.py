"""Entity-owned light fixtures, in lot feet; no Home Assistant dependency.

Snaps name a host and two lot endpoints, never an edge index. Resolved heights
are absolute in resolve_snap and converted to the fixture's ref by normalize.
"""
from copy import deepcopy
import hashlib
import json
import math
import re
from uuid import UUID, uuid4

from services import twin_terrain as terrain
from services import twin_pad_surface

DEFAULT_OUTPUT_LM = 503
MAX_FIXTURES = 64
MAX_OUTPUT_LM = 1e6
MAX_SHARE = 1e6
OPS = ('add_light_fixture', 'update_light_fixture', 'delete_light_fixture', 'set_light_output', 'set_camera_view', 'set_climate_zone')
_SHAPES = {
    'point': {'at', 'offset_ft', 'rotation_deg', 'anchor'},
    'model': {'at', 'model', 'mount_normal', 'rotation_deg', 'offset_ft', 'scale', 'scale_axes', 'pendant_drop_ft', 'anchor'},
    'spot': {'at', 'aim', 'cone_deg', 'softness', 'offset_ft', 'rotation_deg', 'anchor'},
    'line': {'path', 'snap', 'anchors', 'facing', 'width_in', 'detached', 'offset_ft'},
    'area': {'at', 'size_ft', 'facing', 'rotation_deg', 'offset_ft', 'anchor', 'glow_part'},
}
_ANCHOR_KINDS = ('piece', 'building', 'wall', 'roof', 'floor', 'room', 'porch', 'stair',
                 'opening', 'item', 'fixture', 'light', 'anchor', 'solar_zone',
                 'retaining_wall', 'terrace', 'hardscape', 'fence', 'pool', 'spa', 'ledge', 'steps', 'furniture', 'planting')


def _number(value, label, low=-1e5, high=1e5):
    valid = type(value) in (int, float) and low <= value <= high
    try:
        valid = valid and math.isfinite(value)
    except OverflowError:
        valid = False
    if not valid:
        raise ValueError(f'Choose a finite {label} from {low} to {high}.')
    return value


def _vector(value, n, label):
    if not isinstance(value, (list, tuple)) or len(value) != n:
        raise ValueError(f'{label} needs {n} coordinates.')
    return [_number(v, label) for v in value]


def _entity(value):
    if not isinstance(value, str) or not re.fullmatch(r'(light|switch|media_player)\.[a-z0-9_]+', value):
        raise ValueError('Choose a light, switch or media_player entity.')
    return value


def _snap(value):
    if not isinstance(value, dict) or set(value) - {'host', 'edge', 't0', 't1'}:
        raise ValueError('Choose a snap host, edge endpoints and t0/t1.')
    host, edge = value.get('host'), value.get('edge')
    if (not isinstance(host, dict) or set(host) != {'kind', 'id'}
            or host['kind'] not in ('retaining_wall', 'hardscape', 'fence', 'step', 'wall', 'pool', 'spa')
            or not isinstance(host['id'], str) or not host['id']):
        raise ValueError('Choose a stable snap host kind and id.')
    if not isinstance(edge, dict) or set(edge) != {'from', 'to'}:
        raise ValueError('A snapped edge needs from/to endpoints, not an index.')
    edge = {key: _vector(edge[key], 2, 'Edge endpoint') for key in ('from', 'to')}
    if math.dist(edge['from'], edge['to']) <= 1e-8:
        raise ValueError('Choose a nonzero edge.')
    t0, t1 = (_number(value.get(k, d), k, 0, 1) for k, d in (('t0', 0), ('t1', 1)))
    if t0 == t1:
        raise ValueError('A snapped run must have length.')
    return {'host': dict(host), 'edge': edge, 't0': t0, 't1': t1}


def _anchors(value, path):
    if not isinstance(value, list) or len(value) != len(path):
        raise ValueError('Anchors must be a list with one entry per path point.')
    result = []
    for entry in value:
        if entry is None:
            result.append(None)
            continue
        if not isinstance(entry, dict) or not {'host', 'local'} <= set(entry) or set(entry) - {'host', 'local', 'normal', 'facing'}:
            raise ValueError('An anchor needs a stable host and local coordinates.')
        host = entry['host']
        if (not isinstance(host, dict) or set(host) - {'kind', 'id', 'building', 'frame', 'piece_kind', 'porch', 'site', 'segment'}
                or host.get('kind') not in _ANCHOR_KINDS
                or not isinstance(host.get('id'), str) or not host['id']
                or 'building' in host and (not isinstance(host['building'], str) or not host['building'])
                or 'frame' in host and host['frame'] != 'piece'):
            raise ValueError('Choose a stable anchor host kind, id and optional building id.')
        anchor = {'host': dict(host), 'local': _vector(entry['local'], 3, 'Anchor local point')}
        if host['kind'] == 'piece':
            from services.twin_piece_frames import PIECE_KINDS, SITE_PIECE_KINDS
            yard = host.get('site') is True
            if (host.get('piece_kind') not in (SITE_PIECE_KINDS if yard else PIECE_KINDS)
                    or (bool(host.get('building')) if yard else not host.get('building'))
                    or (not yard and host['piece_kind'].startswith('porch_') and not isinstance(host.get('porch'), str))):
                raise ValueError('Choose a stable piece kind, id and building for the anchor.')
            normal = _vector(entry.get('normal', [0, 0, 1]), 3, 'Piece anchor normal')
            if abs(math.hypot(*normal)-1) > 1e-3:
                raise ValueError('Piece anchor normal must have unit length.')
            anchor['normal'] = normal
            if 'facing' in entry:
                facing = _vector(entry['facing'], 3, 'Piece anchor facing')
                if abs(math.hypot(*facing)-1) > 1e-3:
                    raise ValueError('Piece anchor facing must have unit length.')
                anchor['facing'] = facing
        elif set(entry) & {'normal', 'facing'} or set(host) & {'piece_kind', 'porch', 'site', 'segment'}:
            raise ValueError('Piece coordinates belong to a piece anchor.')
        result.append(anchor)
    return result


def validate(fixture):
    """Return a fresh canonical fixture, or raise ValueError for malformed data."""
    if not isinstance(fixture, dict) or not isinstance(fixture.get('shape'), str) or fixture['shape'] not in _SHAPES:
        raise ValueError('Choose point, spot, line, area or model.')
    f = deepcopy(fixture)
    # Context status is derived from the current house, never authored data.
    f.pop('orphaned', None)
    f.pop('orphan_reason', None)
    f.pop('model_frame', None)
    shape = f['shape']
    if set(f) - {'id', 'shape', 'share', 'ref', 'building', 'level'} - _SHAPES[shape]:
        raise ValueError('Choose supported fixture properties.')
    fid = f.get('id')
    try:
        if not isinstance(fid, str) or not fid.startswith('fixture:'):
            raise ValueError()
        if str(UUID(fid[8:])) != fid[8:]:
            raise ValueError()
    except (ValueError, AttributeError):
        raise ValueError('A fixture needs a canonical fixture:<uuid> id.') from None
    if f.get('ref') not in ('floor', 'ground', 'absolute'):
        raise ValueError('Choose a floor, ground or absolute vertical reference.')
    if f['ref'] == 'floor':
        if any(not isinstance(f.get(k), str) or not f[k] for k in ('building', 'level')):
            raise ValueError('A floor fixture needs its building and level.')
    else:
        f.pop('building', None)
        f.pop('level', None)
    if 'share' in f:
        _number(f['share'], 'share', 0, MAX_SHARE)
    if 'offset_ft' in f:
        f['offset_ft'] = _number(f['offset_ft'], 'vertical offset in feet', -50, 50)
    if shape != 'line':
        f['at'] = _vector(f.get('at'), 3, 'Position')
        if f.get('anchor') is not None:
            f['anchor'] = _anchors([f['anchor']], [f['at']])[0]
        else:
            f.pop('anchor', None)
    if shape in ('point', 'spot', 'model') and 'rotation_deg' in f:
        f['rotation_deg'] = _number(f['rotation_deg'], 'rotation degrees') % 360
    if shape == 'model':
        from services import twin_model_records
        asset = twin_model_records.canonical_asset_id(f.get('model'))
        if not isinstance(asset, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', asset):
            raise ValueError('Choose a Library model asset id, not a file path or URL.')
        f['model'] = asset
        if 'scale' in f:
            f['scale'] = _number(f['scale'], 'model scale', .05, 20)
        if 'pendant_drop_ft' in f:
            from services import twin_library
            if not twin_library.manifest().get(asset,{}).get('cord'): raise ValueError('Only the bundled pendant has an adjustable cord.')
            from services.twin_bath_lights import pendant_min_drop
            f['pendant_drop_ft'] = max(pendant_min_drop(), _number(f['pendant_drop_ft'], 'pendant drop in feet', 0, 50))
        if 'scale_axes' in f:
            f['scale_axes'] = [_number(v, 'model axis scale', .05, 20) for v in _vector(f['scale_axes'], 3, 'Model axis scale')]
        normal = _vector(f.get('mount_normal', [0, 0, 1]), 3, 'Mount normal')
        length = math.hypot(*normal)
        if length == 0:
            raise ValueError('Mount normal must be a nonzero direction.')
        f['mount_normal'] = ([v / length for v in normal]
                             if not math.isclose(length, 1, rel_tol=0, abs_tol=1e-12) else normal)
    if shape == 'spot':
        f['aim'] = _vector(f.get('aim'), 3, 'Aim')
        if math.dist(f['at'], f['aim']) <= 1e-8:
            raise ValueError('Aim away from the fixture.')
        f['cone_deg'] = _number(f.get('cone_deg', 90), 'cone degrees', 10, 160)
        f['softness'] = _number(f.get('softness', .3), 'softness', 0, 1)
    if shape == 'line':
        path = f.get('path')
        # A wall snap's path is derived again by _resolve. Its rendered spans
        # can exceed the 64 authored-point limit on a long marked wall.
        sampled_snap = (isinstance(f.get('snap'), dict) and isinstance(f['snap'].get('host'), dict)
                        and f['snap']['host'].get('kind') == 'retaining_wall')
        if not isinstance(path, list) or len(path) < 2 or (len(path) > 64 and not sampled_snap):
            raise ValueError('A line needs 2-64 points.')
        f['path'] = [_vector(p, 3, 'Path point') for p in path]
        if any(math.dist(a, b) <= 1e-8 for a, b in zip(f['path'], f['path'][1:])):
            raise ValueError('Consecutive line points must differ.')
        if 'anchors' in f:
            if f.get('snap') is not None:
                raise ValueError('Choose point anchors or a whole-edge snap, not both.')
            f['anchors'] = _anchors(f['anchors'], f['path'])
        f['facing'] = f.get('facing', 'down')
        if f['facing'] not in ('down', 'out', 'up', 'in'):
            raise ValueError('Choose down, out, up or in for a line.')
        f['width_in'] = _number(f.get('width_in', .5), 'line width in inches', .25, 2)
        if type(f.get('detached', False)) is not bool:
            raise ValueError('detached must be true or false.')
        f['detached'] = f.get('detached', False)
        if f.get('snap') is not None:
            f['snap'] = _snap(f['snap'])
        else:
            f.pop('snap', None)
            f['detached'] = False
    if shape == 'area':
        if f.get('glow_part') is None or not f.get('anchor'):
            f.pop('glow_part', None)
        elif not isinstance(f['glow_part'], str) or not f['glow_part']:
            raise ValueError('Choose a part of the model hosting this area light.')
        f['size_ft'] = _vector(f.get('size_ft'), 2, 'Area size')
        if min(f['size_ft']) <= 0:
            raise ValueError('An area needs positive width and height.')
        facing = f.get('facing', 'down')
        if isinstance(facing, str):
            if facing not in ('down', 'out', 'up'):
                raise ValueError('Choose down, out, up or a normal for an area.')
        else:
            facing = _vector(facing, 3, 'Facing normal')
            length = math.sqrt(sum(v*v for v in facing))
            if length <= 1e-8:
                raise ValueError('Facing must be a nonzero normal.')
            if not math.isclose(length, 1, rel_tol=0, abs_tol=1e-12):
                facing = [v / length for v in facing]
        f['facing'] = facing
        f['rotation_deg'] = _number(f.get('rotation_deg', 0), 'rotation degrees') % 360
    return f


def _pieces(value):
    return value if isinstance(value, list) else [value] if isinstance(value, dict) else []


def _world(building, point):
    from services.twin_register import to_world
    return to_world(building, point)


def _path_outline(path):
    """The path_shapes.js centreline and mitred boundaries, in lot feet."""
    def add(a, b):
        return [a[i]+b[i] for i in (0, 1)]

    def sub(a, b):
        return [a[i]-b[i] for i in (0, 1)]

    def mul(a, k):
        return [v*k for v in a]

    def unit(a):
        return mul(a, 1/(math.hypot(*a) or 1))

    def cross(a, b):
        return a[0]*b[1]-a[1]*b[0]

    def normal(a):
        return [-a[1], a[0]]

    raw = path.get('points', [])
    ps = [p for i, p in enumerate(raw) if not i or math.dist(p, raw[i-1]) > 1e-8]
    if len(ps) < 2:
        return []
    sample_knots = list(range(len(ps)))
    if path.get('smooth'):
        dense, knots = [ps[0]], set()
        for i in range(len(ps)-1):
            a, b, c, d = ps[max(0, i-1)], ps[i], ps[i+1], ps[min(len(ps)-1, i+2)]
            n = max(8, math.ceil((math.dist(b, a)+math.dist(c, b)+math.dist(d, c))*4))
            for j in range(1, n+1):
                t = j/n
                dense.append(c if j == n else [.5*(2*b[k]+(-a[k]+c[k])*t+(2*a[k]-5*b[k]+4*c[k]-d[k])*t*t
                                                   +(-a[k]+3*b[k]-3*c[k]+d[k])*t*t*t) for k in (0, 1)])
            knots.add(len(dense)-1)
        out, remaining, previous = [dense[0]], 1, dense[0]
        sample_knots = [0]
        for i, target in enumerate(dense[1:], 1):
            gap = math.dist(target, previous)
            while gap >= remaining:
                previous = add(previous, mul(unit(sub(target, previous)), remaining))
                out.append(previous)
                gap, remaining = math.dist(target, previous), 1
            remaining -= gap
            previous = target
            if i in knots:
                if math.dist(out[-1], target) > 1e-8:
                    out.append(target)
                sample_knots.append(len(out)-1)
                remaining = 1
        if math.dist(out[-1], ps[-1]) > 1e-8:
            out.append(ps[-1])
        ps = out
    elif path.get('corner') == 'rounded' and len(ps) >= 3:
        out = [ps[0]]
        sample_knots = [0]
        for i in range(1, len(ps)-1):
            p = ps[i]
            incoming, outgoing = unit(sub(p, ps[i-1])), unit(sub(ps[i+1], p))
            turn = math.atan2(cross(incoming, outgoing), sum(a*b for a, b in zip(incoming, outgoing)))
            if abs(turn) < 1e-5 or abs(turn) > math.pi-.01:
                out.append(p)
                sample_knots.append(len(out)-1)
                continue
            tangent = math.tan(abs(turn)/2)
            cut = min(path.get('radius', path.get('width', 3))*tangent, math.dist(p, ps[i-1])*.49, math.dist(ps[i+1], p)*.49)
            radius = cut/tangent
            start = sub(p, mul(incoming, cut))
            centre = add(start, mul(normal(incoming), math.copysign(radius, turn)))
            angle = math.atan2(start[1]-centre[1], start[0]-centre[0])
            n = max(2, math.ceil(abs(turn)*radius/.5))
            sample_knots.append(len(out) + n//2)
            out.extend(add(centre, [math.cos(angle+turn*j/n)*radius, math.sin(angle+turn*j/n)*radius]) for j in range(n+1))
        ps = [*out, ps[-1]]
        sample_knots.append(len(ps)-1)
    distances = [0]
    for a, b in zip(ps, ps[1:]):
        distances.append(distances[-1] + math.dist(a, b))
    index, stations = -1, []
    for i, p in enumerate(raw):
        if not i or math.dist(p, raw[i-1]) > 1e-8:
            index += 1
        stations.append(distances[sample_knots[index]])
    from bisect import bisect_left
    base = path.get('width', 3)
    widths = [base if w is None else w for w in (path.get('widths') or [base] * len(raw))]

    def half_at(s):
        if s <= stations[0]:
            return widths[0]/2
        if s >= stations[-1]:
            return widths[-1]/2
        i = min(len(stations)-2, max(0, bisect_left(stations, s)-1))
        span = stations[i+1]-stations[i]
        t = (s-stations[i])/span if span > 0 else 0
        if path.get('width_blend') != 'straight':
            t = t*t*(3-2*t)
        return (widths[i]+(widths[i+1]-widths[i])*t)/2

    if path.get('width_blend') != 'straight':
        sampled_points, sampled_distances = [], []
        for i, p in enumerate(ps):
            if i and half_at(distances[i-1]) != half_at(distances[i]):
                start, s = ps[i-1], distances[i-1]
                span = distances[i]-s
                count = min(65, math.ceil(span/.5))
                for j in range(1, count):
                    t = j/count
                    sampled_points.append(add(start, mul(sub(p, start), t)))
                    sampled_distances.append(s+span*t)
            sampled_points.append(p)
            sampled_distances.append(distances[i])
        ps, distances = sampled_points, sampled_distances

    def side(sign):
        out = []
        for i, p in enumerate(ps):
            half = half_at(distances[i])
            a, b = unit(sub(p, ps[max(0, i-1)])), unit(sub(ps[min(len(ps)-1, i+1)], p))
            if i == 0 or i == len(ps)-1:
                out.append(add(p, mul(normal(b if i == 0 else a), half*sign)))
                continue
            na, nb, den = mul(normal(a), half*sign), mul(normal(b), half*sign), cross(a, b)
            if abs(den) < 1e-8:
                out.extend([add(p, nb)] if sum(x*y for x, y in zip(a, b)) > 0 else [add(p, na), add(p, nb)])
                continue
            mitre = add(na, mul(a, cross(sub(nb, na), b)/den))
            out.extend([add(p, mitre)] if math.hypot(*mitre) <= half*2 else [add(p, na), add(p, nb)])
        return out
    return side(1) + list(reversed(side(-1)))


def _host_edges(model, host):
    """Yield (from xyz, to xyz) at host tops in absolute lot feet."""
    kind, hid = host['kind'], host['id']
    site = model.get('site', {})
    if kind in ('wall', 'step'):
        matches = [(b, p) for b in model.get('buildings', []) for p in b.get('walls' if kind == 'wall' else 'stairs', [])
                   if p.get('id') == hid and p.get('state') not in ('ghost', 'proposal')]
        if len(matches) != 1:
            return []
        b, p = matches[0]
        level = next((l for l in b['levels'] if l['id'] == p.get('level')), None)
        if level is None:
            return []
        base = b.get('base', 0) + level['elevation']
        if kind == 'wall':
            joints = {j['id']: j['at'] for j in b.get('joints', [])}
            if len(p.get('joints', [])) != 2 or any(j not in joints for j in p['joints']):
                return []
            ends = [_world(b, joints[j]) for j in p['joints']]
            return [([*ends[0], base + p.get('height', level.get('ceiling', 9))],
                     [*ends[1], base + p.get('height', level.get('ceiling', 9))])]
        if (any(not isinstance(p.get(k), list) or len(p[k]) != 2 or not all(terrain.number(v) for v in p[k]) for k in ('from', 'to'))
                or not terrain.number(p.get('width')) or p['width'] <= 0 or not terrain.number(p.get('rise_to'))):
            return []
        a, z = p['from'], p['to']
        length, risers = math.dist(a, z), p.get('risers', 0)
        if length <= 1e-8 or type(risers) not in (int, float) or not 1 <= risers <= 1000:
            return []
        normal = [-(z[1]-a[1])/length, (z[0]-a[0])/length]
        result = []
        for i in range(int(risers)):
            # The leading (downhill) edge of each rendered tread.
            centre = [a[j] + (z[j]-a[j])*i/risers for j in (0, 1)]
            ends = [_world(b, [centre[j] + sign*normal[j]*p['width']/2 for j in (0, 1)]) for sign in (-1, 1)]
            height = base + (p['rise_to']-level['elevation'])*(i+1)/risers
            result.append(([*ends[0], height], [*ends[1], height]))
        return result
    if kind in ('pool', 'spa'):
        # Coping tops, at the heights the renderer builds them (twin_yard.js, pool_features.js).
        pool = site.get('pool') or {}
        outline = pool.get('polygon') or []
        if len(outline) < 3:
            return []
        coping = pool.get('coping')
        coped = (1 if coping is None else coping) > 0
        # A pool with a coping is seated 0.12 ft into the ground (poolDatum in twin_ground.js).
        top = terrain.ground_at(site.get('terraces', []), outline[0], site.get('grade_marks')) + (pool.get('elevation') or 0) - (.12 if coped else 0)
        if kind == 'pool':
            if hid != (pool.get('id') or 'pool:0'):
                return []
            points, top = outline, top + (.45 if coped else .3)
        else:
            spas = [f for f in pool.get('features') or []
                    if f.get('kind') == 'spa' and f.get('id') == hid and len(f.get('polygon') or []) >= 3]
            if len(spas) != 1:
                return []
            spa, points = spas[0], spas[0]['polygon']
            raise_in = spa.get('raise_in')
            top += .45 + ((12 if raise_in is None else raise_in) / 12 if (spa.get('mode') or 'raised') == 'raised' else 0)
        return [([*a, top], [*b, top]) for a, b in zip(points, points[1:] + points[:1])]
    name = {'retaining_wall': 'terraces', 'hardscape': 'hardscape', 'fence': 'fence'}.get(kind)
    matches = [p for p in _pieces(site.get(name)) if p.get('id') == hid]
    if len(matches) != 1:
        return []
    p = matches[0]
    points = p.get('polygon') or p.get('polyline') or p.get('points') or []
    closed = 'polygon' in p
    if kind == 'hardscape' and p.get('kind') == 'path':
        points, closed = _path_outline(p), True
    pairs = list(zip(points, points[1:] + points[:1] if closed else points[1:]))
    result = []
    for i, (a, b) in enumerate(pairs):
        if kind == 'retaining_wall':
            edge = p.get('edges', [])[i] if i < len(p.get('edges', [])) else {}
            if edge.get('edge') != 'sharp' or not edge.get('wall'):
                continue
            wall = edge['wall']
            segments = terrain.wall_top_segments(site.get('terraces', []), p, i, site.get('grade_marks'))
            if segments is not None:
                cap = wall['cap'].get('thickness_in', 2)/12 if 'cap' in wall else 0
                result.extend(tuple([q[0], q[1], q[2]+cap] for q in pair) for pair in segments)
                continue
            offset = wall.get('above_in', 0)/12 + (wall['cap'].get('thickness_in', 2)/12 if 'cap' in wall else 0)
            if wall.get('top') == 'stepped':
                cap = wall['cap'].get('thickness_in', 2)/12 if 'cap' in wall else 0
                heights = [terrain.wall_top(site.get('terraces', []), p, i, marks=site.get('grade_marks'))+cap]*2
            else:
                heights = [twin_pad_surface.surface_at(p, q) + offset for q in (a, b)]
        else:
            heights = [p.get('elevation') if p.get('elevation') is not None else terrain.ground_at(site.get('terraces', []), q, site.get('grade_marks')) for q in (a, b)]
            if kind == 'fence':
                heights = [h + p.get('height', 6) for h in heights]
        result.append(([*a, heights[0]], [*b, heights[1]]))
    return result


def _match(edges, snap):
    a, b = snap['edge']['from'], snap['edge']['to']
    candidates = []
    for start, end in edges:
        for p, q in ((start, end), (end, start)):
            distances = (math.dist(a, p[:2]), math.dist(b, q[:2]))
            if max(distances) <= .5:
                candidates.append((sum(distances), p, q))
    if not candidates:
        return None
    _, p, q = min(candidates, key=lambda row: row[0])
    return p, q


def _wall_boundary_points(model, host):
    pads = [p for p in model.get('site', {}).get('terraces', []) if p['id'] == host['id']]
    if len(pads) != 1:
        return set()
    pad = pads[0]
    return {tuple(pad['polygon'][j % len(pad['polygon'])])
            for i, edge in enumerate(pad.get('edges', []))
            if edge.get('edge') == 'sharp' and edge.get('wall') for j in (i, i+1)}


def _clip_snap_profile(segments, a, b, lo, hi):
    """Clip rendered spans without discarding one-sided sharp-crossing tops."""
    axis = 0 if abs(b[0]-a[0]) >= abs(b[1]-a[1]) else 1
    def parameter(q):
        return (q[axis]-a[axis])/(b[axis]-a[axis])
    path = []
    for p, q in reversed(segments) if hi < lo else segments:
        start, end = parameter(p), parameter(q)
        left, right = max(min(lo, hi), start), min(max(lo, hi), end)
        if right <= left:
            continue
        for t in (right, left) if hi < lo else (left, right):
            u = (t-start)/(end-start)
            point = [p[j]+(q[j]-p[j])*u for j in range(3)]
            # Replace close vertices so the final endpoint always survives.
            while path and math.dist(path[-1], point) <= 1e-8:
                path.pop()
            path.append(point)
    return path


def resolve_snap(model, snap):
    """Return the endpoint-matched sub-path in absolute xyz feet, or None.

    Return the host edge line itself (cap top, surface edge, etc.), with no
    facing offset. Task 2's emitter resolver applies the mounting offset per
    facing; down/out/up/in share the stored attachment path here.
    """
    snap = _snap(snap)
    matched = _match(_host_edges(model, snap['host']), snap)
    if snap['host']['kind'] == 'retaining_wall':
        site = model.get('site', {})
        pads = [p for p in site.get('terraces', []) if p['id'] == snap['host']['id']]
        pad = pads[0] if len(pads) == 1 else None
        if pad:
            # A stored full edge can acquire sampled spans when a mark arrives;
            # a stored span can become part of a full edge when it leaves.
            # Match the unchanged physical boundary, never its list index.
            for i, edge in enumerate(pad.get('edges', [])):
                wall = edge.get('wall')
                if edge.get('edge') != 'sharp' or not wall or wall.get('top') == 'stepped':
                    continue
                a, b = pad['polygon'][i], pad['polygon'][(i+1) % len(pad['polygon'])]
                d = [b[j]-a[j] for j in (0, 1)]
                length2 = sum(v*v for v in d)
                if not length2:
                    continue
                ends = [snap['edge'][key] for key in ('from', 'to')]
                ts = [sum((q[j]-a[j])*d[j] for j in (0, 1))/length2 for q in ends]
                if any(t < -1e-8 or t > 1+1e-8 or terrain.distance(q, a, b) > 1e-6 for t, q in zip(ts, ends)):
                    # Full-edge snaps have the same corner-nudge tolerance as
                    # legacy endpoint matching, even after marks split a wall.
                    if max(math.dist(ends[0], a), math.dist(ends[1], b)) <= .5:
                        ts = [0, 1]
                    elif max(math.dist(ends[0], b), math.dist(ends[1], a)) <= .5:
                        ts = [1, 0]
                    else:
                        continue
                segments = terrain.wall_top_segments(site.get('terraces', []), pad, i, site.get('grade_marks'))
                if segments is None and matched is not None:
                    break  # Exact legacy path, including its endpoint matching.
                cap = wall['cap'].get('thickness_in', 2)/12 if 'cap' in wall else 0
                lo, hi = [ts[0]+(ts[1]-ts[0])*snap[key] for key in ('t0', 't1')]
                if segments:
                    profile = [[[q[0], q[1], q[2]+cap] for q in pair] for pair in segments]
                    return _clip_snap_profile(profile, a, b, lo, hi)
                cuts = sorted(set([lo, hi]), reverse=hi < lo)
                return [[a[0]+d[0]*t, a[1]+d[1]*t,
                         terrain.wall_top(site.get('terraces', []), pad, i, t, site.get('grade_marks'))+cap] for t in cuts]
    if matched is None:
        return None
    p, q = matched
    return [[p[i] + (q[i]-p[i])*t for i in range(3)] for t in (snap['t0'], snap['t1'])]


def _reference(model, f, point):
    if f['ref'] == 'ground':
        return terrain.ground_at(model.get('site', {}).get('terraces', []), point[:2], model.get('site', {}).get('grade_marks'))
    if f['ref'] == 'floor':
        building = next((b for b in model.get('buildings', []) if b['id'] == f['building']), None)
        level = next((l for l in (building or {}).get('levels', []) if l['id'] == f['level']), None)
        if level is None:
            raise ValueError('Choose an existing fixture building and level.')
        return building.get('base', 0) + level['elevation']
    return 0


def _context_error(model, f):
    """Describe missing floor/lot context without rejecting a stored fixture."""
    from services.twin_site_shapes import _contained
    for anchor in [f.get('anchor'), *f.get('anchors', [])]:
        if (anchor or {}).get('host', {}).get('kind') == 'piece' and piece_fixture_point(model, anchor) is None:
            return 'The fixture host piece is missing.'
    if f.get('glow_part'):
        from services import twin_model_records, twin_model_anchors
        host = f.get('anchor', {}).get('host', {})
        piece = None
        if host.get('building'):
            b = next((b for b in model.get('buildings', []) if b['id'] == host['building']), {})
            name = {'item': 'items', 'fixture': 'fixtures', 'opening': 'openings'}.get(host.get('kind'))
            piece = next((p for p in b.get(name, []) if p['id'] == host.get('id')), None)
        elif host.get('kind') == 'fixture':
            piece = next((p for rows in model.get('light_fixtures', {}).values() for p in rows
                          if p['id'] == host.get('id') and p['shape'] == 'model'), None)
        elif host.get('kind') in ('furniture', 'planting'):
            piece = next((p for p in model.get('site', {}).get(host['kind'], []) if p['id'] == host.get('id')), None)
        asset = (piece or {}).get('asset') or (piece or {}).get('model')
        if not asset:
            return 'Choose a part of the model hosting this area light.'
        try:
            record = twin_model_records.get(asset)
            twin_model_anchors.validate_glow([f['glow_part']], (record or {}).get('parts', []))
        except KeyError:
            return 'The model hosting this area light is missing.'
        except ValueError as exc:
            return str(exc)
    lot = model.get('site', {}).get('lot')
    points = f['path'] if f['shape'] == 'line' else [f['at']]
    try:
        _reference(model, f, points[0])
    except ValueError as exc:
        return str(exc)
    if f['shape'] == 'area':
        x, y, z = f['at']
        w, h = f['size_ft']
        angle = math.radians(f['rotation_deg'])
        c, s = math.cos(angle), math.sin(angle)
        points = [[x + dx*c - dy*s, y + dx*s + dy*c, z]
                  for dx, dy in ((-w/2, -h/2), (w/2, -h/2), (w/2, h/2), (-w/2, h/2))]
        points.append(points[0])
    # Check the open polyline, without inventing a closing edge across a notch.
    outside = lot and any(not terrain.inside(lot, p[:2]) for p in points)
    if lot and not outside:
        outside = any(not _contained(lot, [a[:2], b[:2]]) for a, b in zip(points, points[1:]) if a[:2] != b[:2])
    if outside:
        return 'Fixture positions and paths must stay inside the lot.'
    return None


def _in_lot(model, f):
    """Reject invalid context only for the fixture being added or edited."""
    if reason := _context_error(model, f):
        raise ValueError(reason)


def piece_fixture_point(model, anchor):
    """Absolute lot feet and facing for a piece-local fixture anchor."""
    h = (anchor or {}).get('host', {})
    if h.get('kind') != 'piece':
        return None
    from services.twin_piece_frames import piece_frame, piece_vector
    if h.get('site') is True:
        ref = dict(kind=h.get('piece_kind'),id=h.get('id'),site=True,**({'segment':h['segment']} if 'segment' in h else {}))
        frame=piece_frame(model,ref)
        if not frame:
            return None
        at=piece_vector(frame,anchor['local'])
        return [frame['origin'][i]+at[i] for i in range(3)],piece_vector(frame,anchor.get('facing',anchor.get('normal',[0,0,1])))
    b = next((b for b in model.get('buildings', []) if b['id'] == h.get('building')), None)
    frame = b and piece_frame(b, dict(kind=h.get('piece_kind'), id=h.get('id'), **({'porch': h['porch']} if 'porch' in h else {})))
    if not frame:
        return None
    v = piece_vector(frame, anchor['local'])
    p = piece_vector(dict(yaw_deg=b.get('rotation', 0)), [v[i]+frame['origin'][i] for i in range(3)])
    normal = piece_vector(dict(yaw_deg=b.get('rotation', 0)), piece_vector(frame, anchor.get('facing', anchor.get('normal', [0,0,1]))))
    return [p[0]+b.get('position', [0,0])[0], p[1]+b.get('position', [0,0])[1], p[2]+_building_base(model,b)], normal


def _resolve(model, f):
    resolved = piece_fixture_point(model, f.get('anchor'))
    if resolved:
        point, normal = resolved
        prior = f.get('at')
        if f.get('aim') and prior:
            f['aim'] = [v + point[i] - (_anchor_reference(model, f, point) if i == 2 else 0) - prior[i] for i,v in enumerate(f['aim'])]
        f['at'] = [*point[:2], point[2]-_anchor_reference(model, f, point)]
        if f['shape'] == 'model':
            f['mount_normal'] = normal
        if f['shape'] == 'area':
            f['facing'] = normal
    if f.get('anchors'):
        for i, anchor in enumerate(f['anchors']):
            resolved = piece_fixture_point(model, anchor)
            if resolved:
                point = resolved[0]
                f['path'][i] = [*point[:2], point[2]-_anchor_reference(model, f, point)]
    if f['shape'] == 'line' and 'snap' in f:
        path = resolve_snap(model, f['snap'])
        if path is None:
            f['detached'] = True
        else:
            try:
                resolved = {**f, 'path': [[*p[:2], p[2] - _reference(model, f, p)] for p in path]}
                if reason := _context_error(model, resolved):
                    raise ValueError(reason)
            except ValueError:
                # Host/floor removal or leaving the lot cannot erase a run.
                f['detached'] = True
            else:
                f['path'] = resolved['path']
                f['detached'] = False


def normalize(model, notes):
    """Drop structurally invalid fixtures; retain context orphans with reasons."""
    if 'climate_zones' in model:
        kept = {}
        raw = model['climate_zones']
        if not isinstance(raw, dict):
            notes.append('Dropped invalid climate_zones; expected an entity map.')
            raw = {}
        ids = {r['id'] for b in model.get('buildings', []) for r in b.get('rooms', [])}
        ids.update(r['id'] for r in model.get('site', {}).get('yard_rooms', []))
        for entity, value in raw.items():
            try:
                zone = validate_climate_zone(entity, value)
                if zone is not None:
                    kept[entity] = {**zone, **{key: [r for r in zone[key] if r in ids] for key in ('rooms', 'except')}}
            except ValueError as exc:
                notes.append(f'Dropped climate zone for {entity}: {exc}')
        model['climate_zones'] = kept
    if 'camera_views' in model:
        kept = {}
        raw = model['camera_views']
        if not isinstance(raw, dict):
            notes.append('Dropped invalid camera_views; expected an entity map.')
            raw = {}
        for entity, value in raw.items():
            try:
                value = validate_camera_view(entity, value)
                if len(kept) >= 64:
                    raise ValueError('A house can have at most 64 camera views.')
                kept[entity] = value
            except ValueError as exc:
                notes.append(f'Dropped camera view for {entity}: {exc}')
        model['camera_views'] = kept
    if 'light_fixtures' in model:
        raw = model['light_fixtures']
        kept = {}
        if not isinstance(raw, dict):
            notes.append('Dropped invalid light_fixtures; expected an entity map.')
            raw = {}
        ids = set()
        for entity, fixtures in raw.items():
            try:
                _entity(entity)
                if not isinstance(fixtures, list):
                    raise ValueError('Expected a fixture list.')
            except ValueError as exc:
                notes.append(f'Dropped fixtures for {entity}: {exc}')
                continue
            rows = []
            for fixture in fixtures:
                try:
                    f = validate(fixture)
                    if f['id'] in ids or len(rows) >= MAX_FIXTURES:
                        raise ValueError('Duplicate fixture id or more than 64 fixtures.')
                except ValueError as exc:
                    notes.append(f'Dropped a fixture for {entity}: {exc}')
                    continue
                _resolve(model, f)
                if reason := _context_error(model, f):
                    f.update(orphaned=True, orphan_reason=reason)
                rows.append(f)
                ids.add(f['id'])
            if rows:
                kept[entity] = rows
        model['light_fixtures'] = kept
    if 'light_fixtures_meta' in model:
        raw = model['light_fixtures_meta']
        kept = {}
        if not isinstance(raw, dict):
            notes.append('Dropped invalid light_fixtures_meta; expected an entity map.')
            raw = {}
        for entity, value in raw.items():
            try:
                _entity(entity)
                if not isinstance(value, dict) or set(value) - {'output_lm'}:
                    raise ValueError('Expected output_lm metadata.')
                kept[entity] = {'output_lm': _number(value.get('output_lm', DEFAULT_OUTPUT_LM), 'output in lumens', 0, MAX_OUTPUT_LM)}
            except ValueError as exc:
                notes.append(f'Dropped fixture metadata for {entity}: {exc}')
        model['light_fixtures_meta'] = kept


def signature(entity_id, fixtures):
    """Stable SHA-256 of resolved fixture data (or a live output envelope)."""
    payload = json.dumps([entity_id, fixtures], sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def attach_model_frames(fixtures_map, cache=None):
    """Copy outbound fixtures and resolve each model record once per response.

    Missing assets keep their fixtures and fall back to the mount position.
    Never call this on the persistence path: model_frame is derived read data.
    """
    from services import twin_model_anchors, twin_model_records
    fixtures = deepcopy(fixtures_map)
    frames = {} if cache is None else cache
    for rows in fixtures.values():
        for fixture in rows:
            if fixture.get('shape') != 'model':
                continue
            asset = fixture['model']
            if asset not in frames:
                try:
                    record = twin_model_records.get(asset)
                except KeyError:
                    record = None
                frames[asset] = twin_model_anchors.model_frame(record)
            fixture['model_frame'] = deepcopy(frames[asset])
    return fixtures


def live_layout(model):
    """Maps for GET /api/house/live, including output in the entity signature."""
    fixtures = attach_model_frames(model.get('light_fixtures', {}))
    meta = deepcopy(model.get('light_fixtures_meta', {}))
    for entity in fixtures:
        meta.setdefault(entity, {'output_lm': DEFAULT_OUTPUT_LM})
    return {'light_fixtures': fixtures, 'light_fixtures_meta': meta, 'camera_views': deepcopy(model.get('camera_views', {})),
            'climate_zones': deepcopy(model.get('climate_zones', {})),
            'light_fixtures_signatures': {eid: signature(eid, {'fixtures': rows, **meta[eid]}) for eid, rows in fixtures.items()}}


def validate_camera_view(entity, value):
    if not isinstance(entity, str) or not re.fullmatch(r'camera\.[a-z0-9_]+', entity):
        raise ValueError('Choose a camera entity.')
    if not isinstance(value, dict) or set(value) - {'at', 'aim', 'fov_deg'}:
        raise ValueError('Choose a camera aim and field of view.')
    aim = _vector(value.get('aim'), 3, 'aim')
    if math.hypot(*aim) > 2000:
        raise ValueError('Camera aim must stay within 2000 feet of the lot origin.')
    return {'aim': aim, 'fov_deg': _number(value.get('fov_deg', 90), 'field of view', 10, 160)}


def validate_climate_zone(entity, value):
    if not isinstance(entity, str) or not re.fullmatch(r'climate\.[a-z0-9_]+', entity):
        raise ValueError('Choose a climate entity.')
    if not isinstance(value, dict) or 'scope' not in value or set(value) - {'scope', 'rooms', 'except'}:
        raise ValueError('Choose a climate scope, rooms and except list.')
    if value['scope'] is not None and value['scope'] not in ('house', 'floor', 'rooms'):
        raise ValueError('Choose house, floor or rooms.')
    result = {'scope': value['scope']}
    for key in ('rooms', 'except'):
        rows = value.get(key, [])
        if not isinstance(rows, list) or len(rows) > 64 or any(not isinstance(r, str) for r in rows):
            raise ValueError('Choose at most 64 room ids per list.')
        result[key] = list(dict.fromkeys(rows))
    return result if value['scope'] is not None else None


def _piece_host_input(model, value):
    """Agent convenience syntax; persist only the existing fixture anchor form."""
    value = deepcopy(value)
    if not isinstance(value, dict) or 'host' not in value:
        return value
    from services.twin_piece_frames import resolve_piece_host
    from services.twin_model import _host_error
    building = next((b for b in model.get('buildings', []) if b['id'] == value.get('building')), None)
    yard = (value.get('host', {}).get('piece') or {}).get('site') is True
    if yard:
        if value.get('building'):
            raise ValueError('A building fixture cannot host on a site piece.')
        building = model
    if building is None:
        raise ValueError('Choose the building containing the fixture host piece.')
    h = resolve_piece_host(building, value.pop('host'))
    if not isinstance(h, dict) or 'piece' not in h or (reason := _host_error(h, building)):
        raise ValueError('Choose an existing piece with a face or finite at and unit normal.')
    ref = h['piece']
    value['anchor'] = dict(host=dict(kind='piece', id=ref['id'], piece_kind=ref['kind'],
                                     **(dict(site=True,**({'segment':ref['segment']} if 'segment' in ref else {})) if yard else dict(building=building['id'])),
                                     **({'porch':ref['porch']} if 'porch' in ref else {})), local=h['at'], normal=h['normal'])
    value['ref'] = 'absolute'
    point, normal = piece_fixture_point(model, value['anchor'])
    value['at'] = point
    if value.get('shape') == 'model':
        value['mount_normal'] = normal
    if value.get('shape') == 'area':
        value['facing'] = normal
    if value.get('shape') == 'spot':
        value.setdefault('aim', [p+20*n for p,n in zip(point,normal)])
    return value


def apply_op(model, op, *, _defer_resolve=False):
    """Mutate the private editor model; validation errors abort its one round."""
    kind = op['op']
    if kind == 'set_climate_zone':
        entity = op.get('entity')
        value = validate_climate_zone(entity, {key: op[key] for key in ('scope', 'rooms', 'except') if key in op})
        zones = model.setdefault('climate_zones', {})
        if value is None:
            zones.pop(entity, None)
        else:
            zones[entity] = value
        return 'Changed the climate zone.'
    if kind == 'set_camera_view':
        entity = op.get('entity_id')
        value = validate_camera_view(entity, op.get('view'))
        views = model.setdefault('camera_views', {})
        if entity not in views and len(views) >= 64:
            raise ValueError('A house can have at most 64 camera views.')
        views[entity] = value
        return 'Changed the camera view.'
    entity = _entity(op.get('entity_id'))
    if kind == 'set_light_output':
        value = _number(op.get('output_lm'), 'output in lumens', 0, MAX_OUTPUT_LM)
        model.setdefault('light_fixtures_meta', {})[entity] = {'output_lm': value}
        return 'Changed the light output.'
    fixtures = model.setdefault('light_fixtures', {}).setdefault(entity, [])
    if kind == 'add_light_fixture':
        if len(fixtures) >= MAX_FIXTURES:
            raise ValueError('An entity can have at most 64 fixtures.')
        value = _piece_host_input(model, op.get('fixture'))
        if isinstance(value, dict):
            value.setdefault('id', 'fixture:' + str(uuid4()))
            if value.get('glow_part') is not None and not value.get('anchor'):
                raise ValueError('Choose a part of the model hosting this area light.')
        value = validate(value)
        if any(f['id'] == value['id'] for rows in model['light_fixtures'].values() for f in rows):
            raise ValueError('That fixture id already exists.')
    else:
        previous = next((f for f in fixtures if f['id'] == op.get('id')), None)
        if previous is None:
            raise ValueError('That light fixture is missing.')
        if kind == 'delete_light_fixture':
            fixtures.remove(previous)
            if not fixtures:
                del model['light_fixtures'][entity]
            return 'Deleted the light fixture.'
        change = op.get('change')
        if not isinstance(change, dict) or 'id' in change:
            raise ValueError('Choose fixture changes; the id stays fixed.')
        baseline = previous
        if 'shape' in change and change['shape'] != previous['shape']:
            # An explicit shape change keeps common fields and compatible
            # geometry, but cannot carry stale spot/line parameters with it.
            allowed = _SHAPES.get(change['shape'], set()) if isinstance(change['shape'], str) else set()
            baseline = {k: v for k, v in previous.items() if k in {'id', 'shape', 'share', 'ref', 'building', 'level'} | allowed}
        candidate = _piece_host_input(model, {**baseline, **change})
        if 'at' in change and 'anchor' not in change:
            candidate.pop('anchor', None)
            candidate.pop('glow_part', None)
        if change.get('glow_part') is not None and not candidate.get('anchor'):
            raise ValueError('Choose a part of the model hosting this area light.')
        if 'share' in change and change['share'] is None:
            candidate.pop('share', None)
        if 'anchors' in change and change['anchors'] is None:
            candidate.pop('anchors', None)
        selected_model=change.get('model')
        model_changed='model' in change and (selected_model.removeprefix('polyhaven:') if isinstance(selected_model,str) else selected_model)!=previous.get('model')
        for optional in ('scale_axes', 'pendant_drop_ft'):
            if optional in change and change[optional] is None or model_changed and optional not in change:
                candidate.pop(optional, None)
        requested_normal = candidate.get('mount_normal')
        if (candidate.get('shape') == 'model' and isinstance(requested_normal, str)
                and requested_normal in ('out', 'down', 'up')
                and (candidate.get('anchor') or {}).get('host', {}).get('kind') == 'piece'):
            resolved = piece_fixture_point(model, {k: v for k, v in candidate['anchor'].items() if k != 'facing'})
            if resolved:
                candidate['mount_normal'] = ([0, 0, -1 if requested_normal == 'down' else 1]
                                             if requested_normal != 'out' else resolved[1])
        value = validate(candidate)
        field = 'mount_normal' if value['shape'] == 'model' else 'facing' if value['shape'] == 'area' else None
        anchor = value.get('anchor')
        if field in change and (anchor or {}).get('host', {}).get('kind') == 'piece':
            normal = value[field]
            resolved = piece_fixture_point(model, anchor)
            if resolved is not None:
                if isinstance(normal, str):
                    normal = [0, 0, -1 if normal == 'down' else 1] if normal in ('down', 'up') else resolved[1]
                from services.twin_piece_frames import piece_frame, piece_vector
                h = anchor['host']
                b = model if h.get('site') is True else next(b for b in model['buildings'] if b['id'] == h['building'])
                frame = piece_frame(b, dict(kind=h['piece_kind'], id=h['id'], **{k:h[k] for k in ('porch','site','segment') if k in h}))
                if change[field] == 'out':
                    anchor.pop('facing', None)
                else:
                    anchor['facing'] = piece_vector(dict(yaw_deg=-b.get('rotation', 0)-frame['yaw_deg']), normal)
    _in_lot(model, value)
    if not _defer_resolve:
        _resolve(model, value)
    _in_lot(model, value)
    if kind == 'add_light_fixture':
        fixtures.append(value)
    else:
        fixtures[fixtures.index(previous)] = value
    return 'Added the light fixture.' if kind == 'add_light_fixture' else 'Changed the light fixture.'


def _building_base(model, building):
    """The rendered buildingBase, including the auto-foundation ground samples."""
    if building.get('foundation', {}).get('mode') != 'auto':
        return building.get('base', 0)
    site = model.get('site', {})
    pads = site.get('terraces', [])
    first = min(building.get('levels', []), key=lambda l: l['elevation'], default={})
    outline = first.get('outline', [])
    if len(outline) < 3:
        points = [p for r in building.get('rooms', []) if r.get('level') == first.get('id') for p in r.get('polygon', [])]
        joints = {j['id']: j['at'] for j in building.get('joints', [])}
        points += [p for w in building.get('walls', []) for p in
                   ([w['from'], w['to']] if 'from' in w else [joints[j] for j in w.get('joints', []) if j in joints])]
        if points:
            lo, hi = ([fn(p[i] for p in points) for i in (0, 1)] for fn in (min, max))
            outline = [[lo[0], lo[1]], [hi[0], lo[1]], [hi[0], hi[1]], [lo[0], hi[1]]]
    poly = [_world(building, p) for p in outline]
    if not poly:
        return terrain.ground_at(pads, building.get('position', [0, 0]), site.get('grade_marks')) + building['foundation'].get('offset_ft', 0)
    samples = list(poly)
    for a, b in zip(poly, poly[1:] + poly[:1]):
        count = max(1, math.ceil(math.dist(a, b)))
        samples.extend([[a[k] + (b[k]-a[k])*j/count for k in (0, 1)] for j in range(count+1)])
    # Match the local one-foot grid used by footprintGround, then include pad
    # vertices and intersections so a narrow high pad cannot fall between it.
    from services.twin_register import to_local
    local = [to_local(building, p) for p in poly]
    x, y = min(p[0] for p in local), min(p[1] for p in local)
    while x <= max(p[0] for p in local):
        yy = y
        while yy <= max(p[1] for p in local):
            if terrain.inside(local, [x, yy]):
                samples.append(_world(building, [x, yy]))
            yy += 1
        x += 1
    samples.extend(p for pad in pads for p in pad['polygon'] if terrain.inside(poly, p))
    for pad in pads:
        for a, b in zip(pad['polygon'], pad['polygon'][1:] + pad['polygon'][:1]):
            for c, d in zip(poly, poly[1:] + poly[:1]):
                v, w = [b[i]-a[i] for i in (0, 1)], [d[i]-c[i] for i in (0, 1)]
                den = v[0]*w[1]-v[1]*w[0]
                if abs(den) < 1e-10:
                    continue
                q = [c[i]-a[i] for i in (0, 1)]
                t, u = (q[0]*w[1]-q[1]*w[0])/den, (q[0]*v[1]-q[1]*v[0])/den
                if 0 <= t <= 1 and 0 <= u <= 1:
                    samples.append([a[i]+t*v[i] for i in (0, 1)])
    samples.extend(terrain.mark_footprint_samples(poly, site.get('grade_marks')))
    return max(terrain.ground_at(pads, p, site.get('grade_marks')) for p in samples) + building['foundation'].get('offset_ft', 0)


def _anchor_geometry(value):
    # Appearance and provenance do not reshape a host.
    ignored = {'materials', 'material', 'tint', 'color', 'colour', 'name', 'label',
               'src', 'source', 'confidence', 'visible_in', 'casts_shadow', 'light_entity',
               'mower_entity', 'dock', 'deck_width_m', 'gps_anchor', 'bearing_fix_deg',
               'vacuum_entity', 'robot', 'map_anchor', 'map_rotation_deg', 'map_mirror',
               'emissive', 'emissive_color', 'slots', 'finishes', 'faces',
               'floor_material', 'ceiling_material', 'wall_material', 'ha_area'}
    if isinstance(value, dict):
        return {k: _anchor_geometry(v) for k, v in value.items() if k not in ignored}
    if isinstance(value, list):
        return [_anchor_geometry(v) for v in value]
    if type(value) in (int, float):
        return round(value, 8)
    return value


def _anchor_frame(model, host):
    """Return geometry plus nested rigid frames in east/north/up feet."""
    kind, hid = host['kind'], host['id']
    if kind == 'piece':
        from services.twin_piece_frames import piece_frame
        if host.get('site') is True:
            f=piece_frame(model,dict(kind=host.get('piece_kind'),id=hid,site=True,**({'segment':host['segment']} if 'segment' in host else {})))
            return ({}, [(f['origin'],[f['yaw_deg'],0,0])]) if f else None
        b = next((b for b in model.get('buildings', []) if b['id'] == host.get('building')), None)
        f = b and piece_frame(b, dict(kind=host.get('piece_kind'), id=hid, **({'porch':host['porch']} if 'porch' in host else {})))
        if not f:
            return None
        return {}, [([*b.get('position', [0,0]), _building_base(model,b)], [b.get('rotation',0),0,0]), (f['origin'], [f['yaw_deg'],0,0])]
    if kind == 'fixture' and not host.get('building'):
        lamps = [p for rows in model.get('light_fixtures', {}).values() for p in rows
                 if p.get('id') == hid and p.get('shape') == 'model']
        if len(lamps) == 1:
            p = lamps[0]
            normal = p.get('mount_normal', [0, 0, 1])
            length = math.hypot(*normal)
            nx, ny, nz = (v / length for v in normal)
            yaw = math.degrees(math.atan2(nx, -ny)) if math.hypot(nx, ny) >= 1e-12 else 0
            pitch = math.degrees(math.acos(max(-1, min(1, nz))))
            origin = list(p['at'])
            origin[2] += _anchor_reference(model, p, origin) + p.get('offset_ft', 0)
            geometry = {k: v for k, v in p.items() if k not in (
                'at', 'ref', 'building', 'level', 'offset_ft', 'mount_normal', 'rotation_deg', 'anchor')}
            return _anchor_geometry(geometry), [(origin, [yaw, pitch, 0]), ([0, 0, 0], [p.get('rotation_deg', 0), 0, 0])]
    lists = {'wall': 'walls', 'roof': 'roofs', 'room': 'rooms', 'porch': 'porches',
             'stair': 'stairs', 'opening': 'openings', 'item': 'items',
             'fixture': 'fixtures', 'light': 'lights', 'anchor': 'anchors', 'solar_zone': 'solar_zones'}
    matches = []
    for b in model.get('buildings', []):
        if host.get('building') and b['id'] != host['building']:
            continue
        if kind == 'building':
            pieces = [b] if hid in (b['id'], 'structure') else []
        elif kind == 'floor':
            pieces = [l for l in b.get('levels', []) if hid == 'floor:' + l['id'] or hid == l['id']]
        elif kind == 'roof':
            sections = b.get('roof', {}).get('sections', b.get('roofs', []))
            pieces = [p for i, p in enumerate(sections) if (p.get('id') or f'roof:{i}') == hid]
        else:
            pieces = [p for p in b.get(lists.get(kind, ''), []) if p.get('id') == hid]
            if kind == 'porch' and isinstance(b.get('porch'), dict) and hid == b['porch'].get('id', 'porch'):
                pieces.append(b['porch'])
        matches.extend((b, p) for p in pieces if p.get('state') not in ('ghost', 'proposal'))
    if len(matches) == 1:
        b, p = matches[0]
        pos = b.get('position', [0, 0])
        frames = [([*pos, _building_base(model, b)], [b.get('rotation', 0), 0, 0])]
        geometry = deepcopy(p)
        if kind == 'building':
            geometry = {k: v for k, v in geometry.items() if k not in ('position', 'rotation', 'base', 'foundation')}
            geometry['foundation'] = {k: v for k, v in b.get('foundation', {}).items() if k not in ('mode', 'offset_ft')}
        if kind in ('item', 'fixture'):
            from services.twin_model_hosts import world_point
            try:
                if kind == 'fixture' and p.get('rect'):
                    x0, y0, x1, y1 = p['rect']
                    centre = [(x0+x1)/2, (y0+y1)/2]
                    level = next(l for l in b['levels'] if l['id'] == p['level'])
                    host_floor = p.get('host', {}).get('floor')
                    room = next((r for r in b.get('rooms', []) if r.get('id') == host_floor), None)
                    if room is None and not (p.get('host') and not host_floor):
                        room = next((r for r in b.get('rooms', []) if r.get('level') == p['level']
                            and r.get('state') != 'ghost' and terrain.inside(r.get('polygon', []), centre)), None)
                    point = [*centre, level['elevation'] + (room or {}).get('floor_offset_ft', 0) + p.get('z0', 0)]
                elif 'host' in p:
                    point = world_point(b, p['host'], p.get('offset', 0))
                else:
                    at = (p.get('position') or p['at']) if host.get('frame') == 'piece' else p['at']
                    level = next((l for l in b.get('levels', []) if l['id'] == p.get('level')), {})
                    # Unmarked anchors retain 6d3f43ad's free-item z origin.
                    default_z = level.get('elevation', 0) if host.get('frame') == 'piece' else 0
                    point = [*at[:2], at[2] if len(at) > 2 else default_z]
            except (ValueError, KeyError, StopIteration):
                return None
            point[2] += p.get('elevation', 0)
            frames.append((point, [p.get('rotation', 0), p.get('pitch', 0), p.get('roll', 0)]))
            geometry = {k: v for k, v in geometry.items() if k not in ('host', 'at', 'position', 'rotation', 'pitch', 'roll', 'elevation', 'offset', 'z0')}
            if kind == 'fixture' and p.get('rect'):
                geometry['rect'] = [x1-x0, y1-y0]
        elif kind == 'wall' and host.get('frame') == 'piece':
            # Opt-in rigid wall frame. Historical unmarked wall anchors keep
            # their building frame and detach-on-reshape behaviour below.
            joints = {j['id']: j['at'] for j in b.get('joints', [])}
            ids = p.get('joints') or []
            if not (p.get('from') is not None and p.get('to') is not None) and len(ids) != 2:
                return None
            a = p.get('from') if p.get('from') is not None else joints.get(ids[0])
            end = p.get('to') if p.get('to') is not None else joints.get(ids[1])
            if a is None or end is None or math.dist(a, end) < 1e-9:
                return None
            level = next((l for l in b.get('levels', []) if l['id'] == p.get('level')), {})
            frames.append(([*a, level.get('elevation', 0)], [math.degrees(math.atan2(end[1]-a[1],end[0]-a[0])), 0, 0]))
            geometry = {k:v for k,v in p.items() if k not in ('joints', 'from', 'to')}
            geometry['length'] = math.dist(a, end)
        elif kind == 'opening' and host.get('frame') == 'piece':
            from services.twin_floors import opening_reference
            wall = next((w for w in b.get('walls', []) if w['id'] == p.get('wall')), None)
            if wall:
                a, end = wall.get('from'), wall.get('to')
                if a is None:
                    joints = {j['id']:j['at'] for j in b.get('joints', [])}
                    a, end = (joints[j] for j in wall['joints'])
                length = math.dist(a, end)
                if not length:
                    return None
                level = next((l for l in b.get('levels', []) if l['id'] == wall.get('level')), {})
                origin = [a[i]+(end[i]-a[i])*p['at']/length for i in (0,1)]
                origin.append(level.get('elevation',0)+opening_reference(b,wall,p['at'])[0]+p.get('sill',0))
                yaw = math.degrees(math.atan2(end[1]-a[1],end[0]-a[0]))
            else:
                section = next((s for s in b.get('roof',{}).get('sections',[]) if s['id'] == p.get('section')), None)
                if not section or not section.get('rect'):
                    return None
                axis = 1 if section.get('ridge') == 'y' else 0
                origin = [p.get('x', 0), p.get('y', 0), section['plate'] + p.get('sill', 0)]
                origin[axis] = section['rect'][axis+(2 if p.get('gable') == 'rear' else 0)]
                yaw = 90 if axis == 0 else 0
            frames.append((origin,[yaw,0,0]))
            geometry = {k:v for k,v in p.items() if k not in ('at','x','y','sill','head')}
            geometry['height'] = p.get('head',p.get('height',0)+p.get('sill',0))-p.get('sill',0)
        else:
            level = next((l for l in b.get('levels', []) if l['id'] == p.get('level')), None)
            geometry = [geometry, {k: level.get(k) for k in ('elevation', 'ceiling')} if level else None]
            # Connected walls store joint ids; changing a joint reshapes the mesh.
            if kind in ('wall', 'opening'):
                wall = p if kind == 'wall' else next((w for w in b.get('walls', []) if w['id'] == p.get('wall')), {})
                geometry.extend([wall, [j for j in b.get('joints', []) if j['id'] in wall.get('joints', [])], b.get('roof', b.get('roofs', []))])
                geometry.extend([[o for o in b.get('openings', []) if o.get('wall') == wall.get('id')],
                                 [r for r in b.get('rooms', []) if r.get('level') == wall.get('level')]])
        return _anchor_geometry(geometry), frames
    if matches or host.get('building'):
        return None
    site = model.get('site', {})
    name = {'terrace': 'terraces', 'retaining_wall': 'terraces', 'hardscape': 'hardscape', 'fence': 'fence', 'furniture': 'furniture', 'planting': 'planting'}.get(kind)
    pool = site.get('pool') or {}
    if kind == 'pool':
        pieces = [pool] if hid == pool.get('id', 'pool:0') else []
    elif kind in ('spa', 'ledge', 'steps'):
        pieces = [p for p in pool.get('features', []) if p.get('id') == hid and p.get('kind') == kind]
    else:
        pieces = [p for p in _pieces(site.get(name)) if p.get('id') == hid]
    if len(pieces) != 1:
        return None
    p = pieces[0]
    if kind in ('furniture', 'planting'):
        if not p.get('at'):
            return None
        origin = p['at'][:2]
        height = terrain.ground_at(site.get('terraces', []), origin, site.get('grade_marks')) + p.get('elevation', 0)
        geometry = {k: v for k, v in p.items() if k not in ('at', 'rotation', 'pitch', 'roll', 'elevation')}
        return _anchor_geometry(geometry), [([*origin, height], [p.get('rotation', 0), p.get('pitch', 0), p.get('roll', 0)])]
    key = next((k for k in ('polygon', 'points', 'polyline') if p.get(k)), None)
    if key is None:
        return None
    points, pads = p[key], site.get('terraces', [])
    origin = points[0]
    height = p.get('elevation') if p.get('elevation') is not None else terrain.ground_at(pads, origin, site.get('grade_marks'))
    if kind in ('terrace', 'retaining_wall'):
        height = twin_pad_surface.surface_at(p, origin)
    if kind in ('pool', 'spa', 'ledge', 'steps'):
        if not pool.get('polygon'):
            return None
        # The seated datum (poolDatum in twin_ground.js).
        coping = pool.get('coping')
        height = (terrain.ground_at(pads, pool['polygon'][0], site.get('grade_marks')) + (pool.get('elevation') or 0)
                  - (.12 if (1 if coping is None else coping) > 0 else 0))
        if kind == 'spa':
            raise_in = p.get('raise_in')
            height += .45 + (((12 if raise_in is None else raise_in) / 12) if (p.get('mode') or 'raised') == 'raised' else 0)
    geometry = {**p, key: [[q[i]-origin[i] for i in (0, 1)] for q in points]}
    if kind == 'retaining_wall':
        tops = [[i, terrain.wall_top(pads, p, i, marks=site.get('grade_marks'))] for i, edge in enumerate(p.get('edges', []))
                if edge.get('edge') == 'sharp' and edge.get('wall', {}).get('top') == 'stepped']
        tops += [[i, terrain.wall_top_segments(pads, p, i, site.get('grade_marks'))] for i, edge in enumerate(p.get('edges', []))
                 if edge.get('edge') == 'sharp' and edge.get('wall') and edge['wall'].get('top') != 'stepped'
                 and terrain.marks_reach_edge(site.get('grade_marks'), p, i)]
        if tops:
            # Neighbour-dependent tops are reshapes, never pad-wide frame moves.
            geometry['_wall_tops'] = tops
    # Relative ground profiles distinguish a rigid translation from a pad step
    # bending a fence/hardscape after it moves.
    if kind in ('hardscape', 'fence') and p.get('elevation') is None:
        geometry['_ground'] = [terrain.ground_at(pads, q, site.get('grade_marks'))-height for q in points]
    if kind in ('pool', 'spa', 'ledge', 'steps'):
        pool_origin = pool['polygon'][0]
        relative = lambda ps: [[q[i]-pool_origin[i] for i in (0, 1)] for q in ps]
        # Pool depth sets feature slab bottoms; siblings cut their surfaces.
        # Normalize against the pool so translating the whole group is rigid.
        siblings = [{**f, 'polygon': relative(f.get('polygon', []))} for f in pool.get('features', [])
                    if kind == 'pool' or f.get('id') != hid]
        if kind == 'pool':
            geometry['features'] = siblings
        else:
            geometry['_pool'] = {**pool, 'polygon': relative(pool['polygon']), 'features': siblings}
    return _anchor_geometry(geometry), [([*origin, height], [0, 0, 0])]


def _anchor_rotate(point, angles, inverse=False):
    # THREE's YXZ object rotation, converted from [east, up, -north].
    def yaw(p, a):
        c, s = math.cos(a), math.sin(a)
        return [p[0]*c-p[1]*s, p[0]*s+p[1]*c, p[2]]

    def pitch(p, a):
        c, s = math.cos(a), math.sin(a)
        return [p[0], p[1]*c-p[2]*s, p[2]*c+p[1]*s]

    def roll(p, a):
        c, s = math.cos(a), math.sin(a)
        return [p[0]*c-p[2]*s, p[1], p[0]*s+p[2]*c]

    turns = [(yaw, angles[0]), (pitch, angles[1]), (roll, angles[2])]
    for rotate, angle in turns if inverse else reversed(turns):
        point = rotate(point, math.radians(-angle if inverse else angle))
    return point


def _anchor_transform(point, frames, inverse=False):
    for origin, angles in frames if inverse else reversed(frames):
        point = (_anchor_rotate([point[i]-origin[i] for i in range(3)], angles, True) if inverse
                 else [v+origin[i] for i, v in enumerate(_anchor_rotate(point, angles))])
    return point


def _anchor_reference(model, fixture, point):
    try:
        reference = _reference(model, fixture, point)
    except ValueError:
        # The client resolves a missing floor at datum zero, retaining the
        # authored reference so restoring the floor can repair the orphan.
        return 0
    if fixture['ref'] == 'floor':
        building = next(b for b in model['buildings'] if b['id'] == fixture['building'])
        reference += _building_base(model, building) - building.get('base', 0)
    return reference


def _follow_roof_anchor(before, after, fixture, anchor, index, old_frame, new_frame, cache=None):
    """Project roof/zone path points onto their changed plane in the same edit."""
    from services import twin_solar, twin_model_roofs
    cache = {} if cache is None else cache
    def faces_of(side, b, geometry):
        # One face list per building and side per edit, not per anchor point.
        key = ('roof-faces', side, b['id'])
        if key not in cache:
            cache[key] = twin_solar.faces(geometry)
        return cache[key]
    host = anchor['host']
    kind = host['kind']
    if kind not in ('roof', 'solar_zone') or old_frame is None or new_frame is None:
        return False
    def owner(model):
        collection = 'solar_zones' if kind == 'solar_zone' else 'roofs'
        matches = [(b, p) for b in model['buildings']
                   if not host.get('building') or b['id'] == host['building']
                   for p in (b.get('roof', {}).get('sections', b.get('roofs', [])) if kind == 'roof'
                             else b.get(collection, []))
                   if p['id'] == host['id']]
        return matches[0] if len(matches) == 1 else (None, None)
    old_b, old_piece = owner(before)
    new_b, new_piece = owner(after)
    if old_b is None or new_b is None:
        return False
    if old_piece == new_piece:
        return False  # The ordinary rigid-frame path already carries buildings.
    def roof_building(b):
        if 'roof' not in b and 'roofs' in b:
            return b
        return {**b, 'roofs': [twin_model_roofs.from_section(s) for s in b.get('roof', {}).get('sections', [])]}
    old_geometry, new_geometry = roof_building(old_b), roof_building(new_b)
    # For a roof/zone the anchor's local point is in building coordinates.
    point = anchor['local']
    rid = old_piece['roof'] if kind == 'solar_zone' else old_piece['id']
    candidates = [f for f in faces_of('old', old_b, old_geometry) if f['roof'] == rid
                  and (kind != 'solar_zone' or all(abs(a-b) < twin_solar.EPS
                       for a, b in zip(f['plane'], old_piece['plane'])))]
    if not candidates:
        return False
    def contains(face, p):
        uv = twin_solar.project(face['plane'], p[:2])
        return all(sum(n[i]*uv[i] for i in (0, 1)) <= c+twin_solar.EPS
                   for n, c, _, _ in twin_solar._boundaries(face))
    candidates = [f for f in candidates if contains(f, point)]
    if not candidates:
        return False
    old_face = min(candidates, key=lambda f: abs(point[2]-sum(f['plane'][i]*point[i] for i in (0, 1))-f['plane'][2]))
    target = list(point)
    old_roof = next((r for r in old_geometry['roofs'] if r['id']==rid), None)
    new_roof = next((r for r in new_geometry['roofs'] if r['id']==rid), None)
    if old_roof and new_roof and len(old_roof['area'])==len(new_roof['area']):
        deltas = [[b[i]-a[i] for i in (0,1)] for a,b in zip(old_roof['area'],new_roof['area'])]
        if deltas and all(math.dist(delta,deltas[0]) < twin_solar.EPS for delta in deltas):
            target[:2] = [point[i]+deltas[0][i] for i in (0,1)]
    uv = twin_solar.project(old_face['plane'], point[:2])
    zone = dict(roof=rid, plane=old_face['plane'], rect=[uv[0]-.5, uv[1]-.5, uv[0]+.5, uv[1]+.5])
    new_face = twin_solar.matching_face(old_face, zone,
        [f for f in faces_of('new', new_b, new_geometry) if contains(f, target)])
    if new_face is None:
        raise ValueError('That moves a roof attachment off its roof plane; move or delete it first.')
    clearance = point[2]-(old_face['plane'][0]*point[0]+old_face['plane'][1]*point[1]+old_face['plane'][2])
    p = new_face['plane']
    local = [*target[:2], p[0]*target[0]+p[1]*target[1]+p[2]+clearance]
    anchor['local'] = local
    world = _anchor_transform(local, new_frame[1])
    fixture['path'][index] = [*world[:2], world[2]-_anchor_reference(after, fixture, world)]
    return True


def remember_batch_references(model, op, references):
    """Snapshot only explicitly authored attachments in their composed frame."""
    kind = op.get('op')
    if kind not in ('add_light_fixture', 'update_light_fixture', 'add_effect_fixture', 'update_effect_fixture'):
        return
    effect = 'effect' in kind
    rows = model.get('effect_fixtures', []) if effect else model.get('light_fixtures', {}).get(op.get('entity_id'), [])
    fid = op.get('id') if kind.startswith('update_') else op.get('fixture', {}).get('id')
    # Generated fixture ids identify the last newly appended row.
    fixture = next((f for f in rows if f['id'] == fid), None) if fid else next(iter(rows[-1:]), None)
    if fixture is None:
        return
    change = op.get('change', op.get('fixture', {}))
    saved = references.setdefault(fixture['id'], {})
    if 'anchor' in change:
        anchor = fixture.get('anchor')
        saved['anchor'] = (_anchor_frame(model, anchor['host']), _anchor_reference(model, fixture, fixture['at'])) if anchor else None
    if 'anchors' in change:
        frames = {}
        for i, anchor in enumerate(fixture.get('anchors', [])):
            if anchor is None:
                continue
            host = anchor['host']
            frame = _anchor_frame(model, host)
            reference = _anchor_reference(model, fixture, fixture['path'][i])
            # Roof projection needs its one building's pre-edit surface too.
            roof_model = None
            if host['kind'] in ('roof', 'solar_zone'):
                roof_model = {'buildings': deepcopy([b for b in model['buildings'] if not host.get('building') or b['id'] == host['building']]),
                              'site': {'terraces': deepcopy(model.get('site', {}).get('terraces', [])),
                                       'grade_marks': deepcopy(model.get('site', {}).get('grade_marks'))}}
            frames[i] = (frame, reference, roof_model)
        saved['anchors'] = frames
    if 'snap' in change:
        snap = fixture.get('snap')
        host = snap and snap['host']
        building = next((b for b in model['buildings'] if host and any(p['id'] == host['id']
                        for p in b.get('walls' if host['kind'] == 'wall' else 'stairs', []))), None)
        # A retaining wall needs its physical boundary and match status from
        # this composed frame; earlier batch members may already have moved it.
        saved['snap'] = (_host_edges(model, host),
                         {k: deepcopy(building[k]) for k in ('id', 'position', 'rotation')} if building else None,
                         _wall_boundary_points(model, host) if host['kind'] == 'retaining_wall' else None,
                         resolve_snap(model, snap) is not None if host['kind'] == 'retaining_wall' else False) if host else (None, None, None, False)
    return fixture['id']


def _follow_anchors(before, after, fixture, cache, references=None):
    for i, anchor in enumerate(fixture.get('anchors', [])):
        if anchor is None:
            continue
        host = anchor['host']
        key = json.dumps(host, sort_keys=True)
        if key not in cache:
            cache[key] = _anchor_frame(before, host), _anchor_frame(after, host)
        old, new = cache[key]
        explicit = (references or {}).get(i)
        if explicit is not None:
            old = explicit[0]
        prior_roof = explicit[2] if explicit and explicit[2] else before
        if _follow_roof_anchor(prior_roof, after, fixture, anchor, i, old, new, {} if explicit else cache):
            continue
        if old is None or new is None or old[0] != new[0]:
            fixture['anchors'][i] = None
            # A ground/floor reference can move even when its host is removed
            # or reshaped. Preserve the last absolute position on detachment.
            point = fixture['path'][i]
            try:
                height = point[2] + (explicit[1] if explicit else _anchor_reference(before, fixture, point))
                fixture['path'][i] = [*point[:2], height - _anchor_reference(after, fixture, point)]
            except (ValueError, StopIteration):
                pass
            continue
        if old[1] == new[1]:
            continue
        point = fixture['path'][i]
        try:
            point = _anchor_transform(anchor['local'], new[1])
            new_ref = _anchor_reference(after, fixture, point)
        except (ValueError, StopIteration):
            fixture['anchors'][i] = None
            continue
        fixture['path'][i] = [*point[:2], point[2]-new_ref]


def _mount_tangent(normal, record):
    """A stable tangent of mountTransform's shortest-arc quaternion (Three axes)."""
    mount = next((a for a in (record or {}).get('anchors', []) if a.get('kind') == 'mount'), {})
    source = mount.get('dir', [0, -1, 0])
    turn = math.radians((record or {}).get('fix', {}).get('turn', 0))
    x, y, z = source
    source = [x*math.cos(turn)+z*math.sin(turn), y, -x*math.sin(turn)+z*math.cos(turn)]
    length = math.hypot(*source)
    source = [v/length for v in source]
    target = [-normal[0], -normal[2], normal[1]]

    def dot(a, b):
        return sum(x*y for x, y in zip(a, b))

    def cross(a, b):
        return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]

    seed = [1, 0, 0] if abs(source[0]) < .9 else [0, 1, 0]
    tangent = [seed[i]-source[i]*dot(seed, source) for i in range(3)]
    length = math.hypot(*tangent)
    tangent = [v/length for v in tangent]
    w = 1+dot(source, target)
    if w >= 1e-8:
        axis = cross(source, target)
    elif abs(source[0]) > abs(source[2]):
        axis = [-source[1], source[0], 0]
    else:
        axis = [0, -source[2], source[1]]
    if w < 1e-8:
        w = 0
    length = math.hypot(*axis, w)
    axis = [v/length for v in axis]
    w /= length
    uv = cross(axis, tangent)
    uuv = cross(axis, uv)
    v = [tangent[i]+2*(w*uv[i]+uuv[i]) for i in range(3)]
    return [v[0], -v[2], v[1]]


def _follow_point_anchor(before, after, fixture, cache, explicit=None):
    anchor = fixture.get('anchor')
    if not anchor:
        return
    key = json.dumps(anchor['host'], sort_keys=True)
    if key not in cache:
        cache[key] = _anchor_frame(before, anchor['host']), _anchor_frame(after, anchor['host'])
    old, new = cache[key]
    if explicit:
        old = explicit[0]
    if old is None or new is None or old[0] != new[0]:
        fixture.pop('anchor', None)
        fixture.pop('glow_part', None)
        # Match line/wall endpoint anchors: detach at the last absolute point.
        reference = explicit[1] if explicit else _anchor_reference(before, fixture, fixture['at'])
        fixture['at'][2] += reference - _anchor_reference(after, fixture, fixture['at'])
        return
    if old[1] == new[1]:
        return

    def direction(v):
        for _, angles in old[1]:
            v = _anchor_rotate(v, angles, True)
        for _, angles in reversed(new[1]):
            v = _anchor_rotate(v, angles)
        return v

    prior = fixture['at'][:]
    prior[2] += explicit[1] if explicit else _anchor_reference(before, fixture, prior)
    point = _anchor_transform(anchor['local'], new[1])
    if fixture.get('aim'):
        aim = fixture['aim'][:]
        aim[2] += _anchor_reference(before, fixture, aim)
        delta = direction([aim[i]-prior[i] for i in range(3)])
        aim = [point[i]+delta[i] for i in range(3)]
        fixture['aim'] = [*aim[:2], aim[2]-_anchor_reference(after, fixture, aim)]
    # Vertical presets have exact normals for rotation maths; keep the authored
    # strings. 'out' is resolved by the client's hostNormal, so leave it alone.
    facing = fixture.get('facing', 'down')
    if fixture['shape'] == 'model' or fixture['shape'] == 'area' and (isinstance(facing, list) or facing in ('down', 'up')):
        normal = fixture.get('mount_normal', [0, 0, 1]) if fixture['shape'] == 'model' else facing
        if isinstance(normal, str):
            normal = [0, 0, -1 if normal == 'down' else 1]

        def dot(a, b):
            return sum(x*y for x, y in zip(a, b))

        def cross(a, b):
            return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]

        def axis(n):
            for seed in ([1, 0, 0], [0, 0, 1], [0, 1, 0]):
                v = [seed[i]-n[i]*dot(seed, n) for i in range(3)]
                length = math.hypot(*v)
                if length > 1e-5:
                    return [x/length for x in v]

        record = None
        if fixture['shape'] == 'model':
            from services import twin_model_records
            model_key = ('mount', fixture['model'])
            if model_key not in cache:
                try:
                    cache[model_key] = twin_model_records.get(fixture['model'])
                except KeyError:
                    cache[model_key] = None
            record = cache[model_key]
        x = _mount_tangent(normal, record) if fixture['shape'] == 'model' else axis(normal)
        radians = math.radians(fixture.get('rotation_deg', 0))
        tangent = cross(normal, x)
        x = direction([x[i]*math.cos(radians)+tangent[i]*math.sin(radians) for i in range(3)])
        normal = direction(normal)
        base = _mount_tangent(normal, record) if fixture['shape'] == 'model' else axis(normal)
        if fixture['shape'] == 'model' or isinstance(facing, list):
            fixture['mount_normal' if fixture['shape'] == 'model' else 'facing'] = normal
        fixture['rotation_deg'] = math.degrees(math.atan2(dot(normal, cross(base, x)), dot(base, x))) % 360
    fixture['at'] = [*point[:2], point[2]-_anchor_reference(after, fixture, point)]


def follow_host_moves(before, after, *, _references=None, _skip_ids=()):
    """Carry endpoint references through rigid host moves before re-resolution.

    Match the old endpoints first. Only a verified whole-host translation or
    the building's explicit frame transform can carry a snap beyond 0.5 ft.
    A reshape/split cannot silently retarget a run to the edge at its old index.
    """
    rows_by_owner = list(after.get('light_fixtures', {}).values())
    rows_by_owner.append(after.get('effect_fixtures', []))
    anchor_frames = {}
    for rows in rows_by_owner:
        for f in rows:
            if f['id'] in _skip_ids: continue  # Mirror ownership already placed these in the new frame.
            explicit = (_references or {}).get(f['id'], {})
            _follow_point_anchor(before, after, f, anchor_frames, explicit.get('anchor'))
            _follow_anchors(before, after, f, anchor_frames, explicit.get('anchors'))
            snap = f.get('snap')
            if not snap or f.get('detached'):
                continue
            snap_frame = explicit.get('snap')
            old = snap_frame[0] if snap_frame else _host_edges(before, snap['host'])
            new = _host_edges(after, snap['host'])
            if not old or not new or (_match(old, snap) is None and not (
                    snap['host']['kind'] == 'retaining_wall' and
                    (snap_frame[3] if snap_frame else resolve_snap(before, snap) is not None))):
                continue
            transform = None
            if snap['host']['kind'] in ('wall', 'step'):
                collection = 'walls' if snap['host']['kind'] == 'wall' else 'stairs'
                b = snap_frame[1] if snap_frame else next((b for b in before['buildings'] if any(p['id'] == snap['host']['id'] for p in b.get(collection, []))), None)
                a = next((a for a in after['buildings'] if b and a['id'] == b['id']), None)
                if a and any(a.get(k, 0) != b.get(k, 0) for k in ('position', 'rotation')):
                    from services.twin_register import to_local
                    transform = lambda p: _world(a, to_local(b, p))
            if transform is None:
                # Compare whole sets, independent of winding, edge order and ids.
                old_points = {tuple(p[:2]) for e in old for p in e}
                new_points = {tuple(p[:2]) for e in new for p in e}
                if snap['host']['kind'] == 'retaining_wall':
                    # Ground marks change the rendered sample count, not the
                    # physical host's boundary or its rigid translation.
                    old_points = snap_frame[2] if snap_frame else _wall_boundary_points(before, snap['host'])
                    new_points = _wall_boundary_points(after, snap['host'])
                    if not old_points or not new_points:
                        continue
                if len(old_points) != len(new_points):
                    continue
                delta = [sum(p[i] for p in new_points)/len(new_points) - sum(p[i] for p in old_points)/len(old_points) for i in (0, 1)]
                if max(abs(v) for v in delta) < 1e-9:
                    continue
                if any(not any(math.dist([p[i]+delta[i] for i in (0, 1)], q) < 1e-6 for q in new_points) for p in old_points):
                    continue
                transform = lambda p: [p[i]+delta[i] for i in (0, 1)]
            candidate = deepcopy(snap)
            candidate['edge'] = {k: transform(p) for k, p in snap['edge'].items()}
            if _match(new, candidate) is not None or (snap['host']['kind'] == 'retaining_wall' and resolve_snap(after, candidate) is not None):
                snap['edge'] = candidate['edge']
