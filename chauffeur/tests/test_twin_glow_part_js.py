"""Area/line model sources and own-image glow, executed using the real Three materials."""
import sys
from twin_live_node_rig import run
DRIVER = r'''
const {ownGlow,hostedGlowPartsByHost}=await import(file('static/twin/own_glow.js'));
const dynamic=new THREE.MeshStandardMaterial();dynamic.userData.variant='first';
dynamic.customProgramCacheKey=function(){return this.userData.variant;};ownGlow(dynamic);
assert.equal(dynamic.customProgramCacheKey(),'first|ownGlow');dynamic.userData.variant='second';
assert.equal(dynamic.customProgramCacheKey(),'second|ownGlow');ownGlow(dynamic);assert.equal(dynamic.customProgramCacheKey(),'second|ownGlow');
dynamic.dispose();
const m=await import(file('static/twin/model_anchors.js'));
const {fixtureRotation}=await import(file('static/twin/live/fixture_geometry.js'));
const {buildFixtureModels}=await import(file('static/twin/fixture_models.js'));
const {createFixtureGlow}=await import(file('static/twin/live/fixture_glow.js'));
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
const frame={size:[1,1,1],fix:{height_m:2,turn:41},anchors:[
 {id:'screen',kind:'light',shape:'area',at:[0,.5,0],rotation_deg:[17,31,63],dir:m.anchorDirection([17,31,63]),size:[1.2,.7],glow_part:'screen',share:3},
 {id:'strip',kind:'light',shape:'line',at:[0,0,0],to:[1,1,0],dir:[0,-1,0],share:1}]};
const fixture={id:'tv',shape:'model',model:'demo-tv',ref:'absolute',at:[3,4,5],scale:1.5,rotation_deg:27,mount_normal:[1,0,0],model_frame:frame};
const [area,line]=m.modelLightSources(fixture,frame);
assert.equal(area.shape,'area');near(area.size_ft[0],1.2*3/.3048);near(area.size_ft[1],.7*3/.3048);
const transform=m.fixtureModelTransform(fixture,frame);
const expected=m.copyDir(frame,frame.anchors[0].dir).applyQuaternion(transform.quaternion);
const actual=new THREE.Vector3(0,0,-1).applyQuaternion(fixtureRotation(area));
assert.ok(actual.distanceTo(expected)<1e-6,'area emits along rotated anchor direction');
const x=m.copyDir(frame,new THREE.Vector3(1,0,0).applyQuaternion(m.anchorQuaternion([17,31,63])).toArray()).applyQuaternion(transform.quaternion);
assert.ok(new THREE.Vector3(1,0,0).applyQuaternion(fixtureRotation(area)).distanceTo(x)<1e-6,'rectangle retains roll');
assert.equal(line.shape,'line');assert.equal(line.path.length,2);assert.equal(line.width_in,.5);near(area.share,.75);near(line.share,.25);
assert.equal(area.glow_part,'screen');
const scene=new THREE.Scene();const glow=createFixtureGlow(scene,{...area,fixture_id:area.id});assert.equal(scene.children.length,0,'own glow removes quad');assert.equal(glow.mesh,null);glow.update([255,255,255],1,true);glow.stop();
const source=new THREE.Group(),base=new THREE.MeshStandardMaterial({color:'#80c040'});
base.map=new THREE.Texture();base.onBeforeCompile=shader=>{shader.fragmentShader='// prior\n'+shader.fragmentShader;};base.customProgramCacheKey=()=> 'surface';
for(const part of ['screen','case']){const mesh=new THREE.Mesh(new THREE.BoxGeometry(),base);mesh.userData.partKey=part;mesh.castShadow=true;source.add(mesh);}
const plan={buildings:[],site:{},light_fixtures:{'light.tv':[fixture,{...fixture,id:'dark',share:0}], 'light.off':[{...fixture,id:'off'}]}};
const {resolveEmitters}=await import(file('static/twin/live/emitters.js'));
const {rectPieces,emitterSamples}=await import(file('static/twin/bake/fixture_terms.js'));
const {emitterTable}=await import(file('static/twin/bake/model_bricks.js'));
const resolved=resolveEmitters(plan,{'light.tv':{state:'on',attributes:{brightness:255}}},plan).filter(e=>e.model_fixture_id==='tv');
assert.deepEqual(resolved.map(e=>e.shape),['area','line']);
for(const e of resolved) {assert.ok(rectPieces(e).length>0);assert.ok(emitterSamples([e]).length>0);}
const bake=emitterTable([{device:'light.tv',grid:'test',emitters:resolved}],new Set(['light.tv']));
assert.ok(bake.some(e=>e.shape===2));assert.ok(bake.some(e=>e.shape===3));
const areaRecord=bake.find(e=>e.shape===2);assert.ok(areaRecord.axis.distanceTo(expected)<1e-6);
const noGlow=resolved.map(e=>{const copy={...e};delete copy.glow_part;return copy;});
assert.deepEqual(emitterSamples(resolved),emitterSamples(noGlow),'glow parts do not alter baked light transport');
const built=buildFixtureModels(plan,{},'high',{load:async()=>source});await built.ready;
const copies=[...built.entries.values()].map(e=>e.model.children[0].material);
assert.notEqual(copies[0],copies[1]);assert.notEqual(copies[0],base);
for(const material of copies){assert.equal(material.customProgramCacheKey(),'surface|ownGlow');assert.equal(material.emissiveMap,null);assert.equal(material.emissiveIntensity,0);
 const shader={fragmentShader:'#include <emissivemap_fragment>'};material.onBeforeCompile(shader,{});
 assert.ok(shader.fragmentShader.startsWith('// prior'));assert.ok(shader.fragmentShader.includes('totalEmissiveRadiance *= diffuseColor.rgb;'));
}
assert.equal(base.customProgramCacheKey(),'surface');assert.equal(built.entries.get('tv').model.children[1].material,base);
assert.equal(built.entries.get('tv').model.children[0].castShadow,false);
const glows=[];built.group.traverse(o=>{if(o.isMesh&&o.layers.isEnabled(0)&&o.material.userData.ownGlow)glows.push(o.material);});
assert.equal(new Set(glows).size,3,'dark copy has separate live owner in batches');
assert.ok(glows.every(g=>g.customProgramCacheKey()==='surface|ownGlow'));
const many=buildFixtureModels({...plan,light_fixtures:{'light.tv':Array.from({length:10},(_,i)=>({...fixture,id:'many'+i}))}}, {}, 'high', {load:async()=>source});await many.ready;
const manyGlows=[];many.group.traverse(o=>{if(o.isMesh && o.layers.isEnabled(0) && o.material.userData.ownGlow)manyGlows.push(o.material);});
assert.equal(new Set(manyGlows).size,1,'ten screens on the same light share their batch');
assert.equal(manyGlows[0].userData.fixtureModelGlowIds.length,10);
assert.equal(manyGlows[0].customProgramCacheKey(),'surface|ownGlow');
console.log('ok area_line_sources_and_own_glow_copy_programs');
const {applyObjectMaterials,reapplyObjectMaterials}=await import(file('static/twin/objects.js'));
const {hostedGlowParts}=await import(file('static/twin/own_glow.js'));
// Index once per plan: host identity and fixture order match the former per-host scan.
const indexPlan={light_fixtures:{a:[
 {id:'a',shape:'area',glow_part:'screen',anchor:{host:{kind:'item',id:'tv',building:'b'}}},
 {id:'other-building',shape:'area',glow_part:'glass',anchor:{host:{kind:'item',id:'tv',building:'c'}}},
 {id:'yard',shape:'area',glow_part:'screen',anchor:{host:{kind:'furniture',id:'tv'}}},
 {id:'no-glow',shape:'area',anchor:{host:{kind:'item',id:'tv',building:'b'}}}],b:[
 {id:'b',shape:'area',glow_part:'body',anchor:{host:{kind:'item',id:'tv',building:'b'}}}]}};
const index=hostedGlowPartsByHost(indexPlan);
for(const host of [{kind:'item',id:'tv',building:'b'},{kind:'item',id:'tv',building:'c'},{kind:'furniture',id:'tv'},{kind:'planting',id:'tv'},{kind:'item',id:'missing'}]){
 const expected=Object.values(indexPlan.light_fixtures).flat().filter(f=>{const h=f.anchor?.host;return f.shape==='area'&&f.glow_part&&h?.kind===host.kind&&h.id===host.id&&(h.building||null)===(host.building||null);}).map(f=>({part:f.glow_part,emitter:f.id}));
 assert.deepEqual(hostedGlowParts(indexPlan,host,index),expected);
}
Object.defineProperty(indexPlan,'light_fixtures',{get(){throw Error('indexed lookup rescanned the plan');}});
assert.deepEqual(hostedGlowParts(indexPlan,{kind:'item',id:'tv',building:'b'},index),[{part:'screen',emitter:'a'},{part:'body',emitter:'b'}]);
for(const kind of ['item','furniture']) {
 const host={kind,id:'host',...(kind==='item'?{building:'b'}:{})};
 const p={light_fixtures:{'light.tv':[{id:'hosted',shape:'area',glow_part:'screen',anchor:{host}}]}};
 const copy=source.clone(true),dark=source.clone(true);
 applyObjectMaterials(copy,{id:'host',own_glow:hostedGlowParts(p,host)});
 applyObjectMaterials(dark,{id:'other'});
 assert.equal(copy.children[0].material.userData.fixtureModelGlow,'hosted');
 assert.equal(copy.children[0].material.customProgramCacheKey(),'surface|ownGlow');
 assert.equal(dark.children[0].material,base);assert.equal(copy.children[1].material,base);
 reapplyObjectMaterials(copy);assert.equal(copy.children[0].castShadow,false);
}
const {mountModes}=await import(file('static/twin/live/modes.js'));
const states={'light.tv':{state:'on',attributes:{brightness:255,rgb_color:[255,255,255]}}};
const host=document.createElement('main'),canvas=document.createElement('canvas');host.append(canvas);document.body.append(host);
const view={scene,plan,tier:'high',groups:{levels:{}},renderer3:{domElement:canvas},camera:new THREE.PerspectiveCamera(),controls:{target:new THREE.Vector3()},emitterGain:2,render(){}};
scene.add(built.group);const subscribers=new Set();
const live={layout:()=>({...plan,markers:[],rooms:[],devices:[]}),peek:()=>states,stale:()=>false,rooms:()=>[],subscribe:fn=>{subscribers.add(fn);return ()=>subscribers.delete(fn);},looks:()=>({})};
const modes=mountModes(view,live);modes.setMode('lights');
for(const [state,brightness,rgb,expected] of [['on',255,[255,255,255],1],['off',255,[255,255,255],0],['on',0,[255,255,255],0],['on',76.5,[255,255,255],.3],['on',255,[20,60,255],1]]) {
 states['light.tv']={state,attributes:{brightness,rgb_color:rgb}};modes.update();
 const lit=glows.find(g=>g.userData.fixtureModelGlow==='tv#screen'),dark=glows.find(g=>g.userData.fixtureModelGlow==='dark#screen');
 near(lit.emissiveIntensity,expected);near(dark.emissiveIntensity,0);near(glows.find(g=>g.userData.fixtureModelGlow==='off#screen').emissiveIntensity,0);
 const colour=new THREE.Color().setRGB(...rgb.map(v=>v/255),THREE.SRGBColorSpace);
 lit.emissive.toArray().forEach((v,i)=>near(v,colour.toArray()[i]));assert.equal(lit.map,base.map);assert.equal(lit.emissiveMap,null);
}
const replacement=source.clone(true);
applyObjectMaterials(replacement,{id:'host',own_glow:[{part:'screen',emitter:'tv#screen'}]});scene.add(replacement);
host.dispatchEvent(new Event('twinyardrebuilt'));
near(replacement.children[0].material.emissiveIntensity,1);
// Bake patch retains the own-image hook, and the live owner still drives it.
const {patchModelLighting}=await import(file('static/twin/bake/model_light_material.js'));
const lit=glows.find(g=>g.userData.fixtureModelGlow==='tv#screen');
patchModelLighting(lit,{});assert.ok(lit.customProgramCacheKey().includes('surface|ownGlow'));
const shader={uniforms:{},vertexShader:'#include <project_vertex>',fragmentShader:'#include <emissivemap_fragment>\\n#include <lights_fragment_end>'};
lit.onBeforeCompile(shader,{});assert.ok(shader.fragmentShader.includes('totalEmissiveRadiance *= diffuseColor.rgb;'));
modes.stop();assert.equal(lit.emissiveIntensity,0);
assert.equal(domErrors.length,0,domErrors.join('\\n'));
console.log('ok live_on_off_dim_colour_and_bake_hook');

'''
if __name__ == '__main__':
    sys.exit(run(DRIVER, prefix='twin_own_glow_'))
