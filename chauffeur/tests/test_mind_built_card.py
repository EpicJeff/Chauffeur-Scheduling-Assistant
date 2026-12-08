"""Mind's existing think may attach a validated card; the phone receives it."""
import unittest
from unittest.mock import patch

from harness import check  # noqa: F401
from fastapi.testclient import TestClient
import main
from services import access, built_cards, mind, storage
from test_kept_cards_routes import card


class MindBuiltCardTests(unittest.TestCase):
    def setUp(self):
        storage.mind_insights_table.truncate()
        storage.members_table.truncate()
        storage.add_member({'id': 'parent', 'name': 'Test parent', 'role': 'parent'})

    def think(self, value):
        insight = {'slug': 'driving', 'line': 'Tasks are building up.', 'refs': ['#event'],
                   'approach': 'Ask the parent to share tasks.', 'card': value}
        with patch.object(storage, 'get_settings', return_value={'mind_enabled': True}), \
                patch('services.model_pools.credentials', return_value=('stub', 'fake')), \
                patch.object(mind, 'snapshot', return_value='synthetic snapshot'), \
                patch.object(mind, '_bump_call', return_value=True), \
                patch.object(mind, '_pool_call', return_value={'insights': [insight]}) as model:
            result = mind.deep_think(force=True)
        self.assertEqual(result['status'], 'thought')
        model.assert_called_once()
        self.assertIn(built_cards.tool_description(), model.call_args.args[2])
        return storage.get_mind_insight_by_slug('driving')

    def test_valid_card_is_stored_and_phone_route_exposes_it(self):
        row = self.think(card())
        self.assertEqual(row['card']['kind'], 'built_card')
        self.assertEqual(row['card']['header'], {'title': 'Tasks'})
        token = storage.create_member_token('parent', proof='password', minted_on='personal')
        with patch.object(storage, 'get_settings', return_value={'auth_enforce': True}):
            r = TestClient(main.app, headers={'x-ingress-path': '/api/hassio_ingress/test',
                'x-forwarded-for': '192.0.2.10', 'X-Member-Token': token}).get('/api/mind/insights')
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()['insights'][0]['card'], row['card'])
        for viewer in (None, access.HOUSE, access.HOUSE_PARENT,
                       {'id': 'child', 'role': 'child'},
                       {'id': 'helper', 'role': 'helper'}, {'id': 'guest', 'role': 'guest'}):
            with self.subTest(viewer=viewer):
                self.assertNotIn('card', mind.visible_insights(viewer)[0])
        self.assertEqual(storage.get_mind_insight_by_slug('driving')['card'], row['card'])

    def test_invalid_card_dropped_and_insight_kept_including_on_update(self):
        self.think(card())
        for invalid in ({'header': {'title': '<b>x</b>'}, 'parts': []},
                        {'header': {'title': 'People'}, 'parts': [{'type': 'people', 'members': ['unknown']}]},
                        {**card(), 'buttons': [{'kind': 'propose', 'label': 'Propose', 'action_type': []}]}):
            with self.assertLogs(mind.logger, level='INFO') as logs:
                row = self.think(invalid)
            self.assertFalse(row.get('card'))
            self.assertEqual(row['state'], 'active')
            self.assertEqual(row['line'], 'Tasks are building up.')
            self.assertTrue(any('card' in line.lower() for line in logs.output))


if __name__ == '__main__':
    unittest.main()
