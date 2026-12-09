"""Cards Argyle builds (services/built_cards.py), the contract every
`compose_card` call passes through (docs/design/argyle-home.md, piece 2).

Pinned:
  * a full card with every part and button kind validates to the documented
    shape, with `kind` 'built_card' and a server `as_of`;
  * refusals, each with a plain sentence: unknown key, unknown part or button,
    markup or a link in any string, over-long text, too many parts, a source
    that is not a read-only tool, a bind naming a missing source, a bad path,
    an open_card the catalog refuses, an unknown screen, a non-proposable
    action, an unknown member when the family is given;
  * every SOURCE_TOOLS name has a TOOL_HANDLERS entry, and none is a write;
  * keepable(): needs a source and a bind or each;
  * resolve(): binds and each fill from results, a miss shows MISSING, each
    caps rows, markup read from a tool is not drawn, the input is not mutated;
  * tool_description() names every part, button and source tool.

Run from chauffeur/:  python tests/test_built_cards.py
"""
import copy
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from services import built_cards  # noqa: E402

NOW = datetime(2026, 12, 8, 16, 12)
FAMILY = {'m_robin', 'm_sam'}
LONG_EVENT_ID = ('0123456789abcdef' * 4
                 + '@group.calendar.google.com::abcdefghij0123456789klmnop_20261209T220000Z')


def full_card():
    return {
        'header': {'label': 'This week', 'title': 'Driving so far', 'line': 'Mostly school runs.'},
        'sources': [{'tool': 'get_drive_digest', 'args': {'days': 7}},
                    {'tool': 'list_chores', 'args': {}}],
        'parts': [
            {'type': 'number', 'value': '142 mi', 'caption': 'driven this week', 'bind': '0:totals.miles'},
            {'type': 'facts', 'rows': [{'label': 'Robin', 'value': '9 legs', 'member': 'm_robin'}],
             'each': {'from': '0:drivers', 'label': 'name', 'value': 'legs', 'member': 'member_id'}},
            {'type': 'list', 'items': [{'text': 'Empty the dishwasher', 'ref': {'kind': 'chore', 'id': 'c1'}}],
             'each': {'from': '1:chores', 'text': 'title', 'ref_kind': 'chore', 'ref_id': 'id'}},
            {'type': 'times', 'rows': [{'time': '3:40', 'title': 'Leave for practice'}]},
            {'type': 'people', 'members': ['m_robin', 'm_sam']},
            {'type': 'image', 'source': 'avatar', 'id': 'm_sam'},
            {'type': 'note', 'text': 'Thursday is the busiest day.'},
        ],
        'buttons': [
            {'kind': 'open_card', 'label': 'Plan', 'card': 'plan_day', 'params': {'date': 'tomorrow'}},
            {'kind': 'open_screen', 'label': 'Drives', 'screen': 'drives'},
            {'kind': 'reply', 'label': 'Last week?', 'text': 'And last week?'},
        ],
    }


def refused(card, needle, **kw):
    try:
        built_cards.validate(card, now=NOW, **kw)
    except ValueError as e:
        assert needle.lower() in str(e).lower(), f'{e!r} lacks {needle!r}'
        assert str(e)[0].isupper() or str(e)[0] in "'\"0123456789", f'not a sentence: {e!r}'
        return
    raise AssertionError(f'accepted, wanted refusal with {needle!r}')


def test_full_card_validates():
    card = built_cards.validate(full_card(), member_ids=FAMILY, now=NOW)
    assert card['kind'] == 'built_card'
    assert card['as_of'] == '2026-12-08T16:12:00'
    assert card['header'] == {'label': 'This week', 'title': 'Driving so far', 'line': 'Mostly school runs.'}
    assert [p['type'] for p in card['parts']] == ['number', 'facts', 'list', 'times', 'people', 'image', 'note']
    assert card['parts'][0] == {'type': 'number', 'value': '142 mi', 'caption': 'driven this week',
                                'bind': '0:totals.miles'}
    assert card['parts'][2]['each'] == {'from': '1:chores', 'text': 'title', 'ref_kind': 'chore', 'ref_id': 'id'}
    assert card['buttons'][0] == {'kind': 'open_card', 'label': 'Plan', 'card': 'plan_day',
                                  'params': {'date': 'tomorrow'}}
    assert card['sources'][0] == {'tool': 'get_drive_digest', 'args': {'days': 7}}
    assert built_cards.message_card(full_card(), now=NOW) == built_cards.validate(full_card(), now=NOW)


def test_minimal_card():
    card = built_cards.validate({'header': {'title': 'Hi'}, 'parts': [{'type': 'note', 'text': 'x'}]}, now=NOW)
    assert card['buttons'] == [] and card['sources'] == []
    assert card['header'] == {'title': 'Hi'}


def test_propose_button():
    from services import chat_actions
    action = sorted(chat_actions.ADMIN_ACTIONS)[0]
    c = full_card()
    c['buttons'] = [{'kind': 'propose', 'label': 'Do it', 'action_type': action,
                     'summary': 'Swap drivers', 'payload': {'a': 1}}]
    card = built_cards.validate(c, now=NOW)
    assert card['buttons'][0]['action_type'] == action
    c['buttons'][0]['action_type'] = 'drop_tables'
    refused(c, 'not a proposable action')
    c['buttons'][0]['action_type'] = ['create_event']
    refused(c, 'not a proposable action')
    c['buttons'][0]['action_type'] = action
    c['buttons'][0]['payload'] = {'x': 'y' * 5000}
    refused(c, 'larger than')


def test_refusals():
    def mut(fn):
        c = full_card()
        fn(c)
        return c
    refused(mut(lambda c: c.update(html='<b>')), 'takes no html')
    refused(mut(lambda c: c['header'].pop('title')), 'needs a title')
    refused(mut(lambda c: c.update(parts=[])), 'at least 1')
    refused(mut(lambda c: c.update(parts=[{'type': 'note', 'text': 'x'}] * 9)), 'at most 8')
    refused(mut(lambda c: c['parts'].append({'type': 'chart'})), "part's type")
    refused(mut(lambda c: c['buttons'].append({'kind': 'link', 'label': 'x'})), "button's kind")
    refused(mut(lambda c: c['header'].update(title='<script>x</script>')), 'no links or markup')
    refused(mut(lambda c: c['parts'][6].update(text='see https://example.com')), 'no links or markup')
    refused(mut(lambda c: c['parts'][6].update(text='go to www.example.com')), 'no links or markup')
    refused(mut(lambda c: c['header'].update(title='x' * 81)), 'longer than 80')
    refused(mut(lambda c: c['parts'][0].update(value={'a': 1})), 'plain text')
    refused(mut(lambda c: c['parts'][0].update(extra=1)), 'takes no extra')
    refused(mut(lambda c: c['sources'].append({'tool': 'send_direct_message', 'args': {}})), 'read-only tools')
    refused(mut(lambda c: c['parts'][0].update(bind='5:totals')), 'does not have')
    refused(mut(lambda c: c['parts'][0].update(bind='totals.miles')), 'bind path')
    refused(mut(lambda c: c['parts'][0].update(bind='0:a.b.c.d.e.f.g')), 'bind path')
    refused(mut(lambda c: c['parts'][2]['each'].pop('ref_id')), 'together')
    refused(mut(lambda c: c['parts'][2]['items'][0]['ref'].update(kind='event')), "ref's kind")
    refused(mut(lambda c: c['parts'][5].update(source='url')), "image's source")
    refused(mut(lambda c: c['parts'][3].update(rows=[])), 'needs rows')
    refused(mut(lambda c: c['buttons'][0].update(card='nope')), 'no nope card')
    refused(mut(lambda c: c['buttons'][1].update(screen='admin')), 'screen is one of')
    refused(mut(lambda c: c['parts'][4].update(members=['m_kim'])), 'not a family member', member_ids=FAMILY)
    refused(mut(lambda c: c['parts'][5].update(id='m_kim')), 'not a family member', member_ids=FAMILY)
    refused('not a card', 'must be an object')


def test_validate_proposal():
    from services import chat_actions
    body = {'action_type': sorted(chat_actions.ADMIN_ACTIONS)[0],
            'summary': 'Swap drivers', 'payload': {'a': 1}}
    before = copy.deepcopy(body)
    assert built_cards.validate_proposal(body) == {'label': 'Propose', **body}
    assert body == before
    assert built_cards.validate_proposal({**body, 'label': '  Do it  '}) == {'label': 'Do it', **body}
    for extra in ({'extra': True}, {'kind': 'propose'}, {'kind': 'reply'}):
        try:
            built_cards.validate_proposal({**body, **extra})
        except ValueError as e:
            assert 'takes no ' + next(iter(extra)) in str(e)
        else:
            raise AssertionError(f'accepted unknown proposal fields: {extra}')


def test_proposal_payload_and_source_args_require_objects():
    from services import chat_actions
    proposal = {'action_type': sorted(chat_actions.ADMIN_ACTIONS)[0], 'summary': 'Swap drivers'}
    assert built_cards.validate_proposal(proposal)['payload'] == {}
    for value in (None, {}, [], '', 0, False):
        c = full_card()
        c['sources'][0]['args'] = value
        c['buttons'] = [{'kind': 'propose', 'label': 'Propose', **proposal, 'payload': value}]
        if value is None or isinstance(value, dict):
            clean = built_cards.validate(c, now=NOW)
            assert clean['sources'][0]['args'] == {}
            assert clean['buttons'][0]['payload'] == {}
            assert built_cards.validate_proposal({**proposal, 'payload': value})['payload'] == {}
        else:
            c['sources'][0]['args'] = {}
            refused(c, "A proposal's payload must be an object.")
            try:
                built_cards.validate_proposal({**proposal, 'payload': value})
            except ValueError as e:
                assert str(e) == "A proposal's payload must be an object."
            else:
                raise AssertionError(f'accepted non-object payload: {value!r}')
            c['buttons'] = []
            c['sources'][0]['args'] = value
            refused(c, "A source's args must be an object.")
    c = full_card()
    c['sources'][0].pop('args')
    assert built_cards.validate(c, now=NOW)['sources'][0]['args'] == {}


def test_source_tools_are_real_reads():
    from services import agent_tools_v2
    for name in built_cards.SOURCE_TOOLS:
        assert name in agent_tools_v2.TOOL_HANDLERS, name
        assert name.startswith(('get_', 'list_')), name


def test_keepable():
    assert built_cards.keepable(built_cards.validate(full_card(), now=NOW))
    c = full_card()
    c['sources'] = []
    c['parts'] = [{'type': 'note', 'text': 'x'}]
    assert not built_cards.keepable(built_cards.validate(c, now=NOW))
    c['sources'] = [{'tool': 'get_weather', 'args': {}}]
    assert not built_cards.keepable(built_cards.validate(c, now=NOW))
    c['parts'] = [{'type': 'facts', 'rows': [{'label': 'High', 'value': '40', 'bind': '0:days.0.high'}]}]
    assert built_cards.keepable(built_cards.validate(c, now=NOW))


def test_resolve():
    card = built_cards.validate(full_card(), now=NOW)
    before = copy.deepcopy(card)
    results = [
        {'totals': {'miles': 151}, 'drivers': [
            {'name': 'Robin', 'legs': 10, 'member_id': 'm_robin'},
            {'name': 'Sam', 'legs': 2, 'member_id': '<bad id>'}]},
        {'chores': [{'title': f'Chore {i}', 'id': f'c{i}'} for i in range(30)]
         + [{'title': '<img src=x>', 'id': 'z'}]},
    ]
    later = datetime(2026, 12, 9, 7, 0)
    fresh = built_cards.resolve(card, results, now=later)
    assert card == before, 'resolve mutated its input'
    assert fresh['as_of'] == '2026-12-09T07:00:00'
    assert fresh['parts'][0]['value'] == '151'
    assert fresh['parts'][1]['rows'] == [{'label': 'Robin', 'value': '10', 'member': 'm_robin'},
                                         {'label': 'Sam', 'value': '2'}]
    items = fresh['parts'][2]['items']
    assert len(items) == built_cards.MAX_ITEMS
    assert items[0] == {'text': 'Chore 0', 'ref': {'kind': 'chore', 'id': 'c0'}}
    assert fresh['parts'][3] == card['parts'][3], 'unbound part changed'
    # a miss: scalar shows MISSING, each shows no rows; markup is never drawn
    empty = built_cards.resolve(card, [{}, {'chores': [{'title': '<b>x</b>', 'id': 'q'}]}], now=later)
    assert empty['parts'][0]['value'] == built_cards.MISSING
    assert empty['parts'][1]['rows'] == []
    assert empty['parts'][2]['items'] == [{'text': built_cards.MISSING, 'ref': {'kind': 'chore', 'id': 'q'}}]
    assert built_cards.resolve(card, [], now=later)['parts'][0]['value'] == built_cards.MISSING


def test_tool_description():
    text = built_cards.tool_description()
    assert text.startswith('card = {header: {title, label?, line?}, parts: [{type:')
    for word in built_cards.PART_TYPES + built_cards.BUTTON_KINDS + built_cards.SOURCE_TOOLS:
        assert word in text, word
    for kind in built_cards.PART_TYPES:
        assert '{type: "' + kind + '"' in text, kind
    for kind in built_cards.BUTTON_KINDS:
        assert '{kind: "' + kind + '", label,' in text, kind


def test_card_shape_and_repair_hints():
    for kind in built_cards.PART_TYPES:
        refused({kind: {}}, f'Put {kind} inside parts as {{type: "{kind}", ...}}; '
                'a built card takes: buttons, header, parts, sources.')
    for header in (None, {}, {'title': ''}, {'title': '  '}):
        refused({'header': header, 'parts': [{'type': 'note', 'text': 'Details'}]},
                'The card needs a title. The card needs header: {title: "..."}.')
    clean = built_cards.validate({
        'header': {'title': 'Schedule', 'label': 'Today', 'line': 'One event.'},
        'parts': [{'type': 'facts', 'rows': [{'label': 'Place', 'value': 'Demo Gym'}]},
                  {'type': 'list', 'items': [{'text': 'Pack a bag'}]}],
        'buttons': [{'kind': 'reply', 'label': 'Tomorrow', 'text': 'Show tomorrow'}],
        'sources': [{'tool': 'get_calendar_events', 'args': {}}],
    }, now=NOW)
    assert clean['header']['title'] == 'Schedule'
    assert clean['parts'][0]['rows'][0]['value'] == 'Demo Gym'
    assert clean['buttons'][0]['kind'] == 'reply'


def test_resolve_item_ref_requires_string_or_integer_not_bool():
    card = built_cards.validate(full_card(), now=NOW)
    ids = [True, False, 0, 17, 'c1', None, 1.5, {}, [], '<bad id>']
    fresh = built_cards.resolve(card, [{}, {'chores': [{'title': 'Task', 'id': rid} for rid in ids]}])
    for rid, item in zip(ids, fresh['parts'][2]['items']):
        if type(rid) in (str, int) and rid != '<bad id>':
            assert item['ref'] == {'kind': 'chore', 'id': str(rid)}, rid
        else:
            assert 'ref' not in item, rid


def test_calendar_ids_in_rich_parts_and_bound_refs():
    leg_id = f'route_{LONG_EVENT_ID}_{LONG_EVENT_ID}_1'
    head = {'header': {'title': 'Calendar'}}
    for event_id in (LONG_EVENT_ID, 'e' * 400):
        parts = [{'type': 'event', 'id': event_id, 'leg_id': leg_id},
                 {'type': 'place', 'event_id': event_id, 'leg_id': leg_id}]
        assert built_cards.message_card({**head, 'parts': parts})['parts'] == parts
    for bad in ('bad/id', 'bad id', 'bad?id', '<bad>', 'bad#id', 'bad&id', 'bad=id', 'e' * 401):
        for part in ({'type': 'event', 'id': bad}, {'type': 'place', 'event_id': bad},
                     {'type': 'event', 'id': LONG_EVENT_ID, 'leg_id': bad}):
            refused({**head, 'parts': [part]}, 'not a valid id')
    card = built_cards.validate(full_card(), now=NOW)
    fresh = built_cards.resolve(card, [{'drivers': [{'name': 'Adult', 'legs': 1, 'member_id': LONG_EVENT_ID}]},
                                       {'chores': [{'title': 'Task', 'id': LONG_EVENT_ID}]}])
    assert fresh['parts'][1]['rows'][0]['member'] == LONG_EVENT_ID
    assert fresh['parts'][2]['items'][0]['ref']['id'] == LONG_EVENT_ID


def test_rich_parts():
    """Rich parts name a record; the server fills `data` (docs/design/argyle-cards-fit.md)."""
    card = built_cards.validate({
        'header': {'title': 'Swim meet'},
        'parts': [{'type': 'event', 'id': 'ev1', 'leg_id': 'leg-out'},
                  {'type': 'place', 'event_id': 'ev1'},
                  {'type': 'dish', 'id': 'dish_7'},
                  {'type': 'person', 'id': 'm_sam'},
                  {'type': 'board', 'id': 'b1'}],
    }, member_ids=FAMILY, now=NOW)
    assert card['parts'] == [{'type': 'event', 'id': 'ev1', 'leg_id': 'leg-out'},
                             {'type': 'place', 'event_id': 'ev1'},
                             {'type': 'dish', 'id': 'dish_7'},
                             {'type': 'person', 'id': 'm_sam'},
                             {'type': 'board', 'id': 'b1'}], card['parts']
    head = {'header': {'title': 'T'}}
    refused({**head, 'parts': [{'type': 'event', 'id': 'ev1', 'data': {'title': 'x'}}]}, 'takes no data')
    refused({**head, 'parts': [{'type': 'dish', 'id': 'd1', 'image_url': 'https://x'}]}, 'takes no image_url')
    refused({**head, 'parts': [{'type': 'place'}]}, 'exactly one')
    place = {'type': 'place', 'place_id': '0123456789abcdef'}
    assert built_cards.validate({**head, 'parts': [place]})['parts'] == [place]
    refused({**head, 'parts': [{**place, 'event_id': 'ev1'}]}, 'exactly one')
    refused({**head, 'parts': [{**place, 'leg_id': 'leg1'}]}, 'leg_id')
    refused({**head, 'parts': [{**place, 'place_id': '../bad'}]}, 'not a valid id')
    assert 'place_id' not in built_cards.tool_description()
    refused({**head, 'parts': [{'type': 'event', 'id': '<b>'}]}, 'not a valid id')
    refused({**head, 'parts': [{'type': 'person', 'id': 'm_stranger'}]}, 'not a family member',
            member_ids=FAMILY)
    assert not built_cards.keepable(card)

    saved = dict(built_cards.RICH_RESOLVERS)
    try:
        seen = []
        built_cards.RICH_RESOLVERS.clear()
        built_cards.RICH_RESOLVERS['event'] = lambda part, viewer: (
            seen.append((part, viewer)) or {'title': 'Swim meet', 'start': '2026-12-08T17:00'})
        built_cards.RICH_RESOLVERS['dish'] = lambda part, viewer: 1 / 0
        built_cards.RICH_RESOLVERS['board'] = lambda part, viewer: 'not a dict'
        out = built_cards.resolve_rich(card, {'id': 'm_robin'})
        assert seen == [({'type': 'event', 'id': 'ev1', 'leg_id': 'leg-out'}, {'id': 'm_robin'})], seen
        assert out['parts'][0]['data'] == {'title': 'Swim meet', 'start': '2026-12-08T17:00'}
        assert out['parts'][1]['data'] is None, 'no resolver -> None'
        assert out['parts'][2]['data'] is None, 'a raising resolver -> None'
        assert out['parts'][4]['data'] is None, 'a non-dict -> None'
        assert 'data' not in card['parts'][0], 'resolve_rich must not touch its input'
    finally:
        built_cards.RICH_RESOLVERS.clear()
        built_cards.RICH_RESOLVERS.update(saved)


if __name__ == '__main__':
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            try:
                fn()
                print('ok', name)
            except Exception as e:  # noqa: BLE001
                failed += 1
                print('FAIL', name, repr(e))
    sys.exit(1 if failed else 0)
