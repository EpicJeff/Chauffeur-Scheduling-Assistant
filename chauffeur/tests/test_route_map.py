"""Static route images are authorized, metered, cached and fail empty."""
import tempfile
import contextlib
import io
import logging
import unittest
from pathlib import Path
from urllib.parse import urlencode
from unittest.mock import Mock, patch
from harness import check  # noqa: F401
from fastapi.testclient import TestClient
import main
from services import auth, maps, route_maps, storage


class RouteMapTests(unittest.TestCase):
    limit_checker = staticmethod(maps.check_usage_limits_and_spikes)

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

    def get(self, event='swim', leg_id=None):
        params = {'event_id': event}
        if leg_id is not None:
            params['leg_id'] = leg_id
        return self.client.get('/api/argyle/route_map', params=params, headers=self.headers)

    def test_url_encoded_long_calendar_event_and_leg(self):
        from services import built_cards
        event_id = ('0123456789abcdef' * 4
                    + '@group.calendar.google.com::abcdefghij0123456789klmnop_20261209T220000Z')
        leg_id = 'init_' + event_id
        schedule = {'events': [{'id': event_id, 'title': 'Swim', 'start': '2026-12-10T17:00:00',
                                'location': 'Pool'}],
                    'initial_edges': {'driver': {event_id: {'travel_mins': 20, 'driver_home_location': 'Home'}}}}
        with patch.object(storage, 'get_cached_schedule', return_value=schedule):
            for leg in (None, leg_id):
                part = {'type': 'place', 'event_id': event_id, **({'leg_id': leg} if leg else {})}
                card = built_cards.resolve_rich(built_cards.message_card({
                    'header': {'title': 'Route'}, 'parts': [part]}), storage.get_member('map-adult'))
                url = card['parts'][0]['data']['map_url']
                self.assertIn('%40group.calendar.google.com%3A%3A', url)
                response = self.client.get('/' + url, headers=self.headers)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.headers['content-type'], 'image/png')

    def test_place_map_uses_registered_owner_and_server_endpoints(self):
        from services import argyle_places
        place_id = argyle_places.register('12 Oak St', 'map-adult')
        with patch.object(route_maps, 'image', return_value=b'png') as image:
            response = self.client.get('/api/argyle/route_map', params={'place_id': place_id}, headers=self.headers)
            self.assertEqual(response.status_code, 200, response.text)
            image.assert_called_once_with('place:' + place_id, None, 'Home', '12 Oak St')
        storage.add_member({'id': 'other-map-adult', 'role': 'adult'})
        other = {'X-Member-Token': storage.create_member_token('other-map-adult', proof='password', minted_on='personal')}
        with patch.object(route_maps, 'image') as image:
            for headers, pid in ((other, place_id), (self.headers, '0000000000000000'), (self.headers, '../bad')):
                response = self.client.get('/api/argyle/route_map', params={'place_id': pid}, headers=headers)
                self.assertEqual(response.status_code, 404)
            self.assertEqual(self.client.get('/api/argyle/route_map', headers=self.headers).status_code, 400)
            image.assert_not_called()

    def test_long_route_is_sampled_and_full_url_is_bounded_before_metering(self):
        coords = [[-75 + i / 10000, 40 + i / 20000] for i in range(2000)]
        encode = maps._encode_polyline
        with patch.object(maps, 'get_route_geometry', return_value={'geometry': {'coordinates': coords}}), \
                patch.object(maps, '_encode_polyline', wraps=encode) as polyline:
            self.assertEqual(self.get().status_code, 200)
            points = polyline.call_args.args[0]
            self.assertLessEqual(len(points), 150)
            self.assertEqual((points[0], points[-1]), (coords[0], coords[-1]))
        url = self.network.call_args.args[0] + '?' + urlencode(self.network.call_args.kwargs['params'])
        self.assertLessEqual(len(url.encode('utf-8')), 7500)

    def test_oversize_encoding_steps_down_before_metering(self):
        coords = [[-75 + i / 10000, 40] for i in range(2000)]
        def encode(points):
            self.assertNotIn(unittest.mock.call('static_image'), self.usage.call_args_list)
            return '?' * len(points) * 30
        with patch.object(maps, 'get_route_geometry', return_value={'geometry': {'coordinates': coords}}), \
                patch.object(maps, '_encode_polyline', side_effect=encode) as polyline:
            self.assertEqual(self.get().status_code, 200)
            self.assertGreater(polyline.call_count, 1)
        url = self.network.call_args.args[0] + '?' + urlencode(self.network.call_args.kwargs['params'])
        self.assertLessEqual(len(url.encode('utf-8')), 7500)

    def test_provider_exception_never_exposes_fake_token(self):
        token = 'fake-map-token-never-log-this'
        self.network.side_effect = RuntimeError('https://provider.test/?access_token=' + token)
        output = io.StringIO()
        handler = logging.StreamHandler(output)
        root = logging.getLogger()
        root.addHandler(handler)
        try:
            with patch.object(maps, 'get_mapbox_api_key', return_value=token), \
                    contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                response = self.get()
        finally:
            root.removeHandler(handler)
            handler.close()
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b'')
        self.assertNotIn(token, output.getvalue())
        self.assertNotIn(token, response.text + str(response.headers))

    def test_leg_cache_separation_and_bad_leg_not_found(self):
        schedule = {'events': [{'id': 'swim', 'title': 'Swim', 'start': '2026-12-10T17:00:00', 'location': 'Pool'}],
                    'initial_edges': {'driver': {'swim': {'travel_mins': 20, 'driver_home_location': 'Home',
                        'pickup_waypoint': {'pickup_location': 'Pickup', 'from_driver_home_mins': 5, 'from_global_home_mins': 15}}}}}
        with patch.object(storage, 'get_cached_schedule', return_value=schedule):
            self.assertEqual(self.get(leg_id='init_swim_1').status_code, 200)
            self.assertEqual(self.get(leg_id='init_swim_2').status_code, 200)
            self.assertEqual(self.get().status_code, 200)
            self.assertEqual(self.network.call_count, 3)
            count = self.usage.call_count
            for leg in ('init_swim_1', 'init_swim_2', None):
                self.assertEqual(self.get(leg_id=leg).status_code, 200)
            self.assertEqual(self.network.call_count, 3)
            self.assertEqual(self.usage.call_count, count)
            self.assertEqual(self.get(leg_id='init_swim_9').status_code, 404)
            self.assertEqual(self.network.call_count, 3)

    def test_static_image_default_cap(self):
        with patch.object(maps, 'get_map_option', side_effect=lambda key, default: default) as option, \
                patch.object(storage, 'get_mapbox_usage', return_value=45000), \
                patch.object(storage, 'increment_mapbox_usage') as increment:
            self.assertFalse(self.limit_checker('static_image'))
            option.assert_called_once_with('mapbox_static_image_limit', 45000)
            increment.assert_not_called()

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

    def test_changed_endpoints_fetch_again_for_same_event_and_leg(self):
        self.assertEqual(self.get().status_code, 200)
        schedule = {'events': [{'id': 'swim', 'title': 'Swim',
                               'start': '2026-12-10T17:00:00', 'location': 'New pool'}]}
        with patch.object(storage, 'get_cached_schedule', return_value=schedule), \
                patch.object(maps, 'get_route_geometry', return_value={
                    'geometry': {'coordinates': [[-75, 40], [-73, 42]]}}) as geometry:
            self.assertEqual(self.get().status_code, 200)
            self.assertEqual(self.network.call_count, 2)
            geometry.assert_called_once_with('Home', 'New pool')
            with patch.object(maps, 'get_home_location', return_value='New home'):
                self.assertEqual(self.get().status_code, 200)
                self.assertEqual(self.network.call_count, 3)
                geometry.assert_called_with('New home', 'New pool')
                self.assertEqual(self.get().status_code, 200)
                self.assertEqual(self.network.call_count, 3)

    def test_missing_endpoints_refused_before_cache_read(self):
        with patch.object(Path, 'exists', return_value=True) as exists, \
                patch.object(Path, 'read_bytes', return_value=b'cached') as read:
            for origin, destination in [('', 'Pool'), ('Home', ''), (None, 'Pool'), ('Home', None)]:
                with self.subTest(origin=origin, destination=destination):
                    self.assertIsNone(route_maps.image('swim', None, origin, destination))
            exists.assert_not_called()
            read.assert_not_called()
        self.network.assert_not_called()
        self.usage.assert_not_called()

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
