"""The closed form of a house check: what Argyle may propose, ask and do."""
import datetime
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from services import house_checks as hc

GARAGE, LOCK, LAMP = 'cover.garage', 'lock.front', 'light.pool_house'
CATALOGUE = {
    GARAGE: {'device_class': 'garage'}, LOCK: {}, LAMP: {},
    'cover.blind': {'device_class': 'blind'}, 'switch.pump': {},
    'binary_sensor.leak': {'device_class': 'moisture'},
    'binary_sensor.back_door': {'device_class': 'door'},
    'sensor.freezer': {'device_class': 'temperature'}, 'climate.hall': {},
    'alarm_control_panel.home': {},
}
NOON = datetime.datetime(2027, 1, 4, 12, 0)


def state(eid, *states):
    return {'type': 'state', 'entity_id': eid, 'states': list(states)}


def raw(conditions, action=None, **extra):
    return {'title': 'Garage open', 'question': 'The garage is open.', 'why': 'Nobody is there.',
            'conditions': conditions, 'for_minutes': 5, 'action': action, **extra}


def act(eid, service, **data):
    return {'entity_id': eid, 'service': service, 'data': data}


def good(*args, **kw):
    return hc.validate(raw(*args, **kw), CATALOGUE, {'pool'}, {'climate.hall': (60, 72)})


def refused(*args, **kw):
    try:
        good(*args, **kw)
    except ValueError:
        return True
    return False


def garage(**kw):
    return good([state(GARAGE, 'open'), {'type': 'nobody_home'}], act(GARAGE, 'cover.close_cover'), **kw)


def test_garage_case():
    check = garage(importance='minor')
    assert check['importance'] == 'urgent', 'a model cannot talk an open garage down'
    assert hc.can_always(check)
    assert hc.button(check, 'the garage door')['label'] == 'Close the garage door'
    world = hc.World(NOON, {GARAGE: 'open'}, {'a': 'away', 'b': 'away'})
    assert hc.evaluate(check, world) is True
    world.people['b'] = 'unknown'
    assert hc.evaluate(check, world) is None, 'an unknown phone is not away'
    world.people['b'] = 'home'
    assert hc.evaluate(check, world) is False
    world.people = {}
    assert hc.evaluate(check, world) is None, 'nobody tracked is not nobody home'
    world.people, world.states = {'a': 'away'}, {GARAGE: 'unavailable'}
    assert hc.evaluate(check, world) is None


def test_never_offered():
    for eid, service in ((GARAGE, 'cover.open_cover'), (LOCK, 'lock.unlock'), (LOCK, 'lock.open'),
                         ('alarm_control_panel.home', 'alarm_control_panel.alarm_disarm'),
                         (GARAGE, 'cover.toggle'), (GARAGE, 'homeassistant.turn_on')):
        assert refused([state(eid, 'closed')], act(eid, service)), service
    arm = good([state('alarm_control_panel.home', 'disarmed'), {'type': 'nobody_home'}],
               act('alarm_control_panel.home', 'alarm_control_panel.alarm_arm_away'))
    assert not hc.can_always(arm)
    assert not hc.can_always(good([state('switch.pump', 'off')], act('switch.pump', 'switch.turn_on')))
    assert not hc.can_always(good([state(LAMP, 'on')]))


def test_form_is_closed():
    assert refused([])
    assert refused([{'type': 'nobody_home'}]), 'watches no device'
    assert refused([state('light.not_here', 'on')])
    assert refused([state(LAMP, 'unavailable')])
    assert refused([state(LAMP, 'on'), {'type': 'template', 'value': 'x'}])
    assert refused([{**state(LAMP, 'on'), 'extra': 1}])
    assert refused([state(LAMP, 'on'), {'type': 'place_empty', 'place_id': 'attic'}])
    assert refused([state(LAMP, 'on'), {'type': 'nobody_home'}, {'type': 'somebody_home'}])
    assert refused([state(LAMP, 'on'), {'type': 'between', 'start': '9:00', 'end': '10:00'}])
    assert refused([state(LAMP, 'on')], for_minutes=-1)
    assert refused([state(LAMP, 'on')], for_minutes=True)
    assert refused([{'type': 'above', 'entity_id': 'sensor.freezer', 'value': float('nan')}])
    assert refused([state(LOCK, 'unlocked')], act(GARAGE, 'cover.close_cover')), 'acts on an unwatched device'
    assert refused([state(LAMP, 'on')], act(LAMP, 'light.turn_off', flash='long'))
    assert refused([state('climate.hall', 'heat')], act('climate.hall', 'climate.set_temperature', temperature=85))
    good([state('climate.hall', 'heat')], act('climate.hall', 'climate.set_temperature', temperature=62))


def test_importance_and_sensitivity():
    assert good([state(LOCK, 'unlocked')])['importance'] == 'urgent'
    assert good([state('binary_sensor.back_door', 'on')])['importance'] == 'urgent'
    assert good([state('binary_sensor.back_door', 'off')])['importance'] == 'important'
    leak = good([state('binary_sensor.leak', 'on')])
    assert leak['importance'] == 'urgent' and hc.is_hazard(leak, CATALOGUE)
    assert not hc.is_hazard(garage(), CATALOGUE)
    assert good([state(LAMP, 'on')], importance='urgent')['importance'] == 'important'
    assert good([state(LAMP, 'on')], importance='minor')['importance'] == 'minor'
    assert good([state('cover.blind', 'open')])['importance'] == 'important'
    table = {s: [i for i in hc.IMPORTANCE if hc.may_ask(i, s)] for s in hc.SENSITIVITY}
    assert table == {'low': ['urgent'], 'medium': ['urgent', 'important'],
                     'high': ['urgent', 'important', 'minor']}
    assert hc.may_ask('urgent', 'low', quiet=True) and not hc.may_ask('important', 'high', quiet=True)


def test_identity():
    base = garage()
    assert base['identity'] == garage(title='Something else', for_minutes=30)['identity']
    later = good([{'type': 'between', 'start': '21:00', 'end': '06:00'}, {'type': 'nobody_home'},
                  state(GARAGE, 'open', 'opening')], act(GARAGE, 'cover.close_cover'))
    assert later['identity'] == base['identity'], 'new hours do not make a new check'
    assert good([state(GARAGE, 'open'), {'type': 'nobody_home'}])['identity'] != base['identity']
    assert good([state(GARAGE, 'open')], act(GARAGE, 'cover.close_cover'))['identity'] != base['identity']


def test_conditions():
    pool = good([state(LAMP, 'on'), {'type': 'place_empty', 'place_id': 'pool'}], act(LAMP, 'light.turn_off'))
    for place, want in (('empty', True), ('occupied', False), ('unknown', None), (None, None)):
        assert hc.evaluate(pool, hc.World(NOON, {LAMP: 'on'}, places={'pool': place})) is want
    assert hc.evaluate(pool, hc.World(NOON, {LAMP: 'off'})) is False, 'one false settles it'
    warm = good([{'type': 'above', 'entity_id': 'sensor.freezer', 'value': 20}])
    for value, want in (('25', True), ('20', False), ('unknown', None), ('warm', None), ('nan', None)):
        assert hc.evaluate(warm, hc.World(NOON, {'sensor.freezer': value})) is want, value
    night = good([state(LAMP, 'on'), {'type': 'between', 'start': '22:00', 'end': '06:00'}])
    for hour, want in ((23, True), (5, True), (6, False), (12, False)):
        assert hc.evaluate(night, hc.World(NOON.replace(hour=hour), {LAMP: 'on'})) is want, hour
    dark = good([state(LAMP, 'off'), {'type': 'dark'}])
    assert hc.evaluate(dark, hc.World(NOON, {LAMP: 'off'})) is None


def test_review18_bad_model_types():
    for condition in ({'type': ['state']}, state(['x'], 'on'),
                      {'type': 'place_empty', 'place_id': []}):
        assert refused([state(LAMP, 'on'), condition]), condition
    for fields in ({'service': []}, {'entity_id': []}, {'data': []}, {'data': ''}):
        assert refused([state(LAMP, 'on')], {**act(LAMP, 'light.turn_off'), **fields}), fields


def test_review_switch_relays():
    words = 'garage gate door opener lock unlock strike latch siren alarm'.split()
    for word in words:
        for eid, name in ((f'switch.{word}_relay', 'Relay'), ('switch.pump', f'Side {word} relay')):
            catalogue = {eid: {'friendly_name': name}}
            try:
                hc.validate(raw([state(eid, 'off')], act(eid, 'switch.turn_on')), catalogue)
            except ValueError:
                pass
            else:
                raise AssertionError((eid, name))
    hc.validate(raw([state('switch.doorway', 'off')], act('switch.doorway', 'switch.turn_on')),
                {'switch.doorway': {'friendly_name': 'Outdoor pump'}})



def test_weekday_condition():
    c = good([state(LAMP, 'on'), {'type': 'weekday', 'days': ['fri', 'mon', 'mon']}])
    assert c['conditions'][1]['days'] == ['mon', 'fri']
    world = lambda day: hc.World(NOON + datetime.timedelta(days=day), {LAMP: 'on'})
    assert hc.evaluate(c, world(0)) is True and hc.evaluate(c, world(1)) is False  # NOON is a Monday
    for days in ([], ['monday'], list(hc.WEEKDAYS), 'mon', [1]):
        refused([state(LAMP, 'on'), {'type': 'weekday', 'days': days}])
    refused([state(LAMP, 'on'), {'type': 'weekday', 'days': ['mon']}, {'type': 'weekday', 'days': ['tue']}])
    # New days, like new hours, do not bring a retired check back.
    assert c['identity'] == good([state(LAMP, 'on')])['identity']


def test_drive_conditions():
    early = good([state(LAMP, 'on'), {'type': 'first_drive_before', 'time': '07:30'}])
    soon = good([state(LAMP, 'on'), {'type': 'drive_within', 'minutes': 30}])
    at = lambda day, hour, minute=0: datetime.datetime(2027, 1, day, hour, minute)
    ask = lambda c, now, drives: hc.evaluate(c, hc.World(now, {LAMP: 'on'}, drives=drives))
    for c in (early, soon):
        assert ask(c, NOON, None) is None and ask(c, NOON, []) is False
    assert ask(early, at(4, 21), [at(5, 7)]) is True
    assert ask(early, at(4, 21), [at(5, 7, 30)]) is False
    assert ask(early, at(5, 1), [at(5, 7)]) is True, 'after midnight the coming morning is today'
    assert ask(early, at(4, 5), [at(4, 7)]) is False, 'this morning is not tomorrow'
    assert ask(soon, NOON, [at(4, 12, 30)]) is True
    assert ask(soon, NOON, [at(4, 12, 31)]) is False and ask(soon, NOON, [at(4, 11, 59)]) is False
    assert early['identity'] == good([state(LAMP, 'on'), {'type': 'first_drive_before', 'time': '08:00'}])['identity']
    assert early['identity'] != soon['identity']
    for bad in ({'type': 'first_drive_before', 'time': '7:30'}, {'type': 'first_drive_before', 'time': None},
                {'type': 'drive_within', 'minutes': 0}, {'type': 'drive_within', 'minutes': True},
                {'type': 'drive_within', 'minutes': hc.MAX_DRIVE_MINUTES + 1}):
        refused([state(LAMP, 'on'), bad])


if __name__ == '__main__':
    for name, fn in list(globals().items()):
        if name.startswith('test_') and callable(fn):
            fn()
            print('ok', name)
    print('all passed')
