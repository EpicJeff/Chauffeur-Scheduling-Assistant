"""Automatic lights: pure evidence on invented history, including real elapsed time."""
from harness import check
import datetime as dt
import unittest
from zoneinfo import ZoneInfo
from services import house_automatic as auto

START = dt.datetime(2026, 12, 1)
END = START + dt.timedelta(days=4)
LIGHT = dict(entity_id='light.driveway', domain='light', name='Driveway spotlight', _device_id='cam')
CAMERA = dict(entity_id='camera.driveway', domain='camera', name='Driveway camera', _device_id='cam')


def history(minutes=3, hours=(1, 9, 17)):
    series = [(START, 'off')]
    for day in range(4):
        for hour in hours:
            at = START + dt.timedelta(days=day, hours=hour)
            series.extend([(at, 'on'), (at + dt.timedelta(minutes=minutes), 'off')])
    return series


class Automatic(unittest.TestCase):
    def test_camera_and_device_duration(self):
        self.assertEqual(auto.judge(LIGHT, [LIGHT, CAMERA], history(), {}, END)['reason'], 'device')
        self.assertEqual(auto.judge(LIGHT, [LIGHT, CAMERA], [], {}, END)['reason'], 'device')
        self.assertIsNone(auto.judge(LIGHT, [LIGHT, CAMERA], history(300, (17,)), {}, END))
        self.assertIsNone(auto.judge({**LIGHT, 'state':'on', '_state':{'last_changed':START.isoformat()}}, [LIGHT, CAMERA], [], {}, END))
        self.assertIsNone(auto.judge(LIGHT, [LIGHT, CAMERA], [(START, 'off'), (START+dt.timedelta(hours=1), 'on')], {}, END))
        self.assertIsNone(auto.judge(LIGHT, [LIGHT, CAMERA], [(START, 'on'), (START+dt.timedelta(hours=5), 'off')], {}, END))
        switch = {**LIGHT, 'domain':'switch', 'entity_id':'switch.driveway'}
        self.assertIsNone(auto.judge(switch, [switch, CAMERA], [], {}, END))
        detector = dict(entity_id='binary_sensor.motion', domain='binary_sensor', name='Motion', _device_id='cam', _state={'attributes':{'device_class':'motion'}})
        self.assertEqual(auto.judge(LIGHT, [LIGHT, detector], history(), {}, END)['reason'], 'device')
        self.assertIsNone(auto.judge(LIGHT, [LIGHT, detector], [], {}, END))

    def test_away_timer_and_motion_without_device(self):
        people = {'person.one':[(START, 'away')]}
        row = {**LIGHT, '_device_id':None}
        for series in (history(), history(300, (18,))):
            evidence = auto.judge(row, [row], series, people, END)
            self.assertEqual(evidence['reason'], 'away')
            self.assertEqual(evidence['times'], len(auto.runs(series, END)))
            self.assertFalse(auto.evidence_against(series,auto.empty_spans(people,START,END),END,'away'))
        self.assertIsNone(auto.judge(row, [row], history(), {**people,'person.two':[(START,'unknown')]}, END))
        self.assertIsNone(auto.judge(row, [row], history(), {'person.one':[]}, END))
        self.assertIsNone(auto.judge(row, [row], history(), {}, END))

    def test_people_and_phone_lag(self):
        row = {**LIGHT, '_device_id':None}
        people=[]; series=[(START,'off')]
        for day in range(4):
            base=START+dt.timedelta(days=day)
            people.extend([(base,'home'),(base+dt.timedelta(hours=9),'away'),(base+dt.timedelta(hours=18),'home')])
            # Comes on five minutes before the phone catches up with arrival.
            series.extend([(base+dt.timedelta(hours=17,minutes=55),'on'),(base+dt.timedelta(hours=18,minutes=5),'off')])
        self.assertIsNone(auto.judge(row,[row],series,{'one':people},END))
        # Two forgotten lamps, switched on before leaving, are not evidence.
        series=[(START,'off'),(START+dt.timedelta(hours=8),'on'),(START+dt.timedelta(hours=19),'off'),(START+dt.timedelta(days=1,hours=8),'on'),(START+dt.timedelta(days=1,hours=19),'off')]
        self.assertIsNone(auto.judge(row,[row],series,{'one':people},END))

    def test_runs_and_unknown_edges(self):
        at=lambda m: START+dt.timedelta(minutes=m)
        series=[(at(0),'on'),(at(1),'off'),(at(2),'on'),(at(3),'on'),(at(4),'off'),(at(5),'on'),(at(6),'unavailable'),(at(7),'off'),(at(8),'unknown'),(at(9),'on'),(at(10),'off'),(at(11),'on')]
        self.assertEqual(auto.runs(series,at(20)),[(at(2),at(4))])
        midnight=START+dt.timedelta(hours=23,minutes=59)
        self.assertEqual(auto.runs([(START,'off'),(midnight,'on'),(midnight+dt.timedelta(minutes=3),'off')],END),[(midnight,midnight+dt.timedelta(minutes=3))])

    def test_fraction_and_rate_gates(self):
        row={**LIGHT,'_device_id':None}
        # Many on transitions end in an unread interval: not evidence of self-off.
        series=[(START,'off')]
        for day in range(4):
            at=START+dt.timedelta(days=day,hours=9)
            series.extend([(at,'on'),(at+dt.timedelta(minutes=3),'off'),
                           (at+dt.timedelta(hours=1),'on'),(at+dt.timedelta(hours=1,minutes=3),'unavailable'),(at+dt.timedelta(hours=2),'off')])
        self.assertIsNone(auto.judge(row,[row],series,{'one':[(START,'away')]},END))
        # A house empty most of the day, with almost all starts packed into home hours.
        people=[]; series=[(START,'off')]
        for day in range(4):
            at=START+dt.timedelta(days=day)
            people.extend([(at,'home'),(at+dt.timedelta(hours=1),'away'),(at+dt.timedelta(hours=23),'home')])
            series.extend([(at+dt.timedelta(hours=9),'on'),(at+dt.timedelta(hours=9,minutes=3),'off')])
            for minute in range(0,40,2):
                series.extend([(at+dt.timedelta(hours=23,minutes=minute),'on'),(at+dt.timedelta(hours=23,minutes=minute+1),'off')])
        self.assertIsNone(auto.judge(row,[row],series,{'one':people},END))

    def test_phone_margin_and_percentile_boundaries(self):
        row={**LIGHT,'_device_id':None}
        people=[]; series=[(START,'off')]
        for day in range(4):
            at=START+dt.timedelta(days=day)
            people.extend([(at,'home'),(at+dt.timedelta(hours=9),'away'),(at+dt.timedelta(hours=10),'home')])
            series.extend([(at+dt.timedelta(hours=9,minutes=10),'on'),(at+dt.timedelta(hours=9,minutes=50),'off')])
        self.assertEqual(auto.judge(row,[row],series,{'one':people},END)['times'],4)
        self.assertEqual(auto.judge(LIGHT,[LIGHT,CAMERA],history(30),{},END)['reason'],'device')
        self.assertIsNone(auto.judge(LIGHT,[LIGHT,CAMERA],history(31),{},END))

    def test_dst_and_empty_spans(self):
        tz=ZoneInfo('America/New_York')
        a=dt.datetime(2026,11,1,0,tzinfo=tz); b=dt.datetime(2026,11,2,0,tzinfo=tz)
        series=[(a,'off'),(dt.datetime(2026,11,1,1,50,tzinfo=tz),'on'),(dt.datetime(2026,11,1,1,10,tzinfo=tz,fold=1),'off')]
        # A backwards wall clock still gives a twenty minute run.
        run=auto.runs(series,b)[0]
        self.assertEqual((run[1].timestamp()-run[0].timestamp())/60,20)
        self.assertEqual(auto.empty_spans({'a':[(a,'away')],'b':[(a,'unknown'),(b,'away')]},a,b),[])
        self.assertEqual(auto.empty_spans({'a':[(a,'away')]},a,b),[(a,b)])
        spring=dt.datetime(2026,3,8,0,tzinfo=tz); next_day=dt.datetime(2026,3,9,0,tzinfo=tz)
        self.assertFalse(auto.evidence_against([(spring,'off')]+[(dt.datetime.fromtimestamp(spring.timestamp()+i*1800,tz),s) for i,s in enumerate(['on','off']*3,1)],auto.empty_spans({'a':[(spring,'away')]},spring,next_day),next_day,'away'))


if __name__ == '__main__': unittest.main()
