"""One grounded search, with options linked only to the provider's citations."""
import json
import datetime
import re
import time
from concurrent.futures import ThreadPoolExecutor, wait
from contextvars import ContextVar, copy_context
import urllib.error
import urllib.request
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlsplit

from services import page_facts, storage, web

SEARCH_SECONDS = 180
_search_deadline = ContextVar('find_search_deadline', default=None)


def _remaining():
    deadline = _search_deadline.get()
    seconds = deadline - time.monotonic() if deadline is not None else SEARCH_SECONDS
    if seconds <= 0: raise TimeoutError('The search took too long.')
    return seconds

CANDIDATE_SYSTEM = '''Use Google Search to find specific options a household can choose among. Each option must be one specific thing with its own page: a product page, a business's own site or listing, a session or event page. Never a category page, a search results page, or a list article. Spread the options across different stores or providers where the web allows.
Prefer options for upcoming dates; when a provider has only posted a past season, still list it but give its dates with the year.
Write one option per line, in exactly this format and nothing else:
Title | Store or provider | Label: value; Label: value
Use only the labels you are given, with short values copied from the page or search result. Leave a label out when you could not find it. Plain text only: no intro, no numbering, no markdown, no JSON.'''


def _public_url(url):
    try:
        parsed = urlsplit(url)
        return parsed.scheme.lower() in ('http', 'https') and bool(parsed.hostname) and not parsed.username
    except (ValueError, TypeError):
        return False


def _host(url):
    return (urlsplit(url).hostname or '').lower().removeprefix('www.')


def resolve_first_hop(url: str) -> str:
    """Resolve Google's citation hop, without following the shop's redirects."""
    if not _public_url(url):
        return url
    parsed = urlsplit(url)
    if parsed.hostname not in ('vertexaisearch.cloud.google.com', 'vertexaisearch.google.com') or 'grounding-api-redirect' not in parsed.path:
        return url
    try:
        import requests
        response = requests.head(url, timeout=min(8, _remaining()), allow_redirects=False)
        target = urljoin(url, response.headers.get('Location') or url)
        return target if _public_url(target) else url
    except Exception:
        return url


def norm_url(url: str) -> str:
    """Comparison identity; the original cited URL remains the actual link."""
    try:
        parsed = urlsplit(url)
        query = sorted((k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True)
                       if not k.casefold().startswith('utm_') and k.casefold() not in ('gclid', 'fbclid'))
        host = _host(url)
        if parsed.port:
            host += ':' + str(parsed.port)
        return host + parsed.path.rstrip('/') + ('?' + urlencode(query) if query else '')
    except (ValueError, TypeError):
        return ''


def _fact_name(label):
    normalized = page_facts.normalize([label])[0]
    if not normalized['known']:
        for key, display in page_facts.LABELS.items():
            if label.casefold() == display.casefold():
                return {'key': key, 'label': display, 'known': True}
    return normalized


def parse_lines(text: str) -> list[dict]:
    out, start = [], 0
    for raw in text.splitlines(keepends=True):
        line = raw.rstrip('\r\n')
        clean = re.sub(r'^\s*(?:\d+[.)]\s*|[-*•]\s+)', '', line).replace('**', '').strip()
        pieces = [p.strip() for p in clean.split('|', 2)]
        if len(pieces) == 3 and pieces[0] and pieces[1]:
            named = re.search(r'\[[^\]]+\]\((https?://[^\s)]+)\)|https?://[^\s<>]+', clean)
            named_url = (named.group(1) or named.group(0)).rstrip('.,;') if named else None
            def plain(value):
                return re.sub(r'\[([^\]]+)\]\(https?://[^\s)]+\)', r'\1', value).strip()
            pairs, labels = {}, {}
            for pair in pieces[2].split(';'):
                label, sep, value = pair.partition(':')
                if sep and label.strip() and value.strip() and not label.strip().lower().startswith('http'):
                    key = _fact_name(label.strip())['key']
                    if key:
                        pairs[key] = page_facts.fact_value(key, plain(value))
                        labels[key] = label.strip()
            out.append({'start': start, 'end': start + len(line), 'title': plain(pieces[0]),
                        'store': plain(pieces[1]), 'named_url': named_url, 'pairs': pairs, 'labels': labels})
        start += len(raw)
    return out


def _words(text):
    return set(re.findall(r'[a-z]{3,}', text.casefold()))


def attach(lines, spans: list[dict], allowed_urls: set[str]) -> tuple[list[dict], int]:
    allowed = {norm_url(u): u for u in allowed_urls if _public_url(u)}
    candidates, seen, dropped = [], set(), 0
    for line in lines:
        url = allowed.get(norm_url(line.get('named_url') or ''))
        if not url:
            groups, supporting = {}, set()
            for span in spans:
                cited = span.get('url') or ''
                identity = norm_url(cited)
                if (span['start'] < line['end'] and span['end'] > line['start']
                        and identity in allowed and identity not in supporting):
                    supporting.add(identity)
                    groups.setdefault(_host(cited), []).append(cited)
            chosen = None
            if len(groups) == 1:
                chosen = next(iter(groups))
            elif groups:
                names = re.sub(r'[^a-z0-9]', '', (line['store'] + ' ' + line['title']).casefold())
                matches = []
                for host in groups:
                    labels = host.split('.')
                    label = re.sub(r'[^a-z0-9]', '', labels[-2] if len(labels) > 1 else labels[0])
                    if len(label) >= 4 and label in names:
                        matches.append(host)
                if len(matches) == 1:
                    chosen = matches[0]
                else:
                    ranked = sorted(groups, key=lambda h: len(groups[h]), reverse=True)
                    if len(groups[ranked[0]]) > len(groups[ranked[1]]):
                        chosen = ranked[0]
            if chosen:
                title_words = _words(line['title'])
                url = max(groups[chosen], key=lambda u: len(title_words & _words(unquote(urlsplit(u).path))))
        if not url:
            dropped += 1
            continue
        identity = (norm_url(url), line['title'].casefold())
        if identity in seen:
            continue
        seen.add(identity)
        facts = [{'key': key, 'label': page_facts.LABELS.get(key, page_facts.humanize(line.get('labels', {}).get(key, key))),
                  'value': value, 'source': 'search', 'url': url} for key, value in line['pairs'].items()]
        candidates.append({'title': line['title'], 'store': line['store'], 'url': url, 'facts': facts})
    return candidates, dropped


def gemini_spans(data):
    candidate = (data.get('candidates') or [{}])[0]
    parts = (candidate.get('content') or {}).get('parts') or []
    text = ''.join(p.get('text') or '' for p in parts if not p.get('thought'))
    metadata = candidate.get('groundingMetadata') or {}
    chunks = [(chunk.get('web') or {}).get('uri') or '' for chunk in metadata.get('groundingChunks') or []]
    encoded, supports = text.encode('utf-8'), []
    lines = parse_lines(text)
    used = set()
    for support in metadata.get('groundingSupports') or []:
        segment = support.get('segment') or {}
        start = len(encoded[:max(0, int(segment.get('startIndex') or 0))].decode('utf-8', errors='ignore'))
        end = len(encoded[:max(0, int(segment.get('endIndex') or 0))].decode('utf-8', errors='ignore'))
        indices = [i for i in support.get('groundingChunkIndices') or [] if type(i) is int and 0 <= i < len(chunks)]
        if any(start < line['end'] and end > line['start'] for line in lines):
            used.update(indices)
            supports.append((start, end, indices))
    # Explicit cited links can attach a candidate even when its support is absent.
    named = {norm_url(line['named_url']) for line in lines if line.get('named_url')}
    used.update(i for i, url in enumerate(chunks) if norm_url(url) in named)
    pool = ThreadPoolExecutor(max_workers=4)
    def resolve(url):
        _remaining()  # Queued work cannot start after the shared search deadline.
        return resolve_first_hop(url)
    try:
        pending = {pool.submit(copy_context().run, resolve, chunks[i]): i for i in sorted(used)}
        done, unfinished = wait(pending, timeout=_remaining()) if pending else (set(), set())
        if unfinished:
            for future in unfinished: future.cancel()
            raise TimeoutError('The search took too long.')
        for future in done: chunks[pending[future]] = future.result()
        _remaining()
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    urls = {chunks[i] for i in used if _public_url(chunks[i])}
    spans = [{'start': start, 'end': end, 'url': chunks[index]}
             for start, end, indices in supports for index in indices if chunks[index] in urls]
    return text, spans, urls, metadata.get('webSearchQueries') or [], (metadata.get('searchEntryPoint') or {}).get('renderedContent') or ''


def anthropic_spans(data):
    text, spans, urls, queries = '', [], set(), []
    for block in data.get('content') or []:
        if block.get('type') == 'server_tool_use' and block.get('name') == 'web_search':
            query = (block.get('input') or {}).get('query')
            if query:
                queries.append(query)
        if block.get('type') != 'text':
            continue
        start = len(text)
        text += block.get('text') or ''
        for citation in block.get('citations') or []:
            url = citation.get('url') or ''
            if _public_url(url):
                urls.add(url)
                spans.append({'start': start, 'end': len(text), 'url': url})
    return text, spans, urls, queries, ''


def openai_spans(data):
    text, spans, urls, queries = '', [], set(), []
    for item in data.get('output') or []:
        if item.get('type') == 'web_search_call':
            action = item.get('action') or {}
            queries.extend(action.get('queries') or ([action['query']] if action.get('query') else []))
        if item.get('type') != 'message':
            continue
        for content in item.get('content') or []:
            if content.get('type') != 'output_text':
                continue
            start = len(text)
            text += content.get('text') or ''
            for annotation in content.get('annotations') or []:
                if annotation.get('type') != 'url_citation':
                    continue
                url = annotation.get('url') or ''
                if _public_url(url):
                    urls.add(url)
                    spans.append({'start': start + int(annotation.get('start_index') or 0),
                                  'end': start + int(annotation.get('end_index') or 0), 'url': url})
    return text, spans, urls, queries, ''


def _grounded(provider, model, key, prompt):
    from services import llm, llm_budget
    system = CANDIDATE_SYSTEM if provider == 'gemini' else CANDIDATE_SYSTEM.replace('Google Search', 'web search')
    if provider == 'gemini':
        payload = {'contents': [{'role': 'user', 'parts': [{'text': system + '\n\n' + prompt}]}],
                   'tools': [{'google_search': {}}], 'generationConfig': {'temperature': 0.1}}
        url = web.GEMINI_URL.format(model=model.removeprefix('models/'), key=key)
        headers = {'Content-Type': 'application/json'}
    elif provider == 'anthropic':
        payload = {'model': model, 'max_tokens': 4096, 'system': system,
                   'messages': [{'role': 'user', 'content': [{'type': 'text', 'text': prompt}]}],
                   'tools': [{'type': 'web_search_20260209', 'name': 'web_search', 'max_uses': 3}]}
        url, headers = llm.ANTHROPIC_URL, {'Content-Type': 'application/json', 'x-api-key': key, 'anthropic-version': '2023-06-01'}
    else:
        payload = {'model': model, 'instructions': system, 'input': prompt,
                   'tools': [{'type': 'web_search', 'search_context_size': 'low'}], 'include': ['web_search_call.action.sources']}
        url, headers = llm.OPENAI_URL, {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key}
    request = urllib.request.Request(url, data=json.dumps(payload).encode('utf-8'), headers=headers, method='POST')
    with llm_budget.urlopen(request, timeout=SEARCH_SECONDS) as response:
        data = json.loads(response.read().decode('utf-8'))
    if provider == 'anthropic':
        for block in data.get('content') or []:
            if block.get('type') == 'web_search_tool_result' and isinstance(block.get('content'), dict):
                raise ValueError(block['content'].get('error_code') or 'web_search_error')
    return data


def search_candidates(what: str, facts: list[dict], count: int, api_key: str | None, who=None, allow_over_month=False) -> dict:
    from services import model_pools
    settings = storage.get_settings() or {}
    if not settings.get('web_research_enabled', False):
        return {'status': 'disabled', 'message': 'Web research is disabled (web_research_enabled).'}
    via, provider = settings.get('web_research_via') or 'model', model_pools.provider(settings)
    if via != 'model':
        return {'status': 'unsupported', 'message': 'find_options needs web_research_via set to model; use research and look_up for this route.'}
    if provider not in ('gemini', 'anthropic', 'openai'):
        return {'status': 'unsupported', 'message': 'find_options needs an llm_provider that supports web search; use research and look_up.'}
    own_key = bool(api_key)
    api_key = api_key or model_pools.credentials('heavy', settings)[1]
    if not api_key:
        return {'status': 'no_key', 'message': 'No model API key is configured.'}
    cap = int(settings.get('web_research_cap') or web.DEFAULT_MONTHLY_CAP)
    if web._month_count() >= cap and not allow_over_month:
        return {'status': 'capped', 'message': f"That's {cap} research questions this month."}
    models = [bare for prov, bare in (model_pools.split_model(m) for m in model_pools.models_for('heavy', settings, paid=own_key))
              if prov == provider and not model_pools.is_gemma(bare) and 'haiku' not in bare]
    if not models:
        return {'status': 'error', 'message': 'No model in the configured pool can search the web.'}
    prompt = f"TODAY: {datetime.datetime.now().date().isoformat()}\nFIND: {what}\n" + (f"FOR: {who}\n" if who else '') + f"LABELS: {', '.join(fact['label'] for fact in facts)}\nHOW MANY: {count}"
    web.budget_guard.charge()
    web._month_count(bump=True)
    token = _search_deadline.set(time.monotonic() + SEARCH_SECONDS)
    try:
        data = _grounded(provider, models[0], api_key, prompt)
        _remaining()
        text, spans, urls, queries, html = {'gemini': gemini_spans, 'anthropic': anthropic_spans, 'openai': openai_spans}[provider](data)
        if not text.strip():
            raise ValueError('The search returned no answer.')
        candidates, dropped = attach(parse_lines(text), spans, urls)
        # Keep free-name spelling and disambiguate shared display labels from the request.
        by_label = {fact['label'].casefold(): fact for fact in facts}
        by_key = {fact['key']: fact for fact in facts}
        for candidate in candidates:
            for fact in candidate['facts']:
                wanted = by_label.get(fact['label'].casefold()) or by_key.get(fact['key'])
                if wanted:
                    fact.update(key=wanted['key'], label=wanted['label'])
        return {'status': 'ok', 'candidates': candidates, 'dropped': dropped, 'queries': queries,
                'provider': provider, 'suggestions_html': html}
    except web.budget_guard.BudgetExhausted:
        raise
    except Exception as error:
        return {'status': 'error', 'message': 'The model could not find options: ' + web._plain_error(error)}
    finally:
        _search_deadline.reset(token)
