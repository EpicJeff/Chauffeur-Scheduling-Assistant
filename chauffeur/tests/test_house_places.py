"""Pure place discovery and evidence tests, using invented rooms and devices."""
import datetime as dt
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from services import house_places as hp

NOW = dt.datetime(2027, 1, 1, 12)


def row(eid, name='', area='', device=None, dc=None, **extra):
    return dict(entity_id=eid, name=name or eid, area=area, domain=eid.split('.')[0],
                _device_id=device, _state={'attributes': {'device_class': dc}}, **extra)


def place(sources=None, signs=None, **kw):
    return dict(id='studio', name='Studio', outdoor=False, by_person=False,
                sources=sources or [{'entity_id': 'binary_sensor.motion', 'kind': 'camera'}],
                signs=signs or [], **kw)


def test_candidates():
    rows = [row('camera.shed', area='Shed', device='cam'),
            row('binary_sensor.person', 'Person', device='cam'),
            row('binary_sensor.animal', 'Animal motion', device='cam', dc='motion'),
            row('binary_sensor.pet', 'Pet', device='cam', dc='occupancy'),
            row('binary_sensor.sound', 'Sound', device='cam', dc='sound'),
            row('binary_sensor.motion', device='cam', dc='motion'),
            row('binary_sensor.phone', device='phone', dc='presence'),
            row('device_tracker.phone', device='phone'),
            row('binary_sensor.room', area='Studio', dc='occupancy'),
            row('binary_sensor.presence', dc='presence', _device_area='Studio'),
            row('binary_sensor.bare', dc='motion'),
            row('light.shed', area='Shed'), row('switch.shed', area='Shed'),
            row('binary_sensor.door', area='Shed', dc='door'),
            row('media_player.shed', area='Shed')]
    found = {r['entity_id']: r for r in hp.candidates(rows)}
    assert set(found) == {'binary_sensor.person', 'binary_sensor.motion', 'binary_sensor.room',
                          'binary_sensor.presence', 'binary_sensor.bare'}
    assert found['binary_sensor.person']['area'] == 'Shed'
    assert found['binary_sensor.motion']['kind'] == 'camera'
    defaults = hp.default_places(rows)
    assert len(defaults) == 2
    shed = next(p for p in defaults if p['name'] == 'Shed')
    assert set(shed['signs']) == {'light.shed', 'switch.shed', 'binary_sensor.door', 'media_player.shed'}
    assert hp.clean(defaults, rows) == defaults


def test_clean_and_ids():
    rows = [row('binary_sensor.a', area='A B', dc='motion'),
            row('binary_sensor.b', area='A-B', dc='motion')]
    defaults = hp.default_places(rows)
    assert len({p['id'] for p in defaults}) == 2
    assert hp.default_places(list(reversed(rows))) == defaults
    bad = [None, [{}], [{**defaults[0], 'surprise': True}],
           [{**defaults[0], 'name': 'x' * 61}],
           [{**defaults[0], 'outdoor': 1}],
           [{**defaults[0], 'sources': [{'entity_id': 'binary_sensor.a', 'kind': 'camera'}]}],
           [defaults[0], defaults[0]],
           [defaults[0], {**defaults[0], 'id': 'another'}],
           [{**defaults[0], 'signs': ['light.missing']}]]
    for raw in bad:
        try:
            hp.clean(raw, rows)
        except ValueError as exc:
            assert str(exc)
        else:
            raise AssertionError(raw)


def test_evidence():
    p = place()
    eid = 'binary_sensor.motion'
    assert hp.proven([(NOW, 'on'), (NOW, 'off')])
    assert not hp.proven([(NOW, 'off')])
    assert hp.status(p, {eid: ('on', NOW)}, NOW, set()) == 'occupied'
    assert hp.status(p, {eid: ('off', NOW)}, NOW + dt.timedelta(minutes=19), {eid}) == 'occupied'
    assert hp.status(p, {eid: ('off', NOW)}, NOW + dt.timedelta(minutes=20), {eid}) == 'empty'
    for value in ('unknown', 'unavailable'):
        assert hp.status(p, {eid: (value, NOW)}, NOW, {eid}) == 'unknown'
    assert hp.status(p, {}, NOW, {eid}) == 'unknown'
    assert hp.status(p, {eid: ('off', NOW)}, NOW + dt.timedelta(days=1), set()) == 'unknown'
    p['sources'].append({'entity_id': 'binary_sensor.presence', 'kind': 'presence'})
    seen = {eid: ('off', NOW - dt.timedelta(hours=1)), 'binary_sensor.presence': ('on', NOW)}
    assert hp.status(p, seen, NOW, set(seen)) == 'occupied'
    seen['binary_sensor.presence'] = ('unavailable', NOW)
    assert hp.status(p, seen, NOW, set(seen)) == 'unknown'
    p['signs'] = ['media_player.tv', 'light.studio']
    seen['media_player.tv'] = ('playing', NOW - dt.timedelta(days=1))
    assert hp.status(p, seen, NOW, set(seen)) == 'occupied'
    seen['media_player.tv'] = ('idle', NOW)
    seen['light.studio'] = ('off', NOW)
    assert hp.status(p, seen, NOW, set(seen)) == 'occupied'
    assert hp.status({**p, 'outdoor': True}, seen, NOW, set(seen)) == 'occupied'
    indoor = place(sources=[{'entity_id': 'binary_sensor.indoor', 'kind': 'presence'}])
    assert hp.status(indoor, seen, NOW, set(seen)) == 'unknown'


def test_dead_unproven_source():
    p = place(sources=[{'entity_id': 'binary_sensor.a', 'kind': 'motion'},
                       {'entity_id': 'binary_sensor.b', 'kind': 'motion'}])
    seen = {'binary_sensor.a': ('off', NOW - dt.timedelta(hours=1))}
    for value in (None, 'unknown', 'unavailable'):
        if value is not None:
            seen['binary_sensor.b'] = (value, NOW)
        assert hp.status(p, seen, NOW, {'binary_sensor.a'}) == 'unknown'
    seen['binary_sensor.b'] = ('off', NOW)
    assert hp.status(p, seen, NOW, {'binary_sensor.a'}) == 'empty'


def test_review10_readable_use():
    memory = {}
    before = NOW - dt.timedelta(minutes=30)
    hp.record_sign(memory, 'light.room', 'off', before)
    assert hp.record_sign(memory, 'light.room', 'unavailable', NOW) == before
    assert hp.record_sign(memory, 'light.room', 'off', NOW) == before
    assert hp.record_sign(memory, 'light.room', 'on', NOW) == NOW
    assert memory['light.room']['state'] == 'on'
    hp.record_sign(memory, 'light.missing', 'unavailable', NOW)
    assert hp.record_sign(memory, 'light.missing', 'off', NOW) is None


if __name__ == '__main__':
    for name, fn in list(globals().items()):
        if name.startswith('test_'):
            fn()
            print('ok', name)
    print('all passed')
