"""Unstarted project promises get one corrective model round, with real routing."""
import unittest
from unittest.mock import patch

from harness import check  # noqa: F401
from services import agent_router, agent_tools_v2, ha_api, storage
from services.claim_check import claims_work, did_work

ACTOR = {'id': 'claim-adult', 'name': 'Demo adult', 'role': 'adult'}
CLAIM = "I'll find restaurant options and put them on a board."


class ClaimTests(unittest.TestCase):
    def setUp(self):
        storage.members_table.truncate()
        storage.add_member(dict(ACTOR))
        for name in ('get_states', 'get_entity_registry', 'get_area_map', 'get_device_registry'):
            stub = patch.object(ha_api, name, return_value=[])
            stub.start()
            self.addCleanup(stub.stop)

    def test_claims(self):
        for text in (CLAIM, "I've started your project.", 'The options are READY!',
                     'Your board is ready.', 'Added to your project.', 'They are on the board.',
                     "I'll find restaurants and add them to your project.",
                     'Restaurant options are coming.', "I've put them on a board.",
                     'I am starting a restaurant board.'):
            with self.subTest(text=text):
                self.assertTrue(claims_work(text))

    def test_honest_questions_and_other_text(self):
        for text in ('Want me to start a board?', 'Should I put them on a board?',
                     'Are the options ready?', 'The meeting is on Thursday.',
                     'I can find restaurants. Want me to start a project?',
                     "I haven't started a board.", 'No options are ready yet.', '', None):
            with self.subTest(text=text):
                self.assertFalse(claims_work(text))
        self.assertTrue(claims_work('The board is ready. Want to see it?'))

    def test_did_work(self):
        for name in ('start_project', 'add_to_project', 'add_project_step', 'set_project_state',
                     'set_step_state', 'board_find_more', 'board_keep', 'board_buy', 'board_combine'):
            self.assertTrue(did_work({name + ':{}': {'status': 'success'}}), name)
            for result in ({'status': 'error'}, {'status': 'refused'}, {'status': 'asked'},
                           {'error': 'failed'}, {'status': 'success', 'error': 'failed'}, None):
                self.assertFalse(did_work({name + ':{}': result}), (name, result))
        self.assertFalse(did_work({'get_project:{}': {'status': 'success'},
                                   'show_card:{}': {'status': 'success'}}))
        self.assertFalse(did_work({}))
        self.assertTrue(did_work({'board_find_more:{}': {'status': 'started', 'mission_id': 'demo'}}))
        self.assertFalse(did_work({'start_project:{}': {'status': 'started'}}))

    def route(self, replies, **kwargs):
        with patch.object(agent_router, 'call_gemma_with_fallback', side_effect=replies) as model:
            result = agent_router.process_agent_request('Find restaurants', acting_member=ACTOR, **kwargs)
        return result, model

    def test_claim_retried_with_note(self):
        reply, model = self.route([{'message': CLAIM}, {'message': 'Want me to start a board?'}])
        self.assertEqual(model.call_count, 2)
        self.assertIn('Your reply says work is done or under way', model.call_args.args[2])
        self.assertIn(CLAIM, model.call_args.args[0])
        self.assertEqual(reply['message'], 'Want me to start a board?')

    def test_successful_project_does_not_retry(self):
        with patch.object(agent_tools_v2, 'start_project', return_value={
                'status': 'success', 'project_id': 'demo', 'message': CLAIM}) as start:
            reply, model = self.route([{'tool_calls': [{'name': 'start_project',
                                        'arguments': {'goal': 'Find restaurants'}}]}])
        start.assert_called_once()
        self.assertEqual(model.call_count, 1)
        self.assertEqual(reply['message'], CLAIM)

    def test_retry_can_do_the_work(self):
        with patch.object(agent_tools_v2, 'start_project', return_value={
                'status': 'success', 'project_id': 'demo', 'message': 'Project started.'}) as start:
            reply, model = self.route([{'message': CLAIM}, {'tool_calls': [
                {'name': 'start_project', 'arguments': {'goal': 'Find restaurants'}}]}])
        self.assertEqual(model.call_count, 2)
        start.assert_called_once()
        self.assertEqual(reply['message'], 'Project started.')

    def test_still_claims_logs_and_stops(self):
        with self.assertLogs(agent_router.logger, level='WARNING') as logs:
            reply, model = self.route([{'message': CLAIM}, {'message': CLAIM}])
        self.assertEqual(model.call_count, 2)
        self.assertEqual(reply['message'], CLAIM)
        self.assertIn('[claim-check]', '\n'.join(logs.output))

    def test_propose_only_does_not_retry(self):
        reply, model = self.route([{'message': CLAIM}], propose_only=True)
        self.assertEqual(model.call_count, 1)
        self.assertEqual(reply['message'], CLAIM)

    def test_final_normal_round_still_gets_one_retry(self):
        # Three distinct reads consume the ordinary budget. A later terminal
        # card line still gets its correction, with the existing card retained.
        def read(n):
            return {'tool_calls': [{'name': 'get_project', 'arguments': {'project_id': str(n)}}]}
        with patch.object(agent_tools_v2, 'get_project', return_value={'status': 'success', 'message': CLAIM}):
            reply, model = self.route([read(1), read(2), read(3), {'message': 'Want me to start a board?'}])
        self.assertEqual(model.call_count, 4)
        self.assertEqual(reply['message'], 'Want me to start a board?')

    def test_card_display_is_not_work(self):
        reply, model = self.route([{'tool_calls': [{'name': 'show_card', 'arguments': {
            'card': 'projects', 'line': CLAIM}}]}, {'message': 'Want me to start a board?'}])
        self.assertEqual(model.call_count, 2)
        self.assertEqual(reply['card']['params'], {})
        self.assertEqual(reply['message'], 'Want me to start a board?')


if __name__ == '__main__':
    unittest.main()
