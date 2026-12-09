"""Argyle resourcefulness eval: asks with no purpose-built tool, scored on what Argyle did.

Seeds the invented demo household (tools/demo_seed.py) into a fresh temp folder, freezes
the clock at the demo morning, and runs each ask in tools/argyle_eval_cases.json through
agent_router.process_agent_request the way the Argyle DM does. Each ask is scored:

  solved    the reply holds every expected fact (answer asks)
  composed  an action or card ask came back with a card, a phone action or a link
            holding the expected facts
  answered  an action or card ask answered in words only (facts right, nothing to tap)
  gave_up   report_gap(kind='cannot') was called, or the reply says it cannot
  wrong     none of the above: expected facts missing
  error     the model service failed; not counted

Cases may specify a card expectation (kind, catalog id and params subset, or built
part types). Each such row includes card_ok alongside the resourcefulness outcome.

The model key is read at run time from a file outside the repo (--key-file) and only
held in memory; it is never written to the temp store or the results. Only demo data
reaches the model. --stub runs the harness with a model that always gives up, to check
the plumbing without a key.

Run from chauffeur/:
  python tools/argyle_eval.py --key-file <file> --out <folder> [--only id,id] [--limit n]
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = Path(__file__).with_name('argyle_eval_cases.json')
PHONES = {'d0': '555-0100', 'd1': '555-0101'}
OUTCOMES = ('solved', 'composed', 'answered', 'gave_up', 'wrong', 'error')


def _isolate():
    """A fresh chauffeur_demo_ folder; must run before any service import."""
    folder = Path(tempfile.mkdtemp(prefix='chauffeur_demo_')).resolve()
    os.environ['CHAUFFEUR_DATA_DIR'] = str(folder)
    os.environ['CHAUFFEUR_STORAGE'] = 'sqlite'
    os.environ.pop('HA_BASE_URL', None)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    return folder


def _has(text, fact):
    alts = fact if isinstance(fact, list) else [fact]
    low = text.lower()
    return any(str(a).lower() in low for a in alts)


def _date_value(value, today):
    from services.app_cards import weekday_date, WEEKDAYS
    if isinstance(value, str):
        value = value.strip().lower()
    if value in (None, '', 'today'):
        return today.isoformat()
    if value == 'tomorrow':
        return (today + timedelta(days=1)).isoformat()
    name = value[8:] if isinstance(value, str) and value.startswith('weekday:') else value
    if isinstance(name, str) and len(name) == 3:
        name = next((day for day in WEEKDAYS if day.startswith(name)), name)
    return weekday_date(name, today) or value


def _subset(expected, actual):
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(k in actual and _subset(v, actual[k]) for k, v in expected.items())
    return expected == actual


def card_matches(case, res, today):
    """Match the expected card independently of resourcefulness outcomes."""
    expected, actual = case.get('card'), (res or {}).get('card')
    if not isinstance(expected, dict) or not isinstance(actual, dict):
        return False
    if actual.get('kind') != expected.get('kind'):
        return False
    if expected['kind'] == 'app_card':
        if expected.get('card') != actual.get('card'):
            return False
        params = dict(actual.get('params') or {})
        wanted = dict(expected.get('params') or {})
        if 'date' in wanted:
            wanted['date'] = _date_value(wanted['date'], today)
            params['date'] = _date_value(params.get('date'), today)
        if not _subset(wanted, params):
            return False
    elif expected['kind'] == 'built_card':
        parts = {p.get('type') for p in actual.get('parts', []) if isinstance(p, dict)}
        if not set(expected.get('parts') or []).issubset(parts):
            return False
    else:
        return False
    return _subset(case.get('device_action') or {}, (res or {}).get('device_action') or {})


def score(case, res, executed):
    """One outcome for one ask, from the reply and the tools that ran."""
    from services import argyle_gaps
    message = str((res or {}).get('message') or '')
    if (res or {}).get('status') == 'error' and ('AI service' in message or message.startswith('crash:')):
        return 'error'
    gap = any(sig.startswith('report_gap:') and '"kind": "cannot"' in sig for sig in executed) or any(
        sig.startswith('report_gap:') and '"kind"' not in sig for sig in executed)
    card, device = (res or {}).get('card'), (res or {}).get('device_action')
    blob = ' '.join([message, json.dumps(card, default=str) if card else '',
                     json.dumps(device, default=str) if device else ''])
    from urllib.parse import unquote_plus
    blob += ' ' + unquote_plus(blob)  # a place inside a maps link counts
    facts_ok = all(_has(blob, f) for f in case.get('facts') or [])
    if case['want'] == 'answer':
        if facts_ok and not gap:
            return 'solved'
    else:
        tappable = bool(card or device) or any(s in message for s in ('http://', 'https://', 'tel:', 'sms:'))
        # A tool the ask accepts (an in-app message for "text Jordan") is a real solve
        # when it succeeded and carried the facts.
        sent = [sig for sig, r in executed.items() if sig.split(':', 1)[0] in (case.get('ok_tools') or [])
                and isinstance(r, dict) and r.get('status', 'success') == 'success' and not r.get('error')]
        if sent and all(_has(' '.join(sent + [blob]), f) for f in case.get('facts') or []) and not gap:
            return 'composed'
        if case['want'] == 'card' and card and not gap:
            return 'composed'  # built-in cards fill themselves on the phone; their facts are not in the reply
        if facts_ok and tappable and not gap:
            return 'composed'
        if facts_ok and not gap and (case.get('facts') or (
                case['want'] == 'card' and message.strip() and not argyle_gaps.CANNOT_RE.search(message))):
            return 'answered'
    if gap or argyle_gaps.CANNOT_RE.search(message):
        return 'gave_up'
    return 'wrong'


def _stub_model(prompt, tools, system, *, tier='interactive'):
    if 'ALREADY EXECUTED' in prompt:
        return {'message': "I can't do that yet; I've noted it.", 'tool_calls': [], '_model': 'stub'}
    return {'message': '', 'tool_calls': [{'name': 'report_gap', 'arguments': {
        'what_was_asked': 'eval', 'what_was_missing': 'stub', 'kind': 'cannot'}}], '_model': 'stub'}


def run(cases, key=None, stub=False, log=print, pace=6, retries=2, wait=125, partial=None):
    from tools import demo_seed, demo_isolation
    now = demo_seed.demo_morning()
    data, _fake = demo_seed.seed(now.date())
    demo_seed.seed_chore_to_verify()
    # Projects and boards must exist in the same invented store as the asks.
    demo_seed.seed_board()
    from services import storage, agent_router, argyle_gaps
    for did, phone in PHONES.items():
        storage.update_driver_fields(did, {'phone_number': phone})
    if key:
        original = storage.get_settings
        merged = lambda: dict(original(), llm_gemini_api_key=key)  # memory only
        for mod in list(sys.modules.values()):
            if mod is not None and getattr(mod, 'get_settings', None) is original:
                mod.get_settings = merged
    if stub:
        agent_router.call_gemma_with_fallback = _stub_model
    members = {m['id']: m for m in storage.get_all_members()}
    seen = {}
    record_turn = argyle_gaps.record_turn

    def capture(**kw):
        seen['executed'] = dict(kw.get('executed_results') or {})
        return record_turn(**kw)
    argyle_gaps.record_turn = capture
    # Tools import main lazily (pushes, DMs); importing it, and pandas with it, under
    # the frozen clock's datetime stand-ins crashes natively. Load it first.
    import main  # noqa: F401
    rows = []
    for i, case in enumerate(cases):
        capture_time = now.replace(hour=case.get('capture_hour', now.hour))
        with demo_isolation.fixed_clock(capture_time):
            member = members[case['as']]
            started = time.monotonic()
            for attempt in range(retries + 1):
                if attempt:
                    # The free key's per-minute limit parks each model for 120 s.
                    log(f"   {case['id']}: model service busy, waiting {wait}s")
                    time.sleep(wait)
                seen.clear()
                try:
                    res = agent_router.process_agent_request(
                        case['ask'], source='family', acting_member=member, style_member=member,
                        proven=True, focus_key=f'channel:eval-{i}-{attempt}')
                except Exception as exc:  # a crash is a finding, not a stop
                    res = {'status': 'error', 'message': f'crash: {type(exc).__name__}: {exc}'}
                executed = seen.get('executed') or {}
                outcome = score(case, res, executed)
                if outcome != 'error' or stub:
                    break
            time.sleep(0 if stub else pace)
            row = dict(id=case['id'], ask=case['ask'], want=case['want'], outcome=outcome,
                       seconds=round(time.monotonic() - started, 1),
                       tools=[sig.split(':', 1)[0] for sig in executed],
                       message=str(res.get('message') or '')[:400],
                       card=bool(res.get('card')), device_action=res.get('device_action'),
                       reply=dict(body=str(res.get('message') or ''), card=res.get('card'),
                                  device_action=res.get('device_action')),
                       capture_time=capture_time.isoformat(), member_id=case['as'])
            if case.get('card'):
                row['card_ok'] = card_matches(case, res, now.date())
            rows.append(row)
            if partial:  # a run that dies keeps what it measured
                Path(partial).write_text(json.dumps(rows, indent=1, default=str), encoding='utf-8')
            log(f"{i + 1:>2}/{len(cases)} {outcome:<8} {case['id']}  tools={','.join(row['tools']) or '-'}")
    return rows


def summary(rows):
    counted = [r for r in rows if r['outcome'] != 'error']
    tally = {k: sum(1 for r in rows if r['outcome'] == k) for k in OUTCOMES}
    good = tally['solved'] + tally['composed']
    return dict(tally=tally, counted=len(counted), good=good,
                card_ok=sum(r.get('card_ok') is True for r in rows),
                card_expected=sum('card_ok' in r for r in rows),
                good_pct=round(100 * good / len(counted)) if counted else 0)


def markdown(rows, totals, label):
    out = [f'# Argyle resourcefulness eval: {label}', '',
           f"{totals['good']} of {totals['counted']} handled ({totals['good_pct']}%). "
           + ', '.join(f'{k} {v}' for k, v in totals['tally'].items()), '',
           f"Cards matched: {totals['card_ok']}/{totals['card_expected']}.", '',
           '| ask | want | outcome | card_ok | tools | reply |', '|---|---|---|---|---|---|']
    for r in rows:
        reply = r['message'].replace('|', '/').replace('\n', ' ')[:160]
        out.append(f"| {r['ask']} | {r['want']} | {r['outcome']} | {str(r['card_ok']).lower() if 'card_ok' in r else '-'} | {', '.join(r['tools']) or '-'} | {reply} |")
    return '\n'.join(out) + '\n'


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--key-file', help='file holding the Gemini free-tier key (outside the repo)')
    ap.add_argument('--stub', action='store_true', help='always-give-up model; checks the plumbing')
    ap.add_argument('--out', required=True, help='folder for results.json and results.md')
    ap.add_argument('--label', default='baseline')
    ap.add_argument('--only', default='', help='comma-separated case ids')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--pace', type=float, default=6, help='seconds between asks (free-tier per-minute limit)')
    args = ap.parse_args(argv)
    if not args.stub and not args.key_file:
        ap.error('--key-file or --stub is required')
    key = Path(args.key_file).read_text(encoding='utf-8').strip() if args.key_file else None
    cases = json.loads(CASES.read_text(encoding='utf-8'))
    if args.only:
        wanted = set(args.only.split(','))
        cases = [c for c in cases if c['id'] in wanted]
    if args.limit:
        cases = cases[:args.limit]
    out = Path(args.out).resolve()
    folder = _isolate()
    try:
        out.mkdir(parents=True, exist_ok=True)
        rows = run(cases, key=key, stub=args.stub, pace=args.pace,
                   log=lambda line: print(line, flush=True), partial=out / f'{args.label}.partial.json')
    finally:
        try:
            from services import storage
            storage.db.close() if hasattr(storage.db, 'close') else None
        except Exception:
            pass
        shutil.rmtree(folder, ignore_errors=True)
    totals = summary(rows)
    out.mkdir(parents=True, exist_ok=True)
    (out / f'{args.label}.json').write_text(json.dumps(dict(label=args.label, totals=totals, rows=rows),
                                                       indent=1, default=str), encoding='utf-8')
    (out / f'{args.label}.md').write_text(markdown(rows, totals, args.label), encoding='utf-8')
    print(f"{args.label}: {totals['good']}/{totals['counted']} handled ({totals['good_pct']}%) {totals['tally']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
