"""Photo pixel measurements through the draft and roof build, with invented data."""
import base64
from copy import deepcopy
from io import BytesIO
import json
import math
import random
from struct import pack
import unittest
from unittest.mock import patch
from zlib import crc32

from PIL import Image

from test_twin_build import draft_answer
from test_twin_build_draft import DraftReader, _drawn_house, _house, spike, tb, ts
from services import twin_reads


def reading(index, lower=99, upper=90):
    return dict(photo=index, reference=dict(kind='garage_7', bottom=300, top=230), levels={
        'L1': dict(floor=300, plate=300 - lower),
        'L2': dict(floor=189, plate=189 - upper),
    })


def opening_photo(index=0, *, inches=84, width=48, opening='entry', kind='entry',
                  ceiling=10, angle=0, square_on=True, seed=None):
    pixels = 3
    span = inches * pixels
    wide = width * pixels * math.cos(math.radians(angle))
    corners = [[100, 400 - span], [100 + wide, 400 - span], [100 + wide, 400], [100, 400]]
    if seed is not None:
        rng = random.Random(seed)
        corners = [[x + rng.randint(-2, 2), y + rng.randint(-2, 2)] for x, y in corners]
    return dict(photo=index, reference=dict(kind=kind, top=400 - span, bottom=400,
                                           opening=opening, corners=corners, square_on=square_on),
                levels={'L1': dict(floor=400, plate=400 - ceiling * 12 * pixels)})


def height_draft_answer():
    return draft_answer([[.2, .2], [.45, .2], [.45, .5], [.2, .5]])


class HeightsTests(unittest.TestCase):
    @staticmethod
    def entry_draft():
        return {'building': dict(
            levels=[dict(id='L2', elevation=11, ceiling=9), dict(id='L1', elevation=0, ceiling=9)],
            walls=[dict(id='lower', level='L1', exterior=True, height=9),
                   dict(id='upper', level='L2', exterior=True, height=9),
                   dict(id='inside', level='L1', exterior=False, height=9)])}

    def scale_draft(self, ceiling=9):
        draft = self.entry_draft()
        draft['building']['levels'][1]['ceiling'] = ceiling
        draft['building']['walls'][0].update({'from': [0, 0], 'to': [24, 0], 'height': ceiling})
        draft['building']['walls'][1].update({'from': [0, 0], 'to': [24, 0]})
        draft['building']['openings'] = [
            dict(id='entry', kind='door', wall='lower', at=4, width=4, sill=0,
                 head={8: 6 + 8/12, 9: 7, 10: 8}[ceiling]),
            dict(id='garage', kind='garage', wall='lower', at=16, width=8, sill=0, head=7),
        ]
        return draft

    def test_same_photo_corrects_three_different_guesses(self):
        for ceiling in (8, 9, 10):
            with self.subTest(guess=ceiling):
                draft = self.scale_draft(ceiling)
                photo = opening_photo(ceiling=9)
                tb._apply_photo_heights(draft, {'photos': [photo]})
                self.assertEqual(draft['building']['levels'][1]['ceiling'], 9)
                self.assertEqual(draft['building']['levels'][0]['ceiling'], 9)
                row = draft['checks']['heights'][0]['measurements'][0]
                self.assertEqual((row['reference_inches'], row['reference_source']), (84, 'measured'))

    def test_standard_sizes_with_two_pixel_noise(self):
        for inches in (80, 84, 96):
            for seed in range(48):
                with self.subTest(size=inches, seed=seed):
                    draft = self.scale_draft()
                    tb._apply_photo_heights(draft, {'photos': [opening_photo(inches=inches, seed=seed)]})
                    row = draft['checks']['heights'][0]['measurements'][0]
                    self.assertEqual((row['reference_inches'], row['reference_source']), (inches, 'measured'))

    def test_slant_partial_opening_and_mismatched_rows(self):
        for angle, when_mislabeled in ((10, 84), (20, None), (30, 96)):
            for square_on in (False, True):
                with self.subTest(angle=angle, square_on=square_on):
                    draft = self.scale_draft()
                    photo = opening_photo(angle=angle, square_on=square_on)
                    tb._apply_photo_heights(draft, {'photos': [photo]})
                    row = draft['checks']['heights'][0]['measurements'][0]
                    actual = row['reference_inches'] if row['reference_source'] == 'measured' else None
                    self.assertEqual(actual, when_mislabeled if square_on else None)
        partial = opening_photo(width=36)  # Only the leaf of a 48-inch opening.
        mismatched = opening_photo()
        mismatched['reference']['top'] += 18
        skewed = opening_photo()
        skewed['reference']['corners'][0][1] += 20
        tapered = opening_photo()
        tapered['reference']['corners'][1][0] -= 10
        for photo in (partial, mismatched, skewed, tapered):
            draft = self.scale_draft()
            tb._apply_photo_heights(draft, {'photos': [photo]})
            row = draft['checks']['heights'][0]['measurements'][0]
            self.assertEqual(row['reference_source'], 'assumed')

    def test_ranks_measurements_by_level_and_prefers_lowest_size_per_opening(self):
        draft = self.scale_draft()
        photos = [
            opening_photo(0, inches=96, ceiling=10),
            opening_photo(1, inches=84, ceiling=10),
            opening_photo(2, inches=96, width=96, opening='garage', kind='garage_7', ceiling=10),
            reading(3, lower=80),
            reading(4, lower=120),
        ]
        photos[4]['reference']['kind'] = 'entry'
        tb._apply_photo_heights(draft, {'photos': photos})
        lower, upper = draft['checks']['heights']
        self.assertEqual([(r['reference_inches'], r['used']) for r in lower['measurements']],
                         [(84, True), (84, True), (96, True), (84, False), (84, False)])
        self.assertAlmostEqual(lower['raw'], 10)
        self.assertEqual([(r['photo'], r['used']) for r in upper['measurements']], [(3, True), (4, False)])
        for garage_size in (84, 96):
            draft = self.scale_draft()
            photo = opening_photo(inches=garage_size, width=96, opening='garage', kind='garage_8')
            tb._apply_photo_heights(draft, {'photos': [photo]})
            row = draft['checks']['heights'][0]['measurements'][0]
            self.assertEqual((row['reference_inches'], row['reference_source']), (garage_size, 'measured'))

    def test_printed_reference_rank_and_sheet_height(self):
        photos = [opening_photo(0, ceiling=10), opening_photo(1, width=96, opening='garage', kind='garage_7')]
        printed = reading(2, lower=90)
        printed['reference'].update(kind='printed', inches=84)
        for field in ('ceiling', 'plate'):
            draft = self.scale_draft()
            draft['building']['openings'][0]['size_source'] = 'tag'
            draft['checks'] = {'heights': [dict(level='L1', field=field, source='section', value=8)]}
            tb._apply_photo_heights(draft, {'photos': [*photos, printed]})
            row = draft['checks']['heights'][1]
            self.assertEqual(row['raw'], 9.5)
            self.assertEqual(row['value'], 8)
            self.assertEqual([(m['reference_source'], m['used']) for m in row['measurements']],
                             [('drawn', False), ('measured', False), ('read', False)])

    def test_only_printed_entry_height_outranks_measured_corners(self):
        cases = (
            ({'size_source': 'callout'}, None),
            ({'size_source': 'callout', 'head': 7}, None),
            ({'size_source': 'tag', 'head': 7}, None),
            ({'size_tag': '4070', 'head': 7}, 'tag'),
            ({'size_source': 'callout', 'height': 7}, 'callout'),
        )
        for fields, source in cases:
            with self.subTest(fields=fields):
                answer = self.scale_draft()
                for level in answer['building']['levels']:
                    level.update(name=level['id'], outline=[[0, 0], [24, 0], [24, 16], [0, 16]])
                entry = answer['building']['openings'][0]
                del entry['head']
                entry.update(fields)
                draft, problems = twin_reads.parse('draft', answer)
                draft['building']['walls'] = answer['building']['walls']
                entry = draft['building']['openings'][0]
                self.assertFalse([p for p in problems if 'openings' in p], problems)
                tb._apply_photo_heights(draft, {'photos': [opening_photo(inches=96)]})
                row = draft['checks']['heights'][0]
                expected = (7 / 8 * 10, 'drawn', 1) if source else (10, 'measured', 2)
                self.assertEqual((row['raw'], row['measurements'][0]['reference_source'],
                                  row['measurements'][0]['rank']), expected)
                self.assertEqual(row['value'], 9 if source else 10)
                self.assertEqual(entry.get('size_source'), source)
        draft = self.scale_draft()
        draft['building']['openings'][0].update(size_source='callout', head_defaulted=True)
        tb._apply_photo_heights(draft, {'photos': [opening_photo(inches=96)]})
        self.assertEqual(draft['building']['levels'][1]['ceiling'], 10)

    def test_tagged_and_untagged_windows_follow_the_new_default_head(self):
        draft = self.scale_draft()
        building = draft['building']
        tagged = dict(id='tagged', kind='window', wall='lower', at=9, width=3, sill=2, head=7,
                      size_source='tag')
        bare = dict(tagged, id='bare', at=13)
        bare.pop('size_source')
        entry = building['openings'][0]
        entry.update(size_source='callout')
        building['openings'] += [tagged, bare]
        tb._apply_photo_heights(draft, {'photos': [reading(0, lower=100)]})
        self.assertEqual([(o['sill'], o['head']) for o in (tagged, bare, entry)],
                         [(3, 8), (2, 8), (0, 7)])

    def test_named_garage_head_uses_measurement_or_agreed_label(self):
        for drawn, kinds, inches, extra, head, unnamed in (
            (7, ['garage_7'], None, {}, 7, 8),
            (7, ['garage_8'], None, {}, 8, 8),
            (8, ['garage_7'], None, {}, 7, 8),
            (7, ['garage_7', 'garage_8'], None, {}, 7, 8),
            (7, ['garage_8'], 84, {}, 7, 8),
            (7, ['garage_7'], 96, {}, 8, 8),
            (7, ['garage_7', 'garage_8'], 96, {}, 8, 8),
            (7, ['garage_8'], 96, {'size_source': 'tag'}, 7, 8),
            (7, ['garage_8'], 96, {'src': {'person': True}}, 7, 8),
        ):
            with self.subTest(drawn=drawn, kinds=kinds, inches=inches, extra=extra):
                draft = self.scale_draft(10 if drawn == 8 else 9)
                building = draft['building']
                garage = building['openings'][1]
                garage.update(head=drawn, **extra)
                other = dict(garage, id='unnamed', at=27)
                for key in extra:
                    other.pop(key)
                building['openings'].append(other)
                photos = []
                for i, kind in enumerate(kinds):
                    label = twin_reads.HEIGHT_REFERENCE_INCHES[kind]
                    photo = opening_photo(i, inches=inches if i == 0 and inches else label,
                                          width=96, opening='garage', kind=kind)
                    if not (i == 0 and inches):
                        photo['reference'].pop('corners')
                    photos.append(photo)
                tb._apply_photo_heights(draft, {'photos': photos})
                self.assertEqual((garage['head'], other['head']), (head, unnamed))

    def test_measured_head_changes_even_when_the_ceiling_does_not(self):
        draft = self.scale_draft(10)
        reply = {'photos': [opening_photo(inches=84)]}
        garage_before = deepcopy(draft['building']['openings'][1])
        tb._apply_photo_heights(draft, reply)
        self.assertEqual(draft['building']['levels'][1]['ceiling'], 10)
        self.assertEqual(draft['building']['openings'][0]['head'], 7)
        self.assertEqual(draft['building']['openings'][1], garage_before)
        once = deepcopy(draft)
        tb._apply_photo_heights(draft, reply)
        self.assertEqual(draft, once)

    def test_only_printed_window_spans_follow_a_ceiling_class_change_once(self):
        draft = self.scale_draft(10)
        building = draft['building']
        opening = dict(wall='lower', at=8, width=3, head=8, sill=4, kind='window')
        building['openings'] += [
            dict(opening, id='window'), dict(opening, id='person', src={'person': True}),
            dict(opening, id='printed', size_source='callout'), dict(opening, id='other', head=7.5),
            dict(opening, id='upper', wall='upper'), dict(opening, id='gable', wall=None, gable='front'),
            dict(opening, id='inside', wall='inside', kind='door', sill=0),
            dict(opening, id='tagged_size', size_source='tag', head_defaulted=True),
        ]
        assumed = reading(1)
        assumed['reference']['kind'] = 'entry'
        reply = {'photos': [opening_photo(inches=80, ceiling=9), assumed]}
        before = deepcopy(building['openings'])
        tb._apply_photo_heights(draft, reply)
        openings = building['openings']
        self.assertAlmostEqual(openings[0]['head'], 80 / 12)
        self.assertEqual((openings[2]['head'], openings[2]['sill']), (7, 4))
        self.assertEqual(openings[3], before[3])
        self.assertEqual((openings[4]['head'], openings[4]['sill']), (7, 3))
        self.assertEqual(openings[5:8], before[5:8])
        self.assertEqual((openings[8]['head'], openings[8]['sill']), (7, 0))
        self.assertEqual((openings[9]['head'], openings[9]['sill']), (7, 3))
        once = deepcopy(draft)
        tb._apply_photo_heights(draft, reply)
        self.assertEqual(draft, once)

    def test_entry_uses_tallest_assumed_exterior_swing_door_on_lowest_level(self):
        draft = self.entry_draft()
        draft['building']['openings'] = [
            dict(kind='door', wall='lower', head=7, sill=0),
            dict(kind='door', wall='lower', head=8.25, sill=.25),
            dict(kind='door', wall='upper', head=9, sill=0),
            dict(kind='door', wall='inside', head=9, sill=0),
            dict(kind='slider', wall='lower', head=9, sill=0),
            dict(kind='garage', wall='lower', head=9, sill=0),
        ]
        photo = reading(0, 87)
        photo['reference']['kind'] = 'entry'
        tb._apply_photo_heights(draft, {'photos': [photo]})
        evidence = draft['checks']['heights'][0]
        self.assertEqual(draft['building']['levels'][1]['ceiling'], 10)
        row = evidence['measurements'][0]
        self.assertEqual((row['reference_inches'], row['reference_source']), (96, 'assumed'))
        self.assertIn('assumed from an entry door and should be checked', evidence['note'])
        self.assertAlmostEqual(row['ceiling'], 8 * 87 / 70)

    def test_entry_defaults_without_a_usable_drawn_door(self):
        for door in (None, dict(kind='garage', head=8), dict(kind='door', head=6),
                     dict(kind='door', head=10)):
            with self.subTest(door=door):
                draft = self.entry_draft()
                draft['building']['openings'] = [dict(door, wall='lower', sill=0)] if door else []
                photo = reading(0, 87)
                photo['reference']['kind'] = 'entry'
                tb._apply_photo_heights(draft, {'photos': [photo]})
                self.assertEqual(draft['building']['levels'][1]['ceiling'], 8)
                row = draft['checks']['heights'][0]['measurements'][0]
                self.assertEqual((row['reference_inches'], row['reference_source']), (80, 'assumed'))

    def test_parser_default_door_head_does_not_set_the_entry_scale(self):
        answer = spike()
        building = answer['building']
        lowest = min(building['levels'], key=lambda level: level['elevation'])
        lowest['ceiling'] = 10
        wall = next(w for w in building['walls'] if w['exterior'] and w['level'] == lowest['id'])
        building['openings'] = [dict(kind='door', wall=wall['id'], at=2, width=3, sill=0)]
        parsed, problems = twin_reads.parse('draft', answer)
        self.assertEqual(problems, [])
        self.assertEqual(parsed['building']['openings'][0]['head'], 8)
        self.assertIsNone(tb._drawn_entry_inches(parsed['building']))
        _drawn_house()
        bid = tb.start({'part': 'house'}, reader=DraftReader(answer=answer), inline=True)
        state = tb.status(bid)
        self.assertEqual(state['state'], 'done', state)
        openings = _house(ts.current())['openings']
        self.assertTrue(any(o['kind'] == 'door' and o['head'] == 8 for o in openings))
        for opening in openings:
            self.assertNotIn('head_defaulted', opening)

    def test_drawn_entry_range_includes_both_endpoints(self):
        for inches in (80, 108):
            with self.subTest(inches=inches):
                draft = self.entry_draft()
                draft['building']['openings'] = [dict(kind='door', wall='lower', head=inches / 12, sill=0)]
                self.assertEqual(tb._drawn_entry_inches(draft['building']), inches)

    def test_non_entry_reference_keeps_its_scale(self):
        for kind, source in (('garage_8', 'default'), ('printed', 'read'), ('siding', 'read')):
            with self.subTest(kind=kind):
                photo = reading(0, 87)
                photo['reference'].update(kind=kind, inches=84)
                measured, rejected = tb._measure_photo_heights([photo], entry_inches=108)
                self.assertEqual(rejected, {})
                row = measured['L1'][0]
                self.assertEqual((row['reference_inches'], row['reference_source']),
                                 (96 if kind == 'garage_8' else 84, source))

    def test_parse_pixels_keeps_other_photos_and_drops_unknown_levels(self):
        good, backwards, crossed = reading(0), reading(1), reading(2)
        good['levels']['unknown'] = {'floor': 900, 'plate': 1}
        backwards['reference']['top'] = 310
        crossed['levels']['L2']['floor'] = 208
        parsed, problems = twin_reads.parse('heights', {'photos': [good, backwards, crossed]},
                                           {'photo_count': 3, 'levels': [{'id': 'L1'}, {'id': 'L2'}]})
        ground = reading(2)
        ground['levels'].pop('L2')
        self.assertEqual(parsed['photos'], [reading(0), ground])
        self.assertEqual(len(problems), 3, problems)

    def test_feet_median_and_snap(self):
        measured, rejected = tb._measure_photo_heights([reading(0, 108), reading(1, 93), reading(2, 99)])
        self.assertEqual(rejected, {})
        self.assertEqual([row['ceiling'] for row in measured['L1']], [10.8, 9.3, 9.9])
        self.assertEqual([row['floor'] for row in measured['L2']], [11.1] * 3)
        self.assertEqual([tb._snap_photo_ceiling(n) for n in (9.9, 10.5, 9.3, 11, 10.84)],
                         [10, 10, 9, 11, 10.75])
        draft = {'building': {'levels': [dict(id='L1', elevation=0, ceiling=9),
                                         dict(id='L2', elevation=10.08, ceiling=8)]}}
        tb._apply_photo_heights(draft, {'photos': [reading(0, 108), reading(1, 93), reading(2, 99)]})
        self.assertEqual([(l['elevation'], l['ceiling']) for l in draft['building']['levels']],
                         [(0, 10), (11.08, 9)])
        evidence = draft['checks']['heights'][0]
        self.assertEqual((evidence['raw'], evidence['value']), (9.9, 10))
        self.assertEqual([row['photo'] for row in evidence['measurements']], [0, 1, 2])

    def test_drawn_height_and_framing_win(self):
        draft = {'building': {'levels': [dict(id='L1', elevation=0, ceiling=9),
                                         dict(id='L2', elevation=10.25, ceiling=8)]},
                 'checks': {'heights': [dict(level='L1', field='ceiling', source='section', value=9),
                                        dict(level='L2', field='framing', source='section', value=1.25)]}}
        tb._apply_photo_heights(draft, {'photos': [reading(0)]})
        self.assertEqual([(l['elevation'], l['ceiling']) for l in draft['building']['levels']],
                         [(0, 9), (10.25, 9)])
        self.assertEqual(draft['checks']['heights'][0]['source'], 'section')

    def test_photo_ceiling_bounds_are_inclusive(self):
        measured, rejected = tb._measure_photo_heights([reading(0, 60, 140)])
        self.assertEqual([measured[lid][0]['ceiling'] for lid in ('L1', 'L2')], [6, 14])
        self.assertEqual(rejected, {})

    def test_height_read_precedes_roof_blocks_and_logs_rejected_measurements(self):
        class Reader(DraftReader):
            def __call__(self, kind, images, context, *, run, step):
                if kind == 'heights':
                    self.height_context = deepcopy(context)
                    self.attached = len(images)
                    outlier = reading(1, 145)
                    outlier['levels']['L2'] = dict(floor=150, plate=0)
                    return {'photos': [reading(0, 99, 50), outlier]}
                if kind == 'photo_map':
                    self.plates = {b['level']: b['plate'] for b in context['blocks']}
                    return {'from_side': 'none', 'blocks': []}
                return super().__call__(kind, images, context, run=run, step=step)

        _drawn_house(photos=2)
        answer = spike()
        answer['building']['levels'][0].update(ceiling=9)
        answer['building']['levels'][1].update(elevation=10.08, ceiling=8)
        reader = Reader(answer=answer)
        bid = tb.start({'part': 'house'}, reader=reader, inline=True)
        state = tb.status(bid)
        self.assertEqual(state['state'], 'done', state)
        self.assertEqual(reader.attached, 2)
        self.assertEqual([l['id'] for l in reader.height_context['levels']], ['L1', 'L2'])
        levels = _house(ts.current())['levels']
        self.assertEqual([(l['elevation'], l['ceiling']) for l in levels], [(0, 10), (11.08, 8)])
        self.assertEqual(reader.plates['L2'], 19.08)
        prefix = 'Height evidence: '
        evidence = [json.loads(e['text'][len(prefix):]) for e in state['events']
                    if e.get('text', '').startswith(prefix)]
        lower, upper = [e for e in evidence if e['source'] == 'photo']
        self.assertEqual((lower['raw'], lower['value']), (9.9, 10))
        self.assertEqual([(m['read'], m['photo']) for m in lower['measurements']], [(0, 0), (1, 0)])
        self.assertEqual([(m['read'], m['photo']) for m in lower['rejected']], [(0, 1), (1, 1)])
        self.assertEqual(upper['measurements'], [])
        self.assertEqual(upper['value'], 8)
        self.assertEqual([m['ceiling'] for m in upper['rejected']], [5, 15, 5, 15])
        self.assertTrue(all('6 to 14 ft' in m['reason'] for m in upper['rejected']), upper)

    def test_drawn_roof_plate_applies_without_photo_measurements(self):
        class Reader(DraftReader):
            def __call__(self, kind, images, context, *, run, step):
                if kind == 'heights':
                    return {'photos': []}
                if kind == 'photo_map':
                    self.plates = {b['level']: b['plate'] for b in context['blocks']}
                    return {'from_side': 'none', 'blocks': []}
                return super().__call__(kind, images, context, run=run, step=step)

        for photos in (0, 1):
            with self.subTest(photos=photos):
                _drawn_house(photos=photos)
                answer = spike()
                # Use a drawn plate beyond the wall-top snap tolerance.
                answer['checks'] = {'heights': [dict(level='L2', field='plate', value=21.65,
                                                     source='section', scale_ref='section A')]}
                reader = Reader(answer)
                bid = tb.start({'part': 'house'}, reader=reader, inline=True)
                state = tb.status(bid)
                self.assertEqual(state['state'], 'done', state)
                if photos:
                    self.assertEqual(reader.plates['L2'], 21.65)
                sections = _house(ts.current())['roof']['sections']
                self.assertTrue(any(s.get('level') == 'L2' and s['plate'] == 21.65 for s in sections),
                                [(s.get('level'), s['plate']) for s in sections])

    def test_measured_opening_reaches_the_build_and_roof_retry_cache(self):
        class Reader(DraftReader):
            def __call__(self, kind, images, context, *, run, step):
                if kind == 'heights':
                    self.height_context = context
                    return {'photos': [dict(photo=0, reference=dict(
                        kind='entry', opening='entry', top=12, bottom=36, square_on=True,
                        corners=[[20, 12], [32, 12], [32, 36], [20, 36]]),
                        levels={'L1': {'floor': 36, 'plate': 6}})]}
                if kind == 'photo_map':
                    return {'from_side': 'none', 'blocks': []}
                return super().__call__(kind, images, context, run=run, step=step)

        _drawn_house()
        answer = spike()
        building = answer['building']
        ground = min(building['levels'], key=lambda level: level['elevation'])
        ground['ceiling'] = 9
        wall = next(w for w in building['walls'] if w['exterior'] and w['level'] == ground['id'])
        building['openings'] = [dict(id='entry', kind='door', wall=wall['id'], at=4, width=4, sill=0, head=7)]
        reader = Reader(answer=answer)
        bid = tb.start({'part': 'house'}, reader=reader, inline=True)
        state = tb.status(bid)
        self.assertEqual(state['state'], 'done', state)
        self.assertEqual(reader.height_context['photo_sizes'], [[64, 48]])
        opening, = reader.height_context['openings']
        self.assertEqual(set(opening), {'id', 'side', 'kind', 'width_in'})
        self.assertEqual((opening['id'], opening['width_in']), ('entry', 48))
        house = _house(ts.current())
        self.assertEqual(house['levels'][0]['ceiling'], 10)
        door, = [o for o in house['openings'] if o['kind'] == 'door']
        self.assertEqual(door['head'], 8)
        self.assertNotIn('height_read_original_inches', door)
        build = tb._BUILDS[bid]
        step = next(s for s in build['steps'] if s['id'] == 'draft')
        cached = json.loads(tb._cache_path(build, step).read_text(encoding='utf-8'))
        self.assertEqual(cached['roof_blocks']['source_geometry']['openings'][0]['head'], 8)

    def test_all_height_reads_fail_and_keep_draft(self):
        calls = []

        class Reader(DraftReader):
            def __call__(self, kind, images, context, *, run, step):
                if kind == 'heights':
                    calls.append(kind)
                    raise OSError('height fixture timed out: sk-test1234567890abc '
                                  'https://example.invalid/?key=fixture-key&token=fixture-token')
                if kind == 'photo_map':
                    return {'from_side': 'none', 'blocks': []}
                return super().__call__(kind, images, context, run=run, step=step)

        _drawn_house(photos=1)
        bid = tb.start({'part': 'house'}, reader=Reader(answer=height_draft_answer()), inline=True)
        state = tb.status(bid)
        self.assertEqual(state['state'], 'done', state)
        self.assertEqual(len(calls), 3)
        self.assertEqual(_house(ts.current())['levels'][0]['ceiling'], 9)
        log = '\n'.join(e.get('text', '') for e in state['events'])
        self.assertIn('height fixture timed out', log)
        self.assertEqual(log.count('Photo heights could not be measured; kept draft heights.'), 1)
        for secret in ('sk-test1234567890abc', 'fixture-key', 'fixture-token'):
            self.assertNotIn(secret, log)
        build = tb._BUILDS[bid]
        step = next(s for s in build['steps'] if s['id'] == 'draft')
        cache = json.loads(tb._cache_path(build, step).read_text(encoding='utf-8'))
        self.assertNotIn('height_reads', cache['roof_blocks'])
        self.assertNotIn('heights', cache['roof_blocks'])

    def test_checkpoint_after_height_reads_retries_only_if_all_failed(self):
        for one_usable in (False, True):
            with self.subTest(one_usable=one_usable):
                calls = []
                resumed = False

                class Reader(DraftReader):
                    def __call__(self, kind, images, context, *, run, step):
                        if kind == 'heights':
                            calls.append(resumed)
                            if resumed or (one_usable and len(calls) == 1):
                                return {'photos': [reading(0)]}
                            raise OSError('height fixture timed out')
                        if kind == 'photo_map':
                            if not resumed:
                                raise tb.twin_cost.CheckpointReached(10, 10)
                            return {'from_side': 'none', 'blocks': []}
                        return super().__call__(kind, images, context, run=run, step=step)

                _drawn_house()
                reader = Reader(answer=height_draft_answer())
                bid = tb.start({'part': 'house'}, reader=reader, inline=True)
                self.assertEqual(tb.status(bid)['state'], 'checkpoint')
                self.assertEqual(calls, [False] * 3)

                resumed = True
                tb.resume(bid, reader=reader, inline=True)
                self.assertEqual(tb.status(bid)['state'], 'done')
                self.assertEqual(calls, [False] * 3 + [True] * (0 if one_usable else 2))
                self.assertEqual(_house(ts.current())['levels'][0]['ceiling'], 10)

    def test_resume_after_stop_with_three_saved_height_failures(self):
        calls = []
        resumed = False

        class Reader(DraftReader):
            def __call__(self, kind, images, context, *, run, step):
                if kind == 'heights':
                    calls.append(resumed)
                    if resumed:
                        return {'photos': [reading(0)]}
                    if len(calls) == 3:
                        tb.stop(run)
                    raise OSError('height fixture timed out')
                if kind == 'photo_map':
                    return {'from_side': 'none', 'blocks': []}
                return super().__call__(kind, images, context, run=run, step=step)

        _drawn_house()
        reader = Reader(answer=height_draft_answer())
        bid = tb.start({'part': 'house'}, reader=reader, inline=True)
        self.assertEqual(tb.status(bid)['state'], 'stopped')
        self.assertEqual(calls, [False] * 3)

        resumed = True
        tb.resume(bid, reader=reader, inline=True)
        self.assertEqual(tb.status(bid)['state'], 'done')
        self.assertEqual(calls, [False] * 3 + [True] * 2)
        self.assertEqual(_house(ts.current())['levels'][0]['ceiling'], 10)

    def test_height_read_counts_and_shared_inputs(self):
        for second, expected in ((reading(0, 105), 2), (reading(0, 106), 3),
                                 ({'photos': []}, 3), ({'error': 'fixture failure'}, 3),
                                 ({'photos': None}, 3)):
            with self.subTest(second=second):
                calls = []
                second = {'photos': [second]} if 'photo' in second else second
                answers = [{'photos': [reading(0)]}, second, {'photos': [reading(0, 102)]}]

                class Reader(DraftReader):
                    def __call__(self, kind, images, context, *, run, step):
                        if kind == 'heights':
                            calls.append((deepcopy(images), deepcopy(context)))
                            return answers[len(calls) - 1]
                        if kind == 'photo_map':
                            return {'from_side': 'none', 'blocks': []}
                        return super().__call__(kind, images, context, run=run, step=step)

                _drawn_house()
                bid = tb.start({'part': 'house'}, reader=Reader(answer=height_draft_answer()), inline=True)
                self.assertEqual(tb.status(bid)['state'], 'done')
                self.assertEqual(len(calls), expected)
                self.assertTrue(all(call == calls[0] for call in calls))
                self.assertEqual(_house(ts.current())['levels'][0]['ceiling'], 10)

    def test_checkpoint_resume_and_legacy_cached_reply(self):
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                calls = 0

                class Reader(DraftReader):
                    def __call__(self, kind, images, context, *, run, step):
                        nonlocal calls
                        if kind == 'heights':
                            calls += 1
                            if calls == 2:
                                raise tb.twin_cost.CheckpointReached(10, 10)
                            return {'photos': [reading(0)]}
                        if kind == 'photo_map':
                            return {'from_side': 'none', 'blocks': []}
                        return super().__call__(kind, images, context, run=run, step=step)

                _drawn_house()
                reader = Reader(answer=height_draft_answer())
                bid = tb.start({'part': 'house'}, reader=reader, inline=True)
                self.assertEqual(calls, 2)
                build = tb._BUILDS[bid]
                step = next(s for s in build['steps'] if s['id'] == 'draft')
                path = tb._cache_path(build, step)
                cached = json.loads(path.read_text(encoding='utf-8'))
                progress = cached['roof_blocks']
                self.assertEqual(len(progress['height_reads']), 1)
                if legacy:
                    progress['heights'], = progress.pop('height_reads')
                    tb._apply_photo_heights(cached['fragment'], progress['heights']['fragment'])
                    tb._atomic(path, cached)
                tb.resume(bid, reader=reader, inline=True)
                self.assertEqual(tb.status(bid)['state'], 'done')
                self.assertEqual(calls, 2 if legacy else 3)
                self.assertEqual(_house(ts.current())['levels'][0]['ceiling'], 10)

    def test_build_preserves_printed_openings_from_an_already_parsed_draft(self):
        class Reader(DraftReader):
            def __call__(self, kind, images, context, *, run, step):
                if kind == 'heights':
                    return {'photos': [dict(photo=0, reference=dict(kind='garage_7', top=13, bottom=41),
                                            levels={'L1': dict(floor=41, plate=1)})]}
                if kind == 'photo_map':
                    return {'from_side': 'none', 'blocks': []}
                return super().__call__(kind, images, context, run=run, step=step)

        _drawn_house()
        outline = [[0, 0], [28, 0], [28, 16], [0, 16]]
        answer = dict(building=dict(
            levels=[dict(id='L1', name='Main floor', elevation=0, ceiling=9, outline=outline)],
            walls=[dict(id=f'wall{i}', level='L1', exterior=True, height=9, thickness=.5,
                        **{'from': a, 'to': b})
                   for i, (a, b) in enumerate(zip(outline, outline[1:] + outline[:1]))],
            openings=[dict(id='entry', kind='door', wall='wall0', at=5, size_tag='3070'),
                      dict(id='window', kind='window', wall='wall0', at=13, size_tag='3050'),
                      dict(id='back', kind='door', wall='wall2', at=6, size_tag='3070'),
                      dict(id='rear-window', kind='window', wall='wall2', at=14, size_tag='3050')],
            rooms=[], stairs=[], roof={'sections': []}))
        parsed, problems = twin_reads.parse('draft', answer)
        self.assertEqual(problems, [])
        bid = tb.start({'part': 'house'}, reader=Reader(answer=parsed), inline=True)
        state = tb.status(bid)
        self.assertEqual(state['state'], 'done', state)
        ts._invalidate_reads()
        house = _house(ts.current())
        self.assertEqual(house['levels'][0]['ceiling'], 10)
        self.assertCountEqual([(o['kind'], o['sill'], o['head']) for o in house['openings']],
                              [('door', 0, 7)] * 2 + [('window', 3, 8)] * 2)
        for opening in house['openings']:
            self.assertFalse(opening.keys() & {'size_tag', 'height', 'size_source', 'head_defaulted',
                                              'height_read_original_inches'})
        notes = [e['text'] for e in state['events'] if e.get('text', '').startswith('Opening ')]
        self.assertEqual(len(notes), len(set(notes)))

    def _build_with_bad_first_photo(self, broken, *, limit=2, count=2):
        class Reader(DraftReader):
            def __call__(self, kind, images, context, *, run, step):
                if kind == 'heights':
                    self.heights = context
                    self.attached = deepcopy(images)
                    return {'photos': [dict(photo=0, reference=dict(kind='garage_7', top=13, bottom=41),
                                            levels={'L1': dict(floor=41, plate=1)})],
                            'unsupported': [dict(photo=0, level='L2', reason='Hidden by the roof.')]}
                if kind == 'photo_map':
                    self.mapped = True
                    return {'from_side': 'none', 'blocks': []}
                return super().__call__(kind, images, context, run=run, step=step)

        _, sources = _drawn_house(photos=count)
        bad, *readable = sources
        real_images = ts.source_images

        def images(source):
            if source == bad:
                return [broken]
            return real_images(source)

        answer = spike()
        answer['building']['levels'][0]['ceiling'] = 9
        reader = Reader(answer=answer)
        with (patch.object(ts, 'source_images', side_effect=images),
              patch.object(tb, 'PHOTO_BATCH_LIMIT', limit)):
            bid = tb.start({'part': 'house'}, reader=reader, inline=True)
        state = tb.status(bid)
        self.assertEqual(state['state'], 'done', state)
        self.assertTrue(hasattr(reader, 'heights'), [e['text'] for e in state['events'] if e['type'] == 'log'])
        self.assertTrue(reader.mapped)
        self.assertEqual(reader.attached, [im for src in readable[:limit] for im in real_images(src)])
        self.assertEqual(reader.heights['photo_count'], len(reader.attached))
        self.assertEqual(reader.heights['photo_sizes'], [[64, 48]] * len(reader.attached))
        self.assertEqual(_house(ts.current())['levels'][0]['ceiling'], 10)
        self.assertTrue(any('Skipped photo 1 for heights' in e.get('text', '') for e in state['events']))
        return bid, state

    def test_bad_photo_does_not_drop_the_heights_read(self):
        bid, state = self._build_with_bad_first_photo({'mime': 'image/jpeg', 'b64': 'aW52YWxpZA=='})
        build = tb._BUILDS[bid]
        step = next(s for s in build['steps'] if s['id'] == 'draft')
        cached = json.loads(tb._cache_path(build, step).read_text(encoding='utf-8'))
        evidence = cached['roof_blocks']['heights']['fragment']
        self.assertEqual([evidence[key][0]['photo'] for key in ('photos', 'unsupported')], [1, 1])
        prefix = 'Height evidence: '
        note, = [json.loads(e['text'][len(prefix):]) for e in state['events']
                 if e.get('text', '').startswith(prefix)]
        self.assertEqual(note['measurements'][0]['photo'], 1)

    def test_unreadable_photo_does_not_use_a_slot_in_the_height_batch(self):
        self._build_with_bad_first_photo({'mime': 'image/jpeg', 'b64': 'aW52YWxpZA=='}, limit=2, count=4)

    def test_png_with_damaged_chunk_does_not_stop_photo_step(self):
        buffer = BytesIO()
        Image.new('RGB', (64, 48)).save(buffer, 'PNG')
        # Copy the header, then follow an empty image-data chunk with an invalid chunk type.
        damaged = buffer.getvalue()[:33] + b''.join(
            pack('>I4sI', 0, tag, crc32(tag)) for tag in (b'IDAT', b'!DAT'))
        with Image.open(BytesIO(damaged)) as image, self.assertRaises(SyntaxError):
            image.load()
        self._build_with_bad_first_photo({'mime': 'image/png', 'b64': base64.b64encode(damaged).decode('ascii')})


if __name__ == '__main__':
    unittest.main()
