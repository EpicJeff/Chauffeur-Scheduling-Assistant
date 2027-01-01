"""Replay scheduling and optimistic edits on the invented Quill house."""
from harness import check
import threading
import time
import unittest
from copy import deepcopy
from unittest.mock import patch
import test_house_watch_endpoints as endpoints
from services import house_finder as finder, house_learned as learned, house_watch as watch, storage, control_rules, ha_api


class Fixes(unittest.TestCase):
    setUp = endpoints.Endpoints.setUp
    call = endpoints.Endpoints.call

    def test_final_fallback_ended_list_and_status(self):
        aid=storage.save_house_ask(dict(check_id='quill',opened_ts=time.time(),state='answered',recipients=['parent'],text='Quill?',auto=True))
        watch._fallback(storage.get_house_ask(aid),storage.get_house_check('quill'),'Please choose again.')
        watch._end_asks('quill')
        r=self.call('GET','/asks')
        self.assertEqual(r.status_code,200,r.text)
        storage.update_house_ask(aid,{'result_status':'not confirmed'})
        self.assertEqual(learned.asks(control_rules.Who('parent','parent',None,True))['asks'][0]['result_status'],'not confirmed')

    def test_final_always_and_disable_require_proof(self):
        storage.update_house_check('quill',{'importance':'urgent'})
        who=control_rules.Who('parent','parent',None,False)
        aid=storage.save_house_ask(dict(check_id='quill',opened_ts=time.time(),state='open',recipients=['parent'],text='Quill?'))
        with patch.object(control_rules,'who_from_request',return_value=who), patch.object(watch,'reload'), patch.object(watch,'_submit'):
            for path,body in [('/checks/quill',{'mode':'always'}),('/asks/'+aid+'/answer',{'answer':'always'}),('/settings',{'enabled':False})]:
                r=self.call('POST',path,body=body)
                self.assertEqual((r.status_code,r.json().get('needs')),(403,'pin'),r.text)
            self.assertEqual(watch.set_mode('quill','always',who).get('needs'),'pin')
            with self.assertRaises(learned.Refusal): learned.tool(who,{'action':'set_mode','check':'quill','mode':'always'})
        self.assertEqual(storage.get_house_check('quill')['mode'],'ask')
        self.assertEqual(storage.get_house_ask(aid)['state'],'open')
        self.assertTrue(self.settings['house_watch_enabled'])

    def test_final_general_settings_refusal_shape_and_off_exception(self):
        who=control_rules.Who('parent','parent',None,False)
        storage.update_house_check('quill',{'importance':'urgent'})
        with patch.object(control_rules,'who_from_request',return_value=who):
            r=self.client.post('/api/settings',json={'house_watch_enabled':False},headers={'X-Member-Token':self.tokens['parent']})
            self.assertEqual((r.status_code,r.json().get('needs')),(403,'pin'),r.text)
            self.assertEqual(r.json()['detail'],'Set a PIN in your profile to confirm who you are.')
            storage.update_house_check('quill',{'mode':'off'})
            r=self.call('POST','/settings',body={'enabled':False})
            self.assertEqual(r.status_code,200,r.text)

    def test_final_automatic_urgent_light_announces(self):
        storage.update_house_check('quill',{'importance':'urgent'})
        for auto,expected in ((True,1),(False,0)):
            aid=storage.save_house_ask(dict(check_id='quill',opened_ts=time.time(),state='answered',recipients=['parent'],text='Quill?',auto=auto))
            with patch.object(watch,'_notify') as notify: watch._finish(aid,'done','Off.')
            self.assertEqual(notify.call_count,expected)

    def test_final_silent_edit_releases_only_unsent_episode(self):
        for state,sent,cleared in [('silent',False,True),('silent',True,False),('open',True,False),('open',False,True)]:
            storage.house_asks_table.truncate()
            aid=storage.save_house_ask(dict(check_id='quill',opened_ts=time.time(),state=state,recipients=['parent'],question_sent=sent,text='Quill?'))
            storage.update_house_check('quill',{'episode':aid})
            storage.save_house_ask(dict(check_id='quill',opened_ts=time.time(),state='silent',recipients=['parent'],text='Old unsent question'))
            fields={}; learned._edit_evidence(storage.get_house_check('quill'),fields,'ask')
            self.assertEqual('episode' in fields,cleared)

    def test_final_silent_question_with_recipients_is_unsent(self):
        from types import SimpleNamespace
        now=watch.dt.datetime.now()
        a=watch._make_ask(storage.get_house_check('quill'),now,{},SimpleNamespace(people={}),now.timestamp(),'Quiet hours')
        self.assertEqual(a['state'],'silent'); self.assertTrue(a['recipients'])
        fields={}; learned._edit_evidence(storage.get_house_check('quill'),fields,'ask')
        self.assertIn('episode',fields)
        storage.update_house_ask(a['id'],{'state':'open'})
        with patch.object(watch,'_send',lambda *args:None): watch._notify(storage.get_house_ask(a['id']))
        self.assertTrue(storage.get_house_ask(a['id'])['question_sent'])
        storage.update_house_ask(a['id'],{'state':'silent'})
        fields={}; learned._edit_evidence(storage.get_house_check('quill'),fields,'ask')
        self.assertNotIn('episode',fields)

    def test_final_disabled_overview_uses_cached_connection(self):
        storage.house_checks_table.truncate(); self.settings['house_watch_enabled']=False
        with patch.object(ha_api,'states_unreachable',return_value=True), patch.object(learned.house,'_catalogue') as read:
            self.assertFalse(learned.overview(control_rules.Who('parent','parent',None,True))['connected']); read.assert_called_once()

    def test_final_overview_tries_again_after_a_failed_read(self):
        ha_api._states_cache['failed']=True
        def read(*a,**k): ha_api._states_cache['failed']=False; return []
        try:
            with patch.object(learned.house,'_catalogue',side_effect=read):
                self.assertTrue(learned.overview(control_rules.Who('parent','parent',None,True))['connected'])
        finally: ha_api._states_cache['failed']=False

    def test_final_off_while_off_needs_no_proof(self):
        storage.update_house_check('quill',{'importance':'urgent'}); self.settings['house_watch_enabled']=False
        learned.authorize_settings(control_rules.Who('parent','parent',None,False),{'enabled':False})
        self.settings['house_watch_enabled']=True
        with self.assertRaises(learned.Refusal): learned.authorize_settings(control_rules.Who('parent','parent',None,False),{'enabled':False})

    def tearDown(self):
        finder.stop()
        worker=finder._replay_worker
        if worker: worker.join(3)

    def test_one_waiting_batch_after_look(self):
        finder.start()
        entered=threading.Event(); batches=[]
        def replay(ids,halt): batches.append(ids); entered.set()
        with patch.object(finder,'_retest',side_effect=replay):
            finder._lock.acquire()
            try:
                for i in range(10): finder.retest(['quill'])
                worker=finder._replay_worker
                self.assertTrue(worker.is_alive())
                self.assertFalse(finder.status()['running'])
                self.assertFalse(entered.is_set())
            finally: finder._lock.release()
            self.assertTrue(entered.wait(3))
            worker.join(3)
        self.assertEqual(batches,[{'quill'}])

    def test_reload_obeys_last_setting(self):
        first=threading.Event()
        original=watch._settings
        self.settings['house_watch_enabled']=False
        def settings():
            value=original()
            if not value['enabled']: first.set()
            return value
        with patch.object(watch,'_settings',side_effect=settings), patch.object(watch,'stop') as stop, patch.object(watch,'start'):
            with watch._lifecycle:
                worker=threading.Thread(target=watch.reload)
                worker.start()
                self.assertTrue(first.wait(2))
                self.settings['house_watch_enabled']=True
            worker.join(3)
            self.assertFalse(worker.is_alive())
            stop.assert_not_called()

    def test_plain_state_words_and_replay_days(self):
        cases=[('binary_sensor.quill','door','on','is open'),('binary_sensor.quill','moisture','off','is dry'),('binary_sensor.quill','smoke','on','detects smoke'),('binary_sensor.quill','carbon_monoxide','off','detects no carbon monoxide'),('binary_sensor.quill','occupancy','on','sees someone'),('lock.quill',None,'locked','is locked'),('media_player.quill',None,'paused','is paused'),('sensor.quill',None,'IDLE_NOW','is idle now')]
        for eid,dc,state,expected in cases:
            result=learned._state_words('Quill',{'type':'state','entity_id':eid,'states':[state]},{'device_class':dc})
            self.assertEqual(result,'Quill '+expected)
        self.assertEqual(learned._state_words('Quill',{'type':'above','entity_id':'sensor.quill','value':27},{'unit_of_measurement':'°C'}),'Quill is above 27 °C')
        storage.update_house_check('quill',{'replay':{'status':'frequent','days':7,'asks_count':50,'asks_days':3,'asks':[{'at':'2027-01-01T12:00:00'}]}})
        result=learned.overview(control_rules.Who('parent','parent',None,True))
        self.assertEqual(result['checks'][0]['silent_reason'],'Would have asked on 3 of 7 days')

    def test_included_adult_can_answer_but_not_edit(self):
        self.settings['house_watch_adults']=True
        aid=storage.save_house_ask(dict(check_id='quill',opened_ts=time.time(),state='open',recipients=['adult'],text='Quill lamp?'))
        self.assertEqual(self.call('POST','/checks/quill','adult',{'importance':'minor'}).status_code,403)
        r=self.call('POST',f'/asks/{aid}/answer','adult',{'answer':'not_now'})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(storage.get_house_ask(aid)['answered_by'],'adult')

    def test_general_settings_preserve_concurrent_watch_change(self):
        import main
        # An ordinary settings field is validated after the route's first read.
        calls=0
        def get_settings():
            nonlocal calls
            calls+=1
            if calls>=2: self.settings.update(house_watch_enabled=False,house_watch_started=False)
            return dict(self.settings)
        with patch.object(storage,'get_settings',side_effect=get_settings):
            r=self.client.post('/api/settings',json={},headers={'X-Member-Token':self.tokens['parent']})
        self.assertEqual(r.status_code,200,r.text)
        self.assertFalse(self.settings['house_watch_enabled'])
        self.assertFalse(self.settings['house_watch_started'])

    def test_general_settings_never_restore_an_older_choice(self):
        # Someone turns watching off between this save's own On and its last write.
        original=learned.apply_settings
        def apply(values):
            result=original(values)
            self.settings['house_watch_enabled']=False
            return result
        with patch.object(learned,'apply_settings',side_effect=apply), patch.object(storage,'get_settings',side_effect=lambda: dict(self.settings)):
            r=self.client.post('/api/settings',json={'house_watch_enabled':True},headers={'X-Member-Token':self.tokens['parent']})
        self.assertEqual(r.status_code,200,r.text)
        self.assertFalse(self.settings['house_watch_enabled'])

    def test_shorter_hours_on_an_alarm_need_proof(self):
        storage.update_house_check('quill',{'importance':'urgent'})
        for proven,status in ((False,403),(True,200)):
            with patch.object(control_rules,'who_from_request',return_value=control_rules.Who('parent','parent',None,proven)), patch.object(finder,'retest'):
                r=self.call('POST','/checks/quill',body={'for_minutes':1440})
            self.assertEqual(r.status_code,status,r.text)
            self.assertEqual(storage.get_house_check('quill')['for_minutes'],1440 if proven else 5)

    def test_widened_always_says_why_it_asks_again(self):
        storage.update_house_check('quill',{'mode':'always','always_by':'parent'})
        with patch.object(finder,'retest'):
            r=self.call('POST','/checks/quill',body={'for_minutes':1})
        self.assertEqual(r.json()['check']['mode'],'ask')
        self.assertIn('act more often',r.json()['message'])

    def test_replay_result_does_not_refuse_an_answer_or_off(self):
        who=control_rules.Who('parent','parent',None,True)
        aid=storage.save_house_ask(dict(check_id='quill',opened_ts=time.time(),state='open',recipients=['parent'],text='Quill lamp?'))
        def busy(c):
            storage.update_house_check('quill',{'replay':{'status':'ready','days':9,'asks':[]}})
            return False
        with patch.object(watch,'_busy',side_effect=busy), patch.object(watch,'reload'):
            self.assertNotIn('error',watch.answer(aid,'not_now',who))
        recipients=watch._recipients; calls=[]
        original=storage.get_house_check
        def get(cid):
            row=original(cid); calls.append(cid)
            if len(calls)==1: storage.update_house_check('quill',{'replay':{'status':'ready','days':10,'asks':[]}})
            return row
        with patch.object(storage,'get_house_check',side_effect=get), patch.object(watch,'reload'):
            self.assertNotIn('error',watch.set_mode('quill','off',who))
        self.assertEqual(storage.get_house_check('quill')['mode'],'off')

    def test_choosing_ask_again_is_a_persons_choice(self):
        with patch.object(watch,'reload'):
            self.call('POST','/checks/quill',body={'mode':'ask'})
        self.assertEqual(storage.get_house_check('quill')['changed_by'],'parent')

    def test_panel_is_sent_to_a_phone(self):
        from services import agent_tools_v2 as tools, access
        result=tools.house_watch(action='forget',check='quill',acting_member=access.HOUSE,source='pwa')
        self.assertEqual(result['status'],'refused')
        self.assertIn('your own phone',result['message'])

    def test_settings_executes_reload(self):
        with patch.object(learned,'background',side_effect=lambda fn,*args:fn(*args)), patch.object(watch,'reload',wraps=watch.reload) as reload, patch.object(watch,'start'):
            r=self.call('POST','/settings',body={'adults':True})
        self.assertEqual(r.status_code,200,r.text)
        reload.assert_called_once()

    def test_evidence_removed_for_away_and_added_for_place(self):
        p=dict(id='quill-place',name='Quill Room',outdoor=False,by_person=False,sources=[],signs=['light.quill'])
        storage.save_house_place(p)
        storage.update_house_check('quill',{'mode':'always','conditions':self.c['conditions']+[{'type':'nobody_home'}]})
        with patch.object(finder,'retest') as replay:
            r=self.call('POST','/places/quill-place',body={'outdoor':True})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()['reverted'],['Quill lamp'])
        self.assertEqual(storage.get_house_check('quill')['mode'],'ask')
        replay.assert_called_once_with(['quill'])
        storage.update_house_check('quill',{'mode':'always','conditions':self.c['conditions']+[{'type':'place_empty','place_id':'quill-place'}]})
        self.rows.append(dict(entity_id='light.testerson',name='Testerson lamp',domain='light',state='on',_state={}))
        with patch.object(finder,'retest'):
            r=self.call('POST','/places/quill-place',body={'signs':['light.quill','light.testerson']})
        self.assertEqual(r.json()['automatic'],['Quill lamp'])
        self.assertEqual(storage.get_house_check('quill')['mode'],'always')

    def test_stop_discards_waiting_replay(self):
        finder.start()
        with patch.object(finder,'_retest') as replay:
            finder._lock.acquire()
            try:
                finder.retest(['quill']); worker=finder._replay_worker
                finder.stop()
            finally: finder._lock.release()
            worker.join(3)
            replay.assert_not_called()

    def test_look_waits_for_replay_and_night_is_not_claimed(self):
        import test_house_finder as fixture
        with fixture.Fake() as house:
            finder.start()
            entered=threading.Event(); release=threading.Event(); looked=threading.Event(); results=[]
            def replay(ids,halt): entered.set(); release.wait(3)
            def look():
                results.append(finder.look_again(house.who)); looked.set()
            with patch.object(finder,'_retest',side_effect=replay):
                finder.retest(['quill'])
                replay_worker=finder._replay_worker
                self.assertTrue(entered.wait(2))
                self.assertFalse(finder.status()['running'])
                self.assertFalse(finder.nightly(fixture.NOW)['due'])
                self.assertFalse(storage.get_app_state(finder._NIGHT))
                worker=threading.Thread(target=look); worker.start()
                self.assertFalse(looked.wait(.05))
                release.set(); worker.join(3); replay_worker.join(3)
            self.assertTrue(looked.is_set())
            self.assertNotIn('error',results[0])

    def test_stopped_running_replay_never_saves(self):
        finder.start()
        entered=threading.Event(); release=threading.Event()
        before=storage.get_house_check('quill')
        def test(now,proposals,*args):
            entered.set(); release.wait(3)
            for old,candidate in proposals: candidate['replay']={'status':'frequent'}
            return proposals
        with patch.object(finder,'_test_proposals',side_effect=test), patch.object(watch,'reload'):
            finder.retest(['quill']); worker=finder._replay_worker
            self.assertTrue(entered.wait(2))
            finder.stop(); release.set(); worker.join(3)
        self.assertEqual(storage.get_house_check('quill'),before)

    def test_unread_replay_is_explained_and_keeps_speaking(self):
        finder.start()
        storage.update_house_check('quill',{'switched_on':True})
        for unreachable in (False,True):
            with patch.object(ha_api,'read_history',return_value=None), patch.object(ha_api,'states_unreachable',return_value=unreachable), patch.object(watch,'reload'):
                finder._retest(['quill'],finder._halt)
            c=storage.get_house_check('quill')
            self.assertEqual(c['replay']['status'],'untested')
            self.assertEqual(c['replay']['reason'],'Home Assistant gave no history to test this with.')
            self.assertTrue(c['switched_on'])

    def test_first_look_without_rooms_retries_after_toggle(self):
        who=control_rules.Who('parent','parent',None,True)
        queued=[]
        storage.set_app_state('house.learned.look_finished',False)
        learned._looking=False; learned._retry_first=False
        try:
            with patch.object(learned,'background',side_effect=lambda fn,*args:queued.append((fn,args))), patch.object(finder,'status',return_value={'running':False,'rooms_done':0,'last_error':None}), patch.object(finder,'look_again',return_value={'changed':False}):
                learned.launch(who)
                learned.apply_settings({'enabled':False})
                learned.apply_settings({'enabled':True})
                run,args=next((fn,args) for fn,args in queued if fn.__name__=='run')
                run(*args)
                self.assertFalse(storage.get_app_state('house.learned.look_finished',False))
                self.assertEqual(sum(fn.__name__=='run' for fn,args in queued),2)
        finally: learned._looking=False; learned._retry_first=False

    def test_replay_cannot_save_over_edit(self):
        finder.start()
        def test(now,proposals,*args):
            old,candidate=proposals[0]
            candidate['replay']={'status':'frequent'}
            learned.edit_check(control_rules.Who('parent','parent',None,True),'quill',{'importance':'minor'})
            return [(old,candidate)]
        with patch.object(finder,'_test_proposals',side_effect=test), patch.object(watch,'reload'):
            result=finder._retest(['quill'],finder._halt)
        self.assertEqual(result,{'changed':0})
        self.assertEqual(storage.get_house_check('quill')['replay'],self.c['replay'])

    def test_catalogue_not_under_lock_and_racing_edit_wins(self):
        def catalogue():
            self.assertFalse(storage.db_lock._is_owned())
            storage.update_house_check('quill',{'for_minutes':12})
            return self.rows
        with patch.object(learned.house,'_catalogue',side_effect=catalogue):
            r=self.call('POST','/checks/quill',body={'for_minutes':10})
        self.assertEqual(r.status_code,409,r.text)
        self.assertEqual(storage.get_house_check('quill')['for_minutes'],12)

    def test_hours_always_keeps_episode_and_fresh_choice(self):
        aid=storage.save_house_ask(dict(check_id='quill',opened_ts=time.time(),state='open',recipients=['parent'],text='Quill lamp?'))
        storage.update_house_check('quill',{'mode':'always','episode':'quill-episode'})
        allowed=control_rules.Decision(True,None,(),'')
        with patch.object(watch,'_permission',return_value=allowed), patch.object(finder,'retest') as replay, patch.object(watch,'reload'):
            r=self.call('POST','/checks/quill',body={'mode':'always','for_minutes':1})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(storage.get_house_check('quill')['mode'],'always')
        self.assertEqual(storage.get_house_check('quill')['episode'],'quill-episode')
        self.assertEqual(storage.get_house_ask(aid)['state'],'open')
        replay.assert_called_once_with(['quill'])


if __name__=='__main__': unittest.main()
