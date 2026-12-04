"""Stair ceiling ops, normalization, HTTP persistence and immutable refusals."""
import copy
import os
import tempfile

os.environ.pop('HA_BASE_URL', None)
os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='stair_ceiling_')
from test_twin_model_ops_more import _house, _b, _people, _client, _enforced
from services import twin_model_ops as ops, twin_plan, twin_model_bridge as bridge, twin_store


def run():
    model = _house(2)
    _b(model)['levels'][1]['elevation'] = 9
    add = dict(op='add_stair', building=_b(model)['id'], level='L1',
               to_level='L2', **{'from': [1, 2], 'to': [13, 2]})
    changed = ops.apply(model, {**add, 'ceiling': 'sloped'})[0]
    stair = _b(changed)['stairs'][0]
    assert stair['ceiling'] == 'sloped'
    update = dict(op='update_stair', building=add['building'], id=stair['id'])
    for operation, source in ((add, model), (update, changed)):
        for value in ('flat', 'sloped'):
            result = ops.apply(source, {**operation, 'ceiling': value})[0]
            assert _b(result)['stairs'][0].get('ceiling', 'flat') == value
            if value == 'flat':
                assert 'ceiling' not in _b(result)['stairs'][0]
        for value in (None, False, 0, '', 'vaulted', [], {}):
            before = copy.deepcopy(source)
            try:
                ops.apply(source, {**operation, 'ceiling': value})
            except ops.Refused as exc:
                assert str(exc) == 'Choose a flat or sloped stair ceiling.'
            else:
                raise AssertionError(f'Accepted ceiling {value!r}')
            assert source == before
    assert _b(ops.apply(changed, {**update, 'width': 4})[0])['stairs'][0]['ceiling'] == 'sloped'
    legacy = ops.apply(model, add)[0]
    assert 'ceiling' not in _b(legacy)['stairs'][0]
    for value in ('bad', None, [], {}):
        flat = bridge.flatten(changed)
        _b(flat)['stairs'][0]['ceiling'] = value
        normalized, notes = twin_plan.normalize(flat)
        kept = _b(normalized)['stairs'][0]
        assert kept['id'] == stair['id'] and 'ceiling' not in kept
        assert any('stair ceiling' in note.lower() for note in notes), notes
    twin_store.push_round(bridge.flatten(model), 'build')
    tokens, client = _people(), _client()
    with _enforced():
        response = client.post('/api/house/editor/op', headers=tokens['parent'], json={'op': {**add, 'ceiling': 'sloped'}})
        assert response.status_code == 200, response.text
        saved = _b(twin_store.current_model())['stairs'][0]
        assert saved['ceiling'] == 'sloped'
        response = client.post('/api/house/editor/op', headers=tokens['parent'], json={'op': {**update, 'id': saved['id'], 'ceiling': 'flat'}})
        assert response.status_code == 200, response.text
        assert 'ceiling' not in _b(twin_store.current_model())['stairs'][0]
    print('PASS stair ceiling add/update, defaults, immutable refusals, cleanup notes and HTTP persistence')


if __name__ == '__main__':
    run()
