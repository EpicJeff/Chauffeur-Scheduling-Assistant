"""Executable kitchen geometry contract, on invented records only."""
import json
import sys
from pathlib import Path
from twin_live_node_rig import run

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r"""
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const {buildKitchenRuns}=await import(file('static/twin/kitchen_run_geometry.js'));
const {runCorners,runFrame,ELEMENT_TYPES}=await import(file('static/twin/kitchen_runs.js'));
const {keyInputs}=await import(file('static/twin/bake/key_inputs.js'));
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-4,`${a} != ${b}`);
function plan(elements=[{type:'base',width_in:36}],extra={}) {
 const outline=[[0,0],[32,0],[32,28],[0,28]];
 return {units:'ft',site:{terraces:[]},materials:{},buildings:[{id:'b',position:[0,0],base:0,materials:{},
  levels:[{id:'L',elevation:0,ceiling:9,outline}],rooms:[{id:'room',level:'L',polygon:outline}],
  walls:[{id:'south',level:'L',from:[0,0],to:[32,0],height:9,thickness:.5},
   {id:'west',level:'L',from:[0,28],to:[0,0],height:9,thickness:.5}],openings:[],items:[],fixtures:[],stairs:[],
  runs:[{id:'run:0',host:{wall:'south',side:'left'},at:20,elements,...extra}],
  roof:{sections:[]}}]};
}
async function build(p,tier='high',opts={}){const o=buildTwin(p,config.kit,tier,opts);await o.ready;return o;}
const source=(o,id='run:0')=>(o.pickObjects.get('b:'+id)?.userData.partObjects||[]).map(r=>r.object);
const slot=(o,s,id)=>source(o,id).filter(x=>x.userData.bakePart==='kitchen-run-'+s);
const verts=rows=>rows.flatMap(o=>{const p=o.geometry.attributes.position;return Array.from({length:p.count},(_,i)=>[p.getX(i),p.getY(i),-p.getZ(i)]);});
const tris=rows=>rows.reduce((s,o)=>s+(o.geometry.index?.count??o.geometry.attributes.position.count)/3,0);
const meshes=o=>{const rows=[];o.root.traverse(x=>{if(x.isMesh&&!x.layers.isEnabled(31))rows.push(x);});return rows;};
const countFronts=o=>source(o).reduce((n,x)=>n+(x.geometry.userData.kitchenFronts||0),0);
const volumeBounds=rows=>{const v=verts(rows);return [0,1,2].map(k=>[Math.min(...v.map(p=>p[k])),Math.max(...v.map(p=>p[k]))]);};
for(const [type,spec] of Object.entries(ELEMENT_TYPES))for(const variant of spec.variants.length?spec.variants:[null]){
 const o=await build(plan([{type,...(variant?{variant}:{})}]));
 assert.ok(source(o).length,`${type}/${variant} drawn`);
 const expected=type==='range'||type==='dishwasher'||type==='fridge'&&variant==='bare'?'appliance':'box';
 assert.ok(slot(o,expected).length,`${type}/${variant}: ${expected}`);
 assert.equal(o.pickObjects.get('b:run:0').userData.kind,'run');
 assert.equal(o.pickObjects.get('b:run:0').userData.parentPieceId,'room');
}
for(const door of ['slab','shaker','raised','glass'])for(const hardware of ['bar','knob','cup','none']){
 const p=plan(undefined,{style:{door,hardware,crown:true}}),hi=await build(p),lo=await build(p,'low');
 assert.equal(slot(hi,'hardware').length>0,hardware!=='none');assert.equal(slot(lo,'hardware').length,0);
 assert.ok(tris(slot(hi,'doors'))>=tris(slot(lo,'doors')));
 if(door!=='slab')assert.ok(tris(slot(hi,'doors'))>tris(slot(lo,'doors')));
 assert.equal(slot(hi,'glass').length>0,door==='glass');assert.equal(slot(lo,'glass').length,0);
}
// Door width threshold, three drawer fronts and the filler remain distinguishable.
for(const [width,n] of [[21,2],[22,4]])assert.equal(countFronts(await build(plan([{type:'base',width_in:width}]))),n+1);
assert.equal(countFronts(await build(plan([{type:'base',variant:'drawers',upper:{type:'none'}}]))),3);
for(const type of ['cabinet','glass','shelf','none','hood']){
 const o=await build(plan([{type:'cooktop',upper:{type}}]));
 assert.equal(slot(o,'glass').length>0,type==='glass');
 const upper=verts(slot(o,'doors')).filter(p=>p[1]>4.5+1e-4);
 assert.equal(upper.length>0,['cabinet','glass'].includes(type));
 if(type==='shelf')assert.ok(verts(slot(o,'box')).some(p=>Math.abs(p[1]-5.5)<1e-4),'open shelf every 12 inches');
 if(type==='hood')near(volumeBounds(slot(o,'appliance'))[1][0],5);
}
{
 const p=plan(undefined,{materials:{box:{id:'cabinet',color:'#112233'},doors:{id:'cabinet',color:'#223344'},
  counter:{id:'counter',color:'#334455'},backsplash:{id:'ceramic',color:'#445566'},hardware:{id:'stainless',color:'#556677'}}}),o=await build(p);
 for(const [s,color] of [['box','112233'],['doors','223344'],['counter','334455'],['backsplash','445566'],['hardware','556677']])assert.equal(slot(o,s)[0].material.color.getHexString(),color);
}
{
 const p=plan([{type:'base',width_in:24},{type:'dishwasher'},{type:'base',width_in:24},{type:'pantry'},{type:'base',width_in:24}]);
 const o=await build(p);assert.equal(slot(o,'counter')[0].geometry.userData.kitchenCounterSpans,2);
 const x=verts(slot(o,'counter')).map(p=>p[0]);assert.ok(Math.min(...x)<12);near(Math.max(...x),20);
}
{
 const p=plan([{type:'sink',width_in:48}]),b=p.buildings[0];
 b.openings=[{id:'win',kind:'window',wall:'south',at:18,width:2,sill:3.5,head:7}];
 const o=await build(p),upper=verts(slot(o,'doors')).filter(p=>p[1]>=4.5);
 assert.ok(upper.length);assert.ok(upper.every(p=>p[0]<=17.0001||p[0]>=18.9999),'upper cut at jambs');
 for(const [x,y] of verts(slot(o,'backsplash')).map(p=>[p[0],p[1]]))assert.ok(x<=17.0001||x>=18.9999||y<=3.5001,'backsplash stops at sill/jamb');
 near(Math.min(...verts(slot(o,'box')).map(p=>p[1])),0);assert.equal(slot(o,'red').length,0,'base runs under high sill');
 near(Math.min(...verts(slot(o,'appliance')).map(p=>p[1])),3-8/12);
}
{
 const p=plan([{type:'base',width_in:36}]),b=p.buildings[0];b.runs[0].at=2;
 const o=await build(p),f=runFrame(b,b.runs[0]);assert.ok(slot(o,'red').length);
 assert.ok(verts(slot(o,'red')).every(p=>p[0]<=f.start+1e-4),'only beyond wall end is red');
 assert.ok(verts(source(o).filter(x=>x.userData.bakePart!=='kitchen-run-red')).every(p=>p[0]>=f.start-1e-4));
 b.levels[0].ceiling=6; b.runs[0].at=10;
 const c=await build(p);assert.ok(verts(slot(c,'red')).every(p=>p[1]>=6-1e-4));
 assert.ok(verts(source(c).filter(x=>x.userData.bakePart!=='kitchen-run-red')).every(p=>p[1]<=6+1e-4));
}
for(const kind of ['door','sill','run','fireplace']){
 const p=plan(),b=p.buildings[0];
 if(kind==='door'||kind==='sill')b.openings=[{id:'cut',level:'L',wall:'south',kind:kind==='door'?'door':'window',at:18.5,width:1,sill:kind==='door'?0:2.5,head:7}];
 if(kind==='run')b.runs.push({id:'run:1',host:{wall:'south',side:'left'},at:18.5,elements:[{type:'base',width_in:12}]});
 if(kind==='fireplace')b.fireplaces=[{id:'fire:0',host:{wall:'south',side:'left'},at:18.5,width_ft:3}];
 const o=await build(p);assert.ok(slot(o,'red').length,kind+' fit has red');
 const v=verts(slot(o,'red')),lo=kind==='run'?17.5:kind==='fireplace'?17:18,hi=kind==='run'?18.5:kind==='fireplace'?20:19;
 assert.ok(v.every(p=>p[0]>=lo-1e-4&&p[0]<=hi+1e-4),kind+' red only within overlap');
 if(kind==='sill')assert.ok(v.every(p=>p[1]>=2.5-1e-4));
}
for(const style of ['blind','lazy_susan']){
 const p=plan([{type:'base',width_in:48}],{at:4.25,corners:{end:style}}),b=p.buildings[0];
 b.runs.push({id:'run:1',host:{wall:'west',side:'left'},at:25.75,elements:[{type:'base',width_in:48}]});
 const pair=runCorners(b)[0];assert.ok(pair);const o=await build(p);
 assert.equal(slot(o,'box')[0].geometry.userData.kitchenCorners,1);assert.equal(slot(o,'box','run:1')[0].geometry.userData.kitchenCorners||0,0);
 const [cx,cy]=pair.corner;
 near(Math.min(...verts(slot(o,'backsplash','run:1')).map(p=>p[2])),cy);
 for(const [id,sign] of [['run:0',1],['run:1',-1]]){
  const v=verts(slot(o,'counter',id));assert.ok(v.length);
  assert.ok(v.every(([x,y,z])=>sign*((x-cx)-(z-cy))>=-1e-4),'counter stays on its diagonal half');
  assert.ok(v.some(([x,y,z])=>Math.abs(x-cx-(z-cy))<1e-4&&x>cx+1),'counter meets diagonal');
 }
 // Each half owns exactly half the depth square at the counter top. Boundary
 // vertices alone would miss a hole, doubled face or backwards winding.
 const area=(id)=>{
  let total=0;for(const row of slot(o,'counter',id)){
   const g=row.geometry.index?row.geometry.toNonIndexed():row.geometry,v=verts([{geometry:g}]);
   for(let i=0;i<v.length;i+=3){const t=v.slice(i,i+3);if(!t.every(p=>Math.abs(p[1]-3)<1e-4))continue;
    let poly=t.map(p=>[p[0]-cx,p[2]-cy]);
    for(const [axis,val,sign] of [[0,0,1],[0,2.125,-1],[1,0,1],[1,2.125,-1]]){
     const out=[];for(let j=0;j<poly.length;j++){const a=poly[j],b=poly[(j+1)%poly.length],da=(a[axis]-val)*sign,db=(b[axis]-val)*sign;
      if(da>=-1e-6)out.push(a);if(da*db<0){const f=da/(da-db);out.push(a.map((v,k)=>v+f*(b[k]-v)));}}poly=out;
    }
    total+=Math.abs(poly.reduce((s,a,j)=>{const b=poly[(j+1)%poly.length];return s+a[0]*b[1]-b[0]*a[1];},0))/2;
   }if(g!==row.geometry)g.dispose();
  }return total;
 };
 near(area('run:0'),2.125**2/2);near(area('run:1'),2.125**2/2);
}
// The generator's material batch retains precise per-run picks at both tiers.
function kitchen(){
 const p=plan([{type:'base',width_in:21,upper:{type:'none'}},{type:'sink',width_in:36},{type:'dishwasher',upper:{type:'none'}},
  {type:'range'},{type:'base',variant:'drawers',width_in:24,upper:{type:'none'}},{type:'base',width_in:24,upper:{type:'none'}}],{at:13.5}),b=p.buildings[0];
 b.runs.push({id:'run:1',host:{wall:'west',side:'left'},at:25.75,
  elements:[{type:'base',width_in:24},{type:'fridge'},{type:'oven_tower'},{type:'pantry',width_in:24},{type:'base',width_in:24,upper:{type:'none'}}]});
 b.openings=[{id:'win',kind:'window',wall:'south',at:10.25,width:3,sill:3.5,head:7}];return p;
}
for(const tier of ['high','low']){
 const p=kitchen(),o=await build(p,tier,{editableLevel:'b:L'}),bare=structuredClone(p);bare.buildings[0].runs=[];
 const base=await build(bare,tier,{editableLevel:'b:L'});
 const rows=meshes(o).filter(x=>x.userData.snapRanges?.some(r=>r.kind==='run')||x.userData.kind==='run');
 assert.ok(rows.length<=7,'six slots plus dark');
 for(const id of ['run:0','run:1'])assert.ok(source(o,id).length);
 const doorCount=['run:0','run:1'].reduce((n,id)=>n+source(o,id).reduce((s,x)=>s+(x.geometry.userData.kitchenDoors||0),0),0);
 assert.equal(doorCount,20,'invented cost fixture has exactly 20 doors');
 const added=tris(meshes(o))-tris(meshes(base));assert.ok(added<4000,'kitchen triangle budget');
 // Run materials reuse scene Standard materials; no maps, defines or shader hooks are introduced by this builder.
 const textures=new Set(rows.flatMap(x=>Object.values(x.material).filter(v=>v?.isTexture)));
 assert.equal(textures.size,0);assert.ok(rows.every(x=>x.material.isMeshStandardMaterial));
 console.log('COST '+JSON.stringify({tier,draws:rows.length,triangles:added,newShaderPrograms:0,newTextureUnits:textures.size}));
}
{
 const {createPieceVisibility}=await import(file('static/twin/twin_visibility.js'));
 const {createVisibility,postParentId,existingPostIds}=await import(file('static/twin/editor/visibility.js'));
 const {createRoomSelection}=await import(file('static/twin/editor/selection.js'));
 const p=kitchen(),o=await build(p),b=p.buildings[0],rows=meshes(o).filter(x=>x.userData.snapRanges?.some(r=>r.kind==='run'));
 assert.equal(postParentId(b,'run:0'),'room');assert.ok(existingPostIds(p).includes('run:1'));
 const v=createVisibility({storage:null}),pick=o.pickObjects.get('b:run:0').userData;
 v.lock('room');assert.equal(v.isPickable(pick),false);v.unlock('room');assert.equal(v.isPickable(pick),true);
 v.lockKind('room');assert.equal(v.isPickable(pick),false);
 const before=rows.map(x=>Array.from(x.geometry.attributes.position.array)),mask=createPieceVisibility();
 mask.set(['run:0'],[]);mask.apply(o.root);
 assert.ok(rows.some((x,i)=>JSON.stringify(Array.from(x.geometry.attributes.position.array))!==JSON.stringify(before[i])),'one run hidden inside shared batch');
 mask.restore();rows.forEach((x,i)=>assert.deepEqual(Array.from(x.geometry.attributes.position.array),before[i]));
 const selection=createRoomSelection({view:{setSelection(){}},getPlan:()=>p,getModel:()=>p});
 selection.select({kind:'run',id:'run:0',building:'b',level:'L'});assert.equal(selection.current().kind,'run');
 selection.select(null);assert.equal(selection.current().id,'room');
}
// Kitchen slots are shared, so a patch replaces all affected run owners and
// must reproduce the cold build rather than duplicating its neighbours.
{
 const {structurePatch}=await import(file('static/twin/structure_patch.js'));
 const {buildStructurePatch}=await import(file('static/twin/twin_generator.js'));
 const {installOpeningPatch}=await import(file('static/twin/opening_patch.js'));
 const {createSkyCover,writeWeatherOpen}=await import(file('static/twin/sky/sky_cover.js'));
 const {fingerprintScene,diffFingerprints}=await import(file('static/twin/scene_parity.js'));
 const before=kitchen(),after=structuredClone(before);after.buildings[0].runs[0].style={door:'slab'};
 const scope=structurePatch(before.buildings[0],after.buildings[0]);assert.equal(scope.fallback,null);
 const live=await build(before,'high',{editableLevel:'b:L'}),cold=await build(after,'high',{editableLevel:'b:L'}),entry=live.buildings.get('b');
 const patch=buildStructurePatch(after,after.buildings[0],scope,config.kit,'high',{editableLevel:'b:L',reuseMaterials:entry.model.materials,slices:{}});await patch.ready;
 for(const [name,m] of [['live',live],['cold',cold],['patch',patch]])for(const x of meshes(m))assert.ok(Array.from(x.geometry.attributes.position.array).every(Number.isFinite),name+' has finite geometry '+JSON.stringify(x.userData.snapRanges?.map(r=>[r.pieceId,r.bakePart])));
 installOpeningPatch(entry.model,patch,new Set([...scope.owners].map(id=>'b:'+id)),{domains:entry.domains});
 writeWeatherOpen(live.root,createSkyCover(after,live.roofSurfaces));
 assert.deepEqual(diffFingerprints(fingerprintScene(live.root),fingerprintScene(cold.root)),[]);
}
// Real glTF loading exercises replacement, uniform fit, floor and run ownership.
{
 const savedFetch=globalThis.fetch,savedBase=window.chfBase;
 globalThis.ProgressEvent ||= class ProgressEvent extends Event {constructor(type,init={}){super(type,init);Object.assign(this,init);}};
 const g=new THREE.BoxGeometry(1,2,.5).translate(0,1,0).toNonIndexed(),pos=g.attributes.position.array,buf=Buffer.from(pos.buffer);
 const gltf=JSON.stringify({asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],
  meshes:[{primitives:[{attributes:{POSITION:0}}]}],buffers:[{uri:'data:application/octet-stream;base64,'+buf.toString('base64'),byteLength:buf.byteLength}],
  bufferViews:[{buffer:0,byteOffset:0,byteLength:buf.byteLength}],accessors:[{bufferView:0,componentType:5126,count:pos.length/3,type:'VEC3',min:[-.5,0,-.25],max:[.5,2,.25]}]});
 globalThis.fetch=async url=>{const u=typeof url==='string'?url:url?.url||String(url);
  if(u.includes('kitchen-fridge')||u.includes('kitchen-lod'))return new Response(gltf,{status:200,headers:{'content-type':'model/gltf+json'}});
  if(u.startsWith('data:'))return savedFetch(url);throw new Error('Unexpected appliance test fetch '+u);};
 window.chfBase='http://localhost/';
 try{
  const {rememberImport}=await import(file('static/twin/twin_library.js'));
  config.kit.manifest['kitchen-fridge']={kind:'model',files:{'kitchen-fridge.gltf':{}},size:[1,2,.5]};
  rememberImport({id:'kitchen-fridge',...config.kit.manifest['kitchen-fridge']});
  const p=plan([{type:'fridge',model:'kitchen-fridge',upper:{type:'none'}}]),o=await build(p);
  assert.equal(slot(o,'appliance').length,0,'Library replaces stainless body');
  assert.equal(slot(o,'hardware').length,0,'Library replaces procedural handles');
  assert.equal(slot(o,'model').length,1);assert.ok(!source(o).some(x=>x.userData.pendingImport));
  const v=verts(slot(o,'model')),bounds=[0,1,2].map(k=>[Math.min(...v.map(p=>p[k])),Math.max(...v.map(p=>p[k]))]);
  near(bounds[1][0],0);near(bounds[0][1]-bounds[0][0],(bounds[1][1]-bounds[1][0])/2);
  near(bounds[2][1]-bounds[2][0],(bounds[1][1]-bounds[1][0])/4);
  near((bounds[0][0]+bounds[0][1])/2,18.5);near((bounds[2][0]+bounds[2][1])/2,.25+15/12);
  assert.ok(bounds[1][1]<=70/12+1e-4);assert.equal(o.pickObjects.get('b:run:0').userData.kind,'run');
  const past=plan([{type:'fridge',model:'kitchen-fridge',upper:{type:'none'}}],{at:2}),over=await build(past);
  assert.ok(slot(over,'red').length);assert.ok(verts(slot(over,'red')).every(p=>p[0]<=.25+1e-4));
  const lodId='import-kitchen-lod',record={kind:'model',model:'model.gltf',files:{'model.gltf':{},'lod1.glb':{},'lod2.glb':{}},
   size:[1,2,.5],lods:[{name:'lod1.glb',triangles:12},{name:'lod2.glb',triangles:12}]};
  config.kit.manifest[lodId]=record;rememberImport({id:lodId,...record});
  const lodPlan=plan([{type:'fridge',model:lodId,upper:{type:'none'}}],{at:2}),lod=await build(lodPlan,'high',{viewing:true});
  let hasLod=false;lod.root.traverse(x=>{if(x.isLOD)hasLod=true;});assert.ok(hasLod,'Library LOD hierarchy retained');
  assert.ok(slot(lod,'model').length);assert.ok(slot(lod,'red').length);
  assert.ok(source(lod).every(x=>x.userData.kind==='run'));assert.ok(verts(slot(lod,'red')).every(p=>p[0]<=.25+1e-4));
 }finally{globalThis.fetch=savedFetch;window.chfBase=savedBase;g.dispose();}
}
// Two late appliances share a run owner, with separate pending identities. A
// structure patch adopts both jobs and cancels the jobs on the former owner.
{
 const savedFetch=globalThis.fetch,savedBase=window.chfBase,nativeTimeout=globalThis.setTimeout;
 const g=new THREE.BoxGeometry(1,2,.5).translate(0,1,0).toNonIndexed(),pos=g.attributes.position.array,buf=Buffer.from(pos.buffer);
 const gltf=JSON.stringify({asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{attributes:{POSITION:0}}]}],
  buffers:[{uri:'data:application/octet-stream;base64,'+buf.toString('base64'),byteLength:buf.byteLength}],bufferViews:[{buffer:0,byteOffset:0,byteLength:buf.byteLength}],
  accessors:[{bufferView:0,componentType:5126,count:pos.length/3,type:'VEC3',min:[-.5,0,-.25],max:[.5,2,.25]}]});
 let release;const gate=new Promise(r=>release=r);
 globalThis.fetch=async url=>{const u=typeof url==='string'?url:url?.url||String(url);if(u.includes('kitchen-late')){await gate;return new Response(gltf,{status:200,headers:{'content-type':'model/gltf+json'}});}if(u.startsWith('data:'))return savedFetch(url);throw new Error('Unexpected late appliance fetch');};
 window.chfBase='http://localhost/';globalThis.setTimeout=(fn,ms,...args)=>nativeTimeout(fn,ms===15000?15:ms,...args);
 try{
  const {rememberImport}=await import(file('static/twin/twin_library.js'));
  const id='kitchen-late';config.kit.manifest[id]={kind:'model',files:{'kitchen-late.gltf':{}},size:[1,2,.5]};rememberImport({id,...config.kit.manifest[id]});
  const p=plan([{type:'fridge',model:id,upper:{type:'none'}},{type:'dishwasher',model:id,upper:{type:'none'}}]);
  const live=await build(p),entry=live.buildings.get('b');assert.equal(entry.model.pendingFireplaceModels.size,2);
  const after=structuredClone(p);after.buildings[0].runs[0].at=18;
  const {structurePatch}=await import(file('static/twin/structure_patch.js'));
  const {buildStructurePatch}=await import(file('static/twin/twin_generator.js'));
  const {installOpeningPatch}=await import(file('static/twin/opening_patch.js'));
  const scope=structurePatch(p.buildings[0],after.buildings[0]);
  const patch=buildStructurePatch(after,after.buildings[0],scope,config.kit,'high',{reuseMaterials:entry.model.materials,slices:{}});await patch.ready;
  assert.equal(patch.pendingFireplaceModels.size,2);
  installOpeningPatch(entry.model,patch,new Set([...scope.owners].map(id=>'b:'+id)),{domains:entry.domains});
  assert.equal(entry.model.pendingFireplaceModels.size,2);assert.equal(patch.pendingFireplaceModels.size,0);
  release();for(let i=0;i<20&&entry.model.pendingFireplaceModels.size;i++)await new Promise(r=>nativeTimeout(r,20));
  assert.equal(entry.model.pendingFireplaceModels.size,0);
  const models=entry.model.pickObjects.get('b:run:0').userData.partObjects.filter(p=>p.object.userData.bakePart==='kitchen-run-model'&&!p.object.userData.pendingImport);
  assert.equal(models.length,2);assert.ok(!(entry.model.pieces.get('b:run:0')||[]).some(x=>x.userData.pendingImport));
  assert.ok(!entry.model.pickObjects.get('b:run:0').userData.partObjects.some(p=>p.object.userData.pendingImport));
 }finally{release();globalThis.fetch=savedFetch;globalThis.setTimeout=nativeTimeout;window.chfBase=savedBase;g.dispose();}
}
{
 const p=plan(),stamp=p=>keyInputs({plan:p}).generator;
 assert.ok(stamp(p).includes('+runs-1'));
 for(const state of ['ghost','proposal']){p.buildings[0].runs[0].state=state;assert.ok(!stamp(p).includes('+runs-1'));}
 delete p.buildings[0].runs[0].state;p.buildings[0].runs[0].host.wall='lost';assert.ok(!stamp(p).includes('+runs-1'));
 p.buildings[0].runs=[];assert.ok(!stamp(p).includes('+runs-1'));
}
console.log('PASS kitchen elements, styles, tiers, windows, corners, overruns, batching, picks and bake stamp');
"""

if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    sys.exit(run(DRIVER, {'kit': kit}))
