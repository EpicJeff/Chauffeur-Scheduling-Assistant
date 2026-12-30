"""Yard live cards: ownership, binding and real r187 shader budgets under Node."""
from pathlib import Path
from test_twin_seasons_js import CENSUS_PREFIX
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = CENSUS_PREFIX + r"""
const {createHash}=await import('node:crypto');
const woods=await import(file('static/twin/neighbourhood/plants.js'));
const {installSeasons}=await import(file('static/twin/sky/seasons.js'));
const {installWeatherSurface}=await import(file('static/twin/sky/weather_surface.js'));
const {TIERS,livePlantCardsFor}=await import(file('static/twin/twin_tiers.js'));
const Y=await import(file('static/twin/twin_yard.js'));
const {handCardGeometry}=await import(file('static/twin/hand_plant_scene.js'));
const {cloneMaterial}=await import(file('static/twin/material_clone.js'));
const hash=s=>createHash('sha256').update(s).digest('hex');
const lightSet=(tier,shadows=false)=>{const l=makeLights(),q=TIERS[tier].realLights;if(shadows){l.directionalShadowMap=[{}];l.spotShadowMap=Array(q.shadows).fill({});}l.directional=[{},{}];l.hemi=[{}];l.point=Array(q.point).fill({});l.spot=Array(q.spot).fill({});l.rectArea=Array(q.area).fill({});return l;};
const setup=(scene)=>{scene.environment=new THREE.CubeTexture();scene.environment.isPMREMTexture=true;scene.environment.mipmaps=[{width:256,height:256}];installStageHaze(scene,{}).prepare();installCloudShadow(scene,{uniforms:createCloudUniforms()}).prepare();installWeatherSurface(scene).prepare();return installSeasons(scene);};
await test('woods final vertex and fragment hashes pinned before refactor',()=>{
 const hashes=[];
 for(const tier of ['low','high'])for(const surface of [false,true]){
  const height=Object.assign(()=>0,{rect:[-10,-10,10,10]}),scene=new THREE.Scene(),renderer=new Renderer();renderer.shadowMap.enabled=false;
  const mesh=woods.woodMesh(woods.woodPlacements({radius_ft:450,cover:[],roads:[],houses:[]},height,{},[[200,0,32,.3]]),{texture:new THREE.Texture(),...(surface?{surfaceTexture:new THREE.Texture()}:{}),layout:woods.woodAtlasLayout(),aspects:woods.WOOD_LOOKS.map(()=>.7)});mesh.receiveShadow=true;scene.add(mesh);setup(scene).prepare();
  const s=programSource(renderer,programs(renderer),scene,mesh,lightSet(tier));hashes.push([hash(preprocess(s[1])),hash(preprocess(s[2]))]);
 }
 console.log('WOOD_HASHES',JSON.stringify(hashes));
 assert.deepEqual(hashes,[["8d9b32abdc1d56653bf38ecf48188bfdcd9348ce37640eb5d5fc098ec3eb9173","4b9ca58397e025b58256927d146b1df6300753a3176e2cb6adf519531a9523a8"],["8d9b32abdc1d56653bf38ecf48188bfdcd9348ce37640eb5d5fc098ec3eb9173","7d12aa2f3832002db8664f0e29990b7698b3d0166af8319be386060e94bc44a0"],["8d9b32abdc1d56653bf38ecf48188bfdcd9348ce37640eb5d5fc098ec3eb9173","615e6b7dd1be69914cc9a0bc609c420d2c8a8dce06914efe251c47b328089894"],["8d9b32abdc1d56653bf38ecf48188bfdcd9348ce37640eb5d5fc098ec3eb9173","318b8b9054e3fa18e458830969370a4b4d6ccaa14f0a9323f683b8d70279a44d"]]);
});
if(input.pinOnly){finish();}else{
await test('live switch overrides and weak chips',()=>{
 const gl=name=>({getExtension:()=>({UNMASKED_RENDERER_WEBGL:1}),getParameter:()=>name});
 for(const [search,name,want] of [['','Desktop',true],['','V3D 7.1',false],['plantlight=1','VideoCore',true],['plantlight=0','Desktop',false],['plantlight=no','V3D',false]]){assert.equal(livePlantCardsFor(new URLSearchParams(search),gl(name)),want);for(const tier of ['low','medium','high','max'])for(const bakedPlantCards of [false,true]){const options={livePlantCards:livePlantCardsFor(new URLSearchParams(search),gl(name)),bakedPlantCards};assert.equal(Y.plantCardKind(tier,options),bakedPlantCards?'baked':want?'live':'plain');assert.equal(Y.yardKey({buildings:[],site:{}},{materials:{}},tier,options),Y.yardKey({buildings:[],site:{}},{materials:{}},tier,{...options,livePlantCards:want}));}}
 const before=Object.getOwnPropertyDescriptor(globalThis,'navigator');
 try{Object.defineProperty(globalThis,'navigator',{value:{hardwareConcurrency:4},configurable:true});assert.equal(livePlantCardsFor(new URLSearchParams(),gl('Desktop')),false);}
 finally{if(before)Object.defineProperty(globalThis,'navigator',before);else delete globalThis.navigator;}
});
const {setPlantMixes}=await import(file('static/twin/plant_mixes.js'));
const {disposeObject}=await import(file('static/twin/twin_library.js'));
const kit={materials:{}},look={key:'Oak Medium',preset:'Oak Medium',seasonKind:'deciduous'};
const fixture=()=>({buildings:[],site:{planting:[{id:'oak',preset:'Oak Medium',height:20,seed:1,at:[0,0],tint:'#aabbcc'}]}});
const meshes=root=>{const a=[];root.traverse(o=>{if(o.isMesh&&o.material.name.startsWith('plant card:'))a.push(o);});return a;};
const release=(root,keep=new Set())=>disposeObject(root,{keepMaterials:keep,skipMaterials:root.userData.releasePlants(keep)});
const build=async(plan,options={})=>(await Y.buildYard(plan,kit,options.tier||'low',{renderer:new Renderer(),canPrebake:()=>false,livePlantCards:true,...options})).group;
await test('plain and baked literal keys unchanged, live keys distinct',()=>{
 assert.equal(Y.plantCardKey(look,1),'plant_card:["Oak Medium",1]');
 assert.equal(Y.plantCardKey(look,1,'baked'),'plant_card:["Oak Medium",1,"baked-surface"]');
 assert.equal(Y.plantCardKey(look,1,'live'),'plant_card:["Oak Medium",1,"live-surface"]');
 for(const tier of ['low','medium','high','max'])for(const bakedPlantCards of [false,true])for(const livePlantCards of [false,true]){
  assert.equal(Y.plantCardKind(tier,{bakedPlantCards,livePlantCards}),bakedPlantCards?'baked':livePlantCards?'live':'plain');
 }
 const p=fixture(),plain=Y.yardPartKeys(p,kit,'low'),live=Y.yardPartKeys(p,kit,'low',{livePlantCards:true});
 // A real renderer cannot be stringified: the key holds the yes or no, never the object.
 const loop={};loop.self=loop;assert.equal(Y.yardKey(p,kit,'low',{renderer:loop,livePlantCards:true}),JSON.stringify(live));
 assert.doesNotMatch(process.getBuiltinModule('node:fs').readFileSync(new URL(file('static/twin/twin_view.js')),'utf8'),/yard(?:Part)?Keys?\([^\n]*?renderer:renderer3/,'the viewer keeps the renderer out of the key');
 assert.notEqual(plain.plants,live.plants);assert.notEqual(Y.yardKey(p,kit,'medium'),Y.yardKey(p,kit,'medium',{livePlantCards:true}));
});
await test('bake and model sources stay plain, and their keys never see the live flag',async()=>{
 for(const tier of ['low','medium','high','max'])for(const flag of ['bakeSource','modelSource']){
  const baseline={[flag]:true},requested={...baseline,livePlantCards:true};
  assert.equal(Y.plantCardKind(tier,{...requested,bakedPlantCards:true}),'plain');
  for(const options of [baseline,requested])assert.equal(JSON.stringify(Y.yardPartKeys(fixture(),kit,tier,options)),JSON.stringify(Y.yardPartKeys(fixture(),kit,tier,baseline)));
  assert.doesNotMatch(JSON.stringify(Y.yardPartKeys(fixture(),kit,tier,requested)),/live-plants|live-surface/);
  const root=(await Y.buildYard(fixture(),kit,tier,{...requested,renderer:new Renderer(),canPrebake:()=>false})).group;
  assert.ok([...root.userData.materials.values()].every(m=>!m.userData.plantCardLive));release(root);
 }
});
await test('Low build without renderer gates live cards to plain',async()=>{
 const root=await build(fixture(),{renderer:null});
 assert.ok(meshes(root).length);
 for(const o of meshes(root)){assert.equal(o.material.userData.plantCardKind,'plain');assert.equal(o.material.userData.plantCardLive,undefined);}
 release(root);
});
await test('view getter reports finished cards and reads replacement yards',()=>{
 const source=process.getBuiltinModule('node:fs').readFileSync(new URL(file('static/twin/twin_view.js')),'utf8');
 const body=source.match(/get plantCards\(\) \{([\s\S]*?)\n    \},/);assert.ok(body,'view has a getter');
 const read=new Function('bakedHouse','tier','livePlantCards','yardGroup',body[1]);
 let yard=new THREE.Group();const mat=new THREE.MeshBasicMaterial();yard.add(new THREE.Mesh(new THREE.PlaneGeometry(),mat));yard.userData.materials=new Map([['test',mat]]);
 assert.equal(read(false,'low',true,yard),'live-pending','placeholder still preparing');
 Object.assign(mat.userData,{plantCardKind:'live',plantCardLive:true});assert.equal(read(false,'low',true,yard),'live');
 delete mat.userData.plantCardLive;assert.equal(read(false,'low',true,yard),'plain');
 yard=new THREE.Group();assert.equal(read(false,'low',true,yard),'live-pending','replacement yard');
 assert.equal(read(false,'low',false,yard),'plain');assert.equal(read(false,'medium',true,yard),'live-pending');assert.equal(read(true,'low',false,yard),'baked');
});
await test('viewer, editor and bed cards retain live metadata across tint edits',async()=>{
 const mix={id:'test',revision:1,fill:.8,inset_ft:.5,rows:[{id:'bush',plant:{preset:'Bush 1'},weight:1,height_ft:[2,3],width_ft:[2,3],depth_ft:[2,3],clump:[1,1]}]};setPlantMixes([mix]);
 for(const tier of ['low','medium','high','max'])for(const viewing of [false,true]){
  const plan=fixture();plan.site.beds=[{id:'bed',polygon:[[25,0],[40,0],[40,15],[25,15]],plants:{mix:mix.id,seed:1}}];
  let root=await build(plan,{viewing,tier});for(const cell of root.children)await cell.userData.ensureBedPlantCards?.();assert.ok(meshes(root).length);
  for(const tint of ['#aabbcc','#445566']){
   for(const o of meshes(root)){assert.equal(o.material.userData.plantCardLive,true);assert.ok(o.material.userData.plantSurfaceMap);assert.equal(o.material.defines.PLANT_CARD_LIVE,1);assert.equal(o.material.defines.USE_PLANT_SURFACE_MAP,1);assert.equal(o.material.userData.plantCaster,undefined);assert.equal(o.userData.plantCasterPlacements,undefined);}
   plan.site.planting[0].tint=tint;const next=await build(plan,{viewing,tier,previous:root});next.userData.adoptParts();for(const cell of next.children)await cell.userData.ensureBedPlantCards?.();release(root,new Set(next.userData.materials.values()));root=next;
  }
  const bed=root.children.find(o=>o.userData.bedPlantsFor==='bed');assert.ok(bed);assert.ok(meshes(bed).length,'real bed cards were built');
  release(root);
 }
});
await test('switching kinds never borrows a different card and releases textures once',async()=>{
 let root=null,previousKind=null;const old=[],counts=new Map();
 for(const [tier,kind] of [['medium','live'],['low','live'],['high','live'],['low','baked'],['medium','live']]){
  const next=(await Y.buildYard(fixture(),kit,tier,{renderer:new Renderer(),canPrebake:()=>false,viewing:true,previous:root,livePlantCards:kind==='live',bakedPlantCards:kind==='baked'})).group;next.userData.adoptParts();
  for(const cell of next.children.filter(o=>o.userData.handPlantCell))await cell.userData.ensureBedPlantCards();
  assert.equal(meshes(next).length,1,'same single hand card draw for all kinds');
  const mat=meshes(next)[0].material,texture=mat.map;if(previousKind!==kind)assert.ok(!old.includes(texture));else assert.equal(texture,old.at(-1),'Low and Medium share live pictures');old.push(texture);previousKind=kind;
  assert.equal(!!mat.userData.plantCardLive,kind==='live');assert.equal(!!mat.userData.plantCaster,kind==='baked');
  for(const t of [texture,mat.userData.plantSurfaceMap].filter(t=>t&&!counts.has(t))){counts.set(t,0);t.addEventListener('dispose',()=>counts.set(t,counts.get(t)+1));}
  if(root)release(root,new Set(next.userData.materials.values()));root=next;
 }
 const same=(await Y.buildYard(fixture(),kit,'medium',{renderer:new Renderer(),canPrebake:()=>false,previous:root,viewing:true,livePlantCards:true})).group;same.userData.adoptParts();const kept=meshes(same)[0].material;assert.equal(kept.map,old.at(-1));release(root,new Set(same.userData.materials.values()));assert.equal(counts.get(kept.map),0);assert.equal(counts.get(kept.userData.plantSurfaceMap),0);release(same);
 for(const n of counts.values())assert.equal(n,1);
});
await test('surface failure preserves ordinary colour and cached live request, without retry',async()=>{
 const renderer=new Renderer(),render=renderer.render.bind(renderer);let surfaceRenders=0;
 renderer.render=(scene,camera)=>{let surface=false;scene.traverse(o=>{if(o.material?.uniforms?.uUseDepthOcc)surface=true;});if(surface){surfaceRenders++;throw Error('surface unavailable');}return render(scene,camera);};
 const warnings=[],warn=console.warn;console.warn=(...args)=>warnings.push(args);
 const plan=fixture();plan.site.planting.push({...plan.site.planting[0],id:'second',preset:'Bush 1',seed:2,at:[30,0]});
 let root;try{root=await build(plan,{renderer});}finally{console.warn=warn;}
 const mat=meshes(root)[0].material;
 assert.equal(warnings.length,1);assert.match(warnings[0][0],/plant card surface picture/i);assert.match(String(warnings[0][1]),/surface unavailable/);
 for(const o of meshes(root))assert.equal(o.material.userData.plantCardLive,undefined);

 assert.equal(surfaceRenders,2);assert.equal(mat.userData.plantCardLive,undefined);assert.equal(mat.userData.plantSurfaceMap,undefined);assert.ok(mat.map);
 assert.ok(root.userData.materials.has('plant_card:["Oak Medium",1,"live-surface"]'));
 plan.site.planting[0].tint='#112233';
 const next=await build(plan,{renderer,previous:root});next.userData.adoptParts();assert.equal(meshes(next)[0].material.map,mat.map);assert.equal(surfaceRenders,2);
 release(root,new Set(next.userData.materials.values()));release(next);
});
await test('higher tiers defer far cards, keep near models, and fall back without retries',async()=>{
 for(const tier of ['medium','high','max'])for(const fail of [false,true]){
  const renderer=new Renderer();let renders=0,surfaceRenders=0;
  renderer.render=scene=>{renders++;scene.traverse(o=>{if(o.material?.uniforms?.uUseDepthOcc){surfaceRenders++;if(fail)throw Error('surface unavailable');}});};
  const warnings=[],warn=console.warn;console.warn=(...a)=>warnings.push(a);
  let root;try{
   root=(await Y.buildYard(fixture(),kit,tier,{renderer,viewing:true,livePlantCards:true,canPrebake:()=>false})).group;
   assert.equal(renders,0,'no far picture bake on first frame');
   const cells=root.children.filter(o=>o.userData.handPlantCell);assert.ok(cells.length);
   const near=[];for(const cell of cells)cell.levels[0].object.traverse(o=>{if(o.isMesh)near.push([o,o.geometry,o.material]);});
   assert.ok(near.length);assert.ok(near.every(([o])=>!o.material.userData.plantCardLive));
   for(const cell of cells){const distance=cell.levels[1].distance;await cell.userData.ensureBedPlantCards();assert.equal(cell.levels[1].distance,distance);await cell.userData.ensureBedPlantCards();}
   assert.ok(meshes(root).length);for(const o of meshes(root)){assert.equal(!!o.material.userData.plantCardLive,!fail);assert.equal(o.material.userData.plantCaster,undefined);}
   for(const [o,g,m] of near){assert.equal(o.geometry,g);assert.equal(o.material,m);}
   assert.equal(warnings.length,0,'single page warning already emitted by Low failure');assert.ok(surfaceRenders>0);const count=surfaceRenders;for(const cell of cells)await cell.userData.ensureBedPlantCards();assert.equal(surfaceRenders,count);
  }finally{console.warn=warn;if(root)release(root);}
 }
});
await test('single sample pictures, scratch lifetime and asynchronous pass warming',async()=>{
 for(const failure of ['none','colour','depth','surface','cancel','dispose','copy','read'])for(const msaa of [0,4])for(const ordinaryLeafColour of [true,false]){
  const r=new Renderer();r.capabilities={isWebGL2:true,maxSamples:msaa};
  const targets=new Map(),copies=[],compiled=new Map();let cancelled=false,waits=0,draws=0;
  const watch=t=>{if(t&&!targets.has(t)){targets.set(t,0);t.addEventListener('dispose',()=>targets.set(t,targets.get(t)+1));}};
  const set=r.setRenderTarget.bind(r);r.setRenderTarget=t=>{watch(t);set(t);};r.initRenderTarget=watch;
  r.copyTextureToTexture=(src,dst)=>{copies.push([src,dst]);assert.equal(src.image.width,dst.image.width);assert.equal(src.colorSpace,dst.colorSpace);if(failure==='copy')throw Error('copy');};
  const category=m=>m.uniforms?.uUseDepthOcc?'surface':m.uniforms?.uMap?'depth':'colour';
  r.render=scene=>{draws++;scene.traverse(o=>{if(o.isMesh)for(const m of [o.material].flat()){
   assert.ok(compiled.has(m),'draw must use warmed material');
   const target=compiled.get(m).target,actual=r.getRenderTarget();
   assert.deepEqual([actual.samples,actual.depthBuffer,actual.texture.colorSpace],[target.samples,target.depthBuffer,target.texture.colorSpace],'draw uses the compiled target program state');
  }});};
  const compileAsync=(scene,cam)=>{
   const target=r.getRenderTarget(),bound=[];scene.traverse(o=>{if(o.isMesh)bound.push(...[o.material].flat());});
   for(const m of bound){assert.ok(!compiled.has(m),'one compile per retained material');compiled.set(m,{target,category:category(m)});}
   const kind=category(bound[0]);
   return Promise.resolve().then(()=>{
    waits++;assert.equal(r.getRenderTarget(),null,'no renderer state during wait');assert.ok(!scene.children.some(o=>o.isGroup),'tree detached during wait');
    if(failure==='cancel'&&kind==='depth')cancelled=true;
    if(failure==='dispose'&&kind==='depth')Y.releaseCardBakeMaterials(r);
    if(failure===kind)throw Error(kind);
   });
  };
  const geometry=new THREE.PlaneGeometry(2,3),material=new THREE.MeshStandardMaterial();
  const sourceVariant={meshes:[{geometry,material,matrix:new THREE.Matrix4()}],bounds:new THREE.Box3(new THREE.Vector3(-1,-1.5,0),new THREE.Vector3(1,1.5,0)),size:new THREE.Vector3(2,3,0)};
  const options={seasonKind:'deciduous',sourceVariant,useRenderTarget:true,captureSurface:true,ordinaryLeafColour,skipPlantCaster:true,compileAsync,draw:()=>!cancelled,readSurface:t=>{assert.equal(t.samples,0);assert.equal(t.depthBuffer,false);if(failure==='read')throw Error('read');}};
  let card,error;try{card=await Y.bakePreset('Oak Medium',1,r,null,'deciduous',options);}catch(e){error=e;}
  assert.equal(r.getRenderTarget(),null);
  if(['colour','dispose','copy'].includes(failure)||!ordinaryLeafColour&&['depth','surface','read'].includes(failure))assert.ok(error);else assert.equal(error,undefined);
  if(failure==='cancel')assert.equal(card,null);
  if(card){
   assert.equal(!!card.surfaceTexture,failure==='none');
   for(const tex of [card.texture,card.surfaceTexture].filter(Boolean)){
    const t=[...targets.keys()].find(t=>t.texture===tex);assert.ok(t);assert.equal(t.samples,0);assert.equal(t.depthBuffer,false);assert.equal(tex.generateMipmaps,true);
    assert.equal(targets.get(t),0);tex.dispose();tex.dispose();assert.equal(targets.get(t),1);
   }
   card.material.dispose();
  }
  for(const [t,n] of targets)if(t.samples>0)assert.equal(n,1,'scratch released at queue idle');
  if(failure==='none'){
   const before=waits;
   const again=await Y.bakePreset('Oak Medium',2,r,null,'deciduous',options);
   assert.equal(waits,before,'second look reuses all warmed depth, surface and colour materials');
   assert.deepEqual(new Set([...compiled.values()].map(v=>v.category)),new Set(['colour','depth','surface']));
   again.texture.dispose();again.surfaceTexture.dispose();again.material.dispose();
  }
  Y.releaseCardBakeMaterials(r);for(const n of targets.values())assert.equal(n,1,'all targets retired exactly once');
  geometry.dispose();material.dispose();
 }
});
await test('a resize or floor cut made during a compile wait is kept after the bake',async()=>{
 for(const phase of [1,2,3])for(const fail of ['none','compile','release']){
  const r=new Renderer();r.capabilities={isWebGL2:true,maxSamples:4};r.clippingPlanes=[];r.toneMapping=THREE.ACESFilmicToneMapping;
  let view=new THREE.Vector4(0,0,800,600);r.setViewport=v=>{view=v.clone();};r.getViewport=v=>v.copy(view);
  const cut=[new THREE.Plane(new THREE.Vector3(0,-1,0),3)];let waits=0;
  const compileAsync=()=>Promise.resolve().then(()=>{
   if(++waits!==phase)return;
   assert.equal(r.toneMapping,THREE.ACESFilmicToneMapping,'the view has its own state during the wait');
   r.setViewport(new THREE.Vector4(0,0,1024,300));r.clippingPlanes=cut;r.toneMapping=THREE.AgXToneMapping;
   if(fail==='release')Y.releaseCardBakeMaterials(r);
   if(fail==='compile')throw Error('compile');
  });
  const geometry=new THREE.PlaneGeometry(2,3),material=new THREE.MeshStandardMaterial();
  const sourceVariant={meshes:[{geometry,material,matrix:new THREE.Matrix4()}],bounds:new THREE.Box3(new THREE.Vector3(-1,-1.5,0),new THREE.Vector3(1,1.5,0)),size:new THREE.Vector3(2,3,0)};
  const card=await Y.bakePreset('Oak Medium',1,r,null,'deciduous',{seasonKind:'deciduous',sourceVariant,useRenderTarget:true,captureSurface:true,ordinaryLeafColour:true,skipPlantCaster:true,compileAsync}).catch(()=>null);
  assert.ok(waits>=phase,'the wait happened');
  assert.deepEqual(view.toArray(),[0,0,1024,300]);assert.equal(r.clippingPlanes,cut);assert.equal(r.toneMapping,THREE.AgXToneMapping);
  card?.texture.dispose();card?.surfaceTexture?.dispose();card?.material.dispose();Y.releaseCardBakeMaterials(r);geometry.dispose();material.dispose();
 }
});
await test('live surface capture uses ordinary colour on the main target and retires partial targets',async()=>{
 for(const fail of ['none','depth','surface','readback']){
  const renderer=new Renderer(),targets=new Map(),colours=[],seen=new Set();let calls=0;
  const set=renderer.setRenderTarget.bind(renderer);renderer.setRenderTarget=t=>{set(t);if(t&&!targets.has(t)){targets.set(t,0);t.addEventListener('dispose',()=>targets.set(t,targets.get(t)+1));}};
  renderer.render=scene=>{calls++;assert.ok(renderer.getRenderTarget(),'all passes use main render targets');scene.traverse(o=>{if(o.material)seen.add(o.material);});if(calls===1)scene.traverse(o=>{if(o.material)colours.push(o.material.name);});if(fail==='depth'&&calls===2||fail==='surface'&&calls===5)throw Error(fail);};
  const geometry=new THREE.PlaneGeometry(2,3),material=new THREE.MeshStandardMaterial({name:'leaves'}),sourceVariant={meshes:[{geometry,material,matrix:new THREE.Matrix4()}],bounds:new THREE.Box3(new THREE.Vector3(-1,-1.5,0),new THREE.Vector3(1,1.5,0)),size:new THREE.Vector3(2,3,0)};
  const card=await Y.bakePreset('Oak Medium',1,renderer,null,'deciduous',{seasonKind:'deciduous',sourceVariant,useRenderTarget:true,captureSurface:true,ordinaryLeafColour:true,skipPlantCaster:true,readSurface:()=>{if(fail==='readback')throw Error(fail);}});
  assert.ok(colours.every(n=>n.startsWith('plant card bake:')),'colour uses the ordinary bake materials');assert.ok(card.texture);assert.equal(!!card.surfaceTexture,fail==='none');assert.equal(card.plantCaster,null);
  card.texture.dispose();card.surfaceTexture?.dispose();card.material.dispose();Y.releaseCardBakeMaterials(renderer);
  for(const n of targets.values())assert.equal(n,1,'each partial or transferred target retired once');
  for(const m of seen)if(m.uniforms?.uMap)assert.equal(m.uniforms.uMap.value,null);
  const before=calls;assert.equal(await Y.bakePreset('Oak Medium',1,renderer,null,'deciduous',{sourceVariant,useRenderTarget:true,captureSurface:true,ordinaryLeafColour:true,skipPlantCaster:true,draw:()=>false}),null);assert.equal(calls,before);
  geometry.dispose();material.dispose();
 }
});
await test('binding is stable per picture and two pictures share a program key; baked never patched',()=>{
 const scene=new THREE.Scene(),mats=[0,1].map(()=>{const m=new THREE.MeshStandardMaterial({map:new THREE.Texture()});Object.assign(m.userData,{seasonCardAtlas:2,seasonFoliage:'card',plantCardLive:true});Object.defineProperty(m.userData,'plantSurfaceMap',{value:new THREE.Texture()});m.defines={PLANT_CARD_LIVE:1,USE_PLANT_SURFACE_MAP:1};return cloneMaterial(m);});
 for(const m of mats)scene.add(new THREE.Mesh(handCardGeometry(.7),m));
 const seasons=installSeasons(scene);seasons.prepare();const hooks=mats.map(m=>m.onBeforeCompile);seasons.prepare();mats.forEach((m,i)=>assert.equal(m.onBeforeCompile,hooks[i]));
 const compiled=mats.map(m=>{const s={...THREE.ShaderLib.standard,uniforms:{}};m.onBeforeCompile(s);assert.equal(s.uniforms.plantSurfaceMap.value,m.userData.plantSurfaceMap);return s;});
 assert.equal(mats[0].customProgramCacheKey(),mats[1].customProgramCacheKey());assert.notEqual(compiled[0].uniforms.plantSurfaceMap,compiled[1].uniforms.plantSurfaceMap);
 const baked=cloneMaterial(mats[0]);baked.userData.bakedPlant=true;const before=baked.onBeforeCompile;scene.add(new THREE.Mesh(handCardGeometry(.7),baked));seasons.prepare();assert.equal(baked.onBeforeCompile,before);
 const bakedSource=cloneMaterial(mats[0]);delete bakedSource.userData.plantCardLive;delete bakedSource.defines.PLANT_CARD_LIVE;scene.add(new THREE.Mesh(handCardGeometry(.7),bakedSource));seasons.prepare();assert.doesNotMatch(bakedSource.customProgramCacheKey(),/plant-card-live/);
});
await test('real final yard programs, snow, missing anchors and attribute/varying/texture budgets',async()=>{
 const {patchLivePlantCardLight}=await import(file('static/twin/plant_card_light.js'));assert.throws(()=>patchLivePlantCardLight({vertexShader:'',fragmentShader:''}),/Yard card missing anchor/);
 let maxAttrs=0,maxRows=0,maxUnits=0;
 for(const tier of ['low','medium','high','max'])for(const instanced of [false,true])for(const live of [false,true]){
  const scene=new THREE.Scene(),renderer=new Renderer();renderer.shadowMap.enabled=TIERS[tier].shadows;renderer.shadowMap.type=THREE.PCFShadowMap;renderer.toneMapping=THREE.NoToneMapping;
  const mat=new THREE.MeshStandardMaterial({map:new THREE.Texture(),alphaTest:.45});Object.assign(mat.userData,{seasonCardAtlas:2,seasonFoliage:'card'});
  if(live){mat.userData.plantCardLive=true;Object.defineProperty(mat.userData,'plantSurfaceMap',{value:new THREE.Texture()});mat.defines={PLANT_CARD_LIVE:1,USE_PLANT_SURFACE_MAP:1};}
  const geo=handCardGeometry(.7);if(instanced){mat.defines={...mat.defines,PLANT_CARD_INSTANCING:1};geo.setAttribute('plantSeason',new THREE.InstancedBufferAttribute(new Float32Array([.5,.3,.7]),3));}
  const mesh=instanced?new THREE.InstancedMesh(geo,mat,1):new THREE.Mesh(geo,mat);mesh.receiveShadow=true;scene.add(mesh);setup(scene).prepare();
  const s=programSource(renderer,programs(renderer),scene,mesh,lightSet(tier,TIERS[tier].shadows)),v=preprocess(s[1]),f=preprocess(s[2]);
  let attrs=0;for(const m of v.matchAll(/^\s*(?:attribute|in)\s+(?:highp\s+|mediump\s+)?(\w+)\s+([^;]+);/gm))attrs+=m[2].split(',').length*({mat4:4,mat3:3}[m[1]]||1);
  const lanes=[0,0,0,0,0],seen=new Set();for(const m of f.matchAll(/(?:^|;)\s*(?:varying|in)\s+(?:(?:highp|mediump|lowp)\s+)?(float|vec[234])\s+([^;(){}]+)(?=;)/gm))for(const part of m[2].split(',')){const [,name,n]=part.trim().match(/^(\w+)(?:\s*\[\s*(\d+)\s*\])?$/);if(name==='vClipPosition')continue;assert.ok(!seen.has(name));seen.add(name);lanes[m[1]==='float'?1:Number(m[1].slice(3))]+=Number(n||1);}
  const rows=lanes[4]+lanes[3]+Math.ceil(lanes[2]/2)+Math.ceil(Math.max(0,lanes[1]-lanes[3]-(lanes[2]%2)*2)/4),units=uniformBudget(s[2]).samplers.reduce((n,s)=>n+Number(s.match(/\[\s*(\d+)\s*\]/)?.[1]||1),0);
  console.log('YARD_CENSUS',JSON.stringify({tier,instanced,live,attrs,rows,units}));assert.ok(attrs<=16);assert.ok(rows<=15);assert.ok(units<=16);
  if(live){maxAttrs=Math.max(maxAttrs,attrs);maxRows=Math.max(maxRows,rows);maxUnits=Math.max(maxUnits,units);assert.match(f,/plantCardSnow/);assert.match(f,/float snowAmount = woodSnowAmount/);assert.match(f,/bpCrownSurf/);assert.doesNotMatch(f,/woodSnowFar|woodSnowNoise|woodSnowFade/);const snow=f.slice(f.indexOf('  if (woodSnowAmount > 0.0)'));assert.ok(snow.indexOf('diffuseColor.rgb')>snow.indexOf('if (snowAmount > 0.0)'));if(TIERS[tier].shadows)assert.match(f,/getShadow\( directionalShadowMap/);assert.match(f,/woodSnowAmount=weatherExposure/);assert.match(f,/float bpExtSun = 1.0;/);assert.doesNotMatch(f,/vWoodTile|woodTileSize|bakedPlantSun/);assert.match(f,/textureLod\(plantSurfaceMap/);}
  for(const text of [v,f])assert.equal(text.split('{').length,text.split('}').length);
 }
 console.log('YARD_MAX',JSON.stringify({maxAttrs,maxRows,maxUnits}));
});
finish();
}
"""


if __name__ == '__main__':
    import sys
    payload = {'root': ROOT.as_posix(), 'pinOnly': '--pin-only' in sys.argv}
    code, output = run_node(DRIVER, payload, timeout=180)
    print(output)
    raise SystemExit(code or 0)
