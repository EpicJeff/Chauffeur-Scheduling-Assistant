"""Water drive validation, real editor/store round trips and HA stream scope."""
import copy
import sys
import traceback
from test_twin_effect_fixtures import Ctx, post, seed, ts
from services import twin_effect_fixtures as effects, twin_model_bridge as bridge
from services import twin_site_shapes as shapes


def test_validation():
    assert effects.water_drive({}) == dict(strength=1, waves_max=1, caustics_max=1)
    link = dict(entity='climate.demo_pool', sensor='fan.demo_spa', sensor_attribute=' percentage ',
                sensor_min=100, sensor_max=0, strength=.4, waves_max=0, caustics_max=.7)
    assert effects.water_drive(link)['sensor_attribute'] == 'percentage'
    for change in [None, [], {'unknown': 1}, {'entity': 'cover.pool'}, {'sensor': 'light.pool'},
                   {'sensor_attribute': 'percentage'}, {'sensor_min': 0},
                   {'sensor': 'sensor.pool', 'sensor_min': 1, 'sensor_max': 1},
                   {'sensor': 'sensor.pool', 'sensor_min': 0},
                   *[{key: value} for key in ('strength', 'waves_max', 'caustics_max')
                     for value in (True, '1', -1, 1.1, float('inf'), float('nan'))]]:
        try:
            effects.water_drive(change)
        except ValueError:
            pass
        else:
            raise AssertionError(f'Accepted {change!r}')
    pool = {'polygon': [[0, 0], [30, 0], [30, 20], [0, 20]]}
    for kind in ('ledge', 'steps'):
        try:
            shapes.pool_feature(pool, dict(id='f', kind=kind, polygon=[[1, 1], [4, 1], [4, 4], [1, 4]], drive={}))
        except ValueError:
            pass
        else:
            raise AssertionError('Only spas accept a drive')
    created, _ = shapes.create('pool', {**pool, 'drive': {}}, None)
    assert created['drive']['waves_max'] == 1


def test_http_round_trip_clear_undo_stream_and_no_ha():
    import main
    seed()
    with Ctx() as c:
        def setup(m):
            m['site']['pool'] = dict(id='pool', polygon=[[0, 0], [30, 0], [30, 20], [0, 20]], depth=5)
            return m
        ts.update_model(setup)
        spa = post(c, dict(op='add_pool_feature', kind='spa', polygon=[[2, 2], [8, 2], [8, 8], [2, 8]]))['site']['pool']['features'][0]
        drive = dict(entity='switch.demo_pool', sensor='sensor.demo_rpm', sensor_min=1000, sensor_max=3450)
        model = post(c, dict(op='update_site_shape', list='pool', drive=drive))
        model = post(c, dict(op='update_pool_feature', id=spa['id'], drive={'entity': 'switch.demo_spa'}))
        expected = copy.deepcopy(model['site']['pool'])
        assert expected['drive'] == effects.water_drive(drive)
        assert bridge.flatten(model)['site']['pool'] == expected
        ids = {'switch.demo_pool', 'sensor.demo_rpm', 'switch.demo_spa'}
        assert ids <= main._house_stream_entities()
        assert not ids & main._house_stream_entities('kitchen')
        saved = ts.current_id()
        assert 'drive' not in post(c, dict(op='update_pool_feature', id=spa['id'], drive=None))['site']['pool']['features'][0]
        assert 'drive' not in post(c, dict(op='update_site_shape', list='pool', drive=None))['site']['pool']
        response = c.client.post('/api/house/twin/revert', headers=c.mum, json={'round': saved})
        assert response.status_code == 200, response.text
        assert ts.current_model()['site']['pool'] == expected
        for op in (dict(op='update_site_shape', list='pool', drive={'waves_max': 2}),
                   dict(op='update_pool_feature', id=spa['id'], drive={'sensor_min': 0})):
            post(c, op, 400)
    with Ctx(available=False):
        assert main._house_stream_entities() == set()


if __name__ == '__main__':
    tests = [v for k, v in globals().copy().items() if k.startswith('test_')]
    failed = 0
    for test in tests:
        try:
            test(); print('PASS', test.__name__)
        except Exception:
            failed += 1; traceback.print_exc()
    sys.exit(bool(failed))
