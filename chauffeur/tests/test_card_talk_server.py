"""Talking to the card runs through the real HTTP, router and push entry points."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import unittest
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from harness import check  # noqa: F401 (storage lives under TEMP)
from fastapi.testclient import TestClient
import main
from services import (agent_router, agent_tools_v2 as tools, auth, built_cards,
                      app_voice, card_talk, chat_actions, coverage_options, family_digest, storage)


def offer():
    return {'label': 'Ask Robin to cover it?', 'action_type': 'ask_deal',
            'summary': 'Ask about covering the ride', 'payload': {'event_id': 'ev1'}}


def built():
    return {'header': {'title': 'Ride notes'}, 'parts': [{'type': 'note', 'text': 'A ride today'}]}


class CardTalkServerTests(unittest.TestCase):
    def setUp(self):
        for table in (storage.members_table, storage.chat_channels_table, storage.chat_messages_table,
                      storage.agent_action_proposals_table, storage.app_state_table):
            table.truncate()
        for mid, role in (('robin', 'parent'), ('ellis', 'adult'), ('child', 'child'),
                          ('helper', 'helper'), ('guest', 'guest')):
            storage.add_member({'id': mid, 'name': mid.title(), 'role': role})
        self.actor = storage.get_member('robin')
        self.dm = {'id': 'dm-robin', 'kind': 'dm', 'member_ids': ['robin', 'argyle']}
        self.family = {'id': 'family', 'kind': 'family', 'member_ids': []}
        for channel in (self.dm, self.family):
            storage.chat_channels_table.insert(channel)
        self.headers = {mid: {'X-Member-Token': storage.create_member_token(
            mid, proof='password', minted_on='personal')}
            for mid in ('robin', 'ellis', 'child', 'helper', 'guest')}
        for target, name, value in ((storage, 'get_settings', {'auth_enforce': True}),):
            p = patch.object(target, name, return_value=value)
            p.start(); self.addCleanup(p.stop)
        self.client = TestClient(main.app, headers={
            'x-ingress-path': '/api/hassio_ingress/test', 'x-forwarded-for': '192.0.2.10'})

    def post_context(self, context, channel='dm-robin'):
        with patch.object(main, '_run_argyle_mention'), patch.object(main, '_fanout_message_notifications'), \
                patch.object(main, '_push_message_event'):
            r = self.client.post(f'/api/channels/{channel}/messages', json={
                'sender_member_id': 'robin', 'body': 'Move that to four', 'context': context},
                headers=self.headers['robin'])
        self.assertEqual(r.status_code, 200, r.text)
        return storage.get_chat_message(r.json()['id'])

    def test_screen_context_is_checked_and_personal(self):
        raw = {'kind': 'card', 'card': 'drive', 'params': {'event_id': 'ev1', 'leg_id': 'leg1'}}
        self.assertEqual(self.post_context(raw)['context'], card_talk.screen_context(raw))
        for bad in ({'kind': 'card', 'card': '<b>day</b>'}, {'kind': 'unknown'},
                    {'kind': 'card', 'card': 'day', 'params': {'date': '<b>today</b>'}}):
            self.assertIsNone(self.post_context(bad).get('context'))
        self.assertIsNone(self.post_context(raw, 'family').get('context'))
        grouped = {**self.dm, 'id': 'shared-dm', 'member_ids': ['robin', 'ellis', 'argyle']}
        storage.chat_channels_table.insert(grouped)
        self.assertIsNone(self.post_context(raw, 'shared-dm').get('context'))
        drive = {'kind': 'drive', 'event_id': 'x' * 90, 'leg_id': 'leg1', 'label': 'Trip', 'extra': True}
        for channel in ('dm-robin', 'family'):
            self.assertEqual(self.post_context(drive, channel)['context'], {
                'kind': 'drive', 'event_id': 'x' * 80, 'leg_id': 'leg1', 'label': 'Trip'})

    def test_built_context_has_only_active_non_system_members(self):
        storage.add_member({'id': 'archived', 'name': 'Archived', 'role': 'adult', 'status': 'archived'})
        storage.add_member({'id': 'disabled', 'name': 'Disabled', 'role': 'adult', 'status': 'disabled'})
        storage.add_member({'id': 'system', 'name': 'System', 'role': 'adult', 'system': True})
        for mid in ('robin', 'archived', 'disabled', 'system', 'unknown'):
            raw = {'kind': 'built_card', 'card': {
                'header': {'title': 'People'}, 'parts': [{'type': 'people', 'members': [mid]}]}}
            ctx = self.post_context(raw).get('context')
            self.assertEqual(bool(ctx), mid == 'robin')

    def voice_context(self, raw):
        client = TestClient(main.app, headers=self.headers['robin'])
        request_id = uuid4().hex
        with patch.object(main, '_fanout_message_notifications'), patch.object(main, '_push_message_event'), \
                patch.object(agent_router, 'process_agent_request', return_value={
                    'status': 'success', 'message': 'Read the card'}) as agent:
            started = client.post('/api/app-voice/start', json={
                'request_id': request_id, 'channel_id': self.dm['id'], 'context': raw})
            self.assertEqual(started.status_code, 200, started.text)
            text = client.post(f'/api/app-voice/{request_id}/text', json={'text': 'Move that to four'})
            self.assertEqual(text.status_code, 200, text.text)
            result = client.post(f'/api/app-voice/{request_id}/run')
            self.assertEqual(result.status_code, 200, result.text)
        self.addCleanup(app_voice._turns.clear)
        messages = storage.get_channel_messages(self.dm['id'])
        transcript = next(m for m in messages if m.get('phone_request_id') == request_id)
        return transcript.get('context'), agent.call_args.kwargs.get('screen_context')

    def test_voice_context_is_stored_and_reaches_agent(self):
        for raw in ({'kind': 'card', 'card': 'drive', 'params': {'event_id': 'ev1', 'leg_id': 'leg1'}},
                    {'kind': 'built_card', 'card': built()}):
            with self.subTest(raw=raw):
                expected = card_talk.screen_context(raw)
                self.assertEqual(self.voice_context(raw), (expected, expected))

    def test_voice_three_argument_worker_gets_stored_message_id(self):
        raw = {'kind': 'card', 'card': 'day', 'params': {'date': 'today'}}
        token = self.headers['robin']['X-Member-Token']
        turn = app_voice.begin(self.actor, token, uuid4().hex, self.dm['id'], context=raw)
        self.addCleanup(app_voice._turns.clear)
        turn.text('Move that to four')
        seen = []

        def worker(channel, sender, body):
            self.assertIs(app_voice.current.get(), turn)
            stored = storage.get_chat_message(turn.message_id)
            self.assertEqual(stored['context'], card_talk.screen_context(raw))
            self.assertEqual(stored['phone_request_id'], turn.id)
            seen.append(stored['id'])
            # The agent must read the stored transcript, rather than turn.context.
            turn.context = None
            return main._run_argyle_mention(channel, sender, body)

        with patch.object(main, '_fanout_message_notifications'), patch.object(main, '_push_message_event'), \
                patch.object(agent_router, 'process_agent_request', return_value={
                    'status': 'success', 'message': 'Read the card'}) as agent:
            result = app_voice.run(turn, worker)
        self.assertEqual(seen, [turn.message_id])
        self.assertEqual(result['reply'], 'Read the card')
        self.assertEqual(agent.call_args.kwargs['screen_context'], card_talk.screen_context(raw))
        self.assertIsNone(app_voice.current.get())

    def test_bad_voice_context_does_not_refuse_turn(self):
        storage.add_member({'id': 'disabled', 'name': 'Disabled', 'role': 'adult', 'status': 'disabled'})
        for raw in (None, [], {'kind': 'card', 'card': 'unknown'},
                    {'kind': 'card', 'card': 'day', 'params': {'date': '<b>today</b>'}},
                    {'kind': 'built_card', 'card': {'header': {'title': 'People'},
                        'parts': [{'type': 'people', 'members': ['disabled']}]}},
                    {'kind': 'drive', 'event_id': 'ev1'}):
            with self.subTest(raw=raw):
                self.assertEqual(self.voice_context(raw), (None, None))

    def test_voice_context_cannot_enable_shared_channel_turn(self):
        client = TestClient(main.app, headers=self.headers['robin'])
        shared = {**self.dm, 'id': 'shared-voice', 'member_ids': ['robin', 'ellis', 'argyle']}
        storage.chat_channels_table.insert(shared)
        for channel in ('family', shared['id']):
            result = client.post('/api/app-voice/start', json={'request_id': uuid4().hex,
                'channel_id': channel, 'context': {'kind': 'card', 'card': 'day'}})
            self.assertEqual(result.status_code, 403, result.text)
            self.assertEqual(storage.get_channel_messages(channel), [])

    def message(self, sender='argyle', card=None, mid='offer-msg', channel=None):
        msg = {'id': mid, 'channel_id': channel or self.dm['id'], 'sender_member_id': sender,
               'body': 'Here is the ride', 'ts': '2026-12-08T12:00:00',
               'card': card if card is not None else {
                   'kind': 'app_card', 'card': 'drive', 'params': {'event_id': 'ev1'}, 'offer': offer()}}
        storage.add_chat_message(msg)
        return msg

    def test_mention_reads_context_of_requested_message(self):
        contexts = [card_talk.screen_context({'kind': 'card', 'card': 'day'}),
                    card_talk.screen_context({'kind': 'built_card', 'card': built()}),
                    {'kind': 'drive', 'event_id': 'ev1'}, None]
        for i, ctx in enumerate(contexts):
            msg = self.message(sender='robin', mid=f'context-{i}')
            storage.chat_messages_table.update({'context': ctx}, storage.Query().id == msg['id'])
            with patch.object(agent_router, 'process_agent_request', return_value={'message': 'Done'}) as agent, \
                    patch.object(tools, '_post_chat_message'):
                main._run_argyle_mention(self.dm, self.actor, 'Move that', msg['id'])
            self.assertEqual(agent.call_args.kwargs.get('screen_context'), ctx if i < 2 else None)

    def test_context_reaches_real_model_prompt(self):
        ctx = card_talk.screen_context({'kind': 'card', 'card': 'drive', 'params': {'event_id': 'ev1'}})
        with patch.object(agent_router, 'call_gemma_with_fallback', return_value={'message': 'Read it'}) as model:
            result = agent_router.process_agent_request('Move that', source='family',
                acting_member=self.actor, screen_context=ctx)
        self.assertEqual(result['message'], 'Read it')
        self.assertIn(card_talk.context_prompt(ctx), model.call_args.args[2])
        self.assertIn('On screen:', model.call_args.args[2])

    def test_offer_handlers_validate_and_scope(self):
        for handler, args in ((tools.handle_show_card, {'card': 'day', 'line': 'Today'}),
                              (tools.handle_compose_card, {'card': built(), 'line': 'Notes'})):
            with self.subTest(handler=handler.__name__):
                res = handler({**args, 'offer': offer()}, actor=self.actor)
                self.assertEqual(res['card']['offer'], card_talk.validate_offer(offer()))
                self.assertEqual(built_cards.message_for_viewer(
                    {'card': res['card'], 'channel_id': self.dm['id']}, self.actor)['card'], res['card'])
                for actor in ({'id': 'helper', 'role': 'helper'}, {'id': 'guest', 'role': 'guest'}, None):
                    res = handler({**args, 'offer': offer()}, actor=actor)
                    self.assertEqual(res['status'], 'success')
                    self.assertNotIn('offer', res['card'])
                bad = {**offer(), 'label': '<b>Yes?</b>'}
                with self.assertRaises(ValueError) as exc:
                    card_talk.validate_offer(bad)
                self.assertEqual(handler({**args, 'offer': bad}, actor=self.actor),
                                 {'status': 'error', 'message': str(exc.exception)})
                for bad in ([], {'label': 'Yes?'}):
                    self.assertEqual(handler({**args, 'offer': bad}, actor=self.actor)['status'], 'error')
                # A model that sends offer: null means no offer, not a refused card.
                res = handler({**args, 'offer': None}, actor=self.actor)
                self.assertEqual(res['status'], 'success')
                self.assertNotIn('offer', res['card'])

    def test_offer_schema_and_terminal_router(self):
        for name, args in (('show_card', {'card': 'day', 'line': 'Today', 'offer': offer()}),
                           ('compose_card', {'card': built(), 'line': 'Notes', 'offer': offer()})):
            schema = tools.TOOL_SCHEMAS[name]
            prop = schema['properties']['offer']
            self.assertNotIn('type', prop)
            self.assertNotIn('required', prop)
            obj = next(branch for branch in prop['anyOf'] if branch.get('type') == 'object')
            self.assertEqual(set(obj['properties']), {'label', 'action_type', 'summary', 'payload'})
            self.assertEqual(set(obj['required']), {'label', 'action_type', 'summary', 'payload'})
            self.assertIn({'type': 'null'}, prop['anyOf'])
            self.assertNotIn('offer', schema['required'])
            self.assertIn('yes/no question', prop['description'])
            for actor in (self.actor, {'id': 'helper', 'role': 'helper'}):
                if name == 'compose_card' and actor != self.actor:
                    continue
                with patch.object(agent_router, 'call_gemma_with_fallback', return_value={
                    'tool_calls': [{'name': name, 'arguments': args}]}) as model:
                    result = agent_router.process_agent_request('Show it', source='family', acting_member=actor)
                model.assert_called_once()
                self.assertEqual('offer' in result['card'], actor == self.actor)

    def tap(self, mid='offer-msg', actor='robin'):
        return self.client.post('/api/me/card_offer', json={'message_id': mid}, headers=self.headers[actor])

    def test_offer_runs_once_and_saves_outcome(self):
        self.message()
        with patch.object(chat_actions, 'create_action_proposal', return_value={
                'status': 'success', 'proposal_id': 'prop1'}) as create, \
                patch.object(chat_actions, 'act_on_proposal', return_value={
                    'status': 'success', 'message': 'Asked Robin'}) as act, \
                patch.object(storage, 'update_action_proposal') as bind, \
                patch.object(main, '_push_message_event') as push:
            first, second = self.tap(), self.tap()
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(second.json(), first.json())
        self.assertEqual(first.json()['outcome'], {
            'status': 'done', 'message': 'Asked Robin', 'proposal_id': 'prop1'})
        create.assert_called_once_with('ask_deal', offer()['summary'], offer()['payload'], created_by_member_id='robin')
        bind.assert_called_once_with('prop1', {'channel_id': self.dm['id']})
        act.assert_called_once_with('prop1', 'approve', self.actor)
        push.assert_called_once_with(self.dm['id'], self.dm['member_ids'])
        self.assertEqual(storage.get_chat_message('offer-msg')['card'], first.json()['card'])

    def test_simultaneous_taps_execute_once(self):
        self.message()
        with patch.object(chat_actions, 'create_action_proposal', return_value={
                'status': 'success', 'proposal_id': 'prop1'}) as create, \
                patch.object(chat_actions, 'act_on_proposal', return_value={
                    'status': 'success', 'message': 'Done'}) as act, patch.object(main, '_push_message_event'):
            with ThreadPoolExecutor(max_workers=4) as pool:
                responses = list(pool.map(lambda _: self.tap(), range(4)))
        self.assertTrue(all(r.status_code == 200 for r in responses))
        self.assertTrue(all(r.json() == responses[0].json() for r in responses))
        create.assert_called_once(); act.assert_called_once()
        self.assertEqual(main._card_offer_locks, {})

    def test_offer_refreshes_only_after_a_dirty_action(self):
        for dirty in (True, False):
            with self.subTest(dirty=dirty):
                mid = 'dirty-' + str(dirty)
                self.message(mid=mid)
                with patch.object(chat_actions, 'create_action_proposal', return_value={
                        'status': 'success', 'proposal_id': 'prop1'}), \
                        patch.object(storage, 'update_action_proposal'), \
                        patch.object(chat_actions, 'act_on_proposal', return_value={
                            'status': 'success', 'message': 'Done', 'schedule_dirty': dirty}), \
                        patch.object(main, '_push_message_event'), \
                        patch.object(main, 'trigger_background_refresh') as refresh:
                    first = self.tap(mid)
                    self.assertEqual(first.status_code, 200, first.text)
                    self.assertEqual(refresh.call_count, int(dirty))
                    refresh.reset_mock()
                    self.assertEqual(self.tap(mid).json(), first.json())
                    refresh.assert_not_called()
                self.assertEqual(main._card_offer_locks, {})

    def test_offer_lock_is_reclaimed_when_reload_fails(self):
        msg = self.message()
        with patch.object(storage, 'get_chat_message', side_effect=[msg, None]):
            self.assertEqual(self.tap().status_code, 404)
        self.assertEqual(main._card_offer_locks, {})

    def test_mentions_store_offers_only_in_personal_dm_without_mutating_card(self):
        group = {'id': 'group', 'kind': 'group', 'member_ids': ['robin', 'ellis', 'argyle']}
        storage.chat_channels_table.insert(group)
        for card in (tools.handle_show_card({'card': 'day', 'line': 'Today', 'offer': offer()},
                                           actor=self.actor)['card'],
                     tools.handle_compose_card({'card': built(), 'line': 'Notes', 'offer': offer()},
                                              actor=self.actor)['card']):
            for channel in (self.family, group, self.dm):
                with self.subTest(kind=card['kind'], channel=channel['id']), \
                        patch.object(agent_router, 'process_agent_request', return_value={
                            'message': 'Here it is', 'card': card}), \
                        patch.object(main, '_fanout_message_notifications'), \
                        patch.object(main, '_push_message_event'):
                    main._run_argyle_mention(channel, self.actor, '@argyle show it')
                stored = storage.get_channel_messages(channel['id'])[-1]
                self.assertEqual('offer' in stored['card'], channel == self.dm)
                self.assertIn('offer', card)

    def test_message_boundaries_strip_offers_except_for_dm_owner(self):
        for card in ({'kind': 'app_card', 'card': 'day', 'offer': offer()},
                     {**built_cards.message_card(built()), 'offer': offer()}):
            for channel in (self.dm, self.family):
                msg = {'channel_id': channel['id'], 'card': card, 'body': 'Here it is'}
                for viewer in (self.actor, storage.get_member('ellis'), storage.get_member('child'), None):
                    with self.subTest(kind=card['kind'], channel=channel['id'], viewer=viewer):
                        shown = built_cards.message_for_viewer(msg, viewer)
                        self.assertEqual('offer' in (shown['card'] or {}),
                                         channel == self.dm and viewer == self.actor)
                        self.assertEqual(shown['body'], msg['body'])
                        self.assertIn('offer', card)

    def test_offer_denies_invalid_actor_message_and_channel(self):
        self.assertEqual(auth.resolve('POST', '/api/me/card_offer'), auth.SIGNED_IN)
        self.assertEqual(auth.resolve_facet('POST', '/api/me/card_offer'), 'chat.agent')
        self.message()
        self.assertEqual(self.client.post('/api/me/card_offer', json={'message_id': 'offer-msg'}).status_code, 401)
        for actor in ('ellis', 'child', 'helper', 'guest'):
            self.assertEqual(self.tap(actor=actor).status_code, 403)
        self.assertEqual(self.tap('missing').status_code, 404)
        for body in ({}, {'message_id': ''}, {'message_id': []}, {'message_id': 123}):
            self.assertEqual(self.client.post('/api/me/card_offer', json=body,
                headers=self.headers['robin']).status_code, 400)
        for kw in ({'sender': 'robin'}, {'card': {'kind': 'app_card', 'card': 'day'}},
                   {'channel': 'family'}):
            self.message(mid='forbidden', **kw)
            self.assertEqual(self.tap('forbidden').status_code, 403)
            storage.chat_messages_table.remove(storage.Query().id == 'forbidden')

    def test_offer_errors_and_pending_are_persisted(self):
        cases = [({'status': 'error', 'message': 'Cannot create'}, None, 'error'),
                 ({'status': 'success', 'proposal_id': 'prop1'}, {'status': 'error', 'message': 'Refused'}, 'error'),
                 ({'status': 'success', 'proposal_id': 'prop1'}, {'status': 'pending', 'message': 'Waiting for Robin'}, 'pending'),
                 ({'status': 'success', 'proposal_id': 'prop1'}, {'status': 'waiting_choice', 'message': 'Choose a time'}, 'pending')]
        for i, (created, acted, status) in enumerate(cases):
            mid = f'outcome-{i}'
            self.message(mid=mid, card={**built_cards.message_card(built()), 'offer': offer()})
            with patch.object(chat_actions, 'create_action_proposal', return_value=created), \
                    patch.object(chat_actions, 'act_on_proposal', return_value=acted) as act, \
                    patch.object(main, '_push_message_event'):
                response = self.tap(mid)
                self.assertEqual(response.status_code, 200, response.text)
                outcome = response.json()['outcome']
                self.assertEqual(outcome['status'], status)
                self.assertEqual(outcome['message'], (acted or created)['message'])
                self.assertEqual(self.tap(mid).json(), response.json())
                self.assertEqual(act.call_count, int(acted is not None))

    def test_offer_execution_exception_is_saved_and_not_retried(self):
        self.message()
        with patch.object(chat_actions, 'create_action_proposal', return_value={
                'status': 'success', 'proposal_id': 'prop1'}), \
                patch.object(chat_actions, 'act_on_proposal', side_effect=RuntimeError('Action unavailable')) as act, \
                patch.object(main, '_push_message_event'):
            first, second = self.tap(), self.tap()
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()['outcome'], {
            'status': 'error', 'message': 'Action unavailable', 'proposal_id': 'prop1'})
        self.assertEqual(first.json(), second.json())
        act.assert_called_once()

    def test_react_and_edit_use_token_viewer_in_audit_mode(self):
        msg = self.message(sender='robin', card=built_cards.message_card(built()))
        with patch.object(auth, 'enforcing', return_value=False), \
                patch.object(main, '_push_message_event'), \
                patch.object(built_cards, 'message_for_viewer', wraps=built_cards.message_for_viewer) as render:
            for method, url, body in (
                    ('POST', f"/api/messages/{msg['id']}/react", {'member_id': 'child', 'emoji': '👍'}),
                    ('PATCH', f"/api/messages/{msg['id']}", {'member_id': 'child', 'body': 'Updated notes'})):
                r = self.client.request(method, url, json=body, headers=self.headers['robin'])
                self.assertEqual(r.status_code, 200, r.text)
                self.assertEqual(render.call_args.args[1]['id'], 'robin')
                self.assertEqual(r.json()['card']['kind'], 'built_card')

    def test_tokenless_react_and_edit_withhold_built_cards_in_audit_mode(self):
        msg = self.message(sender='robin', card=built_cards.message_card(built()))
        with patch.object(auth, 'enforcing', return_value=False), \
                patch.object(main, '_push_message_event'), \
                patch.object(main, '_acting_id', wraps=main._acting_id) as acting:
            r = self.client.get(f"/api/channels/{self.dm['id']}/messages?member_id=robin")
            self.assertEqual(r.status_code, 200, r.text)
            self.assertIsNone(r.json()[-1]['card'])
            for method, url, body in (
                    ('POST', f"/api/messages/{msg['id']}/react", {'member_id': 'robin', 'emoji': 'x'}),
                    ('PATCH', f"/api/messages/{msg['id']}", {'member_id': 'robin', 'body': 'Updated notes'})):
                acting.reset_mock()
                r = self.client.request(method, url, json=body)
                self.assertEqual(r.status_code, 200, r.text)
                self.assertIsNone(r.json()['card'])
                self.assertEqual([c.args[1] for c in acting.call_args_list], ['robin', None])


class CardPushTests(unittest.TestCase):
    def setUp(self):
        self.adult = {'id': 'robin', 'name': 'Robin', 'role': 'parent'}
        self.kid = {'id': 'child', 'name': 'Child', 'role': 'child'}
        for name, value in (('get_all_members', [self.adult, self.kid]),
                            ('get_settings', {}), ('get_member', self.adult)):
            p = patch.object(storage, name, return_value=value)
            p.start(); self.addCleanup(p.stop)
        p = patch.object(main, 'send_push_to_member')
        self.push = p.start(); self.addCleanup(p.stop)
        p = patch.object(family_digest, 'in_member_quiet_hours', return_value=False)
        p.start(); self.addCleanup(p.stop)

    def assert_link(self, url, path, card, params=None):
        self.assertEqual(urlsplit(url).path, urlsplit(path).path)
        query = parse_qs(urlsplit(url).query)
        for key, values in parse_qs(urlsplit(path).query).items():
            self.assertEqual(query[key], values)
        self.assertEqual(query['card'], [card])
        for key, value in (params or {}).items():
            self.assertEqual(query['card_' + key], [value])

    def test_ride_pushes_link_adults_and_preserve_kids(self):
        for fn in (main._notify_kids_ride_started, main._notify_ride_eta_update):
            for event_id, leg_id in (('ev1', 'leg1'), ('ev1', None), ('<bad>', 'leg1')):
                self.push.reset_mock()
                with patch.object(main, '_ride_event', return_value=({'id': event_id}, 'Practice')), \
                        patch.object(main, '_ride_audience', return_value=([self.kid], [self.adult], {}, 'Driver')), \
                        patch.object(main, '_leg_eta_label', return_value=' in ten minutes'), \
                        patch.object(main, '_leg_is_toward_kids', return_value=True), \
                        patch.object(family_digest, 'in_kid_quiet_hours', return_value=False), \
                        patch.object(storage, 'get_app_state', return_value={}), \
                        patch.object(storage, 'set_app_state'):
                    fn(event_id, leg_id=leg_id, now=datetime(2026, 12, 8, 12))
                calls = {c.args[0]: c for c in self.push.call_args_list}
                self.assertEqual(calls['child'].args[3], '/app')
                if event_id == '<bad>':
                    self.assertEqual(calls['robin'].args[3], '/app')
                else:
                    self.assert_link(calls['robin'].args[3], '/app', 'drive',
                        {'event_id': event_id, **({'leg_id': leg_id} if leg_id else {})})

    def test_chore_links_and_kid_paths(self):
        chore = {'title': 'Water fern', 'claimed_by': 'robin'}
        for kind, segment in (('done', 'check'), ('verified', 'mine'), ('rejected', 'mine')):
            self.push.reset_mock()
            main._notify_chore_event(kind, chore, actor_member=self.kid)
            self.assert_link(self.push.call_args.args[3], '/app?view=chores', 'chores', {'segment': segment})
        with patch.object(storage, 'get_member', return_value=self.kid):
            for kind in ('posted', 'verified', 'rejected'):
                self.push.reset_mock()
                main._notify_chore_event(kind, chore)
                self.assertEqual(self.push.call_args.args[3], '/app?view=chores')

    def test_catalog_fallback_and_available_chore_link(self):
        self.assert_link(main._card_notification_path(
            self.adult, 'chores', {'segment': 'available'}, '/app?view=chores'),
            '/app?view=chores', 'chores', {'segment': 'available'})
        self.assertEqual(main._card_notification_path(self.adult, 'unknown', {}, '/app?view=family'),
                         '/app?view=family')

    def test_coverage_link_preserves_actions_and_kids(self):
        for actor in (self.adult, self.kid):
            with patch.object(coverage_options, 'due_nudges', return_value=[{'id': 'ask1', 'asked_by': actor['id']}]), \
                    patch.object(coverage_options, 'nudge_body', return_value='Covered?'), \
                    patch.object(storage, 'get_member', return_value=actor), \
                    patch.object(storage, 'update_ask'), patch.object(main, 'send_push_with_actions') as push:
                self.assertEqual(main._sweep_coverage_nudges(), 1)
            data = push.call_args.args[4]
            self.assertEqual(data['action_posts']['cover_yes']['url'], '/api/coverage/asks/ask1/answer')
            if actor == self.kid:
                self.assertEqual(data['navigate_url'], '/app?tab=drives')
            else:
                self.assert_link(data['navigate_url'], '/app?tab=drives', 'needs_you')

    def test_reward_push(self):
        from fastapi import BackgroundTasks
        tasks = BackgroundTasks()
        with patch.object(storage, 'request_redemption', return_value='red1'), \
                patch.object(storage, 'get_member', return_value=self.kid), \
                patch.object(storage, 'get_rewards', return_value=[{'id': 'reward1', 'title': 'Book', 'cost': 5}]):
            main.redeem_reward('reward1', main.ChoreMemberRequest(member_id='child'), tasks)
            asyncio.run(tasks())
        self.assert_link(self.push.call_args.args[3], '/app?view=chores', 'rewards')

    def test_proposed_events_push(self):
        from services import email_ingest
        class StopLoop(BaseException):
            pass
        sleep = AsyncMock(side_effect=[None, StopLoop()])
        with patch.object(storage, 'get_settings', return_value={
                'ingest_email_enabled': True, 'ingest_email_user': 'synthetic@example.invalid'}), \
                patch.object(email_ingest, 'run_ingest', return_value={'proposed': 2}), \
                patch.object(main.asyncio, 'sleep', sleep):
            with self.assertRaises(StopLoop):
                asyncio.run(main.email_ingest_loop())
        self.assert_link(self.push.call_args.args[3], '/app?view=family', 'needs_you')


if __name__ == '__main__':
    unittest.main()
