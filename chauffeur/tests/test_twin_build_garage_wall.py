"""Garage door placement from invented registered floor plans."""
from copy import deepcopy
import json
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_twin_build_wall_check import SheetReader, _house, _rooms, _sheet
from services import twin_build as tb, twin_details, twin_drawn_walls, twin_edit, twin_register, twin_store as ts

FLAG = 'The drawing shows this garage door on another wall, so I moved it. Check it.'


def wall(wid, a, b, **fields):
    return dict(id=wid, level='L1', exterior=True, height=10, thickness=.36,
                **{'from': list(a), 'to': list(b)}, **fields)


def row(a, b, thickness=.34):
    return {'from': list(a), 'to': list(b), 'thickness': thickness, 'confidence': .95}


def opening(oid, host, at, width=16, **fields):
    return dict(id=oid, wall=host, at=at, width=width, kind='garage', head=7.9,
                sill=0, leaf_count=2, src=fields.pop('src', {'step': 'draft', 'sheet': 'test', 'page': 1}),
                **fields)


def layout(*, single=False):
    ring = [[0, 0], [30, 0], [30, 24], [0, 24]]
    walls = [wall(key, a, b) for key, a, b in zip(
        ('front', 'side', 'back', 'left'), ring, ring[1:] + ring[:1])]
    door = opening('double', 'front', 15) if not single else opening('single', 'front', 15, 9)
    house = {'id': 'house', 'levels': [{'id': 'L1', 'name': 'Main', 'outline': ring,
                                        'elevation': 0, 'ceiling': 10}],
             'walls': walls, 'openings': [door], 'rooms': [], 'roof': {'sections': []}}
    return house


def front(bay=1.03):
    # Runs against the draft door, including the off-line bay.
    return [row((4, .04), (11, .04)), row((11, -bay), (19.7, -bay), .53),
            row((19.7, .09), (26, .09))]


def side(*, width=17, offset=.55, x=30):
    return [row((x + offset, 0), (x + offset, 3)),
            row((x + offset + .09, 3), (x + offset + .09, 3 + width), .52),
            row((x + offset, 3 + width), (x + offset, 24))]


class GeometryTests(unittest.TestCase):
    def apply(self, house, rows, *, registration=True, tombstones=()):
        reg = {'scale': 1, 'angle': 0, 'tx': 0, 'ty': 0}
        pages = [{'source': 'test', 'page': 1, 'level': 'L1', 'rows': rows, 'ink': {}}]
        with (patch.object(ts, 'registration', return_value=reg if registration else None),
              patch.object(twin_register, 'apply', side_effect=lambda _, point: point),
              patch.object(twin_drawn_walls, 'ink_reader', return_value=lambda *_: False),
              patch.object(ts, 'tombstones', return_value=list(tombstones))):
            tb._apply_drawn_walls(house, {}, {'id': 'draft_rooms-1', 'level': 'L1',
                                            'source': 'test', 'page': 1}, pages)
        return house

    def test_moves_double_and_keeps_identity_height_and_photo_reference(self):
        house = layout()
        before = deepcopy(house['openings'][0])
        self.apply(house, front() + side())
        door, = house['openings']
        self.assertEqual((door['wall'], door['at'], door['width']), ('side', 11.5, 16))
        for key in ('id', 'kind', 'head', 'sill', 'leaf_count'):
            self.assertEqual(door[key], before[key])
        self.assertEqual(tb._height_openings(house)[1]['double']['head'], 7.9)
        first = deepcopy(house)
        self.apply(house, front() + side())
        self.assertEqual(house, first)
        flag, = [f for f in house['flags'] if f['text'] == FLAG]
        self.assertEqual((flag['piece'], flag['at']), ('double', [30, 11.5]))

    def test_photo_missing_flag_removed_after_relocation_and_replay(self):
        house = layout()
        missing = dict(level='L1', text='The photos show a garage door missing from the drawing. Check it.',
                       source='facade photos', facade_missing=dict(kind='garage', center=[30,11.5], wall=[[30,0],[30,24]]))
        house['flags'] = [deepcopy(missing)]
        self.apply(house, front() + side())
        self.assertNotIn(missing, house['flags'])
        house['flags'].append(deepcopy(missing))
        self.apply(house, front() + side())
        self.assertNotIn(missing, house['flags'])

    def test_deep_bay_still_explains_the_old_span(self):
        for bay, expected in ((2.1, 'side'), (3.2, 'front')):
            house = layout()
            self.apply(house, front(bay) + side())
            self.assertEqual(house['openings'][0]['wall'], expected, bay)

    def test_recessed_door_and_long_parallel_ink_keep_the_existing_door(self):
        for label, drawn in (
                ('porch', row((2, -1.7), (28, -1.7), .53)),
                ('recessed', row((7, 1.4), (23, 1.4), .53)),
                ('shelf', row((3, 1.5), (27, 1.5), .26))):
            with self.subTest(label=label):
                house = layout()
                self.apply(house, [drawn, *side()])
                self.assertEqual(house['openings'][0]['wall'], 'front')

    def test_preserves_printed_width_and_snaps_nearest_fitting_width(self):
        for printed, expected in ((False, 18), (True, 16)):
            house = layout()
            if printed:
                house['openings'][0]['printed_width'] = True
            self.apply(house, front() + side(width=19))
            self.assertEqual(house['openings'][0]['width'], expected)

    def test_leaves_supported_ambiguous_sparse_and_wrong_class_doors(self):
        left = side(x=0, offset=-.55)
        supported = [row((0, 0), (7, 0)), row((7, .08), (23, .08), .54), row((23, 0), (30, 0))]
        for rows, registered in ((supported + side(), True), (front() + side() + left, True),
                                 ([], True), (front() + side(), False), (side(), True),
                                 (front() + side(width=9), True)):
            house = layout()
            self.apply(house, rows, registration=registered)
            self.assertEqual(house['openings'][0]['wall'], 'front')

    def test_long_bay_is_not_a_single_door(self):
        house = layout(single=True)
        # A single draft door spans a continuous thin wall. The only alternative
        # is a thick piece set outside the line of both jambs.
        rows = [row((0, 0), (30, 0)), row((30, 0), (30, 4)),
                row((31.02, 4), (31.02, 13), .55), row((30, 13), (30, 24))]
        self.apply(house, rows)
        self.assertEqual(house['openings'][0]['wall'], 'front')

    def test_hand_edits_and_tombstones_win(self):
        for protect in ('door', 'source wall', 'target wall', 'source deletion', 'target deletion'):
            house = layout()
            stones = []
            if protect == 'door':
                house['openings'][0]['src']['person'] = True
            elif protect.endswith('wall'):
                house['walls'][int(protect == 'target wall')]['src'] = {'person': True}
            else:
                endpoints = ((30, 4), (30, 18)) if protect.startswith('target') else ((7, 0), (23, 0))
                a, b = endpoints
                stones.append({'kind': 'opening', 'building': 'house', 'level': 'L1',
                               'src': {'sheet': 'test', 'page': 1}, 'geometry': {'from': a, 'to': b}})
            self.apply(house, front() + side(), tombstones=stones)
            self.assertEqual(house['openings'][0]['wall'], 'front', protect)

    def test_two_doors_one_wrong(self):
        house = layout()
        house['openings'].append(opening('single', 'left', 13, 9))
        single = deepcopy(house['openings'][1])
        known = [row((0, 24), (0, 16)), row((.08, 16), (.08, 6), .52), row((0, 6), (0, 0))]
        self.apply(house, front() + side() + known)
        self.assertEqual(house['openings'][0]['wall'], 'side')
        self.assertEqual(house['openings'][1], single)

    def test_one_move_can_free_the_other_doors_run_in_the_same_check(self):
        house = layout(single=True)
        house['rooms'] = [{'level': 'L1', 'polygon': house['levels'][0]['outline']}]
        house['openings'].append(opening('double', 'side', 11.5))
        rows = [row((0, 0), (30, 0)), *side(width=9), *side(x=0, offset=-.55)]
        self.apply(house, rows)
        self.assertEqual({o['id']: o['wall'] for o in house['openings']},
                         {'single': 'side', 'double': 'left'})
        first = deepcopy(house)
        self.apply(house, rows)
        self.assertEqual(house, first)

    def test_rotated_lines(self):
        house = layout()
        rows = front() + side()
        angle = .29
        for obj in [*house['walls'], *rows]:
            for key in ('from', 'to'):
                x, y = obj[key]
                obj[key] = [x * math.cos(angle) - y * math.sin(angle),
                            x * math.sin(angle) + y * math.cos(angle)]
        self.apply(house, rows)
        self.assertEqual(house['openings'][0]['wall'], 'side')

    def test_room_boundaries_choose_the_garages_wall(self):
        house = layout()
        house['rooms'] = [{'level': 'L1', 'polygon': [[5, 0], [30, 0], [30, 24], [5, 24]]},
                          {'level': 'L1', 'polygon': [[0, 0], [5, 0], [5, 24], [0, 24]]}]
        self.apply(house, front() + side() + side(x=0, offset=-.55))
        self.assertEqual(house['openings'][0]['wall'], 'side')


class GarageReader(SheetReader):
    def __call__(self, kind, images, context, *, run, step):
        if kind == 'draft':
            answer = super().__call__(kind, images, context, run=run, step=step)
            answer['building'] = layout()
            return answer
        if kind == 'draft_rooms':
            return {'walls': [], 'rooms': [], 'openings': []}
        if kind == 'draft_tiles':
            observations = []
            for x, w, confidence in ((9, 2, .5), (15, 8, .4), (21, 2, .5)):
                px = twin_details.to_pixels(context['tile']['pixel_to_feet'], [x, 0])
                if all(0 <= coordinate <= extent for coordinate, extent in zip(px, context['tile']['size'])):
                    observations.append({'centre': px, 'kind': 'window', 'width': w, 'sill': 3,
                                         'head': 6, 'confidence': confidence})
            return {'walls': [], 'openings': observations}
        return super().__call__(kind, images, context, run=run, step=step)


class BuildTests(unittest.TestCase):
    def test_whole_sheet_tag_keeps_its_printed_width_through_rooms(self):
        class PrintedReader(GarageReader):
            def __call__(self, kind, images, context, *, run, step):
                answer = super().__call__(kind, images, context, run=run, step=step)
                if kind == 'draft':
                    answer['building'] = layout(single=True)
                    answer['building']['openings'][0]['size_tag'] = '9079'
                return answer

        _, pixel = _sheet()
        rows = [{**r, 'from': pixel(r['from']), 'to': pixel(r['to']),
                 'thickness': r['thickness'] * 16}
                for r in [row((0, 0), (30, 0)), *side(width=10.5)]]
        with patch.object(twin_drawn_walls, 'find', return_value=rows):
            bid = tb.start({'part': 'house'}, reader=PrintedReader(pixel), inline=True)
        self.assertEqual(tb.status(bid)['state'], 'done')
        house = _house()
        door, = [o for o in house['openings'] if o['kind'] == 'garage']
        self.assertEqual(door['width'], 9)
        carrier = next(w for w in house['walls'] if w['id'] == door['wall'])
        self.assertTrue(all(abs(carrier[key][0] - 30) < .1 for key in ('from', 'to')))

    def test_windows_recovered_and_replays_keep_door_identity(self):
        _, pixel = _sheet()
        rows = [{**r, 'from': pixel(r['from']), 'to': pixel(r['to']),
                 'thickness': r['thickness'] * 16} for r in front() + side()]
        reader = GarageReader(pixel)
        door_ids = []
        delayed_tiles = []

        real_settle = tb._settle

        def settle(build, step, result, decision=None):
            if step['kind'] == 'draft_tiles' and not delayed_tiles:
                # Simulate a prior build that saved the observations but lost
                # the windows. Leave the tile settlement until after rooms.
                delayed_tiles.append(step['id'])
                return
            if step['kind'] == 'draft_rooms':
                door_ids.extend(o['id'] for o in _house()['openings'] if o['kind'] == 'garage')
            return real_settle(build, step, result, decision)

        with (patch.object(twin_drawn_walls, 'find', return_value=rows) as finder,
              patch.object(tb, '_settle', side_effect=settle)):
            bid = tb.start({'part': 'house'}, reader=reader, inline=True)
            self.assertEqual(tb.status(bid)['state'], 'done')
            build, rooms, path = _rooms(bid)
            tiles, = [s for s in build['steps'] if s['kind'] == 'draft_tiles']

            def selected():
                house = _house()
                walls = {w['id']: w for w in house['walls']}
                door, = [o for o in house['openings'] if o['kind'] == 'garage']
                self.assertTrue(all(abs(walls[door['wall']][key][0] - 30) < .1 for key in ('from', 'to')))
                self.assertEqual(door['id'], door_ids[0])
                self.assertEqual(door['head'], 7.9)
                windows = [o for o in house['openings'] if o['kind'] == 'window']
                self.assertEqual(len(windows), 2)
                self.assertTrue(all(walls[o['wall']]['from'][1] == walls[o['wall']]['to'][1] == 0 for o in windows))
                self.assertEqual(sum(f['text'] == FLAG for f in house['flags']), 1)
                return door, sorted(windows, key=lambda o: o['at'])

            expected = selected()
            with ts.LIFECYCLE, tb._LOCK:
                for step in (rooms, tiles, rooms):
                    tb._settle(build, step, json.loads(tb._cache_path(build, step).read_text(encoding='utf-8')))
            self.assertEqual(selected(), expected)
            for step_id in (rooms['id'], tiles['id'], 'draft'):
                tb.reread(bid, step_id, reader=reader, inline=True)
                self.assertEqual(tb.status(bid)['state'], 'done')
                self.assertEqual(selected(), expected)
            self.assertEqual(finder.call_count, 1)

            def delete_door(plan):
                house = plan['buildings'][0]
                door = next(o for o in house['openings'] if o['kind'] == 'garage')
                house['openings'].remove(door)
                return plan

            house = _house()
            door, = [o for o in house['openings'] if o['kind'] == 'garage']
            stone = twin_edit._tombstone('opening', door, house)
            ts.update_current(delete_door, kind='edit', state_mutator=lambda state: state['tombstones'].append(stone))
            tb.reread(bid, 'draft', reader=reader, inline=True)
            self.assertEqual(tb.status(bid)['state'], 'done')
            self.assertFalse([o for o in _house()['openings'] if o['kind'] == 'garage'])


if __name__ == '__main__':
    unittest.main()
