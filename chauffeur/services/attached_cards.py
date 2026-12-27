"""Conservative answer cards from one successful kind of read."""
import json
import logging
import re
from datetime import date, datetime
from functools import partial
from services import app_cards, built_cards, rich_parts

_log = logging.getLogger(__name__)

READS = {'get_calendar_events': ('events', 'event'),
         'get_drive_digest': ('events', 'event'),
         'get_tonights_plate': ('dishes', 'dish'), 'suggest_dinner': ('dishes', 'dish'),
         'board_view': ('board_id', 'board')}

_CLOCK_TIME = re.compile(r"(?<![\w:])(?:(?:1[0-2]|0?[1-9])(?::[0-5]\d)?\s*[ap]\.?m\.?|"
                         r"(?:[01]?\d|2[0-3]):[0-5]\d|noon|midnight)(?![\w:])")


def _is_drive_ask(text):
    text = ' '.join((text or '').casefold().replace('’', "'").split())
    text = re.sub(r'\b(?:food|toy|blood|book|clothing|charity) drives?\b', 'event', text)
    if re.search(r'\b(?:navigate|directions|(?:google|hard|test) drive|drive[- ](?:thru|through))\b'
                 r'|^(?:please )?(?:(?:can|could|will|would) you )?drive (?:me|to)\b', text):
        return False
    return bool(re.search(
        r"\b(?:who(?:se|'s)?|which)\b[^?.!]*\b(?:drive|drives|driving|driver|drivers)\b"
        r"|^(?:am|is|are)\s+(?!there\b|(?:a|an|the|my|your|our) driving\b)[^?.!]+\bdriving\b"
        r"|^(?:do|does)\s+[^?.!]+?\bdrive\b"
        r"|\b(?:need|have) to drive (?:anyone|anybody|someone|somebody)\b"
        r"|\b(?:how many|what) drives\b"
        r"|\b(?:my|our|your|their|his|her|\w+'s) drives?\b"
        r"|(?:^|\b(?:show|list|any) )drives\b"
        r"|\b(?:when|what time)\b[^?.!]*\b(?:leave|depart)\b"
        r"|\b(?:leave by|departure time|prep[- ]kit)\b", text))


def _whole_day_ask(ask, *, personal=False):
    my = 'my |' if personal else ''
    week = rf'(?:(?:{my}this |next |our |the (?:family )?|family )?week)'
    day = (rf'(?:today|tomorrow|tonight|{week}|(?:{my}the |our |family )?day'
           r'|(?:(?:this|next) )?(?:mon|tues|wednes|thurs|fri|satur|sun)day)')
    schedule = r'(?:the |our |family |the family )?(?:schedule|calendar|agenda)'
    text = ' '.join((ask or '').casefold().replace('’', "'").split()).rstrip('?!.,')
    return bool(re.fullmatch(
        rf"(?:what(?:'s| is) (?:on |happening |planned )*|what do (?:we|i) have (?:on |planned )?){day}"
        rf"|(?:what does {day} look like|how does {day} look)"
        rf"|show (?:me |us )?{week}"
        rf"|(?:what(?:'s| is) (?:on )?|show (?:me |us )?){schedule}(?:(?: for| on)? {day})?",
        text))


def _title_in_reply(title, reply):
    if not isinstance(title, str) or not isinstance(reply, str):
        return False
    title_words = re.findall(r'[^\W_]+', title.casefold())
    reply_words = re.findall(r'[^\W_]+', reply.casefold())
    if not title_words:
        return False
    if f" {' '.join(title_words)} " in f" {' '.join(reply_words)} ":
        return True
    common = {'a', 'an', 'and', 'at', 'for', 'in', 'of', 'on', 'or', 'the', 'to', 'with'}
    distinctive = {word for word in title_words if word not in common and not word.isdecimal()}
    return bool(distinctive) and 2 * len(distinctive.intersection(reply_words)) >= len(distinctive)


def _event_read_failed(title, reply, ask):
    if not isinstance(reply, str):
        return False
    text = ' '.join(reply.casefold().replace('’', "'").split())
    # Match the thing the lookup failed to find. An event mentioned as context
    # for a missing driver or location does not make the event itself missing.
    event_words = r"(?:(?:matching )?events?(?: matching [\w' ]+)?|calendar|schedule)"
    title_words = re.findall(r"[^\W_]+", title.casefold()) if isinstance(title, str) else []
    if title_words:
        title_pattern = r"[\W_]+".join(map(re.escape, title_words))
        event_words = rf"(?:{event_words}|{title_pattern})"
    day = (r"(?:today|tomorrow|yesterday|tonight|(?:this |next |last )?"
           r"(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day|week|weekend|month|year))")
    end_of_subject = (rf"(?=[,.!?;]|$| (?:yet|scheduled|right now|(?:(?:on|for) )?{day}|"
                      r"(?:on|in) (?:the |your |my |our )?(?:calendar|schedule))\b)")
    failed = r"(?:couldn't|can't|could not|cannot|unable to|didn't|did not|don't|do not)"
    lookup = r"(?:find|see|look up|check|read|load|access|pull up|retrieve|have)"
    denials = list(re.finditer(
        rf"\b(?:{failed} {lookup} (?:a |an |the |that |your |my |our |any )?|"
        rf"(?:there (?:is|are|were)|there's) no )(?P<subject>[\w' -]+?){end_of_subject}", text))
    located = False
    start = 0
    for boundary in re.finditer(r'[.!?;]|\bbut\b|$', text):
        end = boundary.start()
        clause = text[start:end]
        for denial in reversed(denials):
            if start <= denial.start() < end:
                clause = clause[:denial.start() - start] + ' ' + clause[denial.end() - start:]
        if (not re.search(rf'\b{failed}\b', clause)
                and (_title_in_reply(title, clause)
                     or re.search(r"\b(?:it|that)(?:'s| is| starts| takes place)\b", clause))
                and (_CLOCK_TIME.search(clause) or re.search(rf'\b{day}\b|\b\d{{4}}-\d{{2}}-\d{{2}}\b'
                                                            r'|\b(?:at|in) (?!the calendar|the schedule)\w+', clause))):
            located = True
        start = boundary.end()
    for missing in denials:
        subject = missing['subject']
        if re.fullmatch(event_words, subject):
            return True
        if subject in ('it', 'that', 'anything'):
            if not located:
                return True
        elif not located and not re.search(r"\b(?:drivers?|address(?:es)?|places?|locations?|people|person|who)\b", subject):
            words = re.findall(r"[^\W_]+", subject)
            ask_words = re.findall(r"[^\W_]+", (ask or '').casefold())
            if f" {' '.join(words)} " in f" {' '.join(ask_words)} ":
                return True
    return bool(re.search(rf"\bno {event_words} (?:was |were )?(?:found|scheduled)\b"
                          rf"|\b(?:found nothing|nothing (?:was found|(?:is )?scheduled)){end_of_subject}", text))


def _from_record(name, args, result, viewer):
    from services.agent_router import _is_admin_member
    field, kind = READS[name]
    rows = ([{'id': result[field]}] if kind == 'board' and result.get(field) else result.get(field))
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict) or not rows[0].get('id'):
        return None
    record = rows[0]
    try:
        if kind == 'dish':
            day = rich_parts.meal_date(result.get('date') or args.get('target_date') or 'today')
            on_plate = name == 'get_tonights_plate'
            if not on_plate:
                from services import meals
                on_plate = any(d.get('id') == record['id'] for d in meals.showing_plate(day).get('dishes') or [])
            if on_plate and rich_parts.dish({'id': str(record['id'])}, viewer) is not None:
                return app_cards.message_card('meal', {'date': day})
        if not _is_admin_member(viewer):
            return None
        card = built_cards.message_card({'header': {'title': rich_parts.text(
            record.get('title') or record.get('name') or result.get('title') or 'Your answer')[:built_cards.LIMITS['title']]},
            'parts': [{'type': kind, 'id': str(record['id'])}]})
        card = built_cards.resolve_rich(card, viewer)
        if card['parts'][0].get('data') is not None:
            return card
        _log.warning('Attached card refused: record unavailable (id_length=%d)', len(str(record['id'])))
    except Exception as exc:
        _log.warning('Attached card refused: %s (id_length=%d)', type(exc).__name__, len(str(record['id'])))
        return None


def _own_day(args, viewer):
    name = str(args.get('member_name') or '').strip().lower()
    if name:
        from services import storage
        members = [m for m in storage.get_all_members() if not m.get('system')]
        # The reads resolve names differently (first contains-match, or exact
        # first), so only a name that can mean nobody but the viewer counts.
        matches = [m for m in members if name in (m.get('name') or '').lower()]
        if len(matches) != 1 or matches[0].get('id') != viewer.get('id'):
            return False
    driver = args.get('driver_id')
    return not driver or driver == viewer.get('driver_id')


def _family_calendar(args):
    return not str(args.get('member_name') or '').strip() and not args.get('driver_id')


def _day(args, result, viewer, *, family=False):
    if viewer.get('role') in ('helper', 'guest') or not _own_day(args, viewer):
        return None
    params = {'date': args.get('start_date') or 'today'}
    if family and _family_calendar(args):
        params['scope'] = 'family'
    end = args.get('end_date')
    # The validator resolves relative dates and drops a one-day range.
    if end:
        params['through'] = end
    return 'day', params


def _drives(args, result, viewer):
    if viewer.get('role') not in ('helper', 'guest') and _own_day(args, viewer):
        return 'plan_day', {'date': args.get('target_date') or 'today'}


def _chores(args, result, viewer):
    role = viewer.get('role')
    segment = ('mine' if role == 'child' else 'check' if role == 'parent'
               and any(c.get('state') == 'done' for c in result['chores']) else 'available')
    return 'chores', {'segment': segment}


def _meal(args, result, viewer):
    if len(result['dishes']) >= 2:
        return 'meal', {'date': result.get('date') or args.get('target_date') or 'today'}


def _lists(args, result, viewer):
    rows = result.get('items') or []
    list_id = result.get('list_id') or (rows[0].get('list') if rows else None)
    return 'lists', {'list_id': list_id} if list_id else {}


def _projects(args, result, viewer):
    if viewer.get('role') not in ('helper', 'guest'):
        return 'projects', {}


APP_CARD_READS = {
    'get_calendar_events': partial(_day, family=True),
    'get_days': _day,
    'get_drive_digest': _drives,
    'list_chores': _chores,
    'get_tonights_plate': _meal,
    'get_shopping_list_items': _lists,
    'list_projects': _projects,
    'list_open_findings': lambda args, result, viewer: ('needs_you', {}) if result.get('count', 0) > 0 else None,
}

_ROWS = {'get_calendar_events': 'events', 'get_days': 'days', 'get_drive_digest': 'events',
         'list_chores': 'chores', 'get_tonights_plate': 'dishes', 'list_projects': 'projects'}


def _trim(value, limit):
    if value is None:
        return ''
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise TypeError('Expected card text')
    return str(value).strip()[:built_cards.LIMITS[limit]]


def _rows(result, field):
    rows = result.get(field, [])
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise TypeError('Expected result rows')
    return rows


def _built(title, part, viewer):
    from services import storage
    if not (part.get('rows') or part.get('items')):
        return None
    return built_cards.message_card({'header': {'title': _trim(title, 'title')}, 'parts': [part]},
                                    member_ids={m['id'] for m in storage.get_all_members()})


def _weather(args, result, viewer):
    from services.agent_tools_v2 import weather_condition_words
    # The read returns daily forecasts, not a current temperature or units.
    today = next((day for day in _rows(result, 'days') if day.get('date') == date.today().isoformat()), {})
    rows = []
    for field, label in (('condition', 'Conditions'), ('high', 'High'), ('low', 'Low'),
                         ('precipitation', 'Rain chance')):
        value = _trim(today.get(field), 'value')
        if value:
            if field == 'condition':
                value = weather_condition_words(value)
                value = _trim(value[:1].upper() + value[1:], 'value')
            elif field in ('high', 'low'):
                value = _trim(value + '°', 'value')
            elif field == 'precipitation':
                value = _trim(value + '%', 'value')
            rows.append({'label': _trim(label, 'label'), 'value': value})
    return _built('Weather', {'type': 'facts', 'rows': rows}, viewer)


def _week_dinners(args, result, viewer):
    rows = []
    for day in _rows(result, 'days'):
        names = [_trim(d.get('short_name') or d.get('name'), 'text') for d in _rows(day, 'dishes')]
        title = _trim(', '.join(n for n in names if n), 'text')
        try:
            dinner_date = date.fromisoformat(day.get('date') or '')
            weekday = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')[dinner_date.weekday()]
            month = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')[dinner_date.month - 1]
            label = f'{weekday} {dinner_date.day} {month}'
        except (ValueError, TypeError):
            label = day.get('weekday')
        label = _trim(label, 'time')
        if title and label:
            rows.append({'time': label, 'title': title})
    shown = rows[:built_cards.MAX_ROWS]
    title = f'Next {len(shown)} dinners' if len(rows) > len(shown) else "This week's dinners"
    return _built(title, {'type': 'times', 'rows': shown}, viewer)


def _places(args, result, viewer):
    from collections import Counter
    from services.agent_tools_v2 import place_distance

    listed = []
    for place in _rows(result, 'results'):
        name = _trim(place.get('name'), 'text')
        if not name:
            continue
        listed.append((name, place))
        if len(listed) == 5:
            break
    counts = Counter(name.casefold() for name, _ in listed)
    items = []
    for name, place in listed:
        short_address = _trim(place.get('short_address'), 'text') if counts[name.casefold()] > 1 else ''
        distance = (_trim(place['distance'], 'text') if 'distance' in place
                    else place_distance(place.get('distance_meters')))
        text = f'{name} · {short_address}' if short_address else name
        if distance:
            text = f'{text} ({distance})'
        items.append({'text': _trim(text, 'text')})
    return _built('Places', {'type': 'list', 'items': items}, viewer)


def _household(args, result, viewer):
    rows = []
    if result.get('statuses') == []:
        day = date.fromisoformat(result.get('date') or '')
        weekday = ('Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun')[day.weekday()]
        month = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')[day.month - 1]
        label = 'Today' if day == date.today() else f'{weekday} {day.day} {month}'
        rows.append({'label': _trim(label, 'label'), 'value': _trim('Normal day', 'value')})
    for status in _rows(result, 'statuses'):
        label = _trim(status.get('name'), 'label')
        member = _trim(status.get('member_name'), 'label')
        if member:
            member = member[:built_cards.LIMITS['label'] - 3]
            suffix = f' ({member})'
            label = (label[:built_cards.LIMITS['label'] - len(suffix)].rstrip() + suffix).strip()
        value = _trim('. '.join(v for v in (
            _trim(status.get('need_label'), 'value'), _trim(status.get('note'), 'value')) if v), 'value')
        if label and value:
            rows.append({'label': label, 'value': value})
    return _built('Household', {'type': 'facts', 'rows': rows[:built_cards.MAX_ROWS]}, viewer)


BUILT_READS = {
    'get_weather': _weather,
    'get_week_dinners': _week_dinners,
    'search_places': _places,
    'get_household_status': _household,
}


def _owns_drive(args, row, viewer):
    driver_id = row.get('driver_id')
    return _own_day(args, viewer) and (not driver_id or driver_id == viewer.get('driver_id'))


def _calendar_plan(args, viewer):
    """A single event can point to the Plan for its day."""
    if viewer.get('role') in ('helper', 'guest'):
        return None
    try:
        _, params = app_cards.validate('day', {'date': args.get('start_date') or 'today',
                                              'through': args.get('end_date')})
    except ValueError:
        # A range beyond the day card limit can still show an event.
        return None
    if 'through' not in params:
        return app_cards.message_card('plan_day', {'date': params['date']})


def _can_read_family_days(viewer):
    from services import scope
    from services.agent_router import _is_admin_member
    return _is_admin_member(viewer) and scope.can_see(viewer, 'calendar.events')


def settle_day_card(card, results, viewer, *, ask=None):
    """Apply day-read visibility and scope to cards selected by the model."""
    if not card:
        return None
    if card.get('card') != 'day':
        return card
    from services.day_range import HIDDEN_DAY_MESSAGE

    if any(signature.startswith('get_days:') and isinstance(result, dict)
           and result.get('status') == 'error' and result.get('message') == HIDDEN_DAY_MESSAGE
           for signature, result in results.items()):
        return None
    params = card['params']
    if viewer and _whole_day_ask(ask, personal=True) and re.search(r'\bweek\b', ask, re.I):
        words = (ask or '').casefold()
        if re.search(r'\b(?:our|the family|family week)\b', words) and _can_read_family_days(viewer):
            return {**card, **app_cards.message_card('day', {**params, 'scope': 'family'})}
        if re.search(r'\bmy\b', words) or not _can_read_family_days(viewer):
            return {**card, **app_cards.message_card('day', {k: v for k, v in params.items() if k != 'scope'})}
    if card.get('params', {}).get('scope') != 'family' or not viewer:
        return card
    own_days = False
    for signature, result in results.items():
        name, _, arguments = signature.partition(':')
        if name not in ('get_days', 'get_calendar_events'):
            continue
        try:
            args = json.loads(arguments)
        except ValueError:
            return card
        if not isinstance(args, dict) or not _own_day(args, viewer):
            return card
        if name == 'get_calendar_events' and _family_calendar(args):
            return card
        if name == 'get_days' and isinstance(result, dict):
            if result.get('member_id') not in (None, viewer.get('id')):
                return card
            own_days |= not result.get('error') and result.get('status', 'success') == 'success'
    if own_days:
        params = {key: value for key, value in card['params'].items() if key != 'scope'}
        return {**card, **app_cards.message_card('day', params)}
    return card


def day_summary(card, ask, viewer):
    """Describe a whole day or week from the calendar projection its card reads."""
    from services import day_range

    if not card or card.get('card') != 'day' or not _whole_day_ask(ask, personal=True):
        return None
    if re.search(r'\btonight\b', ask, re.I):
        return None
    today = date.today()
    params = card['params']
    through = params.get('through')
    family = params.get('scope') == 'family'
    if family and not _can_read_family_days(viewer):
        return None
    try:
        start = app_cards._day(params['date'], today)
        end = date.fromisoformat(through) if through else start
        if family:
            days = day_range.family_days(start, end, viewer=viewer)['days']
        else:
            days = day_range.member_days(viewer['id'], start, end, viewer=viewer)['days']
    except Exception:
        _log.warning('Could not summarize the attached day card.', exc_info=True)
        return None
    if len(days) != (end - start).days + 1 or any(
            day.get('unavailable') or day.get('hidden') or day.get('no_calendar') for day in days):
        return None

    rows = []
    lead_date = None
    now = datetime.now()
    for day in days:
        for row in day['rows']:
            # The week card leaves today's earlier timed rows out of its list.
            if through and day['date'] == str(today) and not row['all_day'] and row['state'] != 'active':
                finish = day_range._local_stamp(row.get('end') or row.get('start'))
                if row['state'] in ('past', 'completed', 'done') or (finish and finish < now):
                    continue
            if not rows:
                lead_date = day['date']
            rows.append(row)
    label = start.strftime('%A')
    if through:
        label = 'next week' if re.search(r'\bnext week\b', ask, re.I) else 'this week'
    elif start == today:
        label = 'today'
    elif (start - today).days == 1 and re.search(r'\btomorrow\b', ask, re.I):
        label = 'tomorrow'
    if not rows:
        return f'Nothing scheduled {label}.'
    noun = 'thing' if len(rows) == 1 else 'things'
    if through:
        prefix = (f'The family has {len(rows)} {noun} {label}' if family
                  else f'Your week has {len(rows)} {noun}')
        lead = rows[0]
        drawn_day = date.fromisoformat(lead_date)
        offset = (drawn_day - today).days
        lead_day = {0: ' today', 1: ' tomorrow'}.get(offset)
        if lead_day is None:
            lead_day = f" on {drawn_day:%A}"
    else:
        prefix = f'{len(rows)} {noun} {label}'
        lead = next((row for row in rows if not row.get('all_day') and row.get('start_label')), rows[0])
        lead_day = ''
    beginning = f'{prefix}, starting with '
    time_label = f" at {lead['start_label']}" if lead.get('start_label') and not lead.get('all_day') else ''
    if through and time_label:
        lead_start = day_range._local_stamp(lead.get('start'))
        if not lead_start or lead_start.date() != drawn_day:
            time_label = ''
    ending = f'{lead_day}{time_label}.'
    title = ' '.join(lead['title'].split())
    available = 159 - len(beginning) - len(ending)
    if len(title) > available:
        title = title[:available - 1].rstrip() + '…'
    return beginning + title + ending


def from_results(results, viewer, *, ask=None, reply=None, allow_empty_day=False):
    from services.agent_router import _is_admin_member, _may_show_card
    if not _may_show_card(viewer):
        return None
    name = None
    last = None
    for signature, result in results.items():
        tool, _, arguments = signature.partition(':')
        if (tool not in APP_CARD_READS and tool not in BUILT_READS and tool not in READS or name not in (None, tool)
                or not isinstance(result, dict) or result.get('error')
                or result.get('status', 'success') != 'success'):
            built_tool = next((sig.partition(':')[0] for sig in results
                               if sig.partition(':')[0] in BUILT_READS), None)
            if built_tool:
                _log.debug('Attached built card refused (tool=%s)', built_tool)
            return None
        name = tool
        last = arguments, result
    if last is None:
        return None
    if name in BUILT_READS:
        if not _is_admin_member(viewer):
            return None
        try:
            # Every call must be usable, even when a later repeat succeeds.
            for signature, result in results.items():
                args = json.loads(signature.partition(':')[2])
                if not isinstance(args, dict):
                    raise TypeError('Expected tool arguments')
                card = BUILT_READS[name](args, result, viewer)
                if card is None:
                    _log.warning('Attached built card refused (tool=%s)', name)
                    return None
            return card
        except (ValueError, TypeError):
            _log.warning('Attached built card refused (tool=%s)', name)
            return None
    arguments, result = last
    field = _ROWS.get(name)
    if field:
        rows = result.get(field)
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            return None
        if not rows and not (allow_empty_day and name == 'get_calendar_events' and _whole_day_ask(ask)):
            return None
    if name == 'get_shopping_list_items' and (not isinstance(result.get('items'), list)
            or not all(isinstance(row, dict) for row in result['items'])):
        return None
    try:
        args = json.loads(arguments)
        if not isinstance(args, dict):
            return None
        if len(results) == 1 and name in READS:
            if name not in ('get_calendar_events', 'get_drive_digest'):
                card = _from_record(name, args, result, viewer)
                if card is not None:
                    return card
            elif len(rows) == 1 and rows[0].get('id'):
                drive_ask = _is_drive_ask(ask)
                title = rows[0].get('title')
                if _event_read_failed(title, reply, ask):
                    return None
                named_in_ask = _title_in_reply(title, ask)
                family_read = _family_calendar(args)
                own_drive = drive_ask and not family_read and _owns_drive(args, rows[0], viewer)
                if drive_ask and family_read:
                    show_event = named_in_ask
                    if not show_event and name == 'get_calendar_events':
                        plan = _calendar_plan(args, viewer)
                        if plan is not None:
                            return plan
                        # A range has no single Plan day. Keep the record fallback.
                        show_event = True
                elif name == 'get_drive_digest':
                    show_event = drive_ask and not own_drive
                else:
                    show_event = not (family_read and _whole_day_ask(ask))
                    if own_drive:
                        plan = _calendar_plan(args, viewer)
                        if plan is not None:
                            return plan
                if show_event:
                    if reply is not None and not (named_in_ask or _title_in_reply(title, reply)):
                        return None
                    card = _from_record(name, args, result, viewer)
                    if card is not None or drive_ask:
                        return card
        if name not in APP_CARD_READS:
            return None
        choice = APP_CARD_READS[name](args, result, viewer)
        if choice is not None:
            card = app_cards.message_card(*choice)
            if card['card'] == 'day' and 'through' not in card['params'] and _is_drive_ask(ask):
                return app_cards.message_card('plan_day', {'date': card['params']['date']})
            return card
    except (ValueError, TypeError):
        _log.warning('Attached app card refused: invalid parameters (tool=%s)', name)
    return None
