"""Catalog cards reach family/DM replies without a concluding model call.

Run from chauffeur/: python tests/test_show_card_tool.py
"""
import unittest
from unittest.mock import patch

from harness import check  # noqa: F401 (isolates storage under TEMP)

import main
from services import access, agent_router, agent_tools_v2, app_cards, missions, storage, voice_tools
from services.voice_identity import VoiceContext


LINE = "Here is your day tomorrow."
ARGS = {'card': 'day', 'params': {'date': 'tomorrow'}, 'line': LINE}


class ShowCardTests(unittest.TestCase):
    def setUp(self):
        storage.members_table.truncate()
        storage.add_member({'id': 'card-adult', 'name': 'Test adult', 'role': 'adult'})
        self.member = storage.get_member('card-adult')

    def test_handler_accepts_and_trims_the_line(self):
        result = agent_tools_v2.handle_show_card({**ARGS, 'line': f'  {LINE}  '})
        self.assertEqual(result, {'status': 'success', 'message': LINE,
                                 'card': app_cards.message_card('day', {'date': 'tomorrow'})})
        self.assertEqual(agent_tools_v2.handle_show_card({'card': 'day', 'line': LINE})['card'],
                         app_cards.message_card('day'))

    def test_handler_refuses_unknown_card_and_missing_line(self):
        result = agent_tools_v2.handle_show_card({**ARGS, 'card': 'unknown'})
        self.assertEqual(result['status'], 'error')
        self.assertEqual(result['message'], 'There is no unknown card. Cards: '
                         + ', '.join(app_cards.CARD_IDS) + '.')
        for line in (None, '', '   '):
            args = {k: v for k, v in ARGS.items() if k != 'line'}
            if line is not None:
                args['line'] = line
            self.assertEqual(agent_tools_v2.handle_show_card(args), {
                'status': 'error', 'message': 'show_card needs a line to say with the card.'})
        result = agent_tools_v2.handle_show_card({**ARGS, 'params': {'date': 'next week'}})
        self.assertEqual(result['status'], 'error')
        self.assertIn('today, tomorrow, a weekday or YYYY-MM-DD', result['message'])

    def test_handler_refuses_non_dict_args(self):
        self.assertEqual(agent_tools_v2.handle_show_card(None), {
            'status': 'error', 'message': 'show_card needs a line to say with the card.'})

    def test_projects_need_visible_ids_read_this_turn(self):
        from services import projects
        storage.projects_table.truncate()
        storage.boards_table.truncate()
        project = projects.create({'title': 'Dinner search', 'goal': 'Find dinner',
                                   'owner_member_id': self.member['id']}, self.member)['project']
        other = projects.create({'title': 'Garden', 'goal': 'Plant flowers',
                                 'owner_member_id': self.member['id']}, self.member)['project']
        storage.boards_table.insert({'id': 'dinner-board', 'project_id': project['id']})
        storage.boards_table.insert({'id': 'garden-board', 'project_id': other['id']})
        def show(params, results=None, actor=None):
            return agent_tools_v2.handle_show_card({'card': 'projects', 'params': params, 'line': 'Here it is.'},
                actor=actor or self.member, executed_results=results)
        read = {'get_project:{}': {'status': 'success', 'project': {
            'id': project['id'], 'rows': [{'kind': 'board', 'sheet': {
                'kind': 'board', 'id': 'dinner-board', 'project_id': project['id']}}]}}}
        params = {'project_id': project['id'], 'board_id': 'dinner-board'}
        self.assertEqual(show(params, read)['card']['params'], params)
        self.assertEqual(show({'board_id': 'dinner-board'}, read)['card']['params'], params)
        for bad, evidence in ((params, {}), ({'board_id': 'garden-board'}, read),
                              (params, {'get_project:{}': {'status': 'error', 'project': {'id': project['id']}}}),
                              (params, {'show_card:{}': {'status': 'success', 'card': {'params': params}}})):
            result = show(bad, evidence)
            self.assertEqual(result['status'], 'error')
            self.assertIn('this turn', result['message'])
        mismatch = {**read, 'board_view:{}': {'status': 'success', 'board_id': 'garden-board',
                                             'project_id': other['id']}}
        result = show({**params, 'board_id': 'garden-board'}, mismatch)
        self.assertEqual(result['status'], 'error')
        self.assertIn('belong', result['message'])
        self.assertEqual(show(params, read, {'id': 'other-adult', 'role': 'adult'})['status'], 'error')
        self.assertEqual(show({}, {})['card']['params'], {})
        self.assertEqual(show({'project_id': project['id']}, {
            'start_project:{}': {'status': 'success', 'project_id': project['id']}})['status'], 'success')

    def test_router_passes_current_turn_reads_to_project_card(self):
        from services import projects
        project = projects.create({'title': 'Dinner search', 'goal': 'Find dinner',
                                   'owner_member_id': self.member['id']}, self.member)['project']
        args = {'card': 'projects', 'params': {'project_id': project['id']}, 'line': 'Here is dinner search.'}
        for tools in ([{'name': 'get_project', 'arguments': {'project_id': project['id']}},
                       {'name': 'show_card', 'arguments': args}], [{'name': 'show_card', 'arguments': args}]):
            replies = [{'tool_calls': tools}, {'message': 'Which project do you mean?'}]
            with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=replies):
                reply = agent_router.process_agent_request('Show dinner search', acting_member=self.member)
            self.assertEqual(bool(reply['card']), len(tools) == 2)

    def test_schema_and_family_toolset(self):
        tool = next(t for t in agent_tools_v2.get_available_tools() if t['name'] == 'show_card')
        schema = tool['parameters']
        self.assertEqual(schema['properties']['card']['enum'], app_cards.CARD_IDS)
        self.assertEqual(schema['properties']['params']['type'], 'object')
        self.assertEqual(set(schema['required']), {'card', 'line'})
        for phrase in ('Schedule or agenda for any day -> day', 'weekday names as said',
                       'drives -> plan_day', 'chores -> chores', "what's for dinner -> meal",
                       'groceries -> lists', 'household tasks -> tasks', 'projects -> projects',
                       'Use a text answer only when no card fits.'):
            self.assertIn(phrase, tool['description'])
        self.assertTrue(tool['description'].endswith(app_cards.tool_description()))
        self.assertEqual(agent_tools_v2.REGISTRY_EXCEPTIONS['show_card'],
                         "Cards are drawn on a person's phone; missions never show cards.")
        self.assertIn('show_card', agent_tools_v2.TOOL_SCHEMAS)
        self.assertEqual(agent_tools_v2._flat_tool('show_card'), tool)
        self.assertNotIn('show_card', agent_tools_v2.TOOL_HANDLERS)
        self.assertNotIn('show_card', missions.proposable_tools())
        self.assertIn('show_card', voice_tools.SPEAKABLE)
        self.assertNotIn('show_card', voice_tools.TOOLS)

    def model(self, prompt, tools, system_prompt):
        self.assertIn('show_card', [t['name'] for t in tools])
        return {'message': 'Working on it.', 'tool_calls': [{'name': 'show_card', 'arguments': ARGS}]}

    def test_meal_and_weekday(self):
        for card, date in [('meal', 'tomorrow'), ('day', 'thursday')]:
            with self.subTest(card=card):
                result = agent_tools_v2.handle_show_card({'card': card, 'params': {'date': date}, 'line': LINE})
                self.assertEqual(result['card'], app_cards.message_card(card, {'date': date}))

    def test_router_family_card_is_terminal_for_family_and_personal_turns(self):
        for source in ('family', 'pwa', 'admin'):
            with self.subTest(source=source), patch.object(
                    agent_router, 'call_gemma_with_fallback', side_effect=self.model) as model:
                result = agent_router.process_agent_request('show tomorrow', source=source,
                                                            acting_member=self.member)
                self.assertEqual(result['card'], app_cards.message_card('day', {'date': 'tomorrow'}))
                self.assertEqual(result['message'], LINE)
                self.assertEqual(model.call_count, 1)

    def test_shared_speaker_toolset_has_no_show_card(self):
        context = VoiceContext('ha', 'assist_satellite.test', 'request', 'run')
        for actor in (None, self.member):
            with self.subTest(recognised=bool(actor)), \
                    patch.object(VoiceContext, 'actor', return_value=actor), \
                    patch.object(agent_router, 'call_gemma_with_fallback',
                                 return_value={'message': 'Here is the answer.'}) as model:
                result = agent_router.process_agent_request('show tomorrow', source='voice',
                                                            voice_context=context)
                self.assertEqual(result['status'], 'success')
                model.assert_called_once()
                self.assertNotIn('show_card', [t['name'] for t in model.call_args.args[1]])

    def test_child_toolset_has_no_show_card(self):
        child = {'id': 'card-child', 'name': 'Test child', 'role': 'child'}
        with patch.object(agent_router, 'call_gemma_with_fallback',
                          return_value={'message': 'Your answer.'}) as model:
            result = agent_router.process_agent_request('show tomorrow', source='family',
                                                        acting_member=child)
        self.assertEqual(result['status'], 'success')
        model.assert_called_once()
        self.assertNotIn('show_card', [t['name'] for t in model.call_args.args[1]])

    def test_child_refuses_an_invented_show_card_call(self):
        child = {'id': 'card-child', 'name': 'Test child', 'role': 'child'}
        replies = [{'tool_calls': [{'name': 'show_card', 'arguments': ARGS}]},
                   {'message': 'I can answer in words instead.'}]
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=replies) as model, \
                patch.object(agent_tools_v2, 'handle_show_card', return_value={
                    'status': 'success', 'message': LINE,
                    'card': app_cards.message_card('day', {'date': 'tomorrow'})}) as handler:
            result = agent_router.process_agent_request('show tomorrow', source='family',
                                                        acting_member=child)
        handler.assert_not_called()
        self.assertEqual(model.call_count, 2)
        self.assertIsNone(result['card'])
        self.assertEqual(result['message'], 'I can answer in words instead.')

    def test_helpers_and_guests_keep_show_card(self):
        for actor in ({'id': 'm_lee', 'role': 'helper'}, {'id': 'm_ash', 'role': 'guest'}):
            seen = []
            def model(prompt, offered, system):
                seen.append([t['name'] for t in offered])
                return {'tool_calls': [{'name': 'show_card', 'arguments': ARGS}]}
            with self.subTest(actor=actor), patch.object(agent_router, 'call_gemma_with_fallback', side_effect=model):
                result = agent_router.process_agent_request('show tomorrow', source='family', acting_member=actor)
            self.assertIn('show_card', seen[0])
            self.assertNotIn('compose_card', seen[0])
            self.assertEqual((result['card'] or {}).get('kind'), 'app_card')

    def test_house_and_unresolved_refuse_unoffered_show_card(self):
        for actor in (access.HOUSE, access.HOUSE_PARENT, None,
                      {'id': 'system-adult', 'role': 'adult', 'system': True}):
            def model(prompt, offered, system):
                self.assertNotIn('show_card', [t['name'] for t in offered])
                return next(replies)
            replies = iter([{'tool_calls': [{'name': 'show_card', 'arguments': ARGS}]},
                            {'message': 'Words instead.'}])
            with self.subTest(actor=actor), patch.object(agent_router, 'call_gemma_with_fallback', side_effect=model), \
                    patch.object(agent_tools_v2, 'handle_show_card') as handler:
                result = agent_router.process_agent_request('show tomorrow', source='family', acting_member=actor)
            handler.assert_not_called()
            self.assertIsNone(result['card'])
            self.assertEqual(result['message'], 'Words instead.')

    def test_failed_router_card_allows_a_second_model_round(self):
        replies = [{'tool_calls': [{'name': 'show_card', 'arguments': {**ARGS, 'card': 'unknown'}}]},
                   {'message': 'I can answer in words instead.'}]
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=replies) as model:
            result = agent_router.process_agent_request('show tomorrow', source='family',
                                                        acting_member=self.member)
        self.assertEqual(model.call_count, 2)
        self.assertEqual(result['status'], 'success')
        self.assertIsNone(result['card'])
        self.assertEqual(result['message'], 'I can answer in words instead.')

    def test_shared_speaker_refuses_an_invented_show_card_call(self):
        context = VoiceContext('ha', 'assist_satellite.test', 'request', 'run')
        for actor in (None, self.member):
            replies = [{'tool_calls': [{'name': 'show_card', 'arguments': ARGS}]},
                       {'message': 'I can answer in words instead.'}]
            with self.subTest(recognised=bool(actor)), \
                    patch.object(VoiceContext, 'actor', return_value=actor), \
                    patch.object(agent_router, 'call_gemma_with_fallback', side_effect=replies) as model, \
                    patch.object(agent_tools_v2, 'handle_show_card') as handler:
                result = agent_router.process_agent_request('show tomorrow', source='voice',
                                                            voice_context=context)
            handler.assert_not_called()
            self.assertEqual(model.call_count, 2)
            self.assertIsNone(result['card'])
            self.assertEqual(result['message'], 'I can answer in words instead.')

    def test_dm_posts_the_router_card_without_updating_a_proposal(self):
        channel = {'id': 'card-dm', 'kind': 'dm', 'member_ids': [self.member['id'], 'argyle']}
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=self.model) as model, \
                patch.object(storage, 'get_channel_messages', return_value=[]), \
                patch.object(agent_tools_v2, '_post_chat_message') as post, \
                patch.object(storage, 'update_action_proposal') as proposal:
            main._run_argyle_mention(channel, self.member, 'show tomorrow')
        self.assertEqual(model.call_count, 1)
        post.assert_called_once()
        self.assertEqual(post.call_args.args[2], LINE)
        self.assertEqual(post.call_args.kwargs['card'], app_cards.message_card('day', {'date': 'tomorrow'}))
        proposal.assert_not_called()


if __name__ == '__main__':
    unittest.main()
