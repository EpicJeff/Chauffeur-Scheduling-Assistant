"""Kitchen run records, frames and fit rules share fixtures with the browser."""
import copy
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path
os.environ['CHAUFFEUR_DATA_DIR']=tempfile.mkdtemp(prefix='chauffeur_run_contract_')
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from test_twin_room_fireplaces_contract import building
from twin_live_node_rig import run as node
from services import twin_runs as runs
from services.twin_wall_face import wall_face_line, wall_face_frame


def joined_building():
    """Invented room with two south-face splits and far-side partitions."""
    points = [[0,0],[6,0],[12,0],[18,0],[18,12],[0,12],[6,-4],[12,-4]]
    return dict(id='demo', levels=[dict(id='ground', elevation=0, ceiling=9)],
        joints=[dict(id=f'j{i}', level='ground', at=p) for i,p in enumerate(points)],
        walls=[dict(id=name, joints=[f'j{a}',f'j{b}'], level='ground', thickness=.5)
               for name,a,b in [('before',0,1),('south',1,2),('after',2,3),
                                ('east',3,4),('north',4,5),('west',5,0),
                                ('far1',1,6),('far2',2,7)]],
        rooms=[dict(id='room',level='ground',polygon=[[0,0],[18,0],[18,12],[0,12]])],
        openings=[], fireplaces=[], runs=[])


def record(wall='south', side='left', at=3, **fields):
    return dict(id='run:0', kind='kitchen', host=dict(wall=wall, side=side), at=at,
                elements=[dict(type='base', width_in=36)], **fields)


def shared_case(b, r):
    return copy.deepcopy(dict(building=b, record=r, frame=runs.run_frame(b, r),
                span=runs.run_span(b,r), top=runs.run_top(b,r),
                line=wall_face_line(b,r['host']),
                error=runs.run_error(b, r), fit=runs.run_fit(b, r), cuts=runs.run_upper_cuts(b, r),
                messages=runs.run_upper_messages(b, r), corners=runs.run_corners(b), parsed=runs.kitchen_run(r)))


def compare_node(cases):
    return node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
const {wallFaceLine}=await import(file('static/twin/wall_face.js'));
for(const c of config.cases){
 assert.deepEqual(r.runSpan(c.building,c.record),c.span);
 assert.deepEqual(r.runTop(c.building,c.record),c.top);
 assert.deepEqual(wallFaceLine(c.building,c.record.host),c.line);
 assert.deepEqual(r.kitchenRun(c.record),c.parsed);
 assert.deepEqual(JSON.parse(JSON.stringify(r.runFrame(c.building,c.record))),c.frame);
 assert.equal(r.runError(c.building,c.record),c.error);
 assert.deepEqual(r.runFit(c.building,c.record),c.fit);
 assert.deepEqual(r.runUpperCuts(c.building,c.record),c.cuts);
 assert.deepEqual(r.runUpperMessages(c.building,c.record),c.messages);
 assert.deepEqual(r.runCorners(c.building),c.corners);
}
""", dict(cases=cases))


class Contract(unittest.TestCase):
    def test_mirror_entities_validation_and_shared_switch_fit_corpus(self):
        b=building();r=record(wall='middle',at=8)
        r.update(kind='bath',elements=[dict(type='vanity',upper=dict(type='mirror',lights=dict(
            style='sconces',entity='light.vanity',ids=['a','b'],entities=['light.one','light.two'])))] )
        other=copy.deepcopy(r);other['id']='run:1';other['host']['side']='right'
        other['elements'][0]['upper']['lights'].pop('entities');other['elements'][0]['upper']['lights']['entity']='light.one'
        b['runs']=[r,other]
        self.assertIsNone(runs.record_error(copy.deepcopy(r)))
        for values in (None,[],['light.one'],['light.one','switch.two']):
            bad=copy.deepcopy(r);bad['elements'][0]['upper']['lights']['entities']=values
            self.assertEqual(runs.record_error(bad),'Choose a light entity for each mirror light.')
        self.assertIn(dict(element=0,kind='switch_share',message='These lights share a switch with right.'),runs.run_fit(b,r))
        cases=[shared_case(b,r)]
        other['host']['side']='left'
        self.assertFalse(any(i['kind']=='switch_share' for i in runs.run_fit(b,r)))
        cases.append(shared_case(b,r))
        other['host']['side']='right';other['elements'][0]['upper']['lights']['entity']='light.unshared'
        self.assertFalse(any(i['kind']=='switch_share' for i in runs.run_fit(b,r)))
        cases.append(shared_case(b,r))
        self.assertEqual(compare_node(cases),0)

    def test_panel_footprints_and_single_laundry(self):
        cases=[]
        b=joined_building()
        for panels,extra in [('none',0),('left',.75),('right',.75),('both',1.5)]:
            for kind in ('dishwasher','beverage_fridge','wine_column','fridge','laundry'):
                e=dict(type=kind,width_in=24,panels=panels)
                if kind=='laundry': e['variant']='single'
                r=record(at=10);r['elements']=[e]
                if kind=='laundry':r['kind']='built_in'
                self.assertEqual(runs.element_footprint_in(r,e),24+extra)
                self.assertEqual(runs.run_span(b,r)['widths_in'],[24+extra])
                cases.append(shared_case(b,r))
                if kind!='laundry':
                    r['extension']=dict(end='end',length_in=12)
                    span=runs.run_span(b,r)
                    self.assertAlmostEqual((span['hi_ft']-span['lo_ft'])*12,36+extra)
                    cases.append(shared_case(b,r))
        r=record(at=10);r.update(kind='built_in',fill=True,elements=[dict(type='laundry',variant='single',width_in=27),dict(type='bookcase')])
        span=runs.run_span(b,r)
        self.assertEqual(span['widths_in'][0],28.5)
        self.assertAlmostEqual(sum(span['widths_in']),(span['hi_ft']-span['lo_ft'])*12)
        cases.append(shared_case(b,r))
        r['elements']=[dict(type='laundry',variant='single'),dict(type='bookcase',width_in=96)]
        cases.append(shared_case(b,r))
        r=record(at=wall_face_line(b,dict(wall='south',side='left'),outside_corners=True)['start']+2)
        r['elements']=[dict(type='dishwasher',width_in=24,panels='none')]
        self.assertEqual(runs.run_fit(b,r),[])
        del r['elements'][0]['panels']
        self.assertTrue(any(i['kind']=='wall_end' and i['overrun_in']==1.5 for i in runs.run_fit(b,r)))
        cases.append(shared_case(b,r))
        island=dict(id='run:0',kind='island',host=dict(floor='room'),at=[9,6],elements=[dict(type='dishwasher',width_in=24)])
        self.assertAlmostEqual(runs.island_frame(b,island)['box']['hi'][0]*12,25.5)
        self.assertEqual(compare_node(cases),0)
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
for(const panels of ['none','left','right','both'])assert.equal(r.elementFootprintIn({}, {type:'dishwasher',width_in:24,panels}),24+({none:0,left:.75,right:.75,both:1.5}[panels]));
assert.equal(r.islandFrame(config.b,config.island).box.hi[0]*12,25.5);
assert.equal(r.islandBackSpan(r.kitchenRun({...config.island,faces:'both'})).width,25.5);
""",dict(b=b,island=island)),0)

    def test_single_laundry_width_refusals_mirror(self):
        cases=[]
        for variant,width,error in [('single',24,None),('single',27,None),('single',36,None),
                ('single',23,'Choose a single Laundry width from 24 to 36 in.'),
                ('single',67,'Choose a single Laundry width from 24 to 36 in.'),
                ('single',37,'Choose a single Laundry width from 24 to 36 in.'),
                ('single',60,'Choose a single Laundry width from 24 to 36 in.'),
                ('stacked',24,'Choose a stacked Laundry width of at least 27 in.'),('stacked',27,None),
                ('side_by_side',24,'Choose a side-by-side Laundry width of at least 54 in.'),('side_by_side',54,None)]:
            raw=dict(kind='built_in',host=dict(wall='south',side='left'),at=10,elements=[dict(type='laundry',variant=variant,width_in=width)])
            value=copy.deepcopy(raw);self.assertEqual(runs.record_error(value),error)
            cases.append(dict(raw=raw,value=value,error=error))
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){const v=structuredClone(c.raw);assert.equal(r.recordError(v),c.error);if(!c.error)assert.deepEqual(v,c.value);}
""",dict(cases=cases)),0)

    def test_shower_4b_contract_mirrors(self):
        cases=[]
        def check(e,error=None):
            raw=dict(kind='bath',host=dict(wall='south',side='left'),at=5,elements=[e])
            value=copy.deepcopy(raw)
            self.assertEqual(runs.record_error(value),error)
            cases.append(dict(raw=raw,value=value,error=error,parsed=runs.kitchen_run(raw) if error is None else None))
            return value['elements'][0]
        self.assertEqual(check(dict(type='shower',bench=dict(wall='back',depth_in=15,height_in=18)))['bench'],dict(wall='back'))
        for wall in ('back','left','right'):
            for depth in (12,20):
                for height in (16,20):check(dict(type='shower',bench=dict(wall=wall,depth_in=depth,height_in=height)))
        for bench,error in [(None,'Choose a valid shower bench.'),({},'Choose back, left or right for the bench wall.'),
                (dict(wall='ceiling'),'Choose back, left or right for the bench wall.'),
                (dict(wall='back',extra=1),'Choose a valid shower bench.')]:check(dict(type='shower',bench=bench),error)
        for key,lo,hi in [('depth_in',12,20),('height_in',16,20)]:
            for n in (lo-1,hi+1,None,True,'15'):
                check(dict(type='shower',bench=dict(wall='back',**{key:n})),f"Choose a bench {'depth' if key=='depth_in' else 'height'} from {lo} to {hi} in.")
        for key,value,words in [('bench',dict(wall='back'),'Only a shower takes a bench.'),('fixtures',[],'Only a shower takes fixtures.')]:
            for kind in ('vanity','tub','toilet'):check(dict(type=kind,**{key:value}),words)
        for kind in ('head','rain','handheld','valve','body_spray'):
            for wall in (('ceiling',) if kind=='rain' else ('back','left','right')):
                check(dict(type='shower',fixtures=[dict(kind=kind,wall=wall,at_in=0,model='invented-fixture')]))
        check(dict(type='shower',fixtures=[]))
        check(dict(type='shower',fixtures=[dict(kind='head',wall='back')]*6))
        check(dict(type='shower',fixtures=[dict(kind='head',wall='back')]*7),'Choose at most 6 shower fixtures.')
        check(dict(type='shower',fixtures=None),'Choose a list of shower fixtures.')
        for fixture,error in [(None,'Choose a valid shower fixture.'),(dict(kind='head',wall='back',extra=1),'Choose a valid shower fixture.'),
                (dict(kind='bad',wall='back'),'Choose head, rain, handheld, valve or body_spray for the fixture kind.'),
                (dict(kind='head',wall='bad'),'Choose back, left, right or ceiling for the fixture wall.'),
                (dict(kind='head',wall='ceiling'),'Only a rain fixture goes on the ceiling.'),
                (dict(kind='rain',wall='back'),'A rain fixture goes on the ceiling.')]:check(dict(type='shower',fixtures=[fixture]),error)
        for n in (-1,None,True,'4'):
            check(dict(type='shower',fixtures=[dict(kind='head',wall='back',at_in=n)]),'Choose a finite fixture position of at least 0 in.')
        for model in ('',3,'x'*201):check(dict(type='shower',fixtures=[dict(kind='head',wall='back',model=model)]),'Choose a Library model.')
        self.assertNotIn('model',check(dict(type='shower',fixtures=[dict(kind='head',wall='back',model=None)]))['fixtures'][0])
        for head_model in (None,'new-head'):
            e=dict(type='shower',model='old-head',fixtures=[dict(kind='rain',wall='ceiling'),dict(kind='head',wall='back',**({'model':head_model} if head_model else {}))])
            parsed=runs.kitchen_run(dict(kind='bath',elements=[e]))['elements'][0]
            self.assertNotIn('model',parsed);self.assertEqual(parsed['fixtures'][1]['model'],head_model or 'old-head')
            saved=check(e);self.assertNotIn('model',saved);self.assertEqual(saved['fixtures'][1]['model'],head_model or 'old-head')
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){const v=structuredClone(c.raw);assert.equal(r.recordError(v),c.error);if(!c.error){assert.deepEqual(v,c.value);assert.deepEqual(r.kitchenRun(c.raw),c.parsed);}}
for(const bad of [NaN,Infinity,-Infinity]){for(const key of ['depth_in','height_in']){const e={type:'shower',bench:{wall:'back',[key]:bad}},v={kind:'bath',host:{wall:'south',side:'left'},at:5,elements:[e]};assert.ok(r.recordError(v));}
const v={kind:'bath',host:{wall:'south',side:'left'},at:5,elements:[{type:'shower',fixtures:[{kind:'head',wall:'back',at_in:bad}]}]};assert.equal(r.recordError(v),'Choose a finite fixture position of at least 0 in.');}
""",dict(cases=cases)),0)
        b=joined_building();r=record(at=5);r.update(kind='bath',elements=[dict(type='shower',bench=dict(wall='left'),fixtures=[dict(kind='head',wall='left'),dict(kind='head',wall='back'),dict(kind='head',wall='back',at_in=25)])]);b['runs']=[r]
        messages=[i['message'] for i in runs.run_fit(b,r)]
        for text in ['A bench needs a tiled wall; that side is glass.','A fixture needs a tiled wall; that side is glass.','Two fixtures overlap on the back wall.']:self.assertIn(text,messages)
        self.assertEqual(compare_node([shared_case(b,r)]),0)
        r['elements'][0]=dict(type='shower',bench=dict(wall='back'))
        self.assertIn('The bench leaves under 24 in to stand.',[i['message'] for i in runs.run_fit(b,r)])
        self.assertEqual(compare_node([shared_case(b,r)]),0)

    def test_shower_4b_layout_and_fit_boundaries(self):
        cases=[]
        b=joined_building()
        probe=record(at=5);probe.update(kind='bath',elements=[dict(type='shower')]);line=runs.run_frame(b,probe)['line']
        for wall in ('back','left','right','ceiling'):
            at=line['start']+4 if wall=='left' else line['end'] if wall=='right' else 5
            kinds=('rain','rain') if wall=='ceiling' else ('head','head')
            for distance,overlap in ((4,True),(20,False)):
                r=record(at=at);r.update(kind='bath',elements=[dict(type='shower',fixtures=[dict(kind=kinds[0],wall=wall,at_in=4),dict(kind=kinds[1],wall=wall,at_in=distance)])]);b['runs']=[r]
                messages=[i['message'] for i in runs.run_fit(b,r)]
                self.assertEqual(f'Two fixtures overlap on the {wall} wall.' in messages,overlap)
                self.assertFalse(any('side is glass' in m for m in messages))
                cases.append(shared_case(b,r))
        for wall in ('back','left','right'):
            for extra,warn in ((-.001,True),(0,False),(.001,False)):
                e=dict(type='shower',depth_in=39.875+extra,bench=dict(wall=wall))
                if wall!='back': e.update(width_in=39.875+extra,depth_in=48)
                at=line['start']+e.get('width_in',48)/12 if wall=='left' else line['end'] if wall=='right' else 5
                r=record(at=at);r.update(kind='bath',elements=[e]);b['runs']=[r]
                messages=[i['message'] for i in runs.run_fit(b,r)]
                self.assertEqual('The bench leaves under 24 in to stand.' in messages,warn)
                cases.append(shared_case(b,r))
        # Heights are disjoint: a head and body sprays can share a position.
        r=record(at=5);r.update(kind='bath',elements=[dict(type='shower',fixtures=[dict(kind='head',wall='back'),dict(kind='body_spray',wall='back')])]);b['runs']=[r]
        self.assertFalse(any('overlap on' in i['message'] for i in runs.run_fit(b,r)));cases.append(shared_case(b,r))
        self.assertEqual(compare_node(cases),0)
        for n in (math.nan,math.inf,-math.inf):
            for field in ('depth_in','height_in'):
                r=record();r.update(kind='bath',elements=[dict(type='shower',bench=dict(wall='back',**{field:n}))]);self.assertIsNotNone(runs.record_error(r))
            r=record();r.update(kind='bath',elements=[dict(type='shower',fixtures=[dict(kind='head',wall='back',at_in=n)])]);self.assertEqual(runs.record_error(r),'Choose a finite fixture position of at least 0 in.')

    def test_shower_4a_contract_mirrors(self):
        cases=[]
        def check(e, error=None, kind='bath', **extra):
            raw=dict(id='run:0',kind=kind,host=dict(floor='room') if kind=='bath_floor' else dict(wall='south',side='left'),at=[8,8] if kind=='bath_floor' else 8,elements=[e],**extra)
            value=copy.deepcopy(raw)
            self.assertEqual(runs.record_error(value),error)
            cases.append(dict(raw=raw,value=value,error=error))
            return value
        for e in [dict(type='shower'),dict(type='shower',variant='walk_in'),dict(type='tub',shower='glass')]:
            for key,default,other,words in [('tile_top','ceiling','glass','Choose ceiling or glass for the tile top.'),('frame','none','framed','Choose frameless, semi-frameless or framed for the shower frame.'),('frame','none','semi','Choose frameless, semi-frameless or framed for the shower frame.'),('trim','bullnose','metal','Choose bullnose, metal or none for the tile trim.'),('trim','bullnose','none','Choose bullnose, metal or none for the tile trim.')]:
                self.assertNotIn(key,check(dict(e,**{key:default}))['elements'][0])
                self.assertEqual(check(dict(e,**{key:other}))['elements'][0][key],other)
                check(dict(e,**{key:'invalid'}),words)
        for key in ['tile_top','frame','trim']:
            for e in [dict(type='vanity'),dict(type='tub'),dict(type='tub',shower='head')]:
                check(dict(e,**{key:dict(tile_top='glass',frame='semi',trim='metal')[key]}),'Only a shower or tub with glass takes '+dict(tile_top='a tile top.',frame='a shower frame.',trim='a tile trim.')[key])
        for value in ['panel','door']:
            e=check(dict(type='shower',variant='walk_in',front=value))['elements'][0]
            self.assertEqual(e.get('front','panel'),value)
            if value=='panel':self.assertNotIn('front',e)
        check(dict(type='shower',variant='walk_in',front='bad'),'Choose panel or door for the walk-in front.')
        for e in [dict(type='shower'),dict(type='tub',shower='glass')]:check(dict(e,front='panel'),'Only a walk-in shower takes a front.')
        check(dict(type='shower'),materials=dict(pan=dict(color='#aaaaaa'),frame=dict(color='#111111')))
        for filler in ['left','right','back','none']:
            check(dict(type='freestanding_tub',filler=filler),kind='bath_floor')
        check(dict(type='freestanding_tub',filler='bad'),'Choose left, right, back or none for the tub filler.',kind='bath_floor')
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){const v=structuredClone(c.raw);assert.equal(r.recordError(v),c.error);if(!c.error)assert.deepEqual(v,c.value);}
""",dict(cases=cases)),0)
        b=building();b['rooms']=[dict(id='room',level='ground',polygon=[[0,0],[24,0],[24,24],[0,24]])]
        r=check(dict(type='freestanding_tub',filler='back'),kind='bath_floor')
        f=runs.island_frame(b,r);self.assertEqual(f['counter']['lo'],[0,-10/12]);self.assertEqual(f['counter']['hi'],[5.5,32/12])
        self.assertEqual(node(r"""
const {islandFrame}=await import(file('static/twin/kitchen_runs.js'));assert.deepEqual(islandFrame(config.b,config.r),config.f);
""",dict(b=b,r=r,f=f)),0)

    def test_overlapping_island_storage_ends(self):
        b=building();b['rooms']=[dict(id='room',level='ground',polygon=[[0,0],[24,0],[24,24],[0,24]])]
        for width in (24,29.25,30,36):
            r=dict(id='run:0',kind='island',host=dict(floor='room'),at=[10,10],faces='both',ends=dict(left='cabinet',right='shelves',depth_in=15),elements=[dict(type='base',width_in=width)])
            issues=[i for i in runs.run_fit(b,r) if i['message'].startswith('End cabinets need')]
            self.assertEqual([i['message'] for i in issues],[f'End cabinets need {runs._round_tenth(30-width):g} in more island length.'] if width<30 else [])
            self.assertEqual(node(r"""
const {runFit,islandBackSpan,kitchenRun}=await import(file('static/twin/kitchen_runs.js'));
assert.deepEqual(runFit(config.b,config.r).filter(i=>i.message.startsWith('End cabinets need')),config.issues);
assert.ok(islandBackSpan(kitchenRun(config.r)).width>=0);
""",dict(b=b,r=r,issues=issues)),0)

    def test_tiny_island_rear_span_mirrors(self):
        b=building();b['rooms']=[dict(id='room',level='ground',polygon=[[0,0],[24,0],[24,24],[0,24]])]
        cases=[]
        message='The space between the end cabinets is under 6 in; no back cabinet fits.'
        for width in (24,24.125,25,29.999,30,31):
            for custom in (False,True):
                r=dict(id='run:0',kind='island',host=dict(floor='room'),at=[10,10],faces='both',
                       ends=dict(left='cabinet',right='shelves',depth_in=12),elements=[dict(type='base',width_in=width)],
                       back=dict(depth_in=12,**(dict(elements=[dict(type='base',width_in=9)]) if custom else {})))
                self.assertIsNone(runs.run_error(b,r))
                self.assertEqual([i for i in runs.run_fit(b,r) if i['message']==message],
                                 [dict(element=None,kind='end',message=message)] if 24<width<30 else [])
                cases.append(shared_case(b,r))
        self.assertEqual(compare_node(cases),0)

    def test_walk_in_door_swing_mirrors(self):
        b=joined_building()
        b['walls'].append(dict(id='obstacle',level='ground',thickness=.5,**{'from':[0,4.25],'to':[18,4.25]}))
        r=record(at=5);r.update(kind='bath',elements=[dict(type='shower',variant='walk_in',front='door')]);b['runs']=[r]
        self.assertTrue(any(i['message']=='The shower door needs 30 in to swing open.' for i in runs.run_fit(b,r)))
        self.assertEqual(compare_node([shared_case(b,r)]),0)
        del r['elements'][0]['front']
        self.assertFalse(any('swing open' in i['message'] for i in runs.run_fit(b,r)))
        self.assertEqual(compare_node([shared_case(b,r)]),0)

    def test_runs_reach_outside_corners_without_changing_other_wall_face_users(self):
        from services.twin_room_fireplaces import room_fireplace_frame
        cases=[]; placements=[]
        for side in ('left','right'):
            inward=1 if side=='left' else -1
            for end in ('start','end'):
                x=0 if end=='start' else 10
                for join in ('far','near','free'):
                    b=dict(id='demo',levels=[dict(id='ground',elevation=0,ceiling=9)],
                           rooms=[dict(id='room',level='ground',polygon=[[-2,-8],[12,-8],[12,8],[-2,8]])],
                           walls=[dict(id='south',level='ground',thickness=4/12,**{'from':[0,0],'to':[10,0]})],
                           openings=[],fireplaces=[],runs=[])
                    if join!='free':
                        b['walls'].append(dict(id='return',level='ground',thickness=4/12,
                                              **{'from':[x,0],'to':[x,inward*(-4 if join=='far' else 4)]}))
                    clearance=-2/12 if join=='far' else 2/12 if join=='near' else 0
                    boundary=x+(clearance if end=='start' else -clearance)
                    for faces in ('front','end'):
                        lo=boundary if end=='start' else boundary-2
                        r=record(side=side,at=lo+(2 if side=='left' else 0))
                        r['elements']=[dict(type='pantry',width_in=24,faces=faces,upper=dict(type='none'))]
                        f=runs.run_frame(b,r)
                        self.assertAlmostEqual(f['line'][end],boundary)
                        self.assertFalse(any(i['kind']=='wall_end' for i in runs.run_fit(b,r)))
                        self.assertEqual(runs.run_corners(b),[])
                        cases.append(shared_case(b,r))
                        r['at']+=(-1 if end=='start' else 1)*.5/12
                        self.assertEqual([i for i in runs.run_fit(b,r) if i['kind']=='wall_end'],
                                         [dict(element=0,kind='wall_end',overrun_in=.5,message='Pantry runs 0.5 in past the wall end.')])
                        cases.append(shared_case(b,r))
                    # The shared API and both fireplace placements retain their old clearances.
                    host=dict(wall='south',side=side)
                    old_boundary=x+(2/12 if end=='start' else -2/12) if join=='near' else x
                    self.assertAlmostEqual(wall_face_line(b,host)[end],old_boundary)
                    self.assertAlmostEqual(wall_face_frame(b,host,5)[end],old_boundary)
                    for placement in ('breast','flush'):
                        fp=dict(host=host,at=5,placement=placement)
                        expected=x+((2/12 if end=='start' else -2/12) if join!='free' and (join=='near' or placement=='flush') else 0)
                        self.assertAlmostEqual(room_fireplace_frame(b,fp)[end],expected)
                        placements.append(dict(building=b,fp=fp,frame=room_fireplace_frame(b,fp)))
                    for kind in ('built_in','bath'):
                        r=record(side=side,at=5);r.update(kind=kind,fill=True,elements=[dict(type='cabinet' if kind=='built_in' else 'vanity')])
                        span=runs.run_span(b,r)
                        self.assertAlmostEqual(span['lo_ft' if end=='start' else 'hi_ft'],boundary)
                        cases.append(shared_case(b,r))
                    f=runs.run_frame(b,record(side=side,at=5))
                    placements.append(dict(building=b,record=record(side=side,at=5),
                        default=runs.default_run_at(b,'south',side,2),
                        slide=[f['line']['start']+(3 if side=='left' else 0),
                               f['line']['end']-(0 if side=='left' else 3)]))
        self.assertEqual(compare_node(cases),0)
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
const {roomFireplaceFrame}=await import(file('static/twin/room_fireplaces.js'));
for(const c of config.cases){
 if(c.fp)assert.deepEqual(JSON.parse(JSON.stringify(roomFireplaceFrame(c.building,c.fp))),c.frame);
 else{
  assert.equal(r.defaultRunAt(c.building,'south',c.record.host.side,2),c.default);
  assert.deepEqual([-100,100].map(at=>r.runSlideAt(c.record,r.runFrame(c.building,c.record),at)),c.slide);
 }
}
""",dict(cases=placements)),0)

    def test_end_pantry_fillers_and_hutch_mirrors(self):
        cases=[]
        def check(elements,error=None,**fields):
            raw=dict(record(),elements=elements,**fields); value=copy.deepcopy(raw)
            self.assertEqual(runs.record_error(value),error)
            cases.append(dict(raw=raw,value=value,error=error))
            return runs.kitchen_run(value) if error is None else None
        for width in (6,9,36):
            for faces in ('front','end'):
                p=check([dict(type='pantry',width_in=width,faces=faces)])
                self.assertEqual(p['elements'][0].get('faces','front'),faces)
                if faces=='front':self.assertNotIn('faces',cases[-1]['value']['elements'][0])
        for width in (5,37):check([dict(type='pantry',width_in=width)],'Choose a Pantry width from 6 to 36 in.')
        check([dict(type='base',faces='end')],'Only a pantry can face the end.')
        check([dict(type='base'),dict(type='pantry',faces='end'),dict(type='base')],'Only the first or last element can face the end.')
        check([dict(type='pantry',faces='end')],'Only a pantry can face the end.',kind='built_in')
        p=check([dict(type='filler')]);self.assertEqual(p['elements'][0]['upper'],dict(type='filler'))
        for upper in ('filler','none','cabinet','glass','shelf','stacked','niche','floating_shelf'):
            p=check([dict(type='filler',width_in=36,upper=dict(type=upper))])
            self.assertEqual(p['elements'][0]['upper'],dict(type=upper))
        self.assertEqual(runs.ELEMENT_TYPES['filler']['uppers'],('filler','none','cabinet','glass','shelf','stacked','niche','floating_shelf'))
        for kind in ('kitchen','built_in','bath'):
            for width in (1,96):check([dict(type='filler',width_in=width)],kind=kind)
            check([dict(type='filler',width_in=97)],'Choose a Filler width from 1 to 96 in.',kind=kind)
        for upper in ('cabinet','glass','stacked'):
            p=check([dict(type='base',upper=dict(type=upper,hutch=True))]);self.assertTrue(p['elements'][0]['upper']['hutch'])
        for kind,typ in (('kitchen','sink'),('built_in','cabinet'),('bath','vanity'),('island','base')):
            fields=dict(kind=kind)
            if kind=='island':fields.update(host=dict(floor='room'),at=[5,5])
            check([dict(type=typ,upper=dict(type='cabinet',hutch=True))],'A hutch stands on a base cabinet.',**fields)
        for upper in ('none','shelf','niche','floating_shelf'):
            check([dict(type='base',width_in=36,upper=dict(type=upper,hutch=True))],'A hutch goes under a cabinet, glass or stacked upper.')
        p=check([dict(type='base',upper=dict(type='hutch'))]);self.assertEqual(p['elements'][0]['upper'],dict(type='cabinet',hutch=True))
        p=check([dict(type='base',upper=dict(type='hutch')),dict(type='base',upper=dict(type='stacked'))]);self.assertEqual(p['elements'][0]['upper'],dict(type='stacked',hutch=True))
        check([dict(type='base',upper=dict(type='cabinet',hutch=False))])
        self.assertNotIn('upper',cases[-1]['value']['elements'][0])
        self.assertEqual(node(r'''
const r=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){const v=structuredClone(c.raw);assert.equal(r.recordError(v),c.error);assert.deepEqual(v,c.value);}
assert.deepEqual(r.ELEMENT_TYPES.filler.uppers,['filler','none','cabinet','glass','shelf','stacked','niche','floating_shelf']);
assert.ok(!r.ELEMENT_TYPES.base.uppers.includes('hutch'));
''',dict(cases=cases)),0)

    def test_turned_pantry_extension_refusal_mirrors(self):
        b=joined_building(); cases=[]
        message="A turned pantry can't face an extension; remove the extension or face it front."
        for end in ('start','end'):
            for index in (0,1):
                for faces in ('front','end'):
                    elements=[dict(type='base',width_in=24),dict(type='base',width_in=24)]
                    elements[index]=dict(type='pantry',width_in=9,faces=faces)
                    raw=dict(record(),elements=elements,extension=dict(end=end,length_in=12))
                    error=message if faces=='end' and index==(0 if end=='start' else 1) else None
                    self.assertEqual(runs.record_error(copy.deepcopy(raw)),error)
                    self.assertEqual(runs.run_error(b,raw),error)
                    cases.append(dict(raw=raw,error=error))
            raw=dict(record(),elements=[dict(type='pantry',faces='end')],extension=dict(end=end,length_in=12))
            self.assertEqual(runs.record_error(copy.deepcopy(raw)),message)
            self.assertEqual(runs.run_error(b,raw),message)
            cases.append(dict(raw=raw,error=message))
        self.assertEqual(node(r'''
const r=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){
 assert.equal(r.recordError(structuredClone(c.raw)),c.error);
 assert.equal(r.runError(config.b,c.raw),c.error);
}
''',dict(b=b,cases=cases)),0)

    def test_turned_pantry_corner_refusal_and_shallow_end_warning_mirrors(self):
        b=joined_building()
        b['runs']=[record(at=-2.75),dict(record('west',at=11.75),id='run:1',elements=[dict(type='pantry',width_in=9,faces='end')])]
        message="A turned pantry can't share a corner; turn the corner off or face it front."
        self.assertEqual(runs.run_error(b,b['runs'][1]),message)
        self.assertEqual(runs.run_error(b,b['runs'][0]),message)
        cases=[]
        for faces in ('front','both'):
            for side in ('left','right'):
                r=dict(record(),kind='island',host=dict(floor='room'),at=[9,6],faces=faces,seating=dict(side='none'),ends={side:'cabinet'})
                f=runs.run_fit(b,r)
                self.assertEqual(any(i['message']==f'No room behind the front run for the {side} end cabinet; it needs 9 in of counter overhang.' for i in f),faces=='front')
                cases.append(dict(record=r,fit=f))
        self.assertEqual(node(r'''
const r=await import(file('static/twin/kitchen_runs.js'));
assert.equal(r.runError(config.b,config.b.runs[1]),config.message);assert.equal(r.runError(config.b,config.b.runs[0]),config.message);
for(const c of config.cases)assert.deepEqual(r.runFit(config.b,c.record),c.fit);
''',dict(b=b,message=message,cases=cases)),0)

    def test_storage_end_shallow_zone_uses_rear_doors_or_seating_edge_mirrors(self):
        b=joined_building(); cases=[]
        for faces in ('front','both'):
            for depth in (9,12,24):
                for overhang in (None,6,9.75,12):
                    for kind in ('cabinet','shelves'):
                        r=dict(id='run:0',kind='island',host=dict(floor='room'),at=[9,6],faces=faces,
                               back=dict(depth_in=depth) if faces=='both' else {},
                               seating=dict(side='none') if overhang is None else dict(side='back',overhang_in=overhang),
                               ends=dict(left=kind,right=kind,depth_in=15),elements=[dict(type='base',width_in=48)]*2)
                        f=runs.island_frame(b,r); fit=runs.run_fit(b,r)
                        zone_end=f['box']['hi'][1] if faces=='both' and overhang is None else f['counter']['hi'][1]
                        zone_in=zone_end*12-24-(.75 if faces=='front' else 0)
                        warnings=[i for i in fit if i['message'].startswith('No room behind the front run')]
                        self.assertEqual([i['message'] for i in warnings],[
                            f'No room behind the front run for the {side} end cabinet; it needs 9 in of counter overhang.'
                            for side in ('left','right')] if zone_in<9-1e-6 else [])
                        self.assertEqual(f['box']['hi'][1],(24+(depth if faces=='both' else 0))/12)
                        self.assertEqual(f['counter']['hi'][1],f['box']['hi'][1]+(1.5 if overhang is None else overhang)/12)
                        cases.append(dict(building=b,record=r,fit=fit,frame=f))
        self.assertEqual(node(r'''
const {runFit,islandFrame}=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){assert.deepEqual(runFit(c.building,c.record),c.fit);assert.deepEqual(islandFrame(c.building,c.record),c.frame);}
''',dict(cases=cases)),0)

    def test_storage_ends_squeeze_custom_back_fit_mirrors(self):
        b=joined_building(); cases=[]
        for ends in ({'left':'cabinet','right':'shelves','depth_in':15},
                     {'left':'cabinet','right':'panel','depth_in':15},
                     {'left':'panel','right':'shelves','depth_in':15}, {}):
            span=96-15*sum(ends.get(side) in ('cabinet','shelves') for side in ('left','right'))
            for depth in (9,12,24):
                for width in (span,span-6.25,96):
                    r=dict(record(),kind='island',host=dict(floor='room'),at=[9,6],faces='both',
                           elements=[dict(type='base',width_in=48)]*2,ends=ends,
                           back=dict(depth_in=depth,elements=[dict(type='base',width_in=width/2)]*2))
                    self.assertIsNone(runs.run_error(b,r))
                    fit=runs.run_fit(b,r); back=[i for i in fit if i['message'].startswith('Back row ')]
                    delta=width-span
                    inches=6.3 if delta==-6.25 else abs(delta)
                    expected=[] if not delta else [dict(element=None,kind='overrun' if delta>0 else 'underfill',
                        overrun_in=inches,message=f"Back row {'runs' if delta>0 else 'is'} {inches:g} in {'past' if delta>0 else 'short of'} the {'space between the end cabinets' if ends else 'island box'}.")]
                    self.assertEqual(back,expected)
                    self.assertFalse(any(i['kind']=='end' for i in fit))
                    cases.append(dict(record=r,fit=fit))
        invalid=dict(r,back=dict(depth_in=8.999))
        self.assertEqual(runs.record_error(copy.deepcopy(invalid)),'Choose a back depth from 9 to 24 in.')
        self.assertEqual(node(r'''
const r=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases)assert.deepEqual(r.runFit(config.b,c.record),c.fit);
assert.equal(r.recordError(config.invalid),'Choose a back depth from 9 to 24 in.');
''',dict(b=b,cases=cases,invalid=invalid)),0)

    def test_7b_copy_fixes(self):
        cases=[]
        for kind in ['drawers','tower','knee','filler']:
            raw=dict(record(),kind='bath',elements=[dict(type=kind,faucet_model='demo')]);value=copy.deepcopy(raw)
            error='Only a vanity or tub takes a faucet model.'
            self.assertEqual(runs.record_error(value),error)
            cases.append(dict(raw=raw,value=value,error=error))
        raw=dict(id='run:0',kind='bath_floor',host=dict(floor='room'),at=[9,6],elements=[dict(type='freestanding_tub',filler='none',faucet_model='demo')])
        value=copy.deepcopy(raw);self.assertIsNone(runs.record_error(value));self.assertNotIn('faucet_model',value['elements'][0])
        cases.append(dict(raw=raw,value=value,error=None))
        b=building();bath=dict(id='run:1',kind='bath',host=dict(wall='middle',side='left'),at=8,elements=[dict(type='vanity')])
        tub=dict(id='run:0',kind='bath_floor',host=dict(floor='left'),at=[7,8],elements=[dict(type='freestanding_tub')])
        b['runs']=[bath,tub]
        self.assertTrue(any('a bathroom run' in i['message'] for i in runs.run_fit(b,tub)))
        self.assertEqual(compare_node([shared_case(b,tub)]),0)
        self.assertEqual(node(r'''
const f=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){const value=structuredClone(c.raw);assert.equal(f.recordError(value),c.error);assert.deepEqual(value,c.value);}
''',dict(cases=cases)),0)

    def test_freestanding_tub_contract_and_floor_frames(self):
        base=dict(id='run:0',kind='bath_floor',host=dict(floor='room'),at=[9,6],elements=[dict(type='freestanding_tub')])
        cases=[]
        def check(r,error=None):
            value=copy.deepcopy(r);self.assertEqual(runs.record_error(value),error)
            cases.append(dict(record=r,error=error,canonical=value if error is None else None))
            return value
        self.assertEqual(check(dict(base,rotation=360,materials={},elements=[dict(type='freestanding_tub',width_in=66,variant='oval',filler='left',model=None,faucet_model=None)])),base)
        for key,value in [('fill',False),('uppers',{}),('style',{}),('depth_in',32),('form','table'),('extra',True)]:
            check(dict(base,**{key:value}),'Choose valid freestanding tub settings.')
        check(dict(base,host=dict(wall='south',side='left')),'Choose valid freestanding tub settings.')
        check(dict(base,id='invalid'),'Choose a kitchen run id like run:0.')
        for elements in ([],[{},{}],None):check(dict(base,elements=elements),'A freestanding tub has one element.')
        for element,error in [
            ({'type':'tub'},'Choose valid freestanding tub settings.'),
            ({'width_in':53},'Choose a freestanding tub width from 54 to 72 in.'),
            ({'width_in':73},'Choose a freestanding tub width from 54 to 72 in.'),
            ({'variant':'bad'},'Choose oval or slipper for the tub shape.'),
            ({'filler':'bad'},'Choose left, right, back or none for the tub filler.'),
            ({'upper':{'type':'none'}},'Choose valid freestanding tub settings.'),
            ({'model':''},'Choose a Library model.'),({'faucet_model':3},'Choose a Library model.')]:
            check(dict(base,elements=[{**dict(type='freestanding_tub'),**element}]),error)
        check(dict(base,at=[0]),'Choose a finite [x, y] plan position for the tub.')
        check(dict(base,rotation='bad'),'Choose a finite tub rotation in degrees.')
        check(dict(base,materials=dict(tile=None)),'Choose null or a Library material for each freestanding tub material slot.')
        check(dict(base,materials=dict(fixture=42)),'Choose null or a Library material for each freestanding tub material slot.')
        for material in [None, {}, dict(id='floor'), dict(color='#abc'), dict(uv=dict(u=1,v=1,rot=270)), dict(id='floor',color='#abc',uv=dict(u=.25,v=.5,rot=90))]:
            canonical=check(dict(base,materials=dict(fixture=material)))
            if not material: self.assertNotIn('materials',canonical)
            if material and material.get('uv',{}).get('u')==1:
                self.assertEqual(canonical['materials']['fixture']['uv'],dict(u=0,v=0,rot=270))
        for material in [dict(extra=1), dict(id=''), dict(color=' '), dict(uv={}), dict(uv=dict(u=True,v=0,rot=0)), dict(uv=dict(u=2,v=0,rot=0)), dict(uv=dict(u=0,v=0,rot=45))]:
            check(dict(base,materials=dict(hardware=material)),'Choose null or a Library material for each freestanding tub material slot.')
        frames=[]
        for rotation in (0,90,37):
            for filler in ('left','right','none'):
                r=dict(base,rotation=rotation,elements=[dict(type='freestanding_tub',filler=filler)])
                b=joined_building();b['runs']=[r]
                f=runs.floor_piece_frame(b,r)
                self.assertEqual(f,runs.island_frame(b,r))
                self.assertAlmostEqual(f['counter']['hi'][0]-f['counter']['lo'][0],(66+(0 if filler=='none' else 10))/12)
                self.assertAlmostEqual(f['counter']['hi'][1]-f['counter']['lo'][1],32/12)
                self.assertIsNone(runs.run_frame(b,r));self.assertIsNone(runs.run_span(b,r));self.assertIsNone(runs.run_top(b,r))
                self.assertEqual(runs.run_corners(b),[]);self.assertEqual(runs.run_fit(b,r),[])
                frames.append(dict(building=b,record=r,frame=f,fit=[]))
        for at,kind in [([0,0],'room'),([9,1.4],'overlap')]:
            r=dict(base,at=at);b=joined_building();b['runs']=[r]
            fit=runs.run_fit(b,r);self.assertIn(kind,[i['kind'] for i in fit]);self.assertNotIn('walkway',[i['kind'] for i in fit])
            frames.append(dict(building=b,record=r,frame=runs.floor_piece_frame(b,r),fit=fit))
        b=joined_building();b['runs']=[base,dict(base,id='run:1',at=[10,6])]
        self.assertTrue(any(i['kind']=='overlap' for i in runs.run_fit(b,base)))
        frames.append(dict(building=b,record=base,frame=runs.floor_piece_frame(b,base),fit=runs.run_fit(b,base)))
        wall=record(at=4)
        before=joined_building();after=copy.deepcopy(before);after['runs']=[base]
        self.assertEqual(runs.default_run_at(before,'south','left',3),runs.default_run_at(after,'south','left',3))
        self.assertEqual(runs.run_corners(before),runs.run_corners(after))
        self.assertEqual(runs.run_fit(before,wall),runs.run_fit(after,wall))
        self.assertEqual(runs.run_upper_cuts(before,wall),runs.run_upper_cuts(after,wall))
        self.assertEqual(node(r'''
const r=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){const v=structuredClone(c.record);assert.equal(r.recordError(v),c.error);if(!c.error)assert.deepEqual(v,c.canonical);}
assert.equal(r.floorPiece({kind:'bath_floor'}),true);assert.equal(r.floorPiece({kind:'island'}),true);assert.equal(r.floorPiece({kind:'bath'}),false);
assert.equal(r.islandFrame,r.floorPieceFrame);
const before=structuredClone(config.frames[0].building),after=structuredClone(before);before.runs=[];assert.equal(r.defaultRunAt(before,'south','left',3),r.defaultRunAt(after,'south','left',3));
for(const c of config.frames){assert.deepEqual(r.floorPieceFrame(c.building,c.record),c.frame);assert.deepEqual(r.runFit(c.building,c.record),c.fit);assert.equal(r.runFrame(c.building,c.record),null);assert.equal(r.runSpan(c.building,c.record),null);assert.equal(r.runTop(c.building,c.record),null);assert.deepEqual(r.runCorners(c.building),[]);}
''',dict(cases=cases,frames=frames)),0)

    def test_shower_door_glass_side_insets_mirrored(self):
        cases=[]
        for width in (32,34,48):
            for left_wall,right_wall in ((False,False),(True,False),(False,True),(True,True)):
                span=dict(lo_ft=0,hi_ft=width/12)
                frame=dict(line=dict(start=0 if left_wall else -1,end=width/12 if right_wall else width/12+1))
                expected=min(width-4,30,width-(.5 if left_wall else .375)-(.5 if right_wall else .375)-2)
                self.assertEqual(runs.shower_door_in(span,frame),expected)
                cases.append(dict(span=span,frame=frame,expected=expected))
        self.assertEqual(node(r"""
const {showerDoorIn}=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases)assert.equal(showerDoorIn(c.span,c.frame),c.expected);
""",dict(cases=cases)),0)

    def test_wet_neighbour_bands_and_flush_plate_mirrors(self):
        cases=[]
        side_message='Under 15 in from the toilet centre to the side.'
        for neighbour in [dict(type='tub',width_in=60),dict(type='shower',width_in=48),
                          dict(type='tower',width_in=18),dict(type='vanity',width_in=36),
                          dict(type='tub',variant='drop_in',width_in=60)]:
            for distance in (14,15):
                for reverse in (False,True):
                    b=joined_building();width=2*distance+neighbour['width_in']
                    # A legal fill record can be squeezed below its minimum;
                    # its fit warnings must still protect the toilet's sides.
                    b['openings']=[dict(id='d1',wall='before',kind='door',at=5.5,width=1),
                                   dict(id='d2',wall='after',kind='door',at=width/12-6+.5,width=1)]
                    elements=[dict(type='toilet'),copy.deepcopy(neighbour)]
                    if reverse: elements.reverse()
                    r=dict(record(at=2),kind='bath',fill=True,elements=elements);b['runs']=[r]
                    f=runs.run_frame(b,r);toilet=next(s for s in f['elements'] if s['type']=='toilet')
                    self.assertAlmostEqual((toilet['hi_ft']-toilet['lo_ft'])*6,distance)
                    warnings=[i for i in runs.run_fit(b,r) if i['element']==toilet['index'] and i['message']==side_message]
                    self.assertEqual(bool(warnings),distance==14 and neighbour.get('variant')!='drop_in')
                    cases.append(shared_case(b,r))
        for element,top in [(dict(type='toilet'),30),(dict(type='toilet',variant='wall_hung'),48),
                            (dict(type='tub',variant='drop_in'),34),(dict(type='tub'),84),(dict(type='shower'),102)]:
            for sill in (top-1,top):
                b=joined_building();r=dict(record(at=8),kind='bath',elements=[element]);b['runs']=[r]
                if element['type']=='shower': b['levels'][0]['ceiling']=top/12
                b['openings']=[dict(id='win',wall='south',kind='window',at=6.5,width=3,sill=sill/12,head=(top+12)/12)]
                self.assertEqual(any(i['kind']=='window' for i in runs.run_fit(b,r)),sill<top)
                cases.append(shared_case(b,r))
        # A wall 14.5 in from centre, outside a 29 in fill-compressed slot:
        # it crosses the side strip without entering the front strip.
        b=joined_building();r=dict(record(at=1),kind='bath',fill=True,elements=[dict(type='toilet')]);b['runs']=[r]
        b['openings']=[dict(id='d1',wall='before',kind='door',at=5.5,width=1),
                       dict(id='d2',wall='south',kind='door',at=29/12+.5,width=1)]
        f=runs.run_frame(b,r);s=f['elements'][0];center=(s['lo_ft']+s['hi_ft'])/2
        x=f['face'][0]+center-f['start_ft']+14.5/12+.1
        y=f['face'][1]+28/12+1/12
        b['walls'].append(dict(id='isolated',level='ground',**{'from':[x,y],'to':[x,y+1]},thickness=.2))
        self.assertEqual([i['message'] for i in runs.run_fit(b,r) if i['kind']=='clearance'],[side_message])
        cases.append(shared_case(b,r))
        for bottom,variant,upper,warn in [(40,'wall_hung','medicine',True),(45,'wall_hung','medicine',True),
                                          (46,'wall_hung','medicine',False),(40,'floor','medicine',False),
                                          (40,'wall_hung','shelf',False)]:
            b=joined_building();r=dict(record(at=8),kind='bath',uppers=dict(bottom_in=bottom),
                elements=[dict(type='toilet',variant=variant,upper=dict(type=upper))]);b['runs']=[r]
            self.assertEqual(any(i['kind']=='clearance' and i['message']=='The medicine cabinet covers the flush plate.' for i in runs.run_fit(b,r)),warn)
            cases.append(shared_case(b,r))
        self.assertEqual(compare_node(cases),0)

    def test_bath_wet_clearance_boundaries(self):
        cases=[]
        def check(typ,front=None,side=None,variant=None,expected=(),width=None):
            b=joined_building();e=dict(type=typ)
            if variant: e['variant']=variant
            if width: e['width_in']=width
            r=dict(record(at=8),kind='bath',elements=[e]);b['runs']=[r]
            f=runs.run_frame(b,r);p=runs.kitchen_run(r);depth=runs.bath_element_depth(p,p['elements'][0])/12
            if front is not None:
                y=.25+depth+front/12+.2
                b['walls'].append(dict(id='front',level='ground',**{'from':[0,y],'to':[18,y]},thickness=.4))
            if side is not None:
                span=f['elements'][0];center=(span['lo_ft']+span['hi_ft'])/2
                x=f['face'][0]+center-f['start_ft']+side/12+.2
                b['walls'].append(dict(id='side',level='ground',**{'from':[x,0],'to':[x,8]},thickness=.4))
            fit=runs.run_fit(b,r)
            self.assertEqual([i['message'] for i in fit if i['kind']=='clearance'],list(expected),fit)
            cases.append(shared_case(b,r))
        check('toilet',front=20,expected=['Under 21 in of space in front of the toilet.'])
        check('toilet',front=21)
        check('toilet',side=14,expected=['Under 21 in of space in front of the toilet.','Under 15 in from the toilet centre to the side.'])
        check('toilet',side=15)
        check('shower',front=29,expected=['The shower door needs 30 in to swing open.'])
        check('shower',front=30)
        check('shower',front=27,width=32,expected=['The shower door needs 28 in to swing open.'])
        check('shower',front=28,width=32)
        check('shower',front=20,variant='walk_in')
        check('toilet');check('shower')
        # A deep shower elsewhere in a mixed run must not move the vanity's
        # clearance origin outwards to the shower front.
        b=joined_building();r=dict(record(at=10),kind='bath',elements=[dict(type='vanity'),dict(type='shower',depth_in=60)])
        b['runs']=[r];b['walls'].append(dict(id='front',level='ground',**{'from':[13,3.75],'to':[16,3.75]},thickness=.4))
        self.assertTrue(any(i['element']==0 and i['kind']=='clearance' for i in runs.run_fit(b,r)))
        cases.append(shared_case(b,r))
        self.assertEqual(compare_node(cases),0)

    def test_bath_wet_contract(self):
        cases=[]; frames=[]
        def check(e,error=None):
            src=dict(record(at=8),kind='bath',elements=[e]); value=copy.deepcopy(src)
            self.assertEqual(runs.record_error(value),error,src)
            cases.append(dict(source=src,value=value,error=error)); return value
        for typ,lo,hi,default,variants in [('toilet',30,36,30,['floor','wall_hung']),('tub',54,72,60,['alcove','drop_in']),('shower',32,72,48,['alcove','walk_in'])]:
            for width in (lo,hi,default,lo-1,hi+1,True,None):
                check(dict(type=typ,width_in=width),None if type(width) in (int,float) and lo<=width<=hi else f'Choose a {typ.capitalize()} width from {lo} to {hi} in.')
            for variant in variants+['bad']:
                check(dict(type=typ,variant=variant),None if variant in variants else f'Choose a valid {typ.capitalize()} variant.')
            for variant in variants:
                r=check(dict(type=typ,variant=variant,model='fixture')); b=joined_building(); b['runs']=[r]
                frames.append(shared_case(b,r))
            check(dict(type=typ,sinks=1),'Only a vanity takes a sink.')
        for typ,lo,hi,default in [('tub',30,32,30),('shower',32,60,36)]:
            for depth in (lo,hi,default,lo-1,hi+1,True,None):
                v=check(dict(type=typ,depth_in=depth),None if type(depth) in (int,float) and lo<=depth<=hi else f'Choose a {typ} depth from {lo} to {hi} in.')
                if depth==default: self.assertNotIn('depth_in',v['elements'][0])
        check(dict(type='vanity',depth_in=21),'Only a tub or shower takes a depth.')
        check(dict(type='toilet',shower='head'),'Only a tub takes a shower.')
        check(dict(type='tub',shower='bad'),'Choose none, head or glass for the tub shower.')
        check(dict(type='tub',variant='drop_in',shower='head'),'A drop-in tub cannot take a shower.')
        check(dict(type='shower',glass_side='right'),'Only a walk-in shower takes a glass side.')
        check(dict(type='vanity',glass_side='right'),'Only a walk-in shower takes a glass side.')
        check(dict(type='shower',variant='walk_in',glass_side='bad'),'Choose left or right for the glass side.')
        check(dict(type='shower',faucet_model='spout'),'Only a vanity or tub takes a faucet model.')
        for shower in ('none','head','glass'): check(dict(type='tub',shower=shower,faucet_model='spout'))
        for side in ('left','right'): check(dict(type='shower',variant='walk_in',glass_side=side))
        for e in [dict(type='toilet',variant='floor'),dict(type='tub',depth_in=30,shower='none'),dict(type='shower',variant='walk_in',depth_in=36,glass_side='left')]:
            v=check(e)['elements'][0]
            for k in ('depth_in','shower','glass_side'): self.assertNotIn(k,v)
        for typ in ('toilet','tub','shower'):
            b=joined_building();r=check(dict(type=typ));b['runs']=[r]
            b['openings']=[dict(id='win',kind='window',wall='south',at=6.5,width=3,sill=1,head=2)]
            self.assertTrue(any(i['kind']=='window' for i in runs.run_fit(b,r))); frames.append(shared_case(b,r))
        presets=[]
        for name,typ in [('toilet','toilet'),('alcove_tub','tub'),('walk_in_shower','shower'),('tub_shower','tub')]:
            b=joined_building();r=runs.bath_preset(b,'south','left',name,8)[0];self.assertEqual(r['elements'][0]['type'],typ);presets.append([name,r])
        self.assertEqual(compare_node(frames),0)
        depths=[]
        for e,depth in [(dict(type='toilet'),28),(dict(type='toilet',variant='wall_hung'),22),(dict(type='tub'),30),(dict(type='shower',depth_in=60),60),(dict(type='vanity'),22)]:
            r=dict(record(),kind='bath',elements=[e]);p=runs.kitchen_run(r)
            self.assertEqual(runs.bath_element_depth(p,p['elements'][0]),depth);self.assertEqual(runs.run_depth(r),max(22,depth));depths.append([r,depth])
        self.assertEqual(node(r'''
const r=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){const v=structuredClone(c.source);assert.equal(r.recordError(v),c.error);if(!c.error)assert.deepEqual(v,c.value);}
for(const [name,want] of config.presets)assert.deepEqual(r.bathPreset(config.b,'south','left',name,8),[want]);
assert.equal(r.bathPreset(config.b,'south','left','bad'),'Choose single_vanity, double_vanity, vanity_tower, toilet, alcove_tub, walk_in_shower or tub_shower.');
for(const [v,d] of config.depths){const p=r.kitchenRun(v);assert.equal(r.bathElementDepth(p,p.elements[0]),d);assert.equal(r.runDepth(v),Math.max(22,d));}
''',dict(cases=cases,presets=presets,b=joined_building(),depths=depths)),0)

    def test_fill_refusal_names_the_run_kind_in_both_mirrors(self):
        cases=[]
        for kind,typ,position in [('bath','vanity','bathroom'),('built_in','cabinet','built-in')]:
            b=joined_building()
            r=dict(record(at=8),kind=kind,fill=True,elements=[dict(type=typ,width_in=36)])
            b['runs']=[r,dict(record(at=9.5),id='run:1',kind='built_in',elements=[dict(type='cabinet',width_in=36)])]
            issue=next(i for i in runs.run_fit(b,r) if i['kind']=='fill')
            self.assertEqual(issue['message'],f'No free span at the {position} position.')
            cases.append(shared_case(b,r))
        self.assertEqual(compare_node(cases),0)

    def test_bath_lights_contract_mirrors(self):
        cases=[]
        def check(lights, error=None, upper='mirror'):
            src=dict(record(),kind='bath',elements=[dict(type='vanity',upper=dict(type=upper,lights=lights))])
            value=copy.deepcopy(src)
            self.assertEqual(runs.record_error(value),error,src)
            cases.append(dict(source=src,value=value,error=error))
            return value
        for style in ('sconces','bar','pendants'):
            lights=dict(style=style,entity='light.bath_vanity',ids=['fixture:one','fixture:two'])
            self.assertEqual(check(lights)['elements'][0]['upper']['lights'],lights)
        check(dict(style='candles',entity='light.bath',ids=[]),'Choose sconces, bar or pendants for the lights.')
        for upper in ('medicine','shelf','none'):
            check(dict(style='bar',entity='light.bath',ids=[]),'Lights go on a mirror.',upper)
        for entity in ('switch.bath','light.','light.Bad','light.bad\n',None,3):
            check(dict(style='bar',entity=entity,ids=[]),'Choose a light entity for the mirror lights.')
        for ids in ('fixture:one',[3],None):
            check(dict(style='bar',entity='light.bath',ids=ids),'Choose fixture ids for the mirror lights.')
        check(None,'Choose sconces, bar or pendants for the lights.')
        self.assertEqual(node(r"""
const {recordError}=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){const v=structuredClone(c.source);assert.equal(recordError(v),c.error);if(!c.error)assert.deepEqual(v,c.value);}
""",dict(cases=cases)),0)

    def test_bath_contract_mirrors(self):
        cases=[]
        def check(extra, error=None, element=None):
            src=dict(record(),kind='bath',elements=[element or dict(type='vanity')],**extra)
            value=copy.deepcopy(src)
            self.assertEqual(runs.record_error(value),error,src)
            cases.append(dict(source=src,error=error,value=value))
            return value
        for typ,lo,hi,default,variants in [('vanity',18,72,36,['doors','drawers','open','floating']),
                ('vessel_vanity',18,72,30,['doors','drawers','open','floating']),('drawers',12,36,18,[]),
                ('tower',12,24,18,['counter','floor']),('knee',24,48,30,[]),('filler',1,96,3,[])]:
            name={'vessel_vanity':'Vessel vanity','tower':'Linen tower','knee':'Makeup knee'}.get(typ,typ.capitalize())
            for width in [lo,hi,default,lo-1,hi+1,True,None]:
                check({},None if type(width) in (int,float) and lo<=width<=hi else f'Choose a {name} width from {lo} to {hi} in.',dict(type=typ,width_in=width))
            for variant in variants+['bad']:
                check({},None if variant in variants else f'Choose a valid {name} variant.',dict(type=typ,variant=variant))
            value=check({},element=dict(type=typ,width_in=default))
            self.assertNotIn('width_in',value['elements'][0])
        check(dict(counter_in=34,depth_in=21,fill=False,uppers=dict(bottom_in=40,top_in=84),style=dict(door='shaker',hardware='bar',toe_kick=True)),element=dict(type='vanity',variant='doors',sinks=1,upper=dict(type='mirror',frame='frameless',width_in=32,height_in=36)))
        for typ in ['vanity','vessel_vanity']:
            check({},'Choose a double vanity width of at least 60 in.',dict(type=typ,sinks=2))
            check({},element=dict(type=typ,width_in=60,sinks=2))
        for typ in ['base']:
            check({},'Choose a vanity, vessel vanity, drawers, tower, knee, toilet, tub, shower or filler.',dict(type=typ))
        for field in ['model','faucet_model','sinks']:
            check({},'Only a vanity or tub takes a faucet model.' if field=='faucet_model' else 'Only a vanity takes a sink.',dict(type='drawers',**{field:1 if field=='sinks' else 'invented'}))
        for field in ['face_frame','crown']:
            check(dict(style={field:False}),'Face frames and crown are for built-ins and kitchens.')
        for typ in ['mirror','medicine']:
            check({},'A mirror cannot be wider than its element.',dict(type='vanity',width_in=18,upper=dict(type=typ,width_in=20)))
            check({},element=dict(type='vanity',upper=dict(type=typ)))
            check({},element=dict(type='vanity',upper=dict(type=typ,model='invented-mirror')))
            check({},'Choose a Library model.',dict(type='vanity',upper=dict(type=typ,model='')))
        for key,lo,hi in [('counter_in',30,38),('depth_in',16,24)]:
            for value in [lo,hi,lo-1,hi+1,True,None]:
                label='counter height' if key=='counter_in' else 'depth'
                check({key:value},None if type(value) in (int,float) and lo<=value<=hi else f'Choose a bathroom {label} from {lo} to {hi} in.')
        for key,lo,hi in [('bottom_in',36,60),('top_in',66,96)]:
            for value in [lo,hi,lo-1,hi+1,True,None]:
                label='bottom' if key=='bottom_in' else 'top'
                check(dict(uppers={key:value}),None if type(value) in (int,float) and lo<=value<=hi else f'Choose a bathroom upper {label} from {lo} to {hi} in.')
        check(dict(fill='yes'),'Choose true or false for bathroom fill.')
        check(dict(top='ceiling'),'Choose valid bathroom settings.')
        check(dict(uppers=[]),'Choose valid bathroom upper settings.')
        check(dict(materials=dict(tile=dict(id='floor'))))
        check({},'Only a tub or shower takes a depth.',dict(type='vanity',depth_in=20))
        check({},'Choose 1 or 2 sinks.',dict(type='vanity',sinks=True))
        check({},'Choose frameless or framed for the mirror.',dict(type='vanity',upper=dict(type='mirror',frame='bad')))
        check({},'Choose surface or recessed for the medicine cabinet.',dict(type='vanity',upper=dict(type='medicine',mount='bad')))
        for typ,field,lo,hi in [('mirror','width_in',12,72),('mirror','height_in',18,48),('medicine','width_in',12,36),('medicine','height_in',20,36)]:
            subject='medicine cabinet' if typ=='medicine' else 'mirror';label='width' if field=='width_in' else 'height'
            check({},f'Choose a {subject} {label} from {lo} to {hi} in.',dict(type='vanity',upper=dict(type=typ,**{field:lo-1})))
        for key in ('model','faucet_model'):
            check({},'Choose a Library model.',dict(type='vanity',**{key:''}))
        check({},'Choose a Library model.',dict(type='vanity',upper=dict(type='mirror',model='')))
        self.assertEqual(node(r'''
const {recordError}=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){const r=structuredClone(c.source);assert.equal(recordError(r),c.error);if(!c.error)assert.deepEqual(r,c.value);}
''',dict(cases=cases)),0)

    def test_bath_fit_mirrors(self):
        b=joined_building();r=dict(record(at=8),kind='bath',elements=[dict(type='vanity')]);b['runs']=[r]
        b['openings']=[dict(id='win',wall='south',kind='window',at=6,width=4,sill=3.5,head=7)]
        self.assertTrue(any(i['kind']=='window' for i in runs.run_fit(b,r)))
        cases=[shared_case(b,r)]
        # An opposing island leaves only 12 inches in front of the vanity.
        b['runs'].append(dict(id='run:1',kind='island',host=dict(floor='room'),at=[12,4],elements=[dict(type='base',width_in=36),dict(type='base',width_in=36)]))
        self.assertTrue(any(i['kind']=='clearance' for i in runs.run_fit(b,r)))
        cases.append(shared_case(b,r))
        b['runs']=[r]
        # A fireplace projects into the clearance strip from a wall five feet away.
        b['joints'].extend([dict(id='fa',level='ground',at=[18,5]),dict(id='fb',level='ground',at=[0,5])])
        b['walls'].append(dict(id='fp-wall',level='ground',joints=['fa','fb'],thickness=.5))
        b['fireplaces']=[dict(id='fire:0',host=dict(wall='fp-wall',side='left'),at=6,width_ft=6,depth_ft=2)]
        self.assertTrue(any(i['kind']=='clearance' for i in runs.run_fit(b,r)))
        cases.append(shared_case(b,r))
        b['fireplaces']=[]
        b['runs'].append(dict(id='run:1',kind='bath',host=dict(wall='north',side='left'),at=6,depth_in=24,elements=[dict(type='tower',variant='floor')]))
        cases.append(shared_case(b,r))
        self.assertEqual(compare_node(cases),0)

    def test_bath_upper_defaults_and_backsplash_mirrors(self):
        cases=[]
        for width in (12,13,16,18,36,72):
            typ='drawers' if width<18 else 'vanity'
            for upper in ('mirror','medicine'):
                b=joined_building();r=dict(record(at=8),kind='bath',elements=[dict(type=typ,width_in=width,upper=dict(type=upper))]);b['runs']=[r]
                self.assertIsNone(runs.record_error(copy.deepcopy(r)))
                parsed=runs.kitchen_run(r)['elements'][0]['upper']
                self.assertEqual(parsed['width_in'],min(max(12,width-4),24 if upper=='medicine' else 68,width))
                cases.append(shared_case(b,r))
        for upper in ('mirror','medicine','shelf','none'):
            for bottom in (36,41.9,42):
                b=joined_building();r=dict(record(at=8),kind='bath',counter_in=38,uppers=dict(bottom_in=bottom),elements=[dict(type='vanity',upper=dict(type=upper))]);b['runs']=[r]
                issues=[i for i in runs.run_fit(b,r) if i['kind']=='uppers']
                self.assertEqual(issues,[dict(element=0,kind='uppers',message='The mirror starts below the backsplash. Raise the uppers bottom.')] if upper in ('mirror','medicine') and bottom<42 else [])
                cases.append(shared_case(b,r))
        self.assertEqual(compare_node(cases),0)

    def test_bath_clearance_boundary_mirrors(self):
        cases=[]
        for clearance in (21,20.9):
            b=joined_building();r=dict(record(at=5),kind='bath',elements=[dict(type='vanity')]);b['runs']=[r]
            f=runs.run_frame(b,r)
            y=f['face'][1]+(runs.run_depth(r)+clearance)/12+.25
            b['joints'].extend([dict(id='ca',level='ground',at=[0,y]),dict(id='cb',level='ground',at=[18,y])])
            b['walls'].append(dict(id='clearance-wall',level='ground',joints=['ca','cb'],thickness=.5))
            issues=[i for i in runs.run_fit(b,r) if i['kind']=='clearance']
            self.assertEqual(issues,[] if clearance==21 else [dict(element=0,kind='clearance',message='Under 21 in of space in front of the vanity.')])
            cases.append(shared_case(b,r))
        self.assertEqual(compare_node(cases),0)

    def test_task34_stacked_tall_and_glass_mirrors(self):
        cases=[]
        for kind,types in [('kitchen',['oven_tower','pantry','wine_column','base','fridge']),('built_in',['cabinet'])]:
            for typ in types:
                for glass in ('absent','solid','lower','top','both','bad',None,False,[],{}):
                    for upper_type in ('stacked','none'):
                        upper=dict(type=upper_type)
                        if glass!='absent': upper['glass']=glass
                        src=dict(record(),kind=kind,elements=[dict(type=typ,upper=upper)])
                        error=None if glass=='absent' else ('Glass doors are for stacked uppers; use the Glass upper for a single cabinet.' if upper_type!='stacked' else None if glass in ('solid','lower','top','both') else 'Choose solid, lower, top or both for stacked glass doors.')
                        if upper_type=='stacked' and glass=='lower' and typ in ('oven_tower','pantry','wine_column'):
                            error='Glass lower needs an upper cabinet below the stacked top; tall elements only take solid, top or both.'
                        value=copy.deepcopy(src)
                        actual=runs.record_error(value)
                        cases.append(dict(source=src,error=error,value=value))
                        with self.subTest(kind=kind,type=typ,upper=upper): self.assertEqual(actual,error)
                        if not actual and glass=='absent': self.assertNotIn('glass',runs.kitchen_run(value)['elements'][0]['upper'])
        self.assertEqual(node(r'''
const {recordError,ELEMENT_TYPES,kitchenRun}=await import(file('static/twin/kitchen_runs.js'));
for(const t of ['oven_tower','pantry','wine_column'])assert.deepEqual(ELEMENT_TYPES[t].uppers,['none','stacked']);
for(const c of config.cases){const r=structuredClone(c.source);assert.equal(recordError(r),c.error);if(!c.error)assert.deepEqual(r,c.value);}
''',dict(cases=cases)),0)

    def test_task34_squeezed_appliances_fit_mirrors(self):
        cases=[]
        for typ,variant,nominal,subject in [('oven_tower','double_oven',84,'ovens'),('oven_tower','oven_micro',72,'ovens'),('wine_column',None,84,'wine column')]:
            for ceiling in [78,80.5,81,90,96,98.5,99,100,102,108,120]:
                for model in [False,True]:
                    b=building();b['rooms'][0]['ceiling']=ceiling/12;b['rooms'][0]['floor_offset_ft']=0
                    e=dict(type=typ,upper=dict(type='stacked'))
                    if variant: e['variant']=variant
                    if model: e['model']='invented'
                    r=dict(record(at=8),elements=[e])
                    split=ceiling-min(18,(ceiling-54)/3)
                    deficit=nominal-split
                    needed_ceiling=nominal+min(18,(nominal-54)/2)
                    expected=math.ceil(needed_ceiling-ceiling-1e-8) if deficit>1e-8 and (typ=='oven_tower' or model) else 0
                    warnings=[i for i in runs.run_fit(b,r) if i['message'].endswith(f'for its {subject}.')]
                    self.assertEqual(len(warnings),int(expected>0),(typ,ceiling,model,warnings))
                    if expected:
                        self.assertEqual(warnings[0],dict(element=0,kind='ceiling',overrun_in=expected,appliance=True,message=f'{runs._name(e)} needs a ceiling {expected} in higher for its {subject}.'))
                        raised=copy.deepcopy(b);raised['rooms'][0]['ceiling']=(ceiling+expected)/12
                        self.assertFalse(any(i['message'].endswith(f'for its {subject}.') for i in runs.run_fit(raised,r)))
                        cases.append(shared_case(raised,r))
                    cases.append(shared_case(b,r))
        self.assertEqual(compare_node(cases),0)

    def test_task32_table_fit_names_in_both_mirrors(self):
        cases=[]
        def check(b,at,text):
            r=dict(id='run:1',kind='island',form='table',host=dict(floor='room'),at=at)
            fit=runs.run_fit(b,r)
            self.assertTrue(any(text in i['message'] for i in fit),fit)
            self.assertTrue(all('island' not in i['message'].lower() for i in fit if 'another island' not in i['message']),fit)
            cases.append(dict(building=copy.deepcopy(b),record=r,fit=fit))
        b=joined_building()
        check(b,[1,6],'Table runs')
        check(b,[3.1,6],'Table overlaps a wall')
        check(b,[9,3.75],'Walkway in front of the table')
        for kind,label in [('kitchen','a kitchen run'),('built_in','a built-in')]:
            b['runs']=[dict(record(at=6),kind=kind,elements=[dict(type='cabinet' if kind=='built_in' else 'base',width_in=36)])]
            check(b,[9,2],f'Table overlaps {label}')
        for form,label in [('island','another island'),('table','another table')]:
            b['runs']=[dict(id='run:0',kind='island',host=dict(floor='room'),at=[9,6],**(dict(form='table') if form=='table' else dict(elements=[dict(type='base',width_in=36)])))]
            check(b,[9,6],f'Table overlaps {label}')
        b['runs']=[]
        b['fireplaces']=[dict(id='fire:0',host=dict(wall='south',side='left'),at=3,width_ft=4,depth_ft=2)]
        check(b,[9,2],'Table overlaps a fireplace')
        self.assertEqual(node(r'''
const r=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases)assert.deepEqual(r.runFit(c.building,c.record),c.fit);
''',dict(cases=cases)),0)

    def test_task32_table_contract_and_fit(self):
        table=dict(id='run:1',kind='island',form='table',host=dict(floor='room'),at=[9,6])
        cases=[]
        def check(src,error=None):
            value=copy.deepcopy(src)
            self.assertEqual(runs.record_error(value),error,src)
            cases.append(dict(source=src,value=value,error=error))
            return value
        check(table)
        for key,lo,hi,default in [('length_in',24,192,72),('width_in',18,60,36),('height_in',28,44,36)]:
            for v in (lo,hi,default): check(dict(table,**{key:v}))
            for v in (lo-1,hi+1,True,'36',None):
                check(dict(table,**{key:v}),f'Choose a table {key[:-3]} from {lo} to {hi} in.')
        for key in ('elements','faces','seating','ends','back','uppers','appliances'):
            check(dict(table,**{key:[]}), 'A table has no cabinets. Switch it to Island to add them.')
        for legs in ('corner','inset'): check(dict(table,legs=legs))
        check(dict(table,legs='bad'),'Choose corner or inset for table legs.')
        check(dict(table,form='bad'),'Choose island or table for the island form.')
        self.assertNotIn('form',check(dict(record(),kind='island',form='island',host=dict(floor='room'),at=[9,6])))
        check(dict(table,materials=dict(top=dict(id='floor'),base=dict(color='#123456'))))
        self.assertEqual(node(r'''
const r=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){const v=structuredClone(c.source);assert.equal(r.recordError(v),c.error);assert.deepEqual(v,c.value);}
''',dict(cases=cases)),0)
        b=joined_building();wall=record(at=3);b['runs']=[wall]
        wall_depth=runs.run_depth(wall)/12+1.5/12+.25
        fits=[]
        for penetration in (0,.25,.3):
            t=dict(table,at=[9,wall_depth+1.5-penetration/12])
            issues=runs.run_fit(b,t)
            self.assertEqual(any(i['kind']=='overlap' for i in issues),penetration>.25,issues)
            fits.append(dict(record=t,fit=issues,frame=runs.island_frame(b,t),parsed=runs.kitchen_run(t)))
        self.assertEqual(node(r'''
const r=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){assert.deepEqual(r.runFit(config.b,c.record),c.fit);assert.deepEqual(r.islandFrame(config.b,c.record),c.frame);assert.deepEqual(r.kitchenRun(c.record),c.parsed);assert.equal(r.runDepth(c.record),36);}
''',dict(b=b,cases=fits)),0)

    def test_task31_back_and_ends_contract(self):
        def island(**patch):
            return dict(record(), kind='island', host=dict(floor='room'), at=[9, 6], **patch)
        cases=[]
        def check(src, error=None):
            value=copy.deepcopy(src)
            self.assertEqual(runs.record_error(value), error, src)
            cases.append(dict(source=src, value=value, error=error))
            return value
        self.assertNotIn('back', check(island(faces='both', back=dict(depth_in=24))))
        self.assertNotIn('back', check(island(back=dict(depth_in=12))))
        self.assertNotIn('ends', check(island(ends=dict(depth_in=18))))
        self.assertEqual(check(island(ends=dict(left='cabinet', depth_in=12)))['ends'], dict(left='cabinet'))
        for depth in (9, 12, 24):
            check(island(faces='both', back=dict(depth_in=depth)))
        for depth in (9, 12, 18):
            for end in ('cabinet','shelves','full_panel'):
                check(island(ends=dict(left=end, depth_in=depth)))
        for depth in (8, 25, True, '12'):
            check(island(faces='both', back=dict(depth_in=depth)), 'Choose a back depth from 9 to 24 in.')
        for depth in (8, 19, True, '12'):
            check(island(ends=dict(left='cabinet',depth_in=depth)), 'Choose an end depth from 9 to 18 in.')
        for back in (None, [], dict(layout='even'), dict(elements={})):
            check(island(faces='both',back=back), 'Choose valid island back settings.')
        self.assertNotIn('back',check(island(faces='both',back=dict(elements=[]))))
        for typ in ('base','shelves','filler'):
            check(island(faces='both',back=dict(elements=[dict(type=typ)])))
        for element,error in [
            (dict(type='base',forward_in=0),'Pull-forward is for the front of an island.'),
            (dict(type='sink',style='apron'),'An apron sink goes on the front of an island.'),
            *[(dict(type=t),'Back rows take base cabinets, shelves or fillers.') for t in ('sink','dishwasher','range','pantry','bookcase')],
            (dict(type='base',width_in=8),'Choose a Base width from 9 to 48 in.'),
            (dict(type='base',variant='bad'),'Choose a valid Base variant.'),
            (dict(type='shelves',upper=dict(type='cabinet')), "Islands can't have uppers.")]:
            check(island(faces='both',back=dict(elements=[element])),error)
        for side in ('left','right'):
            for end in ('cabinet','shelves'):
                check(island(seating=dict(side=side),ends={side:end}),f'Seating on the {side} needs legs, a panel or nothing on that end.')
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){const v=structuredClone(c.source);assert.equal(r.recordError(v),c.error,JSON.stringify(c.source));assert.deepEqual(v,c.value);}
""",dict(cases=cases)),0)

    def test_task31_footprint_and_back_fit(self):
        b=joined_building()
        r=dict(record(),kind='island',host=dict(floor='room'),at=[9,6],faces='both',
               elements=[dict(type='base',width_in=36)]*2,
               back=dict(depth_in=9,elements=[dict(type='base',width_in=36)]),
               ends=dict(left='cabinet',right='shelves',depth_in=18))
        f=runs.island_frame(b,r)
        self.assertIsNotNone(f)
        self.assertEqual(f['box']['hi'],[6,33/12])
        self.assertEqual(f['counter'],dict(lo=[-1.5/12,-.125],hi=[6+1.5/12,33/12+1]))
        cases=[]
        for width,kind in ((30,'underfill'),(42,'overrun'),(36,None)):
            rr=copy.deepcopy(r);rr['back']['elements'][0]['width_in']=width
            fit=runs.run_fit(b,rr)
            self.assertEqual([i['kind'] for i in fit if i['kind'] in ('underfill','overrun')], [kind] if kind else [])
            cases.append(dict(building=copy.deepcopy(b),run=rr,frame=runs.island_frame(b,rr),fit=fit))
        # Storage ends share the plain footprint, so their room/overlap/walkway outcomes match it.
        for at in ([2,6],[5,6],[9,6]):
            rr=copy.deepcopy(r);rr['at']=at
            bb=copy.deepcopy(b)
            bb['runs']=[rr,dict(record(),id='run:1',kind='island',host=dict(floor='room'),at=[13,6],seating=dict(side='none'))]
            fit=runs.run_fit(bb,rr)
            plain=copy.deepcopy(rr);plain.pop('ends')
            self.assertEqual([i for i in fit if i['kind'] in ('room','overlap','walkway')],
                             [i for i in runs.run_fit(bb,plain) if i['kind'] in ('room','overlap','walkway')])
            self.assertEqual(runs.island_frame(bb,rr),runs.island_frame(bb,plain))
            cases.append(dict(building=bb,run=rr,frame=runs.island_frame(bb,rr),fit=fit))
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){assert.deepEqual(r.islandFrame(c.building,c.run),c.frame);assert.deepEqual(r.runFit(c.building,c.run),c.fit);}
""",dict(cases=cases)),0)

    def test_task33_panels_in_both_mirrors(self):
        cases=[]
        allowed=[('kitchen',dict(type=t)) for t in ('dishwasher','fridge','beverage_fridge','wine_column')]
        allowed += [('built_in',dict(type='laundry',variant=v)) for v in ('side_by_side','stacked')]
        allowed += [('island',dict(type=t)) for t in ('dishwasher','beverage_fridge')]
        for kind,element in allowed:
            for panels in (None,'both','left','right','none'):
                src=dict(record(),kind=kind,elements=[dict(element)])
                if kind=='island': src.update(host=dict(floor='room'),at=[5,5])
                if panels is not None: src['elements'][0]['panels']=panels
                value=copy.deepcopy(src)
                self.assertIsNone(runs.record_error(value),src)
                self.assertEqual(value['elements'][0].get('panels'),None if panels in (None,'both') else panels)
                self.assertEqual(runs.kitchen_run(value)['elements'][0]['panels'],panels or 'both')
                cases.append(dict(source=src,value=value,error=None,parsed=runs.kitchen_run(value)))
        for element,error in [
            (dict(type='range'),'A range has no side panels.'),
            (dict(type='rangetop'),'A rangetop sits on its drawers; it has no side panels.'),
            *[(dict(type=t),'Only an appliance takes side panels.') for t in ('base','sink','cooktop','oven_tower','pantry','filler','appliance_bay')],
            (dict(type='fridge',variant='panel'),'Only an appliance takes side panels.'),
            *[(dict(type='dishwasher',panels=v),'Choose both, left, right or none for side panels.') for v in ('bad',True,0,[],{})]]:
            src=dict(record(),elements=[dict(element)])
            src['elements'][0].setdefault('panels','both')
            value=copy.deepcopy(src);self.assertEqual(runs.record_error(value),error)
            cases.append(dict(source=src,value=value,error=error))
        self.assertEqual(node(r"""
const {recordError,kitchenRun}=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){const v=structuredClone(c.source);assert.equal(recordError(v),c.error,JSON.stringify(c.source));assert.deepEqual(v,c.value);if(!c.error)assert.deepEqual(kitchenRun(v),c.parsed);}
""",dict(cases=cases)),0)

    def test_wall_pull_forward_footprint_and_island_fit(self):
        b = joined_building()
        wall = record(at=3)
        wall['elements'] = [dict(type='base', width_in=24), dict(type='base', width_in=24, forward_in=3)]
        b['runs'] = [wall]
        frame = runs.run_frame(b, wall)
        footprint = runs._wall_run_footprint(wall, frame)
        self.assertAlmostEqual(max(p[1] for p in footprint), .25 + 28.5 / 12)
        cases = []
        for gap in (35, 1.5):
            island = dict(id='run:1', kind='island', host=dict(floor='room'),
                          at=[sum(p[0] for p in footprint) / 4, .25 + 25.5 / 12 + gap / 12 + 1.125],
                          seating=dict(side='none'), elements=[dict(type='base', width_in=48)])
            b['runs'] = [wall, island]
            fit = runs.run_fit(b, island)
            plain = copy.deepcopy(b)
            del plain['runs'][0]['elements'][1]['forward_in']
            plain_fit = runs.run_fit(plain, island)
            if gap == 35:
                self.assertGreater(max(i['overrun_in'] for i in fit if i['kind'] == 'walkway'),
                                   max(i['overrun_in'] for i in plain_fit if i['kind'] == 'walkway'))
            else:
                self.assertTrue(any(i['kind'] == 'overlap' for i in fit), fit)
                self.assertFalse(any(i['kind'] == 'overlap' for i in plain_fit), plain_fit)
            cases.extend([shared_case(b, island), shared_case(plain, island)])
        self.assertEqual(compare_node(cases), 0)
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
assert.deepEqual(r.wallRunFootprint(config.run,r.runFrame(config.building,config.run)),config.footprint);
""", dict(building=b, run=wall, footprint=footprint)), 0)

    def test_task25_appliances_fields_and_refusals_in_both_mirrors(self):
        cases=[]
        def check(e, error=None, kind='kitchen'):
            src=dict(record(),kind=kind,elements=[e])
            if kind=='island': src.update(host=dict(floor='room'),at=[5,5])
            value=copy.deepcopy(src)
            self.assertEqual(runs.record_error(value),error,src)
            cases.append(dict(source=src,value=value,error=error))
            return value['elements'][0]
        for typ,lo,hi,default in [('rangetop',24,48,36),('beverage_fridge',15,24,24),('wine_column',18,48,24),('appliance_bay',18,36,24)]:
            for width in [lo,hi,default]:
                e=check(dict(type=typ,width_in=width,model='fixture'))
                self.assertEqual(e.get('width_in'),None if width==default else width)
            for width in [lo-1,hi+1]:
                check(dict(type=typ,width_in=width),f'Choose a {runs.ELEMENT_TYPES[typ]["name"]} width from {lo} to {hi} in.')
            check(dict(type=typ),kind='built_in',error='Choose a valid built-in element; kitchen elements cannot be used on built-ins.')
            if typ=='wine_column': check(dict(type=typ),kind='island',error="Tall elements can't stand in an island; put the wine column on a wall run.")
            else: check(dict(type=typ,forward_in=3,model='fixture'),kind='island')
        for upper in ['hood','chimney_hood','microwave']: check(dict(type='rangetop',upper=dict(type=upper)))
        for kind in ['kitchen','island']:
            self.assertNotIn('variant',check(dict(type='rangetop',variant='drawers'),kind=kind))
            self.assertEqual(check(dict(type='rangetop',variant='doors'),kind=kind)['variant'],'doors')
            check(dict(type='rangetop',variant='bad'),kind=kind,error='Choose a valid Rangetop variant.')
            self.assertNotIn('forward_in',check(dict(type='base',forward_in=0),kind=kind))
            for val in [1,2,3]: check(dict(type='base',forward_in=val),kind=kind)
            for val in [-1,4,None,True,'2']:
                check(dict(type='base',forward_in=val),kind=kind,error='Choose a pull-forward from 0 to 3 in.')
            self.assertNotIn('variant',check(dict(type='filler',variant='plain'),kind=kind))
            check(dict(type='filler',variant='fluted'),kind=kind)
            check(dict(type='filler',variant='bad'),kind=kind,error='Choose a valid Filler variant.')
        check(dict(type='cabinet',forward_in=0),kind='built_in',error='Pull-forward is for kitchens and islands.')
        check(dict(type='filler',variant='fluted'),kind='built_in',error='Choose a valid Filler variant.')
        self.assertNotIn('variant',check(dict(type='wine_column',variant='single')))
        for width in [36,48]: check(dict(type='wine_column',variant='double',width_in=width))
        check(dict(type='wine_column',variant='double'),error='Choose a double Wine column width of at least 36 in.')
        check(dict(type='wine_column',variant='bad'),error='Choose a valid Wine column variant.')
        self.assertNotIn('alcove',check(dict(type='fridge',alcove=False)))
        check(dict(type='fridge',alcove=True))
        check(dict(type='base',alcove=True),error='Only a fridge takes an alcove.')
        check(dict(type='fridge',variant='panel',alcove=True),error='A panelled fridge is already built in.')
        check(dict(type='fridge',alcove=True,upper=dict(type='shelf')),error='A fridge alcove has its own bridge cabinet.')
        check(dict(type='fridge',alcove=True,upper=dict(type='cabinet')))
        for upper in [None,'cabinet',{},dict(type='cabinet',model='fixture')]:
            check(dict(type='fridge',alcove=True,upper=upper),error='A fridge alcove has its own bridge cabinet.')
        check(dict(type='fridge',alcove='yes'),error='Choose true or false for a fridge alcove.')
        for kind in ['kitchen','island']:
            src=dict(record(),kind=kind,materials=dict(sink=dict(id='floor')))
            if kind=='island': src.update(host=dict(floor='room'),at=[5,5])
            value=copy.deepcopy(src);self.assertIsNone(runs.record_error(value));cases.append(dict(source=src,value=value,error=None))
        self.assertEqual(node(r'''
const {recordError}=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){const v=structuredClone(c.source);assert.equal(recordError(v),c.error,JSON.stringify(c.source));assert.deepEqual(v,c.value);}
''',dict(cases=cases)),0)

    def test_task25_front_projection_footprint_and_fit_mirrors(self):
        b=building();r=dict(id='run:0',kind='island',host=dict(floor='room'),at=[5,5],faces='both',seating=dict(side='none'),elements=[dict(type='rangetop',forward_in=3),dict(type='sink',style='apron')])
        # Use the actual fixture's room id, preserving its normal wall fit checks.
        r['host']['floor']=b['rooms'][0]['id']
        cases=[]
        for angle in [0,37,90,180]:
            r['rotation']=angle
            f=runs.island_frame(b,r);self.assertAlmostEqual(f['counter']['lo'][1],-4.5/12)
            before=copy.deepcopy(r);before['elements'][0].pop('forward_in')
            self.assertEqual(f['footprint'][2:],runs.island_frame(b,before)['footprint'][2:])
            cases.append(dict(building=copy.deepcopy(b),run=copy.deepcopy(r),frame=f,fit=runs.run_fit(b,r)))
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){assert.deepEqual(r.islandFrame(c.building,c.run),c.frame);assert.deepEqual(r.runFit(c.building,c.run),c.fit);}
""",dict(cases=cases)),0)

    def test_fixture_fields_and_microwave_mirrors(self):
        cases=[]
        def check(e, expected=None, kind='kitchen', **fields):
            source=dict(record(),kind=kind,elements=[e],**fields)
            if kind=='island': source.update(host=dict(floor='room'),at=[5,5])
            value=copy.deepcopy(source);error=runs.record_error(value)
            self.assertEqual(error,expected,source)
            cases.append(dict(source=source,value=value,error=error))
            return value['elements'][0]
        for style in ['undermount','apron','drop_in']:
            e=check(dict(type='sink',style=style,model='basin',faucet_model='tap',backsplash='full'))
            self.assertEqual(e.get('style'),None if style=='undermount' else style)
        self.assertNotIn('faucet_model',check(dict(type='sink',faucet_model=None)))
        for typ in ['sink','cooktop']:
            self.assertNotIn('model',check(dict(type=typ,model=None)))
        self.assertNotIn('upper',check(dict(type='range',upper=dict(type='hood',model=None))))
        self.assertEqual(check(dict(type='range',upper=dict(type='microwave',height_in=17,model=None)))['upper'],dict(type='microwave'))
        self.assertNotIn('backsplash',check(dict(type='base',backsplash='uppers')))
        check(dict(type='base',style='apron'),'Only a sink takes a sink style.')
        check(dict(type='sink',style='bad'),'Choose undermount, apron or drop_in for the sink style.')
        check(dict(type='sink',style='apron'),kind='island',faces='both',seating=dict(side='none'))
        check(dict(type='base',faucet_model='tap'),'Only a sink takes a faucet model.')
        check(dict(type='sink',faucet_model=''),'Choose a Library model for the appliance.')
        for field in ['model','faucet_model']:
            for value in [42,'x'*201]:check(dict(type='sink',**{field:value}),'Choose a Library model for the appliance.')
        check(dict(type='base',backsplash='bad'),'Choose uppers or full for backsplash height.')
        for typ in ['oven_tower','pantry','fridge']:
            for backsplash in ['uppers','full']:
                check(dict(type=typ,backsplash=backsplash),'A tall element has no backsplash.')
        check(dict(type='sink',backsplash='full'),kind='island',expected='Backsplash height is for wall kitchens.')
        for typ in ['range','cooktop']:
            for upper in ['hood','chimney_hood','microwave']:
                check(dict(type=typ,model='fixture',upper=dict(type=upper,model='upper')))
            for height in [14,17,20]:
                e=check(dict(type=typ,upper=dict(type='microwave',height_in=height)))
                self.assertEqual(e['upper'].get('height_in'),None if height==17 else height)
        for height in [13,21,None]:
            check(dict(type='range',upper=dict(type='microwave',height_in=height)),'Choose a microwave height from 14 to 20 in.')
        check(dict(type='range',upper=dict(type='microwave',depth_in=12)),'An over-the-range microwave is 15.5 in deep.')
        check(dict(type='sink',upper=dict(type='microwave')),'An over-the-range microwave goes over a range, cooktop or rangetop.')
        for kind,typ in [('island','range'),('built_in','cabinet')]:
            check(dict(type=typ,upper=dict(type='microwave')),kind=kind,expected='An over-the-range microwave goes over a range or cooktop on a wall run.')
        check(dict(type='base',upper=dict(type='cabinet',model='x')),'Choose a Library model only for an appliance.')
        for value in ['',42,'x'*201]:check(dict(type='range',upper=dict(type='microwave',model=value)),'Choose a Library model for the appliance.')
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){const v=structuredClone(c.source);assert.equal(r.recordError(v),c.error);assert.deepEqual(v,c.value);}
""",dict(cases=cases)),0)
        mirror=[]
        messages=['An over-the-range microwave needs its top 66 in or more above the floor.',
                  'The cabinet over the microwave is under 10 in. Raise the uppers or shorten the microwave.',
                  'Over-the-range microwaves are 30 in wide.']
        for bottom,height,width,expected in [(48,17,30,[messages[0]]),(54,17,30,[]),(54,20,36,[messages[2]]),(54,17,30,[messages[1]])]:
            b=building();r=dict(record(at=8),elements=[dict(type='range',width_in=width,upper=dict(type='microwave',height_in=height))],uppers=dict(bottom_in=bottom,height_in=24 if expected==[messages[1]] else 36))
            self.assertEqual([i['message'] for i in runs.run_fit(b,r) if i['kind']=='microwave'],expected)
            mirror.append(shared_case(b,r))
        b=building();r=dict(record(at=8),elements=[dict(type='sink',style='apron',width_in=24)])
        self.assertEqual([i for i in runs.run_fit(b,r) if i['kind']=='sink'],[])
        mirror.append(shared_case(b,r));self.assertEqual(compare_node(mirror),0)

    def test_appliance_import_model_ids_match_client(self):
        cases=[]
        for kind,element in [('kitchen','fridge'),('built_in','laundry')]:
            b=building()
            r=dict(id='run:0',kind=kind,host=dict(wall='middle',side='left'),at=8,
                   elements=[dict(type=element,model='import-unclassified-furniture')])
            b['runs']=[r]
            self.assertIsNone(runs.run_error(b,r))
            cases.append(shared_case(b,r))
        self.assertEqual(compare_node(cases),0)

    def test_open_uppers_and_built_in_depth_mirrors(self):
        cases=[]
        for kind in ['kitchen','built_in','island']:
            for upper_depth in [False,True]:
                for depth in [5,6,12,15,24,30,36,37]:
                    e=dict(type='cabinet' if kind=='built_in' else 'base')
                    if upper_depth:e['upper']=dict(type='cabinet',depth_in=depth)
                    else:e['depth_in']=depth
                    source=dict(record(),kind=kind,elements=[e])
                    if kind=='island':source.update(host=dict(floor='room'),at=[5,5])
                    v=copy.deepcopy(source);err=runs.record_error(v)
                    self.assertEqual(err is None,kind=='built_in' and 6<=depth<=(24 if upper_depth else 36))
                    if not err:
                        target=v['elements'][0].get('upper',{}) if upper_depth else v['elements'][0]
                        self.assertEqual('depth_in' in target,depth!=(12 if upper_depth else 15))
                    cases.append(dict(source=source,value=v,error=err))
        for typ,spec in runs.BUILT_IN_TYPES.items():
            depth=spec['depth_in']
            if depth is None or depth<6: continue
            source=dict(record(),kind='built_in',elements=[dict(type=typ,depth_in=depth)])
            v=copy.deepcopy(source);self.assertIsNone(runs.record_error(v));self.assertNotIn('depth_in',v['elements'][0])
            cases.append(dict(source=source,value=v,error=None))
        source=dict(record(),kind='built_in',elements=[dict(type='seat',upper=dict(type='lockers',depth_in=15))])
        v=copy.deepcopy(source);self.assertIsNone(runs.record_error(v));self.assertNotIn('depth_in',v['elements'][0]['upper'])
        cases.append(dict(source=source,value=v,error=None))
        for key,lo,hi in [('bottom_in',24,120),('height_in',6,96)]:
            for n in [lo-1,lo,hi,hi+1]:
                source=dict(record(),uppers={key:n});v=copy.deepcopy(source);err=runs.record_error(v)
                self.assertEqual(err is None,lo<=n<=hi);cases.append(dict(source=source,value=v,error=err))
        b=building();r=dict(record(at=8),kind='built_in',elements=[dict(type='bookcase',depth_in=36)])
        self.assertEqual(runs.run_depth(r),36)
        mirror=[shared_case(b,r)]
        r=dict(record(at=8),elements=[dict(type='fridge',upper=dict(type='stacked'))])
        b['rooms'][0]['ceiling']=8
        self.assertTrue(any(i['kind']=='ceiling' for i in runs.run_fit(b,r)))
        mirror.append(shared_case(b,r))
        self.assertEqual(compare_node(mirror),0)
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
for(const c of config.cases){const v=structuredClone(c.source);assert.equal(r.recordError(v),c.error);assert.deepEqual(v,c.value);}
""",dict(cases=cases)),0)

    def test_hook_depth_refusals_and_stacked_fridge_bottom_mirrors(self):
        cases=[]
        for e in [dict(type='hook_rail',depth_in=6),dict(type='seat',upper=dict(type='hooks',depth_in=6))]:
            source=dict(record(),kind='built_in',elements=[e]);value=copy.deepcopy(source)
            self.assertEqual(runs.record_error(value),'Hook rails have no depth setting.')
            cases.append(source)
        mirror=[]
        for variant in ['bare','panel']:
            for bottom in [40,100]:
                b=building();b['levels'][0]['ceiling']=7.5
                for room in b['rooms']: room['floor_offset_ft']=0
                r=dict(record(at=8),elements=[dict(type='fridge',variant=variant,upper=dict(type='stacked'))],uppers=dict(bottom_in=bottom))
                b['runs']=[r];parsed=runs.kitchen_run(r)
                self.assertEqual(runs.stacked_bottom(parsed,parsed['elements'][0]),72)
                issues=[i for i in runs.run_fit(b,r) if i['kind']=='ceiling']
                self.assertTrue(issues)
                self.assertEqual(issues[0]['overrun_in'],6)
                mirror.append(shared_case(b,r))
        self.assertEqual(compare_node(mirror),0)
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
for(const source of config.cases)assert.equal(r.recordError(structuredClone(source)),'Hook rails have no depth setting.');
for(const c of config.mirror){const p=r.kitchenRun(c.record);assert.equal(r.stackedBottom(p,p.elements[0]),72);}
""",dict(cases=cases,mirror=mirror)),0)

    def test_kitchen_details_record_and_mirrors(self):
        cases=[]
        for element,spec in runs.ELEMENT_TYPES.items():
            for upper in ['stacked','chimney_hood','hutch','niche','floating_shelf']:
                e=dict(type=element,upper=dict(type=upper))
                if spec['width_in'][1]>=24: e['width_in']=max(24,spec['width_in'][2])
                source=dict(record(),elements=[e]); value=copy.deepcopy(source)
                allowed=(upper=='stacked' and element in ('oven_tower','pantry','wine_column') or upper=='chimney_hood' and element in ('range','cooktop','rangetop') or
                         upper=='hutch' and element=='base' or
                         upper in spec['uppers'] and upper in ('stacked','niche','floating_shelf') and 'cabinet' in spec['uppers'])
                allowed=allowed and not (upper=='niche' and spec['width_in'][1]<24)
                err=runs.record_error(value)
                self.assertEqual(err is None,allowed,(element,upper,err))
                if err:self.assertEqual(value,source)
                cases.append(dict(source=source,value=value,error=err))
        for kind in ['kitchen','island','built_in']:
            for backsplash in ['uppers','full','bad',None]:
                source=dict(record(),kind=kind,backsplash=backsplash)
                if kind=='island':source.update(host=dict(floor='room'),at=[5,5])
                if kind=='built_in':source['elements']=[dict(type='cabinet')]
                value=copy.deepcopy(source);err=runs.record_error(value)
                self.assertEqual(err is None,kind=='kitchen' and backsplash in ('uppers','full'))
                if not err:self.assertEqual('backsplash' in value,backsplash=='full')
                cases.append(dict(source=source,value=value,error=err))
        for kind in ['island','built_in']:
            for upper in ['stacked','chimney_hood','hutch','niche','floating_shelf']:
                source=dict(record(),kind=kind,elements=[dict(type='cabinet' if kind=='built_in' else 'base',width_in=36,upper=dict(type=upper))])
                if kind=='island':source.update(host=dict(floor='left'),at=[5,5])
                value=copy.deepcopy(source);err=runs.record_error(value)
                self.assertEqual(err is None,kind=='built_in' and upper=='stacked')
                cases.append(dict(source=source,value=value,error=err))
            source=dict(record(),kind=kind,materials=dict(hood=dict(id='cabinet')))
            if kind=='island':source.update(host=dict(floor='left'),at=[5,5])
            else:source['elements']=[dict(type='cabinet')]
            value=copy.deepcopy(source);err=runs.record_error(value);self.assertIsInstance(err,str)
            cases.append(dict(source=source,value=value,error=err))
        narrow=dict(record(),elements=[dict(type='base',width_in=23,upper=dict(type='niche'))])
        self.assertEqual(runs.record_error(narrow),'A niche needs an upper at least 24 in wide.')
        self.assertEqual(runs.record_error(dict(record(),elements=[dict(type='sink',upper=dict(type='hutch'))])), 'A hutch stands on a base cabinet.')
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
assert.deepEqual(r.ELEMENT_TYPES,config.types);
for(const c of config.cases){const v=structuredClone(c.source);assert.equal(r.recordError(v),c.error);assert.deepEqual(v,c.value);}
""",dict(cases=cases,types=runs.ELEMENT_TYPES)),0)

    def test_kitchen_details_ceiling_and_window_mirrors(self):
        cases=[]
        for upper in ['stacked','chimney_hood','hutch','niche','floating_shelf']:
            b=building();r=dict(record(at=8),elements=[dict(type='range' if upper=='chimney_hood' else 'base',width_in=36,upper=dict(type=upper))])
            b['openings']=[dict(id='win',wall='south',kind='window',at=6.5,width=1,sill=3.5,head=4.4 if upper=='hutch' else 7)]
            self.assertEqual(len(runs.run_upper_cuts(b,r)),1 if upper in ('chimney_hood','hutch') else 2,upper)
            if upper=='chimney_hood': self.assertTrue(any(i['kind']=='window' for i in runs.run_fit(b,r)))
            cases.append(shared_case(b,r))
        b=building();r=dict(record(at=8),elements=[dict(type='base',width_in=36,upper=dict(type='stacked'))])
        for ceiling,issue in [(9,False),(6.5,False),(6,True)]:
            b['rooms'][0]['ceiling']=ceiling+.5  # room floor is half a foot above the level
            self.assertEqual(any(i['kind']=='ceiling' for i in runs.run_fit(b,r)),issue)
            cases.append(shared_case(b,r))
        # Stacked uses the same low eave lookup as built-ins, not just level.ceiling.
        b=joined_building();b['rooms'][0]['flat_ceiling']=False
        b['roof']=dict(sections=[dict(id='roof',kind='shed',rect=[0,0,18,12],plate=5.5,pitch=0,low_side='y1',overhang=0)])
        self.assertTrue(any(i['kind']=='ceiling' for i in runs.run_fit(b,r)))
        cases.append(shared_case(b,r))
        self.assertEqual(compare_node(cases),0)

    def test_kitchen_detail_fridges_and_hood_clearance_mirrors(self):
        cases=[]
        for variant in ['bare','panel']:
            for upper in ['stacked','niche','floating_shelf']:
                b=building();r=dict(record(at=8),elements=[dict(type='fridge',variant=variant,width_in=36,upper=dict(type=upper))])
                self.assertIsNone(runs.record_error(copy.deepcopy(r)))
                parsed=runs.kitchen_run(r)
                self.assertEqual(runs.upper_bottom(parsed,parsed['elements'][0]),70 if variant=='bare' else 54)
                if upper=='floating_shelf' and variant=='bare':
                    b['rooms'][0]['ceiling']=7.5  # 84 in above the raised room floor; boards reach 90 in over a bare fridge
                    self.assertTrue(any(i['kind']=='ceiling' and i['overrun_in']==6 for i in runs.run_fit(b,r)))
                cases.append(shared_case(b,r))
        for neighbour in [None,'base','sink','pantry','oven_tower','fridge']:
            for reverse in [False,True]:
                elements=[dict(type='range',upper=dict(type='chimney_hood'))]
                if neighbour: elements.append(dict(type=neighbour,upper=dict(type='none')))
                if reverse: elements.reverse()
                b=building();r=dict(record(at=9),elements=elements)
                issues=[i for i in runs.run_fit(b,r) if i['message']=='The hood canopy needs 3 in beside it.']
                self.assertTrue(any(i['kind']=='run' for i in issues))
                self.assertEqual(any(i['kind']=='corner' for i in issues),neighbour in ['pantry','oven_tower','fridge'])
                self.assertEqual(len(issues),2 if neighbour is None or neighbour in ['pantry','oven_tower','fridge'] else 1)
                cases.append(shared_case(b,r))
        for inches in [65,66,82,83]:
            b=building();b['rooms'][0]['ceiling']=inches/12+.5
            r=dict(record(at=8),elements=[dict(type='range',upper=dict(type='chimney_hood'))])
            self.assertEqual(any(i['kind']=='ceiling' for i in runs.run_fit(b,r)),inches<83)
            cases.append(shared_case(b,r))
        self.assertEqual(compare_node(cases),0)

    def test_built_in_record_types_and_refusals(self):
        cases=[]
        for kind, specs in [('kitchen',runs.ELEMENT_TYPES),('built_in',runs.BUILT_IN_TYPES)]:
            for type_,spec in specs.items():
                for variant in spec['variants'] or [None]:
                    e=dict(type=type_)
                    if variant:e['variant']=variant
                    if type_=='wine_column' and variant=='double': e['width_in']=36
                    p=dict(record(),kind=kind,elements=[e])
                    parsed=runs.kitchen_run(p)
                    allowed= ['none'] if type_=='laundry' and variant=='stacked' else spec['uppers']
                    self.assertEqual(parsed['elements'][0]['upper']['type'], 'none' if type_=='laundry' and variant=='stacked' else spec['upper'])
                    for upper in allowed:
                        value=copy.deepcopy(p);value['elements'][0]['upper']=dict(type=upper)
                        if type_=='laundry' and variant=='single': value['elements'][0]['width_in']=27
                        if kind=='kitchen' and upper=='niche':
                            if spec['width_in'][1]<24: continue
                            value['elements'][0]['width_in']=max(24,spec['width_in'][2])
                        source=copy.deepcopy(value)
                        error=runs.record_error(value);self.assertIsNone(error)
                        again=copy.deepcopy(value);self.assertIsNone(runs.record_error(again));self.assertEqual(again,value)
                        cases.append(dict(source=source,canonical=value,error=None))
        good=dict(record(),kind='built_in',fill=False,top='ceiling',style=dict(face_frame=True),elements=[dict(type='cabinet',width_in=24)])
        canonical=copy.deepcopy(good);self.assertIsNone(runs.record_error(canonical))
        self.assertEqual(canonical,dict(record(),kind='built_in',elements=[dict(type='cabinet')]))
        cases.append(dict(source=good,canonical=canonical,error=None))
        for fields in [dict(elements=[dict(type='base')]),dict(uppers={}),dict(corners={}),dict(top=dict(height_in=145)),dict(top=dict(height_in=47)),dict(fill=1),dict(elements=[dict(type='tall',upper=dict(type='shelf'))]),dict(elements=[dict(type='laundry',width_in=40)]),dict(elements=[dict(type='laundry',variant=None,width_in=30)]),dict(elements=[dict(type='laundry',variant='bad',width_in=30)]),dict(elements=[dict(type='laundry',variant='stacked',upper=dict(type='cabinet'))])]:
            value=dict(good,**fields);original=copy.deepcopy(value);error=runs.record_error(value)
            self.assertIsInstance(error,str);self.assertEqual(value,original);cases.append(dict(source=original,error=error))
        self.assertEqual(runs.record_error(dict(good,elements=[dict(type='laundry',variant=None,width_in=30)])),'Choose a side-by-side Laundry width of at least 54 in.')
        self.assertEqual(runs.record_error(dict(good,elements=[dict(type='laundry',variant='bad',width_in=30)])),'Choose a valid Laundry variant.')
        null_variant=dict(good,elements=[dict(type='laundry',variant=None,width_in=60)])
        null_canonical=copy.deepcopy(null_variant);self.assertIsNone(runs.record_error(null_canonical))
        self.assertEqual(null_canonical,dict(record(),kind='built_in',elements=[dict(type='laundry')]))
        cases.append(dict(source=null_variant,canonical=null_canonical,error=None))
        for name in runs.BUILT_IN_PRESETS:
            self.assertEqual(runs.preset_count(name),2 if name=='fireplace_alcoves' else 1)
        self.assertEqual(runs.preset_count(None),1)
        self.assertEqual(runs.preset_count('unknown_preset'),1)
        value=dict(record(),elements=[dict(type='bookcase')]);cases.append(dict(source=value,error=runs.record_error(copy.deepcopy(value))))
        self.assertIsInstance(cases[-1]['error'],str)
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
assert.deepEqual(r.BUILT_IN_TYPES,config.types);
for(const c of config.cases){const v=structuredClone(c.source);assert.equal(r.recordError(v),c.error);assert.deepEqual(v,c.error?c.source:c.canonical);}
""",dict(cases=cases,types=runs.BUILT_IN_TYPES)),0)

    def test_built_in_spans_fit_and_top(self):
        cases=[]
        b=joined_building()
        r=dict(record(at=3),kind='built_in',fill=True,elements=[dict(type='bookcase'),dict(type='media',width_in=60),dict(type='bookcase')])
        span=runs.run_span(b,r);self.assertEqual(span,dict(lo_ft=-5.75,hi_ft=11.75,widths_in=[75,60,75]))
        canonical=copy.deepcopy(r);self.assertIsNone(runs.record_error(canonical))
        expanded=runs.kitchen_run(canonical);self.assertIsNone(runs.record_error(expanded));self.assertEqual(expanded,canonical)
        cases.append(shared_case(b,r))
        fixed=dict(r,elements=[dict(type='cabinet',width_in=24)])
        self.assertEqual(runs.run_span(b,fixed),dict(lo_ft=-5.75,hi_ft=11.75,widths_in=[24]))
        self.assertEqual(runs.run_frame(b,fixed)['width_ft'],2)
        cases.append(shared_case(b,fixed))
        b['fireplaces']=[dict(id='fire:0',host=r['host'],at=3,width_ft=4)]
        r['at']=0
        self.assertEqual(runs.run_span(b,r)['hi_ft'],1)
        cases.append(shared_case(b,r))
        b['fireplaces'][0]['at']=5
        self.assertEqual(runs.run_span(b,r)['hi_ft'],3)
        cases.append(shared_case(b,r))
        b['fireplaces']=[];b['openings']=[dict(id='door',wall='south',kind='door',at=2,width=2,head=7,sill=0)]
        self.assertEqual(runs.run_span(b,r)['hi_ft'],1);cases.append(shared_case(b,r))
        r['at']=2
        self.assertIn('fill',[i['kind'] for i in runs.run_fit(b,r)]);cases.append(shared_case(b,r))
        r['at']=4;b['runs']=[dict(record(at=7),id='run:1')]
        self.assertEqual(runs.run_span(b,r)['hi_ft'],4)
        self.assertTrue(any(i['kind']=='fill' and 'Bookcase' in i['message'] for i in runs.run_fit(b,r)));cases.append(shared_case(b,r))
        b=joined_building();r['at']=3;b['runs']=[r,dict(r,id='run:1',at=4)]
        self.assertIn('run',[i['kind'] for i in runs.run_fit(b,r)]);cases.append(shared_case(b,r))
        b['runs']=[];r=dict(r,fill=False,at=5,elements=[dict(type='bookcase')])
        b['openings']=[dict(id='window',wall='south',kind='window',at=4,width=4,head=7,sill=3)]
        self.assertIn('window',[i['kind'] for i in runs.run_fit(b,r)]);cases.append(shared_case(b,r))
        r['elements']=[dict(type='cabinet')]
        self.assertFalse(any(i['kind'] in ('window','sill') for i in runs.run_fit(b,r)));cases.append(shared_case(b,r))
        r['top']=dict(height_in=120)
        self.assertIn('ceiling',[i['kind'] for i in runs.run_fit(b,r)]);cases.append(shared_case(b,r))
        del r['top'];b['rooms'][0]['ceiling']=8
        self.assertEqual(runs.run_top(b,r),dict(top_in=96,vaulted=False));cases.append(shared_case(b,r))
        # Flat-ceiling eave/slope bevel over the run's footprint lowers run_top below the flat ceiling (4b follow-up).
        b_bevel=copy.deepcopy(b)
        b_bevel['rooms'][0]['ceiling']=10;b_bevel['levels'][0]['ceiling']=10
        # Shed roof sloping down toward +y (low_side='y1'): higher at face (y=0.25), lower at front of run (y=1.5).
        # At y=12 plate=8, pitch=6 -> slope +0.5 toward y=0 -> at y=1.5 surface = 8 + 0.5*10.5 = 13.25; let's make low_side='y1' plate=4 so at y=1.5 (dist 10.5) surface=9.25, perp thickness=0.25*sqrt(1.25).
        b_bevel['roof']=dict(sections=[dict(id='roof',kind='shed',rect=[0,0,18,12],plate=4,pitch=6,low_side='y1',overhang=0)])
        bevel_top=runs.run_top(b_bevel,r)
        self.assertFalse(bevel_top['vaulted'])
        expected_bevel_in=(4+0.5*(12-1.5)-0.25*math.hypot(0,-0.5,1)-.02)*12
        self.assertAlmostEqual(bevel_top['top_in'],expected_bevel_in,places=6)
        self.assertLess(bevel_top['top_in'],(4+0.5*(12-0.25)-0.25*math.hypot(0,-0.5,1)-.02)*12)
        cases.append(shared_case(b_bevel,r))
        # A bearing at the flat ceiling keeps the ceiling flat, including slab thickness.
        b_eave=copy.deepcopy(b)
        b_eave['rooms'][0]['ceiling']=10;b_eave['levels'][0]['ceiling']=10
        b_eave['roof']=dict(sections=[dict(id='roof',kind='gable',ridge='x',rect=[0,0,18,12],plate=10,pitch=6,overhang=0)])
        eave_top=runs.run_top(b_eave,r)
        self.assertFalse(eave_top['vaulted'])
        self.assertEqual(eave_top['top_in'],120)
        cases.append(shared_case(b_eave,r))
        b_supported=copy.deepcopy(b_eave)
        b_supported['roof']['sections'][0].update(plate=10.6,pitch=24,support=dict(kind='post',count=0),thickness_ft=.5)
        self.assertEqual(runs.run_top(b_supported,r)['top_in'],120)
        cases.append(shared_case(b_supported,r))
        b['rooms'][0]['flat_ceiling']=False
        b['roof']=dict(sections=[dict(id='roof',kind='shed',rect=[0,0,18,12],plate=9,pitch=6,low_side='x0',overhang=0)])
        # Vaulted ceilings use vertical 1/4 ft roof thickness plus .02 ft clearance.
        self.assertEqual(runs.run_top(b,r),dict(top_in=158.76,vaulted=True));cases.append(shared_case(b,r))
        # Fixed top skips the vaulted roof clip even if a roof section has no rect.
        fixed_top=dict(r,top=dict(height_in=84))
        b_no_rect=copy.deepcopy(b);b_no_rect['roof']=dict(sections=[dict(id='roof',kind='shed')])
        self.assertEqual(runs.run_top(b_no_rect,fixed_top),dict(top_in=84,vaulted=True))
        # Default-at bookcase_wall beside a fireplace stays inside its span when the fireplace widens 1 in.
        fb=joined_building();fb['fireplaces']=[dict(id='fire:0',host=dict(wall='south',side='left'),at=8,width_ft=4)]
        bw=runs.built_in_preset(fb,'south','left','bookcase_wall')[0]
        self.assertAlmostEqual(bw['at'],(-5.75+6)/2)
        fb['fireplaces'][0]['width_ft']=4+2/12
        self.assertEqual(runs.run_span(fb,bw)['lo_ft'],-5.75)
        self.assertAlmostEqual(runs.run_span(fb,bw)['hi_ft'],6-1/12)
        self.assertFalse(any(i['kind']=='fill' for i in runs.run_fit(fb,bw)))
        cases.append(shared_case(fb,bw))
        # Fill preset with no free span defaults to face-line midpoint.
        blocked=joined_building();blocked['openings']=[dict(id='d',wall='south',kind='door',at=3,width=30,head=7,sill=0)]
        bw_blocked=runs.built_in_preset(blocked,'south','left','bookcase_wall')[0]
        self.assertAlmostEqual(bw_blocked['at'],(-5.75+11.75)/2)
        cases.append(shared_case(blocked,bw_blocked))
        # hook_rail window check compares window head against the rail bottom (61.5 in).
        hb=joined_building();hr=dict(record(at=5),kind='built_in',elements=[dict(type='hook_rail',width_in=36)])
        for head_ft,expect_sill in [(5.0,False),(5.125,False),(5.5,True)]:
            hb['openings']=[dict(id='w',wall='south',kind='window',at=4,width=4,sill=2,head=head_ft)]
            kinds=[i['kind'] for i in runs.run_fit(hb,hr)]
            self.assertEqual('sill' in kinds,expect_sill)
            cases.append(shared_case(hb,hr))
        self.assertEqual(compare_node(cases),0)
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
assert.deepEqual(r.runTop(config.b_no_rect,config.fixed_top),{top_in:84,vaulted:true});
assert.deepEqual(r.builtInPreset(config.fb_before,'south','left','bookcase_wall'),[config.bw]);
assert.deepEqual(r.builtInPreset(config.blocked,'south','left','bookcase_wall'),[config.bw_blocked]);
""",dict(b_no_rect=b_no_rect,fixed_top=fixed_top,
         fb_before=dict(fb,fireplaces=[dict(id='fire:0',host=dict(wall='south',side='left'),at=8,width_ft=4)]),
         bw=bw,blocked=blocked,bw_blocked=bw_blocked)),0)

    def test_built_in_presets(self):
        b=joined_building();b['fireplaces']=[dict(id='fire:0',host=dict(wall='south',side='left'),at=3,width_ft=4)]
        b['openings']=[dict(id='window',wall='after',at=3,width=4,kind='window',head=7,sill=2)]
        rows=[]
        expected_elements=[
            [dict(type='bookcase'),dict(type='media',width_in=60,upper=dict(type='panel')),dict(type='bookcase')],
            [dict(type='cabinet',variant='doors',upper=dict(type='shelf'))],
            [dict(type='seat',width_in=48,variant='cubbies',upper=dict(type='lockers'))],
            [dict(type='tall'),dict(type='laundry',width_in=60,variant='side_by_side',upper=dict(type='cabinet')),dict(type='tall')],
            [dict(type='seat',width_in=60,variant='drawers',upper=dict(type='stacked'))],
            [dict(type='seat',width_in=48,variant='drawers')],
            [dict(type='cabinet',width_in=18,variant='drawers',upper=dict(type='shelf')),dict(type='desk',width_in=42,upper=dict(type='shelf')),dict(type='cabinet',width_in=18,variant='drawers',upper=dict(type='shelf'))],
            [dict(type='hook_rail',width_in=36)]]
        for name,elements in zip(runs.BUILT_IN_PRESETS,expected_elements):
            result=runs.built_in_preset(b,'south','left',name,0)
            expected=[dict(kind='built_in',host=dict(wall='south',side='left'),at=11 if name=='window_seat' else 0,elements=elements)]
            if name in ('bookcase_wall','laundry_wall'):expected[0]['fill']=True
            if name=='mudroom_bench':expected[0]['top']=dict(height_in=84)
            if name=='laundry_wall':expected[0]['style']=dict(crown=True)
            if name=='hook_rail':expected[0]['style']=dict(face_frame=False)
            if name=='fireplace_alcoves':expected=[dict(kind='built_in',host=dict(wall='south',side='left'),at=at,fill=True,elements=elements) for at in (-2.375,8.375)]
            self.assertEqual(result,expected)
            self.assertEqual(len(result),2 if name=='fireplace_alcoves' else 1)
            for r in result:
                self.assertNotIn('id',r);self.assertEqual(r['kind'],'built_in');self.assertEqual(r['elements'],elements)
                self.assertIsNone(runs.record_error(copy.deepcopy(r)))
            if name=='window_seat':self.assertEqual(result[0]['at'],11)
            rows.append(dict(name=name,result=result))
        b['fireplaces']=[]
        with self.assertRaises(ValueError):runs.built_in_preset(b,'south','left','fireplace_alcoves')
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
assert.deepEqual(r.BUILT_IN_PRESETS,config.rows.map(c=>c.name));
for(const c of config.rows)assert.deepEqual(r.builtInPreset(config.b,'south','left',c.name,0),c.result);
config.b.fireplaces=[];assert.equal(typeof r.builtInPreset(config.b,'south','left','fireplace_alcoves'),'string');
""",dict(b=dict(b,fireplaces=[dict(id='fire:0',host=dict(wall='south',side='left'),at=3,width_ft=4)]),rows=rows)),0)

    def test_built_in_corner_butt_rule(self):
        cases=[]
        for first_kind,second_kind,depth in [('built_in','built_in',15),('built_in','kitchen',15),('kitchen','built_in',24),('built_in','built_in',30)]:
            b=building()
            owner=dict(record(at=3.25),kind=first_kind,elements=[dict(type='cabinet' if first_kind=='built_in' else 'base',width_in=36)])
            if depth==30: owner['elements'][0]['depth_in']=30
            other=dict(record('west',at=15.75),id='run:1',kind=second_kind,elements=[dict(type='bookcase' if second_kind=='built_in' else 'base',width_in=36)])
            b['runs']=[owner,other]
            self.assertEqual(runs.run_corners(b),[])
            butts=runs.run_corners(b,butts=True)
            self.assertEqual(len(butts),1);self.assertTrue(butts[0]['butt'])
            fit=runs.run_fit(b,other)
            self.assertEqual(fit,runs.run_fit(b,other,butts))
            corner_issues=[i for i in fit if i['kind']=='corner']
            self.assertEqual(len(corner_issues),1)
            self.assertIn('overlaps the corner run by',corner_issues[0]['message'])
            cases.extend(shared_case(b,r) for r in b['runs'])
            other['at']-=depth/12
            self.assertFalse(any(i['kind']=='corner' for i in runs.run_fit(b,other)))
            cases.extend(shared_case(b,r) for r in b['runs'])
        self.assertEqual(compare_node(cases),0)
        # Parity for exported helpers (elementSpec, upperBottom, runDepth, runCorners({butts}), runFrame.start_ft)
        # and runSlideAt on fill runs (full-wall fill and fireplace alcove fill).
        b_butt=building()
        b_butt['runs']=[dict(record(at=3.25),kind='built_in',elements=[dict(type='cabinet',width_in=36)]),
                        dict(record('west',at=15.75),id='run:1',kind='built_in',elements=[dict(type='bookcase',width_in=36)])]
        kb=runs.kitchen_run(dict(record(at=5),elements=[dict(type='fridge',variant='bare')]))
        bb=runs.kitchen_run(dict(record(at=5),kind='built_in',elements=[dict(type='seat',upper=dict(type='cabinet')),dict(type='seat',upper=dict(type='lockers')),dict(type='laundry',variant='stacked')]))
        fill_b=joined_building();fill_b['fireplaces']=[dict(id='fire:0',host=dict(wall='south',side='left'),at=3,width_ft=4)]
        alcoves=runs.built_in_preset(fill_b,'south','left','fireplace_alcoves')
        fill_frame=runs.run_frame(fill_b,alcoves[0])
        self.assertEqual(fill_frame['start_ft'],1)
        nonfill_frame=runs.run_frame(fill_b,record(at=5))
        self.assertEqual(nonfill_frame['start_ft'],5)
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
assert.deepEqual(r.elementSpec(config.bb,config.bb.elements[2]),config.laundry_spec);
assert.equal(r.upperBottom(config.kb,config.kb.elements[0]),config.kb_ub);
assert.equal(r.upperBottom(config.bb,config.bb.elements[0]),config.bb_ub_closed);
assert.equal(r.upperBottom(config.bb,config.bb.elements[1]),config.bb_ub_open);
assert.equal(r.runDepth(config.kb),config.kb_depth);
assert.equal(r.runDepth(config.bb),config.bb_depth);
assert.deepEqual(r.runCorners(config.b_butt),[]);
assert.deepEqual(r.runCorners(config.b_butt,{butts:true}),config.butts);
assert.deepEqual(r.runFit(config.b_butt,config.b_butt.runs[1],r.runCorners(config.b_butt,{butts:true})),r.runFit(config.b_butt,config.b_butt.runs[1]));
assert.equal(r.runFrame(config.fill_b,config.alcoves[0]).start_ft,1);
assert.equal(r.runFrame(config.fill_b,config.nonfill).start_ft,5);
// Full-wall fill run slides freely across [line.start, line.end] with no width_ft offset.
const fullRun={kind:'built_in',fill:true,host:{wall:'south',side:'left'},at:3,elements:[{type:'bookcase'}]};
const fullFrame={line:{start:-5.75,end:11.75},width_ft:17.5};
for(const at of [-5.75,0,3,11.75])assert.equal(r.runSlideAt(fullRun,fullFrame,at),at);
assert.equal(r.runSlideAt(fullRun,fullFrame,-20),-5.75);
assert.equal(r.runSlideAt(fullRun,fullFrame,20),11.75);
// Fireplace alcove run's at can move across its own span.
const af=r.runFrame(config.fill_b,config.alcoves[0]);
for(const at of [-5.75,-4,-2.375,0,1])assert.equal(r.runSlideAt(config.alcoves[0],af,at),at);
""",dict(kb=kb,bb=bb,b_butt=b_butt,fill_b=fill_b,alcoves=alcoves,nonfill=record(at=5),
         laundry_spec=runs.element_spec(bb,bb['elements'][2]),
         kb_ub=runs.upper_bottom(kb,kb['elements'][0]),
         bb_ub_closed=runs.upper_bottom(bb,bb['elements'][0]),
         bb_ub_open=runs.upper_bottom(bb,bb['elements'][1]),
         kb_depth=runs.run_depth(kb),bb_depth=runs.run_depth(bb),
         butts=runs.run_corners(b_butt,butts=True))),0)

    def test_built_in_window_heights_and_materials(self):
        b=joined_building();cases=[]
        b['openings']=[dict(id='w',wall='south',kind='window',at=3,width=4,sill=3,head=7)]
        for type_,variant,kind in [('tall',None,'window'),('filler',None,'window'),('laundry','stacked','window'),('seat',None,None),('laundry',None,'sill')]:
            e=dict(type=type_)
            if variant:e['variant']=variant
            r=dict(record(at=5),kind='built_in',elements=[e])
            kinds=[i['kind'] for i in runs.run_fit(b,r)]
            if kind:self.assertIn(kind,kinds)
            else:self.assertEqual(kinds,[])
            cases.append(shared_case(b,r))
        r=dict(record(at=5),kind='built_in',elements=[dict(type='cabinet')],materials={k:dict(id='floor',color='#112233') for k in runs.BUILT_IN_SLOTS})
        self.assertIsNone(runs.record_error(r));cases.append(shared_case(b,r))
        # Non-fill defaults are explicit after parsing; fill defaults stay shared.
        for fill in (True,False):
            r=dict(record(at=5),kind='built_in',fill=fill,elements=[dict(type='cabinet',width_in=24),dict(type='cabinet')])
            self.assertIsNone(runs.record_error(r))
            self.assertEqual('width_in' in r['elements'][0],fill)
            expanded=runs.kitchen_run(r);self.assertIsNone(runs.record_error(expanded));self.assertEqual(expanded,r)
            cases.append(shared_case(b,r))
        self.assertEqual(compare_node(cases),0)

    def test_joined_face_line_and_stops(self):
        b=joined_building(); r=record(at=11.75)
        r['elements']=[dict(type='base',width_in=48) for _ in range(4)]
        expected=dict(walls=[dict(wall='before',offset_ft=-6,reversed=False,side='left'),
                            dict(wall='south',offset_ft=0,reversed=False,side='left'),
                            dict(wall='after',offset_ft=6,reversed=False,side='left')],start=-5.75,end=11.75,
                      a_point=[0,0],b_point=[18,0])
        self.assertEqual(wall_face_line(b,r['host']),expected)
        self.assertEqual(runs.run_fit(b,r),[])
        self.assertEqual(runs.default_run_at(b,'south','left',16),11.75)
        cases=[shared_case(b,r)]
        for kind in ['near','thickness','bend','level','ghost','proposal','separator','plane']:
            c=copy.deepcopy(b)
            if kind=='near': c['joints'][7]['at'][1]=4
            elif kind=='thickness': c['walls'][2]['thickness']=1
            elif kind=='bend': c['joints'][3]['at'][1]=1
            elif kind=='plane':
                c['walls'][2].pop('joints');c['walls'][2].update(exterior=True,**{'from':[12,0],'to':[18,0]})
            elif kind=='level': c['walls'][2]['level']='upper'
            elif kind=='separator': c['walls'][2]['kind']='separator'
            else: c['walls'][2]['state']=kind
            with self.subTest(kind=kind):
                self.assertEqual([w['wall'] for w in wall_face_line(c,r['host'])['walls']],['before','south'])
                self.assertTrue(any(i['kind']=='wall_end' for i in runs.run_fit(c,r)))
                cases.append(shared_case(c,r))
        c=copy.deepcopy(b);c['walls'][2]['joints'].reverse()
        line=wall_face_line(c,r['host'])
        self.assertEqual(line['walls'][2],dict(wall='after',offset_ft=12,reversed=True,side='right'))
        self.assertEqual(runs.run_fit(c,r),[])
        cases.append(shared_case(c,r))
        # At an isolated end, a partition entirely behind this face gives no clearance.
        c=joined_building();c['walls']=[w for w in c['walls'] if w['id'] in ('south','far1','far2')]
        f=wall_face_frame(c,r['host'],0)
        self.assertEqual((f['start'],f['end']),(0,6))
        self.assertEqual(wall_face_line(c,r['host'])['start'],0)
        cases.append(shared_case(c,record(at=6)))
        self.assertEqual(compare_node(cases),0)

    def test_unsplit_t_wall_blocks_joint_on_this_face(self):
        b=joined_building()
        b['walls']=[w for w in b['walls'] if w['id']!='far1']
        b['walls'].append(dict(id='through',level='ground',**{'from':[6,-4],'to':[6,4]},thickness=.8))
        cases=[]
        for wall,start,end in [('south',.4,11.75),('before',.25,5.6)]:
            r=record(wall,at=5)
            line=wall_face_line(b,r['host'])
            self.assertEqual((line['start'],line['end']),(start,end))
            self.assertNotIn('before' if wall=='south' else 'south',[e['wall'] for e in line['walls']])
            cases.append(shared_case(b,r))
        self.assertEqual(compare_node(cases),0)
        # A through-wall in the middle of an unsplit host is deliberately ignored.
        b['walls']=[w for w in b['walls'] if w['id'] in ('before','through')]
        b['walls'][0]['joints']=['j0','j2']
        self.assertEqual(wall_face_line(b,record('before')['host'])['end'],12)

    def test_plane_rejection_is_independent_of_neighbour_direction(self):
        cases=[]
        for reverse in (False,True):
            b=joined_building()
            b['walls']=[w for w in b['walls'] if w['id'] in ('before','south')]
            w=b['walls'][1];w.pop('joints')
            a,z=[6,0],[36,30*.0009]
            w.update({'from':z if reverse else a,'to':a if reverse else z})
            r=record('before',at=4)
            self.assertEqual([e['wall'] for e in wall_face_line(b,r['host'])['walls']],['before'])
            cases.append(shared_case(b,r))
        self.assertEqual(compare_node(cases),0)

    def test_oversized_slide_and_precomputed_corners(self):
        b=joined_building();r=record(at=-2.75)
        b['runs']=[r,dict(record('west',at=11.75),id='run:1')]
        self.assertEqual(len(runs.run_corners(b)),1)
        for value in b['runs']:
            self.assertEqual(runs.run_fit(b,value,runs.run_corners(b)),runs.run_fit(b,value))
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
const corners=r.runCorners(config.building);
assert.equal(corners.length,1);
for(const run of config.building.runs)assert.deepEqual(r.runFit(config.building,run,corners),r.runFit(config.building,run));
for(const side of ['left','right']){
 const run={host:{side}},f={line:{start:0,end:6},width_ft:9};
 const positions=side==='left'?[6,6.5,7,8,8.5,9]:[-3,-2.5,-2,-1,-.5,0];
 for(const sequence of [positions,[...positions].reverse()])for(const at of sequence)assert.equal(r.runSlideAt(run,f,at),at);
 assert.equal(r.runSlideAt(run,f,-100),positions[0]);assert.equal(r.runSlideAt(run,f,100),positions.at(-1));
}
// Every call sees current joint coordinates and ids, even with reused arrays.
const b=config.building,wall=b.walls.find(w=>w.id==='after');
const {wallFaceLine}=await import(file('static/twin/wall_face.js'));
assert.equal(wallFaceLine(b,{wall:'south',side:'left'}).end,11.75);
b.joints.find(j=>j.id==='j3').at[1]=1;
assert.equal(wallFaceLine(b,{wall:'south',side:'left'}).end,5.75);
""",dict(building=b)),0)

    def test_missing_wall_id_and_positive_zero(self):
        b=joined_building();b['walls'].append(dict(level='ground',**{'from':[99,0],'to':[100,0]}))
        self.assertEqual(wall_face_line(b,record()['host'])['start'],-5.75)
        self.assertIsNone(wall_face_line(b,dict(wall=None,side='left')))
        self.assertIsNone(wall_face_frame(b,dict(wall=None,side='left'),0))
        self.assertEqual(node(r"""
const {wallFaceLine,wallFaceFrame}=await import(file('static/twin/wall_face.js'));
assert.equal(wallFaceLine(config.building,{wall:null,side:'left'}),null);
assert.equal(wallFaceFrame(config.building,{wall:null,side:'left'},0),null);
assert.equal(wallFaceLine(config.building,{side:'left'}),null);
assert.equal(wallFaceFrame(config.building,{side:'left'},0),null);
""",dict(building=b)),0)
        self.assertIsNone(wall_face_line(b,dict(side='left')))
        c=joined_building();del next(w for w in c['walls'] if w['id']=='after')['id']
        line=wall_face_line(c,record()['host'])
        self.assertEqual([w['wall'] for w in line['walls']],['before','south'])
        self.assertEqual(line['end'],6)
        self.assertEqual(node(r"""
const {wallFaceLine}=await import(file('static/twin/wall_face.js'));
const line=wallFaceLine(config.building,{wall:'south',side:'left'});
assert.deepEqual(line.walls.map(w=>w.wall),['before','south']);assert.equal(line.end,6);
""",dict(building=c)),0)
        b['walls']=[dict(id='south',level='ground',thickness=0,**{'from':[0,0],'to':[-6,0]})]
        line=wall_face_line(b,record()['host'])
        import math
        self.assertEqual(math.copysign(1,line['start']),1)
        self.assertEqual(compare_node([shared_case(b,record())]),0)
        self.assertEqual(node(r"""
const {wallFaceLine,wallFaceFrame}=await import(file('static/twin/wall_face.js'));
const host={wall:'south',side:'left'},line=wallFaceLine(config.building,host),frame=wallFaceFrame(config.building,host,0);
for(const v of [line.start,line.end,frame.start,frame.end,...line.walls.map(w=>w.offset_ft)])assert.ok(!Object.is(v,-0));
""",dict(building=b)),0)

    def test_neighbour_obstacles_and_reversed_mapping(self):
        cases=[]
        for reverse in (False,True):
            for kind in ('door','window','fireplace','run'):
                b=joined_building();r=record(at=11)
                if reverse:b['walls'][2]['joints'].reverse()
                side='right' if reverse else 'left'
                at=3
                if kind in ('door','window'):
                    b['openings']=[dict(id='o',wall='after',kind=kind,at=at,width=1,sill=2,head=7)]
                elif kind=='fireplace':
                    b['fireplaces']=[dict(id='fire:0',host=dict(wall='after',side=side),at=at,width_ft=3)]
                else:
                    b['runs']=[dict(record('after',side,at),id='run:1')]
                with self.subTest(reverse=reverse,kind=kind):
                    self.assertIn('sill' if kind=='window' else kind,[i['kind'] for i in runs.run_fit(b,r)])
                    if kind=='window':
                        self.assertEqual(runs.run_upper_cuts(b,r),[dict(element=0,lo_ft=9.5,hi_ft=11)])
                        self.assertEqual(runs.run_upper_messages(b,r),['Upper over the base stops at the window'])
                    cases.append(shared_case(b,r))
                    expected_at={'window':11.75,'run':6,'fireplace':7.5,'door':8.5}[kind]
                    self.assertEqual(runs.default_run_at(b,'south','left',3),expected_at)
                    self.assertEqual(node(r"""
const {defaultRunAt}=await import(file('static/twin/kitchen_runs.js'));
assert.equal(defaultRunAt(config.building,'south','left',3),config.at);
""",dict(building=b,at=expected_at)),0)
                    # The opposite face must not block this run.
                    if kind in ('fireplace','run'):
                        b['fireplaces' if kind=='fireplace' else 'runs'][0]['host']['side']='left' if reverse else 'right'
                        self.assertEqual(runs.run_fit(b,r),[])
                        cases.append(shared_case(b,r))
        self.assertEqual(compare_node(cases),0)

    def test_joined_probe_reaches_room_beyond_anchor(self):
        b=joined_building()
        b['rooms']=[dict(id=name,level='ground',floor_offset_ft=floor,polygon=[[a,0],[z,0],[z,12],[a,12]])
                    for name,a,z,floor in [('before',0,6,1),('middle',6,12,0),('after',12,18,2)]]
        cases=[]
        for at,room,floor in [(-1,'before',1),(10,'after',2)]:
            r=record(at=at);f=runs.run_frame(b,r)
            self.assertEqual((f['room']['id'],f['floor']),(room,floor))
            cases.append(shared_case(b,r))
        self.assertEqual(compare_node(cases),0)

    def test_corner_uses_true_line_ends(self):
        b=joined_building()
        b['joints'].extend([dict(id='west_split',level='ground',at=[0,6]),dict(id='west_far',level='ground',at=[-4,6])])
        b['walls'][5]['joints']=['j5','west_split']
        b['walls'].extend([dict(id='west_end',level='ground',joints=['west_split','j0'],thickness=.5),
                           dict(id='west_partition',level='ground',joints=['west_split','west_far'],thickness=.5)])
        b['runs']=[record(at=-2.75),dict(record('west',at=11.75),id='run:1')]
        self.assertEqual(runs.run_corners(b),[dict(owner='run:0',owner_end='end',other='run:1',other_end='start',corner=[.25,.25],style='blind')])
        self.assertTrue(any(i['kind']=='corner' for i in runs.run_fit(b,b['runs'][1])))
        self.assertEqual(compare_node([shared_case(b,r) for r in b['runs']]),0)

    def test_corner_owner_must_be_wide_base(self):
        cases=[]
        for typ,width,label in [('range',30,'Range'),('filler',6,'Filler'),('base',30,'Base'),('base',36,'Base')]:
            b=building();owner=record(at=.25+width/12)
            owner['elements']=[dict(type=typ,width_in=width)]
            b['runs']=[owner,dict(record('west',at=13.75),id='run:1')]
            issues=[i for i in runs.run_fit(b,owner) if i['kind']=='corner']
            self.assertEqual([i['message'] for i in issues],[] if typ=='base' and width>=36 else
                [f"{label} can't turn the corner; end the run with a base cabinet 36 in or wider."])
            self.assertTrue(all(i['element']==0 for i in issues))
            cases.extend(shared_case(b,r) for r in b['runs'])
        self.assertEqual(compare_node(cases),0)

    def test_element_count_has_no_upper_limit(self):
        r=dict(record(),elements=[dict(type='base') for _ in range(81)])
        self.assertIsNone(runs.record_error(r))
        self.assertEqual(node(r"""
const {recordError}=await import(file('static/twin/kitchen_runs.js'));
assert.equal(recordError(config.record),null);assert.equal(config.record.elements.length,81);
""",dict(record=r)),0)

    def test_nearest_corner_ends(self):
        b=building()
        # Reverse west so the short other run ends, rather than starts, at north.
        b['walls'][3]['joints']=['j0','j3']
        owner=record('north',at=19.75+1/12)
        owner['elements']=[dict(type='filler',width_in=1)]
        other=dict(record('west','right',13.75),id='run:1')
        other['elements']=[dict(type='base',width_in=24)]
        b['runs']=[owner,other]
        self.assertEqual([(p['owner_end'],p['other_end']) for p in runs.run_corners(b)],[('end','end')])
        self.assertEqual(compare_node([shared_case(b,r) for r in b['runs']]),0)

    def test_corner_room_side_and_orientation(self):
        cases=[]
        for at,width,expected in [(16.5,12,3),(17.8,24,0),(18,24,None)]:
            with self.subTest(at=at):
                b=building(); owner=record(at=3.25)
                other=dict(record('west',at=at),id='run:1')
                other['elements']=[dict(type='base',width_in=width)]
                b['runs']=[owner,other]
                hits=[i['overrun_in'] for i in runs.run_fit(b,other) if i['kind']=='corner']
                self.assertEqual(hits,[expected] if expected else [])
                self.assertEqual(len(runs.run_corners(b)),0 if expected is None else 1)
                cases.extend(shared_case(b,r) for r in b['runs'])
        self.assertEqual(compare_node(cases),0)

    def test_reflex_and_different_room_corners(self):
        b=building()
        b['joints']=[dict(id=f'p{i}',level='ground',at=p) for i,p in enumerate([[10,16],[10,8],[20,8]])]
        b['walls']=[dict(id='a',joints=['p0','p1'],level='ground',thickness=.5),
                    dict(id='b',joints=['p1','p2'],level='ground',thickness=.5)]
        b['rooms']=[dict(id='L',level='ground',polygon=[[0,0],[20,0],[20,8],[10,8],[10,16],[0,16]])]
        b['runs']=[record('a','right',8.25),dict(record('b','right',.25),id='run:1')]
        self.assertEqual(runs.run_corners(b),[])
        cases=[shared_case(b,r) for r in b['runs']]
        b=building(); b['rooms'][0]['polygon']=[[0,0],[20,16],[0,16]]
        b['rooms'][1]['polygon']=[[0,0],[20,0],[20,16]]
        b['runs']=[record(at=3.25),dict(record('west',at=15.75),id='run:1')]
        self.assertNotEqual(*(runs.run_frame(b,r)['room']['id'] for r in b['runs']))
        self.assertEqual(runs.run_corners(b),[])
        cases.extend(shared_case(b,r) for r in b['runs'])
        self.assertEqual(compare_node(cases),0)

    def test_midpoint_room_floor_and_fallback(self):
        b=building(); cases=[]
        for at,room,floor in [(10,'left',3.5),(3,'left',3.5),(21,'right',3)]:
            with self.subTest(at=at):
                r=record(at=at); f=runs.run_frame(b,r)
                self.assertEqual((f['room']['id'],f['floor']),(room,floor))
                self.assertEqual(f['face'],[at,.25])
                cases.append(shared_case(b,r))
        # No room at the midpoint: retain the authored endpoint's room and floor.
        b['rooms'][0]['polygon']=[[4,0],[10,0],[10,16],[4,16]]
        r=record(at=4.5);f=runs.run_frame(b,r)
        self.assertEqual((f['room']['id'],f['floor']),('left',3.5))
        cases.append(shared_case(b,r))
        self.assertEqual(compare_node(cases),0)

    def test_fit_rounding_and_fridge_height(self):
        cases=[]
        for overrun,expected in [(.04,[]),(.051,[.1]),(.151,[.2])]:
            with self.subTest(overrun=overrun):
                b=building();r=record(at=3.25-overrun/12)
                self.assertEqual([i['overrun_in'] for i in runs.run_fit(b,r)],expected)
                cases.append(shared_case(b,r))
        b=building();b['rooms'][0]['ceiling']=6
        r=record(at=5,uppers=dict(bottom_in=48,height_in=12));r['elements']=[dict(type='fridge')]
        self.assertEqual(runs.run_fit(b,r),[dict(element=0,kind='ceiling',overrun_in=4,message='Fridge passes the ceiling by 4 in.')])
        cases.append(shared_case(b,r))
        self.assertEqual(compare_node(cases),0)

    def test_door_without_sill(self):
        b=building();b['openings']=[dict(id='d',kind='door',wall='south',at=2,width=1)]
        r=record(at=4)
        self.assertEqual(runs.run_fit(b,r),[dict(element=0,kind='door',overrun_in=12,message='Base overlaps a door by 12 in.')])
        cases=[shared_case(b,r)]
        self.assertEqual(compare_node(cases),0)

    def test_same_face_fields(self):
        b=building();r=record(at=4)
        b['fireplaces']=[dict(id='fire:0',host=dict(wall='south',side='left',legacy=True),at=5,width_ft=3)]
        self.assertEqual([i['kind'] for i in runs.run_fit(b,r)],['fireplace'])
        self.assertEqual(compare_node([shared_case(b,r)]),0)
        expected=runs.default_run_at(b,'south','left',14)
        self.assertIsNone(expected)  # Neither side of the fireplace holds 14 ft.
        self.assertEqual(node(r"""
const {defaultRunAt}=await import(file('static/twin/kitchen_runs.js'));
assert.equal(defaultRunAt(config.building,'south','left',14),config.expected);
""",dict(building=b,expected=expected)),0)
        for host in [None, 'south', [], 7]:
            b['fireplaces'][0]['host']=host
            self.assertIsNone(runs._host_span(wall_face_line(b,r['host']),b['fireplaces'][0],0,1))

    def test_shared_contract(self):
        cases = []
        def check(b, r, expected=None):
            fit = runs.run_fit(b, r)
            if expected is not None:
                self.assertEqual(fit, expected)
            cases.append(shared_case(b,r))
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
        self.assertEqual(compare_node(cases),0)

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
                   ({'kind':'bad'}, 'Choose kitchen, built_in, island, bath or bath_floor for the run kind.'),
                   ({'elements':[]}, 'Choose at least 1 kitchen run element.'),
                   ({'elements':[{'type':'bad'}]}, 'Choose a valid kitchen run element.'),
                   ({'elements':[{'type':{'toString':None}}]}, 'Choose a valid kitchen run element.'),
                   ({'elements':[{'type':'base','width_in':8}]}, 'Choose a Base width from 9 to 48 in.'),
                   ({'elements':[{'type':'base','variant':'bad'}]}, 'Choose a valid Base variant.'),
                   ({'elements':[{'type':'base','upper':{'type':'hood'}}]}, 'Choose a valid upper for Base.'),
                   ({'elements':[{'type':'pantry','upper':{'type':'cabinet'}}]}, 'Choose a valid upper for Pantry.'),
                   ({'elements':[{'type':'base','model':'x'}]}, 'Choose a Library model only for an appliance.'),
                   ({'elements':[{'type':'range','model':''}]}, 'Choose a Library model for the appliance.'),
                   ({'style':{'door':'bad'}}, 'Choose valid kitchen run style settings.'),
                   ({'uppers':{'height_in':97}}, 'Choose an upper height from 6 to 96 in.'),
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
                check(dict(record(),elements=[dict(type=typ,variant=variant,**({'width_in':36} if typ=='wine_column' and variant=='double' else {}))]))
            for upper in spec['uppers']:
                e=dict(type=typ,upper=dict(type=upper))
                if upper=='niche':
                    if spec['width_in'][1]<24:
                        check(dict(record(),elements=[e]),'A niche needs an upper at least 24 in wide.');continue
                    e['width_in']=max(24,spec['width_in'][2])
                check(dict(record(),elements=[e]))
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

    def test_island_record_and_refusals(self):
        cases = []
        def check(r, words=None):
            original = copy.deepcopy(r); error = runs.record_error(r)
            self.assertEqual(error, words)
            if error: self.assertEqual(r, original)
            cases.append(dict(input=original, output=r, error=error))
        def island(**fields):
            return {**dict(id='run:0', kind='island', host=dict(floor='left'), at=[5, 8],
                           elements=[dict(type='base', width_in=36)]), **fields}
        # Canonical round trip: defaults dropped, all-default sub-objects dropped.
        r = island(rotation=0, faces='front', seating=dict(side='back', overhang_in=12),
                   ends=dict(left='panel', right='panel'),
                   style=dict(door='shaker', hardware='bar', toe_kick=True, crown=False),
                   materials=dict(box=None))
        r['elements'][0].update(variant='doors', upper=dict(type='none'))
        check(r)
        self.assertEqual(r, island())
        # Rotation 360 -> dropped; -90 -> 270; 37 kept.
        r360 = island(rotation=360); check(r360); self.assertNotIn('rotation', r360)
        rn90 = island(rotation=-90); check(rn90); self.assertEqual(rn90['rotation'], 270)
        r37 = island(rotation=37, faces='both', seating=dict(side='none', overhang_in=12),
                     ends=dict(left='waterfall', right='panel'))
        check(r37)
        self.assertEqual(r37['seating'], dict(side='none'))
        self.assertEqual(r37['ends'], dict(left='waterfall'))
        # kitchenRun() fills island defaults and round-trips through recordError().
        full = runs.kitchen_run(island())
        self.assertEqual(full['rotation'], 0)
        self.assertEqual(full['faces'], 'front')
        self.assertEqual(full['seating'], dict(side='back', overhang_in=12))
        self.assertEqual(full['ends'], dict(left='panel', right='panel'))
        self.assertEqual(full['elements'][0]['upper'], dict(type='none'))
        self.assertNotIn('uppers', full); self.assertNotIn('corners', full)
        self.assertIsNone(runs.record_error(full)); self.assertEqual(full, island())
        # Allowed island types and materials.
        for typ in runs.ISLAND_TYPES:
            check(island(elements=[dict(type=typ)]))
        check(island(materials={k: dict(id='floor', color='#112233') for k in runs.ISLAND_SLOTS}))
        # Refusals: tall types, built-in types, uppers, forbidden fields, bad host, non-finite at, seating/faces.
        for typ, label in [('oven_tower', 'oven tower'), ('pantry', 'pantry'), ('fridge', 'fridge')]:
            check(island(elements=[dict(type=typ)]),
                  f"Tall elements can't stand in an island; put the {label} on a wall run.")
        for bad_el in [dict(type='cabinet'), dict(type='bookcase'), dict(type='seat')]:
            err = runs.record_error(copy.deepcopy(island(elements=[bad_el])))
            self.assertIsInstance(err, str)
            check(island(elements=[bad_el]), err)
        for bad_up in ['cabinet', 'glass', 'shelf', 'hood']:
            err = runs.record_error(copy.deepcopy(island(elements=[dict(type='range', upper=dict(type=bad_up))])))
            self.assertIsInstance(err, str)
            check(island(elements=[dict(type='range', upper=dict(type=bad_up))]), err)
        for field_patch in [dict(uppers={}), dict(corners={}), dict(fill=True), dict(top='ceiling'),
                            dict(extension=dict(end='end')), dict(host=dict(wall='south', side='left')),
                            dict(host=dict(floor=123)), dict(host=dict(floor='left', extra=1)),
                            dict(at=5), dict(at=[1]), dict(at=[1, 2, 3]),
                            dict(materials=dict(backsplash=dict(id='floor', color='#112233'))),
                            dict(faces='bad'), dict(seating=dict(side='front')),
                            dict(seating=dict(overhang_in=5)), dict(seating=dict(overhang_in=25)),
                            dict(ends=dict(left='bad'))]:
            cand = island(**field_patch)
            err = runs.record_error(copy.deepcopy(cand))
            self.assertIsInstance(err, str, field_patch)
            check(cand, err)
        for at in [[float('nan'), 5], [5, float('inf')], [True, 5]]:
            self.assertIsInstance(runs.record_error(island(at=at)), str)
        check(island(faces='both'))
        check(island(faces='both', seating=dict(side='back')))
        # Extension canonical form on kitchen, refused on built-in and island.
        k_ext = record(extension=dict(end='end', length_in=36))
        check(k_ext); self.assertEqual(k_ext['extension'], dict(end='end'))
        k_ext_full = runs.kitchen_run(k_ext)
        self.assertEqual(k_ext_full['extension'], dict(end='end', length_in=36))
        self.assertIsNone(runs.record_error(k_ext_full)); self.assertEqual(k_ext_full, k_ext)
        k_ext_48 = record(extension=dict(end='start', length_in=48)); check(k_ext_48)
        self.assertEqual(k_ext_48['extension'], dict(end='start', length_in=48))
        k_ext_none = record(extension=None); check(k_ext_none); self.assertNotIn('extension', k_ext_none)
        for bad_ext in [dict(end='middle'), dict(length_in=24), dict(end='end', length_in=11), dict(end='end', length_in=73)]:
            err = runs.record_error(copy.deepcopy(record(extension=bad_ext)))
            self.assertIsInstance(err, str)
            check(record(extension=bad_ext), err)
        bi_ext = dict(record(), kind='built_in', elements=[dict(type='cabinet')], extension=dict(end='end'))
        bi_err = runs.record_error(copy.deepcopy(bi_ext)); self.assertIsInstance(bi_err, str)
        check(bi_ext, bi_err)
        for island_field in [dict(rotation=90), dict(faces='both'), dict(seating=dict(side='none')), dict(ends=dict(left='legs'))]:
            err = runs.record_error(copy.deepcopy(record(**island_field)))
            self.assertIsInstance(err, str)
            check(record(**island_field), err)
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
assert.deepEqual(r.ISLAND_TYPES,config.island_types);
assert.deepEqual(r.ISLAND_SLOTS,config.island_slots);
assert.deepEqual(r.ISLAND_DEFAULTS,config.island_defaults);
assert.deepEqual(r.EXTENSION_RANGE,config.extension_range);
assert.deepEqual(r.FIELDS,config.fields);
for(const c of config.cases){const v=structuredClone(c.input);assert.equal(r.recordError(v),c.error);assert.deepEqual(v,c.output);}
for(const at of [[NaN,5],[5,Infinity],[true,5]])assert.equal(typeof r.recordError({...config.good,at}),'string');
""", dict(cases=cases, good=island(), island_types=list(runs.ISLAND_TYPES), island_slots=list(runs.ISLAND_SLOTS),
          island_defaults=runs.ISLAND_DEFAULTS, extension_range=list(runs.EXTENSION_RANGE), fields=list(runs.FIELDS))), 0)

    def test_island_frame_fit_and_wall_skip(self):
        import math
        b = building()
        # Room 'left': [0,0]..[10,16], floor = 3 + 0.5 = 3.5.
        def island(**fields):
            return {**dict(id='run:0', kind='island', host=dict(floor='left'), at=[5, 8],
                           elements=[dict(type='base', width_in=48)]), **fields}
        # Missing / lost room -> islandFrame null, runError "Put the island on a room floor."
        self.assertIsNone(runs.run_frame(b, island()))
        self.assertEqual(runs.run_error(b, island(host=dict(floor='missing'))), 'Put the island on a room floor.')
        b_ghost = copy.deepcopy(b); b_ghost['rooms'][0]['state'] = 'ghost'
        self.assertIsNone(runs.island_frame(b_ghost, island()))
        self.assertEqual(runs.run_error(b_ghost, island()), 'Put the island on a room floor.')
        # Frame at rotation 0, 90, 37 degrees; seating back 12 in, seating left 18 in, faces both.
        frame_cases = []
        for rot in (0, 90, 37):
            r = island(rotation=rot)
            f = runs.island_frame(b, r)
            self.assertEqual(f['room']['id'], 'left')
            self.assertEqual(f['floor'], 3.5)
            self.assertEqual(f['centre'], [5, 8])
            self.assertEqual(f['box'], dict(lo=[0, 0], hi=[4, 2]))
            self.assertEqual(f['counter'], dict(lo=[-0.125, -0.125], hi=[4.125, 3]))
            rad = math.radians(rot)
            self.assertAlmostEqual(f['along'][0], math.cos(rad))
            self.assertAlmostEqual(f['along'][1], math.sin(rad))
            self.assertAlmostEqual(f['inward'][0], -math.sin(rad))
            self.assertAlmostEqual(f['inward'][1], math.cos(rad))
            # Counter footprint centre equals `at`, and winding is CCW.
            fp = f['footprint']
            self.assertEqual(len(fp), 4)
            self.assertAlmostEqual(sum(p[0] for p in fp) / 4, 5)
            self.assertAlmostEqual(sum(p[1] for p in fp) / 4, 8)
            area2 = sum(p[0]*q[1] - q[0]*p[1] for p, q in zip(fp, fp[1:] + fp[:1]))
            self.assertGreater(area2, 0)
            self.assertAlmostEqual(area2 / 2, 4.25 * 3.125)
            frame_cases.append(dict(building=copy.deepcopy(b), run=r, frame=f, error=runs.run_error(b, r), fit=runs.run_fit(b, r)))
        # Seating left 18 in
        r_left = island(seating=dict(side='left', overhang_in=18))
        fl = runs.island_frame(b, r_left)
        self.assertEqual(fl['counter'], dict(lo=[-1.5, -0.125], hi=[4.125, 2.125]))
        frame_cases.append(dict(building=copy.deepcopy(b), run=r_left, frame=fl, error=runs.run_error(b, r_left), fit=runs.run_fit(b, r_left)))
        # Faces both -> 48 in box depth
        r_both = island(faces='both', seating=dict(side='none'))
        fb = runs.island_frame(b, r_both)
        self.assertEqual(fb['box'], dict(lo=[0, 0], hi=[4, 4]))
        self.assertEqual(fb['counter'], dict(lo=[-0.125, -0.125], hi=[4.125, 4.125]))
        frame_cases.append(dict(building=copy.deepcopy(b), run=r_both, frame=fb, error=runs.run_error(b, r_both), fit=runs.run_fit(b, r_both)))
        # Non-seating leg ends extend the counter by 5 in; pin both mirrors and rotated footprints.
        for rot in (0,37):
            for ends in [dict(left='legs',right='none'),dict(left='none',right='legs'),dict(left='legs',right='legs')]:
                r_leg=island(rotation=rot,ends=ends,seating=dict(side='none'))
                f_leg=runs.island_frame(b,r_leg)
                lo_x=-5/12 if ends['left']=='legs' else -.125
                hi_x=4+(5/12 if ends['right']=='legs' else .125)
                self.assertEqual(f_leg['counter'],dict(lo=[lo_x,-.125],hi=[hi_x,2.125]))
                cx,cz=(lo_x+hi_x)/2,1
                c,s=math.cos(math.radians(rot)),math.sin(math.radians(rot))
                for actual,(x,z) in zip(f_leg['footprint'],[(lo_x,-.125),(hi_x,-.125),(hi_x,2.125),(lo_x,2.125)]):
                    self.assertAlmostEqual(actual[0],5+(x-cx)*c-(z-cz)*s)
                    self.assertAlmostEqual(actual[1],8+(x-cx)*s+(z-cz)*c)
                frame_cases.append(dict(building=copy.deepcopy(b),run=r_leg,frame=f_leg,error=None,fit=runs.run_fit(b,r_leg)))
        # A seating-side leg keeps its seating overhang, even with a leg on the other end.
        r_seat=island(ends=dict(left='legs',right='legs'),seating=dict(side='left',overhang_in=18))
        self.assertEqual(runs.island_frame(b,r_seat)['counter'],dict(lo=[-1.5,-.125],hi=[4+5/12,2.125]))
        frame_cases.append(dict(building=copy.deepcopy(b),run=r_seat,frame=runs.island_frame(b,r_seat),error=None,fit=runs.run_fit(b,r_seat)))
        # The enlarged counter changes clearance, wall penetration and room fit at either end.
        for rot in (0,37):
            for side in ('left','right'):
                bare=island(rotation=rot,seating=dict(side='none'),ends=dict(left='none',right='none'))
                for left_edge,kind in [(2.0,'walkway'),(.30,'overlap'),(.05,'room')]:
                    bare['at']=[5,8]
                    min_x=min(p[0] for p in runs.island_frame(b,bare)['footprint'])
                    bare['at'][0]+=left_edge-min_x
                    leg=copy.deepcopy(bare);leg['ends'][side]='legs'
                    fits=[runs.run_fit(b,r) for r in (bare,leg)]
                    if kind=='walkway':
                        issues=[[i for i in fit if i['kind']==kind] for fit in fits]
                        self.assertTrue(all(issues),issues)
                        self.assertGreater(max(i['overrun_in'] for i in issues[1]),max(i['overrun_in'] for i in issues[0]))
                    else:
                        self.assertFalse(any(i['kind']==kind for i in fits[0]),fits)
                        self.assertTrue(any(i['kind']==kind for i in fits[1]),fits)
                    for r,fit in zip((copy.deepcopy(bare),leg),fits):
                        frame_cases.append(dict(building=copy.deepcopy(b),run=r,frame=runs.island_frame(b,r),error=None,fit=fit))
        # Fit: room overrun (island sticking past west wall x=0 by 6 in)
        # Counter width = 4.25 ft -> half = 2.125 ft; at x = 1.625 -> left edge at -0.5 ft (6 in outside room)
        # When a room issue already exists, wall overlap is skipped so one mistake shows one line.
        r_out = island(at=[1.625, 8])
        fit_out = runs.run_fit(b, r_out)
        room_issues = [i for i in fit_out if i['kind'] == 'room']
        self.assertEqual(len(room_issues), 1)
        self.assertIsNone(room_issues[0]['element'])
        self.assertEqual(room_issues[0]['overrun_in'], 6)
        self.assertFalse(any(i['kind'] == 'overlap' for i in fit_out), fit_out)
        frame_cases.append(dict(building=copy.deepcopy(b), run=r_out, frame=runs.island_frame(b, r_out), error=None, fit=fit_out))
        # Fit: walkway on one side (front gap = 24 in -> overrun 12 in)
        # Wide room 20x16 so only front is tight; south wall face at y=0.25.
        wb = copy.deepcopy(b)
        wb['walls'] = [w for w in wb['walls'] if w['id'] != 'middle']
        wb['rooms'] = [dict(id='big', level='ground', state='settled', polygon=[[0,0],[20,0],[20,16],[0,16]])]
        # Counter depth = 3.125 ft (half = 1.5625); front edge at y = at[1] - 1.5625.
        # Want gap = 2.0 ft (24 in) from south face y=0.25 -> front at 2.25 -> at[1] = 3.8125.
        r_walk = island(host=dict(floor='big'), at=[10, 3.8125])
        fit_walk = runs.run_fit(wb, r_walk)
        self.assertEqual(fit_walk, [dict(element=None, kind='walkway', overrun_in=12,
                                         message='Walkway in front of the island is 24 in; 36 in is the usual minimum.')])
        frame_cases.append(dict(building=copy.deepcopy(wb), run=r_walk, frame=runs.island_frame(wb, r_walk), error=None, fit=fit_walk))
        # Walkway wording for back, left and right sides as well.
        for side_label, pos in [('behind', [10, 15.75 - 2.5 - 1.5625]),
                                ('left of', [0.25 + 2.0 + 2.125, 8]),
                                ('right of', [19.75 - 2.0 - 2.125, 8])]:
            r_side = island(host=dict(floor='big'), at=pos)
            fit_side = runs.run_fit(wb, r_side)
            self.assertTrue(any(i['kind'] == 'walkway' and f'Walkway {side_label} the island' in i['message'] for i in fit_side), (side_label, fit_side))
            frame_cases.append(dict(building=copy.deepcopy(wb), run=r_side, frame=runs.island_frame(wb, r_side), error=None, fit=fit_side))
        # Island inside a wall body (Should 3): 20x16 box with 0.5 ft walls (south inner face y = 0.25).
        # Front edge at y = 0.10 (1.8 in inside wall) and y = 0.24 (0.1 in inside wall) report overlap; y = 0.26 is a peninsula (skipped).
        for front_y, expected_fit in [
            (0.10, [dict(element=None, kind='overlap', overrun_in=1.8, message='Island overlaps a wall by 1.8 in.')]),
            (0.24, [dict(element=None, kind='overlap', overrun_in=0.1, message='Island overlaps a wall by 0.1 in.')]),
            (0.26, []),
        ]:
            r_wall = island(host=dict(floor='big'), at=[10, front_y + 1.5625])
            fit_wall = runs.run_fit(wb, r_wall)
            self.assertEqual(fit_wall, expected_fit, f'front_y={front_y}')
            frame_cases.append(dict(building=copy.deepcopy(wb), run=r_wall, frame=runs.island_frame(wb, r_wall), error=None, fit=fit_wall))
        # Rotated island coverage (Should 4): seating right/left, faces both, rotated walkways and rotated room overrun.
        for extra in [
            dict(rotation=37, seating=dict(side='right', overhang_in=18)),
            dict(rotation=37, seating=dict(side='left', overhang_in=9)),
            dict(rotation=90, seating=dict(side='right', overhang_in=24)),
            dict(rotation=217, faces='both', seating=dict(side='none')),
        ]:
            r_rot = island(**extra)
            frame_cases.append(dict(building=copy.deepcopy(b), run=r_rot, frame=runs.island_frame(b, r_rot),
                                    error=runs.run_error(b, r_rot), fit=runs.run_fit(b, r_rot)))
        # Walkway at rotation 37 near south wall and east wall on 20x16 box.
        r_rot_walk = island(host=dict(floor='big'), at=[16.5, 3.0], rotation=37)
        fit_rot_walk = runs.run_fit(wb, r_rot_walk)
        self.assertGreaterEqual(sum(i['kind'] == 'walkway' for i in fit_rot_walk), 2, fit_rot_walk)
        self.assertFalse(any(i['kind'] in ('room', 'overlap') for i in fit_rot_walk), fit_rot_walk)
        frame_cases.append(dict(building=copy.deepcopy(wb), run=r_rot_walk, frame=runs.island_frame(wb, r_rot_walk),
                                error=None, fit=fit_rot_walk))
        # Room overrun at rotation -15.
        r_rot_room = island(at=[1.8, 8], rotation=-15)
        fit_rot_room = runs.run_fit(b, r_rot_room)
        self.assertTrue(any(i['kind'] == 'room' for i in fit_rot_room), fit_rot_room)
        frame_cases.append(dict(building=copy.deepcopy(b), run=r_rot_room, frame=runs.island_frame(b, r_rot_room),
                                error=None, fit=fit_rot_room))
        # Peninsula skip: gap <= 1 in on left side against west wall face (x=0.25) -> no walkway issue on left!
        # Counter width 4.25 (half 2.125): left edge at 0.25 + 0.5/12 -> at[0] = 0.25 + 0.5/12 + 2.125
        r_pen = island(host=dict(floor='big'), at=[0.25 + 0.5/12 + 2.125, 8])
        fit_pen = runs.run_fit(wb, r_pen)
        self.assertEqual(fit_pen, [])
        frame_cases.append(dict(building=copy.deepcopy(wb), run=r_pen, frame=runs.island_frame(wb, r_pen), error=None, fit=fit_pen))
        # Overlap with another island, a wall run (with kitchen counter overhang), and a room fireplace body.
        wb_ov = copy.deepcopy(wb)
        other_isl = island(id='run:1', host=dict(floor='big'), at=[13, 8])  # overlaps at=[10,8] by 4.25-3 = 1.25 ft = 15 in
        wall_run = dict(record('south', 'left', 12), id='run:2')  # x in [9,12], y in [0.25, 2.375]
        fp = dict(id='fire:0', host=dict(wall='north', side='left'), at=10, width_ft=6, depth_ft=2)  # y in [13.75, 15.75]
        wb_ov['runs'] = [other_isl, wall_run]
        wb_ov['fireplaces'] = [fp]
        # Overlap with other island
        r_ov_isl = island(host=dict(floor='big'), at=[10, 8])
        fit_isl = runs.run_fit(wb_ov, r_ov_isl)
        self.assertTrue(any(i['kind'] == 'overlap' and i['element'] is None and i['overrun_in'] == 15 and 'island' in i['message'].lower() for i in fit_isl), fit_isl)
        frame_cases.append(dict(building=copy.deepcopy(wb_ov), run=r_ov_isl, frame=runs.island_frame(wb_ov, r_ov_isl), error=None, fit=fit_isl))
        # Overlap with wall run counter (front edge at y=2.0 vs wall run counter front at 2.375 -> 4.5 in)
        r_ov_wr = island(host=dict(floor='big'), at=[10, 2.0 + 1.5625])
        fit_wr = runs.run_fit(wb_ov, r_ov_wr)
        self.assertTrue(any(i['kind'] == 'overlap' and i['element'] is None and i['overrun_in'] == 4.5 and 'kitchen' in i['message'].lower() for i in fit_wr), fit_wr)
        frame_cases.append(dict(building=copy.deepcopy(wb_ov), run=r_ov_wr, frame=runs.island_frame(wb_ov, r_ov_wr), error=None, fit=fit_wr))
        # Overlap with fireplace body (back edge at y=14.25 vs fireplace front at 13.75 -> 6 in)
        r_ov_fp = island(host=dict(floor='big'), at=[10, 14.25 - 1.5625])
        fit_fp = runs.run_fit(wb_ov, r_ov_fp)
        self.assertTrue(any(i['kind'] == 'overlap' and i['element'] is None and i['overrun_in'] == 6 and 'fireplace' in i['message'].lower() for i in fit_fp), fit_fp)
        frame_cases.append(dict(building=copy.deepcopy(wb_ov), run=r_ov_fp, frame=runs.island_frame(wb_ov, r_ov_fp), error=None, fit=fit_fp))
        # Wall-face consumers ignore islands completely: identical results with or without an overlapping island!
        wb_no_isl = copy.deepcopy(wb); wb_no_isl['runs'] = [wall_run]
        wb_with_isl = copy.deepcopy(wb); wb_with_isl['runs'] = [wall_run, r_ov_wr]
        self.assertEqual(runs._free_spans(wb_with_isl, 'south', 'left'), runs._free_spans(wb_no_isl, 'south', 'left'))
        self.assertEqual(runs.default_run_at(wb_with_isl, 'south', 'left', 3), runs.default_run_at(wb_no_isl, 'south', 'left', 3))
        self.assertEqual(runs.run_corners(wb_with_isl), runs.run_corners(wb_no_isl))
        self.assertEqual(runs.run_fit(wb_with_isl, wall_run), runs.run_fit(wb_no_isl, wall_run))
        self.assertEqual(runs.run_upper_cuts(wb_with_isl, wall_run), runs.run_upper_cuts(wb_no_isl, wall_run))
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
assert.equal(r.runFrame(config.b,config.isl),null);
assert.equal(r.runError(config.b,{...config.isl,host:{floor:'missing'}}),'Put the island on a room floor.');
assert.equal(r.islandFrame(config.b_ghost,config.isl),null);
for(const c of config.cases){
  const got=JSON.parse(JSON.stringify(r.islandFrame(c.building,c.run)));
  const near=(a,b,p='frame')=>{
    if(typeof a==='number'&&typeof b==='number'){assert.ok(Math.abs(a-b)<1e-12,`${p}: ${a} != ${b}`);return;}
    if(Array.isArray(a)&&Array.isArray(b)){assert.equal(a.length,b.length,p);a.forEach((v,i)=>near(v,b[i],`${p}[${i}]`));return;}
    if(a&&b&&typeof a==='object'&&typeof b==='object'){assert.deepEqual(Object.keys(a).sort(),Object.keys(b).sort(),p);for(const k of Object.keys(a))near(a[k],b[k],`${p}.${k}`);return;}
    assert.deepEqual(a,b,p);
  };
  near(got,c.frame);
  assert.equal(r.runError(c.building,c.run),c.error);
  assert.deepEqual(r.runFit(c.building,c.run),c.fit);
}
assert.deepEqual(r.defaultRunAt(config.wb_with,'south','left',3),r.defaultRunAt(config.wb_no,'south','left',3));
assert.deepEqual(r.runCorners(config.wb_with),r.runCorners(config.wb_no));
assert.deepEqual(r.runFit(config.wb_with,config.wall_run),r.runFit(config.wb_no,config.wall_run));
assert.deepEqual(r.runUpperCuts(config.wb_with,config.wall_run),r.runUpperCuts(config.wb_no,config.wall_run));
""", dict(b=b, b_ghost=b_ghost, isl=island(), cases=frame_cases, wb_with=wb_with_isl, wb_no=wb_no_isl, wall_run=wall_run)), 0)

    def test_extension_span_and_fit(self):
        b = building(); cases = []
        # Extension at start and at end on BOTH left and right sides.
        for side, at, end_choice, exp_ext, exp_lo, exp_hi in [
            ('left', 8, 'end', dict(lo_ft=2, hi_ft=5), 2, 8),
            ('left', 8, 'start', dict(lo_ft=8, hi_ft=11), 5, 11),
            ('right', 8, 'end', dict(lo_ft=11, hi_ft=14), 8, 14),
            ('right', 8, 'start', dict(lo_ft=5, hi_ft=8), 5, 11),
        ]:
            r = record('middle', side, at, extension=dict(end=end_choice, length_in=36))
            sp = runs.run_span(b, r)
            f = runs.run_frame(b, r)
            self.assertEqual((sp['lo_ft'], sp['hi_ft']), (exp_lo, exp_hi))
            self.assertEqual((f['left_ft'], f['right_ft'], f['width_ft']), (exp_lo, exp_hi, 6))
            self.assertEqual(f['extension'], exp_ext)
            # Elements stay unchanged at their authored positions.
            elem_lo, elem_hi = (at - 3, at) if side == 'left' else (at, at + 3)
            self.assertEqual(f['elements'], [dict(index=0, type='base', lo_ft=elem_lo, hi_ft=elem_hi)])
            self.assertEqual(runs.run_fit(b, r), [])
            cases.append(shared_case(b, r))
        # Extension past wall end -> wall_end with element: None and "Counter extension ..."
        r_end = record('south', 'left', 5, extension=dict(end='end', length_in=36))  # elements [2,5], ext [-1,2], line.start=0.25 -> 1.25 ft = 15 in past
        fit_end = runs.run_fit(b, r_end)
        self.assertEqual(fit_end, [dict(element=None, kind='wall_end', overrun_in=15,
                                        message='Counter extension runs 15 in past the wall end.')])
        cases.append(shared_case(b, r_end))
        # Extension overlaps a door -> door with element: None
        c_door = copy.deepcopy(b); c_door['openings'] = [dict(id='d', wall='south', kind='door', at=3, width=2, sill=0, head=7)]
        r_door = record('south', 'left', 8, extension=dict(end='end', length_in=36))  # elem [5,8], ext [2,5], door [2,4] -> 24 in
        fit_door = runs.run_fit(c_door, r_door)
        self.assertEqual(fit_door, [dict(element=None, kind='door', overrun_in=24,
                                         message='Counter extension overlaps a door by 24 in.')])
        cases.append(shared_case(c_door, r_door))
        # Extension blocks another run's free span!
        c_free = copy.deepcopy(b)
        c_free['runs'] = [record('south', 'left', 19.75, extension=dict(end='end', length_in=36))]  # occupies [13.75, 19.75]
        self.assertAlmostEqual(runs.default_run_at(c_free, 'south', 'left', 3), 13.75)
        # Corner lazy_susan gate uses element width, not extended width_ft (Nit 5).
        c_corner = copy.deepcopy(b)
        c_corner['runs'] = [
            record('south', 'left', 3.25, corners=dict(end='lazy_susan')),  # 36 in base owning end corner
            dict(record('west', 'left', 13.75, extension=dict(end='end', length_in=12)), id='run:1',
                 elements=[dict(type='base', width_in=24)]),  # 24 in base + 12 in ext = 3 ft total, 2 ft elements
        ]
        self.assertEqual(runs.run_corners(c_corner)[0]['style'], 'blind')
        cases.append(shared_case(c_corner, c_corner['runs'][0]))
        self.assertEqual(compare_node(cases), 0)
        # Slide clamp with an asymmetric start extension (36 in element + 24 in extension) on left and right sides.
        self.assertEqual(node(r"""
const {defaultRunAt,runFrame,runSlideAt,runFit}=await import(file('static/twin/kitchen_runs.js'));
assert.equal(defaultRunAt(config.b,'south','left',3),13.75);
const b=config.base;
for(const [side,expLo,expHi] of [['left',3.25,13.75],['right',2.25,12.75]]){
  const r={id:'run:0',kind:'kitchen',host:{wall:'middle',side},at:8,
    elements:[{type:'base',width_in:36}],extension:{end:'start',length_in:24}};
  const f=runFrame(b,r);
  // middle line is [0.25, 15.75]; elements=3 ft, start extension=2 ft -> left [3.25, 13.75], right [2.25, 12.75].
  assert.equal(runSlideAt(r,f,0),expLo,side+' lower clamp tells below from above');
  assert.equal(runSlideAt(r,f,20),expHi,side+' upper clamp tells below from above');
  assert.equal(runSlideAt(r,f,4),4,side+' position that fits is allowed');
  assert.equal(runSlideAt(r,f,12),12,side+' position near far end that fits is allowed');
  assert.deepEqual(runFit(b,{...r,at:expLo}),[],side+' lower clamped position fits on wall');
  assert.deepEqual(runFit(b,{...r,at:expHi}),[],side+' upper clamped position fits on wall');
  // End extension keeps clamping correctly too.
  const re={...r,extension:{end:'end',length_in:36}},fe=runFrame(b,re);
  assert.equal(runSlideAt(re,fe,0),side==='left'?6.25:0.25,side+' end-ext lower clamp');
  assert.equal(runSlideAt(re,fe,20),side==='left'?15.75:9.75,side+' end-ext upper clamp');
  // Fill built-in branch stays unchanged ([line.start, line.end]).
  const rf={id:'run:0',kind:'built_in',host:{wall:'middle',side},at:8,fill:true,elements:[{type:'cabinet'}]},ff=runFrame(b,rf);
  assert.equal(runSlideAt(rf,ff,-5),0.25,side+' fill lower clamp');
  assert.equal(runSlideAt(rf,ff,25),15.75,side+' fill upper clamp');
}
""", dict(b=c_free, base=b)), 0)

    def test_fill_off_anchor_at_obstacle_end(self):
        # Fireplace in middle of south wall: [7, 11]. Free spans: [0.25, 7] and [11, 17.75].
        b = joined_building()  # south line [-5.75, 11.75]
        b['fireplaces'] = [dict(id='fire:0', host=dict(wall='south', side='left'), at=3, width_ft=4)]  # [1, 5]
        # Span 1 (low side of fireplace): [-5.75, 1] -> obstacle at hi=1 ONLY.
        # Span 2 (high side of fireplace): [5, 11.75] -> obstacle at lo=5 ONLY.
        r_low = dict(record('south', 'left', -2), kind='built_in', fill=True, elements=[dict(type='cabinet')])
        r_high = dict(record('south', 'left', 8), kind='built_in', fill=True, elements=[dict(type='cabinet')])
        # On side='left', run of width 3 ft extends [at-3, at]:
        # - r_low touches obstacle at hi=1 -> anchor at hi=1 -> at = 1 (covers [-2, 1]).
        # - r_high touches obstacle at lo=5 -> anchor at lo=5 -> at = 5 + 3 = 8 (covers [5, 8], snug to breast!).
        self.assertAlmostEqual(runs.fill_off_at(b, r_low, 3), 1)
        self.assertAlmostEqual(runs.fill_off_at(b, r_high, 3), 8)
        # Same on side='right' (run of width 3 ft extends [at, at+3]):
        b_r = building()
        b_r['fireplaces'] = [dict(id='fire:0', host=dict(wall='middle', side='right'), at=8, width_ft=4)]  # [6, 10]
        rr_low = dict(record('middle', 'right', 3), kind='built_in', fill=True, elements=[dict(type='cabinet')])   # span [0.25, 6], obstacle at hi=6
        rr_high = dict(record('middle', 'right', 13), kind='built_in', fill=True, elements=[dict(type='cabinet')]) # span [10, 15.75], obstacle at lo=10
        self.assertAlmostEqual(runs.fill_off_at(b_r, rr_low, 3), 3)    # covers [3, 6], snug to breast!
        self.assertAlmostEqual(runs.fill_off_at(b_r, rr_high, 3), 10)  # covers [10, 13], snug to breast!
        # Obstacles at BOTH ends -> keep span start (hi on left, lo on right).
        b_both = copy.deepcopy(b)
        b_both['runs'] = [dict(record('south', 'left', 11.75), id='run:1')]  # [8.75, 11.75] -> span [5, 8.75] has fire at 5 AND run at 8.75
        self.assertAlmostEqual(runs.fill_off_at(b_both, r_high, 2), 8.75)
        # No obstacles (door or wall ends only) -> keep span start.
        b_none = joined_building()
        b_none['openings'] = [dict(id='d', wall='south', kind='door', at=3, width=4, sill=0, head=7)]
        self.assertAlmostEqual(runs.fill_off_at(b_none, r_high, 3), 11.75)
        self.assertEqual(node(r"""
const {fillOffAt}=await import(file('static/twin/kitchen_runs.js'));
assert.equal(fillOffAt(config.b,config.r_low,3),1);
assert.equal(fillOffAt(config.b,config.r_high,3),8);
assert.equal(fillOffAt(config.b_r,config.rr_low,3),3);
assert.equal(fillOffAt(config.b_r,config.rr_high,3),10);
assert.equal(fillOffAt(config.b_both,config.r_high,2),8.75);
assert.equal(fillOffAt(config.b_none,config.r_high,3),11.75);
""", dict(b=b, r_low=r_low, r_high=r_high, b_r=b_r, rr_low=rr_low, rr_high=rr_high, b_both=b_both, b_none=b_none)), 0)

    def test_defaults_and_structural(self):
        b = building()
        self.assertEqual(runs.default_run_at(b,'south','left',6.5),19.75)
        self.assertEqual(runs.default_run_at(b,'middle','right',3),.25)
        self.assertIsNone(runs.default_run_at(b,'south','right',3))
        b['openings'] = [dict(id='d',wall='south',at=10,width=4,kind='door',sill=0,head=7)]
        self.assertEqual(runs.default_run_at(b,'south','left',3),19.75)
        self.assertEqual(runs.default_run_elements(79.5/12), [dict(type='sink',width_in=36),dict(type='dishwasher',width_in=24),dict(type='base',width_in=18,variant='drawers')])
        self.assertEqual(runs.default_run_elements(6.5), [dict(type='base',width_in=36)])
        self.assertEqual(runs.run_error(b,record('bad')), 'Choose a wall for the kitchen run.')
        b['walls'][0]['kind']='separator'
        self.assertEqual(runs.run_error(b,record()), 'Choose a wall for the kitchen run.')
        self.assertEqual(node(r"""
const r=await import(file('static/twin/kitchen_runs.js'));
assert.equal(r.defaultRunAt(config.b,'south','left',6.5),19.75);
assert.equal(r.defaultRunAt(config.b,'middle','right',3),.25);
assert.equal(r.defaultRunAt(config.b,'south','right',3),null);
assert.deepEqual(r.defaultRunElements(79.5/12),config.long);assert.deepEqual(r.defaultRunElements(6),config.short);
""",dict(b=building(),long=runs.default_run_elements(79.5/12),short=runs.default_run_elements(6))),0)


if __name__ == '__main__': unittest.main()
