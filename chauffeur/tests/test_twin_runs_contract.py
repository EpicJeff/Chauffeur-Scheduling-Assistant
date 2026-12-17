"""Kitchen run records, frames and fit rules share fixtures with the browser."""
import copy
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
    def test_built_in_record_types_and_refusals(self):
        cases=[]
        for kind, specs in [('kitchen',runs.ELEMENT_TYPES),('built_in',runs.BUILT_IN_TYPES)]:
            for type_,spec in specs.items():
                for variant in spec['variants'] or [None]:
                    e=dict(type=type_)
                    if variant:e['variant']=variant
                    p=dict(record(),kind=kind,elements=[e])
                    parsed=runs.kitchen_run(p)
                    allowed= ['none'] if type_=='laundry' and variant=='stacked' else spec['uppers']
                    self.assertEqual(parsed['elements'][0]['upper']['type'], 'none' if type_=='laundry' and variant=='stacked' else spec['upper'])
                    for upper in allowed:
                        value=copy.deepcopy(p);value['elements'][0]['upper']=dict(type=upper)
                        error=runs.record_error(value);self.assertIsNone(error)
                        again=copy.deepcopy(value);self.assertIsNone(runs.record_error(again));self.assertEqual(again,value)
                        cases.append(dict(source=copy.deepcopy(p)|dict(elements=[e|dict(upper=dict(type=upper))]),canonical=value,error=None))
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
        b['rooms'][0]['flat_ceiling']=False
        b['roof']=dict(sections=[dict(id='roof',kind='shed',rect=[0,0,18,12],plate=9,pitch=6,low_side='x0',overhang=0)])
        # Run covers x=9..11 and y=.25..1.5; the roof underside is 1/4 ft below its surface.
        self.assertEqual(runs.run_top(b,r),dict(top_in=159,vaulted=True));cases.append(shared_case(b,r))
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
        for first_kind,second_kind,depth in [('built_in','built_in',15),('built_in','kitchen',15),('kitchen','built_in',24)]:
            b=building()
            owner=dict(record(at=3.25),kind=first_kind,elements=[dict(type='cabinet' if first_kind=='built_in' else 'base',width_in=36)])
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
                   ({'kind':'island'}, 'Choose kitchen or built_in for the run kind.'),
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
        self.assertEqual(runs.default_run_at(b,'middle','right',3),.25)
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
assert.equal(r.defaultRunAt(config.b,'middle','right',3),.25);
assert.equal(r.defaultRunAt(config.b,'south','right',3),null);
assert.deepEqual(r.defaultRunElements(6.5),config.long);assert.deepEqual(r.defaultRunElements(6),config.short);
""",dict(b=building(),long=runs.default_run_elements(6.5),short=runs.default_run_elements(6))),0)


if __name__ == '__main__': unittest.main()
