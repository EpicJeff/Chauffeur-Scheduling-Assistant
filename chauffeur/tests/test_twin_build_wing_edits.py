"""Build and publish roof attachment and pitch edits beside a widened wing."""
from contextlib import nullcontext
import math
import unittest
from unittest.mock import patch

from test_twin_build_wing_review import WingBuildCase, build, edge, edit, setUpModule
from services import twin_model_bridge, twin_model_roofs, twin_store


def model():
    return twin_store.current_model()['buildings'][0]


def roof_line(roof_id, index):
    roof = next(r for r in model()['roofs'] if r['id'] == roof_id)
    area = roof['area']
    return area[index], area[(index + 1) % len(area)]


class RoofAttachmentRebuilds(WingBuildCase):
    def test_dormers_keep_building_positions(self):
        cases = (
            (9.33, 6.5, 'enable wing', None, -1),
            (8.75, 5, 'gable pitch', 7, -1),
            (11, 7.5, 'gable pitch', 6.5, -3),
            (9.5, 7.5, 'gable pitch', 4.5, -3),
            (9.5, 7.5, 'wing pitch', 16, -3.5),
        )
        for width, pitch, action, value, y in cases:
            with self.subTest(width=width, pitch=pitch, action=action, value=value):
                house = self.cross_house(width, pitch)
                initial = (patch.object(build, '_estimated_roof_spans', return_value=iter(()))
                           if action == 'enable wing' else nullcontext())
                with initial:
                    before, _, _ = self.publish(house)
                front = next(s for s in before['roof']['sections'] if s['block'][1] == -6)
                positions = {}
                for side in (min, max):
                    index = edge(front, 0, side)
                    a, b = roof_line(front['id'], index)
                    edit(op='add_dormer', roof=front['id'], edge=index,
                         at=abs(y - a[1]), width=4, pitch=8)
                    positions[a[0]] = y
                saved = {d['id']: d['state'] for d in model()['dormers']}
                self.assertEqual(list(saved.values()), ['settled', 'settled'])
                if action == 'gable pitch':
                    edit(op='set', piece=front['id'], field='pitch', value=value)
                elif action == 'wing pitch':
                    _, wing = self.cross_roofs(before)
                    edit(op='set', piece=wing['id'], field='pitch', value=value)
                for rebuild in range(1, 3):
                    self.publish(house)
                    self.assertEqual({d['id']: d['state'] for d in model()['dormers']}, saved)
                    for dormer in model()['dormers']:
                        self.assertEqual(dormer['roof'], front['id'])
                        a, b = roof_line(dormer['roof'], dormer['edge'])
                        actual = a[1] + (b[1] - a[1]) * dormer['at'] / math.dist(a, b)
                        print(f'width={width} action={action} value={value} rebuild={rebuild} x={a[0]:.2f} y={actual:.4f}')
                        self.assertAlmostEqual(actual, positions[a[0]], delta=.01)
                        self.assertEqual(dormer['width'], 4)

    def test_dormer_that_no_longer_fits_stays_ghosted(self):
        house = self.cross_house(9.5, 7.5)
        before, _, _ = self.publish(house)
        front, wing = self.cross_roofs(before)
        index = edge(front, 0, min)
        edit(op='add_dormer', roof=front['id'], edge=index, at=2.25, width=4, pitch=8)
        original, = model()['dormers']
        self.assertEqual(original['state'], 'settled')
        edit(op='set', piece=wing['id'], field='pitch', value=16)
        for _ in range(2):
            self.publish(house)
            saved, = model()['dormers']
            self.assertEqual(saved['id'], original['id'])
            self.assertEqual((saved['state'], saved['why']), ('ghost', twin_model_roofs.DORMER_LOST))

    def test_ordinary_roof_keeps_exact_dormer_record(self):
        house = self.cross_house(9, 5)
        before, _, _ = self.publish(house)
        roof = next(s for s in before['roof']['sections'] if s['rect'][2] == 50)
        index = edge(roof, 1, min)
        edit(op='add_dormer', roof=roof['id'], edge=index, at=7.12345, width=4, pitch=8)
        saved, = model()['dormers']
        self.assertEqual(saved['state'], 'settled')
        for _ in range(2):
            self.publish(house)
            self.assertEqual(model()['dormers'], [saved])

    def test_dormer_edge_is_matched_after_reordering_and_splitting(self):
        before, _, _ = self.publish(self.cross_house(9, 5))
        main = next(s for s in before['roof']['sections'] if s['rect'][2] == 50)
        index = edge(main, 1, min)
        edit(op='add_dormer', roof=main['id'], edge=index, at=7, width=4, pitch=8)
        previous = twin_store.current_model()
        flat = twin_model_bridge.flatten(previous)
        building, = previous['buildings']
        dormer, = building['dormers']
        roof = next(r for r in building['roofs'] if r['id'] == main['id'])
        # Start the old polygon on the opposite edge and split that edge in two.
        shift = (index + 2) % 4
        for key in ('area', 'edges'):
            roof[key] = roof[key][shift:] + roof[key][:shift]
        a, b = roof['area'][:2]
        roof['area'].insert(1, [(a[i] + b[i]) / 2 for i in range(2)])
        roof['edges'].insert(1, dict(roof['edges'][0]))
        dormer['edge'] = 3
        rebuilt, _ = twin_model_bridge.assemble(flat, previous)
        saved, = rebuilt['buildings'][0]['dormers']
        self.assertEqual((saved['id'], saved['state'], saved['edge'], saved['at']),
                         (dormer['id'], 'settled', index, 7))

    def test_downspout_after_wing_pitch_edit(self):
        house = self.cross_house(9.5, 7.5)
        before, _, _ = self.publish(house)
        front, wing = self.cross_roofs(before)
        index = edge(front, 0, min)
        a, b = roof_line(front['id'], index)
        exact, snap = -3.5, -2.5
        automatic = edge(front, 0, max)
        edit(op='set_roof_edge', roof=front['id'], edge=automatic, gutter=True)
        edit(op='set_roof_edge', roof=front['id'], edge=index, gutter=True,
             downspouts=[{'at': abs(exact - a[1]) / math.dist(a, b)},
                         abs(snap - a[1]) / math.dist(a, b)])
        edit(op='set', piece=wing['id'], field='pitch', value=16)
        for _ in range(2):
            self.publish(house)
            roof = next(r for r in model()['roofs'] if r['id'] == front['id'])
            item, fraction = roof['edges'][index]['downspouts']
            a, b = roof_line(front['id'], index)
            self.assertAlmostEqual(a[1] + (b[1] - a[1]) * item['at'], exact, delta=.01)
            self.assertAlmostEqual(a[1] + (b[1] - a[1]) * fraction, snap, delta=.01)
            self.assertTrue(roof['edges'][automatic]['gutter'])
            self.assertNotIn('downspouts', roof['edges'][automatic])

    def test_main_pitch_history_gives_same_wing(self):
        house = self.cross_house(8, 5)
        house['roof']['sections'][0]['pitch_source'] = 'default'
        before, _, _ = self.publish(house)
        main = next(s for s in before['roof']['sections'] if s['rect'][2] == 50)
        wings = []
        for value in (10, 14, 10):
            edit(op='set', piece=main['id'], field='pitch', value=value)
            after, _, _ = self.publish(house)
            _, wing = self.cross_roofs(after)
            wings.append(wing)
        self.assertEqual([wing['pitch'] for wing in wings], [12, 14, 12])
        self.assertEqual(wings[0], wings[2])


if __name__ == '__main__':
    unittest.main()
