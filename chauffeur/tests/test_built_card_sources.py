"""Every keepable source exposes documented data from real adapters, offline."""
import datetime
import unittest
from unittest.mock import patch
from harness import check
import main
from models.schemas import Dish
from services import agent_tools_v2 as tools, built_cards, ha_api, library, storage


class SourceShapeTests(unittest.TestCase):
    def test_places_default_to_home_and_preserve_explicit_location(self):
        from services import maps
        for args, home, expected in (
                ({'query': 'pizza'}, 'Invented home', 'Invented home'),
                ({'query': 'pizza', 'proximity_location': ''}, 'Invented home', 'Invented home'),
                ({'query': 'pizza', 'proximity_location': 'Invented stop'}, 'Invented home', 'Invented stop'),
                ({'query': 'pizza'}, None, None)):
            with self.subTest(args=args, home=home), \
                    patch.object(maps, 'get_home_location', return_value=home) as get_home, \
                    patch.object(maps, 'search_places', return_value=[{'name': 'Invented Pizza'}]) as search:
                result = tools.handle_search_places(args)
                self.assertEqual(result['status'], 'success')
                search.assert_called_once_with('pizza', expected)
                if args.get('proximity_location'):
                    get_home.assert_not_called()

    def setUp(self):
        for name, table in vars(storage).items():
            if name.endswith('_table'):
                table.truncate()
        self.day = datetime.date.today().isoformat()
        storage.add_member({'id': 'm_robin', 'name': 'Robin', 'role': 'parent', 'driver_id': 'd_robin'})
        storage.add_member({'id': 'm_kit', 'name': 'Kit', 'role': 'child'})
        storage.drivers_table.insert({'id': 'd_robin', 'name': 'Robin'})
        self.actor = storage.get_member('m_robin')
        settings = {'calendar_ids': ['primary'], 'home_location': 'Invented home'}
        p = patch.object(storage, 'get_settings', return_value=settings)
        p.start(); self.addCleanup(p.stop)
        # Seed the cached schedule, not the adapter's result.
        storage.set_cached_schedule({'events': [{
            'id': 'ev_robin', 'title': 'Invented visit', 'location': 'Invented park',
            'start': self.day + 'T16:00:00', 'end': self.day + 'T17:00:00',
            'calendar_ids': ['primary']}], 'assignments': {'ev_robin': 'd_robin'}})
        storage.add_household_task({'id': 'task_robin', 'title': 'Water fern',
                                    'assigned_to': 'm_robin', 'status': 'open', 'due_date': self.day})
        storage.add_household_task({'id': 'task_done_robin', 'title': 'Sweep porch',
                                    'assigned_to': 'm_robin', 'status': 'open'})
        storage.complete_household_task('task_done_robin', True, 'm_robin')
        storage.add_chore({'id': 'chore_robin', 'title': 'Sweep steps', 'state': 'open'})
        storage.add_shopping_list({'id': 'list_robin', 'name': 'Invented groceries', 'member_ids': []})
        storage.add_shopping_item({'id': 'item_robin', 'list_id': 'list_robin', 'name': 'Oats', 'checked': False})
        storage.adjust_points('m_kit', 7, 'Invented seed')
        storage.add_reward({'id': 'goal_robin', 'title': 'Game afternoon', 'cost': 20, 'pooled': True})
        storage.add_routine({'id': 'routine_robin', 'member_id': 'm_kit', 'title': 'Brush teeth', 'days_of_week': []})
        dish = Dish(id='dish_robin', name='Invented soup', type='meal').model_dump()
        storage.add_dish(dish)
        storage.save_plate({'date': self.day, 'items': [{'dish_id': dish['id']}], 'edited': True})
        curriculum = library.from_curated('Invented practice', {}, {'phases': [
            {'name': 'Begin', 'weeks': 1, 'units': [{'title': 'Try', 'sessions': 1}]}]}, 'm_robin')
        storage.add_library_program(curriculum)

    def test_all_fourteen_real_sources_and_documentation(self):
        self.assertEqual(set(built_cards.SOURCE_TOOLS), set(built_cards.SOURCE_SHAPES))
        cases = {
            'get_calendar_events': ({'start_date': self.day, 'end_date': self.day}, 'events', ('id', 'title', 'start', 'end')),
            'get_drive_digest': ({'target_date': self.day}, 'drivers', ('id', 'member_id', 'name', 'legs')),
            'get_household_tasks': ({}, 'tasks', ('id', 'title', 'assignee_id', 'due', 'done')),
            'get_household_load': ({}, 'household', ('member_id', 'name', 'tasks', 'drives', 'total')),
            'list_chores': ({}, 'chores', ('id', 'title', 'assignee_id', 'due', 'done', 'state')),
            'get_shopping_list_items': ({'list_name': 'Invented groceries'}, 'items', ('id', 'name', 'list', 'checked')),
            'get_point_balances': ({}, 'balances', ('member_id', 'name', 'balance')),
            'get_family_goals': ({}, 'goals', ('id', 'title', 'pool')),
            'get_routine_status': ({'member_name': 'Kit', 'target_date': self.day}, 'items', ('id', 'title', 'checked')),
            'get_eating_plan': ({'target_date': self.day}, 'plan', ('date', 'people', 'cook_window_mins', 'nobody_can_eat')),
            'get_tonights_plate': ({'target_date': self.day}, 'dishes', ('id', 'name')),
            'get_week_dinners': ({}, 'days', ('date', 'weekday', 'dishes', 'pinned')),
            'get_weather': ({}, 'days', ('date', 'weekday', 'condition', 'high', 'low', 'precipitation')),
            'list_programs': ({}, 'programs', ('id', 'title', 'runners')),
        }
        self.assertEqual(set(cases), set(built_cards.SOURCE_TOOLS))
        token = tools._calendar_viewer.set(self.actor)
        self.addCleanup(tools._calendar_viewer.reset, token)
        # Only the HA transport is stubbed. All source handlers and domain builders run.
        with patch.object(ha_api, 'get_weather_forecast', return_value=[{
                'datetime': self.day + 'T12:00:00', 'condition': 'sunny', 'temperature': 70, 'templow': 50}]):
            for tool, (args, key, fields) in cases.items():
                with self.subTest(tool=tool):
                    handler = tools.TOOL_HANDLERS[tool]
                    import inspect
                    result = handler(args, actor=self.actor) if 'actor' in inspect.signature(handler).parameters else handler(args)
                    self.assertEqual(result['status'], 'success', result)
                    self.assertTrue(result[key], result)
                    row = result[key][0] if isinstance(result[key], list) else result[key]
                    self.assertTrue(set(fields) <= set(row), row)
                    self.assertIn(built_cards.SOURCE_SHAPES[tool], built_cards.tool_description())
                    if tool == 'get_drive_digest':
                        self.assertEqual(result['totals'], {'legs': 1, 'miles': None})
                        self.assertEqual(row['member_id'], 'm_robin')
                    if tool == 'get_household_load':
                        self.assertEqual(row['tasks'], 1)
                    if tool == 'get_eating_plan':
                        self.assertTrue(row['people'])
                    if tool == 'get_week_dinners':
                        self.assertTrue(any(day['dishes'] for day in result['days']))
                    if tool == 'get_shopping_list_items':
                        self.assertEqual(row['id'], 'item_robin')
                    if tool == 'list_programs':
                        self.assertNotIn('hidden_on', row['runners'])


if __name__ == '__main__':
    unittest.main()
