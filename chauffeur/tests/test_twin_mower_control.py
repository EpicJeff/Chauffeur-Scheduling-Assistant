"""Real hosted-card service entry point, HA calls stubbed."""
import unittest
from unittest.mock import patch
from harness import check  # noqa: F401
from fastapi.testclient import TestClient
import main
from services import control_rules, ha_api, storage


class MowerControl(unittest.TestCase):
    def test_card_services_use_other_permissions_and_refuse_reload(self):
        storage.add_member(dict(id='mower-parent', name='Test parent', role='parent'))
        headers = {'X-Member-Token': storage.create_member_token('mower-parent')}
        client = TestClient(main.app)
        states = [dict(entity_id='lawn_mower.robot', state='docked', attributes={})]
        with patch.object(ha_api, 'get_states', return_value=states), \
             patch.object(ha_api, 'mode', return_value='direct'), \
             patch.object(ha_api, 'is_available', return_value=True), \
             patch.object(ha_api, 'get_state', return_value=states[0]), \
             patch.object(ha_api, 'call_service', return_value=[]) as call:
            for service in ['start_mowing', 'pause', 'dock']:
                response = client.post('/api/ha/card/service', headers=headers,
                                       json=dict(domain='lawn_mower', service=service, data=dict(entity_id='lawn_mower.robot')))
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(call.call_args.args[:2], ('lawn_mower', service))
            call.reset_mock()
            response = client.post('/api/ha/card/service', headers=headers,
                                   json=dict(domain='lawn_mower', service='reload', data=dict(entity_id='lawn_mower.robot')))
            self.assertEqual(response.status_code, 400)
            call.assert_not_called()
            grid = control_rules.default_rules({})
            grid['people']['parent']['other'] = 'no'
            with patch.object(storage, 'get_settings', return_value={'ha_control': grid}):
                response = client.post('/api/ha/card/service', headers=headers,
                                       json=dict(domain='lawn_mower', service='dock', data=dict(entity_id='lawn_mower.robot')))
                self.assertEqual(response.status_code, 403, response.text)
                call.assert_not_called()


if __name__ == '__main__':
    unittest.main()
