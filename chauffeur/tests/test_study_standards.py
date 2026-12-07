"""Grade standards: isolated storage, patched transports and model only."""
import contextvars
import datetime as dt
import json
import threading
from unittest import mock

from harness import check
from fastapi.testclient import TestClient
from test_study_routes import seed
from services import auth, model_pools, storage, study_aids as sa, study_store as ss
from services import standards as st
import main

NOW = dt.datetime(2026, 12, 6, 12).astimezone()
SETTINGS = {'school_state': 'TN', 'standards_api_key': 'test-only-key'}
STANDARD = {'code': '7.LS1.1', 'text': 'Cells have membranes.', 'topic': 'Cells'}


def fixture():
    u, m, *_ = seed()
    storage.update_member('student', {'school_grade': '7', 'school_grade_year': 2026})
    return u, m, storage.get_school_classes('student')[0]


def scenario_grade_and_subject():
    kid = {'school_grade': 'K', 'school_grade_year': 2025}
    with mock.patch.object(storage, 'get_settings', return_value={'school_year_start': '2025-09-03'}):
        check(st.current_grade(kid, dt.date(2026, 9, 2)) == 'K', 'before year start')
        check(st.current_grade(kid, dt.date(2026, 9, 3)) == '1', 'year start roll')
        check(st.current_grade(kid, dt.date(2026, 9, 3)) == '1' and kid['school_grade'] == 'K', 'lazy, never twice')
    check(st.current_grade({'school_grade': '11', 'school_grade_year': 2025}, NOW.date()) == '12', 'cap')
    check(st.current_grade({}, NOW.date()) is None, 'unset')
    for name, subject in [('Science 7', 'Science'), ('Algebra I', 'Math'), ('ELA', 'English Language Arts'),
                          ('Language Arts', 'English Language Arts'), ('World History', 'History'),
                          ('Social Studies', 'Social Studies'), ('PE', 'Physical Education'),
                          ('Computer Science', 'Computer Science'), ('Advisory', None)]:
        check(st.guess_subject(name) == subject, name)
    check(st.student_context({'school_grade': 'K', 'school_grade_year': 2026}, None, NOW.date(), {}) == 'Student: kindergarten.', 'K context')
    check(st.student_context({}, None, NOW.date(), {}) is None, 'no context')
    check(len(st.STATES) == 51 and st.validate_state('dc') == 'DC', '50 states and DC')


def api_transport(url, **kw):
    check(url.startswith(st.API_BASE + '/') and kw['timeout'] == 15 and not kw['allow_redirects'], 'fixed transport')
    check(kw['headers']['Api-Key'] == SETTINGS['standards_api_key'], 'key header')
    if url.endswith('/jurisdictions'):
        data = {'data': [{'id': 'tn', 'title': 'Tennessee'}]}
    elif url.endswith('/jurisdictions/tn'):
        data = {'data': {'standardSets': [
            {'id': 'science7', 'title': 'Science 7', 'subject': 'Science', 'educationLevels': ['07']},
            {'id': 'math7', 'title': 'Math 7', 'subject': 'Mathematics', 'educationLevels': ['7']},
            {'id': 'science8', 'title': 'Science 8', 'subject': 'Science', 'educationLevels': ['08']}]}}
    else:
        data = {'data': {'standards': {
            'heading': {'depth': 0, 'statementNotation': 'LS', 'description': 'Cells'},
            'one': {'depth': 1, 'statementNotation': STANDARD['code'], 'description': STANDARD['text'], 'parent': 'heading'},
            'empty': {'depth': 1, 'description': 'No code'}}}}
    return mock.Mock(status_code=200, headers={}, iter_content=lambda size: iter([json.dumps(data).encode()]), close=lambda: None)


def scenario_api():
    u, m, c = fixture()
    with mock.patch.object(storage, 'get_settings', return_value=SETTINGS), mock.patch.object(st.requests, 'get', side_effect=api_transport) as net:
        result = st.find_sets('student', c['id'], now=NOW)
        check(result['status'] == 'applied' and result['sets'] == [{'id': 'science7', 'title': 'Science 7'}], 'one applied')
        saved = storage.get_school_class(c['id'])
        check(saved['standards'] == [STANDARD] and saved['standards_source'] == 'api:science7', 'notation and heading persisted')
        check(net.call_count == 3, 'jurisdiction, sets, standards')
        storage.update_school_class(c['id'], {'subject': 'Math'})
        check(st._available_sets('student', c['id'], SETTINGS, NOW.date())[1] == [{'id': 'math7', 'title': 'Math 7'}], 'stored subject wins, mathematics alias, unpadded grade')
    with mock.patch.object(st.requests, 'get') as net:
        check(st._api_get('/jurisdictions', {})[0] == 'no key' and not net.called, 'no key no request')
        check(st._api_get('https://wrong.example/x', SETTINGS)[0] == 'refused' and not net.called, 'wrong host refused')
    for code in (301, 401, 403):
        with mock.patch.object(st.requests, 'get', return_value=mock.Mock(status_code=code, headers={'Location': 'https://evil.example/'})):
            check(st._api_get('/jurisdictions', SETTINGS)[0] == 'refused', 'redirect/auth refused')
    with mock.patch.object(st.requests, 'get', side_effect=RuntimeError('transport')):
        check(st._api_get('/jurisdictions', SETTINGS)[0] == 'error', 'transport error stays plain')
    with mock.patch.object(storage, 'get_settings', return_value=SETTINGS), mock.patch.object(st, '_available_sets', return_value=('ok', [{'id': 'a', 'title': 'A'}, {'id': 'b', 'title': 'B'}])), mock.patch.object(st, 'apply_set') as apply:
        check(len(st.find_sets('student', c['id'])['sets']) == 2 and not apply.called, 'several offered')


def scenario_link_and_match():
    u, m, c = fixture()
    text = ''.join(f'{i:02}' * 6000 for i in range(20)) + 'x'
    raw = {'standards': [STANDARD, STANDARD, {'code': '', 'text': 'empty'},
                         {'code': 'b' * 50, 'text': 't' * 500, 'topic': 'p' * 100}]}
    def split(workflow, user, *args):
        return {'standards': raw['standards'] + [dict(STANDARD, code='chunk-' + json.loads(user)['text'][:2])]}
    with mock.patch.object(storage, 'get_settings', return_value=SETTINGS), mock.patch.object(st.study_canvas, '_fetch_public', return_value=(text.encode(), 'text/plain', 'https://public.example/standards')) as fetch, mock.patch.object(sa, '_pool_call', side_effect=split) as pool:
        check(st.read_standards_link('student', c['id'], 'https://public.example/standards', now=NOW)['status'] == 'applied', 'link applied')
        check(fetch.call_args.kwargs['max_bytes'] == 5 * 1024 * 1024, '5 MB cap')
        check(pool.call_count == 20 and all(len(json.loads(call.args[1])['text']) == 12000 for call in pool.call_args_list), '240k cap, twenty chunks')
        check(all(call.args[0] == 'study_standards_split' and call.args[2] for call in pool.call_args_list), 'foreground split')
    saved = storage.get_school_class(c['id'])['standards']
    check(len(saved) == 22 and len(saved[1]['code']) == 40 and len(saved[1]['text']) == 400 and len(saved[1]['topic']) == 80, 'bounded and deduped')
    check([row['code'] for row in saved[2:]] == [f'chunk-{i:02}' for i in range(20)], 'all chunks saved in document order')
    ss.add_point(u['id'], m['id'], 'Cells', 'Cells have membranes.')
    with mock.patch.object(sa, '_pool_call', return_value={'codes': [STANDARD['code'], 'UNKNOWN']}) as pool:
        check(st.match_unit(u['id'], now=NOW, settings={})['status'] == 'matched', 'match written')
        check(ss.get_unit(u['id'])['standards'] == [STANDARD['code']], 'unknown excluded')
        st.match_unit(u['id'], now=NOW, settings={})
        check(pool.call_count == 1, 'unchanged topics no match')
        st.remove_match(u['id'], STANDARD['code'])
        ss.add_point(u['id'], m['id'], 'Energy', 'Cells use energy.')
        st.match_unit(u['id'], now=NOW, settings={})
        check(ss.get_unit(u['id'])['standards'] == [] and pool.call_count == 2, 'removed never readded')


def scenario_thin_and_retire():
    u, m, c = fixture()
    for i in range(7):
        ss.add_point(u['id'], m['id'], 'Cells', f'Fact {i}.')
    ss.update_material(m['id'], {'text': 'a' * 1500})
    check(sa.thin_unit(u['id'], NOW), '7 points thin')
    ss.add_point(u['id'], m['id'], 'Cells', 'Fact 7.')
    check(not sa.thin_unit(u['id'], NOW), '8 points and 1500 chars enough')
    ss.update_material(m['id'], {'text': 'a' * 1499})
    check(sa.thin_unit(u['id'], NOW), '1499 chars thin')
    storage.update_school_class(c['id'], {'standards': [STANDARD]})
    ss.update_unit(u['id'], {'standards': [STANDARD['code']]})
    st.queue_standard_material(u['id'], NOW)
    pseudo = next(m for m in ss.list_materials(u['id']) if m['source'] == 'standard')
    check(sa.is_taught(pseudo, {'effective': 0}), 'standard material always taught')
    p = ss.add_point(u['id'], pseudo['id'], 'Cells', STANDARD['text'], source='standard')
    card = ss.add_card(u['id'], pseudo['id'], 'Membrane?', {'kind': 'term', 'correct': 'cell'}, point_id=p['id'])
    ss.add_question(u['id'], p['id'], pseudo['id'], 'recall', 'Cell?', {'kind': 'term', 'correct': 'cell'})
    fresh = ss.get_material(m['id'])
    sa._write_outline(u['id'], [fresh], [{'id': m['id'], 'text': fresh['text']}],
                      [{'material_id': m['id'], 'topic': 'Cells', 'text': STANDARD['text']}], NOW.date())
    check(next(p for p in ss.list_points(u['id']) if p['id'] == card['point_id'])['hidden'], 'standard point retired')
    check(ss.get_card(card['id'])['hidden'] and ss.list_questions(u['id'])[0]['hidden'], 'aids hidden, retained')
    check(any(p['material_id'] == m['id'] and p['text'] == STANDARD['text'] for p in ss.list_points(u['id'], False)), 'material wins')


def scenario_prompt_and_routes():
    u, m, c = fixture()
    with mock.patch.object(model_pools, 'credentials', return_value=('fake', 'fake')), mock.patch.object(model_pools, 'call_pool_json', return_value={'topics': []}) as pool:
        sa.update_unit(u['id'], foreground=True, now=NOW, settings=SETTINGS)
        check(json.loads(pool.call_args.args[3])['student'] == 'Student: grade 7, Tennessee. Subject: Science.', 'student payload')
        check('Pitch vocabulary' in pool.call_args.args[2], 'grade system rule')
    storage.update_member('student', {'school_grade': None})
    storage.update_school_class(c['id'], {'name': 'Advisory', 'label': 'Advisory'})
    with mock.patch.object(model_pools, 'credentials', return_value=('fake', 'fake')), mock.patch.object(model_pools, 'call_pool_json', return_value={'topics': []}) as pool:
        sa.update_unit(u['id'], foreground=True, now=NOW, settings={})
        payload = json.loads(pool.call_args.args[3])
        check('student' not in payload and pool.call_args.args[2] == sa._OUTLINE_SYSTEM, 'unset system byte identical')
        check(set(payload) == {'unit', 'course', 'instruction', 'existing_topics', 'materials'}, 'unset payload identical keys')
        expected = dict(unit='Cells', course='Advisory',
            instruction='Outline every fact and idea covered by these chunks. Return '
                        '{topics: [{name, material_id, points: [text]}]}. Each point is one '
                        'self-contained sentence of at most 200 characters. Reuse existing_topics. '
                        'No lesson-plan points. At most 80 points.', existing_topics=[],
            materials=[{k: row[k] for k in ('id', 'title', 'text')} for row in ss.list_materials(u['id'])])
        check(pool.call_args.args[3] == json.dumps(expected, ensure_ascii=False), 'unset payload byte identical')
    with mock.patch.object(auth, 'enforcing', return_value=False), mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member), mock.patch.object(storage, 'get_settings', return_value=dict(SETTINGS)):
        client = TestClient(main.app)
        base = f'/api/study/classes/{c["id"]}'
        for role in ('student', 'parent'):
            r = client.get(base + '/standards', headers={'x-member-token': role})
            check(r.status_code == 200 and r.json()['has_key'] and SETTINGS['standards_api_key'] not in r.text, 'safe class read')
        for role in ('student', 'sibling', 'helper'):
            check(client.put(base + '/subject', json={'subject': 'Math'}, headers={'x-member-token': role}).status_code == 403, 'parent writes only')
        check(client.get(base + '/standards', headers={'x-member-token': 'sibling'}).status_code == 403, 'other child read refused')
        check(client.get(base + '/standards', headers={'x-member-token': 'helper'}).status_code == 403, 'helper refused')
        check(client.put(base + '/subject', json={'subject': 'Math'}, headers={'x-member-token': 'parent'}).status_code == 200, 'subject editable')
        check(client.put('/api/members/student/school-grade', json={'grade': 'K'}, headers={'x-member-token': 'parent'}).status_code == 200, 'grade editable')
        check(storage.get_member('student')['school_grade_year'] == st.school_year(dt.date.today()), 'grade anchored')
        check(client.put('/api/members/student/school-grade', json={'grade': '13'}, headers={'x-member-token': 'parent'}).status_code == 400, 'invalid grade')
        check(SETTINGS['standards_api_key'] not in client.get('/api/settings').text, 'settings write only')
        check(SETTINGS['standards_api_key'] not in client.get('/api/settings/index').text, 'index masked')


def scenario_normal_pipeline_and_removal():
    u, m, c = fixture()
    storage.update_school_class(c['id'], {'standards': [STANDARD, dict(STANDARD, code='7.LS1.2', text='Cells use energy.')]})
    calls = []
    def model(tier, key, system, user, **kw):
        payload = json.loads(user)
        calls.append(kw['workflow'])
        if kw['workflow'] == 'study_standards_match':
            return {'codes': ['7.LS1.1', '7.LS1.2', 'made-up']}
        if kw['workflow'] == 'study_outline':
            mid = payload['materials'][0]['id']
            if ss.get_material(mid)['source'] == 'standard':
                return {'topics': [{'name': 'Cells', 'material_id': mid, 'standard_code': '7.LS1.1', 'points': ['Membranes surround cells.']},
                                   {'name': 'Cells', 'material_id': mid, 'standard_code': '7.LS1.2', 'points': ['Cells need energy.']},
                                   {'name': 'Cells', 'material_id': mid, 'standard_code': 'made-up', 'points': ['Reject this.']}]}
            return {'topics': [{'name': 'Cells', 'material_id': mid, 'points': ['Cells are living units.']}]}
        answer = {'kind': 'term', 'correct': 'cell', 'why': 'Cells are living units.'}
        return {kind: [dict(point_id=p['id'], **fields) for p in payload['points']] for kind, fields in
                [('bullets', {'text': 'Cells are living units.'}), ('cards', {'front': 'Cell?', 'answer': answer}),
                 ('questions', {'style': 'recall', 'prompt': 'Name a living unit?', 'answer': answer})]}
    with mock.patch.object(model_pools, 'credentials', return_value=('fake', 'fake')), mock.patch.object(model_pools, 'call_pool_json', side_effect=model):
        sa.run_daily(NOW, settings={'study_daily_calls': 20})
    points = ss.list_points(u['id'], False)
    supplemental = [p for p in points if p.get('source') == 'standard']
    check(len(supplemental) == 2 and calls.count('study_standards_match') == 1, 'outline then one match then supplement')
    check(sa.coverage(u['id'])['points'] == len(points), 'supplement in coverage')
    candidates, _ = sa._pool_candidates([u['id']], NOW)
    check({p['id'] for p in supplemental} <= {q['point_id'] for q in candidates}, 'supplement in taught draw pool')
    check(any(p['id'] in ids for s in ss.list_sections(u['id']) for ids in s['bullet_points'] for p in supplemental), 'supplement on sheet')
    st.remove_match(u['id'], '7.LS1.1')
    retired = next(p for p in supplemental if p['standard_code'] == '7.LS1.1')
    check(next(p for p in ss.list_points(u['id']) if p['id'] == retired['id'])['hidden'], 'removed code retires points immediately')
    check(not any(q['point_id'] == retired['id'] for q in sa._pool_candidates([u['id']], NOW)[0]), 'removed code out of draw')


def scenario_refresh_and_legacy_tests():
    u, m, c = fixture()
    storage.update_school_class(c['id'], {'standards_source': 'api:set7', 'standards_grade': '7', 'standards': [STANDARD]})
    choices = [{'id': 'a', 'title': 'First'}, {'id': 'b', 'title': 'Second'}]
    with mock.patch.object(st, '_available_sets', return_value=('ok', choices)) as available, mock.patch.object(st, 'find_sets', wraps=st.find_sets) as find, mock.patch.object(sa, '_pool_call', side_effect=AssertionError('No AI refresh')):
        st.refresh_grades(now=NOW, settings=SETTINGS)
        check(not find.called, 'same grade no refresh')
        storage.update_member('student', {'school_grade': '8'})
        with mock.patch.object(st, 'refresh_grades', wraps=st.refresh_grades) as refresh:
            sa.run_daily(NOW, settings={'study_daily_calls': 0})
            sa.run_daily(NOW + dt.timedelta(minutes=5), settings={'study_daily_calls': 0})
            check(refresh.call_count == 1, 'grade check has independent daily gate at cap zero')
        st.refresh_grades(now=NOW + dt.timedelta(days=1), settings=SETTINGS)
        check(find.call_count == 1, 'grade change refresh even AI allowance zero')
        check(available.call_count == 1, 'several available sets read only once')
        check(storage.get_school_class(c['id'])['standards_grade_checked'] == '8', 'pick attempt recorded across days')
    storage.update_member('student', {'school_grade': '9'})
    storage.update_school_class(c['id'], {'standards_source': 'link:https://public.example/standards'})
    with mock.patch.object(st.study_canvas, '_fetch_public', side_effect=AssertionError('No daily link fetch')):
        st.refresh_grades(now=NOW, settings=SETTINGS)
    check(storage.get_school_class(c['id'])['standards_status'] == 'Grade changed: check the standards link', 'link needs parent check')
    test = ss.latest_test('exam')
    storage.study_tests_table.update(lambda row: row.pop('member_id', None), storage.Query().id == test['id'])
    with mock.patch.object(storage.study_tests_table, 'all', side_effect=AssertionError('No whole-table copy')):
        check(test['id'] in {r['id'] for r in ss.list_tests(member_id='student')}, 'legacy tests remain scoped')
        check(test['id'] not in {r['id'] for r in ss.list_tests(member_id='sibling')}, 'legacy tests exclude sibling')


def scenario_google_link_and_grade():
    for grade, year, expected in [('K', 2026, 'K'), ('6', 2025, '7'), (None, None, None)]:
        u, m, c = fixture()
        # A prior-year grade must be advanced using the read's date.
        storage.update_member('student', {'school_grade': grade, 'school_grade_year': year})
        pasted = 'https://docs.google.com/document/d/doc/edit?tab=t.abc#heading=h.x'
        target = 'https://docs.google.com/document/d/doc/export?format=txt&tab=t.abc'
        with mock.patch.object(st.study_canvas, '_fetch_public', return_value=(b'x' * 24001, 'text/plain', target)) as fetch, \
                mock.patch.object(sa, '_pool_call', return_value={'standards': [STANDARD]}) as pool:
            check(st.read_standards_link('student', c['id'], pasted, now=NOW)['status'] == 'applied', 'Docs link applied')
        fetch.assert_called_once_with(target, max_bytes=5 * 1024 * 1024)
        check(pool.call_count == 3, 'grade checked on every split payload')
        for call in pool.call_args_list:
            payload = json.loads(call.args[1])
            check(payload.get('grade') == expected if expected is not None else 'grade' not in payload, 'current grade included only when set')
        check(storage.get_school_class(c['id'])['standards_source'] == 'link:' + pasted, 'source keeps pasted tab and heading')
    check('When a grade is given and the text covers several grades, keep only standards for that grade.' in st.SPLIT_SYSTEM, 'grade scope instruction')


def scenario_google_export_refused():
    u, m, c = fixture()
    storage.update_school_class(c['id'], {'standards_source': 'api:old', 'standards': [STANDARD]})
    for content, mime, final_url in [
            (b'Login', 'text/html; charset=utf-8', 'https://docs.google.com/document/d/doc/export'),
            (b'Login', 'application/xhtml+xml', 'https://docs.google.com/document/d/doc/export'),
            (b' \n<!DOCTYPE html><title>Login</title>', 'text/plain', 'https://docs.google.com/document/d/doc/export'),
            (b'<html>Login</html>', 'text/plain', 'https://docs.google.com/document/d/doc/export'),
            (b'Login', 'text/plain', 'https://accounts.google.com/login')]:
        with mock.patch.object(st.study_canvas, '_fetch_public', return_value=(content, mime, final_url)), \
                mock.patch.object(sa, '_pool_call') as pool:
            check(st.read_standards_link('student', c['id'], 'https://docs.google.com/document/d/doc/edit')['status'] == 'refused', 'export refusal')
            check(not pool.called, 'refusal never reaches model')
        saved = storage.get_school_class(c['id'])
        check(saved['standards_source'] == 'api:old' and saved['standards'] == [STANDARD], 'refused read preserves old source and rows')


def scenario_link_original_url_and_redirect():
    u, m, c = fixture()
    with mock.patch.object(st.study_canvas, '_fetch_public') as fetch:
        for url in ['file://docs.google.com/document/d/doc/edit',
                    'https://user@docs.google.com/document/d/doc/edit',
                    'https://docs.google.com/document/d/doc/edit?x=\\local',
                    'https://docs.google.com/document/d/doc/edit?x=\nvalue']:
            check(st.read_standards_link('student', c['id'], url)['status'] == 'refused', 'export rewrite cannot bypass original URL guards')
        check(not fetch.called, 'unsafe pasted URL never fetched')
    for content, mime, final_url in [
            (b'Public standards', 'application/octet-stream', 'https://public.example/standards.txt'),
            (b'<p>Public standards</p>', 'text/html', 'https://public.example/standards')]:
        with mock.patch.object(st.study_canvas, '_fetch_public', return_value=(content, mime, final_url)), \
                mock.patch.object(sa, '_pool_call', return_value={'standards': [STANDARD]}) as pool:
            check(st.read_standards_link('student', c['id'], 'https://public.example/redirect', now=NOW)['status'] == 'applied', 'ordinary redirected file and HTML still supported')
            check(json.loads(pool.call_args.args[1])['text'] == 'Public standards', 'redirect extraction retains final extension and HTML text')


def scenario_link_cancels_queued_chunks():
    u, m, c = fixture()
    storage.update_school_class(c['id'], {'standards_source': 'api:old', 'standards': [STANDARD]})
    blockers_started, release = threading.Event(), threading.Event()
    lock = threading.Lock()
    started = []
    def split(workflow, user, *args):
        index = int(json.loads(user)['text'][0])
        with lock:
            started.append(index)
            if all(i in started for i in (1, 2, 3)):
                blockers_started.set()
        if index == 0:
            check(blockers_started.wait(5), 'other three workers start before first chunk fails')
            return {'error': 'provider'}
        # Keep workers occupied while the reader observes the failure and cancels
        # queued calls. The timeout also lets the unfixed reader finish and fail.
        release.wait(1)
        return {'standards': [dict(STANDARD, code=f'chunk-{index}')]}
    try:
        with mock.patch.object(st.study_canvas, '_fetch_public', return_value=(''.join(str(i) * 12000 for i in range(10)).encode(), 'text/plain', 'https://public.example/s')), \
                mock.patch.object(sa, '_pool_call', side_effect=split):
            check(st.read_standards_link('student', c['id'], 'https://public.example/s', now=NOW)['status'] == 'error', 'failed ten-chunk read reports error')
        check(len(started) < 10, 'failure cancels queued chunks before all model calls start')
        saved = storage.get_school_class(c['id'])
        check(saved['standards_source'] == 'api:old' and saved['standards'] == [STANDARD], 'cancelled read preserves old source and rows')
    finally:
        release.set()


def scenario_google_export_generic_mime():
    u, m, c = fixture()
    final_url = 'https://x.googleusercontent.com/v1.0/export'
    with mock.patch.object(st.study_canvas, '_fetch_public', return_value=(b'Public standards', 'application/octet-stream', final_url)), \
            mock.patch.object(sa, '_pool_call', return_value={'standards': [STANDARD]}) as pool:
        check(st.read_standards_link('student', c['id'], 'https://docs.google.com/document/d/doc/edit', now=NOW)['status'] == 'applied', 'export retains text extension with dotted directory')
        check(json.loads(pool.call_args.args[1])['text'] == 'Public standards', 'generic MIME export reads as text')


def scenario_link_parallel_context_and_order():
    u, m, c = fixture()
    context = contextvars.ContextVar('standards_test_context')
    token = context.set('request-context')
    barrier, released = threading.Barrier(4), threading.Event()
    completed = []
    def split(workflow, user, *args):
        check(context.get(None) == 'request-context', 'request context copied to every worker')
        index = int(json.loads(user)['text'][0])
        barrier.wait(timeout=5)
        if index == 3:
            completed.append(index)
            released.set()
        else:
            check(released.wait(5), 'fourth split completes first')
            completed.append(index)
        return {'standards': [dict(STANDARD, code=f'chunk-{index}')]}
    try:
        with mock.patch.object(st.study_canvas, '_fetch_public', return_value=(''.join(str(i) * 12000 for i in range(4)).encode(), 'text/plain', 'https://public.example/s')), \
                mock.patch.object(sa, '_pool_call', side_effect=split):
            check(st.read_standards_link('student', c['id'], 'https://public.example/s', now=NOW)['status'] == 'applied', 'parallel read applied')
        check(completed[0] == 3, 'out-of-order worker completion exercised')
        check([row['code'] for row in storage.get_school_class(c['id'])['standards']] == [f'chunk-{i}' for i in range(4)], 'save order follows chunks')
    finally:
        context.reset(token)


def scenario_link_failure_and_public_guard():
    u, m, c = fixture()
    storage.update_school_class(c['id'], {'standards_source': 'api:old', 'standards': [STANDARD]})
    with mock.patch.object(st.study_canvas, '_resolve_addresses', return_value=[(2, 1, 6, '', ('127.0.0.1', 443))]), mock.patch.object(st.requests, 'get') as net:
        check(st.read_standards_link('student', c['id'], 'https://private.example/file')['status'] == 'refused' and not net.called, 'private address guard reused')
    for failure, status in [({'error': 'provider'}, 'error'), ({'deferred': True}, 'error'),
                            ({'no_key': True}, 'no key'), (RuntimeError('provider'), 'error')]:
        with mock.patch.object(st.study_canvas, '_fetch_public', return_value=(b'x' * 24000, 'text/plain', 'https://public.example/s')), mock.patch.object(sa, '_pool_call', side_effect=[{'standards': [STANDARD]}, failure]):
            check(st.read_standards_link('student', c['id'], 'https://public.example/s')['status'] == status, 'partial split fails atomically')
        saved = storage.get_school_class(c['id'])
        check(saved['standards_source'] == 'api:old' and saved['standards'] == [STANDARD], 'failed read preserves source and rows')


def scenario_source_routes_and_settings():
    u, m, c = fixture()
    with mock.patch.object(auth, 'enforcing', return_value=False), mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member), mock.patch.object(storage, 'get_settings', return_value=dict(SETTINGS)), mock.patch.object(st.requests, 'get', side_effect=api_transport):
        client = TestClient(main.app)
        base = f'/api/study/classes/{c["id"]}/standards'
        headers = {'x-member-token': 'parent'}
        check(client.post(base + '/lookup', headers=headers).json()['status'] == 'applied', 'lookup route')
        check(client.post(base + '/pick', json={'set_id': 'science7'}, headers=headers).json()['status'] == 'applied', 'pick route')
        check(client.post(base + '/pick', json={'set_id': 'other'}, headers=headers).json()['status'] == 'refused', 'arbitrary set refused')
        check(client.post(base + '/refresh', headers=headers).json()['status'] == 'applied', 'refresh route')
        with mock.patch.object(st, 'read_standards_link', return_value={'status': 'applied'}) as read:
            check(client.post(base + '/link', json={'url': 'https://public.example/s'}, headers=headers).status_code == 200 and read.called, 'link route dispatch')
        ss.update_unit(u['id'], {'standards': [STANDARD['code']]})
        supplemental = ss.add_standard_material(u['id'], 'student', STANDARD['text'])
        point = ss.add_point(u['id'], supplemental['id'], 'Cells', 'Cells use energy.', source='standard', standard_code=STANDARD['code'])
        standard_card = ss.add_card(u['id'], supplemental['id'], 'What uses energy?',
            {'kind': 'term', 'correct': 'Cells', 'accept': ['Cells']}, point_id=point['id'])
        detail = client.get(f'/api/study/units/{u["id"]}?member_id=student', headers={'x-member-token': 'student'}).json()
        check(detail['standards'] == [{'code': STANDARD['code'], 'text': STANDARD['text']}], 'unit standard texts')
        check(detail['standard_point_ids'] == [point['id']] and 'points' not in detail, 'only standard point ids shipped')
        check(next(c for c in detail['cards'] if c['id'] == standard_card['id'])['source'] == 'standard', 'unit card exposes standard origin')
        check(client.delete(f'/api/study/units/{u["id"]}/standards/{STANDARD["code"]}', headers=headers).status_code == 200, 'remove route')
        slash_code = dict(STANDARD, code='7.LS/1')
        storage.update_school_class(c['id'], {'standards': [slash_code]})
        check(client.delete(f'/api/study/units/{u["id"]}/standards/7.LS%2F1', headers=headers).status_code == 200, 'slash code removal dispatches')
        before = ss.get_unit(u['id'])['standards_removed']
        check(client.delete(f'/api/study/units/{u["id"]}/standards/arbitrary', headers=headers).status_code == 400, 'unknown removal rejected')
        check(ss.get_unit(u['id'])['standards_removed'] == before, 'unknown code never stored')
        check(client.delete(base, headers=headers).json()['status'] == 'cleared', 'clear route')
        with mock.patch.object(storage, 'update_settings') as save:
            check(client.post('/api/settings', json={'school_state': 'zz'}).status_code == 400 and not save.called, 'invalid state not saved')
            check(client.post('/api/settings', json={'school_state': 'tn', 'standards_api_key': 'replacement-test-key'}).status_code == 200, 'settings save')
            check(save.call_args.args[0]['school_state'] == 'TN' and save.call_args.args[0]['standards_api_key'] == 'replacement-test-key', 'normalized state and write only key stored')


def scenario_enforced_visibility():
    u, m, c = fixture()
    storage.add_member({'id': 'adult', 'name': 'Adult', 'role': 'adult'})
    base = f'/api/study/classes/{c["id"]}'
    with mock.patch.object(auth, 'enforcing', return_value=True), mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member):
        client = TestClient(main.app)
        for actor in ('parent', 'adult', 'student'):
            check(client.get(base + '/standards', headers={'x-member-token': actor}).status_code == 200, 'authorized enforced read')
        for actor in ('parent', 'adult'):
            headers = {'x-member-token': actor}
            check(client.put(base + '/subject', json={'subject': 'Science'}, headers=headers).status_code == 200, 'adult enforced write')
            check(client.put('/api/members/student/school-grade', json={'grade': '7'}, headers=headers).status_code == 200, 'adult grade rule')
        for actor in ('student', 'sibling', 'helper'):
            headers = {'x-member-token': actor}
            check(client.put(base + '/subject', json={'subject': 'Science'}, headers=headers).status_code == 403, 'enforced write denied')
            check(client.post(base + '/standards/lookup', headers=headers).status_code == 403, 'enforced lookup denied')
            check(client.delete(base + '/standards', headers=headers).status_code == 403, 'enforced clear denied')
        storage.update_member('parent', {'scope': {'sees_people': {'kind': 'chosen', 'ids': ['sibling']}}})
        headers = {'x-member-token': 'parent'}
        check(client.get(base + '/standards', headers=headers).status_code == 403, 'parent outside child audience')
        check(client.put(base + '/subject', json={'subject': 'Math'}, headers=headers).status_code == 403, 'scope on writes too')


def scenario_build_context_and_semantic_cover():
    u, m, c = fixture()
    ss.add_point(u['id'], m['id'], 'Cells', 'Cells are living units.')
    for material in ss.list_materials(u['id']):
        ss.update_material(material['id'], {'digested_hash': material['text_hash']})
    with mock.patch.object(model_pools, 'credentials', return_value=('fake', 'fake')), mock.patch.object(model_pools, 'call_pool_json', return_value={}) as pool:
        sa.update_unit(u['id'], foreground=True, now=NOW, settings=SETTINGS)
        known = json.loads(pool.call_args.args[3])
        check(pool.call_args.kwargs['workflow'] == 'study_unit' and known.pop('student') == 'Student: grade 7, Tennessee. Subject: Science.', 'build has context')
        check(pool.call_args.args[2] == sa._GENERATION_SYSTEM + ' ' + st.CONTEXT_RULE, 'build grade rule')
        storage.update_member('student', {'school_grade': None})
        storage.update_school_class(c['id'], {'name': 'Advisory'})
        known['course'] = 'Advisory'
        sa.update_unit(u['id'], foreground=True, now=NOW, settings={})
        check(pool.call_args.args[3] == json.dumps(known, ensure_ascii=False) and pool.call_args.args[2] == sa._GENERATION_SYSTEM, 'unset build payload and system byte identical')
    storage.update_school_class(c['id'], {'standards': [STANDARD]})
    ss.update_unit(u['id'], {'standards': [STANDARD['code']]})
    st.queue_standard_material(u['id'], NOW)
    pseudo = next(row for row in ss.list_materials(u['id']) if row['source'] == 'standard')
    p = ss.add_point(u['id'], pseudo['id'], 'Cells', 'Membranes surround cells.', source='standard', standard_code=STANDARD['code'])
    ss.update_material(pseudo['id'], {'digested_hash': pseudo['text_hash']})
    m = ss.update_material(m['id'], {'text': 'A membrane wraps each cell.'})
    raw = {'topics': [{'name': 'Cells', 'material_id': m['id'], 'points': ['Each cell has an outer membrane.'], 'covers_standard_points': [p['id']]}]}
    with mock.patch.object(sa, '_pool_call', return_value=raw):
        sa.update_unit(u['id'], foreground=True, now=NOW, settings={})
    retired = next(row for row in ss.list_points(u['id']) if row['id'] == p['id'])
    check(retired['hidden'] and retired['superseded'], 'paraphrased material coverage retires supplement')
    fresh = ss.get_material(pseudo['id'])
    sa._write_outline(u['id'], [fresh], [{'id': fresh['id'], 'text': fresh['text']}],
                      [{'material_id': fresh['id'], 'topic': 'Cells', 'text': p['text'], 'standard_code': STANDARD['code']}], NOW.date())
    check(next(row for row in ss.list_points(u['id']) if row['id'] == p['id'])['hidden'], 'covered supplement stays retired on later outline')
    meta = dict(fresh.get('meta') or {}, outline_hash=fresh['text_hash'], outline_deferred=[
        {'material_id': fresh['id'], 'topic': 'Cells', 'text': 'A paraphrase from a deferred chunk.', 'standard_code': STANDARD['code']}])
    ss.update_material(fresh['id'], {'meta': meta})
    fresh = ss.get_material(fresh['id'])
    sa._write_outline(u['id'], [fresh], [{'id': fresh['id'], 'text': fresh['text']}],
                      [{'material_id': fresh['id'], 'topic': 'Cells', 'text': 'A new paraphrase about membranes.', 'standard_code': STANDARD['code']}], NOW.date())
    check([row['id'] for row in ss.list_points(u['id']) if row.get('source') == 'standard'] == [p['id']], 'superseded code cannot return as new or deferred paraphrase')


def scenario_set_change_rematches_daily():
    u, m, c = fixture()
    ss.add_point(u['id'], m['id'], 'Cells', 'Cells are living units.')
    st._save('student', c['id'], 'api:A', [STANDARD], NOW)
    with mock.patch.object(sa, '_pool_call', return_value={'codes': [STANDARD['code']]}):
        st.match_unit(u['id'], now=NOW)
    other = dict(STANDARD, code='8.LS1.B', text='Cells divide.')
    st._save('student', c['id'], 'api:B', [other], NOW)
    check(st.needs_match(ss.get_unit(u['id'])), 'new class codes invalidate unchanged topics')
    calls = []
    def model(tier, key, system, user, **kw):
        payload = json.loads(user)
        calls.append(kw['workflow'])
        if kw['workflow'] == 'study_standards_match':
            return {'codes': [other['code']]}
        if kw['workflow'] == 'study_outline':
            return {'topics': [{'name': 'Cells', 'material_id': row['id'], 'standard_code': other['code'],
                                'points': ['Cells divide.' if ss.get_material(row['id'])['source'] == 'standard'
                                           else 'Cells are living units.']} for row in payload['materials']]}
        answer = {'kind': 'term', 'correct': 'cell'}
        return {kind: [dict(point_id=p['id'], **fields) for p in payload['points']] for kind, fields in
                [('bullets', {'text': 'Cells are living units.'}), ('cards', {'front': 'Cell?', 'answer': answer}),
                 ('questions', {'style': 'recall', 'prompt': 'Cell?', 'answer': answer})]}
    with mock.patch.object(model_pools, 'credentials', return_value=('fake', 'fake')), mock.patch.object(model_pools, 'call_pool_json', side_effect=model):
        sa.run_daily(NOW, settings={'study_daily_calls': 10})
    check(calls.count('study_standards_match') == 1, 'daily rematches changed set exactly once')
    check(st.unit_standards(ss.get_unit(u['id'])) == [other], 'unit now returns new set rows')
    check(not st.needs_match(ss.get_unit(u['id'])), 'new signature saved')


def scenario_untaught_supplement():
    for reason in ('line', 'hidden', 'gone'):
        u, m, c = fixture()
        ss.update_material(m['id'], {'meta': {}})
        ss.add_point(u['id'], m['id'], 'Cells', 'Cells are living units.')
        storage.update_school_class(c['id'], {'standards': [STANDARD]})
        ss.update_unit(u['id'], {'standards': [STANDARD['code']]})
        st.queue_standard_material(u['id'], NOW)
        pseudo = next(row for row in ss.list_materials(u['id']) if row['source'] == 'standard')
        p = ss.add_point(u['id'], pseudo['id'], 'Cells', STANDARD['text'], source='standard', standard_code=STANDARD['code'])
        ss.add_question(u['id'], p['id'], pseudo['id'], 'recall', 'Cell?', {'kind': 'term', 'correct': 'cell'})
        check(sa._pool_candidates([u['id']], NOW)[0], 'taught supplement enters pool')
        if reason == 'line':
            sa.set_hand_line(u['id'], 0)
        else:
            for row in ss.list_materials(u['id']):
                if row['source'] != 'standard':
                    ss.update_material(row['id'], {'hidden': True} if reason == 'hidden' else {'meta': {'gone': True}})
        # Read paths must be safe even before the next queue pass hides it.
        check(not sa._pool_candidates([u['id']], NOW)[0], reason + ': no supplement candidates')
        if reason == 'gone':
            reply = {'questions': [dict(prompt=f'Cell {i}?', material_id=m['id'],
                answer={'kind': 'term', 'correct': 'cell'}) for i in range(5)]}
            with mock.patch.object(sa, '_pool_call', return_value=reply) as pool:
                check(sa.build_practice_test('exam', foreground=True, now=NOW).get('id'), 'gone: practice built')
            sent = json.loads(pool.call_args.args[1])['materials']
            check(sent and all(ss.get_material(row['id'])['source'] != 'standard' for row in sent), 'gone: no standards material sent')
            check(STANDARD['text'] not in pool.call_args.args[1], 'gone: no standards text sent')
        else:
            with mock.patch.object(sa, '_pool_call', side_effect=AssertionError('No standards-only practice build')):
                check(sa.build_practice_test('exam', now=NOW)['status'] == 'none', reason + ': practice none')
                check(sa.draw_or_build('exam', 'student')['status'] == 'none', reason + ': ensure none')
        st.queue_standard_material(u['id'], NOW)
        check(ss.get_material(pseudo['id'])['hidden'], reason + ': old supplement hidden')
        if reason == 'line':
            sa.set_hand_line(u['id'], None)
            st.queue_standard_material(u['id'], NOW)
            check(not ss.get_material(pseudo['id'])['hidden'], 'supplement returns when real material taught')


def scenario_refresh_choice_and_failed_grade_attempts():
    u, m, c = fixture()
    storage.update_school_class(c['id'], {'standards_source': 'api:b', 'standards_grade': '6'})
    choices = [{'id': 'a', 'title': 'First'}, {'id': 'b', 'title': 'Chosen'}]
    with mock.patch.object(st, '_available_sets', return_value=('ok', choices)), mock.patch.object(st, 'apply_set', return_value={'status': 'applied'}) as apply:
        check(st.refresh('student', c['id'], now=NOW)['status'] == 'applied', 'refresh applies chosen among several')
        check(apply.call_args.args[2] == 'b', 'chosen set preserved')
        storage.update_school_class(c['id'], {'standards_source': 'api:gone'})
        apply.reset_mock()
        check(st.refresh('student', c['id'], now=NOW)['sets'] == choices and not apply.called, 'missing chosen set offers pick')
    for status in ('not found', 'error'):
        storage.update_school_class(c['id'], {'standards_grade_checked': None})
        with mock.patch.object(st, 'find_sets', return_value={'status': status, 'sets': []}) as find:
            st.refresh_grade('student', now=NOW, settings=SETTINGS)
            st.refresh_grade('student', now=NOW + dt.timedelta(days=1), settings=SETTINGS)
            check(find.call_count == 1, status + ': attempted grade never repeated')
    storage.update_school_class(c['id'], {'standards_grade_checked': None})
    with mock.patch.object(st, 'find_sets', side_effect=RuntimeError('lookup failed')) as find:
        try:
            st.refresh_grade('student', now=NOW, settings=SETTINGS)
        except RuntimeError:
            pass
        st.refresh_grade('student', now=NOW, settings=SETTINGS)
        check(find.call_count == 1, 'exception also records attempted grade')


def scenario_foreground_matching():
    for outline in (True, False):
        u, m, c = fixture()
        storage.update_school_class(c['id'], {'standards': [STANDARD]})
        if not outline:
            for row in ss.list_materials(u['id']):
                ss.update_material(row['id'], {'digested_hash': row['text_hash']})
            p = ss.add_point(u['id'], m['id'], 'Cells', 'Cells are living units.')
            ss.add_section(u['id'], 'Cells', ['Cells are living units.'], [m['id']], topic='Cells', bullet_points=[[p['id']]])
            for i in range(3):
                ss.add_card(u['id'], m['id'], f'Cell {i}?', {'kind': 'term', 'correct': 'cell'}, point_id=p['id'])
            for style in ('recall', 'why'):
                ss.add_question(u['id'], p['id'], m['id'], style, 'Cell?', {'kind': 'term', 'correct': 'cell'})
        def pool(workflow, prompt, foreground, now, settings):
            if workflow == 'study_outline':
                return {'topics': [{'name': 'Cells', 'material_id': m['id'], 'points': ['Cells are living units.']}]}
            return {'codes': [STANDARD['code']]}
        with mock.patch.object(sa, '_pool_call', side_effect=pool) as call:
            sa.update_unit(u['id'], foreground=True, now=NOW, settings={})
        match = [row for row in call.call_args_list if row.args[0] == 'study_standards_match']
        check(len(match) == 1 and match[0].args[2] is True, 'foreground propagated after outline or idle pass')


def scenario_missing_context_and_api_cap():
    u, m, c = fixture()
    for grade, name, settings in [(None, 'Science', SETTINGS), ('7', 'Science', {}), ('7', 'Advisory', SETTINGS)]:
        with mock.patch.object(st.requests, 'get') as net:
            storage.update_member('student', {'school_grade': grade})
            storage.update_school_class(c['id'], {'name': name, 'label': name})
            check(st._available_sets('student', c['id'], settings, NOW.date())[0] == 'Set the grade, state and subject first', 'missing context reason')
            check(not net.called, 'missing context avoids request')
    for headers, chunks in [({'Content-Length': str(st.MAX_API_BYTES + 1)}, []),
                            ({}, [b'x' * 65536] * (st.MAX_API_BYTES // 65536 + 1))]:
        response = mock.Mock(status_code=200, headers=headers, iter_content=mock.Mock(return_value=iter(chunks)))
        with mock.patch.object(st.requests, 'get', return_value=response) as net:
            check(st._api_get('/jurisdictions', SETTINGS) == ('error', None), 'oversize JSON refused')
            check(net.call_args.kwargs['stream'] is True, 'API streams body')
        response.close.assert_called_once()
        if headers:
            check(not response.iter_content.called, 'content length rejected before body')


def scenario_gone_canvas_cards_stay_taught():
    u, m, c = fixture()
    ss.update_material(m['id'], {'meta': {'gone': True}})
    card = next(row for row in ss.list_cards(u['id']) if row['material_id'] == m['id'])
    check(card['id'] in {row['id'] for row in sa._unit_deck('student', u)}, 'gone Canvas card stays in deck')
    with mock.patch.object(auth, 'enforcing', return_value=False), mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member):
        response = TestClient(main.app).get(f'/api/study/units/{u["id"]}?member_id=student', headers={'x-member-token': 'student'})
    check(response.status_code == 200, response.text)
    detail = response.json()
    check(not next(row for row in detail['materials'] if row['id'] == m['id'])['coming_up'], 'gone material is not coming up')
    check(not next(row for row in detail['cards'] if row['id'] == card['id'])['coming_up'], 'gone card is not coming up')
    check(not next(row for row in detail['sections'] if m['id'] in row['material_ids'])['coming_up'], 'gone section is not coming up')
    # A non-standards unit also keeps practice when every Canvas item is gone.
    for row in ss.list_materials(u['id']):
        ss.update_material(row['id'], {'meta': {'gone': True}})
    check(set(sa._taught_pool_materials(u['id'], NOW)) == {row['id'] for row in ss.list_materials(u['id'])}, 'gone-only real material stays eligible')
    reply = {'questions': [dict(prompt=f'Cell {i}?', material_id=m['id'],
        answer={'kind': 'term', 'correct': 'cell'}) for i in range(5)]}
    with mock.patch.object(sa, '_pool_call', return_value=reply) as pool:
        check(sa.build_practice_test('exam', foreground=True, now=NOW).get('id'), 'gone-only practice built')
    check({row['id'] for row in json.loads(pool.call_args.args[1])['materials']} == set(sa._taught_pool_materials(u['id'], NOW)), 'gone-only practice uses retained material')
    point = ss.add_point(u['id'], m['id'], 'Cells', 'Cells are living units.')
    ss.add_question(u['id'], point['id'], m['id'], 'recall', 'Cell?', {'kind': 'term', 'correct': 'cell'})
    with mock.patch.object(sa, '_pool_call', side_effect=AssertionError('Draw uses existing pool')):
        check(sa.draw_or_build('exam', 'student').get('id'), 'gone-only pool draw available')
    # Gone material remains in a pool when another real material is taught.
    ss.add_scan_material(u['id'], 'student', 'Current lesson', 'More cells.')
    check(m['id'] in sa._taught_pool_materials(u['id'], NOW), 'gone material remains eligible alongside live taught material')


def scenario_grade_save_refreshes_standards():
    for route, field in [('/api/members/student/school-grade', 'grade'), ('/api/members/student', 'school_grade')]:
        u, m, c = fixture()
        storage.update_school_class(c['id'], {'standards_source': 'api:science7', 'standards_grade': '7'})
        response_sent = []
        async def observed_app(scope, receive, send):
            async def observed_send(message):
                await send(message)
                if message['type'] == 'http.response.body' and not message.get('more_body', False):
                    response_sent.append(True)
            await main.app(scope, receive, observed_send)
        def transport(*args, **kwargs):
            check(response_sent, 'response sent before standards network lookup')
            check(storage.get_member('student')['school_grade'] == '8', 'grade saved before standards refresh')
            return api_transport(*args, **kwargs)
        with mock.patch.object(auth, 'enforcing', return_value=False), mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member), \
                mock.patch.object(storage, 'get_settings', return_value=dict(SETTINGS)), \
                mock.patch.object(st.requests, 'get', side_effect=transport) as api, \
                mock.patch.object(model_pools, 'call_pool_json', side_effect=AssertionError('Grade save must not call AI')) as ai:
            client = TestClient(observed_app)
            response = client.put(route, json={field: '8'}, headers={'x-member-token': 'parent'})
            check(response.status_code == 200, response.text)
            # TestClient waits for FastAPI background tasks before returning.
            check(api.call_count == 3 and not ai.called, 'background API-only refresh')
            saved = storage.get_school_class(c['id'])
            check(saved['standards_source'] == 'api:science8' and saved['standards_grade'] == '8', 'new grade standards saved')
            with mock.patch.object(st, 'refresh_grade', side_effect=RuntimeError('offline')) as refresh:
                response = client.put(route, json={field: '9'}, headers={'x-member-token': 'parent'})
                check(response.status_code == 200 and storage.get_member('student')['school_grade'] == '9', 'refresh error cannot fail grade save')
                refresh.assert_called_once_with('student')
            with mock.patch.object(st, 'refresh_grade') as refresh:
                check(client.put(route, json={field: '13'}, headers={'x-member-token': 'parent'}).status_code == 400, 'invalid grade refused')
                check(client.put('/api/members/student', json={'name': 'Student'}).status_code == 200, 'unrelated member edit saved')
                check(not refresh.called, 'invalid grade and unrelated updates do not refresh')


def scenario_member_grade_role():
    fixture()
    with mock.patch.object(auth, 'enforcing', return_value=False):
        client = TestClient(main.app)
        for member in ('parent', 'helper'):
            response = client.put('/api/members/' + member, json={'school_grade': 'invalid', 'school_grade_year': 1900})
            check(response.status_code == 200, 'non-child grade ignored before validation')
            check(not storage.get_member(member).get('school_grade'), 'non-child grade not saved')
        check(client.put('/api/members/student', json={'school_grade': '8'}).status_code == 200, 'child grade saved')
        check(storage.get_member('student')['school_grade'] == '8', 'child grade retained')
        check(client.put('/api/members/student', json={'role': 'adult', 'school_grade': '9'}).status_code == 200, 'new adult role ignores grade')
        check(storage.get_member('student')['school_grade'] == '8', 'adult cannot write grade')


if __name__ == '__main__':
    for name, function in list(globals().items()):
        if name.startswith('scenario_'):
            function()
            print('PASS', name)
