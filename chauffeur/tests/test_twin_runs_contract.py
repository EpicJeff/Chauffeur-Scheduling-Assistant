"""Kitchen run records, frames and fit rules share fixtures with the browser."""
import copy
import sys
import unittest
from pathlib import Path
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from test_twin_room_fireplaces_contract import building
from twin_live_node_rig import run as node
from services import twin_runs as runs


def record(wall='south', side='left', at=3, **fields):
    return dict(id='run:0', kind='kitchen', host=dict(wall=wall, side=side), at=at,
                elements=[dict(type='base', width_in=36)], **fields)


class Contract(unittest.TestCase):
    def test_shared_contract(self):
        cases = []
        def check(b, r, expected=None):
            fit = runs.run_fit(b, r)
            if expected is not None:
                self.assertEqual(fit, expected)
            cases.append(dict(building=copy.deepcopy(b), record=copy.deepcopy(r), frame=runs.run_frame(b, r),
                              error=runs.run_error(b, r), fit=fit, cuts=runs.run_upper_cuts(b, r),
                              corners=runs.run_corners(b), parsed=runs.kitchen_run(r)))
        b = building()
        for side, at, lo, hi in [('left', 8, 5, 8), ('right', 8, 8, 11)]:
            r = record('middle', side, at)
            f = runs.run_frame(b, r)
            self.assertEqual((f['left_ft'], f['right_ft']), (lo, hi))
            self.assertEqual(f['elements'], [dict(index=0, type='base', lo_ft=lo, hi_ft=hi)])
            check(b, r, [])
        def issue(kind, inches, message):
            return [dict(element=0, kind=kind, overrun_in=inches, message=message)]
        check(b, record(at=2), issue('wall_end', 15, 'Base runs 15 in past the wall end.'))
        for kind, opening, inches, message in [
            ('door', dict(kind='door', sill=0, head=7), 12, 'Base overlaps a door by 12 in.'),
            ('sill', dict(kind='window', sill=3, head=7), 7.5, 'Base needs a window sill 7.5 in higher.')]:
            c = copy.deepcopy(b); c['openings'] = [dict(id='o', wall='south', at=2, width=1, **opening)]
            check(c, record(at=4), issue(kind, inches, message))
        for room_ceiling in [False, True]:
            c = copy.deepcopy(b)
            if room_ceiling:
                c['rooms'][0]['ceiling'] = 7.5
            else:
                c['levels'][0]['ceiling'] = 7.5
            check(c, record(at=5), issue('ceiling', 6, 'Base passes the ceiling by 6 in.'))
        c = copy.deepcopy(b); c['fireplaces'] = [dict(id='fire:0', host=dict(wall='south', side='left'), at=5, width_ft=3)]
        check(c, record(at=5), issue('fireplace', 18, 'Base overlaps a fireplace by 18 in.'))
        c = copy.deepcopy(b); c['runs'] = [dict(record(at=6), id='run:2')]
        check(c, record(at=5), issue('run', 24, 'Base overlaps another run by 24 in.'))
        for width, expected in [(36, [dict(element=0, lo_ft=2, hi_ft=3)]), (33, [dict(element=0,lo_ft=2.25,hi_ft=3)]), (30, [])]:
            c = copy.deepcopy(b); c['openings'] = [dict(id='w', wall='south', kind='window', at=4, width=2, sill=4, head=7)]
            r = record(at=5); r['elements'][0]['width_in'] = width
            self.assertEqual(runs.run_upper_cuts(c, r), expected)
            self.assertIn('Upper over the base stops at the window', runs.run_upper_messages(c, r))
            check(c, r, [])
        c = copy.deepcopy(b)
        c['runs'] = [record('south', at=3.25), dict(record('west', at=15.75), id='run:10')]
        pairs = runs.run_corners(c)
        self.assertEqual(pairs, [dict(owner='run:0', owner_end='end', other='run:10', other_end='start', corner=[.25,.25], style='blind')])
        fit = runs.run_fit(c, c['runs'][1])
        self.assertIn(dict(element=0, kind='corner', overrun_in=24, message='Base overlaps the corner cabinet by 24 in.'), fit)
        for r in c['runs']: check(c, r)
        c['runs'][0]['corners'] = dict(end='lazy_susan')
        self.assertEqual(runs.run_corners(c)[0]['style'], 'lazy_susan')
        c['runs'][0]['elements'][0]['width_in'] = 24; c['runs'][0]['at'] = 2.25
        self.assertEqual(runs.run_corners(c)[0]['style'], 'blind')
        for r in c['runs']: check(c, r)
        c['runs'][1]['at'] = 13.75
        self.assertEqual(len(runs.run_corners(c)),1)
        self.assertFalse(any(i['kind']=='corner' for i in runs.run_fit(c,c['runs'][1])))
        for r in c['runs']: check(c,r)
        # A distant window must not drop a narrow, uncut filler upper.
        c=copy.deepcopy(b);c['openings']=[dict(id='w',wall='south',kind='window',at=12,width=2,sill=4,head=7)]
        r=record(at=5);r['elements']=[dict(type='filler')]
        self.assertEqual(runs.run_upper_cuts(c,r),[dict(element=0,lo_ft=4.75,hi_ft=5)])
        check(c,r,[])
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){
 assert.deepEqual(r.kitchenRun(c.record),c.parsed);
 assert.deepEqual(JSON.parse(JSON.stringify(r.runFrame(c.building,c.record))),c.frame);
 assert.equal(r.runError(c.building,c.record),c.error);
 assert.deepEqual(r.runFit(c.building,c.record),c.fit);
 assert.deepEqual(r.runUpperCuts(c.building,c.record),c.cuts);
 assert.deepEqual(r.runCorners(c.building),c.corners);
}
""", dict(cases=cases)), 0)

    def test_records(self):
        cases = []
        def check(r, words=None):
            original = copy.deepcopy(r); error = runs.record_error(r)
            self.assertEqual(error, words)
            if error: self.assertEqual(r, original)
            cases.append(dict(input=original, output=r, error=error))
        r = record(); r.update(style=dict(door='shaker',hardware='bar',toe_kick=True,crown=False),
                               uppers=dict(bottom_in=54,height_in=36),corners=dict(start='blind'),materials=dict(box=None))
        r['elements'][0].update(variant='doors',upper=dict(type='cabinet'))
        check(r)
        self.assertEqual(r, record())
        invalid = [({'oops':1}, 'Choose valid kitchen run settings.'),
                   ({'host':{'wall':'south'}}, 'Choose a wall and side for the kitchen run.'),
                   ({'at':None}, 'Choose a finite kitchen run position.'),
                   ({'id':'bad'}, 'Choose a kitchen run id like run:0.'),
                   ({'kind':'island'}, 'Choose kitchen for the run kind.'),
                   ({'elements':[]}, 'Choose from 1 to 40 kitchen run elements.'),
                   ({'elements':[{'type':'bad'}]}, 'Choose a valid kitchen run element.'),
                   ({'elements':[{'type':{'toString':None}}]}, 'Choose a valid kitchen run element.'),
                   ({'elements':[{'type':'base','width_in':8}]}, 'Choose a Base width from 9 to 48 in.'),
                   ({'elements':[{'type':'base','variant':'bad'}]}, 'Choose a valid Base variant.'),
                   ({'elements':[{'type':'base','upper':{'type':'hood'}}]}, 'Choose a valid upper for Base.'),
                   ({'elements':[{'type':'pantry','upper':{'type':'cabinet'}}]}, 'Choose a valid upper for Pantry.'),
                   ({'elements':[{'type':'base','model':'x'}]}, 'Choose a Library model only for an appliance.'),
                   ({'elements':[{'type':'range','model':''}]}, 'Choose a Library model for the appliance.'),
                   ({'style':{'door':'bad'}}, 'Choose valid kitchen run style settings.'),
                   ({'uppers':{'height_in':49}}, 'Choose an upper height from 12 to 48 in.'),
                   ({'uppers':{'bad':3}}, 'Choose valid kitchen run upper settings.'),
                   ({'corners':{'bad':'blind'}}, 'Choose blind or lazy_susan for each run corner.'),
                   ({'materials':{'box':{'uv':{'u':2,'v':0,'rot':0}}}}, 'Choose null or a Library material for each kitchen run material slot.')]
        for fields, words in invalid: check({**record(), **fields}, words)
        for typ in runs.ELEMENT_TYPES:
            check(dict(record(), elements=[dict(type=typ)]))
            spec=runs.ELEMENT_TYPES[typ]
            for width in spec['width_in'][:2]:
                check(dict(record(),elements=[dict(type=typ,width_in=width)]))
            for variant in spec['variants']:
                check(dict(record(),elements=[dict(type=typ,variant=variant)]))
            for upper in spec['uppers']:
                check(dict(record(),elements=[dict(type=typ,upper=dict(type=upper))]))
            if spec['model']:
                check(dict(record(),elements=[dict(type=typ,model='invented-model')]))
        full=runs.kitchen_run(record())
        self.assertIsNone(runs.record_error(full));self.assertEqual(full,record())
        for value in [float('inf'),float('nan'),True]:
            self.assertEqual(runs.record_error(dict(record(),at=value)),'Choose a finite kitchen run position.')
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){let value=structuredClone(c.input);assert.equal(r.recordError(value),c.error);assert.deepEqual(value,c.output);}
for(const at of [NaN,Infinity,true])assert.equal(r.recordError({...config.good,at}),'Choose a finite kitchen run position.');
assert.deepEqual(r.ELEMENT_TYPES,config.types);assert.deepEqual(r.SIZES,config.sizes);
""",dict(cases=cases,good=record(),types=runs.ELEMENT_TYPES,sizes=runs.SIZES)),0)

    def test_defaults_and_structural(self):
        b = building()
        self.assertEqual(runs.default_run_at(b,'south','left',6.5),19.75)
        self.assertEqual(runs.default_run_at(b,'middle','right',3),0)
        self.assertIsNone(runs.default_run_at(b,'south','right',3))
        b['openings'] = [dict(id='d',wall='south',at=10,width=4,kind='door',sill=0,head=7)]
        self.assertEqual(runs.default_run_at(b,'south','left',3),19.75)
        self.assertEqual(runs.default_run_elements(6.5), [dict(type='sink',width_in=36),dict(type='dishwasher',width_in=24),dict(type='base',width_in=18,variant='drawers')])
        self.assertEqual(runs.default_run_elements(6), [dict(type='base',width_in=36)])
        self.assertEqual(runs.run_error(b,record('bad')), 'Choose a wall for the kitchen run.')
        b['walls'][0]['kind']='separator'
        self.assertEqual(runs.run_error(b,record()), 'Choose a wall for the kitchen run.')
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
assert.equal(r.defaultRunAt(config.b,'south','left',6.5),19.75);
assert.equal(r.defaultRunAt(config.b,'middle','right',3),0);
assert.equal(r.defaultRunAt(config.b,'south','right',3),null);
assert.deepEqual(r.defaultRunElements(6.5),config.long);assert.deepEqual(r.defaultRunElements(6),config.short);
""",dict(b=building(),long=runs.default_run_elements(6.5),short=runs.default_run_elements(6))),0)


if __name__ == '__main__': unittest.main()
