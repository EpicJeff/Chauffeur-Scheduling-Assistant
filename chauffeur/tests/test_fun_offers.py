"""Household sweep, privacy, expiry and follow-up through the offer entry points."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Event
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from test_fun_contract import NOW, SATURDAY, busy, candidate
from test_fun_offers_contract import Base
import main
from services import day_range, projects, storage


class Offers(Base):
    def member(self, mid, role='adult', **fields):
        return storage.add_member({'id': mid, 'name': 'Jordan Test', 'role': role, **fields})

    def idea(self, found):
        return found['card']['params']['idea']

    def project(self, title='Paint the shed'):
        pid = storage.add_project({'title': title, 'owner_member_id': 'adult', 'created_by': 'adult',
                                   'audience': 'household', 'audience_rev': 2, 'shared_with': []})
        with patch('time.time', return_value=NOW.timestamp()):
            self.assertEqual(projects.set_state(pid, 'done', self.adult)['status'], 'success')
        return pid

    def test_largest_group_then_earliest_and_one_read_per_person(self):
        self.member('other', calendar_ids=['other-cal'])
        self.member('parent', 'parent', calendar_ids=['parent-cal'])
        event = busy('Exampleton rehearsal', '08:00', '21:00', 'other-cal')
        event2 = {**event, 'id': 'other-tomorrow', 'start': '2026-12-20T08:00:00', 'end': '2026-12-20T21:00:00'}
        storage.set_cached_schedule({'events': [event, event2], 'assignments': {}})
        with patch.object(day_range, 'member_days', wraps=day_range.member_days) as member_days:
            self.assertEqual(self.look(), 'idea')
        self.assertCountEqual([call.args[0] for call in member_days.call_args_list],
                              ['adult', 'child', 'other', 'parent'])
        self.assertEqual({call.kwargs['viewer']['id'] for call in member_days.call_args_list}, {'parent'})
        row = storage.get_fun_idea(self.idea(self.shown()))
        self.assertEqual(set(row['people']), {'adult', 'child', 'other', 'parent'})
        self.assertGreater(row['window']['date'], str(SATURDAY))
        self.assertNotIn('Exampleton rehearsal', self.model.call_args.args[3])

    def test_narrowed_adult_cannot_open_offer_and_saved_idea_is_shared(self):
        self.member('other', scope={'sees_people': 'children'})
        other = storage.get_member('other')
        self.look()
        found = self.shown()
        idea_id = self.idea(found)
        self.assertIsNone(self.offers.suggestion(None, now=NOW))
        self.assertIsNone(self.shown(other))
        self.assertIsNone(self.fun.get_visible(idea_id, other))
        result = self.fun.save(idea_id, self.adult)['idea']
        self.assertTrue(result['why'])
        self.assertEqual(result['fits'], '')
        self.assertEqual(self.fun.listing(self.child)['saved'][0]['id'], idea_id)
        self.assertIsNone(self.shown())

    def test_offer_kind_rotates_and_never_repeats_same_photo(self):
        self.settings(fun_offers_per_week=7)
        self.project()
        self.photo(datetime(2024, 12, 23, 15))
        self.assertEqual(self.look(), 'celebration')
        self.assertEqual(self.shown()['kind'], 'celebration')
        self.assertEqual(self.look(days=3), 'idea')
        self.assertEqual(self.shown(days=3)['kind'], 'idea')
        self.assertEqual(self.look(days=4), 'memory')
        self.assertEqual(self.shown(days=4)['kind'], 'memory')
        self.assertNotEqual(self.look(days=7), 'memory')

    def test_idea_tries_model_order_and_puts_last_kind_last(self):
        storage.set_app_state('fun_offers', {'history': []})
        self.model.return_value = {'ideas': [
            candidate('See the animals', 'bigger', place_query='invented park'),
            candidate('Fly a kite', 'nearby', place_query='invented park'),
            candidate('Build a fort'),
        ]}
        self.assertEqual(self.look(), 'idea')
        self.assertEqual(storage.get_fun_idea(self.idea(self.shown()))['kind'], 'bigger')
        self.assertIn('best fit', self.model.call_args.args[2])
        self.assertIn('mix of kinds', self.model.call_args.args[2])
        self.assertEqual(self.look(days=1), 'idea')
        self.assertEqual(storage.get_fun_idea(self.idea(self.shown(days=1)))['kind'], 'nearby')

    def test_idea_line_names_today_tomorrow_and_next_weekday(self):
        for days, label in ((0, 'Today'), (1, 'Tomorrow'), (6, 'Friday'), (7, 'Next Saturday')):
            with self.subTest(days=days):
                when = NOW + timedelta(days=days, hours=2)
                with patch.object(self.offers, '_window', return_value=(
                        {'adult': self.adult, 'child': self.child}, (when, when + timedelta(hours=3)))):
                    storage.set_app_state('fun_offers', None)
                    self.assertEqual(self.look(), 'idea')
                    self.assertTrue(self.shown()['line'].startswith(f'{label} looks open'))

    def test_project_disappears_if_private_or_deleted(self):
        pid = self.project()
        self.assertEqual(self.look(), 'celebration')
        self.assertIsNotNone(self.shown())
        storage.update_project(pid, {'audience': 'private'})
        self.assertIsNone(self.shown())
        storage.update_project(pid, {'audience': 'household'})
        storage.projects_table.truncate()
        self.assertIsNone(self.shown())

    def test_album_memory_uses_chat_scope_and_live_message(self):
        photo = {'kind': 'photo', 'data_url': 'data:image/png;base64,AAAA'}
        clip = {'kind': 'video', 'url': '/api/media/test-clip'}
        channel = self.photo(datetime(2024, 12, 19, 15), items=[photo, clip])
        self.model.return_value = {'ideas': []}
        self.assertEqual(self.look(), 'memory')
        self.assertEqual(self.shown()['open'], {'channel_id': channel, 'message_id': 'moment-1'})
        with patch('services.scope.can_see', return_value=False):
            self.assertIsNone(self.shown())
        storage.delete_chat_message('moment-1')
        self.assertIsNone(self.shown())

    def test_memory_requires_media_scope_to_select_and_read(self):
        self.photo(datetime(2024, 12, 19, 15), url='/api/media/demo-photo')
        self.model.return_value = {'ideas': []}
        restricted = {**self.adult, 'scope': {'overrides': {'presence.moments': 'none'}}}
        with patch.object(self.offers, '_reader', return_value=restricted):
            self.assertIsNone(self.look())
        self.assertEqual(self.look(days=1), 'memory')
        self.assertEqual(self.shown(days=1)['image'], 'api/media/demo-photo')
        self.assertIsNone(self.shown(restricted, days=1))

    def test_funded_goal_requires_offered_reward_and_viewer_scope(self):
        storage.add_reward({'id': 'goal', 'title': 'Movie night', 'cost': 20, 'pooled': True, 'active': True})
        storage.pool_contributions_table.insert({'reward_id': 'goal', 'member_id': 'child', 'amount': 20,
                                                 'ts': NOW.timestamp()})
        self.model.return_value = {'ideas': []}
        restricted = {**self.adult, 'scope': {'overrides': {'rewards': 'none'}}}
        self.settings(rewards_enabled=False)
        self.assertIsNone(self.look())
        self.settings(rewards_enabled=True)
        with patch.object(self.offers, '_reader', return_value=restricted):
            self.assertEqual(self.look(days=1), 'celebration')
        self.assertIsNotNone(self.shown(days=1))
        self.assertIsNone(self.shown(restricted, days=1))
        with patch('services.seasons.reward_offered', return_value=False):
            self.assertIsNone(self.shown(days=1))
        self.settings(rewards_enabled=False)
        self.assertIsNone(self.shown(days=1))

    def test_window_start_passes_the_offer(self):
        self.look()
        idea = self.idea(self.shown())
        self.assertIsNone(self.shown(hours=2))
        self.assertEqual(storage.get_fun_idea(idea)['state'], 'passed')

    def test_later_save_does_not_restart_the_decline_pause(self):
        row = self.fun.add_own(self.adult, title='Paper boat race')['idea']
        self.fun.decline(row['id'], self.adult)
        self.assertIsNone(self.look(days=1))
        self.fun.save(row['id'], self.adult)
        self.assertIsNone(self.look(days=2))
        self.assertEqual(self.look(days=3, hours=1), 'idea')

    def test_status_on_window_day_moves_selection_forward(self):
        self.statuses.side_effect = lambda day: [{'name': 'Exampleton closed'}] if day == '2026-12-20' else []
        self.assertEqual(self.look(hours=11), 'idea')
        row = storage.get_fun_idea(self.idea(self.shown(hours=11)))
        self.assertGreater(row['window']['date'], '2026-12-20')
        self.assertNotIn('Exampleton closed', self.model.call_args.args[3])

    def test_merge_and_delete_remap_viewers_and_keep_argyle_author(self):
        self.member('other')
        self.member('keep', 'parent')
        self.look()
        found = self.shown(storage.get_member('other'))
        self.offers.dismiss(found['id'], storage.get_member('other'))
        storage.merge_members('keep', 'other')
        self.assertIsNone(self.shown(storage.get_member('keep')))
        state = storage.get_app_state('fun_offers')
        self.assertNotIn('other', state['seen'][found['id']])
        storage.delete_member('keep')
        self.assertNotIn('keep', storage.get_app_state('fun_offers')['seen'][found['id']])
        self.assertEqual(storage.get_fun_idea(self.idea(found))['by'], 'argyle')

    def test_failed_model_marks_day(self):
        self.model.side_effect = RuntimeError('Model unavailable')
        self.assertIsNone(self.look())
        self.assertIsNone(self.look(hours=1))
        self.model.assert_called_once()
        self.assertEqual(storage.get_app_state('fun_offers')['looked'], str(SATURDAY))

    def test_concurrent_sweeps_make_one_offer(self):
        started, finish = Event(), Event()

        def generate(*args, **kwargs):
            started.set()
            self.assertTrue(finish.wait(8))
            return {'ideas': [{'title': 'Build a fort', 'kind': 'home', 'minutes': 60, 'why': 'You have time.'}]}

        self.model.side_effect = generate
        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(self.offers.daily, now=NOW)
            try:
                self.assertTrue(started.wait(8))
                second = executor.submit(self.offers.daily, now=NOW + timedelta(minutes=1))
                self.assertIsNone(second.result(timeout=5))
            finally:
                finish.set()
            self.assertEqual(first.result(timeout=8), 'idea')
        self.model.assert_called_once()
        self.assertEqual(len(storage.get_fun_ideas()), 1)

    def test_weekly_clamp_on_save_and_sweep(self):
        client = TestClient(main.app)
        with patch.object(storage, 'update_settings', wraps=storage.update_settings) as save:
            for requested, expected in ((0, 1), (100, 7)):
                response = client.post('/api/settings', json={'fun_offers_per_week': requested})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(save.call_args.args[0]['fun_offers_per_week'], expected)
        self.settings(fun_offers_per_week=-10)
        self.assertEqual(self.look(), 'idea')
        self.assertIsNone(self.look(days=1))
        self.model.assert_called_once()

    def test_no_calendar_titles_in_prompt(self):
        event = {'id': 'all-day', 'title': 'Exampleton private birthday', 'start': str(SATURDAY),
                 'end': str(SATURDAY + timedelta(days=1)), 'all_day': True, 'calendar_ids': ['kid-cal']}
        storage.set_cached_schedule({'events': [event], 'assignments': {}})
        self.assertEqual(self.look(), 'idea')
        self.assertNotIn(event['title'], self.model.call_args.args[3])

    def test_moved_event_and_after_route(self):
        self.settings()
        row = self.fun.add_own(self.adult, title='Paper boat race')['idea']
        planned = self.fun.plan(row['id'], self.adult, start=f'{SATURDAY}T10:00:00', minutes=60,
                                people=['adult', 'child'], confirm=True)
        self.assertEqual(planned['status'], 'success')
        storage.set_cached_schedule({'events': [busy('google-1', '15:00', '16:00', 'adult-cal')], 'assignments': {}})
        self.assertIsNone(self.shown(hours=4))
        moved = {**busy('google-1', '15:00', '16:00', 'adult-cal'), 'start': '2026-12-20T10:00:00',
                 'end': '2026-12-20T11:00:00'}
        storage.set_cached_schedule({'events': [moved], 'assignments': {}})
        self.assertIsNone(self.shown(days=1, hours=1))
        self.assertEqual(self.shown(days=1, hours=4)['kind'], 'followup')
        self.start('main._fun_viewer', return_value=self.adult)
        client = TestClient(main.app)
        path = f"/api/fun/{row['id']}/after"
        self.assertEqual(client.post(path, json={'answer': 'great'}).status_code, 400)
        self.assertEqual(client.post('/api/fun/unknown/after', json={'answer': 'fine'}).status_code, 404)
        self.assertEqual(client.post(path, json={'answer': 'loved'}).json()['idea']['state'], 'done')

    def test_old_plan_skips_calendar_read(self):
        self.settings()
        row = self.fun.add_own(self.adult, title='Paper boat race')['idea']
        self.assertEqual(self.fun.plan(row['id'], self.adult, start=f'{SATURDAY}T10:00:00', minutes=60,
                                       people=['adult', 'child'], confirm=True)['status'], 'success')
        with patch.object(day_range, 'family_days', return_value={'days': []}) as read:
            self.assertIsNone(self.shown(days=14, hours=3))
            read.assert_not_called()
            self.assertIsNone(self.shown(days=14, hours=2))
            read.assert_called_once()

    def test_dismiss_route_rejects_non_adults_and_unknown_offer(self):
        self.look()
        found = self.shown()
        client = TestClient(main.app)
        path = f"/api/fun/offers/{found['id']}/dismiss"
        for viewer in (self.child, self.helper, {'id': 'guest', 'role': 'guest'}, None):
            with patch('main._piece_viewer', return_value=viewer):
                self.assertEqual(client.post(path).status_code, 403)
        with patch('main._piece_viewer', return_value=self.adult):
            self.assertEqual(client.post('/api/fun/offers/unknown/dismiss').status_code, 404)


if __name__ == '__main__':
    unittest.main()
