"""Cooked materials use the same builders, programs and frozen uniforms as Baked."""
from test_twin_baked_layout_js import run

SCRIPT = r"""
const {unpackPack}=await import(file('tests/cooked_helpers.js'));
const {createMaterialWriter, rebuildMaterial, rebuildTextures, encodeUniform, decodeUniform} = await import(file('static/twin/cooked/materials.js'));
const {createPacker} = await import(file('static/twin/cooked/format.js'));
const {bakedMaterial, bakedMaterialInputs} = await baked('frame_material');
const {bakedPlantMaterial, bakedPlantInputs} = await baked('plants');
const {installWeatherSurface} = await import(file('static/twin/sky/weather_surface.js'));
const {installSeasons} = await import(file('static/twin/sky/seasons.js'));
const {installStageHaze, environmentBindings, ownEnvironmentBindings} = await import(file('static/twin/sky/stage_haze.js'));
const {existsSync}=await import('node:fs');
const graph=new Set();
function visit(url){if(graph.has(url))return;graph.add(url);assert(!/\/(twin_generator|twin_view|import_loaders)\.js$|\/editor\//.test(url),url);
 for(const match of readFileSync(new URL(url),'utf8').matchAll(/(?:from\s*|import\s*)['"]([^'"]+)['"]/g))if(match[1].startsWith('.')){const child=new URL(match[1],url);if(existsSync(child))visit(child.href);}
}
visit(file('static/twin/cooked/materials.js'));
const tex = () => new THREE.DataTexture(new Uint8Array([40,70,100,255]),1,1);
const sum = {texture: tex()}, detail = tex(), manifest = {page:128,pages:2};
const scene = {materials:[],textures:[],bindings:{}}, packer = createPacker();
const writer = createMaterialWriter({scene,packer,readTexture:async t=>({data:t.image.data,width:1,height:1})});
const compile = m => {const s={...THREE.ShaderLib.basic,uniforms:{}};m.onBeforeCompile(s);return s;};
const canon = v => v?.isTexture ? ['texture',v.image?.data && [...v.image.data],v.channel,v.matrix.toArray()]
 : v?.toArray ? [v.constructor.name,v.toArray()] : ArrayBuffer.isView(v) ? [v.constructor.name,[...v]]
 : Array.isArray(v) ? v.map(canon) : v;
// Signed zero in a UV matrix is the same GPU value and JSON canonicalises it.
const uniforms = s => JSON.parse(JSON.stringify(Object.fromEntries(Object.entries(s.uniforms).map(([k,u])=>[k,canon(u.value)]))));
let count=0;const roundtrips=[];
for (const kind of ['surface','model']) for (const vertexGlow of [false,true])
for (const rich of [null,'rich','glass','water','mirror']) for (const detailed of [false,true]) for(const cutout of [false,true]) {
 const src=new THREE.MeshStandardMaterial({name:'test',color:0x4588aa,opacity:.6,transparent:true,side:THREE.DoubleSide,fog:!cutout,alphaTest:cutout ? .35 : 0});
 src.map=tex();src.normalMap=tex();src.roughnessMap=tex();src.metalnessMap=tex();
 src.userData.seasonLawn=true;src.userData.paneBaseOpacity=.42;
 if(rich==='water')src.userData.waterSurface={waterField:{value:tex()},waterLookA:{value:new THREE.Vector4(1,2,3,4)}};
 const host=new THREE.Scene();host.add(new THREE.Mesh(new THREE.PlaneGeometry(),src));
 const haze=installStageHaze(host),season=installSeasons(host),weather=installWeatherSurface(host);
 haze.prepare(host);season.prepare(host);season.update({presence:.4,autumn:.2,spring:.1,dormancy:.6});weather.prepare(host);weather.update({snow_cm:3});
 const original=bakedMaterial(src,{sum,detail:detailed?detail:null,manifest,kind,vertexGlow,rich});
 original.opacity=.73;original.depthWrite=false;original.clippingPlanes=[new THREE.Plane(new THREE.Vector3(0,-1,0),3)];
 const before=compile(original), id=await writer.save(original);
 roundtrips.push({id,key:original.customProgramCacheKey(),vertex:before.vertexShader,fragment:before.fragmentShader,uniforms:uniforms(before)});
 assert.equal(await writer.save(original),id,'equal saved contents share a material');
 const saved=JSON.parse(JSON.stringify(scene.materials[id]));
 const rebuilt=rebuildMaterial(saved,{textures:writer.textures,bindings:JSON.parse(JSON.stringify(scene.bindings)),sum,detail,manifest});
 assert.equal(rebuilt.customProgramCacheKey(),original.customProgramCacheKey());
 const after=compile(rebuilt);
 assert.equal(after.vertexShader,before.vertexShader);assert.equal(after.fragmentShader,before.fragmentShader);
 assert.deepEqual(rebuilt.defines,original.defines);assert.deepEqual(uniforms(after),uniforms(before));
 assert.equal(rebuilt.userData.textureUnits,original.userData.textureUnits);
 for(const p of ['transparent','opacity','depthWrite','side','vertexColors','premultipliedAlpha','forceSinglePass'])assert.equal(rebuilt[p],original[p],p);
 assert(rebuilt.clippingPlanes[0].equals(original.clippingPlanes[0]));
 assert.equal(bakedMaterialInputs(original).source,src);
 if(bakedMaterialInputs(original).ormMap)assert.equal(saved.maps.roughnessMap,saved.maps.metalnessMap);
 const bindings=structuredClone(scene.bindings);delete bindings[saved.bindings[0]];
 assert.throws(()=>rebuildMaterial(saved,{textures:writer.textures,bindings,sum,detail,manifest}),/missing binding/);
 haze.dispose();season.dispose();weather.dispose();count++;
}
for(const instanced of [false,true])for(const surface of [false,true]) {
 const src=new THREE.MeshBasicMaterial({map:tex(),alphaTest:.4});src.defines=instanced?{PLANT_CARD_INSTANCING:1}:{};
 src.userData={seasonFoliage:'card',seasonCardAtlas:2};if(surface)src.userData.plantSurfaceMap=tex();
 const light={bakedPlantSunDir:{value:new THREE.Vector3(.1,.9,.2)},bakedPlantSunRgb:{value:new THREE.Vector3(2,3,4)}};
 const original=bakedPlantMaterial(src,light),id=await writer.save(original);
 assert.equal(bakedPlantInputs(original).source,src);
 const rebuilt=rebuildMaterial(JSON.parse(JSON.stringify(scene.materials[id])),{textures:writer.textures,bindings:JSON.parse(JSON.stringify(scene.bindings))});
 const a=compile(original),b=compile(rebuilt);assert.equal(a.vertexShader,b.vertexShader);assert.equal(a.fragmentShader,b.fragmentShader);
 assert.deepEqual(uniforms(a),uniforms(b));assert.equal(original.customProgramCacheKey(),rebuilt.customProgramCacheKey());
}
for(const value of [1,true,new THREE.Color(.1,.2,.3),new THREE.Vector2(1,2),new THREE.Vector3(1,2,3),new THREE.Vector4(1,2,3,4),new THREE.Matrix3(),new THREE.Matrix4(),new Float32Array([1,2]),[new THREE.Vector3(1,2,3),false]]) {
 const saved=await encodeUniform(value,async()=>0,'test');assert.deepEqual(canon(decodeUniform(JSON.parse(JSON.stringify(saved)),[])),canon(value));
}
await assert.rejects(()=>encodeUniform(new Date(),async()=>0,'badUniform'),/badUniform/);
// Finish the real container and reconstruct textures, rather than handing the
// reader live source objects. This also exercises the shared packed-map path.
Object.assign(scene,{version:2,views:[{name:'test',camera:{position:[0,3,5],target:[0,0,0],up:[0,1,0],fov:40,near:.1,far:100},limits:{}}],geometries:[],draws:[],report:[{draws:0,triangles:0,left:[]}],light:{}});
const finished=await unpackPack(await packer.finish(scene,{baked:'a'.repeat(32),round:1}));
const savedScene=JSON.parse(new TextDecoder().decode(finished.files.get(finished.cook.scene)));
const rebuiltTextures=await rebuildTextures(savedScene,finished.files,{readArray:(await import(file('static/twin/cooked/format.js'))).readArray});
for(const pair of roundtrips){
 const mat=rebuildMaterial(savedScene.materials[pair.id],{textures:rebuiltTextures,bindings:savedScene.bindings,sum,manifest});
 const s=compile(mat);assert.equal(mat.customProgramCacheKey(),pair.key);assert.equal(s.vertexShader,pair.vertex);assert.equal(s.fragmentShader,pair.fragment);
 assert.deepEqual(uniforms(s),pair.uniforms);
}
let reads=0;const image={data:new Uint8Array([1,2,3,4]),width:1,height:1},a=new THREE.DataTexture(),b=new THREE.DataTexture();a.image=image;b.image=image;b.wrapS=THREE.RepeatWrapping;b.offset.set(.2,.3);
const small={textures:[],materials:[],bindings:{}},smallWriter=createMaterialWriter({scene:small,packer:createPacker(),readTexture:async()=>{reads++;return {data:image.data,width:1,height:1};}});
await smallWriter.saveTexture(a);await smallWriter.saveTexture(b);assert.equal(reads,1);assert.equal(small.textures.length,2);assert.equal(small.textures[0].source,small.textures[1].source);
// Frozen sets are owned by the cook, even when the source's uniform object is
// edited later. Equal values in a differently ordered object still deduplicate.
const freezeHost=new THREE.Scene(),freezeSource=new THREE.MeshStandardMaterial();freezeHost.add(new THREE.Mesh(new THREE.PlaneGeometry(),freezeSource));
const fw=installWeatherSurface(freezeHost);fw.prepare(freezeHost);
const frozenMaterial=bakedMaterial(freezeSource,{sum,manifest,kind:'surface',vertexGlow:false});
const frozenId=await writer.save(frozenMaterial);fw.update({snow_cm:8});
const changedId=await writer.save(frozenMaterial);assert.notEqual(changedId,frozenId);
const frozen=rebuildMaterial(JSON.parse(JSON.stringify(scene.materials[frozenId])),{textures:writer.textures,bindings:JSON.parse(JSON.stringify(scene.bindings)),sum,manifest});
assert.equal(compile(frozen).uniforms.weatherSurface.value.y,0);assert.equal(compile(frozenMaterial).uniforms.weatherSurface.value.y,1);fw.dispose();
const invalidSource=new THREE.MeshStandardMaterial();ownEnvironmentBindings(invalidSource,[['stage-haze-1',{uniforms:{missingValue:{value:undefined}},patch:null}]]);
const invalid=bakedMaterial(invalidSource,{sum,manifest,kind:'surface',vertexGlow:false});
await assert.rejects(()=>writer.save(invalid),/stage-haze-1.missingValue/,'undefined uniform values must not disappear in JSON');
console.log(`PASS ${count} surface/model/glow/detail/rich round trips, plants, frozen bindings and tagged types`);
"""

if __name__ == '__main__':
    run(SCRIPT)
