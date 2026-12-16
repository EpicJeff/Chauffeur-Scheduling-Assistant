"""Elevation marks: executable mirrored maths, operations and ground consumers.

All Node driver files and benchmark scratch live in system TEMP.
"""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import struct
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.pop('HA_BASE_URL', None)
os.environ['CHAUFFEUR_DATA_DIR'] = tempfile.mkdtemp(prefix='chauffeur_grade_data_')

POINT = dict(kind='point', points=[[.3, .7]], heights=[2], blends=[6])
LINE = dict(kind='line', points=[[-12, 0], [12, 0]], heights=[-2, 4], blends=[3, 10])
ELL = dict(kind='line', points=[[16, 0], [0, 0], [0, 16]], heights=[4, 1, -2], blends=[4, 8, 12])
FLAT = dict(polygon=[[-6,-6],[6,-6],[6,6],[-6,6]], height=1, blend=6)
SLOPED = dict(polygon=[[8,8],[18,8],[18,18],[8,18]], height=-1, rise_ft=[0,1,3,2], blends=[2,4,8,6])
DEMO_PADS = [dict(polygon=[[x,y],[x+w,y],[x+w,y+h],[x,y+h]],height=height,blend=6)
             for x,y,w,h,height in ((8,8,20,15,-1),(40,30,25,20,1),(70,60,20,25,-2))]


def node(script, data, prefix=''):
    with tempfile.TemporaryDirectory(prefix='grade_marks_') as directory:
        driver, inputs = Path(directory)/'driver.mjs', Path(directory)/'input.json'
        driver.write_text(prefix + script, encoding='utf-8')
        inputs.write_text(json.dumps(dict(root=ROOT.as_posix(), **data)), encoding='utf-8')
        r = subprocess.run([shutil.which('node'), str(driver), str(inputs)], capture_output=True,
                           text=True, timeout=300)
        assert r.returncode == 0, r.stderr + r.stdout
        return r.stdout


def run():
    from services.twin_grade_marks import grade_mark_error, apply_grade_marks
    from services.twin_terrain import ground_at, crossing_error, validate_reads
    from services import twin_model, twin_model_ops as ops
    from services.twin_model_bridge import flatten
    from test_twin_ground_js import PREFIX
    from test_twin_sloped_ground import LEGACY, FLAT as OLD_FLAT, LEGACY_JS
    grid = [[-40+2*x, -40+2*y] for x in range(41) for y in range(41)]
    cases = [dict(marks=marks, pads=pads, points=grid) for marks, pads in
             [([POINT], []), ([LINE], []), ([ELL], []), ([POINT, LINE], []),
              ([LINE, POINT], []), ([POINT, LINE], [FLAT, SLOPED]), ([], [FLAT, SLOPED])]]
    cases += [dict(marks=[ELL], pads=[], points=[[x-1e-6,x+1e-6],[x+1e-6,x-1e-6]]) for x in (1,2,3,4,5)]
    for c in cases:
        c['expected'] = [ground_at(c['pads'], p, c['marks']) for p in c['points']]
    assert all(abs(c['expected'][0]-c['expected'][1]) < 1e-4 for c in cases[7:])
    # Marks override the complete pad surface; keep these independent of the
    # mirrored implementation so a shared ordering bug cannot pass parity.
    yard = dict(polygon=[[-20,-20],[20,-20],[20,20],[-20,20]], height=1, blend=6)
    point = dict(kind='point', points=[[0,0]], heights=[4], blends=[10])
    slope = dict(yard, rise_ft=[0,2,4,2], blends=[2,4,8,6])
    line = dict(kind='line', points=[[-20,0],[20,0]], heights=[4,4], blends=[3,3])
    sharp = dict(yard, edges=[dict(edge='sharp')]+[dict(edge='slope') for _ in range(3)])
    edge_mark = dict(point, points=[[0,-19.5]], blends=[2])
    overrides = [
        dict(pads=[yard], marks=[point], points=[[0,0],[5,0],[10,0],[15,0]], expected=[4,2.5,1,1]),
        dict(pads=[slope], marks=[line], points=[[0,0],[0,1.5],[0,4],[0,8]],
             expected=[4, (ground_at([slope],[0,1.5])+4)/2, ground_at([slope],[0,4]), ground_at([slope],[0,8])]),
        dict(pads=[sharp], marks=[edge_mark], points=[[0,-19.5],[0,-18.5],[0,-16],[0,-22],[0,-20.5]], expected=[4,2.5,1,0,2]),
    ]
    for c in overrides:
        for p, expected in zip(c['points'], c['expected']):
            assert abs(ground_at(c['pads'], p, c['marks'])-expected) < 1e-9, (p, expected)
    cases += overrides
    assert apply_grade_marks([POINT], POINT['points'][0], 0) == 2
    for t in (0,.1,.5,.9,1):
        assert abs(apply_grade_marks([LINE], [-12+24*t,0], 0)-(-2+6*t)) < 1e-12
    assert ground_at([FLAT], POINT['points'][0], [POINT]) == 2
    assert ground_at([SLOPED], [18,18], [POINT]) == 2
    assert ground_at([], [0,0], [POINT,LINE]) != ground_at([], [0,0], [LINE,POINT])
    for marks in (None, []):
        assert [ground_at([OLD_FLAT], p[:2], marks) for p in LEGACY] == [p[2] for p in LEGACY]
    # Frozen from this job's HEAD, before integration: entire demo parity grid.
    legacy_grid = [ground_at(DEMO_PADS,[x,y]) for x in range(111) for y in range(101)]
    assert hashlib.sha256(struct.pack('<'+'d'*len(legacy_grid),*legacy_grid)).hexdigest() == '66f8fd995d46792bf6759c1e88f38ab9bdeb321c2224b3d758e5cd9f39f4362b'
    invalid = [dict(POINT,kind='bad'),dict(POINT,points=[]),dict(LINE,points=[[0,0]]),
               dict(POINT,heights=[]),dict(POINT,blends=[0]),dict(POINT,heights=[51]),
               dict(POINT,points=[[True,0]]),dict(POINT,points=[[float('inf'),0]]),
               dict(POINT,heights=['2']),dict(POINT,blends=[101]),
               dict(POINT,points=[[0,0,0]]),dict(LINE,points=[[0,0]]*51)]
    assert grade_mark_error(POINT) is None
    assert grade_mark_error(LINE) is None
    assert all(grade_mark_error(m) for m in invalid)
    model = twin_model.normalize({'units': 'ft', 'buildings': [], 'site': {'lot':[[-40,-40],[40,-40],[40,40],[-40,40]]}})[0]
    actions = [dict(op='add_grade_mark', id='mark:test', **POINT),
               dict(op='update_grade_mark', id='mark:test', heights=[3]),
               dict(op='delete_grade_mark', id='mark:test')]
    steps, before = [], model
    for action in actions:
        after, _ = ops.apply(before, action)
        steps.append(dict(before=flatten(before), operation=action, marks=after['site']['grade_marks']))
        if action == actions[0]:
            assert 'grade_marks' not in model['site'], 'server must not mutate its input'
        before = after
    for action in (dict(op='add_grade_mark',id='mark:line',**LINE),
                   dict(op='update_grade_mark',id='mark:line',points=[[-10,1],[14,2]],heights=[3,-1],blends=[8,2]),
                   dict(op='delete_grade_mark',id='mark:line')):
        after, _ = ops.apply(before,action)
        steps.append(dict(before=flatten(before),operation=action,marks=after['site']['grade_marks']))
        before = after
    added, _ = ops.apply(model, actions[0])
    assert added['site']['grade_marks'][0]['src'] == {'person': True}
    assert twin_model.normalize(added)[0]['site']['grade_marks'] == added['site']['grade_marks']
    for change in ({'heights': []}, {'blends': [101]}, {'points': [[0,0],[1,1]]}, {'kind': 'bad'}):
        try:
            ops.apply(added, dict(op='update_grade_mark', id='mark:test', **change))
        except ops.Refused:
            pass
        else:
            raise AssertionError(('invalid update accepted', change))
    assert ops.apply(model, dict(op='add_grade_mark', **POINT), actor='agent')[0]['site']['grade_marks'][0].get('src') is None
    # Containment checks open lines, including a line bridging a concave notch,
    # without inventing a closing edge or dividing by zero at a lot corner.
    assert ops.apply(model, dict(op='add_grade_mark', require_inside=True, **dict(POINT,points=[[-40,-40]])))[0]
    outside = dict(POINT,points=[[41,0]])
    try:
        ops.apply(model, dict(op='add_grade_mark', require_inside=True, **outside))
    except ops.Refused as e:
        assert 'inside the lot' in str(e)
    else:
        raise AssertionError('outside point accepted')
    notched = deepcopy(model)
    notched['site']['lot'] = [[0,0],[20,0],[20,6],[6,6],[6,20],[0,20]]
    try:
        ops.apply(notched, dict(op='add_grade_mark', require_inside=True, **dict(LINE,points=[[16,4],[4,16]])))
    except ops.Refused as e:
        assert 'inside the lot' in str(e)
    else:
        raise AssertionError('line bridging notch accepted')
    for bad in invalid:
        try:
            ops.apply(model, dict(op='add_grade_mark', **bad))
        except ops.Refused:
            pass
        else:
            raise AssertionError(('accepted invalid mark', bad))
    cap = deepcopy(model)
    cap['site']['grade_marks'] = [dict(POINT,id=f'mark:{i}') for i in range(60)]
    assert len(twin_model.normalize(cap)[0]['site']['grade_marks']) == 60
    try:
        ops.apply(cap, dict(op='add_grade_mark', **POINT))
    except ops.Refused as e:
        assert str(e) == 'A lot can have at most 60 elevation points and lines.'
    else:
        raise AssertionError('cap silently exceeded')
    fixed = deepcopy(model)
    fixed['buildings'] = [dict(id='b',position=[0,0],base=0,levels=[dict(id='l',elevation=0,outline=[[0,0],[10,0],[10,10],[0,10]])])]
    fixed['site']['grade_marks'] = [POINT]
    assert crossing_error(fixed)
    fixed['buildings'][0]['foundation'] = {'mode':'auto'}
    assert crossing_error(fixed) is None
    from services import twin_fixtures
    assert twin_fixtures._building_base(fixed, fixed['buildings'][0]) == 2
    # An endpoint-outside line crossing the house still sets Auto's high ground.
    fixed['site']['grade_marks'] = [dict(LINE, points=[[-1,.7],[11,.7]], heights=[4,4], blends=[.5,.5])]
    assert twin_fixtures._building_base(fixed, fixed['buildings'][0]) == 4
    # Narrow blend reaches the footprint between its ordinary edge samples.
    near_edge = dict(POINT, id='mark:edge', points=[[4.5,-.1]], heights=[10], blends=[.5])
    near_cases = []
    for mark in (near_edge, dict(LINE, points=[[4.5,-.1],[4.5,-2]], heights=[10,10], blends=[.5,.5])):
        edge_model = deepcopy(fixed)
        edge_model['site']['grade_marks'] = [mark]
        expected = twin_fixtures._building_base(edge_model, edge_model['buildings'][0])
        assert abs(expected-8.96) < 1e-9, expected
        near_cases.append(dict(plan=edge_model, expected=expected))
        edge_model['buildings'][0]['foundation']['mode'] = 'fixed'
        assert crossing_error(edge_model)
    # A bad mark cannot cause a distant valid pad to be dropped on read.
    house = deepcopy(fixed['buildings'][0]); house['foundation']['mode'] = 'fixed'
    far_pad = dict(FLAT, id='pad:far', polygon=[[40,0],[50,0],[50,10],[40,10]])
    bad_mark = dict(POINT, id='mark:bad')
    read_site = dict(terraces=[far_pad], grade_marks=[bad_mark, dict(POINT,id='mark:low',heights=[-1])])
    notes = []
    validate_reads([house], read_site, notes)
    assert read_site['terraces'] == [far_pad] and [m['id'] for m in read_site['grade_marks']] == ['mark:low']
    assert len(notes) == 1 and notes[0].startswith('Dropped elevation point at (0.3, 0.7): ')
    # Individually safe marks can blend together above a fixed base. Keep the
    # longest safe prefix before considering pads, including an unrelated pad.
    prefix_house = deepcopy(house)
    prefix_house['base'] = 1
    marks = [dict(POINT, id='mark:' + name, points=[[5,-2]], heights=[1.5], blends=[4])
             for name in ('a', 'b', 'c')]
    assert all(crossing_error(dict(buildings=[prefix_house], site=dict(grade_marks=[mark]))) is None
               for mark in marks)
    for count in (2, 3):
        read_site = dict(terraces=[far_pad], grade_marks=deepcopy(marks[:count]))
        assert crossing_error(dict(buildings=[prefix_house], site=read_site))
        notes = []
        validate_reads([prefix_house], read_site, notes)
        assert read_site['terraces'] == [far_pad]
        assert [m['id'] for m in read_site['grade_marks']] == ['mark:a']
        assert len(notes) == count - 1
        assert all(note.startswith('Dropped elevation point at (5.0, -2.0): ') for note in notes)
        assert crossing_error(dict(buildings=[prefix_house], site=read_site)) is None
    # A rejected line uses the same position-based note as a point.
    read_site = dict(grade_marks=[dict(LINE, points=[[1.25,2.25],[3,4]], heights=[4,4])])
    notes = []
    validate_reads([house], read_site, notes)
    assert read_site['grade_marks'] == []
    assert len(notes) == 1 and notes[0].startswith('Dropped elevation line from (1.2, 2.2): ')
    # Pad-caused crossings retain their own refusal wording with marks present.
    assert crossing_error(dict(buildings=[house], site=dict(terraces=[FLAT], grade_marks=[dict(POINT,heights=[-1])]))).startswith('That pad cuts')
    # A mark safe over datum can still push a valid pad into a fixed building.
    combined_house = dict(house, base=2)
    safe_pad = dict(FLAT, id='pad:safe', polygon=[[0,0],[10,0],[10,10],[0,10]], height=1.5, blend=0)
    combined_mark = dict(POINT, id='mark:combined', points=[[5,-5]], heights=[4], blends=[10])
    combined = dict(units='ft', buildings=[combined_house], site=dict(terraces=[safe_pad], grade_marks=[]))
    assert crossing_error(dict(buildings=[combined_house], site=dict(grade_marks=[combined_mark]))) is None
    assert crossing_error(dict(buildings=[combined_house], site=dict(terraces=[safe_pad], grade_marks=[combined_mark]))).startswith('That ground cuts')
    read_site = dict(terraces=[deepcopy(safe_pad)], grade_marks=[deepcopy(combined_mark)])
    notes = []
    validate_reads([combined_house], read_site, notes)
    assert read_site['terraces'] == [safe_pad] and read_site['grade_marks'] == []
    assert len(notes) == 1 and notes[0].startswith('Dropped elevation point')
    # A bad mark over a safe pad must not evict a later unrelated valid mark.
    distant_mark = dict(POINT, id='mark:distant', points=[[50,50]], heights=[1], blends=[2])
    read_site = dict(terraces=[deepcopy(safe_pad)], grade_marks=[deepcopy(combined_mark), distant_mark])
    notes = []
    validate_reads([combined_house], read_site, notes)
    assert read_site['terraces'] == [safe_pad] and read_site['grade_marks'] == [distant_mark], read_site
    assert len(notes) == 1 and 'That ground cuts' in notes[0] and '(5.0, -5.0)' in notes[0], notes
    try:
        ops.apply(combined, dict(op='add_grade_mark', **combined_mark))
    except ops.Refused as e:
        assert str(e).startswith('That ground cuts'), str(e)
    else:
        raise AssertionError('combined mark crossing accepted')
    wall = dict(FLAT, id='pad:wall', height=1, blend=0,
                polygon=[[10,10],[20,10],[20,20],[10,20]],
                edges=[dict(edge='sharp',wall=dict(top='stepped',above_in=6))]+[dict(edge='sharp') for _ in range(3)])
    wall_plan = dict(buildings=[],site=dict(terraces=[wall]))
    host = dict(kind='retaining_wall',id=wall['id'])
    before_tops = twin_fixtures._anchor_frame(wall_plan,host)[0]['_wall_tops']
    wall_plan['site']['grade_marks'] = [dict(POINT,points=[[15,10]],heights=[4],blends=[6])]
    assert twin_fixtures._anchor_frame(wall_plan,host)[0]['_wall_tops'] != before_tops
    wall['edges'][0]['wall']['top'] = 'follow'
    marked_frame = twin_fixtures._anchor_frame(wall_plan, host)
    wall_plan['site']['grade_marks'] = [dict(POINT,points=[[15,10]],heights=[5],blends=[6])]
    assert twin_fixtures._anchor_frame(wall_plan, host)[0]['_wall_tops'] != marked_frame[0]['_wall_tops'], 'follow anchors detect reshaped wall tops'
    # An unrelated fixed house and ground fixtures still permit a local edit.
    unrelated = deepcopy(model)
    unrelated['buildings'] = [dict(house,position=[20,20])]
    unrelated['light_fixtures'] = {'light.demo': [dict(id='fixture:00000000-0000-4000-8000-000000000001',shape='point',ref='ground',at=[30,30,3],share=1)]}
    unrelated['effect_fixtures'] = [dict(id='effect:00000000-0000-4000-8000-000000000002',type='fire',shape='point',ref='ground',at=[30,30,0])]
    unrelated = twin_model.normalize(unrelated)[0]
    assert unrelated['light_fixtures'] and unrelated['effect_fixtures']
    unrelated_after, _ = ops.apply(unrelated, actions[0])
    local_case = dict(before=flatten(unrelated), operation=actions[0], after=flatten(unrelated_after))
    low_nearby = deepcopy(unrelated)
    low_nearby['buildings'][0].update(position=[0,0],base=5)
    long_line_op = dict(op='add_grade_mark',id='mark:long',kind='line',points=[[0,0],[100,0]],heights=[1,10],blends=[.5,.5])
    low_nearby_after, _ = ops.apply(low_nearby,long_line_op)
    local_height_case = dict(before=flatten(low_nearby),operation=long_line_op,after=flatten(low_nearby_after))
    kit = json.loads((ROOT/'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    script = r"""
const {groundAt,buildingBase,footprintGround,poolDatum}=await import(file('static/twin/twin_ground.js'));
const {gradeMarkError,applyGradeMarks,gradeMarksChanged}=await import(file('static/twin/grade_marks.js'));
const {applyLocal,LocalMissing}=await import(file('static/twin/editor/local_ops.js'));
const {rasterLawn,sampleLawn}=await import(file('static/twin/grass_lawn_texture.js'));
const {yardKey,yardPartKeys,buildYard}=await import(file('static/twin/twin_yard.js'));
const {buildingKey}=await import(file('static/twin/twin_generator.js'));
const {terrainGeometry}=await import(file('static/twin/twin_terrain_mesh.js'));
const {authoredGeometry}=await import(file('static/twin/bake/geometry_key.js'));
const {effectsKey}=await import(file('static/twin/effects/index.js'));
const {collectCapSurfaces,createCapSurfaceIndex}=await import(file('static/twin/sky/wet_caps.js'));
const {createHash}=await import('node:crypto');
const input=JSON.parse(readFileSync(process.argv[2]));
const invalidKinds=[null,{}, {...input.point,kind:'other'}];
for(const bad of invalidKinds)assert.ok(gradeMarkError(bad));
const near=(a,b,t=1e-9)=>assert.ok(Math.abs(a-b)<=t,`${a} != ${b}`);
for(const c of input.nearCases)near(footprintGround(c.plan,c.plan.buildings[0]).high,c.expected);
const local=input.localCase;
assert.deepEqual(applyLocal(local.before,local.operation).plan,local.after,'unrelated fixed house and fixtures stay local, equal server');
assert.throws(()=>applyLocal(input.localHeightCase.before,input.localHeightCase.operation),LocalMissing,'any old/new reach over a fixed footprint requires server validation');
{
 const plan=structuredClone(local.before);plan.buildings[0].position=[0,0];plan.buildings[0].base=5;
 for(const f of [...Object.values(plan.light_fixtures).flat(),...plan.effect_fixtures]){f.ref='absolute';f.at=[1,1,0];}
 assert.throws(()=>applyLocal(plan,local.operation),LocalMissing,'low marks near fixed buildings require validation too');
}
{
 const plan={buildings:[{id:'fixed',base:2,foundation:{mode:'fixed'},position:[0,0],levels:[{id:'l',elevation:0,outline:[[0,0],[10,0],[10,10],[0,10]]}]}],
  site:{terraces:[{id:'high',polygon:[[0,0],[10,0],[10,10],[0,10]],height:3,blend:0}],
   grade_marks:[{id:'low',kind:'line',points:[[-10,5],[20,5]],heights:[0,0],blends:[20,20]}]}};
 const before=structuredClone(plan);
 for(const op of [{op:'delete_grade_mark',id:'low'},{op:'update_grade_mark',id:'low',points:[[100,100],[120,100]]}])
  assert.throws(()=>applyLocal(plan,op),LocalMissing,'removing low ground over a high pad defers');
 assert.deepEqual(plan,before,'deferred edits remain atomic');
}
{
 const plan=structuredClone(local.before),lamp=Object.values(plan.light_fixtures)[0][0];
 Object.assign(lamp,{shape:'line',path:[[-20,6,1],[6,30,1]]});delete lamp.at;
 assert.ok(applyLocal(plan,local.operation),'unrelated diagonal fixture is outside reach despite overlapping boxes');
}
for(const target of ['building','ground-light','ground-effect','host','old-reach']) {
 const plan=structuredClone(local.before),op={...local.operation};
 if(target==='building')plan.buildings[0].position=[0,0];
 if(target==='ground-light')Object.values(plan.light_fixtures)[0][0].at=[1,1,0];
 if(target==='ground-effect')plan.effect_fixtures[0].at=[1,1,0];
 if(target==='host') {
  plan.site.furniture=[{id:'bench',at:[1,1]}];
  Object.values(plan.light_fixtures)[0][0].anchor={host:{kind:'furniture',id:'bench'},local:[0,0,0]};
 }
 if(target==='old-reach') {
  plan.site.grade_marks=[{...input.point,id:op.id}];
  plan.effect_fixtures[0].at=[1,1,0];
  op.op='update_grade_mark';op.points=[[35,-30]];
 }
 assert.throws(()=>applyLocal(plan,op),LocalMissing,target+' defers');
 if(target==='old-reach')assert.throws(()=>applyLocal(plan,{op:'batch',ops:[op]}),LocalMissing,'batch retains old reach');
}
// Cache invalidation for replacement arrays and explicit in-place edits.
const indexed=[structuredClone(input.point)];
near(applyGradeMarks(indexed,.3,.7,0),2);
indexed[0].points=[[100,100]];gradeMarksChanged(indexed);
near(applyGradeMarks(indexed,.3,.7,0),0);near(applyGradeMarks(indexed,100,100,0),2);
const replaced=[{...indexed[0],points:[[200,200]]}];
near(applyGradeMarks(replaced,200,200,0),2);near(applyGradeMarks(replaced,100,100,0),0);
const indexedLine=[{kind:'line',points:[[0,0],[2,0]],heights:[1,3],blends:[.5,.5]}];
near(applyGradeMarks(indexedLine,1,0,0),2);
Object.assign(indexedLine[0],{points:[[20,0],[22,0]],heights:[3,5],blends:[2,2]});gradeMarksChanged(indexedLine);
near(applyGradeMarks(indexedLine,1,0,0),0);near(applyGradeMarks(indexedLine,21,0,0),4);
const huge=[-1e308,1e308].map(x=>({kind:'point',points:[[x,0]],heights:[2],blends:[.5]}));
near(applyGradeMarks(huge,0,0,0),0);near(applyGradeMarks(huge,1e308,0,0),2);near(applyGradeMarks(huge,-1e308,0,0),2);
for(const c of input.cases) {
 const plan={site:{terraces:c.pads,grade_marks:c.marks}};
 c.points.forEach((p,i)=>near(groundAt(plan,...p),c.expected[i]));
}
{
 const c=input.cases.at(-3),plan={site:{terraces:c.pads,grade_marks:c.marks}},pool={polygon:[[0,0],[2,0],[2,2],[0,2]],coping:1};
 near(poolDatum(plan,pool)+.45,groundAt(plan,...pool.polygon[0])+.33);
 near(poolDatum(plan,pool),4-.12);
}
// Blank drawing heights sample pads plus existing marks before the draft
// enters the plan. The same resolved numbers are passed to local/server ops.
{
 const {createSiteDrawing}=await import(file('static/twin/editor/site_drawing.js'));
 const c=input.cases.at(-3),plan={site:{terraces:c.pads,grade_marks:c.marks}};
 const original=JSON.stringify(plan),saved=[];
 const draft=createSiteDrawing({getPlan:()=>plan,commit:op=>{saved.push(op);}});
 for(const [kind,points,heights] of [['grade_point',[[0,0]],[4]],['grade_line',[[5,0],[15,0]],[2.5,1]]]) {
  draft.start(kind,{height:'',blend:6});points.forEach(p=>draft.add(p,true));
  assert.equal(JSON.stringify(plan),original,'draft is excluded from sampled plan');
  await draft.finish();assert.deepEqual(saved.at(-1).heights,heights);
 }
}
for(const marks of [undefined,[]])assert.deepEqual(input.legacy.map(p=>groundAt({site:{terraces:[input.oldFlat],grade_marks:marks}},p[0],p[1])),input.legacyJS);
const demo={site:{lot:[[0,0],[110,0],[110,100],[0,100]],terraces:input.demoPads}};
const legacyGrid=new Float64Array(111*101);let legacyIndex=0;
for(let x=0;x<=110;x++)for(let y=0;y<=100;y++)legacyGrid[legacyIndex++]=groundAt(demo,x,y);
const digest=bytes=>createHash('sha256').update(bytes).digest('hex');
assert.equal(digest(Buffer.from(legacyGrid.buffer)),'3cc74e0857b5e3ba783bf2e28f78723e01dbefb754ba3d346a76cc6c68ce5596');
assert.equal(digest(Buffer.from(rasterLawn(demo).data.buffer)),'8070427798d82cd49409305fa84a82772909ddede305945601dbd79e4210885f');
for(const [tier,expected] of [['high','e17a38a788d982cfe42458192e13804344e31c2469eee7dcac950e69a164083a'],['low','be98e969bb745032696b06620551a2e545b2f9d6440665d05438fc5325db3708']]) {
 const mesh=terrainGeometry(demo,demo.site.lot,tier,{skirts:true}),hash=createHash('sha256');
 for(const a of [mesh.attributes.position,mesh.attributes.normal,mesh.attributes.uv,mesh.index])hash.update(Buffer.from(a.array.buffer));
 assert.equal(hash.digest('hex'),expected,'no-marks mesh byte-identical '+tier);mesh.dispose();
}
for(const s of input.steps)assert.deepEqual(applyLocal(s.before,s.operation).plan.site.grade_marks,s.marks);
const point=input.point;
assert.equal(gradeMarkError(point),'');
for(const bad of input.invalid) {
 assert.ok(gradeMarkError(bad));
 assert.throws(()=>applyLocal(input.steps[0].before,{op:'add_grade_mark',id:'bad',...bad}),LocalMissing);
}
const p={units:'ft',buildings:[],materials:{},site:{lot:[[-40,-40],[40,-40],[40,40],[-40,40]],grade_marks:[point]}};
assert.throws(()=>applyLocal({...p,site:{...p.site,grade_marks:Array.from({length:60},()=>point)}},{op:'add_grade_mark',id:'extra',...point}),/at most 60/);
assert.throws(()=>applyLocal(p,{op:'add_grade_mark',...point}),LocalMissing,'server supplies id');
const lawn=rasterLawn(p);
for(let j=0;j<lawn.height;j++)for(let i=0;i<lawn.width;i++) {
 const x=lawn.origin[0]+(i+.5)*lawn.texel,y=lawn.origin[1]+(j+.5)*lawn.texel;
 near(sampleLawn(lawn,x,y)[1],groundAt(p,x,y),.002);
}
for(const c of input.cases.slice(1,7)) {
 const q={...p,site:{...p.site,terraces:c.pads,grade_marks:c.marks}},r=rasterLawn(q);
 for(let j=0;j<r.height;j+=3)for(let i=0;i<r.width;i+=3) {
  const x=r.origin[0]+(i+.5)*r.texel,y=r.origin[1]+(j+.5)*r.texel;
  near(sampleLawn(r,x,y)[1],groundAt(q,x,y),.004);
 }
 const edited=structuredClone(q);edited.site.grade_marks.reverse();
 assert.deepEqual(rasterLawn(edited,{previous:r}).data,rasterLawn(edited).data,'mark reorder preserves layer order');
}
p.effect_fixtures=[{id:'e',type:'fire',shape:'point',ref:'ground',at:[1,1,0]}];
const keys=()=>[yardKey(p,kit,'high'),...Object.values(yardPartKeys(p,kit,'high')),authoredGeometry(p),effectsKey(p)];
const old=keys();point.heights[0]+=1;keys().forEach((k,i)=>assert.notEqual(k,old[i],'mark invalidates ground consumer '+i));
const changed=rasterLawn(p,{previous:lawn});assert.deepEqual(changed.data,rasterLawn(p).data,'mark edit incremental');
const q=structuredClone(p);q.site.grade_marks=[];assert.deepEqual(rasterLawn(q,{previous:changed}).data,rasterLawn(q).data,'mark delete incremental');
const absent=structuredClone(q);delete absent.site.grade_marks;assert.deepEqual(rasterLawn(q).data,rasterLawn(absent).data,'empty marks byte identical');
const b={id:'b',position:[0,0],levels:[{id:'l',elevation:0,outline:[[0,0],[10,0],[10,10],[0,10]]}],foundation:{mode:'auto'}};
const beforeBuilding=buildingKey(p,b,kit,'high');
near(buildingBase(p,b),3);point.heights[0]=4;near(buildingBase(p,b),4);
assert.notEqual(buildingKey(p,b,kit,'high'),beforeBuilding,'mark invalidates building and Auto cache');
point.heights[0]=2;
const capPlan={site:{grade_marks:[{kind:'point',points:[[4,-6]],heights:[-6],blends:[20]}],terraces:[{
 polygon:[[0,0],[8,0],[8,8],[0,8]],height:1,blend:0,
 edges:[{edge:'sharp',stair:{}},{edge:'sharp'},{edge:'sharp'},{edge:'sharp'}]}]}};
for(const mark of [capPlan.site.grade_marks[0],{kind:'point',points:[[1,0]],heights:[12],blends:[2]}]) {
 capPlan.site.grade_marks=[mark];
 const eager=collectCapSurfaces(capPlan),capIndex=createCapSurfaceIndex(capPlan);
 assert.ok(eager.length>1,'shaped ground creates a flight');
 for(const cap of eager) {
  const c=cap.polygon.reduce((a,p)=>[a[0]+p[0]/cap.polygon.length,a[1]+p[1]/cap.polygon.length],[0,0]);
  assert.ok(capIndex(...c,cap.top+1e-5).some(v=>JSON.stringify(v)===JSON.stringify(cap)),'mark heights bound the entire wet stair cap flight');
 }
}
for(const tier of ['high','low']) {
 const mesh=terrainGeometry(p,p.site.lot,tier),v=mesh.attributes.position;
 let peak=-Infinity;for(let i=0;i<v.count;i++)peak=Math.max(peak,v.getY(i));
 assert.ok(peak>1.8,`${tier} 2 ft / 6 ft blend visible in terrain: ${peak}`);mesh.dispose();
 for(const mark of [
  {kind:'point',points:[[.5,.5]],heights:[3],blends:[.5]},
  ...[-1,1].map(sign=>({kind:'point',points:[[2+sign*5e-9,.5]],heights:[3],blends:[.5]})),
  {kind:'line',points:[[.5,.5],[4.5,3.5]],heights:[3,3],blends:[.5,.5]},
  {kind:'line',points:[[.5,.5],[.75,.6]],heights:[3,3],blends:[.5,.5]},
  {kind:'line',points:[[.5,.5],[.5,.5]],heights:[3,3],blends:[.5,.5]}
 ]) {
  const narrow={site:{grade_marks:[mark]}},outline=[[0,0],[6,0],[6,6],[0,6]];
  const mesh=terrainGeometry(narrow,outline,tier),v=mesh.attributes.position;
  const heightAt=(x,y)=>{let peak=-Infinity;for(let i=0;i<v.count;i++)if(Math.abs(v.getX(i)-x)<1e-6&&Math.abs(-v.getZ(i)-y)<1e-6)peak=Math.max(peak,v.getY(i));return peak;};
  near(heightAt(...mark.points[0]),3,1e-5);
  if(mark.points.length===2&&mark.points[1][0]===4.5)near(heightAt(2,1.625),3,1e-5); // line/lattice crossing on both tiers
  let area=0;
  for(let i=0;i<mesh.index.count;i+=3) {
   const [a,b,c]=[0,1,2].map(j=>mesh.index.getX(i+j));
   const signed=(v.getX(b)-v.getX(a))*(v.getZ(c)-v.getZ(a))-(v.getZ(b)-v.getZ(a))*(v.getX(c)-v.getX(a));
   assert.ok(signed<0,`${tier} mark ${JSON.stringify(mark.points)} has flipped or degenerate triangle: ${signed}`);
   area-=signed/2;
  }
  near(area,36,1e-5,'refinement keeps the complete, non-overlapping surface');
  mesh.dispose();
 }
}
const editorPlan={units:'ft',buildings:[],materials:{},site:{lot:[[0,0],[8,0],[8,8],[0,8]],grade_marks:[input.point]}};
for(const tier of ['high','low']) {
 const yard=await buildYard(editorPlan,kit,tier,{viewing:false});
 assert.ok(yard.group.children.length,'editor yard with marks and no pads');
 const {disposeObject}=await import(file('static/twin/twin_library.js'));disposeObject(yard.group);
}
console.log('PASS grade marks: parity grids, legacy exactness, local/server ops, lawn G, incremental edits, keys, auto foundation, terrain mesh');
"""
    invalid_js = deepcopy(invalid)
    invalid_js[7]['points'] = [[None,0]]  # JSON cannot encode infinity.
    print(node(script, dict(cases=cases, steps=steps, point=deepcopy(POINT), invalid=invalid_js,
                            nearCases=near_cases,localCase=local_case,localHeightCase=local_height_case,
                            legacy=LEGACY,oldFlat=OLD_FLAT,legacyJS=LEGACY_JS,demoPads=DEMO_PADS,kit=kit,flat={}), PREFIX))
    # Real editor entry point, persisted read, refusal atomicity and undo/redo.
    from services import twin_store
    from test_twin_model_ops_more import _client, _people, _enforced
    twin_store.push_round(flatten(model), 'build')
    tokens, client = _people(), _client()
    with _enforced():
        denied = client.post('/api/house/editor/op', headers=tokens['child'], json={'op': actions[0]})
        assert denied.status_code == 403
        added_response = client.post('/api/house/editor/op', headers=tokens['parent'], json={'op': actions[0]})
        assert added_response.status_code == 200, added_response.text
        added_round = twin_store.current_id()
        rejected = client.post('/api/house/editor/op', headers=tokens['parent'],
                               json={'op':dict(op='update_grade_mark',id='mark:test',blends=[])})
        assert rejected.status_code == 400 and twin_store.current_id() == added_round
        edited = client.post('/api/house/editor/op', headers=tokens['parent'], json={'op': actions[1]})
        assert edited.status_code == 200, edited.text
        edited_round = twin_store.current_id()
        assert twin_store.current_model()['site']['grade_marks'][0]['heights'] == [3]
        twin_store.revert(added_round)
        assert twin_store.current_model()['site']['grade_marks'][0]['heights'] == [2]
        twin_store.revert(edited_round)
        deleted = client.post('/api/house/editor/op', headers=tokens['parent'], json={'op': actions[2]})
        assert deleted.status_code == 200 and deleted.json()['plan']['site']['grade_marks'] == []
    print('PASS grade marks: real editor API, role enforcement, refusal atomicity, saved reads and history')


def measure(base_ref='396ae1ff^', baseline=False, count=None):
    """Median of five per variant, each in a fresh Node process against base_ref."""
    from test_twin_ground_js import PREFIX
    kit = json.loads((ROOT/'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    base_commit = subprocess.check_output(
        ['git', 'rev-parse', base_ref + '^{commit}'], cwd=ROOT, encoding='utf-8').strip()
    # Snapshot every changed baseline module, including transitive dependencies.
    # Unchanged modules may safely fall through to their working-tree source.
    existing = set(subprocess.check_output(
        ['git', 'ls-tree', '-r', '--name-only', base_commit, '--', 'chauffeur/static/twin'],
        cwd=ROOT.parent, encoding='utf-8').splitlines())
    changed = subprocess.check_output(
        ['git', 'diff', '--name-only', base_commit, '--', 'chauffeur/static/twin'],
        cwd=ROOT.parent, encoding='utf-8').splitlines()
    sources = {}
    for path in changed:
        if path.endswith('.js') and path in existing:
            sources[(ROOT.parent/path).as_uri()] = subprocess.check_output(
                ['git', 'show', base_commit + ':' + path], cwd=ROOT, encoding='utf-8')
    script = r"""
const input=JSON.parse(readFileSync(process.argv[2]));
const tag='?gradeBaseline',twinRoot=file('static/twin/');
registerHooks({resolve(spec,ctx,next){
 const r=next(spec,ctx);
 return ctx.parentURL?.endsWith(tag)&&r.url.startsWith(twinRoot)&&!r.url.includes('?')?{...r,url:r.url+tag}:r;
},load(url,ctx,next){
 if(!url.endsWith(tag))return next(url,ctx);
 const clean=url.slice(0,-tag.length);
 return {source:input.sources[clean]??readFileSync(new URL(clean),'utf8'),format:'module',shortCircuit:true};
}});
const entry=name=>file('static/twin/'+name)+(input.useBase?tag:'');
const {createHash}=await import('node:crypto');
const {groundAt}=await import(entry('twin_ground.js'));
const {rasterLawn}=await import(entry('grass_lawn_texture.js'));
const {buildYard,yardPartKeys}=await import(entry('twin_yard.js'));
const {terrainGeometry}=await import(entry('twin_terrain_mesh.js'));
const {disposeObject}=await import(entry('twin_library.js'));
const rect=(x,y,w,h)=>[[x,y],[x+w,y],[x+w,y+h],[x,y+h]];
const base={units:'ft',buildings:[],materials:{},site:{lot:rect(0,0,110,100),
 terraces:[[8,8,20,15,-1],[40,30,25,20,1],[70,60,20,25,-2]].map(([x,y,w,h,height],i)=>({id:'pad-'+i,polygon:rect(x,y,w,h),height,blend:6}))}};
const marks=Array.from({length:60},(_,i)=>i%3===0?
 {id:'mark:'+i,kind:'line',points:[[4+(i%10)*10,5+Math.floor(i/10)*15],[8+(i%10)*10,10+Math.floor(i/10)*15]],heights:[1,2],blends:[4,6]}:
 {id:'mark:'+i,kind:'point',points:[[5+(i%10)*10,8+Math.floor(i/10)*15]],heights:[(i%5)-2],blends:[6]});
const plan={...base,site:{...base.site,...(input.count?{grade_marks:marks.slice(0,input.count)}:{})}};
const median=a=>[...a].sort((a,b)=>a-b)[2],repeats=100;
let checksum=0;
const sample=()=>{let sum=0;const t=performance.now();
 for(let k=0;k<repeats;k++)for(let x=0;x<=110;x++)for(let y=0;y<=100;y++)sum+=groundAt(plan,x,y);
 checksum+=sum;return (performance.now()-t)*1e6/(111*101*repeats);};
for(let i=0;i<3;i++){sample();rasterLawn(plan);}
const samples=[],gs=[],builds=[];
const build=async()=>{const t=performance.now(),yard=await buildYard(plan,kit,'high',{viewing:true});
 const ms=performance.now()-t;disposeObject(yard.group);return ms;};
for(let i=0;i<2;i++)await build();
// Rewarm after full builds exercise fractional positions and raster hot paths.
for(let i=0;i<3;i++){sample();rasterLawn(plan);}
for(let i=0;i<5;i++) {
 samples.push(sample());gs.push(rasterLawn(plan).timings.g);builds.push(await build());
}
const digest=bytes=>createHash('sha256').update(bytes).digest('hex');
const meshRows=[];
for(const tier of ['high','low']) {
 const mesh=terrainGeometry(plan,plan.site.lot,tier,{skirts:true}),hash=createHash('sha256');
 for(const a of [mesh.attributes.position,mesh.attributes.normal,mesh.attributes.uv,mesh.index])hash.update(Buffer.from(a.array.buffer));
 meshRows.push({variant:input.variant,tier,triangles:mesh.index.count/3,sha256:hash.digest('hex')});mesh.dispose();
}
const grid=new Float64Array(111*101);let k=0;for(let x=0;x<=110;x++)for(let y=0;y<=100;y++)grid[k++]=groundAt(base,x,y);
console.log(JSON.stringify({mesh:meshRows,row:{variant:input.variant,marks:input.count,
 ground_ns:median(samples),lawn_g_ms:median(gs),build_ms:median(builds),raw_ground:samples,raw_lawn:gs,raw_build:builds},
 no_mark_ground_sha256:digest(Buffer.from(grid.buffer)),no_mark_lawn_sha256:digest(Buffer.from(rasterLawn(base).data.buffer)),
 no_mark_keys_sha256:digest(JSON.stringify(yardPartKeys(base,kit,'high'))),checksum}));
"""
    variants = [('base-no-marks', True, 0)]
    if not baseline:
        variants += [('working-' + str(n), False, n) for n in ([0, 10, 60] if count is None else [0, count])]
    results = []
    for name, use_base, marks in variants:
        results.append(json.loads(node(script, dict(kit=kit, flat={}, sources=sources if use_base else {},
                                                   count=marks, useBase=use_base, variant=name), PREFIX)))
    for result in results[1:]:
        for key in ('no_mark_ground_sha256', 'no_mark_lawn_sha256', 'no_mark_keys_sha256'):
            assert result[key] == results[0][key], key + ' differs from baseline'
        if result['row']['marks'] == 0:
            assert [m['sha256'] for m in result['mesh']] == [m['sha256'] for m in results[0]['mesh']], 'no-marks mesh differs from baseline'
    return json.dumps(dict(base_ref=base_ref, base_commit=base_commit, isolated_processes=True,
                           warmup=3, build_warmup=2, post_build_warmup=3, repeats=100, runs=5,
                           order=[name for name, _, _ in variants], rows=[r['row'] for r in results],
                           mesh=[m for r in results for m in r['mesh']],
                           no_mark_ground_sha256=results[0]['no_mark_ground_sha256'],
                           no_mark_lawn_sha256=results[0]['no_mark_lawn_sha256'],
                           no_mark_keys_sha256=results[0]['no_mark_keys_sha256'],
                           checksums=[r['checksum'] for r in results]))


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--measure', action='store_true')
    parser.add_argument('--baseline', action='store_true')
    parser.add_argument('--base-ref', default='396ae1ff^')
    args = parser.parse_args()
    if args.measure or args.baseline:
        print(measure(base_ref=args.base_ref, baseline=args.baseline))
    else:
        run()
