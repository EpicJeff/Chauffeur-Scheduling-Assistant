"""One invented fixture corpus runs through both production end contracts."""
import copy
import json
import math
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.twin_model_roofs import walled_gable_end_choices
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const {walledGableEndChoices}=await import(file('static/twin/roof_box_contract.js'));
console.log('CHOICES '+JSON.stringify(input.cases.map(c=>walledGableEndChoices(c.section,c.building))));
"""


def fixtures():
    section=dict(id='r',kind='gable',ridge='y',rect=[0,-6,12,0],plate=10,pitch=6,level='L1')
    porch=dict(id='p',level='L1',polygon=[[0,-6],[12,-6],[12,0],[0,0]])
    building=dict(levels=[dict(id='L1',elevation=0,ceiling=8),dict(id='L2',elevation=9,ceiling=8)],
                  rooms=[],porches=[porch],walls=[dict(id='w',level='L1',exterior=True,thickness=.5,
                  **{'from':[0,0],'to':[12,0]})])
    cases=[]
    def add(name, edit, expected):
        s,b=copy.deepcopy(section),copy.deepcopy(building)
        edit(s,b)
        cases.append(dict(name=name,section=s,building=b,expected=expected))
    base={'y0':['open','closed','pent'],'y1':['open','pent']}
    bare={'y0':['open','pent'],'y1':['open','pent']}
    add('porch beside house wall',lambda s,b:None,base)
    add('wall covers whole front edge',lambda s,b:b['walls'].append({**b['walls'][0],'id':'front','from':[0,-6],'to':[12,-6]}),bare)
    add('porch on another storey',lambda s,b:b['porches'][0].update(level='L2'),bare)
    add('ghost porch',lambda s,b:b['porches'][0].update(state='ghost'),bare)
    add('ghost room owns porch',lambda s,b:b['rooms'].append({**b['porches'][0],'kind':'porch','state':'ghost'}),bare)
    for low in ['x0','x1']:
        add('shed '+low,lambda s,b,low=low:s.update(kind='shed',low_side=low),{'y0':['open','closed'],'y1':['open']})
    add('explicit storey still checks plate',lambda s,b:s.update(level='L1',plate=.5),bare)
    def inferred(s,b):
        s.pop('level');s['plate']=9.5;b['porches'][0]['level']='L2'
    add('inferred storey excludes plate at lower boundary',inferred,bare)
    add('room owns storey',lambda s,b:b['rooms'].append({**b['porches'][0],'kind':'porch','level':'L2'}),bare)
    add('null porches fall through to detail',lambda s,b:b.update(porches=None,porches_detail=[porch]),base)
    add('detail only',lambda s,b:b.update(porches_detail=b.pop('porches')),base)
    add('porches win over detail',lambda s,b:b.update(porches_detail=[{**porch,'state':'ghost'}]),base)
    add('empty porches win over detail',lambda s,b:b.update(porches=[],porches_detail=[porch]),bare)
    add('room only',lambda s,b:b.update(rooms=[{**b.pop('porches')[0],'kind':'porch'}]),base)
    add('legacy alias',lambda s,b:b.update(porch=b.pop('porches')[0]),base)
    def near_edge(s,b):
        b['porches'][0]['polygon'][:2]=[[0,-7.000005],[12,-7.000005]]
    add('edge alignment tolerance',near_edge,base)
    add('hip end',lambda s,b:s.update(ends={'y1':'hip'}),{'y0':['open','closed','pent']})
    add('supported roof',lambda s,b:s.update(support={'kind':'post'}),{})
    def turn(s,b):
        angle=math.pi/6;s['roof_frame']={'origin':[0,0],'angle':angle}
        def point(p):return [math.cos(angle)*p[0]-math.sin(angle)*p[1],math.sin(angle)*p[0]+math.cos(angle)*p[1]]
        b['porches'][0]['polygon']=[point(p) for p in b['porches'][0]['polygon']]
        for w in b['walls']:w.update({'from':point(w['from']),'to':point(w['to'])})
    def joint_wall(s,b):
        w=b['walls'][0]
        b['joints']=[dict(id='j0',at=w.pop('from')),dict(id='j1',at=w.pop('to'))]
        w['joints']=['j0','j1']
        b['porches'][0]['polygon']=copy.deepcopy(porch['polygon'])
    add('joint wall covering back edge',joint_wall,base)
    def joint_front(s,b):
        joint_wall(s,b)
        b['joints'][0]['at']=[0,-6];b['joints'][1]['at']=[12,-6]
    add('joint wall covering front edge',joint_front,{'y0':['open','pent'],'y1':['open','closed','pent']})
    def no_ceiling(s,b):
        s.pop('level');s['plate']=8;b['levels'][0].pop('ceiling')
    add('inferred storey without ceiling',no_ceiling,bare)
    add('explicit storey without ceiling',lambda s,b:b['levels'][0].pop('ceiling'),base)
    add('turned roof',turn,base)
    def turn_null(s,b):
        turn(s,b);b['porches_detail']=b.pop('porches');b['porches']=None
    add('turned null porches',turn_null,base)
    def turn_alias(s,b):
        turn(s,b);b['porch']=b.pop('porches')[0]
    add('turned legacy alias',turn_alias,base)
    return cases


class ContractParity(unittest.TestCase):
    def test_shared_choices(self):
        cases=fixtures()
        code,out=run_node(DRIVER,{'root':ROOT.as_posix(),'cases':cases})
        self.assertEqual(code,0,out)
        actual=json.loads(next(line[8:] for line in out.splitlines() if line.startswith('CHOICES ')))
        self.assertEqual(len(actual),len(cases))
        for case,js in zip(cases,actual):
            with self.subTest(case=case['name']):
                py=walled_gable_end_choices(case['section'],case['building'])
                self.assertEqual(py,case['expected'])
                self.assertEqual(js,py)


if __name__=='__main__':unittest.main()
