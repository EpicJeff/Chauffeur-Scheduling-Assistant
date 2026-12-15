"""Small persisted start record; reconstruct today's rooms from supplied history."""
from datetime import datetime, timedelta
import threading
from services import storage

_KEY = 'twin_cleaner_runs'
_lock = threading.Lock()


def _time(value):
    try:
        result = value if isinstance(value, datetime) else datetime.fromisoformat(value.replace('Z', '+00:00'))
        return result if result.tzinfo else result.astimezone()
    except (AttributeError, TypeError, ValueError):
        return None


def record_start(eid, area_ids, at):
    now = _time(at)
    if now is None:
        raise ValueError('Choose a valid cleaning start time.')
    with _lock:
        records = storage.get_app_state(_KEY, {}) or {}
        cutoff = now - timedelta(days=7)
        kept = {robot: [r for r in rows if (t := _time(r.get('at'))) and cutoff <= t <= now]
                for robot, rows in records.items()}
        kept = {robot: rows for robot, rows in kept.items() if rows}
        kept.setdefault(eid, []).append({'at': now.isoformat(), 'areas': list(dict.fromkeys(area_ids)) if area_ids is not None else None})
        storage.set_app_state(_KEY, kept)


def rooms_today(eid, history, served_areas, now, *, last_cleaned=None, current_area=None):
    """Local day is set by `now`'s timezone; history uses HA (iso, state) rows.

    Adapter facts are supplied as optional keywords, keeping all HA reads out.
    Associate each sent request with the next run, after the previous terminal
    state; never reuse a previous run's targets for a run started elsewhere.
    """
    now = _time(now)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    out = {a: dict(state='not_yet', at=None) for a in served_areas if a}
    records = (storage.get_app_state(_KEY, {}) or {}).get(eid, [])
    records = sorted([(t, r.get('areas')) for r in records if (t := _time(r.get('at'))) and t <= now], key=lambda r: r[0])
    events = sorted([(t, state) for stamp, state in history or [] if (t := _time(stamp)) and t <= now], key=lambda r: r[0])
    opened, targets, previous_end, last_state = None, None, None, None
    for at, state in events:
        last_state = state
        if state == 'cleaning' and opened is None:
            opened, targets = at, None
            matches = [(t, areas) for t, areas in records if t <= at
                       and (previous_end is None or t > previous_end)]
            if matches:
                targets = matches[-1][1]
        elif state in ('idle', 'docked', 'returning', 'error') and opened is not None:
            if state != 'error' and midnight <= at <= now:
                areas = targets if targets is not None else (out if at - opened >= timedelta(minutes=20) else [])
                for area in areas:
                    if area in out:
                        out[area] = dict(state='done', at=at.isoformat())
            opened, targets, previous_end = None, None, at
    for area, stamp in (last_cleaned or {}).items():
        if area in out and (at := _time(stamp)) and midnight <= at <= now:
            out[area] = dict(state='done', at=stamp)
    if opened is not None and last_state == 'cleaning':
        areas = [current_area] if current_area else (targets or [])
        for area in areas:
            if area in out:
                out[area] = dict(state='now', at=None)
    return out
