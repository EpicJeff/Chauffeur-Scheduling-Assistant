"""Run-slot orientation through real imports, generated LODs and live adoption.

All fixtures are invented. Wrong Library turns without a horizontal mount must
retain that turn; only a correctly selected turn promises an authored front
facing the room. A horizontal back mount promises that at every Library turn.
"""
import json
from pathlib import Path
import sys

from twin_live_node_rig import run

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r"""
const {buildOpeningPatch}=await import(file('static/twin/twin_generator.js'));
const {installOpeningPatch}=await import(file('static/twin/opening_patch.js'));
const {runFrame,islandFrame,runError}=await import(file('static/twin/kitchen_runs.js'));
const {loadModel,rememberImport,disposeObject}=await import(file('static/twin/twin_library.js'));
const {orientedAnchor}=await import(file('static/twin/model_anchors.js'));
const {mountAnchorGizmo}=await import(file('static/twin/library_page/anchor_gizmo.js'));
const Y=new THREE.Vector3(0,1,0),rad=d=>d*Math.PI/180;
const originalFetch=globalThis.fetch,fixtures=new Map(),records=[];
globalThis.ProgressEvent ||= class extends Event {constructor(t,o={}){super(t,o);Object.assign(this,o);}};
window.chfBase='http://localhost/';

async function gizmoAnchor(frame,authored) {
 const canvas=document.createElement('canvas'),layer=document.createElement('div');document.body.append(canvas,layer);
 const camera=new THREE.PerspectiveCamera(50,1400/1000,.01,100),scene=new THREE.Scene();
 camera.position.set(3,3,4);camera.lookAt(0,.5,0);camera.updateProjectionMatrix();camera.updateMatrixWorld(true);
 const view={scene,camera,renderer3:{domElement:canvas},controls:{enabled:true},state:{camera:'orbit'},groups:{levels:{}}};
 let anchor={id:'mount',kind:'mount',at:[0,.5,0],...orientedAnchor({rotation_deg:[90,authored,0]})},saved;
 const abort=new AbortController();
 const api=mountAnchorGizmo({view,layer,getAnchor:()=>anchor,getFrame:()=>frame,signal:abort.signal,
  onCommit:async(_id,change)=>{saved=change;},report:e=>{throw e;}});
 api.sync();
 const handle=api.gizmo.handles().find(h=>h.kind==='gizmo_move_x');assert.ok(handle);
 const point=new THREE.Vector3(handle.at[0]*.3048,handle.at[2]*.3048,-handle.at[1]*.3048).project(camera),rect=canvas.getBoundingClientRect();
 const event={clientX:rect.left+(point.x+1)*rect.width/2,clientY:rect.top+(1-point.y)*rect.height/2,button:0,pointerId:1};
 assert.ok(api.gizmo.begin(event,handle));
 api.gizmo.update({...event,clientX:event.clientX+50},{free:true,typed:.25});await api.gizmo.finish(false,.25);
 assert.ok(saved,'real gizmo changes() produced model-frame fields');
 saved.dir.forEach((v,i)=>assert.ok(Math.abs(v-new THREE.Vector3(0,0,-1).applyAxisAngle(Y,rad(authored)).getComponent(i))<1e-6));
 abort.abort();canvas.remove();layer.remove();return saved;
}
async function fixture(authored,turn,anchor,lod) {
 const id=`import-run-direction-${authored}-${turn}-${anchor}-${lod}`;
 const g=new THREE.BoxGeometry(.5,1,.3).translate(0,.5,0).toNonIndexed();
 const colors=new Float32Array(g.attributes.position.count*3);
 for(let i=0;i<g.attributes.position.count;i++)colors[i*3]=g.attributes.normal.getZ(i)>.9?1:0;
 g.rotateY(rad(authored)).translate(3,.4,-2);g.computeBoundingBox();
 const rawSize=g.boundingBox.getSize(new THREE.Vector3()).toArray();
 const pos=g.attributes.position.array,buf=Buffer.concat([Buffer.from(pos.buffer),Buffer.from(colors.buffer)]);
 const model='original.gltf';
 function gltf(level=false){return JSON.stringify({asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],
  nodes:[{mesh:0,...(level?{extras:{modelLevelAnchor:{original:[model,100,0],full:[model,100,0],min:g.boundingBox.min.toArray(),max:g.boundingBox.max.toArray()}}}:{})}],
  meshes:[{primitives:[{attributes:{POSITION:0,COLOR_0:1}}]}],
  buffers:[{uri:'data:application/octet-stream;base64,'+buf.toString('base64'),byteLength:buf.byteLength}],
  bufferViews:[{buffer:0,byteLength:pos.byteLength},{buffer:0,byteOffset:pos.byteLength,byteLength:colors.byteLength}],
  accessors:[{bufferView:0,componentType:5126,count:pos.length/3,type:'VEC3',min:g.boundingBox.min.toArray(),max:g.boundingBox.max.toArray()},
   {bufferView:1,componentType:5126,count:pos.length/3,type:'VEC3'}]});}
 const record={id,kind:'model',model,files:{[model]:{},...(lod?{'lod1.glb':{},'lod2.glb':{}}:{})},size:rawSize,fix:{turn,height_m:1.5},
  ...(lod?{lods:[{name:'lod1.glb',revision:1},{name:'lod2.glb',revision:1}]}:{})};
 if(anchor!=='none'){
  const back=new THREE.Vector3(0,0,-1).applyAxisAngle(Y,rad(authored));
  const a=anchor==='gizmo'?await gizmoAnchor(record,authored):{dir:anchor==='down'?[0,-1,0]:back.toArray()};
  record.anchors=[{id:'mount',kind:'mount',at:[0,.5,0],...a}];
 }
 fixtures.set(id,{full:gltf(),level:gltf(true)});rememberImport(record);records.push({record,authored,turn,anchor,lod});g.dispose();
 return records.at(-1);
}
globalThis.fetch=async input=>{
 const url=typeof input==='string'?input:input?.url||String(input);
 if(url.startsWith('data:'))return originalFetch(input);
 for(const [id,f] of fixtures)if(url.includes(id+'/'))return new Response(url.includes('lod')?f.level:f.full,{headers:{'content-type':'model/gltf+json'}});
 throw new Error('Unexpected orientation fixture fetch '+url);
};

function plan(direction,side,type,id) {
 const outline=[[-150,-150],[150,-150],[150,150],[-150,150]];
 const microwave=type==='microwave',laundry=type==='laundry',island=direction==='island';
 const elements=Array.from({length:3},()=>({type:microwave?'range':type,width_in:laundry?60:microwave?30:36,
  ...(microwave?{upper:{type:'microwave',model:id}}:{model:id,upper:{type:'none'}}),
  ...(type==='fridge'?{panels:'none'}:{})}));
 const run={id:'run:0',at:50,host:{wall:'wall',side},elements,
  ...(laundry?{kind:'built_in',top:{height_in:96}}:{}),
  ...(island?{kind:'island',at:[30,30],rotation:side==='left'?37:217,host:{floor:'room'},faces:'both'}:{})};
 const delta=direction==='island'?[1,0]:direction;
 return {units:'ft',site:{terraces:[]},materials:{},buildings:[{id:'b',position:[7,-11],rotation:23,base:2,materials:{},
  levels:[{id:'L',elevation:0,ceiling:10,outline}],rooms:[{id:'room',level:'L',polygon:outline}],
  walls:[{id:'wall',level:'L',from:[0,0],to:delta.map(v=>100*v),height:10,thickness:.5}],
  openings:[],items:[],fixtures:[],stairs:[],roof:{sections:[]},runs:[run]}]};
}
function build(p){return buildOpeningPatch(p,p.buildings[0],['wall'],config.kit,'high',{viewing:true,editableLevel:'b:L'});}
function inspect(o,p,spec) {
 const b=p.buildings[0],r=b.runs[0],island=r.kind==='island',f=island?islandFrame(b,r):runFrame(b,r);
 const roomward=new THREE.Vector3(f.inward[0],0,-f.inward[1]).multiplyScalar(island?-1:1).applyAxisAngle(Y,rad(b.rotation));
 const horizontal=['back','gizmo'].includes(spec.anchor);
 const offset=horizontal?0:spec.authored+spec.turn;
 const expected=roomward.clone().applyAxisAngle(Y,rad(offset));
 const positions=new Set();let fronts=0,lodLeaves=0;
 o.root.updateMatrixWorld(true);
 const rows=o.pickObjects.get('b:run:0')?.userData.partObjects||[];
 for(const {object} of rows){
  if(object.userData.bakePart!=='kitchen-run-model')continue;
  let retained=false;for(let a=object.parent;a;a=a.parent)retained ||= !!a.isLOD;
  if(retained)lodLeaves++;
  const g=object.geometry.index?object.geometry.toNonIndexed():object.geometry,a=g.attributes;
  assert.ok(a.color,'authored front marker survives the real loader');
  for(let i=0;i<a.position.count;i+=3){
   if(a.color.getX(i)<.9)continue;
   const v=[0,1,2].map(j=>new THREE.Vector3().fromBufferAttribute(a.position,i+j).applyMatrix4(object.matrixWorld));
   const normal=v[1].clone().sub(v[0]).cross(v[2].clone().sub(v[0])).normalize();
   assert.ok(normal.dot(expected)>.999,`front ${normal.toArray()} expected ${expected.toArray()}; room dot ${normal.dot(roomward)}`);
   if(horizontal||Math.cos(rad(offset))>.999)assert.ok(normal.dot(roomward)>.999,'calibrated authored front faces the room');
   // Identify the three independent slots in the building/run frame.
   const centre=v.reduce((s,x)=>s.add(x),new THREE.Vector3()).divideScalar(3);
   const local=centre.applyAxisAngle(Y,-rad(b.rotation)).sub(new THREE.Vector3(7*.3048,0,11*.3048).applyAxisAngle(Y,-rad(b.rotation)));
   const along=local.x*f.along[0]-local.z*f.along[1];
   positions.add(Math.round(along/.3048/2));fronts++;
  }
  if(g!==object.geometry)g.dispose();
 }
 assert.ok(fronts>=6,'all first/middle/last front triangles survive');
 assert.ok(positions.size>=3,'first, middle and last slots are distinct');
 assert.equal(lodLeaves>0,spec.lod,'actual retained isLOD source path');
 return fronts;
}

const dirs=[['+X',[1,0]],['-X',[-1,0]],['+Y',[0,1]],['-Y',[0,-1]],['diagonal',[Math.SQRT1_2,Math.SQRT1_2]],['island','island']];
const smoke=config.smoke;
for(const authored of [0,90,180,270])for(const turn of [0,90,180,270])for(const anchor of ['none','down','back','gizmo'])for(const lod of [false,true])await fixture(authored,turn,anchor,lod);
// Verify the actual loading contract before exercising fitting and routing.
for(const spec of records){
 const source=await loadModel(spec.record.id,config.kit,undefined,{tier:'high',editor:false});
 assert.ok(source,'real imported model loaded '+spec.record.id);assert.equal(!!source.isLOD,spec.lod,spec.record.id);
 if(spec.lod){assert.equal(source.levels.length,3);assert.ok(source.levels[1].object.userData.modelOffset,'generated fullOffset path');}
 disposeObject(source);
}
const failures=[],table=new Map();let builds=0,checks=0;
for(const [name,direction] of (smoke?dirs.slice(0,1):config.islands?dirs.slice(-1):dirs))for(const side of ['left','right'])for(const type of direction==='island'?['range']:['fridge','range','microwave','laundry']){
 for(const spec of records)for(const adopted of [false,true]){
  const p=plan(direction,side,type,spec.record.id),b=p.buildings[0];
  assert.equal(runError(b,b.runs[0]),null,`${name} ${side} ${type} is a valid host`);
  let live=null,o;
  if(adopted){
   const empty=structuredClone(p);for(const e of empty.buildings[0].runs[0].elements){delete e.model;delete e.upper.model;}
   live=build(empty);await live.ready;
  }
  o=build(p);
  if(adopted){
   assert.equal(o.pendingFireplaceModels.size,3,'adoption happens before model installation');
   installOpeningPatch(live,o,new Set(['b:run:0']));
   assert.equal(live.pendingFireplaceModels.size,3,'all slots adopted into live model');
  }
  await o.ready;builds++;
  const key=[name,side,type,spec.lod?'LOD':'plain',adopted?'adopted':'cold',spec.anchor].join(' / ');
  const row=table.get(key)||{total:0,failed:0};row.total++;table.set(key,row);
  try{inspect(live||o,p,spec);checks+=3;}
  catch(error){row.failed++;if(failures.length<32)failures.push({key,authored:spec.authored,turn:spec.turn,error:error.message});}
  disposeObject(o.root);if(live)disposeObject(live.root);
 }
 console.log(`MATRIX progress ${name} ${side} ${type}: ${builds} builds`);
}
console.log('MATRIX table '+JSON.stringify([...table].map(([key,value])=>({key,...value}))));
console.log('MATRIX failures '+JSON.stringify(failures));
assert.deepEqual(failures,[]);
console.log(`PASS ${builds} real generator builds; ${checks} first/middle/last slot checks`);
"""

if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    sys.exit(run(DRIVER, {'kit': kit, 'smoke': '--smoke' in sys.argv, 'islands': '--islands' in sys.argv}, timeout=900))
