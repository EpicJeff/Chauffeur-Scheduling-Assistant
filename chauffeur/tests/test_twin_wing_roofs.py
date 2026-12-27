"""Storey-and-a-half roofs built from invented blocks and photo marks."""
from copy import deepcopy
import os
from pathlib import Path
import sys
import tempfile
import unittest

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_wing_roofs_')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import twin_build as build, twin_roof_derive as derive, twin_roof_photos as photos, twin_wing_roofs
from test_twin_roof_photos import marks, pose, run, SPAN, ATTIC


def block(key, rect, upper=False):
    return dict(id=key, rect=rect, level='up' if upper else 'down',
                storey='upper' if upper else 'lower', plate=19 if upper else 9)


def section(rect, **changes):
    return dict(id='wing', rect=rect, kind='gable', ridge='x', plate=9,
                pitch=12, pitch_source='default') | changes


def derive_wing(blocks, sections, *, walls=(), openings=(), choices=(), protected=(), measured=None, floor=10):
    floors = {'down': 0, 'up': floor}
    evidence = build._block_roof_evidence(blocks, sections, lambda _: False, photos=False)
    merged, obs, covered = build._merge_photo_roofs(
        blocks, {}, choices, protected, measured, evidence, floors=floors,
        source_sections=sections, house={'walls': walls, 'openings': openings})
    evidence = build._merged_roof_evidence(merged, blocks, evidence, sections, lambda _: False,
                                           False, {s['id'] for s in (measured or {}).get('merges', [])})
    roofs, flags = derive.derive_roof(merged, obs, evidence, choices, measured)
    twin_wing_roofs.extend_valleys(merged, roofs, measured or {}, protected, choices)
    return merged, roofs, covered, flags


class WingRoofs(unittest.TestCase):
    def test_hip_end_window_must_clear_the_roof_plane(self):
        wing = block('wing', [8, 8, 40, 34], upper=True)
        carrier = section([0, 0, 48, 42], pitch=8)
        wall = dict(id='end', level='up', exterior=True, **{'from': [8, 8], 'to': [8, 34]})
        house = {'walls': [wall], 'openings': [dict(wall='end', at=13, width=3, head=7)]}
        for kind, ends, refused in (('gable', {}, False), ('hip', {}, True),
                                    ('gable', {'x0': 'hip'}, True), ('gable', {'x1': 'hip'}, False)):
            with self.subTest(kind=kind, ends=ends):
                self.assertEqual(twin_wing_roofs.opening_above(
                    {**carrier, 'kind': kind, 'ends': ends}, wing, house, {'up': 10}), refused)

    def test_camera_failure_needs_agreement_and_keeps_measurements_separate(self):
        context = photos.contexts(ATTIC, SPAN)
        context['blocks'] = [*SPAN, block('D', [40, 0, 52, 24])]
        claim = {'openings': [], 'roofs': [{'blocks': ['A', 'B', 'C']}], 'breaks': []}
        a, b, c = ({**deepcopy(claim), 'photo': i} for i in range(3))
        self.assertFalse(run(context, a).get('unmeasured_spans'))
        self.assertFalse(run(context, a, a).get('unmeasured_spans'))
        result = run(context, a, b)
        self.assertEqual(result['blocks'], {})
        self.assertEqual(result['merges'], [])
        self.assertEqual(len(result.get('unmeasured_spans', [])), 1)
        _, roofs, covered, flags = derive_wing(
            SPAN, [section([0, 0, 40, 24], pitch=10)], measured=result)
        self.assertEqual(len(roofs), 1)
        self.assertEqual(len(covered), 1)
        self.assertEqual(sum('I could not measure it' in f['text'] for f in flags), 1)
        self.assertEqual(len(run(context, a, b, {**c, 'breaks': [['A', 'D']]}).get('unmeasured_spans', [])), 1)
        for contrary in ({**c, 'breaks': [['B', 'C']]},
                         {**c, 'roofs': [{'blocks': ['A', 'D']}]},
                         marks(context, pose(), index=2, ids=('A',),
                               points=((0, 12.5, 22), (40, 12.5, 22)))):
            self.assertFalse(run(context, a, b, contrary).get('unmeasured_spans'))
        drawn = deepcopy(context)
        drawn['blocks'][1]['plan_kind'] = 'shed'
        self.assertFalse(run(drawn, a, b).get('unmeasured_spans'))
        measured = marks(context, pose(), index=2, ids=('A', 'B', 'C'),
                         points=((0, 12, 20), (40, 12, 20)),
                         eave=((0, 0, 9), (40, 0, 9)))
        result = run(context, a, b, measured)
        self.assertEqual(len(result['merges']), 1)
        self.assertFalse(result.get('unmeasured_spans'))

    def test_draft_low_plate_in_both_axes_and_forms(self):
        for ridge in ('x', 'y'):
            for kind in ('gable', 'hip'):
                with self.subTest(ridge=ridge, kind=kind):
                    blocks = [block('A', [0, 6, 28, 18], True),
                              block('B', [0, 0, 28, 6]), block('C', [0, 18, 28, 24])]
                    raw = section([0, 0, 28, 24], kind=kind, ridge=ridge, pitch_source='drawn')
                    if ridge == 'y':
                        for item in [*blocks, raw]:
                            x0, y0, x1, y1 = item['rect']
                            item['rect'] = [y0, x0, y1, x1]
                    _, roofs, covered, flags = derive_wing(blocks, [raw], floor=5 if kind == 'hip' else 10)
                    self.assertEqual(len(roofs), 1)
                    self.assertEqual(roofs[0]['ridge'], ridge)
                    self.assertEqual(roofs[0]['kind'], kind)
                    self.assertEqual(len(covered), 1)
                    self.assertEqual(sum('drawing notes' in f['text'] for f in flags), 1)
                    for wrong in ({'plate': 19}, {'plate': 14}, {'dormer_of': 'other'}):
                        self.assertEqual(len(derive_wing(blocks, [raw | wrong])[0]), 3)
                    missing = {k: v for k, v in raw.items() if k != 'plate'}
                    self.assertEqual(len(derive_wing(blocks, [missing])[0]), 3)
                    self.assertEqual(len(derive_wing(blocks[1:], [raw])[0]), 2)

    def test_extended_eaves_clear_and_lower_gable_meets_slope(self):
        blocks = [block('A', [0, 8, 24, 22], True), block('B', [0, 4, 24, 8]),
                  block('C', [-4, -6, 24, 4]), block('D', [-4, 22, 24, 34]),
                  block('E', [24, 0, 50, 26], True)]
        raw = section([0, 4, 24, 22], pitch=8)
        main = section(blocks[-1]['rect'], plate=19, pitch_source='drawn',
                       ends={'x0': 'gable', 'x1': 'gable'})
        cross = section(blocks[2]['rect'], ridge='y', pitch=5, pitch_source='drawn',
                        ends={'y0': 'gable', 'y1': 'gable'})
        merged, roofs, covered, flags = derive_wing(blocks, [raw, main, cross])
        wing = next(b for b in merged if b.get('members'))
        self.assertEqual(wing['rect'], [0, 0, 24, 26])
        inherited = next(s for s in roofs if s['id'] == f"roof-{wing['id']}")
        self.assertEqual((inherited['pitch'], inherited['pitch_source']), (12, 'default'))
        self.assertEqual(sum("I used the main roof's pitch." in f['text'] for f in flags), 1)
        front = next(s for s in roofs if s['id'] == 'roof-C')
        self.assertGreater(front['rect'][3], 4)
        self.assertEqual(front['block'], blocks[2]['rect'])
        carrier = next(s for s in roofs if s['id'] == f"roof-{wing['id']}")
        centre, height = derive._ridge(front)
        self.assertAlmostEqual(height, min(a * centre + b * front['rect'][3] + c
                                           for a, b, c in twin_wing_roofs._planes(carrier)))
        self.assertEqual(len(covered), 1)
        self.assertEqual(sum('lined its eaves' in f['text'] for f in flags), 1)
        wall = dict(id='window-wall', level='up', exterior=True, **{'from': [0, 22], 'to': [24, 22]})
        window = dict(wall=wall['id'], at=10, width=3, head=7, src={'step': 'draft_tiles-1'})
        gable_wall = dict(wall, **{'from': [0, 8], 'to': [0, 22]})
        distant = [*blocks]
        distant[2] = block('C', [-4, -14, 24, 4])
        distant[-1] = block('E', [24, -10, 50, 26], True)
        for altered, opts in ((blocks[:-1], {}), (blocks[:3] + blocks[4:], {}),
                              (blocks, {'walls': [wall], 'openings': [window]}),
                              (blocks, {'choices': [section(blocks[0]['rect'], plate=19)]}),
                              (blocks, {'protected': [section([0, -1, 24, 2])]}),
                              (blocks, {'protected': [section(wing['rect'])]}),
                              (blocks, {'protected': [section([0, -1, 24, 2], block=blocks[0]['rect'])]}),
                              (distant, {}),
                              (blocks, {'measured': {'breaks': [['A', 'B']]}})):
            self.assertFalse(any(b.get('members') for b in
                                 derive_wing(altered, [raw, main, cross], **opts)[0]))
        for sheet, body, want in ((raw | {'pitch': 13, 'pitch_source': 'drawn'}, main, 13),
                                  (raw | {'pitch': 12, 'pitch_source': 'photos'}, main | {'pitch': 8}, 12)):
            _, roofs, _, _ = derive_wing(blocks, [sheet, body, cross], walls=[gable_wall], openings=[window])
            wing_roof = next(s for s in roofs if s['rect'] == wing['rect'])
            self.assertEqual(wing_roof['pitch'], want)
        edited = section(wing['rect'], pitch=7)
        _, roofs, covered, flags = derive_wing(blocks, [raw, main, cross], choices=[edited])
        self.assertEqual(next(s for s in roofs if s['rect'] == wing['rect'])['pitch'], 7)
        self.assertFalse(covered)
        self.assertFalse(any('drawing notes' in f['text'] for f in flags))

    def test_roof_warning_uses_clearance_allowance_only_at_ground_wall_top(self):
        from services.twin_roof_issues import roof_issues

        covered = [('wing', 'up', [0, 4.5, 24, 15.5])]
        wall = dict(id='wall', level='up', exterior=True, height=8,
                    **{'from': [0, 4.5], 'to': [24, 4.5]})
        wing = section([0, 0, 24, 20], pitch=12)
        house = dict(levels=[dict(id='down', elevation=0, ceiling=9),
                             dict(id='up', elevation=10, ceiling=8)],
                     walls=[wall], roof={'sections': [wing]})
        self.assertFalse(roof_issues(house, covered=covered))
        wing.update(plate=6, rect=[0, -3, 24, 23])
        self.assertTrue(any(i['kind'] == 'upper_walls_cut' for i in roof_issues(house, covered=covered)))

    def test_cross_gable_lengthens_until_a_person_changes_its_area(self):
        from services import twin_model_roofs

        front = block('cross', [-4, -6, 24, 4])
        wing = block('wing', [0, 0, 24, 26]) | {'wing_strips': [[0, 0, 24, 4]], 'members': ['up', 'strip']}
        carrier = section(wing['rect'], level='down')
        original = section(front['rect'], block=front['rect'], level='down', ridge='y', pitch=6,
                           pitch_source='person', src={'person': True})
        derived = deepcopy(original)
        twin_wing_roofs.extend_valleys([front, wing], [derived, carrier], {}, [original])
        self.assertGreater(derived['rect'][3], front['rect'][3])
        model = twin_model_roofs.from_section(derived)
        reopened, = twin_model_roofs.to_sections(model)
        self.assertEqual(twin_model_roofs.choice_block(reopened), front['rect'])
        for point in model['area'][2:]:
            point[1] += .25
        authored, = twin_model_roofs.to_sections(model)
        self.assertIsNone(twin_model_roofs.choice_block(authored))
        derived_again = deepcopy(original)
        twin_wing_roofs.extend_valleys([front, wing], [derived_again, carrier], {}, [authored])
        self.assertEqual(derived_again['rect'], front['rect'])

    def test_build_rerun_reread_and_refit_keep_choice_and_deletion(self):
        from services import twin_edit, twin_place, twin_store
        from test_twin_build_draft import DraftReader
        from test_twin_build_roof_blocks import _attic_draft, _attic_sources, engine_tests

        building = _attic_draft()
        source = section([0, 0, 40, 24], pitch=10, pitch_source='drawn', level='down', overhang=1)
        building['roof']['sections'] = [source]
        _attic_sources(building)
        reader = DraftReader(answer={'building': building})

        def run_build():
            bid = build.start({'part': 'house', 'compose': False}, reader=reader, inline=True)
            state = engine_tests._accept_all(bid)
            self.assertEqual(state['state'], 'done')
            return bid

        def house():
            return next(h for h in twin_store.current()['buildings'] if h['id'] == 'house')

        def carrier(pitch=10):
            roofs = house()['roof']['sections']
            self.assertEqual(len(roofs), 1)
            self.assertEqual((roofs[0]['rect'], roofs[0]['plate'], roofs[0]['pitch']), (source['rect'], 9, pitch))
            return roofs[0]

        run_build()
        carrier()
        bid = run_build()
        selected = carrier()
        build.reread(bid, 'draft', reader=reader, inline=True, confirm=True)
        self.assertEqual(engine_tests._accept_all(bid)['state'], 'done')
        selected = carrier()
        settled = house()
        self.assertEqual(sum('drawing notes' in f['text'] for f in settled['roof']['flags']), 1)
        twin_place.apply_survey(settled, {'projections': [{'side': 'front', 'feet': 3, 'label': '3 ft'}]},
                                {'offset': [0, 0], 'angle': 0})
        self.assertEqual(settled['roof']['sections'], [selected])
        twin_edit.save({'op': 'set', 'building': 'house', 'piece': selected['id'],
                        'field': 'pitch', 'value': 11}, 'tester')
        run_build()
        edited = carrier(11)
        twin_edit.save({'op': 'delete', 'building': 'house', 'id': edited['id']}, 'tester')
        run_build()
        self.assertFalse(house()['roof']['sections'])


if __name__ == '__main__':
    unittest.main()
