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

    def dock_piece(self, model=None, identity=None):
        return next(p for p in (model or twin_store.current_model())['buildings'][0]['items'] if p['id'] == (identity or self.dock))

    def test_calibration_migration_load_save_idempotent_and_orphan(self):
        model = twin_store.current_model()
        self.piece(model).update(dock=self.dock, map_anchor={'x': 3, 'y': 4}, map_rotation_deg=17, map_mirror=True)
        for normalize in (twin_model.normalize, twin_plan.normalize):
            migrated = normalize(deepcopy(model))[0]
            self.assertEqual(self.dock_piece(migrated)['robot'], self.robot)
            self.assertEqual(self.dock_piece(migrated)['map_anchor'], {'x': 3, 'y': 4})
            self.assertEqual(self.dock_piece(migrated)['map_rotation_deg'], 17)
            self.assertTrue(self.dock_piece(migrated)['map_mirror'])
            self.assertNotIn('map_anchor', self.piece(migrated))
            again = deepcopy(migrated); twin_objects.drop_legacy_cleaner_fields(again)
            self.assertEqual(again, migrated)
        path = Path(twin_store.DATA_DIR) / 'rounds' / '998.json'
        path.write_text(json.dumps(model), encoding='utf-8')
        loaded = twin_store._read_round({'rounds': [{'id': 998}]}, 998)
        self.assertEqual(self.dock_piece(loaded)['map_anchor'], {'x': 3, 'y': 4})
        calibrated = deepcopy(model)
        self.dock_piece(calibrated).update(robot='mop-' + self._testMethodName,
                                          map_anchor={'x': 9, 'y': 8}, map_rotation_deg=45, map_mirror=False)
        twin_objects.drop_legacy_cleaner_fields(calibrated)
        self.assertEqual(self.dock_piece(calibrated)['map_anchor'], {'x': 9, 'y': 8})
        self.assertEqual(self.dock_piece(calibrated)['map_rotation_deg'], 45)
        self.assertEqual(self.dock_piece(calibrated)['robot'], 'mop-' + self._testMethodName)
        self.piece(model)['dock'] = None
        twin_objects.drop_legacy_cleaner_fields(model)
        self.assertTrue(all(k not in self.piece(model) for k in ('map_anchor', 'map_rotation_deg', 'map_mirror')))

    def test_migration_preserves_dock_fields_and_ignores_missing_ids_and_ghosts(self):
        for ghost in (False, True):
            for calibration in ({'map_anchor': None, 'map_rotation_deg': None, 'map_mirror': None},
                                {'map_anchor': {'x': 2, 'y': 3}, 'map_rotation_deg': None, 'map_mirror': None}):
                robot = dict(id='v', object_kind='robot_vacuum', dock='d', **calibration)
                if ghost:
                    robot['state'] = 'ghost'
                dock = dict(id='d', object_kind='cleaner_dock', map_rotation_deg=30, map_mirror=True)
                plan = {'buildings': [{'items': [robot, dock]}]}
                twin_objects.drop_legacy_cleaner_fields(plan)
                self.assertEqual(dock['map_rotation_deg'], 30)
                self.assertIs(dock['map_mirror'], True)
                self.assertEqual(dock.get('map_anchor'), None if ghost else calibration['map_anchor'])
                self.assertTrue(all(k not in robot for k in twin_objects.CLEANER_MAP_FIELDS))
        for identity in (None, ''):
            dock = dict(id=identity, object_kind='cleaner_dock')
            robot = dict(id='v', object_kind='robot_vacuum', map_anchor={'x': 1, 'y': 2})
            twin_objects.drop_legacy_cleaner_fields({'buildings': [{'items': [robot, dock]}]})
            self.assertEqual(dock, dict(id=identity, object_kind='cleaner_dock'))

    def test_dock_robot_ref_and_deletion(self):
        twin_edit.save(dict(op='add_item', building=self.building['id'], id='mower', object_kind='mower',
                            asset='builtin-mower', host={'floor': self.room, 'u': .5, 'v': .5}), 'test-parent')
        for identity in (self.robot, 'mop-' + self._testMethodName):
            twin_edit.save(dict(op='set_object', building=self.building['id'], id=self.dock,
                                properties={'robot': identity}), 'test-parent')
        before = twin_store.current_model()
        self.dock_piece(before)['robot'] = self.robot
        after = deepcopy(before)
        after['buildings'][0]['items'] = [p for p in after['buildings'][0]['items'] if p['id'] != self.robot]
        twin_objects.clear_deleted_docks(before, after)
        self.assertIsNone(self.dock_piece(after)['robot'])
        for identity in (self.dock, 'missing', 'mower'):
            with self.assertRaisesRegex(ValueError, 'robot vacuum or robot mop'):
                twin_edit.save(dict(op='set_object', building=self.building['id'], id=self.dock,
                                    properties={'robot': identity}), 'test-parent')
            for normalize in (twin_model.normalize, twin_plan.normalize):
                bad = deepcopy(before); self.dock_piece(bad)['robot'] = identity
                with self.assertRaises(ValueError): normalize(bad)

    def test_named_dock_pin_clear_and_foreign_refusal(self):
        model = twin_store.current_model()
        building = model['buildings'][0]
        building['levels'].append({**building['levels'][0], 'id': 'upper', 'name': 'Upstairs', 'elevation': 10})
        upper_room = {**building['rooms'][0], 'id': 'upper-room', 'level': 'upper'}
        building['rooms'].append(upper_room)
        for identity, robot, room in [('up-dock', self.robot, 'upper-room'), ('foreign', None, self.room)]:
            building['items'].append(dict(id=identity, object_kind='cleaner_dock', asset='builtin-cleaner-dock',
                                          robot=robot, host={'floor': room, 'u': .5, 'v': .5}))
        self.piece(model)['dock'] = self.dock
        twin_store.save_hand_edit(model, 'Two-floor regression')
        # Operations execute the real save path; the upper dock is not Home.
        twin_edit.save(dict(op='pin_cleaner_map', id=self.robot, dock='up-dock', x=7, y=8), 'test-parent')
        self.assertEqual(self.dock_piece(identity='up-dock')['map_anchor'], {'x': 7, 'y': 8})
        self.assertIsNone(self.dock_piece().get('map_anchor'))
        previous = twin_store._state()['current']
        twin_edit.save(dict(op='pin_cleaner_map', id=self.robot, dock='up-dock', x=9, y=9, auto=True), 'test-parent')
        self.assertEqual(twin_store._state()['current'], previous, 'auto no-op creates no round')
        twin_edit.save(dict(op='clear_cleaner_map', id=self.robot, dock='up-dock'), 'test-parent')
        self.assertIsNone(self.dock_piece(identity='up-dock')['map_anchor'])
        for op in ('pin_cleaner_map', 'clear_cleaner_map'):
            with self.assertRaisesRegex(ValueError, 'Choose a dock linked to this robot'):
                twin_edit.save(dict(op=op, id=self.robot, dock='foreign', x=0, y=0), 'test-parent')
        twin_edit.save(dict(op='delete', building=self.building['id'], id=self.robot), 'test-parent')
        self.assertIsNone(self.dock_piece(identity='up-dock')['robot'])

    def test_map_pin_clear_auto_and_validation(self):
        with self.assertRaisesRegex(ValueError, 'Link a dock'):
            twin_edit.save(dict(op='pin_cleaner_map', id=self.robot, x=0, y=0), 'test-parent')
        twin_edit.save(dict(op='set_object', building=self.building['id'], id=self.robot, properties={'dock': self.dock}), 'test-parent')
        self.assertIsNone(twin_objects.defaults(self.dock_piece())['map_rotation_deg'])
        self.assertIsNone(twin_objects.defaults(self.dock_piece())['map_mirror'])
        for value in (True, False, None):
            twin_edit.save(dict(op='set_object', building=self.building['id'], id=self.dock,
                                properties={'map_rotation_deg': 37, 'map_mirror': value}), 'test-parent')
            twin_edit.save(dict(op='pin_cleaner_map', id=self.robot, x=1, y=2), 'test-parent')
            self.assertEqual(self.dock_piece()['map_rotation_deg'], 37)
            self.assertIs(self.dock_piece()['map_mirror'], value)
        twin_edit.save(dict(op='set_object', building=self.building['id'], id=self.dock, properties={'map_mirror': True}), 'test-parent')
        twin_edit.save(dict(op='clear_cleaner_map', id=self.robot), 'test-parent')
        self.assertIsNone(self.dock_piece()['map_rotation_deg'])
        self.assertIsNone(self.dock_piece()['map_mirror'])
        for value in (0, 1, 'false', [], {}):
            with self.assertRaises(ValueError):
                twin_edit.save(dict(op='set_object', building=self.building['id'], id=self.dock, properties={'map_mirror': value}), 'test-parent')
        for kind in ('pin_cleaner_map', 'clear_cleaner_map'):
            twin_edit.save(dict(op=kind, id=self.robot, x=1.5, y=-2), 'test-parent')
            self.assertEqual(self.dock_piece()['map_anchor'], {'x': 1.5, 'y': -2} if kind.startswith('pin') else None)
            self.assertTrue(self.dock_piece()['src']['person'])
        twin_edit.save(dict(op='pin_cleaner_map', id=self.robot, x=0, y=0), 'test-parent')
        twin_edit.save(dict(op='pin_cleaner_map', id=self.robot, x=9, y=9, auto=True), 'test-parent')
        self.assertEqual(self.dock_piece()['map_anchor'], {'x': 0, 'y': 0})
        for x in (None, True, '1', float('nan'), float('inf')):
            with self.assertRaises(ValueError):
                twin_edit.save(dict(op='pin_cleaner_map', id=self.robot, x=x, y=0), 'test-parent')
        for angle in (-181, 181, True, float('inf')):
            with self.assertRaises(ValueError):
                twin_edit.save(dict(op='set_object', building=self.building['id'], id=self.dock,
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
