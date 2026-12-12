"""Neighbourhood lifecycle and budgets with real vendored THREE, no browser."""
from pathlib import Path
import sys
from twin_editor_dom import run_node
from test_twin_neighbourhood_geometry_js import DRIVER as GEOMETRY

ROOT = Path(__file__).resolve().parents[1]
# Reuse the exact geometry fixture and loader, without running its test suite.
DRIVER = GEOMETRY.split('const data=fixture();')[0].replace(
    "if (spec === 'three')", "if (spec.startsWith('three/addons/')) return {url:pathToFileURL(input.root+'/static/vendor/three-r187/addons/'+spec.slice(13)).href,shortCircuit:true};\n    if (spec === 'three')") + r"""
globalThis.window={chfBase:'../'};
const THREE=await import('three');
const {mountNeighbourhood}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/view.js').href);
const {yardRect}=await import(pathToFileURL(input.root+'/static/twin/yard_bounds.js').href);
const {groundAt}=await import(pathToFileURL(input.root+'/static/twin/twin_ground.js').href);
const plan={buildings:[],site:{lot:ring(-30,-10,60,20),grade_marks:[]}};
const scene=new THREE.Scene(),stage={centre:[0,0],radius:450};
const mount=(data=fixture(),options={})=>mountNeighbourhood(scene,{plan,tier:'high',stage,edgeHeight:(x,y)=>groundAt(plan,x,y),fetchData:async()=>data,...options});
async function check(name,fn){try{await fn();passed++;console.log('ok',name);}catch(e){failed++;console.log('FAIL',name,e.stack);}}
await check('ready mount, five draws, tags, materials, window bases and disposal',async()=>{
 const v=mount();assert.equal(v.group.parent,null,'mount returns before fetch/build');
 assert.equal(await v.ready,true);assert.equal(v.group.parent,scene);assert.equal(v.group.children.length,5);
 const cards=v.group.children.find(o=>o.isInstancedMesh);assert.ok(cards);assert.equal(cards.material.alphaTest,.5);assert.equal(cards.material.transparent,false);
 assert.equal(cards.material.userData.seasonFoliage,true);assert.ok(cards.geometry.attributes.seasonLeaf);
 for(const value of cards.geometry.attributes.seasonLeaf.array)assert.ok(value>=0&&value<=1,'season leaf drop and hue both use 0..1');
 for(const o of [v.group,...v.group.children]){assert.equal(o.castShadow,false);assert.equal(o.receiveShadow,false);assert.equal(o.userData.distantGround,true);assert.equal(o.userData.noBake,true);assert.equal(o.userData.reflectionExclude,true);}
 const wall=v.group.getObjectByName('neighbourhood-walls');assert.ok(wall.geometry.attributes.base);assert.equal(wall.geometry.attributes.base.count,wall.geometry.attributes.position.count);
 const shader={vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader,uniforms:{}};wall.material.onBeforeCompile(shader);assert.match(shader.fragmentShader,/twinWindow/);
 const road=v.group.getObjectByName('neighbourhood-roads');assert.equal(road.material.polygonOffset,true);assert.ok(road.material.polygonOffsetFactor>0&&road.material.polygonOffsetUnits>0);
 const counts=v.counts();assert.ok(counts.draws<=6&&counts.programs<=6&&counts.triangles>0);console.log('VIEW_FIXTURE',JSON.stringify(counts));
 v.setWireframe(true);assert.equal(v.group.visible,false);v.setWireframe(false);assert.equal(v.group.visible,true);
 let materials=0,geometry=0;v.group.traverse(o=>{o.material?.addEventListener('dispose',()=>materials++);o.geometry?.addEventListener('dispose',()=>geometry++);});
 v.dispose();assert.equal(v.group.parent,null);assert.equal(v.group.children.length,0);assert.equal(materials,5);assert.equal(geometry,5);v.dispose();
});
await check('absent, rejected and invalid payloads leave the scene unchanged',async()=>{
 for(const options of [{fetchData:async()=>({status:'none'})},{fetchData:async()=>{throw Error('offline');}},{fetchData:async()=>({status:'ready'})},{fetchData:async()=>({...fixture(),ground:{...fixture().ground,heights_b64:'%%%broken'}})}]){
  const v=mount(null,options);assert.equal(await v.ready,false);assert.equal(v.group.parent,null);assert.equal(v.group.children.length,0);v.dispose();
 }
});
await check('low tier, debounced stage rebuild, cached terrain ownership and off-centre clipping',async()=>{
 const v=mount(fixture(),{tier:'low'});await v.ready;
 const walls=v.group.getObjectByName('neighbourhood-walls');assert.equal(walls.material.customProgramCacheKey(),'neighbourhood-walls-low-1');
 assert.ok(v.group.children.find(o=>o.isInstancedMesh).count<=1500);
 const old=v.group.children.slice(),terrain=old[0].geometry;let disposed=0,terrainDisposed=0;
 old[1].geometry.addEventListener('dispose',()=>disposed++);terrain.addEventListener('dispose',()=>terrainDisposed++);
 const superseded=v.setStage({centre:[50,-25],radius:200});const ready=v.setStage({centre:[75,-30],radius:180});
 await superseded;assert.equal(await ready,true);assert.equal(disposed,1);assert.equal(terrainDisposed,0,'cached surface lives until payload retirement');
 assert.notEqual(v.group.children[0].geometry,terrain);
 for(const o of v.group.children){
  if(o.isInstancedMesh){const m=new THREE.Matrix4(),p=new THREE.Vector3(),vertices=o.geometry.attributes.position;for(let i=0;i<o.count;i++){o.getMatrixAt(i,m);for(let j=0;j<vertices.count;j++){p.fromBufferAttribute(vertices,j).applyMatrix4(m);assert.ok(Math.hypot(p.x-75,p.z+30)<=180+1e-4);}}}
  else{const p=o.geometry.attributes.position;for(let i=0;i<p.count;i++)assert.ok(Math.hypot(p.getX(i)-75,p.getZ(i)+30)<=180+1e-4);}
 }
 v.dispose();assert.equal(terrainDisposed,1);
});
await check('roads in rectangle outside lot follow full yard grade and hardscape wins offset',async()=>{
 const p={buildings:[],site:{lot:ring(-25,-25,50,50),terraces:[{polygon:ring(-65,-15,20,30),height:5,blend:8}]}};
 const d=fixture();d.roads=[{id:'yard-crossing',cls:'street',width_ft:12,points:[[-200,0],[200,0]]}];
 const v=mount(d,{plan:p,edgeHeight:(x,y)=>groundAt(p,x,y)});await v.ready;
 const road=v.group.getObjectByName('neighbourhood-roads'),a=road.geometry.attributes.position;let seen=0;
 for(let i=0;i<a.count;i++){const x=a.getX(i),y=-a.getZ(i);if(x>-70&&x<-30&&Math.abs(y)<6){seen++;assert.ok(a.getY(i)>=groundAt(p,x,y)+.149);}}
 assert.ok(seen>20);assert.ok(road.material.polygonOffsetUnits>=1);v.dispose();
 const expanded=structuredClone(p);expanded.site.grade_marks=[{blends:[80,120]}];
 assert.deepEqual(yardRect(expanded),[-145,-145,145,145]);
});
await check('dense shipping fixture at 450 ft stays under budget including cards and lot',async()=>{
 const d=fixture();d.houses=Array.from({length:500},(_,i)=>house(-380+(i%25)*31,-320+Math.floor(i/25)*32,['gable','hip','flat'][i%3],0,20,14));
 d.roads=Array.from({length:24},(_,i)=>({id:`dense-${i}`,cls:'street',width_ft:20,points:i%2?[[-600,-360+i*30],[600,-360+i*30]]:[[-360+i*30,-600],[-360+i*30,600]]}));
 d.cover=[{kind:'wood',rings:[ring(-600,-600,1200,1200)]}];
 const v=mount(d);assert.equal(await v.ready,true);const n=v.counts();console.log('VIEW_DENSE',JSON.stringify(n));assert.ok(n.draws<40&&n.triangles<150000&&n.programs<=6);v.dispose();
});
await check('reload retirement and late fetch/build cannot revive disposed handles',async()=>{
 let finish;const v=mount(null,{fetchData:()=>new Promise(r=>finish=r)});v.dispose();finish(fixture());assert.equal(await v.ready,false);assert.equal(v.group.parent,null);
 const live=mount(null,{fetchData:async()=>fixture()});await live.ready;const g=live.group.children[0].geometry;let retired=0;g.addEventListener('dispose',()=>retired++);
 live.setWireframe(true);assert.equal(await live.reload(),true);assert.equal(retired,1);assert.equal(live.group.visible,false);live.dispose();
});
console.log(`${passed}/${passed+failed} passed`);if(failed)process.exit(1);
"""

if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(out)
    sys.exit(1 if code is None else code)
