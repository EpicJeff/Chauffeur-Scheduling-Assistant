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


def detail(model):
    return model['buildings'][0]['porches_detail'][0]


class Stairs(unittest.TestCase):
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
                result, _ = ops.apply(house(), command('add', **fields), actor)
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
