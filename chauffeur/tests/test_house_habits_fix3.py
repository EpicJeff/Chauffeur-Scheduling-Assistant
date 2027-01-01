"""Night identity, failed attempts and page parity, on invented evidence."""
from harness import check
import datetime as dt
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo
from services import house_checks as checks, house_habits as habits, house_watch as watch
from services import house_finder as finder, house_learned as learned, house, ha_api, storage, control_rules
from test_house_habits import evidence, NOW, ROW

class Fix3(unittest.TestCase):
    def setUp(self):
        for table in (storage.house_checks_table,storage.house_asks_table,storage.app_state_table,storage.db.table('house_devices')): table.truncate()

    def night_habit(self, group, minutes):
        rows=evidence(30,weekdays=group,minutes=minutes)
        c=next(c for c in habits.find([ROW],rows,NOW) if c['action']['service']=='light.turn_off')
        return c

    def test_small_hours_groups_and_split_midnight(self):
        for group in (range(5),(5,6),range(7)):
            for minutes in ([66],[40,60,75],[40,50,55]):
                c=self.night_habit(group,minutes)
                self.assertEqual(c['habit']['days'],[checks.WEEKDAYS[i] for i in group])
                window=c['conditions'][1]
                for evening in (dt.datetime(2027,1,1,20),dt.datetime(2027,1,3,20),dt.datetime(2027,1,2,20)):
                    h,m=map(int,window['start'].split(':'))
                    at=evening.replace(hour=h,minute=m)+dt.timedelta(days=h<4,minutes=1)
                    w=checks.World(at,{'light.quill':'on'},since={'light.quill':evening})
                    self.assertEqual(checks.evaluate(c,w),evening.weekday() in group,(window,at,group))

    def test_morning_is_not_called_night(self):
        for around,night in (('07:00',False),('16:59',False),('17:00',True),('23:00',True),('03:59',True),('04:00',False)):
            self.assertEqual(habits.at_night(around),night,around)

    def test_fall_back_opens_once_and_ordinary_checks_ignore_since(self):
        c=dict(source='habit',action={'entity_id':'light.quill'},conditions=[dict(type='between',start='01:30',end='03:00'),dict(type='state',entity_id='light.quill',states=['on'])])
        zone=ZoneInfo('America/New_York')
        at=dt.datetime(2026,11,1,1,40,tzinfo=zone,fold=1)
        since=at.replace(minute=20,fold=1)
        w=checks.World(at,{'light.quill':'on'},since={'light.quill':since})
        self.assertFalse(checks.evaluate(c,w))
        self.assertTrue(checks.evaluate({**c,'source':'person'},w))
        # Rolling back past the written start does not close/reopen the window.
        w.now=at.replace(minute=10)
        self.assertTrue(checks.evaluate({**c,'source':'person'},w))
        short={**c,'source':'person','conditions':[dict(type='between',start='01:30',end='01:45')]}
        w.now=at
        self.assertFalse(checks.evaluate(short,w))

    def test_discovery_across_clock_change(self):
        zone=ZoneInfo('America/New_York')
        for end in (dt.datetime(2026,3,16,12),dt.datetime(2026,11,16,12)):
            rows=evidence(30,weekdays=range(5),minutes=[66])
            for row in rows:
                at=dt.datetime.fromisoformat(row['when'])+(end-NOW)
                row['when']=at.replace(tzinfo=zone).astimezone(dt.timezone.utc).isoformat()
            with patch.object(habits,'local',side_effect=lambda v:dt.datetime.fromisoformat(v).astimezone(zone).replace(tzinfo=None)):
                c=next(c for c in habits.find([ROW],rows,end) if c['action']['service']=='light.turn_off')
            self.assertEqual(c['habit']['days'],list(checks.WEEKDAYS[:5]))
            self.assertEqual(c['conditions'][1]['start'],'00:10')

    def test_spring_missing_boundary_opens_when_clock_jumps_past_it(self):
        zone=ZoneInfo('America/New_York')
        c=dict(conditions=[dict(type='between',start='02:30',end='04:00')])
        now=dt.datetime(2026,3,8,3,tzinfo=zone)
        self.assertTrue(checks.evaluate(c,checks.World(now)))
        c['conditions'][0]=dict(type='between',start='01:00',end='02:30')
        self.assertFalse(checks.evaluate(c,checks.World(now)))

    def test_failed_attempt_exception_and_fresh_tap(self):
        for domain,state,service in [('cover','open','close_cover'),('lock','unlocked','lock')]:
            self.setUp(); eid=domain+'.quill'; now=dt.datetime(2027,1,1,21,40)
            c=dict(id='q',source='habit',mode='always',importance='important',action=dict(entity_id=eid,service=domain+'.'+service,data={}),conditions=[dict(type='state',entity_id=eid,states=[state]),dict(type='between',start='21:30',end='23:30')])
            w=checks.World(now,{eid:state},since={eid:now-dt.timedelta(minutes=1)})
            storage.save_house_device(dict(id=eid,blocked=True,in_progress=False))
            self.assertTrue(watch._evaluate(c,w))
            with patch.object(watch,'_blocked',return_value=False): self.assertFalse(watch._evaluate(c,w))

    def test_failed_automatic_garage_and_lock_ask_then_tap(self):
        from test_house_watch import Fake
        from types import SimpleNamespace
        for domain,state,wanted,service in [('cover','open','closed','close_cover'),('lock','unlocked','locked','lock')]:
            f=Fake()
            try:
                now=dt.datetime(2027,1,1,21,40); eid=domain+'.quill'
                f.settings.update(house_watch_quiet_start='00:00',house_watch_quiet_end='00:00')
                f.state(eid,state,now-dt.timedelta(hours=1))
                f.check(source='habit',mode='always',always_by='p1',for_minutes=0,action=dict(entity_id=eid,service=domain+'.'+service,data={}),conditions=[dict(type='state',entity_id=eid,states=[state]),dict(type='between',start='21:30',end='23:30')])
                def bounce(*args):
                    f.calls.append(args)
                    f.state(eid,'closing' if domain=='cover' else 'locking',now)
                    f.state(eid,state,now+dt.timedelta(seconds=1))
                fake_dt=type('Clock',(dt.datetime,),{'now':classmethod(lambda cls:now)})
                with patch.object(watch,'dt',SimpleNamespace(datetime=fake_dt,timedelta=dt.timedelta)),patch.object(ha_api,'call_service',side_effect=bounce):
                    watch.tick(now)
                    self.assertEqual(len(f.calls),1)
                    watch.tick(now+dt.timedelta(minutes=2))
                    ask=next(a for a in storage.get_house_asks() if a['state']=='open')
                    self.assertFalse(ask.get('auto'))
                    watch.tick(now+dt.timedelta(minutes=3)); self.assertEqual(len(f.calls),1)
                    f.finish=wanted
                    with patch.object(ha_api,'call_service',side_effect=f.call):
                        watch.answer(ask['id'],'do',f.who,now+dt.timedelta(minutes=3))
                    self.assertEqual(storage.get_house_ask(ask['id'])['result_status'],'done')
                    self.assertEqual(len(f.calls),2)
            finally: f.close()

    def test_logbook_errors_and_404(self):
        for status in (None,500,404):
            def read(*args,**kwargs):
                if status: kwargs['on_status'](status)
                return None
            with patch.object(finder,'_guard'),patch.object(ha_api,'read_logbook',side_effect=read):
                finder._habits(NOW,[ROW],None,[],[],None,True)
            self.assertEqual(finder.status()['habits_info'],"Habits need Home Assistant's logbook." if status==404 else 'Habits could not be checked this time.')

    def test_real_logbook_status_and_timeout(self):
        from types import SimpleNamespace
        for status in (404,500):
            statuses=[]
            response=SimpleNamespace(status_code=status,text='invented')
            with patch.object(ha_api,'_base_and_token',return_value=('http://demo.invalid','invented')),patch.object(ha_api.requests,'request',return_value=response):
                self.assertIsNone(ha_api.read_logbook(['light.quill'],NOW-dt.timedelta(days=30),NOW,on_status=statuses.append))
            self.assertEqual(statuses,[status])
        with patch.object(finder,'_guard'),patch.object(ha_api,'_base_and_token',return_value=('http://demo.invalid','invented')),patch.object(ha_api.requests,'request',side_effect=TimeoutError('invented timeout')):
            self.assertFalse(finder._habits(NOW,[ROW],None,[],[],None,True))
            self.assertEqual(finder.status()['habits_info'],'Habits could not be checked this time.')

    def test_page_waiting_and_edit_shown(self):
        c={**self.night_habit(range(5),[66]),'id':'q','mode':'ask','replay':{'status':'ready'},'changed_ts':2}
        storage.save_house_check(c); who=control_rules.Who('parent','quill',None,True)
        settings=dict(enabled=True,started=True,sensitivity='high',adults=False,quiet_start='22:00',quiet_end='06:00')
        with patch.object(learned,'person'),patch.object(ha_api,'mode',return_value='external'),patch.object(ha_api,'states_unreachable',return_value=False),patch.object(house,'_catalogue',return_value=[ROW]),patch.object(watch,'_settings',return_value=settings),patch.object(storage,'get_all_members',return_value=[]):
            row=learned.overview(who)['checks'][0]
            self.assertFalse(row['speaks'])
            self.assertEqual(row['silent_reason'],watch._reason(c,NOW))
            with self.assertRaises(learned.Refusal): learned.edit_check(who,'q',{'mode':'off','shown':1})
            self.assertEqual(storage.get_house_check('q')['mode'],'ask')

    def test_still_running_night_at_two_thirty(self):
        now=NOW.replace(hour=2,minute=30)
        rows=[r for r in evidence(30,minutes=[66]) if habits.night_day(dt.datetime.fromisoformat(r['when'])) < habits.night_day(now)]
        found=habits.find([ROW],rows,now)
        changed=rows+[dict(entity_id='light.quill',when=now.replace(hour=0,minute=0).isoformat(),state='on',context_user_id='quill'),dict(entity_id='light.quill',when=now.replace(hour=0,minute=10).isoformat(),state='off',context_user_id='quill')]
        self.assertEqual(habits.find([ROW],changed,now),found)
        # Move a known complete night's action into the running night: it must
        # reduce the counted completed evidence, rather than replace it.
        recent=max(r['when'] for r in rows if r['state']=='off' and r.get('context_user_id') and r['when'] < (now.replace(hour=4)-dt.timedelta(days=1)).isoformat())
        reduced=[r for r in changed if r['when']!=recent]
        result=habits.find([ROW],reduced,now)
        self.assertLess(next(c['habit']['days_done'] for c in result if c['action']['service']=='light.turn_off'), next(c['habit']['days_done'] for c in found if c['action']['service']=='light.turn_off'))


if __name__=='__main__': unittest.main()
