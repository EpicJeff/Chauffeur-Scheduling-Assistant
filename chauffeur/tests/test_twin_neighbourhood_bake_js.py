"""Real buildTwin/meshopt bake, exterior filters, ownership and demo timings."""
import json
from pathlib import Path
import sys
from test_twin_neighbourhood_types_js import ROOT, LOADER, fixtures
from twin_editor_dom import run_node

DRIVER = LOADER + r"""
const THREE=await import('three');
const {buildTwin,buildingKey}=await import(file('static/twin/twin_generator.js'));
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
const {bakeType,extractExterior,SLOTS,B_DROP}=await import(file('static/twin/neighbourhood/bake.js'));
const kit=input.kit;
const tri=g=>(g?.index?.count||g?.attributes.position.count||0)/3;
const sum=s=>Object.values(s||{}).reduce((n,g)=>n+tri(g),0);
const failures=[];
function verify(check){try{check();}catch(error){failures.push(error.message);}}
const vector=(g,i)=>new THREE.Vector3().fromBufferAttribute(g.attributes.position,g.index?g.index.getX(i):i);
function area(g){
 let total=0;
 for(let i=0;i<tri(g)*3;i+=3){const a=vector(g,i),b=vector(g,i+1),c=vector(g,i+2);total+=b.sub(a).cross(c.sub(a)).length()/2;}
 return total;
}
function shellArea(slots){
 let total=0;
 for(const [slot,g]of Object.entries(slots))for(const range of g.userData.partRanges||[]){
  if(slot!=='roof'&&!['wall_skin','storey_rim'].includes(range.kind))continue;
  for(let i=range.start;i<range.start+range.count;i+=3){const a=vector(g,i),b=vector(g,i+1),c=vector(g,i+2);total+=b.sub(a).cross(c.sub(a)).length()/2;}
 }
 return total;
}
function quality(b,label){
 assert.equal(b.lods[0],b.source,`${label} A borrows source`);
 assert.equal(sum(b.lods[0]),sum(b.source));
 for(const [slot,g]of Object.entries(b.source)){
  assert.equal(b.lods[0][slot].attributes.position.array,g.attributes.position.array);
  assert.equal(b.lods[0][slot].attributes.normal.array,g.attributes.normal.array);
  assert.equal(b.lods[0][slot].index.array,g.index.array);
 }
 if(!b.lods[1])return;
 const sourceFascia=Object.values(b.source).flatMap(g=>g.userData.partRanges||[]).filter(r=>r.kind==='fascia');
 assert.ok(sourceFascia.length,`${label} roof perimeter explicitly identified`);
 assert.ok(Object.values(b.lods[1]).some(g=>g.userData.partRanges.some(r=>r.kind==='fascia')),`${label} B keeps roof perimeter`);
 const sourceArea=shellArea(b.source),bArea=shellArea(b.lods[1]);
 assert.ok(sourceArea>0&&bArea>0,`${label} shell areas measured`);
 verify(()=>assert.ok(Math.abs(bArea/sourceArea-1)<=.08,`${label} B wall-skin plus roof area ${bArea}/${sourceArea}`));
 for(const [slot,g]of Object.entries(b.lods[1]))for(let j=0;j<tri(g)*3;j+=3){
  const a=vector(g,j),face=vector(g,j+1).sub(a).cross(vector(g,j+2).sub(a));
  if(face.lengthSq()<1e-18)continue;face.normalize();
  for(let k=j;k<j+3;k++){
   const n=new THREE.Vector3().fromBufferAttribute(g.attributes.normal,g.index?g.index.getX(k):k);
   assert.ok(Math.abs(n.length()-1)<1e-5,`${label} ${slot} unit normal`);
   verify(()=>assert.ok(n.dot(face)>=Math.cos(Math.PI/6)-1e-6,`${label} B ${slot} normal crosses a 30 degree crease`));
  }
 }
}
function continuity(slots,plan,label){
 const building=plan.buildings[0],outline=building.levels[0].outline,ft=.3048;
 const sign=Math.sign(outline.reduce((n,a,i)=>{const b=outline[(i+1)%outline.length];return n+a[0]*b[1]-a[1]*b[0];},0));
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
 const meshes=Object.entries(slots).filter(([slot])=>['cladding','walls','trim','foundation'].includes(slot)).map(([,g])=>new THREE.Mesh(g,material));
 const top=building.levels.at(-1).elevation+building.levels.at(-1).ceiling;
 // Include the middle and both sides of every structural rim, as well as
 // regular 10 cm height samples from the foundation top to the top plate.
 const heights=[0,top*ft-.001,top*ft,...Array.from({length:Math.ceil(top*ft/.1)},(_,i)=>i*.1+.001),...building.levels.slice(1).flatMap(l=>[l.elevation-.79,l.elevation-.4,l.elevation-.01].map(y=>y*ft))].filter(y=>y<=top*ft);
 try{for(let edge=0;edge<outline.length;edge++){
  const a=outline[edge],b=outline[(edge+1)%outline.length],length=Math.hypot(b[0]-a[0],b[1]-a[1]),dx=(b[0]-a[0])/length,dy=(b[1]-a[1])/length;
  // Eight vertical wall piers per edge, distributed over the clear runs.
  // Deliberate door/window apertures are not missing wall skin.
  let runs=[[.1,length-.1]];
  for(const o of building.openings.filter(o=>building.walls.find(w=>w.id===o.wall)?.id.endsWith(':w'+edge))){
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
   for(const height of heights){origin.y=height;const ray=new THREE.Raycaster(origin,inward,0,.3+.5*ft+.05);
    assert.ok(ray.intersectObjects(meshes,false).length,`${label} edge ${edge} line ${sample} at ${height.toFixed(4)}m has a wall hole`);
   }
  }
 }}finally{material.dispose();}
}
const release=b=>{
 const counts=new Map();
 for(const s of [b.source,...b.lods])for(const g of Object.values(s||{}))if(!counts.has(g)){
  counts.set(g,0);g.addEventListener('dispose',()=>counts.set(g,counts.get(g)+1));
 }
 b.dispose();b.dispose();
 for(const count of counts.values())assert.equal(count,1,'shared source/A and independent B disposed exactly once');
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
assert.deepEqual(Object.keys(shell).sort(),['cladding','roof','trim']);
assert.equal(tri(shell.cladding),12);assert.equal(tri(shell.trim),12);assert.ok(shell.cladding.attributes.position.array.some(x=>x>4));
for(const g of Object.values(shell)){assert.deepEqual(Object.keys(g.attributes).sort(),['normal','position','uv']);g.dispose();}
box('siding',1,{kind:'floor',part:'floor'}); // Exact siding rim; ordinary slab/finish still drop.
box('interior_wall',1,{kind:'floor',part:'floor'});box('floor',1,{kind:'floor',part:'floor'});
const rimShell=extractExterior({root},plan,'high');assert.equal(tri(rimShell.cladding),24);
assert.deepEqual(Object.keys(rimShell).sort(),['cladding','roof','trim']);
for(const g of Object.values(rimShell))g.dispose();
for(const g of geos)g.dispose();for(const m of mats)m.dispose();instances.geometry.dispose();instances.material.dispose();instances.dispose();
console.log('ok exterior allowlist, rooms/interior/yard/instances dropped, world transforms, .3m boundary');
// Semantic selection precedes merging, including equal-material batten/skin.
assert.ok(Object.isFrozen(B_DROP));
const detailRoot=new THREE.Group(),detailGeos=[],detailMats=[];
function detail(part,role,size){
 const g=new THREE.BoxGeometry(...size),m=new THREE.MeshBasicMaterial({name:role}),o=new THREE.Mesh(g,m);
 o.userData={part,bakePart:part};detailRoot.add(o);detailGeos.push(g);detailMats.push(m);
}
for(const part of ['batten','corner_board','window_frame','door_frame','sill','fascia_detail','trim','casing']){
 const role=part==='batten'?'siding':part==='fascia_detail'?'fascia':'trim';
 detail(part,role,[.1,1.499,.1]);detail(part,role,[.1,1.5,.1]);
}
for(const part of ['column','porch_post','railing','baluster']){
 detail(part,'porch_post',[.199,2,.199]);detail(part,'porch_post',[.2,2,.2]);
}
detail('stair:nosing','patio_concrete',[2,.1,.4]);
for(const part of ['floor','foundation','porch_floor','porch_ceiling','roof','fascia','glass','door','garage_door']){
 detail(part,part==='floor'?'siding':part==='fascia'?'trim':part,[1,.1,.1]);
}
const detailSource=extractExterior({root:detailRoot},{},'high',{byPart:true});
const detailB=extractExterior({root:detailRoot},{},'high',{lod:'B',byPart:true});
assert.equal(sum(detailSource),34*12);
assert.equal(sum(detailB),21*12);
for(const [key,g]of Object.entries(detailB)){
 assert.equal(tri(g),12,`${key} retained at size boundary or shell protection`);
 assert.ok(!key.endsWith('/stair:nosing'));
}
for(const slots of [detailSource,detailB])for(const g of Object.values(slots))g.dispose();
for(const g of detailGeos)g.dispose();for(const m of detailMats)m.dispose();
console.log('ok B drop table: strict size/thickness boundaries, shell, fascia, glass and doors retained');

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
for(const [style,{records,profile}]of Object.entries(input.fixtures))for(const tier of ['high','low']){
 const {types}=houseTypes(records,profile,{tier,centre:[0,0],seed:39});
 for(const type of types){
  const plan=typePlan(type,profile),b=await bakeType(plan,kit,tier),label=`${style}/${tier}/${type.id}`;
  checkReleased();
  assert.equal(b.lods[1]===null,!!type.own);
  for(const slot of b.slots){assert.ok(Object.values(SLOTS[tier]).includes(slot));assert.ok(b.source[slot]);}
  quality(b,label);verify(()=>continuity(b.source,plan,label+' source'));verify(()=>continuity(b.lods[0],plan,label+' A'));
  if(b.lods[1])verify(()=>continuity(b.lods[1],plan,label+' B'));
  if(b.lods[1])verify(()=>assert.ok(sum(b.lods[1])<=sum(b.source)*.5,JSON.stringify({style,tier,type:type.id,source:sum(b.source),B:sum(b.lods[1]),ratio:b.stats.B_ratio})));
  else assert.equal(b.stats.simplify_ms,0,'own A needs no simplify');
  measurements.push({style,tier,type:type.id,own:type.own,...b.stats});release(b);
 }
 console.log('ok real buildTwin/meshopt',style,tier,types.length,'types');
}
const signal=AbortSignal.abort();await assert.rejects(bakeType(p,kit,'low',{signal}),e=>e.name==='AbortError');
globalThis.abortAfterReady=new AbortController();await assert.rejects(bakeType(p,kit,'low',{signal:abortAfterReady.signal}),e=>e.name==='AbortError');checkReleased();delete globalThis.abortAfterReady;
const {handleLodMessage}=await import(file('static/twin/lod_worker.js'));
let jobs=0,terminated=0;
globalThis.window={chfLodWorker:{worker:file('static/twin/lod_worker.js'),simplifier:file('static/vendor/meshoptimizer-1.3.0/meshopt_simplifier.js')}};
globalThis.Worker=class{
 postMessage(message){jobs++;assert.equal(message.mesh.errorAbsolute,true);assert.equal(message.mesh.error,.05);assert.equal(message.mesh.lockBorder,true);assert.ok(message.mesh.weights.every(w=>w>0));queueMicrotask(()=>handleLodMessage(message,data=>this.onmessage?.({data})));}
 terminate(){terminated++;}
};
const workerResult=await bakeType(p,kit,'low');checkReleased();assert.equal(jobs,Object.keys(workerResult.stats.B_parts).length);assert.equal(terminated,1);release(workerResult);
const beforeOwn=jobs,ownPlan=structuredClone(p);ownPlan.neighbourhoodType.own=true;
const ownBake=await bakeType(ownPlan,kit,'low');checkReleased();
assert.equal(jobs,beforeOwn,'A-only types never submit simplification');assert.equal(ownBake.stats.simplify_ms,0);release(ownBake);
globalThis.Worker=class{constructor(){throw new Error('worker unavailable');}};
const fallback=await bakeType(p,kit,'low');checkReleased();release(fallback);
delete globalThis.Worker;delete globalThis.window;
const garage=structuredClone(types[0]);garage.own=true;
garage.record.openings=[{kind:'garage',edge:garage.record.front,at_ft:10,width_ft:9,height_ft:7,sill_ft:0,storey:0}];
const garageBake=await bakeType(typePlan(garage,fixture.profile),kit,'high');checkReleased();
assert.ok(tri(garageBake.source.garage)>0,'closed skinned garage is baked into the garage slot, despite its door fallback material');
assert.equal(garageBake.lods[1],null);release(garageBake);
console.log('ok actual bake resource counts, cancellation, worker protocol and main-thread fallback');
const ratios=measurements.filter(m=>m.B_ratio!==null).map(m=>m.B_ratio);
const average=ratios.reduce((a,b)=>a+b,0)/ratios.length;
console.log('B AVERAGE '+average+' across '+ratios.length+' types');
verify(()=>assert.ok(average<=.35,`B average ${average} exceeds .35`));
console.log('MEASUREMENTS '+JSON.stringify(measurements));
console.log('QUALITY_FAILURES '+JSON.stringify([...new Set(failures)]));
assert.deepEqual([...new Set(failures)],[],'LOD quality gates');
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
