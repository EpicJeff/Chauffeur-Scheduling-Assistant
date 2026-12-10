"""Mowing zones exercise persisted editor operations, validation and lighting identity."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='twin_mow_zones_')
os.environ.pop('HA_BASE_URL', None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import twin_edit, twin_lighting_rev, twin_model, twin_model_bridge, twin_plan, twin_store

POLY = [[1, 1], [8, 1], [8, 8], [1, 8]]


class MowZones(unittest.TestCase):
    def setUp(self):
        plan = json.loads((Path(__file__).parent / 'fixtures/twin_poolhouse.plan.json').read_text())
        plan['site']['furniture'] = []
        twin_store.push_round(twin_plan.normalize(plan)[0], 'build')
        for identity, kind in [('robot', 'mower'), ('dock', 'mower_dock')]:
            self.save(op='add_site_item', list='furniture', id=identity,
                      asset='builtin-mower' if kind == 'mower' else 'builtin-mower-dock', object_kind=kind, at=[1, 2])

    def save(self, **op):
        return twin_edit.save(op, 'test-parent')

    def add(self, **extra):
        return self.save(op='add_site_shape', list='mow_zones', id='zone', polygon=POLY, **extra)

    def test_real_ops_roundtrip_undo_delete_and_lighting(self):
        before = twin_lighting_rev.lighting_fingerprint(twin_store.current_model())
        added = self.add(mower='robot', area='switch.area_one')
        model = twin_store.current_model()
        zone = model['site']['mow_zones'][0]
        self.assertEqual(zone['name'], 'Mowing zone')
        self.assertEqual(twin_lighting_rev.lighting_fingerprint(model), before)
        for loaded in [twin_model.normalize(model)[0], twin_model_bridge.assemble(twin_model_bridge.flatten(model))[0]]:
            self.assertEqual(loaded['site']['mow_zones'], [zone])
        self.save(op='update_site_shape', list='mow_zones', id='zone', name=' Front lawn ', area='switch.area_two')
        self.assertEqual(twin_store.current_model()['site']['mow_zones'][0]['name'], 'Front lawn')
        self.save(op='move_site_item', list='mow_zones', id='zone', by=[2, 3])
        self.assertEqual(twin_store.current_model()['site']['mow_zones'][0]['polygon'][0], [3, 4])
        twin_store.revert(added['round'])
        self.assertEqual(twin_store.current_model()['site']['mow_zones'][0], zone)
        deleted = self.save(op='delete_site_item', list='furniture', id='robot')
        unlinked = twin_store.current_model()['site']['mow_zones'][0]
        self.assertIsNone(unlinked['mower'])
        self.assertIsNone(unlinked['area'])
        twin_store.revert(added['round'])
        self.save(op='delete_site_item', list='mow_zones', id='zone')
        self.assertEqual(twin_store.current_model()['site']['mow_zones'], [])

    def test_refusals_and_whole_plan_validation(self):
        for extra in [dict(mower='missing'), dict(mower='dock'), dict(mower=3), dict(area='x' * 201), dict(area=3)]:
            before = deepcopy(twin_store.current_model())
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                self.add(**extra)
            self.assertEqual(twin_store.current_model(), before)
        self.add(mower='robot', area='x' * 200)
        for extra in [dict(mower='missing'), dict(mower='dock'), dict(area='x' * 201)]:
            before = twin_store.current_model()
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                self.save(op='update_site_shape', list='mow_zones', id='zone', **extra)
            self.assertEqual(twin_store.current_model(), before)
            raw = deepcopy(before)
            raw['site']['mow_zones'][0].update(extra)
            for normalize in [twin_model.normalize, twin_plan.normalize]:
                with self.subTest(normalize=normalize.__module__, extra=extra), self.assertRaises(ValueError):
                    normalize(raw)
        self.save(op='update_site_shape', list='mow_zones', id='zone', mower=None, area=None)
        self.assertIsNone(twin_store.current_model()['site']['mow_zones'][0]['mower'])

    def test_hosted_mower_and_batch_delete_clear_link(self):
        building = twin_store.current_model()['buildings'][0]
        self.save(op='add_item', building=building['id'], id='garage-robot', asset='builtin-mower', object_kind='mower',
                  host={'floor': building['rooms'][0]['id'], 'u': .5, 'v': .5})
        self.add(mower='garage-robot', area='switch.front')
        self.save(op='batch', ops=[dict(op='delete', building=building['id'], id='garage-robot'),
                                   dict(op='update_site_shape', list='mow_zones', id='zone', name='Garage lawn')])
        zone = twin_store.current_model()['site']['mow_zones'][0]
        self.assertIsNone(zone['mower'])
        self.assertIsNone(zone['area'])
        self.assertEqual(zone['name'], 'Garage lawn')


if __name__ == '__main__':
    unittest.main()
