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
        measured = tb._measure_photo_heights([reading(0, 108), reading(1, 93), reading(2, 99)])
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

    def test_height_read_precedes_roof_blocks_and_persists_evidence(self):
        class Reader(DraftReader):
            def __call__(self, kind, images, context, *, run, step):
                if kind == 'heights':
                    self.height_context = deepcopy(context)
                    self.attached = len(images)
                    return {'photos': [reading(0)]}
                if kind == 'photo_map':
                    self.plates = {b['level']: b['plate'] for b in context['blocks']}
                    return {'from_side': 'none', 'blocks': []}
                return super().__call__(kind, images, context, run=run, step=step)

        _drawn_house(photos=1)
        answer = spike()
        answer['building']['levels'][0].update(ceiling=9)
        answer['building']['levels'][1].update(elevation=10.08, ceiling=8)
        reader = Reader(answer=answer)
        bid = tb.start({'part': 'house'}, reader=reader, inline=True)
        state = tb.status(bid)
        self.assertEqual(state['state'], 'done', state)
        self.assertEqual(reader.attached, 1)
        self.assertEqual([l['id'] for l in reader.height_context['levels']], ['L1', 'L2'])
        levels = _house(ts.current())['levels']
        self.assertEqual([(l['elevation'], l['ceiling']) for l in levels], [(0, 10), (11.08, 9)])
        self.assertEqual(reader.plates['L2'], 20.08)
        prefix = 'Height evidence: '
        evidence = [json.loads(e['text'][len(prefix):]) for e in state['events']
                    if e.get('text', '').startswith(prefix)]
        self.assertTrue(any(e.get('raw') == 9.9 and e['value'] == 10 for e in evidence), evidence)


if __name__ == '__main__':
    unittest.main()
