"""Worksheet contracts: isolated storage and mocked vision, no saved photos."""
import base64
from contextlib import ExitStack
import datetime as dt
import uuid
from unittest import mock

from harness import check
from services import model_pools, storage, study_aids as sa, study_store as ss, study_scan as scan


TODAY = dt.date(2026, 12, 1)
NOW = dt.datetime(2026, 12, 1, 12, tzinfo=dt.timezone.utc)
TABLES = ('units', 'materials', 'sections', 'cards', 'reviews', 'tests', 'attempts', 'test_units')
ANSWER = {'kind': 'term', 'correct': 'cell'}
PHOTO = {'mime': 'image/jpeg', 'b64': base64.b64encode(b'photo').decode('ascii')}


def reset():
    for name in TABLES:
        getattr(storage, f'study_{name}_table').truncate()
    storage.kid_tasks_table.truncate()


def snapshot():
    return [getattr(storage, f'study_{name}_table').all() for name in TABLES]


def unit(member='student-a', key='course_42', **kw):
    return ss.create_unit(member, key, 'Cells', **kw)


def material(u, pos, **meta):
    return ss.upsert_canvas_material(
        u['id'], u['member_id'], str(pos), type='Page', title='Lesson', position=pos,
        text='Cell text', canvas_updated=None, readable=True, today=TODAY, meta=meta)[0]


def task(u, due=TODAY.isoformat(), **fields):
    row = dict(id=uuid.uuid4().hex, member_id=u['member_id'], course_key=u['class_key'],
               title='Cell test', kind='test', status='open', due_date=due, url='')
    row.update(fields)
    storage.add_kid_task(row)
    return row


def raises(call):
    before = snapshot()
    try:
        call()
    except ValueError as exc:
        check(bool(str(exc)), 'plain validation message')
    else:
        raise AssertionError('expected ValueError')
    check(snapshot() == before, 'invalid edit writes nothing')


def read(images, settings=None):
    before = snapshot()
    row = scan.read_worksheet('student-a', images, settings)
    check(snapshot() == before, 'each read leaves every study table and row count unchanged')
    return row


def save(u, title='Sheet', text=' Cell text ', actor='parent'):
    return scan.save_worksheet(u['member_id'], u['id'], title, text, actor, NOW)


def scenario_placement():
    reset()
    u = unit()
    rows = [material(u, p, drip=True, completed=p <= 2) for p in range(1, 6)]
    check(scan.place_after_line(u['id'], NOW) == 2.5, 'between taught and upcoming')
    first = save(u)
    check(first['position'] == 2.5 and sa.taught_line(u['id'], NOW)['effective'] == 2.5,
          'scan advances line only to scan')
    check(all(not sa.is_taught(m, sa.taught_line(u['id'], NOW)) for m in rows[2:]),
          'lessons 3 through 5 remain coming up')
    # Holding the SAME line at 2 halves the gap; the live effective line has advanced.
    with mock.patch.object(sa, 'taught_line', return_value={'effective': 2}):
        check(save(u)['position'] == 2.25, 'repeat at same line halves gap')
    check(save(u)['position'] == 2.75, 'live line advances after the first scan')
    for p in range(1, 6):
        material(u, p, drip=True, completed=p <= 2)
    check(ss.get_material(first['id'])['position'] == 2.5, 'Canvas reread leaves scan position')
    hidden = ss.add_scan_material(u['id'], u['member_id'], 'Hidden', 'text', position=2.875)
    ss.update_material(hidden['id'], {'hidden': True})
    check(scan.place_after_line(u['id'], NOW) == 2.8125, 'hidden positions bound gap')
    opened = unit()
    material(opened, 4)
    check(scan.place_after_line(opened['id'], NOW) == 5, 'all taught appends')
    empty = unit()
    check(scan.place_after_line(empty['id'], NOW) == 1, 'empty starts at one')
    ss.update_unit(empty['id'], {'hand_line': 9})
    check(scan.place_after_line(empty['id'], NOW) == 10, 'line after last appends to line')


def scenario_read_validation():
    reset()
    u = unit()
    save(u)
    before = snapshot()
    bad = [None, {}, 'photo', [], [PHOTO] * 7, [None], [{}],
           [dict(PHOTO, mime='image/gif')], [dict(PHOTO, mime=[])],
           [dict(PHOTO, b64='not base64!')], [dict(PHOTO, b64='\u2603')], [dict(PHOTO, b64='')],
           [dict(PHOTO, b64=None)], [dict(PHOTO, b64=123)],
           [dict(PHOTO, b64=base64.b64encode(b'x' * (scan.MAX_PHOTO_BYTES + 1)).decode())]]
    with mock.patch.object(model_pools, 'call_pool_json') as pool, \
            mock.patch.object(model_pools, 'credentials') as creds:
        for images in bad:
            check(read(images, settings={})['error'], 'bad photo rejected')
            check(snapshot() == before, 'bad read changes no study tables')
        check(not pool.called and not creds.called, 'validation precedes credentials and pool')
        creds.return_value = ('', '')
        row = read([PHOTO], settings={})
        check(row['error'] == 'Reading photos needs an AI provider key (Config \u203a AI).', 'missing key copy')
        pool.assert_not_called()
    check(snapshot() == before, 'no-key read writes nothing')


def scenario_read_encoded_bound():
    reset()
    bound = ((scan.MAX_PHOTO_BYTES + 2) // 3) * 4
    with mock.patch.object(scan.base64, 'b64decode',
                           side_effect=AssertionError('invalid size reached decoder')) as decode, \
            mock.patch.object(model_pools, 'call_pool_json') as pool, \
            mock.patch.object(model_pools, 'credentials') as creds:
        for encoded in ('A' * (bound + 1), ''):
            row = read([dict(PHOTO, b64=encoded)], settings={})
            check(row['error'] == 'Each photo must contain data and be no larger than 10 MB.',
                  'encoded size rejected before decoding')
        decode.assert_not_called()
        pool.assert_not_called()
        creds.assert_not_called()


def scenario_read_truncation():
    reset()
    with mock.patch.object(model_pools, 'credentials', return_value=('model', 'test-key')), \
            mock.patch.object(model_pools, 'call_pool_json', return_value={
                'title': 'A' * 119 + '   B', 'text': 'A' * 59999 + '   B'}):
        row = read([PHOTO], settings={})
    check(row['error'] is None and row['title'] == 'A' * 119
          and row['text'] == 'A' * 59999, 'read trims whitespace exposed by truncation')


def scenario_read_pool():
    reset()
    u = unit()
    save(u)
    before = snapshot()
    images = [dict(PHOTO, mime=mime, extra='discard') for mime in
              ('image/jpeg', 'image/png', 'image/webp', 'image/heic', 'image/png', 'image/jpeg')]
    settings = {'test': 'settings'}
    with mock.patch.object(model_pools, 'credentials', return_value=('model', 'test-key')) as creds, \
            mock.patch.object(model_pools, 'call_pool_json', return_value={
                'title': '  Title  ', 'text': '  Printed\nstudent wrote: answer  '}) as pool:
        row = read(images, settings)
        check(row == dict(title='Title', text='Printed\nstudent wrote: answer', error=None), 'strips text')
        creds.assert_called_once_with('vision', settings)
        pool.assert_called_once()
        call = pool.call_args
        check(call.args[:3] == ('vision', 'test-key', scan.SYSTEM), 'vision pool and prompt')
        check(call.kwargs == dict(temperature=0.1, timeout_s=90, settings=settings,
                                  workflow='study_scan', images=[{k: p[k] for k in ('mime', 'b64')}
                                                               for p in images]), 'one foreground call, all photos')
        for raw, expected in [({'title': ' ' * 3, 'text': 'text'}, ('Worksheet', 'text')),
                              ({'title': 'T' * 130, 'text': 'x' * 60010}, ('T' * 120, 'x' * 60000))]:
            pool.return_value = raw
            row = read([PHOTO], settings)
            check((row['title'], row['text']) == expected and row['error'] is None, 'fallback and caps')
        for raw in ({'text': '  '}, {}, {'text': None}):
            pool.return_value = raw
            check(read([PHOTO], settings)['error'] ==
                  'Could not find any text on those photos.', 'empty text copy')
        for raw in ({'error': 'provider failed'}, {'error': ''}, {'deferred': True},
                    None, [], 'text', 7, {'text': ['bad shape']}):
            pool.return_value = raw
            row = read([PHOTO], settings)
            check(row['error'].startswith('Could not read the photos ('), 'pool failure never raises')
        pool.side_effect = RuntimeError('provider exception')
        check(read([PHOTO], settings)['error'].startswith(
            'Could not read the photos ('), 'exception never raises')
        pool.side_effect = RuntimeError('x' * 1000 + '\nsecond line')
        check(len(read([PHOTO], settings)['error']) < 200, 'short reason')
        creds.side_effect = RuntimeError('credential resolution failed')
        check(read([PHOTO], settings)['error'], 'credential exception never raises')
    check(snapshot() == before, 'all model reads leave every study table unchanged')


def scenario_default_unit():
    reset()
    early, late = unit(position=1), unit(position=4)
    material(early, 1, content_id=123)
    material(late, 1, content_id=456)
    task(late, '2026-12-03', url='/courses/42/quizzes/456')
    today_test = task(early, url='/courses/42/quizzes/123')
    other = unit('student-b', position=999)
    ss.set_test_units(task(other)['id'], [other['id']], True)
    for fields in ({'status': 'done'}, {'kind': 'homework'}, {'due_date': '2026-11-30'},
                   {'due_date': None}):
        ss.set_test_units(task(late, **fields)['id'], [late['id']], True)
    before = snapshot()
    with ExitStack() as stack:
        writes = []
        for name in TABLES:
            table = getattr(storage, f'study_{name}_table')
            for method in ('insert', 'update', 'remove', 'truncate'):
                writes.append(stack.enter_context(mock.patch.object(table, method, wraps=getattr(table, method))))
        check(scan.default_unit('student-a', 'course_42', TODAY)['id'] == early['id'], 'soonest test wins')
        check(scan.default_unit('student-a', 'course_missing', TODAY) is None, 'class with no units')
        check(not any(w.called for w in writes), 'default resolution makes zero writes')
    check(snapshot() == before and not ss.get_test_units(today_test['id']), 'automatic match not saved')
    # Stored links override the Canvas URL, including links to another member.
    ss.set_test_units(today_test['id'], [late['id']], True)
    check(scan.default_unit('student-a', 'course_42', TODAY)['id'] == late['id'], 'hand link wins')
    ss.set_test_units(today_test['id'], [other['id']], True)
    check(scan.default_unit('student-a', 'course_42', TODAY)['id'] == late['id'], 'foreign link ignored')
    wrong_class = task(early, course_key='course_99')
    ss.set_test_units(wrong_class['id'], [early['id']], True)
    check(scan.default_unit('student-a', 'course_42', TODAY)['id'] == late['id'], 'another class test ignored')
    storage.kid_tasks_table.truncate()
    newest = unit(position=4)
    ss.update_unit(newest['id'], {'position': 4})
    check(scan.default_unit('student-a', 'course_42', TODAY)['id'] == newest['id'], 'position then creation tie')
    check(scan.default_unit('student-b', 'course_42', TODAY)['id'] == other['id'], 'member scope')
    check(scan.default_unit('missing', 'course_42', TODAY) is None, 'missing member')


def scenario_edits():
    reset()
    u, target, foreign = unit(), unit(), unit('student-b')
    material(target, 1, completed=True, drip=True)
    material(target, 2, drip=True)
    with mock.patch.object(model_pools, 'call_pool_json', side_effect=AssertionError('edit called AI')):
        for uid, actor, text in [('missing', 'parent', 'text'), (foreign['id'], 'parent', 'text'),
                                 (u['id'], '', 'text'), (u['id'], '  ', 'text'),
                                 (u['id'], None, 'text'), (u['id'], 'parent', '  ')]:
            raises(lambda: scan.save_worksheet('student-a', uid, 'Sheet', text, actor, NOW))
        row = save(u, '  ' + 'T' * 130 + ' ', ' ' + 'x' * 60010 + ' ')
        check(row['title'] == 'T' * 120 and row['text'] == 'x' * 60000, 'save strips and caps')
        check(save(u, ' ')['title'] == 'Worksheet', 'save blank title fallback')
        canvas = material(u, 8)
        other_scan = save(foreign)
        for mid in ('missing', canvas['id'], other_scan['id']):
            raises(lambda: scan.move_worksheet(mid, target['id'], 'student-a', NOW))
            raises(lambda: scan.rename_worksheet(mid, 'student-a', 'New'))
            raises(lambda: scan.delete_worksheet(mid, 'student-a'))
        for uid in ('missing', foreign['id']):
            raises(lambda: scan.move_worksheet(row['id'], uid, 'student-a', NOW))
        card = ss.add_card(u['id'], row['id'], 'What?', ANSWER, TODAY)
        ss.put_review('student-a', card['id'], box=2, due_on=TODAY, last_status='right')
        moved = scan.move_worksheet(row['id'], target['id'], 'student-a', NOW)
        check(moved['unit_id'] == target['id'] and moved['position'] == 1.5, 'target placement')
        check(ss.get_card(card['id'])['unit_id'] == target['id'], 'cards move with worksheet')
        renamed = scan.rename_worksheet(row['id'], 'student-a', '  New  ')
        check(renamed['title'] == 'New', 'rename strips')
        check(scan.rename_worksheet(row['id'], 'student-a', ' ')['title'] == 'Worksheet', 'rename fallback')
        check(len(scan.rename_worksheet(row['id'], 'student-a', 'T' * 200)['title']) == 120, 'rename cap')
        scan.delete_worksheet(row['id'], 'student-a')
        check(ss.get_material(row['id']) is None and ss.get_card(card['id']) is None
              and ss.get_review('student-a', card['id']) is None, 'delete cascades to cards and reviews')


def scenario_default_unit_without_class():
    reset()
    unit()
    check([scan.default_unit('student-a', key, TODAY) for key in (None, '  ', 42)]
          == [None, None, None], 'no default unit without a nonblank string class')


def same_unit_move(*, hidden=False, all_at_once=False):
    reset()
    u = unit()
    for pos in range(1, 3 if all_at_once else 4):
        material(u, pos, **({} if all_at_once else dict(drip=True, completed=pos <= 2)))
    row = save(u)
    if hidden:
        row = ss.update_material(row['id'], {'hidden': True})
    check(row['position'] == (3 if all_at_once else 2.5), 'regression starting position')
    before = snapshot()
    with ExitStack() as stack:
        writes = []
        for name in TABLES:
            table = getattr(storage, f'study_{name}_table')
            for method in ('insert', 'update', 'remove', 'truncate'):
                writes.append(stack.enter_context(mock.patch.object(table, method, wraps=getattr(table, method))))
        placement = stack.enter_context(mock.patch.object(scan, 'place_after_line', wraps=scan.place_after_line))
        ownership = stack.enter_context(mock.patch.object(scan, '_owned_unit', wraps=scan._owned_unit))
        for _ in range(2):
            moved = scan.move_worksheet(row['id'], u['id'], u['member_id'], NOW)
            check(moved == row and ss.get_material(row['id']) == row, 'same-unit move preserves entire scan')
        check(ownership.call_count == 2, 'same-unit moves still verify target ownership')
        placement.assert_not_called()
        check(not any(w.called for w in writes), 'same-unit moves make zero writes')
    check(snapshot() == before, 'same-unit moves leave all study data unchanged')


def scenario_same_unit_visible():
    same_unit_move()


def scenario_same_unit_all_at_once():
    same_unit_move(all_at_once=True)


def scenario_same_unit_hidden():
    same_unit_move(hidden=True)


def scenario_save_truncation():
    reset()
    row = save(unit(), 'A' * 119 + '   B', 'A' * 59999 + '   B')
    check(row['title'] == 'A' * 119 and row['text'] == 'A' * 59999,
          'save trims whitespace exposed by truncation')
    renamed = scan.rename_worksheet(row['id'], 'student-a', 'A' * 119 + '   B')
    check(renamed['title'] == 'A' * 119, 'rename trims whitespace exposed by truncation')


SCENARIOS = [scenario_placement, scenario_read_validation, scenario_read_pool,
             scenario_default_unit, scenario_edits, scenario_read_encoded_bound,
             scenario_read_truncation, scenario_default_unit_without_class,
             scenario_same_unit_visible, scenario_same_unit_all_at_once,
             scenario_same_unit_hidden, scenario_save_truncation]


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
