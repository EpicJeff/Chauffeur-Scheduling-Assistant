"""Typed agent action-proposals for the family chat.

The agent proposes a schedule-changing action as an interactive card; a parent
taps Approve; approval executes the action through the same tested v1/v2 handlers
the agent would call directly. This is the "ask before acting" safety layer:
a proposal is a dismissible card, never a silent mutation, and the approval tap
is where the parent/admin gate is enforced.

Distinct from services/email_ingest event proposals (which create calendar
events from email) — these carry a typed *action* over the scheduler.
"""
import logging
import re
from typing import Dict, Any, Optional
from contextlib import nullcontext
from functools import wraps
from services import deletion, boards_contract as C

logger = logging.getLogger(__name__)

# --- Implicit detection funnel (Layer 3) -------------------------------------
# Tier 1: a cheap, deterministic keyword pre-filter. High-precision phrases only
# — the cost of a miss (someone must @argyle explicitly) is far lower than the
# cost of the bot butting into ordinary chatter. Expand as measured precision
# from real @argyle usage justifies it.
SUGGESTION_PATTERNS = [
    r"can'?t drive", r"cannot drive", r"can'?t make it", r"won'?t make it",
    r"can'?t do the (pick|drop)", r"can someone (drive|take|pick|grab)",
    r"we'?re out of", r"we are out of", r"need to (buy|grab|pick up)",
    r"reschedul", r"swap (the )?(drive|pickup|dropoff)",
]
_SUGGESTION_RE = re.compile("|".join(SUGGESTION_PATTERNS), re.IGNORECASE)

# Tier 2 confidence needed before the agent is even run on an unsolicited line.
SUGGESTION_CONFIDENCE_THRESHOLD = 0.6


def suggests_action(body: str) -> bool:
    """Tier 1: does this line plausibly imply a schedulable action?"""
    return bool(body) and bool(_SUGGESTION_RE.search(body))


def classify_actionable(body: str) -> Dict[str, Any]:
    """Tier 2: one cheap single-shot LLM classification of whether a family-chat
    line implies a schedule action the agent should offer to handle. Fail-closed
    — any error or missing key returns actionable=False so the funnel never
    butts in on uncertainty. Mocked in tests."""
    from services.storage import get_settings
    settings = get_settings()
    api_key = settings.get('llm_gemini_api_key', '')
    if not api_key:
        return {"actionable": False, "confidence": 0.0}
    system = (
        "You are a strict classifier for a family logistics app. Decide whether the message "
        "implies an action the assistant should offer to handle: reassigning a driver, marking "
        "someone unavailable, changing/rescheduling a drive, or adding an errand/shopping item. "
        "Casual chatter, jokes, and general talk are NOT actionable. Respond ONLY as JSON: "
        '{\"actionable\": true|false, \"confidence\": 0.0-1.0}.'
    )
    try:
        from services import model_pools
        # Background tier (gemma first): this runs after the chat line is
        # already posted, so a slow answer only delays an optional suggestion.
        res = model_pools.call_pool_json('background', api_key, system, body,
                                         timeout_s=20, gemma_timeout_s=120,
                                         settings=settings)
        if res.get("error"):
            raise RuntimeError(str(res["error"]))
        return {"actionable": bool(res.get("actionable")),
                "confidence": float(res.get("confidence") or 0.0)}
    except Exception as e:
        logger.warning(f"classify_actionable failed (fail-closed): {e}")
        return {"actionable": False, "confidence": 0.0}

# Actions the agent may propose. Every one changes the schedule/calendar, so
# each requires an approving parent/adult and flags a re-solve on success.
ADMIN_ACTIONS = {
    "choose_double_booking",
    "reassign_driver", "clear_assignment",
    "add_routing_rule", "delete_routing_rule",
    "add_priority_rule", "delete_priority_rule",
    "add_errand", "update_errand", "delete_errand", "add_errand_rule",
    "create_event",
    "add_car_stop",
    "approve_week_plan",
    "add_shopping_errand",
    "add_invited_occasion",
    # The coverage ladder's rungs (docs/needs_you_design.md). Each one is a
    # real thing the app can do — an option that only prints advice was the
    # fake door this arc removed.
    "ask_outside_hand",
    "skip_occurrence",
    # Negotiation: the tap that turns a found deal into real asks. The search
    # is free and automatic; the ASKING is a person's decision, always.
    "ask_deal",
    # Programs: the tap on the session-ask finding. It logs a session the way
    # a person saying "yes, it happened" always has -- through the same
    # services.programs.log_session a hand-typed confirmation would use.
    "log_program_session",
    # Programs: the tap on the drift finding. A window somebody deleted by
    # hand is never silently put back: these offers open the days editor.
    "reshape_program",
    "change_program_days",
}

# Human-friendly label shown as the card's action badge.
ACTION_LABELS = {
    'board_round': C.SEARCH_LABELS['room'],
    "reassign_driver": "Reassign driver",
    "clear_assignment": "Clear assignment",
    "add_routing_rule": "Add rule",
    "delete_routing_rule": "Remove rule",
    "add_priority_rule": "Add priority",
    "delete_priority_rule": "Remove priority",
    "add_errand": "Add errand",
    "update_errand": "Update errand",
    "delete_errand": "Remove errand",
    "add_errand_rule": "Add errand rule",
    "create_event": "Add to calendar",
    "add_car_stop": "Car stop",
    "approve_week_plan": "Week of dinners",
    "add_shopping_errand": "Shopping trip",
    "add_invited_occasion": "Track a present",
    "ask_outside_hand": "Ask for cover",
    "skip_occurrence": "Skip this one",
    "ask_deal": "Ask them",
    "log_program_session": "Yes, it happened",
    "reshape_program": "Change the days",
    "change_program_days": "Change the days",
}


def _is_admin(member) -> bool:
    return bool(member) and member.get('role') in ('parent', 'adult')


def _create_event(payload: dict) -> dict:
    """Insert a calendar event from a proposed create_event action.

    The payload comes straight from the LLM, which reliably emits NAIVE ISO
    datetimes ("2026-08-05T16:00:00") — Google rejects any dateTime without a
    zone ("Missing time zone definition"), which surfaced to parents as a bare
    "the calendar rejected the event" after they'd already tapped Approve. So
    normalize here: naive datetimes get the server's local offset, all-day
    ends are made exclusive (Google's convention), and unparseable times get
    a specific message instead of the generic rejection."""
    from datetime import date, datetime, timedelta
    from services import storage
    from services import calendar as gcal
    title = (payload.get("title") or "").strip()
    start, end = payload.get("start"), payload.get("end")
    if not title or not start or not end:
        return {"status": "error", "message": "I need a title, start, and end time to create an event."}
    calendar_id = payload.get("calendar_id") or storage.get_settings().get("default_calendar_id")
    if not calendar_id:
        return {"status": "error", "message": "No default calendar is set — set one in settings first."}
    if payload.get("all_day"):
        try:
            s = date.fromisoformat(str(start)[:10])
            e = date.fromisoformat(str(end)[:10])
        except ValueError:
            return {"status": "error",
                    "message": f"I couldn't understand those dates ({start} – {end})."}
        if e <= s:
            e = s + timedelta(days=1)   # Google's all-day end date is exclusive
        body_start, body_end = {"date": s.isoformat()}, {"date": e.isoformat()}
    else:
        try:
            s_dt = datetime.fromisoformat(str(start))
            e_dt = datetime.fromisoformat(str(end))
        except ValueError:
            return {"status": "error",
                    "message": f"I couldn't understand those times ({start} – {end}). "
                               "Try again with a specific date and time."}
        if s_dt.tzinfo is None:
            s_dt = s_dt.astimezone()   # naive = server-local
        if e_dt.tzinfo is None:
            e_dt = e_dt.astimezone()
        if e_dt <= s_dt:
            return {"status": "error",
                    "message": f"The end time ({end}) isn't after the start time ({start})."}
        body_start, body_end = {"dateTime": s_dt.isoformat()}, {"dateTime": e_dt.isoformat()}
        # Name the calendar's real zone — an offset-only dateTime pins the
        # event to a fixed GMT offset in the Calendar edit UI.
        tz = gcal.get_calendar_timezone(calendar_id)
        if tz:
            body_start["timeZone"] = body_end["timeZone"] = tz
    body = {"summary": title, "start": body_start, "end": body_end}
    if payload.get("location"):
        # LLM locations are usually bare venue names; resolve to a routable
        # address so the solver can actually route to the event.
        from services import maps
        body["location"] = maps.resolve_routable_location(payload["location"])
    if payload.get("description"):
        body["description"] = payload["description"]
    deletion.check()
    gid = gcal.insert_event(calendar_id, body)
    deletion.check()
    if not gid:
        return {"status": "error",
                "message": f"The calendar rejected the event — check that '{calendar_id}' "
                           "is writable (the server log has Google's exact error)."}
    return {"status": "success", "message": f"Added '{title}' to the calendar.", "event_id": gid}


def _add_car_stop(payload: dict) -> dict:
    """Materialize an approved fuel-stop / charge-buffer proposal (C3,
    docs/car_errand_proposals_design.md) as a priority errand; the errand pass
    then places it minimum-detour — before the first event, between events,
    drop-off-and-run, or on the way home."""
    from services import storage
    from models.schemas import Errand
    title = (payload.get('title') or '').strip()
    location = (payload.get('location') or '').strip()
    if not title or not location:
        return {"status": "error", "message": "The proposal is missing its title or location."}
    car_id = str(payload.get('car_id') or '')
    starts_on = None
    td = (payload.get('target_date') or '').strip()
    if td:
        try:
            import datetime as _dt
            starts_on = _dt.datetime.fromisoformat(td).timestamp()
        except ValueError:
            starts_on = None
    errand = Errand(
        title=title, location=location,
        duration_mins=int(payload.get('duration_mins') or 15),
        priority=1, window_days=1, starts_on=starts_on,
        tags=['auto_car_fuel', car_id] if car_id else ['auto_car_fuel'],
        allowed_drivers=[str(x) for x in (payload.get('allowed_drivers') or [])],
    )
    storage.add_errand(errand.model_dump())
    return {"status": "success",
            "message": f"Added '{title}' — the solver will slot it with minimum detour."}


def _approve_week_plan(payload: dict) -> dict:
    """"How does this look?" — yes. Pins the proposed span and puts the whole
    week's fresh ingredients on the list (meals arc M6).

    The plan is RECOMPOSED at approval rather than replayed from the payload:
    between proposing and tapping yes the family may have swapped a night on
    the page, and the plan they are looking at must be the plan they get.
    """
    from services import meals
    start = (payload.get('start') or '').strip() or None
    days = int(payload.get('days') or 7)
    res = meals.approve_week(start, days, payload.get('list_id'))
    n_added, n_days = len(res['added']), res['day_count']
    if not n_added:
        return {"status": "success",
                "message": f"{n_days} nights are set — everything they need was already on the list."}
    return {"status": "success",
            "message": f"{n_days} nights are set and {n_added} item"
                       f"{'s' if n_added != 1 else ''} went on the list for the shop."}


def _skip_occurrence(payload: dict) -> dict:
    """"We're skipping it" — for ONE occurrence, whatever the event is.

    Deliberately not called "mark optional": the family is not changing what
    the event is, they are saying they are not going this once. The decision
    machinery underneath is the optional-events one (per-occurrence, keyed by
    the occurrence's own google id, series untouched), which is exactly the
    semantics wanted — only the `is_optional` precondition had to go, and that
    precondition was about who may DECIDE day by day, not about who may skip.
    """
    from services import optional_events, storage
    sched = storage.get_cached_schedule() or {}
    ev = next((e for e in (sched.get('events') or [])
               if str(e.get('id')) == str(payload.get('event_id'))), None)
    if not ev:
        return {"status": "error", "message": "That event is not in the current schedule."}
    return optional_events.record_decision(ev, 'skip',
                                           decided_by=payload.get('member_id'))


def _execute(action_type: str, payload: dict, approver=None) -> dict:
    """Run an approved action through the tested handlers."""
    from services import agent_tools_v2
    if action_type == 'board_round':
        from services import boards, storage, projects
        with storage.db_lock:
            pid = payload.get('proposal_id')
            prop = storage.get_action_proposal(pid) if pid else None
            if not prop or prop.get('action_type') != 'board_round':
                return {'status':'error','message':'That request is no longer available.'}
            if prop.get('result'): return prop['result']
            if prop.get('status') != 'proposed':
                return {'status':'error','message':'That request is already being handled.'}
            payload = dict(prop.get('payload') or {})
            board = boards.get(payload.get('board_id'))
            requester = storage.get_member(payload.get('requester_id'))
            if not projects._parent(approver or {}) or not boards.can_see(board,approver) or not boards.can_see(board,requester):
                return {'status':'error','message':'That request is no longer available.'}
            storage.update_action_proposal(pid, {'status':'executing'})
        try:
            outcome = boards.start_round(board, approver, note=payload.get('note') or '',
                anchor_option_id=payload.get('anchor_option_id'), over_limit=True)
        except (ValueError, PermissionError, boards.Stale) as exc:
            storage.update_action_proposal(pid, {'status':'proposed'})
            return {'status':'error','message':str(exc)}
        with storage.db_lock:
            if outcome.get('mission_id'):
                storage.update_mission(outcome['mission_id'], {'board_requester_id':payload['requester_id']})
            result = {**outcome,'status':'success','message':boards.C.SEARCH_LABELS['live']}
            storage.update_action_proposal(pid, {'result':result,'status':'approved','approved_by_member_id':approver['id']})
            return result
    if action_type == "add_car_stop":
        return _add_car_stop(payload)
    if action_type == "reassign_driver":
        from services.agent_tools_v2 import assign_driver_to_event_fuzzy
        return assign_driver_to_event_fuzzy(payload.get("event_name"),
                                            payload.get("driver_name"),
                                            payload.get("target_date"))
    if action_type == "clear_assignment":
        from services.agent_tools_v2 import remove_override_for_event_fuzzy
        return remove_override_for_event_fuzzy(payload.get("event_name"),
                                               payload.get("target_date"))
    if action_type == "create_event":
        return _create_event(payload)
    if action_type == "approve_week_plan":
        return _approve_week_plan(payload)
    if action_type == "add_shopping_errand":
        from services import shopping as _shop
        return _shop.create_errand_for_list(
            payload.get('list_id'), payload.get('weekday'),
            payload.get('duration_mins'), payload.get('location'),
            payload.get('recurring', True))
    if action_type == "add_invited_occasion":
        from services import occasions as _occ
        return _occ.accept_invitation(
            payload.get('event_id'), payload.get('title'),
            payload.get('anchor_date'), payload.get('member_ids'))
    if action_type == "ask_outside_hand":
        from services import coverage_options as _cov
        return _cov.start_ask(payload.get('event_id'), payload.get('contact_id'),
                              payload.get('contact_name'))
    if action_type == "skip_occurrence":
        return _skip_occurrence(payload)
    if action_type == "ask_deal" and "deal_id" in payload:
        from services import negotiation as _neg
        return _neg.start_asks(payload.get('deal_id'), payload.get('member_id'))
    if action_type == "log_program_session" and "program_id" in payload:
        from services import programs as _prog
        return _prog.log_session(payload.get('program_id'), source='asked',
                                 slot_date=payload.get('slot_date'))
    if action_type in ('change_program_days', 'reshape_program'):
        return {'status': 'success', 'schedule_dirty': False,
                'open': {'kind': 'program', 'id': payload.get('program_id'), 'menu': 'change_days'},
                'message': 'Open the program and choose Change the days.'}
    if action_type in agent_tools_v2.TOOL_HANDLERS:
        return agent_tools_v2.execute_tool(action_type, payload, actor=approver)
    return {"status": "error", "message": f"Unknown action type '{action_type}'."}


def run_suggestion_funnel(channel: dict, sender: dict, body: str,
                          proven: bool = False, device_id: str = None,
                          at_panel: bool = False) -> Optional[dict]:
    """Implicit detection (Layer 3), opt-in per family. Tier 1 (keyword) is
    gated by the caller. Here: Tier 2 cheap classify, then run the agent and
    surface a dismissible proposal card ONLY if it produced one. Never mutates
    anything and never posts plain chatter — worst case is a suggestion a parent
    ignores. Suggestion, never action. Returns the posted message (or None)."""
    from services import storage
    from services.agent_router import process_agent_request
    from services.agent_tools_v2 import _post_chat_message
    verdict = classify_actionable(body)
    if not verdict.get("actionable") or verdict.get("confidence", 0) < SUGGESTION_CONFIDENCE_THRESHOLD:
        return None
    try:
        res = process_agent_request(body, source="family", acting_member=sender,
                                    style_member=None,
                                    proven=proven, device_id=device_id, at_panel=at_panel)
    except Exception as e:
        logger.error(f"Suggestion funnel agent run failed: {e}")
        return None
    card = (res or {}).get("card")
    if not card or not card.get("proposal_id"):
        return None  # agent produced no concrete action — stay silent
    storage.update_action_proposal(card["proposal_id"], {"channel_id": channel["id"]})
    lead = f"It sounds like this might need a change — {res.get('message') or 'want me to handle it?'}"
    try:
        return _post_chat_message(channel, storage.ensure_argyle_member(), lead, card=card)
    except Exception as e:
        logger.error(f"Suggestion post failed: {e}")
        return None


def describe_proposal(action_type, payload):
    """The sole adapter from executable proposal fields to button words."""
    from datetime import date, datetime
    from services import action_effects
    p = payload if isinstance(payload, dict) else {}
    thing = p.get('event_name') or p.get('title') or p.get('event_title') or p.get('name')
    day = p.get('target_date') or p.get('anchor_date') or p.get('start')
    if day and thing:
        try:
            from services.double_booking import local_time
            d = date.fromisoformat(str(day)) if len(str(day)) == 10 else local_time(day).date()
            when = d.strftime('%A') if 0 <= (d - date.today()).days < 7 else d.isoformat()
            thing = when + ' ' + str(thing)
        except (ValueError, TypeError):
            pass
    return action_effects.describe(action_type, {
        'person': p.get('driver_name') or p.get('contact_name') or p.get('person_name'),
        'thing': thing, 'request': p.get('request') or p.get('what') or ('take ' + str(thing) if thing else None)})


def build_card(proposal_id: str, action_type: str, summary: str, status: str) -> dict:
    """The interactive card payload carried on an Argyle chat message. When the
    proposal is still open it offers Approve/Dismiss; once resolved it renders as
    a static status chip (no live buttons)."""
    from services import storage
    prop = storage.get_action_proposal(proposal_id) or {}
    words = describe_proposal(action_type, prop.get('payload'))
    # The card's title is the summary already, so an unworded action keeps
    # the plain button it always had.
    approve_label = 'Approve' if words['kind'] == 'run' else words['label']
    actions = []
    if status == "proposed":
        actions = [
            {"label": approve_label, "style": "primary", "proposal_id": proposal_id, "act": "approve"},
            {"label": "Dismiss", "style": "default", "proposal_id": proposal_id, "act": "dismiss"},
        ]
        if action_type == 'board_round':
            from services import boards_contract as C
            actions[0]['label'] = C.ASK_APPROVE
            actions[1]['label'] = C.ASK_DISMISS
    if status == 'proposed' and action_type == 'choose_double_booking':
        from services import storage
        prop = storage.get_action_proposal(proposal_id) or {}
        key = (prop.get('payload') or {}).get('key')
        record = next((r for r in (storage.get_cached_schedule() or {}).get('double_bookings', [])
                       if r['key'] == key and r['state'] == 'open'), None)
        actions = ([{'label': 'Going to ' + o['title'], 'style': 'primary',
                     'proposal_id': proposal_id, 'act': 'choose:' + o['event_id']}
                    for o in record['options']] if record else [])
        actions.append({'label': 'Dismiss', 'style': 'default',
                        'proposal_id': proposal_id, 'act': 'dismiss'})
    # ACTION_LABELS only names the ~15 chat-native actions; the mission
    # engine can propose any of the ~77 registry tools on top of those
    # (services/missions.py: proposable_tools()), and a raw action_type like
    # "assign_driver_to_event" is not something a parent should have to
    # parse before approving. Humanize anything not in the table rather than
    # showing the tool name verbatim.
    label = ACTION_LABELS.get(action_type) or action_type.replace('_', ' ').title()
    return {
        "kind": "action_proposal",
        "proposal_id": proposal_id,
        "action_type": action_type,
        "action_label": label,
        # Only while there is a button to explain.
        "effect": words["effect"] if status == 'proposed' else '',
        "title": summary,
        "status": status,          # proposed | approved | dismissed
        "actions": actions,
    }


def create_action_proposal(action_type: str, summary: str, payload: dict,
                           created_by_member_id: str = None,
                           extra_allowed: frozenset = frozenset(),
                           extra: dict = None) -> Dict[str, Any]:
    """Store a proposed action; return {status, message, proposal_id, card}.
    extra_allowed widens the proposable set for the mission engine ONLY —
    chat's own funnel never passes it, so chat behavior is unchanged."""
    from services import storage
    if action_type not in ADMIN_ACTIONS and action_type not in extra_allowed:
        return {"status": "error", "message": f"'{action_type}' is not a proposable action."}
    summary = (summary or action_type).strip()
    pid = storage.add_action_proposal({
        "action_type": action_type,
        "summary": summary,
        "payload": payload or {},
        "created_by_member_id": created_by_member_id,
        "channel_id": None,
        "requires_admin": True,
        **(extra or {}),
    })
    return {"status": "success", "proposal_id": pid,
            "message": summary,
            "card": build_card(pid, action_type, summary, "proposed")}


def run_row(proposal_id, approver, idem):
    """The stage runner's atomic, durable proposal execution door."""
    from services import storage, planned, budget_guard, agent_tools_v2
    with storage.db_lock:
        prop = storage.get_action_proposal(proposal_id)
        if not prop or prop.get('status') != 'proposed':
            return {'status': 'error', 'message': 'already handled', 'created': []}
        if not _is_admin(approver):
            return {'status': 'error', 'message': 'Only a parent or adult can approve this.', 'created': []}
        storage.update_action_proposal(proposal_id, {'status': 'executing'})
    payload = dict(prop.get('payload') or {})
    if planned.CONTRACT.get(prop['action_type'], {}).get('idem'):
        payload['idem'] = idem
    token = agent_tools_v2._mission_context.set(
        storage.get_mission(prop.get('origin_id')) if prop.get('origin_kind') == 'mission' else None)
    if prop['action_type'] == 'propose_program' and agent_tools_v2._mission_context.get():
        payload.setdefault('project_id', agent_tools_v2._mission_context.get().get('project_id'))
    try:
        requester = storage.get_member((agent_tools_v2._mission_context.get() or {}).get('created_by'))
        principal = requester if prop['action_type'] == 'propose_program' and (requester or {}).get('role') == 'child' else approver
        result = _execute(prop['action_type'], payload, approver=principal)
        draft_revision = ({k: result[k] for k in ('thread_id', 'next_action_rev') if k in result}
                          if prop['action_type'] == 'draft_thread_message' else {})
        budget = result.get('budget') is True
        ok = result.get('status') == 'success'
        result = {**{k: result[k] for k in ('choice_id', 'options', 'choice', 'run_id', 'notice') if k in result},
                  **draft_revision,
                  'status': 'waiting_choice' if result.get('status') == 'waiting_choice' else 'success' if ok else 'error',
                  'message': result.get('message') or ('Done.' if ok else 'That action failed.'),
                  'created': result.get('created') or []}
        if budget:
            result = {'status': 'error', 'message': "the day's limit", 'created': [], 'budget': True}
    except budget_guard.BudgetExhausted:
        result = {'status': 'error', 'message': "the day's limit", 'created': [], 'budget': True}
    except deletion.Cancelled:
        raise
    except Exception as exc:
        result = {'status': 'error', 'message': str(exc), 'created': []}
    finally:
        agent_tools_v2._mission_context.reset(token)
    with storage.db_lock, storage.db.transaction():
        status = ('waiting_choice' if result['status'] == 'waiting_choice'
                  else 'approved' if result['status'] == 'success' else 'failed')
        if status == 'failed' and prop['action_type'] == 'propose_program' \
                and not prop.get('stage_id') and prop.get('origin_kind') == 'mission':
            # Only the call that claimed and executed this proposal may make
            # its failure retryable. A losing tap returns before this write.
            status = 'proposed'
        storage.update_action_proposal(proposal_id, {
            'status': status,
            'result': result, 'approved_by_member_id': (approver or {}).get('id')})
        if result['status'] == 'waiting_choice' and not prop.get('stage_id') and prop.get('origin_kind') == 'mission':
            planned.record_program_choice(prop, result)
    if (prop['action_type'] == 'propose_program' and result['status'] == 'success'
            and result.get('run_id') and prop.get('origin_kind') == 'mission'):
        # A no-match curation made the run at once: its course card (spec §7).
        from services import missions
        mission = storage.get_mission(prop.get('origin_id'))
        if mission:
            missions.post_course_card(mission, result['run_id'], approver)
    return result


def _proposal_work(function):
    @wraps(function)
    def run(proposal_id, *args, **kwargs):
        from services import storage
        prop = storage.get_action_proposal(proposal_id) or {}
        source = prop.get('source') or {}
        kind = prop.get('origin_kind') or source.get('kind')
        rid = prop.get('origin_id') or source.get('id')
        context = deletion.acting_for(kind, rid) if kind in deletion.KINDS and rid else nullcontext()
        with context:
            return function(proposal_id, *args, **kwargs)
    return run


@_proposal_work
def act_on_proposal(proposal_id: str, act: str, approver_member: Optional[dict]) -> Dict[str, Any]:
    """Approve or dismiss a proposal. Returns {status, message, card, schedule_dirty}."""
    from services import storage
    prop = storage.get_action_proposal(proposal_id)
    if not prop:
        return {"status": "error", "message": "That action is no longer available."}
    if prop.get('action_type') in ('log_program_session', 'reshape_program', 'change_program_days'):
        from services import access
        row = access.KINDS['program'].load((prop.get('payload') or {}).get('program_id'))
        verb = 'session' if prop['action_type'] == 'log_program_session' else 'edit'
        if not access.record_actable('program', row, approver_member, verb):
            return {'status': 'error', 'message': 'That action is no longer available.'}
    if prop.get('stage_id'):
        return {'status': 'error', 'message': 'Handle this row through its stage.'}
    a_type, summary = prop.get("action_type"), prop.get("summary")
    if prop.get('status') == 'waiting_choice' and a_type == 'propose_program':
        if prop.get('requires_admin') and not _is_admin(approver_member):
            return {'status': 'error', 'message': 'Only a parent can approve this.'}
        return {**prop['result'], 'card': build_card(proposal_id, a_type, summary, 'waiting_choice')}
    if prop.get("status") != "proposed":
        return {"status": "error",
                "message": f"That action was already {prop.get('status')}.",
                "card": build_card(proposal_id, a_type, summary, prop.get("status"))}

    if a_type == 'choose_double_booking':
        from services import double_booking, findings
        if not approver_member or approver_member.get('role') not in ('parent', 'adult'):
            return {'status': 'error', 'message': 'Only a parent or adult can answer.'}
        key = (prop.get('payload') or {}).get('key')
        record = next((r for r in (storage.get_cached_schedule() or {}).get('double_bookings', [])
                       if r['key'] == key and r['state'] == 'open'), None)
        if not record:
            return {'status': 'error', 'message': double_booking.STALE_MESSAGE}
        if act == 'dismiss':
            double_booking.resolve_finding(key, 'dismiss', approver_member['id'])
        else:
            if not act.startswith('choose:'):
                return {'status': 'error', 'message': 'Choose an event.'}
            result = double_booking.choose(key, act[len('choose:'):], approver_member['id'])
            if result.get('status') != 'success':
                return result
        state = 'dismissed' if act == 'dismiss' else 'approved'
        storage.update_action_proposal(proposal_id, {'status': state})
        return {'status': 'success', 'message': 'Dismissed.' if act == 'dismiss' else result['message'],
                'schedule_dirty': act != 'dismiss',
                'card': build_card(proposal_id, a_type, summary, state)}

    if act == "dismiss":
        storage.update_action_proposal(proposal_id, {"status": "dismissed"})
        return {"status": "success", "message": f"Dismissed: {summary}",
                "card": build_card(proposal_id, a_type, summary, "dismissed")}

    # approve — the tap is where admin scope is enforced
    if prop.get("requires_admin") and not _is_admin(approver_member):
        return {"status": "error", "message": "Only a parent can approve this.",
                "card": build_card(proposal_id, a_type, summary, "proposed")}
    # WHO tapped travels with the payload. A card's payload is written by
    # whatever produced the proposal (the watcher sweep, most often) and
    # cannot know who would eventually approve it -- but the handlers behind
    # `ask_deal` and `skip_occurrence` both need a real person: asks created
    # with an empty `from_member` are addressed to the family from "Someone",
    # and the DM carrying the answer back goes to an empty member id, so the
    # parent who tapped never hears it. The approver is only ever added, never
    # allowed to overwrite a member the payload named on purpose.
    payload = dict(prop.get("payload") or {})
    if a_type == 'board_round': payload['proposal_id'] = proposal_id
    approver_id = (approver_member or {}).get("id")
    if approver_id and not payload.get("member_id"):
        payload["member_id"] = approver_id
    res = (run_row(proposal_id, approver_member, None)
           if a_type == 'propose_program' and prop.get('origin_kind') == 'mission'
           else _execute(a_type, payload, approver=approver_member))
    if res.get('status') == 'waiting_choice':
        return {**res, 'card': build_card(proposal_id, a_type, summary, 'waiting_choice')}
    if res.get("status") == "error":
        current_status = (storage.get_action_proposal(proposal_id) or {}).get('status', 'dismissed')
        return {"status": "error", "message": res.get("message") or "That action failed.",
                "card": build_card(proposal_id, a_type, summary, current_status)}
    result = {"status": "success", "message": res.get("message") or f"Done: {summary}",
              "created": res.get("created") or []}
    if "open" in res:
        result["open"] = res["open"]
    storage.update_action_proposal(proposal_id, {
        "status": "approved",
        "result": result,
        "approved_by_member_id": (approver_member or {}).get("id"),
    })
    return {**result,
            "card": build_card(proposal_id, a_type, summary, "approved"),
            "schedule_dirty": res.get("schedule_dirty", a_type in ADMIN_ACTIONS)}
