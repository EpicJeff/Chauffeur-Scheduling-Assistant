"""A conservative fallback when one successful read identifies one record."""
import json
import logging
from services import app_cards, built_cards, rich_parts

_log = logging.getLogger(__name__)

READS = {'get_calendar_events': ('events', 'event'), 'get_drive_digest': ('events', 'event'),
         'get_tonights_plate': ('dishes', 'dish'), 'suggest_dinner': ('dishes', 'dish'),
         'board_view': ('board_id', 'board')}


def from_results(results, viewer):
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
