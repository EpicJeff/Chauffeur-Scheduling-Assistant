"""Offline citation attachment, provider envelopes, and search admission."""
import io
import datetime
import json
from pathlib import Path
from unittest.mock import patch

from harness import check
from services import find_search as f, storage, web, model_pools, llm_budget

FIX = Path(__file__).parent / 'fixtures' / 'find'
SETTINGS = {'web_research_enabled': True, 'llm_gemini_api_key': 'demo-key'}


def _load(name):
    return json.loads((FIX / name).read_text(encoding='utf-8'))


def _attach(text, spans, urls=None):
    return f.attach(f.parse_lines(text), spans, set(urls or [s['url'] for s in spans]))


def scenario_gemini_supported_line_attaches():
    data = _load('gemini_camp.json')
    mapping = _load('gemini_camp.resolved.json')
    with patch.object(f, 'resolve_first_hop', side_effect=lambda u: mapping.get(u, u)):
        text, spans, urls, queries, html = f.gemini_spans(data)
    candidates, dropped = _attach(text, spans, urls)
    check(len(candidates) == 6 and dropped == 0, candidates)
    fact = candidates[0]['facts'][0]
    check(fact['source'] == 'search' and fact['url'] == candidates[0]['url'], fact)
    check(queries and html, 'queries and required Google suggestions survive')


def scenario_unsupported_line_dropped_and_counted():
    text = 'Demo Camp | Springfield Arts | Ages: 6 to 11'
    check(_attach(text, []) == ([], 1), 'no citation means no candidate')


def scenario_typed_url_without_citation_ignored():
    text = '[Demo Camp](https://invented.example/camp) | Springfield Arts | Ages: 6 to 11'
    cited = 'https://springfieldarts.example/camps'
    out, dropped = _attach(text, [{'start': 0, 'end': len(text), 'url': cited}])
    check(out[0]['url'] == cited and not dropped, out)
    check(_attach(text, [], [cited]) == ([], 1), 'typed URL alone proves nothing')


def scenario_two_url_support_without_named_url_dropped():
    text = 'Demo Camp | Springfield Arts | Ages: 6 to 11'
    spans = [{'start': 0, 'end': len(text), 'url': u} for u in
             ['https://directory.example/a', 'https://listings.example/b']]
    check(_attach(text, spans) == ([], 1), 'tied unrelated hosts drop')


def scenario_repeated_support_does_not_inflate_host_plurality():
    text = 'Demo Camp | Springfield Arts | Ages: 6 to 11'
    spans = [{'start': 0, 'end': len(text), 'url': u} for u in
             ['https://directory.example/a', 'https://www.directory.example/a?utm_source=demo',
              'https://listings.example/b']]
    check(_attach(text, spans) == ([], 1), 'repeated normalized URL cannot break a host tie')


def scenario_parses_markdown_shaped_lines():
    text = 'Intro\n1. **[Demo Camp](https://arts.example/camp)** | **Arts** | **Price:** $49; Shipping time: 2 days\n- Other Camp | Arts | Ages: 6 to 11'
    lines = f.parse_lines(text)
    check(len(lines) == 2 and lines[0]['title'] == 'Demo Camp', lines)
    check(lines[0]['store'] == 'Arts' and lines[0]['pairs'] == {'price': '$49', 'shipping': '2 days'}, lines)
    check(lines[0]['named_url'] == 'https://arts.example/camp' and lines[1]['start'] == text.index('- Other'), lines)


def scenario_dedupes_same_url_and_title():
    text = 'Demo Camp | Arts | Ages: 6\nDemo Camp | Arts | Ages: 6\nOther Camp | Arts | Ages: 8'
    url = 'https://arts.example/camps'
    out, dropped = _attach(text, [{'start': 0, 'end': len(text), 'url': url}])
    check(len(out) == 2 and dropped == 0, (out, dropped))
    check(f.norm_url('HTTP://WWW.Arts.Example/camp/?utm_source=x&gclid=a&fbclid=b&day=2') ==
          f.norm_url('https://arts.example/camp?day=2'), 'scheme, www and trackers normalize')


def scenario_spike_fixture_attach_counts():
    for name, expected in [('gemini_heels', 5), ('gemini_heels_one_store', 6), ('gemini_camp', 6), ('gemini_plumber', 6)]:
        mapping = _load(name + '.resolved.json')
        with patch.object(f, 'resolve_first_hop', side_effect=lambda u: mapping.get(u, u)):
            text, spans, urls, _, _ = f.gemini_spans(_load(name + '.json'))
        candidates, dropped = _attach(text, spans, urls)
        check(len(f.parse_lines(text)) == 6 and len(candidates) == expected and dropped == 6 - expected,
              f'{name}: {len(candidates)}/6, dropped={dropped}: {candidates}')
        if name == 'gemini_heels_one_store':
            check(all('/ip/' in c['url'] for c in candidates if c['store'] == 'Walmart'), candidates)
            check(sum(c['store'] == 'Walmart' for c in candidates) == 5 and
                  'dsw.com/product/' in next(c['url'] for c in candidates if c['store'] == 'DSW'), candidates)
        if name == 'gemini_camp':
            check(len({c['url'] for c in candidates}) == 2, candidates)


def scenario_same_site_support_picks_title_path():
    text = 'Demo Low Block Heel | Walmart | Price: $49'
    spans = [{'start': 0, 'end': len(text), 'url': u} for u in
             ['https://www.walmart.com/browse/shoes', 'https://www.walmart.com/ip/Demo-Low-Block-Heel/123']]
    check('/ip/' in _attach(text, spans)[0][0]['url'], 'title path wins within one host')
    named = '[Demo Low Block Heel](https://walmart.com/browse/shoes?utm_campaign=demo) | Walmart | Price: $49'
    out, _ = _attach(named, [{'start': 0, 'end': len(named), 'url': s['url']} for s in spans])
    check('/browse/' in out[0]['url'], 'allowed named URL wins before path scoring')


def scenario_byte_offsets_with_non_ascii():
    text = 'First Camp | Arts | Price: $20 – $30\nSecond Camp | Library | Ages: 8'
    second = text.index('Second')
    raw = {'candidates': [{'content': {'parts': [{'text': text}]}, 'groundingMetadata': {
        'groundingChunks': [{'web': {'uri': 'https://library.example/camp'}}],
        'groundingSupports': [{'segment': {'startIndex': len(text[:second].encode('utf-8')),
                                          'endIndex': len(text.encode('utf-8'))}, 'groundingChunkIndices': [0]}]}}]}
    actual, spans, urls, _, _ = f.gemini_spans(raw)
    check(spans[0]['start'] == second and spans[0]['end'] == len(text), spans)
    out, dropped = _attach(actual, spans, urls)
    check([c['title'] for c in out] == ['Second Camp'] and dropped == 1, (out, dropped))


def scenario_first_hop_resolve_never_follows_store_redirect():
    class Response:
        headers = {'Location': 'https://www.walmart.com/ip/x'}
    redirect = 'https://vertexaisearch.cloud.google.com/grounding-api-redirect/demo'
    import requests
    with patch.object(requests, 'head', return_value=Response()) as head, \
            patch.object(web, '_resolve_url', side_effect=AssertionError('never follow the store')):
        check(f.resolve_first_hop(redirect) == 'https://www.walmart.com/ip/x', 'first hop')
        check(head.call_count == 1 and head.call_args.kwargs['allow_redirects'] is False, head.call_args)
        check(f.resolve_first_hop('https://www.walmart.com/ip/x') == 'https://www.walmart.com/ip/x', 'ordinary URL unchanged')
        check(head.call_count == 1, 'ordinary URL makes no request')


def scenario_anthropic_and_openai_spans():
    for name, parser in [('anthropic_sample.json', f.anthropic_spans), ('openai_sample.json', f.openai_spans)]:
        text, spans, urls, queries, html = parser(_load(name))
        out, dropped = _attach(text, spans, urls)
        check([c['title'] for c in out] == ['Demo Art Camp', 'Demo Science Camp'] and dropped == 1, (name, out, dropped))
        check(len(urls) == 2 and queries == ['Springfield summer camps'] and not html, (urls, queries, html))


def scenario_non_model_route_unsupported():
    for settings in [{**SETTINGS, 'web_research_via': 'brave'}, {**SETTINGS, 'web_research_via': 'serpapi'},
                     {**SETTINGS, 'llm_provider': 'ollama'}]:
        with patch.object(storage, 'get_settings', return_value=settings), \
                patch.object(llm_budget, 'urlopen', side_effect=AssertionError('no network')):
            out = f.search_candidates('camp', [], 6, None)
        check(out['status'] == 'unsupported' and ('web_research_via' in out['message'] or 'llm_provider' in out['message']), out)


def scenario_disabled_and_capped_statuses():
    for settings, count, expected in [({}, 0, 'disabled'), (SETTINGS, 150, 'capped'),
                                      ({'web_research_enabled': True}, 0, 'no_key')]:
        with patch.object(storage, 'get_settings', return_value=settings), patch.object(web, '_month_count', return_value=count), \
                patch.object(llm_budget, 'urlopen', side_effect=AssertionError('no network')):
            out = f.search_candidates('camp', [], 6, None)
        check(out['status'] == expected, out)


def scenario_provider_requests_are_single_grounded_pass():
    from services import page_facts
    for provider, fixture in [('gemini', 'gemini_camp.json'), ('anthropic', 'anthropic_sample.json'), ('openai', 'openai_sample.json')]:
        sent = []
        def respond(req, timeout):
            sent.append((json.loads(req.data), timeout))
            return io.BytesIO(json.dumps(_load(fixture)).encode('utf-8'))
        settings = {**SETTINGS, 'llm_provider': provider, f'llm_{provider}_api_key': 'demo-key'}
        mapping = _load('gemini_camp.resolved.json')
        class LocalDateTime(datetime.datetime):
            @classmethod
            def now(cls, tz=None): return cls(2026, 11, 28, 23, 30)
        with patch.object(datetime, 'datetime', LocalDateTime), \
                patch.object(storage, 'get_settings', return_value=settings), patch.object(web, '_month_count', return_value=0) as month, \
                patch.object(web.budget_guard, 'charge') as charge, patch.object(llm_budget, 'urlopen', side_effect=respond), \
                patch.object(f, 'resolve_first_hop', side_effect=lambda u: mapping.get(u, u)):
            out = f.search_candidates('Springfield summer camps', page_facts.normalize(['ages']), 6, 'paid-demo')
        check(out['status'] == 'ok' and out['provider'] == provider and len(sent) == 1, out)
        body, timeout = sent[0]
        check(timeout == 180 and charge.call_count == 1 and month.call_args.kwargs == {'bump': True}, (timeout, month.call_args))
        sent_text = json.dumps(body)
        check('TODAY: 2026-11-28' in sent_text and
              'Prefer options for upcoming dates; when a provider has only posted a past season, still list it but give its dates with the year.' in sent_text, sent_text)
        if provider == 'gemini':
            check('thinkingConfig' not in body['generationConfig'] and body['tools'] == [{'google_search': {}}], body)
            prompt = body['contents'][0]['parts'][0]['text']
            check(prompt.startswith(f.CANDIDATE_SYSTEM) and 'FIND: Springfield summer camps\nLABELS: Ages\nHOW MANY: 6' in prompt, prompt)
        else:
            check('web search' in (body.get('system') or body.get('instructions')), body)


def scenario_grounded_and_redirects_share_search_deadline():
    from services import page_facts
    now = [100.0]
    def grounded(*args):
        now[0] = 281.0
        return _load('gemini_camp.json')
    with patch.object(storage, 'get_settings', return_value=SETTINGS), \
         patch.object(web, '_month_count', return_value=0), patch.object(web.budget_guard, 'charge'), \
         patch.object(f, '_grounded', side_effect=grounded), \
         patch('time.monotonic', side_effect=lambda: now[0]), \
         patch.object(f, 'resolve_first_hop', return_value='https://demo.test/item') as resolve:
        result = f.search_candidates('camps', page_facts.normalize(['ages']), 6, 'paid-demo')
    check(result['status'] == 'error' and not resolve.called, result)


def scenario_resolves_only_candidate_support_chunks_with_four_workers():
    import threading
    import time
    text = 'Not a candidate\n' + '\n'.join(f'Demo Camp {i} | Arts | Ages: 6' for i in range(8))
    start = len('Not a candidate\n')
    data = {'candidates': [{'content': {'parts': [{'text': text}]}, 'groundingMetadata': {
        'groundingChunks': [{'web': {'uri': f'https://vertexaisearch.cloud.google.com/grounding-api-redirect/{i}'}} for i in range(10)],
        'groundingSupports': [{'segment': {'startIndex': start, 'endIndex': len(text)}, 'groundingChunkIndices': list(range(8))},
                              {'segment': {'startIndex': 0, 'endIndex': start - 1}, 'groundingChunkIndices': [8]}]}}]}
    lock = threading.Lock()
    active, maximum, seen = 0, 0, []
    def resolve(url):
        nonlocal active, maximum
        with lock:
            active += 1; maximum = max(active, maximum); seen.append(url)
        time.sleep(.02)
        with lock: active -= 1
        return url
    with patch.object(f, 'resolve_first_hop', side_effect=resolve), \
         patch.object(web, '_resolve_url', side_effect=AssertionError('must not follow store redirects')):
        f.gemini_spans(data)
    check(len(seen) == 8 and all(not u.endswith(('/8', '/9')) for u in seen), seen)
    check(1 < maximum <= 4, maximum)


def scenario_deadline_prevents_queued_redirect_requests():
    import threading
    from services import page_facts
    text = 'Demo Camp | Arts | Ages: 6'
    data = {'candidates': [{'content': {'parts': [{'text': text}]}, 'groundingMetadata': {
        'groundingChunks': [{'web': {'uri': f'https://vertexaisearch.cloud.google.com/grounding-api-redirect/{i}'}} for i in range(8)],
        'groundingSupports': [{'segment': {'startIndex': 0, 'endIndex': len(text)}, 'groundingChunkIndices': list(range(8))}]}}]}
    barrier = threading.Barrier(4)
    now, seen = [100.0], []
    def resolve(url):
        seen.append(url)
        barrier.wait(2)
        now[0] = 281.0
        return url
    with patch.object(storage, 'get_settings', return_value=SETTINGS), \
         patch.object(web, '_month_count', return_value=0), patch.object(web.budget_guard, 'charge'), \
         patch.object(f, '_grounded', return_value=data), \
         patch('time.monotonic', side_effect=lambda: now[0]), \
         patch.object(f, 'resolve_first_hop', side_effect=resolve):
        result = f.search_candidates('camps', page_facts.normalize(['ages']), 6, 'paid-demo')
    check(result['status'] == 'error' and len(seen) == 4, (result, seen))


def scenario_realweb_search_values_and_free_labels():
    text = ('Demo Plumber | Demo | water_heater_repair: Traditional and tankless water heater repair; '
            'service_fee: Call for quote; Phone: +17349739194; Wi-Fi: Yes')
    out, dropped = _attach(text, [{'start': 0, 'end': len(text), 'url': 'https://demo.test/item'}])
    facts = {fact['key']: fact for fact in out[0]['facts']}
    check(not dropped and facts['water_heater_repair']['label'] == 'Water heater repair', facts)
    check(facts['service_fee']['label'] == 'Service fee' and facts['wi_fi']['label'] == 'Wi-Fi', facts)
    check(facts['water_heater_repair']['value'] == 'Traditional and tankless water heater…', facts)
    check(facts['phone']['value'] == '(734) 973-9194', facts)


def scenario_prompt_has_for_line_when_who():
    from services import page_facts
    seen=[]
    with patch.object(storage,'get_settings',return_value=SETTINGS),patch.object(web,'_month_count',return_value=0),patch.object(web.budget_guard,'charge'),patch.object(f,'_grounded',side_effect=lambda provider,model,key,prompt:seen.append(prompt) or _load('openai_sample.json')):
        f.search_candidates('shirts',page_facts.normalize(['sizes']),3,'paid-demo',who="girl, 13, girls' size 14")
    check("FIND: shirts\nFOR: girl, 13, girls' size 14\nLABELS:" in seen[0],seen)

def scenario_default_monthly_cap_150():
    check(web.DEFAULT_MONTHLY_CAP==150,web.DEFAULT_MONTHLY_CAP)
    with patch.object(storage,'get_settings',return_value=SETTINGS),patch.object(web,'_month_count',return_value=149),patch.object(web.budget_guard,'charge'),patch.object(f,'_grounded',return_value=_load('openai_sample.json')) as grounded:
        f.search_candidates('camps',[],3,'fake')
        check(grounded.called,'new default admits 149th used count')
    with patch.object(storage,'get_settings',return_value={**SETTINGS,'web_research_cap':75}),patch.object(web,'_month_count',return_value=75):
        check(f.search_candidates('camps',[],3,'fake')['status']=='capped','saved cap preserved')

SCENARIOS = [value for name, value in list(globals().items()) if name.startswith('scenario_')]
if __name__ == '__main__':
    import traceback
    failed = 0
    for scenario in SCENARIOS:
        try:
            scenario()
            print('PASS', scenario.__name__)
        except Exception:
            failed += 1
            print('FAIL', scenario.__name__)
            traceback.print_exc()
    print(f'\n{len(SCENARIOS) - failed}/{len(SCENARIOS)} scenarios passed')
    raise SystemExit(bool(failed))
