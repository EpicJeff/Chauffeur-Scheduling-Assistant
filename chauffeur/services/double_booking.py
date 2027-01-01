"""Double-bookings: which event is this person going to?

Design: docs/design/double-booked.md. The
behaviour is fixed by tests/test_double_booking.py.

A RECORD is plain JSON, published as `double_bookings` on every schedule payload:

    {'key': str,            # stable for the same person + occurrences + date,
                            # unchanged by a choice
     'person_id': str, 'person_name': str,
     'date': 'YYYY-MM-DD',
     'state': 'open' | 'settled',
     'options': [{'event_id', 'title', 'start', 'end', 'location',  # iso times
                  'conflicts_with': [event_id, ...]}],              # by start
     'picked': event_id | None,
     'not_going': [event_id, ...],   # settled: where this person is not going
     'assumed': [event_id, ...]}     # open: where the schedule already leaves
                                     # them out until somebody answers

One record per person per chain of overlaps. In a chain A-B, B-C, picking A
drops only B, because C does not clash with A.

A CHOICE row is one dropped occurrence:
    {'person_id', 'picked_google_id', 'picked_date',
     'dropped_google_id', 'dropped_date', 'decided_by', 'ts'}
Keyed by the occurrence's OWN google id, never the series id, and never written
to an event config (a config on one occurrence replaces the series config).
"""


import datetime
import hashlib
import time

from services import storage
from services.optional_events import candidate_google_ids
from solver import matcher


def local_time(value):
    """Use the same household clock as schedule day bucketing (astimezone)."""
    dt = value if isinstance(value, datetime.datetime) else datetime.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    return dt.astimezone()


def local_day(value):
    return local_time(value).date().isoformat()


def same_occurrence(a, b, fields=('start', 'end', 'location')):
    for field in fields:
        left, right = a.get(field), b.get(field)
        if field in ('start', 'end'):
            try:
                if local_time(left) != local_time(right):
                    return False
            except (ValueError, TypeError):
                return False
        elif str(left or '') != str(right or ''):
            return False
    return True


def own_ids(event):
    get = event.get if isinstance(event, dict) else lambda k, d=None: getattr(event, k, d)
    series = str(get('recurring_event_id') or '')
    return [i for i in candidate_google_ids(event) if i != series]


def find(events, passengers) -> list:
    """Pure connected components of passenger conflicts, before any drops."""
    from services.ride_groups import same_group
    candidates = sorted(filter(matcher.double_booking_candidate, events), key=lambda e: (e.start, e.id))
    records = []
    for person in passengers:
        pid = str(person.id)
        attending = [e for e in candidates if pid in matcher.get_event_passenger_ids(e, passengers)]
        edges = {e.id: set() for e in attending}
        by_id = {e.id: e for e in attending}
        for i, a in enumerate(attending):
            for b in attending[i + 1:]:
                if (same_group(a, b) or a.location.strip().lower() == b.location.strip().lower()
                        or not (a.start < b.end and b.start < a.end)):
                    continue
                edges[a.id].add(b.id)
                edges[b.id].add(a.id)
        seen = set()
        for event in attending:
            if event.id in seen or not edges[event.id]:
                continue
            todo, component = [event.id], set()
            while todo:
                eid = todo.pop()
                if eid in component:
                    continue
                component.add(eid)
                todo.extend(edges[eid] - component)
            seen.update(component)
            options = [dict(event_id=e.id, title=e.title, start=e.start.isoformat(),
                            end=e.end.isoformat(), location=e.location,
                            conflicts_with=sorted(edges[e.id])) for e in attending if e.id in component]
            identity = sorted((local_day(by_id[eid].start), sorted(own_ids(by_id[eid]))) for eid in component)
            key = hashlib.sha256(repr((pid, identity)).encode()).hexdigest()[:24]
            records.append(dict(key=key, person_id=pid, person_name=person.name,
                                date=local_day(event.start), state='open', options=options,
                                picked=None, not_going=[], assumed=[]))
    return records


def _matches(e, row, side):
    return (row.get(side + '_google_id') in own_ids(e)
            and row.get(side + '_date') == local_day(e['start'] if isinstance(e, dict) else e.start))


def settle(events, passengers, choices) -> list:
    by_id = {e.id: e for e in events}
    groups = {}
    for row in choices:
        identity = (row.get('person_id'), row.get('picked_google_id'), row.get('picked_date'))
        groups.setdefault(identity, []).append(row)
    settled = []
    for rows in groups.values():
        records = find(events, passengers)
        for r in records:
            pid = r['person_id']
            owner = next(p for p in passengers if str(p.id) == pid)
            owned = {pid, *(str(c) for c in owner.calendar_ids)}
            for row in rows:
                if row.get('person_id') != pid:
                    continue
                picked = next((by_id[o['event_id']] for o in r['options']
                               if _matches(by_id[o['event_id']], row, 'picked')), None)
                dropped = next((by_id[o['event_id']] for o in r['options']
                                if _matches(by_id[o['event_id']], row, 'dropped')), None)
                if not picked or not dropped:
                    continue
                option = next(o for o in r['options'] if o['event_id'] == picked.id)
                if dropped.id not in option['conflicts_with']:
                    continue
                kept = [c for c in dropped.calendar_ids if str(c) not in owned]
                dropped.not_going = list(dict.fromkeys([*(dropped.not_going or []), pid]))
                if kept:
                    dropped.calendar_ids = kept
                else:
                    dropped.optional_decision = 'skip'
                r.update(state='settled', picked=picked.id)
                r['not_going'].append(dropped.id)
        settled.extend(r for r in records if r['state'] == 'settled')
    records = settled + find(events, passengers)
    defaults = matcher.resolve_passenger_double_bookings(events, passengers)
    for r in records:
        if r['state'] == 'open':
            r['assumed'] = [o['event_id'] for o in r['options']
                            if r['person_id'] in defaults.get(o['event_id'], [])]
    return records


STALE_MESSAGE = 'That one has already been settled, or the events have changed.'


def answer_line(record, option):
    name = record['person_name']
    day = datetime.date.fromisoformat(record['date']).strftime('%A')
    if option is None:
        return f"Undone. {name} is double-booked again on {day}."
    dropped = [o['title'] for o in record['options'] if o['event_id'] in option['conflicts_with']]
    return f"{name} is going to {option['title']}. " + ' '.join(
        f"{title} is off for {name} on {day}." for title in dropped)


def remaining_questions(record, events, passengers):
    """Re-find the unanswered graph after removing this person's declined events."""
    from models.schemas import Event, Passenger
    people = [Passenger(**p) for p in passengers]
    owner = next((p for p in people if str(p.id) == record['person_id']), None)
    if owner is None:
        owner = Passenger(id=record['person_id'], name=record['person_name'])
        people.append(owner)
    active = []
    for o in record['options']:
        if o['event_id'] in record['not_going']:
            continue
        e = dict(events[o['event_id']])
        e.update(calendar_ids=list(dict.fromkeys([*e.get('calendar_ids', []), record['person_id']])), optional_decision=None)
        active.append(Event(**e))
    return [r for r in settle(active, people, []) if r['person_id'] == record['person_id']]


def _answer(key, event_id=None, decided_by=None):
    with storage.db_lock:
        existing_cache = storage.get_cached_schedule()
        cache = existing_cache or {}
        record, events = storage.get_double_booking_context(key)
        if not record:
            return {'status': 'error', 'message': STALE_MESSAGE, 'code': 404}
        option = next((o for o in record['options'] if o['event_id'] == event_id), None)
        if event_id is not None and not option:
            return {'status': 'error', 'message': 'Event is outside this question.', 'code': 400}
        occurrences = []
        for o in record['options']:
            e = events.get(o['event_id'])
            if (not e or not own_ids(e) or e.get('canceled') or e.get('ignored')
                    or not same_occurrence(e, o)):
                return {'status': 'error', 'message': STALE_MESSAGE, 'code': 400}
            occurrences.extend((gid, local_day(e['start'])) for gid in own_ids(e))
        rows = []
        if option:
            picked = events[event_id]
            for eid in option['conflicts_with']:
                dropped = events[eid]
                rows.append(dict(person_id=record['person_id'],
                                 picked_google_id=own_ids(picked)[0], picked_date=local_day(picked['start']),
                                 dropped_google_id=own_ids(dropped)[0], dropped_date=local_day(dropped['start']),
                                 decided_by=decided_by, ts=time.time()))
        storage.replace_double_booking_choices(record['person_id'], occurrences, rows)
        record.update(state='settled' if option else 'open', picked=event_id,
                      not_going=list(option['conflicts_with']) if option else [], assumed=[])
        remaining = remaining_questions(record, events, cache.get('passengers') or storage.get_all_passengers()) if option else []
        old_options = {o['event_id'] for o in record['options']}
        cache['double_bookings'] = [r for r in cache.get('double_bookings', [])
                                   if r['key'] == key or not (
                                       r['person_id'] == record['person_id'] and
                                       {o['event_id'] for o in r['options']} < old_options)]
        cache['double_bookings'] = [record if r['key'] == key else r for r in cache.get('double_bookings', [])]
        cache['double_bookings'].extend(remaining)
        if existing_cache:
            storage.set_cached_schedule(cache)
        storage.update_double_booking_cached_record(record, remaining)
        if option:
            resolve_finding(key, 'tap', decided_by)
        return {'status': 'success', 'message': answer_line(record, option),
                'record': record, 'schedule_dirty': True}


def choose(key: str, event_id: str, decided_by: str = None) -> dict:
    return _answer(key, event_id or '', decided_by)


def undo(key: str) -> dict:
    return _answer(key)


def question_line(record):
    options = record['options']
    day = datetime.date.fromisoformat(record['date']).strftime('%A')
    def label(o):
        dt = local_time(o['start'])
        return o['title'] + ' ' + dt.strftime('%I:%M %p').lstrip('0')
    line = f"{record['person_name']} is double-booked {day}: " + ' or '.join(map(label, options)) + '?'
    if record.get('assumed'):
        going = [o['title'] for o in options if o['event_id'] not in record['assumed']]
        line += f" For now {record['person_name']} is down for " + ' and '.join(going) + '.'
    return line


def record_event_id(event: dict, record: dict):
    """Prefer this occurrence (or its split parent), per record."""
    own = str(event.get('id', '')).removesuffix('_dropoff').removesuffix('_pickup')
    ids = {o['event_id'] for o in record.get('options', [])}
    if own in ids:
        return own
    original = event.get('original_event_id')
    return original if original in ids else None


def explains_unassigned(event_id: str, cache: dict) -> bool:
    events = {str(e['id']): e for e in cache.get('events', [])}
    ev = events.get(str(event_id))
    if not ev:
        return False
    covered = set()
    for key in ('assignments', 'ghost_assignments', 'assist_assignments'):
        covered.update(eid for eid, value in (cache.get(key) or {}).items()
                       if value and value != 'unassigned')
    # A split event is covered only when every required leg is covered.
    legs = {}
    for eid, event in events.items():
        if event.get('event_type') in ('dropoff', 'pickup') and event.get('original_event_id'):
            legs.setdefault(event['original_event_id'], set()).add(eid)
    covered.update(parent for parent, ids in legs.items() if ids <= covered)
    explained = set()
    for r in cache.get('double_bookings', []):
        original_id = record_event_id(ev, r)
        # Answers reach the cache before the replacement solve. Its old
        # unassigned list can still contain the occurrence just declined.
        if r['state'] == 'settled' and original_id in (r.get('not_going') or []):
            explained.add(r['person_id'])
            continue
        if r['state'] != 'open':
            continue
        option = next((o for o in r['options'] if o['event_id'] == original_id), None)
        alternatives = (set(option['conflicts_with']) - set(r.get('assumed') or [])
                        - set(r.get('not_going') or [])) if option else set()
        if covered.intersection(alternatives):
            explained.add(r['person_id'])
    people = set(str(c) for c in ev.get('calendar_ids', []))
    passengers = cache.get('passengers') if 'passengers' in cache else storage.get_passengers()
    for p in passengers or []:
        if people.intersection(str(c) for c in p.get('calendar_ids', [])):
            people.difference_update(str(c) for c in p.get('calendar_ids', []))
            people.add(str(p['id']))
    return bool(people) and people <= explained


def visible_records(records, events):
    """Never disclose an event through the question after it was redacted."""
    visible = {str(e.get('id')): e for e in events}
    return [r for r in records if all(
        str(o['event_id']) in visible and same_occurrence(
            visible[str(o['event_id'])], o, ('title', 'location', 'start', 'end'))
        for o in r['options'])]


def resolve_finding(key, how, member_id=None):
    from services import findings
    for row in storage.get_findings():
        if (row.get('kind') == 'double_booked' and row.get('subject_id') == key
                and row.get('state') in ('open', 'in_hand')):
            findings.resolve(row['id'], how, member_id=member_id)


def reconcile_choices(payload):
    """Match questions to choices at write time, without changing the solve.

    Call under db_lock, together with the cache write. Start with each full
    chain and rebuild its remaining questions so an undo also removes stale
    descendants. Each answer removes at least one option; the work is bounded
    by the number of occurrences in those chains.
    """
    choices = storage.get_double_booking_choices()
    events = {e['id']: e for e in payload.get('events', [])}
    records = payload.get('double_bookings', [])
    option_ids = lambda r: {o['event_id'] for o in r['options']}
    pending = [r for r in records if not any(
        r['person_id'] == parent['person_id'] and option_ids(r) < option_ids(parent)
        for parent in records)]
    limit = sum(len(r['options']) for r in pending)
    reconciled, seen = [], set()
    for _ in range(limit):
        if not pending:
            break
        record, *pending = pending
        if record['key'] in seen:
            continue
        seen.add(record['key'])
        if not all(o['event_id'] in events for o in record['options']):
            reconciled.append(record)
            continue
        current = dict(record, state='open', picked=None, not_going=[])
        # Keep the stored answer order, as settle does. A later answer in
        # the remainder must not take over the original chain's Undo key.
        for row in choices:
            if row.get('person_id') != record['person_id']:
                continue
            option = next((o for o in record['options']
                           if _matches(events[o['event_id']], row, 'picked')), None)
            if not option:
                continue
            dropped = [eid for eid in option['conflicts_with'] if any(
                choice.get('person_id') == record['person_id']
                and _matches(events[option['event_id']], choice, 'picked')
                and _matches(events[eid], choice, 'dropped') for choice in choices)]
            if dropped:
                current.update(state='settled', picked=option['event_id'], not_going=dropped, assumed=[])
                pending.extend(remaining_questions(current, events, payload.get('passengers', [])))
                break
        if current['state'] == 'open' and record['state'] == 'settled':
            reopened = remaining_questions(current, events, payload.get('passengers', []))
            current['assumed'] = next((r['assumed'] for r in reopened if r['key'] == current['key']), [])
        reconciled.append(current)
    payload['double_bookings'] = reconciled
