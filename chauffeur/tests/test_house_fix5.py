"""Final piece-two regression probes, with invented data only."""
from harness import check
import datetime as dt
import unittest
from copy import deepcopy
from services import house_drives, house_replay as replay
import test_house_drives as drives_fixture
NOW=drives_fixture.NOW

class Drives(unittest.TestCase):
    setUp=drives_fixture.Departures.setUp
    tomorrow=drives_fixture.Departures.tomorrow
    def test_overnight_row_edges(self):
        now=NOW.replace(hour=6)
        today=self.days['2027-01-01']['schedule']
        tomorrow=self.tomorrow()
        for hour,party,end in ((18,21,'2027-01-02T01:00:00'),(8,9,'2027-01-03T12:00:00')):
            first=dict(id='first',start=f'2027-01-01T{hour:02d}:00:00',end=f'2027-01-01T{party-1:02d}:45:00')
            overnight=dict(id='overnight',start=f'2027-01-01T{party:02d}:00:00',end=end)
            today.update(events=[first,overnight],assignments={'first':'quill','overnight':'quill'},initial_edges={'quill':{'first':dict(travel_mins=20)}})
            tomorrow.update(events=[deepcopy(overnight)],assignments={'overnight':'quill'},initial_edges={'quill':{'overnight':dict(travel_mins=20)}})
            self.assertEqual(house_drives.upcoming(now),[now.replace(hour=hour-1,minute=35)])
        tomorrow['events'].append(dict(id='later',start='2027-01-02T15:00:00',end='2027-01-02T16:00:00'))
        tomorrow['route_edges']={'quill':{'overnight':dict(to_event='later',travel_mins=40,home_waypoint=dict(to_home_mins=20,from_home_mins=20))}}
        tomorrow['events'][0]['end']='2027-01-02T01:00:00'
        today['events'][1]['end']='2027-01-02T01:00:00'
        self.assertIn(dt.datetime(2027,1,2,14,35),house_drives.upcoming(now))

    def test_overnight_event_left_for_from_home(self):
        now=NOW.replace(hour=6)
        today=self.days['2027-01-01']['schedule'];tomorrow=self.tomorrow()
        ride=dict(id='ride',start='2027-01-02T15:00:00',end='2027-01-02T16:00:00')
        for hour,end,later in ((21,'2027-01-02T01:00:00',False),(21,'2027-01-02T01:00:00',True),(9,'2027-01-02T17:00:00',False),(21,'2027-01-01T23:30:00',False)):
            long=dict(id='long',start=f'2027-01-01T{hour:02d}:00:00',end=end)
            edges={'quill':{'long':dict(travel_mins=10)}}
            today.update(events=[long],assignments={},initial_edges=deepcopy(edges))
            tomorrow.update(events=[deepcopy(long)],assignments={},initial_edges=deepcopy(edges))
            expected=[dt.datetime(2027,1,1,hour-1,45)]
            if later:
                # The solver starts each date from home.
                tomorrow['events'].append(ride);tomorrow['initial_edges']['quill']['ride']=dict(travel_mins=10)
                expected.append(dt.datetime(2027,1,2,14,45))
            self.assertEqual(house_drives.upcoming(now),expected)

    def test_quick_solve_is_unknown_and_full_solve_known(self):
        s=self.tomorrow();s.update(assignments={},initial_edges={})
        self.assertEqual(house_drives.upcoming(NOW),[])
        s['draft']=False
        self.assertEqual(house_drives.upcoming(NOW),[])
        s['draft']=True
        self.assertIsNone(house_drives.upcoming(NOW))

    def test_schedule_route_stores_whether_it_was_quick(self):
        import pathlib
        text=(pathlib.Path(__file__).parents[1]/'main.py').read_text(encoding='utf-8')
        row=text[text.index('        daily_schedule = {'):text.index('encoded_schedule = jsonable_encoder(daily_schedule)')]
        self.assertIn('"draft": bool(draft)',row)

class History(unittest.TestCase):
    def run_history(self,window,minutes,series):
        start=dt.datetime(2027,1,1)
        c=dict(conditions=[dict(type='state',entity_id='switch.car',states=['off']),dict(type='drive_within',minutes=30)]+window,for_minutes=minutes)
        return replay.replay(c,{'switch.car':series},{},[],start,start+dt.timedelta(days=10))
    def test_three_nights(self):
        start=dt.datetime(2027,1,1)
        rows=[(start,'on')]
        for day in (1,4,7):
            rows.extend([(start+dt.timedelta(days=day,hours=21),'off'),(start+dt.timedelta(days=day+1,hours=4),'on')])
        result=self.run_history([dict(type='between',start='21:00',end='04:00')],30,rows)
        self.assertEqual(result['true_days'],3)
        self.assertEqual(result['tested_days'],10)
    def test_too_short(self):
        start=dt.datetime(2027,1,1);rows=[(start,'on')]
        for day in range(10):
            rows.extend([(start+dt.timedelta(days=day,hours=12),'off'),(start+dt.timedelta(days=day,hours=12,minutes=1),'on')])
        result=self.run_history([],30,rows)
        self.assertEqual(result['true_days'],0)

class HabitEdits(unittest.TestCase):
    def test_current_window_words_and_active_days(self):
        from unittest.mock import patch
        from services import storage, house_learned as learned, house_finder as finder, house, ha_api, control_rules, house_watch as watch, house_checks as checks
        from test_house_habits_fix3 import Fix3
        from test_house_habits import ROW
        who=control_rules.Who('parent','quill',None,True)
        for original,window,words,days in (([365],dict(start='00:30',end='02:30'),'Monday to Friday nights',list(checks.WEEKDAYS[1:6])),([66],None,'Monday to Friday',list(checks.WEEKDAYS[:5])),([1080],dict(start='07:00',end='09:00'),'Monday to Friday',list(checks.WEEKDAYS[:5]))):
            for table in (storage.house_checks_table,storage.house_asks_table,storage.app_state_table):table.truncate()
            c=Fix3().night_habit(range(5),original);c.update(id='q',mode='ask');storage.save_house_check(c)
            with patch.object(learned,'person'),patch.object(house,'_catalogue',return_value=[ROW]),patch.object(finder,'retest'),patch.object(learned,'background'):
                learned.edit_check(who,'q',dict(between=window))
            saved=storage.get_house_check('q')
            self.assertEqual(next(x['days'] for x in saved['conditions'] if x['type']=='weekday'),days)
            settings=dict(enabled=True,started=True,sensitivity='medium',quiet_start='22:00',quiet_end='06:00',adults=False)
            with patch.object(learned,'person'),patch.object(ha_api,'mode',return_value='external'),patch.object(ha_api,'states_unreachable',return_value=False),patch.object(house,'_catalogue',return_value=[ROW]),patch.object(watch,'_settings',return_value=settings),patch.object(storage,'get_all_members',return_value=[]):
                row=learned.overview(who)['checks'][0]
            self.assertIn(words,row['watches'])

if __name__=='__main__':unittest.main()
