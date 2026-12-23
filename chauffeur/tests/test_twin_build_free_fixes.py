"""Regression tests for the offline drawing-to-building build."""
import math
from copy import deepcopy
from unittest import TestCase, main
from unittest.mock import patch

import test_twin_build_levels_heights as heights
from test_twin_score import house as score_house
from services import (twin_build as tb, twin_joints, twin_model_bridge, twin_model_graph, twin_place,
                      twin_plan, twin_reads, twin_register)
from tools import twin_score


def rectangle(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def roof(section_id, rect, *, ridge='x', level='L1', plate=9, **fields):
    return dict(id=section_id, kind='gable', rect=rect, ridge=ridge,
                level=level, plate=plate, pitch=8, overhang=0, **fields)


class FreeBuildFixes(TestCase):
    def test_shed_and_flat_ignore_photo_gable_end_diagnostics(self):
        blocks = [dict(id='A', level='L1', rect=[0, 0, 18, 12], plate=9)]
        for form in (dict(kind='shed', low_side='y0'), dict(kind='flat')):
            with self.subTest(form=form):
                sections, _ = tb.twin_roof_derive.derive_roof(
                    blocks, {'A': {'sides': {'front': {'kind': 'gable_end'}}}},
                    {'A': form}, [])
                self.assertEqual(sections[0]['kind'], form['kind'])

    def test_failed_derivation_publishes_the_drawn_dormer(self):
        raw = heights.answer()
        raw['building']['roof'] = {'sections': [
            roof('parent', [0, 0, 20, 16]),
            roof('cross', [4, -1, 10, 7], ridge='y', dormer_of='parent', centre=8, span=4),
        ]}
        fragment, problems = twin_reads.parse('draft', raw)
        self.assertEqual(problems, [])
        build = heights.build()
        step = build['steps'][0]
        original = deepcopy(fragment)
        result = {'context': {'building': build['inputs']['building']}, 'fragment': fragment}
        with patch.object(tb, '_cache_result', side_effect=lambda *args: args[-1]), \
             patch.object(tb.twin_store, 'current', return_value=None), \
             patch.object(tb.twin_store, 'page_roles', return_value=heights.rows()), \
             patch.object(tb.twin_blocks, 'blocks', return_value=[]), \
             patch.object(tb.twin_roof_derive, 'derive_roof', side_effect=ValueError('invented failure')) as derive:
            fallback = tb._read_roof_blocks(build, step, None, None, result)
        derive.assert_called_once()
        self.assertEqual(fallback['roof_blocks']['derive_error'], 'invented failure')
        self.assertEqual(fallback['fragment'], original)
        house, _ = heights.merge(fallback['fragment'])
        cross = next(s for s in house['roof']['sections'] if s['drawn_gable'] == 'cross')
        self.assertEqual(cross['dormer_of'], [0, 0, 20, 16])
        plan, _ = twin_plan.normalize({'units': 'ft', 'buildings': [house]})
        connected, _ = twin_model_bridge.assemble(plan)
        dormer, = connected['buildings'][0]['dormers']
        self.assertEqual((dormer['width'], dormer['at']), (4, 8))

    def test_offset_stair_wall_and_bath_divider_keep_their_datums(self):
        for divider_start in (13.25, 12.75):
            with self.subTest(divider_start=divider_start):
                house = dict(id='invented', name='Invented',
                             levels=[dict(id='L1', elevation=0, ceiling=9, name='First floor')],
                             stairs=[dict(id='stairs', level='L1', width=3, risers=15, rise_to=9,
                                          **{'from': [2, 3.5], 'to': [13, 3.5]})])
                house['walls'] = [
                    dict(id='stair-side', level='L1', height=9, exterior=False, thickness=.33,
                         **{'from': [2, 5], 'to': [13, 5]}),
                    dict(id='bath-divider', level='L1', height=9, exterior=False, thickness=.5,
                         **{'from': [divider_start, 5.6], 'to': [19, 5.6]}),
                ]
                house['openings'] = [
                    dict(id=wall['id'] + '-door', wall=wall['id'], kind='door', at=2, width=2, sill=0, head=7)
                    for wall in house['walls']
                ]
                house['roof'] = {'sections': []}
                twin_joints.snap(house)
                settled = deepcopy(house)
                self.assertEqual(twin_joints.snap(house), [])
                self.assertEqual(house, settled)
                stair, bath, jog = house['walls']
                self.assertEqual((stair['from'], stair['to']), ([2, 5], [max(13, divider_start), 5]))
                self.assertEqual((bath['from'], bath['to']), ([divider_start, 67 / 12], [19, 67 / 12]))
                self.assertCountEqual([jog['from'], jog['to']],
                                      [bath['from'], [divider_start, 5]])
                self.assertEqual(jog['thickness'], .33)
                flat, _ = twin_plan.normalize({'units': 'ft', 'buildings': [house]})
                self.assertEqual(flat['buildings'][0]['walls'][2]['src']['joins'],
                                 [['bath-divider', 'from'], ['stair-side', 'to']])
                connected, _ = twin_model_bridge.assemble(flat)
                rebuilt, _ = twin_model_bridge.assemble(flat, previous=connected)
                for model in (connected, rebuilt):
                    published = twin_model_bridge.flatten(model)['buildings'][0]
                    carriers = {w['id']: w for w in published['walls']}
                    self.assertEqual(len(published['openings']), 2)
                    expected = {'stair-side-door': (5, 4), 'bath-divider-door': (67 / 12, divider_start + 2)}
                    for opening in published['openings']:
                        datum, centre_x = expected[opening['id']]
                        carrier = carriers[opening['wall']]
                        self.assertEqual((carrier['from'][1], carrier['to'][1]), (datum, datum))
                        self.assertAlmostEqual(carrier['from'][0] + opening['at'], centre_x)
                house['walls'].remove(bath)
                house['openings'].pop()
                twin_joints.snap(house)
                self.assertEqual(house['walls'], [stair])

    def test_rooms_wall_welds_to_each_side_of_existing_t_jog(self):
        for datum, gap in ((5.6, .03), (5, .2)):
            with self.subTest(datum=datum, gap=gap):
                def wall(wid, a, b):
                    return dict(id=wid, level='L1', height=9, exterior=False,
                                **{'from': a, 'to': b})

                house = dict(id='invented', levels=[dict(id='L1', elevation=0, ceiling=9)], walls=[
                    wall('stair-side', [2, 5], [13, 5]),
                    wall('bath-divider', [12.75, 5.6], [19, 5.6]),
                ])
                twin_joints.snap(house)
                previous, _ = twin_plan.normalize({'units': 'ft', 'buildings': [house]})
                previous, _ = twin_model_bridge.assemble(previous)
                x = 19 if datum > 5 else 2
                side = 1 if datum > 5 else -1
                back_y = datum + side * 4
                house['walls'] += [wall('return', [x, datum], [x, back_y]),
                                   wall('back', [x, back_y], [12.75, back_y]),
                                   wall('closet', [12.75, back_y], [12.75, datum + side * gap])]
                flat, _ = twin_plan.normalize({'units': 'ft', 'buildings': [house]})
                snapped = deepcopy(flat)
                twin_joints.snap(snapped['buildings'][0])
                for source in (flat, snapped):
                    for prior in (None, previous):
                        model, _ = twin_model_bridge.assemble(source, previous=prior)
                        building, = model['buildings']
                        pieces = {w['id']: w for w in building['walls']}
                        jog = pieces['bath-divider:jog-from']
                        self.assertEqual(pieces['closet']['joints'][1], jog['joints'][side == -1])
                        joints = {j['id']: j['at'] for j in building['joints']}
                        joints, walls = twin_model_graph.split_crossings(joints, building['walls'])
                        self.assertEqual(len(twin_model_graph.regions(joints, walls)), 1)

    def test_rooms_reread_closes_partitions_at_their_separate_datums(self):
        outline = rectangle(0, 0, 24, 18)

        def wall(wid, a, b, exterior=False):
            return dict(id=wid, level='L1', height=9, exterior=exterior, thickness=.33,
                        **{'from': a, 'to': b})

        draft = {'building': {
            'levels': [dict(id='L1', name='First floor', elevation=0, ceiling=9, outline=outline)],
            'walls': [wall(f'exterior-{i}', a, b, True)
                      for i, (a, b) in enumerate(zip(outline, outline[1:] + outline[:1]))] + [
                wall('west', [0, 11], [12, 11]),
                wall('east', [12.2, 11.6], [18, 11.6]),
                wall('lower', [12, 6], [18, 6]),
                wall('return', [18, 6], [18, 17.75]),
            ],
            'openings': [dict(id=f'door-{host}', wall=host, kind='door', at=3, width=2, sill=0, head=7)
                         for host in ('west', 'east', 'return')],
            'rooms': [],
        }}
        rooms = {
            'rooms': [dict(id=name, name=name, level='L1', polygon=polygon) for name, polygon in (
                ('Studio', [[0, 0], [24, 0], [24, 6], [12, 6], [12, 11], [0, 11]]),
                ('Store', rectangle(0, 11, 12, 18)),
                ('Washroom', rectangle(12, 6, 18, 11.6)),
                ('Utility', rectangle(12, 11.6, 18, 18)),
                ('Workshop', rectangle(18, 6, 24, 18)),
            )],
            'walls': [wall('partition', [12, 6], [12, 18]),
                      wall('return', [18, 11.6], [18, 18]),
                      wall('extension', [18, 6], [24, 6])],
            'openings': [],
        }
        build = heights.build()
        previous = None
        steps = [build['steps'][0], dict(tb._step('draft_rooms'), id='draft_rooms-1', level='L1')]
        with patch.object(tb.twin_store, 'page_roles', return_value=heights.rows()[:1]):
            for step, fragment in zip(steps, (draft, rooms)):
                plan = tb._base(twin_model_bridge.flatten(previous) if previous else None, build)
                tb._merge_draft(build, step, fragment, tb._house(plan, build))
                plan, _ = twin_plan.normalize(plan)
                house = tb._house(plan, build)
                twin_joints.snap(house)
                if step['kind'] == 'draft_rooms':
                    tb._check_draft_rooms(house, step)
                previous, _ = twin_model_bridge.assemble(plan, previous=previous)

        house = tb._house(twin_model_bridge.flatten(previous), build)
        self.assertCountEqual([r['name'] for r in house['rooms']], [r['name'] for r in rooms['rooms']])
        self.assertTrue(any(w['exterior'] and [18, 18] in (w['from'], w['to']) for w in house['walls']))
        by_id = {w['id']: w for w in house['walls']}
        self.assertEqual(len(house['openings']), 3)
        self.assertTrue(all(o['state'] == 'settled' for o in house['openings']))
        hosts = [by_id[o['wall']] for o in house['openings']]
        horizontal = sorted((w for w in hosts if w['from'][1] == w['to'][1]), key=lambda w: w['from'][1])
        self.assertEqual(len(horizontal), 2)
        for host, datum in zip(horizontal, (11, 139 / 12)):
            self.assertEqual((host['from'][1], host['to'][1]), (datum, datum))
            self.assertEqual(host['to' if host['from'][0] < 12 else 'from'][0], 12)

    def test_upper_stair_landing_wins_with_evidence_from_both_sheets(self):
        raw = heights.answer()
        raw['building']['levels'].append(heights.level('c', 'Third floor', 21))
        bottom = dict(id='bottom', level='a', to_level='b', width=3, rise_to=10.08,
                      **{'from': [2, 2], 'to': [12, 2]})
        upper = dict(id='upper', level='b', to_level='c', width=3, rise_to=21,
                     **{'from': [12, 2], 'to': [4, 2]})
        for evidence, flips, ambiguous in (
            ({}, False, False), ({'up_end': 'from'}, False, False), ({'arrives_at': [12, 2]}, False, False),
            ({'up_end': 'to', 'arrives_at': [8, 2]}, False, True),
            ({'up_end': 'to', 'arrives_at': [8.02, 2]}, False, True),
            ({'up_end': 'to', 'arrives_at': [12, 6]}, False, True),
            ({'up_end': 'from', 'arrives_at': [12, 2]}, True, False),
            ({'up_end': 'to', 'arrives_at': [12, 2]}, True, False),
        ):
            with self.subTest(evidence=evidence):
                raw['building']['stairs'] = [bottom, {**upper, **evidence}]
                fragment, problems = twin_reads.parse('draft', raw)
                self.assertEqual(problems, [])
                parsed = fragment['building']['stairs'][1]
                for field in ('up_end', 'arrives_at'):
                    self.assertEqual(parsed.get(field), evidence.get(field))
                house, notes = heights.merge(fragment)
                lower, higher = house['stairs']
                self.assertEqual((lower['from'], lower['to']), (bottom['from'], bottom['to']))
                expected = (upper['to'], upper['from']) if flips else (upper['from'], upper['to'])
                self.assertEqual((higher['from'], higher['to']), expected)
                self.assertEqual(higher['to_level'], 'L3')
                self.assertEqual(any('landing does not clearly identify the top' in note for note in notes), ambiguous)
                self.assertEqual(any('upper landing and the lower UP arrow disagree' in note for note in notes),
                                 flips and evidence['up_end'] == 'to')

    def test_optional_draft_roof_measurements_accept_legacy_answers(self):
        old = roof('a-roof', [0, 0, 20, 16])
        evidence = {'ridge_line': [[0, 8], [20, 8]], 'valley_lines': [[[6, 0], [12, 6]]],
                    'hip_lines': [[[0, 0], [8, 8]]], 'bearing_deg': 0, 'pitch_source': 'elevation'}
        for omitted in (*evidence, None):
            with self.subTest(omitted=omitted):
                read = {**old, **{k: v for k, v in evidence.items() if k != omitted}}
                parsed, problems = twin_reads.parse('draft_level', {
                    'building': {'roof': {'sections': [read]}}})
                self.assertEqual(problems, [])
                section, = parsed['building']['roof']['sections']
                self.assertEqual(section, read)

        block = dict(id='A', level='L1', rect=old['rect'], plate=9)
        for source, saved_source in (('printed', 'drawn'), ('elevation', 'elevation')):
            raw = heights.answer()
            raw['building']['roof'] = {'sections': [dict(old, pitch=6, pitch_source=source)]}
            fragment, problems = twin_reads.parse('draft', raw)
            self.assertEqual(problems, [])
            plan = tb._block_roof_evidence([block], fragment['building']['roof']['sections'],
                                           lambda _: False, photos=False)
            derived, _ = tb.twin_roof_derive.derive_roof([block], {}, plan, [])
            normalized, problems = twin_plan.normalize({'units': 'ft', 'buildings': [
                dict(fragment['building'], roof={'sections': derived})]})
            self.assertEqual(problems, [])
            section, = normalized['buildings'][0]['roof']['sections']
            self.assertEqual((section['pitch'], section['pitch_source']), (6, saved_source))

    def test_optional_plot_measurements_accept_legacy_answers(self):
        house = dict(name='Invented', outline=rectangle(.2, .3, .5, .6))
        evidence = dict(body_dimensions={'width_ft': 24, 'depth_ft': 16},
                        lot_ties=[{'edge': 0, 'feet': 12}, {'edge': 3, 'feet': 9}])
        for omitted in ('body_dimensions', 'lot_ties', None):
            with self.subTest(omitted=omitted):
                read = {**house, **{k: v for k, v in evidence.items() if k != omitted}}
                fragment, problems = twin_reads.parse('plot', dict(
                    lot=rectangle(0, 0, 1, 1), street_edge=[0, 1],
                    edges=[dict(edge=0, feet=80)], buildings=[read]))
                self.assertEqual(problems, [])
                self.assertEqual(fragment['buildings'], [read])

    def test_virtual_room_edges_stay_in_the_read_fragment(self):
        raw = heights.answer()
        raw['building']['rooms'] = [dict(name='Hall', level='a',
                                         polygon=rectangle(0, 0, 4, 6), virtual=[1, 3])]
        fragment, problems = twin_reads.parse('draft', raw)
        self.assertEqual(problems, [])
        house, _ = heights.merge(fragment)
        self.assertEqual(fragment['building']['rooms'][0]['virtual'], [1, 3])
        self.assertEqual(len(house['rooms']), 1)
        self.assertNotIn('virtual', house['rooms'][0])

    def test_rooms_dedupe_respects_span_kind_carrier_and_person(self):
        wall = dict(id='partition', level='L1', height=9, exterior=False,
                    **{'from': [0, 0], 'to': [12, 0]})
        other = {**wall, 'id': 'other', 'from': [0, .25], 'to': [12, .25]}
        door = dict(wall='partition', kind='door', at=3, width=.75, sill=0, head=7)
        draft = dict(door, id='drawn', src={'step': 'draft'})
        authored = dict(door, at=9, id='hand', src={'person': True})
        house = dict(walls=[wall, other], openings=[draft, authored], roof={'sections': []})
        read = [dict(door, at=3.3), dict(door, at=3.8), dict(door, kind='passage'),
                dict(door, wall='other'), dict(door, at=9.1)]
        step = {**tb._step('draft_rooms', level='L1'), 'id': 'draft_rooms-1'}
        tb._rooms_read_openings(read, {'other': other}, house, heights.build(), step, [], [])
        self.assertCountEqual([(o['wall'], o['kind'], o['at']) for o in house['openings']],
                              [('partition', 'door', 3), ('partition', 'door', 3.8),
                               ('partition', 'passage', 3), ('other', 'door', 3),
                               ('partition', 'door', 9)])
        self.assertIn(authored, house['openings'])
        # Two different observations may acquire the same carrier after snap.
        house['openings'].append(dict(draft, id='post-snap', at=3.2, src={'step': 'draft_rooms-1'}))
        notes = []
        self.assertEqual(tb._dedupe_wall_openings(house, notes), {'post-snap'})
        self.assertIn(draft, house['openings'])

    def test_rebuild_merge_keeps_opening_across_joint_split(self):
        wall = dict(id='wall', level='L1', **{'from': [0, 0], 'to': [20, 0]})
        split = dict(wall, id='wall~2', **{'from': [8, 0]})
        opening = dict(id='kept-door', wall=split['id'], kind='door', at=3,
                       width=3, sill=0, head=7, src={'step': 'draft_rooms-1'})
        incoming = dict(opening, id='reread-door', wall=wall['id'], at=11, src={'step': 'draft'})
        house = dict(walls=[wall, split], openings=[opening], roof={'sections': []})
        merged = tb._merge_list([opening], [incoming], 'opening', house, heights.build(), tombstones=[])
        self.assertEqual([(o['id'], o['wall'], o['at']) for o in merged], [('kept-door', 'wall', 11)])
        parallel = {**split, 'id': 'parallel', 'from': [8, .25], 'to': [20, .25]}
        house['walls'].append(parallel)
        self.assertFalse(tb._matches(incoming, dict(opening, wall='parallel'), 'opening', house))

    def test_printed_stair_establishes_destination(self):
        raw = heights.answer()
        raw['building']['stairs'] = [dict(level='a', to_level='b', rise_to=10.08,
                                        width=3, riser_count=16, riser_height_in=7.25,
                                        **{'from': [2, 2], 'to': [12, 2]})]
        fragment, problems = twin_reads.parse('draft', raw)
        self.assertEqual(problems, [])
        house, _ = heights.merge(fragment)
        self.assertAlmostEqual(house['levels'][1]['elevation'], 16 * 7.25 / 12)
        stair = house['stairs'][0]
        self.assertEqual((stair['to_level'], stair['risers']), ('L2', 16))
        self.assertEqual(stair['rise_to'], house['levels'][1]['elevation'])

    def test_drawn_destination_wins_conflicting_printed_stair_rise(self):
        raw = heights.answer()
        raw['checks'] = {'heights': [dict(level='b', field='elevation', value=10.08,
                                         source='section', scale_ref='upper floor dimension')]}
        raw['building']['stairs'] = [dict(id='flight', level='a', to_level='b', rise_to=10.08,
                                        width=3, riser_count=14, riser_height_in=7.25,
                                        **{'from': [2, 2], 'to': [12, 2]})]
        fragment, problems = twin_reads.parse('draft', raw)
        self.assertEqual(problems, [])
        house, notes = heights.merge(fragment)
        self.assertAlmostEqual(house['levels'][1]['elevation'], 10.08)
        self.assertEqual((house['stairs'][0]['rise_to'], house['stairs'][0]['risers']), (10.08, 16))
        self.assertIn('Review stair flight: printed rise disagrees with the destination elevation.', notes)

    def test_placement_snaps_angle_and_retains_fit_centroid(self):
        outline = rectangle(0, 0, 26, 14)
        target = [twin_register.to_world({'rotation': 1.4, 'position': [33, 17]}, p)
                  for p in outline]
        free, _ = twin_register.fit_outline(outline, target)
        move, residual = twin_register.fit_outline(outline, target, survey_axis=0)
        self.assertEqual(move['angle'], 0)
        before = twin_register.to_world(dict(position=free['offset'], rotation=free['angle']), [13, 7])
        after = twin_register.to_world(dict(position=move['offset'], rotation=move['angle']), [13, 7])
        self.assertLess(math.dist(before, after), 1e-6)
        self.assertGreater(residual, 0)
        skew = [twin_register.to_world({'rotation': 8, 'position': [33, 17]}, p) for p in outline]
        self.assertEqual(twin_register.fit_outline(outline, skew, survey_axis=0),
                         twin_register.fit_outline(outline, skew))
        symmetric = rectangle(40, 50, 54, 76)
        move, _ = twin_register.fit_outline(outline, symmetric, survey_axis=0, preferred_angle=-90)
        self.assertEqual(move['angle'], -90)

    def test_building_fit_uses_enclosed_end_of_projecting_plot_ring(self):
        body = rectangle(0, 0, 24, 16)
        porch = dict(id='porch', polygon=rectangle(3, -5, 21, 0))
        house = dict(id='invented', position=[0, 0], rotation=0,
                     levels=[dict(id='L1', elevation=0, outline=body)], porches=[porch])
        ring = rectangle(11, 17, 35, 39)
        place = {'buildings': [dict(id='invented', footprint=ring, footprint_from='plot')]}
        with patch.object(tb.twin_store, 'current', return_value=None), \
             patch.object(tb.twin_store, 'place', return_value=place), \
             patch.object(tb, '_base', return_value={'buildings': [house]}), \
             patch.object(tb, '_house', return_value=house):
            fit = tb._building_fit({})
        self.assertEqual(fit['transform']['rotation'], 0)
        self.assertLess(math.dist(fit['transform']['position'], [11, 23]), 1e-6)
        self.assertLess(fit['rms'], 1e-6)

    def test_building_fit_snaps_to_rotated_lot_axis(self):
        outline = rectangle(0, 0, 24, 16)
        house = dict(id='invented', position=[0, 0], rotation=0,
                     levels=[dict(id='L1', elevation=0, outline=outline)])
        footprint = [twin_register.to_world(dict(position=[15, 20], rotation=17.6), p) for p in outline]
        lot = [twin_register.to_world(dict(position=[0, 0], rotation=17), p)
               for p in rectangle(0, 0, 80, 100)]
        place = {'buildings': [dict(id='invented', footprint=footprint, footprint_from='plot')],
                 'lot': {'placement': {'outline': lot, 'street_edge': [0, 1]}}}
        with patch.object(tb.twin_store, 'current', return_value=None), \
             patch.object(tb.twin_store, 'place', return_value=place), \
             patch.object(tb, '_base', return_value={'buildings': [house]}), \
             patch.object(tb, '_house', return_value=house):
            fit = tb._building_fit({})
        self.assertAlmostEqual(fit['transform']['rotation'], 17)
        self.assertGreater(fit['rms'], 0)

    def test_legacy_survey_body_including_porch_is_trimmed(self):
        outline = rectangle(0, 0, 38.625, 21.375)
        porch = dict(id='terrace', polygon=rectangle(2.75, -4.875, 31.625, 0))
        house = dict(id='atelier', position=[0, 0], rotation=0, porches=[porch],
                     levels=[dict(id='L1', elevation=0, outline=outline)])
        footprint = [[18.625, 31.375], [21.375, 31.375], [21.375, 26.5], [50.25, 26.5],
                     [50.25, 31.375], [57.25, 31.375], [57.25, 52.75], [18.625, 52.75]]
        target = dict(id='atelier', footprint=footprint, footprint_from='plot')
        survey = dict(axis=0, body_outline=footprint, outline=footprint, scale_uncertainty=0)
        build = {'inputs': {'building': {'id': 'atelier'}}}
        with patch.object(tb.twin_store, 'current', return_value=None), \
             patch.object(tb.twin_store, 'place', return_value={'buildings': [target]}), \
             patch.object(tb, '_base', return_value={'buildings': [house]}), \
             patch.object(twin_place, 'accepted_survey', return_value={}):
            base = tb._building_fit(build)
        for rows in ({}, {'projections': [{'edge': 0, 'feet': 6.875}], 'projection_body': footprint}):
            with self.subTest(rows=bool(rows)), \
                 patch.object(tb.twin_store, 'current', return_value=None), \
                 patch.object(tb.twin_store, 'place', return_value={'buildings': [target]}), \
                 patch.object(tb, '_base', return_value={'buildings': [house]}), \
                 patch.object(twin_place, 'accepted_survey', return_value={**survey, **rows}):
                fit = tb._building_fit(build)
                self.assertEqual(fit['transform'], base['transform'])
                self.assertEqual(fit['why'], '')
                self.assertLess(fit['rms'], 1e-6)
                house.update(rooms=[], openings=[], roof={'sections': []})
                notes = twin_place.apply_survey(house, fit['survey'], fit['survey_pose'], review=fit['survey_review'])
                expected = rectangle(18.625, 31.375, 57.25, 52.75)
                self.assertEqual({tuple(p) for p in house['survey_body']['outline']}, {tuple(p) for p in expected})
                self.assertNotIn('survey_depth', porch)
                self.assertEqual(any('edge' in n and 'enclosed wall' in n for n in notes), bool(rows))

    def test_porch_trim_accepts_small_angle_roundoff(self):
        ring = rectangle(11, 17, 35, 39)
        body = rectangle(0, 0, 24, 16)
        porch = dict(polygon=rectangle(3, -5, 21, 0))
        clipped = twin_place.enclosed_plot_outline(ring, body, [porch],
                                                   dict(angle=-1e-9, offset=[11, 20]))
        self.assertLess(math.dist(tb._centroid(clipped), [23, 31]), 1e-6)

    def test_footprint_and_survey_body_trim_in_their_own_positions(self):
        local = rectangle(0, 0, 41.125, 23.625)
        survey_origin = [16.625, 35.125]
        drag = 6.75
        body = rectangle(*survey_origin, 57.75, 58.75)
        projected = [[16.625, 35.125], [21, 35.125], [21, 30.375], [50.75, 30.375],
                     [50.75, 35.125], [57.75, 35.125], [57.75, 58.75], [16.625, 58.75]]
        footprint = [[x + drag, y] for x, y in projected]
        place = {'buildings': [dict(id='studio', footprint=footprint, footprint_from='plot')]}
        projections = [{'edge': 0, 'feet': 6.375}]
        build = {'inputs': {'building': {'id': 'studio'}}}
        for includes_porch in (True, False):
            with self.subTest(includes_porch=includes_porch):
                porch = dict(id='gallery', polygon=rectangle(4.375, -4.75, 34.125, 0))
                house = dict(id='studio', position=[0, 0], rotation=0, porches=[porch],
                             levels=[dict(id='L1', elevation=0, ceiling=8.5, outline=local)],
                             rooms=[], openings=[], roof={'sections': []})
                ring = projected if includes_porch else body
                survey = dict(axis=0, body_outline=ring, outline=projected, scale_uncertainty=0,
                              projections=projections, projection_body=ring)
                with patch.object(tb.twin_store, 'current', return_value=None), \
                     patch.object(tb.twin_store, 'place', return_value=place), \
                     patch.object(tb, '_base', return_value={'buildings': [house]}), \
                     patch.object(twin_place, 'accepted_survey', return_value=survey):
                    fit = tb._building_fit(build)
                self.assertLess(math.dist(fit['transform']['position'], [survey_origin[0] + drag, survey_origin[1]]),
                                1e-6)
                notes = twin_place.apply_survey(house, fit['survey'], fit['survey_pose'], review=fit['survey_review'])
                self.assertEqual({tuple(p) for p in house['survey_body']['outline']}, {tuple(p) for p in body})
                self.assertEqual(any('recorded body' in note for note in notes), includes_porch)
                if includes_porch:
                    self.assertNotIn('projections', fit['survey'])
                    self.assertNotIn('projection_body', fit['survey'])
                else:
                    self.assertEqual(fit['survey']['projections'], projections)
                    self.assertEqual(fit['survey']['projection_body'], body)
                    self.assertEqual(porch['survey_depth']['survey_ft'], projections[0]['feet'])

    def test_separate_survey_body_keeps_footprint_heading(self):
        body = [[0, 0], [43.75, 0], [43.75, 24.125], [35.5, 24.125],
                [35.5, 22.875], [32.25, 22.875], [32.25, 24.125], [0, 24.125]]
        front = rectangle(3.375, -6.625, 28.75, 0)
        rear = rectangle(7.375, 24.125, 16.25, 28.5)
        outer = [body[0], front[3], front[0], front[1], front[2], *body[1:-1],
                 rear[1], rear[2], rear[3], rear[0], body[-1]]

        for angle in (0, 90, 180, 270):
            with self.subTest(angle=angle):
                pose = dict(rotation=angle, position=[74.375, 66.125])
                survey_body = [twin_register.to_world(pose, p) for p in body]
                footprint = [twin_register.to_world(pose, p) for p in outer]
                survey = dict(axis=0, body_outline=survey_body, outline=footprint, scale_uncertainty=0,
                              projections=[{'edge': 0, 'feet': 9.375}], projection_body=survey_body)
                house = dict(id='workshop', position=[0, 0], rotation=0,
                             levels=[dict(id='L1', elevation=0, ceiling=8, outline=body)],
                             porches=[dict(id='front', polygon=deepcopy(front)),
                                      dict(id='rear', polygon=deepcopy(rear))])
                place = {'buildings': [dict(id='workshop', footprint=footprint, footprint_from='plot')]}
                with patch.object(tb.twin_store, 'current', return_value=None), \
                     patch.object(tb.twin_store, 'place', return_value=place), \
                     patch.object(tb, '_base', return_value={'buildings': [house]}), \
                     patch.object(twin_place, 'accepted_survey', return_value=survey):
                    fit = tb._building_fit({'inputs': {'building': {'id': 'workshop'}}})
                notes = twin_place.apply_survey(house, fit['survey'], fit['survey_pose'], review=fit['survey_review'])
                self.assertAlmostEqual(math.remainder(fit['transform']['rotation'] - angle, 360), 0)
                self.assertAlmostEqual(math.remainder(fit['survey_pose']['rotation'] - angle, 360), 0)
                self.assertFalse(fit['survey_review'])
                self.assertEqual(house['porches'][0]['polygon'], rectangle(3.375, -9.375, 28.75, 0))
                self.assertEqual(house['porches'][1]['polygon'], rear)
                self.assertFalse(any('matched' in note or 'no drawn porch' in note for note in notes), notes)

    def test_plot_suggestion_prefers_explicit_enclosed_outline(self):
        body, projected = rectangle(5, 4, 28, 20), rectangle(5, 0, 28, 20)
        uv = lambda points: [[x / 50, y / 50] for x, y in points]
        fragment, problems = twin_reads.parse('plot', dict(lot=rectangle(0, 0, 1, 1),
            edges=[{'edge': 0, 'feet': 50}], street_edge=[0, 1],
            buildings=[dict(name='Invented', outline=uv(projected), body_outline=uv(body))]))
        self.assertEqual(problems, [])
        crop = {'box': [0, 0, 1, 1], 'master': [50, 50]}
        rows = twin_place.plot_suggestions(fragment, crop, twin_register.make(1))
        self.assertTrue(all(math.dist(a, twin_register.apply(twin_register.make(1), b)) < 1e-6
                            for a, b in zip(rows[0]['outline'], body)))

    def test_gable_rehost_prefers_drawn_identity_and_ghosts_ambiguous_match(self):
        source = roof('drawn', [0, 0, 20, 10])
        correct = roof('right', [1.5, 0, 20, 10], drawn_gable='drawn')
        wrong_floor = roof('wrong-floor', [0, 0, 20, 10], level='L2')
        near = roof('near', [0, 0, 18, 10])
        opening = dict(id='vent', section='drawn', gable='front', kind='window',
                       y=4, width=2, sill=1, head=3)
        remapped = deepcopy(opening)
        tb._remap_roof_attachments([remapped], [], [source], [near, wrong_floor, correct])
        self.assertEqual(remapped['section'], 'right')
        self.assertEqual(remapped['y'], 4)
        ambiguous = deepcopy(opening)
        tb._remap_roof_attachments([ambiguous], [], [source], [near, {**near, 'id': 'twin'}])
        self.assertEqual(ambiguous['state'], 'ghost')
        self.assertEqual(ambiguous['position'], [0, 4])
        plan = score_house()
        plan['buildings'][0].update(openings=[ambiguous], roof={'sections': [near]})
        normalized, _ = twin_plan.normalize(plan)
        self.assertEqual(normalized['buildings'][0]['openings'][0]['id'], 'vent')

    def test_gable_rehosts_when_rebuilt_block_changes_ridge_axis(self):
        source = roof('drawn', [0, 0, 20, 10])
        rotated = roof('rotated', [-2, 4, 10, 14], ridge='y')
        opening = dict(id='vent', section='drawn', gable='front', kind='window',
                       y=4, width=2, sill=1, head=3)
        tb._remap_roof_attachments([opening], [], [source], [rotated])
        self.assertEqual((opening['section'], opening['gable'], opening['x']), ('rotated', 'front', 0))
        self.assertNotIn('y', opening)
        self.assertNotIn('state', opening)

    def test_short_same_axis_roof_keeps_front_and_ghosts_equal_matches(self):
        source = roof('drawn', [0, 0, 5, 10])
        rebuilt = roof('rebuilt', [-2, 0, 1, 10], drawn_gable='drawn')
        opening = dict(id='vent', section='drawn', gable='front', kind='window',
                       y=4, width=2, sill=1, head=3)
        remapped = deepcopy(opening)
        tb._remap_roof_attachments([remapped], [], [source], [rebuilt])
        self.assertEqual((remapped['section'], remapped['gable'], remapped['y']),
                         ('rebuilt', 'front', 4))
        self.assertNotIn('state', remapped)

        rounded = dict(rebuilt, roof_frame={'origin': [0, 4], 'angle': 1e-9})
        remapped = deepcopy(opening)
        tb._remap_roof_attachments([remapped], [], [source], [rounded])
        self.assertEqual((remapped['section'], remapped['gable']), ('rebuilt', 'front'))

        tb._remap_roof_attachments([opening], [], [source], [rebuilt, {**rebuilt, 'id': 'twin'}])
        self.assertEqual((opening['state'], opening['position'], opening['section'], opening['gable']),
                         ('ghost', [0, 4], 'drawn', 'front'))

    def test_lower_cross_gable_uses_drawn_parent_centre_and_span(self):
        parent = roof('raised', [0, 0, 32, 20], level='L2', plate=14)
        cross = roof('cross', [5, -2, 13, 8], ridge='y', plate=11,
                     dormer_of='raised', centre=8, span=6)
        raw = heights.answer()
        raw['building']['roof'] = {'sections': [parent, cross]}
        fragment, problems = twin_reads.parse('draft', raw)
        self.assertEqual(problems, [])
        parent, cross = fragment['building']['roof']['sections']
        block = dict(id='A', level='L2', rect=parent['rect'], plate=14)
        evidence = tb._block_roof_evidence([block], [parent, cross], lambda _: False, photos=True)
        changed, _ = tb.twin_roof_derive.derive_roof([block], {'A': {'sides': {
            'front': {'kind': 'gable_end', 'centre': 16}, 'rear': {'kind': 'slope'}}}}, evidence, [])
        dormer = next(s for s in changed if 'parent_block_rect' in s)
        self.assertEqual(dormer['parent_block_rect'], parent['rect'])
        self.assertNotIn('dormer_of', dormer)
        self.assertEqual((dormer['rect'][0], dormer['rect'][2]), (5, 11))
        self.assertEqual(dormer['drawn_gable'], 'cross')
        self.assertEqual(dormer['plate'], 11)
        # Old reads carry the junction in the two section rectangles.
        inferred = {k: v for k, v in cross.items() if k not in ('dormer_of', 'centre', 'span')}
        evidence = tb._block_roof_evidence([block], [parent, inferred], lambda _: False, photos=False)
        self.assertEqual(evidence['A']['dormers'][0]['centre'], 9)

    def test_porch_miss_reports_column_offsets_without_matching(self):
        generated, hand = score_house(), score_house()
        porch = generated['buildings'][0]['porches'][0]
        porch['polygon'] = rectangle(0, -3, 10, 0)
        porch['columns'][0]['at'] = [3, -2.5]
        result = twin_score.score(generated, hand)
        feature = result['buildings'][0]['features']['porches']
        self.assertEqual((feature['matched'], feature['columns']['matched']), (0, 0))
        self.assertIn('column offsets', twin_score.format_scorecard(result))
        self.assertIn('+2.000', twin_score.format_scorecard(result))


if __name__ == '__main__':
    main()
