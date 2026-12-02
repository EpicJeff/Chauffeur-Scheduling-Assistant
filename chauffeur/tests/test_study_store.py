"""Study storage contract: stable order, guarded writes and scoped cascades.

Run from chauffeur/: python -B tests/test_study_store.py
"""
import datetime as dt
import hashlib
import uuid
from unittest import mock

from harness import check
from services import deletion, storage, study_check, study_store as ss


TODAY = dt.date(2026, 12, 1)
ANSWER = {'kind': 'term', 'correct': '  cell  ', 'accept': ['cell'], 'extra': 'drop'}
TABLES = ('units', 'materials', 'sections', 'cards', 'reviews', 'tests',
          'attempts', 'test_units', 'pending', 'points', 'questions', 'question_seen')


def _tables():
    return [getattr(storage, f'study_{name}_table') for name in TABLES]


def _reset():
    with storage.db_lock:
        for table in _tables():
            table.truncate()


def _unit(member='child-a', key='biology', **kw):
    return ss.create_unit(member, key, 'Cells', today=TODAY, **kw)


def _scan(unit, title='Worksheet'):
    return ss.add_scan_material(unit['id'], unit['member_id'], title, 'Cell text', TODAY)


def _card(unit, material):
    return ss.add_card(unit['id'], material['id'], ' What is this? ', ANSWER, TODAY)


def _canvas(unit, text='Cell text', today=TODAY):
    return ss.upsert_canvas_material(
        unit['id'], unit['member_id'], 42, type='Page', title='Cells', position=4,
        text=text, canvas_updated='2026-12-01T10:00:00Z', readable=True, today=today)


def scenario_units():
    _reset()
    with mock.patch.object(ss.time, 'time', return_value=123.5):
        u = ss.create_unit('child-a', 'zoology', '  ' + 'x' * 140 + '  ',
                           canvas_course_id=2, canvas_module_id=3, today=TODAY)
    check(u['name'] == 'x' * 120 and u['created_at'] == 123.5, 'name and timestamp')
    check(uuid.UUID(hex=u['id']).hex == u['id'], 'uuid hex id')
    check(all(u[k] is None for k in ('auto_line', 'hand_line', 'last_read'))
          and u['status_line'] == '', 'initial taught lines and status')
    check(u['card_rules'] == ss.CARD_RULES, 'new unit starts at current card rules')
    b = _unit(key='zoology')
    a = _unit()
    c = _unit(key='zoology', position=-1)
    _unit('child-b')
    check(b['position'] == u['position'] + 1, 'position increments within class')
    check([r['id'] for r in ss.list_units('child-a')] == [a['id'], c['id'], u['id'], b['id']],
          'class then position ordering')
    ss.update_unit(b['id'], {'position': u['position']})
    check([r['id'] for r in ss.list_units('child-a', 'zoology')] == [c['id'], u['id'], b['id']],
          'created_at breaks position ties')
    got = ss.update_unit(u['id'], {'name': 'Renamed', 'auto_line': 4, 'hand_line': 3,
                                  'last_read': '2026-12-01', 'status_line': 'Ready',
                                  'member_id': 'other', 'id': 'other'})
    check(got['name'] == 'Renamed' and got['auto_line'] == 4 and got['hand_line'] == 3
          and got['last_read'] == '2026-12-01' and got['status_line'] == 'Ready'
          and got['member_id'] == 'child-a' and got['id'] == u['id'], 'update whitelist')
    check(ss.find_canvas_unit('child-a', 2, 3) == got, 'canvas lookup')
    check(ss.find_canvas_unit('child-b', 2, 3) is None, 'canvas lookup member scope')
    got['name'] = 'not saved'
    check(ss.get_unit(u['id'])['name'] == 'Renamed', 'returned dict is detached')
    check(ss.get_unit('missing') is None and ss.update_unit('missing', {}) is None,
          'missing unit')
    try:
        ss.create_unit('child-a', 'biology', '   ')
    except ValueError:
        pass
    else:
        raise AssertionError('empty unit name must fail')


def scenario_canvas_upsert_and_material_edits():
    _reset()
    u = _unit()
    material, changed = _canvas(u)
    check(changed and material['source'] == 'canvas' and material['added_on'] == TODAY.isoformat(),
          'new canvas item')
    check(material['text_hash'] == hashlib.sha256(b'Cell text').hexdigest(), 'sha256')
    check(material['hidden'] is False and material['digested_hash'] is None, 'initial flags')
    edited = ss.update_material(material['id'], {'hidden': True, 'digested_hash': 'old',
                                               'title': 'Renamed', 'position': 5,
                                               'member_id': 'other', 'unit_id': 'other'})
    check(edited['unit_id'] == u['id'] and edited['member_id'] == 'child-a'
          and edited['title'] == 'Renamed' and edited['position'] == 5, 'material whitelist')
    same, changed = _canvas(u, today=dt.date(2026, 12, 2))
    check(not changed and same['id'] == material['id'], 'unchanged text')
    new, changed = _canvas(u, 'Changed', today=dt.date(2026, 12, 3))
    check(changed and new['hidden'] and new['digested_hash'] == 'old'
          and new['added_on'] == TODAY.isoformat(), 'upsert keeps family and digest state')
    check(ss.list_materials(u['id'], False) == [], 'hidden filter')
    new = ss.update_material(new['id'], {'text': None})
    check(new['text_hash'] == hashlib.sha256(b'').hexdigest(), 'edit rehashes empty text')
    check(ss.get_material(new['id']) == new, 'get material')
    other, changed = _canvas(_unit())
    check(changed and other['id'] != new['id'], 'upsert key includes unit')
    check(ss.get_material('missing') is None and ss.update_material('missing', {}) is None,
          'missing material')


def scenario_scan_positions():
    _reset()
    u = _unit()
    _canvas(u)
    a, b = _scan(u), _scan(u)
    check((a['position'], b['position']) == (5, 6), 'scans follow highest position')
    check(a['source'] == 'scan' and a['canvas_item_id'] is None and a['readable']
          and a['hidden'] is False and a['added_on'] == TODAY.isoformat(), 'scan fields')
    check([r['position'] for r in ss.list_materials(u['id'])] == [4, 5, 6], 'material order')
    check(_scan(_unit())['position'] < 5, 'scan order scoped to unit')


def scenario_canvas_meta():
    _reset()
    unit = _unit()
    def upsert(**kw):
        return ss.upsert_canvas_material(
            unit['id'], unit['member_id'], 'meta-item', type='Page', title='Cells',
            position=1, text='Same text', canvas_updated=None, readable=True, **kw)

    row, changed = upsert()
    check(row['meta'] == {} and changed, 'new Canvas meta defaults empty')
    meta = {'content_id': 42, 'completed': False, 'gone': False, 'size': None}
    row, changed = upsert(meta=meta)
    check(row['meta'] == meta and not changed, 'metadata-only update keeps text change flag false')
    meta['gone'] = True
    check(ss.get_material(row['id'])['meta']['gone'] is False, 'metadata input detached')
    row, changed = upsert()
    check(row['meta']['content_id'] == 42 and not changed, 'omitted metadata preserved')
    row, _ = upsert(meta={'gone': True})
    check(row['meta'] == {'gone': True}, 'provided metadata replaces old dictionary')
    row = ss.update_material(row['id'], {'meta': {'gone': False}})
    check(row['meta'] == {'gone': False}, 'metadata in update whitelist')
    row, _ = upsert(meta={})
    check(row['meta'] == {}, 'explicit empty metadata clears signals')


def scenario_move_material():
    _reset()
    source, target = _unit(), _unit()
    a, b = _scan(source), _scan(target)
    card = _card(source, a)
    other_card = _card(target, b)
    moved = ss.move_material(a['id'], target['id'])
    check(moved['unit_id'] == target['id'] and moved['position'] == b['position'] + 1,
          'move appends to target')
    check(ss.list_cards(source['id']) == []
          and ss.get_card(card['id'])['unit_id'] == target['id']
          and ss.get_card(other_card['id']) == other_card, 'cards follow only their material')
    check(ss.move_material('missing', target['id']) is None, 'missing move')


def scenario_move_digested_material_and_card_order():
    _reset()
    ua, ub, elsewhere = _unit(), _unit(), _unit()
    ma, ma2, mb = _scan(ua), _scan(ua), _scan(ub)
    ma = ss.update_material(ma['id'], {'digested_hash': ma['text_hash']})
    ss.add_section(ua['id'], 'Only A', [], [ma['id']], TODAY)
    shared = ss.add_section(ua['id'], 'Shared', [], [ma['id'], ma2['id']], TODAY)
    ss.add_section(elsewhere['id'], 'Cross reference', [], [ma['id']], TODAY)
    target_section = ss.add_section(ub['id'], 'Only B', [], [mb['id']], TODAY)
    a_cards = [ss.add_card(ua['id'], ma['id'], front, ANSWER, TODAY)
               for front in ('A1', 'A2')]
    b_cards = [ss.add_card(ub['id'], mb['id'], front, ANSWER, TODAY)
               for front in ('B1', 'B2', 'B3')]
    snapshot = [table.all() for table in _tables()]
    with mock.patch.object(deletion, 'check', side_effect=AssertionError('same-unit write')):
        check(ss.move_material(ma['id'], ua['id']) == ma, 'same-unit move returns unchanged')
    check([table.all() for table in _tables()] == snapshot, 'same-unit move writes nothing')
    moved = ss.move_material(ma['id'], ub['id'])
    check(moved['digested_hash'] is None and moved['text_hash'] == ma['text_hash'],
          'move clears digest for target update')
    check(ss.list_sections(ua['id']) == [dict(shared, material_ids=[ma2['id']])]
          and ss.list_sections(elsewhere['id']) == []
          and ss.list_sections(ub['id']) == [target_section],
          'all section references cleaned, empty sections deleted, none moved')
    check([(c['front'], c['seq']) for c in ss.list_cards(ub['id'])]
          == [('B1', 1), ('B2', 2), ('B3', 3), ('A1', 4), ('A2', 5)],
          'moved cards append in relative order')
    check(ss.list_cards(ua['id']) == []
          and ss.list_cards(ub['id'])[:3] == b_cards
          and [c['id'] for c in ss.list_cards(ub['id'])[3:]] == [c['id'] for c in a_cards],
          'existing target cards unchanged and moved identities kept')


def scenario_canvas_rejects_missing_id_and_preserves_scans():
    _reset()
    u = _unit('m1')
    scan = ss.add_scan_material(u['id'], 'm1', 'My Scan', 'scan text', TODAY)
    for item_id in (None, ''):
        snapshot = [table.all() for table in _tables()]
        try:
            ss.upsert_canvas_material(u['id'], 'm1', item_id, type='SubHeader',
                                      title='Header', position=0, text='', canvas_updated=None,
                                      readable=False, today=TODAY)
        except ValueError:
            pass
        else:
            raise AssertionError('missing Canvas id must fail')
        check([table.all() for table in _tables()] == snapshot, 'invalid Canvas id writes nothing')
    # Even a scan carrying a matching external id must never be selected by the upsert.
    with storage.db_lock:
        storage.study_materials_table.update({'canvas_item_id': 42},
                                            ss.Query().id == scan['id'])
    scan = ss.get_material(scan['id'])
    canvas, changed = _canvas(u)
    check(changed and canvas['id'] != scan['id'] and ss.get_material(scan['id']) == scan,
          'Canvas lookup excludes scans with matching ids')
    updated, changed = _canvas(u, text='Updated')
    check(changed and updated['id'] == canvas['id'] and ss.get_material(scan['id']) == scan,
          'Canvas update selects only Canvas row')


def scenario_update_unit_name_validation():
    _reset()
    u = _unit()
    fields = {'name': ' ' + 'a' * 200}
    updated = ss.update_unit(u['id'], fields)
    check(updated['name'] == 'a' * 120 and fields['name'] == ' ' + 'a' * 200,
          'updated name stripped and bounded without mutating input')
    for name in ('   ', '', None, 123):
        try:
            ss.update_unit(u['id'], {'name': name, 'status_line': 'Must not write'})
        except ValueError:
            pass
        else:
            raise AssertionError('blank or non-string unit name must fail')
        check(ss.get_unit(u['id']) == updated, 'invalid name writes nothing')


def scenario_nonstring_card_front():
    _reset()
    u = _unit()
    m = _scan(u)
    snapshot = [table.all() for table in _tables()]
    for front in (None, 123):
        check(ss.add_card(u['id'], m['id'], front, {'kind': 'term', 'correct': 'cell'}) is None,
              'non-string card front dropped')
        check([table.all() for table in _tables()] == snapshot, 'invalid front writes nothing')


def scenario_attempt_timezones():
    _reset()
    aware = dt.datetime(2026, 12, 1, 15, 0, 0, tzinfo=dt.timezone.utc)
    local = aware.astimezone().replace(tzinfo=None)
    a1 = ss.add_attempt('m1', 'test-tz', right=1, total=5, missed=[], pending=[], now=aware)
    a2 = ss.add_attempt('m1', 'test-tz', right=4, total=5, missed=[], pending=[],
                        now=dt.datetime(2026, 12, 1, 10, 0, 0))
    check(a1['taken_at'] == local.isoformat(timespec='seconds')
          and a2['taken_at'] == '2026-12-01T10:00:00', 'aware datetime stored as naive local')
    check(isinstance(dt.datetime.fromisoformat(a1['taken_at'])
                     - dt.datetime.fromisoformat(a2['taken_at']), dt.timedelta),
          'aware and naive inputs produce comparable timestamps')
    if local == dt.datetime(2026, 12, 1, 10, 0, 0):
        check(ss.last_attempt('m1', 'test-tz') == a2, 'later insert wins same local second')
    for value in (aware, '2026-12-01T15:00:00Z', '2026-12-01T20:30:00+05:30',
                  '2026-12-01T15:00:00.999999+00:00'):
        a = ss.add_attempt('m1', 'string-tz', right=1, total=5, missed=[], pending=[], now=value)
        b = ss.add_attempt('m1', 'string-tz', right=4, total=5, missed=[], pending=[], now=local)
        check(a['taken_at'] == b['taken_at'] == local.isoformat(timespec='seconds')
              and dt.datetime.fromisoformat(a['taken_at']).tzinfo is None,
              'datetime and ISO offsets normalized to naive local seconds')
        check(ss.last_attempt('m1', 'string-tz') == b, 'normalized timestamp insertion tie')


def scenario_delete_material():
    _reset()
    u = _unit()
    a, b = _scan(u), _scan(u)
    card, keep_card = _card(u, a), _card(u, b)
    ss.put_review('child-a', card['id'], box=2, due_on=TODAY, last_status='right', today=TODAY)
    ss.put_review('child-b', card['id'], box=2, due_on=TODAY, last_status='right', today=TODAY)
    ss.put_review('child-a', keep_card['id'], box=2, due_on=TODAY, last_status='right', today=TODAY)
    ss.add_section(u['id'], 'Drop', ['a'], [a['id']], TODAY)
    keep = ss.add_section(u['id'], 'Keep', ['b'], [a['id'], b['id']], TODAY)
    elsewhere = _unit()
    ss.add_section(elsewhere['id'], 'Cross reference', [], [a['id']], TODAY)
    check(ss.delete_material(a['id']), 'material deleted')
    check(ss.get_material(a['id']) is None and ss.get_card(card['id']) is None
          and ss.get_card(keep_card['id']) == keep_card, 'material and its cards only')
    check(ss.get_review('child-a', card['id']) is None
          and ss.get_review('child-b', card['id']) is None
          and len(ss.list_reviews('child-a')) == 1, 'all reviews of deleted cards removed')
    sections = ss.list_sections(u['id'])
    check(len(sections) == 1 and sections[0]['id'] == keep['id']
          and sections[0]['material_ids'] == [b['id']]
          and ss.list_sections(elsewhere['id']) == [], 'all sections cleaned and empty ones dropped')
    check(not ss.delete_material(a['id']), 'repeat delete false')


def scenario_delete_unit_keeps_history():
    _reset()
    u, other = _unit(), _unit('child-b')
    a, b = _scan(u), _scan(other)
    card, keep_card = _card(u, a), _card(other, b)
    ss.add_section(u['id'], 'Cells', ['x'], [a['id']], TODAY)
    ss.put_review('child-a', card['id'], box=1, due_on=TODAY, last_status='wrong')
    test = ss.save_test('task', [u['id']], [], 'hash', TODAY)
    attempt = ss.add_attempt('child-a', test['id'], right=0, total=1, missed=['q'], pending=[])
    ss.set_test_units('task', [u['id'], other['id']], True)
    check(ss.delete_unit(u['id']) and not ss.delete_unit(u['id']), 'unit deletion bool')
    check(ss.get_unit(u['id']) is None and ss.list_materials(u['id']) == []
          and ss.list_sections(u['id']) == [] and ss.list_cards(u['id']) == []
          and ss.list_reviews('child-a') == [], 'unit descendants deleted')
    check(ss.get_test(test['id']) == test and ss.last_attempt('child-a', test['id']) == attempt,
          'tests and attempts are history')
    check(ss.get_test_units('task') == [{'unit_id': other['id'], 'by_hand': True}]
          and ss.get_card(keep_card['id']) == keep_card, 'unrelated unit and link kept')


def scenario_sections_and_cards():
    _reset()
    u = _unit()
    m = _scan(u)
    a = ss.add_section(u['id'], 'One', ('a', 'b'), (m['id'],), TODAY)
    b = ss.add_section(u['id'], 'Two', [], [m['id']], TODAY)
    check(type(a['bullets']) is list and type(a['material_ids']) is list
          and a['added_on'] == TODAY.isoformat() and b['seq'] == a['seq'] + 1, 'section fields')
    updated = ss.update_section(a['id'], {'heading': 'New', 'bullets': ('c',),
                                        'material_ids': (m['id'],), 'seq': 100, 'unit_id': 'other'})
    check(updated['seq'] == a['seq'] and updated['unit_id'] == u['id']
          and updated['heading'] == 'New' and updated['bullets'] == ['c'], 'section whitelist')
    check([r['id'] for r in ss.list_sections(u['id'])] == [a['id'], b['id']], 'section order')
    check(ss.update_section('missing', {}) is None, 'missing section')
    check(ss.add_card(u['id'], m['id'], 'Q', {'kind': 'essay'}) is None
          and ss.add_card(u['id'], m['id'], '  ', ANSWER) is None
          and ss.list_cards(u['id']) == [], 'invalid cards write nothing')
    card = _card(u, m)
    long_card = ss.add_card(u['id'], m['id'], 'x' * 1000, ANSWER)
    check(card['front'] == 'What is this?' and card['answer'] == study_check.sanitize_answer(ANSWER)
          and not card['hidden'] and card['added_on'] == TODAY.isoformat(), 'card sanitized')
    check(len(long_card['front']) == study_check.MAX_TEXT, 'front bounded')
    hidden = ss.set_card_hidden(card['id'], True)
    check(hidden['hidden'] and [r['id'] for r in ss.list_cards(u['id'])] == [card['id'], long_card['id']]
          and ss.list_cards(u['id'], False) == [long_card], 'card order and hidden filter')
    check(ss.get_card('missing') is None and ss.set_card_hidden('missing', True) is None,
          'missing card')


def scenario_reviews():
    _reset()
    card = _card(u := _unit(), _scan(u))
    a = ss.put_review('child-a', card['id'], box=-2, due_on=TODAY,
                      last_status='wrong', today=TODAY)
    check(a['box'] == 1 and a['first_seen'] == TODAY.isoformat()
          and a['due_on'] == TODAY.isoformat(), 'review date and lower clamp')
    b = ss.put_review('child-a', card['id'], box=9, due_on='2026-12-05',
                      last_status='right', today=dt.date(2026, 12, 4))
    check(b['box'] == 5 and b['first_seen'] == a['first_seen']
          and b['last_status'] == 'right' and b['due_on'] == '2026-12-05', 'upsert preserves first seen')
    ss.put_review('child-b', card['id'], box=3, due_on=TODAY, last_status='right')
    check(ss.list_reviews('child-a') == [b] and ss.list_reviews('child-a', [card['id']]) == [b]
          and ss.list_reviews('child-a', []) == [] and ss.list_reviews('child-a', ['missing']) == [],
          'review member and card filters')
    check(ss.get_review('missing', card['id']) is None, 'missing review')


def scenario_latest_test():
    _reset()
    check(ss.latest_test('task') is None and ss.get_test('missing') is None, 'missing test')
    a = ss.save_test('task', ['u'], [{'id': 'q', 'prompt': 'Q', 'answer': ANSWER,
                                    'material_id': 'm'}], 'hash-a', TODAY)
    b = ss.save_test('task', ['u'], [], 'hash-b', TODAY)
    ss.save_test('task', ['u'], [], 'older-date', dt.date(2026, 11, 30))
    ss.save_test('another-task', [], [], 'other', dt.date(2026, 12, 3))
    check(ss.latest_test('task') == b and ss.get_test(a['id']) == a, 'date then insertion, history kept')
    check(b['built_on'] == TODAY.isoformat(), 'built date')
    a['questions'][0]['prompt'] = 'not saved'
    check(ss.get_test(a['id'])['questions'][0]['prompt'] == 'Q', 'nested return detached')


def scenario_attempts():
    _reset()
    early = dt.datetime(2026, 12, 1, 9, 15, 30)
    late = dt.datetime(2026, 12, 1, 10, 15, 30)
    a = ss.add_attempt('child-a', 'test', right=1, total=3, missed=('q2',), pending=('q3',), now=early)
    b = ss.add_attempt('child-a', 'test', right=3, total=3, missed=[], pending=[], now=late)
    c = ss.add_attempt('child-a', 'other-test', right=1, total=1, missed=[], pending=[], now=early)
    ss.add_attempt('child-b', 'test', right=0, total=1, missed=['q'], pending=[], now=late)
    check(a['taken_at'] == '2026-12-01T09:15:30' and a['missed'] == ['q2']
          and a['pending'] == ['q3'], 'attempt fields')
    check(ss.list_attempts('child-a') == [b, c, a]
          and ss.list_attempts('child-a', 'test') == [b, a], 'newest first, insertion breaks ties')
    check(ss.last_attempt('child-a', 'test') == b
          and ss.last_attempt('child-a', 'missing') is None, 'last attempt')


def scenario_test_units():
    _reset()
    check(ss.get_test_units('task') == [], 'missing links')
    first = ss.set_test_units('task', ['b', 'a', 'b', 'c', 'a'], True)
    check(first == [{'unit_id': u, 'by_hand': True} for u in ('b', 'a', 'c')], 'unique given order')
    ss.set_test_units('other', ['c'], True)
    check(ss.set_test_units('task', ['a'], False) == [{'unit_id': 'a', 'by_hand': False}]
          and ss.get_test_units('other') == [{'unit_id': 'c', 'by_hand': True}], 'replace scoped to task')
    check(ss.set_test_units('task', [], True) == [] and ss.get_test_units('task') == [], 'clear links')


def scenario_delete_member():
    _reset()
    u, other = _unit(), _unit('child-b')
    a, b = _scan(u), _scan(other)
    card, other_card = _card(u, a), _card(other, b)
    ss.add_section(u['id'], 'Cells', ['x'], [a['id']])
    ss.add_section(other['id'], 'Cells', ['x'], [b['id']])
    ss.put_review('child-a', card['id'], box=1, due_on=TODAY, last_status='wrong')
    ss.put_review('child-a', other_card['id'], box=1, due_on=TODAY, last_status='wrong')
    ss.put_review('child-b', other_card['id'], box=1, due_on=TODAY, last_status='wrong')
    orphan = ss.add_scan_material('missing-unit', 'child-a', 'Orphan', 'text')
    ss.add_card('missing-unit', orphan['id'], 'Q', ANSWER)
    ss.add_section('missing-unit', 'Orphan section', [], [orphan['id']])
    test = ss.save_test('task', [u['id'], other['id']], [], 'hash')
    ss.add_attempt('child-a', test['id'], right=0, total=1, missed=['q'], pending=[])
    ss.add_attempt('child-b', test['id'], right=1, total=1, missed=[], pending=[])
    ss.set_test_units('task', [u['id'], other['id']], True)
    before_count = sum(len(t.all()) for t in _tables())
    keep = {name: table.all() for name, table in zip(TABLES, _tables())}
    removed = ss.delete_member_study('child-a')
    check(removed == before_count - sum(len(t.all()) for t in _tables()) and removed == 11,
          'purge returns all rows removed, including orphan descendants')
    check(ss.list_units('child-b') == [other] and ss.get_material(b['id']) == b
          and ss.get_card(other_card['id']) == other_card, 'other member content kept')
    check(ss.list_sections(other['id']) == [r for r in keep['sections'] if r['unit_id'] == other['id']]
          and ss.list_reviews('child-b') == [keep['reviews'][2]]
          and ss.list_attempts('child-b') == [keep['attempts'][1]], 'other member progress kept')
    check(ss.get_test(test['id']) == test
          and ss.get_test_units('task') == [{'unit_id': other['id'], 'by_hand': True}], 'history and other links kept')
    check(ss.delete_member_study('child-a') == 0, 'repeat purge zero')


def scenario_defaults_and_write_fences():
    _reset()
    u = _unit()
    material = _scan(u)
    card = _card(u, material)
    section = ss.add_section(u['id'], 'Heading', [], [material['id']])
    check(section['added_on'] == dt.date.today().isoformat(), 'today defaults locally')
    test = ss.save_test('task', [u['id']], [], 'hash')
    check(test['built_on'] == dt.date.today().isoformat(), 'test default date')
    now = dt.datetime.now()
    attempt = ss.add_attempt('child-a', test['id'], right=0, total=1, missed=[], pending=[])
    check(abs((dt.datetime.fromisoformat(attempt['taken_at']) - now).total_seconds()) < 5,
          'attempt defaults to local seconds')
    ss.put_review('child-a', card['id'], box=1, due_on=TODAY, last_status='right')
    ss.set_test_units('task', [u['id']], True)
    calls = [lambda: _unit(), lambda: ss.update_unit(u['id'], {'name': 'New'}),
             lambda: _canvas(u), lambda: _scan(u),
             lambda: ss.update_material(material['id'], {'title': 'New'}),
             lambda: ss.move_material(material['id'], 'other'),
             lambda: ss.add_section(u['id'], 'New', [], []),
             lambda: ss.update_section(section['id'], {'heading': 'New'}),
             lambda: _card(u, material), lambda: ss.set_card_hidden(card['id'], True),
             lambda: ss.put_review('child-a', card['id'], box=2, due_on=TODAY, last_status='right'),
             lambda: ss.save_test('task', [], [], 'hash'),
             lambda: ss.add_attempt('child-a', test['id'], right=0, total=1, missed=[], pending=[]),
             lambda: ss.set_test_units('task', [], True),
             lambda: ss.delete_material(material['id']), lambda: ss.delete_unit(u['id']),
             lambda: ss.delete_member_study('child-a')]
    snapshot = [table.all() for table in _tables()]

    def cancel():
        check(storage.db_lock._is_owned(), 'write fence runs under db_lock')
        raise deletion.Cancelled('test cancellation')

    with mock.patch.object(deletion, 'check', side_effect=cancel):
        for call in calls:
            try:
                call()
            except deletion.Cancelled:
                pass
            else:
                raise AssertionError('write bypassed cancellation')
            check([table.all() for table in _tables()] == snapshot, 'cancelled write changes nothing')


def scenario_fractional_material_positions():
    _reset()
    u, target = _unit(), _unit()
    _canvas(u)
    a = ss.add_scan_material(u['id'], u['member_id'], 'Sheet', 'Text', TODAY, position=2.5)
    check(a['position'] == 2.5, 'explicit fractional scan position')
    check(_scan(u)['position'] == 5, 'default still appends after max')
    _canvas(target)
    card = _card(u, a)
    moved = ss.move_material(a['id'], target['id'], position=1.5)
    check(moved['position'] == 1.5 and moved['unit_id'] == target['id'], 'explicit move position')
    check(ss.get_card(card['id'])['unit_id'] == target['id'], 'explicit position keeps card move')
    same = ss.move_material(a['id'], target['id'], position=0)
    check(same['position'] == 0, 'explicit same-unit position honored, including zero')
    check(ss.move_material(a['id'], target['id']) == same, 'default same-unit move stays a no-op')
    check(ss.move_material('missing', target['id'], position=2.5) is None, 'missing explicit move')
    zero = ss.add_scan_material(u['id'], u['member_id'], 'Zero', 'Text', position=0)
    check(zero['position'] == 0, 'explicit zero is retained')


def scenario_pending_cascades_and_answer_update():
    _reset()
    u = _unit()
    m = _scan(u)
    check(m['chunk_hash'] is None and m['chunk_at'] == 0, 'chunk defaults')
    card = _card(u, m)
    ss.set_card_hidden(card['id'], True)
    updated = ss.update_card_answer(card['id'], ANSWER)
    check(updated['answer'] == study_check.sanitize_answer(ANSWER) and updated['hidden'], 'answer sanitizer and hidden')
    check(ss.update_card_answer(card['id'], {}) is None and ss.get_card(card['id']) == updated, 'bad answer rejected')
    test = ss.save_test('task', [u['id']], [dict(id='q1', material_id=m['id'])], 'hash')
    for delete in ('card', 'material', 'unit', 'test', 'member'):
        _reset()
        u = _unit()
        m = _scan(u)
        card = _card(u, m)
        test = ss.save_test('task', [u['id']], [dict(id='q1', material_id=m['id'])], 'hash')
        ss.save_pending('child-a', 'card', 'original', card_id=card['id'])
        ss.save_pending('child-a', 'question', 7, test_id=test['id'], question_id='q1')
        ss.save_pending('child-b', 'card', 'other', card_id='unrelated')
        if delete == 'card':
            ss.delete_card(card['id'])
            check([p['kind'] for p in ss.list_pending('child-a')] == ['question'], 'card cascade')
        elif delete == 'material':
            ss.delete_material(m['id'])
        elif delete == 'unit':
            ss.delete_unit(u['id'])
        elif delete == 'test':
            ss.delete_test(test['id'])
            check([p['kind'] for p in ss.list_pending('child-a')] == ['card'], 'test cascade')
        else:
            ss.delete_member_study('child-a')
        if delete in ('material', 'unit', 'member'):
            check(not ss.list_pending('child-a'), 'content/member cascades pending')
        check(len(ss.list_pending('child-b')) == 1, 'other member pending retained')


def scenario_text_change_resets_chunks():
    from services import study_aids
    for source in ('canvas', 'scan'):
        for supplied_meta in (None, {'completed': True}, {'kept_cards': ['explicit']}):
            _reset()
            u = _unit()
            original = 'start of material ' + 'x' * 40000
            m = _canvas(u, text=original)[0] if source == 'canvas' else ss.add_scan_material(
                u['id'], u['member_id'], 'Scan', original, TODAY)
            ss.update_material(m['id'], dict(chunk_hash=m['text_hash'], chunk_at=30000,
                                            meta={'kept_cards': ['stale'], 'signal': True,
                                                  'outline_hash': m['text_hash'], 'outline_points': ['stale'],
                                                  'outline_deferred': [{'text': 'Stale fact.'}], 'outline_empty': 1}))
            def change(text):
                if source == 'canvas':
                    return ss.upsert_canvas_material(u['id'], u['member_id'], 42, type='Page',
                        title='Cells', position=4, text=text, canvas_updated=None, readable=True,
                        today=TODAY, meta=supplied_meta)[0]
                fields = {'text': text}
                if supplied_meta is not None:
                    fields['meta'] = supplied_meta
                return ss.update_material(m['id'], fields)
            changed = change('different material')
            check(changed['chunk_hash'] is None and changed['chunk_at'] == 0, 'text change clears cursor')
            check(not any(k in changed['meta'] for k in ('kept_cards', 'outline_hash', 'outline_points', 'outline_deferred', 'outline_empty')),
                  'text edit discards all outline and kept-card bookkeeping')
            if supplied_meta is None:
                check(changed['meta']['signal'], 'unrelated metadata survives')
            reverted = change(original)
            check(reverted['chunk_hash'] is None and reverted['chunk_at'] == 0, 'revert cannot resurrect cursor')
            check(study_aids._input_materials([reverted], whole=True)[0]['text'] == original[:30000],
                  'next generation starts at zero after revert')
            ss.update_material(m['id'], dict(chunk_hash=reverted['text_hash'], chunk_at=100))
            same = change(original)
            check(same['chunk_hash'] == reverted['text_hash'] and same['chunk_at'] == 100,
                  'same text preserves progress')


SCENARIOS = [scenario_text_change_resets_chunks, scenario_pending_cascades_and_answer_update, scenario_fractional_material_positions, scenario_units, scenario_canvas_upsert_and_material_edits, scenario_scan_positions,
             scenario_move_material, scenario_delete_material, scenario_delete_unit_keeps_history,
             scenario_sections_and_cards, scenario_reviews, scenario_latest_test, scenario_attempts,
             scenario_test_units, scenario_delete_member, scenario_defaults_and_write_fences]
def scenario_rebuild_fields_and_delete_section():
    _reset()
    u = _unit()
    first = ss.add_section(u['id'], 'First', ['One'], [], TODAY)
    second = ss.add_section(u['id'], 'Second', ['Two'], [], TODAY)
    row = ss.update_unit(u['id'], {'card_rules': 2, 'rebuild_sections': [first['id']], 'rebuild_hidden': ['old-card']})
    check(row['card_rules'] == 2 and row['rebuild_sections'] == [first['id']]
          and row['rebuild_hidden'] == ['old-card'], 'rebuild fields persisted')
    check(ss.delete_section(first['id']), 'existing section deleted')
    check(not ss.delete_section(first['id']), 'missing section delete is harmless')
    check(ss.list_sections(u['id']) == [second], 'other section survives')
    with mock.patch.object(deletion, 'check', side_effect=RuntimeError('cancelled')):
        try:
            ss.delete_section(second['id'])
        except RuntimeError:
            pass
        else:
            raise AssertionError('section delete must respect deletion fence')
    check(ss.list_sections(u['id']) == [second], 'cancelled delete leaves section intact')
    m, _ = _canvas(u)
    ss.update_material(m['id'], {'meta': {'rebuild': True, 'kept_cards': ['card']}})
    for text in (m['text'], 'Changed text'):
        row, _ = ss.upsert_canvas_material(u['id'], u['member_id'], 42, type='Page', title='Cells',
            position=4, text=text, canvas_updated=None, readable=True, meta={'completed': True})
        check(row['meta'].get('rebuild') is True, 'Canvas refresh retains active rebuild bookkeeping')


def scenario_canvas_ineligible_rebuild_and_move():
    for readable, text in ((False, 'Cell text'), (True, ''), (False, '')):
        for supplied_meta in (None, {'completed': True}):
            _reset()
            u = _unit()
            m, _ = _canvas(u)
            ss.update_material(m['id'], {'meta': {'rebuild': True, 'kept_cards': ['old'], 'signal': True}})
            row, _ = ss.upsert_canvas_material(u['id'], u['member_id'], 42, type='Page', title='Cells',
                position=4, text=text, canvas_updated=None, readable=readable, meta=supplied_meta)
            check(not row['meta'].get('rebuild'), 'unreadable or empty Canvas refresh drops active rebuild')
    _reset()
    source, target = _unit(), _unit()
    m = _scan(source)
    ss.update_material(m['id'], {'meta': {'rebuild': True, 'kept_cards': ['old'], 'signal': True},
                                 'chunk_hash': m['text_hash'], 'chunk_at': 3})
    moved = ss.move_material(m['id'], target['id'])
    check(moved['meta'] == {'signal': True} and moved['chunk_hash'] is None and moved['chunk_at'] == 0,
          'cross-unit move clears rebuild and chunk bookkeeping while keeping unrelated metadata')


SCENARIOS += [scenario_rebuild_fields_and_delete_section, scenario_move_digested_material_and_card_order,
              scenario_canvas_rejects_missing_id_and_preserves_scans,
              scenario_update_unit_name_validation, scenario_nonstring_card_front,
              scenario_attempt_timezones, scenario_canvas_meta, scenario_canvas_ineligible_rebuild_and_move]


def scenario_points_pool_and_draws():
    _reset()
    u, other = _unit(), _unit('child-b')
    m, n = _scan(u), _scan(other)
    p = ss.add_point(u['id'], m['id'], 'Cells', 'Cells have membranes.', TODAY)
    p2 = ss.add_point(u['id'], m['id'], 'Cells', 'Cells contain water.', TODAY)
    check([r['id'] for r in ss.list_points(u['id'])] == [p['id'], p2['id']], 'point sequence')
    ss.update_point(p['id'], {'topic': 'Life', 'tries': 1, 'hidden': True, 'text': 'ignore'})
    check(ss.list_points(u['id'], False) == [p2], 'visible points only')
    check(ss.list_points(u['id'])[0]['text'] == p['text'], 'point text immutable')
    q = ss.add_question(u['id'], p['id'], m['id'], 'why', 'Why a membrane?', ANSWER, TODAY)
    check(q['answer'] == study_check.sanitize_answer(ANSWER), 'pool answers sanitized')
    check(ss.add_question(u['id'], p['id'], m['id'], 'bad', 'Why?', ANSWER) is None, 'style checked')
    check(ss.add_question(u['id'], p['id'], m['id'], 'why', 'Why?', {}) is None, 'answer checked')
    ss.set_question_hidden(q['id'], True)
    check(ss.list_questions(u['id'], False) == [] and len(ss.list_questions(u['id'])) == 1, 'pool visibility')
    ss.put_question_seen('child-a', q['id'], None, TODAY)
    ss.put_question_seen('child-a', q['id'], False, TODAY)
    ss.put_question_seen('child-b', q['id'], True, TODAY)
    check(ss.list_question_seen('child-a', [q['id']]) == [dict(member_id='child-a', question_id=q['id'],
          seen_on=TODAY.isoformat(), right=False)], 'seen upsert and member scope')
    check(ss.list_question_seen('child-a', []) == [], 'empty seen filter')
    card = ss.add_card(u['id'], m['id'], 'Cell?', ANSWER, TODAY, point_id=p['id'])
    sec = ss.add_section(u['id'], 'Life', ['Cells have membranes.'], [m['id']], TODAY,
                         topic='Life', bullet_points=[[p['id']]])
    check(card['point_id'] == p['id'] and sec['bullet_points'] == [[p['id']]], 'point tags')
    old = ss.save_test('task', [u['id']], [], 'hash', TODAY)
    draw = ss.save_draw('task', 'child-a', [u['id']], [dict(id='q1', pool_id=q['id'], point_id=p['id'], topic='Life')], TODAY)
    check(ss.latest_test('task') == draw and draw['draw'] and draw['member_id'] == 'child-a', 'latest draw same day')
    check(ss.get_test(old['id']) == old, 'old tests remain readable')
    other_p = ss.add_point(other['id'], n['id'], 'Other', 'Water is liquid.', TODAY)
    ss.delete_material(m['id'])
    check(not ss.list_points(u['id']) and not ss.list_questions(u['id']),
          'material deletion removes visible and hidden points and pool questions')
    check(not ss.list_question_seen('child-a') and not ss.list_question_seen('child-b'), 'material clears seen descendants')
    ss.delete_unit(u['id'])
    check(not ss.list_points(u['id']) and not ss.list_questions(u['id']), 'unit purges retired descendants')
    check(ss.list_points(other['id']) == [other_p], 'other unit survives')
    oq = ss.add_question(other['id'], other_p['id'], n['id'], 'recall', 'Water?', ANSWER)
    ss.put_question_seen('child-b', oq['id'], None)
    ss.delete_member_study('child-b')
    check(not ss.list_points(other['id']) and not ss.list_questions(other['id'])
          and not ss.list_question_seen('child-b'), 'member cascades')


def scenario_old_rows_and_new_write_fences():
    _reset()
    u, m = _unit(), None
    m = _scan(u)
    c = _card(u, m)
    s = ss.add_section(u['id'], 'Old', ['Fact'], [m['id']])
    storage.study_cards_table.update(lambda row: row.pop('point_id', None), storage.Query().id == c['id'])
    storage.study_sections_table.update(lambda row: [row.pop(k, None) for k in ('topic', 'bullet_points')], storage.Query().id == s['id'])
    check(ss.get_card(c['id']).get('point_id') is None and ss.list_sections(u['id'])[0].get('topic') is None, 'legacy fields optional')
    p = ss.add_point(u['id'], m['id'], 'Cells', 'Cells divide.')
    q = ss.add_question(u['id'], p['id'], m['id'], 'recall', 'Cell?', ANSWER)
    calls = [lambda: ss.add_point(u['id'], m['id'], 'Cells', 'Cells grow.'),
             lambda: ss.update_point(p['id'], {'tries': 2}),
             lambda: ss.add_question(u['id'], p['id'], m['id'], 'why', 'Why?', ANSWER),
             lambda: ss.set_question_hidden(q['id'], True),
             lambda: ss.put_question_seen('child-a', q['id'], True),
             lambda: ss.save_draw('task', 'child-a', [u['id']], [])]
    snapshot = [table.all() for table in _tables()]
    with mock.patch.object(deletion, 'check', side_effect=deletion.Cancelled('test')):
        for call in calls:
            try:
                call()
            except deletion.Cancelled:
                pass
            else:
                raise AssertionError('new writer bypassed fence')
            check([table.all() for table in _tables()] == snapshot, 'cancelled new write changes nothing')


def scenario_point_move_keeps_pool_and_section_scope():
    _reset()
    source, target = _unit(), _unit()
    a, b, c = _scan(source), _scan(source), _scan(target)
    p = ss.add_point(source['id'], a['id'], 'Cells', 'Cells grow.')
    other = ss.add_point(source['id'], b['id'], 'Cells', 'Cells divide.')
    target_point = ss.add_point(target['id'], c['id'], 'Cells', 'Cells contain water.')
    q = ss.add_question(source['id'], p['id'], a['id'], 'recall', 'Grow?', ANSWER)
    ss.put_question_seen('child-a', q['id'], True, TODAY)
    ss.add_section(source['id'], 'Cells', [p['text'], other['text']], [a['id'], b['id']],
                   topic='Cells', bullet_points=[[p['id']], [other['id']]])
    ss.update_material(a['id'], {'meta': dict(outline_hash=a['text_hash'], outline_points=[p['id']], outline_deferred=[], outline_empty=1, signal=True)})
    moved = ss.move_material(a['id'], target['id'])
    check(moved['meta'] == {'signal': True}, 'move clears outline bookkeeping')
    check(ss.list_points(source['id']) == [other] and ss.list_points(target['id'])[-1]['id'] == p['id']
          and ss.list_points(target['id'])[-1]['seq'] > target_point['seq'], 'points follow material with target sequence')
    check(ss.list_questions(target['id'])[0]['id'] == q['id'] and ss.list_question_seen('child-a')[0]['right'], 'pool and seen progress follow move')
    section = ss.list_sections(source['id'])[0]
    check(section['bullets'] == [other['text']] and section['bullet_points'] == [[other['id']]]
          and section['material_ids'] == [b['id']], 'source topic retains only remaining material bullets')
    ss.delete_unit(source['id'])
    check(ss.list_questions(target['id'])[0]['id'] == q['id'], 'source deletion preserves moved descendants')


SCENARIOS += [scenario_points_pool_and_draws, scenario_old_rows_and_new_write_fences,
              scenario_point_move_keeps_pool_and_section_scope]


def scenario_study_point_pool_index_spec():
    from services.storage_sqlite import INDEX_SPEC
    for name, fields in {
        'study_points': [['id'], ['unit_id'], ['material_id']],
        'study_questions': [['id'], ['unit_id'], ['material_id']],
        'study_question_seen': [['member_id'], ['question_id']],
    }.items():
        check(INDEX_SPEC.get(name) == fields, name + ' hot lookup indexes')


def scenario_member_purges_orphan_material_descendants():
    _reset()
    u = _unit()
    m = _scan(u)
    p = ss.add_point(u['id'], m['id'], 'Cells', 'Cells grow.')
    q = ss.add_question(u['id'], p['id'], m['id'], 'recall', 'Grow?', ANSWER)
    _card(u, m)
    ss.put_question_seen('child-a', q['id'], True)
    ss.put_question_seen('child-b', q['id'], False)
    storage.study_units_table.remove(storage.Query().id == u['id'])
    other = _unit('child-b')
    n = _scan(other)
    survivor = ss.add_point(other['id'], n['id'], 'Water', 'Water flows.')
    oq = ss.add_question(other['id'], survivor['id'], n['id'], 'recall', 'Flows?', ANSWER)
    ss.put_question_seen('child-b', oq['id'], True)
    ss.delete_member_study('child-a')
    check(ss.get_material(m['id']) is None and not ss.list_cards(u['id'])
          and not ss.list_points(u['id']) and not ss.list_questions(u['id']), 'orphan descendants physically purged')
    check(not ss.list_question_seen('child-a') and [r['question_id'] for r in ss.list_question_seen('child-b')] == [oq['id']],
          'orphan seen rows purged across members, other content preserved')
    check(ss.list_points(other['id']) == [survivor], 'other member point survives')


def scenario_material_removal_deletes_empty_topic_section():
    for action in ('delete', 'move'):
        _reset()
        u, target = _unit(), _unit()
        a, b = _scan(u), _scan(u)
        p = ss.add_point(u['id'], a['id'], 'Cells', 'Cells grow.')
        ss.add_section(u['id'], 'Cells', [p['text']], [a['id'], b['id']],
                       topic='Cells', bullet_points=[[p['id']]])
        if action == 'delete':
            ss.delete_material(a['id'])
        else:
            ss.move_material(a['id'], target['id'])
        check(not ss.list_sections(u['id']), 'empty topic section removed on ' + action)
        check(ss.get_material(b['id']) is not None, 'remaining material preserved')


SCENARIOS += [scenario_study_point_pool_index_spec, scenario_member_purges_orphan_material_descendants,
              scenario_material_removal_deletes_empty_topic_section]


if __name__ == '__main__':
    import traceback
    failed = 0
    for fn in SCENARIOS:
        try:
            fn()
            print(f'PASS  {fn.__name__}')
        except Exception:
            failed += 1
            print(f'FAIL  {fn.__name__}')
            traceback.print_exc()
    raise SystemExit(1 if failed else 0)
