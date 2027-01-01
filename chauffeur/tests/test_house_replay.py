"""Replay executes the real evaluator; all history is invented."""
import datetime as dt
import os
import sys
import time
from unittest.mock import patch
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from services import house_replay as hr

START = dt.datetime(2027, 1, 1)
END = START + dt.timedelta(days=10)
EID = 'cover.workshop'


def at(minutes):
    return START + dt.timedelta(minutes=minutes)


def check(*conditions, **kw):
    return dict(conditions=[{'type': 'state', 'entity_id': EID, 'states': ['open']}, *conditions],
                for_minutes=5, importance='important', **kw)


def run(c=None, series=None, people=None, end=END, **kw):
    return hr.replay(c or check(), {EID: series or [(START, 'closed')]}, people or {}, [], START, end, **kw)


def test_garage():
    c = check({'type': 'nobody_home'})
    series = [(START, 'closed'), (at(10), 'open'), (at(30), 'closed')]
    people = {'one': [(START, 'home'), (at(15), 'away')], 'two': [(START, 'away')]}
    r = run(c, series, people)
    assert r['asks'] == [{'at': at(20).isoformat(), 'until': at(30).isoformat()}], r
    people['two'] = [(START, 'unknown')]
    assert not run(c, series, people)['asks']
    assert not run(series=[(START, 'closed'), (at(10), 'open'), (at(14), 'closed')])['asks']
    assert run(series=series[:-1])['asks'] == [{'at': at(15).isoformat(), 'until': None}]


def test_missing_and_frequency():
    for series, days in (([], 0), ([(END - dt.timedelta(days=3), 'closed')], 3)):
        r = hr.replay(check(), {EID: series}, {}, [], START, END)
        assert r['status'] == 'untested' and r['days'] == days and EID in r['reason'], r
    series = [(START, 'closed')]
    for day in range(10):
        series += [(at(day * 1440 + 10), 'open'), (at(day * 1440 + 30), 'closed')]
    assert run(series=series)['status'] == 'frequent'
    c = check()
    c['importance'] = 'urgent'
    assert run(c, series)['status'] == 'ready'


def test_duration_unknown_and_latch():
    series = [(START, 'open'), (at(3), 'unavailable'), (at(4), 'open'),
              (at(10), 'unavailable'), (at(11), 'open'), (at(20), 'closed'), (at(21), 'open')]
    assert run(series=series)['asks'] == [
        {'at': at(9).isoformat(), 'until': at(20).isoformat()},
        {'at': at(26).isoformat(), 'until': None}]


def test_midnight_window():
    c = check({'type': 'between', 'start': '22:00', 'end': '06:00'})
    r = run(c, [(START, 'open')])
    assert r['asks'][0] == {'at': at(5).isoformat(), 'until': at(360).isoformat()}
    assert r['asks'][1]['at'] == at(1325).isoformat()


def test_parse():
    rows = [{'last_changed': stamp, 'state': state} for stamp, state in [
        ('2027-11-07T01:15:00-05:00', 'later'), ('2027-11-07T01:45:00-04:00', 'earlier'),
        ('bad', 'bad'), ('2027-03-14T03:10:00-04:00', 'spring later'),
        ('2027-03-14T01:50:00-05:00', 'spring earlier')]]
    parsed = hr.parse(rows + [None, {}, {'last_changed': START, 'state': 'closed'}])
    assert [s for _, s in parsed] == ['closed', 'spring earlier', 'spring later', 'earlier', 'later']
    assert all(t.tzinfo is None for t, _ in parsed)
    r = hr.replay(check(), {EID: hr.parse([
        {'last_changed': '2027-11-07T01:58:00-04:00', 'state': 'open'},
        {'last_changed': '2027-11-07T01:10:00-05:00', 'state': 'closed'}])}, {}, [],
        dt.datetime.fromtimestamp(dt.datetime.fromisoformat('2027-11-07T00:00:00-04:00').timestamp()),
        dt.datetime.fromtimestamp(dt.datetime.fromisoformat('2027-11-08T00:00:00-05:00').timestamp()))
    assert len(r['asks']) == 1
    a = r['asks'][0]
    opened = dt.datetime.fromtimestamp(dt.datetime.fromisoformat('2027-11-07T01:03:00-05:00').timestamp())
    closed = dt.datetime.fromtimestamp(dt.datetime.fromisoformat('2027-11-07T01:10:00-05:00').timestamp())
    assert a == {'at': opened.isoformat(), 'until': closed.isoformat()}


def test_places_and_sign_expiry():
    p = dict(id='shed', name='Shed', outdoor=False, by_person=False,
             sources=[{'entity_id': 'binary_sensor.shed', 'kind': 'camera'}], signs=['light.shed'])
    history = {EID: [(START, 'open')], 'binary_sensor.shed': [(START, 'on'), (at(1), 'off')],
               'light.shed': [(START, 'off'), (at(19), 'on')]}
    c = check({'type': 'place_empty', 'place_id': 'shed'})
    r = hr.replay(c, history, {}, [p], START, END)
    assert r['asks'][0]['at'] == at(34).isoformat(), r
    history['binary_sensor.shed'] = [(START, 'off')]
    assert hr.replay(c, history, {}, [p], START, END)['status'] == 'untested'


def test_known_coverage_and_dark():
    r = run(series=[(START, 'closed'), (at(1440), 'unavailable'), (at(2880), 'closed')])
    assert r['days'] == 9
    r = run(check({'type': 'dark'}), [(START, 'open')], dark=lambda t: None)
    assert r['status'] == 'untested' and 'dark' in r['reason']
    calls = []
    def darkness(t):
        calls.append(t)
        return t >= at(10)
    r = run(check({'type': 'dark'}), [(at(n), 'open' if n % 2 else 'closed') for n in range(60)],
            end=at(60), dark=darkness)
    assert len(calls) == 6
    assert all((b - a).total_seconds() >= 600 for a, b in zip(calls, calls[1:]))


def test_prestart_and_duplicate_states():
    p = dict(id='loft', name='Loft', outdoor=False, by_person=False,
             sources=[{'entity_id': 'binary_sensor.loft', 'kind': 'presence'}], signs=[])
    c = check({'type': 'place_empty', 'place_id': 'loft'})
    history = {EID: [(START - dt.timedelta(days=1), 'open')],
               'binary_sensor.loft': [(at(-30), 'on'), (at(-20), 'off'), (at(2), 'off')]}
    r = hr.replay(c, history, {}, [p], START, END)
    assert r['asks'][0]['at'] == at(5).isoformat(), r
    # A late first reading must not be assumed for the earlier interval.
    assert run(series=[(at(60), 'open')])['asks'][0]['at'] == at(65).isoformat()
    history['binary_sensor.loft'] += [(at(15), 'unavailable'), (at(30), 'off')]
    r = hr.replay(c, history, {}, [p], START, END)
    # Recovery starts a new quiet spell, which is occupied (False), ending
    # the old ask and allowing a later episode only after quiet + duration.
    assert r['asks'] == [{'at': at(5).isoformat(), 'until': at(30).isoformat()},
                         {'at': at(40).isoformat(), 'until': None}]
    assert abs(r['days'] - (10 - 15 / 1440)) < 1e-10


def test_performance():
    end = START + dt.timedelta(days=30)
    history = {f'switch.test{i}': [(START + dt.timedelta(seconds=n * 1296 + (i if n else 0)), 'on' if n % 2 else 'off')
                                 for n in range(2000)] for i in range(10)}
    c = dict(conditions=[{'type': 'state', 'entity_id': eid, 'states': ['on']} for eid in history],
             for_minutes=5, importance='important')
    began = time.perf_counter()
    r = hr.replay(c, history, {}, [], START, end)
    elapsed = time.perf_counter() - began
    assert elapsed < 5, elapsed
    assert r['days'] == 30
    print(f'30 days / 10 entities / 20,000 changes: {elapsed:.4f}s')


def test_review5_real_history_pairs():
    from services import ha_api
    with patch.object(ha_api, '_request', return_value=[[{'last_changed': START.isoformat(), 'state': 'open'}]]):
        rows = ha_api.get_history('cover.review_pairs', ttl=0)
    assert hr.parse(rows) == [(START, 'open')], rows
    assert run(series=hr.parse(rows))['days'] == 10


def test_review6_17_moving():
    c = check()
    c['for_minutes'] = 0
    r = run(c, [(START, 'open'), (at(1), 'closing'), (at(2), 'open')])
    assert len(r['asks']) == 1, r
    for state in ('opening', 'closing'):
        r = run(c, [(START, state)])
        assert r['asks'][0]['at'] == at(2).isoformat(), r
    c['conditions'][0]['states'] = ['unlocked']
    for state in ('locking', 'unlocking'):
        assert run(c, [(START, state)])['asks'][0]['at'] == at(2).isoformat()


def test_review10_sign_radio_drop():
    p = dict(id='room', sources=[dict(entity_id='binary_sensor.room', kind='presence')], signs=['light.room'])
    c = check(dict(type='place_empty', place_id='room'))
    c['for_minutes'] = 0
    h = {EID: [(START, 'open')], 'binary_sensor.room': [(at(-40), 'on'), (at(-30), 'off')],
         'light.room': [(at(-20), 'off'), (at(1), 'unavailable'), (at(2), 'off')]}
    r = hr.replay(c, h, {}, [p], START, END)
    assert len(r['asks']) == 1, r
    h['light.room'].append((at(15), 'on'))
    r = hr.replay(c, h, {}, [p], START, END)
    assert r['asks'] == [dict(at=START.isoformat(), until=at(15).isoformat()),
                         dict(at=at(25).isoformat(), until=None)], r


def test_round3_duration_movement_and_unknown():
    c = check({'type': 'nobody_home'})
    series = [(START, 'open'), (at(3), 'closing'), (at(4), 'open')]
    people = {'one': [(START, 'away')]}
    assert run(c, series, people)['asks'][0]['at'] == at(5).isoformat()
    people['one'] += [(at(3), 'unknown'), (at(4), 'away')]
    assert run(c, series, people)['asks'][0]['at'] == at(9).isoformat()


if __name__ == '__main__':
    for name, fn in list(globals().items()):
        if name.startswith('test_'):
            fn()
            print('ok', name)
    print('all passed')
