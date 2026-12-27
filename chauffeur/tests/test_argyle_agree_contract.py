"""Contracts that keep Argyle's words and its cards on the same facts.

Plan: docs/design/argyle-joy-and-character-plan.md (piece 1).
Run from chauffeur/: python tests/test_argyle_agree_contract.py
"""
import json
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from harness import check  # noqa: F401 (isolates storage under TEMP)
from fastapi.testclient import TestClient

import main
from services import access, agent_tools_v2 as tools, app_cards, attached_cards, storage

DAY = date(2026, 12, 14)
ROW_KEYS = {'kind', 'start', 'end', 'all_day', 'title', 'place', 'meta', 'event_id', 'leg_id',
            'time_label', 'start_label', 'end_label', 'state', 'ref', 'names'}
WINDOW = {'program_id': 'prog', 'member_id': 'adult', 'title': 'Learn guitar', 'date': str(DAY),
          'time_start': '21:00', 'time_end': '21:30', 'unit_title': 'Open chords', 'logged': False}


def event(eid, hour=9, **extra):
    return {'id': eid, 'title': eid, 'start': f'{DAY}T{hour:02}:00:00', 'end': f'{DAY}T{hour + 1:02}:00:00',
            'calendar_ids': ['kid-cal'], 'location': 'Test field', **extra}


class Base(unittest.TestCase):
    def setUp(self):
        schedule_date = patch('services.day_range.date', wraps=date)
        schedule_date.start().today.return_value = DAY
        self.addCleanup(schedule_date.stop)
        for table in (storage.members_table, storage.passengers_table, storage.drivers_table,
                      storage.routines_table, storage.kid_tasks_table):
            table.truncate()
        storage.add_member({'id': 'adult', 'name': 'Avery Test', 'role': 'adult', 'driver_id': 'driver'})
        storage.add_member({'id': 'child', 'name': 'Casey Test', 'role': 'child', 'passenger_id': 'pax'})
        storage.add_driver({'id': 'driver', 'name': 'Avery Test', 'color_code': '#000', 'calendar_ids': ['adult-cal']})
        storage.passengers_table.insert({'id': 'pax', 'name': 'Casey Test', 'calendar_ids': ['kid-cal']})
        self.adult, self.child = storage.get_member('adult'), storage.get_member('child')
        storage.set_cached_schedule({'events': [event('lesson', 10)], 'assignments': {'lesson': 'driver'}})
        p = patch('services.programs.practice_windows', side_effect=self.windows)
        p.start(); self.addCleanup(p.stop)

    def windows(self, start, end, member_id=None, *, viewer=None):
        return [dict(WINDOW)] if member_id in (None, 'adult') and str(start) <= WINDOW['date'] <= str(end) else []

    def rows(self, member='adult', days=1, viewer=None):
        from services.day_range import member_days
        return member_days(member, DAY, DAY + timedelta(days=days - 1), viewer=viewer)['days'][0]['rows']


class MemberDays(Base):
    def test_own_day_has_drive_and_session_with_labels(self):
        rows = self.rows(viewer=self.adult)
        self.assertEqual([r['kind'] for r in rows], ['drive', 'session'])
        for row in rows:
            self.assertEqual(set(row), ROW_KEYS)
            self.assertEqual(row['names'], [])
        self.assertEqual((rows[0]['start_label'], rows[0]['end_label'], rows[0]['ref']), ('10:00 AM', '11:00 AM', None))
        session = rows[1]
        self.assertEqual((session['title'], session['meta'], session['start'], session['end']),
                         ('Learn guitar', 'Open chords', f'{DAY}T21:00:00', f'{DAY}T21:30:00'))
        self.assertEqual((session['start_label'], session['state'], session['ref']),
                         ('9:00 PM', '', {'type': 'program', 'id': 'prog'}))

    def test_routines_on_one_day_only(self):
        items = [{'id': 'r1', 'title': 'Stretch', 'time_of_day': '07:30', 'checked': True},
                 {'id': 'r2', 'title': 'Read', 'time_of_day': None, 'checked': False}]
        with patch.object(storage, 'routines_for_day', return_value=items):
            one = [r for r in self.rows(viewer=self.adult) if r['kind'] == 'routine']
            week = [r for r in self.rows(days=7, viewer=self.adult) if r['kind'] == 'routine']
        self.assertEqual([(r['title'], r['all_day'], r['start_label'], r['state'], r['ref']) for r in one],
                         [('Read', True, '', '', {'type': 'routine', 'id': 'r2'}),
                          ('Stretch', False, '7:30 AM', 'done', {'type': 'routine', 'id': 'r1'})])
        self.assertEqual(week, [])

    def test_child_task_due_that_day(self):
        tasks = [{'id': 't1', 'member_id': 'child', 'title': 'Maths sheet', 'due_date': str(DAY)},
                 {'id': 't2', 'member_id': 'child', 'title': 'Later', 'due_date': str(DAY + timedelta(days=1))}]
        with patch.object(storage, 'get_kid_tasks', return_value=tasks):
            rows = [r for r in self.rows('child', viewer=self.child) if r['kind'] == 'task']
        self.assertEqual([(r['title'], r['all_day'], r['ref']) for r in rows],
                         [('Maths sheet', True, {'type': 'task', 'id': 't1'})])

    def test_house_viewer_gains_nothing_to_say_aloud(self):
        for viewer in (None, access.HOUSE):
            self.assertEqual([r['kind'] for r in self.rows(viewer=viewer)], ['drive'])

    def test_tool_and_route_return_the_same_rows(self):
        result = tools.execute_tool('get_days', {'start_date': str(DAY), 'end_date': str(DAY)}, actor=self.adult)
        self.assertEqual(result['status'], 'success', result)
        self.assertEqual(result['days'][0]['rows'], self.rows(viewer=self.adult))


class FamilyDays(Base):
    def family(self, **kwargs):
        from services.day_range import family_days
        return family_days(DAY, DAY + timedelta(days=6), **kwargs)

    def test_one_named_row_per_event(self):
        storage.set_cached_schedule({'events': [event('lesson', 10), event('lesson_dropoff', 9, title='Dropoff: lesson'),
                                                event('lesson_pickup', 11, title='Pickup: lesson'),
                                                event('meeting', 13, calendar_ids=['adult-cal']),
                                                event('gone', ignored=True)],
                                     'assignments': {'lesson_dropoff': 'driver', 'lesson_pickup': 'driver'}})
        result = self.family(viewer=self.adult)
        self.assertEqual((result['scope'], len(result['days'])), ('family', 7))
        rows = result['days'][0]['rows']
        for row in rows:
            self.assertEqual(set(row), ROW_KEYS)
        self.assertEqual([(r['kind'], r['title'], r['event_id'], r['names']) for r in rows],
                         [('event', 'lesson', 'lesson', ['Casey']), ('event', 'meeting', 'meeting', ['Avery'])])
        self.assertEqual((rows[0]['start'], rows[0]['end']), (f'{DAY}T09:00:00', f'{DAY}T12:00:00'))
        self.assertEqual(rows[0]['meta'], 'Casey · Avery driving')

    def test_route_validation_and_audience(self):
        client = TestClient(main.app)
        url = f'/api/family/days?start={DAY}&end={DAY + timedelta(days=6)}'
        with patch.object(main, '_acting_id', return_value='adult'):
            response = client.get(url)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()['scope'], 'family')
            self.assertEqual(client.get('/api/family/days?start=20261214&end=x').status_code, 400)
        with patch.object(main, '_acting_id', return_value='child'):
            self.assertEqual(client.get(url).status_code, 403)

    def test_range_titles(self):
        end = str(DAY + timedelta(days=6))
        self.assertEqual(app_cards.message_card('day', {'date': str(DAY), 'through': end})['title'], 'Your week')
        self.assertEqual(app_cards.message_card('day', {'date': str(DAY), 'through': end, 'scope': 'family'})['title'],
                         'Family week')


class Words(Base):
    def test_calendar_rows_carry_twelve_hour_labels(self):
        row = tools.execute_tool('get_calendar_events', {'start_date': str(DAY), 'end_date': str(DAY)},
                                 actor=self.adult)['events'][0]
        self.assertEqual((row['start_label'], row['end_label']), ('10:00 AM', '11:00 AM'))

    def test_chores_summary(self):
        def chores(*states):
            return [{'id': str(i), 'title': 'Test', 'state': s, 'claimed_by': 'child'} for i, s in enumerate(states)]
        for states, words in ((('open',) * 22 + ('done',) * 3, '22 chores open, 3 waiting for a check.'),
                              (('open',), '1 chore open.'),
                              (('open', 'claimed', 'done'), '1 chore open, 1 claimed, 1 waiting for a check.'),
                              (('claimed', 'claimed', 'done'), '2 chores claimed, 1 waiting for a check.')):
            with self.subTest(states=states), patch.object(storage, 'get_offered_chores', return_value=chores(*states)):
                result = tools.list_chores()
                self.assertEqual(result['summary'], words)
                self.assertNotEqual(result['message'], words)

    def test_places_speak_miles_and_a_short_address(self):
        found = [{'name': 'Invented Pizza', 'distance_meters': 1250, 'lat': 1.0, 'lon': 2.0,
                  'address': 'Invented Pizza, 1234, Test Farm Road, Exampleton, Sample County, Kansas, 00000, United States'},
                 {'name': 'Invented Pizza', 'distance_meters': 0, 'address': '9 Sample St, Sampleville, Kansas 00000, United States'}]
        with patch('services.maps.search_places', return_value=found), patch('services.maps.get_home_location', return_value=''):
            rows = tools.handle_search_places({'query': 'pizza'})['results']
        self.assertTrue(all('distance_meters' not in r for r in rows))
        self.assertEqual([(r['distance'], r['short_address']) for r in rows],
                         [('0.8 mi', '1234 Test Farm Road, Exampleton'), ('', '9 Sample St, Sampleville')])
        self.assertEqual(rows[0]['lat'], 1.0)


class CardChoice(Base):
    def read(self, args, events, ask, reply=None):
        results = {'get_calendar_events:' + json.dumps(args): {'status': 'success', 'events': events}}
        return attached_cards.from_results(results, self.adult, ask=ask, reply=reply)

    def setUp(self):
        super().setUp()
        self.day = {'start_date': str(DAY), 'end_date': str(DAY)}
        self.one = [{'id': 'lesson', 'title': '📌 lesson'}]

    def test_drive_asks(self):
        for ask in ('Who is going to drive to the game Friday?', "Who's driving today?", 'Who drives Casey on Monday?',
                    'When do I leave?', 'Show my drives Friday', 'Who can drive to practice?',
                    'Am I driving today?', 'Is Robin driving Friday?', 'Do I need to drive anyone tomorrow?',
                    'How many drives today?', 'What drives do I have today?', 'Is anyone driving Robin today?',
                    'Do I drive today?', 'Does Robin drive Friday?', 'Do I have to drive Casey today?'):
            with self.subTest(ask=ask):
                self.assertTrue(attached_cards._is_drive_ask(ask))
        for ask in ('Drive me to the airport', 'Navigate to the game', 'Is there a drive-through nearby?',
                    'Find a drive thru', 'Book a test drive Saturday', 'Is it on Google Drive?', 'My hard drive is full',
                    'Who is shovelling the driveway?', 'Drive to the store', "What's on today?",
                    'Is the Google Drive link working?', 'Do I need to drive to a drive-through?',
                    'Is there a driving range nearby?', 'Is the driving lesson on Friday?'):
            with self.subTest(ask=ask):
                self.assertFalse(attached_cards._is_drive_ask(ask))

    def test_whole_day_ask_with_one_event_is_the_family_day(self):
        for ask in ("What's on today?", 'What does today look like?', "What's happening Monday?"):
            with self.subTest(ask=ask):
                card = self.read(self.day, self.one, ask, 'Today has one event: lesson.')
                self.assertEqual((card['card'], card['params'].get('scope')), ('day', 'family'))

    def test_one_event_card_needs_the_reply_to_name_it(self):
        ask = 'When is the lesson?'
        self.assertEqual(self.read(self.day, self.one, ask, 'The lesson is at 10:00 AM.')['parts'][0]['type'], 'event')
        self.assertIsNone(self.read(self.day, self.one, 'Navigate to the academy event',
                                    "I couldn't find an academy event today."))

    def test_short_reply_keeps_named_event_unless_lookup_failed(self):
        lesson = [{'id': 'lesson', 'title': 'Piano lesson'}]
        for ask, reply in (('When is the piano lesson?', "It's at 9:00 AM."),
                           ('Who is driving to the piano lesson?', 'Robin is driving at 9:00 AM.')):
            with self.subTest(ask=ask):
                card = self.read(self.day, lesson, ask, reply)
                self.assertEqual((card['kind'], card['parts'][0]['type']), ('built_card', 'event'))
        for reply in ("I couldn't find the piano lesson.", "I couldn’t look up your schedule.",
                      'I found nothing on your calendar.', 'There is no piano lesson today.',
                      'There are no events today.', 'No piano lesson was found.',
                      "I can't check the calendar right now."):
            with self.subTest(reply=reply):
                self.assertIsNone(self.read(self.day, lesson, 'When is the piano lesson?', reply))
        reply = 'The piano lesson starts at 9:00 AM. There is nothing scheduled after it.'
        self.assertEqual(self.read(self.day, lesson, 'When is the piano lesson?', reply)['parts'][0]['type'], 'event')

    def test_someone_elses_single_drive_gets_the_event(self):
        card = self.read({**self.day, 'member_name': 'Casey'}, self.one, 'Who drives Casey to the lesson?',
                         'Avery drives Casey to the lesson.')
        self.assertEqual((card['kind'], card['parts'][0]['type']), ('built_card', 'event'))

    def test_event_lookup_failure_depends_on_what_was_missing(self):
        lesson = [{'id': 'lesson', 'title': 'Piano lesson'}]
        replies = (
            ("Piano lesson is at 9 AM. I couldn't find a driver for it yet.", True),
            ("Piano lesson is at 9 AM, but I can't see who is driving.", True),
            ("Piano lesson is at 9 AM. I couldn't find an address for it.", True),
            ("Piano lesson is at 9 AM. No driver is known yet.", True),
            ("Piano lesson is at 9 AM. I don't know who is driving.", True),
            ("I don't see a piano lesson this week.", False),
            ("You don't have a piano lesson today.", False),
            ("I couldn't find a driver for the piano lesson.", True),
            ("I couldn't find anything on the driver yet.", True),
            ("I don't have the piano lesson's address yet.", True),
            ("I can't find it today.", False),
            ("I don't have any events today.", False),
            ("I don't see anything scheduled.", False),
        )
        for reply, has_card in replies:
            with self.subTest(reply=reply):
                card = self.read(self.day, lesson, 'When is the piano lesson?', reply)
                if has_card:
                    self.assertEqual(card['parts'][0]['type'], 'event')
                else:
                    self.assertIsNone(card)
        for ask, kind in (("What's on today?", 'day'), ("Who's driving today?", 'plan_day')):
            with self.subTest(ask=ask):
                card = self.read(self.day, lesson, ask, "I couldn't find a driver for the piano lesson.")
                self.assertEqual(card['card'], kind)

    def test_a_failed_search_never_shows_another_event(self):
        for title, ask, reply in (
                ('Swim lesson', 'When is the piano lesson?', "I couldn't find a piano lesson this week."),
                ('Baseball practice', 'When is soccer practice?', "I couldn't find soccer practice on the calendar."),
                ('Piano lesson', 'When is the piano lesson?', "I couldn't find that event."),
                ('Piano lesson', 'When is the piano lesson?', "I couldn't find any piano lesson this week."),
                ('Piano lesson', 'When is the piano lesson?', "I couldn't find any events matching that.")):
            with self.subTest(title=title, reply=reply):
                self.assertIsNone(self.read(self.day, [{'id': 'lesson', 'title': title}], ask, reply))

    def test_missing_driver_pronoun_keeps_the_event(self):
        for reply in ("Your piano lesson is Friday at Elm Hall. I looked for a driver but couldn't find it.",
                      "Your piano lesson is Friday. You don't have anything on Thursday."):
            with self.subTest(reply=reply):
                card = self.read(self.day, [{'id': 'lesson', 'title': 'Piano lesson'}], 'When is the piano lesson?', reply)
                self.assertEqual(card['parts'][0]['type'], 'event')

    def test_a_toy_drive_is_not_a_drive_ask(self):
        for ask in ('Does the toy drive start Friday?', 'Do I have a food drive on Friday?'):
            with self.subTest(ask=ask):
                self.assertFalse(attached_cards._is_drive_ask(ask))

    def test_my_day_never_keeps_the_family_scope(self):
        family = app_cards.message_card('day', {'date': 'today', 'scope': 'family'})
        own = {'get_days:' + json.dumps({'start_date': 'today', 'end_date': 'today'}): {'status': 'success', 'days': []}}
        settled = attached_cards.settle_day_card(family, own, self.adult)
        self.assertEqual((settled['params'], settled['title']), ({'date': 'today'}, 'Your day'))
        both = {**own, 'get_calendar_events:' + json.dumps(self.day): {'status': 'success', 'events': []}}
        self.assertEqual(attached_cards.settle_day_card(family, both, self.adult), family)
        self.assertIsNone(attached_cards.settle_day_card(None, own, self.adult))


if __name__ == '__main__':
    unittest.main()
