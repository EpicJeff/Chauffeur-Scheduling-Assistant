"""Placed-transform fields through production server operations, with temp data."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='twin_transform_fields_')
os.environ.pop('HA_BASE_URL', None)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from services import twin_fixtures, twin_model_bridge, twin_model_ops, twin_plan


def house():
    flat = json.loads((ROOT / 'tests/fixtures/twin_poolhouse.plan.json').read_text(encoding='utf-8'))
    model = twin_model_bridge.assemble(twin_plan.normalize(flat)[0])[0]
    b = model['buildings'][0]
    host = {'floor': b['rooms'][0]['id'], 'u': .5, 'v': .5}
    b['items'].append({'id': 'transform-chair', 'asset': 'chair', 'host': host})
    b['anchors'].append({'id': 'transform-anchor', 'kind': 'switch', 'device': None, 'host': host})
    model['site'].update(planting=[{'id': 'transform-tree', 'kind': 'tree', 'at': [1, 2]}],
                         furniture=[{'id': 'transform-bench', 'at': [3, 4]}],
                         beds=[{'id': 'transform-bed', 'polygon': [[1, 1], [3, 1], [3, 3], [1, 3]]}])
    return model


class TransformFields(unittest.TestCase):
    def test_model_scale_through_add_update_and_validation(self):
        source = house()
        fixture = {'id': 'fixture:00000000-0000-4000-8000-000000000003', 'shape': 'model',
                   'model': 'lamp_a', 'ref': 'absolute', 'at': [3, 3, 6], 'scale': .05}
        added, _ = twin_model_ops.apply(source, {'op': 'add_light_fixture', 'entity_id': 'light.test', 'fixture': fixture})
        self.assertEqual(added['light_fixtures']['light.test'][0]['scale'], .05)
        op = {'op': 'update_light_fixture', 'entity_id': 'light.test', 'id': fixture['id'], 'change': {'scale': 20}}
        changed, _ = twin_model_ops.apply(added, op)
        self.assertEqual(changed['light_fixtures']['light.test'][0]['scale'], 20)
        self.assertEqual(added['light_fixtures']['light.test'][0]['scale'], .05)
        for value in [.049, 20.01, True, '2', float('nan'), float('inf')]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                twin_fixtures.validate({**fixture, 'scale': value})
        for value in [.049, 20.01]:
            with self.subTest(value=value), self.assertRaises(twin_model_ops.Refused):
                twin_model_ops.apply(added, {**op, 'change': {'scale': value}})

    def test_object_elevation_and_axes_on_all_object_placements(self):
        source = house()
        b = source['buildings'][0]
        targets = [({'building': b['id'], 'id': 'transform-chair'}, 'items'),
                   ({'building': b['id'], 'id': 'transform-anchor'}, 'anchors'),
                   ({'list': 'planting', 'id': 'transform-tree'}, 'planting'),
                   ({'list': 'furniture', 'index': 0}, 'furniture')]
        for target, collection in targets:
            def piece(m):
                rows = m['site'][collection] if 'list' in target else m['buildings'][0][collection]
                return next(p for p in rows if p['id'] == target['id']) if 'id' in target else rows[target['index']]
            for axes in [[.05, 2, 20], [20, .05, 1]]:
                properties = {'elevation': 3.5, 'scale_axes': axes}
                changed, _ = twin_model_ops.apply(source, {'op': 'set_object', **target, 'properties': properties})
                self.assertEqual(piece(changed)['elevation'], 3.5)
                self.assertEqual(piece(changed)['scale_axes'], axes)
                self.assertNotIn('scale_axes', piece(source))
                flat = twin_model_bridge.flatten(changed)
                self.assertEqual(piece(flat)['scale_axes'], axes)
            for properties in [{'elevation': float('inf')}, {'elevation': 1001}, {'scale_axes': [.049, 1, 1]},
                               {'scale_axes': [1, 20.01, 1]}, {'scale_axes': [1, True, 1]}, {'scale_axes': [1, 1]}]:
                before = deepcopy(source)
                with self.subTest(target=target, properties=properties), self.assertRaises(twin_model_ops.Refused):
                    twin_model_ops.apply(source, {'op': 'set_object', **target, 'properties': properties})
                self.assertEqual(source, before)

    def test_yard_shape_elevation_uses_existing_shape_validation(self):
        source = house()
        changed, _ = twin_model_ops.apply(source, {'op': 'set_object', 'list': 'beds', 'id': 'transform-bed',
                                                  'properties': {'elevation': 2}})
        self.assertEqual(changed['site']['beds'][0]['elevation'], 2)
        self.assertNotIn('elevation', source['site']['beds'][0])
        with self.assertRaises(twin_model_ops.Refused):
            twin_model_ops.apply(source, {'op': 'set_object', 'list': 'beds', 'id': 'transform-bed',
                                          'properties': {'scale_axes': [1, 2, 1]}})

    def test_linked_anchor_pose_keeps_its_device(self):
        source = house()
        b = source['buildings'][0]
        b['anchors'][-1]['device'] = 'sensor.motion'
        target = {'op': 'set_object', 'building': b['id'], 'id': 'transform-anchor'}
        changed, _ = twin_model_ops.apply(source, {**target, 'properties': {'elevation': 2, 'rotation': 90}})
        anchor = next(p for p in changed['buildings'][0]['anchors'] if p['id'] == 'transform-anchor')
        self.assertEqual(anchor['device'], 'sensor.motion')
        self.assertEqual((anchor['elevation'], anchor['rotation']), (2, 90))
        with self.assertRaises(twin_model_ops.Refused):
            twin_model_ops.apply(source, {**target, 'properties': {'mirror_x': True}})


if __name__ == '__main__':
    unittest.main()
