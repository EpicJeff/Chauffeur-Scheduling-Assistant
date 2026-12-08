"""Built cards use the catalog card's terminal, adult-only DM path."""
import unittest
from unittest.mock import patch

from harness import check  # noqa: F401
import main
from services import access, agent_router, agent_tools_v2 as tools, app_voice, built_cards, missions, storage, voice_tools
from services.voice_identity import VoiceContext
from test_built_cards import FAMILY, full_card

LINE = 'Here is the driving this week.'


class ComposeCardTests(unittest.TestCase):
    def setUp(self):
        storage.members_table.truncate()
        for mid in sorted(FAMILY):
            storage.add_member({'id': mid, 'name': mid, 'role': 'adult'})
        self.member = storage.get_member(sorted(FAMILY)[0])
        self.args = {'card': full_card(), 'line': LINE}

    def test_full_card_and_schema(self):
        result = tools.handle_compose_card({**self.args, 'line': '  ' + LINE + '  '})
        self.assertEqual(result['status'], 'success')
        self.assertEqual(result['message'], LINE)
        self.assertEqual(result['card']['kind'], 'built_card')
        self.assertEqual(len(result['card']['parts']), 7)
        schema = tools._flat_tool('compose_card')
        self.assertEqual(schema['parameters']['properties']['card']['type'], 'object')
        self.assertEqual(set(schema['parameters']['required']), {'card', 'line'})
        self.assertEqual(schema['description'],
                         'Build a card from fixed parts when no catalog card fits (use show_card whenever one does). '
                         + built_cards.tool_description() + ' Fill it from the tools you just ran.')
        self.assertIn(schema, tools.get_available_tools())
        self.assertIn('compose_card', tools.REGISTRY_EXCEPTIONS)
        self.assertNotIn('compose_card', tools.TOOL_HANDLERS)
        self.assertNotIn('compose_card', missions.proposable_tools())
        self.assertIn('compose_card', voice_tools.SPEAKABLE)
        self.assertNotIn('compose_card', voice_tools.TOOLS)

    def test_invalid_cards_and_missing_line(self):
        for args in (None, [], {}, {'card': full_card()}, {**self.args, 'line': '  '},
                     {**self.args, 'line': 42}):
            self.assertEqual(tools.handle_compose_card(args), {
                'status': 'error', 'message': 'compose_card needs a line to say with the card.'})
        for change, text in ((lambda c: c['header'].update(title='<b>x</b>'), 'markup'),
                             (lambda c: c['sources'][0].update(tool='send_direct_message'), 'read-only'),
                             (lambda c: c['parts'][4].update(members=['unknown']), 'family member')):
            c = full_card()
            change(c)
            result = tools.handle_compose_card({**self.args, 'card': c})
            self.assertEqual(result['status'], 'error')
            self.assertIn(text, result['message'])
        storage.update_member(sorted(FAMILY)[-1], {'status': 'archived'})
        self.assertEqual(tools.handle_compose_card(self.args)['status'], 'error')
        malformed = {'header': {'title': 'Change'}, 'parts': [{'type': 'note', 'text': 'Details'}]}
        malformed['buttons'] = [{'kind': 'propose', 'label': 'Propose', 'action_type': [], 'summary': 'Change'}]
        self.assertEqual(tools.handle_compose_card({**self.args, 'card': malformed})['status'], 'error')

    def test_unknown_fields_name_the_allowed_fields(self):
        result = tools.handle_compose_card({**self.args, 'card': {**full_card(), 'times': []}})
        self.assertEqual(result['status'], 'error')
        self.assertEqual(result['message'], 'Put times inside parts as {type: "times", ...}; '
                         'a built card takes: buttons, header, parts, sources.')
        from services import app_cards
        with self.assertRaisesRegex(ValueError, 'takes no times; it takes: event_id, leg_id'):
            app_cards.validate('drive', {'times': []})
        with self.assertRaisesRegex(ValueError, 'takes no times; it takes no parameters'):
            app_cards.validate('tasks', {'times': []})

    def test_terminal_router_and_dm_message(self):
        def model(prompt, offered, system):
            self.assertIn('compose_card', [t['name'] for t in offered])
            return {'tool_calls': [{'name': 'compose_card', 'arguments': self.args}]}
        for source in ('family', 'pwa', 'admin'):
            with self.subTest(source=source), patch.object(
                    agent_router, 'call_gemma_with_fallback', side_effect=model) as llm:
                result = agent_router.process_agent_request('driving this week', source=source,
                                                            acting_member=self.member)
            self.assertEqual(result['message'], LINE)
            self.assertEqual(result['card']['kind'], 'built_card')
            llm.assert_called_once()
        channel = {'id': 'built-dm', 'kind': 'dm', 'member_ids': [self.member['id'], 'argyle']}
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=model), \
                patch.object(storage, 'get_channel_messages', return_value=[]), \
                patch.object(tools, '_post_chat_message') as post:
            main._run_argyle_mention(channel, self.member, 'driving this week')
        self.assertEqual(post.call_args.kwargs['card']['kind'], 'built_card')
        self.assertEqual(post.call_args.args[2], LINE)

    def test_children_and_speakers_cannot_get_or_dispatch(self):
        child = {'id': 'child', 'role': 'child', 'name': 'Test child'}
        ctx = VoiceContext('ha', 'assist_satellite.test', 'request', 'run')
        for source, actor in ([('family', a) for a in (child,
                {'id': 'helper', 'role': 'helper'}, {'id': 'guest', 'role': 'guest'},
                access.HOUSE, access.HOUSE_PARENT, None)]
                + [('voice', None), ('voice', self.member)]):
            offered = []
            replies = iter([{'tool_calls': [{'name': 'compose_card', 'arguments': self.args}]},
                            {'message': 'Words instead.'}])
            def model(prompt, ts, system):
                offered.extend(t['name'] for t in ts)
                return next(replies)
            with self.subTest(source=source, actor=actor), \
                    patch.object(VoiceContext, 'actor', return_value=actor), \
                    patch.object(agent_router, 'call_gemma_with_fallback', side_effect=model), \
                    patch.object(tools, 'handle_compose_card') as handler:
                result = agent_router.process_agent_request('driving this week', source=source,
                    acting_member=actor if source == 'family' else None,
                    voice_context=ctx if source == 'voice' else None)
            self.assertNotIn('compose_card', offered)
            handler.assert_not_called()
            self.assertIsNone(result['card'])

    def test_personal_phone_voice_can_say_the_line_without_overriding_privacy(self):
        turn = app_voice.Turn('test', self.member, 'synthetic', {'id': 'dm'})
        with patch.object(app_voice.Turn, 'check'):
            turn.before_tool('compose_card', self.args)
            self.assertTrue(turn.speech_safe)
            turn.speech_safe = False
            turn.before_tool('compose_card', self.args)
            self.assertFalse(turn.speech_safe)

    def test_refused_card_allows_a_followup_model_answer(self):
        bad = {'header': {'title': '<b>bad</b>'}, 'parts': []}
        replies = [{'tool_calls': [{'name': 'compose_card', 'arguments': {**self.args, 'card': bad}}]},
                   {'message': 'Words instead.'}]
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=replies) as model:
            result = agent_router.process_agent_request('driving this week', source='family',
                                                        acting_member=self.member)
        self.assertEqual(model.call_count, 2)
        self.assertIsNone(result['card'])
        self.assertEqual(result['message'], 'Words instead.')


if __name__ == '__main__':
    unittest.main()
