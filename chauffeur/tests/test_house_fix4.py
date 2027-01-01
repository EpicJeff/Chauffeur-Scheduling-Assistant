"""Final review regressions using invented schedules and device histories."""
from harness import check
import datetime as dt
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo
from services import storage, house_drives, home_board, house_checks as checks
from services import house_habits as habits, house_learned as learned, house_watch as watch
from services import house_finder as finder, house_replay as replay, house, ha_api, control_rules
from test_house_drives import Departures, NOW
from test_house_habits import evidence, ROW, NOW as HABIT_NOW

class Drives(Departures):
    def test_own_appointment_and_before_ride(self):
        s=self.tomorrow(); s['assignments']={}
        self.assertEqual(house_drives.upcoming(NOW),[dt.datetime(2027,1,2,6,35)])
        s['events'].append(dict(id='ride',start='2027-01-02T15:00:00',end='2027-01-02T16:00:00'))
        s['assignments']={'ride':'quill'}
        s['route_edges']={'quill':{'2027-01-02quill0':dict(to_event='ride',travel_mins=40,home_waypoint=dict(to_home_mins=20,from_home_mins=20))}}
        self.assertEqual(house_drives.upcoming(NOW),[dt.datetime(2027,1,2,6,35),dt.datetime(2027,1,2,14,35)])

    def test_private_chain_without_private_delay(self):
        s=self.tomorrow(); original=s['events'][0]
        original.update(start='2027-01-02T09:00:00',end='2027-01-02T10:00:00')
        prev=dict(id='secret',start='2027-01-02T06:00:00',end='2027-01-02T07:00:00',visibility='private')
        s['events'].insert(0,prev);s['initial_edges']={'quill':{'secret':dict(travel_mins=10)}}
        s['route_edges']={'quill':{'secret':dict(to_event=original['id'],travel_mins=40,home_waypoint=dict(to_home_mins=20,from_home_mins=20))}}
        for visibility in ('private','confidential'):
            prev['visibility']=visibility
            self.assertEqual(house_drives.upcoming(NOW),[dt.datetime(2027,1,2,8,35)])
            prev['end']='2027-01-02T08:30:00'
            self.assertEqual(house_drives.upcoming(NOW),[])
            prev['end']='2027-01-02T07:00:00'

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

class Habits(unittest.TestCase):
    def setUp(self):
        for table in (storage.house_checks_table,storage.house_asks_table,storage.app_state_table):table.truncate()

    def test_edited_weekdays_both_directions_and_legacy(self):
        from test_house_habits_fix3 import Fix3
        who=control_rules.Who('parent','quill',None,True)
        for minutes,start,end,expected in (([66],'23:30','01:30',list(checks.WEEKDAYS[:5])),([0,5],'00:30','02:30',list(checks.WEEKDAYS[1:6]))):
            c=Fix3().night_habit(range(5),minutes);c.update(id='q',mode='ask');storage.save_house_check(c)
            with patch.object(learned,'person'),patch.object(house,'_catalogue',return_value=[ROW]),patch.object(finder,'retest'),patch.object(learned,'background'):
                learned.edit_check(who,'q',dict(between=dict(start=start,end=end)))
            saved=storage.get_house_check('q')
            self.assertEqual(next(x['days'] for x in saved['conditions'] if x['type']=='weekday'),expected)
            saved['habit'].pop('days');storage.save_house_check(saved)
            with patch.object(learned,'person'),patch.object(house,'_catalogue',return_value=[ROW]),patch.object(finder,'retest'),patch.object(learned,'background'):
                learned.edit_check(who,'q',dict(between=dict(start='22:00',end='00:00')))
            self.assertEqual(next(x['days'] for x in storage.get_house_check('q')['conditions'] if x['type']=='weekday'),expected)

    def test_cluster_before_four_and_straddling_four(self):
        for mins,expected in (([296,297,298,299],True),([290,310],False)):
            rows=evidence(30,weekdays=range(5),minutes=mins)
            found=[c for c in habits.find([ROW],rows,HABIT_NOW) if c['action']['service']=='light.turn_off']
            self.assertEqual(bool(found),expected)
            if found:
                self.assertEqual(next(x['days'] for x in found[0]['conditions'] if x['type']=='weekday'),list(checks.WEEKDAYS[1:6]))

    def test_still_running_night_at_two_thirty(self):
        now=HABIT_NOW.replace(hour=2,minute=30)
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

    def test_always_page_medium_and_high_quiet(self):
        c=dict(id='q',title='Quill',source='habit',mode='always',importance='minor',conditions=[dict(type='state',entity_id='light.quill',states=['on'])],for_minutes=0,action=dict(entity_id='light.quill',service='light.turn_off',data={}),habit={})
        storage.save_house_check(c)
        for sensitivity,hour in (('medium',12),('high',23)):
            settings=dict(enabled=True,started=True,sensitivity=sensitivity,quiet_start='22:00',quiet_end='06:00',adults=False)
            clock=type('Clock',(dt.datetime,),{'now':classmethod(lambda cls:HABIT_NOW.replace(hour=hour))})
            with patch.object(learned,'person'),patch.object(ha_api,'mode',return_value='external'),patch.object(ha_api,'states_unreachable',return_value=False),patch.object(house,'_catalogue',return_value=[ROW]),patch.object(watch,'_settings',return_value=settings),patch.object(storage,'get_all_members',return_value=[]),patch.object(learned.dt,'datetime',clock):
                row=learned.overview(control_rules.Who('parent','quill',None,True))['checks'][0]
                self.assertTrue(row['speaks']);self.assertIsNone(row['silent_reason'])

class TimeAndReplay(unittest.TestCase):
    def test_elapsed_drive_minutes_and_wake_in_both_changes(self):
        zone=ZoneInfo('America/New_York');c=dict(conditions=[dict(type='drive_within',minutes=30)])
        for drive in (dt.datetime(2026,3,8,3,10,tzinfo=zone),dt.datetime(2026,11,1,1,10,tzinfo=zone,fold=1)):
            start=dt.datetime.fromtimestamp(drive.timestamp()-1800,zone)
            for seconds,expected in ((-1,False),(0,True),(1801,False)):
                at=dt.datetime.fromtimestamp(start.timestamp()+seconds,zone)
                self.assertEqual(checks.evaluate(c,checks.World(at,drives=[drive])),expected)
            self.assertEqual(watch._next_boundary(c,dt.datetime.fromtimestamp(start.timestamp()-1,zone),{},[drive]),start.timestamp())

    def test_nearly_whole_day_repeated_hour(self):
        zone=ZoneInfo('America/New_York');c=dict(conditions=[dict(type='between',start='01:45',end='01:15')])
        for minute in (0,10,14,15,30,44,45,59):
            at=dt.datetime(2026,11,1,1,minute,tzinfo=zone,fold=1)
            self.assertTrue(checks.evaluate(c,checks.World(at)),at)

    def test_replay_counts_days_not_episodes(self):
        start=dt.datetime(2027,1,1);end=start+dt.timedelta(days=10)
        c=dict(conditions=[dict(type='state',entity_id='binary_sensor.quill',states=['off']),dict(type='drive_within',minutes=30)],for_minutes=0)
        result=replay.replay(c,{'binary_sensor.quill':[(start,'off')]},{},[],start,end)
        self.assertEqual(result['status'],'ready');self.assertEqual(result['true_days'],10);self.assertEqual(result['tested_days'],10)

if __name__=='__main__':unittest.main()
