"""Execute room fireplace geometry on invented rooms, including wall cuts."""
import json
import sys
from pathlib import Path
from twin_live_node_rig import run

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r"""
const {buildTwin, ROOF_THICKNESS} = await import(file('static/twin/twin_generator.js'));
const {roomFireplaceFrame} = await import(file('static/twin/room_fireplaces.js'));
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-4,`${a} != ${b}`);
function plan(placement='breast', exterior=false, vaulted=false) {
 const b={id:'b',position:[0,0],base:0,materials:{},
  levels:[{id:'L',elevation:3,ceiling:9,outline:[[0,0],[20,0],[20,16],[0,16]]}],
  rooms:[{id:'room',level:'L',flat_ceiling:!vaulted,polygon:[[0,0],[20,0],[20,16],[0,16]],wall_material:{color:'#123456'}}],
  walls:[{id:'host',level:'L',from:[0,0],to:[20,0],exterior,height:9,thickness:.5}],
  openings:[],items:[],fixtures:[],stairs:[],
  fireplaces:[{id:'fire:0',host:{wall:'host',side:'left'},at:10,placement,mantel:{},hearth:{},fire:{on:true}}],
  roof:{sections:[{id:'roof',level:'L',kind:'gable',ridge:'y',rect:[0,0,20,16],plate:12,pitch:6,overhang:1}]}};
 return {units:'ft',site:{terraces:[]},materials:{},buildings:[b]};
}
async function build(p,opts={}) {const o=buildTwin(p,config.kit,'high',{editableLevel:'b:L',...opts});await o.ready;return o;}
const objects=o=>(o.pickObjects.get('b:fire:0')?.userData.partObjects||[]).map(p=>p.object).filter(x=>x.isMesh&&!x.layers.isEnabled(31));
const vertices=rows=>rows.flatMap(o=>{const p=o.geometry.attributes.position;return Array.from({length:p.count},(_,i)=>[p.getX(i),-p.getZ(i),p.getY(i)]);});
const part=(o,s)=>objects(o).filter(x=>x.userData.bakePart===`room-fireplace-${s}`);
// Review regressions run independently so a red geometry case cannot mask another.
const regressions=[];
async function regression(name,fn){try{await fn();console.log('PASS '+name);}catch(e){regressions.push(name+': '+e.stack);}}
await regression('model lining is never outside siding',async()=>{
 const p=plan('flush',true);p.buildings[0].fireplaces[0].model='unavailable-insert';
 const o=await build(p),v=vertices(part(o,'outside'));
 assert.ok(!v.some(([x,y,z])=>x>8&&x<12&&y>-.84&&y<.51&&z>=3&&z<=6),'Outside enters firebox opening');
});
for(const [ridge,overhang,vaulted] of [['x',1,false],['x',2,false],['y',1,true]])await regression(`independent chase ${ridge}/${overhang}/${vaulted}`,async()=>{
 const p=plan('flush',true,vaulted),b=p.buildings[0];Object.assign(b.roof.sections[0],{ridge,overhang});
 // Smooth finish isolates the prism from its intentionally proud battens.
 b.fireplaces[0].materials={outside:{color:'#abcdef'}};
 const o=await build(p),v=vertices(part(o,'outside')),under=(x,y)=>12+(ridge==='x'?Math.min(y,16-y):Math.min(x,20-x))*.5-ROOF_THICKNESS*Math.sqrt(1.25);
 assert.ok(v.length);
 for(const [x,y,z] of v){
  assert.ok(y<=1e-4,'chase sides end at outside wall face');
  const roofAbove=y>=-overhang-1e-5;
  assert.ok(z<=Math.min(12,roofAbove?under(x,y):12)+1e-4,`chase pierces roof at ${x},${y},${z}`);
 }
 o.root.updateMatrixWorld(true);
 // Probe the whole top, including either side of the eave boundary: a single
 // connected solid runs from foundation to min(wall top, actual underside).
 for(const y of [-1.99,-1.51,-1.01,-.99,-.51,-.01]){
  const ray=new THREE.Raycaster(new THREE.Vector3(10*FT,20*FT,-y*FT),new THREE.Vector3(0,-1,0));
  const hit=ray.intersectObjects(part(o,'outside'),false)[0];assert.ok(hit,'missing chase top at '+y);
  const top=Math.min(12,y>=-overhang?under(10,y):12+(under(10,-overhang)-12)*(y+2)/(2-overhang));near(hit.point.y/FT,top);
  const sideRay=new THREE.Raycaster(new THREE.Vector3(5*FT,(top-.02)*FT,-y*FT),new THREE.Vector3(1,0,0));
  assert.ok(sideRay.intersectObjects(part(o,'outside'),false).length,'gap below chase top');
 }
 // The interior body reaches the same roof plane at the shared wall boundary.
 const top=12-ROOF_THICKNESS*Math.sqrt(1.25);
 if(ridge==='x')assert.ok(vertices(part(o,'upper')).some(([x,y,z])=>Math.abs(y)<1e-4&&Math.abs(z-top)<1e-4),'body/chase roof seam');
});
await regression('flush surround is proud beside and above opening',async()=>{
 const o=await build(plan('flush',true));o.root.updateMatrixWorld(true);
 for(const [x,z] of [[7.5,4.5],[10,6.3],[10,9]]){
  const ray=new THREE.Raycaster(new THREE.Vector3(x*FT,z*FT,-3*FT),new THREE.Vector3(0,0,1));
  const hits=ray.intersectObjects(o.root.children,true).filter(h=>h.object.isMesh&&!h.object.layers.isEnabled(31)&&!h.object.userData.effectFixture);
  assert.ok(hits.length);near(-hits[0].point.z/FT,.515);
  assert.ok(hits[0].object.userData.kind==='room_fireplace'||hits[0].object.userData.snapRanges?.some(r=>r.kind==='room_fireplace'));
 }
});
await regression('legacy exterior T wall trims mantel',async()=>{
 const p=plan('breast',true),b=p.buildings[0];b.fireplaces[0].at=10.25;
 b.walls.push({id:'tee',level:'L',from:[7,.5],to:[7,8],height:9,thickness:.5});
 near(Math.min(...vertices(part(await build(p),'mantel')).map(p=>p[0])),7.25);
});
await regression('breast omits buried outside draw',async()=>{
 const o=await build(plan());assert.equal(part(o,'outside').length,0);
 assert.equal((o.pieces.get('b:fire:0')||[]).filter(x=>x.isMesh&&!x.layers.isEnabled(31)).length,4);
});
await regression('thick flush chase has no battens in wall',async()=>{
 const p=plan('flush',true);p.buildings[0].walls[0].thickness=.75;
 const o=await build(p),v=vertices(part(o,'outside'));assert.ok(v.length);
 assert.ok(v.every(p=>p[1]<=1e-4),'Outside batten inside wall thickness');
});
await regression('room bodies retain sloped roof caps facing toward the host',async()=>{
 for(const placement of ['breast','flush']){
  const p=plan(placement,placement==='flush',true);p.buildings[0].roof.sections[0].ridge='x';
  const o=await build(p),y=placement==='flush'?.3:1;o.root.updateMatrixWorld(true);
  const ray=new THREE.Raycaster(new THREE.Vector3(10*FT,30*FT,-y*FT),new THREE.Vector3(0,-1,0));
  const hit=ray.intersectObjects(part(o,'upper'),false)[0];assert.ok(hit,'missing sloped cap '+placement);
  near(hit.point.y/FT,12+y*.5-ROOF_THICKNESS*Math.sqrt(1.25));
 }
});
await regression('uncovered flush chase stops at wall top',async()=>{
 const p=plan('flush',true);p.buildings[0].roof.sections=[];
 const v=vertices(part(await build(p),'outside'));assert.ok(v.length);near(Math.max(...v.map(p=>p[2])),12);
});
assert.deepEqual(regressions,[]);
for(const placement of ['breast','flush']) {
 const p=plan(placement,placement==='flush'),saved=structuredClone(p),o=await build(p),rows=objects(o);
 assert.ok(rows.length,'room fireplace has real meshes');assert.deepEqual(p,saved,'virtual opening does not mutate plan');
 const proxy=o.pickObjects.get('b:fire:0');assert.ok(proxy);assert.equal(proxy.userData.kind,'room_fireplace');
 assert.equal(proxy.userData.pieceId,'fire:0');assert.equal(proxy.userData.parentPieceId,'room');
 for(const row of rows) {assert.equal(row.userData.kind,'room_fireplace');assert.equal(row.userData.levelId,'L');}
 const v=vertices(rows),frame=roomFireplaceFrame(p.buildings[0],p.buildings[0].fireplaces[0]);
 near(Math.max(...v.map(p=>p[2])),12);
 if(placement==='breast') {near(Math.min(...v.map(p=>p[2])),3);assert.ok(v.every(p=>p[1]>=frame.face[1]-1e-4));
  near(Math.max(...vertices(part(o,'upper')).map(p=>p[1])),frame.face[1]+2);
  assert.equal(part(o,'upper')[0].material.color.getHexString(),'123456');
 } else {
  const outside=vertices(part(o,'outside'));assert.ok(outside.length);assert.ok(Math.min(...outside.map(p=>p[2]))<3,'chase reaches foundation');
  assert.ok(Math.min(...outside.map(p=>p[1]))<=-2,'2 ft chase plus siding battens');near(Math.max(...outside.map(p=>p[2])),12);
  // A ray from the opening front reaches its firebox, never host wall material.
  const ray=new THREE.Raycaster(new THREE.Vector3(10*FT,4.5*FT,-3*FT),new THREE.Vector3(0,0,1));
  o.root.updateMatrixWorld(true);
  const hits=ray.intersectObjects(o.root.children,true).filter(h=>h.object.isMesh&&!h.object.layers.isEnabled(31)&&!h.object.userData.effectFixture);
  assert.ok(hits.length);assert.ok(hits[0].object.userData.kind==='room_fireplace' || hits[0].object.userData.snapRanges?.some(r=>r.kind==='room_fireplace'));
  const bare=structuredClone(p);bare.buildings[0].fireplaces=[];const before=await build(bare);
  const hostRows=out=>(out.pieces.get('b:host')||[]).filter(x=>x.isMesh&&!x.layers.isEnabled(31));
  const probe=out=>ray.intersectObjects(hostRows(out),false).filter(h=>h.distance<3.25*FT);
  before.root.updateMatrixWorld(true);assert.ok(probe(before).length);assert.equal(probe(o).length,0,'wall opening cut');
 }
 const triangles=rows.reduce((n,x)=>n+(x.geometry.index?.count??x.geometry.attributes.position.count)/3,0);
 const draws=(o.pieces.get('b:fire:0')||[]).filter(x=>x.isMesh&&!x.layers.isEnabled(31)).length;
 const fire=[];o.root.traverse(x=>{if(x.isMesh&&x.userData.effectFixture)fire.push(x);});
 const fireTriangles=fire.reduce((n,x)=>n+(x.geometry.index?.count??x.geometry.attributes.position.count)/3,0);
 console.log(`COST ${placement}: draws=${draws} slotParts=${rows.length} triangles=${triangles} fireDraws=${fire.length} fireTriangles=${fireTriangles} newPrograms=0`);
 assert.equal(draws,placement==='breast'?4:5);assert.equal(triangles,placement==='breast'?88:272);
 assert.equal(fire.length,2,'shared flame and ember draws');
}
{
 const p=plan('breast',false,true),o=await build(p),v=vertices(part(o,'upper'));
 assert.ok(Math.max(...v.map(p=>p[2]))>12,'vault follows roof above level ceiling');
 const tops=v.filter(p=>p[2]>12.01);assert.ok(tops.length);
 for(const [x,y,z] of tops)near(z,12+Math.min(x,20-x)*.5-ROOF_THICKNESS*Math.sqrt(1.25));
}
{
 const p=plan(),b=p.buildings[0];b.fireplaces[0].at=3.25;
 b.walls.push({id:'corner',level:'L',from:[0,0],to:[0,16],height:9,thickness:.5});
 const o=await build(p),v=vertices(part(o,'mantel'));near(Math.min(...v.map(p=>p[0])),.25);near(Math.max(...v.map(p=>p[0])),6.25+2/12);
}
{
 const p=plan('breast',true),b=p.buildings[0];b.fireplaces[0].at=3.5;
 b.walls.push({id:'corner',level:'L',from:[0,0],to:[0,16],height:9,thickness:.5,exterior:true});
 const o=await build(p),v=vertices(part(o,'mantel'));near(Math.min(...v.map(p=>p[0])),.5);
 // A T wall meeting the middle of a host constrains the same room face.
 const t=plan();t.buildings[0].fireplaces[0].at=10.25;
 t.buildings[0].walls.push({id:'tee',level:'L',from:[7,0],to:[7,8],height:9,thickness:.5});
 near(Math.min(...vertices(part(await build(t),'mantel')).map(p=>p[0])),7.25);
}
for(const state of ['ghost','proposal','invalid']) {const p=plan();if(state==='invalid')p.buildings[0].fireplaces[0].host.wall='missing';else p.buildings[0].fireplaces[0].state=state;
 const o=await build(p);assert.equal(objects(o).length,0);}
// Flat rooms also work with no roof cells, and may set a lower room ceiling.
for(const ceiling of [undefined,7]){
 const p=plan(),b=p.buildings[0];b.roof.sections=[];b.rooms[0].floor_offset_ft=.5;
 if(ceiling!==undefined)b.rooms[0].ceiling=ceiling;
 const o=await build(p),v=vertices(objects(o));near(Math.min(...v.map(p=>p[2])),3.5);near(Math.max(...v.map(p=>p[2])),3+(ceiling??9));
}
// Real glTF loading exercises the shared fit, pending placeholder and fire point.
{
 const savedFetch=globalThis.fetch,savedBase=window.chfBase,nativeTimeout=globalThis.setTimeout;
 globalThis.ProgressEvent ||= class ProgressEvent extends Event {constructor(type,init={}){super(type,init);Object.assign(this,init);}};
 const g=new THREE.BoxGeometry(1,.8,.4).translate(0,.4,0).toNonIndexed(),pos=g.attributes.position.array,buf=Buffer.from(pos.buffer);
 const gltf=JSON.stringify({asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],
  meshes:[{primitives:[{attributes:{POSITION:0}}]}],buffers:[{uri:'data:application/octet-stream;base64,'+buf.toString('base64'),byteLength:buf.byteLength}],
  bufferViews:[{buffer:0,byteOffset:0,byteLength:buf.byteLength}],accessors:[{bufferView:0,componentType:5126,count:pos.length/3,type:'VEC3',min:[-.5,0,-.2],max:[.5,.8,.2]}]});
 let release;const gate=new Promise(r=>release=r);
 globalThis.fetch=async url=>{if((typeof url==='string'?url:url?.url||String(url)).includes('room-insert')){await gate;return new Response(gltf,{status:200,headers:{'content-type':'model/gltf+json'}});}if((typeof url==='string'?url:url?.url||String(url)).startsWith('data:'))return savedFetch(url);throw new Error('Unexpected model test fetch');};
 window.chfBase='http://localhost/';globalThis.setTimeout=(fn,ms,...args)=>nativeTimeout(fn,ms===15000?15:ms,...args);
 try{
  const p=plan('flush',true);p.buildings[0].fireplaces[0].model='room-insert';
  config.kit.manifest['room-insert']={kind:'model',files:{'room-insert.gltf':{}},size:[1,.8,.4],
   anchors:[{id:'logs',kind:'effect',effect:'fire',at:[-.25,.15,0],to:[.25,.15,0]}]};
  const {rememberImport}=await import(file('static/twin/twin_library.js'));
  rememberImport({id:'room-insert',...config.kit.manifest['room-insert']});
  const o=await build(p);assert.equal(o.buildings.get('b').model.pendingFireplaceModels.size,1);
  assert.ok((o.pieces.get('b:fire:0')||[]).some(x=>x.userData.pendingImport),'pending placeholder');
  release();
  for(let i=0;i<50&&!o.fireplaceModelFrames.has('b:fire:0');i++)await new Promise(r=>nativeTimeout(r,10));
  assert.ok(o.fireplaceModelFrames.has('b:fire:0'));assert.equal(o.buildings.get('b').model.pendingFireplaceModels.size,0);
  assert.ok(!(o.pieces.get('b:fire:0')||[]).some(x=>x.userData.pendingImport));
  assert.equal(o.effects.fixtures.length,1);assert.equal(o.effects.fixtures[0].fixture.id,'fire:0#logs');
 }finally{release();globalThis.fetch=savedFetch;globalThis.setTimeout=nativeTimeout;window.chfBase=savedBase;g.dispose();}
}
// Structural patches include room bodies and the former/new virtual wall cuts.
{
 const {structurePatch,installPatchCover}=await import(file('static/twin/structure_patch.js'));
 const {createSkyCover,writeWeatherOpen}=await import(file('static/twin/sky/sky_cover.js'));
 const {buildStructurePatch}=await import(file('static/twin/twin_generator.js'));
 const {installOpeningPatch}=await import(file('static/twin/opening_patch.js'));
 const before=plan('flush',true),after=structuredClone(before);after.buildings[0].fireplaces[0].at=12;
 const scope=structurePatch(before.buildings[0],after.buildings[0]);assert.ok(scope);assert.equal(scope.fallback,null);
 assert.ok(scope.owners.has('fire:0'));assert.ok(scope.walls.has('host'));
 const live=await build(before),cold=await build(after),entry=live.buildings.get('b');
 const patch=buildStructurePatch(after,after.buildings[0],scope,config.kit,'high',{editableLevel:'b:L',reuseMaterials:entry.model.materials,slices:{}});
 await patch.ready;
 assert.ok(patch.pickObjects.has('b:fire:0'));
 const keys=new Set([...scope.owners].map(id=>'b:'+id));installOpeningPatch(entry.model,patch,keys,{domains:entry.domains});
 const {fingerprintScene,diffFingerprints}=await import(file('static/twin/scene_parity.js'));
 installPatchCover(live.roofSurfaces.get('b'),patch.roofSurfaces.get('b'),keys);
 writeWeatherOpen(live.root,createSkyCover(after,live.roofSurfaces));
 const opts={skip:o=>o.userData.effectFixture};
 const diffs=diffFingerprints(fingerprintScene(live.root,opts),fingerprintScene(cold.root,opts));assert.deepEqual(diffs,[]);
}
console.log('PASS room geometry, ceilings, chase, cut, picks, materials, ends, skips and costs');
"""

if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    sys.exit(run(DRIVER, {'kit': kit}))
