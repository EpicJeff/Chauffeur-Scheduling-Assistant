"""Server-authored reactions: tool rules and the real reply/message path."""
import json
import unittest
from unittest.mock import patch
from harness import check
from services.argyle_outcome import outcome


def results(name, result, **args):
    return {name + ':' + json.dumps(args): result}


class OutcomeTests(unittest.TestCase):
    def test_missing_status_and_unchanged_are_not_actions(self):
        self.assertIsNone(outcome({}, results('award_pet_xp', {'message': 'Unsettled'}), False))
        self.assertIsNone(outcome({}, results('award_pet_xp', {'error': 'Unsettled'}), False))
        self.assertIsNone(outcome({}, results('clear_leftovers', {'status': 'success', 'changed': False}), False))
        self.assertEqual(outcome({}, results('clear_leftovers', {'status': 'success', 'changed': True}), False), 'done')

    def test_pet_xp_statuses(self):
        from services import agent_tools_v2 as tools, storage
        with patch.object(tools, '_critters_off', return_value=False), \
             patch.object(tools, '_find_member_fuzzy', return_value=None):
            self.assertEqual(tools.award_pet_xp('Test', 5)['status'], 'error')
        with patch.object(tools, '_critters_off', return_value=False), \
             patch.object(tools, '_find_member_fuzzy', return_value={'id': 'test', 'name': 'Test'}), \
             patch.object(storage, 'adjust_pet_xp', return_value={'error': 'Failed'}):
            self.assertEqual(tools.award_pet_xp('Test', 5)['status'], 'error')
        with patch.object(tools, '_critters_off', return_value=False), \
             patch.object(tools, '_find_member_fuzzy', return_value={'id': 'test', 'name': 'Test'}), \
             patch.object(storage, 'adjust_pet_xp', return_value={'level': 2, 'balance': 10}):
            self.assertEqual(tools.award_pet_xp('Test', 5)['status'], 'success')

    def test_plain_no_change_returns(self):
        from services import agent_tools_v2 as tools, storage, meals
        with patch.object(storage, 'clear_leftovers', return_value=0):
            self.assertIs(tools.clear_leftovers()['changed'], False)
        with patch.object(meals, 'plan_window', return_value={'start': '2026-12-27', 'days': 7}), \
             patch.object(meals, 'approve_week', return_value={'day_count': 0}):
            self.assertIs(tools.approve_week_dinners()['changed'], False)
        with patch.object(storage, 'get_errand_by_id', return_value={'id': 'test', 'doc_id': 1, 'title': 'Test'}):
            self.assertIs(tools.handle_update_errand({'errand_id': 'test'})['changed'], False)

    def test_other_plain_no_change_returns(self):
        from services import agent_tools_v2 as tools, storage, meals
        with patch.object(tools, '_find_child_member', return_value=({'id': 'test', 'name': 'Test'}, None)), \
             patch.object(storage, 'get_points_balance', return_value=5):
            self.assertIs(tools.adjust_points('Test', delta=0)['changed'], False)
        with patch.object(storage, 'get_all_chores', return_value=[{'id': 'test', 'title': 'Test', 'state': 'open'}]):
            self.assertIs(tools.reopen_chore('Test')['changed'], False)
        with patch.object(storage, 'find_meal_by_name', return_value={'id': 'test', 'name': 'Test'}):
            self.assertIs(tools.add_meal_to_repertoire('Test')['changed'], False)
        with patch.object(storage, 'find_dish_by_name', return_value={'id': 'test', 'name': 'Test'}), \
             patch.object(meals, 'clear_pairing', return_value={'removed': 0}), \
             patch.object(meals, 'remove_prep_step', return_value={'removed': 0}), \
             patch.object(meals, 'remove_from_plate', return_value={'unchanged': True}):
            self.assertIs(tools.unpair_dishes('Test')['changed'], False)
            self.assertIs(tools.clear_dish_prep('Test')['changed'], False)
            self.assertIs(tools.change_tonights_plate('Test', action='remove')['changed'], False)
        with patch.object(meals, 'add_dishes_from_text', return_value={'added': []}):
            self.assertIs(tools.add_dishes('Test')['changed'], False)

    def test_delegated_no_change_returns(self):
        from services import agent_tools_v2 as tools, storage, cancellations, projects, argyle_memory
        with patch.object(cancellations, '_event_date', return_value='2026-12-27'), \
             patch.object(cancellations, 'candidate_google_ids', return_value=['test']), \
             patch.object(storage, 'get_event_cancellation', return_value={'id': 'test'}):
            self.assertIs(cancellations.cancel_occurrence({'title': 'Test'})['changed'], False)
        parent = {'id': 'test', 'role': 'parent'}
        with patch.object(argyle_memory, 'list_memories', return_value=[{'kind': 'preference', 'text': 'Test', 'phrase': ''}]):
            self.assertIs(argyle_memory.remember(text='Test', kind='preference', acting_member=parent)['changed'], False)
        with patch.object(storage, 'get_project', return_value={'steps': [{'id': 'step', 'state': 'done'}]}), \
             patch.object(projects, 'can_act', return_value=True):
            self.assertIs(projects.set_step_state('test', 'step', 'done', parent)['changed'], False)
        from services import subjects
        with patch.object(storage, 'get_project', return_value={'pieces': [{'kind': 'event', 'id': 'event'}]}), \
             patch.object(projects, 'can_act', return_value=True), \
             patch.object(subjects, 'load', return_value={'id': 'event'}), \
             patch.object(subjects, 'visible', return_value=True):
            self.assertIs(projects.add_piece('test', 'event', 'event', parent)['changed'], False)


    def test_rules(self):
        self.assertIsNone(outcome({}, {}, False))
        self.assertEqual(outcome({'status': 'error'}, {}, False), 'couldnt')
        self.assertEqual(outcome({}, {}, True), 'couldnt')
        for tool in ('get_days', 'propose_family_action', 'show_card', 'open_on_phone', 'unknown', 'start_ask'):
            self.assertIsNone(outcome({}, results(tool, {'status': 'success'}), False), tool)
        for status in ('error', 'refused'):
            self.assertEqual(outcome({}, results('create_list', {'status': status}), False), 'couldnt')
        self.assertEqual(outcome({'needs_clarification': True}, results('create_list', {'status': 'success'}), False), 'done')
        self.assertIsNone(outcome({}, results('fun', {'status': 'success'}, action='plan'), False))
        self.assertEqual(outcome({}, results('fun', {'status': 'success'}, action='save'), False), 'done')
        mixed = {**results('create_list', {'status': 'error'}), **results('claim_chore', {'status': 'success'})}
        self.assertEqual(outcome({}, mixed, False), 'done')
        self.assertIsNone(outcome({}, results('create_list', {'status': 'pending'}), False))
        self.assertIsNone(outcome({}, {**results('create_list', {'status': 'pending'}),
                                     **results('claim_chore', {'status': 'error'})}, False))
        self.assertIsNone(outcome({'status': 'stopped'}, {}, True))
        self.assertIsNone(outcome({'needs_clarification': True}, results('create_list', {'status': 'refused'}), False))

    def test_router_and_message(self):
        from services import agent_router, agent_tools_v2, storage, ha_api
        from main import _run_argyle_mention, SendMessageRequest, get_messages
        parent = {'id': 'outcome-parent', 'name': 'Test adult', 'role': 'adult'}
        storage.add_member(parent)
        for name, value in {'mode': lambda: 'supervisor', 'get_states': lambda **kw: [],
                            'get_entity_registry': lambda **kw: [], 'get_area_map': lambda **kw: [],
                            'get_device_registry': lambda **kw: [], 'get_exposed': lambda **kw: {}}.items():
            p = patch.object(ha_api, name, value); p.start(); self.addCleanup(p.stop)
        with patch.object(storage, 'get_settings', return_value={'calendar_ids': []}), \
             patch.object(agent_tools_v2, 'create_list', return_value={'status': 'success'}), \
             patch.object(agent_router, 'call_gemma_with_fallback', side_effect=[
                 {'tool_calls': [{'name': 'create_list', 'arguments': {'name': 'Test list'}}]},
                 {'message': 'Created.'}]):
            reply = agent_router.process_agent_request('Create a list', acting_member=parent)
        self.assertEqual(reply['argyle_outcome'], 'done')
        channel = storage.get_or_create_dm(parent['id'], 'argyle')
        with patch.object(agent_router, 'process_agent_request', return_value=reply):
            _run_argyle_mention(channel, parent, 'Create a list')
        with patch('main._acting_id', return_value=parent['id']):
            rows = get_messages(channel['id'])
        self.assertEqual(rows[-1]['argyle_outcome'], 'done')
        from services.app_voice import Stopped
        for error, expected in ((RuntimeError('test failure'), 'couldnt'), (Stopped('Stopped'), None)):
            with patch.object(agent_router, 'process_agent_request', side_effect=error):
                _run_argyle_mention(channel, parent, 'Test error')
            with patch('main._acting_id', return_value=parent['id']):
                row = get_messages(channel['id'])[-1]
            self.assertEqual(row.get('argyle_outcome'), expected)
            if expected is None:
                self.assertNotIn('argyle_outcome', row)
        req = SendMessageRequest(sender_member_id=parent['id'], body='test', argyle_outcome='done')
        self.assertNotIn('argyle_outcome', req.model_dump())


if __name__ == '__main__':
    unittest.main()
