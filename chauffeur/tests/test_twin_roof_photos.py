"""Roof marks from invented cameras and buildings."""
from copy import deepcopy
import base64
from io import BytesIO
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import twin_photo_metrology as camera, twin_roof_photos as roof


SIZE = (1400, 960)
HOUSE = {
    'levels': [{'id': 'down', 'elevation': 0, 'ceiling': 9,
                'outline': [[0, 0], [40, 0], [40, 24], [0, 24]]}],
    'walls': [{'id': 'front', 'level': 'down', 'exterior': True, 'from': [0, 0], 'to': [40, 0]},
              {'id': 'left', 'level': 'down', 'exterior': True, 'from': [0, 24], 'to': [0, 0]}],
    'openings': [{'id': f'w{i}', 'kind': 'window', 'wall': wall, 'at': at,
                  'width': 3.5, 'sill': 2, 'head': 7}
                 for i, (wall, at) in enumerate([('front', 6), ('front', 18), ('front', 32),
                                                  ('left', 7), ('left', 17)])],
}
A = {'id': 'A', 'rect': [0, 0, 40, 24], 'level': 'down', 'storey': 'lower', 'plate': 9}
ATTIC = {**HOUSE, 'levels': [*HOUSE['levels'], {'id': 'up', 'elevation': 10, 'ceiling': 8,
                                               'outline': [[0, 8], [40, 8], [40, 17], [0, 17]]}]}
SPAN = [
    {**A, 'rect': [0, 8, 40, 17], 'level': 'up', 'storey': 'upper', 'plate': 18},
    {**A, 'id': 'B', 'rect': [0, 0, 40, 8]},
    {**A, 'id': 'C', 'rect': [0, 17, 40, 24]},
]


def pose(x=-30, y=-46):
    d = math.hypot(16 - x, 8 - y)
    return np.array([1.1, x, y, 6, math.atan2(16 - x, 8 - y), math.atan2(7, d), 0.])


def marks(context, params, *, index=0, points=((0, 12, 17), (40, 12, 17)),
          ends=(True, True), ids=('A',), eave=None, peak=None, noise=None):
    def pixels(world):
        xy = camera.project(params, world, SIZE)
        return (xy if noise is None else xy + noise.normal(0, 2, xy.shape)).tolist()

    mark = {'blocks': list(ids)}
    if points:
        mark['ridge'] = {'points': pixels(points), 'ends_seen': list(ends)}
    if eave:
        mark['eaves'] = [{'side': 'front', 'points': pixels(eave)}]
    if peak:
        mark['peak'] = {'side': peak[0], 'point': pixels([peak[1]])[0]}
    openings = [{'id': r['id'], 'corners': pixels(r['corners'])} for r in context['openings']]
    return {'photo': index, 'openings': openings, 'roofs': [mark], 'breaks': []}


def run(context, *photos, extra=None):
    return roof.recommendations(context, {'photos': photos, 'unsupported': []},
                                photo_sizes=[SIZE] * len(photos),
                                photo_numbers=[str(i + 1) for i in range(len(photos))],
                                extra_openings=extra)[0]


class RoofPhotos(unittest.TestCase):
    def test_overlay_prefers_facade_camera_without_porch_marks(self):
        ctx = roof.contexts(HOUSE, [A])
        buf = BytesIO()
        Image.new('RGB', SIZE).save(buf, 'JPEG')
        photo = {'b64': base64.b64encode(buf.getvalue()).decode('ascii')}
        params = pose()
        window_camera = [params[0]*SIZE[0], *params[1:], SIZE[0]/2+17, SIZE[1]/2-12]
        seen = []
        def draw(raster, cam, blocks):
            seen.append(cam)
            return raster.convert('RGB')
        with patch.object(roof, '_fit_camera', side_effect=AssertionError('must reuse window camera')):
            with patch.object(roof, 'overlay', side_effect=draw):
                images, indices = roof.photo_overlays(ctx, [photo], [SIZE], {},
                    {0: {'used': True, 'camera': window_camera}})
        self.assertEqual(indices, [0])
        self.assertEqual(len(images), 1)
        np.testing.assert_allclose(seen[0].params, params)
        np.testing.assert_allclose(seen[0].principal, window_camera[7:])

    def test_internal_wall_top_edges_are_omitted(self):
        blocks = [A, {**A, 'id': 'B', 'rect': [40, 0, 60, 24]}]
        edge = ((40, 0, 9), (40, 24, 9))
        self.assertTrue(roof._internal_edge(A, blocks, *edge))
        cam = roof._facade_camera({'used':True,'camera':[1400,80,-40,6,0,0,0,700,480]}, SIZE)
        with patch.object(roof, '_visible_edge', return_value=((20,20),(60,20))) as project_edge:
            annotated = roof.overlay(Image.new('RGB',SIZE), cam, blocks)
        self.assertIsNotNone(annotated)
        self.assertNotIn(edge, [call.args[1:] for call in project_edge.call_args_list])
        blocks[1]['plate'] = 8
        self.assertFalse(roof._internal_edge(A, blocks, *edge))
        blocks[1]['plate'] = 12
        blocks[1]['rect'] = [41, 0, 60, 24]
        self.assertFalse(roof._internal_edge(A, blocks, *edge))

    def test_uncertain_span_keeps_eave_veto_and_requires_two_claims(self):
        ctx = roof.contexts(ATTIC, SPAN)
        original = roof._combine
        for eave, reason, count, accepted in ((9, roof.MEASUREMENT_TOO_UNCERTAIN, 2, True),
                                             (10, roof.MEASUREMENT_TOO_UNCERTAIN, 2, True),
                                             (18, roof.MEASUREMENT_TOO_UNCERTAIN, 2, False),
                                             (9, 'the photos disagree', 2, False),
                                             (9, roof.MEASUREMENT_TOO_UNCERTAIN, 1, False)):
            with self.subTest(eave=eave, reason=reason, count=count):
                def combine(values):
                    if all(v > 20 for v, error in values):
                        raise ValueError(reason)
                    return original(values)
                photos = [marks(ctx, pose(), index=i, ids=('A', 'B', 'C'),
                                points=((0,12,23),(40,12,23)),
                                eave=((0,0,eave),(40,0,eave))) for i in range(count)]
                with patch.object(roof, '_combine', side_effect=combine):
                    result = run(ctx, *photos)
                self.assertEqual(bool(result['unmeasured_spans']), accepted, result)

    def test_overlay_clips_edges_and_keeps_labels_separate(self):
        size = (320, 200)
        raster = Image.new('RGB', size, '#708090')
        cam = camera.Camera(np.array([1., 0., 0., 5., 0., 0., 0.]), size, None, [], [], 0, {})
        blocks = [
            {**A, 'rect': [-2, 15, 2, 18]},
            {**A, 'id': 'B', 'rect': [-2, 16, 2, 19]},
            {**A, 'id': 'C', 'rect': [-2, -18, 2, -15]},
            {**A, 'id': 'D', 'rect': [50, 10, 55, 12]},
            {**A, 'id': 'E', 'rect': [1, -2, 2, 10], 'plate': 5.5},
        ]
        boxes = []
        rectangle = ImageDraw.ImageDraw.rectangle

        def capture(draw, box, **kwargs):
            boxes.append(box)
            return rectangle(draw, box, **kwargs)

        with patch.object(ImageDraw.ImageDraw, 'rectangle', capture):
            result = roof.overlay(raster, cam, blocks)
        self.assertEqual(len(boxes), 3)
        for x0, y0, x1, y1 in boxes:
            self.assertTrue(0 <= x0 <= x1 < size[0] and 0 <= y0 <= y1 < size[1])
        for i, a in enumerate(boxes):
            for b in boxes[:i]:
                self.assertTrue(a[0] > b[2] or b[0] > a[2] or a[1] > b[3] or b[1] > a[3])
        self.assertNotEqual(result.tobytes(), raster.tobytes())
        self.assertEqual(raster.getpixel((160, 20)), (112, 128, 144))
        self.assertIsNone(roof.overlay(raster, cam, blocks[2:4]))

    def test_no_overlay_when_wall_tops_are_outside_frame(self):
        ctx = roof.contexts(HOUSE, [{**A, 'rect': [-40, -80, -36, -76]}])
        buffer = BytesIO()
        Image.new('RGB', SIZE).save(buffer, 'JPEG')
        image = {'b64': base64.b64encode(buffer.getvalue()).decode('ascii')}
        self.assertEqual(roof.photo_overlays(ctx, [image], [SIZE], {0: marks(ctx, pose())['openings']}), ([], []))

    def test_guessed_shed_requires_a_peak_or_two_eaves_to_change_form(self):
        from services import twin_build, twin_roof_derive
        for plan, peak, expected in (
                ({'kind': 'shed', 'low_side': 'y0'}, None, 'shed'),
                ({'kind': 'shed', 'low_side': 'y0'}, ('left', (0, 12, 17)), 'gable'),
                ({'kind': 'flat'}, None, 'gable')):
            with self.subTest(plan=plan, peak=peak):
                plan = {**plan, 'pitch_source': 'default'}
                profiles = twin_build._roof_photo_blocks([A], {}, {'A': plan}, [], [])
                ctx = roof.contexts(HOUSE, profiles)
                points = ((0, 24, 17), (40, 24, 17)) if expected == 'shed' else ((0, 12, 17), (40, 12, 17))
                data = run(ctx, marks(ctx, pose(), points=points, peak=peak))
                sections, flags = twin_roof_derive.derive_roof([A], {}, {'A': plan}, [], data)
                self.assertEqual(sections[0]['kind'], expected)
                if expected == 'shed':
                    self.assertAlmostEqual(sections[0]['pitch'], 4, delta=.1)
                else:
                    self.assertTrue(any('guessed ' + plan['kind'] in f['text'] for f in flags), flags)

    def test_shared_roof_flag_names_the_evidence_that_blocked_it(self):
        for evidence, expected in (
                ({'guessed_shed': True}, 'the photos do not rule out separate shed roofs'),
                ({'plan_pitch': 8, 'guessed_shed': True}, 'a drawn roof or a roof you edited')):
            with self.subTest(evidence=evidence):
                ctx = roof.contexts(ATTIC, [SPAN[0], {**SPAN[1], **evidence}, SPAN[2]])
                data = run(ctx, marks(ctx, pose(), points=((0, 12, 21), (40, 12, 21)),
                                      ids=('A', 'B', 'C'), eave=((6, 0, 9), (33, 0, 9))))
                self.assertFalse(data['merges'])
                self.assertIn(expected, data['flags'][0]['text'])

    def test_camera_candidates_keep_porch_marks_and_rank_fits(self):
        ctx = roof.contexts(HOUSE, [A])
        shot = marks(ctx, pose())
        good = shot['openings']
        bad = deepcopy(good)
        bad[0]['corners'], bad[1]['corners'] = bad[1]['corners'], bad[0]['corners']
        for porch, roofs in ((good, bad), (bad, good), (good[:2], good[2:])):
            with self.subTest(porch=len(porch), roof=len(roofs)):
                shot['openings'] = roofs
                block = run(ctx, shot, extra={0: porch})['blocks']['A']
                self.assertAlmostEqual(block['pitch'], 8, delta=.15)
        unusable = run(ctx, {**shot, 'openings': bad[:1]}, extra={0: good[:1]})
        self.assertFalse(unusable['blocks'])

    def test_partial_span_only_from_another_photo(self):
        ctx = roof.contexts(ATTIC, SPAN)
        main = marks(ctx, pose(), points=((0, 12, 21), (40, 12, 21)), ids=('A', 'B', 'C'),
                     eave=((6, 0, 9), (33, 0, 9)))
        other = marks(ctx, pose(), index=1, points=((0, 12, 21), (40, 12, 21)), ids=('A', 'B'))
        accepted = run(ctx, main, other)
        self.assertEqual(len(accepted['merges']), 1)
        self.assertEqual(len(accepted['flags']), 1)
        self.assertIn('one slope', accepted['flags'][0]['text'])
        self.assertNotIn('do not clearly show one roof', accepted['flags'][0]['text'])
        for height in (16, 26):
            with self.subTest(height=height):
                conflicting = marks(ctx, pose(), index=1, points=((0, 12, height), (40, 12, height)),
                                    ids=('A', 'B'))
                self.assertFalse(run(ctx, main, conflicting)['merges'])
        sideways = marks(ctx, pose(), index=1, points=((20, 1, 21), (20, 16, 21)), ids=('A', 'B'))
        self.assertFalse(run(ctx, main, sideways)['merges'])
        unreadable = marks(ctx, pose(), index=1, points=None, ids=('A', 'B'))
        self.assertTrue(run(ctx, main, unreadable)['merges'])
        both = {**main, 'roofs': main['roofs'] + other['roofs']}
        self.assertFalse(run(ctx, both, other)['merges'])
        self.assertFalse(run(ctx, main, marks(ctx, pose(), index=1, ids=('A',)))['merges'])

    def test_hidden_end_covered_by_higher_block(self):
        for plate, gap, end_width, seen, expected in (
                (17, .5, .8, False, True), (9, .5, .8, False, False),
                (17, .51, .8, False, False), (17, .5, .79, False, False),
                (17, .5, .8, True, False)):
            with self.subTest(plate=plate, gap=gap, width=end_width, seen=seen):
                neighbor = {**A, 'id': 'D', 'rect': [-8, 0, -gap, 24 * end_width], 'plate': plate}
                ctx = roof.contexts(ATTIC, [*SPAN, neighbor])
                shot = marks(ctx, pose(), points=((9, 12, 21), (40, 12, 21)),
                             ends=(seen, True), ids=('A', 'B', 'C'), eave=((6, 0, 9), (33, 0, 9)))
                self.assertEqual(bool(run(ctx, shot)['merges']), expected)

    def test_pitch_limit_allows_only_its_measurement_error(self):
        ctx = roof.contexts(HOUSE, [A])
        for pitch, expected in ((2.9, 3), (14.1, 14), (1, None), (16, None)):
            with self.subTest(pitch=pitch):
                shot = marks(ctx, pose(), points=((0, 12, 9 + pitch), (40, 12, 9 + pitch)))
                result = run(ctx, shot)
                self.assertEqual(result['blocks'].get('A', {}).get('pitch'), expected)
                self.assertEqual(bool(result['notes']), expected is None)

    def test_guessed_ridge_and_ends_do_not_block_measured_span(self):
        from services.twin_build import _roof_photo_blocks

        plan = {'kind': 'hip', 'ridge': 'y', 'ends': {'x0': 'hip'}, 'pitch': 12}
        for evidence, expected in (({'pitch_source': 'default'}, True),
                                   ({'pitch_source': 'photos'}, True),
                                   ({'pitch_source': 'drawn'}, False),
                                   ({'pitch_source': 'elevation'}, False),
                                   ({'pitch_source': 'default', 'gambrel': {'break_ft': 4, 'lower_pitch': 20}}, False)):
            with self.subTest(evidence=evidence):
                profiles = _roof_photo_blocks(SPAN, {}, {'A': plan | evidence, 'B': {}, 'C': {}}, [], [])
                ctx = roof.contexts(ATTIC, profiles)
                shot = marks(ctx, pose(), points=((0, 12, 21), (40, 12, 21)), ids=('A', 'B', 'C'),
                             eave=((6, 0, 9), (33, 0, 9)))
                self.assertEqual(bool(run(ctx, shot)['merges']), expected)

    def test_gable_hip_occlusion_and_clipping(self):
        ctx = roof.contexts(HOUSE, [A])
        for points, seen, expected in [
            (((0, 12, 17), (40, 12, 17)), (True, True), {'x0': 'gable', 'x1': 'gable'}),
            (((9, 12, 17), (31, 12, 17)), (True, True), {'x0': 'hip', 'x1': 'hip'}),
            (((0, 12, 17), (32, 12, 17)), (True, False), {'x0': 'gable'}),
            (((5, 12, 17), (35, 12, 17)), (False, False), {}),
        ]:
            result = run(ctx, marks(ctx, pose(), points=points, ends=seen))['blocks']['A']
            self.assertAlmostEqual(result['pitch'], 8, delta=.15)
            self.assertEqual(result['ends'], expected)

    def test_no_porch_wrong_ids_and_fallback_marks(self):
        ctx = roof.contexts(HOUSE, [A])
        shot = marks(ctx, pose())
        extra = shot['openings']
        shot['openings'] = [{'id': 'unknown', 'corners': extra[0]['corners']}]
        self.assertFalse(run(ctx, shot)['blocks'])
        self.assertIn('A', run(ctx, shot, extra={0: extra})['blocks'])

    def test_gable_rake_overhang(self):
        ctx = roof.contexts(HOUSE, [A])
        for rake in (0, .5, 1):
            with self.subTest(rake=rake):
                shot = marks(ctx, pose(), points=((-rake, 12, 17), (40 + rake, 12, 17)))
                self.assertEqual(run(ctx, shot)['blocks']['A']['ends'], {'x0': 'gable', 'x1': 'gable'})

    def test_eave_overhang_at_measured_or_estimated_pitch(self):
        for pitch in (4, 8):
            for has_ridge in (False, True):
                with self.subTest(pitch=pitch, has_ridge=has_ridge):
                    ctx = roof.contexts(HOUSE, [{**A, 'pitch': 3 if has_ridge else pitch}])
                    height = 9 - pitch / 12
                    ridge = ((0, 12, 9 + pitch), (40, 12, 9 + pitch)) if has_ridge else None
                    shot = marks(ctx, pose(-16, -65), points=ridge, eave=((4, -1, height), (34, -1, height)))
                    self.assertFalse(run(ctx, shot)['flags'])
        ctx = roof.contexts(HOUSE, [A])
        for height, direction in ((6, 'lower'), (12, 'higher')):
            shot = marks(ctx, pose(), eave=((4, 0, height), (34, 0, height)))
            flag = run(ctx, shot)['flags'][0]['text']
            self.assertIn(f'the front eave looks {direction} than the wall top in the drawings', flag)

    def test_conflicting_views_and_shifted_eave(self):
        ctx = roof.contexts(HOUSE, [A])
        eave = ((4, 0, 12), (34, 0, 12))
        shot = marks(ctx, pose(), eave=eave)
        self.assertIn('eave', run(ctx, shot)['flags'][0]['text'])
        other = marks(ctx, pose(-23, -52), index=1, points=((0, 12, 22), (40, 12, 22)))
        result = run(ctx, shot, other)
        self.assertFalse(result['blocks'])
        self.assertEqual(len(result['flags']), 1)

    def test_shed_and_cross_gable(self):
        ctx = roof.contexts(HOUSE, [{**A, 'low_side': 'y0'}])
        shot = marks(ctx, pose(), points=((0, 24, 21), (40, 24, 21)))
        self.assertAlmostEqual(run(ctx, shot)['blocks']['A']['pitch'], 6, delta=.2)
        ctx = roof.contexts(HOUSE, [A])
        shot = marks(ctx, pose(), peak=('front', (20, 0, 15)))
        self.assertAlmostEqual(run(ctx, shot)['blocks']['A']['height'], 17, delta=.2)

    def test_two_heights_and_unresolved_camera(self):
        other = {**A, 'id': 'B', 'plate': 12, 'rect': [40, 0, 60, 24], 'ridge': 'x'}
        ctx = roof.contexts(HOUSE, [A, other])
        shot = marks(ctx, pose())
        shot['roofs'] += marks(ctx, pose(), points=((40, 12, 22), (60, 12, 22)), ids=('B',))['roofs']
        result = run(ctx, shot)['blocks']
        self.assertAlmostEqual(result['A']['height'], 17, delta=.2)
        self.assertAlmostEqual(result['B']['height'], 22, delta=.2)
        shot = marks(ctx, pose())
        covariance = np.zeros((7, 7))
        covariance[3, 3] = 4
        uncertain = camera.Camera(pose(), SIZE, covariance, [], [], 1, {})
        with patch.object(camera, 'solve_camera', return_value=uncertain):
            result = run(ctx, shot)
        self.assertFalse(result['blocks'])
        self.assertIn('too uncertain', result['flags'][0]['text'])

    def test_one_slope_and_each_merge_guard(self):
        def result(blocks=SPAN, *, ridge=21, eave=9, breaking=False, conflict=False):
            ctx = roof.contexts(ATTIC, blocks)
            first = marks(ctx, pose(), points=((0, 12, ridge), (40, 12, ridge)),
                          ids=('A', 'B', 'C'), eave=((6, 0, eave), (33, 0, eave)))
            if breaking:
                first['breaks'] = [['A', 'B']]
            if conflict:
                return run(ctx, first, marks(ctx, pose(), index=1, ids=('A',)))
            return run(ctx, first)

        merged = result()
        self.assertEqual([b['rect'] for b in merged['merges']], [A['rect']], merged)
        self.assertEqual(merged['merges'][0]['id'], 'A')
        self.assertAlmostEqual(merged['blocks']['A']['height'], 21, delta=.2)
        variants = [
            ('touch', [{}, {'rect': [0, 0, 40, 7.8]}, {}]),
            ('ridge extent', [{}, {'rect': [3, 0, 40, 8]}, {}]),
        ]
        offset = [{**SPAN[0], 'rect': [0, 2, 8, 4]}, {**SPAN[1], 'rect': [1, 0, 9, 2]}]
        self.assertIsNone(roof.span_block(offset, offset))
        for label, patches in variants:
            with self.subTest(label=label):
                blocks = [{**block, **patch} for block, patch in zip(SPAN, patches)]
                self.assertFalse(result(blocks)['merges'])
        for options in ({'eave': 17}, {'breaking': True}, {'conflict': True}, {'ridge': 15}):
            with self.subTest(options=options):
                rejected = result(**options)
                self.assertFalse(rejected['merges'], rejected)
                self.assertTrue(rejected['flags'])
        for patch in ({'protected': True}, {'plan_pitch': 4},
                      {'plan_kind': 'hip', 'plan_ridge': 'y'},
                      {'plan_ends': {'x0': 'hip'}}):
            blocks = deepcopy(SPAN)
            blocks[0].update(patch)
            self.assertFalse(result(blocks)['merges'])
        self.assertFalse(result([*SPAN, {**A, 'id': 'D', 'rect': [8, 8, 14, 14]}])['merges'])

    def test_shared_rake_estimated_forms_and_same_photo_conflict(self):
        from services.twin_build import _roof_photo_blocks
        estimates = {'A': {'kind': 'hip', 'ridge': 'x', 'pitch_source': 'default', 'pitch': 8},
                     'B': {'kind': 'shed', 'low_side': 'y0', 'pitch_source': 'default', 'pitch': 3},
                     'C': {'kind': 'shed', 'low_side': 'y1', 'pitch_source': 'default', 'pitch': 3}}
        blocks = _roof_photo_blocks(SPAN, {}, estimates, [], [])
        def measure(blocks, *, conflict=False, eave_y=-1, eave_height=8, left_rake=1, ends=(True, True), peak=None):
            ctx = roof.contexts(ATTIC, blocks)
            shot = marks(ctx, pose(), points=((-left_rake, 12, 21), (41, 12, 21)), ids=('A', 'B', 'C'),
                         eave=((6, eave_y, eave_height), (33, eave_y, eave_height)), ends=ends, peak=peak)
            if conflict:
                shot['roofs'].append(marks(ctx, pose())['roofs'][0])
            return run(ctx, shot)

        self.assertTrue(measure(SPAN)['merges'])
        self.assertFalse(measure(blocks)['merges'])
        self.assertTrue(measure(blocks, peak=('left', (0, 12, 21)))['merges'])
        self.assertTrue(measure(SPAN, left_rake=0)['merges'])
        self.assertFalse(measure(SPAN, left_rake=0, ends=(False, True))['merges'])
        self.assertFalse(measure(SPAN, eave_y=0, eave_height=13.2)['merges'])
        for form in ('shed', 'flat'):
            evidence = {**estimates, 'B': {**estimates['B'], 'kind': form, 'pitch_source': 'drawn', 'pitch': 12}}
            drawn = _roof_photo_blocks(SPAN, {}, evidence, [], [])
            self.assertFalse(measure(drawn)['merges'])
        rejected = measure(SPAN, conflict=True)
        self.assertFalse(rejected['merges'])
        self.assertTrue(any('the photos do not clearly show one roof here' in f['text']
                            for f in rejected['flags']))

    def test_camera_error_coverage(self):
        ctx = roof.contexts(HOUSE, [A])
        rng = np.random.default_rng(71)
        accepted = covered = 0
        for _ in range(120):
            params = pose(rng.uniform(-50, -15), rng.uniform(-65, -30))
            shot = marks(ctx, params, noise=rng)
            item = run(ctx, shot)['blocks'].get('A')
            if item:
                accepted += 1
                covered += abs(item['height'] - 17) <= item['error']
        print(f'95% height interval covered {covered}/{accepted} accepted cameras (120 attempted)')
        self.assertGreaterEqual(accepted, 100)
        self.assertGreaterEqual(covered / accepted, .9)


if __name__ == '__main__':
    unittest.main()
