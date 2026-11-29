"""Search once, enrich cited candidates with bounded, independently sourced checks."""
import copy
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, TimeoutError, wait
from contextvars import copy_context
from tinydb import Query
from services import (boards_contract as C, budget_guard, browse, deletion,
                      find_search, model_pools, page_facts, page_lookup, planned, storage)

SEARCH_SECONDS = find_search.SEARCH_SECONDS
_find_reservations = Counter()


def compact(record):
    return dict(record=record['id'], title=record['title'], store=record['store'],
                checked=record['checked'], facts=[{k: f[k] for k in ('key', 'value', 'source')}
                                                 for f in record['facts']],
                missing=record['missing'], check_note=record['check_note'])


def _find_row(mid, what, wanted, result, project_id, who=None):
    return dict(id='fd_' + uuid.uuid4().hex[:10], mission_id=mid, project_id=project_id, what=what,
                facts=[f['key'] for f in wanted], queries=result.get('queries', []),
                provider=result.get('provider'), suggestions_html=result.get('suggestions_html') or '',
                dropped=result.get('dropped', 0), at=time.time(), who=who)


class _Expired(page_lookup.ReadControl):
    pass


class _Stale(page_lookup.ReadControl):
    pass


def _validate(action):
    who = action.get('who')
    if who is not None and (not isinstance(who,str) or who.strip()):
        from services import boards
        if not isinstance(who,str) or not 1 <= len(who.strip()) <= 60:
            raise ValueError('Say who this is for in 1 to 60 characters.')
        boards._plain_text(who)
    what, facts, count = action.get('what'), action.get('facts'), action.get('count', 6)
    if not isinstance(what, str) or not 1 <= len(what.strip()) <= 200:
        raise ValueError('Give one kind of thing to find in 1 to 200 characters.')
    if (not isinstance(facts, list) or not 1 <= len(facts) <= 6
            or any(not isinstance(f, str) or not f.strip() for f in facts)):
        raise ValueError('Name 1 to 6 short facts that matter for this choice.')
    wanted = page_facts.normalize(facts)
    if any(not f['key'] for f in wanted):
        raise ValueError('Give each fact a name using letters or numbers.')
    wanted = list({f['key']: f for f in wanted}.values())
    if type(count) is not int or not 3 <= count <= 8:
        raise ValueError('Ask for 3 to 8 options.')
    return what.strip(), wanted, count


def _record(candidate, wanted, payload, find_id, mission_id, attempted, *, shared_page=False, who=None):
    final = payload.get('final_url')
    checked = bool(final and not payload.get('note') and page_facts.shows_item(
        candidate['title'], payload['data']['title'], payload['text']))
    note = None if checked else payload.get('note') or C.NOT_THIS_ITEM
    values = payload.get('values', {}) if checked else {}
    generic = payload.get('generic', {}) if checked else {}
    search = {f['key']: f for f in candidate.get('facts', [])}
    facts = []
    for wanted_fact in wanted:
        key = wanted_fact['key']
        if key in search and shared_page:
            fact = {**search[key], 'label': wanted_fact['label'], 'source': 'search', 'url': candidate['url']}
        elif key in values or key in generic:
            fact = dict(key=key, label=wanted_fact['label'], value=values.get(key, generic.get(key, {}).get('value')),
                        source='page', url=final)
            if key not in values and key in generic:
                fact['quote'] = generic[key]['quote']
        elif key in search:
            fact = {**search[key], 'label': wanted_fact['label'], 'source': 'search', 'url': candidate['url']}
        else:
            continue
        if key == 'price' and page_facts.nonpositive_price(fact['value']): continue
        fact['value'] = page_facts.fact_value(key, fact['value'])
        facts.append(fact)
    fit_for = values.get('fit_for') if checked else page_facts.department(candidate['title'])
    facts = [f for f in facts if f['key'] != 'fit_for']
    if fit_for:
        facts.append(dict(key='fit_for',label=C.FIT_LABEL,value=fit_for,source='page' if checked else 'search',url=final if checked else candidate['url']))
    price_fact = next((f for f in facts if f['key'] == 'price'), None)
    price, currency, price_source = None, None, None
    if checked and payload.get('price') is not None and payload['price'] > 0 and not (shared_page and 'price' in search):
        price, currency, price_source = payload['price'], payload['currency'], 'page'
    elif price_fact:
        price, currency = page_facts.parse_price(price_fact['value'], quote=price_fact.get('quote'))
        if price is not None:
            price_source = price_fact['source']
    data = payload.get('data', {}) if checked else {}
    record = dict(id='lk_' + uuid.uuid4().hex[:10], mission_id=mission_id, origin='search',
                  url=candidate['url'], final_url=final, title=candidate['title'],
                  store=candidate.get('store') or data.get('store') or '', image_url=data.get('image_url'),
                  price=price, currency=currency, price_source=price_source, available=data.get('available'),
                  facts=facts, requested=[f['key'] for f in wanted],
                  requested_labels={f['key']: f['label'] for f in wanted},
                  missing=[f['key'] for f in wanted if not any(v['key'] == f['key'] for v in facts)],
                  checked='page' if checked else 'search', check_note=note, find_id=find_id,
                  fetched_at=payload.get('at') or (time.time() if attempted else None),
                  check_attempted=attempted,who=who)
    return record


def run(mission: dict, action: dict, *, call=None) -> dict:
    seconds = {'search': 0.0, 'checks': 0.0}
    try:
        what, wanted, count = _validate(action)
    except (ValueError, AttributeError) as error:
        return {'status': 'error', 'note': str(error), 'seconds': seconds}
    mid = mission['id']
    who = (action.get('who') or '').strip() or None
    month_over_ok = bool((storage.get_mission(mid) or {}).get('month_over_ok'))
    stage = planned.running_work(mission)
    stage_id, pause_rev = (stage['id'] if stage else None), int(mission.get('project_pause_rev') or 0)
    current = lambda: planned.work_is_current(mid, stage_id, pause_rev)
    settings = storage.get_settings() or {}
    cap = settings.get('mission_cap_finds', 6)
    cap = 6 if cap is None else max(0, int(cap))
    with storage.db_lock:
        if not current():
            return {'status': 'stopped', 'note': 'This mission changed while finding options.', 'seconds': seconds}
        used = len(storage.finds_table.search(Query().mission_id == mid))
        if used + _find_reservations[mid] >= cap:
            return {'status': 'capped', 'note': f'This mission has used its {cap} option searches.', 'seconds': seconds}
        _find_reservations[mid] += 1
    stopped, state_lock = threading.Event(), threading.Lock()
    reserved, futures, checks = 0, {}, None
    def failed(status, note, *, attempted=True, result=None):
        # A failed paid attempt still consumes the find allowance. Route/key
        # preflight refusals do not; cancelled work must leave no find row.
        with storage.db_lock, storage.db.transaction():
            deletion.check()
            if not current():
                return {'status': 'stopped', 'note': 'This mission changed while finding options.'}
            if attempted:
                row = _find_row(mid, what, wanted, result or {}, mission.get('project_id'),who=who)
                row.update(status=status, note=note)
                storage.finds_table.insert(row)
        return {'status': status, 'note': note, 'seconds': dict(seconds)}
    try:
        # This is also bounded when an adapter stalls outside its HTTP timeout.
        search_pool = ThreadPoolExecutor(1)
        def search():
            with deletion.acting_for('mission', mid):
                if not current():
                    raise _Stale()
                return find_search.search_candidates(what, wanted, count,
                    model_pools.api_key_for_pool('pro', settings) or None,
                    **({'who':who} if who else {}),
                    **({'allow_over_month':True} if month_over_ok else {}))
        def timed_search():
            started = time.monotonic()
            try:
                return search()
            finally:
                seconds['search'] = float(time.monotonic() - started)
        future = search_pool.submit(copy_context().run, timed_search)
        search_started = time.monotonic()
        try:
            result = future.result(timeout=SEARCH_SECONDS + 10)
        except TimeoutError:
            future.cancel()
            seconds['search'] = float(time.monotonic() - search_started)
            return failed('error', 'The search took too long.')
        except (budget_guard.BudgetExhausted, deletion.Cancelled):
            raise
        except Exception as error:
            return failed('error', str(error)[:250] or 'The search could not find options.')
        finally:
            search_pool.shutdown(wait=False, cancel_futures=True)
        deadline = time.monotonic() + max(0, float(settings.get('find_check_seconds') if settings.get('find_check_seconds') is not None else 90))
        if not current():
            return {'status': 'stopped', 'note': 'This mission changed while finding options.'}
        if result.get('status') != 'ok':
            status = result.get('status', 'error')
            return failed(status, result.get('note') or result.get('message') or 'The search could not find options.',
                          attempted=status not in ('disabled', 'unsupported', 'no_key', 'capped'), result=result)
        candidates = result.get('candidates', [])[:count]
        groups, cached = {}, page_lookup.cached_pages(mid)
        for candidate in candidates:
            groups.setdefault(find_search.norm_url(candidate['url']), []).append(candidate)
        uncached = [key for key in groups if key not in cached]
        reserved = page_lookup.reserve_checks(mid, len(uncached))
        admitted = set(uncached[:reserved])
        attempted, payloads = set(), {}
        renders = 0

        def ensure_active():
            deletion.check()
            if stopped.is_set() or time.monotonic() >= deadline:
                raise _Expired()
            if not current():
                raise _Stale()

        def render(url):
            nonlocal renders
            # page_lookup holds its global Chromium lock at this point.
            ensure_active()
            if renders >= 3:
                raise page_lookup.ReadFailure(C.NOT_IN_TIME)
            renders += 1
            return browse.render_page(url)

        def read(key, group):
            with deletion.acting_for('mission', mid):
                ensure_active()
                if key in cached:
                    payload = copy.deepcopy(cached[key])
                else:
                    # Closing admission and taking the attempt snapshot use the
                    # same lock: a late worker cannot spend an uncounted check.
                    with state_lock:
                        ensure_active()
                        attempted.add(key)
                    try:
                        final, html = page_lookup.read_page(group[0]['url'])
                        ensure_active()
                        payload = dict(final_url=final, data=page_lookup.extract(html, final),
                                       text=page_lookup.page_text(html)[:12000], values=page_facts.structured(html, final),
                                       generic={}, at=time.time())
                        payload['price'], payload['currency'] = page_facts.structured_price(html, final)
                    except (budget_guard.BudgetExhausted, deletion.Cancelled, _Expired, _Stale):
                        raise
                    except Exception as error:
                        return {'note': page_lookup.failure_note(error), 'at': time.time(),
                                'cacheable': getattr(error, 'cacheable', True)}
                ensure_active()
                if not payload.get('note') and any(page_facts.shows_item(c['title'], payload['data']['title'], payload['text']) for c in group):
                    missing = [f for f in wanted if f['key'] not in payload['values'] and f['key'] not in payload['generic']]
                    ensure_active()
                    payload['generic'].update(page_facts.generic(payload['text'], missing, call or page_facts.default_call))
                    ensure_active()
                return payload

        checks_started = time.monotonic()
        try:
            checks = ThreadPoolExecutor(4)
            with page_lookup.render_scope(render):
                for key, group in groups.items():
                    if key not in cached and key not in admitted:
                        payloads[key] = {'note': C.CHECKS_USED}
                    else:
                        futures[checks.submit(copy_context().run, read, key, group)] = key
            done, pending = wait(futures, timeout=max(0, deadline - time.monotonic()), return_when=FIRST_EXCEPTION) if futures else (set(), set())
        finally:
            seconds['checks'] = float(time.monotonic() - checks_started)
        with state_lock:
            stopped.set()
            attempts = set(attempted)
        for future in pending:
            future.cancel()
            payloads[futures[future]] = {'note': C.NOT_IN_TIME}
        for future in done:
            try:
                payloads[futures[future]] = future.result()
            except (budget_guard.BudgetExhausted, deletion.Cancelled):
                raise
            except _Stale:
                return {'status': 'stopped', 'note': 'This mission changed while finding options.'}
            except _Expired:
                payloads[futures[future]] = {'note': C.NOT_IN_TIME}
        if not current():
            return {'status': 'stopped', 'note': 'This mission changed while finding options.'}
        find = _find_row(mid, what, wanted, result, mission.get('project_id'),who=who)
        page_ids = {key: find_search.norm_url(payload['final_url'])
                    if payload.get('final_url') and not payload.get('note') else key
                    for key, payload in payloads.items()}
        page_counts = Counter()
        for key, group in groups.items():
            page_counts[page_ids[key]] += len(group)
        records, counted = [], set()
        for candidate in candidates:
            key = find_search.norm_url(candidate['url'])
            records.append(_record(candidate, wanted, payloads[key], find['id'], mid,
                                   key in attempts and key not in counted,
                                   shared_page=page_counts[page_ids[key]] > 1,who=who))
            counted.add(key)
        with storage.db_lock, storage.db.transaction():
            deletion.check()
            if not current():
                return {'status': 'stopped', 'note': 'This mission changed while finding options.'}
            for record in records:
                storage.lookups_table.insert(record)
            for key, group in groups.items():
                page_lookup.cache_page(mid, [c['url'] for c in group], payloads[key])
            storage.finds_table.insert(find)
            page_lookup.release_checks(mid, reserved)
            reserved = 0
        return dict(status='ok', find=find['id'], records=[compact(r) for r in records],
                    dropped=find['dropped'], queries=find['queries'], provider=find['provider'], seconds=dict(seconds))
    finally:
        with state_lock:
            stopped.set()
        if checks is not None:
            checks.shutdown(wait=False, cancel_futures=True)
        page_lookup.release_checks(mid, reserved)
        with storage.db_lock:
            _find_reservations[mid] -= 1
            if not _find_reservations[mid]:
                del _find_reservations[mid]
