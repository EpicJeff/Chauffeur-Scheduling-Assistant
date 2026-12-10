"""Shared range projection, HTTP entry point, agent dispatch and audible privacy.

Run from chauffeur/: python tests/test_day_range.py
"""
from datetime import date, timedelta
import unittest
from unittest.mock import patch

from harness import check  # noqa: F401 (isolates storage under TEMP)
from fastapi.testclient import TestClient

import main
from services import access, agent_router, agent_tools_v2 as tools, app_cards, auth, missions, scope, storage, voice_tools


DAY = date(2026, 12, 14)
ROW_KEYS = {'kind', 'start', 'end', 'all_day', 'title', 'place', 'meta',
            'event_id', 'leg_id', 'time_label'}


def event(eid, hour=9, **extra):
    return {'id': eid, 'title': eid, 'start': f'{DAY}T{hour:02}:00:00',
            'end': f'{DAY}T{hour + 1:02}:00:00', 'calendar_ids': ['kid-cal'],
            'location': 'Test field', **extra}


class DayRangeTests(unittest.TestCase):
    def setUp(self):
        for table in (storage.members_table, storage.member_tokens_table,
                      storage.passengers_table, storage.drivers_table):
            table.truncate()
        storage.add_member({'id': 'adult', 'name': 'Test adult', 'role': 'adult',
                            'driver_id': 'driver', 'passenger_id': 'pax'})
        storage.add_member({'id': 'child', 'name': 'Test child', 'role': 'child', 'passenger_id': 'pax'})
        storage.add_driver({'id': 'driver', 'name': 'Test driver', 'color_code': '#000',
                            'calendar_ids': ['adult-cal'], 'hashtags': ['#adult']})
        storage.add_driver({'id': 'other', 'name': 'Other driver', 'color_code': '#fff'})
        storage.passengers_table.insert({'id': 'pax', 'name': 'Test passenger',
                                         'calendar_ids': ['kid-cal'], 'hashtags': ['#kid']})
        self.adult = storage.get_member('adult')
        self.child = storage.get_member('child')
        self.schedule = {'events': [event('event'), event('ride'), event('drive'),
                                     event('all-day', 15, all_day=True)],
                         'assignments': {'drive': 'driver', 'ride': 'other'},
                         'initial_edges': {'driver': {'drive': {'travel_mins': 20,
                                                               'buffer_before_mins': 5}}}}
        storage.set_cached_schedule(self.schedule)

    def read(self, **kwargs):
        from services.day_range import member_days
        return member_days('adult', DAY, DAY + timedelta(days=6), **kwargs)

    def test_shape_kinds_sort_empty_days_and_single_read(self):
        with patch.object(access, 'cached_schedule', wraps=access.cached_schedule) as read:
            result = self.read()
        self.assertEqual(read.call_count, 1)
        self.assertEqual(set(result), {'member_id', 'name', 'start', 'end', 'days'})
        self.assertEqual(result['start'], str(DAY))
        self.assertEqual(result['end'], str(DAY + timedelta(days=6)))
        self.assertEqual(len(result['days']), 7)
        self.assertEqual(result['days'][1], {'date': str(DAY + timedelta(days=1)), 'rows': []})
        rows = result['days'][0]['rows']
        self.assertEqual([r['kind'] for r in rows], ['event', 'drive', 'ride', 'event'])
        self.assertEqual([r['event_id'] for r in rows], ['all-day', 'drive', 'ride', 'event'])
        for row in rows:
            self.assertEqual(set(row), ROW_KEYS)
        drive = rows[1]
        self.assertEqual(drive['time_label'], 'Leave at 8:30 AM')
        self.assertEqual(drive['start'], self.schedule['events'][2]['start'])
        self.assertEqual(drive['end'], self.schedule['events'][2]['end'])
        self.assertEqual(drive['leg_id'], 'drive')
        self.assertIn('Other driver', rows[2]['meta'])

    def test_range_validation_and_unknown_member(self):
        from services.day_range import member_days
        self.assertEqual(len(member_days('adult', DAY, DAY + timedelta(days=13))['days']), 14)
        for end in (DAY - timedelta(days=1), DAY + timedelta(days=14)):
            with self.assertRaises(ValueError):
                member_days('adult', DAY, end)
        with self.assertRaises(LookupError):
            member_days('missing', DAY, DAY)

    def test_chronology_and_iso_stamps_survive(self):
        self.schedule['events'] += [event('early', 7), event('late', 18),
            event('offset', start=f'{DAY}T12:00:00-05:00', end=f'{DAY}T13:00:00-05:00')]
        storage.set_cached_schedule(self.schedule)
        rows = self.read()['days'][0]['rows']
        self.assertEqual([r['event_id'] for r in rows], ['all-day', 'early', 'drive', 'ride', 'event', 'offset', 'late'])
        self.assertEqual(rows[-2]['start'], f'{DAY}T12:00:00-05:00')
        self.assertEqual(rows[-2]['end'], f'{DAY}T13:00:00-05:00')

    def test_membership_passenger_rules_tags_and_driver_appointments(self):
        self.schedule['events'] = [event('resolved', calendar_ids=['pax']),
            event('tag', title='Activity #KID', calendar_ids=[]),
            event('rule_unrolled_1_pickup', calendar_ids=['family']),
            event('appointment', calendar_ids=['adult-cal']),
            event('driver-tag', title='Meeting #ADULT', calendar_ids=[]),
            event('someone-else', calendar_ids=['else']), event('ignored', ignored=True)]
        self.schedule['matched_rules'] = {'rule': [{'passenger_ids': ['pax']}]}
        storage.set_cached_schedule(self.schedule)
        rows = self.read()['days'][0]['rows']
        self.assertEqual({r['event_id'] for r in rows},
                         {'resolved', 'tag', 'rule_unrolled_1', 'appointment', 'driver-tag'})

    def test_arrival_fallback_and_scheduled_errand(self):
        self.schedule['initial_edges'] = {}
        self.schedule['scheduled_errands'] = [{'id': 'errand', 'title': 'Supplies',
            'start_time': f'{DAY}T11:00:00', 'end_time': f'{DAY}T11:30:00',
            'driver': {'id': 'driver'}, 'location': 'Test shop'}]
        storage.set_cached_schedule(self.schedule)
        rows = self.read()['days'][0]['rows']
        self.assertEqual(next(r for r in rows if r['event_id'] == 'drive')['time_label'], 'Arrive by 9:00 AM')
        self.assertEqual(next(r for r in rows if r['event_id'] == 'errand')['kind'], 'drive')

    def test_assignment_and_contact_facets(self):
        self.schedule['assist_assignments'] = {'event': 'contact'}
        self.schedule['assist_contacts'] = [{'id': 'contact', 'name': 'Outside driver', 'relation_label': 'Test helper'}]
        storage.set_cached_schedule(self.schedule)
        self.assertIn('Test helper', next(r for r in self.read()['days'][0]['rows'] if r['event_id'] == 'event')['meta'])
        with patch.object(scope, 'reach', side_effect=lambda viewer, facet: scope.NONE if facet == 'schedule.assignment' else scope.ALL):
            rows = self.read(viewer=self.adult)['days'][0]['rows']
        self.assertNotIn('drive', [r['kind'] for r in rows])
        self.assertTrue(all('driver' not in r['meta'].lower() for r in rows))
        self.assertIn('Test helper', next(r for r in rows if r['event_id'] == 'event')['meta'])
        with patch.object(scope, 'reach', side_effect=lambda viewer, facet: scope.NONE if facet == 'schedule.carpool_contacts' else scope.ALL):
            rows = self.read(viewer=self.adult)['days'][0]['rows']
        self.assertIn('drive', [r['kind'] for r in rows])
        self.assertTrue(all('helper' not in r['meta'].lower() for r in rows))

    def test_private_program_uses_real_access_projection(self):
        project_id = storage.add_project({'title': 'Test private project', 'audience': 'private',
                                          'owner_member_id': 'adult', 'shared_with': ['adult']})
        program_id = storage.add_program({'title': 'Test private program', 'member_id': 'adult',
                                          'state': 'active', 'project_id': project_id})
        private = event('private-session', title='Test private session', event_type='practice',
                        practice={'program_id': program_id, 'member_id': 'adult'})
        storage.set_cached_schedule({**self.schedule, 'events': [private]})
        own = self.read(viewer=self.adult)['days'][0]['rows']
        self.assertEqual(own, [])
        rows = self.read(viewer=self.child)['days'][0]['rows']
        self.assertEqual(rows, [])
        self.assertTrue(all(r['title'] not in ('Test private session', 'Busy') for r in rows))
        self.assertTrue(all(r['event_id'] != 'private-session' for r in rows))

    def split_schedule(self):
        return {'events': [event('lesson', 10, title='Lesson'),
                           event('lesson_dropoff', 9, title='Dropoff: Lesson'),
                           event('lesson_pickup', 12, title='Pickup: Lesson')],
                'assignments': {'lesson_dropoff': 'driver', 'lesson_pickup': 'other'}}

    def test_split_passenger_is_one_activity_and_tool_count(self):
        from services.day_range import member_days
        schedule = self.split_schedule()
        storage.set_cached_schedule(schedule)
        rows = member_days('child', DAY, DAY)['days'][0]['rows']
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(set(row), ROW_KEYS)
        self.assertEqual((row['kind'], row['event_id'], row['leg_id'], row['title']),
                         ('ride', 'lesson', None, 'Lesson'))
        self.assertEqual((row['start'], row['end']),
                         (schedule['events'][0]['start'], schedule['events'][0]['end']))
        self.assertIn('Test driver', row['meta'])
        self.assertIn('Other driver', row['meta'])
        result = tools.execute_tool('get_days', {'start_date': str(DAY), 'end_date': str(DAY)}, actor=self.child)
        self.assertEqual(result['status'], 'success', result)
        self.assertEqual(result['days'][0]['count'], 1)
        self.assertEqual(result['days'][0]['rows'], rows)
        self.assertTrue(voice_tools.row_checks_after('get_days', result))
        for source in schedule['events']:
            for marker in ({'private': True}, {'sensitivity': 'sensitive'}, {'visibility': 'private'}):
                with self.subTest(source=source['id'], marker=marker):
                    storage.set_cached_schedule({**schedule, 'events': [
                        {**ev, **marker} if ev['id'] == source['id'] else ev
                        for ev in schedule['events']]})
                    self.assertFalse(voice_tools.row_checks_after('get_days', result))
            storage.set_cached_schedule({**schedule, 'events': [
                ev for ev in schedule['events'] if ev['id'] != source['id']]})
            self.assertFalse(voice_tools.row_checks_after('get_days', result))

    def test_split_own_drives_do_not_duplicate_parent(self):
        schedule = self.split_schedule()
        schedule['assignments']['lesson_pickup'] = 'driver'
        storage.set_cached_schedule(schedule)
        for passenger_id in ('pax', None):
            with self.subTest(passenger_id=passenger_id):
                storage.update_member('adult', {'passenger_id': passenger_id})
                rows = self.read()['days'][0]['rows']
                self.assertEqual([r['kind'] for r in rows], ['drive', 'drive'])
                self.assertEqual([r['leg_id'] for r in rows], ['lesson_dropoff', 'lesson_pickup'])

    def test_split_driver_also_rides_other_leg(self):
        storage.set_cached_schedule(self.split_schedule())
        rows = self.read()['days'][0]['rows']
        self.assertEqual([r['kind'] for r in rows], ['drive', 'ride'])
        self.assertEqual(rows[0]['leg_id'], 'lesson_dropoff')
        self.assertEqual((rows[1]['event_id'], rows[1]['leg_id'], rows[1]['meta']),
                         ('lesson', None, 'Riding with Other driver'))
        # Membership in the parent activity is required for a passenger row.
        storage.update_member('adult', {'passenger_id': None})
        self.assertEqual([r['kind'] for r in self.read()['days'][0]['rows']], ['drive'])

    def test_split_driver_binding_alone_does_not_add_ride(self):
        for binding in ({'calendar_ids': ['adult-cal']},
                        {'calendar_ids': [], 'title': 'Lesson #ADULT'},
                        {'calendar_ids': ['member-cal']}):
            with self.subTest(binding=binding):
                storage.update_member('adult', {'calendar_ids': ['member-cal']})
                schedule = self.split_schedule()
                schedule['events'] = [{**ev, **binding} for ev in schedule['events']]
                storage.set_cached_schedule(schedule)
                rows = self.read()['days'][0]['rows']
                self.assertEqual([r['kind'] for r in rows], ['drive'])
                self.assertEqual(rows[0]['leg_id'], 'lesson_dropoff')

    def test_split_passenger_rules_bind_unrolled_activity_or_exact_leg(self):
        for rule_key in ('lesson', 'lesson_unrolled_1', 'lesson_unrolled_1_pickup'):
            with self.subTest(rule_key=rule_key):
                schedule = self.split_schedule()
                schedule['events'] = [{**ev, 'id': ev['id'].replace('lesson', 'lesson_unrolled_1'),
                                       'calendar_ids': ['unrelated']} for ev in schedule['events']]
                schedule['assignments'] = {key.replace('lesson', 'lesson_unrolled_1'): value
                                           for key, value in schedule['assignments'].items()}
                schedule['matched_rules'] = {rule_key: [{'passenger_ids': ['pax']}]}
                storage.set_cached_schedule(schedule)
                rows = self.read()['days'][0]['rows']
                self.assertEqual([r['kind'] for r in rows], ['drive', 'ride'])
                self.assertEqual(rows[1]['event_id'], 'lesson_unrolled_1')
                self.assertEqual(rows[1]['leg_id'],
                                 'lesson_unrolled_1_pickup' if rule_key.endswith('_pickup') else None)

    def test_split_driver_ride_uses_passenger_bindings(self):
        for binding, rules in (({'calendar_ids': ['kid-cal']}, {}),
                               ({'calendar_ids': ['pax']}, {}),
                               ({'calendar_ids': [], 'title': 'Lesson #KID'}, {}),
                               ({'calendar_ids': ['adult-cal']},
                                {'lesson': [{'passenger_ids': ['pax']}]})):
            with self.subTest(binding=binding, rules=rules):
                schedule = self.split_schedule()
                schedule['events'] = [{**ev, **binding} for ev in schedule['events']]
                schedule['matched_rules'] = rules
                storage.set_cached_schedule(schedule)
                self.assertEqual([r['kind'] for r in self.read()['days'][0]['rows']],
                                 ['drive', 'ride'])

    def test_split_ride_labels_follow_leg_start_order(self):
        from services.day_range import member_days
        schedule = self.split_schedule()
        schedule['events'].reverse()  # pickup, dropoff, parent
        storage.set_cached_schedule(schedule)
        row = member_days('child', DAY, DAY)['days'][0]['rows'][0]
        self.assertEqual(row['meta'], 'Riding with Test driver / Other driver')

    def test_split_missing_parent_keeps_legs(self):
        from services.day_range import member_days
        schedule = self.split_schedule()
        schedule['events'] = schedule['events'][1:]
        storage.set_cached_schedule(schedule)
        rows = member_days('child', DAY, DAY)['days'][0]['rows']
        self.assertEqual([r['kind'] for r in rows], ['ride', 'ride'])
        self.assertEqual([r['leg_id'] for r in rows], ['lesson_dropoff', 'lesson_pickup'])

    def test_split_facets_and_parent_or_assist_coverage(self):
        from services.day_range import member_days
        schedule = self.split_schedule()
        schedule['assist_assignments'] = {'lesson_pickup': 'contact'}
        schedule['assist_contacts'] = [{'id': 'contact', 'relation_label': 'Test helper'}]
        schedule['assignments'] = {'lesson_dropoff': 'driver'}
        storage.set_cached_schedule(schedule)
        def read():
            return member_days('child', DAY, DAY, viewer=self.adult)['days'][0]['rows'][0]
        self.assertIn('Test helper', read()['meta'])
        with patch.object(scope, 'reach', side_effect=lambda viewer, facet: scope.NONE if facet == 'schedule.assignment' else scope.ALL):
            row = read()
            self.assertEqual(row['kind'], 'ride')
            self.assertNotIn('Test driver', row['meta'])
            self.assertIn('Test helper', row['meta'])
        with patch.object(scope, 'reach', side_effect=lambda viewer, facet: scope.NONE if facet == 'schedule.carpool_contacts' else scope.ALL):
            row = read()
            self.assertIn('Test driver', row['meta'])
            self.assertNotIn('Test helper', row['meta'])
        schedule['assist_assignments'] = {}
        for assignments, kind in (({'lesson': 'other'}, 'ride'), ({}, 'event')):
            storage.set_cached_schedule({**schedule, 'assignments': assignments})
            self.assertEqual(read()['kind'], kind)

    def test_drive_assist_does_not_override_driving_meta(self):
        self.schedule['assist_assignments'] = {'drive': 'contact'}
        self.schedule['assist_contacts'] = [{'id': 'contact', 'relation_label': 'Test helper'}]
        storage.set_cached_schedule(self.schedule)
        row = next(r for r in self.read()['days'][0]['rows'] if r['event_id'] == 'drive')
        self.assertEqual(row['meta'], 'Driving')

    def test_passenger_practice_and_errand_events_are_absent(self):
        storage.set_cached_schedule({'events': [event('practice', event_type='practice'),
                                               event('errand', event_type='errand')]})
        self.assertEqual(self.read()['days'][0]['rows'], [])

    def test_tool_resolves_today_once_for_validation_and_dates(self):
        with patch.object(app_cards, 'validate', wraps=app_cards.validate) as validate, \
                patch.object(app_cards, '_day', wraps=app_cards._day) as resolve:
            result = tools.get_days('today', 'tomorrow', acting_member=self.adult)
        self.assertEqual(result['status'], 'success', result)
        today = validate.call_args.kwargs['today']
        self.assertTrue(all(call.args[1] == today for call in resolve.call_args_list))

    def test_driver_without_passenger_link_and_split_source(self):
        storage.update_member('adult', {'passenger_id': None})
        self.schedule['events'] = [event('appointment', calendar_ids=['adult-cal']),
                                   event('lesson_pickup', private=True)]
        self.schedule['assignments'] = {'lesson_pickup': 'driver'}
        storage.set_cached_schedule(self.schedule)
        rows = self.read()['days'][0]['rows']
        self.assertEqual([r['kind'] for r in rows], ['drive', 'event'])
        self.assertEqual(rows[0]['event_id'], 'lesson')
        self.assertEqual(rows[0]['leg_id'], 'lesson_pickup')
        self.assertFalse(voice_tools.row_checks_after('get_days', {'days': [{'rows': rows}]}))

    def test_get_days_includes_resolved_own_calendar_event_from_my_day(self):
        # My Day's driver timeline uses this post-solve membership, even when
        # the solver has replaced the original calendar ids with passengers.
        storage.update_member('adult', {'passenger_id': None, 'calendar_ids': ['own-calendar']})
        self.adult = storage.get_member('adult')
        own = event('own-appointment', 21, title='Demo appointment', calendar_ids=['other-passenger'])
        schedule = {'events': [own, event('unrelated', calendar_ids=['other-passenger'])],
                    'driver_events': {'driver': ['own-appointment']}, 'assignments': {}}
        storage.set_cached_schedule(schedule)
        result = tools.execute_tool('get_days', {'start_date': str(DAY), 'end_date': str(DAY)}, actor=self.adult)
        self.assertEqual(result['status'], 'success', result)
        rows = result['days'][0]['rows']
        self.assertEqual(result['days'][0]['count'], 1)
        self.assertEqual([(r['event_id'], r['kind'], r['title']) for r in rows],
                         [('own-appointment', 'event', 'Demo appointment')])
        self.assertEqual((rows[0]['start'], rows[0]['end']), (own['start'], own['end']))
        # A membership stamp does not reload a row excluded by the viewer.
        with patch.object(access, 'cached_schedule', return_value={**schedule, 'events': []}):
            self.assertEqual(self.read(viewer=self.adult)['days'][0]['rows'], [])

    def test_attendance_only_shared_calendar_is_an_event_not_a_ride(self):
        storage.update_member('adult', {'passenger_id': None})
        self.adult = storage.get_member('adult')
        child_event = event('shared-activity', title='Demo activity', calendar_ids=['pax'])
        storage.set_cached_schedule({'events': [child_event],
                                     'driver_events': {'driver': ['shared-activity']},
                                     'assignments': {'shared-activity': 'other'}})
        result = tools.execute_tool('get_days', {'start_date': str(DAY), 'end_date': str(DAY)}, actor=self.adult)
        self.assertEqual(result['status'], 'success', result)
        self.assertEqual(result['days'][0]['count'], 1)
        row = result['days'][0]['rows'][0]
        self.assertEqual((row['event_id'], row['kind'], row['meta']),
                         ('shared-activity', 'event', ''))

    def test_viewer_uses_only_filtered_schedule(self):
        hidden = event('private', private=True)
        storage.set_cached_schedule({**self.schedule, 'events': [hidden]})
        with patch.object(access, 'cached_schedule', return_value={'events': []}) as read, \
                patch.object(storage, 'get_cached_schedule', side_effect=AssertionError('unfiltered read')):
            result = self.read(viewer=self.child)
        read.assert_called_once_with(self.child)
        self.assertTrue(all(not d['rows'] for d in result['days']))

    def test_http_shape_errors_and_viewer(self):
        client = TestClient(main.app)
        adult_token = storage.create_member_token('adult')
        child_token = storage.create_member_token('child')
        url = f'/api/members/adult/days?start={DAY}&end={DAY + timedelta(days=6)}'
        with patch.object(storage, 'get_settings', return_value={'auth_enforce': True}):
            response = client.get(url, headers={'x-member-token': adult_token})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json(), self.read(viewer=self.adult))
            for query in ('', '?start=bad&end=bad', f'?start={DAY}',
                          f'?start={DAY}&end=2026-12-01', f'?start={DAY}&end=2027-01-01',
                          '?start=20261214&end=20261214', '?start=2026-02-30&end=2026-03-01'):
                bad = client.get('/api/members/adult/days' + query, headers={'x-member-token': adult_token})
                self.assertEqual(bad.status_code, 400, bad.text)
            self.assertEqual(client.get(url, headers={'x-member-token': child_token}).status_code, 403)
            own = client.get(url.replace('/adult/', '/child/'), headers={'x-member-token': child_token})
            self.assertEqual(own.status_code, 200, own.text)
            self.assertEqual(client.get(url.replace('/adult/', '/missing/'), headers={'x-member-token': adult_token}).status_code, 404)
        self.assertEqual(auth.resolve('GET', '/api/members/{member_id}/days'), auth.SIGNED_IN)

    def test_tool_registry_counts_and_dates(self):
        self.assertIn('get_days', tools.TOOL_SCHEMAS)
        self.assertIn('get_days', tools.TOOL_HANDLERS)
        self.assertIn('get_days', {t['function']['name'] for t in tools.get_openai_tools()})
        self.assertIn('get_days', missions.READ_TOOLS)
        self.assertNotIn('get_days', missions.proposable_tools())
        self.assertIn('get_days', {t['name'] for t in tools.get_available_tools()})
        result = tools.execute_tool('get_days', {'start_date': str(DAY), 'end_date': str(DAY + timedelta(days=6))}, actor=self.adult)
        self.assertEqual(result['status'], 'success', result)
        self.assertEqual([d['count'] for d in result['days']], [4, 0, 0, 0, 0, 0, 0])
        self.assertEqual(result['days'][0]['rows'], self.read(viewer=self.adult)['days'][0]['rows'])
        today = date.today()
        for start, end in [('today', 'tomorrow'), ('saturday', 'sunday'), (str(DAY), str(DAY))]:
            result = tools.get_days(start, end, acting_member=self.adult)
            _, params = app_cards.validate('day', {'date': start, 'through': end}, today=today)
            self.assertEqual(result['days'][0]['date'], str(app_cards._day(params['date'], today)))
            self.assertEqual(result['days'][-1]['date'], params.get('through', result['days'][0]['date']))
        self.assertEqual(tools.get_days('bad', 'tomorrow', acting_member=self.adult)['status'], 'error')
        self.assertEqual(tools.get_days(str(DAY), str(DAY), member_name='Test adult', acting_member=self.child)['status'], 'error')
        self.assertEqual(tools.get_days(str(DAY), str(DAY))['status'], 'error')

    def test_router_dispatch_defaults_to_actor(self):
        replies = [{'tool_calls': [{'name': 'get_days', 'arguments': {'start_date': str(DAY), 'end_date': str(DAY)}}]},
                   {'message': 'Here is your week.'}]
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=replies), \
                patch.object(tools, 'get_days', wraps=tools.get_days) as read:
            result = agent_router.process_agent_request('Show my week', acting_member=self.adult)
        self.assertEqual(result['status'], 'success', result)
        read.assert_called_once()
        self.assertEqual(read.call_args.kwargs['acting_member']['id'], 'adult')

    def test_speech_checks_source_rows(self):
        self.assertIn('get_days', voice_tools.SPEAKABLE)
        result = {'status': 'success', 'days': [{'rows': [{'event_id': 'drive', 'leg_id': 'drive'}]}]}
        self.assertTrue(voice_tools.row_checks_after('get_days', result))
        for marker in ({'private': True}, {'sensitivity': 'sensitive'}, {'visibility': 'private'}):
            storage.set_cached_schedule({'events': [event('drive', **marker)]})
            self.assertFalse(voice_tools.row_checks_after('get_days', result))
        storage.set_cached_schedule({'events': []})
        self.assertFalse(voice_tools.row_checks_after('get_days', result))


if __name__ == '__main__':
    unittest.main()
