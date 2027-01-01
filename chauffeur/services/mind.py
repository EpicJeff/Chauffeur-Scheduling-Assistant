"""The Mind: phase-C executive loop (spec: docs/superpowers/specs/
2026-08-27-mind-executive-loop-design.md).

Boundaries are structural, not filtered: this module never imports or calls
any DM accessor (family channel only) and never touches occasion-secrecy
records. Keep it that way — tests assert on this file's source."""
import datetime
import hashlib
import json
import logging
import re
import time
import uuid
from typing import List, Optional

from services import storage, access, built_cards, coverage_options

logger = logging.getLogger(__name__)

WAKE_START_DEFAULT = '06:00'
WAKE_END_DEFAULT = '22:00'
RETENTION_DAYS = 14          # noticings; retired insights get 120d at the prune call
MAX_INSIGHTS_DEFAULT = 7
CAPS_DEFAULT = {'think': 20, 'sentinel': 400, 'promote': 50, 'handle': 30}
THINK_ATTEMPT_FLOOR_S = 300  # a due-but-erroring/unchanged think never
                             # re-attempts faster than this (promote bypasses)


def _mins(val, dflt):
    try:
        h, m = [int(x) for x in str(val or dflt).split(':')[:2]]
    except Exception:
        h, m = [int(x) for x in dflt.split(':')]
    return h * 60 + m


def in_wake_window(now: datetime.datetime, settings: dict) -> bool:
    start = _mins(settings.get('mind_wake_start'), WAKE_START_DEFAULT)
    end = _mins(settings.get('mind_wake_end'), WAKE_END_DEFAULT)
    cur = now.hour * 60 + now.minute
    if start == end:
        return True
    if start < end:
        return start <= cur < end
    return cur >= start or cur < end


def _bump_call(kind: str, cap: int) -> bool:
    """Day-keyed counter; True = allowed (and counted), False = capped."""
    day = datetime.date.today().isoformat()
    key = f'mind_calls:{day}'
    counts = dict(storage.get_app_state(key) or {})
    if int(counts.get(kind, 0)) >= cap:
        return False
    counts[kind] = int(counts.get(kind, 0)) + 1
    storage.set_app_state(key, counts)
    return True


def _fmt_ts(ts) -> str:
    try:
        return datetime.datetime.fromtimestamp(float(ts)).strftime('%a %H:%M')
    except Exception:
        return ''


def _driver_name(driver_id) -> str:
    """Same resolution family_digest.py uses: a member's driver_id first,
    then the raw drivers table, else the id itself."""
    if not driver_id:
        return 'unassigned'
    m = storage.get_member_by_driver_id(driver_id)
    if m:
        return m.get('name') or str(driver_id)
    for d in storage.get_all_drivers():
        if d.get('id') == driver_id:
            return d.get('name') or str(driver_id)
    return str(driver_id)


def _event_dt(raw):
    try:
        return datetime.datetime.fromisoformat(str(raw).replace('Z', '+00:00')).replace(tzinfo=None)
    except Exception:
        return None


def ref(prefix: str, obj_id) -> str:
    """The short tag a snapshot line carries (#e1a2b3c4 for an event, #f… a
    finding, #t… a thread) so an insight can say what it is ABOUT. Members
    go by name. These, not the model's slug, are an insight's identity."""
    value = str(obj_id or '')
    return f"#{prefix}{hashlib.sha1(value.encode()).hexdigest()[:8] if prefix == 'e' else value[:8]}"


def _string(value):
    return str(value if value is not None else '').strip()


def _person(value, members, rota=()):
    want = _string(value)
    people = [m for m in members if not m.get('system')
              and m.get('status') not in ('disabled', 'archived')]
    exact = [m for m in people if _string(m.get('id')) == want and want]
    matches = exact or [m for m in people if want and want.casefold() in
                       (_string(m.get('name')).casefold(),
                        (_string(m.get('name')).split() or [''])[0].casefold())]
    if matches:
        return matches[0] if len(matches) == 1 else None
    drivers = [d for d in rota if want and want.casefold() in
               (_string(d.get('name')).casefold(), (_string(d.get('name')).split() or [''])[0].casefold(),
                _string(d.get('driver_id')).casefold())]
    if len(drivers) != 1:
        return None
    d = drivers[0]
    if d.get('member_id'):
        return next((m for m in people if _string(m.get('id')) == _string(d['member_id'])), None)
    return {'name': d.get('name'), 'driver_id': d['driver_id']}


def _person_driver(person, rota):
    if not person or person.get('status') in ('disabled', 'archived'):
        return None
    return next((d for d in rota if
                 (_string(d.get('member_id')) and _string(d.get('member_id')) == _string(person.get('id')))
                 or (_string(person.get('driver_id')) and _string(d.get('driver_id')) == _string(person.get('driver_id')))), None)


def resolve_move(raw, events, members, rota) -> dict | None:
    """Resolve model words only against the supplied household view and roster."""
    if not isinstance(raw, dict):
        return None
    kind = _string(raw.get('type'))
    if kind not in ('assign', 'ask', 'message', 'plan', 'discuss'):
        return None
    person = _person(raw.get('person'), members, rota)
    driver = _person_driver(person, rota)
    tag = _string(raw.get('event')).lower()
    matches = [e for e in events if ref('e', e.get('id')) == tag] if tag else []
    event = matches[0] if len(matches) == 1 else None
    request, text = _string(raw.get('request')), _string(raw.get('text'))
    if kind in ('assign', 'ask', 'message') and (not person or (kind != 'assign' and not person.get('id'))):
        return None
    drive = (raw.get('drive') if isinstance(raw.get('drive'), bool) else
             asks_to_drive(request, (event or {}).get('title'), (event or {}).get('start'))) if kind == 'ask' else False
    if (tag and not event) or (kind == 'assign' and (not driver or not event)) \
            or (kind == 'ask' and ((not request and not drive) or (drive and (not event or not driver)) or
                (not drive and request_to_drive(request, members, (event or {}).get('title')) and not driver))) \
            or (kind == 'message' and not text):
        return None
    if kind == 'ask' and not drive:
        driver = None
    person, driver, event = person or {}, driver or {}, event or {}
    return {k: _string(v) for k, v in {
        'type': kind, 'person_id': person.get('id'), 'person_name': person.get('name'),
        'driver_id': driver.get('driver_id'), 'event_id': event.get('id'),
        'event_title': 'Busy' if event.get('visibility') in ('private', 'confidential') else event.get('title'),
        'event_start': event.get('start'),
        'request': request, 'text': text, 'drive': '1' if drive else ''}.items()}


_DRIVING = re.compile(r'\b(?:driv(?:e|es|ing)|rides?|pick(?:s|ing)?[\s-]*ups?|drop(?:s|ping)?[\s-]*offs?'
                      r'|cover(?:s|ing)?|(?:school|car)\s*run|carpool)\b|\btak(?:e|es|ing)\b.*\bto\b', re.I)
_DOES = (r"(?:(?:to|can|could|should|will|would|might|may)\s+)?(?:also\s+)?"
         r"(?:bring|get|driv(?:e|es|ing)|tak(?:e|es|ing)|cover(?:s|ing)?|do|does|doing|handles?|runs?|picks?|drops?)\b")
_STARTS_DRIVING = re.compile(r'^\s*(?:drive|driving|take|cover|handle|carpool|school run|pick\s*up|drop\s*off|pick|drop|bring|get|do)\b', re.I)


def asks_to_drive(request, title='', start=None) -> bool:
    """Is a yes to this request a yes to DRIVING the event? Stricter than
    `_DRIVING`, because a yes changes the schedule: "take the cake to the
    party" is not a drive, "take Thursday Soccer" is."""
    request, title = _string(request).rstrip('.!? '), _string(title).rstrip('.!? ')
    if not re.match(r'^(?:drive|take|cover|do|handle)\b', request, re.I):
        return False
    weekdays = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')
    days = re.findall(r'\b(?:' + '|'.join(weekdays) + r')\b', request.lower())
    if days and start:
        from services.double_booking import local_time
        try:
            if any(day != weekdays[local_time(start).weekday()] for day in days):
                return False
        except (ValueError, TypeError):
            return False
    if re.match(r'^take\s+(?:a ride|the carpool)\s+to\b', request, re.I):
        return False
    drive_words = r'\b(?:ride|drive|driving|pick[ -]?up|drop[ -]?off|school run|carpool)\b'
    contains_title = bool(title and re.search(r'(?<!\w)' + re.escape(title) + r'(?!\w)', request, re.I))
    if not contains_title and not re.search(drive_words, request, re.I):
        return False
    rest = re.sub(re.escape(title), ' ', request, flags=re.I) if contains_title else request
    rest = re.sub(r'^(?:drive|take|cover|do|handle)\b', ' ', rest, flags=re.I)
    rest = re.sub(drive_words, ' ', rest, flags=re.I)
    rest = re.sub(r'\b(?:' + '|'.join(weekdays) + r")(?:['\u2019]s)?\b|\b(?:the|a|to|for|on|this|next)\b", ' ', rest, flags=re.I)
    return not rest.strip()


def request_to_drive(request, members=(), title=''):
    """Does this task ask its recipient to drive, rather than carry an object?"""
    text = _string(request)
    names = [m.get('name') for m in members]
    people = re.search(_people_drive_pattern(names), text, re.I)
    if re.match(r'(?:bring|get)\b', text, re.I):
        # "Bring cleats for the drive": a later driving word belongs to the errand.
        return bool(people or re.search(r'\band\s+(?:then\s+)?driv(?:e|es|ing)\b|^get\s+ready\s+to\s+drive\b', text, re.I)
                    or title and re.match(r'get\s+' + _people_pattern(names) + r'\s+to\s+' + _DAY_WORDS
                                          + re.escape(title) + r'(?!\w)', text, re.I))
    if re.search(r'\b(?:driv(?:e|es|ing)|carpool|school run)\b', text, re.I):
        return True
    if re.search(r'\b(?:cover|take|do|handle)(?:s|ing)?\b[^.;]*\b(?:ride|pickup|pick-up|pick up|drop-off|dropoff|drop off)\b', text, re.I):
        return True
    if text.lower() in ('pickup', 'pick-up', 'drop-off', 'ride'):
        return True
    if people:
        return True
    if not title:
        return False
    event = _DAY_WORDS + re.escape(title) + r'(?!\w)'
    return bool(re.search(r'\bcover\s+' + event, text, re.I)
                or re.search(r'\b(?:do|handle)\s+' + event + _DAY_TAIL, text, re.I)
                or re.search(r'\btake\s+' + event + r'[.!? ]*$', text, re.I)
                or re.search(r"\btake\s+(?:the\s+)?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)(?:['\u2019]s)?\s+" + re.escape(title) + r'(?!\w)', text, re.I))


_DAY_WORD = (r"(?:today|tomorrow|week|(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)(?:['\u2019]s)?)")
_DAY_WORDS = r'(?:(?:the|a|this|next|on|' + _DAY_WORD + r')\s+)*'
_DAY_TAIL = r'(?:\s+(?:on|this|next|(?:at\s+)?\d{1,2}(?::\d{2})?(?:\s*[ap]\.?m\b)?|' + _DAY_WORD + r'))*\s*[.!?]*\s*$'


def _people_pattern(names, pronouns=True):
    names = {_string(n) for n in names} - {''}
    names |= {n.split()[0] for n in names}
    named = '|'.join(re.escape(n) for n in sorted(names, key=len, reverse=True)) or r'(?!)'
    person = r'(?:' + named + r")(?![\w'\u2019])"
    return (r'(?:' + person + r'(?:\s+and\s+' + person + r')*|(?:(?:the|my|our|both|all)\s+)+(?:kids|boys|girls|children)'
            r'|everyone|everybody|him|her' + (r'|them' if pronouns else '') + r')(?!\w)')


def _people_drive_pattern(names):
    people = _people_pattern(names)
    return (r'\b(?:(?:picks?|drops?)\s+' + people + r'\s+(?:up|off)\b'
            r'|(?:picks? up|drops? off)\s+' + people +
            r'|(?:tak(?:e|es|ing)|brings?|gets?|collects?)\s+' + people + r'\s+(?:home|from)\b'
            # "Bring them to school" is as likely the library books, and "get the
            # kids to" goes on to bed, or to vote: see request_to_drive.
            r'|(?:tak(?:e|es|ing)|brings?)\s+' + _people_pattern(names, False) + r'\s+to\b'
            r'|gives?\s+' + people + r'\s+a\s+(?:ride|lift)\b)')


def _names_a_drive(job, people, titles):
    """Is the thing handed to somebody a drive or an event, rather than a chore?"""
    job = _string(job)
    if any(_string(t) and re.match(_DAY_WORDS + re.escape(_string(t)) + _DAY_TAIL, job, re.I) for t in titles):
        return True
    job = re.split(r'\s(?:before|after|for|from)\s', job, maxsplit=1, flags=re.I)[0].strip()
    return bool(re.search(r'\b(?:driv(?:e|es|ing)|rides?|pick-?ups?|drop-?offs?|(?:school|car)\s*run|carpool)\b'
                          r'|\bcover(?:s|ing)?\b|\b(?:pick up|drop off|driver duty)$'
                          # "Find a driver" is not being one.
                          r'|^(?:(?:be|as)\s+)?(?:(?:the|a|' + _DAY_WORD + r')\s+)*driver$', job, re.I)
                or any(request_to_drive(job, [{'name': n} for n in people], t) for t in [*titles, '']))


def drives_nobody(text, unavailable, people=(), titles=()) -> bool:
    """True when the words make somebody in `unavailable` the DRIVER. Being
    named is not enough: "ask Dana to drive Sam" has Sam in the back seat."""
    text = _string(text)
    everyone = [*unavailable, *people]
    clauses = re.split(r'[.;]|\b(?:while|so|because|when|since|on days)\b', text, flags=re.I)
    for value in unavailable:
        if not _string(value):
            continue
        name = r'(?<!\w)' + re.escape(_string(value)) + r"(?![\w'\u2019])"
        for clause in clauses:
            match = re.search(name + r'\s+' + _DOES, clause, re.I)
            if match:
                task = clause[match.start():]
                task = re.sub(name + r'\s+', '', task, count=1, flags=re.I)
                task = re.sub(r'^(?:(?:to|can|could|should|will|would|might|may)\s+)?(?:also\s+)?', '', task, flags=re.I)
                if re.match(r'cover(?:s|ing)?\b', task, re.I) or any(request_to_drive(task, [{'name': n} for n in everyone], title) for title in [*titles, '']):
                    return True
            # A chore is assigned in the same words, so look at what is handed over.
            match = re.search(r'\b(?:assign|put)\s+' + name + r'\s+(?:to|on)\s+(.*)', clause, re.I)
            if match and _names_a_drive(match.group(1), everyone, titles):
                return True
            match = re.search(r'(.*)\b(?:assign|give|hand|move|switch|swap)\s+(.*?)\s*\bto\s+' + name, clause, re.I)
            if match and not re.search(r'\b(?:a ride (?:to|for)|a lift to)\s+' + name, clause, re.I):
                before, job = match.groups()
                if _names_a_drive(before if job.strip().lower() in ('it', 'that', 'this') else job, everyone, titles):
                    return True
    return False


def _unavailable(members, rota):
    allowed = {_string(d.get('name')).casefold() for d in rota}
    allowed_first = {name.split()[0] for name in allowed if name}
    names = [m.get('name') for m in members if not _person_driver(m, rota) and not m.get('system')]
    names += [d.get('name') for d in storage.get_all_drivers()
              if _string(d.get('id') or d.get('doc_id')) not in {r['driver_id'] for r in rota}]
    out = set()
    for value in names:
        name = _string(value)
        if not name or name.casefold() in allowed or name.casefold() in allowed_first:
            continue
        out.add(name)
        first = name.split()[0]
        if first.casefold() not in allowed_first:
            out.add(first)
    return sorted(out)


def series_key(domain, refs, events, members) -> str | None:
    """A weekly situation's stable series, local clock and people, not occurrence ids."""
    from services.double_booking import local_time
    cited = set(norm_refs(refs))
    selected = [e for e in events if ref('e', e.get('id')) in cited]
    if not selected:
        return None
    def normal(value):
        return ' '.join(_string(value).casefold().split())
    people = {normal(m.get('name')) for m in members
              if normal(m.get('name')) in cited and not m.get('system')}
    parts = set()
    by_id = {_string(e.get('id')): e for e in events}
    for e in selected:
        ids = {str(c) for c in (e.get('calendar_ids') or [])}
        for m in members:
            if not m.get('system') and ids.intersection({str(m.get('id')), str(m.get('passenger_id')),
                                                       *(str(c) for c in m.get('calendar_ids') or [])}):
                people.add(normal(m.get('name')))
        root_id = _string(e.get('original_event_id') or e.get('id')).split('_unrolled_')[0]
        root_id = re.sub(r'_(?:dropoff|pickup)$', '', root_id)
        root = by_id.get(root_id) or e
        try:
            dt = local_time(root.get('original_start') or root.get('start'))
        except (ValueError, TypeError, OverflowError):
            continue
        title = _string(root.get('title'))
        if root.get('event_type') in ('dropoff', 'pickup') or root.get('original_event_id'):
            title = re.sub(r'^(?:dropoff|pickup):\s*', '', title, flags=re.I)
        parts.add((normal(root.get('recurring_event_id') or e.get('recurring_event_id') or title),
                   dt.weekday(), dt.strftime('%H:%M')))
    if not parts:
        return None
    payload = [normal(domain), sorted(parts), sorted(people - {''})]
    return hashlib.sha1(json.dumps(payload).encode()).hexdigest()


def _matter(line, move=None):
    move = move or {}
    return 'drive' if (move.get('type') == 'assign' or (move.get('type') == 'ask' and move.get('drive') == '1')
        or _DRIVING.search(_string(line)) or re.search(r'\b(?:drivers?|no ride|covered|uncovered|unassigned|nobody assigned|nobody is free|no one is free|some(?:one|body) to take)\b', _string(line), re.I)) else 'other'


def _series_matches(item, row):
    return bool(item.get('series') and item['series'] == row.get('series'))


def _same_series(item, row):
    return bool(_series_matches(item, row) and (
        not row.get('matter') or item.get('matter') == row.get('matter')
        or item.get('slug') == row.get('slug')
        or ' '.join(_string(item.get('line')).casefold().split()) == ' '.join(_string(row.get('line')).casefold().split())))


def _holds_series(item, row):
    return bool(_series_matches(item, row)
                and not (row.get('matter') == 'other' and item.get('matter') == 'drive'))


def _snapshot_events(now):
    events = access.shared_schedule_view(storage.get_cached_schedule(), access.HOUSE).get('events') or []
    horizon = (now + datetime.timedelta(days=7)).date()
    return [dict(e, title='Busy', description='') if e.get('visibility') in ('private', 'confidential') else e
            for e in events if (dt := _event_dt(e.get('start'))) is not None
            and now.date() <= dt.date() <= horizon][:120]


def norm_refs(refs) -> list:
    return sorted({str(r).strip().lower() for r in (refs or []) if str(r).strip()})


def insight_identity(category: str, refs) -> str:
    """What an insight is about, not what it is called: the category plus a
    hash of its normalised refs. Two thinks that cite the same things under
    different slugs are the same insight; a dismissed identity stays
    dismissed whatever the model calls it next time."""
    cat = (category or 'other').strip().lower()
    digest = hashlib.sha1(json.dumps(norm_refs(refs)).encode()).hexdigest()[:12]
    return f"{cat}:{digest}"


def row_identity(row: dict) -> str:
    """Rows from before identities existed answer to their slug, so an old
    dismissal keeps holding and an old active row is found by the think that
    re-emits its slug."""
    return row.get('identity') or f"slug:{row.get('slug')}"


HELD_BACK_KINDS = ('no_refs', 'no_lever')


def _record_held_back(counts: dict):
    if not any(counts.values()):
        return
    key = f"mind_held_back:{datetime.date.today().isoformat()}"
    cur = dict(storage.get_app_state(key) or {})
    for k, n in counts.items():
        cur[k] = int(cur.get(k, 0)) + int(n)
    storage.set_app_state(key, cur)


def held_back_today() -> dict:
    """How many of today's thoughts never reached the lane because they cited
    nothing (`no_refs`) or proposed nothing (`no_lever`). Real counts, so the
    admin page can say it happened instead of the lane looking empty for no
    reason."""
    key = f"mind_held_back:{datetime.date.today().isoformat()}"
    cur = storage.get_app_state(key) or {}
    return {k: int(cur.get(k, 0)) for k in HELD_BACK_KINDS}


def snapshot(now: datetime.datetime = None, events=None) -> str:
    """One compact text block of family state. Sections are independent:
    a provider that raises contributes nothing and never sinks the rest."""
    now = now or datetime.datetime.now()
    parts = [f"SNAPSHOT {now.strftime('%A %Y-%m-%d %H:%M')}"]

    def section(title, fn):
        try:
            body = fn()
        except Exception as e:
            logger.warning(f"[mind] snapshot section {title} failed: {e}")
            return
        if body:
            parts.append(f"## {title}\n{body}")

    def _calendar():
        sched = access.shared_schedule_view(storage.get_cached_schedule(), access.HOUSE)
        calendar_events = _snapshot_events(now) if events is None else events
        assignments = dict(sched.get('assignments') or {})
        # Ghost assignments are outside hands covering a ride — merged the
        # way family_digest.py:64 does, so a covered event never reads as
        # unassigned here.
        assignments.update(sched.get('ghost_assignments') or {})
        horizon = (now + datetime.timedelta(days=7)).date()
        # calendar_ids -> member name, so an event's attendees read as people
        # rather than opaque calendar ids (members own calendar_ids now).
        cal_owner = {}
        for m in storage.get_all_members():
            for cid in (m.get('calendar_ids') or []):
                cal_owner[str(cid)] = m.get('name') or str(cid)
        lines = []
        for e in calendar_events:
            dt = _event_dt(e.get('start'))
            if dt is None or not (now.date() <= dt.date() <= horizon):
                continue
            attendees = [cal_owner.get(str(c), str(c)) for c in (e.get('calendar_ids') or [])]
            d_id = assignments.get(e.get('id'))
            if not d_id:
                driver = 'unassigned'
            elif str(d_id).startswith('ghost_'):
                driver = 'covered (outside hand)'
            else:
                driver = _driver_name(d_id)
            lines.append(f"- {dt.strftime('%Y-%m-%d %H:%M')} "
                         f"{e.get('title') or '?'} [{', '.join(attendees)}] "
                         f"driver: {driver} {ref('e', e.get('id'))}")
        return '\n'.join(lines[:120])

    def _findings():
        from services import findings as _f
        return '\n'.join(f"- ({r.get('severity')}) {r.get('line')} "
                         f"{ref('f', r.get('id'))}"
                         for r in _f.open_findings()[:30])

    def _family_chat():
        fam = storage.get_family_channel()
        if not fam:
            return ''
        since = float(storage.get_app_state('mind_chat_snapshot_ts') or 0) \
            or (time.time() - 86400)
        msgs = storage.get_channel_messages(fam['id'], after_ts=since, limit=80)
        # Real ChatMessage rows carry body/sender_member_id (models/schemas.py
        # ChatMessage) — never text/member_id.
        return '\n'.join(f"- [{_fmt_ts(m.get('ts'))}] {m.get('sender_member_id')}: "
                         f"{m.get('body') or ''}" for m in msgs
                         if (m.get('body') or '').strip())

    def _shopping():
        from services import shopping as _shop
        rows = _shop.lists_needing_a_trip(min_items=1) or []
        lines = []
        for r in rows:
            lst = r.get('list') or {}
            reason = 'a deadline item' if r.get('because') == 'deadline' else \
                f"{r.get('open_count', '?')} items waiting"
            lines.append(f"- list {lst.get('name') or lst.get('id')}: {reason}")
        return '\n'.join(lines)

    def _cars():
        from services import cars as _cars
        lines = []
        for car in _cars_list():
            lv = _cars.car_levels(car) or {}
            lines.append(f"- {car.get('name')}: {lv}")
        return '\n'.join(lines)

    def _fmt_day(ts):
        try:
            return datetime.datetime.fromtimestamp(float(ts)).strftime('%a %m-%d')
        except Exception:
            return '?'

    def _noticings():
        rows = storage.get_mind_noticings(consumed=False)
        return '\n'.join(f"- [{_fmt_day(r.get('ts'))}] [{r.get('source')}] "
                         f"{r.get('line')}" for r in rows[:40])

    def _own_insights():
        rows = storage.get_mind_insights()
        lines = []
        for r in rows[-30:]:
            if r['state'] == 'active' and \
                    (r.get('snoozed_until') or 0) > time.time():
                until = datetime.datetime.fromtimestamp(
                    r['snoozed_until']).strftime('%m-%d')
                tag = f"active, snoozed until {until}"
            elif r['state'] == 'in_hand':
                n = sum(1 for s in (r.get('plan_json') or {}).get('steps') or []
                        if s.get('status') == 'open')
                tag = f"in hand, {n} open steps"
            elif r['state'] == 'active':
                tag = 'active'
            else:
                tag = f"{r['state']}/{r.get('outcome')}"
            about = ', '.join(r.get('refs') or [])
            lines.append(f"- [{tag}] [{_fmt_day(r.get('created_ts'))}] "
                         f"({r.get('category')}) {r.get('line')}"
                         f"{(' — about: ' + about) if about else ''}")
        return '\n'.join(lines)

    def _vitals():
        from services import vitals as _v
        return _v.snapshot_section(now)

    def _threads():
        from services import threads as _th
        rows = _th.stalled(today=now.date()) or []
        # Open-but-not-stalled threads still matter (a stalled one is the
        # loudest signal, not the only one worth showing).
        stalled_ids = {r['id'] for r in rows}
        rows = rows + [t for t in storage.get_threads(include_closed=False)
                       if t['id'] not in stalled_ids]
        rows = [t for t in rows if access.record_visible('thread', t, access.HOUSE)]
        lines = []
        for t in rows[:40]:
            owner = storage.get_member(t.get('owner_member_id') or '') or {}
            reason = t.get('stall_reason')
            tag = f" [{reason}]" if reason else ''
            next_action = t.get('next_action') or 'no next action set'
            lines.append(f"- {t.get('title') or '?'} (owner: "
                         f"{owner.get('name') or 'unassigned'}) — {next_action}"
                         f"{tag} {ref('t', t.get('id'))}")
        return '\n'.join(lines)

    section('FAMILY VITALS (against this family\'s own baseline — never '
            'another family, never another person)', _vitals)
    section('CALENDAR NEXT 7 DAYS', _calendar)
    section('WHO CAN DRIVE', lambda: ', '.join(
        next((m.get('name') for m in storage.get_all_members() if m.get('id') == d.get('member_id')), d['name'])
        for d in coverage_options.rota())
            + '\nNobody else may be given or asked to take a drive.')
    section('OPEN FINDINGS (already watched — do not repeat these)', _findings)
    section('FAMILY CHANNEL (spoken in the living room)', _family_chat)
    section('SHOPPING LISTS', _shopping)
    section('CARS', _cars)
    section('OPEN THREADS (open loops with people outside the family)', _threads)
    section('FRESH NOTICINGS', _noticings)
    section('YOUR OWN INSIGHTS AND HOW THE FAMILY REACTED', _own_insights)
    return '\n\n'.join(parts)


def _cars_list() -> list:
    """The family's cars, same filter cars.run_sweep uses (cars.py:350-351)."""
    from services import cars as _cars
    return [c for c in storage.get_all_cars()
            if not c.get('is_disabled') and _cars.has_telemetry(c)]


_TS_NOISE = re.compile(r'\b\d{1,2}:\d{2}\b')

# Only SLOW state decides "has anything changed". The Mind's own sections
# (noticings, prior insights) change on every think, and chat is consumed as
# it is read — hashing those would make the skip never fire. Chat still
# triggers thinks, but through noticings, which deep_think checks separately.
_HASH_SECTIONS = ('CALENDAR NEXT 7 DAYS', 'OPEN FINDINGS', 'SHOPPING LISTS',
                  'CARS', 'FAMILY VITALS', 'OPEN THREADS', 'WHO CAN DRIVE')


def snapshot_hash(text: str) -> str:
    """Hash of the slow-state sections only, clock noise stripped."""
    keep = []
    for block in text.split('\n\n'):
        title = block.splitlines()[0].lstrip('# ').strip() if block else ''
        if any(title.startswith(s) for s in _HASH_SECTIONS):
            keep.append(block)
    return hashlib.sha256(_TS_NOISE.sub('', '\n\n'.join(keep))
                          .encode('utf-8')).hexdigest()


def visible_insights(viewer: Optional[dict],
                     now: datetime.datetime = None) -> List[dict]:
    """Server-side lane. Snoozed rows are silent until their wake date;
    in-hand rows appear only while a step is due — as work, not as the
    restated observation. Sensitivity gate unchanged: no identity (wall
    panel) or non-parent identity never receives a sensitive row."""
    now = now or datetime.datetime.now()
    rows = [r for r in storage.get_mind_insights(state='active')
            if (r.get('snoozed_until') or 0) <= now.timestamp()]
    for r in storage.get_mind_insights(state='in_hand'):
        due = steps_due(r, now.date())
        if due:
            rows.append({**r, 'due_step_count': len(due)})
    if not viewer or access.is_house(viewer) or viewer.get('role') not in ('parent', 'adult'):
        rows = [{k: v for k, v in r.items() if k != 'card'} for r in rows]
    if viewer and not access.is_house(viewer) and viewer.get('role') in ('parent',):
        return rows
    return [r for r in rows if r.get('sensitivity') != 'sensitive']


# --- Handle it: on-demand proposal for one insight ------------------------

def _agent_request(prompt: str, actor: dict) -> dict:
    """Indirection so tests stub one attribute. The live path is the same
    agent stack chat uses — its tools build and validate the proposal payload
    (the suggestion funnel in chat_actions.py rides the identical rail).

    `propose_only=True` is load-bearing, not a hint: the router refuses every
    acting tool before dispatch on this flag (see PROPOSE_ONLY_TOOLS), so a
    Mind tap can only ever come back with a proposal card or an honest note.
    Without it "Do it" would SEND the DM the moment the step was bound, leave
    the step open, and send it again on the next tap — the per-step approval
    promise, undone. Both Mind callers (bind_step and the legacy propose_fix)
    go through here so neither can be fixed and the other forgotten."""
    from services.agent_router import process_agent_request
    return process_agent_request(prompt, source='family', acting_member=actor,
                                 style_member=None,
                                 propose_only=True, proven=False)


def _refused_driver_card(card):
    """A generated proposal must obey the same rota as a direct typed move."""
    pid = card.get('proposal_id')
    proposal = storage.get_action_proposal(pid) if pid else None
    if not proposal or proposal.get('action_type') != 'reassign_driver':
        return None
    args = proposal.get('payload') or proposal.get('args') or {}
    name = _string(args.get('driver_name')) if isinstance(args, dict) else ''
    rota = coverage_options.rota()
    driver = _person_driver(_person(name, storage.get_all_members(include_archived=True), rota), rota)
    if driver:
        if name != driver['name']:
            fields = {'payload': {**args, 'driver_name': driver['name']}}
            # The name may be written in full already, in lower case, or belong
            # to the event ("Jordan's recital"), which keeps its own name.
            said = '|'.join(re.escape(n) for n in (driver['name'], name if name != name.lower() else name.title()))
            def reword(text):
                return re.sub(r'(?<!\w)(?:' + said + r")(?![\w]|['\u2019]\w)", lambda _: driver['name'], text)
            for key in ('title', 'summary'):
                if isinstance(proposal.get(key), str) and name:
                    fields[key] = reword(proposal[key])
            storage.update_action_proposal(pid, fields)
            # Keep any already prepared words aligned with the canonical payload.
            for key in ('title', 'summary'):
                if isinstance(card.get(key), str) and name:
                    card[key] = reword(card[key])
        return None
    storage.update_action_proposal(pid, {'status': 'dismissed'})
    return {'status': 'no_move', 'note': f'{name or "That person"} is not on the driving rota.'}


def propose_fix(insight_id: str, actor: dict = None,
                now: datetime.datetime = None) -> dict:
    """Ask the agent for ONE concrete move on an insight. Attaches
    {proposal_id, summary} to the insight when the agent produces a card;
    an honest no-move otherwise. Never executes anything — the approve tap
    stays a separate, human act."""
    now = now or datetime.datetime.now()
    rows = [r for r in storage.get_mind_insights() if r['id'] == insight_id]
    if not rows or rows[0].get('state') != 'active':
        return {'status': 'not_found'}
    row = rows[0]
    existing = row.get('proposal_json') or {}
    if existing.get('proposal_id') and (storage.get_action_proposal(existing['proposal_id']) or {}).get('status') not in ('dismissed', 'failed'):
        return {'status': 'proposed', 'proposal_id': existing['proposal_id'],
                'summary': existing.get('summary') or ''}
    settings = storage.get_settings() or {}
    from services import model_pools as _mp
    if not _mp.has_credentials(settings):
        return {'status': 'no_key'}
    cap = int(settings.get('mind_cap_handle', CAPS_DEFAULT['handle']))
    if not _bump_call('handle', cap):
        return {'status': 'capped'}
    prompt = (f"Today is {now.strftime('%A %Y-%m-%d')}. You noticed this about "
              f"the family: \"{row.get('line')}\""
              + (f" ({row.get('detail')})" if row.get('detail') else '')
              + ". Propose exactly ONE concrete action that would resolve it, "
                "as a proposal a parent approves with one tap. If no schedule "
                "or household action genuinely helps, say so plainly instead "
                "of forcing one.")
    try:
        res = _agent_request(prompt, actor) or {}
    except Exception as e:
        logger.warning(f"[mind] propose_fix agent run failed: {e}")
        return {'status': 'error'}
    card = res.get('card') or {}
    refused = _refused_driver_card(card)
    if refused:
        return refused
    if card.get('proposal_id'):
        pj = {'proposal_id': card['proposal_id'],
              'summary': card.get('title') or res.get('message') or 'proposed action'}
        storage.update_mind_insight(insight_id, {'proposal_json': pj})
        return {'status': 'proposed', **pj}
    return {'status': 'no_move', 'note': res.get('message') or ''}


# --- Make a plan: an insight terminates in steps, not a shrug --------------
# The capability menu is a hand-written paragraph, not 99 tool schemas: the
# planner writes SENTENCES, and each tool sentence is bound lazily through
# the same agent rail chat uses, at that step's own Approve tap.

MAX_PLAN_STEPS = 5
DEFAULT_STEP_DUE_DAYS = 3

PLAN_SYSTEM = (
    "Only names in WHO CAN DRIVE may be given or asked to take a drive. "
    "You are Argyle, a family home's mind, turning ONE observation into a "
    "short plan. Each step is exactly one of:\n"
    "- kind 'tool': one sentence a household assistant can do with its own "
    "abilities: research a question on the web (reading real pages), create "
    "or advance a thread (an open loop with someone outside the family — a "
    "school, vendor, sitter, coach), send a message to the family channel, "
    "DM a member, announce to a room, add a household or kid task, request "
    "ride coverage, propose a schedule change (assign a driver, move or "
    "cancel an event), open a negotiation over a crowded day, propose a "
    "practice program for a member, or add shopping items.\n"
    "- kind 'human': something only a family member can do in the real "
    "world (a phone call, a signup, a decision, a conversation). Give it an "
    "'owner' (a family member's name) and keep it honest — the app only "
    "tracks it.\n"
    "Rules: 2-5 steps, ordered so earlier steps inform later ones; EVERY "
    "step gets a 'due' date YYYY-MM-DD; prefer the smallest plan that "
    "genuinely resolves the observation; if nothing would truly help, "
    "return an empty list rather than busywork. Return STRICT JSON: "
    '{"steps": [{"kind": "tool|human", "text": "one sentence", '
    '"owner": "name (human steps)", "due": "YYYY-MM-DD"}]}'
)


def _parse_steps(raw, members, now: datetime.datetime, titles=None) -> list:
    """Clamp what the model returned into the step shape every later tap
    trusts. Unknown kind becomes 'human' (a step that can never execute is
    the safe misread); a missing/bad due gets today+3 so no plan can sit
    invisible forever; an unknown owner stays unresolved, never invented.

    Every field is str()-coerced before it is stripped: a model that answers
    `"due": 20260904` or a text as a number is a bad plan, not a 500 with the
    day's cap already spent."""
    by_id = {str(m.get('id')): m for m in members}
    by_name = {(m.get('name') or '').strip().lower(): m for m in members}
    # Archived people are not family here, but the model may still know a name.
    rota = coverage_options.rota()
    unavailable = _unavailable(storage.get_all_members(include_archived=True), rota)
    titles = [*(titles or []), '']
    out = []
    for item in (raw or []):
        if len(out) >= MAX_PLAN_STEPS:
            break
        if not isinstance(item, dict):
            continue
        text = str(item.get('text') or '').strip()
        if not text:
            continue
        kind = item.get('kind') if item.get('kind') in ('tool', 'human') else 'human'
        want = str(item.get('owner') or '').strip()
        m = by_id.get(want) or by_name.get(want.lower())
        owner = {_string(want).casefold(), _string((m or {}).get('name')).casefold()} - {''}
        if drives_nobody(text, unavailable, [n.get('name') for n in members], titles) or (
                any(request_to_drive(text, members, title) for title in titles) and _STARTS_DRIVING.search(text)
                and (not _person_driver(m, rota) if m else bool(owner & {n.casefold() for n in unavailable}))):
            continue
        due = str(item.get('due') or '').strip()
        try:
            # Re-emit what parsed, so an ISO variant the model happened to
            # pick (20260904, 2026-W36-5) is stored as the YYYY-MM-DD every
            # other reader and every rendered "by …" line expects.
            due = datetime.date.fromisoformat(due).isoformat()
        except ValueError:
            due = (now.date()
                   + datetime.timedelta(days=DEFAULT_STEP_DUE_DAYS)).isoformat()
        out.append({'id': uuid.uuid4().hex, 'kind': kind, 'text': text,
                    'owner_member_id': m.get('id') if m else None,
                    'owner_name': (m.get('name') or '') if m else '',
                    'due': due, 'status': 'open', 'proposal_json': None})
    return out


def make_plan(insight_id: str, actor: dict = None,
              now: datetime.datetime = None) -> dict:
    """One heavy call turns an insight into ordered steps and parks the row
    in_hand. Nothing executes — binding and approval are separate taps."""
    now = now or datetime.datetime.now()
    rows = [r for r in storage.get_mind_insights() if r['id'] == insight_id]
    if not rows or rows[0].get('state') not in ('active', 'in_hand'):
        return {'status': 'not_found'}
    row = rows[0]
    if (row.get('plan_json') or {}).get('steps'):
        return {'status': 'planned', 'plan': row['plan_json']}
    settings = storage.get_settings() or {}
    from services import model_pools as _mp
    api_key = _mp.credentials('heavy', settings)[1]
    if not api_key:
        return {'status': 'no_key'}
    cap = int(settings.get('mind_cap_handle', CAPS_DEFAULT['handle']))
    if not _bump_call('handle', cap):
        return {'status': 'capped'}
    members = [m for m in storage.get_all_members() if not m.get('system')]
    roster = ', '.join(f"{m.get('name')} ({m.get('role')})" for m in members)
    prompt = (f"Today is {now.strftime('%A %Y-%m-%d')}.\nFamily: {roster}\n\n"
              f"Observation: {row.get('line')}"
              + (f"\nDetail: {row.get('detail')}" if row.get('detail') else '')
              + (f"\nYour instinct was: {row.get('approach')}"
                 if row.get('approach') else '')
              + "\n\n" + snapshot(now))
    res = _pool_call('heavy', api_key, PLAN_SYSTEM, prompt,
                     timeout_s=90, gemma_timeout_s=180)
    if not isinstance(res, dict) or res.get('error'):
        logger.warning(f"[mind] make_plan failed: {res}")
        return {'status': 'error'}
    titles = [e.get('title') for e in _snapshot_events(now) if ref('e', e.get('id')) in norm_refs(row.get('refs'))]
    steps = _parse_steps(res.get('steps'), members, now, titles)
    if not steps:
        return {'status': 'no_plan'}
    plan = {'created_ts': time.time(), 'steps': steps}
    storage.update_mind_insight(insight_id, {'plan_json': plan,
                                             'state': 'in_hand'})
    _touched_insight(insight_id)
    return {'status': 'planned', 'plan': plan}


def bind_step(insight_id: str, step_id: str, actor: dict = None,
              now: datetime.datetime = None) -> dict:
    """Turn ONE open tool step's sentence into a real proposal via the same
    agent rail chat uses. Attaches to the step; never executes — the approve
    tap stays a separate human act. A no-card answer (research results, an
    honest can't) is kept on the step as `note` for the family to read."""
    now = now or datetime.datetime.now()
    rows = [r for r in storage.get_mind_insights() if r['id'] == insight_id]
    if not rows:
        return {'status': 'not_found'}
    row = rows[0]
    plan = row.get('plan_json') or {}
    step = next((s for s in plan.get('steps') or [] if s.get('id') == step_id),
                None)
    if not step or step.get('kind') != 'tool' or step.get('status') != 'open':
        return {'status': 'not_found'}
    bound = (step.get('proposal_json') or {}).get('proposal_id')
    # A proposal dismissed or failed elsewhere leads nowhere: line it up again.
    if bound and (storage.get_action_proposal(bound) or {}).get('status') not in ('dismissed', 'failed'):
        return {'status': 'proposed', **step['proposal_json']}
    settings = storage.get_settings() or {}
    from services import model_pools as _mp
    if not _mp.has_credentials(settings):
        return {'status': 'no_key'}
    cap = int(settings.get('mind_cap_handle', CAPS_DEFAULT['handle']))
    if not _bump_call('handle', cap):
        return {'status': 'capped'}
    prompt = (f"Today is {now.strftime('%A %Y-%m-%d')}. You are handling this "
              f"observation about the family: \"{row.get('line')}\". The plan "
              f"step to do RIGHT NOW is: \"{step['text']}\". Line up exactly "
              "this step: put it in front of a parent as a proposal, or read "
              "what it asks you to find out. If it genuinely can't be done "
              "that way, say so plainly instead of forcing something else.")
    try:
        res = _agent_request(prompt, actor) or {}
    except Exception as e:
        logger.warning(f"[mind] bind_step agent run failed: {e}")
        return {'status': 'error'}
    card = res.get('card') or {}
    refused = _refused_driver_card(card)
    if refused:
        return refused
    if card.get('proposal_id'):
        attach = {'proposal_id': card['proposal_id'],
                  'summary': (card.get('title') or res.get('message')
                              or 'proposed action')}
        _write_step(insight_id, step_id, {'proposal_json': attach})
        return {'status': 'proposed', **attach}
    note = res.get('message') or ''
    if note:
        _write_step(insight_id, step_id, {'note': note})
    return {'status': 'no_move', 'note': note}


def _write_step(insight_id: str, step_id: str, patch: dict) -> bool:
    """Merge `patch` onto ONE step of the plan as it stands on disk right now.

    The row read at the top of `bind_step` is minutes stale by the time the
    agent answers — a family that skipped another step, or closed the last
    one, did so in that window. Writing the whole remembered plan back would
    erase them; this re-reads under the lock and touches one step's keys.
    A step that vanished or closed meanwhile is simply not written."""
    def _apply(fresh):
        plan = fresh.get('plan_json') or {}
        s = next((x for x in plan.get('steps') or []
                  if x.get('id') == step_id), None)
        if not s or s.get('status') != 'open':
            return None
        s.update(patch)
        return {'plan_json': plan}
    return storage.mutate_mind_insight(insight_id, _apply)


def close_step(insight_id: str, step_id: str, status: str) -> dict:
    """Mark one open step done|skipped. When the last open step closes, the
    insight retires: any done => acted, all skipped => dismissed — so the
    graduation math hears the family's real answer.

    Read, decide and write happen inside one `mutate_mind_insight` so the
    retirement math is done on the plan as it stands, not on a copy taken
    before some other tap (a bind finishing, a second Skip) changed it."""
    if status not in ('done', 'skipped'):
        return {'status': 'bad_status'}
    out = {}

    def _apply(row):
        plan = row.get('plan_json') or {}
        steps = plan.get('steps') or []
        step = next((s for s in steps if s.get('id') == step_id), None)
        if not step or step.get('status') != 'open':
            return None
        step['status'] = status
        fields = {'plan_json': plan}
        if all(s.get('status') != 'open' for s in steps):
            outcome = 'acted' if any(s.get('status') == 'done' for s in steps) \
                else 'dismissed'
            fields.update({'state': 'retired', 'outcome': outcome,
                           'resolved_ts': time.time()})
        out['plan'] = plan
        out['insight_state'] = fields.get('state', row.get('state'))
        return fields

    if not storage.mutate_mind_insight(insight_id, _apply):
        return {'status': 'not_found'}
    _touched_insight(insight_id)
    return {'status': 'success', **out}


def _touched_insight(insight_id: str) -> None:
    """The situations layer writes the row's rev and asks for a status note
    (spec 2026-10-09-situations-design §1). Lazy import: situations imports
    this module for visible_insights."""
    from services import situations as _sit
    _sit.touched('insight', insight_id)


def steps_due(row: dict, today: datetime.date = None) -> list:
    """Open steps whose due date has arrived. An unparseable due counts as
    due — a step must never be able to hide behind a garbled date."""
    today = today or datetime.date.today()
    out = []
    for s in (row.get('plan_json') or {}).get('steps') or []:
        if s.get('status') != 'open':
            continue
        try:
            if datetime.date.fromisoformat(s.get('due') or '') <= today:
                out.append(s)
        except ValueError:
            out.append(s)
    return out


GRADUATION_MIN_RESOLVED = 10
GRADUATION_MIN_ACT_RATE = 0.60


def category_counters() -> dict:
    """Per-category counts for the admin lane. Task 11 fills this in."""
    out = {}
    for r in storage.get_mind_insights(state='retired'):
        cat = r.get('category') or 'other'
        bucket = out.setdefault(cat, {'acted': 0, 'dismissed': 0, 'expired': 0})
        if r.get('outcome') in bucket:
            bucket[r['outcome']] += 1
    return out


def graduation_candidates() -> list:
    """Categories worth promoting out of the lane. Task 11 fills this in."""
    settings = storage.get_settings() or {}
    already = set(settings.get('mind_direct_categories') or [])
    out = []
    for cat, c in category_counters().items():
        if cat in already:
            continue
        resolved = c['acted'] + c['dismissed'] + c['expired']
        answered = c['acted'] + c['dismissed']
        if resolved >= GRADUATION_MIN_RESOLVED and answered \
                and c['acted'] / answered >= GRADUATION_MIN_ACT_RATE:
            out.append({'category': cat, 'resolved': resolved,
                        'act_rate': round(c['acted'] / answered, 2)})
    return sorted(out, key=lambda x: -x['act_rate'])


# --- Sentinel: coalesced deltas -> one gemma call -> noticings -------------

SENTINEL_SYSTEM = (
    "You are Argyle, the quiet ear of a family's home assistant. You are shown "
    "only what CHANGED since your last look: new family-channel messages "
    "(spoken openly, as in the living room), calendar changes, new findings, "
    "shopping changes. Note anything the house should remember or act on: a "
    "need said out loud, a new conflict, something unusual. Return STRICT JSON: "
    '{"noticings": [{"line": "<one short sentence>", '
    '"source": "chat|calendar|findings|supply", "urgency": "low|high"}]} '
    "Return {\"noticings\": []} when nothing matters. Never invent facts."
)


def _pool_call(tier, api_key, system, prompt, **kw):
    """Indirection so tests stub one attribute."""
    from services import model_pools
    return model_pools.call_pool_json(tier, api_key, system, prompt, **kw)


def _gather_deltas(now: datetime.datetime) -> list:
    deltas = []

    # Chat: new family-channel messages past the watermark.
    fam = storage.get_family_channel()
    if fam:
        wm = float(storage.get_app_state('mind_chat_watermark') or 0)
        msgs = storage.get_channel_messages(fam['id'], after_ts=wm, limit=40)
        if msgs:
            storage.set_app_state('mind_chat_watermark', max(m['ts'] for m in msgs))
            for m in msgs:
                # body/sender_member_id: the real ChatMessage field names.
                if (m.get('body') or '').strip():
                    deltas.append(f"[chat] {m.get('sender_member_id')}: {m['body']}")

    # Calendar: id -> {title, fp} map diffed against the stored one. Same real
    # cached-schedule shape snapshot()'s _calendar() reads: events carry
    # id/title/start/end, and the driver for an event lives in the separate
    # assignments map keyed by event id (not on the event itself). Ghost
    # assignments merge in (family_digest.py:64) so an outside hand covering
    # a ride fingerprints as covered, not unassigned. Titles ride along so
    # the delta lines the sentinel reads name the event, not an opaque id —
    # and a removed event still names itself from the stored value.
    raw = storage.get_cached_schedule() or {}
    sched = access.shared_schedule_view(raw, access.HOUSE)
    assignments = dict(sched.get('assignments') or {})
    assignments.update(sched.get('ghost_assignments') or {})
    # Only FUTURE events are diffed. The cache is a rolling forward window,
    # so a past event leaving it is time passing, not a removal — without
    # this filter every morning's expiry reads as "removed from the
    # calendar" and the Mind invents cancellations out of history.
    today_iso = now.date().isoformat()
    cur = {str(e.get('id')): {
               'title': e.get('title') or '?',
               **({'program_id': e['practice']['program_id']}
                  if (e.get('practice') or {}).get('program_id') else {}),
               'fp': f"{e.get('start')}|{e.get('end')}|"
                     f"{assignments.get(e.get('id'))}"}
           for e in (sched.get('events') or [])
           if str(e.get('start') or '')[:10] >= today_iso}
    prev = dict(storage.get_app_state('mind_event_state') or {})
    # A pre-narrowing watermark must not re-say a now-private title as a
    # removal. Remove its raw id silently before diffing the neutral copy.
    safe_ids = {str(e.get('id')) for e in sched.get('events') or []}
    hidden_ids = {str(e.get('id')) for e in raw.get('events') or []} - safe_ids
    prev = {k: v for k, v in prev.items() if k not in hidden_ids}
    # A removed practice can still be named in an older watermark, even
    # though it is no longer in the schedule. Re-check its source too.
    program_rows = {p['id']: p for p in storage.get_programs(include_finished=True)}
    for key, old in list(prev.items()):
        pid = old.get('program_id') if isinstance(old, dict) else None
        if not pid and key.startswith('practice-'):
            pid = next((pid for pid in program_rows if key.startswith('practice-' + pid + '-')), None)
            if not pid:
                prev[key] = {**old, 'title': 'Busy'} if isinstance(old, dict) else old
        if pid and not access.record_visible('program', program_rows.get(pid), access.HOUSE):
            prev.pop(key)

    def _is_future(v):
        fp = v.get('fp') if isinstance(v, dict) else str(v or '')
        return (fp.split('|', 1)[0] or '')[:10] >= today_iso

    # The stored side gets the same cut with TODAY's date, so an event whose
    # date arrived and passed since the last look drops from both sides
    # silently instead of surfacing as "removed".
    prev = {k: v for k, v in prev.items() if _is_future(v)}

    def _cal_title(state, k):
        v = state.get(k)
        return v.get('title') if isinstance(v, dict) else str(k)

    def _cal_when(state, k):
        v = state.get(k)
        fp = v.get('fp') if isinstance(v, dict) else str(v or '')
        return (fp.split('|', 1)[0] or '?')[:16]

    if cur != prev:
        storage.set_app_state('mind_event_state', cur)
        added = [k for k in cur if k not in prev]
        gone = [k for k in prev if k not in cur]
        changed = [k for k in cur if k in prev and
                   (cur[k].get('title'), cur[k].get('fp')) !=
                   ((_cal_title(prev, k)), prev[k].get('fp') if isinstance(prev[k], dict) else prev[k])]
        if prev:  # first run is baseline, not a delta storm
            for k in added[:10]:
                deltas.append(f"[calendar] new: {_cal_title(cur, k)} "
                              f"({_cal_when(cur, k)})")
            for k in gone[:10]:
                deltas.append(f"[calendar] removed: {_cal_title(prev, k)} "
                              f"({_cal_when(prev, k)})")
            for k in changed[:10]:
                deltas.append(f"[calendar] changed: {_cal_title(cur, k)} -> "
                              f"{cur[k]['fp']}")

    # Findings: new open keys.
    from services import findings as _f
    keys = sorted(r.get('key') or r.get('id') for r in _f.open_findings())
    prev_keys = list(storage.get_app_state('mind_finding_keys') or [])
    if keys != prev_keys:
        storage.set_app_state('mind_finding_keys', keys)
        for r in _f.open_findings():
            if (r.get('key') or r.get('id')) not in prev_keys and prev_keys:
                deltas.append(f"[findings] {r.get('line')}")

    # Shopping: coarse hash of list sizes.
    try:
        from services import shopping as _shop
        h = hashlib.sha256(json.dumps(
            [(l.get('id'), l.get('item_count'))
             for l in (_shop.lists_needing_a_trip(min_items=1) or [])],
            sort_keys=True).encode()).hexdigest()
        if h != storage.get_app_state('mind_shop_hash'):
            if storage.get_app_state('mind_shop_hash'):
                deltas.append("[supply] shopping lists changed")
            storage.set_app_state('mind_shop_hash', h)
    except Exception as e:
        logger.warning(f"[mind] shopping delta failed: {e}")

    return deltas


def sentinel_sweep(now: datetime.datetime = None) -> dict:
    now = now or datetime.datetime.now()
    settings = storage.get_settings() or {}
    from services import model_pools as _mp
    api_key = _mp.credentials('background', settings)[1]
    from services import llm_budget
    if api_key and not llm_budget.workflow_ready(api_key, 'mind.sentinel'):
        return {'status': 'deferred'}  # do not consume deltas while paused
    deltas = _gather_deltas(now)      # watermarks advance even without a key
    if not deltas:
        return {'status': 'no_deltas'}
    if not api_key:
        return {'status': 'no_key'}
    cap = int(settings.get('mind_cap_sentinel', CAPS_DEFAULT['sentinel']))
    if not _bump_call('sentinel', cap):
        return {'status': 'capped'}
    res = _pool_call('background', api_key, SENTINEL_SYSTEM,
                     f"Today is {now.strftime('%A %Y-%m-%d')}.\n"
                     "CHANGES SINCE LAST LOOK:\n" + '\n'.join(deltas[:60]),
                     timeout_s=60, gemma_timeout_s=180, workflow='mind.sentinel')
    if not isinstance(res, dict) or res.get('error'):
        logger.warning(f"[mind] sentinel LLM failed: {res}")
        return {'status': 'error'}
    stored = 0
    for n in (res.get('noticings') or [])[:10]:
        line = (n.get('line') or '').strip()
        if line:
            storage.add_mind_noticing({'line': line,
                                       'source': n.get('source') or 'chat',
                                       'urgency': n.get('urgency') or 'low',
                                       'refs': []})
            stored += 1
    return {'status': 'swept', 'noticings': stored}


# --- Promoter: high-urgency noticings -> one lite call -> early think ------

PROMOTER_SYSTEM = (
    "A family home assistant noticed something and wonders whether to think "
    "hard about it NOW or wait for its next scheduled reflection (within the "
    "hour). Promote only genuinely time-relevant items. Return STRICT JSON: "
    '{"think_now": true|false}'
)


THINK_SYSTEM = (
    "Only names in WHO CAN DRIVE may be given or asked to take a drive. "
    "For ask moves include `drive: true|false`: true asks the person to drive that event, "
    "requires an event tag, and the app writes the words; false uses request as the words. "
    "Each insight may also include an optional typed `move`: "
    "{{type: assign|ask|message|plan|discuss, person: name, event: '#e...', request: words, text: words, drive: true|false (ask only)}}. "
    "assign puts this driver on this event; ask asks this person to do request; "
    "message tells this person text; plan means several steps are needed; "
    "discuss means a person has to decide first. approach is still required. "
    "You are Argyle, a family home's mind. Coded watchers already cover the "
    "mechanical things (the OPEN FINDINGS section) — never restate those. Your "
    "job is what only whole-picture judgment can see: cross-domain patterns, "
    "load building on one person, needs said out loud in the family channel, "
    "collisions nobody planned for, small kindnesses worth suggesting.\n\n"
    "VITALS: the FAMILY VITALS section is the family's pulse — each sign "
    "against this family's own past, never another family and never another "
    "person. Trends there are the richest thing you are shown: a level is a "
    "fact, a trend is a finding. Speak about the WEEK, never about who is "
    "failing it, and never render a person's load as a score.\n\n"
    "DATES: the snapshot header states today's date; every noticing and "
    "previous insight is stamped with its own date. The calendar shows the "
    "NEXT 7 DAYS only — an event before today is history, not missing and "
    "not cancelled; never claim something is absent this week from a memory "
    "older than the calendar you can see.\n\n"
    "THREADS: the OPEN THREADS section lists the household's open loops with "
    "people outside the family — a vendor, a school, a contractor, waiting "
    "on a reply or a next step. A thread marked [overdue] or [quiet] has "
    "stalled and is worth noticing. You may also propose starting a thread "
    "when you spot real outside-facing work with no home yet — but never "
    "invent one that isn't plainly there.\n\n"
    "You are shown your own previous insights and how the family reacted. A "
    "dismissed insight means they heard you and said no — do not repeat it, "
    "and do not re-describe the same things under a new name. "
    "Curate: return the FULL DESIRED set of current insights (max {max_n}); "
    "any active insight you omit is retired.\n\n"
    "WHAT IT IS ABOUT: every insight names its `refs` — the tags of the "
    "exact lines it rests on (#e… events, #f… findings, #t… threads, copied "
    "exactly) and the members by name. An insight with no refs is a feeling "
    "about the week, not an observation; it is thrown away unread. A pattern "
    "('six activity nights in a row') cites the six events.\n\n"
    "A REAL MOVE: `approach` names a concrete first step with a named person "
    "or thing in it — 'ask Sarah to take Thursday's pickup', 'move the dentist "
    "to the 14th' — never advice ('consider sharing the load', 'keep an eye "
    "on it'). An insight with no move is thrown away too.\n\n"
    "A row marked snoozed was parked by the family until the date shown — "
    "leave it out of your desired set and do not re-describe it. A row "
    "marked in hand has a plan being worked — never restate its "
    "observation.\n\n"
    "Mark sensitivity 'sensitive' for anything about a child's emotional "
    "state, stress, health, or another member's private strain — those render "
    "to parents only.\n\n"
    "Return STRICT JSON: {{\"insights\": [{{\"slug\": \"kebab-case-label\", "
    "\"refs\": [\"#e1a2b3c4\", \"Addison\"], "
    "\"line\": \"one plain sentence\", \"detail\": \"1-2 optional sentences\", "
    "\"approach\": \"one line: the concrete first move, with who or what in it\", "
    "\"domain\": \"kids|meals|cars|schedule|supply|other\", "
    "\"sensitivity\": \"normal|sensitive\", \"category\": "
    "\"reusable-pattern-slug\", \"confidence\": 0.0}}]}}. "
    "An empty list is a fine answer. Never invent facts."
)


def deep_think(now: datetime.datetime = None, force: bool = False) -> dict:
    now = now or datetime.datetime.now()
    settings = storage.get_settings() or {}
    if not settings.get('mind_enabled', False):
        return {'status': 'disabled'}
    from services import model_pools as _mp
    api_key = _mp.credentials('mind', settings)[1]
    if not api_key:
        return {'status': 'no_key'}
    if not force and not in_wake_window(now, settings):
        return {'status': 'asleep'}

    # The chat cutoff is the moment the snapshot is TAKEN, not the moment the
    # think finishes — a 90-180s LLM call later, time.time() would silently
    # skip every message that arrived mid-think.
    chat_cutoff = time.time()
    try:
        events = _snapshot_events(now)
    except Exception:
        events = []
    text = snapshot(now, events=events)
    members = storage.get_all_members(include_archived=True)
    rota = coverage_options.rota()
    unavailable = _unavailable(members, rota)
    h = snapshot_hash(text)
    fresh_noticings = storage.get_mind_noticings(consumed=False)
    if not force and h == storage.get_app_state('mind_last_snapshot_hash') \
            and not fresh_noticings:
        return {'status': 'unchanged'}
    cap = int(settings.get('mind_cap_think', CAPS_DEFAULT['think']))
    if not _bump_call('think', cap):
        return {'status': 'capped'}

    max_n = int(settings.get('mind_max_insights', MAX_INSIGHTS_DEFAULT))
    card_prompt = (
        '\nAn insight MAY include a built card in `card` with '
        '{header:{label?,title,line?},parts:[...],buttons:[...],sources:[{tool,args}]} '
        'only when it helps a parent see it at a glance; ' + built_cards.tool_description())
    res = _pool_call('mind', api_key, THINK_SYSTEM.format(max_n=max_n) + card_prompt, text,
                     timeout_s=90, background=not force,
                     workflow='mind.think.manual' if force else 'mind.think')
    if not isinstance(res, dict) or res.get('error'):
        logger.warning(f"[mind] deep think failed: {res}")
        return {'status': 'error'}

    # An insight is kept only when it says what it is about (refs) and
    # names a move (approach). The rest is held back — never stored, but
    # counted, so the admin page can say so.
    held = {'no_refs': 0, 'no_lever': 0}
    desired = []
    for i in (res.get('insights') or []):
        if not ((i.get('slug') or '').strip() and (i.get('line') or '').strip()):
            continue
        refs = norm_refs(i.get('refs'))
        if not refs:
            held['no_refs'] += 1
            continue
        if not (i.get('approach') or '').strip():
            held['no_lever'] += 1
            continue
        i = dict(i, refs=refs,
                 identity=insight_identity(i.get('category'), refs))
        raw_move = i.get('move')
        i['move'] = resolve_move(raw_move, events, members, rota)
        drive_refused = (isinstance(raw_move, dict)
                         and (_string(raw_move.get('type')) == 'assign'
                              or (_string(raw_move.get('type')) == 'ask'
                                  and (raw_move.get('drive') is True or request_to_drive(raw_move.get('request'), members,
                                      next((e.get('title') for e in events if ref('e', e.get('id')) == raw_move.get('event')), '')))))
                         and not _person_driver(_person(raw_move.get('person'), members, rota), rota))
        if drive_refused:
            i.update(approach='', move=None)
        elif drives_nobody(i.get('approach'), unavailable, [m.get('name') for m in members], [e.get('title') for e in events]):
            i['approach'] = ''
        i['series'] = series_key(i.get('domain'), refs, events, members)
        i['matter'] = _matter(i.get('line'), i.get('move'))
        if any(_same_series(i, old) for old in desired):
            continue
        desired.append(i)
    _record_held_back(held)
    desired = desired[:max_n]
    desired_ids = {i['identity'] for i in desired}

    # Rows from before identities existed: a think that re-emits the slug of
    # a legacy row is talking about that row. Adopt the new identity on it so
    # an active one updates in place and an expired one is revived, instead
    # of either being reborn as a twin. Live rows win over retired ones; a
    # dismissed legacy row keeps its slug-identity so it keeps suppressing.
    legacy_by_slug = {}
    for r in storage.get_mind_insights():
        if r.get('identity') or r.get('outcome') == 'dismissed':
            continue
        prev = legacy_by_slug.get(r['slug'])
        if not prev or (prev['state'] == 'retired' and r['state'] != 'retired'):
            legacy_by_slug[r['slug']] = r
    for item in desired:
        old = legacy_by_slug.get(item['slug'])
        if old and not storage.get_mind_insight_by_identity(item['identity']):
            storage.update_mind_insight(old['id'], {'identity': item['identity']})

    active = storage.get_mind_insights(state='active')
    for row in active:
        # A snoozed row was parked by a person; omission must not turn that
        # into a silent dismiss. It rejoins the reconcile when it wakes.
        if (row.get('snoozed_until') or 0) > time.time():
            continue
        if (not any(_same_series(i, row) for i in desired) if row.get('series')
                else row_identity(row) not in desired_ids):
            storage.update_mind_insight(row['id'], {
                'state': 'retired', 'outcome': 'expired',
                'resolved_ts': time.time()})
    # Only a DISMISSED identity stays suppressed — the family heard it and
    # said no, and it stays no whatever the model calls it next time. Acted
    # and expired ones may return: the situation being back is exactly what
    # the lane should say. Legacy dismissals (no identity) hold by slug.
    for item in desired:
        rows = storage.get_mind_insights()
        series = item.get('series')
        def same(r):
            if r.get('series'):
                held = r.get('outcome') == 'dismissed' or (r.get('snoozed_until') or 0) > time.time()
                return _holds_series(item, r) if held else _same_series(item, r)
            # Legacy event tags were just the calendar prefix and meant nothing.
            # Preserve those dismissals by slug until a real series is known.
            if (r.get('outcome') == 'dismissed' or r.get('state') == 'in_hand' or (r.get('snoozed_until') or 0) > time.time()) and any(str(x).startswith('#e') for x in r.get('refs') or []):
                return r.get('slug') == item['slug']
            return row_identity(r) in (item['identity'], f"slug:{item['slug']}")
        matching = [r for r in rows if same(r)]
        suppressed = [r for r in matching if r.get('outcome') == 'dismissed'
                      or (r.get('state') in ('active', 'in_hand')
                          and (r.get('snoozed_until') or 0) > time.time())]
        if suppressed:
            for r in suppressed:
                if r.get('outcome') == 'dismissed':
                    storage.update_mind_insight(r['id'], {'held_ts': time.time()})
            # A held drive also keeps NEW rows of its series away. Another matter
            # already on screen beside it is still current, so it is kept up to date.
            matching = [r for r in matching if r not in suppressed]
            if any(not r.get('series') or _same_series(item, r) for r in suppressed) or not any(
                    r.get('series') and r['state'] in ('active', 'in_hand') for r in matching):
                continue
        live = [r for r in matching if r['state'] in ('active', 'in_hand')]
        live.sort(key=lambda r: not any(s.get('status') == 'open' for s in (r.get('plan_json') or {}).get('steps') or []))
        existing = (live or matching or [None])[0]
        for twin in live[1:]:
            storage.update_mind_insight(twin['id'], {'state': 'retired', 'outcome': 'expired', 'resolved_ts': time.time()})
        fields = {'slug': item['slug'], 'identity': item['identity'],
                  'series': series, 'matter': item['matter'], 'move': item.get('move'),
                  'refs': item['refs'],
                  'line': item['line'], 'detail': item.get('detail') or '',
                  'domain': item.get('domain') or '',
                  'sensitivity': item.get('sensitivity') or 'normal',
                  'category': item.get('category') or 'other',
                  'confidence': item.get('confidence'),
                  'approach': item.get('approach') or '', 'card': None}
        if item.get('card') is not None:
            try:
                fields['card'] = built_cards.validate(item['card'],
                    member_ids={m['id'] for m in storage.get_all_members()})
            except (ValueError, TypeError) as exc:
                logger.info('[mind] Dropped invalid insight card: %s', exc)
        if existing and existing['state'] in ('active', 'in_hand'):
            old_refs = {r for r in existing.get('refs') or [] if str(r).startswith('#e')}
            new_refs = {r for r in item['refs'] if str(r).startswith('#e')}
            if old_refs and new_refs and old_refs.isdisjoint(new_refs):
                if any(s.get('status') == 'open' for s in (existing.get('plan_json') or {}).get('steps') or []):
                    continue
                fields.update(plan_json=None, proposal_json=None, state='active')
            storage.update_mind_insight(existing['id'], fields)
        elif existing:
            # acted/expired slug returning: revive the SAME row (slugs stay
            # unique) as a fresh observation — and FRESH means the last life's
            # leftovers go with it. A row revived carrying its old plan would
            # come back with a checklist of steps that were closed months ago
            # (and a stale proposal_json wired to the Approve button, or a
            # snooze that silences it the moment it returns). It is a new
            # observation; it starts with nothing attached.
            # The situation's leftovers go the same way: nobody has taken
            # the new observation, and Argyle's cached next steps / status
            # note described the old one (situations build 2, M5).
            storage.update_mind_insight(existing['id'], {
                **fields, 'state': 'active', 'outcome': None,
                'resolved_ts': None, 'created_ts': time.time(),
                'plan_json': None, 'proposal_json': None,
                'snoozed_until': None,
                'sit_owner_member_id': None, 'sit_owned_at': None,
                'next_steps': [], 'status_note': '', 'note_source': 'fallback',
                'note_rev': None})
            _touched_insight(existing['id'])
        else:
            _touched_insight(storage.add_mind_insight(fields))

    storage.consume_mind_noticings([r['id'] for r in fresh_noticings])
    storage.set_app_state('mind_last_snapshot_hash', h)
    storage.set_app_state('mind_last_think_ts', time.time())
    storage.set_app_state('mind_chat_snapshot_ts', chat_cutoff)
    storage.set_app_state('mind_think_requested', False)
    storage.prune_mind(time.time() - 120 * 86400,
                       time.time() - RETENTION_DAYS * 86400)
    return {'status': 'thought',
            'active': len(storage.get_mind_insights(state='active'))}


def tick(now: datetime.datetime = None) -> dict:
    """The one entry the push loop calls. All gating lives here so main.py
    stays a two-line block and tests drive this directly."""
    now = now or datetime.datetime.now()
    settings = storage.get_settings() or {}
    if not settings.get('mind_enabled', False):
        return {'status': 'disabled'}
    out = {'status': 'ticked'}
    ts = now.timestamp()

    cadence = int(settings.get('mind_sentinel_cadence_s', 120))
    last = float(storage.get_app_state('mind_sentinel_last') or 0)
    if ts - last >= cadence:
        storage.set_app_state('mind_sentinel_last', ts)   # marker FIRST
        out['sentinel'] = sentinel_sweep(now)
        out['promote'] = maybe_promote()

    think_every = int(settings.get('mind_think_cadence_min', 60)) * 60
    last_think = float(storage.get_app_state('mind_last_think_ts') or 0)
    requested = bool(storage.get_app_state('mind_think_requested'))
    if requested or ts - last_think >= think_every:
        # Attempt floor: a think that errors (or keeps coming back
        # 'unchanged') leaves mind_last_think_ts alone, so without this the
        # 30s push loop would rebuild the snapshot — and on error re-fire a
        # heavy LLM call — every single tick. A promoted request may go
        # sooner; everything else waits the floor out.
        last_attempt = float(storage.get_app_state('mind_think_attempt_ts') or 0)
        from services import llm_budget
        from services import model_pools as _mp
        ready = llm_budget.workflow_ready(_mp.credentials('mind', settings)[1], 'mind.think')
        if ready and (requested or ts - last_attempt >= THINK_ATTEMPT_FLOOR_S):
            storage.set_app_state('mind_think_attempt_ts', ts)  # marker FIRST
            out['think'] = deep_think(now)
    return out


def maybe_promote() -> dict:
    urgent = [r for r in storage.get_mind_noticings(consumed=False)
              if r.get('urgency') == 'high' and not r.get('promoted_checked')]
    if not urgent:
        return {'status': 'nothing'}
    settings = storage.get_settings() or {}
    from services import model_pools as _mp
    api_key = _mp.credentials('interactive', settings)[1]
    if not api_key:
        return {'status': 'no_key'}
    from services import llm_budget
    if not llm_budget.workflow_ready(api_key, 'mind.promote'):
        return {'status': 'deferred'}
    cap = int(settings.get('mind_cap_promote', CAPS_DEFAULT['promote']))
    if not _bump_call('promote', cap):
        return {'status': 'capped'}
    storage.mark_mind_noticings_checked([r['id'] for r in urgent])
    res = _pool_call('interactive', api_key, PROMOTER_SYSTEM,
                     '\n'.join(f"- {r['line']}" for r in urgent[:10]), timeout_s=30,
                     background=True, workflow='mind.promote')
    if not isinstance(res, dict) or res.get('error'):
        return {'status': 'error'}
    if res.get('think_now'):
        storage.set_app_state('mind_think_requested', True)
        return {'status': 'promoted'}
    return {'status': 'held'}
