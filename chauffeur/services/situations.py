"""Situations — one shape for everything that needs a person.

Spec: docs/superpowers/specs/2026-10-09-situations-design.md. A situation is a
VIEW over a finding, insight, thread or mission row; nothing here owns a table.
Rows gain a few fields (rev, status_note, next_steps, note_ts, note_rev,
note_source, owner_member_id, owned_at) that this module alone writes.

Boundaries (same as the Mind's, enforced by tests on this file's source):
never import a DM accessor, never read gift records.
"""
from services import access
import hashlib
import contextvars
import functools
from contextlib import ExitStack
import datetime
import json
import logging
import threading
import time
from typing import List, Optional

from services import storage, deletion, action_effects

logger = logging.getLogger(__name__)

KINDS = ('finding', 'insight', 'thread', 'mission', 'project')
MISSION_HISTORY_CAP = 60      # the terminal rows /api/missions/admin ships; the lane matches it
VERBS = frozenset({'go_to', 'assign', 'ask', 'plan', 'prepare', 'do', 'done', 'skip',
                   'research', 'draft', 'advance', 'answer', 'close', 'snooze',
                   'dismiss', 'own', 'unread', 'release', 'submit', 'verify', 'subject',
                   'approve_plan', 'run_stage', 'message', 'discuss'})
WRITE_ROLES = ('parent', 'adult')
# Situation ownership ("I'll handle it myself") lives in its own fields: a
# thread row already uses owner_member_id for who CARRIES the thread.
OWNER = 'sit_owner_member_id'
OWNED_AT = 'sit_owned_at'


def _opt(verb: str, label: str, payload: dict = None, key: str = '', effect: str = None, detail: str = None) -> dict:
    """An option whose id is derived from what it does, so a stale id from an
    earlier view cannot be mistaken for a current one."""
    out = {'id': f"{verb}:{key}" if key else verb, 'label': label,
           'verb': verb, 'payload': dict(payload or {})}
    if effect is not None:
        out['effect'] = effect
    if detail is not None:
        out['detail'] = detail
    return out


# --- loading ---------------------------------------------------------------

def load(kind: str, sid: str) -> Optional[dict]:
    if kind == 'finding':
        return storage.get_finding(sid)
    if kind == 'insight':
        return storage.get_mind_insight(sid)
    if kind == 'thread':
        return storage.get_thread(sid)
    if kind == 'program':
        from services import programs
        return programs.load(storage.get_program(sid))
    if kind == 'mission':
        row = storage.get_mission(sid)
        if row:
            row = dict(row)
            row['steps'] = storage.get_mission_steps(sid)
        return row
    if kind == 'project':
        # A project is a focus a conversation can hold (front door §1); its
        # taps are its own routes, so it offers no situation options.
        return storage.get_project(sid)
    return None


def _update(kind: str, sid: str, fields: dict) -> bool:
    if kind == 'finding':
        return storage.update_finding(sid, fields)
    if kind == 'insight':
        return storage.update_mind_insight(sid, fields)
    if kind == 'thread':
        return storage.update_thread(sid, fields)
    if kind == 'mission':
        return storage.update_mission(sid, fields)
    return False


def _member_name(member_id) -> str:
    m = storage.get_member(member_id or '') if member_id else None
    return (m or {}).get('name') or ''


def _cached_event(event_id: str) -> Optional[dict]:
    sched = access.cached_schedule() or {}
    return next((e for e in sched.get('events') or []
                 if str(e.get('id')) == str(event_id)), None)


def _parse(iso):
    try:
        return datetime.datetime.fromisoformat(str(iso).replace('Z', '+00:00')).replace(tzinfo=None)
    except (TypeError, ValueError):
        return None


# --- deterministic options, per kind ---------------------------------------

def _tail(kind: str, row: dict) -> list:
    """The options every kind ends with: take it, and leave it."""
    out = []
    if not row.get(OWNER):
        out.append(_opt('own', "I'll handle it myself"))
    else:
        out.append(_opt('done', 'Handled'))
    if kind in ('finding', 'insight'):
        out.append(_opt('snooze', 'Not now', {'days': 7}, '7'))
        out.append(_opt('dismiss', 'Dismiss'))
    elif kind == 'thread':
        out.append(_opt('close', 'Drop it', {'state': 'dropped'}, 'dropped'))
    elif kind == 'mission':
        out.append(_opt('close', 'Drop the mission', {'state': 'dropped'}, 'dropped'))
    return out


def _event_words(title, start):
    """Local weekday, and a clock when the day's title alone is ambiguous."""
    from services.double_booking import local_time
    try:
        dt = local_time(start)
    except (ValueError, TypeError):
        return title or ''
    starts = set()
    for e in (access.cached_schedule() or {}).get('events', []):
        if e.get('title') != title:
            continue
        try:
            other = local_time(e.get('start'))
            if other.date() == dt.date():
                starts.add(other)
        except (ValueError, TypeError):
            pass
    when = dt.strftime('%A')
    if len(starts) > 1:
        when += ' ' + dt.strftime('%I:%M %p').lstrip('0')
    return when + ' ' + (title or '')


def _options_finding(row: dict) -> list:
    out = []
    if row.get('kind') == 'double_booked':
        record = next((r for r in (access.cached_schedule() or {}).get('double_bookings', [])
                       if r['key'] == row.get('subject_id') and r['state'] == 'open'), None)
        if record:
            for o in record['options']:
                out.append(_word_option('go_to', action_effects.describe('choose', {'thing': o['title']}),
                                {'key': record['key'], 'event_id': o['event_id']}, o['event_id']))
    if row.get('kind') == 'unassigned' and row.get('subject_id'):
        ev = _cached_event(row['subject_id'])
        if ev:
            from services import coverage_options as _cov
            try:
                rung = _cov.ladder(ev)
            except Exception as e:
                logger.warning(f"[situations] ladder failed for {row['subject_id']}: {e}")
                rung = {}
            title = ev.get('title') or 'the ride'
            start = _parse(ev.get('start'))
            from services.double_booking import local_time
            when = local_time(ev['start']).strftime('%A %I:%M %p').replace(' 0', ' ') if start else ''
            what = f"drive {title}{' ' + when if when else ''}"
            fp = f"{row['subject_id']}|{start.timestamp() if start else ''}"
            for a in rung.get('actions') or []:
                if a.get('action_type') == 'reassign_driver':
                    payload = {**a['payload'], 'event_id': row['subject_id'],
                               'driver_id': (rung.get('driver') or {}).get('id'), 'event_start': ev.get('start')}
                    out.append(_word_option('assign', action_effects.describe('assign', {'person': payload.get('driver_name'), 'thing': _event_words(title, ev.get('start'))}), payload, payload.get('driver_name', '')))
                elif a.get('action_type') == 'ask_outside_hand' and a['payload'].get('contact_id'):
                    out.append(_word_option('ask', action_effects.describe('ask_pick', {'person': a['payload'].get('contact_name'), 'request': what}), {
                        'to': {'name': a['payload'].get('contact_name', ''),
                               'contact_id': a['payload']['contact_id']},
                        'what': what,
                        'unlocks': {'action_type': 'assist_assignment',
                                    'payload': {'event_id': row['subject_id'],
                                                'contact_id': a['payload']['contact_id'],
                                                'event_title': title,
                                                'event_date': start.date().isoformat() if start else ''},
                                    'fingerprint': fp}}, a['payload']['contact_id']))
            # Asking somebody new is always possible, whatever the ladder said.
            out.append(_word_option('ask', action_effects.describe('ask_pick'), {
                'to': {}, 'what': what,
                'unlocks': {'action_type': 'assist_assignment',
                            'payload': {'event_id': row['subject_id'], 'event_title': title,
                                        'event_date': start.date().isoformat() if start else ''},
                            'fingerprint': fp}}, 'new'))
    elif row.get('proposal_id'):
        prop = storage.get_action_proposal(row['proposal_id'])
        if prop and prop.get('status') == 'proposed':
            out.append(_proposal_option(prop['id']))
    return out + _tail('finding', row)


def _word_option(verb, words, payload=None, key='', detail=None):
    return _opt(verb, words['label'], payload, key, effect=words['effect'], detail=detail)


def _proposal_option(pid, payload=None, key='', detail=None):
    from services import chat_actions
    prop = (storage.get_action_proposal(pid) if pid else None) or {}
    if prop.get('status') != 'proposed':
        return None
    words = chat_actions.describe_proposal(prop.get('action_type'), prop.get('payload'))
    if words['kind'] == 'run' or words['label'] == action_effects.describe(prop.get('action_type'))['label']:
        words['label'] = prop.get('summary') or 'Approve'
    summary = prop.get('summary') or ''
    if detail:
        detail = detail + (' · ' + summary if summary and summary != detail else '')
    elif summary != words['label']:
        detail = summary
    return _word_option('do', words, {**(payload or {}), 'proposal_id': pid}, key or pid, detail=detail)


def _current_move(row):
    from services import mind, coverage_options
    move = row.get('move') or {}
    event = _cached_event(move.get('event_id')) if move.get('event_id') else None
    if move.get('event_id') and (not event or str(event.get('start')) != move.get('event_start')):
        return None
    raw = {'type': move.get('type'), 'person': move.get('person_id') or move.get('driver_id'),
           'event': mind.ref('e', move['event_id']) if event else '',
           'request': move.get('request'), 'text': move.get('text')}
    if 'drive' in move:
        raw['drive'] = move['drive'] == '1'
    resolved = mind.resolve_move(raw, [event] if event else [], storage.get_all_members(), coverage_options.rota())
    if resolved and resolved.get('driver_id') and move.get('driver_id') and resolved['driver_id'] != move['driver_id']:
        return None
    return resolved


def _options_insight(row: dict) -> list:
    out = []
    steps = ((row.get('plan_json') or {}).get('steps') or [])
    if not steps:
        # A proposal dismissed elsewhere is no longer a way forward.
        option = _proposal_option((row.get('proposal_json') or {}).get('proposal_id'))
        if option:
            out.append(option)
        else:
            move = _current_move(row) or {}
            kind = move.get('type')
            start = _parse(move.get('event_start'))
            thing = _event_words(move.get('event_title'), move.get('event_start'))
            targets = {'person': move.get('person_name'), 'thing': thing,
                       'request': ('take ' + thing) if kind == 'assign' or move.get('drive') == '1' else (move.get('request') or ('take ' + thing))}
            token = hashlib.sha256(json.dumps(move, sort_keys=True).encode()).hexdigest()[:12]
            key = f"{move.get('driver_id') or move.get('person_id')}:{token}"
            exact = {k: move[k] for k in ('event_id', 'event_start', 'driver_id') if move.get(k)}
            if kind == 'assign':
                out.append(_word_option('assign', action_effects.describe('assign', targets), exact, key))
            if kind in ('assign', 'ask') and move.get('person_id'):
                from services import asks, mind
                unlocks = ({'action_type': 'reassign_driver', 'payload': exact,
                            'fingerprint': asks.fingerprint_for_event(move['event_id'])}
                           if move.get('event_id') and move.get('driver_id') and (kind == 'assign' or move.get('drive') == '1') else None)
                out.append(_word_option('ask', action_effects.describe('ask_pick', targets),
                            {'to': {'member_id': move['person_id'], 'name': move['person_name']},
                             'what': targets['request'], 'unlocks': unlocks}, key))
            elif kind == 'message':
                out.append(_word_option('message', action_effects.describe('message', targets),
                            {'person_id': move['person_id'], 'text': move['text']}, key))
            out.append(_word_option('plan', action_effects.describe('plan')))
        # When a person has to decide first, talking it over is the move.
        talk = _word_option('discuss', action_effects.describe('discuss'))
        out.insert(0 if not option and kind == 'discuss' else len(out), talk)
    for step in steps:
        if step.get('status') != 'open':
            continue
        bound = (step.get('proposal_json') or {}).get('proposal_id')
        if step.get('kind') == 'tool' and not bound:
            out.append(_word_option('prepare', action_effects.describe('prepare'),
                        {'step_id': step['id']}, step['id'], detail=step.get('text') or ''))
        elif step.get('kind') == 'tool':
            option = _proposal_option(bound, {'step_id': step['id']}, f"{step['id']}:{bound}", detail=step.get('text'))
            prop = storage.get_action_proposal(bound)
            if prop and prop.get('status') not in ('proposed', 'dismissed', 'failed'):
                out.append(_opt('done', step.get('text') or 'Done', {'step_id': step['id']}, step['id']))
            else:
                out.append(option or _word_option('prepare', action_effects.describe('prepare'),
                                                  {'step_id': step['id']}, step['id'], detail=step.get('text') or ''))
        else:
            out.append(_opt('done', step.get('text') or 'Done', {'step_id': step['id']}, step['id']))
    for step in steps:
        if step.get('status') == 'open':
            out.append(_opt('skip', f"Skip: {step.get('text') or ''}".strip(), {'step_id': step['id']}, step['id']))
    return out + _tail('insight', row)


def _reply_option(row: dict):
    """The highlighted move after a counterparty's reply (spec 2026-10-10
    §2), while that reply is the newest real thing on the thread. Deterministic:
    the reading, when there is one, else the mail's first line."""
    history = [h for h in (row.get('history') or []) if h.get('kind') != 'drafted']
    if history and history[-1].get('kind') == 'mission' and (history[-1].get('next_action') or '').strip():
        # A mission just finished here: its pre-filled next step leads (browse missions §4).
        h = history[-1]
        return _opt('advance', h['next_action'], {'next_action': h['next_action'], 'next_action_at': h.get('next_action_at')}, 'mission')
    if not history or history[-1].get('kind') != 'received':
        return None
    h = history[-1]
    who = row.get('counterparty_name') or 'them'
    reading = h.get('reading') or {}
    answer = reading.get('answer') if not reading.get('disputed') else None
    summary = (reading.get('summary') or '').strip()
    if answer == 'yes':
        label = f"Confirm with {who}: {summary}" if summary else f"Confirm with {who}"
        return _opt('advance', label, {'next_action': label}, 'confirm')
    if answer == 'no':
        return None
    if answer == 'question':
        return _opt('draft', f"Reply: {summary}" if summary else 'Reply to them', {'text': summary}, 'reply')
    # The received entry reads "Received from {addr}: {subject}\n\n{body}":
    # the mail's first line is the first non-empty line after the blank one.
    body = (h.get('text') or '')
    first = next((ln.strip() for ln in body.split('\n')[2:] if ln.strip()), '') if '\n\n' in body else ''
    hint = summary or first
    label = f"Read their reply: {hint}" if hint else 'Read their reply'
    return _opt('advance', label, {'next_action': label}, 'read')


def _thread_mission(row: dict):
    """The newest live mission opened from this thread, or None."""
    return access.thread_mission(row)


def _options_subject(row: dict) -> list:
    from services import subjects
    kind = row.get('subject_kind')
    record = subjects.load(kind, row.get('subject_id')) if kind else None
    if record:
        # Options are built with no viewer, so the label never names the record:
        # an owner the subject excludes still sees this button. The chip, filtered
        # per viewer (subject_view), is where the title shows.
        return [_opt('subject', 'Change what this is about', {}),
                _opt('subject', 'Unlink', {'clear': True}, 'clear')]
    return [_opt('subject', 'Link to something in Chauffeur', {})]


def _options_thread(row: dict) -> list:
    from services import threads as _th
    out, steer = [], []
    # The thread carries its mission's ask or steering option, with ids that
    # route to the mission in act().
    m = _thread_mission(row)
    if m:
        mrow = load('mission', m['id'])
        for o in _options_mission(mrow or {}):
            if o['verb'] in ('answer', 'release', 'submit', 'verify', 'approve_plan', 'run_stage'):
                sub = o['id'].split(':', 1)[1] if ':' in o['id'] else ''
                fwd = _opt(o['verb'], o['label'], o['payload'], f"mission:{m['id']}" + (f":{sub}" if sub else ''))
                # A steer is offered while the mission works, never owed: it
                # rides at the back; an ask (question, release, booking) leads.
                (steer if o['payload'].get('ask') == 'steer' else out).append(fwd)
    lead = _reply_option(row)
    if lead:
        out.append(lead)
    stalled = _th.is_stalled(row)
    if stalled == 'overdue' or not row.get('next_action'):
        out.append(_opt('advance', 'Set the next step', {}))
    out.append(_opt('draft', 'Draft a message', {}))
    if stalled != 'overdue' and row.get('next_action'):
        out.append(_opt('advance', 'Change the next step', {}))
    out.append(_opt('research', 'Look something up', {}))
    from services import asks as _asks
    for a in _asks.asks_for('thread', row.get('id'), row):
        if a.get('answered_by') == 'argyle' and a.get('state') in ('yes', 'no'):
            out.append(_opt('unread', 'Argyle got it wrong', {'ask_id': a['id']}, a['id']))
    out.extend(steer)
    out.extend(_options_subject(row))
    out.append(_opt('close', 'Done with it', {'state': 'done'}, 'done'))
    return out + _tail('thread', row)


def _options_mission(row: dict) -> list:
    from services import missions as _missions
    out = []
    steps = row.get('steps') or []
    from services import planned
    work = planned.running_work(row)
    if (work and (row.get('plan') or {}).get('state') == 'approved'
            and row.get('status') in ('running', 'browsing', 'waiting_user')):
        base = f"{work['id']}:{work['snapshot']}"
        payload = {'stage_id': work['id'], 'snapshot': work['snapshot']}
        for decision, label in [('skip', 'Skip'), ('stop', 'Stop')]:
            out.append(_opt('run_stage', label, {**payload, 'decision': decision}, f'{base}:{decision}'))
    # A verify a late report raised on an ended mission is still answerable (final review I1).
    if row.get('status') in _missions.ATTENTION or (row.get('id') and _missions.verify_open(row)):
        asked = next((s for s in reversed(steps) if s.get('kind') == 'ask'), None)
        rj = (asked or {}).get('result_json') or {}
        name = (asked or {}).get('name')
        aid = (asked or {}).get('id') or ''
        plan = row.get('plan') or {}
        if name == 'program_choice':
            choice_id = rj.get('choice_id')
            _, choice_row = planned.program_choice_for(row, choice_id)
            if choice_row and choice_row.get('state') == 'waiting_choice':
                for option, label in [('use', 'Use'), ('make_new', 'Make new'), ('not_now', 'Not now')]:
                    out.append(_opt('answer', label, {'ask': 'program_choice', 'choice_id': choice_id,
                                                    'option': option}, f'program_choice:{choice_id}:{option}'))
        elif name == 'plan' and plan.get('state') == 'proposed':
            rev = plan['rev']
            out.append(_opt('approve_plan', 'Looks good', {'rev': rev, 'decision': 'approve'}, f'{rev}:approve'))
            out.append(_opt('approve_plan', 'Stop', {'rev': rev, 'decision': 'stop'}, f'{rev}:stop'))
            for stage in plan.get('stages', []):
                if stage['state'] == 'pending':
                    out.append(_opt('approve_plan', f"Leave out: {stage['title']}",
                                    {'rev': rev, 'decision': 'drop', 'stage_id': stage['id']}, f"{rev}:drop:{stage['id']}"))
            out.append(_opt('answer', 'Tell it something', {'ask': 'steer'}, 'steer'))
        elif name == 'stage':
            from services import planned
            stage = next((s for s in plan.get('stages', []) if s['id'] == rj.get('stage_id')
                          and (s['state'] == 'proposed' or planned.can_resume_stage(s))), None)
            if stage:
                base = f"{stage['id']}:{stage['snapshot']}"
                payload = {'stage_id': stage['id'], 'snapshot': stage['snapshot']}
                first = ('resume', 'Carry on') if stage['state'] == 'partial' else (
                    'approve', 'Do this' if stage['kind'] == 'build' else 'Go do this part')
                for decision, label in [first,
                                        ('skip', 'Not this one'), ('stop', 'Stop')]:
                    out.append(_opt('run_stage', label, {**payload, 'decision': decision}, f'{base}:{decision}'))
                for r in stage.get('rows', []):
                    if stage['state'] == 'proposed' and r['state'] == 'proposed':
                        out.append(_opt('run_stage', f"Leave out: {r['summary']}",
                                        {**payload, 'decision': 'exclude', 'row_id': r['id']}, f"{base}:exclude:{r['id']}"))
            out.append(_opt('answer', 'Tell it something', {'ask': 'steer'}, 'steer'))
        elif name == 'stage_check':
            for stage in plan.get('stages', []):
                if stage['state'] != 'uncertain':
                    continue
                base = f"{stage['id']}:{stage['snapshot']}"
                payload = {'stage_id': stage['id'], 'snapshot': stage['snapshot']}
                for decision, label in [('resume', 'Carry on'), ('skip', 'Not this one'), ('stop', 'Stop')]:
                    out.append(_opt('run_stage', label, {**payload, 'decision': decision}, f'{base}:{decision}'))
            out.append(_opt('answer', 'Tell it what happened', {'ask': 'steer'}, 'steer'))
        elif name == 'release':
            # The contact card leaves the house only on this tap (browse missions
            # §1); the button names the exact values so the tap is never blind.
            out.append(_opt('release', rj.get('question') or f"Share with {rj.get('site')}", {'decision': 'approve'}, f'{aid}:approve'))
            out.append(_opt('release', 'Not these', {'decision': 'decline'}, f'{aid}:decline'))
            out.append(_opt('release', 'Stop the mission', {'decision': 'stop'}, f'{aid}:stop'))
        elif name == 'submit':
            # A booking happens only on this tap (spec 2026-10-11); the id is the approval.
            # The button reads the whole question (the site, the slot, the price,
            # the button the browser will press), as Share does: never a blind tap.
            # With the switch off no approve is offered; finishing it by hand stays.
            if (storage.get_settings() or {}).get('missions_submit_enabled', True):
                out.append(_opt('submit', rj.get('question') or ('Book it' if rj.get('verb') == 'book' else 'Submit it'),
                                {'decision': 'approve'}, f'{aid}:approve'))
            out.append(_opt('submit', "I'll finish it myself", {'decision': 'decline'}, f'{aid}:decline'))
            out.append(_opt('submit', 'Stop the mission', {'decision': 'stop'}, f'{aid}:stop'))
        elif name == 'verify':
            out.append(_opt('verify', 'It went through', {'outcome': 'confirmed'}, f'{aid}:confirmed'))
            out.append(_opt('verify', 'It did not go through', {'outcome': 'failed'}, f'{aid}:failed'))
            out.append(_opt('verify', "Still can't tell", {'outcome': 'unsure'}, f'{aid}:unsure'))
        else:
            q = rj.get('question') or 'Argyle has a question'
            # `ask` says what kind it is: the card shows a question to a viewer
            # who cannot act, never a hand-off's filled values.
            out.append(_opt('answer', q, {'ask': (asked or {}).get('name') or 'question'}))
    if row.get('status') in _missions.LIVE and row.get('status') not in _missions.ATTENTION:
        # Its own id: the thread forwards it as answer:mission:<id>:steer, which
        # triage and the lead rule tell apart from a question waiting on the person.
        out.append(_opt('answer', 'Tell it something', {'ask': 'steer'}, 'steer'))
    elif work and row.get('status') in _missions.ATTENTION and not any(o['verb'] == 'answer' and o.get('label') == 'Tell it something' for o in out):
        out.append(_opt('answer', 'Tell it something', {'ask': 'steer'}, 'steer'))
    for s in steps:
        if s.get('kind') != 'proposal':
            continue
        pid = (s.get('result_json') or {}).get('proposal_id')
        prop = storage.get_action_proposal(pid) if pid else None
        if prop and prop.get('status') == 'proposed' and not prop.get('stage_id'):
            out.append(_opt('do', prop.get('summary') or 'Approve', {'proposal_id': pid}, pid))
    if _is_done('mission', row):
        return out         # a finished mission keeps only the decisions it left behind
    tail = _tail('mission', row)
    if row.get('origin_kind') != 'thread':
        tail[-1:-1] = _options_subject(row)
    return out + tail


def options_for(kind: str, row: dict) -> list:
    builder = {'finding': _options_finding, 'insight': _options_insight,
               'thread': _options_thread, 'mission': _options_mission,
               'project': lambda row: []}[kind]
    if kind != 'mission' and _is_done(kind, row):
        return []          # a closed situation offers nothing; dismissed is dismissed
    opts = [o for o in builder(row) if o['verb'] in VERBS]
    if row.get(OWNER):
        # Somebody took it: finishing is the next step; the rest stays offered.
        opts.sort(key=lambda o: 0 if o['id'] == 'done' else 1)
    # Argyle's cached suggestions ride along on THREADS only (the verbs it may
    # suggest are thread moves), already verb-checked at refresh, and only
    # while the note describes the row as it stands.
    if kind == 'thread' and (row.get('note_rev') or 0) == (row.get('rev') or 0):
        for extra in (row.get('next_steps') or []):
            if extra.get('verb') in VERBS and extra.get('id') not in {o['id'] for o in opts}:
                opts.insert(0, extra)
        # The mission's ask leads whatever the cached note suggested: a
        # question or a release waiting on the person outranks a suggestion.
        asks = [o for o in opts if ':mission:' in (o.get('id') or '') and not (o.get('id') or '').endswith(':steer')]
        if asks:
            opts = asks + [o for o in opts if ':mission:' not in (o.get('id') or '')]
    return opts


# --- facts and fallback note ------------------------------------------------

def _fmt_day(ts) -> str:
    try:
        return datetime.datetime.fromtimestamp(float(ts)).strftime('%b %d')
    except (TypeError, ValueError):
        return ''


def _last_ts(row: dict) -> float:
    hist = row.get('history') or []
    return (hist[-1].get('ts') if hist else None) or row.get('created_at') or 0


def fallback_note(kind: str, row: dict) -> str:
    if kind == 'finding':
        return row.get('line') or ''
    if kind == 'insight':
        return row.get('detail') or row.get('line') or ''
    if kind == 'thread':
        who = row.get('counterparty_name') or 'them'
        nxt = row.get('next_action') or 'no next action set'
        when = f" ({row['next_action_at']})" if row.get('next_action_at') else ''
        if row.get('state') == 'waiting':
            return f"Waiting on {who} since {_fmt_day(_last_ts(row))}; next: {nxt}{when}"
        return f"Next: {nxt}{when}"
    if kind == 'mission':
        last = (row.get('steps') or [{}])[-1]
        return f"{row.get('status')}: {last.get('name') or 'no steps yet'}"
    return ''


def _since(kind: str, row: dict) -> float:
    if kind == 'thread':
        return _last_ts(row)
    if kind == 'mission':
        steps = row.get('steps') or []
        return (steps[-1].get('ts') if steps else None) or row.get('created_at') or 0
    if kind == 'insight':
        return row.get('created_ts') or 0
    return row.get('created_at') or 0


def _people(kind: str, row: dict) -> list:
    if kind == 'insight':
        return [r for r in (row.get('refs') or []) if not str(r).startswith('#')]
    if kind == 'thread':
        return [n for n in (row.get('counterparty_name'), _member_name(row.get('owner_member_id'))) if n]
    if kind == 'mission':
        return [n for n in (_member_name(row.get('created_by')),) if n]
    return []


def _state(kind: str, row: dict) -> str:
    return row.get('status') if kind == 'mission' else (row.get('state') or '')


def _is_done(kind: str, row: dict) -> bool:
    st = _state(kind, row)
    if kind == 'finding':
        return st in ('done', 'dismissed', 'expired')
    if kind == 'insight':
        return st == 'retired'
    if kind in ('thread', 'project'):
        return st in ('done', 'dropped')
    return st in ('done', 'blocked', 'dropped')


def needs_attention(kind: str, row: dict, opts: list) -> bool:
    """Independent of engine status: anything with a decision left is live."""
    if kind == 'mission':
        return any(o['verb'] in ('answer', 'do', 'release', 'submit', 'verify', 'approve_plan', 'run_stage')
                   and o.get('payload', {}).get('ask') != 'steer' for o in opts)
    if kind == 'thread':
        from services import threads as _th
        return bool(_th.is_stalled(row)) and not _is_done(kind, row)
    return not _is_done(kind, row) and not row.get(OWNER)


def _group(kind: str, row: dict, opts: list) -> str:
    if _is_done(kind, row) and not needs_attention(kind, row, opts):
        return 'done'
    if row.get(OWNER) or _state(kind, row) == 'in_hand':
        return 'in_hand'
    if needs_attention(kind, row, opts):
        return 'now'
    if kind == 'thread' and _state(kind, row) == 'waiting':
        return 'waiting'
    return 'moving'


def _can_see_base(kind: str, row: dict, viewer: Optional[dict]) -> bool:
    """The existing situation rule, without subject audience inheritance."""
    role = (viewer or {}).get('role')
    if kind == 'insight':
        if row.get('sensitivity') == 'sensitive':
            # Internal parent-only transcript reads keep their authority.
            # Display lists use mind.visible_insights; Argyle's room gate
            # separately refuses HOUSE and HOUSE_PARENT (Task 5 ruling).
            return role == 'parent'
        return True
    if kind == 'finding':
        return role in WRITE_ROLES
    if kind == 'thread':
        return role in WRITE_ROLES or bool(viewer and row.get('owner_member_id') == viewer.get('id'))
    if kind == 'project':
        from services import access
        return access.project_visible(row, viewer)
    return role in WRITE_ROLES


def _subject_of(kind: str, row: dict) -> tuple:
    if kind == 'mission':
        from services import missions
        return missions.subject_of(row)
    if kind == 'thread' and row.get('subject_kind'):
        return (row['subject_kind'], row.get('subject_id'), int(row.get('subject_rev') or 0))
    return (None, None, 0)


def _subject_visible(kind: str, record: dict, viewer: Optional[dict], visited=None) -> bool:
    from services import subjects
    if kind in ('project', 'proposed_project'):
        from services import access
        return access.project_visible(record, viewer)
    if kind in ('thread', 'mission'):
        # Ownership keeps only the top-level row, never a subject's contents.
        from services import access
        return access.record_view(kind, record, viewer) == access.FULL
    return subjects.visible(kind, record, viewer)


def can_see(kind: str, row: dict, viewer: Optional[dict]) -> bool:
    if kind == 'finding':
        from services import access
        return _can_see_base(kind, row, viewer) and access.finding_visible(row, viewer or access.HOUSE)
    if kind in ('thread', 'mission'):
        from services import access
        return access.record_view(kind, row, viewer) is not None
    return _can_see_base(kind, row, viewer)


def subject_view(kind: str, row: dict, viewer: Optional[dict]) -> Optional[dict]:
    k, sid, rev = _subject_of(kind, row)
    if not k:
        return None
    from services import subjects
    record = subjects.load(k, sid)
    if record is None or not _subject_visible(k, record, viewer):
        return None
    return {'kind': k, 'id': sid, 'title': subjects.title_of(k, record),
            'link': subjects.link(k, sid), 'rev': rev}


def channel_visible(kind: str, row: dict, focus_key: str) -> bool:
    """A channel may hear only subjects every human there may read."""
    from services import subjects
    members = subjects.channel_humans(focus_key)
    if kind == 'project' and members is not None:
        from services import projects
        return bool(row) and all(bool(m) and projects.can_see(row, m) for m in members)
    if members is None:
        return True
    from services import access
    return access.conversation_view(kind, row, None, focus_key) is not None


def _legacy_channel_visible(kind, row, humans):
    """Unrestricted pieces keep the channel's original subject-only rule."""
    from services import access, subjects
    if access.gone(kind, row) or not row:
        return False
    return all(
        bool(member)
        and all(_subject_visible(k, record, member) for k, record in subjects.subject_records(kind, row))
        for member in humans)


def thread_keeper_view(row):
    """The shared raw thread projection for a keeper (access rule §3)."""
    return {**row, 'status_note': '', 'note_source': 'fallback', 'next_steps': [],
            'next_action': '',
            'history': [{'kind': 'mission', 'ts': h.get('ts')} if h.get('kind') == 'mission' else h
                        for h in row.get('history') or []]}


def option_action(kind, row, verb, option_id):
    """Translate a card option into the verb checked by piece routes."""
    if kind == 'mission':
        if verb == 'answer' and (option_id or '').startswith('answer:program_choice:'):
            return 'program_choice'
        if verb == 'answer' and (option_id or '').endswith(':steer'):
            from services import missions
            return missions.answer_verb(row) if row else 'answer'
        if verb == 'close' and option_id == 'close:dropped':
            return 'drop'
    return verb


def insight_options_for_viewer(opts, viewer):
    hidden = {'message'}
    if viewer is not None and not access.is_house(viewer) and not _can_write(viewer):
        hidden.update(('ask', 'assign'))
    elif viewer and viewer.get('id') and _can_write(viewer):
        hidden.discard('message')
    return [o for o in opts if o['verb'] not in hidden
            and (not viewer or not viewer.get('id') or viewer['id'] not in
                 (o['payload'].get('person_id'), (o['payload'].get('to') or {}).get('member_id')))]


def view(kind: str, sid: str, viewer: Optional[dict] = None, *, mission: Optional[dict] = None,
         row: Optional[dict] = None) -> Optional[dict]:
    """Render for a viewer, or a trusted engine's explicit mission authority."""
    if kind not in KINDS:
        return None
    row = load(kind, sid) if row is None else row
    from services import access
    projection = None
    if mission is not None and kind in access.KINDS:
        projection = access.mission_view(mission, kind, row)
        if projection is None:
            return None
    elif not row or (viewer is not None and not can_see(kind, row, viewer)):
        return None
    if kind == 'mission' and 'steps' not in row:
        row = dict(row, steps=storage.get_mission_steps(sid))
    if kind == 'project':
        return _project_view(row, viewer)
    keeper = False
    access_row = row
    if kind == 'finding' and viewer is not None:
        row = access.finding_view(row, viewer)
        if row is None:
            return None
        keeper = row is not access_row
    if kind in ('mission', 'thread') and viewer is not None:
        keeper = (projection if mission is not None else access.record_view(kind, row, viewer)) == access.KEEPER
    if keeper and kind == 'mission':
        from services import planned
        # Build labels and the fallback only from metadata. In particular,
        # neither an interview question nor a stage title is a label here.
        row = {**planned.keeper_view(row, viewer), 'plan': None,
               OWNER: row.get(OWNER), OWNED_AT: row.get(OWNED_AT),
               'status_note': '', 'note_source': 'fallback'}
    elif keeper and kind == 'thread':
        # Cached planner notes, suggestions and the planned next step can
        # quote the hidden plan or the project the keeper cannot see.
        row = thread_keeper_view(row)
    opts = options_for(kind, row)
    if kind == 'insight':
        # Nobody is offered a message or a question to themselves.
        opts = insight_options_for_viewer(opts, viewer)
    if keeper and kind == 'mission':
        from services import missions
        # Redacting a proposed plan removes its option builder's state. Keep
        # its free-text steering path, using only the ask's type and status.
        if (row.get('status') in missions.LIVE and missions.answer_verb(access_row) == 'steer'
                and not any(o['id'] == 'answer:steer' for o in opts)):
            opts.insert(0, _opt('answer', 'Tell it something', {'ask': 'steer'}, 'steer'))
    if kind == 'thread' and viewer is not None:
        from services import access
        visible_opts = []
        for opt in opts:
            bits = opt['id'].split(':')
            if len(bits) >= 3 and bits[1] == 'mission':
                option_mission = load('mission', bits[2])
                option_view = (access.mission_view(mission, 'mission', option_mission) if mission is not None
                               else access.record_view('mission', option_mission, viewer))
                if option_view is None or (option_view == access.KEEPER and opt['payload'].get('ask') != 'steer'):
                    continue
            visible_opts.append(opt)
        opts = visible_opts
    if keeper:
        opts = [o for o in opts if o['verb'] not in ('approve_plan', 'run_stage')
                and (':mission:' not in o['id'] or o['payload'].get('ask') == 'steer')]
        if kind == 'mission':
            opts = [o for o in opts if access.record_actable(
                kind, access_row, viewer, option_action(kind, access_row, o['verb'], o['id']))]
    from services import asks as _asks
    note = row.get('status_note') or ''
    source = row.get('note_source') or 'fallback'
    if not note or source != 'argyle' or (row.get('note_rev') or 0) != (row.get('rev') or 0):
        note, source = fallback_note(kind, row), 'fallback'
    if keeper and kind == 'thread':
        note = row.get('state') or ''
    title = {'finding': row.get('line'), 'insight': row.get('line'),
             'thread': row.get('title'), 'mission': row.get('goal')}[kind] or ''
    out = {
        'kind': kind, 'id': sid, 'title': title,
        **({'suggestion': row.get('approach') or ''} if kind == 'insight' else {}),
        'subject': None if keeper else subject_view(kind, row, viewer),
        'state': _state(kind, row), 'since': _since(kind, row),
        'people': _people(kind, row),
        'due': row.get('due_at') if kind == 'finding' else (
            row.get('next_action_at') if kind == 'thread' else None),
        'status_note': note, 'note_source': source, 'note_ts': row.get('note_ts'),
        'next_step': opts[0] if opts else None, 'options': opts,
        'asks': [_asks.keeper_view(a) if keeper else a for a in _asks.asks_for(kind, sid, row)],
        'needs_attention': needs_attention(kind, row, opts),
        'group': _group(kind, row, opts),
        'owner_member_id': row.get(OWNER),
        'sensitivity': row.get('sensitivity') if kind == 'insight' else None,
        'severity': row.get('severity') if kind == 'finding' else None,
        'confidence': row.get('confidence') if kind == 'insight' else None,
        'rev': row.get('rev') or 0,
    }
    if (kind == 'insight'
            and viewer is not None
            and not access.is_house(viewer)
            and viewer.get('role') in ('parent', 'adult')
            and isinstance(row.get('card'), dict)
            and row['card'].get('kind') == 'built_card'):
        out['card'] = row['card']
    if (kind == 'mission' and not keeper and row.get('status') == 'waiting_user'
            and viewer is not None and viewer.get('id') and not access.is_house(viewer)):
        from services import missions, planned
        if planned.may_approve(access_row, viewer):
            card = missions.ask_card(access_row, row=access_row)
            if card:
                card['goal'] = access_row.get('goal')
                card['options'] = [o for o in opts
                    if o['verb'] in ('answer', 'release', 'submit', 'verify', 'approve_plan', 'run_stage')
                    and access.record_actable('mission', access_row, viewer,
                                             option_action('mission', access_row, o['verb'], o['id']))]
                if card['options']:
                    out['mission_ask'] = card
    return out


def _project_view(row: dict, viewer: Optional[dict]) -> dict:
    """A project as a conversation's focus (front door §1): its words, its next
    step, no situation options (its taps are its own routes)."""
    from services import projects
    v = projects.view(row, viewer) if viewer is not None else {}
    nxt = (v.get('next_step') or {}).get('title')
    done, total = v.get('steps_done', 0), v.get('steps_total', 0)
    note = (f"Next: {nxt}" if nxt else 'No next step yet') + (f" ({done} of {total} done)" if total else '')
    state = row.get('state') or ''
    return {'kind': 'project', 'id': row['id'], 'title': row.get('title') or '', 'subject': None,
            'state': state, 'since': row.get('updated_at') or row.get('created_at') or 0,
            'people': [p for p in [_member_name(row.get('owner_member_id'))] if p], 'due': row.get('target_date'),
            'status_note': note, 'note_source': 'fallback', 'note_ts': None,
            'next_step': None, 'options': [], 'asks': [], 'needs_attention': False,
            'group': 'done' if state in ('done', 'dropped') else 'waiting', 'owner_member_id': None,
            'sensitivity': None, 'severity': None, 'confidence': None, 'rev': row.get('rev') or 0}


# --- listing and ranking ---------------------------------------------------

_SEV = {'decide': 0, 'approve': 1, 'fyi': 3}


def rank(rows: list) -> list:
    """decide findings by due, then approve, then insights by confidence,
    then fyi — the order somebody would work down it."""
    def key(s):
        if s['kind'] == 'finding':
            return (_SEV.get(s.get('severity'), 3), s.get('due') or float('inf'), s['since'])
        if s['kind'] == 'insight':
            return (2, -(s.get('confidence') or 0), s['since'])
        return (2.5, 0, s['since'])
    return sorted(rows, key=key)


def _rows_of(kind: str, include_done: bool, viewer=None) -> list:
    if kind == 'finding':
        from services import findings as _f
        now_ts = time.time()
        from services import access
        return [('finding', r['id']) for r in _f.open_findings(include_in_hand=True, viewer=viewer or access.HOUSE)
                if (r.get('snoozed_until') or 0) <= now_ts]
    if kind == 'insight':
        from services import mind as _m
        from services import access
        return [('insight', r['id']) for r in _m.visible_insights(viewer or access.HOUSE)]
    if kind == 'thread':
        from services import access
        return [('thread', t['id']) for t in storage.get_threads(include_closed=include_done)
                if access.record_visible('thread', t, viewer or access.HOUSE)]
    if kind == 'mission':
        # Live rows always; terminal rows capped to the same 60 newest that
        # /api/missions/admin ships (get_missions is newest-first), so every
        # card on /missions has its details row and a 15-second poll never
        # views the whole retention window.
        # A done/blocked row still gets viewed without include_done: one with
        # a decision left behind is live (group 'now'), and the caller drops
        # the rest by group. Only 'dropped' is skipped outright.
        out, terminal = [], 0
        for m in storage.get_missions():
            from services import access
            if not access.record_visible('mission', m, viewer or access.HOUSE):
                continue
            st = m.get('status')
            if st in ('done', 'blocked', 'dropped'):
                if (st == 'dropped' and not include_done) or terminal >= MISSION_HISTORY_CAP:
                    continue
                terminal += 1
            out.append(('mission', m['id']))
        return out
    return []


@access.batch()
def list_situations(viewer: Optional[dict], kinds=None, include_done: bool = False,
                    owner: str = None, spoken: bool = False) -> list:
    """`owner` narrows THREADS to one member's own (the PWA House tab's
    view); the other kinds have no owner and are unaffected. `spoken` is a
    room, not a hand: a sensitive insight is never read aloud, whatever the
    viewer's role (spec 2026-10-10 §1)."""
    out = []
    for kind in (kinds or KINDS):
        for k, sid in _rows_of(kind, include_done, viewer):
            row = load(k, sid)
            if not row or not can_see(k, row, viewer):
                continue
            if owner and k == 'thread' and row.get('owner_member_id') != owner:
                continue
            if spoken and k == 'insight' and row.get('sensitivity') == 'sensitive':
                continue
            s = view(k, sid, viewer, row=row)
            if s and (include_done or s['group'] != 'done'):
                out.append(s)
    return rank(out)


# --- acting ------------------------------------------------------------------

def bump_rev(kind: str, sid: str) -> int:
    """Every mutation of the row, or of one of its asks, moves the revision.
    Writing the cached note never does (see refresh)."""
    with storage.db_lock:
        row = load(kind, sid) or {}
        rev = int(row.get('rev') or 0) + 1
        _update(kind, sid, {'rev': rev})
    return rev


def _refused(msg: str) -> dict:
    return {'status': 'refused', 'message': msg}


def _can_write(actor) -> bool:
    return bool(actor) and actor.get('role') in WRITE_ROLES


def parent_of_record() -> Optional[dict]:
    """Who a surface with no person acts as: the household's first parent.
    main._approver_of_record and the router's voice path both nominate this
    one member, so an ask from a satellite is asked by somebody real."""
    return next((m for m in storage.get_all_members()
                 if m.get('role') == 'parent' and not m.get('system')), None)


def own(kind: str, sid: str, actor: dict) -> dict:
    fields = {OWNER: actor['id'], OWNED_AT: time.time()}
    if kind == 'finding':
        fields['state'] = 'in_hand'
    if not _update(kind, sid, fields):
        return {'status': 'error', 'message': 'That is no longer here.'}
    bump_rev(kind, sid)
    return {'status': 'success', 'message': f"{actor.get('name') or 'You'} took it."}


def done(kind: str, sid: str, actor: dict) -> dict:
    if kind == 'finding':
        from services import findings as _f
        res = _f.resolve(sid, 'tap', member_id=actor.get('id'))
    elif kind == 'insight':
        res = {'status': 'success'} if storage.update_mind_insight(sid, {
            'state': 'retired', 'outcome': 'acted', 'resolved_ts': time.time()}) else \
            {'status': 'error', 'message': 'No such insight'}
    elif kind == 'thread':
        from services import threads as _th
        res = {'status': 'success'} if _th.close(sid, 'done', who=actor.get('id')) else \
            {'status': 'error', 'message': 'No such thread'}
    else:
        res = {'status': 'success'} if storage.update_mission(sid, {
            'status': 'done', 'finished_at': time.time()}) else {'status': 'error', 'message': 'No such mission'}
        if res.get('status') == 'success':
            from services import missions
            missions._announce_pending_board(sid)
    if res.get('status') == 'success':
        bump_rev(kind, sid)
        request_refresh(kind, sid)
    return res


def act(kind: str, sid: str, verb: str, option_id: str = None, payload: dict = None,
        actor: dict = None, viewer: dict = None) -> dict:
    """The single implementation behind every card button and every agent
    tool. The option is re-derived from the row RIGHT NOW; an id from an
    earlier view that no longer exists is refused, nothing runs."""
    if kind not in KINDS or verb not in VERBS:
        return _refused("That is not something I can do here.")
    if kind == 'mission' and verb == 'answer' and (option_id or '').startswith('answer:program_choice:'):
        from services import planned
        bits = option_id.split(':')
        if len(bits) != 4 or (payload or {}).get('option') != bits[3]:
            return _refused('That option moved; look again.')
        res = planned.answer_program_choice(sid, bits[2], bits[3], actor)
        if res.get('status') == 'success' and not res.get('already'):
            bump_rev(kind, sid)
            request_refresh(kind, sid)
        return res
    if not _can_write(actor):
        return _refused("Only a parent or adult can do that.")
    row = load(kind, sid)
    if not row:
        return {'status': 'error', 'message': 'That is no longer here.'}
    if not can_see(kind, row, actor):
        return _refused("That one is not yours to handle.")
    opts = options_for(kind, row)
    if _is_done(kind, row) and not needs_attention(kind, row, opts):
        if kind == 'finding' and row.get('kind') == 'double_booked':
            from services.double_booking import STALE_MESSAGE
            return _refused(STALE_MESSAGE)
        return _refused("That one is already settled.")
    opt = next((o for o in opts if o['id'] == (option_id or verb) and o['verb'] == verb), None)
    if not opt:
        return _refused("That option is no longer on the table; the situation moved. Take another look.")
    if kind == 'thread' and opt['id'].startswith(f"{verb}:mission:"):
        # The thread's option is its mission's: act on the mission (its own
        # options re-derived, every gate kept), then the thread moved too.
        bits = opt['id'].split(':')
        mid, sub = bits[2], ':'.join(bits[3:])
        res = act('mission', mid, verb, option_id=f"{verb}:{sub}" if sub else verb, payload=payload, actor=actor, viewer=viewer)
        if res.get('status') in ('success', 'proposed', 'planned'):
            bump_rev(kind, sid)
            request_refresh(kind, sid)
        return res
    p = dict(opt['payload'])
    free = payload or {}
    p['_option_id'] = opt['id']
    if verb in ('answer', 'advance', 'draft', 'research', 'verify'):
        # A blank free value never overwrites an option's pre-filled one (a
        # reading-built "Confirm with …" arrives with its next_action set).
        p.update({k: v for k, v in free.items()
                  if k in ('text', 'next_action', 'next_action_at', 'note') and v not in (None, '')})
    if verb == 'message':
        p['text'] = str(free.get('text') or '').strip()[:1000]
    if verb == 'snooze' and isinstance(free.get('days'), int):
        p['days'] = max(1, min(60, free['days']))
    if verb == 'subject':
        p.update({k: v for k, v in free.items() if k in ('query', 'kind', 'id', 'clear')})
        p.update(opt['payload'])

    res = _run(kind, sid, verb, p, actor, row, viewer=viewer)
    if kind == 'mission' and verb in ('answer', 'release', 'submit', 'verify') \
            and res.get('status') == 'success' and not res.get('moved') and not res.get('already'):
        from services import missions
        bits = opt['id'].split(':')
        if verb == 'answer':
            asked = next((s for s in reversed(row.get('steps') or []) if s.get('kind') == 'ask'), None)
            ask_id = (asked or {}).get('id')
        else:
            ask_id = bits[1] if len(bits) >= 3 else None
        missions.settle_ask_cards(sid, ask_id, 'Answered' if verb == 'answer' else opt['label'])
    if verb not in ('subject', 'discuss') and res.get('status') in ('success', 'proposed', 'planned'):
        bump_rev(kind, sid)
        request_refresh(kind, sid)
    return res


def _run(kind, sid, verb, p, actor, row, viewer=None) -> dict:
    if kind == 'mission' and verb in ('approve_plan', 'run_stage'):
        from services import planned
        if verb == 'approve_plan':
            if p['decision'] == 'approve':
                return planned.approve_plan(sid, p['rev'], actor)
            if p['decision'] == 'drop':
                return planned.drop_stage(sid, p['rev'], p['stage_id'], actor)
            with storage.db_lock:
                if (storage.get_mission(sid).get('plan') or {}).get('rev') != p['rev']:
                    return _refused('The plan moved; look again.')
                return planned.stop_plan(sid, actor)
        if p['decision'] == 'approve':
            return planned.run_stage(sid, p['stage_id'], p['snapshot'], actor)
        if p['decision'] == 'resume':
            return planned.resume_stage(sid, p['stage_id'], p['snapshot'], actor)
        if p['decision'] == 'skip':
            with storage.db_lock:
                _, _, stage, error = planned._stage_for_change(sid, p['stage_id'], p['snapshot'], actor)
                if error:
                    return error
                if stage['state'] == 'running':
                    return planned.cancel_stage(sid, p['stage_id'], actor, 'skip')
                return planned.skip_stage(sid, p['stage_id'], p['snapshot'], actor)
        if p['decision'] == 'exclude':
            return planned.exclude_row(sid, p['stage_id'], p['snapshot'], p['row_id'], actor)
        with storage.db_lock:
            _, _, _, error = planned._stage_for_change(sid, p['stage_id'], p['snapshot'], actor)
            return error or planned.stop_plan(sid, actor)
    if verb == 'subject':
        from services import subjects
        if p.get('clear'):
            return subjects.retarget(kind, sid, None, None, actor)
        if p.get('kind') and p.get('id'):
            return subjects.retarget(kind, sid, p['kind'], p['id'], actor)
        query = (p.get('query') or '').strip()
        if not query:
            return {'status': 'error', 'message': 'Say what it is about.'}
        winner, candidates = subjects.resolve(query, actor)
        if winner:
            return subjects.retarget(kind, sid, winner['kind'], winner['id'], actor)
        return {'status': 'choose', 'message': 'Which one?' if candidates else 'Nothing by that name.',
                'candidates': candidates}
    if verb == 'own':
        return own(kind, sid, actor)
    if verb == 'done' and not p.get('step_id'):
        return done(kind, sid, actor)
    if verb == 'dismiss':
        if kind == 'finding':
            from services import findings as _f
            return _f.resolve(sid, 'dismiss', member_id=actor.get('id'))
        ok = storage.update_mind_insight(sid, {'state': 'retired', 'outcome': 'dismissed',
                                               'resolved_ts': time.time()})
        return {'status': 'success' if ok else 'error', 'message': 'Left it.'}
    if verb == 'snooze':
        days = int(p.get('days') or 7)
        if kind == 'insight':
            storage.update_mind_insight(sid, {'snoozed_until': time.time() + days * 86400})
        else:
            storage.update_finding(sid, {'snoozed_until': time.time() + days * 86400})
        return {'status': 'success', 'message': f"Parked for {days} days.", 'days': days}
    if verb == 'go_to':
        from services import double_booking, findings
        res = double_booking.choose(p['key'], p['event_id'], actor.get('id'))
        if res.get('status') == 'success':
            res['schedule_dirty'] = True
        return res
    if verb == 'message':
        # Claim the row first, so two taps send once and no lock is held
        # while the message goes out. A message that did not go gives it back.
        from services import asks
        before = {}

        def claim(fresh):
            if fresh.get('state') not in ('active', 'in_hand'):
                return None
            before.update({k: fresh.get(k) for k in ('state', 'outcome', 'resolved_ts')})
            return {'state': 'retired', 'outcome': 'acted', 'resolved_ts': time.time()}
        if not storage.mutate_mind_insight(sid, claim):
            return _refused('That one is already settled.')
        sent = False
        try:
            res = asks.tell(p.get('person_id'), p.get('text'), actor)
            sent = res.get('status') == 'success'
            return res
        finally:
            if not sent:
                storage.update_mind_insight(sid, before)
    if verb == 'assign':
        from services.agent_tools_v2 import assign_driver_to_event_fuzzy, assign_driver_to_event
        res = (assign_driver_to_event(p['event_id'], p.get('driver_id'), event_start=p.get('event_start'), acting_member=actor)
               if p.get('event_id') else assign_driver_to_event_fuzzy(p.get('event_name'), p.get('driver_name'), p.get('target_date')))
        if res.get('status') == 'success' and kind == 'insight':
            storage.update_mind_insight(sid, {'state': 'retired', 'outcome': 'acted', 'resolved_ts': time.time()})
        if res.get('status') == 'success':
            res['schedule_dirty'] = True
        return res
    if verb == 'do':
        from services import chat_actions as _ca, mind as _mind
        res = _ca.act_on_proposal(p['proposal_id'], 'approve', actor)
        if res.get('status') == 'success' and kind == 'insight' and p.get('step_id'):
            closed = _mind.close_step(sid, p['step_id'], 'done')
            res['plan'] = closed.get('plan')
        if res.get('status') == 'success' and kind == 'insight' and not p.get('step_id'):
            storage.update_mind_insight(sid, {'state': 'retired', 'outcome': 'acted', 'resolved_ts': time.time()})
        return res
    if verb == 'plan':
        from services import mind as _mind
        return _mind.make_plan(sid, actor)
    if verb == 'prepare':
        from services import mind as _mind
        return _mind.bind_step(sid, p['step_id'], actor)
    if verb in ('done', 'skip'):
        from services import mind as _mind
        return _mind.close_step(sid, p['step_id'], 'done' if verb == 'done' else 'skipped')
    if verb == 'advance':
        from services import threads as _th
        if not (p.get('next_action') or '').strip():
            return {'status': 'error', 'message': 'Say what the next step is.'}
        ok = _th.advance(sid, p['next_action'], next_action_at=p.get('next_action_at'),
                         note=p.get('note'), who=actor.get('id'))
        return {'status': 'success' if ok else 'error', 'message': 'Next step set.'}
    if verb == 'draft':
        from services import threads as _th
        res = _th.draft_message(sid, intent=p.get('text') or '', viewer=viewer or actor)
        return {**res, 'status': res.get('status') or 'success'}
    if verb == 'research':
        from services import threads as _th
        if not (p.get('text') or '').strip():
            return {'status': 'error', 'message': 'Say what to look up.'}
        return _th.research(sid, p['text'])
    if verb == 'answer':
        text = (p.get('text') or '').strip()
        if not text:
            return {'status': 'error', 'message': 'Say something to send.'}
        from services import missions as _m
        return _m.answer(sid, text, actor)
    if verb == 'close':
        state = p.get('state') or 'done'
        if kind == 'thread':
            from services import threads as _th
            ok = _th.close(sid, state, who=actor.get('id'))
        else:
            from services import missions as _m
            ok = _m._close(sid, 'dropped' if state == 'dropped' else 'done')
        return {'status': 'success' if ok else 'error', 'message': 'Closed.'}
    if verb in ('release', 'submit', 'verify'):
        from services import missions as _m
        # The ask id is the option's, never the payload's: `<verb>:<ask_id>:<decision>`.
        bits = (p.get('_option_id') or '').split(':')
        ask_id = bits[1] if len(bits) >= 3 else None
        if verb == 'release':
            return _m.release(sid, p.get('decision'), actor, ask_id=ask_id)
        if verb == 'submit':
            return _m.submit(sid, p.get('decision'), actor, ask_id=ask_id)
        return _m.verify(sid, ask_id, p.get('outcome'), actor, detail=p.get('text') or '')
    if verb == 'unread':
        from services import asks as _asks
        return _asks.unread(p.get('ask_id'), actor)
    if verb == 'ask':
        # The ask flow has its own endpoint/tool (asks.create); the option only
        # carries what the ask would be. Reaching here means a client posted
        # an ask verb to /act. Point it at the right door.
        return {'status': 'error', 'message': 'Start the ask with POST /api/asks.'}
    return _refused("That is not something I can do here.")


# --- refresh: Argyle's note, on state change only ----------------------------

REFRESH_DELAY_S = 2.0
NOTE_TIMEOUT_S = 20
CAP_NOTES_DEFAULT = 60

NOTE_SYSTEM = (
    "You are Argyle, a family home's assistant. You are shown ONE thing that "
    "needs a person: its facts, recent history and open asks. Write "
    "status_note: one or two plain sentences on where it stands (no advice, "
    "no praise). Then options: up to 3 concrete next moves, each with a verb "
    "from this closed list and ONLY this list: advance (payload next_action, "
    "next_action_at YYYY-MM-DD), draft (payload text: what the message should "
    "say), research (payload text: the question), close (payload state "
    "done|dropped). A move names a person or a thing. Return STRICT JSON: "
    '{"status_note": "...", "options": [{"label": "...", "verb": "...", '
    '"payload": {}}]}. Never invent facts.'
)

_pending: dict = {}
_pending_lock = threading.Lock()


def _pool_call(tier, api_key, system, prompt, **kw):
    """Indirection so tests stub one attribute (mind.py precedent)."""
    from services import model_pools
    return model_pools.call_pool_json(tier, api_key, system, prompt, **kw)


def _bump_call(kind: str, cap: int) -> bool:
    day = datetime.date.today().isoformat()
    key = f'situation_calls:{day}'
    # Locked: the ingest poll and a request thread both bump this.
    with storage.db_lock:
        counts = dict(storage.get_app_state(key) or {})
        if int(counts.get(kind, 0)) >= cap:
            return False
        counts[kind] = int(counts.get(kind, 0)) + 1
        storage.set_app_state(key, counts)
    return True


def _count_held(kind: str):
    day = datetime.date.today().isoformat()
    key = f'situation_held:{day}'
    counts = dict(storage.get_app_state(key) or {})
    counts[kind] = int(counts.get(kind, 0)) + 1
    storage.set_app_state(key, counts)


def held_notes_today() -> int:
    day = datetime.date.today().isoformat()
    return int((storage.get_app_state(f'situation_held:{day}') or {}).get('note', 0))


def _facts(kind: str, row: dict) -> str:
    lines = [f"kind: {kind}", f"state: {_state(kind, row)}",
             f"since: {_fmt_day(_since(kind, row))}", f"people: {', '.join(_people(kind, row)) or '-'}"]
    if kind == 'thread':
        lines.append(f"title: {row.get('title')}; goal: {row.get('goal') or '-'}; "
                     f"counterparty: {row.get('counterparty_name') or '-'}; "
                     f"next: {row.get('next_action') or '-'} ({row.get('next_action_at') or 'no date'})")
        for h in (row.get('history') or [])[-10:]:
            lines.append(f"- [{h.get('kind')}] {_fmt_day(h.get('ts'))} {h.get('who') or ''}: {(h.get('text') or '')[:200]}")
    elif kind == 'mission':
        lines.append(f"goal: {row.get('goal')}; summary: {row.get('summary') or '-'}; error: {row.get('error') or '-'}")
        for s in (row.get('steps') or [])[-10:]:
            lines.append(f"- [{s.get('kind')}] {s.get('name')}: {json.dumps(s.get('result_json') or {})[:200]}")
    elif kind == 'finding':
        lines.append(f"line: {row.get('line')}; severity: {row.get('severity')}; due: {_fmt_day(row.get('due_at'))}")
    else:
        lines.append(f"line: {row.get('line')}; detail: {row.get('detail') or '-'}; approach: {row.get('approach') or '-'}")
        for s in ((row.get('plan_json') or {}).get('steps') or []):
            lines.append(f"- step [{s.get('status')}] {s.get('text')}")
    from services import asks as _asks
    for a in _asks.asks_for(kind, row['id'], row):
        lines.append(f"- ask {a.get('to_name')} by {a.get('channel')}: {a.get('what')} -> {a.get('state')}"
                     f"{(' / ' + a['outcome']) if a.get('outcome') else ''}")
    return '\n'.join(lines)


def _write_fallback(kind, sid, row):
    _update(kind, sid, {'status_note': fallback_note(kind, row), 'next_steps': [],
                        'note_ts': time.time(), 'note_rev': int(row.get('rev') or 0),
                        'note_source': 'fallback'})


def _worker_subject(kind, sid):
    """A finding's work follows its native subject, including program holds."""
    if kind != 'finding':
        return None
    finding = storage.get_finding(sid) or {}
    skind, source_id = finding.get('subject_type'), finding.get('subject_id')
    if skind == 'commitment' and source_id:
        commitment = storage.get_protected_commitment(str(source_id).split(':', 1)[0]) or {}
        source = commitment.get('source') or {}
        skind, source_id = source.get('kind'), source.get('id')
    return (skind, source_id) if skind in deletion.KINDS and source_id else None


def _source_work(fn):
    @functools.wraps(fn)
    def run(kind, sid, *args, **kwargs):
        with ExitStack() as work:
            work.enter_context(deletion.acting_for(kind, sid))
            subject = _worker_subject(kind, sid)
            if subject:
                work.enter_context(deletion.acting_for(*subject))
            result = fn(kind, sid, *args, **kwargs)
            deletion.check()
            return result
    return run


@_source_work
def refresh(kind: str, sid: str) -> dict:
    """One call, synchronous. Captures rev first; a result for an older rev is
    thrown away. Writing the note never bumps rev."""
    row = load(kind, sid)
    if not row:
        return {'status': 'not_found'}
    settings = storage.get_settings() or {}
    api_key = settings.get('llm_gemini_api_key', '')
    if not api_key:
        _write_fallback(kind, sid, row)
        return {'status': 'no_key'}
    cap = int(settings.get('situation_cap_notes', CAP_NOTES_DEFAULT))
    if not _bump_call('note', cap):
        _count_held('note')
        _write_fallback(kind, sid, row)
        return {'status': 'capped'}
    rev_at_start = int(row.get('rev') or 0)
    try:
        res = _pool_call('interactive', api_key, NOTE_SYSTEM, _facts(kind, row),
                         timeout_s=NOTE_TIMEOUT_S, background=True, workflow='situations.note')
    except deletion.Cancelled:
        raise
    except Exception as e:
        logger.warning(f"[situations] note call failed for {kind}/{sid}: {e}")
        res = None
    if not isinstance(res, dict) or not (res.get('status_note') or '').strip():
        _write_fallback(kind, sid, row)
        return {'status': 'fallback'}
    fresh = load(kind, sid) or {}
    if int(fresh.get('rev') or 0) != rev_at_start:
        request_refresh(kind, sid)
        return {'status': 'superseded'}
    options = []
    for i, o in enumerate(res.get('options') or [] if kind == 'thread' else []):
        verb = (o or {}).get('verb')
        if verb not in ('advance', 'draft', 'research', 'close'):
            continue
        payload = dict((o.get('payload') or {}))
        if verb == 'close' and payload.get('state') not in ('done', 'dropped'):
            continue
        options.append({'id': f"{verb}:argyle:{i}", 'label': (o.get('label') or verb)[:120],
                        'verb': verb, 'payload': payload})
    _update(kind, sid, {'status_note': res['status_note'].strip()[:400], 'next_steps': options,
                        'note_ts': time.time(), 'note_rev': rev_at_start, 'note_source': 'argyle'})
    return {'status': 'noted'}


def request_refresh(kind: str, sid: str) -> None:
    """Coalesced: repeat requests inside REFRESH_DELAY_S for the same row
    collapse to one call, run on a timer thread so the mutator never waits."""
    key = (kind, sid)
    if REFRESH_DELAY_S <= 0:
        # Tests: no timer thread, no race with flush_refreshes.
        _run_pending(key)
        return
    subject = _worker_subject(kind, sid)
    with _pending_lock:
        old = _pending.pop(key, None)
        if old:
            old.cancel()
            _release_refresh(old._deletion_reservation)
        reservation = deletion.acting_for(kind, sid)
        reservation._refresh_sources = []
        if subject:
            reservation._refresh_sources.append(deletion.acting_for(*subject))
        context = contextvars.copy_context()
        t = threading.Timer(REFRESH_DELAY_S, context.run, args=(_run_pending, key, reservation))
        t._deletion_reservation = reservation
        t.daemon = True
        _pending[key] = t
        try:
            t.start()
        except BaseException:
            _pending.pop(key, None)
            _release_refresh(reservation)
            raise


def _release_refresh(reservation):
    reservation.release()
    for source in getattr(reservation, '_refresh_sources', []):
        source.release()


def _run_pending(key, reservation=None):
    with _pending_lock:
        if reservation is not None:
            if reservation.closed or getattr(reservation, '_refresh_started', False):
                return
            reservation._refresh_started = True
        pending = _pending.get(key)
        if pending is not None and (reservation is None or pending._deletion_reservation is reservation):
            _pending.pop(key, None)
    try:
        with ExitStack() as work:
            reservation = reservation or deletion.acting_for(*key)
            # Register all sources before scheduling, then carry them together
            # in the timer's copied context for its whole result lifetime.
            for source in [reservation] + getattr(reservation, '_refresh_sources', []):
                work.enter_context(source)
            refresh(*key)
    except deletion.Cancelled:
        # A timer has no request to return a 404 to; discard its result.
        return
    except Exception as e:
        logger.warning(f"[situations] refresh failed for {key}: {e}")
    finally:
        if reservation:
            _release_refresh(reservation)


def flush_refreshes() -> int:
    """Tests only: run everything pending now, on this thread."""
    with _pending_lock:
        pending = list(_pending.items())
        for _, t in pending:
            t.cancel()
        _pending.clear()
    for key, t in pending:
        _run_pending(key, t._deletion_reservation)
    return len(pending)


def touched(kind: str, sid: str) -> None:
    """A mutator says the row moved: bump rev, ask for a note."""
    bump_rev(kind, sid)
    request_refresh(kind, sid)
