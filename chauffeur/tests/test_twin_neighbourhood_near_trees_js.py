"""Near woods use real generated yard trees; swaps and GPU budgets under Node."""
from pathlib import Path
from twin_editor_dom import run_node
from test_twin_seasons_js import CENSUS_PREFIX

ROOT = Path(__file__).resolve().parents[1]
DRIVER = CENSUS_PREFIX.replace("const THREE=await import('three');", """const THREE=await import('three');
THREE.TextureLoader.prototype.load=function(url,done){const t=new THREE.Texture({width:16,height:16});queueMicrotask(()=>done?.(t));return t;};
""", 1) + r"""
const woods=await import(file('static/twin/neighbourhood/plants.js'));
const near=await import(file('static/twin/neighbourhood/near_trees.js'));
const {plantCardDistance}=await import(file('static/twin/plant_card_lod.js'));
const {TIERS}=await import(file('static/twin/twin_tiers.js'));
const {installSeasons}=await import(file('static/twin/sky/seasons.js'));
const {installPlantWind}=await import(file('static/twin/sky/wind.js'));
const {installWeatherSurface}=await import(file('static/twin/sky/weather_surface.js'));
const ring=(x,y,w,h)=>[[x,y],[x+w,y],[x+w,y+h],[x,y+h]];
const atlas={texture:new THREE.Texture(),layout:woods.woodAtlasLayout(),aspects:woods.WOOD_LOOKS.map(()=>.7)};
function placements(n=60,look=i=>i%6){return {count:n,offsets:Float32Array.from(Array.from({length:n},(_,i)=>[30+i,2,-10]).flat()),heights:new Float32Array(n).fill(40),rotations:Float32Array.from({length:n},(_,i)=>i*.1),seeds:Float32Array.from({length:n},(_,i)=>i/n),looks:Uint8Array.from({length:n},(_,i)=>look(i)),tints:new Float32Array(n).fill(.98),edges:new Float32Array(n),radius:1000,centre:[0,0]};}
function cards(p=placements()){const mesh=woods.woodMesh(p,atlas),root=new THREE.Group();root.scale.setScalar(.3048);root.add(mesh);root.updateMatrixWorld(true);return {mesh,root};}
const fakeModel=()=>({parts:[{geometry:new THREE.BoxGeometry(1,1,1).translate(0,.5,0),material:new THREE.MeshStandardMaterial()}],triangles:12});
const releaseCard=mesh=>{mesh.geometry.dispose();mesh.material.dispose();mesh.dispose();};
const turn=()=>new Promise(r=>setTimeout(r,0));
await test('latitude rows, south, interpolation and pure household species shares',()=>{
 const rows=[[0,.55,.30,0,.05,.10],[25,.55,.30,0,.05,.10],[33,.45,.20,0,.25,.10],[41,.35,.20,.10,.25,.10],[50,.20,.10,.25,.35,.10],[60,.05,0,.30,.55,.10],[90,.05,0,.30,.55,.10]];
 for(const [latitude,...shares] of rows){const a=woods.woodMix({latitude});Object.values(a).forEach((v,i)=>assert.ok(Math.abs(v-shares[i])<1e-12));assert.deepEqual(a,woods.woodMix({latitude:-latitude}));assert.ok(Math.abs(Object.values(a).reduce((a,b)=>a+b)-1)<1e-12);}
 assert.deepEqual(woods.woodMix({}),woods.woodMix({latitude:41}));assert.deepEqual(woods.woodMix({latitude:null}),woods.woodMix({latitude:41}));
 const middle=woods.woodMix({latitude:37});assert.ok(Math.abs(middle.oak-.4)<1e-12);assert.ok(Math.abs(middle.aspen-.05)<1e-12);
 const plants=[{preset:'Oak Large'},{preset:'Oak Medium'},{base:'Pine Large',kind:'tree'},{base:'Ash Medium',kind:'bush'},{preset:'Bush 1'},{preset:'unknown'}],before=JSON.stringify(plants);
 const mixed=woods.woodMix({latitude:41,plants});assert.ok(Math.abs(mixed.oak-(.35*.4+.9*.6*2/3))<1e-12);assert.ok(Math.abs(mixed.pine-(.25*.4+.9*.6/3))<1e-12);assert.equal(mixed.brush,.1);assert.equal(JSON.stringify(plants),before);
 assert.deepEqual(woods.woodMix({latitude:41,plants:plants.slice(0,2)}),woods.woodMix({latitude:41}));
 assert.deepEqual(woods.woodMix({latitude:'bad'}),woods.woodMix({latitude:41}));
});
await test('wood mix keeps patches, exact zero species and measured tree shares on large woods',()=>{
 const height=Object.assign(()=>0,{rect:[-20,-20,20,20]});
 const data={radius_ft:1400,roads:[],houses:[],cover:[{kind:'wood',rings:[ring(-1200,-1200,2400,2400)]}]};
 for(const latitude of [0,33,41,50,60]){
  const mix=woods.woodMix({latitude}),p=woods.woodPlacements(data,height,{radiusFt:1400,mix}),counts={oak:0,ash:0,aspen:0,pine:0};
  for(const k of p.looks){const family=woods.WOOD_LOOKS[k].id.split('-')[0];if(family in counts)counts[family]++;}
  const total=Object.values(counts).reduce((a,b)=>a+b),measured=Object.fromEntries(Object.entries(counts).map(([k,n])=>[k,n/total]));
  for(const k of Object.keys(counts)){assert.ok(Math.abs(measured[k]-mix[k]/(1-mix.brush))<=.08,JSON.stringify({latitude,k,mix,measured}));if(mix[k]===0)assert.equal(counts[k],0);}
  console.log('WOOD_MIX',latitude,JSON.stringify(measured));
  // Nearby trees agree more often than distant random trees: species still form patches.
  const family=i=>woods.WOOD_LOOKS[p.looks[i]].id.split('-')[0];
  let close=0,same=0;for(let i=0;i<800;i++)for(let j=i+1;j<1000;j++)if(family(i)!=='brush'&&family(j)!=='brush'&&Math.hypot(p.offsets[3*i]-p.offsets[3*j],p.offsets[3*i+2]-p.offsets[3*j+2])<30){close++;if(family(i)===family(j))same++;}
  const random=Object.values(measured).reduce((n,v)=>n+v*v,0);
  assert.ok(close>10&&same/close>random+.1,'species patches '+same+'/'+close+' versus random '+random);
 }
 const onlyPine=woods.woodPlacements(data,height,{radiusFt:1400,mix:{oak:0,ash:0,aspen:0,pine:1,brush:0}});
 assert.ok(onlyPine.count>0);assert.ok([...onlyPine.looks].every(k=>woods.WOOD_LOOKS[k].id.startsWith('pine')));
});
await test('nearest candidates, tier caps, three common looks, no brush or out-of-range models',async()=>{
 assert.equal(near.NEAR_TREE_FT,120);assert.deepEqual(near.NEAR_TREE_LIMITS,{low:0,medium:0,high:24,max:40});
 for(const tier of ['low','medium','high','max']){
  const {mesh,root}=cards();let builds=0;
  const c=near.mountNearTrees(mesh,{tier,rect:[-10,-10,10,10],wait:async()=>{},buildModel:async()=>{builds++;return fakeModel();}});
  await c.ready;assert.ok(c.candidates.length<=near.NEAR_TREE_LIMITS[tier]);assert.ok(builds<=3);assert.ok(c.meshes.length<=6);
  assert.deepEqual(c.candidates,[...c.candidates].sort((a,b)=>a-b));
  assert.ok(c.candidates.every(i=>mesh.userData.woodPlants.offsets[3*i]<=130));
  if(tier==='low'||tier==='medium'){assert.equal(builds,0);assert.equal(c.meshes.length,0);}
  else {assert.equal(builds,3);assert.ok(c.candidates.length>0);}
  c.dispose();c.dispose();releaseCard(mesh);
 }
 const {mesh}=cards(placements(60,i=>i<2?6:i<4?7:i<6?5:i<18?0:i<30?1:2));
 const c=near.mountNearTrees(mesh,{tier:'max',rect:[-10,-10,10,10],wait:async()=>{},buildModel:async()=>fakeModel()});await c.ready;
 assert.ok(c.candidates.every(i=>![5,6,7].includes(mesh.userData.woodPlants.looks[i])),'rare fourth look and brush stay cards');c.dispose();releaseCard(mesh);
});
await test('named near materials shade leaves and bark through instance colours only',async()=>{
 const {mesh}=cards(placements(1,()=>0));
 const parts=['leaves','branches'].map(name=>{const material=new THREE.MeshStandardMaterial({color:'#aabbcc'});material.name=name;return {geometry:new THREE.BoxGeometry(1,1,1),material};});
 const originals=parts.map(p=>p.material.color.clone());
 const c=near.mountNearTrees(mesh,{tier:'high',rect:[-10,-10,10,10],wait:async()=>{},buildModel:async()=>({parts,triangles:24})});await c.ready;
 assert.equal(c.meshes.length,2);
 for(let i=0;i<2;i++){
  assert.deepEqual(parts[i].material.color,originals[i]);
  const expected=mesh.userData.woodPlants.tints[0]*(i===0?.38:.75);
  for(const key of ['getX','getY','getZ'])assert.ok(Math.abs(c.meshes[i].instanceColor[key](0)-expected)<1e-6);
 }
 c.dispose();releaseCard(mesh);
});
await test('screen-size swap, hysteresis, no gaps/double drawing, still camera and matching transforms/hue',async()=>{
 const {mesh,root}=cards(placements(1,()=>3)),original=mesh.instanceMatrix.array.slice();
 const c=near.mountNearTrees(mesh,{tier:'high',rect:[-10,-10,10,10],wait:async()=>{},buildModel:async()=>fakeModel()});await c.ready;root.updateMatrixWorld(true);
 const p=mesh.userData.woodPlants,camera=new THREE.PerspectiveCamera(38),threshold=plantCardDistance(40*.3048,.08,38);
 const aim=d=>{camera.position.set(30*.3048,2*.3048,-10*.3048+d);camera.updateMatrixWorld(true);c.update(camera);};
 const drawn=()=>[mesh.instanceMatrix.array[0]!==0,c.meshes[0].instanceMatrix.array[0]!==0];
 aim(threshold*1.2);assert.deepEqual(drawn(),[true,false]);aim(threshold*.95);assert.deepEqual(drawn(),[true,false]);aim(threshold*.89);assert.deepEqual(drawn(),[false,true]);
 aim(threshold*.95);assert.deepEqual(drawn(),[false,true]);aim(threshold*1.01);assert.deepEqual(drawn(),[true,false]);assert.equal(c.stats.swaps,2);
 const work=c.stats.checks;for(let i=0;i<50;i++)c.update(camera);assert.equal(c.stats.checks,work,'still camera does no candidate work');
 aim(1);const model=c.meshes[0],a=model.instanceMatrix.array;
 assert.deepEqual(Array.from(a),Array.from(original),'normalised models reuse the exact card transform');
 assert.ok(Math.abs(model.geometry.attributes.plantSeason.getX(0)-woods.woodAutumnHue(3,p.seeds[0]))<1e-6);
 assert.ok(Math.abs(model.instanceColor.getX(0)-p.tints[0])<1e-6);assert.equal(model.castShadow,false);assert.equal(model.receiveShadow,true);
 camera.fov=90;camera.updateProjectionMatrix();aim(200);assert.deepEqual(drawn(),[true,false]);
 const ortho=new THREE.OrthographicCamera(-10,10,10,-10);ortho.updateMatrixWorld();c.update(ortho);assert.deepEqual(drawn(),[false,true]);ortho.top=200;ortho.bottom=-200;c.update(ortho);assert.deepEqual(drawn(),[true,false]);
 c.dispose();assert.deepEqual(Array.from(mesh.instanceMatrix.array),Array.from(original));releaseCard(mesh);
});
await test('paused/failed builds keep cards; cancellation releases every owned resource once',async()=>{
 const {mesh}=cards(placements(1,()=>0)),original=mesh.instanceMatrix.array.slice();let paused=true,builds=0;const waits=[];
 const c=near.mountNearTrees(mesh,{tier:'high',rect:[-10,-10,10,10],wait:()=>new Promise(r=>waits.push(r)),canBuild:()=>!paused,buildModel:async()=>{builds++;return fakeModel();}});
 await turn();assert.equal(builds,0);waits.shift()();await turn();assert.equal(builds,0);assert.deepEqual(mesh.instanceMatrix.array,original);
 paused=false;waits.shift()();await c.ready;assert.equal(builds,1);let geos=0,mats=0,instances=0;
 for(const m of c.meshes){m.geometry.addEventListener('dispose',()=>geos++);m.material.addEventListener('dispose',()=>mats++);m.addEventListener('dispose',()=>instances++);}
 c.dispose();c.dispose();assert.equal(geos,1);assert.equal(mats,1);assert.equal(instances,1);assert.deepEqual(mesh.instanceMatrix.array,original);
 const failed=near.mountNearTrees(mesh,{tier:'high',rect:[-10,-10,10,10],wait:async()=>{},buildModel:async()=>{throw Error('failed tree');}});await failed.ready;assert.equal(failed.meshes.length,0);assert.deepEqual(mesh.instanceMatrix.array,original);assert.match(failed.stats.errors[0],/failed tree/);failed.dispose();
 let resolve;const pending=near.mountNearTrees(mesh,{tier:'high',rect:[-10,-10,10,10],wait:async()=>{},buildModel:()=>new Promise(r=>resolve=r)});await turn();pending.dispose();
 const source=fakeModel();let released=0;source.parts[0].geometry.addEventListener('dispose',()=>released++);source.parts[0].material.addEventListener('dispose',()=>released++);resolve(source);await pending.ready;assert.equal(released,2);assert.equal(pending.meshes.length,0);releaseCard(mesh);
});
await test('real yard models, all look triangles and assembled high/max sampler/attribute/brace limits',async()=>{
 for(let look=0;look<9;look++){
  const start=performance.now(),source=await near.buildWoodModel(woods.WOOD_LOOKS[look]);
  console.log('NEAR_LOOK',woods.WOOD_LOOKS[look].id,source.triangles,'triangles',Math.round(performance.now()-start),'ms',JSON.stringify(source.options));assert.ok(source.triangles<=6250);assert.equal(source.parts.length,2);
  for(const tier of ['high','max'])for(const caster of ['point','spot']){
   const plants=placements(near.NEAR_TREE_LIMITS[tier],()=>look);if(look>=6)plants.shrubs=new Uint8Array(plants.count).fill(1);const {mesh,root}=cards(plants);
   // Each controller owns its geometry/materials; do not reuse disposed sources.
   const c=near.mountNearTrees(mesh,{tier,rect:[-10,-10,10,10],wait:async()=>{},buildModel:async()=>({parts:source.parts.map(p=>({geometry:p.geometry.clone(),material:p.material.clone()})),triangles:source.triangles})});await c.ready;
   const scene=new THREE.Scene(),renderer=new Renderer();scene.add(root);scene.environment=new THREE.Texture();renderer.shadowMap.enabled=true;renderer.shadowMap.type=THREE.PCFShadowMap;
   installStageHaze(scene,{}).prepare();installCloudShadow(scene,{uniforms:createCloudUniforms()}).prepare();installWeatherSurface(scene).prepare();installPlantWind(scene,{tier}).prepare();installSeasons(scene).prepare();
   const lights=makeLights(),q=TIERS[tier].realLights;lights.directional=[{},{}];lights.directionalShadowMap=[{}];lights.hemi=[{}];lights.point=Array(q.point).fill({});lights.spot=Array(q.spot).fill({});lights.rectArea=Array(q.area).fill({});lights[caster+'ShadowMap']=Array(q.shadows).fill({});
   for(const model of c.meshes){
    const src=programSource(renderer,programs(renderer),scene,model,lights),budget=uniformBudget(src[2]);
    const units=budget.samplers.reduce((n,s)=>n+Number(s.match(/\[\s*(\d+)\s*\]/)?.[1]||1),0);let slots=0;
    for(const m of preprocess(src[1]).matchAll(/^\s*(?:attribute|in)\s+(?:highp\s+|mediump\s+)?(\w+)\s+([^;]+);/gm))slots+=m[2].split(',').length*({mat4:4,mat3:3}[m[1]]||1);
    console.log('NEAR_PROGRAM',look,tier,caster,model.material.name,units,slots);assert.ok(units<=16);assert.ok(slots<=16);assert.ok(units>4&&slots>=9);
    for(const s of [1,2]){const text=preprocess(src[s]);assert.equal(text.split('{').length,text.split('}').length);}
    if(model.material.name==='leaves'&&woods.WOOD_LOOKS[look].season==='deciduous')assert.match(src[1],/vSeasonLeaf.y=plantSeason.x/);
    assert.match(src[1],/plantWind/);assert.match(src[2],/weatherSurface/);assert.match(src[2],/stageRing/);assert.match(src[2],/cloud/);
   }
   if(tier==='high')assert.ok(source.triangles*c.candidates.length<=150000);
   c.dispose();releaseCard(mesh);
  }
  for(const p of source.parts){p.geometry.dispose();p.material.dispose();}
 }
});

await test('shrubs have independent caps, two looks, swaps and release',async()=>{
 for(const tier of ['low','medium','high','max']){
  const plants=placements(120,i=>i<50?0:6+(i%3));plants.shrubs=Uint8Array.from({length:120},(_,i)=>i>=50?1:0);plants.offsets.forEach((v,i)=>{if(i%3===0)plants.offsets[i]=30+(i/3)%60;});
  for(let i=50;i<120;i++)plants.heights[i]=3;
  const {mesh,root}=cards(plants),original=mesh.instanceMatrix.array.slice(),c=near.mountNearTrees(mesh,{tier,rect:[-10,-10,10,10],wait:async()=>{},buildModel:async()=>fakeModel()});await c.ready;
  const shrubIndices=c.candidates.filter(i=>mesh.userData.woodPlants.shrubs[i]),trees=c.candidates.filter(i=>!mesh.userData.woodPlants.shrubs[i]);
  assert.ok(shrubIndices.length<=near.NEAR_SHRUB_LIMITS[tier]);assert.equal(trees.length,near.NEAR_TREE_LIMITS[tier]);
  assert.ok(new Set(shrubIndices.map(i=>plants.looks[i])).size<=2);assert.ok(c.meshes.length<=3);
  root.updateMatrixWorld(true);const camera=new THREE.PerspectiveCamera(38);camera.position.set(10,2,0);c.update(camera);const work=c.stats.checks;for(let i=0;i<20;i++)c.update(camera);assert.equal(c.stats.checks,work);
  camera.position.set(1000,1000,1000);c.update(camera);if(shrubIndices.length)assert.ok(c.stats.swaps>0);
  c.dispose();assert.deepEqual(mesh.instanceMatrix.array,original);releaseCard(mesh);
 }
});
await test('all real near shrubs stay within 3000 triangles and four draws',async()=>{
 for(const k of [6,7,8]){
  const model=await near.buildWoodModel(woods.WOOD_LOOKS[k]);console.log('NEAR_SHRUB',woods.WOOD_LOOKS[k].id,model.triangles);
  assert.ok(model.triangles<=3000);assert.ok(model.triangles*24<=72000);assert.ok(model.parts.length<=2);
  for(const p of model.parts){p.geometry.dispose();p.material.dispose();}
 }
});
finish();
"""

if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=240)
    print(out)
    raise SystemExit(1 if code is None or code else 0)
