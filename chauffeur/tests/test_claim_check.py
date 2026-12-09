"""Unstarted project promises get one corrective model round, with real routing."""
import unittest
from unittest.mock import patch

from harness import check  # noqa: F401
from services import agent_router, agent_tools_v2, ha_api, storage
from services.claim_check import (
    PROJECT_TOOLS, WORK_TOOLS, claims_new_work, claims_state, claims_work,
    did_work, needs_retry, touched_projects,
)

ACTOR = {'id': 'claim-adult', 'name': 'Demo adult', 'role': 'adult'}
CLAIM = "I'll find restaurant options and put them on a board."
TOOL_SETS = ({}, None, {'show_card:{}': {'status': 'success'}},
             {'board_find_more:{}': {'status': 'started', 'mission_id': 'demo'}},
             *({name + ':{}': result} for name in PROJECT_TOOLS for result in (
                 {'status': 'success'}, {'status': 'error'}, {'status': 'refused'},
                 {'status': 'asked'}, {'error': 'failed'},
                 {'status': 'success', 'error': 'failed'}, None)))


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
                     'I am starting a restaurant board.',
                     'Let me find some options and add them to a board.',
                     "I'll start a project for this.",
                     "I'm going to start a board with restaurant options.",
                     "Sure, I'll search for restaurants and add them to a project.",
                     "I'll pull together some restaurant options for you.",
                     'Restaurant options coming right up!',
                     "I'll find some options and put them on a board.",
                     "No problem, I've started a board for you.",
                     "We've set up a restaurant project.",
                     "We're putting together restaurant options.",
                     "I haven't started the timer, but I've created a board.",
                     "I'll start a board and let you know when options come in.",
                     "I've started a restaurant board, and I'll ping you when it's ready.",
                     "I've started a board for restaurants and I'll let you know once it fills in.",
                     "I'm starting a board now and options will show up when the search finishes.",
                     'Restaurant options are coming when the search finishes.',
                     'Options are on the way once the search wraps up.',
                     'Your board will be ready when the search finishes.',
                     "They'll be on the board when the search is done.",
                     'Ideas coming up once I finish searching.',
                     "I'll put them on a board when I'm done searching."):
            with self.subTest(text=text):
                self.assertTrue(claims_work(text))
                self.assertTrue(needs_retry(text, {}))

    def test_honest_questions_and_other_text(self):
        for text in ('Want me to start a board?', 'Should I put them on a board?',
                     'Are the options ready?', 'The meeting is on Thursday.',
                     'I can find restaurants. Want me to start a project?',
                     "I haven't started a board.", "I haven't started a board yet.",
                     'No options are ready yet.',
                     "I've added the dentist appointment to your calendar for Thursday.",
                     "I've created a reminder for 8 PM.", "I've started the timer.",
                     "I'll find a time and add it to the calendar.",
                     "I'll find the receipt and put it in your email.",
                     'Your chore is on the board for Saturday.',
                     "Noted — and I've added tacos to the repertoire while I'm at it.",
                     'Added the trip to the board.',
                     "I'll never start a board.", 'The options are not ready.',
                     'The project is no longer under way.',
                     'I will put the project on hold.', 'Let me look at your options.',
                     'Your project is ready to start.',
                     "I've set up a reminder for your school project.",
                     "I've started a timer for the project.",
                     "I've set up a meeting with the project team for Thursday.",
                     "I've created an event for the project kickoff on Monday.",
                     "I'll remind you to start the project tomorrow.",
                     'Let me find some dinner ideas.',
                     "I'll put together a shopping list for those ideas.",
                     "I'll find some parking options near the stadium.",
                     'Let me search for flight options.',
                     "I'm searching for parking options.",
                     "I'm finding the fastest route options.",
                     "I'll search for cheaper options at Costco.",
                     "I'll find out whether the options are available.",
                     "I'll find out if the options are available.",
                     "If you want, I'll start a board.",
                     "Once you confirm, I'll start a board.",
                     "I'll start a project once you confirm.",
                     "Say the word and I'll start a project.",
                     'I could put them on a board.',
                     "When you're ready, I'll start a board.",
                     "I'll start a project whenever you're ready.",
                     'I would add them to a board.',
                     "If you want, I'll set up a board.",
                     "If you'd like, I'll set up a restaurant project.",
                     "I'll set up a board once you confirm.",
                     "I'll set up a project whenever you're ready.",
                     "Say the word and I'll set up a board.",
                     "When you're ready, we'll set up a project.",
                     'The project will be started once you confirm.',
                     "I'll start a board for the restaurants when you're ready.",
                     "I'll start a project for your trip once you confirm.",
                     "I'll create a board for date night if you'd like.",
                     "I'll put them on a board if you'd like.",
                     'I can put them on a board.',
                     'I might put them on a board.',
                     "I've started the timer. Your project needs a title.", '', None):
            with self.subTest(text=text):
                self.assertFalse(claims_work(text))
                self.assertFalse(claims_new_work(text))
                self.assertFalse(claims_state(text))
                for results in TOOL_SETS:
                    with self.subTest(results=results):
                        self.assertFalse(needs_retry(text, results))
        self.assertTrue(claims_work('The board is ready. Want to see it?'))

    def test_state_claims_accept_reads(self):
        for text in ('Here are the options on the board.', 'Your board is ready.',
                     'They are on the board.',
                     'The restaurant board is ready for you to look at.',
                     'The project is started.', 'The options are READY!'):
            with self.subTest(text=text):
                self.assertTrue(claims_work(text))
                self.assertTrue(claims_state(text))
                self.assertFalse(claims_new_work(text))
                self.assertTrue(needs_retry(text, {}))
                for name in PROJECT_TOOLS:
                    with self.subTest(name=name):
                        self.assertFalse(needs_retry(text, {name + ':{}': {'status': 'success'}}))
                self.assertTrue(needs_retry(text, {'board_view:{}': {'status': 'error'}}))
                self.assertTrue(needs_retry(text, {'show_card:{}': {'status': 'success'}}))

    def test_new_work_claims_require_writes(self):
        for text in ("I'll find some options and put them on a board.",
                     'Restaurant options coming right up!',
                     'Restaurant options are coming.', 'Ideas on the way.',
                     'Options are under way.', 'Options underway.',
                     "I'll gather some ideas.", "I'm searching for options.",
                     'Let me create a restaurant board.', "I'll launch a project.",
                     "I'll set up a restaurant board.",
                     "I'll start a project for this.",
                     "We've set up a restaurant project.",
                     "I'll put together a board of restaurants.",
                     "I'll search for restaurants near you and put the best on a board.",
                     "I'll add the top to a board.",
                     "I'll put the top restaurants on your board.",
                     "I've put it all on a board.", 'Adding a few options to your project.'):
            with self.subTest(text=text):
                self.assertTrue(claims_new_work(text))
                self.assertTrue(needs_retry(text, {}))
                for name in PROJECT_TOOLS - WORK_TOOLS:
                    with self.subTest(name=name):
                        self.assertTrue(needs_retry(text, {name + ':{}': {'status': 'success'}}))
                for name in WORK_TOOLS:
                    with self.subTest(name=name):
                        self.assertFalse(needs_retry(text, {name + ':{}': {'status': 'success'}}))
                self.assertFalse(needs_retry(text, {
                    'board_find_more:{}': {'status': 'started', 'mission_id': 'demo'}}))
                self.assertTrue(needs_retry(text, {'start_project:{}': {'status': 'error'}}))

    def test_non_board_options_do_not_claim_new_work(self):
        for noun in ('route', 'parking', 'flight', 'dinner', 'meal', 'recipe',
                     'shopping', 'travel', 'seat', 'payment', 'delivery', 'pickup'):
            for phrase in ("I'll find some", "I'm searching for"):
                with self.subTest(noun=noun, phrase=phrase):
                    text = f'{phrase} {noun} options.'
                    self.assertFalse(claims_new_work(text))
                    self.assertFalse(needs_retry(text, {}))

    def test_touched_projects(self):
        for name in PROJECT_TOOLS:
            self.assertTrue(touched_projects({name + ':{}': {'status': 'success'}}), name)
            for result in ({'status': 'error'}, {'status': 'refused'}, {'status': 'asked'},
                           {'error': 'failed'}, {'status': 'success', 'error': 'failed'}, None):
                self.assertFalse(touched_projects({name + ':{}': result}), (name, result))
        self.assertFalse(touched_projects({'show_card:{}': {'status': 'success'}}))
        self.assertFalse(touched_projects({}))
        self.assertFalse(touched_projects(None))
        self.assertTrue(touched_projects({'board_find_more:{}': {'status': 'started'}}))
        self.assertFalse(touched_projects({'get_project:{}': {'status': 'started'}}))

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
        self.assertNotIn('Return the answer in message and an empty tool_calls list', model.call_args.args[0])
        self.assertEqual(reply['message'], 'Want me to start a board?')

    def test_successful_project_does_not_retry(self):
        with patch.object(agent_tools_v2, 'start_project', return_value={
                'status': 'success', 'project_id': 'demo', 'message': CLAIM}) as start:
            reply, model = self.route([{'tool_calls': [{'name': 'start_project',
                                        'arguments': {'goal': 'Find restaurants'}}]}])
        start.assert_called_once()
        self.assertEqual(model.call_count, 1)
        self.assertEqual(reply['message'], CLAIM)

    def test_successful_board_read_state_does_not_retry(self):
        line = 'Here are the options on the board.'
        with patch.object(agent_tools_v2, 'board_view', return_value={
                'status': 'success', 'message': 'Raw board details.'}) as read:
            with self.assertNoLogs(agent_router.logger, level='WARNING'):
                reply, model = self.route([{'tool_calls': [
                    {'name': 'board_view', 'arguments': {'board_id': 'demo'}}]},
                    {'message': line}])
        read.assert_called_once()
        self.assertEqual(model.call_count, 2)
        self.assertEqual(reply['message'], line)

    def test_retry_can_do_the_work(self):
        with patch.object(agent_tools_v2, 'start_project', return_value={
                'status': 'success', 'project_id': 'demo', 'message': 'Project started.'}) as start:
            reply, model = self.route([{'message': CLAIM}, {'tool_calls': [
                {'name': 'start_project', 'arguments': {'goal': 'Find restaurants'}}]}])
        self.assertEqual(model.call_count, 2)
        start.assert_called_once()
        self.assertEqual(reply['message'], 'Project started.')

    def test_terminal_meal_confirmation_does_not_retry(self):
        line = "Noted — and I've added tacos to the repertoire while I'm at it."
        with patch.object(agent_tools_v2, 'mark_meal_served', return_value={
                'status': 'success', 'message': line}) as served:
            reply, model = self.route([{'tool_calls': [
                {'name': 'mark_meal_served', 'arguments': {'meal_name': 'tacos'}}]}])
        served.assert_called_once()
        self.assertEqual(model.call_count, 1)
        self.assertEqual(reply['message'], line)

    def test_in_budget_retry_read_gets_concluding_answer(self):
        with patch.object(agent_tools_v2, 'get_project', return_value={
                'status': 'success', 'message': 'Raw project details.'}) as read:
            reply, model = self.route([{'message': CLAIM}, {'tool_calls': [
                {'name': 'get_project', 'arguments': {'project_id': 'demo'}}]},
                {'message': 'Want me to find restaurant options for this project?'}])
        read.assert_called_once()
        self.assertEqual(model.call_count, 3)
        self.assertEqual(reply['message'], 'Want me to find restaurant options for this project?')

    def test_failed_retry_keeps_message_and_card(self):
        initial = {'tool_calls': [{'name': 'show_card', 'arguments': {
            'card': 'projects', 'line': CLAIM}}]}
        for failure in ({'error': '429 overloaded', 'transient': True},
                        {'error': '503 unavailable'}, RuntimeError('service unavailable')):
            with self.subTest(failure=failure):
                with self.assertLogs(agent_router.logger, level='WARNING') as logs:
                    reply, model = self.route([initial, failure])
                self.assertEqual(model.call_count, 2)
                self.assertEqual(reply['status'], 'success')
                self.assertEqual(reply['message'], CLAIM)
                self.assertEqual(reply['card'], {
                    'kind': 'app_card', 'card': 'projects', 'params': {}, 'title': 'Projects'})
                self.assertIn('[claim-check] retry failed, kept original reply', '\n'.join(logs.output))

    def test_out_of_budget_read_retry_keeps_message_and_card(self):
        def read(n):
            return {'name': 'get_project', 'arguments': {'project_id': str(n)}}

        initial_card = {'name': 'show_card', 'arguments': {'card': 'projects', 'line': CLAIM}}
        replacement = {'name': 'show_card', 'arguments': {'card': 'day', 'line': 'Here is today.'}}
        for terminal in (False, True):
            with self.subTest(terminal=terminal):
                retry_calls = [read(4)] + ([replacement] if terminal else [])
                with patch.object(agent_tools_v2, 'get_project', return_value={
                        'status': 'success', 'message': 'Raw project details.'}) as lookup:
                    reply, model = self.route([
                        {'tool_calls': [read(1)]}, {'tool_calls': [read(2)]},
                        {'tool_calls': [read(3), initial_card]}, {'tool_calls': retry_calls}])
                self.assertEqual(model.call_count, 4)
                self.assertEqual(lookup.call_count, 4)
                self.assertEqual(reply['message'], 'Here is today.' if terminal else CLAIM)
                self.assertEqual(reply['card'], {
                    'kind': 'app_card', 'card': 'day' if terminal else 'projects',
                    'params': {'date': 'today'} if terminal else {},
                    'title': 'Your day' if terminal else 'Projects'})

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
