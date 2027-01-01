"""Argyle home's card catalog (services/app_cards.py), the contract every
`show_card` call passes through (docs/design/argyle-home.md).

Pinned:
  * the catalog ids, in order, and that static/pwa_cards.js PWA_CARD_IDS
    lists exactly the same ids (the phone can draw every card the server
    allows, and nothing else);
  * validate(): unknown card, unknown parameter, bad date, bad enum, bad id
    and a missing required id each raise ValueError with a plain sentence;
    dates default to 'today', enums to their first value, optional ids drop
    out; 'Tomorrow' is lowered;
  * message_card(): {'kind': 'app_card', 'card', 'params', 'title'};
  * tool_description() names every card.

Run from chauffeur/:  python tests/test_app_cards.py
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from services import app_cards  # noqa: E402

EXPECTED = ['next_thing', 'needs_you', 'day', 'plan_day', 'drive',
            'chores', 'lists', 'tasks', 'projects', 'rewards', 'meal', 'house_ask', 'fun']


def refused(card, params, needle):
    try:
        app_cards.validate(card, params)
    except ValueError as e:
        assert needle in str(e), f'{card} {params}: {e!r} lacks {needle!r}'
        return
    raise AssertionError(f'{card} {params} was accepted')


def test_ids_match_the_phone():
    assert app_cards.CARD_IDS == EXPECTED, app_cards.CARD_IDS
    with open(os.path.join(ROOT, 'static', 'pwa_cards.js'), encoding='utf-8') as f:
        src = f.read()
    m = re.search(r'const PWA_CARD_IDS = \[(.*?)\];', src, re.S)
    assert m, 'PWA_CARD_IDS missing from pwa_cards.js'
    phone = re.findall(r"'([a-z_]+)'", m.group(1))
    assert phone == EXPECTED, phone


def test_validate_defaults():
    assert app_cards.validate('fun') == ('fun', {})
    assert app_cards.validate('fun', {'batch': 'batch-1', 'idea': 'idea-1'}) == (
        'fun', {'batch': 'batch-1', 'idea': 'idea-1'})
    refused('fun', {'batch': 'not an id'}, 'batch')
    assert app_cards.validate('day') == ('day', {'date': 'today'})
    assert app_cards.validate('day', {'scope': 'family'}) == ('day', {'date': 'today', 'scope': 'family'})
    for scope in ('mine', 'all', 'other', '', ' ', False):
        refused('day', {'scope': scope}, 'scope')
    assert app_cards.validate('plan_day', {'date': 'Tomorrow'}) == ('plan_day', {'date': 'tomorrow'})
    assert app_cards.validate('day', {'date': '2026-12-09'}) == ('day', {'date': '2026-12-09'})
    assert app_cards.validate('chores') == ('chores', {'segment': 'mine'})
    assert app_cards.validate('chores', {'segment': 'CHECK'}) == ('chores', {'segment': 'check'})
    assert app_cards.validate('lists') == ('lists', {})
    assert app_cards.validate('projects') == ('projects', {})
    assert app_cards.validate('projects', {'project_id': 'p1', 'board_id': 'b1'}) == (
        'projects', {'project_id': 'p1', 'board_id': 'b1'})
    assert app_cards.validate('lists', {'list_id': 'abc123'}) == ('lists', {'list_id': 'abc123'})
    assert app_cards.validate(' needs_you ', None) == ('needs_you', {})
    assert app_cards.validate('drive', {'event_id': 'ev_1:pickup'}) == ('drive', {'event_id': 'ev_1:pickup'})
    assert app_cards.validate('drive', {'event_id': 'ev_1', 'leg_id': 'leg_2'}) == (
        'drive', {'event_id': 'ev_1', 'leg_id': 'leg_2'})


def test_drive_calendar_ids():
    event_id = ('0123456789abcdef' * 4
                + '@group.calendar.google.com::abcdefghij0123456789klmnop_20261209T220000Z')
    params = {'event_id': event_id, 'leg_id': f'route_{event_id}_{event_id}_1'}
    assert app_cards.message_card('drive', params)['params'] == params
    assert app_cards.validate('drive', {'event_id': 'e' * 400})[1]['event_id'] == 'e' * 400
    for bad in ('bad/id', 'bad id', 'bad?id', '<bad>', 'bad#id', 'bad&id', 'bad=id', 'e' * 401):
        refused('drive', {'event_id': bad}, 'not a valid id')
        refused('drive', {'event_id': event_id, 'leg_id': bad}, 'not a valid id')


def test_validate_refusals():
    refused('weather', {}, 'There is no weather card')
    refused('', {}, 'There is no unnamed card')
    refused('day', {'when': 'today'}, 'takes no when')
    refused('day', {'date': 'next week'}, 'today, tomorrow, a weekday or YYYY-MM-DD')
    refused('meal', {'date': 'thursdays'}, 'today, tomorrow, a weekday or YYYY-MM-DD')
    refused('chores', {'segment': 'all'}, 'mine, available, check')
    refused('drive', {}, 'needs its event_id')
    refused('drive', {'event_id': 'ev_1', 'leg_id': '<script>'}, 'not a valid id')
    refused('lists', {'list_id': '<script>'}, 'not a valid id')
    refused('projects', {'project_id': '<script>'}, 'not a valid id')
    refused('projects', {'board_id': '<script>'}, 'not a valid id')
    refused('day', ['today'], 'must be an object')


def test_weekday_dates():
    from datetime import date
    tue = date(2026, 12, 8)  # a Tuesday
    assert app_cards.weekday_date('Thursday', tue) == '2026-12-10'
    assert app_cards.weekday_date('tuesday', tue) == '2026-12-08', 'today counts'
    assert app_cards.weekday_date('monday', tue) == '2026-12-14'
    assert app_cards.weekday_date('someday', tue) is None
    assert app_cards.validate('day', {'date': 'Thursday'}, today=tue) == ('day', {'date': '2026-12-10'})
    assert app_cards.validate('plan_day', {'date': 'friday'}, today=tue) == ('plan_day', {'date': '2026-12-11'})
    assert app_cards.validate('meal', {}, today=tue) == ('meal', {'date': 'today'})
    assert app_cards.validate('meal', {'date': 'sunday'}, today=tue) == ('meal', {'date': '2026-12-13'})
    assert app_cards.message_card('meal', {'date': 'tomorrow'}) == {
        'kind': 'app_card', 'card': 'meal', 'params': {'date': 'tomorrow'}, 'title': 'Dinner'}
    assert 'meal: Dinner' in app_cards.tool_description()


def test_message_card():
    assert app_cards.message_card('day', {'date': '2026-12-10', 'through': '2026-12-16'})['title'] == 'Your week'
    assert app_cards.message_card('day', {'date': '2026-12-10', 'through': '2026-12-10'})['title'] == 'Your day'
    assert app_cards.message_card('plan_day', {'date': 'today'}) == {
        'kind': 'app_card', 'card': 'plan_day', 'params': {'date': 'today'}, 'title': 'Plan'}
    try:
        app_cards.message_card('nope')
    except ValueError:
        pass
    else:
        raise AssertionError('message_card accepted an unknown card')


def test_tool_description():
    text = app_cards.tool_description()
    for cid in EXPECTED:
        assert f'{cid}:' in text, cid
    assert 'segment (enum: mine|available|check)' in text
    assert 'event_id (id, required)' in text
    assert 'leg_id (id)' in text


def test_day_range():
    from datetime import date
    wed = date(2026, 12, 9)  # a Wednesday
    v = lambda params: app_cards.validate('day', params, today=wed)
    assert v({'date': 'today', 'through': 'sunday'}) == ('day', {'date': '2026-12-09', 'through': '2026-12-13'})
    # A weekday in through counts from the start, the start included.
    assert v({'date': 'saturday', 'through': 'sunday'}) == ('day', {'date': '2026-12-12', 'through': '2026-12-13'})
    assert v({'date': 'monday', 'through': 'monday'}) == ('day', {'date': '2026-12-14'})
    assert v({'date': 'today', 'through': '2026-12-22'}) == ('day', {'date': '2026-12-09', 'through': '2026-12-22'})
    assert v({'date': 'tomorrow', 'through': 'tomorrow'}) == ('day', {'date': 'tomorrow'})
    assert v({'date': 'today', 'through': ''}) == ('day', {'date': 'today'})
    for params, needle in (({'date': 'today', 'through': '2026-12-23'}, 'at most 14 days'),
                           ({'date': '2026-12-10', 'through': '2026-12-09'}, 'before its date'),
                           ({'date': 'today', 'through': 'next week'}, 'through is today'),
                           ({'date': 'today', 'through': '2026-02-31'}, 'not a real day')):
        try:
            v(params)
        except ValueError as e:
            assert needle in str(e), (params, e)
        else:
            raise AssertionError(f'{params} was accepted')
    try:
        app_cards.validate('plan_day', {'through': 'sunday'})
    except ValueError as e:
        assert 'takes no through' in str(e), e
    else:
        raise AssertionError('plan_day accepted through')


if __name__ == '__main__':
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith('test_') and callable(fn):
            try:
                fn()
                print(f'  ok    {name}')
            except Exception as e:  # noqa: BLE001
                failed += 1
                print(f'  FAIL  {name}: {e}')
    sys.exit(1 if failed else 0)
