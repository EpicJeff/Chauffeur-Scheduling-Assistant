"""Study HTTP contract: isolated storage, no providers, real request dispatch."""
import datetime as dt
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from unittest import mock

from harness import check
from fastapi.testclient import TestClient
from services import storage, auth, study_store as ss, study_aids as sa, study_scan
import main

logging.getLogger('httpx').setLevel(logging.WARNING)

TABLES = ('units', 'materials', 'sections', 'cards', 'reviews', 'tests', 'attempts', 'test_units', 'pending',
          'points', 'questions', 'question_seen')
SECRET = 'answer-only-zygotic'


def seed():
    for name, table in vars(storage).items():
        if name.endswith('_table'):
            table.truncate()
    for mid, role in [('student', 'child'), ('sibling', 'child'), ('parent', 'parent'), ('helper', 'helper')]:
        storage.add_member(dict(id=mid, name=mid.title(), role=role))
    c = storage.ensure_school_class('student', 'science', 'Science')
    storage.update_school_class(c['id'], {'name': 'Science'})
    u = ss.create_unit('student', 'science', 'Cells')
    m = ss.upsert_canvas_material(u['id'], 'student', '1', type='Page', title='Cell lesson',
        position=1, text='Lesson', canvas_updated=None, readable=True, meta={'completed': True})[0]
    later = ss.upsert_canvas_material(u['id'], 'student', '2', type='Page', title='Later',
        position=2, text='Later', canvas_updated=None, readable=True)[0]
    card = ss.add_card(u['id'], m['id'], 'Name the cell?', {'kind': 'term', 'correct': SECRET})
    hidden = ss.add_card(u['id'], later['id'], 'Hidden?', {'kind': 'term', 'correct': SECRET})
    ss.set_card_hidden(hidden['id'], True)
    ss.add_section(u['id'], 'Cells', ['A lesson'], [m['id']])
    ss.add_section(u['id'], 'Later', ['A later lesson'], [later['id']])
    task = dict(id='exam', member_id='student', title='Cell test', kind='test', status='open',
                due_date=(dt.date.today() + dt.timedelta(days=1)).isoformat(), course_key='science')
    storage.add_kid_task(task)
    sa.set_test_units('exam', [u['id']])
    test = ss.save_test('exam', [u['id']], [dict(id='q1', prompt='Name it?',
        answer={'kind': 'term', 'correct': SECRET}, material_id=m['id'])], 'hash')
    other = ss.create_unit('sibling', 'science', 'Other')
    return u, m, card, test, other


def pool_fixture(count=20):
    u, m, *_ = seed()
    questions, points = [], []
    for i in range(count):
        p = ss.add_point(u['id'], m['id'], ['Cells', 'Energy', 'Walls'][i % 3], f'Point {i}')
        q = ss.add_question(u['id'], p['id'], m['id'], 'recall', f'Question {i}?', {'kind': 'term', 'correct': 'cell'})
        points.append(p)
        questions.append(q)
    return u, m, points, questions


def snapshots():
    return {n: json.dumps(getattr(storage, 'study_' + n + '_table').all(), sort_keys=True) for n in TABLES}


def summary_fixture():
    u, m, card, test, other = seed()
    today = dt.date.today()
    ss.update_material(m['id'], {'meta': {'completed': True, 'content_id': '1'}})
    ss.put_review('student', card['id'], box=3, due_on=today, last_status='right')
    future = ss.add_card(u['id'], m['id'], 'Reviewed later?', {'kind': 'term', 'correct': SECRET})
    ss.put_review('student', future['id'], box=2, due_on=today + dt.timedelta(days=2), last_status='right')
    ss.add_card(u['id'], None, 'Unbound?', {'kind': 'term', 'correct': SECRET})
    later = ss.list_materials(u['id'])[1]
    ss.add_card(u['id'], later['id'], 'Coming up?', {'kind': 'term', 'correct': SECRET})
    extra = ss.create_unit('student', 'science', 'Genetics')
    sheet = ss.add_scan_material(extra['id'], 'student', 'Genes', 'Lesson')
    ss.add_card(extra['id'], sheet['id'], 'Gene?', {'kind': 'term', 'correct': SECRET})
    # Exercise stored links and the read-only Canvas matching fallback.
    storage.add_kid_task(dict(id='canvas-exam', member_id='student', title='Canvas test', kind='test',
        status='open', due_date=today.isoformat(), course_key='science',
        url='https://school.invalid/courses/1/assignments/1'))
    return u, extra


def scenario_summary_cost_and_parity():
    units = summary_fixture()
    expected = {u['id']: {'progress': sa.progress('student', u['id']),
        'due_cards': sum(c['unit_id'] == u['id'] for c in sa.todays_cards('student', limit=1000)),
        'test': main._study_test_summary(sa.unit_tests(u['id'])[0]) if sa.unit_tests(u['id']) else None} for u in units}
    with mock.patch.object(auth, 'enforcing', return_value=False), mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member):
        client = TestClient(main.app)
        with ExitStack() as stack:
            calls = {name: stack.enter_context(mock.patch.object(ss, name, wraps=getattr(ss, name)))
                     for name in ('list_reviews', 'list_materials', 'list_cards', 'get_test_units')}
            tasks = stack.enter_context(mock.patch.object(storage, 'get_kid_tasks', wraps=storage.get_kid_tasks))
            before = snapshots()
            response = client.get('/api/study/units?member_id=student', headers={'x-member-token': 'student'})
            check(response.status_code == 200, response.text)
            for row in response.json():
                check({k: row[k] for k in expected[row['id']]} == expected[row['id']], 'summary matches service functions')
            check(calls['list_reviews'].call_count == 1, 'one reviews read per child')
            check(tasks.call_count == 1 and calls['get_test_units'].call_count == 2, 'one upcoming test-link pass')
            for name in ('list_materials', 'list_cards'):
                check([c.args[0] for c in calls[name].call_args_list] == [u['id'] for u in units], 'one ' + name + ' per unit')
            check(before == snapshots(), 'summary remains read-only')
        with mock.patch.object(ss, 'list_materials', wraps=ss.list_materials) as materials, mock.patch.object(ss, 'list_cards', wraps=ss.list_cards) as cards:
            r = client.get(f'/api/study/units/{units[0]["id"]}?member_id=student', headers={'x-member-token': 'student'})
            check(r.json()['progress'] == expected[units[0]['id']]['progress'], 'detail progress parity')
            check(materials.call_count == cards.call_count == 1, 'detail reuses materials and cards')
        storage.study_tests_table.truncate()
        ss.update_unit(units[0]['id'], {'status_line': 'Waiting for allowance'})
        with mock.patch.object(sa, 'unit_tests', side_effect=AssertionError('Do not loop over units')):
            for task in ('exam', 'canvas-exam'):
                r = client.get(f'/api/study/tests/{task}?member_id=student', headers={'x-member-token': 'student'})
                check(r.status_code == 200 and r.json()['status'] == 'none'
                      and r.json()['unit_ids'] == [units[0]['id']]
                      and r.json()['message'] == 'Waiting for allowance', 'direct test links and matching fallback')


def scenario_materials_roles_and_trim():
    u, m, card, test, other = seed()
    link_meta = {'parent': '1', 'url': 'https://docs.google.com/document/d/demo/edit',
                 'unread_reason': 'sign-in', 'read_at': '2026-12-02T12:00:00+00:00'}
    link, _ = ss.upsert_canvas_material(u['id'], 'student', '1#link', type='Link', title='Reading',
        position=1, text='', canvas_updated=None, readable=False, meta=link_meta)
    sheet = ss.add_scan_material(u['id'], 'student', 'Fractional', 'Lesson')
    with storage.db_lock:
        storage.study_materials_table.update({'position': 1.5, 'hidden': True}, storage.Query().id == sheet['id'])
    with mock.patch.object(auth, 'enforcing', return_value=False), mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member):
        client = TestClient(main.app)
        detail = client.get(f'/api/study/units/{u["id"]}?member_id=student', headers={'x-member-token': 'student'}).json()
        material = next(row for row in detail['materials'] if row['id'] == sheet['id'])
        check(material.get('position') == 1.5 and material.get('hidden') is True, 'materials expose positions and hidden state')
        linked = next(row for row in detail['materials'] if row['id'] == link['id'])
        check(linked['meta'] == link_meta and linked['readable'] is False, 'material API exposes link URL and unread reason')
        for target in ('student', 'parent', 'missing'):
            r = client.get('/api/study/units?member_id=' + target, headers={'x-member-token': 'helper'})
            check(r.status_code == 403, 'helper role checked before target')
        r = client.post('/api/study/units', json={'member_id': 'student', 'class_key': ' science ', 'name': 'Trim'}, headers={'x-member-token': 'student'})
        check(r.status_code == 200 and r.json()['class_key'] == 'science', 'class key stripped')


def scenario_worksheet_threadpool():
    import asyncio
    import threading
    seed()
    def read(*args):
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return {'worker_thread': threading.get_ident()}
        raise AssertionError('Blocking worksheet read ran on the event loop')
    with mock.patch.object(auth, 'enforcing', return_value=False), mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member), mock.patch.object(study_scan, 'read_worksheet', side_effect=read):
        r = TestClient(main.app).post('/api/study/worksheet/read', data={'member_id': 'student'},
            files=[('photos', ('sheet.png', b'image', 'image/png'))], headers={'x-member-token': 'student'})
        check(r.status_code == 200 and r.json().get('worker_thread'), 'worksheet read runs in a worker')


def scenario_study_indexes():
    from services.storage_sqlite import _translate
    fields = {'units': ('id', 'member_id'), 'materials': ('id', 'unit_id'), 'sections': ('unit_id',),
              'cards': ('id', 'unit_id', 'material_id'), 'reviews': ('member_id', 'card_id'),
              'tests': ('id', 'task_id'), 'attempts': ('member_id', 'test_id'), 'test_units': ('task_id', 'unit_id'),
              'pending': ('member_id',)}
    for name, keys in fields.items():
        table = getattr(storage, 'study_' + name + '_table')
        for key in keys:
            sql, params = _translate(getattr(storage.Query(), key) == 'fixture')
            plan = table._conn().execute(f'EXPLAIN QUERY PLAN SELECT doc_id, data FROM "{table.name}" WHERE {sql} ORDER BY doc_id', params).fetchall()
            check(any('USING INDEX idx_' + table.name + '_' + key in row[3] for row in plan), f'indexed Query lookup: {name}.{key}')


def scenario_routes(default_actor='student'):
    u, m, card, test, other = seed()
    with ExitStack() as stack:
        stack.enter_context(mock.patch.object(auth, 'enforcing', return_value=False))
        stack.enter_context(mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member))
        stack.enter_context(mock.patch('services.model_pools.call_pool_json', side_effect=AssertionError('Live pool')))
        client = TestClient(main.app)
        def req(method, path, body=None, actor=default_actor, code=200):
            r = client.request(method, '/api/study/' + path, json=body,
                headers={'x-member-token': actor})
            check(r.status_code == code, f'{method} {path}: {r.status_code} {r.text}')
            return r.json()
        before = snapshots()
        for path in ['units?member_id=student', 'units?member_id=student&class_key=science',
                     f'units/{u["id"]}?member_id=student', 'cards/today?member_id=student',
                     'tests/exam?member_id=student', 'worksheet/default-unit?member_id=student&class_key=science']:
            data = req('GET', path)
            check(SECRET not in json.dumps(data), f'Answer leaked: {path}')
        check(before == snapshots(), 'GETs must not write any study table, even a stale auto line')
        units = req('GET', 'units?member_id=student')
        check(units[0]['due_cards'] == 1 and units[0]['class_display'] == 'Science', 'unit summary')
        detail = req('GET', f'units/{u["id"]}?member_id=student')
        check(detail['cards'][1]['hidden'] and detail['cards'][1]['coming_up'], 'hidden and coming up')
        for actor in ['student', 'parent']:
            req('GET', 'units?member_id=student', actor=actor)
        # Every entry point has the same actor gate, before any service write.
        protected = [
            ('POST', 'pending/check', {'member_id': 'student'}),
            ('GET', f'units/{u["id"]}?member_id=student', None),
            ('GET', 'cards/today?member_id=student', None),
            ('GET', 'tests/exam?member_id=student', None),
            ('GET', 'worksheet/default-unit?member_id=student&class_key=science', None),
            ('POST', 'units', {'member_id': 'student', 'class_key': 'science', 'name': 'Denied'}),
            ('POST', f'units/{u["id"]}/line', {'member_id': 'student', 'position': 2}),
            ('POST', f'units/{u["id"]}/update', {'member_id': 'student'}),
            ('POST', f'cards/{card["id"]}/answer', {'member_id': 'student', 'given': SECRET}),
            ('POST', f'cards/{card["id"]}/hide', {'member_id': 'student', 'hidden': True}),
            ('POST', 'tests/exam/draw', {'member_id': 'student'}),
            ('POST', 'tests/exam/build', {'member_id': 'student'}),
            ('POST', f'tests/{test["id"]}/answer', {'member_id': 'student', 'question_id': 'q1', 'given': SECRET}),
            ('POST', f'tests/{test["id"]}/finish', {'member_id': 'student', 'results': []}),
            ('POST', 'tests/exam/units', {'member_id': 'student', 'unit_ids': []}),
            ('POST', 'worksheet/save', {'member_id': 'student', 'unit_id': u['id'], 'text': 'No'}),
            ('PATCH', f'materials/{m["id"]}', {'member_id': 'student', 'title': 'No'}),
            ('DELETE', f'materials/{m["id"]}?member_id=student', None),
        ]
        before = snapshots()
        for method, path, body in protected:
            for denied in ['helper', 'sibling']:
                req(method, path, body, actor=denied, code=403)
        check(before == snapshots(), 'refused actors never write')
        req('GET', 'units?member_id=student', actor='helper', code=403)
        req('GET', 'units?member_id=sibling', actor='student', code=403)
        req('GET', f'units/{other["id"]}?member_id=student', code=404)
        req('GET', 'units?member_id=parent', actor='parent', code=400)
        b = {'member_id': 'student'}
        check(req('POST', f'units/{u["id"]}/line', dict(b, position=2))['effective'] == 2, 'hand line')
        req('POST', f'units/{u["id"]}/line', dict(b, position=-1), code=400)
        req('POST', f'units/{u["id"]}/line', dict(b, position=None))
        req('POST', 'units', dict(b, name='   '), code=400)
        req('POST', 'units', dict(b, name='x' * 81), code=400)
        check(req('POST', 'units', dict(b, class_key='science', name='  Hand unit  '))['name'] == 'Hand unit', 'trim')
        with mock.patch.object(sa, 'update_unit', return_value={'status': 'waiting'}) as call:
            check(req('POST', f'units/{u["id"]}/update', b) == {'status': 'waiting'}, 'foreground service result')
            check(call.call_args.kwargs == {'foreground': True}, 'foreground')
        with mock.patch.object(sa, 'draw_practice_test', return_value={'status': 'waiting', 'retry_at': None}) as call:
            for path in ('tests/exam/draw', 'tests/exam/build'):
                check(req('POST', path, b) == {'status': 'waiting', 'retry_at': None}, 'draw/build waiting result')
            check(call.call_args.args == ('exam', 'student'), 'draw passes task and member')
        draw_stub = dict(test, draw=True, member_id='student',
                         questions=[dict(test['questions'][0], pool_id='p1', point_id='pt1', topic='Cells')])
        with mock.patch.object(sa, 'draw_practice_test', return_value=draw_stub):
            for path in ('tests/exam/draw', 'tests/exam/build'):
                res = req('POST', path, b)
                check(SECRET not in json.dumps(res), f'{path} response never leaks answers')
                check(res['test_id'] == test['id'] and 'covers' in res and 'pool_size' in res and 'small_pool' in res,
                      f'{path} returns GET draw shape')
        answer = req('POST', f'cards/{card["id"]}/answer', dict(b, given=SECRET))
        check(answer['status'] == 'right' and ss.get_review('student', card['id']), 'checked and recorded')
        req('POST', f'cards/{card["id"]}/answer', dict(b, given='x' * 501), code=400)
        req('POST', f'cards/{card["id"]}/hide', dict(b, hidden=True))
        check(ss.get_card(card['id'])['hidden'], 'hidden')
        req('POST', f'tests/{test["id"]}/answer', dict(b, question_id='q1', given=SECRET))
        req('POST', f'tests/{test["id"]}/answer', dict(b, question_id='q1', given='x' * 501), code=400)
        req('POST', f'tests/{test["id"]}/answer', dict(b, question_id='foreign', given='x'), code=404)
        check(not ss.list_attempts('student'), 'one question does not store an attempt')
        attempt = req('POST', f'tests/{test["id"]}/finish', dict(b, results=[{'question_id': 'q1', 'status': 'right'}]))
        check(attempt['right'] == 1 and attempt['attempt_line'], 'attempt plus line')
        req('POST', 'tests/exam/units', dict(b, unit_ids=[other['id']]), code=404)
        req('POST', 'tests/exam/units', dict(b, unit_ids=[u['id']]))
        saved = req('POST', 'worksheet/save', dict(b, unit_id=u['id'], title='Scan', text='Text'))
        req('PATCH', f'materials/{saved["id"]}', dict(b, title='Renamed'))
        dest = req('POST', 'units', dict(b, class_key='science', name='Destination'))
        req('PATCH', f'materials/{saved["id"]}', dict(b, unit_id=dest['id']))
        check(ss.get_material(saved['id'])['unit_id'] == dest['id'], 'scan moved')
        req('DELETE', f'materials/{saved["id"]}?member_id=student')
        req('PATCH', f'materials/{m["id"]}', dict(b, title='No'), code=400)
        req('DELETE', f'materials/{m["id"]}?member_id=student', code=400)
        with mock.patch.object(study_scan, 'read_worksheet', return_value={'error': 'Try again'}) as read:
            for denied in ['helper', 'sibling']:
                r = client.post('/api/study/worksheet/read', data=b,
                    files=[('photos', ('sheet.png', b'image', 'image/png'))], headers={'x-member-token': denied})
                check(r.status_code == 403, 'scan identity gate')
            for count, code in [(0, 400), (1, 200), (7, 400)]:
                r = client.post('/api/study/worksheet/read', data=b,
                    files=[('photos', ('sheet.png', b'image', 'image/png'))] * count,
                    headers={'x-member-token': default_actor})
                check(r.status_code == code, f'photo count {count}: {r.status_code}')
            check(read.call_count == 1 and read.call_args.args[1] == [{'mime': 'image/png', 'b64': 'aW1hZ2U='}], 'one encoded call')
            r = client.post('/api/study/worksheet/read', data=b,
                files=[('photos', ('large.png', b'x' * (10 * 1024 * 1024 + 1), 'image/png'))],
                headers={'x-member-token': default_actor})
            check(r.status_code == 413 and read.call_count == 1, 'size rejected before reading service')
        with mock.patch.object(auth, 'enforcing', return_value=True):
            req('POST', 'units', dict(b, name='Impersonation', actor_id='parent'), actor='student', code=403)
        # Missing and waiting tests are reads, even when material is ready.
        storage.study_tests_table.truncate()
        ss.update_unit(u['id'], {'status_line': 'Updating, next try at tomorrow'})
        before = snapshots()
        check(req('GET', 'tests/exam?member_id=student') == {'status': 'none', 'unit_ids': [u['id']],
              'class_key': 'science', 'message': 'Updating, next try at tomorrow', 'pending_count': 0}, 'deferred is not running')
        check(before == snapshots(), 'waiting read does not build or persist links')
        ss.update_unit(u['id'], {'status_line': ''})
        check(req('GET', 'tests/exam?member_id=student') == {'status': 'none', 'unit_ids': [u['id']],
              'class_key': 'science', 'message': '', 'pending_count': 0}, 'none status')


def scenario_foreign_ids_and_choices():
    u, m, card, test, other = seed()
    foreign_material = ss.add_scan_material(other['id'], 'sibling', 'Private sheet', 'Private text')
    foreign_card = ss.add_card(other['id'], foreign_material['id'], 'Private?', {'kind': 'term', 'correct': SECRET})
    storage.add_kid_task(dict(id='other-exam', member_id='sibling', title='Private exam', kind='test',
        status='open', due_date=(dt.date.today() + dt.timedelta(days=1)).isoformat()))
    foreign_test = ss.save_test('other-exam', [other['id']], [], 'private')
    choice = ss.add_card(u['id'], m['id'], 'Choose?', {'kind': 'choice', 'choices': ['Red', 'Blue'],
        'correct_index': 1, 'correct': 'Blue', 'why': SECRET})
    number = ss.add_card(u['id'], m['id'], 'How many?', {'kind': 'number', 'value': 17, 'correct': '17', 'why': SECRET})
    with mock.patch.object(auth, 'enforcing', return_value=False), mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member):
        client = TestClient(main.app)
        b = {'member_id': 'student'}
        paths = [('GET', 'tests/other-exam?member_id=student', None),
            ('POST', 'tests/other-exam/draw', b),
            ('POST', 'tests/other-exam/build', b),
            ('POST', 'tests/other-exam/units', dict(b, unit_ids=[u['id']])),
            ('POST', f'cards/{foreign_card["id"]}/answer', dict(b, given='x')),
            ('POST', f'cards/{foreign_card["id"]}/hide', dict(b, hidden=True)),
            ('POST', f'tests/{foreign_test["id"]}/answer', dict(b, question_id='q', given='x')),
            ('POST', f'tests/{foreign_test["id"]}/finish', dict(b, results=[])),
            ('PATCH', f'materials/{foreign_material["id"]}', dict(b, title='No')),
            ('DELETE', f'materials/{foreign_material["id"]}?member_id=student', None),
            ('POST', 'worksheet/save', dict(b, unit_id=other['id'], title='No', text='No'))]
        before = snapshots()
        for method, path, body in paths:
            r = client.request(method, '/api/study/' + path, json=body, headers={'x-member-token': 'student'})
            check(r.status_code == 404, f'foreign object {method} {path}: {r.text}')
        check(before == snapshots(), 'foreign ids never write')
        r = client.get('/api/study/cards/today?member_id=student', headers={'x-member-token': 'student'})
        rows = {c['id']: c for c in r.json()['cards']}
        check(rows[choice['id']]['choices'] == ['Red', 'Blue'] and rows[choice['id']]['answer_kind'] == 'choice', 'choices projected')
        check('choices' not in rows[number['id']], 'non-choice has no choices')
        check(SECRET not in r.text, 'why stays private')
        before = snapshots()
        r = client.get('/api/study/units?member_id=student&actor_id=student')
        check(r.status_code == 200 and before == snapshots(), 'query claim allowed without a token')


def scenario_pending_recovery():
    u, m, card, test, other = seed()
    answer = dict(kind='short', correct='Cell membranes control what goes in and out.')
    ss.update_card_answer(card['id'], answer)
    questions = [dict(test['questions'][0], answer=answer)]
    with storage.db_lock:
        storage.study_tests_table.update({'questions': questions}, storage.Query().id == test['id'])
    b = {'member_id': 'student'}
    with mock.patch.object(auth, 'enforcing', return_value=False), mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member):
        client = TestClient(main.app)
        def req(method, path, body=None):
            r = client.request(method, '/api/study/' + path, json=body, headers={'x-member-token': 'student'})
            check(r.status_code == 200, r.text)
            return r.json()
        with mock.patch('services.model_pools.credentials', return_value=('model', 'fake')), \
                mock.patch('services.model_pools.call_pool_json', return_value={'error': 'grader down'}):
            for _ in range(2):
                req('POST', f'cards/{card["id"]}/answer', dict(b, given='  original answer  '))
                req('POST', f'tests/{test["id"]}/answer', dict(b, question_id='q1', given=17))
            check(len(ss.list_pending('student')) == 2 and not ss.get_review('student', card['id']), 'upsert pending without review')
            check([p['given'] for p in ss.list_pending('student')] == ['  original answer  ', 17], 'given saved as sent')
            before = snapshots()
            check(req('GET', 'cards/today?member_id=student')['pending_count'] == 1, 'member retryable count')
            check(req('GET', f'units/{u["id"]}?member_id=student')['pending_count'] == 1, 'unit response retryable count')
            check(req('GET', 'tests/exam?member_id=student')['pending_count'] == 0, 'unfinished question excluded')
            check(before == snapshots(), 'GETs do not retry or write pending')
            response = req('POST', 'pending/check', b)
            check(response == {'checked': [], 'still_pending': 1}, 'outage stops immediately')
            check([p['tries'] for p in ss.list_pending('student')] == [1, 0], 'only first row retried')
        # An unfinished question is never consumed by the retry path.
        with mock.patch.object(sa.study_check, 'check', return_value={'status': 'right'}) as grader:
            response = req('POST', 'pending/check', b)
            check(len(response['checked']) == 1 and response['still_pending'] == 0 and grader.call_count == 1, 'unfinished question left alone')
        review = ss.get_review('student', card['id'])
        attempt = req('POST', f'tests/{test["id"]}/finish', dict(b, results=[dict(question_id='q1', status='pending')]))
        check(ss.list_pending('student')[0]['attempt_id'] == attempt['id'], 'finish attaches attempt')
        with mock.patch.object(sa.study_check, 'check', return_value={'status': 'right'}) as grader:
            response = req('POST', 'pending/check', b)
            check(response['checked'] == [dict(kind='question', card_id=None, test_id=test['id'], question_id='q1', status='right')]
                  and response['still_pending'] == 0, 'resolved question response')
            changed = ss.last_attempt('student', test['id'])
            check(changed['right'] == 1 and changed['pending'] == [] and changed['missed'] == [], 'attempt changed exactly once')
            check(req('POST', 'pending/check', b) == {'checked': [], 'still_pending': 0} and grader.call_count == 1, 'second check idle')
            check(ss.last_attempt('student', test['id']) == changed and ss.get_review('student', card['id']) == review, 'no duplicate progress')


def scenario_linked_later_test_and_running():
    u, m, card, test, other = seed()
    storage.add_kid_task(dict(id='later-exam', member_id='student', title='Later test', kind='test', status='open',
        due_date=(dt.date.today() + dt.timedelta(days=2)).isoformat(), course_key='science'))
    sa.set_test_units('later-exam', [u['id']])
    with mock.patch.object(auth, 'enforcing', return_value=False), mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member):
        client = TestClient(main.app)
        def get():
            return client.get('/api/study/tests/later-exam?member_id=student', headers={'x-member-token': 'student'}).json()
        before = snapshots()
        check(get()['unit_ids'] == [u['id']] and get()['class_key'] == 'science', 'later test knows shared link')
        check(before == snapshots(), 'link lookup read only')
        with mock.patch('services.model_pools.credentials', return_value=('model', 'fake')), \
                mock.patch('services.model_pools.call_pool_json', return_value={'deferred': True}):
            sa.build_practice_test('later-exam')
        check(get()['status'] == 'none' and get()['message'], 'deferred background leaves foreground action')
        with mock.patch('services.model_pools.credentials', return_value=('model', 'fake')), \
                mock.patch('services.model_pools.call_pool_json', side_effect=RuntimeError('provider failed')) as pool:
            sa.build_practice_test('later-exam', foreground=True)
        check(pool.call_count == 1 and 'later-exam' not in sa._BUILDING_TESTS,
              'provider exception clears building task')
        check(get()['status'] == 'none', 'GET after provider exception does not wait')
        for mat in ss.list_materials(u['id']):
            ss.update_material(mat['id'], {'digested_hash': mat['text_hash']})
        pt = ss.add_point(u['id'], m['id'], 'Cells', 'Cells divide to grow.')
        def build_reply(*args, **kwargs):
            check(get()['status'] == 'waiting', 'only actual in-flight build waits')
            check(kwargs['background'] is False, 'tapped build foreground')
            return {'bullets': [{'point_id': pt['id'], 'text': 'Cells divide.'}],
                    'cards': [{'point_id': pt['id'], 'front': 'Why divide?', 'answer': card['answer']}],
                    'questions': [{'point_id': pt['id'], 'style': 'why', 'prompt': 'Why do cells divide?', 'answer': card['answer']}]}
        with mock.patch('services.model_pools.credentials', return_value=('model', 'fake')), \
                mock.patch('services.model_pools.call_pool_json', side_effect=build_reply):
            r = client.post('/api/study/tests/later-exam/build', json={'member_id': 'student'}, headers={'x-member-token': 'student'})
            check(r.status_code == 200 and len(r.json()['questions']) == 1 and r.json()['small_pool'] is True,
                  'foreground build-then-draw succeeds after deferral')
        check(not sa.test_build_running('later-exam'), 'running marker cleared')


def _study_request(client, method, path, body=None, actor='student'):
    response = client.request(method, '/api/study/' + path, json=body,
                              headers={'x-member-token': actor})
    check(response.status_code == 200, response.text)
    return response.json()


def scenario_pending_concurrency():
    u, m, card, test, other = seed()
    other_card = ss.add_card(other['id'], None, 'Choose blue?',
        dict(kind='choice', choices=['Red', 'Blue'], correct_index=1, correct='Blue'))
    ss.save_pending('student', 'card', 'old answer', card_id=card['id'])
    entered, release = threading.Event(), threading.Event()
    real_check = sa.study_check.check
    def grade(prompt, answer, given):
        if given == 'old answer':
            entered.set()
            check(release.wait(10), 'blocked grader released')
            return {'status': 'right'}
        return real_check(prompt, answer, given)
    with mock.patch.object(auth, 'enforcing', return_value=False), \
            mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member), \
            mock.patch.object(sa.study_check, 'check', side_effect=grade), \
            ThreadPoolExecutor(max_workers=3) as workers:
        client = TestClient(main.app)
        retry = workers.submit(_study_request, client, 'POST', 'pending/check', {'member_id': 'student'})
        try:
            check(entered.wait(5), 'pending grader entered')
            answer = workers.submit(_study_request, client, 'POST', f'cards/{other_card["id"]}/answer',
                                    {'member_id': 'sibling', 'given': 1}, 'sibling')
            duplicate = workers.submit(_study_request, client, 'POST', 'pending/check', {'member_id': 'student'})
            check(answer.result(timeout=3)['status'] == 'right', 'other member answers during slow retry')
            check(duplicate.result(timeout=3) == {'checked': [], 'still_pending': 1},
                  'same member duplicate returns immediately')
        finally:
            release.set()
        check(len(retry.result(timeout=5)['checked']) == 1, 'original retry finishes')
    check(not sa._CHECKING_MEMBERS, 'member marker cleared on completion')


def scenario_pending_replaced_during_check():
    for live_status in ('pending', 'right'):
        u, m, card, test, other = seed()
        original = ss.save_pending('student', 'card', 'old answer', card_id=card['id'])
        entered, release = threading.Event(), threading.Event()
        def grade(prompt, answer, given):
            if given == 'old answer':
                entered.set()
                check(release.wait(10), 'blocked grader released')
                return {'status': 'right'}
            return {'status': live_status}
        with mock.patch.object(auth, 'enforcing', return_value=False), \
                mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member), \
                mock.patch.object(sa.study_check, 'check', side_effect=grade), \
                mock.patch.object(sa, 'record_card', wraps=sa.record_card) as record, \
                ThreadPoolExecutor(max_workers=2) as workers:
            client = TestClient(main.app)
            retry = workers.submit(_study_request, client, 'POST', 'pending/check', {'member_id': 'student'})
            try:
                check(entered.wait(5), 'old answer in flight')
                live = workers.submit(_study_request, client, 'POST', f'cards/{card["id"]}/answer',
                                      {'member_id': 'student', 'given': 'new answer'})
                check(live.result(timeout=3)['status'] == live_status, 'live answer completes during retry')
                if live_status == 'pending':
                    replacement = ss.list_pending('student')[0]
                    check(replacement['id'] != original['id'] and replacement['given'] == 'new answer',
                          'new submission has a new identity')
            finally:
                release.set()
            check(retry.result(timeout=5)['checked'] == [], 'stale retry cannot apply progress')
            if live_status == 'pending':
                check(not ss.get_review('student', card['id']), 'old answer creates no review')
                with mock.patch.object(sa.study_check, 'check', return_value={'status': 'right'}):
                    _study_request(client, 'POST', 'pending/check', {'member_id': 'student'})
            check(sum(call.args[2]['status'] != 'pending' for call in record.call_args_list) == 1,
                  'exactly one definitive review update')
            check(ss.get_review('student', card['id'])['box'] == 2 and not ss.list_pending('student'),
                  'review advanced once and pending cleared')


def scenario_unfinished_questions_do_not_starve():
    u, m, card, test, other = seed()
    for i in range(5):
        ss.save_pending('student', 'question', 'abandoned', test_id=test['id'], question_id=f'q{i}')
    ss.save_pending('student', 'card', SECRET, card_id=card['id'])
    with mock.patch.object(auth, 'enforcing', return_value=False), \
            mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member):
        client = TestClient(main.app)
        for path in ('cards/today?member_id=student', f'units/{u["id"]}?member_id=student'):
            check(_study_request(client, 'GET', path)['pending_count'] == 1, 'only card counted before retry')
        check(_study_request(client, 'GET', 'tests/exam?member_id=student')['pending_count'] == 0,
              'abandoned questions excluded from test count')
        result = _study_request(client, 'POST', 'pending/check', {'member_id': 'student'})
        check(len(result['checked']) == 1 and result['checked'][0]['card_id'] == card['id']
              and result['still_pending'] == 0, 'card after five abandoned questions resolves')
        for path in ('cards/today?member_id=student', f'units/{u["id"]}?member_id=student',
                     'tests/exam?member_id=student'):
            check(_study_request(client, 'GET', path)['pending_count'] == 0, 'no retryable rows remain')
    check(len(ss.list_pending('student')) == 5, 'unattached submissions retained')


def scenario_pending_retakes():
    u, m, card, test, other = seed()
    body = {'member_id': 'student'}
    with mock.patch.object(auth, 'enforcing', return_value=False), \
            mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member):
        client = TestClient(main.app)
        attempts = []
        with mock.patch.object(sa.study_check, 'check', return_value={'status': 'pending'}):
            for given in ('first answer', 'second answer'):
                _study_request(client, 'POST', f'tests/{test["id"]}/answer', dict(body, question_id='q1', given=given))
                attempts.append(_study_request(client, 'POST', f'tests/{test["id"]}/finish',
                    dict(body, results=[dict(question_id='q1', status='pending')])))
        rows = ss.list_pending('student')
        check([(row['attempt_id'], row['given']) for row in rows]
              == [(attempts[0]['id'], 'first answer'), (attempts[1]['id'], 'second answer')],
              'retake preserves each finished attempt submission')
        # A definitive answer on another retake must not resolve either finished attempt.
        with mock.patch.object(sa.study_check, 'check', return_value={'status': 'pending'}):
            _study_request(client, 'POST', f'tests/{test["id"]}/answer',
                           dict(body, question_id='q1', given='unfinished third answer'))
        with mock.patch.object(sa.study_check, 'check', return_value={'status': 'right'}):
            _study_request(client, 'POST', f'tests/{test["id"]}/answer', dict(body, question_id='q1', given='third answer'))
        check(ss.list_pending('student') == rows, 'live answer leaves finished attempts untouched')
        def grade(prompt, answer, given):
            return {'status': 'right' if given == 'first answer' else 'wrong'}
        with mock.patch.object(sa.study_check, 'check', side_effect=grade) as grader:
            result = _study_request(client, 'POST', 'pending/check', body)
        check([call.args[2] for call in grader.call_args_list] == ['first answer', 'second answer'],
              'each attempt graded using its own answer')
        check([row['status'] for row in result['checked']] == ['right', 'wrong'] and result['still_pending'] == 0,
              'both attempts resolved separately')
        saved = {row['id']: row for row in ss.list_attempts('student', test['id'])}
        check(saved[attempts[0]['id']]['right'] == 1 and saved[attempts[0]['id']]['pending'] == [], 'a1 right')
        check(saved[attempts[1]['id']]['missed'] == ['q1'] and saved[attempts[1]['id']]['pending'] == [], 'a2 wrong')
        latest = _study_request(client, 'GET', 'tests/exam?member_id=student')
        check(latest['pending_count'] == 0 and 'not checked yet' not in latest['last_attempt']
              and latest['last_attempt'].startswith('0 of 1'), 'latest attempt has no pending question')


def scenario_check_marker_cleared_on_error():
    u, m, card, test, other = seed()
    ss.save_pending('student', 'card', SECRET, card_id=card['id'])
    with mock.patch.object(sa.study_check, 'check', side_effect=RuntimeError('grader failed')):
        try:
            sa.check_pending('student')
        except RuntimeError:
            pass
        else:
            raise AssertionError('grader failure must propagate')
    check(not sa._CHECKING_MEMBERS, 'member marker cleared on exception')
    check(len(sa.check_pending('student')['checked']) == 1, 'later retry can proceed')


def scenario_pending_bound_and_wrong():
    u, m, card, test, other = seed()
    for i in range(6):
        c = ss.add_card(u['id'], m['id'], f'Card {i}', dict(kind='term', correct='cell'))
        ss.save_pending('student', 'card', 'cell', card_id=c['id'])
    attempt = ss.add_attempt('student', test['id'], right=0, total=1, missed=[], pending=['q1'])
    ss.save_pending('student', 'question', 'incorrect', test_id=test['id'], question_id='q1')
    ss.attach_pending(attempt)
    # Another member's row is never retried or included in this member's count.
    ss.save_pending('sibling', 'card', 'secret', card_id='foreign')
    result = sa.check_pending('student')
    check(len(result['checked']) == 5 and result['still_pending'] == 2, 'oldest five per request')
    result = sa.check_pending('student')
    check([r['status'] for r in result['checked']] == ['right', 'wrong'] and result['still_pending'] == 0, 'remaining rows resolved')
    check(ss.last_attempt('student', test['id'])['missed'] == ['q1']
          and ss.last_attempt('student', test['id'])['pending'] == [], 'wrong pending moves to missed')
    before = snapshots()
    check(sa.check_pending('student') == {'checked': [], 'still_pending': 0} and before == snapshots(), 'repeat check writes nothing')
    check(len(ss.list_pending('sibling')) == 1, 'other member remains pending')


def scenario_rebuild_route():
    from services import model_pools
    u, m, card, test, other = seed()
    ss.update_material(m['id'], {'digested_hash': m['text_hash']})
    with mock.patch.object(auth, 'enforcing', return_value=False), \
            mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member), \
            mock.patch.object(model_pools, 'credentials', return_value=('test-model', 'test-key')), \
            mock.patch.object(model_pools, 'call_pool_json', return_value={}) as pool:
        client = TestClient(main.app)
        before = snapshots()
        r = client.post(f'/api/study/units/{other["id"]}/rebuild',
                        json={'member_id': 'student'}, headers={'x-member-token': 'student'})
        check(r.status_code == 404 and snapshots() == before and not pool.called,
              'foreign rebuild refused before any write or model call')
        r = client.post(f'/api/study/units/{u["id"]}/rebuild',
                        json={'member_id': 'student'}, headers={'x-member-token': 'student'})
        check(r.status_code == 200 and r.json()['status'] == 'updated'
              and r.json()['rebuilding'] is True, 'first empty outline keeps rebuild pending')
        check(pool.call_count == 1 and pool.call_args.kwargs['background'] is False,
              'rebuild model call runs foreground')
        r = client.post(f'/api/study/units/{u["id"]}/rebuild',
                        json={'member_id': 'student'}, headers={'x-member-token': 'student'})
        check(r.status_code == 200 and r.json()['status'] == 'updated'
              and r.json()['rebuilding'] is False and pool.call_count == 2,
              'second empty outline completes real foreground rebuild')
        check(storage.get_app_state('study_calls') is None, 'route does not increment daily calls')


def scenario_draw_routes_and_coverage():
    u, m, card, old_test, other = seed()
    later = ss.list_materials(u['id'])[1]
    # Add points, topic section, tagged cards, and pool questions (small pool < 10).
    p1 = ss.add_point(u['id'], m['id'], 'Cell parts', 'Nucleus stores DNA.')
    p2 = ss.add_point(u['id'], m['id'], 'Cell parts', 'Membrane controls entry.')
    p3 = ss.add_point(u['id'], m['id'], 'Energy', 'Mitochondria make ATP.')
    p_gap = ss.add_point(u['id'], later['id'], 'Future topic', 'Future fact.')
    ss.update_point(p_gap['id'], {'tries': 2})
    ss.add_section(u['id'], 'Cell parts', ['Nucleus stores DNA.', 'Membrane controls entry.'],
                   [m['id']], topic='Cell parts', bullet_points=[[p1['id']], [p2['id']]])
    ss.add_section(u['id'], 'Energy', ['Mitochondria make ATP.'],
                   [m['id']], topic='Energy', bullet_points=[[p3['id']]])
    c1 = ss.add_card(u['id'], m['id'], 'What stores DNA?', {'kind': 'term', 'correct': SECRET}, point_id=p1['id'])
    c2 = ss.add_card(u['id'], m['id'], 'What controls entry?', {'kind': 'term', 'correct': SECRET}, point_id=p2['id'])
    c3 = ss.add_card(u['id'], m['id'], 'What makes ATP?', {'kind': 'term', 'correct': SECRET}, point_id=p3['id'])
    for c in (c1, c2, c3):
        ss.put_review('student', c['id'], box=5, due_on=(dt.date.today() + dt.timedelta(days=10)), last_status='right')
    q1 = ss.add_question(u['id'], p1['id'], m['id'], 'recall', 'Where is DNA stored?', {'kind': 'term', 'correct': SECRET})
    q2 = ss.add_question(u['id'], p2['id'], m['id'], 'why', 'What controls entry?', {'kind': 'term', 'correct': SECRET})
    q3 = ss.add_question(u['id'], p3['id'], m['id'], 'why', 'Explain ATP production.',
                         {'kind': 'short', 'correct': 'Mitochondria produce ATP.'})
    # Verify auth tier rule for the new /draw route.
    check(auth.resolve('POST', '/api/study/tests/{task_id}/draw') == auth.SIGNED_IN, 'draw route is SIGNED_IN')
    check(auth.resolve_facet('POST', '/api/study/tests/{task_id}/draw') == 'lists.kid_tasks', 'draw route facet')
    with mock.patch.object(auth, 'enforcing', return_value=False), \
            mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member):
        client = TestClient(main.app)
        def req(method, path, body=None, actor='student', code=200):
            r = client.request(method, '/api/study/' + path, json=body, headers={'x-member-token': actor})
            check(r.status_code == code, f'{method} {path} ({actor}): {r.status_code} {r.text}')
            return r.json()
        # 1. Old non-draw test is still readable and answerable, and writes no seen rows.
        before = snapshots()
        old_get = req('GET', 'tests/exam?member_id=student')
        check(old_get['test_id'] == old_test['id'] and 'covers' not in old_get and 'pool_size' not in old_get,
              'old non-draw GET keeps legacy shape')
        check(before == snapshots(), 'old test GET is read-only')
        old_ans = req('POST', f'tests/{old_test["id"]}/answer',
                      {'member_id': 'student', 'question_id': 'q1', 'given': SECRET})
        check(old_ans['status'] == 'right', 'old test answerable')
        req('POST', f'tests/{old_test["id"]}/finish',
            {'member_id': 'student', 'results': [{'question_id': 'q1', 'status': 'right'}]})
        check(ss.list_question_seen('student') == [], 'old test finish writes no seen rows')
        # 2. Units GET includes coverage and section topic, read-only, no leaked answers.
        before = snapshots()
        detail = req('GET', f'units/{u["id"]}?member_id=student')
        check(before == snapshots(), 'unit GET with coverage is read-only')
        check(SECRET not in json.dumps(detail), 'unit GET with coverage leaks no answers')
        check(detail['coverage'] == sa.coverage(u['id']), 'unit GET coverage matches service')
        check(all('topic' in s for s in detail['sections']), 'every section exposes topic')
        check(any(s['topic'] == 'Cell parts' for s in detail['sections']), 'topic section carries topic name')
        # 3. Auth tiers on /draw: child own ok, parent for child ok, sibling & helper refused.
        for denied in ('sibling', 'helper'):
            req('POST', 'tests/exam/draw', {'member_id': 'student'}, actor=denied, code=403)
        draw_res = req('POST', 'tests/exam/draw', {'member_id': 'student'}, actor='parent')
        check(SECRET not in json.dumps(draw_res), 'draw response leaks no answers')
        check(draw_res['pool_size'] == 3 and draw_res['small_pool'] is True, 'small pool fields on draw')
        check(draw_res['covers']['gaps'] == 0
              and {t['name'] for t in draw_res['covers']['topics']} == {'Cell parts', 'Energy'}
              and all(t['missing'] == [] and t['coming_up'] is False for t in draw_res['covers']['topics']),
              'draw covers line')
        check(len(draw_res['questions']) == 3, 'all 3 pool questions drawn')
        # 4. GET after draw returns same shape with covers, pool_size, small_pool, read-only.
        before = snapshots()
        get_res = req('GET', 'tests/exam?member_id=student')
        check(before == snapshots(), 'GET after draw is read-only')
        check(get_res == draw_res, 'GET after draw matches POST /draw shape')
        # 5. /build alias returns the draw shape too.
        alias_res = req('POST', 'tests/exam/build', {'member_id': 'student'}, actor='student')
        check(alias_res['test_id'] != draw_res['test_id']
              and alias_res['covers'] == draw_res['covers']
              and alias_res['pool_size'] == 3 and alias_res['small_pool'] is True,
              '/build alias draws and returns draw shape')
        # 6. Answer + finish + pending -> resolved on a draw writes and updates seen rows.
        saved_draw = ss.get_test(alias_res['test_id'])
        by_pool = {q['pool_id']: q['id'] for q in saved_draw['questions']}
        r1 = req('POST', f'tests/{saved_draw["id"]}/answer',
                 {'member_id': 'student', 'question_id': by_pool[q1['id']], 'given': SECRET})
        r2 = req('POST', f'tests/{saved_draw["id"]}/answer',
                 {'member_id': 'student', 'question_id': by_pool[q2['id']], 'given': 'wrong'})
        with mock.patch.object(sa.study_check, 'check', return_value={'status': 'pending'}):
            r3 = req('POST', f'tests/{saved_draw["id"]}/answer',
                     {'member_id': 'student', 'question_id': by_pool[q3['id']], 'given': 'ATP is energy'})
        check(r1['status'] == 'right' and r2['status'] == 'wrong' and r3['status'] == 'pending', 'draw answers checked')
        req('POST', f'tests/{saved_draw["id"]}/finish', {'member_id': 'student', 'results': [
            {'question_id': by_pool[q1['id']], 'status': 'right'},
            {'question_id': by_pool[q2['id']], 'status': 'wrong'},
            {'question_id': by_pool[q3['id']], 'status': 'pending'},
        ]})
        seen = {row['question_id']: row['right'] for row in ss.list_question_seen('student')}
        check(seen == {q1['id']: True, q2['id']: False, q3['id']: None}, 'seen rows written on finish')
        check(ss.get_review('student', c2['id'])['box'] == 1, 'missed draw question resets its point card')
        check(ss.get_review('student', c1['id'])['box'] == 5, 'other point card on same material stays at box 5')
        with mock.patch.object(sa.study_check, 'check', return_value={'status': 'right'}):
            resolved = req('POST', 'pending/check', {'member_id': 'student'})
        check(len(resolved['checked']) == 1 and resolved['checked'][0]['status'] == 'right', 'pending draw Q resolved')
        seen_after = {row['question_id']: row['right'] for row in ss.list_question_seen('student')}
        check(seen_after[q3['id']] is True, 'pending resolution updates seen row to True')
        # 7. Only units with pending or buildable work are updated on an empty draw.
        empty_unit = ss.create_unit('student', 'science', 'Empty')
        storage.add_kid_task(dict(id='empty-exam', member_id='student', title='Empty exam', kind='test',
                                  status='open', due_date=(dt.date.today() + dt.timedelta(days=1)).isoformat(),
                                  course_key='science'))
        sa.set_test_units('empty-exam', [empty_unit['id']])
        empty_material = ss.add_scan_material(empty_unit['id'], 'student', 'Reading', 'Cells grow.')
        with mock.patch.object(sa, 'update_unit', return_value={'status': 'waiting', 'retry_at': '2026-12-03T00:00:00'}) as upd:
            res = req('POST', 'tests/empty-exam/draw', {'member_id': 'student'})
            check(upd.call_count == 1 and upd.call_args.kwargs.get('foreground') is True, 'one foreground update_unit')
            check(res == {'status': 'waiting', 'retry_at': '2026-12-03T00:00:00',
                          'message': 'The AI provider is busy.'}, 'provider wait and retry propagated when still empty')
        ss.update_material(empty_material['id'], {'digested_hash': empty_material['text_hash']})
        with mock.patch.object(sa, 'update_unit', side_effect=AssertionError('No work to build')) as upd:
            res = req('POST', 'tests/empty-exam/draw', {'member_id': 'student'})
            check(upd.call_count == 0 and res == {'status': 'none', 'retry_at': None}, 'none when nothing new')
        # 8. Pool >= 10 clears small_pool.
        for i in range(8):
            pt = ss.add_point(u['id'], m['id'], 'Energy', f'Extra fact {i}.')
            ss.add_question(u['id'], pt['id'], m['id'], 'recall', f'Extra Q {i}?', {'kind': 'term', 'correct': SECRET})
        big = req('POST', 'tests/exam/draw', {'member_id': 'student'})
        check(big['pool_size'] == 11 and big['small_pool'] is False, 'pool >= 10 sets small_pool False')


def scenario_draw_pending_wrong_resets_point_cards():
    u, m, card, old_test, other = seed()
    m2 = ss.add_scan_material(u['id'], 'student', 'Lab sheet', 'Chloroplasts absorb sunlight.')
    ss.update_unit(u['id'], {'hand_line': m2['position']})
    p1 = ss.add_point(u['id'], m['id'], 'Cell parts', 'Nucleus stores DNA.')
    p2 = ss.add_point(u['id'], m['id'], 'Cell parts', 'Membrane controls entry.')
    p3 = ss.add_point(u['id'], m2['id'], 'Energy', 'Chloroplasts absorb sunlight.')
    c1 = ss.add_card(u['id'], m['id'], 'What stores DNA?', {'kind': 'term', 'correct': SECRET}, point_id=p1['id'])
    c1_hidden = ss.add_card(u['id'], m['id'], 'Hidden DNA card?', {'kind': 'term', 'correct': SECRET}, point_id=p1['id'])
    ss.set_card_hidden(c1_hidden['id'], True)
    c2 = ss.add_card(u['id'], m['id'], 'What controls entry?', {'kind': 'term', 'correct': SECRET}, point_id=p2['id'])
    c_fallback = ss.add_card(u['id'], m2['id'], 'What absorbs sunlight?', {'kind': 'term', 'correct': SECRET})
    future = dt.date.today() + dt.timedelta(days=10)
    for c in (card, c1, c1_hidden, c2, c_fallback):
        ss.put_review('student', c['id'], box=5, due_on=future, last_status='right')
    q1 = ss.add_question(u['id'], p1['id'], m['id'], 'why', 'Explain where DNA is stored.',
                         {'kind': 'short', 'correct': 'Nucleus stores DNA.'})
    q2 = ss.add_question(u['id'], p2['id'], m['id'], 'recall', 'What controls entry?', {'kind': 'term', 'correct': SECRET})
    q3 = ss.add_question(u['id'], p3['id'], m2['id'], 'why', 'Explain chloroplasts.',
                         {'kind': 'short', 'correct': 'Chloroplasts absorb sunlight.'})
    with mock.patch.object(auth, 'enforcing', return_value=False), \
            mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member):
        client = TestClient(main.app)
        def req(method, path, body=None):
            r = client.request(method, '/api/study/' + path, json=body, headers={'x-member-token': 'student'})
            check(r.status_code == 200, f'{method} {path}: {r.status_code} {r.text}')
            return r.json()
        # 1. Legacy non-draw test pending question resolved wrong leaves cards unchanged.
        with mock.patch.object(sa.study_check, 'check', return_value={'status': 'pending'}):
            req('POST', f'tests/{old_test["id"]}/answer', {'member_id': 'student', 'question_id': 'q1', 'given': 'guess'})
        req('POST', f'tests/{old_test["id"]}/finish',
            {'member_id': 'student', 'results': [{'question_id': 'q1', 'status': 'pending'}]})
        with mock.patch.object(sa.study_check, 'check', return_value={'status': 'wrong'}):
            res_old = req('POST', 'pending/check', {'member_id': 'student'})
        check([r['status'] for r in res_old['checked']] == ['wrong'], 'legacy pending resolved wrong')
        check(ss.get_review('student', card['id'])['box'] == 5 and ss.get_review('student', c1['id'])['box'] == 5,
              'non-draw pending wrong does not reset cards')
        # 2. Drawn test pending questions resolved wrong reset point card (and material fallback),
        #    leaving other points and hidden cards untouched.
        draw_res = req('POST', 'tests/exam/draw', {'member_id': 'student'})
        saved_draw = ss.get_test(draw_res['test_id'])
        by_pool = {q['pool_id']: q['id'] for q in saved_draw['questions']}
        with mock.patch.object(sa.study_check, 'check', return_value={'status': 'pending'}):
            req('POST', f'tests/{saved_draw["id"]}/answer',
                {'member_id': 'student', 'question_id': by_pool[q1['id']], 'given': 'wrong dna answer'})
            req('POST', f'tests/{saved_draw["id"]}/answer',
                {'member_id': 'student', 'question_id': by_pool[q3['id']], 'given': 'wrong energy answer'})
        req('POST', f'tests/{saved_draw["id"]}/finish', {'member_id': 'student', 'results': [
            {'question_id': by_pool[q1['id']], 'status': 'pending'},
            {'question_id': by_pool[q2['id']], 'status': 'right'},
            {'question_id': by_pool[q3['id']], 'status': 'pending'},
        ]})
        for c in (c1, c1_hidden, c2, c_fallback):
            check(ss.get_review('student', c['id'])['box'] == 5, 'pending finish leaves cards in box 5')
        with mock.patch.object(sa.study_check, 'check', return_value={'status': 'wrong'}):
            resolved = req('POST', 'pending/check', {'member_id': 'student'})
        check([r['status'] for r in resolved['checked']] == ['wrong', 'wrong'] and resolved['still_pending'] == 0,
              'pending draw questions resolved wrong')
        check(ss.get_review('student', c1['id'])['box'] == 1, 'resolved-wrong point visible card reset to box 1')
        check(ss.get_review('student', c1_hidden['id'])['box'] == 5, 'hidden card on same point stays in box 5')
        check(ss.get_review('student', c2['id'])['box'] == 5, 'visible card on other point stays in box 5')
        check(ss.get_review('student', card['id'])['box'] == 5, 'untagged card on point-matched material stays in box 5')
        check(ss.get_review('student', c_fallback['id'])['box'] == 1, 'material fallback resets untagged card to box 1')


def scenario_empty_pool_builds_until_draw_or_bound():
    u, m, *_ = seed()
    sa.set_test_units('exam', [u['id']])
    updates = []

    def build(uid, *, foreground):
        check(uid == u['id'] and foreground, 'build linked unit in foreground')
        updates.append(uid)
        if len(updates) == 2:
            p = ss.add_point(uid, m['id'], 'Cells', 'Cells have membranes.')
            ss.add_question(uid, p['id'], m['id'], 'recall', 'What surrounds cells?',
                            {'kind': 'term', 'correct': 'membrane'})
        return {'status': 'updated'}

    with mock.patch.object(auth, 'enforcing', return_value=False), \
            mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member):
        client = TestClient(main.app)
        def draw():
            r = client.post('/api/study/tests/exam/draw', json={'member_id': 'student'},
                            headers={'x-member-token': 'student'})
            check(r.status_code == 200, 'draw request succeeds')
            return r.json()
        with mock.patch.object(sa, 'update_unit', side_effect=build):
            result = draw()
        check(len(updates) == 2 and result.get('test_id') and len(result['questions']) == 1,
              'one tap builds twice and draws the newly filled pool')
        check(not sa.test_build_running('exam'), 'successful build releases guard')


def scenario_empty_pool_bound_and_inflight_messages():
    u, m, *_ = seed()
    sa.set_test_units('exam', [u['id']])
    with mock.patch.object(auth, 'enforcing', return_value=False), \
            mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member):
        client = TestClient(main.app)
        def draw():
            r = client.post('/api/study/tests/exam/draw', json={'member_id': 'student'},
                            headers={'x-member-token': 'student'})
            check(r.status_code == 200, 'empty draw request succeeds')
            return r.json()
        with mock.patch.object(sa, 'update_unit', return_value={'status': 'updated'}) as upd:
            result = draw()
        check(upd.call_count == 4 and result == dict(status='waiting', retry_at=None,
              message='Building the question pool from the unit. Try again in a minute.'),
              'four-call bound returns honest pool-building message')
        check(not sa.test_build_running('exam'), 'bounded build releases guard')
        with sa._BUILD_LOCK:
            sa._BUILDING_TESTS.add('exam')
        try:
            with mock.patch.object(sa, 'update_unit', side_effect=AssertionError('Concurrent build')):
                check(draw() == dict(status='waiting', retry_at=None,
                      message='A practice test is already being made.'), 'inflight draw has honest message')
        finally:
            with sa._BUILD_LOCK:
                sa._BUILDING_TESTS.discard('exam')


def scenario_draw_service_outcomes_and_guard_cleanup():
    u, m, *_ = seed()
    sa.set_test_units('exam', [u['id']])
    for outcome, expected in [
            ({'status': 'no key', 'extra': 1}, {'status': 'no key', 'retry_at': None}),
            ({'status': 'waiting', 'retry_at': 'later', 'message': 'Provider is busy.'},
             {'status': 'waiting', 'retry_at': 'later', 'message': 'Provider is busy.'})]:
        with mock.patch.object(sa, 'update_unit', return_value=outcome) as upd:
            check(sa.draw_or_build('exam', 'student') == expected, 'service preserves stop outcome')
        check(upd.call_count == 1 and not sa.test_build_running('exam'), 'stop releases guard promptly')
    with mock.patch.object(sa, 'update_unit', side_effect=RuntimeError('failed build')):
        try:
            sa.draw_or_build('exam', 'student')
        except RuntimeError:
            pass
        else:
            check(False, 'build exception propagates')
    check(not sa.test_build_running('exam'), 'exception releases guard')
    other = ss.create_unit('student', 'science', 'Second')
    ss.add_scan_material(other['id'], 'student', 'Second reading', 'Cells divide.')
    sa.set_test_units('exam', [u['id'], other['id']])
    with mock.patch.object(sa, 'update_unit', return_value={'status': 'updated'}) as upd:
        result = sa.draw_or_build('exam', 'student', max_calls=3)
    check(result['status'] == 'waiting' and [c.args[0] for c in upd.call_args_list] ==
          [u['id'], other['id'], u['id']], 'custom bound is total across units, visited in rounds')
    with mock.patch.object(sa, 'update_unit', side_effect=AssertionError('Foreign task build')):
        check(sa.draw_or_build('exam', 'sibling') == {'status': 'none', 'retry_at': None},
              'foreign task never builds')
    with mock.patch.object(sa, 'draw_practice_test', return_value={'status': 'waiting', 'message': 'Existing wait'}) as draw, \
            mock.patch.object(sa, 'update_unit', side_effect=AssertionError('Should not build')):
        check(sa.draw_or_build('exam', 'student') == {'status': 'waiting', 'message': 'Existing wait'},
              'non-none draw passes through unchanged')


def scenario_draw_provider_failure_message():
    from services import model_pools
    seed()
    with mock.patch.object(model_pools, 'credentials', return_value=('test-model', 'test-provider-key')), \
            mock.patch.object(model_pools, 'call_pool_json', side_effect=RuntimeError('wire failure')) as pool, \
            mock.patch.object(auth, 'enforcing', return_value=False), \
            mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member):
        response = TestClient(main.app).post('/api/study/tests/exam/draw',
            json={'member_id': 'student'}, headers={'x-member-token': 'student'})
    check(response.status_code == 200 and pool.call_count == 1, 'real foreground update handles provider error')
    check(response.json() == dict(status='waiting', retry_at=None,
          message='Building the question pool from the unit. Try again in a minute.'),
          'provider error does not claim an allowance wait')
    check(not sa.test_build_running('exam'), 'provider failure releases draw guard')


def scenario_draw_busy_unit_message():
    u, *_ = seed()
    with sa._UNIT_LOCK:
        sa._UPDATING_UNITS.add(u['id'])
    try:
        result = sa.draw_or_build('exam', 'student')
        check(result == dict(status='waiting', retry_at=None,
              message='Building the question pool from the unit. Try again in a minute.'),
              'real busy-unit update does not claim an allowance wait')
        check(u['id'] in sa._UPDATING_UNITS, 'busy update preserves the other updater guard')
    finally:
        with sa._UNIT_LOCK:
            sa._UPDATING_UNITS.discard(u['id'])
    check(not sa.test_build_running('exam'), 'busy unit releases draw guard')


def scenario_draw_provider_retry_message():
    from services import model_pools
    seed()
    retry = (dt.datetime.now().astimezone() + dt.timedelta(minutes=5)).isoformat()
    with mock.patch.object(model_pools, 'credentials', return_value=('test-model', 'test-provider-key')), \
            mock.patch.object(model_pools, 'call_pool_json', return_value={'deferred': True, 'retry_at': retry}):
        result = sa.draw_or_build('exam', 'student')
    check(result == dict(status='waiting', retry_at=retry, message='The AI provider is busy.'),
          'real provider retry gets a busy message and keeps retry time')


def scenario_draw_requires_eligible_taught_material():
    for reason in ('untaught', 'hidden', 'unreadable', 'empty'):
        u, m, *_ = seed()
        # This unit's other material is past the taught line. Neither unit may build.
        if reason == 'untaught':
            ss.update_material(m['id'], {'meta': {}})
            ss.update_unit(u['id'], {'hand_line': 0})
        else:
            ss.update_unit(u['id'], {'hand_line': 1})
            if reason == 'unreadable':
                ss.upsert_canvas_material(u['id'], 'student', m['canvas_item_id'], type='Page',
                    title=m['title'], position=m['position'], text=m['text'],
                    canvas_updated=None, readable=False)
            else:
                ss.update_material(m['id'], {'hidden': True} if reason == 'hidden' else {'text': ''})
        other = ss.create_unit('student', 'science', 'Untaught')
        ss.upsert_canvas_material(other['id'], 'student', '3', type='Page', title='Future',
            position=1, text='Future cells.', canvas_updated=None, readable=True,
            meta={'drip': True, 'unlock_at': '2099-01-01T00:00:00Z'})
        sa.set_test_units('exam', [u['id'], other['id']])
        p = ss.add_point(u['id'], m['id'], 'Cells', 'Cells have membranes.')
        ss.add_question(u['id'], p['id'], m['id'], 'recall', 'What surrounds cells?',
                        {'kind': 'term', 'correct': SECRET})
        with mock.patch.object(sa, 'update_unit', side_effect=AssertionError('No drawable material')) as upd:
            result = sa.draw_or_build('exam', 'student')
        check(result == dict(status='none', retry_at=None) and upd.call_count == 0,
              reason + ' material neither draws nor starts any linked-unit build')


def scenario_draw_time_budget():
    for multi_unit in (False, True):
        u, *_ = seed()
        if multi_unit:
            other = ss.create_unit('student', 'science', 'Second')
            ss.add_scan_material(other['id'], 'student', 'Reading', 'Cells divide.')
            sa.set_test_units('exam', [u['id'], other['id']])
        clock = mock.Mock(return_value=100.0)
        def build(uid, *, foreground):
            clock.return_value = 145.0
            return {'status': 'updated'}
        with mock.patch.object(sa, 'update_unit', side_effect=build) as upd:
            result = sa.draw_or_build('exam', 'student', monotonic=clock)
        check(upd.call_count == 1 and result == dict(status='waiting', retry_at=None,
              message='Building the question pool from the unit. Try again in a minute.'),
              '45-second budget prevents another call within or across linked units')
        check(not sa.test_build_running('exam'), 'time budget releases draw guard')
    # Start the clock at the tap, including the initial draw and lookups.
    seed()
    clock = mock.Mock(side_effect=[100.0, 146.0])
    with mock.patch.object(sa, 'update_unit', side_effect=AssertionError('Budget already spent')) as upd:
        result = sa.draw_or_build('exam', 'student', budget_s=45, monotonic=clock)
    check(upd.call_count == 0 and result['status'] == 'waiting', 'initial work counts against tap budget')


def scenario_test_eve_routes():
    u, m, points, questions = pool_fixture(6)
    with mock.patch.object(auth, 'enforcing', return_value=True), \
            mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member), \
            mock.patch('services.agent_tools_v2._post_chat_message', return_value={'id': 'sent'}), \
            mock.patch('services.model_pools.call_pool_json', side_effect=AssertionError('No AI')):
        client = TestClient(main.app)
        for actor in ('parent', 'student'):
            headers = {'x-member-token': actor}
            read = client.get('/api/study/test-eve?member_id=student', headers=headers)
            check(read.status_code == 200 and read.json()['rows'][0]['task_id'] == 'exam', 'test-eve authorized read')
            made = client.post('/api/study/tests/exam/short-review', json={'member_id': 'student'}, headers=headers)
            check(made.status_code == 200 and made.json()['kind'] == 'review', 'short-review real request')
            check(SECRET not in made.text, 'review never leaks answers')
            check(made.json()['sent_by'] == ('parent' if actor == 'parent' else None), 'caller supplies sender identity')
        review_id = made.json()['test_id']
        newer = ss.save_draw('exam', 'student', [u['id']], [dict(questions[0], id='q-new')])
        sa.short_review('exam', 'student')
        # The old unstarted review was replaced, so open the surviving id.
        review_id = sa.short_review_rows('student')[0]['test_id']
        exact = client.get('/api/study/tests/exam?member_id=student&test_id=' + review_id,
                           headers={'x-member-token': 'student'})
        check(exact.status_code == 200 and exact.json()['test_id'] == review_id, 'saved review opens after newer draw')
        latest = client.get('/api/study/tests/exam?member_id=student', headers={'x-member-token': 'student'})
        check(latest.json()['test_id'] == newer['id'], 'ordinary test page still opens latest draw')
        check(ss.get_test(review_id).get('opened_at'), 'saved review GET marks first open')
        ss.save_draw('foreign-task', 'sibling', [u['id']], [], today=dt.date.today())
        foreign = ss.list_tests('foreign-task')[0]
        refused = client.get('/api/study/tests/exam?member_id=student&test_id=' + foreign['id'],
                             headers={'x-member-token': 'student'})
        check('test_id' not in refused.json(), 'saved id from another task cannot disclose a test')
        with mock.patch.object(storage, 'get_cached_schedule', return_value={'events': [], 'assignments': {}}):
            day = client.get('/api/members/student/day', headers={'x-member-token': 'student'})
        check(day.status_code == 200 and day.json()['study_reviews'][0]['task_id'] == 'exam', 'My Day exposes review source')
        for path, method, body in [('/api/study/test-eve?member_id=student', 'get', None),
                                   ('/api/study/tests/exam/short-review', 'post', {'member_id': 'student'})]:
            r = client.request(method, path, json=body, headers={'x-member-token': 'helper'})
            check(r.status_code == 403, 'helper refused')
        r = client.get('/api/study/test-eve?member_id=sibling', headers={'x-member-token': 'student'})
        check(r.status_code == 403, 'kid own rows only')
        r = client.get('/api/study/test-eve', headers={'x-member-token': 'student'})
        check({r['member_id'] for r in r.json()['rows']} == {'student'}, 'unfiltered kid read is own only')
        r = client.post('/api/study/tests/exam/short-review', json={'member_id': 'sibling'}, headers={'x-member-token': 'student'})
        check(r.status_code == 403, 'kid cannot send to sibling')
        for fields in ({'status': 'done'}, {'status': 'open', 'due_date': (dt.date.today()-dt.timedelta(days=1)).isoformat()}):
            storage.update_kid_task('exam', fields)
            before = snapshots()
            r = client.post('/api/study/tests/exam/short-review', json={'member_id': 'student'}, headers={'x-member-token': 'parent'})
            check(r.status_code == 400 and r.json()['detail'] == 'This test is done or its date has passed.', 'stale short review route 400')
            check(before == snapshots(), 'stale send does not create or delete reviews')
        storage.members_table.update({'scope': {'sees_people': {'kind': 'chosen', 'ids': ['sibling']}}}, storage.Query().id == 'parent')
        r = client.post('/api/study/tests/exam/short-review', json={'member_id': 'student'}, headers={'x-member-token': 'parent'})
        check(r.status_code == 403, 'parent subject scope enforced')
        r = client.get('/api/study/test-eve', headers={'x-member-token': 'parent'})
        check(r.json()['rows'] == [], 'parent scope filters read')
    check(auth.resolve('GET', '/api/study/test-eve') == auth.SIGNED_IN, 'test-eve tier rule')
    check(auth.resolve('POST', '/api/study/tests/{task_id}/short-review') == auth.SIGNED_IN, 'review tier rule')


if __name__ == '__main__':
    scenario_test_eve_routes()
    scenario_draw_provider_failure_message()
    scenario_draw_busy_unit_message()
    scenario_draw_provider_retry_message()
    scenario_draw_requires_eligible_taught_material()
    scenario_draw_time_budget()
    scenario_empty_pool_builds_until_draw_or_bound()
    scenario_empty_pool_bound_and_inflight_messages()
    scenario_draw_service_outcomes_and_guard_cleanup()
    scenario_draw_pending_wrong_resets_point_cards()
    scenario_draw_routes_and_coverage()
    scenario_rebuild_route()
    scenario_pending_concurrency()
    scenario_pending_replaced_during_check()
    scenario_unfinished_questions_do_not_starve()
    scenario_pending_retakes()
    scenario_check_marker_cleared_on_error()
    scenario_pending_recovery()
    scenario_pending_bound_and_wrong()
    scenario_linked_later_test_and_running()
    scenario_summary_cost_and_parity()
    scenario_materials_roles_and_trim()
    scenario_worksheet_threadpool()
    scenario_study_indexes()
    scenario_routes()
    scenario_routes('parent')
    scenario_foreign_ids_and_choices()
    print('PASS study route contract')
