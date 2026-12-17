"""Fireplace edits exercise the public operation, history and local-preview paths."""
import copy
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
os.environ.pop('HA_BASE_URL', None)
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from test_twin_porch_stairs_ops import house, detail, command as stair_command
from test_twin_porch_doors_ops import command as door_command
from services import twin_model, twin_model_ops as ops, twin_porch_fireplaces as fires, twin_model_bridge as bridge
from twin_live_node_rig import run


def command(kind, **kw):
    return dict(op=kind+'_porch_fireplace', building='pool-cottage', porch='patio', **kw)


class Fireplaces(unittest.TestCase):
    def test_band_and_full_mantel_ops(self):
        model=house(); cases=[]
        for operation in [command('add', band_in=4, mantel={'style':'full'}),
                          command('update', fireplace='pfire:patio:0', band_in=8, mantel={'style':'full'}),
                          command('update', fireplace='pfire:patio:0', band_in=0, mantel={'style':'shelf'})]:
            after,_=ops.apply(model,operation); record=detail(after)['fireplaces'][0]
            self.assertEqual(record.get('band_in',0),operation['band_in'])
            self.assertEqual(record['mantel'],{} if operation['band_in']==0 else {'style':'full'})
            cases.append(dict(plan=bridge.flatten(model),op=operation,expected=record)); model=after
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of config.cases){const r=applyLocal(c.plan,c.op);assert.ok(r);for(const key of ['porches','porches_detail'])assert.deepEqual(r.plan.buildings[0][key][0].fireplaces,[c.expected]);}
""",dict(cases=cases)),0)

    def test_outside_material_round_trip_and_preview(self):
        model = house(); cases = []
        ref = {'id': 'siding', 'color': '#aabbcc', 'uv': {'u': .25, 'v': .5, 'rot': 90}}
        for operation in [command('add', materials={'outside': ref}),
                          command('update', fireplace='pfire:patio:0', materials={'outside': {'id': 'porch_brick'}}),
                          command('update', fireplace='pfire:patio:0', materials={'outside': None})]:
            after, _ = ops.apply(model, operation)
            expected = detail(after)['fireplaces']
            self.assertEqual(expected[0].get('materials', {}).get('outside'), operation['materials']['outside'])
            normalized, _ = twin_model.normalize(after)
            self.assertEqual(detail(normalized)['fireplaces'], expected)
            cases.append(dict(plan=bridge.flatten(model), op=operation, expected=expected))
            model = after
        for kind in ('add', 'update'):
            with self.assertRaises(ops.Refused):
                ops.apply(model, command(kind, **({'fireplace': 'pfire:patio:0'} if kind == 'update' else {}),
                                         materials={'unknown': ref}))
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of config.cases){const r=applyLocal(c.plan,c.op);assert.ok(r);for(const list of ['porches','porches_detail'])assert.deepEqual(r.plan.buildings[0][list][0].fireplaces,c.expected);}
const plan=config.cases[1].plan,saved=structuredClone(plan);
assert.equal(applyLocal(plan,{...config.cases[1].op,materials:{unknown:{id:'siding'}}}),null);
assert.deepEqual(plan,saved,'unknown slots remain refused without mutating the preview plan');
""", dict(cases=cases)), 0)

    def test_mint_replaces_missing_and_empty_ids_and_preserves_explicit_ids(self):
        porch = dict(id='patio', fireplaces=[dict(at=[3, 0]), dict(id=None, at=[6, 0]),
                     dict(id='', at=[9, 0]), dict(id='pfire:kept', at=[12, 0])])
        fires.mint_fireplaces(porch)
        self.assertEqual([fp['id'] for fp in porch['fireplaces']],
                         ['pfire:patio:0', 'pfire:patio:1', 'pfire:patio:2', 'pfire:kept'])

    def test_defaults_snap_edge_and_longest_gap(self):
        cases = []
        for fields, expected in [({}, [8, 0]), ({'edge': 1}, [16, 4]), ({'at': [6, -.5]}, [6, 0])]:
            before = house()
            after, words = ops.apply(before, command('add', **fields))
            self.assertEqual(detail(after)['fireplaces'], [dict(id='pfire:patio:0', at=expected)])
            self.assertNotIn('fireplaces', detail(before))
            self.assertEqual(words, 'Added the porch fireplace.')
            cases.append(dict(plan=bridge.flatten(before), op=command('add', **fields), expected=detail(after)['fireplaces']))
        model = house(); detail(model)['doors'] = [dict(at=[4, 0])]
        after, _ = ops.apply(model, command('add', edge=0))
        self.assertEqual(detail(after)['fireplaces'][0]['at'], [10.75, 0])
        cases.append(dict(plan=bridge.flatten(model), op=command('add', edge=0), expected=detail(after)['fireplaces']))
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of config.cases){const r=applyLocal(c.plan,c.op);assert.ok(r);assert.deepEqual(r.plan.buildings[0].porches[0].fireplaces,c.expected);}
""", dict(cases=cases)), 0)

    def test_atomic_refusals_and_cross_piece_overlap(self):
        for fields in [dict(at=[8, 8]), dict(edge=2), dict(edge=True), dict(width_ft=2),
                       dict(depth_ft=5), dict(surround_ft=21), dict(placement='roof'),
                       dict(fire={'switch': 'sensor.fire'}), dict(fire={'on': 1}), dict(id='bad')]:
            model = house(); saved = copy.deepcopy(model)
            with self.subTest(fields=fields), self.assertRaises(ops.Refused):
                ops.apply(model, command('add', **fields))
            self.assertEqual(model, saved)
        for state in ('ghost', 'proposal'):
            model = house(); detail(model)['state'] = state
            with self.assertRaisesRegex(ops.Refused, 'settled porch'):
                ops.apply(model, command('add'))
        for collection in ('doors', 'stairs', 'fireplaces'):
            model = house(); detail(model)[collection] = [dict(at=[8, 0])]
            with self.subTest(collection=collection), self.assertRaisesRegex(ops.Refused, 'overlap'):
                ops.apply(model, command('add', at=[8, 0]))
        model, _ = ops.apply(house(), command('add'))
        for make, key, ref in [(door_command, 'door', 'pdoor:patio:0'), (stair_command, 'stair', 'pstair:patio:0')]:
            with self.assertRaisesRegex(ops.Refused, 'overlap'):
                ops.apply(model, make('add', at=[8, 0]))
            other, _ = ops.apply(model, make('add', at=[16, 4]))
            ref = detail(other)['doors' if key == 'door' else 'stairs'][0]['id']
            with self.assertRaisesRegex(ops.Refused, 'overlap'):
                ops.apply(other, make('update', **{key: ref}, at=[8, 0]))
        with self.assertRaisesRegex(ops.Refused, 'missing'):
            ops.apply(model, command('delete', fireplace='absent'))

    def test_model_validation(self):
        for record in ({'kind': 'model'}, {'kind': 'firebox'}, {'kind': 'model', 'anchors': [{'kind': 'effect', 'effect': 'fire', 'at': [0, 0, 0]}]}):
            with patch('services.twin_model_records.get', return_value=record):
                if record == {'kind': 'model'}:
                    with self.assertRaisesRegex(ops.Refused, 'That model has no fire point'):
                        ops.apply(house(), command('add', model='demo'))
                else:
                    after, _ = ops.apply(house(), command('add', model='demo'))
                    self.assertEqual(detail(after)['fireplaces'][0]['model'], 'demo')

    def test_updates_delete_and_preview_parity(self):
        model = house(); cases = []
        for operation in [command('add'), command('update', fireplace='pfire:patio:0', width_ft=8, placement='bump_out', mantel={}, hearth={}),
                          command('update', fireplace='pfire:patio:0', fire={'on': True}, band_in=4, mantel={'style':'full'}),
                          command('update', fireplace='pfire:patio:0', fire={'on': True, 'switch': 'switch.demo'}),
                          command('update', fireplace='pfire:patio:0', fire={'on': False, 'switch': None}, model=None),
                          command('delete', fireplace='pfire:patio:0')]:
            after, _ = ops.apply(model, operation)
            cases.append(dict(plan=bridge.flatten(model), op=operation, expected=detail(after)['fireplaces']))
            model = after
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of config.cases){const saved=structuredClone(c.plan),r=applyLocal(c.plan,c.op);assert.ok(r);assert.deepEqual(c.plan,saved);for(const list of ['porches','porches_detail'])assert.deepEqual(r.plan.buildings[0][list][0].fireplaces,c.expected);}
""", dict(cases=cases)), 0)

    def test_batch_mints_and_normalize_keeps_lost(self):
        added, _ = ops.apply(house(), dict(op='batch', ops=[command('add'), command('update', fireplace='pfire:patio:0', fire={'on': True}, band_in=4, mantel={'style':'full'})]))
        self.assertEqual(detail(added)['fireplaces'][0]['fire'], {'on': True})
        model = house(); detail(model)['fireplaces'] = [dict(at=[3, 0], width_ft=3), dict(at=[12, 0], width_ft=3)]
        after, _ = ops.apply(model, dict(op='batch', ops=[command('delete', fireplace='pfire:patio:0'), command('update', fireplace='pfire:patio:1', fire={'on': True})]))
        self.assertEqual(detail(after)['fireplaces'][0]['id'], 'pfire:patio:1')
        detail(model)['fireplaces'] = [None, dict(at=[8, 0], width_ft=13), dict(at=[8, -5])]
        after, notes = twin_model.normalize(model)
        self.assertEqual(detail(after)['fireplaces'], [dict(at=[8, -5])])
        self.assertTrue(any('lost' in n for n in notes))
        for value in (None, 4, {}):
            p = dict(id='patio', fireplaces=value); notes = []
            fires.normalize(p, None, model['buildings'][0], notes)
            self.assertEqual(p['fireplaces'], []); self.assertTrue(notes)
        p = dict(id='patio', fireplaces=[dict(id='pfire:duplicate', at=[8, 0]), dict(id='pfire:duplicate', at=[8, 0])]); notes = []
        fires.normalize(p, model['buildings'][0]['rooms'][0], model['buildings'][0], notes)
        self.assertEqual(len(p['fireplaces']), 1); self.assertTrue(any('duplicate' in n for n in notes))

    def test_route_undo_and_argyle(self):
        from test_twin_house_save_stable import MemoryHouse, TestClient, main
        from test_twin_model_ops_more import _people
        from services import twin_store, agent_tools_v2 as agent
        with MemoryHouse(house(), persist=True):
            client = TestClient(main.app)
            for operation in [command('add'), command('update', fireplace='pfire:patio:0', fire={'on': True}, band_in=4, mantel={'style':'full'}), command('delete', fireplace='pfire:patio:0')]:
                before = copy.deepcopy(twin_store.current_model()); prior = twin_store.current_id()
                response = client.post('/api/house/editor/op', headers=_people()['parent'], json={'op': operation})
                self.assertEqual(response.status_code, 200, response.text)
                after = copy.deepcopy(twin_store.current_model())
                twin_store.revert(prior); self.assertEqual(twin_store.current_model(), before)
                twin_store.revert(response.json()['round']); self.assertEqual(twin_store.current_model(), after)
            result = agent.handle_house_design(dict(action='edit', edit=command('add')), {'id': 'tester', 'role': 'parent'})
            self.assertEqual(result['status'], 'ok', result)


if __name__ == '__main__': unittest.main()
