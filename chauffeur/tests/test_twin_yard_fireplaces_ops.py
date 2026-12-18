"""Real site operations and the local preview must agree."""
import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path
os.environ.pop('HA_BASE_URL',None)
os.environ['CHAUFFEUR_DATA_DIR']=tempfile.mkdtemp(prefix='yard_fire_test_')
sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parent)]
from services import twin_model, twin_model_ops as ops, twin_model_bridge as bridge
from twin_live_node_rig import run
from test_twin_room_fireplaces_contract import building

class Operations(unittest.TestCase):
    def test_argyle_returns_fireplace_fit(self):
        from test_twin_house_save_stable import MemoryHouse
        from services import agent_tools_v2 as agent
        model=twin_model.normalize(dict(schema=twin_model.SCHEMA,units='ft',site={},buildings=[building()]))[0]
        with MemoryHouse(model,persist=True):
            for operation in [dict(op='add_site_shape',list='fireplaces',at=[5,5]),
                              dict(op='update_site_shape',list='fireplaces',id='yard_fire:0',at=[60,60]),
                              dict(op='move_site_item',list='fireplaces',id='yard_fire:0',at=[5,5]),
                              dict(op='delete_site_item',list='fireplaces',id='yard_fire:0')]:
                result=agent.handle_house_design(dict(action='edit',edit=operation),{'id':'tester','role':'parent'})
                self.assertEqual(result['status'],'ok',result)
                self.assertIn('fit',result)
                self.assertEqual(bool(result['fit']),operation['op'] in ('add_site_shape','move_site_item'))

    def test_mixed_ids_preserve_explicit_records(self):
        model, notes=twin_model.normalize(dict(schema=twin_model.SCHEMA,units='ft',site=dict(
            fireplaces=[dict(at=[10,10]),dict(id='yard_fire:0',at=[40,40]),dict(at=[60,60])]),buildings=[building()]))
        self.assertEqual([(f['id'],f['at']) for f in model['site']['fireplaces']],
                         [('yard_fire:1',[10,10]),('yard_fire:0',[40,40]),('yard_fire:2',[60,60])])
        self.assertFalse(any('Dropped outdoor fireplace' in n for n in notes))

    def test_duplicate_id_refusal_matches_preview(self):
        model=twin_model.normalize(dict(schema=twin_model.SCHEMA,units='ft',site=dict(
            fireplaces=[dict(id='yard_fire:0',at=[10,10])]),buildings=[building()]))[0]
        operation=dict(op='add_site_shape',list='fireplaces',id='yard_fire:0',at=[40,40])
        with self.assertRaises(ops.Refused) as caught:
            ops.apply(copy.deepcopy(model),operation)
        self.assertEqual(run(r'''
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
assert.throws(()=>applyLocal(config.plan,config.op),e=>e.message===config.error);
''',dict(plan=bridge.flatten(model),op=operation,error=str(caught.exception))),0)

    def test_inside_guard_and_forbidden_normalized_fields(self):
        from services import twin_site_shapes as shapes
        lot=[[0,0],[30,0],[30,30],[0,30]]
        piece,_=shapes.create('fireplaces',dict(at=[15,15],width_ft=3,hearth={}),lot,require_inside=True)
        with self.assertRaisesRegex(ValueError,'stay inside'):
            shapes.create('fireplaces',dict(at=[0,0]),lot,require_inside=True)
        before=copy.deepcopy(piece)
        with self.assertRaisesRegex(ValueError,'stay inside'):
            shapes.update('fireplaces',piece,dict(at=[0,0]),lot,require_inside=True)
        self.assertEqual(piece,before)
        model,notes=twin_model.normalize(dict(schema=twin_model.SCHEMA,units='ft',site=dict(lot=lot,fireplaces=[dict(id='yard_fire:0',at=[15,15],surround_ft=4)]),buildings=[]))
        self.assertEqual(model['site']['fireplaces'],[])
        self.assertTrue(any('Choose valid outdoor fireplace settings.' in n for n in notes))

    def test_rotated_add_checks_the_rotated_footprint(self):
        lot=[[0,0],[30,0],[30,30],[0,30]]
        model=twin_model.normalize(dict(schema=twin_model.SCHEMA,units='ft',site=dict(lot=lot),buildings=[building()]))[0]
        added=ops.apply(copy.deepcopy(model),dict(op='add_site_shape',list='fireplaces',at=[3.5,15],width_ft=12,rotation=90,require_inside=True))[0]
        self.assertEqual(added['site']['fireplaces'][0]['rotation'],90)
        with self.assertRaisesRegex(ops.Refused,'stay inside'):
            ops.apply(copy.deepcopy(model),dict(op='add_site_shape',list='fireplaces',at=[15,2],rotation=180,hearth={},require_inside=True))
        with self.assertRaisesRegex(ops.Refused,'no elevation'):
            ops.apply(copy.deepcopy(model),dict(op='add_site_shape',list='fireplaces',at=[15,15],elevation=2))
        self.assertEqual(run(r'''
const {applyLocal,LocalMissing}=await import(file('static/twin/editor/local_ops.js'));
assert.equal(applyLocal(config.plan,{op:'add_site_shape',list:'fireplaces',at:[3.5,15],width_ft:12,rotation:90,require_inside:true}).plan.site.fireplaces[0].rotation,90);
assert.throws(()=>applyLocal(config.plan,{op:'add_site_shape',list:'fireplaces',at:[15,2],rotation:180,hearth:{},require_inside:true}),e=>e.message==='The yard shape must stay inside the lot.');
const one=applyLocal(config.plan,{op:'add_site_shape',list:'fireplaces',at:[15,15]}).plan;
assert.throws(()=>applyLocal(one,{op:'update_site_shape',list:'fireplaces',at:[16,15]}),e=>e instanceof LocalMissing);
''',dict(plan=bridge.flatten(model))),0)

    def test_lifecycle_and_preview(self):
        model=twin_model.normalize(dict(schema=twin_model.SCHEMA,units='ft',site={'lot':[[0,0],[80,0],[80,80],[0,80]]},buildings=[]))[0]
        cases=[]
        for operation in [dict(op='add_site_shape',at=[20,30],fire={'on':True}),
                dict(op='update_site_shape',id='yard_fire:0',height_ft=9,chimney={'height_ft':0}),
                dict(op='update_site_shape',id='yard_fire:0',rotation=37),
                dict(op='move_site_item',id='yard_fire:0',by=[2,-3]),
                dict(op='update_site_shape',id='yard_fire:0',materials={'surround':{'color':'#abcdef'}}),
                dict(op='delete_site_item',id='yard_fire:0')]:
            operation['list']='fireplaces'
            before=bridge.flatten(model)
            model,_=ops.apply(model,operation)
            cases.append(dict(plan=before,op=operation,expected=bridge.flatten(model)['site'].get('fireplaces',[])))
        self.assertEqual(run(r'''
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of config.cases){const r=applyLocal(c.plan,c.op);assert.ok(r,JSON.stringify(c.op));assert.deepEqual(r.plan.site.fireplaces,c.expected);}
''',dict(cases=cases)),0)

if __name__=='__main__': unittest.main()
