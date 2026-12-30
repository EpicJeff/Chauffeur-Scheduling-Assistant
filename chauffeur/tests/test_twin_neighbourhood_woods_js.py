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
registerHooks({resolve(s,c,n){if(s==='@dgreenheck/ez-tree')return {url:pathToFileURL(input.root+'/static/vendor/ez-tree/ez-tree.es.js').href,shortCircuit:true};if(s==='three')return {url:pathToFileURL(input.root+'/static/vendor/three-r187/three.module.js').href,shortCircuit:true};if(s.startsWith('three/addons/'))return {url:pathToFileURL(input.root+'/static/vendor/three-r187/addons/'+s.slice(13)).href,shortCircuit:true};return n(s,c);},load(u,c,n){return u.startsWith('file:')&&u.endsWith('.js')?{...n(u,{...c,format:'module'}),format:'module'}:n(u,c);}});
const file=p=>pathToFileURL(input.root+'/static/twin/'+p).href;
const THREE=await import('three'),p=await import(file('neighbourhood/plants.js')),g=await import(file('neighbourhood/geometry.js'));
let passed=0,failed=0;
async function test(name,fn){try{await fn();passed++;console.log('ok',name);}catch(e){failed++;console.log('FAIL',name,e.stack);}}
const ring=(x,y,w,h)=>[[x,y],[x+w,y],[x+w,y+h],[x,y+h]];
const data={radius_ft:1100,roads:[{width_ft:20,points:[[-600,100],[600,100]]}],houses:[{outline:ring(200,200,60,60)}],cover:[{kind:'wood',rings:[ring(-900,-900,1800,1800)]},{kind:'water',rings:[ring(-300,-300,100,100)]}]};
const height=Object.assign(()=>0,{rect:[-80,-60,80,60]});




await test('real surface bake readback hook runs after rendering and targets retire on failure',async()=>{
 // EZ-Tree's module loads its picture assets; this fixture uses untextured borrowed meshes.
 const load=THREE.TextureLoader.prototype.load;
 THREE.TextureLoader.prototype.load=function(){return new THREE.Texture({width:2,height:2});};
 let yard;try{yard=await import(file('twin_yard.js'));}finally{THREE.TextureLoader.prototype.load=load;}
 const {bakePreset,releaseCardBakeMaterials}=yard;
 for(const skipPlantCaster of [false,true])for(const fail of [false,true]){
  const targets=new Set(),disposed=new Set();let active=null,renders=0,reads=0,sourceCalls=0;
  const renderer={shadowMap:{enabled:true},capabilities:{isWebGL2:false,maxSamples:0},
   getClearColor(c){return c.set(0);},getClearAlpha(){return 0;},getRenderTarget(){return active;},
   setRenderTarget(t){active=t;if(t&&!targets.has(t)){targets.add(t);t.addEventListener('dispose',()=>disposed.add(t));}},
   initRenderTarget(t){if(!targets.has(t)){targets.add(t);t.addEventListener('dispose',()=>disposed.add(t));}},copyTextureToTexture(){},
   setClearColor(){},clear(){},render(){renders++;},dispose(){}};
  const geometry=new THREE.PlaneGeometry(2,3),leaf=new THREE.MeshStandardMaterial({name:'leaves'}),wood=new THREE.MeshStandardMaterial({name:'bark'});
  const sourceVariant={meshes:[leaf,wood].map(material=>({geometry,material,matrix:new THREE.Matrix4()})),bounds:new THREE.Box3(new THREE.Vector3(-1,-1.5,0),new THREE.Vector3(1,1.5,0)),size:new THREE.Vector3(2,3,0)};
  let card;
  try{
   card=await bakePreset('Oak Medium',1,renderer,null,'deciduous',{seasonKind:'deciduous',sourceVariant,useRenderTarget:true,captureSurface:true,skipPlantCaster,
    onSource:s=>{sourceCalls++;assert.equal(s.meshes[0].geometry,geometry);},
    readSurface:t=>{reads++;assert.ok(renders>=5);assert.equal(t.texture.colorSpace,THREE.LinearSRGBColorSpace);if(fail)throw Error('readback failed');},
   });
   assert.equal(fail,false);assert.ok(card.surfaceTexture);assert.equal(!!card.plantCaster,!skipPlantCaster);
  }catch(e){assert.equal(fail,true);assert.match(e.message,/readback failed/);}
  finally{card?.texture.dispose();card?.surfaceTexture?.dispose();card?.plantCaster?.dispose();card?.material.dispose();releaseCardBakeMaterials(renderer);}
  assert.equal(sourceCalls,1);assert.equal(reads,1);for(const t of targets)assert.ok(disposed.has(t),'every rendered target disposed');
  geometry.dispose();leaf.dispose();wood.dispose();
 }
});
await test('surface ownership released after success, pack error and cancellation',async()=>{
 for(const mode of ['success','pack failure','cancel']){
  let textures=0,surfaces=0,casters=0,materials=0,release;
  const gate=new Promise(r=>release=r);
  const bake=async()=>{
   if(mode==='cancel')await gate;
   const texture=new THREE.Texture(),surfaceTexture=new THREE.Texture(),material=new THREE.MeshStandardMaterial();
   texture.addEventListener('dispose',()=>textures++);surfaceTexture.addEventListener('dispose',()=>surfaces++);material.addEventListener('dispose',()=>materials++);
   return {texture,surfaceTexture,material,plantCaster:{dispose(){casters++;}},aspect:.7,surfaceBakeMs:3};
  };
  const lease=p.woodAtlas({wait:async()=>{},bake,pack:cards=>{if(mode==='pack failure')throw Error('packing failed');return {texture:new THREE.Texture(),aspects:cards.map(()=>.7),dispose(){}};}});
  if(mode==='cancel'){await new Promise(r=>setTimeout(r,0));lease.release();release();}
  const atlas=await lease.ready;
  if(mode==='success')assert.deepEqual(atlas.surfaceBakeMs,p.WOOD_LOOKS.map(()=>3));else assert.equal(atlas,null);
  const expected=mode==='cancel'?1:p.WOOD_LOOKS.length;
  assert.equal(textures,expected);assert.equal(surfaces,expected);assert.equal(casters,expected);assert.equal(materials,expected);
  lease.release();
 }
});
await test('missing woods anchor throws clearly',async()=>{const {patchWoodCardLight}=await import(file('plant_card_light.js'));assert.throws(()=>patchWoodCardLight({vertexShader:'',fragmentShader:''}),/Woods missing.*anchor/);});
await test('linear surface packing matches flipped colour tiles at both scales',()=>{
 for(const scale of [1,.5]){
  const width=512,height=512,bytes=new Uint8Array(width*height*4);
  for(let y=0;y<height;y++)for(let x=0;x<width;x++)bytes.set([x<256?17:91,y<256?23:137,53,201],(y*width+x)*4);
  const cards=p.WOOD_LOOKS.map(()=>({surfacePixels:{data:bytes,width,height},material:{userData:{seasonCardAtlas:2}}}));
  const tex=p.packWoodSurface(cards,scale),layout=p.woodAtlasLayout();
  assert.equal(tex.colorSpace,THREE.NoColorSpace);assert.equal(tex.flipY,false);assert.equal(tex.premultiplyAlpha,false);
  for(const tile of layout.tiles)for(const [k,t] of [tile.summer,tile.bare].entries()){
   const x=t.x*scale,y=(layout.height-t.y-t.height)*scale;
   assert.deepEqual([...tex.image.data.slice((y*tex.image.width+x)*4,(y*tex.image.width+x)*4+4)],[k?91:17,23,53,201]);
   const top=y+t.height*scale-1;
   assert.deepEqual([...tex.image.data.slice((top*tex.image.width+x)*4,(top*tex.image.width+x)*4+4)],[k?91:17,137,53,201]);
  }
  const reference=new Uint8Array(tex.image.data.length);
  for(let i=0;i<cards.length;i++)for(const [j,t] of [layout.tiles[i].summer,layout.tiles[i].bare].entries()){
   for(let row=0;row<t.height*scale;row++)for(let col=0;col<t.width*scale;col++){
    const src=(Math.floor(row/scale)*width+(j?256:0)+Math.floor(col/scale))*4;
    const dst=(((layout.height-t.y-t.height)*scale+row)*tex.image.width+t.x*scale+col)*4;
    for(let k=0;k<4;k++)reference[dst+k]=bytes[src+k];
   }
  }
  assert.deepEqual(tex.image.data,reference);
  tex.dispose();
 }
});
await test('woods light uses live fill at the leaf normal, shaded sun, lamps and haze',async()=>{
 const plants=p.woodPlacements(data,height),atlas={texture:new THREE.Texture(),aspects:p.WOOD_LOOKS.map(()=>.7),layout:p.woodAtlasLayout()};
 const mesh=p.woodMesh(plants,atlas),surface=p.woodMesh(plants,{...atlas,surfaceTexture:new THREE.DataTexture(new Uint8Array(4),1,1)});
 assert.notEqual(mesh.material.customProgramCacheKey(),surface.material.customProgramCacheKey());
 const scene=new THREE.Scene();scene.add(surface);const {installSeasons}=await import(file('sky/seasons.js'));installSeasons(scene).prepare();
 const shader={...THREE.ShaderLib.standard,uniforms:{}};surface.material.onBeforeCompile(shader);
 assert.match(shader.fragmentShader,/textureLod\(plantSurfaceMap/);assert.match(shader.fragmentShader,/bpSurf.rgb \/ bpSurf.a/);
 assert.doesNotMatch(shader.fragmentShader,/bakedPlant(?:Fill|Sun)|woodSunVisibility/);
 assert.ok(!Object.keys(shader.uniforms).some(k=>/^bakedPlant(?:Fill|Sun)/.test(k)));
 assert.match(shader.fragmentShader,/vec3 woodFill\(vec3 n\)/);
 assert.match(shader.fragmentShader,/woodIrradiance = ambientLightColor/);
 assert.match(shader.fragmentShader,/getHemisphereLightIrradiance\( hemisphereLights\[ i \], n \)/);
 assert.match(shader.fragmentShader,/getIBLIrradiance\( n \)/);
 assert.match(shader.fragmentShader,/return woodIrradiance \/ PI;/);
 assert.match(shader.fragmentShader,/bpRawFill = woodFill\(normalize\(mat3\(viewMatrix\) \* bpNormal\)\)/);
 assert.match(shader.fragmentShader,/bpFill = bpRawFill \* bpFillOpen/);
 assert.match(shader.fragmentShader,/bpSkyRefl = bpRawFill;/);
 assert.match(shader.fragmentShader,/woodSunRgb = directLight.color \/ PI/);
 assert.match(shader.fragmentShader,/transformDirectionByInverseViewMatrix\( directLight.direction, viewMatrix \)/);
 assert.match(shader.fragmentShader,/woodDirectionLengthSq > 0.000001/);
 assert.match(shader.fragmentShader,/woodDirection.y > 0.0/);
 assert.match(shader.fragmentShader,/woodBrightness > woodSunBrightness/);
 // Execute the captured GLSL selection block with THREE vectors/colours. Only
 // GLSL declarations and vector division are adapted; the guards and order are
 // the actual assembled shader, so zero/off/below-horizon lights are exercised.
 const captureStart=shader.fragmentShader.indexOf('float woodBrightness ='),zeroLine='directLight.color = vec3(0.0);';
 const captureEnd=shader.fragmentShader.indexOf(zeroLine,captureStart)+zeroLine.length;
 const selection=shader.fragmentShader.slice(captureStart,captureEnd)
  .replace(/\b(?:float|vec3) (\w+) =/g,'let $1 =')
  .replace('directLight.color / PI','directLight.color.clone().multiplyScalar(1 / PI)');
 const choose=Function('THREE','lights','viewMatrix',`
  const PI=Math.PI,max=Math.max,dot=(a,b)=>a.dot(b),vec3=v=>new THREE.Color(v,v,v);
  const transformDirectionByInverseViewMatrix=(v,m)=>v.clone().transformDirection(m.clone().invert());
  let woodSunBrightness=0,woodSunDirection=new THREE.Vector3(0,1,0),woodSunRgb=vec3(0);
  for(const directLight of lights){${selection}}
  return {rgb:woodSunRgb.toArray(),direction:woodSunDirection.toArray()};`);
 const light=(rgb,dir)=>({color:new THREE.Color(...rgb),direction:new THREE.Vector3(...dir)});
 for(const lights of [[],[light([0,0,0],[0,1,0])],[light([7,6,5],[0,0,0])],[light([7,6,5],[0,-1,0])]]){
  const chosen=choose(THREE,lights,new THREE.Matrix4());assert.deepEqual(chosen.rgb,[0,0,0]);assert.ok(chosen.direction.every(Number.isFinite));
  for(const l of lights)assert.deepEqual(l.color.toArray(),[0,0,0]);
 }
 const viewMatrix=new THREE.Matrix4().makeRotationZ(.8),worldDir=new THREE.Vector3(.3,.9,.1).normalize();
 const lights=[light([.2,.4,.3],[0,1,0]),light([1,2,3],worldDir.clone().transformDirection(viewMatrix).toArray()),light([.1,.1,.1],[0,1,0])];
 const chosenSun=choose(THREE,lights,viewMatrix);assert.deepEqual(chosenSun.rgb,[1,2,3].map(v=>v/Math.PI));
 assert.ok(chosenSun.direction.every((v,i)=>Math.abs(v-worldDir.toArray()[i])<1e-10));for(const l of lights)assert.deepEqual(l.color.toArray(),[0,0,0]);
 const start=shader.fragmentShader.indexOf('getDirectionalLightInfo( directionalLight, directLight );');
 const shadow=shader.fragmentShader.indexOf('getShadow(',start),capture=shader.fragmentShader.indexOf('woodSunRgb = directLight.color / PI',start);
 const zero=shader.fragmentShader.indexOf('directLight.color = vec3(0.0)',capture),direct=shader.fragmentShader.indexOf('RE_Direct(',zero);
 assert.ok(start<shadow&&shadow<capture&&capture<zero&&zero<direct,'capture after shadow, then suppress standard directional light');
 assert.match(shader.fragmentShader,/float bpExtSun = \(1.0 - vWoodTile.w/);
 assert.doesNotMatch(shader.fragmentShader,/normalize\(bpSunDir \+ bpToCam\)/,'zero half vector must be guarded');
 assert.match(shader.fragmentShader,/bpSheen \+ reflectedLight.directDiffuse \+ reflectedLight.directSpecular \+ totalEmissiveRadiance/);assert.match(shader.fragmentShader,/#include <fog_fragment>/);
 assert.doesNotMatch(shader.fragmentShader,/directLight.color \*= seasonCardBare/);
 // 14 buffer locations plus the standard shader's default colour attribute.
 const attrs=surface.geometry.attributes;assert.equal(Object.values(attrs).reduce((n,a)=>n+(a.itemSize===9?3:1),4),14);
 assert.equal(p.WOOD_TEXTURE_UNITS,8);assert.deepEqual(p.WOOD_STAND_SHADE,{depthFt:60,strength:.75,low:.25,high:.85});
 const tiles=attrs.woodTile;const chosen=surface.userData.woodPlants;
 for(let i=0;i<surface.count;i++)assert.ok(Math.abs(tiles.getW(i)-(chosen.looks[i]>=6?0:Math.min(1,(chosen.edges[i]||0)/60)))<1e-6);
 for(const m of [mesh,surface]){m.geometry.dispose();m.material.dispose();}
});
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
await test('brush shares convert nested sets of trees without moving plants',()=>{
 const sets=[.1,.3,.6,.9,1].map(brush=>p.woodPlacements(data,height,{radiusFt:900,mix:{oak:1-brush,ash:0,aspen:0,pine:0,brush}}));
 const brushSet=a=>new Set(Array.from(a.looks, (k,i)=>k>=6?i:-1).filter(i=>i>=0));
 for(let i=1;i<sets.length;i++){
  assert.equal(sets[i].count,sets[0].count);assert.deepEqual(sets[i].offsets,sets[0].offsets);
  const before=brushSet(sets[i-1]),after=brushSet(sets[i]);assert.ok(after.size>before.size);for(const k of before)assert.ok(after.has(k));
 }
 assert.ok([...sets.at(-1).looks].every(k=>k>=6));
});
await test('low brush is edge only and high includes interior brush',()=>{
 const low=p.woodPlacements(data,height,{radiusFt:1100,tier:'low'}),high=p.woodPlacements(data,height,{radiusFt:1100});
 for(let i=0;i<low.count;i++)if(low.looks[i]>=6)assert.ok(low.edges[i]<30);
 assert.ok([...high.looks].some((k,i)=>k>=6&&high.edges[i]>=30));
});
await test('failed shared atlas permits later owner while old leases release safely',async()=>{
 let now=Date.now(),disposed=0,calls=0;const clock=Date.now;Date.now=()=>now;
 const options={wait:async()=>{},bake:async()=>{calls++;throw Error('broken atlas');}};
 const a=p.woodAtlas(options),b=p.woodAtlas(options);
 try{
  assert.equal(await a.ready,null);assert.equal(await b.ready,null);assert.equal(calls,1);
  now+=31000;
  const c=p.woodAtlas({wait:async()=>{},bake:async()=>({texture:new THREE.Texture(),material:new THREE.MeshStandardMaterial(),aspect:.7}),pack:cards=>({texture:new THREE.Texture(),aspects:cards.map(()=>.7),dispose(){disposed++;}})});
  assert.ok(await c.ready);a.release();b.release();a.release();assert.equal(disposed,0);c.release();c.release();assert.equal(disposed,1);
 }finally{a.release();b.release();Date.now=clock;}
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
 assert.ok(p.WOOD_TEXTURE_UNITS<=16);assert.equal(p.WOOD_TEXTURE_UNITS,8);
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
await test('leaf litter equals original for holes, overlapping woods and hundreds of points',()=>{
 const containsRing=(x,y,r)=>{let hit=false;for(let i=0,j=r.length-1;i<r.length;j=i++){const a=r[i],b=r[j];if((a[1]>y)!==(b[1]>y)&&x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0])hit=!hit;}return hit;};
 const segment=(x,y,a,b)=>{const dx=b[0]-a[0],dy=b[1]-a[1],d=dx*dx+dy*dy,t=d?Math.max(0,Math.min(1,((x-a[0])*dx+(y-a[1])*dy)/d)):0;return Math.hypot(x-a[0]-dx*t,y-a[1]-dy*t);};
 const original=(data,x,y,old)=>{let strength=0;for(const c of data.cover)if(c.kind==='wood'){const distance=Math.min(...c.rings.flatMap(r=>r.map((a,i)=>segment(x,y,a,r[(i+1)%r.length]))));const inside=containsRing(x,y,c.rings[0])&&!c.rings.slice(1).some(r=>containsRing(x,y,r));strength=Math.max(strength,inside?1:Math.max(0,1-distance/10));}return old.map((v,i)=>v+([.047,.061,.025][i]-v)*strength);};
 const d={cover:[{kind:'wood',rings:[ring(-100,-100,200,200),ring(-30,-30,60,60)]},{kind:'wood',rings:[ring(20,-120,200,180),ring(70,-50,30,40)]}]},old=[.13,.19,.075];
 for(let i=0;i<700;i++){const x=(i*79%400)-150,y=(i*137%340)-160;const expected=original(d,x,y,old),actual=p.woodGroundColour(d,x,y,old);for(let k=0;k<3;k++)assert.ok(Math.abs(actual[k]-expected[k])<=1e-9);}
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
  const atlas=await lease.ready;assert.ok(atlas);assert.equal(draws.length,18);assert.equal(releases,9);
  for(let i=0;i<9;i++){assert.equal(draws[2*i][1],0);assert.equal(draws[2*i+1][1],256);}
  assert.equal(atlas.texture.image.width,atlas.layout.width);assert.equal(atlas.texture.image.height,atlas.layout.height);
  const image=atlas.texture.image;assert.ok(image,'CPU canvas survives a main renderer context restore');lease.release();assert.equal(atlas.texture.image,image);
 }finally{lease.release();globalThis.document=prior;}
});


await test('filtered snow preserves measured noise mean over world normals',async()=>{
 // Inspect the assembled shader: the implementation is shared with yard cards.
 const scene=new THREE.Scene(),height=Object.assign(()=>0,{rect:[-10,-10,10,10]});
 const mesh=p.woodMesh(p.woodPlacements({radius_ft:450,cover:[],roads:[],houses:[]},height,{},[[200,0,32,.3]]),{texture:new THREE.Texture(),layout:p.woodAtlasLayout(),aspects:p.WOOD_LOOKS.map(()=>.7)});scene.add(mesh);
 const {installSeasons}=await import(file('sky/seasons.js'));installSeasons(scene).prepare();
 const shader={...THREE.ShaderLib.standard,uniforms:{}};mesh.material.onBeforeCompile(shader);
 const quantiles=[...shader.fragmentShader.matchAll(/bpOpen, (\.\d+)\);/g)].map(m=>Number(m[1]));assert.equal(quantiles.length,8);
 mesh.geometry.dispose();mesh.material.dispose();
 const fract=x=>x-Math.floor(x),hash=(x,y)=>fract(Math.sin(x*127.1+y*311.7)*43758.5453);
 const smooth=(a,b,x)=>{const t=Math.max(0,Math.min(1,(x-a)/(b-a)));return t*t*(3-2*t);};
 const noise=(x,y)=>{const ix=Math.floor(x),iy=Math.floor(y),u=smooth(0,1,fract(x)),v=smooth(0,1,fract(y));return (hash(ix,iy)*(1-u)+hash(ix+1,iy)*u)*(1-v)+(hash(ix,iy+1)*(1-u)+hash(ix+1,iy+1)*u)*v;};
 let max=0;
 for(let k=0;k<=20;k++){let near=0;for(let i=0;i<20000;i++)near+=smooth(.52,.82,k/20*.45+noise(i*.731,i*.193)*.55);near/=20000;
  const far=quantiles.reduce((sum,n)=>sum+smooth(.52,.82,k/20*.45+n*.55),0)/8;max=Math.max(max,Math.abs(near-far));assert.ok(Math.abs(near-far)<=.1);
 }
 console.log('MAX_SNOW_MEAN_ERROR',max);
});
await test('surface packing yields through owner gates, cancellation and failure keep ownership',async()=>{
 const prior=globalThis.document;globalThis.document={createElement:()=>({getContext:()=>({drawImage(){}})})};
 try{for(const mode of ['success','cancel','broken','lost']){
  let waits=0,lease;
  lease=p.woodAtlas({wait:async()=>{waits++;if(mode==='cancel'&&waits===11)lease.release();},bake:async(look,owner)=>{
   if(mode==='lost')owner.renderer={getContext:()=>({isContextLost:()=>true}),dispose(){},forceContextLoss(){}};
   const texture=new THREE.Texture({}),material=new THREE.MeshStandardMaterial();material.userData.seasonCardAtlas=2;
   const source={width:512,height:512,data:new Uint8Array(512*512*4)};
   if(mode==='broken')Object.defineProperty(source,'data',{get(){throw Error('test surface unavailable');}});
   return {texture,material,aspect:.7,surfacePixels:source,surfaceBakeError:'example reason'};
  }});
  const atlas=await lease.ready;
  if(mode==='cancel')assert.equal(atlas,null);
  else {assert.ok(atlas);assert.ok(waits>=10);assert.equal(atlas.surfaceBakeError[0],'example reason');
   if(mode==='broken'){assert.equal(atlas.surfaceTexture,null);assert.match(atlas.surfacePackError,/test surface unavailable/);}
   else assert.ok(atlas.surfaceTexture);
  }
  lease.release();
 }}finally{globalThis.document=prior;}
});

console.log(`${passed} passed, ${failed} failed`);if(failed)process.exitCode=1;
"""

CENSUS = CENSUS_PREFIX + r"""
const woods=await import(file('static/twin/neighbourhood/plants.js'));
const {installSeasons}=await import(file('static/twin/sky/seasons.js'));
const {installPlantWind}=await import(file('static/twin/sky/wind.js'));
const {installWeatherSurface}=await import(file('static/twin/sky/weather_surface.js'));
const {TIERS}=await import(file('static/twin/twin_tiers.js'));
const plantLight=await import(file('static/twin/plant_card_light.js'));
await test('real r187 woods census covers surface, environment, shadows and hemisphere on every tier',()=>{
 let variants=0,maxUnits=0,maxSlots=0,maxVaryingRows=0;
 for(const tier of ['low','medium','high','max'])for(const caster of ['point','spot'])
 for(const surface of [false,true])for(const environment of [false,true])for(const shadows of [false,true])for(const hemisphere of [false,true])for(const directional of [false,true]){
  const scene=new THREE.Scene(),renderer=new Renderer();renderer.shadowMap.enabled=shadows;renderer.shadowMap.type=THREE.PCFShadowMap;renderer.toneMapping=THREE.NoToneMapping;
  if(environment){scene.environment=new THREE.CubeTexture();scene.environment.isPMREMTexture=true;scene.environment.mipmaps=[{width:256,height:256}];}
  const height=Object.assign(()=>0,{rect:[-10,-10,10,10]}),data={radius_ft:450,cover:[],roads:[],houses:[]};
  const mesh=woods.woodMesh(woods.woodPlacements(data,height,{},[[200,0,32,.3]]),{texture:new THREE.Texture(),...(surface?{surfaceTexture:new THREE.DataTexture(new Uint8Array(4),1,1)}:{}),layout:woods.woodAtlasLayout(),aspects:woods.WOOD_LOOKS.map(()=>.7)});scene.add(mesh);
  installStageHaze(scene,{}).prepare();installCloudShadow(scene,{uniforms:createCloudUniforms()}).prepare();installWeatherSurface(scene).prepare();installPlantWind(scene,{tier}).prepare();installSeasons(scene).prepare();
  const lights=makeLights(),q=TIERS[tier].realLights;lights.directional=directional?[{},{}]:[];lights.directionalShadowMap=shadows&&directional?[{}]:[];lights.hemi=hemisphere?[{},{}]:[];lights.point=Array(q.point).fill({});lights.spot=Array(q.spot).fill({});lights.rectArea=Array(q.area).fill({});lights[caster+'ShadowMap']=shadows?Array(q.shadows).fill({}):[];
  const source=programSource(renderer,programs(renderer),scene,mesh,lights),budget=uniformBudget(source[2]);
  const units=budget.samplers.reduce((n,s)=>n+Number(s.match(/\[\s*(\d+)\s*\]/)?.[1]||1),0);
  variants++;maxUnits=Math.max(maxUnits,units);assert.ok(units<=8);assert.ok(units<=woods.WOOD_TEXTURE_UNITS);
  // The GPU refuses to link past 16 vertex attributes, and an unbalanced brace
  // never compiles; neither shows in a sampler count.
  let slots=0;for(const m of preprocess(source[1]).matchAll(/^\s*(?:attribute|in)\s+(?:highp\s+|mediump\s+)?(\w+)\s+([^;]+);/gm))slots+=m[2].split(',').length*({mat4:4,mat3:3}[m[1]]||1);
  maxSlots=Math.max(maxSlots,slots);assert.equal(slots,15,'vertex attributes including default colour');assert.ok(slots<=16);
  for(const s of [1,2]){const text=preprocess(source[s]);assert.equal(text.split('{').length,text.split('}').length,'braces balance in stage '+s);}
  const fragment=preprocess(source[2]),body=fragment.slice(fragment.indexOf('void main()'));
  const lanes=[0,0,0,0,0];
  const seen=new Set();
  // A declaration may follow a uniform on the same line. The harness sets one
  // clipping plane; the live woods have none, so its varying does not count.
  for(const m of fragment.matchAll(/(?:^|;)\s*(?:varying|in)\s+(?:(?:highp|mediump|lowp)\s+)?(float|vec[234])\s+([^;(){}]+)(?=;)/gm))for(const part of m[2].split(',')){
   const [,name,count]=part.trim().match(/^(\w+)(?:\s*\[\s*(\d+)\s*\])?$/);if(name==='vClipPosition')continue;
   assert.ok(!seen.has(name));seen.add(name);lanes[m[1]==='float'?1:Number(m[1].slice(3))]+=Number(count||1);
  }
  for(const name of ['vWoodTile','vPlantCardNormal','vSeasonLeaf','vMapUv'])assert.ok(seen.has(name),'census sees '+name);
  assert.equal([...fragment.matchAll(/\b(?:varying|in)\s+(?:(?:highp|mediump|lowp)\s+)?(?:float|vec[234])\s+([^;(){}]+);/g)].flatMap(m=>m[1].split(',')).filter(d=>!/vClipPosition/.test(d)).length,seen.size,'no varying missed');
  const rows=lanes[4]+lanes[3]+Math.ceil(lanes[2]/2)+Math.ceil(Math.max(0,lanes[1]-lanes[3]-(lanes[2]%2)*2)/4);
  maxVaryingRows=Math.max(maxVaryingRows,rows);assert.ok(rows<=15,'packed varying rows '+rows);
  assert.doesNotMatch(fragment,/bakedPlant(?:Fill|Sun)|woodSunVisibility/);
  assert.equal((fragment.match(/getIBLIrradiance\( n \)/g)||[]).length,environment?1:0,'one live environment lookup');
  assert.equal((fragment.match(/getHemisphereLightIrradiance\( hemisphereLights\[/g)||[]).length,hemisphere?2:0,'all live hemispheres at the leaf normal');
  assert.doesNotMatch(body,/getIBLIrradiance\( geometryNormal \)|getIBLRadiance\(|RE_Indirect(?:Diffuse|Specular)\s*\(|RE_Indirect(?:Diffuse|Specular)_Physical\s*\(/,'standard indirect paths are skipped');
  if(directional){
   const start=body.indexOf('getDirectionalLightInfo('),cloud=body.indexOf('directLight.color *= cloudShadowForLight',start),shadow=body.indexOf('getShadow(',start),capture=body.indexOf('woodSunRgb = directLight.color /',start),zero=body.indexOf('directLight.color = vec3(0.0)',capture);
   assert.ok(start<cloud&&cloud<capture&&capture<zero,'unshadowed sun consumes cloud once');
   if(shadows)assert.ok(cloud<shadow&&shadow<capture,'sun consumes shadow before capture');
  }else{
   assert.doesNotMatch(body,/woodSunRgb = directLight.color/);
   assert.match(body,/woodSunRgb = vec3\(0.0\)/,'no sun lights defaults to zero');
  }
  assert.match(fragment,/woodSnowAmount=weatherExposure\(weatherSnow\(1\.0,/,'wood define reaches the snow amount');
  assert.match(fragment,/woodSnowNoise=[\s\S]*weatherS=0\.0;/,'no snow sheet on the flat card normal');
  const snowCall=fragment.indexOf('diffuseColor.rgb = plantCardSnow(woodSnowLeaf, woodSnowAmount, bpNormal, bpOpen, woodSnowNoise);');
  assert.ok(fragment.indexOf('float woodSnowAmount = 0.0;')<fragment.indexOf('woodSnowAmount=weather')&&snowCall>fragment.indexOf('woodSnowAmount=weather'),'declared, measured, then laid');
  assert.ok(snowCall<fragment.indexOf('vec3 outgoingLight = diffuseColor.rgb * (bpDirect'),'snow is lit like the leaf');
  assert.doesNotMatch(plantLight.PLANT_CARD_SNOW_GLSL,/uniform|sampler|texture/,'shared snow owns no inputs');
  if(variants===256)console.log('varying rows maximum',maxVaryingRows);
  const ordinary=new THREE.Mesh(new THREE.PlaneGeometry(),new THREE.MeshStandardMaterial({map:new THREE.Texture()}));
  ordinary.material.userData.seasonFoliage='card';ordinary.material.userData.seasonCardAtlas=2;ordinary.material.defines={PLANT_CARD_INSTANCING:1};scene.add(ordinary);
  installWeatherSurface(scene).prepare();
  const ordinarySource=programSource(renderer,programs(renderer),scene,ordinary,lights);
  assert.doesNotMatch(preprocess(ordinarySource[2]),/woodSnow|plantCardSnow/,'ordinary card excludes wood snow');
  ordinary.geometry.dispose();ordinary.material.dispose();
  assert.match(source[1],/woodTile/);assert.match(source[2],/atlasUv/);assert.equal(mesh.geometry.groups.length,0);
  mesh.geometry.dispose();mesh.material.dispose();
 }
 console.log('WOOD_CENSUS',variants,'MAX_TEXTURE_UNITS',maxUnits,'MAX_ATTRIBUTES',maxSlots,'ENV_LOOKUPS',1);
});finish();
"""

if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=180)
    print(out)
    census_code, out = run_node(CENSUS, {'root': ROOT.as_posix()}, timeout=180)
    print(out)
    raise SystemExit(1 if code is None or census_code is None or code or census_code else 0)
