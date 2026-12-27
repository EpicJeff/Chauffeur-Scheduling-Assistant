"""The check endpoint runs the personal DM rail without household writes."""
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
from unittest.mock import Mock, patch

from harness import check  # noqa: F401 -- isolate storage in TEMP before main
from fastapi.testclient import TestClient
import main
from services import agent_router, agent_tools_v2 as tools, auth, ha_api, model_pools, storage


class CheckTests(unittest.TestCase):
    def setUp(self):
        for table in (storage.members_table, storage.member_tokens_table,
                      storage.chat_channels_table, storage.chat_messages_table,
                      storage.agent_action_proposals_table, storage.argyle_memories_table,
                      storage.argyle_gaps_table, storage.app_state_table, storage.shopping_lists_table,
                      storage.daily_schedules_table, storage.geocode_cache_table,
                      storage.distance_cache_table, storage.live_traffic_table,
                      storage.route_geometry_cache_table):
            table.truncate()
        storage._distance_mem_cache = None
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

    def ask(self, rounds, ask='What is happening?', voice=None, **kwargs):
        with patch.object(agent_router, 'call_model', side_effect=rounds) as model:
            response = self.client.post('/api/argyle/check', json={'ask': ask, **({'voice': voice} if voice is not None else {})},
                                        headers={'x-member-token': self.token}, **kwargs)
        self.assertGreater(model.call_count, 0)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def snapshot(self):
        return {name: getattr(storage, name).all() for name in (
            'chat_messages_table', 'chat_channels_table', 'agent_action_proposals_table',
            'argyle_memories_table', 'argyle_gaps_table', 'shopping_lists_table', 'app_state_table',
            'geocode_cache_table', 'distance_cache_table', 'live_traffic_table', 'route_geometry_cache_table')}

    def test_voice_shared_read_and_card_audio_without_posts(self):
        from services import app_voice, app_voice_audio
        before = self.snapshot()
        with patch.object(tools, 'get_weather', return_value={'status': 'success', 'message': 'Sunny'}), \
                patch.object(app_voice_audio, 'speak', return_value=(b'real-audio', 'audio/wav')) as synth:
            out = self.ask([{'tool_calls': [{'name': 'get_weather', 'arguments': {}}]},
                            {'message': 'Sunny.'}], voice=True)
        self.assertEqual(out['voice'], {'speech': 'Sunny.', 'eligible': True,
                                       'audio_type': 'audio/wav', 'audio_bytes': 10})
        synth.assert_called_once_with('Sunny.')
        self.assertEqual(self.snapshot(), before)
        self.assertIsNone(app_voice.current.get())
        with patch.object(app_voice_audio, 'speak', return_value=(b'card-audio', 'audio/mpeg')) as synth:
            out = self.ask([{'tool_calls': [{'name': 'show_card', 'arguments': {
                'card': 'day', 'params': {'date': 'today'}, 'line': 'Your day.'}}]}], voice=True)
        self.assertEqual(out['voice']['speech'], 'Your day.')
        self.assertTrue(out['voice']['eligible'])
        self.assertIsNotNone(out['reply']['card'])
        self.assertEqual(self.snapshot(), before)

    def test_voice_private_route_failure_and_context_reset(self):
        from services import app_voice, app_voice_audio, argyle_check
        cases = [('private', app_voice.PRIVATE_LINE, False),
                 ('route', 'Directions are ready on your phone.', True)]
        for kind, line, eligible in cases:
            def process(*args, **kwargs):
                turn = app_voice.current.get()
                self.assertIsNotNone(turn)
                turn.check()
                self.assertGreater(turn.remaining(), 0)
                if kind == 'private':
                    turn.before_tool('read_mail', {})
                    turn.tool_result({'status': 'success', 'message': 'Private details'})
                else:
                    turn.before_tool('open_on_phone', {})
                    turn.tool_result({'status': 'success', 'device_action': {'kind': 'route'}})
                return {'status': 'success', 'message': 'Details stay on screen.'}
            before = self.snapshot()
            with patch.object(agent_router, 'process_agent_request', side_effect=process), \
                    patch.object(app_voice_audio, 'speak', return_value=(b'audio', 'audio/mpeg')) as synth:
                out = argyle_check.run_check('Test voice', self.actor, voice=True)
            self.assertEqual(out['voice']['speech'], line)
            self.assertEqual(out['voice']['eligible'], eligible)
            synth.assert_called_once_with(line)
            self.assertEqual(self.snapshot(), before)
            self.assertIsNone(app_voice.current.get())
        storage.chat_channels_table.truncate()
        for failure in (ValueError('sensitive details'), RuntimeError('sensitive details')):
            with patch.object(agent_router, 'process_agent_request', return_value={'status': 'success', 'message': 'Hi'}), \
                    patch.object(app_voice_audio, 'speak', side_effect=failure):
                out = argyle_check.run_check('Test voice', self.actor, voice=True)
            self.assertEqual(out['voice']['speech'], app_voice.PRIVATE_LINE)
            self.assertIsInstance(out['voice']['audio_error'], str)
            self.assertNotIn('sensitive', str(out))
            self.assertNotIn('audio_bytes', out['voice'])
            self.assertIsNone(app_voice.current.get())
            self.assertEqual(len(storage.chat_channels_table), 0)

    def test_voice_private_rows_and_directions_through_router(self):
        from services import app_voice, app_voice_audio
        with patch.object(agent_router, 'get_calendar_events', return_value={
                'status': 'success', 'events': [{'id': 'test-private', 'private': True}]}), \
                patch.object(app_voice_audio, 'speak', return_value=(b'audio', 'audio/wav')) as synth:
            out = self.ask([{'tool_calls': [{'name': 'get_calendar_events', 'arguments': {}}]},
                            {'message': 'Private event details.'}], voice=True)
        self.assertEqual(out['voice']['speech'], app_voice.PRIVATE_LINE)
        synth.assert_called_once_with(app_voice.PRIVATE_LINE)
        storage.set_cached_schedule({'events': [{'id': 'test-place', 'title': 'Test destination',
            'location': '123 Example Street', 'start': '2026-12-10T15:00:00-05:00',
            'end': '2026-12-10T16:00:00-05:00'}]})
        before = self.snapshot()
        with patch.object(app_voice_audio, 'speak', return_value=(b'audio', 'audio/wav')) as synth:
            out = self.ask([{'tool_calls': [{'name': 'open_on_phone', 'arguments': {
                'kind': 'route', 'target': 'Test destination'}}]}], voice=True)
        self.assertEqual(out['voice']['speech'], 'Directions are ready on your phone.')
        synth.assert_called_once_with('Directions are ready on your phone.')
        self.assertEqual(self.snapshot(), before)

    def test_voice_flag_validation(self):
        for value in ('true', 1, [], None):
            response = self.client.post('/api/argyle/check', json={'ask': 'Hi', 'voice': value},
                                        headers={'x-member-token': self.token})
            self.assertEqual(response.status_code, 400)

    def test_voice_empty_reply_and_deadline_match_phone(self):
        from services import app_voice, app_voice_audio, argyle_check

        def process(*args, **kwargs):
            turn = app_voice.current.get()
            self.assertEqual(turn.deadline, 171)
            turn.had_safe_history = True
            return {'status': 'success', 'message': ''}

        with patch.object(agent_router, 'process_agent_request', side_effect=process), \
                patch.object(app_voice, 'RESPONSE_TIMEOUT', 71), \
                patch.object(argyle_check.time, 'monotonic', return_value=100), \
                patch.object(app_voice_audio, 'speak', return_value=(b'audio', 'audio/wav')) as synth:
            out = argyle_check.run_check('Test empty reply', self.actor, voice=True)
        expected = 'I could not finish that request. Try again or use text.'
        self.assertEqual(out['voice']['speech'], expected)
        synth.assert_called_once_with(expected)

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

    def test_adult_token_is_refused_even_in_audit_mode(self):
        storage.add_member({'id': 'check-adult', 'name': 'Test adult', 'role': 'adult'})
        token = storage.create_member_token('check-adult')
        for enforced in (True, False):
            with self.subTest(enforced=enforced), \
                    patch.object(auth, 'enforcing', return_value=enforced), \
                    patch('services.argyle_check.run_check') as run:
                response = self.client.post('/api/argyle/check', json={'ask': 'Hi'},
                                            headers={'x-member-token': token})
                self.assertEqual(response.status_code, 403, response.text)
                run.assert_not_called()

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

    def test_refused_phone_and_card_calls_did_not_run(self):
        for name, gate in (('open_on_phone', '_may_show_card'),
                           ('show_card', '_may_show_card'),
                           ('compose_card', '_is_admin_member')):
            with self.subTest(name=name), \
                    patch.object(agent_router, gate, return_value=False), \
                    patch.object(tools, 'handle_open_on_phone') as phone, \
                    patch.object(tools, 'handle_show_card') as show, \
                    patch.object(tools, 'handle_compose_card') as compose:
                out = self.ask([{'tool_calls': [{'name': name, 'arguments': {}}]},
                                {'message': 'Please use your phone.'}])
                self.assertEqual(out['tools'], [{'name': name, 'args': {},
                                                'ran': False, 'status': 'error'}])
                self.assertEqual(out['skipped'], [])
                phone.assert_not_called()
                show.assert_not_called()
                compose.assert_not_called()

    def test_current_state_uses_covered_dates_and_reports_missing_solve(self):
        date = '2026-12-10'
        event = {'id': 'check-event', 'start_date': date, 'title': 'Test event',
                 'geometry': {'coordinates': []}}
        cases = (
            ({'events': [event]}, None, [{k: v for k, v in event.items() if k != 'geometry'}]),
            ({'events': []}, {'events': []}, []),
            ({'events': []}, {'events': [event]},
             [{k: v for k, v in event.items() if k != 'geometry'}]),
            ({'events': [{'start_date': '2026-12-09'}, {'start_date': '2026-12-11'}]}, None, None),
            ({}, None, None),
        )
        from services import argyle_check
        for snapshot, daily, expected in cases:
            with self.subTest(snapshot=snapshot, daily=daily):
                storage.set_cached_schedule(snapshot)
                storage.daily_schedules_table.truncate()
                if daily is not None:
                    storage.save_cached_daily_schedule(date, daily, 'test')
                recorder = argyle_check.Recorder()
                token = argyle_check.active.set(recorder)
                try:
                    with patch.object(main, 'refresh_schedule_logic',
                                      side_effect=AssertionError('schedule refresh')) as refresh:
                        result = tools.execute_tool('get_current_state', {'date': date}, actor=self.actor)
                        refresh.assert_not_called()
                finally:
                    argyle_check.active.reset(token)
                if expected is None:
                    self.assertEqual(result, {'status': 'error', 'message':
                        f'Not run in check mode: get_current_state for {date} needs a solve.'})
                    self.assertEqual(recorder.tools[0]['status'], 'error')
                else:
                    self.assertEqual(result['schedule'], expected)

        with patch.object(main, 'refresh_schedule_logic', return_value={'events': [event]}) as refresh:
            self.assertEqual(tools.handle_get_current_state({'date': date})['schedule'][0]['id'], 'check-event')
            refresh.assert_called_once_with(date, date, force_refresh=False)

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

    def test_free_place_survives_check_for_later_map_get(self):
        from services import argyle_check, argyle_places, maps, route_maps
        before = self.snapshot()
        with patch.object(tools, 'get_travel_time', return_value={'status': 'success', 'travel_mins': 12}):
            out = self.ask([{'tool_calls': [{'name': 'open_on_phone', 'arguments': {
                'kind': 'route', 'target': '42 Example Road'}}]}])
        part = out['reply']['card']['parts'][0]
        self.assertIn('place_id', part)
        self.assertEqual(part['data']['directions'], out['reply']['device_action'])
        self.assertIsNone(argyle_check.active.get())
        self.assertEqual(argyle_places.lookup(part['place_id'], self.actor), '42 Example Road')
        self.assertEqual(self.snapshot(), before)
        with patch.object(maps, 'get_home_location', return_value='Test home'), \
                patch.object(route_maps, 'image', return_value=b'png') as image:
            response = self.client.get('/' + part['data']['map_url'], headers={'x-member-token': self.token})
        self.assertEqual(response.status_code, 200, response.text)
        image.assert_called_once_with('place:' + part['place_id'], None, 'Test home', '42 Example Road')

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
                    'research_question': lambda args: self.fail('lookup'),
                    'get_weather': lambda args: {'status': 'success'}}):
                for name, args in (('claim_chore', {'title': 'Test'}),
                                   ('research_question', {'question': 'When do swallows migrate?'})):
                    with self.subTest(tool=name):
                        result = tools.execute_tool(name, args)
                        self.assertEqual(result['status'], 'error')
                        self.assertIn('skipped', result['message'])
                        self.assertIn('not tried', result['message'])
                        self.assertIn('did not fail', result['message'])
                tools.execute_tool('get_weather', {})
            with patch.dict(tools.TOOL_HANDLERS, {'get_weather': lambda args: 1 / 0}):
                tools.execute_tool('get_weather', {})
        finally:
            argyle_check.active.reset(token)
        self.assertEqual([r['ran'] for r in recorder.tools], [False, False, True, True])
        self.assertEqual([r['status'] for r in recorder.tools], ['error', 'error', 'success', 'error'])

    def test_read_side_effects_stay_in_the_check(self):
        from services import argyle_check, argyle_memory, meals, triage
        storage.set_app_state('check-marker', {'value': 'original'})
        today = datetime.now().strftime('%Y-%m-%d')
        storage.save_cached_daily_schedule(today, {'events': []}, 'test')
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
        finally:
            argyle_check.active.reset(token)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(storage.get_app_state('check-marker'), {'value': 'original'})

    def test_public_map_caches_are_written_in_check_mode(self):
        from services import argyle_check
        token = argyle_check.active.set(argyle_check.Recorder())
        try:
            storage.set_cached_geocode('Test address', 1, 2)
            storage.set_cached_travel_time('Test origin', 'Test destination', 10)
            storage.set_cached_travel_times_bulk([{'origin': 'Test destination', 'destination': 'Test origin',
                                                   'duration_mins': 12}])
            storage.set_cached_day_of_traffic('Test origin', 'Test destination', 14, 'early')
            storage.set_cached_route_geometry('Test origin', 'Test destination', 'driving', {'route': 'test'})
        finally:
            argyle_check.active.reset(token)
        self.assertEqual(storage.get_cached_geocode('Test address')['lat'], 1)
        self.assertEqual(storage.get_cached_travel_time('Test origin', 'Test destination'), 10)
        self.assertEqual(storage.get_cached_travel_time('Test destination', 'Test origin'), 12)
        self.assertEqual(storage.get_cached_day_of_traffic('Test origin', 'Test destination')['duration_mins'], 14)
        self.assertEqual(storage.get_cached_route_geometry('Test origin', 'Test destination', 'driving'),
                         {'route': 'test'})

    def test_uncached_map_travel_matches_dm_without_fallback(self):
        import importlib.util
        from services import argyle_check, maps as harness_maps
        # The shared harness replaces travel with a constant. Load the real
        # module separately so this test exercises geocoding and matrix caches.
        spec = importlib.util.spec_from_file_location('check_maps', harness_maps.__file__)
        maps = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(maps)
        origin, destination = '100 Example Street', '200 Sample Avenue'
        locations = {origin: (35.9, -79.0, origin), destination: (36.0, -79.1, destination)}
        response = Mock(status_code=200)
        response.json.return_value = {'durations': [[0, 32 * 60], [32 * 60, 0]]}
        snapshots = []
        minutes = []
        for checking in (False, True):
            storage.geocode_cache_table.truncate()
            storage.distance_cache_table.truncate()
            storage._distance_mem_cache = None
            recorder = argyle_check.Recorder()
            token = argyle_check.active.set(recorder if checking else None)
            try:
                with patch.object(maps, '_geocode_address_api_lookup', side_effect=locations.get) as geocode, \
                        patch.object(maps, 'get_mapbox_api_key', return_value='fake'), \
                        patch.object(maps, 'get_map_option', side_effect=lambda key, default: default), \
                        patch.object(maps, 'avoid_tolls_enabled', return_value=False), \
                        patch.object(maps, 'check_usage_limits_and_spikes', return_value=True), \
                        patch.object(maps.requests, 'get', return_value=response) as matrix:
                    self.assertIsNone(storage.get_cached_travel_time(origin, destination))
                    minutes.append(maps.get_travel_time_minutes(origin, destination))
                    self.assertEqual(geocode.call_count, 2)
                    matrix.assert_called_once()
                    self.assertIn('/directions-matrix/', matrix.call_args.args[0])
            finally:
                argyle_check.active.reset(token)
            snapshots.append({name: sorted(
                [{k: v for k, v in row.items() if k not in ('timestamp', 'ts')}
                 for row in getattr(storage, name).all()], key=str)
                for name in ('geocode_cache_table', 'distance_cache_table')})
        self.assertEqual(minutes, [32, 32])
        self.assertEqual(snapshots[0], snapshots[1])
        self.assertEqual(len(snapshots[1]['distance_cache_table']), 2)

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
