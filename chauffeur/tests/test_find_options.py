"""Offline search-first acceptance checks through the real mission action."""
import copy
import datetime
import json
import threading
import time
import traceback
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from harness import check
from services import (storage, missions, boards, boards_contract as C, page_lookup,
                      page_facts, find_search, find_options as f, planned,
                      agent_tools_v2, budget_guard, browse, net_guard, deletion)
from test_mission_present import fresh as mission_fresh, POSTS
from test_page_lookup import public

FIXTURES = Path(__file__).parent / 'fixtures'
PRODUCT = (FIXTURES / 'pages/product_variants.html').read_text(encoding='utf-8')
CAMP = (FIXTURES / 'pages/camp_noschema.html').read_text(encoding='utf-8')
ACTION = dict(action='find_options', what='Springfield summer camps', facts=['ages', 'dates', 'shipping'], count=3)


def candidates():
    data = json.loads((FIXTURES / 'find/openai_sample.json').read_text(encoding='utf-8'))
    text, spans, urls, queries, html = find_search.openai_spans(data)
    rows, dropped = find_search.attach(find_search.parse_lines(text), spans, urls)
    return dict(status='ok', candidates=rows, dropped=dropped, queries=queries,
                suggestions_html=html, provider='openai')


def scenario_realweb_record_caps_and_zero_prices():
    value = 'Water heater repair, replacement, and leak diagnosis'
    wanted = page_facts.normalize(['water_heater_repair', 'phone', 'price'])
    for price in ('$0.00', '-$10', '$250 resident; $315 nonresident'):
        candidate = dict(title='Demo', store='Demo', url='https://demo.test', facts=[
            dict(key='water_heater_repair', value=value), dict(key='phone', value='+17349739194'),
            dict(key='price', value=price)])
        record = f._record(candidate, wanted, {}, 'find', 'mission', False)
        facts = {fact['key']: fact['value'] for fact in record['facts']}
        check(facts['water_heater_repair'] == 'Water heater repair, replacement, and…', facts)
        check(facts['phone'] == '(734) 973-9194', facts)
        check(record['price'] is None and record['price_source'] is None, record)
        check(('price' in facts) == (price.startswith('$250')), facts)
    for amount in (0, -5):
        candidate = dict(title='Demo', store='Demo', url='https://demo.test')
        payload = dict(final_url=candidate['url'], data={'title': 'Demo'}, text='Demo',
                       values={'price': str(amount)}, price=amount, currency='USD')
        record = f._record(candidate, page_facts.normalize(['price']), payload, 'find', 'mission', True)
        check(record['price'] is None and record['price_source'] is None and record['facts'] == [], record)
    check(f.SEARCH_SECONDS == find_search.SEARCH_SECONDS == 180, 'outer and inner search deadlines agree')


@contextmanager
def offline(settings=None, result=None, reader=None, generic=None):
    old = storage.get_settings, missions._llm, missions._post, find_search.search_candidates, page_lookup.read_page, page_facts.default_call
    mid, project = mission_fresh()
    storage.finds_table.truncate()
    storage.get_settings = lambda: dict(mission_cap_pro_calls=1000, mission_step_cap=60, **(settings or {}))
    response = result or candidates()
    find_search.search_candidates = lambda *a, **k: copy.deepcopy(response)
    page_lookup.read_page = reader or (lambda url, **k: (url, CAMP))
    page_facts.default_call = generic or (lambda *a: {})
    missions._post = lambda dm, argyle, body, card=None: POSTS.append((dm, body, card)) or {'id': str(len(POSTS))}
    try:
        yield mid, project
    finally:
        storage.get_settings, missions._llm, missions._post, find_search.search_candidates, page_lookup.read_page, page_facts.default_call = old


def run(mid, action=ACTION):
    return f.run(storage.get_mission(mid), copy.deepcopy(action), call=lambda *a: {})


def scenario_find_then_present_end_to_end():
    response = candidates()
    third = copy.deepcopy(response['candidates'][1])
    third.update(title='Demo Robotics Camp', url='https://robotics.example/camp')
    response['candidates'].append(third)
    release, ended = threading.Event(), threading.Event()
    def reader(url, **kw):
        if 'science' in url: raise ValueError('That store blocks automated readers.')
        if 'robotics' in url:
            release.wait(3)
            ended.set()
        return url, CAMP
    def generic(*args):
        return {'dates': {'value': 'July 5 to 9', 'quote': 'Our session runs July 5 to 9 in Springfield.'}}
    with offline({'find_check_seconds': 1}, response, reader, generic) as (mid, project):
        try:
            check('get_current_state' in agent_tools_v2.TOOL_HANDLERS, 'real registry loaded')
            missions._llm = lambda *a, **k: copy.deepcopy(ACTION)
            start = time.monotonic()
            missions.step(storage.get_mission(mid))
            check(time.monotonic() - start < 2, 'deadline returns without waiting for worker')
            steps = storage.get_mission_steps(mid)
            check([(s['kind'], s['name']) for s in steps] == [('tool', 'find_options')], steps)
            check(storage.get_mission(mid)['step_count'] == 1, 'one planner step before present')
            result = steps[0]['result_json']
            check(result['status'] == 'ok' and len(result['records']) == 3, result)
            records = page_lookup.for_mission(mid)
            check(records[0]['checked'] == 'page' and records[0]['missing'] == ['shipping'], records)
            check(records[1]['checked'] == 'search' and records[1]['check_note'] == 'That store blocks automated readers.', records)
            check(records[2]['check_note'] == C.NOT_IN_TIME, records)
            check(page_lookup.check_count(mid) == 3, 'read, wall and timeout each count')
            catalog = missions._user_prompt(storage.get_mission(mid))
            planner_result = {k: v for k, v in result.items() if k != 'seconds'}
            check(json.dumps(planner_result, ensure_ascii=False) in catalog and isinstance(result['find'], str)
                  and 'suggestions_html' not in result and '"seconds"' not in catalog,
                  'slim find result in transcript omits diagnostic timing')
            check('ages=6 to 11(search)' in catalog and 'missing shipping' in catalog, catalog)
            action = dict(action='present', title='Summer camps', layout='options', noun='camps',
                          slots=[{'role': 'Camp'}], options=[dict(title=r['title'], items=[
                              dict(slot=0, record=r['id'], show=['ages', 'dates'])]) for r in records],
                          commit='none', summary='Three summer camps.')
            missions._llm = lambda *a, **k: action
            missions.step(storage.get_mission(mid))
            bb = boards.for_project(project['id'])
            check(len(bb) == 1 and len(bb[0]['options']) == 3, bb)
            items = [o['items'][0] for o in bb[0]['options']]
            check([i['checked'] for i in items] == ['page', 'search', 'search'], items)
            check(items[0]['missing'] == ['Ships'] and items[1]['missing'] == ['Dates', 'Ships'], items)
            check(items[1]['check_note'] == C.check_line(records[1]['check_note']), items)
            check(items[2]['check_note'] == C.check_line(C.NOT_IN_TIME), items)
        finally:
            release.set()
            ended.wait(2)


def scenario_cap_finds_and_lookups():
    calls = []
    with offline({'mission_cap_lookups': 1}, reader=lambda url, **k: calls.append(url) or (url, CAMP)) as (mid, _):
        for _ in range(6):
            result = run(mid)
            check(result['status'] == 'ok', result)
        result = run(mid)
        check(result['status'] != 'ok' and len(storage.finds_table.all()) == 6, result)
        rows = page_lookup.for_mission(mid)
        check(len(calls) == 1 and rows[1]['check_note'] == C.CHECKS_USED, rows)
        check(page_lookup.look_up_page('https://other.example', mid)['status'] == 'error', 'find shares direct lookup cap')
    with offline({'mission_cap_lookups': 0}) as (mid, _):
        result = run(mid)
        check(all(r['checked'] == 'search' and r['check_note'] == C.CHECKS_USED for r in result['records']), result)


def scenario_unresolved_redirect_link_becomes_final_url():
    response = candidates()
    response['candidates'][0]['url'] = 'https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc'
    with offline(result=response, reader=lambda url, **k: ('https://demo.example/actual-camp', CAMP)) as (mid, _):
        result = run(mid)
        row = page_lookup.get(result['records'][0]['record'])
        check(row['url'].startswith('https://vertexaisearch.') and row['final_url'] == 'https://demo.example/actual-camp', row)


def scenario_second_find_reuses_page_check():
    calls = []
    with offline(reader=lambda url, **k: calls.append(url) or (url, CAMP)) as (mid, _):
        one, two = run(mid), run(mid)
        check(len(calls) == 2, calls)
        rows = [page_lookup.get(r['record']) for r in two['records']]
        check(not any(r['check_attempted'] for r in rows), rows)
        check(one['records'][0]['facts'] == two['records'][0]['facts'], (one, two))
        storage.lookups_table.update({'fetched_at': time.time() - 90000})
        storage.page_checks_table.update(lambda row: row['payload'].update(at=time.time() - 90000))
        run(mid)
        check(len(calls) == 4, '24 hour expiry')


def scenario_page_without_item_stays_search():
    response = candidates()
    for candidate, title in zip(response['candidates'], ('Alpine Mountain Adventure', 'Lakeside Nature Workshop')):
        candidate['title'] = title
    with offline(result=response, reader=lambda url, **k: (url, PRODUCT)) as (mid, _):
        result = run(mid)
        check(all(r['checked'] == 'search' and r['check_note'] == C.NOT_THIS_ITEM for r in result['records']), result)
        check(all(page_lookup.get(r['record'])['image_url'] is None for r in result['records']), 'unrelated photo never used')


def scenario_stop_during_find_adds_no_step():
    for phase in ('search', 'page', 'pause', 'stage'):
        with offline() as (mid, _):
            response = candidates()
            if phase == 'stage':
                stage = dict(id='s', kind='work', state='running', title='Find', goal='Find', step_budget=12, steps_used=0,
                             subject=list(missions.subject_of(storage.get_mission(mid))))
                storage.update_mission(mid, {'plan': dict(state='approved', rev=1, stages=[stage])})
            def stopped(*a, **k):
                if phase == 'pause': storage.update_mission(mid, {'project_pause_rev': 2})
                elif phase == 'stage':
                    plan = storage.get_mission(mid)['plan']
                    plan['stages'][0]['state'] = 'done'
                    storage.update_mission(mid, {'plan': plan})
                else: storage.update_mission(mid, {'status': 'dropped'})
                return (a[0], CAMP) if phase == 'page' else copy.deepcopy(response)
            if phase != 'page': find_search.search_candidates = stopped
            else: page_lookup.read_page = stopped
            missions._llm = lambda *a, **k: copy.deepcopy(ACTION)
            missions.step(storage.get_mission(mid))
            check(not storage.get_mission_steps(mid) and not page_lookup.for_mission(mid) and not storage.finds_table.all(), phase)


def scenario_project_delete_removes_finds():
    with offline() as (mid, project):
        result = run(mid)
        other = storage.add_mission(dict(goal='Other', origin_kind='manual', created_by='mom', tier='flash', project_id='other'))
        storage.finds_table.insert(dict(id='fd_other', mission_id=other))
        boards.delete_for_project(project['id'])
        check(storage.finds_table.all() == [dict(id='fd_other', mission_id=other)], storage.finds_table.all())
        check(not page_lookup.for_mission(mid), 'also clean finds before any board exists')


def scenario_prompt_names_find_options():
    text = missions._system_prompt(datetime.datetime.now())
    rule = 'To find things to choose among, use find_options, once per kind of thing (a multi-slot board needs one per slot). Name the facts that matter for the choice. Use research to answer a question, and look_up only for a page you already have.'
    check(rule in text and '"action":"find_options"' in text, text)
    check('Look up every item you will show.' not in text, 'no contradictory old rule')


def scenario_validation_and_settings():
    from models.schemas import Settings
    settings = Settings()
    check(settings.mission_cap_finds == 6 and settings.find_check_seconds == 90, settings)
    with offline() as (mid, _):
        calls = []
        find_search.search_candidates = lambda *a: calls.append(a)
        for change in ({'what': ''}, {'what': 'x' * 201}, {'facts': []}, {'facts': ['a'] * 7},
                       {'facts': 'price'}, {'facts': ['']}, {'facts': [42]}, {'count': 2}, {'count': 9}, {'count': True}):
            result = run(mid, {**ACTION, **change})
            check(result['status'] != 'ok', (change, result))
        check(not calls, 'validation before external calls')


def scenario_page_facts_override_search_and_generic():
    response = candidates()
    response['candidates'] = [dict(title='Demo velvet block heels', store='Demo Shoes', url='https://demo.example/heels',
                                   facts=[dict(key='price', label='Price', value='$99', source='search', url='https://demo.example/heels')])]
    with offline(result=response, reader=lambda url, **k: (url, PRODUCT)) as (mid, _):
        result = run(mid, {**ACTION, 'facts': ['price', 'sizes', 'license']})
        row = page_lookup.get(result['records'][0]['record'])
        check(row['price'] == 49 and row['price_source'] == 'page' and row['image_url'].endswith('/heel.jpg'), row)
        check([x['source'] for x in row['facts']] == ['page', 'page'] and row['missing'] == ['license'], row)
        check(row['requested_labels']['license'] == 'License', row)


def scenario_same_url_reuse_still_checks_distinct_item_identity():
    response = candidates()
    response['candidates'][1]['url'] = response['candidates'][0]['url']
    response['candidates'][1]['title'] = 'Unrelated Alpine Skiing Adventure'
    calls = []
    with offline(result=response, reader=lambda url, **k: calls.append(url) or (url, CAMP)) as (mid, _):
        result = run(mid)
        check(len(calls) == 1 and result['records'][0]['checked'] == 'page' and result['records'][1]['check_note'] == C.NOT_THIS_ITEM, result)
        check(page_lookup.check_count(mid) == 1, 'one actual page check for shared URL')


def scenario_budget_context_reaches_workers_and_exhaustion_propagates():
    with offline() as (mid, _):
        def exhausted(*args):
            check(budget_guard.active(), 'worker inherited guard')
            check(deletion.has_source(), 'worker inherited deletion sources')
            raise budget_guard.BudgetExhausted('test allowance')
        try:
            with budget_guard.guard(): f.run(storage.get_mission(mid), ACTION, call=exhausted)
        except budget_guard.BudgetExhausted:
            pass
        else: raise AssertionError('BudgetExhausted was swallowed')
        check(not page_lookup.for_mission(mid), 'budget refusal has no late writes')


def scenario_pause_revision_invalidates_inflight_find():
    with offline() as (mid, _):
        def changed(*a, **k):
            storage.update_mission(mid, {'project_pause_rev': 2})
            return candidates()
        find_search.search_candidates = changed
        result = run(mid)
        check(result['status'] != 'ok' and not page_lookup.for_mission(mid), result)


def scenario_fetch_and_render_bounds():
    response = candidates()
    response['candidates'] = [dict(title='Demo velvet block heels', store='Demo', url=f'https://demo.example/{i}', facts=[]) for i in range(8)]
    active, maximum, renders, render_active, render_max = 0, 0, 0, 0, 0
    lock = threading.Lock()
    old_read, old_fetch, old_render, old_resolve = page_lookup.read_page, page_lookup.fetch, browse.render_page, net_guard._resolve
    def fetch(url, cap, **kw):
        nonlocal active, maximum
        with lock: active += 1; maximum = max(maximum, active)
        time.sleep(.015)
        with lock: active -= 1
        return url, 403, b''
    def render(url):
        nonlocal renders, render_active, render_max
        with lock: renders += 1; render_active += 1; render_max = max(render_max, render_active)
        time.sleep(.01)
        with lock: render_active -= 1
        return url, PRODUCT
    with offline(result=response) as (mid, _):
        page_lookup.read_page = old_read
        page_lookup.fetch, browse.render_page, net_guard._resolve = fetch, render, public
        try:
            result = run(mid, {**ACTION, 'count': 8, 'facts': ['price']})
            check(result['status'] == 'ok' and len(result['records']) == 8, result)
            check(1 < maximum <= 4 and renders == 3 and render_max == 1, (maximum, renders, render_max))
            denied = [c for c, r in zip(response['candidates'], result['records']) if r['checked'] == 'search']
            response['candidates'] = denied[:3]
            again = run(mid, {**ACTION, 'facts': ['price']})
            check(renders == 6 and all(r['checked'] == 'page' for r in again['records']), 'render refusals retry on next find')
        finally:
            page_lookup.fetch, browse.render_page, net_guard._resolve = old_fetch, old_render, old_resolve


def scenario_find_reuses_direct_lookup_and_legacy_checks_share_cap():
    calls = []
    with offline(reader=lambda url, **k: calls.append(url) or (url, CAMP)) as (mid, _):
        check(page_lookup.look_up_page(candidates()['candidates'][0]['url'], mid)['status'] == 'ok', 'direct page read')
        run(mid)
        check(len(calls) == 2 and page_lookup.check_count(mid) == 2, calls)
    with offline({'mission_cap_lookups': 1}) as (mid, _):
        storage.lookups_table.insert(dict(id='lk_legacy', mission_id=mid, title='Legacy', url='https://legacy.example', fetched_at=time.time()))
        result = run(mid)
        check(all(r['check_note'] == C.CHECKS_USED for r in result['records']), result)


def scenario_deadline_cancels_queued_work_and_late_models():
    response = candidates()
    response['candidates'] = [dict(title='Demo velvet block heels', store='Demo', url=f'https://demo.example/{i}', facts=[]) for i in range(8)]
    release, ended = threading.Event(), threading.Event()
    calls, models, done = [], [], []
    lock = threading.Lock()
    def reader(url, **kw):
        calls.append(url)
        release.wait(3)
        with lock:
            done.append(url)
            if len(done) == 4: ended.set()
        return url, PRODUCT
    with offline({'find_check_seconds': .1}, response, reader) as (mid, _):
        try:
            result = f.run(storage.get_mission(mid), {**ACTION, 'count': 8}, call=lambda *a: models.append(a) or {})
            check(len(calls) == 4 and page_lookup.check_count(mid) == 4, calls)
            check(all(r['check_note'] == C.NOT_IN_TIME for r in result['records']), result)
            before = copy.deepcopy(page_lookup.for_mission(mid))
            before_cache = copy.deepcopy(storage.page_checks_table.all())
        finally:
            release.set()
            ended.wait(2)
        check(not models and len(calls) == 4 and page_lookup.for_mission(mid) == before, 'late workers cannot enrich or persist')
        check(storage.page_checks_table.all() == before_cache, 'late workers cannot persist raw cache')


def scenario_search_has_its_own_timeout():
    release = threading.Event()
    with offline() as (mid, _):
        old_timeout = f.SEARCH_SECONDS
        # Preserve the fast timeout proof while exercising the +10 grace.
        f.SEARCH_SECONDS = -9.95
        find_search.search_candidates = lambda *a, **k: release.wait(2) or candidates()
        try:
            started = time.monotonic()
            result = run(mid)
            check(result['status'] == 'error' and 'search took too long' in result['note'] and time.monotonic() - started < 1, result)
            check(len(storage.finds_table.all()) == 1 and storage.finds_table.all()[0]['status'] == 'error'
                  and not page_lookup.for_mission(mid), 'timed-out attempt counts, without candidate records')
        finally:
            f.SEARCH_SECONDS = old_timeout
            release.set()


def scenario_round4_outer_search_wait_has_grace():
    observed = []
    from concurrent.futures import Future
    original = Future.result
    def result(future, timeout=None):
        observed.append(timeout)
        return original(future, timeout=timeout)
    with offline() as (mid, _), patch.object(Future, 'result', result):
        check(run(mid)['status'] == 'ok', 'find succeeds')
    check(observed[0] == 190, observed)


def scenario_round4_search_separator_prices_survive():
    for value in ('Adults - $15', 'Suggested donation - $20', 'Free - $10'):
        line = find_search.parse_lines('Demo Camp | Demo | Price: ' + value)
        rows, _ = find_search.attach(line, [{'start': 0, 'end': 200, 'url': 'https://demo.test'}], {'https://demo.test'})
        record = f._record(rows[0], page_facts.normalize(['price']), {}, 'find', 'mission', False)
        check(record['facts'][0]['value'] == value and record['price'] is None, record)


def scenario_round4_free_event_find_reaches_board():
    html = '''<title>Demo Free Camp</title><script type="application/ld+json">{"@type":"EducationEvent",
    "offers":{"@type":"Offer","price":0,"priceCurrency":"USD"}}</script>'''
    response = dict(status='ok', candidates=[dict(title='Demo Free Camp', store='Demo', url='https://demo.test/camp', facts=[])])
    with offline(result=response, reader=lambda url, **kw: (url, html)) as (mid, project):
        result = run(mid, {**ACTION, 'facts': ['price']})
        row = page_lookup.get(result['records'][0]['record'])
        check(row['price'] is None and row['price_source'] is None and row['facts'][0]['value'] == 'Free', row)
        action = dict(title='Free camp', layout='list', slots=[{'role': 'Camp'}],
                      options=[dict(items=[dict(slot=0, record=row['id'], show=[])])])
        fields, note = boards.build_from_present(action, storage.get_mission(mid))
        check(not note, note)
        board = boards.create(fields)
        item = boards.view(board, {})['options'][0]['items'][0]
        check(item['facts'] == [dict(label='Price', value='Free', source='page')] and item['price'] is None, item)
        check('from' not in boards.summary_line(board) and boards._total(board['options'][0]) is None, board)


def scenario_round5_range_find_reaches_board_unpriced():
    html = '''<title>Demo Camp</title><script type="application/ld+json">{"@type":"Event",
    "offers":[{"@type":"Offer","price":0,"priceCurrency":"USD"},
    {"@type":"Offer","price":15,"priceCurrency":"USD"}]}</script>'''
    response = dict(status='ok', candidates=[dict(title='Demo Camp', store='Demo', url='https://demo.test/camp', facts=[])])
    with offline(result=response, reader=lambda url, **kw: (url, html)) as (mid, _):
        result = run(mid, {**ACTION, 'facts': ['price']})
        row = page_lookup.get(result['records'][0]['record'])
        check(row['price'] is None and row['price_source'] is None, row)
        check(row['facts'][0]['value'] == 'Free to $15' and row['facts'][0]['source'] == 'page', row)
        action = dict(title='Camp', layout='list', slots=[{'role': 'Camp'}],
                      options=[dict(items=[dict(slot=0, record=row['id'], show=[])])])
        fields, note = boards.build_from_present(action, storage.get_mission(mid))
        check(not note, note)
        board = boards.create(fields)
        item = boards.view(board, {})['options'][0]['items'][0]
        check(item['facts'] == [dict(label='Price', value='Free to $15', source='page')] and item['price'] is None, item)
        check(boards._total(board['options'][0]) is None and 'from' not in boards.summary_line(board), board)


def scenario_free_fact_names_use_normalized_label_bounds():
    with offline() as (mid, _):
        action = {**ACTION, 'facts': ['registration requirements']}
        del action['count']
        result = run(mid, action)
        check(result['status'] == 'ok', result)
        row = page_lookup.get(result['records'][0]['record'])
        wanted = page_facts.normalize(action['facts'])[0]
        check(row['requested_labels'] == {wanted['key']: wanted['label']} and len(wanted['label']) <= 24, row)


def scenario_failed_search_attempts_consume_find_cap():
    with offline() as (mid, _):
        calls = []
        find_search.search_candidates = lambda *a, **k: calls.append(a) or {'status': 'error', 'message': 'Provider failed.'}
        for _ in range(6):
            check(run(mid)['status'] == 'error', 'honest search error')
        check(run(mid)['status'] == 'capped' and len(calls) == 6 and len(storage.finds_table.all()) == 6, calls)
        check(not page_lookup.for_mission(mid), 'failed search invents no records')
    with offline() as (mid, _):
        find_search.search_candidates = lambda *a, **k: {'status': 'unsupported', 'message': 'Use model route.'}
        for _ in range(7): check(run(mid)['status'] == 'unsupported', 'preflight refusal remains free')
        check(not storage.finds_table.all(), 'no call when route unsupported')


def scenario_shared_camp_page_preserves_each_search_fact():
    data = json.loads((FIXTURES / 'find/gemini_camp.json').read_text(encoding='utf-8'))
    mapping = json.loads((FIXTURES / 'find/gemini_camp.resolved.json').read_text(encoding='utf-8'))
    with patch.object(find_search, 'resolve_first_hop', side_effect=lambda u: mapping.get(u, u)):
        text, spans, urls, _, _ = find_search.gemini_spans(data)
    rows, _ = find_search.attach(find_search.parse_lines(text), spans, urls)
    rows = rows[:3]
    dates = [next(x['value'] for x in row['facts'] if x['key'] == 'dates') for row in rows]
    check(len(set(dates)) == 3, dates)
    html = '<title>Summer camps</title><meta property="og:image" content="/camp.jpg"><p>' + ' '.join(r['title'] for r in rows) + '</p>'
    with offline(result=dict(status='ok', candidates=rows), reader=lambda url: (url, html)) as (mid, _), \
         patch.object(page_facts, 'structured', return_value={'dates': 'July 6 to 10', 'phone': '555-0101', 'price': '49', 'hours': '10 to 4'}), \
         patch.object(page_facts, 'structured_price', return_value=(49, 'USD')):
        result = run(mid, {**ACTION, 'facts': ['dates', 'phone', 'price', 'hours']})
        saved = [page_lookup.get(r['record']) for r in result['records']]
        check([r['facts'][0]['value'] for r in saved] == dates, saved)
        check(all(r['facts'][0]['source'] == 'search' and r['facts'][1]['source'] == 'page'
                  and r['checked'] == 'page' and r['image_url'].endswith('/camp.jpg') for r in saved), saved)
        check(all(r['price'] == 230 and r['price_source'] == 'search' and r['facts'][3]['value'] == '9:00am-3:00pm'
                  and r['facts'][3]['source'] == 'search' for r in saved), saved)


def scenario_converging_redirect_candidates_preserve_own_search_facts():
    response = candidates()
    original_urls = [f'https://vertexaisearch.cloud.google.com/grounding-api-redirect/{index}' for index in range(2)]
    dates, prices = ['July 6 to 10', 'July 20 to 24'], ['$99', '$79']
    for index, row in enumerate(response['candidates']):
        row['url'] = original_urls[index]
        row['facts'] = [dict(key=key, label=page_facts.LABELS[key], value=value, source='search', url=row['url'])
                        for key, value in [('dates', dates[index]), ('price', prices[index])]]
    final = 'https://demo.test/summer-camps'
    html = '<title>Demo Art Camp and Demo Science Camp</title><meta property="og:image" content="/camps.jpg">' + \
        '<script type="application/ld+json">{"@type":"Event","startDate":"2026-07-06",' + \
        '"offers":{"price":49,"priceCurrency":"USD"}}</script>'
    with offline(result=response, reader=lambda url: (final, html)) as (mid, _):
        result = run(mid, {**ACTION, 'facts': ['dates', 'price']})
        records = [page_lookup.get(row['record']) for row in result['records']]
        check([[fact['value'] for fact in row['facts']] for row in records] ==
              [[dates[0], prices[0]], [dates[1], prices[1]]], records)
        check(all(row['checked'] == 'page' and row['check_note'] is None and
                  row['image_url'] == 'https://demo.test/camps.jpg' and row['final_url'] == final
                  and all(fact['source'] == 'search' for fact in row['facts']) for row in records), records)
        check([row['url'] for row in records] == original_urls, records)
        check([row['price'] for row in records] == [99, 79] and
              all(row['price_source'] == 'search' for row in records), records)
        check(page_lookup.check_count(mid) == 2, 'both actual redirect page reads remain counted')


def scenario_slim_find_result_keeps_html_only_for_board():
    response = candidates()
    response['suggestions_html'] = '<style>third party suggestions</style><p>Search</p>'
    with offline(result=response) as (mid, _):
        missions._llm = lambda *a, **k: copy.deepcopy(ACTION)
        missions.step(storage.get_mission(mid))
        result = storage.get_mission_steps(mid)[0]['result_json']
        check(isinstance(result['find'], str) and result['provider'] == 'openai', result)
        check('<' not in missions._user_prompt(storage.get_mission(mid)), 'HTML leaked into real transcript')
        check(storage.finds_table.all()[0]['suggestions_html'] == response['suggestions_html'], 'footer retained')


def scenario_connection_error_has_closed_family_note():
    import requests
    with offline(reader=lambda url: (_ for _ in ()).throw(requests.ConnectionError('HTTPSConnectionPool private detail'))) as (mid, _):
        result = run(mid)
        check(all(r['check_note'] == 'The page could not be read.' for r in result['records']), result)


def scenario_malformed_shipping_keeps_page_photo_and_price():
    response = candidates()
    response['candidates'] = [dict(title='Demo velvet block heels', store='Demo', url='https://demo.example/item', facts=[])]
    html = '<title>Demo velvet block heels</title><script type="application/ld+json">' + json.dumps({
        '@type': 'Product', 'image': '/photo.jpg', 'offers': {'price': 49, 'priceCurrency': 'USD',
        'shippingDetails': {'deliveryTime': '2-4 days'}}}) + '</script>'
    with offline(result=response, reader=lambda url: (url, html)) as (mid, _):
        result = run(mid, {**ACTION, 'facts': ['price', 'shipping']})
        row = page_lookup.get(result['records'][0]['record'])
        check(row['checked'] == 'page' and row['price'] == 49 and row['image_url'].endswith('/photo.jpg'), row)
        check(row['missing'] == ['shipping'], row)


def scenario_price_overflow_keeps_event_and_product_checked_in_real_find():
    real_read = page_lookup.read_page
    outcomes = []
    for kind in ('Event', 'Product'):
        html = '<title>Demo Camp</title><meta property="og:image" content="/photo.jpg">' + \
            '<script type="application/ld+json">' + json.dumps({
                '@type': kind, 'name': 'Demo Camp', 'brand': 'Demo', 'startDate': '2026-07-01',
                'offers': {'price': 10**400, 'priceCurrency': 'USD'}}) + '</script>'
        response = dict(status='ok', candidates=[dict(title='Demo Camp', store='Demo', url='https://demo.test/camp', facts=[])])
        with offline(result=response) as (mid, _), \
             patch.object(page_lookup, 'fetch', return_value=('https://demo.test/camp', 200, html.encode())), \
             patch.object(browse, 'render_page', side_effect=AssertionError('typed readable page needs no renderer')):
            page_lookup.read_page = real_read
            missions._llm = lambda *a, **k: {**ACTION, 'facts': ['dates', 'brand', 'price']}
            missions.step(storage.get_mission(mid))
            result = storage.get_mission_steps(mid)[0]['result_json']
            record = page_lookup.get(result['records'][0]['record'])
            outcomes.append((kind, result, record))
    check(all(result['status'] == 'ok' and result['records'][0]['checked'] == 'page'
              for _, result, _ in outcomes), outcomes)
    for kind, result, record in outcomes:
        check(record['image_url'] == 'https://demo.test/photo.jpg' and record['check_note'] is None, record)
        check(record['price'] is None and record['currency'] is None and record['missing'] == ['price'], record)
        check({f['key']: f['value'] for f in record['facts']} == {'dates': '2026-07-01', 'brand': 'Demo'}, record)


def scenario_transient_failures_retry_but_walls_cache():
    import requests
    for failure, count in [(ValueError('The page could not be read.'), 4),
                           (requests.Timeout('slow'), 4), (requests.ConnectionError('transient'), 4),
                           (ValueError('That store blocks automated readers.'), 2)]:
        calls = []
        def reader(url):
            calls.append(url)
            raise failure
        with offline(reader=reader) as (mid, _):
            run(mid); run(mid)
            check(len(calls) == count, (str(failure), calls))


def scenario_wall_links_preserve_render_for_real_page():
    response = candidates()
    response['candidates'] = [dict(title='Demo velvet block heels', store='Demo', url=f'https://walmart.example/ip/{i}', facts=[])
                              for i in range(5)] + [dict(title='Demo velvet block heels', store='Demo', url='https://target.example/item', facts=[])]
    real_read = page_lookup.read_page
    def fetch(url, cap, **kw):
        return ('https://walmart.example/blocked', 200, b'<title>Robot or human?</title>') if 'walmart' in url else (url, 403, b'')
    with offline(result=response) as (mid, _), patch.object(page_lookup, 'fetch', side_effect=fetch), \
         patch.object(browse, 'render_page', return_value=('https://target.example/item', PRODUCT)) as render, \
         patch.object(net_guard, '_resolve', side_effect=public):
        page_lookup.read_page = real_read
        result = run(mid, {**ACTION, 'count': 6, 'facts': ['price']})
        check(render.call_count == 1 and render.call_args.args == ('https://target.example/item',), render.call_args_list)
        check(result['records'][-1]['checked'] == 'page', result)


def scenario_refusal_status_reasons_preserve_transient_retries():
    import requests
    real_read = page_lookup.read_page
    for status in (401, 403, 429):
        for outcome, reason, cached in (
            (None, page_lookup.BLOCKED_NOTE, False),
            (('https://demo.example/empty', '<html></html>'), page_lookup.BLOCKED_NOTE, True),
            (TimeoutError('render timeout'), page_lookup.BLOCKED_NOTE, False),
            (requests.ConnectionError('render connection failed'), page_lookup.BLOCKED_NOTE, False),
            (ValueError(C.NOT_IN_TIME), page_lookup.BLOCKED_NOTE, False)):
            def render(url):
                if isinstance(outcome, Exception): raise outcome
                return outcome
            with offline() as (mid, _), patch.object(page_lookup, 'fetch', side_effect=lambda url, *a, **k: (url, status, b'')) as fetch, \
                 patch.object(browse, 'render_page', side_effect=render), patch.object(net_guard, '_resolve', side_effect=public):
                page_lookup.read_page = real_read
                first, second = run(mid), run(mid)
                check(all(r['check_note'] == reason for r in first['records'] + second['records']), (status, outcome, first, second))
                check(fetch.call_count == (2 if cached else 4), (status, outcome, fetch.call_count))
                check(bool(storage.page_checks_table.all()) == cached, (status, outcome, storage.page_checks_table.all()))


def scenario_raw_challenge_render_budget_refusal_retries_next_find():
    real_read = page_lookup.read_page
    response = candidates()
    response['candidates'] = [dict(title='Demo velvet block heels', store='Demo', url=f'https://challenge{i}.example/item', facts=[])
                              for i in range(4)]
    wall = b'<title>Just a moment...</title><p>Checking your browser</p>'
    with offline(result=response) as (mid, _), \
         patch.object(page_lookup, 'fetch', side_effect=lambda url, *a, **k: (url, 403, wall)) as fetch, \
         patch.object(browse, 'render_page', side_effect=lambda url: (url, PRODUCT)) as render, \
         patch.object(net_guard, '_resolve', side_effect=public):
        page_lookup.read_page = real_read
        first = run(mid, {**ACTION, 'count': 4, 'facts': ['price']})
        check(render.call_count == 3 and sum(r['checked'] == 'page' for r in first['records']) == 3, first)
        denied = [c for c, r in zip(response['candidates'], first['records']) if r['checked'] == 'search']
        check(len(denied) == 1 and next(r for r in first['records'] if r['checked'] == 'search')['check_note'] == page_lookup.BLOCKED_NOTE, first)
        denied_key = find_search.norm_url(denied[0]['url'])
        check(not any(denied_key in row['urls'] for row in storage.page_checks_table.all()), 'render-budget refusal became a cached raw wall')
        response['candidates'] = denied
        before = fetch.call_count
        again = run(mid, {**ACTION, 'facts': ['price']})
        check(fetch.call_count == before + 1 and render.call_count == 4 and again['records'][0]['checked'] == 'page', again)


def scenario_raw_challenge_failed_render_outcomes_never_cache():
    import requests
    real_read = page_lookup.read_page
    for status in (200, 401, 403, 429):
        for outcome in (None, TimeoutError('render timeout'), requests.ConnectionError('render transport'), ValueError(C.NOT_IN_TIME)):
            def render(url):
                if isinstance(outcome, Exception): raise outcome
                return outcome
            with offline() as (mid, _), \
                 patch.object(page_lookup, 'fetch', side_effect=lambda url, *a, **k: (url, status, b'<title>Just a moment...</title>')) as fetch, \
                 patch.object(browse, 'render_page', side_effect=render), patch.object(net_guard, '_resolve', side_effect=public):
                page_lookup.read_page = real_read
                first, second = run(mid), run(mid)
                check(all(row['check_note'] == page_lookup.BLOCKED_NOTE for row in first['records'] + second['records']), (status, outcome, first, second))
                check(fetch.call_count == 4 and not storage.page_checks_table.all(), (status, outcome, fetch.call_count, storage.page_checks_table.all()))


def scenario_confirmed_wall_outcomes_still_cache():
    real_read = page_lookup.read_page
    for mode in ('url', 'rendered_wall', 'rendered_unreadable', 'plain_no_renderer'):
        def fetch(url, *a, **k):
            return (url + '/blocked' if mode == 'url' else url), 403, b'<title>Just a moment...</title>'
        with offline() as (mid, _), patch.object(page_lookup, 'fetch', side_effect=fetch) as fetch_call, \
             patch.object(browse, 'render_page', side_effect=lambda url: (url, '<title>Just a moment...</title>' if mode == 'rendered_wall' else '<html></html>')) as render, \
             patch.object(net_guard, '_resolve', side_effect=public):
            page_lookup.read_page = lambda url: real_read(url, chromium=mode != 'plain_no_renderer')
            first, second = run(mid), run(mid)
            check(all(row['check_note'] == page_lookup.BLOCKED_NOTE for row in first['records'] + second['records']), (mode, first, second))
            check(fetch_call.call_count == 2 and len(storage.page_checks_table.all()) == 2, (mode, fetch_call.call_count, storage.page_checks_table.all()))
            check(render.call_count == (0 if mode in ('url', 'plain_no_renderer') else 2), (mode, render.call_count))


def scenario_disabled_render_refusal_without_plain_wall_retries():
    real_read = page_lookup.read_page
    with offline() as (mid, _), \
         patch.object(page_lookup, 'fetch', side_effect=lambda url, *a, **k: (url, 403, b'<html></html>')) as fetch, \
         patch.object(browse, 'render_page', side_effect=AssertionError('rendering is explicitly disabled')) as render:
        page_lookup.read_page = lambda url: real_read(url, chromium=False)
        first, second = run(mid), run(mid)
        check(all(row['check_note'] == page_lookup.BLOCKED_NOTE for row in first['records'] + second['records']), (first, second))
        check(fetch.call_count == 4 and not storage.page_checks_table.all(), 'HTTP refusal alone is not a cacheable plain wall')
        check(not render.called, 'disabled renderer never ran')


def scenario_explicit_port_page_cache_reuses_normalized_alias():
    response = candidates()
    for index, row in enumerate(response['candidates']): row['url'] = f'https://demo.test:8443/camp/{index}'
    calls = []
    with offline(result=response, reader=lambda url: calls.append(url) or (url, CAMP)) as (mid, _):
        first, second = run(mid), run(mid)
        check(len(calls) == 2 and all(not page_lookup.get(r['record'])['check_attempted'] for r in second['records']), calls)


def scenario_page_cache_stores_text_once_capped_and_reuses_new_facts():
    response = candidates()
    for row in response['candidates']:
        row.update(url='https://demo.example/camps', title='Demo Art Science Camp')
    html = '<title>Demo Art Science Camp</title><p>We welcome ages 6 to 11. Our session runs July 5 to 9.</p>' + '<p>readable page </p>' * 2000
    calls = []
    with offline(result=response, reader=lambda url: calls.append(url) or (url, html)) as (mid, project):
        run(mid, {**ACTION, 'facts': ['ages']})
        # Also exercise migration of an old repeated cache payload on a lookup.
        storage.lookups_table.update({'_page_check': dict(final_url='https://demo.example/camps',
            text=page_lookup.page_text(html), data=page_lookup.extract(html, 'https://demo.example/camps'),
            values={}, generic={}, at=time.time(), price=None, currency=None)})
        seen = []
        def generic(system, prompt):
            seen.append(prompt)
            return {'dates': {'value': 'July 5 to 9', 'quote': 'Our session runs July 5 to 9.'}}
        for row in response['candidates']: row['title'] = 'Science Camp'
        observed = []
        shows = page_facts.shows_item
        def bounded(title, page_title, text):
            observed.append(len(text))
            return shows(title, page_title, text)
        with patch.object(page_facts, 'shows_item', side_effect=bounded):
            second = f.run(storage.get_mission(mid), {**ACTION, 'facts': ['dates']}, call=generic)
        check(observed and max(observed) <= 12000, observed)
        check(len(calls) == 1 and all(r['checked'] == 'page' for r in second['records']), second)
        check(seen and len(seen[0].split('PAGE TEXT:\n')[1]) <= 12000, seen)
        check(all('_page_check' not in r and 'text' not in r for r in page_lookup.for_mission(mid)), 'lookup text repeated')
        pages = storage.page_checks_table.all()
        check(len(pages) == 1 and len(pages[0]['payload']['text']) <= 12000, pages)
        boards.delete_for_project(project['id'])
        check(not storage.page_checks_table.all(), 'cache removed with mission lookups')


def delete_record(kind, rid):
    import main
    old_refresh = main.trigger_background_refresh
    main.trigger_background_refresh = lambda *a, **k: None
    try:
        result = deletion.delete(kind, rid)
        check(result['status'] == 'ok', result)
        deletion.maintain()
    finally:
        main.trigger_background_refresh = old_refresh


def make_board(mid, project_id=None):
    records = page_lookup.for_mission(mid)
    fields, note = boards.build_from_present(dict(title='Summer camps', layout='options',
        slots=[dict(role='Camp')], options=[dict(title=r['title'], items=[dict(slot=0, lookup=r['id'])])
                                          for r in records]), storage.get_mission(mid))
    check(not note, note)
    if project_id is not None: fields['project_id'] = project_id
    return boards.create(fields)


def scenario_deleted_unboarded_mission_leaves_no_finds_on_project_delete():
    with offline() as (mid, project):
        run(mid)
        find_search.search_candidates = lambda *a, **k: {'status': 'error', 'message': 'Provider failed.'}
        run(mid)
        check(len(storage.finds_table.all()) == 2, 'successful and failed find calls exist')
        delete_record('mission', mid)
        check(storage.get_mission(mid) is None, 'real deletion removed mission')
        left_after_mission = list(storage.finds_table.all())
        delete_record('project', project['id'])
        check(storage.get_project(project['id']) is None, 'real deletion removed project')
        check(not storage.finds_table.all() and not left_after_mission, 'unboarded find data survives mission/project deletion')


def scenario_pruned_mission_finds_keep_project_ownership_for_cleanup():
    with offline() as (mid, project):
        run(mid)
        find_search.search_candidates = lambda *a, **k: {'status': 'error', 'message': 'Provider failed.'}
        run(mid)
        storage.update_mission(mid, {'status': 'done', 'finished_at': 1})
        storage.prune_missions(time.time())
        check(storage.get_mission(mid) is None, 'real retention pruning removed mission')
        check(not storage.page_checks_table.all(), 'retention removes raw cache without waiting for project deletion')
        delete_record('project', project['id'])
        check(not storage.finds_table.all() and not page_lookup.for_mission(mid), 'ownership recovers pruned mission finds and lookups')


def scenario_mission_delete_preserves_board_find_metadata_until_project_delete():
    response = candidates()
    response['suggestions_html'] = '<p>Search suggestions</p>'
    with offline(result=response) as (mid, project):
        result = run(mid)
        board = make_board(mid)
        check(storage.page_checks_table.all(), 'read cache exists before mission deletion')
        before = copy.deepcopy(storage.finds_table.all())
        delete_record('mission', mid)
        check(not storage.page_checks_table.all(), 'mission deletion drops raw cache even when board retains lookups')
        check(boards.get(board['id']) and storage.finds_table.all() == before, 'surviving board retains search footer metadata')
        check(storage.finds_table.all()[0]['id'] == result['find'], result)
        delete_record('project', project['id'])
        check(not boards.get(board['id']) and not storage.finds_table.all(), 'project removes board and finds after source mission disappears')


def scenario_surviving_other_project_board_keeps_its_find_footer():
    from test_projects import _make
    from test_subjects import MOM
    with offline() as (mid, project):
        run(mid)
        other = _make('mom', MOM)
        board = make_board(mid, other['id'])
        delete_record('project', project['id'])
        check(storage.get_mission(mid) is None and boards.get(board['id']) and len(storage.finds_table.all()) == 1,
              'surviving board still owns its search footer after the original project and mission are deleted')
        delete_record('project', other['id'])
        check(not storage.finds_table.all(), 'last owning board removal clears finds')


def scenario_who_stored_on_records_and_search_only_fit_from_title():
    result=candidates()
    for row in result['candidates']:row['title']="Girls' Demo shirt"
    with offline(result=result,reader=lambda *a,**k:(_ for _ in ()).throw(ValueError('blocked'))) as (mid,p):
        missions._llm=lambda *a,**k:{**ACTION,'who':"girl, 13, girls' size 14"}
        missions.step(storage.get_mission(mid))
        out=next(s['result_json'] for s in storage.get_mission_steps(mid) if s['name']=='find_options')
        check(out['status']=='ok',out)
        records=page_lookup.for_mission(mid)
        check(all(r['who']=="girl, 13, girls' size 14" for r in records),records)
        check(storage.finds_table.all()[0]['who']==records[0]['who'],'find row')
        check(all(next(f for f in r['facts'] if f['key']=='fit_for')==dict(key='fit_for',label=C.FIT_LABEL,value="Girls'",source='search',url=r['url']) for r in records),records)

def scenario_who_rejects_url_and_money():
    for who in ('x'*61,'https://demo.invalid/girl','girl $40','girl 40 USD',12):
        with offline() as (mid,p):
            out=run(mid,{**ACTION,'who':who})
            check(out['status']=='error' and not storage.finds_table.all(),out)

def scenario_empty_or_null_who_is_absent():
    for who in ('',None,'   '):
        with offline() as (mid,p):
            seen=[];find_search.search_candidates=lambda *a,**kw:seen.append(kw) or candidates()
            result=run(mid,{**ACTION,'who':who})
            check(result['status']=='ok' and not seen[0].get('who'),result)
            check(all(r.get('who') is None for r in page_lookup.for_mission(mid)) and storage.finds_table.all()[0].get('who') is None,'stored as absent')

def scenario_month_override_comes_only_from_stored_mission():
    with offline() as (mid,p):
        seen=[]
        find_search.search_candidates=lambda *a,**k:seen.append(k) or candidates()
        forged={**storage.get_mission(mid),'month_over_ok':True}
        f.run(forged,{**ACTION,'month_over_ok':True},call=lambda *a:{})
        check(not seen[-1].get('allow_over_month'),'caller and planner cannot grant an exception')
        storage.update_mission(mid,dict(month_over_ok=True))
        out=f.run(forged,ACTION,call=lambda *a:{})
        check(out['status']=='ok' and seen[-1]['allow_over_month'] is True,'stored round may exceed cap')

if __name__ == '__main__':
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith('scenario_'):
            try: fn(); print('PASS', name)
            except Exception: failed += 1; print('FAIL', name); traceback.print_exc()
    raise SystemExit(bool(failed))
