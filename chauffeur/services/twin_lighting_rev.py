"""Conservative, content-based lighting identity for saved house rounds."""
import hashlib
import marshal


# Scope presentation metadata to authored records. A material map can have a
# role named 'name'; unknown extensions retain even their display-looking keys.
_PIECES = frozenset(('levels', 'joints', 'walls', 'rooms', 'openings', 'roofs',
                     'dormers', 'extensions', 'stairs', 'anchors', 'items',
                     'devices', 'porches_detail', 'solar_zones', 'lights',
                     'fixtures', 'porches', 'sections', 'terraces', 'beds',
                     'planting', 'furniture', 'hardscape', 'edges', 'yard_rooms'))
_SINGLE = frozenset(('roof', 'porch', 'pool', 'fire_pit', 'fence'))
# twin_generator.js builds groups using ids and structural fields, never these
# display strings. geometry_key.js also removes name/label/notes; reach.js reads
# positions, dimensions and physical materials, not display text.
_DISPLAY = frozenset(('name', 'label', 'notes'))
# hidden/locked are deliberately NOT excluded. Editor hide/lock lives in
# localStorage (editor/visibility.js) and never reaches a round, so excluding
# them guards nothing today; a future model flag of that name could remove
# geometry, and then a silent exclusion would say "up to date" wrongly.
# Do NOT drop ha_display either: hiding a HA light can change the live lights.
# src is drafting/person provenance. flatten() uses src.person to mirror roof
# choices for legacy cards; active sections supply geometry, and atlas authored
# identity explicitly excludes those mirrored choices. Neither generator nor
# reach reads src. A rename also marks its record person-owned via twin_edit.
_NEUTRAL = _DISPLAY | {'src'}
_LOOK_SETTINGS = frozenset(('texture_density', 'keep_materials', 'normal_maps'))
_CHILDREN = _PIECES | _SINGLE
_CONTEXTS = {
    'model': {'buildings': 'building', 'site': 'site'},
    **{kind: {**dict.fromkeys(_CHILDREN, 'piece'), 'columns': 'column'} for kind in ('building', 'site', 'piece')},
}


def _canonical(value, context='unknown'):
    # Normalization may write 37.0 where a reader wrote 37. Keep integral
    # values equal without rounding coordinates or losing large integer bits.
    if type(value) is list:
        return [int(v) if type(v) is float and v.is_integer() else
                _canonical(v, context) if type(v) in (dict, list) else v for v in value]
    if type(value) is not dict:
        return value
    neutral = _NEUTRAL if context in ('piece', 'building') else ('id',) if context == 'column' else ('camera_views',) if context == 'model' else ()
    children = _CONTEXTS.get(context, {})
    if context in ('building', 'piece', 'site'):
        children = {**children, 'doors': 'look_host', 'fireplaces': 'look_host'}
    if context == 'model':
        children = {**children, 'light_fixtures': 'fixture_groups'}
    if context == 'site':
        children['compose_overrides'] = 'compose_overrides'
    elif context == 'compose_overrides':
        children = {'properties': 'compose_properties'}
    if context in ('piece', 'look_host'):
        neutral = set(neutral) | _LOOK_SETTINGS
    result = {}
    for key, item in sorted(value.items()):
        # camera_views is consumed by camera preview/facing UI only. Fixture
        # facing/emitters remain relevant and are NOT removed here.
        if key in neutral or context == 'site' and key == 'mow_zones':
            continue
        if type(item) in (dict, list):
            if context == 'compose_properties' and item and type(item) is dict and item.keys() <= _LOOK_SETTINGS:
                continue
            child_context = 'look_host' if context in ('compose_properties', 'fixture_groups') else children.get(key, 'unknown')
            item = _canonical(item, child_context)
            if context == 'compose_overrides' and key == 'properties' and not item and value[key]:
                continue
        elif type(item) is float and item.is_integer():
            item = int(item)
        result[key] = item
    return result


def lighting_fingerprint(model) -> str:
    """Hash all content except proven presentation metadata; never mutate it.

    Fixed marshal v2 encodes the sorted JSON tree without reference memoization
    (shared and copied subtrees hash equally), avoiding the cost of formatting
    thousands of floats as JSON on every save.
    Reference sheets/underlays live in store registrations, not in the model;
    moving those overlays needs no model deny-list entry. Registration edits
    that actually move house geometry still change this fingerprint.
    """
    canonical = _canonical(model, 'model')
    referenced = sorted({piece['species'] for piece in (model.get('site') or {}).get('planting', [])
                         if isinstance(piece, dict) and isinstance(piece.get('species'), str)})
    revisions = {}
    if referenced:
        from services import twin_plants
        for plant_id in referenced:
            try:
                revisions[plant_id] = twin_plants.get(plant_id)['revision']
            except (KeyError, ValueError):
                revisions[plant_id] = None
    # Preserve existing fingerprints for houses without household species.
    content = [canonical, revisions] if referenced else canonical
    mix_ids = sorted({plants['mix'] for bed in ((model.get('site') or {}).get('beds') or [])
                      if isinstance(bed, dict) and isinstance((plants := bed.get('plants')), dict)
                      and isinstance(plants.get('mix'), str)})
    if mix_ids:
        from services import twin_plant_mixes, twin_plants
        mix_revisions = {}
        mix_species = set()
        for mix_id in mix_ids:
            try:
                record = twin_plant_mixes.get(mix_id)
                if not isinstance(record, dict):
                    mix_revisions[mix_id] = None
                    continue
                mix_revisions[mix_id] = record['revision']
                rows = record.get('rows')
                if isinstance(rows, list):
                    mix_species.update(row['plant']['species'] for row in rows
                                       if isinstance(row, dict) and isinstance(row.get('plant'), dict)
                                       and isinstance(row['plant'].get('species'), str))
            except (KeyError, ValueError):
                mix_revisions[mix_id] = None
        species_revisions = {}
        for plant_id in sorted(mix_species):
            try:
                species_revisions[plant_id] = twin_plants.get(plant_id)['revision']
            except (KeyError, ValueError):
                species_revisions[plant_id] = None
        content = [content, {'plant_mixes': mix_revisions, 'mix_species': species_revisions}]
    content = marshal.dumps(content, 2)
    return hashlib.sha256(b'twin-lighting-1\0' + content).hexdigest()[:32]
