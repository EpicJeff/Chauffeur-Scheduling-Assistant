"""Learned house API, on isolated storage and invented people."""
from harness import check
import concurrent.futures
import json
import time
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
import main
from services import storage, ha_api, control_rules, house_watch, house_learned, house, house_finder


class Endpoints(unittest.TestCase):
    def setUp(self):
        self.settings = {'auth_enforce': True, 'house_watch_enabled': True, 'house_watch_started': True}
        self.members = [dict(id=r, name='Quill ' + r, role=r) for r in ('parent', 'adult', 'child', 'helper', 'guest')]
        self.rows = [dict(entity_id='light.quill', name='Quill lamp', domain='light', state='on', _state={'attributes': {'friendly_name': 'Quill lamp'}})]
        for table in (storage.members_table, storage.house_checks_table, storage.house_asks_table, storage.house_places_table):
            table.truncate()
        for m in self.members:
            storage.add_member(m)
        self.tokens = {m['id']: storage.create_member_token(m['id'], proof='password', minted_on='personal') for m in self.members}
        for obj, key, value in [(storage, 'get_settings', lambda: self.settings),
            (storage, 'update_settings', lambda v: self.settings.update(v)),
            (ha_api, 'mode', lambda: 'external'), (ha_api, 'get_states', lambda **kw: []),
            (ha_api, 'states_unreachable', lambda: False), (house, '_catalogue', lambda: self.rows),
            (house_learned, 'background', lambda *a, **kw: None)]:
            p = patch.object(obj, key, value); p.start(); self.addCleanup(p.stop)
        self.client = TestClient(main.app)
        self.c = dict(id='quill', title='Quill lamp', question='Turn it off?', why='Saves power.', conditions=[dict(type='state', entity_id='light.quill', states=['on'])], for_minutes=5, importance='important', mode='ask', new=True, source='person', action=dict(entity_id='light.quill', service='light.turn_off', data={}), replay={'status': 'ready', 'days': 28, 'asks': []})
        storage.save_house_check(self.c)

    def call(self, method, path, role='parent', body=None):
        return self.client.request(method, '/api/house-watch' + path, json=body, headers={'X-Member-Token': self.tokens[role]} if role else {})

    def test_panel_chat_cannot_forget(self):
        from services import agent_router, llm
        token=storage.create_member_token('parent',house_session=True)
        def model(prompt,tools,system_prompt):
            return {'message':'Refused.', 'tool_calls':[] if 'Tool Result' in prompt else [{'name':'house_watch','arguments':{'action':'forget','check':'quill'}}]}
        before=storage.get_house_check('quill')
        with patch.object(agent_router,'call_gemma_with_fallback',side_effect=model), patch.object(llm,'auto_name_conversation'):
            r=self.client.post('/api/chat',json={'message':'forget the leak alarm','context':{'search':'?panel=true'}},headers={'X-Member-Token':token})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(storage.get_house_check('quill'),before)

    def test_router_actions_store_changes_and_proof(self):
        from services import agent_router
        for proven in (False,True):
            for action,args,expected in [('set_mode',{'check':'quill','mode':'off'},'off'),('forget',{'check':'quill'},'off'),('answer',{'answer':'never'},'off')]:
                storage.save_house_check({**self.c,'importance':'urgent','source':'hazard','retired':False})
                storage.house_asks_table.truncate()
                aid=storage.save_house_ask(dict(check_id='quill',opened_ts=time.time(),state='open',recipients=['parent'],text='Quill lamp?'))
                def model(prompt,tools,system_prompt):
                    return {'message':'Reply.', 'tool_calls':[] if 'Tool Result' in prompt else [{'name':'house_watch','arguments':{'action':action,**args}}]}
                with patch.object(agent_router,'call_gemma_with_fallback',side_effect=model), patch.object(house_watch,'reload'):
                    result=agent_router.process_agent_request('Quill check',source='pwa',acting_member=self.members[0],proven=proven)
                self.assertEqual(storage.get_house_check('quill')['mode'],expected if proven else 'ask',(action,proven,result))
                if action=='answer': self.assertEqual(storage.get_house_ask(aid)['state'],'answered' if proven else 'open')

    def test_added_and_missing_place_evidence(self):
        p=dict(id='quill-place',name='Quill Room',outdoor=False,by_person=False,sources=[{'entity_id':'binary_sensor.missing','kind':'presence'}],signs=['light.missing'])
        storage.save_house_place(p)
        r=self.call('POST','/places/quill-place',body={'name':'Testerson Room'})
        self.assertEqual(r.status_code,200,r.text)
        r=self.call('POST','/places/quill-place',body={'signs':['light.missing','light.new_missing']})
        self.assertEqual(r.status_code,422,r.text)

    def test_edit_regressions(self):
        self.settings['house_watch_sensitivity']='high'
        aid=storage.save_house_ask(dict(check_id='quill',opened_ts=time.time(),state='open',recipients=['parent'],text='Quill lamp?'))
        before=storage.get_house_check('quill')['replay']
        r=self.call('POST','/checks/quill',body={'importance':'minor'})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(storage.get_house_check('quill')['replay'],before)
        self.assertEqual(storage.get_house_ask(aid)['state'],'open')
        self.assertTrue(storage.get_house_check('quill')['importance_by_person'])
        r=self.call('POST','/checks/quill',body={'for_minutes':10})
        self.assertEqual(r.status_code,200,r.text)
        self.assertTrue(storage.get_house_check('quill')['switched_on'])
        self.assertTrue(storage.get_house_check('quill')['question_only'])
        self.assertNotEqual(storage.get_house_ask(aid)['state'],'open')

    def test_mode_only_offline_and_same_mode(self):
        aid=storage.save_house_ask(dict(check_id='quill',opened_ts=time.time(),state='open',recipients=['parent'],text='Quill lamp?'))
        with patch.object(house,'_catalogue',side_effect=AssertionError('mode read HA')), patch.object(house_watch,'reload'):
            r=self.call('POST','/checks/quill',body={'mode':'ask'})
            self.assertEqual(r.status_code,200,r.text)
            self.assertIn('waiting',r.json())
            self.assertEqual(storage.get_house_ask(aid)['state'],'open')
            self.assertEqual(self.call('POST','/checks/quill',body={'mode':'off'}).status_code,200)

    def test_between_closed_shape(self):
        for value in ({'type':'nobody_home'}, {'start':'20:00','end':'06:00','type':'between'}):
            self.assertEqual(self.call('POST','/checks/quill',body={'between':value}).status_code,422)

    def test_hazard_requires_proof(self):
        storage.update_house_check('quill',{'source':'hazard','importance':'urgent'})
        who=control_rules.Who('parent','parent',None,False)
        with patch.object(control_rules,'who_from_request',return_value=who):
            for path,body in [('/checks/quill',{'mode':'off'}),('/checks/quill',{'importance':'minor'}),('/checks/quill/forget',{})]:
                r=self.call('POST',path,body=body)
                self.assertEqual(r.status_code,403,r.text); self.assertEqual(r.json()['needs'],'pin')
        self.assertEqual(storage.get_house_check('quill')['mode'],'ask')

    def test_place_types_and_rename(self):
        p=dict(id='quill-place',name='Quill Room',outdoor=True,by_person=False,sources=[],signs=[])
        storage.save_house_place(p)
        storage.update_house_check('quill',{'mode':'always','conditions':self.c['conditions']+[{'type':'place_empty','place_id':'quill-place'}]})
        for body in ([],42,None,{'sources':None},{'signs':None},{'sources':[{'entity_id':[], 'kind':'presence'}]}, {'sources':[{'entity_id':{}, 'kind':'presence'}]}, {'sources':[{'entity_id':42, 'kind':'presence'}]}, {'signs':[{}]}, {'outdoor':0}):
            r=self.call('POST','/places/quill-place',body=body)
            self.assertEqual(r.status_code,422,r.text)
        r=self.call('POST','/places/quill-place',body={'name':'Testerson Room'})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(storage.get_house_check('quill')['mode'],'always')

    def test_denied_roles_every_route(self):
        routes = [('GET', '', None), ('GET', '/asks', None)] + [('POST', p, b) for p,b in [('/settings', {}), ('/start', {}), ('/look', {}), ('/watch-for', {'text':'lamp'}), ('/checks/quill', {'mode':'off'}), ('/checks/quill/forget', {}), ('/checks/quill/test', {}), ('/places/quill', {}), ('/asks/quill/answer', {'answer':'do'})]]
        for role in ('adult', 'child', 'helper', 'guest', None):
            for method,path,body in routes:
                r = self.call(method,path,role,body)
                self.assertEqual(r.status_code, 403, (role,path,r.text))
                if role in ('child','helper','guest'):
                    self.assertNotIn('lamp', r.text)
        with patch.object(control_rules,'who_from_request',return_value=control_rules.Who(None,None,'panel',False)):
            for method,path,body in routes:
                self.assertEqual(self.call(method,path,body=body).status_code,403)

    def test_test_question_no_ask_and_place_edit_replay_without_model(self):
        before=storage.get_house_asks()
        with patch.object(main,'_house_watch_send') as send:
            r=self.call('POST','/checks/quill/test',body={})
            self.assertEqual(r.status_code,200,r.text); self.assertEqual(send.call_count,1)
            self.assertTrue(send.call_args.args[1]['test'])
        self.assertEqual(storage.get_house_asks(),before)
        self.rows.append(dict(entity_id='binary_sensor.quill',name='Quill detector',domain='binary_sensor',state='off',_state={'attributes':{'device_class':'occupancy'}}))
        storage.save_house_place(dict(id='quill-place',name='Quill Room',outdoor=False,by_person=False,sources=[{'entity_id':'binary_sensor.quill','kind':'presence'}],signs=[]))
        storage.update_house_check('quill',{'mode':'always','always_by':'parent','conditions':self.c['conditions']+[{'type':'place_empty','place_id':'quill-place'}]})
        r=self.call('POST','/places/quill-place',body={'sources':[]})
        self.assertEqual(r.status_code,200,r.text); self.assertEqual(r.json()['reverted'],['Quill lamp'])
        self.assertEqual(storage.get_house_check('quill')['mode'],'ask')
        house_finder.start()
        with patch.object(house_finder,'_model',side_effect=AssertionError('model called')), patch.object(ha_api,'read_history',return_value=[]), patch.object(house_watch,'reload'):
            result=house_finder.retest(['quill'])
        self.assertNotIn('error',result,result)

    def test_turn_on_reserves_one_background_look(self):
        self.settings['house_watch_enabled']=False
        house_learned._looking=False
        queued=[]
        try:
            with patch.object(house_learned,'background',side_effect=lambda fn,*args:queued.append((fn,args))), patch.object(house_finder,'status',return_value={'running':False,'last_run_ts':None}):
                self.assertEqual(self.call('POST','/settings',body={'enabled':True}).status_code,200)
                self.assertEqual(self.call('POST','/settings',body={'enabled':True}).status_code,200)
                self.assertEqual(sum(fn.__name__=='run' for fn,args in queued),1)
        finally: house_learned._looking=False

    def test_general_turn_on_reserves_one_look_and_parent_routes(self):
        self.settings['house_watch_enabled']=False
        house_learned._looking=False
        queued=[]
        try:
            with patch.object(house_learned,'background',side_effect=lambda fn,*args:queued.append((fn,args))), patch.object(house_finder,'status',return_value={'running':False,'last_run_ts':None}):
                for _ in range(2):
                    r=self.client.post('/api/settings',json={'house_watch_enabled':True},headers={'X-Member-Token':self.tokens['parent']})
                    self.assertEqual(r.status_code,200,r.text)
                self.assertEqual(sum(fn.__name__=='run' for fn,args in queued),1)
            self.assertEqual(self.call('POST','/look',body={}).status_code,409)
            house_learned._looking=False
            self.assertEqual(self.call('POST','/look',body={}).status_code,202)
            house_learned._looking=False
            r=self.call('POST','/watch-for',body={'text':'Watch the Quill lamp'})
            self.assertEqual(r.status_code,202,r.text); self.assertTrue(r.json()['id'])
            self.assertEqual(self.call('POST','/start',body={}).status_code,200)
            self.assertEqual(self.call('POST','/checks/quill/forget',body={}).status_code,200)
        finally: house_learned._looking=False

    def test_hours_narrow_stays_always_wide_returns_to_ask(self):
        storage.update_house_check('quill',{'mode':'always','always_by':'parent','conditions':self.c['conditions']+[{'type':'between','start':'21:00','end':'06:00'}]})
        r=self.call('POST','/checks/quill',body={'between':{'start':'22:00','end':'05:00'}})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(storage.get_house_check('quill')['mode'],'always')
        r=self.call('POST','/checks/quill',body={'between':{'start':'20:00','end':'07:00'}})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(storage.get_house_check('quill')['mode'],'ask')

    def test_answer_pin_and_adult_exclusion(self):
        aid=storage.save_house_ask(dict(check_id='quill',opened_ts=time.time(),state='open',recipients=['parent'],text='Quill lamp?'))
        self.settings['house_watch_adults']=True
        self.assertEqual(self.call('POST',f'/asks/{aid}/answer','adult',{'answer':'do'}).status_code,403)
        self.assertEqual(self.call('GET','/asks','adult').json()['asks'],[])
        with patch.object(control_rules,'check',return_value=control_rules.Decision(False,'pin',(), 'PIN required.')):
            r=self.call('POST',f'/asks/{aid}/answer',body={'answer':'always'})
            self.assertEqual(r.status_code,403,r.text); self.assertEqual(r.json()['needs'],'pin')
            self.assertEqual(storage.get_house_ask(aid)['state'],'open')

    def test_two_parents_do_one_service_call(self):
        storage.add_member(dict(id='testerson',name='Testerson',role='parent'))
        self.tokens['testerson']=storage.create_member_token('testerson',proof='password',minted_on='personal')
        aid=storage.save_house_ask(dict(check_id='quill',opened_ts=time.time(),state='open',recipients=['parent','testerson'],text='Quill lamp?',device_name='Quill lamp'))
        house_watch._halt.clear()
        states={'light.quill':dict(entity_id='light.quill',state='on',attributes={})}
        def service(*args): states['light.quill']['state']='off'
        with patch.object(ha_api,'get_states',side_effect=lambda **k:list(states.values())), patch.object(ha_api,'get_state_fresh',side_effect=lambda eid:states[eid]), patch.object(ha_api,'has_service',return_value=True), patch.object(ha_api,'call_service',side_effect=service) as calls, patch.object(control_rules,'check',return_value=control_rules.Decision(True,None,(),'')), patch.object(house_watch,'_submit',side_effect=house_watch._act):
            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                results=list(pool.map(lambda role:self.call('POST',f'/asks/{aid}/answer',role,{'answer':'do'}),('parent','testerson')))
            self.assertEqual(sorted(r.status_code for r in results),[200,409],[(r.status_code,r.text) for r in results])
            self.assertEqual(calls.call_count,1)

    def test_overview_read_only_and_offline(self):
        r = self.call('GET',''); self.assertEqual(r.status_code,200,r.text)
        self.assertTrue(r.json()['checks'][0]['new'])
        self.assertEqual(r.json()['checks'][0]['watches'], ['Quill lamp is on'])
        self.assertTrue(storage.get_house_check('quill')['new'])
        with patch.object(ha_api,'mode',return_value='unconfigured'):
            data = self.call('GET','').json()
            self.assertFalse(data['connected']); self.assertEqual(data['checks'],[])

    def test_settings_atomic_and_general_route(self):
        r = self.call('POST','/settings',body={'enabled':False,'sensitivity':'bad'})
        self.assertEqual(r.status_code,422); self.assertTrue(self.settings['house_watch_enabled'])
        r = self.client.post('/api/settings', json={'house_watch_enabled':False}, headers={'X-Member-Token':self.tokens['parent']})
        self.assertEqual(r.status_code,200,r.text); self.assertFalse(self.settings['house_watch_enabled'])
        self.assertTrue(self.settings['house_watch_started'])

    def test_start_off_and_unknown(self):
        self.settings['house_watch_enabled']=False
        self.assertEqual(self.call('POST','/start',body={}).status_code,409)
        self.assertEqual(self.call('POST','/checks/missing',body={'mode':'off'}).status_code,404)

    def test_always_pin_and_window_narrowing(self):
        with patch.object(control_rules,'check',return_value=control_rules.Decision(False,'pin',(), 'PIN required.')):
            r=self.call('POST','/checks/quill',body={'mode':'always'})
            self.assertEqual(r.status_code,403,r.text); self.assertEqual(r.json()['needs'],'pin')
            self.assertEqual(storage.get_house_check('quill')['mode'],'ask')
        storage.update_house_check('quill', {'mode':'always','always_by':'parent'})
        self.assertEqual(self.call('POST','/checks/quill',body={'for_minutes':10}).status_code,200)
        self.assertEqual(storage.get_house_check('quill')['mode'],'always')
        r=self.call('POST','/checks/quill',body={'for_minutes':1})
        self.assertEqual(r.status_code,200,r.text); self.assertEqual(storage.get_house_check('quill')['mode'],'ask')

    def test_answer_race_and_adult_recipients(self):
        aid=storage.save_house_ask(dict(check_id='quill',opened_ts=time.time(),state='open',recipients=['parent','adult'],text='Quill lamp?'))
        self.settings['house_watch_adults']=True
        self.assertEqual(len(self.call('GET','/asks','adult').json()['asks']),1)
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            results=list(pool.map(lambda _: self.call('POST',f'/asks/{aid}/answer',body={'answer':'not_now'}),range(2)))
        self.assertEqual(sorted(r.status_code for r in results),[200,409])
        self.assertIn('Quill',next(r for r in results if r.status_code==409).json()['detail'])

    def test_overview_cost_no_history(self):
        for i in range(199): storage.save_house_check({**self.c,'id':f'quill{i}'})
        self.rows.extend(dict(entity_id=f'light.testerson{i}',name=f'Testerson {i}',domain='light',state='on',_state={}) for i in range(2999))
        with patch.object(ha_api,'read_history',side_effect=AssertionError('overview read history')):
            start=time.perf_counter(); r=self.call('GET',''); elapsed=time.perf_counter()-start
        self.assertEqual(r.status_code,200,r.text)
        print(f'OVERVIEW: {elapsed:.3f}s, {len(r.content)} bytes, 200 checks / 3000 entities')


if __name__ == '__main__': unittest.main()
