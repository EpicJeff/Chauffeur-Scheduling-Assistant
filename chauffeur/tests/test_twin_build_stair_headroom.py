"""Build and reread invented stacked flights through the normal settle path."""
from functools import lru_cache
import unittest
from unittest.mock import patch

from test_twin_build_details import InventedReader, build, engine, rectangle
from services import twin_build, twin_details, twin_joints, twin_pdf, twin_store


TURNED = 'I turned this stair round so there is headroom under it. Check it.'


def setUpModule():
    # Share the invented sheets and their rasters across isolated builds.
    pdf = lru_cache(maxsize=None)(engine._pdf)
    render_page = twin_pdf.render_page

    @lru_cache(maxsize=None)
    def raster(data, page, **options):
        with render_page(data, page, **options) as image:
            return image.copy()

    def render(data, page, **options):
        return raster(data, page, **{**options, 'dpi': 100}).copy()

    for module, name, replacement in ((engine, '_pdf', pdf), (twin_pdf, 'render_page', render)):
        fixture = patch.object(module, name, replacement)
        fixture.start()
        unittest.addModuleCleanup(fixture.stop)


class Reader(InventedReader):
    def __init__(self, *, reverse_order=False, same_way=False, offset=0, detail=None,
                 person=None, rise=10, turn=False, shifted=False):
        super().__init__(above=True)
        self.reverse_order = reverse_order
        self.same_way = same_way
        self.offset = offset
        self.detail = detail or {}
        self.person = person
        self.rise = rise
        self.turn = turn
        self.shifted = shifted

    def __call__(self, kind, images, context, *, run, step):
        if kind == 'draft':
            draft = super().__call__(kind, images, context, run=run, step=step)
            house = draft['building']
            house['levels'][1]['elevation'] = self.rise
            house['levels'][2]['elevation'] = 2 * self.rise
            lower, = house['stairs']
            lower['rise_to'] = self.rise
            y = 14 + self.offset
            foot, top = (3 if self.shifted else 7), 17
            upper = {'id': 'upper', 'level': 'L2', 'to_level': 'L3', 'rise_to': 2 * self.rise,
                     'from': [top if self.same_way else foot, y],
                     'to': [foot if self.same_way else top, y],
                     'width': 3}
            house['stairs'] = [upper, lower] if self.reverse_order else [lower, upper]
            return draft
        if kind == 'stair_detail':
            marks = self.detail.get(context['stair']['level'], ())
            frame = context['views'][0]['pixel_to_feet']
            y = context['stair']['from'][1]
            views = []
            for mark, top, confidence in marks:
                pixel = twin_details.to_pixels(frame, [top, y])
                if mark == 'landing':
                    views.append({'image': 1, 'open_landing': pixel, 'landing_confidence': confidence})
                else:
                    foot = twin_details.to_pixels(frame, [24 - top, y])
                    views.append({'image': 0, 'arrow_start': foot, 'arrow_tip': pixel,
                                  'arrow_confidence': confidence})
            return {'views': views}
        return super().__call__(kind, images, context, run=run, step=step)


class HeadroomTests(unittest.TestCase):
    def run_build(self, reader):
        merge = twin_build._merge_draft

        def protect(*args, **kwargs):
            merge(*args, **kwargs)
            if args[1]['kind'] == 'draft':
                for stair in args[3]['stairs']:
                    if stair['level'] == reader.person:
                        stair.update(src={'person': True}, style='closed')
                    if reader.turn and stair['level'] == 'L2':
                        stair.update(path=[[7, 14], [17, 14], [17, 20]], to=[17, 20])

        with patch.object(twin_build, '_merge_draft', side_effect=protect), \
                patch.object(twin_build, '_drawn_walls', return_value=[]):
            plan, state = build(reader, floors=('Main', 'Upper', 'Attic'))
        self.assertEqual(state['state'], 'done', state['events'][-6:])
        return plan['buildings'][0], state

    def check_flights(self, house, tops, turned=None):
        stairs = {s['level']: s for s in house['stairs']}
        self.assertEqual({lid: stairs[lid]['to'][0] for lid in ('L1', 'L2')}, dict(zip(('L1', 'L2'), tops)))
        self.assertEqual([f['piece'] for f in house.get('flags', []) if f['text'] == TURNED],
                         [stairs[turned]['id']] if turned else [])
        if turned:
            self.assertEqual(stairs['L2'].get('style'), 'closed')

    def test_crossing_flights_with_missing_details_in_both_orders(self):
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                house, state = self.run_build(Reader(reverse_order=reverse))
                order = [s['level'] for s in state['steps'] if s['kind'] == 'stair_detail']
                self.assertEqual(order, ['L2', 'L1'] if reverse else ['L1', 'L2'])
                self.check_flights(house, (7, 7), 'L2')

    def test_equal_evidence_and_reread(self):
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                reader = Reader(reverse_order=reverse, detail={
                    'L1': [('landing', 7, .6)], 'L2': [('landing', 17, .6)]})
                house, state = self.run_build(reader)
                self.check_flights(house, (7, 7), 'L2')
                upper = next(s for s in state['steps'] if s['kind'] == 'stair_detail' and s['level'] == 'L2')
                state = twin_build.reread(state['id'], upper['id'], reader=reader, inline=True)
                self.assertEqual(state['state'], 'done', state['events'][-6:])
                self.check_flights(twin_store.current()['buildings'][0], (7, 7), 'L2')

    def test_read_tolerance_and_evidence_choose_the_flight(self):
        lower = [('landing', 7, .6)]
        upper = [('landing', 17, .6)]
        for detail, tops, turned in (
                ({}, (7, 3), 'L2'),
                ({'L1': lower, 'L2': upper}, (7, 3), 'L2'),
                ({'L1': lower}, (7, 3), 'L2'),
                ({'L2': upper}, (17, 17), 'L1')):
            with self.subTest(detail=detail):
                house, state = self.run_build(Reader(shifted=True, detail=detail))
                self.check_flights(house, tops, turned)
                self.assertEqual(sum('6.25 ft' in e.get('text', '') for e in state['events']), int(turned == 'L2'))

    def test_as_drawn_headroom_within_tolerance(self):
        house, state = self.run_build(Reader(shifted=True, same_way=True))
        self.check_flights(house, (7, 3))
        self.assertEqual(sum('6.25 ft' in e.get('text', '') for e in state['events']), 1)

    def test_short_storeys_keep_confident_lower_flight_and_prefer_near_clear_upper(self):
        for rise in (10, 9.5, 9):
            for confident in (False, True):
                with self.subTest(rise=rise, confident=confident):
                    detail = {'L1': [('landing', 7, .95)]} if confident else {}
                    house, state = self.run_build(Reader(shifted=True, rise=rise, detail=detail))
                    turn_upper = rise == 10 or not confident
                    self.check_flights(house, (7, 3 if turn_upper else 17), 'L2' if turn_upper else None)
                    self.assertTrue(any('measured headroom' in e.get('text', '') for e in state['events']))

    def test_reread_clears_the_repair_style(self):
        for person in (None, 'L2'):
            with self.subTest(person=person):
                reader = Reader(person=person)
                house, state = self.run_build(reader)
                self.check_flights(house, (17, 17) if person else (7, 7), 'L1' if person else 'L2')
                level = 'L1' if person else 'L2'
                reader.detail[level] = [('landing', 17 if person else 7, .9)]
                step = next(s for s in state['steps'] if s['kind'] == 'stair_detail' and s['level'] == level)
                state = twin_build.reread(state['id'], step['id'], reader=reader, inline=True)
                self.assertEqual(state['state'], 'done', state['events'][-6:])
                house = twin_store.current()['buildings'][0]
                self.check_flights(house, (17, 17) if person else (7, 7))
                upper = next(s for s in house['stairs'] if s['level'] == 'L2')
                self.assertEqual(upper.get('style'), 'closed' if person else None)

    def test_crossing_flights_when_no_detail_step_can_be_scheduled(self):
        with patch.object(twin_build, '_sync_detail_steps'):
            house, state = self.run_build(Reader())
        self.assertFalse(any(s['kind'] == 'stair_detail' for s in state['steps']))
        self.check_flights(house, (7, 7), 'L2')

    def test_arrow_alone_can_support_a_reversal(self):
        reader = Reader(detail={'L1': [('arrow', 17, .6)], 'L2': [('landing', 17, .6)]})
        house, _ = self.run_build(reader)
        self.check_flights(house, (17, 17), 'L1')

    def test_same_way_and_side_by_side(self):
        for reader, tops in ((Reader(same_way=True), (7, 7)), (Reader(offset=4), (7, 17)),
                             (Reader(offset=2.1), (7, 17))):
            with self.subTest(same_way=reader.same_way, offset=reader.offset):
                house, _ = self.run_build(reader)
                self.check_flights(house, tops)

    def test_persons_upper_flight_is_left_as_read(self):
        house, _ = self.run_build(Reader(person='L2'))
        self.check_flights(house, (17, 17), 'L1')
        self.assertTrue(next(s for s in house['stairs'] if s['level'] == 'L2')['src']['person'])

    def test_insufficient_rise_gives_one_review_note(self):
        for rise, upper_top, turned in ((6, 17, None), (7, 7, 'L2')):
            with self.subTest(rise=rise):
                house, state = self.run_build(Reader(rise=rise))
                self.check_flights(house, (7, upper_top), turned)
                self.assertEqual(sum('6 ft 8 in' in event.get('text', '') for event in state['events']), 1)

    def test_turned_path_is_left_alone(self):
        house, _ = self.run_build(Reader(turn=True))
        self.check_flights(house, (7, 17))
        self.assertEqual(next(s for s in house['stairs'] if s['level'] == 'L2')['path'],
                         [[7, 14], [17, 14], [17, 20]])


class PorchRoofTests(unittest.TestCase):
    def test_porch_plate_does_not_set_the_wall_block_plate(self):
        house = {'levels': [{'id': 'L1', 'elevation': 0, 'outline': rectangle(0, 0, 20, 12)}],
                 'walls': [], 'openings': [], 'porches': [{'polygon': rectangle(4, 12, 12, 18)}],
                 'roof': {'sections': [
                     {'id': 'porch', 'rect': [4, 12, 12, 18], 'plate': 9.4},
                     {'id': 'main', 'rect': [0, 0, 20, 12], 'block': [0, 0, 20, 12], 'plate': 9},
                 ]}}
        twin_joints.snap(house)
        self.assertEqual([s['plate'] for s in house['roof']['sections']], [9.4, 9])

    def test_porch_roof_settles_without_changing_block_roofs(self):
        across = [10, 12, 22, 19.03]
        unsupported = [34, 31, 41, 37]

        class RoofReader(InventedReader):
            def __init__(self, porch):
                super().__init__()
                self.porch = porch

            def __call__(self, kind, images, context, *, run, step):
                reply = super().__call__(kind, images, context, run=run, step=step)
                if kind == 'draft':
                    house = reply['building']
                    outline = [[0, 0], [24, 0], [24, 24], [23, 24], [23, 12],
                               [10, 12], [10, 17], [9, 17], [9, 21], [0, 21]]
                    house['levels'] = [{**house['levels'][0], 'outline': outline}]
                    house['walls'] = [{'id': f'wall-{i}', 'level': 'L1', 'from': a, 'to': b,
                                       'height': 9, 'exterior': True, 'thickness': .5}
                                      for i, (a, b) in enumerate(zip(outline, outline[1:] + outline[:1]))]
                    house['stairs'] = []
                    reply['pages'] = reply['pages'][:1]
                    house['roof'] = {'sections': [
                        {'id': 'main', 'kind': 'gable', 'ridge': 'x', 'pitch': 6, 'plate': 9,
                         'overhang': .5, 'rect': [0, 0, 24, 12]},
                        {'id': 'unsupported', 'kind': 'gable', 'ridge': 'x', 'pitch': 4, 'plate': 9,
                         'overhang': .5, 'rect': unsupported}]}
                    if self.porch:
                        house['porches'] = [{'polygon': rectangle(*across), 'floor': 0,
                                             'screened': True, 'columns': []}]
                        house['roof']['sections'].append({'id': 'screened', 'kind': 'gable', 'ridge': 'y',
                                                          'plate': 9, 'pitch': 3, 'overhang': .5, 'rect': across})
                return reply

        built = []
        with patch.object(twin_build, '_drawn_walls', return_value=[]):
            for porch in (False, True):
                plan, state = build(RoofReader(porch), floors=('Main',))
                self.assertEqual(state['state'], 'done', state['events'][-6:])
                built.append(plan['buildings'][0])
        baseline, house = built
        roofs = house['roof']['sections']
        screened, = [s for s in roofs if s.get('drawn_gable') == 'screened']
        self.assertTrue(twin_joints.section_outside_outline(house, screened), screened)
        self.assertTrue(twin_joints.porch_supports_section(house, screened), screened)
        self.assertEqual(screened.get('state'), 'settled', screened)
        self.assertNotIn('why', screened)
        ghost, = [s for s in roofs if s.get('drawn_gable') == 'unsupported']
        self.assertEqual(ghost.get('state'), 'ghost', ghost)
        self.assertEqual(ghost.get('why'), 'This porch roof has no porch or columns beneath it.')

        def blocks(building):
            geometry = ('rect', 'block', 'state', 'why', 'kind', 'ridge', 'ends', 'pitch', 'pitches',
                        'plate', 'overhang', 'level', 'drawn_gable', 'low_side', 'read_geometry')
            return [{k: roof.get(k) for k in geometry}
                    for roof in building['roof']['sections'] if roof.get('block')]
        self.assertTrue(blocks(baseline))
        self.assertEqual(blocks(house), blocks(baseline))


if __name__ == '__main__':
    unittest.main()
