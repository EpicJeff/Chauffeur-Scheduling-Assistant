"""Real mixed-shape construction, shared tray actions and offline buy delivery."""
import json
import traceback
from pathlib import Path
from unittest.mock import patch
from harness import check
from services import boards, storage, missions, projects, agent_tools_v2 as tools, boards_contract as C
from test_board_routes import fresh as route_fresh
from test_subjects import MOM, KID

FIXTURE=json.loads((Path(__file__).parent/'fixtures/board_view_v4.json').read_text(encoding='utf-8'))

def fresh():
    p,old=route_fresh();v=FIXTURE['views']['mixed'];storage.boards_table.truncate()
    slots=[s['id'] for s in v['slots']];options=[]
    for o in v['options']:
        items=[]
        for item in o['items']:
            lid='lk_'+item['id'][1:].zfill(10)
            storage.lookups_table.insert(dict(id=lid,mission_id=old['mission_id'],title=item['title'],url=item['url'],
                store=item['store'],price=item['price']['amount'],currency='USD',price_source=item['price']['source'],
                checked=item['checked'],image_url='https://demo.invalid/image' if item['image'] else None,facts=[]))
            items.append(dict(slot=slots.index(item['slot_id']),record=lid))
        options.append(dict(title=o['title'],items=items))
    fields,note=boards.build_from_present(dict(title=v['title'],layout='options',noun='looks',commit='buy',
        slots=[dict(role=s['role']) for s in v['slots']],options=options),storage.get_mission(old['mission_id']))
    check(not note,note)
    return p,boards.create(fields)

def select(b, option=0, count=None):
    for i in b['options'][option]['items'][:count]: b=boards.keep(b,MOM,i['id'],True,b['version'])
    return b

def scenario_tray_partial_line_and_find_more():
    p,b=fresh();b=select(b,count=2)
    with patch.object(boards,'search_state',return_value=dict(state='room')):
        t=boards.tray_state(b,MOM)
    check(t['state']=='partial' and t['line']==C.TRAY_PARTIAL.format(k=2,n=3) and t['action']=='find_more',t)

def scenario_tray_mixed_dress_and_skirt():
    p,b=fresh();b=select(b,count=1);i=b['options'][2]['items'][1];b=boards.keep(b,MOM,i['id'],True,b['version'])
    check(boards.tray_state(b,MOM)['state']=='mixed','mixed')

def scenario_tray_complete_dress_shape_parent_buy_child_ask():
    p,b=fresh();b=select(b,1)
    for who,action in ((MOM,'buy'),(KID,'ask_buy')):
        t=boards.tray_state(b,who)
        check(t['state']=='complete' and t['action']==action and t['line']=='Your look: 3 pieces, about $95.39.',t)
    check(boards.tray_state(b,{})['action'] is None,'no anonymous buying')

def scenario_tray_closest_shape_tie_prefers_fewer_slots():
    p,b=fresh();i=b['options'][0]['items'][1];b=boards.keep(b,MOM,i['id'],True,b['version'])
    check(len(boards.tray_state(b,MOM)['shape'])==3,'fewer slots')
    # A full tie follows slot positions, even if the options are reversed.
    b['options']=list(reversed(b['options']));b['options'][0]['items']=b['options'][0]['items'][:3]
    check(boards.tray_state(b,MOM)['shape'][0]==b['slots'][0]['id'],'slot order tie')

def scenario_tray_blocked_when_search_off():
    p,b=fresh();b=select(b,count=1);t=boards.tray_state(b,KID)
    check(t['state']=='blocked' and t['line']==C.SEARCH_OFF and t['action'] is None,t)

def scenario_tray_shortlist_on_single_slot_board():
    p,b=route_fresh();b=boards.keep(b,KID,b['options'][0]['items'][0]['id'],True,b['version'])
    t=boards.tray_state(b,KID);check(t['state']=='shortlist' and t['pieces']==1,t)

def scenario_buy_kept_writes_checklist_and_purchase_items():
    p,b=fresh();b=select(b);ids=list(b['keeps'].values())
    b=boards.buy(b,MOM,None,b['version'],items=ids)
    check(b['purchase']['option_id'] is None and set(b['purchase']['items'])==set(ids),b)
    check(len(storage.get_project(p['id'])['steps'])==3,'three purchase steps')
    check(boards.view(b,MOM)['purchase']['items']==b['purchase']['items'],'view items')

def scenario_tray_bought_after_kept_buy():
    p,b=fresh();b=select(b,1)
    with patch.object(missions,'_post'):
        b=boards.ask_buy(b,KID,b['version'])['board']
    ids=list(b['keeps'].values())
    b=boards.buy(b,MOM,None,b['version'],items=list(reversed(ids)))
    check(sorted(ids) in b['purchased_sets'],'sorted kept set recorded')
    for who in (MOM,KID):
        t=boards.view(b,who)['tray']
        check(t['state']=='complete' and t['action']=='bought',t)
    check(boards.tray_state(b,{})['action'] is None,'no anonymous purchase state')
    for commit in ('book','contact','none'):
        check(boards.tray_state({**b,'commit':commit},MOM)['action'] is None,commit)
    replacement=b['options'][0]['items'][0]
    b=boards.keep(b,MOM,replacement['id'],True,b['version'])
    for who,action in ((MOM,'buy'),(KID,'asked_buy')):
        t=boards.view(b,who)['tray']
        check(t['state']=='complete' and t['action']==action,t)

def scenario_buy_kept_same_set_once_new_set_again():
    p,b=fresh();b=select(b);ids=list(b['keeps'].values());b=boards.buy(b,MOM,None,b['version'],items=ids)
    before=b['version'];b=boards.buy(b,MOM,None,b['version'],items=list(reversed(ids)))
    check(b['version']==before and len(storage.get_project(p['id'])['steps'])==3,'idempotent')
    b=select(b,1);b=boards.buy(b,MOM,None,b['version'],items=list(b['keeps'].values()))
    check(len(storage.get_project(p['id'])['steps'])==6 and len(b['purchased_sets'])==2,'new set buys again')
    check(set(b['purchase']['items'])==set(b['keeps'].values()),'latest purchase')

def scenario_buy_kept_incomplete_refused():
    p,b=fresh();b=select(b,count=1)
    try: boards.buy(b,MOM,None,b['version'],items=list(b['keeps'].values()))
    except ValueError as e: check(str(e)=='Keep one piece for every part of a look first.',str(e))
    else: raise AssertionError('incomplete buy accepted')
    b=select(b)
    try: boards.buy(b,MOM,None,b['version'],items=['foreign'])
    except ValueError: pass
    else: raise AssertionError('mismatched items accepted')

def scenario_copy_resets_kept_purchase_and_ask_guards():
    p,b=fresh();b=select(b)
    with patch.object(missions,'_post'):
        b=boards.ask_buy(b,KID,b['version'])['board']
    b=boards.buy(b,MOM,None,b['version'],items=list(b['keeps'].values()))
    copied=boards.copy_to_private(b,MOM)
    check(not copied.get('buy_asks') and not copied.get('purchased_sets'),'copy has its own decisions')
    copied=boards.buy(copied,MOM,None,copied['version'],items=list(copied['keeps'].values()))
    check(len(storage.get_project(copied['project_id'])['steps'])==3,'copy can buy its own look')

def scenario_child_ask_buy_posts_once_per_24h():
    p,b=fresh();b=select(b);posts=[]
    with patch.object(boards.time,'time',return_value=100000),patch.object(missions,'_post',side_effect=lambda *a,**k:posts.append((a,k))):
        out=boards.ask_buy(b,KID,b['version']);check(out['status']=='asked',out);b=out['board']
        check(boards.tray_state(b,KID)['action']=='asked_buy','disabled while recent')
        n=len(posts);check(n>0,'parents notified')
        check(boards.ask_buy(b,KID,b['version'])['status']=='already' and len(posts)==n,'repeat')
    check(not b.get('card_messages'),'ask card is not refreshed as a board publication')
    shown=posts[0][1]['card'];v=boards.view(b,MOM)
    images={i['id']:i['image'] for o in v['options'] for i in o['items']}
    check(shown['hero']==[images[i] for i in b['keeps'].values() if images[i]][:C.MAX_HERO],shown)
    check(shown['note']==C.ASK_BUY_CARD.format(name=boards._first_name(KID['id']),title=b['title']),shown)
    with patch.object(boards.time,'time',return_value=186401),patch.object(missions,'_post',side_effect=lambda *a,**k:posts.append((a,k))):
        check(boards.ask_buy(b,KID,b['version'])['status']=='asked' and len(posts)==2*n,'after 24h')

def scenario_ask_buy_after_bought_posts_nothing():
    for previous_ask in (False,True):
        p,b=fresh();b=select(b)
        with patch.object(boards.time,'time',return_value=100000),patch.object(missions,'_post'):
            if previous_ask: b=boards.ask_buy(b,KID,b['version'])['board']
            b=boards.buy(b,MOM,None,b['version'],items=list(b['keeps'].values()))
        before=boards.get(b['id'])
        with patch.object(boards.time,'time',return_value=186401),patch.object(missions,'_post') as post:
            out=boards.ask_buy(b,KID,b['version'])
            check(out['status']=='already',out)
            check(not post.called and boards.get(b['id'])==before,'bought ask must post and store nothing')
            for look in ('kept',b['options'][0]['title']):
                reply=tools.execute_tool('board_buy',dict(board_id=b['id'],look=look),actor=KID)
                check(reply['status']=='already' and reply['message']=='This look was already chosen to buy.',reply)
                check(not post.called and boards.get(b['id'])==before,'bought tool ask must post and store nothing')

def scenario_board_buy_tool_parent_buys_child_asks():
    for who,look in ((MOM,'kept'),(KID,'kept'),(MOM,'dress LOOK 1'),(KID,'Dress look 1')):
        p,b=fresh();b=select(b)
        with patch.object(missions,'_post'):
            out=tools.execute_tool('board_buy',dict(board=b['title'],look=look),actor=who)
        check(out['status'] in ('success','asked') and out.get('message'),out)
        check(bool(boards.get(b['id']).get('purchase')) is (who==MOM),out)
    p,b=fresh();b=select(b)
    with patch.object(missions,'_post') as post:
        out=tools.execute_tool('board_buy',dict(board=b['title'],look='Dress look 2'),actor=KID)
    check(out['status']=='error' and not post.called,'a named look must not ask to buy a different kept look')

def scenario_board_buy_repeat_messages_explain_no_new_action():
    for who,look in ((MOM,'kept'),(MOM,'Dress look 1'),(KID,'kept')):
        p,b=fresh();b=select(b)
        with patch.object(missions,'_post') as post:
            first=tools.execute_tool('board_buy',dict(board_id=b['id'],look=look),actor=who)
            posts=post.call_count
            second=tools.execute_tool('board_buy',dict(board_id=b['id'],look=look),actor=who)
        check(first.get('message') and 'already' in second['message'].lower(),(first,second))
        check(('asked' if who==KID else 'chosen') in second['message'].lower(),second)
        check(post.call_count==posts,'repeat creates no new ask')

def scenario_view_tray_matches_v4_fixture():
    for name in ('partial_parent','mixed_parent','complete_parent','complete_child','bought_parent','bought_child','blocked_child'):
        p,b=fresh();sample=FIXTURE['tray_samples'][name];fv=FIXTURE['views']['mixed']
        fixture_items={i['id']:i for o in fv['options'] for i in o['items']}
        actual_items={i['title']:i for o in b['options'] for i in o['items']}
        for iid in sample['keeps'].values():
            item=actual_items[fixture_items[iid]['title']];b=boards.keep(b,MOM,item['id'],True,b['version'])
        if sample['tray']['action']=='bought':
            b=boards.buy(b,MOM,None,b['version'],items=list(b['keeps'].values()))
        state=sample['search_state'];search=dict(state=state,note=C.SEARCH_OFF if state=='off' else None)
        with patch.object(boards,'search_state',return_value=search):t=boards.view(b,MOM if sample['viewer']=='parent' else KID)['tray']
        expected=sample['tray']
        check({k:t[k] for k in ('state','line','action','pieces','total')}=={k:expected[k] for k in ('state','line','action','pieces','total')},(name,t,expected))
        roles={s['id']:s['role'] for s in b['slots']};froles={s['id']:s['role'] for s in fv['slots']}
        check([roles[s] for s in t['shape']]==[froles[s] for s in expected['shape']],name)

if __name__=='__main__':
    failed=0
    for name,fn in list(globals().items()):
        if name.startswith('scenario_'):
            try:fn();print('PASS',name)
            except Exception:failed+=1;print('FAIL',name);traceback.print_exc()
    raise SystemExit(bool(failed))
