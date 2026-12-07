"""Yard look ops through normalization, storage, HTTP and history (isolated data)."""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.pop('HA_BASE_URL', None)
os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_yard_look_')
from services import twin_model, twin_model_bridge as bridge, twin_model_ops as ops, twin_plan


def model():
    return twin_model.normalize({'schema': 3, 'units': 'ft', 'buildings': [],
        'site': {'lot': [[0, 0], [40, 0], [40, 40], [0, 40]]}})[0]


def operation(part='lawn', values=None, **kw):
    return dict(op='set_yard_look', part=part, values={} if values is None else values, **kw)


def test_merge_clear_replace_batch_and_input_unchanged():
    base = model()
    original = copy.deepcopy(base)
    changed, words = ops.apply(base, operation(values={'cut': .7, 'tint': '#ABCDEF'}))
    assert words == 'Changed the lawn look.'
    assert base == original
    changed, _ = ops.apply(changed, operation(values={'scale': 99, 'cut': None}))
    assert changed['site']['look']['lawn'] == {'tint': '#abcdef', 'width_mm': 12}
    changed, words = ops.apply(changed, operation('water', {'waves': .8}))
    assert words == 'Changed the water look.'
    changed, _ = ops.apply(changed, operation(replace=True))
    assert changed['site']['look'] == {'water': {'waves': .8}}
    changed, _ = ops.apply(changed, operation('water', {'waves': None}))
    assert 'look' not in changed['site']
    changed, _ = ops.apply(base, {'op': 'batch', 'ops': [operation(values={'cut': .5}), operation('water', {'gusts': True})]})
    assert changed['site']['look'] == {'lawn': {'cut': .5}, 'water': {'gusts': True}}


def test_refusals_are_plain_and_atomic():
    for op, words in [(operation('roof'), 'Choose the lawn or the water.'),
                      (operation(values={'unknown': 1}), 'Unknown lawn look setting: unknown.'),
                      (operation(values={'cut': 'high'}), 'Cut has an invalid value.'),
                      (dict(op='set_yard_look', part='lawn', values=None), 'Send the look as named values.'),
                      (operation(values={'seed': True}), 'Random seed has an invalid value.'),
                      (operation(values={'gusts': True}), 'Unknown lawn look setting: gusts.')]:
        base = model()
        try:
            ops.apply(base, op)
        except ops.Refused as exc:
            assert str(exc) == words
        else:
            raise AssertionError('Invalid look accepted')
        assert 'look' not in base['site']
    base = model()
    before = copy.deepcopy(base)
    try:
        ops.apply(base, {'op': 'batch', 'ops': [operation(values={'cut': .8}),
            operation('water', {'waves': 'high'})]})
    except ops.Refused as exc:
        assert 'Wave intensity has an invalid value.' in str(exc)
    else:
        raise AssertionError('Invalid batch accepted')
    assert base == before


def test_distance_pair_clamp_auto_and_round_trip():
    near, far = 'blades_near_ft', 'blades_far_ft'
    base = model()
    changed, _ = ops.apply(base, operation(values={near: 200, far: 10}))
    assert changed['site']['look']['lawn'] == {near: 200, far: 300}
    assert twin_model.normalize(changed)[0]['site']['look'] == changed['site']['look']
    assert twin_plan.normalize(bridge.flatten(changed))[0]['site']['look'] == changed['site']['look']
    cleared, _ = ops.apply(changed, operation(values={near: None, far: None}))
    assert 'look' not in cleared['site']
    for values in ({near: 10}, {far: 80}, {near: None, far: 80}, {near: 10, far: None}):
        try:
            ops.apply(changed, operation(values=values))
        except ops.Refused:
            pass
        else:
            raise AssertionError(f'accepted incomplete distance pair: {values}')
    assert 'look' not in base['site']
    for a, b, want_a, want_b in ((9.2, 13.8, 9.2, 13.8), (9.3, 10, 9.3, 14),
                                (9.4, 14.1, 9.4, 14.1), (12.345, 20.678, 12.3, 20.7)):
        rounded, _ = ops.apply(base, operation(values={near: a, far: b}))
        assert rounded['site']['look']['lawn'] == {near: want_a, far: want_b}


def test_replace_requires_a_boolean_and_refuses_atomically():
    base, _ = ops.apply(model(), operation(values={'cut': .7, 'seed': 42}))
    before = copy.deepcopy(base)
    for replace in ('false', 'true', '', 0, 1, None, [], {}):
        for op in (operation(replace=replace),
                   {'op': 'batch', 'ops': [operation('water', {'waves': .8}), operation(replace=replace)]}):
            try:
                ops.apply(base, op)
            except ops.Refused as exc:
                prefix = 'Batch member 2 (set_yard_look) refused: ' if op['op'] == 'batch' else ''
                assert str(exc) == prefix + 'Replace must be true or false.'
            else:
                raise AssertionError(f'Invalid replace accepted: {replace!r}')
            assert base == before
    changed, _ = ops.apply(base, operation(values={'scale': 1.5}, replace=False))
    assert changed['site']['look']['lawn'] == {'cut': .7, 'seed': 42, 'width_mm': 4.5}
    cleared, _ = ops.apply(base, operation(replace=True))
    assert 'look' not in cleared['site']


def test_look_does_not_change_synthetic_house_geometry_or_other_site_fields():
    from tools.demo_seed import synthetic_plan
    base = twin_model.normalize(bridge.assemble(synthetic_plan())[0], preserve_room_polygons=True)[0]
    before = json.dumps(base, sort_keys=True)
    changed, _ = ops.apply(base, operation(values={'cut': .8}))
    changed['site'].pop('look')
    assert json.dumps(changed, sort_keys=True) == before
    reset, _ = ops.apply(base, operation(replace=True))
    assert json.dumps(reset, sort_keys=True) == before


def test_normalize_round_trip_and_absent_look_bytes():
    base = model()
    before = json.dumps(bridge.flatten(base), sort_keys=True)
    cleared, _ = ops.apply(base, operation(replace=True))
    assert json.dumps(bridge.flatten(cleared), sort_keys=True) == before
    changed, _ = ops.apply(base, operation(values={'cut': .65, 'seed': 42}))
    look = changed['site']['look']
    assert twin_model.normalize(changed)[0]['site']['look'] == look
    plan = twin_plan.normalize(bridge.flatten(changed))[0]
    assert plan['site']['look'] == look


def test_saved_plan_round_trip():
    from services import twin_store
    changed, _ = ops.apply(model(), operation(values={'cut': .65, 'seed': 42}))
    look = changed['site']['look']
    plan = twin_plan.normalize(bridge.flatten(changed))[0]
    twin_store.push_round(plan, 'build')
    assert twin_store.current()['site']['look'] == look
    assert twin_store.current_model()['site']['look'] == look
    # Read the persisted round via the public store path rather than a cached object.
    loaded = json.loads((Path(twin_store.DATA_DIR) / 'rounds' / f'{twin_store.current_id()}.json').read_text(encoding='utf-8'))
    assert loaded['site']['look'] == look


def test_parent_http_one_history_step_and_undo_redo():
    from services import twin_store
    from test_twin_model_ops_more import _client, _people, _enforced
    tokens, client = _people(), _client()
    twin_store.push_round(bridge.flatten(model()), 'build')
    before, count = twin_store.current_id(), len(twin_store.rounds())
    with _enforced():
        op = operation(values={'cut': .7})
        assert client.post('/api/house/editor/op', headers=tokens['child'], json={'op': op}).status_code == 403
        response = client.post('/api/house/editor/op', headers=tokens['parent'], json={'op': op})
        assert response.status_code == 200, response.text
        assert response.json()['plan']['site']['look']['lawn']['cut'] == .7
    after = twin_store.current_id()
    assert len(twin_store.rounds()) == count + 1
    twin_store.revert(before)
    assert 'look' not in twin_store.current()['site']
    twin_store.revert(after)
    assert twin_store.current()['site']['look']['lawn']['cut'] == .7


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
    from services import storage
    storage.db.close()
    print(f'{passed}/{len(tests)} passed')
    sys.exit(passed != len(tests))
