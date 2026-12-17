"""Bed mix scene entry points, real geometry and measured viewer batching."""
from pathlib import Path
import marshal
import sys
from unittest.mock import patch
from twin_editor_dom import run_node
from test_twin_tree_once_js import PREFIX

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PREFIX + r"""
const THREE=await import('three');
THREE.TextureLoader.prototype.load=function(url,done){const t=new THREE.Texture({width:16,height:16});queueMicrotask(()=>done?.(t));return t;};
const yard=await import(file('static/twin/twin_yard.js'));
const mixes=await import(file('static/twin/plant_mixes.js'));
const species=await import(file('static/twin/plant_species.js'));
const {bedPlantRecords}=await import(file('static/twin/bed_plants.js'));
const {authoredGeometry}=await import(file('static/twin/bake/geometry_key.js'));
const {FT}=await import(file('static/twin/twin_generator.js'));
const {BED_SLAB_TOP_FT}=await import(file('static/twin/yard_surface_constants.js'));
const {Tree}=await import('@dgreenheck/ez-tree');
window.location={href:'http://house.test/house/twin'};window.chfBase='../';
const rect=(x,y,w,d)=>[[x,y],[x+w,y],[x+w,y+d],[x,y+d]];
const row=(id,plant)=>({id,plant,height_ft:[2,3],width_ft:[2,3],depth_ft:[2,3],weight:1,clump:[1,1]});
const mix={id:'mix-test',revision:1,fill:.8,inset_ft:.5,rows:[row('a',{preset:'Bush 1'}),row('b',{preset:'Bush 2'}),row('c',{species:'species'}),row('d',{preset:'Bush 3'})]};
species.setPlantSpecies({species:{id:'species',revision:1,base:'Bush 1',season:'deciduous',options:{branch:{levels:1},leaves:{count:10}}}});
mixes.setPlantMixes([mix]);
const plan=()=>({buildings:[],site:{beds:[{id:'bed',polygon:rect(0,0,15,10),elevation:2,plants:{mix:mix.id,seed:1}}]}});
const meshes=o=>{const out=[];o.traverse(m=>{if(m.isMesh)out.push(m);});return out;};
const beds=o=>o.children.filter(m=>m.userData.bedPlantsFor);
const build=(p,t='high',viewing=false,previous=null)=>yard.buildYard(p,{materials:{}},t,{viewing,previous});
await test('records_missing_mix_blockers_circles_and_memo',()=>{
 const p=plan();assert.deepEqual(bedPlantRecords(p,{}),[]);
 const first=bedPlantRecords(p,mixes.plantMixMap());assert.ok(first[0].plants.length>10);
 assert.equal(bedPlantRecords(p,mixes.plantMixMap()),first);
 p.site.hardscape=[{polygon:rect(0,0,15,10)}];assert.equal(bedPlantRecords(p,mixes.plantMixMap())[0].plants.length,0);
 p.site.hardscape=[{kind:'path',points:[[0,5],[15,5]],width:12}];assert.equal(bedPlantRecords(p,mixes.plantMixMap())[0].plants.length,0);
 delete p.site.hardscape;p.site.pool={polygon:rect(0,0,15,10)};assert.equal(bedPlantRecords(p,mixes.plantMixMap())[0].plants.length,0);delete p.site.pool;
 p.site.porches=[{polygon:rect(0,0,15,10)}];assert.equal(bedPlantRecords(p,mixes.plantMixMap())[0].plants.length,0);delete p.site.porches;
 p.site.devices=[{at:[7,5]}];p.site.fixtures=[{host:{ground:true,at:[3,5]}}];
 for(const plant of bedPlantRecords(p,mixes.plantMixMap())[0].plants)for(const at of [[7,5],[3,5]])assert.ok(Math.hypot(plant.at[0]-at[0],plant.at[1]-at[1])>=1+Math.max(...plant.size.slice(0,2))/2-1e-8);
 delete p.site.devices;delete p.site.fixtures;
 delete p.site.hardscape;p.site.planting=[{at:[7,5],height:10,scale:2}];
 for(const plant of bedPlantRecords(p,mixes.plantMixMap())[0].plants)assert.ok(Math.hypot(plant.at[0]-7,plant.at[1]-5)>=3.6+Math.max(...plant.size.slice(0,2))/2-1e-8);
 p.site.planting=[];p.buildings=[{position:[0,0],levels:[{id:'g',outline:rect(0,0,15,10),elevation:0}]}];
 assert.equal(bedPlantRecords(p,mixes.plantMixMap())[0].plants.length,0);
});
await test('variants_reused_across_beds_and_rebuilds_transforms_pick_and_seasons',async()=>{
 let generated=0;const generate=Tree.prototype.generate;Tree.prototype.generate=function(...a){generated++;return generate.apply(this,a);};
 try{
  const p=plan(),a=(await build(p)).group,n=generated;
  const same=await build(p,'high',false,a);assert.equal(generated,n,'unchanged rebuild uses cached variants');
  p.site.beds.push({...structuredClone(p.site.beds[0]),id:'bed2',polygon:rect(30,0,15,10)});
  const b=(await build(p,'high',false,a)).group;
  assert.ok(generated<=16,'at most three variants plus one card per look across both beds');
  for(const bed of beds(b)){
   assert.ok(bed.isLOD);assert.equal(bed.levels.length,2);assert.equal(bed.levels[1].distance,120*FT);
   assert.ok(bed.levels[1].hysteresis>0);
   for(const m of meshes(bed))assert.equal(m.userData.kind,'bed');
   const high=bed.levels[0].object;high.updateMatrixWorld(true);
   for(const m of meshes(high)){assert.equal(m.userData.pieceId,bed.userData.bedPlantsFor);assert.ok(m.userData.bedPlantKey);}
   const records=bedPlantRecords(p,mixes.plantMixMap()).find(r=>r.bed.id===bed.userData.bedPlantsFor);
   for(const plant of records.plants){
    const holder=high.children.find(o=>o.userData.bedPlantKey===plant.key);assert.ok(holder);
    const box=new THREE.Box3().setFromObject(holder),size=box.getSize(new THREE.Vector3());
    assert.ok(Math.abs(box.min.y-(2+BED_SLAB_TOP_FT))<1e-5);assert.ok(Math.abs(size.y-plant.size[2])<1e-4);
    const localBox=new THREE.Box3();
    for(const mesh of meshes(holder)){
     const matrix=new THREE.Matrix4().makeRotationY(-plant.rotation*Math.PI/180).multiply(mesh.matrix);
     const geometry=mesh.geometry.clone().applyMatrix4(matrix);geometry.computeBoundingBox();localBox.union(geometry.boundingBox);geometry.dispose();
    }
    const localSize=localBox.getSize(new THREE.Vector3());assert.ok(Math.abs(localSize.x-plant.size[0])<1e-4);assert.ok(Math.abs(localSize.z-plant.size[1])<1e-4);
   }
   const carriers=bed.children.filter(o=>o.seasonLeaves);
   assert.equal(carriers.length,records.plants.filter(p=>p.look.seasonKind==='deciduous').length);
   carriers.forEach(c=>assert.ok(c.userData.plantHeight>0));
  }
 }finally{Tree.prototype.generate=generate;}
});
await test('low_crossed_cards_and_high_viewer_flat_draw_cost',async()=>{
 const p=plan(),records=bedPlantRecords(p,mixes.plantMixMap())[0],low=(await build(p,'low')).group;
 assert.equal(meshes(beds(low)[0]).length,2*records.plants.length);
 const counts=[];
 for(const n of [10,40]){
  const p=plan();p.site.beds[0].plants.pins=Array.from({length:n},(_,i)=>({row:'a',at:[i%10,Math.floor(i/10)],size:[1,1,1],rotation:0,seed:i}));
  mixes.setPlantMixes([{...mix,fill:0}]);
  const root=(await build(p,'high',true)).group,lod=beds(root)[0];
  await lod.userData.ensureBedPlantCards();
  counts.push(meshes(lod.levels[0].object).length);
  assert.equal(meshes(lod.levels[1].object).length,1);
 }
 assert.equal(counts[0],counts[1]);mixes.setPlantMixes([mix]);
});
await test('keys_only_used_mix_and_species_revision_and_blockers',()=>{
 const plain={site:{},buildings:[]};mixes.setPlantMixes([]);const old=yard.yardPartKeys(plain,{},'high'),oldBake=authoredGeometry(plain);
 mixes.setPlantMixes([mix]);assert.deepEqual(yard.yardPartKeys(plain,{},'high'),old);assert.equal(authoredGeometry(plain),oldBake);
 const p=plan(),key=yard.yardPartKeys(p,{},'high'),bake=authoredGeometry(p);
 assert.deepEqual(mixes.plantMixRevisions(p),input.pythonMixRevisions,'Python lighting fingerprint revision shape parity');
 assert.deepEqual(JSON.parse(bake).plant_mixes,{'mix-test':1});assert.deepEqual(JSON.parse(bake).mix_species,{species:1});
 mixes.setPlantMixes([{...mix,revision:2}]);for(const part of ['plants','furniture'])assert.notEqual(yard.yardPartKeys(p,{},'high')[part],key[part]);assert.notEqual(authoredGeometry(p),bake);
 mixes.setPlantMixes([mix]);p.site.pool={polygon:rect(0,0,15,10)};assert.notEqual(yard.yardPartKeys(p,{},'high').plants,key.plants);
});
await test('lazy_cards_swap_at_world_distance_and_survive_bed_adoption',async()=>{
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const p=plan(),old=(await build(p,'high',true)).group,lod=beds(old)[0];
 assert.equal(meshes(lod.levels[1].object).length,0,'High defers card generation');
 p.site.beds.push({...structuredClone(p.site.beds[0]),id:'bed2',polygon:rect(30,0,15,10)});
 const next=(await build(p,'high',true,old)).group;next.userData.adoptParts();assert.ok(next.children.includes(lod));
 const keep=new Set(next.userData.materials.values());old.userData.releasePlants(keep);disposeObject(old,{keepMaterials:keep});
 next.scale.setScalar(FT);next.updateMatrixWorld(true);
 const camera=new THREE.PerspectiveCamera(),at=lod.getWorldPosition(new THREE.Vector3());camera.position.copy(at).add(new THREE.Vector3(0,0,121*FT));camera.updateMatrixWorld();
 lod.update(camera);assert.equal(lod.levels[0].object.visible,true,'near geometry remains until cards finish');
 await Promise.all(beds(next).map(b=>b.userData.ensureBedPlantCards()));lod.update(camera);
 assert.equal(lod.levels[1].object.visible,true);assert.equal(lod.levels[0].object.visible,false);
 camera.position.copy(at);camera.updateMatrixWorld();lod.update(camera);assert.equal(lod.levels[0].object.visible,true);
 assert.ok([...next.userData.materials.keys()].some(k=>k.startsWith('plant_card:')),'adopted yard owns late card materials');
});
await test('mix_worker_bake_key_parity_including_unresolved_species',async()=>{
 const {atlasJob}=await import(file('static/twin/bake/atlas_transport.js'));
 const {buildAtlas}=await import(file('static/twin/bake/atlas.js'));
 const map=species.plantSpeciesMap(),p=plan(),root=new THREE.Group();
 p.site.planting=[{species:'missing',preset:'Bush 1'}];
 mixes.setPlantMixes([{...mix,rows:[...mix.rows,row('missing',{species:'missing'})]}]);
 const job=atlasJob(root,p,{}),key=buildAtlas(root,p,{}).key;
 assert.equal(job.plantSpecies.missing,undefined);assert.equal(job.plantMixes[mix.id].revision,1);
 let result;globalThis.self={postMessage:value=>result=value};
 await import(file('static/twin/bake/atlas_worker.js'));mixes.setPlantMixes([]);species.setPlantSpecies({});self.onmessage({data:job});
 assert.equal(result.error,undefined);assert.equal(result.key,key);
 species.setPlantSpecies(map);mixes.setPlantMixes([mix]);delete globalThis.self;
});
await test('imported_lod_clone_keeps_one_level_for_bed_merge',async()=>{
 const {cloneBedAsset}=await import(file('static/twin/bed_plant_scene.js'));
 const lod=new THREE.LOD();for(const size of [1,2,3])lod.addLevel(new THREE.Mesh(new THREE.BoxGeometry(size,size,size),new THREE.MeshStandardMaterial()),size-1);
 lod.traverse(o=>o.userData.modelLod=true);
 for(const [tier,size] of [['high',1],['medium',2],['low',3]]){
  const clone=cloneBedAsset(lod,tier);assert.equal(meshes(clone).length,1);assert.equal(clone.isLOD,undefined);
  assert.equal(new THREE.Box3().setFromObject(clone).getSize(new THREE.Vector3()).x,size);clone.traverse(o=>assert.equal(o.userData.modelLod,undefined));
 }
});
await test('mix_watcher_read_change_failure_and_stop',async()=>{
 const {watchPlantMixes}=await import(file('static/twin/plant_mix_watch.js'));let revision=1,fail=false,refresh=0,events=0;
 const changed=()=>events++;document.addEventListener('chf-plant-mixes-changed',changed);
 const view={refreshPlants:async()=>refresh++};const watch=watchPlantMixes(view,{stream:false,api:async path=>{assert.equal(path,'api/house/twin/plant-mixes');if(fail)throw new TypeError('offline');return new Response(JSON.stringify({revision,mixes:[{...mix,revision}]}));}});
 try{await watch.ready;assert.equal(view.plantMixes['mix-test'].revision,1);revision++;await watch.check();assert.equal(refresh,1);assert.equal(events,2);fail=true;await watch.check();assert.deepEqual(mixes.plantMixMap(),{});assert.equal(refresh,2);}
 finally{watch.stop();document.removeEventListener('chf-plant-mixes-changed',changed);}
});
await test('imported_rows_load_once_fit_on_bed_and_batch_per_bed',async()=>{
 const {rememberImport}=await import(file('static/twin/twin_library.js'));
 const asset='import-'+ 'e'.repeat(32),vertices=new Float32Array([-1,0,-1,1,0,-1,0,2,1]);
 rememberImport({id:asset,kind:'plant',model:'model.gltf',files:{'model.gltf':true,'mesh.bin':true},triangles:1,size:[2,2,2]});
 const doc={asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{attributes:{POSITION:0}}]}],buffers:[{uri:'mesh.bin',byteLength:36}],bufferViews:[{buffer:0,byteLength:36}],accessors:[{bufferView:0,componentType:5126,count:3,type:'VEC3',min:[-1,0,-1],max:[1,2,1]}]};
 const oldFetch=globalThis.fetch;let reads=0;
 globalThis.ProgressEvent=class{constructor(type,values){this.type=type;Object.assign(this,values);}};
 globalThis.fetch=async request=>{const url=typeof request==='string'?request:request.url;reads++;return new Response(url.includes('mesh.bin')?Buffer.from(vertices.buffer):JSON.stringify(doc));};
 try{
  mixes.setPlantMixes([{...mix,rows:[row('a',{asset})]}]);const p=plan();
  const editor=(await build(p)).group,records=bedPlantRecords(p,mixes.plantMixMap())[0];
  const bed=beds(editor)[0];assert.equal(bed.userData.yardPart,'furniture');assert.equal(meshes(bed).length,records.plants.length);
  for(const m of meshes(bed)){assert.equal(m.userData.kind,'bed');assert.equal(m.userData.pieceId,'bed');assert.ok(m.userData.bedPlantKey);}
  bed.updateMatrixWorld(true);for(const holder of bed.children){const box=new THREE.Box3().setFromObject(holder);assert.ok(Math.abs(box.min.y-(2+BED_SLAB_TOP_FT))<1e-5);}
  assert.equal(reads,2,'one glTF and one buffer fetch for all instances');
  const viewer=(await build(p,'high',true)).group;assert.equal(meshes(beds(viewer)[0]).length,1);
 }finally{globalThis.fetch=oldFetch;mixes.setPlantMixes([mix]);}
});
await test('measured_150_square_foot_bed',async()=>{
 mixes.setPlantMixes([mix]);const p=plan(),start=performance.now(),cold=(await build(p,'high',true)).group,coldMs=performance.now()-start;
 const q=structuredClone(p);q.site.beds[0].plants.seed=2;const warmStart=performance.now(),warm=(await build(q,'high',true,cold)).group,warmMs=performance.now()-warmStart;
 const lod=beds(cold)[0],high=lod.levels[0].object;
 const triangles=meshes(high).reduce((n,m)=>n+(m.geometry.index?.count||m.geometry.attributes.position.count)/3,0);
 await lod.userData.ensureBedPlantCards();
 console.log('BED_COST '+JSON.stringify({plants:bedPlantRecords(p,mixes.plantMixMap())[0].plants.length,coldYardMs:coldMs,warmYardMs:warmMs,coldHighMs:lod.userData.bedPlantCost.highMs,warmHighMs:beds(warm)[0].userData.bedPlantCost.highMs,triangles,draws:meshes(high).length,...lod.userData.bedPlantCost}));
 assert.ok(lod.userData.bedPlantCost.highMs<=300,'High bed cold build budget');
});
finish();
"""

def main():
    sys.path.insert(0, str(ROOT))
    from services import twin_plant_mixes, twin_plants, twin_lighting_rev
    captured = []
    dumps = marshal.dumps
    def capture(value, version):
        captured.append(value)
        return dumps(value, version)
    with patch.object(twin_plant_mixes, 'get', return_value={'revision': 1, 'rows': [{'plant': {'species': 'species'}}]}), \
            patch.object(twin_plants, 'get', return_value={'revision': 1}), \
            patch.object(twin_lighting_rev.marshal, 'dumps', side_effect=capture):
        twin_lighting_rev.lighting_fingerprint({'site': {'beds': [{'plants': {'mix': 'mix-test'}}]}})
    code, out = run_node(DRIVER, {'root': ROOT.as_posix(), 'pythonMixRevisions': captured[-1][1]}, timeout=300)
    print(out)
    return 1 if code is None else code

if __name__ == '__main__':
    sys.exit(main())
