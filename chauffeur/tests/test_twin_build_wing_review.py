"""Build invented full storeys and cross gables through publish and rebuild."""
from copy import deepcopy
import json
from itertools import product
import unittest
from unittest.mock import patch

from test_twin_build_stair_headroom import setUpModule
from test_twin_wing_roofs import section
from test_twin_build_draft import DraftReader
from test_twin_build_roof_blocks import _attic_draft, _attic_sources, engine_tests
from services import (twin_build as build, twin_edit, twin_model_bridge, twin_model_roofs, twin_roof_derive,
                      twin_roof_issues, twin_store)


def house_with_outlines(lower, upper):
    house = _attic_draft()
    house['walls'] = []
    for level, outline in zip(house['levels'], (lower, upper)):
        level['outline'] = outline
        for i, (a, b) in enumerate(zip(outline, outline[1:] + outline[:1])):
            house['walls'].append(dict(id=f"{level['id']}-{i}", level=level['id'],
                                       exterior=True, kind='exterior', height=level['ceiling'],
                                       thickness=.5, **{'from': a, 'to': b}))
    house['openings'] = [dict(id=f'base-{i}', kind='window', wall='down-0',
                              at=at, width=3, sill=2, head=7) for i, at in enumerate((8, 16))]
    return house


def rectangle(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def roof(rect, **changes):
    return section(rect, level='down', overhang=1, pitch_source='drawn', **changes)


def open_ground(house):
    """Uncovered area of the fixture's orthogonal ground outline."""
    outline = house['levels'][0]['outline']
    edges = list(zip(outline, outline[1:] + outline[:1]))
    rects = [s['rect'] for s in house['roof']['sections'] if s['state'] == 'settled']
    xs = sorted({p[0] for p in outline} | {r[i] for r in rects for i in (0, 2)})
    ys = sorted({p[1] for p in outline} | {r[i] for r in rects for i in (1, 3)})
    area = 0
    for (x0, x1), (y0, y1) in product(zip(xs, xs[1:]), zip(ys, ys[1:])):
        x, y = (x0 + x1) / 2, (y0 + y1) / 2
        inside = sum((a[1] > y) != (b[1] > y) and x < a[0] for a, b in edges) % 2
        if inside and not any(r[0] < x < r[2] and r[1] < y < r[3] for r in rects):
            area += (x1 - x0) * (y1 - y0)
    return area


def edit(**op):
    twin_edit.save({'building': 'house', **op}, 'tester')
    return twin_store.current()['buildings'][0]


def edge(roof, axis, pick):
    area = next(r['area'] for r in twin_store.current_model()['buildings'][0]['roofs']
                if r['id'] == roof['id'])
    line = pick(p[axis] for p in area)
    return next(i for i, (a, b) in enumerate(zip(area, area[1:] + area[:1]))
                if a[axis] == b[axis] == line)


class Reader(DraftReader):
    def __call__(self, kind, images, context, *, run, step):
        if kind in ('heights', 'porch_measure'):
            return {'photos': [], 'unsupported': []}
        if kind == 'photo_map':
            return {'from_side': 'front', 'blocks': [
                {'id': b['id'], 'sides': ['front']} for b in context['blocks']]}
        if kind == 'roof_observe':
            return {'blocks': {}}
        if kind == 'roof_measure':
            ids = [b['id'] for b in context['blocks']]
            return {'photos': [{'photo': i, 'openings': [], 'roofs': [{'blocks': ids}],
                                'breaks': []} for i in range(2)], 'unsupported': []}
        return super().__call__(kind, images, context, run=run, step=step)


class WingBuildCase(unittest.TestCase):
    def publish(self, house):
        with patch.object(build, '_drawn_walls', return_value=[]):
            state = engine_tests._accept_all(build.start(
                {'part': 'house', 'compose': False}, reader=Reader(answer={'building': deepcopy(house)}),
                inline=True))
        self.assertEqual(state['state'], 'done', state['events'][-6:])
        step = next(step for step in state['steps'] if step['kind'] == 'draft')
        cached = json.loads(build._cache_path(state, step).read_text(encoding='utf-8'))['roof_blocks']
        self.assertFalse(cached.get('derive_error'), cached.get('derive_error'))
        return twin_store.current()['buildings'][0], state, cached

    def cross_house(self, width, pitch):
        house = house_with_outlines(
            [[-width, -6], [24, -6], [24, 0], [50, 0], [50, 26], [24, 26],
             [24, 34], [-4, 34], [-4, 22], [0, 22], [0, 4], [-width, 4]],
            [[0, 7], [24, 7], [24, 0], [50, 0], [50, 26], [24, 26], [24, 22], [0, 22]])
        house['roof']['sections'] = [
            roof([0, 4, 24, 22], id='wing', pitch=12),
            roof([24, 0, 50, 26], id='main', plate=18, pitch=12),
            roof([-width, -6, 24, 4], id='front', ridge='y', pitch=pitch)]
        # Start both cross gables as explicitly drawn gables.
        for item in house['roof']['sections']:
            item['ends'] = {item['ridge'] + end: 'gable' for end in ('0', '1')}
        _attic_sources(house)
        return house

    def cross_roofs(self, published, minimum=0):
        roofs = published['roof']['sections']
        front = next(s for s in roofs if s.get('block') and s['block'][1] == -6 and s['ridge'] == 'y')
        wing = next(s for s in roofs if s['rect'] == [0, 0, 24, 26])
        self.assertEqual(front['state'], 'settled', front)
        self.assertEqual(wing['state'], 'settled', wing)
        self.assertTrue(twin_model_roofs.valley_extended(front, front['rect']), front)
        self.assertAlmostEqual(open_ground(published), 0)
        self.assertGreater(front['rect'][3] - front['block'][3], minimum)
        centre, top = twin_roof_derive._ridge(front)
        self.assertAlmostEqual(top, min(a * centre + b * front['rect'][3] + c
                                        for a, b, c in twin_roof_issues._planes(wing)))
        return front, wing


class WingBuildReview(WingBuildCase):
    def test_uncertain_ridge_builds_one_wing_roof(self):
        from types import SimpleNamespace
        import numpy as np
        from services import twin_roof_photos as photos
        house = house_with_outlines(rectangle(0, 0, 40, 42), rectangle(0, 8, 40, 34))
        house['roof']['sections'] = [roof([0, 0, 40, 42], pitch=8)]
        _attic_sources(house, photo=True, second_photo=True)
        camera = SimpleNamespace(used=[], rejected=[], residual=0, opening_errors={}, params=np.zeros(7))
        def uncertain(block, views, messages, notes, **kw):
            messages.append(photos.MEASUREMENT_TOO_UNCERTAIN)
            for _, _, _, diag in views:
                diag['eaves'] = {'front': {'height': 9, 'error': .2}}
            return None
        with patch.object(photos, '_roof_camera', return_value=camera), patch.object(photos, '_measure', side_effect=uncertain):
            published, _, cached = self.publish(house)
        self.assertTrue(cached['roof_measurements']['unmeasured_spans'])
        settled = [s for s in published['roof']['sections'] if s.get('state') != 'ghost']
        self.assertEqual(len(settled), 1, settled)
        self.assertEqual(settled[0]['plate'], 9)

    def test_direct_estimates_respect_upper_openings_and_upper_plate(self):
        for evidence, opening in (('draft', 'eave'), ('photos', 'eave'), ('photos', 'upper plate'),
                                  ('draft', 'gable'), ('photos', 'gable')):
            with self.subTest(evidence=evidence, opening=opening):
                house = house_with_outlines(rectangle(0, 0, 40, 42), rectangle(0, 8, 40, 34))
                plate = 18 if opening == 'upper plate' else 9
                house['roof']['sections'] = [roof([0, 0, 40, 42], pitch=8, plate=plate)]
                if opening != 'upper plate':
                    for wall in ('up-0', 'up-2') if opening == 'eave' else ('up-1', 'up-3'):
                        house['openings'] += [dict(id=f'{wall}-{at}', kind='window', wall=wall, at=at,
                                                   width=3, sill=2, head=7) for at in (6, 12, 18)]
                photos = evidence == 'photos'
                _attic_sources(house, photo=photos, second_photo=photos)
                published, _, cached = self.publish(house)
                if photos:
                    self.assertTrue(cached['roof_measurements']['unmeasured_spans'])
                settled = [s for s in published['roof']['sections'] if s.get('state') != 'ghost']
                self.assertEqual(sorted(s['plate'] for s in settled), [9] if opening == 'gable' else [9, 9, 18])
                if photos and opening != 'gable':
                    self.assertTrue(any('the photos do not resolve' in f['text'].lower()
                                        for f in published['roof']['flags']))

    def test_person_added_eave_window_blocks_both_estimates_on_next_build(self):
        for photos in (False, True):
            with self.subTest(photos=photos):
                house = house_with_outlines(rectangle(0, 0, 40, 42), rectangle(0, 8, 40, 34))
                house['roof']['sections'] = [roof([0, 0, 40, 42], pitch=8, plate=18)]
                _attic_sources(house, photo=photos, second_photo=photos)
                first, _, _ = self.publish(house)
                wall = next(w for w in first['walls'] if w['from'][1] == w['to'][1] == 8)
                twin_edit.save({'op': 'add_opening', 'building': 'house', 'wall': wall['id'],
                                'kind': 'window', 'at': 14, 'width': 3, 'sill': 3, 'head': 7}, 'tester')
                house['roof']['sections'][0]['plate'] = 9
                published, _, _ = self.publish(house)
                self.assertTrue(any(o.get('src', {}).get('person') for o in published['openings']))
                self.assertEqual(sorted(s['plate'] for s in published['roof']['sections']
                                        if s.get('state') != 'ghost'), [9, 9, 18])

    def test_long_cross_gables_settle_on_their_own_block(self):
        pairs = [*product((8, 8.5, 9, 10), (4, 5, 6, 7)),
                 (12, 5), (12, 6), (8, 8), (12, 8)]
        for width, pitch in pairs:
            with self.subTest(width=width, pitch=pitch):
                published, _, _ = self.publish(self.cross_house(width, pitch))
                front, _ = self.cross_roofs(published, minimum=3 if width == 12 or pitch == 8 else 0)
                if (width, pitch) == (8, 4):
                    self.assertLess(front['rect'][3] - front['block'][3], 1.5)

    def test_dormer_stays_on_the_same_gable(self):
        house = self.cross_house(9, 5)
        before, _, _ = self.publish(house)
        front, _ = self.cross_roofs(before)
        edited = edit(op='add_dormer', roof=front['id'], edge=edge(front, 0, min),
                      at=5, width=4, pitch=8)
        self.assertAlmostEqual(open_ground(edited), 0)
        reopened = twin_store._read_round(twin_store._state(), twin_store.current_id())
        reopened_front, _ = self.cross_roofs(twin_model_bridge.flatten(reopened)['buildings'][0])
        self.assertEqual(reopened_front['id'], front['id'])
        self.assertEqual(reopened_front['rect'], front['rect'])
        dormer, = reopened['buildings'][0]['dormers']
        for _ in range(2):
            after, _, _ = self.publish(house)
            new_front, _ = self.cross_roofs(after)
            self.assertEqual(new_front['id'], front['id'])
            saved, = twin_store.current_model()['buildings'][0]['dormers']
            self.assertEqual((saved['id'], saved['roof']), (dormer['id'], front['id']))
            self.assertNotEqual(saved.get('state'), 'ghost')

    def test_house_without_wing_keeps_snapped_rectangles(self):
        house = self.cross_house(8.5, 6)
        with patch.object(build, '_estimated_roof_spans', return_value=iter(())):
            after, _, _ = self.publish(house)
        self.assertAlmostEqual(open_ground(after), 0)
        self.assertEqual(sorted(s['rect'] for s in after['roof']['sections']),
                         [[-8.5, -6, 24, 4], [-4, 22, 24, 34], [0, 4, 24, 7],
                          [0, 7, 24, 22], [24, 0, 50, 26]])

if __name__ == '__main__':
    unittest.main()
