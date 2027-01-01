"""Pure evidence for lights and switches that come on and go off themselves."""
import bisect
import datetime as dt
import statistics
from functools import lru_cache
from services import house_places

DOMAINS = {'light', 'switch'}
MIN_RUNS = 3
MIN_DATES = 2
PHONE_LAG_SECONDS = 10 * 60
MIN_FINISHED_FRACTION = .60
MIN_AWAY_RATE_RATIO = .25
MAX_DEVICE_SECONDS = 30 * 60
TIMER_STEP_MINUTES = 3
TIMER_STEADY_FRACTION = .90
NO_READING = {'unknown', 'unavailable', '', 'none'}


def _runs(series, end):
    """Observed on transitions, including ones whose off edge was not seen."""
    previous, start = None, None
    result = []
    for at, state in series or []:
        if at.timestamp() > end.timestamp(): break
        state = str(state).lower()
        if state == previous: continue
        if start is not None:
            result.append((start, at if state == 'off' else None))
            start = None
        if state == 'on' and previous == 'off': start = at
        previous = state
    if start is not None: result.append((start, None))
    return result


def runs(series, end):
    return [(a, b) for a, b in _runs(series, end) if b is not None]


def empty_spans(people, start, end):
    if not people or end.timestamp() <= start.timestamp(): return []
    series = list(people.values()) if isinstance(people, dict) else list(people)
    if not series or any(not s for s in series): return []
    states = [None] * len(series)
    events = {}
    for i, values in enumerate(series):
        for at, state in values or []:
            stamp = at.timestamp()
            if stamp > end.timestamp(): break
            if stamp <= start.timestamp(): states[i] = state
            else: events.setdefault(stamp, (at, []))[1].append((i, state))
    def empty():
        return all(s is not None and str(s).lower() not in NO_READING | {'home'} for s in states)
    spans, began = [], start if empty() else None
    for _, (at, changes) in sorted(events.items()):
        for i, state in changes: states[i] = state
        if empty():
            if began is None: began = at
        elif began is not None:
            if at.timestamp() > began.timestamp(): spans.append((began, at))
            began = None
    if began is not None and end.timestamp() > began.timestamp(): spans.append((began, end))
    return Spans(spans)


def _long_unfinished(row, series, end):
    # Even the first on reading, whose real start is unknown, is a lower bound.
    began, previous, observed_start = None, None, False
    for at, state in series or []:
        if at.timestamp() > end.timestamp(): break
        if str(state).lower() == 'on':
            if began is None:
                began, observed_start = at, previous == 'off'
        else:
            if began is not None and (not observed_start or str(state).lower() != 'off') and at.timestamp()-began.timestamp() > MAX_DEVICE_SECONDS:
                return True
            began = None
        previous = str(state).lower()
    if began is not None and end.timestamp()-began.timestamp() > MAX_DEVICE_SECONDS: return True
    state = row.get('_state') or {}
    if str(row.get('state', state.get('state', ''))).lower() == 'on':
        try:
            changed = dt.datetime.fromisoformat(state['last_changed'].replace('Z', '+00:00'))
            if end.timestamp()-changed.timestamp() > MAX_DEVICE_SECONDS: return True
        except (KeyError, ValueError, TypeError): pass
    return False


class Spans(list):
    """One look's merged spans, with reusable elapsed-time indexes."""
    def __init__(self, spans):
        super().__init__(spans)
        self.starts = [a.timestamp() for a,b in self]
        self.ends = [b.timestamp() for a,b in self]
        self.windows = {}
        self.active = {}


def clip_spans(spans, start, end):
    if not isinstance(spans, Spans): spans = Spans(spans)
    lo,hi = start.timestamp(),end.timestamp()
    key = lo,hi
    if key not in spans.windows:
        first = bisect.bisect_right(spans.ends,lo)
        last = bisect.bisect_left(spans.starts,hi)
        values = list(spans[first:last])
        if values:
            values[0] = (max(values[0][0],start,key=lambda x:x.timestamp()),values[0][1])
            values[-1] = (values[-1][0],min(values[-1][1],end,key=lambda x:x.timestamp()))
        spans.windows[key] = Spans(values)
    return spans.windows[key]


@lru_cache(maxsize=4096)
def _hour_seconds(start, stop, timezone):
    # Cache only elapsed-time aggregates, never phone histories or identities.
    totals = [0]*24
    stamp = start
    while stamp < stop:
        local = dt.datetime.fromtimestamp(stamp, timezone)
        boundary = min(stop, stamp + 3600-local.minute*60-local.second-local.microsecond/1e6)
        totals[local.hour] += boundary-stamp
        stamp = boundary
    return tuple(totals)


def _active_seconds(spans, hours):
    if not hours: return 0
    key = frozenset(hours)
    if isinstance(spans,Spans) and key in spans.active: return spans.active[key]
    value = sum(sum(totals[h] for h in hours) for totals in
                (_hour_seconds(a.timestamp(),b.timestamp(),a.tzinfo) for a,b in spans))
    if isinstance(spans,Spans): spans.active[key] = value
    return value


def _away(series, spans, end):
    observed = _runs(series, end)
    if not observed: return [],0,0,0,0
    spans = clip_spans(spans, series[0][0], end) if series else []
    span_starts = spans.starts
    away, inside, away_starts = [], 0, 0
    for a,b in observed:
        stamp = a.timestamp()
        index = bisect.bisect_right(span_starts, stamp)-1
        if index < 0 or stamp >= spans.ends[index]: continue
        lo,hi = spans.starts[index],spans.ends[index]
        away_starts += 1
        if stamp < lo+PHONE_LAG_SECONDS: continue
        inside += 1
        if b is not None and b.timestamp() <= hi-PHONE_LAG_SECONDS: away.append((a,b))
    # Only hours it has started in: widening them counted daytime absence against
    # lights that run at night, and the answer changed more often.
    hours = {a.hour for a,b in observed}
    empty = _active_seconds(spans, hours)
    total = _active_seconds([(series[0][0],end)],hours) if series else 0
    other = max(0,total-empty)
    away_rate = away_starts/empty if empty else 0
    other_rate = (len(observed)-away_starts)/other if other else 0
    return away, inside, away_rate, other_rate, empty


def _timer(series, end, steady=True):
    """Set times day after day. `steady` asks it of nearly every step, which a
    person's routine fails; without it half the steps do, enough to keep a yes
    through a day somebody used the switch."""
    complete = runs(series,end)
    if len(complete) < 6: return False
    covered = set()
    if series:
        day = series[0][0].date()
        last = (end-dt.timedelta(microseconds=1)).date()
        while day <= last:
            covered.add(day)
            day += dt.timedelta(days=1)
    longest = {}
    for a,b in complete:
        if a.date() not in longest or b.timestamp()-a.timestamp() > longest[a.date()][1].timestamp()-longest[a.date()][0].timestamp():
            longest[a.date()] = (a,b)
    values = sorted(longest.values(), key=lambda pair:pair[0].timestamp())
    if len(values) < 6 or len(values) < .7*len(covered): return False
    def clock(v): return v.hour*60+v.minute+v.second/60
    def drift(a,b): return abs((clock(b)-clock(a)+720)%1440-720)
    for k in (0,1):
        steps = [drift(a[k],b[k])/max(1,(b[0].date()-a[0].date()).days) for a,b in zip(values,values[1:])]
        if statistics.median(steps) > TIMER_STEP_MINUTES: return False
        if steady and sum(v <= TIMER_STEP_MINUTES for v in steps) < TIMER_STEADY_FRACTION*len(steps): return False
    return True


def evidence_against(series, spans, end, reason):
    away, inside, rate, other_rate, empty = _away(series,spans,end)
    if inside >= MIN_RUNS and len(away)/inside < MIN_FINISHED_FRACTION: return True
    if other_rate*empty >= 6 and rate < MIN_AWAY_RATE_RATIO*other_rate: return True
    return reason == 'timer' and len({a.date() for a,b in _runs(series,end)}) >= 6 and not _timer(series,end,steady=False)


def judge(row, rows, series, people, end, spans=None):
    if row.get('domain') not in DOMAINS: return None
    complete = runs(series, end)
    durations = [b.timestamp()-a.timestamp() for a,b in complete]
    usual = round(statistics.median(durations)/60, 1) if durations else None
    device = row.get('_device_id')
    peers = [r for r in rows if device and r.get('_device_id') == device]
    camera = any(r['domain'] == 'camera' for r in peers)
    detector = bool(house_places.candidates(peers))
    long = sum(v > MAX_DEVICE_SECONDS for v in durations)
    n = len(durations)
    camera_ok = camera and (long <= (max(1,n//10) if n >= 5 else 0))
    if n < MIN_RUNS: camera_ok = camera_ok and row['domain']=='light' and not _long_unfinished(row,series,end)
    device_value = dict(reason='device', times=n, usual_minutes=usual, camera=camera)
    if camera_ok: return device_value
    if spans is None: spans = empty_spans(people,series[0][0],end) if series else []
    away, inside, rate, other_rate, empty = _away(series,spans,end)
    if (len(away) >= MIN_RUNS and len({a.date() for a,b in away}) >= MIN_DATES and
            len(away)/max(1,inside) >= MIN_FINISHED_FRACTION and rate >= MIN_AWAY_RATE_RATIO*other_rate):
        return dict(reason='away', times=len(away), phones_only=True, usual_minutes=round(statistics.median(b.timestamp()-a.timestamp() for a,b in away)/60,1))
    if _timer(series,end): return dict(reason='timer', times=n, usual_minutes=usual)
    if detector and not camera and n >= MIN_RUNS and not long: return device_value
    return None
