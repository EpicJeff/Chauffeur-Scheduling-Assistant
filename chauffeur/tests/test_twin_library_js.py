"""Run optional-asset readiness and late-callback regressions under Node.

Run from chauffeur/: python tests/test_twin_library_js.py
"""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile


DRIVER = r"""
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { pathToFileURL } from 'node:url';
import path from 'node:path';
import {readFileSync} from 'node:fs';
const job = JSON.parse(process.argv[2]);
registerHooks({
  resolve(spec, ctx, next) {
    if (spec === '@dgreenheck/ez-tree') return {url: 'test:tree', shortCircuit: true};
    if (spec === 'three') return {url: pathToFileURL(path.join(job.vendor, 'three.module.js')).href, shortCircuit: true};
    if (spec.startsWith('three/addons/')) return {url: pathToFileURL(path.join(job.vendor, 'addons', spec.slice(13))).href, shortCircuit: true};
    return next(spec, ctx);
  },
  load(url, ctx, next) {
    if (url === 'test:tree') return {format: 'module', shortCircuit: true, source: 'export class Tree {}'};
    // Expose the actual vendored shadow renderer to a CPU-only renderer stub.
    // The implementation is unmodified; exercise depth/distance selection.
    if (url === pathToFileURL(path.join(job.vendor, 'three.module.js')).href)
      return {...next(url, {...ctx, format: 'module'}), format: 'module',
        source: readFileSync(new URL(url), 'utf8') + '\nexport { WebGLShadowMap };'};
    if (url.startsWith('file:') && url.endsWith('.js')) return {...next(url, {...ctx, format: 'module'}), format: 'module'};
    return next(url, ctx);
  },
});
globalThis.window = {chfBase: '/', location: {href: 'http://localhost/'}};
const THREE = await import('three');
const {GLTFLoader} = await import('three/addons/loaders/GLTFLoader.js');
const {HDRLoader} = await import('three/addons/loaders/HDRLoader.js');
const lib = await import(pathToFileURL(path.join(job.twin, 'twin_library.js')).href);
const {buildTwin} = await import(pathToFileURL(path.join(job.twin, 'twin_generator.js')).href);
const {buildYard} = await import(pathToFileURL(path.join(job.twin, 'twin_yard.js')).href);
const timers = new Map(); let nextTimer = 0, now = 0;
globalThis.setTimeout = (fn, ms) => {timers.set(++nextTimer, {fn, at: now + ms}); return nextTimer;};
globalThis.clearTimeout = id => timers.delete(id);
const flush = async () => {for (let i = 0; i < 50; i++) await Promise.resolve();};
const advance = async ms => {
  const end = now + ms;
  while (true) {
    const due = [...timers].filter(([, t]) => t.at <= end).sort((a, b) => a[1].at - b[1].at)[0];
    if (!due) break;
    const [id, timer] = due; now = timer.at; timers.delete(id); timer.fn(); await flush();
  }
  now = end; await flush();
};
// Model records come from the server before the file is asked for. Answer them
// at once, so the timings below measure the model file alone.
const answerRecords = async url => ({ok: true, status: 200,
  json: async () => ({id: decodeURIComponent(String(url).split('/').at(-1)), kind: 'model', revision: 0,
    files: {[decodeURIComponent(String(url).split('/').at(-1)) + '.gltf']: ''}})});
globalThis.fetch = answerRecords;
const requests = [];
THREE.TextureLoader.prototype.load = function(url, success, progress, error) {
  const texture = new THREE.Texture();
  requests.push({url, texture, success, error}); return texture;
};
const files = {'test_diff_1k.jpg': '', 'test_nor_gl_1k.jpg': '', 'test_rough_1k.jpg': ''};
const materialKit = id => ({materials: {floor: {asset: id, color: '#123456'}}, manifest: {[id]: {kind: 'material', files}}});
const modelKit = id => ({manifest: {[id]: {kind: 'model', files: {[id + '.gltf']: ''}}}});
const takeRequests = () => requests.splice(0);
const clean = () => assert.equal(timers.size, 0, 'no asset deadline leaks');
const cube = () => new THREE.Group().add(new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1).translate(0, .5, 0),
  new THREE.MeshStandardMaterial({map: new THREE.Texture()})));
let passed = 0;
const ok = label => {clean(); ++passed; console.log('  ok ' + label);};

{
  const entry = {household:true,revision:1,params:{alpha_mode:'cutout',tint:'#123456',tile_ft:[2,3]},
    maps:{base_color:'materials/test/maps/test.jpg',opacity:'materials/test/maps/alpha.png',normal:'materials/test/maps/normal.png'}};
  const kit = {materials:{floor:{id:'test'}},manifest:{test:entry}};
  const material = lib.kitMaterial('floor', {...kit,bakeOnly:true}, 'max');
  const loaded = takeRequests();
  assert.deepEqual(loaded.map(r=>r.url), ['/api/house/twin/materials/test/maps/alpha.png']);
  loaded.forEach(r=>{r.texture.image={width:1,height:1};r.success(r.texture);});
  await material.userData.ready;
  assert.ok(material.alphaMap);assert.equal(material.alphaTest,.5);
  assert.equal(material.color.getHexString(),'123456');assert.deepEqual(material.userData.tileFt,[2,3]);
  material.dispose();
  ok('PC bake household finish keeps cutout, tint and tile size');
}

const normalKit = materialKit('normal');
const normal = lib.kitMaterial('floor', normalKit, 'high'), normalRequests = takeRequests();
normalRequests.forEach(r => r.success(r.texture)); await normal.userData.ready;
assert.equal(normal.map.source, normalRequests[0].texture.source);
const normalMap = normal.map;
normal.dispose();
const cachedMaterial = lib.kitMaterial('floor', normalKit, 'high'); await cachedMaterial.userData.ready;
assert.equal(takeRequests().length, 0); assert.ok(cachedMaterial.map);
assert.notEqual(cachedMaterial.map, normalMap, 'a scene owns its copies of cached textures');
ok('material success caches images and clears its deadline');

const graniteKit={materials:{granite:{asset:'table_granite',color:'#3b3d40',roughness:.22}},manifest:{table_granite:{kind:'material',files}}};
const granite=lib.kitMaterial('granite',graniteKit,'high'),graniteRequests=takeRequests();
assert.equal(granite.color.getHexString(),'3b3d40');assert.equal(granite.roughness,.22);
graniteRequests.forEach(r=>r.success(r.texture));await granite.userData.ready;
assert.ok(granite.map&&granite.normalMap&&granite.roughnessMap);
assert.equal(granite.color.getHexString(),'3b3d40','loaded granite texture keeps charcoal tint');
assert.equal(granite.roughness,.22,'loaded roughness map retains low base roughness');
granite.dispose();ok('granite keeps charcoal colour and sheen with actual texture callbacks');

// Feature slots retain their explicit tint after real texture callbacks and share
// one instance across target roles/rebuild caches, without changing defines.
const slotKit={materials:{siding:{asset:'slot_finish',color:'#abcdef'}},manifest:{slot_finish:{kind:'material',files}}};
const slotCache=new Map(),slotRole=r=>{if(!slotCache.has(r))slotCache.set(r,lib.kitMaterial(r,slotKit,'high'));return slotCache.get(r);};
const slotRef={id:'slot_finish',color:'#234567'};
const slotMaterial=lib.materialSlot(slotRef,'siding',slotKit,'high',slotCache,slotRole);
const slotRequests=takeRequests();assert.ok(slotRequests.length);slotRequests.forEach(r=>r.success(r.texture));await slotMaterial.userData.ready;
assert.equal(slotMaterial.color.getHexString(),'234567','explicit slot tint survives texture completion');
assert.ok(slotMaterial.map&&slotMaterial.normalMap&&slotMaterial.roughnessMap);
const slotVersion=slotMaterial.version,slotProgram=slotMaterial.customProgramCacheKey();
assert.equal(lib.materialSlot({...slotRef},'trim',slotKit,'high',slotCache,slotRole),slotMaterial);
assert.equal(slotMaterial.version,slotVersion);assert.equal(slotMaterial.customProgramCacheKey(),slotProgram);
assert.equal(takeRequests().length,0);slotMaterial.dispose();ok('shared material slot caches and loaded tint');

const latticeKit={materials:{lattice:{asset:'lattice',pattern:'lattice',color:'#f4f3ef'}},manifest:{}};
const latticeCache=new Map(),latticeRole=r=>{if(!latticeCache.has(r))latticeCache.set(r,lib.kitMaterial(r,latticeKit,'high'));return latticeCache.get(r);};
const lattice=lib.materialSlot(null,'lattice',latticeKit,'high',latticeCache,latticeRole);
assert.equal(takeRequests().length,0,'generated lattice fetches no asset');
assert.ok(lattice.alphaMap.isDataTexture);assert.equal(lattice.alphaTest,.5);assert.equal(lattice.side,THREE.DoubleSide);assert.equal(lattice.transparent,false);
assert.equal(lattice.alphaMap.wrapS,THREE.RepeatWrapping);assert.equal(lattice.alphaMap.wrapT,THREE.RepeatWrapping);
assert.ok(Math.abs(lattice.alphaMap.repeat.x-1/(Math.SQRT2*4/12))<1e-9,'physical four-inch pitch perpendicular to strips');
const image=lattice.alphaMap.image,mask=(u,v)=>image.data[((Math.floor(v*image.height)%image.height+image.height)%image.height*image.width+(Math.floor(u*image.width)%image.width+image.width)%image.width)*4+1];
assert.equal(mask(0,0),255,'crossing is painted');assert.equal(mask(.5,0),0,'diamond centre is a hole');
assert.equal(mask(.25,.25),255);assert.equal(mask(.25,.75),255,'both 45-degree families');
const solidPixels=Array.from({length:image.width*image.height},(_,i)=>image.data[i*4+1]).filter(v=>v>0).length;
const fraction=solidPixels/(image.width*image.height),expected=1-(1-1.5/4)**2;
assert.ok(Math.abs(fraction-expected)<.02,'1.5-inch painted strips on four-inch centres');
const latticeVersion=lattice.version,latticeProgram=lattice.customProgramCacheKey();
for(const ref of [{id:'lattice'},{id:'lattice',color:'#f4f3ef'},{id:'lattice',color:'#f4f3ef'}])
 assert.equal(lib.materialSlot(ref,'siding',latticeKit,'high',latticeCache,latticeRole),lattice,'default and chooser references share one material');
assert.equal(lattice.version,latticeVersion);assert.equal(lattice.customProgramCacheKey(),latticeProgram);
const tinted=lib.materialSlot({id:'lattice',color:'#123456'},'lattice',latticeKit,'high',latticeCache,latticeRole);
assert.equal(tinted.color.getHexString(),'123456');assert.equal(tinted.alphaTest,.5);assert.equal(tinted.side,THREE.DoubleSide);
assert.equal(lib.materialSlot({id:'lattice',color:'#123456'},'siding',latticeKit,'high',latticeCache,latticeRole),tinted);
assert.equal(tinted.customProgramCacheKey(),latticeProgram,'tint does not change shader variant');
assert.equal(takeRequests().length,0);ok('procedural lattice size, holes, alpha cutout, tint and cached material/program');

const drawn=[],noop=()=>{};
const shadowRenderer={getRenderTarget:()=>null,getActiveCubeFace:()=>0,getActiveMipmapLevel:()=>0,localClippingEnabled:false,
 properties:{get:()=>({})},setRenderTarget:noop,clear:noop,renderBufferDirect:(c,s,g,m,o)=>drawn.push(m),
 state:{setBlending:noop,setScissorTest:noop,viewport:noop,buffers:{color:{setClear:noop},depth:{getReversed:()=>false,setTest:noop}}}};
const shadowMap=new THREE.WebGLShadowMap(shadowRenderer,{update:o=>o.geometry},{maxTextureSize:4096});shadowMap.enabled=true;
const shadowScene=new THREE.Scene(),shadowCamera=new THREE.PerspectiveCamera();shadowCamera.updateMatrixWorld();
const {mergeStatic}=await import(pathToFileURL(path.join(job.twin,'twin_generator.js')).href);
for(let i=0;i<2;i++){
 const group=new THREE.Group();shadowScene.add(group);group.add(new THREE.Mesh(new THREE.PlaneGeometry(1,1),lattice));
 mergeStatic(group);group.children[0].frustumCulled=false;
 assert.ok(group.children[0].castShadow,'merged Lattice casts realtime shadows');
}
shadowScene.updateMatrixWorld(true);
for(const light of [new THREE.DirectionalLight(),new THREE.PointLight()]){
 light.position.set(0,2,0);light.updateMatrixWorld();light.target?.updateMatrixWorld();drawn.length=0;
 shadowMap.render([light],shadowScene,shadowCamera);assert.ok(drawn.length>=2,'actual shadow renderer drew the cutouts');
 for(const m of drawn){
  assert.equal(m.alphaMap,lattice.alphaMap);assert.equal(m.alphaTest,lattice.alphaTest);assert.equal(m.side,THREE.DoubleSide);
  assert.equal(m.isMeshDistanceMaterial,light.isPointLight||undefined);
 }
 const first=drawn[0];assert.ok(drawn.every(m=>m===first),'two meshes share one native shadow material');
 drawn.length=0;shadowMap.render([light],shadowScene,shadowCamera);
 assert.ok(drawn.length>=2&&drawn.every(m=>m===first),'shadow material is reused on subsequent renders');
}
ok('vendored r187 directional depth and point distance shadows retain alpha holes after merging');

const building = {id: 'house', levels: [{id: 'L1', elevation: 0, ceiling: 9}], walls: [],
  rooms: [{id: 'room', level: 'L1', polygon: [[0,0],[10,0],[10,10],[0,10]], floor_material: {id: 'slow_finish', color: '#123456'}}]};
const slowKit = materialKit('slow_finish');
const twin = buildTwin({buildings: [building], site: {}, materials: {}}, slowKit, 'high');
let ready = false; twin.ready.then(() => {ready = true;}); await flush();
assert.equal(ready, false, 'real generator waits for the stalled surface images');
const stalled = takeRequests(); assert.ok(stalled.length);
await advance(15000); assert.equal(ready, true, 'plain geometry is ready at 15 seconds');
assert.equal(twin.buildings.get('house').model.degraded, false, 'a texture deadline is not an asset failure');
assert.ok(twin.pieceBounds.has('house:room'));
const slowMaterial = [...twin.materials.values()].find(m => m.name === 'floor' && m.color.getHexString() === '123456');
assert.equal(slowMaterial.map, null);
await advance(5000); stalled.forEach(r => r.success(r.texture)); await flush();
assert.ok(slowMaterial.map, 'a texture arriving at 20 seconds applies to the existing material');
assert.equal(slowMaterial.map.source, stalled[0].texture.source);
assert.equal(slowMaterial.color.getHexString(), 'ffffff');
lib.disposeObject(twin.root);
ok('generator becomes ready at 15 seconds and applies its late finish at 20 seconds');

const failed = lib.kitMaterial('floor', materialKit('failed'), 'high'), failedRequests = takeRequests();
failedRequests[0].error(); await failed.userData.ready;
failedRequests.slice(1).forEach(r => r.success(r.texture)); await flush();
assert.equal(failed.map, null); assert.equal(failed.normalMap, null); assert.equal(failed.roughnessMap, null);
assert.equal(failed.color.getHexString(), '123456');
ok('an actual image error keeps the entire material plain, including late siblings');

const disposed = lib.kitMaterial('floor', materialKit('disposed'), 'high'), disposedRequests = takeRequests();
disposed.dispose(); await disposed.userData.ready;
assert.notEqual(disposed.userData.assetFailed,true,'disposal does not report a fetch failure');
await advance(20000); disposedRequests.forEach(r => r.success(r.texture)); await flush();
assert.equal(disposed.map, null);
const disposedCache = lib.kitMaterial('floor', materialKit('disposed'), 'high'); await disposedCache.userData.ready;
assert.ok(disposedCache.map); assert.equal(takeRequests().length, 0);
ok('disposal settles readiness and a late image only applies to a live material');

let modelResolve, modelSignal, fetches = 0;
GLTFLoader.prototype.loadAsync = function() {
  ++fetches; modelSignal = this.manager.abortController.signal;
  assert.equal(timers.size, 0, 'the request is issued before its deadline starts');
  return new Promise(resolve => {modelResolve = resolve;});
};
let lateModel;
const chairKit = modelKit('slow_chair');
const modelPending = lib.loadModel('slow_chair', chairKit, model => {lateModel = model;});
await flush(); await advance(15000);
assert.equal(await modelPending, null); assert.equal(modelSignal.aborted, false);
await advance(5000); const source = cube(); let released = 0;
[source.children[0].geometry, source.children[0].material, source.children[0].material.map]
  .forEach(o => o.addEventListener('dispose', () => released++));
modelResolve({scene: source}); await flush();
assert.ok(lateModel?.isGroup); assert.equal(released, 1, 'only the imported material is replaced during standardization');
lib.disposeObject(lateModel);
const cachedModel = await lib.loadModel('slow_chair', chairKit);
assert.ok(cachedModel?.isGroup); assert.equal(fetches, 1, 'the 20-second model is reused without a new fetch');
assert.notEqual(cachedModel.children[0].geometry, source.children[0].geometry);
assert.notEqual(cachedModel.children[0].material.map, source.children[0].material.map);
lib.disposeObject(cachedModel);
ok('a model at 20 seconds is delivered late, cached, and survives disposal of a previous scene');

const itemBuilding = {...building, rooms: [{...building.rooms[0], floor_material: undefined}],
  items: [{id: 'chair', asset: 'hosted_chair', host: {floor: 'room', u: .5, v: .5}}],
  fixtures: [{id: 'chair', kind: 'bench', level: 'L1', rect: [4,4,6,6], height: 2}]};
const hostedKit = modelKit('hosted_chair');
const itemTwin = buildTwin({buildings: [itemBuilding], materials: {}}, hostedKit, 'high');
let itemReady = false; itemTwin.ready.then(() => {itemReady = true;}); await flush();
assert.equal(itemReady, false); await advance(15000); assert.equal(itemReady, true);
assert.equal(itemTwin.pieceBounds.get('house:chair').box.max.y, 2, 'deadline retains the procedural fixture');
await advance(5000); modelResolve({scene: cube()}); await flush();
assert.ok(Math.abs(itemTwin.pieceBounds.get('house:chair').box.max.y - 1 / .3048) < .001,
  'late model replaces the fallback and updates its bounds');
assert.equal(itemTwin.pickObjects.get('house:chair').userData.kind, 'item');
const afterLateBuild = buildTwin({buildings: [itemBuilding], materials: {}}, hostedKit, 'high');
await afterLateBuild.ready;
assert.equal(fetches, 2, 'the next build uses the cached hosted model');
lib.disposeObject(itemTwin.root); lib.disposeObject(afterLateBuild.root);
ok('a late hosted model replaces the existing fallback and is used by the next build');

// A timed-out import belongs to its building even when that building survives
// several accepted house rebuilds before the loader delivers its model.
const reuseBuilding = {...itemBuilding, items: [{...itemBuilding.items[0], asset: 'reused_late_chair'}]};
const otherBuilding = {id: 'annex', position: [30,0], levels: [{id: 'L1', elevation: 0, ceiling: 9}], walls: [],
  rooms: [{id: 'room', level: 'L1', polygon: [[0,0],[10,0],[10,10],[0,10]]}]};
const reusePlan = {buildings: [reuseBuilding, otherBuilding], materials: {}}, reuseKit = modelKit('reused_late_chair');
let current = buildTwin(reusePlan, reuseKit, 'high');
await flush(); await advance(15000); await current.ready;
const owner = current.buildings.get('house').model, fallback = current.pieces.get('house:chair').slice();
assert.equal(owner.degraded, false, 'a model deadline is not an asset failure');
assert.equal(current.pieceBounds.get('house:chair').box.max.y, 2);
const releasePrevious = (previous, next) => {
  const keepMaterials = new Set(next.materials.values());
  lib.disposeObject(previous.root, {keepMaterials});
  previous.materials.forEach(material => {if (!keepMaterials.has(material)) material.dispose();});
};
let reuseEdited = reusePlan;
for (const ceiling of [10,11]) {
  reuseEdited = structuredClone(reuseEdited); reuseEdited.buildings[1].levels[0].ceiling = ceiling;
  const next = buildTwin(reuseEdited, reuseKit, 'high', {previous: current}); await next.ready;
  assert.deepEqual(next.buildingsReused, ['house']); assert.deepEqual(next.buildingsRebuilt, ['annex']);
  next.adoptBuildings(); releasePrevious(current, next); current = next;
  assert.equal(current.buildings.get('house').model, owner); assert.notEqual(owner.root.userData.disposed, true);
}
await advance(5000); modelResolve({scene: cube()}); await flush();
const lateObjects = current.pieces.get('house:chair'), lateProxy = current.pickObjects.get('house:chair');
assert.ok(lateObjects.length > 0);
assert.equal(current.pieceBounds.get('house:chair').data.kind, 'item');
assert.equal(current.pieceBounds.get('house:chair').data.buildingId, 'house');
assert.ok(lateObjects.every(object => !fallback.includes(object)), 'current pieces contain no procedural fallback');
assert.ok(fallback.every(object => !object.parent), 'late arrival detaches every previous fallback mesh');
assert.equal(lateProxy.userData.kind, 'item'); assert.equal(lateProxy.userData.buildingId, 'house');
assert.equal(lateProxy, owner.pickObjects.get('house:chair'));
assert.equal(current.pieceBounds.get('house:chair'), owner.pieceBounds.get('house:chair'));
assert.equal(current.pieces.get('house:chair'), owner.pieces.get('house:chair'));
assert.ok(Math.abs(current.pieceBounds.get('house:chair').box.max.y - 1 / .3048) < .001);
for (const object of [...lateObjects, lateProxy]) {
  let root = object; while (root.parent) root = root.parent;
  assert.equal(root, current.root, 'late geometry and its pick proxy join the currently adopted twin');
  assert.notEqual(object.userData.disposed, true); assert.ok(object.geometry.attributes.position.count > 0);
}
assert.notEqual(owner.root.userData.disposed, true, 'the late loader retains a live building owner');
lib.disposeObject(current.root);
ok('a late hosted import updates current registries after its building is reused twice');

const removedBuilding = {...reuseBuilding, items: [{...reuseBuilding.items[0], asset: 'removed_late_chair'}]};
const removedKit = modelKit('removed_late_chair');
const beforeRemoval = buildTwin({buildings: [removedBuilding, otherBuilding], materials: {}}, removedKit, 'high');
await flush(); await advance(15000); await beforeRemoval.ready;
const removedOwner = beforeRemoval.buildings.get('house').model;
const afterRemoval = buildTwin({buildings: [otherBuilding], materials: {}}, removedKit, 'high', {previous: beforeRemoval});
await afterRemoval.ready; afterRemoval.adoptBuildings(); releasePrevious(beforeRemoval, afterRemoval);
assert.equal(removedOwner.root.userData.disposed, true);
const removedBounds = removedOwner.pieceBounds.get('house:chair').box.clone();
const removedSource = cube(); let removedGeometryReleased = 0;
removedSource.children[0].geometry.clone = function() {
  const copy = THREE.BufferGeometry.prototype.clone.call(this);
  copy.addEventListener('dispose', () => removedGeometryReleased++); return copy;
};
modelResolve({scene: removedSource}); await flush();
for (const name of ['pieces','pickObjects','pieceBounds']) assert.ok([...afterRemoval[name].keys()].every(key => !key.startsWith('house:')));
assert.ok(removedOwner.pieceBounds.get('house:chair').box.equals(removedBounds), 'a removed building ignores its late import');
assert.equal(removedGeometryReleased, 1, 'the removed owner releases the delivered model copy');
lib.disposeObject(afterRemoval.root);
ok('removing a building prevents its late hosted import from joining the current twin');

const deadBuilding = {...itemBuilding, items: [{...itemBuilding.items[0], asset: 'disposed_chair'}]};
const deadTwin = buildTwin({buildings: [deadBuilding], materials: {}}, modelKit('disposed_chair'), 'high');
await flush(); await advance(15000); await deadTwin.ready; lib.disposeObject(deadTwin.root);
const deadObjects = deadTwin.root.children.length, deadBounds = deadTwin.pieceBounds.get('house:chair').box.clone();
let disposedLateGeometry = 0;
const deadSource = cube(), deadGeometry = deadSource.children[0].geometry;
deadGeometry.clone = function() {
  const out = THREE.BufferGeometry.prototype.clone.call(this);
  out.addEventListener('dispose', () => ++disposedLateGeometry); return out;
};
modelResolve({scene: deadSource}); await flush();
assert.equal(deadTwin.root.children.length, deadObjects);
assert.ok(deadTwin.pieceBounds.get('house:chair').box.equals(deadBounds), 'a late model cannot update a disposed scene');
assert.equal(disposedLateGeometry, 1, 'the disposed scene releases its copy of the late model');
ok('a disposed generator ignores a late hosted model');

const yardKit = modelKit('yard_chair'), yardFetches = fetches;
const yardPlan = {buildings: [], site: {furniture: [
  {asset: 'yard_chair', at: [5, 5]}, {asset: 'yard_chair', at: [10, 5]},
]}};
let yard;
const yardPending = buildYard(yardPlan, yardKit, 'low').then(value => {yard = value;});
await flush(); await advance(15000); await yardPending;
assert.equal(fetches, yardFetches + 1, 'placements share one request');
const yardSource = cube(); yardSource.children[0].material.name = 'late_yard_model';
await advance(5000); modelResolve({scene: yardSource}); await flush();
const yardMeshes = [];
yard.group.traverse(o => {if (o.isMesh && o.material.name === 'late_yard_model') yardMeshes.push(o);});
assert.equal(yardMeshes.length, 2, 'both late yard placements are applied');
const cachedYard = await buildYard(yardPlan, yardKit, 'low');
const cachedYardMeshes = [];
cachedYard.group.traverse(o => {if (o.isMesh && o.material.name === 'late_yard_model') cachedYardMeshes.push(o);});
assert.equal(cachedYardMeshes.length, 1, 'cached instances retain shared-material batching');
assert.equal(fetches, yardFetches + 1);
lib.disposeObject(yard.group); lib.disposeObject(cachedYard.group);
ok('late yard furniture is applied and subsequent builds reuse and batch it');

GLTFLoader.prototype.loadAsync = async () => {throw new Error('offline');};
assert.equal(await lib.loadModel('offline_chair', modelKit('offline_chair')), null);
ok('a rejected model falls back and clears its deadline');

let skyResolve, skySignal, skyFetches = 0, lateSky;
HDRLoader.prototype.loadAsync = function() {
  ++skyFetches; skySignal = this.manager.abortController.signal;
  return new Promise(resolve => {skyResolve = resolve;});
};
const skyKit = {manifest: {slow_sky: {kind: 'hdri', files: {'sky.hdr': ''}}}};
const skyPending = lib.loadSky(skyKit, texture => {lateSky = texture;});
await flush(); await advance(15000); assert.equal(await skyPending, null); assert.equal(skySignal.aborted, false);
await advance(5000); const sky = new THREE.Texture(); skyResolve(sky); await flush();
assert.ok(lateSky?.isTexture); lateSky.dispose();
const cachedSky = await lib.loadSky(skyKit); assert.ok(cachedSky?.isTexture); assert.equal(skyFetches, 1);
assert.notEqual(cachedSky, lateSky);
ok('a late sky is delivered and cached without aborting its request');

GLTFLoader.prototype.loadAsync = async () => ({scene: cube()});
assert.ok((await lib.loadModel('fast_chair', modelKit('fast_chair'))).isGroup);
ok('successful model loads remain available');

// Real generator retries failed optional assets even when no house fields change.
for (const kind of ['item', 'opening']) {
 const asset = 'retry_' + kind, retryKit = modelKit(asset);
 const retryBuilding = structuredClone(itemBuilding);
 if (kind === 'item') retryBuilding.items[0].asset = asset;
 else {
  retryBuilding.items = []; retryBuilding.fixtures = [];
  retryBuilding.walls = [{id:'wall',level:'L1',from:[0,0],to:[10,0],height:9,thickness:.5,exterior:true}];
  retryBuilding.openings = [{id:'door',wall:'wall',level:'L1',kind:'door',at:3,width:3,sill:0,head:7,model:asset}];
 }
 const retryPlan = {buildings:[retryBuilding],materials:{}};
 let attempts = 0;
 GLTFLoader.prototype.loadAsync = async () => {++attempts; throw new Error('offline');};
 const failedTwin = buildTwin(retryPlan,retryKit,'high'); await failedTwin.ready;
 assert.equal(failedTwin.buildings.get('house').model.degraded,true);
 GLTFLoader.prototype.loadAsync = async () => {++attempts; return {scene:cube()};};
 const recoveredTwin = buildTwin(retryPlan,retryKit,'high',{previous:failedTwin}); await recoveredTwin.ready;
 assert.deepEqual(recoveredTwin.buildingsReused,[]);assert.deepEqual(recoveredTwin.buildingsRebuilt,['house']);
 assert.notEqual(recoveredTwin.buildings.get('house').model,failedTwin.buildings.get('house').model);
 assert.equal(recoveredTwin.buildings.get('house').model.degraded,false);assert.equal(attempts,2);
 const stable = buildTwin(retryPlan,retryKit,'high',{previous:recoveredTwin}); await stable.ready;
 assert.deepEqual(stable.buildingsReused,['house']);stable.adoptBuildings();
 lib.disposeObject(failedTwin.root);lib.disposeObject(stable.root);
 ok('failed '+kind+' model rebuilds and retries, then recovered geometry is reusable');
}

for (const household of [false,true]) {
 const asset = household ? 'retry_household' : 'retry_builtin';
 const retryKit = household ? {materials:{floor:{id:asset}},manifest:{[asset]:{
  household:true,revision:1,params:{},maps:{base_color:'materials/'+asset+'/base.png'},
 }}} : materialKit(asset);
 const retryBuilding = {...building,rooms:[{...building.rooms[0],floor_material:undefined}]};
 const retryPlan = {buildings:[retryBuilding],materials:{}};
 const failedTwin = buildTwin(retryPlan,retryKit,'high');
 const failedRequests = takeRequests();assert.ok(failedRequests.length);
 failedRequests.forEach(r=>r.error());await failedTwin.ready;
 const failedMaterial = failedTwin.buildings.get('house').model.materials.get('floor');
 assert.equal(failedMaterial.userData.assetFailed,true);assert.equal(failedTwin.buildings.get('house').model.degraded,true);
 const recoveredTwin = buildTwin(retryPlan,retryKit,'high',{previous:failedTwin});
 const recoveredRequests = takeRequests();assert.ok(recoveredRequests.length,'failed image cache is evicted');
 recoveredRequests.forEach(r=>{r.texture.image={width:4,height:4};r.success(r.texture);});await recoveredTwin.ready;
 assert.deepEqual(recoveredTwin.buildingsReused,[]);assert.deepEqual(recoveredTwin.buildingsRebuilt,['house']);
 const recoveredMaterial = recoveredTwin.buildings.get('house').model.materials.get('floor');
 assert.notEqual(recoveredMaterial,failedMaterial,'failed compiled material is not recycled');
 assert.ok(recoveredMaterial.map);assert.equal(recoveredTwin.buildings.get('house').model.degraded,false);
 recoveredMaterial.dispose();assert.notEqual(recoveredMaterial.userData.assetFailed,true,'disposal is not a fetch failure');
 lib.disposeObject(failedTwin.root);lib.disposeObject(recoveredTwin.root);
 ok((household?'household':'builtin')+' texture failure rebuilds, evicts failed cache and recovers with a fresh material');
}

let failLate;
GLTFLoader.prototype.loadAsync = () => new Promise((resolve,reject)=>{failLate=reject;});
const lateFailureBuilding = {...itemBuilding,items:[{...itemBuilding.items[0],asset:'late_failed_chair'}]};
const lateFailurePlan = {buildings:[lateFailureBuilding],materials:{}}, lateFailureKit=modelKit('late_failed_chair');
const lateFailureTwin = buildTwin(lateFailurePlan,lateFailureKit,'high');
await flush();await advance(15000);await lateFailureTwin.ready;
assert.equal(lateFailureTwin.buildings.get('house').model.degraded,false);
failLate(new Error('offline after deadline'));await flush();
assert.equal(lateFailureTwin.buildings.get('house').model.degraded,true,'a real failure after readiness still invalidates reuse');
GLTFLoader.prototype.loadAsync = async () => ({scene:cube()});
const lateRecovered = buildTwin(lateFailurePlan,lateFailureKit,'high',{previous:lateFailureTwin});await lateRecovered.ready;
assert.deepEqual(lateRecovered.buildingsRebuilt,['house']);assert.equal(lateRecovered.buildings.get('house').model.degraded,false);
lib.disposeObject(lateFailureTwin.root);lib.disposeObject(lateRecovered.root);
ok('actual model failure after its readiness timeout invalidates reuse and retries');

for (const household of [false,true]) {
 const asset=household?'late_failed_household':'late_failed_builtin';
 const lateKit=household?{materials:{floor:{id:asset}},manifest:{[asset]:{household:true,revision:1,
  params:{},maps:{base_color:'materials/'+asset+'/base.png'}}}}:materialKit(asset);
 const lateBuilding={...building,rooms:[{...building.rooms[0],floor_material:undefined}]};
 const lateTwin=buildTwin({buildings:[lateBuilding],materials:{}},lateKit,'high');
 const lateRequests=takeRequests();assert.ok(lateRequests.length);
 await flush();await advance(15000);await lateTwin.ready;
 const owner=lateTwin.buildings.get('house').model;assert.equal(owner.degraded,false);
 lateRequests.forEach(r=>r.error());await flush();assert.equal(owner.degraded,true);
 lib.disposeObject(lateTwin.root);
 ok((household?'household':'builtin')+' image failure after readiness timeout marks its owner degraded');
}

globalThis.fetch = async () => {throw new Error('metadata offline');};
let metadataFailures=0;
assert.equal(await lib.loadModel('import-unavailable',{},undefined,{onFailure:()=>metadataFailures++}),null);
assert.equal(metadataFailures,1,'metadata fetch rejection signals asset failure');
globalThis.fetch = async () => ({ok:true,json:async()=>[{id:'import-unavailable',model:'model.glb',files:{'model.glb':''}}]});
assert.ok((await lib.loadModel('import-unavailable',{},undefined,{onFailure:()=>metadataFailures++})).isGroup);
assert.equal(metadataFailures,1,'metadata recovery retries rather than caching its failure');
ok('import metadata failures notify owners and allow a later retry');
globalThis.fetch = answerRecords;

for (const tier of ['low','high']) {
 const id='import-failed-lod-'+tier;
 lib.rememberImport({id,model:'model.glb',files:{'model.glb':'','lod2.glb':''},lods:[{name:'lod2.glb'}]});
 let failures=0;
 GLTFLoader.prototype.loadAsync = async url => {if(url.endsWith('lod2.glb'))throw new Error('LOD offline');return {scene:cube()};};
 await lib.loadModel(id,{},undefined,{tier,onFailure:()=>failures++});
 assert.equal(failures,1,'failure callback survives recursive '+tier+' LOD calls');
}
ok('LOD failure notifications propagate through both recursive tier paths');

for (const middle of ['available','missing','broken']) {
  const id='import-pc-bake-'+middle;
  const files={'model.glb':true,'lod2.glb':true,...(middle==='missing' ? {} : {'lod1.glb':true})};
  lib.rememberImport({id,model:'model.glb',files,lods:Object.keys(files).slice(1).map(name=>({name}))});
  const paths=[];
  GLTFLoader.prototype.loadAsync=async url=>{
    const name=url.split('/').at(-1);paths.push(name);
    if(name==='lod1.glb' && middle==='broken')throw Error('Unavailable LOD');
    const scene=cube();scene.children[0].geometry.translate(name==='lod1.glb' ? 1 : name==='lod2.glb' ? 2 : 0,0,0);
    return {scene};
  };
  const full=await lib.loadModel(id,{},undefined,{tier:'max'});
  assert.ok(paths.includes('lod2.glb'));
  paths.length=0;
  const baked=await lib.loadModel(id,{bakeOnly:true},undefined,{tier:'max'});
  // Without a middle level the full model casts the shadow, so a bake skips the far one (lamps in bakeFullLods still load it, below).
  assert.ok(!paths.includes('lod2.glb'));
  const levels=baked.levels?.map(l=>l.object)||[baked];
  assert.equal(levels.length,middle==='available'?2:1);
  for(const i of middle==='available'?[0,1]:[0]){
    const meshes = object=>{const rows=[];object.traverse(o=>{if(o.isMesh)rows.push([...o.geometry.attributes.position.array]);});return rows;};
    assert.deepEqual(meshes(levels[i]),meshes(full.levels[i].object));
  }
  if (middle==='available') {
    paths.length=0;
    const lamp=await lib.loadModel(id,{bakeOnly:true,bakeFullLods:new Set([id])},undefined,{tier:'max'});
    assert.equal(lamp.levels.length,3,'legacy object-lamp bounds can use every loaded level');
    assert.deepEqual(paths,['lod2.glb'],'already-loaded full and mid detail are reused');
    lib.disposeObject(lamp);
  }
  lib.disposeObject(full);lib.disposeObject(baked);lib.forgetImport(id);
}
ok('PC bake preserves full and shadow detail and never asks for the far LOD');

for (const metadataOnly of [false,true]) {
 const asset=metadataOnly?'metadata_red_chair':'swap_red_chair',nextAsset='swap_blue_chair';
 const swapKit={manifest:{...modelKit(asset).manifest,...modelKit(nextAsset).manifest}};
 globalThis.fetch=async url=>{const id=decodeURIComponent(String(url).split('/').at(-1));
  return {ok:true,status:200,json:async()=>({id,...swapKit.manifest[id]})};};
 GLTFLoader.prototype.loadAsync=async url=>{
  const model=cube();model.children[0].material.color.set(/blue|replacement/.test(url)?'#0000ff':'#ff0000');
  return {scene:model};
 };
 const swapBuilding={...itemBuilding,items:[{...itemBuilding.items[0],asset}]};
 const swapPlan={buildings:[swapBuilding],materials:{}};
 const old=buildTwin(swapPlan,swapKit,'high');await old.ready;
 const oldMaterial=old.pieces.get('house:chair')[0].material;assert.equal(oldMaterial.color.getHexString(),'ff0000');
 const changed=structuredClone(swapPlan);
 if(metadataOnly)swapKit.manifest[asset]={kind:'model',model:'replacement.gltf',files:{'replacement.gltf':''},revision:2};
 if(metadataOnly)await lib.modelRecord(asset,{refresh:true});
 else changed.buildings[0].items[0].asset=nextAsset;
 const next=buildTwin(changed,swapKit,'high',{previous:old});await next.ready;
 assert.deepEqual(next.buildingsRebuilt,['house']);
 const nextMaterial=next.pieces.get('house:chair')[0].material;
 assert.notEqual(nextMaterial,oldMaterial);assert.equal(nextMaterial.color.getHexString(),'0000ff','replacement geometry owns its replacement asset material');
 const ceilingEdit=structuredClone(changed);ceilingEdit.buildings[0].levels[0].ceiling++;
 const stable=buildTwin(ceilingEdit,swapKit,'high',{previous:next});await stable.ready;
 assert.deepEqual(stable.buildingsRebuilt,['house']);
 assert.equal(stable.pieces.get('house:chair')[0].material,nextMaterial,'unchanged model asset retains its compiled material');
 releasePrevious(old,next);releasePrevious(next,stable);lib.disposeObject(stable.root);
 ok((metadataOnly?'changed model metadata':'changed item asset')+' refreshes imported materials while unchanged assets retain them');
}

// Garage door Skeleton disposal: deduped across part meshes, never disposes a reused door.
const {buildGarageDoor} = await import(pathToFileURL(path.join(job.twin, 'garage_door.js')).href);
{
  const door = buildGarageDoor({id:'g', kind:'garage', width:16, sill:0, head:7, lites:'top'},
    {material: part => new THREE.MeshStandardMaterial({name: part})});
  assert.equal(door.children.length, 2, 'two SkinnedMesh parts share one skeleton');
  const skeleton = door.userData.garageOpening.skeleton;
  skeleton.computeBoneTexture();
  assert.ok(skeleton.boneTexture?.isDataTexture, 'bone texture allocated');
  let boneTextureDisposes = 0;
  skeleton.boneTexture.addEventListener('dispose', () => boneTextureDisposes++);
  lib.disposeObject(door);
  assert.equal(boneTextureDisposes, 1, 'shared skeleton bone texture disposed exactly once');
  assert.equal(skeleton.boneTexture, null, 'skeleton drops reference to disposed bone texture');
}
{
  const garageBuilding = {id:'house', levels:[{id:'L1', elevation:0, ceiling:9}],
    walls:[{id:'w0', level:'L1', from:[0,0], to:[20,0], height:9, thickness:.5, exterior:true}],
    rooms:[{id:'room', level:'L1', polygon:[[0,0],[20,0],[20,10],[0,10]]}],
    openings:[{id:'garage', wall:'w0', level:'L1', kind:'garage', at:10, width:16, sill:0, head:7, lites:'top'}]};
  const garagePlan = {buildings:[garageBuilding, otherBuilding], materials:{}};
  const first = buildTwin(garagePlan, {}, 'low'); await first.ready;
  let door; first.root.traverse(o => { if (o.userData.garageOpening) door = o; });
  assert.ok(door, 'garage door built in twin');
  const skeleton = door.userData.garageOpening.skeleton;
  skeleton.computeBoneTexture();
  let boneTextureDisposes = 0;
  skeleton.boneTexture.addEventListener('dispose', () => boneTextureDisposes++);
  const editOther = structuredClone(garagePlan); editOther.buildings[1].levels[0].ceiling = 10;
  const reused = buildTwin(editOther, {}, 'low', {previous: first}); await reused.ready;
  assert.deepEqual(reused.buildingsReused, ['house']);
  reused.adoptBuildings(); releasePrevious(first, reused);
  assert.equal(boneTextureDisposes, 0, 'reused building keeps its live garage skeleton');
  assert.ok(skeleton.boneTexture?.isDataTexture, 'reused door bone texture still live');
  const editGarage = structuredClone(editOther); editGarage.buildings[0].openings[0].width = 14;
  const rebuilt = buildTwin(editGarage, {}, 'low', {previous: reused}); await rebuilt.ready;
  assert.deepEqual(rebuilt.buildingsRebuilt, ['house']);
  rebuilt.adoptBuildings(); releasePrevious(reused, rebuilt);
  assert.equal(boneTextureDisposes, 1, 'rebuilt building disposes replaced door skeleton once');
  assert.equal(skeleton.boneTexture, null);
  lib.disposeObject(rebuilt.root);
}
ok('disposeObject releases shared garage door skeleton once and preserves reused doors');
console.log(`${passed}/${passed} passed`);

"""


if __name__ == '__main__':
    node = shutil.which('node')
    if not node:
        print('  skip node is not available')
        raise SystemExit(0)
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix='twin_library_js_') as scratch:
        driver = Path(scratch) / 'driver.mjs'
        driver.write_text(DRIVER, encoding='utf-8')
        result = subprocess.run([node, str(driver), json.dumps({
            'vendor': str(root / 'static/vendor/three-r187'), 'twin': str(root / 'static/twin'),
        })], capture_output=True, text=True, timeout=60)
        print(result.stdout, end='')
        if result.returncode:
            print(result.stderr, end='')
        raise SystemExit(result.returncode)
