"""Phone speech policy and short answers through the actual DM entry point."""
import json
import unittest
import uuid
from unittest.mock import patch

from harness import check  # noqa: F401 -- TEMP storage, before importing main
import main
from services import app_voice as voice, agent_router, storage
from services import model_pools, agent_tools_v2, voice_private
from services.agent_tools_v2 import _post_chat_message


class SpokenLineTests(unittest.TestCase):
    def test_card_line_and_short_reply(self):
        self.assertEqual(voice.spoken_line('Here is your week.', card=True), 'Here is your week.')
        self.assertEqual(voice.spoken_line('Tuesday is busy. Friday is quiet.'),
                         'Tuesday is busy. Friday is quiet.')

    def test_long_reply_and_model_version(self):
        reply = 'Tuesday is busy. Friday is quiet. Here are all the details.'
        self.assertEqual(voice.spoken_line(reply), 'Tuesday is busy. Friday is quiet.')
        self.assertEqual(voice.spoken_line(reply, spoken='Your week looks manageable.'),
                         'Your week looks manageable.')
        self.assertEqual(voice.spoken_line(reply, card=True), 'Tuesday is busy. Friday is quiet.')

    def test_markdown_lists_links_and_urls(self):
        reply = '# **Your _week_**\n- `Tuesday` is busy\n2. [Friday](https://example.test/a) is quiet https://example.test/b'
        self.assertEqual(voice.spoken_line(reply), 'Your week Tuesday is busy. Friday is quiet.')
        self.assertEqual(voice.spoken_line('+ A quiet day.'), 'A quiet day.')
        self.assertEqual(voice.spoken_line('- First\n- Second\n- Third'), 'First. Second.')
        self.assertEqual(voice.spoken_line('*   **Tuesday:** soccer at 4\n*   **Thursday:** piano at 5'),
                         'Tuesday: soccer at 4. Thursday: piano at 5.')
        self.assertEqual(voice.spoken_line('A stray **star and * mark.'), 'A stray star and mark.')

    def test_emphasis_preserves_identifiers_and_empty_spoken_falls_back(self):
        self.assertEqual(voice.spoken_line('Use code ABC_123 for #2.'), 'Use code ABC_123 for #2.')
        self.assertEqual(voice.spoken_line('**Bold** __bold__ *italic* _italic_.'),
                         'Bold bold italic italic.')
        for spoken in ('**', '__', '`https://example.test`', '  '):
            self.assertEqual(voice.spoken_line('The reply.', spoken=spoken), 'The reply.')

    def test_cap_at_word_or_sentence_and_never_empty(self):
        self.assertEqual(voice.spoken_line('A short sentence. ' + 'word ' * 100), 'A short sentence.')
        text = voice.spoken_line('word ' * 100)
        self.assertLessEqual(len(text), 300)
        self.assertTrue(text.endswith('word'))
        self.assertEqual(voice.spoken_line('x' * 400), "That's on your screen.")
        for text in ('', '***', 'https://example.test'):
            self.assertEqual(voice.spoken_line(text), "That's on your screen.")


class PhoneSpokenTests(unittest.TestCase):
    def setUp(self):
        for table in (storage.members_table, storage.member_tokens_table, storage.chat_channels_table,
                      storage.chat_messages_table, storage.app_state_table):
            table.truncate()
        voice._turns.clear()
        self.addCleanup(voice._turns.clear)
        settings = patch.object(storage, 'get_settings', return_value={
            'auth_enforce': False, 'calendar_ids': [], 'missions_enabled': False, 'ha_base_url': ''})
        settings.start(); self.addCleanup(settings.stop)
        notify = patch.object(main, '_fanout_message_notifications', return_value=None)
        notify.start(); self.addCleanup(notify.stop)
        storage.add_member({'id': 'adult', 'name': 'Test adult', 'role': 'parent'})
        self.member = storage.get_member('adult')
        self.token = storage.create_member_token('adult')
        storage.set_cached_schedule({'events': []})

    def turn(self, text='Tell me about the week'):
        turn = voice.begin(self.member, self.token, uuid.uuid4().hex)
        turn.text(text)
        return turn

    def ask(self, response, turn=None):
        turn = turn or self.turn()
        with patch.object(agent_router, 'call_gemma_with_fallback', return_value=response) as model:
            result = voice.run(turn, main._run_argyle_mention)
        self.assertTrue(model.called, 'the DM entry point must reach the model')
        return turn, result, model

    def tool(self, name, result, reply='The screen has detailed information.', spoken=None,
             final_status='success'):
        turn = self.turn()
        def worker(*args):
            turn.before_tool(name, {})
            turn.tool_result(result)
            return {'status': final_status, 'message': reply, 'spoken': spoken}
        return voice.run(turn, worker)

    def test_private_tool_and_unknown_tool(self):
        for name in ('read_mail', 'not_classified', 'prepare_voice_approval'):
            result = self.tool(name, {'status': 'success'}, reply='Confidential details.')
            self.assertEqual(result['speech'], voice.PRIVATE_LINE)
            self.assertFalse(result['speech_safe'])
            self.assertNotIn('Confidential', result['speech'])

    def test_shared_policy_beyond_old_satellite_tools(self):
        for name in ('get_days', 'get_week_dinners'):
            result = self.tool(name, {'status': 'success', 'days': []}, reply='Your week looks quiet.')
            self.assertTrue(result['speech_safe'])
            self.assertEqual(result['speech'], 'Your week looks quiet.')

    def test_private_day_row_and_before_check(self):
        storage.set_cached_schedule({'events': [{'id': 'hidden', 'private': True}]})
        result = self.tool('get_days', {'status': 'success', 'days': [
            {'rows': [{'event_id': 'hidden', 'leg_id': None}]}]})
        self.assertEqual(result['speech'], voice.PRIVATE_LINE)
        with patch('services.voice_tools.row_checks_before', return_value=False):
            self.assertEqual(self.tool('get_week_dinners', {'status': 'success'})['speech'], voice.PRIVATE_LINE)

    def test_drive_digest_source_rows(self):
        for private in (True, False):
            storage.set_cached_schedule({'events': [{'id': 'drive', 'private': private}]})
            result = self.tool('get_drive_digest', {'status': 'success', 'events': [{'id': 'drive'}]},
                               reply='One drive today.')
            self.assertEqual(result['speech'], voice.PRIVATE_LINE if private else 'One drive today.')
            self.assertEqual(result['speech_safe'], not private)

    def test_open_on_phone_card_line_and_prior_private_veto(self):
        result = self.tool('open_on_phone', {'status': 'success', 'device_action': {'kind': 'call'}},
                           reply='Call 5550100 is ready.')
        self.assertTrue(result['speech_safe'])
        self.assertEqual(result['speech'], 'Call 5550100 is ready.')
        turn = self.turn()
        def worker(*args):
            turn.before_tool('read_mail', {})
            turn.tool_result({'status': 'success'})
            turn.before_tool('open_on_phone', {'kind': 'route', 'target': '34 Test Street'})
            turn.tool_result({'status': 'success', 'device_action': {'kind': 'route'}})
            return {'status': 'success', 'message': 'Directions are ready.'}
        self.assertEqual(voice.run(turn, worker)['speech'], voice.PRIVATE_LINE)

    def test_open_on_phone_route_does_not_use_model_spoken_location(self):
        result = self.tool('open_on_phone', {'status': 'success', 'device_action': {'kind': 'route'}},
                           reply='Directions to 12 Clinic Road is ready.', spoken='Go to 12 Clinic Road.')
        self.assertTrue(result['speech_safe'])
        self.assertEqual(result['speech'], 'Directions are ready on your phone.')

    def private_event_route(self):
        storage.set_cached_schedule({'events': [{
            'id': 'therapy', 'title': 'Therapy session', 'private': True,
            'sensitivity': 'sensitive', 'location': '12 Clinic Road',
            'member_ids': ['adult']}]})
        turn = self.turn('Directions to my therapy session')
        _, result, _ = self.ask({'tool_calls': [{'name': 'open_on_phone', 'arguments': {
            'kind': 'route', 'target': 'Therapy session'}}]}, turn)
        return turn, result

    def test_open_on_phone_private_event_route_never_speaks_location(self):
        _, result = self.private_event_route()
        self.assertIn('12 Clinic Road', result['reply'])
        self.assertTrue(result['speech_safe'])
        self.assertEqual(result['speech'], 'Directions are ready on your phone.')
        self.assertNotIn('12 Clinic Road', result['speech'])

    def test_private_route_reply_vetoes_context_only_followup_speech(self):
        turn, _ = self.private_event_route()
        messages = storage.get_channel_messages(turn.channel['id'])
        _, result, model = self.ask({'message': 'It is at 12 Clinic Road.'},
                                    self.turn('What was that address?'))
        self.assertEqual(result['reply'], 'It is at 12 Clinic Road.')
        self.assertEqual(result['speech'], voice.PRIVATE_LINE)
        self.assertFalse(result['speech_safe'])
        self.assertNotIn('12 Clinic Road', result['speech'])
        self.assertNotIn('12 Clinic Road', model.call_args.args[0])
        self.assertTrue(messages[-2]['phone_speech_safe'])
        self.assertFalse(messages[-1]['phone_speech_safe'])

    def test_private_route_does_not_block_independent_shared_tool_speech(self):
        self.private_event_route()
        turn = self.turn('What is the weather?')
        replies = [{'tool_calls': [{'name': 'get_weather', 'arguments': {}}]},
                   {'message': 'It is sunny.'}]
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=replies) as model, \
                patch.object(agent_tools_v2, 'get_weather', return_value={
                    'status': 'success', 'message': 'It is sunny.'}) as weather:
            result = voice.run(turn, main._run_argyle_mention)
        weather.assert_called_once()
        self.assertTrue(result['speech_safe'])
        self.assertEqual(result['speech'], 'It is sunny.')
        self.assertNotIn('12 Clinic Road', model.call_args.args[0])

    def test_open_on_phone_plain_address_route_uses_fixed_line(self):
        _, result, _ = self.ask({'tool_calls': [{'name': 'open_on_phone', 'arguments': {
            'kind': 'route', 'target': '34 Test Street'}}]})
        self.assertEqual(result['reply'], 'Directions to 34 Test Street is ready.')
        self.assertTrue(result['speech_safe'])
        self.assertEqual(result['speech'], 'Directions are ready on your phone.')

    def test_open_on_phone_call_text_and_link_keep_their_lines(self):
        for kind, target, expected in (
                ('call', '5550100', 'Call 5550100 is ready.'),
                ('text', '5550100', 'Text 5550100 is ready.'),
                ('link', 'https://example.test', 'example.test is ready.')):
            with self.subTest(kind=kind):
                storage.chat_messages_table.truncate()
                _, result, _ = self.ask({'tool_calls': [{'name': 'open_on_phone', 'arguments': {
                    'kind': kind, 'target': target}}]})
                self.assertTrue(result['speech_safe'])
                self.assertEqual(result['reply'], expected)
                self.assertEqual(result['speech'], expected)

    def test_failure_never_reads_message(self):
        for failure in ({'status': 'error'}, {'status': 'refused'}, {'error': 'secret'}, None):
            result = self.tool('get_week_dinners', failure, reply='Secret failure details.', final_status='error')
            self.assertFalse(result['speech_safe'])
            self.assertEqual(result['speech'], voice.FAILED_LINE)
        storage.chat_messages_table.truncate()
        _, result, _ = self.ask({'error': 'secret'})
        self.assertEqual(result['speech'], voice.FAILED_LINE)

    def test_intermediate_ambiguity_does_not_say_final_answer_failed(self):
        turn = self.turn()
        replies = [{'tool_calls': [{'name': 'get_weather', 'arguments': {}}]},
                   {'message': 'Which Tuesday?'}]
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=replies), \
                patch.object(agent_tools_v2, 'get_weather', return_value={
                    'status': 'ambiguous', 'message': 'Unusable tool details.'}):
            result = voice.run(turn, main._run_argyle_mention)
        self.assertEqual(result['reply'], 'Which Tuesday?')
        self.assertEqual(result['speech'], "That's on your screen.")
        self.assertNotEqual(result['speech'], voice.FAILED_LINE)

    def test_fresh_and_safe_no_tool_history(self):
        turn = self.turn('Hello')
        self.assertFalse(turn.had_safe_history)
        with patch.object(turn, 'history', wraps=turn.history) as history:
            _, result, _ = self.ask({'message': 'Hello there.'}, turn)
        history.assert_called_once_with([], pending=False)
        self.assertTrue(turn.had_safe_history)
        self.assertTrue(result['speech_safe'])
        self.assertEqual(result['speech'], 'Hello there.')
        _, result, model = self.ask({'message': 'A quiet week.'})
        self.assertEqual(result['speech'], 'A quiet week.')
        self.assertIn('Hello there.', model.call_args.args[0])

    def test_no_tool_worker_without_history_fails_closed(self):
        result = voice.run(self.turn(), lambda *args: {'status': 'success', 'message': 'Unchecked context.'})
        self.assertEqual(result['speech'], voice.PRIVATE_LINE)
        self.assertFalse(result['speech_safe'])

    def test_audible_does_not_change_turn_policy(self):
        turn = self.turn()
        turn.had_safe_history = False
        for _ in range(2):
            self.assertFalse(turn.audible({'status': 'success'}))
            self.assertTrue(turn.speech_safe)
            self.assertFalse(turn.private)

    def test_focus_only_uses_neutral_screen_line(self):
        turn = self.turn('What is the weather?')
        with patch('services.triage.get_focus', return_value={
                'kind': 'project', 'id': 'project-test', 'title': 'A project'}):
            _, result, _ = self.ask({'message': 'It is sunny.'}, turn)
        self.assertEqual(result['speech'], "That's on your screen.")
        self.assertFalse(result['speech_safe'])
        self.assertFalse(turn.private)

    def test_typed_private_and_orphan_assistant_history(self):
        for sender, flags in ((self.member, {}), (self.member, {'phone_speech_safe': False}),
                              (storage.ensure_argyle_member(), {'phone_speech_safe': True})):
            storage.chat_messages_table.truncate()
            turn = self.turn()
            _post_chat_message(turn.channel, sender, 'Earlier private context', **flags)
            _, result, _ = self.ask({'message': 'Earlier private context'}, turn)
            self.assertEqual(result['speech'], voice.PRIVATE_LINE)
            self.assertFalse(result['speech_safe'])

    def test_assistant_follows_typed_ask_even_with_safe_flag(self):
        turn = self.turn()
        _post_chat_message(turn.channel, self.member, 'Typed private ask')
        _post_chat_message(turn.channel, storage.ensure_argyle_member(), 'Private answer', phone_speech_safe=True)
        _, result, model = self.ask({'message': 'A reply'}, turn)
        self.assertEqual(result['speech'], voice.PRIVATE_LINE)
        self.assertNotIn('Private answer', model.call_args.args[0])

    def test_pending_typed_clarification_stays_private(self):
        turn = self.turn()
        _post_chat_message(turn.channel, self.member, 'Private ask')
        _post_chat_message(turn.channel, storage.ensure_argyle_member(), 'Which one?', argyle_pending_question=True)
        _, result, model = self.ask({'message': 'The first one.'}, turn)
        self.assertIn('Private ask', model.call_args.args[0])
        self.assertEqual(result['speech'], voice.PRIVATE_LINE)

    def test_safe_ask_does_not_carry_unflagged_assistant_reply(self):
        turn = self.turn()
        _post_chat_message(turn.channel, self.member, 'An earlier spoken ask', phone_speech_safe=True)
        _post_chat_message(turn.channel, storage.ensure_argyle_member(), 'An older safe answer.')
        _, result, model = self.ask({'message': 'A quiet week.'}, turn)
        self.assertEqual(result['speech'], voice.PRIVATE_LINE)
        self.assertFalse(result['speech_safe'])
        self.assertNotIn('An older safe answer.', model.call_args.args[0])

    def test_private_satellite_post_vetoes_context_only_followup(self):
        _, hello, _ = self.ask({'message': 'Hello there.'}, self.turn('Hello'))
        self.assertTrue(hello['speech_safe'])
        private_text = 'PRIVATE therapy at 12 Clinic Road'
        self.assertTrue(voice_private.post_reply_to_chat('adult', private_text, None))
        _, result, model = self.ask({'message': private_text}, self.turn('Read that again'))
        self.assertEqual(result['speech'], voice.PRIVATE_LINE)
        self.assertFalse(result['speech_safe'])
        self.assertNotIn(private_text, model.call_args.args[0])

    def test_safe_pending_pair_does_not_use_older_typed_history(self):
        turn = self.turn()
        _post_chat_message(turn.channel, self.member, 'Older typed context')
        _post_chat_message(turn.channel, self.member, 'A spoken ask', phone_speech_safe=True)
        _post_chat_message(turn.channel, storage.ensure_argyle_member(), 'Which day?',
                           argyle_pending_question=True, phone_speech_safe=True)
        _, result, model = self.ask({'message': 'A quiet Tuesday.'}, turn)
        self.assertEqual(result['speech'], 'A quiet Tuesday.')
        self.assertNotIn('Older typed context', model.call_args.args[0])

    def test_prompt_and_spoken_transport_without_chat_storage(self):
        screen = 'Here is your week. Tuesday is full. Friday is quiet.'
        response = {'message': screen, 'spoken': 'Your week looks manageable.'}
        turn, result, model = self.ask(response)
        self.assertEqual(result['reply'], screen)
        self.assertEqual(result['speech'], response['spoken'])
        self.assertIn('PHONE VOICE', model.call_args.args[2])
        self.assertIn('spoken', model.call_args.args[2])
        messages = storage.get_channel_messages(turn.channel['id'])
        self.assertEqual(messages[-1]['body'], screen)
        self.assertTrue(all('spoken' not in msg and response['spoken'] not in msg['body'] for msg in messages))
        with patch.object(agent_router, 'call_gemma_with_fallback', return_value={'message': 'Hello.'}) as typed:
            agent_router.process_agent_request('Hello', acting_member=self.member, source='family')
        self.assertNotIn('PHONE VOICE', typed.call_args.args[2])

    def test_phone_speaks_the_chores_summary_posted_with_the_card(self):
        turn = self.turn('What chores are open?')
        call = {'name': 'list_chores', 'arguments': {}}
        chores = {'status': 'success', 'chores': [{'id': 'c', 'state': 'open'}],
                  'message': 'Open chores:\n- Water the plants', 'summary': '1 chore open.'}
        with patch.object(agent_router, 'call_gemma_with_fallback', return_value={'tool_calls': [call]}), \
                patch.object(agent_tools_v2, 'list_chores', return_value=chores):
            result = voice.run(turn, main._run_argyle_mention)
        self.assertEqual(result['reply'], chores['summary'])
        self.assertEqual(result['speech'], chores['summary'])
        message = storage.get_channel_messages(turn.channel['id'])[-1]
        self.assertEqual(message['body'], chores['summary'])
        self.assertEqual(message['card']['card'], 'chores')

    def test_text_and_json_model_answers(self):
        answer = {'message': 'Screen answer.', 'spoken': 'Spoken answer.'}
        for response in (json.dumps(answer), {'text': json.dumps(answer)},
                         {'message': '```json\n' + json.dumps(answer) + '\n```'},
                         '```json\n' + json.dumps(answer) + '\n```\nHope that helps.'):
            _, result, _ = self.ask(response)
            self.assertEqual(result['reply'], answer['message'])
            self.assertEqual(result['speech'], answer['spoken'])
        _, result, _ = self.ask('Hello there.')
        self.assertEqual(result['speech'], 'Hello there.')
        call = {'tool_calls': [{'name': 'show_card', 'arguments': {
            'card': 'day', 'params': {'date': 'tomorrow'}, 'line': 'Here is tomorrow.'}}]}
        for response in ('Sure.\n```json\n' + json.dumps(call) + '\n```',
                         'Let me check.\n' + json.dumps(call)):
            _, result, model = self.ask(response)
            self.assertEqual(result['reply'], 'Here is tomorrow.')
            self.assertEqual(model.call_count, 1)
        with self.assertRaisesRegex(RuntimeError, 'Failed to parse LLM JSON'):
            agent_router._phone_answer('{"message":"Unfinished')

    def test_stale_spoken_does_not_survive_claim_retry_tool_message(self):
        turn = self.turn()
        replies = [{'message': "I'll find restaurant options and put them on a board.",
                    'spoken': 'Old work claim.'},
                   {'tool_calls': [{'name': 'get_weather', 'arguments': {}}]}, {}]
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=replies) as model, \
                patch.object(agent_tools_v2, 'get_weather', return_value={
                    'status': 'success', 'message': 'It is sunny.'}):
            result = voice.run(turn, main._run_argyle_mention)
        self.assertEqual(model.call_count, 3)
        self.assertEqual(result['reply'], 'It is sunny.')
        self.assertEqual(result['speech'], 'It is sunny.')

    def test_card_line_ignores_screen_rows(self):
        turn = self.turn()
        response = {'tool_calls': [{'name': 'show_card', 'arguments': {
            'card': 'day', 'params': {'date': 'tomorrow'}, 'line': 'Here is tomorrow.'}}]}
        _, result, model = self.ask(response, turn)
        self.assertEqual(result['speech'], 'Here is tomorrow.')
        self.assertEqual(model.call_count, 1)

    def test_real_model_wrapper_accepts_json_and_plain_text_once(self):
        settings = {'llm_gemini_api_key': 'fake', 'model_pool_lite': 'gemini-test-flash-lite'}
        # The screen answer itself is JSON-shaped: normalizing twice unwraps it.
        nested = json.dumps({'message': 'Keep this screen text.'})
        card_call = {'tool_calls': [{'name': 'show_card', 'arguments': {
            'card': 'day', 'params': {}, 'line': 'Here is today.'}}]}
        answers = (('Hello there.', 'Hello there.', 'Hello there.'),
                   (json.dumps({'message': 'Full screen.', 'spoken': 'A short line.'}),
                    'Full screen.', 'A short line.'),
                   (json.dumps({'message': nested, 'spoken': 'A short line.'}), nested, 'A short line.'),
                   ('Sure.\n```json\n' + json.dumps(card_call) + '\n```', 'Here is today.', 'Here is today.'))
        for answer, screen, speech in answers:
            turn = self.turn()
            try:
                model_pools.reset_cooldowns()
                with patch.object(storage, 'get_settings', return_value=settings), \
                        patch.object(agent_router, 'call_model', return_value={'text': answer}) as provider:
                    result = voice.run(turn, main._run_argyle_mention)
                provider.assert_called_once()
                self.assertTrue(provider.call_args.kwargs['text'])
                self.assertIn('"spoken"', provider.call_args.args[2])
                self.assertEqual(result['reply'], screen)
                self.assertEqual(result['speech'], speech)
            finally:
                model_pools.reset_cooldowns()

    def test_truncated_json_rotates_to_sibling_before_normalizing(self):
        settings = {'llm_gemini_api_key': 'fake',
                    'model_pool_lite': 'gemini-a-flash-lite,gemini-b-flash-lite'}
        turn = self.turn()
        model_pools.reset_cooldowns()
        self.addCleanup(model_pools.reset_cooldowns)
        with patch.object(storage, 'get_settings', return_value=settings), \
                patch.object(agent_router, 'call_model', side_effect=[
                    {'text': '{"message":"Unfinished'},
                    {'text': 'Let me check.\n{"message":"Recovered.","spoken":"All set."}'}]) as provider:
            result = voice.run(turn, main._run_argyle_mention)
        self.assertEqual([call.args[0] for call in provider.call_args_list],
                         ['gemini-a-flash-lite', 'gemini-b-flash-lite'])
        self.assertEqual(result['reply'], 'Recovered.')
        self.assertEqual(result['speech'], 'All set.')

    def test_credential_keeps_pin_line(self):
        turn = self.turn('My PIN is 1234')
        result = voice.run(turn, lambda *args: self.fail('credential reached worker'))
        self.assertEqual(result['speech'], 'Use the PIN control on your screen.')


if __name__ == '__main__':
    unittest.main(verbosity=2)
