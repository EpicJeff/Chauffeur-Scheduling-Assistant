"""Conservative answer cards from one successful kind of read."""
import json
import logging
from services import app_cards, built_cards, rich_parts

_log = logging.getLogger(__name__)

READS = {'get_calendar_events': ('events', 'event'), 'get_drive_digest': ('events', 'event'),
         'get_tonights_plate': ('dishes', 'dish'), 'suggest_dinner': ('dishes', 'dish'),
         'board_view': ('board_id', 'board')}


def _from_record(results, viewer):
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


def _day(args, result, viewer):
    if viewer.get('role') in ('helper', 'guest') or not _own_day(args, viewer):
        return None
    params = {'date': args.get('start_date') or 'today'}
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


APP_CARD_READS = {
    'get_calendar_events': _day,
    'get_days': _day,
    'get_drive_digest': _drives,
    'list_chores': _chores,
    'get_tonights_plate': _meal,
    'get_shopping_list_items': _lists,
    'list_open_findings': lambda args, result, viewer: ('needs_you', {}) if result.get('count', 0) > 0 else None,
}

_ROWS = {'get_calendar_events': 'events', 'get_days': 'days', 'get_drive_digest': 'events',
         'list_chores': 'chores', 'get_tonights_plate': 'dishes'}


def from_results(results, viewer):
    from services.agent_router import _may_show_card
    if not _may_show_card(viewer):
        return None
    card = _from_record(results, viewer)
    if card is not None:
        return card
    name = None
    last = None
    for signature, result in results.items():
        tool, _, arguments = signature.partition(':')
        if (tool not in APP_CARD_READS or name not in (None, tool)
                or not isinstance(result, dict) or result.get('error')
                or result.get('status', 'success') != 'success'):
            return None
        name = tool
        last = arguments, result
    if last is None:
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
            return app_cards.message_card(*choice)
    except ValueError:
        _log.warning('Attached app card refused: invalid parameters (tool=%s)', name)
    return None
