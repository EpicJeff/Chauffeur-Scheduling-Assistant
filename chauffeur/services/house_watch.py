"""Live house checks. Events wake us; only HA reads are evidence."""
import concurrent.futures
from collections import deque
import datetime as dt
import logging
import queue
import threading
import time

from services import storage, ha_api, ha_events, control_rules
from services import house_checks as checks, house_places, house_drives

log = logging.getLogger(__name__)
WANTED = {
    'light.turn_on': 'on', 'light.turn_off': 'off',
    'media_player.media_pause': 'paused', 'media_player.turn_off': 'off',
    'fan.turn_off': 'off', 'switch.turn_off': 'off', 'switch.turn_on': 'on',
    'cover.close_cover': 'closed', 'lock.lock': 'locked', 'valve.close_valve': 'closed',
    'climate.set_temperature': 'temperature',
    'alarm_control_panel.alarm_arm_away': 'armed_away',
    'alarm_control_panel.alarm_arm_home': 'armed_home',
    'alarm_control_panel.alarm_arm_night': 'armed_night',
}
DEFAULTS = dict(enabled=False, started=False, sensitivity='medium', quiet_start='22:00',
                quiet_end='06:00', adults=False)
LAST_TRY = 'The last try failed or could not be confirmed; please choose this time.'
_send = None
_thread = None
_feed = None
_halt = threading.Event()
_wake = threading.Event()
_pass_lock = threading.RLock()
_lifecycle = threading.RLock()
_index = {}
_began = {}
_deadlines = {}
_next_due = float('inf')
_observed = {}
_signs = {}
_errors = set()
_last_pass_ts = None
_last_error = None
_unread_checks = set()
_stop_count = 0
_closing = False
_first = True
_last_prune = None
_force = threading.Event()
_executor = None
_executor_lock = threading.Lock()
_device_queues = {}
_departure_seen = set()
# Replace these in deterministic tests. Waiting is interruptible during shutdown.
clock = time.monotonic
wait = _halt.wait


def configure(send):
    global _send
    _send = send
    _restart_notices()


def _settings():
    settings = storage.get_settings()
    return {k: settings.get('house_watch_' + k, v) for k, v in DEFAULTS.items()}


def _members():
    return [m for m in storage.get_all_members() if storage.member_status(m) != 'archived'
            and not m.get('system') and m.get('role') not in ('helper', 'guest', 'system')]


def _recipients():
    roles = ('parent', 'adult') if _settings()['adults'] else ('parent',)
    return [m for m in _members() if m.get('role') in roles and storage.member_has_access(m)]


def _log_once(kind, key, error):
    reason = (kind, key, type(error).__name__, str(error))
    if reason not in _errors:
        _errors.add(reason)
        log.exception('House %s %s failed: %s', kind, key, error)


def health():
    return dict(running=bool(_thread and _thread.is_alive()), last_pass_ts=_last_pass_ts, last_error=_last_error,
                unread_checks=sorted(_unread_checks))


def _local(value):
    try:
        value = dt.datetime.fromisoformat(value.replace('Z', '+00:00')) if isinstance(value, str) else value
        return dt.datetime.fromtimestamp(value.timestamp())
    except (AttributeError, TypeError, ValueError, OverflowError, OSError):
        return None


def _snapshot(now, rows):
    seen = {eid: (r.get('state'), _local(r.get('last_changed'))) for eid, r in rows.items()}
    people = {}
    for m in _members():
        if m.get('ha_person_entity'):
            state = rows.get(m['ha_person_entity'], {}).get('state')
            people[m['id']] = ('unknown' if state is None or state in checks.NO_READING else
                               'home' if state == 'home' else 'away')
    _record_departures(rows)
    places = {}
    for p in storage.get_house_places():
        try:
            proven = set(p.get('proven', []))
            for s in p['sources']:
                eid = s['entity_id']
                values = _observed.setdefault(eid, set())
                values.add(rows.get(eid, {}).get('state'))
                if {'on', 'off'} <= values:
                    proven.add(eid)
            if proven != set(p.get('proven', [])):
                p['proven'] = sorted(proven)
                storage.update_house_place(p['id'], {'proven': p['proven']})
            uses = {eid: house_places.record_sign(_signs, eid, *seen.get(eid, (None, None))) for eid in p['signs']}
            places[p['id']] = house_places.status(p, seen, now, proven, uses)
        except Exception as error:
            places[p['id']] = 'unknown'
            _log_once('place', p['id'], error)
    sun = rows.get('sun.sun', {}).get('state')
    return checks.World(now, {e: r.get('state') for e, r in rows.items()}, people, places,
                        None if sun not in ('above_horizon', 'below_horizon') else sun == 'below_horizon',
                        {e: since for e, (_, since) in seen.items()})


def _needs_drives(c):
    conditions = c.get('conditions')
    return c.get('mode') != 'off' and not c.get('retired') and isinstance(conditions, list) and any(
        isinstance(x, dict) and x.get('type') in checks._DRIVE_TYPES for x in conditions)


def world(now):
    w = _snapshot(now, {r['entity_id']: r for r in ha_api.get_states(ttl=60)})
    if any(_needs_drives(c) for c in storage.get_house_checks()): w.drives = house_drives.upcoming(now)
    return w


def _entities(c):
    ids = {x['entity_id'] for x in c['conditions'] if 'entity_id' in x}
    kinds = {x['type'] for x in c['conditions']}
    if kinds & {'nobody_home', 'somebody_home'}:
        ids.update(m['ha_person_entity'] for m in _members() if m.get('ha_person_entity'))
    if 'dark' in kinds:
        ids.add('sun.sun')
    wanted_places = {x['place_id'] for x in c['conditions'] if x['type'] == 'place_empty'}
    for p in storage.get_house_places():
        try:
            if p['id'] in wanted_places or 'nobody_home' in kinds:
                ids.update(s['entity_id'] for s in p['sources'])
                ids.update(p['signs'])
        except Exception as error:
            _log_once('place', p['id'], error)
    return ids


def _reindex():
    global _index
    index = {}
    for c in storage.get_house_checks():
        try:
            for eid in _entities(c):
                index.setdefault(eid, set()).add(c['id'])
        except Exception as error:
            _log_once('check', c['id'], error)
    _index = index


def _record_departures(rows):
    for m in _members():
        eid = m.get('ha_person_entity')
        if not eid:
            continue
        state = rows.get(eid, {}).get('state')
        with storage.db_lock:
            previous = storage.get_house_presence(m['id'])
            if previous and previous.get('entity_id') != eid:
                previous = None
            left = previous.get('left_ts') if previous else None
            if state == 'home':
                left = None
            elif state not in checks.NO_READING and state is not None and previous and previous.get('state') == 'home':
                since = _local(rows[eid].get('last_changed')) if m['id'] in _departure_seen else None
                left = since.timestamp() if since else None
            _departure_seen.add(m['id'])
            row = dict(id=m['id'], entity_id=eid, state=state, left_ts=left)
            if row != previous:
                storage.save_house_presence(row)


def _departure(rows):
    _record_departures(rows)
    records = [storage.get_house_presence(m['id']) for m in _members() if m.get('ha_person_entity')]
    if not records or any(not r or r.get('left_ts') is None for r in records):
        return None
    return dt.datetime.fromtimestamp(max(r['left_ts'] for r in records))


def _motion(c, rows, now=None):
    if not any(x['type'] == 'nobody_home' for x in c['conditions']):
        return None
    left = _departure(rows)
    now = now or dt.datetime.now()
    unjudged = False
    for p in storage.get_house_places():
        if p.get('outdoor'):
            continue
        try:
            for source in p['sources']:
                row = rows.get(source['entity_id'], {})
                stamp = _local(row.get('last_changed'))
                if row.get('state') == 'on' or (stamp and (
                        left and stamp.timestamp() > left.timestamp() + 180 and row.get('state') == 'off'
                        or left and stamp.timestamp() > left.timestamp() and row.get('state') in checks.NO_READING | {None}
                        or left is None and 0 <= now.timestamp() - stamp.timestamp() <= 1800)):
                    return p['name']
        except Exception as error:
            _log_once('place', p['id'], error)
            unjudged = True

    return 'An indoor place that could not be checked' if unjudged else None


def _reason(c, now):
    s = _settings()
    if not s['enabled'] or not s['started']:
        return 'Watching has not been started.'
    if c.get('retired'):
        return 'This check was retired.'
    if c.get('replay', {}).get('status') != 'ready' and c.get('source') != 'hazard' and not (c.get('source')=='habit' and c.get('replay',{}).get('status')=='frequent') and not c.get('switched_on'):
        return 'This check has not passed replay.'
    hour = now.strftime('%H:%M')
    a, b = s['quiet_start'], s['quiet_end']
    quiet = a <= hour < b if a < b else a != b and (hour >= a or hour < b)
    from services import house_habits
    if c.get('source')=='habit' and not house_habits.touched(c,storage.get_house_asks()):
        if quiet or not c.get('habit_offer_sent'):
            return 'This habit is waiting for its offer or for quiet hours to end.'
    if not checks.may_ask(c['importance'], s['sensitivity'], quiet):
        return 'Quiet hours or sensitivity keep this question silent.'
    return None


def _catalogue(rows=None):
    """Attributes by device, so a relay is judged by its friendly name too."""
    if rows is None:
        rows = {r['entity_id']: r for r in ha_api.get_states(ttl=60)}
    return {eid: r.get('attributes') or {} for eid, r in rows.items()}


def _permission(c, who, rows=None):
    if rows is None:
        rows = {r['entity_id']: r for r in ha_api.get_states(ttl=60)}
    return control_rules.check(who, [c['action']['entity_id']], states=rows)


def _blocked(c, busy=None):
    action = (c or {}).get('action')
    busy = _busy(c) if busy is None and action else busy
    row = storage.get_house_device(action['entity_id']) if action else None
    return bool(row and (row.get('blocked') and not row.get('in_progress') or row.get('in_progress') and not busy))


def _evaluate(c, w):
    return checks.evaluate(c, w, failed_attempt=c.get('source')=='habit' and _blocked(c))


def _busy(c):
    action = c.get('action')
    if not action:
        return False
    with _executor_lock:
        return action['entity_id'] in _device_queues


def action_in_flight(c):
    """Nonblocking queue membership; safe while holding the storage lock."""
    return (c.get('action') or {}).get('entity_id') in _device_queues


def _clear_devices(rows):
    # Snapshot queue ownership before the database lock (never invert locks).
    with _executor_lock:
        busy = set(_device_queues)
    # Independent of check membership, mode and evaluation selection.
    with storage.db_lock:
        for device in storage.get_house_devices():
            if device.get('in_progress') and device['id'] not in busy:
                device = {**device, 'in_progress': False, 'blocked': True, 'unconfirmed_ts': time.time()}
                storage.save_house_device(device)
            if device.get('blocked') and not device.get('in_progress') and _wanted(device['action'], rows.get(device['id'], {})):
                storage.save_house_device({**device, 'blocked': False})


def ask_view(ask, busy=None):
    c = storage.get_house_check(ask['check_id'])
    view = {k: ask.get(k) for k in ('id', 'check_id', 'text', 'state', 'result', 'auto', 'answer', 'opened_ts', 'result_status')}
    view['always_tell'] = bool(c and (c.get('action') or {}).get('service') in checks.ALWAYS_TELL)
    view['importance'] = (c or {}).get('importance', 'important')
    view['kind'] = 'question' if ask['state'] == 'open' else 'result' if ask.get('result') else 'notice'
    if ask['state'] == 'open' and _blocked(c, busy) and LAST_TRY not in (view.get('text') or ''):
        view['text'] = (view.get('text') or '') + ' ' + LAST_TRY
    elif ask['state'] != 'open' or not _blocked(c, busy):
        view['text'] = (view.get('text') or '').replace(LAST_TRY, '').strip()
    view['buttons'] = []
    if ask['state'] == 'open' and c:
        catalogue={(c.get('action') or {}).get('entity_id'):{'friendly_name':ask.get('device_name','')}}
        if checks.action_allowed(c,catalogue) and ask.get('can_act', True):
            view['buttons'].append(dict(answer='do', **checks.button(c, ask.get('device_name', c['action']['entity_id']))))
            if checks.can_always(c):
                view['buttons'].append(dict(answer='always', label='Always do this',
                                             effect='Does this now and once each time this situation returns.'))
        view['buttons'].extend([
            dict(answer='not_now', label='Not this time' if c.get('action') else 'OK',
                 effect='Stays quiet until this situation ends.'),
            dict(answer='never', label="Don't ask again" if c.get('action') else "Don't tell me again",
                 effect='Retires this check and never asks about it again.')])
    member = storage.get_member(ask.get('answered_by')) if ask.get('answered_by') else None
    view['answered_by'] = member.get('name') if member else ask.get('answered_name')
    return view


def offer_habits(now, known_checks=None):
    """Claim each parent's offer before enqueueing; no ledger reads when idle."""
    from services import house_habits, family_digest
    candidates=[c for c in (storage.get_house_checks() if known_checks is None else known_checks)
                if c.get('source')=='habit' and not c.get('retired') and not c.get('habit_offer_complete')
                and c.get('mode') in ('ask','off') and not house_habits.touched(c)]
    if not candidates: return
    s=_settings(); hour=now.strftime('%H:%M'); a,b=s['quiet_start'],s['quiet_end']
    quiet=a<=hour<b if a<b else a!=b and (hour>=a or hour<b)
    if _halt.is_set() or _closing or _send is None or not s['enabled'] or not s['started'] or s['sensitivity']=='low' or quiet or not 9<=now.hour<20: return
    deliveries=[]
    with storage.db_lock:
        sent=dict(storage.get_app_state('house.habits.offered',{}))
        asks=storage.get_house_asks()
        parents=[m for m in _recipients() if m.get('role')=='parent']
        pending=[]
        for old in candidates:
            c=storage.get_house_check(old['id'])
            if not c or c.get('retired') or house_habits.touched(c,asks): continue
            pending.append(c)
        for member in parents:
            try: quiet_member=family_digest.in_member_quiet_hours(member,now)
            except Exception: quiet_member=False
            if quiet_member: continue
            owed=[]
            for c in pending:
                claim=sent.get(c['identity'],{})
                # Legacy timestamp claims were household-wide; never repeat them.
                if not isinstance(claim,dict) or member['id'] in claim: continue
                sent[c['identity']]={**claim,member['id']:now.isoformat()}
                owed.append(c)
            if owed: deliveries.append((member,owed))
        if deliveries: storage.set_app_state('house.habits.offered',sent)
        for c in pending:
            claim=sent.get(c['identity'],{})
            complete=not isinstance(claim,dict) or bool(parents) and all(m['id'] in claim for m in parents)
            flags=dict(habit_offer_sent=bool(claim),habit_offer_complete=complete)
            # A parent in quiet hours keeps this pending for hours: write only a change.
            if any(c.get(k,False)!=v for k,v in flags.items()): storage.update_house_check(c['id'],flags)
    for member,pending in deliveries:
        days=pending[0]['habit'].get('days') or next((x['days'] for x in pending[0]['conditions'] if x['type']=='weekday'),[])
        night=pending[0]['habit'].get('night')
        frequency=('on Monday to Friday nights' if night else 'most weekdays') if days==list(checks.WEEKDAYS[:5]) else ('on weekend nights' if night else 'most weekends') if days==list(checks.WEEKDAYS[5:]) else 'most days'
        title=pending[0]['title'].rsplit(' at ',1)[0]
        title=title[:1].lower()+title[1:]
        daily=all(not any(x['type']=='weekday' for x in c['conditions']) for c in pending)
        text=('You '+title+' around '+pending[0]['habit']['around']+' '+frequency+'. Want me to do it?' if len(pending)==1 else 'I noticed '+str(len(pending))+(' things you do most days.' if daily else ' habits.')+' Want me to take some over?')
        try: _send(member,dict(id='habit-offer',kind='habit_offer',text=text,buttons=[],url='/work?tab=learned'))
        except Exception as error: _log_once('habit-offer',member['id'],error)


def _notify(ask):
    if _send is None:
        return
    c = storage.get_house_check(ask['check_id'])
    if not c:
        return
    if ask.get('state') == 'open':
        if c.get('retired') or c.get('mode') == 'off':
            return
        current = storage.get_house_ask(ask['id'])
        if not current or current.get('state') != 'open' or not _settings()['enabled']:
            return
    for m in (_recipients() if ask.get('state') == 'open' else
              [m for m in _members() if storage.member_has_access(m)]):
        if m['id'] not in ask.get('recipients', []):
            continue
        try:
            decision = _permission(c, control_rules.Who(m['role'], m['id'], None, False)) if c.get('action') else None
            allowed = decision is None or decision.allowed or decision.needs == 'pin'
            _send(m, ask_view({**ask, 'can_act': allowed}))
            if ask.get('state') == 'open': storage.update_house_ask(ask['id'], {'question_sent': True})
        except Exception:
            log.exception('House question delivery failed')


def _make_ask(c, now, rows, w, began, reason=None, auto=False):
    action = c.get('action')
    name = (rows.get(action['entity_id'], {}).get('attributes') or {}).get('friendly_name', action['entity_id']) if action else ''
    motion = _motion(c, rows, now)
    text = c['question']
    if any(x['type'] == 'nobody_home' for x in c['conditions']):
        text += ' Every phone I can see is out.'
    minutes = max(0, int((now.timestamp() - began) / 60))
    if minutes:
        count, unit = (minutes // 60, 'hour') if minutes >= 60 else (minutes, 'minute')
        text += f" It has been like this for {count} {unit}{'s' if count != 1 else ''}."
    if motion == 'An indoor place that could not be checked':
        text += ' An indoor place could not be checked.'
    elif motion:
        text += f' {motion} detected motion since the last departure.'
    if _stuck(c, rows, now):
        text += ' The device seems stuck; please check it and choose this time.'
    if _blocked(c):
        text += ' ' + LAST_TRY
    if c.get('always_reason') and 'last try' not in c['always_reason']:
        text += ' ' + c['always_reason']
    row = dict(check_id=c['id'], opened_ts=now.timestamp(), state='answered' if auto else 'silent' if reason else 'open',
               text=text, reason=reason, result=None, auto=auto, device_name=name, question_sent=False,
               recipients=[m['id'] for m in _recipients()],
               context=dict(weekday=now.weekday(), time=now.strftime('%H:%M'),
                            home=[m for m, state in w.people.items() if state == 'home'], motion_place=motion))
    busy = _busy(c)
    with storage.db_lock:
        current = storage.get_house_check(c['id'])
        if not current or current.get('retired') or current.get('mode') == 'off' or current.get('mode', 'ask') != c.get('mode', 'ask') or not _settings()['enabled']:
            return None
        if auto and (current.get('always_by') != c.get('always_by') or _blocked(current, busy) or current.get('question_only')):
            return None
        row['id'] = storage.save_house_ask(row)
        storage.update_house_check(c['id'], {'episode': row['id']})
    return row


def _stuck(c, rows, now):
    ids = {x['entity_id'] for x in c['conditions'] if x['type'] == 'state'}
    if c.get('action'):
        ids.add(c['action']['entity_id'])
    return any(rows.get(eid, {}).get('state') in checks.MOVING and not checks.moving(
        rows[eid]['state'], _local(rows[eid].get('last_changed')), now) for eid in ids)


def _next_boundary(c, now, rows, drives=None):
    """Time and place evidence can change truth without an HA event."""
    times = []
    for condition in c['conditions']:
        kind = condition['type']
        if kind in checks._DRIVE_TYPES:
            times.extend(d.timestamp() + .000001 for d in (drives or []))
            if kind == 'drive_within':
                times.extend(d.timestamp() - condition['minutes'] * 60 for d in (drives or []))
            else:
                for day in (0, 1):
                    date = now + dt.timedelta(days=day)
                    times.extend(date.replace(hour=h, minute=0, second=0, microsecond=0, fold=0).timestamp() for h in (0, checks.NIGHT_ENDS))
        if condition['type'] == 'weekday':
            times.append(dt.datetime.combine(now.date() + dt.timedelta(days=1), dt.time()).timestamp())
        if condition['type'] == 'between':
            for day in (0, 1):
                times.extend(edge.timestamp() for edge in checks.window_bounds(condition, now + dt.timedelta(days=day)))
        if condition['type'] == 'place_empty':
            p = next((p for p in storage.get_house_places() if p['id'] == condition['place_id']), None)
            if p:
                for source in p['sources']:
                    row = rows.get(source['entity_id'], {})
                    since = _local(row.get('last_changed'))
                    if since and row.get('state') == 'off':
                        times.append(since.timestamp() + house_places.QUIET_MINUTES[source['kind']] * 60)
                for eid in p['signs']:
                    since = (_signs.get(eid) or {}).get('used')
                    if since:
                        times.append(since.timestamp() + 600)
    return min((t for t in times if t > now.timestamp()), default=None)


def tick(now=None, changed=None):
    global _first, _next_due, _last_prune, _last_pass_ts, _last_error, _unread_checks
    now = now or dt.datetime.now()
    with _pass_lock:
        if not _settings()['enabled']:
            _end_asks()
            _began.clear()
            _deadlines.clear()
            _next_due = float('inf')
            return
        selected = None if changed is None else set().union(*(_index.get(e, ()) for e in changed))
        if selected is not None and now.timestamp() >= _next_due:
            selected.update(cid for cid, stamp in _deadlines.items() if stamp <= now.timestamp())
        if selected is not None and not selected:
            return
        rows = {r['entity_id']: r for r in ha_api.get_states(ttl=60)}
        if ha_api.states_unreachable():
            _began.clear()
            _deadlines.clear()
            _next_due = float('inf')
            _first = False
            return
        _clear_devices(rows)
        w = _snapshot(now, rows)
        all_checks = storage.get_house_checks()
        if any(_needs_drives(c) for c in all_checks): w.drives = house_drives.upcoming(now)
        place_inputs = {}
        for p in storage.get_house_places():
            try:
                place_inputs[p['id']] = {x['entity_id'] for x in p['sources']}
            except (KeyError, TypeError):
                place_inputs[p['id']] = set()
        people_inputs = {m['ha_person_entity'] for m in _members() if m.get('ha_person_entity')}
        unread = set()
        for c in all_checks:
            try:
                if _needs_drives(c) and w.drives is None: unread.add(c['id'])
                inputs = {x['entity_id'] for x in c['conditions'] if 'entity_id' in x}
                for x in c['conditions']:
                    if x['type'] in ('nobody_home', 'somebody_home'): inputs.update(people_inputs)
                    if x['type'] == 'dark': inputs.add('sun.sun')
                    if x['type'] == 'place_empty':
                        inputs.update(place_inputs.get(x['place_id'], set()))
                        if not place_inputs.get(x['place_id']): unread.add(c['id'])
                if any(rows.get(eid, {}).get('state') in checks.NO_READING | {None} for eid in inputs):
                    unread.add(c['id'])
                if any(x['type'] == 'dark' for x in c['conditions']) and rows.get('sun.sun', {}).get('state') not in ('above_horizon', 'below_horizon'):
                    unread.add(c['id'])
                if any(x['type'] in ('nobody_home', 'somebody_home') for x in c['conditions']) and not people_inputs:
                    unread.add(c['id'])
            except (KeyError, TypeError, ValueError):
                unread.add(c['id'])
        _unread_checks = unread     # one swap: health() reads it from another thread
        for c in all_checks:
            try:
                _tick_check(c, now, rows, w, selected)
            except Exception as error:
                _deadlines.pop(c['id'], None)
                _log_once('check', c['id'], error)
        try: offer_habits(now, all_checks)
        except Exception as error: _log_once('habit-offers', 'pass', error)
        _first = False
        _next_due = min(_deadlines.values(), default=float('inf'))
        if _last_prune is None or now.timestamp() - _last_prune >= 3600:
            storage.prune_house_asks(now.timestamp() - 120 * 86400)
            _last_prune = now.timestamp()
        _last_pass_ts, _last_error = now.timestamp(), None


def _tick_check(c, now, rows, w, selected):
    cid = c['id']
    if c.get('mode', 'ask') == 'off' or c.get('retired'):
        _deadlines.pop(cid, None)
        _began.pop(cid, None)
        _end_asks(cid)
        return
    if selected is not None and cid not in selected:
        return
    if _busy(c) and cid in _began:
        _deadlines.pop(cid, None)
        return
    boundary = _next_boundary(c, now, rows, w.drives)
    value = _evaluate(c, w)
    moving_ids = checks.moving_ids(c, w)
    if checks.unknown_beyond_movement(c, w):
        _began.pop(cid, None)
    if moving_ids and value is not False:
        expiries = [w.since[e].timestamp() + checks.MOVE_SECONDS for e in moving_ids if w.since.get(e)]
        if boundary:
            expiries.append(boundary)
        if expiries:
            _deadlines[cid] = min(expiries)
        return
    if value is not True:
        _began.pop(cid, None)
        _deadlines.pop(cid, None)
        if boundary:
            _deadlines[cid] = boundary
        if value is False and (c.get('episode') or c.get('question_only')):
            ask = storage.get_house_ask(c.get('episode'))
            if ask and ask['state'] in ('open', 'silent'):
                storage.transition_house_ask(ask['id'], ('open', 'silent'), {'state': 'ended'})
            storage.update_house_check(cid, {'episode': None, 'question_only': False})
        return
    if cid not in _began:
        began = now.timestamp()
        if _first and all(x['type'] in ('state', 'nobody_home') for x in c['conditions']):
            ids = [x['entity_id'] for x in c['conditions'] if x['type'] == 'state']
            if any(x['type'] == 'nobody_home' for x in c['conditions']):
                ids += [m['ha_person_entity'] for m in _members() if m.get('ha_person_entity')]
            stamps = [_local(rows.get(e, {}).get('last_changed')) for e in ids]
            if stamps and all(stamps):
                began = min(began, max(s.timestamp() for s in stamps))
        _began[cid] = began
    deadline = _began[cid] + c.get('for_minutes', 0) * 60
    if now.timestamp() < deadline:
        _deadlines[cid] = min(deadline, boundary) if boundary else deadline
        return
    _deadlines.pop(cid, None)
    if boundary:
        _deadlines[cid] = boundary
    if _busy(c):
        return
    if _blocked(c) and not c.get('question_only'):
        storage.update_house_check(cid, {'question_only': True})
        c['question_only'] = True
    ask = storage.get_house_ask(c.get('episode')) if c.get('episode') else None
    if ask and ask.get('result_status') != 'done' and (
            ask.get('auto') or ask['state'] == 'answered' and ask.get('call_attempted') and not ask.get('result')):
        if not c.get('question_only'):
            storage.update_house_check(cid, {'question_only': True})
        c['question_only'] = True
        ask = None
    if ask:
        if ask['state'] == 'silent' and not _reason(c, now):
            if storage.transition_house_ask(ask['id'], ('silent',), {'state': 'open', 'reason': None}):
                _notify(storage.get_house_ask(ask['id']))
        return
    if _blocked(c):
        # One outstanding recovery question per failed device, across checks.
        recipients = {m['id'] for m in _recipients()}
        for pending in storage.get_house_asks():
            if pending['state'] != 'open' or not recipients <= set(pending.get('recipients', [])):
                continue
            peer = storage.get_house_check(pending['check_id'])
            if peer and (peer.get('action') or {}).get('entity_id') == c['action']['entity_id']:
                return
    automatic = not c.get('question_only') and c.get('mode') == 'always' and not _blocked(c) and not _stuck(c, rows, now) and _settings()['enabled'] and _settings()['started']
    who = None
    if automatic:
        member = storage.get_member(c.get('always_by'))
        who = control_rules.Who(member.get('role'), member['id'], None, True) if member else None
        decision = _permission(c, who, rows) if who else None
        if not member or member['id'] not in {m['id'] for m in _recipients()} or not checks.can_always(c) or not decision.allowed:
            transient = decision is not None and decision.message == 'Home Assistant could not answer that request.'
            if not transient:
                with storage.db_lock:
                    current = storage.get_house_check(cid)
                    if current.get('mode') != c.get('mode') or current.get('always_by') != c.get('always_by') or current.get('retired'):
                        return
                    c.update(mode='ask', always_by=None, always_reason='Automatic control is no longer permitted; please choose again.')
                    storage.update_house_check(cid, {k: c[k] for k in ('mode', 'always_by', 'always_reason')})
            automatic = False
        elif _motion(c, rows, now):
            automatic = False
    ask = _make_ask(c, now, rows, w, _began[cid], None if automatic else _reason(c, now), automatic)
    if not ask:
        return
    if automatic:
        storage.update_house_ask(ask['id'], {'answer': 'always', 'answered_by': who.member_id, 'answered_ts': now.timestamp(), 'answer_claim_ts': time.time()})
        _submit(ask['id'], who)
    elif ask['state'] == 'open':
        _notify(ask)


def _wanted(action, row):
    target = WANTED[action['service']]
    if target == 'temperature':
        return (row.get('attributes') or {}).get('temperature') == action['data']['temperature']
    accepted = {'media_player.media_pause': ('paused', 'idle', 'standby', 'off'),
                'media_player.turn_off': ('off', 'standby')}.get(action['service'], (target,))
    return str(row.get('state')).casefold() in accepted


def _end_asks(check_id=None):
    for ask in storage.get_house_asks():
        if check_id is None or ask['check_id'] == check_id:
            if storage.transition_house_ask(ask['id'], ('open', 'silent'), {'state': 'ended'}) and check_id is None:
                storage.update_house_check(ask['check_id'], {'episode': None, 'question_only': True})


def _restart_notices():
    if _send is None:
        return
    for ask in storage.get_house_asks():
        with storage.db_lock:
            current = storage.get_house_ask(ask['id'])
            if not current or not current.get('restart_notice_pending'):
                continue
            claimed = storage.transition_house_ask(ask['id'], ('failed',), {'restart_notice_pending': False})
        if claimed:
            _notify(current)


def _submit(ask_id, who):
    global _executor
    ask = storage.get_house_ask(ask_id)
    c = storage.get_house_check(ask['check_id'])
    eid = c['action']['entity_id']
    with _executor_lock:
        if _halt.is_set():
            return
        if eid in _device_queues:
            _device_queues[eid].append((ask_id, who))
            return
        _device_queues[eid] = deque([(ask_id, who)])
        try:
            if _executor is None:
                _executor = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix='house-action')
            _executor.submit(_drain_device, eid)
        except Exception:
            del _device_queues[eid]
            failed = True
        else:
            failed = False
    if failed:
        _finish(ask_id, 'not confirmed', 'The action could not be started.')


def _drain_device(eid):
    """One worker per active device; same-device waiters consume no workers."""
    while True:
        with _pass_lock:
            with _executor_lock:
                pending = _device_queues[eid]
                if not pending:
                    del _device_queues[eid]
                    _force.set()
                    _wake.set()
                    return
                ask_id, who = pending.popleft()
        try:
            _act(ask_id, who)
        except Exception:
            log.exception('House device action failed')
        finally:
            try:
                with storage.db_lock:
                    device = storage.get_house_device(eid)
                    if device and device.get('ask_id') == ask_id and device.get('in_progress'):
                        storage.save_house_device({**device, 'in_progress': False, 'blocked': True,
                                                   'unconfirmed_ts': time.time()})
            except Exception:
                log.exception('House device cleanup failed')
        if not _halt.is_set():
            try:
                ha_api.get_states(ttl=0)
            except Exception:
                log.exception('House device state refresh failed')


def _proof_decision(who):
    # Reuse the control rules' wording, including the profile path without a PIN.
    return control_rules.Decision(False, 'pin', (),
        'Enter your PIN to confirm who you are.' if (storage.get_member(who.member_id) or {}).get('pin_hash') else
        'Set a PIN in your profile to confirm who you are.')


def answer(ask_id, answer, who, now=None):
    if answer not in ('do', 'not_now', 'always', 'never'):
        return {'error': 'Unknown answer.'}
    now = now or dt.datetime.now()
    rows = {r['entity_id']: r for r in ha_api.get_states(ttl=60)}
    w = _snapshot(now, rows)
    ask = storage.get_house_ask(ask_id)
    if not ask or who.member_id not in ask.get('recipients', []) or who.member_id not in {m['id'] for m in _recipients()}:
        return {'error': 'You are not a recipient.', 'forbidden': True}
    if ask['state'] != 'open':
        return {**ask_view(ask), 'error': 'This question is no longer open.'}
    c = storage.get_house_check(ask['check_id'])
    if answer in ('do', 'always'):
        named = _catalogue(rows)
        if not checks.action_allowed(c, named) or answer == 'always' and not checks.can_always(c, named):
            return {'error': 'This action cannot be chosen.'}
        member = storage.get_member(who.member_id)
        who = control_rules.Who(member['role'], member['id'], who.place, who.proven)
        decision = _permission(c, who, rows)
        if not decision.allowed:
            return {'error': decision.message, 'needs': decision.needs, 'forbidden': True}
    if answer in ('never','always') and (c.get('importance')=='urgent' or c.get('source')=='hazard') and not who.proven:
        decision = _proof_decision(who)
        return {'error':decision.message,'needs':decision.needs,'forbidden':True}
    original = c
    busy = _busy(c)
    context = dict(weekday=now.weekday(), time=now.strftime('%H:%M'),
                   home=[mid for mid, state in w.people.items() if state == 'home'],
                   motion_place=_motion(c, rows))
    with storage.db_lock:
        # Re-read for the winning claim; no HA or service work under this lock.
        ask = storage.get_house_ask(ask_id)
        if not ask or who.member_id not in ask.get('recipients', []) or who.member_id not in {m['id'] for m in _recipients()}:
            return {'error': 'You are not a recipient.', 'forbidden': True}
        if ask['state'] != 'open':
            return {**ask_view(ask, busy), 'error': 'This question is no longer open.'}
        c = storage.get_house_check(ask['check_id'])
        if not c or c.get('retired') or c.get('mode') == 'off' or not _settings()['enabled']:
            return {'error': 'This check is stopped.'}
        if not _same(c, original):
            return {'error':'This check just changed. Look again.'}
        if not storage.transition_house_ask(ask_id, ('open',), dict(state='answered', answer=answer,
                                answered_by=who.member_id, answered_ts=now.timestamp(), answer_claim_ts=time.time(), context=context)):
            return {**ask_view(storage.get_house_ask(ask_id), busy), 'error': 'This question is no longer open.'}
        storage.update_house_check(c['id'], {'always_reason': None})
        if answer == 'always':
            storage.update_house_check(c['id'], {'mode': 'always', 'always_by': who.member_id, 'changed_by': who.member_id, 'changed_ts': now.timestamp()})
        elif answer == 'never':
            storage.update_house_check(c['id'], {'mode': 'off', 'retired': True, 'changed_by': who.member_id, 'changed_ts': now.timestamp()})
        if answer in ('never', 'not_now'):
            storage.update_house_ask(ask_id, {'result': 'This check is retired.' if answer == 'never' else 'Quiet until this situation ends.'})
    if answer in ('do', 'always'):
        _submit(ask_id, who)
    return ask_view(storage.get_house_ask(ask_id))


def _finish(ask_id, status, sentence):
    with storage.db_lock:
        storage.update_house_ask(ask_id, {'result': sentence, 'result_status': status})
        ask = storage.get_house_ask(ask_id)
        c = storage.get_house_check(ask['check_id'])
        if ask.get('call_attempted'):
            device = storage.get_house_device(c['action']['entity_id'])
            if device and device.get('ask_id') == ask_id:
                storage.save_house_device({**device, 'in_progress': False, 'blocked': status != 'done' or device['action'] != c['action'], 'unconfirmed_ts': time.time()})
    if status != 'done' or c['action']['service'] in checks.ALWAYS_TELL or ask.get('auto') and (c.get('importance') == 'urgent' or c.get('source') == 'hazard'):
        _notify(ask)


def _act(ask_id, who):
    try:
        ask = storage.get_house_ask(ask_id)
        c = storage.get_house_check(ask['check_id'])
        if _cancel_or_question(ask, c, who):
            return
        action = c['action']
        if not checks.action_allowed(c):
            return _finish(ask_id, 'refused', 'This action is no longer permitted.')
        # Service discovery may be slow. Do it before refreshing any evidence.
        domain, service = action['service'].split('.')
        available = ha_api.has_service(domain, service)
        if _cancel_or_question(ask, c, who):
            return
        if not available:
            return _finish(ask_id, 'refused', 'Home Assistant does not offer this action.')
        rows = {r['entity_id']: r for r in ha_api.get_states(ttl=60)}
        people = {m['ha_person_entity'] for m in _members() if m.get('ha_person_entity')}
        ids = _entities(c)
        ordered = sorted(ids - people - {action['entity_id']}) + sorted(ids & people) + [action['entity_id']]
        lost_indoor = False
        indoor = {source['entity_id'] for p in storage.get_house_places() if not p.get('outdoor')
                  for source in (p.get('sources') or []) if isinstance(source, dict) and 'entity_id' in source}
        for eid in ordered:
            row = ha_api.get_state_fresh(eid)
            if eid in indoor and rows.get(eid, {}).get('state') not in checks.NO_READING | {None} and (not row or row.get('state') in checks.NO_READING | {None}):
                lost_indoor = True
            rows[eid] = row or {'entity_id': eid, 'state': 'unavailable'}
        now = dt.datetime.now()
        fresh_world = _snapshot(now, rows)
        if _needs_drives(c): fresh_world.drives = house_drives.upcoming(now)
        value = _evaluate(c, fresh_world)
        if not checks.action_allowed(c, {eid:r.get('attributes',{}) for eid,r in rows.items()}):
            return _finish(ask_id, 'refused', 'This action is no longer permitted.')
        if row and not ha_api.states_unreachable():
            _clear_devices({action['entity_id']: rows[action['entity_id']]})
        if _cancel_or_question(ask, c, who):
            return
        if ha_api.states_unreachable():
            return _finish(ask_id, 'not confirmed', 'The situation cannot be confirmed.')
        if value is False:
            return _finish(ask_id, 'already over', 'The situation is over.')
        if ask.get('auto') and lost_indoor:
            return _fallback(ask, c, 'Indoor evidence could not be read; please choose this time.', keep_mode=True)
        if value is not True:
            return _finish(ask_id, 'already over' if value is False else 'not confirmed',
                           'The situation is over.' if value is False else 'The situation cannot be confirmed.')
        member = storage.get_member(who.member_id)
        if not member or member['id'] not in {m['id'] for m in _recipients()}:
            if ask.get('auto'):
                return _fallback(ask, c, 'Automatic control is no longer permitted; this person no longer has access.')
            return _finish(ask_id, 'refused', 'This person no longer has access.')
        who = control_rules.Who(member['role'], member['id'], who.place, who.proven)
        decision = _permission(c, who, rows)
        if not decision.allowed:
            if ask.get('auto'):
                return _fallback(ask, c, 'Automatic control is no longer permitted. ' + decision.message,
                                 keep_mode=decision.message == 'Home Assistant could not answer that request.')
            return _finish(ask_id, 'refused', decision.message)
        if ask.get('auto') and _motion(c, rows, now):
            return _fallback(ask, c, 'Indoor motion was detected; please choose this time.', keep_mode=True)
        if ask.get('auto') and _stuck(c, rows, now):
            return _fallback(ask, c, 'The device seems stuck; please check it and choose this time.', keep_mode=True)
        if _cancel_or_question(ask, c, who, claim=True):
            return
        ha_api.call_service(domain, service, {**action.get('data', {}), 'entity_id': action['entity_id']})
        until = clock() + (60 if domain in ('cover', 'lock', 'valve') else 5)
        while True:
            row = ha_api.get_state_fresh(action['entity_id']) or {}
            if _wanted(action, row):
                confirmed = action['data']['temperature'] if WANTED[action['service']] == 'temperature' else row.get('state')
                return _finish(ask_id, 'done', f"{ask['device_name']} is confirmed {confirmed}.")
            if _halt.is_set():
                return
            if clock() >= until:
                verb = {'close_cover': 'close', 'close_valve': 'close', 'lock': 'lock',
                        'turn_on': 'turn on', 'turn_off': 'turn off', 'media_pause': 'pause',
                        'set_temperature': 'reach the requested temperature'}.get(service, 'arm')
                return _finish(ask_id, 'did not finish', f"{ask['device_name']} did not {verb}. It is {row.get('state', 'unknown')}.")
            wait(min(0.5, max(0, until - clock())))
    except Exception:
        log.exception('House action could not be confirmed')
        if _closing or _halt.is_set():
            return
        _finish(ask_id, 'not confirmed', 'The action could not be confirmed.')


def _cancel_or_question(ask, c, who, claim=False):
    with storage.db_lock:
        c = storage.get_house_check(c['id'])
        if _halt.is_set():
            return True
        stopped = not c or c.get('retired') or c.get('mode') == 'off' or not _settings()['enabled'] or not _settings()['started']
        if stopped:
            ended = storage.transition_house_ask(ask['id'], ('answered',), {'state': 'ended', 'result': 'The action was not done. Watching is stopped for this check.'})
            storage.update_house_check(ask['check_id'], {'episode': None, 'question_only': True})
        else:
            device = storage.get_house_device(c['action']['entity_id'])
            stale_tap = claim and device and (device.get('blocked') or device.get('in_progress')) and (ask.get('answer_claim_ts') or ask.get('answered_ts') or 0) <= max(device['attempt_ts'], device.get('unconfirmed_ts', 0))
            # Before this worker claims, every in-progress row belongs to an old attempt.
            question = stale_tap or ask.get('auto') and (c.get('question_only') or c.get('mode') != 'always' or c.get('always_by') != who.member_id or _blocked(c, busy=False))
            if claim and not question:
                storage.update_house_ask(ask['id'], {'call_attempted': True, 'call_attempted_ts': time.time()})
                storage.save_house_device(dict(id=c['action']['entity_id'],
                                               action=device['action'] if device and (device.get('blocked') or device.get('in_progress')) else c['action'],
                                               attempt_ts=time.time(), blocked=False, in_progress=True, ask_id=ask['id']))
    if stopped:
        if ended:
            _notify(storage.get_house_ask(ask['id']))
        return True
    if question:
        _fallback(ask, c, LAST_TRY if _blocked(c, busy=False) else 'Please choose this time.', keep_mode=True)
        return True
    return False


def _fallback(ask, c, reason, keep_mode=False):
    with storage.db_lock:
        c = storage.get_house_check(c['id'])
        if not c or c.get('retired') or c.get('mode') == 'off' or not _settings()['enabled']:
            storage.transition_house_ask(ask['id'], ('answered',), {'state': 'ended'})
            return
        reason_silent = _reason(c, dt.datetime.now())
        if not storage.transition_house_ask(ask['id'], ('answered',), dict(
                state='silent' if reason_silent else 'open', reason=reason_silent,
                auto=False, answered_by=None, answered_ts=None, answer=None,
                question_sent=bool(ask.get('question_sent') or ask.get('answered_by') and not ask.get('auto')),
                text=ask['text'] + ' ' + reason)):
            return
        if not keep_mode:
            storage.update_house_check(c['id'], {'mode': 'ask', 'always_by': None, 'always_reason': reason})
    if not reason_silent:
        _notify(storage.get_house_ask(ask['id']))


def _same(a, b):
    """Whether a person would still be choosing about the same check; replays may move on."""
    return all(a.get(k) == b.get(k) for k in
               ('conditions', 'action', 'for_minutes', 'importance', 'source', 'mode', 'retired'))


def set_mode(check_id, mode, who, *, _retired=False, _approved=False, shown=None):
    if mode not in checks.MODES:
        return {'error': 'Unknown mode.'}
    if who.member_id not in {m['id'] for m in _recipients()}:
        return {'error': 'You do not have access.', 'forbidden': True}
    c = storage.get_house_check(check_id)
    if not c or c.get('retired'):
        return {'error': 'This check is retired or missing.'}
    if mode in ('off','always') and (c.get('importance')=='urgent' or c.get('source')=='hazard') and not who.proven:
        decision = _proof_decision(who)
        return {'error':decision.message,'needs':decision.needs,'forbidden':True}
    if mode=='always' and not _approved:
        if not checks.can_always(c, _catalogue()): return {'error':'Automatic control is not permitted.','forbidden':True}
        decision=_permission(c,who)
        if not decision.allowed: return {'error':decision.message,'needs':decision.needs,'forbidden':True}
    original=c
    with storage.db_lock:
        c = storage.get_house_check(check_id)
        if not c or c.get('retired'):
            return {'error': 'This check is retired or missing.'}
        if not _same(c, original) or shown is not None and shown != c.get('changed_ts'): return {'error':'This check just changed. Look again.'}
        if c.get('mode')==mode and not _retired:
            storage.update_house_check(check_id,{'always_reason': None, 'switched_on': mode != 'off',
                                                  'always_by': who.member_id if mode=='always' else None,
                                                  'changed_by': who.member_id, 'changed_ts': time.time()})
            return {**storage.get_house_check(check_id),'waiting':mode=='always' and _blocked(c)}
        fields = dict(mode=mode, always_by=who.member_id if mode == 'always' else None,
                      always_reason=None, switched_on=mode != 'off', changed_by=who.member_id, changed_ts=time.time())
        if c.get('mode') == 'off' and mode != 'off':
            fields.update(episode=None, question_only=True)
        if _retired:
            fields['retired'] = True
        storage.update_house_check(check_id, fields)
        if mode == 'off':
            _end_asks(check_id)
    if not _approved: reload()
    c = storage.get_house_check(check_id)
    return {**c, 'waiting': mode == 'always' and _blocked(c)}


def retire(check_id, who):
    return set_mode(check_id, 'off', who, _retired=True)


def _run():
    global _last_error
    full = 0
    while not _halt.is_set():
        try:
            _wake.clear()
            changed = set()
            try:
                while True:
                    changed.add(_feed.get_nowait()['entity_id'])
            except queue.Empty:
                pass
            now = dt.datetime.now()
            # Consume first: a reload after this clear remains set for the next pass.
            with _pass_lock:
                forced = _force.is_set()
                _force.clear()
            full_pass = forced or clock() >= full
            tick(now, None if full_pass else changed)
            if clock() >= full:
                full = clock() + 60
            with _pass_lock:
                seconds = min([max(0, full - clock())] + [max(0, t - now.timestamp()) for t in _deadlines.values()])
            _wake.wait(seconds)
        except Exception as error:
            _last_error = str(error)
            log.exception('House watcher pass failed')
            _halt.wait(5)


def _recover_unfinished(reason):
    with storage.db_lock:
        for device in storage.get_house_devices():
            if device.get('in_progress'):
                storage.save_house_device({**device, 'in_progress': False, 'blocked': True,
                                           'unconfirmed_ts': time.time()})
        for ask in storage.get_house_asks():
            if ask['state'] == 'answered' and not ask.get('result'):
                name = ask.get('device_name') or ((storage.get_house_check(ask['check_id']) or {}).get('action') or {}).get('entity_id', 'the device')
                sentence = (f'{reason}. Please check {name}.' if ask.get('call_attempted') else
                            'The action was not done. ' + reason + '.')
                storage.update_house_ask(ask['id'], {'state': 'failed', 'result': sentence, 'restart_notice_pending': True})
                storage.update_house_check(ask['check_id'], {'episode': None, 'question_only': True})
                if ask.get('call_attempted'):
                    c = storage.get_house_check(ask['check_id'])
                    if c and c.get('action') and not storage.get_house_device(c['action']['entity_id']):
                        storage.save_house_device(dict(id=c['action']['entity_id'], action=c['action'],
                                                       attempt_ts=ask.get('answered_ts') or 0, blocked=True, ask_id=ask['id']))


def start(*, app_start=False):
    global _thread, _feed, _first, _next_due, _closing
    with _lifecycle:
        if app_start: _closing=False
        if _closing: return
        if _thread and _thread.is_alive():
            return
        _recover_unfinished('Chauffeur restarted before this was confirmed')
        if not _settings()['enabled'] or ha_api.mode() == 'unconfigured':
            launch = False
        else:
            launch = True
        stop_count = _stop_count
    _restart_notices()
    with _lifecycle:
        if _closing or stop_count != _stop_count or not launch or _thread and _thread.is_alive() or not _settings()['enabled'] or ha_api.mode() == 'unconfigured':
            return
        _departure_seen.clear()
        _began.clear()
        _deadlines.clear()
        _next_due = float('inf')
        _first = True
        _signs.clear()
        _reindex()
        _halt.clear()
        if _closing:  # Shutdown began while this was getting ready.
            _halt.set()
            return
        _feed = ha_events.subscribe(wake=_wake.set)
        _thread = threading.Thread(target=_run, name='house-watch', daemon=True)
        _thread.start()


def begin_shutdown():
    global _closing
    _closing=True
    _halt.set()


def stop(*, closing=False):
    global _thread, _feed, _executor, _stop_count
    if closing: begin_shutdown()
    with _lifecycle:
        _stop_count += 1
        _halt.set()
        _wake.set()
        if _feed is not None:
            ha_events.unsubscribe(_feed)
        if _thread and _thread is not threading.current_thread():
            _thread.join()
        _thread = _feed = None
        with _executor_lock:
            executor, _executor = _executor, None
        if executor:
            executor.shutdown(wait=True)


def reload():
    if _closing: return
    if not _settings()['enabled'] or ha_api.mode() == 'unconfigured':
        with _lifecycle:
            if _settings()['enabled'] and ha_api.mode()!='unconfigured':
                return reload()
            reason = ('Watching was turned off before this was confirmed' if not _settings()['enabled'] else
                      'Home Assistant was disconnected before this was confirmed')
            stop()
            with _pass_lock:
                _recover_unfinished(reason)
                _end_asks()
        _restart_notices()
        return
    with _pass_lock:
        _reindex()
        ids = {c['id'] for c in storage.get_house_checks()}
        for cid in list(_deadlines):
            if cid not in ids:
                _deadlines.pop(cid, None)
                _began.pop(cid, None)
    start()
    with _pass_lock:
        _force.set()
    _wake.set()
