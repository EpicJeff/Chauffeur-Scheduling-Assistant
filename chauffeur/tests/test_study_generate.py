"""Study generation contracts: real isolated storage, mocked model pool only."""
import ast
import asyncio
import datetime as dt
import json
from pathlib import Path
from types import SimpleNamespace
import uuid
from unittest import mock

from harness import check
from models.schemas import Settings
from services import model_pools, settings_registry, storage, study_aids as sa, study_store as ss


TODAY = dt.date(2026, 12, 1)
NOW = dt.datetime(2026, 12, 1, 12).astimezone()
ANSWER = {'kind': 'term', 'correct': 'cell', 'why': 'Cells make up living things.'}
TABLES = ('units', 'materials', 'sections', 'cards', 'reviews', 'tests', 'attempts', 'test_units')


def reset():
    with storage.db_lock:
        for name in TABLES:
            getattr(storage, f'study_{name}_table').truncate()
        storage.kid_tasks_table.truncate()
        storage.set_app_state('study_calls', None)
        storage.set_app_state('study_daily_run', None)


def unit(member='student-a'):
    return ss.create_unit(member, 'course_42', 'Cells')


def material(u, position=1, text='Cells have membranes.', today=TODAY, **meta):
    return ss.upsert_canvas_material(
        u['id'], u['member_id'], str(position), type='Page', title=f'Lesson {position}',
        position=position, text=text, canvas_updated=None, readable=True, today=today,
        meta=meta)[0]


def task(u, days=3, content_id=123):
    row = dict(id=uuid.uuid4().hex, member_id=u['member_id'], title='Cell test',
               due_date=(TODAY + dt.timedelta(days=days)).isoformat(), status='open', kind='test',
               course_key='course_42', url=f'/courses/42/quizzes/{content_id}')
    storage.add_kid_task(row)
    return row


def output(m, fronts=('What is a cell?',)):
    return {'sections': [{'material_ids': [m['id']], 'heading': 'Cells', 'bullets': ['Cells have membranes.']}],
            'cards': [dict(material_id=m['id'], front=f, answer=ANSWER) for f in fronts]}


def questions(m, n=10):
    return {'questions': [dict(prompt=f'Question {i}?', material_id=m['id'], answer=ANSWER)
                          for i in range(n)]}


def update(u, **kw):
    return sa.update_unit(u['id'], now=NOW, settings={}, **kw)


def scenario_update_and_grow():
    reset()
    u = unit()
    with mock.patch.object(model_pools, 'call_pool_json') as pool:
        check(update(u) == dict(status='nothing new', retry_at=None, sections=0, cards=0), 'nothing new')
        check(not pool.called, 'quiet unit makes no call')
    a, b = material(u), material(u, 2)
    raw = output(a, ('Keep?', 'Old?', 'Child hidden?'))
    raw['cards'] += output(b)['cards']
    with mock.patch.object(model_pools, 'call_pool_json', return_value=raw) as pool:
        row = update(u)
        check(row == dict(status='updated', retry_at=None, sections=1, cards=4), 'first write counts')
        call = pool.call_args
        check(call.args[0:2] == ('heavy', '') and call.kwargs == dict(
            background=True, workflow='study_unit', strict_json=True, timeout_s=90, settings={}), 'pool contract')
    old = ss.list_cards(u['id'])
    section = ss.list_sections(u['id'])[0]
    check(all(ss.get_material(m['id'])['digested_hash'] == m['text_hash'] for m in (a, b)), 'marked digested')
    ss.set_card_hidden(old[2]['id'], True)
    a = ss.update_material(a['id'], {'text': 'Changed cell lesson.'})
    raw = output(a, ('  KEEP?!  ', 'Child hidden?', 'New?'))
    with mock.patch.object(model_pools, 'call_pool_json', return_value=raw) as pool:
        row = update(u)
        sent = json.loads(pool.call_args.args[3])
        check(sent['existing_sections'] == ['Cells'] and len(sent['existing_card_fronts']) == 4, 'existing context sent')
    cards = ss.list_cards(u['id'])
    check(row['cards'] == 1 and len(cards) == 5, 'only one new card')
    check(cards[0] == old[0] and cards[3] == old[3], 'matching ids and other material unchanged')
    check(cards[1]['hidden'] and cards[2]['hidden'], 'unmatched hidden and child hide preserved')
    check(ss.list_sections(u['id'])[0]['id'] == section['id'], 'section id preserved')
    with mock.patch.object(model_pools, 'call_pool_json') as pool:
        check(update(u)['status'] == 'nothing new' and not pool.called, 'digested materials skip')


def scenario_input_budget_and_filters():
    reset()
    u = unit()
    a, b = material(u, text='a' * 20000), material(u, 2, 'b' * 20000)
    hidden, unread, empty = material(u, 3), material(u, 4), material(u, 5, '')
    ss.update_material(hidden['id'], {'hidden': True})
    ss.upsert_canvas_material(u['id'], u['member_id'], '4', type='Page', title='Unread',
                             position=4, text=unread['text'], canvas_updated=None, readable=False)
    with mock.patch.object(model_pools, 'call_pool_json', return_value={}) as pool:
        update(u)
        sent = json.loads(pool.call_args.args[3])['materials']
        check([m['id'] for m in sent] == [a['id']] and len(sent[0]['text']) == 20000, 'whole inputs only')
    check(ss.get_material(a['id'])['digested_hash'] == a['text_hash']
          and ss.get_material(b['id'])['digested_hash'] is None, 'remainder waits')
    reset()
    u = unit()
    a = material(u, text='x' * 40000)
    with mock.patch.object(model_pools, 'call_pool_json', return_value={}) as pool:
        update(u)
        check(len(json.loads(pool.call_args.args[3])['materials'][0]['text']) == 30000, 'oversize first cut')
    check(ss.get_material(a['id'])['digested_hash'] == a['text_hash'], 'cut input marked')


def scenario_sanitizers_and_caps():
    reset()
    u = unit()
    m = material(u)
    raw = output(m, tuple(f'Card {i}' for i in range(12)))
    raw['cards'][:0] = [None, [], dict(material_id=m['id'], front='No answer'),
                       dict(material_id='unknown', front='Unknown', answer=ANSWER),
                       dict(material_id=[], front='Malformed', answer=ANSWER),
                       dict(material_id=m['id'], front='Explain', answer=dict(kind='explain', correct='Cell'))]
    raw['sections'] += [None, dict(material_ids=[m['id']], heading='x' * 121, bullets=['x']),
                        dict(material_ids=[m['id']], heading='x', bullets=['x' * 301]),
                        dict(material_ids=[m['id']], heading='x', bullets=['x'] * 13),
                        dict(material_ids=['unknown'], heading='x', bullets=['x']),
                        dict(material_ids=[m['id']], heading='x', bullets=[])]
    cleaned = sa.sanitize_unit_output(raw, [m['id']])
    check(len(cleaned['cards']) == 8 and len(cleaned['sections']) == 1, 'bad shapes dropped and 8 per material')
    check(sa.sanitize_unit_output([], [m['id']]) == dict(sections=[], cards=[]), 'bad top shape')
    for i in range(119):
        ss.add_card(u['id'], None, f'Existing {i}', ANSWER)
    ss.set_card_hidden(ss.list_cards(u['id'])[0]['id'], True)
    with mock.patch.object(model_pools, 'call_pool_json', return_value=raw):
        check(update(u)['cards'] == 1 and len(ss.list_cards(u['id'])) == 120, 'hidden included in 120 cap')
    q = questions(m, 20)
    q['questions'][:0] = [None, dict(prompt='bad', material_id=m['id']),
                         dict(prompt='x' * 601, material_id=m['id'], answer=ANSWER),
                         dict(prompt='bad', material_id='unknown', answer=ANSWER)]
    clean = sa.sanitize_test_output(q, [m['id']])
    check(len(clean) == 15 and [r['id'] for r in clean] == [f'q{i}' for i in range(1, 16)], 'question bounds and ids')


def scenario_stored_front_stays_stable():
    reset()
    u = unit()
    m = material(u)
    front = 'Long front ' * 30
    with mock.patch.object(model_pools, 'call_pool_json', return_value=output(m, (front,))):
        update(u)
        card = ss.list_cards(u['id'])[0]
        ss.update_material(m['id'], {'text': 'Changed'})
        update(u)
    check(ss.list_cards(u['id']) == [card], 'front truncated by storage still keeps its id on regeneration')


def scenario_daily_call_cap_and_failures():
    reset()
    u = unit()
    m = material(u)
    with mock.patch.object(model_pools, 'call_pool_json', return_value={'error': 'wire failure'}) as pool:
        for _ in range(6):
            check(update(u)['status'] == 'waiting', 'wire failures wait and count')
        check(storage.get_app_state('study_calls') == dict(date=TODAY.isoformat(), count=6), 'default cap')
        row = update(u)
        check(pool.call_count == 6 and dt.datetime.fromisoformat(row['retry_at']).date() == TODAY + dt.timedelta(days=1), '7th refused until midnight')
        check(ss.get_unit(u['id'])['status_line'] == 'Updating, next try at tomorrow', 'cap status line')
        check(update(u, foreground=True)['status'] == 'waiting' and pool.call_count == 7, 'foreground ignores cap')
        check(storage.get_app_state('study_calls')['count'] == 6, 'foreground does not count')
        sa.update_unit(u['id'], now=NOW + dt.timedelta(days=1), settings={})
        check(pool.call_count == 8 and storage.get_app_state('study_calls')['count'] == 1, 'new day resets')
    reset()
    u = unit()
    m = material(u)
    retry = (NOW + dt.timedelta(hours=1)).isoformat()
    with mock.patch.object(model_pools, 'call_pool_json', return_value={'deferred': True, 'retry_at': retry}):
        check(update(u) == dict(status='waiting', retry_at=retry, sections=0, cards=0), 'deferral forwarded')
    check(not (storage.get_app_state('study_calls') or {}).get('count') and ss.get_material(m['id'])['digested_hash'] is None, 'deferred neither counts nor marks')
    check(ss.get_unit(u['id'])['status_line'] == 'Updating, next try at 1:00 pm', 'retry local clock')
    with mock.patch.object(model_pools, 'call_pool_json', side_effect=RuntimeError('wire')):
        check(update(u)['status'] == 'waiting' and storage.get_app_state('study_calls')['count'] == 1, 'exceptions count and wait')
    with mock.patch.object(model_pools, 'call_pool_json', return_value=output(m)):
        check(update(u)['status'] == 'updated' and ss.get_unit(u['id'])['status_line'] == '', 'success clears status')


def scenario_practice_tests():
    reset()
    u = unit()
    t = task(u)
    with mock.patch.object(model_pools, 'call_pool_json') as pool:
        check(sa.build_practice_test(t['id'], now=NOW, settings={}) == dict(status='none', retry_at=None) and not pool.called, 'unlinked none')
    m = material(u, content_id=123, completed=True)
    material(u, 2, 'DO NOT SEND COMING UP', drip=True, unlock_at='2999-01-01T00:00:00Z')
    with mock.patch.object(model_pools, 'call_pool_json', return_value=questions(m)) as pool:
        saved = sa.build_practice_test(t['id'], now=NOW, settings={})
        check(saved == ss.latest_test(t['id']) and len(saved['questions']) == 10, 'saved practice test')
        check('DO NOT SEND COMING UP' not in pool.call_args.args[3], 'only taught sent')
        check(pool.call_args.kwargs['workflow'] == 'study_test', 'test workflow')
        check(sa.build_practice_test(t['id'], now=NOW + dt.timedelta(days=1), settings={}) == saved and pool.call_count == 1, 'same hash no call')
        m = ss.update_material(m['id'], {'text': 'Changed lesson'})
        check(sa.build_practice_test(t['id'], now=NOW, settings={}) == saved and pool.call_count == 1, 'changed today background keeps')
        rebuilt = sa.build_practice_test(t['id'], foreground=True, now=NOW, settings={})
        check(rebuilt['id'] != saved['id'] and pool.call_count == 2 and not pool.call_args.kwargs['background'], 'foreground rebuilds')
    ss.update_material(m['id'], {'text': 'Another lesson'})
    with mock.patch.object(model_pools, 'call_pool_json', return_value=questions(m, 4)):
        check(sa.build_practice_test(t['id'], foreground=True, now=NOW, settings={}) == dict(status='waiting', retry_at=None), 'under five waits')
        check(ss.latest_test(t['id']) == rebuilt, 'under five saves nothing')
    with mock.patch.object(model_pools, 'call_pool_json', return_value={'deferred': True, 'retry_at': '2026-12-02T00:00:00'}):
        row = sa.build_practice_test(t['id'], foreground=True, now=NOW, settings={})
        check(row['status'] == 'waiting' and row['retry_at'] == '2026-12-02T00:00:00', 'test deferral')


def scenario_practice_input_budget_and_empty_taught():
    reset()
    a, b = unit(), unit()
    t = task(a)
    sa.set_test_units(t['id'], [a['id'], b['id']])
    material(a, text='NOT TAUGHT', drip=True, unlock_at='2999-01-01T00:00:00Z')
    with mock.patch.object(model_pools, 'call_pool_json') as pool:
        check(sa.build_practice_test(t['id'], now=NOW, settings={})['status'] == 'none'
              and not pool.called, 'linked but no taught material')
    first = material(b, 2, 'a' * 20000)
    last = material(b, 3, 'b' * 20000)
    with mock.patch.object(model_pools, 'call_pool_json', return_value=questions(first)) as pool:
        sa.build_practice_test(t['id'], now=NOW, settings={})
        sent = json.loads(pool.call_args.args[3])['materials']
        check([m['id'] for m in sent] == [first['id'], last['id']]
              and [len(m['text']) for m in sent] == [20000, 10000], 'test budget cuts last material')
    ss.update_material(first['id'], {'text': 'Changed'})
    with mock.patch.object(model_pools, 'call_pool_json', return_value=['bad']):
        check(sa.build_practice_test(t['id'], foreground=True, now=NOW, settings={}) ==
              dict(status='waiting', retry_at=None), 'nonobject pool reply waits')


def scenario_daily_run():
    reset()
    u = unit()
    m = material(u, content_id=123)
    near, far = task(u), task(u, 10)
    with mock.patch.object(storage, 'get_all_members', return_value=[dict(id=u['member_id'])]), \
            mock.patch.object(model_pools, 'call_pool_json', side_effect=[questions(m), output(m)]) as pool:
        counts = sa.run_daily(NOW, settings={})
        check(pool.call_count == 2 and counts['tests'] == 1 and counts['units'] == 1, 'daily builds test and unit')
        check(ss.latest_test(near['id']) is not None and ss.latest_test(far['id']) is None, '7-day window')
        check(ss.get_test_units(far['id']) == [dict(unit_id=u['id'], by_hand=False)], 'far test links persisted')
        with mock.patch.object(storage, 'get_settings', side_effect=AssertionError('settings read')):
            sa.run_daily(NOW)
        check(pool.call_count == 2 and storage.get_app_state('study_daily_run') == TODAY.isoformat(), 'once a day')
    for reply, cap, expected in [({'deferred': True, 'retry_at': None}, 6, 1),
                                 ({'error': 'wire'}, 1, 1)]:
        reset()
        u, other = unit(), unit('student-b')
        material(u)
        material(other)
        with mock.patch.object(storage, 'get_all_members', return_value=[dict(id=u['member_id']), dict(id=other['member_id'])]), \
                mock.patch.object(model_pools, 'call_pool_json', return_value=reply) as pool:
            sa.run_daily(NOW, settings={'study_daily_calls': cap})
            check(pool.call_count == expected and storage.get_app_state('study_daily_run') == TODAY.isoformat(), 'whole pass stops and marked')
    reset()
    with mock.patch.object(storage, 'get_all_members', side_effect=AssertionError('disabled scan')):
        sa.run_daily(NOW, settings={'study_daily_calls': 0})
    check(storage.get_app_state('study_daily_run') is None, 'disabled not marked')


def scenario_daily_priority_and_stops():
    reset()
    plain_new, plain_old, far, later, soon = [unit() for _ in range(5)]
    materials = [material(u, today=date, content_id=cid) for u, date, cid in
                 [(plain_new, '2026-11-30', 1), (plain_old, '2026-11-10', 2),
                  (far, '2026-12-01', 3), (later, '2026-12-01', 4), (soon, '2026-12-01', 5)]]
    # Add the less urgent test first: task insertion order must not win.
    task(far, 10, 3)
    task(later, 3, 4)
    task(soon, 1, 5)
    calls = []

    def answer_pool(*args, **kwargs):
        payload = json.loads(args[3])
        mid = payload['materials'][0]['id']
        calls.append((kwargs['workflow'], mid))
        m = next(m for m in materials if m['id'] == mid)
        return questions(m) if kwargs['workflow'] == 'study_test' else output(m)

    with mock.patch.object(storage, 'get_all_members', return_value=[dict(id=soon['member_id'])]), \
            mock.patch.object(model_pools, 'call_pool_json', side_effect=answer_pool):
        counts = sa.run_daily(NOW, settings={'study_daily_calls': 30})
    check(counts == dict(tests=2, units=5), 'all eligible work built')
    check(calls == [('study_test', materials[i]['id']) for i in (4, 3)] +
          [('study_unit', materials[i]['id']) for i in (4, 3, 2, 1, 0)], 'tests soonest; units test urgency then oldest pending')
    for reply in ({'deferred': True, 'retry_at': None}, {'error': 'wire'}):
        reset()
        u = unit()
        material(u, content_id=123)
        task(u)
        other = unit('student-b')
        material(other)
        with mock.patch.object(storage, 'get_all_members', return_value=[dict(id=u['member_id']), dict(id=other['member_id'])]), \
                mock.patch.object(model_pools, 'call_pool_json', return_value=reply) as pool:
            sa.run_daily(NOW, settings={'study_daily_calls': 2})
            check(pool.call_count == (1 if reply.get('deferred') else 2), 'practice deferral stops; wire failure continues to cap')


def scenario_poll_loop_hook():
    """Execute the actual loop function without importing main's live startup."""
    import services
    path = Path(__file__).resolve().parents[1] / 'main.py'
    node = next(n for n in ast.parse(path.read_text(encoding='utf-8')).body
                if isinstance(n, ast.AsyncFunctionDef) and n.name == 'poll_schedule')
    namespace = dict(asyncio=asyncio, trigger_background_refresh=mock.Mock(),
                     refresh_trips_snapshot=mock.Mock(), print=mock.Mock())
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), 'exec'), namespace)

    async def direct_thread(fn):
        return fn()

    async def stop(seconds):
        check(seconds == 300, '300-second loop')
        raise asyncio.CancelledError

    for failure in (False, True):
        reset()
        namespace['print'].reset_mock()
        with mock.patch.object(services, 'program_lessons', SimpleNamespace(generate_due=mock.Mock()), create=True), \
                mock.patch.object(asyncio, 'to_thread', side_effect=direct_thread), \
                mock.patch.object(asyncio, 'sleep', side_effect=stop), \
                mock.patch.object(storage, 'get_all_members', return_value=[]), \
                mock.patch.object(sa, 'run_daily', side_effect=RuntimeError('study failed') if failure else sa.run_daily) as daily:
            try:
                asyncio.run(namespace['poll_schedule']())
            except asyncio.CancelledError:
                pass
            daily.assert_called_once_with()
            if failure:
                namespace['print'].assert_called_once_with('Study generation sweep error: study failed')
            else:
                check(storage.get_app_state('study_daily_run') is not None, 'hook ran actual daily entry point')


def scenario_settings():
    check(Settings().study_daily_calls == 6, 'schema default')
    entry = next(e for e in settings_registry.ENTRIES if e['key'] == 'study_daily_calls')
    check(entry['group'] == 'kids' and entry['label'] == 'Study aid AI calls per day', 'registry')
    check(settings_registry.audit() == {'missing': [], 'stale': []}, 'registry audit')
    for value, expected in [(None, 6), ('bad', 6), ([], 6), (True, 6), (4.5, 6),
                            (-5, 0), (99, 30), ('4', 4)]:
        reset()
        u = unit()
        material(u)
        storage.set_app_state('study_calls', dict(date=TODAY.isoformat(), count=max(0, expected - 1)))
        with mock.patch.object(model_pools, 'call_pool_json', return_value={'error': 'wire'}) as pool:
            for _ in range(2):
                sa.update_unit(u['id'], now=NOW, settings={'study_daily_calls': value})
            check(pool.call_count == (0 if expected == 0 else 1), 'clamped setting')


SCENARIOS = [scenario_update_and_grow, scenario_input_budget_and_filters, scenario_sanitizers_and_caps,
             scenario_stored_front_stays_stable,
             scenario_daily_call_cap_and_failures, scenario_practice_tests,
             scenario_practice_input_budget_and_empty_taught, scenario_daily_run,
             scenario_daily_priority_and_stops, scenario_poll_loop_hook, scenario_settings]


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
