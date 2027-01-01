"""Mission engine — one generic agent loop, many thin doorways.

Spec: docs/superpowers/specs/2026-09-04-mission-engine-design.md.
Laws in force here:
- The engine executes READ tools only. Every write intent becomes an
  action proposal a parent approves on /missions; approval executes on the
  same chat_actions rail every other proposal uses.
- The pro pool (paid key) is reachable only through tier 'mission'; a
  mission never falls back to a free pool — it pauses instead.
- send_direct_message is never offered in any form. Mail drafting goes
  through threads.draft_message, which cannot send.
"""
import datetime
import json
import logging
import os
import re
import threading
import time
from contextlib import nullcontext
from contextvars import ContextVar, copy_context
from copy import deepcopy
from functools import wraps

from services import storage, model_pools, deletion

logger = logging.getLogger(__name__)
_notice_refs = ContextVar('mission_notice_refs', default=())


def _mission_work(function):
    """Keep a mission registered until its synchronous result is handled."""
    first_arg = function.__code__.co_varnames[0]
    @wraps(function)
    def run(*args, **kwargs):
        mission = args[0] if args else kwargs[first_arg]
        mid = mission['id'] if isinstance(mission, dict) else mission
        with deletion.acting_for('mission', mid):
            return function(*args, **kwargs)
    return run


# Shared lifecycle groups: live work, engine work, and questions for a person.
LIVE = ('running', 'browsing', 'waiting_user', 'waiting_retry', 'waiting_step')
RUNNABLE = ('running',)
ATTENTION = ('waiting_user',)

CAPS_DEFAULT = {'launch': 3, 'steps': 40, 'pro_calls': 120}
# Keep the compatibility tick entry point at one step. The independent
# scheduler drains runnable work without delaying notification beats.
STEPS_PER_TICK = 1
WAKE = threading.Event()
STOP = threading.Event()
_run_lock = threading.Lock()


def wake() -> None:
    """Notify the scheduler after work becomes runnable in storage."""
    WAKE.set()


RETRY_DELAY_S = 300
MAX_CONSEC_ERRORS = 3
# A browse (services/browse.py) runs in its own thread while the mission sits
# in `browsing`; a browse step with no result after this long is reclaimed by
# the tick (the thread died, or the process restarted). Longer than the
# runner's own clock (browse.DEFAULT_CAPS['seconds'], 600 s) plus a slow last
# model call, so a live worker is never reclaimed mid-run.
BROWSE_LOST_S = 900
BROWSE_CAP_DEFAULT = 400
_browse_async = True                     # tests run the runner inline
RETENTION_DAYS = 120
# Full subject lookups reach the next planner call once, never storage.
_last_lookups = {}
# A browse must still be about the record the planner read.
_plan_subject = {}

# Default-deny read classification: a registry tool NOT named here is offered
# only in propose-wrapped form. Adding a tool to the registry later leaves it
# write-classed until someone consciously promotes it.
READ_TOOLS = frozenset({
    'list_projects', 'get_project',
    'list_situations', 'explain_situation',
    'get_current_state', 'get_errands', 'get_errand_preferences', 'get_pet_status', 'get_point_balances',
    'get_family_goals', 'get_family_messages', 'list_chores',
    'list_open_findings', 'list_insights', 'list_programs',
    'get_routine_status', 'get_kid_tasks', 'get_shopping_list_items',
    'get_tonights_plate', 'get_meal_rules', 'get_occasion',
    'get_occasion_insights', 'get_occasion_gaps', 'get_run_sheet',
    'get_prep_ahead', 'search_places', 'suggest_gift_ideas',
    'search_mail', 'read_mail', 'find_in_chauffeur',
    'get_calendar_events', 'get_days', 'get_household_tasks', 'get_household_load',
    'get_requests', 'get_assist_coverage', 'list_threads', 'program_progress',
})

# Never offered, not even propose-wrapped. DMs are private space (mind law);
# device control stays on the person's chat/voice rail until mission review.
EXCLUDED_TOOLS = frozenset({'send_direct_message', 'house', 'music', 'house_design'})
EXCLUDED_TOOLS = EXCLUDED_TOOLS | {'house_watch'}


def proposable_tools() -> frozenset:
    from services import agent_tools_v2, chat_actions
    return (frozenset(agent_tools_v2.TOOL_HANDLERS) - READ_TOOLS - EXCLUDED_TOOLS) \
        | frozenset(chat_actions.ADMIN_ACTIONS)


def _bump_call(kind: str, cap: int | None) -> bool:
    """Day-keyed counter, mind's idiom; True = allowed (and counted)."""
    day = datetime.date.today().isoformat()
    key = f'mission_calls:{day}'
    with storage.db_lock:
        counts = dict(storage.get_app_state(key) or {})
        if cap is not None and int(counts.get(kind, 0)) >= cap:
            return False
        counts[kind] = int(counts.get(kind, 0)) + 1
        storage.set_app_state(key, counts)
    return True


def _llm_live(mission: dict, system: str, user: str, settings: dict) -> dict:
    tier = 'mission' if mission.get('tier') != 'flash' else 'mission_flash'
    pool = 'pro' if tier == 'mission' else 'flash'
    api_key = model_pools.api_key_for_pool(pool, settings)
    if not api_key:
        return {'error': 'no api key for pool ' + pool, 'transient': False}
    return model_pools.call_pool_json(tier, api_key, system, user,
                                      settings=settings, timeout_s=120)


# Test seam: scenarios replace this with a scripted fake.
_llm = _llm_live


def _catalog() -> str:
    from services import agent_tools_v2
    lines = []
    for name in sorted(READ_TOOLS):
        schema = agent_tools_v2.TOOL_SCHEMAS.get(name) or {}
        props = ', '.join((schema.get('properties') or {}).keys()) or 'no args'
        lines.append(f"- READ {name}({props})")
    for name in sorted(proposable_tools()):
        schema = agent_tools_v2.TOOL_SCHEMAS.get(name) or {}
        props = ', '.join((schema.get('properties') or {}).keys()) or 'payload'
        lines.append(f"- PROPOSE {name}({props})")
    return '\n'.join(lines)


def _family_context(settings: dict) -> str:
    """The standing facts every mission needs regardless of its goal: where
    home is and who the family is. Deep context stays pull-based (the READ
    tools); this header just stops the model guessing the basics."""
    lines = []
    home = ((settings or {}).get('home_location') or '').strip()
    if home:
        lines.append(f"The family's home is: {home}. 'Here', 'near us', and "
                     "any local search mean that place — never guess a city.")
    try:
        members = [m for m in storage.get_all_members()
                   if not m.get('system') and (m.get('status') or 'active') == 'active']
    except deletion.Cancelled:
        raise
    except Exception:
        members = []
    if members:
        roster = ', '.join(f"{m.get('name')} ({m.get('role') or 'member'})"
                           for m in members if m.get('name'))
        if roster:
            lines.append(f"The family: {roster}.")
    return ('\n'.join(lines) + '\n') if lines else ''


def _system_prompt(now: datetime.datetime, settings: dict = None, mission: dict = None) -> str:
    return (
        f"Today is {now.strftime('%A %Y-%m-%d')}. "
        + _family_context(settings) + about_block(mission) +
        "You are Argyle working a "
        "MISSION for the family: a multi-step goal you advance one action at "
        "a time. You cannot execute changes yourself — every change you want "
        "is a PROPOSAL a parent approves later, and drafted messages are "
        "never sent by you (a person reviews and sends). Never claim "
        "something was sent, booked, or paid that the transcript does not "
        "show (a `submitted` note).\n\n"
        "A user_steer note is the person correcting course and outranks the goal's earlier reading.\n"
        "When the goal names something the family already has and no ABOUT block is above, call find_in_chauffeur first and bind it with the subject action; when ABOUT is above, it is the truth, not the transcript's older reading; a subject_changed note means re-read before acting.\n"
        "Respond with EXACTLY ONE JSON object, one of:\n"
        '{"action":"tool","tool":"<READ tool>","args":{...}}\n'
        '{"action":"interview","template":"<occasion kind or null>","questions":[{"key":"budget","ask":"What is the budget?","kind":"number"}]}\n'
        '{"action":"answers","values":{"<question key>":"<answer or you_decide>"}}\n'
        '{"action":"plan","project":{"title":"<title>","goal":"<goal>","done_when":"<done when>","owner":"<member id>","audience":"private|parents|household","target_date":null},"steps":[{"id":"p1","title":"<person step>","owner":"<member id>","needs":["s1"],"due_date":null}],"stages":[{"id":"s1","kind":"build|work","title":"<title>","why":"<reason>","makes":[],"owner_member_id":null,"goal":"<work goal>","step_budget":4,"needs":[]}]}\n'
        '{"action":"stage","stage_id":"<next pending build>","rows":[{"id":"r1","tool":"<stage-ready tool>","args":{},"summary":"<what changes>","needs":[]}]}\n'
        '{"action":"stage_done","stage_id":"<running work stage>","summary":"<what was done>","found":{}}\n'
        '{"action":"subject","kind":"<kind>","id":"<id from find_in_chauffeur>"}\n'
        '{"action":"propose","tool":"<PROPOSE tool>","args":{...},'
        '"summary":"<one line a parent reads>","why":"<reason>"}\n'
        '{"action":"look_up","url":"<a page you already have>","facts":["<optional fact names to read>"]}\n'
        '{"action":"find_options","what":"<one kind of thing>","who":"girl, 13, girls\' size 14","facts":["price","sizes","shipping"],"count":6}\n'
        '{"action":"present","title":"<title>","layout":"options|compare|list","noun":"<plural, e.g. looks>","slots":[{"role":"<slot>"}],"options":[{"title":"<title>","note":"<one line>","items":[{"slot":0,"record":"<record id>","show":["sizes","shipping"]}]}],"commit":"buy|book|contact|none","summary":"<one line>","next_action":"<optional>"}\n'
        '{"action":"research","question":"<web question>"}\n'
        '{"action":"browse","goal":"<what to learn or do on the site, in words>","site":"<the site, e.g. bodewell.com>",'
        '"start_url":"<optional: to RESUME a capped browse, its stopped_at>"}\n'
        '{"action":"draft","thread_title":"<thread>","intent":"<what the '
        'message should do>"}\n'
        '{"action":"ask_user","question":"<one question>"}\n'
        '{"action":"finish","summary":"<what was achieved + what awaits '
        'approval>","next_action":"<the one thing the person should do next, '
        'short, imperative; optional>","next_action_at":"<YYYY-MM-DD, optional>"}\n'
        '{"action":"give_up","reason":"<honest blocker>"}\n\n'
        "When the goal is to find, choose or compare things, end with present, not finish. "
        "To find things to choose among, use find_options, once per kind of thing (a multi-slot board needs one per slot). Name the facts that matter for the choice. Use research to answer a question, and look_up only for a page you already have. "
        "When the goal names who it is for, pass who. "
        "Never type a URL or price you did not get from a tool. "
        "Show record fact keys, never typed values; price has its own line and is skipped in show. Search-only records still belong on the board. "
        "options: alternatives a person chooses among; with several slots an option is a set that goes together and the total shows; with one slot each option is one thing. "
        "compare: a few things judged on the same attributes, as a table with an item per column. "
        "list: things to gather or do, not to choose among, as a checklist. "
        "A running work stage may end with present in place of stage_done; omit stage_id for a mission final action.\n"
        "A board belongs to the whole mission: a later present adds its options to the same board.\n"
        "Prefer finishing with a small set of strong proposals over endless "
        "research.\n"
        "For a goal needing a plan, interview first (at most two rounds of five), record answers on the mission, then propose stages for approval. "
        "Include an optional project proposal and the person's steps; approval creates the project and checklist. Inside an existing project omit the proposal and append steps. "
        "Step and stage ids must be unique together; needs may name either kind, with no cycles. A body-goal project must belong to an adult and stay private. "
        "Interview answers never change the occasion or kitchen: an approved build stage does that. "
        "Only propose rows for the next pending build stage of an approved plan. Use record ids, or {\"$ref\":\"earlier-row-id\",\"kind\":\"occasion\"} for a newly created record. "
        "Each build is one step; each work stage reserves its step_budget plus one follow-up build, plus two closing steps. Work budgets are at most 12; plans at most seven stages. "
        "Plan and stage approval require the person's buttons; free-text steers never approve them.\n"
        "During a running work stage, pursue CURRENT STAGE with normal reads, research, browse and questions. "
        "Proposals are queued for one follow-up build approval; use stage_done with summary and found when this part is complete.\n"
        "To find a thing's details, search our own mail (search_mail) before "
        "the web. To deal with a company, prefer its official site. Use browse "
        "only for what reading cannot answer, and name the site. Before any "
        "form that wants the family's details, expect a release step and wait "
        "for it. A browse that stops at a wall (a check, a payment field) is a "
        "result, not a failure: the person is handed the link. A browse that was "
        "capped (out of turns or time) is unfinished: resume it ONCE with "
        "start_url set to its stopped_at. Start a browse at the deepest relevant "
        "URL you already know (the scheduling page research found, where a past "
        "browse stopped), not the home page. The thread's earlier notes and next "
        "step ('call them', a past conclusion) are history to verify by browsing, "
        "never facts to repeat: a site needs a phone call only when a browse of it "
        "in THIS mission showed so. Never claim a booking, a price or a slot a "
        "browse did not show, and never finish with 'I found the site' or 'it "
        "requires a phone call' when the goal asked for windows, a fee or a way to "
        "book and you have not browsed: browse, resume, ask the person, or hand "
        "them the link.\n"
        + ("A browse may end needs_submit: a parent is asked to approve the press; wait for it. A `submit_attempt` on the transcript whose "
           "outcome is not confirmed, rejected, continued or failed is a commitment that may have happened: never press again on this "
           "mission; ask the person. After a `submitted` note the thing IS booked: say so, and never book it twice.\n"
           if (settings or {}).get('missions_submit_enabled', True) else
           "Booking is off for this family: a browse never books or submits; hand the person the link instead.\n") +
        "If the outcome is a choice the family must make, use ask_user and "
        "wait for the answer — NEVER finish with a question in your summary; "
        "a finished mission cannot hear replies.\n"
        "If information the goal depends on is missing (a budget, a "
        "preference, who it is for, dates, addresses) and no READ tool "
        "provides it, ask_user EARLY with one precise question — never "
        "guess, and never research around a blank you could just ask "
        "about.\n"
        "Summaries, questions, whys and drafts are PLAIN TEXT — no markdown, "
        "no asterisks, no ** formatting.\n"
        "When the right next move is contacting someone outside the family "
        "(a vendor, a company, a coach), propose create_thread for them — a "
        "person approves it and messages get drafted on that thread "
        "afterwards; say in your summary what the first message should "
        "cover.\n"
        "Available tools:\n" + _catalog()
    )


def _compact(value, limit=900):
    try:
        s = json.dumps(value) if not isinstance(value, str) else value
    except deletion.Cancelled:
        raise
    except Exception:
        s = str(value)
    return s[:limit] + ('…' if len(s) > limit else '')


def _user_prompt(mission: dict) -> str:
    steps = storage.get_mission_steps(mission['id'])
    lines = [f"GOAL: {mission.get('goal')}"]
    if mission.get('origin_kind') == 'thread':
        lines.append(f"(Opened from thread {mission.get('origin_ref')})")
    last_real = max((i for i, s in enumerate(steps)
                     if s.get('kind') in ('browse', 'tool', 'proposal', 'ask', 'draft')), default=-1)
    steers = [s for s in steps[last_real + 1:]
              if s.get('kind') == 'note' and s.get('name') == 'user_steer']
    if steers:
        lines.append("THE PERSON SAID, MID-MISSION (act on this before anything else):")
        lines.extend(f"- {(s.get('result_json') or {}).get('text') or ''}" for s in steers)
    plan = mission.get('plan')
    if plan:
        lines.append(f"PLAN: {plan['state']} (revision {plan['rev']})")
        for q in plan.get('questions', []):
            value = 'you decide' if q.get('you_decide') else q.get('answer')
            lines.append(f"- {q['key']}: {q['ask']} Answer: {value if value is not None else 'unanswered'}")
        for stage in plan.get('stages', []):
            lines.append(f"- {stage['id']} ({stage['kind']}): {stage['title']} — {stage['state']}")
            if stage.get('found') is not None:
                lines.append(f"  Found: {_compact(stage['found'])}")
            if stage['kind'] == 'work' and stage['state'] == 'running':
                lines.append(f"CURRENT STAGE: {stage['title']} — {stage['goal']}")
    lines.append("TRANSCRIPT SO FAR (oldest first):")
    for s in steps[-25:]:
        rj = s.get('result_json')
        if isinstance(rj, dict):
            # Timing is for diagnostics, never recurring planner context.
            rj = {k: v for k, v in rj.items() if k not in ('started_at', 'ended_at', 'seconds')}
        if s.get('name') == 'present_refused' and isinstance(rj, dict):
            rj = {'note': rj.get('note')}
        if s['kind'] == 'browse' and isinstance(rj, dict):
            # The planner reads the outcome, where it stopped and what was
            # learned before the model's prose; the turn ledger is for people.
            rj = {'outcome': rj.get('outcome'), 'stopped_at': rj.get('stopped_at'), 'learned': rj.get('learned'),
                  'wanted_fields': rj.get('wanted_fields'), 'turns': rj.get('turns'), 'text': (rj.get('text') or '')[:500],
                  'submit': {'button': (rj.get('submit') or {}).get('button')} if rj.get('submit') else None,
                  'attempt': {'outcome': (rj.get('attempt') or {}).get('outcome')} if rj.get('attempt') else None}
        lines.append(f"[{s['idx']}] {s['kind']} {s.get('name') or ''} "
                     f"args={_compact(s.get('args_json'), 200)} "
                     f"result={json.dumps(rj, ensure_ascii=False) if s.get('name') in ('look_up', 'find_options') else _compact(rj)}")
    if not steps:
        lines.append("(none yet — plan your first move)")
    lookup = _last_lookups.pop(mission['id'], None)
    if lookup is not None:
        lines.append("LAST LOOKUP (shown once, not kept):")
        lines.append(json.dumps(lookup, ensure_ascii=False))
    from services import page_lookup
    lookups = page_lookup.for_mission(mission['id'])
    if lookups:
        lines.append('LOOKUPS:')
        for record in sorted(lookups, key=lambda r: r.get('fetched_at') or 0):
            title = ' '.join(str(record.get('title') or '').split())[:60]
            store = ' '.join(str(record.get('store') or '').split())
            price = f"{record['price']:g} {record.get('currency') or ''}" if record.get('price') is not None else 'no price'
            facts = '; '.join(f"{f['key']}={f['value']}({f.get('source') or 'page'})" for f in record.get('facts', []))
            if 'facts' not in record:
                facts = price
            missing = ', '.join(record.get('missing') or [])
            lines.append(f"{record['id']} | {title} | {store} | {record.get('checked') or 'page'} | facts {facts} | missing {missing}")
    lines.append("Reply with your ONE next action as JSON.")
    return '\n'.join(lines)


def _close(mission_id: str, status: str, *, finish_delivery=False, **fields) -> dict:
    with storage.db_lock:
        before = deepcopy(storage.get_mission(mission_id) or {})
        if fields.get('paused_by_project', before.get('paused_by_project')) and status in LIVE:
            # Answers and stage changes can prepare work during a project pause,
            # but only resuming the project may make it runnable again.
            fields.setdefault('paused_from', {'status': status, 'retry_at': fields.get('retry_at')})
            if status in RUNNABLE + ('browsing', 'waiting_retry'):
                status = 'waiting_step'
        fields = {'status': status, **fields}
        if status in TERMINAL:
            fields.setdefault('finished_at', time.time())
        written = storage.update_mission(mission_id, fields)
        after = storage.get_mission(mission_id) or {}
        if written and before != after and (status in RUNNABLE or
                before.get('paused_by_project') and not after.get('paused_by_project')):
            wake()
    if written and status == 'waiting_user' and before.get('status') != 'waiting_user':
        from services import argyle_waiting
        argyle_waiting.signal_waiting()
    if status in TERMINAL:
        from services import projects
        projects.on_mission_closed(mission_id, status, fields.get('error') or '')
        if not finish_delivery:
            _announce_pending_board(mission_id)
    from services import situations as _sit
    _sit.touched('mission', mission_id)
    # The thread carries its mission's ask (browse missions §4): when the
    # mission starts or stops waiting on the person, or ends, the thread
    # moved too, so its note is re-asked for with the ask in its facts.
    if before.get('origin_kind') == 'thread' and before.get('origin_ref') and (
            status in ATTENTION + TERMINAL or before.get('status') in ATTENTION):
        _sit.touched('thread', before['origin_ref'])
    return storage.get_mission(mission_id)


def _announce_pending_board(mission_id):
    """A terminal stop still announces work whose last present waited for finish."""
    from services import boards
    with storage.db_lock:
        mission = storage.get_mission(mission_id) or {}
        board_id = mission.get('board_card_pending')
        if not board_id: return
        # Claim before delivery, including when there is no eligible recipient.
        storage.update_mission(mission_id, {'board_card_pending':None})
    board = boards.get(board_id)
    if board is None: return
    present = next(((s.get('result_json') or {}) for s in reversed(storage.get_mission_steps(mission_id))
                    if s.get('name') == 'present'), {})
    text = _board_count_summary(present.get('summary') or '', mission)
    _dm_person(mission, text, card=boards.card(board))


def _match_thread(title: str, mission=None):
    title = (title or '').strip().lower()
    if not title:
        return None
    from services import access
    rows = [t for t in storage.get_threads()
            if access.mission_view(mission or {}, 'thread', t) is not None]
    exact = [t for t in rows if (t.get('title') or '').strip().lower() == title]
    if len(exact) == 1:
        return exact[0]
    sub = [t for t in rows if title in (t.get('title') or '').lower()]
    return sub[0] if len(sub) == 1 else None


def browse_dir(mission_id: str) -> str:
    """Screenshots live under the data dir, never under the moments media
    root (the wall's screensaver draws from there)."""
    d = os.path.join(os.path.dirname(storage.DB_PATH), 'browse', mission_id)
    os.makedirs(d, exist_ok=True)
    return d


def _browse_live(**kw):
    from services import browse
    return browse.run(**kw)


_browse = _browse_live


def _post(dm, argyle, body, card=None):
    from services.agent_tools_v2 import _post_chat_message
    refs = list(_notice_refs.get())
    if ((card or {}).get('project') or {}).get('id'):
        refs.append({'kind': 'project', 'id': card['project']['id']})
    return _post_chat_message(dm, argyle, body, card=card, refs=refs)


def ask_card(mission: dict, *, row: dict | None = None) -> dict | None:
    """Draw the current ask with the mission's own situation options."""
    from services import situations
    # A viewer projection can supply the exact snapshot it authorised.
    row = row if row is not None else situations.load('mission', mission['id'])
    if not row or not (row.get('status') in ATTENTION or verify_open(row)):
        return None
    opts = [o for o in situations._options_mission(row)
            if o['verb'] in ('answer', 'release', 'submit', 'verify', 'approve_plan', 'run_stage')]
    if not opts:
        return None
    asked = next((s for s in reversed(row.get('steps') or []) if s.get('kind') == 'ask'), None)
    if not asked:
        return None
    result = asked.get('result_json') or {}
    card = {'kind': 'mission_ask', 'mission_id': mission['id'], 'ask_id': asked['id'],
            'ask': asked.get('name'), 'question': result.get('question'),
            'goal': mission.get('goal'), 'state': 'open', 'options': opts}
    card.update({k: result[k] for k in ('site', 'url', 'facts', 'button', 'fields', 'values') if k in result})
    plan = row.get('plan') or {}
    if asked['name'] == 'interview':
        from services import planned
        card['questions'] = planned._remaining(plan)[:planned.CAPS['questions']]
    elif asked['name'] == 'plan':
        card['stages'] = plan.get('stages', [])
        kind, pid, _ = subject_of(row)
        project = storage.get_project(pid) if kind == 'project' else None
        if project is None and row.get('project_id'):
            # The mission's own project (front door §1): a person's project is
            # named as it stands; a wrapper shows the plan's shape when it has one.
            home = storage.get_project(row['project_id'])
            if home and (not home.get('wrapped_from') or not plan.get('project')):
                project = home
        from services import access
        if access.mission_view(row, 'mission', row) is not None:
            card['project'] = ({k: project.get(k) for k in ('id', 'title', 'goal', 'done_when')}
                               if project else plan.get('project'))
        card['steps'] = plan.get('steps', [])
    elif asked['name'] == 'stage':
        stage = next((s for s in plan.get('stages', []) if s['id'] == result.get('stage_id')), {})
        card['rows'] = stage.get('rows', [])
        if stage.get('kind') == 'work':
            card.update(kind='work', goal=stage.get('goal'), stage_kind='work',
                        work_goal=stage.get('goal'), found=stage.get('found'))
    elif asked['name'] == 'stage_check':
        card['rows'] = result.get('rows', [])
    return card


def _card_moved(message: dict) -> None:
    """An open phone redraws a settled card (the same SSE a new message fires);
    main is the running app module and absent in tests."""
    try:
        import main as _main
        channel = storage.get_channel(message.get('channel_id')) or {}
        recipients = channel.get('member_ids') if channel.get('kind') in ('dm', 'group') else None
        _main._push_message_event(message.get('channel_id'), recipients)
    except deletion.Cancelled:
        raise
    except Exception:
        pass


def settle_ask_cards(mission_id, ask_id, outcome: str) -> None:
    """All copies of an ask follow its decision. Safe to repeat; never raises."""
    try:
        asked = next((s for s in storage.get_mission_steps(mission_id)
                      if s.get('kind') == 'ask' and s['id'] == ask_id), None)
        for message_id in (asked or {}).get('chat_message_ids') or []:
            try:
                with storage.db_lock:
                    card = (storage.get_chat_message(message_id) or {}).get('card')
                    if card and card.get('kind') == 'mission_ask' and card.get('ask_id') == ask_id:
                        storage.update_chat_message_card(message_id, {
                            **card, 'state': 'answered', 'outcome': outcome, 'options': []})
                        _card_moved(storage.get_chat_message(message_id) or {})
            except deletion.Cancelled:
                raise
            except Exception as e:
                logger.warning(f"[missions] card settlement failed: {e}")
    except deletion.Cancelled:
        raise
    except Exception as e:
        logger.warning(f"[missions] card settlement failed: {e}")


def subject_of(mission: dict) -> tuple:
    """A thread-origin mission always reads its subject from the thread."""
    row = mission or {}
    if row.get('origin_kind') == 'thread' and row.get('origin_ref'):
        row = storage.get_thread(row['origin_ref']) or {}
    if not row.get('subject_kind'):
        return (None, None, 0)
    return (row['subject_kind'], row.get('subject_id'), int(row.get('subject_rev') or 0))


def read_viewer(mission: dict) -> dict:
    """Generic reads may store only what the transcript's audience may see."""
    from services import access
    return access.mission_reader(mission)


def _finder(mission: dict) -> dict | None:
    """Read as the creator who still has access, else the parent of record."""
    from services import situations
    member = storage.get_member((mission or {}).get('created_by') or '')
    return member if member and storage.member_has_access(member) else situations.parent_of_record()


def about_block(mission: dict) -> str:
    """Fresh subject context for this call only, authorised as the finder."""
    from services import subjects
    kind, sid, _ = subject_of(mission)
    if not kind:
        return ''
    ctx = subjects.context(kind, sid, _finder(mission))
    if ctx is None:
        return "ABOUT: the subject is not readable here; do not guess its contents.\n"
    row = subjects.load(kind, sid)
    if row is None:
        return "ABOUT: the subject is not readable here; do not guess its contents.\n"
    title = subjects.title_of(kind, row)
    facets = ', '.join(subjects.facets(kind)) or 'none'
    return (f'ABOUT: {kind} "{title}"\n{ctx}\n'
            f'(This is the record as it stands now; it outranks anything older in the transcript. '
            f'Facets you can read with find_in_chauffeur: {facets}.)\n')


def _done_card(mission: dict) -> dict:
    from services import occasions, boards
    kind, sid, _ = subject_of(mission)
    drafts = []
    checks = []
    for stage in mission['plan'].get('stages', []):
        for row in stage.get('rows', []):
            if row.get('state') == 'uncertain':
                checks.append(f"Check: {row.get('summary') or row['id']}")
            if row.get('tool') == 'draft_message' and row.get('state') == 'done':
                result = row.get('result') or {}
                drafts.append({'to': result.get('to', (row.get('args') or {}).get('to')),
                               'words': result.get('words', (row.get('args') or {}).get('words'))})
    board_ids = dict.fromkeys((s.get('result_json') or {}).get('board_id')
                             for s in storage.get_mission_steps(mission['id']) if s.get('name') == 'present')
    board_ids = dict.fromkeys(bid if boards.get(bid) else mission.get('board_id') for bid in board_ids if bid)
    return {'kind': 'mission_done', 'mission_id': mission['id'],
            'boards': [{'board_id': b['id'], 'project_id': b['project_id'], 'title': b['title']}
                       for bid in board_ids if bid and (b := boards.get(bid))],
            'summary': _board_count_summary(mission.get('summary') or '', mission, include_lines=False), 'drafts': drafts,
            'open': checks + ([str(g['label']) for g in occasions.gap_report(sid).get('gaps', [])]
                              if kind == 'occasion' else [])}


def _dm_person(mission: dict, text: str, card=None) -> None:
    """One message to whoever started the mission (the parents when nobody
    did), in their Argyle DM. Never raises."""
    refs = [{'kind': 'mission', 'id': mission['id']}]
    if mission.get('origin_kind') == 'thread' and mission.get('origin_ref'):
        refs.append({'kind': 'thread', 'id': mission['origin_ref']})
    if mission.get('subject_kind') in deletion.KINDS and mission.get('subject_id'):
        refs.append({'kind': mission['subject_kind'], 'id': mission['subject_id']})
    for stage in (mission.get('plan') or {}).get('stages') or []:
        for row in stage.get('rows') or []:
            for created in (row.get('result') or {}).get('created') or []:
                if created.get('kind') in deletion.KINDS and created.get('id'):
                    ref = {'kind': created['kind'], 'id': created['id']}
                    from services import access
                    target = deletion._load(ref['kind'], ref['id'])
                    if not target or access.gone(ref['kind'], target):
                        continue  # Deleted stage work must not mute later mission asks.
                    if ref not in refs:
                        refs.append(ref)
    token = _notice_refs.set(tuple(refs))
    try:
        steps = storage.get_mission_steps(mission['id'])
        newest = next((s for s in reversed(steps) if s.get('kind') == 'ask'), None)
        for step in steps:
            if step.get('kind') != 'ask' or step['id'] == (newest or {}).get('id'):
                continue
            if any(((storage.get_chat_message(i) or {}).get('card') or {}).get('state') == 'open'
                   for i in step.get('chat_message_ids') or []):
                settle_ask_cards(mission['id'], step['id'], 'Moved on')
        if card is None:
            card = (_done_card(mission) if mission.get('status') == 'done' and mission.get('plan')
                    else ask_card(mission))
        if card and card.get('kind') == 'work':
            # Chat rendering and settlement share the mission-ask envelope.
            card = {**card, 'kind': 'mission_ask', 'stage_kind': 'work'}
        argyle = storage.ensure_argyle_member()
        from services import access
        who = storage.get_member(mission.get('created_by') or '') if mission.get('created_by') else None
        if access.restricted(access.home_project(mission)):
            people = [storage.get_member(mid) for mid in access.private_recipients('mission', mission)]
            if not who and not people:
                people = [m for m in storage.get_all_members() if m.get('role') == 'parent' and not m.get('system')]
        else:
            people = [who] if who else [m for m in storage.get_all_members() if m.get('role') == 'parent' and not m.get('system')]
        def owns_choice(member):
            return bool(card and card.get('ask') == 'program_choice' and any(
                planned.may_answer_program_choice(mission, (o.get('payload') or {}).get('choice_id'), member)
                for o in card.get('options') or []))
        from services import boards
        delivered_board = boards.get(card.get('board_id')) if card and card.get('kind') == 'board' else None
        def sees_board(member):
            return bool(delivered_board and boards.can_see(delivered_board,member))
        from services import planned
        if who and (owns_choice(who) or sees_board(who)) and not any(m and m['id'] == who['id'] for m in people):
            people.append(who)
        requester = storage.get_member(mission.get('board_requester_id')) if mission.get('board_requester_id') else None
        if requester and sees_board(requester) and not any(m and m['id']==requester['id'] for m in people):
            people.append(requester)
        people = [m for m in people if m and access._active(m)
                  and (access.record_visible('mission', mission, m) or owns_choice(m) or sees_board(m))]
        for m in people:
            from services import planned
            keeper = planned.is_keeper(mission, m)
            choice_card = owns_choice(m)
            board_only = sees_board(m) and not access.record_visible('mission',mission,m)
            recipient_card = None if keeper and not choice_card and not board_only else card
            if recipient_card and recipient_card.get('project'):
                project = recipient_card['project']
                project = storage.get_project(project.get('id')) or project
                if not access.project_visible(project, m):
                    recipient_card = None
            body = 'Argyle needs a parent to look at your mission.' if keeper and not choice_card else text
            if board_only: body = boards.spoken(delivered_board)
            with storage.db_lock:
                channel = storage.get_or_create_dm(argyle['id'], m['id'])
                carries_board = card and (card.get('kind') == 'board' or card.get('boards'))
                if carries_board and not boards.card_readable(card,channel['id']):
                    body = 'Your mission is done.' if mission.get('status') == 'done' else 'Your mission has an update.'
                    recipient_card = None
                message = _post(channel, argyle, body, card=recipient_card)
                if recipient_card and message and message.get('id'):
                    ids = ([recipient_card['board_id']] if recipient_card.get('kind') == 'board' else
                           [line['board_id'] for line in recipient_card.get('boards') or []])
                    for bid in dict.fromkeys(ids):
                        board = boards.get(bid)
                        if board:
                            ref = dict(id=message['id'],kind=recipient_card['kind'],note=recipient_card.get('note'))
                            boards.update(board['id'],board['version'],lambda b:b.setdefault('card_messages',[]).append(ref))
            if recipient_card and card.get('ask_id') and message and message.get('id'):
                with storage.db_lock:
                    asked = next(s for s in storage.get_mission_steps(mission['id']) if s['id'] == card['ask_id'])
                    ids = list(asked.get('chat_message_ids') or [])
                    ids.append(message['id'])
                    # Keep delivery metadata out of the result hashed by voice approval.
                    storage.update_mission_step(asked['id'], {'chat_message_ids': ids})
    except deletion.Cancelled:
        raise
    except Exception as e:
        logger.warning(f"[missions] DM failed: {e}")
    finally:
        _notice_refs.reset(token)


def course_card(run: dict, curriculum: dict) -> dict:
    """The DM course card (programs spec §7): what the chat just made, with
    Preview (the course page) and Set it up bound to THIS run -- the sheet
    configures and approves it; it never creates a second one."""
    from services import library
    member = storage.get_member(run.get('member_id')) or {}
    counts = {}
    for lesson in curriculum.get('lessons') or []:
        counts[lesson.get('phase_id')] = counts.get(lesson.get('phase_id'), 0) + 1
    return {'kind': 'program_course', 'type': 'program_setup', 'library_id': curriculum['id'], 'run_id': run['id'],
            'project_id': run.get('project_id'), 'for_member_id': run.get('member_id'),
            'for_name': member.get('name') or '', 'title': curriculum.get('title') or '',
            'source_line': library.source_line(curriculum),
            'phases': [{'name': p.get('name') or '', 'lessons': counts.get(p.get('id'), 0)}
                       for p in curriculum.get('phases') or []],
            'setup': {'run_id': run['id'], 'project_id': run.get('project_id')}}


def post_course_card(mission: dict, run_id: str, actor: dict) -> None:
    """After a chat-made program (Use, Make new, or a no-match curation), its
    course card goes to the person who made it happen and to whoever started
    the mission, each only if they can see the run. Voice keeps its deferred
    notice instead (library spec §3). Never raises."""
    from services import access, library
    try:
        if (mission or {}).get('interaction') == 'voice':
            return
        run = storage.get_program(run_id)
        curriculum = storage.get_library_program((run or {}).get('library_id'))
        if not run or not curriculum or access.gone('program', run):
            return
        card = course_card(run, curriculum)
        people = [actor, storage.get_member((mission or {}).get('created_by') or '')]
        seen, argyle = set(), storage.ensure_argyle_member()
        refs = ([{'kind': 'mission', 'id': mission['id']}] if mission else []) + [{'kind': 'library', 'id': curriculum['id']},
                {'kind': 'program', 'id': run['id']}]
        token = _notice_refs.set(tuple(refs))
        try:
            for m in people:
                m = storage.get_member((m or {}).get('id') or '')
                if not m or m['id'] in seen or not access._active(m) or not access.record_visible('program', run, m):
                    continue
                seen.add(m['id'])
                who = 'you' if m['id'] == run.get('member_id') else (card['for_name'] or 'them')
                _post(storage.get_or_create_dm(argyle['id'], m['id']), argyle,
                       f"{card['title']} is ready for {who}. Preview it, or set up the days.",
                       card={**card, 'can_edit': library.can_edit(curriculum, m)})
        finally:
            _notice_refs.reset(token)
    except deletion.Cancelled:
        raise
    except Exception as e:
        logger.warning(f"[missions] course card failed: {e}")


def _released_for(mission: dict, site: str) -> dict:
    """The contact-card values a parent already released to this site in
    this mission (one approval per site per mission)."""
    from services import browse as _b
    card = _b.contact_card()
    for r in mission.get('releases') or []:
        if r.get('site') == _b._domain(f'https://{site}' if '://' not in site else site):
            if (r.get('approval_context') or {}).get('channel') == 'voice':
                return dict(r.get('approved_values') or {})
            return {f: card[f] for f in r.get('fields') or [] if f in card}
    return {}


# --- the submit gate (spec 2026-10-11) ----------------------------------------

BOOK_WORDS = re.compile(r'(book|schedul|appointment|reserv)', re.I)
UNRESOLVED = (None, 'unknown')


def attempts_for(mission_id: str) -> list:
    """Every submit_attempt on the mission, oldest first, each with its step id."""
    out = []
    for s in storage.get_mission_steps(mission_id):
        if s.get('kind') == 'note' and s.get('name') == 'submit_attempt' and isinstance(s.get('result_json'), dict):
            out.append({**s['result_json'], 'step_id': s['id']})
    return out


def _write_attempt(step_id: str, data: dict) -> None:
    storage.update_mission_step(step_id, {'result_json': {k: v for k, v in data.items() if k != 'step_id'}})


def _submit_verb(record: dict, goal: str) -> str:
    text = ' '.join([record.get('button') or '', record.get('intent') or '', goal or ''])
    return 'book' if BOOK_WORDS.search(text) else 'submit'


def submit_question(domain: str, verb: str, facts: dict, button: str) -> str:
    """Deterministic (spec §2): '{Book|Submit} at {domain}: {facts} (button '{button}')?'"""
    lead = 'Book' if verb == 'book' else 'Submit'
    vals = [str(v) for v in (facts or {}).values() if str(v).strip()]
    if vals:
        return f"{lead} at {domain}: {', '.join(vals)} (button '{button}')?"
    return f"{lead} at {domain} with the button '{button}'?"


def _on_attempt_for(mission_id: str, step_id: str):
    """The runner's authorization and record, in one lock (spec §2): this
    browse is live, its approval is this ask and unspent, no attempt on the
    mission is unresolved; then the attempt note and the spent mark."""
    def on_attempt(record: dict) -> bool:
        with storage.db_lock:
            mission = storage.get_mission(mission_id)
            if not mission or mission.get('status') != 'browsing':
                return False
            steps = storage.get_mission_steps(mission_id)
            newest = next((s for s in reversed(steps) if s.get('kind') == 'browse'), None)
            if not newest or newest['id'] != step_id:
                return False
            args = dict(newest.get('args_json') or {})
            if not args.get('approved_ask_id') or args.get('approved_ask_id') != record.get('ask_id') or args.get('approval_spent'):
                return False
            if any(a.get('outcome') in UNRESOLVED for a in attempts_for(mission_id)):
                return False
            storage.update_mission_step(step_id, {'args_json': {**args, 'approval_spent': True}})
            storage.add_mission_step(mission_id, {'kind': 'note', 'name': 'submit_attempt',
                                                  'result_json': {'ask_id': record.get('ask_id'), 'browse_step_id': step_id, 'button': record.get('button'),
                                                                  'url': record.get('url'), 'state': record.get('state') or {}, 'pressed_at': record.get('pressed_at') or time.time(),
                                                                  'outcome': None, 'text': ''}})
        return True
    return on_attempt


def _ask_by_id(mission_id: str, ask_id: str):
    if not ask_id:
        return None
    return next((s for s in storage.get_mission_steps(mission_id) if s.get('kind') == 'ask' and s['id'] == ask_id), None)


def _confirmation_number(text: str) -> str:
    m = re.search(r'confirmation\s*(?:number|#|code|no\.?)?\s*[:#]?\s*([A-Z0-9-]{4,})', text or '', re.I)
    return m.group(1) if m else ''


def _resolve_attempts(mission_id: str, step_id: str, report: dict, live: bool) -> None:
    """The report's attempts onto their notes: `attempt` and every record in
    `attempts_extra` (an unasked press beside an approved one). A human
    resolution is never overwritten; an unasked attempt is added after the
    fact; only `on_attempt` mints an approved attempt's note, so a reported
    attempt with no note is never invented here. Then, always, a pending
    attempt on this step with nothing said about it is unknown now (nothing
    is left to the reclaim). Under db_lock: each note is a read-modify-write
    that a parent's verify tap (same lock) must never interleave with."""
    with storage.db_lock:
        _resolve_attempts_locked(mission_id, step_id, report, live)


def _resolve_attempts_locked(mission_id: str, step_id: str, report: dict, live: bool) -> None:
    reps = [r for r in [report.get('attempt')] + list(report.get('attempts_extra') or []) if isinstance(r, dict)]
    for rep in reps:
        if rep.get('unasked'):
            storage.add_mission_step(mission_id, {'kind': 'note', 'name': 'submit_attempt',
                                                  'result_json': {'ask_id': None, 'browse_step_id': step_id, 'button': rep.get('button') or '', 'url': rep.get('url') or '',
                                                                  'state': rep.get('state') or {}, 'pressed_at': rep.get('pressed_at') or time.time(), 'outcome': 'unknown',
                                                                  'text': (rep.get('text') or '')[:500], 'unasked': True}})
            continue
        for a in attempts_for(mission_id):
            if a.get('browse_step_id') != step_id or a.get('unasked') or a.get('ask_id') != rep.get('ask_id'):
                continue
            if a.get('resolved_by'):
                late = list(a.get('late_reports') or []) + [{'outcome': rep.get('outcome') or 'unknown', 'text': (rep.get('text') or '')[:300], 'ts': time.time()}]
                _write_attempt(a['step_id'], {**a, 'late_reports': late})
                if (rep.get('outcome') or 'unknown') != a.get('outcome'):
                    storage.add_mission_step(mission_id, {'kind': 'note', 'name': 'late_evidence',
                                                          'result_json': {'note': f"the browser later reported '{(rep.get('text') or rep.get('outcome') or '')[:120]}'; "
                                                                                  f"{a['resolved_by'].get('name') or 'the parent'}'s answer stands"}})
            else:
                _write_attempt(a['step_id'], {**a, 'outcome': rep.get('outcome') or 'unknown', 'text': (rep.get('text') or '')[:500]})
    if live:
        for a in attempts_for(mission_id):
            if a.get('browse_step_id') == step_id and a.get('outcome') is None:
                _write_attempt(a['step_id'], {**a, 'outcome': 'unknown'})


def _changed_lead(line: str) -> str:
    """'selected: Thu (approved: Tue)' reads 'selected Thu (approved: Tue)'."""
    return re.sub(r'^(\w+):\s*', r'\1 ', (line or '').strip())


def _submit_ask(mission: dict, args: dict, report: dict) -> None:
    from services import browse as _b
    rec = report['submit']
    site = args.get('site') or ''
    domain = _b._domain(rec.get('url') or f'https://{site}')
    verb = _submit_verb(rec, mission.get('goal'))
    # The price is part of what is approved: when the model's facts name no
    # amount (an approved re-run often has none), the page's own prices do.
    qfacts = dict(rec.get('facts') or {})
    prices = list(dict.fromkeys((rec.get('state') or {}).get('prices') or []))
    if prices and not any(_b.MONEY.search(str(v)) for v in qfacts.values()):
        qfacts['price'] = ', '.join(prices)
    q = submit_question(domain, verb, qfacts, rec.get('button') or 'the button')
    changed = list(report.get('changed') or [])
    # A re-ask names everything that moved, not only the first thing; the
    # bare "text: changed" is implied by any other line and said alone otherwise.
    lead = [_changed_lead(c) for c in changed if (c or '').strip() != 'text: changed']
    if lead:
        q = f"The page changed: {'; '.join(lead)}. {q}"
    elif changed:
        q = f"The page changed since you approved. {q}"
    storage.add_mission_step(mission['id'], {'kind': 'ask', 'name': 'submit',
                                             'result_json': {'question': q, 'verb': verb, 'site': domain, 'url': rec.get('url'), 'button': rec.get('button'),
                                                             'state': rec.get('state') or {}, 'display': rec.get('display') or '', 'facts': rec.get('facts') or {},
                                                             'intent': rec.get('intent') or '', 'filled': report.get('filled') or {}, 'changed': changed,
                                                             'browse': {'goal': args.get('goal'), 'site': site, 'start_url': rec.get('url'),
                                                                        'released': _released_for(mission, site)}}})
    _close(mission['id'], 'waiting_user')
    # The approve button reads the question itself (never a blind "Book it"), so the DM points at the question.
    what = 'booking question' if verb == 'book' else 'question'
    _dm_person(mission, f"{q} (mission: {mission.get('goal')}). Tap the {what} here, on the Missions page or the thread card to approve it, "
                        f"or I'll finish it myself / Stop there.")


VERIFY_TAIL = " (Tap It went through / It did not go through here, on the Missions page or the thread card.)"


def _add_verify_ask(mission_id: str, attempt: dict, payment: bool = False) -> str:
    """The verify ask's step alone (storage only, safe under db_lock); returns the question."""
    url, button = attempt.get('url') or '', attempt.get('button') or 'the button'
    if payment:
        q = f"I pressed '{button}' at {url}; the page then asked for payment, which I never enter. Check whether the request went through, then tell me below."
    else:
        q = f"I pressed '{button}' at {url} and could not read whether it went through. Check your email or the site, then tell me below."
    ask = (_ask_by_id(mission_id, attempt.get('ask_id')) or {}).get('result_json') or {}
    storage.add_mission_step(mission_id, {'kind': 'ask', 'name': 'verify',
                                          'result_json': {'question': q, 'attempt_step_id': attempt['step_id'], 'button': button, 'url': url,
                                                          'facts': ask.get('facts') or {}, 'display': ask.get('display') or '', 'payment': bool(payment)}})
    return q


def _verify_ask(mission: dict, attempt: dict, payment: bool = False) -> None:
    """The press happened and nobody can read whether it went through: the
    parent says (spec §2). An unasked attempt has no submit ask behind it."""
    q = _add_verify_ask(mission['id'], attempt, payment)
    _close(mission['id'], 'waiting_user')
    _dm_person(mission, q + VERIFY_TAIL)


def _unverified_handoff(mission: dict, report: dict) -> None:
    """The runner reported a press (submitted / submit_unknown) and no attempt
    on this step backs it: nothing is counted as booked; the person checks."""
    att = report.get('attempt') or {}
    url = att.get('url') or report.get('stopped_at') or ''
    button = att.get('button') or 'a button'
    q = (f"The browser reported pressing '{button}' at {url}, but no approved press is on record, so I am not counting "
         f"anything as booked. Check your email or the site and tell me what you found.")
    storage.add_mission_step(mission['id'], {'kind': 'ask', 'name': 'handoff',
                                             'result_json': {'question': q, 'url': url, 'filled': report.get('filled') or {}, 'reason': 'unverified press'}})
    _close(mission['id'], 'waiting_user')
    _dm_person(mission, q)


def _pending_ask(mission_id: str, name: str):
    steps = storage.get_mission_steps(mission_id)
    ask = next((s for s in reversed(steps) if s.get('kind') == 'ask'), None)
    return ask if ask and ask.get('name') == name else None


TERMINAL = ('done', 'blocked', 'dropped')
TAP_ONLY_ASKS = ('release', 'submit', 'verify', 'plan', 'stage', 'stage_check', 'program_choice')


def _unverified(mission_id: str) -> list:
    """Every attempt on the mission at `unknown` that the pending verify ask
    (the newest ask, when it is a verify) does not already ask about."""
    steps = storage.get_mission_steps(mission_id)
    newest = next((s for s in reversed(steps) if s.get('kind') == 'ask'), None)
    covered = (newest.get('result_json') or {}).get('attempt_step_id') if newest and newest.get('name') == 'verify' else None
    return [a for a in attempts_for(mission_id) if a.get('outcome') == 'unknown' and a['step_id'] != covered]


def verify_open(mission: dict) -> bool:
    """A verify ask a parent can still answer: the newest ask is a verify
    whose attempt is unresolved, on a waiting mission or on one that ended
    before the late report arrived (spec §2; final review I1)."""
    steps = mission.get('steps') if mission.get('steps') is not None else storage.get_mission_steps(mission.get('id') or '')
    ask = next((s for s in reversed(steps or []) if s.get('kind') == 'ask'), None)
    if not ask or ask.get('name') != 'verify':
        return False
    if mission.get('status') in ATTENTION:
        return True
    aid = (ask.get('result_json') or {}).get('attempt_step_id')
    att = next((s for s in (steps or []) if s.get('id') == aid), None)
    return mission.get('status') in TERMINAL and bool(att) and (att.get('result_json') or {}).get('outcome') in UNRESOLVED


def tap_only_ask_pending(mission_id: str) -> bool:
    """A release, submit or verify is waiting on a tap: free text never answers
    it (the answer path would move the mission and bury the ask)."""
    mission = storage.get_mission(mission_id) or {}
    ask = next((s for s in reversed(storage.get_mission_steps(mission_id)) if s.get('kind') == 'ask'), None)
    if not ask or ask.get('name') not in TAP_ONLY_ASKS:
        return False
    return mission.get('status') in ATTENTION or verify_open({**mission, 'id': mission_id})


def answer_verb(mission: dict) -> str:
    """Which free-text action answer() will perform, independent of card options."""
    if mission.get('status') not in ATTENTION:
        return 'steer'
    asked = next((s for s in reversed(storage.get_mission_steps(mission['id']))
                  if s['kind'] == 'ask'), {})
    return 'steer' if asked.get('name') in ('plan', 'stage', 'stage_check') else 'answer'


def answer(mission_id: str, text: str, actor: dict) -> dict:
    """The one free-text door: answer a question or steer a live mission."""
    if (actor or {}).get('role') not in ('parent', 'adult'):
        return {'status': 'refused', 'message': 'Only a parent or adult can handle these.'}
    with storage.db_lock:
        mission = storage.get_mission(mission_id)
        if not mission:
            return {'status': 'error', 'message': 'No such mission'}
        text = (text or '').strip()
        if not text:
            return {'status': 'error', 'message': 'Say something to send.'}
        planned_ask = next((s for s in reversed(storage.get_mission_steps(mission_id)) if s['kind'] == 'ask'), {})
        is_plan_steer = mission.get('status') in ATTENTION and answer_verb(mission) == 'steer'
        if tap_only_ask_pending(mission_id) and not is_plan_steer:
            return {'status': 'error', 'message': 'Answer that one with its buttons.'}
        status = mission.get('status')
        if status in TERMINAL:
            return {'status': 'error', 'message': 'That mission has ended.'}
        if is_plan_steer:
            storage.add_mission_step(mission_id, {'kind': 'note', 'name': 'user_steer',
                                                'result_json': {'text': text, 'answered_by': actor.get('id')}})
            message = 'Told it; the plan still needs its buttons.'
            if planned_ask.get('name') == 'stage':
                from services import planned
                if planned.steer_stage(mission_id, (planned_ask.get('result_json') or {}).get('stage_id')):
                    message = 'Told it; it will propose this stage again.'
        elif status in ATTENTION:
            storage.add_mission_step(mission_id, {'kind': 'note', 'name': 'user_answer', 'result_json': {'text': text, 'answered_by': actor.get('id')}})
            _close(mission_id, 'running')
            message = 'Answered.'
        elif status in LIVE:
            storage.add_mission_step(mission_id, {'kind': 'note', 'name': 'user_steer', 'result_json': {'text': text}})
            if status == 'browsing':
                storage.set_app_state(f'mission_steer:{mission_id}', {'text': text, 'ts': time.time()})
            message = 'Told it; it picks that up at its next step.'
        else:
            return {'status': 'error', 'message': 'That mission cannot take an answer right now.'}
    from services import situations
    situations.touched('mission', mission_id)
    return {'status': 'success', 'message': message}


def _steer_check(mission_id: str, pause_rev=None):
    """Consume a person's stop flag once, between browse turns."""
    if pause_rev is None:
        pause_rev = int((storage.get_mission(mission_id) or {}).get('project_pause_rev') or 0)
    def check():
        with storage.db_lock:
            mission = storage.get_mission(mission_id) or {}
            from services import access
            if not mission or access.gone('mission', mission):
                return 'Stopped'
            if (mission.get('paused_by_project')
                    or int(mission.get('project_pause_rev') or 0) != pause_rev):
                return 'Paused'
            key = f'mission_steer:{mission_id}'
            steer = storage.get_app_state(key)
            if steer:
                storage.set_app_state(key, {})
                return steer.get('text')
        return None
    return check


def _late_verify(mission_id: str) -> None:
    """A late report that left an attempt at `unknown` with no verify ask on
    it (an unasked press the backstop caught after the mission moved on):
    the parent is asked, never left with an attempt that bars every later
    press. A live browse finishes for itself; an ended mission keeps its
    status and is told the booking may have happened."""
    with storage.db_lock:
        mission = storage.get_mission(mission_id) or {}
        if not mission or mission.get('status') == 'browsing':
            return
        orphans = _unverified(mission_id)
        if not orphans:
            return
        q = _add_verify_ask(mission_id, orphans[-1])
        ended = mission.get('status') in TERMINAL
        if not ended:
            storage.update_mission(mission_id, {'status': 'waiting_user'})
    if ended:
        from services import situations as _sit
        _sit.touched('mission', mission_id)
        _dm_person(mission, f"This mission had already ended, but a booking may have happened after all. {q}{VERIFY_TAIL}")
        return
    _close(mission_id, 'waiting_user')
    _dm_person(mission, q + VERIFY_TAIL)


def submit(mission_id: str, decision: str, actor: dict, ask_id: str = None, approval_context=None) -> dict:
    """A parent's answer to a submit ask (spec §2). The ask id IS the approval:
    a stale or missing id answers `moved` and changes nothing."""
    if not actor or (actor.get('role') or '') not in ('parent', 'adult'):
        return {'status': 'refused', 'message': 'Only a parent or adult can approve a booking.'}
    mission = storage.get_mission(mission_id)
    if not mission:
        return {'status': 'error', 'message': 'No such mission.'}
    moved = {'status': 'success', 'moved': True, 'message': 'That question has moved on; look at the card again.'}
    if decision == 'approve' and not (storage.get_settings() or {}).get('missions_submit_enabled', True):
        # The switch is off: an approval re-runs nothing (the card offers no
        # approve then; this is the door for a card drawn before the switch moved).
        return {'status': 'success', 'message': 'Booking is switched off (Missions → Browser).'}
    with storage.db_lock:
        row = storage.get_mission(mission_id) or {}
        ask = _pending_ask(mission_id, 'submit')
        if not ask or row.get('status') not in ATTENTION:
            return {'status': 'success', 'already': True, 'message': 'That was already answered.'}
        if not ask_id or ask['id'] != ask_id:
            return moved
        if decision == 'approve' and row.get('paused_by_project'):
            return {'status': 'refused', 'message': 'Resume the project first.'}
        rj = ask.get('result_json') or {}
        if approval_context is not None:
            from services import voice_approval
            if not voice_approval.valid(approval_context, ask, actor):
                return {'status': 'refused', 'message': 'The booking or your verification changed. Ask for a new readback.'}
        rec = {k: rj.get(k) for k in ('button', 'url', 'state', 'display', 'facts', 'intent')}
        # The decision is claimed under the lock: a second tap after this
        # finds the mission (or its newest ask) moved and answers `already`.
        # Keep the claim and browse scheduling atomic to the independent loop:
        # it must never plan in the temporary running state between them.
        if decision == 'approve':
            storage.update_mission(mission_id, {'status': 'running',
                                               **({'voice_approval': approval_context.record()} if approval_context else {})})
            wake()
        elif decision == 'decline':
            q = f"I got as far as {rec['url']}. I did not press '{rec['button']}'. Finish it yourself and tell me what you found."
            storage.add_mission_step(mission_id, {'kind': 'ask', 'name': 'handoff',
                                                  'result_json': {'question': q, 'url': rec['url'], 'filled': rj.get('filled') or {}, 'reason': 'not approved'}})
        elif decision == 'stop':
            err = _stop_text(mission_id)
            storage.update_mission(mission_id, {'status': 'blocked', 'error': err, 'finished_at': time.time()})
        else:
            return {'status': 'error', 'message': 'approve, decline or stop'}
        if decision == 'approve':
            storage.add_mission_step(mission_id, {'kind': 'note', 'name': 'submit_approved',
                                                  'result_json': {'ask_id': ask_id, 'button': rec['button'], 'url': rec['url'], 'approved_by': actor.get('id'),
                                                                  **({'approval_context': approval_context.record()} if approval_context else {})}})
            pending = rj.get('browse') or {}
            sid = start_browse(storage.get_mission(mission_id), pending.get('goal') or mission.get('goal'), pending.get('site') or rj.get('site'),
                               start_url=rec['url'], released=pending.get('released'), approved={**rec, 'ask_id': ask_id})
            if not sid:
                # The day's turn cap refused the run (start_browse noted it; the mission runs on).
                return {'status': 'success', 'message': 'The browse cap for today is reached; try tomorrow or raise it.'}
            return {'status': 'success', 'message': ('Booking' if rj.get('verb') == 'book' else 'Submitting') + ' it now.'}
    if decision == 'decline':
        _close(mission_id, 'waiting_user')
        _dm_person(mission, q)
        return {'status': 'success', 'message': 'Left it to you.'}
    _close(mission_id, 'blocked', error=err)
    return {'status': 'success', 'message': 'Stopped.'}


def _stop_text(mission_id: str) -> str:
    atts = attempts_for(mission_id)
    conf = next((a for a in reversed(atts) if a.get('outcome') == 'confirmed'), None)
    if conf:
        return f"stopped; the booking already made stands (confirmation {_confirmation_number(conf.get('text') or conf.get('detail') or '') or 'on record'})"
    open_ = next((a for a in reversed(atts) if a.get('outcome') in UNRESOLVED), None)
    if open_:
        return f"stopped; a press of '{open_.get('button')}' at {open_.get('url')} may have gone through: check your email or the site"
    return 'the family did not book'


def verify(mission_id: str, ask_id: str, outcome: str, actor: dict, detail: str = '') -> dict:
    """A parent resolves an attempt by tap: confirmed, failed or unsure (spec §2)."""
    if not actor or (actor.get('role') or '') not in ('parent', 'adult'):
        return {'status': 'refused', 'message': 'Only a parent or adult can answer that.'}
    mission = storage.get_mission(mission_id)
    if not mission:
        return {'status': 'error', 'message': 'No such mission.'}
    if outcome not in ('confirmed', 'failed', 'unsure'):
        return {'status': 'error', 'message': 'confirmed, failed or unsure'}
    nxt_q = None
    with storage.db_lock:
        ask = _pending_ask(mission_id, 'verify')
        status = (storage.get_mission(mission_id) or {}).get('status')
        # An ended mission keeps a verify a late report raised (final review I1): answerable, its status unchanged.
        ended = status in TERMINAL
        if not ask or not ask_id or ask['id'] != ask_id or not (status in ATTENTION or ended):
            return {'status': 'success', 'moved': True, 'message': 'That question has moved on; look at the card again.'}
        rj = ask.get('result_json') or {}
        att = next((a for a in attempts_for(mission_id) if a['step_id'] == rj.get('attempt_step_id')), None)
        if not att:
            return {'status': 'error', 'message': 'No attempt to resolve.'}
        if att.get('resolved_by'):
            # (An ended mission's status never moves, so a second tap lands here.)
            return {'status': 'success', 'already': True, 'message': 'That was already answered.'}
        if outcome == 'unsure':
            return {'status': 'success', 'message': 'Still waiting; tell me when you know.'}
        _write_attempt(att['step_id'], {**att, 'outcome': outcome, 'resolved_by': {'id': actor.get('id'), 'name': actor.get('name') or ''},
                                        'resolved_at': time.time(), 'detail': (detail or '').strip()[:300]})
        if not ended:
            # Another attempt still unknown (two unasked presses): ask about it
            # next, never run on past it. Inside the lock: a second tap on
            # this card finds a newer ask or a mission no longer waiting.
            rest = _unverified(mission_id)
            if rest:
                nxt_q = _add_verify_ask(mission_id, rest[-1])
            else:
                _close(mission_id, 'running')
    if outcome == 'confirmed':
        storage.add_mission_step(mission_id, {'kind': 'note', 'name': 'submitted',
                                              'result_json': {'verb': _submit_verb({'button': att.get('button')}, mission.get('goal')), 'facts': rj.get('facts') or {},
                                                              'confirmation': _confirmation_number(detail), 'text': (detail or '').strip(), 'by_hand': True,
                                                              'by': actor.get('name') or ''}})
    else:
        storage.add_mission_step(mission_id, {'kind': 'note', 'name': 'submit_failed', 'result_json': {'detail': (detail or '').strip()}})
    said = 'Noted; carrying on.' if outcome == 'confirmed' else 'Noted; it did not go through.'
    if ended:
        from services import situations as _sit
        _sit.touched('mission', mission_id)
        return {'status': 'success', 'message': 'Noted.' if outcome == 'confirmed' else 'Noted; it did not go through.'}
    if nxt_q:
        _close(mission_id, 'waiting_user')
        _dm_person(mission, nxt_q + VERIFY_TAIL)
        return {'status': 'success', 'message': said + ' One more press needs your answer.'}
    _close(mission_id, 'running')
    return {'status': 'success', 'message': said}


@_mission_work
def start_browse(mission: dict, goal: str, site: str, start_url: str = None, released: dict = None, approved: dict = None) -> str:
    """Add the browse step, park the mission in `browsing`, run the runner in
    a daemon thread (inline in tests). Returns the step id, or '' when the
    day's turn cap refuses the run."""
    mid = mission['id']
    settings = storage.get_settings() or {}
    cap = int(settings.get('mission_cap_browse_turns', BROWSE_CAP_DEFAULT))
    day = datetime.date.today().isoformat()
    used = int((storage.get_app_state(f'mission_calls:{day}') or {}).get('browse_turns', 0))
    if used >= cap:
        storage.add_mission_step(mid, {'kind': 'note', 'name': 'refused',
                                       'result_json': {'note': f"browse cap ({cap} turns/day) reached; try tomorrow or raise it"}})
        return ''
    if not start_url:
        # The planner named no page: start where a past browse of this site
        # got furthest (its form, its scheduling page), not the front door.
        start_url = _site_page(site)
    from services import planned
    work_stage = planned.running_work(mission)
    args = {'goal': goal, 'site': site, 'start_url': start_url,
            'project_pause_rev': int(mission.get('project_pause_rev') or 0),
            **({'stage_id': work_stage['id']} if work_stage else {}),
            **({'approved_ask_id': approved.get('ask_id'), 'approval_spent': False} if approved else {})}
    sid = storage.add_mission_step(mid, {'kind': 'browse', 'name': site, 'args_json': args, 'result_json': None})
    with storage.db_lock:
        if not planned.work_is_current(mid, args.get('stage_id'), args['project_pause_rev']):
            storage.update_mission_step(sid, {'result_json': {'outcome': 'cancelled', 'text': 'Stopped'}})
            return sid
        if mid in _plan_subject and subject_of(storage.get_mission(mid)) != _plan_subject.get(mid):
            text = 'the subject changed before the browse started'
            storage.update_mission_step(sid, {'result_json': {'outcome': 'stale', 'text': text}})
            storage.add_mission_step(mid, {'kind': 'note', 'name': 'stale_plan', 'result_json': {'note': text}})
            storage.update_mission(mid, {'status': 'running'})
            wake()
            return sid
        storage.set_app_state(f'mission_steer:{mid}', {})
        storage.update_mission(mid, {'status': 'browsing'})
    kw = dict(goal=goal, site=site, released=released if released is not None else _released_for(mission, site),
              consent={'captcha': bool(settings.get('missions_captcha_attempts'))}, start_url=start_url, out_dir=browse_dir(mid),
              approved=approved, on_attempt=_on_attempt_for(mid, sid),
              should_stop=_steer_check(mid, args['project_pause_rev']))

    # Reserve before scheduling: cleanup must see a queued daemon too.
    reservation = deletion.acting_for('mission', mid)
    context = copy_context()

    def work():
        with reservation:
            try:
                report = _browse(**kw)
            except deletion.Cancelled:
                raise
            except Exception as e:
                report = {'outcome': 'error', 'text': str(e)[:200], 'learned': {}, 'stopped_at': start_url or site, 'wanted_fields': [],
                          'turns': 0, 'tokens_in': 0, 'tokens_out': 0, 'seconds': 0, 'screenshots': [], 'filled': {},
                          'submit': None, 'attempt': None, 'changed': [], 'attempts_extra': []}
            deletion.check()
            finish_browse(mid, sid, report)

    if _browse_async:
        try:
            threading.Thread(target=context.run, args=(work,), daemon=True).start()
        except BaseException:
            reservation.close()
            raise
    else:
        context.run(work)
    return sid


@_mission_work
def finish_browse(mission_id: str, step_id: str, report: dict) -> None:
    # Applying a report and cancelling its stage share the same lock, so a
    # cancellation cannot land between the live check and a new ask/DM.
    with storage.db_lock:
        _finish_browse_locked(mission_id, step_id, report)


def _finish_browse_locked(mission_id: str, step_id: str, report: dict) -> None:
    """The report becomes the step's result. Only the mission's LIVE browse
    (status browsing, newest browse step == this step) may move the mission;
    a late report is evidence on its own step. Attempts are resolved first,
    a parent's resolution is never overwritten, and an unresolved attempt
    forces the verify hand-off whatever the report says (spec §2). Otherwise
    the outcome maps to running (the planner reads it), a `submit` ask, a
    `release` ask, or a `handoff` ask."""
    from services import browse as _b
    mission = storage.get_mission(mission_id)
    if not mission:
        return
    step_row = next((s for s in storage.get_mission_steps(mission_id) if s['id'] == step_id), None)
    args = (step_row or {}).get('args_json') or {}
    # Cancelled work still spent these turns; dropping its answer must not
    # refund the daily browse allowance.
    day = datetime.date.today().isoformat()
    with storage.db_lock:
        counts = dict(storage.get_app_state(f'mission_calls:{day}') or {})
        counts['browse_turns'] = int(counts.get('browse_turns', 0)) + int(report.get('turns') or 0)
        storage.set_app_state(f'mission_calls:{day}', counts)
    from services import planned
    if (mission.get('paused_by_project')
            or int(mission.get('project_pause_rev') or 0) != int(args.get('project_pause_rev') or 0)):
        storage.update_mission_step(step_id, {'result_json': {'outcome': 'cancelled', 'text': 'Paused'}})
        return
    if args.get('stage_id') and not planned.work_is_current(mission_id, args['stage_id']):
        storage.update_mission_step(step_id, {'result_json': {'outcome': 'cancelled', 'text': 'Stopped'}})
        return
    if (mission.get('plan') or {}).get('state') == 'stopped':
        storage.update_mission_step(step_id, {'result_json': {'outcome': 'cancelled', 'text': 'Stopped'}})
        return
    site = args.get('site') or ''
    _remember_site_page(site, report)
    with storage.db_lock:
        # The thread may return after the mission moved on (dropped by a
        # parent, reclaimed by the tick, a newer browse started): the report
        # stays on its step as evidence, nothing else moves.
        newest = next((s for s in reversed(storage.get_mission_steps(mission_id)) if s.get('kind') == 'browse'), None)
        live = (storage.get_mission(mission_id) or {}).get('status') == 'browsing' and bool(newest) and newest['id'] == step_id
        # In the same lock: the tick's reclaim tests `result_json is None`.
        shots = [os.path.basename(p) for p in report.get('screenshots') or []]
        storage.update_mission_step(step_id, {'result_json': {**report, 'screenshots': shots}})
    _resolve_attempts(mission_id, step_id, report, live)
    if not live:
        storage.add_mission_step(mission_id, {'kind': 'note', 'name': 'browse',
                                              'result_json': {'note': 'the browse finished after the mission had moved on; its report is above'}})
        _late_verify(mission_id)
        return
    mission = storage.get_mission(mission_id)
    outcome = report.get('outcome')
    text = report.get('text') or ''
    # Every attempt on the MISSION still at unknown, this step's first: the
    # mission was browsing, so no verify ask is pending on any of them, and
    # one left unasked would bar every later press (on_attempt check 3).
    unknown = [a for a in attempts_for(mission_id) if a.get('outcome') == 'unknown']
    if unknown:
        mine = [a for a in unknown if a.get('browse_step_id') == step_id]
        _verify_ask(mission, (mine or unknown)[-1], payment=(bool(mine) and outcome == 'blocked' and 'payment' in text.lower()))
        return
    if outcome == 'needs_submit' and report.get('submit'):
        _submit_ask(mission, args, report)
        return
    if outcome in ('submitted', 'submit_unknown'):
        a = next((x for x in reversed(attempts_for(mission_id)) if x.get('browse_step_id') == step_id and x.get('outcome') == 'confirmed'), None)
        if not a or outcome == 'submit_unknown':
            # A press reported with no authorized attempt on record (on_attempt
            # mints every approved attempt) is a contract breach, never a
            # booking: the person checks, the mission waits.
            _unverified_handoff(mission, report)
            return
        approved_ask = (_ask_by_id(mission_id, a.get('ask_id')) or {}).get('result_json') or {}
        facts = dict(approved_ask.get('facts') or report.get('learned') or {})
        storage.add_mission_step(mission_id, {'kind': 'note', 'name': 'submitted',
                                              'result_json': {'verb': _submit_verb({'button': a.get('button')}, mission.get('goal')), 'facts': facts,
                                                              'confirmation': _confirmation_number(a.get('text') or text), 'text': a.get('text') or text,
                                                              'by_hand': False}})
        _close(mission_id, 'running')
        return
    if outcome == 'submit_rejected':
        storage.add_mission_step(mission_id, {'kind': 'note', 'name': 'submit_rejected', 'result_json': {'error': text}})
        _close(mission_id, 'running')
        return
    if outcome == 'needs_release':
        card = _b.contact_card()
        fields = [f for f in report.get('wanted_fields') or [] if f in card]
        missing = [f for f in report.get('wanted_fields') or [] if f not in card]
        values = {f: card[f] for f in fields}
        domain = _b._domain(f'https://{site}')
        # A field the card lacks is a QUESTION, never a guess and never a
        # hand-off (2026-10-11): the ask names it and where to fill it, and
        # Share keeps waiting until the card has it (release() re-reads).
        if values:
            q = f"Share with {domain}: " + ' · '.join(values.values()) + '?'
            if missing:
                q += f" It also needs your {', '.join(missing)}: fill them in the contact card (Missions settings), then tap Share."
        else:
            q = (f"{domain} needs your {', '.join(missing)} to go on. Fill them in the contact card "
                 f"(Missions settings), then tap Share.")
        storage.add_mission_step(mission_id, {'kind': 'ask', 'name': 'release',
                                              'result_json': {'question': q, 'site': domain, 'fields': fields, 'values': values,
                                                              'missing': missing,
                                                              'browse': {'goal': args.get('goal'), 'site': site, 'start_url': report.get('stopped_at')}}})
        _close(mission_id, 'waiting_user')
        _dm_person(mission, f"Argyle needs a yes: {q} (mission: {mission.get('goal')}). Approve here, on the Missions page or the thread card.")
        return
    if outcome == 'captcha_failed' or (outcome == 'blocked' and 'payment' in text.lower()):
        url = report.get('stopped_at') or ''
        filled = report.get('filled') or {}
        reason = _plain_reason(text)
        q = (f"I got as far as {url}. " + (f"Filled so far: {', '.join(f'{k}={v}' for k, v in filled.items())}. " if filled else '')
             + f"{reason} Finish it on your phone and tell me what you found.")
        storage.add_mission_step(mission_id, {'kind': 'ask', 'name': 'handoff',
                                              'result_json': {'question': q, 'url': url, 'filled': filled, 'reason': reason}})
        _close(mission_id, 'waiting_user')
        _dm_person(mission, q)
        return
    _close(mission_id, 'running')


def delete(mission_id: str) -> dict:
    """Compatibility entry point; confirmed admission and cleanup share one service."""
    from services import deletion
    return deletion.delete('mission', mission_id)


def release(mission_id: str, decision: str, actor: dict, ask_id: str = None, approval_context=None) -> dict:
    """The person's answer to a release ask: approve (record the site and
    fields on the mission and resume the pending browse with the values),
    decline (hand the page over), stop (block the mission). Idempotent: a
    release already acted on answers `already`; an ask id that is not the
    pending ask answers `moved` and changes nothing (no id: moved too)."""
    if not actor or (actor.get('role') or '') not in ('parent', 'adult'):
        return {'status': 'refused', 'message': "Only a parent or adult can release the family's details."}
    mission = storage.get_mission(mission_id)
    if not mission:
        return {'status': 'error', 'message': 'No such mission.'}
    steps = storage.get_mission_steps(mission_id)
    ask = next((s for s in reversed(steps) if s.get('kind') == 'ask'), None)
    if not ask or ask.get('name') != 'release' or mission.get('status') not in ATTENTION:
        return {'status': 'success', 'already': True, 'message': 'That release was already answered.'}
    if not ask_id or ask['id'] != ask_id:
        return {'status': 'success', 'moved': True, 'message': 'That question has moved on; look at the card again.'}
    rj = ask.get('result_json') or {}
    if decision == 'approve':
        from services import browse as _b
        card = _b.contact_card()
        wanted = list(rj.get('fields') or []) + [f for f in (rj.get('missing') or []) if f not in (rj.get('fields') or [])]
        still = [f for f in wanted if f not in card]
        if still:
            # Nothing leaves the house that the card does not hold: the ask stays.
            return {'status': 'success', 'already': False,
                    'message': f"The contact card still has no {', '.join(still)}. Fill it in Missions settings, then tap Share."}
        rel = {'site': rj.get('site'), 'fields': wanted, 'approved_by': actor.get('id'), 'at': time.time()}
        with storage.db_lock:
            row = storage.get_mission(mission_id)
            if row.get('status') not in ATTENTION:
                return {'status': 'success', 'already': True, 'message': 'Already answered.'}
            current = _pending_ask(mission_id, 'release')
            if not current or current['id'] != ask_id:
                return {'status': 'success', 'moved': True, 'message': 'That question has moved on.'}
            if row.get('paused_by_project'):
                return {'status': 'refused', 'message': 'Resume the project first.'}
            if approval_context is not None:
                from services import voice_approval
                card = _b.contact_card()
                if not voice_approval.valid(approval_context, current, actor, card):
                    return {'status': 'refused', 'message': 'The details or your verification changed. Ask for a new readback.'}
                # Use the validated record under the lock, never an earlier
                # read of this ask that might carry another site/field set.
                rj = current.get('result_json') or {}
                wanted = list(dict.fromkeys([*(rj.get('fields') or []), *(rj.get('missing') or [])]))
                rel.update(site=rj.get('site'), fields=wanted)
                rel['approval_context'] = approval_context.record()
                rel['approved_values'] = {field: card[field] for field in wanted}
            storage.update_mission(mission_id, {'releases': (row.get('releases') or []) + [rel], 'status': 'running'})
            wake()
            storage.add_mission_step(mission_id, {'kind': 'note', 'name': 'release_approved', 'result_json': {'site': rel['site'], 'fields': rel['fields']}})
            pending = rj.get('browse') or {}
            # The card as it is NOW: a parent who fixed a stale value, or filled a
            # missing one, before tapping Share releases what the card holds now.
            values = {f: card[f] for f in rel['fields'] if f in card} or (rj.get('values') or {})
            start_browse(storage.get_mission(mission_id), pending.get('goal') or mission.get('goal'), pending.get('site') or rel['site'],
                         start_url=pending.get('start_url'), released=values)
            return {'status': 'success', 'message': f"Shared with {rel['site']}. Carrying on."}
    if decision == 'decline':
        url = ((rj.get('browse') or {}).get('start_url')) or ''
        q = (f"I got as far as {url}. The form wants {', '.join(rj.get('fields') or [])}, which you kept. "
             f"If a value was wrong, fix the contact card in Missions settings and start the mission again; "
             f"otherwise finish it on your phone and tell me what you found.")
        storage.add_mission_step(mission_id, {'kind': 'ask', 'name': 'handoff', 'result_json': {'question': q, 'url': url, 'filled': {}, 'reason': 'details not shared'}})
        _close(mission_id, 'waiting_user')
        _dm_person(mission, q)
        return {'status': 'success', 'message': 'Kept. Fix the contact card in Missions settings if a value was wrong; otherwise finish it on your phone and tell me what you found.'}
    if decision == 'stop':
        _close(mission_id, 'blocked', error='the family kept its details')
        return {'status': 'success', 'message': 'Stopped.'}
    return {'status': 'error', 'message': 'approve, decline or stop'}


def _plain_reason(text: str) -> str:
    """The runner's report as one short sentence for a person: the LEARNED:,
    NEED: and WALL: lines are the runner's, not the person's."""
    lines = [ln.strip() for ln in (text or '').split('\n')
             if ln.strip() and not re.match(r'^(LEARNED|NEED|WALL):', ln.strip(), re.I)]
    out = ' '.join(' '.join(lines).split())
    if len(out) > 320:
        cut = out[:320]
        out = cut[:cut.rfind('. ') + 1] if '. ' in cut[120:] else cut.rstrip() + '…'
    if out and out[-1] not in '.!?…':
        out += '.'
    return out


def _site_page(site: str):
    """Where a past browse of this site got furthest, or None."""
    from services import browse as _b
    mem = storage.get_app_state('browse_site_pages') or {}
    return (mem.get(_b._domain(f'https://{site}')) or {}).get('url') or None


def _remember_site_page(site: str, report: dict) -> None:
    """A browse that stopped ON the site at a form that wanted the card or at
    a human check reached the deep page worth starting from next time. A
    finish (anywhere on the site), a page elsewhere, a cap, an error or a
    refusal teaches nothing and never overwrites that page."""
    from services import browse as _b
    url = report.get('stopped_at') or ''
    if report.get('outcome') not in ('needs_release', 'captcha_failed') or not url.startswith('http'):
        return
    dom = _b._domain(f'https://{site}')
    if _b._domain(url) != dom:
        return
    with storage.db_lock:
        mem = dict(storage.get_app_state('browse_site_pages') or {})
        mem[dom] = {'url': url, 'at': time.time()}
        storage.set_app_state('browse_site_pages', mem)


SITE_GOAL = re.compile(r'(pric|cost|fee|quote|availab|schedul|appointment|book|slot|window|sign ?up|register|order)', re.I)


def _finish_too_early(mission: dict, res: dict):
    """The reason a finish is refused, or None. A goal that asks a company's
    site for prices, slots, quotes or a booking path is not finished until
    this mission has browsed a site; one refusal per mission, then the
    planner is free (the step cap bounds the rest)."""
    if not SITE_GOAL.search(mission.get('goal') or ''):
        return None
    steps = storage.get_mission_steps(mission['id'])
    # Real work was done: a browse, a proposal for a parent, or a question
    # to the person. Only a finish on top of nothing is refused.
    if any(st.get('kind') in ('browse', 'proposal', 'ask') for st in steps):
        return None
    if any(st.get('kind') == 'note' and st.get('name') == 'finish_refused' for st in steps):
        return None
    return ("Not finished: this goal asks a company's site for prices, availability or a way to book, and this "
            "mission has not browsed any site yet. The thread's earlier notes (a 'call them' next step, a past "
            "conclusion) are history to verify, not facts: browse the official site now, starting at the deepest "
            "scheduling or pricing page you know, or ask the person. Finish only after that.")


def _board_count_summary(summary, mission, *, include_lines=True):
    from services import boards
    lines, left_off = [], []
    # These lines were written by the server at present, never taken from model prose.
    for step in storage.get_mission_steps(mission['id']):
        line = (step.get('result_json') or {}).get('left_off') if step.get('name') == 'present' else None
        if line and line not in left_off: left_off.append(line)
    for line in left_off: summary = summary.replace(line, '').strip()
    seen = set()
    for step in storage.get_mission_steps(mission['id']):
        bid = (step.get('result_json') or {}).get('board_id') if step.get('name') == 'present' else None
        if bid and bid not in seen and (board := boards.get(bid)):
            seen.add(bid)
            line = boards.count_line(board)
            if line:
                summary = summary.replace(line, '').strip()
                lines.append(line)
            round_index = next((i for i, rnd in reversed(list(enumerate(board.get('rounds') or [])))
                                if rnd.get('mission_id') == mission['id']), 0)
            allowed = {sum(o.get('round') == round_index for o in board['options'])} if round_index else None
            summary = boards.drop_wrong_counts(summary, board, allowed=allowed)
    if not include_lines: return summary
    return ' '.join(part for part in [summary] + left_off + lines if part)


def _land_finish(mission: dict, res: dict, *, next_action_rev=None, card=None) -> None:
    """A finish reaches the thread (a `mission` history entry and a
    pre-filled next step) and the person (a DM). A `submitted` note is said
    outright ("Booked: {facts}, confirmation {n}"); otherwise "Nothing is
    booked" whenever a browse touched a site. The `mission` entry is
    appended AFTER the advance so it is the newest real entry the card's
    lead reads (situations._reply_option)."""
    summary = _board_count_summary((res.get('summary') or '').strip(), mission)
    nxt = (res.get('next_action') or '').strip() or "Read Argyle's summary"
    when = res.get('next_action_at')
    steps = storage.get_mission_steps(mission['id'])
    touched_site = any(s.get('kind') == 'browse' for s in steps)
    booked = next((s for s in reversed(steps) if s.get('kind') == 'note' and s.get('name') == 'submitted'), None)
    if booked:
        # The thing IS booked (a confirmed press, or a parent's "it went through").
        rj = booked.get('result_json') or {}
        facts = ', '.join(str(v) for v in (rj.get('facts') or {}).values() if str(v).strip())
        lead = 'Booked' if rj.get('verb') == 'book' else 'Submitted'
        tail = (f" {lead}" + (f": {facts}" if facts else '')
                + (f", confirmation {rj['confirmation']}" if rj.get('confirmation') else '')
                + (f" (confirmed by {rj['by']})" if rj.get('by_hand') and rj.get('by') else '') + '.')
    else:
        tail = ' Nothing is booked.' if touched_site else ''
    tid = mission.get('origin_ref') if mission.get('origin_kind') == 'thread' else None
    from services import situations as _sit, threads as _threads
    # Compare and advance under the same lock as a person's tick/advance.
    with storage.db_lock, storage.db.transaction():
        thread = storage.get_thread(tid) if tid else None
        message = f"{summary} Next: {nxt}.{tail}"
        if thread:
            current = int(thread.get('next_action_rev') or 0)
            stale = next_action_rev is not None and current != next_action_rev
            if stale:
                entry_next, entry_when = None, None
                tail += ' (This was against an earlier next step; the newer one stands.)'
                message = summary + tail
            elif thread.get('state') not in ('done', 'dropped'):
                _threads.advance(tid, nxt, next_action_at=when, who=None)
                entry_next, entry_when = nxt, _threads._clean_next_action_at(when)
            else:
                # Closed by hand while the mission ran: the note lands, the
                # thread stays closed and is not advanced.
                entry_next, entry_when = None, None
                message = f"{summary} (The thread \"{thread.get('title')}\" was closed, so I left it closed.){tail}"
            storage.append_thread_history(tid, {'kind': 'mission', 'text': summary + tail, 'next_action': entry_next,
                                                'next_action_at': entry_when, 'mission_id': mission['id'], 'who': 'argyle'})
    with storage.db_lock:
        _dm_person(mission, message, card=card)
        # The done message announces the result even if its card cannot be attached.
        storage.update_mission(mission['id'], {'board_card_pending':None})
    if thread:
        _sit.touched('thread', tid)


@_mission_work
def step(mission: dict) -> dict:
    """Advance ONE step. Returns the fresh mission row. All state transitions
    live here so tick() stays a scheduler and tests drive this directly."""
    from services import planned
    mid = mission['id']
    before_steps = {row['id'] for row in storage.get_mission_steps(mid)}
    started_at = time.time()
    try:
        mission = storage.get_mission(mission['id'])
        if mission.get('status') not in RUNNABLE or mission.get('paused_by_project'):
            return mission
        if planned.check_work_budget(mission['id']) or planned.prepare_next(mission['id']):
            return storage.get_mission(mission['id'])
        _step_once(mission)
        planned.check_work_budget(mission['id'])
        return storage.get_mission(mission['id'])
    finally:
        ended_at = time.time()
        _plan_subject.pop(mid, None)
        for row in storage.get_mission_steps(mid):
            if row['id'] not in before_steps:
                storage.update_mission_step(row['id'], {'started_at': started_at, 'ended_at': ended_at})


def _step_once(mission: dict) -> dict:
    mid = mission['id']
    settings = storage.get_settings() or {}
    caps = {'steps': int(settings.get('mission_step_cap', CAPS_DEFAULT['steps'])),
            'pro_calls': int(settings.get('mission_cap_pro_calls',
                                          CAPS_DEFAULT['pro_calls']))}
    if int(mission.get('step_count') or 0) >= caps['steps']:
        return _close(mid, 'blocked',
                      error=f"step cap ({caps['steps']}) reached")
    if mission.get('tier') != 'flash' and not _bump_call('pro', caps['pro_calls']):
        storage.update_mission(mid, {'status': 'waiting_retry',
                                     'retry_at': time.time() + 1800})
        return storage.get_mission(mid)

    now = datetime.datetime.now()
    before = subject_of(mission)
    from services import planned
    stage = planned.running_work(mission)
    stage_id = stage['id'] if stage else None
    _plan_subject[mid] = before
    res = _llm(mission, _system_prompt(now, settings, mission), _user_prompt(mission),
               settings)
    with storage.db_lock:
        current = storage.get_mission(mid)
        if not planned.work_is_current(mid, stage_id, int(mission.get('project_pause_rev') or 0)):
            return current
        work = planned.running_work(current)
        if work:
            work['steps_used'] = int(work.get('steps_used') or 0) + 1
            storage.update_mission(mid, {'plan': current['plan']})
    if subject_of(storage.get_mission(mid)) != before:
        storage.add_mission_step(mid, {'kind': 'note', 'name': 'stale_plan',
            'result_json': {'note': 'the subject changed while planning; planning again'}})
        return _close(mid, 'running')
    storage.update_mission(mid, {'step_count': int(mission.get('step_count') or 0) + 1})

    if not isinstance(res, dict) or res.get('error'):
        err = (res or {}).get('error') if isinstance(res, dict) else 'bad response'
        if isinstance(res, dict) and res.get('transient'):
            storage.update_mission(mid, {'status': 'waiting_retry',
                                         'retry_at': time.time() + RETRY_DELAY_S})
            return storage.get_mission(mid)
        n = int(mission.get('consec_errors') or 0) + 1
        if n >= MAX_CONSEC_ERRORS:
            return _close(mid, 'blocked', error=str(err), consec_errors=n)
        storage.update_mission(mid, {'consec_errors': n})
        storage.add_mission_step(mid, {'kind': 'note', 'name': 'llm_error',
                                       'result_json': {'error': str(err)}})
        return storage.get_mission(mid)

    storage.update_mission(mid, {'consec_errors': 0})
    action = (res.get('action') or '').strip()

    from services import budget_guard
    try:
        # The planner was charged above. Only its chosen work action is guarded;
        # browse starts its own thread and retains its independent caps.
        with budget_guard.guard() if work and action in ('tool', 'research', 'look_up', 'find_options') else nullcontext():
            return _run_planner_action(mission, res, settings, action)
    except budget_guard.BudgetExhausted:
        with storage.db_lock:
            if planned.work_is_current(mid, stage_id, int(mission.get('project_pause_rev') or 0)):
                planned.check_work_budget(mid, exhausted=True)
        return storage.get_mission(mid)


def _run_planner_action(mission, res, settings, action):
    from services import planned
    stage = planned.running_work(mission)
    stage_id = stage['id'] if stage else None
    with storage.db_lock:
        if not planned.work_is_current(mission['id'], stage_id, int(mission.get('project_pause_rev') or 0)):
            return storage.get_mission(mission['id'])
        if action not in ('research', 'browse', 'tool', 'look_up', 'find_options'):
            # These transitions can emit asks or write proposals. Apply them
            # atomically with the cancellation check; never hold the lock over
            # an external research/browser/read call.
            return _apply_planner_action(mission, res, settings, action, stage_id)
    return _apply_planner_action(mission, res, settings, action, stage_id)


def _apply_planner_action(mission, res, settings, action, stage_id):
    from services import planned
    mid = mission['id']
    if action in ('interview', 'answers', 'plan', 'stage', 'stage_done'):
        from services import planned
        result = planned.finish_work(mid, res) if action == 'stage_done' else planned.planner_action(mid, res)
        if result.get('status') != 'success':
            storage.add_mission_step(mid, {'kind': 'note', 'name': 'refused',
                                          'result_json': {'note': result.get('message')}})
        return storage.get_mission(mid)

    if action == 'tool':
        name = res.get('tool') or ''
        if name not in READ_TOOLS:
            storage.add_mission_step(mid, {'kind': 'note', 'name': 'refused',
                'result_json': {'note': f"{name} is not a READ tool — use "
                                        f"propose for changes"}})
            return storage.get_mission(mid)
        from services import agent_tools_v2
        args = res.get('args') or {}
        stored_args = args
        if name == 'find_in_chauffeur':
            from services import subjects, access
            out = agent_tools_v2.find_in_chauffeur(
                args.get('query') or '', args.get('kind') or '', args.get('facet') or '',
                acting_member=_finder(mission), mission_id=mid)
            candidates = out.get('candidates') or []
            kept = [c for c in candidates if (
                access.mission_view(mission, c['kind'], subjects.load(c['kind'], c['id'])) is not None
                if c['kind'] in access.KINDS else subjects.visible(
                    c['kind'], subjects.load(c['kind'], c['id']), agent_tools_v2._REGISTRY_READER))]
            withheld = len(candidates) - len(kept)
            if withheld:
                # The generated query can itself be the withheld title.
                stored_args = {k: v for k, v in args.items() if k != 'query'}
            if subject_of(mission)[0]:
                _last_lookups[mid] = out
            else:
                safe_candidates = [c if c in kept else {'kind': c['kind'], 'id': c['id'], 'withheld': True}
                                   for c in candidates]
                context = None
                if out.get('context') and safe_candidates and not safe_candidates[0].get('withheld'):
                    first = safe_candidates[0]
                    # Piece context has passed mission_view. Other adapters
                    # must still redact private subfields for the room reader.
                    context = (out['context'] if first['kind'] in access.KINDS else
                               subjects.context(first['kind'], first['id'], agent_tools_v2._REGISTRY_READER,
                                                facet=args.get('facet') or None))
                # A clear winner is returned alone; a tie has no context.
                _last_lookups[mid] = {
                    'status': out.get('status'), 'candidates': safe_candidates,
                    'context': context,
                }
            # The stored words name only what any adult may read: the tool's own
            # message can name the withheld record ("Found Disney World.").
            said = out.get('message') if not withheld else (
                f"{withheld} record(s) only some of the family may see; shown to the planner once, not kept."
                + (" Also: " + '; '.join(c['title'] for c in kept) if kept else ''))
            out = {'status': out.get('status'), 'message': said, 'candidates': kept, 'withheld': withheld}
        else:
            with agent_tools_v2.mission_context(mid):
                out = agent_tools_v2.execute_tool(name, args, actor=read_viewer(mission))
        storage.add_mission_step(mid, {'kind': 'tool', 'name': name,
                                       'args_json': stored_args,
                                       'result_json': out})
        return storage.get_mission(mid)

    if action == 'subject':
        from services import subjects, access
        kind = (res.get('kind') or '').strip()
        sid = str(res.get('id') or '').strip()
        row = subjects.load(kind, sid) if kind in subjects.KINDS else None
        if row is None or not (access.mission_view(mission, kind, row) is not None
                               if kind in access.KINDS else subjects.visible(kind, row, _finder(mission))):
            storage.add_mission_step(mid, {'kind': 'note', 'name': 'refused',
                                           'result_json': {'note': 'no readable record to bind'}})
            return storage.get_mission(mid)
        with storage.db_lock:
            from services import planned
            current = storage.get_mission(mid)
            if subject_of(current)[0] and planned.stage_pending(current):
                storage.add_mission_step(mid, {'kind': 'note', 'name': 'refused',
                    'result_json': {'note': 'Finish or stop the pending step first; then change what this is about.'}})
                return current
            if mission.get('origin_kind') == 'thread' and mission.get('origin_ref'):
                thread = storage.get_thread(mission['origin_ref'])
                if not thread:
                    storage.add_mission_step(mid, {'kind': 'note', 'name': 'refused',
                                                   'result_json': {'note': 'no thread to bind'}})
                    return storage.get_mission(mid)
                if thread.get('subject_kind'):
                    storage.add_mission_step(mid, {'kind': 'note', 'name': 'refused',
                        'result_json': {'note': f"already about {thread['subject_kind']} {thread.get('subject_id')}; a person unlinks it"}})
                    return storage.get_mission(mid)
                storage.update_thread(thread['id'], {'subject_kind': kind, 'subject_id': sid,
                    'subject_rev': int(thread.get('subject_rev') or 0) + 1,
                    'subject_history': subjects.history_after_binding(thread, kind, sid)})
                bound_kind, bound_id = 'thread', thread['id']
            else:
                storage.update_mission(mid, {'subject_kind': kind, 'subject_id': sid,
                    'subject_rev': int(mission.get('subject_rev') or 0) + 1,
                    'subject_history': subjects.history_after_binding(mission, kind, sid)})
                bound_kind, bound_id = 'mission', mid
            storage.add_mission_step(mid, {'kind': 'note', 'name': 'subject',
                'result_json': {'kind': kind, 'id': sid, 'title': subjects.title_of(kind, row)}})
            planned.pause_bound_work(mid, subjects.title_of(kind, row))
            from services import project_audience, situations
            project_audience.narrow_on_bind(bound_kind, situations.load(bound_kind, bound_id))
        return storage.get_mission(mid)

    if action == 'propose':
        name = res.get('tool') or ''
        if planned.running_work(storage.get_mission(mid)):
            result = planned.queue_row(mid, res)
            storage.add_mission_step(mid, {'kind': 'note',
                'name': 'refused' if result['status'] != 'success' else 'queued',
                'result_json': {'note': result['message']}})
            return storage.get_mission(mid)
        if name in EXCLUDED_TOOLS or name not in proposable_tools():
            storage.add_mission_step(mid, {'kind': 'note', 'name': 'refused',
                'result_json': {'note': f"{name} is not proposable"}})
            return storage.get_mission(mid)
        from services import chat_actions
        summary = (res.get('summary') or res.get('why') or name).strip()
        made = chat_actions.create_action_proposal(
            name, summary, res.get('args') or {},
            created_by_member_id=mission.get('created_by'),
            extra_allowed=proposable_tools(), extra={'origin_kind': 'mission', 'origin_id': mid})
        storage.add_mission_step(mid, {'kind': 'proposal', 'name': name,
                                       'args_json': res.get('args') or {},
                                       'result_json': {**made,
                                                       'why': res.get('why')}})
        from services import situations as _sit
        _sit.touched('mission', mid)
        return storage.get_mission(mid)

    if action == 'find_options':
        from services import find_options
        out = find_options.run(mission, res)
        with storage.db_lock:
            if not planned.work_is_current(mid, stage_id, int(mission.get('project_pause_rev') or 0)):
                return storage.get_mission(mid)
            storage.add_mission_step(mid, {'kind': 'tool', 'name': 'find_options',
                'args_json': {k: res[k] for k in ('what', 'facts', 'count') if k in res}, 'result_json': out})
        return storage.get_mission(mid)

    if action == 'look_up':
        from services import page_lookup
        url = res.get('url') or ''
        out = page_lookup.look_up_page(url, mid, facts=res.get('facts'))
        with storage.db_lock:
            if not planned.work_is_current(mid, stage_id, int(mission.get('project_pause_rev') or 0)):
                return storage.get_mission(mid)
            storage.add_mission_step(mid, {'kind': 'tool', 'name': 'look_up',
                                           'args_json': {'url': url, **({'facts': res['facts']} if 'facts' in res else {})}, 'result_json': out})
        return storage.get_mission(mid)

    if action == 'research':
        from services import web
        question = (res.get('question') or '').strip()
        # A mission is paid work: its research bills the paid key (the pro
        # pool's), out of reach of the free key's per-minute cap that the Mind,
        # the notes and the vision reads all share. No paid key: the free one.
        paid = model_pools.api_key_for_pool('pro', settings)
        out = web.research(question, api_key=paid or None)
        with storage.db_lock:
            if not planned.work_is_current(mid, stage_id, int(mission.get('project_pause_rev') or 0)):
                return storage.get_mission(mid)
            msg = str(out.get('message') or '') if isinstance(out, dict) else ''
            if out.get('status') == 'error' and '429' in msg and not any(w in msg.lower() for w in ('per day', 'perday', 'daily')):
                # A per-minute cap is a two-minute matter, not a failed step.
                storage.add_mission_step(mid, {'kind': 'note', 'name': 'research_retry',
                                               'result_json': {'note': f"rate limited while searching for '{question}'; trying again in 2 minutes"}})
                storage.update_mission(mid, {'status': 'waiting_retry', 'retry_at': time.time() + 120})
                return storage.get_mission(mid)
            storage.add_mission_step(mid, {'kind': 'tool', 'name': 'research',
                                           'args_json': {'question': res.get('question')},
                                           'result_json': out})
        return storage.get_mission(mid)

    if action == 'browse':
        goal = (res.get('goal') or '').strip()
        site = (res.get('site') or '').strip().lower().replace('https://', '').replace('http://', '').split('/')[0]
        if not goal or not site:
            storage.add_mission_step(mid, {'kind': 'note', 'name': 'refused',
                                           'result_json': {'note': 'browse needs a goal and a site'}})
            return storage.get_mission(mid)
        from services import browse as _b
        start_url = (res.get('start_url') or '').strip() or None
        if start_url and _b._domain(start_url) != _b._domain(f'https://{site}'):
            start_url = None            # resume only where the site itself stopped
        start_browse(mission, goal, site, start_url=start_url)
        return storage.get_mission(mid)

    if action == 'draft':
        from services import access
        plan = (storage.get_mission(mid) or {}).get('plan')
        if plan and plan.get('state') not in ('done', 'stopped'):
            storage.add_mission_step(mid, {'kind': 'note', 'name': 'refused',
                'result_json': {'note': 'Propose draft_thread_message with the thread id in a follow-up build.'}})
            return storage.get_mission(mid)
        thread = None
        if mission.get('origin_kind') == 'thread':
            thread = storage.get_thread(mission.get('origin_ref'))
            if access.mission_view(mission, 'thread', thread) is None:
                thread = None
        thread = thread or _match_thread(res.get('thread_title'), mission=mission)
        if not thread:
            storage.add_mission_step(mid, {'kind': 'note', 'name': 'refused',
                'result_json': {'note': 'no unambiguous thread matched — a tie '
                                        'declines; ask the user which thread, or '
                                        'finish with the draft text in your '
                                        'summary'}})
            return storage.get_mission(mid)
        from services import threads as _threads
        out = _threads.draft_message(thread['id'],
                                     intent=(res.get('intent') or '').strip())
        storage.add_mission_step(mid, {'kind': 'draft', 'name': thread.get('title'),
                                       'args_json': {'intent': res.get('intent'), 'thread_id': thread['id']},
                                       'result_json': out})
        return storage.get_mission(mid)

    if action == 'ask_user':
        q = (res.get('question') or '').strip()
        from services import projects
        projects.on_question(mid, q)
        storage.add_mission_step(mid, {'kind': 'ask', 'name': 'question', 'result_json': {'question': q}})
        row = _close(mid, 'waiting_user')
        # Coming back (browse missions §4): the question reaches the person
        # with the ways to answer.
        _dm_person(mission, f"{q} (mission: {mission.get('goal')}). Reply here, or on the thread card.")
        return row

    if action == 'present':
        with storage.db_lock:
            from services import boards
            mission = storage.get_mission(mid)
            work = planned.running_work(mission)
            plan = mission.get('plan')
            if plan and not work and any(s.get('state') in ('proposed', 'running')
                    or (s.get('kind') == 'work' and s.get('state') == 'pending') for s in plan.get('stages', [])):
                storage.add_mission_step(mid, {'kind': 'note', 'name': 'refused',
                    'result_json': {'note': 'Finish the open stages before finishing the plan.'}})
                return storage.get_mission(mid)
            existing = boards.get(mission.get('board_id')) if mission.get('board_id') else None
            if not mission.get('board_id') and mission.get('project_id'):
                existing = next((b for b in boards.for_project(mission['project_id'])
                                 if b.get('rounds') and b['rounds'][0].get('mission_id') == mid),None)
                if existing:
                    storage.update_mission(mid,{'board_id':existing['id']})
                    mission = storage.get_mission(mid)
            present_stage_id = work['id'] if work else None
            steps = storage.get_mission_steps(mid)
            boundary = max((i for i, s in enumerate(steps) if s.get('name') == 'present'
                and (s.get('result_json') or {}).get('stage_id') == present_stage_id), default=-1)
            failed_before = sum(s.get('name') == 'present_refused'
                and (s.get('result_json') or {}).get('stage_id') == present_stage_id for s in steps[boundary + 1:])
            fields, note = boards.build_from_present(res, mission, existing, last_attempt=failed_before >= 2)
            if note:
                steps = storage.get_mission_steps(mid)
                boundary = max((i for i, s in enumerate(steps) if s.get('name') == 'present'
                    and (s.get('result_json') or {}).get('stage_id') == present_stage_id), default=-1)
                failed_before = sum(s.get('name') == 'present_refused'
                    and (s.get('result_json') or {}).get('stage_id') == present_stage_id for s in steps[boundary + 1:])
                storage.add_mission_step(mid, {'kind': 'note', 'name': 'present_refused',
                    'result_json': {'note': note, 'stage_id': present_stage_id, 'present': _compact(res, 4000)}})
                if failed_before < 2:
                    return storage.get_mission(mid)
                if work:
                    result = planned.finish_work(mid, {**res, 'stage_id': work['id']})
                    storage.add_mission_step(mid, {'kind': 'note', 'name': 'stage_done' if result.get('status') == 'success' else 'refused',
                        'result_json': {'note': result.get('message')}})
                    return storage.get_mission(mid)
                storage.add_mission_step(mid, {'kind': 'llm', 'name': 'finish', 'result_json': res})
                if plan: plan['state'] = 'done'
                _close(mid, 'done', finish_delivery=True, summary=(res.get('summary') or '').strip(), **({'plan': plan} if plan else {}))
                return _finish_tail(mission, res)
            board = existing or boards.create(fields, search_finished=True)
            summary_board = {**board, 'options': board['options'] + fields['options']} if existing else board
            res = {**res, 'summary': boards.drop_wrong_counts((res.get('summary') or '').strip(), summary_board,
                allowed={len(fields['options'])} if existing else None)}
            if fields.get('left_off'):
                res['left_off'] = fields['left_off']
            else:
                res.pop('left_off', None)
            if work:
                result = planned.planner_action(mid, {**res, 'stage_id': work['id'], 'board_id': board['id']})
                if result.get('status') != 'success':
                    if not existing: boards.discard(board['id'])
                    storage.add_mission_step(mid, {'kind': 'note', 'name': 'refused', 'result_json': {'note': result.get('message')}})
                    return storage.get_mission(mid)
                if existing: board = boards.append_round(board['id'], fields, mission)
                storage.update_mission(mid, {'board_id': board['id']})
                storage.add_mission_step(mid, {'kind': 'llm', 'name': 'present', 'result_json': {**res, 'stage_id': present_stage_id, 'board_id': board['id']}})
                missions_row = storage.get_mission(mid)
                shown = boards.card(board)
                if existing:
                    kept = board['rounds'][-1]['kept_at_start']
                    shown['note'] = boards.C.round_note(len(fields['options']), board['noun'],
                        [s['role'] for s in board['slots'] if s['id'] in kept])
                if planned.later_work_pending(missions_row, present_stage_id):
                    _dm_person(missions_row, _board_count_summary((res.get('summary') or '').strip(), missions_row), card=shown)
                else:
                    storage.update_mission(mid, {'board_card_pending':board['id']})
                    missions_row = storage.get_mission(mid)
                return missions_row
            if existing: board = boards.append_round(board['id'], fields, mission)
            storage.update_mission(mid, {'board_id': board['id']})
            storage.add_mission_step(mid, {'kind': 'llm', 'name': 'present', 'result_json': {**res, 'stage_id': present_stage_id, 'board_id': board['id']}})
            if plan: plan['state'] = 'done'
            _close(mid, 'done', finish_delivery=True, summary=(res.get('summary') or '').strip(), **({'plan': plan} if plan else {}))
            shown = None if plan else boards.card(board)
            if existing and shown:
                kept = board['rounds'][-1]['kept_at_start']
                shown['note'] = boards.C.round_note(len(fields['options']), board['noun'],
                    [s['role'] for s in board['slots'] if s['id'] in kept])
            return _finish_tail(mission, res, card=shown)

    if action == 'finish':
        with storage.db_lock:
            mission = storage.get_mission(mid)
            plan = mission.get('plan')
            if plan and any(s.get('state') in ('proposed', 'running')
                            or (s.get('kind') == 'work' and s.get('state') == 'pending')
                            for s in plan.get('stages', [])):
                storage.add_mission_step(mid, {'kind': 'note', 'name': 'refused',
                                               'result_json': {'note': 'Finish the open stages before finishing the plan.'}})
                return storage.get_mission(mid)
            why = _finish_too_early(mission, res)
            if why:
                # Once: a goal about a site's prices, slots or scheduling is not
                # finished until this mission has browsed the site (2026-10-11: the
                # planner repeated the thread's old "call them" and finished in one step).
                storage.add_mission_step(mid, {'kind': 'note', 'name': 'finish_refused', 'result_json': {'note': why}})
                return storage.get_mission(mid)
            storage.add_mission_step(mid, {'kind': 'llm', 'name': 'finish',
                                           'result_json': res})
            if plan:
                plan['state'] = 'done'
            row = _close(mid, 'done', finish_delivery=True, summary=(res.get('summary') or '').strip(),
                         **({'plan': plan} if plan else {}))
        _finish_tail(mission, res)
        return row

    if action == 'give_up':
        storage.add_mission_step(mid, {'kind': 'llm', 'name': 'give_up',
                                       'result_json': res})
        return _close(mid, 'blocked', error=(res.get('reason') or '').strip())

    storage.add_mission_step(mid, {'kind': 'note', 'name': 'unparsed',
                                   'result_json': {'got': _compact(res, 300)}})
    return storage.get_mission(mid)


def _finish_tail(mission, res, card=None):
    mid = mission['id']
    mission = storage.get_mission(mid)
    # The draft and finish are separate scheduler steps; use the captured
    # revision saved with the draft, never a new read at finish time.
    drafts = [(s.get('ts') or 0, s.get('result_json') or {}) for s in storage.get_mission_steps(mid)
              if s.get('kind') == 'draft'
              and (s.get('args_json') or {}).get('thread_id') == mission.get('origin_ref')
              and (s.get('result_json') or {}).get('status') == 'ok']
    # Planned thread drafts reach draft_message through the approved tool
    # wrapper. Plain draft_message stage rows only save supplied words and
    # have no thread revision, so they fall back to the launch revision.
    drafts.extend((row.get('done_at') or 0, row.get('result') or {})
                  for stage in (mission.get('plan') or {}).get('stages', [])
                  for row in stage.get('rows', [])
                  if row.get('tool') == 'draft_thread_message' and row.get('state') == 'done'
                  and (row.get('result') or {}).get('thread_id') == mission.get('origin_ref'))
    draft = max(drafts, key=lambda item: item[0])[1] if drafts else {}
    # No drafted revision (research, browse, a plain draft row): the
    # thread's revision captured at launch. A legacy row without one is None.
    rev = draft.get('next_action_rev')
    if rev is None and mission.get('origin_kind') == 'thread':
        rev = mission.get('origin_rev')
    _land_finish(mission, res, next_action_rev=rev, card=card)
    return storage.get_mission(mid)


def _seed_thread_context(mission_id: str, thread: dict) -> None:
    """Doorway 2 (thread) must not ship the mission blind (spec: the mission's
    context needs title/goal/counterparty/history-tail). One note step, added
    before the engine ever calls the model, so the very first digest
    `_user_prompt` builds already carries what the thread knows — before this
    fix all it said was '(Opened from thread <id>)', an opaque id the model
    has no way to use. Covers both thread doorways at once (the button and
    chat's fuzzy title match) because both funnel through `launch()`."""
    from services import access
    mission = storage.get_mission(mission_id) or {}
    if access.mission_view(mission, 'thread', thread) is None:
        return
    counterparty = {k: thread.get(k) for k in
                    ('counterparty_name', 'counterparty_email', 'contact_id')}
    history_tail = [{'kind': h.get('kind'), 'text': _compact(h.get('text'), 300)}
                    for h in (thread.get('history') or [])[-5:]]
    storage.add_mission_step(mission_id, {'kind': 'note', 'name': 'thread_context',
        'result_json': {
            'title': thread.get('title'),
            'goal': thread.get('goal'),
            'counterparty': counterparty,
            'state': thread.get('state'),
            'next_action': thread.get('next_action'),
            'next_action_at': thread.get('next_action_at'),
            'history_tail': history_tail,
        }})


def launch(goal: str, origin_kind: str = 'manual', origin_ref=None,
           created_by=None, tier: str = 'mission', project_id: str = None,
           subject: tuple = None, interaction: str = None, board_id: str = None,
           count_launch: bool = True) -> dict:
    settings = storage.get_settings() or {}
    if not settings.get('missions_enabled', False):
        return {'status': 'disabled',
                'message': 'Missions are switched off (Config → Missions).'}
    goal = (goal or '').strip()
    if not goal:
        return {'status': 'empty', 'message': 'Give the mission a goal first.'}
    if tier != 'flash' and not model_pools.api_key_for_pool('pro', settings):
        return {'status': 'no_key',
                'message': 'Missions need the paid Gemini key (Config → Missions).'}
    cap = int(settings.get('mission_cap_launch', CAPS_DEFAULT['launch']))
    if count_launch and not _bump_call('launch', cap):
        return {'status': 'capped',
                'message': f"That's {cap} missions today — the cap resets tomorrow."}
    from services import projects
    actor = storage.get_member(created_by) if created_by else None
    with storage.db_lock:
        thread = storage.get_thread(origin_ref) if origin_kind == 'thread' and origin_ref else None
        if origin_kind == 'thread':
            from services import access
            if not thread or access.gone('thread', thread):
                return {'status': 'not_found', 'message': 'That thread is no longer available.'}
        if thread:
            # Bind the origin's home before insertion; it cannot briefly exist
            # outside the project whose deletion owns it.
            project_id = projects.adopt('thread', thread['id'], actor)
        fields = {'goal': goal, 'origin_kind': origin_kind,
                  'origin_ref': origin_ref, 'created_by': created_by,
                  'tier': tier, 'project_id': project_id}
        if board_id: fields['board_id'] = board_id
        if thread:
            # The thread's next-step revision at launch: a finish with no
            # drafted revision of its own compares against this, so a
            # successor a person set while the work ran is never overwritten.
            fields['origin_rev'] = int(thread.get('next_action_rev') or 0)
        if interaction == 'voice':
            fields['interaction'] = interaction
        if subject and subject[0] and subject[1]:
            from services import subjects
            fields.update(subject_kind=subject[0], subject_id=subject[1], subject_rev=1,
                          subject_history=subjects.history_after_binding({}, subject[0], subject[1]))
        mid = storage.add_mission(fields)
        if not mid:
            return {'status': 'not_found', 'message': 'That project is no longer available.'}
        projects.adopt('mission', mid, actor, project_id=project_id)
    if origin_kind == 'thread' and origin_ref:
        if thread:
            _seed_thread_context(mid, thread)
    wake()
    from services import situations as _sit
    _sit.touched('mission', mid)
    logger.info(f"[missions] launched {mid} ({origin_kind}): {goal[:80]}")
    return {'status': 'launched', 'mission_id': mid,
            'message': 'Mission started — watch the Missions page; nothing '
                       'runs without approval.'}


def tick(now: datetime.datetime = None) -> dict:
    """Compatibility scheduler: retain the return shape and steps per tick."""
    with _run_lock:
        return _tick_once(now, STEPS_PER_TICK)[0]


def run_until_idle(max_steps: int = 200) -> dict:
    """Drain serially, stopping on idle, a stalled row, or the safety limit.

    As in tick(), advanced counts step attempts, including a no-progress one.
    A max result reports step_count_grew so the loop can bound row-only churn.
    """
    with _run_lock:
        advanced = 0
        step_count_grew = False
        if STOP.is_set():
            return {'advanced': advanced, 'stopped': 'shutdown'}
        if not (storage.get_settings() or {}).get('missions_enabled', False):
            return {'advanced': 0, 'stopped': 'idle'}
        for _ in range(max_steps):
            if STOP.is_set():
                return {'advanced': advanced, 'stopped': 'shutdown'}
            result, no_progress, grew = _tick_once(honor_stop=True)
            advanced += result.get('advanced', 0)
            step_count_grew = step_count_grew or grew
            if STOP.is_set():
                return {'advanced': advanced, 'stopped': 'shutdown'}
            if no_progress:
                logger.warning('Missions scheduler stopped: no progress')
                return {'advanced': advanced, 'stopped': 'no_progress'}
            if not result.get('advanced'):
                return {'advanced': advanced, 'stopped': 'idle'}
        return {'advanced': advanced, 'stopped': 'max', 'step_count_grew': step_count_grew}


def _tick_once(now: datetime.datetime = None, step_limit: int = 1, *, honor_stop: bool = False) -> tuple:
    """Return tick output, no-progress and count-growth; STOP is opt-in."""
    from services import planned
    planned.reconcile()
    now = now or datetime.datetime.now()
    settings = storage.get_settings() or {}
    if not settings.get('missions_enabled', False):
        return {'status': 'disabled'}, False, False
    ts = now.timestamp()

    for row in storage.get_missions(status='waiting_retry'):
        try:
            with deletion.acting_for('mission', row['id']):
                if (row.get('retry_at') or 0) <= ts:
                    storage.update_mission(row['id'], {'status': 'running',
                                                       'retry_at': None})
        except deletion.Cancelled:
            continue


    # A browse whose thread died (crash, restart) must not strand the mission.
    for row in storage.get_missions(status='browsing'):
        try:
            with deletion.acting_for('mission', row['id']):
                # One lock for the decision and its writes: a worker's on_attempt (same
                # lock) either pressed before this (its attempt is pending here and is
                # verified) or finds the mission no longer browsing and presses nothing.
                question = None
                with storage.db_lock:
                    cur = storage.get_mission(row['id']) or {}
                    if cur.get('status') != 'browsing':
                        continue
                    steps = storage.get_mission_steps(row['id'])
                    b = next((s for s in reversed(steps) if s.get('kind') == 'browse'), None)
                    # Pause restores the browse status, but its old worker may already
                    # have acknowledged cancellation. Its result is never applied;
                    # the planner can now choose how to continue the same work.
                    if not cur.get('paused_by_project') and (b or {}).get('result_json') == {
                            'outcome': 'cancelled', 'text': 'Paused'}:
                        _close(row['id'], 'running')
                        continue
                    if not (b and b.get('result_json') is None and (b.get('ts') or 0) < ts - BROWSE_LOST_S):
                        continue
                    storage.add_mission_step(row['id'], {'kind': 'note', 'name': 'browse',
                                                         'result_json': {'note': f'the browse was lost (no result after {BROWSE_LOST_S // 60} minutes)'}})
                    # A dead worker that had pressed: the press may have happened, so
                    # the parent is asked; the mission never just runs on (spec §2).
                    pending = [a for a in attempts_for(row['id']) if a.get('browse_step_id') == b['id'] and a.get('outcome') is None]
                    if pending:
                        for a in pending:
                            _write_attempt(a['step_id'], {**a, 'outcome': 'unknown'})
                        question = _add_verify_ask(row['id'], {**pending[-1], 'outcome': 'unknown'})
                        storage.update_mission(row['id'], {'status': 'waiting_user'})
                    else:
                        storage.update_mission(row['id'], {'status': 'running'})
                if question:
                    _close(row['id'], 'waiting_user')
                    _dm_person(cur, question + VERIFY_TAIL)
        except deletion.Cancelled:
            continue

    running = sorted(storage.get_missions(status=RUNNABLE),
                     key=lambda r: r.get('created_at') or 0)
    out = {'status': 'ticked', 'advanced': 0}
    no_progress = False
    step_count_grew = False
    if running:
        mission = running[0]
        for _ in range(step_limit):
            if honor_stop and STOP.is_set():
                break
            before = deepcopy(storage.get_mission(mission['id']))
            before_steps = {s['id'] for s in storage.get_mission_steps(mission['id'])}
            if honor_stop and STOP.is_set():
                break
            mission = step(mission)
            out['advanced'] += 1
            after_steps = {s['id'] for s in storage.get_mission_steps(mission['id'])}
            after = storage.get_mission(mission['id'])
            step_count_grew = step_count_grew or (
                int((after or {}).get('step_count') or 0) > int((before or {}).get('step_count') or 0))
            no_progress = (after == before and not (after_steps - before_steps))
            if no_progress:
                break
            if mission.get('status') not in RUNNABLE:
                break
    else:
        cutoff = ts - RETENTION_DAYS * 86400
        pruned = storage.prune_missions(cutoff)
        if pruned:
            out['pruned'] = pruned
    return out, no_progress, step_count_grew
