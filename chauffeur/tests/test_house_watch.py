"""Offline watcher scenarios; run as a plain script."""
from harness import check
from services import house_watch as watch
from services import storage, ha_api, control_rules
import datetime as dt
import threading
import queue
import time
import ast
from pathlib import Path
from unittest.mock import patch

NOW = dt.datetime(2027, 1, 4, 12)
REAL_SUBMIT = watch._submit
REAL_PERMISSION = control_rules.check


class Fake:
    def __init__(self):
        watch.stop()
        watch._halt.clear()
        watch._began.clear()
        watch._deadlines.clear()
        watch._next_due = float('inf')
        watch._observed.clear()
        if hasattr(watch, '_signs'):
            watch._signs.clear()
        if hasattr(watch, '_errors'):
            watch._errors.clear()
        storage.db.table('house_presence').truncate()
        storage.db.table('house_devices').truncate()
        watch._departure_seen.clear()
        watch._first = True
        watch._last_prune = None
        self.settings = {'house_watch_enabled': True, 'house_watch_started': True}
        self.members = [dict(id='p1', name='Morgan', role='parent', ha_person_entity='person.one'),
                        dict(id='p2', name='Robin', role='parent', ha_person_entity='person.two')]
        self.rows = {}
        for eid, state in [('cover.garage', 'open'), ('person.one', 'away'), ('person.two', 'away')]:
            self.state(eid, state, NOW - dt.timedelta(minutes=10))
        self.calls, self.sent = [], []
        self.unreachable = False
        self.allowed = True
        self.finish = 'closed'
        self.seconds = 0
        self.patches = [patch.object(storage, 'get_settings', lambda: self.settings),
            patch.object(storage, 'get_all_members', lambda: self.members),
            patch.object(storage, 'get_member', lambda mid: next((m for m in self.members if m['id'] == mid), None)),
            patch.object(ha_api, 'get_states', lambda ttl=60: list(self.rows.values())),
            patch.object(ha_api, 'get_state_fresh', lambda eid: self.rows.get(eid)),
            patch.object(ha_api, 'states_unreachable', lambda: self.unreachable),
            patch.object(ha_api, 'mode', lambda: 'external'),
            patch.object(ha_api, 'has_service', lambda *a: True),
            patch.object(ha_api, 'call_service', self.call),
            patch.object(control_rules, 'check', lambda who, *a, **k: control_rules.Decision(self.allowed and who.proven, None, ('garage',), 'Proof required.')),
            patch.object(watch, 'clock', lambda: self.seconds),
            patch.object(watch, 'wait', self.advance),
            patch.object(watch, '_submit', lambda aid, who: watch._act(aid, who))]
        for p in self.patches:
            p.start()
        for table in (storage.house_checks_table, storage.house_asks_table, storage.house_places_table):
            table.truncate()
        for m in self.members:
            storage.save_house_presence(dict(id=m['id'], entity_id=m['ha_person_entity'], state='away',
                                            left_ts=(NOW - dt.timedelta(minutes=10)).timestamp()))
        watch.configure(lambda member, view: self.sent.append((member['id'], view)))
        self.who = control_rules.Who('parent', 'p1', None, True)

    def advance(self, seconds):
        self.seconds += seconds

    def state(self, eid, state, at=NOW):
        self.rows[eid] = dict(entity_id=eid, state=state, last_changed=at.isoformat(),
                              attributes={'friendly_name': 'The garage door', 'device_class': 'garage'})

    def call(self, domain, service, data):
        self.calls.append((domain, service, data))
        if self.finish:
            self.state(data['entity_id'], self.finish)
        return []

    def check(self, **fields):
        c = dict(id='garage', question='Close the garage door?', title='Garage',
                 conditions=[dict(type='state', entity_id='cover.garage', states=['open']), dict(type='nobody_home')],
                 for_minutes=5, importance='urgent', mode='ask', source='person', question_only=False,
                 replay={'status': 'ready'}, action=dict(entity_id='cover.garage', service='cover.close_cover', data={}))
        c.update(fields)
        blocked = c.pop('auto_blocked', None)
        if blocked is not None:
            storage.save_house_device(dict(id=c['action']['entity_id'], action=c['action'], blocked=blocked, attempt_ts=0))
        storage.save_house_check(c)
        watch._reindex()
        return c

    def ask(self):
        return storage.get_house_asks()[-1]

    def close(self):
        watch.stop()
        watch.configure(None)
        for p in reversed(self.patches):
            p.stop()


def run(scenario):
    f = Fake()
    try:
        scenario(f)
    finally:
        f.close()


def scenario_garage(f):
    f.check()
    watch.tick(NOW)
    check(len(f.sent) == 2, 'both parents asked')
    check('Every phone I can see is out' in f.ask()['text'], 'honest presence words')
    check([b['answer'] for b in f.sent[0][1]['buttons']] == ['not_now', 'never'], 'unproven recipient has no action buttons')
    result = watch.answer(f.ask()['id'], 'do', f.who, NOW)
    check(len(f.calls) == 1 and 'confirmed closed' in result['result'], 'garage confirmed shut')
    check(result['answered_by'] == 'Morgan', 'answer names the winner')
    check(len(f.sent) == 4, 'garage result delivered to both')
    watch.answer(f.ask()['id'], 'do', control_rules.Who('parent', 'p2', None, True), NOW)
    check(len(f.calls) == 1, 'later answer cannot act again')


def scenario_race(f):
    f.check()
    watch.tick(NOW)
    barrier = threading.Barrier(3)
    aid = f.ask()['id']
    def answer(mid):
        barrier.wait()
        watch.answer(aid, 'do', control_rules.Who('parent', mid, None, True), NOW)
    threads = [threading.Thread(target=answer, args=(mid,)) for mid in ('p1', 'p2')]
    for t in threads:
        t.start()
    barrier.wait()
    for t in threads:
        t.join()
    check(len(f.calls) == 1, 'simultaneous answers act once')


def scenario_reverse(f):
    f.check()
    f.finish = 'open'
    watch.tick(NOW)
    watch.answer(f.ask()['id'], 'do', f.who, NOW)
    check(f.ask()['result_status'] == 'did not finish' and len(f.calls) == 1, 'reversal times out without retry')
    check(f.seconds == 60, 'cover has 60 second confirmation deadline')


def scenario_presence(f):
    f.check()
    f.state('person.two', 'unknown')
    watch.tick(NOW)
    check(not storage.get_house_asks(), 'one unknown phone prevents asking')
    f.state('person.two', 'away')
    watch.tick(NOW)
    watch.tick(NOW + dt.timedelta(minutes=5))
    check(f.ask()['state'] == 'open', 'known away phones start duration again')


def scenario_episodes(f):
    f.check()
    watch.tick(NOW)
    aid = f.ask()['id']
    watch.answer(aid, 'not_now', f.who, NOW)
    watch.tick(NOW + dt.timedelta(hours=1))
    check(len(storage.get_house_asks()) == 1, 'not now latches episode')
    watch._began.clear()
    watch._first = True
    watch.tick(NOW)
    check(len(storage.get_house_asks()) == 1, 'restart does not duplicate question')
    f.state('cover.garage', 'closed')
    watch.tick(NOW)
    f.state('cover.garage', 'open')
    watch.tick(NOW)
    watch.tick(NOW + dt.timedelta(minutes=5))
    check(len(storage.get_house_asks()) == 2, 'false then true permits another episode')
    watch.answer(f.ask()['id'], 'never', f.who, NOW)
    check(storage.get_house_check('garage')['retired'], 'never retains retired identity')


def scenario_end(f):
    f.check()
    watch.tick(NOW)
    f.state('cover.garage', 'closed')
    watch.tick(NOW)
    check(f.ask()['state'] == 'ended', 'self-ended situation closes ask')


def scenario_unreachable(f):
    f.check(for_minutes=5)
    watch._first = False
    watch.tick(NOW)
    f.unreachable = True
    watch.tick(NOW + dt.timedelta(minutes=8))
    check(not storage.get_house_asks() and not watch._began, 'loss clears running duration')
    f.unreachable = False
    watch.tick(NOW + dt.timedelta(minutes=9))
    check(not storage.get_house_asks(), 'recovery does not count outage')
    watch.tick(NOW + dt.timedelta(minutes=14))
    check(f.ask()['state'] == 'open', 'fresh duration after recovery')


def scenario_silent(f):
    f.check(importance='important', for_minutes=0)
    watch.tick(NOW.replace(hour=23))
    aid = f.ask()['id']
    check(f.ask()['state'] == 'silent' and not f.sent, 'quiet hours are silent')
    watch.tick(NOW.replace(day=5, hour=6))
    check(f.ask()['id'] == aid and f.ask()['state'] == 'open', 'quiet ending promotes same row')


def scenario_sensitivity(f):
    f.check(importance='minor', for_minutes=0)
    watch.tick(NOW)
    check(f.ask()['state'] == 'silent', 'minor silent at medium')
    f.settings['house_watch_sensitivity'] = 'high'
    watch.tick(NOW)
    check(f.ask()['state'] == 'open', 'raised sensitivity opens same episode')


def scenario_gates(f):
    f.check(replay={'status': 'untested'})
    watch.tick(NOW)
    check(f.ask()['state'] == 'silent', 'untested stays silent')
    storage.update_house_check('garage', {'switched_on': True})
    watch.tick(NOW)
    check(f.ask()['state'] == 'open', 'explicit switch permits untested')


def scenario_always(f):
    f.check(mode='always', always_by='p1', importance='minor')
    watch.tick(NOW.replace(hour=23))
    check(len(f.calls) == 1 and f.ask()['auto'], 'always ignores sensitivity and quiet')
    watch.tick(NOW)
    check(len(f.calls) == 1, 'automatic action once per episode')


def scenario_always_refused(f):
    f.check(mode='always', always_by='p1')
    f.allowed = False
    watch.tick(NOW)
    c = storage.get_house_check('garage')
    check(c['mode'] == 'ask' and c['always_by'] is None and not f.calls, 'lost permission resets always')
    check(f.ask()['state'] == 'open' and 'no longer permitted' in f.ask()['text'], 'fallback explains permission')


def scenario_motion(f):
    storage.save_house_place(dict(id='hall', name='Hall', outdoor=False, sources=[dict(entity_id='binary_sensor.motion', kind='motion')], signs=[]))
    f.check(mode='always', always_by='p1', importance='urgent')
    f.state('binary_sensor.motion', 'off', NOW - dt.timedelta(minutes=20))
    check(watch._motion(storage.get_house_check('garage'), f.rows) is None, 'motion before departure is ignored')
    f.state('binary_sensor.motion', 'on', NOW - dt.timedelta(minutes=5))
    watch.tick(NOW)
    check(not f.calls and f.ask()['state'] == 'open' and 'Hall' in f.ask()['text'], 'indoor motion asks instead')
    check(storage.get_house_check('garage')['mode'] == 'always', 'motion keeps always mode')
    f.state('binary_sensor.motion', 'off', NOW)
    watch.world(NOW)
    check('binary_sensor.motion' in storage.get_house_places()[0]['proven'], 'live on and off proves source')


def scenario_fresh(f):
    f.check()
    watch.tick(NOW)
    f.state('person.one', 'home')
    watch.answer(f.ask()['id'], 'do', f.who, NOW)
    check(not f.calls and f.ask()['result_status'] == 'already over', 'fresh presence cancels action')


def scenario_sender(f):
    f.check()
    watch.configure(lambda *a: (_ for _ in ()).throw(RuntimeError('fake delivery failure')))
    with patch.object(watch.log, 'exception') as logged:
        watch.tick(NOW)
    check(logged.call_count == 2, 'sender exceptions are logged for each recipient')
    check(f.ask()['state'] == 'open', 'sender exceptions do not stop pass')


def scenario_index(f):
    f.check()
    with patch.object(watch.checks, 'evaluate', side_effect=AssertionError('unwatched evaluation')):
        watch.tick(NOW, {'sensor.unwatched'})
    check(not storage.get_house_asks(), 'unwatched entity costs only index lookup')
    watch.tick(NOW)
    check(f.ask()['state'] == 'open', 'full pass catches dropped event')


def scenario_storage(f):
    f.check()
    rows = storage.get_house_checks()
    rows[0]['conditions'][0]['states'].append('closed')
    check(storage.get_house_check('garage')['conditions'][0]['states'] == ['open'], 'nested storage copies out')
    storage.save_house_ask(dict(id='old', state='silent', opened_ts=0))
    check(storage.prune_house_asks(1) == 1 and storage.get_house_check('garage'), 'prune asks but never checks')


def scenario_worker(f):
    f.check(for_minutes=0)
    f.state('cover.garage', 'closed')
    q = queue.Queue()
    opened, first = threading.Event(), threading.Event()
    real_tick = watch.tick
    def tick(*a, **kw):
        real_tick(*a, **kw)
        first.set()
    watch.configure(lambda *a: opened.set())
    wake = []
    def subscribe(**kwargs):
        wake.append(kwargs['wake'])
        return q
    with patch.object(watch, 'tick', tick), patch.object(watch.ha_events, 'subscribe', subscribe), patch.object(watch.ha_events, 'unsubscribe') as unsub:
        watch.start()
        check(first.wait(3), 'first pass finished before event')
        f.state('cover.garage', 'open')
        q.put({'entity_id': 'cover.garage', 'state': {'state': 'closed'}})
        wake[0]()
        check(opened.wait(3), 'real worker reads cache rather than fake event payload')
        watch.stop()
        check(watch._thread is None and unsub.call_count == 1, 'stop joins and unsubscribes')


def scenario_restart_action(f):
    f.check()
    watch.tick(NOW)
    aid = f.ask()['id']
    storage.update_house_ask(aid, {'state': 'answered', 'answer': 'do'})
    with patch.object(watch.ha_events, 'subscribe', lambda **kw: queue.Queue()), patch.object(watch.ha_events, 'unsubscribe'):
        watch.start()
        watch.stop()
    check(storage.get_house_ask(aid)['state'] == 'failed', 'restart marks unfinished claim failed')
    check(not f.calls, 'crashed claim never rerun')


def scenario_answer_refusals(f):
    f.check()
    watch.tick(NOW)
    aid = f.ask()['id']
    check('error' in watch.answer(aid, 'do', control_rules.Who('parent', 'stranger', None, True)), 'nonrecipient refused')
    check('error' in watch.answer(aid, 'always', control_rules.Who('parent', 'p1', None, False)), 'Always requires proof')
    f.allowed = False
    check('error' in watch.answer(aid, 'always', f.who), 'Always requires permission')
    check(f.ask()['state'] == 'open' and not f.calls, 'refusals leave ask open')
    f.allowed = True
    watch.answer(aid, 'always', f.who)
    check(storage.get_house_check('garage')['always_by'] == 'p1' and len(f.calls) == 1, 'Always records authority and acts now')


def scenario_forbidden_always(f):
    f.check(action=dict(entity_id='switch.pump', service='switch.turn_on', data={}),
            conditions=[dict(type='state', entity_id='switch.pump', states=['off'])], for_minutes=0)
    f.state('switch.pump', 'off')
    watch.tick(NOW)
    check('error' in watch.answer(f.ask()['id'], 'always', f.who), 'switch on never supports Always')
    check('always' not in [b['answer'] for b in watch.ask_view(f.ask())['buttons']], 'forbidden Always has no button')


def scenario_no_action(f):
    f.check(action=None)
    watch.tick(NOW)
    buttons = watch.ask_view(f.ask())['buttons']
    check([b['label'] for b in buttons] == ['OK', "Don't tell me again"], 'informational buttons')
    check('error' in watch.answer(f.ask()['id'], 'do', f.who), 'no action cannot act')


def scenario_author_gone(f):
    f.check(mode='always', always_by='gone')
    watch.tick(NOW)
    check(storage.get_house_check('garage')['mode'] == 'ask' and not f.calls, 'missing authority falls back to ask')


def scenario_author_disabled(f):
    f.check(mode='always', always_by='p1')
    f.members[0]['status'] = 'disabled'
    watch.tick(NOW)
    check(storage.get_house_check('garage')['mode'] == 'ask' and not f.calls, 'disabled authority falls back to ask')
    check(f.ask()['recipients'] == ['p2'], 'disabled parent never receives question')


def scenario_permission_changes_after_claim(f):
    f.check(mode='always', always_by='p1')
    with patch.object(watch, '_submit') as submit:
        watch.tick(NOW)
    aid, who = submit.call_args.args
    f.allowed = False
    watch._act(aid, who)
    check(not f.calls and f.ask()['state'] == 'open', 'fresh permission loss falls back to question')
    check(storage.get_house_check('garage')['mode'] == 'ask', 'permission loss clears automatic authority')


def scenario_unknown_fresh(f):
    f.check()
    watch.tick(NOW)
    f.state('person.one', 'unavailable')
    watch.answer(f.ask()['id'], 'do', f.who, NOW)
    check(not f.calls and f.ask()['result_status'] == 'not confirmed', 'fresh unknown cannot act')


def scenario_defaults(f):
    f.check()
    f.settings.clear()
    with patch.object(watch.ha_events, 'subscribe', side_effect=AssertionError('disabled subscription')):
        watch.start()
    watch.tick(NOW)
    check(not storage.get_house_asks() and not f.sent, 'defaults never speak or start a thread')


def scenario_people(f):
    f.members += [dict(id='guest', role='guest', ha_person_entity='person.guest'),
                  dict(id='helper', role='helper', ha_person_entity='person.helper'),
                  dict(id='system', role='parent', system=True, ha_person_entity='person.system'),
                  dict(id='kid', role='child', ha_person_entity='person.kid'),
                  dict(id='adult', role='adult', ha_person_entity='person.adult')]
    f.state('person.kid', 'home')
    w = watch.world(NOW)
    check(set(w.people) == {'p1', 'p2', 'kid', 'adult'} and w.people['adult'] == 'unknown', 'active household phones only, missing is unknown')
    check([m['id'] for m in watch._recipients()] == ['p1', 'p2'], 'parents by default')
    f.settings['house_watch_adults'] = True
    check([m['id'] for m in watch._recipients()] == ['p1', 'p2', 'adult'], 'adult opt in')


def scenario_nonstate_duration(f):
    f.check(conditions=[dict(type='above', entity_id='sensor.heat', value=20)], action=None)
    f.state('sensor.heat', '25', NOW - dt.timedelta(hours=3))
    watch.tick(NOW)
    check(not storage.get_house_asks(), 'numeric condition never backdates')
    watch.tick(NOW + dt.timedelta(minutes=5))
    check(f.ask()['state'] == 'open', 'numeric duration starts now')


def scenario_off_deadline(f):
    f.check()
    watch._first = False
    watch.tick(NOW)
    storage.update_house_check('garage', {'mode': 'off'})
    with patch.object(watch.checks, 'evaluate', side_effect=AssertionError('off evaluated')):
        watch.tick(NOW)
    check(not watch._deadlines, 'off clears deadlines rather than spinning worker')


def scenario_place_deadline(f):
    storage.save_house_place(dict(id='hall', name='Hall', outdoor=False, proven=['binary_sensor.motion'],
                                 sources=[dict(entity_id='binary_sensor.motion', kind='motion')], signs=[]))
    f.state('binary_sensor.motion', 'off', NOW)
    f.check(conditions=[dict(type='state', entity_id='cover.garage', states=['open']), dict(type='place_empty', place_id='hall')], for_minutes=0)
    watch.tick(NOW)
    check(watch._deadlines['garage'] == NOW.timestamp() + 1200, 'place quiet timer wakes at its boundary')
    watch.tick(NOW + dt.timedelta(minutes=20), changed=set())
    check(f.ask()['state'] == 'open', 'deadline runs without a state event')


def scenario_slow_action(f):
    f.check()
    watch.tick(NOW)
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()
    def slow_call(*args):
        entered.set()
        check(release.wait(3), 'test released slow action')
        f.call(*args)
        finished.set()
    with patch.object(watch, '_submit', REAL_SUBMIT), patch.object(ha_api, 'call_service', slow_call):
        watch.answer(f.ask()['id'], 'do', f.who, NOW)
        check(entered.wait(3), 'action runs on executor')
        watch.tick(NOW, {'sensor.unwatched'})
        check(not finished.is_set(), 'slow action does not block watcher')
        release.set()
        watch.stop()


def scenario_equal_quiet(f):
    f.settings.update(house_watch_quiet_start='22:00', house_watch_quiet_end='22:00')
    f.check(importance='important')
    watch.tick(NOW.replace(hour=23))
    check(f.ask()['state'] == 'open', 'equal quiet times disable quiet hours')


def scenario_worker_full(f):
    f.check(for_minutes=0)
    f.state('cover.garage', 'closed')
    first, opened = threading.Event(), threading.Event()
    real_tick = watch.tick
    def tick(*a, **kw):
        real_tick(*a, **kw)
        first.set()
    watch.configure(lambda *a: opened.set())
    with patch.object(watch, 'tick', tick), patch.object(watch.ha_events, 'subscribe', lambda **kw: queue.Queue()), patch.object(watch.ha_events, 'unsubscribe'):
        watch.start()
        check(first.wait(3), 'initial full worker pass finished')
        f.state('cover.garage', 'open')
        f.seconds = 61
        watch._wake.set()
        check(opened.wait(3), 'worker full pass finds a dropped event after 60 seconds')
        f.settings['house_watch_enabled'] = False
        watch.reload()
        check(watch._thread is None, 'reload disables and joins the worker')


def scenario_auto_failure(f):
    f.check(mode='always', always_by='p1')
    f.finish = 'open'
    watch.tick(NOW)
    watch.tick(NOW + dt.timedelta(hours=1))
    check(len(f.calls) == 1 and f.ask()['state'] == 'open' and 'last try' in f.ask()['text'], 'failed automatic action asks without retrying')
    check(len(f.sent) == 4, 'automatic failure and follow-up notify everyone')


def scenario_local_instant(f):
    stamp = '2027-01-04T09:00:00+05:30'
    parsed = dt.datetime.fromisoformat(stamp)
    local = watch._local(stamp)
    check(local.tzinfo is None and local.timestamp() == parsed.timestamp(), 'seen converts aware time by instant')


def scenario_real_permissions(f):
    f.check()
    with patch.object(control_rules, 'check', REAL_PERMISSION):
        watch.tick(NOW)
        check([b['answer'] for b in f.sent[0][1]['buttons']] == ['do', 'always', 'not_now', 'never'], '1: default garage rules offer proof-gated buttons')
        result = watch.answer(f.ask()['id'], 'do', control_rules.Who('parent', 'p1', None, False), NOW)
        check('error' in result and not f.calls, 'real rulebook requires garage proof')
        result = watch.answer(f.ask()['id'], 'do', f.who, NOW)
        check(len(f.calls) == 1 and result['result'], 'real rulebook permits proven parent garage close')


def fix2_reverse(f):
    f.check(mode='always', always_by='p1', for_minutes=0, always_reason=None)
    f.finish = 'closing'
    watch.tick(NOW)
    aid = f.ask()['id']
    watch.tick(NOW + dt.timedelta(minutes=1))
    check(storage.get_house_check('garage')['episode'] == aid, '2: moving retains episode')
    f.state('cover.garage', 'open')
    watch._began.clear()  # restart loses timers, not the failure latch
    watch.tick(NOW + dt.timedelta(minutes=2))
    check(len(f.calls) == 1 and f.ask()['state'] == 'open', '2: reversed automatic door asks rather than retries')
    check('last try' in f.ask()['text'], '2: failure explained')
    f.state('person.one', 'home')
    watch.tick(NOW + dt.timedelta(minutes=2, seconds=10))
    f.state('person.one', 'away')
    watch.tick(NOW + dt.timedelta(minutes=2, seconds=20))
    check(len(f.calls) == 1 and 'last try' in f.ask()['text'], '2: unrelated false does not release failure guard')
    watch.answer(f.ask()['id'], 'not_now', f.who, NOW)
    check(watch._blocked(storage.get_house_check('garage')), '2: Not this time retains failure guard')
    f.state('cover.garage', 'closed')
    watch.tick(NOW + dt.timedelta(minutes=3))
    f.state('cover.garage', 'opening', NOW + dt.timedelta(minutes=4))
    watch.tick(NOW + dt.timedelta(minutes=4))
    check(not storage.get_house_check('garage')['episode'], '2: moving cannot open an episode')
    f.state('cover.garage', 'open')
    f.finish = 'closed'
    watch.tick(NOW + dt.timedelta(minutes=5))
    check(len(f.calls) == 2 and not watch._blocked(storage.get_house_check('garage')), '2: confirmed recovery permits next episode')


def fix3_quiet(f):
    f.check(mode='always', always_by='p1', importance='minor')
    storage.save_house_place(dict(id='hall', name='Hall', outdoor=False, sources=[dict(entity_id='binary_sensor.motion', kind='motion')], signs=[]))
    f.state('binary_sensor.motion', 'on')
    watch.tick(NOW.replace(hour=23))
    check(f.ask()['state'] == 'silent' and not f.sent, '3: Always motion question observes sensitivity')
    storage.update_house_ask(f.ask()['id'], {'state': 'answered', 'auto': True})
    watch._fallback(f.ask(), storage.get_house_check('garage'), 'Indoor motion.', keep_mode=True)
    check(f.ask()['state'] == 'silent' and not f.sent, '3: executor fallback observes sensitivity')


def fix5_updates(f):
    f.check(mode='always', always_by='gone')
    real = storage.update_house_check
    def concurrent(cid, fields):
        if fields.get('mode') == 'ask':
            real(cid, {'question': 'Edited by a person'})
        return real(cid, fields)
    with patch.object(storage, 'update_house_check', concurrent):
        watch.tick(NOW)
    check(storage.get_house_check('garage')['question'] == 'Edited by a person', '5: tick does not restore stale fields')
    aid = f.ask()['id']
    check(storage.transition_house_ask(aid, ('open',), {'state': 'answered'}), '5: CAS claims open')
    check(not storage.transition_house_ask(aid, ('open', 'silent'), {'state': 'ended'}), '5: answer wins over ending')
    storage.save_house_place(dict(id='hall', name='Hall', sources=[dict(entity_id='binary_sensor.motion', kind='motion')], signs=[]))
    watch._observed['binary_sensor.motion'] = {'on'}
    f.state('binary_sensor.motion', 'off')
    update_place = storage.update_house_place
    def edit_place(pid, fields):
        update_place(pid, {'name': 'Renamed by a person', 'signs': ['light.hall']})
        return update_place(pid, fields)
    with patch.object(storage, 'update_house_place', edit_place):
        watch.world(NOW)
    check(storage.get_house_place('hall')['name'] == 'Renamed by a person', '5: proof update preserves place edit')
    for target in ('ended', 'open'):
        f.check(episode=None, for_minutes=0, mode='ask', importance='minor' if target == 'open' else 'urgent')
        f.state('cover.garage', 'open')
        watch.tick(NOW)
        aid = f.ask()['id']
        if target == 'ended':
            f.state('cover.garage', 'closed')
        else:
            f.settings['house_watch_sensitivity'] = 'high'
        transition = storage.transition_house_ask
        def answer_during_transition(ask_id, expected, fields):
            if fields.get('state') == target:
                storage.update_house_ask(ask_id, {'state': 'open'})
                watch.answer(ask_id, 'not_now', f.who, NOW)
            return transition(ask_id, expected, fields)
        with patch.object(storage, 'transition_house_ask', answer_during_transition):
            watch.tick(NOW)
        check(storage.get_house_ask(aid)['state'] == 'answered', '5: answer wins during ' + target)


def fix6_backoff(f):
    delays = []
    def waiting(seconds):
        delays.append(seconds)
        watch._halt.set()
    watch._deadlines['garage'] = 0
    watch._feed = queue.Queue()
    with patch.object(watch, 'tick', side_effect=RuntimeError('pass')), patch.object(watch.log, 'exception'), patch.object(watch._halt, 'wait', waiting), patch.object(watch._wake, 'wait', waiting):
        watch._run()
    check(delays and delays[0] >= 5, '6: failed worker waits five seconds')


def fix7_end(f):
    f.check()
    watch.tick(NOW)
    with patch.object(watch, 'reload'):
        watch.set_mode('garage', 'off', f.who)
    check(f.ask()['state'] == 'ended', '7: mode off ends question immediately')
    for method in ('retire', 'feature', 'pass'):
        f.check(episode=None, retired=False, importance='minor', for_minutes=0)
        watch.tick(NOW)
        check(f.ask()['state'] == 'silent', '7: silent fixture')
        if method == 'retire':
            with patch.object(watch, 'reload'):
                watch.retire('garage', f.who)
        else:
            f.settings['house_watch_enabled'] = False
            if method == 'feature':
                watch.reload()
            else:
                watch.tick(NOW)
            f.settings['house_watch_enabled'] = True
            watch._halt.clear()
        check(f.ask()['state'] == 'ended', '7: ' + method + ' ends silent question')
    storage.update_house_ask(f.ask()['id'], {'state': 'answered', 'auto': True})
    f.settings['house_watch_enabled'] = False
    watch._fallback(f.ask(), storage.get_house_check('garage'), 'Permission changed.')
    check(f.ask()['state'] == 'ended', '7: late action fallback cannot reopen disabled question')


def fix8_motion(f):
    storage.save_house_place(dict(id='hall', name='Hall', outdoor=False, sources=[dict(entity_id='binary_sensor.motion', kind='motion')], signs=[]))
    c = f.check()
    left = watch._departure(f.rows)
    f.state('binary_sensor.motion', 'off', left + dt.timedelta(minutes=3))
    check(watch._motion(c, f.rows) is None, '8: departure sensor hold ignored')
    f.state('binary_sensor.motion', 'off', left + dt.timedelta(minutes=3, seconds=1))
    check(watch._motion(c, f.rows) == 'Hall', '8: later off is evidence')


def fix9_media(f):
    for service, states in [('media_pause', ('paused', 'idle', 'standby', 'off')), ('turn_off', ('off', 'standby'))]:
        for state in states:
            f.check(action=dict(entity_id='media_player.tv', service='media_player.' + service, data={}), for_minutes=0)
            f.finish = state
            f.state('media_player.tv', 'playing')
            storage.update_house_check('garage', {'episode': None})
            watch.tick(NOW)
            watch.answer(f.ask()['id'], 'do', f.who, NOW)
            check(f.ask()['result_status'] == 'done', '9: media accepts ' + state)


def fix10_stop(f):
    f.check()
    watch.tick(NOW)
    f.finish = 'closing'
    with patch.object(watch, 'wait', lambda seconds: watch._halt.set()):
        watch.answer(f.ask()['id'], 'do', f.who, NOW)
    check(f.ask()['state'] == 'answered' and not f.ask().get('result'), 'M3: shutdown keeps the pending result')
    f.sent.clear()
    with patch.object(ha_api, 'mode', return_value='unconfigured'):
        watch.start()
    check(f.ask()['state'] == 'failed' and len(f.sent) == 2, 'M3: restart explains the interrupted confirmation to both parents')


def fix11_restart_notify(f):
    f.check()
    watch.tick(NOW)
    storage.update_house_ask(f.ask()['id'], {'state': 'answered', 'answer': 'do'})
    f.sent.clear()
    watch.configure(None)
    with patch.object(watch, '_run'), patch.object(watch.ha_events, 'subscribe', lambda **kw: queue.Queue()), patch.object(watch.ha_events, 'unsubscribe'):
        watch.start()
        watch.stop()
    watch.configure(lambda m, v: f.sent.append((m['id'], v)))
    check(len(f.sent) == 2 and f.sent[0][1]['state'] == 'failed', '11: restart failure delivered after configure')
    watch.configure(lambda m, v: f.sent.append((m['id'], v)))
    check(len(f.sent) == 2, '11: restart notification sent once')


def fix12_clear(f):
    f.check(always_reason='Old permission refusal')
    with patch.object(watch, 'reload'):
        watch.set_mode('garage', 'ask', f.who)
    check(not storage.get_house_check('garage').get('always_reason'), '12: mode clears old explanation')
    storage.update_house_check('garage', {'always_reason': 'Old refusal'})
    watch.tick(NOW)
    watch.answer(f.ask()['id'], 'not_now', f.who, NOW)
    check(not storage.get_house_check('garage').get('always_reason'), '12: answer clears explanation')


def fix13_duration(f):
    c = f.check()
    for minutes, words in [(0, None), (1, '1 minute.'), (6, '6 minutes.'), (120, '2 hours.')]:
        ask = watch._make_ask(c, NOW, f.rows, watch.world(NOW), NOW.timestamp() - minutes * 60)
        check(('It has been like this for ' + words in ask['text']) if words else 'minutes' not in ask['text'], '13: natural duration ' + str(minutes))


def fix14_prune(f):
    f.check()
    with patch.object(storage, 'prune_house_asks') as prune:
        watch.tick(NOW)
        watch.tick(NOW + dt.timedelta(minutes=1))
        watch.tick(NOW + dt.timedelta(hours=1))
    check(prune.call_count == 2, '14: pruning hourly')


def benchmark(f):
    for n in range(2997):
        f.state('sensor.fake_' + str(n), '0')
    storage.house_asks_table.insert_multiple([
        dict(id='stored_' + str(n), check_id='check_' + str(n % 200), state='silent',
             opened_ts=NOW.timestamp(), text='Stored question', context={'home': [], 'detail': 'x' * 500})
        for n in range(2000)])
    for n in range(200):
        f.check(id='check_' + str(n), for_minutes=0, importance='minor', episode='stored_' + str(n))
    watch._last_prune = NOW.timestamp()
    start = time.perf_counter()
    watch.tick(NOW)
    elapsed = (time.perf_counter()-start)*1000
    print(f'Full pass: 200 checks, {len(f.rows)} entities, 2000 stored asks: {elapsed:.2f} ms')
    check(elapsed < 200, '11: full pass stays under 200 ms with stored asks')


def scenario_service_table():
    check(set(watch.WANTED) == set(watch.checks.ACTIONS), 'every action has a confirmation target')


def r2_1_mode_during_executor(f):
    real_act = watch._act
    for mode in ('ask', 'off', 'retired', 'authority'):
        f.check(mode='always', always_by='p1', for_minutes=0, episode=None, retired=False)
        entered, release, ended = threading.Event(), threading.Event(), threading.Event()
        def held(*args):
            entered.set()
            try:
                check(release.wait(3), 'release queued auto')
                real_act(*args)
            finally:
                ended.set()
        with patch.object(watch, '_submit', REAL_SUBMIT), patch.object(watch, '_act', held):
            watch.tick(NOW)
            check(entered.wait(3), 'real executor entered')
            storage.update_house_check('garage', {'mode': 'ask' if mode == 'ask' else 'always' if mode == 'authority' else 'off',
                                                   'retired': mode == 'retired', 'always_by': 'p2' if mode == 'authority' else 'p1'})
            release.set()
            check(ended.wait(3), 'queued action finished')
        check(not f.calls, '1: queued automatic action honours changed mode/authority ' + mode)
        check(f.ask()['state'] == ('open' if mode in ('ask', 'authority') else 'ended'), '1: quiet end or normal question')


def r2_2_7_departures(f):
    storage.save_house_place(dict(id='hall', name='Hall', outdoor=False, sources=[dict(entity_id='binary_sensor.motion', kind='motion')], signs=[]))
    c = f.check()
    for eid in ('person.one', 'person.two'):
        f.state(eid, 'home', NOW - dt.timedelta(hours=1))
    watch.world(NOW - dt.timedelta(hours=1))
    for eid in ('person.one', 'person.two'):
        f.state(eid, 'not_home', NOW - dt.timedelta(minutes=30))
    watch.world(NOW - dt.timedelta(minutes=30))
    f.state('binary_sensor.motion', 'off', NOW - dt.timedelta(minutes=10))
    f.state('person.one', 'Work', NOW - dt.timedelta(minutes=1))
    watch.world(NOW)
    check(watch._departure(f.rows) == NOW - dt.timedelta(minutes=30), '2: zone transition preserves departure')
    check(watch._motion(c, f.rows, NOW) == 'Hall', '2: motion remains after zone change')
    record = storage.get_house_presence('p1')
    check(record['left_ts'] == (NOW - dt.timedelta(minutes=30)).timestamp(), '2: departure persisted per person')
    for state in ('unavailable', 'unknown'):
        f.state('binary_sensor.motion', state, NOW - dt.timedelta(minutes=5))
        check(watch._motion(c, f.rows, NOW) == 'Hall', '7: recent unreadable sensor asks')
    f.state('person.two', 'home')
    watch.world(NOW)
    check(storage.get_house_presence('p2')['left_ts'] is None, '2: home clears departure')
    storage.db.table('house_presence').truncate()
    f.state('person.one', 'unknown')
    watch.world(NOW)
    f.state('person.one', 'not_home')
    watch.world(NOW)
    check(storage.get_house_presence('p1')['left_ts'] is None, '2: unknown to away is not a departure')
    f.state('binary_sensor.motion', 'off', NOW - dt.timedelta(minutes=20))
    check(watch._motion(c, f.rows, NOW) == 'Hall', '2: unknown departure uses 30 minutes')
    f.state('binary_sensor.motion', 'off', NOW - dt.timedelta(minutes=31))
    check(watch._motion(c, f.rows, NOW) is None, '2: old unreadable evidence does not block forever')


def r2_3_9_failure_latch(f):
    f.check(mode='always', always_by='p1', for_minutes=0)
    f.finish = 'open'
    real_drain = watch._drain_device
    ended = threading.Event()
    def finished(*a, **kw):
        try:
            return real_drain(*a, **kw)
        finally:
            ended.set()
    with patch.object(watch, '_submit', REAL_SUBMIT), patch.object(watch, '_drain_device', finished):
        watch.tick(NOW)
        check(ended.wait(3), 'automatic attempt completed')
        watch.tick(NOW + dt.timedelta(minutes=1))
        ended.clear()
        watch.answer(f.ask()['id'], 'do', f.who, NOW)
        check(ended.wait(3), 'human retry completed')
        check(watch._blocked(storage.get_house_check('garage')), '3: failed human retry retains block')
        f.state('person.one', 'home')
        watch.tick(NOW)
        f.state('person.one', 'not_home')
        watch.tick(NOW)
        check(len(f.calls) == 2 and f.ask()['state'] == 'open', '3: no third automatic attempt')
        for answer in ('not_now', 'always'):
            storage.update_house_ask(f.ask()['id'], {'state': 'open'})
            ended.clear()
            watch.answer(f.ask()['id'], answer, f.who, NOW)
            if answer == 'always':
                check(ended.wait(3), 'card Always retry completed')
            check(watch._blocked(storage.get_house_check('garage')), '3: card answer never releases latch ' + answer)
    with patch.object(watch, 'reload'):
        watch.set_mode('garage', 'always', f.who)
    check(watch._blocked(storage.get_house_check('garage')), '3: page Always retains latch')
    storage.update_house_check('garage', {'episode': None})
    f.state('person.one', 'home')
    watch.tick(NOW)
    check(watch._blocked(storage.get_house_check('garage')), '9: unrelated false retains existing block')


def r2_9_no_attempt(f):
    storage.save_house_place(dict(id='hall', name='Hall', sources=[dict(entity_id='binary_sensor.motion', kind='motion')], signs=[]))
    for result in ('already over', 'refused', 'motion'):
        f.check(mode='always', always_by='p1', for_minutes=0, episode=None, auto_blocked=False)
        f.state('person.one', 'not_home')
        f.state('binary_sensor.motion', 'off', NOW - dt.timedelta(hours=1))
        with patch.object(watch, '_submit') as submit:
            watch.tick(NOW)
        aid, who = submit.call_args.args
        if result == 'already over':
            f.state('person.one', 'home')
        elif result == 'motion':
            f.state('binary_sensor.motion', 'on')
        with patch.object(ha_api, 'has_service', return_value=result != 'refused'):
            watch._act(aid, who)
        check(not f.calls and not watch._blocked(storage.get_house_check('garage')), '9: no call never blocks ' + result)
        if result != 'motion':
            check(storage.get_house_ask(aid)['result_status'] == result, '9: expected no-attempt result')
        check('last try' not in storage.get_house_ask(aid)['text'], '9: no false last-try sentence')


def r2_9_failure_sentence(f):
    f.check(for_minutes=0, auto_blocked=True)
    watch.tick(NOW)
    ask = f.ask()
    check('last try' in watch.ask_view(ask)['text'], '9: blocked check explains last failure')
    with patch.object(watch, 'reload'):
        watch.set_mode('garage', 'always', f.who)
    check('last try' in watch.ask_view(ask)['text'], '9: choosing Always retains last-try sentence')
    f.state('cover.garage', 'closed')
    watch.tick(NOW)
    check('last try' not in watch.ask_view(ask)['text'], '9: observed recovery removes stale sentence')


def r2_4_device_queue(f):
    for cid, eid in (('one', 'cover.garage'), ('two', 'cover.garage'), ('three', 'cover.other')):
        f.state(eid, 'open', NOW - dt.timedelta(minutes=10))
        f.check(id=cid, for_minutes=0, mode='always', always_by='p1',
                action=dict(entity_id=eid, service='cover.close_cover', data={}),
                conditions=[dict(type='state', entity_id=eid, states=['open'])])
    entered, release, other = threading.Event(), threading.Event(), threading.Event()
    completed = [threading.Event() for _ in range(3)]
    real_finish = watch._finish
    def finish(aid, *a, **kw):
        try:
            return real_finish(aid, *a, **kw)
        finally:
            cid = storage.get_house_ask(aid)['check_id']
            completed[['one', 'two', 'three'].index(cid)].set()
    def call(domain, service, data):
        if data['entity_id'] == 'cover.garage':
            entered.set()
            check(release.wait(3), 'release first device')
        else:
            other.set()
        return f.call(domain, service, data)
    with patch.object(watch, '_submit', REAL_SUBMIT), patch.object(watch, '_finish', finish), patch.object(ha_api, 'call_service', call):
        try:
            watch.tick(NOW)
            check(entered.wait(3), '4: first device in flight')
            check(other.wait(2), '4: second device runs while same-device action queued')
        finally:
            release.set()
            for event in completed:
                event.wait(3)
    check(sum(data['entity_id'] == 'cover.garage' for _, _, data in f.calls) == 1, '4: queued action reads confirmed closed and sends no duplicate')


def r2_6_stuck(f):
    for state, eid, wanted, service in (('opening', 'cover.garage', 'open', 'cover.close_cover'),
                                       ('closing', 'cover.garage', 'open', 'cover.close_cover'),
                                       ('locking', 'lock.front', 'unlocked', 'lock.lock'),
                                       ('unlocking', 'lock.front', 'unlocked', 'lock.lock')):
        f.check(id=state, for_minutes=0, mode='always', always_by='p1',
                conditions=[dict(type='state', entity_id=eid, states=[wanted]), dict(type='nobody_home')],
                action=dict(entity_id=eid, service=service, data={}))
        f.state(eid, state, NOW)
        watch.tick(NOW + dt.timedelta(seconds=119))
        check(not storage.get_house_check(state).get('episode'), '6: brief movement holds episode')
        watch.tick(NOW + dt.timedelta(minutes=2))
        ask = storage.get_house_ask(storage.get_house_check(state)['episode'])
        check(ask['state'] == 'open' and 'stuck' in ask['text'] and not f.calls, '6: stuck device asks and never acts automatically')
        f.state('person.one', 'home')
        watch.tick(NOW + dt.timedelta(minutes=3))
        check(storage.get_house_ask(ask['id'])['state'] == 'ended', '6: presence ends stuck question')
        storage.update_house_check(state, {'mode': 'off'})
        f.state('person.one', 'away')


def r2_8_disabled_presence(f):
    f.check(mode='always', always_by='p1')
    f.members.append(dict(id='kid', role='child', status='disabled', ha_person_entity='person.kid'))
    f.state('person.kid', 'home')
    watch.tick(NOW)
    check(not f.calls and not storage.get_house_asks(), '8: disabled person home prevents nobody home')


def r2_10_live_sign(f):
    storage.save_house_place(dict(id='hall', name='Hall', sources=[dict(entity_id='binary_sensor.motion', kind='motion')],
                                 proven=['binary_sensor.motion'], signs=['light.hall']))
    f.state('binary_sensor.motion', 'off', NOW - dt.timedelta(hours=1))
    f.state('light.hall', 'off', NOW - dt.timedelta(hours=1))
    check(watch.world(NOW).places['hall'] == 'empty', '10: initially empty')
    f.state('light.hall', 'unavailable', NOW)
    watch.world(NOW)
    f.state('light.hall', 'off', NOW + dt.timedelta(minutes=1))
    check(watch.world(NOW + dt.timedelta(minutes=1)).places['hall'] == 'empty', '10: radio recovery is not use')
    f.state('light.hall', 'on', NOW + dt.timedelta(minutes=2))
    check(watch.world(NOW + dt.timedelta(minutes=2)).places['hall'] == 'occupied', '10: real readable change is use')


def r2_11_lookup(f):
    f.check()
    storage.save_house_ask(dict(id='ask', context={'home': ['p1']}))
    for table, lookup, key in ((storage.house_checks_table, storage.get_house_check, 'garage'),
                                (storage.house_asks_table, storage.get_house_ask, 'ask')):
        with patch.object(table, 'all', side_effect=AssertionError('whole table copied')):
            check(lookup(key)['id'] == key, '11: lookup searches by id')
    row = storage.get_house_ask('ask')
    row['context']['home'].clear()
    check(storage.get_house_ask('ask')['context']['home'] == ['p1'], '11: nested row stays independent')


def r2_12_isolation(f):
    f.check(id='bad', conditions=[dict(type='between', start='bad')])
    f.check(id='good')
    storage.save_house_place(dict(id='broken', sources=None))
    with patch.object(watch.log, 'exception') as logged:
        watch.tick(NOW)
        watch.tick(NOW)
    check(storage.get_house_check('good').get('episode'), '12: bad check/place does not stop good check')
    check(logged.call_count == 2, '12: logged once per check/place reason')
    check(watch.world(NOW).places['broken'] == 'unknown', '12: malformed place unknown')


def r2_13_atomic_off(f):
    f.check()
    watch.tick(NOW)
    storage.update_house_check('garage', {'mode': 'off'})
    check('error' in watch.answer(f.ask()['id'], 'always', f.who, NOW), '13: late Always cannot undo Off')
    check(not f.calls and storage.get_house_check('garage')['mode'] == 'off', '13: off preserved')
    storage.update_house_check('garage', {'mode': 'ask'})
    with patch.object(watch, 'reload', lambda: check(storage.get_house_check('garage')['retired'], '13: retire visible before reload')):
        watch.retire('garage', f.who)


def r2_14_stale_pass(f):
    f.check()
    make = watch._make_ask
    def turn_off(c, *a, **kw):
        storage.update_house_check(c['id'], {'mode': 'off'})
        return make(c, *a, **kw)
    with patch.object(watch, '_make_ask', turn_off):
        watch.tick(NOW)
    check(not f.sent and not storage.get_house_asks(), '14: stale pass cannot create or send ask')


def r2_15_stop_first(f):
    f.check()
    f.settings['house_watch_enabled'] = False
    with patch.object(watch, 'stop', lambda: storage.save_house_ask(dict(check_id='garage', state='open'))):
        watch.reload()
    check(f.ask()['state'] == 'ended', '15: stop before ending asks closes final concurrent question')


def r2_16_health(f):
    f.check()
    watch.tick(NOW)
    check(watch.health() == dict(running=False, last_pass_ts=NOW.timestamp(), last_error=None, unread_checks=[]), '16: health records successful pass')
    def fail(*a):
        watch._halt.set()
        raise RuntimeError('whole pass failure')
    watch._feed = queue.Queue()
    with patch.object(watch, 'tick', fail), patch.object(watch.log, 'exception'):
        watch._run()
    check('whole pass failure' in watch.health()['last_error'], '16: health records failure')
    watch._halt.clear()
    class BadDeadlines(dict):
        def values(self):
            watch._halt.set()
            raise RuntimeError('deadline iteration failed')
    with patch.object(watch, '_deadlines', BadDeadlines()), patch.object(watch, 'tick'), patch.object(watch.log, 'exception'):
        watch._run()
    check('deadline iteration failed' in watch.health()['last_error'], '16: deadline failure stays inside guarded loop')


def r2_19_startup(f):
    # Execute the actual startup statement (including its guard) with a broken watcher.
    tree = ast.parse(Path('main.py').read_text(encoding='utf-8'))
    lifespan = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == 'lifespan')
    statement = next(n for n in lifespan.body if any(isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)
                         and isinstance(c.func.value, ast.Name) and c.func.value.id == 'house_watch'
                         and c.func.attr == 'start' for c in ast.walk(n)))
    code = compile(ast.Module(body=[statement], type_ignores=[]), 'main.py', 'exec')
    with patch.object(watch, 'start', side_effect=RuntimeError('stored row')), patch.object(watch.log, 'exception') as logged:
        exec(code, {'house_watch': watch, 'logger': watch.log})
    check(logged.call_count == 1, '19: startup failure logged and application continues')


def r2_nits(f):
    f.check(mode='always', always_by='p1')
    with patch.object(control_rules, 'check', return_value=control_rules.Decision(False, None, (), 'Home Assistant could not answer that request.')):
        watch.tick(NOW)
    check(storage.get_house_check('garage')['mode'] == 'always' and not f.calls, 'nit: transient rulebook fault keeps Always')
    storage.update_house_ask(f.ask()['id'], {'state': 'answered', 'result': None})
    f.settings['house_watch_enabled'] = False
    watch.start()
    check(f.ask()['state'] == 'failed', 'nit: restart resolves claims even while disabled')


def r2_nit_fresh_order(f):
    storage.save_house_place(dict(id='hall', name='Hall', sources=[dict(entity_id='binary_sensor.motion', kind='motion')], signs=[]))
    f.state('binary_sensor.motion', 'off', NOW - dt.timedelta(hours=1))
    f.check()
    watch.tick(NOW)
    order = []
    with patch.object(ha_api, 'has_service', lambda *a: order.append('service') or True), patch.object(
            ha_api, 'get_state_fresh', lambda eid: order.append(eid) or f.rows.get(eid)):
        watch.answer(f.ask()['id'], 'do', f.who, NOW)
    check(order[:2] == ['service', 'binary_sensor.motion'], 'nit: service check precedes source reads')
    check(set(order[2:4]) == {'person.one', 'person.two'} and order[4] == 'cover.garage', 'nit: phone and device reads are last')


def r2_nit_forced_pass(f):
    # Reload at exactly the old is_set/clear gap must survive for a full pass.
    f.check()
    watch._feed = queue.Queue()
    watch._force.clear()
    passes = []
    real_is_set = watch._force.is_set
    competing = []
    entered = threading.Event()
    def request():
        entered.set()
        with watch._pass_lock:
            watch._force.set()
        watch._wake.set()
    def is_set():
        value = real_is_set()
        if not competing:
            thread = threading.Thread(target=request)
            competing.append(thread)
            thread.start()
            check(entered.wait(3), 'concurrent forced pass requested')
            if not watch._pass_lock._is_owned():
                thread.join(3)
        return value
    def tick(now, changed):
        for thread in competing:
            thread.join(3)
        passes.append(changed)
        if len(passes) >= 2:
            watch._halt.set()
    with patch.object(watch._force, 'is_set', is_set), patch.object(watch, 'tick', tick), patch.object(watch._wake, 'wait', lambda seconds: None):
        watch._run()
    for thread in competing:
        thread.join(3)
    check(passes == [None, None], 'nit: forced pass survives concurrent consumption')


if __name__ == '__main__':
    test_started = time.perf_counter()
    for regression in [v for k, v in globals().copy().items() if k.startswith('r2_')]:
        run(regression)
        print(regression.__name__, 'OK')
    for regression in [v for k, v in globals().copy().items() if k.startswith('fix')]:
        run(regression)
        print(regression.__name__, 'OK')
    scenario_service_table()
    for scenario in (scenario_garage, scenario_race, scenario_reverse, scenario_presence,
                     scenario_episodes, scenario_end, scenario_unreachable, scenario_silent,
                     scenario_sensitivity, scenario_gates, scenario_always, scenario_always_refused,
                     scenario_motion, scenario_fresh, scenario_sender, scenario_index,
                     scenario_storage, scenario_worker, scenario_restart_action,
                     scenario_answer_refusals, scenario_forbidden_always, scenario_no_action,
                     scenario_author_gone, scenario_author_disabled, scenario_permission_changes_after_claim,
                     scenario_unknown_fresh, scenario_defaults, scenario_people, scenario_nonstate_duration,
                     scenario_off_deadline, scenario_place_deadline, scenario_slow_action, scenario_equal_quiet,
                     scenario_worker_full, scenario_auto_failure, scenario_local_instant, scenario_real_permissions, benchmark):
        run(scenario)
        print(scenario.__name__, 'OK')
    elapsed = time.perf_counter() - test_started
    check(elapsed < 60, 'watcher test file stays under a minute')
    print(f'test_house_watch OK ({elapsed:.2f}s)')
