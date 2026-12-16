"""Invented reference yard: real validators, ground/wall geometry and capture wiring."""
import copy
from contextlib import nullcontext
from pathlib import Path
import sys
import tempfile
import types
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def placed(seed, before):
    store = types.ModuleType('services.twin_store')
    store.update_model = Mock()
    services = types.ModuleType('services')
    services.twin_store = store
    with patch.dict(sys.modules, {'services': services, 'services.twin_store': store}):
        seed()
    store.update_model.assert_called_once()
    place = store.update_model.call_args.args[0]
    frozen = copy.deepcopy(before)
    after = place(before)
    assert before == frozen, 'seed must not mutate its input'
    assert place(after) == after, 'replace-by-id must be idempotent'
    return after


def run():
    from tools import demo_capture as capture, demo_seed
    from services.twin_model_bridge import assemble, flatten
    from services.twin_terrain import pad_error, inside, intersects, crossing_error, wall_top
    from services.twin_grade_marks import grade_mark_error
    from twin_editor_dom import PRELUDE, run_node

    base = assemble(demo_seed.demo_plan())[0]
    # Also prove separation when the previous optional scenes are present.
    base = placed(demo_seed.seed_sloped_pad, base)
    # grade seed calls the sloped seed too; capture each callback without I/O.
    state = [base]
    store = types.ModuleType('services.twin_store')
    store.update_model = lambda apply, *a, **kw: state.__setitem__(0, apply(state[0]))
    services = types.ModuleType('services'); services.twin_store = store
    with patch.dict(sys.modules, {'services': services, 'services.twin_store': store}):
        demo_seed.seed_grade_marks()
    before = state[0]
    model = placed(demo_seed.seed_reference_slope, before)
    plan = flatten(model)
    site = plan['site']
    pads = [p for p in site['terraces'] if p['id'].startswith('demo-ref-')]
    marks = [m for m in site['grade_marks'] if m['id'].startswith('demo-ref-')]
    assert len(pads) == 2 and 1 <= len(marks) <= 2
    for pad in pads:
        assert pad_error(copy.deepcopy(pad)) is None
        assert all(inside(site['lot'], p) for p in pad['polygon'])
    for mark in marks:
        assert grade_mark_error(mark) is None
        assert all(inside(site['lot'], p) for p in mark['points'])
    assert crossing_error(plan) is None
    upper = next(p for p in pads if p['id'] == 'demo-ref-upper-lawn')
    patio = next(p for p in pads if p['id'] == 'demo-ref-patio-pad')
    assert any(e.get('stair', {}).get('treads') for e in patio['edges'])
    courses = [i for i, e in enumerate(upper['edges']) if e.get('wall', {}).get('top') == 'stepped']
    assert len(courses) >= 4
    tops = [max(upper['height'] + upper['rise_ft'][j % len(upper['polygon'])] for j in (i, i+1)) for i in courses]
    assert all(a > b for a, b in zip(tops, tops[1:]))

    def disjoint(a, b):
        assert not any(inside(a, p) for p in b)
        assert not any(inside(b, p) for p in a)
        assert not any(intersects(p, a[(i+1) % len(a)], q, b[(j+1) % len(b)])
                       for i, p in enumerate(a) for j, q in enumerate(b))

    old = flatten(before)
    for pad in pads:
        for existing in old['site']['terraces']:
            disjoint(pad['polygon'], existing['polygon'])
        for building in old['buildings']:
            # Demo buildings have zero rotation; their outlines are building-local.
            assert building.get('rotation', 0) == 0
            poly = [[p[k] + building['position'][k] for k in (0, 1)]
                    for p in building['levels'][0]['outline']]
            disjoint(pad['polygon'], poly)
            for porch in building.get('porches', []):
                disjoint(pad['polygon'], [[p[k] + building['position'][k] for k in (0, 1)] for p in porch['polygon']])
    pool = site['pool']
    assert pool['id'].startswith('demo-ref-')
    assert all(inside(patio['polygon'], p) for p in pool['polygon'])
    assert next(h for h in site['hardscape'] if h['id'] == 'demo-ref-patio')['polygon'] == patio['polygon']

    shots = ('twin-reference-slope', 'twin-reference-slope-overview')
    with tempfile.TemporaryDirectory() as output, patch.object(capture, '_capture_staged') as worker:
        capture.capture(output, ['twin-overview', *shots])
        assert [c.args[1] for c in worker.call_args_list] == [['twin-overview'], *[[s] for s in shots]]
    with patch.object(capture, '_capture_reference_slope') as render:
        capture._capture_twin_daylight(Mock(), list(shots), Mock(), Mock(), Path('.'), demo_seed.demo_morning())
        assert [c.args[-1] for c in render.call_args_list] == list(shots)
    stages = []
    for shot in shots:
        assert shot in capture.OPT_IN_SHOTS and shot in capture.ALL_SHOTS
        assert shot in capture.SURFACE_LABELS and shot not in capture.SHOTS
        page, save, goto = Mock(), Mock(), Mock()
        with patch.object(capture, '_shot_stage', return_value=nullcontext()):
            capture._capture_reference_slope(page, save, goto, shot)
        goto.assert_called_once_with(page, shot, 'house/twin?tier=high&test=1&panel=true&kiosk=true')
        save.assert_called_once_with(page, shot, True)
        stages.append(page.evaluate.call_args.args)

    driver = PRELUDE + r'''
const THREE=await import(three);
const {groundAt,poolDatum,inPolygon}=await import(file('static/twin/twin_ground.js'));
const {padEdgeAt}=await import(file('static/twin/pad_surface.js'));
const {wallTopAt}=await import(file('static/twin/twin_retaining_wall.js'));
const {buildPadEdge}=await import(file('static/twin/pad_edge_geometry.js'));
const p=input.plan, upper=p.site.terraces.find(p=>p.id==='demo-ref-upper-lawn');
const withoutMarks={...p,site:{...p.site,grade_marks:[]}};
const courses=upper.edges.flatMap((e,i)=>e.wall?.top==='stepped'?[i]:[]);
let last=Infinity;
for(const i of courses){
 const top=wallTopAt(p,upper,i,.5);
 assert.ok(top<last);last=top;
 assert.ok(Math.abs(top-input.wallTops[courses.indexOf(i)])<1e-9,'marked wall top agrees with Python surface');
 assert.ok(wallTopAt(withoutMarks,upper,i,.5)+2/12>=Math.max(padEdgeAt(upper,i,0).height,padEdgeAt(upper,i,1).height),
  'unmarked wall still reaches the pad corners');
}
assert.ok(groundAt(p,-15,44)<groundAt(p,-15,19)-.95,'one-foot fall over 25 feet away from house');
assert.ok(groundAt(p,5,42)<groundAt(p,45,42),'walkout on viewer right is lower');
assert.ok(Math.abs(poolDatum(withoutMarks,p.site.pool)-(3-.12))<1e-9,'unmarked pool sits on raised patio');
// The broad lower-lawn line now also blends the patio at the pool corner:
// y=30 is 14 ft from the line, whose blend is 25 ft and height varies in x.
const weight=(11/25)**2*(3-2*11/25),lineHeight=-1+(52+23)/93*.5;
assert.ok(Math.abs(poolDatum(p,p.site.pool)-(3+weight*(lineHeight-3)-.12))<1e-9,
 'pool follows the marked patio surface');
// Run the actual cap and stair builders too: cap tops are flat; record the
// achievable flight count instead of assuming a three-foot patio has 4 risers.
for(const i of courses){
 const capHeights=[];
 buildPadEdge(p,upper,i,(geometry,part)=>{
  if(part==='cap'){geometry.computeBoundingBox();capHeights.push(geometry.boundingBox.max.y);}
  geometry.dispose();
 });
 assert.ok(capHeights.length);assert.ok(Math.max(...capHeights)-Math.min(...capHeights)<1e-5);
 assert.ok(Math.abs(capHeights[0]-wallTopAt(p,upper,i,.5)-2/12)<1e-5);
}
const patio=p.site.terraces.find(p=>p.id==='demo-ref-patio-pad'),stairIndex=patio.edges.findIndex(e=>e.stair);
const parts=[];buildPadEdge(p,patio,stairIndex,(geometry,part)=>{parts.push(part);geometry.dispose();});
assert.ok(parts.filter(p=>p==='tread').length>=5);assert.ok(!parts.includes('rail'));
console.log('reference stair tread levels including patio top: '+parts.filter(p=>p==='tread').length);

for(const [stage,config] of input.stages){
 let pose,clock,time,view,cancelled=false;
 document.getElementById=()=>null;
 window.__twinEditor={terrain:{cancel(){cancelled=true;}}};
 window.__twin={controls:{},setView(v){view=v;},setTime(v){time=v;},setClock(v){clock=v;},setCameraState(v){pose=v;},render(){}};
 new Function('return ('+stage+')')()(config);
 assert.ok(cancelled);assert.equal(view,'ext');assert.equal(time,'now');assert.equal(clock,input.clock);
 const camera=new THREE.PerspectiveCamera(38,1600/900,.1,1000);
 camera.position.fromArray(pose.position);camera.lookAt(new THREE.Vector3(...pose.target));camera.updateMatrixWorld(true);
 for(const pad of p.site.terraces.filter(p=>p.id.startsWith('demo-ref-')))for(const [i,[x,y]] of pad.polygon.entries()){
  const h=pad.height+(pad.rise_ft?.[i]||0)+.3;
  const q=new THREE.Vector3(x*.3048,h*.3048,-y*.3048).project(camera);
  assert.ok(Math.abs(q.x)<.98&&Math.abs(q.y)<.98&&q.z>-1&&q.z<1,'scene fits '+[x,y]+' '+q.toArray());
 }
}
const low=input.stages[0][1].pose, houseCamera=new THREE.PerspectiveCamera(38,1600/900,.1,1000);
houseCamera.position.fromArray(low.position);houseCamera.lookAt(new THREE.Vector3(...low.target));houseCamera.updateMatrixWorld(true);
const houseEave=new THREE.Vector3(32*.3048,10*.3048,-22*.3048).project(houseCamera);
assert.ok(Math.abs(houseEave.x)<.98&&Math.abs(houseEave.y)<.98,'house background fits the low view');
const eye=low.position, stand=[eye[0]/.3048,-eye[2]/.3048];
// The low view stands back on the lower lawn, which keeps falling toward it.
assert.ok(inPolygon(p.site.lot,...stand),'low view stands on the lot');
assert.ok(groundAt(p,...stand)<groundAt(p,stand[0],35)-.5,'lower lawn falls toward the low view');
assert.ok(Math.abs(eye[1]/.3048-groundAt(p,...stand)-5)<.02,'five-foot eye above local lawn: ground '+groundAt(p,...stand));
console.log('reference ground, descending wall tops, raised pool and computed cameras pass');
'''
    code, output = run_node(driver, dict(root=ROOT.as_posix(), plan=plan, stages=stages, clock=capture.REFERENCE_SLOPE_CLOCK,
                                       wallTops=[wall_top(site['terraces'], upper, i, .5, site['grade_marks']) for i in courses]))
    assert code == 0, output
    print(output)
    print('reference seed: real validators, idempotence, separation and shot registration pass')


if __name__ == '__main__':
    run()
