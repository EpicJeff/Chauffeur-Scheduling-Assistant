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

class Operations(unittest.TestCase):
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
