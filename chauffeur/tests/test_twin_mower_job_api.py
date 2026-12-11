"""Job reconstruction and real HTTP entry point, with invented HA history."""
import unittest
from unittest.mock import patch
import test_twin_mower_zone_api as zone_api
from services import ha_api, twin_ha, mower_jobs
from test_mower_adapters import EID


from test_mower_jobs import iso


class PositionHistory(unittest.TestCase):
    def test_state_history_honours_each_callers_ttl(self):
        initial = [[{'last_changed': iso(0), 'state': 'docked'},
                    {'last_changed': iso(2), 'state': 'mowing'}]]
        newer = [initial[0] + [{'last_changed': iso(5), 'state': 'docked'},
                             {'last_changed': iso(8), 'state': 'mowing'}]]
        with patch.object(ha_api, '_history_cache', {}), \
             patch.object(ha_api.time, 'time', return_value=1000) as clock, \
             patch.object(ha_api, '_request', return_value=initial) as request:
            self.assertEqual(mower_jobs.latest_job(ha_api.get_history(EID, 24))['start'], iso(2))
            clock.return_value = 1020; request.return_value = newer
            self.assertEqual(mower_jobs.latest_job(ha_api.get_history(EID, 24))['start'], iso(2))
            self.assertEqual(request.call_count, 1, 'default callers retain the five-minute cache')
            self.assertEqual(mower_jobs.latest_job(ha_api.get_history(EID, 24, ttl=15))['start'], iso(8))
            self.assertEqual(request.call_count, 2, 'short TTL applies even to a default-TTL cache entry')
            clock.return_value = 1034
            ha_api.get_history(EID, 24, ttl=15)
            self.assertEqual(request.call_count, 2)

    def test_existing_state_history_cache_and_failure(self):
        with patch.object(ha_api, '_history_cache', {}), patch.object(ha_api.time, 'time', return_value=1000) as clock, \
             patch.object(ha_api, '_request', return_value=[[{'last_changed': iso(0), 'state': 'docked'}]]) as request:
            self.assertEqual(ha_api.get_history(EID, 24), [(iso(0), 'docked')])
            self.assertEqual(ha_api.get_history(EID, 24), [(iso(0), 'docked')])
            self.assertEqual(request.call_count, 1)
            self.assertIn('no_attributes', request.call_args.kwargs['params'])
            clock.return_value = 1300; request.return_value = None
            self.assertEqual(ha_api.get_history(EID, 24), [(iso(0), 'docked')])
            self.assertEqual(ha_api.get_history(EID, 24), [(iso(0), 'docked')])
            self.assertEqual(request.call_count, 3)

    def test_full_attributes_cache_failure_and_empty(self):
        with patch.object(ha_api, '_position_history_cache', {}), patch.object(ha_api.time, 'time', return_value=100) as clock, \
             patch.object(ha_api, '_request', return_value=[[{'last_updated': iso(2), 'last_changed': iso(1),
                 'attributes': {'latitude': 40, 'longitude': 0}},
                 {'last_updated': iso(3), 'attributes': {'latitude': '40', 'longitude': 0}},
                 {'last_updated': iso(4), 'attributes': {'latitude': float('nan'), 'longitude': 0}}]]) as request:
            expected = [(iso(2), 40, 0)]
            self.assertEqual(ha_api.get_position_history('device_tracker.demo', iso(1), iso(9)), expected)
            params = request.call_args.kwargs['params']
            self.assertNotIn('minimal_response', params)
            self.assertNotIn('no_attributes', params)
            self.assertEqual(params['end_time'], iso(9))
            clock.return_value = 114
            self.assertEqual(ha_api.get_position_history('device_tracker.demo', iso(1), iso(9)), expected)
            self.assertEqual(request.call_count, 1)
            clock.return_value = 115; request.return_value = None
            self.assertEqual(ha_api.get_position_history('device_tracker.demo', iso(1), iso(9)), expected)
            self.assertEqual(ha_api.get_position_history('device_tracker.demo', iso(1), iso(9)), expected)
            self.assertEqual(request.call_count, 3)
            self.assertIsNone(ha_api.get_position_history('other', iso(1)))
            request.return_value = []
            self.assertEqual(ha_api.get_position_history('other', iso(1)), [])


class JobAPI(zone_api.ZoneAPI):
    def setUp(self):
        super().setUp()
        self.history = [(iso(0), 'docked'), (iso(2), 'mowing')]
        for module, name, value in [(ha_api, 'get_history', self.history),
                (ha_api, 'get_position_history', [(iso(3), 40, 0), (iso(4), 40.00001, 0)]),
                (twin_ha, 'catalogue', {'available': True, 'devices': [{'entity_id': EID,
                  'entities': [EID, 'device_tracker.demo']}]})]:
            p = patch.object(module, name, return_value=value); p.start(); self.addCleanup(p.stop)

    def get(self):
        response = self.client.get(self.url + 'job', headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_job_running_finished_areas_and_gaps(self):
        job = self.get()['job']
        self.assertEqual(job['start'], iso(2)); self.assertIsNone(job['end'])
        self.assertEqual(job['areas'], ['switch.custom_front'])
        self.assertEqual(len(job['runs'][0]), 2)
        self.history.extend([(iso(4), 'paused'), (iso(5), 'mowing'), (iso(6), 'docked')])
        job = self.get()['job']
        self.assertEqual(job['end'], iso(6)); self.assertEqual(len(job['runs'][0]), 1)

    def test_job_uses_short_history_ttl(self):
        with patch.object(ha_api, 'get_history', return_value=self.history) as history:
            self.get()
            history.assert_called_once_with(EID, 24, ttl=15)

    def test_catalogue_failure_keeps_job_with_empty_runs(self):
        with patch.object(twin_ha, '_catalogue_failed_until', 0), \
             patch.object(ha_api, 'mode', return_value='supervisor'), \
             patch.object(twin_ha, 'catalogue', side_effect=RuntimeError('temporarily unavailable')) as catalogue:
            expected = {'ha': True, 'job': {'start': iso(2), 'end': None, 'runs': []}, 'partial': True}
            self.assertEqual(self.get(), expected)
            self.assertEqual(self.get(), expected)
            self.assertEqual(catalogue.call_count, 1, 'the shared catalogue backoff is honoured')

    def test_absent_offline_unlinked_and_wall_auth(self):
        self.history.clear(); self.assertEqual(self.get(), {'ha': True, 'job': None})
        with patch.object(ha_api, 'is_available', return_value=False):
            self.assertEqual(self.get(), {'ha': False, 'job': None})
        self.model['site']['furniture'][0]['mower_entity'] = None
        self.assertEqual(self.get(), {'ha': True, 'job': None})
        from services import auth
        self.assertIn(('GET', '/api/house/twin/mowers/{object_id}/job', auth.WALL, None), auth.RULES)


if __name__ == '__main__':
    unittest.main()
