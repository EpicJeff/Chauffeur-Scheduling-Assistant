"""Contracts for Argyle bringing something up: rare, private, quiet when it should be.

Plan: docs/design/argyle-joy-and-character-plan.md (piece 3).
Run from chauffeur/: python tests/test_fun_offers_contract.py
"""
from datetime import datetime, timedelta
import unittest
from unittest.mock import patch

from test_fun_contract import Base as FunBase, NOW, SATURDAY, busy, candidate
from fastapi.testclient import TestClient

import main
from services import storage

_ADULT = object()
KEYS = {'id', 'kind', 'line', 'lead', 'title', 'text', 'card', 'image', 'open', 'choices'}


class Base(FunBase):
    def setUp(self):
        super().setUp()
        from services import fun_offers
        self.offers = fun_offers
        self.today = self.start('services.day_range.date', wraps=type(SATURDAY))
        self.today.today.return_value = SATURDAY
        for table in (storage.projects_table, storage.programs_table, storage.rewards_table,
                      storage.pool_contributions_table, storage.chat_channels_table, storage.chat_messages_table):
            table.truncate()
        storage.set_app_state('fun_offers', None)
        self.statuses = self.start('services.status_protocols.active_statuses', return_value=[])
        self.model.return_value = {'ideas': [candidate('Build a fort')]}

    def at(self, days=0, hours=0):
        now = NOW + timedelta(days=days, hours=hours)
        self.today.today.return_value = now.date()
        self.fun._now.return_value = now
        return now

    def look(self, **when):
        return self.offers.daily(now=self.at(**when))

    def shown(self, viewer=_ADULT, **when):
        return self.offers.suggestion(self.adult if viewer is _ADULT else viewer, now=self.at(**when))

    def photo(self, taken, **attachment):
        channel = storage.get_or_create_event_channel('recital', 'Autumn recital')
        storage.add_chat_message({'id': 'moment-1', 'channel_id': channel['id'], 'sender_member_id': 'adult', 'body': '',
                                  'ts': taken.timestamp(),
                                  'attachment': {'kind': 'photo', 'data_url': 'data:image/png;base64,AAAA', **attachment}})
        return channel['id']


class Idea(Base):
    def test_one_idea_for_people_free_together(self):
        self.assertEqual(self.look(), 'idea')
        found = self.shown()
        self.assertEqual(set(found), KEYS)
        self.assertEqual((found['kind'], found['card']['card'], found['choices']), ('idea', 'fun', []))
        self.assertIn('Build a fort', found['line'])
        idea = self.fun.listing(self.adult, batch=found['card']['params']['batch'])['ideas'][0]
        self.assertEqual((idea['id'], idea['state'], idea['mine'], idea['can_plan']),
                         (found['card']['params']['idea'], 'offered', False, 'add'))
        self.assertTrue(idea['why'] and idea['fits'])
        self.assertEqual({p['id'] for p in idea['people']}, {'adult', 'child'})
        self.assertEqual(self.model.call_count, 1)

    def test_only_grown_ups_see_it(self):
        self.look()
        batch = self.shown()['card']['params']['batch']
        for viewer in (self.child, self.helper, None):
            self.assertIsNone(self.shown(viewer))
        self.assertEqual(self.fun.listing(self.child, batch=batch)['ideas'], [])

    def test_one_look_a_day(self):
        self.model.return_value = {'ideas': []}
        self.assertIsNone(self.look())
        self.assertIsNone(self.look(hours=2))
        self.assertEqual(self.model.call_count, 1)

    def test_no_look_at_night(self):
        for hours in (-3, 13):
            self.assertIsNone(self.look(hours=hours))
        self.model.assert_not_called()

    def test_two_a_week_at_most(self):
        seen = set()
        for day in range(7):
            self.look(days=day)
            if found := self.shown(days=day):
                seen.add(found['id'])
        self.assertEqual(len(seen), 2)

    def test_quiet_after_not_for_us(self):
        self.look()
        found = self.shown()
        self.assertEqual(self.fun.decline(found['card']['params']['idea'], self.adult)['status'], 'success')
        self.assertIsNone(self.shown())
        self.model.return_value = {'ideas': [candidate('Paint rocks')]}
        self.assertIsNone(self.look(days=1))
        self.assertIsNone(self.look(days=2))
        self.assertEqual(self.look(days=4), 'idea')

    def test_quiet_on_a_packed_day(self):
        storage.set_cached_schedule({'events': [busy(f'e{n}', f'{n}:00', f'{n}:20') for n in range(12, 18)],
                                     'assignments': {}})
        self.assertIsNone(self.look())
        self.model.assert_not_called()

    def test_quiet_on_a_hard_day(self):
        self.look()
        self.statuses.return_value = [{'name': 'Sick day'}]
        self.assertIsNone(self.shown())
        storage.set_app_state('fun_offers', None)
        self.model.reset_mock()
        self.assertIsNone(self.look())
        self.model.assert_not_called()

    def test_one_person_alone_gets_none(self):
        storage.delete_member('child')
        self.assertIsNone(self.look())
        self.model.assert_not_called()

    def test_switched_off(self):
        self.look()
        self.settings(fun_offers_enabled=False)
        self.assertIsNone(self.shown())
        storage.set_app_state('fun_offers', None)
        self.assertIsNone(self.look())
        self.assertEqual(self.model.call_count, 1)

    def test_leads_once_then_steps_back(self):
        self.look()
        self.assertTrue(self.shown()['lead'])
        self.assertTrue(self.shown(hours=0.1)['lead'])
        self.assertFalse(self.shown(hours=1)['lead'])

    def test_dismiss_is_personal(self):
        storage.add_member({'id': 'other', 'name': 'Jordan Test', 'role': 'parent'})
        self.look()
        found = self.shown()
        self.assertEqual(self.offers.dismiss(found['id'], self.adult)['status'], 'success')
        self.assertIsNone(self.shown())
        self.assertEqual(self.shown(storage.get_member('other'))['id'], found['id'])


class Joys(Base):
    def setUp(self):
        super().setUp()
        self.model.return_value = {'ideas': []}

    def test_a_photo_from_this_week_in_an_earlier_year(self):
        channel = self.photo(datetime(2024, 12, 21, 15, 0))
        self.assertEqual(self.look(), 'memory')
        found = self.shown()
        self.assertEqual(set(found), KEYS)
        self.assertEqual(found['open'], {'channel_id': channel, 'message_id': 'moment-1'})
        self.assertIn('moments/moment-1/media', found['image'])
        self.assertFalse(found['image'].startswith('/'))
        self.assertIn('2 years ago', found['line'])
        self.assertIn('Autumn recital', found['line'] + found['title'])

    def test_other_weeks_this_year_and_clips_are_not_memories(self):
        for taken, extra in ((datetime(2024, 11, 1), {}), (datetime(2026, 12, 18), {}),
                             (datetime(2024, 12, 21), {'kind': 'video', 'url': '/api/media/clip', 'data_url': None})):
            with self.subTest(taken=taken):
                storage.chat_messages_table.truncate()
                storage.set_app_state('fun_offers', None)
                self.photo(taken, **extra)
                self.assertIsNone(self.look())

    def test_memories_off(self):
        self.photo(datetime(2024, 12, 21, 15, 0))
        self.settings(fun_memories_enabled=False)
        self.assertIsNone(self.look())

    def test_a_funded_family_goal_names_no_child(self):
        storage.add_reward({'id': 'goal', 'title': 'Movie night', 'cost': 20, 'pooled': True, 'active': True})
        storage.pool_contributions_table.insert({'id': 'c', 'reward_id': 'goal', 'member_id': 'child', 'amount': 20,
                                                 'ts': NOW.timestamp()})
        self.assertEqual(self.look(), 'celebration')
        found = self.shown()
        words = ' '.join((found['line'], found['title'], found['text']))
        self.assertIn('Movie night', words)
        self.assertNotIn('Casey', words)
        self.assertNotIn('20', words)
        self.assertEqual(found['card'], {'card': 'rewards', 'params': {}})
        self.model.assert_not_called()

    def test_only_a_household_project_is_celebrated(self):
        from services import projects
        for fields, kind in (({'audience': 'private'}, None), ({'audience': 'parents'}, None),
                             ({'audience': 'household', 'body_goal': True}, None), ({'audience': 'household'}, 'celebration')):
            with self.subTest(fields=fields):
                storage.projects_table.truncate()
                storage.set_app_state('fun_offers', None)
                pid = storage.add_project({'title': 'Paint the shed', 'owner_member_id': 'adult', 'created_by': 'adult',
                                           'shared_with': [], 'audience_rev': 2, **fields})
                with patch('time.time', return_value=NOW.timestamp()):
                    projects.set_state(pid, 'done', self.adult)
                self.assertEqual(self.look(), kind)
        self.assertIn('Paint the shed', self.shown()['line'])
        self.assertEqual(self.shown()['card'], {'card': 'projects', 'params': {'project_id': pid}})


class Afterwards(Base):
    def planned(self):
        self.settings()
        made = self.fun.add_own(self.adult, title='Paper boat race')['idea']
        planned = self.fun.plan(made['id'], self.adult, start=f'{SATURDAY}T10:00:00', minutes=60,
                                people=['adult', 'child'], confirm=True)
        self.assertEqual(planned['status'], 'success')
        storage.set_cached_schedule({'events': [busy('google-1', '10:00', '11:00', 'adult-cal')], 'assignments': {}})
        return made['id']

    def test_asked_once_after_it_ends(self):
        idea = self.planned()
        self.assertIsNone(self.shown(hours=1))
        found = self.shown(hours=4)
        self.assertEqual((set(found), found['kind']), (KEYS, 'followup'))
        self.assertIn('Paper boat race', found['line'])
        self.assertEqual([c['id'] for c in found['choices']], ['loved', 'fine', 'not_again'])
        self.assertIsNone(self.shown(self.child, hours=4))
        self.assertEqual(self.shown(hours=6)['id'], found['id'])
        self.assertIsNone(self.shown(days=1))
        self.assertEqual(self.fun.get_visible(idea, self.adult)['state'], 'planned')

    def test_an_answer_ends_it(self):
        idea = self.planned()
        self.shown(hours=4)
        for bad in ('great', None):
            self.assertEqual(self.fun.after(idea, self.adult, bad)['status'], 'error')
        self.assertEqual(self.fun.after(idea, self.adult, 'not_again')['idea']['state'], 'done')
        self.assertIsNone(self.shown(hours=4))
        self.assertEqual(storage.get_fun_idea(idea)['reactions'], {'adult': 'not_again'})
        self.model.return_value = {'ideas': [candidate('Paper boat race'), candidate('Build a fort')]}
        titles = [i['title'] for i in self.fun.suggest(self.adult, when='tomorrow', now=self.at(hours=5))['ideas']]
        self.assertEqual(titles, ['Build a fort'])

    def test_a_cancelled_event_is_not_asked_about(self):
        self.planned()
        storage.set_cached_schedule({'events': [], 'assignments': {}})
        self.assertIsNone(self.shown(hours=4))


class Routes(Base):
    def test_home_open_carries_it_and_dismiss_hides_it(self):
        self.look()
        self.start('main._built_card_actor', return_value=self.adult)
        self.start('main._fun_viewer', return_value=self.adult)
        client = TestClient(main.app)
        self.at()
        with patch('services.fun_offers._now', return_value=NOW):
            found = client.post('/api/me/argyle_home/open').json()['suggestion']
            self.assertEqual(set(found), KEYS)
            self.assertEqual(client.post(f"/api/fun/offers/{found['id']}/dismiss").status_code, 200)
            self.assertIsNone(client.post('/api/me/argyle_home/open').json()['suggestion'])
            with patch('services.fun_offers.suggestion', side_effect=RuntimeError('broken')):
                opened = client.post('/api/me/argyle_home/open')
                self.assertEqual((opened.status_code, opened.json()['suggestion']), (200, None))


if __name__ == '__main__':
    unittest.main()
