"""Entity-owned light fixtures: real parent HTTP ops, isolated store and snap geometry."""
import copy
import json
import os
import sys
import tempfile
import traceback
import subprocess
from pathlib import Path
from uuid import UUID, uuid4
from unittest.mock import patch

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_fixtures_')
os.environ.pop('HA_BASE_URL', None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from test_twin_ha_routes import Ctx, LIVE, seed as house_seed, ts, twin_model
from test_twin_device_controls import controller

ENTITY = 'light.landscape'
OP = '/api/house/editor/op'


def fixture(shape='point', **values):
    fields = {
        'point': {'at': [10, 10, 1]},
        'model': {'at': [10, 10, 1], 'model': 'mid_century_lounge_chair'},
        'spot': {'at': [10, 10, 6], 'aim': [12, 12, 0]},
        'line': {'path': [[10, 10, 2], [20, 10, 2]]},
        'area': {'at': [10, 10, 4], 'size_ft': [4, 2]},
    }
    return {'id': 'fixture:' + str(uuid4()), 'shape': shape, 'ref': 'absolute', **fields[shape], **values}


def seed():
    house_seed()
    def setup(m):
        m['site']['lot'] = [[-100, -100], [200, -100], [200, 200], [-100, 200]]
        m['site']['terraces'] = [{'id': 'pad1', 'polygon': [[10, 10], [20, 10], [20, 20], [10, 20]],
                                  'height': 2, 'edges': [{'edge': 'sharp', 'wall': {'material': 'stone'}} for _ in range(4)]}]
        m['site']['yard_rooms'] = [{'id': 'yard', 'name': 'Garden', 'ha_area': 'patio',
                                    'polygon': [[0, 0], [40, 0], [40, 40], [0, 40]]}]
        return m
    ts.update_model(setup)


def post(c, op, status=200, headers=None):
    before, count = ts.current_id(), len(ts.rounds())
    response = c.client.post(OP, headers=headers or c.mum, json={'op': op})
    assert response.status_code == status, response.text
    assert len(ts.rounds()) == count + (status == 200), 'each accepted op is one undoable round'
    if status != 200:
        assert ts.current_id() == before
        return response.json()
    return response.json()['model']


def add(c, f=None, entity=ENTITY):
    m = post(c, {'op': 'add_light_fixture', 'entity_id': entity, 'fixture': f or fixture()})
    return m['light_fixtures'][entity][-1]


def snapped(c, **values):
    return add(c, fixture('line', snap={'host': {'kind': 'retaining_wall', 'id': 'pad1'},
                                      'edge': {'from': [10, 10], 'to': [20, 10]}, 't0': .2, 't1': .8}, **values))


def test_add_update_delete_each_shape_round_trip():
    for shape in ('point', 'spot', 'line', 'area', 'model'):
        seed()
        with Ctx() as c:
            f = add(c, fixture(shape))
            assert f['shape'] == shape and f['id'].startswith('fixture:')
            if shape == 'spot':
                assert f['cone_deg'] == 90 and f['softness'] == .3
            if shape == 'line':
                assert f['width_in'] == .5 and f['facing'] == 'down' and f['detached'] is False
            added = ts.current_id()
            changes = {'point': {'at': [15, 15, 1]}, 'spot': {'aim': [15, 15, 0]},
                       'line': {'path': [[11, 10, 2], [21, 10, 2]]}, 'area': {'size_ft': [6, 3]},
                       'model': {'mount_normal': [0, 1, 0]}}
            m = post(c, {'op': 'update_light_fixture', 'entity_id': ENTITY, 'id': f['id'], 'change': {'share': 2, **changes[shape]}})
            assert m['light_fixtures'][ENTITY][0]['share'] == 2
            assert all(m['light_fixtures'][ENTITY][0][k] == v for k, v in changes[shape].items())
            m = post(c, {'op': 'set_light_output', 'entity_id': ENTITY, 'output_lm': 1200})
            assert m['light_fixtures_meta'][ENTITY] == {'output_lm': 1200}
            m = post(c, {'op': 'delete_light_fixture', 'entity_id': ENTITY, 'id': f['id']})
            assert ENTITY not in m.get('light_fixtures', {}), 'last deletion restores legacy resolution'
            response = c.client.post('/api/house/twin/revert', headers=c.mum, json={'round': added})
            assert response.status_code == 200, response.text
            stored = copy.deepcopy(f)
            stored.pop('model_frame', None)
            assert ts.current_model()['light_fixtures'][ENTITY] == [stored]


def test_model_validation_and_derived_input():
    from services import twin_fixtures as tf
    raw = fixture('model', mount_normal=[0, 3, 4], rotation_deg=-90, model_frame={'anchors': ['forged']})
    original = copy.deepcopy(raw)
    clean = tf.validate(raw)
    assert clean['mount_normal'] == [0, .6, .8] and clean['rotation_deg'] == 270
    assert 'model_frame' not in clean and raw == original
    assert tf.validate(fixture('model'))['mount_normal'] == [0, 0, 1]
    assert tf.validate(fixture('model', mount_normal=[0, 0, 1e-12]))['mount_normal'] == [0, 0, 1]
    assert tf.validate(fixture('model', model='polyhaven:mid_century_lounge_chair'))['model'] == 'mid_century_lounge_chair'
    assert tf.validate(clean) == clean
    for changes in ({'model': None}, {'model': []}, {'model': ''}, {'model': '../lamp'},
                    {'model': '/tmp/lamp.glb'}, {'model': 'https://example.com/lamp'},
                    {'mount_normal': [0, 0, 0]}, {'mount_normal': [0, True, 1]},
                    {'mount_normal': [0, float('nan'), 1]}, {'mount_normal': [1, 2]}):
        try:
            tf.validate(fixture('model', **changes))
        except ValueError as exc:
            assert str(exc)
        else:
            raise AssertionError(changes)


def test_model_frames_are_isolated_cached_and_missing_is_safe():
    from services import twin_fixtures as tf, twin_model_records as records
    record = {'anchors': [{'id': 'bulb', 'at': [0, 1, 0]}], 'glow': ['Bulb'], 'fix': {}, 'size': [1, 2, 1]}
    source = {ENTITY: [fixture('model'), fixture('model'), fixture()],
              'light.missing': [fixture('model', model='missing_lamp')]}
    original = copy.deepcopy(source)
    def lookup(asset):
        if asset == 'missing_lamp':
            raise KeyError(asset)
        return record
    with patch.object(records, 'get', side_effect=lookup) as get:
        result = tf.attach_model_frames(source)
        assert get.call_count == 2
    assert result['light.missing'][0]['model_frame'] is None
    assert 'model_frame' not in result[ENTITY][2]
    result[ENTITY][0]['model_frame']['anchors'][0]['at'][0] = 99
    assert record['anchors'][0]['at'][0] == 0
    assert result[ENTITY][1]['model_frame']['anchors'][0]['at'][0] == 0
    assert source == original


def test_model_fixture_placements_use_canonical_assets():
    from services import twin_objects
    model = {'light_fixtures': {
        ENTITY: [fixture(), fixture('model', model='polyhaven:mid_century_lounge_chair')],
        'light.other': [fixture('model', model='other_lamp')],
    }}
    assert twin_objects.placements(model, 'mid_century_lounge_chair') == [f'Light fixture: {ENTITY}']
    assert twin_objects.placements(model, 'polyhaven:mid_century_lounge_chair') == [f'Light fixture: {ENTITY}']


def test_imported_model_fixture_refuses_delete_and_kind_change():
    from services import twin_imports
    from test_twin_objects import glb
    seed()
    with Ctx() as c:
        asset = twin_imports.create({'lamp.glb': glb()}, 'Test lamp', 'lamp')['id']
        add(c, fixture('model', model=asset))
        url = '/api/house/editor/imports/' + asset
        response = c.client.delete(url, headers=c.mum)
        assert response.status_code == 400, response.text
        assert f'Light fixture: {ENTITY}' in response.text
        response = c.client.patch(url, headers=c.mum, json={'name': 'Test chair', 'kind': 'furniture'})
        assert response.status_code == 400, response.text
        assert twin_imports.get(asset)['kind'] == 'lamp'
        response = c.client.patch(url, headers=c.mum, json={'name': 'Renamed lamp'})
        assert response.status_code == 200, response.text
        assert (twin_imports.root() / asset / 'lamp.glb').read_bytes() == glb()


def test_imported_model_fixture_in_earlier_round_archives_on_delete():
    from services import twin_imports
    from test_twin_objects import glb
    seed()
    with Ctx() as c:
        asset = twin_imports.create({'lamp.glb': glb()}, 'Test lamp', 'lamp')['id']
        f = add(c, fixture('model', model=asset))
        placed_round = ts.current_id()
        post(c, {'op': 'delete_light_fixture', 'entity_id': ENTITY, 'id': f['id']})
        response = c.client.delete('/api/house/editor/imports/' + asset, headers=c.mum)
        assert response.status_code == 200, response.text
        entry = twin_imports.get(asset)
        assert entry and entry['archived'] is True
        assert (twin_imports.root() / asset / 'lamp.glb').read_bytes() == glb()
        response = c.client.post('/api/house/twin/revert', headers=c.mum, json={'round': placed_round})
        assert response.status_code == 200, response.text
        assert ts.current_model()['light_fixtures'][ENTITY][0]['model'] == asset


def test_editor_response_reads_each_model_record_once():
    from services import twin_model_records as records
    seed()
    with Ctx() as c:
        add(c, fixture('model'))
        with patch.object(records, 'get', wraps=records.get) as get:
            response = c.client.get('/api/house/editor/state', headers=c.mum)
        assert response.status_code == 200, response.text
        get.assert_called_once_with('mid_century_lounge_chair')
        result = response.json()
        for key in ('plan', 'model'):
            assert 'model_frame' in result[key]['light_fixtures'][ENTITY][0]
        result['plan']['light_fixtures'][ENTITY][0]['model_frame']['anchors'].append({'id': 'test'})
        assert result['model']['light_fixtures'][ENTITY][0]['model_frame']['anchors'] == []


def test_model_frame_served_fresh_and_never_stored():
    from services import twin_model_records as records, twin_fixtures as tf
    seed()
    with Ctx() as c:
        f = add(c, fixture('model', model_frame={'forged': True}))
        assert f['model_frame']['anchors'] == []
        stored = ts.current_model()
        assert 'model_frame' not in stored['light_fixtures'][ENTITY][0]
        disk = ts._read_round(ts._state(), ts.current_id())
        assert 'model_frame' not in disk['light_fixtures'][ENTITY][0]
        before = c.client.get(LIVE, headers=c.mum).json()['light_fixtures_signatures'][ENTITY]
        assert c.client.get(LIVE, headers=c.mum).json()['light_fixtures_signatures'][ENTITY] == before
        asset = f['model']
        anchors = [{'id': 'bulb', 'kind': 'light', 'at': [0, 1, 0], 'dir': [0, -1, 0]}]
        changed = records.update(asset, {'anchors': anchors}, records.get(asset)['revision'])
        after = c.client.get(LIVE, headers=c.mum).json()
        assert after['light_fixtures_signatures'][ENTITY] != before
        assert after['light_fixtures'][ENTITY][0]['model_frame']['anchors'] == changed['anchors']
        edited = post(c, {'op': 'update_light_fixture', 'entity_id': ENTITY, 'id': f['id'],
                          'change': {'rotation_deg': 45, 'model_frame': {'forged': True}}})
        assert edited['light_fixtures'][ENTITY][0]['model_frame']['anchors'] == changed['anchors']
        assert 'model_frame' not in ts.current_model()['light_fixtures'][ENTITY][0]
        for url in ('/api/house/twin', '/api/house/editor/state', f'/api/house/twin/rounds/{ts.current_id()}'):
            response = c.client.get(url, headers=c.mum)
            assert response.status_code == 200, response.text
            for key in ('plan', 'model'):
                if key in response.json():
                    assert response.json()[key]['light_fixtures'][ENTITY][0]['model_frame']['anchors'] == changed['anchors']
        # Normalization and the read bridge feed persistence, so must stay frame-free.
        from services import twin_model_bridge as bridge
        normalized, _ = twin_model.normalize(stored)
        assembled, _ = bridge.assemble(bridge.flatten(stored), previous=stored)
        for model in (stored, normalized, assembled, ts.current_model()):
            assert 'model_frame' not in model['light_fixtures'][ENTITY][0]
        missing = {**stored, 'light_fixtures': {ENTITY: [fixture('model', model='missing_lamp')]}}
        assert tf.live_layout(missing)['light_fixtures'][ENTITY][0]['model_frame'] is None


def test_model_signature_tracks_each_frame_field_and_asset():
    from services import twin_fixtures as tf, twin_model_records as records
    f = fixture('model')
    model = {'light_fixtures': {ENTITY: [f]}}
    record = {'anchors': [], 'glow': [], 'fix': {}, 'size': [1, 1, 1]}
    def signature():
        return tf.live_layout(model)['light_fixtures_signatures'][ENTITY]
    with patch.object(records, 'get', return_value=record):
        before = signature()
        for key, value in [('anchors', [{'id': 'bulb', 'at': [0, 1, 0]}]), ('glow', ['Bulb']),
                           ('fix', {'turn': 90}), ('size', [1, 2, 1])]:
            record[key] = value
            changed = signature()
            assert changed != before and signature() == changed
            before = changed
        f['model'] = 'another_lamp'
        assert signature() != before


def test_model_frames_on_legacy_plan_responses():
    from services import twin_draft, twin_director
    seed()
    with Ctx() as c:
        f = add(c, fixture('model'))
        stored = ts.current_model()
        for url, module, result in (
                ('/api/house/twin/draft', twin_draft, ({'plan': stored}, [], None)),
                ('/api/house/twin/critique', twin_director, ({'plan': stored}, None))):
            operation = 'draft' if module is twin_draft else 'critique'
            with patch.object(module, operation, return_value=result):
                response = c.client.post(url, headers=c.mum, json={})
            assert response.status_code == 200, response.text
            frame = response.json()['result']['plan']['light_fixtures'][ENTITY][0]['model_frame']
            assert frame == f['model_frame']
            assert 'model_frame' not in stored['light_fixtures'][ENTITY][0]
        response = c.client.post('/api/house/editor/edit', headers=c.mum, json={'edit': {
            'op': 'update_light_fixture', 'entity_id': ENTITY, 'id': f['id'],
            'change': {'rotation_deg': 90}}})
        assert response.status_code == 200, response.text
        for key in ('plan', 'model'):
            assert response.json()[key]['light_fixtures'][ENTITY][0]['model_frame'] == f['model_frame']
        assert 'model_frame' not in ts._read_round(ts._state(), ts.current_id())['light_fixtures'][ENTITY][0]


def test_model_conversion_keeps_identity_and_drops_incompatible_fields():
    seed()
    with Ctx() as c:
        before = add(c, fixture('spot', rotation_deg=30, offset_ft=.25, share=2))
        model = post(c, {'op': 'update_light_fixture', 'entity_id': ENTITY, 'id': before['id'],
                         'change': {'shape': 'model', 'model': 'mid_century_lounge_chair',
                                    'mount_normal': [0, 4, 0]}})
        lamp = model['light_fixtures'][ENTITY][0]
        for key in ('id', 'at', 'rotation_deg', 'offset_ft', 'share', 'ref'):
            assert lamp[key] == before[key]
        assert lamp['mount_normal'] == [0, 1, 0]
        assert not {'aim', 'cone_deg', 'softness'} & lamp.keys()
        model = post(c, {'op': 'update_light_fixture', 'entity_id': ENTITY, 'id': lamp['id'],
                         'change': {'shape': 'point'}})
        point = model['light_fixtures'][ENTITY][0]
        assert point == {key: value for key, value in before.items()
                         if key not in ('shape', 'aim', 'cone_deg', 'softness')} | {'shape': 'point'}
        assert not {'model', 'model_frame', 'mount_normal'} & point.keys()
        assert ts.current_model()['light_fixtures'][ENTITY][0] == point


def test_apply_op_strips_frames_and_missing_model_is_served_over_http():
    from services import twin_fixtures as tf
    seed()
    model = ts.current_model()
    value = fixture('model', model='missing_lamp', model_frame={'forged': True})
    tf.apply_op(model, {'op': 'add_light_fixture', 'entity_id': ENTITY, 'fixture': value})
    assert 'model_frame' not in model['light_fixtures'][ENTITY][0]
    ts.update_model(lambda _: model)
    with Ctx() as c:
        response = c.client.get(LIVE, headers=c.mum)
        assert response.status_code == 200, response.text
        assert response.json()['light_fixtures'][ENTITY][0]['model_frame'] is None
    assert 'model_frame' not in ts._read_round(ts._state(), ts.current_id())['light_fixtures'][ENTITY][0]


def test_model_placement_context_and_host_move_match_point():
    from services import twin_model_ops as ops, twin_fixtures as tf
    seed()
    model = ts.current_model()
    point = fixture(ref='floor', building='B1', level='L1')
    lamp = fixture('model', ref='floor', building='B1', level='L1')
    model['light_fixtures'] = {ENTITY: [point, lamp]}
    for op in ({'op': 'move_building', 'building': 'B1', 'to': [20, 30]},
               {'op': 'rotate_building', 'building': 'B1', 'rotation': 90},
               {'op': 'set_foundation', 'building': 'B1', 'foundation': {'mode': 'fixed', 'offset_ft': 3, 'thickness_ft': 1}}):
        model, _ = ops.apply(model, op)
        a, b = model['light_fixtures'][ENTITY]
        assert a['at'] == b['at']
        assert tf._reference(model, a, a['at']) == tf._reference(model, b, b['at'])
    # A changed host elevation must actually lift both absolute positions;
    # parity alone would also pass if neither reference followed the host.
    before = copy.deepcopy(model)
    model['buildings'][0]['base'] += 4
    tf.follow_host_moves(before, model)
    for old, new in zip(before['light_fixtures'][ENTITY], model['light_fixtures'][ENTITY]):
        old_z = old['at'][2] + tf._reference(before, old, old['at'])
        new_z = new['at'][2] + tf._reference(model, new, new['at'])
        assert new_z == old_z + 4
    with Ctx() as c:
        for value in (fixture('model', at=[300, 0, 1]), fixture('model', ref='floor', building='gone', level='L1')):
            post(c, {'op': 'add_light_fixture', 'entity_id': ENTITY, 'fixture': value}, 400)


def test_limits_refused():
    seed()
    with Ctx() as c:
        for f in (fixture('line', path=[[1, 1, 1]]), fixture('spot', cone_deg=200), fixture('line', width_in=3),
                  fixture('line', path=[[1, 1, 1]] * 65), fixture('spot', softness=1.1), fixture('area', size_ft=[0, 1]),
                  fixture(ref='floor'), fixture(share=-1), fixture('area', facing=[0, 0, 0]),
                  fixture('line', path=[[1, 1, 1], [300, 0, 1]])):
            post(c, {'op': 'add_light_fixture', 'entity_id': ENTITY, 'fixture': f}, 400)
        ts.update_model(lambda m: {**m, 'light_fixtures': {ENTITY: [fixture() for _ in range(64)]}})
        post(c, {'op': 'add_light_fixture', 'entity_id': ENTITY, 'fixture': fixture()}, 400)
        for value in (-1, True, '503'):
            post(c, {'op': 'set_light_output', 'entity_id': ENTITY, 'output_lm': value}, 400)
        post(c, {'op': 'add_light_fixture', 'entity_id': 'sensor.bad', 'fixture': fixture()}, 400)


def test_placement_ops_never_touch_fixtures():
    seed()
    ts.update_model(lambda m: {**m, 'site': {**m['site'], 'hardscape': [
        {'id': 'patio', 'polygon': [[1, 1], [9, 1], [9, 9], [1, 9]], 'material': 'paving'}]}})
    with Ctx() as c:
        # Fixtures survive the same device being placed, dragged, raised and regrouped.
        controller(c, [(ENTITY, 'Landscape')])
        for _ in range(12):
            add(c)
        before = copy.deepcopy(ts.current_model()['light_fixtures'])
        for op in [
            {'op': 'place_device', 'device': 'dev-k-light', 'building': 'B1', 'host': {'ceiling': 'kitchen', 'u': .3, 'v': .4}, 'offset': 0},
            {'op': 'place_device', 'device': 'dev-k-light', 'building': 'B1', 'host': {'ceiling': 'kitchen', 'u': .7, 'v': .8}, 'offset': 0},
            {'op': 'place_device', 'device': 'dev-k-light', 'host': {'yard_room': 'yard', 'u': .2, 'v': .3}, 'offset': 1},
            {'op': 'place_device', 'device': 'dev-k-light', 'host': {'yard_room': 'yard', 'u': .4, 'v': .5}, 'offset': 3},
            {'op': 'set_ha_display', 'device': 'dev-k-light', 'show_as': 'entities'},
            {'op': 'set_ha_display', 'device': 'dev-k-light', 'show_as': 'controls'},
            {'op': 'make_yard_room', 'list': 'hardscape', 'id': 'patio'},
            {'op': 'unplace_device', 'device': 'dev-k-light'},
        ]:
            assert post(c, op)['light_fixtures'] == before


def test_snap_follows_host_move():
    seed()
    with Ctx() as c:
        f = snapped(c)
        poly = [[13, 10], [23, 10], [23, 20], [13, 20]]
        m = post(c, {'op': 'update_pad', 'id': 'pad1', 'polygon': poly})
        moved = m['light_fixtures'][ENTITY][0]
        assert moved['path'] == [[p[0] + 3, p[1], p[2]] for p in f['path']]
        assert moved['detached'] is False
        assert twin_model.normalize(m)[0] == m


def test_snap_survives_edge_renumbering():
    seed()
    with Ctx() as c:
        f = snapped(c)
        poly = [[10, 15], [10, 10], [20, 10], [20, 20], [10, 20]]
        m = post(c, {'op': 'update_pad', 'id': 'pad1', 'polygon': poly,
                     'edges': [{'edge': 'sharp', 'wall': {'material': 'stone'}} for _ in poly]})
        assert m['light_fixtures'][ENTITY][0]['path'] == f['path']
        assert m['light_fixtures'][ENTITY][0]['detached'] is False


def test_deleted_host_detaches_and_undo_reattaches():
    seed()
    with Ctx() as c:
        f = snapped(c)
        attached = ts.current_id()
        m = post(c, {'op': 'delete_pad', 'id': 'pad1'})
        detached = m['light_fixtures'][ENTITY][0]
        assert detached['path'] == f['path'] and detached['snap'] == f['snap'] and detached['detached'] is True
        assert c.client.post('/api/house/twin/revert', headers=c.mum, json={'round': attached}).status_code == 200
        assert ts.current_model()['light_fixtures'][ENTITY] == [f]


def test_removed_edge_detaches_without_index_fallback():
    seed()
    with Ctx() as c:
        f = snapped(c)
        # Splitting the matched edge must not silently choose its first half.
        poly = [[10, 10], [15, 10], [20, 10], [20, 20], [10, 20]]
        m = post(c, {'op': 'update_pad', 'id': 'pad1', 'polygon': poly,
                     'edges': [{'edge': 'sharp', 'wall': {'material': 'stone'}} for _ in poly]})
        assert m['light_fixtures'][ENTITY][0]['path'] == f['path']
        assert m['light_fixtures'][ENTITY][0]['detached'] is True


def test_live_layout_carries_light_fixtures_and_signature():
    from services import twin_fixtures as tf
    seed()
    with Ctx() as c:
        f = add(c, fixture('spot'))
        body = c.client.get(LIVE, headers=c.mum).json()
        assert body['light_fixtures'][ENTITY] == [f]
        assert body['light_fixtures_meta'][ENTITY]['output_lm'] == 503
        sig = body['light_fixtures_signatures'][ENTITY]
        assert isinstance(sig, str) and sig
        assert tf.signature(ENTITY, [f]) == tf.signature(ENTITY, [dict(reversed(list(f.items())))])
        post(c, {'op': 'update_light_fixture', 'entity_id': ENTITY, 'id': f['id'], 'change': {'aim': [20, 10, 0]}})
        changed = c.client.get(LIVE, headers=c.panel).json()
        assert changed['light_fixtures_signatures'][ENTITY] != sig
        post(c, {'op': 'set_light_output', 'entity_id': ENTITY, 'output_lm': 700})
        assert c.client.get(LIVE, headers=c.mum).json()['light_fixtures_signatures'][ENTITY] != changed['light_fixtures_signatures'][ENTITY]
    with Ctx(available=False) as c:
        body = c.client.get(LIVE, headers=c.mum).json()
        assert body['available'] is False and body['light_fixtures'][ENTITY]


def test_parents_only():
    seed()
    with Ctx() as c:
        f = add(c)
        for op in ({'op': 'add_light_fixture', 'entity_id': ENTITY, 'fixture': fixture()},
                   {'op': 'update_light_fixture', 'entity_id': ENTITY, 'id': f['id'], 'change': {'share': 2}},
                   {'op': 'delete_light_fixture', 'entity_id': ENTITY, 'id': f['id']},
                   {'op': 'set_light_output', 'entity_id': ENTITY, 'output_lm': 900}):
            for headers in (c.kid, c.visitor, c.panel):
                post(c, op, 403, headers)


def test_legacy_model_without_fixtures_unchanged():
    seed()
    m = ts.current_model()
    out, notes = twin_model.normalize(m)
    assert out == m
    assert 'light_fixtures' not in out and 'light_fixtures_meta' not in out
    from services import twin_fixtures as tf, twin_model_bridge as bridge
    raw = json.loads((Path(__file__).parent / 'fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8'))
    with patch.object(tf, 'normalize', return_value=None):
        legacy, _ = bridge.assemble(raw)
        baseline, _ = twin_model.normalize(legacy)
    actual, _ = twin_model.normalize(legacy)
    assert json.dumps(actual, sort_keys=True) == json.dumps(baseline, sort_keys=True)


def test_normalize_isolates_malformed_fixture_and_checks_floor_host():
    from services import twin_fixtures as tf
    seed()
    m = ts.current_model()
    good = fixture(ref='floor', building='B1', level='L1')
    missing_floor = fixture(ref='floor', building='gone', level='L1')
    m['light_fixtures'] = {ENTITY: [good, fixture('spot', cone_deg=200), missing_floor]}
    out, notes = twin_model.normalize(m)
    assert out['light_fixtures'][ENTITY][0] == tf.validate(good) and len(notes) >= 1
    assert len(out['light_fixtures'][ENTITY]) == 2
    assert out['light_fixtures'][ENTITY][1]['id'] == missing_floor['id']
    assert out['light_fixtures'][ENTITY][1]['orphaned'] is True
    assert 'building and level' in out['light_fixtures'][ENTITY][1]['orphan_reason']
    assert len(m['light_fixtures'][ENTITY]) == 3, 'normalization must not mutate input'
    bad = fixture('point', at=[float('nan'), 0, 0])
    try:
        tf.validate(bad)
    except ValueError:
        pass
    else:
        raise AssertionError('nonfinite coordinate accepted')


def test_snap_endpoint_tolerance_reversal_and_all_host_kinds():
    from services import twin_fixtures as tf
    seed()
    m = ts.current_model()
    snap = {'host': {'kind': 'retaining_wall', 'id': 'pad1'}, 'edge': {'from': [20.4, 10], 'to': [10.4, 10]}, 't0': .2, 't1': .8}
    path = tf.resolve_snap(m, snap)
    assert path and abs(path[0][0] - 18) < 1e-6 and abs(path[1][0] - 12) < 1e-6
    snap['edge']['from'][0] = 20.51
    assert tf.resolve_snap(m, snap) is None
    m['site']['hardscape'] = [{'id': 'deck', 'polygon': [[1, 1], [5, 1], [5, 5], [1, 5]], 'elevation': 2}]
    m['site']['fence'] = [{'id': 'fence1', 'polyline': [[1, 1], [5, 1]], 'height': 6}]
    b = m['buildings'][0]
    b['stairs'] = [{'id': 'stair1', 'level': 'L1', 'from': [0, 0], 'to': [4, 0], 'width': 4, 'risers': 4, 'rise_to': 4}]
    for kind, host, ends in [('hardscape', 'deck', [[1, 1], [5, 1]]), ('fence', 'fence1', [[1, 1], [5, 1]]),
                             ('wall', 's1', [[100, 50], [100, 62]]), ('step', 'stair1', [[98, 51], [102, 51]])]:
        result = tf.resolve_snap(m, {'host': {'kind': kind, 'id': host}, 'edge': dict(zip(('from', 'to'), ends)), 't0': 0, 't1': 1})
        assert result and len(result) == 2 and all(len(p) == 3 for p in result), (kind, result)
    fence_snap = {'host': {'kind': 'fence', 'id': 'fence1'}, 'edge': {'from': [1, 1], 'to': [5, 1]}, 't0': .2, 't1': .8}
    baseline = tf.resolve_snap(m, fence_snap)
    for fence_type in ('plank', 'picket', 'metal', 'panel'):
        m['site']['fence'][0]['type'] = fence_type
        assert tf.resolve_snap(m, fence_snap) == baseline
        assert all(point[2] == 6 for point in baseline), 'fence top height remains unchanged'


def test_update_refuses_identity_changes_and_preserves_model_on_failure():
    seed()
    with Ctx() as c:
        f = add(c)
        for change in ({'id': fixture()['id']}, {'shape': 'area'}, {'typo': 1}, {'ref': 'floor', 'building': 'gone', 'level': 'L1'}):
            post(c, {'op': 'update_light_fixture', 'entity_id': ENTITY, 'id': f['id'], 'change': change}, 400)
        post(c, {'op': 'add_light_fixture', 'entity_id': ENTITY, 'fixture': f}, 400)
        post(c, {'op': 'delete_light_fixture', 'entity_id': ENTITY, 'id': 'missing'}, 400)


def test_concave_lot_checks_open_segments_and_vertical_runs():
    seed()
    # U-shaped lot: the closing diagonal crosses the notch, the open run does not.
    lot = [[0, 0], [10, 0], [10, 10], [7, 10], [7, 3], [3, 3], [3, 10], [0, 10]]
    ts.update_model(lambda m: {**m, 'site': {**m['site'], 'lot': lot}})
    with Ctx() as c:
        add(c, fixture('line', path=[[1, 8, 1], [1, 1, 1], [9, 1, 1], [9, 8, 1]]))
        post(c, {'op': 'add_light_fixture', 'entity_id': ENTITY,
                 'fixture': fixture('line', path=[[1, 8, 1], [9, 8, 1]])}, 400)
        add(c, fixture('line', path=[[0, 0, 0], [0, 0, 3]]))
        add(c, fixture(at=[0, 0, 1]))


def test_host_leaving_lot_keeps_detached_last_path():
    seed()
    with Ctx() as c:
        f = snapped(c)
        # Host edits must never discard the run, even when the host leaves the lot.
        m = post(c, {'op': 'update_pad', 'id': 'pad1', 'polygon': [[310, 10], [320, 10], [320, 20], [310, 20]]})
        row = m['light_fixtures'][ENTITY][0]
        assert row['path'] == f['path'] and row['detached'] is True


def test_hardscape_path_snap_is_on_boundary_not_centreline():
    from services import twin_fixtures as tf
    seed()
    m = ts.current_model()
    m['site']['hardscape'] = [{'id': 'walk', 'kind': 'path', 'points': [[0, 0], [10, 0]], 'width': 4}]
    snap = {'host': {'kind': 'hardscape', 'id': 'walk'}, 'edge': {'from': [0, 2], 'to': [10, 2]}, 't0': 0, 't1': 1}
    path = tf.resolve_snap(m, snap)
    assert path and [p[:2] for p in path] == [[0, 2], [10, 2]]


def test_wall_snap_follows_building_frame_without_moving_other_fixtures():
    seed()
    with Ctx() as c:
        point = add(c)
        wall = add(c, fixture('line', snap={'host': {'kind': 'wall', 'id': 's1'},
                                           'edge': {'from': [100, 50], 'to': [100, 62]}, 't0': 0, 't1': 1}))
        m = post(c, {'op': 'move_building', 'building': 'B1', 'to': [103, 50]})
        assert m['light_fixtures'][ENTITY][0] == point
        assert m['light_fixtures'][ENTITY][1]['path'] == [[p[0]+3, p[1], p[2]] for p in wall['path']]


def test_reference_heights_and_missing_floor_snap_are_preserved():
    from services import twin_fixtures as tf
    seed()
    m = ts.current_model()
    m['buildings'][0]['base'] = 1
    m['buildings'][0]['levels'][0]['elevation'] = 2
    with Ctx() as c:
        # Reference conversion of a cap at absolute z=2.
        ground = snapped(c, ref='ground')
        assert all(p[2] == 0 for p in ground['path'])
    snap = {'host': {'kind': 'wall', 'id': 's1'}, 'edge': {'from': [100, 50], 'to': [100, 62]}, 't0': 0, 't1': 1}
    f = fixture('line', snap=snap, ref='floor', building='B1', level='L1')
    m['light_fixtures'] = {ENTITY: [f]}
    tf.normalize(m, [])
    assert all(p[2] == 9 for p in m['light_fixtures'][ENTITY][0]['path'])
    old = copy.deepcopy(m['light_fixtures'][ENTITY][0]['path'])
    m['buildings'] = []
    tf.normalize(m, [])
    assert m['light_fixtures'][ENTITY][0]['path'] == old
    assert m['light_fixtures'][ENTITY][0]['detached'] is True


def test_flat_read_round_preserves_owned_fixtures_and_output():
    seed()
    with Ctx() as c:
        f = add(c)
        post(c, {'op': 'set_light_output', 'entity_id': ENTITY, 'output_lm': 1200})
        # Builds/flat edits normalize schema 2 before assembling against the current model.
        ts.update_current(lambda plan: plan, 'edit')
        m = ts.current_model()
        assert m['light_fixtures'][ENTITY] == [f]
        assert m['light_fixtures_meta'][ENTITY] == {'output_lm': 1200}


def test_path_boundary_math_matches_existing_render_geometry():
    from services import twin_fixtures as tf
    paths = [
        {'points': [[0, 0], [10, 0]], 'width': 4},
        {'points': [[0, 0], [10, 0], [10, 10]], 'width': 3, 'corner': 'mitred'},
        {'points': [[0, 0], [10, 0], [10, 10]], 'width': 3, 'corner': 'rounded', 'radius': 2},
        {'points': [[0, 0], [8, 2], [10, 10], [20, 15]], 'width': 3, 'smooth': True},
        {'points': [[0, 0], [10, 0], [0, 1]], 'width': 3},
    ]
    module = (Path(__file__).resolve().parents[1] / 'static/twin/path_shapes.js').as_uri()
    script = f'import {{pathOutline}} from {json.dumps(module)}; console.log(JSON.stringify({json.dumps(paths)}.map(pathOutline)));'
    result = subprocess.run(['node', '--input-type=module', '-e', script], capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
    for path, expected in zip(paths, json.loads(result.stdout)):
        actual = tf._path_outline(path)
        assert len(actual) == len(expected)
        assert all(abs(x-y) < 1e-8 for a, b in zip(actual, expected) for x, y in zip(a, b))


def test_null_point_widths_use_base_width():
    from services import twin_fixtures as tf
    for shape in ({}, {'corner': 'rounded', 'radius': 2}, {'smooth': True}):
        path = {'points': [[0, 0], [10, 0], [10, 10]], 'width': 4, **shape}
        assert tf._path_outline({**path, 'widths': None}) == tf._path_outline(path)


def test_point_width_boundaries_match_javascript():
    from services import twin_fixtures as tf
    paths = [
        {'points': [[0, 0], [10, 0], [20, 0]], 'width': 4, 'widths': [4, 4, 10], 'width_blend': 'smooth'},
        {'points': [[0, 0], [10, 0], [10, 10]], 'width': 4, 'widths': [None, 6, 10], 'smooth': True},
        {'points': [[0, 0], [10, 0], [10, 10]], 'width': 4, 'widths': [4, 6, 10], 'corner': 'rounded', 'radius': 2},
        {'points': [[0, 0], [10, 0], [20, 0]], 'width': 4, 'widths': [10, 6, 2], 'width_blend': 'straight'},
    ]
    module = (Path(__file__).resolve().parents[1] / 'static/twin/path_shapes.js').as_uri()
    script = f'import {{pathOutline}} from {json.dumps(module)}; console.log(JSON.stringify({json.dumps(paths)}.map(pathOutline)));'
    result = subprocess.run(['node', '--input-type=module', '-e', script], capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
    for path, expected in zip(paths, json.loads(result.stdout)):
        actual = tf._path_outline(path)
        assert len(actual) == len(expected)
        assert all(abs(x-y) < 1e-8 for a, b in zip(actual, expected) for x, y in zip(a, b))
    flare = tf._path_outline(paths[0])
    assert any(abs(x-12.5) < 1e-8 and abs(abs(y)-4.9375/2) < 1e-8 for x, y in flare)
    left = flare[:len(flare)//2]
    assert all(b[0]-a[0] <= 1+1e-8 for a, b in zip(left, left[1:]) if a[0] >= 10)


def test_update_can_change_shape_while_keeping_stable_id():
    seed()
    with Ctx() as c:
        f = add(c, fixture('spot'))
        m = post(c, {'op': 'update_light_fixture', 'entity_id': ENTITY, 'id': f['id'],
                     'change': {'shape': 'line', 'path': [[1, 1, 1], [5, 1, 1]]}})
        line = m['light_fixtures'][ENTITY][0]
        assert line['shape'] == 'line' and line['id'] == f['id']
        assert not set(line) & {'at', 'aim', 'cone_deg', 'softness'}


def test_placement_does_not_rewrite_snap_endpoints_or_area_normal():
    seed()
    raw = fixture('line', snap={'host': {'kind': 'retaining_wall', 'id': 'pad1'},
                                'edge': {'from': [10, 10], 'to': [20, 10]}, 't0': 0, 't1': 1})
    ts.update_model(lambda m: {**m, 'light_fixtures': {ENTITY: [raw, fixture('area', facing=[5, 8, 11])]}})
    before = json.dumps(ts.current_model()['light_fixtures'], sort_keys=True)
    with Ctx() as c:
        m = post(c, {'op': 'place_device', 'device': 'dev-k-light', 'building': 'B1',
                     'host': {'ceiling': 'kitchen', 'u': .4, 'v': .4}, 'offset': 0})
        assert json.dumps(m['light_fixtures'], sort_keys=True) == before


def test_output_and_share_do_not_inherit_the_coordinate_limit():
    seed()
    with Ctx() as c:
        f = add(c, fixture(share=200000))
        assert f['share'] == 200000
        m = post(c, {'op': 'set_light_output', 'entity_id': ENTITY, 'output_lm': 200000})
        assert m['light_fixtures_meta'][ENTITY]['output_lm'] == 200000


def test_lot_shrink_keeps_fixture_flagged_orphaned():
    seed()
    with Ctx() as c:
        before = [add(c, fixture(shape)) for shape in ('point', 'spot', 'line', 'area')]
        ts.update_current(lambda m: {**m, 'site': {**m['site'], 'lot': [[0, 0], [8, 0], [8, 8], [0, 8]]}}, 'edit')
        rows = ts.current_model()['light_fixtures'][ENTITY]
        assert len(rows) == len(before)
        for old, row in zip(before, rows):
            assert row['orphaned'] is True and 'lot' in row['orphan_reason']
            assert {k: v for k, v in row.items() if k not in ('orphaned', 'orphan_reason')} == old
        body = c.client.get(LIVE, headers=c.mum).json()
        assert body['light_fixtures'][ENTITY] == rows


def test_building_removal_keeps_floor_fixture_flagged_orphaned():
    seed()
    with Ctx() as c:
        floor = add(c, fixture(ref='floor', building='B1', level='L1'))
        ground = add(c)
        post(c, {'op': 'delete', 'piece': 'B1', 'building': 'B1'})
        ts.remove_building('B1')
        rows = ts.current_model()['light_fixtures'][ENTITY]
        assert len(rows) == 2
        assert rows[0]['id'] == floor['id'] and rows[0]['at'] == floor['at']
        assert rows[0]['orphaned'] is True and 'building and level' in rows[0]['orphan_reason']
        assert rows[1] == ground


def test_context_restored_clears_orphaned():
    for context in ('lot', 'floor'):
        seed()
        with Ctx() as c:
            f = add(c, fixture(ref='floor', building='B1', level='L1') if context == 'floor' else fixture())
            original = ts.current_model()
            if context == 'lot':
                ts.update_model(lambda m: {**m, 'site': {**m['site'], 'lot': [[0, 0], [8, 0], [8, 8], [0, 8]]}})
            else:
                post(c, {'op': 'delete', 'piece': 'B1', 'building': 'B1'})
                ts.remove_building('B1')
            assert ts.current_model()['light_fixtures'][ENTITY][0]['orphaned'] is True
            ts.update_model(lambda m: {**m, 'buildings': original['buildings'], 'site': original['site']})
            restored = ts.current_model()['light_fixtures'][ENTITY][0]
            assert restored == f
            assert 'orphaned' not in restored and 'orphan_reason' not in restored
            assert twin_model.normalize(ts.current_model())[0] == ts.current_model()


def test_orphan_edits_validate_only_the_target_and_can_repair_it():
    seed()
    with Ctx() as c:
        f = add(c)
        ts.update_model(lambda m: {**m, 'site': {**m['site'], 'lot': [[0, 0], [8, 0], [8, 8], [0, 8]]}})
        post(c, {'op': 'update_light_fixture', 'entity_id': ENTITY, 'id': f['id'], 'change': {'share': 2}}, 400)
        add(c, fixture(at=[3, 3, 1]))
        assert ts.current_model()['light_fixtures'][ENTITY][0]['orphaned'] is True
        m = post(c, {'op': 'update_light_fixture', 'entity_id': ENTITY, 'id': f['id'], 'change': {'at': [4, 4, 1]}})
        assert m['light_fixtures'][ENTITY][0]['at'] == [4, 4, 1]
        assert 'orphaned' not in m['light_fixtures'][ENTITY][0]
        assert 'orphan_reason' not in m['light_fixtures'][ENTITY][0]


def test_fixture_ids_require_canonical_uuid():
    from services import twin_fixtures as tf
    seed()
    uid = UUID('12345678-1234-4abc-8123-123456789abc')
    with Ctx() as c:
        for text in ('{' + str(uid) + '}', uid.urn, uid.hex, str(uid).upper()):
            f = fixture(id='fixture:' + text)
            try:
                tf.validate(f)
            except ValueError:
                pass
            else:
                raise AssertionError('accepted noncanonical UUID: ' + text)
            post(c, {'op': 'add_light_fixture', 'entity_id': ENTITY, 'fixture': f}, 400)
        assert add(c, fixture(id='fixture:' + str(uid)))['id'] == 'fixture:' + str(uid)


def test_area_corners_and_rotation_must_fit_lot():
    seed()
    ts.update_model(lambda m: {**m, 'site': {**m['site'], 'lot': [[0, 0], [10, 0], [10, 10], [0, 10]]}})
    with Ctx() as c:
        for f in (fixture('area', at=[5, 5, 2], size_ft=[12, 12]),
                  fixture('area', at=[5, 5, 2], size_ft=[8, 8], rotation_deg=45),
                  fixture('area', at=[5, 5, 2], size_ft=[12, 2], rotation_deg=90)):
            post(c, {'op': 'add_light_fixture', 'entity_id': ENTITY, 'fixture': f}, 400)
        f = add(c, fixture('area', at=[5, 5, 2], size_ft=[8, 8]))
        post(c, {'op': 'update_light_fixture', 'entity_id': ENTITY, 'id': f['id'], 'change': {'rotation_deg': 45}}, 400)
        assert add(c, fixture('area', at=[5, 5, 2], size_ft=[6, 6], rotation_deg=45))


def test_output_and_share_caps_refused():
    from services import twin_fixtures as tf
    seed()
    with Ctx() as c:
        f = add(c, fixture(share=1e6))
        m = post(c, {'op': 'set_light_output', 'entity_id': ENTITY, 'output_lm': 1e6})
        assert m['light_fixtures_meta'][ENTITY]['output_lm'] == 1e6
        for value in (1e6 + 1, 1e12):
            post(c, {'op': 'set_light_output', 'entity_id': ENTITY, 'output_lm': value}, 400)
            post(c, {'op': 'add_light_fixture', 'entity_id': ENTITY, 'fixture': fixture(share=value)}, 400)
            post(c, {'op': 'update_light_fixture', 'entity_id': ENTITY, 'id': f['id'], 'change': {'share': value}}, 400)
        raw = ts.current_model()
        raw['light_fixtures_meta'][ENTITY]['output_lm'] = 1e6 + 1
        raw['light_fixtures'][ENTITY].append(fixture(share=1e6 + 1))
        notes = []
        tf.normalize(raw, notes)
        assert raw['light_fixtures'][ENTITY] == [f]
        assert ENTITY not in raw['light_fixtures_meta'] and len(notes) == 2


def test_duplicate_ids_across_entities_are_dropped_with_note():
    seed()
    m = ts.current_model()
    first, other = fixture(), fixture()
    m['light_fixtures'] = {ENTITY: [first], 'switch.garden': [copy.deepcopy(first), other]}
    out, notes = twin_model.normalize(m)
    assert out['light_fixtures'] == {ENTITY: [first], 'switch.garden': [other]}
    assert any('Duplicate fixture id' in note for note in notes)
    assert m['light_fixtures']['switch.garden'] == [first, other]


def test_facing_does_not_offset_the_stored_host_edge():
    seed()
    with Ctx() as c:
        for facing in ('down', 'out', 'up', 'in'):
            assert snapped(c, facing=facing)['path'] == [[12, 10, 2], [18, 10, 2]]


def test_camera_views_roundtrip_validation_parent_gate_and_undo():
    seed()
    with Ctx() as c:
        original = ts.current_id()
        view = {'at': [10, 10, 6], 'aim': [30, 10, 0], 'fov_deg': 70}
        operation = {'op': 'set_camera_view', 'entity_id': 'camera.front', 'view': view}
        m = post(c, operation)
        assert m['camera_views'] == {'camera.front': {k: v for k, v in view.items() if k != 'at'}}
        assert twin_model.normalize(m)[0]['camera_views'] == m['camera_views']
        assert c.client.get(LIVE, headers=c.mum).json()['camera_views'] == m['camera_views']
        for bad in ({**view, 'fov_deg': 180}, {**view, 'aim': [True, 0, 0]}, {**view, 'aim': [0, 0]}):
            post(c, {**operation, 'view': bad}, 400)
        post(c, {**operation, 'entity_id': 'light.front'}, 400)
        post(c, operation, 403, c.kid)
        response = c.client.post('/api/house/twin/revert', headers=c.mum, json={'round': original})
        assert response.status_code == 200, response.text
        assert not ts.current_model().get('camera_views')


def test_share_can_return_to_automatic():
    seed()
    with Ctx() as c:
        f = add(c, fixture(share=2))
        m = post(c, {'op': 'update_light_fixture', 'entity_id': ENTITY, 'id': f['id'], 'change': {'share': None}})
        assert 'share' not in m['light_fixtures'][ENTITY][0]


def test_camera_view_keeps_legacy_facing_and_survives_flat_reads():
    from services import twin_model_bridge as bridge
    seed()
    with Ctx() as c:
        def place(m):
            m['buildings'][0]['devices'] = [{'id': 'camera-front', 'device': 'dev-camera',
                'host': {'floor': 'kitchen', 'u': .2, 'v': .3}, 'offset': 5, 'facing_deg': 30}]
            return m
        ts.update_model(place)
        catalogue = {'available': True, 'areas': [{'area_id': 'kitchen'}], 'devices': [
            {'device_id': 'dev-camera', 'kind': 'camera', 'name': 'Front', 'entity_id': 'camera.front',
             'entities': ['camera.front'], 'area_id': 'kitchen'}]}
        with patch('services.twin_ha.safe_catalogue', return_value=catalogue):
            old = c.client.get(LIVE, headers=c.mum).json()['markers'][0]
            assert old['facing_deg'] == 120 and 'camera_view' not in old
            view = {'at': [100, 50, 5], 'aim': [*old['at'][:1], old['at'][1] - 20, 0]}
            m = post(c, {'op': 'set_camera_view', 'entity_id': 'camera.front', 'view': view})
            assert m['camera_views']['camera.front']['fov_deg'] == 90
            assert m['buildings'][0]['devices'][0]['facing_deg'] == 180
            marker = c.client.get(LIVE, headers=c.mum).json()['markers'][0]
            assert marker['facing_deg'] == 270 and marker['camera_view'] == m['camera_views']['camera.front']
            def relocate(model):
                b = model['buildings'][0]
                b['devices'][0]['host']['u'] = .7
                b['position'] = [110, 60]
                b['rotation'] = 180
                return model
            ts.update_model(relocate)
            moved = c.client.get(LIVE, headers=c.mum).json()['markers'][0]
            import math
            expected = math.degrees(math.atan2(view['aim'][1] - moved['at'][1], view['aim'][0] - moved['at'][0])) % 360
            assert moved['at'] != marker['at'] and moved['facing_deg'] == expected
            assert moved['camera_view'] == marker['camera_view']
        flat = bridge.flatten(m)
        flat.pop('camera_views')
        restored, _ = bridge.assemble(flat, m)
        assert restored['camera_views'] == m['camera_views']



def test_camera_view_discards_legacy_origin_and_accepts_aim_only_over_http():
    seed()
    with Ctx() as c:
        view = {'at': [10, 10, 6], 'aim': [30, 10, 0], 'fov_deg': 70}
        m = post(c, {'op': 'set_camera_view', 'entity_id': 'camera.front', 'view': view})
        expected = {'aim': view['aim'], 'fov_deg': 70}
        assert m['camera_views']['camera.front'] == expected
        legacy = copy.deepcopy(m)
        legacy['camera_views']['camera.front']['at'] = [999, 999, 999]
        assert twin_model.normalize(legacy)[0]['camera_views']['camera.front'] == expected
        m = post(c, {'op': 'set_camera_view', 'entity_id': 'camera.front', 'view': expected})
        assert m['camera_views']['camera.front'] == expected


def test_straight_down_camera_aim_keeps_previous_legacy_facing():
    seed()
    with Ctx() as c:
        def place(m):
            m['buildings'][0]['devices'] = [{'id': 'camera-front', 'device': 'dev-camera',
                'host': {'floor': 'kitchen', 'u': .2, 'v': .3}, 'offset': 5, 'facing_deg': 30}]
            return m
        ts.update_model(place)
        catalogue = {'available': True, 'areas': [{'area_id': 'kitchen'}], 'devices': [
            {'device_id': 'dev-camera', 'kind': 'camera', 'name': 'Front', 'entity_id': 'camera.front',
             'entities': ['camera.front'], 'area_id': 'kitchen'}]}
        with patch('services.twin_ha.safe_catalogue', return_value=catalogue):
            old = c.client.get(LIVE, headers=c.mum).json()['markers'][0]
            m = post(c, {'op': 'set_camera_view', 'entity_id': 'camera.front',
                        'view': {'at': old['at'], 'aim': [*old['at'][:2], old['at'][2] - 5]}})
            assert m['buildings'][0]['devices'][0]['facing_deg'] == 30
            marker = c.client.get(LIVE, headers=c.mum).json()['markers'][0]
            assert marker['facing_deg'] == old['facing_deg']



def test_camera_view_limits_and_ignored_origin():
    seed()
    with Ctx() as c:
        view = {'aim': [2000, 0, 0], 'at': 'ignored legacy input'}
        m = post(c, {'op': 'set_camera_view', 'entity_id': 'camera.front', 'view': view})
        assert m['camera_views']['camera.front'] == {'aim': [2000, 0, 0], 'fov_deg': 90}
        for aim in ([2000.01, 0, 0], [1500, 1500, 0], [0, 0, 2001]):
            error = post(c, {'op': 'set_camera_view', 'entity_id': 'camera.front', 'view': {'aim': aim}}, 400)
            assert '2000 feet' in str(error)
        def fill(m):
            m['camera_views'] = {f'camera.c{i}': {'aim': [0, 10, 0], 'fov_deg': 90} for i in range(64)}
            return m
        ts.update_model(fill)
        error = post(c, {'op': 'set_camera_view', 'entity_id': 'camera.extra', 'view': {'aim': [1, 2, 3]}}, 400)
        assert 'at most 64 camera views' in str(error)
        m = post(c, {'op': 'set_camera_view', 'entity_id': 'camera.c0', 'view': {'aim': [1, 2, 3]}})
        assert len(m['camera_views']) == 64 and m['camera_views']['camera.c0']['aim'] == [1, 2, 3]
        m['camera_views']['camera.extra'] = {'aim': [1, 2, 3]}
        normalized, notes = twin_model.normalize(m)
        assert len(normalized['camera_views']) == 64 and any('64 camera views' in n for n in notes)


def test_stepped_neighbour_detaches_at_absolute_points_without_moving_pad_frame():
    from services.twin_fixtures import _anchor_frame, follow_host_moves
    from services.twin_terrain import wall_top
    host = {'id': 'host', 'polygon': [[10, 10], [20, 10], [20, 20], [10, 20]],
            'height': 1, 'blend': 0, 'edges': [
                {'edge': 'sharp', 'wall': {'top': 'stepped', 'above_in': 6}},
                {'edge': 'sharp'}, {'edge': 'sharp', 'wall': {'top': 'follow'}}, {'edge': 'sharp'}]}
    neighbour = {'id': 'neighbour', 'polygon': [[10, 0], [20, 0], [20, 10], [10, 10]],
                 'height': 2, 'blend': 0, 'edges': [{'edge': 'sharp'} for _ in range(4)]}
    anchor = {'host': {'kind': 'retaining_wall', 'id': 'host'}, 'local': [5, 10, 0]}
    before = {'buildings': [], 'site': {'terraces': [host, neighbour]}, 'light_fixtures': {ENTITY: [
        fixture(at=[15, 20, 1], anchor=anchor),
        fixture('line', path=[[15, 20, 1], [15, 10, 2.5]],
                anchors=[copy.deepcopy(anchor), {'host': anchor['host'], 'local': [5, 0, 1.5]}])
    ]}}
    old = _anchor_frame(before, anchor['host'])
    after = copy.deepcopy(before)
    after['site']['terraces'][1]['height'] = 4
    new = _anchor_frame(after, anchor['host'])
    assert old[1] == new[1] == [([10, 10, 1], [0, 0, 0])]
    assert wall_top(before['site']['terraces'], host, 0) == 2.5
    assert wall_top(after['site']['terraces'], host, 0) == 4.5
    assert old[0] != new[0], 'a changed stepped top is a reshape'
    follow_host_moves(before, after)
    point, line = after['light_fixtures'][ENTITY]
    assert point['at'] == [15, 20, 1] and point.get('anchor') is None
    assert line['path'] == [[15, 20, 1], [15, 10, 2.5]] and line['anchors'] == [None, None]
    # Changes on edge 2 must also participate; follow-only pads retain their geometry.
    for top in ('follow', 'stepped'):
        variant = copy.deepcopy(before)
        variant['site']['terraces'][0]['edges'][0]['wall']['top'] = 'follow'
        variant['site']['terraces'][0]['edges'][2]['wall']['top'] = top
        variant['site']['terraces'][1]['polygon'] = [[10, 20], [20, 20], [20, 30], [10, 30]]
        raised = copy.deepcopy(variant)
        raised['site']['terraces'][1]['height'] = 4
        left, right = [_anchor_frame(p, anchor['host']) for p in (variant, raised)]
        assert left[1] == right[1] == old[1]
        assert (left[0] == right[0]) == (top == 'follow')


def test_cleaner_configuration_does_not_reshape_fixture_host():
    from services.twin_fixtures import _anchor_geometry
    before = {'items': [{'id': 'robot', 'object_kind': 'robot_vacuum',
                         'host': {'floor': 'studio'}, 'vacuum_entity': None, 'dock': None},
                        {'id': 'home-dock', 'object_kind': 'cleaner_dock', 'host': {'floor': 'studio'}}]}
    after = copy.deepcopy(before)
    after['items'][0].update(vacuum_entity='vacuum.test_robot', dock='home-dock')
    after['items'][1].update(robot='robot', map_anchor={'x': 1, 'y': 2}, map_rotation_deg=34, map_mirror=True)
    assert _anchor_geometry(before) == _anchor_geometry(after)
    after['items'][0]['host']['floor'] = 'hall'
    assert _anchor_geometry(before) != _anchor_geometry(after)


if __name__ == '__main__':
    tests = [v for k, v in sorted(globals().items()) if k.startswith('test_')]
    passed = 0
    for test in tests:
        try:
            test()
            passed += 1
            print('ok  ', test.__name__)
        except Exception:
            print('FAIL', test.__name__)
            traceback.print_exc(limit=6)
    print(f'{passed}/{len(tests)} passed')
    sys.exit(passed != len(tests))
