"""Porch door operations through the real edit API and local preview."""
import copy
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
os.environ.pop('HA_BASE_URL', None)
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from test_twin_porch_stairs_ops import house, detail, partial_house, command as stair_command
from services import twin_model, twin_model_ops as ops, twin_porch_doors as doors, twin_model_bridge as bridge
from twin_live_node_rig import run

def command(kind, **kw):
    return dict(op=kind+'_porch_door', building='pool-cottage', porch='patio', **kw)

class Doors(unittest.TestCase):
    def test_centred_defaults_keep_free_gaps_and_clamp_with_preview_parity(self):
        cases = []
        for collection, operation, opposite, position, expected in (
                ('doors', command('add', edge=0), 'stairs', 5, [11.25, 0]),
                ('stairs', stair_command('add'), 'doors', 6, [12, 0])):
            model = house()
            detail(model)[opposite] = [dict(at=[position, 0])]
            detail(model)[collection] = [dict(at=[position, 0])]
            model, _ = twin_model.normalize(model)
            after, _ = ops.apply(model, operation)
            self.assertEqual(detail(after)[collection][-1]['at'], expected)
            cases.append(dict(plan=bridge.flatten(model), op=operation, collection=collection,
                              expected=detail(after)[collection]))
        # Longest gap is on edge 0, but the first opposite piece is in its
        # narrower open span. The centred width must fit that span exactly.
        for collection, operation, opposite in (
                ('doors', command('add', edge=0, width_ft=6), 'stairs'),
                ('stairs', stair_command('add'), 'doors')):
            model = partial_house(0)
            b = model['buildings'][0]
            b['walls'][2]['kind'] = 'solid'
            b['joints'] += [dict(id='cover-start', level='L1', at=[10, 0]),
                            dict(id='cover-end', level='L1', at=[13.5, 0])]
            b['walls'][-1]['joints'] = ['cover-start', 'cover-end']
            detail(model)[opposite] = [dict(at=[14.75, 0])]
            model, _ = twin_model.normalize(model)
            after, _ = ops.apply(model, operation)
            self.assertEqual(detail(after)[collection][-1]['at'], [14.75, 0])
            self.assertEqual(detail(after)[collection][-1]['width_ft'], 2.5)
            cases.append(dict(plan=bridge.flatten(model), op=operation, collection=collection,
                              expected=detail(after)[collection]))
        # Nearby pieces leave enough room to centre only after reducing width.
        for collection, operation, opposite, expected_width in (
                ('doors', command('add',edge=0,width_ft=6), 'stairs', 3),
                ('stairs', stair_command('add'), 'doors', 2)):
            model = house()
            detail(model)[opposite] = [dict(at=[8, 0])]
            detail(model)[collection] = [dict(at=[5, 0])]
            model, _ = twin_model.normalize(model)
            after, _ = ops.apply(model, operation)
            self.assertEqual(detail(after)[collection][-1]['at'], [8, 0])
            self.assertEqual(detail(after)[collection][-1].get('width_ft',3), expected_width)
            cases.append(dict(plan=bridge.flatten(model),op=operation,collection=collection,
                              expected=detail(after)[collection]))
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {defaultSideStair}=await import(file('static/twin/porch_stairs.js'));
for(const c of config.cases){
 const result=applyLocal(c.plan,c.op);assert.ok(result);
 for(const list of ['porches','porches_detail'])assert.deepEqual(result.plan.buildings[0][list][0][c.collection],c.expected);
 if(c.collection==='stairs'){
  const b=c.plan.buildings[0], p=b.porches[0], placement=defaultSideStair(b,p,b.rooms[0],0);
  assert.deepEqual(placement.at,c.expected.at(-1).at);
  assert.equal(placement.width_ft,c.expected.at(-1).width_ft);
 }
}
""",dict(cases=cases)),0)

    def test_reshape_refuses_overlapping_doors_in_server_and_preview(self):
        model = house()
        detail(model)['doors'] = [dict(at=[3, 0],width_ft=6), dict(at=[9, 0],width_ft=6)]
        operation = dict(op='move_joints', building='pool-cottage', joints=[
            dict(joint='j1', to=[10, 0]), dict(joint='j2', to=[10, 8])])
        with self.assertRaisesRegex(ops.Refused, 'Those doors overlap another door on this porch'):
            ops.apply(model, operation)
        self.assertEqual(run(r"""
const {applyLocal,moveProblem}=await import(file('static/twin/editor/local_ops.js'));
assert.equal(applyLocal(config.plan,config.op),null);
const after=structuredClone(config.plan), b=after.buildings[0];
for(const j of b.joints)if(j.id==='j1'||j.id==='j2')j.at[0]=10;
b.rooms[0].polygon=[[0,0],[10,0],[10,8],[0,8]];
assert.equal(moveProblem(config.plan,after,b.id),'Those doors overlap another door on this porch.');
""",dict(plan=bridge.flatten(model),op=operation)),0)

    def test_stale_model_allows_slide_and_builtin_chair_is_refused(self):
        model = house()
        detail(model)['doors'] = [dict(at=[8, 0], model='retired-demo-door')]
        with patch('services.twin_model_records.get',side_effect=KeyError('retired')) as get:
            after, _ = ops.apply(model, command('update',door='pdoor:patio:0',at=[10, 0]))
            get.assert_not_called()
        self.assertEqual(detail(after)['doors'][0]['model'],'retired-demo-door')
        with patch('services.twin_model_records.get',return_value={'kind':'model'}):
            with self.assertRaisesRegex(ops.Refused, '^Choose a door model[.]$'):
                ops.apply(house(), command('add',model='mid_century_lounge_chair'))

    def test_add_update_delete_and_defaults(self):
        model=house(); saved=copy.deepcopy(model)
        added, words=ops.apply(model, command('add'))
        self.assertEqual(model,saved); self.assertEqual(words,'Added the porch door.')
        self.assertEqual(detail(added)['doors'],[dict(id='pdoor:patio:0',at=[8,0])])
        updated,_=ops.apply(added,command('update',door='pdoor:patio:0',at=[10,-.5],width_ft=5,height_in=90,hinge='right',swing='in',model=None))
        self.assertEqual(detail(updated)['doors'][0],dict(id='pdoor:patio:0',at=[10,0],width_ft=5,height_in=90,hinge='right',swing='in'))
        deleted,_=ops.apply(updated,command('delete',door='pdoor:patio:0'))
        self.assertEqual(detail(deleted)['doors'],[])

    def test_centring_and_edge(self):
        model,_=ops.apply(house(),stair_command('add',at=[5,0]))
        model,_=ops.apply(model,command('add',edge=0))
        self.assertEqual(detail(model)['doors'][0]['at'],[5,0])
        model=house(); detail(model)['doors']=[dict(at=[6,0])]
        model,_=ops.apply(model,stair_command('add'))
        self.assertEqual(detail(model)['stairs'][0]['at'],[6,0])
        model,_=ops.apply(house(),command('add',edge=1))
        self.assertEqual(detail(model)['doors'][0]['at'],[16,4])

    def test_refusals_are_atomic(self):
        cases=[dict(at=[8,8]),dict(width_ft=1),dict(width_ft=7),dict(height_in=71),dict(height_in=97),dict(hinge='up'),dict(swing='up'),dict(edge=2),dict(edge=True),dict(id='')]
        for fields in cases:
            model=house(); saved=copy.deepcopy(model)
            with self.subTest(fields=fields),self.assertRaises(ops.Refused): ops.apply(model,command('add',**fields))
            self.assertEqual(model,saved)
        model,_=ops.apply(house(),command('add'))
        with self.assertRaisesRegex(ops.Refused,'Those doors overlap another door'): ops.apply(model,command('add',at=[8,0]))
        with self.assertRaisesRegex(ops.Refused,'That door is missing'): ops.apply(model,command('delete',door='absent'))
        for state in ('ghost','proposal'):
            model=house(); detail(model)['state']=state
            with self.assertRaisesRegex(ops.Refused,'settled porch'): ops.apply(model,command('add'))
        with patch('services.twin_model_records.get',side_effect=KeyError('unknown')):
            with self.assertRaises(ops.Refused): ops.apply(house(),command('add',model='unknown'))
        with patch('services.twin_model_records.get',return_value={}),patch('services.twin_model_records.canonical_asset_id',return_value='import-test'),patch('services.twin_imports.get',return_value={'kind':'window'}):
            with self.assertRaisesRegex(ops.Refused,'door model'): ops.apply(house(),command('add',model='window'))

    def test_batch_normalize_and_local(self):
        model=house()
        after,_=ops.apply(model,dict(op='batch',ops=[command('add'),command('update',door='pdoor:patio:0',hinge='right')]))
        self.assertEqual(detail(after)['doors'][0]['hinge'],'right')
        detail(model)['doors']=[None,dict(at=[8,0],width_ft=9),dict(at=[8,-5])]
        normalized,notes=twin_model.normalize(model)
        self.assertEqual(detail(normalized)['doors'],[dict(at=[8,-5])]); self.assertTrue(any('lost' in n for n in notes))
        cases=[]; model=house()
        for operation in [command('add'),command('update',door='pdoor:patio:0',width_ft=5),command('update',door='pdoor:patio:0',hinge='right',model=None),command('delete',door='pdoor:patio:0')]:
            after,_=ops.apply(model,operation)
            cases.append(dict(plan=bridge.flatten(model),op=operation,expected=detail(after)['doors'])); model=after
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of config.cases){const before=structuredClone(c.plan),r=applyLocal(c.plan,c.op);assert.ok(r);assert.deepEqual(c.plan,before);for(const name of ['porches','porches_detail'])assert.deepEqual(r.plan.buildings[0][name][0].doors,c.expected);}
""",dict(cases=cases)),0)

    def test_doors_follow_the_porch_outline_in_server_and_preview(self):
        model,_=ops.apply(house(),command('add'))
        cases=[]
        for operation,at in [(dict(op='move_joints',building='pool-cottage',joints=[dict(joint='j0',to=[0,-3]),dict(joint='j1',to=[16,-3])]),[8,-3]),
                (dict(op='move_joint',building='pool-cottage',joint='j0',to=[0,-2]),[8,-1])]:
            after,_=ops.apply(model,operation)
            self.assertEqual(detail(after)['doors'][0]['at'],at)
            cases.append(dict(plan=bridge.flatten(model),op=operation,expected=detail(after)['doors']))
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of config.cases){const r=applyLocal(c.plan,c.op);assert.ok(r);for(const name of ['porches','porches_detail'])assert.deepEqual(r.plan.buildings[0][name][0].doors,c.expected);}
""",dict(cases=cases)),0)

    def test_default_placement_python_preview_parity(self):
        cases=[]
        with_stairs,_=ops.apply(house(),stair_command('add',at=[5,0]))
        with_door=house();detail(with_door)['doors']=[dict(at=[6,0])]
        for model,operation,collection in [(with_stairs,command('add'),'doors'),
                (with_stairs,command('add',edge=0),'doors'),
                (with_door,stair_command('add'),'stairs'),
                (partial_house(4),command('add',edge=0),'doors'),
                (partial_house(13.5),command('add',edge=0,width_ft=6),'doors')]:
            after,_=ops.apply(model,operation)
            cases.append(dict(plan=bridge.flatten(model),op=operation,collection=collection,expected=detail(after)[collection]))
        self.assertEqual(cases[3]['expected'][0]['at'],[8,0])
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of config.cases){const result=applyLocal(c.plan,c.op);assert.ok(result);for(const list of ['porches','porches_detail'])assert.deepEqual(result.plan.buildings[0][list][0][c.collection],c.expected);}
""",dict(cases=cases)),0)

    def test_narrow_span_batch_stable_ids_and_normalization(self):
        model, _ = ops.apply(partial_house(13.5), command('add',edge=0,width_ft=6))
        self.assertEqual(detail(model)['doors'][0]['width_ft'],2.5)
        model=house();detail(model)['doors']=[dict(at=[3,0]),dict(at=[9,0])]
        batch=dict(op='batch',ops=[command('delete',door='pdoor:patio:0'),command('update',door='pdoor:patio:1',hinge='right')])
        after,_=ops.apply(model,batch)
        self.assertEqual(detail(after)['doors'],[dict(id='pdoor:patio:1',at=[9,0],hinge='right')])
        self.assertEqual(run(r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const result=applyLocal(config.plan,config.op);assert.ok(result);assert.deepEqual(result.plan.buildings[0].porches[0].doors,config.expected);
""",dict(plan=bridge.flatten(model),op=batch,expected=detail(after)['doors'])),0)
        for value in (None,{},42):
            d=dict(id='patio',doors=value);notes=[];doors.normalize(d,None,model['buildings'][0],notes)
            self.assertEqual(d['doors'],[]);self.assertTrue(notes)
        d=dict(id='patio',doors=[dict(id='pdoor:same',at=[8,0]),dict(id='pdoor:same',at=[8,0])]);notes=[]
        doors.normalize(d,model['buildings'][0]['rooms'][0],model['buildings'][0],notes)
        self.assertEqual(len(d['doors']),1);self.assertTrue(any('duplicate' in n for n in notes))

    def test_route_and_each_op_undo(self):
        from test_twin_house_save_stable import MemoryHouse, TestClient, main
        from test_twin_model_ops_more import _people
        from services import twin_store
        with MemoryHouse(house(),persist=True):
            client=TestClient(main.app);headers=_people()['parent']
            for operation in [command('add'),command('update',door='pdoor:patio:0',height_in=90),command('delete',door='pdoor:patio:0')]:
                before=copy.deepcopy(twin_store.current_model());count=len(twin_store.rounds());prior=twin_store.current_id()
                response=client.post('/api/house/editor/op',headers=headers,json={'op':operation})
                self.assertEqual(response.status_code,200,response.text)
                after=copy.deepcopy(twin_store.current_model());self.assertEqual(len(twin_store.rounds())-count,1)
                twin_store.revert(prior);self.assertEqual(twin_store.current_model(),before)
                twin_store.revert(response.json()['round']);self.assertEqual(twin_store.current_model(),after)

    def test_undo_api_and_argyle(self):
        from test_twin_house_save_stable import MemoryHouse
        from services import twin_store, agent_tools_v2 as agent
        with MemoryHouse(house(),persist=True):
            before=copy.deepcopy(twin_store.current_model()); prior=twin_store.current_id()
            result=agent.handle_house_design(dict(action='edit',edit=command('add')),{'id':'tester','role':'parent'})
            self.assertEqual(result['status'],'ok',result)
            self.assertEqual(len(detail(twin_store.current_model())['doors']),1)
            twin_store.revert(prior); self.assertEqual(twin_store.current_model(),before)

if __name__=='__main__': unittest.main()
