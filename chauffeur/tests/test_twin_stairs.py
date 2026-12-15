"""Stairs through real model ops, bridge, HTTP and persisted undo/redo."""
import copy
import json
import math
import os
import tempfile

os.environ.pop('HA_BASE_URL', None)
os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_stairs_')
from test_twin_model_ops_more import _house, _b, _people, _client, _enforced
from services import twin_model, twin_plan, twin_model_bridge as bridge, twin_model_ops as ops, twin_store


def railing_rules():
    model = _house(2)
    _b(model)['levels'][1]['elevation'] = 9
    bid = _b(model)['id']
    add = {'op': 'add_stair', 'building': bid, 'level': 'L1', 'from': [1, 2], 'to': [13, 2], 'to_level': 'L2'}
    defaults = {'look': 'wood_spindles', 'left': 'auto', 'right': 'auto', 'guard': True}
    changed = ops.apply(model, add)[0]
    stair = _b(changed)['stairs'][0]
    assert stair['railing'] == defaults and stair['rail'] == 'both'
    update = {'op': 'update_stair', 'building': bid, 'id': stair['id']}
    invalid = [False, True, 0, '', [], 'posts', {'look': 'glass'}, {'left': 'both'},
               {'right': None}, {'guard': 1}, {'guard': 'true'}, {'extra': 'wall'},
               {'look': []}, {'left': {}}, {'right': False}]
    for operation, source in ((add, model), (update, changed)):
        for value in invalid:
            before = copy.deepcopy(source)
            try:
                ops.apply(source, {**operation, 'railing': value})
            except ops.Refused as exc:
                assert str(exc) == 'Choose a railing look and sides.', str(exc)
            else:
                raise AssertionError(f'Accepted invalid railing {value!r}')
            assert source == before
        for value in ({}, {'look': 'posts'}, {'left': 'wall', 'right': 'none', 'guard': False},
                      {'look': 'metal_spindles', 'left': 'open'}, {'look': 'knee_wall'}):
            result = ops.apply(source, {**operation, 'railing': value})[0]
            assert _b(result)['stairs'][0]['railing'] == {**defaults, **value}
        removed = ops.apply(source, {**operation, 'railing': None})[0]
        assert 'railing' not in _b(removed)['stairs'][0]
    for value in invalid + [None]:
        raw = bridge.flatten(changed)
        _b(raw)['stairs'][0]['railing'] = value
        normalized, notes = twin_plan.normalize(raw)
        assert 'railing' not in _b(normalized)['stairs'][0]
        assert f'Dropped invalid stair railing on {stair["id"]}; expected look and sides.' in notes
    raw = bridge.flatten(changed)
    _b(raw)['stairs'][0]['railing'] = {'right': 'wall'}
    normalized, _ = twin_plan.normalize(raw)
    assert _b(normalized)['stairs'][0]['railing'] == {**defaults, 'right': 'wall'}
    assert _b(bridge.assemble(bridge.flatten(changed))[0])['stairs'][0]['railing'] == defaults
    print('PASS railing defaults, immutable validation, sanitiser and bridge')


def stacking_and_parity():
    from services.twin_stairs import stair_opening
    from twin_editor_dom import PRELUDE, run_node
    from pathlib import Path
    model = _house(2)
    building = _b(model)
    building['levels'].append({'id': 'L3', 'elevation': 18, 'ceiling': 9})
    for level, elevation in zip(building['levels'], (0, 9, 18)):
        level['elevation'] = elevation
    bid = building['id']
    add = {'op': 'add_stair', 'building': bid, 'level': 'L1', 'to_level': 'L2', 'from': [1, 2], 'to': [13, 2]}
    lower = ops.apply(model, add)[0]
    upper_op = {**add, 'level': 'L2', 'to_level': 'L3'}
    stack = ops.apply(lower, upper_op)[0]
    assert len(_b(stack)['stairs']) == 2
    cases = []

    def refusal(source, operation, message):
        before = copy.deepcopy(source)
        try:
            ops.apply(source, operation)
        except ops.Refused as exc:
            assert str(exc) == message, str(exc)
        else:
            raise AssertionError('Accepted invalid stack')
        assert before == source

    solid_message = 'Use closed or open for a stair above another flight.'
    foot_message = 'The foot of this stair is over the opening below.'
    refusal(lower, {**upper_op, 'style': 'solid'}, solid_message)
    refusal(lower, {**upper_op, 'from': [5, 2], 'to': [17, 2]}, foot_message)
    full = ops.apply(model, {**add, 'opening': 'full'})[0]
    refusal(full, upper_op, foot_message)
    refusal(full, {**upper_op, 'style': 'solid'}, solid_message)  # solid rule first
    lower_id = _b(stack)['stairs'][0]['id']
    refusal(stack, {'op': 'update_stair', 'building': bid, 'id': lower_id, 'opening': 'full'}, foot_message)
    for style in ('closed', 'open'):
        assert len(_b(ops.apply(lower, {**upper_op, 'style': style})[0])['stairs']) == 2
    for state in ('ghost', 'proposal'):
        inactive = copy.deepcopy(full)
        _b(inactive)['stairs'][0]['state'] = state
        assert len(_b(ops.apply(inactive, {**upper_op, 'style': 'solid'})[0])['stairs']) == 2
    # Positive area only: a shared side does not collide.
    assert len(_b(ops.apply(full, {**upper_op, 'from': [1, 5], 'to': [13, 5], 'style': 'solid'})[0])['stairs']) == 2
    for legacy_style in ('solid', 'closed'):
        legacy = copy.deepcopy(stack)
        _b(legacy)['stairs'][0].pop('opening')
        _b(legacy)['stairs'][1]['style'] = legacy_style
        edited = ops.apply(legacy, {'op': 'update_stair', 'building': bid, 'id': lower_id, 'rail': 'left'})[0]
        assert len(_b(edited)['stairs']) == 2
        cases.append({'building': _b(legacy), 'stair': _b(legacy)['stairs'][1], 'previous': _b(legacy), 'message': None})
        upper = _b(legacy)['stairs'][1]
        message = solid_message if legacy_style == 'solid' else foot_message
        refusal(legacy, {'op': 'update_stair', 'building': bid, 'id': upper['id'], 'width': 4}, message)
        cases.append({'building': _b(legacy), 'stair': {**upper, 'width': 4}, 'previous': _b(legacy), 'message': message})
    for source, style, message in ((lower, 'solid', solid_message), (full, 'closed', foot_message), (full, 'solid', solid_message), (lower, 'closed', None)):
        candidate = {**_b(stack)['stairs'][1], 'style': style}
        cases.append({'building': _b(source), 'stair': candidate, 'message': message})
    for case in cases:
        case['building'] = {**case['building'], 'walls': [], 'openings': []}
    parity = []
    for opening in (None, 'full', 'headroom'):
        for a, b in (([1, 2], [25, 2]), ([8, -2], [-4, 16])):
            for start, elevation in ((0, 9), (0, 18), (9, 18), (0, 99), (0, 1)):
                for style in ('closed', 'solid'):
                    for risers in (15, 29):
                        for inset in (0, .01, 2):
                            stair = {'from': a, 'to': b, 'width': 3, 'rise_to': 18, 'style': style, 'risers': risers}
                            if opening:
                                stair['opening'] = opening
                            cut = {'start': start, 'elevation': elevation}
                            expected = stair_opening(stair, inset, cut)
                            if opening == 'headroom' and expected:
                                run = math.dist(a, b)
                                pitch, step = (18 - start) / run, (18 - start) / risers
                                nosing = 1 / 12 if style == 'closed' else 0
                                u0 = max(0, min(run, (elevation - .8 - 80 / 12 - start - step) / pitch - nosing))
                                along = sum((expected[0][i] - a[i]) * (b[i] - a[i]) for i in (0, 1)) / run
                                assert math.isclose(along, u0 + inset, abs_tol=1e-10), (style, risers, along, u0)
                            parity.append({'stair': stair, 'inset': inset, 'cut': cut, 'expected': expected})
    code, output = run_node(PRELUDE + r'''
const {stairOpening}=await import(file('static/twin/twin_ceilings.js'));
const {stairProblem}=await import(file('static/twin/editor/local_ops.js'));
for(const c of input.parity){const got=stairOpening(c.stair,c.inset,c.cut);assert.equal(got.length,c.expected.length);
 for(let i=0;i<got.length;i++)for(let j=0;j<2;j++)assert.ok(Math.abs(got[i][j]-c.expected[i][j])<1e-10);}
for(const c of input.cases)assert.equal(stairProblem(c.building,c.stair,c.previous),c.message);
console.log('PASS Python/JS hole parity and stacking validation mirror');
''', {'root': Path(__file__).resolve().parents[1].as_posix(), 'parity': parity, 'cases': cases})
    assert code == 0, output
    print(output)


def run():
    railing_rules()
    stacking_and_parity()
    model = _house(2)
    _b(model)['levels'][1]['elevation'] = 9
    bid = _b(model)['id']
    add = {'op': 'add_stair', 'building': bid, 'level': 'L1', 'from': [1, 2], 'to': [13, 2], 'to_level': 'L2'}
    changed, words = ops.apply(model, add)
    stair = _b(changed)['stairs'][0]
    assert stair['rise_to'] == 9 and stair['risers'] == 15
    assert math.isclose(9 / stair['risers'] * 12, 7.2)
    assert (stair['width'], stair['style'], stair['rail']) == (3, 'closed', 'both')
    assert stair['opening'] == 'headroom'
    normalized = twin_plan.normalize(bridge.flatten(changed))[0]
    assert _b(normalized)['stairs'][0]['style'] == 'closed'
    assert _b(bridge.assemble(bridge.flatten(changed))[0])['stairs'][0]['style'] == 'closed'
    painted = ops.apply(changed, {'op': 'set_material', 'building': bid,
        'target': {'stair': stair['id'], 'part': 'stair_riser'},
        'material': {'id': 'trim', 'color': '#abcdef'}})[0]
    assert _b(twin_plan.normalize(bridge.flatten(painted))[0])['stairs'][0]['materials']['stair_riser'] == {'id': 'trim', 'color': '#abcdef'}
    assert stair['src']['person'] and not _b(model)['stairs']
    update = {'op': 'update_stair', 'building': bid, 'id': stair['id']}
    for operation in (add, update):
        source = model if operation is add else changed
        for field, values, message in (
            ('width', (1.99, 8.01), '2 to 8'),
            ('width', (True, None, '3', float('nan'), float('inf')), 'finite'),
            ('to', ([2, 2], [1, 2]), 'Make the stair longer'),
            ('to', ([40, 2],), 'Make the stair shorter'),
            ('to_level', ('L1', 'missing'), 'above'),
            ('style', ('spiral', None, '', True), 'Choose solid, closed or open stairs.'),
            ('rail', ('middle', None), 'rails'),
        ):
            for value in values:
                before = copy.deepcopy(source)
                try:
                    ops.apply(source, {**operation, field: value})
                except ops.Refused as exc:
                    assert message in str(exc), (value, str(exc))
                else:
                    raise AssertionError(f'Accepted {field}={value}')
                assert source == before
        for width in (2, 8):
            assert _b(ops.apply(source, {**operation, 'width': width})[0])['stairs'][0]['width'] == width
        for style in ('solid', 'closed', 'open'):
            assert _b(ops.apply(source, {**operation, 'style': style})[0])['stairs'][0]['style'] == style
        for run in (9, 9 / math.tan(math.radians(20))):
            assert _b(ops.apply(source, {**operation, 'to': [1 + run, 2]})[0])['stairs']
    revised = ops.apply(changed, {**update, 'from': [0, 2], 'style': 'open', 'rail': 'left', 'risers': 2})[0]
    assert _b(revised)['stairs'][0]['risers'] == 15  # caller cannot set a non-derived count
    revised = ops.apply(revised, {**update, 'rise_to': 8})[0]
    assert 'to_level' not in _b(revised)['stairs'][0] and _b(revised)['stairs'][0]['risers'] == 13
    flat = bridge.flatten(revised)
    assert _b(bridge.assemble(flat)[0])['stairs'] == _b(revised)['stairs']
    reread = copy.deepcopy(flat)
    _b(reread)['stairs'] = []
    assert _b(bridge.assemble(reread, previous=revised)[0])['stairs'] == _b(revised)['stairs']
    legacy = {'id': 'old', 'level': 'L1', 'from': [1, 2], 'to': [13, 2], 'width': 3, 'rise_to': 9, 'risers': 12}
    _b(flat)['stairs'] = [copy.deepcopy(legacy)]
    for normalized in (twin_plan.normalize(flat)[0], bridge.assemble(flat)[0]):
        old = _b(normalized)['stairs'][0]
        assert all(old[k] == v for k, v in legacy.items())
        assert old.get('style', 'solid') == 'solid' and old.get('rail', 'none') == 'none'
        assert 'style' not in old and 'rail' not in old  # effective defaults, no legacy data rewrite
        assert 'opening' not in old and old.get('opening', 'full') == 'full'
    base = twin_store.push_round(bridge.flatten(model), 'build')
    tokens, client = _people(), _client()
    with _enforced():
        for who, expected in (('child', 403), ('parent', 200)):
            response = client.post('/api/house/editor/op', headers=tokens[who], json={'op': add})
            assert response.status_code == expected, response.text
        added = twin_store.current_id()
        persisted = _b(twin_store.current_model())['stairs'][0]
        assert persisted['style'] == 'closed'
        defaults = {'look': 'wood_spindles', 'left': 'auto', 'right': 'auto', 'guard': True}
        assert persisted['railing'] == defaults
        for value in ({'look': 'metal_spindles', 'guard': False}, None):
            response = client.post('/api/house/editor/op', headers=tokens['parent'], json={'op': {
                **update, 'id': persisted['id'], 'railing': value}})
            assert response.status_code == 200, response.text
            saved = _b(twin_store.current_model())['stairs'][0]
            assert saved.get('railing') == ({**defaults, **value} if value is not None else None)
        print('PASS railing HTTP defaults, update and null removal')
        change = {**update, 'id': persisted['id'], 'width': 4, 'style': 'open'}
        response = client.post('/api/house/editor/op', headers=tokens['parent'], json={'op': change})
        assert response.status_code == 200, response.text
        edited = twin_store.current_id()
        response = client.post('/api/house/editor/op', headers=tokens['parent'], json={'op': {**change, 'width': 1}})
        assert response.status_code == 400 and twin_store.current_id() == edited
        twin_store.revert(added)
        assert _b(twin_store.current_model())['stairs'][0]['style'] == 'closed'
        twin_store.revert(edited)
        assert _b(twin_store.current_model())['stairs'][0]['style'] == 'open'
        response = client.post('/api/house/editor/op', headers=tokens['parent'], json={'op': {'op': 'delete', 'building': bid, 'id': persisted['id']}})
        assert response.status_code == 200 and not _b(twin_store.current_model())['stairs'], response.text
        twin_store.revert(base)
        assert not _b(twin_store.current_model())['stairs']
    from services.agent_tools_v2 import TOOL_SCHEMAS
    schema = TOOL_SCHEMAS['house_design']
    assert len(json.dumps(schema)) <= 13036 + len(', railing? {look, left, right, guard}'), 'Only the Task 4 railing clause may grow the schema'
    assert all(word in schema['properties']['edit']['description'] for word in ('add_stair', 'update_stair', 'to_level', 'rail?'))
    assert len(json.dumps(schema)) <= 6000
    print(f'Passed: immutable add/update validation, pitch boundaries/messages, derived risers, legacy defaults, bridge, HTTP, delete, undo/redo; schema {len(json.dumps(schema))}/5600')


if __name__ == '__main__':
    run()
