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
window.location={href:'http://test/house/twin'};globalThis.fetch=async()=>({ok:false,status:404});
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
async function check(v,owners){
 const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result.diffs));
 const cold=buildTwin(v.plan,kit,'low');await cold.ready;
 try{assert.deepEqual(attributes(v.scene,owners),attributes(cold.root,owners),'cold base UV and bake-part ranges');}
 finally{disposeObject(cold.root,{keepMaterials:new Set(lastMaterials(v))});}
}
function lastMaterials(v){const set=new Set();v.scene.traverse(o=>{for(const m of [].concat(o.material||[]))set.add(m);});return set;}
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
  const r=await v.verifyParity();console.log('GHOST_OPENING '+JSON.stringify({ok:r.ok,diffs:(r.diffs||[]).slice(0,6)}));
  assert.equal(r.ok,true);
 }finally{v.dispose();}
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
await test('ghost_wall_opening_move_parity',async()=>{
 const p=fixture();const b=p.buildings[0];const w=b.walls.find(w=>w.id===b.openings[0].wall);w.state='ghost';
 const v=await mount(p);
 try{
  const local=applyLocal(v.plan,{op:'move_hosted',building:'a',id:'door',at:5});
  v.rebuildLevel('a','L1',local.plan,local.touched,{keep:true});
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
  await check(v,new Set(['a:isolated','a:door']));
  assert.equal(v.plan.buildings[0].walls.find(w=>w.id==='isolated').from[1],wall.from[1]);
 }finally{v.dispose();}
});
await test('opening_handle_raf_coalesces_and_release_flushes_latest',async()=>{
 const {createHandles}=await import(file('static/twin/editor/handles.js'));
 const p=fixture(),v=await mount(p),abort=new AbortController(),committed=[];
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
  handles.update(event([middle.at[0]+2,...middle.at.slice(1)]));
  assert.equal(frames.size,1);await handles.finish();
  assert.equal(recuts,2);assert.equal(frames.size,0,'release cancels the queued callback');
  assert.equal(committed[0].at,5);await check(v,new Set(['a:w0','a:door']));
 }finally{
  globalThis.requestAnimationFrame=savedRaf;globalThis.cancelAnimationFrame=savedCancel;
  abort.abort();v.dispose();
 }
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
finish();
"""

if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=240)
    print(out)
    sys.exit(code or 0)
