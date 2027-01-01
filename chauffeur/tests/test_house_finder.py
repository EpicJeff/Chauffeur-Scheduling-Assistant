"""Offline finder contract, run as a plain script."""
from harness import check
from services import house_finder as finder, house, ha_api, storage, house_watch, house_checks
from unittest.mock import patch
import datetime as dt
import importlib
import json
import re
import tracemalloc
import time
import threading
from contextlib import ExitStack
from copy import deepcopy

NOW = dt.datetime(2027, 1, 4, 3)
_REAL_DATETIME = dt.datetime

class RecorderClock(_REAL_DATETIME):
    @classmethod
    def now(cls, tz=None):
        return cls.fromtimestamp(NOW.timestamp(), tz)



def test_history():
    with patch.object(ha_api, '_request', return_value=None):
        check(ha_api.read_history('light.a', 30) is None, 'failure is not empty')
    with patch.object(ha_api, '_request', return_value=[]):
        check(ha_api.read_history('light.a', 30) == [], 'empty history')
    data = [[dict(entity_id='climate.a', last_changed=NOW.isoformat(),
                  last_updated=(NOW + dt.timedelta(minutes=1)).isoformat(), state='heat',
                  attributes={'temperature': 21})]]
    with patch.object(ha_api, '_request', return_value=data) as request:
        check(ha_api.read_history('climate.a', 30, 'temperature')[0][1] == 21, 'attribute history')
        check('no_attributes' not in request.call_args.kwargs['params'], 'retain attributes')


def proposed(eid='cover.garage', **kw):
    value = dict(title='Garage', question='Close it?', why='Left open while away.',
        conditions=[dict(type='state', entity_id=eid, states=['open']), dict(type='nobody_home')],
        for_minutes=0, action=dict(entity_id=eid, service='cover.close_cover', data={}))
    value.update(kw)
    return value


class Fake:
    def __enter__(self):
        house_watch.stop()
        self.stack = ExitStack()
        self.settings = {'house_watch_enabled': True, 'house_watch_started': True,
                         'house_watch_quiet_start': '00:00', 'house_watch_quiet_end': '00:00'}
        self.members = [dict(id='p1', role='parent', name='Private Member', ha_person_entity='person.secret')]
        self.rows, self.hist, self.sent, self.reads, self.prompts = [], {}, [], [], []
        self.answer = dict(places=[], checks=[proposed()], narrow=[])
        for table in (storage.house_checks_table, storage.house_places_table, storage.house_asks_table, storage.app_state_table):
            table.truncate()
        self.add('cover.garage', 'open', 'Garage', 'garage')
        self.add('person.secret', 'away', 'Private Member', None)
        self.add('light.pool', 'on', 'Pool lights', None, 'Pool House')
        self.add('camera.pool', 'idle', 'Pool camera', None, 'Pool House', 'cam')
        self.add('binary_sensor.pool_person', 'off', 'Pool person detection', None, 'Pool House', 'cam')
        self.hist['binary_sensor.pool_person'] = [(NOW - dt.timedelta(days=10), 'on'), (NOW - dt.timedelta(days=9), 'off')]
        self.key = True
        self.registry = []
        self.stack.enter_context(patch.object(storage, 'get_settings', lambda: self.settings))
        self.stack.enter_context(patch.object(storage, 'get_all_members', lambda: self.members))
        self.stack.enter_context(patch.object(storage, 'member_has_access', lambda m: True))
        self.stack.enter_context(patch.object(ha_api, 'mode', lambda: 'external'))
        self.stack.enter_context(patch.object(ha_api, 'states_unreachable', lambda: False))
        self.stack.enter_context(patch.object(ha_api, 'get_states', lambda **kw: [r['_state'] for r in self.rows]))
        self.stack.enter_context(patch.object(ha_api, 'get_entity_registry', lambda: self.registry))
        self.stack.enter_context(patch.object(ha_api, '_request', self.request))
        self.stack.enter_context(patch.object(finder.house, '_catalogue', lambda: self.rows))
        self.stack.enter_context(patch.object(finder.model_pools, 'credentials', lambda *a: ('fake', 'fake' if self.key else '')))
        self.stack.enter_context(patch.object(finder, '_model', self.model))
        self.stack.enter_context(patch.object(house_watch, 'start', lambda: None))
        self.stack.enter_context(patch.object(finder.dt, 'datetime', RecorderClock))
        self.who = type('Who', (), {'member_id': 'p1'})()
        house_watch._began.clear()
        house_watch._first = True
        house_watch._observed.clear()
        house_watch._signs.clear()
        house_watch.configure(lambda member, ask: self.sent.append(ask))
        return self

    def __exit__(self, *args):
        house_watch.stop()
        house_watch.configure(None)
        self.stack.close()

    def add(self, eid, state, name, dc=None, area='Garage', device=None):
        attrs = dict(friendly_name=name, latitude=42.123456, longitude=-71.123456,
                     token='SECRET_TOKEN', address='123 Hidden Street', calendar_title='PRIVATE_EVENT')
        if dc:
            attrs['device_class'] = dc
        row = dict(entity_id=eid, name=name, domain=eid.split('.')[0], state=state, area=area,
                   _device_id=device, _state=dict(entity_id=eid, state=state, attributes=attrs,
                       last_changed=(NOW - dt.timedelta(days=8)).isoformat()))
        self.rows.append(row)
        self.hist[eid] = [(NOW - dt.timedelta(days=10), state)]

    def request(self, method, path, params=None, **kw):
        eid = params['filter_entity_id']
        self.reads.append(eid)
        series = self.hist.get(eid, [])
        if series is None:
            return None
        from urllib.parse import unquote
        start = dt.datetime.fromisoformat(unquote(path.rsplit('/', 1)[1])).timestamp()
        end = dt.datetime.fromisoformat(params['end_time']).timestamp() if params.get('end_time') else start + 86400
        selected = [(t, s) for t, s in series if start <= t.timestamp() <= end]
        previous = [(t, s) for t, s in series if t.timestamp() < start]
        if previous: selected.insert(0, (dt.datetime.fromtimestamp(start), previous[-1][1]))
        return [[dict(entity_id=eid, last_changed=t.isoformat(), state=s) for t, s in selected]]

    def model(self, system, text, **kw):
        self.prompts.append((system, text, kw))
        payload = json.loads(text)
        def anonymous(text):
            for i, m in enumerate(self.members):
                for word in sorted(set([m['name']] + m['name'].split()), key=len, reverse=True):
                    text = re.sub(r'(?<!\w)' + re.escape(word) + r'(?!\w)', 'person ' + str(i + 1), text, flags=re.I)
            return text
        devices = {}
        named_rows = {anonymous(r['name']): r for r in self.rows}
        for wire in payload['devices'] + payload['detectors']:
            row = named_rows.get(wire['name'])
            if row: devices[row['entity_id']] = wire['entity_id']
        # Place ids are learned from the transmitted names, not finder internals.
        places = {}
        for wire in payload['places']:
            for p in storage.get_house_places():
                if anonymous(p['name']) == wire['name']: places[p['id']] = wire['id']
            area = next((r.get('area') for r in self.rows if anonymous(r.get('area') or '') == wire['name']), None)
            if area: places[re.sub(r'[^a-z0-9]+', '-', area.lower()).strip('-')] = wire['id']
        def convert(value, field=None):
            maps = {'entity_id': devices, 'signs': devices, 'place_id': places, 'id': places, 'check_id': check_ids}
            if isinstance(value, str) and field in maps: return maps[field].get(value, 'unknown')
            if isinstance(value, list): return [convert(x, field) for x in value]
            if isinstance(value, dict): return {k: convert(v, k) for k, v in value.items()}
            return value
        check_ids = {}
        for c in storage.get_house_checks():
            for wire in payload['checks']:
                if convert(c['conditions']) == wire['conditions']: check_ids[c['id']] = wire['check_id']
        return convert(deepcopy(self.answer))



def test_end_to_end_and_privacy():
    with Fake() as f:
        pool = proposed('light.pool', title='Pool', question='Turn them off?',
            conditions=[dict(type='state', entity_id='light.pool', states=['on']), dict(type='place_empty', place_id='pool-house')],
            action=dict(entity_id='light.pool', service='light.turn_off', data={}))
        f.answer['checks'].append(pool)
        result = finder._run(NOW, background=False)
        check('error' not in result, str(result))
        stored = storage.get_house_checks()
        check(len(stored) == 2 and all(c['replay']['status'] == 'ready' for c in stored), 'found and replayed')
        check('binary_sensor.pool_person' in storage.get_house_place('pool-house')['proven'], 'camera detector proven')
        house_watch.reload()
        house_watch.tick(NOW)
        check(len(f.sent) == 2, 'watcher asked for garage and pool')
        payload = '\n'.join(s + t for s, t, _ in f.prompts)
        for private in ('person.secret', 'Private Member', '42.123456', '-71.123456', 'SECRET_TOKEN', '123 Hidden Street', 'PRIVATE_EVENT', 'latitude', 'longitude'):
            check(private not in payload, 'private value leaked: ' + private)
        check('person 1' in payload and 'away' in payload, 'anonymous people hours')
        check(f.reads.count('cover.garage') == 2, 'discarded device history reread for replay')


def test_gates_failures_and_hazards():
    with Fake() as f:
        f.settings['house_watch_enabled'] = False
        finder._run(NOW, background=True)
        finder.look_again(f.who)
        finder.watch_for('garage', f.who)
        check(not f.prompts and not f.reads, 'off must be inert')
        f.settings['house_watch_enabled'] = True
        check('error' in finder.look_again(None), 'recipient required')
        f.hist['cover.garage'] = None
        check('error' not in finder._run(NOW, background=False), 'isolated history failure continues')
        check(not storage.get_house_checks(), 'check needing unread history is skipped')
        f.hist['cover.garage'] = []
        finder._run(NOW, background=False)
        check(storage.get_house_checks()[0]['replay']['status'] == 'untested', 'empty is untested')
    with Fake() as f:
        f.key = False
        f.add('binary_sensor.leak', 'on', 'Water leak', 'moisture')
        finder._run(NOW, background=True)
        c = storage.get_house_checks()[0]
        check(c['source'] == 'hazard' and c['for_minutes'] == 0 and c['action'] is None, 'code hazard')
        check(not f.prompts and finder.status()['last_error'], 'missing model status')


def test_retired_and_concurrent_edit():
    with Fake() as f:
        finder._run(NOW, background=False)
        c = storage.get_house_checks()[0]
        storage.update_house_check(c['id'], {'retired': True, 'mode': 'off'})
        f.answer['checks'][0]['title'] = 'Different words'
        finder._run(NOW, background=True)
        check(storage.get_house_check(c['id'])['retired'], 'night cannot revive')
        result = finder.watch_for('Watch garage', f.who)
        check(result.get('check', {}).get('revived') and not result['check']['retired'], 'person revives')
    for edit in ({'mode': 'always'}, {'retired': True}, {'edited_by_person': True}):
        with Fake() as f:
            finder._run(NOW, background=False)
            c = storage.get_house_checks()[0]
            f.answer = dict(places=[], checks=[], narrow=[dict(check_id=c['id'], conditions=c['conditions'], for_minutes=10)])
            def model(*a, **kw):
                storage.update_house_check(c['id'], edit)
                return f.model(*a, **kw)
            with patch.object(finder, '_model', model):
                finder._run(NOW, background=False)
            check(storage.get_house_check(c['id'])['for_minutes'] == 0, 'concurrent edit wins')


def test_narrowing():
    old = dict(conditions=[dict(type='state', entity_id='cover.garage', states=['open']),
        dict(type='above', entity_id='sensor.a', value=10), dict(type='below', entity_id='sensor.b', value=20),
        dict(type='between', start='22:00', end='06:00'), dict(type='dark')], for_minutes=10, action=None, mode='always')
    check(finder._narrower(old, deepcopy(old)), 'equal accepted')
    for index, change in [(0, {'states': ['open', 'closed']}), (1, {'value': 9}), (2, {'value': 21}), (3, {'start': '21:00'})]:
        new = deepcopy(old)
        new['conditions'][index].update(change)
        check(not finder._narrower(old, new), 'wider refused')
    for field, value in [('for_minutes', 9), ('action', {'service': 'cover.close_cover'})]:
        check(not finder._narrower(old, dict(old, **{field: value})), 'wider field refused')
    new = deepcopy(old)
    new['conditions'].pop()
    check(not finder._narrower(old, new), 'removed dark refused')


def test_nightly_restart_retry_and_lock():
    with Fake() as f:
        f.answer = {'error': 'deferred'}
        finder._run(NOW, background=True)
        check(len(f.prompts) == 1, 'one failed call keeps allowance for retry')
        importlib.reload(finder)
        f.stack.enter_context(patch.object(finder, '_model', f.model))
        finder._run(NOW + dt.timedelta(minutes=29), background=True)
        check(len(f.prompts) == 1, 'persisted marker')
        f.answer = dict(places=[], checks=[proposed()], narrow=[])
        finder._run(NOW + dt.timedelta(minutes=30), background=True)
        finder._run(NOW + dt.timedelta(minutes=60), background=True)
        check(len(f.prompts) == 2, 'one further try only')
    with Fake() as f:
        entered, release = threading.Event(), threading.Event()
        def model(*a, **kw):
            entered.set()
            release.wait(5)
            return f.model(*a, **kw)
        with patch.object(finder, '_model', model):
            worker = threading.Thread(target=lambda: finder._run(NOW, background=False))
            worker.start()
            check(entered.wait(5), 'model entered')
            check('already looking' in finder.look_again(f.who)['error'], 'one run at a time')
            release.set()
            worker.join(5)
            check(not worker.is_alive(), 'finished')


def test_large_house():
    with Fake() as f:
        f.rows.clear()
        for i in range(3000):
            f.add('light.device_' + str(i), 'on', 'Lamp ' + str(i), area='Room ' + str(i // 1000))
        f.answer = dict(places=[], checks=[dict(title='Lamp', question='Off?', why='Waste',
            conditions=[dict(type='state', entity_id='light.device_0', states=['on'])], action=None)], narrow=[])
        tracemalloc.start()
        start = time.perf_counter()
        finder._run(NOW, background=True)
        first = [json.loads(t)['devices'][0]['entity_id'] for _, t, _ in f.prompts]
        check(len(f.prompts) == 2, 'two model calls')
        finder._run(NOW + dt.timedelta(days=1), background=True)
        second = [json.loads(t)['devices'][0]['entity_id'] for _, t, _ in f.prompts[2:]]
        check(second and second[0] not in first, 'next night rotates')
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        nights = 2
        def covered_devices():
            return {d['entity_id'] for _, t, _ in f.prompts for d in json.loads(t)['devices']}
        while len(covered_devices()) < 3000 and nights < 20:
            finder._run(NOW + dt.timedelta(days=nights), background=True)
            nights += 1
        check(len(covered_devices()) == 3000, 'all 3000 devices covered')
        elapsed = time.perf_counter() - start
        check(elapsed < 60, 'under a minute')
        print(json.dumps(dict(entities=3000, nights=nights, calls=len(f.prompts), characters=sum(len(s) + len(t) for s, t, _ in f.prompts),
                              history_reads=len(f.reads), seconds=round(elapsed, 3), peak_bytes=peak)))


def test_realistic_house():
    with Fake() as f:
        f.rows.clear()
        f.hist.clear()
        f.members[0]['name'] = 'Quill'
        f.add('person.secret', 'away', 'Quill', area='Home')
        f.add('cover.garage', 'open', 'Garage', 'garage', 'Garage')
        f.add('light.pool', 'on', 'Pool lights', area='Pool House')
        f.add('camera.pool', 'idle', 'Pool camera', area='Pool House', device='camera')
        f.add('binary_sensor.pool_person', 'off', 'Pool person detection', area='Pool House', device='camera')
        f.hist['binary_sensor.pool_person'] = [(NOW - dt.timedelta(days=10), 'on'), (NOW - dt.timedelta(days=9), 'off')]
        f.add('media_player.quillon_tv', 'playing', "Quill's Quillon TV", area='Room 0')
        rooms = ['Broken', 'Empty', 'Garage', 'Pool House'] + ['Room ' + str(i) for i in range(8)]
        for i in range(40):
            f.add('sensor.power_' + str(i), '100', 'Power ' + str(i), 'power', rooms[i % 12])
        while len(f.rows) < 400:
            i = len(f.rows)
            f.add('light.lamp_' + str(i), 'on', 'Lamp ' + str(i), area=rooms[i % 12])
        unread = next(r['entity_id'] for r in f.rows if r['domain'] == 'light' and r['entity_id'] != 'light.pool')
        f.hist[unread] = None
        original = f.request
        samples = None
        def readings(method, path, params=None, **kw):
            nonlocal samples
            eid = params['filter_entity_id']
            if not eid.startswith('sensor.power_'):
                return original(method, path, params=params, **kw)
            f.reads.append(eid)
            if samples is None:
                # HA's JSON decoder is not a Python loop building timestamps.
                # Generate shared sample text once, inside the measured region.
                samples = [((NOW - dt.timedelta(days=10) + dt.timedelta(seconds=i * 30)).isoformat(),
                            str(i % 10000 + 0.1)) for i in range(20000)]
            result = [dict(last_changed=at, state=value) for at, value in samples]
            result[0]['entity_id'] = eid
            return [result]
        seen, successful = set(), set()
        def model(system, text, **kw):
            f.prompts.append((system, text, kw))
            payload = json.loads(text)
            room = payload['devices'][0]['room']
            seen.update(d['room'] for d in payload['devices'])
            if any(d['room'] == 'Broken' for d in payload['devices']):
                return {'broken': True}
            successful.update(d['room'] for d in payload['devices'])
            answer = dict(places=[], checks=[], narrow=[])
            for d in payload['devices']:
                if d['name'] == 'Garage':
                    answer['checks'].append(proposed(d['entity_id']))
                if d['name'] == 'Pool lights':
                    answer['checks'].append(proposed(d['entity_id'], title='Pool',
                        conditions=[dict(type='state', entity_id=d['entity_id'], states=['on']),
                                    dict(type='place_empty', place_id=payload['places'][0]['id'])],
                        action=dict(entity_id=d['entity_id'], service='light.turn_off', data={})))
            return answer
        tracemalloc.start()
        start = time.perf_counter()
        with patch.object(ha_api, '_request', readings), patch.object(finder, '_model', model):
            finder._run(NOW, background=False)
        seconds = time.perf_counter() - start
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        stored = storage.get_house_checks()
        check({c['title'] for c in stored} == {'Garage', 'Pool'}, 'realistic garage and pool stored')
        check(all(c['replay']['status'] == 'ready' for c in stored), 'realistic replay ready')
        check({'Empty', 'Broken'} <= seen and finder.status()['rooms_done'] == 11, 'empty succeeds and broken loses only itself')
        for _, text, _ in f.prompts:
            check('media_player.quillon_tv' not in text and 'person.secret' not in text, 'realistic ids stay local')
            for d in json.loads(text)['devices']:
                if d['domain'] == 'sensor':
                    check(d['history']['readings'] == 20000 and len(json.dumps(d['history'])) < 1000, 'realistic bounded sensors')
        check(peak < 50 * 1024 * 1024, 'one numeric history held at a time')
        print(json.dumps(dict(entities=400, numeric_sensors=40, readings_each=20000, peak_bytes=peak,
            characters=sum(len(s) + len(t) for s, t, _ in f.prompts), calls=len(f.prompts), history_reads=len(f.reads), seconds=round(seconds, 3))))
        seen.clear()
        successful.clear()
        storage.house_checks_table.truncate()
        storage.set_app_state(finder._ROOMS, {})
        storage.set_app_state('house.finder.chunks', {})
        storage.set_app_state('house.finder.failures', {})
        with patch.object(ha_api, '_request', readings), patch.object(finder, '_model', model):
            for night in range(1, 21):
                finder._run(NOW + dt.timedelta(days=night), background=True)
                if set(rooms) - {'Broken'} <= successful: break
        check(set(rooms) <= seen, 'all 400-device rooms reached despite a bad room')
        check(set(rooms) - {'Broken'} <= successful, 'bad room cannot sink healthy rooms')
        check({'Garage', 'Pool'} <= {c['title'] for c in storage.get_house_checks()}, 'nightly finds garage and pool despite failing room')
        print(json.dumps(dict(entities=400, successful_coverage_nights=night, attempted_rooms=len(seen), successful_rooms=len(successful))))


def test_frequent_and_live():
    with Fake() as f:
        f.answer['checks'] = [proposed('light.pool', conditions=[dict(type='state', entity_id='light.pool', states=['on'])], action=None)]
        # This one is about replay: a person says the light is an ordinary one.
        storage.set_app_state(finder._AUTOMATIC_BY_PERSON, {'light.pool': 'regular'})
        f.hist['light.pool'] = [(NOW - dt.timedelta(days=10), 'off')]
        for i in range(9, 0, -1):
            day = (NOW - dt.timedelta(days=i)).replace(hour=12)
            f.hist['light.pool'].extend([(day, 'on'), (day + dt.timedelta(hours=1), 'off')])
        finder._run(NOW, background=False)
        c = storage.get_house_checks()[0]
        check(c['mode'] == 'off' and c['off_reason'] == 'frequent', 'frequent is off')
        check(c['replay']['asks_count'] == 9, 'full count')
        f.answer = dict(places=[], checks=[], narrow=[dict(check_id=c['id'], for_minutes=0,
            conditions=c['conditions'] + [dict(type='between', start='22:00', end='23:00')])])
        finder._run(NOW, background=False)
        c = storage.get_house_check(c['id'])
        check(c['mode'] == 'ask' and c['replay']['status'] == 'ready' and c.get('narrowed_from'), 'narrow returns to ready')
    for covered, asks, expected in [(False, 0, 'untested'), (True, 0, 'ready'), (True, 5, 'frequent')]:
        with Fake() as f:
            f.hist['light.pool'] = []
            f.answer['checks'] = [proposed('light.pool', conditions=[dict(type='state', entity_id='light.pool', states=['on'])], action=None)]
            finder._run(NOW, background=False)
            c = storage.get_house_checks()[0]
            storage.update_house_check(c['id'], {'created_ts': (NOW - dt.timedelta(days=8)).timestamp()})
            if covered:
                storage.set_app_state('house.watch.days', {(NOW - dt.timedelta(days=i)).date().isoformat(): {'watched_seconds': 86400, 'checks': {c['id']: 86400}} for i in range(1, 8)})
            for i in range(1, asks + 1):
                storage.save_house_ask(dict(check_id=c['id'], opened_ts=(NOW - dt.timedelta(days=i)).timestamp(), state='ended', reason='This check has not passed replay.'))
            finder._run(NOW, background=False)
            check(storage.get_house_check(c['id'])['replay']['status'] == expected, 'live judgement requires coverage')
            if covered:
                check(storage.get_house_check(c['id'])['replay']['asks_days'] == asks, 'the days shown are the days it was judged on')
    with Fake() as f:
        with patch.object(house_watch, 'health', lambda: {'running': True, 'last_pass_ts': NOW.timestamp(), 'last_error': None}):
            finder._record_watching(NOW)
            finder._record_watching(NOW + dt.timedelta(seconds=30))
            finder._record_watching(NOW + dt.timedelta(hours=2))
        evidence = storage.get_app_state('house.watch.days')
        check(evidence[NOW.date().isoformat()]['watched_seconds'] == 30, 'missed loops not counted')


def test_places_and_bad_answers():
    with Fake() as f:
        finder._run(NOW, background=False)
        p = storage.get_house_place('pool-house')
        storage.update_house_place(p['id'], {'by_person': True, 'name': 'My place'})
        f.answer['places'] = [dict(p, name='Model name')]
        f.answer['places'][0].pop('proven')
        finder._run(NOW, background=False)
        check(storage.get_house_place(p['id'])['name'] == 'My place', 'person place unchanged')
        before = storage.get_house_checks()
        f.answer = {'places': [], 'checks': [], 'narrow': []}
        finder._run(NOW, background=False)
        check(storage.get_house_checks() == before, 'empty model changes nothing')
    with Fake() as f:
        f.answer['checks'].append({'title': 'Bad'})
        finder._run(NOW, background=False)
        check(len(storage.get_house_checks()) == 1 and finder.status()['rejected']['invalid check'] == 1, 'one bad item does not lose good items across rooms')


def test_additional_boundaries():
    with Fake() as f:
        with patch.object(ha_api, 'mode', return_value='unconfigured'):
            finder._run(NOW, background=True)
            finder.look_again(f.who)
        check(not f.prompts and not f.reads, 'no HA means inert')
        original = f.request
        def switch_off(*a, **kw):
            value = original(*a, **kw)
            f.settings['house_watch_enabled'] = False
            return value
        with patch.object(ha_api, '_request', switch_off):
            finder._run(NOW, background=False)
        check(len(f.reads) == 1 and not f.prompts and not storage.get_house_checks(), 'switch off between reads')
    with Fake() as f:
        f.add('climate.room', 'heat', 'Heater')
        f.registry = [dict(entity_id='light.pool', entity_category='diagnostic')]
        raw_check = proposed('climate.room', action=dict(entity_id='climate.room', service='climate.set_temperature', data={'temperature': 22}),
            conditions=[dict(type='state', entity_id='climate.room', states=['heat'])])
        f.answer['checks'] = [raw_check]
        original = f.request
        def temperatures(method, path, params=None, **kw):
            data = original(method, path, params=params, **kw)
            if params['filter_entity_id'] == 'climate.room':
                data[0][0]['attributes'] = {'temperature': 21}
            return data
        with patch.object(ha_api, '_request', temperatures):
            finder._run(NOW, background=False)
            check(not storage.get_house_checks(), 'outside set point range rejected')
            raw_check['action']['data']['temperature'] = 21
            finder._run(NOW, background=False)
        check(len(storage.get_house_checks()) == 1, 'historic set point accepted')
        check(all('d3' not in [d['entity_id'] for d in json.loads(t)['devices']] for _, t, _ in f.prompts), 'diagnostics not devices')
    with Fake() as f:
        finder._run(NOW, background=False)
        c = storage.get_house_checks()[0]
        storage.save_house_ask(dict(check_id=c['id'], state='open', opened_ts=NOW.timestamp()))
        f.answer = dict(places=[], checks=[], narrow=[dict(check_id=c['id'], conditions=c['conditions'], for_minutes=5)])
        finder._run(NOW, background=False)
        check(storage.get_house_check(c['id'])['for_minutes'] == 0, 'open ask blocks narrowing')
    with Fake() as f:
        finder._run(NOW, background=False)
        c = storage.get_house_checks()[0]
        storage.update_house_check(c['id'], dict(mode='always', changed_by='p1', replay={'status': 'untested'}))
        result = dict(status='frequent', days=30, asks=[{'at': NOW.isoformat(), 'until': None} for i in range(80)], reason='Frequent')
        with patch.object(finder.house_replay, 'replay', return_value=result):
            finder._run(NOW, background=False)
        c = storage.get_house_check(c['id'])
        check(c['mode'] == 'always', 'person mode wins over frequency')
        check(len(c['replay']['asks']) == 50 and c['replay']['asks_count'] == 80, 'cap asks, retain count')
    with Fake() as f:
        f.rows.clear()
        for i in range(3000):
            f.add('binary_sensor.motion_' + str(i), 'off', 'Motion ' + str(i), 'motion', 'Room')
        f.answer = dict(places=[], checks=[dict(title='Movement', question='Check?', why='Movement',
            conditions=[dict(type='state', entity_id='binary_sensor.motion_0', states=['on'])], action=None)], narrow=[])
        finder._run(NOW, background=False)
        payloads = [json.loads(t) for _, t, _ in f.prompts]
        check(sum(len(p['devices']) for p in payloads) == 3000 and sum(len(p['detectors']) for p in payloads) == 3000, 'all devices and context batched')
        check(max(len(t) for _, t, _ in f.prompts) <= 60000, 'context respects prompt bound')


def test_fix_1_live_fields():
    with Fake() as f:
        finder._run(NOW, background=False)
        c = storage.get_house_checks()[0]
        storage.update_house_check(c['id'], {'replay': {'status': 'untested'}, 'episode': None,
            'question_only': False, 'always_reason': None, 'switched_on': False})
        def model(*a, **kw):
            # Exercise the watcher's real episode write while replay is running.
            house_watch.reload()
            house_watch.tick(NOW)
            storage.update_house_check(c['id'], {'always_reason': 'Live permission warning',
                'question_only': True, 'switched_on': True, 'importance_by_person': True, 'importance': 'minor'})
            f.live = storage.get_house_check(c['id'])
            return f.model(*a, **kw)
        with patch.object(finder, '_model', model):
            finder._run(NOW, background=False)
        final = storage.get_house_check(c['id'])
        for key in ('episode', 'question_only', 'always_reason', 'switched_on', 'importance'):
            check(final.get(key) == f.live.get(key), '1 live field ' + key)
    from test_house_watch import Fake as WatchFake
    for change in ('failure', 'permission', 'mode'):
        f = WatchFake()
        try:
            c = f.check(mode='always', always_by='p1', for_minutes=0, replay={'status': 'untested'},
                        episode=None, question_only=False, always_reason=None, switched_on=False)
            f.finish = 'open'
            f.allowed = change != 'permission'
            rows = [dict(entity_id=eid, name='Garage', area='Garage', domain=eid.split('.')[0],
                         state=r['state'], _state=r) for eid, r in f.rows.items()]
            live = []
            def model(*a, **kw):
                if change == 'mode':
                    house_watch.set_mode(c['id'], 'ask', f.who)
                else:
                    house_watch.tick(NOW)
                    house_watch.tick(NOW)
                live.append(storage.get_house_check(c['id']))
                return dict(places=[], checks=[], narrow=[])
            with patch.object(finder.house, '_catalogue', return_value=rows), \
                    patch.object(ha_api, 'get_entity_registry', return_value=[]), \
                    patch.object(ha_api, 'read_history', return_value=[]), \
                    patch.object(house_watch, 'start', return_value=None), \
                    patch.object(finder.model_pools, 'credentials', return_value=('fake', 'fake')), \
                    patch.object(finder, '_model', model):
                result = finder._run(NOW, background=False)
            check('error' not in result and live, '1 real watcher ran ' + change)
            final = storage.get_house_check(c['id'])
            for key in ('episode', 'question_only', 'always_reason', 'switched_on', 'always_by', 'mode'):
                check(final.get(key) == live[-1].get(key), '1 real watcher ' + change + ' ' + key)
            if change == 'failure':
                check(final['question_only'] and len(f.calls) == 1, '1 real failed close stays latched')
            elif change == 'permission':
                check(final['always_reason'] and final['mode'] == 'ask', '1 live permission loss')
            else:
                check(final['switched_on'], '1 live switch preserved')
        finally:
            f.close()


def test_fix_2_empty():
    with Fake() as f:
        f.answer = dict(places=[], checks=[], narrow=[])
        result = finder._run(NOW, background=False)
        check('error' not in result and finder.status()['rooms_done'] == finder.status()['rooms_total'], '2 empty succeeds')


def test_fix_3_batches():
    with Fake() as f:
        f.add('binary_sensor.leak', 'on', 'Leak', 'moisture')
        original = f.model
        count = [0]
        def model(*a, **kw):
            count[0] += 1
            return {'broken': True} if count[0] == 1 else original(*a, **kw)
        with patch.object(finder, '_model', model):
            finder._run(NOW, background=False)
        check(any(c['source'] == 'hazard' for c in storage.get_house_checks()) and count[0] > 1, '3 bad batch isolated')
    with Fake() as f:
        f.answer = {'error': 'deferred'}
        finder._run(NOW, background=True)
        finder._run(NOW + dt.timedelta(minutes=30), background=True)
        before_reads = len(f.reads)
        result = finder._run(NOW + dt.timedelta(minutes=60), background=True)
        check(result.get('due') is False and len(f.reads) == before_reads, '3 exhausted nightly allowance stays cheap')
    with Fake() as f:
        f.rows[:] = [r for r in f.rows if r['domain'] in {'cover', 'person'}]
        f.answer = {'error': 'deferred'}
        finder._run(NOW, background=True)
        check(storage.get_app_state(finder._NIGHT)['calls'] == 1, '3 one failed batch')
        f.answer = dict(places=[], checks=[proposed()], narrow=[])
        result = finder._run(NOW + dt.timedelta(minutes=30), background=True)
        check('error' not in result and len(f.prompts) == 2 and storage.get_house_checks(), '3 failed batch retried that night')
    with Fake() as f:
        storage.set_app_state(finder._NIGHT, dict(date=NOW.date().isoformat(), tries=1, calls=1, retry=True,
            at=(NOW - dt.timedelta(minutes=30)).timestamp(), completed=['Garage:0']))
        finder._run(NOW, background=True)
        check(len(f.prompts) == 1 and all(d['room'] == 'Pool House' for d in json.loads(f.prompts[0][1])['devices']), '3 retry skips completed batch')


def test_fix_4_history():
    with Fake() as f:
        f.hist['light.pool'] = None
        result = finder._run(NOW, background=False)
        check(any(c['conditions'][0].get('entity_id') == 'cover.garage' for c in storage.get_house_checks()), '4 one unread does not abort')
    with Fake() as f:
        finder._run(NOW, background=False)
        c = storage.get_house_checks()[0]
        storage.update_house_check(c['id'], {'replay': {'status': 'untested', 'reason': 'Keep this evidence'}})
        before = storage.get_house_check(c['id'])
        f.hist['cover.garage'] = None
        f.prompts.clear()
        finder._run(NOW, background=False)
        check(storage.get_house_check(c['id']) == before, '4 unread dependency keeps stored replay')
        garage = next(d for _, t, _ in f.prompts for d in json.loads(t)['devices'] if d['name'] == 'Garage')
        check('history' not in garage, '4 unread device has no history summary')
    with Fake() as f:
        for i in range(5):
            eid = 'binary_sensor.bad_' + str(i)
            f.add(eid, 'on', 'Bad sensor', 'moisture')
            f.hist[eid] = None
        with patch.object(ha_api, 'get_states', return_value=None):
            result = finder._run(NOW, background=False)
        check('could not be reached' in result.get('error', ''), '4 failed recorder and fresh states stop')
        check(not storage.get_house_checks() and not storage.get_house_places(), '4 stopped run writes no work')
    with Fake() as f:
        finder._run(NOW, background=False)
        c = storage.get_house_checks()[0]
        storage.update_house_check(c['id'], {'replay': {'status': 'untested', 'reason': 'Unchanged during outage'}})
        before_checks, before_places = storage.get_house_checks(), storage.get_house_places()
        unreachable = [False]
        def model(*a, **kw):
            unreachable[0] = True
            return f.model(*a, **kw)
        with patch.object(ha_api, 'states_unreachable', lambda: unreachable[0]), patch.object(finder, '_model', model):
            result = finder._run(NOW, background=False)
        check('error' in result and storage.get_house_checks() == before_checks and storage.get_house_places() == before_places, '4 outage during model stops before writes')


def test_fix_5_places():
    with Fake() as f:
        finder._run(NOW, background=False)
        def model(*a, **kw):
            storage.update_house_place('pool-house', {'proven': ['live.detector']})
            return f.model(*a, **kw)
        with patch.object(finder, '_model', model):
            result = finder._run(NOW, background=False)
        check('error' not in result and 'live.detector' in storage.get_house_place('pool-house')['proven'], '5 live proof merged')
        check('binary_sensor.pool_person' in storage.get_house_place('pool-house')['proven'], '5 both proof sets survive')
    with Fake() as f:
        finder._run(NOW, background=False)
        f.add('binary_sensor.kitchen', 'off', 'Kitchen presence', 'occupancy', 'Kitchen')
        def model(*a, **kw):
            storage.update_house_place('pool-house', {'name': 'My renamed room', 'by_person': True})
            return f.model(*a, **kw)
        with patch.object(finder, '_model', model):
            result = finder._run(NOW, background=False)
        check('error' not in result and storage.get_house_place('pool-house')['name'] == 'My renamed room', '5 live person place wins')
        check(storage.get_house_place('kitchen') is not None, '5 unrelated place still saved')


def test_fix_6_daemon():
    with Fake() as f:
        entered, release = threading.Event(), threading.Event()
        def model(*a, **kw):
            entered.set()
            release.wait(5)
            return f.model(*a, **kw)
        try:
            with patch.object(finder, '_model', model):
                start = time.perf_counter()
                finder.nightly(NOW)
                check(time.perf_counter() - start < 1, '6 nightly returns quickly')
                check(entered.wait(5), '6 daemon started')
                check(finder._worker.daemon, '6 daemon lifetime')
                finder.stop()
                before = storage.get_app_state(finder._STATUS)
                finder.start()  # A restarted lifespan cannot revive the old run.
                release.set()
                finder._worker.join(5)
                check(not storage.get_house_checks(), '6 shutdown writes nothing')
                check(not storage.get_house_places() and storage.get_app_state(finder._STATUS) == before, '6 stopped model cannot write places or status')
        finally:
            release.set()
            if hasattr(finder, '_worker') and finder._worker:
                finder._worker.join(5)
            if hasattr(finder, 'start'):
                finder.start()
    with Fake() as f:
        original = f.request
        def read(*a, **kw):
            result = original(*a, **kw)
            finder.stop()
            return result
        try:
            with patch.object(ha_api, '_request', read):
                finder._run(NOW, background=False)
            check(len(f.reads) == 1 and not f.prompts and not storage.get_house_places(), '6 shutdown during read')
        finally:
            finder.start()


def test_fix_7_summary():
    series = [(NOW + dt.timedelta(seconds=i), str(i)) for i in range(20000)]
    value = finder._summary(series)
    check(len(json.dumps(value)) < 1000 and value.get('readings') == 20000 and value.get('highest') == 19999, '7 bounded numeric summary')
    value = finder._summary([(NOW, 'state' + str(i)) for i in range(20)])
    check(value.get('state') == 'varies' and value.get('distinct') == 20, '7 varied categorical summary')
    with patch.object(ha_api, '_request', return_value=[]) as req:
        ha_api.read_history('sensor.power', 30)
        check(req.call_args.kwargs['params'].get('minimal_response') and req.call_args.kwargs['params'].get('significant_changes_only') == '0', '7 recorder flags')
    minimal = [[dict(entity_id='sensor.power', last_changed=NOW.isoformat(), state='10'),
                dict(last_changed=(NOW + dt.timedelta(minutes=1)).isoformat(), state='20')]]
    with patch.object(ha_api, '_request', return_value=minimal):
        check([v for _, v in ha_api.read_history('sensor.power', 30)] == ['10', '20'], '7 minimal rows inherit entity id')


def test_fix_8_ids():
    with Fake() as f:
        f.members[0]['name'] = 'Quill'
        f.add('media_player.quillon_tv', 'playing', "Quill's Quillon TV")
        finder._run(NOW, background=False)
        text = '\n'.join(t for _, t, _ in f.prompts)
        check('media_player.quillon_tv' not in text and "person 1's Quillon TV" in text, '8 opaque ids and whole names')
        check(all(re.fullmatch(r'd\d+', d['entity_id']) for _, t, _ in f.prompts for d in json.loads(t)['devices']), '8 short device ids')
        f.answer['checks'] = [proposed('media_player.quillon_tv', title="Quill's Quillon TV", question="Pause Quill's TV?",
            conditions=[dict(type='state', entity_id='media_player.quillon_tv', states=['playing'])],
            action=dict(entity_id='media_player.quillon_tv', service='media_player.media_pause', data={}))]
        finder._run(NOW, background=False)
        check(any(c['title'] == "Quill's Quillon TV" and c['action']['entity_id'] == 'media_player.quillon_tv'
                  for c in storage.get_house_checks()), '8 ids and possessive names round trip')
    with Fake() as f:
        f.answer['checks'].append(proposed('unknown.entity'))
        finder._run(NOW, background=False)
        check(len(storage.get_house_checks()) == 1 and finder.status()['rejected'].get('unknown model reference'), '8 unknown model ids rejected alone')
    with Fake() as f:
        f.members[0]['name'] = 'Quill'
        f.add('vacuum.secret_machine', 'docked', 'vacuum.secret_machine')
        f.add('sensor.labels', 'Quill', 'Label sensor', 'gas')
        f.hist['sensor.labels'] = [(NOW - dt.timedelta(days=10), 'Quill'), (NOW, 'vacuum.secret_machine')]
        finder._run(NOW, background=False)
        text = '\n'.join(t for _, t, _ in f.prompts)
        check('"Quill"' not in text and 'vacuum.secret_machine' not in text, '8 history state labels keep names and ids local')


def test_fix_9_request():
    with Fake() as f:
        def model(system, text, **kw):
            check(not f.reads, '9 no history before valid answer')
            payload = json.loads(text)
            if not any(d['name'] == 'Garage' for d in payload['devices']):
                return dict(places=[], checks=[], narrow=[])
            return f.model(system, text, **kw)
        with patch.object(finder, '_model', model):
            result = finder.watch_for('garage', f.who)
        check('check' in result and 'light.pool' not in f.reads, '9 request scoped reads')
        check(not storage.get_house_places(), '9 request leaves places alone')
    with Fake() as f:
        calls = []
        def model(system, text, **kw):
            check(not f.reads, '9 fallback batches still have no history')
            payload = json.loads(text)
            check(not payload['places'], '9 only stored places are available to a request')
            calls.append(payload['devices'][0]['room'])
            answer = dict(places=[], checks=[], narrow=[])
            for d in payload['devices']:
                if d['name'] == 'Garage':
                    answer['checks'].append({'title': 'Invalid garage'})
                if d['name'] == 'Pool lights':
                    answer['checks'].append(proposed(d['entity_id'], title='Pool fallback',
                        conditions=[dict(type='state', entity_id=d['entity_id'], states=['on'])], action=None))
            return answer
        with patch.object(finder, '_model', model):
            result = finder.watch_for('garage', f.who)
        check(result.get('check', {}).get('title') == 'Pool fallback' and calls == ['Garage', 'Pool House'], '9 continues after invalid first answer')
        check(set(f.reads) == {'light.pool'}, '9 only selected check replay dependencies')


def test_fix_10_replay_context():
    with Fake() as f:
        finder._run(NOW, background=False)
        c = storage.get_house_checks()[0]
        storage.update_house_check(c['id'], {'replay': dict(status='ready', days=30, asks_count=50, asks=[{'at': 'STAMP'}] * 50)})
        f.prompts.clear()
        finder._run(NOW, background=False)
        check('STAMP' not in '\n'.join(t for _, t, _ in f.prompts), '10 compact replay')


def test_fix_11_progress():
    with Fake() as f:
        original = f.request
        def read(*a, **kw):
            s = finder.status()
            check(s.get('stage') == 'reading' and s.get('total', 0) > 0, '11 reading progress')
            return original(*a, **kw)
        with patch.object(ha_api, '_request', read):
            result = finder._run(NOW, background=False)
        check('error' not in result, '11 read path ran')


def test_round2_edges():
    # 2 / 6: a fresh Always choice rejects an entire transfer chain.
    with Fake() as f:
        f.add('binary_sensor.second', 'off', 'Second motion', 'motion', 'Other')
        initial = finder.places_api.default_places(f.rows)
        p = next(p for p in initial if p['id'] == 'pool-house')
        q = next(p for p in initial if p['id'] == 'other')
        r = dict(q, id='third', name='Third', sources=[], signs=[])
        initial.append(r)
        for place in initial: storage.save_house_place(place)
        storage.save_house_check(dict(id='always', mode='always', conditions=[dict(type='place_empty', place_id=p['id'])]))
        moved = [dict(p, sources=[]), dict(q, sources=p['sources']), dict(r, sources=q['sources'])]
        rejected = []
        finder._save(moved, initial, [], {}, {}, rejected.append, None)
        check('place used by always' in rejected, '2 fresh always checked')
        check(all(storage.get_house_place(place['id'])['sources'] == place['sources'] for place in initial), '6 chain kept as a unit')
        partial = finder._places_from_answers([dict(places=[dict(p, sources=[], signs=[])])], [deepcopy(p)], f.rows, {}, rejected.append, partial=[p['id']])
        check(partial[0]['sources'] == p['sources'] and partial[0]['signs'] == p['signs'], '2 partial sources and signs')
    # 3: seven watched days never silence an urgent check.
    with Fake() as f:
        f.hist['cover.garage'] = []
        finder._run(NOW, background=False)
        c = storage.get_house_checks()[0]
        storage.update_house_check(c['id'], dict(importance='urgent', created_ts=(NOW - dt.timedelta(days=8)).timestamp()))
        storage.set_app_state('house.watch.days', {(NOW - dt.timedelta(days=i)).date().isoformat(): {'checks': {c['id']: 86400}} for i in range(1, 8)})
        for i in range(1, 7):
            storage.save_house_ask(dict(check_id=c['id'], state='ended', opened_ts=(NOW - dt.timedelta(days=i)).timestamp(), reason='This check has not passed replay.'))
        finder._run(NOW, background=False)
        check(storage.get_house_check(c['id'])['replay']['status'] == 'ready', '3 urgent live judgement')
    # 3 / 7: exercise the real answer and missing input paths.
    from test_house_watch import Fake as WatchFake
    for answer in ('always', 'never'):
        f = WatchFake()
        try:
            f.members[0]['name'] = 'Quill Testerson'
            f.check(for_minutes=0)
            house_watch.tick(NOW)
            with patch.object(house_watch, '_submit'):
                house_watch.answer(f.ask()['id'], answer, f.who, NOW)
            c = storage.get_house_check('garage')
            check(c.get('changed_by') == f.who.member_id and c.get('changed_ts') == NOW.timestamp(), '3 card choice audited: ' + answer)
        finally: f.close()
    f = WatchFake()
    try:
        f.check(for_minutes=0)
        for eid in ('cover.garage', 'person.one'):
            previous = f.rows[eid]['state']
            f.state(eid, 'unavailable')
            house_watch.tick(NOW)
            check('garage' in house_watch.health().get('unread_checks', []), '7 unread input: ' + eid)
            f.state(eid, previous)
        house_watch.tick(NOW)
        check(house_watch.health()['unread_checks'] == [], '7 readable again')
    finally: f.close()
    # 8: the real address setting, whole or just its street line.
    with Fake() as f:
        real = storage.get_settings()
        with patch.object(storage, 'get_settings', return_value=dict(real, home_location='7 Zorblat, Quillton 00000')):
            codec = finder._ModelIds(house._catalogue(), [], [])
        for text in ('lamp at 7 Zorblat, Quillton 00000', 'the 7 zorblat lamp'):
            check('zorblat' not in codec.words(text).casefold(), '8 home address hidden: ' + text)
    # 11: a retired check a person had edited comes back with their edits.
    with Fake() as f:
        finder._run(NOW, background=False)
        c = next(c for c in storage.get_house_checks() if c['source'] == 'argyle')
        storage.update_house_check(c['id'], dict(retired=True, mode='off', edited_by_person=True, title='Quill wrote this'))
        result = finder.watch_for(c['title'], f.who)
        back = storage.get_house_check(c['id'])
        check(not result.get('error') and not back['retired'] and back['mode'] == 'ask' and back['title'] == 'Quill wrote this', '11 edited check revived: ' + str(result.get('error')))
    # 9: look again packs rooms, and a failed pack is resent room by room.
    with Fake() as f:
        original, sizes = finder._model, []
        def flaky(system, text, **kw):
            sizes.append(len({d['room'] for d in json.loads(text)['devices']}))
            return None if len(sizes) == 1 else original(system, text, **kw)
        with patch.object(finder, '_model', flaky):
            result = finder.look_again(f.who)
        check(sizes[0] > 1 and max(sizes[1:]) == 1 and 'error' not in result, '9 failed pack resent alone: ' + str(sizes))
        check(not storage.get_app_state('house.finder.failures', {}), '9 recovered rooms carry no failure')
    # 16: a place sent by name alone can gain a detector and nothing else.
    with Fake() as f:
        rows = house._catalogue()
        found = finder.places_api.candidates(rows)[0]
        old = dict(id='yard', name='Yard', outdoor=True, sources=[], signs=['cover.garage'], by_person=False)
        raw = dict(id='yard', name='Shed', outdoor=False, by_person=False, signs=[], sources=[dict(entity_id=found['entity_id'], kind=found['kind'])])
        p = finder._places_from_answers([dict(places=[raw], _named_only={'yard'})], [dict(old)], rows, {}, lambda r: None)[0]
        check(p['outdoor'] and p['name'] == 'Yard' and p['signs'] == ['cover.garage'] and len(p['sources']) == 1, '16 name-only place only gains')
    # 9: admission is not a failure, and a claimed night survives a restart.
    with Fake() as f:
        marker = finder._claim_night(NOW)
        check(marker['retry'], '9 claim persists retry')
        f.answer = dict(error='daily budget', deferred=True)
        finder._run(NOW, background=True, night=marker)
        check(not storage.get_app_state('house.finder.failures', {}), '9 budget does not blame rooms')
    # 10: stop optional reads after ten minutes; retained inputs go first.
    with Fake() as f:
        values = iter([0] + [601] * 100)
        with patch.object(finder, 'clock', side_effect=lambda: next(values)):
            finder._prepare(NOW, None)
        check('person.secret' in f.reads and 'binary_sensor.pool_person' in f.reads and 'cover.garage' not in f.reads, '10 history time limit preserves required reads')
    # 11: a match switches off -> ask after releasing the run lock.
    with Fake() as f:
        finder._run(NOW, background=False)
        c = storage.get_house_checks()[0]
        storage.update_house_check(c['id'], dict(mode='off', episode='answered'))
        original = house_watch.set_mode
        def set_mode(*a, **kw):
            check(not finder._lock.locked(), '11 match releases lock before set_mode')
            return original(*a, **kw)
        with patch.object(house_watch, 'set_mode', set_mode):
            result = finder.watch_for('garage', f.who)
        check(result['check']['mode'] == 'ask' and result['check']['switched_on'] and result['check']['episode'] is None, '11 off match switched on')


def test_round2_rules(rule):
    with Fake() as f:
        if rule == 'window':
            with patch.object(finder.threading, 'Thread') as thread:
                result = finder.nightly(NOW.replace(hour=12))
                if result.get('due') and finder._lock.locked(): finder._lock.release()
            check(not result.get('due') and not thread.called, '17 window')
            return
        if rule == 'best_room':
            f.answer = dict(places=[], checks=[], narrow=[])
            finder.watch_for('pool lights', f.who)
            check(json.loads(f.prompts[0][1])['devices'][0]['room'] == 'Pool House', '17 best room')
            return
        if rule in ('move', 'person_place'):
            p = finder.places_api.default_places(f.rows)[0]
            p['by_person'] = rule == 'person_place'
            q = dict(p, id='other', name='Other', by_person=False, sources=[], signs=[])
            moved = dict(q, sources=p['sources'])
            result = finder._places_from_answers([dict(places=[moved])], [p, q], f.rows, {}, lambda r: None)
            if rule == 'move':
                ids = [x['entity_id'] for p in result for x in p['sources']]
                check(len(ids) == len(set(ids)) == 1, '17 detector single owner')
            else:
                check(result[0]['sources'] and not result[1]['sources'], '17 person place keeps detector')
            return
        if rule == 'hazard':
            f.add('binary_sensor.leak', 'on', 'Leak', 'moisture')
        if rule in ('replay_place', 'conflict'):
            f.answer['checks'] = [proposed('light.pool', conditions=[dict(type='state', entity_id='light.pool', states=['on']), dict(type='place_empty', place_id='pool-house')], action=None)]
        if rule.startswith('days'):
            f.hist['cover.garage'] = []
        finder._run(NOW, background=False)
        c = next(c for c in storage.get_house_checks() if (c['source'] == 'hazard') == (rule == 'hazard'))
        if rule in ('replay_place', 'conflict'):
            p = storage.get_house_place('pool-house')
            raw = {k: v for k, v in p.items() if k != 'proven'}
            f.answer = dict(places=[dict(raw, name='Better room')], checks=[], narrow=[])
            if rule == 'replay_place':
                with patch.object(finder.house_replay, 'replay', wraps=finder.house_replay.replay) as replay:
                    finder._run(NOW, background=False)
                check(replay.called, '17 changed place replayed')
            else:
                storage.update_house_check(c['id'], dict(replay={'status': 'untested', 'reason': 'original'}))
                original = f.model
                def model(*a, **kw):
                    storage.update_house_place(p['id'], {'name': 'Person edit', 'by_person': True})
                    return original(*a, **kw)
                with patch.object(finder, '_model', model):
                    finder._run(NOW, background=False)
                check(storage.get_house_check(c['id'])['replay'].get('reason') == 'original', '17 conflicted proposal skipped')
        elif rule in ('hazard', 'narrowing'):
            f.answer = dict(places=[], checks=[], narrow=[dict(check_id=c['id'], conditions=c['conditions'], for_minutes=5)])
            if rule == 'narrowing':
                storage.update_house_check(c['id'], {'for_minutes': 10})
            finder._run(NOW, background=False)
            check(storage.get_house_check(c['id'])['for_minutes'] == (0 if rule == 'hazard' else 10), '17 narrowing guard')
        elif rule.startswith('days'):
            storage.update_house_check(c['id'], {'created_ts': (NOW - dt.timedelta(days=8)).timestamp()})
            seconds, count = (43200, 1) if rule == 'days_count' else (30, 7)
            storage.set_app_state('house.watch.days', {(NOW - dt.timedelta(days=i)).date().isoformat(): {'checks': {c['id']: seconds}} for i in range(1, count + 1)})
            finder._run(NOW, background=False)
            check(storage.get_house_check(c['id'])['replay']['status'] == 'untested', '17 enough watched days')


def test_round2_mutations():
    import inspect
    mutations = [
        ('conflict', '_save', "if any(x.get('place_id') in conflicted for x in c['conditions']):", 'if False:'),
        ('replay_place', '_proposals', "changed_places = {p['id'] for p in places if p not in initial_places}", 'changed_places = set()'),
        ('move', '_places_from_answers', "q['sources'] = [x for x in q['sources'] if x['entity_id'] not in source_ids]", 'pass'),
        ('person_place', '_places_from_answers', "if any(q.get('by_person') or q['id'] in partial for q in overlaps):", 'if False:'),
        ('hazard', '_proposals', "old.get('source') in ('hazard', 'habit') or checks.is_hazard(old, catalogue)", 'False'),
        ('narrowing', '_proposals', 'not _narrower(old, c)', 'False'),
        ('days_count', '_test_proposals', 'len(watched) > len(dates) / 2', 'len(watched) > 0'),
        ('days_seconds', '_test_proposals', '>= 43200', '>= 1'),
        ('window', 'nightly', 'if not 2 <= now.hour < 5:', 'if False:'),
        ('best_room', '_batches', '(match(b), b[0], int(b[1]))', '(b[0], int(b[1]))'),
        ('reload', '_run', 'if changed:', 'if False:'),
    ]
    for rule, name, old, new in mutations:
        test = (lambda: test_round2(17)) if rule == 'reload' else (lambda: test_round2_rules(rule))
        test()
        original = getattr(finder, name)
        source = inspect.getsource(original)
        check(old in source, 'mutation target exists: ' + rule)
        namespace = dict(vars(finder))
        exec(compile(source.replace(old, new, 1), '<deliberate mutation ' + rule + '>', 'exec'), namespace)
        caught = False
        from types import FunctionType
        built = namespace[name]
        mutated = FunctionType(built.__code__, vars(finder), name, built.__defaults__)
        mutated.__kwdefaults__ = built.__kwdefaults__
        with patch.object(finder, name, mutated):
            try:
                test()
            except AssertionError:
                caught = True
        check(caught, 'mutation escaped: ' + rule)
        print('MUTATION', rule, 'caught')


def test_round2(number):
    with Fake() as f:
        if number == 1:
            with patch.object(ha_api, '_request', return_value=[]) as req:
                ha_api.read_history('light.pool', 30)
            check('end_time' in req.call_args.kwargs['params'], '1 recorder end time')
            check(req.call_args.kwargs['timeout'] == 30, '10 history timeout')
        elif number == 2:
            p = finder.places_api.default_places(f.rows)[0]
            changed = dict(p, sources=[], signs=[])
            result = finder._places_from_answers([dict(places=[changed])], [p], f.rows, {}, lambda r: None)
            check(result[0]['sources'] == p['sources'] and result[0]['signs'] == p['signs'], '2 no shrink')
        elif number in (3, 5, 11, 12, 14, 15, 17):
            finder._run(NOW, background=False)
            c = storage.get_house_checks()[0]
            if number == 3:
                storage.update_house_check(c['id'], dict(mode='always', always_by='p1', replay={'status': 'untested'}))
                with patch.object(finder.house_replay, 'replay', return_value=dict(status='frequent', asks=[], days=10)):
                    finder._run(NOW, background=False)
                check(storage.get_house_check(c['id'])['mode'] == 'always', '3 always authority')
            elif number == 5:
                storage.update_house_check(c['id'], dict(retired=True, mode='off', episode='answered'))
                result = finder.watch_for('garage', f.who)
                check(result.get('check', {}).get('episode') is None and result['check'].get('question_only'), '5 revival')
            elif number == 11:
                result = finder.watch_for('garage', f.who)
                check('already' in result.get('message', ''), '11 identity is a match')
            elif number == 12:
                f.answer = dict(places=[], checks=[], narrow=[dict(check_id=c['id'], conditions=c['conditions'], for_minutes=c['for_minutes'])])
                finder._run(NOW, background=False)
                check(not storage.get_house_check(c['id']).get('narrowed_from'), '12 ignore equal narrowing')
            elif number == 14:
                pool = proposed('light.pool', conditions=[dict(type='state', entity_id='light.pool', states=['on']), dict(type='place_empty', place_id='pool-house')], action=None)
                f.answer['checks'] = [pool]
                finder._run(NOW, background=False)
                pc = next(c for c in storage.get_house_checks() if any(x['type'] == 'place_empty' for x in c['conditions']))
                f.add('binary_sensor.extra', 'off', 'Extra detector', 'motion', 'Pool House')
                f.hist['binary_sensor.extra'] = None
                p = storage.get_house_place('pool-house')
                f.answer = dict(places=[{k: v for k, v in dict(p, sources=p['sources'] + [dict(entity_id='binary_sensor.extra', kind='motion')]).items() if k != 'proven'}], checks=[], narrow=[])
                finder._run(NOW, background=False)
                check(storage.get_house_check(pc['id'])['replay']['status'] == 'untested', '14 added unread detector')
            elif number == 15:
                storage.save_house_ask(dict(check_id=c['id'], state='ended', context={'motion_place': 'Pool House'}))
                f.prompts.clear()
                finder._run(NOW, background=False)
                contexts = [x for _, t, _ in f.prompts for q in json.loads(t)['checks'] for x in q['contexts']]
                check(contexts and contexts[0]['motion_place'], '15 place name context')
            else:
                with patch.object(house_watch, 'reload') as reload:
                    f.answer = dict(places=[], checks=[], narrow=[dict(check_id=c['id'], conditions=c['conditions'], for_minutes=20)])
                    finder._run(NOW, background=False)
                check(reload.call_count == 1, '17 reload after change')
        elif number == 4:
            f.add('light.hidden', 'on', 'Hidden', area='Other')
            def model(system, text, **kw):
                payload = json.loads(text)
                ids = {d['entity_id'] for d in payload['devices']}
                # A real whole-house id absent from this room must be rejected.
                return dict(places=[], checks=[proposed('d6' if 'd6' not in ids else 'd1', conditions=[dict(type='state', entity_id='d6' if 'd6' not in ids else 'd1', states=['on'])], action=None)], narrow=[])
            with patch.object(finder, '_model', model):
                finder.watch_for('garage', f.who)
            check(not storage.get_house_checks(), '4 batch scope')
        elif number == 6:
            p = finder.places_api.default_places(f.rows)[0]
            q = dict(p, id='other', name='Other', sources=[], signs=[])
            storage.save_house_place(p); storage.save_house_place(q)
            moved = [dict(p, sources=[]), dict(q, sources=p['sources'])]
            storage.update_house_place(p['id'], {'name': 'Person edit'})
            finder._save(moved, [p, q], [], {}, {}, lambda r: None, None)
            all_sources = [s['entity_id'] for place in storage.get_house_places() for s in place['sources']]
            check(len(all_sources) == len(set(all_sources)), '6 atomic move')
        elif number == 7:
            finder._run(NOW, background=False)
            cid = storage.get_house_checks()[0]['id']
            with patch.object(house_watch, 'health', return_value=dict(running=True, last_pass_ts=NOW.timestamp(), unread_checks=[cid])):
                finder._record_watching(NOW)
                finder._record_watching(NOW + dt.timedelta(seconds=30))
            evidence = storage.get_app_state('house.watch.days')
            check(not evidence[NOW.date().isoformat()]['checks'].get(cid), '7 unread earns no time')
        elif number == 8:
            f.members = [dict(id='p1', name='Quill Testerson'), dict(id='p2', name='Zorb Testerson')]
            codec = finder._ModelIds(f.rows, [], [])
            text = codec.words("quill's lamp Testerson 12 Oak Court after 10 minutes in the place")
            check('quill' not in text.lower() and 'Testerson' not in text and '12 Oak Court' not in text and 'in the place' in text, '8 private forms')
            check(codec.words('person 1 family name 1', returning=True) == 'Quill Testerson', '8 round trip')
        elif number == 9:
            f.answer = {'error': 'broken'}
            finder._run(NOW, background=True)
            check(len(f.prompts) == 1 and storage.get_app_state(finder._NIGHT)['retry'], '9 keep retry allowance')
        elif number == 10:
            for i in range(5):
                f.add('sensor.bad_' + str(i), '0', 'Bad', 'power')
                f.hist['sensor.bad_' + str(i)] = None
            result = finder._run(NOW, background=False)
            check('error' not in result and f.prompts, '10 fresh states survives slow recorder')
        elif number == 13:
            import ast
            from pathlib import Path
            tree = ast.parse(Path('main.py').read_text(encoding='utf-8'))
            check(any(isinstance(n, ast.Await) and isinstance(n.value, ast.Call) and ast.unparse(n.value.func) == 'asyncio.to_thread' and n.value.args and ast.unparse(n.value.args[0]) == 'house_finder.nightly' for n in ast.walk(tree)), '13 threaded nightly call')
        elif number == 16:
            f.add('binary_sensor.orphan', 'off', 'Pool detector', 'motion', area='')
            def model(system, text, **kw):
                payload = json.loads(text)
                d = next((d for d in payload['detectors'] if d['name'] == 'Pool detector'), None)
                return dict(places=[dict(id='n1', name='Pool shelter', outdoor=False, by_person=False, sources=[dict(entity_id=d['entity_id'], kind=d['kind'])], signs=[])] if d else [], checks=[], narrow=[])
            with patch.object(finder, '_model', model):
                finder._run(NOW, background=False)
            check(any(p['name'] == 'Pool shelter' for p in storage.get_house_places()), '16 orphan creates place')



def test_round3_ids_and_retry():
    # Item 2: malformed references lose their item, not the good neighbours.
    for bad in (12, [], {}, None):
        with Fake() as f:
            f.answer['checks'].append(proposed(action=dict(entity_id=bad, service='climate.set_temperature', data={'temperature': 21})))
            result = finder._run(NOW, background=False)
            check(not result.get('error'), '2: malformed action is isolated')
            check(bool(storage.get_house_checks()), '2: good garage survives')
    # Item 3: an exception before any model call still permits the second try.
    with Fake() as f:
        with patch.object(finder, '_prepare', side_effect=RuntimeError('invented outage')):
            finder._run(NOW, background=True)
        check(storage.get_app_state(finder._NIGHT, {})['retry'], '3: preparation error retains retry')
        check(finder._claim_night(NOW + dt.timedelta(minutes=31)) is not None, '3: second try due')


def test_round3_per_answer(**guessed):
    # Item 1: a full answer grants no authority to a later name-only answer.
    with Fake() as f:
        f.answer = dict(places=[], checks=[], narrow=[])
        finder._run(NOW, background=False)
        f.add('binary_sensor.quill', 'off', 'Quill detector', 'motion', area='')
        original = finder._batches
        def batches(*args):
            values, visited, cursor = original(*args)
            payload = deepcopy(values[0][2])
            full = deepcopy(payload)
            named = deepcopy(payload)
            named['places'] = [dict(id=p['id'], name=p['name'], context_only=True) for p in payload['places']]
            return [('Quill', '0', full), ('Testerson', '0', named)], visited, cursor
        storage.set_app_state('house.finder.failures', {'Testerson:0': 1})
        calls = []
        def model(system, text, **kw):
            payload = json.loads(text)
            calls.append(payload)
            if len(calls) == 1: return dict(places=[], checks=[], narrow=[])
            p = next(p for p in payload['places'] if p['name'] == 'Pool House')
            d = next(d for d in payload['detectors'] if d['name'] == 'Quill detector')
            return dict(places=[dict(id=p['id'], sources=[dict(entity_id=d['entity_id'], kind='motion')], **guessed)], checks=[], narrow=[])
        with patch.object(finder, '_batches', batches), patch.object(finder, '_model', model):
            result = finder._run(NOW, background=False)
        check(not result.get('error') and len(calls) == 2, '1: two successful calls')
        p = storage.get_house_place('pool-house')
        check(p['name'] == 'Pool House' and not p['outdoor'], '1: stored fields retained')
        check(any(x['entity_id'] == 'binary_sensor.quill' for x in p['sources']), '1: minimal name-only answer adds detector')


def test_round3_match():
    with Fake() as f:
        finder._run(NOW, background=False)
        c = storage.get_house_checks()[0]
        storage.update_house_check(c['id'], dict(replay={'status': 'untested'}, switched_on=False, mode='ask'))
        house_watch.tick(NOW)
        result = finder.watch_for('garage', f.who)
        check(result.get('check', {}).get('switched_on'), '4: explicit match switches on')
        check('no history' in result.get('message', ''), '4: replay explanation')
        for i in range(1, 5): house_watch.tick(NOW + dt.timedelta(minutes=i))
        check(any(a['state'] == 'open' for a in storage.get_house_asks()), '4: previously silent episode really asks')


def test_round3_minors():
    # Item 7: one malformed row cannot abort input health or a good check.
    with Fake() as f:
        finder._run(NOW, background=False)
        good = storage.get_house_checks()
        with patch.object(storage, 'get_house_checks', return_value=[dict(id='quill-bad', conditions=None)] + good):
            house_watch.tick(NOW)
        check('quill-bad' in house_watch.health()['unread_checks'], '7: malformed check unread')
        check(house_watch.health().get('last_pass_ts') == NOW.timestamp(), '7: pass completes')
    # Item 8: aliases persist across answers without merging different names.
    with Fake() as f:
        f.add('binary_sensor.quill', 'off', 'Quill', 'motion', area='')
        codec = finder._ModelIds(f.rows, [], [])
        payload = dict(devices=f.rows, unassigned_detectors=['binary_sensor.quill'])
        def place(name):
            return codec.answer(dict(places=[dict(id='n1', name=name, sources=[dict(entity_id=codec.devices['binary_sensor.quill'], kind='motion')])], checks=[], narrow=[]), lambda r: None, payload)['places'][0]['id']
        a, b, c = place('\u6d1e'), place('\u5c4b'), place('\u6d1e')
        check(a != b and a == c, '8: stable distinct empty slugs')
    # Item 10: expired optional recorder budget also covers set points.
    with Fake() as f:
        f.add('climate.quill', 'heat', 'Quill thermostat')
        elapsed = [0]
        read = finder._History.read
        attributes = []
        def history(reader, eid, attribute=None):
            if attribute: attributes.append(eid)
            value = read(reader, eid, attribute)
            elapsed[0] = 601
            return value
        with patch.object(finder, 'clock', lambda: elapsed[0]), patch.object(finder._History, 'read', history):
            finder._prepare(NOW, None)
        check('climate.quill' not in attributes, '10: no optional setpoint after deadline')


def test_round3_privacy():
    # Items 5 and 11: app home resolver, numbered streets, natural language.
    with Fake() as f:
        f.members = [dict(id='p1', name='Quill Testerson')]
        from services import maps
        with patch.object(maps, 'get_home_location', return_value='Quill Estate Address'):
            codec = finder._ModelIds([], [], [])
        for value in ('12 5th Avenue', '221B Oak Street', '12 N. Oak St', '12-14 Oak Street', "12 St. Quill's Road", 'Quill Estate Address'):
            check(codec.words(value) == '[private]', '5/11: hide ' + value)
        for value in ('open 5 minutes on the road', 'after 5 minutes on the square', 'past 2 on the trail'):
            check(codec.words(value) == value, '5: preserve ' + value)

if __name__ == '__main__':
    test_round3_ids_and_retry()
    test_round3_per_answer()
    test_round3_per_answer(name='Front', outdoor=True, signs=[], by_person=False)
    test_round3_match()
    test_round3_minors()
    test_round3_privacy()
    import re
    if '--mutations' in __import__('sys').argv:
        test_round2_mutations()
        raise SystemExit(0)
    if '--round2' in __import__('sys').argv:
        failures = []
        for number in range(1, 18):
            try:
                test_round2(number)
                print('ROUND2', number, 'PASS')
            except Exception as error:
                failures.append(number)
                print('ROUND2', number, 'FAIL', str(error))
        raise SystemExit(bool(failures))
    if '--fix-regressions' in __import__('sys').argv:
        failures = []
        for number in range(1, 12):
            test = next(v for k, v in globals().items() if k.startswith('test_fix_' + str(number) + '_'))
            try:
                test()
                print('FIX', number, 'PASS')
            except Exception as error:
                failures.append(number)
                print('FIX', number, 'FAIL', str(error))
        raise SystemExit(bool(failures))
    for number in range(1, 18):
        test_round2(number)
    for number in range(1, 12):
        next(v for k, v in globals().items() if k.startswith('test_fix_' + str(number) + '_'))()
    test_round2_edges()
    test_history()
    test_end_to_end_and_privacy()
    test_gates_failures_and_hazards()
    test_retired_and_concurrent_edit()
    test_narrowing()
    test_nightly_restart_retry_and_lock()
    test_frequent_and_live()
    test_places_and_bad_answers()
    test_additional_boundaries()
    # The two large houses and the deliberate breaks run in test_house_finder_large.py.
    print('house finder: PASS')
