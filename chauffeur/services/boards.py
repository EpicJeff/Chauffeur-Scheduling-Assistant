"""Provenance-checked presentation boards, shared answers and search rounds."""
import copy
import io
import json
import math
import os
import re
import shutil
import time
import threading
from uuid import uuid4
from tinydb import Query
from services import storage, page_lookup, page_facts, access, boards_contract as C

class Unavailable(PermissionError):
    pass

class TitleNotFound(ValueError):
    def __init__(self, candidates):
        visible = [dict(board_id=b['id'],title=b['title']) for b in candidates[:6]]
        message = 'I could not find that board.'
        if visible: message += ' Visible boards: ' + '; '.join(b['title'] for b in visible) + '.'
        message += ' Which one do you mean?'
        super().__init__(message)
        self.result = dict(status='error',message=message,candidates=visible)

class Stale(Exception):
    def __init__(self, board):
        super().__init__(C.STALE)
        self.board = board

def update(board_id, version, change):
    """The sole version-checked writer; the callback never sees the stored object."""
    from services import deletion
    with storage.db_lock, storage.db.transaction():
        deletion.check()
        current = get(board_id)
        if current is None: raise KeyError(board_id)
        if type(version) is not int or version != current['version']: raise Stale(current)
        board = copy.deepcopy(current)
        change(board)
        board.update(version=current['version'] + 1, updated_at=time.time())
        storage.boards_table.update(board, Query().id == board_id)
        return board

def _visible(board, viewer):
    if not viewer or not viewer.get('id') or not can_see(board, viewer):
        raise Unavailable('This board is no longer available.')

def _option(board, option_id):
    return next((o for o in board['options'] if o['id'] == option_id), None)

def _items(board):
    return {i['id']: i for o in board['options'] for i in o['items']}

def react(board, viewer, option_id, reaction, version):
    _visible(board, viewer)
    if reaction not in (*C.REACTIONS, None): raise ValueError('Choose Like or Drop.')
    def change(row):
        _visible(row, viewer)
        if not _option(row, option_id): raise ValueError('No such option.')
        poll = row.setdefault('reactions', {}).setdefault(option_id, {})
        mid = viewer['id']
        if reaction is None or poll.get(mid) == reaction: poll.pop(mid, None)
        else: poll[mid] = reaction
    return update(board['id'], version, change)

def restore(board, viewer, option_id, version):
    _visible(board, viewer)
    def change(row):
        _visible(row, viewer)
        if not _option(row, option_id): raise ValueError('No such option.')
        row.setdefault('reactions', {})[option_id] = {mid:r for mid,r in row.get('reactions', {}).get(option_id, {}).items() if r != 'drop'}
    return update(board['id'], version, change)

def keep(board, viewer, item_id, keep, version):
    _visible(board, viewer)
    if type(keep) is not bool: raise ValueError('Keep must be true or false.')
    def change(row):
        _visible(row, viewer)
        item = _items(row).get(item_id)
        if not item: raise ValueError('No such item.')
        if row['layout'] == 'options' and len(row['slots']) > 1:
            tray = row.setdefault('keeps', {})
            if keep: tray[item['slot_id']] = item_id
            elif tray.get(item['slot_id']) == item_id: tray.pop(item['slot_id'])
        else:
            tray = row.setdefault('shortlist', [])
            if keep and item_id not in tray: tray.append(item_id)
            elif not keep and item_id in tray: tray.remove(item_id)
    result = update(board['id'], version, change)
    refresh_cards(result)
    return result

def refresh_cards(board):
    with storage.db_lock:
        board = get(board['id'])
        if not board: return
        for ref in board.get('card_messages') or []:
            ref = {'id':ref} if isinstance(ref,str) else ref
            mid = ref['id']; message = storage.get_chat_message(mid)
            if not message: continue
            shown = message.get('card') or {}
            if not shown: continue  # An unavailable message stays plain text.
            if shown.get('kind') == 'mission_done':
                shown = copy.deepcopy(shown)
                ids = {board['id']} | set(ref.get('replaces') or [])
                shown['boards'] = [dict(board_id=board['id'],project_id=board['project_id'],title=board['title'])
                                   if line.get('board_id') in ids else line for line in shown.get('boards') or []]
                shown['boards'] = list({line['board_id']:line for line in shown['boards']}.values())
            else:
                shown = card(board)
                shown['note'] = C.COMBINED_INTO.format(title=board['title']) if ref.get('combined') else ref.get('note')
            if card_readable(shown, message.get('channel_id')):
                storage.update_chat_message_card(mid,shown)
            else:
                storage.update_chat_message_card(mid,None)
                storage.chat_messages_table.update({'body':'This board is no longer available.'},Query().id == mid)

def card_readable(shown, channel_id):
    """Every human who can read the message must see every named board."""
    from services import subjects
    ids = ([shown.get('board_id')] if shown.get('kind') == 'board' else
           [line.get('board_id') for line in shown.get('boards') or []])
    humans = subjects.channel_humans('channel:' + channel_id) if channel_id else None
    return humans is not None and all(can_see(get(bid),human) for bid in ids for human in humans)

def same_audience(a, b):
    return all(can_see(a,member) == can_see(b,member) for member in storage.get_all_members() if not member.get('system'))

def _round_key():
    import datetime
    return 'board_rounds:' + datetime.date.today().isoformat()

def _pending_round(board, viewer):
    return next((p for p in storage.agent_action_proposals_table.all()
                 if p.get('action_type') == 'board_round' and p.get('status') in ('proposed','executing')
                 and (p.get('payload') or {}).get('board_id') == board['id']
                 and (p.get('payload') or {}).get('requester_id') == (viewer or {}).get('id')), None)

def search_state(board, viewer):
    from services import missions, model_pools, projects, web, settings_registry
    settings = storage.get_settings() or {}
    used = int(storage.get_app_state(_round_key(), 0) or 0)
    cap = max(0, int(settings.get('board_rounds_per_day') if settings.get('board_rounds_per_day') is not None else 6))
    switch = None
    if not settings.get('missions_enabled', False): switch = 'missions_enabled'
    elif not model_pools.api_key_for_pool('pro', settings): switch = 'llm_gemini_paid_api_key'
    note = link = None
    if switch:
        state = 'off'
        note = C.SEARCH_OFF
        if viewer and projects._parent(viewer):
            entry = settings_registry.owner(switch)
            link = entry['page'] + '#' + entry['anchor']
    elif any(m.get('board_id') == board['id'] for m in storage.get_missions(status=missions.LIVE)): state = 'live'
    elif _pending_round(board, viewer): state = 'asked'
    elif used < cap and web._month_count() < int(settings.get('web_research_cap') or web.DEFAULT_MONTHLY_CAP): state = 'room'
    elif viewer and projects._child(viewer): state = 'over_child'
    else: state = 'over_adult'
    reason = ('month' if web._month_count() >= int(settings.get('web_research_cap') or web.DEFAULT_MONTHLY_CAP) else 'day') if state in ('over_adult','over_child') else None
    label = C.SEARCH_LABEL_MONTH if state == 'over_adult' and reason == 'month' else C.SEARCH_LABELS[state]
    return dict(state=state, label=label, used=used, cap=cap, note=note, link=link, reason=reason)

def round_goal(board, note='', anchor_option_id=None, viewer=None):
    noun = 'outfit' if board['noun'] in ('outfits','looks') else _singular(board['noun'])
    lines = [board['ask'], f'Each option is a complete {noun} built from the pieces that go with it; an option does not need every slot on the board.',
             'Board slots: ' + ', '.join(s['role'] for s in board['slots']) + '.']
    answered, seen = [], set()
    heading = 'Already answered by the family (do not ask these again):'
    with storage.db_lock, access.batch(fresh=True):
        thread = storage.get_thread(board.get('thread_id')) if board.get('thread_id') else None
        # Match start_round -> launch: the origin thread supplies the subject
        # and home. Keeper readers see the goal too, so include them here.
        prospective = dict(origin_kind='thread',origin_ref=board.get('thread_id'),
                           project_id=(thread or {}).get('project_id') or board['project_id'],
                           created_by=(viewer or {}).get('id') or board.get('started_by'))
        readers = [m for m in storage.get_all_members() + [access.HOUSE,access.HOUSE_PARENT]
                   if access.record_visible('mission',prospective,m)]
        for rnd in board.get('rounds') or []:
            mid = rnd.get('mission_id')
            if not mid or mid in seen: continue
            seen.add(mid)
            source = storage.get_mission(mid)
            if not source or not readers or any(access.record_view('mission',source,m) != access.FULL for m in readers): continue
            question = ''
            for step in storage.get_mission_steps(mid):
                result = step.get('result_json') or {}
                if step.get('kind') == 'ask':
                    question = str(result.get('question') or '').strip() if step.get('name') == 'question' else ''
                elif step.get('kind') == 'note' and step.get('name') == 'user_answer':
                    answer = str(result.get('text') or '').strip()
                    if question and answer: answered.append((question,answer))
                    question = ''
    def qa_text():
        return '\n'.join('Q: ' + q + '\nA: ' + a for q,a in answered)
    while len(answered) > 1 and len(heading + '\n' + qa_text()) > 1200:
        answered.pop(0)
    if answered:
        question,answer = answered[0]
        # Even an oversized question must leave room for an answer ellipsis.
        question_room = 1200 - len(heading + '\nQ: \nA: ') - 1
        if len(question) > question_room: question = question[:question_room-1] + '…'
        answer_room = 1200 - len(heading + '\nQ: ' + question + '\nA: ')
        if len(answer) > answer_room: answer = answer[:answer_room-1].rstrip() + '…'
        answered[0] = (question,answer)
        lines.extend([heading,qa_text()])
    lines.append('Layout: ' + board['layout'] + '.')
    items = _items(board)
    kept = set(board.get('keeps', {}).values()) | set(board.get('shortlist', []))
    def describe(item):
        price = item.get('price')
        return ' | '.join([item['title'], item['store'],
                          (_number(price['amount']) + ' ' + price['currency']) if price else 'price unknown', item['url']])
    if kept: lines.extend(['Locked kept items:'] + [describe(i) for iid,i in items.items() if iid in kept])
    lines.append('Open slots: ' + ', '.join(s['role'] for s in board['slots'] if s['id'] not in board.get('keeps', {})))
    for reaction, label in [('like','Liked'), ('drop','Dropped')]:
        titles = [o['title'] for o in board['options'] if reaction in board.get('reactions', {}).get(o['id'], {}).values()]
        if titles: lines.append(label + ': ' + ', '.join(titles))
    if anchor_option_id:
        anchor = _option(board, anchor_option_id)
        if not anchor: raise ValueError('No such option.')
        lines.extend(['Style anchor: ' + anchor['title']] + [describe(i) for i in anchor['items']])
    lines.append('This is another round on an existing board: search for options now' +
                 ('; ask only about something these answers do not cover.' if answered else '.'))
    if note: lines.append(str(note).strip())
    return '\n'.join(lines)

def _refresh_kept(board):
    """Recheck each stale page once; preserve the shared item identity."""
    from services.find_search import norm_url
    kept = set(board.get('keeps', {}).values()) | set(board.get('shortlist', []))
    records = {i['lookup_id']:page_lookup.get(i['lookup_id']) for iid,i in _items(board).items() if iid in kept and i.get('lookup_id')}
    refreshed, pages = {}, {}
    def renewed(old, new):
        facts = {f['key']:copy.deepcopy(f) for f in old.get('facts') or []}
        facts.update({f['key']:copy.deepcopy(f) for f in new.get('facts') or []})
        wanted = list(dict.fromkeys((old.get('requested') or []) + ['price','availability']))
        return {**old, **{k:new[k] for k in ('price','currency','available','fetched_at','price_source') if k in new},
                'checked':'page','check_note':None,'facts':list(facts.values()),'requested':wanted,
                'missing':[key for key in wanted if key not in facts and not (key=='price' and new.get('price') is not None)]}
    for lid, record in records.items():
        if not record or (record.get('fetched_at') or 0) >= time.time() - 86400: continue
        mid = record['mission_id']
        url = record.get('final_url') or record['url']
        if norm_url(url) in pages:
            refreshed[lid] = renewed(record,pages[norm_url(url)])
            continue
        cached = page_lookup.cached_pages(mid).get(norm_url(url))
        if cached and not cached.get('note'):
            data = cached.get('data') or {}
            record = {**record, **{k:v for k,v in data.items() if k in ('price','currency','available')},
                      'fetched_at':cached['at'], 'price_source':'page',
                      'facts':[dict(key=k,label=page_facts.LABELS.get(k,k),value=v,source='page',url=url)
                               for k,v in (cached.get('values') or {}).items() if k in ('price','availability')]}
        else:
            result = page_lookup.look_up_page(url, mid, facts=['price','availability'])
            lookup = (result.get('lookup') or {}).get('lookup')
            if result.get('status') != 'ok' or not lookup: continue
            record = page_lookup.get(lookup)
        if record:
            refreshed[lid] = renewed(records[lid],record)
            pages[norm_url(url)] = record
    def change(row):
        for item in (i for o in row['options'] for i in o['items']):
            record = refreshed.get(item.get('lookup_id'))
            if not record: continue
            price = record.get('price')
            item['price'] = dict(amount=price,currency=record['currency'],source=record.get('price_source')) if price is not None and price > 0 and record.get('currency') else None
            item['checked'] = record['checked']; item['check_note'] = None
            item['missing'] = [page_facts.LABELS.get(k) or (record.get('requested_labels') or {}).get(k) or page_facts.humanize(k)
                               for k in record.get('missing') or []]
            # Keep provenance anchored to the original id; later rounds may use it.
            original = item['lookup_id']
            storage.lookups_table.update({k:copy.deepcopy(v) for k,v in record.items() if k not in ('id','mission_id')}, Query().id == original)
            if record.get('facts'):
                by_label = {f['label']:f for f in record['facts']}
                item['facts'] = [dict(label=f['label'],value=by_label[f['label']]['value'],source=by_label[f['label']].get('source'))
                                 if f['label'] in by_label else f for f in item.get('facts', [])]
    return change

def start_round(board, viewer, note='', anchor_option_id=None, over_limit=False):
    from services import missions
    if not isinstance(note,str): raise ValueError('The note must be text.')
    _visible(board, viewer)
    with storage.db_lock:
        current = get(board['id'])
        if not current: raise KeyError(board['id'])
        _visible(current, viewer)
        if current['version'] != board['version']: raise Stale(current)
        state = search_state(current, viewer)
        if state['state'] in ('off','live'): raise ValueError(state['note'] or 'A round cannot start now.')
        if state['state'] == 'over_adult' and not over_limit:
            raise ValueError(C.FIND_MORE_CONFIRM_MONTH if state['reason'] == 'month' else C.FIND_MORE_CONFIRM.format(n=state['used']))
        round_goal(current, note, anchor_option_id, viewer=viewer)  # validate anchor before any effects
        if state['state'] in ('over_child','asked'):
            return _ask_round(current,viewer,note,anchor_option_id)
    # Page checks can take seconds and may themselves use storage on a worker.
    # Revalidate the version, audience and shared allowance after they return.
    refresh = _refresh_kept(current)
    with storage.db_lock, storage.db.transaction():
        latest = get(current['id'])
        if not latest: raise KeyError(current['id'])
        _visible(latest, viewer)
        if latest['version'] != current['version']: raise Stale(latest)
        state = search_state(latest,viewer)
        if state['state'] in ('off','live'): raise ValueError(state['note'] or 'A round cannot start now.')
        if state['state'] in ('over_child','asked'): return _ask_round(latest,viewer,note,anchor_option_id)
        if state['state'] == 'over_adult' and not over_limit:
            raise ValueError(C.FIND_MORE_CONFIRM_MONTH if state['reason'] == 'month' else C.FIND_MORE_CONFIRM.format(n=state['used']))
        def change(row):
            _visible(row,viewer)
            refresh(row)
            _ensure_thread(row,viewer)
        current = update(current['id'],current['version'],change)
        outcome = missions.launch(round_goal(current,note,anchor_option_id,viewer=viewer), origin_kind='thread',
            origin_ref=current['thread_id'], created_by=viewer['id'],board_id=current['id'],count_launch=False)
        if outcome.get('status') != 'launched': raise ValueError(outcome.get('message') or 'The round could not start.')
        storage.update_mission(outcome['mission_id'],dict(board_note=note or None,board_kept_at_start=copy.deepcopy(current.get('keeps', {})),
                                                        month_over_ok=bool(over_limit and state['reason'] == 'month')))
        storage.set_app_state(_round_key(),state['used'] + 1)
        refresh_cards(current)
        return {'status':'started','mission_id':outcome['mission_id']}

def _ask_round(board, viewer, note, anchor_option_id):
    """Caller holds db_lock, so two taps share one request."""
    from services import missions, projects, chat_actions
    with storage.db.transaction():
        _visible(get(board['id']), viewer)
        if not _pending_round(board, viewer):
            proposal = chat_actions.create_action_proposal('board_round',
                C.ASK_CARD.format(name=_first_name(viewer['id']) or viewer.get('name','Someone'), noun=board['noun'],title=board['title']),
                dict(board_id=board['id'],note=note,anchor_option_id=anchor_option_id,requester_id=viewer['id']),
                created_by_member_id=viewer['id'],extra_allowed=frozenset({'board_round'}),
                extra={'origin_kind':'project','origin_id':board['project_id']})
            argyle = storage.ensure_argyle_member()
            for member in storage.get_all_members():
                if projects._parent(member) and can_see(board, member):
                    missions._post(storage.get_or_create_dm(argyle['id'],member['id']), argyle, proposal['message'], card=proposal['card'])
        update(board['id'],board['version'],lambda row:None)
    return {'status':'asked'}

def for_conversation(focus_key, viewer, hint=''):
    """Resolve only boards readable by every human hearing this conversation."""
    from services import subjects, triage
    humans = subjects.channel_humans(focus_key)
    def allowed(board):
        return can_see(board, viewer) and (humans is None or all(can_see(board,m) for m in humans))
    with storage.db_lock:
        candidates = sorted((b for b in storage.boards_table.all() if allowed(b)),key=lambda b:b.get('updated_at',0),reverse=True)
    by_id = {b['id']:b for b in candidates}
    messages = []
    if (focus_key or '').startswith('channel:'):
        messages = storage.get_channel_messages(focus_key[len('channel:'):],limit=0)
    elif (focus_key or '').startswith('conv:'):
        messages = (storage.get_conversation(focus_key[len('conv:'):]) or {}).get('messages', [])
    shown = []
    for message in sorted(messages,key=lambda m:m.get('ts',m.get('timestamp',0)) or 0,reverse=True):
        card = message.get('card') or {}
        ids = [card.get('board_id')] if card.get('kind') == 'board' else [b.get('board_id') for b in card.get('boards') or []] if card.get('kind') == 'mission_done' else []
        shown.extend((by_id[bid],message.get('ts',message.get('timestamp'))) for bid in ids if bid in by_id)
    words = {word for word in re.findall(r'\w+',(hint or '').lower()) if any(c.isalnum() for c in word)} - {
        'this','that','the','board','current','these','one','my','our'}
    if words:
        matches = [b for b in candidates if words and (
            set(re.findall(r'\w+',b['title'].lower())) <= words
            or words <= set(re.findall(r'\w+',b['title'].lower())))]
        if len(matches) == 1:
            board = matches[0]
            return board,next((ts for b,ts in shown if b['id']==board['id']),None)
        if not matches: raise TitleNotFound(candidates)
    if shown: return shown[0]
    focus = triage.get_focus(focus_key,viewer=viewer) if focus_key else None
    if focus and focus.get('kind') == 'thread':
        board = next((b for b in candidates if b.get('thread_id') == focus['id']),None)
        if board: return board,focus.get('set_at')
    return None,None

def _ensure_thread(row, viewer):
    if not row.get('thread_id'):
        from services import threads
        row['thread_id'] = threads.create(title=row['title'],goal=row['ask'],kind='project',
            owner_member_id=viewer['id'],created_by=viewer['id'],project_id=row['project_id'])
    return row['thread_id']

def copy_to_private(board, viewer):
    from services import projects
    _visible(board, viewer)
    copied = None
    def change(row):
        nonlocal copied
        _visible(row,viewer)
        project = storage.get_project(row['project_id'])
        if project.get('audience') == 'private': raise ValueError('This project is already private.')
        result = projects.create(dict(title=row['title'],goal=row['ask'],done_when='Choose from the board.',
            owner_member_id=viewer['id'],audience='private'), viewer)
        if result.get('status') != 'success': raise ValueError(result.get('message'))
        fields = copy.deepcopy(row)
        fields.update(project_id=result['project']['id'],thread_id=None,card_messages=[],purchase=None)
        fields.pop('purchased_options',None)
        fields.pop('purchased_sets',None)
        fields.pop('buy_asks',None)
        copied = create(fields, search_finished=False)
        def fill(new):
            for key in ('keeps','shortlist','reactions','rounds'): new[key] = copy.deepcopy(row[key])
            new['copied_from'] = dict(board_id=row['id'],project_id=row['project_id'],title=row['title'])
            # These rounds are an authorised snapshot, independent of later
            # source audience edits. New rounds keep their own source gates.
            new['snapshot_mission_ids'] = sorted(_source_mission_ids(row))
        copied = update(copied['id'],copied['version'],fill)
        if os.path.isdir(image_dir(row['id'])):
            shutil.copytree(image_dir(row['id']),image_dir(copied['id']),dirs_exist_ok=True)
    update(board['id'],board['version'],change)
    return copied

def combine(into_board, source_board, viewer, into_version, source_version):
    from services import deletion
    _visible(into_board, viewer); _visible(source_board, viewer)
    if into_board['id'] == source_board['id']: raise ValueError('Choose another board.')
    if into_board['project_id'] != source_board['project_id'] or into_board['layout'] != source_board['layout']:
        raise ValueError('Combine boards of the same layout in the same project.')
    left_behind = []
    with storage.db_lock, storage.db.transaction():
        deletion.check()
        source = get(source_board['id']); target = get(into_board['id'])
        if not source or not target: raise KeyError('This board is no longer available.')
        _visible(target,viewer); _visible(source,viewer)
        if not same_audience(target,source): raise PermissionError('These boards have different audiences.')
        if target['version'] != into_version or type(into_version) is not int: raise Stale(target)
        if source['version'] != source_version or type(source_version) is not int: raise Stale(source)
        if source['project_id'] != target['project_id'] or source['layout'] != target['layout']:
            raise ValueError('Combine boards of the same layout in the same project.')
        def change(row):
            nonlocal source
            source = get(source_board['id'])
            _visible(row,viewer); _visible(source,viewer)
            if not same_audience(row,source): raise PermissionError('These boards have different audiences.')
            refs = {ref if isinstance(ref,str) else ref['id']: {'id':ref} if isinstance(ref,str) else copy.deepcopy(ref)
                    for ref in row.get('card_messages') or []}
            source_refs = list(source.get('card_messages') or [])
            known = {ref if isinstance(ref,str) else ref['id'] for ref in source_refs}
            # Upgrade already-delivered done cards as well as tracked cards.
            for message in storage.chat_messages_table.all():
                shown = message.get('card') or {}
                if shown.get('kind') == 'mission_done' and message['id'] not in known and any(
                        line.get('board_id') == source['id'] for line in shown.get('boards') or []):
                    source_refs.append(dict(id=message['id'],kind='mission_done'))
            for ref in source_refs:
                ref = {'id':ref} if isinstance(ref,str) else copy.deepcopy(ref)
                ref.update(combined=True,replaces=list(dict.fromkeys((ref.get('replaces') or []) + [source['id']])))
                previous = refs.get(ref['id'],{})
                ref['replaces'] = list(dict.fromkeys((previous.get('replaces') or []) + ref['replaces']))
                refs[ref['id']] = {**previous,**ref}
            row['card_messages'] = list(refs.values())
            row['snapshot_mission_ids'] = sorted(set(row.get('snapshot_mission_ids',[])) | set(source.get('snapshot_mission_ids',[])))
            slot_map = {}
            roles = {s['role'].casefold():s['id'] for s in row['slots']}
            for slot in source['slots']:
                role = slot['role'].casefold()
                if role not in roles:
                    new = {**slot,'id':uuid4().hex}; row['slots'].append(new); roles[role] = new['id']
                slot_map[slot['id']] = roles[role]
            item_map = {iid:uuid4().hex for iid in _items(source)}
            option_map = {o['id']:uuid4().hex for o in source['options']}
            offset = len(row['rounds'])
            for option in source['options']:
                new = copy.deepcopy(option);new['id'] = option_map[option['id']]
                new['round'] = offset + option.get('round',0)
                for item in new['items']:
                    item['id'] = item_map[item['id']]; item['slot_id'] = slot_map[item['slot_id']]
                row['options'].append(new)
            for rnd in source.get('rounds') or []:
                new = copy.deepcopy(rnd);new['note'] = C.COMBINE_ROUND_NOTE.format(title=source['title'])
                new['kept_at_start'] = {slot_map.get(s,s):item_map.get(i,i) if isinstance(i,str) else copy.deepcopy(i)
                                        for s,i in new.get('kept_at_start',{}).items()}
                for item in new['kept_at_start'].get('left_behind',[]):
                    item['id'] = item_map.get(item['id'],item['id'])
                    item['option_id'] = option_map.get(item['option_id'],item['option_id'])
                row['rounds'].append(new)
            if row['layout'] == 'options' and len(row['slots']) > 1:
                # Combining one-slot boards can grow them into a shared tray.
                # Keep target selections first and name every selection that
                # cannot fit; its piece remains in its option on this board.
                items = _items(row)
                def carry(iid):
                    item = items[iid]; sid = item['slot_id']
                    if sid not in row['keeps']: row['keeps'][sid] = iid
                    elif row['keeps'][sid] != iid:
                        option = next(o for o in row['options'] if any(i['id']==iid for i in o['items']))
                        left_behind.append(dict(id=iid,title=item['title'],option_id=option['id'],option_title=option['title']))
                for iid in row['shortlist']: carry(iid)
                row['shortlist'] = []
                for iid in dict.fromkeys(list(source.get('keeps',{}).values()) + source.get('shortlist',[])):
                    if iid in item_map: carry(item_map[iid])
            else:
                row['shortlist'].extend(item_map[iid] for iid in source.get('shortlist',[]) if iid in item_map)
            row['reactions'].update({option_map[oid]:copy.deepcopy(poll) for oid,poll in source.get('reactions',{}).items() if oid in option_map})
            if os.path.isdir(image_dir(source['id'])):
                shutil.copytree(image_dir(source['id']),image_dir(row['id']),dirs_exist_ok=True)
        result = update(target['id'],into_version,change)
        for mission in storage.get_missions():
            changes = {}
            if mission.get('board_id') == source['id']: changes['board_id'] = target['id']
            if mission.get('board_card_pending') == source['id']: changes['board_card_pending'] = target['id']
            if changes: storage.update_mission(mission['id'],changes)
            for step in storage.get_mission_steps(mission['id']):
                result_json = step.get('result_json') or {}
                if step.get('name') == 'present' and result_json.get('board_id') == source['id']:
                    storage.update_mission_step(step['id'],{'result_json':{**result_json,'board_id':target['id']}})
            plan = copy.deepcopy(mission.get('plan'))
            if plan:
                for stage in plan.get('stages') or []:
                    if (stage.get('found') or {}).get('board_id') == source['id']: stage['found']['board_id'] = target['id']
                if plan != mission.get('plan'): storage.update_mission(mission['id'],{'plan':plan})
        update(source['id'],source_version,lambda row:row.update(combined_into=target['id']))
        storage.boards_table.remove(Query().id == source['id'])
        refresh_cards(result)
    try: shutil.rmtree(image_dir(source['id']))
    except FileNotFoundError: pass
    return {'board':result,'left_behind':left_behind}

def shapes(board):
    order = [s['id'] for s in board['slots']]
    return list(dict.fromkeys(tuple(s for s in order if s in {i['slot_id'] for i in o['items']}) for o in board['options']))


def tray_state(board, viewer):
    from services import projects
    search = search_state(board, viewer)
    find = 'find_more' if search['state'] != 'off' else None
    multi = board['layout'] == 'options' and len(board['slots']) > 1
    out = dict(state='shortlist',line=None,action=find,shape=[],total=None,pieces=len(board.get('shortlist') or []))
    if not multi: return out
    kept = set(board.get('keeps') or {})
    out.update(state='none',pieces=len(kept))
    if not kept: return out
    order = [s['id'] for s in board['slots']]
    choices = shapes(board)
    best = min(choices,key=lambda s:(-len(kept & set(s)),len(s),[order.index(x) for x in s]))
    out['shape'] = list(best)
    if kept == set(best):
        selected = dict(items=[_items(board)[iid] for iid in board['keeps'].values()])
        total = _total(selected)
        if total is not None: total['source'] = _total_source(selected)
        action = None
        if board['commit'] == 'buy' and viewer and viewer.get('id') and can_see(board,viewer):
            if sorted(board['keeps'].values()) in (board.get('purchased_sets') or []): action = 'bought'
            elif projects._parent(viewer): action = 'buy'
            elif projects._child(viewer):
                asked = (board.get('buy_asks') or {}).get(viewer['id'])
                action = 'asked_buy' if asked is not None and time.time() - asked < 86400 else 'ask_buy'
        return {**out,'state':'complete','total':total,'action':action,
                'line':C.TRAY_COMPLETE.format(n=len(kept),total=C.money_text(total)) if total else C.TRAY_COMPLETE_NO_PRICE.format(n=len(kept))}
    if not any(kept <= set(shape) for shape in choices):
        return {**out,'state':'mixed','line':C.TRAY_MIXED,'action':None}
    if search['state'] == 'off':
        return {**out,'state':'blocked','line':search.get('note') or C.SEARCH_OFF,'action':None}
    return {**out,'state':'partial','line':C.TRAY_PARTIAL.format(k=len(kept),n=len(best)),'action':'find_more'}


def ask_buy(board, viewer, version):
    from services import projects, missions
    _visible(board,viewer)
    with storage.db_lock, storage.db.transaction():
        current = get(board['id'])
        _visible(current,viewer)
        if type(version) is not int or current['version'] != version: raise Stale(current)
        tray = tray_state(current,viewer)
        if not projects._child(viewer) or current['commit'] != 'buy' or tray['state'] != 'complete':
            raise PermissionError('Only a child with a complete look can ask a parent to buy.')
        if tray['action'] == 'bought': return {'status':'already','reason':'bought'}
        asked = (current.get('buy_asks') or {}).get(viewer['id'])
        if asked is not None and time.time() - asked < 86400: return {'status':'already'}
        result = update(current['id'],version,lambda row:row.setdefault('buy_asks',{}).update({viewer['id']:time.time()}))
        text = C.ASK_BUY_CARD.format(name=_first_name(viewer['id']) or 'Someone',title=result['title'])
        shown = card(result)
        images = {i['id']:i['image'] for o in view(result,viewer)['options'] for i in o['items']}
        shown.update(note=text,hero=[images[iid] for iid in result['keeps'].values() if images[iid]][:C.MAX_HERO])
        argyle = storage.ensure_argyle_member()
        for member in storage.get_all_members():
            if projects._parent(member) and can_see(result,member):
                missions._post(storage.get_or_create_dm(argyle['id'],member['id']),argyle,text,card=shown)
        return {'status':'asked','board':result}


def buy(board, viewer, option_id, version, items=None):
    from services import projects
    _visible(board, viewer)
    if not projects._parent(viewer) or board['commit'] != 'buy': raise PermissionError('Only a parent can choose this to buy.')
    with storage.db_lock:
        current = get(board['id'])
        if not current: raise KeyError(board['id'])
        _visible(current,viewer)
        if current['version'] != version or type(version) is not int: raise Stale(current)
        purchased = set(current.get('purchased_options', []))
        if current.get('purchase'): purchased.add(current['purchase']['option_id'])
        selected_ids = sorted(current.get('keeps',{}).values()) if option_id is None else None
        if option_id is None:
            if (not isinstance(items,list) or any(not isinstance(i,str) for i in items)
                    or sorted(items) != selected_ids or tray_state(current,viewer)['state'] != 'complete'):
                raise ValueError('Keep one piece for every part of a look first.')
            if selected_ids in current.get('purchased_sets',[]): return current
        elif option_id in purchased: return current
        def change(row):
            _visible(row,viewer)
            if not projects._parent(viewer) or row['commit'] != 'buy': raise PermissionError('Only a parent can choose this to buy.')
            option = dict(items=[_items(row)[iid] for iid in selected_ids]) if option_id is None else _option(row,option_id)
            if not option: raise ValueError('No such option.')
            if not projects.can_act(storage.get_project(row['project_id']),viewer): raise PermissionError('You cannot edit this project.')
            for item in option['items']:
                price = item.get('price')
                money = ('$' + _number(price['amount']) if price['currency']=='USD' else _number(price['amount'])+' '+price['currency']) if price else 'price unknown'
                result = projects.add_step(row['project_id'],dict(title='Buy '+item['title'],
                    due_date=projects._date_or_today(None),
                    link=item['url'] if item['url'].startswith('https://') else None,
                    purchase_note=item['store'] + C.SEPARATOR + money),viewer)
                if result.get('status') != 'success': raise ValueError(result.get('message'))
            row['purchase'] = dict(option_id=option_id,items=[i['id'] for i in option['items']],by=viewer['id'],at=time.time())
            if option_id is None: row.setdefault('purchased_sets',[]).append(selected_ids)
            else: row['purchased_options'] = list(row.get('purchased_options',[])) + [option_id]
            storage.append_thread_history(_ensure_thread(row,viewer),dict(kind='note',who=viewer['id'],
                text=(C.BUY_KEPT_LINE if option_id is None else C.BUY_LINE).format(
                    name=_first_name(viewer['id']) or viewer.get('name','Someone'),option=option.get('title'))))
        return update(current['id'],version,change)

def _first_name(member_id):
    member = storage.get_member(member_id) if member_id else None
    return ((member or {}).get('name') or '').split(' ')[0] or None

_image_flights = {}
_image_lock = threading.Lock()

_URL = re.compile(r'(?:[a-z][a-z0-9+.-]*://|www\.)', re.I)
_CURRENCIES = {'dollar':'USD','dollars':'USD','euro':'EUR','euros':'EUR','pound':'GBP','pounds':'GBP',
               'us dollars':'USD','u.s. dollars':'USD','british pounds':'GBP','pounds sterling':'GBP',
               'canadian dollars':'CAD','hong kong dollars':'HKD','australian dollars':'AUD',
               'new zealand dollars':'NZD','singapore dollars':'SGD','taiwan dollars':'TWD',
               'yen':'JPY','yuan':'CNY','renminbi':'CNY','rupees':'INR','indian rupees':'INR',
               'swiss francs':'CHF','mexican pesos':'MXN','brazilian reais':'BRL','rand':'ZAR',
               'south african rand':'ZAR','swedish kronor':'SEK','norwegian kroner':'NOK',
               'danish kroner':'DKK','korean won':'KRW','south korean won':'KRW','rubles':'RUB',
               'turkish lira':'TRY','zloty':'PLN','baht':'THB','dirhams':'AED','shekels':'ILS'}
# Recognize ISO codes, not arbitrary three-letter words such as API. Codes that
# are also ordinary English words require capitals; named currencies ignore case.
_CURRENCY_CODES = '''AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD BTN BWP BYN BZD
CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GNF GTQ GYD
HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD
MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG
QAR RON RSD RUB RWF SAR SBD SCR SDG SEK SGD SHP SLE SLL SOS SRD SSP STN SVC SYP SZL THB TJS TMT TND TOP TRY TTD
TWD TZS UAH UGX USD UYU UZS VED VES VND VUV WST XAF XCD XOF XPF YER ZAR ZMW ZWG'''.split()
_CODE_WORDS = {'ALL','BAM','CUP','GEL','MAD','MOP','PEN','SOS','TOP','TRY'}
_CURRENCY = (r'(?i:' + '|'.join(re.escape(name) for name in sorted(_CURRENCIES,key=len,reverse=True)) +
             '|' + '|'.join(code for code in _CURRENCY_CODES if code not in _CODE_WORDS) +
             ')|' + '|'.join(_CODE_WORDS))
_CURRENCIES.update({code.lower():code for code in _CURRENCY_CODES})
_AMOUNT = r'[-+]?\d+(?:,\d{3})*(?:\.\d+)?(?!\d|[,.]\d)'
_SYMBOLS = {'$':'USD','\u20ac':'EUR','\u00a3':'GBP','\u00a5':'JPY','\u20b9':'INR','\u20a9':'KRW','\u20bd':'RUB'}
_MONEY = re.compile(r'(?<![\w.])(?:(?P<prefix>'+_CURRENCY+r')\s*)?'
                    r'(?P<symbol>['+''.join(_SYMBOLS)+r'])?\s*(?P<amount>'+_AMOUNT+r')'
                    r'(?:\s*(?P<currency>'+_CURRENCY+r')\b)?')

def _money_claims(text):
    for match in _MONEY.finditer(text):
        symbol=match.group('symbol')
        qualifiers={_CURRENCIES[value.lower()] for value in (match.group('prefix'),match.group('currency')) if value}
        if not symbol and not qualifiers: continue
        currency=next(iter(qualifiers)) if len(qualifiers)==1 else _SYMBOLS.get(symbol) if not qualifiers else None
        # A dollar sign is used by several currencies; an explicit qualifier
        # supplies its identity. Other symbols must agree with the qualifier.
        if symbol and qualifiers and (len(qualifiers)!=1 or (symbol!='$' and currency!=_SYMBOLS[symbol])):
            currency=None
        yield float(match.group('amount').replace(',','')),currency

def _plain_text(text, *, totals=None):
    if _URL.search(text):
        raise ValueError('Keep URLs out of option notes and summary; use the record link.')
    claims=list(_money_claims(text))
    # A stray symbol is still a money claim, rather than an escape from validation.
    remainder=_MONEY.sub('',text)
    if any(symbol in remainder for symbol in _SYMBOLS) or (claims and totals is None):
        raise ValueError('Keep money amounts out of option notes; prices come from records.')
    if totals is not None and any(not any(currency==total['currency'] and math.isclose(amount,total['amount'],abs_tol=0.000001)
                                         for total in totals) for amount,currency in claims):
        raise ValueError('Every money amount in summary must match a computed board total and currency.')

def build_from_present(action: dict, mission: dict, board: dict = None, *, last_attempt=False):
    if not mission.get('project_id'):
        return None, 'This mission has no project to hold a board.'
    try:
        title = action.get('title')
        if not isinstance(title, str) or not title.strip() or len(title) > 80:
            raise ValueError('Give the board a title of at most 80 characters.')
        noun = action.get('noun', 'options')
        if not isinstance(noun, str) or not re.fullmatch(r'[A-Za-z][A-Za-z ]{0,19}', noun):
            raise ValueError('Use a plural noun of at most 20 letters and spaces.')
        layout = action.get('layout') if action.get('layout') in C.LAYOUTS else 'list'
        if board and layout != board['layout']:
            raise ValueError('Keep the board layout for this round.')
        slots, options = action.get('slots'), action.get('options')
        minimum = 1 if layout == 'list' else 2
        if not isinstance(slots, list) or not 1 <= len(slots) <= 6:
            raise ValueError('Use 1 to 6 slots.')
        if not isinstance(options, list) or not minimum <= len(options) <= 8:
            raise ValueError(f'Use {minimum} to 8 options.')
        for index, slot in enumerate(slots, 1):
            if not isinstance(slot, dict) or 'role' not in slot:
                raise ValueError(f'Slot {index} needs a role.')
        slots = [dict(id=uuid4().hex, role=str(s['role'])[:80]) for s in slots]
        if board:
            roles = {s['role'].casefold(): s for s in board['slots']}
            for slot in slots:
                if slot['role'].casefold() in roles: slot['id'] = roles[slot['role'].casefold()]['id']
        lookups = {r['id']: r for r in page_lookup.for_mission(mission['id'])}
        reused = {}
        if board:
            ids = set(board.get('keeps', {}).values()) | set(board.get('shortlist', []))
            reused = {i['lookup_id']:i for iid,i in _items(board).items() if iid in ids and i.get('lookup_id')}
            lookups.update({lid:r for lid in reused if (r := page_lookup.get(lid))})
        built, dropped, fatal = [], [], []
        reasons = {key:0 for key in C.LEFT_OFF_REASONS}
        failed = 0
        def text_check(text, context, *, totals=None):
            try: _plain_text(text, totals=totals)
            except ValueError as error:
                link = re.search(r'(?:[a-z][a-z0-9+.-]*://|www\.)\S*', text, re.I)
                money = None
                for match in _MONEY.finditer(text):
                    try: _plain_text(match.group(0), totals=totals)
                    except ValueError:
                        money = match.group(0).strip(); break
                remainder = _MONEY.sub('', text)
                claim = link.group(0) if link else money or next((s for s in remainder if s in _SYMBOLS), text)
                fatal.append(f'{context} contains {json.dumps(claim, ensure_ascii=False)}: {error}')
        for option_index, option in enumerate(options, 1):
            before = len(fatal)
            option_reasons = {key:0 for key in reasons}
            context = f'Option {option_index}'
            if not isinstance(option, dict):
                fatal.append(f'{context} must be an object with 1 to 6 items.'); continue
            if option.get('title'):
                context += ' (' + json.dumps(str(option['title'])[:60], ensure_ascii=False) + ')'
            items = option.get('items')
            if not isinstance(items, list) or len(items) > 6:
                fatal.append(f'{context} needs 1 to 6 items; got {len(items) if isinstance(items, list) else "no item list"}.')
                continue
            kept, item_errors = [], []
            multi = layout == 'options' and (len(slots) > 1 or board and len(board['slots']) > 1)
            if not items or multi and len(items) < 2:
                item_errors.append(context + ': ' + C.SINGLE_ITEM_REFUSAL)
                option_reasons['one_piece'] = 1
            valid_slots = [i['slot'] for i in items if isinstance(i,dict) and type(i.get('slot')) is int and 0 <= i['slot'] < len(slots)]
            if multi and len(set(valid_slots)) < len(valid_slots):
                item_errors.append(f'{context} has two pieces in one slot.')
                option_reasons['same_slot'] = 1
            for item_index, item in enumerate(items, 1):
                if not isinstance(item, dict):
                    option_reasons['no_slot'] += 1
                    item_errors.append(f'{context}, item {item_index} must be an object.'); continue
                slot = item.get('slot')
                if type(slot) is not int or not 0 <= slot < len(slots):
                    option_reasons['no_slot'] += 1
                    item_errors.append(f'{context}, item {item_index} has invalid slot {slot!r}; use 0 to {len(slots)-1}.'); continue
                item_context = f'{context}, slot {slot + 1} ({slots[slot]["role"]})'
                legacy_facts = item.get('facts')
                malformed_display = bool(legacy_facts) if isinstance(legacy_facts,list) else legacy_facts is not None
                if isinstance(legacy_facts, list) and legacy_facts:
                    if not last_attempt:
                        fatal.append(f'{item_context}: Use show with fact keys from the record; do not type label/value facts.')
                        continue
                if legacy_facts is not None and not isinstance(legacy_facts, list):
                    if not last_attempt:
                        item_errors.append(f'{item_context}: facts must be an empty list or omitted; use show for keys.'); continue
                show = item.get('show') or []
                if not isinstance(show, list) or any(not isinstance(key, str) for key in show):
                    if not last_attempt:
                        item_errors.append(f'{item_context}: show must be a list of fact-key strings.'); continue
                    malformed_display = True
                if malformed_display: show = []
                lookup_id = item.get('record', item.get('lookup'))
                record = lookups.get(lookup_id) if isinstance(lookup_id, str) else None
                if not record:
                    option_reasons['no_record'] += 1
                    item_errors.append(f'{item_context}: record {lookup_id} is not from this mission; use a lookup from this mission.'); continue
                if not page_lookup.http_url(record.get('final_url') or record.get('url')):
                    option_reasons['no_url'] += 1
                    item_errors.append(f'{item_context}: record {lookup_id} has no usable HTTP(S) page URL.'); continue
                available = {f['key']: f for f in record.get('facts') or []}
                fit_for = (available.get('fit_for') or {}).get('value')
                if page_facts.fits(record.get('who'),fit_for) is False:
                    option_reasons['wrong_fit'] += 1
                    item_errors.append(C.FIT_REFUSAL.format(option=option_index,slot=slot+1,role=slots[slot]['role'],
                        fit=fit_for,who=page_facts.who_class(record.get('who'))))
                    continue
                amount = record.get('price'); currency = record.get('currency')
                price = {'amount': amount, 'currency': currency, 'source': record.get('price_source')} if (
                    isinstance(amount, (int, float)) and not isinstance(amount, bool)
                    and math.isfinite(amount) and amount > 0 and currency) else None
                # A parsed price owns its line. Ambiguous price text must remain visible.
                show = [key for key in show if key != 'price' and key in available]
                if len(show) > C.MAX_FACTS:
                    if not last_attempt:
                        item_errors.append(f'{item_context}: show selects {len(show)} available facts (maximum {C.MAX_FACTS}): {", ".join(show)}.'); continue
                if last_attempt: show = list(dict.fromkeys(show))[:C.MAX_FACTS]
                if not malformed_display and price is None and 'price' in available:
                    show = (['price'] + show)[:C.MAX_FACTS]
                if show and fit_for and 'fit_for' not in show and len(show) < C.MAX_FACTS:
                    show.append('fit_for')
                facts = [dict(label=available[key]['label'], value=page_facts.fact_value(key, available[key]['value']),
                              source=available[key].get('source')) for key in show if key in available]
                prior = reused.get(lookup_id)
                kept.append(dict(id=prior['id'] if prior else uuid4().hex,
                    slot_id=prior['slot_id'] if prior else slots[slot]['id'], title=record.get('title') or '',
                    url=record.get('final_url') or record['url'], store=record.get('store') or '',
                    image=lookup_id if record.get('checked') != 'search' and not record.get('image_failed') and page_lookup.http_url(record.get('image_url')) else None,
                    price=price, facts=facts, lookup_id=lookup_id, checked=record.get('checked'),
                    missing=[page_facts.LABELS.get(key) or (record.get('requested_labels') or {}).get(key) or page_facts.humanize(key)
                             for key in record.get('missing') or []],
                    check_note=C.check_line(record.get('check_note')) if record.get('checked') == 'search' else None))
            # Only title/note money and links use the contract's text reason.
            # Display mistakes refuse early; the last attempt repairs them above.
            text_before = len(fatal)
            text_check(str(option.get('note') or ''), context + ' note')
            text_check(str(option.get('title') or ''), context + ' title')
            text_errors = fatal[text_before:]
            del fatal[text_before:]
            if text_errors: option_reasons['text'] = 1
            if multi and len({i['slot_id'] for i in kept}) < len(kept) and not option_reasons['same_slot']:
                option_reasons['same_slot'] = 1
                item_errors.append(f'{context} has two pieces in one slot.')
            if item_errors or text_errors or len(fatal) > before or not kept:
                failed += 1
                if not any(option_reasons.values()): fatal.extend(item_errors)
                else: dropped.extend(item_errors)
                dropped.extend(text_errors)
                for key,n in option_reasons.items(): reasons[key] += n
                continue
            built.append(dict(id=uuid4().hex, title=str(option.get('title') or '')[:140],
                              note=str(option.get('note') or '')[:300] or None,
                              round=len(board.get('rounds', [])) if board else 0, items=kept))
        if len(built) < minimum:
            count = len(built)
            why = f'Only {count} complete option' + (' remains' if count == 1 else 's remain') + f' (need {minimum}): '
            return None, page_facts.short_value(why + '; '.join(dict.fromkeys(dropped + fatal)), 600)
        text_check(str(action.get('summary') or ''), 'Board summary',
                   totals=[total for option in built if (total := _total(option)) is not None])
        if fatal or (failed and not last_attempt):
            return None, page_facts.short_value('; '.join(dict.fromkeys(fatal + dropped)), 600)
        used_slots = {i['slot_id'] for o in built for i in o['items']}
        slots = [s for s in slots if s['id'] in used_slots]
        return dict(project_id=mission['project_id'], thread_id=mission.get('thread_id') or (
                    mission.get('origin_ref') if mission.get('origin_kind') == 'thread' else None),
                    title=title.strip(), ask=mission.get('goal') or '', layout=layout, noun=noun.strip(),
                    slots=slots, options=built, commit=action.get('commit') if action.get('commit') in C.COMMITS else 'none',
                    mission_id=mission['id'], started_by=mission.get('created_by'),
                    **({'left_off':C.left_off_line(noun,failed,reasons)} if failed else {})), None
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        return None, str(exc) or 'Check the board structure and look up every item.'

def create(fields, *, search_finished=False):
    now = time.time(); board = copy.deepcopy(dict(fields))
    board.pop('left_off', None)
    board.update(id=uuid4().hex, version=1, keeps={}, shortlist=[], reactions={}, copied_from=None,
                 rounds=[dict(mission_id=fields['mission_id'], started_by=fields.get('started_by'),
                              started_at=now, note=None, kept_at_start={})], created_at=now, updated_at=now)
    if search_finished:
        board['search_finished_at'] = now
    with storage.db_lock: storage.boards_table.insert(board)
    if search_finished:
        from services import argyle_waiting
        argyle_waiting.signal_waiting()
    return board

def append_round(board_id, fields, mission):
    for attempt in range(2):
        board = get(board_id)
        if board is None: raise KeyError(board_id)
        def change(row):
            by_role = {s['role'].casefold():s['id'] for s in row['slots']}
            remap = {}
            for slot in fields['slots']:
                role = slot['role'].casefold()
                if role not in by_role:
                    row['slots'].append(copy.deepcopy(slot)); by_role[role] = slot['id']
                remap[slot['id']] = by_role[role]
            options = copy.deepcopy(fields['options'])
            for option in options:
                option['round'] = len(row['rounds'])
                for item in option['items']:
                    item['slot_id'] = remap.get(item['slot_id'], item['slot_id'])
            row['options'].extend(options)
            displaced = []
            converted = row['layout'] == 'options' and len(row['slots']) > 1 and bool(row.get('shortlist'))
            if converted:
                items = _items(row)
                for iid in reversed(row['shortlist']):
                    item = items[iid]; sid = item['slot_id']
                    if sid not in row['keeps']: row['keeps'][sid] = iid
                    elif row['keeps'][sid] != iid:
                        option = next(o for o in row['options'] if any(i['id']==iid for i in o['items']))
                        displaced.append(dict(id=iid,title=item['title'],option_id=option['id'],option_title=option['title']))
                row['shortlist'] = []
            kept = copy.deepcopy(mission.get('board_kept_at_start', row.get('keeps', {})))
            if converted: kept.update(row['keeps'])
            if displaced:
                kept['left_behind'] = displaced
            row['rounds'].append(dict(mission_id=mission['id'], started_by=mission.get('created_by'),
                started_at=time.time(), note=mission.get('board_note'),
                kept_at_start=kept))
            row['search_finished_at'] = time.time()
        try:
            result = update(board_id, board['version'], change)
            from services import argyle_waiting
            argyle_waiting.signal_waiting()
            refresh_cards(result)
            return result
        except Stale:
            if attempt: raise

def get(board_id):
    with storage.db_lock: return storage.boards_table.get(Query().id == board_id)

@access.batch(fresh=True)
def can_see(board, viewer):
    """A board may expose only what its project and source mission expose."""
    from services import access, projects, planned
    if not board: return False
    project = storage.get_project(board['project_id'])
    if not (access.project_visible(project, viewer) if access.is_house(viewer) else projects.can_see(project, viewer)):
        return False
    rounds = board.get('rounds') or []
    mission_ids = {r.get('mission_id') for r in rounds} | {board.get('mission_id')}
    for mid in mission_ids - {None} - set(board.get('snapshot_mission_ids',[])):
        source = storage.get_mission(mid)
        if source is None: continue
        # Board answers are open to children; mission transcripts are not.
        # Preserve every round's subject audience after a combine as well.
        if projects._child(viewer):
            if access.gone('mission', source) or not access._subjects_full('mission', source, viewer, project, {('mission', source['id'])}):
                return False
        elif not access.record_visible('mission', source, viewer) or planned.is_keeper(source, viewer):
            return False
    return True

def discard(board_id):
    """Roll back a presentation refused by its work stage; retain its lookups."""
    with storage.db_lock:
        storage.boards_table.remove(Query().id == board_id)

def for_project(project_id):
    with storage.db_lock:
        return sorted(storage.boards_table.search(Query().project_id == project_id),
                      key=lambda b: b.get('created_at', 0), reverse=True)

def lookup_ids(board):
    return {i['lookup_id'] for o in board.get('options', []) for i in o.get('items', []) if i.get('lookup_id')}

def surviving_lookup_ids():
    with storage.db_lock:
        return {lid for board in storage.boards_table.all() for lid in lookup_ids(board)}


def _source_mission_ids(board):
    mids = {r['mission_id'] for r in board.get('rounds', [])}
    mids.update(r['mission_id'] for lid in lookup_ids(board) if (r := page_lookup.get(lid)))
    return mids


def surviving_find_mission_ids(*, excluding_project=None):
    """Board ancestry retains search footers after its source mission is gone."""
    with storage.db_lock:
        return {mid for board in storage.boards_table.all()
                if board.get('project_id') != excluding_project
                for mid in _source_mission_ids(board)}

def image_dir(board_id):
    if not re.fullmatch('[0-9a-f]{32}', board_id): raise ValueError('Invalid board id.')
    return os.path.join(os.path.dirname(storage.DB_PATH), 'board_images', board_id)

def delete_for_project(project_id):
    with storage.db_lock:
        removed = for_project(project_id)
        keep = {lid for board in storage.boards_table.all() if board['project_id'] != project_id for lid in lookup_ids(board)}
        keep_find_mids = surviving_find_mission_ids(excluding_project=project_id)
        mids = {m['id'] for m in storage.missions_table.search(Query().project_id == project_id)}
        mids.update(f['mission_id'] for f in storage.finds_table.search(Query().project_id == project_id))
        for board in removed:
            mids.update(_source_mission_ids(board))
            try: shutil.rmtree(image_dir(board['id']))
            except FileNotFoundError: pass
        for mid in mids:
            page_lookup.delete_for_mission(mid, keep)
        storage.finds_table.remove(lambda f: (f.get('project_id') == project_id or f.get('mission_id') in mids)
                                  and f.get('mission_id') not in keep_find_mids)
        storage.boards_table.remove(Query().project_id == project_id)
        return [b['id'] for b in removed]

def image_bytes(board, lookup_id):
    key = (board['id'], lookup_id)
    with _image_lock:
        event = _image_flights.get(key)
        first = event is None
        if first:
            event = _image_flights[key] = threading.Event()
    if not first:
        event.wait(20)
        if lookup_id not in lookup_ids(board): raise ValueError('No image on this board.')
        path = os.path.join(image_dir(board['id']), lookup_id + '.jpg')
        if os.path.isfile(path):
            with open(path, 'rb') as f: return f.read()
        raise ValueError('The image could not be read.')
    try:
        return _image_bytes(board, lookup_id)
    finally:
        with _image_lock:
            event.set()
            _image_flights.pop(key, None)

def _image_bytes(board, lookup_id):
    """Only a member lookup's stored image, normalized once and cached locally."""
    from PIL import Image
    from services import deletion
    if not re.fullmatch(r'lk_[0-9a-f]{10}', lookup_id) or lookup_id not in lookup_ids(board):
        raise ValueError('No image on this board.')
    path = os.path.join(image_dir(board['id']), lookup_id + '.jpg')
    if os.path.isfile(path):
        with open(path, 'rb') as f: return f.read()
    record = page_lookup.get(lookup_id)
    if not record or not record.get('image_url') or record.get('image_failed'): raise ValueError('No image on this board.')
    try:
        _, status, data = page_lookup.fetch(record['image_url'], 5 * 1024 * 1024, images=True)
        if status in (404, 410): raise page_lookup.ImageContentError('The image could not be read.')
        if status != 200: raise ValueError('The image could not be read.')
        try:
            with Image.open(io.BytesIO(data), formats=['JPEG', 'PNG', 'WEBP', 'GIF']) as source:
                if source.width * source.height > 40_000_000: raise page_lookup.ImageContentError('That image is too large.')
                source.thumbnail((800, 800))
                if source.mode in ('RGBA', 'LA') or (source.mode == 'P' and 'transparency' in source.info):
                    rgba = source.convert('RGBA')
                    image = Image.new('RGB', source.size, 'white')
                    image.paste(rgba, mask=rgba.getchannel('A'))
                else:
                    image = source.convert('RGB')
                buf = io.BytesIO(); image.save(buf, format='JPEG', quality=82)
                data = buf.getvalue()
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
            raise page_lookup.ImageContentError('The image could not be read.') from error
    except page_lookup.ImageContentError:
        with storage.db_lock:
            deletion.check()
            storage.lookups_table.update({'image_failed': True}, Query().id == lookup_id)
        raise
    with storage.db_lock:
        deletion.check()
        if not get(board['id']): raise ValueError('This board is no longer available.')
        os.makedirs(image_dir(board['id']), exist_ok=True)
        temp = path + '.' + uuid4().hex + '.tmp'
        try:
            with open(temp, 'wb') as f: f.write(data)
            os.replace(temp, path)
        finally:
            try: os.remove(temp)
            except FileNotFoundError: pass
    return data

def _total(option):
    prices = [i.get('price') for i in option['items']]
    if not prices or any(p is None for p in prices) or len({p['currency'] for p in prices}) != 1: return None
    return {'amount': round(sum(p['amount'] for p in prices), 2), 'currency': prices[0]['currency']}

def _prices(board):
    if board['layout'] == 'list': return []
    prices = ([dict(total, source=_total_source(o)) if (total := _total(o)) is not None else None for o in board['options']] if board['layout'] == 'options' and len(board['slots']) > 1
              else [i.get('price') for o in board['options'] for i in o['items']])
    prices = [p for p in prices if p is not None]
    return prices if len({p['currency'] for p in prices}) == 1 else []

def _number(amount):
    return str(int(amount)) if amount == int(amount) else f'{amount:.2f}'

def _count(board):
    return sum(len(o['items']) for o in board['options']) if board['layout'] == 'list' else len(board['options'])

def summary_line(board):
    text = f"{_count(board)} {board['noun']}"; prices = _prices(board)
    if prices:
        minimum = min(prices, key=lambda p: p['amount']); lo = minimum['amount']; currency = minimum['currency']
        text += C.SEPARATOR + 'from ' + (C.ABOUT_WORD + ' ' if minimum.get('source') == 'search' else '') + ('$' + _number(lo) if currency == 'USD' else _number(lo) + ' ' + currency)
    return text

def spoken(board):
    title = board['title']; title = title[0].lower() + title[1:] if title.startswith('The ') else title
    text = f"I found {_count(board)} {board['noun']} for {title}"
    prices = _prices(board)
    if prices:
        lo, hi = min(p['amount'] for p in prices), max(p['amount'] for p in prices)
        about = C.ABOUT_WORD + ' ' if any(p.get('source') == 'search' for p in prices) else ''
        text += (f', at {about}{_number(lo)}' if lo == hi else f', from {about}{_number(lo)} to {_number(hi)}')
        text += ' ' + ('dollars' if prices[0]['currency'] == 'USD' else prices[0]['currency'])
    checked, unchecked = counts(board)
    text += '.'
    if unchecked:
        text += f' {checked} checked on the store page, {unchecked} from search only.'
    return text + ' Open the board on your phone to pick.'

def counts(board):
    items = _items(board).values()
    return sum(i.get('checked') == 'page' for i in items), sum(i.get('checked') == 'search' for i in items)

def count_line(board):
    checked, unchecked = counts(board)
    if not checked and not unchecked:
        return ''
    template = C.COUNT_LINE_SETS if board['layout'] == 'options' and len(board.get('slots', [])) > 1 else C.COUNT_LINE_ONE
    return template.format(n=len(_items(board)) if board['layout']=='list' else len(board['options']), noun=board['noun'], m=len(_items(board)), c=checked, u=unchecked)

def _singular(noun):
    if noun.endswith('ss'): return noun
    return noun[:-3] + 'y' if noun.endswith('ies') else noun[:-2] if noun.endswith(('sses', 'shes', 'ches', 'xes')) else noun[:-1] if noun.endswith('s') else noun

def _plural(noun):
    return noun[:-1] + 'ies' if noun.endswith('y') and len(noun)>1 and noun[-2] not in 'aeiou' else noun + 'es' if noun.endswith(('s','sh','ch','x')) else noun + 's'

def drop_wrong_counts(summary, board, allowed=None):
    """Allow a round's option count as well as the board total; piece counts stay exact."""
    words = 'one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty'.split()
    numbers = {word:n for n,word in enumerate(words,1)}
    nouns = {board['noun'].lower(), _singular(board['noun'].lower())}
    for noun in ('options','looks','sets','choices','outfits','items','pieces'): nouns.update((noun,_singular(noun)))
    roles = {}
    for slot in board['slots']:
        role = slot['role'].lower();singular = _singular(role)
        count = sum(any(i['slot_id'] == slot['id'] for i in o['items']) for o in board['options'])
        for name in (role,singular,_plural(singular)):roles[name]=count
    nouns.update(roles)
    pattern = re.compile(r'\b(\d+|' + '|'.join(words) + r')\b', re.I)
    noun_pattern = re.compile(r'\b(' + '|'.join(re.escape(n) for n in sorted(nouns,key=len,reverse=True)) + r')\b',re.I)
    months = set('january february march april may june july august september october november december jan feb mar apr jun jul aug sep sept oct nov dec'.split())
    prefixes = {'size','sizes','age','ages','top','option','options','look','looks','number','no'} | months
    units = set('inch inches in cm mm oz year years am pm ft week weeks day days of'.split())
    def wrong(sentence):
        matches = list(pattern.finditer(sentence))
        excluded = set()
        for index,match in enumerate(matches):
            before,after = sentence[:match.start()],sentence[match.end():]
            previous = re.search(r'(\w+|[$#])\.?\s*$',before)
            following = re.match(r'\s*(\w+|%)',after)
            of_phrase = re.match(r'\s+(\w+)\s+of\b',after,re.I)
            if (match.group().lower() == 'one' or
                    previous and previous.group(1).lower() in prefixes | {'$','#'} or
                    following and following.group(1).lower() in units | {'%'} or
                    re.search(r'[\w]-$',before) or re.match(r'-\w',after) or
                    re.search(r'\d\.$',before) or re.match(r'\.\d',after) or
                    of_phrase and of_phrase.group(1).lower() not in nouns):
                excluded.add(index)
        # Exclusions cover the entire connected size/age/label range, in either direction.
        group = []
        for index,match in enumerate(matches):
            if group and not re.fullmatch(r'\s*(?:or|to|and|-)\s*',sentence[matches[group[-1]].end():match.start()],re.I):
                if excluded.intersection(group): excluded.update(group)
                group = []
            group.append(index)
        if excluded.intersection(group): excluded.update(group)
        for index,match in enumerate(matches):
            if index in excluded: continue
            end = matches[index+1].start() if index+1 < len(matches) else len(sentence)
            noun_match = noun_pattern.search(sentence,match.end(),end)
            if not noun_match: continue
            raw,noun = match.group(1).lower(),noun_match.group(1).lower()
            count = int(raw) if raw.isdigit() else numbers[raw]
            expected = ({len(_items(board))} if noun in ('item','items','piece','pieces') else
                        {roles[noun]} if noun in roles else {len(board['options'])} | set(allowed or ()))
            if count not in expected: return True
        return False
    # Only a following digit makes a month/No. part of a date or label.
    abbreviation = re.compile(r'\b(?:no|' + '|'.join(months) + r')\.$', re.I)
    text = summary.strip()
    sentences, start = [], 0
    for boundary in re.finditer(r'(?<=[.!?])\s+', text):
        if text[boundary.end():boundary.end()+1].isdigit() and abbreviation.search(text[:boundary.start()]):
            continue
        sentences.append(text[start:boundary.start()])
        start = boundary.end()
    sentences.append(text[start:])
    return ' '.join(s for s in sentences if not wrong(s))

def _total_source(option):
    # Contract v2: 'search' when any item price is from search, 'page' when all are, None for slice 1.
    sources = {(i.get('price') or {}).get('source') for i in option['items']}
    return 'search' if 'search' in sources else ('page' if sources == {'page'} else None)

def view(board, viewer):
    from services import missions
    out = {k: copy.deepcopy(board[k]) for k in C.VIEW_KEYS_V1 - {'summary_line', 'can'}}
    out.update(summary_line=summary_line(board), can={k: False for k in C.CAN_KEYS}, search_footers=[])
    out.update(search=search_state(board, viewer),
               rounds=[dict(index=n, note=r.get('note'), started_at=r.get('started_at'), by_name=_first_name(r.get('started_by')),
                            live=(storage.get_mission(r.get('mission_id')) or {}).get('status') in missions.LIVE)
                       for n, r in enumerate(board.get('rounds') or [])],
               combine_with=[], purchase=board.get('purchase'), dropped_count=0)
    if board.get('purchase'):
        purchase = board['purchase']
        bought = _option(board, purchase['option_id']) if purchase.get('option_id') else None
        out['purchase'] = dict(option_id=purchase['option_id'],by_name=_first_name(purchase.get('by')),at=purchase['at'],
                               items=list(purchase.get('items') or [i['id'] for i in (bought or {}).get('items', [])]))
    out['tray'] = tray_state(board, viewer)
    if board.get('copied_from'):
        source = get(board['copied_from'].get('board_id'))
        if not source or not can_see(source,viewer):
            out['copied_from'].update(board_id=None,project_id=None)
    seen_finds = set()
    mission_ids = dict.fromkeys(r.get('mission_id') for r in board.get('rounds') or [] if r.get('mission_id'))
    for mid in mission_ids:
        with storage.db_lock:
            finds = storage.finds_table.search(Query().mission_id == mid)
        for find in sorted(finds, key=lambda f: f.get('at') or 0):
            if find['id'] in seen_finds: continue
            seen_finds.add(find['id'])
            if find.get('suggestions_html'): out['search_footers'].append(find['suggestions_html'])
    for option in out['options']:
        reactions = board.get('reactions', {}).get(option['id'], {})
        option.update(poll={r: [_first_name(mid) or 'Someone' for mid, value in reactions.items() if value == r] for r in C.REACTIONS},
                      mine=reactions.get((viewer or {}).get('id')), dropped='drop' in reactions.values())
        option['total'] = _total(option)
        if option['total'] is not None:
            option['total']['source'] = _total_source(option)
        for item in option['items']:
            lid = item.get('image')
            if lid and (page_lookup.get(lid) or {}).get('image_failed'): lid = None
            item['image'] = f"api/projects/{board['project_id']}/boards/{board['id']}/image/{lid}" if lid else None
            # Slice-1 items carry no sources: the v2 keys are null or empty, drawn exactly as before.
            if item.get('price') is not None:
                item['price'].setdefault('source', None)
            item['facts'] = [dict(label=f['label'], value=f['value'], source=f.get('source')) for f in item.get('facts') or []]
            item.setdefault('checked', None); item.setdefault('missing', []); item.setdefault('check_note', None)
            for key in list(item):
                if key not in C.ITEM_KEYS: del item[key]
    out['dropped_count'] = sum(o['dropped'] for o in out['options'])
    if viewer and viewer.get('id') and can_see(board, viewer):
        from services import projects
        project = storage.get_project(board['project_id']) or {}
        out['combine_with'] = [dict(id=b['id'],title=b['title']) for b in for_project(board['project_id'])
                               if b['id'] != board['id'] and b['layout'] == board['layout'] and can_see(b,viewer) and same_audience(board,b)]
        out['can'].update(react=True, keep=True, copy=project.get('audience') != 'private',
                          find_more=out['search']['state'] != 'off',
                          combine=bool(out['combine_with']),
                          commit=projects._parent(viewer) and board['commit'] == 'buy')
    return out

def card(board):
    v = view(board, None)
    return dict(kind='board', board_id=board['id'], project_id=board['project_id'], title=board['title'],
                summary_line=v['summary_line'], kept=len(set(board['keeps'].values()) | set(board['shortlist'])),
                hero=[i['image'] for i in v['options'][0]['items'] if i['image']][:C.MAX_HERO], note=None)

def row(board):
    kept = len(set(board['keeps'].values()) | set(board['shortlist']))
    return dict(kind='board', group='now', title=board['title'],
                subtitle=summary_line(board) + (C.SEPARATOR + f'{kept} kept' if kept else ''),
                sheet=dict(kind='board', id=board['id'], project_id=board['project_id']), actions=[])
