"""Finder rules that only a real run wires up, each proved by breaking it.

Every test here passes on the real code, then must fail when its one line is
replaced in memory. Kept apart from test_house_finder.py so they run side by side.
"""
import datetime as dt
import inspect
import json
import textwrap
from copy import deepcopy
from types import FunctionType

from test_house_finder import Fake, NOW, check, finder, ha_api, house_watch, patch, proposed, storage
from test_house_finder import test_round3_per_answer as per_answer

EMPTY = dict(places=[], checks=[], narrow=[])


def run(**kw):
    result = finder._run(NOW, background=False, **kw)
    check(not result.get('error'), 'run completed: ' + str(result.get('error')))
    return result


def pool_check(**kw):
    return proposed('light.pool', title='Pool lights left on', action=None, conditions=[
        dict(type='state', entity_id='light.pool', states=['on']), dict(type='place_empty', place_id='pool-house')], **kw)


def loose(f, eid='binary_sensor.loose'):
    """A detector in no room, as a camera with no area in Home Assistant."""
    f.add(eid, 'off', 'Loose detector', 'motion', area='')
    return eid


def wire(payload, name, field='detectors'):
    return next(d['entity_id'] for d in payload[field] if d['name'] == name)


def place_wire(payload, name='Pool House'):
    return next(p['id'] for p in payload['places'] if p['name'] == name)


def scripted(answer):
    """A model that sees only the text it is sent."""
    return patch.object(finder, '_model', lambda system, text, **kw: answer(json.loads(text)))


def place_outside_batch():
    with Fake() as f:
        run()
        calls = []
        def answer(payload):
            calls.append(payload)
            if len(calls) > 1: return deepcopy(EMPTY)
            check(not payload['places'], 'the garage call holds no place')
            garage = wire(payload, 'Garage', 'devices')
            return dict(EMPTY, checks=[proposed(garage, conditions=[
                dict(type='state', entity_id=garage, states=['open']), dict(type='place_empty', place_id='p' + str(i))])
                for i in range(1, 6)])
        with scripted(answer):
            result = finder.watch_for('garage', f.who)
        check('check' not in result and len(storage.get_house_checks()) == 1, 'a guessed place id is refused')


def check_outside_batch():
    with Fake() as f:
        run()
        calls = []
        def answer(payload):
            calls.append(payload)
            if len(calls) > 1: return deepcopy(EMPTY)
            check(not payload['checks'], 'the pool call holds no check')
            return dict(EMPTY, match='c1')
        with scripted(answer):
            result = finder.watch_for('pool lights', f.who)
        check('check' not in result, 'a guessed check id is refused')


def new_place_keeps_existing():
    with Fake() as f:
        run()
        eid = loose(f)
        before = storage.get_house_place('pool-house')['sources']
        with scripted(lambda p: dict(EMPTY, places=[dict(id='n1', name='Pool House', outdoor=False, signs=[], by_person=False,
                sources=[dict(entity_id=wire(p, 'Loose detector'), kind='motion')])])):
            run()
        check(storage.get_house_place('pool-house')['sources'] == before, 'n1 never takes the id of an existing place')
        check(any(eid in {s['entity_id'] for s in p['sources']} for p in storage.get_house_places()), 'the loose detector is used')


def new_place_needs_loose_detector():
    with Fake() as f:
        run()
        loose(f)
        before = storage.get_house_places()
        with scripted(lambda p: dict(EMPTY, places=[dict(id='n1', name='Shed', outdoor=False, signs=[], by_person=False,
                sources=[dict(entity_id=wire(p, 'Pool person detection'), kind='camera')])])):
            run()
        check({p['id']: p['sources'] for p in storage.get_house_places()} == {p['id']: p['sources'] for p in before},
              'a placed detector cannot start a new place')


def always_place_within_run():
    with Fake() as f:
        p = finder.places_api.default_places(f.rows)[0]
        q = dict(p, id='other', name='Other', sources=[], signs=[])
        always = dict(id='a', mode='always', conditions=[dict(type='place_empty', place_id=p['id'])])
        rejected = []
        result = finder._places_from_answers([dict(places=[dict(q, sources=p['sources'])])], [deepcopy(p), q],
                                             f.rows, {}, rejected.append, [always])
        check(result[0]['sources'] == p['sources'] and rejected == ['place used by always'], 'an Always place keeps its detector')


def person_claims_detector():
    with Fake() as f:
        run()
        eid = loose(f)
        def answer(payload):
            storage.save_house_place(dict(id='quill-shed', name='Quill shed', outdoor=False, signs=[], by_person=True,
                                          sources=[dict(entity_id=eid, kind='motion')]))
            return dict(EMPTY, places=[dict(id=place_wire(payload), name='Pool House', outdoor=False, signs=[], by_person=False,
                                            sources=[dict(entity_id=wire(payload, 'Loose detector'), kind='motion')])])
        with scripted(answer):
            run()
        owners = [p['id'] for p in storage.get_house_places() if eid in {s['entity_id'] for s in p['sources']}]
        check(owners == ['quill-shed'], 'a detector a person placed during the run stays theirs: ' + str(owners))


def signs_are_not_inputs():
    with Fake() as f:
        run()
        check('light.pool' in storage.get_house_place('pool-house')['signs'], 'the pool light is a sign of use')
        storage.save_house_check(dict(storage.get_house_checks()[0], id='quill', conditions=[
            dict(type='state', entity_id='cover.garage', states=['open']), dict(type='place_empty', place_id='pool-house')]))
        light = next(r for r in f.rows if r['entity_id'] == 'light.pool')
        light['state'] = light['_state']['state'] = 'unavailable'
        house_watch.tick(NOW)
        check('quill' not in house_watch.health()['unread_checks'], 'an unreachable sign of use does not stop the trial')
        detector = next(r for r in f.rows if r['entity_id'] == 'binary_sensor.pool_person')
        detector['state'] = detector['_state']['state'] = 'unavailable'
        house_watch.tick(NOW + dt.timedelta(minutes=2))
        check('quill' in house_watch.health()['unread_checks'], 'an unreachable detector does')


def always_keeps_replay():
    with Fake() as f:
        f.answer['checks'] = [pool_check()]
        run()
        c = storage.get_house_checks()[0]
        storage.update_house_check(c['id'], dict(mode='always', always_by='p1', replay=dict(status='ready', days=30, asks=[], asks_count=0, reason='kept')))
        eid = loose(f)
        f.hist[eid] = None
        with scripted(lambda p: dict(EMPTY, places=[dict(id=place_wire(p), name='Pool House', outdoor=False, signs=[], by_person=False,
                sources=[dict(entity_id=wire(p, 'Loose detector'), kind='motion')])])):
            run()
        check(eid in {s['entity_id'] for s in storage.get_house_place('pool-house')['sources']}, 'the detector joined')
        check(storage.get_house_check(c['id'])['replay'].get('reason') == 'kept', 'an Always check keeps its replay')


def request_switches_on():
    with Fake() as f:
        f.hist['cover.garage'] = []
        result = finder.watch_for('garage', f.who)
        check(result.get('check', {}).get('replay', {}).get('status') == 'untested', 'no history to test: ' + str(result))
        for i in range(3): house_watch.tick(NOW + dt.timedelta(minutes=i))
        check(any(a['state'] == 'open' for a in storage.get_house_asks()), 'a requested untested check still asks')


def match_is_used():
    with Fake() as f:
        run()
        with scripted(lambda p: dict(EMPTY, match=p['checks'][0]['check_id']) if p['checks'] else deepcopy(EMPTY)):
            result = finder.watch_for('garage', f.who)
        check('already' in result.get('message', ''), 'the match is reported: ' + str(result))


def narrowing_remembers_little():
    with Fake() as f:
        run()
        c = storage.get_house_checks()[0]
        f.answer = dict(EMPTY, narrow=[dict(check_id=c['id'], conditions=c['conditions'], for_minutes=5)])
        run()
        c = storage.get_house_check(c['id'])
        check(c['for_minutes'] == 5 and set(c['narrowed_from']) == {'conditions', 'for_minutes'}, 'only the previous rule is kept')


def climate_ranges_by_batch():
    with Fake() as f:
        f.add('climate.garage', 'heat', 'Garage heat')
        f.add('climate.pool', 'heat', 'Pool heat', None, 'Pool House')
        storage.set_app_state('house.finder.failures', {'Garage:0': 1})     # so the two rooms travel apart
        original = ha_api.read_history
        def read(eid, days, attribute=None):
            return [(NOW.isoformat(), 20), (NOW.isoformat(), 22)] if attribute else original(eid, days)
        with patch.object(ha_api, 'read_history', read):
            run()
        payloads = [json.loads(t) for _, t, _ in f.prompts]
        check(len(payloads) == 2 and all(p['climate_ranges'] for p in payloads), 'both rooms send a range')
        check(all(set(p['climate_ranges']) <= {d['entity_id'] for d in p['devices']} for p in payloads), 'ranges stay with their own devices')


def history_order():
    with Fake() as f:
        f.add('binary_sensor.aaa_door', 'off', 'Shed door', 'door')
        f.add('sensor.aaa_power', '5', 'Power', 'power')
        run()
        order = [f.reads.index(e) for e in ('person.secret', 'cover.garage', 'binary_sensor.aaa_door', 'sensor.aaa_power')]
        check(order == sorted(order), 'people, then devices, then sensors, then numbers: ' + str(order))


def frequent_reply():
    with Fake() as f:
        asks = [dict(at=NOW.isoformat(), until=None)] * 19
        with patch.object(finder.house_replay, 'replay', lambda *a: dict(status='frequent', days=28, asks=asks, reason='often')):
            result = finder.watch_for('garage', f.who)
        check('It would have asked 19 times in 28 days.' in result.get('message', ''), 'the reply says how often: ' + str(result))


def failure_counts_apart():
    with Fake() as f:
        storage.set_app_state('house.finder.failures', {'Garage:0': 1})
        run()
        rooms = [{d['room'] for d in json.loads(t)['devices']} for _, t, _ in f.prompts]
        check(len(rooms) == 2 and all(len(r) == 1 for r in rooms), 'a room that failed travels apart: ' + str(rooms))


def name_only_through_run():
    per_answer(name='Front', outdoor=True, signs=[], by_person=False)


def new_place(p, name, wired='n1', detector='Loose detector', **kw):
    return dict(dict(id=wired, name=name, outdoor=False, signs=[], by_person=False,
                     sources=[dict(entity_id=wire(p, detector), kind='motion')]), **kw)


def new_place_hash_is_free():
    for name in ('Shed', '\u6d1e'):
        with Fake() as f:
            run()
            for i in range(4):
                before = {p['id']: p for p in storage.get_house_places()}
                eid = 'binary_sensor.loose' + str(i)
                f.add(eid, 'off', 'Loose ' + str(i), 'motion', area='')
                with scripted(lambda p: dict(EMPTY, places=[new_place(p, name, detector='Loose ' + str(i), outdoor=True)])):
                    run()
                after = {p['id']: p for p in storage.get_house_places()}
                check(all(after[k]['sources'] == v['sources'] for k, v in before.items()) and len(after) == len(before) + 1,
                      f'place {i} named {name!a} is its own place')
                storage.update_house_place(next(k for k in after if k not in before), {'by_person': True})


def new_places_stay_apart():
    """Two calls of one run, each naming a new place that shortens to 'shed'."""
    with Fake() as f:
        eid = loose(f)
        codec = finder._ModelIds(f.rows, [], [])
        payload = dict(detectors=[dict(entity_id=eid)], unassigned_detectors=[eid])
        ids = []
        for name in ('Shed', 'Shed!', 'Shed'):
            place = dict(id='n1', name=name, sources=[dict(entity_id=codec.devices[eid], kind='motion')])
            ids.append(codec.answer(dict(EMPTY, places=[place]), lambda reason: None, payload)['places'][0]['id'])
        check(ids[0] != ids[1] and ids[0] == ids[2], 'two names stay two places across calls: ' + str(ids))


def repeated_new_id():
    with Fake() as f:
        run()
        for i in (1, 2): f.add('binary_sensor.loose' + str(i), 'off', 'Loose ' + str(i), 'motion', area='')
        with scripted(lambda p: dict(EMPTY, places=[new_place(p, 'Shed', 'n1', 'Loose 1'), new_place(p, 'Attic', 'n1', 'Loose 2')])):
            run()
        check([p['id'] for p in storage.get_house_places()] == ['pool-house'], 'an id used twice names neither place')


def matched(**fields):
    with Fake() as f:
        run()
        c = storage.get_house_checks()[0]
        storage.update_house_check(c['id'], fields)
        with patch.object(house_watch, 'set_mode', wraps=house_watch.set_mode) as set_mode:
            result = finder.watch_for('garage', f.who)
        check('already' in result.get('message', ''), 'matched: ' + str(result))
        return set_mode.called, result['message']


def always_match_left_alone():
    check(not matched(mode='always', always_by='p1', replay=dict(status='untested'))[0], 'a request leaves Always alone')


def hazard_match_left_alone():
    check(not matched(source='hazard', replay=None or {})[0], 'an alarm is already on')


def speaking_match_left_alone():
    check(not matched(mode='ask', replay=dict(status='untested'), switched_on=True)[0], 'already switched on')
    check(not matched(mode='ask', replay=dict(status='ready'))[0], 'already asking')


def match_says_how_often():
    called, message = matched(mode='off', replay=dict(status='frequent', asks_count=19, days=28))
    check(called and 'It would have asked 19 times in 28 days.' in message, 'the match says how often: ' + message)


def full_wins_in_one_call():
    with Fake() as f:
        run()
        loose(f)
        # Both rooms travel in one call: the place in full, and by name for the loose detector.
        with scripted(lambda p: dict(EMPTY, places=[dict(new_place(p, 'Pool cottage'), id=place_wire(p))])):
            run()
        check(storage.get_house_place('pool-house')['name'] == 'Pool cottage', 'a place seen in full may be renamed')


def no_model_reads_once():
    with Fake() as f:
        f.key = False
        finder._run(NOW, background=True)
        check(finder._claim_night(NOW + dt.timedelta(minutes=31)) is None, 'no second look without a model')


A = finder._ModelIds
RULES = [
    (place_outside_batch, A, 'answer', "scoped.places = {k: v for k, v in self.places.items() if v in refs}", 'scoped.places = dict(self.places)'),
    (check_outside_batch, A, 'answer', "scoped.checks = {k: v for k, v in self.checks.items() if v in refs}", 'scoped.checks = dict(self.checks)'),
    (new_place_keeps_existing, A, 'answer', 'if not key or key in self.places or key in scoped.places or key in self._new_places.values():', 'if not key:'),
    (new_place_hash_is_free, A, 'answer', "while key in self.places or key in scoped.places or key in self._new_places.values():", 'while False:'),
    (new_places_stay_apart, A, 'answer', 'if not key or key in self.places or key in scoped.places or key in self._new_places.values():', 'if not key or key in self.places or key in scoped.places:'),
    (repeated_new_id, A, 'answer', "if fresh_ids[raw['id']] > 1:", 'if False:'),
    (always_match_left_alone, finder, 'watch_for', "c.get('mode') == 'ask' and c.get('source') != 'hazard' and", "c.get('source') != 'hazard' and"),
    (hazard_match_left_alone, finder, 'watch_for', " and c.get('source') != 'hazard'", ''),
    (speaking_match_left_alone, finder, 'watch_for', "and not c.get('switched_on')", ''),
    (match_says_how_often, finder, 'watch_for', "if replay.get('status') == 'frequent':", 'if False:'),
    (full_wins_in_one_call, finder, '_run', "if p.get('context_only')} - full", "if p.get('context_only')}"),
    (no_model_reads_once, finder, '_run', 'retry = failed', 'retry = bool(model_error)'),
    (new_place_needs_loose_detector, A, 'answer', "if not any(isinstance(x, dict) and x.get('entity_id') in {self.devices.get(e) for e in orphans} for x in sources):", 'if False:'),
    (always_place_within_run, finder, '_places_from_answers', "if any(q['id'] in protected for q in overlaps):", 'if False:'),
    (person_claims_detector, finder, '_save', "conflicted.update((p['id'], fresh['id']))", 'pass'),
    (name_only_through_run, finder, '_run', "if p.get('context_only')} - full", 'if False}'),
    (signs_are_not_inputs, house_watch, 'tick', "{x['entity_id'] for x in p['sources']}", "{x['entity_id'] for x in p['sources']} | set(p['signs'])"),
    (always_keeps_replay, finder, '_test_proposals', "if old and gained and c.get('mode') != 'always':", 'if old and gained:'),
    (request_switches_on, finder, '_proposals', 'question_only=True, switched_on=True)', 'question_only=True)'),
    (match_is_used, finder, '_run', "if response.get('match'):", 'if False:'),
    (narrowing_remembers_little, finder, '_proposals', "{k: deepcopy(old[k]) for k in ('conditions', 'for_minutes')}", 'deepcopy(old)'),
    (climate_ranges_by_batch, finder, '_batches', 'for k, v in ranges.items() if k in ids}', 'for k, v in ranges.items()}'),
    (history_order, finder, '_prepare', 'sorted(retained | set(domains), key=order)', 'sorted(retained | set(domains))'),
    (frequent_reply, finder, '_run', "if replay.get('status') == 'frequent':", 'if False:'),
    (failure_counts_apart, finder, '_run', "failures.get(r + ':' + p, 0) != count or ", ''),
]


def broken(owner, name, old, new):
    original = getattr(owner, name)
    module = finder if owner is A else owner
    source = textwrap.dedent(inspect.getsource(original))
    check(source.count(old) == 1, f'{name} holds the line once: {old}')
    space = {}
    exec(compile(source.replace(old, new), f'<{name} broken>', 'exec'), space)
    built = space[name]
    function = FunctionType(built.__code__, vars(module), name, built.__defaults__)
    function.__kwdefaults__ = built.__kwdefaults__
    return patch.object(owner, name, function)


def test_rules():
    failed = []
    for test, *where in RULES:
        try:
            test()
        except Exception as error:
            failed.append(f'{test.__name__}: {type(error).__name__}: {error}')
            continue
        patched = broken(*where)    # outside the try: a stale line is an error, not a catch
        try:
            with patched:
                test()
        except AssertionError as error:
            print('caught', test.__name__, '-', error)
        except Exception as error:
            failed.append(f'{test.__name__} broke oddly: {type(error).__name__}: {error}')
        else:
            failed.append(f'{test.__name__}: the break went unnoticed')
    check(not failed, '\n  '.join(['rules'] + failed))


def _paths(value, path=()):
    yield path
    if isinstance(value, (dict, list)):
        for k, v in (value.items() if isinstance(value, dict) else enumerate(value)):
            yield from _paths(v, path + (k,))


def _put(value, path, bad):
    if not path: return bad
    value = deepcopy(value)
    spot = value
    for k in path[:-1]: spot = spot[k]
    spot[path[-1]] = bad
    return value


def test_malformed_answers():
    """Any field of any item may be any JSON value; only that item is lost."""
    for bad in (7, ['d1'], {'a': 1}, None):
        with Fake() as f:
            run()
            f.add('binary_sensor.leak', 'off', 'Leak', 'moisture')
            tried = []
            def answer(p):
                light, garage, room = wire(p, 'Pool lights', 'devices'), wire(p, 'Garage', 'devices'), place_wire(p)
                detector = dict(entity_id=wire(p, 'Pool person detection'), kind='camera')
                items = dict(
                    places=dict(id=room, name='Pool House', outdoor=False, sources=[detector], signs=[light], by_person=False),
                    checks=dict(proposed(garage), conditions=[dict(type='state', entity_id=garage, states=['opening']),
                        dict(type='place_empty', place_id=room), dict(type='between', start='01:00', end='05:00')]),
                    narrow=dict(check_id=p['checks'][0]['check_id'], conditions=p['checks'][0]['conditions'], for_minutes=5))
                result = {k: [_put(item, path, bad) for path in _paths(item)] for k, item in items.items()}
                tried.append(sum(map(len, result.values())))
                result['checks'].append(proposed(light, title='Good one', action=None, conditions=[dict(type='state', entity_id=light, states=['on'])]))
                return result
            with scripted(answer):
                run()
            stored = storage.get_house_checks()
            check(tried == [tried[0]] and tried[0] > 30, 'every field was tried')
            check(any(c['title'] == 'Good one' for c in stored), f'the good check survives {bad!r}')
            check(any(c['source'] == 'hazard' for c in stored), f'the leak alarm survives {bad!r}')
            check(any(s['entity_id'] == 'binary_sensor.pool_person' for s in storage.get_house_place('pool-house')['sources']), 'the place keeps its camera')
        # The same through a request, where a thermostat is read before validation.
        with Fake() as f:
            def asked(p):
                garage = next((d['entity_id'] for d in p['devices'] if d['name'] == 'Garage'), None)
                return dict(EMPTY, checks=[proposed(garage, action=dict(entity_id=bad, service='climate.set_temperature', data=dict(temperature=20))),
                                           proposed(garage)] if garage else [])
            with scripted(asked):
                result = finder.watch_for('garage', f.who)
            check(result.get('check', {}).get('title') == 'Garage', f'a request survives {bad!r}: {result}')


def test_outage_keeps_second_try():
    for moment in ('reading', 'thinking'):
        with Fake() as f:
            down = []
            original, request = f.model, f.request
            def reading(*a, **kw):
                if moment == 'reading': down.append(1)
                return request(*a, **kw)
            def thinking(*a, **kw):
                down.append(1)
                return original(*a, **kw)
            with patch.object(ha_api, 'states_unreachable', lambda: bool(down)), patch.object(ha_api, '_request', reading), \
                 patch.object(finder, '_model', thinking):
                check(finder._run(NOW, background=True).get('error'), moment + ': the outage ends the run')
            check(not storage.get_house_checks(), moment + ': nothing is stored')
            later = NOW + dt.timedelta(minutes=31)
            result = finder._run(later, background=True)
            check(not result.get('error') and result.get('due') is not False and storage.get_house_checks(), f'{moment}: the second try works: {result}')
            check(not storage.get_app_state(finder._NIGHT)['retry'], moment + ': a good run ends the night')


def test_climate_limit_spares_used_thermostats():
    with Fake() as f:
        f.add('climate.used', 'heat', 'Used')
        f.add('climate.spare', 'heat', 'Spare')
        storage.save_house_check(dict(id='quill', title='t', question='q', why='w', mode='ask', for_minutes=0, action=None, source='person',
                                      conditions=[dict(type='state', entity_id='climate.used', states=['heat'])]))
        read = []
        def history(reader, eid, attribute=None):
            if attribute: read.append(eid)
            return []
        f.add('climate.driven', 'heat', 'Driven')
        storage.save_house_check(dict(storage.get_house_check('quill'), id='quill2', conditions=[dict(type='nobody_home')],
                                      action=dict(entity_id='climate.driven', service='climate.set_temperature', data=dict(temperature=18))))
        values = iter([0])
        with patch.object(finder, 'clock', lambda: next(values, 601)), patch.object(finder._History, 'read', history):
            finder._prepare(NOW, None)
        check(sorted(read) == ['climate.driven', 'climate.used'], 'only the thermostats checks use is still read: ' + str(read))


if __name__ == '__main__':
    test_malformed_answers()
    test_outage_keeps_second_try()
    test_climate_limit_spares_used_thermostats()
    test_rules()
    print('house finder rules: PASS')
