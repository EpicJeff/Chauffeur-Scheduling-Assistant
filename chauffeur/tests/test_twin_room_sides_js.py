"""Room-side gestures through the real handles, drag and local preview modules."""
import os
from pathlib import Path
import sys

os.environ.pop('HA_BASE_URL', None)
sys.path.insert(0, str(Path(__file__).resolve().parent))
from twin_live_node_rig import run

DRIVER = r"""
const {createHandles} = await import(file('static/twin/editor/handles.js'));
const {createDrag} = await import(file('static/twin/editor/drag.js'));
const {moveGesture, movePreview, LocalMissing} = await import(file('static/twin/editor/local_ops.js'));
const {roomSide} = await import(file('static/twin/porch_stairs.js'));
let passed = 0;
const ok = text => { passed++; console.log('  ok ' + text); };
const near = (a,b) => assert.ok(Math.abs(a-b)<1e-7, `${a} != ${b}`);
const nearPoint = (a,b) => a.forEach((v,i)=>near(v,b[i]));
function fixture(porch = false, tee = false) {
  const polygon = [[0,0],[12,0],[12,8],[0,8]];
  const joints = polygon.map((at,i)=>({id:'j'+i,at:[...at],level:'L1'}));
  if (tee) joints.push({id:'tee',at:[6,0],level:'L1'},
    {id:'unrelated',at:[3,0],level:'L1'}, {id:'off',at:[6,.01],level:'L1'},
    {id:'beyond',at:[13,0],level:'L1'});
  const room = {id:'r',level:'L1',kind:porch?'porch':'room',state:'settled',polygon,
    joints:tee?['j0','tee','j1','j2','j3','off','beyond']:['j0','j1','j2','j3']};
  const walls = polygon.map((from,i)=>({id:'w'+i,level:'L1',from:[...from],
    to:[...polygon[(i+1)%4]], joints:['j'+i,'j'+((i+1)%4)],
    kind:porch && i!==2?'separator':'solid',state:'settled'}));
  const b = {id:'b',position:[0,0],rotation:0,base:0,levels:[{id:'L1',elevation:0}],
    joints,rooms:[room],walls,openings:[],anchors:[],items:[],roofs:[]};
  if (porch) b.porches=[{id:'r',polygon:structuredClone(polygon),level:'L1',
    columns:[{at:[0,0],size:.5},{at:[6,0],size:.5},{at:[12,0],size:.5},{at:[6,8],size:.5}]}];
  return {buildings:[b]};
}
function editor(plan, {refuse = false} = {}) {
  const b=plan.buildings[0], canvas=document.createElement('canvas'), host=document.createElement('main');
  host.append(canvas); document.body.append(host);
  const camera=new THREE.PerspectiveCamera(38,1.4,.1,1000);
  camera.up.set(0,0,-1); camera.position.set(6*.3048,30,-4*.3048);
  camera.lookAt(6*.3048,0,-4*.3048); camera.updateMatrixWorld(true);
  const world = p => {const a=b.rotation*Math.PI/180; return new THREE.Vector3(
    (Math.cos(a)*p[0]-Math.sin(a)*p[1])* .3048,p[2]*.3048,
    -(Math.sin(a)*p[0]+Math.cos(a)*p[1])*.3048);};
  const event = p => {const v=world(p).project(camera);return {clientX:(v.x+1)*700,clientY:(1-v.y)*500};};
  const ops=[], rebuilds=[]; let selected={kind:'room',building:'b',id:'r',room:'r',level:'L1'}, handles;
  const view={camera,renderer3:{domElement:canvas},controls:new THREE.EventDispatcher(),
    groups:{levels:{}},pick:()=>null,
    screenOfFloor(x,y) {const e=event([x,y,0]); return [e.clientX,e.clientY];},
    floorAt(x,y,key,offset=0) {
      const ray=new THREE.Raycaster();ray.setFromCamera(new THREE.Vector2(x/700-1,1-y/500),camera);
      const p=ray.ray.intersectPlane(new THREE.Plane(new THREE.Vector3(0,1,0),-offset*.3048),new THREE.Vector3());
      if(!p)return null; const a=-b.rotation*Math.PI/180,px=p.x/.3048,py=-p.z/.3048;
      return [Math.cos(a)*px-Math.sin(a)*py,Math.sin(a)*px+Math.cos(a)*py];
    },
    rebuildLevel(bid,level,p,touched) {rebuilds.push({p,touched});}
  };
  const drag=createDrag({view,model:()=>plan,onPreview:p=>handles?.show(p),onCommit:async op=>{
    ops.push(op);if(refuse)throw Error('save failed');
  }});
  const abort=new AbortController();
  handles=createHandles({view,getPlan:()=>plan,getSelection:()=>selected,canEdit:()=>true,
    drag,onCommit:async op=>ops.push(op),signal:abort.signal});
  return {b,host,handles,drag,ops,rebuilds,view,event,world,selection:()=>selected,
    select(value){selected=value;},
    cleanup(){abort.abort();host.remove();}};
}
const selection={kind:'side',building:'b',id:'r',room:'r',edge:0};
{
  const t=editor(fixture());
  const sides=t.handles.handles().filter(h=>h.kind==='room_side');
  assert.equal(sides.length,4);
  assert.deepEqual(sides.map(h=>h.at),[[6,0,0],[12,4,0],[6,8,0],[0,4,0]]);
  assert.deepEqual(sides.map(h=>h.edge),[0,1,2,3]);
  assert.equal(t.handles.hit(t.event([0,0,0])).kind,'joint');
  t.cleanup();ok('four side middles carry edge indices; corners retain hit priority');
}
{
  const t=editor(fixture(true));
  assert.deepEqual(t.handles.handles().filter(h=>h.kind==='room_side').map(h=>h.edge),[0,1,3]);
  for(const state of ['ghost','proposal']) {
    t.b.rooms[0].state=state;
    assert.equal(t.handles.handles().filter(h=>h.kind==='room_side').length,0);
  }
  t.cleanup();ok('porch house side, ghost and proposal have no side handles');
}
{
  const t=editor(fixture());
  t.select({kind:'wall',building:'b',id:'w0',room:'r',level:'L1'});
  assert.equal(t.handles.handles().filter(h=>h.kind==='room_side').length,0);
  const hit=t.handles.hit(t.event([6,0,0]));
  assert.equal(hit.kind,'wall');assert.equal(hit.id,'w0');
  t.cleanup();ok('focused room wall keeps its midpoint handle without side bars');
}
{
  const t=editor(fixture(true));
  const id='post:r:1';
  t.select({kind:'porch_post',building:'b',id,room:'r',level:'L1'});
  assert.equal(t.handles.handles().filter(h=>h.kind==='room_side').length,0);
  const hit=t.handles.hit(t.event([6,0,0]));
  assert.equal(hit.kind,'porch_post');assert.equal(hit.id,id);
  t.cleanup();ok('focused porch mid-side post keeps its own handle hit');
}
{
  for(const joints of [undefined,[]]) {
    const p=fixture();p.buildings[0].rooms[0].joints=joints;
    const t=editor(p);
    assert.equal(t.handles.handles().filter(h=>h.kind==='room_side').length,0);
    assert.throws(()=>moveGesture(p,selection),LocalMissing);
    assert.equal(t.drag.begin(selection,[6,0]),false);
    t.cleanup();
  }
  for(const mutate of [b=>{delete b.joints;},b=>{b.joints=[];},
    b=>{b.rooms[0].joints=['stale'];},b=>{b.rooms[0].joints=['j2','j3'];}]) {
    const p=fixture();mutate(p.buildings[0]);
    assert.throws(()=>moveGesture(p,selection),LocalMissing);
  }
  ok('missing room joints hide side bars; missing/stale/off-side joints reject side gestures');
}
{
  const p=fixture(false,true), g=moveGesture(p,selection);
  assert.deepEqual([...g.moved].sort(),['j0','j1','tee']);
  assert.deepEqual(g.normal,[0,-1]);
  assert.deepEqual(moveGesture(p,{kind:'side',building:'b',room:'r',edge:0}).moved,g.moved);
  assert.deepEqual(g.touched.rooms,['r']);assert.deepEqual(g.touched.walls.sort(),['w0','w1','w3']);
  assert.throws(()=>moveGesture(p,{...selection,edge:99}),LocalMissing);
  ok('side gesture includes its T-joint, excludes unrelated/off-segment joints and faces outward');
}
{
  const t=editor(fixture());assert.ok(t.drag.begin(selection,[6,0]));
  t.drag.update([10,0],{free:true});nearPoint(t.rebuilds.at(-1).p.buildings[0].joints[0].at,[0,0]);
  t.drag.update([10,-3],{free:true});near(t.drag.value(),3);
  nearPoint(t.rebuilds.at(-1).p.buildings[0].joints[0].at,[0,-3]);
  assert.equal(t.ops.length,0);await t.drag.finish();
  assert.deepEqual(t.ops,[{op:'move_joints',building:'b',joints:[{joint:'j0',to:[0,-3]},{joint:'j1',to:[12,-3]}]}]);
  assert.equal(t.selection().id,'r');t.cleanup();ok('parallel drag is zero; perpendicular drag posts exactly one move_joints');
}
{
  const p=fixture(true), g=moveGesture(p,selection), moved=movePreview(p,g,[0,-3]);
  assert.deepEqual(moved.buildings[0].porches[0].columns.map(c=>c.at),[[0,-3],[6,-3],[12,-3],[6,8]]);
  assert.deepEqual(p.buildings[0].porches[0].columns[0].at,[0,0]);
  ok('porch side preview carries corner and mid-side posts without mutating source');
}
{
  const t=editor(fixture()), start=t.event([6,0,0]);
  const begin=t.drag.begin;let dragSelection;
  t.drag.begin=(s,p)=>{dragSelection=s;return begin(s,p);};
  assert.ok(t.handles.begin(start));await t.handles.finish(false,true);assert.equal(t.ops.length,0);
  assert.equal(dragSelection.level,'L1');
  assert.ok(t.handles.begin(start));t.handles.update(t.event([9,0,0]),{free:true});
  await t.handles.finish();assert.equal(t.ops.length,0);assert.equal(t.selection().kind,'room');
  assert.ok(t.handles.begin(start));await t.handles.commit(.0005);assert.equal(t.ops.length,0);
  assert.ok(t.handles.begin(start));t.handles.update(t.event([6,-3,0]),{free:true});await t.handles.finish();
  assert.equal(t.ops.length,1);nearPoint(t.ops[0].joints[0].to,[0,-3]);
  assert.equal(t.selection().id,'r');t.cleanup();ok('handle floor projection routes side drag; still click and parallel release post nothing');
}
{
  const t=editor(fixture()), start=t.event([6,0,0]);
  assert.ok(t.handles.begin(start));
  assert.equal(t.handles.key({key:'3'}),'typing');assert.equal(t.handles.key({key:'Enter'}),'commit');
  await t.handles.commit(t.handles.typedValue());nearPoint(t.ops[0].joints[0].to,[0,-3]);
  assert.ok(t.handles.begin(start));await t.handles.commit(-2);nearPoint(t.ops[1].joints[0].to,[0,2]);
  t.cleanup();ok('typed positive and negative distances use outward normal even before pointer motion');
}
{
  const p=fixture(true);p.buildings[0].rooms[0].floor_offset_ft=1.5;
  const t=editor(p), start=t.event([6,0,1.5]);
  assert.ok(t.handles.begin(start));t.handles.update(t.event([6,-3,1.5]),{free:true});
  await t.handles.finish();nearPoint(t.ops[0].joints[0].to,[0,-3]);
  t.cleanup();ok('raised porch side uses its floor offset for pointer projection');
}
{
  const p=fixture(), t=editor(p,{refuse:true}), start=t.event([6,0,0]);
  assert.ok(t.handles.begin(start));t.handles.update(t.event([6,-3,0]),{free:true});
  await t.handles.finish(true);assert.equal(t.ops.length,0);assert.equal(t.rebuilds.at(-1).p,p);
  assert.ok(t.handles.begin(start));t.handles.update(t.event([6,-3,0]),{free:true});
  await assert.rejects(t.handles.finish(),/save failed/);
  assert.equal(t.ops.length,1);assert.equal(t.rebuilds.at(-1).p,p);assert.equal(t.selection().id,'r');
  t.cleanup();ok('cancel and failed save restore geometry and keep room selection');
}
{
  const p=fixture();p.buildings[0].rotation=25;
  const t=editor(p);t.handles.refresh();
  const nodes=t.host.querySelectorAll('.editor-handle-room_side');assert.equal(nodes.length,4);
  nodes.forEach((node,i)=>{
    const side=roomSide(t.b.rooms[0],i),a=t.event([...side.a,0]),b=t.event([...side.b,0]);
    const expected=Math.atan2(b.clientY-a.clientY,b.clientX-a.clientX);
    near(parseFloat(node.style.transform.match(/rotate\((.*)rad\)/)[1]),expected);
  });
  t.cleanup();ok('bar rotation follows projected endpoints for rotated buildings');
}
{
  const p=fixture(), b=p.buildings[0];b.rotation=25;
  const stretch=point=>{point[0]=(point[0]-6)*30+6;};
  b.rooms[0].polygon.forEach(stretch);b.joints.forEach(j=>stretch(j.at));
  b.walls.forEach(w=>{stretch(w.from);stretch(w.to);});
  const t=editor(p);
  t.handles.refresh();
  const visible=t.host.querySelectorAll('.editor-handle-room_side');assert.equal(visible.length,2);
  visible.forEach(node=>near(Math.sin(parseFloat(node.style.transform.match(/rotate\((.*)rad\)/)[1])+25*Math.PI/180),0));
  t.cleanup();ok('side bar keeps its angle when its endpoints extend outside the viewport');
}
{
  const p=fixture(), b=p.buildings[0];b.rotation=25;
  const stretch=point=>{point[0]=(point[0]-6)*30+6;};
  b.rooms[0].polygon.forEach(stretch);b.joints.forEach(j=>stretch(j.at));
  b.walls.forEach(w=>{stretch(w.from);stretch(w.to);});
  const t=editor(p), side=roomSide(b.rooms[0],0), middle=t.world([...side.middle,0]);
  t.view.camera.position.copy(middle).add(new THREE.Vector3(0,3,4));
  t.view.camera.lookAt(middle);t.view.camera.far=10;
  t.view.camera.updateProjectionMatrix();t.view.camera.updateMatrixWorld(true);
  const depth=point=>t.world([...point,0]).project(t.view.camera).z;
  assert.ok(Math.abs(depth(side.a))>1 || Math.abs(depth(side.b))>1);
  assert.ok(Math.abs(depth(side.middle))<1);
  const a=t.event([...side.middle.map((v,i)=>v-side.axis[i]*.5),0]);
  const c=t.event([...side.middle.map((v,i)=>v+side.axis[i]*.5),0]);
  const expected=Math.atan2(c.clientY-a.clientY,c.clientX-a.clientX);
  assert.ok(Math.abs(expected)>.1,'Fallback must distinguish an angled bar from zero radians');
  t.handles.refresh();
  const node=t.host.querySelectorAll('.editor-handle-room_side').find(n=>{
    const e=t.event([...side.middle,0]);
    return Math.hypot(parseFloat(n.style.left)-e.clientX,parseFloat(n.style.top)-e.clientY)<1e-7;
  });
  assert.ok(node,'The side midpoint remains visible');
  near(parseFloat(node.style.transform.match(/rotate\((.*)rad\)/)[1]),expected);
  t.cleanup();ok('depth-clipped endpoints use nearby midpoint projections for bar angle');
}
assert.deepEqual(domErrors,[]);console.log(`${passed}/${passed} passed`);
"""

if __name__ == '__main__':
    sys.exit(run(DRIVER, prefix='chauffeur_room_sides_'))
