"""Offline scorer contracts, entirely invented geometry; run as a plain script."""
from copy import deepcopy
from itertools import permutations
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.twin_score import _match, _record, score, format_scorecard
from services import twin_model_bridge

ROOT = Path(__file__).resolve().parents[1]


def cli(*args, **kwargs):
    return subprocess.run(*args, cwd=ROOT, **kwargs)


def house():
    outline = [[0, 0], [30, 0], [30, 20], [20, 20], [20, 24], [0, 24]]
    walls = [dict(id=f'w{i}', level='L1', **{'from': a, 'to': b},
                  exterior=True, height=9)
             for i, (a, b) in enumerate(zip(outline, outline[1:] + outline[:1]))]
    walls.append(dict(id='inside', level='L1', **{'from': [10, 0], 'to': [10, 24]},
                      exterior=False, height=9))
    return dict(schema='chauffeur.twin.plan/2', units='ft', buildings=[dict(
        id='home', kind='main_house', name='Invented', position=[4, 7], rotation=0,
        levels=[dict(id='L1', elevation=0, ceiling=9, outline=outline)], walls=walls,
        openings=[dict(id='door', wall='w0', kind='door', at=5, width=3, sill=0, head=7)],
        rooms=[dict(id='room', level='L1', polygon=[[0, 0], [10, 0], [10, 20], [0, 20]])],
        roof=dict(sections=[dict(id='roof', kind='gable', ridge='x', rect=[0, 0, 30, 24],
                                 plate=9, pitch=8, overhang=0)]),
        porches=[dict(id='porch', polygon=[[0, -5], [10, -5], [10, 0], [0, 0]],
                      floor=0, columns=[dict(id='post:1', at=[1, -4], size=.5)])],
        stairs=[dict(id='stair', level='L1', **{'from': [12, 2], 'to': [12, 14]},
                     width=3, risers=15, rise_to=9)])], site={})


def features(result, index=0):
    return result['buildings'][index]['features']


class ScorerTests(unittest.TestCase):
    def test_maximum_matching_equal_quality_ties_are_order_independent(self):
        generated = [_record({'id': lid}) for lid in ('a', 'b', 'c')]
        hand = [_record({'id': lid}) for lid in ('x', 'y', 'z')]
        edges = {('a', 'x'), ('a', 'y'), ('a', 'z'), ('b', 'x'), ('c', 'x')}

        def quality(g, h):
            return 1 if (g['id'], h['id']) in edges else None

        for g in permutations(generated):
            for h in permutations(hand):
                for _ in range(2):
                    stats, pairs = _match(g, h, quality, .8, 3, maximize_count=True)
                    self.assertEqual(stats['matched'], 2)
                    self.assertEqual([(g[i]['id'], h[j]['id']) for i, j in pairs], [('a', 'y'), ('b', 'x')])

    def test_found_is_independent_of_width_sill_and_head(self):
        h, g = house(), house()
        g['buildings'][0]['openings'][0].update(width=5, sill=1, head=8, at=6.5)
        result = score(g, h)
        fs = features(result)
        self.assertEqual(fs['openings']['f1'], 1)
        sizes = fs['opening_sizes']
        self.assertNotIn('bar', sizes)
        self.assertEqual((sizes['matched'], sizes['pairs'], sizes['metric']), (0, 1, 0))
        self.assertFalse(sizes['scored'])
        self.assertNotIn('pass', sizes)
        self.assertTrue(result['buildings'][0]['pass'])
        self.assertTrue(result['pass'])
        self.assertTrue(score(h, h)['pass'])
        for attr, values in [('width', '5.0 vs 3.0'), ('sill', '1.0 vs 0.0'), ('head', '8.0 vs 7.0')]:
            self.assertIn(attr+' '+values, sizes['worst'][0]['reason'])
        line = next(l for l in format_scorecard(result).splitlines() if l.startswith('opening_sizes '))
        self.assertIn('0.000', line)
        self.assertIn('info', line)

    def test_found_distance_boundary_is_one_and_a_half_feet(self):
        for distance, expected in [(1.5, 1), (1.501, 0)]:
            g, h = house(), house()
            g['buildings'][0]['openings'][0]['at'] += distance
            self.assertEqual(features(score(g, h))['openings']['matched'], expected)

    def test_found_prefers_two_valid_pairs_over_the_nearest_single_pair(self):
        g, h = house(), house()
        for plan, offsets in ((g, (6, 4.6)), (h, (5.9, 7.4))):
            b = plan['buildings'][0]
            b['openings'] = [dict(b['openings'][0], id=str(i), at=at, width=.5)
                             for i, at in enumerate(offsets)]
        self.assertEqual(features(score(g, h))['openings']['matched'], 2)

    def test_found_kind_compatibility_and_exact_kind_information(self):
        for generated in ('door', 'passage', 'bifold', 'slider'):
            for hand in ('door', 'passage', 'bifold', 'slider'):
                g, h = house(), house()
                g['buildings'][0]['openings'][0]['kind'] = generated
                h['buildings'][0]['openings'][0]['kind'] = hand
                fs = features(score(g, h))
                self.assertEqual(fs['openings']['matched'], 1, (generated, hand))
                self.assertEqual(fs['opening_sizes']['metric'], 1)
                self.assertEqual(fs['opening_sizes']['kind_exact'], float(generated == hand))
        for generated, hand in [('window', 'door'), ('garage', 'door'), ('window', 'garage')]:
            g, h = house(), house()
            g['buildings'][0]['openings'][0]['kind'] = generated
            h['buildings'][0]['openings'][0]['kind'] = hand
            self.assertEqual(features(score(g, h))['openings']['matched'], 0)
        # The internal scorer also accepts the historical generic opening kind.
        from tools.twin_score import _openings
        b = house()['buildings'][0]
        b['openings'][0]['kind'] = 'opening'
        walls = [dict(w, _level=0) for w in b['walls']]
        self.assertEqual(_openings(b, lambda p: p, walls, {'L1': 0})[0]['_kind'], 'door')

    def test_size_tolerance_is_a_quarter_foot_for_every_attribute(self):
        for attr in ('width', 'sill', 'head'):
            for delta, expected in [(.25, 1), (.251, 0)]:
                g, h = house(), house()
                g['buildings'][0]['openings'][0][attr] += delta
                fs = features(score(g, h))
                self.assertEqual(fs['openings']['matched'], 1)
                self.assertEqual(fs['opening_sizes']['metric'], expected, (attr, delta))

    def test_size_fraction_reports_found_pairs(self):
        h = house()
        h['buildings'][0]['openings'] = [dict(id=str(i), wall='w0', kind='door',
            at=2+i*1.2, width=3, sill=0, head=7) for i in range(20)]
        for bad in (3, 4):
            g = deepcopy(h)
            for opening in g['buildings'][0]['openings'][:bad]:
                opening['width'] = 3.5
            sizes = features(score(g, h))['opening_sizes']
            self.assertEqual(sizes['metric'], (20-bad)/20)
            self.assertFalse(sizes['scored'])

    def test_sizes_use_only_found_pairs_and_show_unscored_without_pairs(self):
        h = house()
        h['buildings'][0]['openings'].append(dict(h['buildings'][0]['openings'][0], id='missing', at=15))
        fs = features(score(house(), h))
        self.assertEqual((fs['opening_sizes']['matched'], fs['opening_sizes']['pairs']), (1, 1))
        g = house()
        g['buildings'][0]['openings'] = []
        result = score(g, h)
        self.assertEqual(features(result)['opening_sizes']['pairs'], 0)
        line = next(l for l in format_scorecard(result).splitlines() if l.startswith('opening_sizes '))
        self.assertIn('info', line)

    def test_gable_and_wall_openings_compare_on_the_sill_storey_both_directions(self):
        h = house()
        b = h['buildings'][0]
        b['levels'].append(dict(id='L2', elevation=10, ceiling=9, outline=deepcopy(b['levels'][0]['outline'])))
        b['walls'].append(dict(id='upper-end', level='L2', exterior=True, height=9,
                              **{'from': [0, 0], 'to': [0, 24]}))
        b['openings'] = [dict(id='upper-window', wall='upper-end', kind='window', at=12, width=3, sill=2, head=7)]
        g = deepcopy(h)
        g['buildings'][0]['openings'] = [dict(id='gable-window', gable='front', section='roof',
            kind='window', y=12, width=3, sill=3, head=8)]  # plate 9 + sill 3 = L2 + 2
        for generated, hand in ((g, h), (h, g)):
            fs = features(score(generated, hand))
            self.assertEqual(fs['openings']['matched'], 1, fs['openings'])
            self.assertEqual(fs['opening_sizes']['metric'], 1)

    def test_stacked_stairs_use_from_storey_before_plan_position(self):
        h = house()
        b = h['buildings'][0]
        b['levels'].append(dict(id='L2', elevation=10, ceiling=9,
                                outline=deepcopy(b['levels'][0]['outline'])))
        lower = b['stairs'][0]
        upper = dict(lower, id='upper-stair', level='L2', rise_to=20, risers=18,
                     **{'from': [12, 14], 'to': [12, 2]})
        b['stairs'].append(upper)
        g = deepcopy(h)
        g['buildings'][0]['stairs'].reverse()
        self.assertEqual(features(score(g, h))['stairs']['matched'], 2)
        g['buildings'][0]['stairs'].pop()
        self.assertEqual(features(score(g, h))['stairs']['matched'], 1)

    def test_no_reference_outlines_prints_not_scored_and_passes(self):
        h = house()
        h['buildings'][0]['levels'][0]['outline'] = []
        result = score(h, h)
        self.assertTrue(features(result)['outline']['pass'])
        line = next(l for l in format_scorecard(result).splitlines() if l.startswith('outline '))
        self.assertIn('not scored', line)
        self.assertNotIn('1.000', line)

    def test_empty_outline_rows_remain_a_scored_zero(self):
        from tools.twin_score import _building
        g, h = house()['buildings'][0], house()['buildings'][0]
        for b in (g, h):
            b.update(levels=[], walls=[], openings=[], rooms=[], stairs=[], porches=[], roof={'sections': []})
        row = _building(g, h, 3)
        outline = row['features']['outline']
        self.assertEqual(outline['metric'], 0)
        self.assertFalse(outline['pass'])
        card = format_scorecard(dict(buildings=[row], position_frame='invented', **{'pass': False}))
        line = next(l for l in card.splitlines() if l.startswith('outline '))
        self.assertIn('0.000', line)
        self.assertNotIn('not scored', line)

    def test_scorecard_columns_align_with_not_scored_metrics(self):
        h = house()
        h['buildings'][0]['levels'][0]['outline'] = []
        h['buildings'][0]['openings'] = []
        result = score(h, h)
        lines = format_scorecard(result).splitlines()
        header = next(l for l in lines if l.startswith('Feature '))
        bar_end = header.index('Bar')+len('Bar')
        kind_end = header.index('Kind exact')+len('Kind exact')
        for line in lines:
            if line.startswith(('outline ', 'opening_sizes ', 'rooms ')):
                name = line.split()[0]
                bar = line[bar_end-6:bar_end].strip()
                self.assertEqual(bar, '-' if name == 'opening_sizes' else f"{features(result)[name]['bar']:.2f}")
                self.assertEqual(line[kind_end-10:kind_end].strip(), '-')
                self.assertIn(line[kind_end+2:].split(';')[0],
                              ('info',) if name == 'opening_sizes' else ('PASS', 'FAIL'))

    def test_wall_coverage_ignores_segment_splits_for_both_classes(self):
        for exterior in (False, True):
            h, g = house(), house()
            for plan, split in ((h, 17.8), (g, 8)):
                b = plan['buildings'][0]
                b['walls'] = [dict(id=str(i), level='L1', exterior=exterior,
                    height=9, **{'from': [a, 0], 'to': [z, 0]})
                    for i, (a, z) in enumerate(((0, split), (split, 31)))]
                b['openings'] = []
            f = features(score(g, h))['exterior_walls' if exterior else 'interior_walls']
            self.assertEqual((f['precision'], f['recall'], f['metric']), (1, 1, 1), f)
            self.assertLess(f['segment_f1'], 1)
            self.assertTrue(f['pass'])
            self.assertEqual(f['worst'], [])

    def test_wall_coverage_rejects_offset_direction_and_level(self):
        h = house()
        h['buildings'][0]['walls'] = [dict(id='inside', level='L1', exterior=False,
            height=9, **{'from': [0, 10], 'to': [20, 10]})]
        h['buildings'][0]['openings'] = []
        for change in ('offset', 'angle', 'level'):
            g = deepcopy(h)
            b = g['buildings'][0]
            w = b['walls'][0]
            if change == 'offset':
                w.update({'from': [0, 12], 'to': [20, 12]})
            elif change == 'angle':
                w.update({'from': [10-10*math.cos(math.radians(15)), 10-10*math.sin(math.radians(15))],
                          'to': [10+10*math.cos(math.radians(15)), 10+10*math.sin(math.radians(15))]})
            else:
                b['levels'].append(dict(id='L2', elevation=10, ceiling=9, outline=[]))
                w['level'] = 'L2'
            f = features(score(g, h))['interior_walls']
            self.assertEqual(f['metric'], 0, (change, f))

    def test_wall_coverage_weights_lengths_and_lists_longest_uncovered_stretches(self):
        h, g = house(), house()
        for plan, lengths in ((h, (10, 2.1)), (g, (4, 2.1))):
            b = plan['buildings'][0]
            b['openings'] = []
            b['walls'] = [dict(id=str(i), level='L1', exterior=False, height=9,
                **{'from': [0, 5*i], 'to': [length, 5*i]}) for i, length in enumerate(lengths)]
        f = features(score(g, h, worst=1))['interior_walls']
        self.assertEqual(f['precision'], 1)
        # The 0.75 ft endpoint tolerance covers another three quarter-foot bins.
        self.assertAlmostEqual(f['recall'], (4.75+2.1)/12.1)
        self.assertEqual(len(f['worst']), 1)
        self.assertEqual(f['worst'][0]['side'], 'hand')
        self.assertAlmostEqual(f['worst'][0]['length_ft'], 5.25)
        self.assertEqual(f['worst'][0]['position'], [7.375, 0])
        self.assertIn('5.250 ft', format_scorecard(score(g, h)))

    def test_door_on_differently_split_carrier_matches(self):
        h, g = house(), house()
        for plan, split in ((h, 17.8), (g, 15.5)):
            b = plan['buildings'][0]
            b['walls'][0]['to'] = [split, 0]
            b['walls'].append(dict(b['walls'][0], id='right', **{'from': [split, 0], 'to': [30, 0]}))
            b['openings'][0].update(wall='right', at=22-split)
        self.assertEqual(features(score(g, h))['openings']['f1'], 1)

    def test_carrier_cannot_extrapolate_or_change_class(self):
        from tools.twin_score import _same_carrier
        a = dict(exterior=False, **{'from': [0, 0], 'to': [4, 0]})
        b = dict(exterior=False, **{'from': [5, 0], 'to': [10, 0]})
        self.assertFalse(_same_carrier(a, b, [3, 0], [6, 0]))
        b.update({'from': [0, 0], 'exterior': True})
        self.assertFalse(_same_carrier(a, b, [3, 0], [3, 0]))

    def test_null_state_and_place_are_absent(self):
        for state in (None, {'place': None}, {'place': {'buildings': None}}):
            with self.subTest(state=state):
                result = score(dict(model=house(), state=state), house())
                self.assertTrue(features(result)['openings']['pass'])

    def test_stacked_window_miss_prefers_same_level_width(self):
        h = house()
        b = h['buildings'][0]
        b['levels'].append(dict(id='L2', elevation=10.08, ceiling=9,
                                outline=deepcopy(b['levels'][0]['outline'])))
        b['walls'].append(dict(deepcopy(b['walls'][0]), id='upper-wall', level='L2'))
        b['openings'][0]['kind'] = 'window'
        b['openings'].append(dict(deepcopy(b['openings'][0]), id='upper-window', wall='upper-wall'))
        g = deepcopy(h)
        g['buildings'][0]['openings'][1].update(at=5.3, width=4)
        fs = features(score(g, h, worst=100))
        self.assertEqual(fs['openings']['matched'], 2)
        f = fs['opening_sizes']
        self.assertEqual(f['matched'], 1, f)
        self.assertEqual(len(f['worst']), 1, f)
        for miss in f['worst']:
            self.assertIn('width 4.0 vs 3.0', miss['reason'])
            self.assertNotIn('level ', miss['reason'])

    def test_stacked_missing_pieces_ignore_used_other_level(self):
        h = house()
        b = h['buildings'][0]
        b['levels'].append(dict(id='L2', elevation=10.08, ceiling=9,
                                outline=deepcopy(b['levels'][0]['outline'])))
        b['walls'].append(dict(deepcopy(b['walls'][0]), id='upper-wall', level='L2'))
        b['openings'].append(dict(deepcopy(b['openings'][0]), id='upper-opening', wall='upper-wall'))
        g = deepcopy(h)
        g['buildings'][0]['walls'].pop()
        g['buildings'][0]['openings'].pop()
        for feature, missing in (('exterior_walls', 'upper-wall'), ('openings', 'upper-opening')):
            f = features(score(g, h, worst=100))[feature]
            miss = next(m for m in f['worst'] if m['id'] == missing)
            if feature == 'exterior_walls':
                self.assertIn('no same-level, same-class wall', miss['reason'], f)
                self.assertEqual(miss['length_ft'], 30)
            else:
                self.assertEqual(miss['reason'], 'no eligible one-to-one match', f)

    def test_height_errors_do_not_cascade_to_upper_features(self):
        h = house()
        b = h['buildings'][0]
        b['levels'][0]['ceiling'] = 10
        b['levels'].append(dict(id='L2', elevation=11.08, ceiling=9,
                                outline=deepcopy(b['levels'][0]['outline'])))
        for name in ('walls', 'rooms', 'stairs'):
            for row in deepcopy(b[name]):
                row.update(id='upper-'+row['id'], level='L2')
                b[name].append(row)
        upper = deepcopy(b['openings'][0])
        upper.update(id='upper-door', wall='upper-w0')
        b['openings'].append(upper)
        g = deepcopy(h)
        g['buildings'][0]['levels'][0]['ceiling'] = 9
        g['buildings'][0]['levels'][1]['elevation'] = 10
        r = score(g, h, worst=0)
        fs = features(r)
        self.assertFalse(fs['levels']['pass'])
        rows = fs['levels']['levels']
        self.assertEqual(rows[0]['ceiling_error_ft'], -1)
        self.assertAlmostEqual(rows[1]['elevation_error_ft'], -1.08)
        for name in ('outline', 'exterior_walls', 'interior_walls', 'rooms', 'openings', 'stairs'):
            self.assertTrue(fs[name]['pass'], (name, fs[name]))
        text = format_scorecard(r)
        self.assertIn('L1 -> L1: elevation error +0.000 ft, ceiling error -1.000 ft', text)
        self.assertIn('L2 -> L2: elevation error -1.080 ft', text)

    def test_roof_vertical_shift_and_partial_coverage(self):
        h, g = house(), house()
        g['buildings'][0]['roof']['sections'][0]['plate'] += 1
        r = score(g, h)
        f = features(r)['roofs']
        self.assertFalse(f['pass'])
        self.assertEqual(f['surface_shifted']['metric'], 1)
        self.assertEqual(f['surface_shifted']['offset_ft'], 1)
        self.assertEqual(f['coverage'], 1)
        self.assertIn('surface_shifted 1.000 (offset +1.000 ft), coverage 1.000', format_scorecard(r))
        g['buildings'][0]['roof']['sections'][0].update(kind='flat', rect=[0, 0, 15, 24])
        h['buildings'][0]['roof']['sections'][0]['kind'] = 'flat'
        f = features(score(g, h))['roofs']
        self.assertEqual(f['coverage'], .5)
        self.assertEqual(f['surface_shifted']['metric'], .5)
        g['buildings'][0]['roof']['sections'] = []
        f = features(score(g, h))['roofs']
        self.assertEqual(f['coverage'], 0)
        self.assertIsNone(f['surface_shifted']['offset_ft'])
        self.assertEqual(f['surface_shifted']['metric'], 0)

    def test_miss_reasons_name_failed_rules_and_values(self):
        h = house()
        for feature, field, value, expected in (
                ('stairs', 'risers', 17, 'risers 17 vs 15'),
                ('openings', 'kind', 'window', 'kind window vs door'),
                ('openings', 'width', 4, 'width 4.0 vs 3.0'),
                ('openings', 'sill', 1, 'sill 1.0 vs 0.0'),
                ('porches', 'floor', .5, 'floor 0.5 vs 0.0'),
                ('dormers', 'width', 8, 'width 8.0 vs 6.0')):
            if feature == 'dormers':
                h = house()
                h['buildings'][0]['roof']['sections'].append(dict(id='d', kind='gable',
                    ridge='y', rect=[10, 0, 16, 12], dormer_of=[0, 0, 30, 24],
                    pitch=8, plate=13, overhang=0))
                h, _ = twin_model_bridge.assemble(h)
            g = deepcopy(h)
            g['buildings'][0][feature][0][field] = value
            checked_feature = 'opening_sizes' if feature == 'openings' and field in ('width', 'sill', 'head') else feature
            f = features(score(g, h))[checked_feature]
            self.assertEqual(f['matched'], 0, f)
            self.assertTrue(all(expected in m['reason'] for m in f['worst']), f)
        h, g = house(), house()
        g['buildings'][0]['stairs'][0].update({'from': [12, 14], 'to': [12, 2]})
        self.assertIn('direction', features(score(g, h))['stairs']['worst'][0]['reason'])
        g = house()
        g['buildings'][0]['rooms'][0]['polygon'] = [[0, 0], [6, 0], [6, 20], [0, 20]]
        self.assertIn('IoU 0.60', features(score(g, h))['rooms']['worst'][0]['reason'])
        g = house()
        g['buildings'][0]['openings'][0]['at'] = 7
        self.assertIn('distance 2.000', features(score(g, h))['openings']['worst'][0]['reason'])
        g['buildings'][0]['openings'][0]['at'] = 8.01
        self.assertEqual(features(score(g, h))['openings']['worst'][0]['reason'],
                         'no eligible one-to-one match')

    def test_level_pair_tolerance_and_placement_detail(self):
        from tools.twin_score import _level_pairs
        for delta, count in ((4, 1), (4.001, 0)):
            pairs = _level_pairs([dict(id='g', elevation=delta)], [dict(id='h', elevation=0)])
            self.assertEqual(sum(a is not None and b is not None for a, b in pairs), count)
        h, g = house(), house()
        g['buildings'][0]['rotation'] = 5
        # Keep the lot centroid exactly 3 ft away despite the rotation.
        from tools.twin_score import _centre, _turn
        c = _centre(h['buildings'][0]['levels'][0]['outline'])
        rotated = _turn(c, 5)
        g['buildings'][0]['position'] = [4+c[0]-rotated[0]+3, 7+c[1]-rotated[1]]
        r = score(g, h)
        f = features(r)['placement']
        self.assertAlmostEqual(f['distance'], 3)
        self.assertEqual(f['rotation_error'], 5)
        self.assertIn('position error 3.000 ft, rotation error 5.000 deg', format_scorecard(r))

    def test_roof_shift_uses_median_and_preserves_shape_errors(self):
        h, g = house(), house()
        h['buildings'][0]['roof']['sections'][0]['kind'] = 'flat'
        g['buildings'][0]['roof']['sections'] = [
            dict(id='a', kind='flat', rect=[0, 0, 20, 24], plate=10, overhang=0),
            dict(id='b', kind='flat', rect=[20, 0, 30, 24], plate=13, overhang=0)]
        f = features(score(g, h))['roofs']
        self.assertEqual(f['coverage'], 1)
        self.assertEqual(f['surface_shifted']['offset_ft'], 1)
        self.assertAlmostEqual(f['surface_shifted']['metric'], 2/3)
        self.assertFalse(f['pass'])

    def test_level_wall_and_duplicate_miss_reasons(self):
        h, g = house(), house()
        g['buildings'][0]['levels'].append(dict(id='L2', elevation=10, ceiling=9, outline=[]))
        g['buildings'][0]['rooms'][0]['level'] = 'L2'
        self.assertIn('level L2 vs L1', features(score(g, h))['rooms']['worst'][0]['reason'])
        g['buildings'][0]['walls'][0]['level'] = 'L2'
        self.assertIn('level L2 vs L1', features(score(g, h))['openings']['worst'][0]['reason'])
        g = house()
        g['buildings'][0]['walls'][-1]['to'] = [10, 12]
        self.assertIn('uncovered centreline stretch 11.250 ft',
                      features(score(g, h))['interior_walls']['worst'][0]['reason'])
        g = house()
        g['buildings'][0]['openings'].append(dict(deepcopy(g['buildings'][0]['openings'][0]), id='duplicate'))
        f = features(score(g, h))['openings']
        self.assertEqual(f['matched'], 1)
        self.assertIn('already used by one-to-one match', f['worst'][0]['reason'])

    def test_identical_and_pure(self):
        h = house()
        saved = deepcopy(h)
        r = score(h, h)
        self.assertTrue(r['pass'], format_scorecard(r))
        for f in features(r).values():
            self.assertEqual(f['metric'], 1, f)
            if f.get('scored', True):
                self.assertTrue(f['pass'])
        self.assertEqual(h, saved)
        self.assertEqual(score(h, h), r)

    def test_wall_miss(self):
        h, g = house(), house()
        w = g['buildings'][0]['walls'][1]
        w['from'] = [32, 0]
        w['to'] = [32, 20]
        fs = features(score(g, h))
        self.assertLess(fs['exterior_walls']['f1'], 1)
        self.assertEqual({m['side'] for m in fs['exterior_walls']['worst']}, {'hand', 'generated'})
        self.assertTrue(all(f['pass'] for k, f in fs.items() if k != 'exterior_walls' and f.get('scored', True)))

    def test_opening_removed(self):
        h, g = house(), house()
        g['buildings'][0]['openings'] = []
        f = features(score(g, h))['openings']
        self.assertEqual(f['recall'], 0)
        self.assertEqual(f['worst'][0]['id'], 'door')
        self.assertEqual(f['worst'][0]['position'], [5, 0])

    def test_roof_shape_and_partition(self):
        h, g = house(), house()
        g['buildings'][0]['roof']['sections'][0]['kind'] = 'hip'
        self.assertFalse(features(score(g, h))['roofs']['pass'])
        g = house()
        roof = g['buildings'][0]['roof']['sections'][0]
        roof['rect'][2] = 15
        other = deepcopy(roof)
        other.update(id='right', rect=[15, 0, 30, 24])
        g['buildings'][0]['roof']['sections'].append(other)
        self.assertEqual(features(score(g, h))['roofs']['metric'], 1)

    def test_mixed_roof_scores_below_matching_hips(self):
        mixed, hip = house(), house()
        mixed['buildings'][0]['roof']['sections'][0]['ends'] = {'x0': 'gable', 'x1': 'hip'}
        hip['buildings'][0]['roof']['sections'][0]['kind'] = 'hip'
        mixed_score = features(score(mixed, hip))['roofs']['metric']
        hip_score = features(score(hip, hip))['roofs']['metric']
        self.assertEqual(hip_score, 1)
        self.assertLess(mixed_score, hip_score)

    def test_placement(self):
        h, g = house(), house()
        g['buildings'][0]['position'][0] += 5
        fs = features(score(g, h))
        self.assertFalse(fs['placement']['pass'])
        self.assertTrue(all(f['pass'] for k, f in fs.items() if k != 'placement' and f.get('scored', True)))
        g['buildings'][0]['rotation'] = 90
        r = score(g, h)
        self.assertEqual(r['buildings'][0]['fit']['rotation'], 90)
        self.assertTrue(all(f['pass'] for k, f in features(r).items() if k != 'placement' and f.get('scored', True)))

    def test_placement_uses_survey_body_in_lot_frame(self):
        h, g = house(), house()
        building = g['buildings'][0]
        outline = [[0, 0], [41.75, 0], [41.75, 12.875], [11.625, 12.875], [11.625, 32.25], [0, 32.25]]
        building['levels'][0]['outline'] = outline
        origin = [58.625, 16.375]
        building.update(position=origin[:], rotation=0)
        building['survey_body'] = {'outline': [[x + origin[0], y + origin[1]] for x, y in outline], 'axis': 0}
        result = score(g, h)
        placement = features(result)['placement']
        self.assertTrue(placement['pass'], placement)
        self.assertEqual(placement['truth'], 'survey')
        self.assertGreater(placement['hand_distance'], 1)
        self.assertEqual(placement['hand_rotation_error'], 0)
        self.assertIn('hand rotation error 0.000 deg', format_scorecard(result))
        building['position'][1] += 1.125
        self.assertFalse(features(score(g, h))['placement']['pass'])
        building['position'][1] -= 1.125
        # Rotate about the body centroid to exercise rotation independently.
        from tools.twin_score import _centre, _turn
        centre = _centre(outline)
        for angle in (2.875, 90, 180, 270):
            with self.subTest(angle=angle):
                rotated = _turn(centre, angle)
                building.update(rotation=angle, position=[p + c - r for p, c, r in zip(origin, centre, rotated)])
                placement = features(score(g, h))['placement']
                self.assertAlmostEqual(placement['distance'], 0)
                self.assertFalse(placement['pass'], placement)
                self.assertEqual(placement['hand_rotation_error'], min(angle, 360 - angle))
                if angle % 90 == 0:
                    self.assertIn('heading', placement['worst'][0]['reason'])
        del building['survey_body']
        self.assertEqual(features(score(g, h))['placement']['truth'], 'hand')

    def test_survey_tie_uses_hand_above_quarter_foot_when_available(self):
        hand, generated = house(), house()
        building = generated['buildings'][0]
        building['position'][1] += 2.75
        px, py = building['position']
        outline = building['levels'][0]['outline']
        body = {'axis': 0, 'outline': [[px + x, py + y] for x, y in outline]}
        building['survey_body'] = body
        for shift, truth in ((None, 'survey'), ([0.15, 0.2], 'survey'), ([0.2, 0.2], 'hand'),
                             ([0, 2.75], 'hand')):
            with self.subTest(shift=shift):
                if shift is not None:
                    body['lot_tie_shift'] = shift
                result = score(generated, hand)
                placement = features(result)['placement']
                self.assertEqual(placement['truth'], truth)
                self.assertEqual(placement['pass'], truth == 'survey')
                line = next(line for line in format_scorecard(result).splitlines() if line.startswith('placement'))
                self.assertEqual('lot tie shift' in line, shift is not None)
        hand['buildings'][0]['levels'][0].pop('outline')
        placement = features(score(generated, hand))['placement']
        self.assertEqual(placement['truth'], 'survey')
        self.assertTrue(placement['pass'])

    def test_placement_uses_hand_for_a_survey_body_with_an_extra_porch(self):
        hand, generated = house(), house()
        building, = generated['buildings']
        x, y = building['position']
        ground = building['levels'][0]['outline']
        survey = dict(outline=[[x + a, y + b] for a, b in ground], axis=0, axis_period=360)
        building['survey_body'] = survey
        self.assertEqual(features(score(generated, hand))['placement']['truth'], 'survey')

        survey.update(outline=[[x + a, y + b] for a, b in
                              [[0, 0], [30, 0], [30, 34], [0, 34]]], axis=90)
        result = score(generated, hand)
        placement = features(result)['placement']
        self.assertTrue(placement['pass'], placement)
        self.assertEqual(placement['truth'], 'hand')
        self.assertEqual(placement['distance'], 0)
        self.assertEqual(placement['rotation_error'], 0)
        self.assertIn('(hand reference; survey body is a different shape)', format_scorecard(result))

        hand['buildings'][0]['levels'][0].pop('outline')
        result = score(generated, hand)
        placement = features(result)['placement']
        self.assertEqual(placement['truth'], 'survey')
        self.assertEqual(placement['rotation_error'], 90)
        self.assertNotIn('survey body is a different shape', format_scorecard(result))

    def test_placement_survey_area_limit(self):
        hand, generated = house(), house()
        building, = generated['buildings']
        x, y = building['position']
        building['levels'][0]['outline'] = [[0, 0], [25, 0], [25, 20], [0, 20]]
        for difference in (-.06, -.04, .04, .06):
            with self.subTest(difference=difference):
                width = 25 * (1 + difference)
                building['survey_body'] = dict(
                    outline=[[x, y], [x + width, y], [x + width, y + 20], [x, y + 20]], axis=0)
                placement = features(score(generated, hand))['placement']
                mismatch = abs(difference) > .05
                self.assertEqual(placement['truth'], 'hand' if mismatch else 'survey')
                self.assertEqual(placement.get('survey_shape_mismatch', False), mismatch)

        hand['buildings'][0]['levels'][0].pop('outline')
        placement = features(score(generated, hand))['placement']
        self.assertEqual(placement['truth'], 'survey')
        self.assertFalse(placement.get('survey_shape_mismatch'))

    def test_turned_survey_heading_with_traced_corners(self):
        from tools.twin_score import _turn

        square = [[-11.5, -11.375], [11.5, -11.375], [11.5, 11.375], [-11.5, 11.375]]
        oblong = [[-14.875, -9.625], [14.875, -9.625], [14.875, 9.625], [-14.875, 9.625]]
        notched = [*square[:3], [5.125, 11.375], [5.125, 7.625], [-.625, 7.625],
                   [-.625, 11.375], square[-1]]
        for outline, unresolved in ((square, True), (oblong, False), (notched, False)):
            with self.subTest(outline=outline):
                plan = house()
                building, = plan['buildings']
                for field in ('walls', 'openings', 'rooms', 'porches', 'stairs'):
                    building[field] = []
                building['roof']['sections'] = []
                building['levels'][0]['outline'] = outline
                page_angle = 13.125
                building.update(position=[33.875, 48.625], rotation=page_angle)
                hand = deepcopy(plan)
                building['rotation'] += 90
                x, y = building['position']
                traced = [p[:] for p in outline]
                traced[1][1] += .1875
                traced[2][0] -= .3125
                building['survey_body'] = {
                    'outline': [[round(x + a, 4), round(y + b, 4)]
                                for a, b in (_turn(point, page_angle) for point in traced)],
                    'axis': page_angle,
                }
                placement = features(score(plan, hand))['placement']
                self.assertEqual(placement['heading_unresolved'], unresolved, placement)
                self.assertEqual(placement['pass'], unresolved, placement)

    def test_ghosts_and_unpaired(self):
        h, g = house(), house()
        for name in ('walls', 'openings', 'rooms', 'porches', 'stairs'):
            p = deepcopy(g['buildings'][0][name][0])
            p.update(id='ghost', state='ghost')
            g['buildings'][0][name].append(p)
        self.assertTrue(score(g, h)['pass'])
        extra = deepcopy(h['buildings'][0])
        extra.update(id='shed', kind='shed', name='Shed')
        h['buildings'].append(extra)
        r = score(g, h)
        missing = next(b for b in r['buildings'] if b['hand'] == 'shed')
        self.assertEqual(missing['status'], 'missing_generated')
        self.assertTrue(all(f['recall'] == 0 and not f['pass']
                            for f in missing['features'].values() if f.get('scored', True)))

    def test_placement_heading_is_unresolved_for_noisy_nearly_square_rectangles(self):
        for width, depth, survey_width, survey_depth, angle, expected in (
                (16.625, 16.125, 15.875, 16.875, 0, True),
                (32.625, 18.875, 32.375, 19.125, 90, False)):
            with self.subTest(angle=angle):
                def outline(w, d):
                    return [[-w / 2, -d / 2], [w / 2, -d / 2], [w / 2, d / 2], [-w / 2, d / 2]]

                plan = house()
                building, = plan['buildings']
                for field in ('walls', 'openings', 'rooms', 'porches', 'stairs'):
                    building[field] = []
                building['roof']['sections'] = []
                building['levels'][0]['outline'] = outline(width, depth)
                building.update(position=[12.625, 28.625], rotation=0)
                hand = deepcopy(plan)
                building['rotation'] = angle
                x, y = building['position']
                building['survey_body'] = {
                    'outline': [[x + a, y + b] for a, b in outline(survey_width, survey_depth)], 'axis': 0,
                }
                result = score(plan, hand)
                placement = features(result)['placement']
                self.assertEqual(placement['pass'], expected, placement)
                self.assertEqual(placement['hand_rotation_error'], angle)
                line = next(row for row in format_scorecard(result).splitlines() if row.startswith('placement '))
                self.assertEqual('heading unresolved' in line, expected)
                if not expected:
                    self.assertIn('heading', placement['worst'][0]['reason'])

    def test_cli(self):
        h, g = house(), house()
        g['buildings'][0]['openings'] = []
        with tempfile.TemporaryDirectory(prefix='twin_score_') as tmp:
            root = Path(tmp)
            for name, plan in (('generated', g), ('hand', h)):
                (root / (name + '.json')).write_text(json.dumps(dict(format='chauffeur-house',
                    format_version=1, model=plan)), encoding='utf-8')
            args = [sys.executable, 'tools/twin_score.py', str(root / 'generated.json'),
                    str(root / 'hand.json'), '--json', str(root / 'score.json')]
            run = cli(args, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(json.loads((root / 'score.json').read_text()), score(g, h))
            self.assertIn('FAIL', run.stdout)
            before = (root / 'generated.json').read_bytes()
            protected = cli(args[:-1]+[str(root / 'generated.json')], capture_output=True, text=True)
            self.assertEqual(protected.returncode, 2)
            self.assertEqual((root / 'generated.json').read_bytes(), before)
            unwritable = cli(args[:-1]+[str(root / 'absent' / 'score.json')], capture_output=True, text=True)
            self.assertEqual(unwritable.returncode, 0)
            self.assertIn('cannot write report', unwritable.stderr)
            self.assertIn('scorecard: FAIL', unwritable.stdout)
            invalid = root / 'invalid.json'
            invalid.write_text('{"model": 3}', encoding='utf-8')
            malformed = cli([sys.executable, 'tools/twin_score.py', str(invalid),
                                        str(root / 'hand.json')], capture_output=True, text=True)
            self.assertEqual(malformed.returncode, 2)
            self.assertEqual(len(malformed.stderr.splitlines()), 1)
            args[2] = str(root / 'missing.json')
            run = cli(args, capture_output=True, text=True)
            self.assertEqual(run.returncode, 2)
            self.assertEqual(len(run.stderr.splitlines()), 1)

    def test_levels_and_level_scoping(self):
        h, g = house(), house()
        b = g['buildings'][0]
        b['levels'].append(dict(id='L2', elevation=10, ceiling=9,
                                outline=deepcopy(b['levels'][0]['outline'])))
        b['rooms'][0]['level'] = 'L2'
        fs = features(score(g, h))
        self.assertFalse(fs['levels']['pass'])
        self.assertFalse(fs['outline']['pass'])
        self.assertEqual(fs['rooms']['recall'], 0)

    def test_level_without_outline_on_both_sides_agrees(self):
        h, g = house(), house()
        for p in (h, g):
            p['buildings'][0]['levels'].append(dict(id='L2', elevation=10, ceiling=7, outline=[]))
        fs = features(score(g, h))
        self.assertEqual(fs['outline']['metric'], 1, fs['outline'])
        g['buildings'][0]['levels'][1]['outline'] = deepcopy(g['buildings'][0]['levels'][0]['outline'])
        outline = features(score(g, h))['outline']
        self.assertTrue(outline['pass'], outline)
        self.assertEqual(outline['metric'], 1)
        self.assertEqual(outline['levels'][1]['info'], 'hand has no outline')
        self.assertIn('hand has no outline', format_scorecard(score(g, h)))

    def test_one_to_one_and_worst_limit(self):
        h, g = house(), house()
        p = deepcopy(g['buildings'][0]['openings'][0])
        p['id'] = 'duplicate'
        g['buildings'][0]['openings'].append(p)
        f = features(score(g, h, worst=0))['openings']
        self.assertEqual(f['precision'], .5)
        self.assertEqual(f['worst'], [])

    def test_schema3_house_document(self):
        model, _ = twin_model_bridge.assemble(house())
        doc = dict(format='chauffeur-house', format_version=1, model=model)
        self.assertTrue(score(doc, doc)['pass'])
        with tempfile.TemporaryDirectory(prefix='twin_score_v3_') as tmp:
            path = Path(tmp) / 'house.json'
            path.write_text(json.dumps(doc), encoding='utf-8')
            run = cli([sys.executable, 'tools/twin_score.py', str(path), str(path)],
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn('scorecard: PASS', run.stdout)

    def test_dormer_surface_and_face(self):
        h = house()
        b = h['buildings'][0]
        b['roof']['sections'].append(dict(id='dormer', kind='gable', ridge='y',
            rect=[10, 0, 16, 12], dormer_of=[0, 0, 30, 24], pitch=8, plate=13, overhang=0))
        self.assertTrue(score(h, h)['pass'])
        g = deepcopy(h)
        g['buildings'][0]['roof']['sections'].pop()
        fs = features(score(g, h))
        self.assertEqual(fs['dormers']['recall'], 0)
        self.assertLess(fs['roofs']['metric'], 1)
        # The actual connected-house export must retain hosted dormer geometry.
        model, _ = twin_model_bridge.assemble(h)
        self.assertTrue(model['buildings'][0]['dormers'])
        self.assertTrue(score(model, model)['pass'])
        g = deepcopy(model)
        g['buildings'][0]['dormers'][0]['edge'] = 2
        self.assertFalse(features(score(g, model))['dormers']['pass'])

    def test_columns_stairs_and_floor_bars(self):
        h, g = house(), house()
        g['buildings'][0]['porches'][0]['columns'][0]['at'] = [8, -4]
        f = features(score(g, h))['porches']
        self.assertEqual(f['f1'], 1)
        self.assertEqual(f['columns']['f1'], 0)
        self.assertFalse(f['pass'])
        g = house()
        stair = g['buildings'][0]['stairs'][0]
        stair['from'], stair['to'] = stair['to'], stair['from']
        self.assertFalse(features(score(g, h))['stairs']['pass'])
        g = house()
        g['buildings'][0]['porches'][0]['floor'] = .3
        self.assertFalse(features(score(g, h))['porches']['pass'])

    def test_roof_frames_edges_and_kinds(self):
        from tools.twin_score import _roof_rows, _height
        for kind in ('flat', 'shed', 'gable', 'hip'):
            h = house()
            roof = h['buildings'][0]['roof']['sections'][0]
            roof.update(kind=kind, low_side='y0', edges=[dict(overhang_ft=.5)]*4,
                        roof_frame=dict(origin=[15, 12], angle=.1))
            self.assertTrue(score(h, h)['pass'], kind)
        h = house()
        roof = h['buildings'][0]['roof']['sections'][0]
        roof['ends'] = dict(x0='clip', x1='clip')
        self.assertTrue(score(h, h)['pass'])
        rows = _roof_rows(h['buildings'][0], lambda p: p)
        self.assertAlmostEqual(_height(rows, [0, 12])[0], 9+8*2/3)
        roof['kind'] = 'flat'
        self.assertEqual(_height(_roof_rows(h['buildings'][0], lambda p: p), [15, 12])[0], 9)
        roof.update(kind='shed', low_side='y0')
        self.assertEqual(_height(_roof_rows(h['buildings'][0], lambda p: p), [15, 12])[0], 17)

    def test_thresholds_and_duplicate_columns(self):
        h, g = house(), house()
        opening = g['buildings'][0]['openings'][0]
        opening.update(at=6.5, width=3.25, sill=.25, head=7.25)
        self.assertTrue(features(score(g, h))['openings']['pass'])
        self.assertEqual(features(score(g, h))['opening_sizes']['metric'], 1)
        opening['at'] = 6.501
        self.assertFalse(features(score(g, h))['openings']['pass'])
        g = house()
        g['buildings'][0]['levels'][0]['ceiling'] += .251
        self.assertFalse(features(score(g, h))['levels']['pass'])
        # Same polygon and floor do not hide false-positive columns.
        g = house()
        col = deepcopy(g['buildings'][0]['porches'][0]['columns'][0])
        col['id'] = 'post:2'
        g['buildings'][0]['porches'][0]['columns'].append(col)
        f = features(score(g, h))['porches']
        self.assertEqual(f['columns']['precision'], .5)
        self.assertFalse(f['pass'])

    def test_ghost_roofs_and_levels(self):
        h, g = house(), house()
        b = g['buildings'][0]
        roof = deepcopy(b['roof']['sections'][0])
        roof.update(id='ghost-roof', state='ghost', plate=100)
        b['roof']['sections'].append(roof)
        b['levels'].append(dict(id='ghost-level', state='ghost', elevation=99, ceiling=9))
        self.assertTrue(score(g, h)['pass'])

    def test_pairing_uses_kind_then_name_before_fallback(self):
        h, g = house(), house()
        extra = deepcopy(h['buildings'][0])
        extra.update(id='second', name='Second')
        h['buildings'].append(extra)
        g['buildings'].insert(0, deepcopy(extra))
        g['buildings'][1]['name'] = 'Renamed'
        r = score(g, h)
        self.assertTrue(r['pass'])
        self.assertEqual({(b['generated'], b['hand']) for b in r['buildings']},
                         {('home', 'home'), ('second', 'second')})
        g['buildings'].append(dict(deepcopy(extra), id='extra', kind='shed'))
        extra_row = next(b for b in score(g, h)['buildings'] if b['status'] == 'extra_generated')
        self.assertFalse(extra_row['pass'])

    def test_local_frame_change_and_small_refinement(self):
        from tools.twin_score import _turn, _add
        h, g = house(), house()
        b = g['buildings'][0]
        # Only the local geometry is reframed: unlike a lot rotation this
        # exercises fitting independent of the building rotation field.
        turn = lambda p: _add(_turn(p, -91), [3, 4])
        for l in b['levels']:
            l['outline'] = [turn(p) for p in l['outline']]
        for w in b['walls']:
            w['from'], w['to'] = turn(w['from']), turn(w['to'])
        for r in b['rooms']+b['porches']:
            r['polygon'] = [turn(p) for p in r['polygon']]
            for c in r.get('columns', []):
                c['at'] = turn(c['at'])
        for s in b['stairs']:
            s['from'], s['to'] = turn(s['from']), turn(s['to'])
        # A roof_frame rotates around its origin in radians; translation is
        # represented by translating its authored rectangle first.
        roof = b['roof']['sections'][0]
        roof['roof_frame'] = dict(origin=[3, 4], angle=math.radians(-91))
        roof['rect'] = [3, 4, 33, 28]
        r = score(g, h)
        self.assertAlmostEqual(r['buildings'][0]['fit']['residual'], 0)
        self.assertTrue(all(f['pass'] for k, f in features(r).items()
                            if k != 'placement' and f.get('scored', True)), format_scorecard(r))

    def test_A1_portable_place_metadata_and_legacy_kind(self):
        g, h = house(), house()
        g['buildings'][0]['name'] = 'Registry name'
        h['buildings'][0].pop('kind')
        doc = dict(model=h, state=dict(place=dict(buildings=[dict(
            id='home', name='Registry name', kind='main_house')])))
        before = deepcopy(doc)
        r = score(g, doc)
        self.assertTrue(r['pass'], format_scorecard(r))
        self.assertEqual(r['buildings'][0]['name'], 'Registry name')
        self.assertEqual(doc, before)
        for p in (g, h):
            p['buildings'][0]['id'] = 'main-house'
        self.assertTrue(score(g, h)['pass'])

    def test_A2_schema3_porch_and_separator_are_not_rooms_or_walls(self):
        h = house()
        h['buildings'][0]['levels'][0]['name'] = 'Main'
        h['buildings'][0]['rooms'][0]['polygon'] = [[0, 0], [10, 0], [10, 24], [0, 24]]
        h['buildings'][0]['rooms'].append(dict(id='room2', level='L1',
            polygon=[[10, 0], [30, 0], [30, 20], [20, 20], [20, 24], [10, 24]]))
        model, _ = twin_model_bridge.assemble(h)
        g = deepcopy(h)
        g['buildings'][0]['porches'] = []
        generated, _ = twin_model_bridge.assemble(g)
        fs = features(score(generated, model))
        self.assertFalse(fs['porches']['pass'])
        self.assertEqual(fs['rooms']['f1'], 1)
        self.assertEqual(fs['interior_walls']['f1'], 1)
        fs = features(score(model, h))
        self.assertEqual(fs['rooms']['f1'], 1)
        self.assertEqual(fs['interior_walls']['f1'], 1)

    def test_A3_arbitrary_lot_rotation_only_fails_placement(self):
        for hand_rotation in (0, 37.3):
            g, h = house(), house()
            h['buildings'][0]['rotation'] = hand_rotation
            g['buildings'][0].update(rotation=hand_rotation+5, position=[40, -12])
            r = score(g, h)
            self.assertEqual([k for k, f in features(r).items() if f.get('scored', True) and not f['pass']], ['placement'])
            self.assertAlmostEqual(r['buildings'][0]['fit']['rotation'], 5)
            self.assertAlmostEqual(r['buildings'][0]['fit']['residual'], 0)

    def test_A4_turning_stairs_ignore_pitch_and_have_area_centroids(self):
        from tools.twin_score import _plan, _stairs
        for path in ([[12, 2], [12, 8], [18, 8]], [[12, 2], [12, 8], [15, 8], [15, 2]]):
            h = house()
            h['buildings'][0]['stairs'][0].update(path=path, rise_to=12, risers=18)
            self.assertTrue(features(score(h, h))['stairs']['pass'])
        h = house()
        h['buildings'][0]['stairs'][0].update(path=[[12, 2], [12, 10], [18, 10]], rise_to=9)
        b = _plan(h)[0]['buildings'][0]
        stair = _stairs(b, lambda p: p, {'L1': 0})[0]
        # First flight: area 19.5 at (12,5.25); landing: 9 at
        # (12,10); second flight: 13.5 at (15.75,10).
        expected = [(19.5*12+9*12+13.5*15.75)/42,
                    (19.5*5.25+9*10+13.5*10)/42]
        for actual, value in zip(stair['_position'], expected):
            self.assertAlmostEqual(actual, value)
        g = deepcopy(h)
        g['buildings'][0]['stairs'] = []
        miss = features(score(g, h))['stairs']['worst'][0]
        self.assertEqual(miss['position'], stair['_position'])
        h['buildings'][0]['stairs'][0]['rise_to'] = 0
        self.assertTrue(features(score(h, h))['stairs']['pass'])

    def test_A5_schema3_default_wall_height_retains_openings(self):
        model, _ = twin_model_bridge.assemble(house())
        g = deepcopy(model)
        g['buildings'][0]['walls'][0].pop('height')
        r = score(g, model)
        self.assertEqual(features(r)['openings']['matched'], 1)
        self.assertEqual(features(r)['exterior_walls']['f1'], 1)
        self.assertFalse(any('Dropped wall' in n or 'Dropped opening' in n
                             for n in r['normalization_notes']['generated']))

    def test_A6_split_carrier_and_inferred_gable_level(self):
        h, g = house(), house()
        g['buildings'][0]['walls'][0].update(id='short', **{'to': [8, .2]})
        g['buildings'][0]['openings'][0]['wall'] = 'short'
        self.assertTrue(features(score(g, h))['openings']['pass'])
        self.assertTrue(features(score(h, g))['openings']['pass'])
        h['buildings'][0]['openings'].append(dict(id='gable-window', section='roof',
            gable='front', kind='window', y=12, width=3, sill=1, head=4))
        model, _ = twin_model_bridge.assemble(h)
        f = features(score(model, h))['openings']
        self.assertEqual(f['matched'], 2, f)
        self.assertEqual(f['f1'], 1)

    def test_A7_missing_basement_does_not_shift_upper_features(self):
        h = house()
        b = h['buildings'][0]
        b['levels'].append(dict(id='L2', elevation=10, ceiling=9,
                                 outline=deepcopy(b['levels'][0]['outline'])))
        for name in ('walls', 'rooms'):
            upper = deepcopy(b[name][0])
            upper.update(id='upper', level='L2')
            b[name].append(upper)
        g = deepcopy(h)
        b['levels'].insert(0, dict(id='B', elevation=-9, ceiling=9,
                                  outline=deepcopy(b['levels'][0]['outline'])))
        r = score(g, h)
        self.assertEqual([k for k, f in features(r).items() if f.get('scored', True) and not f['pass']],
                         ['levels', 'outline'])
        self.assertEqual([(l['generated'], l['hand']) for l in features(r)['outline']['levels']],
                         [(None, 'B'), ('L1', 'L1'), ('L2', 'L2')])
        from tools.twin_score import _level_pairs
        pairs = _level_pairs([dict(id='a', elevation=0), dict(id='b', elevation=.2)],
                             [dict(id='x', elevation=.19)])
        self.assertIn(('b', 'x'), [(a['id'] if a else None, b['id'] if b else None) for a, b in pairs])

    def test_A8_cli_rejects_nonfinite_json_in_one_line(self):
        with tempfile.TemporaryDirectory(prefix='twin_score_finite_') as tmp:
            path, out = Path(tmp)/'house.json', Path(tmp)/'report.json'
            for value in (math.nan, math.inf, -math.inf):
                h = house()
                h['buildings'][0]['levels'][0]['outline'][0][0] = value
                path.write_text(json.dumps(h), encoding='utf-8')
                run = cli([sys.executable, 'tools/twin_score.py', str(path), str(path), '--json', str(out)],
                          capture_output=True, text=True)
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertEqual(len(run.stderr.splitlines()), 1)
                self.assertIn('finite numbers', run.stderr)
                self.assertFalse(out.exists())

    def test_A9_proposal_and_idless_dormers(self):
        from tools.twin_score import _dormers
        h = house()
        h['buildings'][0]['roof']['sections'].append(dict(id='d', kind='gable', ridge='y',
            rect=[10, 0, 16, 12], dormer_of=[0, 0, 30, 24], pitch=8, plate=13, overhang=0))
        model, _ = twin_model_bridge.assemble(h)
        g = deepcopy(model)
        g['buildings'][0]['dormers'][0]['state'] = 'proposal'
        plain, _ = twin_model_bridge.assemble(house())
        self.assertEqual(features(score(g, plain))['dormers']['generated'], 0)
        from tools.twin_score import _plan
        b = _plan(model)[0]['buildings'][0]
        b['dormers'][0].pop('id')
        b['roof']['sections'] = [s for s in b['roof']['sections'] if not s.get('dormer_of')]
        self.assertEqual(len(_dormers(b, lambda p: p)), 1)

    def test_A10_none_outlines_and_missing_building_ids(self):
        h = house()
        h['buildings'][0].pop('id')
        self.assertTrue(score(h, h)['pass'])
        h['buildings'][0]['levels'][0]['outline'] = None
        r = score(h, h)
        self.assertEqual(features(r)['outline']['metric'], 1)
        self.assertFalse(features(r)['placement']['pass'])
        json.dumps(r, allow_nan=False)

    def test_A11_unpaired_submetrics_are_zero(self):
        h = house()
        h['buildings'][0]['porches'][0]['columns'] = []
        h['buildings'][0]['roof']['sections'] = []
        g = deepcopy(h)
        g['buildings'][0].update(id='shed', kind='shed')
        for row in score(g, h)['buildings']:
            fs = row['features']
            for f in (fs['porches']['columns'], fs['roofs']['eaves'], fs['roofs']['ridges']):
                self.assertEqual((f['precision'], f['recall'], f['f1'], f['metric'], f['pass']),
                                 (0, 0, 0, 0, False))

    def test_A12_cli_tests_run_from_another_directory(self):
        with tempfile.TemporaryDirectory(prefix='twin_score_cwd_') as tmp:
            run = subprocess.run([sys.executable, str(Path(__file__).resolve()),
                'ScorerTests.test_cli', 'ScorerTests.test_schema3_house_document'],
                cwd=tmp, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)

    def test_material_normalization_notes_are_counted_in_text(self):
        r = score(house(), house())
        r['normalization_notes']['generated'] = ['Reset invalid wall material.', 'Reset invalid roof material.']
        self.assertIn('2 material resets (not scored)', format_scorecard(r))



class FitRefinementTests(unittest.TestCase):
    outline = [[0, 0], [30, 0], [30, 12], [12, 12], [12, 24], [0, 24]]

    @staticmethod
    def building(poly):
        return dict(levels=[dict(id='L1', elevation=0, outline=poly)])

    def generated(self, poly, angle=0):
        from tools.twin_score import _centre, _turn, _add, _sub
        centre = _centre(poly)
        return [_add(_add(_turn(_sub(p, centre), angle), centre), [.23, -.37])
                for p in poly]

    def grid(self, gp, hp, angles, shifts):
        from tools.twin_score import _centre, _turn, _add, _sub, _iou
        gc, hc = _centre(gp), _centre(hp)
        def row(a, dx=0, dy=0):
            off = _add(_sub(hc, _turn(gc, -a)), [dx, dy])
            residual = 1-_iou([_add(_turn(p, -a), off) for p in gp], hp)
            return (round(residual, 12), abs((a+180)%360-180),
                    abs(dx)+abs(dy), a%360, residual)
        return min(row(a, x, y) for a in angles for x in shifts for y in shifts)

    def coarse(self, gp, hp):
        quarter = self.grid(gp, hp, (0, 90, 180, 270), (0,))
        local = self.grid(gp, hp, [quarter[3]+d for d in (-2, -1, -.5, 0, .5, 1, 2)],
                          (-1, -.5, 0, .5, 1))
        return min(quarter, local)[-1]

    def test_shift_and_fractional_turn(self):
        from tools.twin_score import _fit
        for angle, tolerance in ((0, .03), (.8, .05)):
            gp = self.generated(self.outline, angle)
            fit, forward, _ = _fit(self.building(gp), self.building(self.outline))
            self.assertLessEqual(max(math.dist(forward(p), h)
                                     for p, h in zip(gp, self.outline)), tolerance)

    def test_changed_wing_beats_fine_grid(self):
        from tools.twin_score import _fit
        poly = deepcopy(self.outline)
        poly[1][0] += 1
        poly[2][0] += 1
        gp = self.generated(poly, .8)
        fine = self.grid(gp, self.outline, [i/16 for i in range(8, 19)],
                         [i/16 for i in range(-8, 9)])[-1]
        fit, _, _ = _fit(self.building(gp), self.building(self.outline))
        self.assertLessEqual(fit['residual'], fine+1e-3)

    def test_identical_and_quarter_turn(self):
        from tools.twin_score import _fit
        b = self.building(self.outline)
        fit, _, _ = _fit(b, b)
        self.assertEqual((fit['rotation'], fit['offset'], fit['residual']), (0, [0, 0], 0))
        gp = self.generated(self.outline, 90)
        fit, forward, _ = _fit(self.building(gp), b)
        self.assertEqual(fit['rotation'], 90)
        self.assertLess(max(math.dist(forward(p), h) for p, h in zip(gp, self.outline)), 1e-10)

    def test_seeded_outlines_never_worsen(self):
        import random
        from tools.twin_score import _fit
        rng = random.Random(44)
        for _ in range(20):
            w, h = rng.uniform(18, 40), rng.uniform(16, 32)
            hp = [[0, 0], [w, 0], [w, h/2], [w/3, h/2], [w/3, h], [0, h]]
            poly = deepcopy(hp)
            poly[1][0] += rng.uniform(-1, 1)
            poly[2][0] = poly[1][0]
            gp = self.generated(poly, rng.choice((0, 90, 180, 270))+rng.uniform(-2, 2))
            baseline = self.coarse(gp, hp)
            fit, _, _ = _fit(self.building(gp), self.building(hp))
            self.assertLessEqual(fit['residual'], baseline)


if __name__ == '__main__':
    unittest.main()
