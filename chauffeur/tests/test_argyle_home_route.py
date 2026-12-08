"""Self-only Argyle home preference and its synthetic usage event.

Run from chauffeur/: python tests/test_argyle_home_route.py
"""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from harness import check  # noqa: F401 (isolates storage under TEMP)

from fastapi.testclient import TestClient
import main
from services import auth, storage


class ArgyleHomeRouteTests(unittest.TestCase):
    def setUp(self):
        storage.members_table.truncate()
        for mid in ('home-self', 'home-other'):
            storage.add_member({'id': mid, 'name': mid, 'role': 'adult', 'status': 'active'})
        settings = patch.object(storage, 'get_settings', return_value={
            'auth_enforce': True, 'usage_log_enabled': True})
        settings.start()
        self.addCleanup(settings.stop)
        self.token = storage.create_member_token('home-self', proof='password', minted_on='personal')
        self.client = TestClient(main.app, headers={
            'x-ingress-path': '/api/hassio_ingress/test', 'x-forwarded-for': '192.0.2.10'})
        self.headers = {'X-Member-Token': self.token}

    def members(self):
        response = self.client.get('/api/members', headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        return {m['id']: m for m in response.json()}

    def test_self_on_off_round_trip_and_legacy_default(self):
        self.assertIs(self.members()['home-self']['argyle_home'], False)
        for on in (True, False):
            response = self.client.post('/api/me/argyle_home', json={'on': on}, headers=self.headers)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json(), {'argyle_home': on})
            self.assertIs(storage.get_member('home-self')['argyle_home'], on)
            self.assertIs(self.members()['home-self']['argyle_home'], on)
            self.assertIs(self.members()['home-other']['argyle_home'], False)
            self.assertNotIn('argyle_home', storage.get_member('home-other'))

    def test_another_member_cannot_be_selected(self):
        # An injected target must never redirect the self preference write.
        response = self.client.post('/api/me/argyle_home?member_id=home-other',
                                    json={'on': True, 'member_id': 'home-other'}, headers=self.headers)
        self.assertEqual(response.status_code, 422, response.text)
        self.assertNotIn('argyle_home', storage.get_member('home-self'))
        self.assertNotIn('argyle_home', storage.get_member('home-other'))
        response = self.client.post('/api/me/argyle_home?member_id=home-other',
                                    json={'on': True}, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIs(storage.get_member('home-self')['argyle_home'], True)
        self.assertNotIn('argyle_home', storage.get_member('home-other'))

    def test_no_token_is_unauthorized_and_route_is_classified(self):
        self.assertEqual(auth.resolve('POST', '/api/me/argyle_home'), auth.SIGNED_IN)
        response = self.client.post('/api/me/argyle_home', json={'on': True})
        self.assertEqual(response.status_code, 401, response.text)
        # The handler also requires an acting member when audit mode is on.
        with patch.object(auth, 'enforcing', return_value=False):
            response = self.client.post('/api/me/argyle_home', json={'on': True})
        self.assertEqual(response.status_code, 401, response.text)

    def test_requires_an_actual_boolean(self):
        for body in ({}, {'on': 'false'}, {'on': 1}, {'on': None}):
            response = self.client.post('/api/me/argyle_home', json=body, headers=self.headers)
            self.assertEqual(response.status_code, 422, response.text)
        self.assertNotIn('argyle_home', storage.get_member('home-self'))

    def test_argyle_home_usage_is_recorded(self):
        with tempfile.TemporaryDirectory(prefix='argyle_home_usage_') as folder, \
                patch.dict(os.environ, CHAUFFEUR_USAGE_DIR=folder):
            response = self.client.post('/api/usage', json={'type': 'app_tab', 'category': 'argyle_home'},
                                        headers=self.headers)
            self.assertEqual(response.status_code, 204, response.text)
            rows = [json.loads(line) for file in Path(folder).glob('*.jsonl')
                    for line in file.read_text(encoding='utf-8').splitlines()]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['type'], 'app_tab')
            self.assertEqual(rows[0]['category'], 'argyle_home')


if __name__ == '__main__':
    unittest.main()
