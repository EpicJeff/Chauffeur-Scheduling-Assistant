"""Static route images are authorized, metered, cached and fail empty."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from harness import check  # noqa: F401
from fastapi.testclient import TestClient
import main
from services import auth, maps, storage


class RouteMapTests(unittest.TestCase):
    def setUp(self):
        storage.members_table.truncate()
        storage.add_member({'id': 'map-adult', 'name': 'Test adult', 'role': 'adult'})
        self.headers = {'X-Member-Token': storage.create_member_token('map-adult', proof='password', minted_on='personal')}
        self.client = TestClient(main.app, headers={'x-ingress-path': '/api/hassio_ingress/test', 'x-forwarded-for': '192.0.2.10'})
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        values = [(storage, 'get_settings', {'auth_enforce': True}),
                  (storage, 'get_cached_schedule', {'events': [{'id': 'swim', 'title': 'Swim',
                    'start': '2026-12-10T17:00:00', 'location': 'Pool'}]}),
                  (maps, 'get_mapbox_api_key', 'invented-test-key'), (maps, 'get_home_location', 'Home'),
                  (maps, 'get_route_geometry', {'geometry': {'coordinates': [[-75, 40], [-74, 41]]}})]
        for module, name, value in values:
            p = patch.object(module, name, return_value=value); p.start(); self.addCleanup(p.stop)
        p = patch.object(storage, 'DB_PATH', str(Path(self.temp.name) / 'db.json'))
        p.start(); self.addCleanup(p.stop)
        p = patch.object(maps, 'check_usage_limits_and_spikes', return_value=True)
        self.usage = p.start(); self.addCleanup(p.stop)
        p = patch.object(maps.requests, 'get', return_value=Mock(status_code=200, content=b'\x89PNG\r\n\x1a\ntest'))
        self.network = p.start(); self.addCleanup(p.stop)

    def get(self, event='swim'):
        return self.client.get('/api/argyle/route_map', params={'event_id': event}, headers=self.headers)

    def test_fetch_then_cache_no_network_or_meter_on_hit(self):
        first = self.get()
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.headers['content-type'], 'image/png')
        self.assertEqual(self.get().content, first.content)
        self.network.assert_called_once()
        self.assertEqual(self.usage.call_args_list, [unittest.mock.call('static_image', check_only=True),
                                                    unittest.mock.call('static_image')])
        address = self.network.call_args.args[0]
        self.assertIn('/streets-v12/static/', address)
        self.assertIn('/640x320@2x', address)
        self.assertIn('path-', address)

    def test_refusal_no_key_disabled_missing_geometry_and_failure(self):
        for target, value in [('check_usage_limits_and_spikes', False), ('get_mapbox_api_key', None),
                              ('get_route_geometry', None), ('get_map_option', True)]:
            with self.subTest(target=target), patch.object(maps, target, return_value=value):
                r = self.get(); self.assertEqual(r.status_code, 204, r.text); self.assertEqual(r.content, b'')
        self.network.assert_not_called()
        self.network.side_effect = RuntimeError('network unavailable')
        self.assertEqual(self.get().status_code, 204)

    def test_hidden_missing_unauthenticated_and_auth_rule(self):
        self.assertEqual(auth.resolve('GET', '/api/argyle/route_map'), auth.SIGNED_IN)
        self.assertEqual(self.get('missing').status_code, 404)
        with patch('services.access.cached_schedule', return_value={'events': []}):
            self.assertEqual(self.get().status_code, 404)
        with patch('services.scope.reach', return_value='none'):
            self.assertEqual(self.get().status_code, 404)
        self.assertEqual(self.client.get('/api/argyle/route_map?event_id=swim').status_code, 401)
        self.network.assert_not_called()


if __name__ == '__main__':
    unittest.main()
