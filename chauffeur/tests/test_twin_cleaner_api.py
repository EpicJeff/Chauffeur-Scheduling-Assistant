"""Real HTTP entry points with invented rooms and no external service calls."""
from copy import deepcopy
import unittest
from unittest.mock import patch
from harness import check  # noqa: F401
from fastapi.testclient import TestClient
import main
from services import ha_api, twin_store, storage, control_rules, cleaner_runs, cleaner_adapters, twin_ha, auth
from test_cleaner_adapters import EID, REGISTRY, STATES


class CleanerAPI(unittest.TestCase):
    def test_floor_map_position_unlinked_none_and_draft(self):
        home = self.model['buildings'][0]
        home['items'].append(dict(id='up-dock', object_kind='cleaner_dock', robot='robot', host={'floor': 'upper'}))
        registry = deepcopy(REGISTRY)
        registry[0]['options']['vacuum']['area_mapping']['upper'] = ['rid_pmapB/1']
        registry.append(dict(entity_id='device_tracker.pose', device_id='robot', platform='roomba_plus'))
        states = deepcopy(STATES)
        states[3]['state'] = 'unknown'
        states[1].update(last_changed='2026-12-15T10:00:00Z', attributes={'pmap_id': 'pmapB'})
        states.append(dict(entity_id='device_tracker.pose', last_updated='2026-12-15T11:00:00Z',
                           attributes={'x_mm': 1, 'y_mm': 2, 'pmap_id': 'pmapB'}))
        storage.set_app_state('twin_cleaner_floors', {})
        with patch.object(ha_api, 'get_entity_registry', return_value=registry), patch.object(ha_api, 'get_states', return_value=states):
            floor = self.client.get(self.url+'rooms', headers=self.headers).json()['floor']
            self.assertEqual((floor['dock'], floor['by']), ('up-dock', 'map'))
            states[1]['state'] = 'unavailable'
            self.assertEqual(self.client.get(self.url+'rooms', headers=self.headers).json()['floor']['by'], 'position')
            with patch.object(twin_store, 'published_model', return_value={}):
                self.assertEqual(self.client.post(self.url+'floor', json={'dock': 'dock'}, headers=self.headers).status_code, 400)
                response = self.client.post(self.url+'floor?draft=true', json={'dock': 'dock'}, headers=self.headers)
                self.assertEqual(response.status_code, 200, response.text)
        home['items'][0]['vacuum_entity'] = None
        floor = self.client.get(self.url+'rooms', headers=self.headers).json()['floor']
        self.assertEqual((floor['dock'], floor['by'], floor['since']), ('dock', 'home', None))
        home['items'][0]['dock'] = None
        home['items'] = home['items'][:1]
        self.assertIsNone(self.client.get(self.url+'rooms', headers=self.headers).json()['floor'])

    def test_floor_signal_pick_guard_offline_and_all_dock_rooms(self):
        home = self.model['buildings'][0]
        home['items'].append(dict(id='up-dock', object_kind='cleaner_dock', robot='robot', host={'floor': 'upper'}))
        registry = deepcopy(REGISTRY)
        registry[0]['options']['vacuum']['area_mapping']['upper'] = ['pmapB_1']
        states = deepcopy(STATES)
        states[3]['attributes']['area_id'] = 'upper'
        states[3]['last_changed'] = '2026-12-15T10:00:00Z'
        storage.set_app_state('twin_cleaner_floors', {})
        with patch.object(ha_api, 'get_entity_registry', return_value=registry) as rr, \
             patch.object(ha_api, 'get_states', return_value=states) as rs:
            body = self.client.get(self.url+'rooms', headers=self.headers).json()
            self.assertEqual(body['floor']['dock'], 'up-dock')
            self.assertEqual(body['floor']['by'], 'room')
            self.assertEqual(len(body['floor']['docks']), 2)
            self.assertEqual((rr.call_count, rs.call_count), (1, 1))
            self.assertEqual(storage.get_app_state('twin_cleaner_floors', {})['robot']['by'], 'seen')
            with patch.object(storage, 'set_app_state', wraps=storage.set_app_state) as write:
                for _ in range(2):
                    self.assertEqual(self.client.get(self.url+'rooms', headers=self.headers).json()['floor'], body['floor'])
                write.assert_not_called()
            with patch.object(control_rules, 'guard') as guard:
                response = self.client.post(self.url+'floor', json={'dock': 'dock'}, headers=self.headers)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()['floor']['dock'], 'dock')
                self.assertEqual(guard.call_args.args[1], [EID])
            self.assertEqual(storage.get_app_state('twin_cleaner_floors', {})['robot']['by'], 'picked')
            self.assertEqual(self.client.get(self.url+'rooms', headers=self.headers).json()['floor']['by'], 'picked')
            for dock in ('foreign', None, ['dock']):
                response = self.client.post(self.url+'floor', json={'dock': dock}, headers=self.headers)
                self.assertEqual(response.status_code, 400, response.text)
                self.assertEqual(response.json()['detail'], 'Choose a dock linked to this robot.')
            with patch.object(control_rules, 'guard', side_effect=main.HTTPException(403, 'Not allowed.')):
                self.assertEqual(self.client.post(self.url+'floor', json={'dock': 'dock'}, headers=self.headers).status_code, 403)
        with patch.object(ha_api, 'is_available', return_value=False):
            body = self.client.get(self.url+'rooms', headers=self.headers).json()
            self.assertEqual(body['floor']['dock'], 'dock')
            self.assertEqual(body['floor']['by'], 'home')
            self.assertIn('upper', [r['room'] for r in body['rooms']])
        registry[0].pop('options')
        with patch.object(ha_api, 'get_entity_registry', return_value=registry):
            self.assertIn('upper', [r['room'] for r in self.client.get(self.url+'rooms', headers=self.headers).json()['rooms']])
        self.assertEqual(auth.resolve('POST', '/api/house/twin/cleaners/{object_id}/floor'), auth.WALL)
        self.call.assert_not_called()

    def setUp(self):
        storage.add_member(dict(id='cleaner-parent', name='Test parent', role='parent'))
        self.headers = {'X-Member-Token': storage.create_member_token('cleaner-parent')}
        self.client = TestClient(main.app)
        self.model = dict(buildings=[dict(id='home', levels=[], rooms=[
            dict(id='studio', name='Studio', level='lower', ha_area='studio'),
            dict(id='hall', name='Hall', level='lower', ha_area='hall'),
            dict(id='empty', name='Empty', level='lower', ha_area=None),
            dict(id='skip', level='lower', ha_area='skip'), dict(id='upper', level='upper', ha_area='upper')],
            items=[dict(id='robot', object_kind='robot_vacuum', vacuum_entity=EID,
                        dock='dock', skip_rooms=['skip'], host={'floor': 'upper'}),
                   dict(id='dock', object_kind='cleaner_dock', host={'floor': 'studio'})])],
            site={'yard_rooms': [dict(id='yard', level='lower', ha_area='yard')]})
        for name in ['current_model', 'published_model']:
            p = patch.object(twin_store, name, return_value=self.model); p.start(); self.addCleanup(p.stop)
        for name, value in [('is_available', True), ('get_states', STATES), ('get_entity_registry', REGISTRY), ('get_history', []), ('get_area_registry', [])]:
            p = patch.object(ha_api, name, return_value=value); p.start(); self.addCleanup(p.stop)
        self.call = patch.object(ha_api, 'call_service', return_value=[]).start()
        self.record = patch.object(cleaner_runs, 'record_start').start()
        self.addCleanup(patch.stopall)
        self.url = '/api/house/twin/cleaners/robot/'

    def test_attribute_history_cache_keeps_attributes_and_retries_failures(self):
        rows = [[dict(last_updated='2026-12-14T10:00:00Z', attributes={'x_mm':1, 'y_mm':2})]]
        with patch.object(ha_api, '_attribute_history_cache', {}), patch.object(ha_api, '_request', return_value=rows) as request:
            value = ha_api.get_attribute_history('device_tracker.pose', '2026-12-14T00:00:00Z')
            self.assertEqual(value, rows[0])
            self.assertNotIn('no_attributes', request.call_args.kwargs['params'])
            self.assertNotIn('minimal_response', request.call_args.kwargs['params'])
            self.assertEqual(request.call_args.kwargs['params']['significant_changes_only'], '0')
            ha_api.get_attribute_history('device_tracker.pose', '2026-12-14T00:00:00Z')
            self.assertEqual(request.call_count, 1)
        with patch.object(ha_api, '_attribute_history_cache', {}), patch.object(ha_api, '_request', return_value=None) as request:
            for _ in range(2): self.assertEqual(ha_api.get_attribute_history('device_tracker.pose', 'today'), [])
            self.assertEqual(request.call_count, 2)

    def test_path_today_distance_even_thinning_and_auth(self):
        from datetime import datetime, timedelta
        now = datetime.fromisoformat('2026-12-14T15:00:00-05:00')
        class Clock:
            @staticmethod
            def now(zone=None): return now
        registry = REGISTRY + [dict(entity_id='device_tracker.pose', device_id='robot')]
        states = STATES + [dict(entity_id='device_tracker.pose', attributes={'x_mm': 0, 'y_mm': 0})]
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        def row(t, x): return dict(last_updated=t.isoformat(), attributes={'x_mm': x, 'y_mm': 0})
        history = [row(midnight-timedelta(seconds=1), -1000), row(midnight, 0), row(midnight+timedelta(seconds=1), 49),
                   row(midnight+timedelta(seconds=2), 50), row(midnight+timedelta(seconds=3), float('nan'))]
        with patch.object(main, 'datetime', Clock), patch.object(ha_api, 'get_states', return_value=states), \
             patch.object(ha_api, 'get_entity_registry', return_value=registry), \
             patch.object(ha_api, 'get_attribute_history', return_value=history) as read:
            response = self.client.get(self.url+'path', headers=self.headers)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual([p[1] for p in response.json()['points']], [0, .05])
            self.assertEqual(read.call_args.args[:2], ('device_tracker.pose', midnight.isoformat()))
            history[:] = [row(now+timedelta(seconds=s), s*1000) for s in (1, 60, 61, 600)]
            self.assertEqual([p[1] for p in self.client.get(self.url+'path', headers=self.headers).json()['points']], [1, 60])
            history[:] = [row(midnight+timedelta(seconds=i), i*100) for i in range(8001)]
            points = self.client.get(self.url+'path', headers=self.headers).json()['points']
            self.assertEqual(len(points), 4000)
            self.assertEqual((points[0][1], points[-1][1]), (0, 800))
            self.assertTrue(all(0.1 <= b[1]-a[1] <= .31 for a,b in zip(points, points[1:])))
        with patch.object(ha_api, 'is_available', return_value=False):
            self.assertEqual(self.client.get(self.url+'path', headers=self.headers).json()['points'], [])
        self.assertEqual(self.client.get(self.url+'path', headers=self.headers).json()['points'], [])
        self.assertEqual(auth.resolve('GET', '/api/house/twin/cleaners/{object_id}/path'), auth.WALL)
        with patch.object(twin_store, 'published_model', return_value={}):
            self.assertEqual(self.client.get(self.url+'path', headers=self.headers).status_code, 400)
            self.assertEqual(self.client.get(self.url+'path?draft=true', headers=self.headers).status_code, 200)

    def post(self, rooms): return self.client.post(self.url + 'clean', headers=self.headers, json={'rooms': rooms})

    def test_rooms_online_offline_and_served_level(self):
        response = self.client.get(self.url + 'rooms', headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertTrue(body['ha']); self.assertTrue(body['supported'])
        self.assertEqual([r['room'] for r in body['rooms']], ['studio', 'hall'])
        self.assertTrue(all(r['can_clean'] for r in body['rooms']))
        self.assertEqual(body['of'], 2)
        self.assertEqual(body['unmapped'], [
            dict(building='home', room='empty', name='Empty', why='Link this room to a Home Assistant area.'),
            dict(building='home', room='skip', name='', why="Not on this robot's map. Map it in Home Assistant.")])
        with patch.object(ha_api, 'is_available', return_value=False):
            body = self.client.get(self.url + 'rooms', headers=self.headers).json()
            self.assertFalse(body['ha'])
            self.assertEqual(body['unmapped'], [])
            self.assertEqual([r['room'] for r in body['rooms']], ['studio', 'hall', 'empty', 'skip'])
            self.assertTrue(all(r['state'] == 'not_yet' and not r['can_clean'] and r['why'] == 'Home Assistant is not connected.' for r in body['rooms']))
            self.assertEqual(self.post([['home', 'studio']]).status_code, 503)
            self.call.assert_not_called()

    def test_clean_order_guard_record_and_refusals(self):
        with patch.object(control_rules, 'guard') as guard:
            response = self.post([['home', 'hall'], ['home', 'studio'], ['home', 'hall']])
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(self.call.call_args.args, ('vacuum', 'clean_area', {'entity_id': EID, 'cleaning_area_id': ['hall', 'studio']}))
            self.assertEqual(guard.call_args.args[1], [EID])
            self.assertEqual(self.record.call_args.args[:2], (EID, ['hall', 'studio']))
        self.call.reset_mock(); self.record.reset_mock()
        for rooms in [[['home', 'upper']], [['home', 'skip']], [['home', 'empty']], [[None, 'yard']], [['wrong', 'studio']], [], 'studio', [[{}]], [[['home'], 'studio']]]:
            response = self.post(rooms)
            self.assertEqual(response.status_code, 400, response.text)
        self.call.assert_not_called(); self.record.assert_not_called()
        with patch.object(ha_api, 'get_states', return_value=[]):
            response = self.post([['home', 'studio']]); self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json()['detail'], "This robot's integration can't clean by room.")
        for refusal in [None, RuntimeError('offline')]:
            with patch.object(ha_api, 'call_service', side_effect=[refusal]):
                self.assertEqual(self.post([['home', 'studio']]).status_code, 502)
        self.record.assert_not_called()

    def test_mapping_guard_draft_and_no_dock(self):
        rows = deepcopy(REGISTRY); rows[0]['options']['vacuum']['area_mapping'] = {'hall': ['rid_8']}
        with patch.object(ha_api, 'get_entity_registry', return_value=rows):
            self.assertEqual(self.post([['home', 'studio']]).status_code, 400)
        with patch.object(control_rules, 'guard', side_effect=main.HTTPException(403, 'Not allowed.')):
            self.assertEqual(self.post([['home', 'hall']]).status_code, 403)
        self.call.assert_not_called(); self.record.assert_not_called()
        self.model['buildings'][0]['items'][0]['dock'] = None
        response = self.client.get(self.url + 'rooms?draft=true', headers=self.headers)
        self.assertEqual([r['room'] for r in response.json()['rooms']], ['studio', 'hall'])

    def test_mapping_spans_levels_and_buildings_in_plan_order(self):
        home = self.model['buildings'][0]
        home['levels'] = [dict(id='lower'), dict(id='upper')]
        home['rooms'].insert(0, home['rooms'].pop())  # authored rooms need not be level-sorted
        home['rooms'].append(dict(id='ghost', level='lower', ha_area='hall', state='ghost'))
        self.model['buildings'].append(dict(id='annex', levels=[dict(id='ground')], rooms=[
            dict(id='studio', name='Annex', level='ground', ha_area='hall')]))
        registry = deepcopy(REGISTRY)
        registry[0]['options']['vacuum']['area_mapping']['upper'] = ['map_b_1']
        with patch.object(ha_api, 'get_entity_registry', return_value=registry) as read_registry, \
             patch.object(ha_api, 'get_states', return_value=STATES) as read_states:
            body = self.client.get(self.url+'rooms', headers=self.headers).json()
            self.assertEqual([(r['building'], r['room']) for r in body['rooms']],
                             [('home', 'studio'), ('home', 'hall'), ('home', 'upper'), ('annex', 'studio')])
            self.assertEqual(read_registry.call_count, 1)
            self.assertEqual(read_states.call_count, 1)
            read_registry.reset_mock(); read_states.reset_mock()
            self.assertEqual(self.post([['home', 'upper']]).status_code, 200)
            self.assertEqual(read_registry.call_count, 1)
            self.assertEqual(read_states.call_count, 1)
        response = self.post([['home', 'skip']])
        self.assertEqual(response.json()['detail'], 'Every selected room must be served by this robot.')

    def test_no_mapping_and_empty_mapping(self):
        registry = deepcopy(REGISTRY); registry[0].pop('options')
        with patch.object(ha_api, 'get_entity_registry', return_value=registry):
            body = self.client.get(self.url+'rooms', headers=self.headers).json()
            self.assertEqual([r['room'] for r in body['rooms']], ['studio', 'hall', 'empty', 'skip'])
            self.assertEqual(body['unmapped'], [])
        registry[0]['options'] = {'vacuum': {'area_mapping': {}}}
        with patch.object(ha_api, 'get_entity_registry', return_value=registry):
            body = self.client.get(self.url+'rooms', headers=self.headers).json()
            self.assertEqual(body['rooms'], [])
            self.assertEqual(len(body['unmapped']), 4)

    def test_legacy_area_name_resolves_for_support_progress_and_clean(self):
        self.model['buildings'][0]['rooms'][0]['ha_area'] = 'Studio'
        now = main.datetime.fromisoformat('2026-12-14T15:00:00-05:00')
        class Clock:
            @staticmethod
            def now(zone=None): return now
        registry = [dict(area_id='studio', name='Studio'), dict(area_id='hall', name='Hall')]
        with patch.object(ha_api, 'get_area_registry', return_value=registry), patch.object(main, 'datetime', Clock):
            response = self.client.get(self.url + 'rooms', headers=self.headers)
            self.assertEqual(response.status_code, 200, response.text)
            room = response.json()['rooms'][0]
            self.assertEqual(room['area_id'], 'studio')
            self.assertTrue(room['can_clean'])
            self.assertEqual(room['state'], 'done')
            self.assertEqual(room['at'], STATES[1]['state'])
            states = deepcopy(STATES); states[0]['state'] = 'cleaning'
            with patch.object(ha_api, 'get_states', return_value=states):
                self.assertEqual(self.client.get(self.url + 'rooms', headers=self.headers).json()['rooms'][0]['state'], 'now')
            response = self.post([['home', 'studio']])
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(self.call.call_args.args[2]['cleaning_area_id'], ['studio'])
            self.assertEqual(self.record.call_args.args[1], ['studio'])
        self.assertEqual(self.model['buildings'][0]['rooms'][0]['ha_area'], 'Studio')
        # Keep authored ids when an unavailable/empty registry cannot resolve them.
        with patch.object(ha_api, 'get_area_registry', return_value=[]):
            response = self.post([['home', 'hall']])
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(self.call.call_args.args[2]['cleaning_area_id'], ['hall'])

    def test_guard_covers_entire_adapter_plan_before_any_calls(self):
        calls = [('switch', 'turn_on', {'entity_id': 'switch.helper'}),
                 ('vacuum', 'clean_area', {'entity_id': [EID, 'switch.helper', 'script.helper']})]
        def authorize(request, targets, **kwargs):
            self.assertEqual(targets, [EID, 'switch.helper', 'script.helper'])
            self.assertEqual(kwargs['states'], {state['entity_id']: state for state in STATES})
            self.call.assert_not_called()
        with patch.object(cleaner_adapters.RoombaPlus, 'clean', return_value=calls), \
             patch.object(control_rules, 'guard', side_effect=authorize):
            self.assertEqual(self.post([['home', 'hall']]).status_code, 200)
            self.assertEqual(self.call.call_count, 2)
        self.call.reset_mock(); self.record.reset_mock()
        with patch.object(cleaner_adapters.RoombaPlus, 'clean', return_value=calls), \
             patch.object(control_rules, 'guard', side_effect=main.HTTPException(403, 'Not allowed.')) as guard:
            self.assertEqual(self.post([['home', 'hall']]).status_code, 403)
            self.assertEqual(guard.call_args.args[1], [EID, 'switch.helper', 'script.helper'])
        self.call.assert_not_called(); self.record.assert_not_called()

    def test_null_adapter_targets_and_null_catalogue_devices(self):
        calls = [('vacuum', 'clean_area', {'entity_id': None})]
        with patch.object(cleaner_adapters.RoombaPlus, 'clean', return_value=calls), patch.object(control_rules, 'guard') as guard:
            self.assertEqual(self.post([['home', 'hall']]).status_code, 200)
            self.assertEqual(guard.call_args.args[1], [EID])
        for devices in (None, []):
            self.assertEqual(twin_ha.cleaner_sources(self.model, {'available': True, 'devices': devices}, {})['robot'],
                             {'vacuum': EID, 'battery': None, 'position': None})

    def test_sources_tolerate_missing_entity_lists_and_entries(self):
        states = {'sensor.battery': dict(attributes={'device_class': 'battery'})}
        for entities in (None, [None], [None, EID, 'sensor.battery']):
            with self.subTest(entities=entities):
                catalogue = dict(available=True, devices=[dict(entity_id=EID, entities=entities)])
                source = twin_ha.cleaner_sources(self.model, catalogue, states)['robot']
                self.assertEqual(source, dict(vacuum=EID, battery='sensor.battery' if entities and 'sensor.battery' in entities else None, position=None))

    def test_sources_registry_failure_and_unlinked_robot(self):
        from services import twin_objects
        with patch.object(ha_api, 'get_entity_registry', side_effect=RuntimeError('offline')):
            self.assertIsNone(twin_ha.cleaner_sources(self.model, {'available': True}, {})['robot']['position'])
        model = deepcopy(self.model)
        for p in model['buildings'][0]['items']:
            if p.get('object_kind') in twin_objects.CLEANER_KINDS:
                p['vacuum_entity'] = None
        with patch.object(cleaner_adapters, 'adapter_for', side_effect=AssertionError('must not sniff')):
            sources = twin_ha.cleaner_sources(model, {'available': True}, {})
            self.assertTrue(all(s['position'] is None for s in sources.values()))

    def test_sources_live_and_stream_without_assigned_area(self):
        catalogue = dict(available=True, areas=[], floors=[], devices=[dict(device_id='robot', entity_id=EID,
                         entities=[EID, 'sensor.battery'], area_id=None, name='Robot')])
        states = STATES + [dict(entity_id='sensor.battery', state='85', attributes={'device_class': 'battery'})]
        self.assertEqual(twin_ha.cleaner_sources(self.model, None)['robot'], dict(vacuum=EID, battery=None, position=None))
        with patch.object(main, '_house_ha_context', return_value=(self.model, catalogue)), patch.object(ha_api, 'get_states', return_value=states):
            response = self.client.get('/api/house/live', headers=self.headers)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()['cleaner_sources']['robot'], dict(vacuum=EID, battery='sensor.battery', position=None))
            self.assertTrue(any(d['entity_id'] == EID for d in response.json()['devices']))
        with patch.object(main, '_house_ha_context', return_value=(self.model, catalogue)), patch.object(ha_api, 'get_states', side_effect=AssertionError('must not fetch')):
            self.assertTrue({EID, 'sensor.battery'} <= main._house_stream_entities())

    def test_published_selection_auth_and_today_facts(self):
        for method, route in [('GET', 'rooms'), ('POST', 'clean')]:
            self.assertEqual(auth.resolve(method, '/api/house/twin/cleaners/{object_id}/' + route), auth.WALL)
        with patch.object(auth, 'enforcing', return_value=True):
            self.assertIn(TestClient(main.app).post(self.url + 'clean', json={'rooms': [['home', 'studio']]}).status_code, (401, 403))
        self.call.assert_not_called()
        with patch.object(twin_store, 'published_model', return_value={}):
            self.assertEqual(self.client.get(self.url + 'rooms', headers=self.headers).status_code, 400)
            self.assertEqual(self.client.get(self.url + 'rooms?draft=true', headers=self.headers).status_code, 200)
        now = main.datetime.fromisoformat('2026-12-14T15:00:00-05:00')
        class Clock:
            @staticmethod
            def now(zone=None): return now
        with patch.object(main, 'datetime', Clock), patch.object(ha_api, 'get_history', return_value=[]):
            body = self.client.get(self.url + 'rooms', headers=self.headers).json()
            self.assertEqual(body['done'], 2)
            self.assertEqual(body['rooms'][0]['at'], STATES[1]['state'])
        states = deepcopy(STATES); states[0]['state'] = 'cleaning'
        with patch.object(main, 'datetime', Clock), patch.object(ha_api, 'get_states', return_value=states):
            body = self.client.get(self.url + 'rooms', headers=self.headers).json()
            self.assertEqual(body['rooms'][0]['state'], 'now')
            self.assertEqual(body['done'], 1)
        # A missing current entity must not leave a historical open run "now".
        with patch.object(main, 'datetime', Clock), patch.object(ha_api, 'get_states', return_value=[]), \
             patch.object(ha_api, 'get_history', return_value=[('2026-12-14T14:00:00-05:00', 'cleaning')]), \
             patch.object(storage, 'get_app_state', return_value={EID: [{'at': '2026-12-14T14:00:00-05:00', 'areas': ['studio']}]}):
            body = self.client.get(self.url + 'rooms', headers=self.headers).json()
            self.assertFalse(any(r['state'] == 'now' for r in body['rooms']))


if __name__ == '__main__': unittest.main()
