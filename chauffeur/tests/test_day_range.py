"""Shared range projection, HTTP entry point, agent dispatch and audible privacy.

Run from chauffeur/: python tests/test_day_range.py
"""
from datetime import date, timedelta
import json
import unittest
from unittest.mock import patch

from harness import check  # noqa: F401 (isolates storage under TEMP)
from fastapi.testclient import TestClient

import main
from services import access, agent_router, agent_tools_v2 as tools, app_cards, app_voice, attached_cards, auth, missions, scope, storage, voice_tools


DAY = date(2026, 12, 14)
ROW_KEYS = {'kind', 'start', 'end', 'all_day', 'title', 'place', 'meta',
            'event_id', 'leg_id', 'time_label', 'start_label', 'end_label',
            'state', 'ref', 'names'}


def event(eid, hour=9, **extra):
    return {'id': eid, 'title': eid, 'start': f'{DAY}T{hour:02}:00:00',
            'end': f'{DAY}T{hour + 1:02}:00:00', 'calendar_ids': ['kid-cal'],
            'location': 'Test field', **extra}


class DayRangeTests(unittest.TestCase):
    def setUp(self):
        schedule_date = patch('services.day_range.date', wraps=date)
        self.schedule_date = schedule_date.start()
        self.schedule_date.today.return_value = DAY
        self.addCleanup(schedule_date.stop)
        for table in (storage.members_table, storage.member_tokens_table,
                      storage.passengers_table, storage.drivers_table,
                      storage.daily_schedules_table, storage.custom_schedules_table):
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

    def test_driver_only_member_shares_only_drives_to_visible_events(self):
        from services.day_range import HIDDEN_DAY_MESSAGE, member_days

        storage.add_member({'id': 'driver-only', 'name': 'River Example', 'role': 'adult', 'driver_id': 'other'})
        storage.add_member({'id': 'unlinked', 'name': 'Sky Example', 'role': 'adult',
                            'driver_id': 'missing-driver'})
        viewer = {**self.adult, 'scope': {'sees_people': {'kind': 'chosen', 'ids': ['driver-only', 'unlinked']}}}
        storage.set_cached_schedule({'events': [event('shared-drive'),
                                                {**event('unshared-drive'), 'calendar_ids': ['different-cal']},
                                                event('shared-event')],
                                     'assignments': {'shared-drive': 'other', 'unshared-drive': 'other'}})
        day, = member_days('driver-only', DAY, DAY, viewer=viewer)['days']
        self.assertTrue(day['hidden'])
        self.assertEqual([(row['event_id'], row['kind']) for row in day['rows']], [('shared-drive', 'drive')])
        args = {'start_date': str(DAY), 'end_date': str(DAY), 'member_name': 'River Example'}
        result = tools.execute_tool('get_days', args, actor=viewer)
        self.assertEqual((result['status'], result['message'], result['days']), ('error', HIDDEN_DAY_MESSAGE, [day]))
        self.assertEqual(member_days('unlinked', DAY, DAY, viewer=viewer)['days'],
                         [{'date': str(DAY), 'rows': [], 'hidden': True}])

    def test_direct_calendar_without_records_has_an_event_day_and_a_free_day(self):
        storage.add_member({'id': 'jordan', 'name': 'Jordan', 'role': 'adult', 'calendar_ids': ['direct-cal']})
        storage.set_cached_schedule({'events': [{**event('Dentist'), 'calendar_ids': ['direct-cal']}]})
        free_day = str(DAY + timedelta(days=1))
        args = {'start_date': str(DAY), 'end_date': free_day, 'member_name': 'Jordan'}
        result = tools.execute_tool('get_days', args, actor=self.adult)
        self.assertEqual(result['status'], 'success')
        busy, free = result['days']
        self.assertEqual([row['title'] for row in busy['rows']], ['Dentist'])
        self.assertEqual(free, {'date': free_day, 'rows': [], 'count': 0})
        narrowed = {**self.adult, 'scope': {'sees_people': {'kind': 'chosen', 'ids': ['jordan']}}}
        self.assertEqual(tools.execute_tool('get_days', args, actor=narrowed)['status'], 'error')

    def test_member_with_a_direct_calendar_can_read_their_own_free_day(self):
        storage.add_member({'id': 'jordan', 'name': 'Jordan', 'role': 'adult', 'calendar_ids': ['direct-cal']})
        jordan = storage.get_member('jordan')
        result = tools.execute_tool('get_days', {'start_date': str(DAY), 'end_date': str(DAY)}, actor=jordan)
        self.assertEqual(result['status'], 'success')
        self.assertEqual(result['days'], [{'date': str(DAY), 'rows': [], 'count': 0}])

    def test_no_calendar_member_keeps_their_routine_on_a_day_read(self):
        storage.add_member({'id': 'pip', 'name': 'Pip', 'role': 'child'})
        pip = storage.get_member('pip')
        args = {'start_date': str(DAY), 'end_date': str(DAY), 'member_name': 'Pip'}
        with patch.object(storage, 'routines_for_day', return_value=[{'id': 'feed', 'title': 'Feed the cat'}]):
            for viewer in (pip, self.adult):
                with self.subTest(viewer=viewer['id']):
                    result = tools.execute_tool('get_days', args, actor=viewer)
                    self.assertEqual(result['status'], 'success')
                    day, = result['days']
                    self.assertNotIn('hidden', day)
                    self.assertTrue(day['no_calendar'])
                    self.assertEqual([(row['kind'], row['title']) for row in day['rows']],
                                     [('routine', 'Feed the cat')])

    def test_unrestricted_viewer_reads_driver_and_direct_calendars(self):
        from services.day_range import member_days

        storage.add_driver({'id': 'jordan-drive', 'name': 'Jordan', 'color_code': '#000',
                            'calendar_ids': ['driver-cal']})
        storage.add_member({'id': 'jordan', 'name': 'Jordan', 'role': 'adult', 'driver_id': 'jordan-drive'})
        storage.add_member({'id': 'pip', 'name': 'Pip', 'role': 'child', 'calendar_ids': ['direct-cal']})
        storage.add_member({'id': 'avery', 'name': 'Avery', 'role': 'adult'})
        storage.set_cached_schedule({'events': [
            {**event('driver-event'), 'calendar_ids': ['driver-cal']},
            {**event('direct-event'), 'calendar_ids': ['direct-cal']},
        ]})
        for member, eid in (('jordan', 'driver-event'), ('pip', 'direct-event')):
            day, = member_days(member, DAY, DAY, viewer=self.adult)['days']
            self.assertFalse(day.get('hidden'))
            self.assertEqual([row['event_id'] for row in day['rows']], [eid])
        day, = member_days('avery', DAY, DAY, viewer=self.adult)['days']
        self.assertNotIn('hidden', day)
        self.assertTrue(day['no_calendar'])

    def test_shape_kinds_sort_empty_days_and_single_read(self):
        with patch('services.day_range.date', wraps=date) as local_date, \
                patch.object(access, 'cached_schedule', wraps=access.cached_schedule) as read:
            local_date.today.return_value = DAY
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

    def test_family_fold_across_midnight_and_trip_slices(self):
        from services.day_range import family_days
        tomorrow = DAY + timedelta(days=1)
        storage.set_cached_schedule({'events': [
            event('night', start=f'{DAY}T23:00:00', end=f'{tomorrow}T02:00:00'),
            event('midnight', end=f'{tomorrow}T00:00:00'),
            event('trip_slice_0', title='Trip', calendar_ids=[], event_type='background_trip',
                  trip_attendees=[{'name': 'Everyone'}, {'name': 'River Example'}]),
            event('trip_slice_1', title='Trip', start=f'{tomorrow}T00:00:00',
                  end=f'{tomorrow}T23:59:59', event_type='background_trip'),
            event('trip_slice_2', title='Trip', calendar_ids=[], event_type='background_trip', hour=12),
            event('cancel', status='cancelled'), event('suppressed', suppressed=True),
            event('ignored', ignored=True), event('trip-suppressed', trip_suppressed=True),
        ]})
        with patch.object(access, 'cached_schedule', wraps=access.cached_schedule) as read:
            first, second = family_days(DAY, tomorrow, viewer=self.adult)['days']
        read.assert_called_once_with(self.adult)
        self.assertEqual([r['event_id'] for r in first['rows']], ['trip', 'midnight', 'night'])
        self.assertEqual([r['event_id'] for r in second['rows']], ['trip', 'night'])
        trip = first['rows'][0]
        self.assertEqual(trip['names'], ['River'])
        self.assertEqual((trip['start'], trip['end'], trip['start_label'], trip['end_label']),
                         (f'{DAY}T09:00:00', f'{DAY}T13:00:00', '', ''))
        self.assertEqual(second['rows'][1]['end_label'], '2:00 AM')

    def test_family_names_use_audience_and_real_assignments(self):
        from services.day_range import family_days
        storage.update_member('adult', {'passenger_id': None})
        storage.update_member('child', {'name': 'Casey Example'})
        storage.add_driver({'id': 'ghost_pax', 'name': 'Phantom Driver', 'color_code': '#000'})
        storage.set_cached_schedule({
            'events': [event('rule_unrolled_1_pickup', title='Pickup: Lesson', calendar_ids=[]),
                       event('ghost', calendar_ids=[], passengers=['pax']),
                       event('busy-test', title='Busy', event_type='practice', calendar_ids=['kid-cal'])],
            'matched_rules': {'rule': [{'passenger_ids': ['pax']}]},
            'assignments': {'rule_unrolled_1_pickup': 'other', 'ghost': 'ghost_pax'},
        })
        denied = {**self.adult, 'scope': {'overrides': {'schedule.assignment': scope.NONE}}}
        own = {**self.adult, 'scope': {'overrides': {'schedule.assignment': scope.OWN}}}
        for viewer, driving in ((self.adult, ' · Other driving'), (denied, ''), (own, '')):
            rows = {r['event_id']: r for r in family_days(DAY, DAY, viewer=viewer)['days'][0]['rows']}
            self.assertEqual(rows['rule']['title'], 'Lesson')
            self.assertEqual(rows['rule']['names'], ['Casey'])
            self.assertEqual(rows['rule']['meta'], 'Casey' + driving)
            self.assertEqual(rows['ghost']['meta'], 'Casey')
            self.assertEqual((rows['busy-test']['kind'], rows['busy-test']['title'], rows['busy-test']['ref']),
                             ('session', 'Busy', None))

    def test_day_scope_uses_unredacted_rules_and_hides_other_people(self):
        from services.day_range import family_days, member_days
        storage.update_member('adult', {'passenger_id': None, 'name': 'Jordan Example'})
        storage.update_member('child', {'name': 'Robin Example'})
        storage.add_member({'id': 'other-adult', 'name': 'River Example', 'role': 'adult',
                            'passenger_id': 'river-pax', 'driver_id': 'other'})
        storage.passengers_table.insert({'id': 'river-pax', 'calendar_ids': ['river-cal']})
        storage.add_member({'id': 'parent', 'name': 'Avery Example', 'role': 'parent'})
        storage.set_cached_schedule({
            'events': [event('rule', calendar_ids=['river-cal']), event('river', calendar_ids=['river-cal'])],
            'matched_rules': {'rule': [{'passenger_ids': ['pax']}]},
            'assignments': {'rule': 'other'},
        })
        adult = storage.get_member('adult')
        keeping_up = {**adult, 'scope': {'preset': 'keeping_up'}}
        chosen = {**adult, 'scope': {'sees_people': {'kind': 'chosen', 'ids': ['child']}}}
        parent = storage.get_member('parent')
        for viewer in (keeping_up, chosen):
            with self.subTest(scope=viewer['scope']):
                rows = family_days(DAY, DAY, viewer=viewer)['days'][0]['rows']
                self.assertEqual([(r['event_id'], r['names']) for r in rows], [('rule', ['Robin'])])
                self.assertEqual(rows[0]['meta'], 'Robin' if viewer == keeping_up else 'Robin · Other driving')
                child_rows = member_days('child', DAY, DAY, viewer=viewer)['days'][0]['rows']
                self.assertEqual([r['event_id'] for r in child_rows], ['rule'])
                self.assertEqual(child_rows[0]['meta'], '' if viewer == keeping_up else 'Riding with Other driver')
                self.assertEqual(member_days('other-adult', DAY, DAY, viewer=viewer)['days'][0]['rows'], [])
        rows = family_days(DAY, DAY, viewer=parent)['days'][0]['rows']
        self.assertEqual([(r['event_id'], r['names']) for r in rows],
                         [('rule', ['Robin', 'River']), ('river', ['River'])])
        self.assertIn('Other driving', rows[0]['meta'])
        for viewer in (parent, access.HOUSE):
            self.assertEqual(len(member_days('other-adult', DAY, DAY, viewer=viewer)['days'][0]['rows']), 2)

    def test_no_calendar_facet_denies_family_but_preserves_own_day(self):
        from services.day_range import family_days, member_days
        storage.update_member('adult', {'scope': {'overrides': {'calendar.events': scope.NONE}}})
        adult = storage.get_member('adult')
        token = storage.create_member_token('adult')
        url = f'/api/family/days?start={DAY}&end={DAY}'
        with patch.object(storage, 'get_settings', return_value={'auth_enforce': True}):
            response = TestClient(main.app).get(url, headers={'x-member-token': token})
        self.assertEqual(response.status_code, 403, response.text)
        self.assertEqual(auth.resolve_facet('GET', '/api/family/days'), 'calendar.events')
        self.assertEqual(family_days(DAY, DAY, viewer=adult)['days'][0]['rows'], [])
        self.assertEqual(member_days('child', DAY, DAY, viewer=adult)['days'][0]['rows'], [])
        own = member_days('adult', DAY, DAY, viewer=adult)['days'][0]['rows']
        self.assertEqual([r['event_id'] for r in own], ['all-day', 'drive', 'ride', 'event'])

    def test_past_routes_and_tool_read_one_range_without_solving_or_saving(self):
        today = date.today()
        self.schedule_date.today.return_value = today
        yesterday = today - timedelta(days=1)
        earlier = yesterday - timedelta(days=1)

        def on(day, eid, hour=9, **extra):
            return event(eid, start=f'{day}T{hour:02}:00:00', end=f'{day}T{hour+1:02}:00:00', **extra)

        project_id = storage.add_project({'title': 'Moon garden', 'audience': 'private',
                                          'owner_member_id': 'child', 'shared_with': ['child']})
        program_id = storage.add_program({'title': 'Moon garden rehearsal', 'member_id': 'child',
                                          'state': 'active', 'project_id': project_id})
        storage.set_cached_schedule({'events': [on(today, 'today')]})
        storage.save_custom_schedule(str(earlier), str(yesterday), {'events': [on(yesterday, 'lesson'),
            on(yesterday, 'private-practice', 10, title='Moon garden rehearsal', event_type='practice',
               practice={'program_id': program_id, 'member_id': 'child'})]}, '')
        token = storage.create_member_token('adult')
        headers = {'x-member-token': token}
        client = TestClient(main.app)
        with patch.object(storage, 'get_settings', return_value={'auth_enforce': True}), \
                patch.object(main, 'refresh_schedule_logic') as solve, \
                patch.object(main, 'trigger_background_refresh') as refresh, \
                patch.object(storage, 'save_custom_schedule') as save, \
                patch.object(storage, 'get_custom_schedule', wraps=storage.get_custom_schedule) as load:
            for path in ('/api/members/adult/days', '/api/family/days'):
                with self.subTest(path=path):
                    response = client.get(f'{path}?start={earlier}&end={today}', headers=headers)
                    self.assertEqual(response.status_code, 200, response.text)
                    first, second, third = response.json()['days']
                    self.assertEqual(first, {'date': str(earlier), 'rows': []})
                    self.assertIn('lesson', [r['event_id'] for r in second['rows']])
                    self.assertNotIn('Moon garden rehearsal', response.text)
                    if path == '/api/family/days':
                        self.assertIn('Busy', [r['title'] for r in second['rows']])
                    self.assertEqual([r['event_id'] for r in third['rows']], ['today'])
                    self.assertTrue(all('unavailable' not in day for day in (first, second, third)))

            result = tools.execute_tool('get_days', {'start_date': str(earlier), 'end_date': str(today)}, actor=self.adult)
            self.assertEqual([day['count'] for day in result['days']], [0, 1, 1])
            self.assertEqual(result['days'][1]['rows'][0]['event_id'], 'lesson')
            self.assertEqual([call.args for call in load.call_args_list], [(str(earlier), str(yesterday))] * 3)
            solve.assert_not_called()
            refresh.assert_not_called()
            save.assert_not_called()
        self.assertEqual([row['id'] for row in storage.get_cached_schedule()['events']], ['today'])

    def test_past_day_prefers_storage_even_with_an_ongoing_event_in_the_cache(self):
        from services.day_range import family_days, member_days
        today = date.today()
        self.schedule_date.today.return_value = today
        yesterday, tomorrow = today - timedelta(days=1), today + timedelta(days=1)
        camp = event('camp', title='Harbor art camp', calendar_ids=['adult-cal'],
                     start=f'{yesterday}T08:00:00', end=f'{tomorrow}T18:00:00')
        game = event('game', title='Juniper game',
                     start=f'{yesterday}T16:00:00', end=f'{yesterday}T17:00:00')
        storage.set_cached_schedule({'events': [camp]})
        storage.save_cached_daily_schedule(str(yesterday), {'events': [camp, game]}, '')
        viewer = {**self.adult, 'scope': {'sees_people': 'everyone'}}
        with patch.object(main, 'refresh_schedule_logic') as solve, \
                patch.object(access, 'cached_schedule', wraps=access.cached_schedule) as rolling, \
                patch.object(storage, 'set_cached_schedule') as save_rolling, \
                patch.object(storage, 'save_custom_schedule') as save_custom:
            member = member_days('child', yesterday, yesterday, viewer=viewer)['days'][0]
            family = family_days(yesterday, yesterday, viewer=viewer)['days'][0]
            self.assertEqual([row['event_id'] for row in member['rows']], ['game'])
            self.assertEqual([row['event_id'] for row in family['rows']], ['camp', 'game'])
            self.assertNotIn('unavailable', member)
            self.assertNotIn('unavailable', family)
            solve.assert_not_called()
            rolling.assert_not_called()
            save_rolling.assert_not_called()
            save_custom.assert_not_called()

    def test_missing_past_day_uses_cache_rows_without_claiming_complete_coverage(self):
        from services.day_range import family_days, member_days
        today = date.today()
        self.schedule_date.today.return_value = today
        yesterday, tomorrow = today - timedelta(days=1), today + timedelta(days=1)
        storage.set_cached_schedule({'events': [
            event('camp', start=f'{yesterday}T08:00:00', end=f'{tomorrow}T18:00:00')]})
        for day in (member_days('child', yesterday, yesterday, viewer=self.child)['days'][0],
                    family_days(yesterday, yesterday, viewer=self.adult)['days'][0]):
            self.assertEqual([row['event_id'] for row in day['rows']], ['camp'])
            self.assertTrue(day.get('unavailable'))

    def test_hidden_person_is_distinct_from_a_visible_person_with_a_free_day(self):
        from services.day_range import family_days, member_days
        today = date.today()
        self.schedule_date.today.return_value = today
        tomorrow = today + timedelta(days=1)
        storage.add_member({'id': 'other-adult', 'name': 'River Example', 'role': 'adult',
                            'passenger_id': 'river-pax'})
        storage.passengers_table.insert({'id': 'river-pax', 'calendar_ids': ['river-cal']})
        storage.add_member({'id': 'driver-only', 'name': 'Sky Example', 'role': 'adult',
                            'driver_id': 'sky-driver'})
        storage.add_driver({'id': 'sky-driver', 'name': 'Sky Example', 'color_code': '#000',
                            'calendar_ids': ['sky-cal']})
        storage.set_cached_schedule({'events': [
            event('recital', start=f'{today}T09:00:00', calendar_ids=['river-cal']),
            event('workshop', start=f'{today}T10:00:00', calendar_ids=['sky-cal'])]})
        cases = (
            ({'preset': 'keeping_up'}, 'other-adult', 'River Example'),
            ({'overrides': {'calendar.events': scope.NONE}}, 'child', 'Test child'),
            ({'sees_people': {'kind': 'chosen', 'ids': ['driver-only']}}, 'driver-only', 'Sky Example'),
        )
        for scope_settings, member_id, name in cases:
            with self.subTest(member=name):
                viewer = {**self.adult, 'scope': scope_settings}
                days = member_days(member_id, today, tomorrow, viewer=viewer)['days']
                self.assertEqual(days, [{'date': str(day), 'rows': [], 'hidden': True}
                                        for day in (today, tomorrow)])
                own = member_days('adult', today, today, viewer=viewer)['days'][0]
                self.assertNotIn('hidden', own)
                self.assertEqual(family_days(today, today, viewer=viewer)['days'][0],
                                 {'date': str(today), 'rows': []})
                args = {'start_date': str(today), 'end_date': str(tomorrow), 'member_name': name}
                result = tools.execute_tool('get_days', args, actor=viewer)
                self.assertEqual(result, {'status': 'error', 'message': "That person's day isn't shared with you."})
                results = {'get_days:' + json.dumps(args): result}
                self.assertIsNone(attached_cards.from_results(results, viewer))
                model_card = app_cards.message_card('day', {'date': str(today)})
                self.assertIsNone(attached_cards.settle_day_card(model_card, results, viewer))

        viewer = {**self.adult, 'scope': {'preset': 'keeping_up'}}
        result = tools.execute_tool('get_days', {'start_date': str(today), 'end_date': str(today),
                                                'member_name': 'Test child'}, actor=viewer)
        self.assertEqual(result['status'], 'success')
        self.assertEqual(result['days'], [{'date': str(today), 'rows': [], 'count': 0}])

    def test_rolling_window_marks_only_out_of_range_days_unavailable(self):
        from services.day_range import family_days, member_days
        today = date.today()
        self.schedule_date.today.return_value = today
        last, outside = today + timedelta(days=2), today + timedelta(days=3)
        storage.set_cached_schedule({'events': []})
        with patch.object(storage, 'get_settings', return_value={'days_to_build': 3}):
            expected = [{'date': str(last), 'rows': []},
                        {'date': str(outside), 'rows': [], 'unavailable': True}]
            self.assertEqual(member_days('adult', last, outside, viewer=self.adult)['days'], expected)
            self.assertEqual(family_days(last, outside, viewer=self.adult)['days'], expected)

    def test_missing_past_day_is_unavailable_but_loaded_neighbors_stay_normal(self):
        today = date.today()
        self.schedule_date.today.return_value = today
        yesterday = today - timedelta(days=1)
        earlier = yesterday - timedelta(days=1)
        storage.set_cached_schedule({'events': [event('today', start=f'{today}T09:00:00', end=f'{today}T10:00:00')]})
        storage.save_cached_daily_schedule(str(yesterday), {'events': []}, '')
        get_daily = storage.get_cached_daily_schedule

        def read_daily(day):
            if day == str(earlier):
                raise OSError('The stored day cannot be read')
            return get_daily(day)

        token = storage.create_member_token('adult')
        client = TestClient(main.app)
        with patch.object(storage, 'get_settings', return_value={'auth_enforce': True}), \
                patch.object(storage, 'get_cached_daily_schedule', side_effect=read_daily), \
                patch.object(main, 'refresh_schedule_logic') as solve, \
                patch.object(storage, 'save_custom_schedule') as save:
            for path in ('/api/members/adult/days', '/api/family/days'):
                response = client.get(f'{path}?start={earlier}&end={today}', headers={'x-member-token': token})
                self.assertEqual(response.status_code, 200, response.text)
                first, second, third = response.json()['days']
                self.assertEqual(first, {'date': str(earlier), 'rows': [], 'unavailable': True})
                self.assertEqual(second, {'date': str(yesterday), 'rows': []})
                self.assertNotIn('unavailable', third)
            result = tools.execute_tool('get_days', {'start_date': str(earlier), 'end_date': str(today)}, actor=self.adult)
            self.assertEqual(result['days'][0], {'date': str(earlier), 'rows': [], 'unavailable': True})
            self.assertIn(str(earlier), result['message'])
            self.assertIn('unavailable', result['message'].lower())
            self.assertNotIn('unavailable', result['days'][1])
            solve.assert_not_called()
            save.assert_not_called()

    def test_projected_busy_session_has_no_program_reference(self):
        from services.day_range import member_days
        window = {'id': 'busy-neutral', 'title': 'Busy', 'date': str(DAY), 'member_id': 'child',
                  'time_start': '14:00', 'time_end': '14:30'}
        with patch('services.programs.practice_windows', return_value=[window]) as practice, \
                patch.object(storage, 'get_program', side_effect=AssertionError('private program re-read')):
            rows = member_days('child', DAY, DAY, viewer=self.adult)['days'][0]['rows']
        practice.assert_called_once_with(DAY, DAY, 'child', viewer=self.adult)
        row = next(r for r in rows if r['kind'] == 'session')
        self.assertEqual((row['title'], row['meta'], row['event_id'], row['ref']), ('Busy', '', 'busy-neutral', None))

    def test_school_tasks_need_the_facet_and_an_identified_viewer(self):
        from services.day_range import member_days
        denied = {**self.child, 'scope': {'overrides': {'lists.kid_tasks': scope.NONE}}}
        with patch.object(storage, 'get_kid_tasks') as tasks, \
                patch('services.programs.practice_windows', return_value=[]) as practice, \
                patch.object(storage, 'routines_for_day', return_value=[]) as routines:
            for viewer in ({'role': 'adult'}, {'id': 'child', 'role': 'adult', 'house': True}, denied):
                rows = member_days('child', DAY, DAY, viewer=viewer)['days'][0]['rows']
                self.assertFalse(any(r['kind'] in ('session', 'routine', 'task') for r in rows))
            tasks.assert_not_called()
            practice.assert_called_once_with(DAY, DAY, 'child', viewer=denied)
            routines.assert_called_once_with('child', str(DAY))

    def test_routines_need_all_or_own_reach(self):
        from services.day_range import member_days
        storage.add_member({'id': 'helper', 'name': 'Sage Example', 'role': 'helper'})
        helper = storage.get_member('helper')
        denied = {**self.adult, 'scope': {'overrides': {'routines': scope.NONE}}}
        own = {**self.adult, 'scope': {'overrides': {'routines': scope.OWN}}}
        with patch.object(storage, 'routines_for_day', return_value=[{'id': 'r', 'title': 'Stretch'}]) as read:
            for viewer, member_id in ((denied, 'child'), (helper, 'helper'), (own, 'child')):
                with self.subTest(viewer=viewer['id'], target=member_id):
                    rows = member_days(member_id, DAY, DAY, viewer=viewer)['days'][0]['rows']
                    self.assertFalse(any(r['kind'] == 'routine' for r in rows))
            read.assert_not_called()
            for viewer, member_id in ((own, 'adult'), (self.adult, 'child')):
                rows = member_days(member_id, DAY, DAY, viewer=viewer)['days'][0]['rows']
                self.assertTrue(any(r['kind'] == 'routine' for r in rows))

    def test_calendar_all_day_and_missing_end_labels(self):
        storage.set_cached_schedule({'events': [event('all-day', all_day=True), event('no-end', end=None)]})
        rows = tools.get_calendar_events(str(DAY), str(DAY))['events']
        self.assertEqual([(r['start_label'], r['end_label']) for r in rows], [('', ''), ('9:00 AM', '')])

    def test_calendar_listing_and_family_days_skip_hidden_event_states(self):
        from services.day_range import family_days

        flags = [{'ignored': True}, {'suppressed': True}, {'trip_suppressed': True},
                 {'cancelled': True}, {'canceled': True}, {'status': 'cancelled'}]
        storage.set_cached_schedule({'events': [
            event('demo-visible', title='Demo swim'),
            event('demo-soccer', title='Soccer - practice'),
            event('demo-substring', title='Soccer practices'),
            *(event(f'demo-hidden-{n}', title=f'Demo practice {n}', **state)
              for n, state in enumerate(flags)),
        ]})
        rows = tools.get_calendar_events(str(DAY), str(DAY))['events']
        self.assertCountEqual([row['title'] for row in rows], ['Demo swim', 'Soccer - practice', 'Soccer practices'])
        family = family_days(DAY, DAY, viewer=self.adult)['days'][0]['rows']
        self.assertCountEqual([row['title'] for row in family], ['Demo swim', 'Soccer - practice', 'Soccer practices'])
        match = tools.handle_get_calendar_events({
            'start_date': str(DAY), 'end_date': str(DAY), 'title': 'practice 0'})
        self.assertEqual([(row['title'], row['state']) for row in match['events']],
                         [('Demo practice 0', 'ignored')])
        for title in ('soccer practice', 'PRACTICE, Soccer!'):
            with self.subTest(title=title):
                match = tools.handle_get_calendar_events({
                    'start_date': str(DAY), 'end_date': str(DAY), 'title': title})
                self.assertEqual([row['title'] for row in match['events']], ['Soccer - practice'])

    def test_calendar_title_search_handles_symbols_and_unicode(self):
        storage.set_cached_schedule({'events': [
            event('demo-party', title='Demo party 🎂', ignored=True),
            event('demo-school', title='学校行事'),
            event('demo-cafe', title='Demo café'),
            event('demo-cafe-decomposed', title='Cafe\u0301 demo'),
            event('demo-swim', title='Demo swim'),
        ]})
        cases = {
            '!!!': [],
            '🎂': ['Demo party 🎂'],
            '学校': ['学校行事'],
            'cafe\u0301': ['Demo café', 'Cafe\u0301 demo'],
            'café': ['Demo café', 'Cafe\u0301 demo'],
        }
        for title, expected in cases.items():
            with self.subTest(title=title):
                match = tools.handle_get_calendar_events({
                    'start_date': str(DAY), 'end_date': str(DAY), 'title': title})
                self.assertCountEqual([row['title'] for row in match['events']], expected)

    def test_own_phone_can_speak_extra_rows_but_house_and_other_phone_cannot(self):
        storage.set_cached_schedule({'events': []})
        window = {'program_id': 'program', 'title': 'Practice', 'date': str(DAY), 'member_id': 'child',
                  'time_start': '14:00', 'time_end': '14:30'}
        with patch('services.programs.practice_windows', return_value=[window]), \
                patch.object(storage, 'routines_for_day', return_value=[{'id': 'r', 'title': 'Stretch'}]), \
                patch.object(storage, 'get_kid_tasks', return_value=[{'id': 't', 'title': 'Read', 'due_date': str(DAY)}]):
            result = tools.execute_tool('get_days', {'start_date': str(DAY), 'end_date': str(DAY)}, actor=self.child)
        rows = result['days'][0]['rows']
        self.assertEqual({row['kind'] for row in rows}, {'session', 'routine', 'task'})
        for row in rows:
            with self.subTest(kind=row['kind']):
                read = {**result, 'days': [{'rows': [row]}]}
                self.assertFalse(voice_tools.row_checks_after('get_days', read))
                own = app_voice.Turn('test', self.child, '', {}, tools=['get_days'])
                own.tool_result(read)
                self.assertTrue(own.speech_safe)
                other = app_voice.Turn('test', self.adult, '', {}, tools=['get_days'])
                other.tool_result(read)
                self.assertFalse(other.speech_safe)

    def test_family_route_requires_a_signed_in_adult_under_enforcement(self):
        url = f'/api/family/days?start={DAY}&end={DAY}'
        adult_token = storage.create_member_token('adult')
        child_token = storage.create_member_token('child')
        client = TestClient(main.app)
        with patch.object(storage, 'get_settings', return_value={'auth_enforce': True}):
            self.assertIn(client.get(url).status_code, (401, 403))
            self.assertEqual(client.get(url, headers={'x-member-token': child_token}).status_code, 403)
            response = client.get(url, headers={'x-member-token': adult_token})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()['scope'], 'family')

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
        with patch('services.day_range.date', wraps=date) as local_date, \
                patch.object(access, 'cached_schedule', return_value={'events': []}) as read, \
                patch.object(storage, 'get_cached_schedule', side_effect=AssertionError('unfiltered read')) as raw:
            local_date.today.return_value = DAY
            result = self.read(viewer=self.adult)
        read.assert_called_once_with(self.adult)
        raw.assert_not_called()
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
        with patch('services.day_range.date', wraps=date) as local_date:
            local_date.today.return_value = DAY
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
