"""Test-eve builders and delivery, isolated storage and no model calls."""
import datetime as dt
from unittest import mock

from test_study_routes import seed, pool_fixture
from harness import check
from services import storage, study_store as ss, study_aids as sa


def scenario_lines():
    row = dict(member={'name': 'Sam'}, course='Science', test_title='Chapter 3', due_date='2026-12-10',
               ready='shaky', shaky=['cell walls', 'photosynthesis'], cards={'known': 12, 'total': 40},
               practice={'last': {'right': 11, 'total': 14, 'taken_at': '2026-12-08T12:00:00'}})
    check(sa.test_eve_line(row) == 'Sam · Science test Thu: practice 11/14 (Tue), shaky on cell walls, photosynthesis', 'shaky line')
    row.update(ready='no_practice', practice={'last': None})
    check(sa.test_eve_line(row) == 'Sam · Science test Thu: no practice yet, 12 of 40 cards known', 'unattempted line')
    row.update(ready='solid', practice={'last': {'right': 14, 'total': 14, 'taken_at': '2026-12-09T12:00:00'}})
    check(sa.test_eve_line(row) == 'Sam · Science test Thu: ready, practice 14/14 (Wed)', 'solid line')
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
        check(ss.get_test(prior_day['id']) is not None, 'other-day review retained')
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
        check(post.call_args.args[2] == '📝 Short review for Science: 5 questions', 'DM wording and size')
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
              'label': brief['study']['lines'][0], 'action': 'review'}]}, 'exact chat card shape')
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
    scenario_window_and_states()
    scenario_lines()
    scenario_shaky_and_pending()
    scenario_short_reviews()
    scenario_visibility_delivery_and_brief()
    scenario_settings()
    print('PASS test-eve builders and delivery')
