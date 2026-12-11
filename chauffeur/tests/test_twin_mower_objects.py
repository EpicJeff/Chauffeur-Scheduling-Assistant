"""Mower objects use the real editor, persisted rounds and undo path, offline."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='twin_mower_objects_')
os.environ.pop('HA_BASE_URL', None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import twin_edit, twin_imports, twin_model, twin_model_bridge, twin_objects, twin_plan, twin_store


class MowerObjects(unittest.TestCase):
    def setUp(self):
        plan = json.loads((Path(__file__).parent / 'fixtures/twin_poolhouse.plan.json').read_text())
        plan['site']['furniture'] = []
        twin_store.push_round(twin_plan.normalize(plan)[0], 'build')
        for identity, kind in [('dock', 'mower_dock'), ('mower', 'mower')]:
            self.save(op='add_site_item', list='furniture', id=identity, asset=kind,
                      object_kind=kind, name=kind, at=[1, 2])

    def save(self, **operation):
        return twin_edit.save(operation, 'test-parent')

    def piece(self, identity='mower', model=None):
        return next(p for p in (model or twin_store.current_model())['site']['furniture'] if p['id'] == identity)

    def test_fields_pin_clear_roundtrip_and_undo(self):
        defaults = twin_objects.defaults(self.piece(), 'furniture')
        self.assertEqual(defaults['deck_width_m'], .4)
        self.assertIsNone(defaults['gps_anchor'])
        properties = dict(mower_entity='lawn_mower.robot', dock='dock', deck_width_m=.45,
                          bearing_fix_deg=-12.5, rotation=90, scale=1.5, name='Robot')
        self.save(op='set_object', list='furniture', id='mower', properties=properties)
        pinned = self.save(op='pin_mower_gps', id='mower', lat=40.123, lon=-73.456)
        expected = {**properties, 'gps_anchor': {'lat': 40.123, 'lon': -73.456}}
        for model in [twin_store.current_model(), twin_model.normalize(twin_store.current_model())[0],
                      twin_model_bridge.assemble(twin_plan.normalize(twin_store.current())[0])[0]]:
            self.assertEqual({k: self.piece(model=model)[k] for k in expected}, expected)
        self.save(op='clear_mower_gps', id='mower')
        self.assertIsNone(self.piece()['gps_anchor'])
        twin_store.revert(pinned['round'])
        self.assertEqual(self.piece()['gps_anchor'], expected['gps_anchor'])
        moved = self.save(op='move_site_item', list='furniture', id='dock', at=[5, 6])
        self.assertEqual(self.piece('dock')['at'], [5, 6])
        self.save(op='delete_site_item', list='furniture', id='dock')
        self.assertIsNone(self.piece()['dock'])
        twin_store.revert(moved['round'])
        self.assertEqual(self.piece()['dock'], 'dock')
        self.save(op='set_object', list='furniture', id='mower', properties={'dock': None, 'mower_entity': None})
        self.assertIsNone(self.piece()['mower_entity'])

    def test_automatic_pin_preserves_existing_anchor_without_a_new_round(self):
        first = self.save(op='pin_mower_gps', id='mower', auto=True, lat=40, lon=-73)
        before = twin_store.current_model()
        skipped = self.save(op='pin_mower_gps', id='mower', auto=True, lat=41, lon=-74)
        self.assertEqual(skipped['round'], first['round'])
        self.assertEqual(skipped['model'], before)
        self.assertEqual(twin_store.current_model(), before)
        manual = self.save(op='pin_mower_gps', id='mower', lat=41, lon=-74)
        self.assertNotEqual(manual['round'], first['round'])
        self.assertEqual(self.piece()['gps_anchor'], dict(lat=41, lon=-74))

    def test_refusals_are_atomic_plain_sentences(self):
        operations = [
            dict(op=op, id=identity) for op in ['pin_mower_gps', 'clear_mower_gps']
            for identity in ['missing', 'dock']
        ]
        operations += [dict(op='pin_mower_gps', id='mower', lat=lat, lon=lon)
                       for lat, lon in [(91, 0), (0, -181), (float('nan'), 0), (0, float('inf')), (True, 0), ('40', 0)]]
        operations += [dict(op='set_object', list='furniture', id='mower', properties=props)
                       for props in [{'mower_entity': 'light.robot'}, {'dock': 'mower'}, {'dock': 'missing'},
                                     {'deck_width_m': .09}, {'deck_width_m': 2.1}, {'bearing_fix_deg': float('nan')}]]
        for operation in operations:
            before = deepcopy(twin_store.current_model())
            with self.subTest(operation=operation), self.assertRaises(ValueError) as raised:
                self.save(**operation)
            self.assertTrue(str(raised.exception).endswith('.'), str(raised.exception))
            self.assertEqual(twin_store.current_model(), before)
        for lat, lon in [(-90, -180), (90, 180)]:
            self.save(op='pin_mower_gps', id='mower', lat=lat, lon=lon)
            self.assertEqual(self.piece()['gps_anchor'], dict(lat=lat, lon=lon))

    def test_batch_pin_and_normalization_validation(self):
        self.save(op='batch', ops=[dict(op='pin_mower_gps', id='mower', lat=40, lon=-73),
                                   dict(op='set_object', list='furniture', id='mower', properties={'dock': 'dock'})])
        self.assertEqual(self.piece()['gps_anchor'], dict(lat=40, lon=-73))
        self.save(op='batch', ops=[dict(op='clear_mower_gps', id='mower'),
                                   dict(op='delete_site_item', list='furniture', id='dock')])
        self.assertIsNone(self.piece()['dock'])
        for field, value in [('mower_entity', 'switch.robot'), ('dock', 'missing'),
                             ('gps_anchor', {'lat': 91, 'lon': 0}), ('deck_width_m', 3)]:
            model = twin_store.current_model()
            self.piece(model=model)[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                twin_model.normalize(model)

    def test_library_models_and_hosted_mower_use_existing_object_ops(self):
        from test_twin_objects import glb
        for identity, kind in [('imported-dock', 'mower_dock'), ('imported-mower', 'mower')]:
            model = twin_imports.create({'model.glb': glb()}, 'Test ' + kind, kind)
            self.save(op='add_site_item', list='furniture', id=identity, object_kind=kind,
                      asset=model['id'], at=[3, 4], rotation=45, scale=1.2)
            self.assertEqual(self.piece(identity)['asset'], model['id'])
        building = twin_store.current_model()['buildings'][0]
        self.save(op='add_item', building=building['id'], id='hosted-mower', object_kind='mower',
                  asset=model['id'], host={'floor': building['rooms'][0]['id'], 'u': .5, 'v': .5},
                  mower_entity='lawn_mower.robot', dock='dock', deck_width_m=.5)
        self.save(op='set', building=building['id'], id='hosted-mower', field='bearing_fix_deg', value=22)
        self.save(op='pin_mower_gps', id='hosted-mower', lat=0, lon=0)
        self.save(op='delete_site_item', list='furniture', id='dock')
        hosted = next(p for p in twin_store.current_model()['buildings'][0]['items'] if p['id'] == 'hosted-mower')
        self.assertIsNone(hosted['dock'])
        self.assertEqual(hosted['gps_anchor'], dict(lat=0, lon=0))
        self.assertEqual(hosted['bearing_fix_deg'], 22)

    def test_builtins_site_hosted_and_kind_refusals(self):
        building = twin_store.current_model()['buildings'][0]
        host = {'floor': building['rooms'][0]['id'], 'u': .5, 'v': .5}
        for asset, kind in [('builtin-mower', 'mower'), ('builtin-mower-dock', 'mower_dock')]:
            self.save(op='add_site_item', list='furniture', id=asset, asset=asset,
                      object_kind=kind, at=[3, 4])
            self.assertEqual(self.piece(asset)['asset'], asset)
            self.save(op='add_item', building=building['id'], id=asset + '-hosted',
                      asset=asset, object_kind=kind, host=host)
            hosted = twin_store.current_model()['buildings'][0]['items'][-1]
            self.assertEqual((hosted['asset'], hosted['object_kind']), (asset, kind))
            for wrong in ['lamp', 'furniture', 'mower_dock' if kind == 'mower' else 'mower']:
                for operation in [dict(op='add_site_item', list='furniture', at=[0, 0]),
                                  dict(op='add_item', building=building['id'], host=host)]:
                    before = twin_store.current_model()
                    with self.subTest(asset=asset, wrong=wrong, operation=operation), self.assertRaises(ValueError):
                        self.save(**operation, asset=asset, object_kind=wrong)
                    self.assertEqual(twin_store.current_model(), before)
            with self.assertRaises(ValueError):
                self.save(op='set_object', list='furniture', id=asset, properties={'object_kind': 'lamp'})

    def test_garage_dock_link_roundtrip_and_ghost_refusal(self):
        building = twin_store.current_model()['buildings'][0]
        self.save(op='add_item', building=building['id'], id='garage-dock',
                  asset='builtin-mower-dock', object_kind='mower_dock',
                  host={'floor': building['rooms'][0]['id'], 'u': .5, 'v': .5})
        self.save(op='set_object', list='furniture', id='mower', properties={'dock': 'garage-dock'})
        model = twin_model.normalize(twin_store.current_model())[0]
        self.assertEqual(self.piece(model=model)['dock'], 'garage-dock')
        next(p for p in model['buildings'][0]['items'] if p['id'] == 'garage-dock')['state'] = 'ghost'
        with self.assertRaises(ValueError):
            twin_model.normalize(model)

    def test_builtin_model_slot_replacement_and_restore(self):
        from test_twin_objects import glb
        model = twin_imports.create({'model.glb': glb()}, 'Test mower', 'mower')
        self.save(op='add_site_item', list='furniture', id='builtin', asset='builtin-mower',
                  object_kind='mower', at=[3, 4])
        building = twin_store.current_model()['buildings'][0]
        self.save(op='add_item', building=building['id'], id='builtin-hosted', asset='builtin-mower',
                  object_kind='mower', host={'floor': building['rooms'][0]['id'], 'u': .5, 'v': .5})
        for asset in [model['id'], 'builtin-mower']:
            self.save(op='set_object', list='furniture', id='builtin', properties={'asset': asset})
            self.assertEqual(self.piece('builtin')['asset'], asset)
            self.save(op='set_object', building=building['id'], id='builtin-hosted', properties={'asset': asset})
            hosted = next(p for p in twin_store.current_model()['buildings'][0]['items'] if p['id'] == 'builtin-hosted')
            self.assertEqual(hosted['asset'], asset)
        with self.assertRaises(ValueError):
            self.save(op='set_object', list='furniture', id='builtin', properties={'asset': 'builtin-mower-dock'})


if __name__ == '__main__':
    unittest.main()
