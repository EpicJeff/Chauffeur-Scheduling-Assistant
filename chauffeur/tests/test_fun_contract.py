"""Contracts for fun ideas: real free time, real places, nothing invented.

Plan: docs/design/argyle-joy-and-character-plan.md (piece 2).
Run from chauffeur/: python tests/test_fun_contract.py
"""
import unittest
from datetime import date, datetime
from unittest.mock import patch

from harness import check  # noqa: F401 (isolates storage under TEMP)
from fastapi.testclient import TestClient

import main
from services import agent_tools_v2 as tools, app_cards, storage

SATURDAY = date(2026, 12, 19)
NOW = datetime(2026, 12, 19, 9, 0)
VIEW_KEYS = {'id', 'batch', 'title', 'kind', 'minutes', 'minutes_label', 'why', 'fits', 'place', 'window',
             'people', 'source', 'check', 'state', 'mine', 'can_plan'}
PARK = {'name': 'Invented Park', 'address': 'Invented Park, 1 Sample Road, Exampleton, Kansas 00000, United States',
        'distance_meters': 3218, 'lat': 1.0, 'lon': 2.0}
FAR = {**PARK, 'name': 'Invented Zoo', 'distance_meters': 400000}


def candidate(title, kind='home', **extra):
    return {'title': title, 'kind': kind, 'minutes': 60, 'outdoor': False, 'why': 'You both like making things.',
            'place_query': '', 'event': None, **extra}


def busy(eid, start, end, calendar='kid-cal', **extra):
    return {'id': eid, 'title': eid, 'start': f'{SATURDAY}T{start}:00', 'end': f'{SATURDAY}T{end}:00',
            'calendar_ids': [calendar], **extra}


class Base(unittest.TestCase):
    def setUp(self):
        from services import fun
        self.fun = fun
        schedule_date = patch('services.day_range.date', wraps=date)
        schedule_date.start().today.return_value = SATURDAY
        self.addCleanup(schedule_date.stop)
        for table in (storage.members_table, storage.passengers_table, storage.drivers_table,
                      storage.fun_ideas_table, storage.requests_table):
            table.truncate()
        storage.add_member({'id': 'adult', 'name': 'Avery Test', 'role': 'adult', 'driver_id': 'driver'})
        storage.add_member({'id': 'child', 'name': 'Casey Test', 'role': 'child', 'passenger_id': 'pax',
                            'birthdate': '2014-01-01'})
        storage.add_member({'id': 'helper', 'name': 'Robin Test', 'role': 'helper'})
        storage.add_driver({'id': 'driver', 'name': 'Avery Test', 'color_code': '#000', 'calendar_ids': ['adult-cal']})
        storage.passengers_table.insert({'id': 'pax', 'name': 'Casey Test', 'calendar_ids': ['kid-cal']})
        self.adult, self.child, self.helper = (storage.get_member(i) for i in ('adult', 'child', 'helper'))
        storage.set_cached_schedule({'events': [], 'assignments': {}})
        self.model = self.start('services.model_pools.call_pool_json', return_value={'ideas': []})
        self.start('services.model_pools.credentials', return_value=('test-model', 'test-key'))
        self.search = self.start('services.maps.search_places', return_value=[dict(PARK)])
        self.start('services.maps.get_home_location', return_value='1 Private Lane, Exampleton, Kansas 00000')
        self.research = self.start('services.web.research', return_value={'status': 'disabled'})
        self.page = self.start('services.web.read_page', return_value=None)
        self.weather = self.start('services.ha_api.get_weather_forecast', return_value=[])
        self.insert = self.start('services.calendar.insert_event', return_value='google-1')
        self.start('services.calendar.get_calendar_timezone', return_value='America/Chicago')
        self.start('services.maps.resolve_routable_location', side_effect=lambda value: value)
        self.start('services.requests._dm')
        self.start('main.trigger_background_refresh')
        self.start('services.fun._now', return_value=NOW)

    def start(self, target, **kwargs):
        p = patch(target, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def settings(self, **values):
        real = storage.get_settings() or {}
        self.start('services.storage.get_settings', return_value={**real, 'default_calendar_id': 'family-cal', **values})

    def suggest(self, *ideas, viewer=None, **kwargs):
        self.model.return_value = {'ideas': list(ideas)}
        return self.fun.suggest(viewer or self.adult, **{'when': 'today', 'now': NOW, **kwargs})

    def titles(self, result):
        return [i['title'] for i in result['ideas']]


class Windows(Base):
    def spans(self, people=('adult', 'child'), day=SATURDAY, now=NOW):
        return [(w['start'], w['end']) for w in self.fun.windows(list(people), day, day, self.adult, now=now)]

    def test_shared_free_time_leaves_room_to_travel(self):
        storage.set_cached_schedule({'events': [busy('game', '10:00', '12:00', location='Test field'),
                                                busy('call', '15:00', '16:00', 'adult-cal')],
                                     'assignments': {}})
        self.assertEqual(self.spans(), [('12:30', '15:00'), ('16:00', '21:00')])
        self.assertEqual(self.spans(['adult']), [('09:00', '15:00'), ('16:00', '21:00')])

    def test_all_day_rows_do_not_block(self):
        storage.set_cached_schedule({'events': [{'id': 'birthday', 'title': 'Birthday', 'start': str(SATURDAY),
                                                 'end': '2026-12-20', 'all_day': True, 'calendar_ids': ['kid-cal']}],
                                     'assignments': {}})
        self.assertEqual(self.spans(), [('09:00', '21:00')])

    def test_school_day_keeps_a_child_busy(self):
        friday = date(2026, 12, 18)
        with patch('services.school.school_in_session', return_value=True), \
                patch('services.day_range.date', wraps=date) as today:
            today.today.return_value = friday
            now = datetime(2026, 12, 18, 7, 0)
            self.assertEqual(self.spans(day=friday, now=now), [('15:30', '21:00')])
            self.assertEqual(self.spans(['adult'], day=friday, now=now), [('08:00', '21:00')])


class Suggest(Base):
    def test_one_of_each_kind_with_a_real_place(self):
        result = self.suggest(candidate('Build a fort'), candidate('Paint rocks'),
                              candidate('Fly a kite', 'nearby', outdoor=True, place_query='invented park'),
                              candidate('See the animals', 'bigger', place_query='invented park'))
        self.assertEqual(result['status'], 'success')
        self.assertEqual([i['kind'] for i in result['ideas']], ['home', 'nearby', 'bigger'])
        for idea in result['ideas']:
            self.assertEqual(set(idea), VIEW_KEYS)
            self.assertEqual((idea['state'], idea['mine'], idea['can_plan']), ('offered', True, 'add'))
        near = result['ideas'][1]
        self.assertEqual((near['place']['name'], near['place']['distance'], near['place']['short_address']),
                         ('Invented Park', '2.0 mi', '1 Sample Road, Exampleton'))
        self.assertEqual(near['check'], 'Check opening hours before you go.')
        self.assertIn('Build a fort', result['message'])
        self.assertNotIn('Build a fort', result['summary'])
        self.assertEqual(self.model.call_count, 1)

    def test_a_place_the_search_did_not_find_is_dropped(self):
        for found in ([], [dict(FAR)], [{**PARK, 'name': 'Kite Road'}]):
            with self.subTest(found=found):
                self.search.return_value = found
                result = self.suggest(candidate('Build a fort'),
                                      candidate('See the animals', 'nearby', place_query='invented zoo'))
                self.assertEqual(self.titles(result), ['Build a fort'])

    def test_no_made_up_prices_or_hours(self):
        for why in ('Only $5 each.', 'It is open until 8.', 'Doors open at 6 PM.', 'Entry is free on Saturdays.'):
            with self.subTest(why=why):
                result = self.suggest(candidate('Build a fort', why=why))
                self.assertEqual((self.titles(result), result['ideas'][0]['why']), (['Build a fort'], ''))

    def test_dated_event_needs_its_page(self):
        self.settings(web_research_enabled=True)
        url = 'https://example.org/lights'
        self.research.return_value = {'status': 'ok', 'answer': 'Lantern Walk is on December 19.', 'facts': [],
                                      'sources': [{'title': 'Lantern Walk', 'url': url}]}
        walk = candidate('Go to the Lantern Walk', 'nearby', place_query='invented park',
                         event={'title': 'Lantern Walk', 'date': str(SATURDAY), 'url': url})
        self.page.return_value = 'The Lantern Walk returns on Saturday, December 19, 2026.'
        idea = self.suggest(walk)['ideas'][0]
        self.assertEqual(idea['source'], {'title': 'Lantern Walk', 'url': url})
        for page, link in ((None, url), ('The Lantern Walk was on December 5, 2026.', url),
                           ('Craft fair, December 19, 2026.', url), (self.page.return_value, 'https://example.org/made-up')):
            with self.subTest(page=page, link=link):
                self.page.return_value = page
                self.assertEqual(self.suggest({**walk, 'event': {**walk['event'], 'url': link}})['ideas'], [])
        question = self.research.call_args.args[0]
        self.assertIn('Exampleton', question)
        self.assertNotIn('Private Lane', question)

    def test_no_web_look_up_when_off_or_at_home(self):
        self.settings(web_research_enabled=False)
        self.suggest(candidate('Build a fort'))
        self.settings(web_research_enabled=True)
        self.suggest(candidate('Build a fort'), setting='home')
        self.suggest(candidate('Build a fort'), minutes=30)
        self.research.assert_not_called()

    def test_weather_and_length_must_fit(self):
        self.weather.side_effect = lambda entity=None, kind='daily': [
            {'datetime': f'{SATURDAY}T{h:02}:00:00', 'condition': 'rainy', 'temperature': 50,
             'precipitation_probability': 90} for h in range(24)] if kind == 'hourly' else [
            {'datetime': str(SATURDAY), 'condition': 'rainy', 'temperature': 50, 'templow': 40,
             'precipitation_probability': 90}]
        result = self.suggest(candidate('Fly a kite', outdoor=True), candidate('Long puzzle', minutes=300),
                              candidate('Build a fort', minutes=30), minutes=45)
        self.assertEqual(self.titles(result), ['Build a fort'])

    def test_no_names_or_home_address_reach_the_model(self):
        self.suggest(candidate('Build a fort'))
        sent = ' '.join(str(a) for a in self.model.call_args.args) + str(self.model.call_args.kwargs)
        for private in ('Avery', 'Casey', 'Private Lane'):
            self.assertNotIn(private, sent)

    def test_without_a_model_saved_ideas_still_answer(self):
        self.fun.add_own(self.child, title='Board game night', kind='home', minutes=60)
        for reply in ({'error': 'no key'}, None):
            self.model.return_value = reply
            result = self.fun.suggest(self.adult, when='today', now=NOW)
            self.assertEqual((result['status'], self.titles(result)), ('success', ['Board game night']))
            self.assertTrue(result['note'])

    def test_people_the_viewer_cannot_see_are_never_named(self):
        storage.update_member('adult', {'scope': {'sees_people': {'kind': 'chosen', 'ids': []}}})
        result = self.suggest(candidate('Build a fort'), viewer=storage.get_member('adult'))
        self.assertEqual([p['id'] for p in result['ideas'][0]['people']], ['adult'])


class Choices(Base):
    def test_another_uses_a_spare_without_a_model_call(self):
        result = self.suggest(*(candidate(t) for t in ('One', 'Two', 'Three', 'Four')))
        self.assertEqual(self.titles(result), ['One', 'Two', 'Three'])
        first = result['ideas'][0]['id']
        self.assertEqual(self.fun.another(first, self.adult)['idea']['title'], 'Four')
        done = self.fun.another(result['ideas'][1]['id'], self.adult)
        self.assertIsNone(done['idea'])
        self.assertTrue(done['note'])
        self.assertEqual(self.model.call_count, 1)

    def test_not_for_us_is_not_offered_again(self):
        idea = self.suggest(candidate('Build a fort'))['ideas'][0]
        self.fun.decline(idea['id'], self.adult)
        self.assertEqual(self.titles(self.suggest(candidate('Build a Fort!'), candidate('Paint rocks'))), ['Paint rocks'])

    def test_offers_are_private_and_saved_ideas_are_shared(self):
        idea = self.suggest(candidate('Build a fort'))['ideas'][0]
        self.assertEqual(self.fun.listing(self.child, batch=idea['batch'])['ideas'], [])
        self.assertEqual(self.fun.save(idea['id'], self.child)['status'], 'error')
        self.fun.save(idea['id'], self.adult)
        seen = self.fun.listing(self.child)['saved'][0]
        self.assertEqual((seen['title'], seen['why'], seen['fits'], seen['mine']), ('Build a fort', '', '', False))


class Plan(Base):
    def setUp(self):
        super().setUp()
        self.settings()

    def test_one_confirming_tap_adds_one_event(self):
        idea = self.suggest(candidate('Fly a kite', 'nearby', place_query='invented park'))['ideas'][0]
        asked = self.fun.plan(idea['id'], self.adult, start=f'{SATURDAY}T13:00')
        self.assertEqual((asked['status'], asked['action']), ('confirm', 'add'))
        self.assertEqual((asked['event']['title'], asked['event']['start'], asked['event']['end']),
                         ('Fly a kite', '13:00', '14:00'))
        self.insert.assert_not_called()
        for _ in range(2):
            done = self.fun.plan(idea['id'], self.adult, start=f'{SATURDAY}T13:00', confirm=True)
            self.assertEqual((done['status'], done['idea']['state']), ('success', 'planned'))
        self.assertEqual(self.insert.call_count, 1)
        calendar_id, body = self.insert.call_args.args
        self.assertEqual((calendar_id, body['summary'], body['location']), ('family-cal', 'Fly a kite', PARK['address']))
        self.assertTrue(body['start']['dateTime'].startswith(f'{SATURDAY}T13:00'))
        self.assertEqual(storage.get_event_config('google-1')['passenger_ids'], ['pax'])

    def test_refused_calendar_leaves_the_idea_alone(self):
        idea = self.suggest(candidate('Build a fort'))['ideas'][0]
        self.insert.return_value = None
        self.assertEqual(self.fun.plan(idea['id'], self.adult, confirm=True)['status'], 'error')
        self.assertEqual(self.fun.listing(self.adult, batch=idea['batch'])['ideas'][0]['state'], 'offered')

    def test_childs_pick_goes_to_a_parent(self):
        from services import requests
        idea = self.suggest(candidate('Build a fort'), viewer=self.child)['ideas'][0]
        self.assertEqual(idea['can_plan'], 'ask')
        self.assertEqual(self.fun.plan(idea['id'], self.child)['action'], 'ask')
        sent = self.fun.plan(idea['id'], self.child, confirm=True)
        self.assertEqual((sent['status'], sent['idea']['state']), ('success', 'asked'))
        self.insert.assert_not_called()
        row = storage.requests_table.all()[0]
        self.assertEqual((row['kind'], row['subject_ref']), ('fun_plan', idea['id']))
        self.assertEqual(requests.decide(row['id'], True, 'child')['status'], 'error')
        self.insert.return_value = None
        self.assertEqual(requests.decide(row['id'], True, 'adult')['status'], 'error')
        self.assertEqual(storage.get_request(row['id'])['status'], 'open')
        self.insert.return_value = 'google-1'
        answer = requests.decide(row['id'], True, 'adult')
        self.assertEqual((answer['status'], answer['schedule_dirty']), ('success', True))
        self.assertEqual(self.fun.listing(self.child)['planned'][0]['title'], 'Build a fort')

    def test_a_no_returns_it_to_saved(self):
        from services import requests
        idea = self.suggest(candidate('Build a fort'), viewer=self.child)['ideas'][0]
        self.fun.plan(idea['id'], self.child, confirm=True)
        requests.decide(storage.requests_table.all()[0]['id'], False, 'adult')
        self.assertEqual(self.fun.listing(self.child)['saved'][0]['state'], 'saved')


class Routes(Base):
    def test_audience_and_round_trip(self):
        client = TestClient(main.app)
        for who in ('helper', None):
            with patch.object(main, '_acting_id', return_value=who):
                self.assertEqual(client.get('/api/fun').status_code, 403)
                self.assertEqual(client.post('/api/fun', json={'title': 'X'}).status_code, 403)
        with patch.object(main, '_acting_id', return_value='child'):
            made = client.post('/api/fun', json={'title': 'Board game night', 'kind': 'home', 'minutes': 90})
            self.assertEqual(made.status_code, 200, made.text)
            idea = made.json()['idea']
            self.assertEqual((idea['minutes_label'], idea['state']), ('1 h 30 min', 'saved'))
            listed = client.get('/api/fun').json()
            self.assertEqual(set(listed), {'ideas', 'saved', 'planned', 'web'})
            self.assertEqual([i['id'] for i in listed['saved']], [idea['id']])
            self.assertEqual(client.post('/api/fun', json={'title': '  '}).status_code, 400)
        with patch.object(main, '_acting_id', return_value='adult'):
            self.assertEqual(client.delete(f"/api/fun/{idea['id']}").status_code, 200)
            self.assertEqual(client.delete(f"/api/fun/{idea['id']}").status_code, 404)


class Argyle(Base):
    def test_card(self):
        card = app_cards.message_card('fun', {'batch': 'b1'})
        self.assertEqual((card['title'], card['params']), ('Something fun', {'batch': 'b1'}))

    def test_tool_returns_ideas_and_plan_never_writes(self):
        self.model.return_value = {'ideas': [candidate('Build a fort'), candidate('Paint rocks')]}
        result = tools.execute_tool('fun', {'when': 'today'}, actor=self.adult)
        self.assertEqual((result['status'], len(result['ideas'])), ('success', 2), result)
        planned = tools.execute_tool('fun', {'action': 'plan', 'idea': 'second'}, actor=self.adult)
        self.assertEqual(planned['card']['params'], {'batch': result['batch'], 'idea': result['ideas'][1]['id']})
        self.insert.assert_not_called()
        saved = tools.execute_tool('fun', {'action': 'save', 'idea': 'build a fort'}, actor=self.adult)
        self.assertEqual(saved['idea']['state'], 'saved')


if __name__ == '__main__':
    unittest.main()
