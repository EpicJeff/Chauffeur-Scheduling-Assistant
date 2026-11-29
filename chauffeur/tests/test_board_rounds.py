"""Offline rounds, approvals and conversation resolution through real entry points."""
import copy
import datetime
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from harness import check
from services import boards, storage, missions, model_pools, chat_actions, page_lookup, triage, agent_tools_v2 as tools, web, ha_api
from test_board_routes import fresh as route_fresh, url, CLIENT, HEADERS
from test_board_answers import post
from test_subjects import MOM, KID, DAD
from test_argyle_gaps import _route

SETTINGS={}
def fresh():
    p,b=route_fresh()
    for table in (storage.agent_action_proposals_table, storage.chat_messages_table, storage.chat_channels_table): table.truncate()
    SETTINGS.clear();SETTINGS.update(auth_enforce=True, missions_enabled=True, board_rounds_per_day=6, web_research_cap=100,
                                   mission_cap_launch=0, llm_gemini_paid_api_key='fake')
    storage.get_settings=lambda:dict(SETTINGS)
    storage.update_mission(b['mission_id'], {'status':'done'})
    return p,b

def day_key(): return 'board_rounds:'+datetime.date.today().isoformat()

def satellite_ambiguity(name, private):
    """Real Assist/router/tool path; only recognition, model and delivery stubbed."""
    import json
    import re
    from contextlib import ExitStack
    import main
    from services import access, agent_router, voice_identity, voice_private, voice_fingerprint, voice_setup, voice_approval, voice_conversation
    from test_board_copy_combine import second, restrict
    p,b=fresh()
    if private:b=restrict(b)
    check(boards.can_see(b,access.HOUSE) is (not private),'fixture audience')
    titles=('Block heels','Strap heels')
    if name=='board_keep':
        def rename(row):
            for i,o in enumerate(row['options']):o['items'][0]['title']=titles[i%2]
        b=boards.update(b['id'],b['version'],rename)
        args=dict(board_id=b['id'],item='heels')
    else:
        for title in titles:second(b,title=title)
        args=dict(board_id=b['id'],into='heels')
    ctx=voice_identity.VoiceContext('fake-ha','fake-satellite',name,'generation',level='named',member_id='mom',paired=True,recognized_this_turn=True)
    seen=[];results=[]
    def llm(prompt,*unused,**kwargs):
        seen.append(prompt)
        if len(seen)==1:return dict(message='',tool_calls=[dict(name=name,arguments=args)])
        results.extend(json.loads(m.group(1)) for m in re.finditer(r'Tool Result: (.*)',prompt))
        check(results[-1]['status']=='ambiguous',results)
        candidates=results[-1]['candidates']
        check(len(candidates)>=2,candidates)
        check(all(c['title'] in titles for c in candidates),candidates)
        return dict(message='Do you mean the block heels or the strap heels?',tool_calls=[])
    with ExitStack() as stack:
        for obj,attr,value in [
            (voice_identity,'context',ctx),(voice_identity.VoiceContext,'actor',MOM),(voice_identity.VoiceContext,'member',MOM),
            (voice_identity,'intercept',None),(voice_identity,'expects_reply',False),
            (voice_fingerprint,'consume',None),(voice_fingerprint,'apply',ctx),(voice_setup,'intercept',None),
            (voice_approval,'intercept',None),(voice_approval,'current_readback',None),
            (voice_private,'intercept',None),(voice_conversation,'continue_conversation',False),
        ]:stack.enter_context(patch.object(obj,attr,return_value=value))
        stack.enter_context(patch.object(voice_identity,'once',side_effect=lambda c,fn:fn()))
        stack.enter_context(patch.object(main,'_answer_in_room',side_effect=lambda result,req:result))
        stack.enter_context(patch.object(agent_router,'call_gemma_with_fallback',side_effect=llm))
        held=stack.enter_context(patch.object(voice_private,'hold',return_value=voice_private.QUESTION))
        result=main.converse_ha_assist(main.ConverseRequest(text='Keep or combine the heels',voice={'satellite_id':'fake-satellite'}))
    speech=result['response']['speech']['plain']['speech']
    check(len(seen)==2 and len(results)==1,'real tool clarification reached model')
    return speech,results[0],held

def scenario_satellite_private_ambiguity_stays_private():
    from services import voice_private
    outcomes=[(name,*satellite_ambiguity(name,True)) for name in ('board_keep','board_combine')]
    for name,speech,result,held in outcomes:
        check(speech==voice_private.QUESTION,(name,speech))
        check(held.call_count==1 and 'block heels' in held.call_args.args[2],(name,held.call_args))
        check(all(c.get('board_id') for c in result['candidates']),(name,result))

def scenario_satellite_household_ambiguity_speaks():
    outcomes=[(name,*satellite_ambiguity(name,False)) for name in ('board_keep','board_combine')]
    for name,speech,result,held in outcomes:
        check(speech=='Do you mean the block heels or the strap heels?',(name,speech))
        check(not held.called,(name,'household clarification held'))
        check(all(c.get('board_id') for c in result['candidates']),(name,result))

def scenario_satellite_checks_every_board_on_every_status():
    from services import voice_private
    from test_board_copy_combine import second, restrict
    p,household=fresh();private=restrict(second(household))
    for name in ('board_keep','board_combine','board_find_more','board_view'):
        for status in ('success','ok','started','asked','board','ambiguous','error','refused','other'):
            for candidate,safe in [(household['id'],True),(private['id'],False),(None,False),('missing',False)]:
                result=dict(status=status,board_id=household['id'],project_id=p['id'],
                            candidates=[dict(title='Block heels',board_id=household['id']),dict(title='Strap heels',board_id=candidate)])
                if status=='error':result['error']='Clarify these pieces'
                gate=voice_private.SatelliteTurn(MOM);gate.before_tool(name,{})
                gate.tool_result(result)
                check(gate.safe is safe,(name,status,candidate,gate.safe))
            gate=voice_private.SatelliteTurn(MOM);gate.before_tool(name,{})
            gate.tool_result(dict(status=status,message='Block heels',candidates=[dict(title='Block heels')]))
            check(not gate.safe,(name,status,'facts with no board identity'))

def scenario_satellite_speaks_board_keep_on_household_board():
    from services import voice_private
    from test_board_copy_combine import second, restrict
    for private in (False,True):
        for name,asked in [('board_keep',False),('board_find_more',False),('board_find_more',True),('board_combine',False)]:
            p,b=fresh()
            if private:b=restrict(b)
            args = {'item':b['options'][0]['items'][0]['id']} if name=='board_keep' else (
                {'into':second(b,title='Target')['id']} if name=='board_combine' else {})
            if asked:storage.set_app_state(day_key(),6)
            actor=KID if asked and not private else MOM
            # A parent-only board's requester is a parent, so use a pending
            # request to exercise the actual 'asked' status for that audience.
            if asked and private:
                chat_actions.create_action_proposal('board_round','More options',
                    dict(board_id=b['id'],requester_id='mom'),created_by_member_id='mom',extra_allowed=frozenset({'board_round'}))
            gate=voice_private.SatelliteTurn(actor)
            gate.before_tool(name,{'board_id':b['id'],**args})
            result=tools.execute_tool(name,{'board_id':b['id'],**args},actor=actor)
            check(result['status']==('asked' if asked else 'started' if name=='board_find_more' else 'success'),result)
            gate.tool_result(result)
            check(gate.safe is (not private),(private,name,result,gate.safe))
        p,b=fresh()
        if private:b=restrict(b)
        gate=voice_private.SatelliteTurn(MOM);gate.before_tool('board_view',{})
        gate.tool_result(dict(status='board',board_id=b['id'],project_id=p['id']))
        check(gate.safe is (not private),'board status applies the same audience gate')

def shown(b, *, done=False, at=None):
    argyle=storage.ensure_argyle_member();dm=storage.get_or_create_dm(argyle['id'],'mom')
    card=boards.card(b) if not done else dict(kind='mission_done',boards=[dict(board_id=b['id'],project_id=b['project_id'],title=b['title'])])
    storage.chat_messages_table.insert(dict(id='msg'+str(time.time_ns()), channel_id=dm['id'],ts=at or time.time(),card=card,body='Options'))
    return 'channel:'+dm['id']

def scenario_find_more_appends_round_and_leaves_launch_cap_untouched():
    p,b=fresh(); before=storage.get_app_state('mission_calls:'+datetime.date.today().isoformat())
    r=post(p,b,'find_more',{'note':'other shoes'})
    check(r.status_code==200 and r.json()['status']=='started',r.text)
    m=next(m for m in storage.get_missions() if m.get('board_id')==b['id'] and m['id']!=b['mission_id'])
    records=page_lookup.for_mission(b['mission_id'])
    for record in records:storage.lookups_table.update({'mission_id':m['id']},lambda row:row['id']==record['id'])
    action=dict(action='present',title='Concert outfit',layout='options',noun='looks',slots=[dict(role='Shoes')],
                options=[dict(title='New look',items=[dict(slot=0,record=r['id'])]) for r in records],summary='Other options.')
    with patch.object(missions,'_llm',return_value=action),patch.object(missions,'_post',return_value={'id':'round-card'}) as posted:
        missions.step(storage.get_mission(m['id']))
    check(any('kid' in call.args[0].get('member_ids',[]) and call.kwargs.get('card',{}).get('kind')=='board' for call in posted.call_args_list),
          'child receives the new round card without reading a mission transcript')
    check(len(boards.get(b['id'])['rounds'])==2 and len(boards.for_project(p['id']))==1,'append on original')
    after=storage.get_app_state('mission_calls:'+datetime.date.today().isoformat())
    check((after or {}).get('launch',0)==(before or {}).get('launch',0),'launch count untouched; planner calls still counted')
    check(storage.get_app_state(day_key())==1,'round counted')

def multi(b):
    return boards.update(b['id'],b['version'],lambda row:row['slots'].append(dict(id='top',role='Top')))

def scenario_round_goal_names_shape_keeps_and_note():
    p,b=fresh(); b=multi(b);b=boards.keep(b,KID,b['options'][0]['items'][0]['id'],True,b['version'])
    goal=boards.round_goal(b,'dress options',None)
    check('an option does not need every slot' in goal and 'Shoes' in goal and 'dress options' in goal and 'Store' in goal,goal)
    check('https://store.test/final' in goal and 'Top' in goal,goal)

def scenario_round_goal_carries_earlier_answers():
    p,b=fresh()
    def answer(mid, question, text):
        storage.add_mission_step(mid,dict(kind='ask',name='question',result_json={'question':question}))
        storage.add_mission_step(mid,dict(kind='note',name='user_answer',result_json={'text':text}))
    answer(b['mission_id'],'Who and what sizes?','For a student; clothing 10, shoes 5.')
    answer(b['mission_id'],'Budget?','Under $150.')
    answer(b['mission_id'],'Unanswered question?','   ')
    mid=storage.add_mission(dict(goal='Dress options',created_by='mom',project_id=p['id'],status='done'))
    b=boards.update(b['id'],b['version'],lambda row:row['rounds'].append(dict(mission_id=mid)))
    answer(mid,'Concert date?','December 12.')
    goal=boards.round_goal(b,'more dresses')
    header='Already answered by the family (do not ask these again):'
    instruction='This is another round on an existing board: search for options now; ask only about something these answers do not cover.'
    pairs=['Q: Who and what sizes?\nA: For a student; clothing 10, shoes 5.',
           'Q: Budget?\nA: Under $150.', 'Q: Concert date?\nA: December 12.']
    check(header in goal and all(pair in goal for pair in pairs),goal)
    check(goal.index(pairs[0]) < goal.index(pairs[1]) < goal.index(pairs[2]),goal)
    check(goal.index('Each option') < goal.index(header) < goal.index('Layout:'),goal)
    check('Unanswered question?' not in goal and goal.endswith(instruction+'\nmore dresses'),goal)
    for n in range(5):answer(mid,f'Preference {n}?',str(n)*300)
    goal=boards.round_goal(b)
    block=goal.split(header,1)[1].split('\nLayout:',1)[0].strip()
    check(len(header+'\n'+block)<=1200,block)
    check('Q: Preference 1?' not in block and 'Q: Who and what sizes?' not in block,block)
    newest=[f'Q: Preference {n}?\nA: '+str(n)*300 for n in (2,3,4)]
    check(all(pair in block for pair in newest) and block.endswith(newest[-1]),block)


def scenario_round_answers_require_full_source_access_for_every_new_reader():
    from services import access
    p,b=fresh()
    storage.update_mission(b['mission_id'],dict(subject_kind='list',subject_id='l2'))
    public=storage.add_mission(dict(goal='Public options',created_by='mom',project_id=p['id'],status='done'))
    for mid,question,answer in [(b['mission_id'],'Private size?','PRIVATE_ANSWER'),(public,'Public color?','PUBLIC_ANSWER')]:
        storage.add_mission_step(mid,dict(kind='ask',name='question',result_json={'question':question}))
        storage.add_mission_step(mid,dict(kind='note',name='user_answer',result_json={'text':answer}))
    b=boards.update(b['id'],b['version'],lambda row:row['rounds'].append(dict(mission_id=public)))
    check(access.record_view('mission',storage.get_mission(b['mission_id']),MOM)==access.FULL,'source readable to requester')
    check(access.record_view('mission',storage.get_mission(b['mission_id']),DAD)!=access.FULL,'source hidden from Dad')
    out=boards.start_round(b,MOM)
    new=storage.get_mission(out['mission_id'])
    check(new['origin_kind']=='thread' and access.record_view('mission',new,DAD)==access.FULL,new)
    check('Private size?' not in new['goal'] and 'PRIVATE_ANSWER' not in new['goal'],new['goal'])
    check('Q: Public color?\nA: PUBLIC_ANSWER' in new['goal'],new['goal'])


def scenario_round_answers_require_house_readers_source_access():
    from services import access
    for parent_only in (False,True):
        p,b=fresh()
        if parent_only:
            storage.projects_table.update({'audience':'parents'},lambda row:row['id']==p['id'])
            storage.shopping_lists_table.update({'shared_with':['mom','dad','aunt']},lambda row:row['id']=='l2')
            storage.update_mission(b['mission_id'],dict(subject_kind='list',subject_id='l2'))
        else:
            # All real prospective readers can see this parents-only subject;
            # HOUSE cannot, while HOUSE_PARENT can.
            storage.members_table.update({'status':'disabled'},lambda row:row['id']=='aunt')
            storage.update_mission(b['mission_id'],dict(subject_kind='occasion',subject_id='o1'))
        source=storage.get_mission(b['mission_id'])
        prospective=dict(origin_kind='thread',origin_ref=None,created_by='mom',project_id=p['id'])
        readers=[m for m in storage.get_all_members() if access.record_visible('mission',prospective,m)]
        check(readers and all(access.record_view('mission',source,m)==access.FULL for m in readers),'real readers alone would allow copying')
        sentinel=access.HOUSE_PARENT if parent_only else access.HOUSE
        check(access.record_visible('mission',prospective,sentinel),'house reader sees new goal')
        check(access.record_view('mission',source,sentinel)!=access.FULL,'house reader cannot see source')
        if not parent_only:check(access.record_view('mission',source,access.HOUSE_PARENT)==access.FULL,'HOUSE specifically prevents copying')
        else:check(not access.record_visible('mission',prospective,access.HOUSE),'HOUSE_PARENT specifically prevents copying')
        storage.add_mission_step(source['id'],dict(kind='ask',name='question',result_json={'question':'Private sizes?'}))
        storage.add_mission_step(source['id'],dict(kind='note',name='user_answer',result_json={'text':'HOUSE_PRIVATE_ANSWER'}))
        new=storage.get_mission(boards.start_round(b,MOM)['mission_id'])
        check(access.record_visible('mission',new,sentinel),'actual launched audience includes house reader')
        check('Private sizes?' not in new['goal'] and 'HOUSE_PRIVATE_ANSWER' not in new['goal'],new['goal'])


def scenario_round_answers_use_launch_thread_subject():
    from services import access
    # A subject-bound origin narrows the new audience just as it does in launch.
    p,b=fresh();storage.update_mission(b['mission_id'],dict(subject_kind='list',subject_id='l2'))
    storage.add_mission_step(b['mission_id'],dict(kind='ask',name='question',result_json={'question':'Size?'}))
    storage.add_mission_step(b['mission_id'],dict(kind='note',name='user_answer',result_json={'text':'MOM_ONLY'}))
    tid=storage.add_thread(dict(title='Scoped',project_id=p['id'],owner_member_id='mom',created_by='mom',
                               subject_kind='list',subject_id='l2',state='open',next_action='Choose'))
    b=boards.update(b['id'],b['version'],lambda row:row.update(thread_id=tid))
    new=storage.get_mission(boards.start_round(b,MOM)['mission_id'])
    check(access.record_view('mission',new,DAD) is None,'thread subject restricts new mission too')
    check('Q: Size?\nA: MOM_ONLY' in new['goal'],new['goal'])


def scenario_copied_round_rechecks_current_source_access():
    from services import access
    p,b=fresh()
    storage.add_mission_step(b['mission_id'],dict(kind='ask',name='question',result_json={'question':'Original?'}))
    storage.add_mission_step(b['mission_id'],dict(kind='note',name='user_answer',result_json={'text':'OLD_PRIVATE_TEXT'}))
    copied=boards.copy_to_private(b,MOM)
    tid=storage.add_thread(dict(title='Copied thread',project_id=copied['project_id'],owner_member_id='mom',
                               created_by='mom',subject_kind='list',subject_id='l2',state='open',next_action='Choose'))
    copied=boards.update(copied['id'],copied['version'],lambda row:row.update(thread_id=tid))
    with access.batch():
        check(access.record_view('mission',storage.get_mission(b['mission_id']),MOM)==access.FULL,'visible before change')
        storage.update_mission(b['mission_id'],dict(subject_kind='list',subject_id='l2'))
        storage.shopping_lists_table.update({'shared_with':['dad']},lambda row:row['id']=='l2')
        storage.add_mission_step(b['mission_id'],dict(kind='ask',name='question',result_json={'question':'Later?'}))
        storage.add_mission_step(b['mission_id'],dict(kind='note',name='user_answer',result_json={'text':'NEW_PRIVATE_TEXT'}))
        new=storage.get_mission(boards.start_round(copied,MOM)['mission_id'])
    check(boards.can_see(boards.get(copied['id']),MOM),'copied board remains readable')
    check(access.record_view('mission',storage.get_mission(b['mission_id']),MOM)==access.KEEPER,'keeper is not full')
    check(access.record_view('mission',new,MOM)==access.KEEPER,'new keeper can still read the goal')
    check('OLD_PRIVATE_TEXT' not in new['goal'] and 'NEW_PRIVATE_TEXT' not in new['goal'],new['goal'])


def scenario_round_goal_truncates_newest_answer_and_uses_neutral_without_pairs():
    p,b=fresh();mid=b['mission_id'];heading='Already answered by the family (do not ask these again):'
    for question,answer in [('Old?','OLDER_ANSWER'),('Photo sizes?','PHOTO_ANSWER '+('x'*2000))]:
        storage.add_mission_step(mid,dict(kind='ask',name='question',result_json={'question':question}))
        storage.add_mission_step(mid,dict(kind='note',name='user_answer',result_json={'text':answer}))
    goal=boards.round_goal(b)
    check(heading in goal and 'Q: Photo sizes?\nA: PHOTO_ANSWER' in goal and 'OLDER_ANSWER' not in goal,goal)
    block=heading+goal.split(heading,1)[1].split('\nLayout:',1)[0]
    check(len(block)<=1200 and block.endswith('…'),block)
    p,b=fresh();goal=boards.round_goal(b,'more options')
    neutral='This is another round on an existing board: search for options now.'
    check(heading not in goal and goal.endswith(neutral+'\nmore options') and 'these answers' not in goal,goal)


def scenario_round_goal_other_asks_reset_pending_question():
    for name in ('handoff','release','verify'):
        p,b=fresh();mid=b['mission_id']
        storage.add_mission_step(mid,dict(kind='ask',name='question',result_json={'question':'Unanswered sizes?'}))
        storage.add_mission_step(mid,dict(kind='ask',name=name,result_json={'question':'May I continue?'}))
        storage.add_mission_step(mid,dict(kind='note',name='user_answer',result_json={'text':'UNRELATED_YES'}))
        goal=boards.round_goal(b)
        check('Unanswered sizes?' not in goal and 'UNRELATED_YES' not in goal,goal)
        check('Already answered' not in goal and 'these answers' not in goal,goal)


def scenario_missing_title_hint_never_falls_back_and_lists_safe_titles():
    from test_board_copy_combine import second,restrict
    for name in ('board_view','board_find_more','board_keep','board_combine'):
        p,b=fresh();key=shown(b)
        other=second(b,title='Summer camps')
        hidden=restrict(second(b,title='HIDDEN_TITLE'))
        # A group member cannot see this board, so it must not appear in clarification.
        dm=storage.get_channel(key[len('channel:'):])
        storage.chat_channels_table.update({'member_ids':dm['member_ids']+['kid']},lambda row:row['id']==dm['id'])
        before=len(storage.get_missions());version=boards.get(b['id'])['version']
        out=tools.execute_tool(name,{'board':'no matching winter coats','item':'shoes','into':other['id']},actor=MOM,focus_key=key)
        check(out['status']=='error' and 'which' in out.get('message','').lower(),(name,out))
        check(b['title'] in out['message'] and other['title'] in out['message'] and hidden['title'] not in out['message'],out)
        check(len(storage.get_missions())==before and boards.get(b['id'])['version']==version,'no fallback effects')
        check(all(c.get('board_id') for c in out.get('candidates',[])),'voice can check every named board')
        try:resolved=boards.for_conversation(key,MOM,hint='missing title')[0]
        except ValueError:pass
        else:check(resolved is None,'resolver itself must stop zero-match fallback')
    for n in range(8):second(b,title=f'Visible board {n}')
    out=tools.execute_tool('board_view',{'board':'nonexistent title'},actor=MOM,focus_key=key)
    check(len(out.get('candidates',[]))==6,out)


def scenario_filler_hint_uses_card_or_focus_but_real_missing_title_errors():
    p,b=fresh();key=shown(b)
    for hint in ('this board','THAT the current board','these one my our','!!! …','___',''):
        out=tools.execute_tool('board_view',{'board':hint},actor=MOM,focus_key=key)
        check(out['status']=='success' and out['board_id']==b['id'],(hint,out))
    out=tools.execute_tool('board_view',{'board':'this Concert outfit board'},actor=MOM,focus_key=key)
    check(out['status']=='success' and out['board_id']==b['id'],out)
    before=len(storage.get_missions())
    out=tools.execute_tool('board_find_more',{'board':'band concert'},actor=MOM,focus_key=key)
    check(out['status']=='error' and 'which' in out['message'].lower() and len(storage.get_missions())==before,out)
    out=tools.execute_tool('board_find_more',{'board':'this board'},actor=MOM,focus_key=key)
    check(out['status']=='started' and out['board_id']==b['id'],out)
    storage.chat_messages_table.truncate()
    tid=boards.get(b['id'])['thread_id'];triage.set_focus(key,'thread',tid,b['title'])
    check(boards.for_conversation(key,MOM,hint='our current board')[0]['id']==b['id'],'filler keeps focus fallback too')


def scenario_find_more_by_board_title_with_no_card():
    from test_board_copy_combine import second
    p,b=fresh()
    b=boards.update(b['id'],b['version'],lambda row:row.update(title='Band concert outfit'))
    other=second(b,title='Spring concert outfit')
    dm=storage.get_or_create_dm(storage.ensure_argyle_member()['id'],'mom');key='channel:'+dm['id']
    out=tools.execute_tool('board_find_more',{'board':'band concert'},actor=MOM,focus_key=key)
    check(out['status']=='started' and storage.get_mission(out['mission_id'])['board_id']==b['id'],out)
    before=len(storage.get_missions())
    out=tools.execute_tool('board_find_more',{'board':'concert outfit'},actor=MOM,focus_key=key)
    check(out['status']=='error' and len(storage.get_missions())==before,out)
    shown(other)
    out=tools.execute_tool('board_find_more',{'board':'concert outfit'},actor=MOM,focus_key=key)
    check(out['status']=='started' and out['board_id']==other['id'],out)


def scenario_board_tools_accept_title_hint_and_explicit_id_wins():
    from test_board_copy_combine import second
    for name in ('board_view','board_find_more','board_keep','board_combine'):
        p,b=fresh();b=boards.update(b['id'],b['version'],lambda row:row.update(title='Band concert outfit'))
        other=second(b,title='Spring concert outfit')
        schema=tools.TOOL_SCHEMAS[name]['properties']
        check(schema.get('board',{}).get('description')=='title words of the board when the person names one',schema)
        args={'board':'band concert'}
        if name=='board_keep':args['item']=b['options'][0]['items'][0]['id']
        if name=='board_combine':args['into']=other['id']
        out=tools.execute_tool(name,args,actor=MOM)
        check(out['status'] in ('success','started'),(name,out))
        if name=='board_combine':check(boards.get(b['id']) is None and out['board_id']==other['id'],out)
        else:check(out['board_id']==b['id'],out)
    p,b=fresh();other=second(b,title='Named other board')
    out=tools.execute_tool('board_view',{'board_id':b['id'],'board':'named other'},actor=MOM)
    check(out['board_id']==b['id'],out)


def scenario_search_footer_dedupes_missions_and_orders_finds():
    p,b=fresh();storage.finds_table.truncate()
    mid=storage.add_mission(dict(goal='More',created_by='mom',project_id=p['id'],status='done'))
    b=boards.update(b['id'],b['version'],lambda row:row['rounds'].extend([
        dict(mission_id=b['mission_id']),dict(mission_id=mid)]))
    storage.finds_table.insert(dict(id='find-late',mission_id=b['mission_id'],at=20,suggestions_html='<p>late</p>'))
    check(boards.view(b,MOM)['search_footers']==['<p>late</p>'],'one mission find is shown once')
    storage.finds_table.insert(dict(id='find-early',mission_id=mid,at=10,suggestions_html='<p>early</p>'))
    storage.finds_table.insert(dict(id='find-first',mission_id=b['mission_id'],at=15,suggestions_html='<p>first</p>'))
    storage.finds_table.insert(dict(id='find-late',mission_id=mid,at=5,suggestions_html='<p>duplicate</p>'))
    check(boards.view(b,MOM)['search_footers']==['<p>first</p>','<p>late</p>','<p>early</p>'],'round then find order')


def scenario_search_states_each_reachable():
    p,b=fresh();check(boards.search_state(b,KID)['state']=='room','room')
    storage.set_app_state(day_key(),6)
    check(boards.search_state(b,KID)['state']=='over_child','child')
    check(boards.search_state(b,MOM)['state']=='over_adult','adult')
    try:boards.start_round(b,MOM)
    except ValueError:pass
    else:raise AssertionError('confirm required')
    check(boards.start_round(b,KID)['status']=='asked','asked')
    check(boards.search_state(boards.get(b['id']),KID)['state']=='asked','pending')
    out=boards.start_round(boards.get(b['id']),MOM,over_limit=True)
    check(out['status']=='started' and boards.search_state(boards.get(b['id']),KID)['state']=='live',out)
    SETTINGS['missions_enabled']=False
    parent=boards.search_state(b,MOM);child=boards.search_state(b,KID)
    check(parent['state']=='off' and parent['link']=='work?tab=projects#missions-settings' and parent['note']==boards.C.SEARCH_OFF,parent)
    check(child['note']==boards.C.SEARCH_OFF and child['link'] is None,child)

def scenario_ask_a_parent_is_one_proposal_and_one_round():
    p,b=fresh();storage.set_app_state(day_key(),6)
    first=post(p,b,'find_more',{'note':'dress options'});check(first.status_code==200,first.text)
    b=boards.get(b['id']);second=post(p,b,'find_more',{})
    check(second.status_code==200 and len(storage.agent_action_proposals_table.all())==1,second.text)
    prop=storage.agent_action_proposals_table.all()[0]
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda actor:chat_actions.act_on_proposal(prop['id'],'approve',actor),(MOM,DAD)))
    launched=[m for m in storage.get_missions() if m.get('board_id')==b['id']]
    check(len(launched)==1 and storage.get_app_state(day_key())==7,(launched,results))
    check(chat_actions.build_card(prop['id'],'board_round',prop['summary'],'proposed')['actions'][1]['label']=='Not now','copy')

def scenario_stale_kept_item_rechecked_once():
    p,b=fresh();b=multi(b);iid=b['options'][0]['items'][0]['id'];b=boards.keep(b,KID,iid,True,b['version'])
    b=boards.update(b['id'],b['version'],lambda row:boards._items(row)[iid].update(facts=[dict(label='Sizes',value='6 to 11',source='search')]))
    lid=boards._items(b)[iid]['lookup_id'];storage.lookups_table.update({'fetched_at':time.time()-90000,'find_id':'find-source',
        'facts':[dict(key='sizes',label='Sizes',value='6 to 11',source='search')]},lambda r:r['id']==lid)
    old=page_lookup.get(lid)
    def lookup(*args,**kw):
        record={**old,'id':'lk_9999999999','price':42,'fetched_at':time.time(),'find_id':None,
                'facts':[dict(key='availability',label='Availability',value='In stock',source='page')]}
        storage.lookups_table.insert(record);return {'status':'ok','lookup':{'lookup':record['id']}}
    with patch.object(page_lookup,'look_up_page',side_effect=lookup) as call:
        boards.start_round(b,KID)
    check(call.call_count==1,'one check per lookup')
    check(boards._items(boards.get(b['id']))[iid]['price']['amount']==42,'tray refreshed')
    check(boards._items(boards.get(b['id']))[iid]['facts'][0]['source']=='search','unrechecked fact keeps its source')
    check(page_lookup.get(lid)['find_id']=='find-source','search ancestry survives a price recheck')

def scenario_kept_page_cache_is_reused_without_network_and_without_db_lock():
    p,b=fresh();b=multi(b);iid=b['options'][0]['items'][0]['id'];b=boards.keep(b,KID,iid,True,b['version'])
    lid=boards._items(b)[iid]['lookup_id'];record=page_lookup.get(lid)
    storage.lookups_table.update({'fetched_at':time.time()-90000},lambda r:r['id']==lid)
    with storage.db_lock:
        page_lookup.cache_page(record['mission_id'],[record['final_url']],dict(final_url=record['final_url'],at=time.time(),
            data={'price':35,'currency':'USD','available':True},text='',values={}))
    with patch.object(page_lookup,'look_up_page',side_effect=AssertionError('cached page must be reused')):
        boards.start_round(b,MOM)
    check(boards._items(boards.get(b['id']))[iid]['price']['amount']==35,'cached price refreshed')

def scenario_round_page_check_does_not_hold_db_lock_and_racing_keep_is_stale():
    import threading
    p,b=fresh();b=multi(b);iid=b['options'][0]['items'][0]['id'];b=boards.keep(b,KID,iid,True,b['version'])
    lid=boards._items(b)[iid]['lookup_id'];storage.lookups_table.update({'fetched_at':time.time()-90000},lambda r:r['id']==lid)
    def lookup(*args,**kwargs):
        done=threading.Event()
        def answer():
            boards.keep(b,KID,b['options'][1]['items'][0]['id'],True,b['version']);done.set()
        thread=threading.Thread(target=answer);thread.start()
        check(done.wait(3),'page check held db_lock');thread.join()
        return {'status':'error','note':'not available'}
    with patch.object(page_lookup,'look_up_page',side_effect=lookup):
        try:boards.start_round(b,MOM)
        except boards.Stale:pass
        else:raise AssertionError('changed tray must be re-read before launch')
    check(not any(m.get('board_id')==b['id'] for m in storage.get_missions()),'no round for stale tray')

def scenario_find_other_options_same_in_argyle_dm_and_project_thread():
    for focused in (False,True):
        p,b=fresh();key=shown(b)
        if focused:
            tid=storage.add_thread(dict(title='Concert',project_id=p['id'],created_by='mom',owner_member_id='mom',state='open',next_action='Choose'))
            b=boards.update(b['id'],b['version'],lambda row:row.update(thread_id=tid));triage.set_focus(key,'thread',tid,'Concert')
        before=len(storage.get_missions())
        out,seen=_route('find other options',[{'tool_calls':[{'name':'board_find_more','arguments':{'note':'find other options'}}],'message':''},
                                            {'tool_calls':[],'message':'Finding more.'}],acting_member=MOM,focus_key=key)
        check(out['status']=='success' and len(boards.for_project(p['id']))==1,(out,seen))
        check(len(storage.get_missions())==before+1,'one round mission, no unrelated mission')
        check(sum(m.get('board_id')==b['id'] for m in storage.get_missions())==1,'round bound to board')

def scenario_for_conversation_order_hint_then_newest_card_then_focus():
    p,b=fresh();key=shown(b,done=True)
    other=copy.deepcopy(b);other.pop('id');other=boards.create(other)
    other=boards.update(other['id'],other['version'],lambda row:row.update(title='Summer camps'))
    check(boards.for_conversation(key,MOM,'summer camps')[0]['id']==other['id'],'hint')
    check(boards.for_conversation(key,MOM)[0]['id']==b['id'],'done card without focus')
    shown(other);check(boards.for_conversation(key,MOM)[0]['id']==other['id'],'newest card')
    storage.chat_messages_table.truncate()
    tid=storage.add_thread(dict(title='Concert',project_id=p['id'],owner_member_id='mom',created_by='mom',state='open',next_action='Choose'))
    b=boards.update(b['id'],b['version'],lambda row:row.update(thread_id=tid));triage.set_focus(key,'thread',tid,'Concert')
    check(boards.for_conversation(key,MOM)[0]['id']==b['id'],'focus fallback')
    value=storage.get_app_state(triage.FOCUS_KEY);value[key]['set_at']-=90000;storage.set_app_state(triage.FOCUS_KEY,value)
    check(boards.for_conversation(key,MOM)==(None,None),'expired focus')

def scenario_start_mission_for_with_recent_board_points_to_find_more_unless_new_goal():
    for key_type in ('dm','thread'):
        p,b=fresh();key=shown(b)
        if key_type=='thread':
            tid=storage.add_thread(dict(title='Concert',project_id=p['id'],owner_member_id='mom',created_by='mom',state='open',next_action='Choose'))
            boards.update(b['id'],b['version'],lambda row:row.update(thread_id=tid));triage.set_focus(key,'thread',tid,'Concert')
        out=tools.execute_tool('start_mission_for',{'goal':'other options'},actor=MOM,focus_key=key)
        check(out['status']=='board' and out['board_id']==b['id'],out)
        SETTINGS['mission_cap_launch']=20
        with patch.object(missions,'launch',return_value={'status':'launched','mission_id':'new'}) as launch:
            out=tools.execute_tool('start_mission_for',{'goal':'new goal','new_goal':True},actor=MOM,focus_key=key)
            check(launch.called and out['status']=='success',out)
        storage.chat_messages_table.update({'ts':time.time()-8*86400});triage.clear_focus(key)
        with patch.object(missions,'launch',return_value={'status':'launched','mission_id':'new'}) as launch:
            tools.execute_tool('start_mission_for',{'goal':'old board'},actor=MOM,focus_key=key)
            check(launch.called,'8-day-old card does not guard')

def scenario_router_context_line_names_the_chat_board():
    p,b=fresh();key=shown(b)
    out,seen=_route('what is here',[dict(tool_calls=[],message='Your board.')],acting_member=MOM,focus_key=key)
    check('Board in this chat: "Concert outfit" (3 looks).' in seen['systems'][0],seen['systems'][0])

def scenario_board_keep_tool_matches_title_words_and_lists_ambiguity():
    p,b=fresh();key=shown(b)
    out=tools.execute_tool('board_keep',{'item':'shoes'},actor=KID,focus_key=key)
    check(len(out.get('candidates',[]))==3,out)
    iid=b['options'][0]['items'][0]['id']
    out=tools.execute_tool('board_keep',{'board_id':b['id'],'item':iid},actor=KID,focus_key=None)
    check(out['status']=='success' and boards.get(b['id'])['shortlist']==[iid],out)

def scenario_more_like_this_uses_anchor_items():
    p,b=fresh();oid=b['options'][0]['id']
    goal=boards.round_goal(b,'cheaper',oid)
    check('Style anchor' in goal and b['options'][0]['items'][0]['url'] in goal and 'cheaper' in goal,goal)

def scenario_dress_round_with_kept_skirt_builds_dress_looks_without_skirt():
    from test_mission_present import mixed_present
    mid,p,a=mixed_present();fields,note=boards.build_from_present(a,storage.get_mission(mid),last_attempt=True)
    check(not note,note);b=boards.create(fields)
    b=boards.keep(b,MOM,b['options'][3]['items'][1]['id'],True,b['version'])
    a['options']=a['options'][:3]
    fields,note=boards.build_from_present(a,storage.get_mission(mid),b)
    check(not note and all(len(o['items'])==3 for o in fields['options']),(fields,note))

def scenario_round_goal_says_option_needs_not_fill_every_slot():
    p,b=fresh()
    check('Each option is a complete outfit built from the pieces that go with it; an option does not need every slot on the board.' in boards.round_goal(b),boards.round_goal(b))
    check('Board slots: Shoes.' in boards.round_goal(b),'role list remains explicit even when covered')

def month_board():
    p,b=fresh();SETTINGS.update(web_research_cap=1,web_research_enabled=True,llm_provider='openai',llm_openai_api_key='fake')
    storage.set_app_state('web_research_calls',{});web._month_count(bump=True)
    return p,b

def scenario_parent_over_month_gets_over_adult_month_label():
    p,b=month_board();storage.set_app_state(day_key(),6)
    state=boards.search_state(b,MOM)
    check(state['state']=='over_adult' and state['reason']=='month' and state['label']==boards.C.SEARCH_LABEL_MONTH,state)
    check(state['note'] is None and state['link'] is None,state)
    try:boards.start_round(b,MOM)
    except ValueError as e:check(str(e)==boards.C.FIND_MORE_CONFIRM_MONTH,str(e))
    else:raise AssertionError('month confirmation required')

def round_find(mid):
    import json
    from pathlib import Path
    from services import find_search
    data=json.loads((Path(__file__).parent/'fixtures/find/openai_sample.json').read_text(encoding='utf-8'))
    action=dict(action='find_options',what='Springfield camps',facts=['ages'],count=3)
    with patch.object(missions,'_llm',return_value=action),patch.object(find_search,'_grounded',return_value=data),patch.object(web.budget_guard,'charge'),patch.object(page_lookup,'read_page',side_effect=ValueError('blocked')):
        missions.step(storage.get_mission(mid))
    steps=storage.get_mission_steps(mid)
    result=next(s['result_json'] for s in steps if s['name']=='find_options')
    check(result['status']=='ok' and result['records'],result)

def scenario_confirmed_round_runs_past_month_cap():
    p,b=month_board();out=boards.start_round(b,MOM,over_limit=True);mid=out['mission_id']
    check(storage.get_mission(mid).get('month_over_ok') is True,'durable round exception')
    round_find(mid);check(web._month_count()==2,'over-cap search counted')

def scenario_child_over_month_gets_over_child():
    p,b=month_board();state=boards.search_state(b,KID)
    check(state['state']=='over_child' and state['reason']=='month' and state['label']==boards.C.SEARCH_LABELS['over_child'],state)

def scenario_approved_child_round_runs_past_month_cap():
    p,b=month_board();out=boards.start_round(b,KID);check(out['status']=='asked',out)
    proposal=storage.agent_action_proposals_table.all()[0]
    approved=chat_actions.act_on_proposal(proposal['id'],'approve',MOM)
    chat_actions.act_on_proposal(proposal['id'],'approve',MOM)
    rounds=[m for m in storage.get_missions() if m.get('board_id')==b['id']]
    check(len(rounds)==1,(approved,rounds));round_find(rounds[0]['id'])
    check(web._month_count()==2,'only round find charged')
    check(web.research('A separate uncached question',api_key='fake')['status']=='capped','ordinary research still refuses')

def scenario_missions_off_is_off_with_note_for_child_and_link_for_parent():
    p,b=fresh();SETTINGS['missions_enabled']=False
    parent=boards.search_state(b,MOM);child=boards.search_state(b,KID)
    check(parent['state']==child['state']=='off' and parent['note']==child['note']==boards.C.SEARCH_OFF,(parent,child))
    check(parent['link']=='work?tab=projects#missions-settings' and child['link'] is None,(parent,child))
    SETTINGS['missions_enabled']=True
    with patch.object(model_pools,'api_key_for_pool',return_value=''):
        state=boards.search_state(b,MOM)
    from services import settings_registry
    entry=settings_registry.owner('llm_gemini_paid_api_key')
    check(state['state']=='off' and state['note']==boards.C.SEARCH_OFF and state['link']==entry['page']+'#'+entry['anchor'],state)

if __name__=='__main__':
    failed=0
    with patch.object(model_pools,'api_key_for_pool',return_value='fake'), \
         patch.object(ha_api,'get_states',return_value=[]),patch.object(ha_api,'get_entity_registry',return_value=[]), \
         patch.object(ha_api,'get_area_map',return_value=[]),patch.object(ha_api,'get_device_registry',return_value=[]), \
         patch.object(ha_api,'get_exposed',return_value={}),patch.object(page_lookup.requests,'get',side_effect=AssertionError('unexpected network')):
        for name,fn in list(globals().items()):
            if name.startswith('scenario_'):
                try:fn();print('PASS',name)
                except Exception:failed+=1;print('FAIL',name);traceback.print_exc()
    raise SystemExit(bool(failed))
