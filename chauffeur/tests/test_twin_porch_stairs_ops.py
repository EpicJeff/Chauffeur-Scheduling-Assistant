"""Porch stair edits, persistence, following and Python/preview frame parity."""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='porch_stairs_')
os.environ.pop('HA_BASE_URL', None)
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from test_twin_awning_materials import patio
from services import twin_model, twin_model_ops as ops, twin_model_bridge as bridge
from services import twin_porch_stairs as stairs
from twin_live_node_rig import run


def house():
    model = patio()
    model['buildings'][0]['walls'][2]['kind'] = 'solid'
    model['buildings'][0]['walls'][2]['thickness'] = .5
    return model


def command(kind, **kw):
    return dict(op=kind + '_porch_stair', building='pool-cottage', porch='patio', **kw)


def partial_house(end=10):
    model = house()
    b = model['buildings'][0]
    b['walls'][2]['kind'] = 'separator'
    b['joints'].append(dict(id='house-corner', level='L1', at=[end, 0]))
    b['walls'].append(dict(id='house-front', level='L1', joints=['j0', 'house-corner'],
                           kind='solid', state='settled', thickness=.5, height=9))
    return model


def detail(model):
    return model['buildings'][0]['porches_detail'][0]


class Stairs(unittest.TestCase):
    def test_partly_house_side_open_spans_and_edits(self):
        model = partial_house(); b = model['buildings'][0]; room = b['rooms'][0]
        self.assertEqual(stairs.open_spans(b, room, 0), [[10, 16]])
        self.assertIn(0, stairs.side_handle_edges(b, room))
        self.assertFalse(stairs.is_house_side(b, room, 0))
        # Other sides already hold stairs, so the longest remaining gap is the back's open part.
        occupied = [dict(at=[16, 4], width_ft=8), dict(at=[8, 8], width_ft=16), dict(at=[0, 4], width_ft=8)]
        self.assertEqual(stairs.default_at(b, room, occupied, 4), ([13, 0], 4))
        partly = partial_house(4)['buildings'][0]
        self.assertEqual(stairs.default_at(partly, partly['rooms'][0], occupied, 4), ([8, 0], 4),
                         'prefer the whole side middle when it fits in the open span')
        with self.assertRaisesRegex(ops.Refused, '^' + stairs.OPEN.replace('.', r'\.') + '$'):
            ops.apply(model, command('add', at=[5, 0]))
        added, _ = ops.apply(model, command('add', at=[15, 0], width_ft=4))
        frame = stairs.porch_stair_frame(b, room, detail(added)['stairs'][0])
        self.assertEqual((frame['start'], frame['length'], frame['span']), (12, 4, [10, 16]))
        with self.assertRaisesRegex(ops.Refused, '^' + stairs.OPEN.replace('.', r'\.') + '$'):
            ops.apply(added, command('update', stair='pstair:patio:0', at=[5, 0]))
        narrow = partial_house(14.5)['buildings'][0]
        self.assertEqual(stairs.open_spans(narrow, narrow['rooms'][0], 0), [])
        self.assertTrue(stairs.is_house_side(narrow, narrow['rooms'][0], 0))

    def test_malformed_details_load_and_edit(self):
        model = house()
        bad = [None, {'stairs': [dict(at=[8, 0])]},
               dict(id='missing-room', polygon=[0, 'bad', None], stairs=[dict(at=[8, 0])])]
        model['buildings'][0]['porches_detail'][:0] = copy.deepcopy(bad)
        saved = copy.deepcopy(model)
        normalized, notes = twin_model.normalize(model)
        self.assertEqual(model, saved)
        self.assertFalse(any('lost' in n.lower() for n in notes))
        after, words = ops.apply(normalized, command('add'))
        self.assertEqual(words, 'Added the stairs.')
        self.assertEqual(after['buildings'][0]['porches_detail'][-1]['stairs'][0]['at'], [8, 0])
        for value in (None, {}, {'id': 42, 'stairs': [dict(at=[8, 0])]}, bad[-1]):
            notes = []
            stairs.normalize(copy.deepcopy(value), None, model['buildings'][0], notes)
            self.assertFalse(any('lost' in n.lower() for n in notes))
        fallback = dict(id='missing-room', level='L1', polygon=[[0, 0], [16, 0], [16, 8], [0, 8]],
                        stairs=[dict(at=[8, -3])])
        notes = []
        stairs.normalize(fallback, None, model['buildings'][0], notes)
        self.assertTrue(any('lost' in n.lower() for n in notes))

    def test_default_add_uses_longest_free_span(self):
        first, _ = ops.apply(house(), command('add'))
        second, _ = ops.apply(first, command('add'))
        self.assertEqual([s['at'] for s in detail(second)['stairs']], [[8, 0], [16, 4]])
        self.assertEqual([s['width_ft'] for s in detail(second)['stairs']], [4, 4])
        # With only the bottom side open, fill both free intervals and then refuse.
        model = house()
        for edge in (1, 3): model['buildings'][0]['walls'][edge]['kind'] = 'solid'
        for width, at, fitted in ((4, [8, 0], 4), (40, [3, 0], 6), (40, [13, 0], 6)):
            model, _ = ops.apply(model, command('add', width_ft=width))
            self.assertEqual(detail(model)['stairs'][-1]['at'], at)
            self.assertEqual(detail(model)['stairs'][-1]['width_ft'], fitted)
        saved = copy.deepcopy(model)
        with self.assertRaisesRegex(ops.Refused, '^Those stairs overlap other stairs on this porch\\.$'):
            ops.apply(model, command('add'))
        self.assertEqual(model, saved)
        # A remaining gap under 2 ft is also too narrow.
        detail(model)['stairs'] = [dict(at=[8, 0], width_ft=13)]
        with self.assertRaisesRegex(ops.Refused, '^Those stairs overlap other stairs on this porch\\.$'):
            ops.apply(model, command('add'))
        # Exactly 2 ft fits, including a requested width clamped to that gap.
        detail(model)['stairs'] = [dict(at=[8, 0], width_ft=12)]
        fitted, _ = ops.apply(model, command('add', width_ft=40))
        self.assertEqual(detail(fitted)['stairs'][-1]['at'], [1, 0])
        self.assertEqual(detail(fitted)['stairs'][-1]['width_ft'], 2)

    def test_add_null_at_means_absent(self):
        for model in (house(), ops.apply(house(), command('add'))[0]):
            absent, _ = ops.apply(model, command('add'))
            explicit_null, _ = ops.apply(model, command('add', at=None))
            self.assertEqual(explicit_null, absent)
        first, _ = ops.apply(house(), command('add'))
        with self.assertRaisesRegex(ops.Refused, '^Choose a finite stair position\\.$'):
            ops.apply(first, command('update', stair='pstair:patio:0', at=None))

    def test_stair_ids_unique_across_building(self):
        for record, ref in ((dict(id='pstair:shared', at=[8, 0]), 'pstair:shared'),
                            (dict(at=[8, 0]), 'pstair:other-patio:0')):
            model = house()
            other = copy.deepcopy(detail(model)); other.update(id='other-patio', stairs=[record])
            model['buildings'][0]['porches_detail'].append(other)
            saved = copy.deepcopy(model)
            with self.subTest(ref=ref), self.assertRaisesRegex(ops.Refused, '^That stair id is already in use\\.$'):
                ops.apply(model, command('add', id=ref))
            self.assertEqual(model, saved)

    def test_minted_id_skips_other_porches(self):
        model = house()
        other = copy.deepcopy(detail(model))
        other.update(id='other-patio', stairs=[dict(id='pstair:patio:0', at=[8, 0])])
        model['buildings'][0]['porches_detail'].append(other)
        saved = copy.deepcopy(model)
        after, words = ops.apply(model, command('add'))
        self.assertEqual(words, 'Added the stairs.')
        self.assertEqual(detail(after)['stairs'][0]['id'], 'pstair:patio:1')
        self.assertEqual(model, saved)

    def test_batch_add_then_update_uses_minted_id(self):
        model = house()
        other = copy.deepcopy(detail(model))
        other.update(id='other-patio', stairs=[dict(id='pstair:patio:0', at=[8, 0])])
        model['buildings'][0]['porches_detail'].append(other)
        after, _ = ops.apply(model, dict(op='batch', ops=[command('add'), command('update', stair='pstair:patio:1', width_ft=5)]))
        self.assertEqual([(s['id'], s['width_ft']) for s in detail(after)['stairs']], [('pstair:patio:1', 5)])
        after, _ = ops.apply(house(), dict(op='batch', ops=[command('add', id=None), command('update', stair='pstair:patio:0', width_ft=5)]))
        self.assertEqual([(s['id'], s['width_ft']) for s in detail(after)['stairs']], [('pstair:patio:0', 5)])

    def test_empty_id_refused(self):
        with self.assertRaises(ops.Refused):
            ops.apply(house(), command('add', id=''))

    def test_detail_only_bad_polygon_refused(self):
        model = house()
        model['buildings'][0]['porches_detail'].append(
            dict(id='missing-room', level='L1', polygon=[0, 'bad', None], stairs=[]))
        saved = copy.deepcopy(model)
        with self.assertRaisesRegex(ops.Refused, r'^That porch is missing\.$'):
            ops.apply(model, {**command('add'), 'porch': 'missing-room'})
        self.assertEqual(model, saved)

    def test_add_null_id_means_absent(self):
        for model in (house(), ops.apply(house(), command('add'))[0]):
            absent, _ = ops.apply(model, command('add'))
            explicit_null, _ = ops.apply(model, command('add', id=None))
            self.assertEqual(explicit_null, absent)

    def test_js_default_add_parity(self):
        cases = []
        def add(model, operation, refused=False, missing=False):
            # The preview receives the normalized read model, including legacy stair defaults.
            model, _ = twin_model.normalize(model)
            saved = copy.deepcopy(model)
            if refused:
                with self.assertRaises(ops.Refused) as caught: ops.apply(model, operation)
                if missing: self.assertEqual(str(caught.exception), 'That porch is missing.')
                expected = None
            else:
                after, _ = ops.apply(model, operation)
                expected = detail(after)['stairs']
            self.assertEqual(model, saved)
            cases.append(dict(plan=bridge.flatten(model), op=operation, stairs=expected, missing=missing))
            return model if refused else after
        model = add(house(), command('add', at=None))
        model = add(model, command('add'))
        add(model, command('add', at=None))
        model = house()
        for edge in (1, 3): model['buildings'][0]['walls'][edge]['kind'] = 'solid'
        for width in (4, 40, 40): model = add(model, command('add', width_ft=width))
        add(model, command('add'), refused=True)
        detail(model)['stairs'] = [dict(at=[8, 0], width_ft=13)]
        add(model, command('add'), refused=True)
        detail(model)['stairs'] = [dict(at=[8, 0], width_ft=12)]
        add(model, command('add', width_ft=40))
        for record, ref in ((dict(id='pstair:shared', at=[8, 0]), 'pstair:shared'),
                            (dict(at=[8, 0]), 'pstair:other-patio:0')):
            model = house()
            other = copy.deepcopy(detail(model)); other.update(id='other-patio', stairs=[record])
            model['buildings'][0]['porches_detail'].append(other)
            add(model, command('add', id=ref), refused=True)
        model = house()
        other = copy.deepcopy(detail(model))
        other.update(id='other-patio', stairs=[dict(id='pstair:patio:0', at=[8, 0])])
        model['buildings'][0]['porches_detail'].append(other)
        after = add(model, command('add'))
        self.assertEqual(detail(after)['stairs'][0]['id'], 'pstair:patio:1')
        model = house()
        model['buildings'][0]['porches_detail'].append(
            dict(id='missing-room', level='L1', polygon=[0, 'bad', None], stairs=[]))
        add(model, {**command('add'), 'porch': 'missing-room'}, refused=True, missing=True)
        add(house(), command('add', id=None))
        model = partial_house()
        detail(model)['stairs'] = [dict(at=[16, 4], width_ft=8), dict(at=[8, 8], width_ft=16), dict(at=[0, 4], width_ft=8)]
        after = add(model, command('add', at=None))
        self.assertEqual(detail(after)['stairs'][-1]['at'], [13, 0])
        self.assertEqual(detail(after)['stairs'][-1]['width_ft'], 4)
        model = partial_house(4)
        detail(model)['stairs'] = [dict(at=[16, 4], width_ft=8), dict(at=[8, 8], width_ft=16), dict(at=[0, 4], width_ft=8)]
        after = add(model, command('add', at=None))
        self.assertEqual(detail(after)['stairs'][-1]['at'], [8, 0])
        add(partial_house(), command('add', at=[5, 0]), refused=True)
        add(partial_house(), command('add', at=[15, 0], width_ft=4))
        self.assertEqual(run(r'''
const {applyLocal} = await import(file('static/twin/editor/local_ops.js'));
for(const c of config.cases) {
  const before=structuredClone(c.plan);
  if(c.missing) {
    assert.throws(()=>applyLocal(c.plan,c.op),{name:'LocalMissing',message:'That porch is missing.'});
    assert.deepEqual(c.plan,before); continue;
  }
  const result=applyLocal(c.plan,c.op);
  assert.deepEqual(c.plan,before);
  if(c.stairs === null) { assert.equal(result,null); continue; }
  assert.ok(result,JSON.stringify(c.op));
  for(const name of ['porches','porches_detail']) assert.deepEqual(result.plan.buildings[0][name][0].stairs,c.stairs);
}
console.log(`  ok ${config.cases.length} Python/JS default stair and id cases`);
assert.deepEqual(domErrors, []); assert.deepEqual(escaped, []);
''', dict(cases=cases), timeout=45), 0)

    def test_default_and_projection(self):
        before = house(); saved = copy.deepcopy(before)
        after, words = ops.apply(before, command('add'))
        self.assertEqual(words, 'Added the stairs.')
        self.assertEqual(detail(after)['stairs'], [dict(id='pstair:patio:0', at=[8, 0], width_ft=4, riser_in=7, tread_in=11, treads=True)])
        self.assertEqual(before, saved)
        projected, _ = ops.apply(before, command('add', at=[5, -.5]))
        self.assertEqual(detail(projected)['stairs'][0]['at'], [5, 0])

    def test_open_side_and_overlap_refusals(self):
        for at in ([8, 8], [8, -3]):
            with self.subTest(at=at), self.assertRaisesRegex(ops.Refused, '^Put the stairs on an open side of the porch\\.$'):
                ops.apply(house(), command('add', at=at))
        first, _ = ops.apply(house(), command('add', at=[4, 0]))
        with self.assertRaisesRegex(ops.Refused, '^Those stairs overlap other stairs on this porch\\.$'):
            ops.apply(first, command('add', at=[6, 0]))
        second, _ = ops.apply(first, command('add', at=[8, 0]))
        self.assertEqual(len(detail(second)['stairs']), 2)
        with self.assertRaises(ops.Refused):
            ops.apply(second, command('update', stair='pstair:patio:1', at=[5, 0]))

    def test_update_delete_and_no_room_derivation(self):
        first, _ = ops.apply(house(), command('add'))
        fields = dict(width_ft=6, riser_in=6, tread_in=12, treads=False,
                      rail=dict(style='cable', height_in=42, materials={'rail': {'id': 'painted_trim'}}),
                      materials={'tread': {'id': 'wood_floor'}, 'riser': None})
        with patch.object(twin_model, 'derive', wraps=twin_model.derive) as derive:
            changed, words = ops.apply(first, command('update', stair='pstair:patio:0', **fields))
            removed, removed_words = ops.apply(changed, command('delete', stair='pstair:patio:0'))
            derive.assert_not_called()
        self.assertEqual(words, 'Changed the stairs.')
        expected = {**fields, 'materials': {'tread': {'id': 'wood_floor'}}}
        for key, value in expected.items():
            self.assertEqual(detail(changed)['stairs'][0][key], value)
        self.assertEqual(removed_words, 'Removed the stairs.')
        self.assertEqual(detail(removed)['stairs'], [])
        cleared, _ = ops.apply(changed, command('update', stair='pstair:patio:0', rail=None, materials={}))
        self.assertNotIn('rail', detail(cleared)['stairs'][0])
        self.assertNotIn('materials', detail(cleared)['stairs'][0])

    def test_invalid_fields_atomic(self):
        first, _ = ops.apply(house(), command('add'))
        for values in [dict(width_ft=v) for v in (1, 41, True, float('inf'))] + [
            dict(riser_in=v) for v in (3, 9)] + [dict(tread_in=v) for v in (8, 25)] + [
            dict(treads=1), dict(at=[True, 0]), dict(at=[0]), dict(rail={'style': 'bad'}),
            dict(rail={'style': 'pickets', 'height_in': 23}), dict(rail={'style': 'panel', 'height_in': 49}),
            dict(materials={'bad': None}), dict(materials={'riser': 42}),
            dict(rail={'style': 'cable', 'materials': {'bad': None}})]:
            saved = copy.deepcopy(first)
            with self.subTest(values=values), self.assertRaises(ops.Refused):
                ops.apply(first, command('update', stair='pstair:patio:0', **values))
            self.assertEqual(first, saved)
        with self.assertRaisesRegex(ops.Refused, '^Choose a stair rise from 4 to 8 in\\.$'):
            ops.apply(first, command('update', stair='pstair:patio:0', riser_in=9))

    def test_missing_and_unsettled(self):
        for state in ('ghost', 'proposal'):
            for key in ('rooms', 'porches_detail'):
                model = house(); model['buildings'][0][key][0]['state'] = state
                with self.assertRaisesRegex(ops.Refused, '^Choose a settled porch; ghost and proposal porches cannot edit stairs\\.$'):
                    ops.apply(model, command('add'))
                with self.assertRaises(ops.BatchRefused):
                    ops.apply(model, dict(op='batch', ops=[command('add'), command('add', at=[3, 0])]))
        for kw, text in [({'building': 'absent'}, 'That building is missing.'),
                         ({'porch': 'absent'}, 'That porch is missing.')]:
            with self.assertRaises(ops.Refused) as caught: ops.apply(house(), {**command('add'), **kw})
            self.assertEqual(str(caught.exception), text)
        with self.assertRaisesRegex(ops.Refused, '^That stair is missing\\.$'):
            ops.apply(house(), command('delete', stair='absent'))

    def test_normalize_and_lost(self):
        model = house(); p = detail(model)
        p['stairs'] = [dict(at=[8, 0]), dict(at=[8, 0], riser_in=0), dict(at=[8, -3]), None]
        normalized, notes = twin_model.normalize(model)
        self.assertEqual(len(detail(normalized)['stairs']), 2)
        self.assertTrue(any('Dropped porch stair 1' in n for n in notes))
        self.assertTrue(any('Dropped porch stair 3' in n for n in notes))
        self.assertTrue(any('lost' in n.lower() for n in notes))
        b = normalized['buildings'][0]
        self.assertIsNone(stairs.porch_stair_frame(b, b['rooms'][0], detail(normalized)['stairs'][1]))

    def test_ids_and_batches(self):
        model = house(); detail(model)['stairs'] = [dict(at=[3, 0]), dict(at=[9, 0])]
        batch = dict(op='batch', ops=[command('delete', stair='pstair:patio:0'), command('update', stair='pstair:patio:1', treads=False)])
        after, _ = ops.apply(model, batch)
        self.assertEqual(detail(after)['stairs'][0]['id'], 'pstair:patio:1')
        after, _ = ops.apply(after, command('add', at=[3, 0]))
        self.assertEqual(len({s['id'] for s in detail(after)['stairs']}), 2)
        added, _ = ops.apply(house(), dict(op='batch', ops=[command('add'), command('update', stair='pstair:patio:0', width_ft=5)]))
        self.assertEqual(detail(added)['stairs'][0]['width_ft'], 5)
        for members in ([dict(op='delete', building='pool-cottage', id='patio'), command('delete', stair='pstair:patio:1')],
                        [command('delete', stair='pstair:patio:1'), dict(op='delete', building='pool-cottage', id='patio')]):
            deleted, _ = ops.apply(model, dict(op='batch', ops=members))
            self.assertEqual(deleted['buildings'][0]['porches_detail'], [])

    def test_side_and_corner_follow(self):
        model, _ = ops.apply(house(), command('add'))
        moved, _ = ops.apply(model, dict(op='move_joints', building='pool-cottage', joints=[dict(joint='j0', to=[0, -3]), dict(joint='j1', to=[16, -3])]))
        self.assertEqual(detail(moved)['stairs'][0]['at'], [8, -3])
        self.assertEqual([c['at'] for c in detail(moved)['columns']], [[1, -2], [15, -2]])
        corner, _ = ops.apply(model, dict(op='move_joint', building='pool-cottage', joint='j0', to=[0, -2]))
        self.assertEqual(detail(corner)['stairs'][0]['at'], [8, -1])
        self.assertEqual([c['at'] for c in detail(corner)['columns']], [[1, -.875], [15, .875]])

    def test_empty_detail_bounds_and_closed_porch(self):
        model = house(); model['buildings'][0]['porches_detail'] = []
        added, _ = ops.apply(model, command('add'))
        self.assertEqual(detail(added)['stairs'][0]['at'], [8, 0])
        for actor in ('person', 'agent'):
            for fields in (dict(width_ft=2, riser_in=4, tread_in=9, rail={'style': 'pickets', 'height_in': 24}),
                           dict(width_ft=40, riser_in=8, tread_in=24, rail={'style': 'panel', 'height_in': 48})):
                result, _ = ops.apply(house(), command('add', at=[8, 0], **fields), actor)
                self.assertEqual(detail(result)['stairs'][0]['width_ft'], fields['width_ft'])
                self.assertTrue(detail(result)['src']['person'])
        closed = house()
        for wall in closed['buildings'][0]['walls']: wall.update(kind='solid', thickness=.5)
        with self.assertRaisesRegex(ops.Refused, '^Put the stairs on an open side of the porch\\.$'):
            ops.apply(closed, command('add'))

    def test_other_side_and_corner_point_follow(self):
        model, _ = ops.apply(house(), command('add', at=[16, 4]))
        detail(model)['stairs'].append(dict(at=[16, .5], width_ft=2))
        moved, _ = ops.apply(model, dict(op='move_joints', building='pool-cottage', joints=[dict(joint='j0', to=[0, -3]), dict(joint='j1', to=[16, -3])]))
        self.assertEqual([s['at'] for s in detail(moved)['stairs']], [[16, 4], [16, -2.5]])

    def test_route_and_each_op_undo(self):
        from test_twin_house_save_stable import MemoryHouse, TestClient, main
        from test_twin_model_ops_more import _people
        from services import twin_store
        original = house()
        headers = _people()['parent']
        with MemoryHouse(original, persist=True):
            client = TestClient(main.app)
            operations = [command('add'), command('update', stair='pstair:patio:0', width_ft=5), command('delete', stair='pstair:patio:0')]
            for operation in operations:
                before = copy.deepcopy(twin_store.current_model()); count = len(twin_store.rounds())
                prior_id = twin_store._state()['current']
                response = client.post('/api/house/editor/op', headers=headers, json={'op': operation})
                self.assertEqual(response.status_code, 200, response.text)
                after = copy.deepcopy(twin_store.current_model())
                self.assertEqual(len(twin_store.rounds()) - count, 1)
                twin_store.revert(prior_id)
                self.assertEqual(twin_store.current_model(), before)
                twin_store.revert(response.json()['round'])
                self.assertEqual(twin_store.current_model(), after)
            for fields in (dict(width_ft=1), dict(width_ft=41), dict(riser_in=3), dict(riser_in=9),
                           dict(tread_in=8), dict(tread_in=25), dict(treads=1),
                           dict(rail={'style': 'panel', 'height_in': 23}), dict(rail={'style': 'panel', 'height_in': 49})):
                before = copy.deepcopy(twin_store.current_model()); count = len(twin_store.rounds())
                response = client.post('/api/house/editor/op', headers=headers, json={'op': command('add', **fields)})
                self.assertEqual(response.status_code, 400, response.text)
                self.assertEqual(twin_store.current_model(), before)
                self.assertEqual(len(twin_store.rounds()), count)
            before = copy.deepcopy(twin_store.current_model()); prior_id = twin_store.current_id()
            count = len(twin_store.rounds())
            response = client.post('/api/house/editor/op', headers=headers, json={'op': dict(op='batch', ops=[command('add'), command('update', stair='pstair:patio:0', width_ft=5)])})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(len(twin_store.rounds()) - count, 1)
            twin_store.revert(prior_id)
            self.assertEqual(twin_store.current_model(), before)

    def test_agent_ops(self):
        from test_twin_house_save_stable import MemoryHouse
        from services import agent_tools_v2 as agent, twin_store
        for kind in stairs.OPS: self.assertIn(kind, ops.MORE_OPS)
        with MemoryHouse(house(), persist=True):
            result = agent.handle_house_design(dict(action='edit', edit=command('add')), {'id': 'tester', 'role': 'parent'})
            self.assertEqual(result['status'], 'ok', result)
            self.assertEqual(len(detail(twin_store.current_model())['stairs']), 1)

    def test_js_frames_preview_and_follow(self):
        fixtures = []
        model = house(); b = bridge.flatten(model)['buildings'][0]; room = b['rooms'][0]
        for at, width in [([8, -.5], 4), ([16, 3], 30), ([.5, 0], 4)]:
            stair = dict(at=at, width_ft=width)
            fixtures.append(dict(building=b, room=room, stair=stair, frame=stairs.porch_stair_frame(model['buildings'][0], model['buildings'][0]['rooms'][0], stair)))
        cases = []
        sequence = [command('add'), command('update', stair='pstair:patio:0', width_ft=5, riser_in=6, tread_in=12, treads=False,
                                           rail={'style': 'cable'}, materials={'tread': {'id': 'wood_floor'}, 'riser': None}),
                    dict(op='move_joints', building='pool-cottage', joints=[dict(joint='j0', to=[0, -3]), dict(joint='j1', to=[16, -3])]),
                    dict(op='move_joint', building='pool-cottage', joint='j0', to=[0, -5]),
                    command('delete', stair='pstair:patio:0')]
        for op in sequence:
            after, _ = ops.apply(model, op)
            cases.append(dict(plan=bridge.flatten(model), op=op, stairs=detail(after)['stairs'], columns=detail(after)['columns']))
            model = after
        self.assertEqual(run(r'''
const stair = await import(file('static/twin/porch_stairs.js'));
const {applyLocal} = await import(file('static/twin/editor/local_ops.js'));
function near(a,b) {
  if(typeof a==='number') assert.ok(Math.abs(a-b)<=1e-9, `${a} != ${b}`);
  else if(a && typeof a==='object') { assert.deepEqual(Object.keys(a),Object.keys(b)); for(const k of Object.keys(a))near(a[k],b[k]); }
  else assert.equal(a,b);
}
for(const f of config.fixtures) near(stair.porchStairFrame(f.building,f.room,f.stair),f.frame);
for(const c of config.cases) {
  const before=structuredClone(c.plan), result=applyLocal(c.plan,c.op);
  assert.ok(result, JSON.stringify(c.op)); assert.deepEqual(c.plan,before);
  for(const name of ['porches','porches_detail']) {
    const p=result.plan.buildings[0][name][0];
    near(p.stairs,c.stairs); near(p.columns,c.columns);
  }
}
console.log('  ok 3 Python/JS frames and 5 server/local edits');
assert.deepEqual(domErrors, []); assert.deepEqual(escaped, []);
''', dict(fixtures=fixtures, cases=cases), timeout=45), 0)


if __name__ == '__main__': unittest.main()
