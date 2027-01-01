"""Car example through local stored days, the real reader and real watcher."""
from harness import check
import datetime as dt
import time
import unittest
from unittest.mock import patch
from contextlib import ExitStack
from services import storage, maps, house_watch as watch, house_drives
from test_house_watch import Fake
from test_house_drives import schedule

class StoredDriveFlow(unittest.TestCase):
    def setUp(self):
        self.f=Fake(); self.addCleanup(self.f.close)
        self.stack=ExitStack(); self.addCleanup(self.stack.close)
        storage.cache_table.truncate(); storage.daily_schedules_table.truncate()
        self.f.settings.update(house_watch_quiet_start='00:00',house_watch_quiet_end='00:00',leave_margin_mins=5)
        self.f.members[0]['name']='Quill'; self.f.members[1]['name']='Testerson'
        self.stack.enter_context(patch.object(storage,'get_all_drivers',return_value=[dict(id='quill')]))
        self.stack.enter_context(patch.object(maps,'get_day_of_traffic',return_value=None))
        self.stack.enter_context(patch.object(maps,'get_travel_time_minutes',side_effect=AssertionError('no network')))

    def stored(self,now,early=True):
        today=now.date(); tomorrow=today+dt.timedelta(days=1)
        storage.save_cached_daily_schedule(today.isoformat(),schedule(today,0),'invented')
        storage.save_cached_daily_schedule(tomorrow.isoformat(),schedule(tomorrow,1 if early else 0),'invented')

    def test_evening_early_car_question_once_and_plugged_in(self):
        now=dt.datetime(2027,1,1,21); self.stored(now)
        self.f.state('binary_sensor.quill','off',now-dt.timedelta(hours=1))
        self.f.check(title='Quill charger',question='The car is not plugged in. Plug it in?',importance='important',action=None,for_minutes=0,conditions=[dict(type='state',entity_id='binary_sensor.quill',states=['off']),dict(type='between',start='21:00',end='04:00'),dict(type='first_drive_before',time='07:30')])
        watch.tick(now); self.assertEqual(len(self.f.sent),2)
        watch.tick(now+dt.timedelta(minutes=60)); self.assertEqual(len(self.f.sent),2)
        self.f.state('binary_sensor.quill','on',now+dt.timedelta(minutes=61))
        watch.tick(now+dt.timedelta(minutes=61)); self.assertEqual(self.f.ask()['state'],'ended')
        self.f.state('binary_sensor.quill','off',now+dt.timedelta(days=1))
        self.stored(now+dt.timedelta(days=1),early=False)
        watch.tick(now+dt.timedelta(days=1)); self.assertEqual(len(self.f.sent),2)

    def test_schedule_move_cancel_and_60_second_full_pass(self):
        now=dt.datetime(2027,1,1,6); self.stored(now)
        today=schedule(now.date()); storage.save_cached_daily_schedule(now.date().isoformat(),today,'invented')
        self.f.state('binary_sensor.quill','off',now-dt.timedelta(hours=1))
        c=self.f.check(question='Plug the car in?',importance='important',action=None,for_minutes=0,conditions=[dict(type='state',entity_id='binary_sensor.quill',states=['off']),dict(type='drive_within',minutes=30)])
        watch.tick(now); self.assertFalse(self.f.sent)
        event=today['events'][0]; event['start']='2027-01-01T06:45:00'
        storage.save_cached_daily_schedule(now.date().isoformat(),today,'moved')
        watch.tick(now+dt.timedelta(seconds=60)); self.assertEqual(len(self.f.sent),2)
        storage.save_cached_daily_schedule(now.date().isoformat(),{'events':[]},'cancelled')
        watch.tick(now+dt.timedelta(seconds=120)); self.assertEqual(self.f.ask()['state'],'ended')

    def test_reader_across_midnight_and_both_clock_changes(self):
        for now in (dt.datetime(2027,1,1,23,40),dt.datetime(2026,3,7,23,40),dt.datetime(2026,10,31,23,40)):
            self.stored(now)
            tomorrow=now.date()+dt.timedelta(days=1)
            sched=schedule(tomorrow); sched['events'][0]['start']=tomorrow.isoformat()+'T00:10:00-05:00'
            storage.save_cached_daily_schedule(tomorrow.isoformat(),sched,'invented')
            self.assertEqual(house_drives.upcoming(now),[now.replace(hour=23,minute=45)])
            self.assertEqual(house_drives.upcoming(now+dt.timedelta(minutes=6)),[])

    def test_stored_two_day_read_time(self):
        now=dt.datetime(2027,1,1)
        for day in (now.date(),now.date()+dt.timedelta(days=1)):
            storage.save_cached_daily_schedule(day.isoformat(),schedule(day,16),'invented')
        began=time.perf_counter(); result=house_drives.upcoming(now); elapsed=time.perf_counter()-began
        self.assertEqual(len(result),32)
        print('Stored two-day schedule read (32 events): %.3f ms' % (elapsed*1000))

if __name__=='__main__': unittest.main()
