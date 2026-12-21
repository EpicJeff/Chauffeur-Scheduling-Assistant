"""Diagnostic identity is additive; real atlas and worker transport run in Node."""
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node
from test_twin_bake_tier_key_js import fixture

DRIVER = r"""
const THREE=await import('three');
const {buildAtlas}=await import(file('static/twin/bake/atlas.js'));
const {atlasJob,packAtlas,applyAtlas,covered,geometryFrom,cachedAtlasParts}=await import(file('static/twin/bake/atlas_transport.js'));
const {keyInputs}=await import(file('static/twin/bake/key_inputs.js'));
const layout={room:{density:4,page:256,gutter:2}};
const plan={generatorVersion:'fixture',buildings:[{id:'b',name:'Home',levels:[{id:'L1',name:'Ground',elevation:0}]},
 {id:'other',name:'Studio',levels:[{id:'L1',name:'Ground',elevation:0}]}],site:{}};
function scene(change=false,count=1){
 const root=new THREE.Group();
 for(const b of plan.buildings){const level=new THREE.Group();level.name=b.id+':L1';level.userData={buildingId:b.id,levelId:'L1'};root.add(level);
  for(let i=0;i<count;i++){const g=new THREE.BoxGeometry(change&&b.id==='b'&&i===0?3:2,2,2).toNonIndexed();
   const mesh=new THREE.Mesh(g,new THREE.MeshStandardMaterial({name:i?'walls'+i:'kitchen'}));mesh.userData={merged:true};level.add(mesh);}}
 root.updateMatrixWorld(true);return root;
}
const generator=keyInputs({plan}).generator, settings={...layout,generator};
const a=buildAtlas(scene(),plan,settings),b=buildAtlas(scene(),plan,settings),changed=buildAtlas(scene(true),plan,settings);
assert.deepEqual(a.parts,b.parts);assert.equal(a.key,b.key);
assert.equal(a.key,buildAtlas(scene(),plan,{...layout,diagnostics:false}).key);
assert.deepEqual(a.parts.filter(p=>changed.parts.find(q=>q.id===p.id)?.key!==p.key).map(p=>p.id),
 ['building:b','building:b/level:L1','building:b/level:L1/batch:kitchen']);
assert.equal(a.parts.find(p=>p.id.endsWith('/batch:kitchen')).label,'Kitchen cabinets on Ground in Home');
for(const p of a.parts)assert.match(p.key,/^[a-f0-9]{16}$/);
assert.deepEqual(a.parts.slice(0,4).map(p=>p.id),['plan','generator','rooms','site']);
const root=scene(),atlas=buildAtlas(root,plan,settings),packed=packAtlas(atlas,covered(root));
assert.deepEqual(applyAtlas(structuredClone(packed),scene(),layout).parts,atlas.parts);
const job=atlasJob(scene(),plan,layout),workerRoot=new THREE.Group();
const cacheKey=job.cacheKey;job.generator=generator;
assert.equal(job.cacheKey,cacheKey);assert.ok(!Object.hasOwn(job.layout,'generator'));
assert.deepEqual(cachedAtlasParts(packed,job),a.parts,'pre-diagnostics cached geometry gets the same parts');
for(const m of job.meshes){const mesh=new THREE.Mesh(geometryFrom(m.geometry),new THREE.MeshStandardMaterial({name:m.name}));
 mesh.matrixAutoUpdate=false;mesh.matrix.fromArray(m.matrix);mesh.userData={merged:true,buildingId:m.buildingId,atlasPart:m.atlasPart};workerRoot.add(mesh);}
assert.deepEqual(buildAtlas(workerRoot,plan,settings).parts,a.parts);
let workerResult;
globalThis.self={postMessage:data=>workerResult=data};
await import(file('static/twin/bake/atlas_worker.js'));
self.onmessage({data:structuredClone(job)});
assert.equal(workerResult.error,undefined);assert.equal(workerResult.key,a.key);
assert.deepEqual(workerResult.parts,a.parts,'actual worker entry forwards the main-thread generator');
const newer=buildAtlas(scene(),plan,{...settings,generator:generator+'+next'});
assert.equal(newer.key,a.key,'generator diagnostic never changes the atlas key');
assert.deepEqual(a.parts.filter(p=>newer.parts.find(q=>q.id===p.id)?.key!==p.key).map(p=>p.id),['generator']);
assert.deepEqual(cachedAtlasParts(packed,{...job,generator:generator+'+next'}),newer.parts);
delete globalThis.self;
const big=buildAtlas(scene(false,210),plan,layout);assert.ok(big.parts.length<=400);assert.ok(!big.parts.some(p=>p.id.includes('/batch:')));
// Measure only the added diagnostics on the same generated tier-key fixture below.
console.log('PASS deterministic parts, unchanged atlas key, localized batch change, labels, transport and cap');
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const {withoutSurfaceMaterials}=await import(file('static/twin/bake/geometry_key.js'));
const p=input.plan;p.buildings[0].name='Home';p.buildings[0].levels[0].name='Ground';p.buildings[0].rooms[0].name='Kitchen';
const studio=structuredClone(p.buildings[0]);studio.id='studio';studio.name='Studio';studio.position=[40,0];p.buildings.push(studio);
async function generated(plan,diagnostics=true){const out=buildTwin(withoutSurfaceMaterials(plan),{materials:{},manifest:{}},'high',{viewing:true,bakeSource:true});await out.ready;return buildAtlas(out.root,plan,{room:{...layout.room,page:2048},diagnostics});}
const before=await generated(p),edited=structuredClone(p);edited.buildings[0].runs[0].style.door='slab';
assert.equal(before.key,(await generated(p,false)).key,'real kitchen atlas key is unchanged without diagnostics');
const after=await generated(edited),diff=before.parts.filter(p=>after.parts.find(q=>q.id===p.id)?.key!==p.key);
assert.equal(diff.filter(p=>p.id.includes('/batch:')).length,1,JSON.stringify(diff));
assert.equal(diff.length,3,JSON.stringify(diff));
assert.ok(diff.every(p=>p.id.startsWith('building:b')));
assert.match(diff.find(p=>p.id.includes('/batch:')).label,/Kitchen cabinets on Ground in Home/);
console.log('PASS a real kitchen front edit changes one receiving batch, its level and building only');
"""

if __name__ == '__main__':
    code, output = run_node(PRELUDE + DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix(), 'plan': fixture(tier_details=True)})
    print(output, end='')
    raise SystemExit(code)
