from harness import check
import unittest
from argyle_look_helpers import LookFixture
from fastapi.testclient import TestClient
from services import storage
import main

class Routes(LookFixture, unittest.TestCase):

    def test_people_page_owns_household_control(self):
        from unittest.mock import patch
        client = TestClient(main.app)
        with patch.object(storage, 'get_all_members', return_value=[]):
            people = client.get('/people')
            self.assertEqual(people.status_code, 200)
            self.assertIn('id="argyle-look"', people.text)
            self.assertIn('id="argyle-memory"', people.text)
            self.assertNotIn('id="argyle-look"', client.get('/config').text)

    def test_missing_look_is_bad_request(self):
        self.settings['auth_enforce'] = True
        client = TestClient(main.app)
        headers = {'X-Member-Token': storage.create_member_token('look-test')}
        for route in ('/api/argyle/look/me', '/api/argyle/look'):
            response = client.post(route, headers=headers, json={})
            self.assertEqual(response.status_code, 400, response.text)

    def test_explicit_null_resets_own_look(self):
        from services import argyle_look as looks
        self.settings['auth_enforce'] = True
        looks.set_own('look-test', {'hat': {'id': 'beanie'}})
        client = TestClient(main.app)
        headers = {'X-Member-Token': storage.create_member_token('look-test')}
        response = client.post('/api/argyle/look/me', headers=headers, json={'look': None})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNone(response.json()['own'])

    def test_explicit_null_resets_household_look(self):
        from services import argyle_look as looks
        self.settings['auth_enforce'] = True
        looks.set_household({'hat': {'id': 'beanie'}})
        client = TestClient(main.app)
        headers = {'X-Member-Token': storage.create_member_token('look-test')}
        response = client.post('/api/argyle/look', headers=headers, json={'look': None})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNone(looks.household())

    def test_malformed_look_does_not_reset(self):
        self.settings['auth_enforce'] = True
        client = TestClient(main.app)
        headers = {'X-Member-Token': storage.create_member_token('look-test')}
        for route in ('/api/argyle/look/me', '/api/argyle/look'):
            client.post(route, headers=headers, json={'look': {'hat': {'id': 'beanie'}}})
            before = client.get(route, headers=headers).json()
            for bad in ([], 'x', 5):
                response = client.post(route, headers=headers, json={'look': bad})
                self.assertEqual(response.status_code, 400, response.text)
                self.assertEqual(client.get(route, headers=headers).json(), before)

    def test_role_matrix(self):
        from services import argyle_look as looks
        from unittest.mock import patch
        self.settings['auth_enforce'] = True
        client = TestClient(main.app)
        routes = [('GET', '/api/argyle/look/me'), ('POST', '/api/argyle/look/me'),
                  ('GET', '/api/argyle/look'), ('POST', '/api/argyle/look'),
                  ('POST', '/api/argyle/look/pictures'),
                  ('GET', '/api/argyle/look/pictures/' + looks.key({}) + '/idle_light.webp')]
        for role in ('parent', 'adult', 'child', 'helper', 'guest', 'signed-out', 'wall'):
            storage.update_member('look-test', {'role': role})
            headers = {'X-Member-Token': storage.create_member_token('look-test')}
            if role == 'signed-out':
                headers = {}
            elif role == 'wall':
                headers = {'X-Device-Token': 'test-wall'}
            with patch.object(storage, 'get_device_by_token', return_value={'id': 'test-wall'}), patch.object(looks, 'save_pictures', return_value=True):
                for method, route in routes:
                    response = client.request(method, route, headers=headers,
                                              json={'look': {}, 'key': looks.key({})} if method == 'POST' else None)
                    allowed = role not in ('signed-out', 'wall') or (role == 'wall' and method == 'GET' and route != '/api/argyle/look/me')
                    if route == '/api/argyle/look' and method == 'POST':
                        allowed = role == 'parent'
                    with self.subTest(role=role, method=method, route=route):
                        if allowed:
                            self.assertIn(response.status_code, (200, 404), response.text)
                        else:
                            self.assertIn(response.status_code, (401, 403), response.text)

    def test_child_uploads_only_personal_namespace(self):
        import tempfile
        from pathlib import Path
        from services import argyle_look as looks
        from unittest.mock import patch
        from argyle_look_helpers import images
        self.settings['auth_enforce'] = True
        storage.update_member('look-test', {'role': 'child'})
        looks.set_own('look-test', {'tint': '#123456'})
        client = TestClient(main.app)
        headers = {'X-Member-Token': storage.create_member_token('look-test')}
        with tempfile.TemporaryDirectory() as tmp, patch.object(looks, 'root', lambda: Path(tmp)):
            for key in (looks.key(looks.for_member(storage.get_member('look-test'))),):
                response = client.post('/api/argyle/look/pictures', headers=headers, json={'key': key, 'pictures': images()})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertTrue(looks.pictures(key))
            household_key = looks.key(looks.for_member(None))
            response = client.post('/api/argyle/look/pictures', headers=headers,
                                   json={'key': household_key, 'scope': 'household', 'pictures': images()})
            self.assertEqual(response.status_code, 403)
            self.assertFalse(looks.pictures(household_key, household=True))
            other = looks.key({'tint': '#654321'})
            response = client.post('/api/argyle/look/pictures', headers=headers, json={'key': other, 'pictures': images()})
            self.assertEqual(response.status_code, 403)
            self.assertFalse(looks.pictures(other))

    def test_picture_namespaces_inheritance_and_parent_publication(self):
        import tempfile
        from pathlib import Path
        from services import argyle_look as looks
        from unittest.mock import patch
        from argyle_look_helpers import images
        self.settings['auth_enforce'] = True
        looks.set_household({'hat': {'id': 'crown'}})
        key = looks.key(looks.household())
        client = TestClient(main.app)
        headers = {'X-Member-Token': storage.create_member_token('look-test')}
        with tempfile.TemporaryDirectory() as tmp, patch.object(looks, 'root', lambda: Path(tmp)):
            self.assertEqual(client.post('/api/argyle/look/pictures', headers=headers,
                json={'key': key, 'pictures': images()}).status_code, 200)
            self.assertFalse(client.get('/api/argyle/look', headers=headers).json()['pictures'])
            me = client.get('/api/argyle/look/me', headers=headers).json()
            self.assertTrue(me['pictures'])
            self.assertEqual(me['picture_key'], key)
            self.assertEqual(client.post('/api/argyle/look/pictures', headers=headers,
                json={'key': key, 'scope': 'household', 'pictures': images()}).status_code, 200)
            me = client.get('/api/argyle/look/me', headers=headers).json()
            self.assertTrue(me['pictures'])
            self.assertEqual(me['picture_key'], 'h-' + key)
            self.assertTrue(looks.picture_path(key, 'idle_light', household=True).is_file())
            for address in (key, 'h-' + key):
                r = client.get('/api/argyle/look/pictures/' + address + '/idle_light.webp', headers=headers)
                self.assertEqual(r.status_code, 200)
                self.assertIn('immutable', r.headers['cache-control'])

    def test_ordinary_member_update_preserves_look(self):
        from services import argyle_look as looks
        self.settings['auth_enforce'] = True
        looks.set_own('look-test', {'hat': {'id': 'beanie'}})
        before = looks.own(storage.get_member('look-test'))
        client = TestClient(main.app)
        headers = {'X-Member-Token': storage.create_member_token('look-test')}
        response = client.put('/api/members/look-test', headers=headers, json={'name': 'Test parent'})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(looks.own(storage.get_member('look-test')), before)

    def test_ordinary_settings_update_preserves_household_look(self):
        from services import argyle_look as looks
        from unittest.mock import patch
        self.settings['auth_enforce'] = True
        looks.set_household({'hat': {'id': 'beanie'}})
        before = looks.household()
        client = TestClient(main.app)
        headers = {'X-Member-Token': storage.create_member_token('look-test')}
        with patch.object(storage, 'update_settings', side_effect=lambda data: self.settings.update(data)), patch.object(main, 'trigger_background_refresh'):
            response = client.post('/api/settings', headers=headers, json={'argyle_style': 'warm'})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(looks.household(), before)


if __name__ == '__main__':
    unittest.main()
