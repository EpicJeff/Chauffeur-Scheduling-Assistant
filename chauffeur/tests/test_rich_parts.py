"""Viewer-scoped rich parts use stored records, never model display fields."""
import unittest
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

    def resolve(self, kind, viewer=None, **ids):
        from services import rich_parts  # registration is part of the production import
        card = built_cards.validate({'header': {'title': 'Answer'}, 'parts': [{'type': kind, **ids}]})
        return built_cards.resolve_rich(card, viewer or self.adult)['parts'][0]['data']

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

    def test_stored_reply_rechecks_the_current_reader(self):
        from services import rich_parts  # noqa: F401
        card = built_cards.resolve_rich(built_cards.message_card({'header': {'title': 'Event'},
            'parts': [{'type': 'event', 'id': 'event'}]}), self.adult)
        message = {'card': card}
        with patch.object(access, 'cached_schedule', return_value={'events': []}):
            shown = built_cards.message_for_viewer(message, self.adult)
        self.assertIsNone(shown['card']['parts'][0]['data'])
        self.assertEqual(message['card']['parts'][0]['data']['title'], 'Swimming')


if __name__ == '__main__':
    unittest.main()
