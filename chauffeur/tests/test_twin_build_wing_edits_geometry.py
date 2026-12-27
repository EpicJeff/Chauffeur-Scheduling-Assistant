"""Build and publish roof and wall geometry edits beside a widened wing."""
import unittest

from test_twin_build_wing_review import WingBuildCase, edge, edit, open_ground, setUpModule
from services import twin_edit, twin_model_roofs, twin_roof_derive, twin_roof_issues, twin_store


class WingBuildEdits(WingBuildCase):
    def test_edits_beside_wing(self):
        cases = (
            (8, 4.5, 'front', 2), (8, 5, 'front', 2), (8, 5, 'wall', -2),
            (8, 5, 'rear', -1), (8, 5, 'ridge', 'x'), (8, 5, 'kind', 'hip'),
            (8, 5, 'kind', 'flat'), (8, 5, 'pitch', 3), (8, 3, 'pitch', 4),
            (8, 5, 'rear pitch', 9), (8, 5, 'main pitch', 11), (8, 5, 'main pitch', 13),
            (8.5, 6, 'pitch', 7), (9, 5, 'pitch', 6),
            (9, 5, 'wing edge', 2), (10, 9, 'wing edge', -1),
        )
        for width, pitch, op, value in cases:
            with self.subTest(width=width, pitch=pitch, op=op, value=value):
                self.check_edit_beside_wing(width, pitch, op, value)

    def check_edit_beside_wing(self, width, pitch, op, value):
        house = self.cross_house(width, pitch)
        if op == 'main pitch':
            house['roof']['sections'][0]['pitch_source'] = 'default'
        before, _, _ = self.publish(house)
        self.assertAlmostEqual(open_ground(before), 0)
        by_id = {s['id']: s for s in before['roof']['sections']}
        front = next(s for s in by_id.values() if s['block'][1] == -6)
        wing = next(s for s in by_id.values() if s['rect'] == [0, 0, 24, 26])
        target = front
        field = op
        if op in ('front', 'rear', 'wing edge'):
            target = wing if op == 'wing edge' else front
            index = edge(target, 1, min if op in ('front', 'wing edge') else max)
            edited = edit(op='move_roof_edge', roof=target['id'], edge=index, by=value)
            field = 'rect'
        elif op == 'wall':
            wall = next(w for w in before['walls'] if w['from'][1] == w['to'][1] == -6)
            edited = edit(op='move_wall', wall=wall['id'], by=[0, value])
            field = 'rect'
        else:
            if op in ('rear pitch', 'main pitch'):
                target = next(s for s in by_id.values()
                              if (s['block'][1] == 22 if op == 'rear pitch' else s['rect'][2] == 50))
                field = 'pitch'
            edited = edit(op='set', piece=target['id'], field=field, value=value)
        expected = next(s for s in edited['roof']['sections'] if s['id'] == target['id'])[field]
        if field != 'rect':
            self.assertEqual(expected, value)
        else:
            coordinate = 3 if op == 'rear' else 1
            delta = value if op in ('rear', 'wall') else -value
            self.assertAlmostEqual(expected[coordinate], target['rect'][coordinate] + delta)
        original_others = {key: s for key, s in by_id.items() if key not in (target['id'], wing['id'])
                           and not (op in ('wing edge', 'main pitch') and key == front['id'])}
        for _ in range(2):
            after, _, _ = self.publish(house)
            self.assertAlmostEqual(open_ground(after), 0)
            rebuilt = {s['id']: s for s in after['roof']['sections']}
            self.assertEqual(rebuilt.keys(), by_id.keys(), [(s['rect'], s['pitch']) for s in rebuilt.values()])
            self.assertEqual(rebuilt[target['id']][field], expected)
            if op == 'wall':
                new_wall = next(w for w in after['walls'] if w['id'] == wall['id'])
                self.assertEqual(new_wall['from'][1], wall['from'][1] + value)
                self.assertEqual(new_wall['to'][1], wall['to'][1] + value)
            new_wing = rebuilt[wing['id']]
            self.assertEqual(new_wing['state'], 'settled')
            self.assertEqual(new_wing['rect'], expected if op == 'wing edge' else wing['rect'])
            self.assertEqual(new_wing['pitch'], 13 if op == 'main pitch' and value == 13 else wing['pitch'])
            for key, old in original_others.items():
                for name in ('rect', 'state', 'kind', 'ridge', 'plate', 'pitch'):
                    self.assertEqual(rebuilt[key][name], old[name], (key, name))
            if op in ('wing edge', 'main pitch', 'pitch'):
                new_front = rebuilt[front['id']]
                self.assertEqual(new_front['state'], 'settled')
                if (op, value) in (('wing edge', -1), ('pitch', 3)):
                    self.assertEqual(new_front['rect'], new_front['block'])
                else:
                    centre, top = twin_roof_derive._ridge(new_front)
                    self.assertAlmostEqual(top, min(a * centre + b * new_front['rect'][3] + c
                                                    for a, b, c in twin_roof_issues._planes(new_wing)))
                    self.assertTrue(twin_model_roofs.valley_extended(new_front, new_front['rect']))

    def test_edit_and_delete_each_roof_over_rebuilds(self):
        for edit_wing in (False, True):
            with self.subTest(edit_wing=edit_wing):
                house = self.cross_house(8, 5)
                before, _, _ = self.publish(house)
                front, wing = self.cross_roofs(before)
                edited = wing if edit_wing else front
                new_pitch = 10 if edit_wing else 6
                twin_edit.save({'op': 'set', 'building': 'house', 'piece': edited['id'],
                                'field': 'pitch', 'value': new_pitch}, 'tester')
                reopened = twin_store.current()['buildings'][0]['roof']
                reopened_front = next(s for s in reopened['sections'] if s['id'] == front['id'])
                self.assertTrue(twin_model_roofs.valley_extended(reopened_front, reopened_front['rect']))
                self.assertTrue(any(c['rect'] == edited['block'] and c['pitch'] == new_pitch
                                    for c in reopened['choices']))
                other_roofs = {s['id']: (s['state'], s['rect'], s['pitch']) for s in before['roof']['sections']
                               if s['id'] not in (front['id'], wing['id'])}
                for _ in range(2):
                    published, _, _ = self.publish(house)
                    new_front, new_wing = self.cross_roofs(published)
                    self.assertEqual((new_front['pitch'], new_wing['pitch']),
                                     (5, new_pitch) if edit_wing else (new_pitch, 12))
                    self.assertEqual({s['id']: (s['state'], s['rect'], s['pitch'])
                                      for s in published['roof']['sections']
                                      if s['id'] not in (new_front['id'], new_wing['id'])}, other_roofs)
                    target = new_wing if edit_wing else new_front
                    self.assertTrue(any(c['rect'] == target['block'] and c['pitch'] == new_pitch
                                        for c in published['roof']['choices']))
                twin_edit.save({'op': 'delete', 'building': 'house', 'id': target['id']}, 'tester')
                for _ in range(2):
                    published, _, _ = self.publish(house)
                    self.assertFalse(any(s.get('block') == target['block']
                                         for s in published['roof']['sections']))


if __name__ == '__main__':
    unittest.main()
