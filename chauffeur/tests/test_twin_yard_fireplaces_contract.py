"""Outdoor fireplace canonical records and footprints, Python / JS parity."""
import copy
import sys
import unittest
from pathlib import Path
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from twin_live_node_rig import run


class Contract(unittest.TestCase):
    def test_records_and_mirror(self):
        from services import twin_yard_fireplaces as f
        records = []
        def case(patch, error=None):
            raw = {'id':'yard_fire:0', 'at':[20,30], **patch}
            value = copy.deepcopy(raw)
            self.assertEqual(f.record_error(value), error)
            if error:
                self.assertEqual(value, raw)
            records.append(dict(raw=raw, value=value, error=error, parsed=f.yard_fireplace(value) if error is None else None))
            return value
        self.assertEqual(case(dict(width_ft=6, depth_ft=3, height_ft=7, rotation=360, chimney={'height_ft':5})), dict(id='yard_fire:0', at=[20,30]))
        for key, low, high, label in [('width_ft',3,12,'width'),('depth_ft',2,6,'depth'),('height_ft',4,12,'height')]:
            for v in [low, high]: case({key:v})
            for v in [low-.1, high+.1, True, None]:
                case({key:v}, f'Choose an outdoor fireplace {label} from {low} to {high} ft.')
        for value in [0,12]: case(dict(chimney={'height_ft':value}))
        for value in [-1,13,True]: case(dict(chimney={'height_ft':value}), 'Choose a chimney height from 0 to 12 ft.')
        for key in ['placement','surround_ft','unknown']: case({key:4}, 'Choose valid outdoor fireplace settings.')
        for chimney in [None, [], {'other':3}]: case(dict(chimney=chimney),'Choose valid outdoor fireplace settings.')
        for at in [None,[1],[1,True]]:
            raw=dict(id='yard_fire:0',at=at); value=copy.deepcopy(raw)
            error='Choose a finite outdoor fireplace position.'
            self.assertEqual(f.record_error(value),error);records.append(dict(raw=raw,value=value,error=error))
        case(dict(band_in=4,mantel={'style':'full'},hearth={},fire={'on':True},materials={'outside':{'color':'#123456'}}))
        for identity in ['fire:0','yard_fire:x','yard_fire:0\n',False]:case(dict(id=identity),'Choose an outdoor fireplace id like yard_fire:0.')
        for rotation in [-1,361,None,True]:case(dict(rotation=rotation),'Choose an outdoor fireplace rotation from 0 to 360 degrees.')
        for patch,error in [
            ({'firebox':[]},'Choose a valid firebox size.'),
            ({'firebox':{'width_in':17}},'Choose a valid firebox size: width in from 18 to 72.'),
            ({'mantel':{'style':'bad'}},'Choose shelf or full for the mantel style.'),
            ({'mantel':{'height_in':29}},'Choose a valid mantel: height in from 30 to 96.'),
            ({'hearth':{'depth_in':37}},'Choose a valid hearth: depth in from 12 to 36.'),
            ({'band_in':True},'Choose a stone band width from 0 to 12 in.'),
            ({'model':''},'Choose a Library model for the firebox.'),
            ({'fire':[]},'Choose a fire switch or turn the fire on or off.'),
            ({'fire':{'on':1}},'Turn the fire on or off.'),
            ({'fire':{'switch':'sensor.demo'}},'Choose a switch, light, input boolean or fan for the fire.'),
            ({'materials':{'bad':None}},'Choose null or a Library material for each fireplace material slot.'),
            ({'materials':{'outside':{'uv':{'u':2,'v':0,'rot':0}}}},'Choose null or a Library material for each fireplace material slot.')]:case(patch,error)
        case({'chimney':{'height_ft':None}},'Choose a chimney height from 0 to 12 ft.')
        self.assertEqual(run(r'''
const f=await import(file('static/twin/yard_fireplaces.js'));
for(const c of config.records){const v=structuredClone(c.raw);assert.equal(f.recordError(v),c.error);assert.deepEqual(v,c.value);if(!c.error)assert.deepEqual(f.yardFireplace(v),c.parsed);}
for(const rotation of [0,90,37]){
 const p={at:[20,30],rotation};const frame=f.yardFireplaceFrame(p);
 assert.equal(f.yardFireplaceOutline(p).length,4);assert.equal(frame.length,6);
 assert.ok(Math.abs(Math.hypot(...frame.inward)-1)<1e-9);
}
assert.equal(f.nextId({fireplaces:[{id:'yard_fire:0'},{id:'yard_fire:2'}]}),'yard_fire:1');
for(const value of [NaN,Infinity,-Infinity])for(const key of ['width_ft','depth_ft','height_ft','rotation'])assert.ok(f.recordError({id:'yard_fire:0',at:[0,0],[key]:value}));
''', dict(records=records)),0)

    def test_fit_warnings(self):
        from services import twin_yard_fireplaces as f
        fp=dict(id='yard_fire:0',at=[0,0],hearth={})
        plan=dict(site={'fireplaces':[fp,dict(id='yard_fire:1',at=[1,1])]},buildings=[])
        issues=f.fit_issues(plan,fp)
        self.assertEqual(issues,[dict(kind='overlap',message='The fireplace overlaps Outdoor fireplace.')])
        self.assertEqual(run(r'''
const f=await import(file('static/twin/yard_fireplaces.js'));
assert.deepEqual(f.fitIssues(config.plan,config.fp),config.issues);
''',dict(plan=plan,fp=fp,issues=issues)),0)

    def test_each_overlap_kind(self):
        from services import twin_yard_fireplaces as f
        square=[[-2,-2],[2,-2],[2,2],[-2,2]]
        fp=dict(id='yard_fire:0',at=[0,0],rotation=37,hearth={})
        plans=[dict(site={},buildings=[dict(name='Demo shed',position=[0,0],rotation=37,levels=[dict(id='L',elevation=0,outline=square)])]),
               dict(site=dict(pool=dict(polygon=square)),buildings=[]),
               dict(site=dict(fire_pit=dict(at=[0,0],radius=2)),buildings=[])]
        records=[]
        for plan,title in zip(plans,['Demo shed','Pool','Fire pit']):
            issues=f.fit_issues(plan,fp)
            self.assertEqual(issues,[dict(kind='overlap',message=f'The fireplace overlaps {title}.')])
            records.append(dict(plan=plan,fp=fp,issues=issues))
        self.assertEqual(run(r'''
const f=await import(file('static/twin/yard_fireplaces.js'));
for(const c of config.records)assert.deepEqual(f.fitIssues(c.plan,c.fp),c.issues);
''',dict(records=records)),0)

    def test_building_fallback_mirror(self):
        from services import twin_yard_fireplaces as f
        small=[[30,30],[34,30],[34,34],[30,34]]
        square=[[-2,-2],[2,-2],[2,2],[-2,2]]
        fp=dict(id='yard_fire:0',at=[0,0])
        buildings=[
            dict(levels=[dict(id='upper',elevation=10),dict(id='ground',elevation=0)],
                 rooms=[dict(level='ground',polygon=small),dict(level='upper',polygon=square)]),
            dict(levels=[],roof=dict(sections=[dict(rect=[-2,-2,2,2],support=dict(kind='post'))])),
            dict(levels=[],roof=dict(sections=[dict(rect=[-2,-2,2,2],support=dict(kind='walls'))])),
            dict(levels=[dict(id='L',elevation=0,outline=[[0,0],[1,1]])],walls=[dict(**{'from':[-2,-2],'to':[2,2]})]),
            dict(position=[50,50],rotation=37,levels=[dict(id='L',elevation=0,outline=square)]),
        ]
        cases=[]
        for b,hit in zip(buildings,[False,True,False,True,False]):
            plan=dict(site={},buildings=[b]);issues=f.fit_issues(plan,fp)
            self.assertEqual(bool(issues),hit)
            cases.append(dict(plan=plan,issues=issues))
        self.assertEqual(run(r'''
const f=await import(file('static/twin/yard_fireplaces.js'));
for(const c of config.cases)assert.deepEqual(f.fitIssues(c.plan,config.fp),c.issues);
''',dict(cases=cases,fp=fp)),0)

if __name__ == '__main__': unittest.main()
