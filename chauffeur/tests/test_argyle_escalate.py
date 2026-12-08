"""A give-up gets one stronger attempt, without duplicate gap writes."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from harness import check  # noqa: F401
from services import agent_router, app_voice, argyle_gaps, ha_api, storage

PARENT = {'id': 'escalate-adult', 'name': 'Test adult', 'role': 'adult'}


def gap(kind='cannot', missing='No matching data'):
    args = {'what_was_missing': missing}
    if kind is not None:
        args['kind'] = kind
    return {'tool_calls': [{'name': 'report_gap', 'arguments': args}]}


class EscalateTests(unittest.TestCase):
    def setUp(self):
        for name, value in {
            'mode': lambda: 'supervisor', 'get_states': lambda **kw: [],
            'get_entity_registry': lambda **kw: [], 'get_area_map': lambda **kw: [],
            'get_device_registry': lambda **kw: [], 'get_exposed': lambda **kw: {},
        }.items():
            stub = patch.object(ha_api, name, value)
            stub.start()
            self.addCleanup(stub.stop)
        settings = patch.object(storage, 'get_settings', return_value={'calendar_ids': []})
        settings.start()
        self.addCleanup(settings.stop)
        storage.members_table.truncate()
        storage.argyle_gaps_table.truncate()
        storage.add_member(dict(PARENT))

    def route(self, ordinary, heavy=(), **kw):
        seen = []
        rounds = {'interactive': iter(ordinary), 'heavy': iter(heavy)}
        def fake(prompt, tools_, system, **options):
            tier = options.get('tier', 'interactive')
            seen.append((tier, system, prompt, options))
            if tier == 'heavy':
                self.assertEqual(argyle_gaps.list_gaps(), [], 'first gap was written before escalation')
            reply = next(rounds[tier])
            if isinstance(reply, Exception):
                raise reply
            return dict(reply)
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=fake):
            reply = agent_router.process_agent_request('Find the answer', acting_member=PARENT, **kw)
        return reply, seen

    def test_heavy_composes_and_first_gap_is_discarded(self):
        composed = {'header': {'title': 'Answer'}, 'parts': [{'type': 'note', 'text': 'From the data'}]}
        with self.assertLogs(agent_router.logger, level='INFO') as logs:
            reply, seen = self.route([gap(), {'message': "I cannot answer yet."}], [
                {'tool_calls': [{'name': 'compose_card', 'arguments': {'card': composed, 'line': 'Here is the answer.'}}]}])
        self.assertEqual(reply['message'], 'Here is the answer.')
        self.assertEqual(reply['card']['kind'], 'built_card')
        self.assertEqual(argyle_gaps.list_gaps(), [])
        self.assertEqual([r[0] for r in seen], ['interactive', 'interactive', 'heavy'])
        self.assertTrue(seen[-1][1].startswith('A first attempt gave up on this request.'))
        self.assertNotIn('ALREADY EXECUTED', seen[-1][2], 'retry needs a clean scratchpad')
        self.assertIn('[agent-escalate] outcome=solved', '\n'.join(logs.output))

    def test_heavy_gives_up_once_and_only_its_gap_is_kept(self):
        with self.assertLogs(agent_router.logger, level='INFO') as logs:
            reply, seen = self.route([gap(None), {'message': 'First cannot.'}],
                                    [gap(missing='Still missing'), {'message': 'Heavy cannot.'}])
        self.assertEqual(reply['message'], 'Heavy cannot.')
        self.assertEqual([r[0] for r in seen], ['interactive', 'interactive', 'heavy', 'heavy'])
        rows = argyle_gaps.list_gaps()
        self.assertEqual([(r['message'], r['count']) for r in rows], [('Still missing', 1)])
        self.assertIn('[agent-escalate] outcome=gave_up', '\n'.join(logs.output))

    def test_no_answer_after_card_error_retries_and_returns_heavy_card(self):
        bad = {'tool_calls': [{'name': 'compose_card', 'arguments': {
            'card': {'facts': {'rows': []}}, 'line': 'Here is the answer.'}}]}
        good = {'header': {'title': 'Answer'}, 'parts': [{'type': 'note', 'text': 'Found it'}]}
        reply, seen = self.route([bad, {}], [{'tool_calls': [{'name': 'compose_card',
            'arguments': {'card': good, 'line': 'Here is the answer.'}}]}])
        self.assertEqual([r[0] for r in seen], ['interactive', 'interactive', 'heavy'])
        self.assertEqual(reply['message'], 'Here is the answer.')
        self.assertEqual(reply['card']['kind'], 'built_card')
        self.assertEqual(argyle_gaps.list_gaps(), [])

    def test_heavy_no_answer_is_give_up_and_recorded_once(self):
        with patch.object(argyle_gaps, 'record_turn', wraps=argyle_gaps.record_turn) as record, \
                self.assertLogs(agent_router.logger, level='INFO') as logs:
            reply, seen = self.route([gap(), {'message': 'First cannot.'}], [{}])
        self.assertEqual([r[0] for r in seen], ['interactive', 'interactive', 'heavy'])
        self.assertEqual(reply['status'], 'error')
        self.assertEqual(reply['message'], "I couldn't finish an answer to that request. Please try again.")
        record.assert_called_once()
        self.assertTrue(record.call_args.kwargs['no_answer'])
        self.assertEqual(len([g for g in argyle_gaps.list_gaps() if g['kind'] == 'no_answer']), 1)
        self.assertEqual(len(argyle_gaps.list_gaps()), 1, 'one gap total for a no-answer turn')
        self.assertIn('[agent-escalate] outcome=gave_up', '\n'.join(logs.output))

    def test_successful_nonterminal_write_never_retries(self):
        from services import agent_tools_v2
        first = gap()
        first['tool_calls'].insert(0, {'name': 'create_list', 'arguments': {'name': 'Avery packing'}})
        with patch.object(agent_tools_v2, 'create_list', return_value={'status': 'success'}) as create:
            reply, seen = self.route([first, {'message': 'Created, but data is missing.'}])
        create.assert_called_once()
        self.assertTrue(all(r[0] == 'interactive' for r in seen))

    def test_failed_write_allows_no_answer_retry(self):
        from services import agent_tools_v2
        for failure in ({'status': 'error'}, {'status': 'refused'}, {'error': 'Invalid list'}):
            storage.argyle_gaps_table.truncate()
            with self.subTest(failure=failure), patch.object(agent_tools_v2, 'create_list', return_value=failure):
                reply, seen = self.route([{'tool_calls': [{'name': 'create_list',
                    'arguments': {'name': 'Avery packing'}}]}, {}], [{'message': 'Try another name.'}])
            self.assertEqual([r[0] for r in seen], ['interactive', 'interactive', 'heavy'])
            self.assertEqual(reply['message'], 'Try another name.')

    def test_reply_effects_block_retry(self):
        from services import agent_tools_v2
        for field in ('device_action', 'schedule_dirty', 'control_held'):
            storage.argyle_gaps_table.truncate()
            first = gap()
            first['tool_calls'].insert(0, {'name': 'get_project', 'arguments': {}})
            with self.subTest(field=field), patch.object(agent_tools_v2, 'get_project', return_value={
                    'status': 'success', field: True}):
                reply, seen = self.route([first, {'message': 'Missing data.'}])
            self.assertTrue(reply.get(field))
            self.assertTrue(all(r[0] == 'interactive' for r in seen))

    def test_mixed_tools_only_allow_read_subactions(self):
        from services import agent_tools_v2
        for name, reads, write in (
                ('house', ('find', 'read', 'history', 'locate'), 'act'),
                ('music', ('now',), 'play'), ('memory', ('list',), 'remember'),
                ('style', ('show',), 'set')):
            for action in (*reads, write, 'unknown'):
                storage.argyle_gaps_table.truncate()
                first = gap()
                first['tool_calls'].insert(0, {'name': name, 'arguments': {'action': action}})
                with self.subTest(name=name, action=action), patch.object(
                        agent_tools_v2, name, return_value={'status': 'success'}):
                    reply, seen = self.route([first, {'message': 'Missing data.'}], [{'message': 'Found it.'}])
                self.assertEqual(any(r[0] == 'heavy' for r in seen), action in reads)

    def test_safe_read_names_are_registered(self):
        from services.agent_tools_v2 import TOOL_SCHEMAS
        self.assertIsInstance(agent_router.ESCALATION_SAFE_READS, frozenset)
        self.assertFalse(agent_router.ESCALATION_SAFE_READS - TOOL_SCHEMAS.keys())

    def test_null_gap_kind_escalates(self):
        first = gap()
        first['tool_calls'][0]['arguments']['kind'] = None
        reply, seen = self.route([first, {'message': 'Missing data.'}], [{'message': 'Found it.'}])
        self.assertEqual([r[0] for r in seen], ['interactive', 'interactive', 'heavy'])
        self.assertEqual(argyle_gaps.list_gaps(), [])

    def test_solved_heavy_keeps_non_cannot_reports(self):
        heavy = gap('wrong', 'Avery data was wrong')
        heavy['tool_calls'] += gap('unhelpful', 'Jordan data needed detail')['tool_calls']
        reply, seen = self.route([gap(), {'message': 'Missing data.'}], [heavy, {'message': 'Corrected.'}])
        self.assertEqual(reply['message'], 'Corrected.')
        self.assertCountEqual([r['kind'] for r in argyle_gaps.list_gaps()], ['wrong', 'unhelpful'])

    def test_first_llm_error_never_escalates_even_after_gap(self):
        for rounds in ([{'error': '503 unavailable'}], [gap(), {'error': '503 unavailable'}]):
            with self.subTest(rounds=rounds):
                storage.argyle_gaps_table.truncate()
                reply, seen = self.route(rounds)
                self.assertEqual(reply['status'], 'error')
                self.assertTrue(all(r[0] == 'interactive' for r in seen))

    def test_no_answer_propose_only_and_voice_never_escalate(self):
        reply, seen = self.route([{}], propose_only=True)
        self.assertEqual(reply['status'], 'error')
        self.assertEqual([r[0] for r in seen], ['interactive'])
        from services.voice_identity import VoiceContext
        context = VoiceContext('test', 'assist_satellite.test', 'request', 'run')
        with patch.object(VoiceContext, 'actor', return_value=PARENT):
            reply, seen = self.route([{}], source='voice', voice_context=context)
        self.assertEqual(reply['status'], 'error')
        self.assertEqual([r[0] for r in seen], ['interactive'])
        marker = app_voice.current.set(SimpleNamespace(before_tool=lambda *a: None, tool_result=lambda *a: None))
        try:
            reply, seen = self.route([{}])
        finally:
            app_voice.current.reset(marker)
        self.assertEqual(reply['status'], 'error')
        self.assertEqual([r[0] for r in seen], ['interactive'])

    def test_propose_only_never_escalates(self):
        reply, seen = self.route([gap(), {'message': 'Needs a person.'}], propose_only=True)
        self.assertEqual([r[0] for r in seen], ['interactive', 'interactive'])
        self.assertEqual(argyle_gaps.list_gaps(), [])

    def test_terminal_action_with_gap_never_escalates(self):
        first = gap()
        first['tool_calls'].insert(0, {'name': 'show_card', 'arguments': {'card': 'day', 'line': 'Your day.'}})
        reply, seen = self.route([first, {'message': 'Your day is open.'}])
        self.assertIsNotNone(reply['card'])
        self.assertTrue(all(r[0] == 'interactive' for r in seen))
        self.assertEqual(len(argyle_gaps.list_gaps()), 1)

    def test_successful_terminal_action_without_card_never_escalates(self):
        from services import agent_tools_v2
        first = gap()
        first['tool_calls'].insert(0, {'name': 'send_direct_message', 'arguments': {
            'recipient_name': 'Test recipient', 'message_text': 'Hello'}})
        with patch.object(agent_tools_v2, 'send_direct_message', return_value={
                'status': 'success', 'message': 'Sent.'}) as send:
            reply, seen = self.route([first, {'message': 'Sent, but more data is missing.'}])
        send.assert_called_once()
        self.assertIsNone(reply['card'])
        self.assertIsNone(reply['ui_action'])
        self.assertTrue(all(r[0] == 'interactive' for r in seen))
        self.assertEqual(len(argyle_gaps.list_gaps()), 1)

    def test_reads_are_rerun_and_do_not_block_escalation(self):
        read = {'tool_calls': [{'name': 'get_calendar_events', 'arguments': {
            'start_date': '2026-12-08', 'end_date': '2026-12-08'}}]}
        with patch.object(agent_router, 'get_calendar_events', return_value={
                'status': 'success', 'events': [], 'message': 'No events.'}) as calendar:
            reply, seen = self.route([read, gap(), {'message': 'First cannot.'}],
                                    [read, {'message': 'The calendar is empty today.'}])
        self.assertEqual(calendar.call_count, 2)
        self.assertEqual(reply['message'], 'The calendar is empty today.')
        self.assertEqual(argyle_gaps.list_gaps(), [])

    def test_distinct_heavy_gap_calls_write_one_report(self):
        heavy = gap(missing='Missing data after looking')
        heavy['tool_calls'] += gap(missing='Still no matching data')['tool_calls']
        reply, seen = self.route([gap(), {'message': 'First cannot.'}],
                                [heavy, {'message': 'Heavy cannot.'}])
        self.assertEqual(reply['message'], 'Heavy cannot.')
        self.assertEqual([(r['message'], r['count']) for r in argyle_gaps.list_gaps()],
                         [('Still no matching data', 1)])
        self.assertEqual(len(seen), 4)

    def test_voice_source_never_escalates(self):
        from services.voice_identity import VoiceContext
        context = VoiceContext('test', 'assist_satellite.test', 'request', 'run')
        with patch.object(VoiceContext, 'actor', return_value=PARENT):
            reply, seen = self.route([gap(), {'message': 'Cannot.'}], source='voice', voice_context=context)
        self.assertTrue(all(r[0] == 'interactive' for r in seen))
        self.assertEqual(len(argyle_gaps.list_gaps()), 1)

    def test_gap_preview_has_the_normal_response_without_storage(self):
        with patch.object(storage, 'get_argyle_gaps') as read, \
                patch.object(storage, 'add_argyle_gap') as write:
            preview = argyle_gaps.report(asked='Find the answer', what_was_missing=' No  data ',
                                         acting_member=PARENT, persist=False)
        read.assert_not_called()
        write.assert_not_called()
        saved = argyle_gaps.report(asked='Find the answer', what_was_missing=' No  data ', acting_member=PARENT)
        self.assertEqual(set(preview), set(saved))
        for field in ('status', 'message', 'next'):
            self.assertEqual(preview[field], saved[field])
        self.assertEqual(preview['gap']['message'], saved['gap']['message'])

    def test_heavy_error_keeps_first_reply_and_gap(self):
        for error in ({'error': 'No key'}, {'error': '429 quota'}, RuntimeError('provider failed')):
            storage.argyle_gaps_table.truncate()
            with self.subTest(error=error), self.assertLogs(agent_router.logger, level='INFO') as logs:
                reply, seen = self.route([gap(), {'message': 'First cannot.'}], [error])
            self.assertEqual(reply['message'], 'First cannot.')
            self.assertEqual(reply['status'], 'success')
            self.assertEqual([(r['message'], r['count']) for r in argyle_gaps.list_gaps()], [('No matching data', 1)])
            self.assertIn('[agent-escalate] outcome=error', '\n'.join(logs.output))

    def test_ordinary_fake_keeps_three_positional_arguments(self):
        def fake(prompt, tools_, system):
            return {'message': 'A plain answer.'}
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=fake) as model:
            reply = agent_router.process_agent_request('Hello', acting_member=PARENT)
        self.assertEqual(reply['message'], 'A plain answer.')
        self.assertEqual(len(model.call_args.args), 3)
        self.assertEqual(model.call_args.kwargs, {})

    def test_phone_voice_and_editor_never_escalate(self):
        turn = SimpleNamespace(before_tool=lambda *a: None, tool_result=lambda *a: None)
        marker = app_voice.current.set(turn)
        try:
            reply, seen = self.route([gap(), {'message': 'Cannot.'}])
        finally:
            app_voice.current.reset(marker)
        self.assertTrue(all(r[0] == 'interactive' for r in seen))
        self.assertEqual(len(argyle_gaps.list_gaps()), 1)
        storage.argyle_gaps_table.truncate()
        reply, seen = self.route([gap(), {'message': 'Cannot.'}], source='house_editor')
        self.assertTrue(all(r[0] == 'interactive' for r in seen))

    def test_null_gap_arguments_allow_no_answer_retry(self):
        reply, seen = self.route([{'tool_calls': [{'name': 'report_gap', 'arguments': None}]}, {}],
                                [{'message': 'Found another way.'}])
        self.assertEqual([r[0] for r in seen], ['interactive', 'interactive', 'heavy'])
        self.assertEqual(reply['message'], 'Found another way.')

    def test_non_dict_write_arguments_only_retry_failed_results(self):
        for arguments in (None, [], 'invalid'):
            for result in ({'status': 'success'}, {'status': 'error'},
                           {'status': 'refused'}, {'error': 'Invalid list'}):
                storage.argyle_gaps_table.truncate()
                with self.subTest(arguments=arguments, result=result), patch.object(
                        agent_router, 'execute_tool', return_value=result) as execute:
                    reply, seen = self.route([{'tool_calls': [{'name': 'create_list',
                        'arguments': arguments}]}, {}], [{'message': 'Try another name.'}])
                    execute.assert_called_once_with('create_list', arguments, actor=PARENT)
                    failed = result.get('status') in ('error', 'refused') or bool(result.get('error'))
                    self.assertEqual(any(r[0] == 'heavy' for r in seen), failed)
                    self.assertTrue(reply['message'])

    def test_escalation_read_handles_non_dict_arguments(self):
        for arguments in (None, [], 'invalid'):
            with self.subTest(arguments=arguments):
                self.assertTrue(agent_router._escalation_read('get_project', arguments))
                for name in ('house', 'music', 'memory', 'style', 'create_list'):
                    self.assertFalse(agent_router._escalation_read(name, arguments))

    def test_wrong_report_is_not_a_give_up(self):
        reply, seen = self.route([gap('wrong'), {'message': 'Corrected.'}])
        self.assertTrue(all(r[0] == 'interactive' for r in seen))
        self.assertEqual(argyle_gaps.list_gaps()[0]['kind'], 'wrong')

    def test_heavy_pool_uses_heavy_credentials_and_candidates(self):
        from services import model_pools
        with patch.object(model_pools, 'credentials', return_value=('gemini', 'offline')) as credentials, \
                patch.object(model_pools, 'models_for', return_value=['heavy-model']) as models, \
                patch.object(agent_router, 'call_model', return_value={'message': 'Answer'}):
            reply = agent_router.call_gemma_with_fallback('ask', [], 'system', tier='heavy')
        self.assertEqual(reply['message'], 'Answer')
        credentials.assert_called_once_with('heavy', {'calendar_ids': []})
        models.assert_any_call('heavy', {'calendar_ids': []}, paid=False)
        self.assertTrue(all(call.args[0] == 'heavy' for call in models.call_args_list))


if __name__ == '__main__':
    unittest.main()
