"""Placed-object properties. The JSON schema is also supplied to the editor.

Site lists and building.items retain their identities and host coordinates.
Defaults are read-only: an old planting's height/seed/scale is never rewritten.
New lot-structure kinds can add their properties in the same schema.
"""
from copy import deepcopy
import json
import math
from pathlib import Path
import re

from services import twin_model_parts

SCHEMA = json.loads((Path(__file__).resolve().parents[1] / 'static/twin/object_schema.json').read_text(encoding='utf-8'))
BUILTIN_MODELS = {'builtin-mower': 'mower', 'builtin-mower-dock': 'mower_dock'}
BUILTIN_MODELS.update({'builtin-robot-vacuum': 'robot_vacuum', 'builtin-robot-mop': 'robot_mop',
                       'builtin-cleaner-dock': 'cleaner_dock'})
CLEANER_KINDS = ('robot_vacuum', 'robot_mop')


def validate_builtin(piece, collection=None):
    asset = piece.get('asset')
    if isinstance(asset, str) and asset in BUILTIN_MODELS and (kind(piece, collection) != BUILTIN_MODELS[asset] or collection == 'planting'):
        raise ValueError('Choose the matching robot or dock model.')


def kind(piece, collection=None):
    return piece.get('object_kind', 'plant' if collection == 'planting' or piece.get('kind') in ('tree', 'shrub') else 'furniture')


def fields(piece, collection=None):
    name = kind(piece, collection)
    return {**SCHEMA['common'], **SCHEMA['kinds'].get(name if isinstance(name, str) else '', {}),
            **(SCHEMA['kinds']['plant'] if collection == 'planting' else {}),
            **({'species': {'type': 'species', 'label': 'Plant species', 'default': None}}
               if name == 'plant' or collection == 'planting' else {})}


def defaults(piece, collection=None):
    return {**{k: deepcopy(v['default']) for k, v in fields(piece, collection).items()}, **deepcopy(piece)}


def validate_model_materials_shape(value):
    """Safe to load even with stale references; never resolve parts or IDs here."""
    if not isinstance(value, dict):
        raise ValueError('Part materials must be a map of part to material.')
    for key, entry in value.items():
        if (not isinstance(entry, dict) or 'material' not in entry
                or set(entry) - {'material', 'texture', 'tiles'}
                or not isinstance(entry['material'], str)
                or 'texture' in entry and entry['texture'] not in ('real', 'model')):
            raise ValueError(f'Part {key} needs a material string and may set texture (real or model) and tiles.')


LOOK_FIELDS = tuple(twin_model_parts.LOOK_DEFAULTS)


def validate_copy_look_fields(piece):
    if 'texture_density' in piece:
        twin_model_parts.validate_texture_density(piece['texture_density'])
    if 'keep_materials' in piece:
        twin_model_parts.validate_keep_materials(piece['keep_materials'], per_copy=True)
    if 'normal_maps' in piece:
        twin_model_parts.validate_normal_maps(piece['normal_maps'], per_copy=True)


def validate_plan_model_materials(plan):
    """Refuse malformed overrides before a whole-plan save or normalization."""
    # Include porch detail, fireplace and composed planting records.
    def visit(value):
        if isinstance(value, list):
            for child in value:
                visit(child)
        if isinstance(value, dict):
            validate_copy_look_fields(value)
            for key, child in value.items():
                if key not in ('materials', 'model_materials'):
                    visit(child)

    visit(plan)
    owners = []
    buildings = plan.get('buildings', [])
    for building in buildings if isinstance(buildings, list) else []:
        if isinstance(building, dict):
            for name in ('items', 'openings', 'anchors'):
                pieces = building.get(name, [])
                if isinstance(pieces, list):
                    owners.extend(pieces)
    site = plan.get('site', {})
    if isinstance(site, dict):
        for name in ('planting', 'furniture'):
            if isinstance(site.get(name), list):
                owners.extend(site[name])
    for piece in owners:
        if isinstance(piece, dict) and 'model_materials' in piece:
            validate_model_materials_shape(piece['model_materials'])


def validate(field, value, spec):
    if field == 'texture_density':
        return twin_model_parts.validate_texture_density(value)
    if field == 'keep_materials':
        return twin_model_parts.validate_keep_materials(value, per_copy=True)
    if field == 'normal_maps':
        return twin_model_parts.validate_normal_maps(value, per_copy=True)
    number = lambda v: type(v) in (int, float) and math.isfinite(v)
    if value is None and spec.get('nullable'):
        return None
    t = spec['type']
    valid = False
    if t in ('unit_widths', 'unit_types', 'transom'):
        # Shape and cross-field constraints use the complete candidate below.
        valid = isinstance(value, dict if t == 'transom' else list)
    elif t == 'text':
        valid = isinstance(value, str) and len(value) <= spec['max']
    elif t == 'number':
        valid = (number(value) and spec['min'] <= value <= spec['max']
                 and (not spec.get('positive') or value > 0)
                 and (not spec.get('integer') or value == int(value)))
    elif t == 'angle':
        valid = number(value)
    elif t == 'axes':
        valid = isinstance(value, list) and len(value) == 3 and all(number(v) and spec['min'] <= v <= spec['max'] for v in value)
    elif t == 'color':
        valid = value is None or isinstance(value, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', value)
    elif t == 'boolean':
        valid = type(value) is bool
    elif t == 'visibility':
        valid = isinstance(value, list) and len(value) == len(set(str(v) for v in value)) and all(v in ('viewer', 'editor') for v in value)
    elif t == 'light':
        valid = value is None or isinstance(value, str) and re.fullmatch(r'light\.[a-z0-9_]+', value)
    elif t == 'lawn_mower':
        valid = value is None or isinstance(value, str) and re.fullmatch(r'lawn_mower\.[a-z0-9_]+', value)
    elif t == 'vacuum':
        valid = value is None or isinstance(value, str) and re.fullmatch(r'vacuum\.[a-z0-9_]+', value)
    elif t == 'object_ref':
        valid = value is None or isinstance(value, str) and bool(value.strip())
    elif t == 'map_anchor':
        valid = value is None or (isinstance(value, dict) and set(value) == {'x', 'y'}
            and number(value['x']) and number(value['y']))
    elif t == 'gps_anchor':
        valid = value is None or (isinstance(value, dict) and set(value) == {'lat', 'lon'}
            and number(value['lat']) and -90 <= value['lat'] <= 90
            and number(value['lon']) and -180 <= value['lon'] <= 180)
    elif t == 'ha_entity':
        if value == '':
            value = None
        valid = value is None or (isinstance(value, str)
            and re.fullmatch(r'(cover|binary_sensor)\.[a-z0-9_]+', value)
            and value.split('.')[0] in spec['domains'])
    elif t == 'choice':
        valid = value in spec['choices']
    elif t == 'object':
        valid = isinstance(value, dict)
        if field == 'model_materials':
            validate_model_materials_shape(value)
    elif t == 'model':
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError('Choose a library model.')
        from services import twin_model_records
        try:
            twin_model_records.get(value)
            valid = True
        except KeyError:
            valid = False
    elif t == 'species':
        if value is None:
            return None
        from services import twin_plants
        try:
            twin_plants.get(value)
            valid = True
        except (KeyError, ValueError):
            valid = False
    if not valid:
        # Words a person can act on, matching the card ops' own size refusal.
        if field == 'scale' and 'min' in spec:
            raise ValueError(f"Choose a size from {round(spec['min'] * 100)}% to {round(spec['max'] * 100)}%.")
        name = spec.get('label', field.replace('_', ' ')).lower()
        raise ValueError(f"Choose a {name} from {spec['min']} to {spec['max']}." if 'min' in spec else f'Choose a valid {name}.')
    return int(value) if t == 'number' and spec.get('integer') else deepcopy(value)


def opening_panels(piece, value):
    if piece.get('kind') == 'door' and (type(value) is not int or not 1 <= value <= 4):
        raise ValueError('A door has 1 to 4 leaves.')
    if type(value) is not int or not 1 <= value <= 100000:
        raise ValueError('panels must be a positive integer.')
    return value


def update(piece, changes, collection=None, *, opening=False, new_copy=False, site=None, plan=None):
    if not isinstance(changes, dict) or not changes:
        raise ValueError('Choose object properties to change.')
    candidate = deepcopy(piece)
    if opening and 'kind' in changes:
        from services.twin_edit import _OPENING_KINDS
        if changes['kind'] not in _OPENING_KINDS:
            raise ValueError('Invalid kind.')
        candidate['kind'] = changes['kind']
        # Validate the resulting door, including a count repaired in this same
        # edit, independently of property order. Old saved doors still load.
        opening_panels(candidate, changes.get('panels', candidate.get('panels', 1)))
        if candidate['kind'] != 'window':
            for field in ('shutters', 'window_type', 'grille', 'grille_rows', 'grille_cols', 'unit_widths', 'unit_types', 'transom'):
                candidate.pop(field, None)
    if 'object_kind' in changes:
        if not isinstance(changes['object_kind'], str) or changes['object_kind'] not in SCHEMA['kinds']:
            raise ValueError('Choose an object kind.')
        candidate['object_kind'] = changes['object_kind']
    if not opening and kind(candidate, collection) in CLEANER_KINDS:
        candidate.pop('skip_rooms', None)
    schema = SCHEMA['opening'] if opening else fields(candidate, collection)
    for field, value in changes.items():
        if opening and field in ('width', 'head', 'sill', 'at'):
            from services.twin_edit import _number
            candidate[field] = _number(value, field, positive=field in ('width', 'head'),
                                       minimum=0 if field in ('sill', 'at') else None)
            continue
        if not opening and kind(candidate, collection) in CLEANER_KINDS and field == 'skip_rooms':
            continue
        if opening and field == 'kind':
            continue
        if opening and field == 'panels':
            candidate[field] = opening_panels(candidate, value)
            continue
        if field == 'object_kind' and not opening:
            continue
        if field == 'asset' and not opening and kind(candidate, collection) in BUILTIN_MODELS.values():
            if not isinstance(value, str):
                raise ValueError('Choose a library model.')
            if value not in BUILTIN_MODELS:
                validate('model', value, {'type': 'model'})
            candidate['asset'] = value
            continue
        if field not in schema:
            raise ValueError(f'Unknown property: {field}.')
        if opening and (spec_kind := schema[field].get('kind')):
            if candidate.get('kind') != spec_kind:
                raise ValueError(f"{schema[field]['label']} belongs to a {'garage door' if spec_kind == 'garage' else spec_kind}.")
        if field in ('pitch', 'roll') and candidate.get('host') and value != 0:
            raise ValueError('Pitch and roll belong to free objects.')
        candidate[field] = validate(field, value, schema[field])
        if schema[field]['type'] == 'object_ref' and value is not None:
            if not any(p.get('id') == value and kind(p) in ref_kinds(schema[field])
                       and p.get('state') != 'ghost'
                       for p in placed_objects(plan if plan is not None else {'site': site or {}})):
                raise ValueError(ref_error(schema[field]))
        if field in ('mirror_x', 'mirror_y') and not value:
            candidate.pop(field, None)
        if field == 'rotation':
            candidate[field] %= 360
    if opening and candidate.get('kind') == 'door' and 'door_style' in changes:
        candidate.pop('glass', None)
    if opening:
        from services.twin_window_packages import reconcile
        reconcile(candidate, piece, changes)
    if 'species' in changes and candidate.get('species') is not None:
        from services import twin_plants
        candidate['preset'] = twin_plants.get(candidate['species'])['base']
    validate_builtin(candidate, collection)
    if opening and isinstance(candidate.get('model'), str):
        from services import twin_imports, twin_model_records
        asset_id = twin_model_records.canonical_asset_id(candidate['model'])
        if asset_id.startswith('import-'):
            expected = 'window' if candidate['kind'] == 'window' else 'door'
            if twin_imports.get(asset_id)['kind'] != expected:
                raise ValueError(f'Choose a {expected} model.')
    if 'model_materials' in candidate and ('model_materials' in changes or 'model' in changes or 'asset' in changes):
        identity = 'model' if opening else 'asset'
        candidate['model_materials'] = model_materials(candidate, opening=opening,
            previous=piece.get('model_materials'), model_changed=new_copy or candidate.get(identity) != piece.get(identity),
            allow_archived=new_copy)
    piece.clear()
    piece.update(candidate)


def _rows(owner, name):
    value = owner.get(name) if isinstance(owner, dict) else None
    return [p for p in value if isinstance(p, dict)] if isinstance(value, list) else []


def placed_objects(plan):
    """The same object owners as the library and editor, including hosted items."""
    for building in _rows(plan, 'buildings'):
        for name in ('items', 'anchors'):
            yield from (p for p in _rows(building, name) if not p.get('device'))
    site = (plan or {}).get('site')
    for name in ('planting', 'furniture'):
        yield from _rows(site, name)


def clear_deleted_docks(before, after):
    removed_robots = {p.get('id') for p in placed_objects(before) if kind(p) in CLEANER_KINDS} - {
        p.get('id') for p in placed_objects(after) if kind(p) in CLEANER_KINDS}
    for piece in placed_objects(after):
        if kind(piece) == 'cleaner_dock' and piece.get('robot') in removed_robots:
            piece['robot'] = None
    removed_mowers = {p.get('id') for p in placed_objects(before) if kind(p) == 'mower'} - {
        p.get('id') for p in placed_objects(after) if kind(p) == 'mower'}
    for zone in _rows(after.get('site'), 'mow_zones'):
        if zone.get('mower') in removed_mowers:
            zone.update(mower=None, area=None)
    removed = {p.get('id') for p in placed_objects(before) if kind(p) == 'mower_dock'} - {
        p.get('id') for p in placed_objects(after) if kind(p) == 'mower_dock'}
    for piece in placed_objects(after):
        if kind(piece) == 'mower' and piece.get('dock') in removed:
            piece['dock'] = None
    removed = {p.get('id') for p in placed_objects(before) if kind(p) == 'cleaner_dock'} - {
        p.get('id') for p in placed_objects(after) if kind(p) == 'cleaner_dock'}
    for piece in placed_objects(after):
        if kind(piece) in CLEANER_KINDS and piece.get('dock') in removed:
            piece['dock'] = None


def drop_legacy_cleaner_fields(plan):
    """Migrate old robot calibration once, including historical round loads."""
    docks = {p['id']: p for p in placed_objects(plan) if kind(p) == 'cleaner_dock' and p.get('id')}
    for piece in placed_objects(plan):
        if kind(piece) in CLEANER_KINDS:
            piece.pop('skip_rooms', None)
            dock = docks.get(piece['dock']) if piece.get('dock') else None
            if dock is not None:
                if not dock.get('robot') and piece.get('state') != 'ghost':
                    dock['robot'] = piece.get('id')
                if (piece.get('state') != 'ghost' and not dock.get('map_anchor')
                        and any(piece.get(key) is not None for key in CLEANER_MAP_FIELDS)):
                    dock.update({key: piece[key] for key in CLEANER_MAP_FIELDS if piece.get(key) is not None})
            for key in CLEANER_MAP_FIELDS:
                piece.pop(key, None)
    return plan


CLEANER_MAP_FIELDS = ('map_anchor', 'map_rotation_deg', 'map_mirror')


def ref_kinds(spec):
    return spec['kind'] if isinstance(spec['kind'], list) else [spec['kind']]


def ref_error(spec):
    return 'Choose a ' + ' or '.join(k.replace('_', ' ') for k in ref_kinds(spec)) + ' on this site.'


def validate_plan_mowers(plan):
    """Whole-plan saves obey mower and cleaner rules before normalization."""
    from services import twin_site_shapes
    drop_legacy_cleaner_fields(plan)
    for zone in _rows(plan.get('site'), 'mow_zones'):
        twin_site_shapes.validate('mow_zones', zone)
        twin_site_shapes.validate_mower_link(zone, plan)
    for piece in placed_objects(plan):
        validate_builtin(piece)
        if kind(piece) not in ('mower', 'cleaner_dock', *CLEANER_KINDS):
            continue
        for field, spec in SCHEMA['kinds'][kind(piece)].items():
            if field in piece:
                value = validate(field, piece[field], spec)
                if spec['type'] == 'object_ref' and value is not None:
                    if not any(p.get('id') == value and kind(p) in ref_kinds(spec)
                               and p.get('state') != 'ghost'
                               for p in placed_objects(plan)):
                        raise ValueError(ref_error(spec))


def cleaner_rooms(plan, robot):
    """Rooms on the dock's building/level, or the robot's when unlinked.

    Surface hosts determine level for hosted objects; free items retain a
    level. Site furniture has no indoor level and serves no rooms.
    """
    anchor = next((p for p in placed_objects(plan) if p.get('id') == robot.get('dock')
                   and kind(p) == 'cleaner_dock' and p.get('state') != 'ghost'), robot)
    for building in plan.get('buildings', []):
        if not any(p is anchor for name in ('items', 'anchors') for p in building.get(name, [])):
            continue
        host = anchor.get('host') or {}
        level = anchor.get('level')
        for collection, key in [('rooms', 'floor'), ('rooms', 'ceiling'), ('walls', 'wall'), ('roofs', 'roof')]:
            if key in host:
                surface = next((s for s in building.get(collection, []) if s.get('id') == host[key]), {})
                level = surface.get('level')
                break
        if level is None:
            return []
        return [dict(building=building['id'], room=r['id'], name=r.get('name', ''), area_id=r.get('ha_area'))
                for r in building.get('rooms', []) if r.get('level') == level and r.get('state') != 'ghost']
    return []


def model_materials(piece, *, opening=False, previous=None, model_changed=False, allow_archived=False):
    from services import twin_model_records
    asset_id = piece.get('model') if opening else piece.get('asset')
    try:
        parts = twin_model_records.get(asset_id)['parts'] if asset_id and asset_id not in BUILTIN_MODELS else []
    except KeyError as exc:
        raise ValueError('Choose a library model before setting its part materials.') from exc
    value = piece['model_materials']
    validate_model_materials_shape(value)
    if model_changed:
        keys = {part['key'] for part in parts}
        value = {key: entry for key, entry in value.items() if key in keys}
    return twin_model_records.validate_materials(value, parts, per_copy=True, previous=previous,
                                                allow_archived=allow_archived)


def error(piece, collection=None):
    try:
        validate_builtin(piece, collection)
        if not isinstance(kind(piece, collection), str) or kind(piece, collection) not in SCHEMA['kinds']:
            return 'invalid object kind'
        schema = fields(piece, collection)
        for field, spec in schema.items():
            if field in piece:
                validate(field, piece[field], spec)
    except ValueError as exc:
        return str(exc)
    return None


def placements(model, asset_id):
    from services.twin_model_records import canonical_asset_id
    asset_id = canonical_asset_id(asset_id)
    found = []
    for building in (model or {}).get('buildings', []):
        for name in ('items', 'openings'):
            for piece in building.get(name, []):
                if canonical_asset_id(piece.get('asset')) == asset_id or canonical_asset_id(piece.get('model')) == asset_id:
                    found.append(f"{building.get('name', building['id'])}: {piece.get('name') or piece['id']}")
    for name in ('planting', 'furniture'):
        for i, piece in enumerate((model or {}).get('site', {}).get(name, [])):
            if canonical_asset_id(piece.get('asset')) == asset_id:
                found.append(f"Yard: {piece.get('name') or piece.get('id', str(i + 1))}")
    for entity, rows in (model or {}).get('light_fixtures', {}).items():
        for row in rows:
            if row.get('shape') == 'model' and canonical_asset_id(row.get('model')) == asset_id:
                found.append(f"Light fixture: {entity}")
    return found
