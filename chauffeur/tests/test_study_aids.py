"""Study scheduling contract, using real isolated storage and fixed dates.

Run from chauffeur/: python -B tests/test_study_aids.py
"""
import datetime as dt
import random
import uuid
from contextlib import ExitStack
from unittest import mock

from harness import check
from services import storage, study_store as ss, study_aids as sa


TODAY = dt.date(2026, 12, 1)
NOW = dt.datetime(2026, 12, 1, 12, tzinfo=dt.timezone.utc)
ANSWER = {'kind': 'term', 'correct': 'cell'}
TABLES = ('units', 'materials', 'sections', 'cards', 'reviews', 'tests',
          'attempts', 'test_units', 'points', 'questions', 'question_seen')


def _reset():
    with storage.db_lock:
        for name in TABLES:
            getattr(storage, f'study_{name}_table').truncate()
        storage.kid_tasks_table.truncate()


def _unit(member='child-a', key='course_42'):
    return ss.create_unit(member, key, 'Cells', today=TODAY)


def _material(unit, position, **meta):
    return ss.upsert_canvas_material(
        unit['id'], unit['member_id'], str(position), type='Page', title='Cells',
        position=position, text='Cell text', canvas_updated=None, readable=True,
        today=TODAY, meta=meta)[0]


def _card(unit, material=None):
    return ss.add_card(unit['id'], material['id'] if material else None, 'What is it?', ANSWER, TODAY)


def _task(unit, due='2026-12-02', **fields):
    row = dict(id=uuid.uuid4().hex, member_id=unit['member_id'], title='Test',
               due_date=due, status='open', kind='test', url='', course_key=unit['class_key'])
    row.update(fields)
    storage.add_kid_task(row)
    return row


def _raises(call):
    try:
        call()
    except ValueError:
        return
    raise AssertionError('expected ValueError')


def scenario_taught_line_drip_and_hand():
    _reset()
    u = _unit()
    first = _material(u, 1, drip=True, unlock_at='2026-12-01T13:00:00+02:00')
    later = _material(u, 2, drip=True, unlock_at='2026-12-02T00:00:00Z')
    check(sa.taught_line(u['id'], NOW) == {'auto': 1, 'hand': None, 'effective': 1}, 'unlocked item')
    check(ss.get_unit(u['id'])['auto_line'] == 1, 'auto line persisted')
    with mock.patch.object(ss, 'update_unit', wraps=ss.update_unit) as update:
        sa.taught_line(u['id'], NOW)
        check(not update.called, 'unchanged line does not write')
    check(sa.is_taught(first, sa.taught_line(u['id'], NOW))
          and not sa.is_taught(later, sa.taught_line(u['id'], NOW)), 'taught boundary')
    # set_hand_line uses its current local time; the patched read fixes that clock.
    read = sa.taught_line
    with mock.patch.object(sa, 'taught_line', side_effect=lambda uid: read(uid, NOW)):
        check(sa.set_hand_line(u['id'], 0)['effective'] == 1, 'auto overtakes hand')
        check(sa.set_hand_line(u['id'], 3)['effective'] == 3, 'hand ahead wins')
        check(sa.set_hand_line(u['id'], 2.5)['effective'] == 2.5, 'fractional hand line')
        check(sa.set_hand_line(u['id'], None)['effective'] == 1, 'hand clears')
    for invalid in (True, False, '2', -1, -3, float('nan'), float('inf'), -float('inf'), [], {}):
        _raises(lambda: sa.set_hand_line(u['id'], invalid))
    check(ss.get_unit(u['id'])['hand_line'] is None, 'invalid hand writes nothing')
    check(sa.taught_line('missing', NOW) == dict(auto=None, hand=None, effective=None), 'missing unit')


def scenario_taught_line_signals():
    _reset()
    u = _unit()
    _material(u, 1, drip=True, unlock_at='2026-12-02T00:00:00Z')
    _material(u, 2, drip=True, unlock_at='bad timestamp')
    check(sa.taught_line(u['id'], NOW)['auto'] == 0, 'drip with nothing unlocked')
    _material(u, 3, due_at='2026-12-01T12:00:00Z')
    check(sa.taught_line(u['id'], NOW)['auto'] == 3, 'due at boundary')
    _material(u, 4, completed=True)
    check(sa.taught_line(u['id'], NOW)['auto'] == 4, 'completed signal')
    ss.add_scan_material(u['id'], u['member_id'], 'Sheet', 'Text', TODAY)
    check(sa.taught_line(u['id'], NOW)['auto'] == 5, 'scan signal')
    hidden = _material(u, 6, completed=True)
    ss.update_material(hidden['id'], {'hidden': True})
    _material(u, 7, completed=True, gone=True)
    check(sa.taught_line(u['id'], NOW)['auto'] == 5, 'hidden and gone ignored')
    check(not sa.is_taught(dict(hidden, hidden=True), {'effective': None}), 'hidden never taught')
    opened = _unit(key='course_43')
    a = _material(opened, 1, unlock_at='2026-11-01T00:00:00Z', completed=1)
    b = _material(opened, 2, due_at='invalid')
    line = sa.taught_line(opened['id'], NOW)
    check(line['auto'] is None and all(sa.is_taught(m, line) for m in (a, b)), 'all at once')
    cards = [_card(opened, a), _card(opened, b)]
    check(sa.unit_deck('child-a', opened['id']) == cards, 'all-at-once full deck taught')
    ss.update_unit(opened['id'], {'hand_line': 1})
    check(sa.taught_line(opened['id'], NOW)['effective'] == 1, 'hand limits all-at-once')
    ss.update_material(a['id'], {'meta': {'drip': True, 'unlock_at': []}})
    check(sa.taught_line(opened['id'], NOW)['auto'] == 0, 'malformed timestamp ignored')
    ss.update_material(a['id'], {'meta': {'drip': True, 'unlock_at': NOW.replace(tzinfo=None).isoformat()}})
    check(sa.taught_line(opened['id'], NOW.replace(tzinfo=None))['auto'] == 1, 'naive local timestamps')
    with mock.patch.object(sa.dt, 'datetime') as clock:
        clock.fromisoformat.return_value.astimezone.side_effect = OSError('out of range')
        check(not sa._has_passed('9999-12-31T00:00:00', NOW), 'OS timestamp errors ignored')


def scenario_test_links():
    _reset()
    a, b = _unit(), _unit()
    _material(a, 1, content_id=123)
    _material(b, 1, content_id='123', gone=True)
    _material(_unit(key='course_99'), 1, content_id=123)
    _material(_unit(member='child-b'), 1, content_id=123)
    task = _task(a)
    for url in ('https://school/courses/42/assignments/123',
                'https://school/courses/42/quizzes/123',
                'https://school/calendar#assignment_123', 'https://school/calendar#quiz_123',
                'https://school/courses/42/discussion_topics/123',
                'https://school/courses/42/assignments/999?next=/courses/42/quizzes/123'):
        task['url'] = url
        check(sa.link_test(task) == [a['id'], b['id']], 'Canvas match, ordered and member/class scoped')
    for url in ('https://school/no-match', '', None):
        task['url'] = url
        check(sa.link_test(task) == [] and ss.get_test_units(task['id']) == [], 'no match clears auto')
    check(sa.set_test_units(task['id'], [b['id'], a['id']]) == [b['id'], a['id']], 'hand pick order')
    check(sa.link_test(task) == [b['id'], a['id']], 'hand pick sticks without URL')
    before = ss.get_test_units(task['id'])
    other = _unit(member='child-b')
    for ids in ([a['id'], other['id']], [a['id'], 'missing']):
        _raises(lambda: sa.set_test_units(task['id'], ids))
        check(ss.get_test_units(task['id']) == before, 'invalid link writes nothing')
    _raises(lambda: sa.set_test_units('missing', [a['id']]))
    check(sa.set_test_units(task['id'], []) == [], 'empty hand pick clears')
    task['url'] = 'https://school/calendar#assignment_123'
    check(sa.link_test(task) == [a['id'], b['id']], 'automatic linking resumes')


def scenario_unit_tests():
    _reset()
    u = _unit()
    _material(u, 1, content_id=123)
    late = _task(u, '2026-12-09', url='/courses/42/quizzes/123')
    early = _task(u, TODAY.isoformat(), url='#assignment_123')
    for fields in ({'status': 'done'}, {'kind': 'homework'}, {'due_date': '2026-11-30'},
                   {'due_date': None}, {'member_id': 'child-b'}):
        _task(u, url='#assignment_123', **fields)
    check([t['id'] for t in sa.unit_tests(u['id'], TODAY)] == [early['id'], late['id']], 'open future tests')
    check(ss.get_test_units(early['id']) == [], 'matching on read does not persist links')
    check(sa.unit_tests('missing', TODAY) == [], 'missing unit tests')
    unrelated = _unit()
    _material(unrelated, 1, content_id=123)
    with mock.patch.object(ss, 'list_units', side_effect=AssertionError('read every member unit')), \
            mock.patch.object(ss, 'list_materials', wraps=ss.list_materials) as reads:
        check([t['id'] for t in sa.unit_tests(u['id'], TODAY)] == [early['id'], late['id']],
              'single unit test read still matches all its tasks')
        check(reads.call_args_list == [mock.call(u['id'])], 'only target unit materials read')


def scenario_leitner():
    _reset()
    u = _unit()
    card = _card(u)
    check(sa.record_card('child-a', card['id'], {'status': 'pending'}, TODAY) is None, 'new pending unchanged')
    row = sa.record_card('child-a', card['id'], {'status': 'right'}, TODAY)
    check(row['box'] == 2 and row['due_on'] == '2026-12-03', 'new right box 2 plus 2')
    check(sa.record_card('child-a', card['id'], 'pending', TODAY) == row, 'pending moves nothing')
    row = sa.record_card('child-a', card['id'], 'wrong', TODAY)
    check(row['box'] == 1 and row['due_on'] == '2026-12-02' and row['last_status'] == 'wrong', 'wrong reset')
    for box in (2, 3, 4, 5, 5):
        row = sa.record_card('child-a', card['id'], 'right', TODAY.isoformat())
        check(row['box'] == box and row['due_on'] ==
              (TODAY + dt.timedelta(days={2: 2, 3: 4, 4: 7, 5: 14}[box])).isoformat(), 'box intervals')
    _raises(lambda: sa.record_card('child-a', 'missing', 'pending', TODAY))
    _raises(lambda: sa.record_card('child-a', card['id'], 'unknown', TODAY))
    check(ss.get_review('child-a', card['id']) == row and not ss.list_reviews('child-b'), 'validation and member scope')


def scenario_todays_cards_and_progress():
    _reset()
    plain, late, early, tie = _unit(), _unit(), _unit(), _unit()
    material = _material(plain, 1, completed=True)
    upcoming = _material(plain, 2, drip=True, unlock_at='2999-01-01T00:00:00Z')
    hidden_material = _material(plain, 3)
    ss.update_material(hidden_material['id'], {'hidden': True})
    deleted_material = _material(plain, 4)
    ss.delete_material(deleted_material['id'])
    orphan = _card(plain, deleted_material)
    new = _card(plain, material)
    known = _card(plain, material)
    learning = _card(plain, material)
    future = _card(plain, material)
    hidden = _card(plain, material)
    ss.set_card_hidden(hidden['id'], True)
    _card(plain, upcoming)
    _card(plain, hidden_material)
    independent = _card(plain)
    for card, box, due in ((known, 3, '2026-11-30'), (learning, 1, TODAY), (future, 2, '2026-12-04')):
        ss.put_review('child-a', card['id'], box=box, due_on=due, last_status='right', today=TODAY)
    late_card, early_card, tie_card = _card(late), _card(early), _card(tie)
    for unit, due in ((late, '2026-12-07'), (early, '2026-12-02'), (tie, '2026-12-02')):
        sa.set_test_units(_task(unit, due)['id'], [unit['id']])
    _card(_unit(member='child-b'))
    cards = sa.todays_cards('child-a', today=TODAY)
    expected = [early_card, tie_card, late_card, known, learning, new, independent]
    check([c['id'] for c in cards] == [c['id'] for c in expected], 'unit urgency, due then new, exclusions')
    check(all(c['unit_id'] == e['unit_id'] for c, e in zip(cards, expected)), 'unit ids included')
    check(sa.todays_cards('child-a', 2, TODAY) == cards[:2] and sa.todays_cards('child-a', 0, TODAY) == [], 'cap')
    check([c['id'] for c in sa.unit_deck('child-a', plain['id'])] ==
          [c['id'] for c in (new, known, learning, future, independent)], 'full taught deck includes future reviews')
    check(orphan['id'] not in [c['id'] for c in cards], 'deleted-material card excluded')
    check(sa.progress('child-a', plain['id']) == dict(known=1, learning=2, not_started=2, total=5), 'progress')
    check(sa.unit_deck('child-b', plain['id']) == [] and sa.unit_deck('child-a', 'missing') == [], 'deck scope')
    check(sa.progress('child-a', 'missing') == dict(known=0, learning=0, not_started=0, total=0), 'missing progress')


def scenario_attempts():
    _reset()
    u = _unit()
    a, b = _material(u, 1), _material(u, 2)
    reset, also_reset, hidden, keep = _card(u, a), _card(u, a), _card(u, a), _card(u, b)
    ss.set_card_hidden(hidden['id'], True)
    for card in (reset, hidden, keep):
        ss.put_review('child-a', card['id'], box=5, due_on='2026-12-15', last_status='right', today=TODAY)
    other = ss.put_review('child-b', reset['id'], box=4, due_on=TODAY, last_status='right', today=TODAY)
    test = ss.save_test('task', [u['id']], [
        dict(id='q1', material_id=b['id']), dict(id='q2', material_id=a['id']),
        dict(id='q3', material_id=None), dict(id='q4', material_id=None)], 'hash', TODAY)
    results = [dict(question_id=qid, status=status) for qid, status in
               [('unknown', 'right'), ('q1', 'right'), ('q2', 'wrong'), ('q2', 'right'),
                ('q3', 'pending'), ('q4', 'wrong')]]
    attempt = sa.record_attempt('child-a', test['id'], results, NOW)
    check(attempt['right'] == 1 and attempt['total'] == 4 and attempt['missed'] == ['q2', 'q4']
          and attempt['pending'] == ['q3'], 'counts, unknown dropped and first status wins')
    for card in (reset, also_reset):
        row = ss.get_review('child-a', card['id'])
        check(row['box'] == 1 and row['due_on'] == '2026-12-02' and row['last_status'] == 'wrong', 'material reset')
    check(ss.get_review('child-a', hidden['id'])['box'] == 5 and
          ss.get_review('child-a', keep['id'])['box'] == 5 and
          ss.get_review('child-b', reset['id']) == other, 'hidden, other material and member kept')
    retry = sa.record_attempt('child-a', test['id'], [dict(question_id='q2', status='right')], NOW)
    check(retry['right'] == retry['total'] == 1 and retry['missed'] == [], 'retry of misses')
    check(len(ss.list_attempts('child-a', test['id'])) == 2, 'attempt history retained')
    _raises(lambda: sa.record_attempt('child-a', 'missing', results, NOW))
    _raises(lambda: sa.record_attempt('child-a', test['id'], [dict(question_id='no', status='right')], NOW))
    _raises(lambda: sa.record_attempt('child-a', test['id'], [], NOW))


def scenario_link_matching_and_noop_writes():
    _reset()
    a, b, other = _unit(), _unit(key='course_99'), _unit(member='child-b')
    for unit in (a, b, other):
        _material(unit, 1, content_id=123)
    task = _task(a, course_key=None, url='/courses/42/quizzes/123')
    with mock.patch.object(ss, 'set_test_units', wraps=ss.set_test_units) as write:
        check(sa.link_test(task) == [a['id']], 'URL course scopes missing course key')
        check(write.call_count == 1, 'new automatic match persisted')
        check(sa.link_test(task) == [a['id']] and write.call_count == 1, 'unchanged match does not write')
        task['url'] = '#quiz_123'
        check(sa.link_test(task) == [a['id'], b['id']], 'missing course and URL course matches member units')
        task['url'] = ''
        check(sa.link_test(task) == [] and write.call_count == 3, 'empty match clears old automatic links')
        check(sa.link_test(task) == [] and write.call_count == 3, 'empty unchanged match does not write')
    units = ss.list_units('child-a')
    materials = {u['id']: ss.list_materials(u['id']) for u in units}
    task['url'] = '#quiz_123'
    with mock.patch.object(ss, 'list_units', side_effect=AssertionError('matcher read units')), \
            mock.patch.object(ss, 'list_materials', side_effect=AssertionError('matcher read materials')), \
            mock.patch.object(ss, 'set_test_units', side_effect=AssertionError('matcher wrote links')):
        check(sa._match_units(task, units, materials) == [a['id'], b['id']], 'matcher uses only supplied data')
    task['url'] = '/courses/99/assignments/999?next=/courses/42/quizzes/123&after=/courses/99/'
    check(sa._match_units(task, units, materials) == [a['id']], 'course and content from same path match')
    task['url'] = '/courses/42/calendar?next=/courses/99/calendar#quiz_123'
    check(sa._match_units(task, units, materials) == [a['id']], 'fragment fallback uses first URL course')


def scenario_read_paths_never_write():
    _reset()
    u, later, other = _unit(), _unit(), _unit(member='child-b')
    material = _material(u, 1, drip=True, unlock_at='2026-12-01T11:59:00Z', content_id=123)
    card, later_card = _card(u, material), _card(later)
    _card(other)
    ss.update_unit(u['id'], {'auto_line': 0})
    task = _task(u, url='/courses/42/quizzes/123', course_key=None)
    unlinked = _task(u, url='')
    writes = []
    with ExitStack() as stack:
        # Spy on service helpers and actual table mutations, including direct storage writes.
        for name in ('_insert', '_update', '_remove', 'update_unit', 'set_test_units',
                     'put_review', 'add_attempt'):
            writes.append(stack.enter_context(mock.patch.object(ss, name, wraps=getattr(ss, name))))
        for name in ('add_kid_task', 'update_kid_task', 'delete_kid_task'):
            writes.append(stack.enter_context(mock.patch.object(storage, name, wraps=getattr(storage, name))))
        for name in (*TABLES, 'kid_tasks'):
            table = getattr(storage, f'study_{name}_table' if name in TABLES else 'kid_tasks_table')
            for method in ('insert', 'update', 'remove', 'truncate'):
                writes.append(stack.enter_context(mock.patch.object(table, method, wraps=getattr(table, method))))
        stack.enter_context(mock.patch.object(sa, '_now', return_value=NOW))
        with mock.patch.object(storage, 'get_kid_tasks', wraps=storage.get_kid_tasks) as tasks, \
                mock.patch.object(ss, 'get_test_units', wraps=ss.get_test_units) as links, \
                mock.patch.object(ss, 'list_reviews', wraps=ss.list_reviews) as reviews, \
                mock.patch.object(ss, 'list_materials', wraps=ss.list_materials) as materials, \
                mock.patch.object(sa, 'unit_tests', side_effect=AssertionError('per-unit test scan')):
            check(sa.todays_cards('child-a', today=TODAY) == [card, later_card], 'newly unlocked card read')
            check(tasks.call_args_list == [mock.call('child-a', include_done=False)], 'tasks read once and open only')
            check(links.call_args_list == [mock.call(task['id']), mock.call(unlinked['id'])], 'links read once per test')
            check(reviews.call_args_list == [mock.call('child-a')], 'member reviews read once without card filter')
            check(materials.call_count == 2 and {c.args[0] for c in materials.call_args_list} ==
                  {u['id'], later['id']}, 'materials shared between test matching and decks')
        with mock.patch.object(ss, 'list_reviews', wraps=ss.list_reviews) as reviews:
            check(sa.progress('child-a', u['id']) == dict(known=0, learning=0, not_started=1, total=1), 'read progress')
            check(reviews.call_args_list == [mock.call('child-a')], 'progress member reviews read once')
        with mock.patch.object(ss, 'list_materials', wraps=ss.list_materials) as materials:
            check(sa.unit_deck('child-a', u['id']) == [card], 'deck computes current line')
            check(materials.call_count == 1, 'deck reads materials once')
        check(sa.unit_tests(u['id'], TODAY) == [task], 'unlinked test matched on read')
        check(sum(write.call_count for write in writes) == 0, 'all read paths make zero writes')
    check(ss.get_unit(u['id'])['auto_line'] == 0 and ss.get_test_units(task['id']) == [], 'read state unchanged')


def scenario_stored_links_and_card_cap():
    _reset()
    plain, tested = _unit(), _unit()
    _material(plain, 1, content_id=123)
    _card(plain)
    tested_card = _card(tested)
    task = _task(plain, url='/courses/42/quizzes/123')
    for by_hand in (False, True):
        ss.set_test_units(task['id'], [tested['id']], by_hand=by_hand)
        check(sa.unit_tests(plain['id'], TODAY) == [] and sa.unit_tests(tested['id'], TODAY) == [task],
              'stored links take precedence over URL matching')
        with mock.patch.object(ss, 'list_cards', wraps=ss.list_cards) as decks, \
                mock.patch.object(ss, 'list_reviews', wraps=ss.list_reviews) as reviews:
            check(sa.todays_cards('child-a', 1, TODAY) == [tested_card], 'linked unit first at cap')
            check(decks.call_args_list == [mock.call(tested['id'], include_hidden=False)], 'stop walking decks at cap')
            check(reviews.call_args_list == [mock.call('child-a')], 'reviews fetched once at cap')
    with mock.patch.object(ss, 'list_units', side_effect=AssertionError('zero cap read units')), \
            mock.patch.object(storage, 'get_kid_tasks', side_effect=AssertionError('zero cap read tasks')), \
            mock.patch.object(ss, 'list_reviews', side_effect=AssertionError('zero cap read reviews')), \
            mock.patch.object(sa, '_today', side_effect=AssertionError('zero cap parsed date')):
        for limit in (0, -1):
            check(sa.todays_cards('child-a', limit, TODAY) == [], 'nonpositive cap returns immediately')


def scenario_malformed_attempt_results():
    _reset()
    u = _unit()
    test = ss.save_test('task', [u['id']], [dict(id='q1', material_id=None)], 'hash', TODAY)
    malformed = [None, 'q1', 42, [], {}, {'status': 'right'}, {'question_id': 'unknown'},
                 {'question_id': []}, {'question_id': {}}, {'question_id': 1}]
    with mock.patch.object(ss, 'add_attempt', wraps=ss.add_attempt) as write:
        for status in (None, 'unknown'):
            result = {'question_id': 'q1'}
            if status is not None:
                result['status'] = status
            _raises(lambda: sa.record_attempt('child-a', test['id'], malformed + [result], NOW))
            _raises(lambda: sa.record_attempt('child-a', test['id'],
                                             [dict(question_id='q1', status='right'), result], NOW))
        check(not write.called, 'missing or unknown known-question status rejected before writes')
    row = sa.record_attempt('child-a', test['id'], malformed + [dict(question_id='q1', status='right')], NOW)
    check(row['right'] == row['total'] == 1, 'malformed entries skipped and valid result recorded')


def scenario_queue_order_and_current_unlock():
    _reset()
    plain, tested, other_plain = _unit(), _unit(), _unit()
    new = _card(plain)
    first_due, second_due = _card(plain), _card(plain)
    for card in (second_due, first_due):
        ss.put_review('child-a', card['id'], box=1, due_on=TODAY, last_status='wrong', today=TODAY)
    test_card, other_card = _card(tested), _card(other_plain)
    # Even the furthest possible dated test precedes a unit with no test.
    sa.set_test_units(_task(tested, '9999-12-31')['id'], [tested['id']])
    _card(plain, _material(plain, 1, drip=True, unlock_at='2026-12-01T20:00:00Z'))
    with mock.patch.object(sa, '_now', return_value=NOW):
        cards = sa.todays_cards('child-a', today=TODAY)
    check([c['id'] for c in cards] == [c['id'] for c in
          (test_card, first_due, second_due, new, other_card)],
          'test before no-test, due sequence ties, no-test unit order, same-day future excluded')


def scenario_attempt_line():
    _reset()
    attempt = dict(right=11, total=14, pending=[])
    for date, label in [('2026-12-01', 'today'), ('2026-11-30', 'yesterday'),
                        ('2026-11-29', 'Sunday'), ('2026-11-25', 'Wednesday'),
                        ('2026-11-24', 'Nov 24'), ('2026-11-03', 'Nov 3')]:
        row = dict(attempt, taken_at=date + 'T10:00:00')
        check(sa.attempt_line(row, TODAY) == f'11 of 14, {label}', 'attempt date wording')
    check(sa.attempt_line(dict(attempt, taken_at='2026-12-01T10:00:00', pending=['q1', 'q2']), TODAY)
          == '11 of 14, today, 2 not checked yet', 'pending wording')


SCENARIOS = [scenario_taught_line_drip_and_hand, scenario_taught_line_signals,
             scenario_test_links, scenario_unit_tests, scenario_leitner,
             scenario_todays_cards_and_progress, scenario_attempts,
             scenario_link_matching_and_noop_writes, scenario_read_paths_never_write,
             scenario_stored_links_and_card_cap, scenario_malformed_attempt_results,
             scenario_queue_order_and_current_unlock, scenario_attempt_line]


def scenario_coverage_mixed_topics_and_read_only():
    _reset()
    u = _unit()
    a, b = _material(u, 1, completed=True), _material(u, 2, drip=True, unlock_at='2099-01-01T00:00:00Z')
    full = ss.add_point(u['id'], a['id'], 'Life', 'Cells grow.')
    card_only = ss.add_point(u['id'], b['id'], 'Life', 'Cells divide.')
    sheet_only = ss.add_point(u['id'], b['id'], 'Water', 'Water has oxygen.')
    hidden = ss.add_point(u['id'], b['id'], 'Hidden', 'A hidden point.')
    ss.update_point(card_only['id'], {'tries': 2})
    ss.update_point(hidden['id'], {'hidden': True})
    ss.add_card(u['id'], a['id'], 'Grow?', ANSWER, point_id=full['id'])
    ss.add_question(u['id'], full['id'], a['id'], 'recall', 'Grow?', ANSWER)
    ss.add_card(u['id'], b['id'], 'Divide?', ANSWER, point_id=card_only['id'])
    c = ss.add_card(u['id'], b['id'], 'Water?', ANSWER, point_id=sheet_only['id'])
    ss.set_card_hidden(c['id'], True)
    q = ss.add_question(u['id'], sheet_only['id'], b['id'], 'recall', 'Water?', ANSWER)
    ss.set_question_hidden(q['id'], True)
    ss.add_section(u['id'], 'Life', [full['text']], [a['id']], topic='Life', bullet_points=[[full['id']]])
    ss.add_section(u['id'], 'Water', [sheet_only['text']], [b['id']], topic='Water', bullet_points=[[sheet_only['id']]])
    with mock.patch.object(storage.db, 'transaction', side_effect=AssertionError('coverage must only read')):
        cov = sa.coverage(u['id'], {'effective': 1})
    check({k: cov[k] for k in ('points', 'covered', 'building', 'not_covered')}
          == dict(points=3, covered=1, building=1, not_covered=1), 'mixed coverage counts')
    check(cov['sheet'] == dict(topics=[dict(name='Life', points=2, missing=[dict(text=card_only['text'], state='not covered')], coming_up=False),
                                     dict(name='Water', points=1, missing=[], coming_up=True)], gaps=1), 'sheet cover line')
    check(cov['cards'] == dict(topics=[dict(name='Life', points=2, missing=[], coming_up=False),
                                     dict(name='Water', points=1, missing=[dict(text=sheet_only['text'], state='building')], coming_up=True)], gaps=1), 'cards cover line')
    check(sa.coverage('missing')['points'] == 0, 'missing unit has empty coverage')


SCENARIOS.append(scenario_coverage_mixed_topics_and_read_only)


def _seed_pool(unit, material, topics_counts, *, start_idx=0):
    """Create points and questions under topics_counts=[(topic, n_points, q_per_point), ...]."""
    points, questions = [], []
    idx = start_idx
    for topic, n_points, q_per_point in topics_counts:
        for _ in range(n_points):
            idx += 1
            p = ss.add_point(unit['id'], material['id'], topic, f'{topic} fact {idx}.', TODAY)
            points.append(p)
            for j in range(q_per_point):
                q = ss.add_question(
                    unit['id'], p['id'], material['id'],
                    'why' if j % 2 else 'recall',
                    f'Question {idx}.{j} about {topic}?', ANSWER, TODAY)
                questions.append(q)
    return points, questions


def scenario_draw_spread_unused_points_and_determinism():
    _reset()
    u = _unit()
    m = _material(u, 1, completed=True)
    _seed_pool(u, m, [('Cells', 6, 1), ('Energy', 6, 1), ('Genetics', 6, 1)])
    task = _task(u)
    sa.set_test_units(task['id'], [u['id']])
    with mock.patch('services.model_pools.call_pool_json', side_effect=AssertionError('Draw must not call AI')):
        draw1 = sa.draw_practice_test(task['id'], 'child-a', now=NOW, rng=random.Random(7))
    check(draw1.get('draw') is True and draw1.get('member_id') == 'child-a', 'saved as draw for member')
    qs = draw1['questions']
    check(len(qs) == 15, 'size 15 when pool >= 15')
    check([q['id'] for q in qs] == [f'q{i}' for i in range(1, 16)], 'draw-local ids q1..q15')
    check(all(q.get('pool_id') and q.get('point_id') and q.get('topic') for q in qs), 'pool/point/topic metadata')
    check([q['topic'] for q in qs] == ['Cells', 'Energy', 'Genetics'] * 5, 'round-robin by first point seq')
    covers = sa.draw_covers(draw1)
    check(covers == {
        'topics': [
            {'name': 'Cells', 'points': 5, 'missing': [], 'coming_up': False},
            {'name': 'Energy', 'points': 5, 'missing': [], 'coming_up': False},
            {'name': 'Genetics', 'points': 5, 'missing': [], 'coming_up': False},
        ],
        'gaps': 0,
    }, 'draw covers line')
    # Determinism with injected rng (fresh test table so no-repeat does not trigger).
    with storage.db_lock:
        storage.study_tests_table.truncate()
    draw1_again = sa.draw_practice_test(task['id'], 'child-a', now=NOW, rng=random.Random(7))
    check([q['pool_id'] for q in draw1_again['questions']] == [q['pool_id'] for q in qs], 'same seed deterministic')
    # Within a topic, prefer unused points over a second unseen question on an already-used point.
    _reset()
    u = _unit()
    m = _material(u, 1, completed=True)
    p1 = ss.add_point(u['id'], m['id'], 'Cells', 'First cell fact.', TODAY)
    p2 = ss.add_point(u['id'], m['id'], 'Cells', 'Second cell fact.', TODAY)
    q1a = ss.add_question(u['id'], p1['id'], m['id'], 'recall', 'P1 Q1?', ANSWER, TODAY)
    q1b = ss.add_question(u['id'], p1['id'], m['id'], 'why', 'P1 Q2?', ANSWER, TODAY)
    q2a = ss.add_question(u['id'], p2['id'], m['id'], 'recall', 'P2 Q1?', ANSWER, TODAY)
    ss.put_question_seen('child-a', q2a['id'], True, today='2026-12-01')
    task = _task(u)
    sa.set_test_units(task['id'], [u['id']])
    draw = sa.draw_practice_test(task['id'], 'child-a', now=NOW, rng=random.Random(3))
    picked_points = [q['point_id'] for q in draw['questions']]
    check(picked_points[:2] == [p1['id'], p2['id']], 'second pick in topic prefers unused point over seen rank')
    check(set(q['pool_id'] for q in draw['questions']) == {q1a['id'], q1b['id'], q2a['id']}, 'all three drawn')


def scenario_draw_ranking_unseen_wrong_oldest():
    _reset()
    u = _unit()
    m = _material(u, 1, completed=True)
    _, qs = _seed_pool(u, m, [('Cells', 5, 1)])
    q_right_new, q_pending, q_right_old, q_wrong, q_unseen = qs
    ss.put_question_seen('child-a', q_right_new['id'], True, today='2026-11-25')
    ss.put_question_seen('child-a', q_pending['id'], None, today='2026-11-15')
    ss.put_question_seen('child-a', q_right_old['id'], True, today='2026-11-01')
    ss.put_question_seen('child-a', q_wrong['id'], False, today='2026-11-30')
    # Another member's seen row must not affect child-a.
    ss.put_question_seen('child-b', q_unseen['id'], True, today='2026-12-01')
    task = _task(u)
    sa.set_test_units(task['id'], [u['id']])
    draw = sa.draw_practice_test(task['id'], 'child-a', now=NOW, rng=random.Random(11))
    order = [q['pool_id'] for q in draw['questions']]
    check(order == [q_unseen['id'], q_wrong['id'], q_right_old['id'], q_pending['id'], q_right_new['id']],
          f'ranking unseen > wrong > oldest: {order}')
    # With pool > 15, unseen and wrong beat recent right answers.
    _reset()
    u = _unit()
    m = _material(u, 1, completed=True)
    _, big = _seed_pool(u, m, [('Cells', 17, 1)])
    for i, q in enumerate(big[:15]):
        day = (dt.date(2026, 11, 1) + dt.timedelta(days=i)).isoformat()
        ss.put_question_seen('child-a', q['id'], True, today=day)
    ss.put_question_seen('child-a', big[15]['id'], False, today='2026-12-01')
    # big[16] is never seen.
    task = _task(u)
    sa.set_test_units(task['id'], [u['id']])
    draw = sa.draw_practice_test(task['id'], 'child-a', now=NOW, rng=random.Random(5))
    picked = {q['pool_id'] for q in draw['questions']}
    check(len(picked) == 15 and big[16]['id'] in picked and big[15]['id'] in picked, 'unseen and wrong included')
    check(big[14]['id'] not in picked and big[13]['id'] not in picked, 'newest right answers left out')


def scenario_draw_no_repeat():
    _reset()
    u = _unit()
    m = _material(u, 1, completed=True)
    _seed_pool(u, m, [('Cells', 8, 1), ('Energy', 8, 1)])
    task = _task(u)
    sa.set_test_units(task['id'], [u['id']])
    d1 = sa.draw_practice_test(task['id'], 'child-a', now=NOW, rng=random.Random(1))
    d2 = sa.draw_practice_test(task['id'], 'child-a', now=NOW, rng=random.Random(1))
    set1 = {q['pool_id'] for q in d1['questions']}
    set2 = {q['pool_id'] for q in d2['questions']}
    check(len(set1) == len(set2) == 15, 'both draws size 15')
    check(set1 != set2, 'second draw must not repeat previous pool_id set when pool > 15')
    check(len(set1 ^ set2) == 2, 'exactly one swap for the unpicked question')
    check({'Cells', 'Energy'} == {q['topic'] for q in d2['questions']}, 'topic spread preserved')


def scenario_draw_small_pool_and_exclusions():
    _reset()
    u = _unit()
    taught = _material(u, 1, completed=True)
    untaught = _material(u, 2, drip=True, unlock_at='2099-01-01T00:00:00Z')
    unreadable = ss.upsert_canvas_material(
        u['id'], 'child-a', '3', type='Link', title='Video', position=0.5,
        text='Video text', canvas_updated=None, readable=False, today=TODAY, meta={'completed': True})[0]
    hidden_mat = _material(u, 0.25, completed=True)
    ss.update_material(hidden_mat['id'], {'hidden': True})
    _, eligible = _seed_pool(u, taught, [('Taught', 4, 1)])
    # Exclusions: untaught material, unreadable material, hidden material, hidden point, hidden question.
    _seed_pool(u, untaught, [('Future', 2, 1)], start_idx=10)
    _seed_pool(u, unreadable, [('Video', 2, 1)], start_idx=20)
    _seed_pool(u, hidden_mat, [('HiddenMat', 2, 1)], start_idx=30)
    hp = ss.add_point(u['id'], taught['id'], 'HiddenPt', 'Hidden fact.', TODAY)
    ss.update_point(hp['id'], {'hidden': True})
    ss.add_question(u['id'], hp['id'], taught['id'], 'recall', 'Hidden point Q?', ANSWER, TODAY)
    vp = ss.add_point(u['id'], taught['id'], 'Taught', 'Visible fact with hidden Q.', TODAY)
    hq = ss.add_question(u['id'], vp['id'], taught['id'], 'recall', 'Hidden Q?', ANSWER, TODAY)
    ss.set_question_hidden(hq['id'], True)
    task = _task(u)
    check(sa.draw_practice_test(task['id'], 'child-a', now=NOW) == {'status': 'none', 'retry_at': None}, 'unlinked none')
    sa.set_test_units(task['id'], [u['id']])
    draw = sa.draw_practice_test(task['id'], 'child-a', now=NOW, rng=random.Random(2))
    check(len(draw['questions']) == 4, 'small pool returns whole eligible pool')
    check({q['pool_id'] for q in draw['questions']} == {q['id'] for q in eligible}, 'only eligible questions drawn')
    check(sa.pool_size([u['id']], now=NOW) == 4, 'pool_size matches eligible count')


def scenario_draw_attempt_seen_and_card_reset():
    _reset()
    u = _unit()
    m1, m2 = _material(u, 1, completed=True), _material(u, 2, completed=True)
    p1 = ss.add_point(u['id'], m1['id'], 'Cells', 'Fact 1.', TODAY)
    p2 = ss.add_point(u['id'], m1['id'], 'Cells', 'Fact 2.', TODAY)
    p3 = ss.add_point(u['id'], m1['id'], 'Cells', 'Fact 3.', TODAY)
    p4 = ss.add_point(u['id'], m2['id'], 'Energy', 'Fact 4.', TODAY)
    q1 = ss.add_question(u['id'], p1['id'], m1['id'], 'recall', 'Q1?', ANSWER, TODAY)
    q2 = ss.add_question(u['id'], p2['id'], m1['id'], 'recall', 'Q2?', ANSWER, TODAY)
    q3 = ss.add_question(u['id'], p3['id'], m1['id'], 'recall', 'Q3?', ANSWER, TODAY)
    q4 = ss.add_question(u['id'], p4['id'], m2['id'], 'recall', 'Q4?', ANSWER, TODAY)
    c1 = ss.add_card(u['id'], m1['id'], 'C1?', ANSWER, TODAY, point_id=p1['id'])
    c2 = ss.add_card(u['id'], m1['id'], 'C2?', ANSWER, TODAY, point_id=p2['id'])
    c2_hidden = ss.add_card(u['id'], m1['id'], 'C2 hidden?', ANSWER, TODAY, point_id=p2['id'])
    ss.set_card_hidden(c2_hidden['id'], True)
    c3 = ss.add_card(u['id'], m1['id'], 'C3?', ANSWER, TODAY, point_id=p3['id'])
    c4_legacy = ss.add_card(u['id'], m2['id'], 'C4 legacy?', ANSWER, TODAY)
    for c in (c1, c2, c2_hidden, c3, c4_legacy):
        ss.put_review('child-a', c['id'], box=5, due_on='2026-12-15', last_status='right', today=TODAY)
    task = _task(u)
    sa.set_test_units(task['id'], [u['id']])
    draw = sa.draw_practice_test(task['id'], 'child-a', now=NOW, rng=random.Random(1))
    by_pool = {q['pool_id']: q['id'] for q in draw['questions']}
    attempt = sa.record_attempt('child-a', draw['id'], [
        {'question_id': by_pool[q1['id']], 'status': 'right'},
        {'question_id': by_pool[q2['id']], 'status': 'wrong'},
        {'question_id': by_pool[q3['id']], 'status': 'pending'},
        {'question_id': by_pool[q4['id']], 'status': 'wrong'},
    ], NOW)
    seen = {r['question_id']: r['right'] for r in ss.list_question_seen('child-a')}
    check(seen == {q1['id']: True, q2['id']: False, q3['id']: None, q4['id']: False}, 'seen rows written for draw')
    check(ss.get_review('child-a', c2['id'])['box'] == 1, 'missed point visible card reset to box 1')
    check(ss.get_review('child-a', c1['id'])['box'] == 5 and ss.get_review('child-a', c3['id'])['box'] == 5,
          'other points on same material untouched')
    check(ss.get_review('child-a', c2_hidden['id'])['box'] == 5, 'hidden card untouched')
    check(ss.get_review('child-a', c4_legacy['id'])['box'] == 1, 'fallback material match resets untagged card')
    # Pending question resolved later updates seen row.
    pending_row = ss.save_pending('child-a', 'question', 'my answer', test_id=draw['id'], question_id=by_pool[q3['id']])
    ss.attach_pending(attempt)
    pending_row = ss.list_retryable_pending('child-a', draw['id'])[0]
    ss.resolve_pending_question(pending_row, 'right')
    seen_after = {r['question_id']: r['right'] for r in ss.list_question_seen('child-a')}
    check(seen_after[q3['id']] is True, 'resolve_pending_question updates seen row')


def scenario_late_pending_resolution_keeps_newer_seen_and_attempt_date():
    _reset()
    u = _unit()
    m = _material(u, 1, completed=True)
    p1 = ss.add_point(u['id'], m['id'], 'Cells', 'Nucleus stores DNA.', TODAY)
    p2 = ss.add_point(u['id'], m['id'], 'Energy', 'Mitochondria make ATP.', TODAY)
    q1 = ss.add_question(u['id'], p1['id'], m['id'], 'recall', 'Where is DNA stored?', ANSWER, TODAY)
    q2 = ss.add_question(u['id'], p2['id'], m['id'], 'why', 'Why do cells need ATP?', ANSWER, TODAY)
    task = _task(u)
    sa.set_test_units(task['id'], [u['id']])
    day_a = dt.datetime(2026, 11, 28, 10, 0, 0)
    day_b = dt.datetime(2026, 11, 30, 14, 0, 0)
    draw_a = sa.draw_practice_test(task['id'], 'child-a', now=day_a, rng=random.Random(1))
    by_pool_a = {q['pool_id']: q['id'] for q in draw_a['questions']}
    # Draw A finishes with both q1 and q2 pending on Nov 28.
    attempt_a = sa.record_attempt('child-a', draw_a['id'], [
        {'question_id': by_pool_a[q1['id']], 'status': 'pending'},
        {'question_id': by_pool_a[q2['id']], 'status': 'pending'},
    ], day_a)
    ss.save_pending('child-a', 'question', 'wrong old answer', test_id=draw_a['id'], question_id=by_pool_a[q1['id']])
    ss.save_pending('child-a', 'question', 'right old answer', test_id=draw_a['id'], question_id=by_pool_a[q2['id']])
    ss.attach_pending(attempt_a)
    # Draw B on Nov 30 answers only q1 right (q2 not answered in B).
    draw_b = sa.draw_practice_test(task['id'], 'child-a', now=day_b, rng=random.Random(2))
    by_pool_b = {q['pool_id']: q['id'] for q in draw_b['questions']}
    attempt_b = sa.record_attempt('child-a', draw_b['id'], [
        {'question_id': by_pool_b[q1['id']], 'status': 'right'},
    ], day_b)
    # Later, Draw A's pending questions resolve (q1 wrong, q2 right).
    pending_by_q = {r['question_id']: r for r in ss.list_retryable_pending('child-a', draw_a['id'])}
    ss.resolve_pending_question(pending_by_q[by_pool_a[q1['id']]], 'wrong')
    ss.resolve_pending_question(pending_by_q[by_pool_a[q2['id']]], 'right')
    saved_a = ss.last_attempt('child-a', draw_a['id'])
    saved_b = ss.last_attempt('child-a', draw_b['id'])
    check(saved_a['missed'] == [by_pool_a[q1['id']]] and saved_a['right'] == 1 and saved_a['pending'] == [],
          'older draw A attempt still resolves its miss and right answer')
    check(saved_b == attempt_b, 'newer draw B attempt is unchanged')
    seen = {r['question_id']: r for r in ss.list_question_seen('child-a')}
    check(seen[q1['id']]['right'] is True and seen[q1['id']]['seen_on'] == '2026-11-30',
          f'seen row for q1 keeps newer draw B result and date: {seen[q1["id"]]}')
    check(seen[q2['id']]['right'] is True and seen[q2['id']]['seen_on'] == '2026-11-28',
          f'seen row for q2 updates with draw A attempt date, not resolution date: {seen[q2["id"]]}')
    # Same-second tie: draw C pending, draw D right at the exact same timestamp, C resolves wrong later.
    same_ts = dt.datetime(2026, 12, 1, 9, 0, 0)
    draw_c = sa.draw_practice_test(task['id'], 'child-a', now=same_ts, rng=random.Random(3))
    by_pool_c = {q['pool_id']: q['id'] for q in draw_c['questions']}
    attempt_c = sa.record_attempt('child-a', draw_c['id'], [
        {'question_id': by_pool_c[q2['id']], 'status': 'pending'},
    ], same_ts)
    ss.save_pending('child-a', 'question', 'wrong c', test_id=draw_c['id'], question_id=by_pool_c[q2['id']])
    ss.attach_pending(attempt_c)
    draw_d = sa.draw_practice_test(task['id'], 'child-a', now=same_ts, rng=random.Random(4))
    by_pool_d = {q['pool_id']: q['id'] for q in draw_d['questions']}
    sa.record_attempt('child-a', draw_d['id'], [
        {'question_id': by_pool_d[q2['id']], 'status': 'right'},
    ], same_ts)
    pending_c = ss.list_retryable_pending('child-a', draw_c['id'])[0]
    ss.resolve_pending_question(pending_c, 'wrong')
    seen_after = {r['question_id']: r for r in ss.list_question_seen('child-a')}
    check(ss.last_attempt('child-a', draw_c['id'])['missed'] == [by_pool_c[q2['id']]],
          'draw C attempt records its miss')
    check(seen_after[q2['id']]['right'] is True and seen_after[q2['id']]['seen_on'] == '2026-12-01',
          f'same-second draw D right survives late draw C miss: {seen_after[q2["id"]]}')


SCENARIOS.extend([
    scenario_draw_spread_unused_points_and_determinism,
    scenario_draw_ranking_unseen_wrong_oldest,
    scenario_draw_no_repeat,
    scenario_draw_small_pool_and_exclusions,
    scenario_draw_attempt_seen_and_card_reset,
    scenario_late_pending_resolution_keeps_newer_seen_and_attempt_date,
])


def scenario_coverage_excludes_unbuildable_material():
    _reset()
    u = _unit()
    live = _material(u, 1)
    ss.add_point(u['id'], live['id'], 'Life', 'Cells grow.')
    excluded = []
    for pos, fields in [(2, {'readable': False}), (3, {'hidden': True}), (4, {'text': ''})]:
        m = _material(u, pos)
        p = ss.add_point(u['id'], m['id'], 'Unavailable', f'Fact {pos}.')
        if pos == 2:
            ss.upsert_canvas_material(u['id'], u['member_id'], m['canvas_item_id'], type='File', title='Unread',
                                      position=pos, text=m['text'], canvas_updated=None, readable=False)
        else:
            ss.update_material(m['id'], fields)
        excluded.append((m, p))
    cov = sa.coverage(u['id'])
    check(cov['points'] == cov['building'] == 1 and cov['not_covered'] == 0,
          'coverage excludes unreadable, hidden and empty materials')
    check(all(t['name'] == 'Life' for aid in ('sheet', 'cards') for t in cov[aid]['topics']),
          'unavailable points disappear from Covers')
    check(len(ss.list_points(u['id'], False)) == 4, 'coverage does not retire unavailable points')
    m, p = excluded[0]
    ss.upsert_canvas_material(u['id'], u['member_id'], m['canvas_item_id'], type='File', title='Readable',
                              position=2, text=m['text'], canvas_updated=None, readable=True)
    check(sa.coverage(u['id'])['points'] == 2, 'readable material returns to coverage')


SCENARIOS.append(scenario_coverage_excludes_unbuildable_material)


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
