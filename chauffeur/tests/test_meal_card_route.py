"""Dinner cards read the same plate as the meal page without writing a plan."""
import unittest
from unittest.mock import patch
from harness import check  # noqa: F401
from fastapi.testclient import TestClient
import main
from services import auth, meals, storage


class MealRouteTests(unittest.TestCase):
    def setUp(self):
        storage.members_table.truncate(); storage.dishes_table.truncate()
        self.headers = {}
        for mid, role in [('meal-adult', 'adult'), ('meal-kid', 'child')]:
            storage.add_member({'id': mid, 'name': mid, 'role': role})
            self.headers[mid] = {'X-Member-Token': storage.create_member_token(mid, proof='password', minted_on='personal')}
        storage.dishes_table.insert({'id': 'soup', 'name': 'Soup', 'type': 'meal', 'finish_mins': 15})
        self.client = TestClient(main.app, headers={'x-ingress-path': '/api/hassio_ingress/test', 'x-forwarded-for': '192.0.2.10'})
        p = patch.object(storage, 'get_settings', return_value={'auth_enforce': True})
        p.start(); self.addCleanup(p.stop)

    def test_planned_and_unplanned_dates(self):
        with patch.object(meals, 'showing_plate', return_value={'dishes': [storage.get_dish('soup')]} ) as read, \
                patch.object(meals, 'plate_totals', return_value={'prep_ahead_mins': 0, 'finish_mins': 15}), \
                patch.object(storage, 'save_plate', create=True) as write:
            r = self.client.get('/api/argyle/meal?date=2026-12-10', headers=self.headers['meal-adult'])
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()['dishes'][0]['role'], 'entree')
            self.assertEqual(r.json()['hands_on_mins'], 15)
            self.assertTrue(r.json()['planned'])
            read.assert_called_once_with('2026-12-10'); write.assert_not_called()
        with patch.object(meals, 'showing_plate', return_value={'dishes': []}):
            for date in ['today', 'tomorrow', '2026-12-11']:
                r = self.client.get('/api/argyle/meal?date=' + date, headers=self.headers['meal-adult'])
                self.assertEqual(r.status_code, 200, r.text)
                self.assertFalse(r.json()['planned']); self.assertEqual(r.json()['dishes'], [])
                self.assertIsNone(r.json()['hands_on_mins'])

    def test_child_anonymous_bad_date_and_auth(self):
        self.assertEqual(auth.resolve('GET', '/api/argyle/meal'), auth.SIGNED_IN)
        with patch.object(meals, 'showing_plate') as read:
            self.assertEqual(self.client.get('/api/argyle/meal', headers=self.headers['meal-kid']).status_code, 403)
            self.assertEqual(self.client.get('/api/argyle/meal').status_code, 401)
            for value in ['yesterday', '2026-02-30']:
                self.assertEqual(self.client.get('/api/argyle/meal?date=' + value, headers=self.headers['meal-adult']).status_code, 400)
            read.assert_not_called()


if __name__ == '__main__':
    unittest.main()
