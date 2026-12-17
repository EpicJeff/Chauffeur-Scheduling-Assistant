"""Exercise room fireplace edits through the server and local-preview entry points."""
import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
os.environ.pop('HA_BASE_URL', None)
os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_room_fireplaces_')
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from test_twin_room_fireplaces_contract import building, fp
from services import twin_model, twin_model_ops as ops, twin_model_bridge as bridge
from twin_live_node_rig import run


def house():
    return twin_model.normalize(dict(schema=twin_model.SCHEMA,units='ft',site={},buildings=[building()]))[0]


def command(kind, **fields):
    return dict(op=kind+'_fireplace',building='demo',**fields)


class RoomFireplaces(unittest.TestCase):
    def test_band_and_full_mantel_ops(self):
        model = house(); cases = []
        for operation in [command('add', wall='east', band_in=4, mantel={'style':'full'}),
                          command('update', fireplace='fire:0', band_in=8, mantel={'style':'full'}),
                          command('update', fireplace='fire:0', band_in=0, mantel={'style':'shelf'})]:
            after, _ = ops.apply(model, operation)
            record = after['buildings'][0]['fireplaces'][0]
            self.assertEqual(record.get('band_in',0),operation['band_in'])
            self.assertEqual(record['mantel'], {} if operation['band_in']==0 else {'style':'full'})
            cases.append(dict(plan=bridge.flatten(model), op=operation, expected=record)); model=after
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of config.cases){const r=applyLocal(c.plan,c.op);assert.ok(r);assert.deepEqual(r.plan.buildings[0].fireplaces,[c.expected]);}
""", dict(cases=cases)),0)

    def test_split_carried_set_contains_only_real_hosts(self):
        from services import twin_model_hosts as hosts
        b = building()
        b['fireplaces'] = [dict(fp('east'), id='fire:0')]
        b['items'] = [dict(id='item', host=dict(wall='east', side='left', at=12, z=2))]
        before = hosts.snapshot(b)
        b['joints'].append(dict(id='split', level='ground', at=[20, 8]))
        wall = next(w for w in b['walls'] if w['id'] == 'east')
        wall['joints'] = ['j1', 'split']
        b['walls'].append(dict(wall, id='east~1', joints=['split', 'j2']))
        carried = hosts.carry_split(b, before)
        self.assertEqual(carried, {id(b['items'][0]['host'])})
        self.assertEqual(b['fireplaces'][0]['host']['wall'], 'east')

    def test_opposite_direction_merge_preserves_room_face(self):
        from services import twin_model_hosts as hosts
        model = house(); b = model['buildings'][0]
        b['joints'].append(dict(id='split', level='ground', at=[20, 8]))
        wall = next(w for w in b['walls'] if w['id'] == 'east')
        wall['joints'] = ['j1', 'split']
        b['walls'].append(dict(wall, id='east~1', joints=['j2', 'split']))
        model, _ = ops.apply(model, command('add', wall='east~1', side='right', at=4, width_ft=3))
        from services.twin_room_fireplaces import room_fireplace_frame
        old = room_fireplace_frame(bridge.flatten(model)['buildings'][0], model['buildings'][0]['fireplaces'][0])
        after, _ = ops.apply(model, dict(op='delete', building='demo', id='split'))
        fire = after['buildings'][0]['fireplaces'][0]
        self.assertEqual(fire['host']['side'], 'left')
        new = room_fireplace_frame(bridge.flatten(after)['buildings'][0], fire)
        self.assertEqual(new['face'], old['face'])
        self.assertEqual(new['room']['id'], old['room']['id'])

    def test_legacy_delete_uses_ops_and_keeps_absent_list_absent(self):
        from services import twin_edit
        model, _ = ops.apply(house(), command('add', wall='east'))
        with patch.object(ops, 'apply', wraps=ops.apply) as apply:
            twin_edit.apply_model(model, dict(op='delete', building='demo', piece='fire:0'))
        self.assertTrue(any(c.args[1].get('op') == 'delete_fireplace' for c in apply.call_args_list))
        model = house(); model['buildings'][0].pop('fireplaces', None)
        model['buildings'][0]['items'] = [dict(id='item:0', asset='box', rect=[2,2,4,4], level='ground', host=dict(floor='left', u=.5, v=.5))]
        after, _ = twin_edit.apply_model(model, dict(op='delete', building='demo', piece='item:0'))
        self.assertNotIn('fireplaces', after['buildings'][0])

    def test_delete_dispatch_and_legacy_delete(self):
        from services import twin_edit
        model, _ = ops.apply(house(), command('add', wall='east'))
        for operation in [command('delete', fireplace='fire:0'),
                          dict(op='delete', building='demo', piece='fire:0')]:
            with self.subTest(operation=operation):
                after, _ = twin_edit.apply_model(model, operation)
                self.assertEqual(after['buildings'][0]['fireplaces'], [])
        self.assertEqual(run(r"""
const {deleteOperation}=await import(file('static/twin/editor/piece_operations.js'));
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const model of [undefined,config.model]){
 const op=deleteOperation(config.plan,{kind:'room_fireplace',id:'fire:0',building:'demo'},model);
 assert.deepEqual(op,{op:'delete_fireplace',building:'demo',fireplace:'fire:0'});
 const result=applyLocal(config.plan,op);assert.ok(result);
 assert.deepEqual(result.plan.buildings[0].fireplaces,[]);
}
""", dict(plan=bridge.flatten(model), model=model)), 0)

    def test_null_host_and_side_defaults_match_local(self):
        cases = []
        for fields in [dict(side=None), dict(host=None), dict(host=None, side=None)]:
            with self.subTest(fields=fields):
                model = house(); operation = command('add', wall='east', **fields)
                after, _ = ops.apply(model, operation)
                record = after['buildings'][0]['fireplaces'][0]
                self.assertEqual(record['host'], dict(wall='east', side='left'))
                cases.append(dict(plan=bridge.flatten(model), op=operation, expected=record))
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of config.cases){const result=applyLocal(c.plan,c.op);assert.ok(result);assert.deepEqual(result.plan.buildings[0].fireplaces,[c.expected]);}
""", dict(cases=cases)), 0)

    def test_split_and_merge_carry_fireplaces(self):
        b = building(); b['walls'] = b['walls'][:4]; b['joints'] = b['joints'][:4]
        b['rooms'] = [dict(id='room', level='ground', joints=['j0','j1','j2','j3'])]
        model = twin_model.normalize(dict(schema=twin_model.SCHEMA, units='ft', site={}, buildings=[b]))[0]
        model, _ = ops.apply(model, command('add', wall='south', at=12))
        operation = dict(op='split_wall', building='demo', wall='south', at=8)
        split, _ = ops.apply(model, operation)
        record = split['buildings'][0]['fireplaces'][0]
        second = next(w for w in split['buildings'][0]['walls'] if w['id'].startswith('south~'))
        self.assertEqual(record['host'], dict(wall=second['id'], side='left'))
        self.assertEqual(record['at'], 4); self.assertEqual(record.get('state', 'settled'), 'settled')
        joint = next(j for j in split['buildings'][0]['joints'] if j['at'] == [8, 0])
        merged, _ = ops.apply(split, dict(op='delete', building='demo', id=joint['id']))
        record = merged['buildings'][0]['fireplaces'][0]
        self.assertEqual(record['host'], dict(wall='south', side='left'))
        self.assertEqual(record['at'], 12); self.assertEqual(record.get('state', 'settled'), 'settled')
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const saved=structuredClone(config.plan), result=applyLocal(config.plan,config.op);assert.ok(result);
assert.deepEqual(config.plan,saved);
const b=result.plan.buildings[0],second=b.walls.find(w=>w.id.startsWith('south~'));
assert.deepEqual(b.fireplaces[0].host,{wall:second.id,side:'left'});
assert.equal(b.fireplaces[0].at,4);assert.equal(b.fireplaces[0].state??'settled','settled');
""", dict(plan=bridge.flatten(model), op=operation)), 0)

    def test_batch_preflight_reuses_deleted_fireplace_id(self):
        from services import twin_room_fireplaces as fires
        model, _ = ops.apply(house(), command('add', wall='east'))
        members = [command('delete', fireplace='fire:0'), command('add', wall='east'),
                   command('update', fireplace='fire:0', fire={'on': True}, band_in=4, mantel={'style':'full'})]
        predicted = []
        original_next_id = fires.next_id
        def mint(detail):
            ref = original_next_id(detail)
            predicted.append(ref)
            return ref
        with patch.object(fires, 'next_id', side_effect=mint):
            ops._batch_preflight(model, members)
        self.assertEqual(predicted, ['fire:0'])
        result, _ = ops.apply(model, dict(op='batch', ops=members))
        self.assertEqual(result['buildings'][0]['fireplaces'][0]['id'], 'fire:0')
        self.assertTrue(result['buildings'][0]['fireplaces'][0]['fire']['on'])

    def test_plain_fireplace_labels(self):
        from services import twin_edit, twin_store, agent_tools_v2 as agent
        self.assertEqual(twin_edit._label('room_fireplace', fp()), 'a fireplace')
        model, _ = ops.apply(house(), command('add', wall='east'))
        with patch.object(twin_store, 'current', return_value=bridge.flatten(model)):
            result = agent.handle_house_design(dict(action='describe', building='demo', piece='fire:0'),
                                               {'id':'tester','role':'parent'})
        self.assertEqual(result['status'], 'ok', result)
        self.assertTrue(result['summary'].startswith('Fireplace in demo:'), result)

    def test_ops_and_local_parity(self):
        model = house(); cases = []
        for op in [command('add',wall='east'),
                   command('update',fireplace='fire:0',placement='flush',mantel={},fire={'on':True}),
                   command('update',fireplace='fire:0',host={'wall':'middle','side':'right'},placement='breast',at=8),
                   command('update',fireplace='fire:0',materials={'upper':{'id':'siding'}}),
                   command('delete',fireplace='fire:0')]:
            saved = copy.deepcopy(model); after, _ = ops.apply(model,op)
            self.assertEqual(model,saved)
            cases.append(dict(plan=bridge.flatten(model),op=op,expected=after['buildings'][0]['fireplaces']))
            model = after
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of config.cases){const saved=structuredClone(c.plan),r=applyLocal(c.plan,c.op);assert.ok(r,JSON.stringify(c.op));assert.deepEqual(c.plan,saved);assert.deepEqual(r.plan.buildings[0].fireplaces,c.expected);}
""",dict(cases=cases)),0)

    def test_refusals_and_models(self):
        for fields, words in [(dict(wall='absent'),'Choose a wall'),(dict(wall='east',side='right'),'inside a room'),
                              (dict(wall='middle',placement='flush'),'outside wall'),(dict(wall='east',at=0),'does not fit'),
                              (dict(wall='east',width_ft=13),'width'),(dict(wall='east',model='missing'),'no fire point')]:
            model=house(); saved=copy.deepcopy(model)
            with self.subTest(fields=fields), patch('services.twin_model_records.get',side_effect=KeyError), self.assertRaisesRegex(ops.Refused,words):
                ops.apply(model,command('add',**fields))
            self.assertEqual(model,saved)
        with patch('services.twin_model_records.get',return_value={'kind':'firebox'}):
            model,_=ops.apply(house(),command('add',wall='east',model='demo'))
        self.assertEqual(model['buildings'][0]['fireplaces'][0]['model'],'demo')
        model,_=ops.apply(house(),command('add',wall='east',at=8))
        for op in [command('add',wall='east',at=8),command('update',fireplace='fire:0',at=1)]:
            with self.assertRaises(ops.Refused): ops.apply(model,op)

    def test_normalize_ghost_recovery_and_wall_delete(self):
        model,_=ops.apply(house(),command('add',wall='east',at=8))
        wall=next(w for w in model['buildings'][0]['walls'] if w['id']=='east'); joint=next(j for j in model['buildings'][0]['joints'] if j['id']==wall['joints'][1])
        old=copy.deepcopy(joint['at']); joint['at']=[20,4]
        normalized,_=twin_model.normalize(model)
        self.assertEqual(normalized['buildings'][0]['fireplaces'][0]['state'],'ghost')
        joint['at']=old
        # Restore the ghost record to prove normalization owns recovery.
        model['buildings'][0]['fireplaces']=normalized['buildings'][0]['fireplaces']
        normalized,_=twin_model.normalize(model)
        self.assertEqual(normalized['buildings'][0]['fireplaces'][0]['state'],'settled')
        self.assertNotIn('why',normalized['buildings'][0]['fireplaces'][0])
        normalized['buildings'][0]['openings']=[dict(id='window',wall='east',at=3,width=2,sill=1,head=3,kind='window')]
        after,_=ops.apply(normalized,dict(op='delete',building='demo',id='east'))
        fire=after['buildings'][0]['fireplaces'][0]
        self.assertEqual(fire['state'],'ghost'); self.assertIn('wall',fire['why'])
        self.assertEqual(after['buildings'][0]['openings'][0]['state'],'ghost')

    def test_cap_ids_and_batch(self):
        model=house(); model['buildings'][0]['fireplaces']=[dict(fp(),id=f'fire:{i}') for i in range(40)]
        after,_=ops.apply(model,command('add',wall='east'))
        self.assertEqual(len(after['buildings'][0]['fireplaces']),41)
        normalized,_=twin_model.normalize(after)
        self.assertEqual(len(normalized['buildings'][0]['fireplaces']),41)
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const after=applyLocal(config.plan,config.op);assert.ok(after);assert.equal(after.plan.buildings[0].fireplaces.length,41);
""",dict(plan=bridge.flatten(model),op=command('add',wall='east'))),0)
        model,_=ops.apply(house(),dict(op='batch',ops=[command('add',wall='east',at=5,width_ft=3),
                            command('update',fireplace='fire:0',fire={'on':True},band_in=4,mantel={'style':'full'}),command('add',wall='east',at=12,width_ft=3)]))
        model,_=ops.apply(model,command('delete',fireplace='fire:0'))
        model,_=ops.apply(model,command('add',wall='east',at=5,width_ft=3))
        refs=[f['id'] for f in model['buildings'][0]['fireplaces']]
        self.assertEqual(len(refs),len(set(refs))); self.assertIn('fire:1',refs)
        self.assertTrue(ops.preserves_room_geometry(command('update',fireplace='fire:1',fire={'on':True})))
        self.assertEqual(ops.normalization_buildings(command('add',wall='east'),model),{'demo'})

    def test_wall_move_ops_and_reassembly(self):
        model,_=ops.apply(house(),command('add',wall='east',at=13,width_ft=3))
        for to, state in [([20,8],'ghost'),([20,16],'settled')]:
            model,_=ops.apply(model,dict(op='move_joint',building='demo',joint='j2',to=to))
            self.assertEqual(model['buildings'][0]['fireplaces'][0].get('state'),state)
        rebuilt,_=bridge.assemble(bridge.flatten(model),previous=model)
        self.assertEqual(rebuilt['buildings'][0]['fireplaces'],model['buildings'][0]['fireplaces'])
        after,_=ops.apply(model,dict(op='delete',building='demo',id='fire:0'))
        self.assertEqual(after['buildings'][0]['fireplaces'],[])

    def test_invalid_stored_records_and_atomic_batch(self):
        model=house()
        model['buildings'][0]['fireplaces']=[dict(fp('east'),id='fire:0'),dict(fp(),id='fire:1',host=['bad'])]
        normalized,_=twin_model.normalize(model)
        self.assertEqual(normalized['buildings'][0]['fireplaces'][1]['state'],'ghost')
        for op in [command('add',wall='east',id={}),command('update',fireplace={}),dict(op='add_fireplace',wall='east')]:
            with self.subTest(op=op),self.assertRaises(ops.Refused):
                ops.apply(house(),dict(op='batch',ops=[op,command('add',wall='east')]))
        model=house(); saved=copy.deepcopy(model)
        with self.assertRaises(ops.Refused):
            ops.apply(model,dict(op='batch',ops=[command('add',wall='east'),command('update',fireplace='fire:0',at=0)]))
        self.assertEqual(model,saved)

    def test_http_history_and_argyle(self):
        from test_twin_house_save_stable import MemoryHouse, TestClient, main
        from test_twin_model_ops_more import _people
        from services import twin_store, agent_tools_v2 as agent
        with MemoryHouse(house(),persist=True):
            client=TestClient(main.app)
            for operation in [command('add',wall='east'),command('update',fireplace='fire:0',fire={'on':True},band_in=4,mantel={'style':'full'}),command('delete',fireplace='fire:0')]:
                before=copy.deepcopy(twin_store.current_model()); prior=twin_store.current_id()
                response=client.post('/api/house/editor/op',headers=_people()['parent'],json={'op':operation})
                self.assertEqual(response.status_code,200,response.text)
                after=copy.deepcopy(twin_store.current_model())
                twin_store.revert(prior); self.assertEqual(twin_store.current_model(),before)
                twin_store.revert(response.json()['round']); self.assertEqual(twin_store.current_model(),after)
            result=agent.handle_house_design(dict(action='edit',edit=command('add',wall='east')),{'id':'tester','role':'parent'})
            self.assertEqual(result['status'],'ok',result)


if __name__ == '__main__': unittest.main()
