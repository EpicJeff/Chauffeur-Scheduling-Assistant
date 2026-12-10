"""Conservative answer cards from one successful kind of read."""
import json
import logging
import math
import re
from datetime import date
from functools import partial
from services import app_cards, built_cards, rich_parts

_log = logging.getLogger(__name__)

READS = {'get_calendar_events': ('events', 'event'),
         'get_tonights_plate': ('dishes', 'dish'), 'suggest_dinner': ('dishes', 'dish'),
         'board_view': ('board_id', 'board')}


def _is_drive_ask(text):
    text = (text or '').lower()
    if re.search(r'\b(?:drive\s+(?:to|me)|navigate|directions)\b', text):
        return False
    return bool(re.search(
        r'\b(?:drive|drives|driving|driver|drivers|leave\s+by|when\s+do\s+i\s+leave|prep\s+kit)\b', text))


def _from_record(results, viewer, *, ask=None):
    from services.agent_router import _is_admin_member, _may_show_card
    if len(results) != 1 or not _may_show_card(viewer):
        return None
    reads = [(sig.split(':', 1)[0], sig.split(':', 1)[1], result) for sig, result in results.items()
             if sig.split(':', 1)[0] in READS]
    if len(reads) != 1:
        return None
    name, arguments, result = reads[0]
    if not isinstance(result, dict) or result.get('error') or result.get('status', 'success') != 'success':
        return None
    field, kind = READS[name]
    rows = ([{'id': result[field]}] if kind == 'board' and result.get(field) else result.get(field))
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict) or not rows[0].get('id'):
        return None
    record = rows[0]
    try:
        if name == 'get_calendar_events' and _is_drive_ask(ask):
            args = json.loads(arguments)
            # Shared day date/range normaliser: one-day ranges collapse; over-limit ranges keep the record card.
            try:
                _, params = app_cards.validate('day', {'date': args.get('start_date') or 'today',
                                                      'through': args.get('end_date')})
            except ValueError:
                # A range beyond the day card's limit can still have a record card.
                params = None
            if params is not None and 'through' not in params:
                choice = _drives({**args, 'target_date': params['date']}, result, viewer)
                return app_cards.message_card(*choice) if choice is not None else None
        if kind == 'dish':
            args = json.loads(arguments)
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


def _day(args, result, viewer, *, family=False):
    if viewer.get('role') in ('helper', 'guest') or not _own_day(args, viewer):
        return None
    params = {'date': args.get('start_date') or 'today'}
    if family and not str(args.get('member_name') or '').strip() and not args.get('driver_id'):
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
    items = []
    for place in _rows(result, 'results'):
        text = _trim(place.get('name'), 'text')
        if not text:
            continue
        distance = place.get('distance_meters')
        if (isinstance(distance, (int, float)) and not isinstance(distance, bool)
                and math.isfinite(distance) and distance > 0):
            miles = distance / 1609.344
            distance = '<0.1 mi' if miles < 0.1 else f'{miles:.1f} mi' if miles < 10 else f'{miles:.0f} mi'
            text = _trim(f'{text} ({distance})', 'text')
        items.append({'text': text})
        if len(items) == 5:
            break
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


def from_results(results, viewer, *, ask=None):
    from services.agent_router import _is_admin_member, _may_show_card
    if not _may_show_card(viewer):
        return None
    card = _from_record(results, viewer, ask=ask)
    if card is not None:
        return card
    name = None
    last = None
    for signature, result in results.items():
        tool, _, arguments = signature.partition(':')
        if (tool not in APP_CARD_READS and tool not in BUILT_READS or name not in (None, tool)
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
        if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
            return None
    if name == 'get_shopping_list_items' and (not isinstance(result.get('items'), list)
            or not all(isinstance(row, dict) for row in result['items'])):
        return None
    try:
        args = json.loads(arguments)
        if not isinstance(args, dict):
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
