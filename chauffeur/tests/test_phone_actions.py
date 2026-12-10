"""Phone handoffs use server-resolved destinations and the signed-in preference."""
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, quote, urlsplit
from zoneinfo import ZoneInfo
import json

from harness import check  # noqa: F401 (isolates storage under TEMP)
from pwa_pure import pure_source, run_node
from fastapi.testclient import TestClient
from services import access, agent_router, agent_tools_v2, auth, ha_api, maps, phone_actions, scope, storage, tz
import main

PARENT = {'id': 'phone-self', 'name': 'Demo Parent', 'role': 'parent', 'status': 'active', 'driver_id': 'phone-driver'}


class PhoneActionsTests(unittest.TestCase):
    def setUp(self):
        storage.members_table.truncate()
        storage.drivers_table.truncate()
        storage.assist_contacts_table.truncate()
        storage.add_member(dict(PARENT))
        storage.add_driver({'id': 'phone-driver', 'name': 'Demo Driver', 'phone_number': '+1 (555) 010-1234',
                            'preferred_maps_provider': 'apple'})
        storage.add_member({'id': 'phone-friend', 'name': 'Demo Friend', 'phone': '555-010-2222'})
        storage.add_assist_contact({'id': 'phone-coach', 'name': 'Demo Coach', 'phone': '555-010-3333'})
        for mod, name, value in (
            (storage, 'get_settings', {'auth_enforce': True, 'calendar_ids': []}),
            (storage, 'get_cached_schedule', {'events': [{'id': 'event-demo', 'location': 'Gym / West & Main'}]}),
            (ha_api, 'get_states', []), (ha_api, 'get_entity_registry', []),
            (ha_api, 'get_device_registry', []), (ha_api, 'get_area_map', []), (ha_api, 'get_exposed', {}),
            (maps, 'get_home_location', None),
            (tz, 'zone_name', None),
        ):
            p = patch.object(mod, name, return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def test_navigation_push_encodes_long_leg_id(self):
        event_id = ('0123456789abcdef' * 4
                    + '@group.calendar.google.com::abcdefghij0123456789klmnop_20261209T220000Z')
        leg_id = f'route_{event_id}_{event_id}_1'
        with patch('pywebpush.webpush') as push:
            main.send_push('phone-driver', [{'driver_id': 'phone-driver', 'subscription': {}}],
                           'Demo & practice', 'Directions', leg_id, location='Demo / Pool')
        url = json.loads(push.call_args.kwargs['data'])['data']['navigate_url']
        self.assertIn('navigate_leg=route_', url)
        self.assertIn('%40group.calendar.google.com%3A%3A', url)
        self.assertEqual(parse_qs(urlsplit(url).query), {
            'navigate_dest': ['Demo / Pool'], 'navigate_title': ['Demo & practice'], 'navigate_leg': [leg_id]})

    def test_nav_app_precedence(self):
        self.assertEqual(phone_actions.nav_app(None), 'google')
        self.assertEqual(phone_actions.nav_app(PARENT), 'apple')
        self.assertEqual(phone_actions.nav_app(dict(PARENT, nav_app='waze')), 'waze')
        self.assertEqual(phone_actions.nav_app(dict(PARENT, nav_app='invalid')), 'apple')
        self.assertEqual(phone_actions.nav_app({'driver_id': 'missing'}), 'google')

    def test_route_event_and_place_for_every_app(self):
        place = 'Gym / West & Main'
        suffix = quote(place, safe='')
        expected = {'google': 'https://www.google.com/maps/dir/?api=1&destination=' + suffix,
                    'apple': 'https://maps.apple.com/?daddr=' + suffix,
                    'waze': 'https://waze.com/ul?q=' + suffix + '&navigate=yes'}
        for app, url in expected.items():
            for target in ('event-demo', place):
                action = phone_actions.build('route', target, dict(PARENT, nav_app=app))
                self.assertEqual(action, {'kind': 'route', 'label': 'Directions to ' + place, 'url': url})
        with patch.object(storage, 'get_cached_schedule', return_value={'events': [{'id': 'event-demo', 'location': ''}]}):
            self.assertNotIn('url', phone_actions.build('route', 'event-demo', PARENT))
        with patch('services.scope.redact_schedule_blob', return_value={'events': []}):
            self.assertNotIn('url', phone_actions.build('route', 'event-demo', PARENT))

    def test_route_title_matches_use_location(self):
        events = [
            {'id': 'past', 'title': 'Paper Comet Workshop', 'location': '', 'start': '2000-01-01T12:00:00Z'},
            {'id': 'later', 'title': 'Paper Comet Workshop', 'location': 'Demo Studio', 'start': '2100-01-02T12:00:00Z'},
            {'id': 'next', 'title': 'Paper Comet Workshop', 'location': 'Demo Studio', 'start': '2100-01-01T12:00:00Z'},
        ]
        with patch.object(storage, 'get_cached_schedule', return_value={'events': events}):
            for target in ('paper comet', 'PAPER COMET WORKSHOP', 'the Paper Comet Workshop tomorrow'):
                with self.subTest(target=target):
                    action = phone_actions.build('route', target, PARENT)
                    self.assertEqual(action['label'], 'Directions to Demo Studio')
                    self.assertEqual(action['url'], 'https://maps.apple.com/?daddr=Demo%20Studio')

    def test_route_member_reference_requires_lookup(self):
        storage.add_member({'id': 'route-member', 'name': 'Robin Example'})
        for target in ("Robin's team practice", 'ROBIN team practice', 'Robin\u2019s practice'):
            with self.subTest(target=target):
                action = phone_actions.build('route', target, PARENT)
                self.assertEqual(action, {'status': 'error', 'message':
                    'Look the event up with get_calendar_events and pass its id as the target.'})
        # First names are whole words, not fragments of place names.
        self.assertIn('url', phone_actions.build('route', 'Robinwood Lane', PARENT))

    def test_route_loose_event_titles_use_event_address(self):
        events = [{'id': 'academy', 'title': 'After School Academy', 'location': '12 Oak St, Demo Town'}]
        with patch.object(storage, 'get_cached_schedule', return_value={'events': events}):
            for target in ('after-school academy', 'afterschool academy', 'the after school academy event',
                           'after school academy today', 'Afterschool Academy on my calendar'):
                with self.subTest(target=target):
                    action = phone_actions.build('route', target, PARENT)
                    self.assertEqual(action['label'], 'Directions to 12 Oak St, Demo Town')
                    self.assertEqual(action['url'], phone_actions.route_url('12 Oak St, Demo Town', 'apple'))

    def test_title_tokens_accept_adjacent_joined_words_both_ways(self):
        for title, target in (('After School Academy', 'my afterschool event'),
                              ('Afterschool Academy', 'after school today'),
                              ('After School Academy', 'academy afterschool pickup'),
                              ('After School Academy', 'after afterschool academy pickup')):
            with self.subTest(title=title, target=target):
                self.assertTrue(phone_actions._title_matches({'title': title}, target))
        for target in ('the', 'today', '', 'schoolyard'):
            self.assertFalse(phone_actions._title_matches({'title': 'After School Academy'}, target))
        self.assertFalse(phone_actions._title_matches({'title': 'Gym'}, 'gym'))

    def test_loose_ambiguous_event_title_requires_lookup(self):
        events = [{'id': 'one', 'title': 'Team Practice', 'location': 'Demo Gym'},
                  {'id': 'two', 'title': 'Team Practice', 'location': 'Demo Field'}]
        self.assertIsNone(phone_actions.match_event('the team practice', events))
        with patch.object(storage, 'get_cached_schedule', return_value={'events': events}):
            self.assertEqual(phone_actions.build('route', 'the team practice', PARENT), {
                'status': 'error', 'message':
                'Look the event up with get_calendar_events and pass its id as the target.'})

    def test_title_occurrences_prefer_today_until_ended(self):
        now = datetime(2026, 12, 10, 12).astimezone()
        def occurrence(identifier, start, end):
            return {'id': identifier, 'title': 'Team Practice', 'location': 'Demo Gym',
                    'start': start.astimezone(timezone.utc).isoformat(),
                    'end': end.astimezone(timezone.utc).isoformat()}
        tomorrow = occurrence('tomorrow', now + timedelta(days=1), now + timedelta(days=1, hours=1))
        today = occurrence('today', now + timedelta(hours=1), now + timedelta(hours=2))
        ongoing = occurrence('ongoing', now - timedelta(hours=1), now + timedelta(minutes=30))
        ended = occurrence('ended', now - timedelta(hours=2), now - timedelta(hours=1))
        with patch.object(phone_actions, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = now
            self.assertEqual(phone_actions.match_event('team practice', [tomorrow, today])['id'], 'today')
            self.assertEqual(phone_actions.match_event('team practice', [tomorrow, ongoing])['id'], 'ongoing')
            self.assertEqual(phone_actions.match_event('team practice', [ended, tomorrow])['id'], 'tomorrow')
            # The address branch keeps its existing upcoming-first order.
            self.assertEqual(phone_actions.match_event('Demo Gym', [ongoing, tomorrow])['id'], 'tomorrow')

    def test_bare_place_routes_near_home_when_known(self):
        # Keep the synthetic place's first word distinct from household first names.
        storage.update_member(PARENT['id'], {'name': 'Fixture Parent'})
        storage.update_member('phone-friend', {'name': 'Fixture Friend'})
        for home, destination in (
                ('1 Example Rd, Demo Town, ST 12345', 'Demo Hardware, Demo Town, ST'),
                ('1 Example Rd, Demo Town, ST 12345-6789, United States', 'Demo Hardware, Demo Town, ST'),
                ('Demo Town, 12345, USA', 'Demo Hardware, Demo Town'),
                (None, 'Demo Hardware'), ('', 'Demo Hardware'),
                ('Demo Town', 'Demo Hardware'), ('1 Example Rd, 12345, USA', 'Demo Hardware')):
            with self.subTest(home=home), patch.object(maps, 'get_home_location', return_value=home):
                action = phone_actions.build('route', 'Demo Hardware', PARENT)
                self.assertEqual(action['label'], 'Directions to ' + destination)
                self.assertEqual(action['url'], phone_actions.route_url(destination, 'apple'))
        with patch.object(maps, 'get_home_location', side_effect=RuntimeError('settings unavailable')):
            self.assertEqual(phone_actions.build('route', 'Demo Hardware', PARENT)['label'],
                             'Directions to Demo Hardware')

    def test_shared_word_place_has_a_comma_escape(self):
        events = [{'id': 'pickup', 'title': 'School Pickup', 'location': '12 Oak St, Demo Town'}]
        with patch.object(storage, 'get_cached_schedule', return_value={'events': events}), \
                patch.object(maps, 'get_home_location', return_value='1 Example Rd, Home Town, ST 12345'):
            self.assertEqual(phone_actions.build('route', 'Lincoln Elementary School', PARENT), {
                'status': 'error', 'message':
                'Look the event up with get_calendar_events and pass its id as the target. '
                'If it is not an event, pass the place with its town after a comma.'})
            place = 'Lincoln Elementary School, Demo Town'
            self.assertEqual(phone_actions.build('route', place, PARENT), {
                'kind': 'route', 'label': 'Directions to ' + place,
                'url': phone_actions.route_url(place, 'apple')})

    def test_title_today_uses_household_zone_instead_of_box_zone(self):
        # At this instant UTC is Dec 11; the household is still on Dec 10.
        now = datetime(2026, 12, 11, 1, tzinfo=timezone.utc)
        class BoxClock(datetime):
            @classmethod
            def now(cls, zone=None):
                return now.astimezone(zone or timezone.utc)

            def astimezone(self, zone=None):
                return super().astimezone(zone or timezone.utc)

        events = [
            {'id': 'box-today', 'title': 'Team Practice', 'location': 'Demo Gym',
             'start': '2026-12-11T18:00:00Z', 'end': '2026-12-11T19:00:00Z'},
            {'id': 'family-today', 'title': 'Team Practice', 'location': 'Demo Gym',
             'start': '2026-12-11T00:00:00Z', 'end': '2026-12-11T03:00:00Z'},
        ]
        with patch.object(tz, 'zone_name', return_value='America/Los_Angeles'), \
                patch.object(phone_actions, 'datetime', BoxClock):
            self.assertEqual(phone_actions.match_event('team practice', events)['id'], 'family-today')

    def test_title_all_day_today_west_of_utc(self):
        now = datetime(2026, 12, 10, 12, tzinfo=ZoneInfo('America/Los_Angeles'))
        events = [
            {'id': 'tomorrow', 'title': 'Team Practice', 'location': 'Demo Gym',
             'start': '2026-12-11T12:00:00-08:00', 'end': '2026-12-11T13:00:00-08:00'},
            {'id': 'all-day', 'title': 'Team Practice', 'location': 'Demo Gym',
             'start': '2026-12-10', 'end': '2026-12-11'},
        ]
        with patch.object(tz, 'zone_name', return_value='America/Los_Angeles'), \
                patch.object(phone_actions, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = now
            for end in ('2026-12-11', None):
                with self.subTest(end=end):
                    if end is None:
                        events[1].pop('end')
                    else:
                        events[1]['end'] = end
                    self.assertEqual(phone_actions.match_event('team practice', events)['id'], 'all-day')

    def test_title_naive_times_are_household_wall_times(self):
        now = datetime(2026, 12, 10, 12, tzinfo=ZoneInfo('America/Los_Angeles'))
        events = [
            {'id': 'tomorrow', 'title': 'Team Practice', 'location': 'Demo Gym',
             'start': '2026-12-11T12:00:00', 'end': '2026-12-11T13:00:00'},
            {'id': 'ongoing', 'title': 'Team Practice', 'location': 'Demo Gym',
             'start': '2026-12-10T11:00:00', 'end': '2026-12-10T13:00:00'},
        ]
        with patch.object(tz, 'zone_name', return_value='America/Los_Angeles'), \
                patch.object(phone_actions, 'datetime', wraps=datetime) as clock:
            clock.now.return_value = now
            self.assertEqual(phone_actions.match_event('team practice', events)['id'], 'ongoing')
            later_today = dict(events[1], id='later-today', start='2026-12-10T14:00:00',
                               end='2026-12-10T15:00:00')
            self.assertEqual(phone_actions.match_event('team practice', [events[1], later_today])['id'],
                             'later-today')

    def test_title_zone_lookup_failure_falls_back_to_box_zone(self):
        now = datetime(2026, 12, 10, 12).astimezone()
        events = [
            {'id': 'tomorrow', 'title': 'Team Practice', 'location': 'Demo Gym',
             'start': (now + timedelta(days=1)).isoformat(),
             'end': (now + timedelta(days=1, hours=1)).isoformat()},
            {'id': 'ongoing', 'title': 'Team Practice', 'location': 'Demo Gym',
             'start': (now - timedelta(hours=1)).isoformat(),
             'end': (now + timedelta(hours=1)).isoformat()},
        ]
        for options in ({'side_effect': RuntimeError('zone unavailable')},
                        {'return_value': 'Invalid/Zone'}, {'return_value': None}):
            with self.subTest(options=options), patch.object(tz, 'zone_name', **options), \
                    patch.object(phone_actions, 'datetime', wraps=datetime) as clock:
                clock.now.return_value = now
                self.assertEqual(phone_actions.match_event('team practice', events)['id'], 'ongoing')

    def test_partial_event_reference_requires_lookup_only_for_visible_events(self):
        events = [{'id': 'academy', 'title': 'After School Academy', 'location': '12 Oak St, Demo Town'}]
        with patch.object(storage, 'get_cached_schedule', return_value={'events': events}):
            self.assertIsNone(phone_actions.match_event('academy pickup', events))
            self.assertEqual(phone_actions.build('route', 'academy pickup', PARENT), {
                'status': 'error', 'message':
                'Look the event up with get_calendar_events and pass its id as the target. '
                'If it is not an event, pass the place with its town after a comma.'})
            with patch.object(scope, 'redact_schedule_blob', return_value={'events': []}):
                self.assertEqual(phone_actions.build('route', 'academy pickup', PARENT)['label'],
                                 'Directions to academy pickup')

    def test_addresses_are_not_extended_with_home_town(self):
        with patch.object(maps, 'get_home_location', return_value='1 Example Rd, Demo Town, ST 12345'):
            for target in ('123 Example Road', '12 Oak St, Demo Town'):
                self.assertEqual(phone_actions.build('route', target, PARENT), {
                    'kind': 'route', 'label': 'Directions to ' + target,
                    'url': phone_actions.route_url(target, 'apple')})

    def test_route_ambiguous_titles_require_event_id(self):
        events = [
            {'id': 'one', 'title': 'Team Practice', 'location': 'Demo Gym', 'start': '2000-01-01T12:00:00Z'},
            {'id': 'two', 'title': 'Team Practice', 'location': 'Demo Field', 'start': '2100-01-01T12:00:00Z'},
        ]
        with patch.object(storage, 'get_cached_schedule', return_value={'events': events}):
            action = phone_actions.build('route', 'team practice', PARENT)
            self.assertEqual(action, {'status': 'error', 'message':
                'Look the event up with get_calendar_events and pass its id as the target.'})
            self.assertEqual(phone_actions.build('route', 'two', PARENT)['label'], 'Directions to Demo Field')

    def test_route_title_matches_only_use_scoped_events(self):
        events = [{'id': 'private', 'title': 'Workshop', 'location': 'Hidden Studio'}]
        with patch.object(storage, 'get_cached_schedule', return_value={'events': events}), \
                patch('services.scope.redact_schedule_blob', return_value={'events': []}):
            self.assertEqual(phone_actions.build('route', 'Workshop', PARENT)['label'], 'Directions to Workshop')

    def test_route_plain_address_is_preserved(self):
        self.assertEqual(phone_actions.build('route', '123 Example Road', PARENT), {
            'kind': 'route', 'label': 'Directions to 123 Example Road',
            'url': 'https://maps.apple.com/?daddr=123%20Example%20Road'})

    def test_match_event_titles_addresses_and_occurrence_order(self):
        events = [
            {'id': 'later', 'title': 'Oak Workshop', 'location': '12 Oak St., Springfield, IL 62701',
             'start': '2100-01-02T12:00:00Z'},
            {'id': 'next', 'title': 'Oak Workshop', 'location': '12 Oak St., Springfield, IL 62701',
             'start': '2100-01-01T12:00:00Z'}]
        for target in ('next', 'oak workshop', '12 Oak St., Springfield, IL 62701',
                       '12 OAK ST', ' 12   oak st. ', '12 Oak St, Springfield'):
            with self.subTest(target=target):
                self.assertEqual(phone_actions.match_event(target, events)['id'], 'next')
        short = [{'id': 'short', 'title': 'Workshop', 'location': '12 Oak St.'}]
        self.assertEqual(phone_actions.match_event('12 Oak St, Springfield, IL 62701', short), short[0])
        self.assertIsNone(phone_actions.match_event('12 Oak', short))
        named = [{'id': 'named', 'location': 'Oak Studio, Springfield'}]
        self.assertEqual(phone_actions.match_event('oak studio', named), named[0])
        with patch.object(storage, 'get_cached_schedule', return_value={'events': events}):
            self.assertEqual(phone_actions.build('route', '12 Oak St', PARENT)['label'],
                             'Directions to 12 Oak St., Springfield, IL 62701')

    def test_match_event_ambiguous_locations_and_hidden_events(self):
        events = [{'id': 'one', 'location': '12 Oak St, North'},
                  {'id': 'two', 'location': '12 Oak St, South'}]
        self.assertIsNone(phone_actions.match_event('12 Oak St', events))
        self.assertIsNone(phone_actions.match_event('12 Oak St', []))
        with patch.object(storage, 'get_cached_schedule', return_value={'events': events}), \
                patch.object(scope, 'redact_schedule_blob', return_value={'events': []}):
            self.assertEqual(phone_actions.build('route', '12 Oak St', PARENT)['label'], 'Directions to 12 Oak St')
        visible = [{'id': 'visible', 'title': 'private-id', 'location': 'private-id'}]
        with patch.object(storage, 'get_cached_schedule', return_value={'events': [
                {'id': 'private-id', 'location': 'Hidden'}, *visible]}), \
                patch.object(scope, 'redact_schedule_blob', return_value={'events': visible}):
            self.assertEqual(phone_actions.build('route', 'private-id', PARENT), {
                'status': 'error', 'message': 'That event is not available for directions.'})

    def test_location_prefixes_keep_specific_destinations_and_token_boundaries(self):
        for target, location in (
                ('Starbucks, 100 Main St, Springfield', 'Starbucks'),
                ('Springfield, IL', 'Springfield'),
                ('Springfield', '12 Oak St, Springfield, IL'),
                ('USA', '12 Oak St, Springfield, IL, USA'),
                ('12-14 Oak St', '1214 Oak St'),
                ('home', 'Home, 1 Elm St')):
            with self.subTest(target=target, location=location):
                events = [{'id': 'place-event', 'location': location}]
                self.assertIsNone(phone_actions.match_event(target, events))
                with patch.object(storage, 'get_cached_schedule', return_value={'events': events}):
                    self.assertEqual(phone_actions.build('route', target, PARENT), {
                        'kind': 'route', 'label': 'Directions to ' + target,
                        'url': phone_actions.route_url(target, 'apple')})
        for target, location in (('Suite 200', 'Suite 200, 500 Main St'), ('home', 'Home')):
            event = {'id': 'exact-or-prefix', 'location': location}
            self.assertEqual(phone_actions.match_event(target, [event]), event)

    def test_place_normalisation_separates_punctuation_but_drops_apostrophes(self):
        self.assertEqual(phone_actions.normalise_place("St. John's/West-East"), 'st johns west east')
        self.assertEqual(phone_actions.normalise_place('St. John\u2019s'), 'st johns')

    def test_phone_resolution_and_text_encoding(self):
        for target, digits in [('Demo Driver', '15550101234'), ('Demo Parent', '15550101234'),
                               ('Demo Friend', '5550102222'), ('Demo Coach', '5550103333'),
                               ('phone-coach', '5550103333'), ('+1 (555) 010-4444', '15550104444')]:
            self.assertEqual(phone_actions.build('call', target, PARENT)['url'], 'tel:' + digits)
            self.assertEqual(phone_actions.build('text', target, PARENT, 'Hi & see you / soon!')['url'],
                             'sms:' + digits + '?&body=' + quote('Hi & see you / soon!', safe=''))
        for target in ('Unknown Coach', 'Coach 123', ''):
            result = phone_actions.build('call', target, PARENT)
            self.assertEqual(result['status'], 'error')
            self.assertNotIn('url', result)
            self.assertIn(target or 'number', result['message'])

    def test_assist_contacts_require_carpool_scope(self):
        storage.add_assist_contact({'id': 'contact-avery', 'name': 'Avery', 'phone': '5550103333'})
        for viewer in ({'id': 'guest', 'role': 'guest'},
                       dict(PARENT, scope={'preset': 'helper'})):
            self.assertEqual(scope.reach(viewer, 'schedule.carpool_contacts'), scope.NONE)
            for kind in ('call', 'text'):
                action = phone_actions.build(kind, 'Avery', viewer)
                self.assertEqual(action.get('status'), 'error')
                self.assertNotIn('url', action)
        self.assertEqual(phone_actions.build('call', 'Avery', PARENT)['url'], 'tel:5550103333')

    def test_guest_cannot_resolve_event_id_or_title_but_can_route_a_place(self):
        viewer = {'id': 'guest', 'role': 'guest', 'status': 'active', 'name': 'Pip'}
        storage.add_member(viewer)
        token = storage.create_member_token(viewer['id'], proof='password', minted_on='personal')
        client = TestClient(main.app, headers={'X-Member-Token': token,
            'x-ingress-path': '/api/hassio_ingress/test', 'x-forwarded-for': '192.0.2.10'})
        events = [{'id': 'private', 'title': 'Team Practice', 'location': '100 Oak St'},
                  {'id': 'short', 'title': 'Gym', 'location': '200 Oak St'}]
        with patch.object(storage, 'get_cached_schedule', return_value={'events': events}):
            response = client.get('/api/schedule/directions', params={'event_id': 'private'})
            self.assertIn(response.status_code, (403, 404), response.text)
            for target in ('private', 'Team Practice'):
                action = phone_actions.build('route', target, viewer)
                self.assertEqual(action.get('status'), 'error', action)
                self.assertNotIn('url', action)
            self.assertIn('url', phone_actions.build('route', '123 Oak St', viewer))
            self.assertEqual(phone_actions.build('route', 'South Gym', viewer)['label'], 'Directions to South Gym')
            # Exercise the route body too, independently of the auth middleware.
            from fastapi import HTTPException
            with patch.object(main, '_piece_viewer', return_value=viewer), self.assertRaises(HTTPException):
                main.event_directions('private', None)

    def test_shared_channel_event_lookup_uses_house_but_member_nav(self):
        project = storage.add_project({'id': 'parent-project', 'title': 'Avery practice',
                                       'audience': 'parents', 'owner_member_id': PARENT['id']})
        program = storage.add_program({'id': 'parent-program', 'title': 'Avery practice', 'member_id': PARENT['id'],
                                       'project_id': project})
        events = [{'id': 'private', 'title': 'Avery practice', 'event_type': 'practice',
                   'practice': {'program_id': program}, 'location': '100 Oak St'},
                  {'id': 'public', 'title': 'Team Practice', 'location': '200 Oak St'}]
        with patch.object(storage, 'get_cached_schedule', return_value={'events': events}), \
                patch('services.subjects.channel_humans', return_value=[PARENT, {'id': 'pip'}]):
            self.assertIn('url', phone_actions.build('route', 'private', PARENT))
            for target in ('private', 'public'):
                with patch.object(agent_router, 'call_gemma_with_fallback', return_value={
                        'tool_calls': [{'name': 'open_on_phone', 'arguments': {'kind': 'route', 'target': target}}]}):
                    reply = agent_router.process_agent_request('Directions please', acting_member=PARENT,
                                                               focus_key='channel:shared')
                if target == 'private':
                    self.assertFalse(reply.get('device_action'), reply)
                else:
                    self.assertEqual(reply['device_action']['url'], 'https://maps.apple.com/?daddr=200%20Oak%20St')

    def test_concrete_map_urls_never_read_storage(self):
        storage.add_member({'id': 'avery', 'name': 'Avery'})
        with patch.object(storage, 'get_cached_schedule', side_effect=AssertionError('schedule read')), \
                patch.object(storage, 'get_all_members', side_effect=AssertionError('member read')), \
                patch.object(storage, 'get_all_drivers', side_effect=AssertionError('driver read')):
            self.assertEqual(maps.get_google_maps_url(['Avery Park, 100 Oak St']),
                'https://www.google.com/maps/dir/?api=1&destination=Avery%20Park%2C%20100%20Oak%20St')
            self.assertEqual(maps.get_apple_maps_url(['Avery Park, 100 Oak St']),
                'https://maps.apple.com/?daddr=100%20Oak%20St')

    def test_routes_keep_addresses_and_do_not_match_short_or_partial_words(self):
        storage.add_member({'id': 'jordan', 'name': 'Jordan'})
        storage.add_member({'id': 'avery', 'name': 'Avery'})
        events = [{'id': 'gym', 'title': 'Gym', 'location': 'North Gym'},
                  {'id': 'park', 'title': 'Park', 'location': '100 Oak St'}]
        with patch.object(storage, 'get_cached_schedule', return_value={'events': events}):
            for target in ('123 Jordan Blvd', 'Avery Place, Oak St', 'South Gym', 'Parkside Lane'):
                self.assertEqual(phone_actions.build('route', target, PARENT)['label'], 'Directions to ' + target)

    def test_address_targets_and_short_titles_route_literally_for_parent_and_guest(self):
        guest = {'id': 'guest', 'name': 'Pip', 'role': 'guest'}
        self.assertEqual(scope.reach(guest, 'calendar.events'), scope.NONE)
        events = [{'id': 'park', 'title': 'Park', 'location': '100 Oak St'},
                  {'id': 'gym', 'title': 'Gym', 'location': '200 Oak St'}]
        with patch.object(storage, 'get_cached_schedule', return_value={'events': events}):
            for viewer in (PARENT, guest):
                for target in ('123 Park Ave', 'Park Ave, Testville', 'Gym'):
                    with self.subTest(viewer=viewer['role'], target=target):
                        action = phone_actions.build('route', target, viewer)
                        self.assertEqual(action, {'kind': 'route', 'label': 'Directions to ' + target,
                            'url': phone_actions.route_url(target, phone_actions.nav_app(viewer))})

    def test_digits_inside_title_still_match_events_and_exempt_first_names(self):
        storage.add_member({'id': 'avery', 'name': 'Avery'})
        events = [{'id': 'park', 'title': 'Park 2', 'location': '100 Oak St'}]
        with patch.object(storage, 'get_cached_schedule', return_value={'events': events}):
            self.assertEqual(phone_actions.build('route', 'Park 2', PARENT)['label'], 'Directions to 100 Oak St')
            self.assertEqual(phone_actions.build('route', 'Avery Place 2', PARENT)['label'],
                             'Directions to Avery Place 2')

    def test_phone_tool_accepts_null_text_body(self):
        result = agent_tools_v2.handle_open_on_phone({'kind': 'text', 'target': '5550103333', 'body': None}, actor=PARENT)
        self.assertEqual(result['device_action']['url'], 'sms:5550103333?&body=')

    def test_phone_tool_is_not_offered_for_panel_voice_or_child(self):
        from services.voice_identity import VoiceContext
        context = VoiceContext('test', 'assist_satellite.test', 'request', 'run')
        for options in ({'at_panel': True}, {'source': 'voice', 'voice_context': context},
                        {'acting_member': {'id': 'pip', 'name': 'Pip', 'role': 'child', 'is_child': True}}):
            with patch.object(VoiceContext, 'actor', return_value=PARENT), \
                    patch.object(agent_router, 'call_gemma_with_fallback', return_value={'message': 'Ready.'}) as model:
                agent_router.process_agent_request('Hello', **{'acting_member': PARENT, **options})
            self.assertNotIn('open_on_phone', {t['name'] for t in model.call_args.args[1]})

    def test_links_and_invalid_inputs(self):
        self.assertEqual(phone_actions.build('link', 'https://example.org/path?q=1', PARENT),
                         {'kind': 'link', 'label': 'example.org', 'url': 'https://example.org/path?q=1'})
        for target in ('javascript:alert(1)', 'tel:12345', 'https://', 'https://example.org\nX'):
            self.assertNotIn('url', phone_actions.build('link', target, PARENT))
        self.assertNotIn('url', phone_actions.build('route', '', PARENT))
        self.assertNotIn('url', phone_actions.build('invalid', 'somewhere', PARENT))

    def test_tool_and_router_handoff_is_terminal(self):
        args = {'kind': 'route', 'target': 'event-demo'}
        result = agent_tools_v2.handle_open_on_phone(args, actor=PARENT)
        self.assertEqual(result['status'], 'success')
        self.assertEqual(result['message'], result['device_action']['label'] + ' is ready.')
        with patch.object(agent_router, 'call_gemma_with_fallback', return_value={
                'tool_calls': [{'name': 'open_on_phone', 'arguments': args}], 'message': ''}) as model:
            reply = agent_router.process_agent_request('Directions please', acting_member=PARENT, source='family')
        self.assertEqual(reply['device_action'], result['device_action'], reply)
        self.assertEqual(reply['message'], result['message'])
        self.assertEqual(model.call_count, 1)
        self.assertIn('open_on_phone', {t['name'] for t in model.call_args.args[1]})

    def test_router_keeps_last_action_and_does_not_open_from_panel(self):
        calls = [{'name': 'open_on_phone', 'arguments': {'kind': 'call', 'target': 'Demo Driver'}},
                 {'name': 'open_on_phone', 'arguments': {'kind': 'text', 'target': 'Demo Coach', 'body': 'On my way'}}]
        with patch.object(agent_router, 'call_gemma_with_fallback', return_value={'tool_calls': calls, 'message': ''}):
            reply = agent_router.process_agent_request('Call then text', acting_member=PARENT, source='family')
        self.assertEqual(reply['device_action']['kind'], 'text')
        with patch.object(agent_router, 'call_gemma_with_fallback', return_value={
                'tool_calls': calls[:1], 'message': ''}):
            reply = agent_router.process_agent_request('Call please', acting_member=PARENT, source='family', at_panel=True)
        self.assertFalse(reply.get('device_action'))

    def test_map_wrappers_preserve_multistop_and_share_single_destination(self):
        self.assertEqual(maps.get_google_maps_url(['Gym / West & Main']),
                         phone_actions.build('route', 'Gym / West & Main', {'nav_app': 'google'})['url'])
        self.assertEqual(maps.get_apple_maps_url(['Gym / West & Main']),
                         phone_actions.build('route', 'Gym / West & Main', {'nav_app': 'apple'})['url'])
        self.assertIn('&waypoints=Middle', maps.get_google_maps_url(['Start', 'Middle', 'End']))
        self.assertIn('saddr=Start&daddr=End', maps.get_apple_maps_url(['Start', 'Middle', 'End']))

    def test_driver_sensor_single_uses_member_app_and_waze_multistop_falls_back(self):
        from fastapi import BackgroundTasks
        storage.update_member(PARENT['id'], {'nav_app': 'waze'})
        schedule = {'events': [
            {'id': 'event-demo', 'title': 'Practice', 'location': 'Demo Gym', 'start': '2026-12-09T12:00:00-05:00'},
            {'id': 'event-next', 'title': 'Music', 'location': 'Demo Studio', 'start': '2026-12-09T14:00:00-05:00'},
        ], 'assignments': {'event-demo': 'phone-driver', 'event-next': 'phone-driver'}}
        with patch.object(storage, 'get_cached_schedule', return_value=schedule), \
                patch.object(phone_actions, 'build', side_effect=AssertionError('concrete links must use route_url')):
            result = main.get_ha_sensors(BackgroundTasks())
        self.assertNotIn('error', result, result)
        route = result['schedule_by_date'][0]['driver_routes'][0]
        self.assertTrue(route['events'][0]['map_url'].startswith('https://waze.com/ul?'), route)
        self.assertTrue(route['maps_url'].startswith('https://www.google.com/maps/dir/'), route)

    def test_dm_request_persists_and_serves_each_action(self):
        token = storage.create_member_token(PARENT['id'], proof='password', minted_on='personal')
        client = TestClient(main.app, headers={'X-Member-Token': token,
                                              'x-ingress-path': '/api/hassio_ingress/test',
                                              'x-forwarded-for': '192.0.2.10'})
        argyle = storage.ensure_argyle_member()
        channel = storage.get_or_create_dm(PARENT['id'], argyle['id'])
        for kind, target in [('route', 'event-demo'), ('call', 'Demo Driver'),
                             ('text', 'Demo Coach'), ('link', 'https://example.org/')]:
            args = {'kind': kind, 'target': target, 'body': 'See you soon'}
            with patch.object(agent_router, 'call_gemma_with_fallback', return_value={
                    'tool_calls': [{'name': 'open_on_phone', 'arguments': args}], 'message': ''}), \
                    patch.object(main, '_fanout_message_notifications'):
                response = client.post('/api/channels/' + channel['id'] + '/messages',
                                       json={'sender_member_id': PARENT['id'], 'body': 'Please open ' + kind})
            self.assertEqual(response.status_code, 200, response.text)
            messages = client.get('/api/channels/' + channel['id'] + '/messages').json()
            answer = [m for m in messages if m.get('sender_member_id') == 'argyle'][-1]
            self.assertEqual(answer['device_action'], phone_actions.build(kind, target, PARENT, args['body']))

    def test_event_directions_endpoint_uses_the_viewer(self):
        storage.update_member(PARENT['id'], {'nav_app': 'waze'})
        token = storage.create_member_token(PARENT['id'], proof='password', minted_on='personal')
        client = TestClient(main.app, headers={'X-Member-Token': token,
                                              'x-ingress-path': '/api/hassio_ingress/test',
                                              'x-forwarded-for': '192.0.2.10'})
        response = client.get('/api/schedule/directions', params={'event_id': 'event-demo'})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['url'], 'https://waze.com/ul?q=Gym%20%2F%20West%20%26%20Main&navigate=yes')
        response = client.get('/api/schedule/directions', params={'event_id': 'missing-event'})
        self.assertEqual(response.status_code, 404, response.text)
        with patch('services.scope.redact_schedule_blob', return_value={'events': []}):
            response = client.get('/api/schedule/directions', params={'event_id': 'event-demo'})
        self.assertEqual(response.status_code, 404, response.text)

    def test_preference_endpoint_self_only(self):
        token = storage.create_member_token(PARENT['id'], proof='password', minted_on='personal')
        client = TestClient(main.app, headers={'x-ingress-path': '/api/hassio_ingress/test',
                                              'x-forwarded-for': '192.0.2.10'})
        headers = {'X-Member-Token': token}
        self.assertEqual(auth.resolve('POST', '/api/me/nav_app'), auth.SIGNED_IN)
        self.assertEqual(main._public_member(PARENT)['nav_app'], '')
        for app in phone_actions.NAV_APPS:
            response = client.post('/api/me/nav_app?member_id=phone-friend', json={'nav_app': app}, headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json(), {'nav_app': app})
            self.assertEqual(storage.get_member(PARENT['id'])['nav_app'], app)
            self.assertNotIn('nav_app', storage.get_member('phone-friend'))
        for value in ('', 'bing', None, 1):
            self.assertEqual(client.post('/api/me/nav_app', json={'nav_app': value}, headers=headers).status_code, 422)
        self.assertEqual(client.post('/api/me/nav_app', json={'nav_app': 'google'}).status_code, 401)
        self.assertEqual(client.post('/api/me/nav_app', json={'nav_app': 'apple', 'member_id': 'phone-friend'}, headers=headers).status_code, 422)

    def test_pwa_conversation_json_and_history_keep_action(self):
        token = storage.create_member_token(PARENT['id'], proof='password', minted_on='personal')
        client = TestClient(main.app, headers={'X-Member-Token': token,
                                              'x-ingress-path': '/api/hassio_ingress/test',
                                              'x-forwarded-for': '192.0.2.10'})
        conv = client.get('/api/chat/conversation?surface=pwa').json()['conversation']
        args = {'kind': 'text', 'target': 'Demo Coach', 'body': 'See you soon'}
        with patch.object(agent_router, 'call_gemma_with_fallback', return_value={
                'tool_calls': [{'name': 'open_on_phone', 'arguments': args}], 'message': ''}), \
                patch('services.llm.auto_name_conversation'):
            response = client.post('/api/chat', json={'message': 'Text the coach', 'source': 'pwa',
                                                      'conversation_id': conv['id']})
        self.assertEqual(response.status_code, 200, response.text)
        action = phone_actions.build('text', 'Demo Coach', PARENT, args['body'])
        self.assertEqual(response.json()['device_action'], action, response.text)
        self.assertEqual(storage.get_conversation(conv['id'])['messages'][-1]['device_action'], action)

    def test_phone_button_schemes_and_profile_chooser_run_in_node(self):
        shell = Path('static/pwa_shell.js').read_text(encoding='utf-8')
        chooser = shell[shell.index('function pwaNavApp('):shell.index('function pwaOpenProfile(')]
        script = pure_source('pwa_shell.js', ['pwaDeviceActionHtml']) + '\n' + chooser + r'''
const assert = require('assert/strict');
const membersData = [{id:'demo',driver_id:'driver'}], driversData = [{id:'driver',preferred_maps_provider:'apple'}];
let selectedMemberId = 'demo', choices, posted, opened = 0;
const apiBase = 'ingress/';
function pwaOpenProfile() { opened++; }
function showGlobalAlert(message) { throw new Error(message); }
async function promptChoice(title, message, options) { choices = options; return 'waze'; }
async function fetch(url, options) { posted = {url,body:JSON.parse(options.body)}; return {ok:true,json:async()=>({nav_app:'waze'})}; }
(async()=>{
  assert.equal(pwaNavApp(membersData[0]),'apple');
  await pwaChooseNavApp();
  assert.equal(choices.find(c=>c.selected).value,'apple');
  assert.equal(posted.url,'ingress/api/me/nav_app');
  assert.deepEqual(posted.body,{nav_app:'waze'});
  assert.equal(membersData[0].nav_app,'waze');
  assert.equal(opened,1);
  for (const [kind,url] of [['call','tel:5550103333'],['text','sms:5550103333?&body=Hi%20there'],
                          ['route','https://maps.apple.com/?daddr=Gym'],['link','https://example.org/?a=1&b=2']]) {
    const html = pwaDeviceActionHtml({kind,url,label:'Open <Demo> & go'});
    assert.match(html,/class="pwa-btn-primary pwa-phone-action"/);
    assert.match(html,/Open &lt;Demo&gt; &amp; go/);
    assert.equal(html.includes('target="_blank"'),kind==='link');
  }
  assert.equal(pwaDeviceActionHtml({kind:'link',url:'javascript:alert(1)',label:'Bad'}),'');
  console.log(JSON.stringify({ok:true}));
})().catch(e=>{console.error(e);process.exit(1)});
'''
        result = run_node(script)
        if result is None:
            self.skipTest('Node is not installed')
        self.assertEqual(result, {'ok': True})

    def test_named_demo_uses_the_same_builder(self):
        from tools import demo_seed
        sample = demo_seed.argyle_phone_action_demo()
        self.assertEqual(sample['reply']['device_action'],
                         phone_actions.build('route', 'Pretend Meadow', {'nav_app': 'waze'}))
        self.assertTrue(demo_seed.visible_strings(sample) <= demo_seed.INVENTED_TEXT)


if __name__ == '__main__':
    unittest.main()
