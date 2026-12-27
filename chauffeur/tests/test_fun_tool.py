"""Exercise the fun tool through the registry, chat, voice and check mode."""
import unittest
from unittest.mock import patch

from test_fun_contract import Base, candidate
from services import agent_router, agent_tools_v2 as tools, argyle_check, storage
from services.voice_identity import VoiceContext

FUN_CALL = {'name': 'fun', 'arguments': {'when': 'today', 'who': 'me'}}
WEATHER_CALL = {'name': 'get_weather', 'arguments': {}}
CONCLUSION_HINT = 'The ideas and any confirmations are already in the reply. Answer only what is left and do not mention them again.'


class FunToolTests(Base):
    def tool(self, action='ideas', actor=None, **args):
        return tools.execute_tool('fun', {'action': action, **args}, actor=actor or self.adult)

    def test_position_and_title_resolution_after_replacement(self):
        result = self.suggest(candidate('Paint rocks'), candidate('Paint mugs'),
                              candidate('Build a fort'), candidate('Stack cards'))
        second = result['ideas'][1]['id']
        replacement = self.fun.another(second, self.adult)['idea']
        planned = self.tool('plan', idea='second')
        self.assertEqual(planned['card']['params'], {'batch': result['batch'], 'idea': replacement['id']})
        self.assertEqual(self.tool('save', idea='PAINT ROCKS')['idea']['title'], 'Paint rocks')
        self.assertEqual(self.tool('done', idea=replacement['id'])['idea']['id'], replacement['id'])
        self.assertEqual(self.tool('plan', idea='stack')['card']['params']['idea'], replacement['id'])
        self.assertEqual(self.tool('save', idea='first')['idea']['title'], 'Paint rocks')
        self.insert.assert_not_called()

    def test_ambiguous_title_lists_choices(self):
        self.suggest(candidate('Paint rocks'), candidate('Paint mugs'))
        result = self.tool('save', idea='paint')
        self.assertEqual(result['status'], 'error')
        self.assertIn('Paint rocks', result['message'])
        self.assertIn('Paint mugs', result['message'])
        self.assertEqual(self.fun.listing(self.adult)['saved'], [])

    def test_same_title_chooses_newest_active_idea(self):
        ideas = [self.suggest(candidate('Movie night'))['ideas'][0] for _ in range(4)]
        storage.update_fun_idea(ideas[-1]['id'], {'state': 'passed'})
        storage.update_fun_idea(ideas[-2]['id'], {'state': 'declined'})
        self.assertEqual(self.tool('save', idea='Movie night')['idea']['id'], ideas[1]['id'])

    def test_plan_draft_is_private_and_explicit_values_win(self):
        idea = self.fun.add_own(self.adult, title='Paint rocks')['idea']
        first = self.tool('plan', idea=idea['id'], start='2026-12-19T15:00', minutes=45, who='me')
        self.assertIn('Saturday, December 19 at 3:00 PM', first['summary'])
        self.assertIn('More, then Something fun', first['message'])
        self.tool('plan', idea=idea['id'], minutes=30)
        self.assertEqual(storage.get_fun_idea(idea['id'])['state'], 'saved')
        self.assertEqual(self.fun.listing(self.adult)['saved'][0]['window']['start'], '15:00')
        self.assertIsNone(self.fun.listing(self.child)['saved'][0]['window'])
        event = self.fun.plan(idea['id'], self.adult)['event']
        self.assertEqual((event['start'], event['end']), ('15:00', '15:30'))
        self.assertEqual([m['id'] for m in event['people']], ['adult'])
        explicit = self.fun.plan(idea['id'], self.adult, start='2026-12-19T16:00', minutes=60, people=['child'])
        self.assertEqual(explicit['event']['end'], '17:00')
        self.assertEqual([m['id'] for m in explicit['event']['people']], ['child'])
        recorder = argyle_check.Recorder()
        token = argyle_check.active.set(recorder)
        try:
            self.fun.plan(idea['id'], self.adult, start='2026-12-19T19:00', store_draft=True)
            self.model.return_value = None
            fallback = self.fun.suggest(self.adult, when='tonight', who='me')
            self.assertIsNone(fallback['batch'])
        finally:
            argyle_check.active.reset(token)
        self.assertEqual(self.fun.plan(idea['id'], self.adult)['event']['start'], '15:00')

    def test_list_summary_and_reserved_request_kind(self):
        self.tool('add', title='Paint rocks')
        self.assertEqual(self.tool('list')['summary'], 'You have 1 saved idea.')
        result = tools.execute_tool('make_request', {'body': 'Paint rocks?', 'kind': 'fun_plan'}, actor=self.child)
        self.assertEqual(result['status'], 'error')
        self.assertEqual(storage.requests_table.all(), [])

    def test_fun_and_other_calls_run_in_both_orders_and_keep_confirmations(self):
        fun_call = {'name': 'fun', 'arguments': {'when': 'today', 'who': 'me'}}
        shop_call = {'name': 'add_shopping_items', 'arguments': {'items': 'milk'}}
        self.model.return_value = {'ideas': [candidate('Build a fort')]}
        for calls, status, line in (
            ([fun_call, shop_call], 'success', 'Added milk.'),
            ([shop_call, fun_call], 'success', 'Added milk.'),
            ([fun_call, shop_call], 'error', 'Could not add milk.'),
        ):
            with self.subTest(calls=calls, status=status), patch.object(
                tools, 'add_shopping_items', return_value={'status': status, 'message': line}
            ) as shop:
                result = self.route(personal_dm=True, calls=calls)
                shop.assert_called_once()
                self.assertTrue(result['message'].startswith(line))
                self.assertIn('I found 1 idea', result['message'])
                self.assertEqual(result['card']['card'], 'fun')

    def test_two_fun_calls_both_run(self):
        self.model.return_value = {'ideas': [candidate('Build a fort')]}
        result = self.route(personal_dm=True, calls=[
            {'name': 'fun', 'arguments': {'when': 'today', 'who': 'me'}},
            {'name': 'fun', 'arguments': {'action': 'list'}},
        ])
        self.assertIn('I found 1 idea', result['message'])
        self.assertIn('saved ideas', result['message'])
        self.assertEqual(result['card']['card'], 'fun')

    def test_fun_query_concludes_and_keeps_earlier_action_confirmation(self):
        self.model.return_value = {'ideas': [candidate('Build a fort')]}
        query = {'name': 'get_weather', 'arguments': {}}
        fun_call = {'name': 'fun', 'arguments': {'when': 'today', 'who': 'me'}}
        shop = {'name': 'add_shopping_items', 'arguments': {'items': 'milk'}}
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=[
            {'tool_calls': [shop, query]}, {'tool_calls': [fun_call, query]},
            {'message': 'It will be sunny.', 'tool_calls': []},
        ]) as model, patch.object(tools, 'get_weather', return_value={'status': 'success'}), patch.object(
            tools, 'add_shopping_items', return_value={'status': 'success', 'message': 'Added milk.'}
        ):
            result = agent_router.process_agent_request("We're bored", source='family', personal_dm=True,
                                                       acting_member=self.adult)
        self.assertEqual(model.call_count, 3)
        self.assertTrue(result['message'].startswith('Added milk.'))
        self.assertIn('It will be sunny.', result['message'])
        self.assertEqual(result['card']['card'], 'fun')

    def test_earlier_query_gets_an_answer_when_fun_runs_alone_or_is_repeated(self):
        self.model.return_value = {'ideas': [candidate('Build a fort')]}
        for first_round in ([WEATHER_CALL], [FUN_CALL, WEATHER_CALL]):
            with self.subTest(first_round=first_round), patch.object(
                agent_router, 'call_gemma_with_fallback', side_effect=[
                    {'tool_calls': first_round}, {'tool_calls': [FUN_CALL]},
                    {'message': 'It will be sunny.'},
                ],
            ) as model, patch.object(tools, 'get_weather', return_value={'status': 'success'}):
                result = self.mixed_request()
                self.assertEqual(model.call_count, 3)
                self.assertIn('It will be sunny.', result['message'])
                self.assertEqual(result['card']['card'], 'fun')

    def test_fun_at_the_round_limit_gets_one_conclusion_even_if_calls_repeat(self):
        self.model.return_value = {'ideas': [candidate('Build a fort')]}
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=[
            {'tool_calls': [WEATHER_CALL]}, {'tool_calls': [WEATHER_CALL]},
            {'tool_calls': [FUN_CALL]}, {'tool_calls': [WEATHER_CALL, FUN_CALL]},
        ]) as model, patch.object(tools, 'get_weather', return_value={'status': 'success'}) as weather:
            result = self.mixed_request()
        self.assertEqual(model.call_count, 4)
        weather.assert_called_once()
        self.model.assert_called_once()
        self.assertIn('I found 1 idea', result['message'])

    def test_only_the_conclusion_after_fun_has_the_hint_once(self):
        self.model.return_value = {'ideas': [candidate('Build a fort')]}
        for first_round in ([FUN_CALL, WEATHER_CALL], [WEATHER_CALL]):
            with self.subTest(first_round=first_round), patch.object(
                agent_router, 'call_gemma_with_fallback', side_effect=[
                    {'tool_calls': first_round}, {'message': 'It will be sunny.'},
                ],
            ) as model, patch.object(tools, 'get_weather', return_value={'status': 'success'}):
                self.mixed_request()
                first, conclusion = (call.args[0] for call in model.call_args_list)
                self.assertNotIn(CONCLUSION_HINT, first)
                self.assertEqual(conclusion.count(CONCLUSION_HINT), int(FUN_CALL in first_round))

    def test_failed_conclusion_keeps_fun_and_confirmations(self):
        self.model.return_value = {'ideas': [candidate('Build a fort')]}
        shop = {'name': 'add_shopping_items', 'arguments': {'items': 'milk'}}
        for failure in ({'error': '503', 'message': 'Half an answer.'}, RuntimeError('503')):
            with self.subTest(failure=failure), patch.object(
                agent_router, 'call_gemma_with_fallback', side_effect=[
                    {'tool_calls': [shop, WEATHER_CALL]}, {'tool_calls': [FUN_CALL, WEATHER_CALL]}, failure,
                ],
            ), patch.object(tools, 'get_weather', return_value={'status': 'success'}), patch.object(
                tools, 'add_shopping_items', return_value={'status': 'success', 'message': 'Added milk.'},
            ):
                result = self.mixed_request()
                self.assertEqual(result['status'], 'success')
                self.assertEqual(result['card']['card'], 'fun')
                self.assertEqual(result['message'], 'Added milk. I found 1 idea for Saturday, December 19. '
                                 "I couldn't answer the rest. Please ask me that part again.")

    def test_checkpoint_after_fun_propagates(self):
        self.model.return_value = {'ideas': [candidate('Build a fort')]}
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=[
            {'tool_calls': [FUN_CALL, WEATHER_CALL]}, agent_router.CheckpointReached(1, 1),
        ]), patch.object(tools, 'get_weather', return_value={'status': 'success'}):
            with self.assertRaises(agent_router.CheckpointReached):
                self.mixed_request()

    def test_tool_success_drops_the_earlier_failure_but_keeps_same_round_failures(self):
        self.model.return_value = {'ideas': [candidate('Build a fort')]}
        shop = {'name': 'add_shopping_items'}
        first = {**shop, 'arguments': {'items': 'mil'}}
        corrected = {**shop, 'arguments': {'items': 'milk'}}
        other = {**shop, 'arguments': {'items': 'bread'}}
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=[
            {'tool_calls': [first]}, {'tool_calls': [other, corrected, FUN_CALL]},
        ]), patch.object(tools, 'add_shopping_items', side_effect=[
            {'status': 'error', 'message': 'Could not add milk.'},
            {'status': 'error', 'message': 'Could not add bread.'},
            {'status': 'success', 'message': 'Added milk.'},
        ]):
            result = self.mixed_request()
        self.assertTrue(result['message'].startswith('Could not add bread. Added milk.'))
        self.assertNotIn('Could not add milk.', result['message'])

    def test_successful_fun_retry_drops_the_earlier_fun_failure(self):
        self.model.return_value = {'ideas': [candidate('Build a fort')]}
        unknown = {'name': 'fun', 'arguments': {'when': 'today', 'who': ['Exampleton']}}
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=[
            {'tool_calls': [unknown, WEATHER_CALL]}, {'tool_calls': [FUN_CALL]},
            {'message': 'It will be sunny.'},
        ]), patch.object(tools, 'get_weather', return_value={'status': 'success'}):
            result = self.mixed_request()
        self.assertEqual(result['message'], 'I found 1 idea for Saturday, December 19. It will be sunny.')

    def mixed_request(self):
        return agent_router.process_agent_request("What's the weather and what should we do?",
                                                  source='family', personal_dm=True, acting_member=self.adult)

    def test_different_item_success_keeps_earlier_failure(self):
        self.model.return_value = {'ideas': [candidate('Build a fort')]}
        milk = {'name': 'add_shopping_items', 'arguments': {'items': 'milk'}}
        bread = {'name': 'add_shopping_items', 'arguments': {'items': 'bread'}}
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=[
            {'tool_calls': [milk]}, {'tool_calls': [bread, FUN_CALL]},
        ]), patch.object(tools, 'add_shopping_items', side_effect=[
            {'status': 'error', 'message': 'Could not add milk.'},
            {'status': 'success', 'message': 'Added bread.'},
        ]):
            result = self.mixed_request()
        self.assertTrue(result['message'].startswith('Could not add milk. Added bread.'))

    def test_board_lookup_still_gets_an_answer_when_fun_runs_alone(self):
        self.model.return_value = {'ideas': [candidate('Build a fort')]}
        board = {'name': 'board_view', 'arguments': {}}
        execute = agent_router.execute_tool
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=[
            {'tool_calls': [board]}, {'tool_calls': [FUN_CALL]}, {'message': 'The blue one is ready.'},
        ]) as model, patch.object(agent_router, 'execute_tool', side_effect=lambda name, args, **kwargs: (
            {'status': 'success', 'message': 'Board options'} if name == 'board_view'
            else execute(name, args, **kwargs))):
            result = self.mixed_request()
        self.assertEqual(model.call_count, 3)
        self.assertIn('The blue one is ready.', result['message'])
        self.assertNotIn('Board options', result['message'])

    def test_third_round_fun_and_new_lookup_get_a_conclusion(self):
        self.model.return_value = {'ideas': [candidate('Build a fort')]}
        lookup = {**WEATHER_CALL, 'arguments': {'days': 2}}
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=[
            {'tool_calls': [WEATHER_CALL]}, {'tool_calls': [WEATHER_CALL]},
            {'tool_calls': [FUN_CALL, lookup]}, {'message': 'It will be sunny.'},
        ]) as model, patch.object(tools, 'get_weather', return_value={'status': 'success'}):
            result = self.mixed_request()
        self.assertEqual(model.call_count, 4)
        self.assertIn('It will be sunny.', result['message'])

    def test_mail_heading_does_not_become_a_confirmation(self):
        self.model.return_value = {'ideas': [candidate('Build a fort')]}
        mail = {'name': 'search_mail', 'arguments': {'query': 'Exampleton'}}
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=[
            {'tool_calls': [mail]}, {'tool_calls': [FUN_CALL]}, {'tool_calls': []},
        ]) as model, patch.object(tools, 'search_mail', return_value={
            'status': 'success', 'message': 'Search results for Exampleton',
        }) as search:
            result = self.mixed_request()
        search.assert_called_once()
        self.assertEqual(model.call_count, 3)
        self.assertIn('I found 1 idea', result['message'])
        self.assertNotIn('Search results', result['message'])

    def test_failed_fun_leaves_out_success_hint_and_keeps_final_message(self):
        unknown = {'name': 'fun', 'arguments': {'when': 'today', 'who': ['Exampleton']}}
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=[
            {'tool_calls': [unknown, WEATHER_CALL]},
            {'message': 'It will be sunny.', 'tool_calls': [unknown]},
        ]) as model, patch.object(tools, 'get_weather', return_value={'status': 'success'}):
            result = self.mixed_request()
        self.assertNotIn(CONCLUSION_HINT, model.call_args.args[0])
        self.assertIn('It will be sunny.', result['message'])

    def test_child_can_ask_and_plan_without_a_calendar_write(self):
        self.model.return_value = {'ideas': [candidate('Build a fort')]}
        result = self.tool(actor=self.child, who='me')
        self.assertEqual(result['ideas'][0]['title'], 'Build a fort')
        plan = self.tool('plan', actor=self.child, idea='first', confirm=True)
        self.assertIn('ask a parent', plan['message'].lower())
        self.assertEqual(plan['card']['params']['idea'], result['ideas'][0]['id'])
        self.assertEqual(storage.requests_table.all(), [])
        self.insert.assert_not_called()

    def test_names_use_the_visible_roster(self):
        self.model.return_value = {'ideas': [candidate('Build a fort')]}
        result = self.tool(who=['Casey'])
        self.assertEqual(result['ideas'][0]['people'], [{'id': 'child', 'name': 'Casey Test'}])
        with patch.object(self.fun, 'plan', wraps=self.fun.plan) as plan:
            self.assertEqual(self.tool('plan', idea='first', who='kids')['status'], 'success')
        self.assertEqual(plan.call_args.kwargs['people'], ['child'])
        self.assertEqual(self.tool(who='Unknown')['status'], 'error')
        self.assertEqual(self.tool(who='Robin')['status'], 'error')

    def test_unrecognised_voice_needs_a_person(self):
        context = VoiceContext('', 'assist_satellite.test', '', '')
        for opts in ({'source': 'voice', 'voice_context': context}, {'at_panel': True, 'acting_member': None}):
            with self.subTest(opts=opts):
                result = self.route(**opts)
                self.assertEqual(result['message'], 'I need to know who is asking. Ask me from your phone.')
                self.assertIsNone(result['card'])
        self.model.assert_not_called()

    def route(self, *, calls=None, ask="We're bored", **options):
        if calls is None:
            calls = [{'name': 'fun', 'arguments': {'when': 'today'}}]
        with patch.object(agent_router, 'call_gemma_with_fallback', return_value={'tool_calls': calls}) as model:
            result = agent_router.process_agent_request(ask, **{
                'source': 'family', 'acting_member': self.adult, **options})
        model.assert_called_once()
        self.assertIn('fun', {tool['name'] for tool in model.call_args.args[1]})
        return result

    def test_open_ended_nearby_and_kids_asks_still_use_fun(self):
        self.model.return_value = {'ideas': [candidate('Build a demo fort')]}
        calls = [{'name': 'fun', 'arguments': {'when': 'today', 'who': 'me'}}]
        cases = {
            'Find something fun to do nearby': True,
            'Where can we take the kids Saturday?': True,
            'Find something nearby for the kids': True,
            'Find something for the kids at the park': True,
            'Find an adventure at the park Saturday': True,
            'Find something for us at the museum Saturday': True,
            'Find anything near the bakery': True,
            'Find an adventure near the bakery': True,
            'Find a fun place nearby': True,
            "Show me what's happening nearby": True,
            'Find us an adventure nearby': True,
            'Find events near me': True,
            'Find something nearby we can do Saturday': True,
            'Find something to do nearby': True,
            'Find a place for us to go nearby': True,
            'Show me activities near me': True,
            'Find a good place nearby': True,
            'Show me some place nearby': True,
            'Find a pizza place nearby and show the choices on a card': False,
            'Find sushi places nearby': False,
            'Find a taco place nearby': False,
            'Find a good ice cream place near me': False,
            'Find Vietnamese places nearby': False,
            'Where is the nearest pharmacy?': False,
            'Show me coffee shops near me': False,
            'Find a hardware store': False,
            'Find what we can do near the bakery': True,
        }
        for ask, uses_fun in cases.items():
            with self.subTest(ask=ask):
                before = self.model.call_count
                with patch.object(agent_router, 'call_gemma_with_fallback',
                                  side_effect=[{'tool_calls': calls}, {'message': 'Demo reply.'}]):
                    reply = agent_router.process_agent_request(
                        ask, source='family', acting_member=self.adult, personal_dm=True)
                self.assertEqual((reply.get('card') or {}).get('card') == 'fun', uses_fun)
                self.assertEqual(self.model.call_count - before, int(uses_fun))

    def test_router_uses_the_card_summary_only_for_a_phone_dm(self):
        self.model.return_value = {'ideas': [candidate('Build a fort')]}
        calls = [{'name': 'fun', 'arguments': {'when': 'today', 'who': 'me'}}]
        dm = self.route(personal_dm=True, calls=calls)
        self.assertEqual(dm['card']['card'], 'fun')
        self.assertIn('I found 1 idea', dm['message'])
        self.assertNotIn('Build a fort', dm['message'])
        for opts in ({}, {'acting_member': self.child, 'personal_dm': True}):
            with self.subTest(opts=opts):
                result = self.route(**opts)
                self.assertIsNone(result['card'])
                self.assertIn('Build a fort', result['message'])
                self.assertNotIn('Casey', result['message'])
                self.assertNotIn('like making things', result['message'])

    def test_recognised_voice_gets_the_spoken_message(self):
        self.model.return_value = {'ideas': [candidate('Build a fort')]}
        context = VoiceContext('', 'assist_satellite.test', '', '')
        calls = [{'name': 'fun', 'arguments': {'when': 'today'}},
                 {'name': 'add_shopping_items', 'arguments': {'items': 'milk'}}]
        with patch.object(VoiceContext, 'actor', return_value=self.adult), patch(
            'services.voice_tools.dispatch', return_value={'status': 'success', 'message': 'Added milk.'}
        ) as dispatch:
            result = self.route(source='voice', voice_context=context, calls=calls)
        dispatch.assert_called_once()
        self.assertIsNone(result['card'])
        self.assertTrue(result['message'].startswith('Added milk.'))
        self.assertIn('Build a fort', result['message'])

    def test_check_rows_are_isolated_and_cannot_take_over_positions(self):
        original = self.suggest(candidate('Build a fort'))
        self.model.return_value = {'ideas': [candidate('Fold paper boats')]}
        recorder = argyle_check.Recorder()
        token = argyle_check.active.set(recorder)
        try:
            checked = self.route(personal_dm=True)
            batch = checked['card']['params']['batch']
            self.assertEqual(self.route(personal_dm=True, calls=[
                {'name': 'fun', 'arguments': {'action': 'list'}}])['card']['params'], {})
            skipped = self.route(personal_dm=True, calls=[
                {'name': 'fun', 'arguments': {'action': 'plan', 'idea': 'first'}}])
            self.assertIn('The check skipped fun', skipped['message'])
            self.assertEqual([t['ran'] for t in recorder.tools], [True, True, False])
        finally:
            argyle_check.active.reset(token)
        rows = self.fun.listing(self.adult, batch)['ideas']
        self.assertEqual([r['title'] for r in rows], ['Fold paper boats'])
        row = storage.get_fun_idea(rows[0]['id'])
        self.assertEqual(row['origin'], 'check')
        self.assertEqual(self.fun.listing(self.child, batch)['ideas'], [])
        self.assertEqual(self.fun.listing(self.adult)['ideas'], original['ideas'])
        storage.update_fun_idea(row['id'], {'state': 'declined', 'reactions': {'adult': 'declined'}})
        self.assertEqual(self.fun._history(storage.get_fun_ideas(), self.adult, self.fun._now())['declined'], [])
        self.assertEqual(self.tool('plan', idea='first')['card']['params']['batch'], original['batch'])
        self.insert.assert_not_called()

    def test_live_voice_check_shows_the_card_and_speaks_its_summary(self):
        self.model.return_value = {'ideas': [candidate('Build a fort')]}
        call = {'name': 'fun', 'arguments': {'when': 'today'}}
        with patch.object(agent_router, 'call_gemma_with_fallback', return_value={'tool_calls': [call]}) as model, \
                patch('services.app_voice_audio.speak', return_value=(b'wav', 'audio/wav')):
            result = argyle_check.run_check("We're bored", self.adult, voice=True)
        model.assert_called_once()
        self.assertEqual(result['reply']['card']['card'], 'fun')
        self.assertTrue(result['voice']['eligible'])
        self.assertEqual(result['voice']['speech'], result['reply']['body'])
        self.assertEqual(storage.get_fun_ideas()[0]['origin'], 'check')
        self.insert.assert_not_called()

    def test_unavailable_note_is_in_both_replies_and_the_card_opens_saved_ideas(self):
        self.tool('add', title='Paint rocks')
        self.model.return_value = None
        result = self.tool()
        self.assertTrue(result['batch'])
        self.assertEqual(result['card']['params'], {'batch': result['batch']})
        self.assertIn(result['note'], result['message'])
        self.assertIn(result['note'], result['summary'])


if __name__ == '__main__':
    unittest.main()
