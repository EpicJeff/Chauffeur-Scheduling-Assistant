"""Shared board answers through the authenticated routes and the writer."""
import io
import time
import traceback
import copy
import json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from PIL import Image
from harness import check
from services import boards, storage, boards_contract as C, page_lookup
from test_board_routes import fresh, url, CLIENT, HEADERS
from test_subjects import MOM, KID

def post(p, b, action, body, who='kid'):
    return CLIENT.post(url(p, b) + '/' + action, json={'version': b['version'], **body}, headers=HEADERS[who])

def scenario_stale_response_after_revocation_is_404():
    from test_board_rounds import fresh as round_fresh
    for stale in (False, True):
        p,b=round_fresh()
        def revoke(current):
            storage.update_mission(b['mission_id'],dict(subject_kind='occasion',subject_id='o1',subject_rev=1))
            if stale: boards.update(b['id'],b['version'],lambda row:row.update(title='Hidden surprise'))
            return lambda row:None
        with patch.object(boards,'_refresh_kept',side_effect=revoke):
            response=post(p,b,'find_more',{})
        check(response.status_code==404 and 'board' not in response.json(),response.text)
        check(not any(m.get('board_id')==b['id'] for m in storage.get_missions()),'no launch after revocation')
    # The version-checked answer writers must also hide their stale projection.
    for action,body in [('react',{'option_id':None,'reaction':'like'}),('keep',{'item_id':None,'keep':True}),('restore',{'option_id':None})]:
        p,b=fresh(); original=boards.update
        def revoke_write(bid,version,change):
            storage.update_mission(b['mission_id'],dict(subject_kind='occasion',subject_id='o1',subject_rev=1))
            original(bid,version,lambda row:None)
            return original(bid,version,change)
        with patch.object(boards,'update',side_effect=revoke_write):
            response=post(p,b,action,body)
        check(response.status_code==404 and 'board' not in response.json(),response.text)

def scenario_react_toggles_per_person_and_poll_shows_first_names():
    p, b = fresh(); oid = b['options'][0]['id']
    b = boards.react(b, KID, oid, 'like', b['version'])
    b = boards.react(b, MOM, oid, 'like', b['version'])
    o = boards.view(b, KID)['options'][0]
    check(o['mine'] == 'like' and len(o['poll']['like']) == 2, o)
    check(all(' ' not in n for n in o['poll']['like']), o)
    b = boards.react(b, KID, oid, 'like', b['version'])
    check(boards.view(b, KID)['options'][0]['mine'] is None, 'toggle')

def scenario_drop_folds_for_everyone_and_restore_clears_drops():
    p, b = fresh(); oid = b['options'][0]['id']
    r = post(p, b, 'react', {'option_id': oid, 'reaction': 'drop'})
    check(r.status_code == 200, r.text); b = boards.get(b['id'])
    b = boards.react(b, MOM, oid, 'drop', b['version'])
    check(boards.view(b, KID)['dropped_count'] == 1, 'fold for all')
    r = post(p, b, 'restore', {'option_id': oid})
    check(r.status_code == 200 and not r.json()['board']['options'][0]['dropped'], r.text)

def scenario_keep_replaces_within_slot_and_shortlist_on_single_slot():
    p, b = fresh(); first, second = [o['items'][0]['id'] for o in b['options'][:2]]
    b = boards.keep(b, KID, first, True, b['version'])
    b = boards.keep(b, KID, second, True, b['version'])
    check(b['shortlist'] == [first, second], b)
    b = boards.update(b['id'], b['version'], lambda row: row['slots'].append({'id':'extra', 'role':'Top'}))
    b = boards.keep(b, KID, first, True, b['version'])
    b = boards.keep(b, MOM, second, True, b['version'])
    check(b['keeps'] == {b['slots'][0]['id']: second}, b)

def scenario_concurrent_keep_second_gets_409_with_fresh_view():
    p, b = fresh(); items = [o['items'][0]['id'] for o in b['options'][:2]]
    b=boards.update(b['id'],b['version'],lambda row:row['slots'].append(dict(id='top',role='Top')))
    def tap(pair):
        who,i=pair
        return who,i,post(p,b,'keep',{'item_id':items[i],'keep':True},who)
    with ThreadPoolExecutor(2) as pool: results=list(pool.map(tap,[('kid',0),('mom',1)]))
    check(sorted(r.status_code for _,_,r in results)==[200,409],[(r.status_code,r.text) for _,_,r in results])
    winner=next(i for _,i,r in results if r.status_code==200)
    who,_,stale=next(result for result in results if result[2].status_code==409)
    current=boards.get(b['id'])
    check(stale.json()=={'message':C.STALE,'board':boards.view(current,MOM if who=='mom' else KID)},stale.text)
    check(current['keeps']=={b['slots'][0]['id']:items[winner]},'one winning answer, no overwrite')

def scenario_kid_can_react_and_keep_on_parents_household_board():
    p, b = fresh(); r = post(p, b, 'keep', {'item_id':b['options'][0]['items'][0]['id'], 'keep':True})
    check(r.status_code == 200 and r.json()['board']['shortlist'], r.text)

def scenario_child_gets_404_on_parents_only_board_writes():
    p, b = fresh('parents')
    for action, body in [('react', {'option_id':b['options'][0]['id'], 'reaction':'like'}),
                         ('keep', {'item_id':b['options'][0]['items'][0]['id'], 'keep':True}),
                         ('restore', {'option_id':b['options'][0]['id']})]:
        check(post(p, b, action, body).status_code == 404, action)

def scenario_source_mission_visibility_gates_all_writes():
    p,b=fresh();storage.update_mission(b['mission_id'],dict(subject_kind='occasion',subject_id='o1',subject_rev=1))
    for action,body in [('react',dict(option_id=b['options'][0]['id'],reaction='like')),
                        ('keep',dict(item_id=b['options'][0]['items'][0]['id'],keep=True)),
                        ('restore',dict(option_id=b['options'][0]['id'])),('find_more',{}),('copy',{}),
                        ('combine',dict(source_id=b['id'],source_version=b['version'])),('buy',dict(option_id=b['options'][0]['id']))]:
        check(post(p,b,action,body).status_code==404,action)

def scenario_every_write_rejects_stale_version_without_side_effects():
    p,b=fresh();iid=b['options'][0]['items'][0]['id'];oid=b['options'][0]['id']
    for action,body in [('react',dict(option_id=oid,reaction='like')),('keep',dict(item_id=iid,keep=True)),
                        ('restore',dict(option_id=oid)),('find_more',{}),('copy',{}),('buy',dict(option_id=oid))]:
        result=post(p,b,action,{'version':0,**body},'mom')
        check(result.status_code==409 and result.json()['message']==C.STALE,(action,result.text))
        check(boards.get(b['id'])['version']==b['version'],'stale write changed board')

def scenario_can_flags_follow_role_and_commit():
    p, b = fresh()
    for who in (KID, MOM):
        flags = boards.view(b, who)['can']
        check(flags['react'] and flags['keep'] and flags['copy'], flags)
        check(flags['commit'] == (who == MOM), flags)
    check(not any(boards.view(b, None)['can'].values()), 'cards cannot act')
    b['commit'] = 'book'; check(not boards.view(b, MOM)['can']['commit'], 'buy only')

def scenario_two_concurrent_image_misses_fetch_once():
    p, b = fresh(); lid = b['options'][0]['items'][0]['lookup_id']; calls=[]
    buf=io.BytesIO(); Image.new('RGB', (4,4), 'blue').save(buf,format='PNG')
    def fetch(*args, **kwargs):
        calls.append(args); time.sleep(.2); return 'https://store.test/photo', 200, buf.getvalue()
    with patch.object(page_lookup, 'fetch', side_effect=fetch), ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda _:boards.image_bytes(b,lid), range(2)))
    check(len(calls) == 1 and results[0] == results[1], calls)

def scenario_view_matches_v3_fixture_shapes():
    from services import model_pools
    p, other = fresh()
    mid=other['mission_id']
    records=page_lookup.for_mission(mid)
    action=dict(title='Concert outfit',layout='options',noun='looks',commit='buy',slots=[dict(role='Top'),dict(role='Tights')],
                options=[dict(title='Look',items=[dict(slot=0,record=r['id']),dict(slot=1,record=records[1]['id'])]) for r in records])
    fields,note=boards.build_from_present(action,storage.get_mission(mid));check(not note,note)
    b=boards.create(fields)
    b=boards.react(b,KID,b['options'][0]['id'],'like',b['version'])
    b=boards.react(b,MOM,b['options'][0]['id'],'like',b['version'])
    b=boards.react(b,KID,b['options'][2]['id'],'drop',b['version'])
    for item in b['options'][0]['items']:b=boards.keep(b,KID,item['id'],True,b['version'])
    new_mid=storage.add_mission(dict(goal='Dress options',project_id=p['id'],created_by='kid',status='done'))
    storage.lookups_table.insert({**records[0],'id':'lk_9999999999','mission_id':new_mid,'title':'Dress'})
    action['slots'][0]['role']='Dress'
    for option in action['options']:option['items'][0]['record']='lk_9999999999'
    fields,note=boards.build_from_present(action,storage.get_mission(new_mid),b);check(not note,note)
    b=boards.append_round(b['id'],fields,storage.get_mission(new_mid))
    storage.get_settings=lambda:dict(missions_enabled=True,board_rounds_per_day=6,web_research_cap=100)
    from services import missions
    storage.set_app_state(boards._round_key(),6)
    fixture=json.loads((Path(__file__).parent/'fixtures/board_view_v3.json').read_text(encoding='utf-8'))
    with patch.object(model_pools,'api_key_for_pool',return_value='fake'):
        for viewer,name in [(KID,'options'),(MOM,'options_parent')]:
            v=boards.view(b,viewer);expected=fixture['views'][name]
            check(set(v)==C.VIEW_KEYS and set(v['can'])==C.CAN_KEYS and set(v['search'])==C.SEARCH_KEYS,v)
            check(all(set(o)==C.OPTION_KEYS for o in v['options']),'options')
            check(all(set(r)==C.ROUND_KEYS for r in v['rounds']),'rounds')
            check(v['can']==expected['can'] and v['search']['label']==expected['search']['label'],(v['can'],v['search']))
            check([s['role'] for s in v['slots']]==['Top','Tights','Dress'],'slot union')

def scenario_view_has_tray_for_every_viewer():
    p,b=fresh()
    for who in (MOM,KID,{},None):check(set(boards.view(b,who)['tray'])==C.TRAY_KEYS,who)

if __name__ == '__main__':
    failed=0
    for name, fn in list(globals().items()):
        if name.startswith('scenario_'):
            try: fn(); print('PASS', name)
            except Exception: failed+=1; print('FAIL',name); traceback.print_exc()
    raise SystemExit(bool(failed))
