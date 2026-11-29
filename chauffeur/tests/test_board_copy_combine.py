"""Copy ancestry, atomic combine and hand-ticked purchases, entirely offline."""
import copy
import os
import traceback
from unittest.mock import patch
from harness import check
from services import boards, storage, projects, deletion, missions, agent_tools_v2 as tools, boards_contract as C, page_lookup
from test_board_routes import fresh, url, CLIENT, HEADERS
from test_board_answers import post
from test_subjects import MOM, KID, AUNT

def second(b, **extra):
    fields=copy.deepcopy(b);fields.update(card_messages=[]);fields.update(extra)
    for option in fields['options']:
        option['id']=os.urandom(16).hex()
        for item in option['items']:item['id']=os.urandom(16).hex()
    return boards.create(fields)

def cache(b, name='lk_0000000000.jpg'):
    os.makedirs(boards.image_dir(b['id']),exist_ok=True)
    path=os.path.join(boards.image_dir(b['id']),name)
    with open(path,'wb') as f:f.write(b'cached photo')
    return path

def attach_card(board, mid, who='kid', card=None):
    argyle=storage.ensure_argyle_member(); channel=storage.get_or_create_dm(who,argyle['id'])
    storage.add_chat_message(dict(id=mid,channel_id=channel['id'],sender_id=argyle['id'],ts=1,
                                  body='Board-derived words',card=card or boards.card(board)))
    return boards.update(board['id'],board['version'],lambda row:row.setdefault('card_messages',[]).append(mid))

def restrict(board):
    mid=storage.add_mission(dict(goal='Secret',created_by='mom',project_id=board['project_id'],
                                subject_kind='occasion',subject_id='o1',status='done'))
    return boards.update(board['id'],board['version'],lambda row:row.update(mission_id=mid,rounds=[dict(mission_id=mid,started_at=1)]))

def scenario_combine_refuses_different_audience():
    for reverse in (False,True):
        p,public=fresh(); hidden=restrict(second(public,title='Hidden surprise'))
        target,source=(public,hidden) if reverse else (hidden,public)
        check(not boards.view(target,MOM)['combine_with'] and not boards.view(source,MOM)['combine_with'],'no unusable control')
        before=copy.deepcopy(boards.for_project(p['id']))
        response=post(p,target,'combine',dict(source_id=source['id'],source_version=source['version']),'mom')
        check(response.status_code==403 and 'board' not in response.json(),response.text)
        check(boards.for_project(p['id'])==before,'no side effects on refusal')
        result=tools.execute_tool('board_combine',dict(board_id=source['id'],into=target['id']),actor=MOM)
        check(not result.get('candidates') and boards.get(source['id']),'tool never offers an incompatible audience')

def scenario_card_rewrite_never_reaches_a_reader_who_cannot_see():
    p,target=fresh(); source=second(target)
    source=attach_card(source,'child-card'); target=attach_card(target,'parent-card','mom')
    combined=boards.combine(target,source,MOM,target['version'],source['version'])['board']
    # Audience edits need not increment the board version. Both old and new
    # references must be rechecked against every reader when refreshed.
    storage.update_mission(combined['mission_id'],dict(subject_kind='occasion',subject_id='o1',subject_rev=1))
    boards.refresh_cards(combined)
    msg=storage.get_chat_message('child-card')
    check(msg['body']=='This board is no longer available.' and msg.get('card') is None,msg)
    check(storage.get_chat_message('parent-card')['card']['board_id']==target['id'],'parent keeps access')
    # Even the parent DM can include an excluded reader; checking only its
    # nominal addressee is insufficient.
    msg=storage.get_chat_message('parent-card'); channel=storage.get_channel(msg['channel_id'])
    storage.chat_channels_table.update({'member_ids':channel['member_ids']+['kid']},lambda row:row['id']==channel['id'])
    boards.refresh_cards(combined)
    check(storage.get_chat_message('parent-card').get('card') is None,'all channel readers checked')

def scenario_copy_combine_buy_revalidate_inside_the_write():
    for action in ('copy','combine_target','combine_source','buy'):
        p,b=fresh(); source=second(b); original=boards.update
        private=projects.create(dict(title='Private',goal='Private',done_when='Done',audience='private'),AUNT)['project']
        victim=source if action=='combine_source' else b
        def revoke(bid,version,change):
            storage.update_mission(victim['mission_id'],dict(subject_kind='project' if action=='buy' else 'occasion',
                subject_id=private['id'] if action=='buy' else 'o1',subject_rev=1))
            return original(bid,version,change)
        # Give the source its own mission so each Combine check is exercised.
        if action=='combine_source':
            mid=storage.add_mission(dict(goal='Other',created_by='mom',project_id=p['id']))
            source=boards.update(source['id'],source['version'],lambda row:row.update(mission_id=mid,rounds=[dict(mission_id=mid)]))
            victim=source
        before=copy.deepcopy(boards.for_project(p['id'])); project_count=len(storage.projects_table.all())
        body=dict(source_id=source['id'],source_version=source['version']) if action.startswith('combine') else dict(option_id=b['options'][0]['id'])
        with patch.object(boards,'update',side_effect=revoke):
            response=post(p,b,'combine' if action.startswith('combine') else action,body,'mom' if action=='buy' else 'kid')
        check(response.status_code==404 and 'board' not in response.json(),(action,response.text))
        check(boards.for_project(p['id'])==before and len(storage.projects_table.all())==project_count,'no snapshot or move')
        check(not storage.get_project(p['id'])['steps'],'no checklist')

def scenario_chained_combine_keeps_every_card_current():
    p,a=fresh(); a=attach_card(a,'a-card'); b=second(a,title='Second'); b=attach_card(b,'b-card')
    b=boards.combine(b,a,KID,b['version'],a['version'])['board']
    iid=b['options'][0]['items'][0]['id']; b=boards.keep(b,KID,iid,True,b['version'])
    check(storage.get_chat_message('a-card')['card']['kept']==1,'source card refreshed on keep')
    check(storage.get_chat_message('a-card')['card']['note']==C.COMBINED_INTO.format(title=b['title']),'note survives keep')
    fields=copy.deepcopy(b); fields['options']=fields['options'][:2]
    b=boards.append_round(b['id'],fields,storage.get_mission(b['mission_id']))
    check('more' not in (storage.get_chat_message('a-card')['card']['note'] or ''),'combined note survives round')
    c=second(b,title='Final'); c=boards.combine(c,b,KID,c['version'],b['version'])['board']
    for mid in ('a-card','b-card'):
        shown=storage.get_chat_message(mid)['card']
        check(shown['board_id']==c['id'] and shown['note']==C.COMBINED_INTO.format(title='Final'),shown)

def scenario_combined_mission_done_card_points_to_target():
    p,target=fresh(); source=second(target)
    mid=storage.add_mission(dict(goal='Options',created_by='mom',project_id=p['id'],status='done',board_id=source['id'],
                                summary='Finished',plan={'state':'done','stages':[]}))
    storage.add_mission_step(mid,dict(kind='llm',name='present',result_json={'board_id':source['id']}))
    # Run delivery to prove done cards enter the tracked references.
    def post_card(dm,argyle,body,card=None):
        return storage.add_chat_message(dict(id='done-source-card',channel_id=dm['id'],ts=1,body=body,card=card))
    with patch.object(missions,'_post',side_effect=post_card): missions._dm_person(storage.get_mission(mid),'Finished')
    source=boards.get(source['id'])
    check(source.get('card_messages'),'done message tracked')
    boards.combine(target,source,MOM,target['version'],source['version'])
    stored=storage.get_chat_message('done-source-card')['card']; rebuilt=missions._done_card(storage.get_mission(mid))
    check(stored['kind']=='mission_done' and stored['mission_id']==mid and stored['summary']=='Finished',stored)
    check(stored['boards']==rebuilt['boards'] and stored['boards'][0]['board_id']==target['id'],(stored,rebuilt))
    check(storage.get_mission_steps(mid)[0]['result_json']['board_id']==target['id'],'present reference repointed')
    # Legacy step ids may survive a partial upgrade; the mission binding wins.
    storage.update_mission_step(storage.get_mission_steps(mid)[0]['id'],{'result_json':{'board_id':source['id']}})
    check(missions._done_card(storage.get_mission(mid))['boards']==rebuilt['boards'],'missing step id resolves via mission')
    # One envelope can already reference both sides; refresh it only after
    # merging the per-message metadata, without an intermediate dead link.
    p,target=fresh(); source=second(target)
    card=dict(kind='mission_done',mission_id=source['mission_id'],summary='Shared envelope',drafts=[],open=[],
              boards=[dict(board_id=b['id'],project_id=p['id'],title=b['title']) for b in (target,source)])
    target=attach_card(target,'shared-done','mom',card)
    source=boards.update(source['id'],source['version'],lambda row:row.update(card_messages=['shared-done']))
    boards.combine(target,source,MOM,target['version'],source['version'])
    card=storage.get_chat_message('shared-done')['card']
    check(card['kind']=='mission_done' and card['summary']=='Shared envelope' and len(card['boards'])==1,card)
    check(card['boards'][0]['board_id']==target['id'],card)

def scenario_copy_is_private_project_with_tray_and_no_mission():
    p,b=fresh(); iid=b['options'][0]['items'][0]['id']
    b=boards.keep(b,KID,iid,True,b['version']);b=boards.react(b,KID,b['options'][0]['id'],'like',b['version']);cache(b)
    before=len(storage.get_missions());r=post(p,b,'copy',{})
    check(r.status_code==200,r.text);out=r.json()['board'];new=boards.get(out['id']);project=storage.get_project(out['project_id'])
    check(project['audience']=='private' and project['owner_member_id']=='kid' and projects.can_see(project,MOM),project)
    check(new['shortlist']==b['shortlist'] and new['reactions']==b['reactions'] and new['rounds']==b['rounds'],new)
    check(new['thread_id'] is None and len(storage.get_missions())==before,'no search')
    check(out['copied_from']==dict(board_id=b['id'],project_id=p['id'],title=b['title']),out)
    check(os.path.isfile(os.path.join(boards.image_dir(new['id']),'lk_0000000000.jpg')),'copied photos')
    check(not out['can']['copy'],'private copy cannot be copied')

def scenario_copy_survives_source_project_delete():
    p,b=fresh();cache(b)
    storage.finds_table.insert(dict(id='find',mission_id=b['mission_id'],project_id=p['id'],suggestions_html='footer',at=1))
    copied=boards.copy_to_private(b,KID)
    deletion.delete('project',p['id']);deletion.maintain()
    check(boards.get(copied['id']) and all(page_lookup.get(lid) for lid in boards.lookup_ids(copied)),'lookups survive')
    out=boards.view(boards.get(copied['id']),KID)
    check(out['search_footers']==['footer'] and out['copied_from']==dict(board_id=None,project_id=None,title=b['title']),out)
    check(os.path.isfile(os.path.join(boards.image_dir(copied['id']),'lk_0000000000.jpg')),'cache survives')
    check(CLIENT.get(url(p,b),headers=HEADERS['kid']).status_code==404,'source gone')

def scenario_copy_stays_visible_when_source_audience_changes():
    p,b=fresh();copied=boards.copy_to_private(b,AUNT)
    HEADERS['aunt']={'X-Member-Token':storage.create_member_token('aunt',proof='password',minted_on='personal')}
    result=projects.update(p['id'],{'audience':'private'},MOM);check(result['status']=='success',result)
    check(not boards.can_see(boards.get(b['id']),AUNT),'source is now hidden')
    project=storage.get_project(copied['project_id'])
    response=CLIENT.get(url(project,copied),headers=HEADERS['aunt'])
    check(response.status_code==200,response.text)
    check(response.json()['copied_from']==dict(board_id=None,project_id=None,title=b['title']),'snapshot survives source privacy change')

def scenario_combine_moves_rounds_keeps_reactions_images_and_removes_source():
    p,target=fresh();source=second(target,title='Concert shoes')
    source=boards.keep(source,KID,source['options'][0]['items'][0]['id'],True,source['version'])
    source=boards.react(source,KID,source['options'][0]['id'],'like',source['version']);cache(source)
    source=attach_card(source,'source-card')
    with patch.object(storage,'update_chat_message_card') as rewrite:
        r=post(p,target,'combine',dict(source_id=source['id'],source_version=source['version']))
    check(r.status_code==200,r.text);new=boards.get(target['id'])
    check(len(new['rounds'])==2 and len(new['options'])==6 and new['rounds'][1]['note']==C.COMBINE_ROUND_NOTE.format(title=source['title']),new)
    check(len(new['shortlist'])==1 and any(v.get('kid')=='like' for v in new['reactions'].values()),new)
    check(not boards.get(source['id']) and os.path.isfile(os.path.join(boards.image_dir(new['id']),'lk_0000000000.jpg')),'moved cache')
    card=next(c.args[1] for c in rewrite.call_args_list if c.args[0]=='source-card')
    check(card['board_id']==target['id'] and card['note']==C.COMBINED_INTO.format(title=target['title']),card)
    check(CLIENT.get(url(p,source),headers=HEADERS['kid']).status_code==404,'removed source')

def scenario_combine_conflicting_keep_target_wins_and_left_behind_listed():
    p,target=fresh();target=boards.update(target['id'],target['version'],lambda row:row['slots'].append(dict(id='top',role='Top')))
    source=second(target);a=target['options'][0]['items'][0];b=source['options'][1]['items'][0]
    target=boards.keep(target,MOM,a['id'],True,target['version']);source=boards.keep(source,KID,b['id'],True,source['version'])
    result=boards.combine(target,source,KID,target['version'],source['version'])
    check(result['board']['keeps'][a['slot_id']]==a['id'],'target wins')
    check(result['left_behind'] and result['left_behind'][0]['title']==b['title'],result)
    check(len(result['board']['options'])==6,'other piece remains in option')

def scenario_combine_unions_single_slot_shortlists_into_multi_slot_tray():
    p,target=fresh();source=second(target,title='Tops')
    source=boards.update(source['id'],source['version'],lambda row:row['slots'][0].update(role='Top'))
    a=target['options'][0]['items'][0];b=source['options'][0]['items'][0]
    target=boards.keep(target,KID,a['id'],True,target['version']);source=boards.keep(source,KID,b['id'],True,source['version'])
    result=boards.combine(target,source,KID,target['version'],source['version'])
    board=result['board'];check(len(board['keeps'])==2 and not board['shortlist'] and not result['left_behind'],result)

def scenario_combine_refuses_other_layout_other_project_and_stale_versions():
    from test_projects import _make
    p,target=fresh();other=_make('mom',MOM,audience='household')
    for changes in ({'layout':'compare'}, {'layout':'options','project_id':other['id']}):
        source=second(target,**changes)
        try:boards.combine(target,source,MOM,target['version'],source['version'])
        except ValueError:pass
        else:raise AssertionError('incompatible source accepted')
    source=second(target)
    for tv,sv in ((0,source['version']),(target['version'],0)):
        r=post(p,target,'combine',dict(source_id=source['id'],version=tv,source_version=sv),'mom')
        check(r.status_code==409 and r.json()['message']==C.STALE,r.text)
        check(boards.get(source['id']) and len(boards.get(target['id'])['options'])==3,'no partial move')

def scenario_live_round_lands_on_combine_target():
    p,target=fresh();source=second(target,title='Other concert options')
    mid=storage.add_mission(dict(goal='Other options',created_by='mom',project_id=p['id'],board_id=source['id']))
    storage.lookups_table.update({'mission_id':mid})
    boards.combine(target,source,MOM,target['version'],source['version'])
    check(storage.get_mission(mid)['board_id']==target['id'],'live mission repointed')
    action=dict(action='present',title='Other options',layout='options',noun='looks',slots=[dict(role='Shoes')],
        options=[dict(title='New look',items=[dict(slot=0,record=r['id'])]) for r in page_lookup.for_mission(mid)],summary='Other options.')
    with patch.object(missions,'_llm',return_value=action),patch.object(missions,'_post',return_value={'id':'new-card'}):
        missions.step(storage.get_mission(mid))
    check(len(boards.for_project(p['id']))==1 and len(boards.get(target['id'])['rounds'])==3,'present lands on target')

def scenario_board_combine_tool_resolves_title_words():
    p,target=fresh();target=boards.update(target['id'],target['version'],lambda row:row.update(title='Concert wardrobe'))
    source=second(target,title='Concert shoes')
    out=tools.execute_tool('board_combine',dict(board_id=source['id'],into='concert wardrobe'),actor=KID)
    check(out['status']=='success' and out['board_id']==target['id'] and not boards.get(source['id']),out)

def scenario_buy_is_parent_only_adds_linked_steps_once():
    p,b=fresh();oid=b['options'][0]['id']
    check(post(p,b,'buy',dict(option_id=oid)).status_code==403,'parent only')
    r=post(p,b,'buy',dict(option_id=oid),'mom');check(r.status_code==200,r.text)
    b=boards.get(b['id']);step=storage.get_project(p['id'])['steps'][0]
    check(step['title']=='Buy Shoes' and step['link']=='https://store.test/final',step)
    check(step['purchase_note']=='Store · $118' and step['needs']==[],step)
    rows=projects.rows(storage.get_project(p['id']),MOM)
    check(next(r for r in rows if r.get('id')==step['id'])['link']==step['link'],rows)
    buy_rows=[r for r in rows if r['kind']=='step' and r['title'].startswith('Buy ')]
    check(buy_rows and all(r['group']=='now' for r in buy_rows),buy_rows)
    check(all('due today' in r['subtitle'] for r in buy_rows),buy_rows)
    check(step['due_date']==projects._date_or_today(None),step)
    r=post(p,b,'buy',dict(option_id=oid),'mom');check(r.status_code==200,r.text)
    check(len(storage.get_project(p['id'])['steps'])==1,'second buy no-op')
    check(len([h for h in storage.get_thread(b['thread_id'])['history'] if h.get('text')==C.BUY_LINE.format(name='Mom',option=b['options'][0]['title'])])==1,'one line')
    check(set(boards.view(b,MOM)['purchase'])==C.PURCHASE_KEYS,'purchase projected')

if __name__=='__main__':
    failed=0
    with patch.object(page_lookup.requests,'get',side_effect=AssertionError('unexpected network')):
        for name,fn in list(globals().items()):
            if name.startswith('scenario_'):
                try:fn();print('PASS',name)
                except Exception:failed+=1;print('FAIL',name);traceback.print_exc()
    raise SystemExit(bool(failed))
