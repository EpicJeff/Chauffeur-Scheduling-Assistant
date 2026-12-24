"""One neutral atlas across tiers, including actual Low receiver addressing.

Optional owner export stays outside the repository: --owner-export PATH.
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from twin_editor_dom import run_node
from test_twin_tree_once_js import PREFIX

ROOT = Path(__file__).resolve().parents[1]


def fixture(tier_details=False, *, alpha_details=False):
    rect = [[0, 0], [12, 0], [12, 10], [0, 10]]
    plan = {'buildings': [{'id': 'b', 'position': [0, 0],
        'levels': [{'id': 'L1', 'elevation': 0, 'ceiling': 8, 'outline': rect}],
        'rooms': [{'id': 'r', 'level': 'L1', 'polygon': rect}],
        'walls': [{'id': f'w{i}', 'level': 'L1', 'from': rect[i], 'to': rect[(i+1) % 4],
                   'height': 8, 'thickness': .5, 'exterior': True} for i in range(4)],
        'openings': [{'id': 'window', 'wall': 'w0', 'at': 5, 'width': 3, 'sill': 2, 'head': 7, 'kind': 'window'}],
        'roofs': [{'id': 'roof', 'area': rect, 'overhang': 1,
                   'edges': [{'setting': 'sloped', 'pitch': 5, 'gutter': True} for _ in rect]}],
        'roof': {'sections': [{'id': 'roof', 'roof': 'roof', 'kind': 'hip', 'plate': 8,
                              'pitch': 5, 'overhang': 1, 'level': 'L1', 'rect': [0, 0, 12, 10],
                              'gutters': {'y0': True, 'x1': True, 'y1': True, 'x0': True}}]}}],
        'site': {'lot': [[-5, -5], [25, -5], [25, 25], [-5, 25]],
            'terraces': [{'id': 'pad', 'polygon': [[14, 0], [23, 0], [23, 8], [14, 8]], 'height': 2, 'blend': 3}],
            'planting': [{'id': 'tree', 'at': [20, 18], 'preset': 'Oak Medium', 'height': 10, 'seed': 3}],
            'fence': [{'id': 'fence', 'type': 'picket', 'polyline': [[-3, 14], [10, 14]], 'height': 4}],
            'hardscape': [{'id': 'patio', 'polygon': [[12, 0], [24, 0], [24, 10], [12, 10]], 'material': 'concrete'}],
            'beds': [{'id': 'bed', 'polygon': [[14, 12], [19, 12], [19, 16], [14, 16]]}],
            'edges': [{'id': 'border', 'polygon': [[0, 18], [8, 18], [8, 21], [0, 21]]}],
            'pool': {'id': 'pool', 'polygon': [[14, 18], [19, 18], [19, 23], [14, 23]], 'depth': 4,
                     'features': [{'id': 'spa', 'kind': 'spa', 'mode': 'flush',
                                   'polygon': [[17, 21], [19, 21], [19, 23], [17, 23]]}]}},
        'effect_fixtures': [{'id': 'bubbles', 'type': 'bubbler', 'at': [15, 19, 0], 'ref': 'absolute'}],
        'materials': {}}
    if tier_details:
        b = plan['buildings'][0]
        b['walls'].append({'id': 'interior', 'level': 'L1', 'from': [9, 0], 'to': [9, 7],
                          'height': 8, 'thickness': .5, 'exterior': False})
        b['openings'].append({'id': 'door', 'wall': 'interior', 'at': 3.5, 'width': 3, 'sill': 0,
                              'head': 7, 'kind': 'door', 'door_style': 'six_panel'})
        b['runs'] = [
            {'id': 'run:0', 'kind': 'kitchen', 'host': {'wall': 'w2', 'side': 'left'}, 'at': 10,
             'style': {'door': 'shaker', 'hardware': 'bar'},
             'elements': [{'type': 'base', 'width_in': 36, 'upper': {'type': 'glass'}},
                          {'type': 'dishwasher', 'width_in': 24}, {'type': 'base', 'width_in': 24}]},
            {'id': 'run:1', 'kind': 'built_in', 'host': {'wall': 'w3', 'side': 'left'}, 'at': 6,
             'style': {'door': 'shaker', 'hardware': 'bar'},
             'elements': [{'type': 'cabinet', 'width_in': 36, 'upper': {'type': 'glass'}}]}]
    if alpha_details:
        b = plan['buildings'][0]
        rect[2] = [13, 12]
        b['walls'][2]['from'] = b['walls'][1]['to'] = rect[2]
        b['runs'][0]['elements'][0]['upper'] = {'type': 'stacked', 'glass': 'both'}
        mirror = {'type': 'mirror', 'frame': 'framed',
                  'lights': {'style': 'pendants', 'entity': 'light.demo_vanity', 'ids': []}}
        b['runs'].extend([
            {'id': 'run:2', 'kind': 'bath', 'host': {'wall': 'w1', 'side': 'left'}, 'at': 7,
             'style': {'door': 'shaker', 'hardware': 'bar'},
             'elements': [{'type': 'vanity', 'width_in': 30, 'upper': mirror},
                          {'type': 'drawers', 'width_in': 18},
                          {'type': 'vanity', 'width_in': 30, 'upper': mirror}]},
            {'id': 'run:3', 'kind': 'kitchen', 'host': {'wall': 'w0', 'side': 'left'}, 'at': 11,
             'style': {'door': 'glass', 'hardware': 'knob'},
             'elements': [{'type': 'base', 'width_in': 24, 'upper': {'type': 'glass'}}]}])
    return plan


DRIVER = PREFIX + r"""
if(input.mainSources)registerHooks({load(url,ctx,next){
 const source=input.mainSources[url];return source===undefined?next(url,ctx):{format:'module',source,shortCircuit:true};
}});
if(input.partsCost)registerHooks({load(url,ctx,next){
 const loaded=next(url,ctx);
 if(!url.split('?')[0].endsWith('/bake/atlas.js'))return loaded;
 let source=String(loaded.source);
 source=source.replace("import { atlasParts, receiverPart } from './atlas_parts.js';",`import { atlasParts, receiverPart } from './atlas_parts.js';
 const timedParts=fn=>{const start=performance.now();try{return fn();}finally{globalThis.partsCostMs+=performance.now()-start;}};`)
  .replace('atlasParts(plan, authored, roomInput)','timedParts(()=>atlasParts(plan, authored, roomInput))')
  .replace('diagnostic && receiverPart(mesh)','diagnostic && timedParts(()=>receiverPart(mesh))')
  .replace('partHash?.add(value)','partHash && timedParts(()=>partHash.add(value))')
  .replace('diagnostic.add(part, partHash.key())','timedParts(()=>diagnostic.add(part, partHash.key()))')
  .replace('diagnostic?.finish()','diagnostic && timedParts(()=>diagnostic.finish())');
 return {...loaded,source};
}});
const THREE=await import('three');
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const {buildYard}=await import(file('static/twin/twin_yard.js'));
const {buildAtlas,atlasMesh,prepareReceivers,heightfieldExtent}=await import(file('static/twin/bake/atlas.js'));
const {atlasJob,packAtlas,applyAtlas,covered}=await import(file('static/twin/bake/atlas_transport.js'));
const {bakeSource,registerBakeSource,cloneBakeGeometry,bakeReceiverRoots,isBakeRoot,BAKE_SOURCE_TIER,defaultBuildingFinishes}=await import(file('static/twin/bake/source.js'));
const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
const {materialParts}=await import(file('static/twin/bake/bindings.js'));
const {createHash}=await import('node:crypto');
const {disposeObject}=await import(file('static/twin/twin_library.js'));
const {releaseBakeSource}=await import(file('static/twin/bake/source.js'));
const {withoutSurfaceMaterials}=await import(file('static/twin/bake/geometry_key.js'));
const {collectAlphaSource}=await import(file('static/twin/bake/alpha_source.js'));
const hash=v=>createHash('sha256').update(JSON.stringify(v)).digest('hex');
const arrayHash=a=>a?createHash('sha256').update(new Uint8Array(a.buffer,a.byteOffset,a.byteLength)).digest('hex'):null;
const meshes=root=>{const a=[];root.traverse(m=>{if(atlasMesh(m))a.push(m);});return a;};
const layout={room:{density:8,page:2048,gutter:2}};
// Pass the private export only by path. Flatten through a stdin pipe so no
// owner plan is serialized into the worktree-local Node job/temp files.
const plan=input.ownerExport?JSON.parse(readFileSync(0,'utf-8')):input.plan;
const kit={materials:{},manifest:{}};
// Geometry and real atlas/bindings run unchanged. Optional vegetation draws are
// excluded from the bake; cached cards avoid a GPU just for the drawn Low yard.
const cards=new Map();
for(const p of plan.site?.planting||[])if(p.preset&&!cards.has('plant_card:'+p.preset)){const m=new THREE.MeshStandardMaterial({alphaTest:.5});
 m.userData.cardAspect=1;m.userData.cardSeed=p.seed??1;cards.set('plant_card:'+p.preset,m);}
async function scene(tier,drawn=false,finished=false,sourcePlan=plan){
 const start=performance.now();
 const geometryPlan=drawn?structuredClone(sourcePlan):withoutSurfaceMaterials(sourcePlan);
 if(finished){
  geometryPlan.buildings[0].materials={siding:{id:'opaque-paint'}};
  if(finished==='alpha'){
   geometryPlan.buildings[0].runs[0].materials={hardware:{id:'glass'}};
   geometryPlan.buildings[0].openings[0].materials={window_frame:{id:'glass'}};
   geometryPlan.buildings[0].openings[1].materials={door:{id:'glass'}};
  }
 }
 // Detailed neutral houses rebuild at High, as the real provider does; the
 // original tier/terrain regression fixture below still builds every tier.
 const sourceTier=!drawn&&sourcePlan===input.tierPlan?BAKE_SOURCE_TIER:tier;
 const out=buildTwin(geometryPlan,kit,sourceTier,{viewing:true,...(!drawn?{bakeSource:true}:{})});await out.ready;
 if(sourcePlan===input.tierPlan)for(const run of ['run:0','run:1','run:2','run:3'])
  assert.ok(kitchenStats(out.root,{run}).triangles>0,run+' fixture actually draws');
 if(sourcePlan===input.tierPlan)assert.ok(out.pickObjects.get('b:door')?.userData.partObjects
  .some(({object})=>object.userData.part==='door'),'interior six-panel leaf actually draws');
 const yard=await buildYard(geometryPlan,kit,tier,{viewing:true,materials:drawn?new Map(cards):null,
  ...(!drawn?{bakeSource:true}:{}),skyCover:out.skyCover});
 out.groups.site.add(yard.group);out.root.updateMatrixWorld(true);
 if(!drawn){registerBakeSource(yard.group,()=>cloneBakeGeometry(yard.group),{extras:false});
  registerBakeSource(out.root,()=>cloneBakeGeometry(out.root),{extras:false});}
 return {out,yard,ms:performance.now()-start};
}
function signature(root){return hash(meshes(root).map(m=>[m.material.name,m.matrixWorld.elements,
 m.geometry.userData.bakeHeightfield?['heightfield',heightfieldExtent(m.geometry)]:[
 Object.fromEntries(Object.entries(m.geometry.attributes).map(([k,a])=>[k,arrayHash(a.array)])),
 arrayHash(m.geometry.index?.array)]]));}
function charts(atlas){return hash([atlas.room.charts.map(c=>[c.key,c.page,c.rect,c.field,
 c.mesh.material.name,c.heightfield?'heightfield':c.faces]),[...new Set(atlas.room.charts.filter(c=>!c.heightfield).map(c=>c.mesh))].map(m=>
 [arrayHash(m.geometry.attributes.uv3.array),arrayHash(m.geometry.attributes.lmLightPage.array)])]);}
const tiers=[];
let packed,highMatrices,highCharts;
const referenceFaces=new Map();
const pointKey=p=>p.toArray().map(x=>Math.round(x*1e5)).join(',');
const faceKey=points=>points.map(pointKey).sort().join('|');
if(input.tierCost){
 const s=await scene('max',true,false,input.tierPlan),kitchen=kitchenStats(s.out.root,{run:'run:0',tier:'max'});
 releaseBakeSource(s.out.root);disposeObject(s.out.root);
 const times=[];
 for(let i=0;i<6;i++){
  const low=await scene('low',true,false,input.tierPlan),start=performance.now();
  bakeSource(low.out.root);times.push(performance.now()-start);
  releaseBakeSource(low.out.root);disposeObject(low.out.root);
 }
 console.log('TIER_COST '+JSON.stringify({kitchen,lowMakeBakeSourceMs:times}));process.exit(0);
}
function referenceFor(chart){
 if(referenceFaces.has(chart.id))return referenceFaces.get(chart.id);
 const source=highCharts.get(chart.id);
 assert.ok(source&&source.key===chart.key,'bound chart has its own canonical source chart');
 const faces=new Map(),triangles=[];
 for(const part of [{mesh:source.mesh,faces:source.faces},...(source.proxies||[])]){
  const g=packed.geometries[part.mesh],p=g.attributes.position.array,uv=g.attributes.uv3.array;
  for(const f of part.faces){const points=[0,1,2].map(k=>new THREE.Vector3().fromArray(p,(f*3+k)*3).applyMatrix4(highMatrices[part.mesh]));
   const key=faceKey(points),values=new Map(points.map((v,k)=>[pointKey(v),[uv[(f*3+k)*2],uv[(f*3+k)*2+1]]]));
   if(!faces.has(key))faces.set(key,[]);faces.get(key).push(values);
   triangles.push({triangle:new THREE.Triangle(...points),uv:[0,1,2].map(k=>[uv[(f*3+k)*2],uv[(f*3+k)*2+1]])});
  }
 }
 const result={faces,triangles};referenceFaces.set(chart.id,result);return result;
}
if(input.drawCost){
 const s=await scene('low',true);
 const stats=()=>{let draws=0,triangles=0;
  s.out.root.traverseVisible(m=>{if(!m.isMesh||m.layers.isEnabled(31))return;
   draws+=Array.isArray(m.material)?m.geometry.groups.filter(g=>m.material[g.materialIndex]?.visible).length:Number(m.material.visible);
   triangles+=(m.geometry.index?.count??m.geometry.attributes.position.count)/3*(m.isInstancedMesh?m.count:1);});
  return {draws,triangles};};
 const before=stats(),atlas=buildAtlas(s.out.root,plan,layout);
 console.log('DRAW_COST '+JSON.stringify({before,after:stats(),key:atlas.key}));process.exit(0);
}
if(input.partsCost){
 const rows=[];
 for(let i=0;i<10;i++){
  const row={};
  for(const diagnostics of (i%2?[true,false]:[false,true])){
   const s=await scene('high',false,false,input.tierPlan),start=performance.now();
   globalThis.partsCostMs=0;
   const atlas=buildAtlas(s.out.root,input.tierPlan,{...layout,diagnostics});
   row[diagnostics?'withParts':'withoutParts']=performance.now()-start;
   if(row.key)assert.equal(atlas.key,row.key,'diagnostics must not change the tier-fixture atlas key');
   row.key=atlas.key;
   if(diagnostics){row.diagnosticMs=globalThis.partsCostMs;assert.ok(atlas.parts.some(p=>/cabinets/.test(p.label)));assert.ok(atlas.parts.length<=400);}
   releaseBakeSource(s.out.root);disposeObject(s.out.root);
  }
  rows.push(row);
 }
 console.log('PARTS_COST_MS '+JSON.stringify(rows));process.exit(0);
}
if(input.measure){
 const times=[],cpuMs=[];
 for(let i=0;i<6;i++){
  const start=process.cpuUsage(),s=await scene('low'),cpu=process.cpuUsage(start);
  times.push(s.ms);cpuMs.push((cpu.user+cpu.system)/1000);disposeObject(s.out.root);
 }
 console.log('SOURCE_BUILD_MS '+JSON.stringify({elapsedMs:times,cpuMs}));process.exit(0);
}
// Retain the original terrain/receiver cost fixture below. Cabinet fronts can
// legitimately subdivide when bound to canonical charts; this fixture tests the
// bake geometry/key contract independently of receiver triangulation.
if(!input.owner){
 const expectedByPath=new Map();
 // Captured on High before changing the alpha source.
 const opaqueKeys=['887101ba904e9290d55a892842fa26b8','ca03ca7520bdffb9d726031727f4f355'];
 const alphaKeys=['abb001acfcc28928d1ac7cc642eb7704','5711e7b3feb1746997c1d1c917c92f49'];
 for(const path of ['default','custom','alpha'])for(const tier of ['high','low','medium','max'])
 await test(`detailed_${path}_${tier}_has_canonical_key_and_mesh_signature`,async()=>{
  assert.equal(defaultBuildingFinishes(input.tierPlan,kit),true,'default path can take the clone shortcut');
  const s=await scene(tier,true,path!=='default'&&path,input.tierPlan);
  try{
   const bake=bakeSource(s.out.root),source=signature(bake),job=atlasJob(s.out.root,input.tierPlan,layout);
   const atlas=buildAtlas(s.out.root,input.tierPlan,layout),key=atlas.key;
   const prepared=buildAtlas(bake,input.tierPlan,layout),uv=charts(prepared);
   console.log('DETAILED '+JSON.stringify({tier,path,key,inputKey:job.cacheKey,source,uv,
    triangles:meshes(bake).reduce((n,m)=>n+m.geometry.attributes.position.count/3,0)}));
   if(!expectedByPath.has(path))expectedByPath.set(path,{source,key,inputKey:job.cacheKey,uv,parts:atlas.parts});
   const expected=expectedByPath.get(path);
   assert.deepEqual([key,job.cacheKey],path==='alpha'?alphaKeys:opaqueKeys,'preserves the stored High bake');
   assert.equal(source,expected.source,tier+' '+path+' bake buffers');
   assert.equal(key,expected.key,tier+' '+path+' atlas key');
   assert.equal(job.cacheKey,expected.inputKey,tier+' '+path+' input key');
   assert.equal(uv,expected.uv,tier+' '+path+' charts and UVs');
   assert.deepEqual(atlas.parts,expected.parts,tier+' '+path+' diagnostic parts');
  }finally{releaseBakeSource(s.out.root);disposeObject(s.out.root);}
 });
 await test('authored_alpha_classes_cover_all_run_elements_and_uppers',async()=>{
  const {ELEMENT_TYPES,BUILT_IN_TYPES,BATH_TYPES,STYLE_OPTIONS,runError}=await import(file('static/twin/kitchen_runs.js'));
  const p=structuredClone(plan),b=p.buildings[0];
  p.site={};p.effect_fixtures=[];b.openings=[];b.roofs=[];b.roof={sections:[]};b.runs=[];
  for(const [kind,types] of [['kitchen',ELEMENT_TYPES],['built_in',BUILT_IN_TYPES],['bath',BATH_TYPES]]){
   const cases=Object.keys(types).map(type=>({type}));
   for(const upper of new Set(Object.values(types).flatMap(row=>row.uppers))){
    const type=Object.keys(types).find(type=>types[type].uppers.includes(upper));
    cases.push({type,upper:{type:upper},...(upper==='niche'?{width_in:24}:{})});
   }
   for(const element of cases){
    const i=b.runs.length,hardware=STYLE_OPTIONS.hardware[i%STYLE_OPTIONS.hardware.length];
    b.runs.push({id:`run:${i}`,kind,at:9*(i+1),host:{wall:'w0',side:'left'},elements:[element],
     style:{door:'shaker',hardware},...(i%3===0?{materials:{hardware:{id:'glass'}}}:{})});
   }
  }
  const rect=[[0,0],[9*(b.runs.length+1),0],[9*(b.runs.length+1),16],[0,16]];
  b.levels[0].outline=b.rooms[0].polygon=rect;b.levels[0].ceiling=10;
  for(const [i,w] of b.walls.entries())Object.assign(w,{from:rect[i],to:rect[(i+1)%4],height:10});
  for(const run of b.runs)assert.equal(runError(b,run),null,JSON.stringify(run));
  let expected;
  for(const tier of ['high','low','medium']){
   const out=buildTwin(p,kit,tier,{viewing:true});await out.ready;
   try{
    out.root.updateMatrixWorld(true);
    const domain=JSON.stringify([null,['b:L1:kitchen','b:L1','b:L1']]);
    const {classes}=collectAlphaSource(out.root,new Set([domain]));
    const actual=[...classes].map(([key,value])=>[key,[...value].sort()]).sort(([a],[b])=>a.localeCompare(b));
    const covered=new Set(actual.map(([key])=>JSON.parse(key.slice(domain.length+1))[1]));
    assert.equal(covered.size,b.runs.length,'every fixture run produced a class');
    assert.ok(actual.some(([,value])=>value.includes(true)),'fixture has see-through parts');
    expected??=actual;
    assert.deepEqual(actual,expected,tier+' authored part classes');
   }finally{disposeObject(out.root);}
  }
 });
}
for(const tier of ['high','low','medium','max']){
 const s=await scene(tier),job=atlasJob(s.out.root,plan,layout),source=signature(bakeSource(s.out.root));
 const atlas=buildAtlas(s.out.root,plan,layout);
 const field=meshes(bakeSource(s.out.root)).find(m=>m.geometry.userData.bakeHeightfield);
 const row={tier,ms:s.ms,key:atlas.key,cacheKey:job.cacheKey,terrainStep:job.terrainStep,source,charts:charts(atlas),
  terrainTriangles:(field.geometry.index?.count??field.geometry.attributes.position.count)/3};tiers.push(row);
 // The worker packs its canonical source in input order, before binding any
 // drawn receiver. Exercise the same transport contract on the cached path.
 if(tier==='high'){const root=bakeSource(s.out.root);packed=packAtlas(buildAtlas(root,plan,layout),covered(root));
  highMatrices=covered(root).map(m=>m.matrixWorld.clone());highCharts=new Map(packed.room.charts.map(c=>[c.id,c]));}
 console.log(JSON.stringify(row));
 releaseBakeSource(s.out.root);disposeObject(s.out.root);
}
await test('all_tiers_have_identical_source_buffers_and_worker_inputs',()=>{
 for(const r of tiers) {assert.equal(r.source,tiers[0].source,r.tier+' bake buffers');
  assert.equal(r.cacheKey,tiers[0].cacheKey,r.tier+' worker inputs');}
});
await test('low_source_retains_its_own_coarse_terrain',()=>{
 assert.ok(tiers.find(r=>r.tier==='low').terrainTriangles<tiers[0].terrainTriangles,'Low must not build the 1 ft source grid');
 for(const row of tiers)assert.equal(row.terrainStep,row.tier==='low'?2:1,'actual source geometry classifies its cache partition');
});
await test('all_tiers_have_identical_atlas_keys_and_receiver_UV_layout',()=>{
 for(const r of tiers){assert.equal(r.key,tiers[0].key,r.tier+' atlas key');assert.equal(r.charts,tiers[0].charts,r.tier+' charts/UVs');}
});
for(const tier of input.owner?['low']:['low','medium','high','max'])for(const cached of [false,true])
await test(`drawn_${tier}_uses_high_pages_${cached?'cached':'built'}_without_extra_triangles`,async()=>{
 const s=await scene(tier,true),source=bakeSource(s.out.root),job=atlasJob(s.out.root,plan,layout);
 assert.equal(job.cacheKey,tiers[0].cacheKey,'drawn provider worker input');
 prepareReceivers(s.out.root,plan);
 const beforeMeshes=meshes(s.out.root),triangles=list=>list.reduce((n,m)=>n+(m.geometry.index?.count??m.geometry.attributes.position.count)/3,0);
 const beforeTotal=triangles(beforeMeshes);
 const field=meshes(s.out.root).find(m=>m.geometry.userData.bakeHeightfield);
 const before=(field.geometry.index?.count??field.geometry.attributes.position.count)/3;
 let transported=packed;
 if(cached){
  transported=structuredClone(packed);
  for(const g of transported.geometries)if(g.userData.bakeHeightfield){delete g.attributes.uv3;delete g.attributes.lmLightPage;}
 }
 const atlas=cached?applyAtlas(transported,s.out.root,layout):buildAtlas(s.out.root,plan,layout);
 assert.equal(atlas.key,tiers[0].key,'mounted provider key');
 assert.equal((field.geometry.index?.count??field.geometry.attributes.position.count)/3,before,'keep cheap Low terrain');
 assert.ok(triangles(meshes(s.out.root))<=beforeTotal,'no added Low receiving triangles');
 assert.equal(meshes(s.out.root).length,beforeMeshes.length,'no added Low receiving draws');
 // Verify actual chart bindings, including the graded Low heightfield. Every
 // addressed vertex uses the same page and UV as its canonical chart mapping.
 let fields=0,faces=0,fragmentFaces=0;
 for(const c of atlas.room.charts)for(const part of materialParts(c)){
  const g=part.mesh.geometry,p=g.attributes.position,uv=g.attributes.uv3,page=g.attributes.lmLightPage;
  for(const f of part.faces){
   const points=tier==='low'&&!c.heightfield?[0,1,2].map(k=>new THREE.Vector3().fromBufferAttribute(p,f*3+k).applyMatrix4(part.mesh.matrixWorld)):null;
   const reference=points?referenceFor(c):null,refs=points?reference.faces.get(faceKey(points)):null;
   if(points&&!refs)fragmentFaces++;
   for(let k=0;k<3;k++){
   const i=f*3+k;assert.equal(page.getX(i),c.page);assert.ok(Number.isFinite(uv.getX(i))&&Number.isFinite(uv.getY(i)));faces++;
   if(c.heightfield){fields++;const [x0,y0,x1,y1]=c.field;
    const u=(c.rect.x+(p.getX(i)-x0)*c.density)/layout.room.page;
    const v=(c.rect.y+(-p.getZ(i)-y0)*c.density)/layout.room.page;
    assert.ok(Math.abs(uv.getX(i)-u)<1e-6);assert.ok(Math.abs(uv.getY(i)-v)<1e-6);}
   else if(points){const key=pointKey(points[k]),equal=expected=>expected&&Math.abs(uv.getX(i)-expected[0])<1e-6&&Math.abs(uv.getY(i)-expected[1])<1e-6;
    // Material territories can clip one canonical face into several drawn
    // faces. Compare their newly created vertices against that SAME source
    // chart's triangle at the same world position, never a neighbouring rect.
    const matches=refs?refs.some(ref=>equal(ref.get(key))):reference.triangles.some(({triangle,uv:sourceUv})=>{
     const bary=triangle.getBarycoord(points[k],new THREE.Vector3());
     if(!bary||Math.min(bary.x,bary.y,bary.z)<-1e-4||Math.abs(triangle.getPlane(new THREE.Plane()).distanceToPoint(points[k]))>2e-5)return false;
     return equal([0,1].map(axis=>bary.x*sourceUv[0][axis]+bary.y*sourceUv[1][axis]+bary.z*sourceUv[2][axis]));
    });
    assert.ok(matches,'Low UV must equal this source chart uv3 at the same faceKey position (chart '+c.id+')');}
   }
  }
 }
 assert.ok(fields>0&&faces>0,'actual Low receivers bound');
 const fieldPage=field.geometry.attributes.lmLightPage;
 let eligible=0,lit=0;const a=new THREE.Vector3(),b=a.clone(),c=a.clone(),n=a.clone();
 for(let f=0;f<field.geometry.attributes.position.count/3;f++){
  const p=field.geometry.attributes.position;a.fromBufferAttribute(p,f*3);b.fromBufferAttribute(p,f*3+1);c.fromBufferAttribute(p,f*3+2);
  n.copy(b).sub(a).cross(c.clone().sub(a));if(n.length()/2<1e-6||Math.abs(n.normalize().y)<.25)continue;
  eligible++;if(fieldPage.getX(f*3)>=0)lit++;
 }
 assert.equal(lit,eligible,'every receiving Low terrain face has a page');
 console.log('LOW_COST '+JSON.stringify({buildMs:s.ms,terrainTriangles:before,boundFaces:eligible,
  tier,cached,fragmentFaces,receiverTriangles:beforeTotal,receiverDraws:beforeMeshes.length,extraTriangles:triangles(meshes(s.out.root))-beforeTotal,extraDraws:meshes(s.out.root).length-beforeMeshes.length}));
 releaseBakeSource(s.out.root);disposeObject(s.out.root);
});
if(!input.owner)await test('nondefault_building_finish_provider_uses_the_same_topology',async()=>{
 for(const tier of ['low','medium','high','max']){
  const s=await scene(tier,true,true);
  assert.equal(signature(bakeSource(s.out.root)),tiers[0].source,tier+' neutral provider bake buffers');
  assert.equal(atlasJob(s.out.root,plan,layout).cacheKey,tiers[0].cacheKey);
  assert.equal(buildAtlas(s.out.root,plan,layout).key,tiers[0].key);
  releaseBakeSource(s.out.root);disposeObject(s.out.root);
 }
});
if(!input.owner)await test('editor_provider_keeps_physical_material_tier_and_the_high_key',async()=>{
 const {mountTwin}=await import(file('static/twin/twin_view.js'));
 const p=structuredClone(input.tierPlan);p.site={};delete p.effect_fixtures;
 const k={materials:{siding:{asset:'tier-probe'}},manifest:{'tier-probe':{
  household:true,kind:'material',revision:1,params:{alpha_mode:'opaque'},maps:{}}}};
 const high=buildTwin(withoutSurfaceMaterials(p),{...k,manifest:{}},'high',{viewing:true,bakeSource:true});
 await high.ready;const expected=buildAtlas(high.root,p,layout).key;
 const fetch=globalThis.fetch,search=location.search;globalThis.Renderer.prototype.extensions={has:()=>false};
 globalThis.fetch=async url=>String(url).endsWith('api/house/twin/plants')?
  new Response(JSON.stringify({revision:0,species:{}})):String(url).endsWith('api/house/twin/plant-mixes')?
  new Response(JSON.stringify({revision:0,mixes:{}})):String(url).includes('materials/manifest')?
  new Response(JSON.stringify({revision:1,entries:k.manifest})):new Response('{}',{status:404});
 try{
  for(const tier of ['high','low','medium','max']){
   location.search=`?tier=${tier}`;
   const shell=new Element();shell.className='editor-shell';const el=new Element();shell.appendChild(el);
   const view=await mountTwin(el,{plan:structuredClone(p),kit:k,tier,bake:{poll:0,api:async()=>new Response('{}',{status:404})}});
   try{
    const root=view.scene.children.find(isBakeRoot);assert.ok(root,'mounted editor registered its bake provider');
    const physical=bakeReceiverRoots(root)[0];assert.notEqual(physical,root,'editor uses its detached physical house');
    const siding=[];physical.traverse(m=>{if(m.isMesh&&m.material?.userData.materialRole==='siding')siding.push(m.material);});
    assert.ok(siding.length,'physical materials are observable');
    for(const material of siding)assert.equal(JSON.parse(material.userData.materialKey)[3],tier,'physical kit keeps the editor texture tier');
    assert.equal(buildAtlas(root,p,layout).key,expected,tier+' twin_view neutral make() has the canonical High key');
   }finally{view.dispose();}
  }
 }finally{location.search=search;globalThis.fetch=fetch;delete globalThis.Renderer.prototype.extensions;disposeObject(high.root);}
});
finish();
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--owner-export', type=Path)
    parser.add_argument('--baseline-main', action='store_true')
    parser.add_argument('--measure', action='store_true')
    parser.add_argument('--parts-cost', action='store_true')
    parser.add_argument('--draw-cost', action='store_true')
    parser.add_argument('--tier-cost', action='store_true')
    args = parser.parse_args()
    payload = {'root': ROOT.as_posix(), 'plan': None if args.owner_export else fixture(),
               'tierPlan': None if args.owner_export else fixture(tier_details=True, alpha_details=True),
               'ownerExport': str(args.owner_export) if args.owner_export else None,
               'measure': args.measure, 'partsCost': args.parts_cost,
               'tierCost': args.tier_cost,
               'drawCost': args.draw_cost, 'owner': bool(args.owner_export)}
    if args.baseline_main:
        files = ['bake/source.js', 'bake/bindings.js', 'twin_generator.js', 'twin_yard.js']
        payload['mainSources'] = {(ROOT / 'static/twin' / name).as_uri(): subprocess.check_output(
            ['git', 'show', f'9703861c:chauffeur/static/twin/{name}'], cwd=ROOT,
            encoding='utf-8') for name in files}
    if args.owner_export:
        # Keep the private flattened model in memory, even when TEMP is inside
        # the worktree. Only code and the export's path enter the Node job files.
        sys.path.insert(0, str(ROOT))
        from services.twin_model_bridge import flatten
        node = shutil.which('node')
        if not node:
            print('SKIP node is unavailable')
            return 0
        plan = flatten(json.loads(args.owner_export.read_text(encoding='utf-8'))['model'])
        with tempfile.TemporaryDirectory(prefix='twin_tier_key_') as directory:
            driver, job = Path(directory) / 'driver.mjs', Path(directory) / 'job.json'
            driver.write_text(DRIVER, encoding='utf-8')
            job.write_text(json.dumps(payload), encoding='utf-8')
            try:
                result = subprocess.run([node, str(driver), str(job)], input=json.dumps(plan),
                    capture_output=True, text=True, encoding='utf-8', timeout=300)
            except subprocess.TimeoutExpired as error:
                output = error.stdout or b''
                print(output.decode('utf-8', errors='replace') if isinstance(output, bytes) else output)
                raise
            code, output = result.returncode, result.stdout + result.stderr
    else:
        code, output = run_node(DRIVER, payload, timeout=300)
    print(output, end='')
    assert 'Plant species read failed' not in output, 'mounted fixture must serve the species catalogue'
    return code or 0


if __name__ == '__main__':
    sys.exit(main())
