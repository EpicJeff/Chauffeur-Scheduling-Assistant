"""Real authenticated HTTP entry points; no external HA calls."""
import unittest
from unittest.mock import patch
from harness import check  # noqa: F401
from fastapi.testclient import TestClient
import main
from services import ha_api, twin_store, storage, control_rules
from test_mower_adapters import EID, REGISTRY, STATES, SERVICES


class ZoneAPI(unittest.TestCase):
    _real_services = staticmethod(ha_api.get_services)

    def setUp(self):
        if not storage.get_member('zone-parent'):
            storage.add_member(dict(id='zone-parent', name='Test parent', role='parent'))
        self.headers = {'X-Member-Token': storage.create_member_token('zone-parent')}
        self.client = TestClient(main.app)
        self.model = dict(buildings=[], site=dict(furniture=[dict(id='robot', object_kind='mower', mower_entity=EID)],
                     mow_zones=[dict(id='zone', mower='robot', area='switch.custom_front'),
                                dict(id='other', mower='another', area='switch.custom_back'), dict(id='empty', mower='robot', area=None)]))
        for name, value in [('current_model', self.model)]:
            p = patch.object(twin_store, name, return_value=value); p.start(); self.addCleanup(p.stop)
        for name, value in [('is_available', True), ('get_states', STATES), ('get_entity_registry', REGISTRY), ('get_services', SERVICES)]:
            p = patch.object(ha_api, name, return_value=value); p.start(); self.addCleanup(p.stop)
        self.call = patch.object(ha_api, 'call_service', return_value=[]).start()
        self.addCleanup(patch.stopall)
        self.url = '/api/house/twin/mowers/robot/'

    def post(self, zones):
        return self.client.post(self.url + 'mow', headers=self.headers, json={'zones': zones})

    def test_offline_areas_and_mow(self):
        with patch.object(ha_api, 'is_available', return_value=False):
            response = self.client.get(self.url + 'areas', headers=self.headers)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json(), dict(ha=False, supported=False, reason='Home Assistant is not connected.', areas=[]))
            self.assertEqual(self.post(['zone']).status_code, 503)
            self.call.assert_not_called()

    def test_areas_happy_path_guard_and_refusal(self):
        response = self.client.get(self.url + 'areas', headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()['supported'])
        with patch.object(control_rules, 'guard') as guard:
            response = self.post(['zone', 'zone'])
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json(), dict(ok=True, areas=['Front']))
            self.assertEqual(self.call.call_args.args, ('mammotion', 'start_mow', dict(entity_id=EID, areas=['switch.custom_front'])))
            self.assertEqual(set(guard.call_args.args[1]), {EID, 'switch.custom_front'})
        self.call.reset_mock()
        for zones in [['other'], ['empty'], ['missing'], [], 'zone']:
            response = self.post(zones)
            self.assertEqual(response.status_code, 400, response.text)
            self.call.assert_not_called()
        with patch.object(ha_api, 'get_entity_registry', return_value=[]):
            self.assertEqual(self.post(['zone']).status_code, 400)
            self.call.assert_not_called()
        with patch.object(ha_api, 'call_service', return_value=None):
            self.assertEqual(self.post(['zone']).status_code, 502)
        with patch.object(ha_api, 'call_service', side_effect=RuntimeError('unreachable')):
            self.assertEqual(self.post(['zone']).status_code, 502)

    def test_fallback_guards_all_switches_before_the_first_call(self):
        with patch.object(ha_api, 'get_services', return_value=[]), patch.object(control_rules, 'guard') as guard:
            self.assertEqual(self.post(['zone']).status_code, 200)
            self.assertEqual(set(guard.call_args.args[1]), {EID, 'switch.custom_front', 'switch.custom_back'})
            self.assertEqual([call.args[:2] for call in self.call.call_args_list],
                             [('switch', 'turn_off'), ('switch', 'turn_on'), ('lawn_mower', 'start_mowing')])
        self.call.reset_mock()
        with patch.object(ha_api, 'get_services', return_value=[]), patch.object(ha_api, 'call_service', return_value=None) as refused:
            self.assertEqual(self.post(['zone']).status_code, 502)
            self.assertEqual(refused.call_count, 1, 'a refusal must stop before starting the mower')

    def test_permissions_before_any_service(self):
        grid = control_rules.default_rules({})
        grid['people']['parent']['other'] = 'no'
        with patch.object(storage, 'get_settings', return_value={'ha_control': grid}):
            self.assertEqual(self.post(['zone']).status_code, 403)
            self.call.assert_not_called()

    def test_partial_switch_refusal_warns_about_changed_areas(self):
        for refusal in [None, RuntimeError('unreachable')]:
            with self.subTest(refusal=refusal), patch.object(ha_api, 'get_services', return_value=[]), \
                 patch.object(ha_api, 'call_service', side_effect=[[], refusal]) as calls:
                response = self.post(['zone'])
                self.assertEqual(response.status_code, 502)
                self.assertEqual(response.json()['detail'], "Home Assistant refused part of that mowing request; the mower's area switches may have changed.")
                self.assertEqual(calls.call_count, 2)

    def test_unread_services_refuses_without_switch_fallback(self):
        with patch.object(ha_api, 'get_services', self._real_services), \
             patch.object(ha_api, '_services_cache', {'ts': 0.0, 'data': None}), \
             patch.object(ha_api, '_request', return_value=None):
            response = self.post(['zone'])
            self.assertEqual(response.status_code, 502)
            self.assertEqual(response.json()['detail'], "Could not read Home Assistant's services.")
            self.call.assert_not_called()

    def test_service_list_cache_and_failure(self):
        # Exercise the helper itself, rather than this class's endpoint fake.
        helper = self._real_services
        with patch.object(ha_api, '_services_cache', {'ts': 0.0, 'data': None}), \
             patch.object(ha_api, '_request', return_value=SERVICES) as request:
            self.assertEqual(helper(), SERVICES)
            self.assertEqual(helper(), SERVICES)
            request.assert_called_once_with('GET', '/services')
            with patch.object(ha_api, '_request', return_value=None):
                self.assertEqual(helper(ttl=0), SERVICES)
        with patch.object(ha_api, '_services_cache', {'ts': 0.0, 'data': None}), \
             patch.object(ha_api, '_request', return_value=None):
            self.assertIsNone(helper())
        with patch.object(ha_api, '_services_cache', {'ts': 0.0, 'data': None}), \
             patch.object(ha_api, '_request', return_value=[]):
            self.assertEqual(helper(), [])
            with patch.object(ha_api, '_request', return_value=None):
                self.assertEqual(helper(ttl=0), [])


if __name__ == '__main__':
    unittest.main()
