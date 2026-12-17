"""Opening recuts use cold geometry, preserve neighbours and settle imported models."""
from pathlib import Path
import sys
from twin_editor_dom import run_node
from twin_test_pool import PRIORITY
from test_twin_scene_parity_js import PREFIX

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRIORITY + PREFIX + r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js');
window.location={href:'http://test/house/twin'};globalThis.fetch=async url=>String(url).endsWith('api/house/twin/plants')
 ?new Response(JSON.stringify({revision:0,species:{}})):({ok:false,status:404});
kit.manifest['test-opening']={model:'opening.gltf',files:{'opening.gltf':true}};
GLTFLoader.prototype.loadAsync=async()=>({scene:new T.Group().add(
 new T.Mesh(new T.BoxGeometry(2,3,.2),new T.MeshStandardMaterial({name:'imported-opening'})))});
async function mount(p){
 location.search='?test=1';const shell=new Element(),host=new Element();shell.className='editor-shell';shell.append(host);
 return mountTwin(host,{plan:p,kit,tier:'low',bake:false});
}
// Unlike scene_parity, this additional check also compares authored UVs and
// bake surface ownership. It does not change the parity comparator.
function attributes(root,owners){
 const rows=[];
 root.traverse(o=>{
  if(!o.isMesh || o.layers.isEnabled(31))return;
  const g=o.geometry;
  for(const r of o.userData.snapRanges || []){
   if(!owners.has(`${r.buildingId}:${r.pieceId}`))continue;
   for(let i=r.start;i<r.start+r.count;i++){
    rows.push(JSON.stringify([r.buildingId,r.pieceId,r.part||'',r.bakePart||'',o.material.name,
     ...['position','normal','uv','weatherOpen'].flatMap(k=>{
      const a=g.attributes[k];return a?Array.from({length:a.itemSize},(_,c)=>Math.round(a.getComponent(i,c)*10000)||0):[];
     })]));
   }
  }
 });
 return rows.sort();
}
async function check(v,owners,{pending=false}={}){
 // An unreleased structural preview is not ready: parity must not claim it.
 const result=await v.verifyParity();assert.equal(result.ok,pending?null:true,JSON.stringify(result.diffs));
 const cold=buildTwin(v.plan,kit,'low');await cold.ready;
 try{assert.deepEqual(attributes(v.scene,owners),attributes(cold.root,owners),'cold base UV and bake-part ranges');}
 finally{disposeObject(cold.root,{keepMaterials:new Set(lastMaterials(v))});}
}
function lastMaterials(v){const set=new Set();v.scene.traverse(o=>{for(const m of [].concat(o.material||[]))set.add(m);});return set;}
await test('kitchen_window_preview_recuts_all_runs_on_level',async()=>{
 const p=fixture(),b=p.buildings[0];b.openings=[{id:'window',wall:'w0',level:'L1',kind:'window',at:8,width:1,sill:3.5,head:7,state:'settled'}];
 b.runs=[{id:'run:0',host:{wall:'w0',side:'left'},at:10,elements:[{type:'sink',width_in:48}]},
  {id:'run:1',host:{wall:'w2',side:'left'},at:10,elements:[{type:'fridge',model:'test-opening',upper:{type:'none'}}]}];
 const v=await mount(p),owners=new Set(['a:run:0','a:run:1']);
 try{
  const initial=attributes(v.scene,owners);assert.ok(initial.length);
  for(const at of [7,9,8]){
   const local=applyLocal(v.plan,{op:'move_hosted',building:'a',id:'window',at});
   v.rebuildLevel('a','L1',local.plan,local.touched,{keep:true});await check(v,owners);
   if(at!==8)assert.notDeepEqual(attributes(v.scene,owners),initial,'moving window changes upper cut');
  }
 }finally{v.dispose();}
});
await test('procedural_kitchen_three_window_moves_retain_one_container_and_proxy_per_run',async()=>{
 const {buildOpeningPatch}=await import(file('static/twin/twin_generator.js'));
 const {installOpeningPatch}=await import(file('static/twin/opening_patch.js'));
 for(const tier of ['high','low']){
  const p=fixture(),b=p.buildings[0];b.openings=[{id:'window',wall:'w0',level:'L1',kind:'window',at:8,width:1,sill:3.5,head:7,state:'settled'}];
  b.runs=[{id:'run:0',host:{wall:'w0',side:'left'},at:10,elements:[{type:'sink',width_in:48}]},
   {id:'run:1',host:{wall:'w2',side:'left'},at:10,elements:[{type:'base',width_in:36}]}];
  const live=buildTwin(p,kit,tier);await live.ready;
  try{
   const entry=live.buildings.get('a'),model=entry.model,owners=new Set(['a:w0','a:window','a:run:0','a:run:1']);
   const container=model.pieceBounds.get('a:run:0').group,level=container.parent,childCount=level.children.length;
   for(const at of [7,9,8]){
    b.openings[0].at=at;
    const patch=buildOpeningPatch(p,b,['w0'],kit,tier,{reuseMaterials:model.materials});await patch.ready;
    installOpeningPatch(model,patch,owners,{domains:entry.domains});
    assert.equal(level.children.length,childCount,'level child count stays constant after each move');
    for(const id of ['run:0','run:1']){
     const proxies=[];level.traverse(o=>{if(o.layers.isEnabled(31)&&o.userData.pieceId===id)proxies.push(o);});
     assert.equal(proxies.length,1,'one live pick proxy per run');
     assert.equal(proxies[0],model.pickObjects.get('a:'+id),'original proxy stays registered');
     assert.equal(model.pieceBounds.get('a:'+id).group,container,'run retains its kitchen domain');
     assert.ok(model.pieces.get('a:'+id).length,'run keeps render meshes');
     assert.ok(model.pieces.get('a:'+id).every(o=>!o.layers.isEnabled(31)),'render index excludes pick meshes');
    }
    disposeObject(patch.root,{keepMaterials:new Set(model.materials.values())});
   }
  }finally{disposeObject(live.root);}
 }
});
await test('batched_window_move_resize_rehost_preserves_neighbours_and_cold_uvs',async()=>{
 const p=fixture(),b=p.buildings[0];
 b.openings.push({id:'window',wall:'w1',level:'L1',kind:'window',at:6,width:3,sill:2,head:6,panels:2,split:'double_hung',state:'settled'});
 b.anchors=[{id:'meter',kind:'meter',host:{wall:'w1',at:6,z:2,side:'left'}}];
 b.openings[0].glass='half';
 const v=await mount(p),other=v.groups.levels['b:L1'];
 try{
  const neighbour=attributes(v.scene,new Set(['a:w2','a:w3','a:room','b:w0']));
  const owners=new Set(['a:w0','a:w1','a:door','a:window']);
  for(const operation of [
   {op:'move_hosted',building:'a',id:'window',at:7},
   {op:'resize_opening',building:'a',id:'window',width:4,sill:1,head:7},
   {op:'resize_opening',building:'a',id:'door',width:4,head:7.5},
   {op:'move_hosted',building:'a',id:'window',at:5},
  ]){
   const local=applyLocal(v.plan,operation);
   if(operation.op==='move_hosted')local.plan.buildings[0].anchors[0].host.at=operation.at;
   v.rebuildLevel('a','L1',local.plan,local.touched,{keep:true});
   await check(v,owners);
   assert.deepEqual(attributes(v.scene,new Set(['a:w2','a:w3','a:room','b:w0'])),neighbour);
   assert.equal(v.groups.levels['b:L1'],other);
  }
  const next=structuredClone(v.plan);next.buildings[0].openings.find(o=>o.id==='window').wall='w0';
  assert.equal((await v.settle(next)).path,'deform');while(v.yardSettling)await new Promise(r=>setTimeout(r,5));
  await check(v,owners);
 }finally{v.dispose();}
});
await test('imported_opening_move_resize_and_latest_kept_preview',async()=>{
 const p=fixture();p.buildings[0].openings[0].model='test-opening';
 const v=await mount(p);
 try{
  for(const operation of [
   {op:'move_hosted',building:'a',id:'door',at:5},
   {op:'resize_opening',building:'a',id:'door',width:4,sill:.5,head:6},
  ]){
   const local=applyLocal(v.plan,operation);
   v.rebuildLevel('a','L1',local.plan,local.touched,{keep:true});
   const next=structuredClone(local.plan);next.buildings[0].openings[0].src={person:true};
   assert.equal((await v.settle(next)).path,'deform');while(v.yardSettling)await new Promise(r=>setTimeout(r,5));
   await check(v,new Set(['a:w0','a:door']));
  }
  for(const at of [4,6]){
   const local=applyLocal(v.plan,{op:'move_hosted',building:'a',id:'door',at});
   v.rebuildLevel('a','L1',local.plan,local.touched,{keep:true});
  }
  await check(v,new Set(['a:w0','a:door']));
  const rehosted=structuredClone(v.plan);rehosted.buildings[0].openings[0].wall='w1';
  v.rebuildLevel('a','L1',rehosted,{openings:['door']},{keep:true});
  const final=structuredClone(rehosted);final.buildings[0].openings[0].at=7;
  v.rebuildLevel('a','L1',final,{openings:['door']},{keep:true});
  await check(v,new Set(['a:w0','a:w1','a:door']));
 }finally{v.dispose();}
});
await test('ghost_opening_move_parity',async()=>{
 const p=fixture();p.buildings[0].openings[0].state='ghost';
 const v=await mount(p);
 try{
  const local=applyLocal(v.plan,{op:'move_hosted',building:'a',id:'door',at:5});
  v.rebuildLevel('a','L1',local.plan,local.touched,{keep:true});
  await v.finishOpeningPreview('a');
  const r=await v.verifyParity();console.log('GHOST_OPENING '+JSON.stringify({ok:r.ok,diffs:(r.diffs||[]).slice(0,6)}));
  assert.equal(r.ok,true);
 }finally{v.dispose();}
});
for(const ghost of ['opening','wall'])await test(`ghost_${ghost}_drag_defers_one_fallback_until_release`,async()=>{
 const p=fixture(),b=p.buildings[0];
 if(ghost==='opening')b.openings[0].state='ghost';
 else b.walls.find(w=>w.id===b.openings[0].wall).state='ghost';
 const v=await mount(p),other=v.groups.levels['b:L1'];
 try{
  globalThis.parityPlans=[];
  for(const at of [4,5,6]){
   const local=applyLocal(v.plan,{op:'move_hosted',building:'a',id:'door',at});
   v.rebuildLevel('a','L1',local.plan,local.touched,{keep:true});
   await new Promise(r=>setTimeout(r,0));
   assert.equal(parityPlans.length,0,'live frames never run buildTwin');
   assert.equal(v.plan.buildings[0].openings[0].at,at,'plain patch follows each frame');
  }
  await Promise.all([v.finishOpeningPreview('a'),v.finishOpeningPreview('a')]);
  assert.equal(parityPlans.length,1,'concurrent kept releases share one fallback');
  assert.equal(parityPlans[0],v.plan);assert.equal(v.plan.buildings[0].openings[0].at,6);
  assert.equal(v.groups.levels['b:L1'],other);
  const dashed=[];v.scene.traverse(o=>{if(o.isLineSegments&&o.material?.isLineDashedMaterial)dashed.push(o);});
  assert.ok(dashed.length,'release restores the dashed ghost outline');
  const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result.diffs));
 }finally{delete globalThis.parityPlans;v.dispose();}
});
await test('pending_ghost_fallback_cannot_adopt_over_later_non_ghost_preview',async()=>{
 const p=fixture(),b=p.buildings[0];b.openings[0].state='ghost';
 b.openings.push({id:'window',wall:'w1',level:'L1',kind:'window',at:6,width:3,sill:2,head:6,state:'settled'});
 const v=await mount(p),shown=v.groups.levels['a:L1'];let release;
 try{
  const ghost=applyLocal(v.plan,{op:'move_hosted',building:'a',id:'door',at:5});
  v.rebuildLevel('a','L1',ghost.plan,ghost.touched,{keep:true});
  globalThis.parityPlans=[];
  globalThis.parityReadyGate=new Promise(resolve=>release=resolve);
  const fallback=v.finishOpeningPreview('a');assert.equal(parityPlans.length,1);
  const later=applyLocal(v.plan,{op:'move_hosted',building:'a',id:'window',at:7});
  v.rebuildLevel('a','L1',later.plan,later.touched,{keep:true});
  delete globalThis.parityReadyGate;release();await fallback;
  assert.equal(v.plan,later.plan,'stale fallback cannot put back its old plan');
  assert.equal(v.groups.levels['a:L1'],shown,'stale fallback never adopts its geometry');
  assert.equal(parityPlans.length,1,'later live frame did not start another fallback');
  await v.finishOpeningPreview('a');assert.equal(parityPlans.length,2);
  assert.equal(parityPlans[1],later.plan,'next release rebuilds the latest plan');
  const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result.diffs));
 }finally{release?.();delete globalThis.parityReadyGate;delete globalThis.parityPlans;v.dispose();}
});
await test('ghost_opening_typed_edit_settles_by_building_rebuild',async()=>{
 const p=fixture();p.buildings[0].openings[0].state='ghost';
 const v=await mount(p),other=v.groups.levels['b:L1'];
 try{
  const local=applyLocal(v.plan,{op:'move_hosted',building:'a',id:'door',at:5});
  assert.equal((await v.settle(local.plan)).path,'rebuild');
  while(v.yardSettling)await new Promise(r=>setTimeout(r,5));
  const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result.diffs));
  assert.equal(v.groups.levels['b:L1'],other);
 }finally{v.dispose();}
});
await test('ghost_kept_preview_settles_once_without_a_server_change',async()=>{
 const p=fixture();p.buildings[0].openings[0].state='ghost';const v=await mount(p);
 try{
  const local=applyLocal(v.plan,{op:'move_hosted',building:'a',id:'door',at:5});
  v.rebuildLevel('a','L1',local.plan,local.touched,{keep:true});
  globalThis.parityPlans=[];
  // A release may receive exactly the already-drawn local plan.
  const settling=v.settle(local.plan);
  await Promise.all([settling,v.finishOpeningPreview('a')]);
  assert.equal((await settling).path,'rebuild');assert.equal(parityPlans.length,1);
  while(v.yardSettling)await new Promise(r=>setTimeout(r,5));
  const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result.diffs));
 }finally{delete globalThis.parityPlans;v.dispose();}
});
await test('ghost_wall_opening_move_parity',async()=>{
 const p=fixture();const b=p.buildings[0];const w=b.walls.find(w=>w.id===b.openings[0].wall);w.state='ghost';
 const v=await mount(p);
 try{
  const local=applyLocal(v.plan,{op:'move_hosted',building:'a',id:'door',at:5});
  v.rebuildLevel('a','L1',local.plan,local.touched,{keep:true});
  await v.finishOpeningPreview('a');
  const r=await v.verifyParity();console.log('GHOST_WALL '+JSON.stringify({ok:r.ok,diffs:(r.diffs||[]).slice(0,6)}));
  assert.equal(r.ok,true);
 }finally{v.dispose();}
});
await test('ghost_anchor_on_recut_wall_uses_building_fallback',async()=>{
 const p=fixture();p.buildings[0].anchors=[{id:'meter',kind:'meter',state:'ghost',host:{wall:'w0',at:2,z:2,side:'left'}}];
 const v=await mount(p),other=v.groups.levels['b:L1'];
 try{
  const local=applyLocal(v.plan,{op:'move_hosted',building:'a',id:'door',at:5});
  v.rebuildLevel('a','L1',local.plan,local.touched,{keep:true});
  await v.finishOpeningPreview('a');
  const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result.diffs));
  assert.equal(v.groups.levels['b:L1'],other,'ghost fallback rebuilds only its building');
 }finally{v.dispose();}
});
await test('drag_back_to_start_parity',async()=>{
 const p=fixture();const v=await mount(p);
 try{
  const start=v.plan;
  const local=applyLocal(start,{op:'move_hosted',building:'a',id:'door',at:5});
  v.rebuildLevel('a','L1',local.plan,local.touched,{keep:true});
  v.rebuildLevel('a','L1',structuredClone(start),local.touched,{keep:true});
  const r=await v.verifyParity();console.log('DRAG_BACK '+JSON.stringify({ok:r.ok,diffs:(r.diffs||[]).slice(0,6)}));
  assert.equal(r.ok,true);
 }finally{v.dispose();}
});
await test('pending_imported_opening_then_wall_move_uses_latest_geometry',async()=>{
 const p=fixture(),b=p.buildings[0];b.openings[0].model='test-opening';
 // An isolated host wall exercises the pending-job race without depending on
 // adjacent-wall corner deforms (the separate wall-drag parity work).
 b.walls.push({...b.walls[0],id:'isolated',from:[30,0],to:[42,0]});
 b.openings[0].wall='isolated';
 const v=await mount(p);
 try{
  const local=applyLocal(v.plan,{op:'move_hosted',building:'a',id:'door',at:5});
  v.rebuildLevel('a','L1',local.plan,local.touched,{keep:true});
  const moved=structuredClone(local.plan),wall=moved.buildings[0].walls.find(w=>w.id==='isolated');
  wall.from[1]-=1;wall.to[1]-=1;
  v.rebuildLevel('a','L1',moved,{walls:['isolated']},{keep:true});
  await check(v,new Set(['a:isolated','a:door']),{pending:true});
  await v.settle(moved);
  while(v.yardSettling)await new Promise(r=>setTimeout(r,5));
  if(v.yardError)throw v.yardError;
  assert.equal((await v.verifyParity()).ok,true,'settled imported opening and moved wall equal the whole cold scene');
  assert.equal(v.plan.buildings[0].walls.find(w=>w.id==='isolated').from[1],wall.from[1]);
 }finally{v.dispose();}
});
for(const ghost of [false,true])await test(`${ghost?'ghost_wall_':''}opening_handle_raf_coalesces_and_release_flushes_latest`,async()=>{
 const {createHandles}=await import(file('static/twin/editor/handles.js'));
 const p=fixture();if(ghost)p.buildings[0].walls[0].state='ghost';
 const v=await mount(p),abort=new AbortController(),committed=[];
 const savedRaf=globalThis.requestAnimationFrame,savedCancel=globalThis.cancelAnimationFrame;
 const frames=new Map();let frameId=0,recuts=0;
 const rebuild=v.rebuildLevel.bind(v);
 v.rebuildLevel=(...args)=>{recuts++;return rebuild(...args);};
 const world=([x,y,z])=>new T.Vector3(x*.3048,z*.3048,-y*.3048);
 let handles;
 try{
  await v.setEditableLevel('a:L1');
  v.setCameraState({position:world([3,-20,7]).toArray(),target:world([3,0,3.5]).toArray()});
  globalThis.requestAnimationFrame=fn=>{frames.set(++frameId,fn);return frameId;};
  globalThis.cancelAnimationFrame=id=>frames.delete(id);
  handles=createHandles({view:v,getPlan:()=>p,getSelection:()=>({kind:'opening',id:'door',building:'a',level:'L1'}),
   canEdit:()=>true,drag:{},onCommit:op=>committed.push(op),signal:abort.signal});
  // The handles capture their scheduler; other view work keeps the usual rig.
  globalThis.requestAnimationFrame=savedRaf;globalThis.cancelAnimationFrame=savedCancel;
  const middle=handles.handles().find(h=>h.kind==='opening_middle');
  const event=at=>{
   const point=world(at).project(v.camera),rect=v.renderer3.domElement.getBoundingClientRect();
   return {clientX:rect.left+(point.x+1)*rect.width/2,clientY:rect.top+(1-point.y)*rect.height/2};
  };
  assert.equal(handles.begin(event(middle.at),{...middle,building:'a',level:'L1'}),true,'opening gesture starts');
  for(const by of [.5,1])handles.update(event([middle.at[0]+by,...middle.at.slice(1)]));
  assert.equal(recuts,0);assert.equal(frames.size,1);
  for(const fn of [...frames.values()])fn();
  assert.equal(recuts,1);assert.equal(frames.size,0);
  assert.equal(v.plan.buildings[0].openings[0].at,4,'latest pointer in frame wins');
  const frameMs=handles.lastDragFrameMs;
  handles.update(event([middle.at[0]+2,...middle.at.slice(1)]));
  assert.equal(handles.lastDragFrameMs,frameMs,'queued pointer handling preserves measured recut time');
  assert.equal(frames.size,1);await handles.finish();
  assert.equal(recuts,2);assert.equal(frames.size,0,'release cancels the queued callback');
  assert.equal(committed[0].at,5);await check(v,new Set(['a:w0','a:door']));
  assert.equal(handles.begin(event(middle.at),{...middle,building:'a',level:'L1'}),true);
  handles.update(event([middle.at[0]+1,...middle.at.slice(1)]));
  assert.equal(frames.size,1);
  await handles.finish(true);
  assert.equal(recuts,3,'Escape restores without flushing the abandoned preview');
  assert.equal(frames.size,0,'Escape cancels the queued frame');
  assert.equal(committed.length,1);assert.equal(v.plan,p);
  await check(v,new Set(['a:w0','a:door']));
 }finally{
  globalThis.requestAnimationFrame=savedRaf;globalThis.cancelAnimationFrame=savedCancel;
  abort.abort();v.dispose();
 }
});
await test('loose_subtree_pick_proxies_never_enter_render_piece_index',async()=>{
 const {installOpeningPatch}=await import(file('static/twin/opening_patch.js'));
 const group=new T.Group(),patchGroup=new T.Group(),wrapper=new T.Group(),material=new T.MeshBasicMaterial();
 const render=new T.Mesh(new T.BoxGeometry(),material),proxy=new T.Mesh(new T.BoxGeometry(),material);
 for(const object of [render,proxy])Object.assign(object.userData,{buildingId:'a',pieceId:'door'});
 proxy.layers.set(31);wrapper.add(render,proxy);patchGroup.add(wrapper);
 const model={materials:new Map([['m',material]]),pieces:new Map([['a:door',[]]]),pieceBounds:new Map([['a:door',{group}]]),pickObjects:new Map()};
 model.pieces.touch=()=>{};
 const patch={materials:model.materials,pieceBounds:new Map([['a:door',{group:patchGroup}]]),pickObjects:new Map()};
 installOpeningPatch(model,patch,new Set(['a:door']));
 assert.equal(wrapper.parent,group);assert.deepEqual(model.pieces.get('a:door'),[render]);
 disposeObject(group);
});
await test('same_topology_patch_preserves_buffers_and_neighbour_ranges',async()=>{
 const {installOpeningPatch}=await import(file('static/twin/opening_patch.js'));
 const material=new T.MeshStandardMaterial(),group=new T.Group(),freshGroup=new T.Group();
 const make=(parent,rows,values)=>{
  const g=new T.BufferGeometry();g.setAttribute('position',new T.Float32BufferAttribute(values,3));
  g.setAttribute('normal',new T.Float32BufferAttribute(values.map(()=>0),3));
  const m=new T.Mesh(g,material);m.userData.snapRanges=rows;parent.add(m);return m;
 };
 const row=(pieceId,start)=>({buildingId:'a',pieceId,kind:'wall',start,count:3});
 const old=make(group,[row('neighbour',0),row('edited',3)],[0,0,0,1,0,0,0,1,0,2,0,0,3,0,0,2,1,0]);
 const fresh=make(freshGroup,[row('edited',0)],[4,0,0,5,0,0,4,1,0]);
 const geometry=old.geometry,positions=geometry.attributes.position,neighbour=positions.array.slice(0,9);
 const model={materials:new Map(),pieces:new Map([['a:edited',[old]]]),pieceBounds:new Map([['a:edited',{group}]]),pickObjects:new Map()};model.pieces.touch=()=>{};
 const patch={materials:new Map(),pieces:new Map([['a:edited',[fresh]]]),pieceBounds:new Map([['a:edited',{group:freshGroup}]]),pickObjects:new Map()};
 installOpeningPatch(model,patch,new Set(['a:edited']));
 assert.equal(old.geometry,geometry);assert.equal(old.geometry.attributes.position,positions);
 assert.deepEqual(positions.array.slice(0,9),neighbour);
 assert.deepEqual([...positions.array.slice(9)],[4,0,0,5,0,0,4,1,0]);
 assert.deepEqual(positions.updateRanges,[{start:9,count:9}]);
 geometry.setAttribute('uv2',new T.Float32BufferAttribute(new Float32Array(12),2));
 installOpeningPatch(model,patch,new Set(['a:edited']));
 assert.notEqual(old.geometry,geometry,'atlas-bound buffers retain the replacement path');
 assert.equal(old.geometry.attributes.uv2,undefined);
});
await test('patch_copies_normalized_and_interleaved_attributes_and_disposes_groups',async()=>{
 const {installOpeningPatch}=await import(file('static/twin/opening_patch.js'));
 const group=new T.Group(),material=new T.MeshBasicMaterial(),owners=new Set(['a:door']);
 let materialDisposals=0;material.addEventListener('dispose',()=>materialDisposals++);
 const make=(piece,attribute)=>{
  const g=new T.BufferGeometry();g.setAttribute('position',new T.Float32BufferAttribute([0,0,0,1,0,0,0,1,0],3));
  g.setAttribute('color',attribute);
  const o=new T.Mesh(g,material);o.userData.snapRanges=[{buildingId:'a',pieceId:piece,start:0,count:3}];group.add(o);return o;
 };
 const old=make('door',new T.Uint8BufferAttribute([0,128,255,255,128,0,64,64,64],3,true));
 // Keep a neighbour range too, exercising raw normalized copies as well.
 old.userData.snapRanges=[{buildingId:'a',pieceId:'neighbour',start:0,count:1},{buildingId:'a',pieceId:'door',start:1,count:2}];
 const lod=new T.Group(),child=new T.Mesh(new T.BoxGeometry(),material);lod.add(child);group.add(lod);
 let freed=0;child.geometry.addEventListener('dispose',()=>freed++);
 const model={materials:new Map([['m',material]]),pieces:new Map([['a:door',[old,lod]],['a:neighbour',[old]]]),pieceBounds:new Map([['a:door',{group}]]),pickObjects:new Map(),groups:{levels:{}}};
 model.pieces.touch=()=>{};
 const patchGroup=new T.Group(),replacement=make('door',new T.InterleavedBufferAttribute(new T.InterleavedBuffer(new Uint8Array([9,255,128,0,9,0,128,255,9,64,64,64]),4),3,1,true));
 patchGroup.add(replacement);
 const patch={materials:new Map([['m',material]]),pieceBounds:new Map([['a:door',{group:patchGroup}]]),pickObjects:new Map()};
 installOpeningPatch(model,patch,owners);
 assert.deepEqual([...old.geometry.attributes.color.array],[0,128,255,255,128,0,0,128,255,64,64,64]);
 assert.equal(freed,1,'LOD child geometry disposed');
 assert.equal(materialDisposals,0,'shared material retained');
});
await test('float16_patch_decodes_mixed_uint16_values_into_the_live_attribute',async()=>{
 const {installOpeningPatch}=await import(file('static/twin/opening_patch.js'));
 const group=new T.Group(),material=new T.MeshBasicMaterial(),owners=new Set(['a:door']);
 const make=(parent,attribute,ranges)=>{
  const geometry=new T.BufferGeometry().setAttribute('position',new T.Float32BufferAttribute([0,0,0,1,0,0,0,1,0],3));
  geometry.setAttribute('sample',attribute);
  const mesh=new T.Mesh(geometry,material);mesh.userData.snapRanges=ranges;parent.add(mesh);return mesh;
 };
 const half=new T.Float16BufferAttribute(new Uint16Array(3),1);
 half.setX(0,.5);half.setX(1,1);half.setX(2,2);
 const old=make(group,half,[{buildingId:'a',pieceId:'neighbour',start:0,count:1},{buildingId:'a',pieceId:'door',start:1,count:2}]);
 const model={materials:new Map([['m',material]]),pieces:new Map([['a:door',[old]]]),pieceBounds:new Map([['a:door',{group}]]),pickObjects:new Map(),groups:{levels:{}}};
 model.pieces.touch=()=>{};
 const patchGroup=new T.Group();
 make(patchGroup,new T.Uint16BufferAttribute([123,456,789],1),[{buildingId:'a',pieceId:'door',start:0,count:3}]);
 const patch={materials:model.materials,pieceBounds:new Map([['a:door',{group:patchGroup}]]),pickObjects:new Map()};
 installOpeningPatch(model,patch,owners);
 assert.ok(old.geometry.attributes.sample.isFloat16BufferAttribute);
 const sample=old.geometry.attributes.sample;
 assert.deepEqual([0,1,2,3].map(i=>sample.getX(i)),[.5,123,456,789]);
});
finish();
"""

if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=240)
    print(out)
    assert 'Plant species read failed' not in out, 'mounted fixture must serve the species catalogue'
    sys.exit(code or 0)
