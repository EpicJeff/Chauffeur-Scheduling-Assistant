"""Stored schedules only: departures share the board and leave-by rules."""
from harness import check
import datetime as dt
import time
import unittest
from copy import deepcopy
from unittest.mock import patch
from contextlib import ExitStack
from services import storage, maps, leave_by, home_board
from services import house_drives

NOW=dt.datetime(2027,1,1,21)

def schedule(day, count=1):
    events=[dict(id=day.isoformat()+'quill'+str(i),title='Quill rehearsal',location='Testerson Hall',start=dt.datetime.combine(day,dt.time(7+i)).isoformat(),end=dt.datetime.combine(day,dt.time(7+i,30)).isoformat()) for i in range(count)]
    return dict(events=events,assignments={e['id']:'quill' for e in events},initial_edges={'quill':{e['id']:dict(travel_mins=20) for e in events}})

class Departures(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack(); self.addCleanup(self.stack.close)
        self.days={NOW.date().isoformat():dict(schedule=schedule(NOW.date(),0)),(NOW.date()+dt.timedelta(days=1)).isoformat():dict(schedule=schedule(NOW.date()+dt.timedelta(days=1)))}
        self.combined=schedule(NOW.date()+dt.timedelta(days=1))
        self.stack.enter_context(patch.object(storage,'get_cached_schedule',side_effect=lambda:deepcopy(self.combined)))
        self.stack.enter_context(patch.object(storage,'get_cached_daily_schedule',side_effect=lambda d:deepcopy(self.days.get(d))))
        self.stack.enter_context(patch.object(storage,'get_all_drivers',return_value=[dict(id='quill',home_location='Quill Home')]))
        self.stack.enter_context(patch.object(storage,'get_settings',return_value={'leave_margin_mins':5,'home_location':'Quill Home'}))
        self.stack.enter_context(patch.object(maps,'get_day_of_traffic',return_value=None))
        self.stack.enter_context(patch.object(maps,'get_travel_time_minutes',side_effect=AssertionError('network travel')))

    def tomorrow(self): return self.days['2027-01-02']['schedule']

    def test_first_drive_sorted_unique_offsets_covered_ghost_unknown(self):
        expected=dt.datetime(2027,1,2,6,35)
        self.assertEqual(house_drives.upcoming(NOW),[expected])
        s=self.tomorrow(); s['events'][0]['start']+='-05:00'
        self.assertEqual(house_drives.upcoming(NOW),[expected])
        s['events'].append({**s['events'][0],'id':'quill2'}); s['assignments']['quill2']='quill'; s['initial_edges']['quill']['quill2']=dict(travel_mins=20)
        self.assertEqual(house_drives.upcoming(NOW),[expected])
        for driver in ('ghost_quill','missing',None):
            s['assignments']={k:driver for k in s['assignments']}
            s['initial_edges']={driver:{e['id']:dict(travel_mins=20) for e in s['events']}}
            self.assertEqual(house_drives.upcoming(NOW),[])
        s['initial_edges']={}; s['assignments']={}; s['assist_assignments']={'2027-01-02quill0':'outside-testerson'}
        self.assertEqual(house_drives.upcoming(NOW),[], 'covered ride is not a household departure')
        s['assignments']={'2027-01-02quill0':'quill'}; s['initial_edges']={}
        self.assertIsNone(house_drives.upcoming(NOW))

    def test_home_layover_pickup_and_event_to_event(self):
        s=self.tomorrow(); s['events'].insert(0,dict(id='earlier',start='2027-01-02T04:30:00',end='2027-01-02T05:00:00'))
        s['initial_edges']={}; edge=dict(to_event='2027-01-02quill0',travel_mins=40,home_waypoint=dict(to_home_mins=10,from_home_mins=20))
        s['route_edges']={'quill':{'earlier':edge}}
        self.assertEqual(house_drives.upcoming(NOW),[dt.datetime(2027,1,2,6,35)])
        edge.pop('home_waypoint')
        self.assertEqual(house_drives.upcoming(NOW),[])
        s['route_edges']={}; s['initial_edges']={'quill':{'2027-01-02quill0':dict(travel_mins=30,pickup_waypoint=dict(from_driver_home_mins=10,from_global_home_mins=20))}}
        self.assertEqual(house_drives.upcoming(NOW),[dt.datetime(2027,1,2,6,25)])

    def test_private_and_shared_view(self):
        s=self.tomorrow()
        for visibility in ('private','confidential'):
            s['events'][0]['visibility']=visibility
            self.assertEqual(house_drives.upcoming(NOW),[])
        s['events'][0].pop('visibility')
        from services import access
        with patch.object(access,'shared_schedule_view',side_effect=lambda s,*a,**kw:{**s,'events':[]}) as shared:
            self.assertEqual(house_drives.upcoming(NOW),[])
            self.assertTrue(shared.called)

    def test_new_daily_empty_unknown_broken_and_in_progress(self):
        self.tomorrow()['events'][0]['start']='2027-01-02T08:00:00'
        self.assertEqual(house_drives.upcoming(NOW),[dt.datetime(2027,1,2,7,35)])
        self.days['2027-01-02']={'schedule':{'events':[]}}
        self.assertEqual(house_drives.upcoming(NOW),[])
        merged=home_board.day_schedule(dt.date(2027,1,2),self.combined)
        self.assertFalse(merged['assignments'],'empty solved day must clear old drives on the board too')
        for broken in (None,{},dict(schedule=None),dict(schedule=[]),dict(schedule={}),dict(schedule={'events':[False]})):
            self.days['2027-01-02']=broken
            self.assertIsNone(house_drives.upcoming(NOW),broken)
        self.days['2027-01-02']=dict(schedule=schedule(dt.date(2027,1,2)),solving=True)
        self.assertEqual(house_drives.upcoming(NOW),[dt.datetime(2027,1,2,6,35)])
        self.days.pop('2027-01-01'); self.assertIsNone(house_drives.upcoming(NOW))
        self.days={}; self.combined=None; self.assertIsNone(house_drives.upcoming(NOW))
        with patch.object(storage,'get_cached_daily_schedule',side_effect=RuntimeError('broken')): self.assertIsNone(house_drives.upcoming(NOW))

    def test_today_traffic_only_advances_and_reads_cache(self):
        today=dt.datetime(2027,1,1,5)
        self.days['2027-01-01']=dict(schedule=schedule(today.date()))
        with patch.object(maps,'get_day_of_traffic',return_value={'duration_mins':35}) as cache:
            self.assertEqual(house_drives.upcoming(today),[dt.datetime(2027,1,1,6,20),dt.datetime(2027,1,2,6,35)])
            self.assertEqual(cache.call_count,1)
        with patch.object(maps,'get_day_of_traffic',return_value={'duration_mins':5}):
            self.assertEqual(house_drives.upcoming(today)[0],dt.datetime(2027,1,1,6,35))

    def test_two_full_days_read_timing(self):
        for count in (4,8,16):
            self.combined={'events':[e for offset in range(30) for e in schedule(NOW.date()+dt.timedelta(days=offset),count)['events']]}
            for day in ('2027-01-01','2027-01-02'): self.days[day]=dict(schedule=schedule(dt.date.fromisoformat(day),count))
            with patch.object(leave_by,'for_run',wraps=leave_by.for_run) as read:
                before=time.perf_counter(); result=house_drives.upcoming(NOW.replace(hour=0))
                elapsed=time.perf_counter()-before
            self.assertEqual(len(result),count*2)
            self.assertEqual(read.call_count,count*2)
            print('Two-day read, %d events/day, %d combined: %.3f ms' % (count,count*30,elapsed*1000))

    def test_rule_guards_and_combined_cache_is_never_read(self):
        s=self.tomorrow();s['assignments']={};s['initial_edges']={'outsider':s['initial_edges']['quill']}
        self.assertEqual(house_drives.upcoming(NOW),[])
        s['initial_edges']={};s['route_edges']={'quill':{'unknown':dict(to_event=s['events'][0]['id'],travel_mins=20,home_waypoint=dict(to_home_mins=10,from_home_mins=20))}}
        self.assertEqual(house_drives.upcoming(NOW),[])
        s['initial_edges']={'quill':{s['events'][0]['id']:dict(travel_mins=20)}}
        s['events'][0]['start']='2027-01-03T07:00:00'
        self.assertEqual(house_drives.upcoming(NOW),[])
        with patch.object(storage,'get_cached_schedule',side_effect=AssertionError('combined cache read')):
            self.assertEqual(house_drives.upcoming(NOW),[])
        blob=self.combined
        with patch.object(home_board.access,'shared_schedule_view',side_effect=lambda s,*a:s):
            self.assertEqual(home_board.day_schedule(NOW.date(),blob,daily={}),blob)


if __name__=='__main__': unittest.main()
