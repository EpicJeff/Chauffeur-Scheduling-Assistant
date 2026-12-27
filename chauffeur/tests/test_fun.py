"""Service regressions for the fun ideas and calendar paths."""
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import Mock

from fastapi.testclient import TestClient

from test_fun_contract import Base, NOW, PARK, SATURDAY, busy, candidate
import main
from services import maps, storage

_SEARCH_PLACES = maps.search_places


class FunRegressions(Base):
    def test_nighttime_now_uses_the_next_waking_time(self):
        for hour, shift in ((6, 0), (21, 1), (23, 1)):
            with self.subTest(hour=hour):
                result = self.suggest(candidate('Paint demo mugs'), when='now', who='me',
                                      now=NOW.replace(hour=hour))
                self.assertEqual(self.titles(result), ['Paint demo mugs'])
                self.assertEqual(result['ideas'][0]['window']['date'], str(SATURDAY + timedelta(days=shift)))
                self.assertEqual(result['ideas'][0]['window']['start'], '08:00')

    def test_why_discards_demographics_but_keeps_direct_address(self):
        for why in ('Great for a large multi-generational group of 9 people.',
                    'It suits children of ages 3, 5, 7 and 10.', 'An age-appropriate outing.',
                    'The whole group, aged 3 to 10, can join.', 'Room for four kids.',
                    'The two of you can make something together.'):
            with self.subTest(why=why):
                result = self.suggest({**candidate('Paint demo mugs'), 'why': why}, who='me')
                self.assertEqual(result['ideas'][0]['why'], why if why.startswith('The two') else '')

    def event_from_source(self, url):
        self.settings(web_research_enabled=True)
        self.research.return_value = {'status': 'ok', 'sources': [{'title': 'Lantern Walk', 'url': url}]}
        self.page.return_value = 'The Lantern Walk returns on Saturday, December 19, 2026.'
        return self.suggest(candidate(
            'Go to the Lantern Walk', 'nearby', place_query='Invented Park',
            event={'title': 'Lantern Walk', 'date': str(SATURDAY), 'url': url},
        ))['ideas']

    def test_event_stores_resolved_grounding_link(self):
        redirect = 'https://vertexaisearch.cloud.google.com/grounding-api-redirect/example'
        destination = 'https://example.org/lantern-walk'
        head = self.start('requests.head', return_value=Mock(headers={'Location': destination}))
        idea, = self.event_from_source(redirect)
        self.assertEqual(idea['source'], {'title': 'Lantern Walk', 'url': destination})
        self.assertEqual(storage.get_fun_idea(idea['id'])['source']['url'], destination)
        self.page.assert_called_once_with(destination)
        head.assert_called_once()
        self.assertEqual(head.call_args.args, (redirect,))
        self.assertFalse(head.call_args.kwargs['allow_redirects'])
        self.assertGreater(head.call_args.kwargs['timeout'], 0)
        self.assertLessEqual(head.call_args.kwargs['timeout'], 8)

    def test_unresolved_grounding_link_drops_dated_event(self):
        redirect = 'https://vertexaisearch.cloud.google.com/grounding-api-redirect/example'
        head = self.start('requests.head', side_effect=TimeoutError)
        self.assertEqual(self.event_from_source(redirect), [])
        head.assert_called_once()
        self.page.assert_not_called()

    def test_plain_event_link_needs_no_extra_request(self):
        url = 'https://example.org/lantern-walk'
        head = self.start('requests.head')
        idea, = self.event_from_source(url)
        self.assertEqual(idea['source']['url'], url)
        head.assert_not_called()
        self.page.assert_called_once_with(url)

    def test_late_redirect_does_not_start_page_read(self):
        url = 'https://vertexaisearch.cloud.google.com/grounding-api-redirect/example'
        event = {'title': 'Lantern Walk', 'date': str(SATURDAY), 'url': url}
        clock = self.start('services.fun._monotonic', return_value=19)

        def slow_head(*args, **kwargs):
            clock.return_value = 20
            return Mock(headers={'Location': 'https://example.org/lantern-walk'})

        head = self.start('requests.head', side_effect=slow_head)
        self.assertIsNone(self.fun._event_source(event, {url: 'Lantern Walk'}, SATURDAY, deadline=20))
        head.assert_called_once()
        self.page.assert_not_called()

    def test_another_preserves_the_original_slot(self):
        result = self.suggest(candidate('Paint rocks'), candidate('Paint mugs'),
                              candidate('Build a fort'), candidate('Stack cards'))
        self.assertEqual(self.titles(self.fun.listing(self.adult, result['batch'])), self.titles(result))
        self.fun.another(result['ideas'][1]['id'], self.adult)
        self.assertEqual(self.titles(self.fun.listing(self.adult, result['batch'])),
                         ['Paint rocks', 'Stack cards', 'Build a fort'])

    def test_fits_names_the_smaller_group_after_a_fallback(self):
        storage.add_member({'id': 'another-child', 'name': 'River Example', 'role': 'child',
                            'passenger_id': 'river-pax'})
        storage.passengers_table.insert({'id': 'river-pax', 'calendar_ids': ['river-cal']})
        storage.add_member({'id': 'another-adult', 'name': 'Sky Example', 'role': 'adult',
                            'passenger_id': 'sky-pax'})
        storage.passengers_table.insert({'id': 'sky-pax', 'calendar_ids': ['sky-cal']})
        storage.set_cached_schedule({'events': [busy('Busy', '08:00', '21:00', calendar='sky-cal')],
                                     'assignments': {}})
        self.start('services.school.school_in_session', return_value=False)
        idea, = self.suggest(candidate('Paint rocks'))['ideas']
        self.assertIn('Avery', idea['fits'])
        self.assertIn('Casey', idea['fits'])
        self.assertIn('River', idea['fits'])
        self.assertNotIn('Sky', idea['fits'])
        self.assertNotIn('all free', idea['fits'])

    def test_town_alone_cannot_verify_a_place(self):
        self.search.return_value = [{**PARK, 'name': 'Exampleton Road'}]
        result = self.suggest(candidate('Go climbing', 'nearby', place_query='Exampleton climbing gym'))
        self.assertEqual(result['ideas'], [])
        self.assertIn('the name of a real place in or near the town', self.model.call_args.args[2])

    def test_saved_fallback_batch_and_no_window(self):
        for title in ('Paint mugs', 'Paint rocks'):
            self.fun.add_own(self.child, title=title)
        self.model.return_value = None
        saved = self.fun.suggest(self.adult, when='tonight', who='me')
        self.assertEqual(self.titles(saved), ['Paint rocks', 'Paint mugs'])
        batch = saved['batch']
        self.assertTrue(batch)
        self.assertEqual(self.fun.listing(self.adult, batch)['ideas'], saved['ideas'])
        self.assertEqual(self.fun.listing(self.child, batch)['ideas'], [])
        for position, idea in zip(('first', 'second'), saved['ideas']):
            self.assertEqual(self.fun.resolve_idea(self.adult, position)['id'], idea['id'])
            self.assertTrue(idea['fits'])
            self.assertEqual(idea['state'], 'saved')
            self.assertEqual(self.fun.plan(idea['id'], self.adult)['event']['start'], idea['window']['start'])
        self.assertIsNone(self.fun.listing(self.child)['saved'][0]['window'])
        self.start('services.fun._read_days', return_value={'adult': [{'date': str(SATURDAY), 'rows': [], 'hidden': True}]})
        no_window = self.fun.suggest(self.adult, when='today', who='me')
        self.assertIsNone(no_window['batch'])
        self.assertEqual(no_window['message'], 'I could not find a free window on Saturday, December 19.')

    def test_everyone_and_named_driver_only_adult_share_a_window(self):
        from services import agent_tools_v2

        storage.add_member({'id': 'jordan', 'name': 'Jordan', 'role': 'adult', 'driver_id': 'jordan-drive'})
        storage.add_driver({'id': 'jordan-drive', 'name': 'Jordan', 'color_code': '#000',
                            'calendar_ids': ['jordan-cal']})
        storage.set_cached_schedule({'events': [busy('Reading', '09:00', '12:00', 'jordan-cal')], 'assignments': {}})
        for who, expected in ((None, {'adult', 'child', 'jordan'}), (['adult', 'jordan'], {'adult', 'jordan'})):
            with self.subTest(who=who):
                idea, = self.suggest(candidate('Paint rocks'), who=who)['ideas']
                self.assertEqual({m['id'] for m in idea['people']}, expected)
                self.assertEqual(idea['window']['start'], '12:00')
        named = agent_tools_v2.execute_tool('fun', {'when': 'today', 'who': ['Avery', 'Jordan']}, actor=self.adult)
        idea, = named['ideas']
        self.assertEqual([person['id'] for person in idea['people']], ['adult', 'jordan'])

    def test_empty_direct_calendar_gives_a_window_but_no_calendar_does_not(self):
        storage.add_member({'id': 'jordan', 'name': 'Jordan', 'role': 'adult', 'calendar_ids': ['jordan-cal']})
        storage.add_member({'id': 'pip', 'name': 'Pip', 'role': 'child'})
        storage.set_cached_schedule({'events': [busy('Dentist', '09:00', '10:00', 'jordan-cal')]})
        free_day = SATURDAY + timedelta(days=1)
        spans = self.fun.windows(['jordan'], free_day, free_day, self.adult, now=NOW)
        self.assertEqual([(span['start'], span['end']) for span in spans], [('08:00', '21:00')])
        self.assertEqual(self.fun.windows(['pip'], free_day, free_day, self.adult, now=NOW), [])

    def test_windows_treats_a_no_calendar_day_as_unknown(self):
        self.start('services.fun._read_days', return_value={
            'adult': [{'date': str(SATURDAY), 'rows': [], 'no_calendar': True}],
        })
        self.assertEqual(self.fun.windows(['adult'], SATURDAY, SATURDAY, self.adult, now=NOW), [])

    def test_overlap_rows_keep_events_and_personal_rows_for_unlinked_members(self):
        storage.add_member({'id': 'jordan', 'name': 'Jordan', 'role': 'adult', 'calendar_ids': ['jordan-cal']})
        storage.add_member({'id': 'pip', 'name': 'Pip', 'role': 'child'})
        storage.set_cached_schedule({'events': [busy('Dentist', '09:00', '10:00', 'jordan-cal')]})
        self.start('services.programs.practice_windows', side_effect=lambda start, end, member, **kw: [
            {'date': str(SATURDAY), 'title': 'Reading', 'time_start': '20:00', 'time_end': '21:00'},
        ] if member == 'pip' else [])
        tomorrow = SATURDAY + timedelta(days=1)
        rows = self.fun._overlap_rows(['jordan', 'pip'], tomorrow, self.adult)
        self.assertEqual([row['title'] for row in rows['jordan']], ['Dentist'])
        self.assertEqual([row['title'] for row in rows['pip']], ['Reading'])

    def test_fallback_ordinals_keep_their_slots_after_a_plan(self):
        self.settings()
        for title in ('Paint mugs', 'Paint rocks', 'Build a fort'):
            self.fun.add_own(self.child, title=title)
        self.model.return_value = None
        first, second, third = self.fun.suggest(self.adult, when='today', who='me')['ideas']
        self.assertEqual(self.fun.plan(first['id'], self.adult, start='2026-12-19T10:00',
                                       confirm=True)['status'], 'success')
        with self.assertRaisesRegex(ValueError, rf"Which idea did you mean\? The choices are {second['title']}, {third['title']}\."):
            self.fun.resolve_idea(self.adult, 'first')
        for position, idea in (('second', second), ('third', third), ('last', third)):
            self.assertEqual(self.fun.resolve_idea(self.adult, position)['id'], idea['id'])

    def test_model_ordinals_keep_their_slots_when_a_row_is_removed(self):
        first, second, third = self.suggest(candidate('Paint mugs'), candidate('Paint rocks'),
                                            candidate('Build a fort'))['ideas']
        self.fun.remove(first['id'], self.adult)
        with self.assertRaisesRegex(ValueError, 'Which idea did you mean'):
            self.fun.resolve_idea(self.adult, 'first')
        self.assertEqual(self.fun.resolve_idea(self.adult, 'second')['id'], second['id'])
        self.assertEqual(self.fun.resolve_idea(self.adult, 'last')['id'], third['id'])

    def test_expired_draft_falls_back_to_the_idea_but_keeps_its_slot(self):
        own = self.fun.add_own(self.adult, title='Paint rocks', minutes=60)['idea']
        self.model.return_value = None
        suggestion = self.fun.suggest(self.adult, when='tonight', who=['child'])
        idea, = suggestion['ideas']
        self.assertTrue(idea['fits'])
        self.fun.plan(idea['id'], self.adult, minutes=30, store_draft=True)
        self.start('services.fun._now', return_value=NOW + timedelta(days=1))
        view, = self.fun.listing(self.adult, suggestion['batch'])['ideas']
        for key in ('window', 'minutes', 'people', 'fits'):
            self.assertEqual(view[key], own[key], key)
        self.assertEqual(self.fun.resolve_idea(self.adult, 'first')['id'], idea['id'])
        plan = self.fun.plan(idea['id'], self.adult)['event']
        self.assertEqual((plan['start'], plan['end'], plan['people']),
                         ('09:15', '10:15', [{'id': 'adult', 'name': 'Avery Test'}]))

    def test_plan_ignores_an_expired_drafts_minutes_and_people(self):
        idea = self.fun.add_own(self.adult, title='Paint rocks', minutes=60)['idea']
        self.fun.plan(idea['id'], self.adult, start='2026-12-19T15:00', minutes=30,
                      people=['child'], store_draft=True)
        self.start('services.fun._now', return_value=NOW + timedelta(days=1))
        event = self.fun.plan(idea['id'], self.adult)['event']
        self.assertEqual((event['start'], event['end'], [m['id'] for m in event['people']]),
                         ('09:15', '10:15', ['adult']))

    def test_changing_start_or_people_drops_draft_fits(self):
        for source in ('fallback', 'model'):
            for change in ({'start': '2026-12-19T15:00'}, {'people': ['adult']}):
                with self.subTest(source=source, change=change):
                    storage.fun_ideas_table.truncate()
                    if source == 'fallback':
                        self.fun.add_own(self.child, title='Paint rocks')
                        self.model.return_value = None
                        result = self.fun.suggest(self.adult, when='tonight', who=['adult', 'child'])
                    else:
                        result = self.suggest(candidate('Paint rocks'), who=['adult', 'child'])
                    idea, = result['ideas']
                    self.assertTrue(idea['fits'])
                    self.fun.plan(idea['id'], self.adult, store_draft=True, **change)
                    draft = storage.get_fun_idea(idea['id'])['drafts']['adult']
                    self.assertNotIn('fits', draft)
                    view, = self.fun.listing(self.adult, result['batch'])['ideas']
                    self.assertEqual(view['fits'], '')

    def test_overlap_from_earlier_day_blocks_but_missing_earlier_days_do_not(self):
        previous = str(SATURDAY - timedelta(days=1))
        storage.set_cached_schedule({'events': [
            {**busy('Camp', '10:00', '17:00', 'adult-cal'), 'start': f'{previous}T10:00:00'}
        ], 'assignments': {}})
        spans = self.fun.windows(['adult'], SATURDAY, SATURDAY, self.adult, now=NOW)
        self.assertEqual([(span['start'], span['end']) for span in spans], [('17:00', '21:00')])

    def test_model_only_gets_event_titles_for_the_selected_people(self):
        hidden = set()

        def read(people, start, end, viewer):
            return {mid: [{'date': str(start), 'hidden': mid in hidden, 'rows': [
                {'title': 'Adult event' if mid == 'adult' else 'Child event', 'kind': 'event', 'all_day': True},
                {'title': 'Private routine', 'kind': 'routine', 'all_day': True},
            ]}] for mid in people}
        self.start('services.fun._read_days', side_effect=read)
        self.suggest(candidate('Paint rocks'), who='me')
        prompt = self.model.call_args.args[3]
        self.assertIn('Adult event', prompt)
        self.assertNotIn('Private routine', prompt)
        self.assertNotIn('Child event', prompt)
        self.model.reset_mock()
        self.suggest(candidate('Paint rocks'))
        self.assertIn('Child event', self.model.call_args.args[3])
        hidden.add('child')
        self.suggest(candidate('Paint rocks'))
        self.assertNotIn('Child event', self.model.call_args.args[3])

    def test_short_idea_previews_with_fifteen_minutes(self):
        idea = self.fun.add_own(self.adult, title='Paint rocks', minutes=10)['idea']
        self.assertEqual(self.fun.plan(idea['id'], self.adult)['event']['end'], '09:30')

    def test_people_and_calendar_scope_control_history_and_asked_done(self):
        self.start('services.scope.reach', return_value='none')
        idea = self.fun.add_own(self.child, title='Paint rocks')['idea']
        pip = {'id': 'pip', 'name': 'Pip', 'role': 'child'}
        storage.add_member(pip)
        details = {'people': ['pip']}
        req = {'id': 'request-test', 'status': 'open'}
        storage.add_request(req)
        storage.update_fun_idea(idea['id'], {'state': 'asked', 'request_id': req['id'], 'plan': details})
        self.assertIsNone(self.fun.get_visible(idea['id'], self.adult))
        self.assertIsNone(self.fun.get_visible(idea['id'], self.helper))
        self.assertEqual(self.fun.listing(self.adult)['planned'], [])
        self.assertEqual(self.fun._history(storage.get_fun_ideas(), self.adult, NOW)['liked'], [])
        with self.assertRaises(ValueError):
            self.fun.resolve_idea(self.adult, 'Paint rocks')
        self.assertTrue(self.fun.get_visible(idea['id'], pip))
        self.assertEqual(self.fun.mark_done(idea['id'], pip)['status'], 'error')
        self.assertEqual(storage.get_request(req['id'])['status'], 'open')
        for state in ('planned', 'done'):
            storage.update_fun_idea(idea['id'], {'state': state})
            self.assertIsNone(self.fun.get_visible(idea['id'], self.adult))
            self.assertTrue(self.fun.get_visible(idea['id'], pip))

    def test_immediate_parent_answer_and_friendly_request_time(self):
        from services import requests
        self.settings()
        idea = self.fun.add_own(self.child, title='Paint rocks')['idea']
        answers = []

        def answer(member, body):
            if member == 'adult':
                self.assertIn('for Saturday, December 19 at 3:00 PM', body)
                req, = storage.requests_table.all()
                answers.append(requests.decide(req['id'], True, member)['status'])

        self.start('services.requests._dm', side_effect=answer)
        result = self.fun.plan(idea['id'], self.child, start=f'{SATURDAY}T15:00', confirm=True)
        self.assertEqual(answers, ['success'])
        self.assertEqual(result['idea']['state'], 'planned')
        self.insert.assert_called_once()

    def test_check_rows_expire_after_one_day_even_if_marked_saved(self):
        for key, age in (('old', 2), ('recent', 0.5)):
            storage.add_fun_idea({'id': key, 'state': 'saved', 'by': 'adult', 'origin': 'check',
                                  'created_ts': (NOW - timedelta(days=age)).timestamp()})
        self.suggest(candidate('Paint rocks'))
        self.assertIsNone(storage.get_fun_idea('old'))
        self.assertIsNotNone(storage.get_fun_idea('recent'))
        self.assertEqual(self.fun.listing(self.adult)['saved'], [])

    def test_slow_lookup_cannot_extend_deadline_or_write_a_batch_later(self):
        entered, release = threading.Event(), threading.Event()
        self.assertEqual(self.fun._ASK_TIMEOUT, 20)
        clock = self.start('services.fun._monotonic', return_value=0)
        submit = self.fun._submit
        place_results = []

        def slow_search(*args, **kwargs):
            entered.set()
            release.wait()
            return [PARK]

        def submit_with_deadline(executor, deadline, function, *args, **kwargs):
            task = submit(executor, deadline, function, *args, **kwargs)
            if function is self.fun._place:
                place_results.append(task.result)

                def at_deadline(timeout):
                    self.assertTrue(entered.wait(30))
                    self.assertEqual(timeout, 20)
                    clock.return_value = 20
                    raise TimeoutError

                task.result = at_deadline
            return task

        self.search.side_effect = slow_search
        self.start('services.fun._submit', side_effect=submit_with_deadline)
        try:
            result = self.suggest(candidate('Fly a kite', 'nearby', place_query='Invented Park'))
            self.assertTrue(entered.is_set())
            self.assertEqual(result['ideas'], [])
            rows = storage.get_fun_ideas()
        finally:
            release.set()
        late_result, = place_results
        self.assertEqual(late_result(timeout=30)[1], 20)
        self.assertEqual(storage.get_fun_ideas(), rows)

    def test_another_checks_a_raw_spares_place(self):
        result = self.suggest(candidate('One'),
                              candidate('Two', 'nearby', place_query='Invented Park'),
                              candidate('Three', 'bigger', place_query='Invented Park'),
                              candidate('Fly a kite', 'nearby', place_query='Invented Park'))
        self.assertEqual(self.search.call_count, 2)
        replacement = self.fun.another(result['ideas'][0]['id'], self.adult)['idea']
        self.assertEqual(replacement['place']['name'], PARK['name'])
        self.assertEqual(self.search.call_count, 3)

    def test_purge_uses_the_age_and_state_of_each_row(self):
        for state in ('offered', 'spare', 'passed', 'saved', 'declined'):
            storage.add_fun_idea({'id': state, 'title': state, 'state': state, 'by': 'adult',
                                  'created_ts': (NOW - timedelta(days=31)).timestamp()})
        self.suggest(candidate('Build a fort'))
        ids = {row['id'] for row in storage.get_fun_ideas()}
        self.assertTrue({'saved', 'declined'} <= ids)
        self.assertTrue(ids.isdisjoint({'offered', 'spare', 'passed'}))

    def test_merge_and_delete_remap_fun_members(self):
        storage.add_fun_idea({'id': 'shared', 'state': 'saved', 'by': 'child',
                              'people': ['adult', 'child'], 'plan': {'people': ['child']},
                              'reactions': {'child': 'liked'}})
        storage.merge_members('adult', 'child')
        row = storage.get_fun_idea('shared')
        self.assertEqual((row['by'], row['people'], row['plan']['people'], row['reactions']),
                         ('adult', ['adult'], ['adult'], {'adult': 'liked'}))
        storage.delete_member('adult')
        self.assertIsNone(storage.get_fun_idea('shared'))

    def test_merge_and_delete_remap_draft_owners_and_people(self):
        storage.add_member({'id': 'jordan', 'name': 'Jordan', 'role': 'adult'})
        draft = {'people': ['child', 'adult', 'jordan'], 'position': 0}
        existing = {'people': ['child'], 'position': 1}
        for idea_id, drafts in (
            ('move', {'child': draft, 'jordan': existing}),
            ('keep', {'child': draft, 'adult': existing, 'jordan': draft}),
        ):
            storage.add_fun_idea({'id': idea_id, 'state': 'saved', 'by': 'jordan', 'drafts': drafts})
        storage.merge_members('adult', 'child')
        self.assertEqual(storage.get_fun_idea('move')['drafts'], {
            'adult': {'people': ['adult', 'jordan'], 'position': 0},
            'jordan': {'people': ['adult'], 'position': 1},
        })
        self.assertEqual(storage.get_fun_idea('keep')['drafts'], {
            'adult': {'people': ['adult'], 'position': 1},
            'jordan': {'people': ['adult', 'jordan'], 'position': 0},
        })
        storage.delete_member('adult')
        self.assertEqual(storage.get_fun_idea('move')['drafts'], {'jordan': {'people': [], 'position': 1}})
        self.assertEqual(storage.get_fun_idea('keep')['drafts'], {'jordan': {'people': ['jordan'], 'position': 0}})

    def test_concurrent_confirm_calls_the_calendar_once(self):
        entered, release = threading.Event(), threading.Event()
        self.settings()
        idea = self.suggest(candidate('Build a fort'))['ideas'][0]

        def insert(*args):
            entered.set()
            release.wait()
            return 'google-1'

        def confirm():
            return self.fun.plan(idea['id'], self.adult, start=f'{SATURDAY}T13:00', confirm=True)

        self.insert.side_effect = insert
        with ThreadPoolExecutor(max_workers=2) as workers:
            first = workers.submit(confirm)
            try:
                self.assertTrue(entered.wait(30))
                second = workers.submit(confirm).result(timeout=30)
                self.assertIn(second['status'], ('success', 'error'))
            finally:
                release.set()
            self.assertEqual(first.result(timeout=30)['status'], 'success')
        self.assertEqual(confirm()['idea']['state'], 'planned')
        self.insert.assert_called_once()

    def test_calendar_exception_releases_claim(self):
        self.settings()
        idea = self.suggest(candidate('Build a fort'))['ideas'][0]
        self.insert.side_effect = [RuntimeError('calendar unavailable'), 'google-1']
        self.assertEqual(self.fun.plan(idea['id'], self.adult, confirm=True)['status'], 'error')
        self.assertEqual(self.fun.plan(idea['id'], self.adult, confirm=True)['idea']['state'], 'planned')

    def test_request_decision_uses_the_signed_in_member(self):
        self.settings()
        idea = self.suggest(candidate('Build a fort'), viewer=self.child)['ideas'][0]
        self.fun.plan(idea['id'], self.child, confirm=True)
        row = storage.requests_table.all()[0]
        client = TestClient(main.app)
        identity = self.start('main._acting_id', return_value='child')
        url = f"/api/requests/{row['id']}/decide"
        body = {'accept': True, 'member_id': 'adult'}
        self.assertEqual(client.post(url, json=body).status_code, 403)
        self.insert.assert_not_called()
        identity.return_value = 'adult'
        self.assertEqual(client.post(url, json=body).status_code, 200)
        self.assertEqual(storage.get_request(row['id'])['decided_by'], 'adult')
        self.insert.assert_called_once()

    def test_concurrent_ideas_requests_conflict(self):
        entered, release = threading.Event(), threading.Event()
        client = TestClient(main.app)
        self.start('main._acting_id', return_value='adult')

        def mock_model(*args, **kwargs):
            entered.set()
            release.wait()
            return {'ideas': []}

        self.model.side_effect = mock_model
        with ThreadPoolExecutor(max_workers=2) as workers:
            first = workers.submit(client.post, '/api/fun/ideas', json={'when': 'today'})
            try:
                self.assertTrue(entered.wait(30))
                second = client.post('/api/fun/ideas', json={'when': 'today'})
                self.assertEqual(second.status_code, 409)
            finally:
                release.set()
            self.assertEqual(first.result(timeout=30).status_code, 200)

    def test_fallback_place_search_measures_distance_from_home(self):
        self.start('services.maps.get_mapbox_api_key', return_value=None)
        self.start('services.maps.get_map_option', return_value=False)
        self.start('services.storage.get_cached_geocode', return_value={'lat': 1, 'lon': 2})
        self.start('services.storage.set_cached_geocode')
        response = Mock(status_code=200)
        response.json.return_value = [
            {'name': 'Invented Park', 'lat': 1.1, 'lon': 2, 'display_name': PARK['address']},
            {'lat': 1, 'lon': 2, 'display_name': '2 Sample Road, Exampleton'},
        ]
        self.start('services.maps.requests.get', return_value=response)
        hits = _SEARCH_PLACES('Invented Park', '1 Sample Road, Exampleton', require_distance=True)
        self.assertEqual([hit['name'] for hit in hits], ['Invented Park'])
        self.assertAlmostEqual(hits[0]['distance_meters'], 11119, delta=2)


if __name__ == '__main__':
    unittest.main()
