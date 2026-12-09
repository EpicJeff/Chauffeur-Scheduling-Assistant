"""Run the real router with a stubbed model and invented read results."""
import unittest
from unittest.mock import patch
from harness import check  # noqa: F401
from services import agent_router as router, agent_tools_v2 as tools, storage


class AttachedCardTests(unittest.TestCase):
    def setUp(self):
        storage.members_table.truncate()
        storage.add_member({'id': 'card-reader', 'name': 'Test adult', 'role': 'adult'})
        self.actor = storage.get_member('card-reader')
        self.event = {'id': 'event-one', 'title': 'Swimming', 'start': '2026-12-10T17:00:00',
                      'end': '2026-12-10T18:00:00', 'location': 'Pool'}
        p = patch.object(storage, 'get_cached_schedule', return_value={'events': [self.event]})
        p.start(); self.addCleanup(p.stop)

    def run_read(self, result, *, name='get_calendar_events', source='family', at_panel=False, actor=None, calls=None):
        replies = [{'tool_calls': calls or [{'name': name, 'arguments': {'start_date': '2026-12-10', 'end_date': '2026-12-10'}}]},
                   {'message': 'Here is the answer.'}]
        handler = {'get_calendar_events': 'get_calendar_events', 'get_drive_digest': 'get_drive_digest',
                   'get_tonights_plate': 'get_tonights_plate', 'suggest_dinner': 'suggest_dinner', 'board_view': 'board_view'}[name]
        with patch.object(router, 'call_gemma_with_fallback', side_effect=replies), \
                patch.object(tools, handler, return_value=result), \
                patch.object(router, handler, return_value=result, create=True):
            return router.process_agent_request('Tell me about this.', source=source,
                acting_member=actor or self.actor, at_panel=at_panel)

    def test_single_event_attaches_multiple_or_none_do_not(self):
        for name in ('get_calendar_events', 'get_drive_digest'):
            answer = self.run_read({'status': 'success', 'events': [self.event]}, name=name)
            self.assertEqual(answer['card']['parts'][0]['data']['title'], 'Swimming')
        for events in ([], [self.event, {**self.event, 'id': 'two'}]):
            self.assertIsNone(self.run_read({'status': 'success', 'events': events})['card'])

    def test_several_read_calls_do_not_attach(self):
        calls = [{'name': 'get_calendar_events', 'arguments': {'start_date': d, 'end_date': d}}
                 for d in ('2026-12-10', '2026-12-11')]
        self.assertIsNone(self.run_read({'status': 'success', 'events': [self.event]}, calls=calls)['card'])

    def test_hidden_event_voice_panel_child_and_failure_do_not_attach(self):
        result = {'status': 'success', 'events': [self.event]}
        with patch.object(storage, 'get_cached_schedule', return_value={'events': []}):
            self.assertIsNone(self.run_read(result)['card'])
        self.assertIsNone(self.run_read(result, at_panel=True)['card'])
        self.assertIsNone(self.run_read(result, actor={'id': 'kid', 'role': 'child'})['card'])
        self.assertIsNone(self.run_read({'status': 'error', 'events': [self.event]})['card'])

    def test_plate_uses_meal_card_suggestion_uses_dish(self):
        from services import meals
        storage.dishes_table.truncate()
        storage.dishes_table.insert({'id': 'soup', 'name': 'Soup', 'finish_mins': 10})
        result = {'status': 'success', 'date': '2026-12-10', 'dishes': [storage.get_dish('soup')]}
        answer = self.run_read(result, name='get_tonights_plate')
        self.assertEqual(answer['card']['card'], 'meal')
        self.assertEqual(answer['card']['params'], {'date': '2026-12-10'})
        with patch.object(meals, 'showing_plate', return_value={'dishes': []}):
            answer = self.run_read(result, name='suggest_dinner')
        self.assertEqual(answer['card']['parts'][0]['type'], 'dish')
        with patch.object(meals, 'showing_plate', return_value=result):
            self.assertEqual(self.run_read(result, name='suggest_dinner')['card']['card'], 'meal')

    def test_suggestion_returns_dish_ids_instead_of_legacy_meal_ids(self):
        from services import meals
        dish = {'id': 'dish-soup', 'name': 'Soup', 'finish_mins': 10}
        fit = {'id': 'legacy-meal', 'name': 'Soup night', 'dishes': [dish], 'finish_mins': 10}
        with patch.object(meals, 'eating_plan', return_value={'cook_window_mins': 30}), \
                patch.object(meals, 'meals_that_fit', return_value={'fits': [fit]}):
            result = tools.suggest_dinner('2026-12-10', acting_member=self.actor)
        self.assertEqual(result['dishes'], [dish])

    def test_board_attaches_only_if_still_visible(self):
        from services import boards
        with patch.object(boards, 'get', return_value={'id': 'b', 'title': 'Ideas', 'project_id': 'p'}), \
                patch.object(boards, 'can_see', return_value=True):
            answer = self.run_read({'status': 'success', 'board_id': 'b'}, name='board_view')
            self.assertEqual(answer['card']['parts'][0]['data']['title'], 'Ideas')
            with patch.object(boards, 'can_see', return_value=False):
                self.assertIsNone(self.run_read({'status': 'success', 'board_id': 'b'}, name='board_view')['card'])

    def test_voice_never_attaches(self):
        from services.voice_identity import VoiceContext
        context = VoiceContext('ha', 'assist_satellite.test', 'request', 'run')
        replies = [{'tool_calls': [{'name': 'get_calendar_events', 'arguments': {
            'start_date': '2026-12-10', 'end_date': '2026-12-10'}}]}, {'message': 'Swimming at five.'}]
        with patch.object(VoiceContext, 'actor', return_value=self.actor), \
                patch.object(router, 'call_gemma_with_fallback', side_effect=replies), \
                patch.object(tools, 'get_calendar_events', return_value={'status': 'success', 'events': [self.event]}):
            answer = router.process_agent_request('When is swimming?', source='voice', voice_context=context)
        self.assertIsNone(answer['card'])

    def test_dm_posts_attached_card(self):
        import main
        channel = {'id': 'answer-dm', 'kind': 'dm', 'member_ids': [self.actor['id'], 'argyle']}
        replies = [{'tool_calls': [{'name': 'get_calendar_events', 'arguments': {
            'start_date': '2026-12-10', 'end_date': '2026-12-10'}}]}, {'message': 'Swimming at five.'}]
        with patch.object(router, 'call_gemma_with_fallback', side_effect=replies), \
                patch.object(router, 'get_calendar_events', return_value={'status': 'success', 'events': [self.event]}), \
                patch.object(storage, 'get_channel_messages', return_value=[]), \
                patch.object(tools, '_post_chat_message') as post:
            main._run_argyle_mention(channel, self.actor, 'When is swimming?')
        self.assertEqual(post.call_args.kwargs['card']['parts'][0]['data']['title'], 'Swimming')

    def test_route_has_resolved_card_free_text_does_not(self):
        result = tools.handle_open_on_phone({'kind': 'route', 'target': 'event-one'}, actor=self.actor)
        self.assertEqual(result['card']['parts'][0]['type'], 'place')
        self.assertEqual(result['card']['parts'][0]['data']['address'], 'Pool')
        self.assertEqual(result['card']['header']['line'], 'Thursday 5:00 PM')
        self.assertNotIn('card', tools.handle_open_on_phone({'kind': 'route', 'target': '10 Main Street'}, actor=self.actor))
        replies = [{'tool_calls': [{'name': 'open_on_phone', 'arguments': {'kind': 'route', 'target': 'event-one'}}]}]
        with patch.object(router, 'call_gemma_with_fallback', side_effect=replies):
            answer = router.process_agent_request('Directions please.', source='family', acting_member=self.actor)
        self.assertEqual(answer['card']['parts'][0]['data']['title'], 'Swimming')
        self.assertEqual(answer['device_action']['kind'], 'route')


if __name__ == '__main__':
    unittest.main()
