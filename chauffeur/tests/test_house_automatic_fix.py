"""Review regressions, using invented devices and offline fixtures."""
from harness import check
import datetime as dt
import random
import time
import unittest
from unittest.mock import patch
from test_house_automatic import START, LIGHT, CAMERA
from test_house_automatic_flow import Flow, Routes, proposal, camera
from test_house_finder import Fake, NOW
from services import house_automatic as auto, house_finder as finder, house_learned as learned, house_watch as watch, storage, control_rules

def series(minutes, count):
    return [(START,'off')]+[x for i in range(count) for x in
        [(START+dt.timedelta(days=i,hours=17),'on'),(START+dt.timedelta(days=i,hours=17,minutes=minutes(i)),'off')]]

class Evidence(unittest.TestCase):
    def test_device_boundaries_and_order(self):
        end=START+dt.timedelta(days=12)
        for n,longs,yes in [(1,1,False),(2,1,False),(4,1,False),(5,1,True),(9,1,True),(10,2,False)]:
            s=[(a+dt.timedelta(minutes=[0,15,-10,7,-5,12,-15,8,-8,14,0,15][max(0,(a.date()-START.date()).days)]),v) for a,v in series(lambda i:45 if i<longs else 3,n)]
            self.assertEqual(auto.judge(LIGHT,[LIGHT,CAMERA],s,{},end) is not None,yes)
        s=series(lambda i:3,8)
        self.assertEqual(auto.judge(LIGHT,[LIGHT,CAMERA],s,{'one':[(START,'away')]},end)['reason'],'device')
        detector=dict(entity_id='binary_sensor.motion',domain='binary_sensor',name='Motion',_device_id='cam',_state={'attributes':{'device_class':'motion'}})
        self.assertIsNone(auto.judge(LIGHT,[LIGHT,detector],[(a+dt.timedelta(minutes=[0,15,-10,7,-5,12,-15,8,-8,14,0,15][max(0,(a.date()-START.date()).days)]),v) for a,v in series(lambda i:45 if i==0 else 3,12)],{},end))

    def test_timer_and_scattered_person(self):
        row={**LIGHT,'_device_id':None}; end=START+dt.timedelta(days=10)
        timer=series(lambda i:360,10)
        self.assertEqual(auto.judge(row,[row],timer,{},end)['reason'],'timer')
        person=[(START,'off')]
        for i,scatter in enumerate([0,15,-10,7,-5,12,-15,8,-8,14]):
            a=START+dt.timedelta(days=i,hours=17,minutes=scatter)
            person.extend([(a,'on'),(a+dt.timedelta(hours=6,minutes=scatter),'off')])
        self.assertIsNone(auto.judge(row,[row],person,{},end))

    def test_routine_person_is_no_timer(self):
        row={**LIGHT,'_device_id':None}; end=START+dt.timedelta(days=10)
        def light(seed,scatter,length,override=False):
            r=random.Random(seed); s=[(START,'off')]
            for i in range(10):
                a=START+dt.timedelta(days=i,hours=6,minutes=30+r.uniform(-scatter,scatter)+(40 if override and i==5 else 0))
                s.extend([(a,'on'),(a+dt.timedelta(minutes=25+r.uniform(-length,length)),'off')])
            return s
        for scatter in (5,7,10,15):
            wrong=sum(auto.judge(row,[row],light(n,scatter,1),{},end) is not None for n in range(200))
            self.assertLessEqual(wrong,4,scatter)
        self.assertTrue(all(auto.judge(row,[row],light(n,.5,.2),{},end)['reason']=='timer' for n in range(50)))
        # One day somebody used the switch does not undo a timer already known.
        once=light(1,.5,.2,True)
        self.assertIsNone(auto.judge(row,[row],once,{},end))
        self.assertFalse(auto.evidence_against(once,[],end,'timer'))
        self.assertTrue(auto.evidence_against(light(1,25,10),[],end,'timer'))

    def test_daytime_absence_says_nothing_about_night_lights(self):
        # Starts only at 18:xx while home; out 08:00 to 17:59 every working day.
        light=[(START,'off')]
        for i in range(10):
            for m in (5,25,45):
                a=START+dt.timedelta(days=i,hours=18,minutes=m); light.extend([(a,'on'),(a+dt.timedelta(minutes=3+i%2*9),'off')])
        out=[(START+dt.timedelta(days=i,hours=8),START+dt.timedelta(days=i,hours=17,minutes=59)) for i in range(10)]
        self.assertFalse(auto.evidence_against(light,out,START+dt.timedelta(days=10),'away'))

    def test_night_rates_and_missing_evenings_keep_yes(self):
        row={**LIGHT,'_device_id':None}; end=START+dt.timedelta(days=10)
        phones=[]; light=[(START,'off')]
        for day in range(10):
            at=START+dt.timedelta(days=day)
            phones.extend([(at,'home'),(at+dt.timedelta(hours=9),'away'),(at+dt.timedelta(hours=17),'home')])
            if day in (1,5): phones.extend([(at+dt.timedelta(hours=18),'away'),(at+dt.timedelta(hours=22),'home')])
            for hour in (1,3,5,19,21,23):
                a=at+dt.timedelta(hours=hour,minutes=15+day%3)
                light.extend([(a,'on'),(a+dt.timedelta(minutes=3),'off')])
        light.sort()
        spans=auto.empty_spans({'one':phones},START,end)
        self.assertEqual(auto.judge(row,[row],light,{},end,spans=spans)['reason'],'away')
        self.assertFalse(auto.evidence_against(light,[],end,'away'))
        # Strong active-hour absence with no starts disproves the earlier yes.
        midday=series(lambda i:3,10)
        for i,(a,state) in enumerate(midday):
            if i: midday[i]=(a-dt.timedelta(hours=8),state)
        empty=[(START+dt.timedelta(days=d,hours=9,minutes=10),START+dt.timedelta(days=d,hours=10,minutes=50)) for d in range(10)]
        self.assertTrue(auto.evidence_against(midday,empty,end,'away'))

    def test_timer_drift_midnight_and_coverage(self):
        row={**LIGHT,'_device_id':None}; end=START+dt.timedelta(days=10)
        light=[(START,'off')]
        for day in range(10):
            a=START+dt.timedelta(days=day,hours=23,minutes=58+day*2)
            light.extend([(a,'on'),(a+dt.timedelta(minutes=40),'off')])
        self.assertEqual(auto.judge(row,[row],light,{},end)['reason'],'timer')
        self.assertIsNone(auto.judge(row,[row],series(lambda i:360,6),{},end))

    def test_negative_evidence_and_shared_span_cost(self):
        end=START+dt.timedelta(days=10)
        s=series(lambda i:3,3)
        self.assertFalse(auto.evidence_against(s,[],end,'away'))
        people={str(p):[(START+dt.timedelta(seconds=i*240), 'away' if i%2 else 'home') for i in range(3000)] for p in range(4)}
        began=time.perf_counter(); spans=auto.empty_spans(people,START,end)
        for i in range(400): auto.judge({**LIGHT,'_device_id':None},[],s,{},end,spans=spans)
        self.assertLess(time.perf_counter()-began,3)

class FinderFix(unittest.TestCase):
    def test_request_keeps_existing_and_versions_it(self):
        with Fake() as f:
            f.answer=dict(places=[],checks=[proposal()],narrow=[]); finder._run(NOW,background=False)
            old=storage.get_house_checks()[0]
            with patch.object(finder,'_run',return_value={'_match':old['id']}): finder.watch_for('watch this',f.who)
            current=storage.get_house_check(old['id'])
            self.assertEqual(current.get('asked_by'),f.who.member_id)
            self.assertNotEqual(finder._version(old),finder._version(current))
            self.assertFalse(finder.remove_automatic([current],{'light.pool'}))

    def test_old_yes_ends_without_new_evidence(self):
        for days,kept in ((29,True),(31,False)):
            with Fake() as f:
                f.hist['light.pool']=[(NOW-dt.timedelta(days=9),'off')]
                storage.set_app_state(finder._AUTOMATIC,{'light.pool':dict(reason='away',times=4,ts=(NOW-dt.timedelta(days=days)).timestamp())})
                finder._run(NOW,background=False)
                self.assertEqual('light.pool' in storage.get_app_state(finder._AUTOMATIC,{}),kept,days)

    def test_asked_for_habit_survives_quiet_nights(self):
        from test_house_habits import ROW
        for asked,left in (('quill',1),(None,0)):
            with Fake(), patch.object(finder.ha_api,'read_logbook',return_value=[]), patch.object(watch,'offer_habits'), patch.object(finder,'_guard'):
                storage.house_checks_table.truncate()
                storage.save_house_check({**proposal(),'id':'habit','identity':'habit','source':'habit','mode':'ask','retired':False,'asked_by':asked})
                for night in range(4):
                    finder._habits(NOW+dt.timedelta(days=night),[ROW],finder._History(),[],[],lambda x:None,True)
                self.assertEqual(len(storage.get_house_checks()),left,asked)

    def test_qualifier_not_about_light(self):
        c=proposal(); c['conditions'].append(dict(type='state',entity_id='fan.workshop',states=['on']))
        self.assertEqual(finder.about_lights(c,{'light.pool'}),[])

    def test_registry_gap_keeps_device_evidence(self):
        with Fake() as f:
            prior=dict(reason='device',times=3)
            storage.set_app_state(finder._AUTOMATIC,{'light.pool':prior}); f.key=False
            for r in f.rows: r['_device_id']=None
            finder._run(NOW,background=False)
            self.assertEqual(storage.get_app_state(finder._AUTOMATIC,{})['light.pool'],prior)

class ServiceFix(Routes):
    def test_habit_refusal_and_null_light(self):
        who=control_rules.Who('parent','parent',None,True)
        storage.update_house_check('quill',{'source':'habit'})
        with self.assertRaisesRegex(learned.Refusal,'This is a habit'): learned.set_automatic(who,'light.quill',True,'quill')
        self.assertIsNone(next(c for c in learned.overview(who)['checks'] if c['id']=='quill')['light'])

    def test_busy_and_still_and_tool_context(self):
        who=control_rules.Who('parent','parent',None,True)
        with patch.object(watch,'action_in_flight',return_value=True):
            with self.assertRaisesRegex(learned.Refusal,'Argyle is using this device'): learned.set_automatic(who,'light.quill',True,'quill')
            old=storage.get_house_check('quill'); self.assertFalse(finder.remove_automatic([old],{'light.quill'}))
        storage.update_house_check('quill',{'edited_by_person':True})
        reply=learned.set_automatic(who,'light.quill',True)
        self.assertIn('Still on your list:',reply['message'])
        self.assertTrue(learned.overview(who)['automatic'][0]['still'])
        learned.tool(who,dict(action='comes_on_by_itself',device='quill',check='quill'))
        self.assertIsNone(storage.get_house_check('quill'))

    def test_reasons_old_evidence_and_route_refusals(self):
        who=control_rules.Who('parent','parent',None,True)
        for evidence,words in [({'reason':'device'},'Built into a camera.'),
                ({'reason':'device','camera':False,'times':3},'Has its own motion detector and goes off by itself.'),
                ({'reason':'timer','times':6},'Comes on and goes off at set times.'),
                ({'reason':'away','times':14},'Came on and went off 14 times while every phone I can see was out.')]:
            storage.set_app_state(finder._AUTOMATIC,{'light.quill':evidence})
            self.assertEqual(learned.overview(who)['automatic'][0]['why'],words)
        body=dict(entity_id='light.quill',automatic=True,check_id='quill')
        storage.update_house_check('quill',{'source':'habit'})
        self.assertEqual(self.call('PUT','/automatic',body=body).status_code,422)
        storage.update_house_check('quill',{'source':'argyle'})
        with patch.object(watch,'action_in_flight',return_value=True):
            self.assertEqual(self.call('PUT','/automatic',body=body).status_code,409)

if __name__=='__main__':
    suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(c) for c in (Evidence,FinderFix))
    suite.addTests(ServiceFix(n) for n in ('test_habit_refusal_and_null_light','test_busy_and_still_and_tool_context','test_reasons_old_evidence_and_route_refusals'))
    raise SystemExit(not unittest.TextTestRunner().run(suite).wasSuccessful())
