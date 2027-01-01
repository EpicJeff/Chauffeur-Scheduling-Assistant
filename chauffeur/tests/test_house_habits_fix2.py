"""Review regressions using invented logbook and clock evidence."""
import datetime as dt
import unittest
from harness import check
from unittest.mock import patch
from contextlib import ExitStack
from copy import deepcopy
from services import house_checks as checks, house_habits as habits
from services import house_finder as finder, house_watch as watch, storage, ha_api
from test_house_habits import evidence, find, NOW, ROW

class Fix2(unittest.TestCase):
    def setUp(self):
        for table in (storage.house_checks_table,storage.house_asks_table,storage.app_state_table,storage.db.table('house_devices')): table.truncate()

    def habit(self):
        c=next(c for c in find(evidence()) if c['action']['service']=='light.turn_off')
        return {**c,'id':c['identity'],'mode':'ask','retired':False,'changed_ts':1}

    def test_manual_thresholds_and_last_time(self):
        self.assertFalse(find(evidence(7)))
        rows=evidence(8)
        dates=sorted({dt.datetime.fromisoformat(r['when']).date() for r in rows if r.get('context_user_id')})
        self.assertTrue(find(rows))
        self.assertFalse(find([r for r in rows if not r.get('context_user_id') or dt.datetime.fromisoformat(r['when']).date() in dates[-5:]]))
        for cause in ('script','scene'):
            self.assertFalse(find([{**r,'context_domain':cause} for r in evidence()]))
        early=[]
        for r in evidence():
            if r.get('context_user_id') and r['state']=='off':
                at=dt.datetime.fromisoformat(r['when'])
                early.extend([{**r,'when':(at-dt.timedelta(hours=4)).isoformat()},
                              {**r,'state':'on','when':(at-dt.timedelta(hours=3)).isoformat()}])
            early.append(r)
        c=next(c for c in find(early) if c['action']['service']=='light.turn_off')
        self.assertEqual(c['habit']['around'],'23:00')
        window=c['conditions'][1]
        self.assertEqual(window,dict(type='between',start='23:05',end='01:05'))
        rounded=next(c for c in find(evidence(minutes=[1,2,3])) if c['action']['service']=='light.turn_off')
        self.assertEqual(rounded['conditions'][1]['start'],'23:05')
        for fields in ({'mode':'always'},{'changed_by':'quill'},{'edited_by_person':True}):
            self.assertTrue(habits.touched({**c,'id':'q',**fields}))
        self.assertTrue(habits.touched({**c,'id':'q'},[dict(check_id='q',answer='not_now')]))

    def test_finder_own_and_nightly_and_edit(self):
        c=self.habit(); storage.save_house_check(c)
        storage.save_house_ask(dict(id='ask',check_id=c['id'],opened_ts=1,call_attempted=True,call_attempted_ts=123))
        storage.save_house_device(dict(id='light.other',attempt_ts=456))
        captured=[]
        with ExitStack() as stack:
            stack.enter_context(patch.object(finder,'_guard'))
            stack.enter_context(patch.object(ha_api,'read_logbook',return_value=[]))
            stack.enter_context(patch.object(watch,'offer_habits'))
            stack.enter_context(patch.object(habits,'find',side_effect=lambda rows,raw,now,own:captured.extend(own) or []))
            stack.enter_context(patch.object(finder,'_test_proposals',side_effect=lambda now,proposals,*args:proposals))
            finder._habits(NOW,[ROW],None,[],[],None,False)
            self.assertIn(('light.quill',123),captured); self.assertIn(('light.other',456),captured)
            self.assertEqual(storage.get_house_check(c['id']).get('habit_missing',0),0)
            finder._habits(NOW,[ROW],None,[],[],None,True)
            self.assertEqual(storage.get_house_check(c['id'])['habit_missing'],1)
        def edit(now,proposals,*args):
            storage.update_house_check(c['id'],dict(changed_ts=200,changed_by='quill',mode='always'))
            return proposals
        with patch.object(finder,'_guard'), patch.object(ha_api,'read_logbook',return_value=evidence()), patch.object(finder,'_test_proposals',side_effect=edit), patch.object(watch,'offer_habits'):
            finder._habits(NOW,[ROW],None,[],[],None,False)
        self.assertEqual(storage.get_house_check(c['id'])['changed_ts'],200)
        self.assertEqual(storage.get_house_check(c['id'])['mode'],'always')

    def test_parent_claims_and_stop(self):
        c=self.habit(); storage.save_house_check(c)
        parents=[dict(id='quill',role='parent'),dict(id='testerson',role='parent')]
        sent=[]; quiet={'testerson'}
        from services import family_digest
        watch._halt.clear(); watch._closing=False
        with patch.object(watch,'_settings',return_value=dict(enabled=True,started=True,sensitivity='medium',quiet_start='22:00',quiet_end='06:00')), patch.object(watch,'_recipients',return_value=parents), patch.object(watch,'_send',side_effect=lambda m,v:sent.append(m['id'])), patch.object(family_digest,'in_member_quiet_hours',side_effect=lambda m,n:m['id'] in quiet):
            watch._halt.set()
            try: watch.offer_habits(NOW)
            finally: watch._halt.clear()
            self.assertEqual(sent,[])
            watch.offer_habits(NOW); self.assertEqual(sent,['quill'])
            # Waiting for a quiet parent, a pass every few seconds writes nothing.
            with patch.object(storage,'set_app_state',side_effect=AssertionError('idle write')), patch.object(storage,'update_house_check',side_effect=AssertionError('idle write')):
                watch.offer_habits(NOW)
            # Lose all per-check flags; durable ledger must still prevent repeats.
            storage.update_house_check(c['id'],dict(habit_offer_sent=False,habit_offer_complete=False))
            quiet.clear(); watch.offer_habits(NOW)
            self.assertEqual(sent,['quill','testerson'])
            watch.offer_habits(NOW); self.assertEqual(sent,['quill','testerson'])
        storage.update_house_check(c['id'],dict(habit_offer_complete=False,mode='always'))
        with patch.object(storage,'get_app_state',side_effect=AssertionError('idle ledger read')):
            watch.offer_habits(NOW,storage.get_house_checks())

    def test_second_parent_loses_offer_after_person_chooses(self):
        from services import family_digest
        for choice in ('always','retired','answered'):
            self.setUp(); c=self.habit(); storage.save_house_check(c)
            quiet={'testerson'}; sent=[]
            parents=[dict(id='quill',role='parent'),dict(id='testerson',role='parent')]
            watch._halt.clear(); watch._closing=False
            with patch.object(watch,'_settings',return_value=dict(enabled=True,started=True,sensitivity='medium',quiet_start='22:00',quiet_end='06:00')), patch.object(watch,'_recipients',return_value=parents), patch.object(watch,'_send',side_effect=lambda m,v:sent.append(m['id'])), patch.object(family_digest,'in_member_quiet_hours',side_effect=lambda m,n:m['id'] in quiet):
                watch.offer_habits(NOW)
                if choice=='always': storage.update_house_check(c['id'],dict(mode='always'))
                elif choice=='retired': storage.update_house_check(c['id'],dict(retired=True))
                else: storage.save_house_ask(dict(id='answered',check_id=c['id'],opened_ts=1,state='answered',answer='not_now'))
                quiet.clear(); watch.offer_habits(NOW)
                self.assertEqual(sent,['quill'],choice)

    def test_offer_words_and_logbook_information(self):
        c=self.habit(); c['title']='Turn off Kitchen TV at 23:05'
        c['conditions'].append(dict(type='weekday',days=list(checks.WEEKDAYS[:5])))
        c['habit']['days']=list(checks.WEEKDAYS[:5])
        storage.save_house_check(c); sent=[]; watch._halt.clear(); watch._closing=False
        from services import family_digest
        with patch.object(watch,'_settings',return_value=dict(enabled=True,started=True,sensitivity='medium',quiet_start='22:00',quiet_end='06:00')), patch.object(watch,'_recipients',return_value=[dict(id='quill',role='parent')]), patch.object(watch,'_send',side_effect=lambda m,v:sent.append(v['text'])), patch.object(family_digest,'in_member_quiet_hours',return_value=False):
            watch.offer_habits(NOW)
            self.assertIn('Kitchen TV',sent[0])
            self.assertIn('Monday to Friday nights',sent[0])
            self.setUp(); storage.save_house_check(c)
            storage.save_house_check({**c,'id':'another','identity':'another'})
            watch.offer_habits(NOW)
            self.assertEqual(sent[-1],'I noticed 2 habits. Want me to take some over?')
        before=storage.get_house_checks()
        with patch.object(finder,'_guard'), patch.object(ha_api,'read_logbook',return_value=None):
            self.assertFalse(finder._habits(NOW,[ROW],None,[],[],None,True))
        self.assertEqual(finder.status()['habits_info'],"Habits could not be checked this time.")
        self.assertEqual(storage.get_house_checks(),before)

    def test_pass_offers_after_checks_and_isolated(self):
        c=self.habit(); storage.save_house_check(c); calls=[]
        watch._last_prune=NOW.timestamp()
        with patch.object(watch,'_settings',return_value={'enabled':True}), patch.object(ha_api,'get_states',return_value=[]), patch.object(ha_api,'states_unreachable',return_value=False), patch.object(watch,'_clear_devices'), patch.object(watch,'_snapshot',return_value=checks.World(NOW)), patch.object(watch,'_members',return_value=[]), patch.object(watch,'_tick_check',side_effect=lambda *a:calls.append('check')), patch.object(watch,'offer_habits',side_effect=lambda *a:calls.append('offer') or (_ for _ in ()).throw(ValueError('offer'))), patch.object(watch,'_log_once') as logged:
            watch.tick(NOW)
            self.assertEqual(calls,['check','offer'])
            self.assertTrue(logged.called)

    def test_offer_exception_does_not_fail_finder(self):
        with patch.object(finder,'_guard'), patch.object(ha_api,'read_logbook',return_value=evidence()), patch.object(finder,'_test_proposals',side_effect=lambda now,p,*args:p), patch.object(watch,'offer_habits',side_effect=ValueError('offer')), patch.object(watch,'_log_once') as logged:
            self.assertTrue(finder._habits(NOW,[ROW],None,[],[],None,False))
            self.assertTrue(logged.called)

    def test_condition_timestamp_and_stale_mode(self):
        c=self.habit(); storage.save_house_check(c)
        from services import control_rules
        who=control_rules.Who('parent','quill',None,True)
        with patch.object(watch,'_recipients',return_value=[dict(id='quill')]):
            storage.update_house_check(c['id'],dict(changed_ts=2))
            self.assertEqual(watch.set_mode(c['id'],'off',who,shown=1)['error'],'This check just changed. Look again.')
            self.assertEqual(storage.get_house_check(c['id'])['mode'],'ask')
            self.assertNotIn('error',watch.set_mode(c['id'],'off',who))
        storage.house_checks_table.truncate(); storage.save_house_check(c)
        with patch.object(finder,'_guard'), patch.object(ha_api,'read_logbook',return_value=evidence(minutes=[10,15,20])), patch.object(finder,'_test_proposals',side_effect=lambda now,p,*args:p), patch.object(watch,'offer_habits'):
            finder._habits(NOW,[ROW],None,[],[],None,False)
        self.assertEqual(storage.get_house_check(c['id'])['changed_ts'],NOW.timestamp())
        storage.update_house_check(c['id'],dict(changed_ts=99))
        with patch.object(finder,'_guard'), patch.object(ha_api,'read_logbook',return_value=evidence(minutes=[10,15,20])), patch.object(finder,'_test_proposals',side_effect=lambda now,p,*args:p), patch.object(watch,'offer_habits'):
            finder._habits(NOW,[ROW],None,[],[],None,False)
        self.assertEqual(storage.get_house_check(c['id'])['changed_ts'],99)

    def test_quiet_untouched_and_bad_member_hours(self):
        c={**self.habit(),'importance':'urgent','replay':{'status':'ready'}}
        settings=dict(enabled=True,started=True,sensitivity='high',quiet_start='22:00',quiet_end='06:00')
        with patch.object(watch,'_settings',return_value=settings):
            self.assertIsNotNone(watch._reason(c,NOW))
            c['habit_offer_sent']=True
            self.assertIsNone(watch._reason(c,NOW))
            self.assertIsNotNone(watch._reason(c,NOW.replace(hour=23)))
            c['changed_by']='quill'
            self.assertIsNone(watch._reason(c,NOW.replace(hour=23)))
        from services import family_digest
        c=self.habit(); storage.save_house_check(c); watch._halt.clear(); watch._closing=False
        parents=[dict(id='quill',role='parent'),dict(id='testerson',role='parent')]; sent=[]
        with patch.object(watch,'_settings',return_value=settings), patch.object(watch,'_recipients',return_value=parents), patch.object(family_digest,'in_member_quiet_hours',side_effect=ValueError('bad hours')), patch.object(watch,'_send',side_effect=lambda m,v:sent.append(m['id'])):
            watch.offer_habits(NOW)
        self.assertEqual(sent,['quill','testerson'])

    def test_ambiguous_windows_refused(self):
        c=self.habit(); c['conditions'].append(dict(type='weekday',days=['fri']))
        c['conditions'].append(dict(type='between',start='00:00',end='01:00'))
        with self.assertRaises(ValueError): checks.validate(c,{'light.quill':{}})

    def test_drive_accepted_and_unknown_page(self):
        c=self.habit()
        for condition in (dict(type='first_drive_before',time='08:00'),dict(type='drive_within',minutes=60)):
            raw={**c,'conditions':c['conditions']+[condition]}
            proposals,_=finder._proposals(NOW,None,None,[],{'light.quill':{}},[],[],[],{},[dict(checks=[raw],narrow=[])],lambda x:None)
            self.assertEqual(len(proposals),1)
            self.assertIn(condition,proposals[0][1]['conditions'])
        from services import house_learned as learned, house, control_rules
        c['conditions'].append(dict(type='future_condition'))
        storage.save_house_check(c)
        who=control_rules.Who('parent','quill',None,True)
        with patch.object(learned,'person'), patch.object(ha_api,'mode',return_value='external'), patch.object(ha_api,'states_unreachable',return_value=False), patch.object(house,'_catalogue',return_value=[{**ROW,'state':'on'}]), patch.object(storage,'get_all_members',return_value=[]):
            row=learned.overview(who)['checks'][0]
            self.assertIn('A condition this page does not know',row['watches'])


    def test_window_day_and_manual_override(self):
        for days in (list(checks.WEEKDAYS[:5]), list(checks.WEEKDAYS[5:])):
            c=dict(source='habit', action=dict(entity_id='light.quill'), conditions=[
                dict(type='state',entity_id='light.quill',states=['on']),
                dict(type='between',start='23:05',end='01:05'), dict(type='weekday',days=days)])
            for date in (dt.datetime(2027,1,1,23,30),dt.datetime(2027,1,2,0,30),dt.datetime(2027,1,4,0,30)):
                opened=date.replace(hour=23,minute=5)-dt.timedelta(days=date.hour<1)
                w=checks.World(date,states={'light.quill':'on'},since={'light.quill':opened-dt.timedelta(hours=1)})
                self.assertEqual(checks.evaluate(c,w),checks.WEEKDAYS[opened.weekday()] in days)
                w.since['light.quill']=date-dt.timedelta(minutes=1)
                self.assertFalse(checks.evaluate(c,w))
                w.since={}
                self.assertIsNot(checks.evaluate(c,w),True)

    def test_replay_and_wake_after_midnight(self):
        from services import house_replay
        c=self.habit(); c['conditions'].append(dict(type='weekday',days=list(checks.WEEKDAYS[:5])))
        start=dt.datetime(2027,1,1,22); end=dt.datetime(2027,1,2,2)
        result=house_replay.replay(c,{'light.quill':[(start,'on')]},{},[],start,end)
        self.assertEqual(result['asks'][0]['at'],dt.datetime(2027,1,1,23,5).isoformat())
        self.assertEqual(result['asks'][0]['until'],dt.datetime(2027,1,2,1,5).isoformat())
        after=dt.datetime(2027,1,2,0,1)
        self.assertEqual(watch._next_boundary(c,after,{}),dt.datetime(2027,1,2,1,5).timestamp())
        changed=dt.datetime(2027,1,1,23,30)
        result=house_replay.replay(c,{'light.quill':[(start,'on'),(changed,'off'),(changed+dt.timedelta(minutes=1),'on')]},{},[],start,end)
        self.assertEqual(len(result['asks']),1)

    def test_dusk_and_weekend(self):
        timer=evidence(30,minutes=[0])
        for row in timer:
            at=dt.datetime.fromisoformat(row['when'])
            row['when']=(at+dt.timedelta(minutes=(at.date()-(NOW-dt.timedelta(days=30)).date()).days)).isoformat()
            row.pop('context_user_id',None)
        self.assertFalse(find(timer))
        weekend=evidence(30,weekdays=(5,6))
        sunday=NOW.date()-dt.timedelta(days=1)
        self.assertTrue(find([r for r in weekend if dt.datetime.fromisoformat(r['when']).date()!=sunday]))
        self.assertEqual(habits.MIN_COVERED_DAYS,8)
        self.assertFalse(find([r for r in weekend if dt.datetime.fromisoformat(r['when'])<NOW-dt.timedelta(days=14)]))
        weekdays=evidence(30,weekdays=range(5))
        self.assertTrue(find([r for r in weekdays if dt.datetime.fromisoformat(r['when']).date()<dt.date(2027,1,19)]))

    def test_movement_cause(self):
        rows=[]
        for row in evidence():
            row={**row,'entity_id':'cover.quill'}
            row['state']='open' if row['state']=='on' else 'closed'
            if row['state']=='closed':
                rows.append({**row,'state':'closing','when':(dt.datetime.fromisoformat(row['when'])-dt.timedelta(seconds=15)).isoformat(),'context_domain':'automation'})
                row.pop('context_user_id',None)
            rows.append(row)
        self.assertFalse(habits.find([{**ROW,'entity_id':'cover.quill','domain':'cover'}],rows,NOW))

    def test_movement_person_and_final_cause(self):
        rows=[]
        for row in evidence(minutes=[0]):
            row={**row,'entity_id':'cover.quill','state':'open' if row['state']=='on' else 'closed'}
            row.pop('context_user_id',None)
            if row['state']=='closed':
                rows.append({**row,'state':'closing','when':(dt.datetime.fromisoformat(row['when'])-dt.timedelta(seconds=15)).isoformat(),'context_user_id':'quill'})
            rows.append(row)
        device={**ROW,'entity_id':'cover.quill','domain':'cover'}
        self.assertTrue(habits.find([device],rows,NOW))
        # A new final cause overrides the carried person; now it is an unnamed timer.
        for row in rows:
            if row['state']=='closed': row['context_domain']='device'
        self.assertFalse(habits.find([device],rows,NOW))
        for row in rows:
            if row['state']=='closed': row['context_user_id']='testerson'
        self.assertTrue(habits.find([device],rows,NOW))

if __name__=='__main__': unittest.main()
