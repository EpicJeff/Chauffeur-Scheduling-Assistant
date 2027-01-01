"""Event-driven replay of pure house checks; callers provide history and time."""
import datetime as dt
import heapq
from services import house_checks as checks, house_places as places_api

MIN_DAYS = 5


def parse(rows):
    """Sort by instant before converting to local wall time, retaining DST fold.

    datetime.fromtimestamp uses the host's local timezone, just as HA's callers
    do. Aware inputs are never sorted by their displayed hour or offset text.
    """
    result = []
    for row in rows:
        if isinstance(row, dict):
            stamp, state = row.get('last_changed') or row.get('last_updated'), row.get('state')
        elif isinstance(row, (list, tuple)) and len(row) == 2:
            stamp, state = row
        else:
            continue
        if not isinstance(state, str):
            continue
        try:
            if isinstance(stamp, str):
                stamp = dt.datetime.fromisoformat(stamp.replace('Z', '+00:00'))
            if not isinstance(stamp, dt.datetime):
                continue
            instant = stamp.timestamp()
            result.append((instant, dt.datetime.fromtimestamp(instant), state))
        except (ValueError, TypeError, OverflowError, OSError):
            continue
    result.sort(key=lambda r: r[0])
    return [(stamp, state) for _, stamp, state in result]


def replay(check, history, people, places, start, end, dark=None):
    """Walk changes and deadlines, with one latched ask per true episode.

    Coverage is the intersection of independently known inputs, even when a
    false condition would let the evaluator decide without some other input.
    Missing history is never backfilled with the first later reading.
    """
    drives_assumed = any(c['type'] in checks._DRIVE_TYPES for c in check['conditions'])
    if drives_assumed:
        check = {**check, 'conditions': [c for c in check['conditions'] if c['type'] not in checks._DRIVE_TYPES]}
    lo, hi = start.timestamp(), end.timestamp()
    if hi <= lo:
        return dict(status='untested', days=0.0, asks=[], reason='The history interval is empty.', **({'drives_assumed': True} if drives_assumed else {}))
    conditions = check['conditions']
    entity_ids = {c['entity_id'] for c in conditions if 'entity_id' in c}
    place_ids = {c['place_id'] for c in conditions if c['type'] == 'place_empty'}
    used_places = {p['id']: p for p in places if p['id'] in place_ids}
    uses_people = any(c['type'] in {'nobody_home', 'somebody_home'} for c in conditions)
    uses_dark = any(c['type'] == 'dark' for c in conditions)
    relevant = set(entity_ids)
    for p in used_places.values():
        relevant.update(s['entity_id'] for s in p['sources'])
        relevant.update(p['signs'])
    # Events use epoch seconds internally so both DST folds remain distinct.
    events = {}
    proven_ids = {eid for p in used_places.values() for eid in p.get('proven', [])}
    for group, mapping in (('entity', {e: history.get(e, []) for e in relevant}),
                           ('person', people if uses_people else {})):
        for eid, series in mapping.items():
            ordered = sorted((stamp, state.casefold()) for t, state in series
                             if (stamp := t.timestamp()) <= hi)
            if group == 'entity' and places_api.proven(ordered):
                proven_ids.add(eid)
            previous = object()
            for stamp, state in ordered:
                # Attribute-only HA history updates must not restart quiet timers.
                if state != previous:
                    events.setdefault(max(lo, stamp), []).append((stamp, group, eid, state))
                    previous = state
    times = {lo, hi, *events}
    windows = [c for c in conditions if c['type'] == 'between']
    weekdays = any(c['type'] == 'weekday' for c in conditions)
    date = start.date()
    while (windows or weekdays or drives_assumed) and date <= end.date():
        if weekdays or drives_assumed:
            midnight = dt.datetime.combine(date, dt.time()).timestamp()
            if lo <= midnight <= hi: times.add(midnight)
        for c in windows:
            for key in ('start', 'end'):
                hour, minute = map(int, c[key].split(':'))
                wall = dt.datetime.combine(date, dt.time(hour, minute))
                # Include both folds of an ambiguous local boundary.
                for fold in (0, 1):
                    stamp = wall.replace(fold=fold).timestamp()
                    if lo <= stamp <= hi:
                        times.add(stamp)
        date += dt.timedelta(days=1)
    # A clock rollback can leave a window at the transition itself, before
    # reaching either of its written edges for the second time. Likewise a
    # spring jump can cross an edge that does not exist on the local clock.
    if windows:
        cursor = lo
        offset = dt.datetime.fromtimestamp(cursor).astimezone().utcoffset()
        while cursor < hi:
            following = min(cursor + 86400, hi)
            next_offset = dt.datetime.fromtimestamp(following).astimezone().utcoffset()
            if offset != next_offset:
                left, right = cursor, following
                while right - left > 1:
                    middle = (left + right) // 2
                    if dt.datetime.fromtimestamp(middle).astimezone().utcoffset() == offset:
                        left = middle
                    else:
                        right = middle
                times.add(float(int(right)))
            cursor, offset = following, next_offset
    sun_times = set()
    if uses_dark:
        stamp = lo
        while stamp < hi:
            times.add(stamp)
            sun_times.add(stamp)
            stamp += 600
    queue = list(times)
    heapq.heapify(queue)
    scheduled = set(times)

    def schedule(stamp, now):
        if now < stamp <= hi and stamp not in scheduled:
            heapq.heappush(queue, stamp)
            scheduled.add(stamp)

    quiet = {}
    signs = set()
    for p in used_places.values():
        for source in p['sources']:
            quiet[source['entity_id']] = places_api.QUIET_MINUTES[source['kind']] * 60
        signs.update(p['signs'])
    seen, person_states, asks, missing = {}, {}, [], set()
    sign_memory, uses = {}, {}
    active, began, seconds = None, None, 0.0
    previous_time, previous_known = lo, False
    tested_dates = set()
    true_dates = set()
    duration = check.get('for_minutes', 0) * 60
    darkness = None
    def counted_date(now):
        return checks.window_bounds(windows[0], now)[0].date() if windows else now.date()

    while queue:
        stamp = heapq.heappop(queue)
        now = dt.datetime.fromtimestamp(stamp)
        if previous_known and stamp > previous_time:
            seconds += stamp - previous_time
            if drives_assumed:
                at = dt.datetime.fromtimestamp(previous_time)
                if not windows or checks._holds(windows[0], checks.World(at)):
                    day = counted_date(at)
                    if day >= start.date(): tested_dates.add(day)
            else:
                first = dt.datetime.fromtimestamp(previous_time).date()
                last = dt.datetime.fromtimestamp(stamp - 0.000001).date()
                while first <= last:
                    tested_dates.add(first)
                    first += dt.timedelta(days=1)
        for changed, group, eid, state in sorted(events.get(stamp, [])):
            if group == 'person':
                person_states[eid] = 'home' if state == 'home' else (
                    'unknown' if state.strip().lower() in checks.NO_READING else 'away')
            else:
                seen[eid] = (state, now if changed == stamp else dt.datetime.fromtimestamp(changed))
                if eid in quiet and state == 'off':
                    schedule(changed + quiet[eid], stamp)
                if eid in signs:
                    used = places_api.record_sign(sign_memory, eid, state, seen[eid][1])
                    uses[eid] = used
                    if used:
                        schedule(used.timestamp() + 600, stamp)
                if state in checks.MOVING:
                    schedule(changed + checks.MOVE_SECONDS, stamp)
        world_places = {pid: places_api.status(p, seen, now, proven_ids, uses) for pid, p in used_places.items()}
        states = {eid: seen[eid][0] for eid in entity_ids if eid in seen}
        locations = {eid: person_states.get(eid, 'unknown') for eid in people} if uses_people else {}
        if stamp in sun_times and dark is not None:
            darkness = dark(now)
        world = checks.World(now, states, locations, world_places, darkness,
                             {eid: since for eid, (_, since) in seen.items()})
        unknown = set()
        for c in conditions:
            kind = c['type']
            if kind == 'state' and (states.get(c['entity_id']) is None or
                                   states[c['entity_id']].strip().lower() in checks.NO_READING):
                unknown.add(c['entity_id'])
            elif kind in {'above', 'below'} and checks._holds(c, world) is None:
                unknown.add(c['entity_id'])
        if uses_people:
            if not locations:
                unknown.add('phone locations')
            unknown.update('phone ' + eid for eid, state in locations.items() if state == 'unknown')
        unknown.update('place ' + pid for pid in place_ids if world_places.get(pid, 'unknown') == 'unknown')
        if uses_dark and darkness is None:
            unknown.add('darkness')
        if stamp < hi:
            missing.update(unknown)
        value = checks.evaluate(check, world)
        if value is False:
            if active is not None:
                active['until'] = now.isoformat()
                active = None
            began = None
        elif value is None:
            if checks.unknown_beyond_movement(check, world) or not checks.moving_ids(check, world):
                began = None
        elif active is None:
            if began is None:
                began = stamp
            if stamp - began >= duration:
                active = dict(at=now.isoformat(), until=None)
                asks.append(active)
            else:
                schedule(began + duration, stamp)
        if drives_assumed and value is True and began is not None and stamp - began >= duration and stamp < hi and not unknown:
            true_dates.add(counted_date(now))
        previous_known, previous_time = not unknown, stamp
    days = seconds / 86400
    if days < MIN_DAYS:
        reason = ('Not enough known history for ' + ', '.join(sorted(missing or entity_ids or {'this check'})) +
                  f'; {days:.2f} days were tested, at least {MIN_DAYS} are needed.')
        status = 'untested'
    elif drives_assumed:
        status, reason = 'ready', 'It asks only before a drive.'
    elif check.get('importance') != 'urgent' and len({dt.datetime.fromisoformat(a['at']).date() for a in asks}) > len(tested_dates) / 2:
        status, reason = 'frequent', 'Would ask on more than half the days tested.'
    else:
        status, reason = 'ready', 'Enough history to test this check.'
    return dict(status=status, days=days, asks=asks, reason=reason, **({'drives_assumed': True, 'true_days': len(true_dates & tested_dates), 'tested_days': len(tested_dates)} if drives_assumed else {}))
