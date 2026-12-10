"""Resolve mower siblings on their own HA device, including unassigned devices."""
import unittest
from unittest.mock import patch
from harness import check  # noqa: F401 (isolates storage)
from services import ha_api, twin_ha


def state(eid, **attrs):
    return dict(entity_id=eid, state='mowing', attributes=attrs)


class MowerSources(unittest.TestCase):
    def setUp(self):
        self.model = {'buildings': [], 'site': {'furniture': [
            dict(id='robot', object_kind='mower', mower_entity='lawn_mower.robot'),
            dict(id='basic', object_kind='mower', mower_entity='lawn_mower.basic'),
            dict(id='unlinked', object_kind='mower'), dict(id='dock', object_kind='mower_dock')]}}
        self.states = [state('lawn_mower.robot'), state('sensor.gps', latitude=40, longitude=-73),
                       state('device_tracker.robot', latitude=40, longitude=-73),
                       state('sensor.charge', device_class='battery'),
                       state('sensor.robot_progress', unit_of_measurement='%'),
                       state('sensor.progress_time', unit_of_measurement='min'),
                       state('lawn_mower.basic')]
        self.catalogue = dict(available=True, devices=[
            dict(device_id='robot', entity_id='lawn_mower.robot', area_id=None,
                 entities=[s['entity_id'] for s in self.states[:-1]]),
            dict(device_id='basic', entity_id='lawn_mower.basic', entities=['lawn_mower.basic'])])

    def test_sources_prefer_tracker_and_keep_device_boundaries(self):
        with patch.object(ha_api, 'get_states', return_value=self.states):
            result = twin_ha.mower_sources(self.model, self.catalogue)
        self.assertEqual(result['robot'], dict(mower='lawn_mower.robot', position='device_tracker.robot',
                                               battery='sensor.charge', progress='sensor.robot_progress'))
        self.assertEqual(result['basic'], dict(mower='lawn_mower.basic', position=None, battery=None, progress=None))
        self.assertEqual(result['unlinked'], dict(mower=None, position=None, battery=None, progress=None))
        self.assertNotIn('dock', result)

    def test_fallback_position_and_friendly_progress(self):
        self.states[2]['attributes'] = dict(latitude='unknown', longitude=-73)
        self.states[4] = state('sensor.job', friendly_name='Job progress', unit_of_measurement='%')
        self.catalogue['devices'][0]['entities'][4] = 'sensor.job'
        with patch.object(ha_api, 'get_states', return_value=self.states):
            result = twin_ha.mower_sources(self.model, self.catalogue)['robot']
        self.assertEqual(result['position'], 'sensor.gps')
        self.assertEqual(result['progress'], 'sensor.job')

    def test_missing_ha_device_and_failed_read(self):
        for catalogue in [None, {}, dict(available=False, devices=[]), dict(available=True, devices=[])]:
            with patch.object(ha_api, 'get_states', side_effect=RuntimeError('offline')):
                result = twin_ha.mower_sources(self.model, catalogue)
            self.assertEqual(result['robot'], dict(mower='lawn_mower.robot', position=None, battery=None, progress=None))
        with patch.object(ha_api, 'get_states', side_effect=RuntimeError('offline')):
            result = twin_ha.mower_sources(self.model, self.catalogue)
        self.assertEqual(result['robot']['position'], 'device_tracker.robot')

    def test_unavailable_tracker_without_attributes_and_stream_without_states(self):
        import main
        states = {'device_tracker.robot': dict(state='unavailable')}
        result = twin_ha.mower_sources(self.model, self.catalogue, states=states)
        self.assertEqual(result['robot']['position'], 'device_tracker.robot')
        catalogue = {**self.catalogue, 'areas': [], 'floors': []}
        with patch.object(main, '_house_ha_context', return_value=(self.model, catalogue)), \
             patch.object(ha_api, 'get_states', side_effect=AssertionError('stream must not fetch states')):
            self.assertTrue(set(self.catalogue['devices'][0]['entities']) <= main._house_stream_entities())

    def test_layout_and_stream_include_unassigned_mower_siblings(self):
        import main
        from fastapi.testclient import TestClient
        from services import storage
        storage.add_member(dict(id='mower-parent', name='Test parent', role='parent'))
        headers = {'X-Member-Token': storage.create_member_token('mower-parent')}
        catalogue = {**self.catalogue, 'areas': [], 'floors': []}
        with patch.object(main, '_house_ha_context', return_value=(self.model, catalogue)), \
             patch.object(ha_api, 'get_states', return_value=self.states):
            response = TestClient(main.app).get('/api/house/live', headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()['mower_sources']['robot']['position'], 'device_tracker.robot')
            self.assertTrue(any(d['entity_id'] == 'lawn_mower.robot'
                                for d in response.json()['devices']),
                            'unassigned linked mowers must reach the shared control path')
            self.assertTrue({'lawn_mower.robot', 'device_tracker.robot', 'sensor.charge', 'sensor.robot_progress'}
                            <= main._house_stream_entities())


if __name__ == '__main__':
    unittest.main()
