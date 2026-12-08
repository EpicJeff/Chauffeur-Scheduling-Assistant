"""Talking to the card (services/card_talk.py), Argyle home piece 3.

Pinned:
  * deep_link(): adds card=<id> and card_<param>=<value> to the given path
    with ? or &, fills catalog defaults, refuses a card or parameter the
    catalog refuses;
  * static/pwa_cards.js PWA_CARD_PARAMS names exactly the catalog's
    parameters for every card;
  * screen_context(): catalog cards come back checked with their title;
    built cards come back as title + plain lines (refs as "(kind id)"),
    capped; markup, unknown cards, bad params and non-objects are None,
    never an exception;
  * context_prompt(): names the card and its params, or lists the built
    card's lines; '' for None;
  * validate_offer(): a propose button with the label required.

Run from chauffeur/:  python tests/test_card_talk.py
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from services import app_cards, card_talk  # noqa: E402

BUILT = {
    'kind': 'built_card', 'as_of': '2026-12-08T09:00:00',
    'header': {'label': 'This week', 'title': 'Driving this week', 'line': 'Five drives so far.'},
    'parts': [
        {'type': 'number', 'value': '5', 'caption': 'drives'},
        {'type': 'facts', 'rows': [{'label': 'Longest', 'value': 'Swim, 40 min'}]},
        {'type': 'list', 'items': [{'text': 'Take bins out', 'ref': {'kind': 'chore', 'id': 'ch_1'}},
                                   {'text': 'Call the school'}]},
        {'type': 'times', 'rows': [{'time': '4:10', 'title': 'Practice'}]},
        {'type': 'note', 'text': 'Thursday is the busy one.'},
    ],
    'buttons': [], 'sources': [],
}


def raises(fn, needle):
    try:
        fn()
    except ValueError as e:
        assert needle in str(e), f'{e!r} lacks {needle!r}'
        return
    raise AssertionError('accepted')


def test_deep_link():
    assert card_talk.deep_link('drive', {'event_id': 'ev1'}) == '/app?card=drive&card_event_id=ev1'
    assert card_talk.deep_link('drive', {'event_id': 'ev1', 'leg_id': 'l:2'}, '/app') == \
        '/app?card=drive&card_event_id=ev1&card_leg_id=l%3A2'
    assert card_talk.deep_link('chores', {'segment': 'check'}, '/app?view=chores') == \
        '/app?view=chores&card=chores&card_segment=check'
    assert card_talk.deep_link('needs_you', None, '/app?view=family') == '/app?view=family&card=needs_you'
    assert card_talk.deep_link('day', {}) == '/app?card=day&card_date=today'
    raises(lambda: card_talk.deep_link('weather'), 'There is no weather card')
    raises(lambda: card_talk.deep_link('drive', {}), 'needs its event_id')


def test_phone_params_match_catalog():
    with open(os.path.join(ROOT, 'static', 'pwa_cards.js'), encoding='utf-8') as f:
        src = f.read()
    m = re.search(r'const PWA_CARD_PARAMS = \{(.*?)\};', src, re.S)
    assert m, 'PWA_CARD_PARAMS missing from pwa_cards.js'
    phone = {k: re.findall(r"'([a-z_]+)'", v)
             for k, v in re.findall(r'([a-z_]+): \[([^\]]*)\]', m.group(1))}
    server = {cid: list(meta['params']) for cid, meta in app_cards.CATALOG.items()}
    assert phone == server, (phone, server)


def test_screen_context_catalog():
    assert card_talk.screen_context({'kind': 'card', 'card': 'drive', 'params': {'event_id': 'ev1'}}) == {
        'kind': 'card', 'card': 'drive', 'params': {'event_id': 'ev1'}, 'title': 'Drive'}
    assert card_talk.screen_context({'kind': 'card', 'card': 'day'}) == {
        'kind': 'card', 'card': 'day', 'params': {'date': 'today'}, 'title': 'Your day'}
    for bad in (None, 'drive', [], {}, {'kind': 'card', 'card': 'weather'},
                {'kind': 'card', 'card': 'drive', 'params': {}},
                {'kind': 'card', 'card': 'lists', 'params': {'list_id': '<script>'}},
                {'kind': 'drive', 'event_id': 'ev1'}):
        assert card_talk.screen_context(bad) is None, bad


def test_screen_context_built():
    ctx = card_talk.screen_context({'kind': 'built_card', 'card': BUILT})
    assert ctx == {'kind': 'built_card', 'title': 'Driving this week', 'lines': [
        'This week', 'Five drives so far.', '5 drives', 'Longest: Swim, 40 min',
        'Take bins out (chore ch_1)', 'Call the school', '4:10 Practice', 'Thursday is the busy one.']}, ctx
    with_offer = dict(BUILT, offer={'label': 'x', 'action_type': 'create_event', 'summary': 's', 'payload': {}})
    assert card_talk.screen_context({'kind': 'built_card', 'card': with_offer})['title'] == 'Driving this week'
    bad = dict(BUILT, parts=[{'type': 'note', 'text': '<b>hi</b>'}])
    assert card_talk.screen_context({'kind': 'built_card', 'card': bad}) is None
    assert card_talk.screen_context({'kind': 'built_card', 'card': 'nope'}) is None
    assert card_talk.screen_context({'kind': 'built_card', 'card': {'header': 1}}) is None
    many = dict(BUILT, parts=[{'type': 'list', 'items': [{'text': 'x' * 150} for _ in range(20)]}] * 3)
    lines = card_talk.screen_context({'kind': 'built_card', 'card': many})['lines']
    assert len(lines) <= card_talk.MAX_CONTEXT_LINES
    assert sum(map(len, lines)) <= card_talk.MAX_CONTEXT_CHARS


def test_context_prompt():
    assert card_talk.context_prompt(None) == ''
    assert card_talk.context_prompt({'kind': 'other'}) == ''
    text = card_talk.context_prompt({'kind': 'card', 'card': 'drive', 'params': {'event_id': 'ev1'},
                                     'title': 'Drive'})
    assert 'looking at the Drive card (event_id=ev1)' in text, text
    assert 'that, this, it' in text
    text = card_talk.context_prompt(card_talk.screen_context({'kind': 'built_card', 'card': BUILT}))
    assert '"Driving this week"' in text and '- Take bins out (chore ch_1)\n' in text, text


def test_validate_offer():
    offer = card_talk.validate_offer({'label': 'Ask Dana to cover it?', 'action_type': 'create_event',
                                      'summary': 'Dana covers practice', 'payload': {'title': 'x'}})
    assert offer == {'label': 'Ask Dana to cover it?', 'action_type': 'create_event',
                     'summary': 'Dana covers practice', 'payload': {'title': 'x'}}, offer
    raises(lambda: card_talk.validate_offer({'action_type': 'create_event', 'summary': 's'}), 'needs a label')
    raises(lambda: card_talk.validate_offer({'label': ' ', 'action_type': 'create_event', 'summary': 's'}),
           'needs a label')
    raises(lambda: card_talk.validate_offer('x'), 'must be an object')
    raises(lambda: card_talk.validate_offer({'label': 'Go', 'action_type': 'rm_rf', 'summary': 's'}),
           'not a proposable action')
    raises(lambda: card_talk.validate_offer({'label': 'Go', 'action_type': 'create_event',
                                             'summary': 's', 'url': 'x'}), 'url')


if __name__ == '__main__':
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith('test_') and callable(fn):
            try:
                fn()
                print(f'  ok    {name}')
            except Exception as e:  # noqa: BLE001
                failed += 1
                print(f'  FAIL  {name}: {e!r}')
    sys.exit(1 if failed else 0)
