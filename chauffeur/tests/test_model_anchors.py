"""Model anchors contract, server side: anchor and glow validators, model frame."""
from pathlib import Path
import os
import sys
import unittest

os.environ.pop('HA_BASE_URL', None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import twin_model_anchors as ma

LIGHT = {'id': 'bulb', 'kind': 'light', 'name': ' Bulb ', 'at': [0, 0.3, 0.1], 'dir': [0, -2, 0]}
MOUNT = {'id': 'mount', 'kind': 'mount', 'at': [0, 0.2, -0.1], 'dir': [0, 0, -1]}


class Anchors(unittest.TestCase):
    def test_light_shapes_and_glow_parts(self):
        parts = [{'key': 'screen'}]
        for extra in ({'shape': 'point'}, {'shape': 'spot', 'cone_deg': 60},
                      {'shape': 'area', 'size': [1.2, .7], 'glow_part': 'screen'},
                      {'shape': 'line', 'to': [1, .3, .1], 'width_in': .75}):
            value = ma.validate_anchors([{**LIGHT, **extra}], parts)[0]
            for key, expected in extra.items():
                self.assertEqual(value[key], expected)
            self.assertEqual(ma.validate_anchors([value], parts), [value])
        self.assertNotIn('shape', ma.validate_anchors([LIGHT])[0])
        self.assertNotIn('shape', ma.validate_anchors([{**LIGHT, 'cone_deg': 45}])[0])
        for extra in ({'shape': 'bad'}, {'shape': 'spot'}, {'shape': 'line'},
                      {'shape': 'area'}, {'shape': 'area', 'size': [0, 1]},
                      {'shape': 'area', 'size': [1, 6]}, {'shape': 'area', 'size': [True, 1]},
                      {'shape': 'area', 'size': [1, float('inf')]},
                      {'shape': 'area', 'size': [1, 1], 'glow_part': 'missing'}):
            with self.assertRaises(ValueError, msg=extra):
                ma.validate_anchors([{**LIGHT, **extra}], parts)

    def test_rotation_contract(self):
        for rotation, direction in [([0, 0, 0], [0, -1, 0]), ([180, 0, 0], [0, 1, 0]),
                                    ([-90, 0, 0], [0, 0, 1]), ([90, 0, 0], [0, 0, -1]),
                                    ([0, 0, -90], [-1, 0, 0]), ([0, 0, 90], [1, 0, 0])]:
            a = ma.validate_anchors([{**LIGHT, 'rotation_deg': rotation}])[0]
            self.assertEqual(a['rotation_deg'], rotation)
            for actual, expected in zip(a['dir'], direction):
                self.assertAlmostEqual(actual, expected)
        for direction in ([1, 2, 3], [0, 0, -1], [0, 1, 0], [-1, 0, 0]):
            a = ma.validate_anchors([{**LIGHT, 'dir': direction}])[0]
            self.assertEqual(a['rotation_deg'][2], 0)
            self.assertEqual(ma.validate_anchors([a]), [a])
        for rotation in ([0, 0], [True, 0, 0], ['1', 0, 0], [float('nan'), 0, 0], [0, float('inf'), 0]):
            with self.assertRaises(ValueError):
                ma.validate_anchors([{**LIGHT, 'rotation_deg': rotation}])

    def test_orientation_validation_boundaries(self):
        for direction in ([0, 0, 0], [1e-10, 0, 0], [1e-9, 0, 0]):
            with self.assertRaises(ValueError):
                ma.validate_anchors([{**LIGHT, 'dir': direction}])
        self.assertEqual(ma.validate_anchors([{**LIGHT, 'dir': [1e-8, 0, 0]}])[0]['dir'][0], 1)
        for rotation in (None, [], [0, 0], [True, 0, 0], ['1', 0, 0], [0, None, 0]):
            with self.assertRaises(ValueError):
                ma.validate_anchors([{**LIGHT, 'rotation_deg': rotation}])
        self.assertEqual(ma.validate_anchors([{**LIGHT, 'rotation_deg': [720, -541, 180]}])[0]['rotation_deg'], [0, 179, 180])

    def test_canonical(self):
        out = ma.validate_anchors([LIGHT, {**LIGHT, 'id': 'spot', 'cone_deg': 40, 'share': 2}, MOUNT])
        self.assertEqual(out[0], {'id': 'bulb', 'kind': 'light', 'name': 'Bulb', 'at': [0.0, 0.3, 0.1], 'rotation_deg': [0, 0, 0],
                                  'dir': [0.0, -1.0, 0.0], 'share': 1.0})
        self.assertEqual(out[1]['cone_deg'], 40.0)
        self.assertEqual(out[1]['share'], 2.0)
        self.assertEqual(out[2], {'id': 'mount', 'kind': 'mount', 'name': '', 'at': [0.0, 0.2, -0.1], 'dir': [0.0, 0.0, -1.0], 'rotation_deg': [90, 0, 0]})

    def test_unknown_kind_keeps_common_fields(self):
        out = ma.validate_anchors([{'id': 'hinge', 'kind': 'pivot', 'at': [0, 0, 0], 'dir': [0, 1, 0], 'swing': 90}])
        self.assertEqual(set(out[0]), {'id', 'kind', 'name', 'at', 'dir', 'rotation_deg'})

    def test_refusals(self):
        bad = [
            'x', [LIGHT, LIGHT], [{**LIGHT, 'id': 'Bad Id'}], [{**LIGHT, 'dir': [0, 0, 0]}],
            [{**LIGHT, 'at': [0, 0]}], [{**LIGHT, 'at': [0, float('nan'), 0]}], [{**LIGHT, 'cone_deg': 5}],
            [{**LIGHT, 'share': 0}], [MOUNT, {**MOUNT, 'id': 'mount2'}], [{**LIGHT, 'name': 'x' * 61}],
            [{**LIGHT, 'id': f'a{i}'} for i in range(ma.MAX_ANCHORS + 1)], [{**LIGHT, 'at': [True, 0, 0]}],
        ]
        for value in bad:
            with self.assertRaises(ValueError, msg=value):
                ma.validate_anchors(value)

    def test_glow(self):
        parts = [{'key': 'Glass'}, {'key': 'Brass'}]
        self.assertEqual(ma.validate_glow(['Glass', 'Glass'], parts), ['Glass'])
        for value in (['Shade'], 'Glass', [1]):
            with self.assertRaises(ValueError, msg=value):
                ma.validate_glow(value, parts)

    def test_model_frame(self):
        self.assertIsNone(ma.model_frame(None))
        frame = ma.model_frame({'anchors': [LIGHT], 'fix': {'turn': 90}, 'size': [1, 2, 1], 'parts': []})
        self.assertEqual(frame, {'anchors': [LIGHT], 'glow': [], 'fix': {'turn': 90}, 'size': [1, 2, 1]})

    def test_default_wall_mount(self):
        self.assertEqual(ma.DEFAULT_MOUNT['at'], [0.0, 0.0, 0.0])
        self.assertEqual(ma.DEFAULT_MOUNT['dir'], [0.0, -1.0, 0.0])
        self.assertEqual(ma.DEFAULT_WALL_MOUNT, {'id': 'mount', 'kind': 'mount', 'name': 'Mount',
                                                 'at': [0.0, 0.0, 0.0], 'dir': [0.0, 0.0, -1.0]})
        self.assertEqual(ma.default_wall_mount({'size': [0.2, 0.4, 0.2]}),
                         {'id': 'mount', 'kind': 'mount', 'name': 'Mount', 'at': [0.0, 0.2, -0.1], 'dir': [0.0, 0.0, -1.0]})
        self.assertEqual(ma.default_wall_mount({}), ma.DEFAULT_WALL_MOUNT)


if __name__ == '__main__':
    unittest.main()
