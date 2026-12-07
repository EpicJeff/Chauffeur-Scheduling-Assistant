"""Porch corner gestures through the real handles and local preview module."""
import os
from pathlib import Path
import sys

os.environ.pop('HA_BASE_URL', None)
sys.path.insert(0, str(Path(__file__).resolve().parent))
from twin_live_node_rig import run

DRIVER = r"""
const {createHandles} = await import(file('static/twin/editor/handles.js'));
const {createDrag} = await import(file('static/twin/editor/drag.js'));
let passed = 0;
const ok = text => { passed++; console.log('  ok ' + text); };
const near = (a,b) => assert.ok(Math.abs(a-b)<1e-7, `${a} != ${b}`);
const nearPoint = (a,b) => a.forEach((v,i)=>near(v,b[i]));
function fixture(porch = false) {
  const polygon = [[0,0],[12,0],[12,8],[0,8]];
  const joints = polygon.map((at,i)=>({id:'j'+i,at:[...at],level:'L1'}));
  const room = {id:'r',level:'L1',kind:porch?'porch':'room',state:'settled',polygon,
    joints:['j0','j1','j2','j3']};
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
  const ops=[], rebuilds=[], locals=[]; let selected={kind:'room',building:'b',id:'r',room:'r',level:'L1'}, handles;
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
    drag,onCommit:async (op,options)=>{ops.push(op);locals.push(options?.local);if(refuse)throw Error('Move or narrow the stairs first');},signal:abort.signal});
  return {b,host,handles,drag,ops,locals,rebuilds,view,event,world,selection:()=>selected,
    select(value){selected=value;},
    cleanup(){abort.abort();host.remove();}};
}

const inserts = t => t.handles.handles().filter(h=>h.kind==='porch_insert');
{
 for(const [covered,expected] of [[[[0,8]],[10,0,0]],[[[4,8]],[2,0,0]],[[[3,7]],[9.5,0,0]],[[[0,2]],[6,0,0]]]){
  const p=fixture(true),b=p.buildings[0];
  b.walls.push(...covered.map(([a,z],i)=>({id:'cover'+i,level:'L1',kind:'solid',from:[a,0],to:[z,0],state:'settled'})));
  const t=editor(p),handle=t.handles.handles().find(h=>h.kind==='room_side'&&h.edge===0);
  assert.ok(handle,'partly covered side keeps its handle');assert.deepEqual(handle.at,expected);
  t.cleanup();
 }
 ok('partly covered side handle keeps an open middle or uses the longest open span');
}
{
  const p=fixture(true),b=p.buildings[0],polygon=[[0,0],[12,0],[12,4],[20,4],[20,12],[0,12]];
  b.rooms[0].polygon=polygon;b.rooms[0].joints=polygon.map((_,i)=>'c'+i);
  b.joints=polygon.map((at,i)=>({id:'c'+i,level:'L1',at}));
  b.walls=polygon.map((from,i)=>({id:'cw'+i,level:'L1',from,to:polygon[(i+1)%polygon.length],
    joints:['c'+i,'c'+((i+1)%polygon.length)],kind:i<3?'solid':'separator',state:'settled',exterior:i<3}));
  b.porches[0].polygon=polygon;
  const t=editor(p);
  assert.deepEqual(t.handles.handles().filter(h=>h.kind==='room_side').map(h=>h.edge),[3,4,5]);
  assert.deepEqual(inserts(t).map(h=>h.edge),[3,3,4,4,5,5]);
  t.cleanup();ok('clipped L house contacts have no side bars or insertion handles on any house edge');
}
{
  const t=editor(fixture(true));
  assert.deepEqual(inserts(t).map(h=>h.at),[[3,0,0],[9,0,0],[12,2,0],[12,6,0],[0,6,0],[0,2,0]]);
  assert.deepEqual(inserts(t).map(h=>h.wall),['w0','w0','w1','w1','w3','w3']);
  assert.deepEqual(inserts(t).map(h=>h.along),[3,9,2,6,2,6]);
  assert.equal(t.host.querySelectorAll('.editor-handle-porch_insert').length,6);
  assert.ok(t.host.querySelectorAll('.editor-handle-porch_insert').every(n=>n.textContent==='+'));
  assert.equal(t.handles.hit(t.event([0,0,0])).kind,'joint');
  assert.equal(t.handles.hit(t.event([6,0,0])).kind,'room_side');
  for(const state of ['ghost','proposal']) {
    t.b.rooms[0].state=state;assert.equal(inserts(t).length,0);
  }
  t.b.rooms[0].state='settled';t.b.porches[0].state='proposal';assert.equal(inserts(t).length,0);
  t.cleanup();ok('two quarter-point pluses per open side; house/ghost/proposal excluded; corners and bars keep their hits');
}
{
  const p=fixture(true),b=p.buildings[0];
  for(const point of [...b.rooms[0].polygon,...b.joints.map(j=>j.at),...b.walls.flatMap(w=>[w.from,w.to])]) point[0]/=4;
  const t=editor(p);assert.deepEqual(inserts(t).map(h=>h.wall),['w1','w1','w3','w3']);
  t.cleanup();const ordinary=editor(fixture());assert.equal(inserts(ordinary).length,0);ordinary.cleanup();
  ok('sides under four feet and ordinary rooms have no insertion handles');
}
{
  const p=fixture(true),b=p.buildings[0],w=b.walls[0];
  [w.joints[0],w.joints[1]]=[w.joints[1],w.joints[0]];[w.from,w.to]=[w.to,w.from];
  const t=editor(p),h=inserts(t)[0],start=t.event(h.at);
  assert.equal(h.along,9);assert.ok(t.handles.begin(start));
  await t.handles.finish(true,true); // scene_tools marks an unmoved pointer as cancelled + clicked
  assert.deepEqual(t.ops,[{op:'split_wall',building:'b',wall:'w0',at:9}]);
  assert.equal(t.selection().kind,'room');assert.equal(t.selection().id,'r');
  t.cleanup();ok('tap posts one split measured from the wall first joint, including reversed walls; selection kept');
}
{
  const t=editor(fixture(true)),h=inserts(t)[0];assert.ok(t.handles.begin(t.event(h.at)));
  t.handles.update(t.event([3,-4,0]));
  const preview=t.rebuilds.at(-1).p;
  assert.equal(preview.buildings[0].rooms[0].polygon.length,5);
  nearPoint(preview.buildings[0].rooms[0].polygon[1],[3,-4]);assert.equal(t.b.rooms[0].polygon.length,4);
  await t.handles.finish();
  assert.equal(t.ops.length,1);assert.deepEqual(t.ops[0],{op:'split_wall',building:'b',wall:'w0',at:3,to:[3,-4]});
  assert.equal(t.locals[0].buildings[0].rooms[0].polygon.length,5);
  assert.equal(t.selection().id,'r');t.cleanup();ok('drag previews local split and sends one split with to, keeping porch selected');
}
{
  const t=editor(fixture(true)),h=inserts(t)[0];assert.ok(t.handles.begin(t.event(h.at)));
  t.handles.update(t.event([3.127,-4.127,0]),{free:true});await t.handles.finish();
  nearPoint(t.ops[0].to,[3.127,-4.127]);t.cleanup();
  const snapped=editor(fixture(true)),s=inserts(snapped)[0];snapped.handles.begin(snapped.event(s.at));
  snapped.handles.update(snapped.event([3.127,-4.127,0]));await snapped.handles.finish();
  nearPoint(snapped.ops[0].to,[3+2/12,-4-2/12]);snapped.cleanup();ok('joint grid snapping and Shift free movement');
}
{
  const p=fixture(true);p.buildings[0].rotation=25;p.buildings[0].rooms[0].floor_offset_ft=1.5;
  const t=editor(p),h=inserts(t)[0];t.handles.begin(t.event(h.at));
  t.handles.update(t.event([3,-2,1.5]),{free:true});
  assert.equal(t.handles.key({key:'4'}),'typing');assert.equal(t.handles.key({key:'Enter'}),'commit');
  await t.handles.commit(t.handles.typedValue());nearPoint(t.ops[0].to,[3,-4]);
  t.cleanup();ok('typed distance follows drag direction on a rotated, raised porch');
}
{
  const t=editor(fixture(true)),h=inserts(t)[0];t.handles.begin(t.event(h.at));
  t.handles.update(t.event([3,-4,0]),{free:true});await t.handles.finish(true);
  assert.equal(t.ops.length,0);assert.equal(t.rebuilds.at(-1).p.buildings[0].rooms[0].polygon.length,4);
  t.cleanup();ok('Escape restores original geometry and sends no operation');
}
{
  const t=editor(fixture(true));const corner=t.handles.handles().find(h=>h.kind==='joint'&&h.id==='j1');
  assert.ok(t.handles.begin({...t.event(corner.at),altKey:true}));await t.handles.finish(true,true);
  assert.deepEqual(t.ops,[{op:'delete',building:'b',id:'j1'}]);
  assert.equal(t.selection().kind,'room');assert.equal(t.selection().id,'r');t.cleanup();
  ok('Alt-click porch joint sends one delete and keeps selection');
}
{
  const t=editor(fixture(true),{refuse:true}),h=inserts(t)[0];
  t.handles.begin(t.event(h.at));t.handles.update(t.event([3,-4,0]));
  await assert.rejects(t.handles.finish(),/Move or narrow the stairs first/);
  assert.equal(t.rebuilds.at(-1).p.buildings[0].rooms[0].polygon.length,4);
  const corner=t.handles.handles().find(h=>h.kind==='joint'&&h.id==='j0');
  t.handles.begin({...t.event(corner.at),altKey:true});
  await assert.rejects(t.handles.finish(false,true),/Move or narrow the stairs first/);
  assert.equal(t.b.rooms[0].polygon.length,4);assert.equal(t.selection().id,'r');
  t.cleanup();ok('refusals propagate to existing notice handler and restore geometry');
}
assert.deepEqual(domErrors,[]);console.log(`${passed}/${passed} passed`);
"""

# The real canvas router owns the 3 px threshold and defers Alt-click until
# release, leaving Alt-drag available to the camera. Exercise that entry point.
from test_twin_porch_posts_editor_js import DRIVER as POSTS_DRIVER
INTEGRATION_DRIVER = POSTS_DRIVER.split('// ---------------------------------------------------------------------------\n// 1.')[0] + r"""
await test('canvas tap, drag, Alt-click, Alt-orbit and refusal keep the porch selected',async()=>{
  const p=makePatioPlan(),bid=p.buildings[0].id,h=await mountRealEditor(p);
  try {
    h.view.setPlanCamera(`${bid}:L1`);h.view.setView(`${bid}:L1`);
    h.view.editorCamera={dispose(){}};
    h.tools.select({pieceId:'patio',buildingId:bid});
    const selected=()=>assert.equal(h.tools.selected().pieceId,'patio');
    const pixel=handle=>h.view.screenOfFloor(...handle.at.slice(0,2),`${bid}:L1`,handle.at[2]);
    let plus=h.tools.handles().find(x=>x.kind==='porch_insert'&&x.edge===0);
    assert.ok(plus);const xy=pixel(plus);
    h.pointer('pointerdown',...xy);h.pointer('pointermove',xy[0]+1,xy[1]+1);h.pointer('pointerup',xy[0]+1,xy[1]+1);
    await flush();
    assert.deepEqual(h.ops,[{op:'split_wall',building:bid,wall:plus.wall,at:plus.along}]);selected();
    assert.equal(h.getPlan().buildings[0].rooms[0].polygon.length,5);
    await h.setPlan(p);h.tools.refresh();h.ops.length=0;
    plus=h.tools.handles().find(x=>x.kind==='porch_insert'&&x.edge===0);
    const start=pixel(plus),end=h.view.screenOfFloor(plus.at[0],plus.at[1]-4,`${bid}:L1`,plus.at[2]);
    h.pointer('pointerdown',...start);h.pointer('pointermove',...end);h.pointer('pointerup',...end);
    await flush();assert.equal(h.ops.length,1);assert.equal(h.ops[0].op,'split_wall');
    near(h.ops[0].to[0],plus.at[0]);near(h.ops[0].to[1],plus.at[1]-4);selected();
    const joint=h.tools.handles().find(x=>x.kind==='joint'&&Math.abs(x.at[1]-(plus.at[1]-4))<1e-5);
    assert.ok(joint);const at=pixel(joint),outline=structuredClone(h.getPlan().buildings[0].rooms[0].polygon);
    h.pointer('pointerdown',...at,{altKey:true});h.pointer('pointermove',at[0]+8,at[1]+8,{altKey:true});
    h.pointer('pointerup',at[0]+8,at[1]+8,{altKey:true});await flush();
    assert.equal(h.ops.length,1,'Alt-drag is camera-only');selected();
    h.setOnOp(async()=>{throw Error('Move or narrow the stairs first');});
    h.clickCanvas(...at,{altKey:true});await flush();
    assert.deepEqual(h.ops.at(-1),{op:'delete',building:bid,id:joint.id});
    assert.deepEqual(h.getPlan().buildings[0].rooms[0].polygon,outline);
    assert.ok(h.alerts.some(s=>s.includes('Move or narrow the stairs first')));selected();
    h.tools.select({kind:'porch_side',pieceId:'patio',buildingId:bid,porch:'patio',edge:0});
    const status=document.getElementById('piece-card').querySelector('[role="status"]');assert.ok(status);status.remove();
    const count=h.ops.length;fire(document.body,'keydown',{key:'Delete'});await flush();
    assert.equal(h.ops.length,count,'side delete with missing status is harmless');
  } finally {h.dispose();}
});
await test('room and side cards show the corner hint exactly where plus handles exist',async()=>{
  let editable=true;
  const p=makePatioPlan(),bid=p.buildings[0].id;
  p.buildings[0].walls[2].kind='solid';
  const h=await mountRealEditor(p,{canEditFn:()=>editable});
  const hint='Tap + to add a corner. Alt-click a corner to remove it.';
  const check=(side,expected)=>{
    h.tools.select(side===null?{pieceId:'patio',buildingId:bid}
      :{kind:'porch_side',pieceId:'patio',buildingId:bid,porch:'patio',edge:side});
    assert.equal(textOf(document.getElementById('piece-card')).includes(hint),expected,`hint for side ${side}`);
  };
  try {
    check(null,true);check(0,true);check(2,false);
    editable=false;h.tools.refresh();check(null,false);check(0,false);
    editable=true;
    for(const variant of ['short','missing-wall','house','ghost','proposal']) {
      const next=makePatioPlan(),b=next.buildings[0];
      if(variant==='short') {
        for(const r of b.rooms) r.polygon=r.polygon.map(p=>p.map(v=>v/8));
        for(const j of b.joints) j.at=j.at.map(v=>v/8);
        for(const w of b.walls) {w.from=w.from.map(v=>v/8);w.to=w.to.map(v=>v/8);}
      } else if(variant==='missing-wall') for(const w of b.walls)delete w.joints;
      else if(variant==='house') for(const w of b.walls)w.kind='solid';
      else b.porches[0].state=variant;
      await h.setPlan(next);h.tools.refresh();check(null,false);check(0,false);
    }
  } finally {h.dispose();}
});
finish();
"""

if __name__ == '__main__':
    code = run(DRIVER, prefix='chauffeur_porch_corners_')
    if code:
        sys.exit(code)
    import json
    from twin_editor_dom import run_node
    from test_twin_awning_materials import patio
    from services import twin_model_bridge as bridge
    root = Path(__file__).resolve().parents[1]
    kit = json.loads((root / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    code, output = run_node(INTEGRATION_DRIVER, {'root': root.as_posix(), 'patioPlan': bridge.flatten(patio()),
                                               'household': {}, 'kit': kit}, timeout=180)
    print(output)
    sys.exit(code or 0)
