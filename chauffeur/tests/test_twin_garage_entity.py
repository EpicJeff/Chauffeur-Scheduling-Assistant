"""Garage entity validation through real set_object ops, history and stream ids."""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.pop('HA_BASE_URL', None)
DATA = tempfile.TemporaryDirectory(prefix='chauffeur_garage_', ignore_cleanup_errors=True)
os.environ['CHAUFFEUR_DATA_DIR'] = DATA.name
from services import twin_model_bridge as bridge, twin_model_ops as ops, twin_store, twin_objects


def run():
    fixture = json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8'))
    model = bridge.assemble(fixture)[0]
    building = model['buildings'][0]
    # Reuse an authored opening's valid host and dimensions.
    garage = building['openings'][0]
    garage['kind'] = 'garage'
    target = {'op': 'set_object', 'building': building['id'], 'id': garage['id']}
    def opening(m):
        return next(o for o in m['buildings'][0]['openings'] if o['id'] == garage['id'])
    for value in ('cover.garage', 'binary_sensor.garage', None, ''):
        before = copy.deepcopy(model)
        changed, _ = ops.apply(model, {**target, 'properties': {'entity': value}})
        assert opening(changed)['entity'] == (value or None), value
        assert model == before, 'ops must preserve the input on accepted changes'
        assert opening(bridge.assemble(bridge.flatten(changed))[0])['entity'] == (value or None)
    for value in ('light.x', 'cover.bad name', 'cover.', 'cover.Upper', 'binary_sensor.x.extra', True, 3, [], {}):
        before = copy.deepcopy(model)
        try:
            ops.apply(model, {**target, 'properties': {'entity': value}})
        except ops.Refused:
            pass
        else:
            raise AssertionError(f'Accepted {value!r}')
        assert model == before, 'refusal must preserve the original'
    for kind in ('window', 'door', 'slider', 'bifold', 'passage'):
        other = copy.deepcopy(model)
        opening(other)['kind'] = kind
        for value in ('cover.garage', 'binary_sensor.garage', None):
            try:
                ops.apply(other, {**target, 'properties': {'entity': value}})
            except ops.Refused:
                pass
            else:
                raise AssertionError(f'Accepted entity on {kind}')
    spec = {**twin_objects.SCHEMA['opening']['entity'], 'domains': ['cover']}
    try:
        twin_objects.validate('entity', 'binary_sensor.x', spec)
    except ValueError:
        pass
    else:
        raise AssertionError('Ignored spec domains')
    print('Passed: set_object accepts cover/sensor/null/empty, refuses malformed/domain/non-garage, preserves input and round trips')
    twin_store.push_round(bridge.flatten(model), 'build')
    before = twin_store.current_id()
    after = twin_store.update_model(lambda m: ops.apply(m, {**target, 'properties': {'entity': 'binary_sensor.garage'}})[0])
    assert opening(twin_store.current_model())['entity'] == 'binary_sensor.garage'
    twin_store.revert(before)
    assert not opening(twin_store.current_model()).get('entity')
    twin_store.revert(after)
    linked = twin_store.current_model()
    print('Passed: picked entity survives real store undo/redo')
    from services import ha_api, twin_energy, twin_glance
    import main
    catalogue = {'available': True, 'areas': [], 'devices': []}
    with patch.object(main, '_house_ha_context', return_value=(linked, catalogue)), \
            patch.object(ha_api, 'get_states', return_value=[]), \
            patch.object(twin_energy, 'entities', return_value=set()), \
            patch.object(twin_glance, 'entities', return_value=set()):
        assert 'binary_sensor.garage' in main._house_stream_entities()
        assert 'binary_sensor.garage' not in main._house_stream_entities('area')
        opening(linked)['state'] = 'ghost'
        assert 'binary_sensor.garage' not in main._house_stream_entities()
        opening(linked)['state'] = 'settled'
        opening(linked)['kind'] = 'door'
        assert 'binary_sensor.garage' not in main._house_stream_entities()
        catalogue['available'] = False
        assert main._house_stream_entities() == set()
    print('Passed: picked stream id, whole-house-only scope, ghost/non-garage exclusion and HA-absent fallback')


if __name__ == '__main__':
    try:
        run()
    finally:
        from services import storage
        storage.db.close()
        DATA.cleanup()
