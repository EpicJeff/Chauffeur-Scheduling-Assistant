"""Drive conditions through the real watcher, fresh action, replay and edits."""
from harness import check
import datetime as dt
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from services import house_checks as checks, house_watch as watch, house_drives, house_replay as replay
from services import house_finder as finder, house_learned as learned, house, storage, ha_api
from test_house_watch import Fake

NOW=dt.datetime(2027,1,1,21)
EARLY=dict(type='first_drive_before',time='07:30')
WITHIN=dict(type='drive_within',minutes=30)
REASON='It asks only before a drive.'

class DriveWatch(unittest.TestCase):
    def setUp(self):
        self.f=Fake(); self.addCleanup(self.f.close)
        self.f.settings.update(house_watch_quiet_start='00:00',house_watch_quiet_end='00:00')
        self.f.state('binary_sensor.quill','off',NOW-dt.timedelta(hours=1))
        self.drives=[dt.datetime(2027,1,2,7)]
        self.read=patch.object(house_drives,'upcoming',side_effect=lambda now:self.drives)
        self.reader=self.read.start(); self.addCleanup(self.read.stop)

    def car(self, *conditions, **kw):
        return self.f.check(why='The car needs charge before leaving.',title='Quill car',question='The car is not plugged in. Plug it in?',for_minutes=0,importance='important',action=None,
            conditions=[dict(type='state',entity_id='binary_sensor.quill',states=['off']),*conditions],**kw)

    def test_evening_once_closes_and_next_evening(self):
        self.car(dict(type='between',start='21:00',end='04:00'),EARLY)
        watch.tick(NOW); self.assertEqual(len(self.f.sent),2)
        self.assertTrue(watch.world(NOW).drives)
        watch.tick(NOW+dt.timedelta(hours=2)); self.assertEqual(len(self.f.sent),2)
        self.f.state('binary_sensor.quill','on',NOW+dt.timedelta(hours=2))
        watch.tick(NOW+dt.timedelta(hours=2)); self.assertEqual(self.f.ask()['state'],'ended')
        self.f.state('binary_sensor.quill','off',NOW+dt.timedelta(hours=3))
        self.drives=[]; watch.tick(NOW+dt.timedelta(days=1)); self.assertEqual(len(self.f.sent),2)
        self.drives=[dt.datetime(2027,1,4,7)]
        watch.tick(NOW+dt.timedelta(days=2)); self.assertEqual(len(self.f.sent),4)
        self.assertEqual(self.f.ask()['text'],'The car is not plugged in. Plug it in?')

    def test_boundary_minute_moved_cancelled_and_unknown(self):
        self.drives=[NOW+dt.timedelta(minutes=31)]
        c=self.car(WITHIN)
        watch.tick(NOW); self.assertFalse(self.f.sent)
        self.assertEqual(watch._deadlines[c['id']],(NOW+dt.timedelta(minutes=1)).timestamp())
        watch.tick(NOW+dt.timedelta(minutes=1),changed=[]); self.assertEqual(len(self.f.sent),2)
        watch.tick(NOW+dt.timedelta(minutes=31,seconds=1),changed=[])
        self.assertEqual(self.f.ask()['state'],'ended')
        self.drives=[NOW+dt.timedelta(hours=2)]
        watch.tick(NOW+dt.timedelta(hours=1)); self.assertEqual(len(self.f.sent),2)
        watch.tick(NOW+dt.timedelta(hours=1,minutes=30)); self.assertEqual(len(self.f.sent),4)
        self.drives=None; watch.tick(NOW+dt.timedelta(hours=1,minutes=31))
        self.assertIn(c['id'],watch.health()['unread_checks'])

    def test_no_read_without_active_condition_once_with_several(self):
        c=self.car(); watch.tick(NOW); self.assertEqual(self.reader.call_count,0)
        storage.update_house_check(c['id'],dict(mode='off',conditions=c['conditions']+[EARLY]))
        watch.tick(NOW); self.assertEqual(self.reader.call_count,0)
        storage.update_house_check(c['id'],dict(mode='ask',retired=True))
        watch.tick(NOW); self.assertEqual(self.reader.call_count,0)
        storage.update_house_check(c['id'],dict(retired=False))
        storage.save_house_check({**storage.get_house_check(c['id']),'id':'second'})
        watch.tick(NOW); self.assertEqual(self.reader.call_count,1)

    def test_cancelled_drive_fresh_always_never_calls(self):
        c=self.f.check(mode='always',always_by='p1',for_minutes=0,conditions=[dict(type='state',entity_id='cover.garage',states=['open']),WITHIN])
        self.drives=[NOW+dt.timedelta(minutes=20)]
        fake_dt=type('Clock',(dt.datetime,),{'now':classmethod(lambda cls:NOW)})
        def fresh(now):
            return self.drives if self.reader.call_count==1 else []
        self.reader.side_effect=fresh
        with patch.object(watch,'dt',SimpleNamespace(datetime=fake_dt,timedelta=dt.timedelta)):
            watch.tick(NOW)
        self.assertEqual(self.reader.call_count,2)
        self.assertEqual(self.f.calls,[])
        self.assertEqual(self.f.ask()['result_status'],'already over')

    def test_malformed_peer_does_not_stop_drive_check(self):
        c=self.car(EARLY)
        storage.save_house_check({**c,'id':'broken','conditions':None})
        with patch.object(watch,'_log_once'):
            watch.tick(NOW)
        self.assertEqual(self.reader.call_count,1)
        self.assertEqual(len(self.f.sent),2)

    def test_night_midnight_clock_change_and_boundaries(self):
        for start in (dt.datetime(2027,1,1,23),dt.datetime(2026,3,7,23),dt.datetime(2026,10,31,23)):
            c=self.car(dict(type='between',start='21:00',end='04:00'),dict(type='weekday',days=[checks.WEEKDAYS[start.weekday()]]),EARLY)
            morning=start.replace(hour=7)+dt.timedelta(days=1)
            for now in (start,start+dt.timedelta(hours=2),start+dt.timedelta(hours=4)):
                self.assertTrue(checks.evaluate(c,checks.World(now,{'binary_sensor.quill':'off'},drives=[morning])))
            after=start.replace(hour=4)+dt.timedelta(days=1)
            self.assertFalse(checks.evaluate(c,checks.World(after,{'binary_sensor.quill':'off'},drives=[morning])))
        c=self.car(EARLY)
        self.assertEqual(watch._next_boundary(c,NOW,{},self.drives),dt.datetime(2027,1,2).timestamp())
        self.assertEqual(watch._next_boundary(c,dt.datetime(2027,1,2,0,1),{},self.drives),dt.datetime(2027,1,2,4).timestamp())

    def test_replay_upper_bound_and_missing_history(self):
        end=NOW+dt.timedelta(days=10)
        for conds in ((EARLY,), (WITHIN,), (EARLY,dict(type='between',start='21:00',end='04:00'))):
            c=self.car(*conds)
            result=replay.replay(c,{'binary_sensor.quill':[(NOW,'off')]},{},[],NOW,end)
            self.assertEqual(result['status'],'ready')
            self.assertTrue(result['drives_assumed']); self.assertEqual(result['reason'],REASON)
            self.assertTrue(result['asks'])
            missing=replay.replay(c,{}, {},[],NOW,end)
            self.assertEqual(missing['status'],'untested'); self.assertTrue(missing['drives_assumed'])

    def test_narrowing_and_edit_preserves_drives_words(self):
        c=self.car(EARLY,WITHIN)
        for cond,small,large in ((EARLY,dict(type='first_drive_before',time='06:00'),dict(type='first_drive_before',time='08:00')),(WITHIN,dict(type='drive_within',minutes=15),dict(type='drive_within',minutes=60))):
            old={**c,'conditions':[c['conditions'][0],cond]}
            for new,expected in ((small,True),(large,False)):
                self.assertEqual(finder._narrower(old,{**old,'conditions':[c['conditions'][0],new]}),expected)
            plain={**old,'conditions':[c['conditions'][0]]}
            self.assertTrue(finder._narrower(plain,old)); self.assertFalse(finder._narrower(old,plain))
        storage.update_house_check(c['id'],dict(replay=dict(status='ready',days=10,asks=[],drives_assumed=True,reason=REASON)))
        with patch.object(learned,'person'),patch.object(house,'_catalogue',return_value=[dict(entity_id='binary_sensor.quill',name='Quill charger',domain='binary_sensor',state='off',_state={'attributes':{}})]),patch.object(finder,'retest'),patch.object(learned,'background'):
            learned.edit_check(self.f.who,c['id'],dict(between=dict(start='21:00',end='04:00'),for_minutes=5))
            row=learned.overview(self.f.who)['checks'][0]
            self.assertIn("Someone leaves before 07:30 the next morning",row['watches'])
            self.assertIn('Someone leaves within 30 minutes',row['watches'])
            self.assertIn(EARLY,storage.get_house_check(c['id'])['conditions']); self.assertIn(WITHIN,storage.get_house_check(c['id'])['conditions'])
            self.assertEqual(learned.tool(self.f.who,{'action':'list'})['checks'][0]['watches'],row['watches'])

if __name__=='__main__': unittest.main()
