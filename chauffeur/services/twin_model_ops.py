"""Atomic edits to the connected house model's walls, joints and rooms."""

from copy import deepcopy
import math

from services import twin_model, twin_model_graph as graph
from services import twin_model_hosts as hosts, twin_model_roofs as roofs
from services.twin_model_supports import carry_fields, edge_pairs, normalize_host, normalize_support, is_supported
from services import twin_porch_posts, twin_porch_stairs, twin_porch_sides, twin_porch_doors, twin_porch_fireplaces
from services import twin_house_pieces
from services import twin_room_fireplaces, twin_runs
from services.twin_terrain import intersects


_EPS = 1e-9
_CROSS = 'That would cross another wall.'
_SHORT = 'A wall must be at least 1 ft long.'
_NARROW = 'That would leave the door narrower than its wall.'
_BED_OPS = ('set_bed_plants', 'shuffle_bed_plants', 'make_bed_plants_editable', 'make_bed_plant_editable', 'remove_bed_plant', 'move_bed_plant')
_SITE_OPS = (*_BED_OPS, 'move_site_item', 'delete_site_item', 'add_site_item', 'add_site_shape', 'update_site_shape')


class Refused(ValueError):
    """An edit that cannot preserve the model's invariants."""


class BatchRefused(Refused):
    """A refused member, with its zero-based position in the submitted batch."""

    def __init__(self, member, operation, reason):
        self.member, self.reason = member, str(reason)
        label = (operation.get('piece') or operation.get('id') or operation.get('joint')
                 or operation.get('op')) if isinstance(operation, dict) else 'operation'
        super().__init__(f'Batch member {member + 1} ({label}) refused: {self.reason}')


def _batch_preflight(model, members):
    """Only existence is checked here; validators run on the composed state."""
    buildings = {b['id']: b for b in model['buildings']}
    ids = {bid: {bid} | {p['id'] for rows in b.values() if isinstance(rows, list)
                          for p in rows if isinstance(p, dict) and 'id' in p}
           for bid, b in buildings.items()}
    legacy_ids = None
    added_posts = set()
    post_details = {}
    porch_conversions = set()

    def present(pid, scope=None):
        nonlocal legacy_ids
        if not isinstance(pid, str):
            raise Refused('Choose a piece id.')
        if any(pid in values for bid, values in ids.items() if scope is None or scope == bid):
            return True
        from services.twin_site_shapes import pieces as site_pieces
        if scope is None and any(p.get('id')==pid for name in ('terraces','hardscape','fence','pool','fire_pit','fireplaces','furniture')
                                 for p in site_pieces(model.get('site',{}).get(name))):
            return True
        # Flat-only roofs/porches retain the same hand path as single Delete.
        if legacy_ids is None:
            from services.twin_model_bridge import flatten
            from services.twin_edit import _entries
            flat = flatten(model)
            legacy_ids = {b['id']: {b['id']} | {p['id'] for _, p, owner, _ in
                          _entries(flat)
                          if owner['id'] == b['id'] and 'id' in p} for b in flat['buildings']}
        return any(pid in values for bid, values in legacy_ids.items() if scope is None or scope == bid)

    def fixture_targets(value):
        if not isinstance(value, dict):
            return
        scope = value.get('building')
        if scope is not None and (not isinstance(scope, str) or scope not in buildings):
            raise Refused('Choose an existing fixture building and level.')
        if value.get('level') is not None and not present(value['level'], scope):
            raise Refused('Choose an existing fixture building and level.')
        anchors = value.get('anchors') if isinstance(value.get('anchors'), list) else []
        attachments = [a.get('host') for a in anchors if isinstance(a, dict)]
        if isinstance(value.get('snap'), dict):
            attachments.append(value['snap'].get('host'))
        site_lists = {'terrace': 'terraces', 'retaining_wall': 'terraces', 'hardscape': 'hardscape', 'fence': 'fence'}
        for host in attachments:
            if not isinstance(host, dict):
                continue  # The member's own validator reports malformed data.
            kind, pid, owner = host.get('kind'), host.get('id'), host.get('building')
            if not isinstance(kind, str):
                continue  # An unhashable kind is malformed; the member's validator refuses it (400, as a single op).
            if kind in site_lists:
                rows = model['site'].get(site_lists[kind], [])
                rows = rows if isinstance(rows, list) else [rows] if isinstance(rows, dict) else []
                found = any(p.get('id') == pid for p in rows)
            elif kind in ('pool', 'spa', 'ledge', 'steps'):
                pool = model['site'].get('pool') or {}
                found = pid == pool.get('id', 'pool:0') if kind == 'pool' else any(p.get('id') == pid for p in pool.get('features', []))
            else:
                if kind == 'floor' and isinstance(pid, str):
                    pid = pid.removeprefix('floor:')
                if kind == 'building' and pid == 'structure':
                    pid = owner
                found = present(pid, owner)
            if not found:
                raise Refused(f'That attachment host is missing: {pid}.')

    for index, member in enumerate(members):
        try:
            if not isinstance(member, dict) or member.get('op') == 'batch':
                raise Refused('Choose a single operation; batches cannot be nested.')
            kind, scope = member.get('op'), member.get('building')
            if not isinstance(kind, str):
                raise Refused('Choose an operation.')
            if scope is not None and (not isinstance(scope, str) or scope not in buildings):
                raise Refused('That building is missing.')
            if kind in ('pin_mower_gps', 'clear_mower_gps', 'pin_cleaner_map', 'clear_cleaner_map'):
                from services import twin_objects
                if not any(p.get('id') == member.get('id') for p in twin_objects.placed_objects(model)):
                    raise Refused('Choose an existing robot vacuum or mop.' if 'cleaner' in kind else 'Choose an existing mower object.')
                continue
            if kind in twin_porch_sides.OPS:
                if (scope, member.get('porch')) not in porch_conversions:
                    twin_porch_sides.validate_target(model, member)
                continue
            if kind in twin_runs.OPS:
                twin_runs.validate_target(model, {**member, 'op': 'add_run'})
                target = buildings[scope]
                if kind in ('add_run', 'delete_run'):
                    detail = post_details.setdefault((scope, 'runs'), deepcopy(target))
                if kind == 'add_run':
                    count = twin_runs.preset_count(member.get('preset'))
                    ref = member.get('id') if member.get('id') is not None else twin_runs.next_id(detail)
                    for n in range(count):
                        if n: ref = twin_runs.next_id(detail)
                        if isinstance(ref, str):
                            detail.setdefault('runs', []).append({'id': ref})
                            added_posts.add((scope, 'runs', ref))
                elif (not isinstance(member.get('run'), str)
                      or (scope, 'runs', member['run']) not in added_posts):
                    twin_runs.validate_target(model, member)
                if kind == 'delete_run':
                    detail['runs'] = [f for f in detail.get('runs', []) if f.get('id') != member.get('run')]
                    added_posts.discard((scope, 'runs', member.get('run')))
                continue
            if kind in twin_room_fireplaces.OPS:
                twin_room_fireplaces.validate_target(model, {**member, 'op': 'add_fireplace'})
                target = buildings[scope]
                if kind in ('add_fireplace', 'delete_fireplace'):
                    detail = post_details.setdefault((scope, 'room_fireplaces'), deepcopy(target))
                if kind == 'add_fireplace':
                    ref = member.get('id') if member.get('id') is not None else twin_room_fireplaces.next_id(detail)
                    if isinstance(ref, str):
                        detail.setdefault('fireplaces', []).append({'id': ref})
                        added_posts.add((scope, 'room_fireplaces', ref))
                elif (not isinstance(member.get('fireplace'), str)
                      or (scope, 'room_fireplaces', member['fireplace']) not in added_posts):
                    twin_room_fireplaces.validate_target(model, member)
                if kind == 'delete_fireplace':
                    detail['fireplaces'] = [f for f in detail.get('fireplaces', []) if f.get('id') != member.get('fireplace')]
                    added_posts.discard((scope, 'room_fireplaces', member.get('fireplace')))
                continue
            if kind in (*twin_porch_posts.OPS, *twin_porch_doors.OPS, *twin_porch_fireplaces.OPS, *twin_porch_stairs.OPS):
                fireplace = kind in twin_porch_fireplaces.OPS
                door = kind in twin_porch_doors.OPS
                stair = kind in twin_porch_stairs.OPS or door or fireplace
                module = twin_porch_fireplaces if fireplace else twin_porch_doors if door else twin_porch_stairs if stair else twin_porch_posts
                field, collection = ('fireplace', 'fireplaces') if fireplace else ('door', 'doors') if door else ('stair', 'stairs') if stair else ('post', 'columns')
                add = module.OPS[0]
                key = (scope, member.get('porch'), member.get(field))
                created = isinstance(member.get(field), str) and isinstance(member.get('porch'), str) and key in added_posts
                if not isinstance(member.get('porch'), str) or (scope, member.get('porch')) not in porch_conversions:
                    module.validate_target(model, {**member, 'op':add} if created else member)
                if kind == add:
                    porch_key = (scope, member.get('porch'), collection)
                    if porch_key not in post_details:
                        detail = next((p for p in buildings[scope].get('porches_detail', []) if p['id'] == member.get('porch')), None)
                        post_details[porch_key] = deepcopy(detail) if detail is not None else dict(id=member.get('porch'),columns=[])
                        if stair:
                            (module.mint_fireplaces if fireplace else module.mint_doors if door else module.mint_stairs)(post_details[porch_key])
                        else:
                            module.mint_columns(buildings[scope],post_details[porch_key])
                    detail = post_details[porch_key]
                    ref = ((member.get('id') if member.get('id') is not None else module.next_id(detail, buildings[scope]))
                           if stair else member.get('id',module.next_id(detail)))
                    if isinstance(ref,str):
                        added_posts.add((scope,member.get('porch'),ref))
                        detail.setdefault(collection,[]).append({'id':ref})
                continue
            if kind == 'set_room_kind' and member.get('kind') == 'porch':
                if not isinstance(member.get('room'), str):
                    raise Refused('Choose a piece id.')
                porch_conversions.add((scope, member.get('room')))
            name = member.get('list')
            if name is not None and kind in (*_SITE_OPS, 'set_object', 'make_yard_room'):
                if not isinstance(name, str):
                    raise Refused('Choose a site list.')
                if kind not in ('add_site_item', 'add_site_shape'):
                    value = model['site'].get(name, [])
                    rows = value if isinstance(value, list) else [value] if isinstance(value, dict) else []
                    found = (any(p.get('id') == member['id'] for p in rows) if 'id' in member
                             else type(member.get('index', 0)) is int and 0 <= member.get('index', 0) < len(rows))
                    if not found:
                        raise Refused('That site item is missing.')
                continue
            if kind in ('update_light_fixture', 'delete_light_fixture'):
                if not isinstance(member.get('entity_id'), str):
                    raise Refused('Choose a light entity.')
                if not any(f['id'] == member.get('id') for f in model.get('light_fixtures', {}).get(member.get('entity_id'), [])):
                    raise Refused('That light fixture is missing.')
                fixture_targets(member.get('change'))
                continue
            if kind in ('update_effect_fixture', 'delete_effect_fixture'):
                if not any(f['id'] == member.get('id') for f in model.get('effect_fixtures', [])):
                    raise Refused('That effect fixture is missing.')
                fixture_targets(member.get('change'))
                continue
            if kind in ('add_light_fixture', 'add_effect_fixture'):
                fixture_targets(member.get('fixture'))
                continue
            if kind in ('update_pad', 'delete_pad', 'reorder_pad'):
                _find(model['site'], 'terraces', member.get('id'))
                continue
            if kind in ('update_grade_mark', 'delete_grade_mark'):
                _find(model['site'], 'grade_marks', member.get('id'))
                continue
            if kind in ('update_pool_feature', 'delete_pool_feature'):
                _find(model['site'].get('pool') or {}, 'features', member.get('id'))
                continue
            if kind == 'add_pool_feature' and not isinstance(model['site'].get('pool'), dict):
                raise Refused('Draw a pool first.')
            if kind == 'unplace_device':
                rows = model['site'].get('devices', []) + [p for b in buildings.values()
                       for name in ('devices', 'anchors') for p in b.get(name, [])]
                if not any(member.get('device') in (p.get('device'), p.get('device_id')) for p in rows):
                    raise Refused('Nothing changed.')
                continue
            targets = [member[k] for k in ('piece', 'joint', 'wall', 'room', 'roof', 'level', 'to_level', 'anchor')
                       if member.get(k) is not None]
            if 'id' in member and not kind.startswith(('add_', 'draw_')):
                targets.append(member['id'])
            # Malformed containers belong to their per-piece validators. Do
            # not iterate them here or disguise a programming error as input.
            if isinstance(member.get('pieces'), list):
                targets.extend(member['pieces'])
            if kind == 'roof_over' and isinstance(member.get('rooms'), list):
                targets.extend(member['rooms'])
            if kind == 'move_joints' and isinstance(member.get('joints'), list):
                targets.extend(j.get('joint') for j in member['joints'] if isinstance(j, dict))
            for source in (member.get('host'), member.get('target')):
                if isinstance(source, dict):
                    targets.extend(source[k] for k in ('wall', 'roof', 'floor', 'ceiling', 'room', 'porch', 'stair', 'item', 'opening', 'level', 'dormer', 'building') if isinstance(source.get(k), str))
            host = member.get('host')
            if isinstance(host, dict) and 'yard_room' in host:
                _find(model['site'], 'yard_rooms', host['yard_room'])
            for pid in targets:
                if not present(pid, scope):
                    raise Refused(f'That piece is missing: {pid}.')
        except ValueError as exc:
            raise BatchRefused(index, member, exc) from exc


def _batch_owners(value, pid, scope):
    return {building['id'] for building in value['buildings']
            if (scope is None or building['id'] == scope) and (
                building['id'] == pid or any(
                    isinstance(piece, dict) and piece.get('id') == pid
                    for pieces in building.values() if isinstance(pieces, list) for piece in pieces))}


def apply_batch(model, op, actor='person', *, ha_catalogue=None, _normalized=None, apply_member=None, _column_changes=None, _bed_notes=None):
    """Compose in one private copy; publish nowhere and finalize only once."""
    members = op.get('ops')
    if not isinstance(members, list) or not members:
        raise Refused('A batch needs a non-empty list of operations.')
    if roof_support_noop(model, op):
        return deepcopy(model), 'This roof already has walls.'
    apply_member = apply_member or (lambda value, member, **kwargs: apply(value, member, actor, **kwargs))
    for index, member in enumerate(members):
        if isinstance(member, dict) and member.get('op') == 'move_posts_to_roof':
            from services.twin_model_posts import validate_move_posts
            validate_move_posts(model, member, states_only=True)
        if isinstance(member, dict) and member.get('op') in (*twin_porch_stairs.OPS, *twin_porch_doors.OPS, *twin_porch_fireplaces.OPS, *twin_porch_sides.OPS):
            # Check raw porch states before normalization can discard proposals.
            # A porch created earlier in this batch has no raw target yet.
            building = next((b for b in model['buildings'] if b['id'] == member.get('building')), {})
            if any(p['id'] == member.get('porch') for name in ('rooms', 'porches_detail') for p in building.get(name, [])):
                try:
                    if member['op'] in twin_porch_sides.OPS:
                        twin_porch_sides.validate_target(model, member)
                    elif member['op'] in twin_porch_fireplaces.OPS:
                        twin_porch_fireplaces.validate_target(model, {**member, 'op':'add_porch_fireplace'})
                    elif member['op'] in twin_porch_doors.OPS:
                        twin_porch_doors.validate_target(model, {**member, 'op':'add_porch_door'})
                    else:
                        twin_porch_stairs.validate_target(model, {**member, 'op':'add_porch_stair'})
                except ValueError as exc:
                    raise BatchRefused(index, member, exc) from exc
    original = (twin_model.normalize(model, preserve_room_polygons=normalization_preserves_room_polygons(op), building_ids=normalization_buildings(op, model))
                if _normalized is None else _normalized)
    bath_replaced=set()

    def checked(value, member, index, normalized, inplace=False):
        try:
            if not isinstance(member, dict) or member.get('op') == 'batch':
                raise Refused('Choose a single operation; batches cannot be nested.')
            return apply_member(value, member, ha_catalogue=ha_catalogue, _normalized=normalized,
                                _batch_inplace=inplace, _bed_notes=_bed_notes, _bath_replaced=bath_replaced)
        except ValueError as exc:
            raise BatchRefused(index, member, exc) from exc

    # Preserve exactly the single operation's result, words and no-op refusal.
    if len(members) == 1:
        return checked(model, members[0], 0, original)
    _batch_preflight(original[0], members)

    # Stable refs are minted before deletions can shift id-less indices.
    members = deepcopy(members)
    prepared = deepcopy(original[0]) if any(m.get('op') in (*twin_porch_posts.OPS, *twin_porch_doors.OPS, *twin_porch_fireplaces.OPS, *twin_porch_stairs.OPS) for m in members) else original[0]
    for member in members:
        if member.get('op') in (*twin_porch_posts.OPS, *twin_porch_doors.OPS, *twin_porch_fireplaces.OPS, *twin_porch_stairs.OPS):
            target = next(b for b in prepared['buildings'] if b['id'] == member['building'])
            detail = next((p for p in target.get('porches_detail', []) if p['id'] == member['porch']), None)
            if detail is not None:
                if member['op'] in twin_porch_fireplaces.OPS:
                    twin_porch_fireplaces.mint_fireplaces(detail)
                elif member['op'] in twin_porch_doors.OPS:
                    twin_porch_doors.mint_doors(detail)
                elif member['op'] in twin_porch_stairs.OPS:
                    twin_porch_stairs.mint_stairs(detail)
                else:
                    twin_porch_posts.mint_columns(target, detail)

    references, fixture_authors = {}, {}
    column_changes = []

    def column_snapshot(value, member):
        building = next(b for b in value['buildings'] if b['id'] == member['building'])
        detail = next((p for p in building.get('porches_detail', []) if p['id'] == member['porch']), {})
        return {'buildings':[{'id':building['id'],'porches':[{'id':member['porch'],
                'columns':deepcopy(detail.get('columns', []))}]}]}

    def compose(inplace):
        from services import twin_fixtures
        from services.twin_piece_frames import piece_identities, cascade_piece_items
        work = deepcopy(prepared)
        identities = piece_identities(work) if any(str(m.get('op', '')).startswith('delete') for m in members) else None
        column_changes.clear()
        bath_replaced.clear()
        if _bed_notes is not None:
            _bed_notes.clear()
        deleted = False
        for index, member in enumerate(members):
            if member.get('op') in ('delete_porch_post', 'delete_porch_stair', 'delete_porch_door', 'delete_porch_fireplace'):
                b = next(b for b in work['buildings'] if b['id'] == member['building'])
                if not any(p['id'] == member['porch'] for p in b.get('porches_detail', [])):
                    continue  # An earlier porch delete fulfilled this post delete.
            if deleted and member.get('op') == 'delete':
                pid, scope = member.get('piece', member.get('id')), member.get('building')
                owners = _batch_owners(original[0], pid, scope)
                # A selected dependant removed by an earlier delete is fulfilled.
                if len(owners) == 1 and not _batch_owners(work, pid, next(iter(owners))):
                    continue
            observe_columns = _column_changes is not None and member.get('op') in (*twin_porch_posts.OPS, 'move_posts_to_roof')
            prior_columns = column_snapshot(work, member) if observe_columns else None
            topology = (member.get('op') in ('update_pad', 'update_pool_feature') and 'polygon' in member or
                        member.get('op') == 'update_site_shape' and member.get('list') in ('fence', 'hardscape', 'pool'))
            prior_site = {'site': deepcopy(work.get('site', {}))} if topology else None
            work, _ = checked(work, member, index, (work, []), inplace)
            if prior_site is not None and inplace:
                cascade_piece_items(prior_site, work)
            if identities is not None and str(member.get('op', '')).startswith('delete'):
                cascade_piece_items(identities, work)
            if identities is not None:
                identities = piece_identities(work)
            if observe_columns:
                column_changes.append((prior_columns,column_snapshot(work, member)))
            if inplace:
                fixture_id = twin_fixtures.remember_batch_references(work, member, references)
                if fixture_id is not None:
                    fixture_authors[fixture_id] = index
            deleted |= str(member.get('op', '')).startswith('delete')
        return work

    work = compose(True)
    try:
        from services import twin_plan, twin_terrain
        twin_plan.record_compose_overrides(original[0], work, _inplace=True)
        _finish_model(original[0], work, _references=references, _bath_replaced=bath_replaced, _yard_reindexed=True)
        from services import twin_fixtures, twin_effect_fixtures
        for rows in [*work.get('light_fixtures', {}).values(), work.get('effect_fixtures', [])]:
            for fixture in rows:
                author = fixture_authors.get(fixture['id'])
                if author is None:
                    continue
                if fixture['ref'] == 'floor':
                    building = next((b for b in work['buildings'] if b['id'] == fixture['building']), None)
                    if building is None or not any(l['id'] == fixture['level'] for l in building['levels']):
                        # A later deletion may deliberately orphan a previously
                        # valid placement, just as sequential edits do.
                        continue
                try:
                    twin_fixtures._in_lot(work, twin_effect_fixtures.placement(fixture) if fixture['id'].startswith('effect:') else fixture)
                except ValueError as exc:
                    raise BatchRefused(author, members[author], exc) from exc
        error = twin_terrain.crossing_error(work)
        if error:
            raise Refused(error)
    except BatchRefused:
        raise
    except ValueError:
        # The normal path does no repeated whole-house checks. On refusal only,
        # replay the old validator path to name the first offending member.
        # Its validators name the failing member. If they all accept (for
        # example an unrelated pre-existing terrain crossing), keep their
        # result rather than inventing a refusal against the last member.
        work = compose(False)
    if _column_changes is not None:
        _column_changes.extend(column_changes)
    return work, _yard_cascade_words(model, work, 'Applied the changes.', op)


def _find(building, collection, pid):
    piece = next((p for p in building.get(collection, []) if p['id'] == pid), None)
    if piece is None:
        raise Refused(f'That {collection.rstrip("s")} is missing.')
    return piece


def _number(value):
    if type(value) not in (int, float) or not -1e5 <= value <= 1e5 or not math.isfinite(value):
        raise Refused('Enter a finite distance in feet.')
    return value


def _point(value):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise Refused('Choose a point with two coordinates in feet.')
    return [_number(v) for v in value]


def _id(building, prefix):
    used = {p['id'] for pieces in building.values() if isinstance(pieces, list)
            for p in pieces if isinstance(p, dict) and 'id' in p}
    index = 1
    while f'{prefix}:{index}' in used:
        index += 1
    return f'{prefix}:{index}'


def _create_id(owner, prefix, op):
    """Optional caller identity for clipboard moves; ordinary adds stay unchanged."""
    if 'id' not in op:
        return _id({**owner, '_legacy_singletons': [v for v in owner.values() if isinstance(v, dict)]}, prefix)
    value = op['id']
    if not isinstance(value, str) or not 1 <= len(value) <= 100:
        raise Refused('Choose a piece id of 1 to 100 characters.')

    # Material refs and proposal snapshots also contain `id`. Only authored
    # owners reserve identities; references must not prevent restoring a cut.
    used = {owner.get('id')}
    for name, rows in owner.items():
        if isinstance(rows, list):
            used.update(p.get('id') for p in rows if isinstance(p, dict))
        elif name in ('pool', 'fire_pit', 'fence') and isinstance(rows, dict):
            used.add(rows.get('id'))
            if name == 'pool':
                used.update(p.get('id') for p in rows.get('features', []) if isinstance(p, dict))
    if value in used:
        raise Refused(f'That piece id already exists: {value}. Undo the cut or choose a new copy.')
    return value


def _positions(building, level=None):
    return {j['id']: j['at'] for j in building['joints']
            if level is None or j['level'] == level}


def _person(piece):
    piece.setdefault('src', {})['person'] = True


def _roof_offsets(building, before):
    # A wall reference alone is also an attachment. Capture its existing
    # offset before editing; never discover or replace attachments here (R23).
    for roof in building.get('roofs', []):
        area = roof['area']
        for i, edge in enumerate(roof['edges']):
            wall = before['walls'].get(edge.get('wall'))
            if wall is None or 'wall_offset' in edge:
                continue
            a, b = area[i], area[(i + 1) % len(area)]
            axis = 0 if abs(a[0] - b[0]) <= _EPS else 1
            if abs(wall['a'][axis] - wall['b'][axis]) <= _EPS:
                edge['wall_offset'] = a[axis] - wall['a'][axis]


def _joint(building, level, point, *, snap=False, exclude=(), skip_proposals=False):
    candidates = [j for j in building['joints'] if j['level'] == level
                  and j['id'] not in exclude
                  and math.dist(j['at'], point) < (1 if snap else _EPS)]
    if candidates:
        return min(candidates, key=lambda j: math.dist(j['at'], point))
    if snap:
        positions = _positions(building, level)
        projections = []
        for wall in building['walls']:
            if (wall['level'] != level or wall.get('state') == 'ghost'
                    or skip_proposals and wall.get('state') == 'proposal'):
                continue
            a, b = (positions[j] for j in wall['joints'])
            vector = graph._delta(a, b)
            length2 = sum(v * v for v in vector)
            if length2 <= _EPS:
                continue
            t = sum((point[i] - a[i]) * vector[i] for i in (0, 1)) / length2
            projected = [a[i] + t * vector[i] for i in (0, 1)]
            distance = math.dist(point, projected)
            if 0 < t < 1 and distance < 1:
                projections.append((distance, projected))
        if projections:
            point = min(projections, key=lambda row: row[0])[1]
            candidates = [j for j in building['joints'] if j['level'] == level
                          and j['id'] not in exclude and math.dist(j['at'], point) < 1]
            if candidates:
                return min(candidates, key=lambda j: math.dist(j['at'], point))
    # Keep persisted ids distinct from the graph's temporary j:N crossings.
    joint = {'id': _id(building, 'joint'), 'level': level, 'at': list(point)}
    building['joints'].append(joint)
    return joint


def _intersection(a, b, c, d):
    vector, other = graph._delta(a, b), graph._delta(c, d)
    denominator = graph._cross(vector, other)
    if abs(denominator) <= _EPS:
        return None
    between = graph._delta(a, c)
    t = graph._cross(between, other) / denominator
    u = graph._cross(between, vector) / denominator
    if _EPS < t < 1 - _EPS and _EPS < u < 1 - _EPS:
        return [a[i] + t * vector[i] for i in (0, 1)]
    return None


def _collinear_overlap(a, b, c, d):
    length = math.dist(a, b)
    if length <= _EPS:
        return None
    vector = [(b[i] - a[i]) / length for i in (0, 1)]
    if any(abs(graph._cross(vector, graph._delta(a, p))) > _EPS for p in (c, d)):
        return None
    lo, hi = sorted(sum((p[i] - a[i]) * vector[i] for i in (0, 1)) for p in (c, d))
    lo, hi = max(0, lo), min(length, hi)
    return (lo, hi) if hi - lo > _EPS else None


def _draw(building, level, start, end, kind, exterior, actor, *, skip_proposals=False):
    ceiling = _find(building, 'levels', level)['ceiling']
    if kind not in ('solid', 'separator'):
        raise Refused('Choose a solid wall or a separator.')
    start, end = _point(start), _point(end)
    if math.dist(start, end) < 1 - _EPS:
        raise Refused(_SHORT)
    a = _joint(building, level, start, snap=True, skip_proposals=skip_proposals)
    b = _joint(building, level, end, snap=True, exclude=(a['id'],), skip_proposals=skip_proposals)
    length = math.dist(a['at'], b['at'])
    if length < 1 - _EPS:
        raise Refused(_SHORT)
    vector = [(b['at'][i] - a['at'][i]) / length for i in (0, 1)]
    uncovered = [(0, length)]
    positions = _positions(building, level)
    if kind == 'solid' and any(w.get('kind') == 'separator' and w['level'] == level
            and _collinear_overlap(a['at'], b['at'], *(positions[j] for j in w['joints'])) is not None
            for w in building['walls']):
        # Split first so a short drawn wall converts only its own separator span.
        _split_drawing(building, actor)
    for wall in building['walls']:
        if (wall['level'] != level or wall.get('state') == 'ghost'
                or skip_proposals and wall.get('state') == 'proposal'):
            continue
        c, d = (positions[j] for j in wall['joints'])
        overlap = _collinear_overlap(a['at'], b['at'], c, d)
        if overlap is None:
            continue
        if kind == 'solid' and wall.get('kind') == 'separator':
            wall.update(kind='solid', thickness=0.5 if exterior else 0.33,
                        exterior=bool(exterior), state='settled')
            wall['src'] = {'person': True} if actor == 'person' else {}
        if actor == 'person':
            _person(wall)
        lo, hi = overlap
        remaining = []
        for start, end in uncovered:
            if hi <= start or lo >= end:
                remaining.append((start, end))
            else:
                if start < lo - _EPS:
                    remaining.append((start, lo))
                if end > hi + _EPS:
                    remaining.append((hi, end))
        uncovered = remaining
    added = []
    for start, end in uncovered:
        ids = [_joint(building, level, [a['at'][i] + at * vector[i] for i in (0, 1)])['id']
               for at in (start, end)]
        wall = {'id': _id(building, 'wall'), 'level': level, 'joints': ids,
                'kind': kind, 'exterior': bool(exterior), 'height': ceiling,
                'thickness': 0 if kind == 'separator' else 0.5 if exterior else 0.33}
        if actor == 'person':
            _person(wall)
        building['walls'].append(wall)
        added.append(wall)
    # Only crossings involving the drawing become stored joints. Existing
    # proper crossings remain a derived view (R20).
    positions = _positions(building, level)
    for wall in added:
        a, b = (positions[j] for j in wall['joints'])
        for other in building['walls']:
            if (other is wall or other['level'] != level or other.get('state') == 'ghost'
                    or skip_proposals and other.get('state') == 'proposal'):
                continue
            c, d = (positions[j] for j in other['joints'])
            point = _intersection(a, b, c, d)
            if point is not None:
                _joint(building, level, point)


def _split_drawing(building, actor):
    for level in building['levels']:
        lid = level['id']
        walls = [w for w in building['walls'] if w['level'] == lid and w.get('state') != 'ghost']
        positions = _positions(building, lid)
        _, split = graph.split_crossings(
            positions, walls, proper=False,
            keep_whole=twin_model.opening_spans(positions, walls, building.get('openings')))
        source = None
        originals = {w['id']: w for w in walls}
        for part in split:
            if part['id'] in originals:
                source = originals[part['id']]
            if actor == 'person' and part['joints'] != source['joints']:
                _person(part)
        building['walls'] = [w for w in building['walls'] if w not in walls] + split


def _validate_move(building, before):
    current = hosts.snapshot(building)['walls']
    for wid, wall in current.items():
        old = before['walls'].get(wid)
        if wall == old:
            continue
        length = math.dist(wall['a'], wall['b'])
        if length < 1 - _EPS:
            raise Refused(_SHORT)
        if old and length < math.dist(old['a'], old['b']) - _EPS:
            widths = [p.get('width', 0) for name in ('openings', 'anchors', 'items')
                      for p in building.get(name, [])
                      if (p if name == 'openings' else p.get('host', {})).get('wall') == wid]
            if widths and length < max(widths) + 2 * hosts.MIN_CLEAR - _EPS:
                raise Refused(_NARROW)
    # snapshot omits zero-length walls; those must also be refused.
    for wall in building['walls']:
        if (wall.get('state') != 'ghost' and wall['id'] in before['walls']
                and wall['id'] not in current):
            raise Refused(_SHORT)
    lines = list(current.items())
    for i, (wid, wall) in enumerate(lines):
        for oid, other in lines[:i]:
            if wall['level'] != other['level']:
                continue
            crosses = _intersection(wall['a'], wall['b'], other['a'], other['b'])
            overlaps = _collinear_overlap(wall['a'], wall['b'], other['a'], other['b'])
            if crosses is None and overlaps is None:
                continue
            old, prior = before['walls'].get(wid), before['walls'].get(oid)
            if not old or not prior or (
                    _intersection(old['a'], old['b'], prior['a'], prior['b']) is None
                    and _collinear_overlap(old['a'], old['b'], prior['a'], prior['b']) is None):
                raise Refused(_CROSS)


def _weld_move(building, moved):
    replacements = {}
    for joint in building['joints']:
        if joint['id'] not in moved:
            continue
        # A short incident wall must be refused, never collapsed by welding.
        neighbours = {jid for wall in building['walls'] if joint['id'] in wall['joints']
                      for jid in wall['joints']}
        targets = [j for j in building['joints'] if j['level'] == joint['level']
                   and j['id'] not in moved and j['id'] not in neighbours
                   and math.dist(j['at'], joint['at']) < 1]
        if targets:
            target = min(targets, key=lambda j: math.dist(j['at'], joint['at']))
            replacements[joint['id']] = target['id']
    if replacements:
        for name in ('walls', 'rooms'):
            for piece in building[name]:
                piece['joints'] = [replacements.get(j, j) for j in piece['joints']]
        building['joints'] = [j for j in building['joints'] if j['id'] not in replacements]


def _promote_crossings(building, op, actor, *, _replacements=None):
    kind = op['op']
    if kind == 'move_joints':
        moves = op.get('joints')
        if not isinstance(moves, list) or not moves:
            raise Refused('Choose the corners to move.')
        positions = _positions(building)
        targets = {}
        for move in moves:
            if not isinstance(move, dict):
                raise Refused('Choose a corner and its destination.')
            if not isinstance(move.get('joint'), str):
                raise Refused('Choose a corner id.')
            target = _point(move.get('to'))
            if move['joint'] in targets and targets[move['joint']] != target:
                raise Refused('A shared corner must have one destination.')
            targets[move['joint']] = target
        # Read walls can still be whole at a derived crossing. Every selected
        # wall has both endpoints in this set; its new crossing must undergo
        # the same transform, rather than staying behind when we split it.
        whole = [deepcopy(wall) for wall in building['walls'] if wall.get('state') != 'ghost'
                 and all(joint in targets for joint in wall['joints'])]
        for move in moves:
            single = {'op': 'move_joint', 'joint': move.get('joint')}
            replacements = {}
            _promote_crossings(building, single, actor, _replacements=replacements)
            move['joint'] = single['joint']
            # A promotion can prune a different selected read overshoot. Keep
            # every queued destination attached to its surviving corner.
            for pending in moves:
                pending['joint'] = replacements.get(pending['joint'], pending['joint'])
        for joint in building['joints']:
            if joint['id'] in positions:
                continue
            candidates = []
            for wall in whole:
                if wall['level'] != joint['level']:
                    continue
                a, b = (positions[jid] for jid in wall['joints'])
                t = graph._interior_parameter(joint['at'], a, b)
                if t is not None:
                    start, end = (targets[jid] for jid in wall['joints'])
                    candidates.append([start[i] + t * (end[i] - start[i]) for i in (0, 1)])
            if candidates:
                if any(math.dist(candidates[0], point) > _EPS for point in candidates[1:]):
                    raise Refused('A shared corner must have one destination.')
                # An overshoot can have remapped an endpoint to this promoted
                # joint. Its rigid destination supersedes that pruned tail.
                moves[:] = [move for move in moves if move['joint'] != joint['id']]
                moves.append({'joint': joint['id'], 'to': candidates[0]})
        return []
    if kind == 'move_room':
        piece = _find(building, 'rooms', op.get('room'))
        moved = set(piece['joints'])
        level = piece['level']
    elif kind == 'move_wall':
        piece = _find(building, 'walls', op.get('wall'))
        moved = set(piece['joints'])
        level = piece['level']
    else:
        moved = {op.get('joint')}
        joint = next((j for j in building['joints'] if j['id'] in moved), None)
        # Room caches can expose a derived crossing as a draggable joint.
        room = next((r for r in building['rooms'] if moved.intersection(r['joints'])), None)
        if joint is None and room is None:
            raise Refused('That joint is missing.')
        level = (joint or room)['level']
    positions = _positions(building, level)
    walls = [w for w in building['walls'] if w['level'] == level and w.get('state') != 'ghost']
    derived, _ = graph.split_crossings(positions, walls)
    affected = [w for w in walls if moved.intersection(w['joints'])]
    replacements = {}
    wall_points = []
    for jid, point in derived.items():
        if jid in positions:
            continue
        incident = [w for w in affected if graph._interior_parameter(
            point, *(positions[j] for j in w['joints'])) is not None]
        if jid not in moved and not incident:
            continue
        replacements[jid] = _joint(building, level, point)['id']
        if kind == 'move_wall' and piece in incident:
            wall_points.append(replacements[jid])
    if not replacements:
        return None
    for room in building['rooms']:
        if room['level'] == level:
            room['joints'] = [replacements.get(j, j) for j in room['joints']]
    if kind == 'move_joint':
        op['joint'] = replacements.get(op['joint'], op['joint'])
    _split_drawing(building, actor)
    referenced = {j for wall in building['walls'] for j in wall['joints']}
    # Any selected corner can be the free end of a read overshoot pruned by
    # this promotion, including a later destination in move_joints (R15).
    survivors = [j for j in set(replacements.values()) if j in referenced]
    current_positions = _positions(building, level)
    pruned = {}
    for jid, start in positions.items():
        if jid in referenced:
            continue
        nearest = min(survivors, key=lambda j: math.dist(current_positions[j], start),
                      default=None)
        if nearest is not None and math.dist(current_positions[nearest], start) < 1.0 + _EPS:
            pruned[jid] = nearest
    if kind == 'move_joint':
        op['joint'] = pruned.get(op['joint'], op['joint'])
    if _replacements is not None:
        _replacements.update(replacements)
        _replacements.update(pruned)
    building['joints'] = [j for j in building['joints'] if j['id'] in referenced]
    # A perpendicular wall drag carries every promoted point on that wall,
    # including the shared endpoint of a discarded read overshoot (R15/R38).
    if kind == 'move_wall':
        return [j for j in [*piece['joints'], *moved, *wall_points] if j in referenced]
    return []


def _move(building, op, before, wall_ids=None):
    kind = op['op']
    if kind == 'move_joints':
        destinations = {}
        for move in op['joints']:
            joint = _find(building, 'joints', move.get('joint'))
            target = _point(move.get('to'))
            if joint['id'] in destinations and destinations[joint['id']] != target:
                raise Refused('A shared corner must have one destination.')
            destinations[joint['id']] = target
    elif kind == 'move_joint':
        joint = _find(building, 'joints', op.get('joint'))
        destinations = {joint['id']: _point(op.get('to'))}
    else:
        if kind == 'move_wall':
            wall = _find(building, 'walls', op.get('wall'))
            ids = wall_ids or wall['joints']
            positions = _positions(building)
            a, b = (positions[j] for j in wall['joints'])
            length = math.dist(a, b)
            if length < 1 - _EPS:
                raise Refused(_SHORT)
            if isinstance(op.get('by'), (list, tuple)):
                delta = _point(op['by'])
            else:
                by = _number(op.get('by'))
                delta = [-(b[1] - a[1]) * by / length, (b[0] - a[0]) * by / length]
        else:
            room = _find(building, 'rooms', op.get('room'))
            ids = room['joints']
            delta = _point(op.get('by'))
            positions = _positions(building)
        destinations = {j: [positions[j][i] + delta[i] for i in (0, 1)] for j in ids}
    for joint in building['joints']:
        if joint['id'] in destinations:
            joint['at'] = destinations[joint['id']]
    _weld_move(building, destinations)
    _validate_move(building, before)


def _forget_merged_rooms(building):
    removed = set()
    for level in building['levels']:
        lid = level['id']
        walls = [w for w in building['walls'] if w['level'] == lid and w.get('state') != 'ghost']
        joints, split = graph.split_crossings(_positions(building, lid), walls)
        for region in graph.regions(joints, split):
            contained = [r for r in building['rooms'] if r['level'] == lid
                         and twin_model._overlap(r['polygon'], region['polygon'])
                         >= twin_model._area(r['polygon']) - _EPS]
            if len(contained) > 1:
                keep = max(contained, key=lambda r: twin_model._area(r['polygon']))
                removed.update(r['id'] for r in contained if r is not keep)
    building['rooms'] = [r for r in building['rooms'] if r['id'] not in removed]


def _merge_joint(building, joint, before, fixtures=()):
    pid = joint['id']
    walls = [w for w in building['walls'] if pid in w['joints']]
    text = 'Only a straight joint between two walls can be removed.'
    if len(walls) != 2 or any(w.get('state') == 'ghost' for w in walls):
        raise Refused(text)
    # The merged wall keeps one wall's kind: never turn a solid wall invisible
    # or an open side solid (M6).
    if (len({w.get('kind', 'solid') for w in walls}) != 1
            or len({bool(w.get('exterior')) for w in walls}) != 1):
        raise Refused('Only a joint between two walls of the same kind can be removed.')
    positions = _positions(building)
    ends = [next(j for j in w['joints'] if j != pid) for w in walls]
    porches = [r for r in building['rooms'] if r.get('kind') == 'porch' and pid in r.get('joints', [])]
    # Only open porch sides may lose a bent corner. Room corners retain the
    # straight-joint rule, and house/open transitions retain the kind refusal.
    porch_corner = bool(porches) and all(w.get('kind') == 'separator' for w in walls)
    vectors = [graph._delta(joint['at'], positions[j]) for j in ends]
    lengths = [math.hypot(*v) for v in vectors]
    dot = sum(a * b for a, b in zip(*vectors))
    if min(lengths) <= _EPS or not porch_corner and dot > -math.cos(math.radians(3)) * math.prod(lengths):
        raise Refused(text)
    if porch_corner:
        for room in porches:
            polygon = [positions[j] for j in room['joints'] if j != pid]
            corners = [p for i, p in enumerate(polygon) if abs(graph._cross(
                graph._delta(polygon[i-1], p), graph._delta(p, polygon[(i+1) % len(polygon)]))) > _EPS]
            if len(corners) < 3:
                raise Refused('A porch needs at least three corners.')
            if any(intersects(a, b, c, d)
                   for i, (a, b) in enumerate(roofs._segments(polygon))
                   for j, (c, d) in enumerate(roofs._segments(polygon))
                   if j > i+1 and not (i == 0 and j == len(polygon)-1)):
                raise Refused(_CROSS)
            detail = next((p for p in building.get('porches_detail', []) if p['id'] == room['id']), None)
            if detail is None:
                continue
            a, b = (positions[j] for j in ends)
            length = math.dist(a, b)
            for stair in detail.get('stairs', []):
                # A derived side can span several collinear walls. Attach by
                # the foot itself, so an untouched wall keeps its stairs.
                nearest = None
                for wall in building['walls']:
                    if wall.get('state') in ('ghost', 'proposal') or not _bounds_wall(room, wall, positions):
                        continue
                    distance, t, _ = twin_porch_posts._project(
                        stair['at'], *(positions[j] for j in wall['joints']))
                    if (_EPS < t < 1 - _EPS and distance <= 1 + twin_porch_stairs.EPS
                            and (nearest is None or distance < nearest[0])):
                        nearest = distance, wall
                if nearest is None or nearest[1] not in walls:
                    # Its foot stays put, but the authored span must not reach
                    # onto a disappearing side and then clamp around the new corner.
                    side = twin_porch_stairs.stair_side(building, room, stair)
                    if side is not None:
                        along = sum((stair['at'][i] - side['a'][i]) * side['axis'][i] for i in (0, 1))
                        half = stair.get('width_ft', 4)/2
                        for wall in walls:
                            points = [positions[j] for j in wall['joints']]
                            if any(abs(sum((p[i] - side['a'][i]) * side['out'][i] for i in (0, 1))) > twin_porch_stairs.EPS for p in points):
                                continue
                            lo, hi = sorted(sum((p[i] - side['a'][i]) * side['axis'][i] for i in (0, 1)) for p in points)
                            if min(along + half, hi) - max(along - half, lo) > twin_porch_stairs.EPS:
                                raise Refused('Move or narrow the stairs first.')
                    continue
                _, t, point = twin_porch_posts._project(stair['at'], a, b)
                half = stair.get('width_ft', 4)/2
                if t*length < half-_EPS or (1-t)*length < half-_EPS:
                    raise Refused('The stairs would not fit on the joined side.')
                stair['at'] = point
            detail['polygon'] = deepcopy(polygon)
    keep, removed = walls
    keep['joints'] = [ends[1] if j == pid else j for j in keep['joints']]
    building['walls'].remove(removed)
    building['joints'].remove(joint)
    if porch_corner:
        _validate_move(building, before)
    geometry = hosts.snapshot(building)
    line = geometry['walls'][keep['id']]
    length = math.dist(line['a'], line['b'])
    for name in ('openings', 'anchors', 'items', 'devices', 'fireplaces', 'runs'):
        for piece in building.get(name, []):
            if name == 'runs' and twin_runs.floor_piece(piece):
                continue
            host = hosts._host(piece, name == 'openings')
            if not isinstance(host, dict):
                continue
            if name in ('fireplaces', 'runs'):
                host = {**host, 'at': piece.get('at')}
                if type(host['at']) not in (int, float) or not math.isfinite(host['at']):
                    continue
            if host.get('wall') not in (keep['id'], removed['id']):
                continue
            point = hosts._point(before, host)
            at = sum((point[i] - line['a'][i]) * (line['b'][i] - line['a'][i])
                     for i in (0, 1)) / length
            if name in ('fireplaces', 'runs'):
                old_line = before['walls'][host['wall']]
                if sum((old_line['b'][i] - old_line['a'][i]) * (line['b'][i] - line['a'][i])
                       for i in (0, 1)) < 0:
                    piece['host']['side'] = 'right' if host['side'] == 'left' else 'left'
                    if name == 'fireplaces':
                        for item in building.get('items', []):
                            item_host = item.get('host') or {}
                            if item_host.get('fireplace') == piece['id']:
                                item_host['at'] = -item_host.get('at', 0)
                piece['host']['wall'] = keep['id']
                piece['at'] = at
                if name == 'runs' and sum((old_line['b'][i]-old_line['a'][i])*(line['b'][i]-line['a'][i]) for i in (0, 1)) < 0:
                    from services.twin_piece_frames import reframe_piece_items
                    reframe_piece_items(building, before, dict(kind='run', id=piece['id']), fixtures)
            else:
                hosts.rehost(building, piece['id'], {**host, 'wall': keep['id'], 'at': at})
    for roof in building.get('roofs', []):
        for edge in roof['edges']:
            if edge.get('wall') == removed['id']:
                edge['wall'] = keep['id']
    # Hosts have already been placed on the merged line, so follow must not
    # apply the wall's change in length to their distances a second time.
    before['walls'][keep['id']] = line


def _bounds_wall(room, wall, positions):
    if room['level'] != wall['level'] or room.get('state') == 'ghost':
        return False
    a, b = (positions[j] for j in wall['joints'])
    polygon = room['polygon']
    return any(_collinear_overlap(a, b, c, d) is not None
               for c, d in zip(polygon, polygon[1:] + polygon[:1]))


def _drop_porch_records(building, pid):
    found = False
    for name in ('porches_detail', 'porches'):
        if name in building:
            kept = [p for p in building[name] if p.get('id') != pid]
            found |= len(kept) != len(building[name])
            building[name] = kept
    if isinstance(building.get('porch'), dict) and building['porch'].get('id') == pid:
        building.pop('porch')
        found = True
    return found


def _delete(building, pid, before, fixtures=()):
    # Generic piece deletion shares the same transaction/cascade as card ops.
    for detail in building.get('porches_detail', []):
        for collection, field, module in (
                ('columns', 'post', twin_porch_posts), ('stairs', 'stair', twin_porch_stairs),
                ('doors', 'door', twin_porch_doors), ('fireplaces', 'fireplace', twin_porch_fireplaces)):
            if any(p.get('id') == pid for p in detail.get(collection, [])):
                return module.apply_op({'buildings': [building]}, dict(op='delete_porch_'+field,
                    building=building['id'], porch=detail['id'], **{field: pid}))
    wall = next((w for w in building['walls'] if w['id'] == pid), None)
    if wall is not None:
        building['walls'].remove(wall)
        if 'runs' in building:
            building['runs'] = [r for r in building['runs'] if not isinstance(r.get('host'), dict) or r['host'].get('wall') != pid]
        _forget_merged_rooms(building)
        return
    joint = next((j for j in building['joints'] if j['id'] == pid), None)
    if joint is not None:
        _merge_joint(building, joint, before, fixtures)
        return
    room = next((r for r in building['rooms'] if r['id'] == pid), None)
    if room is not None:
        # Keep boundaries shared with a neighbour, so deleting one room does
        # not open that neighbour as a side effect.
        positions = _positions(building)
        exclusive = [w for w in building['walls'] if _bounds_wall(room, w, positions)
                     and not any(_bounds_wall(other, w, positions)
                                 for other in building['rooms'] if other is not room)]
        if not exclusive:
            raise Refused('This room shares every wall; delete a wall to merge it.')
        if 'runs' in building:
            removed_walls = {w['id'] for w in exclusive}
            building['runs'] = [r for r in building['runs']
                                if (not isinstance(r.get('host'), dict) or r['host'].get('wall') not in removed_walls)
                                and not (isinstance(r.get('host'), dict) and r['host'].get('floor') == room['id'])
                                and not ((frame:=twin_runs.run_frame(building,r)) and (frame['room'] or {}).get('id')==room['id'])]
        building['walls'] = [w for w in building['walls'] if w not in exclusive]
        building['rooms'].remove(room)
        was_porch = _drop_porch_records(building, pid)
        if room.get('kind') == 'porch' or was_porch:
            return 'Deleted the porch.'
        return f"Deleted the {room['name']}."
    if _drop_porch_records(building, pid):
        return 'Deleted the porch.'
    for name in ('openings', 'anchors', 'items', 'roofs', 'dormers', 'extensions', 'stairs', 'solar_zones', 'fireplaces', 'runs', 'chimneys'):
        piece = next((p for p in building.get(name, []) if p['id'] == pid), None)
        if piece is not None:
            deleted_solar = name == 'roofs' and any(z.get('roof') == pid for z in building.get('solar_zones', []))
            if name == 'anchors':
                release_anchor_device(building, piece, before)
            building[name].remove(piece)
            if name == 'dormers':
                roofs.clear_dormer_loss(building, pid)
            if name == 'fireplaces':
                twin_room_fireplaces.remove_hung_items(building, pid)
            if name == 'roofs':
                building['solar_zones'] = [z for z in building.get('solar_zones', []) if z.get('roof') != pid]
                _follow_dormers(building, before)
            return 'Deleted the roof and its solar zones.' if deleted_solar else None
    raise Refused('That piece is missing.')


def _mark_touched(building, previous, op):
    old_geometry, geometry = hosts.snapshot(previous), hosts.snapshot(building)
    moved_walls = set()
    for name in ('joints', 'walls', 'rooms', 'openings', 'anchors', 'items', 'roofs', 'dormers', 'levels', 'solar_zones', 'stairs', 'fireplaces', 'runs'):
        old = {p['id']: p for p in previous.get(name, [])}
        for piece in building.get(name, []):
            prior = old.get(piece['id'])
            changed = prior != piece
            if name == 'rooms' and twin_model.derived_room(prior) and twin_model.derived_room(piece):
                # Moving its walls refreshes the unnamed room's cache. Only
                # an edit to the room itself should make the record person-owned.
                changed = any(prior.get(key) != piece.get(key) for key in prior.keys() | piece.keys()
                              if key not in ('polygon', 'joints'))
            if prior is not None and name in ('openings', 'anchors', 'items'):
                host = hosts._host(piece, name == 'openings')
                prior_host = hosts._host(prior, name == 'openings')
                changed = (piece['id'] == op.get('id') or
                           hosts.surface_changed(old_geometry, geometry, host, prior_host))
            if prior is not None and name == 'walls':
                if geometry['walls'].get(piece['id']) != old_geometry['walls'].get(piece['id']):
                    changed = True
                    moved_walls.add(piece['id'])
            if changed:
                _person(piece)
    if moved_walls and building.get('flags'):
        from services.twin_wall_check import FLAG_SOURCE
        building['flags'] = [flag for flag in building['flags']
                             if flag.get('source') != FLAG_SOURCE or flag.get('piece') not in moved_walls]


MORE_OPS = twin_runs.OPS + twin_room_fireplaces.OPS + twin_house_pieces.OPS + twin_porch_posts.OPS + twin_porch_doors.OPS + twin_porch_fireplaces.OPS + twin_porch_stairs.OPS + twin_porch_sides.OPS + ('set_roof_support', 'move_roof', 'add_porch', 'set_room_kind', 'add_stair', 'update_stair', 'set_object', 'pin_cleaner_map', 'clear_cleaner_map', 'pin_mower_gps', 'clear_mower_gps', 'add_solar_zone', 'update_solar_zone', 'set_solar_source', 'add_equipment', 'add_opening', 'move_hosted', 'resize_opening', 'add_anchor', 'add_item',
            'draw_roof', 'roof_over', 'set_roof_edge', 'move_roof_edge', 'add_dormer',
            'move_dormer', 'add_level', 'move_building', 'rotate_building', 'set',
            'set_material', 'set_yard_look', 'move_posts_to_roof', 'accept_proposal', 'dismiss_proposal',
            *_BED_OPS, 'move_site_item', 'delete_site_item', 'add_site_item', 'add_site_shape', 'update_site_shape', 'make_yard_room', 'place_device', 'unplace_device', 'set_ha_display',
            'add_pad', 'update_pad', 'delete_pad', 'reorder_pad', 'set_foundation', 'set_porch_foundation',
            'add_grade_mark', 'update_grade_mark', 'delete_grade_mark',
            'add_pool_feature', 'update_pool_feature', 'delete_pool_feature',
            'add_effect_fixture', 'update_effect_fixture', 'delete_effect_fixture',
            'add_light_fixture', 'update_light_fixture', 'delete_light_fixture', 'set_light_output', 'set_camera_view', 'set_climate_zone')


def _item_scale(value):
    from services.twin_library import ITEM_SCALE
    value = _number(value)
    low, high = ITEM_SCALE
    if not low - _EPS <= value <= high + _EPS:
        raise Refused(f'Choose a size from {round(low * 100)}% to {round(high * 100)}%.')
    return value


def _positive(value):
    value = _number(value)
    if value <= 0:
        raise Refused('Enter a distance greater than zero.')
    return value


def _text(value):
    if not isinstance(value, str) or not value.strip():
        raise Refused('Enter a name.')
    return value


def release_anchor_device(building, anchor, before):
    """Deleting a spot leaves its device on the same surface."""
    if not anchor.get('device'):
        return
    device = {'id': f'device:{anchor["device"]}', 'device': anchor['device'],
              'host': deepcopy(anchor.get('host', {})), 'offset': anchor.get('offset', 0),
              'src': deepcopy(anchor.get('src', {}))}
    building.setdefault('devices', []).append(device)
    if not hosts._available(hosts.snapshot(building), device['host']):
        flag = next((f for f in building.get('flags', []) if f.get('piece') == anchor['id']), None)
        if flag is not None:
            device.update(position=deepcopy(flag['at']), level=flag.get('level'))
        hosts._lost(building, device, device['host'], before, [])


def _device_id(value):
    if not isinstance(value, str) or not value.strip():
        raise Refused('Choose a device.')
    return value


def _placement_device(model, op, ha_catalogue=None):
    """The same catalogue check for placement and a restored cut anchor."""
    device = _device_id(op.get('device'))
    if ha_catalogue is None:
        from services import twin_ha
        ha_catalogue = twin_ha.safe_catalogue()
    from services import twin_display
    listed = twin_display.catalogue(model, ha_catalogue, include_hidden=True)
    if ha_catalogue.get('available') and not any(
            d.get('device_id') == device for d in listed.get('devices', [])):
        raise Refused('Choose a device.')
    return device


def _placement_angles(op):
    return {key: _number(op[key]) for key in ('facing_deg', 'orientation', 'rotation') if key in op}


def _unplace_device(model, device, actor):
    changed = False
    yard = model.get('site', {}).get('devices', [])
    model['site']['devices'] = [p for p in yard if p['device'] != device]
    changed |= len(yard) != len(model['site']['devices'])
    for building in model['buildings']:
        for anchor in building.get('anchors', []):
            if anchor.get('device') == device:
                changed = True
                anchor['device'] = None
                if actor == 'person':
                    _person(anchor)
        devices = building.get('devices', [])
        building['devices'] = [p for p in devices if p['device'] != device]
        changed |= len(devices) != len(building['devices'])
        for name in ('flags', 'checked_flags'):
            if name in building:
                building[name] = [f for f in building[name] if f.get('piece') != f'device:{device}']
    return changed


def _place_device(model, op, actor):
    device = _device_id(op.get('device'))
    if isinstance(op.get('host'), dict) and ('yard_room' in op['host'] or (op['host'].get('piece') or {}).get('site') is True and not op.get('building')):
        from services import twin_site_shapes
        from services.twin_piece_frames import resolve_piece_host
        try:
            host = resolve_piece_host(model, deepcopy(op['host']))
        except ValueError as exc:
            raise Refused(str(exc)) from exc
        piece = {'id': f'device:{device}', 'device': device, 'host': host, 'offset': op.get('offset', 0), **_placement_angles(op)}
        try:
            twin_site_shapes.yard_device_point(model['site'], piece)
        except ValueError as exc:
            raise Refused(str(exc)) from exc
        _unplace_device(model, device, actor)
        piece['src'] = {'person': True} if actor == 'person' else {'auto': True} if actor == 'auto' else {}
        model['site'].setdefault('devices', []).append(piece)
        return
    if 'anchor' in op:
        matches = [(b, a) for b in model['buildings'] for a in b.get('anchors', [])
                   if a['id'] == op['anchor'] and (not op.get('building') or b['id'] == op['building'])]
        if len(matches) != 1:
            raise Refused('Choose a device spot in its building.')
        _, anchor = matches[0]
        if anchor.get('device') and anchor['device'] != device:
            raise Refused('That spot already holds a device; move it first.')
        _unplace_device(model, device, actor)
        anchor['device'] = device
        if actor == 'person':
            _person(anchor)
        return
    building = _find(model, 'buildings', op.get('building'))
    host = deepcopy(op.get('host'))
    from services.twin_piece_frames import resolve_piece_host
    try:
        host = resolve_piece_host(building, host)
    except ValueError as exc:
        raise Refused(str(exc)) from exc
    if isinstance(host, dict) and 'fireplace' in host:
        raise Refused('Devices need a wall, floor, ceiling or door; only items hang on a fireplace.')
    reason = twin_model._host_error(host, building)
    if reason:
        raise Refused('Pick a wall, floor, ceiling or door for it.')
    offset = _number(op.get('offset', 0))
    geometry = hosts.snapshot(building)
    try:
        hosts._point(geometry, host, offset)
        line = hosts._line(geometry, host)
        if line is not None:
            host['at'] = hosts._at(host, None, line, 0)
    except (ValueError, KeyError, TypeError, ZeroDivisionError) as exc:
        raise Refused('Pick a wall, floor, ceiling or door for it.') from exc
    _unplace_device(model, device, actor)
    src = {'auto': True} if actor == 'auto' else {'person': True} if actor == 'person' else {}
    building['devices'].append({'id': f'device:{device}', 'device': device,
                                'host': host, 'offset': offset, 'src': src, **_placement_angles(op)})


def _piece(building, pid):
    if pid == building['id']:
        return 'building', building
    for collection, kind in (('walls', 'wall'), ('rooms', 'room'), ('roofs', 'roof'),
                             ('openings', 'opening'), ('levels', 'level'),
                             ('anchors', 'anchor'), ('items', 'item'), ('dormers', 'dormer'), ('solar_zones', 'solar_zone')):
        for piece in building.get(collection, []):
            if piece['id'] == pid:
                return kind, piece
    raise Refused('That piece is missing.')


def _opening(building, piece):
    from services import twin_plan, twin_model_bridge
    flat = twin_model_bridge.flatten({'buildings': [building]})['buildings'][0]
    opening = next(o for o in flat['openings'] if o['id'] == piece['id'])
    reason = twin_plan._opening_error(opening, {w['id']: w for w in flat['walls']},
                                      {r['id']: r for r in flat['roof']['sections']},
                                      opening.get('floor_reference_ft', 0))
    if reason:
        raise Refused(f'Invalid opening: {reason}.')


def _opening_clear(building, piece, noun):
    """A new opening never lands inside another on the same wall: it would be
    stored and drawn nowhere a person can see. One above another is fine."""
    from services import twin_model_bridge
    flat = twin_model_bridge.flatten({'buildings': [building]})['buildings'][0]
    new = next(o for o in flat['openings'] if o['id'] == piece['id'])
    for other in flat['openings']:
        if other['id'] == new['id'] or other.get('wall') != new.get('wall') or other.get('state') == 'ghost':
            continue
        across = (min(other['at'] + other['width'] / 2, new['at'] + new['width'] / 2)
                  - max(other['at'] - other['width'] / 2, new['at'] - new['width'] / 2))
        other_ref, new_ref = other.get('floor_reference_ft', 0), new.get('floor_reference_ft', 0)
        up = min(other['head'] + other_ref, new['head'] + new_ref) - max(other['sill'] + other_ref, new['sill'] + new_ref)
        if across > _EPS and up > _EPS:
            raise Refused(f'There is already a door or window there. Pick a clear stretch of wall for the {noun}.')


def _rehost(building, piece, host, opening=False):
    host = deepcopy(host)
    from services.twin_piece_frames import resolve_piece_host
    try:
        host = resolve_piece_host(building, host)
    except ValueError as exc:
        raise Refused(str(exc)) from exc
    if (isinstance(host, dict) and 'piece' in host
            and not any(p is piece for p in [*building.get('items', []), *building.get('devices', [])])):
        raise Refused('Only items can hang on a piece.')
    if (isinstance(host, dict) and 'fireplace' in host
            and not any(p is piece for p in building.get('items', []))):
        raise Refused('Only items can hang on a fireplace.')
    if (not opening and (piece.get('pitch', 0) or piece.get('roll', 0))
            and not hosts.same_host_surface(piece.get('host'), host)):
        raise Refused('Clear pitch and roll before choosing a host surface.')
    if piece.get('kind') in ('meter', 'electric_panel', 'charger') and (not isinstance(host, dict) or 'wall' not in host):
        raise Refused('Choose a wall for the equipment.')
    if piece.get('kind') == 'parking' and (not isinstance(host, dict) or not ('floor' in host or host.get('ground'))):
        raise Refused('Choose a floor or the ground for the parking spot.')
    if not isinstance(host, dict):
        raise Refused('Choose a host surface.')
    if opening:
        host.setdefault('sill', piece.get('sill', 0))
    else:
        reason = twin_model._host_error(host, building)
        if reason:
            raise Refused(reason)
    try:
        hosts.rehost(building, piece['id'], host)
    except (ValueError, KeyError, TypeError) as exc:
        raise Refused('Choose a host surface where this piece fits.') from exc
    if opening:
        _opening(building, piece)


def _edge_index(roof, edge):
    if type(edge) is not int or not 0 <= edge < len(roof['edges']):
        raise Refused('Choose a roof edge.')
    return edge


def _roof_area(area):
    if not isinstance(area, list) or len(area) < 4:
        raise Refused('Roof areas must have square corners.')
    area = [_point(p) for p in area]
    if area[0] == area[-1]:
        area.pop()
    try:
        rects = roofs._rectangles(area)
    except ValueError as exc:
        raise Refused(str(exc)) from exc
    # Also reject self intersections, reversals, and zero-area outlines.
    if (not rects or len({tuple(p) for p in area}) != len(area)
            or abs(sum((r[2] - r[0]) * (r[3] - r[1]) for r in rects)) <= _EPS
            or any(_intersection(a, b, c, d) is not None
                   for i, (a, b) in enumerate(roofs._segments(area))
                   for c, d in roofs._segments(area)[i + 1:])):
        raise Refused('Roof areas must have square corners.')
    return area


def _union(polygons):
    from services import twin_blocks
    # Connected joints average near-coincident measurements. Align those
    # sub-tolerance differences for the new roof only; keep the rooms intact.
    maps = []
    for axis in (0, 1):
        groups = []
        for value in sorted({p[axis] for polygon in polygons for p in polygon}):
            if not groups or value - groups[-1][0] > graph._TOL:
                groups.append([value])
            else:
                groups[-1].append(value)
        maps.append({v: (group[0] + group[-1]) / 2 for group in groups for v in group})
    polygons = [[[maps[i][p[i]] for i in (0, 1)] for p in polygon] for polygon in polygons]
    for polygon in polygons:
        _roof_area(polygon)
    xs = sorted({p[0] for polygon in polygons for p in polygon})
    ys = sorted({p[1] for polygon in polygons for p in polygon})
    cells = {(i, j) for i in range(len(xs) - 1) for j in range(len(ys) - 1)
             if any(twin_blocks._inside(polygon, (xs[i] + xs[i + 1]) / 2,
                                      (ys[j] + ys[j + 1]) / 2) for polygon in polygons)}
    boundary = []
    for i, j in sorted(cells):
        points = [(xs[i], ys[j]), (xs[i + 1], ys[j]),
                  (xs[i + 1], ys[j + 1]), (xs[i], ys[j + 1])]
        for neighbour, a, b in zip(((i, j - 1), (i + 1, j), (i, j + 1), (i - 1, j)),
                                    points, points[1:] + points[:1]):
            if neighbour not in cells:
                boundary.append((a, b))
    if not boundary:
        raise Refused('Choose rooms with an enclosed area.')
    following = dict(boundary)
    start = boundary[0][0]
    polygon, point = [], start
    while point not in polygon and point in following:
        polygon.append(point)
        point = following[point]
    if point != start or len(polygon) != len(boundary):
        raise Refused('Choose rooms that form one area without holes.')
    polygon = [list(p) for i, p in enumerate(polygon)
               if abs(graph._cross(graph._delta(polygon[i - 1], p),
                                   graph._delta(p, polygon[(i + 1) % len(polygon)]))) > _EPS]
    return _roof_area(polygon)


def _follow_dormers(building, before):
    def edge_of(roof, edge):
        # One bad dormer is flagged and skipped (M5); it never refuses the op.
        if (roof is None or type(edge) is not int or not 0 <= edge < len(roof.get('edges', []))
                or not isinstance(roof.get('area'), list) or not 0 <= edge < len(roof['area'])):
            return None
        return edge

    levels = [l['id'] for l in building.get('levels', [])]
    for dormer in building.get('dormers', []):
        roof = next((r for r in building['roofs'] if r['id'] == dormer.get('roof')), None)
        edge = edge_of(roof, dormer.get('edge'))
        if edge is not None:
            length = math.dist(roof['area'][edge], roof['area'][(edge + 1) % len(roof['area'])])
            dormer['at'] = max(0, min(length, dormer['at']))
            if dormer.get('state') != 'ghost':
                roofs.clear_dormer_loss(building, dormer['id'])
                if dormer.get('why') in roofs.DORMER_LOSS_TEXTS:
                    dormer.pop('why')
            continue
        if previous := roofs.dormer_loss(building, dormer['id']):
            dormer.update(state='ghost', why=previous['text'])
            continue
        old = before['roofs'].get(dormer.get('roof'))
        at, level = None, None
        for source in (old, roof):
            index = edge_of(source, dormer.get('edge'))
            if index is not None:
                a, b = roofs._segments(source['area'])[index]
                length = math.dist(a, b)
                share = (dormer.get('at', 0) / length) if length > _EPS else 0
                share = max(0, min(1, share)) if type(share) in (int, float) else 0.5
                at = [a[i] + (b[i] - a[i]) * share for i in (0, 1)]
                level = source.get('level')
                break
            if source is not None and isinstance(source.get('area'), list) and source['area']:
                area = source['area']
                at = [sum(p[i] for p in area) / len(area) for i in (0, 1)]
                level = source.get('level')
                break
        if at is None:
            at, level = hosts.last_position(building, dormer, {}, before)
        if level is None:
            level = levels[-1] if levels else None
        dormer.update(state='ghost', why=roofs.DORMER_LOST)
        building['flags'].append({'level': level, 'at': at, 'piece': dormer['id'], 'text': roofs.DORMER_LOST})


def _set_field(building, op, ha_catalogue=None, *, actor='person', model=None):
    from services import twin_edit, twin_model_bridge, twin_plan
    # A matching room owns the switch; only room-less porches edit the detail.
    if op.get('field') in ('flat_ceiling', 'porch_beam') and not any(r['id'] == op.get('id') for r in building['rooms']):
        detail = next((p for p in building.get('porches_detail', []) if p.get('id') == op.get('id')), None)
        if detail is not None:
            twin_edit._set('porch', detail, building, op['field'], op.get('value'), ha_catalogue)
            return
    if op.get('field') in ('gutter', 'gutter_ack'):
        field = op['field']
        if field == 'gutter' and type(op.get('value')) is not bool:
            raise Refused('Choose a boolean gutter flag.')
        if field == 'gutter_ack' and not twin_plan._gutter_ack(op.get('value')):
            raise Refused('Choose gutter flags: ' + '|'.join(sorted(twin_plan.GUTTER_FLAGS)) + '.')
        pid = op.get('id')
        piece = next((p for p in building.get('porches_detail', []) if p.get('id') == pid), None)
        if piece is None:
            room = next((r for r in building['rooms'] if r['id'] == pid and r.get('kind') == 'porch'), None)
            if room is not None:
                _porch_detail(building, room)
                piece = _find(building, 'porches_detail', pid)
        if piece is None:
            raise Refused('Choose a porch; for a roof or awning use set_roof_edge with its edge.')
        if field == 'gutter' and piece.get('gutter', False) != op['value']:
            piece.pop('gutter_ack', None)
        piece[field] = deepcopy(op['value'])
        if actor == 'person':
            _person(piece)
        return
    if op.get('field') == 'flag_ok':
        value = op.get('value')
        flags = building.get('flags', [])
        index = value.get('index') if isinstance(value, dict) else None
        text = value.get('text') if isinstance(value, dict) else None
        if (type(index) is not int or not 0 <= index < len(flags)
                or not isinstance(text, str) or flags[index].get('text') != text
                or 'flag' in value and value['flag'] != flags[index]):
            raise Refused('That check has changed. Open it again.')
        flag = flags.pop(index)
        piece = next((p for name in ('openings', 'anchors', 'items', 'devices', 'dormers')
                      for p in building.get(name, []) if p['id'] == flag.get('piece')), None)
        if piece is not None and roofs.is_dormer_loss(flag, piece['id']):
            roofs.clear_dormer_loss(building, piece['id'])
        if (text == twin_model.NOT_CLOSED or piece is not None
                and text in (*hosts._texts(piece), *roofs.DORMER_LOSS_TEXTS)):
            if flag not in building.setdefault('checked_flags', []):
                building['checked_flags'].append(deepcopy(flag))
        return
    kind, piece = _piece(building, op.get('id'))
    from services import twin_objects
    if (kind == 'item' or kind == 'anchor' and not piece.get('device')) and op.get('field') in twin_objects.fields(piece):
        twin_objects.update(piece, {op['field']: op.get('value')}, plan=model)
        if kind == 'anchor' and (reason := twin_model.equipment_error(piece)):
            raise Refused(reason)
        return
    if kind == 'opening' and op.get('field') in twin_objects.SCHEMA['opening']:
        twin_objects.update(piece, {op['field']: op.get('value')}, opening=True)
        return
    if kind == 'anchor' and piece.get('kind') in ('charger', 'parking'):
        allowed = ('name', 'power', 'car') if piece['kind'] == 'charger' else ('name', 'car', 'rotation', 'width', 'depth')
        if op.get('field') in allowed:
            piece[op['field']] = deepcopy(op.get('value'))
            reason = twin_model.equipment_error(piece)
            if reason:
                raise Refused(reason)
            return
    if kind == 'roof':
        if op.get('field') == 'plate':
            # A vertical translation preserves every plane and authored edge.
            # Converting through one rectangle loses that contract on compound
            # roofs (and needlessly rewrites asymmetric edge pitches).
            value = _positive(op.get('value'))
            if value == piece.get('plate'):
                raise Refused('Nothing changed')
            piece['plate'] = value
            if actor == 'person':
                _person(piece)
            return
        # Reuse the established field validation and window-bearing gable guard,
        # then translate the section's changed planes back to its area edges.
        flat = twin_model_bridge.flatten({'buildings': [building]})['buildings'][0]
        sections = roofs.to_sections(piece)
        if len(sections) != 1:
            raise Refused('Choose an edge to change this roof.')
        section = next(s for s in flat['roof']['sections'] if s['id'] == sections[0]['id'])
        twin_edit._set(kind, section, flat, op.get('field'), op.get('value'))
        updated = roofs.from_section(section)
        for key in ('kind', 'pitch', 'ridge', 'low_side', 'pitch_source', 'plate', 'overhang', 'gable_ends', 'gambrel'):
            if key in updated:
                piece[key] = updated[key]
            else:
                piece.pop(key, None)
        for target_index, source_index in edge_pairs(piece, updated):
            old, new = piece['edges'][source_index], updated['edges'][target_index]
            # Form edits retain authored attachments and their start-point
            # offsets; the section's offsets use canonical rectangle corners.
            old.update({k: v for k, v in new.items() if k not in (
                'gutter', 'downspouts', 'overhang_ft', 'wall', 'wall_offset', 'wall_along_offset')})
            if old.get('gutter') and old['setting'] != 'sloped':
                raise Refused('Remove the gutter before changing that edge to a gable or clipped edge.')
        if op.get('field') == 'overhang' and piece.get('roof_group'):
            _porch_group_overhang(building, piece['roof_group'], piece['overhang'])
        return
    flat = twin_model_bridge.flatten({'buildings': [building]})['buildings'][0]
    collection = {'wall': 'walls', 'opening': 'openings', 'room': 'rooms', 'level': 'levels'}.get(kind)
    checked = next((p for p in flat.get(collection, []) if p['id'] == piece['id']), None) if collection else flat
    if checked is None:
        raise Refused('That piece is missing.')
    twin_edit._set(kind, checked, flat, op.get('field'), op.get('value'), ha_catalogue)
    if kind == 'level' and op.get('field') == 'cladding_split':
        piece['materials'] = deepcopy(checked.get('materials', {}))
        return
    if op['field'] in checked:
        piece[op['field']] = deepcopy(checked[op['field']])
    else:
        piece.pop(op['field'], None)
    if kind == 'room' and op['field'] == 'floor_offset_ft':
        for collection in ('items', 'anchors', 'devices'):
            for hosted in building.get(collection, []):
                if hosted.get('host', {}).get('floor') == piece['id'] and 'position' in hosted:
                    hosted['position'] = hosts.world_point(building, hosted['host'], hosted.get('offset', 0))
    if kind == 'building' and op['field'] in ('position', 'rotation'):
        from services.twin_place import clear_lot_tie_shift

        piece['position_from'] = 'person'
        clear_lot_tie_shift(piece)
    if kind == 'opening':
        for field in ('unit_widths', 'unit_types', 'transom'):
            if field in checked:
                piece[field] = deepcopy(checked[field])
            else:
                piece.pop(field, None)
        if op['field'] == 'kind' and piece['kind'] != 'window':
            for field in ('shutters', 'window_type', 'grille', 'grille_rows', 'grille_cols', 'unit_widths', 'unit_types', 'transom'):
                piece.pop(field, None)
        _opening(building, piece)


def _material(building, op, model=None):
    target, material = op.get('target'), op.get('material')
    if not isinstance(target, dict):
        raise Refused('Choose a surface for the material.')
    if 'site' in target:
        from services.twin_site_shapes import SITE_ROLES
        allowed = SITE_ROLES
        if target.get('site') is not True or target.get('role') not in allowed or model is None:
            raise Refused('Choose a surface for the material.')
    from services.twin_library import normalize_material_slot
    try:
        material = normalize_material_slot(material)
    except ValueError as error:
        raise Refused(str(error)) from error
    if material and 'color' in material and (target.get('role') == 'support' or 'roof' in target and target.get('part') == 'support'):
        import re
        if not re.fullmatch(r'#[0-9a-fA-F]{6}', material['color']):
            raise Refused('Choose a support tint as a six-digit hex color.')
    if 'site' in target:
        container, key = model.setdefault('materials', {}), target['role']
    elif any(kind in target for kind in ('opening', 'porch', 'stair', 'item')):
        from services.twin_surface_kinds import ITEM_PARTS
        kind = next(k for k in ('opening', 'porch', 'stair', 'item') if k in target)
        if target.get('part') not in ITEM_PARTS['fixture' if kind == 'item' else kind]:
            raise Refused('Choose a surface for the material.')
        collection = {'opening': 'openings', 'porch': 'porches_detail', 'stair': 'stairs', 'item': 'items'}[kind]
        # A hand-drawn porch room has no draft detail yet. Store its override
        # on the same detail that flatten would otherwise synthesize.
        if kind == 'porch' and not any(p['id'] == target[kind] for p in building.get(collection, [])):
            room = _find(building, 'rooms', target[kind])
            if room.get('kind') != 'porch':
                raise Refused('Choose a surface for the material.')
            level = _find(building, 'levels', room['level'])
            building.setdefault(collection, []).append({'id': room['id'], 'polygon': deepcopy(room['polygon']),
                'level': room['level'], 'floor': level['elevation'], 'columns': []})
        owner = _find(building, collection, target[kind])
        if kind == 'item' and 'rect' not in owner:
            raise Refused('Choose a surface for the material.')
        container, key = owner.setdefault('materials', {}), target['part']
    elif 'wall' in target and target.get('side') in ('left', 'right'):
        owner = _find(building, 'walls', target['wall'])
        container, key = owner.setdefault('faces', {}), target['side']
    elif 'room' in target and target.get('surface') in ('floor', 'ceiling', 'walls'):
        owner = _find(building, 'rooms', target['room'])
        container = owner
        key = {'floor': 'floor_material', 'ceiling': 'ceiling_material',
               'walls': 'wall_material'}[target['surface']]
    elif 'roof' in target:
        owner = _find(building, 'roofs', target['roof'])
        if 'part' in target:
            from services.twin_surface_kinds import ITEM_PARTS
            if target['part'] not in ITEM_PARTS['roof']:
                raise Refused('Choose a surface for the material.')
            container, key = owner.setdefault('materials', {}), target['part']
        elif 'plane' in target:
            plane = target['plane']
            if type(plane) is not int or not 0 <= plane < len(owner['edges']):
                raise Refused('Choose a roof area edge for the plane material.')
            container, key = owner.setdefault('plane_materials', {}), str(plane)
        else:
            container, key = owner, 'material'
    elif 'dormer' in target:
        owner = _find(building, 'dormers', target['dormer'])
        container, key = owner, 'material'
    elif ('level' in target or target.get('building') == building['id']) and target.get('role'):
        owner = _find(building, 'levels', target['level']) if 'level' in target else building
        container, key = owner.setdefault('materials', {}), _text(target['role'])
    else:
        raise Refused('Choose a surface for the material.')
    if material is None:
        container.pop(key, None)
        if 'part' in target and not container:
            owner.pop('materials', None)
        if 'plane' in target and not container:
            owner.pop('plane_materials', None)
    else:
        container[key] = deepcopy(material)


def _proposal(building, op):
    proposal = _find(building, 'proposals', op.get('id'))
    if op['op'] == 'accept_proposal':
        collection = {'wall': 'walls', 'opening': 'openings', 'roof': 'roofs',
                      'room': 'rooms', 'anchor': 'anchors', 'item': 'items',
                      'dormer': 'dormers'}.get(proposal.get('kind'))
        if collection is None:
            raise Refused('This proposal cannot be accepted.')
        piece = deepcopy(proposal['piece'])
        if collection == 'roofs':
            carry_fields(_find(building, collection, proposal['against']), piece, overwrite=True)
        # Retain the live identity so its hosted pieces keep their references.
        piece.update(id=proposal['against'], state='settled')
        _person(piece)
        if collection == 'walls' and 'from' in piece and 'to' in piece:
            piece['joints'] = [_joint(building, piece['level'], piece[key])['id'] for key in ('from', 'to')]
            piece.pop('from', None)
            piece.pop('to', None)
        building[collection] = [p for p in building[collection] if p['id'] != proposal['against']] + [piece]
    building['proposals'].remove(proposal)


def _auto_stair_geometry(building):
    from services.twin_stairs import stair_width_levels
    touched = set().union(*(stair_width_levels(building, s) for s in building.get('stairs', [])
                            if s.get('width_auto') and s.get('state', 'settled') == 'settled'))
    return {level: {key: [p for p in building.get(key, [])
                         if (p.get('id') if key == 'levels' else p.get('level')) == level]
                    for key in ('walls', 'joints', 'levels')} for level in touched}


def _refit_auto_stairs(building, changed_levels):
    """Follow final wall geometry inside this operation, keeping invalid fits untouched."""
    from services.twin_stairs import fit_stair_width, stacking_problem, stair_width_levels
    changed = False
    for stair in building.get('stairs', []):
        if (not stair.get('width_auto') or stair.get('state', 'settled') != 'settled'
                or not stair_width_levels(building, stair).intersection(changed_levels)):
            continue
        fit = fit_stair_width(building, stair)
        if not fit:
            continue
        before = deepcopy(stair)
        previous = {'stairs': [before if s is stair else s for s in building['stairs']],
                    'levels': building['levels']}
        try:
            # Reuse the same range, path and pitch checks as an explicit stair edit.
            _more(building, {'op': 'update_stair', 'id': stair['id'], 'width_auto': True}, _stair_fit=fit)
            if reason := stacking_problem(building, previous):
                raise Refused(reason)
            changed = True
        except (Refused, ValueError):
            stair.clear()
            stair.update(before)
    return changed


def _more(building, op, ha_catalogue=None, *, model=None, actor='person', _stair_fit=None):
    kind = op['op']
    if kind in ('add_stair', 'update_stair'):
        from services.twin_stairs import (RAILING_DEFAULTS, stair_railing, stair_path_shape_problem,
                                          stair_path_problem, move_stair_path, PATH_DRAG,
                                          fit_stair_width, AUTO_PATH)
        adding = kind == 'add_stair'
        piece = ({'id': _id(building, 'stair'), 'width': 3, 'style': 'closed', 'opening': 'headroom', 'rail': 'both',
                  'railing': dict(RAILING_DEFAULTS)}
                 if adding else _find(building, 'stairs', op.get('id')))
        before = deepcopy(piece)
        auto = piece.get('width_auto', False)
        if 'width' in op:
            auto = op['width'] == 'auto' or op.get('width_auto') is True
        if 'width_auto' in op:
            auto = op['width_auto'] is True
        for field in ('level', 'from', 'to', 'width', 'to_level', 'rise_to', 'style', 'rail', 'ceiling', 'opening', 'railing'):
            if field in op:
                piece[field] = deepcopy(op[field])
        if piece.get('width') == 'auto':
            piece['width'] = before['width']
        if auto:
            piece['width_auto'] = True
        else:
            piece.pop('width_auto', None)
        if 'path' in op:
            if op['path'] is None:
                piece.pop('path', None)
            else:
                if reason := stair_path_shape_problem(op['path']):
                    raise Refused(reason)
                path = [_point(p) for p in op['path']]
                piece['from'], piece['to'] = path[0], path[-1]
                if len(path) >= 3:
                    piece['path'] = path
                else:
                    piece.pop('path', None)
        level = _find(building, 'levels', piece.get('level'))
        piece['from'], piece['to'] = _point(piece.get('from')), _point(piece.get('to'))
        if 'path' not in op and before.get('path') and ('from' in op or 'to' in op):
            path = move_stair_path(before, piece['from'], piece['to'])
            if path is None:
                raise Refused(PATH_DRAG)
            piece['path'] = path
            piece['from'], piece['to'] = path[0], path[-1]
        if piece.get('width_auto') and piece.get('path'):
            if not adding and 'path' in op and not any(k in op for k in ('width', 'width_auto')):
                piece.pop('width_auto')
            else:
                raise Refused(AUTO_PATH)
        if 'rise_to' in op and 'to_level' not in op:
            piece.pop('to_level', None)
        if 'to_level' in piece:
            target = next((l for l in building['levels'] if l['id'] == piece['to_level']), None)
            if target is None or target['elevation'] <= level['elevation']:
                raise Refused('Choose a To level that exists above the starting level.')
            piece['rise_to'] = target['elevation']
        rise = _number(piece.get('rise_to')) - level['elevation']
        if rise <= 0:
            raise Refused('The stair must reach above its starting level.')
        piece['width'] = _number(piece['width'])
        if piece.get('width_auto'):
            piece.update((_stair_fit if _stair_fit is not None else fit_stair_width(building, piece)) or {})
        if not 2 <= piece['width'] <= 8:
            raise Refused('Choose a stair width from 2 to 8 ft.')
        run = math.dist(piece['from'], piece['to'])
        piece['risers'] = math.ceil(rise / (7.5 / 12))
        if piece.get('path'):
            if reason := stair_path_problem(piece, level['elevation']):
                raise Refused(reason)
        elif rise > run + _EPS:
            raise Refused('Make the stair longer (maximum pitch is 45 degrees).')
        elif rise < run * math.tan(math.radians(20)) - _EPS:
            raise Refused('Make the stair shorter (minimum pitch is 20 degrees).')
        if piece.get('style', 'solid') not in ('solid', 'closed', 'open'):
            raise Refused('Choose solid, closed or open stairs.')
        if piece.get('rail', 'none') not in ('none', 'left', 'right', 'both'):
            raise Refused('Choose rails: none, left, right or both.')
        if piece.get('ceiling', 'flat') not in ('flat', 'sloped'):
            raise Refused('Choose a flat or sloped stair ceiling.')
        if piece.get('path') and piece.get('ceiling') == 'sloped':
            raise Refused('Sloped stair ceilings work on straight stairs only.')
        if piece.get('ceiling') == 'flat':
            piece.pop('ceiling')
        if piece.get('opening', 'full') not in ('full', 'headroom'):
            raise Refused('Choose a full or head-clearance opening.')
        if piece.get('opening') == 'full':
            piece.pop('opening')
        if 'railing' in piece:
            if piece['railing'] is None:
                piece.pop('railing')
            else:
                try:
                    piece['railing'] = stair_railing(piece['railing'])
                except ValueError as exc:
                    raise Refused(str(exc)) from exc
        piece['state'] = 'settled'
        if adding:
            building.setdefault('stairs', []).append(piece)
        return 'Added the stair.' if adding else 'Updated the stair.'
    if kind in ('add_solar_zone', 'update_solar_zone'):
        from services import twin_solar
        if kind == 'add_solar_zone':
            piece = {'id': _id(building, 'solar_zone'), 'kind': 'solar_zone',
                     'state': 'settled', **deepcopy(twin_solar.DEFAULTS)}
            building.setdefault('solar_zones', []).append(piece)
        else:
            piece = _find(building, 'solar_zones', op.get('id'))
        for field in ('roof', 'plane', 'rect', *twin_solar.DEFAULTS):
            if field in op:
                piece[field] = deepcopy(op[field])
        reason = twin_solar.error(building, piece, building['solar_zones'])
        if reason:
            raise Refused(reason)
        piece['state'] = 'settled'
        return 'Added the solar zone.' if kind == 'add_solar_zone' else 'Updated the solar zone.'
    elif kind == 'add_equipment':
        if op.get('kind') not in ('meter', 'electric_panel', 'charger', 'parking'):
            raise Refused('Choose a meter, electric panel, charger or parking spot.')
        host = op.get('host')
        if op['kind'] != 'parking' and (not isinstance(host, dict) or 'wall' not in host):
            raise Refused('Choose a wall for the equipment.')
        piece = {'id': _create_id(building, 'anchor', op), 'kind': op['kind'], 'offset': 0,
                 'state': 'settled', 'device': None}
        piece.update(_placement_angles(op))
        for field in (('name', 'power', 'car') if op['kind'] == 'charger' else ('name', 'car', 'rotation', 'width', 'depth') if op['kind'] == 'parking' else ()):
            if field in op:
                piece[field] = deepcopy(op[field])
        piece['host'] = deepcopy(host)
        reason = twin_model.equipment_error(piece)
        if reason:
            raise Refused(reason)
        building['anchors'].append(piece)
        _rehost(building, piece, host)
        if op.get('device'):
            _placement_device(model, op, ha_catalogue)
            _place_device(model,
                          {'device': op['device'], 'building': building['id'], 'anchor': piece['id']}, actor)
        return 'Added the ' + op['kind'].replace('_', ' ') + '.'
    elif kind == 'add_opening':
        from services.twin_edit import _OPENING_KINDS
        wall = _find(building, 'walls', op.get('wall'))
        if op.get('kind') not in _OPENING_KINDS or wall.get('kind') == 'separator':
            raise Refused('Choose an opening kind and a solid wall.')
        line = hosts._line(hosts.snapshot(building), {'wall': wall['id']})
        if line is None:
            raise Refused('Choose a solid wall.')
        length = math.dist(*line)
        if length < .5:
            raise Refused('Choose a wall at least 0.5 ft long.')
        default_width = min(4 if op['kind'] == 'window' else 3, length)
        height = wall.get('height', _find(building, 'levels', wall['level'])['ceiling'])
        piece = {'id': _create_id(building, 'opening', op), 'wall': wall['id'], 'kind': op['kind'],
                 'at': _number(op.get('at')), 'width': _positive(op.get('width', default_width)),
                 'sill': _number(op.get('sill', min(2, height / 3) if op['kind'] == 'window' else 0)),
                 'head': _positive(op.get('head', min(7, height))), 'state': 'settled'}
        from services import twin_objects
        if 'panels' in op:
            piece['panels'] = twin_objects.opening_panels(piece, op['panels'])
        extra = {k: op[k] for k in twin_objects.SCHEMA['opening'] if k in op}
        if extra:
            twin_objects.update(piece, extra, opening=True, new_copy=True)
        building['openings'].append(piece)
        noun = {'slider': 'sliding door', 'bifold': 'folding door', 'garage': 'garage door',
                'passage': 'passage'}.get(op['kind'], op['kind'])
        if piece['width'] > length + _EPS:
            raise Refused(f'The {noun} does not fit on that wall there. Pick a longer stretch of wall.')
        try:
            _rehost(building, piece, piece, True)
        except Refused as exc:
            if 'outside the wall span' in str(exc):
                raise Refused(f'The {noun} does not fit on that wall there. Pick a longer stretch of wall.') from exc
            raise
        _opening_clear(building, piece, noun)
        if not isinstance(op.get('materials', {}), dict):
            raise Refused('Choose opening material slots.')
        for part, material in op.get('materials', {}).items():
            _material(building, {'target': {'opening': piece['id'], 'part': part}, 'material': material})
    elif kind in ('add_anchor', 'add_item'):
        collection = 'anchors' if kind == 'add_anchor' else 'items'
        piece = {'id': _create_id(building, collection[:-1], op), 'state': 'settled'}
        if kind == 'add_anchor':
            if op.get('kind') not in ('light', 'switch', 'outlet', 'fan', 'camera', 'sensor'):
                raise Refused('Choose an anchor kind.')
            piece.update(kind=op['kind'], offset=0, device=None)
            piece.update(_placement_angles(op))
            if 'offset' in op:
                piece['offset'] = _number(op['offset'])
            if 'name' in op:
                piece['name'] = _text(op['name'])
        else:
            piece.update(asset=_text(op.get('asset')), rotation=_number(op.get('rotation', 0)) % 360,
                         scale=_item_scale(op.get('scale', 1)))
        from services import twin_objects
        if kind in ('add_item', 'add_anchor'):
            keys = ((*twin_objects.fields({**piece, 'object_kind': op.get('object_kind', 'furniture')}), 'object_kind')
                    if kind == 'add_item' else ('mirror_x', 'mirror_y'))
            extra = {k: op[k] for k in keys if k in op}
            if extra:
                twin_objects.update(piece, extra, new_copy=True, plan=model)
            if kind == 'add_item' and piece['asset'].startswith('import-'):
                from services import twin_imports
                if not twin_imports.get(piece['asset']):
                    raise Refused('Choose an imported model from the library.')
            twin_objects.validate_builtin(piece)
        building[collection].append(piece)
        _rehost(building, piece, op.get('host'))
        if kind == 'add_anchor' and op.get('device'):
            # A cut anchor is restored at its original identity. Use the same
            # binding validator and uniqueness path as the existing hand action.
            _placement_device(model, op, ha_catalogue)
            _place_device(model,
                          {'device': op['device'], 'building': building['id'], 'anchor': piece['id']}, actor)
    elif kind in ('move_hosted', 'resize_opening'):
        piece_kind, piece = _piece(building, op.get('id'))
        if piece_kind not in ('opening', 'anchor', 'item') or (kind == 'resize_opening' and piece_kind != 'opening'):
            raise Refused('Choose a hosted piece.')
        opening = piece_kind == 'opening'
        old_width = piece.get('width')
        host = deepcopy(op.get('host', hosts._host(piece, opening)))
        if not isinstance(host, dict):
            raise Refused('Choose a host surface.')
        for field in ('at', 'z'):
            if field in op:
                host[field] = _number(op[field])
        for field in (('width', 'sill', 'head') if opening else ('offset',)):
            if field in op:
                piece[field] = _positive(op[field]) if field in ('width', 'head') else _number(op[field])
        if opening:
            from services.twin_window_packages import rescale, validate
            rescale(piece, old_width)
            validate(piece)
        _rehost(building, piece, host, opening)
    elif kind == 'set_roof_support':
        roof = _find(building, 'roofs', op.get('id'))
        if _already_walled(roof, op):
            return 'This roof already has walls.'
        from services.twin_model_supports import validate_edit, support_points, _SIZES
        validate_edit(roof, building, op, Refused)
        previous_support = deepcopy(roof.get('support', {}))
        was_supported = is_supported(roof)
        if not was_supported and op.get('support', {}).get('kind') not in (None, 'walls'):
            roof['wall_attachments'] = {str(i): {k:deepcopy(e[k]) for k in ('wall','wall_offset') if k in e}
                                        for i,e in enumerate(roof['edges'])}
        remaining = support_points(roof) if is_supported(roof) else []
        if 'support' in op:
            if not isinstance(op['support'], dict):
                raise Refused('Choose roof support settings.')
            roof['support'] = {**roof.get('support', {}), **deepcopy(op['support'])}
            if 'count' in roof['support']:
                roof['support']['count'] = int(roof['support']['count'])
            new = roof['support']
            old_kind, new_kind = previous_support.get('kind'), new.get('kind')
            if old_kind != new_kind and new_kind in _SIZES and 'size_ft' not in op['support'] and previous_support.get('size_ft') == _SIZES.get(old_kind):
                new['size_ft'] = _SIZES[new_kind]
            if old_kind != new_kind and 'style' not in op['support']:
                new.pop('style', None)
            if new.get('count', 2) < previous_support.get('count', 2):
                new['at'] = {str(i): p['at'] for i, p in enumerate(remaining[:new['count']])}
            if new_kind == 'walls':
                attachments = roof.pop('wall_attachments', None)
                for field in ('support', 'host', 'thickness_ft', 'fascia', 'ends', 'underside'):
                    roof.pop(field, None)
                for edge in roof['edges']:
                    for key in ('wall', 'wall_offset', 'wall_along_offset'):
                        edge.pop(key, None)
                if attachments is None:
                    roof.update(roofs.attach_edges(roof, building['walls'], building['joints']))
                else:
                    for i, edge in enumerate(roof['edges']):
                        saved = attachments.get(str(i), {})
                        wall = next((w for w in building['walls'] if w['id'] == saved.get('wall')), None)
                        if wall:
                            a, b = roofs._segments(roof['area'])[i]
                            axis = 0 if abs(a[0]-b[0]) <= _EPS else 1
                            joints = {j['id']:j['at'] for j in building['joints']}
                            start = joints[wall['joints'][0]]
                            end = joints[wall['joints'][1]]
                            from services.twin_model_supports import wall_axis
                            if wall_axis(start, end) != axis:
                                continue  # An edited edge must not inherit a perpendicular wall.
                            edge.update(wall=wall['id'],wall_offset=a[axis]-start[axis])
        if 'at' in op:
            if not isinstance(roof.get('support'), dict) or not isinstance(op['at'], dict):
                raise Refused('Choose support points on a supported roof.')
            roof['support']['at'] = {**roof['support'].get('at', {}), **deepcopy(op['at'])} if op['at'] else {}
        for field in ('thickness_ft', 'fascia'):
            if field in op:
                roof[field] = deepcopy(op[field])
        if 'ends' in op:
            ends = roof.setdefault('ends', {})
            for edge, value in op['ends'].items():
                if value == 'open': ends.pop(edge, None)
                else: ends[edge] = value
            if not ends: roof.pop('ends', None)
        if 'underside' in op:
            roof['underside'] = deepcopy(op['underside'])
        if 'host' in op:
            indices = {h['edge'] for h in (roof.get('host'), op['host']) if isinstance(h, dict)}
            for index in indices:
                edge = roof['edges'][index]
                for key in ('wall', 'wall_offset', 'wall_along_offset'):
                    edge.pop(key, None)
            roof.pop('host', None)
            if op['host'] is not None:
                roof['host'] = deepcopy(op['host'])
        if op.get('support', {}).get('kind') == 'walls':
            roof.pop('thickness_ft', None)
            roof.pop('fascia', None)
    elif kind == 'move_roof':
        roof = _find(building, 'roofs', op.get('id'))
        by = op.get('by')
        if not isinstance(by, (list, tuple)) or len(by) != 2:
            raise Refused('Move the roof by two distances in feet.')
        by = [_number(v) for v in by]
        for point in roof['area']:
            point[:] = [point[i] + by[i] for i in (0, 1)]
        for point in roof.get('support', {}).get('at', {}).values():
            point[:] = [point[i] + by[i] for i in (0, 1)]
        if roof.get('roof_frame'):
            point = roof['roof_frame']['origin']
            point[:] = [point[i] + by[i] for i in (0, 1)]
        for index, edge in enumerate(roof['edges']):
            a, b = roofs._segments(roof['area'])[index]
            axis = 0 if abs(a[0]-b[0]) <= _EPS else 1
            for key, coordinate in (('wall_offset', axis), ('wall_along_offset', 1-axis)):
                if key in edge:
                    edge[key] += by[coordinate]
        # The ordinary solar refit below carries its panels, and gutter
        # fractions stay attached to the translated edges without edits.
    elif kind in ('draw_roof', 'roof_over'):
        level = max(building['levels'], key=lambda l: l['elevation'])
        if kind == 'roof_over':
            ids = op.get('rooms')
            if ids is None:
                polygons = [r['polygon'] for r in building['rooms']
                            if r['level'] == level['id'] and r.get('state') != 'ghost']
                area = _union(polygons)
            else:
                if not isinstance(ids, list) or not ids:
                    raise Refused('Choose rooms to roof over.')
                rooms = [_find(building, 'rooms', pid) for pid in ids]
                if len({r['level'] for r in rooms}) != 1:
                    raise Refused('Choose rooms on one floor.')
                level = _find(building, 'levels', rooms[0]['level'])
                area = _union([r['polygon'] for r in rooms])
        else:
            area = op.get('area')
            if 'level' in op:
                level = _find(building, 'levels', op['level'])
            elif 'plate' in op:
                plate = _number(op['plate'])
                candidates = [l for l in building['levels']
                              if l['elevation'] + .5 < plate <= l['elevation'] + l['ceiling'] + 2]
                if candidates:
                    level = max(candidates, key=lambda l: l['elevation'])
        pitch = _number(op.get('pitch', 6))
        if not 0 <= pitch <= 24:
            raise Refused('Choose a pitch from 0 to 24 in 12.')
        overhang = _number(op.get('overhang', 1))
        if not 0 <= overhang <= 4:
            raise Refused('Choose an overhang from 0 to 4 ft.')
        area = _roof_area(area)
        roof = {'id': _id(building, 'roof'), 'level': level['id'], 'area': area,
                'plate': _positive(op.get('plate', level['elevation'] + level['ceiling'])),
                'pitch': pitch, 'overhang': overhang, 'state': 'settled',
                'edges': [{'setting': 'sloped', 'pitch': pitch} for _ in area]}
        if kind == 'draw_roof':
            from services.twin_model_supports import validate_edit
            validate_edit(roof, building, op, Refused)
            for field in ('support', 'host', 'thickness_ft', 'fascia', 'roof_frame', 'ends', 'underside'):
                if field in op:
                    roof[field] = deepcopy(op[field])
            if isinstance(roof.get('support'), dict) and 'count' in roof['support']:
                roof['support']['count'] = int(roof['support']['count'])
            if 'ends' in roof:
                roof['ends'] = {edge:value for edge,value in roof['ends'].items() if value != 'open'}
                if not roof['ends']: roof.pop('ends')
        attached = roofs.attach_edges(roof, building['walls'], building['joints'])
        if kind == 'draw_roof' and 'ends' in op:
            validate_edit(attached, building, {'ends': op['ends']}, Refused)
        building['roofs'].append(attached)
    elif kind in ('set_roof_edge', 'move_roof_edge'):
        roof = _find(building, 'roofs', op.get('roof'))
        index = _edge_index(roof, op.get('edge'))
        edge = roof['edges'][index]
        if kind == 'set_roof_edge':
            setting = op.get('setting', edge['setting'])
            if (setting not in ('sloped', 'gable', 'clip')
                    or not any(k in op for k in ('setting', 'gutter', 'downspouts', 'gutter_ack'))):
                raise Refused('Choose a sloped, gable or clipped edge.')
            if 'gutter' in op and type(op['gutter']) is not bool:
                raise Refused('Choose a boolean gutter flag.')
            if op.get('gutter', edge.get('gutter', False)) and setting != 'sloped':
                raise Refused('Gutters need a sloped eave, not a gable or clipped edge.')
            if op.get('gutter') is True:
                probe = deepcopy(roof)
                probe['edges'][index]['setting'] = setting
                if index not in roofs.eave_edge_indices(probe):
                    raise Refused('Gutters need an eave; this edge has no eave.')
            if 'gutter_ack' in op:
                from services import twin_plan
                if not twin_plan._gutter_ack(op['gutter_ack']):
                    raise Refused('Choose gutter flags: ' + '|'.join(sorted(twin_plan.GUTTER_FLAGS)) + '.')
            if 'downspouts' in op and op['downspouts'] is not None:
                from services import twin_plan
                if not twin_plan._downspout_fractions(op['downspouts']):
                    raise Refused('Choose at most 8 downspouts: numbers or {at: fraction}, from 0 to 1.')
            if 'setting' in op and setting == 'sloped' and any(o.get('gable') == {'roof': roof['id'], 'edge': index}
                                                for o in building['openings']):
                raise Refused('A window sits in that gable; move or delete it first.')
            drainage_changed = any(k in op and op[k] != edge.get(k, False if k == 'gutter' else None)
                                   for k in ('gutter', 'downspouts'))
            if drainage_changed:
                edge.pop('gutter_ack', None)
            elif 'gutter_ack' in op:
                edge['gutter_ack'] = deepcopy(op['gutter_ack'])
            edge['setting'] = setting
            if 'gutter' in op:
                edge['gutter'] = op['gutter']
            if 'downspouts' in op:
                if op['downspouts'] is None:
                    edge.pop('downspouts', None)
                else:
                    edge['downspouts'] = deepcopy(op['downspouts'])
            for field in ('pitch', 'clip'):
                if field in op:
                    value = _number(op[field])
                    if value < 0 or (field == 'pitch' and value > 24):
                        raise Refused('Choose a valid roof pitch or clip height.')
                    edge[field] = value
        else:
            a, b = roofs._segments(roof['area'])[index]
            length = math.dist(a, b)
            orientation = sum(graph._cross(p, q) for p, q in roofs._segments(roof['area']))
            sign = 1 if orientation > 0 else -1
            by = _number(op.get('by'))
            delta = [sign * (b[1] - a[1]) / length * by, -sign * (b[0] - a[0]) / length * by]
            for point in (a, b):
                point[:] = [point[i] + delta[i] for i in (0, 1)]
            _roof_area(roof['area'])
            if op.get('detach'):
                edge.pop('wall', None)
                edge.pop('wall_offset', None)
                edge.pop('wall_along_offset', None)
                if roof.get('host', {}).get('edge') == index:
                    roof.pop('host', None)
            elif 'wall_offset' in edge:
                axis = 0 if abs(a[0] - b[0]) <= _EPS else 1
                edge['wall_offset'] += delta[axis]
            # An end edge can move the host's first corner. Refresh both
            # caches from the edited outline before follow_walls runs.
            host_index = roof.get('host', {}).get('edge')
            if is_supported(roof) and type(host_index) is int:
                host_edge = roof['edges'][host_index]
                ha, hb = roofs._segments(roof['area'])[host_index]
                host_axis = 0 if abs(ha[0]-hb[0]) <= _EPS else 1
                if host_index in (index, (index+1) % len(roof['area'])) and 'wall_along_offset' in host_edge:
                    host_edge['wall_along_offset'] += delta[1-host_axis]
    elif kind in ('add_dormer', 'move_dormer'):
        if kind == 'add_dormer':
            roof = _find(building, 'roofs', op.get('roof'))
            edge = _edge_index(roof, op.get('edge'))
            if roof['edges'][edge]['setting'] != 'sloped':
                raise Refused('Place the dormer on a sloping roof edge.')
            dormer = {'id': _id(building, 'dormer'), 'roof': roof['id'], 'edge': edge,
                      'at': _number(op.get('at')), 'width': _positive(op.get('width')),
                      'pitch': _positive(op.get('pitch')), 'state': 'settled'}
            if dormer['pitch'] > 24:
                raise Refused('Choose a pitch from 1 to 24 in 12.')
            building['dormers'].append(dormer)
        else:
            dormer = _find(building, 'dormers', op.get('id'))
            _find(building, 'roofs', dormer.get('roof'))
            for field in ('at', 'width'):
                if field in op:
                    dormer[field] = _positive(op[field]) if field == 'width' else _number(op[field])
    elif kind == 'add_level':
        building['levels'].append({'id': _id(building, 'level'), 'name': _text(op.get('name')),
                                    'elevation': _number(op.get('elevation')),
                                    'ceiling': _positive(op.get('ceiling')), 'state': 'settled'})
    elif kind in ('move_building', 'rotate_building'):
        from services.twin_place import clear_lot_tie_shift

        if kind == 'move_building':
            building['position'] = _point(op.get('to'))
        else:
            rotation = _number(op.get('rotation')) % 360
            if 'about' in op:
                about = _point(op['about'])
                angle = math.radians(rotation - building['rotation'])
                vector = [building['position'][i] - about[i] for i in (0, 1)]
                building['position'] = [about[0] + vector[0] * math.cos(angle) - vector[1] * math.sin(angle),
                                        about[1] + vector[0] * math.sin(angle) + vector[1] * math.cos(angle)]
            building['rotation'] = rotation
        building['position_from'] = 'person'
        clear_lot_tie_shift(building)
    elif kind == 'set':
        removed_shutters = False
        if op.get('field') == 'kind' and op.get('value') != 'window' and any(
                p['id'] == op.get('id') and p.get('shutters') for p in building.get('openings', [])):
            from services import twin_edit, twin_model_bridge
            flat = twin_model_bridge.flatten({'buildings': [building]})
            piece_kind, piece, flat_building, _ = twin_edit._find(flat, op.get('id'), building['id'])
            removed_shutters = piece_kind == 'opening' and op.get('value') != 'window' and bool(piece.get('shutters'))
            label = twin_edit._label(piece_kind, piece, flat_building)
        _set_field(building, op, ha_catalogue, actor=actor, model=model)
        if removed_shutters:
            return f"Set {label}'s kind to {twin_edit._value_words('kind', op['value'])} (shutters removed)."
    elif kind == 'set_material':
        _material(building, op)
    elif kind in ('accept_proposal', 'dismiss_proposal'):
        _proposal(building, op)
    if kind == 'set' and op.get('field') in ('gambrel', 'cladding_split', 'shutters', 'unit_widths', 'unit_types', 'transom'):
        from services import twin_edit, twin_model_bridge
        flat = twin_model_bridge.flatten({'buildings': [building]})
        piece_kind, piece, flat_building, _ = twin_edit._find(flat, op.get('id'), building['id'])
        value = piece.get(op['field'])
        if op['field'] == 'cladding_split':
            if piece_kind == 'level':
                value = piece.get('materials', {}).get('cladding_split')
            elif piece_kind == 'wall' and 'cladding_split' not in piece:
                value = {'inherit': True}
        return twin_edit._detail_summary(piece_kind, piece, flat_building, op['field'], value) + '.'
    if kind == 'set_roof_support':
        parts = []
        if any(k in op for k in ('support','at','host','thickness_ft','fascia')): parts.append('the roof supports')
        if 'ends' in op: parts.append('the roof ends')
        if 'underside' in op: parts.append('the ceiling underneath')
        return 'Changed ' + ' and '.join(parts or ['the roof']) + '.'
    return {'add_opening': 'Added the opening.', 'move_hosted': 'Moved the piece.',
            'resize_opening': 'Resized the opening.', 'add_anchor': 'Added the anchor.',
            'add_item': 'Added the item.', 'draw_roof': 'Drew the roof.', 'roof_over': 'Added the roof.',
            'move_roof': 'Moved the roof.',
            'set_roof_edge': 'Changed the roof edge.', 'move_roof_edge': 'Moved the roof edge.',
            'add_dormer': 'Added the dormer.', 'move_dormer': 'Moved the dormer.',
            'add_level': 'Added the floor.', 'move_building': 'Moved the building.',
            'rotate_building': 'Turned the building.', 'set': 'Changed the piece.',
            'set_material': 'Changed the material.', 'accept_proposal': 'Accepted the proposal.',
            'dismiss_proposal': 'Dismissed the proposal.'}[kind]


def _porch_detail(building, room):
    """The room owns its floor; the build's detail owns columns and screen."""
    from services import twin_porches
    room.setdefault('foundation', deepcopy(twin_porches.DEFAULT))
    details = building.setdefault('porches_detail', [])
    if not any(p['id'] == room['id'] for p in details):
        level = _find(building, 'levels', room['level'])
        details.append({'id': room['id'], 'name': room['name'], 'level': room['level'],
                        'polygon': deepcopy(room['polygon']), 'floor': level['elevation'],
                        'state': room.get('state', 'settled'), 'screened': False,
                        'columns': [{'at': list(p), 'size': .5, 'shape': 'square'}
                                    for p in room['polygon']]})
    if room.get('porch_materials'):
        detail = _find(building, 'porches_detail', room['id'])
        detail.setdefault('materials', {}).update(room.pop('porch_materials'))


_PORCH_UNSETTLED = 'A porch corner lands just off another corner or wall: end it on that corner or at least 1 ft away.'
_PORCH_CLIP_SIZE = 'Leave at least 4 ft of porch here, or end the drag at the wall.'
_PORCH_TURN = 'A porch that turns a corner takes a Shed or no roof.'
_PORCH_SHED_SHAPE = "This porch's shape is too irregular for a Shed. Choose None."
_PORCH_SHED_DEPTH = 'The sides of this porch differ too much in depth for one Shed. Choose None.'
_PORCH_ENCLOSED = 'Draw the porch without enclosing a room.'


def _porch_turns_corner(polygon, a, b, rooms, outside=None):
    """Refuse points behind the host or open backs/interior gaps on its line.

    The settled room sharing the host determines inward, independent of wall
    direction or room winding. Distances use a unit axis so EPS is in feet.
    Host-line edges need some outside-wall coverage with no interior gap;
    uncovered ends beyond the first/last covered stretch are allowed.
    Mirrored by porchTurnsCorner in editor/porch_snap.js.
    """
    length = math.dist(a, b)
    if length <= _EPS:
        return False
    axis = [(b[i] - a[i]) / length for i in (0, 1)]
    solid_rooms = [r['polygon'] for r in rooms if r.get('kind') != 'porch']
    for room in solid_rooms:
        winding = sum(graph._cross(c, d) for c, d in roofs._segments(room))
        for c, d in roofs._segments(room):
            if not _collinear_overlap(a, b, c, d):
                continue
            direction = sum(axis[i] * (d[i] - c[i]) for i in (0, 1))
            inward = 1 if winding * direction > 0 else -1
            if any(inward * graph._cross(axis, graph._delta(a, p)) > _EPS for p in polygon):
                return True
    if outside is None:
        outside = [edge for room in solid_rooms for edge in roofs._segments(room)]
    for c, d in roofs._segments(polygon):
        if any(abs(graph._cross(axis, graph._delta(a, p))) > _EPS for p in (c, d)):
            continue
        spans = sorted(ov for e, f in outside if (ov := _collinear_overlap(c, d, e, f)))
        if not spans:
            return True
        covered = spans[0][1]
        for lo, hi in spans[1:]:
            if lo > covered + _EPS:
                return True
            covered = max(covered, hi)
    return False


def _porch_shed_legs(polygon, rooms, outside):
    """Outward half-plane intersections, on the exact orthogonal cell grid.

    Cell area proves each intersection is one rectangle (including disconnected
    intersections); coverage proves no part of the porch is left unroofed.
    Mirrored by porchShedLegs in editor/porch_snap.js.
    """
    from services import twin_porch_clip as clip
    # Exact coordinates dedupe lines: room polygons use shared joint positions.
    lines = set()
    for room in rooms:
        if room.get('kind') == 'porch':
            continue
        winding = 1 if clip.signed(room['polygon']) > 0 else -1
        for c, d in roofs._segments(room['polygon']):
            axis = 0 if abs(c[0]-d[0]) <= _EPS else 1
            if abs(c[axis]-d[axis]) > _EPS:
                continue
            # Require the same stretch to be both outside wall and porch contact.
            for a, b in outside:
                if not _collinear_overlap(a, b, c, d):
                    continue
                for e, f in roofs._segments(polygon):
                    wall_span = _collinear_overlap(c, d, a, b)
                    porch_span = _collinear_overlap(c, d, e, f)
                    if porch_span and min(wall_span[1], porch_span[1])-max(wall_span[0], porch_span[0]) > _EPS:
                        normal = winding * (d[1]-c[1] if axis == 0 else c[0]-d[0])
                        lines.add((axis, c[axis], 1 if normal > 0 else -1))
    coordinates = [sorted({p[i] for p in polygon} | {line for axis,line,_ in lines if axis == i}) for i in (0,1)]
    cells = [(x,y,u,v) for x,u in zip(coordinates[0],coordinates[0][1:])
             for y,v in zip(coordinates[1],coordinates[1][1:])
             if clip.inside(polygon, [(x+u)/2,(y+v)/2])]
    legs = []
    for axis, line, away in sorted(lines):
        part = [r for r in cells if away*((r[axis]+r[axis+2])/2-line) > _EPS]
        if not part:
            raise Refused(_PORCH_SHED_SHAPE)
        rect = [min(r[0] for r in part),min(r[1] for r in part),max(r[2] for r in part),max(r[3] for r in part)]
        if abs(sum((r[2]-r[0])*(r[3]-r[1]) for r in part)-(rect[2]-rect[0])*(rect[3]-rect[1])) > _EPS:
            raise Refused(_PORCH_SHED_SHAPE)
        depth = rect[axis+2]-rect[axis]
        legs.append(dict(rect=rect, axis=axis, away=away, depth=depth))
    if len(legs) < 2 or any(not any(all(leg['rect'][i]-_EPS <= r[i] and r[i+2] <= leg['rect'][i+2]+_EPS
                                              for i in (0,1)) for leg in legs) for r in cells):
        raise Refused(_PORCH_SHED_SHAPE)
    deepest = max(leg['depth'] for leg in legs)
    for leg in legs:
        leg['pitch'] = 3 * deepest / leg['depth']
        if leg['pitch'] > 12 + _EPS:
            raise Refused(_PORCH_SHED_DEPTH)
    return legs


def _porch_group_overhang(building, group, overhang):
    """Keep grouped eaves on one drop; free rakes retain their record offset.

    Derived values carry their previous value so an authored edge override wins.
    A pitch/plate edit that breaks the hip leaves existing offsets untouched.
    """
    legs = []
    for record in building['roofs']:
        if record.get('roof_group') != group:
            continue
        sections = roofs.to_sections(record)
        if len(sections) != 1 or sections[0]['kind'] != 'shed':
            return
        section = sections[0]
        axis = 0 if section['low_side'][0] == 'x' else 1
        away = 1 if section['low_side'][1] == '1' else -1
        rect = section['rect']
        legs.append(dict(record=record, rect=rect, axis=axis, away=away,
                         pitch=section['pitch'], plate=section['plate'],
                         rise=section['pitch']*(rect[axis+2]-rect[axis])))
    if len(legs) < 2 or any(abs(leg['plate']-legs[0]['plate']) > _EPS
                            or abs(leg['rise']-legs[0]['rise']) > _EPS for leg in legs):
        return
    # Only an intact group shares its free-rake offset as well as its eave drop.
    for leg in legs:
        leg['record']['overhang'] = overhang
    min_pitch = min(leg['pitch'] for leg in legs)
    for leg in legs:
        record = leg['record']
        previous = record.get('derived_overhangs', {})
        derived = {}
        segments = roofs._segments(record['area'])
        winding = 1 if sum(graph._cross(c, d) for c,d in segments) > 0 else -1
        for index, (edge, (c,d)) in enumerate(zip(record['edges'], segments)):
            axis = 0 if abs(c[0]-d[0]) <= _EPS else 1
            normal = winding * (d[1]-c[1] if axis == 0 else c[0]-d[0])
            away = 1 if normal > 0 else -1
            eave_leg = None
            for other in legs:
                r = other['rect']
                eave = r[axis+(2 if away > 0 else 0)]
                if other['axis'] != axis or other['away'] != away:
                    continue
                if other is not leg:
                    # Only a rake on the actual adjoining eave in the common
                    # corner square, never the free end or a wall-side edge.
                    if leg['axis'] == axis or not all(
                            min(leg['rect'][i+2], r[i+2])-max(leg['rect'][i], r[i]) > _EPS
                            for i in (0,1)):
                        continue
                if abs(c[axis]-eave) <= _EPS and abs(d[axis]-eave) <= _EPS:
                    eave_leg = other
                    break
            key = str(index)
            if 'overhang_ft' in edge and (key not in previous
                    or abs(edge['overhang_ft']-previous[key]) > _EPS):
                continue
            if eave_leg:
                value = overhang * min_pitch / eave_leg['pitch']
                if abs(value-record['overhang']) > _EPS:
                    edge['overhang_ft'] = value
                    derived[key] = value
                    continue
            if key in previous:
                edge.pop('overhang_ft', None)
        if derived:
            record['derived_overhangs'] = derived
        else:
            record.pop('derived_overhangs', None)


def _snap_porch_corners(building, level_id, polygon):
    """Preview _joint's snap without creating joints; shared axes move together."""
    joints = [j['at'] for j in building['joints'] if j['level'] == level_id]
    positions = _positions(building, level_id)

    def target_at(point):
        candidates = [p for p in joints if math.dist(p, point) < 1]
        target = min(candidates, key=lambda p: math.dist(p, point)) if candidates else None
        if target is None:
            projections = []
            for wall in building['walls']:
                if wall['level'] != level_id or wall.get('state') in ('ghost', 'proposal'):
                    continue
                a, b = (positions[j] for j in wall['joints'])
                vector = graph._delta(a, b)
                length2 = sum(v * v for v in vector)
                if length2 <= _EPS:
                    continue
                t = sum((point[i] - a[i]) * vector[i] for i in (0, 1)) / length2
                projected = [a[i] + t * vector[i] for i in (0, 1)]
                distance = math.dist(point, projected)
                if 0 < t < 1 and distance < 1:
                    projections.append((distance, projected))
            if projections:
                target = min(projections, key=lambda row: row[0])[1]
                # _joint checks for an existing joint again after projecting.
                candidates = [p for p in joints if math.dist(p, target) < 1]
                if candidates:
                    target = min(candidates, key=lambda p: math.dist(p, target))
        return target

    for _ in range(4):
        targets = [target_at(p) for p in polygon]
        snapped = [list(p) for p in polygon]
        for axis in (0, 1):
            remaining = set(range(len(polygon)))
            for index, point in enumerate(polygon):
                if index not in remaining:
                    continue
                shared = [i for i in sorted(remaining) if abs(polygon[i][axis] - point[axis]) <= _EPS]
                remaining.difference_update(shared)
                candidates = [i for i in shared if targets[i] is not None]
                if candidates:
                    # An on-wall zero move must not discard the far corner's target.
                    moving = [i for i in candidates if abs(polygon[i][axis] - targets[i][axis]) > _EPS]
                    nearest = min(moving or candidates, key=lambda i: math.dist(polygon[i], targets[i]))
                    for i in shared:
                        snapped[i][axis] = targets[nearest][axis]
        polygon = snapped
        next_targets = [target_at(p) for p in polygon]
        if all(t is None or math.dist(p, t) <= _EPS for p, t in zip(polygon, next_targets)):
            break
    else:
        raise Refused(_PORCH_UNSETTLED)

    outline = []
    for point in snapped:
        if not outline or any(abs(point[i] - outline[-1][i]) > _EPS for i in (0, 1)):
            outline.append(point)
    if len(outline) > 1 and all(abs(outline[0][i] - outline[-1][i]) <= _EPS for i in (0, 1)):
        outline.pop()
    return outline


def _porch_outline(building, op):
    from services import twin_porch_clip as clip
    level = _find(building, 'levels', op.get('level'))
    polygon = op.get('polygon')
    if not isinstance(polygon, list) or len(polygon) < 3:
        raise Refused('Draw a closed porch with at least three corners.')
    polygon = [_point(p) for p in polygon]
    if polygon[0] == polygon[-1]:
        polygon.pop()
    if len({tuple(p) for p in polygon}) < 3:
        raise Refused('A porch needs at least 4 by 4 feet.')
    segments = roofs._segments(polygon)
    if (twin_model._area(polygon) <= _EPS
            or len({tuple(p) for p in polygon}) != len(polygon)
            or any(_intersection(a, b, c, d) is not None
                   or _collinear_overlap(a, b, c, d) is not None
                   for i, (a, b) in enumerate(segments)
                   for j, (c, d) in enumerate(segments) if j > i + 1 and (i, j) != (0, len(segments) - 1))):
        raise Refused('Draw a closed porch without crossing its edges.')
    positions = _positions(building, level['id'])
    outside = [w for w in building['walls'] if w['level'] == level['id'] and w.get('exterior')
               and w.get('kind') != 'separator' and w.get('state') not in ('ghost', 'proposal')]
    settled_rooms = [r for r in building['rooms'] if r['level'] == level['id']
                     and r.get('state') not in ('ghost', 'proposal')]
    rooms = [r['polygon'] for r in settled_rooms]
    outside_edges = [tuple(positions[j] for j in w['joints']) for w in outside]

    def contacts(poly):
        result = []
        for wall in outside:
            a, b = (positions[j] for j in wall['joints'])
            total = sum(ov[1]-ov[0] for c,d in roofs._segments(poly)
                        if (ov := _collinear_overlap(a,b,c,d)))
            if total > _EPS:
                result.append((total, wall))
        return result

    original = polygon
    clipped = any(twin_model._overlap(polygon, room) > _EPS for room in rooms)
    try:
        rings = clip.difference(polygon, rooms) if clipped else [polygon]
    except ValueError as exc:
        raise Refused(str(exc)) from exc
    holes = [r for r in rings if clip.signed(r) < 0] if clipped else []
    pieces = [r for r in rings if clip.signed(r) > 0] if clipped else rings
    candidates = []
    for piece in pieces:
        if any(clip.inside(piece, hole[0]) for hole in holes):
            raise Refused(_PORCH_ENCLOSED)
        # A clipped boundary is snapped only after room subtraction. Recheck
        # the difference so a nearby wall target cannot push it into a room.
        piece = clip.simplify(_snap_porch_corners(building, level['id'], clip.seam_points(piece, rooms)))
        if len(piece) < 3:
            continue
        if any(twin_model._overlap(piece, room) > _EPS for room in rooms):
            raise Refused(_PORCH_UNSETTLED)
        # Closing a sub-foot channel can split a U into separate pieces. Trace
        # the exposed boundary again, removing the collapsed connector first.
        for part in clip.difference(piece, []):
            if clip.signed(part) < 0:
                holes.append(part)
                continue
            for contact, wall in contacts(part):
                if op.get('host_wall') is None or wall['id'] == op['host_wall']:
                    candidates.append((contact, wall, part))
    if not candidates:
        # Keep the familiar small-drag refusal after a collapsing snap.
        snapped = _snap_porch_corners(building, level['id'], original)
        if len(snapped) < 3 or twin_model._area(snapped) <= _EPS:
            raise Refused('A porch needs at least 4 by 4 feet.')
        raise Refused('Draw the porch against an outside wall.')
    candidates.sort(key=lambda row: row[0], reverse=True)
    chosen = candidates[0]
    if op.get('host_wall') is None and op['roof'] != 'none':
        # A roof may change the host wall, but never the longest-contact piece.
        selected_part = chosen[2]
        chosen = next((row for row in candidates
                       if row[2] is selected_part
                       and not _porch_turns_corner(row[2], *(positions[j] for j in row[1]['joints']),
                                                  settled_rooms, outside_edges)), chosen)
    _, host, polygon = chosen
    if any(clip.inside(polygon, hole[0]) for hole in holes):
        raise Refused(_PORCH_ENCLOSED)
    if clip.signed(polygon) * clip.signed(original) < 0:
        polygon.reverse()
    start = min(range(len(polygon)), key=lambda i: math.dist(polygon[i], original[0]))
    polygon = polygon[start:] + polygon[:start]
    a, b = (positions[j] for j in host['joints'])
    if clip.too_thin(polygon, a, b):
        raise Refused(_PORCH_CLIP_SIZE if clipped or len(polygon) > 4 else 'A porch needs at least 4 by 4 feet.')
    legs = None
    if op['roof'] != 'none':
        if any(abs(c[0]-d[0]) > _EPS and abs(c[1]-d[1]) > _EPS for c,d in roofs._segments(polygon)):
            raise Refused('On an angled wall, choose None for the porch roof.')
        # Check the clipped outline before roof squaring. A perpendicular riser
        # alone is fine: steps, inside corners and facade-hosted bay U shapes.
        if _porch_turns_corner(polygon, a, b, settled_rooms, outside_edges):
            if op['roof'] == 'gable':
                raise Refused(_PORCH_TURN)
            legs = _porch_shed_legs(polygon, settled_rooms, outside_edges)
        polygon = _roof_area(polygon)
    return polygon, host, legs


def _site_op(model, op, actor, *, _batch_inplace=False, _allow_archived=False, _bed_notes=None):
    from services import twin_plan
    # Compose provenance depends only on the site. Do not copy the entire
    # connected wall/roof graph twice for every plant in a selection.
    before = None if _batch_inplace else {'site': deepcopy(model['site'])}
    words = 'Changed the site item.'
    name = op.get('list', 'beds' if op['op'] in _BED_OPS else None)
    if op['op'] in _BED_OPS and name != 'beds':
        raise Refused('Choose a planting bed.')
    if name not in ('planting', 'furniture', 'beds', 'hardscape', 'edges', 'pool', 'fire_pit', 'fireplaces', 'fence', 'yard_rooms', 'mow_zones') and not (name=='terraces' and op['op']=='delete_site_item'):
        raise Refused('Choose a yard item.')
    singleton = name in ('pool', 'fire_pit', 'fence') and not isinstance(model['site'].get(name), list)
    pieces = ([model['site'][name]] if model['site'].get(name) else []) if singleton else model['site'].setdefault(name, [])
    if op['op'] == 'add_site_shape':
        from services import twin_site_shapes
        if name == 'pool' and pieces:
            raise Refused('A pool already exists. Edit or delete it before drawing another.')
        try:
            if name == 'fireplaces' and 'elevation' in op:
                raise Refused('Outdoor fireplaces sit on the ground; they take no elevation.')
            # Outdoor fireplaces take rotation in create, so the lot check sees the rotated footprint.
            skip_create = {'op', 'list', 'id', 'materials', 'elevation', 'require_inside', *(('rotation',) if name != 'fireplaces' else ()), *(('plants',) if name == 'beds' else ())}
            piece, words = twin_site_shapes.create(name, {k: v for k, v in op.items() if k not in skip_create}, model['site'].get('lot'), require_inside=op.get('require_inside') is True)
            if 'materials' in op:
                twin_site_shapes.update(name, piece, {'materials': op['materials']}, model['site'].get('lot'))
            if 'rotation' in op and name != 'fireplaces':
                geometry = next((k for k in ('polygon', 'points', 'polyline') if k in piece), None)
                # The clipboard already translated the authored footprint. The
                # existing updater validates its dial without rotating it twice.
                twin_site_shapes.update(name, piece, {'rotation': op['rotation'],
                    **({geometry: piece[geometry]} if geometry else {})}, model['site'].get('lot'))
            if 'elevation' in op:
                piece['elevation'] = _number(op['elevation'])
            if name == 'beds' and op.get('plants') is not None:
                from services import twin_plant_mixes
                candidate = {'plants': deepcopy(op['plants'])}
                try:
                    twin_plant_mixes.get(candidate['plants'].get('mix') if isinstance(candidate['plants'], dict) else None)
                except (KeyError, ValueError, TypeError):
                    raise Refused('Choose a planting mix from the library.') from None
                plant_notes = []
                twin_plan._bed_plants(candidate, plant_notes)
                if plant_notes or 'plants' not in candidate:
                    raise Refused(' '.join(plant_notes) or 'Choose valid bed plants.')
                piece['plants'] = candidate['plants']
        except ValueError as exc:
            raise Refused(str(exc)) from exc
        if name == 'mow_zones':
            twin_site_shapes.validate_mower_link(piece, model)
        if name == 'fireplaces':
            from services import twin_yard_fireplaces as fires
            identity = op.get('id', fires.next_id(model['site']))
            check = {**piece, 'id': identity}
            if error := fires.record_error(check):
                raise Refused(error)
            piece['id'] = _create_id(model['site'], name, {**op, 'id': identity})
        else:
            piece['id'] = _create_id(model['site'], name, op)
        if actor == 'person':
            piece['src'] = {'person': True}
        if singleton and pieces:
            model['site'][name] = [*pieces, piece]
        elif singleton:
            model['site'][name] = piece
        else:
            pieces.append(piece)
    elif op['op'] == 'add_site_item':
        if name not in ('planting', 'furniture'):
            raise Refused('Add plants and furniture through the library.')
        asset = _text(op.get('asset'))
        piece = {'id': _create_id(model['site'], name, op), 'asset': asset}
        if 'host' in op:
            if name != 'furniture':
                raise Refused('Only furniture and lamps can hang on a yard piece.')
            from services.twin_piece_frames import resolve_piece_host
            try:
                host = resolve_piece_host(model, deepcopy(op['host']))
                reason = twin_model._host_error(host, model)
                if reason:
                    raise ValueError(reason)
                piece.update(host=host, at=hosts.world_point(model,host)[:2])
            except ValueError as exc:
                raise Refused(str(exc)) from exc
            if 'offset' in op:
                offset = _number(op['offset'])
                if not 0 <= offset <= 100:
                    raise Refused('Choose a distance from the surface from 0 to 100 feet.')
                piece['offset'] = offset
        else:
            piece['at'] = _point(op.get('at'))
        from services import twin_terrain
        if op.get('require_inside') is True and model['site'].get('lot') and not twin_terrain.inside(model['site']['lot'], piece['at']):
            raise Refused('The yard item must stay inside the lot.')
        if name == 'planting' and not asset.startswith('import-'):
            import hashlib
            shared_seed = 1000 + int.from_bytes(hashlib.sha256(piece['id'].encode()).digest()[:4], 'big') % 3
            from services import twin_library
            kit = twin_library.kit('modern_farmhouse')
            if asset in kit['shrubs']:
                piece.update(preset=asset, kind='shrub', height=4, seed=shared_seed)
            elif asset in kit['backdrop_trees'] + kit['specimen_trees']:
                piece.update(preset=asset, kind='tree', height=25, seed=shared_seed)
            else:
                from services import twin_plants
                try:
                    species = twin_plants.get(asset)
                except (KeyError, ValueError) as exc:
                    raise Refused('Choose a plant from the library.') from exc
                if species['archived'] and not _allow_archived:
                    raise Refused('Choose a plant from the library.')
                piece.update(species=asset, preset=species['base'], kind=species['kind'],
                             height=25 if species['kind'] == 'tree' else 4, seed=shared_seed)
        if actor == 'person':
            piece['src'] = {'person': True}
        from services import twin_objects, twin_imports
        if asset.startswith('import-') and not twin_imports.get(asset):
            raise Refused('Choose an imported model from the library.')
        extra = {k: op[k] for k in (*twin_objects.fields({**piece, 'object_kind': op.get('object_kind', 'plant' if name == 'planting' else 'furniture')}, name), 'object_kind') if k in op}
        if extra:
            twin_objects.update(piece, extra, name, new_copy=True, plan=model)
        twin_objects.validate_builtin(piece, name)
        if name == 'planting':
            for field in ('height', 'seed'):
                if field in op:
                    if field == 'height':
                        piece[field] = _positive(op[field])
                    else:
                        if type(op[field]) not in (int, float) or not math.isfinite(op[field]):
                            raise Refused('Choose a finite plant seed.')
                        piece[field] = op[field]
        pieces.append(piece)
    else:
        index = next((i for i, p in enumerate(pieces) if p.get('id') == op['id']), -1) if op.get('id') else op.get('index', 0 if singleton else None)
        if type(index) is not int or not 0 <= index < len(pieces):
            raise Refused('That site item is missing.')
        if op['op'] in _BED_OPS:
            piece = pieces[index]
            if op['op'] == 'make_bed_plants_editable':
                if not piece.get('plants', {}).get('mix'):
                    raise Refused('Choose a mix for this bed first.')
                entries = op.get('entries')
                if not isinstance(entries, list):
                    raise Refused('Send editable plants from the editor.')
                for entry in entries:
                    if not isinstance(entry, dict) or set(entry) - {'id', 'asset', 'at', 'height', 'scale', 'scale_axes', 'rotation', 'seed', 'elevation'}:
                        raise Refused('Choose plants from the library.')
                    # Reuse the entire hand-placement validator. Never trust a
                    # client-supplied preset, species, kind or source marker.
                    _site_op(model, {**entry, 'op': 'add_site_item', 'list': 'planting'}, actor,
                             _batch_inplace=True, _allow_archived=True)
                piece.pop('plants')
                words = f'Made {len(entries)} editable plants. The bed stops filling itself.'
            elif op['op'] == 'make_bed_plant_editable':
                if not piece.get('plants', {}).get('mix'):
                    raise Refused('Choose a mix for this bed first.')
                entry = op.get('entry')
                if not isinstance(entry, dict) or set(entry) - {'id', 'asset', 'at', 'height', 'scale', 'scale_axes', 'rotation', 'seed', 'elevation'}:
                    raise Refused('Choose plants from the library.')
                has_hole = op.get('hole') is not None
                has_pin = op.get('pin_index') is not None
                if has_hole == has_pin:
                    raise Refused('Choose either a hole or a moved plant to convert.')
                next_plants = deepcopy(piece['plants'])
                if has_pin:
                    pin_index = op['pin_index']
                    pins = list(next_plants.get('pins', []))
                    if type(pin_index) is not int or not 0 <= pin_index < len(pins):
                        raise Refused('That moved plant is missing.')
                    removed = pins.pop(pin_index)
                    next_plants['pins'] = pins
                    if removed.get('from') is not None:
                        next_plants['holes'] = [*next_plants.get('holes', []), deepcopy(removed['from'])]
                else:
                    next_plants['holes'] = [*next_plants.get('holes', []), deepcopy(op['hole'])]
                candidate = {'plants': next_plants}
                notes = []
                twin_plan._bed_plants(candidate, notes)
                if notes or 'plants' not in candidate:
                    raise Refused(' '.join(notes) or 'Choose valid bed plants.')
                _site_op(model, {**entry, 'op': 'add_site_item', 'list': 'planting'}, actor,
                         _batch_inplace=True, _allow_archived=True)
                piece['plants'] = candidate['plants']
                words = 'Made 1 editable plant.'
            elif op['op'] == 'remove_bed_plant':
                if not piece.get('plants', {}).get('mix'):
                    raise Refused('Choose a mix for this bed first.')
                from services import twin_terrain
                next_plants = deepcopy(piece['plants'])
                pins = list(next_plants.get('pins', []))
                key = op.get('key')
                pin_index = op.get('pin_index')
                if pin_index is None and isinstance(key, str) and key.startswith('pin:'):
                    try:
                        pin_index = int(key[4:])
                    except ValueError:
                        raise Refused('That moved plant is missing.') from None
                if pin_index is not None:
                    if type(pin_index) is not int or not 0 <= pin_index < len(pins):
                        raise Refused('That moved plant is missing.')
                    removed = pins.pop(pin_index)
                    next_plants['pins'] = pins
                    if removed.get('from') is not None:
                        next_plants['holes'] = [*next_plants.get('holes', []), deepcopy(removed['from'])]
                else:
                    if 'at' not in op or op.get('at') is None:
                        raise Refused('Choose a point inside this bed.')
                    at = _point(op['at'])
                    if not twin_terrain.inside(piece['polygon'], at):
                        raise Refused('Choose a point inside this bed.')
                    matched = [
                        (math.dist(at, pin['at']), idx)
                        for idx, pin in enumerate(pins)
                        if math.dist(at, pin['at']) <= max(pin['size'][0], pin['size'][1]) / 2 + 1e-6
                    ]
                    if matched:
                        matched.sort()
                        removed = pins.pop(matched[0][1])
                        next_plants['pins'] = pins
                        if removed.get('from') is not None:
                            next_plants['holes'] = [*next_plants.get('holes', []), deepcopy(removed['from'])]
                    else:
                        radius = op.get('radius', 1.5)
                        if not twin_terrain.number(radius) or not 0.1 <= radius <= 20:
                            raise Refused('Choose a removal radius from 0.1 to 20 feet.')
                        next_plants['holes'] = [*next_plants.get('holes', []), [at[0], at[1], radius]]
                candidate = {'plants': next_plants}
                notes = []
                twin_plan._bed_plants(candidate, notes)
                if notes or 'plants' not in candidate:
                    raise Refused(' '.join(notes) or 'Choose valid bed plants.')
                piece['plants'] = candidate['plants']
                words = 'Removed the plant from the bed.'
            elif op['op'] == 'move_bed_plant':
                if not piece.get('plants', {}).get('mix'):
                    raise Refused('Choose a mix for this bed first.')
                from services import twin_plant_mixes, twin_terrain
                try:
                    mix_record = twin_plant_mixes.get(piece['plants'].get('mix'))
                except (KeyError, ValueError, TypeError):
                    raise Refused('Choose a planting mix from the library.') from None
                if 'to' not in op or op.get('to') is None:
                    raise Refused('Keep the moved plant inside its bed.')
                to = _point(op['to'])
                if not twin_terrain.inside(piece['polygon'], to):
                    raise Refused('Keep the moved plant inside its bed.')
                next_plants = deepcopy(piece['plants'])
                pins = list(next_plants.get('pins', []))
                key = op.get('key')
                pin_index = op.get('pin_index')
                if pin_index is None and isinstance(key, str) and key.startswith('pin:'):
                    try:
                        pin_index = int(key[4:])
                    except ValueError:
                        raise Refused('That moved plant is missing.') from None
                if pin_index is None and op.get('from') is not None:
                    frm = _point(op['from'])
                    matched = [
                        (math.dist(frm, pin['at']), idx)
                        for idx, pin in enumerate(pins)
                        if math.dist(frm, pin['at']) <= max(pin['size'][0], pin['size'][1]) / 2 + 1e-6
                    ]
                    if matched:
                        matched.sort()
                        pin_index = matched[0][1]
                if pin_index is not None:
                    if type(pin_index) is not int or not 0 <= pin_index < len(pins):
                        raise Refused('That moved plant is missing.')
                    pin = {**pins[pin_index], 'at': to}
                    if op.get('rotation') is not None:
                        pin['rotation'] = _number(op['rotation'])
                    pins[pin_index] = pin
                    next_plants['pins'] = pins
                else:
                    rows = mix_record.get('rows') or []
                    row_id = op.get('row')
                    if row_id is not None:
                        row = next((r for r in rows if r.get('id') == row_id), None)
                        if row is None:
                            raise Refused("Choose a row from this bed's planting mix.")
                    else:
                        if op.get('from') is not None:
                            raise Refused('Say which row of the mix this plant is from (list_plant_mixes shows row ids).')
                        row = next((r for r in rows if r.get('weight', 1) > 0), rows[0] if rows else None)
                        if row is None:
                            raise Refused('This planting mix has no rows.')
                    if op.get('size') is not None:
                        size = deepcopy(op['size'])
                    else:
                        def mid(bounds):
                            return (bounds[0] + bounds[1]) / 2 if isinstance(bounds, list) and len(bounds) == 2 else 2.0
                        size = [mid(row.get('width_ft')), mid(row.get('depth_ft')), mid(row.get('height_ft'))]
                    rotation = _number(op['rotation']) if op.get('rotation') is not None else 0
                    seed = op.get('seed', next_plants.get('seed', 1))
                    new_pin = {'row': row['id'], 'at': to, 'size': size, 'rotation': rotation, 'seed': seed}
                    if op.get('from') is not None:
                        frm = _point(op['from'])
                        if not twin_terrain.inside(piece['polygon'], frm):
                            raise Refused('Choose a starting point inside this bed.')
                        spacing = row.get('spacing', 1) if isinstance(row.get('spacing'), (int, float)) else 1
                        default_r = max(0.1, min(20.0, max(size[0], size[1]) / 2 * spacing)) if isinstance(size, list) and len(size) == 3 else 1.5
                        radius = op.get('radius', default_r)
                        if not twin_terrain.number(radius) or not 0.1 <= radius <= 20:
                            raise Refused('Choose a removal radius from 0.1 to 20 feet.')
                        new_pin['from'] = [frm[0], frm[1], radius]
                    pins.append(new_pin)
                    next_plants['pins'] = pins
                candidate = {'plants': next_plants}
                notes = []
                twin_plan._bed_plants(candidate, notes)
                if notes or 'plants' not in candidate:
                    raise Refused(' '.join(notes) or 'Choose valid bed plants.')
                piece['plants'] = candidate['plants']
                words = 'Moved the plant in the bed.'
            else:
                change = op.get('plants')
                if op['op'] == 'shuffle_bed_plants':
                    if not piece.get('plants', {}).get('mix'):
                        raise Refused('Choose a mix for this bed first.')
                    import secrets
                    previous_seed = piece['plants'].get('seed', 1)
                    change = {'seed': op.get('seed', (previous_seed + 1 + secrets.randbelow(2147483647)) % 2147483648)}
                if not isinstance(change, dict) or set(change) - {'mix', 'seed', 'holes', 'pins', 'fill'}:
                    raise Refused('Choose a mix and a whole-number seed.')
                if 'seed' in change and (type(change['seed']) is not int or not 0 <= change['seed'] <= 2147483647):
                    raise Refused('Use a whole-number seed from 0 to 2147483647.')
                dropped_note = ''
                if change.get('mix', False) is None:
                    piece.pop('plants', None)  # None clears the complete scatter state.
                else:
                    candidate = {'plants': {**piece.get('plants', {}), **deepcopy(change)}}
                    if 'mix' in change and change['mix'] != piece.get('plants', {}).get('mix') and 'fill' not in change:
                        candidate['plants'].pop('fill', None)
                    from services import twin_plant_mixes
                    try:
                        mix_record = twin_plant_mixes.get(candidate['plants'].get('mix'))
                    except (KeyError, ValueError, TypeError):
                        raise Refused('Choose a planting mix from the library.') from None
                    notes = []
                    twin_plan._bed_plants(candidate, notes)
                    if notes or 'plants' not in candidate:
                        raise Refused(' '.join(notes) or 'Choose valid bed plants.')
                    if isinstance(candidate['plants'].get('pins'), list):
                        row_ids = {r['id'] for r in mix_record.get('rows', [])}
                        kept_pins = [p for p in candidate['plants']['pins'] if p['row'] in row_ids]
                        dropped = len(candidate['plants']['pins']) - len(kept_pins)
                        if dropped:
                            candidate['plants']['pins'] = kept_pins
                            dropped_note = f' Dropped {dropped} moved plants whose row is no longer in the mix.'
                    piece['plants'] = candidate['plants']
                words = 'Changed the bed plants.' + dropped_note
            if actor == 'person':
                piece.setdefault('src', {})['person'] = True
        elif op['op'] == 'update_site_shape':
            from services import twin_site_shapes
            change = {k: v for k, v in op.items() if k not in ('op', 'list', 'id', 'index')}
            try:
                words = twin_site_shapes.update(name, pieces[index], change, model['site'].get('lot'), bed_notes=_bed_notes)
                # A batch may have removed this zone's previous mower; final
                # deletion cleanup clears that link. Validate new references now.
                if name == 'mow_zones' and 'mower' in change:
                    twin_site_shapes.validate_mower_link(pieces[index], model)
            except ValueError as exc:
                raise Refused(str(exc)) from exc
            if actor == 'person':
                pieces[index].setdefault('src', {})['person'] = True
        elif op['op'] == 'move_site_item':
            piece = pieces[index]
            if 'host' in op and op['host'] is None:
                if name != 'furniture':
                    raise Refused('Only furniture and lamps can leave a yard surface.')
                point = hosts.world_point(model, piece['host'])[:2] if piece.get('host', {}).get('piece') else piece['at']
                piece['at'] = _point(op['at']) if 'at' in op else [point[i]+_point(op.get('by'))[i] for i in (0, 1)]
                piece.pop('host', None)
                piece.pop('offset', None)
                piece['elevation'] = 0
                if actor == 'person':
                    piece.setdefault('src', {})['person'] = True
                return model, 'Moved the item onto the ground.'
            if 'host' in op or piece.get('host', {}).get('piece'):
                from services.twin_piece_frames import resolve_piece_host, piece_frame, piece_vector
                try:
                    h = resolve_piece_host(model, deepcopy(op.get('host', piece.get('host'))))
                    if reason := twin_model._host_error(h, model):
                        raise ValueError(reason)
                    if (piece.get('pitch') or piece.get('roll')) and not hosts.same_host_surface(piece.get('host'),h):
                        raise ValueError('Clear pitch and roll before choosing a host surface.')
                    if 'host' not in op:
                        f=piece_frame(model,h['piece']); n=piece_vector(f,h['normal'])
                        by=op.get('by') or ([op['at'][i]-hosts.world_point(model,h)[i] for i in (0,1)] if 'at' in op else [0,0])
                        by=[*by[:2],0]; dot=sum(by[i]*n[i] for i in range(3))
                        delta=piece_vector(dict(yaw_deg=-f['yaw_deg']),[by[i]-dot*n[i] for i in range(3)])
                        h['at']=[h['at'][i]+delta[i] for i in range(3)]
                    piece['host']=h
                    if 'offset' in op:
                        offset=_number(op['offset'])
                        if not 0 <= offset <= 100:
                            raise ValueError('Choose a distance from the surface from 0 to 100 feet.')
                        piece['offset']=offset
                except ValueError as exc:
                    raise Refused(str(exc)) from exc
                if actor == 'person':
                    piece.setdefault('src', {})['person'] = True
                return model, 'Moved the item on its surface.'
            if 'by' in op:
                by = _point(op['by'])
                for key in ('at', 'polygon', 'points', 'polyline'):
                    if key not in piece:
                        continue
                    if key == 'at':
                        piece[key] = [piece[key][i] + by[i] for i in (0, 1)]
                    else:
                        piece[key] = [[p[i] + by[i] for i in (0, 1)] for p in piece[key]]
                if name == 'pool':
                    for feature in piece.get('features', []):
                        feature['polygon'] = [[p[i] + by[i] for i in (0, 1)] for p in feature['polygon']]
                if name == 'beds' and isinstance(piece.get('plants'), dict):
                    if isinstance(piece['plants'].get('holes'), list):
                        piece['plants']['holes'] = [[h[0] + by[0], h[1] + by[1], h[2]] for h in piece['plants']['holes']]
                    if isinstance(piece['plants'].get('pins'), list):
                        piece['plants']['pins'] = [
                            {
                                **pin,
                                'at': [pin['at'][0] + by[0], pin['at'][1] + by[1]],
                                **({'from': [pin['from'][0] + by[0], pin['from'][1] + by[1], pin['from'][2]]}
                                   if isinstance(pin.get('from'), list) and len(pin['from']) == 3 else {}),
                            }
                            for pin in piece['plants']['pins']
                        ]
            elif 'at' in piece:
                piece['at'] = _point(op.get('at'))
            else:
                raise Refused('Move this shape by a distance in lot feet.')
            if name in ('beds', 'hardscape', 'edges', 'pool', 'fire_pit', 'fireplaces', 'fence', 'yard_rooms', 'mow_zones'):
                from services import twin_site_shapes
                key = next((k for k in ('polygon', 'points', 'polyline', 'at') if k in piece), None)
                try:
                    words = twin_site_shapes.update(name, piece, {key: piece[key]}, model['site'].get('lot'), bed_notes=_bed_notes)
                except ValueError as exc:
                    raise Refused(str(exc)) from exc
            if actor == 'person':
                pieces[index].setdefault('src', {})['person'] = True
        else:
            if name == 'yard_rooms':
                room_id = pieces[index]['id']
                devices = model['site'].get('devices', [])
                kept = [d for d in devices if d.get('host', {}).get('yard_room') != room_id]
                model['site']['devices'] = kept
                count = len(devices) - len(kept)
                words = f'Deleted the yard room. Unplaced {count} device' + ('' if count == 1 else 's') + '; they remain in Home Assistant.'
            pieces.pop(index)
            if singleton:
                model['site'][name] = None
    if name == 'yard_rooms':
        from services import twin_site_shapes
        for device in model['site'].get('devices', []):
            try:
                twin_site_shapes.yard_device_point(model['site'], device)
            except ValueError as exc:
                raise Refused('That outline would leave a device outside its yard room. Move or unplace it first.') from exc
    if not _batch_inplace:
        model['site'] = twin_plan.record_compose_overrides(before, {'site': model['site']})['site']
    return model, words


def _follow_roof_extensions(building, previous):
    """A legacy shed continuation keeps its depth from the parent's x1 edge.

    Awnings are wall-hosted; their section link is only a grouping/discovery
    hint. Their own eave, span and slope stay with the wall, as rendered.
    """
    if not building.get('extensions') or building.get('roofs') == previous.get('roofs'):
        return
    def sections(b):
        return {s['id']: s for r in b.get('roofs', []) for s in roofs.to_sections(r)}
    old, new = sections(previous), sections(building)
    for extension in building.get('extensions', []):
        sid = extension.get('section')
        if sid in old and sid not in new and extension.get('state') != 'ghost':
            text = 'This roof extension lost its roof; place it again.'
            r = old[sid]['rect']
            at = [(r[0]+r[2])/2,(r[1]+r[3])/2]
            extension.update(state='ghost',why=text,position=at)
            building['flags'].append(dict(piece=extension['id'],text=text,at=at,level=old[sid].get('level')))
        if extension.get('kind') == 'shed_continuation' and sid in old and sid in new:
            extension['to_x'] += new[sid]['rect'][2]-old[sid]['rect'][2]


def _follow_roof_points(building, previous):
    """Roof-edge point hosts follow without silently clamping an off-roof point."""
    if building.get('roofs') == previous.get('roofs'):
        return
    for collection in ('anchors', 'items', 'devices'):
        for old_piece in previous.get(collection, []):
            host = old_piece.get('host', {})
            if 'roof' not in host or old_piece.get('state') == 'ghost':
                continue
            old = next((r for r in previous['roofs'] if r['id'] == host['roof']), None)
            new = next((r for r in building['roofs'] if r['id'] == host['roof']), None)
            piece = next((p for p in building.get(collection, []) if p['id'] == old_piece['id']), None)
            if not old or not new or old['area'] == new['area'] or not piece:
                continue
            edge = host.get('edge')
            if type(edge) is not int or not 0 <= edge < min(len(old['area']), len(new['area'])):
                continue
            a, b = roofs._segments(old['area'])[edge]
            c, d = roofs._segments(new['area'])[edge]
            length, old_length = math.dist(c, d), math.dist(a, b)
            if length <= _EPS or old_length <= _EPS:
                raise Refused(f'That collapses the roof edge under {old_piece.get("name") or old_piece["id"]}; move or delete it first.')
            at = host['at']
            if math.dist([c[i]-a[i] for i in (0, 1)], [d[i]-b[i] for i in (0, 1)]) > _EPS:
                point = [a[i]+(b[i]-a[i])*at/old_length for i in (0, 1)]
                at = sum((point[i]-c[i])*(d[i]-c[i])/length for i in (0, 1))
            if at < -_EPS or at > length+_EPS:
                raise Refused(f'That moves {old_piece.get("name") or old_piece["id"]} off its roof; move or delete it first.')
            if piece.get('state') == 'ghost':
                hosts._clear_flags(building, piece)
                hosts._clear_ghost(piece)
            piece['host']['at'] = at


def _roof_words(roof, building):
    """'the South roof', or 'the main floor roof' for the usual unnamed section."""
    if not roof:
        return 'its roof'
    if roof.get('name'):
        return f'the {roof["name"]}'
    from services.twin_edit import _floor_name
    level = next((l for l in building.get('levels', []) if l['id'] == roof.get('level')), None)
    return f'the {_floor_name(level, building)} roof' if level else 'its roof'


def solar_clear(building, previous):
    # Work on the pre-edit copy; the complete refit is saved with the roof op.
    if not previous.get('solar_zones') or all(building.get(key, []) == previous.get(key, [])
           for key in ('roofs', 'dormers')):
        return
    from services import twin_solar
    old_faces, new_faces = twin_solar.docking_faces(previous), twin_solar.docking_faces(building)
    fitted = []
    for zone in previous.get('solar_zones', []):
        current = next((z for z in building.get('solar_zones', []) if z['id'] == zone['id']), None)
        if not current or zone.get('state') == 'ghost':
            continue
        roof = next((r for r in previous['roofs'] if r['id'] == zone['roof']), None)
        name = _roof_words(roof, previous)
        too_small = f'That leaves the solar zone on {name} too small; resize or delete it first.'
        source = [f for f in old_faces if f['roof'] == zone['roof'] and
                  all(abs(a-b) < twin_solar.EPS for a, b in zip(f['plane'], zone['plane']))]
        source = max(source, key=lambda f: twin_model._overlap(twin_solar.rectangle(zone['rect']), f['polygon'])) if source else None
        face = twin_solar.matching_face(source, zone, new_faces) if source else None
        if face is None:
            raise Refused(f'That leaves the solar zone on {name} without a roof; its roof plane would be gone; resize or delete it first.')
        if (face['plane'] == source['plane'] and face['polygon'] == source['polygon']
                and twin_solar.error(building, current, fitted) is None):
            fitted.append(current)
            continue
        try:
            rect = twin_solar.refit(face, twin_solar.dock_offsets(source, zone['rect']))
            rect = twin_solar.fit_inside(face, rect, current)
        except ValueError as exc:
            raise Refused(too_small) from exc
        if rect is None:
            raise Refused(too_small)
        current.update(plane=list(face['plane']), rect=rect)
        # Preserve earlier zones; the later zone's facing edge touches them.
        for other in fitted:
            if other['roof'] != current['roof'] or other['plane'] != current['plane']:
                continue
            r = other['rect']
            if all(min(rect[i+2], r[i+2])-max(rect[i], r[i]) > twin_solar.EPS for i in (0, 1)):
                old_other = next(z for z in previous['solar_zones'] if z['id'] == other['id'])['rect']
                separations = [(i, zone['rect'][i] >= old_other[i+2]-twin_solar.EPS,
                                zone['rect'][i+2] <= old_other[i]+twin_solar.EPS) for i in (0, 1)]
                choices = [(i, after) for i, after, before in separations if after or before]
                axis, after = choices[0] if choices else min(
                    ((i, (rect[i]+rect[i+2]) >= (r[i]+r[i+2])) for i in (0, 1)),
                    key=lambda v: min(rect[v[0]+2], r[v[0]+2])-max(rect[v[0]], r[v[0]]))
                rect[axis if after else axis+2] = r[axis+2 if after else axis]
        # Refuse only a zone this edit shrinks below one panel; a zone that was
        # already narrower than a panel may keep (or grow from) its size.
        w, h = twin_solar.dimensions(current)
        old = zone['rect']
        w, h = min(w, old[2]-old[0]), min(h, old[3]-old[1])
        if rect[2]-rect[0] < w-twin_solar.EPS or rect[3]-rect[1] < h-twin_solar.EPS:
            raise Refused(too_small)
        if twin_solar.error(building, current, fitted):
            raise Refused(too_small)
        fitted.append(current)


def material_only(op):
    """Slot writes cannot change connected room geometry."""
    if not isinstance(op, dict):
        return False
    if op.get('op') == 'batch':
        return bool(op.get('ops')) and isinstance(op['ops'], list) and all(material_only(member) for member in op['ops'])
    if op.get('op') == 'set_material':
        return True
    keys = {'op', 'id', 'materials'} if op.get('op') == 'update_pool_feature' else (
        {'op', 'list', 'index', 'materials'} if op.get('op') == 'update_site_shape' else set())
    return bool(keys) and 'materials' in op and set(op) <= keys


def preserves_room_geometry(op):
    """Edits that retain room outlines can reuse cached room polygons.

    Moving/resizing a hosted opening can change persisted T-junction splits,
    but splitting a straight boundary does not change the room outline.
    """
    if isinstance(op, dict) and op.get('op') == 'batch':
        return bool(op.get('ops')) and isinstance(op['ops'], list) and all(preserves_room_geometry(member) for member in op['ops'])
    return material_only(op) or isinstance(op, dict) and (op.get('op') in (*twin_runs.OPS, *twin_room_fireplaces.OPS, *twin_porch_posts.OPS, *twin_porch_doors.OPS, *twin_porch_fireplaces.OPS, *twin_porch_stairs.OPS, *twin_porch_sides.OPS, 'move_posts_to_roof', 'set_yard_look', 'move_hosted', 'resize_opening') or op.get('op') == 'set' and op.get('field') == 'name')


_ROOM_MOVES = frozenset(('move_joint', 'move_joints', 'move_wall', 'move_room'))


def normalization_preserves_room_polygons(op):
    """Moves derive their edited floors themselves; normalization must keep
    that result and the cached reader outlines of untouched floors on purpose.
    add_wall/split_room/draw_room instead re-derive every floor.
    """
    if isinstance(op, dict) and op.get('op') == 'batch':
        members = op.get('ops')
        return isinstance(members, list) and bool(members) and all(normalization_preserves_room_polygons(member) for member in members)
    return preserves_room_geometry(op) or isinstance(op, dict) and (op.get('op') in (*_ROOM_MOVES, *twin_house_pieces.OPS)
        or op.get('op') == 'set' and op.get('field') in ('shutters', 'cladding_split', 'gambrel'))


_BUILDING_LOCAL_OPS = frozenset((
    *twin_runs.OPS, *twin_room_fireplaces.OPS,
    *twin_house_pieces.OPS,
    'move_joint', 'move_joints', 'move_wall', 'move_room', 'split_wall',
    'add_wall', 'draw_room', 'split_room', 'move_hosted', 'resize_opening', 'add_opening',
    'set_room_kind', 'add_porch', *twin_porch_posts.OPS, *twin_porch_doors.OPS, *twin_porch_fireplaces.OPS, *twin_porch_stairs.OPS, *twin_porch_sides.OPS,
    'move_posts_to_roof', 'set_porch_foundation', 'set_foundation',
    'add_stair', 'update_stair', 'add_solar_zone', 'update_solar_zone',
    'set_roof_support', 'move_roof', 'draw_roof', 'roof_over', 'set_roof_edge',
    'move_roof_edge', 'add_dormer', 'move_dormer', 'add_level',
    'move_building', 'rotate_building', 'add_item', 'dismiss_proposal',
    'rotate',
))


def normalization_buildings(op, model=None):
    """Scope edits that cannot change another building, the site or device ownership.

    The shared follows derive only the selected building. Device placement,
    HA-area assignment, house fixtures and yard operations require full validation.
    Ambiguous legacy targets and proposal/device deletes stay conservative.
    """
    if not isinstance(op, dict):
        return None
    if op.get('op') == 'batch':
        members = op.get('ops')
        if not isinstance(members, list) or not members:
            return None
        scopes = [normalization_buildings(member, model) for member in members]
        return set().union(*scopes) if scopes and all(scope is not None for scope in scopes) else None
    if not isinstance(op.get('building'), str):
        return None
    kind = op.get('op')
    local = kind in _BUILDING_LOCAL_OPS
    if kind in ('add_anchor', 'add_equipment'):
        local = not op.get('device')  # Binding can unplace a device in another building.
    elif kind == 'set_material':
        local = isinstance(op.get('target'), dict) and 'site' not in op['target']
    elif kind == 'set_object':
        local = op.get('list') not in ('planting', 'furniture')
    elif kind == 'set':
        # Legacy roof-section sets take the whole-plan bridge fallback, which
        # derives every building. The other legacy sets translate to direct ops.
        local = 'id' in op and op.get('field') != 'ha_area'
        if not local and op.get('field') != 'ha_area' and model is not None:
            building = next((b for b in model['buildings'] if b['id'] == op['building']), {})
            local = op.get('piece') == building.get('id') or any(
                p.get('id') == op.get('piece') for name in ('walls', 'rooms', 'openings', 'levels', 'anchors', 'items')
                for p in building.get(name, []))
    elif kind == 'move' and model is not None:
        building = next((b for b in model['buildings'] if b['id'] == op['building']), {})
        local = op.get('piece') == building.get('id') or any(
            p.get('id') == op.get('piece') for name in ('walls', 'rooms', 'openings') for p in building.get(name, []))
    elif kind in ('delete', 'accept_proposal') and model is not None:
        building = next((b for b in model['buildings'] if b['id'] == op['building']), {})
        pid = op.get('id', op.get('piece'))
        if kind == 'delete':
            # Direct connected deletes cannot delete the building itself.
            local = 'id' in op and any(p.get('id') == pid for name in (
                'joints', 'walls', 'rooms', 'openings', 'anchors', 'items', 'roofs',
                'dormers', 'extensions', 'stairs', 'solar_zones', 'porches_detail', 'fireplaces', 'runs', 'chimneys')
                for p in building.get(name, [])) and not any(
                    p.get('id') == pid and p.get('device') for p in building.get('anchors', []))
            if 'id' not in op:
                # These legacy targets translate to direct deletes. Legacy
                # building/level/section deletion instead traverses the house.
                # Keep dependent device releases on the full validation path.
                local = any(p.get('id') == pid for name in ('walls', 'rooms', 'openings', 'roofs', 'anchors')
                            for p in building.get(name, [])) and not any(p.get('device') for p in building.get('anchors', []))
        else:
            proposal = next((p for p in building.get('proposals', []) if p.get('id') == pid), {})
            piece = proposal.get('piece')
            local = isinstance(piece, dict) and not piece.get('device') and not any(
                p.get('id') == proposal.get('against') and p.get('device') for p in building.get('anchors', []))
    if local:
        return {op['building']}
    return None


def _already_walled(roof, op):
    # Walls on Walls ignores accompanying support/settings fields, for every caller.
    return (op.get('op') == 'set_roof_support' and isinstance(op.get('support'), dict)
            and op['support'].get('kind') == 'walls' and not is_supported(roof))


def roof_support_noop(model, op):
    if not isinstance(op, dict):
        return False
    if op.get('op') == 'batch':
        members = op.get('ops')
        if not isinstance(members, list) or not members:
            return False
        for index, member in enumerate(members):
            if not isinstance(member, dict) or member.get('op') == 'batch':
                return False
            try:
                if not roof_support_noop(model, member): return False
            except Refused as exc:
                raise BatchRefused(index, member, exc) from exc
        return True
    if op.get('op') != 'set_roof_support' or not isinstance(op.get('support'), dict) or op['support'].get('kind') != 'walls':
        return False
    building = _find(model, 'buildings', op.get('building'))
    return _already_walled(_find(building, 'roofs', op.get('id')), op)


def _yard_hosted_ids(model):
    return {(collection, i.get('id')) for collection in ('furniture', 'devices')
            for i in model.get('site', {}).get(collection, []) if i.get('id') is not None and (i.get('host') or {}).get('piece', {}).get('site') is True} | {
                ('fixture', entity, f.get('id')) for entity, rows in model.get('light_fixtures', {}).items() for f in rows
                if f.get('id') is not None and any((a or {}).get('host', {}).get('site') is True for a in [f.get('anchor'), *f.get('anchors', [])])}


def _yard_cascade_words(before, after, words, op=None):
    # A free rehost is retained, not a cascade deletion.
    remaining = {(c, i.get('id')) for c in ('furniture', 'devices') for i in after.get('site', {}).get(c, [])}
    remaining.update(('fixture', entity, f.get('id')) for entity, rows in after.get('light_fixtures', {}).items() for f in rows)
    operation = op or {}
    explicit = set()
    for member in operation.get('ops', []) if operation.get('op') == 'batch' else [operation]:
        kind = member.get('op')
        if kind == 'unplace_device':
            explicit.update(('devices', i.get('id')) for i in before.get('site', {}).get('devices', [])
                            if i.get('device') == member.get('device'))
        elif kind == 'delete_light_fixture':
            explicit.add(('fixture', member.get('entity_id'), member.get('id')))
        elif kind == 'delete_site_item':
            collection = member.get('list')
            pid = member.get('id')
            # The hand editor may address its own target by list index.
            if pid is None and collection in ('furniture', 'devices'):
                rows = before.get('site', {}).get(collection, [])
                index = member.get('index', 0)
                if type(index) is int and 0 <= index < len(rows):
                    pid = rows[index].get('id')
            explicit.add((collection, pid))
        elif kind == 'delete' and not member.get('building'):
            from services.twin_site_shapes import pieces
            pid = member.get('id', member.get('piece'))
            site = before.get('site', {})
            if any(p.get('id') == pid for p in (site.get('pool') or {}).get('features', [])):
                continue
            for collection in ('terraces', 'hardscape', 'fence', 'pool', 'fire_pit', 'fireplaces', 'furniture'):
                if any(p.get('id') == pid for p in pieces(site.get(collection))):
                    explicit.add((collection, pid))
                    break
    removed = sum(identity not in remaining and identity not in explicit for identity in _yard_hosted_ids(before))
    return words + (f' Removed {removed} hosted item' + ('s.' if removed != 1 else '.') if removed else '')


def apply(model, op: dict, actor: str = 'person', *, ha_catalogue=None, _normalized=None, _batch_inplace=False, _bed_notes=None, _bath_replaced=None) -> tuple[dict, str]:
    if isinstance(op, dict) and op.get('op') == 'batch':
        return apply_batch(model, op, actor, ha_catalogue=ha_catalogue, _normalized=_normalized, _bed_notes=_bed_notes)
    replaced=set() if _bath_replaced is None else _bath_replaced
    result, words = _apply(model, op, actor, ha_catalogue=ha_catalogue, _normalized=_normalized,
                           _batch_inplace=_batch_inplace, _bed_notes=_bed_notes, _bath_replaced=replaced)
    if not _batch_inplace and not roof_support_noop(model, op):
        _finish_model(_normalized[0] if _normalized is not None else model, result, _bath_replaced=replaced)
        words = _yard_cascade_words(model, result, words, op)
    return result, words


def _finish_model(before, result, *, _references=None, _bath_replaced=(), _yard_reindexed=False):
    from services.twin_piece_frames import cascade_piece_items, piece_frame
    cascade_piece_items(before, result, reindex_site=not _yard_reindexed)
    for collection in ('furniture', 'devices'):
        for item in result.get('site', {}).get(collection, []):
            if (item.get('host') or {}).get('piece', {}).get('site') is True and piece_frame(result, item['host']['piece']):
                item['at'] = hosts.world_point(result, item['host'])[:2]
    from services import twin_fixtures, twin_objects
    twin_objects.clear_deleted_docks(before, result)
    # A changed/deleted wall can invalidate a fireplace without losing its record.
    for building in result['buildings']:
        if building.get('runs'):
            twin_runs.normalize_runs(building, [])
        if building.get('fireplaces'):
            twin_room_fireplaces.normalize(building, [])
    # A source is scoped to its building, even if another roof shares its id.
    source = result.get('solar_source_roof')
    owner = result.get('solar_source_building')
    if source and not any(r['id'] == source for b in result['buildings']
                          if owner is None or b['id'] == owner for r in b.get('roofs', [])):
        result['solar_source_roof'] = result['solar_source_building'] = None
    if result.get('light_fixtures') or result.get('effect_fixtures'):
        twin_fixtures.follow_host_moves(before, result, _references=_references, _skip_ids=_bath_replaced)
        twin_fixtures.normalize(result, [])
        from services import twin_effect_fixtures
        twin_effect_fixtures.normalize(result, [])
    return result


def _apply(model, op: dict, actor: str = 'person', *, ha_catalogue=None, _normalized=None, _batch_inplace=False, _bed_notes=None, _bath_replaced=None) -> tuple[dict, str]:
    from services.twin_bath_lights import placement_snapshot, follow_placements
    scope=op.get('building') if isinstance(op,dict) else None
    owner = next((b for b in model.get('buildings', []) if b['id'] == scope), None)
    refit = owner is not None and op.get('op') not in ('add_stair', 'update_stair') and not roof_support_noop(model, op)
    geometry = deepcopy(_auto_stair_geometry(owner)) if refit else {}
    before=placement_snapshot(model,scope)
    result,words=_apply_unfollowed(model,op,actor,ha_catalogue=ha_catalogue,_normalized=_normalized,
                                 _batch_inplace=_batch_inplace,_bed_notes=_bed_notes)
    # Every member of a batch passes here too. Geometry/derive has finished,
    # but fixtures and the single history record have not yet followed it.
    if geometry:
        from services import twin_floors
        building = next((b for b in result['buildings'] if b['id'] == scope), None)
        after = _auto_stair_geometry(building) if building else {}
        changed_levels = {level for level in geometry.keys() | after.keys() if geometry.get(level) != after.get(level)}
        if building and changed_levels and _refit_auto_stairs(building, changed_levels):
            twin_floors.derive_openings(building)
    replaced=follow_placements(before,result,scope)
    if _bath_replaced is not None: _bath_replaced.update(replaced)
    return result,words


def _apply_unfollowed(model, op: dict, actor: str = 'person', *, ha_catalogue=None, _normalized=None, _batch_inplace=False, _bed_notes=None) -> tuple[dict, str]:
    """Return an edited model and plain words, leaving the input untouched."""
    if not isinstance(op, dict):
        raise Refused('Choose an operation.')
    if roof_support_noop(model, op):
        return (model if _batch_inplace else deepcopy(model)), 'This roof already has walls.'
    kind = op.get('op')
    from services import twin_effect_fixtures
    if kind not in MORE_OPS + twin_effect_fixtures.OPS + ('move_joint', 'move_joints', 'move_wall', 'move_room', 'add_wall',
                    'split_wall', 'draw_room', 'split_room', 'delete'):
        raise Refused('That operation is not available.')
    op = deepcopy(op)
    if kind == 'move_posts_to_roof':
        from services.twin_model_posts import validate_move_posts
        validate_move_posts(model, op)  # Refuse proposal state before normalization discards it.
    if kind in twin_porch_sides.OPS:
        twin_porch_sides.validate_target(model, op)
    if kind in twin_porch_fireplaces.OPS:
        twin_porch_fireplaces.validate_target(model, op)
    if kind in twin_runs.OPS:
        twin_runs.validate_target(model, op)
    if kind in twin_room_fireplaces.OPS:
        twin_room_fireplaces.validate_target(model, op)
    if kind in twin_porch_doors.OPS:
        twin_porch_doors.validate_target(model, op)
    if kind in twin_porch_stairs.OPS:
        twin_porch_stairs.validate_target(model, op)
    if kind in twin_porch_posts.OPS:
        twin_porch_posts.validate_target(model, op)
    # save() also needs the normalized pre-edit model for its fix log. Reuse
    # that exact input's result, but keep our mutable working copy private.
    if _batch_inplace:
        notes = []
    else:
        model, notes = twin_model.normalize(model, preserve_room_polygons=normalization_preserves_room_polygons(op), building_ids=normalization_buildings(op, model)) if _normalized is None else deepcopy(_normalized)
    if kind == 'delete' and not op.get('building'):
        from services.twin_site_shapes import pieces
        pid=op.get('id',op.get('piece'))
        pool=model.get('site',{}).get('pool')
        if pool and any(p.get('id')==pid for p in pool.get('features',[])):
            pool['features']=[p for p in pool['features'] if p.get('id')!=pid]
            return model,'Deleted the pool feature.'
        for name in ('terraces','hardscape','fence','pool','fire_pit','fireplaces','furniture'):
            if any(p.get('id')==pid for p in pieces(model.get('site',{}).get(name))):
                if name=='terraces':
                    model['site']['terraces']=[p for p in model['site']['terraces'] if p.get('id')!=pid]
                    return model,'Deleted the pad.'
                return _site_op(model,dict(op='delete_site_item',list=name,id=pid),actor,_batch_inplace=_batch_inplace)
    if kind in twin_house_pieces.OPS:
        return model, twin_house_pieces.apply_op(model, op, actor)
    if kind in twin_porch_sides.OPS:
        return model, twin_porch_sides.apply_op(model, op, actor)
    if kind in twin_porch_fireplaces.OPS:
        return model, twin_porch_fireplaces.apply_op(model, op, actor)
    if kind in twin_runs.OPS:
        words = twin_runs.apply_op(model, op, actor)
        return model, words
    if kind in twin_room_fireplaces.OPS:
        return model, twin_room_fireplaces.apply_op(model, op, actor)
    if kind in twin_porch_doors.OPS:
        return model, twin_porch_doors.apply_op(model, op, actor)
    if kind in twin_porch_stairs.OPS:
        return model, twin_porch_stairs.apply_op(model, op, actor)
    if kind in twin_porch_posts.OPS:
        return model, twin_porch_posts.apply_op(model, op, actor)
    if kind == 'move_posts_to_roof':
        from services.twin_model_posts import move_posts_to_roof
        return model, move_posts_to_roof(model, op, actor)
    if kind in twin_effect_fixtures.OPS:
        try:
            return model, twin_effect_fixtures.apply_op(model, op, _defer_resolve=_batch_inplace)
        except ValueError as exc:
            raise Refused(str(exc)) from exc
    if kind == 'set_yard_look':
        from services import twin_yard_look
        if 'replace' in op and not isinstance(op['replace'], bool):
            raise Refused('Replace must be true or false.')
        try:
            twin_yard_look.apply(model['site'], op.get('part'), op.get('values'), replace=op.get('replace', False))
        except ValueError as exc:
            raise Refused(str(exc)) from exc
        return model, f'Changed the {op["part"]} look.'
    if kind == 'set_material' and isinstance(op.get('target'), dict) and 'site' in op['target']:
        _material(None, op, model)
        return model, 'Changed the material.'
    from services import twin_fixtures
    if kind in twin_fixtures.OPS:
        try:
            if kind=='update_light_fixture' and isinstance(op.get('change'),dict) and set(op['change'])=={'model'}:
                from services.twin_bath_lights import light_entity
                if any(any(light_entity(lights,i)==op.get('entity_id') and fid==op.get('id') for i,fid in enumerate(lights.get('ids',[])))
                       for b in model['buildings'] for r in b.get('runs',[]) if r.get('kind')=='bath'
                       for e in r.get('elements',[]) if e.get('upper',{}).get('type')=='mirror'
                       for lights in [e['upper'].get('lights',{})]):
                    raise ValueError('Change this mirror\'s lamp model in the Bathroom card; it changes every lamp on the mirror.')
            words = twin_fixtures.apply_op(model, op, _defer_resolve=_batch_inplace)
        except ValueError as exc:
            raise Refused(str(exc)) from exc
        if kind == 'set_camera_view':
            from services import twin_ha
            catalogue = ha_catalogue if ha_catalogue is not None else twin_ha.safe_catalogue()
            entity = op['entity_id']
            devices = {d['device_id'] for d in catalogue.get('devices', [])
                       if d.get('entity_id') == entity or entity in d.get('entities', [])}
            devices.update((entity, 'entity:' + entity))
            value = model['camera_views'][entity]
            from services.twin_register import to_world

            def set_facing(piece, at, rotation=0):
                dx, dy = (value['aim'][i] - at[i] for i in (0, 1))
                if math.hypot(dx, dy) > 1e-8:
                    piece['facing_deg'] = (math.degrees(math.atan2(dy, dx)) - rotation) % 360
            for building in model['buildings']:
                for piece in building.get('anchors', []) + building.get('devices', []):
                    if piece.get('device') in devices:
                        try:
                            at = to_world(building, hosts.world_point(building, piece.get('host', {}), piece.get('offset', 0))[:2])
                        except ValueError:
                            continue
                        set_facing(piece, at, building.get('rotation', 0))
            for piece in model['site'].get('devices', []):
                if piece.get('device') in devices:
                    from services.twin_site_shapes import yard_device_point
                    try:
                        at = yard_device_point(model['site'], piece)
                    except ValueError:
                        continue
                    set_facing(piece, at)
        return model, words
    if kind == 'set_porch_foundation':
        from services import twin_porches
        building = _find(model, 'buildings', op.get('building'))
        room = _find(building, 'rooms', op.get('id'))
        if room.get('kind') != 'porch':
            raise Refused('Choose a porch.')
        value = deepcopy(op.get('foundation'))
        if error := twin_porches.foundation_error(value):
            raise Refused(error)
        room['foundation'] = value
        if actor == 'person':
            _person(room)
        return model, 'Changed the porch foundation.'
    if kind in ('add_grade_mark', 'update_grade_mark', 'delete_grade_mark'):
        from services import twin_terrain
        from services.twin_grade_marks import grade_mark_error
        marks = model['site'].setdefault('grade_marks', [])
        if kind == 'add_grade_mark':
            if len(marks) >= 60:
                raise Refused('A lot can have at most 60 elevation points and lines.')
            mark = {'id': _create_id(model['site'], 'mark', op), 'kind': op.get('kind')}
            marks.append(mark)
        else:
            mark = _find(model['site'], 'grade_marks', op.get('id'))
            if kind == 'update_grade_mark' and 'kind' in op and op['kind'] != mark['kind']:
                raise Refused('Keep the elevation mark kind, or delete it and add a new point or line.')
        if kind == 'delete_grade_mark':
            marks.remove(mark)
        else:
            for key in ('points', 'heights', 'blends'):
                if key in op:
                    mark[key] = deepcopy(op[key])
            if error := grade_mark_error(mark):
                raise Refused(error)
            if op.get('require_inside') is True and model['site'].get('lot'):
                from services.twin_site_shapes import _contained
                points, lot = mark['points'], model['site']['lot']
                if (not all(twin_terrain.inside(lot, p) for p in points)
                        or any(a != b and not _contained(lot, [a, b]) for a, b in zip(points, points[1:]))):
                    raise Refused('The elevation points and lines must stay inside the lot.')
            if actor == 'person':
                mark['src'] = {'person': True}
        if not _batch_inplace and (error := twin_terrain.crossing_error(model)):
            raise Refused(error)
        return model, 'Changed the elevation point or line.'
    if kind in ('add_pad', 'update_pad', 'delete_pad', 'reorder_pad', 'set_foundation'):
        from services import twin_terrain
        if kind == 'set_foundation':
            b = _find(model, 'buildings', op.get('building'))
            value = deepcopy(op.get('foundation'))
            error = twin_terrain.foundation_error(value)
            if error:
                raise Refused(error)
            b['foundation'] = value
            if actor == 'person':
                b['foundation_src'] = {'person': True}
        else:
            pads = model['site'].setdefault('terraces', [])
            if kind == 'add_pad':
                if len(pads) >= 40:
                    raise Refused('A lot can have at most 40 pads.')
                pad = {'id': _create_id(model['site'], 'pad', op), 'polygon': op.get('polygon'), 'height': op.get('height', 0)}
                pads.append(pad)
            else:
                pad = _find(model['site'], 'terraces', op.get('id'))
            if kind == 'delete_pad':
                pads.remove(pad)
            elif kind == 'reorder_pad':
                to = op.get('to')
                if type(to) is not int or not 0 <= to < len(pads):
                    raise Refused('Choose a pad layer within the stored order (starting at 0).')
                pads.remove(pad)
                pads.insert(to, pad)
                if actor == 'person':
                    pad['src'] = {'person': True}
            else:
                if 'blend' in op and 'blends' not in op:
                    pad.pop('blends', None)
                for key in ('polygon', 'height', 'blend', 'edges', 'rise_ft', 'blends'):
                    if key in op:
                        pad[key] = deepcopy(op[key])
                error = twin_terrain.pad_error(pad)
                if error:
                    raise Refused(error)
                if kind == 'add_pad' and op.get('require_inside') is True and model['site'].get('lot'):
                    from services.twin_site_shapes import _contained
                    if not _contained(model['site']['lot'], pad['polygon']):
                        raise Refused('The terrain pad must stay inside the lot.')
                if actor == 'person':
                    pad['src'] = {'person': True}
        error = None if _batch_inplace else twin_terrain.crossing_error(model)
        if error:
            raise Refused(error)
        return model, 'Changed the foundation.' if kind == 'set_foundation' else 'Changed the terrace pad.'
    if kind in ('pin_cleaner_map', 'clear_cleaner_map'):
        from services import twin_objects, cleaner_floors
        matches = [p for p in twin_objects.placed_objects(model) if p.get('id') == op.get('id')]
        if not isinstance(op.get('id'), str) or len(matches) != 1:
            raise Refused('Choose an existing robot vacuum or mop.')
        piece = matches[0]
        if twin_objects.kind(piece) not in twin_objects.CLEANER_KINDS:
            raise Refused('That object is not a robot vacuum or mop.')
        docks = cleaner_floors.robot_docks(model, piece)
        if 'dock' in op:
            target = op['dock']
            if not any(d['dock'] == target for d in docks):
                raise Refused('Choose a dock linked to this robot.')
        else:
            target = next((d['dock'] for d in docks if d['home']), docks[0]['dock'] if docks else None)
        if not target:
            raise Refused('Link a dock to this robot first.')
        piece = next(p for p in twin_objects.placed_objects(model) if p.get('id') == target)
        if kind == 'pin_cleaner_map' and op.get('auto') is True and piece.get('map_anchor'):
            return model, 'The robot position is already pinned.'
        try:
            piece['map_anchor'] = (twin_objects.validate('map_anchor', {'x': op.get('x'), 'y': op.get('y')},
                                  twin_objects.SCHEMA['kinds']['cleaner_dock']['map_anchor'])
                                  if kind == 'pin_cleaner_map' else None)
        except ValueError as exc:
            raise Refused('Use finite map coordinates for the robot position.') from exc
        if kind == 'clear_cleaner_map':
            piece['map_rotation_deg'] = None
            piece['map_mirror'] = None
        if actor == 'person':
            piece.setdefault('src', {})['person'] = True
        return model, 'Pinned the robot position.' if kind == 'pin_cleaner_map' else 'Cleared the robot position pin.'
    if kind in ('pin_mower_gps', 'clear_mower_gps'):
        from services import twin_objects
        matches = [p for p in twin_objects.placed_objects(model) if p.get('id') == op.get('id')]
        if not isinstance(op.get('id'), str) or len(matches) != 1:
            raise Refused('Choose an existing mower object.')
        piece = matches[0]
        if twin_objects.kind(piece) != 'mower':
            raise Refused('That object is not a mower.')
        if kind == 'pin_mower_gps' and op.get('auto') is True and piece.get('gps_anchor'):
            return model, 'The mower GPS is already pinned.'
        try:
            piece['gps_anchor'] = (twin_objects.validate('gps_anchor', {'lat': op.get('lat'), 'lon': op.get('lon')},
                                  twin_objects.SCHEMA['kinds']['mower']['gps_anchor'])
                                  if kind == 'pin_mower_gps' else None)
        except ValueError as exc:
            raise Refused('Use a finite latitude from -90 to 90 and longitude from -180 to 180.') from exc
        if actor == 'person':
            piece.setdefault('src', {})['person'] = True
        return model, 'Pinned the mower GPS.' if kind == 'pin_mower_gps' else 'Cleared the mower GPS pin.'
    if kind == 'set_object':
        from services import twin_objects, twin_plan, twin_site_shapes
        site_shape = op.get('list') in twin_site_shapes.KINDS
        if op.get('list') in ('planting', 'furniture') or site_shape:
            name = op['list']
            pieces = twin_site_shapes.pieces(model.get('site', {}).get(name))
            index = (next((index for index, piece in enumerate(pieces) if piece.get('id') == op['id']), -1)
                     if 'id' in op else op.get('index'))
            if type(index) is not int or not 0 <= index < len(pieces):
                raise Refused('That site item is missing.')
            piece = pieces[index]
            piece_kind = name
        else:
            building = _find(model, 'buildings', op.get('building'))
            piece_kind, piece = _piece(building, op.get('id'))
            name = None
            linked_pose = (isinstance(op.get('properties'), dict) and bool(op['properties'])
                           and all(field in ('rotation', 'elevation') or
                                   field in ('pitch', 'roll') and piece.get('host') and
                                   type(value) in (int, float) and value == 0
                                   for field, value in op['properties'].items()))
            if piece_kind not in ('item', 'opening', 'anchor') or piece_kind == 'anchor' and piece.get('device') and not linked_pose:
                raise Refused('Choose a placed object without a linked device.')
        before_object = None if _batch_inplace else deepcopy(model)
        try:
            if site_shape:
                properties = op.get('properties')
                if not isinstance(properties, dict) or set(properties) != {'elevation'}:
                    raise ValueError('Choose the height above surface for this yard shape.')
                height = twin_objects.validate('elevation', properties['elevation'], twin_objects.SCHEMA['common']['elevation'])
                twin_site_shapes.update(name, piece, {'elevation': height}, model['site'].get('lot'))
            else:
                previous = deepcopy(piece) if piece_kind == 'opening' else None
                twin_objects.update(piece, op.get('properties'), name, opening=piece_kind == 'opening', plan=model)
                if piece_kind == 'opening':
                    try:
                        _opening(building, piece)
                    except ValueError as exc:
                        from services.twin_window_packages import no_room
                        raise Refused(no_room(previous, piece, str(exc))) from exc
            if piece_kind == 'anchor' and (reason := twin_model.equipment_error(piece)):
                raise Refused(reason)
        except ValueError as exc:
            raise Refused(str(exc)) from exc
        if actor == 'person':
            piece.setdefault('src', {})['person'] = True
        if piece_kind == 'opening':
            from services import twin_edit
            details = [twin_edit._value_words(field, piece.get(field)) for field in ('unit_widths', 'unit_types', 'transom')
                       if field in op.get('properties', {})]
            if details:
                return (model if _batch_inplace else twin_plan.record_compose_overrides(before_object, model)), ', '.join(details) + '.'
        return (model if _batch_inplace else twin_plan.record_compose_overrides(before_object, model)), 'Changed the object.'
    if kind == 'set_solar_source':
        roof = op.get('roof')
        if roof is not None and not any(r['id'] == roof for b in model['buildings'] for r in b.get('roofs', [])):
            raise Refused('Choose a roof for the solar ribbon.')
        matches = [b['id'] for b in model['buildings'] for r in b.get('roofs', []) if r['id'] == roof]
        owner = op.get('building') or (matches[0] if len(matches) == 1 else None)
        if roof is not None and owner not in matches:
            raise Refused('Choose the roof in its building for the solar ribbon.')
        model['solar_source_roof'] = roof
        model['solar_source_building'] = owner if roof is not None else None
        return model, 'Set the solar ribbon source.'
    if kind == 'set_ha_display':
        from services import twin_display
        if ha_catalogue is None:
            from services import twin_ha
            ha_catalogue = twin_ha.safe_catalogue()
        try:
            words = twin_display.apply_op(model, op, ha_catalogue, lambda m, d: _unplace_device(m, d, actor))
        except ValueError as exc:
            raise Refused(str(exc)) from exc
        return model, words
    if kind in ('place_device', 'unplace_device'):
        device = _device_id(op.get('device'))
        if kind == 'place_device':
            # A guessed id would be stored and never drawn; with no Home Assistant
            # the id cannot be checked, so it is kept.
            # Entity items (a device shown as separate entities) are placeable too.
            _placement_device(model, op, ha_catalogue)
            _place_device(model, op, actor)
        else:
            if not _unplace_device(model, device, actor):
                raise Refused('Nothing changed.')
        return model, 'Placed the device.' if kind == 'place_device' else 'Removed the device placement.'
    if kind in ('add_pool_feature', 'update_pool_feature', 'delete_pool_feature'):
        from services import twin_site_shapes as shapes
        pool = model['site'].get('pool')
        if not isinstance(pool, dict):
            raise Refused('Draw a pool first.')
        features = pool.setdefault('features', [])
        try:
            if kind == 'add_pool_feature':
                if set(op) - {'op', 'id', 'kind', 'polygon', 'depth_in', 'bench_in', 'bench_width_in', 'treads', 'entry_edge', 'mode', 'raise_in', 'spillover', 'materials', 'drive'}:
                    raise ValueError('Choose supported pool feature properties.')
                value = {k: v for k, v in op.items() if k != 'op'}
                from uuid import uuid4
                value['id'] = _create_id(model['site'], 'pool_feature', op) if 'id' in op else 'pool_feature:' + uuid4().hex
                features.append(shapes.pool_feature(pool, value))
            else:
                piece = next((p for p in features if p['id'] == op.get('id')), None)
                if piece is None:
                    raise ValueError('That pool feature is missing.')
                if kind == 'delete_pool_feature':
                    if set(op) - {'op', 'id'}:
                        raise ValueError('Choose a pool feature to delete.')
                    features.remove(piece)
                else:
                    if 'kind' in op:
                        raise ValueError('A pool feature keeps its kind.')
                    change = {k: v for k, v in op.items() if k not in ('op', 'id')}
                    if 'materials' in change:
                        change['materials'] = shapes.material_slots(piece['kind'], change['materials'], piece.get('materials'))
                    piece.update(change)
            pool['features'] = shapes.pool_features(pool)
        except ValueError as exc:
            raise Refused(str(exc)) from exc
        if actor == 'person':
            pool.setdefault('src', {})['person'] = True
        return model, {'add_pool_feature': 'Added the pool feature.', 'update_pool_feature': 'Changed the pool feature.',
                       'delete_pool_feature': 'Deleted the pool feature.'}[kind]
    if kind == 'make_yard_room':
        from services import twin_site_shapes
        name = op.get('list')
        pieces = twin_site_shapes.pieces(model['site'].get(name))
        piece = next((p for p in pieces if p.get('id') == op['id']), None) if op.get('id') else next((p for i, p in enumerate(pieces) if i == op.get('index', 0)), None)
        if piece is None:
            raise Refused('That ground feature is missing.')
        try:
            values = twin_site_shapes.room_from_feature(name, piece, op.get('feature'))
        except ValueError as exc:
            raise Refused(str(exc)) from exc
        return _site_op(model, {'op': 'add_site_shape', 'list': 'yard_rooms', **values}, actor, _batch_inplace=_batch_inplace)
    if kind in _SITE_OPS:
        if op.get('list') == 'yard_rooms' and 'ha_area' in op and op['ha_area'] is not None:
            from services import twin_edit
            try:
                op = {**op, 'ha_area': twin_edit._ha_area(op['ha_area'], ha_catalogue)}
            except ValueError as exc:
                raise Refused(str(exc)) from exc
        return _site_op(model, op, actor, _batch_inplace=_batch_inplace, _bed_notes=_bed_notes)
    building = _find(model, 'buildings', op.get('building'))
    before = hosts.snapshot(building)
    _roof_offsets(building, before)
    previous = deepcopy(building)
    posts_previous = previous
    deleted_words = None
    if kind == 'set' and op.get('field') == 'ha_area' and ha_catalogue is None:
        from services import twin_ha
        ha_catalogue = twin_ha.safe_catalogue()
    if kind == 'set_room_kind':
        room = _find(building, 'rooms', op.get('room'))
        if op.get('kind') not in ('room', 'porch'):
            raise Refused('Choose Room or Porch.')
        room['kind'] = op['kind']
        if room['kind'] == 'porch':
            _porch_detail(building, room)
            deleted_words = 'Made this room a porch.'
        else:
            room.pop('foundation', None)
            detail = next((p for p in building.get('porches_detail', []) if p['id'] == room['id']), None)
            if detail and detail.get('materials'):
                room['porch_materials'] = deepcopy(detail['materials'])
            building['porches_detail'] = [p for p in building.get('porches_detail', []) if p['id'] != room['id']]
            deleted_words = 'Made this porch a room.'
    elif kind == 'add_porch':
        if op.get('roof') not in ('shed', 'gable', 'none'):
            raise Refused('Choose Shed, Gable or None for the porch roof.')
        polygon, porch_host, porch_legs = _porch_outline(building, op)
        porch_id = _id(building, 'porch')
        room = {'id': porch_id, 'name': 'Porch', 'kind': 'porch', 'level': op['level'],
                'polygon': deepcopy(polygon), 'state': 'settled'}
        building['rooms'].append(room)
        for a, b in roofs._segments(polygon):
            _draw(building, op['level'], a, b, 'separator', False, actor, skip_proposals=True)
        _split_drawing(building, actor)
        hosts.carry_split(building, before)
        deleted_words = 'Added the porch.'
    elif kind in MORE_OPS:
        try:
            deleted_words = _more(building, op, ha_catalogue, model=model, actor=actor)
        except ValueError as exc:
            raise Refused(str(exc)) from exc
    elif kind in ('move_joint', 'move_joints', 'move_wall', 'move_room'):
        wall_ids = _promote_crossings(building, op, actor)
        if wall_ids is not None:
            notes.extend(hosts.follow(building, before))
            before = hosts.snapshot(building)
        _move(building, op, before, wall_ids)
    elif kind == 'delete':
        deleted_words = _delete(building, op.get('id'), before,
                                [f for rows in model.get('light_fixtures', {}).values() for f in rows]
                                + model.get('effect_fixtures', []))
    else:
        if kind == 'split_wall':
            wall = _find(building, 'walls', op.get('wall'))
            a, b = (_positions(building)[j] for j in wall['joints'])
            length, at = math.dist(a, b), _number(op.get('at'))
            if at < 1 - _EPS or length - at < 1 - _EPS:
                raise Refused(_SHORT)
            point = [a[i] + at * (b[i] - a[i]) / length for i in (0, 1)]
            if reason := twin_porch_stairs.split_span_error(building, wall, point):
                raise Refused(reason)
            split_joint = _joint(building, wall['level'], point)
        elif kind == 'draw_room':
            polygon = op.get('polygon')
            if not isinstance(polygon, list) or len(polygon) < 3:
                raise Refused('Draw a closed room with at least three corners.')
            polygon = [_point(p) for p in polygon]
            if polygon[0] == polygon[-1]:
                polygon.pop()
            if len(polygon) < 3 or twin_model._area(polygon) <= _EPS:
                raise Refused('Draw a closed room with at least three corners.')
            for a, b in zip(polygon, polygon[1:] + polygon[:1]):
                _draw(building, op.get('level'), a, b, 'solid', op.get('exterior', False), actor)
        else:
            level = (_find(building, 'rooms', op.get('room'))['level']
                     if kind == 'split_room' else op.get('level'))
            if kind == 'split_room':
                # This is a deliberate split: overlap, not the number of old
                # corners on each side, decides which part keeps the name.
                _find(building, 'rooms', op.get('room'))['joints'] = []
            _draw(building, level, op.get('from'), op.get('to'),
                  'separator' if kind == 'split_room' else op.get('kind', 'solid'),
                  op.get('exterior', False), actor)
        _split_drawing(building, actor)
        hosts.carry_split(building, before)
        if kind == 'split_wall' and 'to' in op:
            # Follow from the straight split cycle, which includes the new
            # corner. Splitting and moving remain one public op/history step.
            notes.extend(twin_model.derive(building))
            posts_previous = deepcopy(building)
            before = hosts.snapshot(building)
            move = dict(op='move_joint', joint=split_joint['id'], to=op['to'])
            wall_ids = _promote_crossings(building, move, actor)
            if wall_ids is not None:
                notes.extend(hosts.follow(building, before))
                before = hosts.snapshot(building)
            _move(building, move, before, wall_ids)
    if not preserves_room_geometry(op):
        notes.extend(twin_model.derive(building, previous=previous if kind in _ROOM_MOVES else None))
        # Only server-only edits that create or drop room ids rehost (a delete
        # only when a wall or corner goes, merging rooms); room moves keep the
        # host (and show red) to match their local previews.
        if kind in ('add_wall', 'draw_room', 'split_room') or kind == 'delete' and any(
                piece.get('id') == op.get('id') for piece in (*previous.get('walls', []), *previous.get('joints', []))):
            hosts.rehost_islands(building, before)
    if kind in twin_porch_posts.FOLLOW_OPS:
        twin_porch_posts.follow_posts(posts_previous, building)
    if kind in (*_ROOM_MOVES, 'delete') or kind == 'split_wall' and 'to' in op:
        for room in building['rooms']:
            if room.get('kind') != 'porch':
                continue
            old_room = next((r for r in previous['rooms'] if r['id'] == room['id']), None)
            if old_room and twin_model._same_outline(old_room['polygon'], room['polygon']):
                continue
            detail = next((p for p in building.get('porches_detail', []) if p.get('id') == room['id']), {})
            if reason := twin_porch_stairs.porch_stair_overlap_error(building, room, detail, model=model):
                raise Refused(reason)
            if reason := twin_porch_fireplaces.porch_fireplace_overlap_error(building, room, detail):
                raise Refused(reason)
            if reason := twin_porch_doors.porch_door_overlap_error(building, room, detail):
                raise Refused(reason)
    if kind == 'add_porch':
        room = _find(building, 'rooms', porch_id)
        if not twin_model._same_outline(room['polygon'], polygon):
            raise Refused('A wall divides this porch. Draw the porch on one side of it.')
        _porch_detail(building, room)
        if op['roof'] != 'none':
            pitch = 3 if op['roof'] == 'shed' else 6
            _more(building, {'op': 'roof_over', 'rooms': [porch_id], 'pitch': pitch, 'overhang': 1}, ha_catalogue)
            roof = building['roofs'][-1]
            roof['roof_group'] = porch_id
            a, b = (before['walls'][porch_host['id']][key] for key in ('a', 'b'))
            # A shed falls away from the host; a gable's ridge runs out from it.
            axis = 0 if abs(a[0] - b[0]) < _EPS else 1
            segments = roofs._segments(roof['area'])
            farthest = max(range(len(segments)), key=lambda i:
                           abs((segments[i][0][axis] + segments[i][1][axis]) / 2 - a[axis]))
            away = 1 if segments[farthest][0][axis] > a[axis] else -1
            winding = 1 if sum(graph._cross(c, d) for c, d in segments) > 0 else -1
            for i, (edge, (c, d)) in enumerate(zip(roof['edges'], segments)):
                normal = [winding * (d[1] - c[1]), winding * (c[0] - d[0])]
                sloped = normal[axis] * away > _EPS if op['roof'] == 'shed' else abs(c[axis] - d[axis]) > _EPS
                edge['setting'] = 'sloped' if sloped else 'gable'
            sections = roofs.to_sections(roof)
            if porch_legs:
                building['roofs'].remove(roof)
                for leg in porch_legs:
                    x,y,u,v = leg['rect']
                    _more(building, {'op':'draw_roof', 'level':roof['level'], 'plate':roof['plate'],
                                    'area':[[x,y],[u,y],[u,v],[x,v]], 'pitch':leg['pitch'],
                                    'overhang':roof['overhang']}, ha_catalogue)
                    part = building['roofs'][-1]
                    far = leg['rect'][leg['axis']+(2 if leg['away'] > 0 else 0)]
                    for edge,(c,d) in zip(part['edges'], roofs._segments(part['area'])):
                        edge.update(setting='sloped' if abs(c[leg['axis']]-far) <= _EPS
                                    and abs(d[leg['axis']]-far) <= _EPS else 'gable', pitch=leg['pitch'])
                    carry_fields(roof, part, overwrite=True)
                    part['roof_group'] = porch_id
                    building['roofs'][-1] = roofs.attach_edges(part, building['walls'], building['joints'])
                _porch_group_overhang(building, porch_id, roof['overhang'])
            elif op['roof'] == 'shed' and len(sections) > 1:
                # Native roofs partition concave areas into rectangles. Their
                # eaves need different heights to share one shed plane.
                low = segments[farthest][0][axis]
                building['roofs'].remove(roof)
                for section in sections:
                    rect = section['rect']
                    edge_at = rect[axis + (2 if away > 0 else 0)]
                    plate = roof['plate'] + away * (low - edge_at) * pitch / 12
                    _more(building, {'op': 'draw_roof', 'level': roof['level'], 'plate': plate,
                                    'area': [[rect[0], rect[1]], [rect[2], rect[1]],
                                             [rect[2], rect[3]], [rect[0], rect[3]]],
                                    'pitch': pitch, 'overhang': roof['overhang']}, ha_catalogue)
                    part = building['roofs'][-1]
                    part['edges'] = roofs.from_section(section)['edges']
                    carry_fields(roof, part, overwrite=True)
                    part['roof_group'] = porch_id
                    building['roofs'][-1] = roofs.attach_edges(part, building['walls'], building['joints'])
    if kind == 'draw_room' and op.get('name'):
        old_ids = {r['id'] for r in previous['rooms']}
        candidates = [r for r in building['rooms'] if r['id'] not in old_ids]
        if candidates:
            max(candidates, key=lambda r: twin_model._overlap(r['polygon'], polygon))['name'] = op['name']
    for roof in building['roofs']:
        normalize_support(roof, notes)
        normalize_host(roof, building, notes)
    building['roofs'] = [roofs.follow_walls(r, building['walls'], building['joints'], previous)
                         for r in building.get('roofs', [])]
    notes.extend(hosts.follow(building, before))
    _follow_roof_points(building, previous)
    _follow_roof_extensions(building, previous)
    _follow_dormers(building, before)
    solar_clear(building, previous)
    from services import twin_terrain
    terrain_error = None if _batch_inplace else twin_terrain.crossing_error(model)
    if terrain_error:
        raise Refused(terrain_error)
    twin_model.filter_checked_flags(building)
    from services import twin_floors
    twin_floors.derive_openings(building)
    from services.twin_stairs import stacking_problem
    if reason := stacking_problem(building, previous):
        raise Refused(reason)
    if actor == 'person':
        _mark_touched(building, previous, op)
    if kind == 'set' and op.get('field') == 'ha_area':
        from services import twin_ha
        for placement in twin_ha.obvious(model, op.get('id'), ha_catalogue):
            try:
                _place_device(model, placement, 'auto')
            except Refused:
                continue
    words = {'move_joint': 'Moved the corner.', 'move_joints': 'Moved the corners.', 'move_wall': 'Moved the wall.',
             'move_room': 'Moved the room.', 'add_wall': 'Added the wall.',
             'split_wall': 'Split the wall.', 'draw_room': 'Drew the room.',
             'split_room': 'Split the room.', 'delete': 'Deleted the piece.'}.get(kind, deleted_words)
    words = deleted_words or words
    return model, ' '.join(dict.fromkeys([words, *notes]))
