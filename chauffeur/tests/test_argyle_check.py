"""The check endpoint runs the personal DM rail without household writes."""
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
from unittest.mock import patch

from harness import check  # noqa: F401 -- isolate storage in TEMP before main
from fastapi.testclient import TestClient
import main
from services import agent_router, agent_tools_v2 as tools, auth, ha_api, model_pools, storage


class CheckTests(unittest.TestCase):
    def setUp(self):
        for table in (storage.members_table, storage.member_tokens_table,
                      storage.chat_channels_table, storage.chat_messages_table,
                      storage.agent_action_proposals_table, storage.argyle_memories_table,
                      storage.argyle_gaps_table, storage.app_state_table, storage.shopping_lists_table):
            table.truncate()
        self.actor = {'id': 'check-parent', 'name': 'Test parent', 'role': 'parent'}
        storage.add_member(self.actor)
        storage.add_member({'id': 'check-child', 'name': 'Test child', 'role': 'child'})
        self.token = storage.create_member_token(self.actor['id'])
        self.child_token = storage.create_member_token('check-child')
        self.channel = storage.get_or_create_dm(self.actor['id'], 'argyle')
        storage.set_cached_schedule({'events': []})
        model_pools.reset_cooldowns()
        self.addCleanup(model_pools.reset_cooldowns)
        for obj, name, value in (
            (storage, 'get_settings', {'auth_enforce': True, 'calendar_ids': [],
                                      'model_pool_lite': 'gemini-check-flash-lite',
                                      'model_pool_gemma': 'gemma-check', 'ha_base_url': ''}),
            (model_pools, 'credentials', ('', 'fake')),
            (ha_api, 'get_states', []), (ha_api, 'get_entity_registry', []),
            (ha_api, 'get_area_map', []), (ha_api, 'get_device_registry', []),
            (ha_api, 'get_exposed', {}),
        ):
            stub = patch.object(obj, name, return_value=value)
            stub.start()
            self.addCleanup(stub.stop)
        stub = patch.object(auth, 'enforcing', return_value=True)
        stub.start()
        self.addCleanup(stub.stop)
        self.client = TestClient(main.app)  # no lifespan/background services

    def ask(self, rounds, ask='What is happening?', **kwargs):
        with patch.object(agent_router, 'call_model', side_effect=rounds) as model:
            response = self.client.post('/api/argyle/check', json={'ask': ask},
                                        headers={'x-member-token': self.token}, **kwargs)
        self.assertGreater(model.call_count, 0)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def snapshot(self):
        return {name: getattr(storage, name).all() for name in (
            'chat_messages_table', 'chat_channels_table', 'agent_action_proposals_table',
            'argyle_memories_table', 'argyle_gaps_table', 'shopping_lists_table', 'app_state_table',
            'geocode_cache_table', 'distance_cache_table', 'live_traffic_table', 'route_geometry_cache_table')}

    def test_parent_contract_and_shared_dm_arguments(self):
        out = self.ask([{'message': 'A quiet day.'}])
        self.assertEqual(set(out), {'reply', 'tools', 'skipped', 'elapsed_ms'})
        self.assertEqual(set(out['reply']), {'body', 'card', 'device_action', 'sender_member_id', 'id'})
        self.assertEqual(out['reply']['body'], 'A quiet day.')
        self.assertIsNone(out['reply']['card'])
        self.assertIsNone(out['reply']['device_action'])
        self.assertEqual(out['reply']['sender_member_id'], 'argyle')
        self.assertTrue(out['reply']['id'].startswith('check-'))
        self.assertIsInstance(out['elapsed_ms'], int)
        from services import argyle_check
        with patch.object(agent_router, 'process_agent_request', return_value={'message': 'Done'}) as process:
            argyle_check.run_check('Hello', self.actor)
        kwargs = process.call_args.kwargs
        self.assertEqual(kwargs['source'], 'family')
        self.assertEqual(kwargs['acting_member'], self.actor)
        self.assertEqual(kwargs['style_member'], self.actor)
        self.assertEqual(kwargs['focus_key'], 'channel:' + self.channel['id'])
        self.assertEqual(kwargs['history'], [])

    def test_auth_and_validation(self):
        for headers in ({'x-member-token': self.child_token}, {'x-device-token': 'fake-device'}, {}):
            with patch.object(storage, 'get_device_by_token', return_value={'device_id': 'wall'}):
                response = self.client.post('/api/argyle/check', json={'ask': 'Hi'}, headers=headers)
            self.assertIn(response.status_code, (401, 403))
            if headers:
                self.assertEqual(response.status_code, 403)
        for body in ({}, {'ask': ''}, {'ask': '  '}, {'ask': 123}, {'ask': None},
                     {'ask': 'x' * 2001}, [], None):
            response = self.client.post('/api/argyle/check', json=body,
                                        headers={'x-member-token': self.token})
            self.assertEqual(response.status_code, 400, (body, response.text))

    def test_writes_fail_closed_in_both_dispatch_paths(self):
        calls = [{'name': name, 'arguments': {'title': 'Test'}} for name in (
            'claim_chore', 'start_project', 'memory', 'style', 'report_gap',
            'launch_mission', 'propose_family_action', 'unknown_future_tool')]
        before = self.snapshot()
        with patch.object(tools, 'claim_chore', side_effect=AssertionError('write called')), \
                patch.dict(tools.TOOL_HANDLERS, {'claim_chore': lambda args: self.fail('handler called')}), \
                patch.object(main, 'trigger_background_refresh', side_effect=AssertionError('refresh')):
            out = self.ask([{'tool_calls': calls}, {'message': 'Check complete.'},
                            {'message': 'Check complete.'}])
        self.assertEqual(out['skipped'], [{'name': c['name'], 'args': c['arguments']} for c in calls])
        self.assertEqual(len(out['tools']), len(calls))
        self.assertTrue(all(t['ran'] is False and t['status'] == 'error' for t in out['tools']))
        self.assertEqual(self.snapshot(), before)

    def test_read_runs_and_failures_are_recorded(self):
        call = {'name': 'get_weather', 'arguments': {'days': 2}}
        with patch.object(tools, 'get_weather', return_value={'status': 'success', 'message': 'Sunny'}) as read:
            out = self.ask([{'tool_calls': [call]}, {'message': 'Sunny.'}])
        read.assert_called_once_with(days=2)
        self.assertEqual(out['tools'], [{'name': 'get_weather', 'args': {'days': 2},
                                        'ran': True, 'status': 'success'}])
        self.assertEqual(out['skipped'], [])

    def test_phone_route_and_card_offer_match_dm(self):
        storage.set_cached_schedule({'events': [{'id': 'check-event', 'title': 'Test academy',
            'location': '123 Example Street', 'start': '2026-12-10T15:00:00-05:00',
            'end': '2026-12-10T16:00:00-05:00'}]})
        out = self.ask([{'tool_calls': [{'name': 'open_on_phone', 'arguments': {
            'kind': 'route', 'target': 'Test academy'}}]}])
        self.assertEqual(out['reply']['device_action']['kind'], 'route')
        self.assertTrue(out['tools'][0]['ran'])
        args = {'card': 'day', 'params': {'date': '2026-12-10'},
                'line': 'Your day.', 'offer': {'label': 'Add it', 'action_type': 'create_event',
                                              'summary': 'Add an event', 'payload': {}}}
        expected = tools.handle_show_card(args, actor=self.actor)
        self.assertEqual(expected['status'], 'success', expected)
        out = self.ask([{'tool_calls': [{'name': 'show_card', 'arguments': args}]}])
        self.assertEqual(out['reply']['card'], expected['card'])

    def test_model_failure_uses_dm_fallback_and_context_resets(self):
        out = self.ask([{'error': 'offline', 'transient': True}])
        self.assertIn('overloaded', out['reply']['body'])
        self.assertIsInstance(out['error'], str)
        from services import argyle_check
        self.assertIsNone(argyle_check.active.get())
        with patch.dict(tools.TOOL_HANDLERS, {'claim_chore': lambda args: {'status': 'success'}}):
            self.assertEqual(tools.execute_tool('claim_chore', {})['status'], 'success')
        out = self.ask([RuntimeError('offline')])
        self.assertIn('error talking to the AI service', out['reply']['body'])
        self.assertIsNone(argyle_check.active.get())
        with patch.object(agent_router, 'process_agent_request', side_effect=RuntimeError('offline')):
            out = argyle_check.run_check('Hi', self.actor)
        self.assertEqual(out['reply']['body'], 'Sorry — I hit an error handling that.')
        self.assertIsNone(argyle_check.active.get())

    def test_no_dm_is_created_and_no_refresh(self):
        from services import argyle_check
        storage.chat_channels_table.truncate()
        with patch.object(agent_router, 'process_agent_request', return_value={
                'message': 'Done.', 'schedule_dirty': True}) as process, \
                patch.object(main, 'trigger_background_refresh', side_effect=AssertionError('refresh')):
            argyle_check.run_check('Hi', self.actor)
        self.assertIsNone(process.call_args.kwargs['focus_key'])
        self.assertEqual(len(storage.chat_channels_table), 0)

    def test_direct_executor_skipped_and_ran_and_exception(self):
        from services import argyle_check
        recorder = argyle_check.Recorder()
        token = argyle_check.active.set(recorder)
        try:
            with patch.dict(tools.TOOL_HANDLERS, {
                    'claim_chore': lambda args: self.fail('write'),
                    'get_weather': lambda args: {'status': 'success'}}):
                result = tools.execute_tool('claim_chore', {'title': 'Test'})
                self.assertEqual(result['message'], 'Not run in check mode: claim_chore would change the house.')
                tools.execute_tool('get_weather', {})
            with patch.dict(tools.TOOL_HANDLERS, {'get_weather': lambda args: 1 / 0}):
                tools.execute_tool('get_weather', {})
        finally:
            argyle_check.active.reset(token)
        self.assertEqual([r['ran'] for r in recorder.tools], [False, True, True])
        self.assertEqual([r['status'] for r in recorder.tools], ['error', 'success', 'error'])

    def test_read_side_effects_stay_in_the_check(self):
        from services import argyle_check, argyle_memory, meals, triage
        storage.set_app_state('check-marker', {'value': 'original'})
        before = self.snapshot()
        recorder = argyle_check.Recorder()
        token = argyle_check.active.set(recorder)
        try:
            with patch.object(storage, 'get_settings', return_value={'ai_memory': 'Use short answers'}), \
                    patch.object(storage, 'add_argyle_memory', side_effect=AssertionError('memory write')), \
                    patch.object(storage, 'update_settings', side_effect=AssertionError('settings write')):
                self.assertIn('Use short answers', argyle_memory.prompt_block())
            storage.set_app_state('check-marker', {'value': 'local'})
            self.assertEqual(storage.get_app_state('check-marker'), {'value': 'local'})
            triage.set_focus('channel:' + self.channel['id'], 'thread', 'test', 'Test thread')
            self.assertIn('channel:' + self.channel['id'], storage.get_app_state(triage.FOCUS_KEY))
            first = storage.ensure_default_shopping_list()
            self.assertEqual(first, storage.ensure_default_shopping_list())
            with patch.object(main, 'refresh_schedule_logic', side_effect=AssertionError('schedule refresh')) as refresh:
                result = tools.execute_tool('get_current_state', {}, actor=self.actor)
                self.assertIn('schedule', result, result)
                refresh.assert_not_called()
            with patch.object(meals, 'grocery_day_candidates', return_value=[]):
                meals.suggest_grocery_weekday()
            storage.set_cached_geocode('Test address', 1, 2)
            storage.set_cached_travel_time('Test origin', 'Test destination', 10)
            storage.set_cached_travel_times_bulk([{'origin': 'Test origin', 'destination': 'Test destination',
                                                   'duration_mins': 10}])
            storage.set_cached_day_of_traffic('Test origin', 'Test destination', 10, 'early')
            storage.set_cached_route_geometry('Test origin', 'Test destination', 'driving', {})
        finally:
            argyle_check.active.reset(token)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(storage.get_app_state('check-marker'), {'value': 'original'})

    def test_compose_and_dm_have_identical_reply(self):
        from services import argyle_check
        model_reply = {'tool_calls': [{'name': 'compose_card', 'arguments': {
            'line': 'Your answer.', 'card': {'header': {'title': 'Answer'},
                                          'parts': [{'type': 'note', 'text': 'Some details.'}]}}}]}
        with patch('services.built_cards.datetime') as clock, \
                patch.object(agent_router, 'call_model', return_value=model_reply), \
                patch.object(tools, '_post_chat_message') as post:
            clock.now.return_value = datetime(2026, 12, 9, 12, 0)
            checked = argyle_check.run_check(' @argyle Show the answer ', self.actor)
            main._run_argyle_mention(self.channel, self.actor, 'Show the answer')
        self.assertEqual(checked['reply']['body'], post.call_args.args[2])
        self.assertEqual(checked['reply']['card'], post.call_args.kwargs['card'])
        self.assertEqual(checked['reply']['device_action'], post.call_args.kwargs['device_action'])
        self.assertEqual(checked['tools'][0]['name'], 'compose_card')

    def test_claim_followup_cannot_launch_work(self):
        out = self.ask([{'message': 'I started a project for you.'},
                        {'tool_calls': [{'name': 'start_project', 'arguments': {'goal': 'Test'}}]},
                        {'message': 'It needs a person.'}])
        self.assertEqual(out['skipped'][0]['name'], 'start_project')
        self.assertEqual(out['reply']['body'], 'It needs a person.')

    def test_context_isolated_between_parallel_and_normal_calls(self):
        from services import argyle_check
        barrier = Barrier(2)
        def worker(label):
            recorder = argyle_check.Recorder()
            token = argyle_check.active.set(recorder)
            try:
                storage.set_app_state('parallel-marker', label)
                barrier.wait(timeout=10)
                result = tools.execute_tool('claim_chore', {'label': label})
                self.assertEqual(storage.get_app_state('parallel-marker'), label)
                self.assertEqual(result['status'], 'error')
                return recorder.tools
            finally:
                argyle_check.active.reset(token)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(worker, ['first', 'second']))
        self.assertEqual([r[0]['args']['label'] for r in results], ['first', 'second'])
        self.assertIsNone(storage.get_app_state('parallel-marker'))
        self.assertIsNone(argyle_check.active.get())

    def test_repeated_calls_are_traced_without_running_again(self):
        call = {'name': 'get_weather', 'arguments': {'days': 2}}
        with patch.object(tools, 'get_weather', return_value={'status': 'success', 'message': 'Sunny'}) as read:
            out = self.ask([{'tool_calls': [call]}, {'message': 'Sunny.', 'tool_calls': [call]}])
        read.assert_called_once()
        self.assertEqual([t['ran'] for t in out['tools']], [True, False])

    def test_provider_household_side_effects_are_suppressed_but_costs_count(self):
        import time
        from services import argyle_check, paid_fallback
        recorder = argyle_check.Recorder()
        token = argyle_check.active.set(recorder)
        try:
            with patch.object(storage, 'ensure_argyle_member') as ensure, \
                    patch.object(paid_fallback, 'status') as status, \
                    patch('services.model_pools.threading.Thread') as thread:
                paid_fallback.notify_parents('Test notice')
                self.assertIsNone(paid_fallback.note_throttle({}))
                model_pools._maybe_discover('interactive', 'fake', {})
                ensure.assert_not_called()
                status.assert_not_called()
                thread.assert_not_called()
            state = {'day': datetime.now().astimezone().date().isoformat(), 'events': [],
                     'used_today': 0, 'asked_today': False, 'notified_today': False,
                     'until': time.time() + 300, 'activated_by': 'parent'}
            with patch.object(paid_fallback, '_state', state), \
                    patch.object(model_pools, 'api_key_for_pool', return_value='fake'):
                self.assertTrue(paid_fallback.count_call({'llm_paid_fallback_daily_cap': 10}))
        finally:
            argyle_check.active.reset(token)
        self.assertEqual(storage.get_app_state('llm_paid_fallback')['used_today'], 1)


if __name__ == '__main__':
    unittest.main()
