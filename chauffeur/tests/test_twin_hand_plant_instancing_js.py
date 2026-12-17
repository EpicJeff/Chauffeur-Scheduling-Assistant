"""Real yard generation, instanced hand plants, seasons and cost."""
from pathlib import Path
import subprocess
import sys
from twin_editor_dom import run_node
from test_twin_tree_once_js import PREFIX
from test_twin_seasons_js import CENSUS_PREFIX

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PREFIX + r"""
const THREE=await import('three');
THREE.TextureLoader.prototype.load=function(url,done){const t=new THREE.Texture({width:16,height:16});queueMicrotask(()=>done?.(t));return t;};
const yard=await import(file('static/twin/twin_yard.js'));
const {disposeObject:disposeTestPlant}=await import(file('static/twin/twin_library.js'));
const releaseRoot=(root,keep=new Set())=>{const retired=root.userData.releasePlants(keep);disposeTestPlant(root,{keepMaterials:keep,skipMaterials:retired});};
const {Tree,TreePreset}=await import('@dgreenheck/ez-tree');
const {seasonHash}=await import(file('static/twin/sky/seasons.js'));
const looks=Object.keys(TreePreset).filter(p=>p.startsWith('Bush')).concat(Object.keys(TreePreset).filter(p=>!p.startsWith('Bush'))).slice(0,6);
let generations=0;const generate=Tree.prototype.generate;
Tree.prototype.generate=function(...args){generations++;return generate.apply(this,args);};
const plan=(n,one=false)=>({buildings:[],site:{planting:Array.from({length:n},(_,i)=>({id:'hand-'+i,preset:looks[i%6],height:4,seed:1000+(one?0:Math.floor(i/6)%3),at:[i%20,Math.floor(i/20)]}))}});
const meshes=root=>{const out=[];root.traverse(o=>{if(o.isMesh)out.push(o);});return out;};
const build=(p,t,v,previous)=>yard.buildYard(p,{materials:{}},t,{viewing:v,previous});
const measured=async(n,t,v,one=false)=>{
 generations=0;const p=plan(n,one),start=performance.now(),root=(await build(p,t,v)).group;
 const all=meshes(root).filter(o=>{for(let a=o;a;a=a.parent)if(a.userData.yardPart==='plants')return true;return false;});
 const near=all.filter(o=>{for(let a=o;a;a=a.parent)if(!a.visible)return false;return true;});
 const count={ms:Math.round(performance.now()-start),generations,draws:near.length,triangles:near.reduce((n,m)=>n+(m.geometry.index?.count||m.geometry.attributes.position.count)/3*(m.isInstancedMesh?m.count:1),0)};
 console.log('MEASURE '+JSON.stringify({n,t,viewer:v,one,...count}));
 return {p,root,count,all};
};
const high=await measured(300,'high',true);
if(!input.baseline){
 assert.ok(high.count.generations<=18,'300 plants share 18 generations');
 assert.ok(high.count.draws<=36,'one cell, 18 generations with two meshes each');
 assert.ok(high.all.every(o=>o.isInstancedMesh),'viewer trees use instancing');
 const cells=high.root.children.filter(o=>o.userData.handPlantCell);assert.equal(cells.length,1);
 const lod=cells[0];assert.ok(lod.isLOD);assert.equal(lod.levels[1].distance,120*.3048);
 const camera=new THREE.PerspectiveCamera();high.root.scale.setScalar(.3048);high.root.updateMatrixWorld(true);
 await lod.userData.ensureBedPlantCards();camera.position.copy(lod.getWorldPosition(new THREE.Vector3())).add(new THREE.Vector3(0,0,121*.3048));camera.updateMatrixWorld();lod.update(camera);
 assert.equal(lod.levels[1].object.visible,true);camera.position.copy(lod.getWorldPosition(new THREE.Vector3()));camera.updateMatrixWorld();lod.update(camera);assert.equal(lod.levels[0].object.visible,true);
 for(const mesh of meshes(lod.levels[0].object))for(let i=0;i<mesh.count;i++){
  const owner=mesh.userData.plantInstances[i],p=high.p.site.planting[owner.yardPlantIndex];
  if(mesh.geometry.attributes.seasonLeaf)assert.ok(Math.abs(mesh.geometry.attributes.plantSeason.getX(i)-seasonHash('hue:'+p.id+':'+p.seed))<1e-6);
 }
 const {buildBedPlantScene}=await import(file('static/twin/bed_plant_scene.js'));
 const {bedPlantLook}=await import(file('static/twin/bed_plants.js'));
 const beforeBed=generations;
 const bed=await buildBedPlantScene({bed:{id:'shared-bed',polygon:[[50,0],[60,0],[60,10],[50,10]]},mix:{revision:900},plants:Array.from({length:17},(_,i)=>({key:'b'+i,seed:Math.floor(i/6),look:bedPlantLook({preset:looks[i%6]}),at:[50+i,5],size:[2,2,3],rotation:0}))},
  {plan:high.p,tier:'high',viewing:false,mats:high.root.userData.materials,makeTree:yard.presetTree,standardTree:()=>{throw Error('bed regenerated a shared hand source');}});
 assert.equal(generations,beforeBed,'17 bed placements add zero generations');disposeTestPlant(bed,{keepMaterials:new Set(high.root.userData.materials.values())});
 const costs=high.root.userData.plantCosts,aim=distance=>{camera.position.set(10*.3048,distance*.3048,-7*.3048);camera.up.set(0,0,-1);camera.lookAt(10*.3048,0,-7*.3048);camera.updateMatrixWorld();};
 aim(40);costs.update(camera);const close=costs.stats();assert.equal(close.hand,300);assert.equal(close.near,300);assert.equal(close.draws,36);assert.equal(close.triangles,high.count.triangles);
 aim(170);costs.update(camera);const far=costs.stats();assert.equal(far.far,300);assert.equal(far.near,0);assert.equal(far.triangles,1200);assert.equal(far.draws,6);
 assert.equal(costs.groups().length,300);assert.ok(Math.abs(costs.groups().reduce((n,g)=>n+g.draws,0)-6)<1e-8);
 const {createPieceVisibility}=await import(file('static/twin/twin_visibility.js'));
 const visibility=createPieceVisibility();visibility.set(['hand-0'],[]);visibility.apply(high.root);costs.update(camera);assert.equal(costs.stats().drawnNow,299);visibility.restore();costs.update(camera);assert.equal(costs.stats().drawnNow,300);
 const {plantsSource}=await import(file('static/twin/editor/slow_frame_guard.js'));
 const source=plantsSource({plants:far,plantGroups:costs.groups(),stats:{triangles:1200,drawCalls:6},tier:'high',frameMs:50});
 assert.ok(source.fixes.some(f=>f.select?.some(p=>p.kind==='planting')),'guard can still select a hand look');
 const {selectionBoxes}=await import(file('static/twin/editor/selection_bounds.js'));
 const boxes=selectionBoxes({yard:high.root,plan:high.p,visible:o=>o.visible});assert.equal(boxes.length,300);
 const {handPlantHit}=await import(file('static/twin/hand_plant_scene.js'));
 const sample=meshes(lod.levels[0].object)[0],hit=handPlantHit({object:sample,instanceId:3});assert.equal(hit.object.userData.pieceId,sample.userData.plantInstances[3].pieceId);
 const {installSeasons}=await import(file('static/twin/sky/seasons.js'));
const {disposeObject:disposeCensusPlant}=await import(file('static/twin/twin_library.js'));
 const season=installSeasons(high.root);season.prepare();
 for(const mesh of meshes(lod))if(mesh.material.userData.seasonFoliage){
  const compile=material=>{const shader={uniforms:{},...THREE.ShaderLib.standard};material.onBeforeCompile(shader,{});return shader;};
  assert.ok(compile(mesh.material).vertexShader.includes('vSeasonLeaf.y=plantSeason.x'));
  assert.ok(mesh.customDepthMaterial&&mesh.customDistanceMaterial);
  for(const material of [mesh.customDepthMaterial,mesh.customDistanceMaterial])assert.ok(compile(material).vertexShader.includes('vSeasonLeaf.y=plantSeason.x'));
 }
 const before=generations;high.p.site.planting[0].at=[41,0];const moved=(await build(high.p,'high',true,high.root)).group;assert.equal(generations,before,'move does not generate');releaseRoot(moved,new Set(high.root.userData.materials.values()));
 const leaf=meshes(lod.levels[0].object).find(m=>m.customDepthMaterial);let retired=0;
 leaf.customDepthMaterial.addEventListener('dispose',()=>retired++);leaf.customDistanceMaterial.addEventListener('dispose',()=>retired++);leaf.geometry.dispose();assert.equal(retired,2,'retiring a shared shell immediately releases its shadow pair');
}
releaseRoot(high.root);
const single=await measured(300,'high',true,true);if(!input.baseline)assert.equal(single.count.generations,6);releaseRoot(single.root);
const low=await measured(1000,'low',true);if(!input.baseline){
 assert.ok(low.count.draws<=12,'six looks need at most twelve draws');
 const a=low.root.children.find(o=>o.userData.pieceId==='hand-0'),b=low.root.children.find(o=>o.userData.pieceId==='hand-6');
 assert.equal(a.seasonLeaves,b.seasonLeaves,'equal Low looks and heights share read-only leaf metadata');assert.notEqual(a.userData.seasonHue,b.userData.seasonHue);
}releaseRoot(low.root);
const editor=await measured(300,'high',false);if(!input.baseline){
 assert.ok(editor.count.generations<=18);const objects=editor.root.children.filter(o=>o.userData.kind==='planting');assert.equal(objects.length,300);
 assert.equal(new Set(objects.map(o=>o.userData.pieceId)).size,300);
 const branch=objects.slice(0,19).flatMap(meshes).filter(m=>m.geometry.attributes.plantBranch);
 assert.ok(branch[0].geometry.attributes.position===branch[18].geometry.attributes.position,'editor branch buffers shared');
}
releaseRoot(editor.root);
if(!input.baseline){
 const spread=plan(300);spread.site.planting.forEach((p,i)=>p.at=[(i%20)*5,Math.floor(i/20)*5]);
 const root=(await build(spread,'high',true)).group,cells=root.children.filter(o=>o.userData.handPlantCell);
 const draws=cells.reduce((n,c)=>n+meshes(c.levels[0].object).length,0);
 assert.equal(cells.length,6);assert.ok(draws<=cells.length*36&&draws<300,'draw bound is cells times source meshes and materials');releaseRoot(root);
 const tinted=plan(2,true);tinted.site.planting[1].preset=tinted.site.planting[0].preset;Object.assign(tinted.site.planting[1],{tint:'#987654',casts_shadow:false});
 const materials=(await build(tinted,'high',true)).group,near=materials.children.find(o=>o.isLOD).levels[0].object;
 assert.equal(meshes(near).length,4,'different object materials never collapse into one batch');assert.ok(meshes(near).some(m=>!m.castShadow));releaseRoot(materials);
 const kinds=plan(2,true);kinds.site.planting[1].preset=kinds.site.planting[0].preset;kinds.site.planting[0].kind='boxwood';generations=0;
 const kindsRoot=(await build(kinds,'high',true)).group;assert.equal(generations,1,'kind overrides share shape generation');
 const leaves=meshes(kindsRoot).filter(m=>m.material.name==='leaves');assert.equal(leaves.length,2);assert.deepEqual(leaves.map(m=>!!m.material.userData.seasonFoliage).sort(),[false,true],'evergreen override cannot contaminate a shared deciduous source');releaseRoot(kindsRoot);
 const p=plan(1);Object.assign(p.site.planting[0],{seed:7,scale:1.2,scale_axes:[.7,1.4,1.1],pitch:17,roll:-12,rotation:35,elevation:2,mirror_x:true});
 const original=yard.presetTree(p.site.planting[0].preset,7);const authored=meshes(original);
 const edit=(await build(p,'high',false)).group,view=(await build(p,'high',true)).group;
 edit.updateMatrixWorld(true);view.updateMatrixWorld(true);
 const copies=meshes(edit.children.find(o=>o.userData.kind==='planting'));
 for(let i=0;i<copies.length;i++){
  assert.deepEqual(copies[i].geometry.attributes.position.array,authored[i].geometry.attributes.position.array,'seed 7 vertices unchanged');
  // The source is independently generated; compare buffer contents, bounds and the resulting transform.
  const batch=meshes(view).find(m=>m.isInstancedMesh&&!!m.geometry.attributes.seasonLeaf===!!copies[i].geometry.attributes.seasonLeaf);
  assert.deepEqual(batch.geometry.attributes.position.array,copies[i].geometry.attributes.position.array);
  assert.equal(batch.geometry.index.getX(1),copies[i].geometry.index.getX(2),'mirrored draw compensates instance winding');
  const matrix=new THREE.Matrix4();batch.getMatrixAt(0,matrix);matrix.premultiply(batch.matrixWorld);
  assert.ok(matrix.elements.every((v,j)=>Math.abs(v-copies[i].matrixWorld.elements[j])<1e-5),'instance preserves tilt, axes, mirror, yaw and elevation');
 }
 releaseRoot(edit);releaseRoot(view);
}
console.log('ok shared hand plants');
"""

PROGRAM_DRIVER = CENSUS_PREFIX + r"""
const {installSeasons}=await import(file('static/twin/sky/seasons.js'));
const {disposeObject:disposeCensusPlant}=await import(file('static/twin/twin_library.js'));
const {installPlantWind}=await import(file('static/twin/sky/wind.js'));
const {TreePreset}=await import('@dgreenheck/ez-tree');
THREE.TextureLoader.prototype.load=function(url,done){const t=new THREE.Texture({width:16,height:16});queueMicrotask(()=>done?.(t));return t;};
const source=input.baselineSource.replace(/((?:from|import)\s*['"])(\.[^'"]+)(['"])/g,(_,a,s,b)=>a+new URL(s,file('static/twin/twin_yard.js')).href+b);
const old=await import(data(source)),next=await import(file('static/twin/twin_yard.js'));
const looks=Object.keys(TreePreset).filter(p=>p.startsWith('Bush')).concat(Object.keys(TreePreset).filter(p=>!p.startsWith('Bush'))).slice(0,6);
const plan={buildings:[],site:{planting:Array.from({length:300},(_,i)=>({id:'h'+i,preset:looks[i%6],height:4,seed:1000+Math.floor(i/6)%3,at:[i%20,Math.floor(i/20)]}))}};
const rows=[];
for(const [label,module] of [['before',old],['after',next]]){
 const {group}=await module.buildYard(plan,{materials:{}},'high',{viewing:true,canPrebake:()=>false});
 const scene=new THREE.Scene();scene.environment=new THREE.Texture();scene.add(group);const wind=installPlantWind(scene),seasons=installSeasons(scene);wind.prepare();seasons.prepare();
 const renderer=new Renderer();renderer.toneMapping=THREE.ACESFilmicToneMapping;renderer.outputColorSpace=THREE.SRGBColorSpace;renderer.shadowMap.enabled=true;renderer.shadowMap.type=THREE.PCFShadowMap;
 const cache=programs(renderer),lights=makeLights();lights.hemi=[{}];lights.directional=[{}];lights.directionalShadowMap=[{}];
 const keys=new Set(),seen=new Set();let samplers=0;
 group.traverseVisible(o=>{if(!o.isMesh||!o.material?.isMeshStandardMaterial)return;const id=o.material.uuid+':'+!!o.isInstancedMesh;if(seen.has(id))return;seen.add(id);
  const source=programSource(renderer,cache,scene,o,lights);keys.add(source.key);samplers=Math.max(samplers,uniformBudget(source[2]).samplers.length);
 });
 const row={label,programs:keys.size,maxFragmentSamplers:samplers};rows.push(row);console.log('HIGH_CLOSE_PROGRAMS '+JSON.stringify(row));
 const retired=group.userData.releasePlants();disposeCensusPlant(group,{skipMaterials:retired});wind.dispose();seasons.dispose();
}
assert.equal(rows[0].programs,rows[1].programs,'instancing adds no High close-up colour program permutations');
assert.equal(rows[0].maxFragmentSamplers,rows[1].maxFragmentSamplers,'no new texture units');
process.exit(0);
"""

def main():
    code, out = run_node(DRIVER, {'root':str(ROOT), 'baseline':'--baseline' in sys.argv}, timeout=300)
    print(out.strip())
    if code not in (None, 0) or '--baseline' in sys.argv:
        return int(code not in (None, 0))
    source = subprocess.check_output(['git', 'show', 'HEAD:chauffeur/static/twin/twin_yard.js'], cwd=ROOT.parent, encoding='utf-8')
    code, out = run_node(PROGRAM_DRIVER, {'root':str(ROOT), 'baselineSource':source}, timeout=300)
    print(out.strip())
    return int(code not in (None, 0))

if __name__ == '__main__':
    sys.exit(main())
