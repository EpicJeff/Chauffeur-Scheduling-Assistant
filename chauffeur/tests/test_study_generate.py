"""Study generation contracts: real isolated storage, mocked model pool only."""
import ast
import asyncio
from contextlib import nullcontext
import datetime as dt
import json
from pathlib import Path
import re
import subprocess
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
        check(call.args[0:2] == ('heavy', 'test-provider-key') and call.kwargs == dict(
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
        check(sent['existing_sections'] == ['Cells'] and len(sent['unchanged_card_fronts']) == 1
              and len(sent['changed_material_cards'][a['id']]) == 3, 'existing context sent')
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
    check(ss.get_material(a['id'])['digested_hash'] is None
          and ss.get_material(a['id'])['chunk_at'] == 30000, 'cut input waits for remaining text')


def scenario_chunks_and_corrected_answer():
    reset()
    u = unit()
    m = material(u, text='a' * 30000 + 'b' * 15000)
    first = output(m, ('First?',))
    first['cards'][0]['answer'] = dict(kind='number', correct='41', value=41)
    with mock.patch.object(model_pools, 'call_pool_json', side_effect=[
            first, output(m, ('Second?',))]) as pool:
        update(u)
        check(ss.get_material(m['id'])['digested_hash'] is None, 'first chunk not digested')
        update(u)
        check(json.loads(pool.call_args.args[3])['materials'][0]['text'] == 'b' * 15000, 'second chunk is remainder')
    check([c['front'] for c in ss.list_cards(u['id'])] == ['First?', 'Second?'], 'earlier chunk cards kept')
    check(ss.get_material(m['id'])['digested_hash'] == m['text_hash']
          and ss.get_material(m['id'])['chunk_at'] == 0, 'last chunk completes hash')
    old = ss.list_cards(u['id'])[0]
    check(sa.study_check.check(old['front'], old['answer'], '41')['status'] == 'right', 'old numeric key before correction')
    ss.set_card_hidden(old['id'], True)
    sa.record_card(u['member_id'], old['id'], 'right', TODAY)
    review = ss.get_review(u['member_id'], old['id'])
    m = ss.update_material(m['id'], {'text': 'c' * 30000 + 'd' * 15000})
    corrected = output(m, ('First?',))
    corrected['cards'][0]['answer'] = dict(kind='number', correct='42', value=42)
    with mock.patch.object(model_pools, 'call_pool_json', side_effect=[corrected, output(m, ('Third?',))]):
        update(u)
        check(not ss.list_cards(u['id'])[1]['hidden'], 'old cards wait until last chunk')
        update(u)
    card = ss.get_card(old['id'])
    check(card['id'] == old['id'] and card['seq'] == old['seq'] and card['hidden'], 'identity and hidden state kept')
    check(ss.get_review(u['member_id'], old['id']) == review, 'review unchanged by correction')
    check(sa.study_check.check(card['front'], card['answer'], '42')['status'] == 'right'
          and sa.study_check.check(card['front'], card['answer'], '41')['status'] == 'wrong', 'real checker uses corrected key')
    check(ss.list_cards(u['id'])[1]['hidden'], 'unmatched old card hidden after last chunk')
    check(not ss.get_material(m['id'])['meta'].get('kept_cards'), 'chunk keep metadata cleared')


def scenario_daily_two_unit_failure():
    reset()
    units = [unit(), unit()]
    for u in units:
        material(u)
    with mock.patch.object(storage, 'get_all_members', return_value=[dict(id=units[0]['member_id'])]), \
            mock.patch.object(model_pools, 'call_pool_json', return_value={'error': 'wire'}) as pool:
        check(sa.run_daily(NOW, settings={}) == dict(tests=0, units=0), 'failure updates no unit')
        check(pool.call_count == 1 and storage.get_app_state('study_calls')['count'] == 1, 'failure stops and counts')
    check(ss.get_unit(units[0]['id'])['status_line'] and not ss.get_unit(units[1]['id'])['status_line'], 'second unit untouched')


def scenario_chunk_restart_and_refresh():
    reset()
    u = unit()
    m = material(u, text='a' * 30000 + 'b' * 15000)
    with mock.patch.object(model_pools, 'call_pool_json', return_value=output(m)):
        update(u)
    partial = ss.get_material(m['id'])
    same = material(u, text=m['text'], completed=True)
    check(same['chunk_at'] == 30000 and same['meta']['kept_cards'] == partial['meta']['kept_cards'], 'refresh retains chunk keep ids')
    changed = ss.update_material(m['id'], {'text': 'c' * 30000 + 'd' * 15000})
    with mock.patch.object(model_pools, 'call_pool_json', return_value=output(m)) as pool:
        update(u)
        check(json.loads(pool.call_args.args[3])['materials'][0]['text'] == 'c' * 30000, 'changed hash restarts at zero')
    before = ss.get_material(m['id'])
    with mock.patch.object(model_pools, 'call_pool_json', return_value={'error': 'wire'}):
        update(u)
    check(ss.get_material(m['id']) == before, 'failed chunk advances nothing')
    final = output(m, ('Final?',))
    final['sections'][0]['bullets'] = ['The last chunk.']
    with mock.patch.object(model_pools, 'call_pool_json', return_value=final):
        update(u)
    check(ss.get_material(m['id'])['digested_hash'] == changed['text_hash'], 'new hash finishes')
    check(ss.list_sections(u['id'])[0]['bullets'] == ['Cells have membranes.', 'The last chunk.'], 'earlier chunk sheet survives')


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
            check(pool.call_count == 1, 'practice deferral and provider failure stop the pass')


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


def scenario_epoch_deferral():
    reset()
    u = unit()
    material(u, content_id=123)
    t = task(u)
    retry = NOW + dt.timedelta(minutes=5)
    for build in (lambda: update(u), lambda: sa.build_practice_test(t['id'], now=NOW, settings={})):
        with mock.patch.object(model_pools, 'call_pool_json', return_value={
                'deferred': True, 'retry_at': retry.timestamp()}):
            row = build()
        check(row['status'] == 'waiting' and row['retry_at'] == retry.isoformat(), 'epoch becomes ISO')
        check(ss.get_unit(u['id'])['status_line'] == 'Updating, next try at 12:05 pm', 'epoch clock label')
    for value in (retry.timestamp(), int(retry.timestamp())):
        check(sa._now(value) == retry, 'epoch accepted by clock helper')
    sa._waiting([u['id']], object(), NOW)
    check(ss.get_unit(u['id'])['status_line'].endswith('tomorrow'), 'bad retry handled defensively')
    for value in (True, False, 'invalid', float('inf')):
        with mock.patch.object(model_pools, 'call_pool_json', return_value={'deferred': True, 'retry_at': value}):
            check(update(u)['retry_at'] is None, 'invalid retries are not exposed')


def scenario_daily_retry_marker():
    reset()
    u = unit()
    m = material(u)
    retry = NOW + dt.timedelta(minutes=5)
    with mock.patch.object(storage, 'get_all_members', return_value=[dict(id=u['member_id'])]), \
            mock.patch.object(model_pools, 'call_pool_json', side_effect=[
                {'deferred': True, 'retry_at': retry.timestamp()}, output(m)]) as pool:
        sa.run_daily(NOW, settings={})
        check(storage.get_app_state('study_daily_run') == dict(
            date=TODAY.isoformat(), retry_at=retry.timestamp()), 'same-day retry marker')
        with mock.patch.object(storage, 'get_app_state', wraps=storage.get_app_state) as read, \
                mock.patch.object(storage, 'get_settings', side_effect=AssertionError('settings read')):
            check(sa.run_daily(retry - dt.timedelta(seconds=1)) == dict(tests=0, units=0), 'early retry idle')
            read.assert_called_once_with('study_daily_run')
        check(pool.call_count == 1, 'waiting does not call pool')
        check(sa.run_daily(retry, settings={}) == dict(tests=0, units=1), 'retry runs at deadline')
        check(pool.call_count == 2 and storage.get_app_state('study_daily_run') == TODAY.isoformat(), 'retry completed')


def scenario_daily_final_deferrals():
    for retry in (None, (NOW + dt.timedelta(days=1)).timestamp(), '0001-01-01T00:00:00'):
        reset()
        u = unit()
        material(u)
        with mock.patch.object(storage, 'get_all_members', return_value=[dict(id=u['member_id'])]), \
                mock.patch.object(model_pools, 'call_pool_json', return_value={'deferred': True, 'retry_at': retry}) as pool:
            sa.run_daily(NOW, settings={})
            check(storage.get_app_state('study_daily_run') == TODAY.isoformat(), 'non-today deferral stamps day')
            with mock.patch.object(storage, 'get_app_state', wraps=storage.get_app_state) as read:
                sa.run_daily(NOW + dt.timedelta(minutes=10), settings={})
                read.assert_called_once_with('study_daily_run')
            check(pool.call_count == 1, 'stamped deferral remains idle')


def scenario_household_priority():
    reset()
    backlog = [unit() for _ in range(6)]
    materials = [material(u, today='2026-11-01') for u in backlog]
    other = unit('student-b')
    urgent = material(other, content_id=123)
    near, far = task(other, 1), task(other, 10)
    calls = []

    def answer_pool(*args, **kwargs):
        mid = json.loads(args[3])['materials'][0]['id']
        calls.append((kwargs['workflow'], mid))
        return questions(urgent) if kwargs['workflow'] == 'study_test' else output(
            next(m for m in materials + [urgent] if m['id'] == mid))

    with mock.patch.object(storage, 'get_all_members', return_value=[dict(id='student-a'), dict(id='student-b')]), \
            mock.patch.object(model_pools, 'call_pool_json', side_effect=answer_pool):
        counts = sa.run_daily(NOW, settings={'study_daily_calls': 6})
    check(calls[0] == ('study_test', urgent['id']), 'sibling test precedes backlog')
    check(calls[1] == ('study_unit', urgent['id']), 'sibling urgent unit precedes older backlog')
    check(len(calls) == 6 and counts == dict(tests=1, units=5), 'household cap preserved')
    check(ss.latest_test(near['id']) is not None and ss.get_test_units(far['id']), 'all links persisted before cap')


def scenario_provider_credentials():
    for provider, key in (('openai', 'sk-test'), ('anthropic', 'sk-ant-test')):
        reset()
        u = unit()
        material(u)
        settings = {'llm_provider': provider, f'llm_{provider}_api_key': key}
        with mock.patch.object(model_pools, 'call_pool_json', return_value={}) as pool:
            sa.update_unit(u['id'], now=NOW, settings=settings)
            pool.assert_called_once()
            check(pool.call_args.args[1] == key, 'real active provider key passed')


def scenario_missing_provider_key():
    reset()
    u = unit()
    material(u, content_id=123)
    other = unit()
    material(other, content_id=123)
    t = task(u)
    for foreground in (False, True):
        with mock.patch.object(model_pools, 'credentials', return_value=('', '')), \
                mock.patch.object(model_pools, 'call_pool_json') as pool, \
                mock.patch.object(sa, '_waiting', side_effect=AssertionError('missing key must not wait')):
            ss.update_unit(u['id'], {'status_line': ''})
            row = sa.update_unit(u['id'], foreground=foreground, now=NOW, settings={})
            check(row == dict(status='no key', retry_at=None, sections=0, cards=0), 'unit missing key result')
            check(ss.get_unit(u['id'])['status_line'] == 'Needs an AI provider key in Settings',
                  'unit missing key status')
            for affected in (u, other):
                ss.update_unit(affected['id'], {'status_line': ''})
            check(sa.build_practice_test(t['id'], foreground=foreground, now=NOW, settings={}) ==
                  dict(status='no key', retry_at=None), 'practice test missing key result')
            check(all(ss.get_unit(uid)['status_line'] == 'Needs an AI provider key in Settings'
                      for uid in (u['id'], other['id'])), 'all linked units show missing key')
            pool.assert_not_called()
            check(storage.get_app_state('study_calls') is None, 'missing key spends no cap')

    # Exercise both the practice-test stop and the pending-unit stop.
    for with_tests in (False, True):
        reset()
        units = [unit('student-a' if i < 5 else 'student-b') for i in range(10)]
        for pending in units:
            material(pending, content_id=123)
        tasks = [task(units[0]), task(units[5]), task(units[5], days=10)] if with_tests else []
        with mock.patch.object(storage, 'get_all_members', return_value=[dict(id='student-a'), dict(id='student-b')]), \
                mock.patch.object(model_pools, 'credentials', return_value=('', '')) as creds, \
                mock.patch.object(model_pools, 'call_pool_json') as pool, \
                mock.patch.object(sa, '_waiting', side_effect=AssertionError('missing key must not wait')):
            check(sa.run_daily(NOW, settings={'study_daily_calls': 6}) == dict(tests=0, units=0),
                  'missing key builds nothing')
            creds.assert_called_once_with('heavy', {'study_daily_calls': 6})
            pool.assert_not_called()
            check(storage.get_app_state('study_calls') is None, 'daily missing key spends no cap')
            check(storage.get_app_state('study_daily_run') == TODAY.isoformat(), 'missing key stamps day')
            affected = [u for u in units if ss.get_unit(u['id'])['status_line']]
            check(len(affected) == (5 if with_tests else 1), 'daily stops after first missing key')
            check(all(ss.get_unit(u['id'])['status_line'] == 'Needs an AI provider key in Settings'
                      for u in affected), 'daily missing key status')
            check(all(ss.get_test_units(t['id']) for t in tasks), 'all test links gathered before no-key stop')
            with mock.patch.object(storage, 'get_app_state', wraps=storage.get_app_state) as read, \
                    mock.patch.object(storage, 'get_settings', side_effect=AssertionError('settings read')), \
                    mock.patch.object(storage, 'get_all_members', side_effect=AssertionError('member read')):
                check(sa.run_daily(NOW + dt.timedelta(minutes=5)) == dict(tests=0, units=0), 'later tick idle')
                read.assert_called_once_with('study_daily_run')
            check(creds.call_count == 1, 'later tick does not resolve credentials again')


def scenario_changed_material_prompt():
    reset()
    u = unit()
    a, b = material(u), material(u, 2)
    raw = output(a, ('Keep exactly?', 'Outdated?', 'Child hidden?'))
    raw['cards'] += output(b, ('Unchanged?',))['cards']
    with mock.patch.object(model_pools, 'call_pool_json', return_value=raw):
        update(u)
    ss.set_card_hidden(ss.list_cards(u['id'])[2]['id'], True)
    ss.update_material(a['id'], {'text': 'New supported facts'})
    with mock.patch.object(model_pools, 'call_pool_json', return_value=output(a)) as pool:
        update(u)
    prompt = json.loads(pool.call_args.args[3])
    check(prompt['unchanged_card_fronts'] == ['Unchanged?'], 'only unchanged fronts excluded')
    check(prompt['changed_material_cards'] == {a['id']: ['Keep exactly?', 'Outdated?', 'Child hidden?']},
          'changed fronts grouped by material including child hides')
    check('existing_card_fronts' not in prompt, 'ambiguous context removed')
    check('word for word' in prompt['instruction'] and 'no longer supports' in prompt['instruction'],
          'prompt preserves supported wording and drops obsolete facts')


def scenario_cached_test_count():
    reset()
    u = unit()
    m = material(u, content_id=123)
    t = task(u)
    with mock.patch.object(model_pools, 'call_pool_json', side_effect=[questions(m), output(m)]) as pool:
        saved = sa.build_practice_test(t['id'], now=NOW, settings={})
        update(u)
    with mock.patch.object(storage, 'get_all_members', return_value=[dict(id=u['member_id'])]), \
            mock.patch.object(model_pools, 'call_pool_json') as pool:
        counts = sa.run_daily(NOW, settings={})
        check(counts == dict(tests=0, units=0), 'cached test is not a build')
        pool.assert_not_called()
    check(ss.latest_test(t['id']) == saved, 'cached test preserved')


def scenario_output_bounds():
    raw = dict(sections=[
        dict(material_ids=['a', 'b'], heading='First', bullets=['Keep']),
        dict(material_ids=['b', 'a', 'a'], heading='Duplicate', bullets=['Skip']),
        dict(material_ids=['a'], heading='Distinct', bullets=['Keep too'])],
        cards=[dict(material_id='a', front='  ' + 'x' * 5000 + '  ', answer=ANSWER)])
    cleaned = sa.sanitize_unit_output(raw, ['a', 'b'])
    check([s['heading'] for s in cleaned['sections']] == ['First', 'Distinct'], 'first section per material set')


def scenario_card_front_bound():
    raw = dict(cards=[dict(material_id='a', front='  ' + 'x' * 5000 + '  ', answer=ANSWER)])
    cleaned = sa.sanitize_unit_output(raw, ['a'])
    check(cleaned['cards'][0]['front'] == 'x' * sa.study_check.MAX_TEXT, 'front bounded before storage')


def school_methods(*names):
    source = (Path(__file__).resolve().parents[1] / 'templates' / 'school.html').read_text(encoding='utf-8')
    methods = [re.search(r'async ' + name + r'\(\) \{.*?^                \},', source, re.M | re.S).group(0)
               for name in names]
    return 'const methods = {' + '\n'.join(methods) + '};\n'


def run_school_js(code):
    result = subprocess.run(['node', '-'], input=code, text=True, capture_output=True, check=False)
    check(result.returncode == 0, result.stderr or result.stdout)


def scenario_school_blank_setting():
    run_school_js(school_methods('saveStudy') + r'''
const assert = require('node:assert/strict');
(async () => {
    for (const [raw, expected] of [['', 6], [null, 6], [undefined, 6], ['bad', 6],
                                  [0, 0], ['0', 0], [99, 30], [-2, 0], ['4.6', 5]]) {
        let payload;
        const page = {...methods, studyDailyCalls: raw, postSettings: async p => { payload = p; }};
        await page.saveStudy();
        assert.equal(page.studyDailyCalls, expected, 'saved input ' + raw);
        assert.deepEqual(payload, {study_daily_calls: expected});
    }
})().catch(e => { console.error(e); process.exitCode = 1; });
''')


def scenario_school_loaded_setting():
    run_school_js(school_methods('loadSettings') + r'''
const assert = require('node:assert/strict');
(async () => {
    for (const [raw, expected] of [[-9, 0], [99, 30], [0, 0], [30, 30], [null, 6], ['bad', 6]]) {
        global.fetch = async () => ({ok: true, json: async () => ({study_daily_calls: raw})});
        const page = {...methods, apiBase: '/', keywordFields: [], fetchCalendarMetadata() {}};
        await page.loadSettings();
        assert.equal(page.studyDailyCalls, expected, 'loaded input ' + raw);
    }
})().catch(e => { console.error(e); process.exitCode = 1; });
''')


def scenario_settings_endpoint_clamp():
    from fastapi import BackgroundTasks
    path = Path(__file__).resolve().parents[1] / 'main.py'
    node = next(n for n in ast.parse(path.read_text(encoding='utf-8')).body
                if isinstance(n, ast.FunctionDef) and n.name == 'update_settings')
    node.decorator_list = []
    store = SimpleNamespace(get_settings=mock.Mock(), update_settings=mock.Mock())
    namespace = dict(Settings=Settings, BackgroundTasks=BackgroundTasks, storage=store,
                     time=SimpleNamespace(time=lambda: 0), trigger_background_refresh=mock.Mock())
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), 'exec'), namespace)
    for incoming, expected in [(-9, 0), (99, 30), (None, 6), (0, 0), (30, 30)]:
        store.get_settings.return_value = {'study_daily_calls': 9, 'keep': 'kept'}
        result = namespace['update_settings'](Settings(study_daily_calls=incoming), BackgroundTasks())
        check(result == {'status': 'updated'}, 'settings entry point ran')
        store.update_settings.assert_called_with({'study_daily_calls': expected, 'keep': 'kept'})
    store.get_settings.return_value = {'study_daily_calls': 9}
    namespace['update_settings'](Settings(), BackgroundTasks())
    store.update_settings.assert_called_with({'study_daily_calls': 9})


def scenario_section_removed_during_generation():
    reset()
    u = unit()
    m = material(u, text='a' * 45000)
    with mock.patch.object(model_pools, 'call_pool_json', return_value=output(m)):
        sa.update_unit(u['id'], foreground=True, now=NOW)
    old = ss.list_sections(u['id'])[0]
    def reply(*args, **kwargs):
        with storage.db_lock:
            storage.study_sections_table.remove(storage.Query().id == old['id'])
        return output(m)
    with mock.patch.object(model_pools, 'call_pool_json', side_effect=reply):
        result = sa.update_unit(u['id'], foreground=True, now=NOW)
    sections = ss.list_sections(u['id'])
    check(result['status'] == 'updated' and len(sections) == 1 and sections[0]['id'] != old['id'],
          'section deleted during generation is added fresh')


SCENARIOS = [scenario_section_removed_during_generation, scenario_chunks_and_corrected_answer, scenario_chunk_restart_and_refresh, scenario_daily_two_unit_failure,
             scenario_update_and_grow, scenario_input_budget_and_filters, scenario_sanitizers_and_caps,
             scenario_stored_front_stays_stable,
             scenario_daily_call_cap_and_failures, scenario_practice_tests,
             scenario_practice_input_budget_and_empty_taught, scenario_daily_run,
             scenario_daily_priority_and_stops, scenario_poll_loop_hook, scenario_settings,
             scenario_epoch_deferral, scenario_daily_retry_marker, scenario_daily_final_deferrals,
             scenario_household_priority, scenario_provider_credentials, scenario_missing_provider_key,
             scenario_changed_material_prompt, scenario_cached_test_count, scenario_output_bounds, scenario_card_front_bound,
             scenario_school_blank_setting, scenario_school_loaded_setting, scenario_settings_endpoint_clamp]


if __name__ == '__main__':
    import traceback
    failed = 0
    for fn in SCENARIOS:
        try:
            with (nullcontext() if fn is scenario_provider_credentials else
                  mock.patch.object(model_pools, 'credentials', return_value=('test-model', 'test-provider-key'))):
                fn()
            print(f'PASS  {fn.__name__}')
        except Exception:
            failed += 1
            print(f'FAIL  {fn.__name__}')
            traceback.print_exc()
    raise SystemExit(1 if failed else 0)
