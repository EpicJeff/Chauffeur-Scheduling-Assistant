"""Cleaner field rules execute through editor saves and both normalizers."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='twin_cleaner_objects_')
os.environ.pop('HA_BASE_URL', None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import twin_edit, twin_model, twin_objects, twin_plan, twin_store, storage


class CleanerObjects(unittest.TestCase):
    def setUp(self):
        p = patch.object(twin_store, 'DATA_DIR', tempfile.mkdtemp(prefix='cleaner_object_rounds_'))
        p.start(); self.addCleanup(p.stop)
        storage.patch_settings({'house_twin': {}})
        plan = json.loads((Path(__file__).parent / 'fixtures/twin_poolhouse.plan.json').read_text())
        twin_store.push_round(twin_plan.normalize(plan)[0], 'build')
        self.building = twin_store.current_model()['buildings'][0]
        self.room = self.building['rooms'][0]['id']
        self.robot = 'robot-' + self._testMethodName
        self.dock = 'dock-' + self._testMethodName
        for identity, kind in [('dock', 'cleaner_dock'), ('robot', 'robot_vacuum'), ('mop', 'robot_mop')]:
            twin_edit.save(dict(op='add_item', building=self.building['id'], id=identity + '-' + self._testMethodName,
                               object_kind=kind, asset='builtin-' + kind.replace('_', '-'),
                               host={'floor': self.room, 'u': .5, 'v': .5}), 'test-parent')

    def piece(self, model=None):
        return next(p for p in (model or twin_store.current_model())['buildings'][0]['items'] if p['id'] == self.robot)

    def test_map_pin_clear_auto_and_validation(self):
        self.assertIsNone(twin_objects.defaults(self.piece())['map_rotation_deg'])
        self.assertIsNone(twin_objects.defaults(self.piece())['map_mirror'])
        for value in (True, False, None):
            twin_edit.save(dict(op='set_object', building=self.building['id'], id=self.robot,
                                properties={'map_rotation_deg': 37, 'map_mirror': value}), 'test-parent')
            twin_edit.save(dict(op='pin_cleaner_map', id=self.robot, x=1, y=2), 'test-parent')
            self.assertEqual(self.piece()['map_rotation_deg'], 37)
            self.assertIs(self.piece()['map_mirror'], value)
        twin_edit.save(dict(op='set_object', building=self.building['id'], id=self.robot, properties={'map_mirror': True}), 'test-parent')
        twin_edit.save(dict(op='clear_cleaner_map', id=self.robot), 'test-parent')
        self.assertIsNone(self.piece()['map_rotation_deg'])
        self.assertIsNone(self.piece()['map_mirror'])
        for value in (0, 1, 'false', [], {}):
            with self.assertRaises(ValueError):
                twin_edit.save(dict(op='set_object', building=self.building['id'], id=self.robot, properties={'map_mirror': value}), 'test-parent')
        for kind in ('pin_cleaner_map', 'clear_cleaner_map'):
            twin_edit.save(dict(op=kind, id=self.robot, x=1.5, y=-2), 'test-parent')
            self.assertEqual(self.piece()['map_anchor'], {'x': 1.5, 'y': -2} if kind.startswith('pin') else None)
            self.assertTrue(self.piece()['src']['person'])
        twin_edit.save(dict(op='pin_cleaner_map', id=self.robot, x=0, y=0), 'test-parent')
        twin_edit.save(dict(op='pin_cleaner_map', id=self.robot, x=9, y=9, auto=True), 'test-parent')
        self.assertEqual(self.piece()['map_anchor'], {'x': 0, 'y': 0})
        for x in (None, True, '1', float('nan'), float('inf')):
            with self.assertRaises(ValueError):
                twin_edit.save(dict(op='pin_cleaner_map', id=self.robot, x=x, y=0), 'test-parent')
        for angle in (-181, 181, True, float('inf')):
            with self.assertRaises(ValueError):
                twin_edit.save(dict(op='set_object', building=self.building['id'], id=self.robot,
                                    properties={'map_rotation_deg': angle}), 'test-parent')
        with self.assertRaises(ValueError):
            twin_edit.save(dict(op='pin_cleaner_map', id=self.dock, x=0, y=0), 'test-parent')

    def test_defaults_fields_dock_delete_and_undo(self):
        self.assertNotIn('skip_rooms', twin_objects.defaults(self.piece()))
        saved = twin_edit.save(dict(op='set_object', building=self.building['id'], id=self.robot,
                            properties={'vacuum_entity': 'vacuum.renamed', 'dock': self.dock, 'skip_rooms': [self.room, self.room]}), 'test-parent')
        self.assertNotIn('skip_rooms', self.piece())
        twin_edit.save(dict(op='delete', building=self.building['id'], id=self.dock), 'test-parent')
        self.assertIsNone(self.piece()['dock'])
        twin_store.revert(saved['round'])
        self.assertEqual(self.piece()['dock'], self.dock)

    def test_bad_edits_atomic_and_whole_plan_rules(self):
        for props in [{'vacuum_entity': 'light.bad'},
                      {'dock': self.robot}, {'dock': 'missing'}, {'asset': 'builtin-mower'}]:
            before = twin_store.current_model()
            with self.subTest(props=props), self.assertRaises(ValueError):
                twin_edit.save(dict(op='set_object', building=self.building['id'], id=self.robot, properties=props), 'test-parent')
            self.assertEqual(twin_store.current_model(), before)
            if 'asset' not in props:
                for normalize in [twin_model.normalize, twin_plan.normalize]:
                    model = deepcopy(before); self.piece(model).update(props)
                    with self.assertRaises(ValueError): normalize(model)
        for value in ([self.room, 'missing'], 'room', [1], None):
            model = twin_store.current_model(); self.piece(model)['skip_rooms'] = value
            for normalize in (twin_model.normalize, twin_plan.normalize):
                self.assertNotIn('skip_rooms', self.piece(normalize(deepcopy(model))[0]))
            twin_store.save_hand_edit(model, 'Legacy cleaner save')
            self.assertNotIn('skip_rooms', self.piece())
            twin_edit.save(dict(op='set_object', building=self.building['id'], id=self.robot,
                                properties={'skip_rooms': value}), 'test-parent')
            self.assertNotIn('skip_rooms', self.piece())

    def test_cleaner_rooms_ignores_stored_skip_list(self):
        model = twin_store.current_model()
        robot = self.piece(model)
        before = twin_objects.cleaner_rooms(model, robot)
        robot['skip_rooms'] = [r['room'] for r in before]
        self.assertTrue(before)
        self.assertEqual(twin_objects.cleaner_rooms(model, robot), before)

    def test_stored_round_load_drops_skip_rooms(self):
        model = twin_store.current_model()
        self.piece(model)['skip_rooms'] = ['missing']
        path = Path(twin_store.DATA_DIR) / 'rounds' / '999.json'
        path.write_text(json.dumps(model), encoding='utf-8')
        loaded = twin_store._read_round({'rounds': [{'id': 999}]}, 999)
        self.assertNotIn('skip_rooms', self.piece(loaded))
        self.assertEqual(self.piece(json.loads(path.read_text(encoding='utf-8')))['skip_rooms'], ['missing'])

    def test_skipped_room_delete_and_site_dock(self):
        twin_edit.save(dict(op='set_object', building=self.building['id'], id=self.robot,
                            properties={'skip_rooms': [self.room]}), 'test-parent')
        twin_edit.save(dict(op='delete', building=self.building['id'], id=self.room), 'test-parent')
        self.assertNotIn('skip_rooms', self.piece())
        twin_edit.save(dict(op='add_site_item', list='furniture', id=self.dock + '-site',
                            asset='builtin-cleaner-dock', object_kind='cleaner_dock', at=[1, 2]), 'test-parent')
        twin_edit.save(dict(op='set_object', building=self.building['id'], id=self.robot,
                            properties={'dock': self.dock + '-site'}), 'test-parent')
        twin_edit.save(dict(op='delete_site_item', list='furniture', id=self.dock + '-site'), 'test-parent')
        self.assertIsNone(self.piece()['dock'])

    def test_room_ids_ignore_non_string_and_malformed_plan(self):
        for plan in (None, [], 'bad', 1):
            self.assertEqual(twin_objects._room_ids(plan), set())
        plan = {'buildings': [{'rooms': [{'id': []}, {'id': {}}, {'id': 1}, {'id': None}, {'id': 'valid'}]}],
                'site': {'yard_rooms': [{'id': []}, {'id': 'yard'}]}}
        self.assertEqual(twin_objects._room_ids(plan), {'valid', 'yard'})

    def test_malformed_containers_and_whole_save(self):
        before = twin_store.current_model()
        self.piece(before)['skip_rooms'] = [self.room]
        for malformed in ('rooms_null', 'rooms_rows', 'site_null', 'site_rows', 'buildings_null', 'buildings_rows'):
            with self.subTest(malformed=malformed):
                model = deepcopy(before)
                if malformed == 'rooms_null': model['buildings'][0]['rooms'] = None
                if malformed == 'rooms_rows': model['buildings'][0]['rooms'] = [None, 1, 'bad']
                if malformed == 'site_null': model['site'] = None
                if malformed == 'site_rows': model['site'] = {'yard_rooms': [None, 1], 'mow_zones': [None]}
                if malformed == 'buildings_null': model['buildings'] = None
                if malformed == 'buildings_rows': model['buildings'].extend([None, 1])
                for normalize in (twin_model.normalize, twin_plan.normalize):
                    try:
                        normalize(model)
                    except ValueError:
                        pass
                cleared = deepcopy(model)
                twin_objects.clear_deleted_docks(before, cleared)
                twin_objects.validate_plan_mowers(cleared)
                if malformed == 'rooms_null':
                    try:
                        twin_store.save_hand_edit(model, 'Malformed rooms regression')
                    except ValueError:
                        pass


if __name__ == '__main__': unittest.main()
