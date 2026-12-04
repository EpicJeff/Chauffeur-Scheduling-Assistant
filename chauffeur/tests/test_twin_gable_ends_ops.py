"""New choices use the existing set field operation and survive round trips."""
import copy
import math
import unittest
from test_twin_flat_ceiling_field import house
from services import twin_model_bridge as bridge, twin_model_ops as ops, twin_edit
from services import twin_model_roofs as roofs, twin_model

class GableEnds(unittest.TestCase):
    def model(self):
        value=house('porch')
        b=value['buildings'][0]
        b['roof']['sections']=[dict(id='r',kind='gable',ridge='y',rect=[0,0,20,20],plate=10,pitch=6,overhang=1)]
        b['porches']=[dict(id='p',level=b['levels'][0]['id'],floor=0,polygon=[[0,-6],[20,-6],[20,0],[0,0]],columns=[])]
        return bridge.assemble(value)[0]

    def test_beam_false_only_and_bad_inputs(self):
        before=self.model(); b=before['buildings'][0]; pid=b['rooms'][0]['id']
        op=dict(op='set',building=b['id'],id=pid,field='porch_beam',value=False)
        off,_=ops.apply(before,op);self.assertIs(off['buildings'][0]['rooms'][0]['porch_beam'],False)
        on,_=ops.apply(off,{**op,'value':True});self.assertNotIn('porch_beam',on['buildings'][0]['rooms'][0])
        for value in [None,0,1,'false',{}]:
            with self.assertRaises(ValueError):ops.apply(before,{**op,'value':value})
        before['buildings'][0]['rooms']=[r for r in before['buildings'][0]['rooms'] if r['id']!='p']
        off,_=ops.apply(before,{**op,'id':'p'});self.assertIs(off['buildings'][0]['porches_detail'][0]['porch_beam'],False)

    def test_pent_round_trip_open_and_refusals(self):
        before=self.model(); b=before['buildings'][0]
        op=dict(op='set',building=b['id'],id='r',field='gable_ends',value={'y0':'pent'})
        after,_=ops.apply(before,op);self.assertEqual(after['buildings'][0]['roofs'][0]['gable_ends'],{'y0':'pent'})
        flat=bridge.flatten(after);self.assertEqual(flat['buildings'][0]['roof']['sections'][0]['gable_ends'],{'y0':'pent'})
        cleared,_=ops.apply(after,{**op,'value':{'y0':'open'}});self.assertNotIn('gable_ends',cleared['buildings'][0]['roofs'][0])
        snapshot=copy.deepcopy(before)
        for value in [{'x0':'pent'},{'y0':'shut'},[],{'y0':'closed'}]:
            with self.assertRaises(ValueError):ops.apply(before,{**op,'value':value})
        self.assertEqual(before,snapshot)

    def test_closed_open_patch_and_legacy_beam(self):
        before=self.model();b=before['buildings'][0]
        b['roofs']=[roofs.from_section(dict(id='r',kind='gable',ridge='y',rect=[0,-6,20,0],plate=10,pitch=6,overhang=1))]
        op=dict(op='set',building=b['id'],id='r',field='gable_ends',value={'y0':'closed','y1':'pent'})
        for actor in ['person','agent']:
            after,_=ops.apply(before,op,actor=actor)
            self.assertEqual(after['buildings'][0]['roofs'][0]['gable_ends'],op['value'])
            after,_=ops.apply(after,{**op,'value':{'y0':'open'}},actor=actor)
            self.assertEqual(after['buildings'][0]['roofs'][0]['gable_ends'],{'y1':'pent'})
            self.assertEqual(twin_model.normalize(after)[0]['buildings'][0]['roofs'][0]['gable_ends'],{'y1':'pent'})
        flat=bridge.flatten(before);porch=next(r for r in flat['buildings'][0]['rooms'] if r['id']=='p')
        off,_=twin_edit._apply_legacy(flat,dict(op='set',building=b['id'],piece=porch['id'],field='porch_beam',value=False))
        on,_=twin_edit._apply_legacy(off,dict(op='set',building=b['id'],piece=porch['id'],field='porch_beam',value=True))
        self.assertNotIn('porch_beam',next(r for r in on['buildings'][0]['rooms'] if r['id']=='p'))

    def test_turned_contract_uses_the_authored_sides(self):
        section=dict(kind='gable',ridge='y',rect=[0,-6,12,0],plate=10,pitch=6,overhang=1,level='L1',roof_frame={'origin':[0,0],'angle':math.pi/6})
        def point(p):
            c,s=math.cos(math.pi/6),math.sin(math.pi/6)
            return [c*p[0]-s*p[1],s*p[0]+c*p[1]]
        building=dict(levels=[dict(id='L1',elevation=0,ceiling=8)],rooms=[],
                      porches=[dict(id='p',level='L1',polygon=[point(p) for p in [[0,-6],[12,-6],[12,0],[0,0]]])],
                      walls=[dict(id='w',level='L1',exterior=True,thickness=.5,**{'from':point([0,0]),'to':point([12,0])})])
        self.assertEqual(roofs.walled_gable_end_choices(section,building),{'y0':['open','closed','pent'],'y1':['open','pent']})

    def test_shed_refuses_pent_but_saves_closed_on_both_rakes(self):
        for low_side in ['x0', 'x1']:
            before=self.model(); b=before['buildings'][0]
            b['roofs']=[roofs.from_section(dict(id='r',kind='shed',low_side=low_side,rect=[0,-6,20,0],plate=10,pitch=6,overhang=1))]
            for side in ['y0', 'y1']:
                op=dict(op='set',building=b['id'],id='r',field='gable_ends',value={side:'pent'})
                with self.assertRaisesRegex(ValueError, 'roof across'):
                    ops.apply(before,op)
            after,_=ops.apply(before,{**op,'value':{'y0':'closed'}})
            self.assertEqual(after['buildings'][0]['roofs'][0]['gable_ends'],{'y0':'closed'})

    def test_empty_edit_refused(self):
        before=self.model(); b=before['buildings'][0]
        b['roofs']=[roofs.from_section(dict(id='r',kind='gable',ridge='y',rect=[0,-6,20,0],plate=10,pitch=6,overhang=1))]
        op=dict(op='set',building=b['id'],id='r',field='gable_ends',value={})
        with self.assertRaisesRegex(ValueError, 'Open'):
            ops.apply(before,op)

    def test_stale_choices_pruned(self):
        before=self.model(); b=before['buildings'][0]
        b['roofs']=[roofs.from_section(dict(id='r',kind='gable',ridge='y',rect=[0,-6,20,0],plate=10,pitch=6,overhang=1))]
        op=dict(op='set',building=b['id'],id='r',field='gable_ends')
        b['roofs'][0]['gable_ends']={'x0':'pent','y1':'closed','y0':'pent'}
        after,_=ops.apply(before,{**op,'value':{'y0':'closed'}})
        self.assertEqual(after['buildings'][0]['roofs'][0]['gable_ends'],{'y0':'closed'})

if __name__=='__main__':unittest.main()
