"""Publish invented floor reads through the build merge and connected model."""
import math
import os
import random
from copy import deepcopy
from statistics import median
from time import perf_counter
from unittest import TestCase, main
from unittest.mock import patch

os.environ.pop('HA_BASE_URL', None)

import test_twin_build_levels_heights as heights
from test_twin_build import _fresh
from services import twin_build as tb, twin_model, twin_model_bridge, twin_model_graph
from services import twin_model_ops, twin_place, twin_place_reads, twin_reads, twin_register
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

    def test_shared_rounded_tips_keep_all_read_rooms(self):
        width, height, datum, crossing = 43.25, 29.75, 12.625, 16.375
        top = datum + .0134
        x = datum + (top - datum) * crossing / height
        draft = single_floor(rectangle(0, 0, width, height))
        rooms = [read_room(name, rectangle(*bounds)) for name, bounds in (
            ('SW', (0, 0, datum, crossing)), ('NW', (0, crossing, datum, height)),
            ('SE', (datum, 0, width, crossing)), ('NE', (datum, crossing, width, height)),
        )]
        for west in (False, True):
            for offset in (-2e-8, -1.1e-8, -6e-9, -3e-9, 3e-9, 6e-9, 1.1e-8, 2e-8):
                with self.subTest(west=west, offset=offset):
                    tip = [x + offset, crossing]
                    walls = [wall('carrier', [datum, 0], [top, height]),
                             wall('east', tip, [width, crossing])]
                    if west:
                        walls.append(wall('west', [0, crossing], tip[:]))
                    model, _ = publish_reads(draft, {'rooms': rooms, 'walls': walls}, level='L1')
                    self.check_grid_rooms(model, {'rooms': rooms})
                    again, _ = twin_model_bridge.assemble(
                        twin_model_bridge.flatten(model), previous=model,
                        preserve_read_rooms=True, preserve_read_lines=True)
                    self.assertEqual(again, model)

    def test_nearby_rounded_tips_share_one_carrier_joint(self):
        points = {'a': [4, 2], 'b': [4, 19], 'left': [-3, 11.625], 'right': [12, 11.625],
                  'tip-a': [4, 11.625 - .0000008], 'tip-b': [4, 11.625 + .0000008]}
        walls = [{'id': name, 'joints': [a, b], 'kind': 'solid'} for name, a, b in (
            ('carrier', 'a', 'b'), ('west', 'left', 'tip-a'), ('east', 'tip-b', 'right'))]
        twin_model_bridge._land_rounded_tips(walls, points, set())
        self.assertEqual(walls[1]['joints'][1], walls[2]['joints'][0])
        _, split = twin_model_graph.split_crossings(points, walls)
        self.assertEqual(sum(w['id'].startswith('carrier') for w in split), 2)

    def test_a_shared_rounded_tip_keeps_pinned_or_authored_geometry(self):
        for protection in ('pin', 'exterior', 'person'):
            with self.subTest(protection=protection):
                points = {'a': [6.5, 2.25], 'b': [6.5, 21.75], 'tip': [6.5000007, 12.875],
                          'left': [2.625, 12.875], 'right': [16.125, 12.875]}
                walls = [{'id': name, 'joints': [a, b], 'kind': 'solid'} for name, a, b in (
                    ('base', 'a', 'b'), ('east', 'tip', 'right'), ('west', 'left', 'tip'))]
                pinned = {'tip'} if protection == 'pin' else set()
                if protection == 'exterior':
                    walls[2]['exterior'] = True
                elif protection == 'person':
                    walls[2]['src'] = {'person': True}
                twin_model_bridge._land_rounded_tips(walls, points, pinned)
                self.assertEqual(points['tip'], [6.5000007, 12.875])

    def test_tip_tracks_a_diagonal_carrier_that_also_lands(self):
        points = {'a': [1, 3], 'b': [17, 3], 'c': [15, 11], 'd': [7, 3.0000008],
                  'tip': [9, 5.0000006], 'end': [9, 1.25]}
        walls = [{'id': name, 'joints': [a, b], 'kind': 'solid'} for name, a, b in (
            ('base', 'a', 'b'), ('diagonal', 'd', 'c'), ('arm', 'tip', 'end'))]
        twin_model_bridge._land_rounded_tips(walls, points, set())
        self.assertEqual(points['d'][1], 3)
        self.assertAlmostEqual(points['tip'][1] - points['tip'][0], -4, places=9)

    def test_plot_drops_invalid_printed_projections_without_losing_the_building(self):
        body = rectangle(.28, .35, .61, .57)
        building = {'name': 'Veranda house', 'outline': body, 'body_outline': body}
        answer = {'lot': rectangle(.07, .09, .89, .94), 'street_edge': [0, 1],
                  'edges': [{'edge': 0, 'feet': 86.5}], 'buildings': [building]}
        old, problems = twin_reads.parse('plot', answer)
        self.assertEqual(problems, [])
        self.assertNotIn('projections', old['buildings'][0])
        label = "8.375' COVERED VERANDA"
        building['projections'] = [
            {'edge': 3, 'feet': 8.375, 'label': label},
            {'side': 2, 'feet': 8.375, 'label': label},
            {'edge': 4, 'feet': 8.375, 'label': label},
            {'edge': 0, 'feet': 0, 'label': label},
            {'edge': 1, 'feet': 40, 'label': label},
            {'edge': 1, 'feet': float('inf'), 'label': label},
            {'side': 'unknown', 'feet': 8.375, 'label': label},
            {'edge': 0, 'feet': 8.375, 'label': '   '},
        ]
        fragment, problems = twin_reads.parse('plot', answer)
        self.assertEqual(len(problems), 6, problems)
        self.assertTrue(all('.projections[' in problem for problem in problems))
        self.assertTrue(twin_reads._usable('plot', fragment, problems))
        self.assertEqual(fragment['buildings'][0]['projections'],
                         [{'edge': 3, 'feet': 8.375, 'label': label}, {'edge': 2, 'feet': 8.375, 'label': label}])

        building['body_outline'] = body[:1] + [None] + body[1:]
        building['projections'] = [{'edge': 0, 'feet': 8.375, 'label': label}]
        fragment, problems = twin_reads.parse('plot', answer)
        self.assertEqual(fragment['buildings'][0]['projections'], [])
        self.assertTrue(any('.projections[0].edge' in problem for problem in problems))

    def test_fit_replays_survey_depth_without_replacing_drawn_walls(self):
        width, depth, drawn = 33.25, 24.75, 6.625
        body = rectangle(0, 0, width, depth)
        draft = single_floor(body)
        draft['building']['porches'] = [{
            'id': 'veranda', 'name': 'Veranda', 'polygon': rectangle(3.125, depth, 22.125, depth + drawn),
            'floor': 0, 'columns': [{'at': [5.125, depth + drawn - .25], 'size': .5}],
        }]
        draft['building']['roof'] = {'sections': [{
            'id': 'porch-cover', 'level': 'L1', 'kind': 'shed', 'low_side': 'y1', 'ridge': 'x', 'pitch': 4,
            'overhang': .375, 'plate': 8, 'rect': [3.125, depth, 22.125, depth + drawn],
        }]}
        crop = {'box': [0, 0, 1, 1], 'master': [128, 128]}
        reg = twin_register.make(1)

        def uv(poly):
            return [[(x + 24.625) / 128, (103.125 - y) / 128] for x, y in poly]

        for row, trace_delta, uncertainty, bad_fit, roof_only, changes in (
                ({'edge': 3, 'feet': 8.375}, 2.75, 0, False, False, True),
                ({'side': 'rear', 'feet': 8.375}, 0, 0, False, False, True),
                ({'side': 3, 'feet': 5.875}, 2.75, .5, False, False, True),
                ({'edge': 0, 'feet': 8.375}, 2.75, 0, False, False, True),
                ({'side': 'front', 'feet': 8.375}, 2.75, 0, False, False, True),
                ({'edge': 3, 'feet': drawn + .25}, 2.75, 0, False, False, False),
                (None, 2.75, 0, False, False, False),
                (None, .375, 0, False, False, False),
                (None, 2.75, .5, False, False, False),
                ({'edge': 3, 'feet': 8.375}, 2.75, 0, True, False, False),
                (None, 2.75, 0, False, True, False)):
            with self.subTest(row=row, trace_delta=trace_delta, uncertainty=uncertainty,
                              bad_fit=bad_fit, roof_only=roof_only):
                reading = draft
                if roof_only:
                    cover, = draft['building']['roof']['sections']
                    roof = {'sections': [{**cover, 'support': {'kind': 'bracket'}, 'level': 'L1'}]}
                    reading = {'building': {**draft['building'], 'porches': [], 'roof': roof}}
                model, _ = publish_reads(reading, {'walls': [], 'rooms': []}, level='L1')
                starting = model['buildings'][0]
                build = dict(heights.build(), seq=0, events=[], cost=0)
                fit = tb._step('fit', pause='lot_placement')
                build['steps'].append(fit)
                trace_depth = drawn + trace_delta
                wide = width + (11.125 if bad_fit else 0)
                survey_body = rectangle(0, 0, wide, depth)
                # A collinear vertex before the rear wall changes its raw edge index.
                survey_body.insert(1, [width / 2, 0])
                if row and row.get('side') == 'rear':
                    survey_body.reverse()
                reading_building = {'name': 'Veranda house', 'body_outline': uv(survey_body),
                                    'outline': uv(rectangle(0, 0, wide, depth + trace_depth)),
                                    'body_dimensions': {'width_ft': width + .875, 'depth_ft': depth}}
                if row:
                    reading_building['projections'] = [{**row, 'label': f"{row['feet']:g}' COVERED VERANDA"}]
                answer = {'lot': uv(rectangle(-21.125, -15.125, 75.125, 80.625)), 'street_edge': [0, 1],
                          'edges': [{'edge': 0, 'feet': 96.25}], 'buildings': [reading_building]}
                fragment, problems = twin_reads.parse('plot', answer)
                self.assertEqual(problems, [])
                page = dict(source='survey', page=1, box=None)
                record = twin_place_reads.plot_read_record(
                    page, crop, fragment, registration={**reg, 'scale_uncertainty': uncertainty})
                suggestion, = record['suggestions']
                suggestion.update(state='accepted', building=starting['id'])
                target = dict(id=starting['id'], name='Invented', kind='house', footprint=suggestion['outline'],
                              footprint_from='plot', footprint_read=record['id'])
                registry = {'lot': {'read': record}, 'buildings': [target]}

                def solid_segments():
                    current, = tb.twin_store.current()['buildings']
                    return sorted(sorted((w['from'], w['to'])) for w in current['walls'] if w['kind'] == 'solid')

                with patch.object(tb.twin_store, 'place', return_value=registry), patch.object(
                        tb.twin_store, 'page_roles', return_value=heights.rows()[:1]):
                    for iteration in range(3):
                        if iteration == 2:
                            tb._settle(build, {**build['steps'][0], 'reread': True}, {'fragment': reading})
                        walls = solid_segments()
                        result = tb._building_fit(build)
                        self.assertEqual(bool(result['why']), bad_fit, result)
                        printed_front = row and (row.get('edge') == 0 or row.get('side') == 'front')
                        if printed_front:
                            self.assertEqual(abs(result['transform']['rotation']), 180)
                        tb._settle(build, fit, {'fragment': result})
                        house, = tb.twin_store.current_model()['buildings']
                        self.assertEqual(solid_segments(), walls)
                        cover, = house['roofs']
                        original_cover, = starting['roofs']
                        if roof_only:
                            self.assertEqual(house['porches_detail'], [])
                            self.assertEqual(cover, original_cover)
                        elif changes:
                            survey_depth = row['feet']
                            delta = survey_depth - drawn
                            porch, = house['porches_detail']
                            measured = max(p[1] for p in porch['polygon']) - depth
                            self.assertAlmostEqual(measured, survey_depth, msg=(result, house['flags'], porch))
                            room, = [r for r in house['rooms'] if r['id'] == porch['id']]
                            self.assertEqual(room['polygon'], porch['polygon'])
                            self.assertAlmostEqual(porch['columns'][0]['at'][1], depth + survey_depth - .25)
                            old_outer = max(p[1] for p in original_cover['area'])
                            for (x0, y0), (x1, y1) in zip(original_cover['area'], cover['area'], strict=True):
                                self.assertEqual(x1, x0)
                                if y0 == old_outer:
                                    self.assertAlmostEqual(y1, y0 + delta)
                                else:
                                    self.assertEqual(y1, y0)
                            self.assertEqual(cover['plate'], original_cover['plate'])
                            self.assertEqual(cover['overhang'], original_cover['overhang'])
                            for before, after in zip(original_cover['edges'], cover['edges']):
                                for field in ('pitch', 'overhang'):
                                    self.assertEqual(after.get(field), before.get(field))
                            self.assertAlmostEqual(max(p[1] for p in cover['area']) - porch['columns'][0]['at'][1],
                                                   old_outer - starting['porches_detail'][0]['columns'][0]['at'][1])
                            self.assertIn('Site survey prints', porch['survey_depth']['note'])
                            self.assertEqual(porch['survey_depth']['drawn_ft'], drawn)
                        else:
                            self.assertEqual(house['porches_detail'], starting['porches_detail'])
                            self.assertEqual(cover, original_cover)
                        self.assertEqual(house['survey_body']['outline'], suggestion['outline'])
                        self.assertTrue(any('34.125' in f['text'] and '33.25' in f['text'] for f in house['flags']),
                                        (result, house['flags'], starting['levels']))
                        review = [f['text'] for f in house['flags'] if 'traced projection' in f['text']]
                        if printed_front:
                            self.assertTrue(any('with no drawn porch or overhang' in f['text']
                                                for f in house['flags']), house['flags'])
                            self.assertTrue(any('traced projection: 0 ft' in note for note in review), review)
                        elif trace_delta > max(.5, trace_depth * uncertainty):
                            self.assertTrue(any(f'{trace_depth:g} ft' in note and f'{drawn:g} ft' in note
                                                for note in review), house['flags'])
                            if row and (row.get('edge') == 3 or row.get('side') in ('rear', 3)):
                                self.assertTrue(any(f'prints {row["feet"]:g} ft' in note for note in review))
                        else:
                            self.assertEqual(review, [])
                        if iteration == 0:
                            first = house
                        elif iteration == 1:
                            self.assertEqual(house, first)
                        else:
                            for key in ('porches_detail', 'roofs', 'survey_body'):
                                self.assertEqual(house[key], first[key], key)

    def test_projection_label_must_support_the_printed_depth(self):
        ring = rectangle(.18, .23, .47, .65)
        rows = [{'edge': 0, 'feet': 7.42, 'label': 'CANOPY'},
                {'edge': 1, 'feet': 7.42, 'label': "4.6' CANOPY"},
                {'edge': 2, 'feet': 7.42, 'label': "VERANDA 7′-5″"},
                {'edge': 3, 'feet': 7.42, 'label': "19.42' CANOPY"},
                {'edge': 0, 'feet': 7.42, 'label': '7.42" TRIM'}]
        fragment, problems = twin_reads.parse('plot', {
            'lot': rectangle(.03, .11, .93, .84), 'edges': [{'edge': 0, 'feet': 103.75}], 'street_edge': [0, 1],
            'buildings': [{'name': 'Studio', 'outline': ring, 'body_outline': ring, 'projections': rows}],
        })
        self.assertEqual(fragment['buildings'][0]['projections'], rows[2:3])
        self.assertEqual(len(problems), 4, problems)
        for i in (0, 1, 3, 4):
            self.assertTrue(any(f'.projections[{i}].label' in p for p in problems), problems)

    def test_projection_labels_allow_printed_notation_and_tenth_foot_rounding(self):
        ring = rectangle(.17, .29, .49, .71)
        for feet, label in (
                (7.125, '7\' 1½"'), (7.125, '7\'-1-1/2"'), (7.75, '93"'),
                (19.3, "19.3'x7.8'"), (7.8, "19.3'x7.8'"), (7.5, "7'-6"),
                (7.4, '7\'-5"'), (7.1875, '7\' 2¼"'),
                (7.28125, '7\' 3⅜"'), (7.489583333, '7\' 5⅞"')):
            with self.subTest(label=label, feet=feet):
                row = {'edge': 0, 'feet': feet, 'label': label}
                wrong = {**row, 'feet': 6.4}
                fragment, problems = twin_reads.parse('plot', {
                    'lot': rectangle(.04, .13, .91, .87), 'edges': [{'edge': 0, 'feet': 119.75}],
                    'street_edge': [0, 1],
                    'buildings': [{'name': 'Studio', 'outline': ring, 'body_outline': ring,
                                   'projections': [row, wrong]}],
                })
                self.assertEqual(fragment['buildings'][0]['projections'], [row], problems)
                self.assertEqual(len(problems), 1, problems)
                self.assertIn('.projections[1].label', problems[0])

    def test_projection_labels_reject_unprinted_depths(self):
        ring = rectangle(.21, .31, .57, .73)
        for label, wrong, printed in (
                ("8'-10'", 8.833, 8), ("7'-9' DECK", 7.75, 7),
                ("8' - 2 STORY PORCH", 8.167, 8), ("8'-60", 13, 8),
                ("8'-6/12 PITCH", 8.04, 8), ("LOT 96 IN BLOCK 4", 8, None),
                ("4'-15\"", 5.25, 4), ("6'11 5/4\"", 7.021, 6),
                ("3' 1⅓\"", 3.111, 3), ("4'-6A", 4.5, 4),
                ("5'-2/8P", 5.021, 5), ("6'-4 / 12", 6.028, 6),
                ("3'- 4", 3.333, 3), ("2' -4", 2.333, 2)):
            with self.subTest(label=label):
                rows = [{'edge': 0, 'feet': wrong, 'label': label}]
                if printed is not None:
                    rows.append({'edge': 1, 'feet': printed, 'label': label})
                fragment, problems = twin_reads.parse('plot', {
                    'lot': rectangle(.07, .09, .89, .92), 'edges': [{'edge': 0, 'feet': 112.625}],
                    'street_edge': [0, 1],
                    'buildings': [{'name': 'Workshop', 'outline': ring, 'body_outline': ring, 'projections': rows}],
                })
                self.assertEqual(fragment['buildings'][0]['projections'], rows[1:], problems)
                self.assertEqual(len(problems), 1, problems)
                self.assertIn('.projections[0].label', problems[0])

    def test_refit_keeps_shared_roofs_with_the_porches_they_cover(self):
        body = rectangle(0, 0, 33.625, 17.875)
        drawn, printed = 4.375, 7.625
        porches = [dict(id=name, polygon=rectangle(left, -drawn, right, 0),
                        columns=[dict(id=f'{name}-post', at=[left + 1.25, -drawn], size=.5)])
                   for name, left, right in (('a', 2.375, 13.625), ('b', 13.875, 27.375))]
        outer = [[0, 0], [2.375, 0], [2.375, -drawn], [13.625, -drawn], [13.625, 0],
                 [13.875, 0], [13.875, -drawn], [27.375, -drawn], [27.375, 0], *body[1:]]
        projection_body = [[0, 0], [13.75, 0], *body[1:]]
        evidence = dict(body_outline=body, outline=outer, axis=0, scale_uncertainty=0,
                        projection_body=projection_body, projections=[dict(edge=i, feet=printed) for i in (0, 1)])
        pose = dict(position=[0, 0], rotation=0)

        for layout in ('shared', 'touching', 'overlapping'):
            if layout == 'shared':
                spans = [('ab', 2.125, 27.625, ['b', 'a'])]
            else:
                right_edge = 13.75 if layout == 'touching' else 14.125
                left_edge = 13.75 if layout == 'touching' else 13.375
                spans = [('a', 2.125, right_edge, ['a']), ('b', left_edge, 27.625, ['b'])]
            for record in ('current', 'single id', 'no id', 'depth only'):
                for edited in ('a', 'b'):
                    for linked in (True, False):
                        with self.subTest(layout=layout, record=record, edited=edited, linked=linked):
                            sections = [dict(id=f'roof-{name}', rect=[left, -drawn, right, 0], overhang=.375)
                                        for name, left, right, _ in spans]
                            house = dict(levels=[dict(id='L1', elevation=0, ceiling=8.625, outline=body)],
                                         porches=deepcopy(porches), roof=dict(sections=sections))
                            twin_place.apply_survey(house, evidence, pose)
                            for section, (_, _, _, expected_ids) in zip(sections, spans, strict=True):
                                self.assertEqual(section['rect'][1], -printed)
                                saved = section['survey_depth']
                                if record == 'current':
                                    self.assertEqual(saved.get('porch_ids'), expected_ids)
                                else:
                                    saved.pop('porch_ids', None)
                                    saved.pop('porch_id', None)
                                    if record == 'single id':
                                        # The previous format used the first overlapping porch.
                                        saved['porch_id'] = 'b' if layout == 'touching' and section['id'] == 'roof-b' else 'a'
                                    if record == 'depth only':
                                        saved.pop('rect')
                            for porch in house['porches']:
                                if porch['id'] == edited:
                                    porch['src'] = {'person': True}
                                    porch['columns'][0]['at'][0] += .625
                            # Also check an unlink after repeated linked refits.
                            for survey in (evidence if linked else {}, {}):
                                twin_place.apply_survey(house, survey, pose)
                                for porch in house['porches']:
                                    keep = bool(survey) or porch['id'] == edited
                                    self.assertEqual(min(p[1] for p in porch['polygon']), -(printed if keep else drawn))
                                for section, (_, _, _, covered) in zip(sections, spans, strict=True):
                                    keep = bool(survey) or edited in covered
                                    self.assertEqual(section['rect'][1], -(printed if keep else drawn), section)

    def test_refit_keeps_roof_over_person_edited_porch(self):
        body = rectangle(0, 0, 46.75, 19.125)
        left, right, inner, drawn, printed = 6.875, 26.625, 19.125, 4.625, 7.25
        outer = inner + drawn
        draft = single_floor(body)
        draft['building']['porches'] = [{
            'id': 'gallery', 'polygon': rectangle(left, inner, right, outer), 'floor': 0,
            'columns': [{'at': [left + 1, outer - .25], 'size': .5},
                        {'at': [right - 1, outer - .25], 'size': .5}],
        }]
        draft['building']['roof'] = {'sections': [{
            'id': 'gallery-cover', 'level': 'L1', 'kind': 'shed', 'ridge': 'x', 'low_side': 'y1',
            'pitch': 3, 'plate': 8, 'overhang': .25, 'rect': [left, inner, right, outer],
        }]}
        crop = {'box': [0, 0, 1, 1], 'master': [160, 160]}
        registration = twin_register.make(1, origin_px=(25.75, 110.625))

        def uv(outline):
            return [[x / 160, y / 160] for x, y in (twin_register.invert(registration, p) for p in outline)]

        fragment = {'lot': uv(rectangle(-12.625, -14.375, 71.625, 63.75)), 'street_edge': [0, 1],
                    'buildings': [{'name': 'Invented gallery', 'body_outline': uv(body),
                                   'outline': uv(rectangle(0, 0, 46.75, inner + printed)),
                                   'projections': [{'edge': 2, 'feet': printed, 'label': f"{printed:g}'"}]}]}
        store = tb.twin_store

        for edit in ('move post', 'add post', 'delete post', 'move rim', 'move house wall',
                     'legacy move post', 'legacy move rim'):
            for linked in (True, False):
                with self.subTest(edit=edit, linked=linked):
                    model, _ = publish_reads(deepcopy(draft), {'walls': [], 'rooms': []}, level='L1')
                    house, = model['buildings']
                    bid = house['id']
                    build = dict(heights.build(), seq=0, events=[], cost=0)
                    fit = tb._step('fit', pause='lot_placement')
                    build['steps'].append(fit)
                    record = twin_place_reads.plot_read_record(dict(source='survey', page=1, box=None),
                                                               crop, fragment, registration=registration)
                    suggestion, = record['suggestions']
                    suggestion.update(state='accepted', building=bid)
                    target = dict(id=bid, name='Invented gallery', kind='house', footprint=suggestion['outline'],
                                  footprint_from='plot', footprint_read=record['id'], footprint_suggestion=suggestion['id'])
                    place = {'buildings': [target], 'lot': {'read': record}}
                    with patch.object(store, 'place', return_value=place), \
                         patch.object(store, 'page_roles', return_value=heights.rows()[:1]):
                        tb._settle(build, fit, {'fragment': tb._building_fit(build)})
                        after_fit, = store.current_model()['buildings']
                        porch, = after_fit['porches_detail']
                        cover, = after_fit['roofs']
                        self.assertAlmostEqual(max(p[1] for p in cover['area']), inner + printed, delta=1 / 12)
                        if not edit.startswith('legacy '):
                            self.assertEqual(cover['survey_depth']['porch_ids'], [porch['id']])
                        common = {'building': bid, 'porch': porch['id']}
                        post = porch['columns'][0].get('id') or f"post:{porch['id']}:0"
                        action = edit.removeprefix('legacy ')
                        if action in ('move rim', 'move house wall'):
                            rim = action == 'move rim'
                            y = (max if rim else min)(p[1] for p in porch['polygon'])
                            joints = {j['id']: j['at'] for j in after_fit['joints']}
                            hosts = [w['id'] for w in after_fit['walls']
                                     if w['kind'] == ('separator' if rim else 'solid')
                                     and all(abs(joints[j][1] - y) < 1 / 12 for j in w['joints'])
                                     and min(joints[j][0] for j in w['joints']) < (left + right) / 2
                                     < max(joints[j][0] for j in w['joints'])]
                            host, = hosts
                            operation = dict(op='move_wall', wall=host, by=-1.375 if rim else .875)
                        else:
                            operation = {
                                'move post': dict(op='update_porch_post', post=post,
                                                  at=[left + 2, inner + printed - .25]),
                                'add post': dict(op='add_porch_post', at=[left + 4, inner + printed - .25]),
                                'delete post': dict(op='delete_porch_post', post=post),
                            }[action]

                        def apply_edit(model):
                            if edit.startswith('legacy '):
                                model['buildings'][0]['roofs'][0]['survey_depth'].pop('porch_ids')
                            return twin_model_ops.apply(model, {**common, **operation})[0]

                        store.update_model(apply_edit)
                        edited, = store.current_model()['buildings']
                        edited_porch, = edited['porches_detail']
                        edited_room = next(room for room in edited['rooms'] if room['id'] == porch['id'])
                        if action.endswith('post'):
                            self.assertNotEqual(edited_porch['columns'], porch['columns'])
                        else:
                            original_room = next(room for room in after_fit['rooms'] if room['id'] == porch['id'])
                            self.assertNotEqual(edited_room['polygon'], original_room['polygon'])
                        self.assertTrue(edited_porch.get('src', {}).get('person')
                                        or edited_room.get('src', {}).get('person'))
                        edited_cover, = edited['roofs']
                        if not linked:
                            target.pop('footprint_read')
                        for _ in range(2):
                            tb._settle(build, fit, {'fragment': tb._building_fit(build)})
                            refitted, = store.current_model()['buildings']
                            refitted_cover, = refitted['roofs']
                            self.assertEqual(max(p[1] for p in refitted_cover['area']),
                                             max(p[1] for p in edited_cover['area']))
                            self.assertEqual(refitted_cover['survey_depth'],
                                             {**edited_cover['survey_depth'], 'porch_ids': [porch['id']]})

    def test_restore_posts_by_id_and_skip_mismatched_idless_lists(self):
        for identified in (True, False):
            with self.subTest(identified=identified):
                body = rectangle(0, 0, 27.625, 14.875)
                columns = [
                    {'at': [4.625, 20.375], 'size': .5},
                    {'at': [9.125, 19.625], 'size': .5},
                    {'at': [15.375, 20.5], 'size': .5},
                ]
                if identified:
                    for post, column in zip(('a', 'b', 'c'), columns, strict=True):
                        column['id'] = post
                porch = {'id': 'deck', 'polygon': rectangle(2.125, 14.875, 17.125, 20.625), 'columns': columns}
                house = {'levels': [{'id': 'L1', 'outline': body, 'elevation': 0, 'ceiling': 8.25}],
                         'porches': [porch]}
                evidence = {'outline': body, 'body_outline': body, 'projection_body': body, 'axis': 0,
                            'scale_uncertainty': 0, 'projections': [{'edge': 2, 'feet': 8.125}]}
                pose = {'position': [0, 0], 'rotation': 0}
                drawn = deepcopy(columns)
                twin_place.apply_survey(house, evidence, pose)
                # A missing post, with the two survivors in reverse order.
                porch['columns'] = [columns[2], columns[0]]
                expected = [drawn[2], drawn[0]] if identified else deepcopy(porch['columns'])
                twin_place.apply_survey(house, {}, pose)
                self.assertEqual(porch['columns'], expected)

    def survey_frontage(self):
        width, depth, porch_depth = 43.5, 16.875, 5.375
        body = rectangle(0, 0, width, depth)
        outer = rectangle(0, 0, width, depth + porch_depth)
        porch = {'id': 'terrace', 'polygon': rectangle(1.75, depth, 13.375, depth + porch_depth),
                 'columns': [{'at': [3.75, 21.875], 'size': .625}]}
        roof = {'id': 'terrace-cover', 'rect': [1.75, depth, 13.375, depth + porch_depth]}
        house = {'levels': [{'id': 'L1', 'outline': body, 'elevation': 0, 'ceiling': 8.75}],
                 'porches': [porch], 'rooms': [], 'roof': {'sections': [roof]}, 'openings': []}
        evidence = {'outline': outer, 'body_outline': body, 'projection_body': body, 'axis': 0,
                    'scale_uncertainty': 0, 'projections': [{'edge': 2, 'feet': 7.625}]}
        return house, evidence, {'position': [0, 0], 'rotation': 0}

    def test_one_projection_does_not_resize_two_porches(self):
        house, evidence, pose = self.survey_frontage()
        house['porches'].append({'id': 'stoop', 'polygon': rectangle(29.25, 16.875, 34.5, 19.625)})
        evidence['outline'] = [[0, 0], [43.5, 0], [43.5, 16.875], [34.5, 16.875],
                               [34.5, 19.625], [29.25, 19.625], [29.25, 16.875],
                               [13.375, 16.875], [13.375, 24.5], [1.75, 24.5], [1.75, 16.875], [0, 16.875]]
        before = deepcopy(house['porches'])
        notes = twin_place.apply_survey(house, evidence, pose)
        self.assertEqual(house['porches'], before)
        self.assertTrue(any(all(term in n for term in ('7.625 ft', 'terrace', 'stoop')) for n in notes))
        self.assertFalse(any(f.get('piece') == 'stoop' and 'survey prints' in f['text'].lower()
                             for f in house['flags']))

    def test_eave_dimension_cannot_shrink_a_drawn_porch(self):
        house, evidence, pose = self.survey_frontage()
        before = deepcopy(house['porches'])
        evidence['projections'][0]['feet'] = 1.375
        notes = twin_place.apply_survey(house, evidence, pose)
        self.assertEqual(house['porches'], before)
        self.assertTrue(any('1.375 ft' in n and '5.375 ft' in n and 'Check' in n for n in notes))

    def test_survey_rerun_restores_drawn_porch_and_roof_without_support(self):
        for reason in ('drawn depth', 'no projections', 'unlinked', 'review', 'legacy unlinked'):
            with self.subTest(reason=reason):
                house, evidence, pose = self.survey_frontage()
                house['porch'] = deepcopy(house['porches'][0])
                house['rooms'] = [{'id': 'terrace', 'kind': 'porch', 'polygon': deepcopy(house['porch']['polygon'])}]
                before = deepcopy(house)
                twin_place.apply_survey(house, evidence, pose)
                self.assertIn('survey_depth', house['porches'][0])
                if reason == 'drawn depth':
                    evidence['projections'][0]['feet'] = 5.375
                elif reason == 'no projections':
                    evidence.pop('projections')
                elif reason in ('unlinked', 'legacy unlinked'):
                    evidence = {}
                    if reason == 'legacy unlinked':
                        saved = house['porches'][0]['survey_depth']
                        saved.pop('polygon')
                        saved.pop('columns')
                        house['roof']['sections'][0]['survey_depth'].pop('rect')
                twin_place.apply_survey(house, evidence, pose, review=reason == 'review')
                for actual, original in zip([house['porches'][0], house['porch'], house['rooms'][0],
                                             house['roof']['sections'][0]],
                                            [before['porches'][0], before['porch'], before['rooms'][0],
                                             before['roof']['sections'][0]], strict=True):
                    self.assertNotIn('survey_depth', actual)
                    for key in ('polygon', 'columns', 'rect'):
                        self.assertEqual(actual.get(key), original.get(key))
                self.assertFalse(any('survey prints' in f['text'].lower() for f in house['flags']))

    def test_growing_porch_under_shared_roof_flags_uncovered_strip(self):
        house, evidence, pose = self.survey_frontage()
        roof, = house['roof']['sections']
        roof.update(id='shared-roof', rect=[0, 0, 43.5, 22.25])
        before = deepcopy(roof)
        notes = twin_place.apply_survey(house, evidence, pose)
        self.assertEqual(roof, before)
        self.assertIn('survey_depth', house['porches'][0])
        self.assertTrue(any(all(term in n for term in ('uncovered', '2.25 ft', 'shared-roof', 'terrace'))
                            for n in notes))

    def test_neighbour_depth_leaves_the_roof_over_an_edited_porch(self):
        for edited in (True, False):
            with self.subTest(edited=edited):
                house, evidence, pose = self.survey_frontage()
                gallery = {'id': 'gallery', 'polygon': rectangle(15.125, 16.875, 25.875, 22.25)}
                if edited:
                    gallery['src'] = {'person': True}
                house['porches'].append(gallery)
                body = [[0, 0], [43.5, 0], [43.5, 16.875], [14.25, 16.875], [0, 16.875]]
                evidence.update(projection_body=body, projections=[{'edge': 3, 'feet': 7.625}])
                roof, = house['roof']['sections']
                roof.update(rect=[1.75, 16.875, 25.875, 22.25], overhang=.375)
                before = deepcopy(roof['rect'])
                for _ in range(3):
                    notes = twin_place.apply_survey(house, evidence, pose)
                    self.assertEqual(max(p[1] for p in house['porches'][0]['polygon']), 24.5)
                    self.assertEqual(gallery['polygon'], rectangle(15.125, 16.875, 25.875, 22.25))
                    strip = [n for n in notes if all(t in n for t in ('uncovered', '1.875 ft', 'terrace', 'terrace-cover'))]
                    if edited:
                        self.assertEqual(roof['rect'], before)
                        self.assertNotIn('survey_depth', roof)
                        self.assertEqual(len(strip), 1)
                    else:
                        self.assertEqual(roof['rect'][3], 24.5)
                        self.assertEqual(strip, [])
                twin_place.apply_survey(house, {}, pose)
                self.assertEqual(roof['rect'], before)

    def shared_frontage(self, gallery_edge):
        house, evidence, pose = self.survey_frontage()
        gallery = {'id': 'gallery', 'polygon': rectangle(15.125, 16.875, 25.875, gallery_edge), 'src': {'person': True}}
        house['porches'].append(gallery)
        body = [[0, 0], [43.5, 0], [43.5, 16.875], [14.25, 16.875], [0, 16.875]]
        evidence.update(projection_body=body, projections=[{'edge': 3, 'feet': 7.625}])
        roof, = house['roof']['sections']
        roof.update(rect=[1.75, 16.875, 25.875, 22.25], overhang=.375)
        return house, evidence, pose, gallery, roof

    def test_shared_roof_stays_when_the_other_porch_depth_was_edited(self):
        for gallery_edge in (18.5, 19.625, 21.375, 22.25, 23.875, 26.125):
            with self.subTest(gallery_edge=gallery_edge):
                house, evidence, pose, gallery, roof = self.shared_frontage(gallery_edge)
                before, drawn = deepcopy(roof['rect']), deepcopy(gallery['polygon'])
                for _ in range(2):
                    notes = twin_place.apply_survey(house, evidence, pose)
                    self.assertEqual(max(p[1] for p in house['porches'][0]['polygon']), 24.5)
                    self.assertEqual(gallery['polygon'], drawn)
                    self.assertEqual(roof['rect'], before)
                    self.assertEqual(sum('uncovered 1.875 ft' in n and 'terrace-cover' in n for n in notes), 1)

    def test_kept_roof_flags_a_later_longer_printed_depth(self):
        house, evidence, pose, gallery, roof = self.shared_frontage(22.25)
        del gallery['src']
        twin_place.apply_survey(house, evidence, pose)
        self.assertEqual(roof['rect'][3], 24.5)
        gallery['src'] = {'person': True}
        evidence['projections'][0]['feet'] = 9.875
        for _ in range(2):
            notes = twin_place.apply_survey(house, evidence, pose)
            self.assertEqual(roof['rect'][3], 24.5)
            self.assertEqual(max(p[1] for p in house['porches'][0]['polygon']), 26.75)
            self.assertEqual(sum('uncovered 1.875 ft' in n and 'terrace-cover' in n for n in notes), 1)

    def test_no_strip_flag_where_the_porch_has_its_own_roof(self):
        house, evidence, pose, _, roof = self.shared_frontage(22.25)
        own = {'id': 'terrace-own', 'rect': [1.75, 16.875, 13.375, 22.25], 'overhang': .375}
        for sections in ([roof, own], [own, roof]):
            with self.subTest(first=sections[0]['id']):
                case = deepcopy({**house, 'roof': {'sections': sections}})
                notes = twin_place.apply_survey(case, evidence, pose)
                rects = {s['id']: s['rect'] for s in case['roof']['sections']}
                self.assertEqual(rects['terrace-own'][3], 24.5)
                self.assertEqual(rects['terrace-cover'][3], 22.25)
                self.assertFalse([n for n in notes if 'uncovered' in n])

    def test_strip_flag_counts_only_roofs_over_the_strip(self):
        cases = {'beyond the porch': ([[0, 30, 40, 40]], 1),
                 'starts inside the strip': ([[0, 23.875, 40, 40]], 1),
                 'over the wall and porch': ([[0, 0, 40, 25]], 0),
                 'two halves': ([[7.5, 0, 13.375, 25], [1.75, 0, 7.5, 25]], 0),
                 'one half': ([[1.75, 0, 7.5, 25]], 1),
                 'two parts with a gap': ([[1.75, 0, 6, 25], [8, 0, 13.375, 25]], 1)}
        for name, (rects, expected) in cases.items():
            with self.subTest(name):
                house, evidence, pose, _, roof = self.shared_frontage(22.25)
                house['roof']['sections'] += [{'id': f'other-{i}', 'rect': rect} for i, rect in enumerate(rects)]
                notes = twin_place.apply_survey(house, evidence, pose)
                self.assertEqual(roof['rect'][3], 22.25)
                self.assertEqual(sum('uncovered 1.875 ft' in n and 'terrace-cover' in n for n in notes), expected)

    def test_a_shape_disagreement_flags_each_skipped_depth(self):
        house, evidence, pose = self.survey_frontage()
        before = deepcopy(house['porches'])
        notes = twin_place.apply_survey(house, evidence, pose, review=True)
        self.assertEqual(house['porches'], before)
        skipped = [n for n in notes if all(t in n for t in ('7.625 ft', '5.375 ft', 'terrace', 'shape'))]
        self.assertEqual(len(skipped), 1)
        self.assertTrue(any(f['text'] == skipped[0] and f.get('piece') == 'terrace' for f in house['flags']))

    def test_equal_readings_of_one_depth_do_not_conflict(self):
        house, evidence, pose = self.survey_frontage()
        evidence['projections'] = [{'edge': 2, 'feet': 7.42}, {'edge': 2, 'feet': 7 + 5 / 12}]
        notes = twin_place.apply_survey(house, evidence, pose)
        self.assertFalse([n for n in notes if 'disagree' in n])
        self.assertAlmostEqual(max(p[1] for p in house['porches'][0]['polygon']), 16.875 + 7.42, delta=.01)

    def test_conflicting_printed_depths_are_flagged_not_applied(self):
        house, evidence, pose = self.survey_frontage()
        evidence['projections'].append({'edge': 2, 'feet': 6.875})
        before = deepcopy(house['porches'])
        notes = twin_place.apply_survey(house, evidence, pose)
        self.assertEqual(house['porches'], before)
        self.assertTrue(any(all(t in n for t in ('6.875 ft', '7.625 ft', 'terrace', 'disagree')) for n in notes))

    def test_tip_weld_drops_collapsed_separator(self):
        points = {'a': [1.25, 3.625], 'b': [19.875, 3.625],
                  'tip-a': [6.125, 3.6250007], 'tip-b': [6.125, 3.6249994],
                  'upper': [6.125, 12.625], 'lower': [6.125, -.875]}
        walls = [{'id': name, 'kind': kind, 'joints': ends} for name, kind, ends in (
            ('carrier', 'solid', ['a', 'b']), ('upper-arm', 'solid', ['upper', 'tip-a']),
            ('lower-arm', 'solid', ['lower', 'tip-b']), ('closure', 'separator', ['tip-a', 'tip-b']))]
        self.assertEqual(twin_model_bridge._land_rounded_tips(walls, points, {'a', 'b'}), {'tip-b'})
        self.assertEqual([w['id'] for w in walls], ['carrier', 'upper-arm', 'lower-arm'])
        self.assertEqual(walls[1]['joints'][1], walls[2]['joints'][1])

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
