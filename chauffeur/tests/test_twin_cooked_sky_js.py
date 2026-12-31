"""Cook and rebuild the actual sky/glow builders, without a browser or house data."""
from test_twin_baked_layout_js import run
from test_twin_cooked_light_js import CPU, COOK, SETUP

READ_RENDERER = COOK[COOK.index('function rendererFor('):COOK.index('const camera=')]

SCRIPT = r"""
const {unpackPack}=await import(file('tests/cooked_helpers.js'));
const F = await import(file('static/twin/cooked/format.js'));
const {writeCookedLight,readSkyFace} = await import(file('static/twin/cooked/light_writer.js'));
const {rebuildSky} = await import(file('static/twin/cooked/sky.js'));
const {rebuildGlow,rebuildLamps} = await import(file('static/twin/cooked/light.js'));
const {cookHouse} = await import(file('static/twin/cooked/cook.js'));
const {createBodies} = await import(file('static/twin/sky/bodies.js'));
const {createStars} = await import(file('static/twin/sky/stars.js'));
const {createCloudUniforms} = await import(file('static/twin/sky/clouds.js'));
const {createBakedGlow} = await baked('glow');
const {daylightLook} = await baked('daylight');
const {lampValues} = await baked('lamp_values');
const {pack111110,unpackFloat} = await import(file('static/twin/cooked/light_bits.js'));
""" + READ_RENDERER + r"""
const camera={position:[0,5,9],target:[0,0,0],up:[0,1,0],fov:38,near:.1,far:100};
const catalogue={stars:[[0,.4,1,6000],[1.4,-.2,2,4000]]};
function fixture(night=false, clouds=false) {
 const data=new Map(), q=rendererFor(data,[g=>g.RGBA,g=>g.HALF_FLOAT]),{r,g,state}=q;
 const names=['TEXTURE_CUBE_MAP_POSITIVE_X','ACTIVE_TEXTURE','TEXTURE_BINDING_CUBE_MAP','UNPACK_ALIGNMENT','UNPACK_ROW_LENGTH','UNPACK_IMAGE_HEIGHT','UNPACK_SKIP_PIXELS','UNPACK_SKIP_ROWS','UNPACK_SKIP_IMAGES','UNPACK_FLIP_Y_WEBGL','UNPACK_PREMULTIPLY_ALPHA_WEBGL','UNPACK_COLORSPACE_CONVERSION_WEBGL','PIXEL_UNPACK_BUFFER_BINDING','PIXEL_UNPACK_BUFFER','READ_FRAMEBUFFER','DRAW_FRAMEBUFFER','DRAW_FRAMEBUFFER_BINDING','TEXTURE_CUBE_MAP'];
 names.forEach((name,i)=>{if(g[name]===undefined)g[name]=400+i;});g.TEXTURE0=1000;g.NONE=0;
 state.set(g.ACTIVE_TEXTURE,g.TEXTURE0+1);state.set(g.TEXTURE_BINDING_CUBE_MAP,{oldTexture:true});state.set(g.DRAW_FRAMEBUFFER_BINDING,{oldDraw:true});
 for(const name of names)if(!state.has(g[name]))state.set(g[name],0);
 r.capabilities={maxTextures:8};
 g.MAX_COMBINED_TEXTURE_IMAGE_UNITS=999;state.set(g.MAX_COMBINED_TEXTURE_IMAGE_UNITS,16);
 const bound=new Map([[g.TEXTURE0+1,state.get(g.TEXTURE_BINDING_CUBE_MAP)]]),getParameter=g.getParameter;
 g.getParameter=k=>k===g.TEXTURE_BINDING_CUBE_MAP?(bound.get(state.get(g.ACTIVE_TEXTURE))??null):getParameter(k);
 let cube;
 g.activeTexture=unit=>state.set(g.ACTIVE_TEXTURE,unit);
 g.bindTexture=(t,texture)=>{cube=texture;bound.set(state.get(g.ACTIVE_TEXTURE),texture);};
 g.bindBuffer=(t,value)=>state.set(t===g.PIXEL_PACK_BUFFER?g.PIXEL_PACK_BUFFER_BINDING:g.PIXEL_UNPACK_BUFFER_BINDING,value);
 g.bindFramebuffer=(t,value)=>state.set(t===g.READ_FRAMEBUFFER?g.READ_FRAMEBUFFER_BINDING:g.DRAW_FRAMEBUFFER_BINDING,value);
 g.framebufferTexture2D=(t,a,face,texture,level)=>g.framebufferTextureLayer(t,a,texture,level,face-g.TEXTURE_CUBE_MAP_POSITIVE_X);
 g.texSubImage2D=(face,level,x,y,w,h,format,type,bits)=>{
  if(!data.has(cube))data.set(cube,[[]]);data.get(cube)[level][face-g.TEXTURE_CUBE_MAP_POSITIVE_X]=bits.slice();
 };
 r.state.activeTexture=g.activeTexture;r.state.bindTexture=g.bindTexture;r.state.bindFramebuffer=g.bindFramebuffer;
 r.state.unbindTexture=()=>g.bindTexture(g.TEXTURE_CUBE_MAP,null);
 r.initRenderTarget=target=>{g.activeTexture(g.TEXTURE0+15);g.bindTexture(g.TEXTURE_CUBE_MAP,target.texture);g.bindTexture(g.TEXTURE_CUBE_MAP,null);};
 r.compileAsync=undefined;r.xr={enabled:true};r.render=()=>{};
 const target=new THREE.WebGLCubeRenderTarget(2,{type:THREE.HalfFloatType,depthBuffer:false,generateMipmaps:false,minFilter:THREE.LinearFilter});
 const bits=Array.from({length:6},(_,face)=>Uint16Array.from({length:16},(_,i)=>[0,1,0x3ff,0x400,0x3800,0x3c00,0x7bff,0x8000,0xbc00][(face+i)%9]));
 data.set(target.texture,[bits]);
 const host=new THREE.Scene();host.background=target.texture;
 const cloud=createCloudUniforms();cloud.cloudCoverage.value=clouds?.65:0;cloud.cloudFade.value=clouds?1:0;
 cloud.cloudOffset.value.set(7,8,9);cloud.cloudLightning.value.set(1,2,3,0);
 const moonMap=new THREE.DataTexture(new Uint8Array(16).fill(128),2,2);
 const bodies=createBodies({moonMap,cloudUniforms:cloud,cloudAttenuate:true}),stars=createStars(catalogue,{cloudUniforms:cloud,cloudAttenuate:true});
 bodies.update({sunDir:night?[0,-1,0]:[0,1,0],moonDir:[.5,.6,.1]});
 stars.update({sunAltDeg:night?-20:40,moonFraction:.2,siderealTime:1.2,latitudeRad:.7,moonDir:[.5,.6,.1]});stars.frame(53);
 const object=new THREE.Group();object.add(bodies.object,stars.object);host.add(object);
 const source={renderer:r,scene:host,sky:{object,pending:false},frames:[{color:[],depth:[],plantNodes:[],nodes:[]}],
  baked:'a'.repeat(32),round:3,look:daylightLook({}),lamps:[],glowState:{items:[],bulbs:[]},current:()=>true,
  day:{cookSource:()=>({cache:null,current:{sun:{rgb:[0,0,0]}}})},reflections:{texture:null}};
 const scene={version:2,views:[{name:'test',camera,limits:{}}],geometries:[],textures:[],materials:[],draws:[],bindings:{},light:{},report:[{draws:0,triangles:0,left:['sky-sun','sky-moon','sky-stars','sky background','Baked lamp glow','reflection capture'].map(name=>({name,triangles:0,reason:'light writer'})).concat([{name:'glass',triangles:2,reason:'lit by Low: material shader'}])}]};
 return {...q,source,scene,bits,target,bodies,stars,moonMap,host,data};
}
function uniforms(mesh) {return Object.fromEntries(Object.entries(mesh.material.uniforms).filter(([key])=>!['moonMap','cloudBaseNoise','cloudDetailNoise'].includes(key)).map(([key,u])=>[key,u.value?.toArray?u.value.toArray():u.value]));}
function meshes(root) {const result=[];root.traverse(node=>{if(node.material)result.push(node);});return result;}
function liveState(f) {return {uniforms:meshes(f.host).map(uniforms),visible:meshes(f.host).map(n=>n.visible),
 texture:f.host.background,target:f.r.target,viewport:f.r.viewport.toArray(),scissor:f.r.scissor.toArray(),gl:[...f.state]};}
for(const night of [false,true])for(const cloudy of [false,true]) {
 const f=fixture(night,cloudy), packer=F.createPacker(),before=liveState(f);
 let waits=0;f.source.sky.pending=true;
 await writeCookedLight({source:f.source,scene:f.scene,packer,pause:async()=>{if(++waits===2)f.source.sky.pending=false;}});
 assert.deepEqual(liveState(f),before,'writer leaves live uniforms, textures, render target, viewport and visibility alone');
 assert.equal(waits,8);assert(!f.scene.report[0].left.some(row=>row.reason==='light writer'));
 assert.deepEqual(f.scene.report[0].left.map(row=>row.name),['reflection capture','glass']);
 const result=await unpackPack(await packer.finish(f.scene,{baked:f.source.baked,round:3})),saved=JSON.parse(new TextDecoder().decode(result.files.get(result.cook.scene)));
 F.validateScene(saved,result.cook);
 const stateBeforeUpload=[...f.state],active=f.g.getParameter(f.g.ACTIVE_TEXTURE),binding=f.g.getParameter(f.g.TEXTURE_BINDING_CUBE_MAP);
 const rebuilt=await rebuildSky(saved.light,{files:result.files,readArray:F.readArray,renderer:f.r,pause:async()=>{},loadMoon:async()=>f.moonMap.clone(),loadStars:async()=>catalogue});
 await rebuilt.ready;assert.equal(rebuilt.background.isRenderTargetTexture,true);
 assert.deepEqual([...f.state],stateBeforeUpload);assert.equal(f.g.getParameter(f.g.ACTIVE_TEXTURE),active);assert.equal(f.g.getParameter(f.g.TEXTURE_BINDING_CUBE_MAP),binding);
 assert.equal(rebuilt.background.minFilter,f.target.texture.minFilter);assert.equal(rebuilt.background.magFilter,f.target.texture.magFilter);
 for(let face=0;face<6;face++)assert.deepEqual(readSkyFace(f.r,rebuilt.background,2,face),f.bits[face]);
 const a=meshes(f.source.sky.object),b=meshes(rebuilt.object);
 for(let i=0;i<3;i++) {
  assert.equal(a[i].name,b[i].name);assert.equal(a[i].material.vertexShader,b[i].material.vertexShader);assert.equal(a[i].material.fragmentShader,b[i].material.fragmentShader);
  assert.equal(a[i].material.customProgramCacheKey(),b[i].material.customProgramCacheKey());
  assert.equal(a[i].renderOrder,b[i].renderOrder);assert.equal(a[i].visible,b[i].visible);assert.deepEqual(uniforms(a[i]),uniforms(b[i]));
 }
 rebuilt.frame(7777);f.stars.frame(7777);assert.deepEqual(uniforms(a[2]),uniforms(b[2]));f.stars.frame(53);
 assert.equal(b[0].material.uniforms.cloudBaseNoise.value!==null,cloudy);
 // Every required field is strict, including texture accessors and tagged vectors.
 const invalids=[s=>s.light.sky.extra=1,s=>s.light.sky.cube.faces.pop(),s=>s.light.sky.cube.faces[0].type='Uint8Array',
  s=>s.light.sky.cube.size=0,s=>s.light.sky.cube.format='RGBA8',s=>s.light.sky.stars.loaded=1,
  s=>s.light.sky.bodies.sun.uniforms.direction.value.pop(),s=>s.light.sky.bodies.sun.uniforms.radius=Infinity,
  s=>s.light.sky.stars.uniforms.sneaky=1,s=>s.light.sky.stars.visible=1,s=>s.light.sky.bodies.moonLoaded='yes'];
 for(const mutate of invalids){const invalid=structuredClone(saved);mutate(invalid);assert.throws(()=>F.validateScene(invalid,result.cook));}
 const failed=await rebuildSky(saved.light,{files:result.files,readArray:F.readArray,renderer:f.r,pause:async()=>{},loadMoon:()=>{throw Error('moon');},loadStars:()=>{throw Error('stars');}});
 await failed.ready;assert(!meshes(failed.object)[1].visible);assert(!meshes(failed.object)[2].visible);assert(meshes(failed.object)[0].visible);failed.dispose();rebuilt.dispose();
}
{
 const f=fixture(), packer=F.createPacker();f.host.background=new THREE.Color(.1,.2,.3);
 await writeCookedLight({source:f.source,scene:f.scene,packer,pause:async()=>{}});
 assert.equal(f.scene.light.sky,null);assert.deepEqual(f.scene.light.background,{color:[.1,.2,.3]});
 const rebuilt=await rebuildSky(f.scene.light,{});assert.deepEqual(rebuilt.background.toArray(),[.1,.2,.3]);await rebuilt.ready;rebuilt.dispose();
}
{
 const f=fixture(),originalNow=performance.now;let at=0;
 Object.defineProperty(performance,'now',{value:()=>at,configurable:true});f.source.sky.pending=true;
 await assert.rejects(()=>writeCookedLight({source:f.source,scene:f.scene,packer:F.createPacker(),pause:async()=>{at+=10001;}}),/30 s/);
 assert.deepEqual(f.scene.light,{});Object.defineProperty(performance,'now',{value:originalNow,configurable:true});
}
console.log('PASS day/night sky bits, shared shaders/programs/uniforms, visibility/order, twinkle, noise, asset isolation, pending timeout, colour background and live state');

// Compare the actual shared glow's packed instance buffers, including swap-out
// ordering, multiple strengths in one layer and a bulb with no baked layer.
{
 const f=fixture(),renderer=f.r,scene=new THREE.Scene(),eye=new THREE.PerspectiveCamera();
 const values=lampValues([{rgb:[255,241,201],intensity:.8}]);
 const bulbs=[{key:'one',layer:'layer',on:true,rgb:[255,241,201],level:.8,onRgb:[255,241,201],onLevel:.8},
  {key:'two',layer:'layer',on:true,rgb:[200,255,255],level:1.5,onRgb:[200,255,255],onLevel:1.5},
  {key:'free',layer:null,on:true,rgb:[255,241,201],level:2,onRgb:[255,241,201],onLevel:2},
  {key:'off',layer:'other',on:false,rgb:[20,30,40],level:0,onRgb:[255,241,201],onLevel:1}];
 const items=bulbs.map((b,i)=>({id:b.key,kind:'point',position:[i,2,0],normal:[0,0,0],walls:[],radius:.1}));
 items.push({id:'patch',lamp:'layer',kind:'patch',position:[0,1,0],normal:[0,1,0],h:.3,e:[2,3,4]});
 const lamps=[{id:'layer',members:['member'],name:'Layer',on:true,rgb:values.rgb,onRgb:values.rgb,glow:values.glow},
  {id:'other',members:['off'],name:'Off',on:false,rgb:[0,0,0],onRgb:[1,1,1],glow:{rgb:[0,0,0],level:0}}];
 f.source.glowState={items,bulbs};f.source.lamps=lamps;const packer=F.createPacker();
 await writeCookedLight({source:f.source,scene:f.scene,packer,pause:async()=>{}});
 const result=await unpackPack(await packer.finish(f.scene,{baked:f.source.baked,round:3})),saved=JSON.parse(new TextDecoder().decode(result.files.get(result.cook.scene)));
 assert.deepEqual(saved.light.glow,{items,bulbs});F.validateScene(saved,result.cook);
 const live=createBakedGlow({renderer,scene,camera:eye});live.setLamps(items);
 for(const b of bulbs)live.update(b.key,b.rgb,b.level);for(const lamp of lamps)live.update(lamp.id,lamp.glow.rgb,lamp.glow.level);
 const rebuilt=rebuildGlow(saved.light,{renderer,scene:new THREE.Scene(),camera:eye});
 const controls=rebuildLamps(saved.light,{sum:{setLamp(){}},glow:rebuilt});
 const instance=g=>({count:g.mesh.geometry.instanceCount,data:[...g.mesh.geometry.attributes.iPosRad.data.array]});
 assert.deepEqual(instance(rebuilt),instance(live));
 for(const change of [{id:'layer',on:false},{id:'layer',on:true},{id:'layer',on:true,rgb:[.8,1,.4]},{id:'layer',on:true,rgb:[2,1.5,.5]},{id:'other',on:true}]) {
  controls.setLamps([change]);
  for(const b of bulbs)if(b.layer===change.id){if(change.rgb)b.onRgb=change.rgb.map(v=>v/Math.max(1,...change.rgb));live.update(b.key,change.on?b.onRgb:b.rgb,change.on?b.onLevel:0);if(change.on)b.rgb=[...b.onRgb];}
  const lamp=lamps.find(l=>l.id===change.id);if(change.rgb)lamp.onRgb=[...change.rgb];const value=lampValues([],false,change.on?lamp.onRgb:[0,0,0]);
  live.update(change.id,value.glow.rgb,value.glow.level);
  assert.deepEqual(instance(rebuilt),instance(live));
 }
 assert.equal(controls.bulbs.find(b=>b.key==='free').level,2);
 for(const mutate of [s=>s.light.glow.items.push(s.light.glow.items[0]),s=>s.light.glow.items[0].position=[1,2],
  s=>s.light.glow.items[0].extra=1,s=>s.light.glow.bulbs[0].layer='unknown',s=>s.light.glow.bulbs[0].level=NaN,
  s=>s.light.glow.bulbs[0].onLevel=-1,s=>s.light.glow.bulbs[0].rgb=[0,1],s=>s.light.glow.bulbs[0].extra=1,
  s=>s.light.glow.items[0].walls=[[Infinity,0,0]],s=>s.light.glow.bulbs.push(s.light.glow.bulbs[0])]) {
  const invalid=structuredClone(saved);mutate(invalid);assert.throws(()=>F.validateScene(invalid,result.cook));
 }
 live.dispose();rebuilt.dispose();
}
console.log('PASS glow pack/JSON round trip; equal live instance buffers on save, off, on, colour, unequal bulb strengths, default off colour and no layer; strict validation');

for(const fail of [null,'source','scene','light','finish']) {
 const f=fixture(),before=liveState(f);let released=0,held=false;const steps=[];
 const viewer={holdLight(){held=true;return()=>{held=false;released++;};},cookSource:()=>fail==='source'?null:f.source,settled:()=>true};
 // Light that never becomes ready is given up after 120 s of the page's clock.
 const clock=performance.now;let at=0;if(fail==='source')Object.defineProperty(performance,'now',{value:()=>at,configurable:true});
 const views=[{name:'test',camera,async show(){assert(held);if(fail==='scene')throw Error('scene failure');}}];
 if(fail==='light')f.g.readPixels=()=>{throw Error('light failure');};
 if(fail==='finish')f.source.round=-1;
 const action=()=>cookHouse({viewer,views,...(!fail && {round:42}),pause:async()=>{assert(held);at+=60001;},onStep:name=>steps.push(name)});
 if(fail)await assert.rejects(action);else {
  const cooked=await action();assert.equal(cooked.files.cook.round,42,'the published version, not the light\'s');assert.deepEqual(steps,['source','scene','light','finish']);F.validateScene(cooked.scene,cooked.files.cook);
  assert(!cooked.scene.report[0].left.some(row=>row.reason==='light writer'));assert.deepEqual(liveState(f),before);
 }
 Object.defineProperty(performance,'now',{value:clock,configurable:true});
 assert.equal(released,1);assert(!held);
}
{
 // Unsettled when the hold begins, ready a moment later: the cook waits and goes on.
 const f=fixture();let asked=0;
 await cookHouse({viewer:{holdLight:()=>()=>{},cookSource:()=>++asked<3?null:f.source,settled:()=>asked>=3},views:[{name:'test',camera,show(){}}],pause:async()=>{}});
 assert(asked>=3);
}
for(const step of ['source','scene','light','finish']) {
 const f=fixture();let released=0;
 await assert.rejects(()=>cookHouse({viewer:{holdLight:()=>()=>released++,cookSource:()=>f.source},views:[{name:'test',camera,show(){}}],pause:async()=>{},onStep:name=>{if(name===step)throw Error('step callback');}}),/step callback/);
 assert.equal(released,1);
}
{
 const f=fixture();let settled=0,views=0;
 await cookHouse({viewer:{holdLight:()=>()=>{},cookSource:()=>f.source,settled:()=>++settled>=3},views:[{name:'test',camera,show(){assert.equal(settled,3);views++;}}],pause:async()=>{}});assert.equal(views,1);
 const originalNow=performance.now;let at=0,released=0;Object.defineProperty(performance,'now',{value:()=>at,configurable:true});
 await assert.rejects(()=>cookHouse({viewer:{holdLight:()=>()=>released++,cookSource:()=>f.source,settled:()=>false},views:[],pause:async()=>{at+=60001;}}),/120 s/);assert.equal(released,1);
 Object.defineProperty(performance,'now',{value:originalNow,configurable:true});
}
console.log('PASS cookHouse ordered steps, actual failures in every part, callback failures, hold release, settled-before-view and 120 s timeout');

const {existsSync}=await import('node:fs');const graph=new Set();
function visit(url){if(graph.has(url))return;graph.add(url);assert(!/\/(atmosphere|daylight|reflections|twin_generator|twin_view|import_loaders)\.js$|\/editor\//.test(url),url);
 for(const match of readFileSync(new URL(url),'utf8').matchAll(/(?:from\s*|import\s*)['"]([^'"]+)['"]/g))if(match[1].startsWith('.')){const child=new URL(match[1],url);if(existsSync(child))visit(child.href);}}
visit(file('static/twin/cooked/sky.js'));visit(file('static/twin/cooked/light.js'));
console.log('PASS standalone sky/light module graphs');
"""

LIFECYCLE = SETUP + r"""
const {cookHouse}=await import(file('static/twin/cooked/cook.js'));
const {daylightLook}=await baked('daylight');
const h=harness();await h.viewer.rebuild({root:h.root,plan:{}});await h.tick();
const capture=h.viewer.cookSource(),initial=h.viewer.shownSky;
const scene=new THREE.Scene(),newest={look:{exposure:3}};
h.viewer.cookSource=()=>({...capture,scene,frames:[{color:[],depth:[],nodes:[],plantNodes:[]}],beforeRender(){},baked:'a'.repeat(32),round:1,
 look:daylightLook({}),lamps:[],glowState:{items:[],bulbs:[]},renderer:{toneMapping:0,toneMappingExposure:1,outputColorSpace:'srgb'},
 day:{cookSource:()=>({cache:null,current:{sun:{rgb:[0,0,0]}}})},reflections:{texture:null}});
await cookHouse({viewer:h.viewer,views:[{name:'test',camera:{position:[0,1,2],target:[0,0,0],up:[0,1,0],fov:40,near:.1,far:100},async show(){
 h.viewer.light({look:{exposure:2}});h.viewer.light(newest);await h.tick();assert.equal(h.viewer.shownSky,initial);assert(capture.current());
}}],pause:async()=>{}});
await h.tick();assert.equal(h.viewer.shownSky,newest);assert(!capture.current());h.viewer.dispose();
console.log('PASS real viewer sky ticks arriving in cookHouse are replayed afterwards');
"""

SNAPSHOT = 'const itemsCalls=[],updates=[];' + SETUP.replace(
    'layers:[]', "layers:[{id:'layer-file',kind:'lamp',lamp:'test-lamp'}]"
).replace('problems:[],step()', 'problems:[],setLamp(){},step()').replace(
    'createBakedGlow:()=>({setLamps(){},dispose(){}})',
    'createBakedGlow:()=>({setLamps(items){itemsCalls.push(items);},update:(...args)=>updates.push(args),dispose(){}})'
) + r"""
const h=harness();await h.viewer.rebuild({root:h.root,plan:{}});await h.tick();
const lamps=[{key:'first',marker:{device_id:'test-lamp'},position:new THREE.Vector3(1,2,3),rgb:[220,80,40],intensity:.7},
 {key:'second',marker:{device_id:'test-lamp'},position:new THREE.Vector3(4,5,6),rgb:[20,220,250],intensity:1.5},
 {key:'unbaked',marker:{device_id:'absent'},position:new THREE.Vector3(7,8,9),rgb:[255,241,201],intensity:.9}];
h.viewer.lamps(lamps,()=>true);await h.tick();
const a=h.viewer.cookSource().glowState;assert.equal(a.bulbs.length,3);assert.deepEqual(a.items.map(i=>i.position),lamps.map(l=>l.position.toArray()));
assert.deepEqual(a.bulbs.map(b=>b.layer),['test-lamp','test-lamp',null]);
for(const b of a.bulbs)assert.deepEqual([b.key,b.rgb,b.level],updates.filter(row=>row[0]===b.key).at(-1));
const materialCalls=updates.length;a.items[0].position[0]=999;a.bulbs[0].rgb[0]=999;
const b=h.viewer.cookSource().glowState;assert.equal(b.items[0].position[0],1);assert.equal(b.bulbs[0].rgb[0],220);assert.equal(updates.length,materialCalls,'snapshot never calls glow');
h.viewer.lamps(lamps,l=>l.key!=='second');await h.tick();
const off=h.viewer.cookSource().glowState.bulbs[1];assert(!off.on);assert.equal(off.level,0);assert.deepEqual(off.rgb,[20,220,250]);assert.deepEqual(off.onRgb,[255,241,201]);assert.equal(off.onLevel,1);
h.viewer.dispose();console.log('PASS real viewer copied glow ledger, exact raw bulb updates, multiple bulbs per layer, no layer and off defaults');
"""

if __name__ == '__main__':
    run(CPU + SCRIPT)
    run(LIFECYCLE)
    run(SNAPSHOT)
