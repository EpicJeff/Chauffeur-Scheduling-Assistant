"""Invented photo and projection regressions."""
from copy import deepcopy
from io import BytesIO
import json
from math import atan2, dist
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import twin_place, twin_reads
from services import twin_photo_metrology as metrology, twin_porch_photos as photo_geometry


def rectangle(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def porch_fixture():
    outline = rectangle(0, 0, 41, 26)
    porch = {'id': 'canopy', 'polygon': rectangle(3, 26, 16, 32),
             'columns': [{'at': [x, 31.7], 'size': .6} for x in (3.3, 15.7)]}
    house = {'levels': [{'id': 'main', 'outline': outline, 'elevation': 0, 'ceiling': 8}],
             'porches': [porch], 'roof': {'sections': []}}
    evidence = {'body_outline': outline, 'projection_body': outline, 'axis': 0,
                'outline': rectangle(0, 0, 41, 35.5), 'scale_uncertainty': .03,
                'projections': [{'edge': 2, 'feet': 9.5}]}
    return house, evidence, {'position': [0, 0], 'rotation': 0}


class SurveyNits(unittest.TestCase):
    def test_single_marks_and_paired_inch_marks(self):
        for suffix in ("''", '’’', '′′', '‘‘'):
            self.assertTrue(twin_reads._projection_label_matches("8'-3" + suffix, 8 + 3 / 12))
        self.assertTrue(twin_reads._projection_label_matches("8'", 8))

    def test_partial_cover_is_flagged_and_stays_put(self):
        house, evidence, pose = porch_fixture()
        house['porches'].append({'id': 'alcove', 'polygon': rectangle(16.5, 26, 37, 32)})
        evidence['projection_body'] = [[0, 0], [41, 0], [41, 26], [16.25, 26], [0, 26]]
        evidence['projections'][0]['edge'] = 3
        roof = {'id': 'shared', 'rect': [12, 26, 36, 32]}
        house['roof']['sections'].append(roof)
        before = deepcopy(roof)
        notes = twin_place.apply_survey(house, evidence, pose)
        self.assertEqual(roof, before)
        self.assertTrue(any('uncovered' in note and 'shared' in note for note in notes), notes)

    def test_union_covers_strip_only_if_no_area_is_missing(self):
        for gap in (0, .375):
            house, evidence, pose = porch_fixture()
            house['roof']['sections'] = [
                {'id': 'held', 'rect': [3, 26, 16, 32], 'src': {'person': True}},
                {'id': 'inboard', 'rect': [3, 32, 16, 34]},
                {'id': 'outboard', 'rect': [3, 34 + gap, 16, 35.5]},
            ]
            notes = twin_place.apply_survey(house, evidence, pose)
            self.assertEqual(any('uncovered' in note for note in notes), bool(gap), notes)


SIZE = (1260, 840)
POSE = [1.1, 10, -46, 6, 0, .03, 0]


def photo_house(shape='plain'):
    outline = rectangle(-8, 0, 33, 21)
    plan = {
        'plain': rectangle(2, -7, 20, 0),
        'stepped': [[2, -7], [11, -7], [11, -5], [20, -5], [20, 0], [2, 0]],
        'recessed': rectangle(2, -7, 20, 0),
        'corner': [[-13, -7], [20, -7], [20, 0], [-8, 0], [-8, 9], [-13, 9]],
    }[shape]
    edges = list(zip(outline, outline[1:] + outline[:1]))
    if shape == 'recessed':
        edges += [([2, 0], [2, -7]), ([20, -7], [20, 0])]
    walls = [{'id': f'wall-{i}', 'level': 'lower', 'from': a, 'to': b, 'exterior': True, 'height': 10, 'thickness': .5}
             for i, (a, b) in enumerate(edges)]
    openings = [{'id': f'aperture-{i}', 'level': 'lower', 'wall': 'wall-0', 'kind': 'window',
                 'at': station, 'width': 3.5, 'sill': sill, 'head': sill + 3.75, 'size_source': 'callout'}
                for i, (station, sill) in enumerate(((13, 1.5), (22, 3.25), (34, 1.75)))]
    return {'levels': [{'id': 'lower', 'name': 'Ground floor', 'elevation': 0, 'ceiling': 10, 'outline': outline}],
            'walls': walls, 'openings': openings, 'rooms': [], 'stairs': [],
            'porches': [{'id': 'awning', 'level': 'lower', 'polygon': plan,
                         'columns': [{'at': [x, -6.75], 'size': .5} for x in (4, 8)]}],
            'roof': {'sections': []}}


def pixel_marks(context, pose=POSE, posts=None, *, hidden=False, photo=0):
    if posts is None:
        posts = [(4, -6.75), (7, -6.75), (8, -6.75)]
    porch, = context['porches']
    return {'photo': photo,
            'openings': [{'id': ref['id'], 'corners': metrology.project(pose, ref['corners'], SIZE).tolist()}
                         for ref in context['openings']],
            'porches': [{'porch': porch['id'], 'hidden_possible': hidden,
                         'posts': [{'shaft': metrology.project(pose, [[x, y, .75], [x, y, 5.5]], SIZE).tolist()}
                                   for x, y in posts]}]}


def measure(context, photos):
    return photo_geometry.recommendations(context, {'photos': photos, 'unsupported': []},
                                          photo_sizes=[SIZE] * len(photos),
                                          photo_numbers=[str(i + 1) for i in range(len(photos))])


class PhotoReply(unittest.TestCase):
    def setUp(self):
        self.geometry = photo_geometry.contexts(photo_house())
        self.context = {**photo_geometry.prompt_context(self.geometry), 'photo_sizes': [SIZE]}
        self.answer = {'photos': [pixel_marks(self.geometry)], 'unsupported': []}

    def test_null_optionals_and_invalid_opening_and_post_are_local(self):
        photo, = self.answer['photos']
        row, = photo['porches']
        self.context['porches'].append({'id': 'nearby'})
        photo['porches'].append({'porch': 'nearby', 'posts': [{'shaft': [[0, 10], [1260, 30]]}],
                                'hidden_possible': False})
        row['posts'][0]['base'] = None
        for invalid in ({'id': 'unknown', 'corners': photo['openings'][0]['corners']},
                        {'id': 'aperture-1', 'corners': [[0, 1], [10, 1], ['x', 0], [0, 0]]},
                        {'id': 'aperture-2', 'corners': [[0, 1], [10, 1], [0, 0]]}):
            photo['openings'].append(invalid)
        self.answer['unsupported'] = [{'photo': 0, 'porch': None, 'reason': 'Another view is needed'}]
        cleaned, problems = twin_reads.parse('porch_measure', self.answer, self.context)
        self.assertTrue(twin_reads._usable('porch_measure', cleaned, problems))
        self.assertEqual(len(problems), 4)
        self.assertEqual(len(cleaned['photos'][0]['openings']), 3)
        first, second = cleaned['photos'][0]['porches']
        self.assertNotIn('base', first['posts'][0])
        self.assertNotIn('porch', cleaned['unsupported'][0])
        self.assertFalse(first['hidden_possible'])
        self.assertTrue(second['hidden_possible'])
        self.assertEqual(second['posts'], [])

    def test_old_recording_is_unusable(self):
        fragment, problems = twin_reads.parse(
            'porch_measure', {'photos': [{'photo': 0, 'whole_front': True}], 'unsupported': []}, self.context)
        self.assertFalse(twin_reads._usable('porch_measure', fragment, problems))

    def test_fenced_provider_reply(self):
        import test_twin_build as engine
        from services import llm, model_pools
        engine._fresh()
        raw = 'Visible shafts.\n```json\n' + json.dumps(self.answer) + '\n```'
        def fake_provider(*args, strict_json, **kwargs):
            self.assertEqual(kwargs['thinking_level'], 'medium')
            self.assertEqual(kwargs['max_output_tokens'], 10000)
            return llm.decode_json_reply(raw, lenient=strict_json == 'lenient')

        with (patch.object(model_pools, 'credentials', return_value=('anthropic:claude-test', 'fake-key')),
              patch.object(model_pools, 'call_pool_json', side_effect=fake_provider)):
            answer = twin_reads.read('porch_measure', [{'mime': 'image/png', 'b64': 'cGxhbg=='}],
                                     self.context, run='fake', step='draft')
        self.assertEqual(answer, self.answer)


class RowDecisions(unittest.TestCase):
    def test_all_shapes_count_close_pairs_and_keep_rows_without_end_evidence(self):
        for shape in ('plain', 'stepped', 'recessed', 'corner'):
            with self.subTest(shape=shape):
                house = photo_house(shape)
                context = photo_geometry.contexts(house)
                porch, = context['porches']
                front = next(row for row in porch['rows'] if row['normal'][1] < -.9)
                self.assertGreaterEqual(len(porch['rows']), 1)
                pose = [1.1, 6, -68, 6, 0, .03, 0] if shape == 'corner' else POSE
                marks = pixel_marks(context, pose)
                results, diagnostics = measure(context, [marks])
                self.assertIn('used', diagnostics[0], diagnostics)
                decision = next(row for row in results[0]['rows'] if row['id'] == front['id'])
                self.assertEqual(len(decision['posts']), 3, diagnostics)
                self.assertLess((decision['posts'][2]['fraction'] - decision['posts'][1]['fraction'])
                                * front['length'], 1.5)
                hidden, _ = measure(context, [pixel_marks(context, hidden=True, pose=pose, posts=[(7, -6.75)])])
                self.assertTrue(all('posts' not in row for row in hidden[0]['rows']))
                self.assertEqual(hidden[0]['flags'], [])

    def test_ambiguity_resolves_with_second_photo(self):
        def hit(row, station):
            mark = {'position': station, 'error': .2}
            return {'rows': [({'id': row, 'drawn': []}, mark)]}

        uncertain = {'marks': [{'candidates': [hit(1, 3), hit(2, 4)]}]}
        other = {'marks': [{'candidates': [hit(2, 4.1)]}]}
        photo_geometry._assign([uncertain])
        self.assertNotIn('hit', uncertain['marks'][0])
        photo_geometry._assign([uncertain, other])
        hit_row, = uncertain['marks'][0]['hit']['rows']
        self.assertEqual(hit_row[0]['id'], 2)

    def test_count_contradiction_flags_but_cropped_view_does_not_vote(self):
        context = photo_geometry.contexts(photo_house())
        first = pixel_marks(context)
        second = pixel_marks(context, posts=[(4, -6.75), (8, -6.75)], photo=1)
        result, _ = measure(context, [first, second])
        self.assertTrue(any('disagree' in flag for flag in result[0]['flags']))
        house = photo_house()
        porch, = house['porches']
        drawn = deepcopy(porch['columns'])
        porch['photo_measure'] = result[0]
        twin_place.apply_survey(house, {}, {})
        self.assertEqual(porch['columns'], drawn)
        second['porches'][0]['hidden_possible'] = True
        result, _ = measure(context, [first, second])
        self.assertTrue(any('Photos 1 and 2 show 3 posts' in flag for flag in result[0]['flags']))
        self.assertTrue(any(len(row.get('posts', [])) == 3 for row in result[0]['rows']))

    def test_partial_views_keep_shared_spacing_and_replace_the_drawn_row(self):
        house = photo_house('recessed')
        porch = house['porches'][0]
        porch['columns'] = [{'at': [x, -6.75], 'size': .5} for x in (2.25, 5, 15, 19.625)]
        context = photo_geometry.contexts(house)
        left, first, second, right = [(x, -6.75) for x in (2.25, 9, 10.25, 19.625)]
        for sightings, expected in (
                (([left, first, right], [left, first, second]), 4),
                (([left, first, right],), None),
                (([left, first, second, right],), 4)):
            with self.subTest(sightings=sightings):
                photos = [pixel_marks(context, posts=posts, hidden=True, photo=i)
                          for i, posts in enumerate(sightings)]
                result, _ = measure(context, photos)
                row, = result[0]['rows']
                if expected is None:
                    self.assertNotIn('posts', row)
                    continue
                self.assertEqual(len(row['posts']), expected)
                self.assertAlmostEqual((row['posts'][2]['fraction'] - row['posts'][1]['fraction']) * 18,
                                       1.25, delta=.1)
                self.assertTrue(any('positions differ' in flag for flag in result[0]['flags']))
                built = deepcopy(house)
                built['porches'][0]['photo_measure'] = result[0]
                twin_place.apply_survey(built, {}, {})
                flag, = [flag for flag in built['flags'] if flag.get('source') == 'porch photos']
                self.assertIn('positions differ', flag['text'])

    def test_alignment_with_two_plausible_counts_holds_the_drawing(self):
        context = photo_geometry.contexts(photo_house('recessed'))
        left, right = (2.25, -6.75), (19.625, -6.75)
        photos = [pixel_marks(context, posts=[left, (9, -6.75), right], hidden=True),
                  pixel_marks(context, posts=[left, (9.95, -6.75), right], hidden=True, photo=1)]
        original = metrology.row_hit

        def hit_with_fixed_error(*args):
            return {**original(*args), 'error': .7, 'camera_error': 0.}

        with patch.object(metrology, 'row_hit', hit_with_fixed_error):
            result, _ = measure(context, photos)
        self.assertNotIn('posts', result[0]['rows'][0])
        self.assertTrue(any('more than one post count' in note for note in result[0]['notes']))

    def test_two_marks_remain_two_posts_within_combined_error(self):
        context = photo_geometry.contexts(photo_house('recessed'))
        left, right = (2.25, -6.75), (19.625, -6.75)
        photos = [pixel_marks(context, posts=[left, (9, -6.75), (9.8, -6.75), right], hidden=True),
                  pixel_marks(context, posts=[left, (9, -6.75), right], hidden=True, photo=1)]
        original = metrology.row_hit

        def hit_with_fixed_error(*args):
            return {**original(*args), 'error': .75, 'camera_error': 0.}

        with patch.object(metrology, 'row_hit', hit_with_fixed_error):
            result, _ = measure(context, photos)
        posts = result[0]['rows'][0]['posts']
        self.assertEqual(len(posts), 4)
        self.assertAlmostEqual((posts[2]['fraction'] - posts[1]['fraction']) * 18, .8, delta=.1)

    def test_end_snap_uses_three_feet_when_mark_error_is_smaller(self):
        context = photo_geometry.contexts(photo_house('recessed'))
        for offset, expected in ((2, 4), (5, 8.875)):
            with self.subTest(offset=offset):
                posts = [(4 + offset, -6.75), (12, -6.75), (19.875, -6.75)]
                result, _ = measure(context, [pixel_marks(context, posts=posts)])
                row, = result[0]['rows']
                self.assertAlmostEqual(row['posts'][0]['fraction'] * 18 + 2, expected, delta=.12)

    def test_clipped_and_occluded_rows_receive_no_vote(self):
        context = photo_geometry.contexts(photo_house('corner'))
        result, _ = measure(context, [pixel_marks(context)])
        self.assertNotIn('posts', result[0]['rows'][0])
        house = photo_house()
        house['porches'][0]['polygon'] = rectangle(2, 21, 20, 27)
        house['porches'][0]['columns'] = []
        context = photo_geometry.contexts(house)
        result, _ = measure(context, [pixel_marks(context, posts=[])])
        self.assertTrue(all('posts' not in row for row in result[0]['rows']))

    def test_floor_and_second_shaft_recover_recessed_depth(self):
        house = photo_house('recessed')
        context = photo_geometry.contexts(house)
        poses = ([1.1, 8, -37, 11, .04, .09, 0], [1.1, 26, -37, 10, -.36, .07, 0])
        truth = [(5, -9.25), (10, -9.25), (15, -9.25)]
        photos = []
        for index, pose in enumerate(poses):
            mark = pixel_marks(context, pose, truth, photo=index)
            for (x, y), post in zip(truth, mark['porches'][0]['posts']):
                post['base'] = metrology.project(pose, [[x, y, 0]], SIZE)[0].tolist()
            photos.append(mark)
        result, diagnostics = measure(context, photos)
        depth = result[0].get('depth')
        self.assertIsNotNone(depth, diagnostics)
        self.assertLess(abs(depth['feet'] - 9.5), depth['error'])
        self.assertGreater(depth['feet'] - depth['drawn'], depth['error'])
        porch, = house['porches']
        porch['photo_measure'] = result[0]
        twin_place.apply_survey(house, {}, {})
        self.assertAlmostEqual(min(y for _, y in porch['polygon']), -depth['feet'])
        self.assertAlmostEqual(porch['photo_depth']['photo_ft'], depth['feet'])

    def test_context_merges_edges_subtracts_partial_walls_and_counts_corner_once(self):
        building = photo_house()
        porch, = building['porches']
        porch['polygon'].insert(1, [11, -7])
        building['walls'].append({'id': 'short', 'level': 'lower', 'exterior': True,
                                  'from': [17, -7], 'to': [22, -7]})
        porch['columns'].append({'at': [2.25, -6.75], 'size': .5})
        context = photo_geometry.contexts(building)
        p, = context['porches']
        front = next(row for row in p['rows'] if row['normal'][1] < -.9)
        self.assertAlmostEqual(front['length'], 15)
        self.assertEqual(front['end'][0], 1)
        self.assertEqual(sum(any(c['index'] == 2 for c in row['drawn']) for row in p['rows']), 2)
        self.assertEqual(photo_geometry.prompt_context(context)['porches'][0]['drawn_count'], 3)

    def test_storey_elevation_and_outside_order(self):
        house = photo_house()
        high = {'id': 'upper', 'elevation': 12.5, 'ceiling': 8, 'outline': house['levels'][0]['outline']}
        house['levels'].append(high)
        house['walls'].append({**house['walls'][0], 'id': 'high', 'level': 'upper'})
        house['openings'].append({**house['openings'][0], 'id': 'upper-window', 'wall': 'high'})
        openings = photo_geometry.contexts(house)['openings']
        self.assertEqual([r['order'] for r in openings], [1, 2, 3, 1])
        self.assertEqual(openings[-1]['corners'][0][2], 14.)
        self.assertTrue(openings[-1]['same_size'])
        self.assertLess(openings[-1]['corners'][0][0], openings[-1]['corners'][1][0])

    def test_shared_corner_shaft_applies_as_one_column(self):
        house = photo_house()
        porch, = house['porches']
        porch['columns'] = []
        geometry = photo_geometry.contexts(house)
        front, _, left = geometry['porches'][0]['rows']
        measurement = {'version': photo_geometry.PORCH_CONTRACT, 'rows': []}
        for row, fraction in ((front, 0), (left, 1)):
            measurement['rows'].append({**{k: row[k] for k in ('id', 'start', 'end', 'size', 'inset')},
                                        'drawn': [], 'posts': [{'fraction': fraction,
                                                                'corner': [front['id'], left['id']]}]})
        self.assertTrue(photo_geometry.apply_rows(porch, measurement))
        self.assertEqual(len(porch['columns']), 1)
        self.assertEqual(porch['columns'][0]['at'], [2.25, -6.75])

    def test_shared_corner_count_change_is_explained_once(self):
        house = photo_house()
        porch, = house['porches']
        porch['columns'] = []
        context = photo_geometry.contexts(house)
        geometry, = context['porches']
        front, right, left = geometry['rows']
        photo = pixel_marks(context, posts=[])
        corner = tuple(sorted((front['id'], left['id'])))
        positions = {front['id']: [{'position': .25, 'error': .1, 'corner': corner}], right['id']: [],
                     left['id']: [{'position': left['length'] - .25, 'error': .1, 'corner': corner}]}
        def anchors(view, _porch):
            view['shift'] = 0
            return positions

        with (patch.object(photo_geometry, '_anchor', side_effect=anchors),
              patch.object(photo_geometry, '_row_in_view', return_value=True)):
            decision, _ = measure(context, [photo, {**photo, 'photo': 1}])
        porch['photo_measure'] = decision[0]
        twin_place.apply_survey(house, {}, {})
        self.assertEqual(len(porch['columns']), 1)
        flag, = [flag['text'] for flag in house['flags'] if flag['source'] == 'porch photos']
        self.assertIn('Photos 1 and 2 show 1 post.', flag)
        self.assertEqual(flag.count('share a single corner post'), 1)

    def test_repeated_window_ids_are_diagnostic_only(self):
        house = photo_house()
        template = house['openings'][0]
        house['openings'] = [{**template, 'id': f'bay-{i}', 'at': 9 + 6 * i} for i in range(5)]
        context = photo_geometry.contexts(house)
        photo = pixel_marks(context)
        photo['openings'] = photo['openings'][1:-1]
        _, diagnostics = measure(context, [photo])
        self.assertEqual(diagnostics[0]['neighbor_id_shifts'], [-1, 1])
        self.assertEqual(diagnostics[0]['used'], [mark['id'] for mark in photo['openings']])

    def test_cancel_stops_before_solving_the_next_photo(self):
        context = photo_geometry.contexts(photo_house())
        photos = [pixel_marks(context, photo=i) for i in range(2)]
        check_live = Mock(side_effect=[None, twin_reads.Cancelled('stopped')])
        with patch.object(metrology, 'solve_camera', wraps=metrology.solve_camera) as solve:
            with self.assertRaises(twin_reads.Cancelled):
                photo_geometry.recommendations(context, {'photos': photos, 'unsupported': []},
                                               photo_sizes=[SIZE] * 2, photo_numbers=['1', '2'], check_live=check_live)
        self.assertEqual(solve.call_count, 1)

    def test_photo_map_prioritizes_needed_sides_before_attachment_order(self):
        geometry = photo_geometry.contexts(photo_house())
        maps = [{'fragment': {'from_side': 'rear'}}] * 9 + [{'fragment': {'from_side': 'front-left'}}]
        self.assertEqual(photo_geometry.photo_selection(maps, 10, geometry, 3), [9, 0, 1])


class PhotoApply(unittest.TestCase):
    @staticmethod
    def row_hit(row, position, error=.15):
        hit = {'position': position, 'error': error, 'camera_error': 0.}
        return {**hit, 'rows': [(row, hit)]}

    def test_wraparound_equal_count_with_hidden_inner_end_preserves_drawn_posts(self):
        house = photo_house('corner')
        porch, = house['porches']
        porch['polygon'] = [[-15, -7], [20, -7], [20, 0], [-8, 0], [-8, 10], [-15, 10]]
        rear_posts = [(-8 - along, 9.7) for along in (.55, 2.1, 3.8, 6.6)]
        side_post = (-14.7, 5.4)
        drawn = [*rear_posts, side_post]
        porch['columns'] = [{'at': list(at), 'size': .6} for at in drawn]
        context = photo_geometry.contexts(house)
        rear = context['porches'][0]['rows'][2]
        pose = [1., -4, -35, 6, .15, .02, 0.]
        camera = Mock(params=np.asarray(pose))
        visible = [at for at in drawn if photo_geometry._visible(camera, np.asarray(at), 3, context['walls'])]
        self.assertEqual(visible, [*rear_posts[1:], side_post])
        # Supply the ray intersections for the three visible rear shafts and
        # the side shaft that also appears to stand on the rear row.
        hits = [[self.row_hit(rear, p, 2.)] for p in (2.1, 3.8, 6.6, 5.)]
        photo = pixel_marks(context, pose=pose, posts=visible, hidden=True)
        with patch.object(photo_geometry, '_row_candidates', side_effect=hits):
            (result,), _ = measure(context, [photo])
        self.assertEqual(len(result['rows'][2]['posts']), len(rear_posts))
        self.assertEqual(result['flags'], [])
        porch['photo_measure'] = result
        twin_place.apply_survey(house, {}, {})
        self.assertEqual(sorted(c['at'] for c in porch['columns']), sorted(map(list, drawn)))

    def test_shared_corner_reuses_agreeing_rows_drawn_post(self):
        for side_agrees in (False, True):
            with self.subTest(side_agrees=side_agrees):
                house = photo_house()
                porch, = house['porches']
                porch['polygon'] = rectangle(2, -8.2, 20, 0)
                front_posts = [(2.3, -7.9), (10, -7.9), (18.3, -7.9)]
                side_posts = [(19.7, -4.2), (19.7, -.3)]
                if side_agrees:
                    side_posts.insert(0, (19.7, -7.1))
                drawn = front_posts + (side_posts if side_agrees else side_posts[1:])
                porch['columns'] = [{'at': list(at), 'size': .6} for at in drawn]
                context = photo_geometry.contexts(house)
                front, side, _ = context['porches'][0]['rows']
                corner = {**self.row_hit(front, 17.7, 1.8), 'corner': (front['id'], side['id'])}
                corner['rows'].extend(self.row_hit(side, 1.1 if side_agrees else .3)['rows'])
                hits = [[self.row_hit(front, .3)], [self.row_hit(front, 8.)], [corner],
                        [self.row_hit(side, 4.)], [self.row_hit(side, 7.9)]]
                photo = pixel_marks(context, posts=[*front_posts[:2], (19.7, -7.9), *side_posts[-2:]])
                with (patch.object(photo_geometry, '_row_candidates', side_effect=hits),
                      patch.object(photo_geometry, '_resolves_end', return_value=True),
                      patch.object(photo_geometry, '_row_in_view',
                            side_effect=lambda view, row, porch, walls: row is front or row is side)):
                    (result,), _ = measure(context, [photo])
                self.assertTrue(all('posts' in row for row in result['rows'][:2]))
                if side_agrees:
                    self.assertEqual(result['flags'], [])
                else:
                    self.assertEqual(len(result['flags']), 1)
                    self.assertIn('row 2: Drawings show 1 post. Photo 1 shows 3 posts', result['flags'][0])
                porch['photo_measure'] = result
                twin_place.apply_survey(house, {}, {})
                built = sorted(tuple(round(c, 2) for c in post['at']) for post in porch['columns'])
                self.assertEqual(built, sorted(front_posts + side_posts))

    def test_open_side_post_ambiguity_requires_evidence_before_removing_post(self):
        for evidence in ('ambiguous', 'absent', 'present'):
            with self.subTest(evidence=evidence):
                house = photo_house()
                porch, = house['porches']
                porch['polygon'] = rectangle(2, -8.2, 20, 0)
                front_posts = [(2.3, -7.9), (10, -7.9), (19.7, -7.9)]
                side_posts = [(19.7, -4.5), (19.7, -.3)]
                drawn = [*front_posts, *side_posts]
                porch['columns'] = [{'at': list(at), 'size': .6} for at in drawn]
                context = photo_geometry.contexts(house)
                front, side, _ = context['porches'][0]['rows']
                corner = {**self.row_hit(front, 17.7), 'corner': (front['id'], side['id'])}
                corner['rows'].extend(self.row_hit(side, .3)['rows'])
                # First view's middle side shaft also fits a front station.
                # The second view resolves the front station but can only
                # establish absence when it can place both side ends.
                ambiguous = [self.row_hit(front, 8.), self.row_hit(side, 3.7)]
                first = [[self.row_hit(front, .3)], ambiguous, [corner], [self.row_hit(side, 7.9)]]
                second = [[self.row_hit(front, .3)], [self.row_hit(front, 8.)], [corner], [self.row_hit(side, 7.9)]]
                first_posts = [front_posts[0], side_posts[0] if evidence == 'ambiguous' else front_posts[1],
                               front_posts[2], side_posts[1]]
                if evidence == 'present':
                    first.append([self.row_hit(side, 3.7)])
                    first_posts.append(side_posts[0])
                photos = [pixel_marks(context, posts=first_posts),
                          pixel_marks(context, posts=[*front_posts, side_posts[1]], photo=1,
                                      hidden=evidence != 'absent')]
                with (patch.object(photo_geometry, '_row_candidates', side_effect=first + second),
                      patch.object(photo_geometry, '_resolves_end', return_value=True),
                      patch.object(photo_geometry, '_row_in_view',
                            side_effect=lambda view, row, porch, walls: row is front or row is side)):
                    (result,), _ = measure(context, photos)
                porch['photo_measure'] = result
                twin_place.apply_survey(house, {}, {})
                if evidence == 'absent':
                    self.assertEqual(len(result['rows'][1]['posts']), 2)
                    self.assertTrue(any('show 2 posts' in flag for flag in result['flags']))
                    self.assertEqual(sorted(c['at'] for c in porch['columns']),
                                     sorted(map(list, [*front_posts, side_posts[1]])))
                elif evidence == 'present':
                    self.assertIn('posts', result['rows'][0])
                    self.assertIn('posts', result['rows'][1])
                    self.assertEqual(sorted(c['at'] for c in porch['columns']), sorted(map(list, drawn)))
                else:
                    self.assertNotIn('posts', result['rows'][0])
                    self.assertNotIn('posts', result['rows'][1])
                    self.assertFalse(any('Drawings show' in flag for flag in result['flags']))
                    self.assertEqual(sorted(c['at'] for c in porch['columns']), sorted(map(list, drawn)))

    def check_exact_posts(self, house, positions, pose):
        porch, = house['porches']
        porch['columns'] = [{'at': list(at), 'size': .5} for at in positions]
        context = photo_geometry.contexts(house)
        results, _ = measure(context, [pixel_marks(context, pose=pose, posts=positions)])
        porch['photo_measure'] = results[0]
        twin_place.apply_survey(house, {}, {})
        actual = sorted(c['at'] for c in porch['columns'])
        self.assertEqual(len(actual), len(positions))
        for a, b in zip(actual, sorted(positions)):
            self.assertLess(dist(a, b), .001)
        self.assertEqual(results[0]['flags'], [])

    def test_short_return_seen_end_on_does_not_report_missing_posts(self):
        self.check_exact_posts(photo_house('stepped'), [
            (2.25, -6.75), (6, -6.75), (10.75, -6.75),
            (12, -4.75), (16, -4.75), (19.625, -4.75),
        ], POSE)

    def test_shallow_open_porch_keeps_separate_side_and_front_posts(self):
        house = photo_house()
        house['porches'][0]['polygon'] = rectangle(2, -3.2, 20, 0)
        self.check_exact_posts(house, [
            (3, -2.2), (8, -2.2), (14, -2.2), (19, -2.2), (3, -1), (19, -1),
        ], [1.1, 6, -46, 6, 0, .03, 0])

    def test_rebuild_holds_distinct_posts_that_overlap_across_corner(self):
        house = photo_house()
        porch, = house['porches']
        porch['columns'] = []
        context = photo_geometry.contexts(house)
        front, side, _ = context['porches'][0]['rows']
        self.assertEqual(front['normal'].tolist(), [0, -1])
        self.assertEqual(side['normal'].tolist(), [1, 0])
        decisions = [{key: row[key] for key in ('id', 'start', 'end', 'inset', 'size', 'drawn')}
                     for row in (front, side)]
        decisions[0]['posts'] = [{'fraction': 1 - .25 / front['length']}]
        decisions[1]['posts'] = [{'fraction': .5 / side['length']}]
        measurement = {'version': photo_geometry.PORCH_CONTRACT, 'rows': decisions}
        self.assertFalse(photo_geometry.apply_rows(porch, measurement))
        self.assertEqual(porch['columns'], [])

        for decision in decisions:
            decision['posts'][0]['corner'] = [front['id'], side['id']]
        self.assertTrue(photo_geometry.apply_rows(porch, measurement))
        self.assertEqual(len(porch['columns']), 1)

    def test_end_snap_cannot_create_overlapping_posts(self):
        house = photo_house('recessed')
        porch, = house['porches']
        porch['columns'] = [{'at': [x, -6.75], 'size': .5} for x in (4.35, 11, 19.625)]
        context = photo_geometry.contexts(house)
        result, _ = measure(context, [pixel_marks(context, posts=[
            (4.1, -6.75), (4.7, -6.75), (11, -6.75), (19.625, -6.75),
        ])])
        self.assertNotIn('posts', result[0]['rows'][0])
        self.assertTrue(any('overlap after the end snap' in note for note in result[0]['notes']))
        self.assertEqual(result[0]['flags'], [])

    def test_equal_count_overlap_only_leaves_a_private_note(self):
        house = photo_house('recessed')
        porch, = house['porches']
        porch['columns'] = [{'at': [x, -6.75], 'size': .5} for x in (2.25, 8, 19.625)]
        context = photo_geometry.contexts(house)
        result, _ = measure(context, [pixel_marks(context, posts=[
            (2.25, -6.75), (2.6, -6.75), (19.625, -6.75),
        ])])
        self.assertNotIn('posts', result[0]['rows'][0])
        self.assertTrue(any('measured posts would overlap' in note for note in result[0]['notes']))
        self.assertEqual(result[0]['flags'], [])

    def test_survey_resize_reports_when_overlapping_photo_posts_are_refused(self):
        house = photo_house()
        porch, = house['porches']
        porch['polygon'] = rectangle(2, -8.2, 20, 0)
        porch['columns'] = [{'at': [8, -7.9], 'size': .9}]
        before = deepcopy(porch)
        _, side, _ = photo_geometry.contexts(house)['porches'][0]['rows']
        row = {key: side[key] for key in ('id', 'start', 'end', 'inset')}
        row.update(size=.9, drawn=[], posts=[{'fraction': f} for f in (.2, .35, .8)])
        porch['photo_measure'] = {'version': photo_geometry.PORCH_CONTRACT, 'rows': [row],
                                  'flags': ['awning row 2: Drawings show 0 posts. Photo 1 shows 3 posts.']}
        self.assertTrue(photo_geometry.apply_rows(before, porch['photo_measure']))
        outline = house['levels'][0]['outline']
        evidence = {'body_outline': outline, 'projection_body': outline, 'axis': 0,
                    'outline': rectangle(-8, -4.6, 33, 21), 'scale_uncertainty': .03,
                    'projections': [{'edge': 0, 'feet': 4.6}]}
        twin_place.apply_survey(house, evidence, {'position': [0, 0], 'rotation': 0})
        self.assertEqual(min(y for _, y in porch['polygon']), -4.6)
        self.assertEqual(len(porch['columns']), 1)
        flag, = [f['text'] for f in house['flags'] if f['source'] == 'porch photos']
        self.assertIn('kept drawn posts', flag.lower())

    def test_clear_row_still_corrects_both_count_directions(self):
        house = photo_house('recessed')
        left, right = (2.25, -6.75), (19.625, -6.75)
        porch, = house['porches']
        porch['columns'] = [{'at': list(at), 'size': .5} for at in (left, (11, -6.75), right)]
        context = photo_geometry.contexts(house)
        for positions in ([left, right], [left, (8, -6.75), (14, -6.75), right]):
            with self.subTest(count=len(positions)):
                result, _ = measure(context, [pixel_marks(context, posts=positions)])
                self.assertEqual(len(result[0]['rows'][0]['posts']), len(positions))
                self.assertIn(f'Photo 1 shows {len(positions)} posts', result[0]['flags'][0])

    def test_unassigned_post_outside_edge_has_no_assumed_reason(self):
        house = photo_house('recessed')
        house['porches'][0]['columns'].append({'at': [11, -7.4], 'size': .5})
        context = photo_geometry.contexts(house)
        results, _ = measure(context, [pixel_marks(context)])
        self.assertIn('Could not assign 1 post to a row', results[0]['flags'][0])

    def test_short_side_anchors_deep_setback(self):
        row = {'size': .5, 'length': 3.2, 'drawn': [
            {'position': 1.9, 'index': 0, 'end_setbacks': (2., 0.)},
            {'position': 2.8, 'index': 1, 'end_setbacks': (0., .55)},
        ]}
        self.assertEqual(photo_geometry._end_anchors(row), [(1.9, 0), (2.8, 1)])
        row['drawn'].pop()
        self.assertEqual(photo_geometry._end_anchors(row), [(.25, None), (1.9, 0)])

    def test_deep_setback_on_shallow_open_porch_keeps_drawn_corner(self):
        house = photo_house()
        house['porches'][0]['polygon'] = rectangle(2, -3.2, 20, 0)
        self.check_exact_posts(house, [
            (2.25, -1.3), (7, -2.95), (14, -2.95), (19.625, -1.3), (2.25, -.25), (19.6875, -.25),
        ], [.95, 6, -54, 5.6, atan2(5, 49), .01, 0])

    def test_opposite_row_count_changes_share_one_porch_flag(self):
        house = photo_house('stepped')
        porch, = house['porches']
        porch['columns'] = [{'at': [x, y], 'size': .5} for x, y in
                            [(3, -6.75), (5, -6.75), (7, -6.75), (9.5, -6.75),
                             (13, -4.75), (19, -4.75)]]
        context = photo_geometry.contexts(house)
        result, _ = measure(context, [pixel_marks(context, posts=[
            (3, -6.75), (6, -6.75), (9.5, -6.75), (13, -4.75), (16, -4.75), (19, -4.75)])])
        porch['photo_measure'] = result[0]
        twin_place.apply_survey(house, {}, {})
        self.assertEqual(len(porch['columns']), 6)
        flag, = [flag['text'] for flag in house['flags'] if flag['source'] == 'porch photos']
        self.assertIn('awning row 1: Drawings show 4 posts. Photo 1 shows 3 posts', flag)
        self.assertIn('awning row 3: Drawings show 2 posts. Photo 1 shows 3 posts', flag)

    def test_setback_hidden_and_complete_views_survive_survey_and_hand_edit(self):
        house = photo_house('recessed')
        porch, = house['porches']
        line = [(3, -6), (7, -6), (13, -6), (19, -6)]
        porch['columns'] = [{'at': list(at), 'size': .5} for at in line]
        drawn = deepcopy(porch['columns'])
        context = photo_geometry.contexts(house)
        hidden, _ = measure(context, [pixel_marks(context, posts=line[:2] + line[-1:], hidden=True)])
        self.assertNotIn('posts', hidden[0]['rows'][0])
        porch['photo_measure'] = hidden[0]
        twin_place.apply_survey(house, {}, {})
        self.assertEqual(porch['columns'], drawn)

        complete, _ = measure(context, [pixel_marks(context, posts=line + [(10, -6)])])
        porch['photo_measure'] = complete[0]
        outline = house['levels'][0]['outline']
        evidence = {'body_outline': outline, 'projection_body': outline, 'axis': 0,
                    'outline': rectangle(-8, -12, 33, 21), 'scale_uncertainty': .03,
                    'projections': [{'edge': 0, 'feet': 10.5}]}
        pose = {'position': [0, 0], 'rotation': 0}
        positions = []
        for survey in ({}, evidence, evidence, {}, evidence):
            twin_place.apply_survey(house, survey, pose)
            self.assertEqual(len(porch['columns']), 5)
            self.assertEqual(len({round(c['at'][1], 6) for c in porch['columns']}), 1)
            positions.append(deepcopy(porch['columns']))
        self.assertEqual(positions[0], positions[3])
        self.assertEqual(positions[1], positions[2])
        self.assertEqual(positions[1], positions[4])
        self.assertEqual(min(y for _, y in porch['polygon']), -10.5)
        self.assertNotEqual(positions[0], positions[1])
        porch['src'] = {'person': True}
        porch['columns'].pop()
        edited = deepcopy(porch['columns'])
        notes = twin_place.apply_survey(house, {}, pose)
        self.assertEqual(porch['columns'], edited)
        self.assertTrue(any('person edited' in note for note in notes))

    def test_interior_post_blocks_photo_replacement_of_nearest_row(self):
        house = photo_house('recessed')
        porch, = house['porches']
        porch['columns'].append({'at': [11, -3.25], 'size': .5})
        drawn = deepcopy(porch['columns'])
        context = photo_geometry.contexts(house)
        result, _ = measure(context, [pixel_marks(context)])
        porch['photo_measure'] = result[0]
        twin_place.apply_survey(house, {}, {})
        self.assertEqual(porch['columns'], drawn)
        flag, = result[0]['flags']
        self.assertIn('kept drawn posts', flag)
        self.assertIn('Photo 1', flag)

    def test_close_pair_without_a_shared_view_holds_even_at_drawn_count(self):
        house = photo_house('recessed')
        porch, = house['porches']
        porch['columns'] = [{'at': [x, -6.75], 'size': .5} for x in (2.25, 6, 13, 19.625)]
        context = photo_geometry.contexts(house)
        left, right = (2.25, -6.75), (19.625, -6.75)
        photos = [pixel_marks(context, posts=[left, (10, -6.75), right], hidden=True),
                  pixel_marks(context, posts=[left, (10.5, -6.75), right], hidden=True, photo=1)]
        original = metrology.row_hit

        def hit_with_fixed_error(*args):
            return {**original(*args), 'error': .25, 'camera_error': 0.}

        with patch.object(metrology, 'row_hit', hit_with_fixed_error):
            result, _ = measure(context, photos)
        self.assertNotIn('posts', result[0]['rows'][0])
        self.assertTrue(any('no photo shows both' in note for note in result[0]['notes']))

    def test_empty_union_keeps_drawn_posts_and_flags_only_clear_evidence(self):
        house = photo_house('recessed')
        for hidden, drawn in ((False, True), (True, True), (False, False)):
            with self.subTest(hidden=hidden, drawn=drawn):
                built = deepcopy(house)
                porch, = built['porches']
                if not drawn:
                    porch['columns'] = []
                columns = deepcopy(porch['columns'])
                context = photo_geometry.contexts(built)
                result, _ = measure(context, [pixel_marks(context, posts=[], hidden=hidden)])
                porch['photo_measure'] = result[0]
                twin_place.apply_survey(built, {}, {})
                self.assertEqual(porch['columns'], columns)
                self.assertEqual(bool(result[0]['flags']), drawn and not hidden)
                if drawn and not hidden:
                    self.assertIn('Photo 1 shows 0 posts', result[0]['flags'][0])

    def test_end_snap_flags_measured_and_used_positions(self):
        house = photo_house('recessed')
        porch, = house['porches']
        porch['columns'] = [{'at': [x, -6.75], 'size': .5} for x in (4.875, 11, 19.625)]
        context = photo_geometry.contexts(house)
        for end, flagged in ((2.25, True), (4.86, False)):
            with self.subTest(end=end):
                photos = [pixel_marks(context, posts=[(end, -6.75), (11, -6.75), (19.625, -6.75)])]
                result, _ = measure(context, photos)
                decision, = result[0]['rows']
                self.assertEqual(decision['posts'][0]['drawn'], 0)
                self.assertEqual(bool(result[0]['flags']), flagged)
                if flagged:
                    self.assertIn('measured 0.25 ft, used 2.88 ft', result[0]['flags'][0])

    def test_survey_printed_equal_held_and_conflicting_depths_take_precedence(self):
        for printed, review in (([6], False), ([7.25], True), ([6, 7.25], False)):
            with self.subTest(printed=printed, review=review):
                house, evidence, pose = porch_fixture()
                porch, = house['porches']
                evidence['projections'] = [{'edge': 2, 'feet': feet} for feet in printed]
                porch['photo_measure'] = {'version': photo_geometry.PORCH_CONTRACT, 'rows': [], 'flags': [],
                                          'depth': {'edge': 3, 'drawn': 6, 'feet': 8.5, 'error': .2, 'photos': ['1']}}
                notes = twin_place.apply_survey(house, evidence, pose, review=review)
                self.assertEqual(max(y for _, y in porch['polygon']), 32)
                self.assertTrue(any('Photos 1' in note and 'site survey prints' in note for note in notes), notes)

    def test_outside_half_double_keeps_drawing(self):
        for feet in (2, 15):
            house, _, pose = porch_fixture()
            porch, = house['porches']
            porch['photo_measure'] = {'version': photo_geometry.PORCH_CONTRACT, 'rows': [], 'flags': [],
                                      'depth': {'edge': 3, 'drawn': 6, 'feet': feet, 'error': .3, 'photos': ['1']}}
            notes = twin_place.apply_survey(house, {}, pose)
            self.assertEqual(max(y for _, y in porch['polygon']), 32)
            self.assertTrue(any('outside the accepted range' in note for note in notes), notes)

    def test_stepped_fit_refit_unlink_relink_and_hand_edits(self):
        house = photo_house('stepped')
        context = photo_geometry.contexts(house)
        photo_posts = [[(4, -6.75), (6.75, -6.75)], [(4, -6.75), (8, -6.75)]]
        result, _ = measure(context, [
            pixel_marks(context, posts=posts, hidden=True, photo=i) for i, posts in enumerate(photo_posts)])
        porch, = house['porches']
        porch['photo_measure'] = result[0]
        outline = house['levels'][0]['outline']
        evidence = {'body_outline': outline, 'projection_body': outline, 'axis': 0,
                    'outline': rectangle(-8, -10, 33, 21), 'scale_uncertainty': .03,
                    'projections': [{'edge': 0, 'feet': 10}]}
        pose = {'position': [0, 0], 'rotation': 0}
        positions = []
        for survey in ({}, evidence, evidence, {}, evidence):
            twin_place.apply_survey(house, survey, pose)
            self.assertEqual(len(porch['columns']), 3)
            positions.append(deepcopy(porch['columns']))
        self.assertEqual(positions[0], positions[3])
        self.assertEqual(positions[1], positions[2])
        self.assertEqual(positions[1], positions[4])
        self.assertNotEqual(positions[0], positions[1])
        porch['src'] = {'person': True}
        porch['columns'][0]['at'][0] += .375
        before = deepcopy(porch['columns'])
        notes = twin_place.apply_survey(house, {}, pose)
        self.assertEqual(porch['columns'], before)
        self.assertTrue(any('person edited' in note for note in notes))


class PhotoBuild(unittest.TestCase):
    def test_build_shell_and_recorded_photo_marks_round_trip(self):
        from PIL import Image
        from services import model_pools, storage, twin_build, twin_cost, twin_store
        from test_twin_build import _accept_all, _fresh, _pdf
        from test_twin_build_draft import DraftReader
        from tools import twin_live

        house = photo_house()
        house['roof']['sections'] = [
            {'id': 'body-roof', 'kind': 'gable', 'rect': [-8, 0, 33, 21], 'plate': 10, 'pitch': 5, 'ridge': 'x', 'overhang': .75},
            {'id': 'cover', 'kind': 'shed', 'rect': [2, -7, 20, 0], 'plate': 9, 'pitch': 2, 'low_side': 'y0', 'overhang': .75}]

        def marks(kind, images, context, **kwargs):
            self.assertEqual(kind, 'porch_measure')
            self.assertEqual(len(images), 2)
            self.assertEqual(context['photo_sizes'], [list(SIZE)] * 2)
            self.assertEqual(context['photo_map'][0]['from_side'], 'front')
            self.assertEqual(len(context['openings']), 3)
            geometry = photo_geometry.contexts(house)
            return {'photos': [pixel_marks(geometry, photo=i) for i in range(len(images))], 'unsupported': []}

        class Reader(DraftReader):
            def __init__(self, porch_reader):
                super().__init__(answer={'building': deepcopy(house)})
                self.porch_reader = porch_reader
                self.photo_calls = 0

            def __call__(self, kind, images, context, *, run, step):
                if kind == 'heights':
                    return {'photos': []}
                if kind == 'photo_map':
                    return {'from_side': 'front', 'blocks': []}
                if kind == 'porch_measure':
                    self.photo_calls += 1
                    return self.porch_reader(kind, images, context, run=run, step=step)
                return super().__call__(kind, images, context, run=run, step=step)

        def build(porch_reader):
            _fresh()
            sheet = twin_store.save_source('drawing', 'canopy.pdf', _pdf(1))
            twin_store.set_page_roles([{'source': sheet, 'page': 1, 'role': 'floor', 'box': None,
                                        'building': 'house', 'level': 'Ground floor'}])
            sources = []
            for i, colour in enumerate(('tan', 'grey')):
                buf = BytesIO()
                Image.new('RGB', SIZE, colour).save(buf, format='JPEG')
                sources.append(twin_store.save_source('photo', f'porch-{i}.jpg', buf.getvalue(), part='house'))
            reader = Reader(porch_reader)
            state = _accept_all(twin_build.start({'part': 'house', 'compose': False}, reader=reader, inline=True))
            self.assertEqual(state['state'], 'done', state)
            self.assertEqual(reader.photo_calls, 1)
            return twin_store.current()['buildings'][0], sources, state

        with tempfile.TemporaryDirectory() as scratch:
            options = dict(budget=1, model='claude', secrets=[], ceiling=lambda kind: .04,
                           reads=twin_reads, costs=twin_cost, pools=model_pools, storage=storage)
            root = Path(scratch)
            writer = twin_live._BuildReader(**options, record_dir=root, replay_dir=None, reader=marks)
            observed, sources, _ = build(writer)
            self.assertTrue(any(flag.get('source') == 'porch photos' for flag in observed['flags']))
            for source in sources:
                twin_store.set_photo_tags(source, [])
            no_photos = Reader(marks)
            _accept_all(twin_build.start({'part': 'house', 'compose': False}, reader=no_photos, inline=True))
            untagged = twin_store.current()['buildings'][0]
            self.assertEqual(no_photos.photo_calls, 0)
            self.assertEqual(len(untagged['porches'][0]['columns']), 2)
            self.assertFalse(any(flag.get('source') == 'porch photos' for flag in untagged['flags']))

            replay = twin_live._BuildReader(**options, record_dir=None, replay_dir=root)
            rebuilt, _, _ = build(replay)
            self.assertTrue((root / 'house-porch_measure.json').is_file())
            self.assertEqual(len(observed['porches'][0]['columns']), 3)
            self.assertEqual([c['at'] for c in observed['porches'][0]['columns']],
                             [c['at'] for c in rebuilt['porches'][0]['columns']])
            (root / 'house-porch_measure.json').unlink()
            skipped, _, _ = build(replay)
            self.assertEqual(len(skipped['porches'][0]['columns']), 2)
            self.assertEqual([(w['from'], w['to']) for w in observed['walls']],
                             [(w['from'], w['to']) for w in skipped['walls']])
            self.assertEqual([(o['at'], o['width'], o['head']) for o in observed['openings']],
                             [(o['at'], o['width'], o['head']) for o in skipped['openings']])
            self.assertTrue(any('Missing optional recording house-porch_measure' in note for note in replay.notes))

            def failed_read(*args, **kwargs):
                raise TimeoutError('timeout with token=fake-value')
            fallback, _, state = build(failed_read)
            self.assertEqual(len(fallback['porches'][0]['columns']), 2)
            events = [event.get('text', '') for event in state['events']]
            self.assertTrue(any('Porch photos could not be measured' in event and 'token=[redacted]' in event
                                for event in events))
            draft = next(step for step in state['steps'] if step['kind'] == 'draft')
            cache = json.loads(twin_build._cache_path(state, draft).read_text(encoding='utf8'))
            self.assertNotIn('porch_measurements', cache['roof_blocks'])
            self.assertTrue(cache['porch_measure_pending'])


if __name__ == '__main__':
    unittest.main()
