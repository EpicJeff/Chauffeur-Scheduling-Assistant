"""Test-eve builders and delivery, isolated storage and no model calls."""
import datetime as dt
import random
from unittest import mock

from test_study_routes import seed, pool_fixture
from harness import check
from services import storage, study_store as ss, study_aids as sa


def scenario_lines():
    row = dict(member={'name': 'Sam'}, course='Science', test_title='Clouds quiz', due_date='2026-12-10',
               ready='shaky', shaky=['cell walls', 'photosynthesis'], cards={'known': 12, 'total': 40},
               practice={'last': {'right': 11, 'total': 14, 'taken_at': '2026-12-08T12:00:00'}})
    check(sa.test_eve_line(row) == 'Sam · Clouds quiz (Science) Thu: practice 11/14 (Tue), shaky on cell walls, photosynthesis', 'shaky line')
    row.update(ready='no_practice', practice={'last': None})
    check(sa.test_eve_line(row) == 'Sam · Clouds quiz (Science) Thu: no practice yet, 12 of 40 cards known', 'unattempted line')
    row.update(ready='solid', practice={'last': {'right': 14, 'total': 14, 'taken_at': '2026-12-09T12:00:00'}})
    check(sa.test_eve_line(row) == 'Sam · Clouds quiz (Science) Thu: ready, practice 14/14 (Wed)', 'solid line')
    row.update(ready='no_aids')
    check(sa.test_eve_line(row) == 'Sam · Clouds quiz (Science) Thu: no study aids linked', 'named unlinked line')
    check(sa.test_eve_card_label(row) == 'Sam · Clouds quiz', 'compact card label')
    row.update(course='clouds QUIZ')
    check('(clouds QUIZ)' not in sa.test_eve_line(row), 'duplicate course omitted')
    row.update(course='', test_title='Spelling test', ready='no_aids')
    check(sa.test_eve_line(row) == 'Sam · Spelling test Thu: no study aids linked', 'unlinked fallback line')


def scenario_shaky_and_pending():
    u, m, points, questions = pool_fixture(6)
    today = dt.date.today()
    for i, q in enumerate(questions[:4]):
        ss.put_question_seen('student', q['id'], False, today=today - dt.timedelta(days=4-i))
    shaky = sa.shaky_points('student', [u['id']])
    check([p['topic'] for p in shaky] == ['Cells', 'Cells', 'Walls', 'Energy'], 'count then latest miss breaks ties')
    ss.put_question_seen('student', questions[0]['id'], None)
    check(len(sa.shaky_points('student', [u['id']])) == 4, 'pending does not erase checked miss')
    ss.put_question_seen('student', questions[0]['id'], True)
    check(points[0]['id'] not in {p['id'] for p in sa.shaky_points('student', [u['id']])}, 'later checked right clears')
    ss.put_question_seen('student', questions[4]['id'], None)
    check(points[4]['id'] not in {p['id'] for p in sa.shaky_points('student', [u['id']])}, 'pending only is never shaky')
    # A Learning card is evidence, and a later question answer clears it.
    card = ss.add_card(u['id'], m['id'], 'Wall?', {'kind': 'term', 'correct': 'cell'}, point_id=points[5]['id'])
    before = dt.datetime.now() - dt.timedelta(hours=1)
    ss.put_review('student', card['id'], box=2, due_on=today, last_status='right', today=before)
    check(points[5]['id'] in {p['id'] for p in sa.shaky_points('student', [u['id']])}, 'Learning card after a review')
    ss.put_question_seen('student', questions[5]['id'], True)
    check(points[5]['id'] not in {p['id'] for p in sa.shaky_points('student', [u['id']])}, 'later question clears Learning evidence')
    # Latest evidence wins across two different questions for the same point.
    q2 = ss.add_question(u['id'], points[1]['id'], m['id'], 'why', 'Why?', {'kind': 'term', 'correct': 'cell'})
    ss.put_question_seen('student', q2['id'], True)
    check(points[1]['id'] not in {p['id'] for p in sa.shaky_points('student', [u['id']])}, 'right on another question clears the point')
    test = ss.save_draw('exam', 'student', [u['id']], [dict(questions[2], id='q1', pool_id=questions[2]['id'])])
    sa.record_attempt('student', test['id'], [{'question_id': 'q1', 'status': 'wrong'}], now=before)
    ss.put_question_seen('student', questions[2]['id'], None)
    row = sa.test_eve_rows(member_ids=['student'])[0]
    check(row['ready'] == 'shaky' and len(row['shaky']) <= 3 and row['practice']['count'] == 1, 'shaky ready state and practice across draws')
    ss.set_question_hidden(questions[3]['id'], True)
    ss.update_point(points[3]['id'], {'hidden': True})
    check(points[3]['id'] not in {p['id'] for p in sa.shaky_points('student', [u['id']])}, 'retired points ignored')


def scenario_short_reviews():
    u, m, points, questions = pool_fixture()
    # Two shaky topics, selected in turn before all unseen ordinary points.
    for i in (0, 3, 1):
        ss.put_question_seen('student', questions[i]['id'], False)
    with mock.patch('services.model_pools.call_pool_json', side_effect=AssertionError('No AI')):
        review = sa.short_review('exam', 'student')
        chosen = [q['pool_id'] for q in review['questions']]
        check(len(chosen) == 5 and len(set(chosen)) == 5, 'default size, unique questions')
        check(set(chosen[:3]) == {questions[i]['id'] for i in (0, 1, 3)}
              and review['questions'][0]['topic'] != review['questions'][1]['topic'], 'shaky topics in turn first')
        check(review['kind'] == 'review' and review['draw'] and review['sent_by'] is None, 'draw persistence metadata')
        replacement = sa.short_review('exam', 'student', n=1)
        check(len(replacement['questions']) == 3 and ss.get_test(review['id']) is None, 'clamp 3 and replace unstarted')
        sa.record_attempt('student', replacement['id'], [{'question_id': 'q1', 'status': 'right'}])
        largest = sa.short_review('exam', 'student', n=99)
        check(len(largest['questions']) == 15 and ss.get_test(replacement['id']) is not None, 'clamp 15, attempted review retained')
        check(len(sa.short_review_rows('student')) == 1, 'only unattempted review in My Day source')
        prior_day = ss.save_draw('exam', 'student', [u['id']], [], today=dt.date.today() - dt.timedelta(days=1), kind='review')
        sa.short_review('exam', 'student')
        check(ss.get_test(prior_day['id']) is None, 'unstarted review replaced across days')
        # Unseen, then wrong, then oldest seen when there are no shaky points.
        with mock.patch.object(sa, 'shaky_points', return_value=[]):
            for q in questions:
                ss.put_question_seen('student', q['id'], True, today=dt.date.today() - dt.timedelta(days=1))
            storage.study_question_seen_table.remove(storage.Query().question_id == questions[0]['id'])
            ss.put_question_seen('student', questions[3]['id'], False)
            order = sa.short_review('exam', 'student', 15)['questions']
            cell_ids = [q['pool_id'] for q in order if q['topic'] == 'Cells']
            check(cell_ids[:2] == [questions[0]['id'], questions[3]['id']], 'ordinary unseen before wrong before seen')
    seed()
    check(sa.short_review('exam', 'student') == {'status': 'empty', 'message': 'No questions are ready yet. Make a practice test first.'}, 'empty never builds')


def scenario_resend_cancels_kept_delivery():
    pool_fixture()
    with mock.patch.object(sa, 'deliver_short_reviews'):
        opened = sa.short_review('exam', 'student', sent_by='parent')
        ss.mark_review_opened(opened['id'])
        started = sa.short_review('exam', 'student', sent_by='parent')
        sa.record_attempt('student', started['id'], [{'question_id': 'q1', 'status': 'right'}])
        newest = sa.short_review('exam', 'student', sent_by='parent')
    check(ss.get_test(opened['id'])['delivery_pending'] is False, 'opened old review no duplicate DM')
    check(ss.get_test(started['id'])['delivery_pending'] is False, 'started old review no duplicate DM')
    check(newest['delivery_pending'] is True, 'new review still queued')


def scenario_visibility_delivery_and_brief():
    import main
    from services import family_digest as fd, agent_tools_v2 as tools
    u, m, points, questions = pool_fixture(6)
    settings = {'kid_quiet_start': '20:30', 'kid_quiet_end': '07:00'}
    quiet = dt.datetime.combine(dt.date.today(), dt.time(21)).astimezone()
    with mock.patch.object(storage, 'get_settings', return_value=settings), \
            mock.patch.object(sa, '_now', side_effect=lambda value=None: quiet if value is None else dt.datetime.fromisoformat(value).astimezone() if isinstance(value, str) else value.astimezone()), \
            mock.patch.object(tools, '_post_chat_message', return_value={'id': 'message'}) as post:
        review = sa.short_review('exam', 'student', sent_by='parent')
        check(post.call_count == 0 and ss.get_test(review['id'])['delivery_pending'], 'quiet hours defer DM durably')
        check(sa.short_review_rows('student')[0]['test_id'] == review['id'], 'My Day available during quiet hours')
        morning = quiet + dt.timedelta(hours=10)
        check(sa.deliver_short_reviews(morning) == 1, 'DM sent at quiet end')
        check(post.call_args.args[2] == '📝 Short review for Cell test (Science): 5 questions', 'DM wording and size')
        check(sa.deliver_short_reviews(morning) == 0 and post.call_count == 1, 'delivery once')
    parent = storage.get_member('parent')
    storage.add_kid_task(dict(id='sibling-exam', member_id='sibling', title='Spelling test', kind='test',
        status='open', due_date=(dt.date.today()+dt.timedelta(days=1)).isoformat()))
    parent['scope'] = {'sees_people': {'kind': 'chosen', 'ids': ['student']}}
    storage.members_table.update({'scope': parent['scope']}, storage.Query().id == 'parent')
    with mock.patch.object(storage, 'get_cached_schedule', return_value={'events': [], 'assignments': {}}):
        brief = fd.build_household_briefing(viewer=parent)
        check([r['member_id'] for r in brief['study']['tests']] == ['student'], 'only visible kids in brief')
        check(fd.build_household_briefing(viewer=storage.get_member('helper'))['study'] == {'lines': [], 'tests': []}, 'helpers get no study block')
        # Exercise real delivery, with an otherwise empty briefing.
        def only_study(*args, **kwargs):
            return dict(label='Tomorrow', lines=[], open_count=0, study=sa.test_eve_block(kwargs.get('viewer')))
        with mock.patch.object(fd, 'build_household_briefing', side_effect=only_study), \
                mock.patch.object(fd, 'build_drive_digests', return_value={'drivers': {}}), \
                mock.patch.object(tools, '_post_chat_message', return_value={'id': 'sent'}) as post:
            main._send_tomorrow_digests([])
        check(post.call_count == 1 and 'Tests coming up\n' in post.call_args.args[2], 'study-only briefing still sends')
        card = post.call_args.kwargs['card']
        check(card == {'kind': 'study_eve', 'tests': [{'task_id': 'exam', 'member_id': 'student',
              'label': 'Student · Cell test', 'action': 'review'}]}, 'compact chat card shape')
        storage.members_table.update({'scope': {}}, storage.Query().id == 'parent')
        with mock.patch.object(fd, 'build_household_briefing', side_effect=only_study), \
                mock.patch.object(fd, 'build_drive_digests', return_value={'drivers': {}}), \
                mock.patch.object(tools, '_post_chat_message', return_value={'id': 'sent'}) as post:
            main._send_tomorrow_digests([])
        check(any(r['action'] == 'pick_unit' for r in post.call_args.kwargs['card']['tests']), 'unlinked card picks unit')
        storage.update_kid_task('exam', {'status': 'done'})
        storage.update_kid_task('sibling-exam', {'status': 'done'})
        with mock.patch.object(fd, 'build_household_briefing', side_effect=only_study), \
                mock.patch.object(fd, 'build_drive_digests', return_value={'drivers': {}}), \
                mock.patch.object(tools, '_post_chat_message') as post:
            main._send_tomorrow_digests([])
        check(post.call_count == 0, 'no test and no other lines stays silent')


def scenario_settings():
    from fastapi.testclient import TestClient
    from models.schemas import Settings
    from services import settings_registry, auth
    import main
    check(Settings().study_eve_days_before == 1 and Settings().study_review_questions == 5, 'schema defaults')
    for key, default, low, high in [('study_eve_days_before', 1, 1, 7), ('study_review_questions', 5, 3, 15)]:
        e = next(e for e in settings_registry.ENTRIES if e['key'] == key)
        check(e['group'] == 'kids' and e['page'] == 'school' and e['anchor'] == 'study', 'registry placement')
        for value, expected in [(-1, low), (99, high), (None, default), ('bad', default)]:
            check(sa._study_setting({key: value}, key, default, low, high) == expected, 'setting clamp')
    with mock.patch.object(auth, 'enforcing', return_value=False), \
            mock.patch.object(storage, 'get_settings', return_value={}), \
            mock.patch.object(storage, 'update_settings') as save, \
            mock.patch.object(main, 'trigger_background_refresh'):
        response = TestClient(main.app).post('/api/settings', json={'study_eve_days_before': 99, 'study_review_questions': 1})
        check(response.status_code == 200, 'settings route dispatch')
        check(save.call_args.args[0]['study_eve_days_before'] == 7 and save.call_args.args[0]['study_review_questions'] == 3, 'persist clamped settings')


def scenario_review_lifecycle_and_latest():
    import main
    from fastapi.testclient import TestClient
    from services import auth, agent_tools_v2 as tools
    u, m, points, questions = pool_fixture()
    practice = sa.draw_practice_test('exam', 'student', rng=random.Random(71))
    sa.record_attempt('student', practice['id'], [{'question_id': 'q1', 'status': 'right'}])
    review = sa.short_review('exam', 'student')
    check(ss.latest_test('exam')['id'] == practice['id'], 'review cannot become latest practice')
    with mock.patch.object(auth, 'enforcing', return_value=False), \
            mock.patch.object(storage, 'get_member_by_token', side_effect=storage.get_member):
        client = TestClient(main.app)
        def get(path):
            response = client.get('/api/study/' + path, headers={'x-member-token': 'student'})
            check(response.status_code == 200, response.text)
            return response.json()
        check(get('tests/exam?member_id=student')['test_id'] == practice['id'], 'ordinary player skips newer review')
        unit = get(f'units/{u["id"]}?member_id=student')
        check(unit['tests'][0]['test_id'] == practice['id'] and unit['tests'][0]['last_attempt'], 'unit retains last practice')
        reply = tools.execute_tool('get_study_aids', {'test_name': 'Cell test'}, actor=storage.get_member('student'))
        check(all(q['prompt'] in reply['message'] for q in practice['questions']), 'Argyle reads full practice')
        # The same RNG would choose exactly the previous practice without the
        # no-repeat substitution. An intervening review must not hide it.
        storage.study_question_seen_table.truncate()
        next_draw = sa.draw_practice_test('exam', 'student', rng=random.Random(71))
        check({q['pool_id'] for q in next_draw['questions']} != {q['pool_id'] for q in practice['questions']}, 'no-repeat compares ordinary practice')
        get('tests/exam?member_id=student&test_id=' + review['id'])
        opened_at = ss.get_test(review['id']).get('opened_at')
        check(opened_at, 'exact player GET marks review opened')
        get('tests/exam?member_id=student&test_id=' + review['id'])
        check(ss.get_test(review['id'])['opened_at'] == opened_at, 'first-open timestamp stable')
        fresh = sa.short_review('exam', 'student')
        check(ss.get_test(review['id']) is not None, 'opened review retained on resend')
        # Self-drawn review starts from the POST result, with no GET.
        response = client.post(f'/api/study/tests/{fresh["id"]}/answer',
            json={'member_id': 'student', 'question_id': 'q1', 'given': 'cell'}, headers={'x-member-token': 'student'})
        check(response.status_code == 200 and response.json()['status'] == 'right', 'real first answer checked')
        check(ss.get_test(fresh['id']).get('opened_at'), 'first answer protects self-started review')
        newest = sa.short_review('exam', 'student')
        check(ss.get_test(fresh['id']) is not None, 'answered review retained')
        finished = client.post(f'/api/study/tests/{fresh["id"]}/finish',
            json={'member_id': 'student', 'results': [{'question_id': 'q1', 'status': 'right'}]},
            headers={'x-member-token': 'student'})
        check(finished.status_code == 200 and ss.list_attempts('student', fresh['id']), 'kid can finish after parent resends')
        ss.save_pending('student', 'question', 'guess', test_id=newest['id'], question_id='q1')
        replacement = sa.short_review('exam', 'student')
        check(ss.get_test(newest['id']) and ss.list_pending('student', newest['id']), 'pending-only review and answers retained')
        check([r['test_id'] for r in sa.short_review_rows('student')] == [replacement['id']], 'only newest unattempted row per task')
        check(sa.short_review_rows('student')[0]['label'] == 'Short review: Cell test, 5 questions', 'review label names test')
        sa.record_attempt('student', review['id'], [{'question_id': 'q1', 'status': 'right'}])
        check(sa.test_eve_rows(member_ids=['student'])[0]['practice']['count'] == 3, 'review attempts count as test-eve practice')
    # A review alone must not trigger the digest's Practice test ready news.
    ss.delete_test(practice['id'])
    ss.delete_test(next_draw['id'])
    check(ss.latest_test('exam') is not None, 'older legacy practice remains')
    for test in ss.list_tests('exam'):
        if test.get('kind') != 'review':
            ss.delete_test(test['id'])
    check(ss.latest_test('exam') is None, 'reviews-only latest is empty')
    check('Practice test ready' not in (main._kid_study_news('student') or ''), 'kid digest does not announce review as practice')
    storage.update_kid_task('exam', {'due_date': (dt.date.today() - dt.timedelta(days=1)).isoformat()})
    check(sa.short_review_rows('student') == [], 'past tests disappear from review rows')
    for fields in ({'status': 'open'}, {'status': 'done', 'due_date': dt.date.today().isoformat()}):
        storage.update_kid_task('exam', fields)
        try:
            sa.short_review('exam', 'student')
        except ValueError as exc:
            check('done or its date has passed' in str(exc), 'stale review reason')
        else:
            raise AssertionError('stale test review accepted')


def scenario_pending_delivery_failures():
    from services import agent_tools_v2 as tools
    pool_fixture(6)
    review = sa.short_review('exam', 'student')
    # False and missing delivery flags, plus an unrelated true-flagged row,
    # are not queue entries.
    sent = ss.save_draw('exam', 'student', [], [], kind='review')
    ss.update_review_delivery(sent['id'], {'delivery_pending': False})
    ordinary = ss.save_draw('exam', 'student', [], [])
    ss.update_review_delivery(ordinary['id'], {'delivery_pending': True})
    ss.update_review_delivery(review['id'], {'delivery_pending': True})
    check([r['id'] for r in ss.list_pending_reviews()] == [review['id']], 'queue queries true review rows only')
    midday = dt.datetime.combine(dt.date.today(), dt.time(12)).astimezone()
    with mock.patch.object(storage, 'get_settings', return_value={}), \
            mock.patch.object(ss, 'list_tests', side_effect=AssertionError('push must not scan test history')):
        for effect, result in [(RuntimeError('offline'), None), (None, None)]:
            with mock.patch.object(tools, '_post_chat_message', side_effect=effect, return_value=result), \
                    mock.patch.object(sa.logger, 'warning') as warning:
                check(sa.deliver_short_reviews(midday) == 0, 'failed post not counted')
                check(ss.get_test(review['id'])['delivery_pending'] is True, 'failed post stays pending')
                check(warning.call_count == 1, 'failed post logged')
        with mock.patch.object(tools, '_post_chat_message', return_value={'id': 'ok'}):
            check(sa.deliver_short_reviews(midday) == 1, 'pending post retried successfully')


def scenario_briefing_isolation():
    import main
    from services import family_digest as fd, agent_tools_v2 as tools
    pool_fixture(6)
    for mid, child, driver in [('parent', 'student', 'd1'), ('parent2', 'sibling', 'd2')]:
        scope = {'sees_people': {'kind': 'chosen', 'ids': [child]}}
        if mid == 'parent':
            storage.members_table.update({'scope': scope, 'driver_id': driver}, storage.Query().id == mid)
        else:
            storage.add_member(dict(id=mid, name='Second', role='parent', scope=scope, driver_id=driver))
    storage.add_kid_task(dict(id='sibling-exam', member_id='sibling', title='Spelling test', kind='test',
        status='open', due_date=(dt.date.today()+dt.timedelta(days=1)).isoformat()))
    tomorrow = dt.date.today() + dt.timedelta(days=1)
    schedule = {'events': [dict(id='event', title='Invented outing', start=tomorrow.isoformat()+'T16:00:00')], 'assignments': {}}
    with mock.patch.object(storage, 'get_cached_schedule', return_value=schedule):
        first = fd.build_household_briefing(viewer=storage.get_member('parent'))
        second = fd.build_household_briefing(viewer=storage.get_member('parent2'))
        check(first['lines'] and first['lines'] == second['lines'], 'household lines identical across scopes')
        check((first['label'], first['open_count']) == (second['label'], second['open_count']), 'household title inputs identical')
        check(first['study']['tests'][0]['member_id'] == 'student' and second['study']['tests'][0]['member_id'] == 'sibling', 'study blocks respect separate scopes')
        with mock.patch.object(sa, 'test_eve_block', side_effect=RuntimeError('bad study row')), \
                mock.patch.object(fd.logger, 'warning') as warning:
            degraded = fd.build_household_briefing(viewer=storage.get_member('parent'))
            check(degraded['lines'] == first['lines'] and degraded['study'] == {'lines': [], 'tests': []}, 'study failure preserves household brief')
            check(warning.call_count == 1, 'study fallback logged')
            check(fd.build_household_briefing()['study'] == {'lines': [], 'tests': []}, 'no-viewer study block empty')
            check(warning.call_count == 1, 'no-viewer does not query study')
        digest = dict(date=tomorrow.isoformat(), label='Tomorrow', drivers={
            'd1': dict(title='Driver fallback', lines=['Drive tomorrow'], count=1)})
        with mock.patch.object(fd, 'build_drive_digests', return_value=digest), \
                mock.patch.object(tools, '_post_chat_message', return_value={'id': 'sent'}) as post:
            main._send_tomorrow_digests([])
        bodies = [c.args[2] for c in post.call_args_list]
        check(bodies[0].split('\n')[0] == bodies[1].split('\n')[0], 'actual sent household titles identical')
        def fail_first(*args, **kwargs):
            if kwargs['viewer']['id'] == 'parent':
                raise RuntimeError('first parent failure')
            return second
        with mock.patch.object(fd, 'build_drive_digests', return_value=digest), \
                mock.patch.object(fd, 'build_household_briefing', side_effect=fail_first), \
                mock.patch.object(tools, '_post_chat_message', return_value={'id': 'sent'}) as post:
            main._send_tomorrow_digests([])
        bodies = [c.args[2] for c in post.call_args_list]
        check(len(bodies) == 2 and any('Tests coming up' in body for body in bodies), 'later parent still receives household brief')
        check(any(body.startswith('Driver fallback\n') for body in bodies), 'failed parent receives per-driver fallback')


def scenario_window_and_states():
    u, m, card, test, _ = seed()
    today = dt.date.today()
    for offset in (-1, 0, 1, 7, 8):
        storage.add_kid_task(dict(id=f'edge{offset}', member_id='student', kind='test',
            title='Spelling', status='open', due_date=(today + dt.timedelta(days=offset)).isoformat()))
    storage.add_kid_task(dict(id='done', member_id='student', kind='test', title='Done',
        status='done', due_date=(today + dt.timedelta(days=1)).isoformat()))
    rows = sa.test_eve_rows(today, 1, ['student'])
    check({r['task_id'] for r in rows} == {'exam', 'edge1'}, 'one-day inclusive window')
    rows = sa.test_eve_rows(today, 7, ['student'])
    check({r['task_id'] for r in rows} == {'exam', 'edge1', 'edge7'}, 'seven-day inclusive window')
    exam = next(r for r in rows if r['task_id'] == 'exam')
    check(exam['ready'] == 'no_practice' and exam['cards']['total'] == 1, 'linked, unattempted')
    check(next(r for r in rows if r['task_id'] == 'edge1')['ready'] == 'no_aids', 'unlinked')
    sa.record_attempt('student', test['id'], [{'question_id': 'q1', 'status': 'right'}])
    exam = next(r for r in sa.test_eve_rows(today, 1, ['student']) if r['task_id'] == 'exam')
    check(exam['ready'] == 'solid', 'attempted and no shaky points')


if __name__ == '__main__':
    scenario_resend_cancels_kept_delivery()
    scenario_review_lifecycle_and_latest()
    scenario_pending_delivery_failures()
    scenario_briefing_isolation()
    scenario_window_and_states()
    scenario_lines()
    scenario_shaky_and_pending()
    scenario_short_reviews()
    scenario_visibility_delivery_and_brief()
    scenario_settings()
    print('PASS test-eve builders and delivery')
