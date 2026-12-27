"""Keep hand-placed dormers on ordinary roofs through builds and flat saves."""
from copy import deepcopy
import math
import unittest

from test_twin_build_wing_edits import model, roof_line
from test_twin_build_wing_review import (
    WingBuildCase, _attic_sources, edge, edit, house_with_outlines, roof, setUpModule,
)
from services import twin_model_bridge, twin_model_roofs, twin_store


def ordinary_house(start=0, end=30):
    outline = [[start, 0], [end, 0], [end, 20], [start + 18, 20],
               [start + 18, 30], [start + 6, 30], [start + 6, 20], [start, 20]]
    house = house_with_outlines(outline, deepcopy(outline))
    house['roof']['sections'] = [
        roof([start, 0, end, 20], pitch=8, plate=18, ridge='x'),
        roof([start + 6, 20, start + 18, 30], pitch=8, plate=18, ridge='x'),
    ]
    return house


class DormerRides(WingBuildCase):
    def place(self, centre, width):
        house = ordinary_house()
        _attic_sources(house)
        before, _, _ = self.publish(house)
        body = next(s for s in before['roof']['sections'] if s['rect'] == [0, 0, 30, 20])
        index = edge(body, 1, min)
        a, b = roof_line(body['id'], index)
        self.assertEqual(sorted((a[0], b[0])), [0, 30])
        edit(op='add_dormer', roof=body['id'], edge=index,
             at=abs(centre - a[0]), width=width, pitch=8)
        dormer, = model()['dormers']
        self.check_dormer(dormer, centre)
        return dormer

    def check_dormer(self, original, centre):
        saved, = model()['dormers']
        self.assertEqual((saved['id'], saved['roof'], saved['width'], saved['state']),
                         (original['id'], original['roof'], original['width'], 'settled'))
        a, b = roof_line(saved['roof'], saved['edge'])
        point = [a[i] + (b[i] - a[i]) * saved['at'] / math.dist(a, b) for i in (0, 1)]
        self.assertAlmostEqual(point[0], centre, delta=.01)
        self.assertAlmostEqual(point[1], 0, delta=.01)

    def test_rebuilds(self):
        cases = (
            # These two reads translate the intermediate eave. The final
            # wall snap translates it back to its original building position.
            ('start flush, house forward 3 in', 2, 4, .25, 30.25, 2),
            ('end flush, house back 3 in', 28, 4, -.25, 29.75, 28),
            ('end flush, end shorter 3 in', 28, 4, 0, 29.75, 27.75),
            ('full width, end shorter 3 in', 15, 30, 0, 29.75, 15),
            ('end overhang, end longer 3 in', 29, 4, 0, 30.25, 29),
            ('mid-eave, house forward 1 ft', 15, 4, 1, 31, 16),
        )
        for label, centre, width, start, end, expected in cases:
            with self.subTest(label=label):
                original = self.place(centre, width)
                for rebuild in (1, 2):
                    with self.subTest(rebuild=rebuild):
                        self.publish(ordinary_house(start, end))
                        self.check_dormer(original, expected)

    def test_flat_saves(self):
        for move, shorten, centre, expected in ((5, 0, 15, 20), (20, 0, 15, 35),
                                                (0, .25, 28, 27.75)):
            with self.subTest(move=move, shorten=shorten):
                original = self.place(centre, 4)
                plan = twin_store.current()
                section = next(s for s in plan['buildings'][0]['roof']['sections']
                               if s['id'] == original['roof'])
                section['rect'][0] += move
                section['rect'][2] += move - shorten
                twin_store.save_hand_edit(plan, 'Move the eave')
                self.check_dormer(original, expected)

    def test_centre_off_shortened_edge_goes_ghost(self):
        original = self.place(28, 4)
        plan = twin_store.current()
        section = next(s for s in plan['buildings'][0]['roof']['sections']
                       if s['id'] == original['roof'])
        section['rect'][2] = 27
        twin_store.save_hand_edit(plan, 'Shorten past the dormer centre')
        saved, = model()['dormers']
        self.assertEqual(saved['id'], original['id'])
        self.assertEqual((saved['state'], saved['why']), ('ghost', twin_model_roofs.DORMER_LOST))

    def test_translated_downspouts_keep_exact_fractions(self):
        original = self.place(15, 4)
        index = original['edge']
        entries = [{'at': .23}, .79]
        edit(op='set_roof_edge', roof=original['roof'], edge=index, gutter=True,
             downspouts=entries)
        old = next(r for r in model()['roofs'] if r['id'] == original['roof'])
        self.assertEqual(old['edges'][index]['downspouts'], entries)
        moved = deepcopy(old)
        moved['area'] = [[x + 5, y] for x, y in old['area']]
        twin_model_bridge._carry_downspouts(old, moved)
        self.assertEqual(moved['edges'][index]['downspouts'], entries)


if __name__ == '__main__':
    unittest.main()
