"""A real finder run can propose drives without ever sending the schedule."""
from test_house_finder import Fake, finder, storage, NOW, proposed
from unittest.mock import patch
import unittest
import json

class DriveFinder(unittest.TestCase):
    def test_accepts_both_and_entire_model_request_has_no_schedule(self):
        for condition in (dict(type='first_drive_before',time='07:30'),dict(type='drive_within',minutes=30)):
            with Fake() as f:
                f.members[0]['name']='Quill'
                secret=dict(events=[dict(id='testerson-secret',title='Quill violin rehearsal',location='Testerson Observatory',start='2027-01-05T06:17:23',end='2027-01-05T08:19:29',attendees=['Testerson Quill'])],assignments={'testerson-secret':'testerson'})
                storage.set_cached_schedule(secret)
                storage.save_cached_daily_schedule('2027-01-05',secret,'invented')
                f.answer=dict(places=[],narrow=[],checks=[proposed(conditions=[dict(type='state',entity_id='cover.garage',states=['open']),condition])])
                storage.save_house_check(dict(finder._validate_finder_check(proposed(action=None,conditions=[dict(type='state',entity_id='cover.garage',states=['open']),condition]),{'cover.garage':{}}),id='existing-drive',mode='ask',replay=dict(status='ready',days=10,asks_count=1)))
                for silent in (True,False):
                    storage.save_house_ask(dict(check_id='existing-drive',opened_ts=NOW.timestamp(),state='silent' if silent else 'answered',answer=None if silent else 'not_now',context=dict(weekday=6,time='05:47',home=['p1'])))
                requests=[]; model=f.model
                def capture(system,text,**kw):
                    requests.append(system+'\n'+text)
                    return model(system,text,**kw)
                with patch.object(finder,'_model',side_effect=capture),patch.object(storage,'get_cached_schedule',side_effect=AssertionError('finder must not read schedule')),patch.object(storage,'get_cached_daily_schedule',side_effect=AssertionError('finder must not read day')):
                    result=finder._run(NOW,background=False)
                self.assertNotIn('error',result)
                self.assertTrue(requests)
                for request in requests:
                    for value in ('testerson-secret','Quill violin rehearsal','Testerson Observatory','2027-01-05','06:17:23','08:19:29','Testerson Quill'):
                        self.assertNotIn(value,request)
                    self.assertNotIn('05:47',request)
                    self.assertNotIn('contexts',request)
                    self.assertNotIn('answer_counts',request)
                    self.assertIn('first_drive_before',request); self.assertIn('drive_within',request)
                    self.assertIn('720',request)
                saved=next(c for c in storage.get_house_checks() if c['id'] != 'existing-drive' and condition in c['conditions'])
                self.assertEqual(saved['replay']['status'],'ready')
                self.assertTrue(saved['replay']['drives_assumed'])

    def test_validation_limits_still_enforced(self):
        for condition in (dict(type='first_drive_before',time='25:00'),dict(type='drive_within',minutes=0),dict(type='drive_within',minutes=721),dict(type='drive_within',minutes=1.5)):
            with self.assertRaises(ValueError):
                finder._validate_finder_check(proposed(conditions=[dict(type='state',entity_id='cover.garage',states=['open']),condition]),{'cover.garage':{}})

if __name__=='__main__': unittest.main()
