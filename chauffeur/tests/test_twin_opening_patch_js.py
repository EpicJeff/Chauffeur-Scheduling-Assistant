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
finish();
"""

if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=240)
    print(out)
    sys.exit(code or 0)
