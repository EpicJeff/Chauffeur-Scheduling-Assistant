"""Real buildTwin/meshopt bake, exterior filters, ownership and demo timings."""
import json
from pathlib import Path
import sys
from test_twin_neighbourhood_types_js import ROOT, LOADER, fixtures
from twin_editor_dom import run_node

DRIVER = LOADER + r"""
const THREE=await import('three');
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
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
const release=b=>{for(const s of [b.source,...b.lods])for(const g of Object.values(s||{}))g.dispose();};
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
for(const g of geos)g.dispose();for(const m of mats)m.dispose();instances.geometry.dispose();instances.material.dispose();instances.dispose();
console.log('ok exterior allowlist, rooms/interior/yard/instances dropped, world transforms, .3m boundary');
// Count actual owned resources, including unattached materials and retained pick meshes.
const fixture=input.fixtures.plan,types=houseTypes(fixture.records,fixture.profile,{tier:'low',seed:39}).types;
const p=typePlan(types[0],fixture.profile),t=buildTwin(p,kit,'high',{viewing:true});await t.ready;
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
  const b=await bakeType(typePlan(type,profile),kit,tier);
  checkReleased();
  assert.equal(b.lods[1]===null,!!type.own);
  for(const slot of b.slots){assert.ok(Object.values(SLOTS[tier]).includes(slot));assert.ok(b.source[slot]);}
  // A six-triangle per-slot seam/topology floor is declared by the bake.
  for(const [i,ceiling]of [[0,.55],[1,.15]])if(b.lods[i]){
   const allowance=b.slots.reduce((n,s)=>n+Math.min(6,tri(b.source[s])),0);
   assert.ok(sum(b.lods[i])<=sum(b.source)*ceiling+allowance,JSON.stringify({style,tier,type:type.id,source:sum(b.source),lod:sum(b.lods[i]),allowance,slots:b.stats.triangles}));
  }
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
 postMessage(message){jobs++;assert.equal(message.mesh.lockBorder,false);assert.ok(message.mesh.weights.every(w=>w>0));queueMicrotask(()=>handleLodMessage(message,data=>this.onmessage?.({data})));}
 terminate(){terminated++;}
};
const workerResult=await bakeType(p,kit,'low');checkReleased();assert.equal(jobs,workerResult.slots.length*2);assert.equal(terminated,1);release(workerResult);
globalThis.Worker=class{constructor(){throw new Error('worker unavailable');}};
const fallback=await bakeType(p,kit,'low');checkReleased();release(fallback);
delete globalThis.Worker;delete globalThis.window;
const garage=structuredClone(types[0]);garage.own=true;
garage.record.openings=[{kind:'garage',edge:garage.record.front,at_ft:10,width_ft:9,height_ft:7,sill_ft:0,storey:0}];
const garageBake=await bakeType(typePlan(garage,fixture.profile),kit,'high');checkReleased();
assert.ok(tri(garageBake.source.garage)>0,'closed skinned garage is baked into the garage slot, despite its door fallback material');
assert.equal(garageBake.lods[1],null);release(garageBake);
console.log('ok actual bake resource counts, cancellation, worker protocol and main-thread fallback');
console.log('MEASUREMENTS '+JSON.stringify(measurements));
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
    if code == 0:
        code, out = hook_test()
        print(out)
    sys.exit(1 if code is None else code)
