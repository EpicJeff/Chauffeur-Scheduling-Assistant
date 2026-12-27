"""Run the real router with a stubbed model and invented read results."""
import unittest
import datetime
import json
from unittest.mock import patch
from contextlib import ExitStack
from harness import check  # noqa: F401
from services import agent_router as router, agent_tools_v2 as tools, attached_cards, storage
from services.app_cards import message_card
from services.day_range import HIDDEN_DAY_MESSAGE

LONG_EVENT_ID = ('0123456789abcdef' * 4
                 + '@group.calendar.google.com::abcdefghij0123456789klmnop_20261209T220000Z')


class AttachedCardTests(unittest.TestCase):
    def setUp(self):
        storage.members_table.truncate()
        storage.add_member({'id': 'card-reader', 'name': 'Test adult', 'role': 'adult'})
        self.actor = storage.get_member('card-reader')
        self.event = {'id': 'event-one', 'title': 'Swimming', 'start': '2026-12-10T17:00:00',
                      'end': '2026-12-10T18:00:00', 'location': 'Pool'}
        zone = patch('services.tz.zone_name', return_value='America/New_York')
        zone.start()
        self.addCleanup(zone.stop)
        p = patch.object(storage, 'get_cached_schedule', return_value={'events': [self.event]})
        p.start(); self.addCleanup(p.stop)

    def test_hidden_day_read_clears_only_a_day_card(self):
        results = {'get_days:{}': {'status': 'error', 'message': HIDDEN_DAY_MESSAGE}}
        self.assertIsNone(attached_cards.settle_day_card(message_card('day'), results, self.actor))
        for card in (message_card('meal'), message_card('fun'), message_card('chores')):
            self.assertEqual(attached_cards.settle_day_card(card, results, self.actor), card)

    def test_driving_to_a_collection_drive_is_still_a_drive_ask(self):
        self.assertTrue(attached_cards._is_drive_ask("Who's driving to the toy drive?"))

    def test_duplicate_places_get_short_addresses_without_changing_the_cached_results(self):
        found = [
            {'name': 'Demo Cafe', 'address': 'Demo Cafe, 8, Example St, Sampleville, KS, United States', 'distance_meters': 800},
            {'name': 'Demo Cafe', 'address': 'Demo Cafe, 9 Sample St, Exampleton, KS 00000, United States'},
            {'name': 'Other Cafe', 'address': 'Other Cafe, 1 Invented St, Sampleville, KS, United States'},
            {'name': 'Nowhere Cafe', 'address': 'Nowhere Cafe, Kansas, United States'},
        ]
        originals = [dict(place) for place in found]
        with patch('services.maps.search_places', return_value=found), \
                patch('services.maps.get_home_location', return_value=''):
            result = tools.handle_search_places({'query': 'cafe'})
        self.assertEqual(found, originals)
        self.assertEqual(result['results'][-1]['short_address'], '')
        card = attached_cards._places({}, result, self.actor)
        self.assertEqual([item['text'] for item in card['parts'][0]['items']],
                         ['Demo Cafe · 8 Example St, Sampleville (0.5 mi)', 'Demo Cafe · 9 Sample St, Exampleton',
                          'Other Cafe', 'Nowhere Cafe'])
        legacy = attached_cards._places({}, {'results': [{'name': 'Old Cafe', 'distance_meters': 800}]},
                                        self.actor)
        self.assertEqual(legacy['parts'][0]['items'][0]['text'], 'Old Cafe (0.5 mi)')

    def run_read(self, result, *, name='get_calendar_events', source='family', at_panel=False, actor=None, calls=None,
                 message='Swimming is at 5:00 PM.', args=None, results=None, ask='Tell me about this.', history=None,
                 personal_dm=False, model=None):
        replies = [{'tool_calls': calls or [{'name': name, 'arguments': args if args is not None else {
            'start_date': '2026-12-10', 'end_date': '2026-12-10'}}]}, {'message': message}]
        handlers = ('get_calendar_events', 'get_drive_digest', 'get_tonights_plate', 'suggest_dinner',
                    'board_view', 'get_days', 'list_chores', 'get_shopping_list_items', 'list_open_findings',
                    'get_weather', 'get_week_dinners', 'get_household_status', 'list_projects')
        with ExitStack() as stack:
            stack.enter_context(patch.object(router, 'call_gemma_with_fallback', side_effect=model or replies))
            # Keep the real execute_tool -> handle_search_places envelope.
            stack.enter_context(patch('services.maps.search_places',
                                      return_value=(results or {}).get('search_places', result).get('results', [])))
            for handler in handlers:
                value = (results or {}).get(handler, result)
                stack.enter_context(patch.object(tools, handler, return_value=value))
                stack.enter_context(patch.object(router, handler, return_value=value, create=True))
            return router.process_agent_request(ask, source=source, history=history,
                acting_member=actor or self.actor, at_panel=at_panel, personal_dm=personal_dm)

    def test_place_lookup_recovers_from_fun_and_draws_the_list(self):
        replies = iter([
            {'tool_calls': [{'name': 'fun', 'arguments': {'about': 'pizza'}}]},
            {'tool_calls': [{'name': 'search_places', 'arguments': {'query': 'pizza'}}]},
            {'message': 'I found Invented Pizza.'},
        ])
        with patch('services.fun.suggest') as suggest:
            answer = self.run_read(self.built_reads()['search_places'], model=replies, personal_dm=True,
                                   ask='Find a pizza place nearby and show the choices on a card')
        suggest.assert_not_called()
        self.assertEqual(answer['card']['parts'][0]['type'], 'list')

    def test_day_summary_uses_the_card_rows_on_home(self):
        day = datetime.date.today().isoformat()
        actor = {**self.actor, 'argyle_home': True}
        args = {'start_date': day, 'end_date': day}
        result = {'status': 'success', 'events': [{'title': 'Extra demo event'}]}
        card_rows = [{'date': day, 'rows': [
            {'title': 'Demo holiday', 'all_day': True, 'start_label': ''},
            {'title': 'Demo swim', 'start_label': '9:30 AM'},
        ]}]
        model_text = 'Demo swim ends at 10:30 AM. Extra demo event is at noon.'
        with patch('services.day_range.family_days', return_value={'days': card_rows}):
            answer = self.run_read(result, args=args, ask="What's on today?", actor=actor,
                                   personal_dm=True, message=model_text)
            self.assertEqual(answer['card']['params']['scope'], 'family')
            self.assertEqual(answer['message'], '2 things today, starting with Demo swim at 9:30 AM.')
            for ask, personal_dm, at_panel in (
                    ("What's on today? Where is it?", True, False),
                    ("What's on tonight?", True, False),
                    ("What do we have tonight?", True, False),
                    ("What's planned tonight?", True, False),
                    ("What's on today?", False, False), ("What's on today?", True, True)):
                with self.subTest(ask=ask, personal_dm=personal_dm, at_panel=at_panel):
                    answer = self.run_read(result, args=args, ask=ask, actor=actor, personal_dm=personal_dm,
                                           at_panel=at_panel, message=model_text)
                    self.assertEqual(answer['message'], model_text)
                    if 'tonight' in ask:
                        self.assertEqual(answer['card']['card'], 'day')
        for flags, expected in (({}, 'Nothing scheduled today.'), ({'hidden': True}, model_text),
                                ({'unavailable': True}, model_text)):
            with patch('services.day_range.family_days', return_value={
                    'days': [{'date': day, 'rows': [], **flags}]}):
                answer = self.run_read(result, args=args, ask="What's on today?", actor=actor,
                                       personal_dm=True, message=model_text)
                self.assertEqual(answer['message'], expected)

    def test_family_week_ask_sets_scope_even_after_an_own_read(self):
        start = datetime.date.today() + datetime.timedelta(days=1)
        end = start + datetime.timedelta(days=6)
        args = {'start_date': str(start), 'end_date': str(end)}
        calls = [{'name': 'get_days', 'arguments': args},
                 {'name': 'show_card', 'arguments': {'card': 'day', 'line': 'Here is the week.',
                  'params': {'date': str(start), 'through': str(end)}}}]
        rows = [{'date': str(start + datetime.timedelta(days=n)), 'rows': []} for n in range(7)]
        rows[0]['rows'] = [{'title': 'Demo swim', 'start_label': '9:30 AM', 'start': f'{start}T09:30:00'}]
        actor = {**self.actor, 'argyle_home': True}
        with patch('services.day_range.family_days', return_value={'days': rows}) as family_read:
            answer = self.run_read({'days': rows}, calls=calls, actor=actor, personal_dm=True,
                                   ask='What does our week look like?')
        self.assertEqual(answer['card']['params']['scope'], 'family')
        self.assertEqual(answer['message'], 'The family has 1 thing this week, starting with Demo swim tomorrow at 9:30 AM.')
        family_read.assert_called_once_with(start, end, viewer=actor)
        for ask in ('What does the family week look like?', 'Show family week'):
            card = attached_cards.settle_day_card(message_card('day', calls[1]['arguments']['params']),
                                                 {}, actor, ask=ask)
            self.assertEqual(card['params']['scope'], 'family')
        with patch('services.scope.can_see', return_value=False):
            card = attached_cards.settle_day_card(message_card('day', calls[1]['arguments']['params']),
                                                 {}, actor, ask='What does our week look like?')
            self.assertNotIn('scope', card['params'])

    def test_week_summary_uses_first_drawn_row_and_its_day(self):
        start = datetime.date(2026, 12, 27)
        end = start + datetime.timedelta(days=6)
        card = message_card('day', {'date': str(start), 'through': str(end), 'scope': 'family'})
        rows = [{'date': str(start + datetime.timedelta(days=n)), 'rows': []} for n in range(7)]
        dentist = {'title': 'Dentist', 'all_day': False, 'start_label': '9:00 AM', 'state': 'upcoming',
                   'start': f"{rows[4]['date']}T09:00:00"}
        rows[4]['rows'] = [dentist]
        holiday = {'title': 'Teacher day', 'all_day': True, 'state': 'upcoming'}
        with patch('services.attached_cards.date', wraps=datetime.date) as clock, \
                patch('services.day_range.family_days', return_value={'days': rows}):
            clock.today.return_value = start
            rows[1]['rows'] = [holiday]
            self.assertEqual(attached_cards.day_summary(card, 'Show our week', self.actor),
                             'The family has 2 things this week, starting with Teacher day tomorrow.')
            rows[1]['rows'] = []
            rows[2]['rows'] = [holiday]
            self.assertEqual(attached_cards.day_summary(card, 'Show our week', self.actor),
                             'The family has 2 things this week, starting with Teacher day on Tuesday.')
            rows[2]['rows'] = []
            self.assertEqual(attached_cards.day_summary(card, 'Show our week', self.actor),
                             'The family has 1 thing this week, starting with Dentist on Thursday at 9:00 AM.')
            rows[0]['rows'] = [{'title': 'Earlier', 'all_day': False, 'state': 'past'}, holiday]
            self.assertIn('starting with Teacher day today.', attached_cards.day_summary(card, 'Show our week', self.actor))
            rows[4]['rows'] = []
            rows[0]['rows'] = [
                {'title': 'Sleepover', 'start': '2026-12-26T21:00:00', 'end': '2026-12-27T09:00:00',
                 'start_label': '9:00 PM', 'all_day': False, 'state': 'active'}
            ]
            self.assertEqual(attached_cards.day_summary(card, 'Show our week', self.actor),
                             'The family has 1 thing this week, starting with Sleepover today.')

    def built_reads(self):
        return {
            'get_weather': {'days': [{'date': datetime.date.today().isoformat(), 'weekday': 'Wednesday',
                'condition': 'sunny', 'high': 70, 'low': 0, 'precipitation': 0}]},
            'get_week_dinners': {'days': [
                {'date': '2026-12-10', 'weekday': 'Thursday', 'dishes': [
                    {'name': 'Vegetable soup', 'short_name': 'Soup'}, {'name': 'Bread'}]},
                {'date': '2026-12-11', 'weekday': 'Friday', 'dishes': []}]},
            'search_places': {'results': [{'name': 'Invented Pizza', 'distance_meters': 1250},
                                          {'name': 'Invented Cafe'}]},
            'get_household_status': {'statuses': [{'name': 'Quiet day', 'member_name': 'Test adult',
                'need_label': 'Give space', 'note': 'Rest this afternoon'}]},
        }

    def test_built_reads_through_router(self):
        expected = {
            'get_weather': ('Weather', {'type': 'facts', 'rows': [
                {'label': 'Conditions', 'value': 'Sunny'}, {'label': 'High', 'value': '70°'},
                {'label': 'Low', 'value': '0°'}, {'label': 'Rain chance', 'value': '0%'}]}),
            'get_week_dinners': ("This week's dinners", {'type': 'times', 'rows': [
                {'time': 'Thu 10 Dec', 'title': 'Soup, Bread'}]}),
            'search_places': ('Places', {'type': 'list', 'items': [
                {'text': 'Invented Pizza (0.8 mi)'}, {'text': 'Invented Cafe'}]}),
            'get_household_status': ('Household', {'type': 'facts', 'rows': [
                {'label': 'Quiet day (Test adult)', 'value': 'Give space. Rest this afternoon'}]}),
        }
        for role in ('parent', 'adult'):
            for name, result in self.built_reads().items():
                with self.subTest(role=role, tool=name):
                    card = self.run_read(result, name=name, args={}, actor={**self.actor, 'role': role})['card']
                    self.assertEqual(card['kind'], 'built_card')
                    self.assertEqual(card['header']['title'], expected[name][0])
                    self.assertEqual(card['parts'], [expected[name][1]])

    def test_built_reads_role_and_surface_gates(self):
        for name, result in self.built_reads().items():
            for role in ('helper', 'guest', 'child'):
                with self.subTest(tool=name, role=role):
                    self.assertIsNone(self.run_read(result, name=name, args={},
                        actor={**self.actor, 'role': role})['card'])
            self.assertIsNone(self.run_read(result, name=name, args={}, at_panel=True)['card'])

    def test_built_reads_empty_error_and_mixed_refusals(self):
        for name, data in self.built_reads().items():
            empty = {key: [] for key in data}
            for result in ({}, empty, {'status': 'error', **data}, {'error': 'Unavailable', **data}):
                with self.subTest(tool=name, result=result):
                    # Errors for places are exercised through the real bridge handler.
                    context = (patch.dict(tools.TOOL_HANDLERS, {'search_places': lambda args: result})
                               if name == 'search_places' else ExitStack())
                    with context:
                        self.assertIsNone(self.run_read(result, name=name, args={})['card'])
            calls = [{'name': name, 'arguments': {}}, {'name': 'list_chores', 'arguments': {}}]
            self.assertIsNone(self.run_read(data, calls=calls, results={
                name: data, 'list_chores': {'chores': [{'id': 'c'}]}})['card'])
        calls = [{'name': name, 'arguments': {}} for name in ('get_weather', 'get_week_dinners')]
        self.assertIsNone(self.run_read({}, calls=calls, results=self.built_reads())['card'])

    def test_built_text_limits_and_place_count(self):
        from services import built_cards
        result = {'results': [{'name': 'P' * 400, 'distance_meters': 1250}] * 7}
        card = self.run_read(result, name='search_places', args={})['card']
        self.assertEqual(len(card['parts'][0]['items']), 5)
        self.assertEqual(len(card['parts'][0]['items'][0]['text']), built_cards.LIMITS['text'])
        built_cards.message_card({k: v for k, v in card.items() if k not in ('kind', 'as_of')},
                                 member_ids={self.actor['id']})
        result = {'statuses': [{'name': 'N' * 100, 'need_label': 'V' * 200}]}
        row = self.run_read(result, name='get_household_status', args={})['card']['parts'][0]['rows'][0]
        self.assertEqual(len(row['label']), built_cards.LIMITS['label'])
        self.assertEqual(len(row['value']), built_cards.LIMITS['value'])
        result = {'days': [{'weekday': 'D' * 50, 'dishes': [{'name': 'N' * 300}]}]}
        row = self.run_read(result, name='get_week_dinners', args={})['card']['parts'][0]['rows'][0]
        self.assertEqual(len(row['time']), built_cards.LIMITS['time'])
        self.assertEqual(len(row['title']), built_cards.LIMITS['text'])

    def test_weather_omits_missing_values_and_does_not_call_forecast_now(self):
        today = datetime.date.today().isoformat()
        card = self.run_read({'days': [{'date': today, 'high': 0}]}, name='get_weather', args={})['card']
        self.assertEqual(card['parts'][0]['rows'], [{'label': 'High', 'value': '0°'}])
        for day in ({'date': today}, {'date': '2099-01-01', 'high': 70}):
            self.assertIsNone(self.run_read({'days': [day]}, name='get_weather', args={})['card'])

    def test_place_distance_is_measured_positive_miles_only(self):
        for distance, suffix in [(None, ''), (0, ''), (-1, ''), (True, ''), (False, ''),
                                 ('1234', ''), ({}, ''), (float('nan'), ''), (float('inf'), ''),
                                 (100, ' (<0.1 mi)'), (1234.5678, ' (0.8 mi)'),
                                 (3.4 * 1609.344, ' (3.4 mi)'), (12 * 1609.344, ' (12 mi)')]:
            with self.subTest(distance=distance):
                card = self.run_read({'results': [{'name': 'Demo place', 'distance_meters': distance}]},
                                     name='search_places', args={})['card']
                self.assertEqual(card['parts'][0]['items'], [{'text': 'Demo place' + suffix}])

    def test_weather_condition_words_shared_with_text(self):
        from services import ha_api
        today = datetime.date.today().isoformat()
        for code, words in [('partlycloudy', 'partly cloudy'), ('clear-night', 'clear'),
                            ('new-code', 'new code')]:
            with self.subTest(code=code), patch.object(ha_api, 'get_weather_forecast', return_value=[{
                    'datetime': today, 'condition': code, 'temperature': 70, 'templow': 0,
                    'precipitation_probability': 25}]):
                result = tools.get_weather()
                self.assertEqual(result['message'], f'Today: {words} (25%), 70/0.')
                card = self.run_read(result, name='get_weather', args={})['card']
                self.assertEqual(card['parts'][0]['rows'][0]['value'], words[0].upper() + words[1:])

    def test_long_dinner_windows_have_distinct_dates_and_honest_title(self):
        start = datetime.date(2026, 12, 10)
        days = [{'date': (start + datetime.timedelta(days=i)).isoformat(),
                 'weekday': (start + datetime.timedelta(days=i)).strftime('%A'),
                 'dishes': [{'name': 'Soup'}]} for i in range(14)]
        card = self.run_read({'days': days[:10]}, name='get_week_dinners', args={})['card']
        labels = [r['time'] for r in card['parts'][0]['rows']]
        self.assertEqual((labels[0], labels[7]), ('Thu 10 Dec', 'Thu 17 Dec'))
        card = self.run_read({'days': days}, name='get_week_dinners', args={})['card']
        self.assertEqual(card['header']['title'], 'Next 12 dinners')
        self.assertEqual(len(card['parts'][0]['rows']), 12)
        for date in (None, 'invalid'):
            card = self.run_read({'days': [{'date': date, 'weekday': 'Thursday',
                'dishes': [{'name': 'Soup'}]}]}, name='get_week_dinners', args={})['card']
            self.assertEqual(card['parts'][0]['rows'][0]['time'], 'Thursday')

    def test_household_label_preserves_member_suffix(self):
        from services import built_cards
        card = self.run_read({'statuses': [{'name': 'N' * 100, 'member_name': 'Demo adult',
            'need_label': 'Rest'}]}, name='get_household_status', args={})['card']
        label = card['parts'][0]['rows'][0]['label']
        self.assertEqual(len(label), built_cards.LIMITS['label'])
        self.assertTrue(label.endswith(' (Demo adult)'))

    def test_household_label_strips_empty_and_truncated_names(self):
        from services import built_cards
        suffix = ' (Demo adult)'
        room = built_cards.LIMITS['label'] - len(suffix)
        for name, expected in (('', '(Demo adult)'),
                               ('Q' * (room - 1) + ' more', 'Q' * (room - 1) + suffix)):
            card = self.run_read({'statuses': [{'name': name, 'member_name': 'Demo adult',
                'need_label': 'Rest'}]}, name='get_household_status', args={})['card']
            self.assertEqual(card['parts'][0]['rows'][0]['label'], expected)

    def test_ordinary_built_refusals_log_at_debug(self):
        from services import attached_cards
        for results in ({'get_weather:{}': {'status': 'error'}},
                        {'get_weather:{}': self.built_reads()['get_weather'], 'list_chores:{}': {}},
                        {'list_chores:{}': {}, 'get_weather:{}': self.built_reads()['get_weather']}):
            with self.assertLogs(attached_cards.__name__, level='DEBUG') as logs:
                self.assertIsNone(attached_cards.from_results(results, self.actor))
            self.assertTrue(all(record.levelname == 'DEBUG' for record in logs.records))
        with self.assertLogs(attached_cards.__name__, level='WARNING'):
            self.assertIsNone(attached_cards.from_results({'get_weather:{}': {'days': []}}, self.actor))

    def test_built_read_last_call_and_earlier_empty_refusal(self):
        from services import attached_cards
        calls = [{'name': 'get_weather', 'arguments': {'days': n}} for n in (1, 2)]
        self.assertEqual(self.run_read(self.built_reads()['get_weather'], calls=calls)['card']['kind'], 'built_card')
        for empty in ({}, {'days': []}, {'status': 'error'}):
            self.assertIsNone(attached_cards.from_results({
                'get_weather:{"days":1}': empty,
                'get_weather:{"days":2}': self.built_reads()['get_weather']}, self.actor))
        card = attached_cards.from_results({
            'search_places:{"query":"first"}': {'results': [{'name': 'First'}]},
            'search_places:{"query":"last"}': {'results': [{'name': 'Last'}]}}, self.actor)
        self.assertEqual(card['parts'][0]['items'], [{'text': 'Last'}])

    def test_built_validation_refusals_log_only_tool_name(self):
        from services import attached_cards, built_cards
        for error in (ValueError('Private invented value'), TypeError('Private invented value')):
            with patch.object(built_cards, 'message_card', side_effect=error), \
                    self.assertLogs(attached_cards.__name__, level='WARNING') as logs:
                self.assertIsNone(self.run_read(self.built_reads()['get_weather'], name='get_weather', args={})['card'])
            self.assertIn('get_weather', ' '.join(logs.output))
            self.assertNotIn('Private invented value', ' '.join(logs.output))

    def test_model_compose_card_wins_over_built_read(self):
        for name, result in self.built_reads().items():
            calls = [{'name': name, 'arguments': {}}, {'name': 'compose_card', 'arguments': {
                'line': 'A custom answer.', 'card': {'header': {'title': 'Custom answer'},
                    'parts': [{'type': 'note', 'text': 'Invented content'}]}}}]
            with self.subTest(tool=name):
                card = self.run_read(result, calls=calls)['card']
                self.assertEqual(card['header']['title'], 'Custom answer')
                self.assertEqual(card['parts'][0]['type'], 'note')

    def test_household_tool_exposes_only_status_fields_used_in_answer(self):
        from services import status_protocols
        row = {'name': 'Quiet day', 'member_name': 'Test adult', 'emoji': 'Q',
               'need_label': 'Give space', 'note': 'Rest', 'adult_message': 'Unused content'}
        with patch.object(status_protocols, 'active_statuses', return_value=[row]):
            result = tools.get_household_status('2026-12-10', acting_member=self.actor)
        self.assertEqual(result['statuses'], [{k: row[k] for k in (
            'name', 'member_name', 'emoji', 'need_label', 'note')}])
        self.assertIn('Quiet day', result['message'])
        self.assertEqual(result['date'], '2026-12-10')
        with patch.object(status_protocols, 'active_statuses', return_value=[]):
            result = tools.get_household_status('2026-12-10')
            self.assertEqual(result['statuses'], [])
            self.assertEqual(result['date'], '2026-12-10')

    def test_household_normal_day_card_uses_read_date(self):
        from services import status_protocols
        for day, label in ((datetime.date.today().isoformat(), 'Today'), ('2026-12-10', 'Thu 10 Dec')):
            with self.subTest(day=day), patch.object(status_protocols, 'active_statuses', return_value=[]):
                result = tools.get_household_status(day)
                card = self.run_read(result, name='get_household_status', args={'target_date': 'tomorrow'})['card']
                self.assertIsNotNone(card)
                self.assertEqual(card['header']['title'], 'Household')
                self.assertEqual(card['parts'], [{'type': 'facts', 'rows': [
                    {'label': label, 'value': 'Normal day'}]}])
        for result in ({'date': 'invalid', 'statuses': []}, {'date': '2026-12-10'},
                       {'date': '2026-12-10', 'statuses': [{'name': 'Quiet day'}]}):
            self.assertIsNone(self.run_read(result, name='get_household_status', args={})['card'])

    def test_app_read_map_through_router(self):
        cases = [
            ('get_calendar_events', {'events': [self.event, {**self.event, 'id': 'two'}]},
             {'start_date': '2026-12-10', 'end_date': '2026-12-16'}, 'day',
             {'date': '2026-12-10', 'through': '2026-12-16', 'scope': 'family'}),
            ('get_days', {'days': [{'date': '2026-12-10', 'rows': []}]},
             {'start_date': '2026-12-10', 'end_date': '2026-12-10'}, 'day', {'date': '2026-12-10'}),
            ('get_drive_digest', {'events': [self.event, {**self.event, 'id': 'two'}]},
             {'target_date': '2026-12-11'}, 'plan_day', {'date': '2026-12-11'}),
            ('list_chores', {'chores': [{'id': 'c', 'state': 'open'}]}, {}, 'chores', {'segment': 'available'}),
            ('get_tonights_plate', {'dishes': [{'id': 'soup'}, {'id': 'bread'}], 'date': '2026-12-10'},
             {}, 'meal', {'date': '2026-12-10'}),
            ('get_shopping_list_items', {'items': [{'id': 'one', 'list': 'groceries'}]},
             {}, 'lists', {'list_id': 'groceries'}),
            ('get_shopping_list_items', {'items': [], 'list_id': 'groceries'}, {}, 'lists', {'list_id': 'groceries'}),
            ('get_shopping_list_items', {'items': [{'list': 'old'}], 'list_id': 'groceries'},
             {}, 'lists', {'list_id': 'groceries'}),
            ('get_shopping_list_items', {'items': []}, {}, 'lists', {}),
            ('list_open_findings', {'message': 'One decision needs you.', 'count': 1}, {}, 'needs_you', {}),
        ]
        for name, data, args, card, params in cases:
            with self.subTest(name=name, data=data):
                answer = self.run_read({'status': 'success', **data}, name=name, args=args)
                self.assertEqual(answer['card']['card'], card)
                self.assertEqual(answer['card']['params'], params)

    def test_projects_read_attaches_directory(self):
        for projects in ([{'id': 'one'}, {'id': 'two'}], [{'id': 'one'}]):
            with self.subTest(projects=projects):
                card = self.run_read({'projects': projects}, name='list_projects', args={})['card']
                self.assertEqual(card['kind'], 'app_card')
                self.assertEqual(card['card'], 'projects')
                self.assertEqual(card['params'], {})
        for result in ({'projects': []}, {}, {'projects': [None]}, {'projects': {}},
                       {'projects': [{}], 'error': 'Unavailable'},
                       {'projects': [{}], 'status': 'error'}):
            with self.subTest(result=result):
                self.assertIsNone(self.run_read(result, name='list_projects', args={})['card'])
        for role in ('helper', 'guest', 'child'):
            self.assertIsNone(self.run_read({'projects': [{'id': 'one'}]}, name='list_projects', args={},
                                           actor={**self.actor, 'role': role})['card'])
        self.assertIsNone(self.run_read({'projects': [{'id': 'one'}]}, name='list_projects', args={},
                                       at_panel=True)['card'])

    def test_drive_descriptions_separate_schedule_from_driving(self):
        interfaces = (tools.get_available_tools(), [t['function'] for t in tools.get_openai_tools()])
        for interface in interfaces:
            descriptions = {t['name']: t['description'] for t in interface}
            self.assertNotIn('look like', descriptions['get_drive_digest'])
            for name in ('get_drive_digest', 'post_weekly_digest'):
                self.assertIn('get_calendar_events', descriptions[name])
                self.assertIn('no member_name', descriptions[name])
                self.assertIn('get_days', descriptions[name])
            for phrase in ('multi-day driver ranges only', 'my drives Friday',
                           'show my drives tomorrow', "member_name for 'my'", 'never this tool'):
                self.assertIn(phrase, descriptions['get_calendar_events'])

    def test_drive_ask_detection(self):
        from services import attached_cards
        for ask in ('my drive Friday', 'SHOW MY DRIVES FRIDAY', "Who's driving?",
                    'Who is the driver?', 'Which drivers?', 'leave by 5',
                    'When do I leave?', 'prep kit tomorrow'):
            with self.subTest(ask=ask):
                self.assertTrue(attached_cards._is_drive_ask(ask))
        for ask in (None, '', "what's on Friday", 'driveway', 'driverside',
                    'drive to the park', 'drive me home', 'navigate to my drive',
                    'directions for my drives'):
            with self.subTest(ask=ask):
                self.assertFalse(attached_cards._is_drive_ask(ask))

    def test_drive_ask_single_day_reads_attach_plan(self):
        from services import attached_cards
        day = '2026-12-11'
        for name, result in (('get_calendar_events', {'events': [{}, {}]}),
                             ('get_days', {'days': [{}]})):
            for member in ({}, {'member_name': self.actor['name']}):
                for end in ({}, {'end_date': day}):
                    args = {'start_date': day, **end, **member}
                    with self.subTest(tool=name, args=args):
                        card = attached_cards.from_results(
                            {name + ':' + json.dumps(args): result}, self.actor,
                            ask='Show my drives Friday')
                        self.assertEqual(card['card'], 'plan_day')
                        self.assertEqual(card['params'], {'date': day})

    def test_drive_ask_preserves_ranges_and_schedule_asks(self):
        from services import attached_cards
        for name, result in (('get_calendar_events', {'events': [{}, {}]}),
                             ('get_days', {'days': [{}]})):
            args = {'start_date': '2026-12-11', 'end_date': '2026-12-12'}
            reads = {name + ':' + json.dumps(args): result}
            self.assertEqual(attached_cards.from_results(reads, self.actor, ask='my drives'),
                             attached_cards.from_results(reads, self.actor))
            self.assertEqual(attached_cards.from_results(reads, self.actor, ask='my drives')
                             ['params']['through'], '2026-12-12')
            reads = {name + ':{}': result}
            for ask in (None, '', "what's on Friday", 'drive to the park', 'drive me home',
                        'navigate to my drive', 'directions for my drives'):
                with self.subTest(tool=name, ask=ask):
                    self.assertEqual(attached_cards.from_results(reads, self.actor, ask=ask),
                                     attached_cards.from_results(reads, self.actor))

    def test_drive_ask_single_event_uses_plan_but_range_keeps_record(self):
        from services import attached_cards
        args = {'start_date': '2026-12-11', 'end_date': '2026-12-11'}
        result = {'events': [self.event]}
        reads = {'get_calendar_events:' + json.dumps(args): result}
        self.assertEqual(attached_cards.from_results(reads, self.actor)['kind'], 'built_card')
        card = attached_cards.from_results(reads, self.actor, ask='Show my drives Friday')
        self.assertEqual(card['card'], 'plan_day')
        self.assertEqual(card['params'], {'date': '2026-12-11'})
        for end in ('2026-12-12', '2027-01-11'):
            for member in ({}, {'member_name': 'Other adult'}):
                reads = {'get_calendar_events:' + json.dumps({**args, 'end_date': end, **member}): result}
                self.assertEqual(attached_cards.from_results(reads, self.actor, ask='my drives'),
                                 attached_cards.from_results(reads, self.actor))

    def test_drive_ask_keeps_viewer_and_member_gates(self):
        from services import attached_cards
        for name, result in (('get_calendar_events', {'events': [self.event]}),
                             ('get_calendar_events', {'events': [{}, {}]}),
                             ('get_days', {'days': [{}]})):
            for role in ('helper', 'guest', 'child'):
                with self.subTest(tool=name, role=role, result=result):
                    self.assertIsNone(attached_cards.from_results({name + ':{}': result},
                        {**self.actor, 'role': role}, ask='my drives'))
            for args in ({'member_name': 'Other adult'}, {'driver_id': 'other-driver'}):
                with self.subTest(tool=name, args=args, result=result):
                    card = attached_cards.from_results(
                        {name + ':' + json.dumps(args): result}, self.actor, ask="Who's driving to Swimming?")
                    if name == 'get_calendar_events' and result['events'] == [self.event]:
                        self.assertEqual(card['parts'][0]['id'], self.event['id'])
                    else:
                        self.assertIsNone(card)

    def test_router_passes_drive_ask_to_attachment(self):
        from services import attached_cards
        ask = 'Show my drives Friday'
        with patch.object(attached_cards, 'from_results', wraps=attached_cards.from_results) as attach:
            card = self.run_read({'events': [self.event]},
                args={'start_date': '2026-12-11', 'end_date': '2026-12-11',
                      'member_name': self.actor['name']}, ask=ask)['card']
        self.assertEqual(attach.call_args.kwargs, {'ask': ask, 'reply': 'Swimming is at 5:00 PM.'})
        self.assertEqual(card['card'], 'plan_day')
        self.assertEqual(card['params'], {'date': '2026-12-11'})

    def test_router_schedule_ask_ignores_drive_words_in_history(self):
        from services import attached_cards
        ask = "What's on Friday?"
        history = [{'role': 'assistant', 'content': 'Demo Rowan is driving; leave by 3:40.'}]
        with patch.object(attached_cards, 'from_results', wraps=attached_cards.from_results) as attach:
            card = self.run_read({'events': [{}, {}]}, ask=ask, history=history,
                args={'start_date': '2026-12-11', 'end_date': '2026-12-11'})['card']
        self.assertEqual(attach.call_args.kwargs, {'ask': ask, 'reply': 'Swimming is at 5:00 PM.'})
        self.assertEqual(card['card'], 'day')
        self.assertEqual(card['params'], {'date': '2026-12-11', 'scope': 'family'})

    def test_router_drive_ask_ignores_navigation_words_in_history(self):
        from services import attached_cards
        ask = 'Show my drives Friday'
        history = [{'role': 'assistant', 'content': 'Demo Rowan can use directions to navigate to the pool.'}]
        with patch.object(attached_cards, 'from_results', wraps=attached_cards.from_results) as attach:
            card = self.run_read({'events': [{}, {}]}, ask=ask, history=history,
                args={'start_date': '2026-12-11', 'end_date': '2026-12-11'})['card']
        self.assertEqual(attach.call_args.kwargs, {'ask': ask, 'reply': 'Swimming is at 5:00 PM.'})
        self.assertEqual(card['card'], 'plan_day')
        self.assertEqual(card['params'], {'date': '2026-12-11'})

    def test_app_read_refusals(self):
        for name, field in [('get_calendar_events', 'events'), ('get_days', 'days'),
                            ('get_drive_digest', 'events'), ('list_chores', 'chores'),
                            ('get_tonights_plate', 'dishes'), ('suggest_dinner', 'dishes')]:
            for result in ({'status': 'success', field: []}, {'status': 'error', field: [{}]},
                           {'error': 'Unavailable', field: [{}]}):
                with self.subTest(name=name, result=result):
                    self.assertIsNone(self.run_read(result, name=name)['card'])
        for name, data in [('get_calendar_events', {'events': [{}, {}]}),
                           ('get_days', {'days': [{}]}), ('get_drive_digest', {'events': [{}, {}]})]:
            self.assertIsNone(self.run_read({'status': 'success', **data}, name=name,
                args={'member_name': 'Another adult', 'start_date': '2026-12-10',
                      'end_date': '2026-12-10'})['card'])
        self.assertIsNone(self.run_read({'events': [{}, {}]},
            args={'start_date': '2026-12-10', 'end_date': '2026-12-24'})['card'])
        self.assertIsNone(self.run_read({'chores': [{'id': 'c'}]}, name='list_chores', at_panel=True)['card'])
        for role in ('helper', 'guest'):
            for name, data in [('get_calendar_events', {'events': [{}, {}]}),
                               ('get_days', {'days': [{}]}), ('get_drive_digest', {'events': [{}, {}]})]:
                with self.subTest(role=role, name=name):
                    self.assertIsNone(self.run_read(data, name=name, actor={**self.actor, 'role': role})['card'])
        self.assertIsNone(self.run_read({'dishes': [{'id': 'soup'}, {'id': 'bread'}]}, name='suggest_dinner')['card'])
        for data in ({'count': 0}, {}):
            self.assertIsNone(self.run_read({'status': 'success', 'message': 'Nothing needs you right now.', **data},
                                           name='list_open_findings')['card'])

    def test_app_card_prompt_sentence_and_gate(self):
        from services.voice_identity import VoiceContext
        sentence = ("When you answer from one calendar, days, drives, chores, tonight's dinner, shopping or needs-you read, "
                    'say it in one sentence; the app shows its card with the rows.')
        context = VoiceContext('ha', 'assist_satellite.test', 'request', 'run')
        cases = [('family', False, self.actor, True), ('pwa', False, self.actor, True),
                 ('voice', False, self.actor, False), ('family', True, self.actor, False),
                 ('pwa', False, {**self.actor, 'role': 'helper'}, True),
                 ('family', False, {**self.actor, 'role': 'guest'}, True),
                 ('family', False, {'id': 'kid', 'role': 'child'}, False)]
        for source, panel, actor, expected in cases:
            with self.subTest(source=source, panel=panel, actor=actor), \
                    patch.object(VoiceContext, 'actor', return_value=actor), \
                    patch.object(router, 'call_gemma_with_fallback', return_value={'message': 'Your answer.'}) as model:
                router.process_agent_request('Tell me about this.', source=source, acting_member=actor,
                                             at_panel=panel, voice_context=context if source == 'voice' else None)
                self.assertTrue(model.called)
                for call in model.call_args_list:
                    self.assertEqual(sentence in call.args[2], expected)
                    self.assertEqual(
                        'Navigate / directions / take me to / drive to a place or event always ends with open_on_phone (target = matching event id, else address).' in call.args[2],
                        expected)
                    for nudge in (
                            'My day / my schedule / what do I have: use get_days (member_name omitted or the asker). '
                            'Mention only rows returned by get_days, in the reply and any composed card.',
                            "Today / Thursday / tomorrow without 'my', including 'what does today look like': use get_calendar_events with no member_name for the whole family; say whose each item is.",
                            "Who's driving today? For drive/driver asks only, use get_drive_digest and plan_day; drives and drivers belong on the Plan card. 'show my drives Friday' -> get_drive_digest with target_date Friday and member_name = the asker."):
                        self.assertEqual(nudge in call.args[2], expected and actor['role'] in ('parent', 'adult'))
                    self.assertNotIn("Today / Thursday / this week without 'my'", call.args[2])
                    self.assertNotIn('For list answers, say it in one sentence and let the card carry the rows.', call.args[2])

    def test_day_member_name_resolves_to_viewer_id(self):
        storage.add_member({'id': 'another', 'name': 'Other adult', 'role': 'adult'})
        storage.add_member({'id': 'system', 'name': 'Test system', 'role': 'adult', 'system': True})
        for name, data in [('get_calendar_events', {'events': [{}, {}]}),
                           ('get_days', {'days': [{}]}), ('get_drive_digest', {'events': [{}, {}]})]:
            for member_name, expected in [('Test', True), ('TEST ADULT', True), ('Other', False), ('Nobody', False)]:
                with self.subTest(tool=name, member_name=member_name):
                    card = self.run_read(data, name=name, args={'member_name': member_name})['card']
                    self.assertEqual(card is not None, expected)

    def test_day_family_scope_and_personal_gates(self):
        for name, data in [('get_calendar_events', {'events': [{}, {}]}), ('get_days', {'days': [{}]})]:
            for args in ({}, {'member_name': ' '}, {'member_name': self.actor['name']}, {'driver_id': 'own-driver'}):
                actor = {**self.actor, 'driver_id': 'own-driver'}
                card = self.run_read(data, name=name, args=args, actor=actor)['card']
                self.assertEqual(card['params'], {'date': 'today', **(
                    {'scope': 'family'} if name == 'get_calendar_events'
                    and not args.get('member_name', '').strip() and not args.get('driver_id') else {})})
            for role in ('helper', 'guest', 'child'):
                self.assertIsNone(self.run_read(data, name=name, args={}, actor={**self.actor, 'role': role})['card'])
            self.assertIsNone(self.run_read(data, name=name, args={'driver_id': 'other'})['card'])

    def test_get_days_without_member_attaches_personal_day(self):
        answer = self.run_read({'status': 'success', 'days': [{'date': '2026-12-10', 'rows': []}]},
                               name='get_days', args={})
        self.assertEqual(answer['card']['card'], 'day')
        self.assertEqual(answer['card']['params'], {'date': 'today'})

    def test_day_member_name_matching_two_members_is_refused(self):
        # The calendar tool takes the first member whose name contains the
        # query, so an exact match on the viewer alone is not enough.
        storage.members_table.truncate()
        storage.add_member({'id': 'longer', 'name': 'Annabel', 'role': 'adult'})
        storage.add_member({'id': 'card-reader', 'name': 'Ann', 'role': 'adult'})
        self.actor = storage.get_member('card-reader')
        for name, data in [('get_calendar_events', {'events': [{}, {}]}),
                           ('get_days', {'days': [{}]}), ('get_drive_digest', {'events': [{}, {}]})]:
            for member_name in ('Ann', 'an'):
                with self.subTest(tool=name, member_name=member_name):
                    self.assertIsNone(self.run_read(data, name=name, args={'member_name': member_name})['card'])

    def test_open_findings_count_includes_only_visible_rows(self):
        from services import findings, access
        rows = [{'id': str(i), 'severity': 'decide', 'line': 'A decision.'} for i in range(7)]
        for visible in ([], rows):
            with self.subTest(count=len(visible)), patch.object(findings, 'open_findings', return_value=rows), \
                    patch.object(access, 'finding_view', side_effect=lambda row, *a, **kw: row if row in visible else None):
                result = tools.list_open_findings(acting_member=self.actor)
                self.assertEqual(result['status'], 'success')
                self.assertEqual(result['count'], len(visible))
                if visible:
                    self.assertIn('3 more', result['message'])
                else:
                    self.assertEqual(result['message'], 'Nothing needs you right now.')

    def test_mixed_nonempty_reads_and_failed_earlier_repeat_get_no_card(self):
        calls = [{'name': 'get_days', 'arguments': {'start_date': '2026-12-10', 'end_date': '2026-12-10'}},
                 {'name': 'list_chores', 'arguments': {}}]
        self.assertIsNone(self.run_read({}, calls=calls, results={
            'get_days': {'status': 'success', 'days': [{'date': '2026-12-10', 'rows': []}]},
            'list_chores': {'status': 'success', 'chores': [{'id': 'c'}]}})['card'])
        from services import attached_cards
        self.assertIsNone(attached_cards.from_results({
            'get_days:{"start_date":"2026-12-10"}': {'status': 'error'},
            'get_days:{"start_date":"2026-12-11"}': {'status': 'success', 'days': [{}]}}, self.actor))

    def test_invalid_app_params_warn_without_exposing_values(self):
        from services import attached_cards
        invalid = 'Not a valid list id'
        with self.assertLogs(attached_cards.__name__, level='WARNING') as logs:
            self.assertIsNone(self.run_read({'status': 'success', 'items': [{'list': invalid}]},
                name='get_shopping_list_items')['card'])
        self.assertNotIn(invalid, ' '.join(logs.output))

    def test_app_read_scope_and_default_drive_date(self):
        data = {'status': 'success', 'events': [{}, {}]}
        self.assertEqual(self.run_read(data, name='get_drive_digest', args={})['card']['params'], {'date': 'today'})
        self.assertIsNone(self.run_read(data, name='get_drive_digest', args={'driver_id': 'other'})['card'])
        answer = self.run_read({'days': [{}]}, name='get_days', args={
            'member_name': self.actor['name'].upper(), 'start_date': '2026-12-10', 'end_date': '2026-12-23'})
        self.assertEqual(answer['card']['params'], {'date': '2026-12-10', 'through': '2026-12-23'})
        self.assertEqual(answer['card']['title'], 'Your week')

    def test_chore_segments_preserve_child_gate(self):
        from services import attached_cards
        result = {'status': 'success', 'chores': [{'id': 'c', 'state': 'done'}]}
        parent = {**self.actor, 'role': 'parent'}
        self.assertEqual(self.run_read(result, name='list_chores', actor=parent)['card']['params'], {'segment': 'check'})
        self.assertEqual(self.run_read(result, name='list_chores')['card']['params'], {'segment': 'available'})
        child = {'id': 'kid', 'role': 'child'}
        self.assertEqual(attached_cards.APP_CARD_READS['list_chores']({}, result, child),
                         ('chores', {'segment': 'mine'}))
        self.assertIsNone(self.run_read(result, name='list_chores', actor=child)['card'])

    def test_model_show_card_wins_after_read(self):
        calls = [{'name': 'list_chores', 'arguments': {}},
                 {'name': 'show_card', 'arguments': {'card': 'projects', 'line': 'Your projects.'}}]
        self.assertEqual(self.run_read({'chores': [{'id': 'c'}]}, name='list_chores', calls=calls)['card']['card'], 'projects')

    def test_long_calendar_id_attaches_for_title_route_and_single_read(self):
        from services import attached_cards
        self.event['id'] = LONG_EVENT_ID
        route = tools.handle_open_on_phone({'kind': 'route', 'target': 'Swimming'}, actor=self.actor)
        self.assertEqual(route['card']['parts'][0]['event_id'], LONG_EVENT_ID)
        self.assertEqual(route['card']['parts'][0]['data']['title'], 'Swimming')
        card = attached_cards.from_results(
            {'get_calendar_events:{}': {'status': 'success', 'events': [self.event]}}, self.actor)
        self.assertEqual(card['parts'][0]['id'], LONG_EVENT_ID)
        self.assertEqual(card['parts'][0]['data']['title'], 'Swimming')

    def test_card_refusals_warn_without_record_or_exception_data(self):
        from services import attached_cards, built_cards
        self.event['id'] = LONG_EVENT_ID
        secret = 'Swimming Pool ' + LONG_EVENT_ID
        with patch.object(built_cards, 'message_card', side_effect=ValueError(secret)):
            with self.assertLogs(tools.__name__, level='WARNING') as logs:
                route = tools.handle_open_on_phone({'kind': 'route', 'target': 'Swimming'}, actor=self.actor)
            self.assertNotIn('card', route)
            self.assertIn('ValueError', ' '.join(logs.output))
            self.assertIn(str(len(LONG_EVENT_ID)), ' '.join(logs.output))
            with self.assertLogs(attached_cards.__name__, level='WARNING') as attached_logs:
                fallback = attached_cards.from_results(
                    {'get_calendar_events:{}': {'status': 'success', 'events': [self.event]}}, self.actor)
                self.assertEqual(fallback['card'], 'day')
                self.assertNotIn('parts', fallback)
            with self.assertLogs(tools.__name__, level='WARNING') as place_logs:
                place = tools.handle_open_on_phone({'kind': 'route', 'target': 'Invented Plaza'}, actor=self.actor)
            self.assertNotIn('card', place)
        for output in (logs.output, attached_logs.output, place_logs.output):
            text = ' '.join(output)
            self.assertIn('ValueError', text)
            for private in ('Swimming', 'Pool', LONG_EVENT_ID, 'Invented Plaza'):
                self.assertNotIn(private, text)

    def test_unresolved_cards_warn_without_record_data(self):
        from services import attached_cards, built_cards
        with patch.object(built_cards, 'resolve_rich', side_effect=lambda card, viewer: {
                **card, 'parts': [{**card['parts'][0], 'data': None}]}):
            with self.assertLogs(tools.__name__, level='WARNING') as logs:
                self.assertNotIn('card', tools.handle_open_on_phone(
                    {'kind': 'route', 'target': 'Swimming'}, actor=self.actor))
            with self.assertLogs(attached_cards.__name__, level='WARNING') as attached_logs:
                fallback = attached_cards.from_results(
                    {'get_calendar_events:{}': {'events': [self.event]}}, self.actor)
                self.assertEqual(fallback['card'], 'day')
                self.assertNotIn('parts', fallback)
        for output in (logs.output, attached_logs.output):
            self.assertIn('unavailable', ' '.join(output))
            self.assertNotIn('Swimming', ' '.join(output))

    def test_single_event_keeps_rich_card_multiple_get_day_empty_gets_none(self):
        answer = self.run_read({'status': 'success', 'events': [self.event]})
        self.assertEqual(answer['card']['parts'][0]['data']['title'], 'Swimming')
        self.assertIsNone(self.run_read({'status': 'success', 'events': []})['card'])
        self.assertEqual(self.run_read({'events': [self.event, {**self.event, 'id': 'two'}]})['card']['card'], 'day')

    def test_unrelated_missing_subject_keeps_located_event_card(self):
        from services import attached_cards

        event = {**self.event, 'title': 'Piano lesson'}
        for subject, reply in (
            ('conflicts', 'There are no conflicts. The piano lesson is Friday at 5:00 PM.'),
            ('conflicts', 'There are no conflicts, and the piano lesson is Friday at 5:00 PM.'),
            ('conflicts', 'The piano lesson is Friday at 5:00 PM, and there are no conflicts.'),
            ('homework', "I don't see any homework. The piano lesson is at 5:00 PM on Friday."),
        ):
            with self.subTest(reply=reply):
                card = attached_cards.from_results(
                    {'get_calendar_events:{}': {'events': [event]}}, self.actor,
                    ask=f'Is there any {subject} with the piano lesson on Friday?', reply=reply)
                self.assertIsNotNone(card)
                self.assertEqual(card['parts'][0]['id'], event['id'])

    def test_event_denial_with_a_date_does_not_locate_the_event(self):
        event = {**self.event, 'title': 'Soccer game'}
        card = attached_cards.from_results(
            {'get_calendar_events:{}': {'events': [event]}}, self.actor,
            ask='Are there any soccer games on Friday?', reply='There are no soccer games on Friday.')
        self.assertIsNone(card)

    def test_router_uses_the_reply_to_choose_a_single_event_card(self):
        self.event['title'] = '📌 Saturday: Junior Pool Relay'
        result = {'status': 'success', 'events': [self.event]}
        for reply in ('The junior relay is at 5 PM.', 'SATURDAY junior pool relay starts at 5 PM.'):
            with self.subTest(reply=reply):
                card = self.run_read(result, ask='When is the relay?', message=reply)['card']
                self.assertEqual(card['parts'][0]['id'], self.event['id'])
        self.assertIsNone(self.run_read(result, ask='When is the concert?',
                                       message="I couldn't find the concert.")['card'])
        for ask in ("What's on today?", 'Show me the family schedule for Thursday'):
            with self.subTest(ask=ask):
                day_card = self.run_read(result, ask=ask, message='There is one event.')['card']
                self.assertEqual(day_card['params']['scope'], 'family')

    def test_router_uses_the_event_for_a_drive_assigned_to_someone_else(self):
        for name, assignment in (('get_calendar_events', {'assigned_driver': 'Other Driver'}),
                                 ('get_drive_digest', {'driver_id': 'other-driver'})):
            with self.subTest(tool=name):
                result = {'events': [{**self.event, **assignment}]}
                card = self.run_read(result, name=name, ask='Who can drive to Swimming?',
                                     message='Other Driver is driving to Swimming.')['card']
                self.assertEqual(card['parts'][0]['id'], self.event['id'])

    def test_single_drive_event_keeps_plan_card(self):
        card = self.run_read({'events': [self.event]}, name='get_drive_digest',
                             args={'target_date': '2026-12-11'})['card']
        self.assertEqual(card['kind'], 'app_card')
        self.assertEqual(card['card'], 'plan_day')
        self.assertEqual(card['params'], {'date': '2026-12-11'})

    def test_family_drive_ask_needs_the_event_title_to_select_the_event(self):
        for name, args, assignment in (
                ('get_calendar_events', {'start_date': '2026-12-10', 'end_date': '2026-12-10'},
                 {'assigned_driver': 'Other Driver'}),
                ('get_drive_digest', {'target_date': '2026-12-10'}, {'driver_id': 'other-driver'})):
            with self.subTest(tool=name):
                result = {'events': [{**self.event, **assignment}]}
                for reply in ('Other has one drive at 5:00 PM.', 'Other is driving to Swimming.'):
                    card = self.run_read(result, name=name, args=args, ask="Who's driving today?",
                                         message=reply)['card']
                    self.assertEqual((card['card'], card['params']), ('plan_day', {'date': '2026-12-10'}))

    def test_family_week_uses_the_range_card_with_one_event(self):
        args = {'start_date': '2026-12-10', 'end_date': '2026-12-16'}
        for ask in ('What does our week look like?', 'What does the week look like?',
                    'Show the family week', "What's on this week?"):
            with self.subTest(ask=ask):
                card = self.run_read({'events': [self.event]}, args=args, ask=ask)['card']
                self.assertEqual((card['card'], card['params']), ('day', {
                    'date': '2026-12-10', 'through': '2026-12-16', 'scope': 'family'}))
        for ask in ('What does my day look like?', 'What does my week look like?', 'Show my week'):
            self.assertFalse(attached_cards._whole_day_ask(ask))

    def test_several_calls_of_same_read_use_last(self):
        calls = [{'name': 'get_calendar_events', 'arguments': {'start_date': d, 'end_date': d}}
                 for d in ('2026-12-10', '2026-12-11')]
        self.assertEqual(self.run_read({'status': 'success', 'events': [self.event]}, calls=calls)['card']['params'],
                         {'date': '2026-12-11', 'scope': 'family'})

    def test_other_tool_even_failed_prevents_fallback(self):
        from services import attached_cards
        read = {'get_calendar_events:{}': {'status': 'success', 'events': [self.event]}}
        for name, result in [('list_chores', {'status': 'success', 'chores': []}),
                             ('delete_event', {'status': 'success'}),
                             ('list_chores', {'error': 'failed'}), ('report_gap', {'status': 'success'})]:
            with self.subTest(name=name, result=result):
                self.assertIsNone(attached_cards.from_results({**read, name + ':{}': result}, self.actor))

    def test_router_read_plus_other_tool_does_not_attach(self):
        calls = [{'name': 'get_calendar_events', 'arguments': {}}, {'name': 'list_chores', 'arguments': {}}]
        for result in ({'status': 'success', 'chores': []}, {'status': 'error', 'message': 'Unavailable'}):
            with patch.object(tools, 'list_chores', return_value=result):
                self.assertIsNone(self.run_read({'status': 'success', 'events': [self.event]}, calls=calls)['card'])

    def test_read_then_gap_escalates_without_attaching_card(self):
        calls = [{'name': 'get_calendar_events', 'arguments': {}},
                 {'name': 'report_gap', 'arguments': {'kind': 'cannot', 'summary': 'No coaching data'}}]
        replies = [{'tool_calls': calls}, {'message': 'I cannot find the coach.'},
                   {'message': 'The coach is listed on the pool website.'}]
        with patch.object(router, 'call_gemma_with_fallback', side_effect=replies) as model, \
                patch.object(tools, 'get_calendar_events', return_value={'status': 'success', 'events': [self.event]}), \
                patch.object(router, 'get_calendar_events', return_value={'status': 'success', 'events': [self.event]}):
            answer = router.process_agent_request('Who coaches swimming?', source='family', acting_member=self.actor)
        self.assertIsNone(answer['card'])
        self.assertEqual(model.call_count, 3)
        self.assertEqual(model.call_args.kwargs.get('tier'), 'heavy')

    def test_default_reply_has_no_card_and_still_escalates(self):
        replies = [{'tool_calls': [{'name': 'get_calendar_events', 'arguments': {}}]},
                   {'message': router.DEFAULT_AGENT_MESSAGE}, {'message': 'The event is Swimming.'}]
        with patch.object(router, 'call_gemma_with_fallback', side_effect=replies) as model, \
                patch.object(tools, 'get_calendar_events', return_value={'status': 'success', 'events': [self.event]}), \
                patch.object(router, 'get_calendar_events', return_value={'status': 'success', 'events': [self.event]}):
            answer = router.process_agent_request('Tell me about swimming.', source='family', acting_member=self.actor)
        self.assertIsNone(answer['card'])
        self.assertEqual(model.call_count, 3)
        self.assertEqual(model.call_args.kwargs.get('tier'), 'heavy')

    def test_dirty_and_held_turns_do_not_attach(self):
        result = {'status': 'success', 'events': [self.event], 'control_held': True}
        self.assertIsNone(self.run_read(result)['card'])
        calls = [{'name': 'get_calendar_events', 'arguments': {}},
                 {'name': 'assign_driver_to_event_fuzzy', 'arguments': {}}]
        with patch.object(tools, 'assign_driver_to_event_fuzzy', return_value={'status': 'success'}):
            answer = self.run_read({'status': 'success', 'events': [self.event]}, calls=calls)
        self.assertTrue(answer['schedule_dirty'])
        self.assertIsNone(answer['card'])

    def test_model_error_after_read_does_not_attach(self):
        replies = [{'tool_calls': [{'name': 'get_calendar_events', 'arguments': {}}]}, {'error': 'Unavailable'}]
        with patch.object(router, 'call_gemma_with_fallback', side_effect=replies), \
                patch.object(router, 'get_calendar_events', return_value={'status': 'success', 'events': [self.event]}):
            answer = router.process_agent_request('Swimming?', source='family', acting_member=self.actor)
        self.assertEqual(answer['status'], 'error')
        self.assertIsNone(answer.get('card'))

    def test_helpers_and_guests_get_actions_and_meal_but_no_built_card(self):
        from services import attached_cards, meals
        for role in ('helper', 'guest'):
            actor = {'id': role, 'role': role, 'scope': {'sees_people': 'everyone',
                     'overrides': {'meals.plan': 'all', 'calendar.events': 'all'}}}
            with self.subTest(role=role):
                result = {'status': 'success', 'events': [self.event]}
                self.assertIsNone(self.run_read(result, actor=actor)['card'])
                action = tools.handle_open_on_phone({'kind': 'route', 'target': 'event-one'}, actor=actor)
                self.assertIn('device_action', action)
                self.assertNotIn('card', action)
                storage.dishes_table.truncate()
                storage.dishes_table.insert({'id': 'soup', 'name': 'Soup'})
                plate = {'status': 'success', 'date': '2026-12-10', 'dishes': [{'id': 'soup', 'name': 'Soup'}]}
                self.assertEqual(self.run_read(plate, name='get_tonights_plate', actor=actor)['card']['card'], 'meal')
                with patch.object(meals, 'showing_plate', return_value={'dishes': []}):
                    self.assertIsNone(attached_cards.from_results({'suggest_dinner:{}': plate}, actor))

    def test_route_header_converts_utc_and_omits_all_day_clock(self):
        from services import tz
        with patch.object(tz, 'zone_name', return_value='America/New_York'):
            self.event['start'] = '2026-12-11T00:30:00Z'
            result = tools.handle_open_on_phone({'kind': 'route', 'target': 'event-one'}, actor=self.actor)
            self.assertEqual(result['card']['header']['line'], 'Thursday 7:30 PM')
            for start in ('2026-12-10', '2026-12-10T00:00:00', '2026-12-10T00:00:00Z',
                          '2026-12-10T00:00:00+09:00'):
                self.event['start'] = start
                for flag in ('all_day', 'is_all_day'):
                    with self.subTest(start=start, flag=flag):
                        self.event[flag] = True
                        result = tools.handle_open_on_phone({'kind': 'route', 'target': 'event-one'}, actor=self.actor)
                        self.assertEqual(result['card']['header']['line'], 'Thursday')
                        del self.event[flag]

    def test_hidden_record_stays_out_of_app_fallback_and_panel_child_failure_get_none(self):
        result = {'status': 'success', 'events': [self.event]}
        with patch.object(storage, 'get_cached_schedule', return_value={'events': []}):
            fallback = self.run_read(result)['card']
            self.assertEqual(fallback['card'], 'day')
            self.assertNotIn('parts', fallback)
        self.assertIsNone(self.run_read(result, at_panel=True)['card'])
        self.assertIsNone(self.run_read(result, actor={'id': 'kid', 'role': 'child'})['card'])
        self.assertIsNone(self.run_read({'status': 'error', 'events': [self.event]})['card'])

    def test_plate_uses_meal_card_suggestion_uses_dish(self):
        from services import meals
        storage.dishes_table.truncate()
        storage.dishes_table.insert({'id': 'soup', 'name': 'Soup', 'finish_mins': 10})
        result = {'status': 'success', 'date': '2026-12-10', 'dishes': [storage.get_dish('soup')]}
        answer = self.run_read(result, name='get_tonights_plate')
        self.assertEqual(answer['card']['card'], 'meal')
        self.assertEqual(answer['card']['params'], {'date': '2026-12-10'})
        with patch.object(meals, 'showing_plate', return_value={'dishes': []}):
            answer = self.run_read(result, name='suggest_dinner')
        self.assertEqual(answer['card']['parts'][0]['type'], 'dish')
        with patch.object(meals, 'showing_plate', return_value=result):
            self.assertEqual(self.run_read(result, name='suggest_dinner')['card']['card'], 'meal')

    def test_router_settles_shown_and_attached_day_cards(self):
        args = {'start_date': '2026-12-10', 'end_date': '2026-12-12'}
        own = {'name': 'get_days', 'arguments': args}
        show = {'name': 'show_card', 'arguments': {'card': 'day', 'line': 'Here is your schedule.',
                'params': {'date': args['start_date'], 'through': args['end_date'], 'scope': 'family'}}}
        family = {'name': 'get_calendar_events', 'arguments': args}
        days = {'status': 'success', 'days': [{}]}
        for calls, title, scope in (([own, show], 'Your week', None),
                                    ([own], 'Your week', None),
                                    ([own, family, show], 'Your week', None)):
            with self.subTest(calls=calls):
                answer = self.run_read(days, calls=calls, ask='What does my week look like?',
                                       results={'get_calendar_events': {'events': [self.event]}})
                self.assertEqual(answer['card']['title'], title)
                self.assertEqual(answer['card']['params'].get('scope'), scope)
                self.assertEqual(answer['card']['params']['through'], args['end_date'])

    def test_chores_reply_on_chat_surfaces(self):
        import main
        storage.add_member({'id': 'casey', 'name': 'Casey Example', 'role': 'child'})
        result = {'status': 'success', 'chores': [{'id': 'c', 'state': 'claimed'}],
                  'message': 'Chores:\n- Water the plants (Casey)\n- Put away the towels',
                  'summary': '1 chore open, 1 claimed.'}
        dm = {'id': 'chores-dm', 'kind': 'dm', 'member_ids': [self.actor['id'], 'argyle']}
        group = {'id': 'family-chores', 'kind': 'family'}
        for channel, at_panel, ask, expected in (
                (dm, False, 'What chores are open?', 'summary'),
                (group, False, 'What chores are open?', 'message'),
                (dm, True, 'What chores are open?', 'message'),
                (dm, False, 'What are my chores?', 'message'),
                (dm, False, 'What chores do I have?', 'message'),
                (dm, False, 'Which chores are mine?', 'message'),
                (dm, False, 'Any chores for me?', 'message'),
                (dm, False, 'What chore is he on?', 'message'),
                (dm, False, 'What chore is she on?', 'message'),
                (dm, False, 'What chores are they doing?', 'message'),
                (dm, False, 'What are his chores?', 'message'),
                (dm, False, 'What are her chores?', 'message'),
                (dm, False, 'Which chores are hers?', 'message'),
                (dm, False, 'What are their chores?', 'message'),
                (dm, False, 'Which chores are theirs?', 'message'),
                (dm, False, 'Are there chores for him?', 'message'),
                (dm, False, 'Are there chores for them?', 'message'),
                (dm, False, 'What chore is Casey on?', 'message')):
            with self.subTest(channel=channel['kind'], at_panel=at_panel, ask=ask):
                call = {'name': 'list_chores', 'arguments': {}}
                with patch.object(router, 'call_gemma_with_fallback', return_value={'tool_calls': [call]}), \
                        patch.object(tools, 'list_chores', return_value=result), \
                        patch.object(tools, '_post_chat_message') as post:
                    main._run_argyle_mention(channel, self.actor, ask, at_panel=at_panel)
                self.assertEqual(post.call_args.args[2], result[expected])
                if at_panel:
                    self.assertIsNone(post.call_args.kwargs['card'])
                elif channel == dm:
                    self.assertEqual(post.call_args.kwargs['card']['card'], 'chores')

    def test_chores_reply_stays_full_on_kitchen_voice(self):
        from services.voice_identity import VoiceContext
        context = VoiceContext('ha', 'assist_satellite.test', 'request', 'run')
        call = {'name': 'list_chores', 'arguments': {}}
        result = {'status': 'success', 'chores': [{'id': 'c', 'state': 'open'}],
                  'message': 'Open chores:\n- Water the plants', 'summary': '1 chore open.'}
        with patch.object(VoiceContext, 'actor', return_value=self.actor), \
                patch.object(router, 'call_gemma_with_fallback', return_value={'tool_calls': [call]}), \
                patch.object(tools, 'list_chores', return_value=result):
            answer = router.process_agent_request('What chores are open?', source='voice', voice_context=context)
        self.assertEqual(answer['message'], result['message'])
        self.assertIsNone(answer['card'])

    def test_suggestion_returns_dish_ids_instead_of_legacy_meal_ids(self):
        from services import meals
        dish = {'id': 'dish-soup', 'name': 'Soup', 'finish_mins': 10}
        fit = {'id': 'legacy-meal', 'name': 'Soup night', 'dishes': [dish], 'finish_mins': 10}
        with patch.object(meals, 'eating_plan', return_value={'cook_window_mins': 30}), \
                patch.object(meals, 'meals_that_fit', return_value={'fits': [fit]}):
            result = tools.suggest_dinner('2026-12-10', acting_member=self.actor)
        self.assertEqual(result['dishes'], [dish])

    def test_board_attaches_only_if_still_visible(self):
        from services import boards
        with patch.object(boards, 'get', return_value={'id': 'b', 'title': 'Ideas', 'project_id': 'p'}), \
                patch.object(boards, 'can_see', return_value=True):
            answer = self.run_read({'status': 'success', 'board_id': 'b'}, name='board_view')
            self.assertEqual(answer['card']['parts'][0]['data']['title'], 'Ideas')
            with patch.object(boards, 'can_see', return_value=False):
                self.assertIsNone(self.run_read({'status': 'success', 'board_id': 'b'}, name='board_view')['card'])

    def test_voice_never_attaches(self):
        from services.voice_identity import VoiceContext
        context = VoiceContext('ha', 'assist_satellite.test', 'request', 'run')
        replies = [{'tool_calls': [{'name': 'get_calendar_events', 'arguments': {
            'start_date': '2026-12-10', 'end_date': '2026-12-10'}}]}, {'message': 'Swimming at five.'}]
        with patch.object(VoiceContext, 'actor', return_value=self.actor), \
                patch.object(router, 'call_gemma_with_fallback', side_effect=replies), \
                patch.object(tools, 'get_calendar_events', return_value={'status': 'success', 'events': [self.event]}):
            answer = router.process_agent_request('When is swimming?', source='voice', voice_context=context)
        self.assertIsNone(answer['card'])

    def test_dm_posts_attached_card(self):
        import main
        channel = {'id': 'answer-dm', 'kind': 'dm', 'member_ids': [self.actor['id'], 'argyle']}
        replies = [{'tool_calls': [{'name': 'get_calendar_events', 'arguments': {
            'start_date': '2026-12-10', 'end_date': '2026-12-10'}}]}, {'message': 'Swimming at five.'}]
        with patch.object(router, 'call_gemma_with_fallback', side_effect=replies), \
                patch.object(router, 'get_calendar_events', return_value={'status': 'success', 'events': [self.event]}), \
                patch.object(storage, 'get_channel_messages', return_value=[]), \
                patch.object(tools, '_post_chat_message') as post:
            main._run_argyle_mention(channel, self.actor, 'When is swimming?')
        self.assertEqual(post.call_args.kwargs['card']['parts'][0]['data']['title'], 'Swimming')

    def test_route_has_resolved_event_or_free_text_place_card(self):
        result = tools.handle_open_on_phone({'kind': 'route', 'target': 'event-one'}, actor=self.actor)
        self.assertEqual(result['card']['parts'][0]['type'], 'place')
        self.assertEqual(result['card']['parts'][0]['data']['address'], 'Pool')
        self.assertEqual(result['card']['header']['line'], 'Thursday 5:00 PM')
        with patch.object(tools, 'get_travel_time', return_value={'status': 'success', 'travel_mins': 12}):
            result = tools.handle_open_on_phone({'kind': 'route', 'target': ' 10 Main Street '}, actor=self.actor)
        part = result['card']['parts'][0]
        self.assertIn('place_id', part)
        self.assertEqual(result['card']['header'], {'title': '10 Main Street'})
        self.assertEqual(part['data']['directions'], result['device_action'])
        self.assertEqual(part['data']['drive_mins'], 12)
        self.event['id'] = LONG_EVENT_ID
        self.event['location'] = '12 Oak St, Springfield'
        result = tools.handle_open_on_phone({'kind': 'route', 'target': '12 Oak St'}, actor=self.actor)
        self.assertEqual(result['card']['parts'][0]['event_id'], LONG_EVENT_ID)
        self.assertEqual(result['card']['parts'][0]['data']['directions'], result['device_action'])
        self.assertNotIn('card', tools.handle_open_on_phone({'kind': 'route', 'target': ''}, actor=self.actor))
        self.assertNotIn('card', tools.handle_open_on_phone({'kind': 'route', 'target': '10 Main Street'},
                                                         actor={'id': 'kid', 'role': 'child'}))
        replies = [{'tool_calls': [{'name': 'open_on_phone', 'arguments': {'kind': 'route', 'target': LONG_EVENT_ID}}]}]
        with patch.object(router, 'call_gemma_with_fallback', side_effect=replies):
            answer = router.process_agent_request('Directions please.', source='family', acting_member=self.actor)
        self.assertEqual(answer['card']['parts'][0]['data']['title'], 'Swimming')
        self.assertEqual(answer['device_action']['kind'], 'route')

    def test_vague_event_location_keeps_full_address_on_button_and_card(self):
        from services import phone_actions
        target = 'Starbucks, 100 Main St, Springfield'
        self.event['location'] = 'Starbucks'
        with patch.object(tools, 'get_travel_time', return_value={'status': 'error'}):
            result = tools.handle_open_on_phone({'kind': 'route', 'target': target}, actor=self.actor)
        part = result['card']['parts'][0]
        self.assertIn('place_id', part)
        self.assertEqual(part['data']['address'], target)
        self.assertEqual(part['data']['directions'], result['device_action'])
        self.assertEqual(result['device_action']['url'], phone_actions.route_url(target, 'google'))

    def test_house_event_scope_exemption_matches_button_and_card(self):
        from services import access, scope
        # HOUSE remains allowed even if its configured reach ever becomes NONE.
        real_reach = scope.reach
        with patch.object(scope, 'reach', side_effect=lambda viewer, *a, **kw:
                          scope.NONE if access.is_house(viewer) else real_reach(viewer, *a, **kw)):
            result = tools.handle_open_on_phone({'kind': 'route', 'target': 'Swimming'},
                                                actor=self.actor, schedule_viewer=access.HOUSE)
        self.assertEqual(result['card']['parts'][0]['event_id'], self.event['id'])
        self.assertEqual(result['card']['parts'][0]['data']['directions'], result['device_action'])


if __name__ == '__main__':
    unittest.main()
