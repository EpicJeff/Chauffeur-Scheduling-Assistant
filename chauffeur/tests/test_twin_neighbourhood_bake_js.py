"""Real buildTwin source bake, exterior filters, ownership and demo timings."""
import json
from pathlib import Path
import sys
from test_twin_neighbourhood_types_js import ROOT, LOADER, fixtures
from twin_editor_dom import run_node

DRIVER = LOADER + r"""
const THREE=await import('three');
const {buildTwin,buildingKey}=await import(file('static/twin/twin_generator.js'));
const R=await import(file('static/twin/twin_roof.js'));
globalThis.trackTwin=t=>{
 globalThis.bakedTwin=t;
 t.ready=t.ready.then(()=>{
  const geometries=new Set(),materials=new Set();
  t.root.traverse(o=>{if(o.geometry)geometries.add(o.geometry);for(const m of [].concat(o.material||[]))materials.add(m);});
  for(const m of t.materials.values())materials.add(m);
  const counts={g:0,m:0,geometries:geometries.size,materials:materials.size};
  for(const g of geometries)g.addEventListener('dispose',()=>counts.g++);
  for(const m of materials)m.addEventListener('dispose',()=>counts.m++);
  t.disposeCounts=counts;
  globalThis.abortAfterReady?.abort();
 });
 return t;
};
registerHooks({resolve(spec,ctx,next){
 if(spec==='../twin_generator.js'&&ctx.parentURL.endsWith('/neighbourhood/bake.js'))return {url:'data:text/javascript,'+encodeURIComponent(`export * from '${file('static/twin/twin_generator.js')}';import {buildTwin as build} from '${file('static/twin/twin_generator.js')}';export function buildTwin(...args){return globalThis.trackTwin(build(...args));}`),shortCircuit:true};
 return next(spec,ctx);
}});
const {bakeType,extractExterior,SLOTS}=await import(file('static/twin/neighbourhood/bake.js'));
const kit=input.kit;
const tri=g=>(g?.index?.count||g?.attributes.position.count||0)/3;
const sum=s=>Object.values(s||{}).reduce((n,g)=>n+tri(g),0);
const failures=[];
function verify(check){try{check();}catch(error){failures.push(error.message);}}
function quality(b,label){
 assert.equal(b.lods,undefined,`${label} obsolete LODs removed`);
 assert.equal(b.stats.simplify_ms,0);
 for(const [key,g]of Object.entries(b.source)){
  assert.deepEqual(b.slots[key],g.userData.slot);
  assert.ok(Object.values(SLOTS.high).includes(b.slots[key].slot)||b.slots[key].slot==='walls');
  assert.ok(b.slots[key].id&&b.slots[key].role);
  assert.equal(b.stats.triangles.A[key],tri(g));assert.equal(b.stats.triangles.source[key],tri(g));
 }
}
const slotGeometry=(slots,slot)=>Object.values(slots).find(g=>g.userData.slot.slot===slot);
function continuity(slots,plan,label){
 const building=plan.buildings[0],ft=.3048;
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
 const meshes=Object.values(slots).filter(g=>['cladding','walls','trim','foundation'].includes(g.userData.slot.slot)).map(g=>new THREE.Mesh(g,material));
 const roofs=Object.values(slots).filter(g=>g.userData.slot.slot==='roof').map(g=>new THREE.Mesh(g,material));
 const sections=R.tuckedSections(R.mitredSections(R.joinedSections(building.roof.sections)),building.levels,building.roof.sections);
 // Include the middle and both sides of every structural rim, as well as
 // regular 10 cm height samples from the foundation top to the top plate.
 try{for(const level of building.levels){
 const outline=level.outline,sign=Math.sign(outline.reduce((n,a,i)=>{const b=outline[(i+1)%outline.length];return n+a[0]*b[1]-a[1]*b[0];},0));
 for(let edge=0;edge<outline.length;edge++){
  const a=outline[edge],b=outline[(edge+1)%outline.length],length=Math.hypot(b[0]-a[0],b[1]-a[1]),dx=(b[0]-a[0])/length,dy=(b[1]-a[1])/length;
  // Eight vertical wall piers per edge, distributed over the clear runs.
  // Deliberate door/window apertures are not missing wall skin.
  let runs=[[.1,length-.1]];
  for(const o of building.openings.filter(o=>o.wall===`${level.id}:w${edge}`)){
   const wall=building.walls.find(w=>w.id===o.wall),at=o.at+(wall.from[0]-a[0])*dx+(wall.from[1]-a[1])*dy;
   const lo=at-o.width/2-.15,hi=at+o.width/2+.15;
   runs=runs.flatMap(([a,b])=>[[a,Math.min(b,lo)],[Math.max(a,hi),b]].filter(([a,b])=>b-a>.01));
  }
  const clear=runs.reduce((n,[a,b])=>n+b-a,0);assert.ok(clear>0,`${label} edge ${edge} has clear wall piers`);
  for(let sample=0;sample<8;sample++){
   let distance=clear*(sample+.5)/8,along;
   for(const [a,b]of runs){if(distance<=b-a){along=a+distance;break;}distance-=b-a;}
   const outward=new THREE.Vector3(sign*dy,0,sign*dx),inward=outward.clone().negate();
   const origin=new THREE.Vector3((a[0]+dx*along)*ft,0,-(a[1]+dy*along)*ft).addScaledVector(outward,.3);
   const x=a[0]+dx*along,y=a[1]+dy*along;
   const top=Math.min(level.elevation+level.ceiling,R.lowestRoofAbove(sections,x,y,level.elevation)??Infinity),bottom=level.elevation;
   const heights=[bottom*ft,top*ft-.001,top*ft,...Array.from({length:Math.ceil((top-bottom)*ft/.1)},(_,i)=>bottom*ft+i*.1+.001),...building.levels.slice(1).flatMap(l=>[l.elevation-.79,l.elevation-.4,l.elevation-.01].map(y=>y*ft))].filter(y=>y>=bottom*ft&&y<=top*ft);
   for(const height of heights){origin.y=height;const ray=new THREE.Raycaster(origin,inward,0,.3+.5*ft+.05);
    // At intersecting lower roofs the sloped slab occupies the last .25 ft
    // of the contact. Require wall skin below it and a closed shell through it.
    assert.ok(ray.intersectObjects(meshes,false).length||height>=(top-.25)*ft&&ray.intersectObjects(roofs,false).length,`${label} ${level.id} edge ${edge} line ${sample} at ${height.toFixed(4)}m has a wall hole`);
   }
  }
 }}}finally{material.dispose();}
}
function roofContinuity(slots,plan,label){
 const b=plan.buildings[0],sections=R.tuckedSections(R.mitredSections(R.joinedSections(b.roof.sections)),b.levels,b.roof.sections),ft=.3048;
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide}),meshes=Object.values(slots).filter(g=>g.userData.slot.slot==='roof').map(g=>new THREE.Mesh(g,material));
 try{for(const s of sections)for(let i=1;i<8;i++)for(let j=1;j<8;j++){
  const x=s.rect[0]+(s.rect[2]-s.rect[0])*i/8,y=s.rect[1]+(s.rect[3]-s.rect[1])*j/8,h=R.heightAt(sections,x,y);
  if(h===null)continue;
  const hits=new THREE.Raycaster(new THREE.Vector3(x*ft,(h+2)*ft,-y*ft),new THREE.Vector3(0,-1,0),0,4*ft).intersectObjects(meshes,false);
  assert.ok(hits.length,`${label} roof hole at ${x},${y}`);
  assert.ok(Math.abs(hits[0].point.y/ft-h)<.4,`${label} roof penetrates the joined envelope at ${x},${y}`);
 }}finally{material.dispose();}
}
const release=b=>{
 const counts=new Map();
 for(const s of [b.source])for(const g of Object.values(s||{}))if(!counts.has(g)){
  counts.set(g,0);g.addEventListener('dispose',()=>counts.set(g,counts.get(g)+1));
 }
 b.dispose();b.dispose();
 for(const count of counts.values())assert.equal(count,1,'source disposed exactly once');
};
const checkReleased=()=>{const c=globalThis.bakedTwin.disposeCounts;assert.equal(c.g,c.geometries);assert.equal(c.m,c.materials);assert.ok(globalThis.bakedTwin.root.userData.disposed);};
// Every high role has an explicit low mapping; unknown/interior roles fail closed.
for(const role of Object.keys(SLOTS.high))assert.ok(Object.values(SLOTS.low).includes(SLOTS.low[role]),role);
const root=new THREE.Group(),mats=[],geos=[];
function box(role,size=1,data={},parent=root){const g=new THREE.BoxGeometry(size,size,size),m=new THREE.MeshStandardMaterial({name:role}),o=new THREE.Mesh(g,m);Object.assign(o.userData,data);parent.add(o);mats.push(m);geos.push(g);return o;}
box('siding').position.x=5;box('roof');box('interior_wall');box('floor');box('ceiling');box('unknown');box('trim',.299);box('trim',.3);
box('siding',1,{kind:'room'});box('siding',1,{kind:'wall',pieceId:'inside'});
box('door',1,{kind:'opening',pieceId:'inside-door',buildingId:'b'});
const yard=new THREE.Group();yard.name='site';root.add(yard);box('siding',1,{},yard);
const instances=new THREE.InstancedMesh(new THREE.BoxGeometry(),new THREE.MeshStandardMaterial({name:'siding'}),1);root.add(instances);
root.updateMatrixWorld(true);
const plan={buildings:[{id:'b',walls:[{id:'inside',exterior:false}],openings:[{id:'inside-door',wall:'inside'}]}]};
const shell=extractExterior({root},plan,'high');
assert.deepEqual(Object.values(shell).map(g=>g.userData.slot.slot).sort(),['cladding','roof','trim']);
assert.equal(tri(slotGeometry(shell,'cladding')),12);assert.equal(tri(slotGeometry(shell,'trim')),12);assert.ok(slotGeometry(shell,'cladding').attributes.position.array.some(x=>x>4));
for(const g of Object.values(shell)){assert.deepEqual(Object.keys(g.attributes).sort(),['normal','position','uv']);g.dispose();}
box('siding',1,{kind:'floor',part:'floor'}); // Exact siding rim; ordinary slab/finish still drop.
box('interior_wall',1,{kind:'floor',part:'floor'});box('floor',1,{kind:'floor',part:'floor'});
const rimShell=extractExterior({root},plan,'high');assert.equal(tri(slotGeometry(rimShell,'cladding')),24);
assert.deepEqual(Object.values(rimShell).map(g=>g.userData.slot.slot).sort(),['cladding','roof','trim']);
for(const g of Object.values(rimShell))g.dispose();
for(const g of geos)g.dispose();for(const m of mats)m.dispose();instances.geometry.dispose();instances.material.dispose();instances.dispose();
console.log('ok exterior allowlist, rooms/interior/yard/instances dropped, world transforms, .3m boundary');
// Equal slots with distinct library identities must stay separate.
const idsRoot=new THREE.Group();
for(const id of ['brick','plaster']){const g=new THREE.BoxGeometry(),m=new THREE.MeshBasicMaterial({name:'siding'});m.userData.materialId=id;idsRoot.add(new THREE.Mesh(g,m));}
const ids=extractExterior({root:idsRoot},{},'high');assert.equal(Object.keys(ids).length,2);
assert.deepEqual(Object.values(ids).map(g=>g.userData.slot.id).sort(),['brick','plaster']);
for(const g of Object.values(ids))g.dispose();idsRoot.traverse(o=>{o.geometry?.dispose();o.material?.dispose();});
console.log('ok library identities retained within cladding slot');
const panes=new THREE.Group();for(const id of ['window','door']){const o=new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshBasicMaterial({name:'pane'}));o.userData={kind:'opening',pieceId:id};panes.add(o);}
const panesSource=extractExterior({root:panes},{buildings:[{id:'b',openings:[{id:'window',kind:'window'},{id:'door',kind:'door'}]}]},'high');
assert.deepEqual(Object.values(panesSource)[0].userData.partRanges.map(r=>r.openingId),['window',undefined],'only actual windows may glow, never door glazing');
for(const g of Object.values(panesSource))g.dispose();panes.traverse(o=>{o.geometry?.dispose();o.material?.dispose();});


// Count actual owned resources, including unattached materials and retained pick meshes.
const fixture=input.fixtures.plan,types=houseTypes(fixture.records,fixture.profile,{tier:'low',seed:39}).types;
const p=typePlan(types[0],fixture.profile),t=buildTwin(p,kit,'high',{viewing:true});await t.ready;
const ordinary=structuredClone(p);delete ordinary.neighbourhoodType;
assert.notEqual(buildingKey(p,p.buildings[0],kit,'high',{}),buildingKey(ordinary,ordinary.buildings[0],kit,'high',{}),'roof contact participates in building reuse');
let gDisposed=0,mDisposed=0;const gs=new Set(),ms=new Set();
const collect=o=>{if(o.geometry)gs.add(o.geometry);for(const m of [].concat(o.material||[]))ms.add(m);};
t.root.traverse(collect);for(const m of t.materials.values())ms.add(m);
for(const e of t.buildings.values()){for(const m of e.model.materials.values())ms.add(m);for(const objects of e.model.pieces.values())for(const o of objects)o.traverse(collect);}
for(const g of gs)g.addEventListener('dispose',()=>gDisposed++);for(const m of ms)m.addEventListener('dispose',()=>mDisposed++);
// The exported disposal path is also used in bakeType's finally block.
const {disposeBuiltTwin}=await import(file('static/twin/neighbourhood/bake.js'));disposeBuiltTwin(t);
assert.equal(gDisposed,gs.size);assert.equal(mDisposed,ms.size);disposeBuiltTwin(t);assert.equal(gDisposed,gs.size);assert.equal(mDisposed,ms.size);
console.log('ok built twin disposed exactly once',gs.size,'geometries',ms.size,'materials');
const measurements=[];
for(const type of massingFixtures().types){
 const plan=typePlan(type,massingFixtures().profile),building=plan.buildings[0];
 if(type.id.startsWith('garage-record:'))openingChecks(building,type.id);
 if(type.id.startsWith('shallow:'))for(const dormer of building.roof.sections.filter(s=>s.dormer_of)){
  const main=building.roof.sections[0];assert.ok(ridgeHeight(dormer)<=ridgeHeight(main)-1+1e-6);
  assert.ok(dormer.rect[3]<=(main.rect[1]+main.rect[3])/2+1e-6);
 }
 const b=await bakeType(plan,kit,'high');checkReleased();quality(b,type.id);verify(()=>continuity(b.source,plan,type.id));
 if(type.id.startsWith('garage-record:'))assert.equal(tri(slotGeometry(b.source,'garage'))>0,building.openings.some(o=>o.kind==='garage'),type.id+' planned garage survives bake');
 verify(()=>roofContinuity(b.source,plan,type.id));measurements.push({style:'forced',tier:'high',type:type.id,massing:type.massing,...b.stats});release(b);
}
for(const [style,{records,profile}]of Object.entries(input.fixtures))for(const tier of ['high','low']){
 const {types}=houseTypes(records,profile,{tier,centre:[0,0],seed:39});
 for(const type of types){
  const plan=typePlan(type,profile),b=await bakeType(plan,kit,tier),label=`${style}/${tier}/${type.id}`;
  checkReleased();
  for(const [key,descriptor]of Object.entries(b.slots)){assert.ok(Object.values(SLOTS[tier]).includes(descriptor.slot));assert.ok(b.source[key]);}
  quality(b,label);verify(()=>continuity(b.source,plan,label+' source'));verify(()=>roofContinuity(b.source,plan,label+' source'));
  measurements.push({style,tier,type:type.id,massing:type.massing,own:type.own,...b.stats});release(b);
 }
 console.log('ok real buildTwin source',style,tier,types.length,'types');
}
const signal=AbortSignal.abort();await assert.rejects(bakeType(p,kit,'low',{signal}),e=>e.name==='AbortError');
globalThis.abortAfterReady=new AbortController();await assert.rejects(bakeType(p,kit,'low',{signal:abortAfterReady.signal}),e=>e.name==='AbortError');checkReleased();delete globalThis.abortAfterReady;
let jobs=0;globalThis.Worker=class{constructor(){jobs++;throw Error('no LOD worker needed');}};
const noWorker=await bakeType(p,kit,'low');checkReleased();assert.equal(jobs,0);quality(noWorker,'worker-free source');release(noWorker);delete globalThis.Worker;
const garage=structuredClone(types[0]);garage.own=true;
garage.record.openings=[{kind:'garage',edge:garage.record.front,at_ft:10,width_ft:9,height_ft:7,sill_ft:0,storey:0}];
const garageBake=await bakeType(typePlan(garage,fixture.profile),kit,'high');checkReleased();
assert.ok(tri(slotGeometry(garageBake.source,'garage'))>0,'closed skinned garage is baked into the garage slot, despite its door fallback material');
assert.equal(garageBake.lods,undefined);release(garageBake);
console.log('ok actual bake resource counts, cancellation, no obsolete simplification worker');
console.log('MEASUREMENTS '+JSON.stringify(measurements));
const massingTris=Object.fromEntries([...new Set(measurements.map(m=>m.massing))].map(kind=>{
 const m=measurements.find(m=>m.massing===kind&&m.tier==='high');return [kind,{triangles:Object.values(m.triangles.source).reduce((a,b)=>a+b,0),build_ms:m.build_ms}];
}));
assert.ok(Object.keys(massingTris).length>=4);console.log('MASSING_TRIS '+JSON.stringify(massingTris));
console.log('QUALITY_FAILURES '+JSON.stringify([...new Set(failures)]));
assert.deepEqual([...new Set(failures)],[],'source quality gates');
"""

def hook_test():
    from test_twin_building_reuse_js import DRIVER as VIEW
    driver = VIEW.split('await test(', 1)[0] + r"""
for(const query of ['', '?test=1']){
 location.search=query;
 const shell=new Element();shell.className='editor-shell';const host=new Element();shell.append(host);
 const view=await mountTwin(host,{plan:fixture(),kit,tier:'low',bake:false});
 try{
  assert.equal(window.__twin,view);
  assert.equal(!!view.neighbourhoodLab,query==='?test=1');
  if(query){assert.equal(view.kit,kit);assert.deepEqual(Object.keys(view.neighbourhoodLab).sort(),['bakeType','fitHouse','houseTypes','palette','typePlan']);}
 }finally{view.dispose();}
}
console.log('ok mounted __twin hook exposed only with test=1');process.exit(0);
"""
    return run_node(driver, dict(root=ROOT.as_posix()), timeout=90)

if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    # Real catalogue identities drive procedural cladding; omit bitmap downloads
    # so this geometry benchmark needs neither a browser nor network/storage.
    manifest = json.loads((ROOT / 'twin_library/manifest.json').read_text(encoding='utf-8'))
    kit['manifest'] = {key: {**value, 'files': {}} for key, value in manifest.items()}
    code, out = run_node(DRIVER, dict(root=ROOT.as_posix(), fixtures=fixtures(), kit=kit), timeout=240)
    print(out)
    hook_code, hook_out = hook_test()
    print(hook_out)
    sys.exit(0 if code == 0 and hook_code == 0 else 1)
