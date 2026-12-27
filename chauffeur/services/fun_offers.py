"""The single household suggestion and each viewer's Argyle home slot."""

import re
from datetime import datetime, timedelta
from itertools import combinations
from uuid import uuid4

from models.schemas import clamp_fun_offers_per_week
from services import auth, body_goal, day_range, fun, programs, projects, scope, status_protocols, storage
from services.leave_by import clock


_KEY = 'fun_offers'
_KINDS = ('celebration', 'idea', 'memory')
_WEEK = timedelta(days=7)
_LIFETIME = timedelta(days=3)


def _now():
    return datetime.now()


def _state():
    return storage.get_app_state(_KEY) or {}


def record_decline(stamp):
    """Keep the pause timestamp even if the person later removes the idea."""
    with storage.db_lock:
        storage.set_app_state(_KEY, {**_state(), 'declined_ts': stamp})


def _reader(roster):
    for member in roster.values():
        if member['role'] == 'parent' and day_range.may_read_other_calendar(member):
            if fun._people(member).keys() == roster.keys():
                return member
    return next((member for member in roster.values() if member['role'] == 'adult'
                 and day_range.may_read_other_calendar(member)
                 and fun._people(member).keys() == roster.keys()), None)


def _packed(day):
    return sum(row.get('kind') in ('event', 'session') and not row.get('all_day')
               for row in day['rows']) >= 6


def _window(viewer, roster, now, days):
    lower = now + timedelta(hours=2)
    upper = now + _WEEK
    first, last = lower.date(), upper.date()
    # Keep days before the window in the same read for events crossing midnight.
    reads = fun._read_days(roster, last - timedelta(days=13), last, viewer)
    overlaps = {mid: [row for day in member_days if day['date'] < str(first) and not day.get('hidden')
                      for row in day['rows']] for mid, member_days in reads.items()}
    school_days = fun._school_days(roster, first, last)
    adults = {mid for mid, member in roster.items() if fun.grown_up(member)}
    children = roster.keys() - adults
    groups = dict.fromkeys([tuple(roster),
                            *(tuple(mid for mid in roster if mid == adult or mid in children)
                              for adult in roster if adult in adults),
                            *(pair for pair in combinations(roster, 2) if adults.intersection(pair))])
    closed = {day['date'] for day in days if _packed(day)}
    status_by_day = {str(now.date()): False}
    best = None
    for ids in groups:
        if len(ids) < 2 or (best and len(ids) < len(best[0])):
            continue
        spans = fun._free_spans(ids, reads, overlaps, lower, upper, now, 120,
                                school_days if children.intersection(ids) else set())
        for span in spans:
            day = str(span[0].date())
            if day in closed:
                continue
            if day not in status_by_day:
                status_by_day[day] = bool(status_protocols.active_statuses(day))
            if status_by_day[day]:
                continue
            if best is None or (-len(ids), span[0]) < (-len(best[0]), best[1][0]):
                best = (ids, span)
            break
    if best:
        ids, span = best
        return {mid: roster[mid] for mid in ids}, span
    return {}, None


def _memory_source(message, channel, viewer):
    if (not channel or channel.get('kind') != 'event' or not storage.message_visible(message)
            or storage.channel_read_denial(channel, viewer)):
        return None
    items = storage.attachment_items(message.get('attachment'))
    cover = items[0] if items else {}
    if cover.get('kind') != 'photo':
        return None
    path = str(cover.get('url') or '')
    if not path.startswith('/api/media/'):
        if not str(cover.get('data_url') or '').startswith('data:image/'):
            return None
        path = f"/api/moments/{message['id']}/media"
    if scope.can_see(viewer, auth.resolve_facet('GET', path)):
        return path.lstrip('/')
    return None


def _anniversary(taken, today):
    if taken.year >= today.year:
        return None
    for offset in range(-3, 4):
        near = today + timedelta(days=offset)
        if (near.month, near.day) == (taken.month, taken.day) and near.year > taken.year:
            return near.year - taken.year
    return None


def _memory(viewer, now, seen):
    best = None
    channels = {}
    for message in storage.get_recent_event_moments(0, limit=None):
        if message['id'] in seen:
            continue
        stamp = message.get('ts') or 0
        years = _anniversary(datetime.fromtimestamp(stamp).date(), now.date())
        if not years:
            continue
        channel_id = message['channel_id']
        if channel_id not in channels:
            channels[channel_id] = storage.get_channel(channel_id)
        if not _memory_source(message, channels[channel_id], viewer):
            continue
        rank = (sum(len(members) for members in (message.get('reactions') or {}).values()), stamp)
        if best is None or rank > best[0]:
            best = rank, {'subject': message['id'], 'years': years}
    return best[1] if best else None


def _project_ok(project, viewer):
    return (projects.can_see(project, viewer) and project.get('audience') == 'household'
            and project.get('state') == 'done' and project.get('finished_at')
            and not project.get('body_goal') and not body_goal.is_body_goal(project.get('title') or ''))


def _goal_ok(goal):
    title = goal.get('title') or ''
    if (not goal.get('pooled') or not title
            or body_goal.is_body_goal(title) or re.search(r'\d', title)):
        return False
    words = set(re.findall(r'[^\W_]+', title.casefold()))
    children = {name.casefold().split()[0] for member in storage.get_all_members(include_archived=True)
                if member.get('role') == 'child' and (name := (member.get('name') or '').strip())}
    return not children.intersection(words) and storage.get_pool_status(goal)['funded']


def _milestone_ok(milestone):
    return not body_goal.is_body_goal(milestone['milestone'])


def _celebration(viewer, now, seen):
    since = (now - _WEEK).timestamp()
    for project in storage.get_projects():
        if (f"project:{project['id']}" not in seen and _project_ok(project, viewer)
                and project['finished_at'] >= since):
            return {'subject': f"project:{project['id']}"}
    for milestone in programs.celebrations(now)['celebrated']:
        if f"milestone:{milestone['key']}" not in seen and _milestone_ok(milestone):
            return {'subject': f"milestone:{milestone['key']}"}
    for goal in storage.get_offered_rewards():
        if f"goal:{goal['id']}" in seen or not _goal_ok(goal):
            continue
        contributions = storage.get_pool_contributions(reward_id=goal['id'])
        prior = sum(c['amount'] for c in contributions if c.get('ts', 0) < since)
        if prior < goal.get('cost', 0):
            return {'subject': f"goal:{goal['id']}"}
    return None


def _card(kind, **params):
    return {'card': kind, 'params': params}


def _render(offer, viewer, now):
    subject, kind = offer['subject'], offer['kind']
    if kind == 'idea':
        row = fun.get_visible(subject, viewer, now=now)
        if row and row['state'] == 'offered':
            start = fun._window_start(row['window'])
            days_ahead = (start.date() - now.date()).days
            weekday = start.strftime('%A')
            label = {0: 'Today', 1: 'Tomorrow'}.get(days_ahead, weekday)
            if days_ahead >= 7:
                label = f'Next {weekday}'
            return {'line': f"{label} looks open from {clock(start)}. How about {row['title']}?",
                    'card': _card('fun', batch=row['batch'], idea=subject)}
    elif kind == 'memory':
        message = storage.get_chat_message(subject)
        if message:
            channel = storage.get_channel(message['channel_id'])
            if image := _memory_source(message, channel, viewer):
                title = channel.get('title') or 'Family moment'
                years = offer['years']
                return {'line': f"{years} {'year' if years == 1 else 'years'} ago this week: {title}.",
                        'title': title, 'text': (message.get('body') or '').strip()[:160], 'image': image,
                        'open': {'channel_id': channel['id'], 'message_id': subject}}
    elif kind == 'celebration':
        source, key = subject.split(':', 1)
        if source == 'project':
            project = storage.get_project(key)
            if _project_ok(project, viewer):
                return {'line': f"{project['title']} is finished.", 'card': _card('projects', project_id=key)}
        elif source == 'goal' and scope.can_see(viewer, 'rewards'):
            goal = next((row for row in storage.get_offered_rewards() if row['id'] == key), None)
            if goal and _goal_ok(goal):
                return {'line': f"{goal['title']} is fully funded.", 'card': _card('rewards')}
        elif source == 'milestone':
            for milestone in programs.celebrations(now)['celebrated']:
                if milestone['key'] == key and _milestone_ok(milestone):
                    line = f"Well done, {milestone['member_name']}."
                    return {'line': line, 'title': milestone['milestone'],
                            'text': f"{milestone['member_name']} reached a milestone."}
    return None


def _current(state, now):
    offer = state.get('current')
    if not offer:
        return None
    row = storage.get_fun_idea(offer['subject']) if offer['kind'] == 'idea' else None
    offered = bool(row and row['state'] == 'offered')
    if now.timestamp() < offer['expires'] and (offer['kind'] != 'idea' or offered):
        return offer
    if offered:
        fun.pass_offer(row['id'], now)
    storage.set_app_state(_KEY, {**state, 'current': None})
    return None


def daily(now=None):
    now = now or _now()
    if not 7 <= now.hour < 21:
        return None
    today = str(now.date())
    with storage.db_lock:
        state = _state()
        if state.get('looked') == today:
            if state.get('current') and state['current']['expires'] <= now.timestamp():
                _current(state, now)
            return None
        storage.set_app_state(_KEY, {**state, 'looked': today})
        current = _current(_state(), now)
    settings = storage.get_settings()
    if not settings.get('fun_offers_enabled', True) or current:
        return None
    declined = state.get('declined_ts')
    if (fun.last_decline() if declined is None else declined) > (now - _LIFETIME).timestamp():
        return None
    history = state.get('history') or []
    limit = clamp_fun_offers_per_week(settings.get('fun_offers_per_week', 2))
    if sum(item['ts'] > (now - _WEEK).timestamp() for item in history) >= limit:
        return None
    if status_protocols.active_statuses(today):
        return None
    roster = {m['id']: m for m in storage.get_all_members() if fun.audience(m)}
    viewer = _reader(roster)
    if not viewer:
        return None
    days = day_range.family_days(now.date(), (now + _WEEK).date(), viewer=viewer)['days']
    if _packed(days[0]):
        return None
    last = {kind: max((item.get('shown', 0) for item in history if item['kind'] == kind), default=0)
            for kind in _KINDS}
    for kind in sorted(_KINDS, key=last.get):
        expiry = now + _LIFETIME
        seen = {item['subject'] for item in history if item['kind'] == kind}
        if kind == 'celebration':
            selected = _celebration(viewer, now, seen)
        elif kind == 'memory':
            selected = _memory(viewer, now, seen) if settings.get('fun_memories_enabled', True) else None
        else:
            people, span = _window(viewer, roster, now, days)
            row = fun.offer(viewer, people, span, now, everyone=people.keys() == roster.keys(),
                            last_kind=state.get('last_idea_kind')) if span else None
            selected = {'subject': row['id']} if row else None
            if row:
                expiry = datetime.fromtimestamp(row['expires_ts'])
        if not selected:
            continue
        offer = {**selected, 'id': uuid4().hex, 'kind': kind, 'ts': now.timestamp(), 'expires': expiry.timestamp()}
        with storage.db_lock:
            latest = _state()
            settings = storage.get_settings()
            if (latest.get('looked') != today or latest.get('declined_ts') != declined
                    or not settings.get('fun_offers_enabled', True)
                    or (kind == 'memory' and not settings.get('fun_memories_enabled', True))):
                if kind == 'idea':
                    fun.pass_offer(offer['subject'], now)
                return None
            if kind == 'idea':
                latest['last_idea_kind'] = row['kind']
            storage.set_app_state(_KEY, {**latest, 'current': offer, 'history': [*history, offer]})
        return kind
    return None


def _seen(state, offer_id, viewer):
    return (state.get('seen') or {}).get(offer_id, {}).get(viewer['id'], {})


def _remember(state, offer_id, viewer, **updates):
    seen = state.get('seen') or {}
    people = seen.get(offer_id, {})
    person = {**people.get(viewer['id'], {}), **updates}
    storage.set_app_state(_KEY, {**state, 'seen': {**seen, offer_id: {**people, viewer['id']: person}}})


def _show(state, offer_id, kind, viewer, now, content):
    previous = _seen(state, offer_id, viewer)
    if previous.get('dismissed'):
        return None
    stamp = previous.get('first', now.timestamp())
    if kind == 'followup' and datetime.fromtimestamp(stamp).date() != now.date():
        return None
    if 'first' not in previous:
        if kind != 'followup':
            state = {**state, 'history': [{**item, 'shown': now.timestamp()} if item['id'] == offer_id else item
                                           for item in state['history']]}
        _remember(state, offer_id, viewer, first=stamp)
    return {'id': offer_id, 'kind': kind, 'line': '', 'lead': now.timestamp() - stamp < 600,
            'title': '', 'text': '', 'card': None, 'image': None, 'open': None, 'choices': [], **content}


def suggestion(viewer, now=None):
    if not fun.grown_up(viewer):
        return None
    now = now or _now()
    settings = storage.get_settings()
    if not settings.get('fun_offers_enabled', True) or status_protocols.active_statuses(str(now.date())):
        return None
    reads = {}
    for row in reversed(storage.get_fun_ideas()):
        if not fun.followup_ready(row, viewer, now, reads=reads):
            continue
        with storage.db_lock:
            latest = storage.get_fun_idea(row['id'])
            if not latest or not fun.followup_participant(latest, viewer):
                continue
            shown = _show(_state(), f"after:{row['id']}", 'followup', viewer, now, {
                'line': f"How was {latest['title']}?",
                'choices': [{'id': key, 'label': label} for key, label in fun.AFTER_CHOICES.items()],
            })
            if shown:
                return shown
    with storage.db_lock:
        offer = _current(_state(), now)
        if not offer or (offer['kind'] == 'memory' and not settings.get('fun_memories_enabled', True)):
            return None
        content = _render(offer, viewer, now)
        if content:
            return _show(_state(), offer['id'], offer['kind'], viewer, now, content)
    return None


def dismiss(offer_id, viewer):
    if not fun.grown_up(viewer):
        return {'status': 'error', 'code': 403, 'message': 'Offers are for grown-ups.'}
    with storage.db_lock:
        state = _state()
        if (offer_id != (state.get('current') or {}).get('id')
                and not _seen(state, offer_id, viewer)):
            return {'status': 'error', 'code': 404, 'message': 'That offer could not be found.'}
        _remember(state, offer_id, viewer, dismissed=True)
    return {'status': 'success'}
