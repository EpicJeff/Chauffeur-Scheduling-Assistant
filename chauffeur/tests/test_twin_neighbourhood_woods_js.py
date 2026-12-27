"""Woods placement, atlas ownership and real card shader contracts under Node."""
from pathlib import Path
from twin_editor_dom import run_node
from test_twin_seasons_js import CENSUS_PREFIX

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r"""
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {registerHooks} from 'node:module';
const input=JSON.parse(readFileSync(process.argv[2],'utf8'));
registerHooks({resolve(s,c,n){if(s==='three')return {url:pathToFileURL(input.root+'/static/vendor/three-r187/three.module.js').href,shortCircuit:true};if(s.startsWith('three/addons/'))return {url:pathToFileURL(input.root+'/static/vendor/three-r187/addons/'+s.slice(13)).href,shortCircuit:true};return n(s,c);},load(u,c,n){return u.startsWith('file:')&&u.endsWith('.js')?{...n(u,{...c,format:'module'}),format:'module'}:n(u,c);}});
const file=p=>pathToFileURL(input.root+'/static/twin/'+p).href;
const THREE=await import('three'),p=await import(file('neighbourhood/plants.js')),g=await import(file('neighbourhood/geometry.js'));
let passed=0,failed=0;
async function test(name,fn){try{await fn();passed++;console.log('ok',name);}catch(e){failed++;console.log('FAIL',name,e.stack);}}
const ring=(x,y,w,h)=>[[x,y],[x+w,y],[x+w,y+h],[x,y+h]];
const data={radius_ft:1100,roads:[{width_ft:20,points:[[-600,100],[600,100]]}],houses:[{outline:ring(200,200,60,60)}],cover:[{kind:'wood',rings:[ring(-900,-900,1800,1800)]},{kind:'water',rings:[ring(-300,-300,100,100)]}]};
const height=Object.assign(()=>0,{rect:[-80,-60,80,60]});
await test('deterministic clumps, exclusions, edge heights, variety and caps',()=>{
 const a=p.woodPlacements(data,height,{radiusFt:1100});assert.deepEqual(a,p.woodPlacements(data,height,{radiusFt:1100}));
 assert.equal(a.count,6000);assert.equal(p.woodPlacements(data,height,{radiusFt:1100,tier:'low'}).count,1500);
 let edge=[],inside=[],nearest=[];const looks=new Set(),oldCells=new Map();
 for(let i=0;i<a.count;i++){const x=a.offsets[i*3],y=-a.offsets[i*3+2],look=p.WOOD_LOOKS[a.looks[i]];looks.add(look.id);
 assert.ok(!(x>-80&&x<80&&y>-60&&y<60));assert.ok(Math.abs(x)>600||Math.abs(y-100)>13);assert.ok(!(x>200&&x<260&&y>200&&y<260));assert.ok(!(x>-300&&x<-200&&y>-300&&y<-200));
 assert.ok(Math.hypot(x,y)<=1100);assert.ok(a.heights[i]>=look.height_ft[0]-1e-5&&a.heights[i]<=look.height_ft[1]+1e-5);
 (a.edges[i]<30?edge:inside).push(a.heights[i]);
 const cell=`${Math.floor(x/Math.sqrt(450))}:${Math.floor(y/Math.sqrt(450))}`;oldCells.set(cell,(oldCells.get(cell)||0)+1);
 if(i<150){let d=Infinity;for(let j=0;j<a.count;j++)if(i!==j)d=Math.min(d,Math.hypot(x-a.offsets[j*3],y+a.offsets[j*3+2]));nearest.push(d);}
 }
 const mean=a=>a.reduce((n,v)=>n+v,0)/a.length;assert.ok(mean(edge)<mean(inside)*.7);assert.ok(looks.size>=4);assert.ok(Math.max(...nearest)-Math.min(...nearest)>5);
 assert.ok(Math.max(...oldCells.values())>1,'new placements do not retain one tree per old grid cell');
 const interiorOnly=p.woodPlacements({...data,cover:[{kind:'wood',rings:[ring(-2000,-2000,4000,4000)]}]},height);
 assert.ok(new Set(interiorOnly.looks).size>=4,'large woods retain four species even with no edge in the stage');
 console.log('FULL_WOOD',a.count,'LOW',1500,'TRIANGLES',a.count*4);
});
await test('atlas padded tile pairs never overlap and have both seasons',()=>{
 const layout=p.woodAtlasLayout();const tiles=layout.tiles.flatMap(t=>[t.summer,t.bare]);
 for(const t of tiles){assert.ok(t.x>=layout.padding&&t.y>=layout.padding&&t.x+t.width+layout.padding<=layout.width&&t.y+t.height+layout.padding<=layout.height);}
 for(let i=0;i<tiles.length;i++)for(let j=0;j<i;j++){const a=tiles[i],b=tiles[j];assert.ok(a.x+a.width+layout.padding<=b.x||b.x+b.width+layout.padding<=a.x||a.y+a.height+layout.padding<=b.y||b.y+b.height+layout.padding<=a.y);}
});
await test('one shared bake, idle gates, last release, failure and real shader integration',async()=>{
 let calls=0,released=0,paused=true;const waits=[];
 const fake=async look=>{calls++;return {aspect:.7,texture:new THREE.Texture({width:512,height:512}),material:new THREE.MeshStandardMaterial(),bakeMs:2};};
 const pack=cards=>({texture:new THREE.Texture(),aspects:cards.map(c=>c.aspect),dispose(){released++;this.texture.dispose();}});
 const options={bake:fake,pack,wait:()=>new Promise(r=>waits.push(r)),canBake:()=>!paused};
 const a=p.woodAtlas(options),b=p.woodAtlas(options);assert.equal(a.ready,b.ready);assert.equal(calls,0);
 await new Promise(r=>setTimeout(r,0));waits.shift()();await new Promise(r=>setTimeout(r,0));assert.equal(calls,0);paused=false;
 while(calls<p.WOOD_LOOKS.length){assert.ok(waits.length);waits.shift()();await new Promise(r=>setTimeout(r,0));}
 const atlas=await a.ready;assert.equal(calls,p.WOOD_LOOKS.length);
 const mesh=p.woodMesh(p.woodPlacements(data,height),atlas);assert.ok(mesh.isInstancedMesh);assert.equal(mesh.geometry.groups.length,0);assert.equal(mesh.castShadow,false);assert.equal(mesh.material.map,atlas.texture);
 assert.ok(p.WOOD_TEXTURE_UNITS<=16);assert.equal(p.WOOD_TEXTURE_UNITS,7);
 const {installSeasons,seasonState}=await import(file('sky/seasons.js'));const scene=new THREE.Scene();scene.add(mesh);const seasons=installSeasons(scene);seasons.update(seasonState(new Date('2026-01-15'),40));
 const shader={vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader,uniforms:{}};mesh.material.onBeforeCompile(shader);
 const {woodTileSize}=await import(file('sky/seasons.js')),{width,height:tall,tiles}=p.woodAtlasLayout(),t=tiles[0];
 assert.deepEqual(woodTileSize.toArray(),[t.summer.width/width,t.summer.height/tall,(t.bare.x-t.summer.x)/width],'the shader tile matches the atlas');
 assert.match(shader.fragmentShader,/vWoodTile/);assert.match(shader.fragmentShader,/seasonCardBare/);assert.match(shader.fragmentShader,/plantMipAlpha/);assert.equal(shader.uniforms.seasonFoliage,seasons.uniforms.seasonFoliage);
 a.release();assert.equal(released,0);b.release();assert.equal(released,1);b.release();assert.equal(released,1);
 const bad=p.woodAtlas({bake:async()=>{throw Error('bake failed');},pack,wait:async()=>{}});assert.equal(await bad.ready,null);bad.release();
 mesh.geometry.dispose();mesh.material.dispose();
});
await test('autumn woods are mostly gold and rust, aspens gold, few reds',()=>{
 const seeds=Array.from({length:1000},(_,i)=>i/1000),aspen=p.WOOD_LOOKS.findIndex(l=>l.id==='aspen');
 assert.ok(seeds.every(v=>p.woodAutumnHue(aspen,v)<=.12));
 const oak=seeds.map(v=>p.woodAutumnHue(0,v));assert.ok(oak.every(v=>v>=0&&v<=1));
 const red=oak.filter(v=>v>.5).length/1000;assert.ok(red>.04&&red<.12,'red share '+red);
});
await test('leaf litter darkest inside, old colour ten feet outside and no yard changes',()=>{
 const wood={cover:[{kind:'wood',rings:[ring(0,0,200,200)]}]},old=[.13,.19,.075];
 const a=p.woodGroundColour(wood,100,100,old),b=p.woodGroundColour(wood,205,100,old),c=p.woodGroundColour(wood,210,100,old);
 assert.ok(a.every((v,i)=>v<b[i]&&b[i]<c[i]));assert.deepEqual(c,old);
 assert.deepEqual(p.woodGroundColour(wood,100,100,old,[0,0,200,200]),old);
});
await test('actual atlas pack copies summer and bare pixels and retains its CPU image',async()=>{
 const draws=[],prior=globalThis.document;
 globalThis.document={createElement:()=>({getContext:()=>({drawImage:(...args)=>draws.push(args)})})};
 let releases=0;
 const lease=p.woodAtlas({wait:async()=>{},bake:async()=>{
  const texture=new THREE.Texture({width:512,height:512});texture.addEventListener('dispose',()=>releases++);
  const material=new THREE.MeshStandardMaterial();material.userData.seasonCardAtlas=2;
  return {texture,material,aspect:.7,bakeMs:1};
 }});
 try{
  const atlas=await lease.ready;assert.ok(atlas);assert.equal(draws.length,16);assert.equal(releases,8);
  for(let i=0;i<8;i++){assert.equal(draws[2*i][1],0);assert.equal(draws[2*i+1][1],256);}
  assert.equal(atlas.texture.image.width,atlas.layout.width);assert.equal(atlas.texture.image.height,atlas.layout.height);
  const image=atlas.texture.image;assert.ok(image,'CPU canvas survives a main renderer context restore');lease.release();assert.equal(atlas.texture.image,image);
 }finally{lease.release();globalThis.document=prior;}
});
console.log(`${passed} passed, ${failed} failed`);if(failed)process.exitCode=1;
"""

CENSUS = CENSUS_PREFIX + r"""
const woods=await import(file('static/twin/neighbourhood/plants.js'));
const {installSeasons}=await import(file('static/twin/sky/seasons.js'));
const {installPlantWind}=await import(file('static/twin/sky/wind.js'));
const {installWeatherSurface}=await import(file('static/twin/sky/weather_surface.js'));
const {TIERS}=await import(file('static/twin/twin_tiers.js'));
await test('real r187 heaviest woods programs count all sampler units on every tier',()=>{
 for(const tier of ['low','medium','high','max'])for(const caster of ['point','spot']){
  const scene=new THREE.Scene(),renderer=new Renderer();renderer.shadowMap.enabled=tier!=='low';renderer.shadowMap.type=THREE.PCFShadowMap;
  scene.environment=new THREE.Texture();
  const height=Object.assign(()=>0,{rect:[-10,-10,10,10]}),data={radius_ft:450,cover:[],roads:[],houses:[]};
  const mesh=woods.woodMesh(woods.woodPlacements(data,height,{},[[200,0,32,.3]]),{texture:new THREE.Texture(),layout:woods.woodAtlasLayout(),aspects:woods.WOOD_LOOKS.map(()=>.7)});scene.add(mesh);
  installStageHaze(scene,{}).prepare();installCloudShadow(scene,{uniforms:createCloudUniforms()}).prepare();installWeatherSurface(scene).prepare();installPlantWind(scene,{tier}).prepare();installSeasons(scene).prepare();
  const lights=makeLights(),q=TIERS[tier].realLights;lights.directional=[{},{}];lights.directionalShadowMap=tier==='low'?[]:[{}];lights.hemi=[{}];lights.point=Array(q.point).fill({});lights.spot=Array(q.spot).fill({});lights.rectArea=Array(q.area).fill({});lights[caster+'ShadowMap']=Array(q.shadows).fill({});
  const source=programSource(renderer,programs(renderer),scene,mesh,lights),budget=uniformBudget(source[2]);
  const units=budget.samplers.reduce((n,s)=>n+Number(s.match(/\[\s*(\d+)\s*\]/)?.[1]||1),0);
  console.log('WOOD_SAMPLERS',tier,caster,units,JSON.stringify(budget.samplers));assert.ok(units<=16);assert.ok(units<=woods.WOOD_TEXTURE_UNITS);
  // The GPU refuses to link past 16 vertex attributes, and an unbalanced brace
  // never compiles; neither shows in a sampler count.
  let slots=0;for(const m of preprocess(source[1]).matchAll(/^\s*(?:attribute|in)\s+(?:highp\s+|mediump\s+)?(\w+)\s+([^;]+);/gm))slots+=m[2].split(',').length*({mat4:4,mat3:3}[m[1]]||1);
  console.log('WOOD_ATTRIBUTES',tier,caster,slots);assert.ok(slots>=10&&slots<=16,'vertex attributes '+slots);
  for(const s of [1,2]){const text=preprocess(source[s]);assert.equal(text.split('{').length,text.split('}').length,'braces balance in stage '+s);}
  assert.match(source[1],/woodTile/);assert.match(source[2],/atlasUv/);assert.equal(mesh.geometry.groups.length,0);
  mesh.geometry.dispose();mesh.material.dispose();
 }
});finish();
"""

if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=180)
    print(out)
    census_code, out = run_node(CENSUS, {'root': ROOT.as_posix()}, timeout=180)
    print(out)
    raise SystemExit(1 if code is None or census_code is None or code or census_code else 0)
