from harness import check
import unittest
from unittest.mock import patch
from argyle_look_helpers import LookFixture
from services import agent_tools_v2 as tools, argyle_look as looks, storage

class ToolTests(LookFixture, unittest.TestCase):

    def test_invalid_and_unchanged_sets_keep_inheritance(self):
        from test_argyle_style_tool import voice
        from services import voice_tools
        actor = storage.get_member('look-test')
        for via_voice in (False, True):
            for changes in ({'eye_color': '#123456'}, {'eye_color': '#123456', 'hat': 'beanie'}, {}):
                with self.subTest(voice=via_voice, changes=changes), patch.object(voice_tools, 'record_action'):
                    args = dict(action='set', **changes)
                    result = (voice_tools.dispatch('look', args, voice('named', actor, recognised=True))
                              if via_voice else tools.execute_tool('look', args, actor=actor))
                    self.assertEqual(result['status'], 'error' if changes else 'success')
                    self.assertIsNone(looks.own(storage.get_member('look-test')))

    def test_voice_and_check(self):
        from test_argyle_style_tool import voice
        from services import voice_tools, argyle_check
        actor = storage.get_member('look-test')
        with patch.object(voice_tools, 'record_action'):
            self.assertEqual(voice_tools.dispatch('look', {'action': 'set', 'hat': 'beanie'}, voice('named', actor, recognised=True))['status'], 'success')
            self.assertNotEqual(voice_tools.dispatch('look', {'action': 'set', 'hat': 'cap'}, voice('unknown'))['status'], 'success')
        self.assertTrue(argyle_check.allows_tool('look', {'action': 'show'}))
        self.assertFalse(argyle_check.allows_tool('look', {'action': 'set'}))

    def test_signed_out_refused(self):
        self.assertEqual(tools.look(acting_member=None)['status'], 'error')

    def test_merge_keeps_other_parts(self):
        actor = storage.get_member('look-test')
        tools.look(action='set', hat='beanie', acting_member=actor)
        tools.look(action='set', iris='Green', acting_member=actor)
        self.assertEqual(looks.own(storage.get_member('look-test'))['hat']['id'], 'beanie')

    def test_recolour_worn_hat(self):
        actor = storage.get_member('look-test')
        tools.look(action='set', hat='beanie', acting_member=actor)
        self.assertEqual(tools.look(action='set', hat_color='#123456', acting_member=actor)['status'], 'success')
        self.assertEqual(looks.own(storage.get_member('look-test'))['hat']['color'], '#123456')

    def test_bad_value_saves_nothing(self):
        actor = storage.get_member('look-test')
        before = looks.own(actor)
        self.assertEqual(tools.look(action='set', hat='beanie', eyes='wrong', acting_member=actor)['status'], 'error')
        self.assertEqual(looks.own(storage.get_member('look-test')), before)

    def test_none_removes_part(self):
        actor = storage.get_member('look-test')
        tools.look(action='set', hat='beanie', acting_member=actor)
        tools.look(action='set', hat='none', acting_member=actor)
        self.assertIsNone(looks.own(storage.get_member('look-test'))['hat'])

    def test_recolour_without_part_refused(self):
        actor = storage.get_member('look-test')
        self.assertEqual(tools.look(action='set', hat_color='#123456', acting_member=actor)['status'], 'error')
        self.assertIsNone(looks.own(storage.get_member('look-test')))

    def test_show_includes_current_key(self):
        actor = storage.get_member('look-test')
        self.assertEqual(tools.look(acting_member=actor)['look_key'], looks.key(looks.for_member(actor)))

    def test_schema_uses_catalogue(self):
        for field in looks.GROUPS:
            self.assertEqual(looks.schema()['parameters']['properties'][field]['enum'], list(looks.choices(field)) + (['none'] if field in looks.PARTS else []))

    def test_set_and_reset_use_short_messages(self):
        actor = storage.get_member('look-test')
        self.assertEqual(tools.look(action='set', hat='beanie', acting_member=actor)['message'], 'Your Argyle now wears a beanie.')
        self.assertEqual(tools.look(action='set', iris='Green', acting_member=actor)['message'], "Your Argyle's eyes are now green.")
        self.assertEqual(tools.look(action='reset', acting_member=actor)['message'], "Your Argyle is back to the household's look.")

    def test_set_messages_read_naturally(self):
        actor = storage.get_member('look-test')
        for changes, said in (({'hat': 'headphones'}, 'Your Argyle now wears headphones.'),
                              ({'glasses': 'round'}, 'Your Argyle now wears round glasses.'),
                              ({'glasses_color': 'Honey'}, "Your Argyle's glasses are now honey."),
                              ({'hat': 'none'}, 'Your Argyle has taken off its hat.')):
            with self.subTest(changes=changes):
                self.assertEqual(tools.look(action='set', acting_member=actor, **changes)['message'], said)
        self.assertEqual(tools.look(action='set', scope='household', hat='crown', acting_member=actor)['message'],
                         'The household Argyle now wears a crown.')
        self.assertIn('style', tools.style(action='wrong', acting_member=actor)['message'])

    def test_household_requires_parent(self):
        actor = storage.get_member('look-test')
        actor['role'] = 'child'
        self.assertEqual(tools.look(action='set', scope='household', hat='beanie', acting_member=actor)['status'], 'error')
        self.assertIsNone(looks.household())
        actor['role'] = 'parent'
        self.assertEqual(tools.look(action='set', scope='household', hat='beanie', acting_member=actor)['status'], 'success')

    def test_check_payload_scores_recorded_arguments(self):
        from services import argyle_check, agent_router
        from tools import argyle_live
        actor = storage.get_member('look-test')

        def process(*args, **kwargs):
            arguments = {'action': 'show'}
            result = tools.look(acting_member=actor, **arguments)
            argyle_check.active.get().record('look', arguments, True, result)
            return result
        with patch.object(agent_router, 'process_agent_request', side_effect=process):
            payload = argyle_check.run_check('What are you wearing?', actor)
        self.assertEqual(payload['tools'][0]['args'], {'action': 'show'})
        self.assertEqual(argyle_live.score(payload, {'tool': 'look', 'action': 'show'}), ('pass', ''))
        self.assertEqual(argyle_live.score(payload, {'tool': 'look', 'action': 'set'})[0], 'fail')

    def test_chat_router_changes_the_look(self):
        # Through the real chat router, with only the model call stubbed: it adds context arguments of its own.
        from services import agent_router

        def chat(args, source):
            storage.update_member('look-test', {'argyle_look': None})
            self.settings.pop('argyle_look', None)
            turns = [{'message': '', 'tool_calls': [{'name': 'look', 'arguments': args}]}]
            with patch.object(agent_router, 'call_gemma_with_fallback',
                              side_effect=lambda *a, **k: turns.pop(0) if turns else {'message': 'ok', 'tool_calls': []}):
                agent_router.process_agent_request('change your look', acting_member=storage.get_member('look-test'),
                                                   source=source, focus_key='conv:1')
            return looks.own(storage.get_member('look-test')), looks.household()

        for source in ('admin', 'family', 'pwa'):
            with self.subTest(source=source):
                own, household = chat({'action': 'set', 'hat': 'beanie'}, source)
                self.assertEqual(own['hat']['id'], 'beanie')
                self.assertIsNone(household)
                own, household = chat({'action': 'set', 'scope': 'household', 'hat': 'crown'}, source)
                self.assertIsNone(own)
                self.assertEqual(household['hat']['id'], 'crown')
                for args in ({'action': 'set', 'eye_color': '#123456'}, {'action': 'set'}):
                    self.assertEqual(chat(args, source), (None, None))

if __name__ == '__main__':
    unittest.main()
