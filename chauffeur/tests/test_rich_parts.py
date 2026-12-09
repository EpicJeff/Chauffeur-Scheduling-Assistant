"""Viewer-scoped rich parts use stored records, never model display fields."""
import unittest
import hashlib
import json
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
from harness import check  # noqa: F401
from services import access, built_cards, storage


class RichPartsTests(unittest.TestCase):
    def setUp(self):
        self.adult = {'id': 'adult', 'name': 'Adult', 'role': 'adult', 'driver_id': 'driver'}
        self.child = {'id': 'kid', 'role': 'child'}
        self.event = {'id': 'event', 'title': 'Swimming', 'start': '2026-12-10T17:00:00',
                      'end': '2026-12-10T18:00:00', 'location': '10 Pool Road'}
        self.schedule = {'events': [self.event], 'assignments': {'event': 'driver'}}
        for name, value in [('get_cached_schedule', self.schedule), ('get_all_members', [self.adult]),
                            ('get_all_passengers', []), ('get_all_drivers', [{'id': 'driver', 'name': 'Adult'}])]:
            p = patch.object(storage, name, return_value=value)
            p.start(); self.addCleanup(p.stop)

    def resolve(self, kind, viewer='default', **ids):
        from services import rich_parts  # registration is part of the production import
        card = built_cards.validate({'header': {'title': 'Answer'}, 'parts': [{'type': kind, **ids}]})
        return built_cards.resolve_rich(card, self.adult if viewer == 'default' else viewer)['parts'][0]['data']

    def test_registered_place_is_persistent_scoped_and_budgeted(self):
        from services import agent_tools_v2, argyle_places, phone_actions
        with tempfile.TemporaryDirectory() as temp, patch.object(storage, 'DB_PATH', str(Path(temp) / 'db.json')), \
                patch.object(agent_tools_v2, 'get_travel_time', return_value={'status': 'success', 'travel_mins': 17}) as travel, \
                patch.object(storage, 'set_app_state', side_effect=AssertionError('household write')):
            place_id = argyle_places.register('12 Oak St.', self.adult['id'])
            self.assertEqual(place_id, hashlib.sha256(b'adult|12 oak st').hexdigest()[:16])
            self.assertEqual(argyle_places.register('12 OAK ST', self.adult['id']), place_id)
            data = self.resolve('place', place_id=place_id)
            self.assertEqual(data['title'], '12 OAK ST')
            self.assertEqual(data['place_name'], data['address'])
            self.assertEqual(data['map_url'], 'api/argyle/route_map?place_id=' + place_id)
            self.assertEqual(data['drive_mins'], 17)
            self.assertIsNone(data['leave_by']); self.assertIsNone(data['leave_label'])
            self.assertEqual(data['directions'], phone_actions.build('route', data['address'], self.adult))
            travel.assert_called_once_with(destination='12 OAK ST')
            travel.reset_mock()
            for viewer in ({'id': 'other', 'role': 'adult'}, None, access.HOUSE):
                self.assertIsNone(self.resolve('place', viewer, place_id=place_id))
            for bad_id in ('0000000000000000', 'malformed'):
                self.assertIsNone(self.resolve('place', place_id=bad_id))
            travel.assert_not_called()
            for result in ({'status': 'error'}, {'status': 'success', 'travel_mins': None}):
                travel.return_value = result
                self.assertIsNone(self.resolve('place', place_id=place_id)['drive_mins'])
            travel.side_effect = RuntimeError('unavailable')
            self.assertIsNone(self.resolve('place', place_id=place_id)['drive_mins'])

    def test_place_cache_prunes_old_files_and_tolerates_bad_files(self):
        from services import argyle_places
        with tempfile.TemporaryDirectory() as temp, patch.object(storage, 'DB_PATH', str(Path(temp) / 'db.json')):
            place_id = argyle_places.register('Place', 'adult')
            path = Path(temp) / 'cache' / 'argyle_places' / (place_id + '.json')
            self.assertEqual(json.loads(path.read_text())['member_id'], 'adult')
            self.assertEqual(argyle_places.lookup(place_id, self.adult), 'Place')
            for bad_id in ('../db', 'A' * 16, '', None):
                self.assertIsNone(argyle_places.lookup(bad_id, self.adult))
            old = time.time() - 31 * 86400
            os.utime(path, (old, old))
            argyle_places.register('Other place', 'adult')
            self.assertFalse(path.exists())
            path.write_text('not json')
            self.assertIsNone(argyle_places.lookup(place_id, self.adult))

    def test_registered_directions_use_stored_address_without_event_matching(self):
        from services import agent_tools_v2, argyle_places, phone_actions
        address = '12 Oak St'
        with tempfile.TemporaryDirectory() as temp, patch.object(storage, 'DB_PATH', str(Path(temp) / 'db.json')), \
                patch.object(agent_tools_v2, 'get_travel_time', return_value={'status': 'error'}):
            place_id = argyle_places.register(address, self.adult['id'])
            self.event['location'] = '12 Oak St, Private Studio, Springfield'
            with patch.object(storage, 'get_cached_schedule', side_effect=AssertionError('schedule read')):
                data = self.resolve('place', place_id=place_id)
            self.assertIsNotNone(data)
            self.assertEqual(data['directions'], {
                'kind': 'route', 'label': 'Directions to ' + address,
                'url': phone_actions.route_url(address, phone_actions.nav_app(self.adult))})

    def test_place_address_length_cap(self):
        from services import argyle_places
        with tempfile.TemporaryDirectory() as temp, patch.object(storage, 'DB_PATH', str(Path(temp) / 'db.json')):
            address = 'A' * 500
            place_id = argyle_places.register(address, self.adult['id'])
            self.assertEqual(argyle_places.lookup(place_id, self.adult), address)
            with self.assertRaises(ValueError):
                argyle_places.register(address + 'B', self.adult['id'])

    def test_place_lookup_expires_by_created_even_with_fresh_file(self):
        from services import argyle_places
        with tempfile.TemporaryDirectory() as temp, patch.object(storage, 'DB_PATH', str(Path(temp) / 'db.json')):
            created = time.time()
            with patch.object(argyle_places.time, 'time', return_value=created):
                place_id = argyle_places.register('12 Oak St', self.adult['id'])
            with patch.object(argyle_places.time, 'time', return_value=created + 30 * 86400 - 1):
                self.assertEqual(argyle_places.lookup(place_id, self.adult), '12 Oak St')
            with patch.object(argyle_places.time, 'time', return_value=created + 30 * 86400 + 1):
                self.assertIsNone(argyle_places.lookup(place_id, self.adult))
                self.assertIsNone(self.resolve('place', place_id=place_id))

    def test_place_registration_prunes_only_old_orphaned_temporary_files(self):
        from services import argyle_places
        with tempfile.TemporaryDirectory() as temp, patch.object(storage, 'DB_PATH', str(Path(temp) / 'db.json')):
            place_id = argyle_places.register('12 Oak St', self.adult['id'])
            directory = Path(temp) / 'cache' / 'argyle_places'
            old, fresh = directory / 'orphan.tmp', directory / 'active.tmp'
            old.write_text('unfinished', encoding='utf-8')
            fresh.write_text('in progress', encoding='utf-8')
            now = time.time()
            os.utime(old, (now - 3601, now - 3601))
            os.utime(fresh, (now - 3599, now - 3599))
            with patch.object(argyle_places.time, 'time', return_value=now):
                argyle_places.register('Other place', self.adult['id'])
            self.assertFalse(old.exists())
            self.assertTrue(fresh.exists())
            self.assertEqual(argyle_places.lookup(place_id, self.adult), '12 Oak St')

    def test_house_and_unresolved_viewers_cannot_resolve_any_part(self):
        from services import boards
        with patch.object(boards, 'get', return_value={'id': 'board'}):
            for viewer in (access.HOUSE, None):
                for kind, ids in [('event', {'id': 'event'}), ('place', {'event_id': 'event'}),
                                  ('dish', {'id': 'dish'}), ('person', {'id': 'adult'}), ('board', {'id': 'board'})]:
                    with self.subTest(viewer=viewer, kind=kind):
                        self.assertIsNone(self.resolve(kind, viewer, **ids))

    def test_children_only_viewer_hides_adult_riders_and_assignments(self):
        from services import drive_sheet, scope
        viewer = {'id': 'reader', 'role': 'adult', 'scope': {'preset': 'keeping_up'}}
        members = [self.adult, self.child, viewer]
        with patch.object(storage, 'get_all_members', return_value=members), \
                patch.object(scope, 'calendar_event_subjects', return_value={'adult', 'kid'}), \
                patch.object(drive_sheet, 'ride_members_for_event', return_value=[self.adult, {**self.child, 'name': 'Test kid'}]), \
                patch.object(storage, 'get_member', side_effect=lambda i: next((m for m in members if m['id'] == i), None)):
            self.assertEqual(scope.reach(viewer, 'schedule.assignment'), scope.NONE)
            event = self.resolve('event', viewer, id='event')
            self.assertEqual(event['who'], [{'member_id': 'kid', 'name': 'Test kid'}])
            self.assertIsNone(event['driver'])
            self.assertIsNone(self.resolve('person', viewer, id='adult'))
            self.assertIsNotNone(self.resolve('person', viewer, id='kid'))
            with patch.object(scope, 'calendar_event_subjects', return_value={'adult'}):
                self.assertIsNone(self.resolve('event', viewer, id='event'))

    def test_meal_refused_viewers_have_no_hidden_totals(self):
        from services import meals, rich_parts
        refused = {'id': 'refused', 'role': 'adult', 'scope': {'overrides': {'meals.plan': 'none'}}}
        with patch.object(meals, 'showing_plate') as plate, patch.object(meals, 'plate_totals') as totals:
            for viewer in (None, access.HOUSE, self.child, refused):
                data = rich_parts.meal_data('2026-12-10', viewer)
                self.assertEqual(data, {'date': '2026-12-10', 'planned': False, 'dishes': [], 'hands_on_mins': None})
            plate.assert_not_called()
            totals.assert_not_called()

    def test_schedule_driven_people_are_visible_in_event_and_person_parts(self):
        from services import drive_sheet, presence, scope
        viewer = {'id': 'helper', 'role': 'helper', 'driver_id': 'driver'}
        rider = {**self.child, 'name': 'Test rider'}
        hidden = {'id': 'other', 'role': 'child', 'name': 'Other rider'}
        members = [viewer, rider, hidden]
        with patch.object(storage, 'get_cached_schedule', return_value={}), \
                patch.object(access, 'cached_schedule', return_value=self.schedule), \
                patch.object(storage, 'get_all_members', return_value=members), \
                patch.object(storage, 'get_member', side_effect=lambda id: next((m for m in members if m['id'] == id), None)), \
                patch.object(presence, 'members_at_event', return_value=[viewer, rider]), \
                patch.object(drive_sheet, 'ride_members_for_event', return_value=[rider, hidden]):
            self.assertEqual(scope.sees_people(viewer, members), {'helper'})
            self.assertEqual(scope.sees_people(viewer, members, self.schedule), {'helper', 'kid'})
            data = self.resolve('event', viewer, id='event')
            self.assertEqual(data['who'], [{'member_id': 'kid', 'name': 'Test rider'}])
            self.assertEqual(self.resolve('person', viewer, id='kid')['name'], 'Test rider')
            self.assertIsNone(self.resolve('person', viewer, id='other'))

    def test_keep_card_rejects_non_string_part_types_without_server_error(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        import main
        app = FastAPI()
        app.post('/api/me/kept_cards')(main.keep_card)
        client = TestClient(app, raise_server_exceptions=False)
        with patch.object(main, '_built_card_actor', return_value=self.adult), \
                patch.object(storage, 'add_kept_card') as add:
            for kind in ([], {}, ['event'], {'event': True}, None, 1):
                with self.subTest(kind=kind):
                    response = client.post('/api/me/kept_cards', json={'card': {
                        'kind': 'built_card', 'header': {'title': 'Invalid'},
                        'parts': [{'type': kind}]}})
                    self.assertEqual(response.status_code, 400, response.text)
            add.assert_not_called()

    def test_meal_totals_only_include_visible_dishes(self):
        from services import meals, rich_parts
        visible, hidden = {'id': 'visible', 'name': 'Soup'}, {'id': 'hidden', 'name': 'Hidden'}
        with patch.object(meals, 'showing_plate', return_value={'dishes': [visible, hidden]}), \
                patch.object(meals, 'plate_display_order', side_effect=lambda rows: rows), \
                patch.object(storage, 'get_dish_categories', return_value=[]), \
                patch.object(rich_parts, 'dish', side_effect=lambda part, viewer: {'name': 'Soup'} if part['id'] == 'visible' else None), \
                patch.object(meals, 'plate_totals', return_value={'finish_mins': 10}) as totals:
            self.assertEqual(rich_parts.meal_data('2026-12-10', self.adult)['hands_on_mins'], 10)
            totals.assert_called_once_with([visible], '2026-12-10')

    def test_event_and_place_visible_hidden_missing_and_child(self):
        from services import leave_by
        with patch.object(leave_by, 'stamp_departure', side_effect=lambda row, *a: {
                **row, 'leave_at': '2026-12-10T16:40:00', 'leave_label': '4:40 pm', 'travel_mins': 20}):
            event = self.resolve('event', id='event')
            self.assertEqual(event['title'], 'Swimming')
            self.assertEqual(event['driver'], {'member_id': 'adult', 'name': 'Adult'})
            place = self.resolve('place', event_id='event')
            self.assertEqual(place['leave_label'], '4:40 pm')
            self.assertEqual(place['leave_by'], '2026-12-10T16:40:00')
            self.assertEqual(place['drive_mins'], 20)
            self.assertEqual(place['map_url'], 'api/argyle/route_map?event_id=event')
            self.assertIn('google.com/maps', place['directions']['url'])
        for kind, key in [('event', 'id'), ('place', 'event_id')]:
            self.assertIsNone(self.resolve(kind, **{key: 'missing'}))
            with patch.object(access, 'cached_schedule', return_value={'events': []}):
                self.assertIsNone(self.resolve(kind, **{key: 'event'}))
            # Children may read their visible schedule, but not adult-only parts.
            self.assertIsNotNone(self.resolve(kind, self.child, **{key: 'event'}))

    def test_other_parts_visible_hidden_missing_and_child(self):
        from services import boards
        dish = {'id': 'dish', 'name': 'Soup', 'image_url': 'https://example.test/soup.jpg',
                'prep_ahead_mins': 5, 'finish_mins': 10, 'always_with': ['side'], 'link': 'https://example.test/recipe'}
        with patch.object(storage, 'get_dish', side_effect=lambda i: {
                'dish': dish, 'side': {'id': 'side', 'name': 'Bread'}}.get(i)):
            self.assertEqual(self.resolve('dish', id='dish')['hands_on_mins'], 15)
            self.assertEqual(self.resolve('dish', id='dish')['sides'], ['Bread'])
            self.assertEqual(self.resolve('dish', id='dish')['recipe_url'], 'https://example.test/recipe')
            self.assertIsNone(self.resolve('dish', id='missing'))
            self.assertIsNone(self.resolve('dish', self.child, id='dish'))
            with patch('services.scope.reach', return_value='none'):
                self.assertIsNone(self.resolve('dish', id='dish'))
        with patch.object(storage, 'get_member', side_effect=lambda i: self.adult if i == 'adult' else None):
            self.assertEqual(self.resolve('person', id='adult')['name'], 'Adult')
            self.assertIsNone(self.resolve('person', id='missing'))
            self.assertIsNotNone(self.resolve('person', self.child, id='adult'))
            with patch('services.scope.sees_people', return_value={'kid'}):
                self.assertIsNone(self.resolve('person', id='adult'))
        board = {'id': 'board', 'title': 'Ideas', 'project_id': 'project', 'options': [
            {'title': 'Pick', 'items': [{'title': 'Item', 'image': 'lookup'}]}]}
        with patch.object(boards, 'get', side_effect=lambda i: board if i == 'board' else None), \
                patch.object(boards, 'can_see', return_value=True):
            data = self.resolve('board', id='board')
            self.assertEqual(data['count'], 1)
            self.assertEqual(data['picks'][0]['title'], 'Pick')
            self.assertIsNone(self.resolve('board', id='missing'))
            self.assertIsNotNone(self.resolve('board', self.child, id='board'))
            with patch.object(boards, 'can_see', return_value=False):
                self.assertIsNone(self.resolve('board', id='board'))

    def test_compose_fills_rich_data(self):
        from services import agent_tools_v2 as tools
        result = tools.handle_compose_card({'line': 'Here it is.', 'card': {
            'header': {'title': 'Event'}, 'parts': [{'type': 'event', 'id': 'event'}]}}, actor=self.adult)
        self.assertEqual(result['card']['parts'][0]['data']['title'], 'Swimming')

    def test_leg_addresses_and_departure_use_schedule_legs(self):
        from services import maps, leave_by, rich_parts
        self.schedule['initial_edges'] = {'driver': {'event': {
            'travel_mins': 20, 'driver_home_location': 'Driver home',
            'pickup_waypoint': {'pickup_location': 'Pickup', 'from_driver_home_mins': 5, 'from_global_home_mins': 15}}}}
        with patch.object(maps, 'get_home_location', return_value='Home'), patch.object(leave_by, 'margin_mins', return_value=0):
            context = rich_parts.route_context('event', 'init_event_2', self.adult)
            self.assertEqual(context[2:], ('Pickup', '10 Pool Road'))
            data = self.resolve('place', event_id='event', leg_id='init_event_2')
            self.assertEqual(data['leave_by'], '2026-12-10T16:45:00')
            self.assertEqual(data['drive_mins'], 15)
            self.assertIn('&leg_id=init_event_2', data['map_url'])
            self.assertIn('10%20Pool%20Road', data['directions']['url'])
            self.assertIsNone(self.resolve('place', event_id='event', leg_id='unrelated'))
            self.assertIsNone(self.resolve('event', id='event', leg_id='unrelated'))

    def test_no_departure_is_not_guessed(self):
        from services import leave_by
        with patch.object(leave_by, 'stamp_departure', side_effect=lambda row, *args: row):
            data = self.resolve('place', event_id='event')
        self.assertIsNone(data['leave_by']); self.assertIsNone(data['leave_label']); self.assertIsNone(data['drive_mins'])

    def test_dropoff_final_id_resolves_second_leg(self):
        from services import maps, rich_parts
        self.schedule['final_edges'] = {'driver': {'event': {
            'driver_home_location': 'Driver home',
            'dropoff_waypoint': {'dropoff_location': 'Dropoff',
                                 'to_global_home_mins': 5, 'to_driver_home_mins': 15}}}}
        with patch.object(maps, 'get_home_location', return_value='Home'):
            first = rich_parts.route_context('event', 'final_event_1', self.adult)
            self.assertEqual(first[2:], ('10 Pool Road', 'Dropoff'))
            second = rich_parts.route_context('event', 'final_event', self.adult)
            self.assertIsNotNone(second)
            self.assertEqual(second[2:], ('Dropoff', 'Driver home'))
            data = self.resolve('place', event_id='event', leg_id='final_event')
            self.assertEqual(data['leave_by'], '2026-12-10T18:05:00')
            self.assertEqual(data['drive_mins'], 15)
            self.assertIn('Driver%20home', data['directions']['url'])

    def test_home_waypoint_without_from_home_matches_leave_by_legs(self):
        from services import maps, leave_by, rich_parts
        self.schedule['events'].append({'id': 'next', 'title': 'Next', 'location': 'Next place',
                                       'start': '2026-12-10T19:00:00'})
        for missing in (True, False):
            home = {'driver_home_location': 'Driver home', 'to_home_mins': 10}
            if not missing:
                home['from_home_mins'] = None
            edge = {'to_event': 'next', 'home_waypoint': home,
                    'pickup_waypoint': {'pickup_location': 'Pickup', 'from_pickup_mins': 15}}
            self.schedule['route_edges'] = {'driver': {'event': edge}}
            with patch.object(maps, 'get_home_location', return_value='Home'), patch.object(leave_by, 'margin_mins', return_value=0):
                context = rich_parts.route_context('next', 'route_event_2', self.adult)
                self.assertEqual(context[2:], ('Driver home', 'Next place'))
                self.assertEqual(context[0]['travel_mins'], 15)
                self.assertEqual(context[0]['leave_at'], '2026-12-10T18:45:00')
                self.assertIsNone(rich_parts.route_context('next', 'route_event_3', self.adult))

    def test_stored_reply_rechecks_the_current_reader(self):
        from services import rich_parts  # noqa: F401
        card = built_cards.resolve_rich(built_cards.message_card({'header': {'title': 'Event'},
            'parts': [{'type': 'event', 'id': 'event'}]}), self.adult)
        message = {'card': card}
        with patch.object(access, 'cached_schedule', return_value={'events': []}):
            shown = built_cards.message_for_viewer(message, self.adult)
        self.assertIsNone(shown['card']['parts'][0]['data'])
        self.assertEqual(message['card']['parts'][0]['data']['title'], 'Swimming')

    def test_adult_a_reply_is_resolved_for_distinct_adult_b(self):
        from services import rich_parts  # noqa: F401
        other = {'id': 'adult-b', 'role': 'adult'}
        card = built_cards.resolve_rich(built_cards.message_card({'header': {'title': 'Event'},
            'parts': [{'type': 'event', 'id': 'event'}]}), self.adult)
        message = {'card': card}
        def schedule_for(viewer=None, *, blob=None):
            return blob if blob is not None else self.schedule if viewer['id'] == 'adult' else {'events': []}
        with patch.object(access, 'cached_schedule', side_effect=schedule_for) as schedules:
            self.assertIsNone(built_cards.message_for_viewer(message, other)['card']['parts'][0]['data'])
            self.assertEqual(built_cards.message_for_viewer(message, self.adult)['card']['parts'][0]['data']['title'], 'Swimming')
            self.assertIn(unittest.mock.call(other), schedules.call_args_list)
        self.assertEqual(message['card']['parts'][0]['data']['title'], 'Swimming')


if __name__ == '__main__':
    unittest.main()
