"""The shared, read-only projections for personal and family days."""
import logging
import re
from datetime import date, datetime, time, timedelta

from services import access, app_cards, leave_by, scope, storage

_log = logging.getLogger(__name__)

HIDDEN_DAY_MESSAGE = "That person's day isn't shared with you."


def _parent_id(event_id):
    for suffix in ('_dropoff', '_pickup'):
        if event_id.endswith(suffix):
            return event_id[:-len(suffix)]
    return event_id


_ORDER = {kind: i for i, kind in enumerate(('drive', 'ride', 'event', 'session', 'routine', 'task'))}


def _days(start, end):
    if end < start:
        raise ValueError('The end date must be on or after the start date.')
    count = (end - start).days + 1
    if count > app_cards.MAX_RANGE_DAYS:
        raise ValueError(f'A day range shows at most {app_cards.MAX_RANGE_DAYS} days.')
    return {str(start + timedelta(days=i)): [] for i in range(count)}


def _stamp(value):
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _local_stamp(value):
    stamp = _stamp(value)
    return stamp.astimezone().replace(tzinfo=None) if stamp and stamp.tzinfo else stamp


def time_label_for(value, all_day=False):
    stamp = None if all_day or not value or len(value) == 10 else _local_stamp(value)
    return leave_by.clock(stamp) if stamp else ''


def _row(kind, start, end=None, *, all_day=False, title, place='', meta='', event_id=None,
         leg_id=None, time_label='', done=False, ref=None, names=None):
    return {'kind': kind, 'start': start, 'end': end, 'all_day': all_day, 'title': title,
            'place': place, 'meta': meta, 'event_id': event_id, 'leg_id': leg_id,
            'time_label': time_label, 'start_label': time_label_for(start, all_day),
            'end_label': time_label_for(end, all_day), 'state': 'done' if done else '',
            'ref': ref, 'names': names if names is not None else []}


def _dated_rows(days, unavailable=(), *, sort_time=lambda value: value or ''):
    for rows in days.values():
        rows.sort(key=lambda r: (not r['all_day'], sort_time(r['start']), _ORDER[r['kind']]))
    return [{'date': day, 'rows': rows, **({'unavailable': True} if day in unavailable else {})}
            for day, rows in days.items()]


def _schedule_sources(days, viewer):
    """Partition the requested days between the rolling and stored past reads."""
    today = date.today()
    today_key = str(today)
    past_days = {day: rows for day, rows in days.items() if day < today_key}
    sources = []
    missing_past = set(past_days)
    if past_days:
        from main import read_past_schedule

        try:
            past = read_past_schedule(min(past_days), max(past_days))
            if isinstance(past.get('events'), list) and not past.get('error'):
                unavailable_dates = set(past.get('_unavailable_dates', ()))
                loaded = {day: rows for day, rows in past_days.items() if day not in unavailable_dates}
                if loaded:
                    sources.append((loaded, access.schedule_view(past, viewer)))
                    missing_past.difference_update(loaded)
        except Exception:
            _log.warning('Could not read the past day schedule.', exc_info=True)

    unavailable = set(missing_past)
    cached_days = {day: rows for day, rows in days.items() if day >= today_key or day in missing_past}
    if cached_days:
        try:
            cached = access.cached_schedule(viewer)
            if isinstance(cached.get('events'), list):
                sources.append((cached_days, cached))
                if max(cached_days) >= today_key:
                    # The rolling blob has no bounds. The fetch includes today
                    # and the next days_to_build - 1 days, even when empty.
                    fetch_days = int(storage.get_settings().get('days_to_build', 30))
                    last_day = str(today + timedelta(days=fetch_days - 1))
                    unavailable.update(day for day in cached_days if day > last_day)
            else:
                unavailable.update(cached_days)
        except Exception:
            _log.warning('Could not read the rolling day schedule.', exc_info=True)
            unavailable.update(cached_days)
    return sources, unavailable


def _day_time(day, value):
    try:
        return f'{day}T{time.fromisoformat(value).isoformat()}'
    except (TypeError, ValueError):
        return None


def _add_personal_rows(days, member_id, start, end, viewer):
    from services import programs

    for window in programs.practice_windows(start, end, member_id, viewer=viewer):
        day = window['date']
        if day not in days:
            continue
        begins = _day_time(day, window.get('time_start'))
        finishes = _day_time(day, window.get('time_end'))
        program_id = window.get('program_id')
        days[day].append(_row(
            'session', begins, finishes, all_day=not begins, title=window.get('title') or 'Practice',
            meta=window.get('unit_title') or '', event_id=window.get('id'),
            done=window.get('logged'), ref={'type': 'program', 'id': str(program_id)} if program_id else None))

    routines = scope.reach(viewer, 'routines')
    if start == end and (routines == scope.ALL or (routines == scope.OWN and viewer['id'] == member_id)):
        day = str(start)
        for routine in storage.routines_for_day(member_id, day):
            begins = _day_time(day, routine.get('time_of_day'))
            days[day].append(_row(
                'routine', begins, all_day=not begins, title=routine.get('title') or 'Routine',
                done=routine.get('checked'), ref={'type': 'routine', 'id': str(routine['id'])}))

    tasks = scope.reach(viewer, 'lists.kid_tasks')
    if tasks == scope.ALL or (tasks == scope.OWN and viewer['id'] == member_id):
        for task in storage.get_kid_tasks(member_id):
            day = task.get('due_date')
            if day in days and task.get('status') != 'done':
                begins = _day_time(day, task.get('due_time'))
                days[day].append(_row(
                    'task', begins, all_day=not begins, title=task.get('title') or 'School task',
                    ref={'type': 'task', 'id': str(task['id'])}))


def may_read_other_calendar(viewer):
    return scope.reach(viewer, 'calendar.events') == scope.ALL


def member_days(member_id, start: date, end: date, viewer=None) -> dict:
    """Read an inclusive range, preserving source stamps and viewer scope."""
    days = _days(start, end)
    member = storage.get_member(member_id)
    if not member:
        raise LookupError('Member not found.')

    viewer = viewer if viewer is not None else access.HOUSE
    personal = not access.is_house(viewer) and bool(viewer.get('id'))
    other_person = personal and viewer['id'] != member_id
    allowed = scope.sees_people(viewer, storage.get_all_members()) if other_person else None
    result = {'member_id': member_id, 'name': member.get('name'), 'start': str(start), 'end': str(end)}
    outside_scope = allowed is not None and member_id not in allowed
    if other_person and (outside_scope or not may_read_other_calendar(viewer)):
        return {**result, 'days': [{'date': day, 'rows': [], 'hidden': True} for day in days]}

    passenger_id, driver_id = member.get('passenger_id'), member.get('driver_id')
    passenger = next((p for p in storage.get_all_passengers() if p.get('id') == passenger_id), {}) if passenger_id else {}
    drivers = storage.get_all_drivers()
    driver = next((d for d in drivers if d.get('id') == driver_id), {}) if driver_id else {}
    linked = bool(passenger or driver)
    if not linked and allowed is not None:
        return {**result, 'days': [{'date': day, 'rows': [], 'hidden': True} for day in days]}
    # A driver's assignments can be shared even when we cannot read their personal calendar.
    drives_only = allowed is not None and not passenger
    sources, unavailable = _schedule_sources(days, viewer)
    for dated, schedule in sources:
        _add_member_schedule_rows(dated, schedule, member, viewer, scoped=other_person,
                                  drives_only=drives_only, passenger=passenger, driver=driver, drivers=drivers)
    if personal and not drives_only:
        _add_personal_rows(days, member_id, start, end, viewer)
    result_days = _dated_rows(days, unavailable)
    if drives_only:
        for day in result_days:
            day['hidden'] = True
    elif not linked and not member.get('calendar_ids'):
        for day in result_days:
            day['no_calendar'] = True
    return {**result, 'days': result_days}


def _add_member_schedule_rows(days, schedule, member, viewer, *, scoped, drives_only, passenger, driver, drivers):
    matched_rules = schedule.get('matched_rules') or {}
    contacts_reach = scope.reach(viewer, 'schedule.carpool_contacts')
    # My Day can show an outside contact when the contact facet permits it.
    assist_assignments = schedule.get('assist_assignments') or {}
    if scoped:
        schedule = scope.redact_schedule_blob(schedule, viewer)
        if contacts_reach == scope.NONE:
            assist_assignments = {}

    assignment_reach = scope.reach(viewer, 'schedule.assignment')
    can_assign = assignment_reach != scope.NONE
    passenger_id, driver_id = passenger.get('id'), driver.get('id')
    passenger_calendars = {str(c) for c in (passenger.get('calendar_ids') or [])}
    if passenger_id:
        passenger_calendars.add(str(passenger_id))
    passenger_tags = {str(t).lower() for t in (passenger.get('hashtags') or []) if t}
    calendars = set(passenger_calendars)
    calendars.update(str(c) for c in (driver.get('calendar_ids') or []))
    calendars.update(str(c) for c in (member.get('calendar_ids') or []))
    calendars.update(str(c) for c in (passenger_id, driver_id) if c)
    # My Day uses attendance recorded before calendar ids become passengers.
    driver_events = set((schedule.get('driver_events') or {}).get(driver_id) or []) if driver_id else set()
    tags = {str(t).lower() for record in (passenger, driver)
            for t in (record.get('hashtags') or []) if t}
    names = {d['id']: d.get('name') or '' for d in drivers} if can_assign else {}
    assignments = schedule.get('assignments') or {}
    if scoped and assignment_reach == scope.OWN:
        assignments = {eid: driver for eid, driver in assignments.items() if driver == viewer.get('driver_id')}
    contacts = {}
    if contacts_reach != scope.NONE and assist_assignments:
        contacts = {c['id']: c for c in (schedule.get('assist_contacts')
                    or storage.get_assist_contacts(include_inactive=True))}

    def _bound(ev, cals, tags, *, include_driver=False):
        eid = str(ev.get('id') or '')
        parent = _parent_id(eid)
        title = (ev.get('title') or '').lower()
        return bool(include_driver and eid in driver_events) \
            or bool(cals.intersection(str(c) for c in (ev.get('calendar_ids') or []))) \
            or any(t in title for t in tags) \
            or bool(passenger_id and any(
                str(passenger_id) in {str(p) for p in (r.get('passenger_ids') or [])}
                for key in {eid, parent, parent.split('_unrolled_')[0]}
                for r in (matched_rules.get(key) or []) if isinstance(r, dict)))

    def add(ev, assigned=None, *, errand=False, ride_sources=None):
        try:
            stamp = datetime.fromisoformat(ev.get('start') or '')
        except (ValueError, TypeError):
            return
        day = str(stamp.date())
        if day not in days:
            return
        eid = str(ev.get('id') or '')
        own_drive = bool(driver_id and assigned == driver_id)
        if not own_drive and not _bound(ev, calendars, tags, include_driver=True):
            return
        contact_id = assist_assignments.get(eid)
        real_driver = bool(assigned and not str(assigned).startswith('ghost_'))
        sources = ride_sources if ride_sources is not None else [ev]
        covered = any((assignments.get(source.get('id')) and not str(assignments[source['id']]).startswith('ghost_'))
                      or assist_assignments.get(source.get('id')) for source in sources)
        passenger_bound = any(_bound(source, passenger_calendars, passenger_tags) for source in sources)
        kind = 'drive' if own_drive else ('ride' if covered and passenger_bound else 'event')
        if kind == 'drive' and not can_assign:
            kind = 'ride'
        meta, time_label = '', ''
        if kind == 'drive':
            departure = leave_by.stamp_departure({'id': eid}, schedule, assigned, stamp)
            arrival = (ev.get('arrive_by') or {}).get('arrive_label') or leave_by.clock(stamp)
            time_label = (f"Leave at {departure['leave_label']}" if departure.get('leave_label')
                          else f'Arrive by {arrival}')
            meta = 'Driving'
        elif kind == 'ride':
            labels = []
            for source in sources:
                source_id = source.get('id')
                contact = contacts.get(assist_assignments.get(source_id))
                label = ((contact.get('relation_label') or contact.get('name') or '') if contact
                         else names.get(assignments.get(source_id)))
                if label and label not in labels:
                    labels.append(label)
            meta = f"Riding with {' / '.join(labels)}" if labels else 'Riding'
        leg_id = eid if ride_sources is None and (real_driver or contact_id or _parent_id(eid) != eid) else None
        days[day].append(_row(
            kind, ev.get('start'), ev.get('end'), all_day=bool(ev.get('all_day')),
            title=ev.get('title') or ('Errand' if errand else 'Event'), place=ev.get('location') or '',
            meta=meta, event_id=_parent_id(eid), leg_id=leg_id, time_label=time_label))

    groups = {}
    for ev in schedule.get('events') or []:
        if ev.get('ignored') or ev.get('trip_suppressed') or ev.get('event_type') in ('errand', 'practice'):
            continue
        groups.setdefault(_parent_id(str(ev.get('id') or '')), []).append(ev)
    for parent_id, sources in groups.items():
        own_drives = [ev for ev in sources if driver_id and assignments.get(ev.get('id')) == driver_id]
        for ev in own_drives:
            add(ev, driver_id)
        if drives_only:
            continue
        variants = sorted((ev for ev in sources if ev.get('id') != parent_id),
                          key=lambda ev: ev.get('start') or '')
        other_legs = [ev for ev in variants if not driver_id or assignments.get(ev.get('id')) != driver_id]
        if own_drives and (not passenger_id or not other_legs):
            continue
        cals, bound_tags = (passenger_calendars, passenger_tags) if own_drives else (calendars, tags)
        matched = [ev for ev in sources if _bound(ev, cals, bound_tags, include_driver=not own_drives)
                   and ev not in own_drives]
        base = next((ev for ev in matched if ev.get('id') == parent_id), None)
        if base is None:
            for ev in matched:
                add(ev, assignments.get(ev.get('id')))
        else:
            ride_legs = other_legs if own_drives else variants
            add(base, assignments.get(parent_id), ride_sources=[*ride_legs, base] if ride_legs else None)
    if drives_only:
        return
    # Errands live outside events, just as they do in build_drive_digests.
    for errand in schedule.get('scheduled_errands') or []:
        assigned = (errand.get('driver') or {}).get('id')
        if scoped and not (assignment_reach == scope.ALL
                           or (assignment_reach == scope.OWN and assigned == viewer.get('driver_id'))):
            continue
        if driver_id and assigned == driver_id:
            add({**errand, 'start': errand.get('start_time'), 'end': errand.get('end_time')}, assigned, errand=True)


def _first_name(name):
    return next(iter((name or '').split()), '')


def _family_people(members, passengers, drivers):
    """Link the records for each person before collecting their calendars."""
    linked = set()
    people = []
    for member in members:
        passenger_id, driver_id = member.get('passenger_id'), member.get('driver_id')
        linked.update((passenger_id, driver_id))
        people.append((member, passengers.get(passenger_id, {}), drivers.get(driver_id, {}), passenger_id))
    people.extend((p, p, {}, pid) for pid, p in passengers.items() if pid not in linked)
    people.extend((d, {}, d, None) for did, d in drivers.items() if did not in linked)
    return [
        (person['id'], _first_name(person.get('name')), passenger_id,
         {str(r['id']) for r in (person, passenger, driver) if r.get('id')}
         | {str(c) for r in (person, passenger, driver) for c in (r.get('calendar_ids') or [])},
         {r['name'].casefold() for r in (person, passenger, driver) if r.get('name')})
        for person, passenger, driver, passenger_id in people if person.get('name')
    ]


def calendar_event_state(event):
    """State that excludes an event from schedule listings."""
    if event.get('canceled') or event.get('cancelled') or event.get('status') in ('canceled', 'cancelled'):
        return 'cancelled'
    return next((state for state in ('suppressed', 'trip_suppressed', 'ignored') if event.get(state)), '')


def family_days(start: date, end: date, viewer=None) -> dict:
    """Fold the viewer's calendar projection by event and by visible day."""
    days = _days(start, end)
    viewer = viewer if viewer is not None else access.HOUSE
    unavailable = set()
    if scope.reach(viewer, 'calendar.events') != scope.NONE:
        sources, unavailable = _schedule_sources(days, viewer)
        for dated, schedule in sources:
            _add_family_schedule_rows(dated, schedule, viewer)
    return {'scope': 'family', 'start': str(start), 'end': str(end),
            'days': _dated_rows(days, unavailable, sort_time=lambda value: _local_stamp(value) or datetime.min)}


def _add_family_schedule_rows(days, schedule, viewer):
    rules = schedule.get('matched_rules') or {}
    schedule = scope.redact_schedule_blob(schedule, viewer)
    members = storage.get_all_members()
    passengers = {p['id']: p for p in storage.get_all_passengers()}
    drivers = {d['id']: d for d in storage.get_all_drivers() if not str(d['id']).startswith('ghost_')}
    people = _family_people(members, passengers, drivers)
    own_calendar = scope.reach(viewer, 'calendar.events') == scope.OWN
    allowed = {viewer.get('id')} if own_calendar else scope.sees_people(viewer, members)
    if allowed is not None:
        hidden_names = {alias for mid, _, _, _, aliases in people if mid not in allowed for alias in aliases}
        people = [person for person in people if person[0] in allowed]
        visible_trip_names = {alias for _, _, _, _, aliases in people for alias in aliases} - hidden_names
    assignment_reach = scope.reach(viewer, 'schedule.assignment')
    assignments = schedule.get('assignments') or {}
    grouped = {day: {} for day in days}

    for ev in schedule.get('events') or []:
        if own_calendar and not (scope.calendar_event_subjects(ev, members, passengers, rules) & allowed):
            continue
        if calendar_event_state(ev):
            continue
        begins, finishes = _local_stamp(ev.get('start')), _local_stamp(ev.get('end'))
        if not begins:
            continue
        first = begins.date()
        last = finishes.date() if finishes else first
        if finishes and finishes.time() == time.min:
            last -= timedelta(days=1)
        last = max(last, first)
        eid = str(ev.get('id') or '')
        parent = re.split(r'_(?:dropoff(?=_|$)|pickup(?=_|$)|unrolled_|slice_)', eid, maxsplit=1)[0]
        rule_passengers = {str(p) for key in dict.fromkeys((eid, _parent_id(eid), parent))
                           for rule in (rules.get(key) or []) if isinstance(rule, dict)
                           for p in (rule.get('passenger_ids') or [])}
        passenger_ids = rule_passengers | {str(p) for p in ev.get('passengers') or []}
        calendars = {str(c) for c in ev.get('calendar_ids') or []}
        attendees = ev.get('trip_attendees') or []
        trip_ids = {p for p in attendees if isinstance(p, str)}
        event_ids = calendars | trip_ids
        names = [name for _, name, pid, ids, _ in people
                 if name and (ids & event_ids or pid is not None and str(pid) in passenger_ids)]
        # Current trip slices carry resolved attendee pills. "Everyone" is the
        # global trip marker and doesn't identify a person.
        names.extend(_first_name(p.get('name')) for p in attendees if isinstance(p, dict)
                     and p.get('name') and p['name'] != 'Everyone'
                     and (allowed is None or p['name'].casefold() in visible_trip_names)
                     and not str(p.get('id', '')).startswith('ghost_'))
        driver_id = assignments.get(eid)
        show_driver = assignment_reach == scope.ALL or (
            assignment_reach == scope.OWN and driver_id == viewer.get('driver_id'))
        driver = _first_name(drivers.get(driver_id, {}).get('name')) if show_driver else ''

        for day in grouped:
            if str(first) <= day <= str(last):
                grouped[day].setdefault(parent, []).append((ev, begins, finishes, names, driver))

    for day, groups in grouped.items():
        for parent, parts in groups.items():
            event = next((ev for ev, *_ in parts if ev.get('id') == parent), parts[0][0])
            names = list(dict.fromkeys(name for _, _, _, names, _ in parts for name in names))
            driving = list(dict.fromkeys(driver for *_, driver in parts if driver))
            meta = ' · '.join(filter(None, (', '.join(names), f"{' / '.join(driving)} driving" if driving else '')))
            earliest = min(parts, key=lambda part: part[1])[0]
            latest = max(parts, key=lambda part: part[2] or datetime.min)[0]
            practice = event.get('event_type') == 'practice'
            window = (event.get('practice') or {}) if practice else {}
            program_id = window.get('program_id')
            title = re.sub(r'^(Dropoff|Pickup): ', '', event.get('title') or 'Event')
            days[day].append(_row(
                'session' if practice else 'event', earliest.get('start'), latest.get('end'),
                all_day=bool(event.get('all_day')) or event.get('event_type') == 'background_trip',
                title=title, place=event.get('location') or '', meta=meta, event_id=parent, names=names,
                done=window.get('logged'), ref={'type': 'program', 'id': str(program_id)} if program_id else None))
