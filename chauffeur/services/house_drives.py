"""Read-only, shared-house departures. Unknown is never an empty day.

The board owns merging daily rows and leave_by owns all departure arithmetic,
including home layovers, pickups, margins and today's cache-only traffic.
"""
import datetime as dt
from services import storage, home_board, leave_by, access


def _validate(schedule):
    if not isinstance(schedule, dict): raise ValueError('Invalid schedule')
    events = schedule.get('events', [])
    if not isinstance(events, list) or any(not isinstance(e, dict) or not e.get('id') or
            leave_by._parse(e.get('start')) is None for e in events):
        raise ValueError('Invalid events')
    for key in ('assignments', 'initial_edges', 'route_edges', 'final_edges'):
        if not isinstance(schedule.get(key, {}), dict): raise ValueError('Invalid schedule map')
    for key in ('initial_edges', 'route_edges', 'final_edges'):
        if any(not isinstance(rows, dict) or any(not isinstance(edge, dict) for edge in rows.values())
               for rows in schedule.get(key, {}).values()): raise ValueError('Invalid edges')


def upcoming(now):
    """Sorted unique naive local HOME departures, now through tomorrow; no IO
    except local cache reads, no network and no exceptions to the watcher.

    Drives to errands, and the next drive from home after an errand, are not
    seen: leave_by has no event for their destination.
    Private stops preserve the chain but cannot supply a departure or delay it.
    """
    try:
        now = now.replace(tzinfo=None)
        tomorrow = now.date() + dt.timedelta(days=1)
        sched = {}
        drivers = {str(d['id']) for d in storage.get_all_drivers()}
        # A row is proof the day was solved, even if its answer is empty. A
        # re-solve leaves that last stored answer in place until it finishes.
        for day in (now.date(), tomorrow):
            row = storage.get_cached_daily_schedule(day.isoformat())
            if not isinstance(row, dict) or 'schedule' not in row: return None
            _validate(row['schedule'])
            if 'events' not in row['schedule']: return None
            daily = row['schedule']
            # A quick solve saves the day without any route.
            if daily.get('draft'): return None
            for driver in drivers:
                if driver in {str(v) for v in daily.get('assignments', {}).values()} and not any(
                        daily.get(key, {}).get(driver) for key in ('initial_edges', 'route_edges', 'final_edges')):
                    return None
            # Overlapping events belong to their starting day's route, even
            # when tomorrow's solver includes them again as a first stop.
            events_by_id = {str(e['id']): e for e in daily['events']}
            def starts_today(eid):
                event = events_by_id.get(str(eid)) or events_by_id.get(leave_by._base_id(str(eid)))
                return event and leave_by._parse(event['start']).date() == day
            # Merging a row drops the edges of every event in it, so an event
            # already merged from its own day must not come in again.
            merged = {str(e['id']) for e in sched.get('events', [])}
            daily = {**daily, 'events': [e for e in daily['events'] if starts_today(e['id']) or str(e['id']) not in merged]}
            for key in ('initial_edges', 'route_edges'):
                daily[key] = {driver: {eid: edge for eid, edge in edges.items()
                              if starts_today(edge.get('to_event') if key == 'route_edges' else eid)}
                              for driver, edges in daily.get(key, {}).items()}
            sched = home_board.day_schedule(day, sched, viewer=access.HOUSE, daily=daily)
        # Shared practice reservations have neutral ids, hence no matching edge.
        # Calendar private/confidential events must not even reveal a drive.
        events = {str(e['id']): e for e in sched['events']}
        departures = set()
        candidates = [(driver, eid, None) for driver, edges in sched.get('initial_edges', {}).items() for eid in edges]
        candidates += [(driver, edge.get('to_event'), origin) for driver, edges in sched.get('route_edges', {}).items()
                       for origin, edge in edges.items() if edge.get('home_waypoint')]
        private = lambda e: str(e.get('visibility') or '').lower() in ('private', 'confidential')
        for driver, eid, origin in candidates:
            if not driver or str(driver).startswith('ghost_') or str(driver) not in drivers: continue
            event = events.get(str(eid)) or events.get(leave_by._base_id(eid))
            if not event or private(event): continue
            start = leave_by._parse(event.get('start'))
            run = leave_by.for_run(sched, driver, eid, start, from_home_only=True, live=True, now=now)
            if not run or not run.get('from_home'): continue
            depart = leave_by._parse(run.get('leave_at'))
            previous = events.get(str(origin)) or events.get(leave_by._base_id(str(origin)))
            if previous and private(previous):
                # Ask the departure owner whether the private stop's end alone
                # clamps the home departure. Never expose that delayed time.
                unconstrained = {**sched, 'events': [{**e, 'end': dt.datetime.min.isoformat()} if e is previous else e for e in sched['events']]}
                baseline = leave_by.for_run(unconstrained, driver, eid, start, from_home_only=True, live=True, now=now)
                if not baseline or baseline['leave_at'] != run['leave_at']: continue
            if depart is not None and now <= depart and depart.date() <= tomorrow:
                departures.add(depart)
        return sorted(departures)
    except Exception:
        return None
