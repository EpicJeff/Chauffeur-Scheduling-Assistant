"""Per-level rooms reads, using only invented geometry and TEMP storage."""
import base64
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='twin_rooms_levels_')
os.environ.pop('HA_BASE_URL', None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from PIL import Image
from services import twin_build as tb, twin_reads as tr, twin_store as ts
import test_twin_build as engine
from tools import twin_live


class Reader(engine.Reader):
    def __init__(self):
        super().__init__()
        self.seen = []
        self.wall_x = 15

    def __call__(self, kind, images, context, *, run, step):
        if kind == 'outline':
            return {'error': 'Skip disposable first look'}
        self.seen.append((kind, deepcopy(context), deepcopy(images), step))
        if kind == 'draft':
            draft = engine.draft_answer([[.2, .1], [.7, .1], [.7, .5], [.2, .5]])
            b = draft['building']
            upper = dict(deepcopy(b['levels'][0]), id='L2', name='Upper', elevation=10)
            b['levels'].append(upper)
            b['walls'] += [dict(deepcopy(w), id='upper-'+w['id'], level='L2') for w in b['walls'][:]]
            for lid in ('L1', 'L2'):
                b['walls'].append(dict(id=lid+'-host', level=lid, exterior=False,
                    height=9, thickness=.5, **{'from': [10, 0], 'to': [10, 30]}))
                b['openings'].append(dict(id=lid+'-door', wall=lid+'-host', kind='door',
                    at=5, width=3, sill=0, head=7))
            b['stairs'] = [dict(id='stair', level='L1', to_level='L2',
                **{'from': [25, 2], 'to': [25, 14]}, width=3, risers=16, rise_to=10)]
            return draft
        if kind == 'draft_rooms':
            lid = context.get('level') or 'L1'
            return {'rooms': [dict(name=lid+' room', level=lid,
                polygon=[[0, 0], [10, 0], [10, 30], [0, 30]])],
                'walls': [dict(id='read', level=lid, exterior=False, height=9,
                    thickness=.5, **{'from': [self.wall_x, 0], 'to': [self.wall_x, 30]}),
                    dict(id='wrong', level='L2' if lid == 'L1' else 'L1', exterior=False,
                        height=9, thickness=.5, **{'from': [20, 0], 'to': [20, 30]})]}
        return super().__call__(kind, images, context, run=run, step=step)


def setup():
    engine._fresh()
    source = ts.save_source('drawing', 'invented.pdf', engine._pdf(3))
    ts.set_page_roles([dict(source=source, page=i, role='floor', level=name,
                           building='house', box=box)
        for i, name, box in ((1, 'Main', None), (2, 'Upper', [.1, .1, .9, .9]),
                             (3, 'Upper', [.2, .2, .8, .8]))])
    return source


class RoomsLevelsTests(unittest.TestCase):
    def test_unnamed_crops_on_one_page_stay_separate_and_dropped_levels_get_no_rooms_read(self):
        floors = [dict(source='invented', page=1, role='floor', level=None, box=box)
                  for box in ([0, 0, .5, 1], [.5, 0, 1, 1])]
        steps = tb.plan_steps(floors, [], [], part='house', compose=False)
        self.assertEqual([len(s['pages']) for s in steps if s['kind'] == 'draft_rooms'], [1, 1])
        fragment = dict(building=dict(levels=[dict(id='a', name='Floor 1', elevation=0),
                                              dict(id='b', name='Floor 2', elevation=10)]))
        sheets = [dict(row, image=i) for i, row in enumerate(floors)]
        build = dict(steps=steps)
        tb._sync_rooms_steps(build, dict(fragment=fragment, sheets=sheets),
                             dict(levels=[dict(id='L1', name='Floor 1', elevation=0)]))
        rooms = [s for s in build['steps'] if s['kind'] == 'draft_rooms']
        self.assertEqual([(s['id'], s['pages'][0]['box']) for s in rooms],
                         [('draft_rooms-1', [0, 0, .5, 1])])

    def test_cached_wrong_level_rooms_and_checks_leave_other_level_untouched(self):
        room = dict(id='lower-room', name='Lower', level='L1', state='settled',
                    src={'step': 'draft_rooms-2'}, polygon=[[0, 0], [4, 0], [4, 4], [0, 4]])
        wall = dict(id='lower-wall', level='L1', exterior=False, state='settled',
                    src={'step': 'draft_rooms-2'}, **{'from': [0, 0], 'to': [4, 0]})
        house = dict(levels=[], walls=[deepcopy(wall)], rooms=[deepcopy(room)], openings=[])
        step = tb._step('draft_rooms', level='L2')
        step['id'] = 'draft_rooms-2'
        notes = []
        tb._merge_draft({'existing': True}, step, dict(rooms=[room], walls=[wall]), house,
                        tombstones=[], notes=notes)
        tb._check_draft_rooms(house, step)
        self.assertEqual(house['walls'], [wall])
        self.assertEqual(house['rooms'], [room])
        self.assertEqual(len(notes), 2)
        self.assertTrue(all('requested level' in note for note in notes))

    def test_two_levels_get_only_their_pages_and_settled_context_at_draft_resolution(self):
        source = setup()
        reader = Reader()
        shown = []
        images_context = tb._images_context
        def capture(build, step, sheets=None):
            if step['kind'] != 'draft_rooms':
                return images_context(build, step, sheets)
            with patch.object(ts, 'crop', wraps=ts.crop) as crop:
                result = images_context(build, step, sheets)
            shown.append([(call.args[0], call.args[1], call.args[2]) for call in crop.call_args_list])
            return result
        with patch.object(tb, '_images_context', side_effect=capture):
            bid = tb.start({'part': 'house'}, reader=reader, inline=True)
        state = engine._accept_all(bid)
        self.assertEqual(state['state'], 'done', state)
        steps = [s for s in state['steps'] if s['kind'] == 'draft_rooms']
        self.assertEqual([(s['id'], s['level'], s['label']) for s in steps],
            [('draft_rooms-1', 'L1', 'Rooms, Main'), ('draft_rooms-2', 'L2', 'Rooms, Upper')])
        calls = [c for c in reader.seen if c[0] == 'draft_rooms']
        self.assertEqual(len(calls), 2)
        self.assertEqual(shown, [[(source, 1, [0, 0, 1, 1])],
            [(source, 2, [.1, .1, .9, .9]), (source, 3, [.2, .2, .8, .8])]])
        for (_, context, images, _), pages in zip(calls, ((1,), (2, 3))):
            lid = context['level']
            self.assertEqual([p['level_name'] for p in context['pages']], [context['level_name']]*len(pages))
            self.assertEqual({l['id'] for l in context['settled']['levels']}, {lid})
            self.assertEqual({w['level'] for w in context['settled']['walls']}, {lid})
            hosts = {w['id'] for w in context['settled']['walls']}
            self.assertTrue(all(o['wall'] in hosts for o in context['settled']['openings']))
            self.assertEqual(len(context['settled']['stairs']), 1)
            self.assertEqual(len(images), len(pages))
            for image, page in zip(images, pages):
                row = next(r for r in ts.page_roles() if r['page'] == page)
                crop = ts.crop(source, page, row.get('box') or [0, 0, 1, 1], max_side=2576)
                self.assertEqual(image['b64'], crop['b64'])
                with Image.open(io.BytesIO(base64.b64decode(image['b64']))) as bitmap:
                    self.assertEqual(max(bitmap.size), 2576)
        house = next(b for b in ts.current()['buildings'] if b['id'] == 'house')
        self.assertFalse(any(w['from'][0] == w['to'][0] == 20 for w in house['walls']))
        self.assertTrue(any('requested level' in e.get('text', '') for e in state['events']))

    def test_rerunning_upper_rooms_leaves_lower_rooms_and_walls_untouched(self):
        setup()
        reader = Reader()
        bid = tb.start({'part': 'house'}, reader=reader, inline=True)
        engine._accept_all(bid)
        def lower():
            h = next(b for b in ts.current()['buildings'] if b['id'] == 'house')
            return {key: deepcopy([p for p in h[key] if p['level'] == 'L1']) for key in ('walls', 'rooms')}
        before = lower()
        reader.wall_x = 17
        state = tb.reread(bid, 'draft_rooms-2', reader=reader, inline=True)
        self.assertEqual(state['state'], 'done', state)
        self.assertEqual(lower(), before)
        self.assertEqual([c[3] for c in reader.seen if c[0] == 'draft_rooms'],
                         ['draft_rooms-1', 'draft_rooms-2', 'draft_rooms-2'])

    def test_per_level_recording_keys_replay_without_reading_old_combined_recording(self):
        from services import model_pools, storage, twin_cost
        setup()
        with tempfile.TemporaryDirectory(prefix='rooms_recordings_') as directory:
            root = Path(directory)
            def wrapper(**kwargs):
                return twin_live._BuildReader(reads=tr, costs=twin_cost, pools=model_pools,
                    storage=storage, budget=10, model='claude', secrets=[], **kwargs)
            record = wrapper(record_dir=root, replay_dir=None, reader=Reader(), ceiling=lambda kind: .001)
            bid = tb.start({'part': 'house'}, reader=record, inline=True)
            self.assertEqual(engine._accept_all(bid)['state'], 'done')
            self.assertTrue((root/'house-draft_rooms-1.json').is_file())
            self.assertTrue((root/'house-draft_rooms-2.json').is_file())
            (root/'house-draft_rooms.json').write_text('not a recording', encoding='utf-8')
            setup()
            replay = wrapper(record_dir=None, replay_dir=root)
            bid = tb.start({'part': 'house'}, reader=replay, inline=True)
            self.assertEqual(engine._accept_all(bid)['state'], 'done')
            self.assertIsNone(replay.failure)

    def test_parser_drops_wrong_level_with_check_note(self):
        answer = Reader()('draft_rooms', [], {'level': 'L1'}, run='test', step='test')
        fragment, problems = tr.parse('draft_rooms', answer, {'level': 'L1'})
        self.assertEqual({w['level'] for w in fragment['walls']}, {'L1'})
        self.assertTrue(any('requested level' in note for note in problems), problems)

    def test_stream_drops_wrong_level_pieces_before_publishing(self):
        class StreamingReader(Reader):
            def __call__(self, kind, images, context, *, run, step, cancel=None, on_text=None):
                answer = super().__call__(kind, images, context, run=run, step=step)
                if kind == 'draft_rooms' and on_text is not None:
                    on_text(json.dumps(answer))
                return answer
        setup()
        bid = tb.start({'part': 'house'}, reader=StreamingReader(), inline=True)
        state = engine._accept_all(bid)
        self.assertEqual(state['state'], 'done')
        pieces = [e for e in state['events'] if e['type'] == 'piece'
                  and e.get('step', '').startswith('draft_rooms-')]
        self.assertEqual(len(pieces), 4)
        self.assertTrue(all(e['piece']['level'] == 'L'+e['step'].rsplit('-', 1)[1] for e in pieces), pieces)


if __name__ == '__main__':
    unittest.main()
