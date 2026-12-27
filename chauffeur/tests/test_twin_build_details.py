"""Invented floor and stair detail reads."""
from copy import deepcopy
import json
from itertools import combinations
import math
from pathlib import Path
from random import Random
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_twin_build as engine
from services import (llm, llm_stream, model_pools, storage, twin_build, twin_cost, twin_details,
                      twin_edit, twin_joints, twin_model, twin_model_bridge, twin_reads, twin_register, twin_store)
from tools import twin_live


class InventedReader(engine.Reader):
    def __init__(self, *, detail=False, stair_answer='agree', above=False, real_kind=None):
        super().__init__()
        self.detail = detail
        self.rooms = {}
        self.stair_views = []
        self.stair_answer = stair_answer
        self.above = above
        self.real_kind = real_kind

    def __call__(self, kind, images, context, *, run, step):
        if kind == 'draft':
            polygon = [[0, 0], [30, 0], [30, 25], [0, 25]]
            floors = [(1, 'Main', 0), (2, 'Upper', 10)]
            if self.above:
                floors.append((3, 'Attic', 20))
            levels = [{'id': f'L{i}', 'name': name, 'outline': polygon, 'ceiling': 9,
                       'elevation': elevation} for i, name, elevation in floors]
            walls = [{'id': f"{l['id']}-{i}", 'level': l['id'], 'from': a, 'to': b,
                      'height': 9, 'thickness': .5, 'exterior': True}
                     for l in levels for i, (a, b) in enumerate(zip(polygon, polygon[1:] + polygon[:1]))]
            # Square scale on a six-by-five inch invented sheet.
            anchors = [{'px': [.1, .9], 'at': [0, 0]}, {'px': [.9, .9], 'at': [30, 0]},
                       {'px': [.1, .1], 'at': [0, 25]}]
            pages = [{'image': i, 'level': l['id'], 'anchors': anchors} for i, l in enumerate(levels)]
            stairs = [{'id': 'flight', 'level': 'L1', 'to_level': 'L2', 'rise_to': 10,
                       'from': [17, 14], 'to': [7, 14], 'width': 3,
                       'up_end': 'to', 'arrives_at': [7, 14]}]
            return {'building': {'levels': levels, 'walls': walls, 'stairs': stairs}, 'pages': pages}
        if kind == 'stair_detail':
            self.stair_views = context['views']
            self.stair_images = images
            if kind == self.real_kind:
                return twin_reads.read(kind, images, context, run=run, step=step)
            if self.detail:
                frame = context['views'][0]['pixel_to_feet']
                left, right = [twin_details.to_pixels(frame, [x, 14]) for x in (7, 17)]
                start, tip = (right, left) if self.stair_answer in ('conflict', 'override') else (left, right)
                confidence = {'weak': .59, 'override': .75}.get(self.stair_answer, .95)
                arrow_confidence = .6 if self.stair_answer == 'override' else .95
                return {'views': [{'image': 0, 'arrow_start': start, 'arrow_tip': tip,
                                   'arrow_confidence': arrow_confidence},
                                  {'image': 1, 'open_landing': right, 'landing_confidence': confidence,
                                   'arrow_start': left, 'arrow_confidence': .99}]}
        if kind == 'draft_tiles' and kind == self.real_kind:
            return twin_reads.read(kind, images, context, run=run, step=step)
        if kind == 'draft_tiles' and self.detail and context['level'] == 'L1':
            def px(x, y):
                return twin_details.to_pixels(context['tile']['pixel_to_feet'], [x, y])

            def run(wid, y, confidence, exterior=False, end=30):
                return {'id': wid, 'from': px(0, y), 'to': px(end, y), 'confidence': confidence,
                        'class': 'solid', 'exterior': exterior}

            return {'walls': [run('inside', 11, .7), run('perimeter', 1.25, .95, True),
                              run('weak', 6, .49, end=12)],
                    'openings': [{'centre': px(7, 11), 'kind': 'door', 'width': 3, 'swing': 'inward'},
                                 {'wall': 'missing', 'centre': px(14, 11), 'kind': 'door',
                                  'width': 2, 'confidence': .49},
                                 {'wall': 'missing', 'centre': px(14, 11.25), 'kind': 'window', 'width': 2},
                                 {'centre': px(14, 19), 'kind': 'window', 'width': 2}]}
        if kind == 'draft_rooms':
            self.rooms[context['level']] = context
        return super().__call__(kind, images, context, run=run, step=step)


def build(reader, floors=('Main', 'Upper')):
    engine._fresh()
    with twin_live._local_build_ids():
        source = twin_store.save_source('drawing', 'invented.pdf', engine._pdf(len(floors), w=432, h=360))
        twin_store.set_page_roles([{'source': source, 'page': page, 'role': 'floor', 'level': name,
                                   'building': 'house'} for page, name in enumerate(floors, 1)])
        bid = twin_build.start({'part': 'house'}, reader=reader, inline=True)
        state = engine._accept_all(bid)
        return deepcopy(twin_store.current()), state


def plan_wall(wid, start, end, *, level='L1', exterior=False):
    return {'id': wid, 'level': level, 'from': start, 'to': end, 'height': 9,
            'thickness': .5, 'exterior': exterior}


def tile_wall(wall, confidence=.7):
    return {**wall, 'confidence': confidence, 'images': [{'sheet': 'invented', 'page': 1, 'tile': 1}]}


def rectangle(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def room_plan(width, depth, dividers=(), rooms=None):
    outline = rectangle(0, 0, width, depth)
    walls = [plan_wall(f'outer-{i}', a, b, exterior=True)
             for i, (a, b) in enumerate(zip(outline, outline[1:] + outline[:1]))]
    return {'units': 'ft', 'buildings': [{
        'id': 'invented', 'levels': [{'id': 'L1', 'name': 'Main', 'outline': outline,
                                     'ceiling': 9, 'elevation': 0}],
        'walls': walls + list(dividers), 'roof': {'sections': []}, 'openings': [],
        'rooms': [{'id': name, 'name': name, 'level': 'L1', 'src': {'step': 'draft_rooms-1', 'sheet': 'invented', 'page': 1},
                   'polygon': rectangle(*box)} for name, box in (rooms or {}).items()],
    }]}


def four_rooms(left_y=16, right_y=13):
    return {'Den': (0, 0, 19, left_y), 'Living': (0, left_y, 19, 28),
            'Kitchen': (19, 0, 40, right_y), 'Dining': (19, right_y, 40, 28)}


def assemble_room_reads(plan, previous=None):
    for building in plan['buildings']:
        for wall in building['walls']:
            if not wall['exterior'] and wall.get('kind') != 'separator':
                wall.setdefault('src', {'step': 'draft_rooms-1', 'sheet': 'invented', 'page': 1})
    return twin_model_bridge.assemble(plan, previous=previous, preserve_read_rooms=True, preserve_read_lines=True)


class DetailTests(unittest.TestCase):
    def setUp(self):
        self.model = 'anthropic:claude-opus-5-5'
        transport = patch.object(llm.llm_budget, 'urlopen', side_effect=AssertionError('Unexpected network call'))
        transport.start()
        self.addCleanup(transport.stop)
        for target, value in ((model_pools.credentials, (self.model, 'fake-key')),
                              (model_pools.models_for, [self.model]), (model_pools._maybe_discover, None)):
            fake = patch.object(model_pools, target.__name__, return_value=value)
            fake.start()
            self.addCleanup(fake.stop)

    def provider_reply(self, text, *, finish='end_turn'):
        # A thinking block precedes the text to exercise the provider's block selection.
        return {'stop_reason': finish, 'content': [{'type': 'thinking', 'thinking': 'checking'},
                                                  {'type': 'text', 'text': text}],
                'usage': {'input_tokens': 100, 'output_tokens': 20}}

    def test_both_read_kinds_share_draft_json_wrappers_and_retry_truncation(self):
        engine._fresh()
        image = {'mime': 'image/png', 'b64': 'cGxhbg=='}
        for kind in twin_reads.DETAIL_KINDS:
            with self.subTest(kind=kind):
                for text in ('```json\n{}\n```', 'The detail observations follow. {}',
                             '```json\n{}\n```\n\n- **Upper sheet (image 1):** The landing is open.',
                             'I traced four wall runs. ```json {} ``` The crop shows a return.',
                             'The detail follows. {} A note about {braces}.'):
                    with patch.object(llm, '_send_with_retries', return_value=self.provider_reply(text)) as wire:
                        self.assertEqual(twin_reads.read(kind, [image], {}, run='fake', step=kind), {})
                    self.assertEqual(wire.call_count, 1)
                with patch.object(llm, '_send_with_retries', return_value=self.provider_reply('')) as wire:
                    out = twin_reads.read(kind, [image], {}, run='fake', step=kind)
                self.assertEqual(wire.call_count, 2)
                self.assertIn('Empty model reply', out['error'])
                self.assertEqual([d['raw_reply'] for d in out['read_diagnostics']], ['', ''])
                with patch.object(llm, '_send_with_retries', side_effect=[
                        self.provider_reply('{', finish='max_tokens'), self.provider_reply('{}')]) as wire:
                    self.assertEqual(twin_reads.read(kind, [image], {}, run='fake', step=kind), {})
                limits = [json.loads(call.args[0].data)['max_tokens'] for call in wire.call_args_list]
                self.assertEqual(limits, [twin_reads.MAX_OUTPUT[kind], 2 * twin_reads.MAX_OUTPUT[kind]])

        with patch.object(llm, '_send_with_retries') as wire:
            self.assertIn('crop images', twin_reads.read('stair_detail', [], {}, run='fake', step='stair')['error'])
            wire.assert_not_called()

    def test_two_objects_are_rejected_across_fences_and_prose(self):
        for text in ('{}{}', '{} Commentary. {}', '```json\n{}\n```\nThen another result: {}'):
            with self.assertRaisesRegex(llm.JSONReplyError, 'Two JSON objects'):
                llm.decode_json_reply(text, lenient=True)

    def test_lenient_decoder_checks_broken_json_after_first_object(self):
        for text in ('{"walls":[{"id":"a"}]}, "openings":[{"kind":"door"}]}',
                     '{"a":1}\n{"walls":[{"id":', '{} } , "extra": 1}',
                     '{} ]', '{} } : true', '{} "extra"', '{"a":1}}}, "b":2}',
                     '```json\n{"a":1}\n```\n, "b":2}', '{} }\n```\n}} ]'):
            with self.subTest(text=text), self.assertRaises(llm.JSONReplyError):
                llm.decode_json_reply(text, lenient=True)
        for text in ('```json\n{"views":[]}\n```\n- Upper sheet: the "open" end has {braces}.',
                     'I traced the walls. ```json\n{"views":[]}\n``` The "notes" include {braces}.',
                     '{"views":[]}}}} Some prose with {braces}.',
                     '{"views":[]} The {braces} are prose.'):
            self.assertEqual(llm.decode_json_reply(text, lenient=True), {'views': []})

    def test_validation_failure_retains_original_reply(self):
        engine._fresh()
        raw = '```json\n{"views":"none"}\n```\n' + 'x' * 21000
        image = {'mime': 'image/png', 'b64': 'cGxhbg=='}
        with patch.object(llm, '_send_with_retries', return_value=self.provider_reply(raw)) as wire:
            out = twin_reads.read('stair_detail', [image], {}, run='fake', step='stair')
        self.assertIn('views', out['error'])
        self.assertEqual(out['read_diagnostics'], [{'error': out['error'], 'raw_reply': raw[:20000]}])
        wire.assert_called_once()

    def test_replay_notes_when_a_recovered_stair_reply_has_no_views(self):
        with tempfile.TemporaryDirectory() as root:
            step = 'stair_detail-1'
            path = Path(root) / f'house-{step}.json'
            path.write_text(json.dumps({'kind': 'stair_detail', 'step': step, 'answer': {
                'error': 'Old decoder failure', 'raw_reply': '{"views":[]}'}}), encoding='utf-8')
            reader = twin_live._BuildReader(reads=twin_reads, costs=twin_cost, pools=None, storage=storage,
                                            budget=0, model='claude', secrets=[], record_dir=None, replay_dir=Path(root))
            result = reader('stair_detail', [], {'building': {'id': 'house'}}, run='fake', step=step)
            self.assertEqual(result['views'], [])
            self.assertTrue(any('nothing found' in note.lower() for note in reader.notes))

    def test_stream_retries_and_retains_raw_parse_failure(self):
        engine._fresh()
        image = {'mime': 'image/png', 'b64': 'cGxhbg=='}
        for kind in twin_reads.DETAIL_KINDS:
            replies = iter(['?' * 21000, 'Result follows.\n```json\n{}\n```'])

            def deltas(*args, cancel, strict_json, **kwargs):
                self.assertEqual(strict_json, 'lenient')
                cancel.reset()
                cancel.usage['complete'] = True
                yield next(replies)

            resets = []
            with patch.object(llm_stream, 'stream_json', side_effect=deltas):
                out = twin_reads.read_stream(kind, {}, [image], cancel=llm_stream.Cancel(),
                                             on_text=lambda text: None, on_reset=lambda: resets.append(True),
                                             run='fake', step=kind)
            self.assertNotIn('error', out)
            self.assertEqual(resets, [True])
            self.assertEqual(out['read_diagnostics'][0]['raw_reply'], '?' * 20000)

    def test_stair_request_carries_three_registered_crops(self):
        reader = InventedReader(above=True, real_kind='stair_detail')
        with patch.object(llm, '_send_with_retries', return_value=self.provider_reply('{}')) as wire:
            _, state = build(reader, floors=('Main', 'Upper', 'Attic'))
        self.assertEqual(state['state'], 'done', state['events'][-3:])
        self.assertEqual(wire.call_count, 1)
        payload = json.loads(wire.call_args.args[0].data)
        content = payload['messages'][0]['content']
        self.assertEqual([part['type'] for part in content], ['text', 'image', 'image', 'image'])
        self.assertEqual([part['source']['data'] for part in content[1:]],
                         [image['b64'] for image in reader.stair_images])
        self.assertEqual([view['role'] for view in reader.stair_views], ['lower', 'upper', 'above'])
        for view in reader.stair_views:
            self.assertEqual(view['pixel_to_feet'], reader.stair_views[0]['pixel_to_feet'])

    def test_stair_outside_upper_page_skips_and_resume_completes(self):
        reader = InventedReader(real_kind='stair_detail')
        crop = twin_details.stair_crop

        def clipped_upper(page, reg, stair, reference=None):
            if page['view_level'] == 'L2':
                page = {**page, 'box': [0, 0, .05, .05]}
            return crop(page, reg, stair, reference)

        with patch.object(twin_details, 'stair_crop', side_effect=clipped_upper), \
                patch.object(llm, '_send_with_retries') as wire:
            _, state = build(reader)
            self.assertEqual(state['state'], 'done')
            twin_build.resume(state['id'], reader=reader, inline=True)
            self.assertEqual(engine._accept_all(state['id'])['state'], 'done')
        wire.assert_not_called()
        self.assertTrue(any('no usable upper drawing crop' in e.get('text', '') for e in state['events']))

    def test_empty_reads_log_and_remain_retryable(self):
        for kind in twin_reads.DETAIL_KINDS:
            with self.subTest(kind=kind), patch.object(
                    llm, '_send_with_retries', return_value=self.provider_reply('')):
                _, state = build(InventedReader(real_kind=kind))
                self.assertEqual(state['state'], 'stopped', state['events'][-3:])
                step, = [s for s in state['steps'] if s['kind'] == kind and
                         s['id'] in ('draft_tiles-1', 'stair_detail-1')]
                cache = twin_build._cache_path(twin_build._get(state['id']), step)
                pending = json.loads(cache.read_text(encoding='utf-8'))
                self.assertEqual(pending['detail_pending'], {})
                error, = pending['detail_failures'].values()
                self.assertEqual(error['read_diagnostics'][0]['raw_reply'], '')
                self.assertTrue(any("Raw reply: ''" in e.get('text', '') for e in state['events']))
                with patch.object(llm, '_send_with_retries', return_value=self.provider_reply('{}')) as wire:
                    twin_build.resume(state['id'])
                    self.assertEqual(engine._accept_all(state['id'])['state'], 'done')
                self.assertGreaterEqual(wire.call_count, 1)
                self.assertEqual(json.loads(cache.read_text(encoding='utf-8'))['detail_failures'], {})

    def test_perimeter_agrees_across_split_carriers_and_exterior_labels(self):
        def wall(wid, a, b, exterior=True):
            return {'id': wid, 'from': a, 'to': b, 'level': 'L1', 'exterior': exterior,
                    'height': 9, 'thickness': .5, 'images': [{'sheet': 'invented', 'page': 1, 'tile': 1}]}

        perimeter = [wall('left', [0, 0], [10, 0]), wall('right', [10, 0], [20, 0])]
        house = {'levels': [{'id': 'L1', 'ceiling': 9}], 'walls': deepcopy(perimeter),
                 'roof': {}, 'openings': []}
        graph = {'walls': [wall('label', [1, 0], [9, 0], exterior=False)],
                 'perimeter': [wall('span', [1, 0], [19, 0])], 'openings': []}
        notes = []
        twin_build._merge_tile_graph({}, {'id': 'draft_tiles-1', 'kind': 'draft_tiles', 'level': 'L1'},
                                     graph, house, notes)
        self.assertEqual(house['walls'], perimeter)
        self.assertEqual(notes, [])
        self.assertFalse(house.get('flags'))

    def test_perimeter_gap_keeps_partition_and_flags_exterior_proposal(self):
        def wall(wid, start, end, exterior):
            return {'id': wid, 'from': [start, 0], 'to': [end, 0], 'level': 'L1', 'exterior': exterior,
                    'height': 9, 'thickness': .5, 'confidence': .95,
                    'images': [{'sheet': 'invented', 'page': 1, 'tile': 1}]}

        for exterior in (False, True):
            with self.subTest(exterior=exterior):
                house = {'levels': [{'id': 'L1', 'ceiling': 9}], 'roof': {}, 'openings': [],
                         'walls': [wall('left', 0, 10, True), wall('right', 20, 30, True)]}
                graph = {'walls': [], 'perimeter': [], 'openings': []}
                trace = wall('span', 10, 20, exterior)
                graph['perimeter' if exterior else 'walls'].append(trace)
                if not exterior:
                    graph['openings'].append({'id': 'door', 'wall': 'span', 'centre': [15, 0], 'kind': 'door',
                                              'width': 2, 'head': 7, 'images': trace['images']})
                notes = []
                twin_build._merge_tile_graph({}, {'id': 'draft_tiles-1', 'kind': 'draft_tiles', 'level': 'L1'},
                                             graph, house, notes)
                if exterior:
                    self.assertEqual(len(house['walls']), 2)
                    self.assertIn('Review perimeter proposal', house['flags'][0]['text'])
                else:
                    self.assertEqual(house['walls'][-1]['id'], 'span')
                    self.assertEqual(house['openings'][0]['wall'], 'span')
                    self.assertEqual(notes, [])

    def test_perimeter_coverage_trims_retraces_and_reports_one_jog(self):
        def wall(wid, a, b, exterior=True, tile=1):
            return {'id': wid, 'from': a, 'to': b, 'level': 'L1', 'exterior': exterior,
                    'height': 9, 'thickness': .5, 'images': [{'sheet': 'invented', 'page': 1, 'tile': tile}]}

        perimeter = [wall('front-left', [0, 0], [15, 0]), wall('front-right', [15.3, 0], [40, 0]),
                     wall('back', [0, 24], [40, 24]), wall('left', [0, 0], [0, 24]),
                     wall('right', [40, 0], [40, 24])]
        house = {'levels': [{'id': 'L1', 'ceiling': 9}], 'walls': deepcopy(perimeter), 'roof': {}, 'openings': []}
        graph = {'walls': [wall('tilted', [3, 23.95], [9, 24.05], False),
                           wall('gap-and-overrun', [0, 0], [40.5, 0], False),
                           wall('extension', [0, 24], [43, 24], False)],
                 'perimeter': [*deepcopy(perimeter), wall('jog-1', [5, 25], [11, 25]),
                               wall('jog-2', [8, 25.05], [13, 25.05], tile=2)],
                 'openings': []}
        notes = []
        twin_build._merge_tile_graph({}, {'id': 'draft_tiles-1', 'kind': 'draft_tiles', 'level': 'L1'},
                                     graph, house, notes)
        extension, = [w for w in house['walls'] if not w['exterior']]
        self.assertEqual(extension['from'], [40, 24])
        self.assertEqual(extension['to'], [43, 24])
        self.assertEqual(len(house['flags']), 1)
        self.assertEqual(sum('Review perimeter proposal' in note for note in notes), 1)

    def test_room_read_can_move_equal_length_tentative_tile_wall(self):
        for protected in (False, True):
            with self.subTest(protected=protected):
                old = {'id': 'tile', 'from': [0, 5], 'to': [20, 5], 'exterior': False, 'level': 'L1',
                       'height': 9, 'thickness': .5, 'confidence': .7,
                       'src': {'step': 'draft_tiles-1', **({'person': True} if protected else {})}}
                new = {**old, 'id': 'room', 'from': [0, 5.6], 'to': [20, 5.6], 'src': {'step': 'draft_rooms-1'}}
                step = {'id': 'draft_rooms-1', 'kind': 'draft_rooms'}
                wall, = twin_build._merge_list([old], [new], 'wall', {'openings': []}, {}, step, tombstones=[])
                self.assertEqual(wall['id'], 'tile')
                self.assertEqual(wall['from'][1], 5 if protected else 5.6)

    def test_rooms_splits_keep_one_carrier_or_replace_it_with_corrected_halves(self):
        for ranges, y, expected in (([(0, 10), (10, 20)], 5, [(0, 20, 5)]),
                                    ([(0, 10), (10, 20)], 5.6, [(0, 10, 5.6), (10, 20, 5.6)]),
                                    ([(0, 12)], 5, [(12, 20, 5), (0, 12, 5)]),
                                    ([(0, 10), (10, 25)], 5, [(0, 10, 5), (10, 25, 5)]),
                                    ([(0, 10), (10, 25)], 5.6, [(0, 10, 5.6), (10, 25, 5.6)]),
                                    ([(-4, 10), (10, 25)], 5.6, [(-4, 10, 5.6), (10, 25, 5.6)]),
                                    ([(10, 25)], 5, [(0, 10, 5), (10, 25, 5)])):
            with self.subTest(ranges=ranges, y=y):
                old = {'id': 'tile', 'from': [0, 5], 'to': [20, 5], 'exterior': False, 'level': 'L1',
                       'height': 9, 'thickness': .5, 'confidence': .7, 'state': 'settled',
                       'src': {'step': 'draft_tiles-1'}}
                house = {'id': 'invented', 'levels': [{'id': 'L1', 'ceiling': 9}], 'walls': [old],
                         'rooms': [], 'roof': {'sections': []}, 'openings': [
                             {'id': 'door', 'wall': 'tile', 'at': 16, 'width': 2, 'sill': 0, 'head': 7,
                              'kind': 'door', 'src': {'step': 'draft_tiles-1'}}]}
                walls = [{**old, 'id': f'room-{a}', 'from': [a, y], 'to': [b, y]} for a, b in ranges]
                for wall in walls:
                    wall.pop('src')
                step = {**twin_build._step('draft_rooms', level='L1'), 'id': 'draft_rooms-1'}
                twin_build._merge_draft({}, step, {'walls': walls}, house, tombstones=[])
                self.assertEqual([(w['from'][0], w['to'][0], w['from'][1]) for w in house['walls']], expected)
                door, = house['openings']
                carrier = next(w for w in house['walls'] if w['id'] == door['wall'])
                self.assertAlmostEqual(carrier['from'][0] + door['at'], 16)

    def test_extended_split_has_no_doubled_wall_after_snap(self):
        outline = [[0, 0], [30, 0], [30, 25], [0, 25]]
        exterior = [plan_wall(f'outer-{i}', a, b, exterior=True)
                    for i, (a, b) in enumerate(zip(outline, outline[1:] + outline[:1]))]
        for confidence, expected in ((.7, [(0, 10), (10, 30)]), (.9, [(0, 20), (20, 30)])):
            with self.subTest(confidence=confidence):
                old = {**plan_wall('tile', [0, 5], [20, 5]), 'confidence': confidence,
                       'src': {'step': 'draft_tiles-1'}}
                house = {'id': 'invented', 'levels': [{'id': 'L1', 'outline': outline, 'ceiling': 9, 'elevation': 0}],
                         'walls': [*deepcopy(exterior), old], 'rooms': [], 'roof': {'sections': []}, 'openings': []}
                step = {**twin_build._step('draft_rooms', level='L1'), 'id': 'draft_rooms-1'}
                twin_build._merge_draft({}, step, {'walls': [plan_wall('a', [0, 5], [10, 5]),
                                                            plan_wall('b', [10, 5], [30, 5])]}, house, tombstones=[])
                twin_joints.snap(house)
                self.assertEqual(sorted((w['from'][0], w['to'][0]) for w in house['walls'] if not w['exterior']), expected)

    def test_rooms_reattach_keeps_doors_near_a_split_and_logs_ghosts(self):
        for centre, state in ((11, 'settled'), (10.5, 'settled'), (10.1, 'ghost')):
            with self.subTest(centre=centre):
                old = {**plan_wall('tile', [0, 5], [20, 5]), 'confidence': .7, 'src': {'step': 'draft_tiles-1'}}
                opening = {'id': 'door', 'kind': 'door', 'wall': 'tile', 'at': centre, 'width': 3,
                           'sill': 0, 'head': 7, 'state': 'settled', 'src': {'step': 'draft_tiles-1'}}
                house = {'id': 'invented', 'levels': [{'id': 'L1', 'ceiling': 9}], 'walls': [old],
                         'rooms': [], 'roof': {'sections': []}, 'openings': [opening]}
                walls = [plan_wall('a', [0, 5.6], [10, 5.6]), plan_wall('b', [10, 5.6], [20, 5.6])]
                step = {**twin_build._step('draft_rooms', level='L1'), 'id': 'draft_rooms-1'}
                notes = []
                twin_build._merge_draft({}, step, {'walls': walls}, house, notes=notes, tombstones=[])
                self.assertEqual(opening['state'], state)
                self.assertEqual(opening['kind'], 'door')
                self.assertEqual(any('Review door' in note for note in notes), state == 'ghost')

    def test_rooms_merge_keeps_both_tentative_partitions_at_rooms_positions(self):
        walls = [plan_wall('return', [24, 12], [31, 12]), plan_wall('short', [18, 18], [18, 22])]
        corrections = [plan_wall('return', [24, 12.3], [31, 12.3]),
                       plan_wall('short', [18.4, 18], [18.4, 22])]
        house = {'id': 'invented', 'levels': [{'id': 'L1', 'ceiling': 9, 'elevation': 0}], 'walls': [],
                 'rooms': [], 'roof': {'sections': []}, 'openings': []}
        notes = []
        twin_build._merge_tile_graph({}, {'id': 'draft_tiles-1', 'kind': 'draft_tiles', 'level': 'L1'},
                                     {'walls': [tile_wall(w) for w in walls], 'perimeter': [], 'openings': []}, house, notes)
        self.assertTrue(any('left 2 walls unfixed' in note for note in notes))
        previous, _ = twin_model_bridge.assemble({'units': 'ft', 'buildings': [deepcopy(house)]})
        twin_build._merge_draft({}, {**twin_build._step('draft_rooms', level='L1'), 'id': 'draft_rooms-1'},
                                {'walls': corrections}, house, tombstones=[])
        expected = [(w['from'], w['to'], 'draft_rooms-1') for w in corrections]
        self.assertEqual([(w['from'], w['to'], w['src']['step']) for w in house['walls']], expected)
        published, _ = twin_model_bridge.assemble({'units': 'ft', 'buildings': [house]}, previous=previous)
        saved = twin_model_bridge.flatten(published)['buildings'][0]
        self.assertEqual([(w['from'], w['to'], w['src']['step']) for w in saved['walls']], expected)

    def test_rooms_split_is_published_even_with_a_nearby_covering_ghost(self):
        old = {**plan_wall('tile', [0, 5], [20, 5]), 'confidence': .7, 'src': {'step': 'draft_tiles-1'}}
        ghost = {**plan_wall('ghost', [0, 5.9], [25, 5.9]), 'state': 'ghost', 'src': {'step': 'draft'}}
        house = {'id': 'invented', 'levels': [{'id': 'L1', 'ceiling': 9}], 'walls': [old, ghost],
                 'rooms': [], 'roof': {'sections': []}, 'openings': []}
        step = {**twin_build._step('draft_rooms', level='L1'), 'id': 'draft_rooms-1'}
        walls = [plan_wall('left', [0, 5.6], [10, 5.6]), plan_wall('right', [10, 5.6], [20, 5.6])]
        twin_build._merge_draft({}, step, {'walls': walls}, house, tombstones=[])
        self.assertEqual([(w['from'], w['to']) for w in house['walls'] if w.get('state') != 'ghost'],
                         [(w['from'], w['to']) for w in walls])

    def test_adjacent_short_corrections_are_not_merged_as_duplicate_reads(self):
        old = {**plan_wall('tile', [5, 5], [7, 5]), 'confidence': .7, 'src': {'step': 'draft_tiles-1'}}
        house = {'id': 'invented', 'levels': [{'id': 'L1', 'ceiling': 9}], 'walls': [old],
                 'rooms': [], 'roof': {'sections': []}, 'openings': []}
        step = {**twin_build._step('draft_rooms', level='L1'), 'id': 'draft_rooms-1'}
        walls = [plan_wall('a', [5, 5.6], [6, 5.6]), plan_wall('b', [6, 5.6], [7, 5.6])]
        twin_build._merge_draft({}, step, {'walls': walls}, house, tombstones=[])
        self.assertEqual([(w['from'], w['to']) for w in house['walls']], [(w['from'], w['to']) for w in walls])

    def test_rooms_partition_survives_partial_parallel_tile_coverage(self):
        step = {**twin_build._step('draft_rooms', level='L1'), 'id': 'draft_rooms-1'}
        for offset in (0, .3, .5, .55, .7, 1.0, 1.05):
            with self.subTest(offset=offset):
                trace = plan_wall('trace', [6, 10 + offset], [28, 10 + offset])
                house = {'id': 'invented', 'levels': [{'id': 'L1', 'ceiling': 9, 'elevation': 0}],
                         'walls': [], 'rooms': [], 'roof': {'sections': []}, 'openings': []}
                notes = []
                twin_build._merge_tile_graph({}, {'id': 'draft_tiles-1', 'kind': 'draft_tiles', 'level': 'L1'},
                                             {'walls': [tile_wall(trace)], 'perimeter': [], 'openings': []}, house, notes)
                twin_joints.snap(house)
                wall = plan_wall('partition', [12, 10], [30, 10])
                twin_build._merge_draft({}, step, {'walls': [wall]}, house, notes=notes, tombstones=[])
                twin_joints.snap(house)
                model, _ = twin_model_bridge.assemble({'units': 'ft', 'buildings': [house]}, preserve_read_rooms=True)
                saved = twin_model_bridge.flatten(model)['buildings'][0]
                partition, = [w for w in saved['walls'] if w['src']['step'] == step['id']]
                self.assertEqual((partition['from'], partition['to']), ([12, 10], [30, 10]))
                remainder, = [w for w in saved['walls'] if twin_build._tentative_tile_wall(w)]
                self.assertAlmostEqual(remainder['to'][0], 12 if offset <= 1 else 28)
                for flag in saved['flags']:
                    if 'no matching rooms partition' in flag['text'] and offset <= 1:
                        self.assertLessEqual(flag['at'][0], 12)

    def test_person_door_keeps_its_trace_when_a_rooms_wall_overlaps_it(self):
        step = {**twin_build._step('draft_rooms', level='L1'), 'id': 'draft_rooms-1'}
        for offset in (0, .7):
            with self.subTest(offset=offset):
                trace = {**plan_wall('trace', [6, 10 + offset], [28, 10 + offset]),
                         'confidence': .7, 'src': {'step': 'draft_tiles-1'}}
                door = {'id': 'door', 'wall': 'trace', 'kind': 'door', 'at': 10, 'width': 3,
                        'sill': 0, 'head': 7, 'src': {'person': True}}
                house = {'id': 'invented', 'levels': [{'id': 'L1', 'ceiling': 9}],
                         'walls': [trace], 'rooms': [], 'roof': {'sections': []}, 'openings': [door]}
                read = plan_wall('partition', [12, 10], [30, 10])
                twin_build._merge_draft({}, step, {'walls': [read]}, house, tombstones=[])
                kept, confirmed = house['walls']
                self.assertEqual((kept['id'], kept['from'], kept['to']),
                                 ('trace', [6, 10 + offset], [28, 10 + offset]))
                self.assertEqual((confirmed['from'], confirmed['to']), ([28, 10], [30, 10]))
                self.assertEqual((door['wall'], door['at'], door['width']), ('trace', 10, 3))

    def test_tile_and_rooms_openings_dedupe_after_a_split_or_kind_change(self):
        step = {**twin_build._step('draft_rooms', level='L1'), 'id': 'draft_rooms-1'}
        for split in (True, False):
            with self.subTest(split=split):
                source = plan_wall('trace', [0, 10.6], [20, 10.6])
                house = {'id': 'invented', 'levels': [{'id': 'L1', 'ceiling': 9, 'elevation': 0}],
                         'walls': [], 'rooms': [], 'roof': {'sections': []}, 'openings': []}
                notes = []
                width = 3 if split else 5
                tile = {'id': 'tile-opening', 'kind': 'door' if split else 'passage', 'wall': 'trace',
                        'centre': [10.5 if split else 8.5, 10.6], 'width': width, 'sill': 0, 'head': 7,
                        'leaf_count': 2}
                twin_build._merge_tile_graph({}, {'id': 'draft_tiles-1', 'kind': 'draft_tiles', 'level': 'L1'},
                                             {'walls': [tile_wall(source)], 'perimeter': [], 'openings': [tile_wall(tile)]},
                                             house, notes)
                self.assertEqual(len(house['openings']), 1)
                walls = [plan_wall('first', [0, 10], [10 if split else 20, 10])]
                if split:
                    walls.append(plan_wall('second', [10, 10], [20, 10]))
                read = {'id': 'rooms-door', 'kind': 'door', 'wall': 'first', 'at': 8.5,
                        'width': 3, 'sill': 0, 'head': 7}
                twin_build._merge_draft({}, step, {'walls': walls, 'openings': [read]}, house,
                                        notes=notes, tombstones=[])
                twin_joints.snap(house)
                live_before = [o for o in house['openings'] if o.get('state') != 'ghost']
                self.assertEqual(len(live_before), 2)
                twin_build._dedupe_wall_openings(house, notes)
                model, _ = twin_model_bridge.assemble({'units': 'ft', 'buildings': [house]}, preserve_read_rooms=True)
                door, = [o for o in model['buildings'][0]['openings'] if o.get('state') != 'ghost']
                self.assertEqual((door['kind'], door['src']['step'], door['width']), ('door', step['id'], width))
                if split:
                    self.assertTrue(any('Clipped door' in note and 'from 3 to 2' in note for note in notes), notes)
                    self.assertTrue(any('Dropped overlapping door tile-opening' in note for note in notes), notes)
                else:
                    self.assertEqual(door['leaf_count'], 2)

    def test_distinct_doors_across_a_split_survive_a_small_read_overlap(self):
        tile_step = {'id': 'draft_tiles-1', 'kind': 'draft_tiles', 'level': 'L1'}
        rooms_step = {**twin_build._step('draft_rooms', level='L1'), 'id': 'draft_rooms-1'}
        house = {'id': 'invented', 'levels': [{'id': 'L1', 'ceiling': 9, 'elevation': 0}],
                 'walls': [], 'rooms': [], 'roof': {'sections': []}, 'openings': []}
        trace = tile_wall(plan_wall('trace', [0, 10.6], [20, 10.6]))
        right = tile_wall({'id': 'tile-right', 'kind': 'door', 'wall': 'trace',
                           'centre': [11.2, 10.6], 'width': 2.8, 'sill': 0, 'head': 7})
        notes = []
        twin_build._merge_tile_graph({}, tile_step, {'walls': [trace], 'perimeter': [], 'openings': [right]},
                                     house, notes)
        walls = [plan_wall('left', [0, 10], [10, 10]), plan_wall('right', [10, 10], [20, 10])]
        left = {'id': 'rooms-left', 'kind': 'door', 'wall': 'left', 'at': 8.5,
                'width': 2.8, 'sill': 0, 'head': 7}
        twin_build._merge_draft({}, rooms_step, {'walls': walls, 'openings': [left]}, house,
                                notes=notes, tombstones=[])
        twin_joints.snap(house)
        self.assertFalse(twin_build._dedupe_wall_openings(house, notes), notes)
        model, _ = twin_model_bridge.assemble({'units': 'ft', 'buildings': [house]}, preserve_read_rooms=True)
        self.assertCountEqual([o['src']['step'] for o in model['buildings'][0]['openings']
                               if o.get('state') != 'ghost'], [tile_step['id'], rooms_step['id']])

    def test_rooms_door_does_not_replace_a_measured_tile_double_door(self):
        tile_step = {'id': 'draft_tiles-1', 'kind': 'draft_tiles', 'level': 'L1'}
        rooms_step = {**twin_build._step('draft_rooms', level='L1'), 'id': 'draft_rooms-1'}
        house = {'id': 'invented', 'levels': [{'id': 'L1', 'ceiling': 9, 'elevation': 0}],
                 'walls': [], 'rooms': [], 'roof': {'sections': []}, 'openings': []}
        trace = tile_wall(plan_wall('trace', [0, 10.6], [20, 10.6]))
        tile = tile_wall({'id': 'tile-double', 'kind': 'door', 'wall': 'trace', 'centre': [8, 10.6],
                          'width': 5, 'leaf_count': 2, 'sill': 0, 'head': 7}, .95)
        notes = []
        twin_build._merge_tile_graph({}, tile_step, {'walls': [trace], 'perimeter': [], 'openings': [tile]},
                                     house, notes)
        walls = [plan_wall('partition', [0, 10], [20, 10])]
        read = {'id': 'rooms-single', 'kind': 'door', 'wall': 'partition', 'at': 8.5,
                'width': 3, 'sill': 0, 'head': 7}
        twin_build._merge_draft({}, rooms_step, {'walls': walls, 'openings': [read]}, house,
                                notes=notes, tombstones=[])
        twin_joints.snap(house)
        twin_build._dedupe_wall_openings(house, notes)
        model, _ = twin_model_bridge.assemble({'units': 'ft', 'buildings': [house]}, preserve_read_rooms=True)
        door, = [o for o in model['buildings'][0]['openings'] if o.get('state') != 'ghost']
        self.assertEqual((door['id'], door['width'], door['leaf_count'], door['confidence']),
                         ('tile-double', 5, 2, .95))

    def test_rooms_merge_rehomes_tile_copy_of_a_draft_door(self):
        draft = {**plan_wall('draft-wall', [12, 10], [30, 10]), 'src': {'step': 'draft'}}
        door = {'id': 'draft-door', 'kind': 'door', 'wall': draft['id'], 'at': 4,
                'width': 3, 'sill': 0, 'head': 7, 'state': 'settled', 'src': {'step': 'draft'}}
        house = {'id': 'invented', 'levels': [{'id': 'L1', 'ceiling': 9, 'elevation': 0}],
                 'walls': [draft], 'rooms': [], 'roof': {'sections': []}, 'openings': [door]}
        notes = []
        source = plan_wall('trace', [6, 10.7], [28, 10.7])
        tile = {'id': 'tile-door', 'kind': 'door', 'wall': 'trace', 'centre': [16, 10.7],
                'width': 3, 'sill': 0, 'head': 7}
        twin_build._merge_tile_graph({}, {'id': 'draft_tiles-1', 'kind': 'draft_tiles', 'level': 'L1'},
                                     {'walls': [tile_wall(source)], 'perimeter': [], 'openings': [tile_wall(tile)]},
                                     house, notes)
        self.assertEqual(len(house['openings']), 2)
        twin_joints.snap(house, fixed_walls=[draft['id']])
        step = {**twin_build._step('draft_rooms', level='L1'), 'id': 'draft_rooms-1'}
        twin_build._merge_draft({}, step, {'walls': [plan_wall('read', [12, 10], [30, 10])]}, house,
                                notes=notes, tombstones=[])
        twin_joints.snap(house)
        twin_build._dedupe_wall_openings(house, notes)
        self.assertEqual([o['id'] for o in house['openings'] if o.get('state') != 'ghost'], [door['id']])
        trace, = [w for w in house['walls'] if twin_build._tentative_tile_wall(w)]
        self.assertEqual(trace['to'][0], 12)

    def test_short_tile_cannot_turn_an_unlisted_room_edge_into_a_wall(self):
        for length in (1.2, 15):
            with self.subTest(length=length):
                tile = {**plan_wall('trace', [5, 10], [5 + length, 10]), 'confidence': .55,
                        'src': {'step': 'draft_tiles-1'}}
                house = {'id': 'invented', 'levels': [{'id': 'L1', 'ceiling': 9}], 'walls': [tile],
                         'rooms': [], 'roof': {'sections': []}, 'openings': []}
                step = {**twin_build._step('draft_rooms', level='L1'), 'id': 'draft_rooms-1'}
                rooms = [{'name': name, 'level': 'L1', 'polygon': [[0, a], [30, a], [30, b], [0, b]]}
                         for name, a, b in (('South', 0, 10), ('North', 10, 20))]
                notes = []
                twin_build._merge_draft({}, step, {'rooms': rooms}, house, notes=notes, tombstones=[])
                wall, = house['walls']
                if length == 1.2:
                    self.assertEqual(wall, tile)
                    self.assertFalse(any('Recovered wall' in note for note in notes))
                else:
                    self.assertEqual(math.dist(wall['from'], wall['to']), 30)
                    self.assertTrue(any('Recovered wall' in note for note in notes))

    def test_build_rooms_match_with_or_without_tentative_tiles(self):
        class PartitionReader(InventedReader):
            def __init__(self, detail, partition, carrier):
                super().__init__(detail=detail)
                self.partition = partition
                self.carrier = carrier

            def __call__(self, kind, images, context, *, run, step):
                if kind == 'draft_tiles':
                    if not self.detail:
                        return {}
                    wall = self.partition if context['level'] == 'L1' else plan_wall('nudge', [17.69, 0], [17.69, 25])
                    frame = context['tile']['pixel_to_feet']
                    return {'walls': [{**wall, 'class': 'solid', 'confidence': .7,
                                       **{end: twin_details.to_pixels(frame, wall[end]) for end in ('from', 'to')}}]}
                if kind == 'draft_rooms':
                    return {'rooms': [], 'walls': [self.partition] if context['level'] == 'L1' else [self.upper]}
                result = super().__call__(kind, images, context, run=run, step=step)
                if kind == 'draft':
                    self.upper = plan_wall('main-divider', [18, 0], [18, 25], level='L2')
                    result['building']['walls'].extend([self.carrier, self.upper])
                return result

        def bounds(house):
            return sorted((min(x for x, _ in room['polygon']), min(y for _, y in room['polygon']),
                           max(x for x, _ in room['polygon']), max(y for _, y in room['polygon']))
                          for room in house['rooms'] if room['level'] == 'L1' and room.get('state') != 'ghost')

        for partition, carrier in (
            (plan_wall('return', [24, 12], [30, 12]), plan_wall('stem', [24, 0], [24, 12])),
            (plan_wall('return', [18, 18], [18, 25]), plan_wall('stem', [0, 18], [18, 18])),
        ):
            with self.subTest(partition=partition):
                baseline, state = build(PartitionReader(False, partition, carrier))
                self.assertEqual(state['state'], 'done')
                tiled, state = build(PartitionReader(True, partition, carrier))
                self.assertEqual(state['state'], 'done')
                expected, actual = bounds(baseline['buildings'][0]), bounds(tiled['buildings'][0])
                self.assertEqual(len(expected), 2, [(w['from'], w['to'], w.get('state'), w.get('src', {}).get('step'))
                                                    for w in baseline['buildings'][0]['walls'] if w['level'] == 'L1'])
                self.assertEqual(len(actual), len(expected))
                for got, want in zip(actual, expected):
                    for a, b in zip(got, want):
                        self.assertAlmostEqual(a, b, delta=.1)
                upper, = [w for w in tiled['buildings'][0]['walls'] if not w['exterior'] and w['level'] == 'L2']
                self.assertEqual((upper['from'][0], upper['to'][0]), (18, 18))
                self.assertTrue(any('tile agrees with draft wall' in e.get('text', '') for e in state['events']))

    def test_published_rooms_reconcile_partial_tile_partitions(self):
        def rectangle(x0, y0, x1, y1):
            return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]

        outline = rectangle(0, 0, 34, 24)
        bounds = {'A': (0, 0, 18, 17), 'B': (18, 0, 34, 13), 'C': (0, 17, 18, 24),
                  'D': (18, 13, 26, 24), 'E': (26, 13, 34, 24)}
        walls = [plan_wall(f'outer-{i}', a, b, exterior=True)
                 for i, (a, b) in enumerate(zip(outline, outline[1:] + outline[:1]))]
        walls += [{**plan_wall(wid, a, b), 'src': {'step': 'draft'}} for wid, a, b in
                  (('draft-ac', [0, 17], [18, 17]), ('draft-ab', [18, 0], [18, 17]))]
        plan = {'units': 'ft', 'buildings': [{
            'id': 'invented', 'levels': [{'id': 'L1', 'name': 'Main', 'outline': outline, 'ceiling': 9, 'elevation': 0}],
            'walls': walls, 'rooms': [], 'roof': {'sections': []}, 'openings': []}]}
        for tiled in (True, False):
            with self.subTest(tiled=tiled):
                model, _ = twin_model_bridge.assemble(plan)
                house = twin_model_bridge.flatten(model)['buildings'][0]
                notes = []
                if tiled:
                    traces = [plan_wall('vertical', [17.9, 13.1], [17.9, 23.9]),
                              plan_wall('horizontal', [25.2, 12.9], [33.6, 12.9]),
                              plan_wall('divider', [25.9, 15.8], [25.9, 23.8]),
                              plan_wall('extra', [18.3, 19.4], [25.5, 19.4])]
                    tiles = {'walls': [tile_wall(w) for w in traces], 'perimeter': [], 'openings': []}
                    step = {**twin_build._step('draft_tiles', level='L1'), 'id': 'draft_tiles-1'}
                    twin_build._merge_tile_graph({}, step, tiles, house, notes)
                    twin_joints.snap(house, fixed_walls=[w['id'] for w in walls])
                    model, _ = twin_model_bridge.assemble({'units': 'ft', 'buildings': [house]}, previous=model)
                    house = twin_model_bridge.flatten(model)['buildings'][0]
                    stem, = [w for w in house['walls'] if w['id'] == 'draft-ab']
                    self.assertEqual((stem['from'][0], stem['to'][0]), (18, 18))
                    # Older publications can already carry repeated tile traces.
                    for wid in ('vertical', 'divider', 'extra'):
                        trace = next(w for w in house['walls'] if w['id'] == wid)
                        house['walls'].append({**trace, 'id': f'{wid}-legacy'})

                rooms = [{'id': name, 'name': name, 'level': 'L1', 'polygon': rectangle(*box)}
                         for name, box in bounds.items()]
                step = {**twin_build._step('draft_rooms', level='L1'), 'id': 'draft_rooms-1'}
                twin_build._merge_draft({}, step, {'rooms': rooms, 'walls': [
                    plan_wall('recovered', [18, 17], [18, 24])]}, house, notes=notes, tombstones=[])
                twin_joints.snap(house)
                twin_build._check_draft_rooms(house, step)
                model, _ = twin_model_bridge.assemble({'units': 'ft', 'buildings': [house]}, previous=model,
                                                       preserve_read_rooms=True)
                saved = twin_model_bridge.flatten(model)['buildings'][0]
                self.assertCountEqual([r['name'] for r in saved['rooms']], bounds.keys(),
                                      [(w['id'], w['from'], w['to'], w.get('src', {}).get('step')) for w in saved['walls']])
                for room in saved['rooms']:
                    x, y = zip(*room['polygon'])
                    for actual, expected in zip((min(x), min(y), max(x), max(y)), bounds[room['name']]):
                        self.assertAlmostEqual(actual, expected, delta=.1)

                live = [w for w in saved['walls'] if w.get('state') != 'ghost']
                for a, b in combinations(live, 2):
                    length = math.dist(a['from'], a['to'])
                    span = twin_build._wall_span_on_trace(a, b, twin_details.LINE_TOLERANCE, length)
                    self.assertTrue(span is None or span[1] - span[0] <= .5, (a, b))
                for a, b in (([18, 0], [18, 24]), ([0, 17], [18, 17]),
                             ([18, 13], [34, 13]), ([26, 13], [26, 24])):
                    partition = plan_wall('expected', a, b)
                    gaps = twin_build._uncovered_spans(partition, live, .01)
                    self.assertTrue(all(end - start <= .1 for start, end in gaps), (partition, live))
                if tiled:
                    extra, = [w for w in live if twin_build._tentative_tile_wall(w)]
                    self.assertAlmostEqual(extra['from'][1], 19.4, delta=.1)
                    self.assertAlmostEqual(extra['to'][1], 19.4, delta=.1)
                    self.assertTrue(any('Review tentative wall' in note for note in notes))
                    self.assertTrue(any(f.get('piece') == extra['id'] for f in saved['flags']))

    def test_publication_keeps_read_rooms_when_a_divider_misses_both_joints(self):
        outline = [[0, 0], [35, 0], [35, 23], [0, 23]]
        walls = [plan_wall(f'outer-{i}', a, b, exterior=True)
                 for i, (a, b) in enumerate(zip(outline, outline[1:] + outline[:1]))]
        walls.append(plan_wall('offset-wall', [18.6, .25], [18.6, 22.75]))
        room_polygons = {'West': [[0, 0], [18, 0], [18, 23], [0, 23]],
                         'East': [[18, 0], [35, 0], [35, 23], [18, 23]]}
        house = {'id': 'invented', 'levels': [{'id': 'L1', 'name': 'Main', 'outline': outline,
                                              'ceiling': 9, 'elevation': 0}],
                 'walls': walls, 'rooms': [], 'roof': {'sections': []}, 'openings': []}
        engine._fresh()
        twin_store.push_round({'units': 'ft', 'buildings': [house]}, 'build')
        step = {**twin_build._step('draft_rooms', level='L1'), 'id': 'draft_rooms-1'}
        fragment = {'rooms': [
            {'name': name, 'level': 'L1', 'polygon': polygon} for name, polygon in room_polygons.items()
        ]}

        def merge(plan):
            twin_build._merge_draft({}, step, fragment, plan['buildings'][0], tombstones=[])
            return plan

        for update in (merge, lambda plan: plan):
            twin_store.update_current(update, 'build')
            rooms = twin_store.current_model()['buildings'][0]['rooms']
            self.assertEqual({r['name']: r['polygon'] for r in rooms}, room_polygons)
            self.assertTrue(all(len(r['joints']) >= 4 for r in rooms))

        east = next(r['id'] for r in rooms if r['name'] == 'East')

        def change_material(model):
            model['materials']['siding'] = {'color': '#506070'}
            return model

        twin_store.update_model(change_material)
        edited = twin_store.current_model()
        self.assertEqual(edited['materials']['siding'], {'color': '#506070'})
        rooms = edited['buildings'][0]['rooms']
        self.assertEqual({r['name']: r['polygon'] for r in rooms}, room_polygons)
        twin_edit.save({'op': 'set', 'building': 'invented', 'id': east, 'field': 'name',
                        'value': 'East Studio'}, 'p1', '')
        rooms = twin_store.current_model()['buildings'][0]['rooms']
        self.assertEqual({r['name']: r['polygon'] for r in rooms},
                         {'West': room_polygons['West'], 'East Studio': room_polygons['East']})

    def test_first_rooms_publication_after_a_person_wall_edit(self):
        def add(start, end):
            return {'op': 'add_wall', 'building': 'invented', 'level': 'L1', 'from': start, 'to': end}

        edits = {
            'peninsula': add([16, 11], [21, 11]),
            'stubs': {'op': 'batch', 'ops': [add([5, 9], [10, 9]), add([24, 14], [28, 14])]},
            'moved front': {'op': 'move_wall', 'building': 'invented', 'wall': 'outer-0', 'by': .25},
        }
        for name, edit in edits.items():
            with self.subTest(edit=name):
                engine._fresh()
                twin_store.push_round(room_plan(35, 23), 'build')
                twin_edit.save(edit, 'p1', '')
                saved_walls = twin_store.current()['buildings'][0]['walls']
                if name == 'moved front':
                    front = next(w for w in saved_walls if w['id'] == 'outer-0')
                    self.assertEqual((front['from'][1], front['to'][1]), (.25, .25))
                else:
                    self.assertEqual(sum(bool(w.get('src', {}).get('person')) for w in saved_walls),
                                     2 if name == 'stubs' else 1)
                rooms = room_plan(35, 23, rooms={'Living': (0, 0, 18, 23), 'Kitchen': (18, 0, 35, 23)})
                fragment = {'rooms': rooms['buildings'][0]['rooms']}
                step = {**twin_build._step('draft_rooms', level='L1'), 'id': 'draft_rooms-1'}

                def merge(plan):
                    twin_build._merge_draft({}, step, fragment, plan['buildings'][0], tombstones=[])
                    return plan

                twin_store.update_current(merge, 'build')
                house = twin_store.current_model()['buildings'][0]
                self.assertCountEqual([r['name'] for r in house['rooms']], ['Living', 'Kitchen'])
                self.assertFalse(any(twin_model._flag_room(f) for f in house['flags']), house['flags'])

    def test_short_divider_tips_close_without_bending_the_open_edge(self):
        for gap in (.1, .33, .8):
            with self.subTest(gap=gap):
                dividers = [plan_wall('left', [0, 16], [19 - gap, 16]),
                            plan_wall('right', [19, 13], [39.7, 13])]
                plan = room_plan(40, 28, dividers, four_rooms())
                twin_joints.snap(plan['buildings'][0], preserve_directions=True)
                model, _ = assemble_room_reads(plan)
                normalized, _ = twin_model.normalize(model)
                for saved in (model, normalized):
                    house = saved['buildings'][0]
                    self.assertCountEqual([r['name'] for r in house['rooms']], four_rooms())
                    self.assertFalse(any(f['text'] == twin_model.NOT_CLOSED for f in house['flags']))
                    left = next(w for w in house['walls'] if w['id'] == 'left')
                    joints = {j['id']: j['at'] for j in house['joints']}
                    self.assertTrue(all(joints[j][1] == 16 for j in left['joints']))

    def test_seeded_short_offset_dividers_keep_read_rooms(self):
        rng = Random(20261222)
        for index in range(40):
            left_y, right_y = rng.uniform(12, 20), rng.uniform(8, 16)
            rooms = four_rooms(left_y, right_y)
            left_y += rng.uniform(-.9, .9)
            right_y += rng.uniform(-.9, .9)
            dividers = [plan_wall('left', [rng.uniform(0, .9), left_y], [19 - rng.uniform(0, 2), left_y]),
                        plan_wall('right', [19 + rng.uniform(0, 2), right_y], [40 - rng.uniform(0, .9), right_y])]
            mid = 19 + rng.uniform(-.9, .9)
            dividers.append(plan_wall('middle', [mid, 0], [mid, 6]))
            plan = room_plan(40, 28, dividers, rooms)
            twin_joints.snap(plan['buildings'][0], preserve_directions=True)
            model, _ = assemble_room_reads(plan)
            published = {r['name']: r['polygon'] for r in model['buildings'][0]['rooms']}
            for name, box in rooms.items():
                with self.subTest(house=index, room=name):
                    polygon = rectangle(*box)
                    self.assertIn(name, published)
                    self.assertGreaterEqual(twin_model._overlap(published[name], polygon),
                                            twin_model._area(polygon) / 2)

    def test_publish_twice_keeps_closure_joints_from_bending_the_divider(self):
        dividers = [plan_wall('left', [.25, 19.67], [16, 19.67]),
                    plan_wall('middle', [16.17, .25], [16.17, 27.75])]
        rooms = {'Den': (0, 0, 16, 20), 'Living': (0, 20, 16, 28), 'Kitchen': (16, 0, 40, 28)}
        plan = room_plan(40, 28, dividers, rooms)
        model, _ = assemble_room_reads(plan)
        first = twin_model_bridge.flatten(model)
        model, _ = assemble_room_reads(first, previous=model)
        second = twin_model_bridge.flatten(model)
        a, b = first['buildings'][0], second['buildings'][0]
        self.assertCountEqual([r['name'] for r in a['rooms']], rooms)
        self.assertEqual(a['walls'], b['walls'])
        self.assertEqual([{**r, 'joints': sorted(r['joints'])} for r in a['rooms']],
                         [{**r, 'joints': sorted(r['joints'])} for r in b['rooms']])

    def test_closed_dividers_win_over_a_room_read_that_spans_them(self):
        outline = [[0, 0], [35, 0], [35, 23], [0, 23]]
        outer = [plan_wall(f'outer-{i}', a, b, exterior=True)
                 for i, (a, b) in enumerate(zip(outline, outline[1:] + outline[:1]))]
        west = {'id': 'west', 'name': 'West', 'level': 'L1', 'src': {'step': 'draft_rooms-1'},
                'polygon': [[0, 0], [18, 0], [18, 23], [0, 23]]}
        east = {**west, 'id': 'east', 'name': 'East', 'polygon': [[18, 0], [35, 0], [35, 23], [18, 23]]}
        divider = plan_wall('read-divider', [18, 0], [18, 23])
        house = {'id': 'invented', 'levels': [{'id': 'L1', 'name': 'Main', 'ceiling': 9, 'elevation': 0}],
                 'walls': [*outer, divider], 'rooms': [], 'roof': {'sections': []}, 'openings': []}
        for person in (False, True):
            with self.subTest(person=person):
                previous = None
                if person:
                    pin = {**plan_wall('person-divider', [13, 0], [13, 23]), 'src': {'person': True}}
                    previous, _ = twin_model_bridge.assemble(
                        {'units': 'ft', 'buildings': [{**house, 'walls': [*outer, divider, pin]}]})
                    reads = [west, east]
                    expected = [13, 18, 35]
                else:
                    reads = [{**west, 'polygon': outline}]
                    expected = [18, 35]
                plan = {'units': 'ft', 'buildings': [{**house, 'rooms': reads}]}
                model, _ = twin_model_bridge.assemble(plan, previous=previous, preserve_read_rooms=True)
                building = model['buildings'][0]
                self.assertEqual(sorted(max(x for x, _ in room['polygon']) for room in building['rooms']), expected)
                self.assertTrue(all(room['joints'] for room in building['rooms']))
                self.assertFalse(any(f['text'] == twin_model.NOT_CLOSED for f in building['flags']))
                if person:
                    saved_west = next(room for room in building['rooms'] if room['id'] == 'west')
                    self.assertEqual(max(x for x, _ in saved_west['polygon']), 13)

    def test_inward_trace_of_exterior_wall_faces_agrees_with_perimeter(self):
        outline = [[0, 0], [31, 0], [31, 22], [0, 22]]
        inward = [[.25, .25], [30.75, .25], [30.75, 21.75], [.25, 21.75]]
        walls = [plan_wall(f'outer-{i}', a, b, exterior=True)
                 for i, (a, b) in enumerate(zip(outline, outline[1:] + outline[:1]))]
        traces = [tile_wall(plan_wall(f'trace-{i}', a, b, exterior=True), .95)
                  for i, (a, b) in enumerate(zip(inward, inward[1:] + inward[:1]))]
        house = {'levels': [{'id': 'L1', 'ceiling': 9}], 'walls': deepcopy(walls), 'roof': {}, 'openings': []}
        notes = []
        twin_build._merge_tile_graph({}, {'id': 'draft_tiles-1', 'kind': 'draft_tiles', 'level': 'L1'},
                                     {'walls': [], 'perimeter': traces, 'openings': []}, house, notes)
        self.assertEqual(house['walls'], walls)
        self.assertEqual(notes, [])

    def test_partial_tile_recording_raises(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)
            (path / 'house-draft_tiles-1-p1-t1.json').write_text('{}', encoding='utf-8')
            replay = twin_live._BuildReader(reads=twin_reads, costs=twin_cost, pools=None, storage=storage,
                                            budget=0, model='claude', secrets=[], record_dir=None, replay_dir=path)
            step = {'id': 'draft_tiles-1', 'kind': 'draft_tiles', 'page_index': 2}
            self.assertFalse(replay.skip_detail('house', step))
            with self.assertRaisesRegex(RuntimeError, 'Incomplete detail recordings: missing'):
                replay('draft_tiles', [], {'building': {'id': 'house'}}, run='fake', step='draft_tiles-1-p1-t2')

    def test_old_tile_recording_retains_its_original_grid_and_pixel_frame(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'house-draft_tiles-1-p1-t1.json'
            saved = {'kind': 'draft_tiles', 'step': 'draft_tiles-1-p1-t1', 'answer': {},
                     'detail_coordinates': 'pixels'}
            path.write_text(json.dumps(saved), encoding='utf-8')
            replay = twin_live._BuildReader(reads=twin_reads, costs=twin_cost, pools=None, storage=storage,
                                            budget=0, model='claude', secrets=[], record_dir=None, replay_dir=path.parent)
            step = {'id': 'draft_tiles-1', 'kind': 'draft_tiles'}
            self.assertTrue(replay.legacy_tile_grid('house', step))
            self.assertTrue(replay.legacy_tile_grid('house', {**step, 'page_index': 2}))
            result = replay('draft_tiles', [], {'building': {'id': 'house'}}, run='fake', step=saved['step'])
            self.assertEqual(result, {'legacy_detail_raster': True})
            path.write_text(json.dumps({**saved, 'capped_detail_raster': True, 'legacy_tile_grid': False}),
                            encoding='utf-8')
            self.assertFalse(replay.legacy_tile_grid('house', step))

        reg = twin_register.make(.025, 0, [0, 0], [0, 0])
        row = {'source': 'invented', 'page': 1}
        with patch.object(twin_store, '_master_image', side_effect=lambda *_: Image.new('L', (3000, 2100))):
            (_, tile), = list(twin_details.tile_reads(row, reg, legacy=True))
        self.assertLessEqual(max(tile['size']), twin_details.PAYLOAD_CAP)
        old = twin_details.legacy_tile_view(tile)
        self.assertEqual(max(old['size']), 2576)
        for actual, expected in zip(twin_details.to_feet(old['pixel_to_feet'], old['size']),
                                    twin_register.apply(reg, [3000, 2100])):
            self.assertAlmostEqual(actual, expected)

    def test_tile_step_uses_level_order_for_arbitrary_ids(self):
        house = {'levels': [{'id': 'upper', 'elevation': 10}, {'id': 'main', 'elevation': 0}]}
        rows = [{'source': 'invented', 'page': 1}]
        build = {'steps': [twin_build._step('draft'), *[
            {**twin_build._step('draft_rooms', level=level), 'pages': rows} for level in ('main', 'upper')
        ]]}
        with patch.object(twin_store, 'registration', return_value={'registered': True}):
            twin_build._sync_detail_steps(build, house)
        self.assertEqual([(s['id'], s['level']) for s in build['steps'] if s['kind'] == 'draft_tiles'],
                         [('draft_tiles-1', 'main'), ('draft_tiles-2', 'upper')])

    def test_build_tiles_only_the_draft_selected_page_per_floor(self):
        class MultiPageReader(InventedReader):
            def __init__(self):
                super().__init__()
                self.tile_pages = []

            def __call__(self, kind, images, context, *, run, step):
                result = super().__call__(kind, images, context, run=run, step=step)
                if kind == 'draft':
                    main, upper = result['pages']
                    result['pages'] = [{**main, 'image': 1}, {**upper, 'image': 2}, main]
                if kind == 'draft_tiles':
                    self.tile_pages.append((context['level'], context['tile']['page'], step))
                return result

        reader = MultiPageReader()
        _, state = build(reader, floors=('Main', 'Main', 'Upper'))
        self.assertEqual(state['state'], 'done')
        self.assertEqual({(level, page) for level, page, _ in reader.tile_pages}, {('L1', 2), ('L2', 3)})
        self.assertTrue(all('-p2-' in step for level, _, step in reader.tile_pages if level == 'L1'))
        self.assertEqual([view['page'] for view in reader.stair_views], [2, 3])
        self.assertTrue(any('sheet 1 not tiled' in event.get('text', '') for event in state['events']))
        rows = twin_store.page_roles()
        with patch.object(twin_build, '_page_tile_count', return_value=1) as count:
            details = twin_build.detail_estimates(rows)
        self.assertEqual(count.call_count, 2)
        self.assertAlmostEqual(details['draft_tiles'], 2 * twin_cost.estimate('draft_tiles', 2))

    def test_unavailable_chosen_sheet_uses_first_candidate_and_logs_it(self):
        house = {'levels': [{'id': 'L1', 'elevation': 0}]}
        room = twin_build._step('draft_rooms', {'source': 'invented', 'page': 1, 'level': 'Main'}, level='L1')
        room['pages'] = [{'source': 'invented', 'page': 1}, {'source': 'invented', 'page': 2}]
        build_state = {'steps': [twin_build._step('draft'), room]}
        notes = []
        with patch.object(twin_store, 'registration', return_value={'registered': True}):
            twin_build._sync_detail_steps(build_state, house, {'L1': {'source': 'invented', 'page': 3}}, notes)
        tile, = [s for s in build_state['steps'] if s['kind'] == 'draft_tiles']
        self.assertEqual(tile['pages'], [room['pages'][0]])
        self.assertEqual(tile['page_index'], 1)
        self.assertTrue(any('chosen sheet 3 is unavailable. Using sheet 1' in note for note in notes))

    def test_replay_decodes_raw_text_from_failed_detail_recordings(self):
        options = {'reads': twin_reads, 'costs': twin_cost, 'pools': model_pools, 'storage': storage,
                   'budget': 0, 'model': self.model, 'secrets': [],
                   'reader': lambda *a, **kw: self.fail('replay attempted a model request')}
        engine._fresh()
        with tempfile.TemporaryDirectory() as root:
            replay = twin_live._BuildReader(**options, record_dir=None, replay_dir=root)
            for kind, step, payload in (('draft_tiles', 'draft_tiles-1-p1-t1', {'walls': []}),
                                        ('stair_detail', 'stair_detail-1', {'views': []})):
                path = Path(root) / f'invented-{step}.json'
                for ordinal, raw in enumerate((f'```json\n{json.dumps(payload)}\n```\nA "note" about {{braces}}.',
                                                '{"broken":'), 1):
                    key_path = path if ordinal == 1 else path.with_name(path.stem + '-2.json')
                    failure = {'error': 'Failed to parse LLM JSON',
                               'read_diagnostics': [{'raw_reply': raw, 'error': 'Failed to parse LLM JSON'}]}
                    key_path.write_text(json.dumps({'kind': kind, 'step': step, 'answer': failure,
                                                   'detail_coordinates': 'pixels', 'detail_image_sizes': [[80, 90]]}),
                                        encoding='utf-8')
                    result = replay(kind, [], {'building': {'id': 'invented'}}, run='fake', step=step)
                    self.assertEqual(result, {**(payload if ordinal == 1 else failure), 'detail_image_sizes': [[80, 90]]})

    def test_stair_replay_uses_recorded_sheet_and_pixel_frame(self):
        class StairReader(InventedReader):
            def __init__(self, delegate, *, first_page=2):
                super().__init__(detail=True)
                self.delegate = delegate
                self.first_page = first_page

            def __call__(self, kind, images, context, *, run, step):
                if kind == 'stair_detail':
                    self.stair_views = context['views']
                    return self.delegate(kind, images, context, run=run, step=step)
                result = super().__call__(kind, images, context, run=run, step=step)
                if kind == 'draft':
                    main, upper = result['pages']
                    shifted = [{**a, 'px': [a['px'][0] - .03, a['px'][1]]} for a in main['anchors']]
                    floor_pages = [main, {**main, 'image': 1, 'anchors': shifted}]
                    result['pages'] = [floor_pages[self.first_page - 1], {**upper, 'image': 2},
                                       floor_pages[2 - self.first_page]]
                return result

        engine._fresh()
        options = {'reads': twin_reads, 'costs': twin_cost, 'pools': model_pools, 'storage': storage,
                   'budget': 1, 'model': self.model, 'secrets': [], 'ceiling': lambda kind: 0}
        for legacy in (False, True):
            with self.subTest(legacy=legacy), tempfile.TemporaryDirectory() as root:
                record = twin_live._BuildReader(**options, record_dir=root, replay_dir=None,
                                               reader=InventedReader(detail=True))
                writer = StairReader(record)
                if legacy:
                    writer.recorded_stair_pages = lambda *a: []
                baseline, state = build(writer, floors=('Main', 'Main', 'Upper'))
                self.assertEqual(state['state'], 'done')
                self.assertEqual([v['page'] for v in writer.stair_views], [1 if legacy else 2, 3])
                path = Path(root) / 'house-stair_detail-1.json'
                old = json.loads(path.read_text(encoding='utf-8'))
                if legacy:
                    old.pop('stair_pages')
                else:
                    for page in old['stair_pages']:
                        page['source'] = 'source-from-original-ingest'
                path.write_text(json.dumps(old), encoding='utf-8')
                offline = twin_live._BuildReader(**options, record_dir=None, replay_dir=root,
                                                 reader=lambda *a, **kw: self.fail('stair replay requested a model'))
                reader = StairReader(offline, first_page=2 if legacy else 1)
                reader.recorded_stair_pages = offline.recorded_stair_pages
                actual, state = build(reader, floors=('Main', 'Main', 'Upper'))
                self.assertEqual(state['state'], 'done')
                for got, sent in zip(reader.stair_views, writer.stair_views, strict=True):
                    self.assertEqual(got['page'], sent['page'])
                    self.assertEqual(got['pixel_to_feet'], sent['pixel_to_feet'])
                self.assertEqual(actual['buildings'][0]['stairs'], baseline['buildings'][0]['stairs'])

    def test_recorded_stair_pages_require_a_unique_match(self):
        with tempfile.TemporaryDirectory() as root:
            reader = twin_live._BuildReader(
                reads=twin_reads, costs=twin_cost, pools=None, storage=storage,
                budget=1, model=self.model, secrets=[], record_dir=None, replay_dir=root)
            step = {'id': 'stair_detail-1', 'pages': []}
            original = {'source': 'old', 'page': 1, 'view_level': 'L1', 'box': [0, 0, .5, .5]}
            path = Path(root) / 'house-stair_detail-1.json'
            path.write_text(json.dumps({'kind': 'stair_detail', 'step': step['id'], 'answer': {},
                                        'stair_pages': [original]}), encoding='utf-8')
            match = {**original, 'source': 'new'}
            other_box = {**match, 'source': 'other', 'box': [.5, .5, 1, 1]}
            wrong_page = {**match, 'page': 2}
            wrong_level = {**match, 'view_level': 'L2'}
            for pages, expected in (
                    ([match, wrong_page, wrong_level], [match]),
                    ([other_box, match], [match]),
                    ([match, {**match, 'source': 'duplicate'}], []),
                    ([wrong_page, wrong_level], []),
                    ([original, match], [original])):
                with self.subTest(pages=pages):
                    self.assertEqual(reader.recorded_stair_pages('house', {**step, 'pages': pages}), expected)

    def test_failed_recording_keeps_raw_and_is_reread_on_resume(self):
        reader_options = {'reads': twin_reads, 'costs': twin_cost, 'pools': model_pools, 'storage': storage,
                          'budget': 1, 'model': self.model, 'secrets': [], 'ceiling': lambda kind: 0,
                          'reader': twin_reads.read}
        context = {'building': {'id': 'house'}, 'detail_coordinates': 'pixels'}
        image = {'mime': 'image/png', 'b64': 'cGxhbg=='}
        engine._fresh()
        with tempfile.TemporaryDirectory() as root, patch.object(llm, '_send_with_retries') as wire:
            record = twin_live._BuildReader(**reader_options, record_dir=root, replay_dir=None)
            wire.return_value = self.provider_reply('Unparseable model output.')
            failed = record('stair_detail', [image, image], context, run='fake', step='stair_detail-1')
            self.assertIn('error', failed)
            path = Path(root) / 'house-stair_detail-1.json'
            answer = json.loads(path.read_text(encoding='utf-8'))['answer']
            self.assertEqual(answer['read_diagnostics'][0]['raw_reply'], 'Unparseable model output.')

            wire.return_value = self.provider_reply('{}')
            resume = twin_live._BuildReader(**reader_options, record_dir=None, replay_dir=None, resume_dir=root)
            self.assertEqual(resume('stair_detail', [image, image], context, run='fake', step='stair_detail-1'), {})
            self.assertEqual(wire.call_count, 3)

    def test_recording_retains_sent_size_for_each_detail_view(self):
        options = {'reads': twin_reads, 'costs': twin_cost, 'pools': model_pools, 'storage': storage,
                   'budget': 1, 'model': self.model, 'secrets': [], 'ceiling': lambda kind: 0,
                   'reader': lambda *args, **kwargs: {}}
        image = {'mime': 'image/png', 'b64': 'cGxhbg=='}
        engine._fresh()
        with tempfile.TemporaryDirectory() as root:
            record = twin_live._BuildReader(**options, record_dir=root, replay_dir=None)
            replay = twin_live._BuildReader(**options, record_dir=None, replay_dir=root)
            for kind, step, provenance, sizes in (
                ('draft_tiles', 'draft_tiles-1-p2-t1', {'tile': {'size': [110, 90]}}, [[110, 90]]),
                ('stair_detail', 'stair_detail-1', {'views': [{'size': [80, 90]}, {'size': [80, 90]}]},
                 [[80, 90], [80, 90]]),
            ):
                context = {'building': {'id': 'invented'}, 'detail_coordinates': 'pixels', **provenance}
                self.assertEqual(record(kind, [image, image], context, run='fake', step=step), {})
                saved = json.loads((Path(root) / f'invented-{step}.json').read_text(encoding='utf-8'))
                self.assertEqual(saved['detail_image_sizes'], sizes)
                self.assertEqual(replay(kind, [], context, run='fake', step=step), {'detail_image_sizes': sizes})
            step = {'id': 'draft_tiles-1', 'kind': 'draft_tiles', 'page_index': 2}
            self.assertFalse(replay.skip_detail('invented', step))
            self.assertFalse(replay.legacy_tile_grid('invented', step))

    def test_tiles_cover_the_floor_once_at_native_scale(self):
        tiles = twin_details.tile_grid([0, 0, 5100, 3300])
        self.assertEqual(len(tiles), 4)
        self.assertGreater(tiles[0]['box'][2], tiles[1]['box'][0])
        self.assertEqual(tiles[0]['owned'][2], tiles[1]['owned'][0])
        self.assertEqual(tiles[0]['owned'][3], tiles[2]['owned'][1])
        self.assertEqual(len(twin_details.tile_grid([0, 0, 7200, 4800])), 8)
        self.assertEqual(len(twin_details.tile_grid([0, 0, 7200, 4800], native=True)), 15)
        self.assertEqual(len(twin_details.tile_grid([0, 0, 1000, 800])), 1)
        with Image.new('L', (5100, 3300)) as master:
            for tile in tiles:
                with twin_details._detail_raster(master, tile['box']) as image:
                    self.assertLessEqual(max(image.size), twin_details.PAYLOAD_CAP)
                    self.assertLessEqual(image.width * image.height, twin_details.PAYLOAD_PIXELS)
                    self.assertGreaterEqual(image.width / (tile['box'][2] - tile['box'][0]), .74)
        box = tiles[1]['box']
        size = [box[2] - box[0], box[3] - box[1]]
        reg = twin_register.make(.03, 23, [50, 70], [3, -2])
        transform = twin_details.affine(box, size, reg)
        expected = twin_register.apply(reg, [box[0] + 120, box[1] + 90])
        feet = twin_details.to_feet(transform, [120, 90])
        for actual, value in zip(feet, expected):
            self.assertAlmostEqual(actual, value)
        for actual, value in zip(twin_details.to_pixels(transform, feet), [120, 90]):
            self.assertAlmostEqual(actual, value)
        seam = [tiles[0]['owned'][2], 500]
        owners = []
        for tile in tiles:
            x0, y0, _, _ = tile['box']
            owned = [v - (x0, y0)[i % 2] for i, v in enumerate(tile['owned'])]
            owners.append(twin_details._owned({'owned': owned}, [seam[0] - x0, seam[1] - y0]))
        self.assertEqual([i for i, owner in enumerate(owners) if owner], [1])

    def test_tile_calibration_checks_only_the_sent_and_legacy_provider_frames(self):
        frame = {'origin': [-2, -2], 'x': [.025, 0], 'y': [0, .025]}
        size = [2576, 1874]
        view = {'sheet': 'invented', 'page': 1, 'box': [0, 0, *size], 'tile': 1,
                'size': size, 'pixel_to_feet': frame, 'coordinates': 'pixels'}
        def wall(a, b):
            return {'from': a, 'to': b, 'class': 'solid', 'exterior': True, 'confidence': .95}

        def axes(xs, ys):
            return ([wall([x, 0], [x, 30]) for x in xs]
                    + [wall([0, y], [55, y]) for y in ys])

        partition = {'id': 'inside', 'from': [3, 6], 'to': [25, 6], 'class': 'solid', 'exterior': False}

        def stitched(settled, seen, *, scale=1, notes=None, tile_view=view):
            def pixels(point):
                return [x * scale for x in twin_details.to_pixels(frame, point)]

            answer = {'walls': [{**w, 'from': pixels(w['from']), 'to': pixels(w['to'])}
                                for w in seen + [partition]],
                      'openings': [{'centre': pixels([8, 6]), 'kind': 'door', 'width': 2, 'wall': 'inside'}]}
            return twin_details.stitch('L1', [(tile_view, answer)], perimeter_walls=settled, notes=notes)

        settled = axes([14, 29, 43, 53], [5, 10, 13, 21])
        seen = axes([29.08, 53.08], [5.08, 10.08])
        notes = []
        graph = stitched(settled, seen, notes=notes)
        self.assertEqual(notes, [])
        self.assertAlmostEqual(math.dist(graph['walls'][0]['from'], [3, 6]), 0)

        # A read that misses x=30 and labels x=18 exterior still has three sound lines.
        settled = axes([0, 30], [0, 22])
        graph = stitched(settled, axes([0, 18], [0, 22]), notes=notes)
        self.assertEqual(notes, [])
        self.assertAlmostEqual(math.dist(graph['walls'][0]['from'], [3, 6]), 0)

        scale = (twin_details.PROVIDER_PIXELS / (size[0] * size[1])) ** .5
        self.assertAlmostEqual(scale, .86, places=2)
        graph = stitched(settled, settled, scale=scale, notes=notes)
        self.assertIn('applied provider pixel scale 0.86', notes[0])
        self.assertAlmostEqual(graph['walls'][0]['from'][1], 6)
        self.assertAlmostEqual(graph['openings'][0]['centre'][0], 8)
        self.assertEqual(graph['openings'][0]['wall'], graph['walls'][0]['id'])

        notes.clear()
        bad = stitched(settled, axes([.7, 30.7], [.7, 22.7]), notes=notes)
        self.assertFalse(any(bad.values()))
        self.assertIn('tile skipped, perimeter residual', notes[0])

        with self.assertLogs(twin_details.logger, 'INFO') as log:
            graph = stitched(settled, axes([0], []), tile_view={**view, 'size': [2000, 1600]})
        self.assertAlmostEqual(math.dist(graph['walls'][0]['from'], [3, 6]), 0)
        self.assertIn('perimeter not checked', log.output[0])

    def test_stair_detail_rejects_marks_outside_settled_stair_box(self):
        stair = {'id': 'flight', 'from': [9, 0], 'to': [1, 0], 'width': 3}
        frame = {'origin': [0, -5], 'x': [.025, 0], 'y': [0, .025]}
        answer = {'views': [{'level': 'L2', 'open_landing': [360, 200], 'confidence': .95},
                            {'level': 'L1', 'arrow_start': [40, 200], 'arrow_tip': [400, 480],
                             'confidence': .95}]}
        notes = []
        self.assertIsNone(twin_details.stair_orientation(stair, answer, 'L1', 'L2', transform=frame, notes=notes))
        self.assertIn('outside the settled stair box', notes[0])

    def test_stair_landing_overrides_weaker_arrow_and_ignores_weak_stray_marks(self):
        stair = {'id': 'invented', 'from': [9, 0], 'to': [1, 0], 'width': 3}
        answer = {'views': [{'level': 'L2', 'open_landing': [9, 0], 'landing_confidence': .7},
                            {'level': 'L1', 'arrow_start': [9, 0], 'arrow_tip': [1, 0], 'arrow_confidence': .6},
                            {'level': 'L3', 'open_landing': [200, 200], 'confidence': .1}]}
        notes = []
        result = twin_details.stair_orientation(stair, answer, 'L1', 'L2', notes=notes)
        self.assertEqual(result, {'up_end': 'from', 'arrives_at': [9, 0]})
        self.assertIn('landing overruled arrow', notes[0])
        answer['views'][1]['arrow_confidence'] = .61
        notes.clear()
        self.assertIsNone(twin_details.stair_orientation(stair, answer, 'L1', 'L2', notes=notes))
        self.assertIn('disagree', notes[0])

    def test_large_stair_crops_share_the_capped_lower_frame(self):
        reg = twin_register.make(.01, 0, [0, 0], [0, 0])
        stair = {'id': 'flight', 'from': [6, -12], 'to': [25, -12], 'width': 5}
        with patch.object(twin_store, '_master_image', side_effect=lambda *_: Image.new('L', (3000, 2500))):
            _, lower = twin_details.stair_crop({'source': 'invented', 'page': 1}, reg, stair)
            _, upper = twin_details.stair_crop({'source': 'invented', 'page': 2}, reg, stair, lower)
        self.assertLessEqual(max(lower['size']), twin_details.PAYLOAD_CAP)
        self.assertLessEqual(lower['size'][0] * lower['size'][1], twin_details.PAYLOAD_PIXELS)
        self.assertEqual(upper['size'], lower['size'])
        self.assertEqual(upper['pixel_to_feet'], lower['pixel_to_feet'])

    def test_stitch_and_perimeter_proposals(self):
        def wall(start, end, *, y=2, exterior=False):
            return {'id': 'run' if y == 2 else f'run-{y}', 'from': [start, y], 'to': [end, y], 'exterior': exterior,
                    'class': 'solid', 'confidence': .8}

        def tile(column, walls, centre):
            frame = {'origin': [0, 0], 'x': [.1, 0], 'y': [0, .1]}
            return ({'sheet': 'invented', 'page': 1, 'box': [0, 0, 200, 200], 'tile': column,
                     'pixel_to_feet': frame, 'coordinates': 'pixels'},
                    {'walls': walls, 'openings': [
                        {'wall': 'run', 'centre': [centre, 2], 'width': 2, 'kind': 'door'}]})

        tiles = [tile(1, [wall(0, 7), wall(0, 4, y=6), wall(0, 7, y=10, exterior=True)], 5),
                 tile(2, [wall(4, 12), wall(7, 12, y=6)], 5.2)]
        stitched = twin_details.stitch('L1', tiles)
        self.assertEqual(stitched, twin_details.stitch('L1', list(reversed(tiles))))
        self.assertEqual(len(stitched['walls']), 3)
        joined = next(w for w in stitched['walls'] if w['from'][1] == .2)
        self.assertEqual(joined['from'], [0, .2])
        self.assertAlmostEqual(joined['to'][0], 1.2)
        self.assertEqual(len(joined['images']), 2)
        self.assertEqual(len(stitched['openings']), 1)
        self.assertEqual(stitched['openings'][0]['centre'], [.5, .2])
        self.assertEqual(stitched['openings'][0]['images'][0]['pixels'], [[5, 2]])
        self.assertEqual(stitched['openings'][0]['wall'], joined['id'])
        self.assertEqual(len(stitched['perimeter']), 1)

    def test_tolerant_answers(self):
        self.assertEqual(twin_reads.parse('stair_detail', {}), ({}, []))
        fragment, problems = twin_reads.parse('draft_tiles', {
            'walls': [{'from': [0, 0], 'to': [2, 0], 'class': 'solid', 'exterior': False},
                      {'from': [0, 0], 'to': [2, 0], 'class': 'dash', 'exterior': False}],
            'openings': None})
        self.assertEqual(len(fragment['walls']), 1)
        self.assertEqual(len(problems), 2)

    def test_upper_landing_sets_orientation(self):
        stair = {'id': 'flight', 'from': [9, 0], 'to': [1, 0], 'width': 3}
        self.assertIsNone(twin_details.stair_orientation(stair, {}, 'L1', 'L2'))
        answer = {'views': [{'level': 'L1', 'arrow_start': [9, 0], 'arrow_tip': [1, 0], 'confidence': .8},
                            {'level': 'L2', 'open_landing': [9.1, .2]}]}
        self.assertIsNone(twin_details.stair_orientation(stair, answer, 'L1', 'L2'))
        answer['views'][1]['confidence'] = .85
        notes = []
        self.assertIsNone(twin_details.stair_orientation(stair, answer, 'L1', 'L2', notes=notes))
        self.assertIn('disagree', notes[0])

    def test_weak_landing_and_conflicting_arrow_keep_draft_flight(self):
        for case in ('weak', 'conflict'):
            with self.subTest(case=case):
                plan, state = build(InventedReader(detail=True, stair_answer=case))
                self.assertEqual(state['state'], 'done')
                self.assertEqual(plan['buildings'][0]['stairs'][0]['to'], [7, 14])
                notes = [e.get('text', '') for e in state['events']]
                self.assertEqual(any('lower UP arrow disagree' in text for text in notes), case == 'conflict')
                self.assertFalse(any('Stair detail reversed stair' in text for text in notes))

    def test_build_overrides_a_weaker_arrow_and_logs_once(self):
        plan, state = build(InventedReader(detail=True, stair_answer='override'))
        self.assertEqual(state['state'], 'done')
        self.assertEqual(plan['buildings'][0]['stairs'][0]['to'], [17, 14])
        self.assertEqual(sum('landing overruled arrow' in e.get('text', '') for e in state['events']), 1)

    def test_build_publishes_detail_before_rooms_and_flags_perimeter(self):
        baseline, state = build(InventedReader())
        self.assertEqual(state['state'], 'done', state['events'][-3:])
        reader = InventedReader(detail=True)
        plan, state = build(reader)
        self.assertEqual(state['state'], 'done', state['events'][-3:])
        self.assertEqual([v['level'] for v in reader.stair_views], ['L1', 'L2'])
        house = plan['buildings'][0]
        baseline_house = baseline['buildings'][0]
        self.assertEqual(baseline_house['stairs'][0]['to'], [7, 14])
        self.assertEqual(house['stairs'][0]['to'], [17, 14])
        self.assertTrue(any('Stair detail reversed stair ' in e.get('text', '') for e in state['events']))
        self.assertEqual(reader.rooms['L1']['settled']['stairs'][0]['to'], [17, 14])
        context = reader.rooms['L1']
        self.assertTrue(context['stitched_floor_details'])
        partition, = context['tentative_floor_details']['walls']
        self.assertAlmostEqual(partition['from'][1], 11)
        self.assertNotIn(partition['id'], {w['id'] for w in context['settled']['walls']})
        self.assertNotIn(partition['id'], {w['id'] for w in twin_build._rooms_fixed_walls(house, 'L1')})
        self.assertFalse(any(abs(w['from'][1] - 6) < 1e-6 for w in house['walls']))
        opening, = [o for o in house['openings'] if o['kind'] == 'door']
        self.assertEqual(opening['src']['images'][0]['swing'], 'inward')
        self.assertTrue(any(o['kind'] == 'window' and o['wall'] == opening['wall'] for o in house['openings']))
        self.assertTrue(any('no fitting wall carrier' in e.get('text', '') for e in state['events']))
        self.assertTrue(any('skipped 2 low-confidence' in e.get('text', '') for e in state['events']))
        def perimeter(house):
            by_line = {}
            for wall in (w for w in house['walls'] if w['exterior']):
                a, b = wall['from'], wall['to']
                axis = 0 if a[0] == b[0] else 1
                line = (wall['level'], axis, a[axis])
                by_line[line] = by_line.get(line, 0) + abs(a[1 - axis] - b[1 - axis])
            return by_line
        # The new T junctions can split settled carriers without moving the line.
        self.assertEqual(perimeter(house), perimeter(baseline_house))
        self.assertTrue(any('Review perimeter proposal' in e.get('text', '') for e in state['events']))
        self.assertTrue(any('Review perimeter proposal' in f['text'] for f in house['flags']))

    def test_old_recorder_keys_skip_without_model_changes(self):
        baseline, _ = build(InventedReader())
        with tempfile.TemporaryDirectory() as recordings:
            old = twin_live._BuildReader(reads=twin_reads, costs=twin_cost, pools=None, storage=storage,
                                         budget=0, model='claude', secrets=[], record_dir=None, replay_dir=recordings,
                                         reader=lambda *a, **k: self.fail('an offline read attempted to call a model'))
            base = InventedReader()
            def replay(kind, images, context, *, run, step):
                reader = old if kind in ('draft_tiles', 'stair_detail') else base
                return reader(kind, images, context, run=run, step=step)
            replay.skip_detail = old.skip_detail
            actual, state = build(replay)
        self.assertEqual(state['state'], 'done')
        self.assertEqual(actual, baseline)
        self.assertTrue(any('house-draft_tiles-1' in note for note in old.notes))
        self.assertTrue(any('house-stair_detail-1' in note for note in old.notes))


if __name__ == '__main__':
    unittest.main()
