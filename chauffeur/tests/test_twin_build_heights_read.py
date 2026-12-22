"""Photo pixel measurements through the draft and roof build, with invented data."""
from copy import deepcopy
import json
import unittest

from test_twin_build_draft import DraftReader, _drawn_house, _house, spike, tb, ts
from services import twin_reads


def reading(index, lower=99, upper=90):
    return dict(photo=index, reference=dict(kind='garage_7', bottom=300, top=230), levels={
        'L1': dict(floor=300, plate=300 - lower),
        'L2': dict(floor=189, plate=189 - upper),
    })


class HeightsTests(unittest.TestCase):
    @staticmethod
    def entry_draft():
        return {'building': dict(
            levels=[dict(id='L2', elevation=11, ceiling=9), dict(id='L1', elevation=0, ceiling=9)],
            walls=[dict(id='lower', level='L1', exterior=True, height=9),
                   dict(id='upper', level='L2', exterior=True, height=9),
                   dict(id='inside', level='L1', exterior=False, height=9)])}

    def test_entry_uses_tallest_drawn_exterior_swing_door_on_lowest_level(self):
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
        self.assertEqual((row['reference_inches'], row['reference_source']), (96, 'drawn'))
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
                self.assertEqual((row['reference_inches'], row['reference_source']), (80, 'default'))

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
        self.assertEqual(parsed['photos'], [reading(0)])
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
        self.assertEqual([m['photo'] for m in lower['measurements']], [0])
        self.assertEqual([m['photo'] for m in lower['rejected']], [1])
        self.assertEqual(upper['measurements'], [])
        self.assertEqual(upper['value'], 8)
        self.assertEqual([m['ceiling'] for m in upper['rejected']], [5, 15])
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

    def test_failed_height_read_logs_exception_and_is_not_cached(self):
        class Reader(DraftReader):
            def __call__(self, kind, images, context, *, run, step):
                if kind == 'heights':
                    raise OSError('height fixture timed out: sk-test1234567890abc '
                                  'https://example.invalid/?key=fixture-key&token=fixture-token')
                if kind == 'photo_map':
                    return {'from_side': 'none', 'blocks': []}
                return super().__call__(kind, images, context, run=run, step=step)

        _drawn_house(photos=1)
        bid = tb.start({'part': 'house'}, reader=Reader(), inline=True)
        state = tb.status(bid)
        self.assertEqual(state['state'], 'done', state)
        log = '\n'.join(e.get('text', '') for e in state['events'])
        self.assertIn('height fixture timed out', log)
        for secret in ('sk-test1234567890abc', 'fixture-key', 'fixture-token'):
            self.assertNotIn(secret, log)
        build = tb._BUILDS[bid]
        step = next(s for s in build['steps'] if s['id'] == 'draft')
        cache = json.loads(tb._cache_path(build, step).read_text(encoding='utf-8'))
        self.assertNotIn('heights', cache['roof_blocks'])


if __name__ == '__main__':
    unittest.main()
