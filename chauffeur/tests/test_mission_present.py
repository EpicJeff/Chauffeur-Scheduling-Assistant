"""Drive the real mission entry point and registry with offline page data."""
import copy
import datetime
import json
import traceback
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch
from harness import check
from services import storage, missions, boards, page_lookup, page_facts, net_guard, browse, web, agent_tools_v2, planned, budget_guard
from test_subjects import _fresh as fresh_subjects, MOM, KID
from test_projects import _make
from test_page_lookup import HTML, Response, public

POSTS = []
def fresh(audience='household'):
    fresh_subjects()
    for table in (storage.projects_table, storage.boards_table, storage.lookups_table, storage.page_checks_table): table.truncate()
    storage.get_settings = lambda: {'mission_cap_pro_calls': 1000, 'mission_step_cap': 60}
    project = _make('mom', MOM, audience=audience)
    mid = storage.add_mission(dict(goal='Find concert looks', origin_kind='manual', created_by='mom', tier='flash', project_id=project['id']))
    POSTS.clear()
    return mid, project

def run(mid, *actions):
    script = iter(actions)
    missions._llm = lambda *a, **k: next(script)
    for _ in actions: missions.step(storage.get_mission(mid))
    return storage.get_mission(mid)

def present(mid, **extra):
    records = page_lookup.for_mission(mid)
    return dict(action='present', title='Concert outfit', layout='options', noun='looks', slots=[{'role':'Shoes'}],
                options=[dict(title='Look', items=[{'slot':0,'lookup':r['id'],'facts':[]}]) for r in records],
                commit='buy', summary='Found three looks.', next_action='Open the board', **extra)

def lookups(mid):
    run(mid, *[dict(action='look_up',url=f'https://store.test/{i}') for i in range(3)])

def scenario_legacy_mission_without_board_id_appends():
    mid,p=fresh();lookups(mid)
    fields,error=boards.build_from_present(present(mid),storage.get_mission(mid));check(not error,error)
    original=boards.create(fields)
    check(not storage.get_mission(mid).get('board_id'),'legacy mission has no binding')
    run(mid,present(mid))
    rows=boards.for_project(p['id'])
    check(len(rows)==1 and rows[0]['id']==original['id'] and len(rows[0]['rounds'])==2,rows)
    check(storage.get_mission(mid)['board_id']==original['id'],'binding recovered')

def scenario_round_landing_on_restricted_board_skips_excluded_recipient():
    from test_subjects import AUNT
    from test_board_copy_combine import second, restrict
    for done in (False,True):
        mid,p=fresh();lookups(mid)
        fields,error=boards.build_from_present(present(mid),storage.get_mission(mid));check(not error,error)
        source=boards.create(fields); target=second(source,title='Hidden target')
        storage.update_mission(mid,{'created_by':'aunt','board_id':source['id']})
        # The combine is valid at write time. A later subject audience edit
        # while its round is live excludes the original requester.
        target=boards.combine(target,source,MOM,target['version'],source['version'])['board']
        hidden=storage.add_mission(dict(goal='Secret',created_by='mom',project_id=p['id'],subject_kind='occasion',subject_id='o1',status='done'))
        target=boards.update(target['id'],target['version'],lambda row:row['rounds'].append(dict(mission_id=hidden)))
        if done:
            storage.update_mission(mid,dict(plan={'state':'approved','rev':1,'stages':[]}))
        run(mid,present(mid))
        check(not boards.can_see(boards.get(target['id']),AUNT),'requester excluded from board')
        deliveries=[(dm,body,card) for dm,body,card in POSTS if 'aunt' in dm.get('member_ids',[])]
        check(deliveries,'ordinary mission notice still delivered')
        for dm,body,card in deliveries:
            check(card is None and 'Hidden target' not in body and 'looks:' not in body and 'Found three' not in body,(body,card))
        # First-card delivery checks all humans, even on an unexpectedly
        # shared DM; the same rule applies to mission_done.boards.
        argyle=storage.ensure_argyle_member(); dm=storage.get_or_create_dm(argyle['id'],'mom')
        storage.chat_channels_table.update({'member_ids':dm['member_ids']+['kid']},lambda row:row['id']==dm['id'])
        before=len(POSTS); storage.update_mission(mid,{'created_by':'mom'})
        mission=storage.get_mission(mid)
        missions._dm_person(mission,'Hidden target details',card=missions._done_card(mission) if done else boards.card(boards.get(target['id'])))
        check(len(POSTS)>before and POSTS[-1][2] is None and 'Hidden target' not in POSTS[-1][1],POSTS[-1])

def scenario_plain_mission_end_to_end():
    mid, p = fresh()
    check('get_current_state' in agent_tools_v2.TOOL_HANDLERS, 'real registry')
    run(mid, {'action':'research','question':'Concert shoes'})
    lookups(mid)
    check(len(page_lookup.for_mission(mid)) == 3, 'lookups run')
    row = run(mid, present(mid))
    bb = boards.for_project(p['id'])
    check(row['status'] == 'done' and len(bb) == 1 and len(bb[0]['options']) == 3, (row, bb))
    cards = [v for v in POSTS if (v[2] or {}).get('kind') == 'board']
    check(len(cards) == 1 and cards[0][0]['dm_key'] == ':'.join(sorted((storage.ensure_argyle_member()['id'], 'mom'))), cards)
    steps = storage.get_mission_steps(mid)
    check(sum(s['kind']=='tool' and s['name']=='look_up' and set(s['args_json'])=={'url'} for s in steps)==3, steps)
    check(any(s['name']=='present' and s['result_json']['board_id']==bb[0]['id'] for s in steps), steps)
    check(bb[0]['options'][0]['items'][0]['price']['amount']==79, 'server fields')

def scenario_two_work_stages_one_board_two_rounds():
    mid,p=fresh();lookups(mid)
    stage=lambda sid,state:dict(id=sid,kind='work',state=state,title=sid,goal='Find looks',step_budget=12,steps_used=0,
                               subject=list(missions.subject_of(storage.get_mission(mid))))
    storage.update_mission(mid,{'plan':dict(state='approved',rev=1,stages=[stage('s1','running'),stage('s2','pending')])})
    with patch.object(storage,'update_chat_message_card',wraps=storage.update_chat_message_card) as rewrite:
        run(mid,present(mid)); missions.step(storage.get_mission(mid)); run(mid,present(mid))
    all_boards=boards.for_project(p['id']);check(len(all_boards)==1,all_boards)
    board=all_boards[0];stages=storage.get_mission(mid)['plan']['stages']
    check(len(board['rounds'])==2 and len(board['options'])==6,board)
    check([s['found']['board_id'] for s in stages]==[board['id']]*2,stages)
    check(rewrite.called and len(board['card_messages'])==2,'original card rewritten; round card tracked')
    check(POSTS[-1][2]['note']=='3 more looks',POSTS)
    run(mid,{'action':'finish','summary':'Done.'})
    check(len(POSTS[-1][2]['boards'])==1,'done card deduplicates board')

def scenario_single_item_round_option_refused_then_text_on_third():
    mid,p=fresh();lookups(mid);action=present(mid)
    action['slots'].append({'role':'Tights'})
    for o in action['options']:o['items'].append(dict(slot=1,record=page_lookup.for_mission(mid)[0]['id']))
    fields,note=boards.build_from_present(action,storage.get_mission(mid));check(not note,note)
    board=boards.create(fields);storage.update_mission(mid,{'board_id':board['id']})
    bad=present(mid)
    run(mid,bad,bad,bad)
    check(storage.get_mission(mid)['status']=='done','third refusal falls back')
    check(len(boards.get(board['id'])['rounds'])==1,'refused rounds never appended')
    notes=[s['result_json']['note'] for s in storage.get_mission_steps(mid) if s['name']=='present_refused']
    check(len(notes)==3 and all(boards.C.SINGLE_ITEM_REFUSAL in n for n in notes),notes)

def scenario_known_page_lookup_requests_generic_facts():
    mid,p=fresh()
    html=(Path(__file__).parent/'fixtures/pages/camp_noschema.html').read_text(encoding='utf-8')
    with patch.object(page_lookup,'read_page',return_value=('https://demo.test/camp',html)), \
         patch.object(page_facts,'default_call',return_value={'ages':dict(value='6 to 11',quote='We welcome ages 6 to 11.')}) as call:
        run(mid,dict(action='look_up',url='https://demo.test/camp',facts=['ages','hours']))
    records=page_lookup.for_mission(mid)
    check(call.call_count==1 and len(records)==1,(call.call_count,records))
    record=records[0]
    check(record['requested']==['ages','hours'] and record['missing']==['hours'],record)
    check(record['facts']==[dict(key='ages',label='Ages',value='6 to 11',source='page',
                                url='https://demo.test/camp',quote='We welcome ages 6 to 11.')],record)
    check(storage.get_mission_steps(mid)[-1]['args_json']==dict(url='https://demo.test/camp',facts=['ages','hours']),'facts in transcript')
    line=next(line for line in missions._system_prompt(datetime.datetime.now()).splitlines() if line.startswith('{"action":"look_up"'))
    check('"facts"' in line,line)

def scenario_option_title_refuses_money_and_url():
    mid, project = fresh(); lookups(mid)
    for title in ('Look 1 - $49 at target.com', 'Look at https://demo.example/item', 'Buy for 49 USD'):
        action = present(mid)
        action['options'][0]['title'] = title
        board, note = boards.build_from_present(action, storage.get_mission(mid))
        check(board is None and note, (title, board, note))
    board, note = boards.build_from_present(present(mid), storage.get_mission(mid))
    check(board is not None and note is None, 'normal titles preserved')


def scenario_lookup_fact_count_bound_and_empty_legacy_path():
    mid, project = fresh()
    html = (Path(__file__).parent / 'fixtures/pages/product_variants.html').read_text(encoding='utf-8')
    with patch.object(page_lookup, 'read_page', return_value=('https://demo.test/item', html)) as read, \
         patch.object(page_facts, 'default_call', side_effect=AssertionError('empty facts must be model free')):
        run(mid, dict(action='look_up', url='https://demo.test/item', facts=['a'] * 7))
        check(not read.called and not page_lookup.for_mission(mid), 'more than six refused before external work')
        check(storage.get_mission_steps(mid)[-1]['result_json']['note'], 'real action keeps refusal note')
        for facts in ([''], ['!!!'], [42], 'price'):
            run(mid, dict(action='look_up', url='https://demo.test/item', facts=facts))
        check(not read.called, 'malformed names still refuse before external work')
        run(mid, dict(action='look_up', url='https://demo.test/item', facts=[]))
        check(read.call_count == 1 and page_lookup.for_mission(mid)[0]['price'] == 49, 'empty follows legacy model-free read')
        check(any(f['key'] == 'sizes' for f in page_lookup.for_mission(mid)[0]['facts']), 'empty keeps legacy structured facts')


def scenario_lookup_budget_stops_planned_work():
    mid,p=fresh()
    stage=dict(id='s',kind='work',state='running',title='Camp',goal='Find ages',step_budget=12,steps_used=0,
               subject=list(missions.subject_of(storage.get_mission(mid))))
    stage['snapshot']=planned.snapshot(stage,stage['subject'],1)
    storage.update_mission(mid,{'plan':dict(state='approved',rev=1,stages=[stage])})
    html=(Path(__file__).parent/'fixtures/pages/camp_noschema.html').read_text(encoding='utf-8')
    with patch.object(page_lookup,'read_page',return_value=('https://demo.test/camp',html)), \
         patch.object(page_facts,'default_call',side_effect=budget_guard.BudgetExhausted('probe budget')):
        run(mid,dict(action='look_up',url='https://demo.test/camp',facts=['ages']))
    row=storage.get_mission(mid)
    check(row['plan']['stages'][0]['state']=='partial' and row['status']=='waiting_user',row)
    check(POSTS and 'Partly done; carry on?' in POSTS[-1][1],POSTS)
    check(not page_lookup.for_mission(mid) and not any(s['name']=='look_up' for s in storage.get_mission_steps(mid)), 'no lookup success/error record after budget stop')

def scenario_present_bad_url_drops_item():
    mid, p = fresh(); lookups(mid); a = present(mid)
    a['options'][0]['items'][0]['lookup'] = 'lk_fake'
    run(mid, a)
    check(len(boards.for_project(p['id'])[0]['options']) == 2, 'bad item gone')

def scenario_three_invalid_presents_fall_back_to_text():
    mid, p = fresh(); bad = dict(action='present',title='Nothing',summary='No valid options.',options=[])
    run(mid, bad)
    refusals = [s for s in storage.get_mission_steps(mid) if s['name']=='present_refused']
    check(refusals and 'stage_id' in refusals[0]['result_json'] and refusals[0]['result_json']['stage_id'] is None, 'plain refusal names the null stage')
    row = run(mid, bad)
    check(row['status'] != 'done' and not POSTS, 'second refusal still allows repair')
    row = run(mid, bad)
    check(row['status']=='done' and row['summary']=='No valid options.' and not boards.for_project(p['id']), row)
    check(POSTS and 'No valid options.' in POSTS[-1][1] and not POSTS[-1][2], POSTS)

def scenario_parents_project_card_not_to_child():
    mid, p = fresh('parents'); lookups(mid); run(mid, present(mid))
    check(POSTS and not any('kid' in v[0].get('members',[]) for v in POSTS), POSTS)
    check(all('kid' not in v[0]['dm_key'].split(':') for v in POSTS), POSTS)

def scenario_present_refused_with_open_stages():
    mid, p = fresh(); lookups(mid)
    plan=dict(state='running',rev=1,stages=[dict(id='s',kind='build',state='proposed',title='Build')])
    storage.update_mission(mid, {'plan':plan})
    run(mid, present(mid))
    check(not boards.for_project(p['id']) and any('open stages' in str(s.get('result_json')) for s in storage.get_mission_steps(mid)), 'open stages refused')

def scenario_work_stage_ends_in_board():
    mid, p = fresh(); lookups(mid)
    stage=dict(id='s',kind='work',state='running',title='Find looks',goal='Find looks',step_budget=12,steps_used=0,
               subject=list(missions.subject_of(storage.get_mission(mid))))
    storage.update_mission(mid, {'plan':dict(state='approved',rev=1,stages=[stage])})
    run(mid, present(mid))
    m=storage.get_mission(mid); st=m['plan']['stages'][0]
    check(st['state']=='done' and st['found']['board_id'], st)
    check(any((c or {}).get('kind')=='board' for _,_,c in POSTS), POSTS)
    run(mid, {'action':'finish','summary':'All done.'})
    done=[c for _,_,c in POSTS if (c or {}).get('kind')=='mission_done']
    check(done and done[-1]['boards']==[dict(board_id=st['found']['board_id'], project_id=p['id'], title='Concert outfit')], done)

def scenario_prompt_has_rules():
    text=missions._system_prompt(datetime.datetime.now())
    check('end with present, not finish' in text and '"action":"look_up"' in text and '"action":"present"' in text, 'prompt')

def scenario_planned_final_present_posts_only_done_card():
    mid,p=fresh();lookups(mid)
    storage.update_mission(mid, {'plan':dict(state='approved',rev=1,stages=[dict(id='s',kind='work',state='done',title='Research')])})
    POSTS.clear();row=run(mid,present(mid));board=boards.for_project(p['id'])[0]
    cards=[c for _,_,c in POSTS if c]
    check(row['status']=='done' and len(cards)==1 and cards[0]['kind']=='mission_done',cards)
    check(cards[0]['boards']==[dict(board_id=board['id'],project_id=p['id'],title=board['title'])],cards)

def scenario_lookup_catalog_survives_transcript_window():
    mid,p=fresh()
    for i in range(30):
        lid='lk_'+f'{i:010x}'
        storage.lookups_table.insert(dict(id=lid,mission_id=mid,title='T'*100,store='Store',price=None if i==0 else 12,currency='USD',fetched_at=i))
        storage.add_mission_step(mid,dict(kind='tool',name='look_up',result_json={'lookup':lid}))
    for i in range(25):storage.add_mission_step(mid,dict(kind='note',name='other',result_json={'note':'later'}))
    text=missions._user_prompt(storage.get_mission(mid))
    check('LOOKUPS:' in text and 'lk_0000000000' in text and 'lk_000000001d' in text,text)
    catalog=text.split('LOOKUPS:')[1].split('Reply with')[0]
    check('T'*61 not in catalog and 'no price' in catalog and '12 USD' in catalog,catalog)
    check(catalog.index('lk_0000000000') < catalog.index('lk_000000001d'),'newest last')

def scenario_new_stage_gets_its_own_present_retry():
    mid,p=fresh();lookups(mid)
    stage=lambda sid,state:dict(id=sid,kind='work',state=state,title=sid,goal='Find looks',step_budget=12,steps_used=0,
                               subject=list(missions.subject_of(storage.get_mission(mid))))
    storage.update_mission(mid,{'plan':dict(state='approved',rev=1,stages=[stage('s1','running'),stage('s2','pending')])})
    bad=dict(action='present',title='Bad',summary='Fallback',options=[])
    run(mid,bad);run(mid,present(mid))
    missions.step(storage.get_mission(mid))  # prepare_next starts s2 without a planner call
    run(mid,bad)
    m=storage.get_mission(mid)
    check(m['plan']['stages'][1]['state']=='running' and not m['plan']['stages'][1].get('found'),m['plan'])
    check(storage.get_mission_steps(mid)[-1]['name']=='present_refused','first failure is only a refusal')
    refusals = [s['result_json'] for s in storage.get_mission_steps(mid) if s['name'] == 'present_refused']
    check([r.get('stage_id') for r in refusals] == ['s1', 's2'], refusals)
    successful = [s for s in storage.get_mission_steps(mid) if s['name'] == 'present']
    check(successful[-1]['result_json']['stage_id'] == 's1', successful)

def scenario_successful_present_resets_only_its_stage_attempt():
    mid, p = fresh()
    stage = dict(id='s', kind='work', state='running', title='Research', goal='Research', step_budget=12, steps_used=0,
                 subject=list(missions.subject_of(storage.get_mission(mid))))
    storage.update_mission(mid, {'plan': dict(state='approved', rev=1, stages=[stage])})
    for name, sid in [('present_refused', 's'), ('present', 's'), ('present_refused', 'other')]:
        storage.add_mission_step(mid, {'kind': 'llm' if name == 'present' else 'note', 'name': name,
                                       'result_json': {'stage_id': sid}})
    bad = dict(action='present', title='Bad', summary='Text fallback', options=[])
    run(mid, bad)
    check(storage.get_mission(mid)['plan']['stages'][0]['state'] == 'running', 'earlier attempt and other stage do not count')
    run(mid, bad)
    check(storage.get_mission(mid)['plan']['stages'][0]['state'] == 'running', 'second failure still permits repair')
    run(mid, bad)
    check(storage.get_mission(mid)['plan']['stages'][0]['state'] == 'done', 'third failure in this attempt falls back')

def scenario_planned_without_present_matches_main_transcript():
    mid, p = fresh()
    stage = lambda sid: dict(id=sid, kind='work', state='pending', title=sid, goal='Research',
                            step_budget=12, steps_used=0, subject=list(missions.subject_of(storage.get_mission(mid))))
    storage.update_mission(mid, {'plan': dict(state='approved', rev=1, stages=[stage('s1'), stage('s2')])})
    for sid in ('s1', 's2'):
        missions.step(storage.get_mission(mid))  # prepare_next only, no planner action
        run(mid, {'action': 'research', 'question': 'Find background'},
                 {'action': 'stage_done', 'stage_id': sid, 'summary': 'Found background', 'found': {}})
    run(mid, {'action': 'finish', 'summary': 'Research complete.'})
    steps = [(s['kind'], s['name']) for s in storage.get_mission_steps(mid)]
    # Fixed baseline from main for this scripted run: no start/end marker rows.
    check(steps == [('tool', 'research'), ('tool', 'research'), ('llm', 'finish')], steps)
    check(storage.get_mission(mid)['status'] == 'done', 'script finishes the planned mission')

def scenario_stage_refusal_discards_board_and_sends_nothing():
    mid,p=fresh();lookups(mid)
    stage=dict(id='s',kind='work',state='running',title='Find',goal='Find',step_budget=12,steps_used=0,
               subject=list(missions.subject_of(storage.get_mission(mid))))
    storage.update_mission(mid,{'plan':dict(state='approved',rev=1,stages=[stage])})
    with patch.object(planned,'planner_action',return_value={'status':'refused','message':'Stage moved.'}):
        run(mid,present(mid))
    check(not boards.for_project(p['id']) and not POSTS,'a refused stage must leave no board or card')
    steps=storage.get_mission_steps(mid)
    check(steps[-1]['name']=='refused' and steps[-1]['result_json']=={'note':'Stage moved.'},steps)
    check(not any(s['name']=='present' for s in steps),'no successful present step for refused stage')


def checked_records(mid):
    lookups(mid)
    for n,record in enumerate(page_lookup.for_mission(mid)):
        storage.lookups_table.update(dict(checked='search' if n else 'page',price_source='search' if n else 'page',
            check_note='Not checked in time.' if n else None),lambda row:row['id']==record['id'])
    action=present(mid)
    for option in action['options']:
        item=option['items'][0]; item['record']=item.pop('lookup');item['show']=[]
    return action

def scenario_present_counts_in_plain_dm_and_thread():
    mid,p=fresh();action=checked_records(mid)
    tid=storage.add_thread(dict(title='Concert',state='open',next_action='Choose',created_by='mom',audience='household'))
    storage.update_mission(mid,dict(origin_kind='thread',origin_ref=tid))
    run(mid,action)
    line='3 looks: 1 checked on the store page, 2 from search only.'
    check(line in POSTS[-1][1],POSTS)
    check(line in storage.get_thread(tid)['history'][-1]['text'],storage.get_thread(tid))

def scenario_present_removes_only_wrong_count_sentence():
    mid,p=fresh();action=checked_records(mid)
    action.update(noun='dresses',summary='Found six black dresses. Pair with tights.')
    run(mid,action)
    check('Found six' not in POSTS[-1][1] and 'Pair with tights.' in POSTS[-1][1],POSTS)
    check(POSTS[-1][1].count('3 dresses:')==1,POSTS)
    check(storage.get_mission(mid)['summary']=='Pair with tights.','stored summary is honest too')

def scenario_round_summary_accepts_round_count_or_board_total():
    for summary,expected in [('Three dress looks for you.','Three dress looks for you.'),
                             ('Six looks for you.','Six looks for you.'),('Ten looks.','')]:
        for mode in ('plain','planned','new_mission'):
            mid,p=fresh();action=checked_records(mid)
            if mode=='planned':
                stage=lambda sid,state:dict(id=sid,kind='work',state=state,title=sid,goal='Find looks',
                    step_budget=12,steps_used=0,subject=list(missions.subject_of(storage.get_mission(mid))))
                storage.update_mission(mid,{'plan':dict(state='approved',rev=1,stages=[stage('s1','running'),stage('s2','pending')])})
            run(mid,action)
            if mode=='planned':missions.step(storage.get_mission(mid))
            elif mode=='new_mission':
                board=boards.for_project(p['id'])[0]
                mid=storage.add_mission(dict(goal='Dress options',created_by='mom',project_id=p['id'],board_id=board['id']))
                storage.lookups_table.update({'mission_id':mid})
            else:storage.update_mission(mid,{'status':'running'})
            action['summary']=summary
            run(mid,action)
            board=boards.for_project(p['id'])[0]
            check(len(board['options'])==6,'three more on a three-option board')
            step=next(s for s in reversed(storage.get_mission_steps(mid)) if s['name']=='present')
            check(step['result_json']['summary']==expected,(summary,step))
            body=POSTS[-1][1]
            check((expected in body if expected else 'Ten looks.' not in body),(summary,body))
            check(not body.startswith(' ') and '6 looks:' in body,body)


def scenario_emptied_summary_has_no_leading_space():
    mid,p=fresh();action=checked_records(mid);action['summary']='Ten looks.'
    run(mid,action)
    check(POSTS[-1][1].startswith('3 looks:'),POSTS)


def scenario_present_counts_in_planned_work_and_final_dm():
    mid,p=fresh();action=checked_records(mid)
    stage=dict(id='s',kind='work',state='running',title='Find looks',goal='Find looks',step_budget=12,steps_used=0,
               subject=list(missions.subject_of(storage.get_mission(mid))))
    storage.update_mission(mid,{'plan':dict(state='approved',rev=1,stages=[stage])})
    run(mid,action)
    line='3 looks: 1 checked on the store page, 2 from search only.'
    check(line in POSTS[-1][1],POSTS)
    run(mid,dict(action='finish',summary='Done.'))
    check(line in POSTS[-1][1] and POSTS[-1][2]['kind']=='mission_done',POSTS)

def scenario_prompt_present_uses_record_show():
    text=missions._system_prompt(datetime.datetime.now())
    actionline=next(line for line in text.splitlines() if line.startswith('{"action":"present"'))
    check('"record"' in actionline and '"show"' in actionline and '"value"' not in actionline,actionline)

def scenario_round6_two_refusals_then_present_creates_board():
    for staged in (False, True):
        mid, project = fresh(); lookups(mid)
        if staged:
            stage = dict(id='s', kind='work', state='running', title='Research', goal='Research',
                         step_budget=12, steps_used=0, subject=list(missions.subject_of(storage.get_mission(mid))))
            storage.update_mission(mid, {'plan': dict(state='approved', rev=1, stages=[stage])})
        bad = dict(action='present', title='Bad', summary='Fallback', options=[])
        run(mid, bad, bad)
        check(not boards.for_project(project['id']) and not POSTS, 'two refusals do not finish')
        row = run(mid, present(mid))
        check(len(boards.for_project(project['id'])) == 1, row)
        check(sum((card or {}).get('kind') == 'board' for _, _, card in POSTS) == 1, POSTS)


def scenario_round6_refused_payload_is_bounded_and_hidden_from_planner():
    mid, project = fresh()
    bad = dict(action='present', title='Bad', summary='Fallback', options=[], diagnostic='PAYLOAD_MARKER')
    run(mid, bad)
    step = next(s for s in storage.get_mission_steps(mid) if s['name'] == 'present_refused')
    result = step['result_json']
    check(json.loads(result['present']) == bad, result)
    prompt = missions._user_prompt(storage.get_mission(mid))
    line = next(line for line in prompt.splitlines() if 'present_refused' in line)
    check('PAYLOAD_MARKER' not in prompt and json.dumps({'note': result['note']}) in line, line)
    bad['diagnostic'] = 'PAYLOAD_MARKER' * 1000
    run(mid, bad)
    result = storage.get_mission_steps(mid)[-1]['result_json']
    check(3900 <= len(result['present']) <= 4001 and result['present'].endswith('…'), result)


if __name__=='__main__':
    old=missions._llm, missions._post, web.research, page_lookup.requests.get, browse.render_page, net_guard._resolve
    def fake_post(dm,argyle,body,card=None):
        POSTS.append((dm,body,card))
        return storage.add_chat_message(dict(id='posted-'+uuid4().hex,channel_id=dm['id'],
            sender_id=argyle['id'],ts=len(POSTS),body=body,card=card))
    missions._post=fake_post
    web.research=lambda *a,**k: {'status':'success','facts':[],'sources':[]}
    page_lookup.requests.get=lambda *a,**k: Response()
    browse.render_page=lambda *a,**k: (_ for _ in ()).throw(AssertionError('unexpected fallback'))
    net_guard._resolve=public
    failed=0
    try:
        for name,fn in list(globals().items()):
            if name.startswith('scenario_'):
                try: fn(); print('PASS',name)
                except Exception: failed+=1; print('FAIL',name); traceback.print_exc()
    finally:
        missions._llm, missions._post, web.research, page_lookup.requests.get, browse.render_page, net_guard._resolve=old
    raise SystemExit(bool(failed))
