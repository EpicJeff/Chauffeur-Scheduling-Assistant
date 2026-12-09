"""The shared, read-only events-and-drives projection for a member's days."""
from datetime import date, datetime, timedelta

from services import access, app_cards, leave_by, scope, storage


def _parent_id(event_id):
    for suffix in ('_dropoff', '_pickup'):
        if event_id.endswith(suffix):
            return event_id[:-len(suffix)]
    return event_id


def member_days(member_id, start: date, end: date, viewer=None) -> dict:
    """Read one schedule for an inclusive range, preserving its source stamps.

    `meta` is display text; identities and outside-hand labels obey the same
    facets as My Day. No private source is reloaded behind the viewer's back.
    """
    if end < start:
        raise ValueError('The end date must be on or after the start date.')
    if (end - start).days + 1 > app_cards.MAX_RANGE_DAYS:
        raise ValueError(f'A day range shows at most {app_cards.MAX_RANGE_DAYS} days.')
    member = storage.get_member(member_id)
    if not member:
        raise LookupError('Member not found.')

    schedule = access.cached_schedule(viewer if viewer is not None else access.HOUSE) or {}
    can_assign = viewer is None or scope.reach(viewer, 'schedule.assignment') != scope.NONE
    can_assist = viewer is None or scope.reach(viewer, 'schedule.carpool_contacts') != scope.NONE
    passenger_id, driver_id = member.get('passenger_id'), member.get('driver_id')
    passenger = next((p for p in storage.get_all_passengers() if p.get('id') == passenger_id), {}) if passenger_id else {}
    drivers = storage.get_all_drivers()
    driver = next((d for d in drivers if d.get('id') == driver_id), {}) if driver_id else {}
    passenger_calendars = {str(c) for c in (passenger.get('calendar_ids') or [])}
    if passenger_id:
        passenger_calendars.add(str(passenger_id))
    passenger_tags = {str(t).lower() for t in (passenger.get('hashtags') or []) if t}
    calendars = set(passenger_calendars)
    calendars.update(str(c) for c in (driver.get('calendar_ids') or []))
    calendars.update(str(c) for c in (member.get('calendar_ids') or []))
    calendars.update(str(c) for c in (passenger_id, driver_id) if c)
    tags = {str(t).lower() for record in (passenger, driver)
            for t in (record.get('hashtags') or []) if t}
    names = {d['id']: d.get('name') or '' for d in drivers} if can_assign else {}
    assignments = schedule.get('assignments') or {}
    matched_rules = schedule.get('matched_rules') or {}
    assist_assignments = schedule.get('assist_assignments') or {}
    contacts = {}
    if can_assist and assist_assignments:
        contacts = {c['id']: c for c in (schedule.get('assist_contacts')
                    or storage.get_assist_contacts(include_inactive=True))}
    days = {str(start + timedelta(days=i)): [] for i in range((end - start).days + 1)}

    def belongs(ev):
        eid = str(ev.get('id') or '')
        parent = _parent_id(eid)
        title = (ev.get('title') or '').lower()
        return bool(calendars.intersection(str(c) for c in (ev.get('calendar_ids') or []))) \
            or any(t in title for t in tags) \
            or bool(passenger_id and any(
                str(passenger_id) in {str(p) for p in (r.get('passenger_ids') or [])}
                for key in {eid, parent, parent.split('_unrolled_')[0]}
                for r in (matched_rules.get(key) or []) if isinstance(r, dict)))

    def passenger_bound(ev):
        eid = str(ev.get('id') or '')
        parent = _parent_id(eid)
        title = (ev.get('title') or '').lower()
        return bool(passenger_calendars.intersection(str(c) for c in (ev.get('calendar_ids') or []))) \
            or any(t in title for t in passenger_tags) \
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
        if not own_drive and not belongs(ev):
            return
        contact_id = assist_assignments.get(eid)
        real_driver = bool(assigned and not str(assigned).startswith('ghost_'))
        sources = ride_sources if ride_sources is not None else [ev]
        covered = any((assignments.get(source.get('id')) and not str(assignments[source['id']]).startswith('ghost_'))
                      or assist_assignments.get(source.get('id')) for source in sources)
        kind = 'drive' if own_drive else ('ride' if covered else 'event')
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
        days[day].append({'kind': kind, 'start': ev.get('start'), 'end': ev.get('end'),
                          'all_day': bool(ev.get('all_day')), 'title': ev.get('title') or ('Errand' if errand else 'Event'),
                          'place': ev.get('location') or '', 'meta': meta,
                          'event_id': _parent_id(eid),
                          'leg_id': None if ride_sources is not None else (
                              eid if real_driver or contact_id or _parent_id(eid) != eid else None),
                          'time_label': time_label})

    groups = {}
    for ev in schedule.get('events') or []:
        if ev.get('ignored') or ev.get('trip_suppressed') or ev.get('event_type') in ('errand', 'practice'):
            continue
        groups.setdefault(_parent_id(str(ev.get('id') or '')), []).append(ev)
    for parent_id, sources in groups.items():
        own_drives = [ev for ev in sources if driver_id and assignments.get(ev.get('id')) == driver_id]
        for ev in own_drives:
            add(ev, driver_id)
        variants = sorted((ev for ev in sources if ev.get('id') != parent_id),
                          key=lambda ev: ev.get('start') or '')
        other_legs = [ev for ev in variants if not driver_id or assignments.get(ev.get('id')) != driver_id]
        if own_drives and (not passenger_id or not other_legs):
            continue
        binding = passenger_bound if own_drives else belongs
        matched = [ev for ev in sources if binding(ev) and ev not in own_drives]
        base = next((ev for ev in matched if ev.get('id') == parent_id), None)
        if base is None:
            for ev in matched:
                add(ev, assignments.get(ev.get('id')))
        else:
            ride_legs = other_legs if own_drives else variants
            add(base, assignments.get(parent_id), ride_sources=[*ride_legs, base] if ride_legs else None)
    # Errands live outside events, just as they do in build_drive_digests.
    for errand in schedule.get('scheduled_errands') or []:
        assigned = (errand.get('driver') or {}).get('id')
        if driver_id and assigned == driver_id:
            add({**errand, 'start': errand.get('start_time'), 'end': errand.get('end_time')}, assigned, errand=True)
    order = {'drive': 0, 'ride': 1, 'event': 2}
    for rows in days.values():
        rows.sort(key=lambda r: (not r['all_day'], r['start'] or '', order[r['kind']]))
    return {'member_id': member_id, 'name': member.get('name'), 'start': str(start), 'end': str(end),
            'days': [{'date': day, 'rows': rows} for day, rows in days.items()]}
