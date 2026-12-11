"""Reconstruct the latest dock-to-dock job without HA or HTTP dependencies."""
from datetime import datetime
from math import cos, hypot, radians


def _ms(stamp):
    return datetime.fromisoformat(stamp.replace('Z', '+00:00')).timestamp() * 1000


def latest_job(history):
    job, docked = None, False
    for stamp, state in sorted(history, key=lambda row: _ms(row[0])):
        if state == 'docked':
            if job and job['end'] is None:
                job['end'] = stamp
            docked = True
        elif state == 'mowing' and docked:
            job = {'start': stamp, 'end': None}
            docked = False
    return job


def job_runs(history, positions, job):
    """Never bridge a non-mowing interval, including one with no GPS samples."""
    if not job:
        return []
    start, end = _ms(job['start']), _ms(job['end']) if job['end'] else float('inf')
    events = sorted(((_ms(t), state) for t, state in history), key=lambda row: row[0])
    intervals, opened = [], None
    for t, state in events:
        if state == 'mowing':
            if opened is None:
                opened = t
        elif opened is not None:
            intervals.append((max(start, opened), min(end, t))); opened = None
    if opened is not None:
        intervals.append((max(start, opened), end))
    samples = sorted([_ms(t), lat, lon] for t, lat, lon in positions or [])
    runs, index = [], 0
    for lo, hi in intervals:
        if hi <= lo:
            continue
        run = []
        while index < len(samples) and samples[index][0] < hi:
            p = samples[index]; index += 1
            if p[0] < lo:
                continue
            if run:
                q = run[-1]
                distance = hypot((p[1] - q[1]) * 110540,
                                 (p[2] - q[2]) * 111320 * cos(radians((p[1] + q[1]) / 2)))
                if distance < .1:
                    continue
            run.append(p)
        if run:
            runs.append(run)
    return runs
