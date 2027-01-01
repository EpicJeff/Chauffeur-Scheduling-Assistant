"""Round-three regressions, offline HA and real executor where required."""
from test_house_watch import *
from collections import deque


def device_blocked(c):
    return watch._blocked(c)


def M1_device_latch(f):
    f.finish = 'open'
    for cid in ('one', 'two'):
        f.check(id=cid, mode='always', always_by='p1', for_minutes=0)
    with patch.object(watch, '_submit', REAL_SUBMIT):
        watch.tick(NOW)
        with watch._executor_lock:
            executor = watch._executor
        executor.shutdown(wait=True)
    check(len(f.calls) == 1, 'M1: one failed attempt per device')
    watch._halt.clear()
    f.check(id='later', mode='always', always_by='p1', for_minutes=0)
    watch.tick(NOW + dt.timedelta(hours=3))
    check(len(f.calls) == 1 and f.ask()['state'] == 'open', 'M1: later check respects device latch')
    storage.update_house_check('one', {'mode': 'off'})
    storage.update_house_check('two', {'retired': True})
    storage.update_house_check('later', {'mode': 'off'})
    f.state('cover.garage', 'closed')
    watch.tick(NOW)
    check(not device_blocked(storage.get_house_check('one')), 'M1: full pass clears even disabled checks')


def M1_queued_taps(f):
    for cid in ('one', 'two'):
        f.check(id=cid, for_minutes=0)
    watch.tick(NOW)
    asks = storage.get_house_asks()
    entered, release = threading.Event(), threading.Event()
    def call(*a):
        entered.set()
        check(release.wait(3), 'release tap')
        return f.call(*a)
    f.finish = 'open'
    with patch.object(watch, '_submit', REAL_SUBMIT), patch.object(ha_api, 'call_service', call):
        watch.answer(asks[0]['id'], 'do', f.who, NOW)
        check(entered.wait(3), 'tap entered service')
        watch.answer(asks[1]['id'], 'do', f.who, NOW)
        release.set()
        # Drain before shutdown, which deliberately preserves unfinished answers.
        with watch._executor_lock:
            executor = watch._executor
        executor.shutdown(wait=True)
    check(len(f.calls) == 1, 'M1: older queued tap cannot repeat attempt')
    ask = storage.get_house_ask(asks[1]['id'])
    check(ask['state'] == 'open' and watch.LAST_TRY in watch.ask_view(ask)['text'], 'M1: queued tap questions with last try')
    watch.answer(ask['id'], 'do', f.who)
    check(len(f.calls) == 2, 'M1: new tap after failure may act')


def M2_results(f):
    for auto in (False, True):
        for retired in (False, True):
            for finish in ('open', 'closed'):
                f.check(mode='always' if auto else 'ask', always_by='p1', for_minutes=0, episode=None, retired=False)
                storage.db.table('house_devices').truncate()
                f.state('cover.garage', 'open')
                f.finish = finish
                f.sent.clear()
                def call(*a):
                    storage.update_house_check('garage', {'mode': 'off', 'retired': retired})
                    return f.call(*a)
                with patch.object(ha_api, 'call_service', call):
                    watch.tick(NOW)
                    if not auto:
                        f.sent.clear()
                        watch.answer(f.ask()['id'], 'do', f.who, NOW)
                check(len(f.sent) == 2 and all(x[1]['result'] for x in f.sent), f'M2: result to both after Off/Forget {auto} {retired} {finish} {f.sent}')


def M3_restart(f):
    for auto in (False, True):
        f.check(mode='always' if auto else 'ask', always_by='p1', for_minutes=0, episode=None)
        watch._halt.clear()
        entered = threading.Event()
        def service(*a):
            watch._halt.set()
            entered.set()
            return True
        with patch.object(watch, '_submit', REAL_SUBMIT), patch.object(ha_api, 'has_service', service):
            watch.tick(NOW)
            if not auto:
                watch.answer(f.ask()['id'], 'do', f.who, NOW)
            check(entered.wait(3), 'M3: executor entered service discovery')
            watch.stop()
        old = f.ask()
        check(old['state'] == 'answered' and not old.get('result'), 'M3: shutdown preserves unanswered result')
        f.sent.clear()
        with patch.object(ha_api, 'mode', return_value='unconfigured'):
            watch.start()
        check(len(f.sent) == 2 and f.ask()['state'] == 'failed', 'M3: restart notice delivered')
        watch._halt.clear()
        watch.tick(NOW)
        check(f.ask()['state'] == 'open' and f.ask()['id'] != old['id'] and not f.calls, 'M3: restarted episode asks, never auto acts')


def S1_duration(f):
    f.check(for_minutes=5)
    watch._first = False
    watch.tick(NOW)
    f.state('cover.garage', 'closing', NOW + dt.timedelta(minutes=3))
    f.state('person.one', 'unknown', NOW + dt.timedelta(minutes=3))
    watch.tick(NOW + dt.timedelta(minutes=3))
    f.state('cover.garage', 'open', NOW + dt.timedelta(minutes=4))
    f.state('person.one', 'away', NOW + dt.timedelta(minutes=4))
    watch.tick(NOW + dt.timedelta(minutes=5))
    check(not storage.get_house_asks(), 'S1: unknown phone resets duration during movement')
    watch.tick(NOW + dt.timedelta(minutes=10))
    check(f.ask()['state'] == 'open', 'S1: asks after full known duration')


def S1_short_movement(f):
    f.check(for_minutes=5)
    watch._first = False
    watch.tick(NOW)
    f.state('cover.garage', 'closing', NOW + dt.timedelta(minutes=3))
    watch.tick(NOW + dt.timedelta(minutes=3))
    f.state('cover.garage', 'open', NOW + dt.timedelta(minutes=4))
    watch.tick(NOW + dt.timedelta(minutes=5))
    check(f.ask()['state'] == 'open', '17: brief movement preserves duration')


def S2_non_done(f):
    f.check(mode='always', always_by='p1', for_minutes=0)
    with patch.object(ha_api, 'get_state_fresh', lambda eid: None if eid == 'person.one' else f.rows.get(eid)):
        watch.tick(NOW)
    check(f.ask().get('result_status') == 'not confirmed', 'S2: initial failed read')
    watch.tick(NOW + dt.timedelta(minutes=1))
    aid = f.ask()['id']
    check(f.ask()['state'] == 'open' and not f.calls, 'S2: failure becomes normal question')
    watch.tick(NOW + dt.timedelta(hours=10))
    check(f.ask()['id'] == aid and not f.calls, 'S2: no automatic retry')


def S3_fresh_indoor(f):
    storage.save_house_place(dict(id='hall', name='Hall', sources=[dict(entity_id='binary_sensor.motion', kind='motion')], signs=[]))
    f.state('binary_sensor.motion', 'off', NOW - dt.timedelta(hours=1))
    f.check(mode='always', always_by='p1', for_minutes=0)
    with patch.object(ha_api, 'get_state_fresh', lambda eid: None if eid == 'binary_sensor.motion' else f.rows.get(eid)):
        watch.tick(NOW)
    check(not f.calls and f.ask()['state'] == 'open', 'S3: lost fresh indoor evidence asks')
    check(storage.get_house_check('garage')['mode'] == 'always', 'S3: mode preserved')


def minor_bad_place(f):
    storage.save_house_place(dict(id='bad', name='Bad', sources=[{}], signs=[]))
    with patch.object(watch.log, 'exception') as logged:
        f.check(mode='always', always_by='p1', for_minutes=0)
        watch.tick(NOW)
        watch.tick(NOW)
    check(f.ask()['state'] == 'open' and not f.calls, 'minor: unjudgeable place asks')
    check(logged.call_count == 1, 'minor: malformed place logged once')


def minor_down_departure(f):
    for m in f.members:
        storage.save_house_presence(dict(id=m['id'], entity_id=m['ha_person_entity'], state='home', left_ts=None))
    f.state('person.one', 'Work', NOW - dt.timedelta(minutes=30))
    f.state('person.two', 'away', NOW - dt.timedelta(minutes=60))
    storage.save_house_place(dict(id='hall', name='Hall', sources=[dict(entity_id='binary_sensor.motion', kind='motion')], signs=[]))
    f.state('binary_sensor.motion', 'off', NOW - dt.timedelta(minutes=20))
    c = f.check()
    watch.world(NOW)
    check(watch._departure(f.rows) is None and watch._motion(c, f.rows, NOW) == 'Hall', 'minor: down departure remains unknown')


def minor_off_on(f):
    f.check(for_minutes=0)
    watch.tick(NOW)
    old = f.ask()['id']
    with patch.object(watch, 'reload'):
        watch.set_mode('garage', 'off', f.who)
        watch.set_mode('garage', 'always', f.who)
    watch.tick(NOW)
    check(f.ask()['id'] != old and f.ask()['state'] == 'open' and not f.calls, 'minor: Off/Always releases into question')


def minor_submit_failure(f):
    f.check(for_minutes=0)
    watch.tick(NOW)
    class Broken:
        def submit(self, *a):
            raise RuntimeError('cannot start thread')
    f.sent.clear()
    with patch.object(watch, '_submit', REAL_SUBMIT), patch.object(watch, '_executor', Broken()):
        watch.answer(f.ask()['id'], 'do', f.who, NOW)
    check(not watch._device_queues and len(f.sent) == 2 and f.ask().get('result'), 'minor: submission failure releases key and reports')


def missing_boundary_mode(f):
    f.check(mode='always', always_by='p1', for_minutes=0)
    def fresh(eid):
        if eid == 'cover.garage':
            storage.update_house_check('garage', {'mode': 'off'})
        return f.rows.get(eid)
    with patch.object(ha_api, 'get_state_fresh', fresh):
        watch.tick(NOW)
    check(not f.calls and f.ask()['state'] == 'ended', 'boundary: Off during fresh reads prevents call')


def missing_act_stuck(f):
    f.check(mode='always', always_by='p1', for_minutes=0)
    with patch.object(watch, '_submit') as submit:
        watch.tick(NOW)
    f.state('cover.garage', 'closing', dt.datetime.now() - dt.timedelta(minutes=3))
    watch._act(*submit.call_args.args)
    check(not f.calls and f.ask()['state'] == 'open' and 'stuck' in f.ask()['text'], '_act: stuck device asks')


def missing_act_rulebook(f):
    f.check(mode='always', always_by='p1', for_minutes=0)
    with patch.object(watch, '_submit') as submit:
        watch.tick(NOW)
    with patch.object(control_rules, 'check', return_value=control_rules.Decision(False, None, (), 'Home Assistant could not answer that request.')):
        watch._act(*submit.call_args.args)
    check(not f.calls and f.ask()['state'] == 'open' and storage.get_house_check('garage')['mode'] == 'always', '_act: transient rulebook fault keeps Always')


def missing_make_ask_guards(f):
    for change in ('authority', 'block'):
        c = f.check(mode='always', always_by='p1', for_minutes=0)
        w = watch.world(NOW)
        if change == 'authority':
            storage.update_house_check('garage', {'always_by': 'p2'})
        else:
            storage.save_house_device(dict(id='cover.garage', action=c['action'], attempt_ts=0, blocked=True))
        ask = watch._make_ask(c, NOW, f.rows, w, NOW.timestamp(), auto=True)
        check(ask is None, '_make_ask: rechecks ' + change)


def missing_queue_exception(f):
    for cid in ('one', 'two'):
        f.check(id=cid, for_minutes=0)
    watch.tick(NOW)
    asks = storage.get_house_asks()
    entered, release, second = threading.Event(), threading.Event(), threading.Event()
    def act(aid, who):
        if aid == asks[0]['id']:
            entered.set()
            check(release.wait(3), 'release exception worker')
            raise RuntimeError('worker fault')
        second.set()
    with patch.object(watch, '_submit', REAL_SUBMIT), patch.object(watch, '_act', act), patch.object(watch.log, 'exception'):
        watch.answer(asks[0]['id'], 'do', f.who, NOW)
        check(entered.wait(3), 'first worker starts')
        watch.answer(asks[1]['id'], 'do', f.who, NOW)
        release.set()
        check(second.wait(3), 'worker exception does not strand queued action')
        with watch._executor_lock:
            executor = watch._executor
        executor.shutdown(wait=True)
    check(not watch._device_queues, 'queue key removed after worker exception')


def missing_submit_shutdown(f):
    f.check(for_minutes=0)
    watch.tick(NOW)
    watch._halt.set()
    with patch.object(watch, '_submit', REAL_SUBMIT):
        watch.answer(f.ask()['id'], 'do', f.who, NOW)
    check(f.ask()['state'] == 'answered' and not f.ask().get('result') and not watch._device_queues, 'shutdown submit preserves claim for restart')


def missing_end_under_lock(f):
    f.check(for_minutes=0)
    watch.tick(NOW)
    end = watch._end_asks
    def guarded(*a):
        check(storage.db_lock._is_owned(), '13: asks ended under lock')
        return end(*a)
    with patch.object(watch, '_end_asks', guarded), patch.object(watch, 'reload'):
        watch.set_mode('garage', 'off', f.who)


def M3_attempted_restart(f):
    f.finish = 'open'
    f.check(mode='always', always_by='p1', for_minutes=0)
    entered = threading.Event()
    def call(*a):
        entered.set()
        f.call(*a)
        watch._halt.set()
    with patch.object(watch, '_submit', REAL_SUBMIT), patch.object(ha_api, 'call_service', call):
        watch.tick(NOW)
        check(entered.wait(3), 'attempted service')
        watch.stop()
    check(f.ask()['state'] == 'answered' and not f.ask().get('result'), 'M3: interrupted call left for restart')
    f.sent.clear()
    with patch.object(ha_api, 'mode', return_value='unconfigured'):
        watch.start()
    check(not any(d.get('in_progress') for d in storage.get_house_devices()), 'restart has no in-progress device')
    check(len(f.sent) == 2 and watch._blocked(storage.get_house_check('garage')), 'M3: attempted restart notices and device block')
    watch._halt.clear()
    watch.tick(NOW)
    check(f.ask()['state'] == 'open' and len(f.calls) == 1, 'M3: attempted restart asks and never retries')


def M2_restart_off_and_access(f):
    f.check(mode='off', for_minutes=0)
    aid = storage.save_house_ask(dict(check_id='garage', state='answered', text='Close?', recipients=['p1', 'p2'], auto=True))
    f.members[1]['status'] = 'disabled'
    with patch.object(ha_api, 'mode', return_value='unconfigured'):
        watch.start()
    check([m for m, view in f.sent] == ['p1'] and storage.get_house_ask(aid)['state'] == 'failed', 'M2: restart result survives Off, excludes lost access')


def S3_already_unreadable(f):
    storage.save_house_place(dict(id='hall', name='Hall', sources=[dict(entity_id='binary_sensor.motion', kind='motion')], signs=[]))
    f.state('binary_sensor.motion', 'unavailable', NOW - dt.timedelta(days=1))
    f.check(mode='always', always_by='p1', for_minutes=0)
    watch.tick(NOW)
    check(len(f.calls) == 1, 'S3: already dead indoor source does not disable Always')


def S2_refused_quiet(f):
    f.check(mode='always', always_by='p1', for_minutes=0)
    with patch.object(ha_api, 'has_service', return_value=False):
        watch.tick(NOW)
    check(f.ask()['result_status'] == 'refused', 'S2: unsupported service refused')
    f.settings['house_watch_quiet_start'] = '00:00'
    f.settings['house_watch_quiet_end'] = '23:59'
    storage.update_house_check('garage', {'importance': 'important'})
    watch.tick(NOW + dt.timedelta(minutes=1))
    aid = f.ask()['id']
    check(f.ask()['state'] == 'silent' and not f.calls, 'S2: normal quiet rules hold follow-up')
    f.settings['house_watch_quiet_start'] = f.settings['house_watch_quiet_end'] = '00:00'
    watch.tick(NOW + dt.timedelta(minutes=2))
    check(f.ask()['id'] == aid and f.ask()['state'] == 'open' and not f.calls, 'S2: one normal question after refusal')


def M3_released_situation_ends(f):
    f.check(mode='always', always_by='p1', for_minutes=0, question_only=True, episode=None)
    f.state('cover.garage', 'closed')
    watch.tick(NOW)
    f.state('cover.garage', 'open')
    watch.tick(NOW + dt.timedelta(minutes=1))
    check(len(f.calls) == 1, 'M3: question-only release ends when the situation ends')


def M3_release_during_pass(f):
    c = f.check(mode='always', always_by='p1', for_minutes=0)
    world = watch.world(NOW)
    storage.update_house_check('garage', {'question_only': True})
    check(watch._make_ask(c, NOW, f.rows, world, NOW.timestamp(), auto=True) is None, 'M3: stale pass cannot automate released episode')
    aid = storage.save_house_ask(dict(check_id='garage', state='answered', auto=True, text='Close?', recipients=['p1', 'p2'], result=None))
    watch._act(aid, f.who)
    check(not f.calls and storage.get_house_ask(aid)['state'] == 'open', 'M3: claimed action respects episode release')


def R4_shared_device(f):
    for finish in ('closed', 'open'):
        f.finish = finish
        f.calls.clear()
        f.sent.clear()
        storage.house_checks_table.truncate()
        storage.house_asks_table.truncate()
        storage.db.table('house_devices').truncate()
        f.state('cover.garage', 'open')
        for cid in ('one', 'two'):
            f.check(id=cid, mode='always', always_by='p1', for_minutes=0)
        entered, release = threading.Event(), threading.Event()
        def call(*args):
            entered.set()
            check(release.wait(5), 'release running call')
            return f.call(*args)
        with patch.object(watch, '_submit', REAL_SUBMIT), patch.object(ha_api, 'call_service', call):
            try:
                watch.tick(NOW)
                check(entered.wait(5), 'call entered')
                check(len(storage.get_house_asks()) == 1, 'busy peer neither asks nor acts')
                check(not watch._blocked(storage.get_house_check('one')), 'running is not failed')
                check(all(watch.LAST_TRY not in watch.ask_view(a)['text'] for a in storage.get_house_asks()), 'no failure text during call')
                watch.tick(NOW)
                check(len(storage.get_house_asks()) == 1, 'busy peer stays deferred')
            finally:
                release.set()
                with watch._executor_lock:
                    executor = watch._executor
                executor.shutdown(wait=True)
        check(watch._force.is_set() and watch._wake.is_set(), 'completion requests prompt pass')
        watch.tick(NOW)
        check(len(f.calls) == 1, 'one automatic call')
        opens = [a for a in storage.get_house_asks() if a['state'] == 'open']
        check(len(opens) == (0 if finish == 'closed' else 1), 'peer ends or asks after completion')
        if opens:
            check(watch.LAST_TRY in watch.ask_view(opens[0])['text'], 'failure explains last try')
        check(not any(d.get('in_progress') for d in storage.get_house_devices()), 'worker leaves no progress')
        watch._executor = None


def R4_open_card_and_unrelated(f):
    f.check(id='card', for_minutes=0)
    watch.tick(NOW)
    card = f.ask()
    f.check(id='auto', mode='always', always_by='p1', for_minutes=0)
    entered, release = threading.Event(), threading.Event()
    def call(*args):
        entered.set()
        check(release.wait(5), 'release card call')
        return f.call(*args)
    with patch.object(watch, '_submit', REAL_SUBMIT), patch.object(ha_api, 'call_service', call):
        try:
            watch.tick(NOW)
            check(entered.wait(5), 'card call entered')
            check(watch.LAST_TRY not in watch.ask_view(card)['text'], 'open card has no false failure')
            f.check(id='ask_peer', for_minutes=0)
            f.check(id='tell', action=None, for_minutes=0)
            f.state('switch.other', 'on')
            f.check(id='other', action=dict(entity_id='switch.other', service='switch.turn_off', data={}), for_minutes=0)
            watch.tick(NOW)
            ids = {a['check_id'] for a in storage.get_house_asks()}
            check('ask_peer' not in ids and {'tell', 'other'} <= ids, 'only same-device action checks deferred')
        finally:
            release.set()
            with watch._executor_lock:
                executor = watch._executor
            executor.shutdown(wait=True)


def R4_no_call_endings(f):
    for ending in ('refused', 'over', 'fallback', 'cancelled'):
        storage.house_asks_table.truncate()
        f.check(mode='always', always_by='p1', for_minutes=0, episode=None)
        f.state('cover.garage', 'open')
        entered, release = threading.Event(), threading.Event()
        def discovery(*args):
            entered.set()
            check(release.wait(5), 'release discovery')
            return ending != 'refused'
        with patch.object(watch, '_submit', REAL_SUBMIT), patch.object(ha_api, 'has_service', discovery):
            try:
                watch.tick(NOW)
                check(entered.wait(5), 'discovery entered')
                if ending == 'over':
                    f.state('cover.garage', 'closed')
                elif ending == 'fallback':
                    f.allowed = False
                elif ending == 'cancelled':
                    storage.update_house_check('garage', {'mode': 'off'})
            finally:
                release.set()
                with watch._executor_lock:
                    executor = watch._executor
                executor.shutdown(wait=True)
        check(not f.calls and not watch._device_queues, 'no-call ending drains queue: ' + ending)
        check(not any(d.get('in_progress') for d in storage.get_house_devices()), 'no-call ending clears progress: ' + ending)
        watch._executor = None
        f.allowed = True



def R5_tick_worker(now):
    with patch.object(watch, '_submit', REAL_SUBMIT):
        watch.tick(now)
        with watch._executor_lock:
            executor = watch._executor
        if executor:
            executor.shutdown(wait=True)
            watch._executor = None


def R5_1_reselect_always(f):
    for selected in ('one', 'third'):
        storage.house_checks_table.truncate()
        storage.house_asks_table.truncate()
        storage.db.table('house_devices').truncate()
        f.calls.clear()
        f.finish = 'open'
        for cid in ('one', 'two'):
            f.check(id=cid, mode='always', always_by='p1', for_minutes=0)
        if selected == 'third':
            f.check(id='third', for_minutes=0)
        R5_tick_worker(NOW)
        R5_tick_worker(NOW)
        check(storage.get_house_check('two').get('question_only'), 'R5.1: deferred peer stored question-only')
        with patch.object(watch, 'reload'):
            watch.set_mode(selected, 'always', f.who)
        R5_tick_worker(NOW)
        check(len(f.calls) == 1, 'R5.1: reselect Always cannot automate peer: ' + selected)


def R5_2_recovery_audience(f):
    for state, recipients in (('silent', ['p1', 'p2']), ('open', ['p1'])):
        storage.house_checks_table.truncate()
        storage.house_asks_table.truncate()
        storage.db.table('house_devices').truncate()
        f.check(id='untested', for_minutes=0, replay={})
        R5_tick_worker(NOW)
        old = f.ask()
        storage.update_house_ask(old['id'], dict(state=state, recipients=recipients))
        f.check(id='automatic', mode='always', always_by='p1', for_minutes=0)
        f.finish = 'open'
        R5_tick_worker(NOW)
        R5_tick_worker(NOW + dt.timedelta(hours=6))
        opens = [a for a in storage.get_house_asks() if a['state'] == 'open' and set(a['recipients']) >= {'p1', 'p2'}]
        check(any(a['check_id'] == 'automatic' for a in opens), 'R5.2: recovery reaches everyone despite ' + state)


def R5_3_refresh_cache(f):
    for mode in ('ask', 'always'):
        storage.house_checks_table.truncate()
        storage.house_asks_table.truncate()
        storage.db.table('house_devices').truncate()
        f.state('cover.garage', 'open')
        cached = list(f.rows.values())
        f.sent.clear()
        f.check(id='first', mode='always', always_by='p1', for_minutes=0)
        f.check(id='second', mode=mode, always_by='p1', for_minutes=0)
        def states(ttl=60):
            nonlocal cached
            if ttl == 0:
                check(not watch._pass_lock._is_owned(), 'R5.3: refresh outside pass lock')
                check(not storage.db_lock._is_owned(), 'R5.3: refresh outside database lock')
                check(watch._executor_lock.acquire(False), 'R5.3: refresh outside executor lock')
                watch._executor_lock.release()
                cached = list(f.rows.values())
            return cached
        with patch.object(watch, '_submit', REAL_SUBMIT), patch.object(ha_api, 'get_states', states):
            watch.tick(NOW)
            with watch._executor_lock:
                executor = watch._executor
            executor.shutdown(wait=True)
            watch._executor = None
            watch.tick(NOW)
            watch.tick(NOW)
        check(len(f.sent) == 2 and all(v['result'] for _, v in f.sent), 'R5.3: only confirmation, no stale question: ' + mode)
        check(len(storage.get_house_asks()) == 1, 'R5.3: no stale peer ask: ' + mode)


def R5_4_cleanup_fault(f):
    c = f.check(for_minutes=0)
    watch.tick(NOW)
    aid = f.ask()['id']
    def act(*args):
        storage.save_house_device(dict(id='cover.garage', action=c['action'], blocked=False, in_progress=True, ask_id=aid, attempt_ts=0))
    read = storage.get_house_device
    raised = []
    def faulty(eid):
        if not raised and read(eid) and read(eid).get('in_progress'):
            raised.append(True)
            raise RuntimeError('cleanup read failed')
        return read(eid)
    with patch.object(watch, '_submit', REAL_SUBMIT), patch.object(watch, '_act', act), patch.object(storage, 'get_house_device', faulty), patch.object(watch.log, 'exception') as logged:
        watch.answer(aid, 'do', f.who, NOW)
        with watch._executor_lock:
            executor = watch._executor
        executor.shutdown(wait=True)
        check(logged.called, 'R5.4: cleanup fault logged')
    check(not watch._device_queues, 'R5.4: cleanup fault releases queue')
    check(watch._blocked(c), 'R5.4: orphan in-progress row blocks automatic retry')


def R5_last_try(f):
    c = f.check(for_minutes=0, auto_blocked=True)
    watch.tick(NOW)
    ask = f.ask()
    bare = {**ask, 'text': 'Close the door?'}
    check(watch.LAST_TRY in watch.ask_view(bare)['text'], 'R5.minor: add last try to open bare text')
    for state in ('answered', 'failed', 'ended', 'silent'):
        check(watch.LAST_TRY not in watch.ask_view({**bare, 'state': state})['text'], 'R5.minor: never add last try to bare ' + state)
        view = watch.ask_view({**ask, 'state': state})
        check(watch.LAST_TRY not in view['text'], 'R5.minor: last try only on open questions: ' + state)


def R5_bad_place_words(f):
    c = f.check(for_minutes=0)
    storage.save_house_place(dict(id='bad', name='Bad', sources=[{}], signs=[]))
    with patch.object(watch.log, 'exception'):
        row = watch._make_ask(c, NOW, f.rows, watch.world(NOW), NOW.timestamp())
    check('could not be checked.' in row['text'] and 'detected motion' not in row['text'], 'R5.minor: unjudgeable is not motion')


def R5_false_before_lost(f):
    storage.save_house_place(dict(id='hall', name='Hall', sources=[dict(entity_id='binary_sensor.motion', kind='motion')], signs=[]))
    f.state('binary_sensor.motion', 'off', NOW - dt.timedelta(hours=1))
    f.check(mode='always', always_by='p1', for_minutes=0)
    def fresh(eid):
        if eid == 'binary_sensor.motion':
            return None
        if eid == 'person.one':
            return {**f.rows[eid], 'state': 'home'}
        return f.rows.get(eid)
    with patch.object(ha_api, 'get_state_fresh', fresh):
        watch.tick(NOW)
    check(not f.calls and f.ask().get('result_status') == 'already over', 'R5.minor: ended situation wins over lost indoor source')


def R5_feature_off_on(f):
    for mode in ('ask', 'always'):
        for method in ('tick', 'reload'):
            storage.house_checks_table.truncate()
            storage.house_asks_table.truncate()
            f.check(mode=mode, always_by='p1', for_minutes=0, question_only=True)
            watch.tick(NOW)
            old = f.ask()['id']
            f.settings['house_watch_enabled'] = False
            with patch.object(ha_api, 'mode', return_value='unconfigured'):
                getattr(watch, method)()
            f.settings['house_watch_enabled'] = True
            watch._halt.clear()
            watch.tick(NOW)
            check(f.ask()['id'] != old and f.ask()['state'] == 'open' and not f.calls, 'R5.minor: feature toggle releases episode into question: ' + mode + '/' + method)


def R5_crash_row(f):
    c = f.check(mode='always', always_by='p1', for_minutes=0)
    storage.save_house_device(dict(id='cover.garage', action=c['action'], blocked=False, in_progress=True, attempt_ts=0))
    with patch.object(ha_api, 'mode', return_value='unconfigured'):
        watch.start()
    check(not storage.get_house_device('cover.garage')['in_progress'] and watch._blocked(c), 'R5.gap: start recovers row stored before startup')
    watch.tick(NOW)
    check(not f.calls and f.ask()['state'] == 'open', 'R5.gap: crashed attempt asks, never retries')


def R5_busy_duration(f):
    f.check(for_minutes=5)
    watch._first = False
    watch.tick(NOW)
    with watch._executor_lock:
        watch._device_queues['cover.garage'] = deque()
    try:
        f.state('person.one', 'home')
        watch.tick(NOW + dt.timedelta(minutes=3))
        check(watch._began.get('garage') == NOW.timestamp(), 'R5.gap: busy keeps duration despite changed evidence')
    finally:
        with watch._executor_lock:
            watch._device_queues.clear()
    f.state('person.one', 'away')
    watch.tick(NOW + dt.timedelta(minutes=5))
    check(f.ask()['state'] == 'open', 'R5.gap: kept duration becomes due')


def R5_worker_cleanup(f):
    c = f.check(for_minutes=0)
    watch.tick(NOW)
    aid = f.ask()['id']
    def act(*args):
        storage.save_house_device(dict(id='cover.garage', action=c['action'], blocked=False, in_progress=True, ask_id=aid, attempt_ts=0))
    with patch.object(watch, '_submit', REAL_SUBMIT), patch.object(watch, '_act', act):
        watch.answer(aid, 'do', f.who, NOW)
        with watch._executor_lock:
            executor = watch._executor
        executor.shutdown(wait=True)
    check(not storage.get_house_device('cover.garage')['in_progress'] and watch._blocked(c), 'R5.gap: worker itself clears progress before stop/start')



def R6_1_later_neighbours(f):
    f.finish = 'open'
    f.check(id='one', mode='always', always_by='p1', for_minutes=0)
    f.check(id='delay', mode='always', always_by='p1', for_minutes=30)
    f.check(id='night', mode='always', always_by='p1', for_minutes=0,
            conditions=[dict(type='state', entity_id='cover.garage', states=['open']),
                        dict(type='nobody_home'), dict(type='between', start='22:00', end='06:00')])
    watch._first = False
    R5_tick_worker(NOW)
    for cid, when in [('one', NOW), ('delay', NOW + dt.timedelta(minutes=31)),
                      ('night', NOW.replace(hour=22, minute=1))]:
        with patch.object(watch, 'reload'):
            result = watch.set_mode(cid, 'always', f.who)
        check(result.get('waiting') is True and result['mode'] == 'always', 'R6.1: Always is stored but waiting: ' + cid)
        R5_tick_worker(when)
        check(len(f.calls) == 1, 'R6.1: never retry unclosed door: ' + cid)
    f.state('cover.garage', 'closed')
    R5_tick_worker(NOW.replace(hour=23))
    check(not watch._blocked(storage.get_house_check('one')), 'R6.1: observed wanted state releases block')
    f.state('cover.garage', 'open')
    R5_tick_worker(NOW.replace(hour=23, minute=1))
    check(len(f.calls) == 2, 'R6.1: new situation acts once after manual recovery')


def R6_1_moving_neighbour(f):
    f.finish = 'open'
    f.check(id='first', mode='always', always_by='p1', for_minutes=0)
    R5_tick_worker(NOW)
    f.state('cover.garage', 'closing', NOW)
    f.check(id='moving', mode='always', always_by='p1', for_minutes=0)
    R5_tick_worker(NOW)
    check(not storage.get_house_check('moving').get('question_only'), 'R6.1: peer returned during movement')
    with patch.object(watch, 'reload'):
        watch.set_mode('first', 'always', f.who)
    f.state('cover.garage', 'open')
    R5_tick_worker(NOW + dt.timedelta(minutes=3))
    check(len(f.calls) == 1, 'R6.1: moving peer cannot retry')


def R6_2_disable_in_flight(f):
    f.finish = 'open'
    f.check(mode='always', always_by='p1', for_minutes=0)
    entered, release = threading.Event(), threading.Event()
    def call(*args):
        entered.set()
        check(release.wait(5), 'R6.2: release held call')
        return f.call(*args)
    with patch.object(watch, '_submit', REAL_SUBMIT), patch.object(ha_api, 'call_service', call):
        watch.tick(NOW)
        check(entered.wait(5), 'R6.2: call entered')
        f.settings['house_watch_enabled'] = False
        # Reload sets halt before waiting for the worker; release only then.
        stopped = threading.Event()
        def disable():
            try:
                watch.reload()
            finally:
                stopped.set()
        thread = threading.Thread(target=disable)
        thread.start()
        check(watch._halt.wait(5), 'R6.2: shutdown requested')
        release.set()
        check(stopped.wait(5), 'R6.2: reload completed')
        thread.join()
    check(len(f.sent) == 2 and all(v['result'] == 'Watching was turned off before this was confirmed. Please check The garage door.' for _, v in f.sent), 'R6.2: immediate result to both recipients')
    with patch.object(ha_api, 'mode', return_value='unconfigured'):
        watch.start()
    check(len(f.sent) == 2, 'R6.2: restart never repeats notice')


def R6_3_lost_result(f):
    for auto in (True, False):
        storage.house_checks_table.truncate()
        storage.house_asks_table.truncate()
        storage.db.table('house_devices').truncate()
        f.calls.clear()
        f.sent.clear()
        f.finish = 'open'
        f.check(mode='always' if auto else 'ask', always_by='p1', for_minutes=0)
        update = storage.update_house_ask
        errors = []
        def fail_result(aid, fields):
            if 'result_status' in fields and len(errors) < 2:
                errors.append(True)
                raise RuntimeError('result storage temporarily unavailable')
            return update(aid, fields)
        with patch.object(storage, 'update_house_ask', fail_result), patch.object(watch.log, 'exception'):
            if auto:
                R5_tick_worker(NOW)
            else:
                watch.tick(NOW)
                with patch.object(watch, '_submit', REAL_SUBMIT):
                    watch.answer(f.ask()['id'], 'do', f.who, NOW)
                    watch._executor.shutdown(wait=True)
                    watch._executor = None
        check(len(errors) == 2 and f.ask()['state'] == 'answered' and not f.ask().get('result'), 'R6.3: two result writes failed')
        f.sent.clear()
        for minutes in (1, 2, 540):
            R5_tick_worker(NOW + dt.timedelta(minutes=minutes))
        opens = [a for a in storage.get_house_asks() if a['state'] == 'open']
        check(len(opens) == 1 and len(f.sent) == 2 and len(f.calls) == 1, 'R6.3: one recovery question, no retry: ' + str(auto))


def R6_minor_orphan(f):
    c = f.check(mode='always', always_by='p1', for_minutes=0)
    storage.save_house_device(dict(id='cover.garage', action=c['action'], blocked=False, in_progress=True, attempt_ts=0))
    watch.tick(NOW)
    check(not storage.get_house_device('cover.garage')['in_progress'] and watch._blocked(c), 'R6.minor: full pass fails orphan row')
    f.state('cover.garage', 'closed')
    watch.tick(NOW)
    f.state('cover.garage', 'open')
    R5_tick_worker(NOW)
    check(len(f.calls) == 1, 'R6.minor: recovered orphan permits new situation')


def R6_minor_worker_orphan(f):
    c = f.check(mode='always', always_by='p1', for_minutes=0)
    with patch.object(watch, '_submit') as submit:
        watch.tick(NOW)
    storage.save_house_device(dict(id='cover.garage', action=c['action'], blocked=False, in_progress=True, attempt_ts=0))
    with patch.object(watch, '_submit', REAL_SUBMIT):
        REAL_SUBMIT(*submit.call_args.args)
        watch._executor.shutdown(wait=True)
    check(not f.calls and f.ask()['state'] == 'open', 'R6.minor: worker treats preclaim progress as leftover')


def R6_minor_waiting_tap(f):
    f.check(for_minutes=0)
    watch.tick(NOW)
    aid = f.ask()['id']
    f.sent.clear()
    with patch.object(watch, '_submit') as submit:
        watch.answer(aid, 'do', f.who, NOW)
    f.settings['house_watch_enabled'] = False
    watch._act(*submit.call_args.args)
    check(len(f.sent) == 2 and all('not done' in v['result'] for _, v in f.sent) and not f.calls, 'R6.minor: waiting tap not done notice')
    check(storage.get_house_check('garage')['episode'] is None and storage.get_house_check('garage')['question_only'], 'R6.minor: stopped tap releases episode as question-only')


def R6_2_unattempted(f):
    f.check(for_minutes=0)
    watch.tick(NOW)
    with patch.object(watch, '_submit'):
        watch.answer(f.ask()['id'], 'do', f.who, NOW)
    f.sent.clear()
    f.settings['house_watch_enabled'] = False
    watch.reload()
    check(len(f.sent) == 2 and all('not done' in v['result'] for _, v in f.sent), 'R6.2: unattempted ask says not done')
    with patch.object(ha_api, 'mode', return_value='unconfigured'):
        watch.start()
    check(len(f.sent) == 2, 'R6.2: unattempted notice once')


def R6_minor_no_rewrite(f):
    f.check(for_minutes=0, auto_blocked=True)
    watch.tick(NOW)
    update = storage.update_house_check
    with patch.object(storage, 'update_house_check', wraps=update) as writes:
        watch.tick(NOW + dt.timedelta(minutes=1))
    check(not any(args[1].get('question_only') for args, _ in writes.call_args_list), 'R6.minor: do not rewrite question-only')

def R6_rule_never_retry_unclosed_door(f):
    f.finish = 'open'
    f.check(id='one', mode='always', always_by='p1', for_minutes=0)
    f.check(id='delay', mode='always', always_by='p1', for_minutes=30)
    f.check(id='night', mode='always', always_by='p1', for_minutes=0,
            conditions=[dict(type='state', entity_id='cover.garage', states=['open']),
                        dict(type='nobody_home'), dict(type='between', start='22:00', end='06:00')])
    watch._first = False
    R5_tick_worker(NOW)
    for cid, when in [('one', NOW), ('delay', NOW + dt.timedelta(minutes=31)),
                      ('night', NOW.replace(hour=22, minute=1))]:
        with patch.object(watch, 'reload'):
            result = watch.set_mode(cid, 'always', f.who)
        R5_tick_worker(when)
        check(len(f.calls) == 1, 'R6.1: never retry unclosed door: ' + cid)


def R7_S1_stale_worker(f):
    f.check(for_minutes=0)
    with patch.object(watch, '_submit'):
        watch.tick(NOW)
        watch.answer(f.ask()['id'], 'do', f.who, NOW)
    action = dict(entity_id='cover.other', service='cover.close_cover', data={})
    f.state('cover.other', 'closed')
    injected = []
    def fresh(eid):
        # Another worker fails after this worker took its all-device snapshot.
        if not injected:
            injected.append(True)
            storage.save_house_device(dict(id='cover.other', action=action, blocked=True, attempt_ts=0))
        return f.rows.get(eid)
    with patch.object(ha_api, 'get_state_fresh', fresh):
        watch._act(f.ask()['id'], f.who)
    check(storage.get_house_device('cover.other')['blocked'], 'R7 S1: stale peer reading cannot clear block')


def R7_S2_first_action(f):
    f.finish = None
    f.state('climate.room', 'heat')
    first = dict(entity_id='climate.room', service='climate.set_temperature', data={'temperature': 18})
    second = dict(entity_id='climate.room', service='climate.set_temperature', data={'temperature': 20})
    c = f.check(for_minutes=0, action=second)
    watch.tick(NOW)
    storage.save_house_device(dict(id='climate.room', action=first, blocked=True, attempt_ts=0))
    def call(domain, service, data):
        f.calls.append((domain, service, data))
        f.rows['climate.room']['attributes']['temperature'] = 20
    with patch.object(ha_api, 'call_service', call):
        watch.answer(f.ask()['id'], 'do', f.who)
    device = storage.get_house_device('climate.room')
    check(device['action'] == first and device['blocked'], 'R7 S2: confirmed different tap preserves first failed action')


def R7_minor1_orphan_tap(f):
    c = f.check(for_minutes=0)
    with patch.object(watch, '_submit'):
        watch.tick(NOW)
        watch.answer(f.ask()['id'], 'do', f.who, NOW)
    storage.save_house_device(dict(id='cover.garage', action=c['action'], blocked=False,
                                  in_progress=True, attempt_ts=time.time()+1))
    with watch._executor_lock:
        watch._device_queues['cover.garage'] = deque()
    try:
        watch._act(f.ask()['id'], f.who)
    finally:
        with watch._executor_lock:
            watch._device_queues.pop('cover.garage', None)
    check(not f.calls and f.ask()['state'] == 'open', 'R7 minor1: older queued tap respects orphan')


def R7_minor2_notice_claim(f):
    f.check(for_minutes=0)
    watch.tick(NOW)
    storage.update_house_ask(f.ask()['id'], dict(state='answered', call_attempted=True))
    watch._recover_unfinished('Stopped')
    f.sent.clear()
    original = storage.get_house_asks
    stale = original()
    with patch.object(storage, 'get_house_asks', return_value=stale):
        watch._restart_notices()
        watch._restart_notices()
    check(len(f.sent) == 2, 'R7 minor2: stale pending scan cannot send twice')


def R7_minor3_lifecycle(f):
    f.settings['house_watch_enabled'] = False
    original = watch.stop
    def stop():
        check(watch._lifecycle._is_owned(), 'R7 minor3: reload owns lifecycle before stop')
        f.settings['house_watch_enabled'] = True
        original()
    with patch.object(watch, 'stop', stop), patch.object(watch, '_recover_unfinished') as recover:
        watch.reload()
    check(recover.call_args[0][0].startswith('Watching was turned off'), 'R7 minor3: reason chosen before stop')


def R7_minor4_all_notices(f):
    f.check(for_minutes=0, action=dict(entity_id='light.room', service='light.turn_off', data={}))
    watch.tick(NOW)
    storage.update_house_ask(f.ask()['id'], dict(state='answered', call_attempted=True))
    f.sent.clear()
    f.settings['house_watch_enabled'] = False
    watch.reload()
    check(len(f.sent) == 2 and all('before this was confirmed' in v['result'] for _, v in f.sent),
          'R7 minor4: lamp interruption tells both parents')


REAL_START = watch.start

def R8_shutdown_during_notices(f):
    watch.stop()
    with patch.object(watch, '_restart_notices', side_effect=watch.stop), patch.object(watch.ha_events, 'subscribe') as subscribe:
        REAL_START()
    check(not subscribe.called, '18 shutdown during notices prevents launch')


REGRESSIONS = [R8_shutdown_during_notices, R7_S1_stale_worker, R7_S2_first_action, R7_minor1_orphan_tap, R7_minor2_notice_claim, R7_minor3_lifecycle, R7_minor4_all_notices, R6_rule_never_retry_unclosed_door, R6_1_later_neighbours, R6_1_moving_neighbour, R6_2_disable_in_flight, R6_2_unattempted, R6_3_lost_result, R6_minor_orphan, R6_minor_worker_orphan, R6_minor_waiting_tap, R6_minor_no_rewrite, R5_1_reselect_always, R5_2_recovery_audience, R5_3_refresh_cache, R5_4_cleanup_fault, R5_last_try, R5_bad_place_words, R5_false_before_lost, R5_feature_off_on, R5_crash_row, R5_busy_duration, R5_worker_cleanup, R4_open_card_and_unrelated, R4_no_call_endings, R4_shared_device, M3_release_during_pass, S2_refused_quiet, M3_released_situation_ends, missing_boundary_mode, missing_act_stuck, missing_act_rulebook, missing_make_ask_guards, missing_queue_exception, missing_submit_shutdown, missing_end_under_lock, M3_attempted_restart, M2_restart_off_and_access, S3_already_unreadable, M1_device_latch, M1_queued_taps, M2_results, M3_restart, S1_duration, S1_short_movement, S2_non_done, S3_fresh_indoor, minor_bad_place, minor_down_departure, minor_off_on, minor_submit_failure]
if __name__ == '__main__':
    import sys
    failures = []
    for test in REGRESSIONS:
        try:
            run(test)
            print(test.__name__, 'OK')
        except Exception as error:
            failures.append(test.__name__)
            print(test.__name__, 'FAIL', repr(error))
    sys.exit(bool(failures))
