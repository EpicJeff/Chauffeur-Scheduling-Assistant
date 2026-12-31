"""The hold on Baked's light during a cook, through the real viewer lifecycle."""
from test_twin_baked_layout_js import PREFIX, ROOT, run
from twin_editor_dom import run_node
from test_twin_baked_loading_js import _setup

SETUP = _setup.replace(
    'createReflections:()=>({apply(){},step:()=>false,dispose(){}})',
    'createReflections:()=>({settled:true,apply(){},step:()=>false,dispose(){}})',
).replace(
    'hasState:()=>true,',
    'hasState:()=>true,cookSource(){return {identity:frame};},',
)

HOLD = r"""
const h=harness();
await h.viewer.rebuild({root:h.root,plan:{},round:23});await h.tick();
const source=h.viewer.cookSource();assert(source);assert(source.current());
const initial=h.viewer.shownSky;
const release=h.viewer.holdLight();
assert.throws(()=>h.viewer.holdLight(),/already held/);
// Same values in a new object caused the real-house failure. Changed values
// must be held as well, with the last one winning on release.
h.viewer.light({look:{}});await h.tick();assert(source.current());
h.viewer.light({look:{exposure:2},invented:'earlier'});
const latest={look:{exposure:3},invented:'latest'};
h.viewer.light(latest);await h.tick();assert(source.current());
assert.equal(h.viewer.shownSky,initial);
release();await h.tick();assert.equal(h.viewer.shownSky,latest);assert(!source.current());
const after=h.viewer.cookSource();assert(after);release();await h.tick();assert(after.current(),'release is idempotent');
const next=h.viewer.holdLight();h.viewer.light({look:{}});next();await h.tick();assert(!after.current());
h.viewer.dispose();assert.throws(()=>h.viewer.holdLight(),/unavailable/);release();next();
console.log('PASS equal and changed sky values held across actual viewer steps; latest replayed; nested hold rejected; release idempotent');
"""

LAMPS = r"""
const calls=[];
""" + SETUP.replace('createBakedGlow:()=>({setLamps(){},dispose(){}})',
                     'createBakedGlow:()=>({setLamps(items){calls.push(items);},dispose(){}})') + r"""
const h=harness();await h.viewer.rebuild({root:h.root,plan:{}});await h.tick();
calls.length=0;
const release=h.viewer.holdLight();
h.viewer.lamps([],()=>false);h.viewer.evening([]);
h.viewer.lamps([],()=>true);h.viewer.evening([]);
await h.tick();assert.equal(calls.length,0,'lamp and evening calls do no work under the hold');
release();assert.equal(calls.length,1,'only the last lamp list is installed');
await h.tick();assert.equal(calls.length,1);h.viewer.dispose();
console.log('PASS lamps and evening deferred, latest list installed once');
"""

INVALIDATION = r"""
const h=harness();await h.viewer.rebuild({root:h.root,plan:{}});await h.tick();
const source=h.viewer.cookSource(),release=h.viewer.holdLight();assert(source.current());
h.a.geometry.attributes.position.version++;h.viewer.modelsChanged();await h.tick();
assert(!source.current(),'hold must not mask a real geometry or presentation change');
h.viewer.dispose();assert.doesNotThrow(release);
const d=harness();await d.viewer.rebuild({root:d.root,plan:{}});await d.tick();
const done=d.viewer.holdLight();d.viewer.light({look:{}});d.viewer.dispose();assert.doesNotThrow(done);
console.log('PASS real geometry changes invalidate held cooks; dispose cancels queued calls');
"""

CONTEXT = 'const calls=[];' + SETUP.replace('createBakedGlow:()=>({setLamps(){},dispose(){}})',
    'createBakedGlow:()=>({setLamps(items){calls.push(items);},dispose(){}})').replace(
    'const viewer=createBakedViewer({renderer:{domElement:new EventTarget()}',
    'const canvas=new EventTarget();const viewer=createBakedViewer({renderer:{domElement:canvas}',
).replace('return {viewer,a,b,root,frames,notices,visibility,tick,',
          'return {viewer,canvas,a,b,root,frames,notices,visibility,tick,') + r"""
const h=harness();await h.viewer.rebuild({root:h.root,plan:{}});await h.tick();
const source=h.viewer.cookSource(),release=h.viewer.holdLight();
const newest={look:{exposure:9}},list=[];h.viewer.light(newest);h.viewer.lamps(list,()=>true);
h.canvas.dispatchEvent(new Event('webglcontextlost',{cancelable:true}));
assert(!source.current());assert.doesNotThrow(release);assert.equal(h.viewer.cookSource(),null);
assert.throws(()=>h.viewer.holdLight(),/unavailable/);
h.canvas.dispatchEvent(new Event('webglcontextrestored'));
for(let i=0;i<20&&!h.viewer.shownSky;i++)await h.tick();
assert.equal(h.viewer.shownSky,newest,'the held sky is what comes back');h.viewer.dispose();
console.log('PASS context loss ends the hold and keeps the newest light; stale release harmless');
"""


from test_twin_baked_daylight_js import NODE_SCRIPT as DAYLIGHT_NODE
CPU = DAYLIGHT_NODE[DAYLIGHT_NODE.index('class CpuRenderer'):DAYLIGHT_NODE.index('const scene = new THREE.Scene();', DAYLIGHT_NODE.index('class CpuRenderer'))]
COOK = r"""
const {unpackPack}=await import(file('tests/cooked_helpers.js'));
const F = await import(file('static/twin/cooked/format.js'));
const {writeCookedLight} = await import(file('static/twin/cooked/light_writer.js'));
const {rebuildSun,rebuildReflections,applySum,rebuildLamps} = await import(file('static/twin/cooked/light.js'));
const {packFloat,unpackFloat,pack111110} = await import(file('static/twin/cooked/light_bits.js'));
const {daylightLook} = await baked('daylight');
const {lampValues} = await baked('lamp_values');
const {tintSum} = await import(file('static/twin/bake/lightmap_material.js'));
const {makePlaceUniformsGroup} = await baked('place_table');
const {bakedMaterial} = await baked('frame_material');
const {existsSync} = await import('node:fs');
const graph=new Set();
function visit(url) {
 if(graph.has(url))return;graph.add(url);
 assert(!/\/(daylight|reflections|twin_generator|twin_view|import_loaders)\.js$|\/editor\//.test(url),url);
 for(const match of readFileSync(new URL(url),'utf8').matchAll(/(?:from\s*|import\s*)['"]([^'"]+)['"]/g))if(match[1].startsWith('.')){const child=new URL(match[1],url);if(existsSync(child))visit(child.href);}
}
visit(file('static/twin/cooked/light.js'));
for (const m of [5,6]) for(let b=0;b<2**(m+5);b++) {
 if ((b>>m)===31 && b%(2**m)) assert.throws(()=>unpackFloat(b,m),/NaN/);
 else assert.equal(packFloat(unpackFloat(b,m),m),b);
}
const colors=[{rgb:[255,80,40],intensity:.35},{rgb:[100,200,255],intensity:.2}];
assert.deepEqual(lampValues(colors).rgb,tintSum(colors).toArray());
function rendererFor(textureData, offered) {
 const r=new CpuRenderer(), g=r.gl, state=new Map(), calls=[];
 const names=['READ_FRAMEBUFFER_BINDING','PIXEL_PACK_BUFFER_BINDING','PACK_ALIGNMENT','PACK_ROW_LENGTH','PACK_SKIP_PIXELS','PACK_SKIP_ROWS','READ_FRAMEBUFFER','COLOR_ATTACHMENT0','IMPLEMENTATION_COLOR_READ_FORMAT','IMPLEMENTATION_COLOR_READ_TYPE','RED','RGBA','RGB','UNSIGNED_BYTE','FLOAT','HALF_FLOAT','UNSIGNED_INT_10F_11F_11F_REV','PIXEL_PACK_BUFFER'];
 names.forEach((n,i)=>g[n]=100+i);
 const base=g.getParameter;g.getParameter=k=>state.has(k)?state.get(k):k===g.IMPLEMENTATION_COLOR_READ_FORMAT?offered[0](g):k===g.IMPLEMENTATION_COLOR_READ_TYPE?offered[1](g):names.some(n=>g[n]===k)?0:base(k);
 state.set(g.READ_FRAMEBUFFER_BINDING,{original:true});state.set(g.PIXEL_PACK_BUFFER_BINDING,{pbo:true});state.set(g.PACK_ALIGNMENT,8);
 state.set(g.PACK_ROW_LENGTH,11);state.set(g.PACK_SKIP_PIXELS,3);state.set(g.PACK_SKIP_ROWS,2);
 g.createFramebuffer=()=>({});g.deleteFramebuffer=()=>{};
 g.bindFramebuffer=(t,v)=>state.set(g.READ_FRAMEBUFFER_BINDING,v);
 g.bindBuffer=(t,v)=>state.set(g.PIXEL_PACK_BUFFER_BINDING,v);
 g.pixelStorei=(t,v)=>state.set(t,v);g.readBuffer=()=>{};
 let selected;
 g.framebufferTextureLayer=(t,a,tex,level,layer)=>{selected={tex,level,layer};};
 g.NO_ERROR=0;g.getError=()=>0;
 g.readPixels=(x,y,w,h,format,type,data)=>{calls.push([selected,format,type]);const src=textureData.get(selected.tex)[selected.level][selected.layer];
  if(data instanceof Uint8Array && data.length===src.length*4){for(let i=0;i<src.length;i++)data[i*4]=src[i];}
  else if(data instanceof Float32Array && src instanceof Uint32Array){for(let i=0;i<src.length;i++){const b=src[i];data.set([unpackFloat(b&2047,6),unpackFloat(b>>>11&2047,6),unpackFloat(b>>>22,5),1],i*4);}}
  else if(data instanceof Float32Array && src instanceof Uint16Array)data.set(Float32Array.from(src, THREE.DataUtils.fromHalfFloat));
  else data.set(src);
 };
 r.properties={get:t=>({__webglTexture:t})};
 r.toneMapping=THREE.ACESFilmicToneMapping;r.toneMappingExposure=1.2;r.outputColorSpace=THREE.SRGBColorSpace;
 return {r,g,state,calls};
}
const camera={position:[0,5,9],target:[0,0,0],up:[0,1,0],fov:38,near:.1,far:100};
for(const night of [false,true])for(const format of ['R11F_G11F_B10F','RGBA16F'])for(const packed of [false,true]) {
 const packer=F.createPacker(), host=new THREE.Scene(), scene={version:2,views:[{name:'overview',camera,limits:{}}],geometries:[],textures:[],materials:[],draws:[],bindings:{},light:{},report:[{draws:0,triangles:0,left:[]}]};
 const look=daylightLook({look:{sun:night?0:2,sunColor:[1,.8,.6],ambient:.5},sunDirection:[0,1,0]});
 const cache={width:2,depth:3,texture:{}},texture={image:{depth:2}}, data=new Map();
 data.set(cache.texture,[[new Uint8Array([0,1,100,255]),new Uint8Array([2,3,4,5]),new Uint8Array([255,4,2,0])]]);
 const levels=[2,1].map(size=>Array.from({length:2},(_,layer)=>format==='RGBA16F'?Uint16Array.from({length:size*size*4},(_,i)=>0x3000+layer*32+i):Uint32Array.from({length:size*size},(_,i)=>pack111110(.5+layer,i+1,2))));data.set(texture,levels);
 const {r,g,state,calls}=rendererFor(data,packed?[g=>g.RGB,g=>g.UNSIGNED_INT_10F_11F_11F_REV]:[g=>g.RGBA,g=>format==='RGBA16F'?g.HALF_FLOAT:g.FLOAT]);
 r.setRenderTarget(new THREE.WebGLRenderTarget(7,7),2,1);const targetBefore=r.target;const before=[...state], original=[r.autoClear,r.localClippingEnabled,r.info.autoReset,r.color.toArray(),r.alpha,r.viewport.toArray(),r.scissor.toArray()];
 const table=makePlaceUniformsGroup(32), uniforms={bakedRefl:{value:texture},bakedReflMaxLod:{value:1},bakedReflSize:{value:2},bakedCaptureMode:{value:0},bakedPlaceCount:{value:2},bakedSunDir:{value:new THREE.Vector3(0,1,0)},bakedSunRgb:{value:new THREE.Vector3(2,1,.5)},bakedSkyFillLum:{value:new THREE.Vector3(.1,.2,.3)}};
 for(const [i,name] of ['Centre','Min','Max','Avg'].entries())uniforms['bakedPlace'+name]=table.group.uniforms[i];
 uniforms.bakedPlaceCentre.value[0].set(0,1,0,0);uniforms.bakedPlaceCentre.value[1].set(1,2,3,1);
 const values=lampValues(colors), lamps=[{id:'lamp',members:['a','b'],name:'test',on:true,rgb:values.rgb,onRgb:values.rgb,glow:values.glow}];
 const source={look,baked:'a'.repeat(32),lamps,renderer:r,scene:host,time:null,current:()=>true,day:{cookSource:()=>({current:look,cache})},reflections:{texture,uniforms,tableCapacity:32,placeGroup:table.group,stats:()=>({size:2,maxLod:1,format})}};
 let yields=0;await writeCookedLight({scene,packer,source,pause:async()=>{yields++;assert.deepEqual([...state],before);}});
 assert.equal(r.target,targetBefore);assert.equal(r.layer,2);assert.equal(r.level,1);assert.equal(yields,night?4:7);assert.deepEqual([...state],before);
 assert.deepEqual([r.autoClear,r.localClippingEnabled,r.info.autoReset,r.color.toArray(),r.alpha,r.viewport.toArray(),r.scissor.toArray()],original);
 const result=await unpackPack(await packer.finish(scene,{baked:source.baked,round:1})), saved=JSON.parse(new TextDecoder().decode(result.files.get(result.cook.scene))), options={files:result.files,readArray:F.readArray};
 F.validateScene(saved,result.cook);
 const rebuilt=rebuildReflections(saved.light,options), sun=rebuildSun(saved.light,options);
 levels.forEach((layers,i)=>assert.deepEqual(rebuilt.texture.mipmaps[i].data,new layers[0].constructor([...layers[0],...layers[1]])));
 if(night){assert.equal(sun.texture,null);sun.direct({});}else {
  assert.deepEqual([...sun.texture.image.data],data.get(cache.texture)[0].flatMap(a=>[...a]));
  const slots=[{page:0,x:2,y:3,slotX:4,slotY:5},{page:0,x:6,y:7,slotX:8,slotY:9},{page:2,x:1,y:0,slotX:2,slotY:3}];const draws=[];
  sun.direct({slots,renderer:{render(s,c){const mesh=s.children[0];draws.push([mesh.material.uniforms.inputLayer.value,mesh.geometry.instanceCount,[...mesh.geometry.attributes.sourceSlot.data.array.slice(0,mesh.geometry.instanceCount*4)],mesh.material.uniforms.sunRgb.value.toArray()]);}}});
  assert.deepEqual(draws,[[0,2,[2,3,4,5,6,7,8,9],look.sun.rgb],[2,1,[1,0,2,3],look.sun.rgb]]);assert.equal(sun.direct.busy,false);
 }
 const sink=()=>{const calls=[];return {calls,setSky:x=>calls.push(['sky',x]),setFill:x=>calls.push(['fill',x]),setSun:(...x)=>calls.push(['sun',...x])};};
 const live=sink(), cooked=sink();look.apply(live);applySum(saved.light,cooked);assert.deepEqual(cooked.calls,live.calls);
 const lampCalls=[],glows=[],control=rebuildLamps(saved.light,{sum:{setLamp:(...x)=>lampCalls.push(x)},glow:{update:(...x)=>glows.push(x)}});
 assert.deepEqual(lampCalls[0],['lamp',values.rgb]);assert.deepEqual(glows[0],['lamp',values.glow.rgb,values.glow.level]);
 for(const change of [{id:'lamp',on:false},{id:'lamp',on:true},{id:'lamp',on:true,rgb:[.5,.1,.8]}]){control.setLamps([change]);const want=lampValues([],false,change.on?(change.rgb??values.rgb):[0,0,0]);assert.deepEqual(lampCalls.at(-1),['lamp',want.rgb]);assert.deepEqual(glows.at(-1),['lamp',want.glow.rgb,want.glow.level]);}
 const mat=new THREE.MeshStandardMaterial({roughness:.2,metalness:.8}),sum={texture:new THREE.DataTexture()},manifest={page:2,pages:1};
 const a=bakedMaterial(mat,{sum,manifest,kind:'surface',vertexGlow:false,rich:'rich',reflections:{texture,uniforms,tableCapacity:32,placeGroup:table.group}}),b=bakedMaterial(mat,{sum,manifest,kind:'surface',vertexGlow:false,rich:'rich',reflections:rebuilt});
 const compile=m=>{const shader={...THREE.ShaderLib.basic,uniforms:{}};m.onBeforeCompile(shader);return shader;};
 const sa=compile(a),sb=compile(b);assert.equal(a.customProgramCacheKey(),b.customProgramCacheKey());assert.equal(sa.vertexShader,sb.vertexShader);assert.equal(sa.fragmentShader,sb.fragmentShader);
 for(const key of ['bakedReflMaxLod','bakedReflSize','bakedPlaceCount','bakedCaptureMode','bakedSunDir','bakedSunRgb','bakedSkyFillLum'])assert.deepEqual(sa.uniforms[key].value,sb.uniforms[key].value);
 const failScene={light:{}};const oldRead=g.readPixels;g.readPixels=()=>{throw Error('invented read failure');};await assert.rejects(()=>writeCookedLight({scene:failScene,packer:F.createPacker(),source,pause:async()=>{}}),/invented read failure/);assert.deepEqual(failScene.light,{});assert.deepEqual([...state],before);assert.equal(r.target,targetBefore);g.readPixels=oldRead;
 const invalid=structuredClone(saved);invalid.light.renderer.exposure=-1;assert.throws(()=>F.validateScene(invalid,result.cook),/light/);
 invalid.light=structuredClone(saved.light);invalid.light.reflections.levels[1].size=2;assert.throws(()=>F.validateScene(invalid,result.cook),/light/);
 sun.dispose();rebuilt.dispose();table.release();
}
const emptySource={baked:'a'.repeat(32),look:daylightLook({}),lamps:[],time:'2026-12-30T19:00:00.000Z',scene:new THREE.Scene(),renderer:{toneMapping:0,toneMappingExposure:1,outputColorSpace:'srgb'},day:{cookSource:()=>({current:{sun:{rgb:[0,0,0]}},cache:null})},reflections:{texture:null}};
const emptyScene={};await writeCookedLight({scene:emptyScene,packer:F.createPacker(),source:emptySource});assert.equal(emptyScene.light.sun,null);assert.equal(emptyScene.light.reflections,null);assert.equal(emptyScene.light.time,emptySource.time);assert.equal(rebuildReflections(emptyScene.light,{}),null);
const {prepareLightArrays}=await import(file('static/twin/cooked/light.js'));
const slices=[new Uint8Array(1100000).fill(17),new Uint8Array(1100000).fill(31)];let copyPauses=0;
const joined=await prepareLightArrays({sun:{data:slices}},{readArray:a=>a},async()=>{copyPauses++;});
assert(copyPauses>=4);assert.deepEqual(joined.get(slices).subarray(0,1100000),slices[0]);assert.deepEqual(joined.get(slices).subarray(1100000),slices[1]);
console.log('PASS sliced contiguous light copies');
console.log('PASS light round trips day/night, packed/float readback, both reflection formats, renderer restoration, lamps, sum, direct draws, rich programs, module graph and all 11/10-bit patterns');
"""



LAMP_SNAPSHOT = 'const sums=[],glows=[];' + SETUP.replace("layers:[]", "layers:[{id:'layer-file',kind:'lamp',lamp:'test-lamp'}]").replace('problems:[],step()', 'problems:[],setLamp:(...args)=>sums.push(args),step()').replace('createBakedGlow:()=>({setLamps(){},dispose(){}})', 'createBakedGlow:()=>({setLamps(){},update:(...args)=>glows.push(args),dispose(){}})') + r"""
const {tintSum}=await import(file('static/twin/bake/lightmap_material.js'));
const h=harness();await h.viewer.rebuild({root:h.root,plan:{}});await h.tick();
const lamp={key:'invented-fixture',marker:{device_id:'test-lamp',name:'Test lamp'},position:new THREE.Vector3(),rgb:[220,80,40],intensity:.7};
for(const on of [true,false,true]) {
 h.viewer.lamps([lamp],()=>on);await h.tick();
 const saved=h.viewer.cookSource().lamps[0];
 assert.equal(saved.id,'test-lamp');assert.deepEqual(saved.members,['test-lamp']);assert.equal(saved.name,'Test lamp');assert.equal(saved.on,on);
 assert.deepEqual(saved.rgb,on?tintSum([lamp]).toArray():[0,0,0]);
 assert.deepEqual(saved.rgb,sums.at(-1)[1]);
 assert.deepEqual([saved.id,saved.glow.rgb,saved.glow.level],glows.filter(x=>x[0]==='test-lamp').at(-1));
 assert.deepEqual(saved.onRgb,on?saved.rgb:tintSum([{rgb:[255,241,201],intensity:1}]).toArray());
}
// The shapes lamps show: linear colours, a tube scaled by its level, none for a fire.
const shapeOf=(extra)=>({...lamp,bulb:new THREE.Mesh(),...extra});let floorShown=true;
const linear=rgb=>new THREE.Color().setRGB(...rgb.map(v=>v/255),THREE.SRGBColorSpace);
h.viewer.lamps([shapeOf({}),shapeOf({key:'tube',glow:{}}),shapeOf({key:'dark',glow:{},intensity:0}),shapeOf({key:'fire',objectSource:{fire:true}}),lamp],
 l=>l.intensity>0,{placed:()=>floorShown,gain:2});await h.tick();
const shapes=h.viewer.cookSource().bulbShapes;let found=shapes();
assert.deepEqual(found.map(b=>[b.key,b.layer,b.placed]),[['invented-fixture','test-lamp',true],['tube','test-lamp',true],['dark','test-lamp',true]]);
assert.deepEqual(found.map(b=>b.rgb),[linear(lamp.rgb).multiplyScalar(2),linear(lamp.rgb).multiplyScalar(1.4),linear([255,241,201]).multiplyScalar(2)].map(c=>c.toArray()));
floorShown=false;assert(shapes().every(b=>!b.placed),'asked again for every view');
h.viewer.dispose();console.log('PASS actual viewer lamp snapshot on/off, default on colour, shared sum/glow arithmetic');
"""

DIRECT = DAYLIGHT_NODE[:DAYLIGHT_NODE.index('// Unmoved sun does no work')] + r"""
const {unpackPack}=await import(file('tests/cooked_helpers.js'));
const {createPacker,readArray}=await import(file('static/twin/cooked/format.js'));
const {rebuildSun}=await import(file('static/twin/cooked/light.js'));
const pack=createPacker(),page=manifest.page,layers=manifest.pages;
const rows=Array.from({length:layers},()=>pack.array(new Uint8Array(page*page).fill(255)));
const saved={version:2,views:[{name:'test',camera:{position:[0,1,3],target:[0,0,0],up:[0,1,0],fov:40,near:.1,far:100},limits:{}}],geometries:[],textures:[],materials:[],draws:[],bindings:{},light:{},report:[{draws:0,triangles:0,left:[]}]};
const packed=await unpackPack(await pack.finish(saved,{baked:'a'.repeat(32),round:1}));
const sun=rebuildSun({sun:{page,layers,data:JSON.parse(JSON.stringify(rows)),direction:dlClear.sun.direction,rgb:dlClear.sun.rgb}},{files:packed.files,readArray});
const slots=[{page:0,x:2,y:4,slotX:8,slotY:9},{page:0,x:5,y:6,slotX:1,slotY:2},{page:1,x:3,y:4,slotX:6,slotY:7},{page:0,x:0,y:1,slotX:2,slotY:3}];
function recorder(){const draws=[];return {draws,render(s,c){const m=s.children[0],g=m.geometry,u=m.material.uniforms;draws.push({vertex:m.material.vertexShader,fragment:m.material.fragmentShader,defines:m.material.defines,layer:u.inputLayer.value,rgb:u.sunRgb.value.toArray(),target:u.targetSize.value,tile:u.tileSize.value,instances:g.instanceCount,data:[...g.attributes.sourceSlot.data.array.slice(0,g.instanceCount*4)]});}};}
const a=recorder(),b=recorder();daylight.direct({renderer:a,slots});sun.direct({renderer:b,slots});assert.deepEqual(a.draws,b.draws);assert.equal(b.draws.length,3);
sun.dispose();daylight.dispose();console.log('PASS actual live/cooked direct shaders, uniforms, instances and page draws');
"""

if __name__ == '__main__':
    run(CPU + COOK)
    run(DIRECT)
    run(LAMP_SNAPSHOT)
    run(SETUP + HOLD)
    run(LAMPS)
    run(SETUP + INVALIDATION)
    run(CONTEXT)

    # Mutation check in the Node module loader, never in the worktree: removing
    # the hold must make the real lifecycle assertion fail.
    mutation = r"""
registerHooks({load(url, ctx, next) {
    const result=next(url,ctx);
    if (url.endsWith('/baked/viewer.js')) return {...result, source:String(result.source).replace(
        "if (!lightHold) return false;", "return false;")};
    return result;
}});
"""
    code, output = run_node(PREFIX + mutation + SETUP + HOLD,
                            {'root': ROOT.as_posix()}, timeout=90)
    assert code != 0 and 'AssertionError' in output, output
    print('PASS negative control: bypassing the hold fails the sky lifecycle assertion')
