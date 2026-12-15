"""Pure floor selection, with invented plans and timestamped signals."""
from copy import deepcopy
import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import cleaner_floors as floors


def plan():
    return {'buildings': [{'id': 'b', 'name': 'House', 'levels': [
        {'id': 'low', 'name': 'Downstairs'}, {'id': 'up', 'name': 'Upstairs'}],
        'rooms': [{'id': 'r', 'level': 'low', 'ha_area': 'a'},
                  {'id': 's', 'level': 'up', 'ha_area': 'z'}],
        'items': [{'id': 'first', 'object_kind': 'cleaner_dock', 'robot': 'v', 'host': {'floor': 'r'}},
                  {'id': 'home', 'object_kind': 'cleaner_dock', 'host': {'floor': 'r'}},
                  {'id': 'up', 'object_kind': 'cleaner_dock', 'robot': 'v', 'host': {'ceiling': 's'}},
                  {'id': 'ghost', 'object_kind': 'cleaner_dock', 'robot': 'v', 'level': 'other', 'state': 'ghost'}]}]}


class Floors(unittest.TestCase):
    def setUp(self):
        self.plan = plan()
        self.robot = {'id': 'v', 'dock': 'home'}
        self.docks = floors.robot_docks(self.plan, self.robot)
        self.maps = {'home': {'pmapA'}, 'up': {'pmapB'}}
        self.old, self.pick, self.new = [f'2026-12-15T{h}:00:00Z' for h in ('10', '11', '12')]

    def test_docks_home_wins_labels_and_buildings(self):
        self.assertEqual([d['dock'] for d in self.docks], ['home', 'up'])
        self.assertEqual([d['label'] for d in self.docks], ['Downstairs', 'Upstairs'])
        self.assertTrue(self.docks[0]['home'])
        self.plan['buildings'].append({'id': 'c', 'name': 'Annex', 'levels': [{'id': 'one'}],
            'items': [{'id': 'annex', 'object_kind': 'cleaner_dock', 'robot': 'v', 'level': 'one'}]})
        docks = floors.robot_docks(self.plan, self.robot)
        self.assertEqual([d['label'] for d in docks], ['House · Downstairs', 'House · Upstairs', 'Annex · Level 1'])
        self.robot['dock'] = None
        self.assertEqual(floors.robot_docks(self.plan, self.robot)[0]['dock'], 'first')

    def test_site_label_and_missing_reference_ids(self):
        self.plan['site'] = {'furniture': [{'id': 'outside', 'object_kind': 'cleaner_dock', 'robot': 'v'},
                                         {'object_kind': 'cleaner_dock'}]}
        self.plan['buildings'][0]['items'].append({'object_kind': 'cleaner_dock', 'robot': 'v'})
        docks = floors.robot_docks(self.plan, self.robot)
        self.assertEqual(docks[-1]['label'], 'Outside')
        self.assertEqual(docks[0]['label'], 'House \u00b7 Downstairs')
        self.assertEqual(floors.robot_docks(self.plan, {}), [])
        self.assertEqual(floors.robot_docks(self.plan, {'id': '', 'dock': ''}), [])

    def test_maps_formats_generic_and_last_underscore(self):
        maps = floors.dock_maps(self.plan, self.docks,
            {'a': ['rid_pmapA/7', 'map_with_under_8', 'rid_9'], 'z': ['rid_10', 'plain']}, lambda area: area)
        self.assertEqual(maps, {'home': {'pmapA', 'map_with_under'}, 'up': None})
        self.assertEqual(floors.dock_maps(self.plan, self.docks, {}, lambda area: area), {'home': None, 'up': None})

    def test_order_memory_unknown_and_only(self):
        memory = {}
        signals = {'room': ('up', self.new), 'map': ('pmapA', self.new), 'position': ('pmapA', self.new)}
        self.assertEqual(floors.resolve_floor(self.docks, self.maps, signals, memory),
                         {'dock': 'up', 'by': 'room', 'since': self.new})
        self.assertEqual(memory, {'dock': 'up', 'at': self.new, 'by': 'seen'})
        signals.pop('room')
        self.assertEqual(floors.resolve_floor(self.docks, self.maps, signals, memory)['by'], 'map')
        signals['map'] = ('unknown', self.new)
        self.assertEqual(floors.resolve_floor(self.docks, self.maps, signals, memory)['by'], 'position')
        self.assertEqual(floors.resolve_floor(self.docks, self.maps, {}, memory)['by'], 'remembered')
        self.assertEqual(floors.resolve_floor(self.docks, self.maps, {}, {}), {'dock': 'home', 'by': 'home', 'since': None})
        self.assertEqual(floors.resolve_floor(self.docks[1:], self.maps, signals, {})['by'], 'only')
        self.assertIsNone(floors.resolve_floor([], {}, {}, {}))

    def test_pick_beats_old_signals_and_new_signal_changes_arrival(self):
        memory = {'dock': 'up', 'at': self.pick, 'by': 'picked'}
        signals = {'room': ('home', self.old), 'map': ('pmapA', self.old), 'position': ('pmapA', self.old)}
        self.assertEqual(floors.resolve_floor(self.docks, self.maps, signals, memory),
                         {'dock': 'up', 'by': 'picked', 'since': self.pick})
        signals['position'] = ('pmapA', self.new)
        self.assertEqual(floors.resolve_floor(self.docks, self.maps, signals, memory)['dock'], 'home')
        self.assertEqual(memory, {'dock': 'home', 'at': self.new, 'by': 'seen'})
        floors.resolve_floor(self.docks, self.maps, {'room': ('home', '2026-12-15T13:00:00Z')}, memory)
        self.assertEqual(memory['at'], self.new, 'same floor retains arrival time')
        stale = deepcopy(memory); stale['dock'] = 'deleted'
        self.assertEqual(floors.resolve_floor(self.docks, self.maps, {}, stale)['by'], 'home')


if __name__ == '__main__': unittest.main()
