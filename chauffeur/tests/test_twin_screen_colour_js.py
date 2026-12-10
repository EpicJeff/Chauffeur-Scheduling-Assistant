"""Screen hue reaches real lights, live bake tints and previews without tinting the image."""
import sys
from twin_live_node_rig import run

DRIVER = r'''
const {screenColour}=await import(file('static/twin/own_glow.js'));
const {emission,resolveEmitters,emitterSignature}=await import(file('static/twin/live/emitters.js'));
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
let draws=0;
class Canvas {
 constructor(w,h){this.width=w;this.height=h;}
 getContext(kind){assert.equal(kind,'2d');return {
  drawImage(image,x,y,w,h){draws++;assert.deepEqual([x,y,w,h],[0,0,8,8]);if(image.tainted)throw Error('tainted');this.image=image;},
  getImageData(){return {data:this.image.data};}
 };}
}
globalThis.OffscreenCanvas=Canvas;
const image=(red=32,green=32)=>({width:8,height:8,data:new Uint8ClampedArray(Array.from({length:64},(_,i)=>
 i<red?[255,0,0,255]:i<red+green?[0,255,0,255]:[0,0,255,255]).flat())});
const material=new THREE.MeshStandardMaterial({color:'#4080ff',map:new THREE.Texture(image())});
assert.equal(typeof screenColour,'function');
assert.deepEqual(screenColour(material),[255,255,0]);assert.equal(draws,1);
assert.deepEqual(screenColour(material),[255,255,0]);assert.equal(draws,1,'cached per image');
assert.deepEqual(screenColour(material.clone()),[255,255,0]);assert.equal(draws,1,'clones share image cache');
const encode=c=>c<=.0031308?12.92*c:1.055*c**(1/2.4)-.055;
material.map=new THREE.Texture(image(32,8));
assert.deepEqual(screenColour(material),[255,Math.round(255*encode(1/8)/encode(1/2)),Math.round(255*encode(3/8)/encode(1/2))]);
const fallback=material.clone();fallback.map=null;
screenColour(fallback).forEach((v,i)=>near(v,[64,128,255][i]));
const loading=image();loading.complete=false;loading.naturalWidth=0;material.map=new THREE.Texture(loading);
const before=draws;assert.deepEqual(screenColour(material),screenColour(fallback));assert.equal(draws,before);
loading.complete=true;loading.naturalWidth=8;assert.deepEqual(screenColour(material),[255,255,0]);assert.equal(draws,before+1);
const tainted=image();tainted.tainted=true;material.map=new THREE.Texture(tainted);
assert.deepEqual(screenColour(material),screenColour(fallback));tainted.tainted=false;
assert.deepEqual(screenColour(material),[255,255,0],'failed reads are retried');
delete globalThis.OffscreenCanvas;
const create=document.createElement.bind(document);let domCanvases=0;
document.createElement=tag=>{if(tag==='canvas'){domCanvases++;return new Canvas(8,8);}return create(tag);};
material.map=new THREE.Texture(image());assert.deepEqual(screenColour(material),[255,255,0]);assert.equal(domCanvases,1);
document.createElement=create;globalThis.OffscreenCanvas=Canvas;
console.log('ok linear_srgb_mean_normalisation_cache_fallback_and_retry');

for(const attributes of [{rgb_color:[20,60,255]},{hs_color:[120,100]},{xy_color:[.3,.4]},{color_temp_kelvin:3000},{color_temp:300}])
 assert.equal(emission({state:'on',attributes},'light').explicitColour,true);
assert.equal(emission({state:'playing'},'media_player').explicitColour,false);
assert.equal(emission({state:'on'},'switch').explicitColour,false);
assert.equal(emission({state:'on',attributes:{rgb_color:['bad']}},'light').explicitColour,false);

const {buildFixtureModels}=await import(file('static/twin/fixture_models.js'));
const {mountModes}=await import(file('static/twin/live/modes.js'));
const {mountLightPreview}=await import(file('static/twin/editor/light_preview.js'));
const {bakeLights}=await import(file('static/twin/bake/runtime.js'));
const {cheapSignatures}=await import(file('static/twin/bake/freshness.js'));
const {keyInputs}=await import(file('static/twin/bake/key_inputs.js'));
const source=new THREE.Group();
const screen=new THREE.MeshStandardMaterial({map:new THREE.Texture(image())});
const mesh=new THREE.Mesh(new THREE.BoxGeometry(),screen);mesh.userData.partKey='screen';source.add(mesh);
const fixture={id:'tv',shape:'model',model:'synthetic-tv',ref:'absolute',at:[0,0,3],model_frame:{anchors:[
 {id:'screen',kind:'light',shape:'area',at:[0,0,0],dir:[0,0,-1],size:[1,.5],glow_part:'screen'}]}};
const plan={buildings:[],site:{},light_fixtures:{'media_player.tv':[fixture]}};
const built=buildFixtureModels(plan,{},'high',{load:async()=>source});await built.ready;
const scene=new THREE.Scene();scene.add(built.group);
const canvas=document.createElement('canvas'),host=document.createElement('main');host.append(canvas);document.body.append(host);
const tints=[];let fresh=[];
const view={scene,plan,tier:'high',groups:{levels:{}},frameSteps:new Set(),renderer3:{domElement:canvas},camera:new THREE.PerspectiveCamera(),
 controls:{target:new THREE.Vector3()},emitterGain:2,render(){},bake:{fresh:()=>fresh,light:(...args)=>tints.push(args)}};
let states={'media_player.tv':{state:'playing',attributes:{}}};
const layout={...plan,markers:[],rooms:[],devices:[]};
const live={layout:()=>layout,peek:()=>states,stale:()=>false,rooms:()=>[],subscribe:()=>()=>{},looks:()=>({})};
const signature=()=>emitterSignature(resolveEmitters(layout,states,plan));const initialKey=signature();
const bakeIdentity=()=>JSON.stringify([keyInputs(view),cheapSignatures(bakeLights(layout,scene,plan))]);
const initialBakeIdentity=bakeIdentity();
const modes=mountModes(view,live);modes.setMode('lights');modes.update();
let own;scene.traverse(o=>{if(!own&&o.isMesh&&o.material.userData.ownGlow)own=o.material;});assert.ok(own);
const active=()=>scene.children.find(o=>o.isRectAreaLight&&o.intensity>0);
const check=(rgb,intensity)=>{
 assert.deepEqual(modes.lights()[0].rgb,rgb);
 if(fresh.length){const tint=tints.at(-1);assert.deepEqual(tint,['media_player.tv',rgb,intensity]);}
 if(!fresh.length)assert.ok(active().color.equals(new THREE.Color().setRGB(...rgb.map(v=>v/255),THREE.SRGBColorSpace)));
};
check([255,255,0],.3);assert.ok(own.emissive.equals(new THREE.Color('white')));near(own.emissiveIntensity,.3);
fresh=['media_player.tv'];modes.update();check([255,255,0],.3);
own.map=new THREE.Texture(image(32,8));modes.update();check(screenColour(own),.3);
assert.equal(signature(),initialKey,'image hue is a live tint, not transport or bake identity');
assert.equal(bakeIdentity(),initialBakeIdentity,'actual bake inputs and freshness signatures are unchanged');
modes.stop();

// Use the same built screen with a colour light, then a switch; the entity colour wins.
delete plan.light_fixtures['media_player.tv'];plan.light_fixtures['light.tv']=[fixture];
states={'light.tv':{state:'on',attributes:{brightness:255,rgb_color:[20,60,255]}}};fresh=[];
const coloured=mountModes(view,live);coloured.setMode('lights');coloured.update();
assert.deepEqual(coloured.lights()[0].rgb,[20,60,255]);
const blue=new THREE.Color().setRGB(20/255,60/255,1,THREE.SRGBColorSpace);
assert.ok(active().color.equals(blue));assert.ok(own.emissive.equals(blue));assert.equal(own.emissiveIntensity,1);
fresh=['light.tv'];coloured.update();assert.deepEqual(tints.at(-1),['light.tv',[20,60,255],1]);
coloured.stop();
delete plan.light_fixtures['light.tv'];plan.light_fixtures['switch.tv']=[fixture];states={'switch.tv':{state:'on'}};fresh=[];
const switched=mountModes(view,live);switched.setMode('lights');switched.update();
assert.deepEqual(switched.lights()[0].rgb,screenColour(own));assert.ok(own.emissive.equals(new THREE.Color('white')));switched.stop();
// No glow part retains the resolver's default colour even when a tagged material exists.
plan.light_fixtures['switch.tv']=[{id:'tv#screen',shape:'area',ref:'absolute',at:[0,0,3],size_ft:[2,1]}];
const plain=mountModes(view,live);plain.setMode('lights');plain.update();
assert.deepEqual(plain.lights()[0].rgb,emission(states['switch.tv'],'switch').rgb);plain.stop();
console.log('ok_live_pool_bake_tint_explicit_colour_own_emission_and_transport_identity');

// Placed area fixture uses the very same binding as a model anchor in editor preview.
plan.light_fixtures['switch.tv'][0].glow_part='screen';
const preview=mountLightPreview(view,{getPlan:()=>plan,getLayout:()=>plan});preview.set('tv#screen',true);
assert.ok(active().color.equals(new THREE.Color().setRGB(...screenColour(own).map(v=>v/255),THREE.SRGBColorSpace)));
assert.ok(own.emissive.equals(new THREE.Color('white')));assert.equal(own.emissiveIntensity,1);
// Texture load/rebuild must refresh even with a stationary camera and unchanged plan.
const late=image();late.complete=false;late.naturalWidth=0;own.map=new THREE.Texture(late);
scene.dispatchEvent({type:'twinfixturemodelsrebuilt'});late.complete=true;late.naturalWidth=8;
for(const step of view.frameSteps)step();
assert.ok(active().color.equals(new THREE.Color().setRGB(1,1,0,THREE.SRGBColorSpace)));
preview.stop();assert.equal(domErrors.length,0,domErrors.join('\n'));
console.log('ok_editor_screen_colour_and_late_texture');
'''

if __name__ == '__main__':
    sys.exit(run(DRIVER, prefix='twin_screen_colour_'))
