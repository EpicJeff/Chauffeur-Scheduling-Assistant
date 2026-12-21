"""Auto width through pure fitting, model ops, batches and Argyle's op entry."""
import copy
import os
import tempfile
from unittest.mock import patch
os.environ.pop('HA_BASE_URL', None)
os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='stair_auto_')
from test_twin_model_ops_more import _house, _b, _people
from services import twin_model_ops as ops


def fixture(sides=(-2, 2), upper=False):
    model = _house(2)
    b = _b(model)
    b['levels'][1]['elevation'] = 9
    b['walls'], b['joints'], b['rooms'], b['openings'], b['stairs'] = [], [], [], [], []
    for i, y in enumerate(sides):
        ids = [f'w{i}a', f'w{i}b']
        b['joints'] += [{'id': j, 'level': 'L2' if upper else 'L1', 'at': p}
                        for j, p in zip(ids, ([0, y], [14, y]))]
        b['walls'].append({'id': f'w{i}', 'level': 'L2' if upper else 'L1',
                           'joints': ids, 'thickness': .5, 'kind': 'solid', 'state': 'settled'})
    return model


def addition(model, **extra):
    return dict(op='add_stair', building=_b(model)['id'], level='L1', to_level='L2',
                **{'from': [0, .25], 'to': [14, .25]}, width='auto', **extra)


def run():
    from services.twin_stairs import fit_stair_width
    # A centreline on a wall must reach its final two-wall fit in one call.
    inside = fixture((0, 4))
    s = {**addition(inside), 'from': [0, 0], 'to': [14, 0], 'width': 3}
    fit = fit_stair_width(_b(inside), s)
    assert fit == {'width': 3.5, 'from': [0, 2], 'to': [14, 2]}, fit
    assert fit_stair_width(_b(inside), {**s, **fit}) is None
    for edge_gap, expected in [(10, None), (2, 2)]:
        model = fixture((1.5 + .25 + edge_gap,))
        s = {**addition(model), 'from': [0, 0], 'to': [14, 0], 'width': 3}
        fit = fit_stair_width(_b(model), s)
        assert (fit['from'][1] if fit else None) == expected, fit
    for bad in ({'rise_to': None}, {'rise_to': 'bad'}, {'to_level': ['L2']}):
        model = fixture()
        op = {**addition(model), **bad}
        if 'rise_to' in bad:
            op.pop('to_level')
        try:
            ops.apply(model, op)
        except ops.Refused:
            pass
        else:
            raise AssertionError(f'Accepted invalid target: {bad}')
        assert fit_stair_width(_b(model), {**op, 'width': 3}) is None
    narrow = fixture((-1, 1))
    narrow_stair = {**addition(narrow), 'width': 3}
    before = copy.deepcopy((narrow, narrow_stair))
    assert fit_stair_width(_b(narrow), narrow_stair) is None
    assert fit_stair_width(_b(narrow), narrow_stair) is None
    assert (narrow, narrow_stair) == before
    for sides, upper, width, y in [((-2, 2), False, 3.5, 0), ((2.5,), False, 3, .75),
                                   ((), False, 3, .25), ((-4.75, 4.75), False, 3, 3),
                                   ((-2, 2), True, 3.5, 0)]:
        model = fixture(sides, upper)
        before = copy.deepcopy(model)
        result = ops.apply(model, addition(model))[0]
        s = _b(result)['stairs'][0]
        assert model == before
        assert s['width_auto'] is True and s['width'] == width, s
        assert s['from'] == [0, y] and s['to'] == [14, y], s
        assert fit_stair_width(_b(result), s) is None
    model = fixture()
    current = ops.apply(model, addition(model))[0]
    bid = _b(current)['id']
    # A rise-only flight gains the upper walls when a level moves to its rise.
    newly_matched = fixture(upper=True)
    _b(newly_matched)['levels'][1]['elevation'] = 10
    rise_only = addition(newly_matched, rise_to=9)
    rise_only.pop('to_level')
    newly_matched = ops.apply(newly_matched, rise_only)[0]
    assert _b(newly_matched)['stairs'][0]['width'] == 3
    matched = ops.apply(newly_matched, dict(op='set', building=bid, id='L2',
                                         field='elevation', value=9))[0]
    assert _b(matched)['stairs'][0]['width'] == 3.5
    assert _b(matched)['stairs'][0]['from'] == [0, 0]
    # Geometry already out of sync must stay put during unrelated operations.
    stale = _house(2)
    _b(stale)['stairs'] = [copy.deepcopy(_b(current)['stairs'][0])]
    _b(stale)['stairs'][0]['width'] = 3
    stale = ops.apply(stale, dict(op='add_anchor', building=bid, kind='light',
                                host={'ceiling': 'kitchen', 'u': .5, 'v': .5}))[0]
    _b(stale)['stairs'][0].update({'from': [0, 2], 'to': [14, 2]})
    assert fit_stair_width(_b(stale), _b(stale)['stairs'][0]) is not None
    lamp = _b(stale)['anchors'][-1]['id']
    other = copy.deepcopy(_b(_house(2)))
    other['id'] = 'B2'
    stale['buildings'].append(other)
    for op in [dict(op='set', building=bid, id='kitchen', field='name', value='Hall'),
               dict(op='move_hosted', building=bid, id=lamp, host={'ceiling': 'kitchen', 'u': .6, 'v': .5}),
               dict(op='move_wall', building='B2', wall='s1', by=[0, .25])]:
        with patch('services.twin_stairs.fit_stair_width', wraps=fit_stair_width) as fit_call:
            assert _b(ops.apply(stale, op)[0])['stairs'] == _b(stale)['stairs']
            fit_call.assert_not_called()
    move = {'op': 'move_wall', 'building': bid, 'wall': 'w1', 'by': [0, .5]}
    moved = ops.apply(current, move)[0]
    s = _b(moved)['stairs'][0]
    assert s['width'] == 4 and s['from'] == [0, .25], s
    batched = ops.apply(current, {'op': 'batch', 'ops': [move]})[0]
    assert _b(batched)['stairs'] == _b(moved)['stairs']
    update = dict(op='update_stair', building=bid, id=s['id'])
    batched = ops.apply(current, {'op': 'batch', 'ops': [move, {**update, 'width_auto': False}]})[0]
    assert _b(batched)['stairs'][0]['width'] == 4
    assert 'width_auto' not in _b(batched)['stairs'][0]
    # Widening the lower opening would run into a solid flight above it.
    stacked = copy.deepcopy(current)
    _b(stacked)['levels'].append({'id': 'L3', 'elevation': 18, 'ceiling': 8, 'state': 'settled'})
    upper = ops.apply(stacked, dict(op='add_stair', building=bid, level='L2', to_level='L3',
                                   **{'from': [10, 3], 'to': [24, 3]}, width=2, style='solid'))[0]
    widened = ops.apply(upper, {**move, 'by': [0, 2]})[0]
    assert _b(widened)['stairs'] == _b(upper)['stairs'], 'An invalid re-fit must keep the whole stair'
    assert next(j for j in _b(widened)['joints'] if j['id'] == 'w1a')['at'] == [0, 4]
    manual = ops.apply(current, {**update, 'width': 3})[0]
    assert 'width_auto' not in _b(manual)['stairs'][0]
    assert _b(ops.apply(manual, move)[0])['stairs'] == _b(manual)['stairs']
    for fields in ({'width': 'auto'}, {'width_auto': True}):
        try:
            ops.apply(current, {**update, 'path': [[0, 0], [8, 0], [8, 9]], **fields})
        except ops.Refused as exc:
            assert str(exc) == 'Auto width works on straight stairs only.', str(exc)
        else:
            raise AssertionError('Accepted Auto + path')
    path = ops.apply(current, {**update, 'path': [[0, 0], [8, 0], [8, 9]]})[0]
    assert 'width_auto' not in _b(path)['stairs'][0]
    assert _b(path)['stairs'][0]['width'] == 3.5
    off = ops.apply(current, {**update, 'width_auto': False})[0]
    assert 'width_auto' not in _b(off)['stairs'][0]
    from services import agent_tools_v2, twin_model_bridge, twin_store, storage
    _people()
    twin_store.push_round(twin_model_bridge.flatten(model), 'build')
    twin_store.update_model(lambda _: copy.deepcopy(model))
    agent = agent_tools_v2.execute_tool('house_design', {'action': 'edit', 'edit': addition(model)},
                                         actor=storage.get_member('p1'))
    assert agent.get('status') == 'ok' and agent.get('changed'), agent
    saved = _b(twin_store.current_model())['stairs'][0]
    assert saved['width'] == 3.5 and saved['width_auto'] is True, (saved, _b(twin_store.current_model())['walls'])
    old_round = twin_store.current_id()
    from services import twin_edit
    changed = twin_edit.save(move, 'p1')
    assert changed['round'] != old_round
    assert _b(changed['model'])['stairs'][0]['width'] == 4
    twin_store.revert(old_round)
    assert _b(twin_store.current_model())['stairs'][0]['width'] == 3.5
    print('PASS Auto fit, immutable ops, wall following, batch, manual/path opt-out and agent dispatch')


if __name__ == '__main__':
    run()
