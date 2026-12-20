"""Validation for authored yard edits; polygon topology is owned by terrain."""
import math
import re
from services import twin_terrain as terrain


KINDS = ('beds', 'hardscape', 'edges', 'pool', 'fire_pit', 'fireplaces', 'fence', 'yard_rooms', 'mow_zones')
MATERIALS = ('mulch', 'patio_concrete', 'paving', 'lawn', 'base', 'fence')
FIRE_FIELDS = {'fuel', 'body', 'top', 'height_in', 'glass', 'entity'}
# Library material slots per feature part (user, 2026-11-13: "Why doesn't everything just have
# a material slot"). A missing part is the feature's own default look.
SLOTS = {'beds': ('fill',), 'hardscape': ('surface', 'edging', 'joint'), 'fire_pit': ('body', 'top'),
         'fireplaces': ('surround', 'upper', 'outside', 'mantel', 'hearth'),
         'fence': ('boards', 'posts', 'rails'), 'pool': ('coping', 'interior', 'waterline', 'water'),
         'edges': ('strip',), 'spa': ('coping', 'interior', 'waterline', 'wall', 'water'),
         'ledge': ('interior', 'coping'), 'steps': ('interior', 'coping')}
SITE_ROLES = ('lawn', 'water', 'paving', 'mulch', 'patio_concrete', 'fence',
              'pool_interior', 'pool_waterline', 'pool_coping')


def porch_model_error(model):
    from services.twin_porch_fireplaces import model_error
    return model_error(model)


def _segments(poly):
    return zip(poly, poly[1:] + poly[:1])


def _edge_distance(p, a, b):
    length = sum((b[i]-a[i])**2 for i in (0, 1))
    t = max(0, min(1, sum((p[i]-a[i])*(b[i]-a[i]) for i in (0, 1))/length)) if length else 0
    return math.dist(p, [a[i]+t*(b[i]-a[i]) for i in (0, 1)])


def _contained(outline, poly):
    # Split at every boundary crossing, including collinear boundary vertices.
    # Vertex-only checks miss a shape bridging a notch in a concave pool.
    for a, b in _segments(poly):
        ts = [0, 1]
        length = sum((b[i]-a[i])**2 for i in (0, 1))
        for c, d in _segments(outline):
            den = terrain.cross([0, 0], [b[i]-a[i] for i in (0, 1)], [d[i]-c[i] for i in (0, 1)])
            if abs(den) > 1e-10 and terrain.intersects(a, b, c, d):
                ts.append(terrain.cross(a, c, d)/den)
            for p in (c, d):
                if _edge_distance(p, a, b) < 1e-8:
                    ts.append(sum((p[i]-a[i])*(b[i]-a[i]) for i in (0, 1))/length)
        ts = sorted(ts)
        if any(not terrain.inside(outline, [a[i]+t*(b[i]-a[i]) for i in (0, 1)])
               for t in [*ts, *((x+y)/2 for x, y in zip(ts, ts[1:]))]):
            return False
    return True


def _water_drive(piece):
    if 'drive' in piece:
        if piece['drive'] is None:
            piece.pop('drive')
        else:
            from services.twin_effect_fixtures import water_drive
            piece['drive'] = water_drive(piece['drive'])


def pool_feature(pool, value):
    """Validate one drawn feature and return its canonical defaults, in lot feet."""
    from copy import deepcopy
    if not isinstance(value, dict) or value.get('kind') not in ('ledge', 'steps', 'spa'):
        raise ValueError('Choose a tanning ledge, steps or spa.')
    piece = deepcopy(value)
    kind = piece['kind']
    allowed = {'id', 'kind', 'polygon', 'materials'} | {'ledge': {'depth_in'}, 'steps': {'treads', 'entry_edge'},
        'spa': {'mode', 'raise_in', 'depth_in', 'bench_in', 'bench_width_in', 'spillover', 'materials', 'drive'}}[kind]
    if set(piece) - allowed or not isinstance(piece.get('id'), str) or not 1 <= len(piece['id']) <= 100:
        raise ValueError('Use a pool feature id and supported properties.')
    validate('beds', {'polygon': piece.get('polygon')})
    poly, outline = piece['polygon'], pool['polygon']
    if 'materials' in piece:
        piece['materials'] = material_slots(kind, piece['materials'])
        if not piece['materials']:
            piece.pop('materials')
    if kind != 'spa' and not _contained(outline, poly):
        raise ValueError('Draw the ledge or steps inside the pool.')
    if kind == 'spa':
        _water_drive(piece)
        touching = (any(terrain.inside(outline, p) for p in poly) or any(terrain.inside(poly, p) for p in outline)
                    or any(terrain.intersects(a, b, c, d) for a, b in _segments(poly) for c, d in _segments(outline)))
        distance = min(_edge_distance(p, a, b) for points, edges in ((poly, outline), (outline, poly))
                       for p in points for a, b in _segments(edges))
        if not touching and distance > 2 + 1e-8:
            raise ValueError('Draw the spa within 2 feet of the pool.')
        piece.setdefault('mode', 'raised')
        piece.setdefault('spillover', True)
        if piece['mode'] not in ('raised', 'flush') or type(piece['spillover']) is not bool:
            raise ValueError('Choose raised or flush and a boolean spillover.')
        for field, label, low, high in [('bench_in', 'bench seat depth', 12, 30),
                                        ('bench_width_in', 'bench width', 0, 36)]:
            if field in piece and (not terrain.number(piece[field]) or not low <= piece[field] <= high):
                raise ValueError(f'Choose a {label} from {low} to {high} inches.')
    ranges = {'ledge': [('depth_in', 10, 6, 18)], 'steps': [('treads', 3, 1, 6)],
              'spa': [('raise_in', 12, 6, 24), ('depth_in', 36, 24, 48)]}[kind]
    for field, default, low, high in ranges:
        piece.setdefault(field, default)
        if not terrain.number(piece[field]) or not low <= piece[field] <= high or field == 'treads' and type(piece[field]) is not int:
            raise ValueError(f'Choose {field} from {low} to {high}.')
    if kind == 'steps':
        piece.setdefault('entry_edge', min(range(len(poly)), key=lambda i:
            min(_edge_distance([(poly[i][j]+poly[(i+1) % len(poly)][j])/2 for j in (0, 1)], a, b)
                for a, b in _segments(outline))))
        if type(piece['entry_edge']) is not int or not 0 <= piece['entry_edge'] < len(poly):
            raise ValueError('Choose an entry edge of the step polygon.')
    return piece


def pool_features(pool):
    values = pool.get('features', [])
    if not isinstance(values, list) or len(values) > 12:
        raise ValueError('A pool supports at most 12 drawn features.')
    result = [pool_feature(pool, p) for p in values]
    if len({p['id'] for p in result}) != len(result):
        raise ValueError('Pool feature ids must be unique.')
    return result


def material_slots(name, value, previous=None):
    """Merge a partial {part: slot or null}; null returns that part to the feature default."""
    from services.twin_library import normalize_material_slot
    parts = SLOTS.get(name)
    if not parts:
        raise ValueError('This yard shape has no material slots.')
    if not isinstance(value, dict) or set(value) - set(parts):
        raise ValueError(f"Choose material slots from: {', '.join(parts)}.")
    merged = dict(previous or {})
    for part, slot in value.items():
        slot = normalize_material_slot(slot)
        if slot is None:
            merged.pop(part, None)
        else:
            merged[part] = slot
    return merged


def fire_properties(piece):
    """Validate optional finishes without materializing defaults on legacy pits."""
    for field, choices, default in [('fuel', ('wood', 'gas'), 'wood'),
            ('body', ('stone', 'brick', 'concrete'), 'stone'),
            ('top', ('none', 'granite', 'concrete'), 'none'),
            ('glass', ('amber', 'blue', 'clear'), 'amber')]:
        if piece.get(field, default) not in choices:
            raise ValueError(f'Choose a supported fire pit {field}.')
    if 'glass' in piece and piece.get('fuel', 'wood') != 'gas':
        raise ValueError('Fire glass belongs in a gas pit.')
    if 'height_in' in piece and (not terrain.number(piece['height_in']) or not 6 <= piece['height_in'] <= 30):
        raise ValueError('Choose a fire pit height from 6 to 30 inches.')
    entity = piece.get('entity')
    if entity is not None and (not isinstance(entity, str) or len(entity) > 255 or not re.fullmatch(r'(switch|light|input_boolean|fan)\.[a-z0-9_]+', entity)):
        raise ValueError('Choose a switch, light, input boolean or fan entity.')
    gas = piece.get('fuel') == 'gas'
    return {'fuel': piece.get('fuel', 'wood'), 'body': piece.get('body', 'stone'),
            'top': piece.get('top', 'granite' if gas else 'none'),
            'height_in': piece.get('height_in', 18 if gas else 16.8),
            **({'glass': piece.get('glass', 'amber')} if gas else {})}


PAVER_DEFAULTS = {'layout': 'grid', 'length_in': 24, 'width_in': 24, 'gap_in': 3,
                  'rotation': 0, 'edge': 'whole', 'joint': 'grass', 'lay': 'ground'}
MAX_PAVERS = 5000


def pavers(value):
    if not isinstance(value, dict) or set(value) - set(PAVER_DEFAULTS):
        raise ValueError('Choose supported paver properties.')
    result = {**PAVER_DEFAULTS, **value}
    for field, low, high in [('length_in', 2, 60), ('width_in', 2, 60), ('gap_in', 0, 48), ('rotation', -90, 90)]:
        if not terrain.number(result[field]) or not low <= result[field] <= high:
            raise ValueError(f'Choose paver {field} from {low} to {high}.')
    for field, choices in [('layout', ('stepping', 'grid', 'running_bond', 'diagonal', 'herringbone')),
            ('edge', ('whole', 'cut')), ('joint', ('grass', 'gravel', 'sand', 'none')), ('lay', ('ground', 'level'))]:
        if result[field] not in choices:
            raise ValueError(f'Choose a supported paver {field}.')
    return result


def paver_estimate(piece, settings):
    # Same area / cell-area formula as paverEstimate; raw points conservatively
    # estimate rounded corners without reproducing client curve tessellation.
    # Point widths use their arithmetic mean; the browser weights by station length.
    length = sum(math.dist(a, b) for a, b in zip(piece['points'], piece['points'][1:]))
    widths = [piece.get('width', 3) if w is None else w for w in piece.get('widths', [piece.get('width', 3)])]
    width = settings['width_in'] / 12 if settings['layout'] == 'stepping' else sum(widths) / len(widths)
    return math.ceil(length * width / (((settings['length_in'] + settings['gap_in']) / 12)
                                      * ((settings['width_in'] + settings['gap_in']) / 12)))


PATH_PRESETS = {
    'sidewalk': {'width': 4, 'material': 'patio_concrete', 'corner': 'mitred'},
    'paver': {'width': 3, 'material': 'paving', 'corner': 'rounded', 'pavers': dict(PAVER_DEFAULTS)},
    'driveway': {'width': 10, 'material': 'patio_concrete', 'corner': 'mitred'},
}


def pieces(value):
    """Read legacy singleton site fields and authored collections uniformly."""
    return value if isinstance(value, list) else [value] if isinstance(value, dict) else []


def yard_device_point(site, device):
    """Resolve a floor-style bounding-box host, rejecting points outside concave rooms."""
    host = device.get('host')
    if isinstance(host, dict) and 'piece' in host:
        from services.twin_model import _host_error
        from services.twin_model_hosts import world_point
        plan = dict(site=site)
        if reason := _host_error(host, plan):
            raise ValueError(reason)
        offset = device.get('offset', 0)
        if not terrain.number(offset) or not 0 <= offset <= 100:
            raise ValueError('Choose a distance from the surface from 0 to 100 feet.')
        return world_point(plan, host, offset)[:2]
    if not isinstance(host, dict) or set(host) != {'yard_room', 'u', 'v'}:
        raise ValueError('Pick the ground inside a yard room.')
    room = next((r for r in site.get('yard_rooms', []) if r['id'] == host['yard_room']), None)
    if room is None or any(not terrain.number(host[k]) or not 0 <= host[k] <= 1 for k in ('u', 'v')):
        raise ValueError('Pick the ground inside a yard room.')
    offset = device.get('offset', 0)
    if not terrain.number(offset) or not 0 <= offset <= 100:
        raise ValueError('Choose a height above ground from 0 to 100 feet.')
    polygon = room['polygon']
    low = [min(p[i] for p in polygon) for i in (0, 1)]
    high = [max(p[i] for p in polygon) for i in (0, 1)]
    point = [low[i] + (high[i]-low[i])*host[k] for i, k in enumerate(('u', 'v'))]
    if not terrain.inside(polygon, point):
        raise ValueError('Pick the ground inside the yard room outline.')
    return point


def room_from_feature(name, piece, feature=None):
    """Copy a ground feature's footprint without changing its physical geometry."""
    if name not in ('pool', 'hardscape', 'beds', 'fire_pit'):
        raise ValueError('Choose a pool, patio, planting bed or fire pit.')
    if feature is not None:
        spa = next((p for p in piece.get('features', []) if p['id'] == feature and p['kind'] == 'spa'), None) if name == 'pool' else None
        if spa is None:
            raise ValueError('Choose a spa to make a room.')
        from copy import deepcopy
        return {'name': 'Spa', 'polygon': deepcopy(spa['polygon']),
                'feature': {'list': 'pool', 'id': piece['id'], 'feature': feature}}
    if name == 'fire_pit' and piece.get('shape', 'round') == 'round':
        x, y = piece['at']
        radius = piece.get('radius', 2) + 1.5
        polygon = [[x + radius*math.cos(i*math.pi/16), y + radius*math.sin(i*math.pi/16)] for i in range(32)]
    else:
        polygon = piece.get('polygon')
    if not polygon:
        raise ValueError('Choose a feature with a closed outline.')
    from copy import deepcopy
    return {'name': (piece.get('name') or {'pool': 'Pool', 'hardscape': 'Patio', 'beds': 'Planting bed', 'fire_pit': 'Fire pit'}[name]).strip()[:40],
            'polygon': deepcopy(polygon), **({'feature': {'list': name, 'id': piece['id']}} if piece.get('id') else {})}


def create(name, values, lot, *, require_inside=False):
    if name == 'fireplaces':
        from services import twin_yard_fireplaces as fires
        from copy import deepcopy
        piece = deepcopy(values)
        if error := fires.record_error(piece):
            raise ValueError(error)
        if piece.get('model') and (error := porch_model_error(piece['model'])):
            raise ValueError(error)
        if require_inside and lot and not _contained(lot, fires.outline(piece)):
            raise ValueError('The yard shape must stay inside the lot.')
        return piece, 'Added the outdoor fireplace.'
    if name not in KINDS:
        raise ValueError('Choose a ground feature.')
    path = values.get('kind') == 'path'
    if path and name != 'hardscape' or values.get('kind') not in (None, 'path'):
        raise ValueError('Paths belong in hardscape.')
    defaults = {'material': 'mulch' if name == 'beds' else 'lawn' if name == 'edges' else 'patio_concrete'}
    allowed = {'polygon', 'material'}
    if name == 'yard_rooms':
        defaults = {'name': 'Yard room'}
        allowed = {'polygon', 'name', 'ha_area', 'feature'}
    if name == 'mow_zones':
        defaults = {'name': 'Mowing zone', 'mower': None, 'area': None}
        allowed = {'polygon', 'name', 'mower', 'area'}
    if name == 'pool':
        defaults.update(depth=5, coping=1, material='paving')
        allowed |= {'depth', 'coping', 'features', 'drive'}
    if name == 'fire_pit':
        shape = values.get('shape', 'round')
        if shape not in ('round', 'square', 'rect', 'outline'):
            raise ValueError('Choose Round, Square, Rectangle or Drawn outline.')
        defaults = {'shape': shape, 'fuel': 'wood'}
        if shape == 'round':
            defaults['radius'] = 2
            allowed = {'shape', 'at', 'radius'}
        elif shape in ('square', 'rect') and 'polygon' not in values:
            at = values.get('at')
            width = values.get('side', 4) if shape == 'square' else values.get('width', 4)
            depth = width if shape == 'square' else values.get('depth', 6)
            if (not isinstance(at, list) or len(at) != 2 or not all(terrain.number(v) for v in at)
                    or any(not terrain.number(v) or not .1 <= v <= 200 for v in (width, depth))):
                raise ValueError('Choose a ground point and pit dimensions from 0.1 to 200 feet.')
            allowed = ({'shape', 'at', 'side'} if shape == 'square' else {'shape', 'at', 'width', 'depth'}) | FIRE_FIELDS
            if set(values) - allowed:
                raise ValueError('Choose supported fire pit properties.')
            x, y = at
            values = {**{k: v for k, v in values.items() if k in FIRE_FIELDS}, 'shape': shape, 'polygon': [[x-width/2, y-depth/2], [x+width/2, y-depth/2], [x+width/2, y+depth/2], [x-width/2, y+depth/2]]}
            allowed = {'shape', 'polygon'}
        else:
            allowed = {'shape', 'polygon'}
        allowed |= FIRE_FIELDS
    if name == 'fence':
        defaults = {'height': 6}
        allowed = {'polyline', 'height', 'style', 'type'}
    if path:
        preset = values.get('preset')
        if preset is not None and (not isinstance(preset, str) or preset not in PATH_PRESETS):
            raise ValueError('Choose Sidewalk, Paver path or Driveway.')
        defaults.update(width=3, corner='mitred', smooth=False, edging='none')
        defaults.update(PATH_PRESETS.get(preset, {}))
        allowed = {'kind', 'points', 'width', 'corner', 'radius', 'smooth', 'material', 'edging', 'preset', 'pavers', 'widths', 'width_blend'}
    if set(values) - allowed:
        raise ValueError('Choose supported drawing properties.')
    piece = {**defaults, **values}
    if path and 'pavers' in piece:
        if piece['pavers'] is None:
            piece.pop('pavers')
        else:
            piece['pavers'] = pavers(piece['pavers'])
    if 'material' in piece and piece['material'] not in MATERIALS:
        raise ValueError('Choose an existing kit material role.')
    validate(name, piece)
    key = 'at' if name == 'fire_pit' and piece['shape'] == 'round' else 'polyline' if name == 'fence' else 'points' if path else 'polygon'
    words = update(name, piece, {key: piece[key]}, lot, require_inside=require_inside)
    return piece, words.replace('Changed', 'Added', 1)


def validate(name, piece, *, legacy_height=False):
    if name == 'fireplaces':
        from services import twin_yard_fireplaces as fires
        from copy import deepcopy
        value = {k: deepcopy(v) for k, v in piece.items() if k in (*fires.FIELDS, 'id')}
        if error := fires.record_error(value):
            raise ValueError(error)
        return fires.outline(value)
    if name == 'mow_zones':
        if not isinstance(piece.get('name'), str) or not 1 <= len(piece['name'].strip()) <= 40:
            raise ValueError('Use a zone name of 1 to 40 characters.')
        if not isinstance(piece.get('polygon'), list):
            raise ValueError('Draw a mowing zone outline.')
        if piece.get('mower') is not None and not isinstance(piece['mower'], str):
            raise ValueError('Choose a mower on this site.')
        if piece.get('area') is not None and (not isinstance(piece['area'], str) or len(piece['area']) > 200):
            raise ValueError('Use an area key of up to 200 characters.')
    if name == 'yard_rooms':
        feature = piece.get('feature')
        if feature is not None and (not isinstance(feature, dict) or set(feature) not in ({'list', 'id'}, {'list', 'id', 'feature'})
                or feature['list'] not in ('pool', 'hardscape', 'beds', 'fire_pit')
                or not isinstance(feature['id'], str) or not feature['id']
                or 'feature' in feature and (feature['list'] != 'pool' or not isinstance(feature['feature'], str) or not feature['feature'])):
            raise ValueError('Choose a yard feature reference.')
        if not isinstance(piece.get('name'), str) or not 1 <= len(piece['name'].strip()) <= 40:
            raise ValueError('Use a room name of 1 to 40 characters.')
        area = piece.get('ha_area')
        if area is not None and (not isinstance(area, str) or len(area) > 255):
            raise ValueError('Choose a Home Assistant area.')
        if not isinstance(piece.get('polygon'), list):
            raise ValueError('Draw a yard room outline.')
    key = next((k for k in ('polygon', 'points', 'polyline') if k in piece), None)
    path = name == 'hardscape' and piece.get('kind') == 'path'
    if path and (key != 'points' or 'polygon' in piece or 'polyline' in piece):
        raise ValueError('Use a centre line for a path.')
    round_pit = name == 'fire_pit' and piece.get('shape', 'round') == 'round'
    if name == 'fire_pit':
        fire_properties(piece)
        if piece.get('shape', 'round') not in ('round', 'square', 'rect', 'outline'):
            raise ValueError('Choose a fire pit shape.')
        if (round_pit and key is not None or not round_pit and (key != 'polygon' or 'at' in piece or 'radius' in piece)):
            raise ValueError('Round pits use a centre and radius; other pits use an outline.')
    closed = not path and (name in ('beds', 'hardscape', 'pool', 'yard_rooms', 'mow_zones') or key == 'polygon')
    if round_pit:
        points = [piece.get('at')]
    else:
        points = piece.get(key) if key else None
    if (not isinstance(points, list) or not (1 if round_pit else 3 if closed else 2) <= len(points) <= 200
            or any(not isinstance(p, (list, tuple)) or len(p) != 2 or not all(terrain.number(v) for v in p) for p in points)):
        raise ValueError('Use finite lot points: 3 to 200 corners for polygons, 2 to 200 for lines.')
    if closed:
        error = terrain.pad_error({'polygon': points, 'height': 0})
        if error:
            raise ValueError(error)
    elif any(math.dist(a, b) < .01 for a, b in zip(points, points[1:])):
        raise ValueError('Keep line points at least 0.01 feet apart.')
    sizes = [max(p[i] for p in points) - min(p[i] for p in points) for i in (0, 1)]
    if max(sizes) > 2000 or closed and min(sizes) < .01:
        raise ValueError('Keep shapes between 0.01 and 2000 feet across.')
    if any(abs(v) > 10000 for p in points for v in p):
        raise ValueError('Keep lot coordinates within 10000 feet.')
    if path:
        if 'widths' in piece and (not isinstance(piece['widths'], list) or len(piece['widths']) != len(points)
                or any(w is not None and (not terrain.number(w) or not 1 <= w <= 30) for w in piece['widths'])):
            raise ValueError('Choose point widths from 1 to 30 feet.')
        if piece.get('width_blend', 'smooth') not in ('smooth', 'straight'):
            raise ValueError('Choose smooth or straight width changes.')
        for field, default, low, high in [('width', 3, 1, 30), ('radius', piece.get('width', 3), .1, 200)]:
            value = piece.get(field, default)
            if not terrain.number(value) or not low <= value <= high:
                raise ValueError(f'Choose {field} from {low} to {high} feet.')
        if piece.get('corner', 'mitred') not in ('mitred', 'rounded') or type(piece.get('smooth', False)) is not bool or piece.get('edging', 'none') not in ('none', 'curb'):
            raise ValueError('Choose mitred or rounded corners, a smooth curve, and none or curb edging.')
        if 'pavers' in piece:
            settings = pavers(piece['pavers'])
            if paver_estimate(piece, settings) > MAX_PAVERS:
                raise ValueError('Use larger pavers or a shorter path.')
    for field, default, low, high in [('rotation', 0, -360, 360),
            *([('depth', 5, 2, 12), ('coping', 1, 0, 3)] if name == 'pool' else []),
            *([('radius', 2, .1, 100)] if round_pit else []),
            *([('height', 6, .1 if legacy_height else 2, 50 if legacy_height else 10)] if name == 'fence' else [])]:
        value = piece.get(field, default)
        if not terrain.number(value) or not low <= value <= high:
            raise ValueError(f'Choose {field} from {low} to {high}.')
    if 'style' in piece and (not isinstance(piece['style'], str) or not 1 <= len(piece['style'].strip()) <= 80):
        raise ValueError('Use a fence style of 1 to 80 characters.')
    if name == 'fence' and 'type' in piece and piece['type'] not in ('plank', 'picket', 'metal', 'panel'):
        raise ValueError('Choose Wood plank, Picket, Metal picket or Panel.')
    if 'materials' in piece:
        material_slots(name, piece['materials'])
    if name == 'pool':
        _water_drive(piece)
        if 'features' in piece:
            pool_features(piece)
    return points


def update(name, piece, change, lot, *, require_inside=False, bed_notes=None):
    if name == 'fireplaces':
        from services import twin_yard_fireplaces as fires
        from copy import deepcopy
        if not change or set(change) - set(fires.FIELDS):
            raise ValueError(fires.SETTINGS)
        candidate = {k: deepcopy(v) for k, v in piece.items() if k in (*fires.FIELDS, 'id')}
        candidate.update(deepcopy(change))
        if 'materials' in change:
            candidate['materials'] = material_slots(name, change['materials'], piece.get('materials'))
        if error := fires.record_error(candidate):
            raise ValueError(error)
        if 'model' in change and candidate.get('model') and (error := porch_model_error(candidate['model'])):
            raise ValueError(error)
        if require_inside and lot and not _contained(lot, fires.outline(candidate)):
            raise ValueError('The yard shape must stay inside the lot.')
        for key in fires.FIELDS:
            piece.pop(key, None)
        piece.update(candidate)
        return 'Changed the outdoor fireplace.'
    if name not in KINDS:
        raise ValueError('Choose a yard shape.')
    geometry = next((k for k in ('polygon', 'points', 'polyline') if k in piece), None)
    allowed = {geometry, 'rotation'} if geometry else {'rotation'}
    allowed.add('elevation')
    if 'elevation' in change and not terrain.number(change['elevation']):
        raise ValueError('Choose a finite height above surface.')
    if name == 'yard_rooms':
        allowed |= {'name', 'ha_area'}
    if name == 'mow_zones':
        allowed |= {'name', 'mower', 'area'}
    if name in ('beds', 'hardscape', 'edges', 'pool'):
        allowed |= {'material'}
    if name == 'beds':
        allowed |= {'plants'}
    if name == 'hardscape' and piece.get('kind') == 'path':
        allowed |= {'width', 'corner', 'radius', 'smooth', 'edging', 'pavers', 'widths', 'width_blend'}
    if name == 'pool':
        allowed |= {'depth', 'coping', 'features', 'drive'}
    if name == 'fire_pit':
        allowed |= FIRE_FIELDS
        if piece.get('shape', 'round') == 'round':
            allowed |= {'at', 'radius'}
    if name == 'fence':
        allowed |= {'height', 'style', 'type'}
    if name in SLOTS:
        allowed |= {'materials'}
    if not change or set(change) - allowed:
        raise ValueError('Choose a supported property of this yard shape.')
    if (name == 'hardscape' and piece.get('kind') == 'path' and 'points' in change
            and 'widths' not in change and isinstance(piece.get('widths'), list)
            and isinstance(change['points'], list) and len(piece['widths']) != len(change['points'])):
        raise ValueError('Send point widths with the new points.')
    # Keep legacy read/composed references (e.g. "concrete") editable. New
    # material choices must name the kit's existing roles.
    if 'material' in change and change['material'] not in MATERIALS:
        raise ValueError('Choose an existing kit material role.')
    legacy_height = name == 'fence' and 'height' not in change
    # Switching fuel also clears a former gas-only bed colour, including when
    # the same operation rotates a drawn pit.
    if name == 'fire_pit' and change.get('fuel') == 'wood' and 'glass' not in change:
        piece.pop('glass', None)
    if 'rotation' in change and geometry and geometry not in change:
        candidate = {**piece, **change}
        if candidate.get('widths') is None:
            candidate.pop('widths', None)
        if candidate.get('pavers') is None:
            candidate.pop('pavers', None)
        validate(name, candidate, legacy_height=legacy_height)
        angle = change['rotation']
        if not terrain.number(angle) or not -360 <= angle <= 360:
            raise ValueError('Choose rotation from -360 to 360.')
        points = piece[geometry]
        origin = [sum(p[i] for p in points)/len(points) for i in (0, 1)]
        if geometry == 'polygon':
            areas = [terrain.cross([0, 0], p, points[(j+1) % len(points)]) for j, p in enumerate(points)]
            area = sum(areas)
            if abs(area) > 1e-9:
                origin = [sum((p[i]+points[(j+1) % len(points)][i])*areas[j] for j, p in enumerate(points))/(3*area) for i in (0, 1)]
        previous = piece.get('rotation', 0)
        a = math.radians(angle-(previous if terrain.number(previous) else 0))
        change[geometry] = [[round(origin[0]+(p[0]-origin[0])*math.cos(a)-(p[1]-origin[1])*math.sin(a), 9),
                             round(origin[1]+(p[0]-origin[0])*math.sin(a)+(p[1]-origin[1])*math.cos(a), 9)] for p in points]
        if name == 'pool' and piece.get('features') and 'features' not in change:
            from copy import deepcopy
            change['features'] = deepcopy(piece['features'])
            for feature in change['features']:
                feature['polygon'] = [[round(origin[0]+(p[0]-origin[0])*math.cos(a)-(p[1]-origin[1])*math.sin(a), 9),
                                       round(origin[1]+(p[0]-origin[0])*math.sin(a)+(p[1]-origin[1])*math.cos(a), 9)] for p in feature['polygon']]
        if name == 'beds' and isinstance(piece.get('plants'), dict) and 'plants' not in change:
            from copy import deepcopy
            plants = deepcopy(piece['plants'])
            delta_deg = angle - (previous if terrain.number(previous) else 0)
            if isinstance(plants.get('holes'), list):
                plants['holes'] = [[
                    round(origin[0]+(h[0]-origin[0])*math.cos(a)-(h[1]-origin[1])*math.sin(a), 9),
                    round(origin[1]+(h[0]-origin[0])*math.sin(a)+(h[1]-origin[1])*math.cos(a), 9),
                    h[2],
                ] for h in plants['holes']]
            if isinstance(plants.get('pins'), list):
                def _rot_pin(pin):
                    out = {
                        **pin,
                        'at': [
                            round(origin[0]+(pin['at'][0]-origin[0])*math.cos(a)-(pin['at'][1]-origin[1])*math.sin(a), 9),
                            round(origin[1]+(pin['at'][0]-origin[0])*math.sin(a)+(pin['at'][1]-origin[1])*math.cos(a), 9),
                        ],
                        'rotation': round((pin['rotation'] + delta_deg) % 360, 9),
                    }
                    if isinstance(pin.get('from'), list) and len(pin['from']) == 3:
                        f = pin['from']
                        out['from'] = [
                            round(origin[0]+(f[0]-origin[0])*math.cos(a)-(f[1]-origin[1])*math.sin(a), 9),
                            round(origin[1]+(f[0]-origin[0])*math.sin(a)+(f[1]-origin[1])*math.cos(a), 9),
                            f[2],
                        ]
                    return out
                plants['pins'] = [_rot_pin(pin) for pin in plants['pins']]
            change['plants'] = plants
    if name == 'beds' and 'plants' in change:
        cur_plants = piece.get('plants') if isinstance(piece.get('plants'), dict) else None
        new_plants = change['plants']
        if new_plants is None:
            if cur_plants is not None:
                raise ValueError("Use set_bed_plants to change a bed's mix, seed or fill.")
            change = {k: v for k, v in change.items() if k != 'plants'}
        else:
            if cur_plants is None or not isinstance(new_plants, dict):
                raise ValueError("Use set_bed_plants to change a bed's mix, seed or fill.")
            from copy import deepcopy
            from services import twin_plan
            candidate = {'plants': deepcopy(new_plants)}
            plant_notes = []
            twin_plan._bed_plants(candidate, plant_notes)
            if plant_notes or 'plants' not in candidate:
                raise ValueError(' '.join(plant_notes) or 'Choose valid bed plants.')
            validated = candidate['plants']
            if (validated.get('mix') != cur_plants.get('mix')
                    or validated.get('seed', 1) != cur_plants.get('seed', 1)
                    or validated.get('fill') != cur_plants.get('fill')):
                raise ValueError("Use set_bed_plants to change a bed's mix, seed or fill.")
            change = {**change, 'plants': validated}
    if 'materials' in change:
        change = {**change, 'materials': material_slots(name, change['materials'], piece.get('materials'))}
    if 'pavers' in change and change['pavers'] is not None:
        change = {**change, 'pavers': pavers(change['pavers'])}
    piece.update(change)
    if piece.get('widths', True) is None:
        piece.pop('widths', None)
    if 'pavers' in piece:
        if piece['pavers'] is None:
            piece.pop('pavers')
        else:
            piece['pavers'] = pavers(piece['pavers'])
    if not piece.get('materials', True):
        piece.pop('materials')
    if name in ('yard_rooms', 'mow_zones') and isinstance(piece.get('name'), str):
        piece['name'] = piece['name'].strip()
    if name == 'fire_pit' and piece.get('entity') is None:
        piece.pop('entity', None)
    points = validate(name, piece, legacy_height=legacy_height)
    dropped_note = ''
    if name == 'beds' and 'polygon' in change and isinstance(piece.get('plants'), dict):
        poly = piece['polygon']
        plants = piece['plants']
        dropped = 0
        if isinstance(plants.get('holes'), list):
            kept_holes = [h for h in plants['holes'] if terrain.inside(poly, [h[0], h[1]])]
            dropped += len(plants['holes']) - len(kept_holes)
            plants['holes'] = kept_holes
        if isinstance(plants.get('pins'), list):
            kept_pins = [pin for pin in plants['pins'] if terrain.inside(poly, pin['at'])]
            dropped += len(plants['pins']) - len(kept_pins)
            plants['pins'] = kept_pins
        if dropped:
            note = f'Dropped {dropped} removed or moved plants that were outside the new outline.'
            dropped_note = ' ' + note
            if bed_notes is not None:
                bed_notes.append(note)
    if name == 'pool' and 'features' in piece:
        piece['features'] = pool_features(piece)
    # Lots need not be rectangular. Check edges too, including a segment
    # crossing a concave boundary even when both endpoints are inside.
    outside = False
    if lot:
        from services.twin_terrain import inside, intersects
        outside = any(not inside(lot, p) for p in points)
        segments = list(zip(points, points[1:] + (points[:1] if geometry == 'polygon' else [])))
        for a, b in segments:
            for c, d in zip(lot, lot[1:] + lot[:1]):
                crosses = terrain.cross(a, b, c)*terrain.cross(a, b, d) < 0 and terrain.cross(c, d, a)*terrain.cross(c, d, b) < 0
                if crosses or intersects(a, b, c, d) and not all(inside(lot, p) for p in [a, b, [(a[i]+b[i])/2 for i in (0, 1)]]):
                    outside = True
        if name == 'fire_pit' and piece.get('shape', 'round') == 'round':
            radius = piece.get('radius', 2)
            outside |= any(not inside(lot, [points[0][0]+radius*math.cos(a*math.pi/32), points[0][1]+radius*math.sin(a*math.pi/32)]) for a in range(64))
        if name == 'hardscape' and piece.get('kind') == 'path':
            # Include the width, not only the centre-line endpoints, in the warning.
            widths = piece.get('widths', [None] * len(points))
            for p, width in zip(points, widths):
                radius = (piece.get('width', 3) if width is None else width)/2 + (.5 if piece.get('edging') == 'curb' else 0)
                outside |= any(not inside(lot, [p[0]+radius*math.cos(a*math.pi/8), p[1]+radius*math.sin(a*math.pi/8)]) for a in range(16))
    if outside and require_inside:
        raise ValueError('The yard shape must stay inside the lot.')
    return 'Changed the yard shape.' + (' Warning: this shape extends outside the lot.' if outside else '') + dropped_note


def validate_mower_link(piece, model):
    from services import twin_objects
    mower = piece.get('mower')
    if mower is not None and not any(p.get('id') == mower and twin_objects.kind(p) == 'mower'
                                     and p.get('state') != 'ghost' for p in twin_objects.placed_objects(model)):
        raise ValueError('Choose a mower on this site.')
