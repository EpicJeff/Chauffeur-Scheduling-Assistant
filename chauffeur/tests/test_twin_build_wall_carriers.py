"""Publish invented floor reads through the build merge and connected model."""
import math
import os
import random
from statistics import median
from time import perf_counter
from unittest import TestCase, main
from unittest.mock import patch

os.environ.pop('HA_BASE_URL', None)

import test_twin_build_levels_heights as heights
from test_twin_build import _fresh
from services import twin_build as tb, twin_model, twin_model_bridge, twin_model_graph
from services.twin_terrain import segment_intersection


def rectangle(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def wall(wid, a, b, exterior=False, level='L1'):
    return {'id': wid, 'level': level, 'from': a, 'to': b, 'exterior': exterior,
            'height': 9, 'thickness': .5}


def perimeter(outline, level):
    return [wall(f'outside-{level}-{i}', a, b, True, level)
            for i, (a, b) in enumerate(zip(outline, outline[1:] + outline[:1]))]


def publish_reads(draft, rooms, *, level, reread=False):
    _fresh()
    build = dict(heights.build(), seq=0, events=[], cost=0)
    step = {**tb._step('draft_rooms', level=level), 'id': f'draft_rooms-{level[1:]}'}
    rows = heights.rows()[:len(draft['building']['levels'])]
    with patch.object(tb.twin_store, 'page_roles', return_value=rows):
        tb._settle(build, build['steps'][0], {'fragment': draft})
        tb._settle(build, step, {'fragment': rooms})
        if reread:
            tb._settle(build, {**step, 'reread': True}, {'fragment': rooms})
    return tb.twin_store.current_model(), [e['text'] for e in build['events']
                                           if e['type'] == 'log' and e['step'] == step['id']]


def publish(offset, *, junction=7.25, length=12.75, datum=15.25, read_start=0, stubs=False,
            door=False, perimeter_proposal=False, open_corner=False, reread=False):
    outline = rectangle(0, 0, 34, 24)

    def upstairs(wid, a, b, exterior=False):
        return wall(wid, a, b, exterior, 'L2')

    draft = {'building': {
        'levels': [{'id': lid, 'name': name, 'elevation': z, 'ceiling': 9, 'outline': outline}
                   for lid, name, z in (('L1', 'First floor', 0), ('L2', 'Second floor', 10))],
        'walls': perimeter(outline, 'L1') + perimeter(outline, 'L2') + [
            upstairs('draft-run', [0, datum], [junction, datum]),
            upstairs('divider', [junction, 0], [junction, datum]),
        ],
    }}
    edge = datum + min(.17, offset / 2)
    rooms = {
        'walls': [upstairs('rooms-run', [read_start, datum + offset], [length, datum + offset])],
        'rooms': [{'id': name, 'name': name, 'level': 'L2', 'polygon': polygon} for name, polygon in (
            ('North', rectangle(0, edge, 34, 24)),
            ('Southwest', rectangle(0, 0, junction, edge)),
            ('Southeast', rectangle(junction, 0, 34, edge)),
        )],
    }
    if stubs:
        draft['building']['walls'].append(upstairs('draft-stub', [4, datum], [4, datum - 1.6]))
        rooms['walls'].append(upstairs('rooms-stub', [11, datum + offset], [11, datum + offset + 1.3]))
    if door:
        draft['building']['openings'] = [{'id': 'door', 'wall': 'draft-run', 'kind': 'door',
                                         'at': 2, 'width': 2, 'sill': 0, 'head': 7}]
    if perimeter_proposal:
        rooms['walls'].append(upstairs('moved-front', [0, .25], [34, .25], True))
    if open_corner:
        rooms['walls'] += [upstairs('short-run', [21, 5], [25, 5]),
                           upstairs('short-return', [25.35, 5.25], [25.35, 8])]
    model, _ = publish_reads(draft, rooms, level='L2', reread=reread)
    return model


def single_floor(outline, *interior):
    return {'building': {
        'levels': [{'id': 'L1', 'name': 'First floor', 'elevation': 0, 'ceiling': 9, 'outline': outline}],
        'walls': perimeter(outline, 'L1') + list(interior),
    }}


def read_room(name, polygon):
    return {'id': name, 'level': 'L1', 'name': name, 'polygon': polygon}


def four_rooms(left_y, right_y):
    return [read_room(name, rectangle(*bounds)) for name, bounds in (
        ('Den', (0, 0, 19, left_y)), ('Living', (0, left_y, 19, 28)),
        ('Kitchen', (19, 0, 40, right_y)), ('Dining', (19, right_y, 40, 28)),
    )]


def grid_reads(xs, ys, error, seed):
    rng = random.Random(seed)
    columns = list(zip(xs, xs[1:]))
    rows = list(zip(ys, ys[1:]))
    rooms = [read_room(f'Cell {i}-{j}', rectangle(a, c, b, d))
             for i, (a, b) in enumerate(columns) for j, (c, d) in enumerate(rows)]
    walls = []
    for line, x in enumerate(xs[1:-1]):
        x += rng.uniform(-error, error)
        walls.extend(wall(f'grid-x-{line}-{i}', [x, a + rng.uniform(0, error)],
                          [x, b - rng.uniform(0, error)]) for i, (a, b) in enumerate(rows))
    for line, y in enumerate(ys[1:-1]):
        y += rng.uniform(-error, error)
        walls.extend(wall(f'grid-y-{line}-{i}', [a + rng.uniform(0, error), y],
                          [b - rng.uniform(0, error), y]) for i, (a, b) in enumerate(columns))
    return {'rooms': rooms, 'walls': walls}


def notched_grid(start, finish_x, tip_error=0):
    outline = [[9.25, 12], [33, 12], [33, 31], [0, 31], [0, 17], [9.25, 17]]
    t = (20.5 - start[1]) / (31 - start[1])
    tip = [start[0] + (finish_x - start[0]) * t + tip_error, 20.5]
    reads = {
        'walls': [wall('tilted', start, [finish_x, 31]),
                  wall('crossbar', tip, [33, 20.5]),
                  wall('lower-divider', [17.5, 12], [17.5, 20.5])],
        'rooms': [read_room(name, rectangle(*bounds)) for name, bounds in (
            ('R', (9.25, 12, 17.5, 20.5)), ('Lower east', (17.5, 12, 33, 20.5)),
            ('Upper east', (9.25, 20.5, 33, 31)), ('West', (0, 17, 9.25, 31)),
        )],
    }
    return single_floor(outline), reads


class WallCarriers(TestCase):
    def check_geometry(self, model, *, names=('North', 'Southwest', 'Southeast')):
        house, = twin_model_bridge.flatten(model)['buildings']
        pairs = [tuple(sorted(w['joints'])) for w in house['walls']]
        self.assertEqual(len(pairs), len(set(pairs)))
        for wall in house['walls']:
            self.assertGreater(math.dist(wall['from'], wall['to']), 1e-6, wall)
            if wall['kind'] == 'separator':
                continue
            dx, dy = sorted(abs(a - b) for a, b in zip(wall['from'], wall['to']))
            self.assertLessEqual(math.degrees(math.atan2(dx, dy)), 1, wall)
        for room in house['rooms']:
            self.assertGreaterEqual(len(room['polygon']), 4, room)
            self.assertGreaterEqual(twin_model._area(room['polygon']), 2, room)
        self.assertTrue(set(names) <= {r['name'] for r in house['rooms']}, house['rooms'])
        return house

    def check_reread(self, draft, rooms, names):
        first, _ = publish_reads(draft, rooms, level='L1')
        second, _ = publish_reads(draft, rooms, level='L1', reread=True)
        house = self.check_geometry(first, names=names)
        again = self.check_geometry(second, names=names)
        def point(p):
            return tuple(round(v, 7) for v in p)

        def walls(house):
            return [(w['kind'], sorted(point(w[key]) for key in ('from', 'to'))) for w in house['walls']]

        def room_shapes(house):
            return [(r['name'], sorted(map(point, r['polygon']))) for r in house['rooms']]

        self.assertCountEqual(walls(house), walls(again))
        self.assertCountEqual(room_shapes(house), room_shapes(again))
        return house

    def test_room_separator_splits_a_wall_between_existing_joints(self):
        draft = single_floor(
            rectangle(11.5, 0, 55, 42),
            wall('long', [11.5, 11.5], [55, 11.5]),
            wall('near-tee', [17.25, 8], [17.25, 11.5]),
            wall('far-tee', [30, 8], [30, 11.5]),
        )
        rooms = {'walls': [wall('vertical', [26.44, 20.25], [26.44, 42]),
                           wall('horizontal', [11.5, 20.25], [26.44, 20.25])],
                 'rooms': [read_room('West', rectangle(11.5, 11.5, 26.45, 35)),
                           read_room('East', rectangle(26.45, 11.5, 55, 35))]}
        house = self.check_reread(draft, rooms, ('West', 'East'))
        landing = [26.45, 11.5]
        for kind, count in (('separator', 1), ('solid', 2)):
            self.assertEqual(sum(w['kind'] == kind and any(math.dist(landing, w[end]) < .005
                                 for end in ('from', 'to')) for w in house['walls']), count)

    def test_rooms_wall_does_not_overshoot_crossing(self):
        draft = single_floor(rectangle(0, 0, 33, 43), wall('draft-crossing', [8, 16.5], [24, 16.5]))
        for end, crossing in ((16.5, 16.86), (16.25, 16.5)):
            with self.subTest(end=end, crossing=crossing):
                rooms = {'walls': [wall('vertical', [14.5, 43], [14.5, end]),
                                   wall('read-crossing', [8, crossing], [24, crossing]),
                                   wall('return', [12.7, 16.6], [12.7, 5])],
                         'rooms': []}
                house = self.check_reread(draft, rooms, ('Room',))
                vertical, = [w for w in house['walls'] if not w['exterior'] and w['kind'] == 'solid'
                             and w['from'] == [14.5, 43]]
                self.assertAlmostEqual(vertical['to'][1], crossing)
                self.assertTrue(any(w['kind'] == 'solid' and w is not vertical and
                                    vertical['to'] in (w['from'], w['to']) for w in house['walls']))
                self.assertFalse(any(w['kind'] == 'separator' and any(
                    twin_model_graph._interior_parameter(w[end], vertical['from'], vertical['to'])
                    is not None for end in ('from', 'to')) for w in house['walls']))

    def test_trimming_the_start_of_a_read_wall_keeps_its_door_centre(self):
        draft = single_floor(rectangle(0, 0, 26, 39), wall('crossing', [3, 12], [20, 12]))
        rooms = {'walls': [wall('reversed', [9.5, 11.8], [9.5, 39])],
                 'openings': [{'wall': 'reversed', 'at': 8.7, 'width': 3, 'kind': 'door', 'sill': 0, 'head': 7}],
                 'rooms': []}
        model, _ = publish_reads(draft, rooms, level='L1', reread=True)
        house = self.check_geometry(model, names=('Room',))
        door, = house['openings']
        carrier, = [w for w in house['walls'] if w['id'] == door['wall']]
        self.assertEqual(carrier['from'], [9.5, 12])
        self.assertEqual(carrier['to'], [9.5, 39])
        self.assertAlmostEqual(carrier['from'][1] + door['at'], 20.5)

    def test_parallel_offsets(self):
        for offset in (.1, .25, .45, .5, .6):
            with self.subTest(offset=offset):
                model = publish(offset)
                house = self.check_geometry(model)
                runs = [w for w in house['walls'] if w['kind'] != 'separator' and not w.get('exterior')
                        and abs(w['from'][0] - w['to'][0]) > 1]
                datums = {round(w['from'][1], 5) for w in runs}
                self.assertEqual(len(datums), 2 if offset > .5 else 1, runs)
                if offset <= .5:
                    spans = sorted(sorted((w['from'][0], w['to'][0])) for w in runs)
                    self.assertAlmostEqual(spans[0][0], 0)
                    for (_, end), (start, _) in zip(spans, spans[1:]):
                        self.assertAlmostEqual(end, start)
                divider = [w for w in house['walls'] if w['kind'] == 'solid' and not w.get('exterior')
                           and abs(w['from'][0] - 7.25) < .1 and abs(w['to'][0] - 7.25) < .1]
                self.assertTrue(divider)
                self.assertAlmostEqual(max(max(w['from'][1], w['to'][1]) for w in divider),
                                       15.25 + (offset if offset <= .5 else 0), delta=1 / 12)
                self.assertAlmostEqual(max(datums), 15.25 + offset, delta=1 / 12)
                self.assertAlmostEqual(max(max(w['from'][0], w['to'][0]) for w in runs), 12.75, delta=1 / 12)
                again, _ = twin_model_bridge.assemble(twin_model_bridge.flatten(model), previous=model,
                                                      preserve_read_rooms=True, preserve_read_lines=True)
                self.assertEqual(again['buildings'][0]['walls'], model['buildings'][0]['walls'])
                self.assertEqual(again['buildings'][0]['rooms'], model['buildings'][0]['rooms'])

    def test_room_carrier_carries_the_draft_door_and_keeps_the_perimeter(self):
        house = self.check_geometry(publish(.25, door=True, perimeter_proposal=True))
        door, = house['openings']
        carrier = next(w for w in house['walls'] if w['id'] == door['wall'])
        self.assertEqual(carrier['src']['step'], 'draft_rooms-2')
        self.assertAlmostEqual(carrier['from'][0] + door['at'], 2)
        self.assertAlmostEqual(carrier['from'][1], 15.5)
        proposal, = house['proposals']
        self.assertEqual(proposal['piece']['from'][1], .25)
        anchor = next(w for w in house['walls'] if w['id'] == proposal['against'])
        self.assertEqual(anchor['from'][1], 0)

    def test_open_corner_connects_without_tilting_either_read(self):
        house = self.check_geometry(publish(.25, open_corner=True))
        connector, = [w for w in house['walls'] if w['kind'] == 'separator'
                      and {(25, 5), (25.35, 5.25)} == {tuple(w['from']), tuple(w['to'])}]
        self.assertEqual(connector['src']['step'], 'joint')

    def test_same_rooms_read_can_be_applied_twice(self):
        first = self.check_geometry(publish(.25))
        second = self.check_geometry(publish(.25, reread=True))

        def walls(house):
            return sorted((w['level'], w['kind'], sorted((w['from'], w['to']))) for w in house['walls'])

        def rooms(house):
            return sorted((r['level'], r['name'], sorted(r['polygon'])) for r in house['rooms'])

        self.assertEqual(walls(second), walls(first))
        self.assertEqual(rooms(second), rooms(first))

    def test_seeded_partial_overlaps(self):
        rng = random.Random(29)
        for index in range(40):
            with self.subTest(house=index):
                offset, junction = rng.uniform(0, .5), rng.uniform(5, 9)
                length, datum = rng.uniform(11, 16), rng.uniform(13, 17)
                house = self.check_geometry(publish(offset, junction=junction, length=length, datum=datum,
                                                    read_start=rng.uniform(0, 2), stubs=True))
                walls = [w for w in house['walls'] if w['level'] == 'L2' and w.get('state') != 'ghost']
                for wall in walls:
                    if wall['kind'] == 'separator':
                        continue
                    for other in walls:
                        if other is wall or other['kind'] == 'separator':
                            continue
                        hit = segment_intersection(wall['from'], wall['to'], other['from'], other['to'])
                        if hit is not None:
                            distances = [math.dist(hit, wall[key]) for key in ('from', 'to')]
                            self.assertFalse(1e-6 < min(distances) <= 1, (wall, other))
                edge = datum + min(.17, offset / 2)
                read = (('North', rectangle(0, edge, 34, 24)),
                        ('Southwest', rectangle(0, 0, junction, edge)),
                        ('Southeast', rectangle(junction, 0, 34, edge)))
                for name, polygon in read:
                    if any(twin_model_bridge._coverage(a, b, walls, 'L2')
                           for a, b in zip(polygon, polygon[1:] + polygon[:1])):
                        continue
                    room, = [r for r in house['rooms'] if r['name'] == name and r['level'] == 'L2']
                    overlap = twin_model._overlap(polygon, room['polygon'])
                    union = twin_model._area(polygon) + twin_model._area(room['polygon']) - overlap
                    self.assertGreaterEqual(overlap / union, .9, (name, polygon, room['polygon']))

    def test_publication_note_names_the_room(self):
        draft = single_floor(rectangle(0, 0, 28, 33))
        polygon = [[7, 6], [8, 6], [8, 8]]
        rooms = {'walls': [wall(f'landing-{i}', a, b)
                           for i, (a, b) in enumerate(zip(polygon, polygon[1:] + polygon[:1]))],
                 'rooms': [read_room('Landing', polygon),
                           read_room('Closet', rectangle(0, 15, .25, 19))]}
        _, report = publish_reads(draft, rooms, level='L1')
        self.assertIn('Review room Landing on First floor: its published outline has 3 corners and 1.00 sq ft.',
                      report)
        self.assertIn('Review room Closet on First floor: its unclosed outline has 2 corners and 0.00 sq ft.',
                      report)

    def test_offset_mid_wall_keeps_all_four_reads(self):
        draft = single_floor(rectangle(0, 0, 40, 28))
        rooms = four_rooms(13, 11)
        for offset in (i / 20 for i in range(2, 11)):
            for shortfall in (i / 10 for i in range(1, 10)):
                with self.subTest(offset=offset, shortfall=shortfall):
                    reads = [wall('left', [0, 13], [19 - shortfall, 13]),
                             wall('right', [19.2, 11], [40, 11]),
                             wall('mid', [19 + offset, 0], [19 + offset, 6])]
                    model, _ = publish_reads(draft, {'rooms': rooms, 'walls': reads}, level='L1')
                    self.check_geometry(model, names=[r['name'] for r in rooms])

    def test_offset_and_short_reads_survive_edits_and_republication(self):
        rng = random.Random(20261222)
        draft = single_floor(rectangle(0, 0, 40, 28))
        for index in range(40):
            left_y, right_y = rng.uniform(12, 20), rng.uniform(8, 16)
            rooms = four_rooms(left_y, right_y)
            left_y += rng.uniform(-.9, .9)
            right_y += rng.uniform(-.9, .9)
            mid = 19 + rng.uniform(-.9, .9)
            reads = [wall('left', [rng.uniform(0, .9), left_y], [19 - rng.uniform(0, 2), left_y]),
                     wall('right', [19 + rng.uniform(0, 2), right_y], [40 - rng.uniform(0, .9), right_y]),
                     wall('mid', [mid, 0], [mid, 6])]
            with self.subTest(house=index):
                model, _ = publish_reads(draft, {'rooms': rooms, 'walls': reads}, level='L1')
                flat = twin_model_bridge.flatten(model)
                normalized, _ = twin_model.normalize(model)
                again, _ = twin_model_bridge.assemble(flat, previous=model, preserve_read_rooms=True,
                                                      preserve_read_lines=True)
                names = [r['name'] for r in rooms]
                for saved in (model, normalized, again):
                    house = self.check_geometry(saved, names=names)
                    for room in rooms:
                        published, = [r for r in house['rooms'] if r['name'] == room['name']]
                        self.assertGreater(twin_model._overlap(room['polygon'], published['polygon']),
                                           twin_model._area(room['polygon']) / 2)
                a, b = model['buildings'][0], again['buildings'][0]
                self.assertCountEqual(a['walls'], b['walls'])
                self.assertCountEqual([{**r, 'joints': sorted(r['joints'])} for r in a['rooms']],
                                      [{**r, 'joints': sorted(r['joints'])} for r in b['rooms']])

    def test_overlapping_draft_faces_survive_one_rooms_trace(self):
        for offset in (.4, .5):
            with self.subTest(offset=offset):
                draft = single_floor(rectangle(0, 0, 34, 24), wall('run', [0, 12], [34, 12]),
                                     wall('chase', [9, 12 + offset], [22, 12 + offset]))
                reads = {'rooms': [], 'walls': [wall('read', [0, 12], [34, 12])]}
                model, notes = publish_reads(draft, reads, level='L1')
                house = self.check_geometry(model, names=('Room',))
                interior = [w for w in house['walls'] if w['kind'] == 'solid' and not w['exterior']]
                self.assertCountEqual([(w['from'][0], w['to'][0]) for w in interior], [(0, 34), (9, 22)])
                chase, = [w for w in interior if w['from'][0] == 9]
                for end in ('from', 'to'):
                    self.assertAlmostEqual(chase[end][1], 12 + offset, delta=1 / 24)
                self.assertTrue(any('merged into a rooms wall' in note for note in notes), notes)
                self.assertFalse(any('wall was invalid' in note or 'walls were invalid' in note for note in notes), notes)

    def test_short_tail_keeps_its_corner_return(self):
        draft = single_floor(rectangle(0, 0, 31, 25), wall('crossing', [18, 2], [18, 15]))
        reads = {'rooms': [], 'walls': [wall('run', [0, 8], [18.8, 8]),
                                       wall('return', [19, 8], [19, 14])]}
        model, _ = publish_reads(draft, reads, level='L1')
        house = self.check_geometry(model, names=('Room',))
        self.assertTrue(any(w['kind'] == 'separator' and {(18.8, 8), (19, 8)} ==
                            {tuple(w['from']), tuple(w['to'])} for w in house['walls']))

    def test_centered_pier_keeps_both_sides(self):
        draft = single_floor(rectangle(0, 0, 31, 25), wall('crossing', [18, 2], [18, 15]))
        reads = {'rooms': [], 'walls': [wall('pier', [17.4, 8], [18.6, 8])]}
        model, _ = publish_reads(draft, reads, level='L1')
        house = self.check_geometry(model, names=('Room',))
        tips = [p[0] - 18 for w in house['walls'] if w.get('src', {}).get('step') == 'draft_rooms-1'
                and w['kind'] == 'solid'
                for p in (w['from'], w['to'])]
        self.assertAlmostEqual(max(tips, default=0), -min(tips, default=0))

    def test_t_junction_splits_a_tilted_wall_above_an_exterior_corner(self):
        # The rooms read rounds the T within 1e-6 ft of the carrier.
        draft, reads = notched_grid([9.2467, 17], 9.2491, tip_error=.0000005)
        tip = reads['walls'][1]['from']
        model, _ = publish_reads(draft, reads, level='L1')
        house, = model['buildings']
        points = {j['id']: j['at'] for j in house['joints']}
        with self.subTest('published room'):
            matches = [r for r in house['rooms'] if r['name'] == 'R']
            self.assertEqual(len(matches), 1, house['rooms'])
            room, = matches
            expected = reads['rooms'][0]['polygon']
            overlap = twin_model._overlap(room['polygon'], expected)
            self.assertGreaterEqual(overlap / (twin_model._area(room['polygon'])
                                              + twin_model._area(expected) - overlap), .95)
        with self.subTest('persisted T'):
            junction, = {j for w in house['walls'] if w['kind'] == 'solid'
                         and all(abs(points[j][1] - tip[1]) < .01 for j in w['joints'])
                         for j in w['joints'] if math.dist(points[j], tip) < .01}
            self.assertEqual(sum(junction in w['joints'] for w in house['walls']
                                 if w['kind'] == 'solid'
                                 and all(abs(points[j][0] - tip[0]) < .01 for j in w['joints'])), 2)

    def check_grid_rooms(self, model, reads):
        house = self.check_geometry(model, names=[r['name'] for r in reads['rooms']])
        for room in reads['rooms']:
            published, = [r for r in house['rooms'] if r['name'] == room['name']]
            overlap = twin_model._overlap(room['polygon'], published['polygon'])
            expected_area = twin_model._area(room['polygon'])
            self.assertGreaterEqual(overlap, .9 * expected_area, room['name'])
            self.assertLessEqual(twin_model._area(published['polygon']), 1.1 * expected_area, room['name'])
        return house

    def test_notched_grids_keep_every_room_with_micro_gaps_and_tilts(self):
        rng = random.Random(35)
        for sample in range(16):
            gap = rng.uniform(.001, .01)
            angle = rng.uniform(0, math.pi)
            start = [9.25 + gap * math.cos(angle), 17 + gap * math.sin(angle)]
            tilt = rng.uniform(-.02, .02)
            draft, reads = notched_grid(start, start[0] + tilt, tip_error=rng.uniform(-1e-6, 1e-6))
            with self.subTest(sample=sample, gap=gap, tilt=tilt):
                model, _ = publish_reads(draft, reads, level='L1')
                self.check_grid_rooms(model, reads)

    def test_short_four_way_arm_connects_to_the_welded_corner(self):
        draft = single_floor(rectangle(0, 0, 31, 27))
        reads = grid_reads([0, 11.5, 31], [0, 15, 27], 0, 0)
        # The north and east arms weld. The south arm misses both read axes
        # by more than the weld tolerance and needs a connector to the weld.
        reads['walls'] = [wall('south', [11.62, 0], [11.62, 14.87]),
                          wall('north', [11.62, 15.035], [11.62, 27]),
                          wall('west', [0, 15.06], [11.56, 15.06]),
                          wall('east', [11.66, 15.025], [31, 15.025])]
        model, _ = publish_reads(draft, reads, level='L1')
        house = self.check_grid_rooms(model, reads)
        self.assertTrue(any(w['src']['step'] == 'joint'
                            and {tuple(w['from']), tuple(w['to'])} == {(11.62, 14.87), (11.62, 15.025)}
                            for w in house['walls']))

    def test_four_way_grids_preserve_read_room_areas_beyond_weld_tolerance(self):
        xs, ys = [0, 11, 24, 38, 54], [0, 9, 21, 32]
        draft = single_floor(rectangle(0, 0, xs[-1], ys[-1]))
        for error in (.12, .15, .2):
            for seed in range(16):
                with self.subTest(error=error, seed=seed):
                    reads = grid_reads(xs, ys, error, seed)
                    model, _ = publish_reads(draft, reads, level='L1')
                    self.check_grid_rooms(model, reads)

    def test_corner_return_without_a_wall_does_not_leave_a_stub_or_flag(self):
        draft = single_floor(rectangle(0, 0, 40, 28))
        reads = {'rooms': four_rooms(13, 11),
                 'walls': [wall('left', [0, 13.4], [18, 13.4]),
                           wall('right', [20, 11], [40, 11]),
                           wall('mid', [19.4, 0], [19.4, 6])]}
        model, _ = publish_reads(draft, reads, level='L1')
        house = self.check_grid_rooms(model, reads)
        corner, = [w for w in house['walls'] if w['src']['step'] == 'rooms_corner']
        self.assertEqual(corner['to'], [19, 13.4])
        self.assertFalse([f for f in house['flags'] if f['text'] == twin_model.NOT_CLOSED])

    def test_small_grid_errors_do_not_flood_publication_with_connectors(self):
        xs = [80 * i / 6 for i in range(7)]
        ys = [10 * i for i in range(7)]
        draft = single_floor(rectangle(0, 0, 80, 60))
        real_assemble = twin_model_bridge.assemble
        timings = {0: [], .1: []}
        separators = {0: [], .1: []}
        for error in (0, .1, 0, .1, 0, .1):
            reads = grid_reads(xs, ys, error, 15)
            elapsed = []

            def timed(*args, **kwargs):
                start = perf_counter()
                result = real_assemble(*args, **kwargs)
                elapsed.append(perf_counter() - start)
                return result

            with patch.object(twin_model_bridge, 'assemble', timed):
                model, _ = publish_reads(draft, reads, level='L1')
            timings[error].append(elapsed[-1])
            self.check_geometry(model, names=[r['name'] for r in reads['rooms']])
            separators[error].append(sum(w['kind'] == 'separator' for w in model['buildings'][0]['walls']))
        exact, noisy = median(timings[0]), median(timings[.1])
        print(f'Grid assemble medians {exact * 1000:.0f} ms exact, {noisy * 1000:.0f} ms noisy '
              f'({noisy / exact:.2f}x), separator counts {separators[0]} exact, {separators[.1]} noisy', flush=True)
        self.assertLessEqual(max(separators[.1]), 35)
        self.assertLess(noisy, 1.5 * exact + .12)


if __name__ == '__main__':
    main()
