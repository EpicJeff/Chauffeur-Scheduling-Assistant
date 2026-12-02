"""Study HTTP contract: isolated storage, no providers, real request dispatch."""
import datetime as dt
import json
import logging
from contextlib import ExitStack
from unittest import mock

from harness import check
from fastapi.testclient import TestClient
from services import storage, auth, study_store as ss, study_aids as sa, study_scan
import main

logging.getLogger('httpx').setLevel(logging.WARNING)

TABLES = ('units', 'materials', 'sections', 'cards', 'reviews', 'tests', 'attempts', 'test_units')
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


def snapshots():
    return {n: json.dumps(getattr(storage, 'study_' + n + '_table').all(), sort_keys=True) for n in TABLES}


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
            ('GET', f'units/{u["id"]}?member_id=student', None),
            ('GET', 'cards/today?member_id=student', None),
            ('GET', 'tests/exam?member_id=student', None),
            ('GET', 'worksheet/default-unit?member_id=student&class_key=science', None),
            ('POST', 'units', {'member_id': 'student', 'class_key': 'science', 'name': 'Denied'}),
            ('POST', f'units/{u["id"]}/line', {'member_id': 'student', 'position': 2}),
            ('POST', f'units/{u["id"]}/update', {'member_id': 'student'}),
            ('POST', f'cards/{card["id"]}/answer', {'member_id': 'student', 'given': SECRET}),
            ('POST', f'cards/{card["id"]}/hide', {'member_id': 'student', 'hidden': True}),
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
        for path, function in [(f'units/{u["id"]}/update', 'update_unit'), ('tests/exam/build', 'build_practice_test')]:
            with mock.patch.object(sa, function, return_value={'status': 'waiting'}) as call:
                check(req('POST', path, b) == {'status': 'waiting'}, 'foreground service result')
                check(call.call_args.kwargs == {'foreground': True}, 'foreground')
        with mock.patch.object(sa, 'build_practice_test', return_value=test):
            check(SECRET not in json.dumps(req('POST', 'tests/exam/build', b)), 'build response never leaks answers')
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
        check(req('GET', 'tests/exam?member_id=student') == {'status': 'waiting'}, 'waiting status')
        check(before == snapshots(), 'waiting read does not build or persist links')
        ss.update_unit(u['id'], {'status_line': ''})
        check(req('GET', 'tests/exam?member_id=student') == {'status': 'none'}, 'none status')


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
        rows = {c['id']: c for c in r.json()}
        check(rows[choice['id']]['choices'] == ['Red', 'Blue'] and rows[choice['id']]['answer_kind'] == 'choice', 'choices projected')
        check('choices' not in rows[number['id']], 'non-choice has no choices')
        check(SECRET not in r.text, 'why stays private')
        before = snapshots()
        r = client.get('/api/study/units?member_id=student&actor_id=student')
        check(r.status_code == 200 and before == snapshots(), 'query claim allowed without a token')


if __name__ == '__main__':
    scenario_routes()
    scenario_routes('parent')
    scenario_foreign_ids_and_choices()
    print('PASS study route contract')
