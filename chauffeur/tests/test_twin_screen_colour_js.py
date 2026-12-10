"""Screen hue reaches real lights, live bake tints and previews without tinting the image."""
import sys
from twin_live_node_rig import run

DRIVER = r'''
const {screenColour}=await import(file('static/twin/own_glow.js'));
const {emission,resolveEmitters,emitterSignature}=await import(file('static/twin/live/emitters.js'));
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
let draws=0,canvases=0;
class Canvas {
 constructor(w,h){this.width=w;this.height=h;canvases++;}
 getContext(kind,options){assert.equal(kind,'2d');assert.equal(options?.willReadFrequently,true);const canvas=this;return {
  drawImage(image,...rect){draws++;assert.deepEqual(rect.slice(-4),[0,0,32,32]);assert.equal(this.imageSmoothingQuality,'high');if(image.drawFails)throw new DOMException('unreadable','SecurityError');this.image=image;this.rect=rect;if(image.tainted)canvas.tainted=true;},
  getImageData(x,y,w,h){assert.deepEqual([x,y,w,h],[0,0,32,32]);if(canvas.tainted)throw new DOMException('tainted','SecurityError');
   const [sx,sy,sw,sh]=this.rect;
   return {data:Uint8ClampedArray.from(Array.from({length:1024},(_,i)=>{
    const px=Math.min(this.image.width-1,Math.floor(sx+(i%32+.5)*sw/32)),py=Math.min(this.image.height-1,Math.floor(sy+(Math.floor(i/32)+.5)*sh/32));
    return Array.from(this.image.pixels.slice(4*(py*this.image.width+px),4*(py*this.image.width+px)+4));}).flat())};}
 };}
}
globalThis.OffscreenCanvas=Canvas;
class Bitmap {constructor(source){Object.assign(this,{width:source.width,height:source.height,pixels:source.data});}}
globalThis.ImageBitmap=Bitmap;
const image=(red=32,green=32)=>({width:8,height:8,data:new Uint8ClampedArray(Array.from({length:64},(_,i)=>
 i<red?[255,0,0,255]:i<red+green?[0,255,0,255]:[0,0,255,255]).flat())});
const material=new THREE.MeshStandardMaterial({map:new THREE.Texture(image())});
assert.equal(typeof screenColour,'function');
assert.deepEqual(screenColour(material),[255,255,0]);assert.equal(draws,0,'data is read directly');
material.map.image.data.fill(0);
assert.deepEqual(screenColour(material.clone()),[255,255,0],'clones share cached data mean');assert.equal(draws,0);
const encode=c=>c<=.0031308?12.92*c:1.055*c**(1/2.4)-.055;
material.map=new THREE.Texture(image(32,8));
assert.deepEqual(screenColour(material),[255,Math.round(255*encode(1/4)),Math.round(255*encode(3/4))]);
material.map=new THREE.Texture({width:1,height:1,data:new Float32Array([.25,.0625,.1875,1])});
assert.deepEqual(screenColour(material),[255,Math.round(255*encode(1/4)),Math.round(255*encode(3/4))],'float data is linear');
material.map=new THREE.Texture(image(0,0));material.color.set('#111111');
assert.deepEqual(screenColour(material),[0,0,255]);
material.color.set('#4080ff');material.map=new THREE.Texture({width:1,height:1,data:new Uint8Array([255,255,255,255])});
assert.deepEqual(screenColour(material),[64,128,255],'map multiplied by linear material colour');
const differentlyTinted=material.clone();differentlyTinted.color.set('#ff8040');
assert.deepEqual(screenColour(differentlyTinted),[255,128,64],'cached image mean is independent of material tint');
const fallback=material.clone();fallback.map=null;
screenColour(fallback).forEach((v,i)=>near(v,[64,128,255][i]));
for(const colour of ['#111111','#110822','#000000']){
 fallback.color.set(colour);const channels=[fallback.color.r,fallback.color.g,fallback.color.b],peak=Math.max(...channels);
 assert.deepEqual(screenColour(fallback),peak<1e-4?[255,255,255]:channels.map(v=>Math.round(255*encode(v/peak))));
 assert.equal(Math.max(...screenColour(fallback)),255);
}
fallback.color.setRGB(.00001,.00002,.00003);assert.deepEqual(screenColour(fallback),[255,255,255],'near black has no hue');
material.color.set('#110822');fallback.color.copy(material.color);
const loading=new Bitmap(image());loading.complete=false;loading.naturalWidth=0;material.map=new THREE.Texture(loading);
const before=draws;assert.deepEqual(screenColour(material),screenColour(fallback));assert.equal(draws,before);
loading.complete=true;assert.deepEqual(screenColour(material),screenColour(fallback));assert.equal(draws,before,'zero size stays uncached');
// The DOM fallback is also a drawable canvas and is reused after OffscreenCanvas returns.
const create=document.createElement.bind(document);let domCanvases=0;
document.createElement=tag=>{if(tag==='canvas'){domCanvases++;return new Canvas(32,32);}return create(tag);};
delete globalThis.OffscreenCanvas;
material.color.set('white');loading.naturalWidth=8;assert.deepEqual(screenColour(material),[255,255,0]);assert.equal(draws,before+1);assert.equal(domCanvases,1);
document.createElement=create;globalThis.OffscreenCanvas=Canvas;
for(const bad of [{width:4,height:4},Object.assign(new Bitmap(image()),{tainted:true}),Object.assign(new Bitmap(image()),{drawFails:true})]){
 material.color.set('#110822');material.map=new THREE.Texture(bad);
 assert.deepEqual(screenColour(material),screenColour(fallback));const n=draws,c=canvases;
 assert.deepEqual(screenColour(material),screenColour(fallback));assert.equal(draws,n,'unreadable is cached');assert.equal(canvases,c);
}
material.color.set('white');material.map=new THREE.Texture(new Bitmap(image()));assert.deepEqual(screenColour(material),[255,255,0],'a clean image after a tainted one still samples');
const lazy=canvases;material.map=new THREE.Texture(new Bitmap(image(16,16)));assert.deepEqual(screenColour(material),[188,188,255]);
assert.equal(canvases,lazy,'one reusable lazy canvas');
const uv=(u0=0,u1=1,v0=0,v1=1)=>new THREE.BufferGeometry().setAttribute('uv',new THREE.Float32BufferAttribute([u0,v0,u1,v0,u1,v1,u0,v1],2));
const atlas={width:2,height:1,data:new Uint8Array([255,0,0,255,0,0,255,255])};
for(const source of [atlas,new Bitmap(atlas)]){
 material.map=new THREE.Texture(source);material.map.flipY=false;
 assert.deepEqual(screenColour(material,uv(.5,1)),[0,0,255],'right atlas region');
 const n=draws;assert.deepEqual(screenColour(material,uv(.5,1)),[0,0,255]);assert.equal(draws,n,'UV region read is cached');
 assert.deepEqual(screenColour(material,uv()),[255,0,255],'image + rect cache');
 assert.deepEqual(screenColour(material,[uv(0,.5),uv(.5,1)]),[255,0,255],'shared mesh UV union');
 material.map.offset.set(.5,0);material.map.repeat.set(.5,1);
 assert.deepEqual(screenColour(material,uv()),[0,0,255],'texture matrix applied');
 material.map.offset.set(0,0);material.map.repeat.set(1,1);
 for(const geometry of [uv(-.5,1),uv(.5,.5),uv(.5,.6)])assert.deepEqual(screenColour(material,geometry),[255,0,255],'invalid or sub-texel rect uses whole image');
 assert.deepEqual(screenColour(material,uv(.5-1e-7,1+1e-7)),[0,0,255],'atlas-edge UVs within half a texel clamp');
 const second=uv(0,1);second.setAttribute('uv1',uv(.5,1).getAttribute('uv'));material.map.channel=1;
 assert.deepEqual(screenColour(material,second),[0,0,255],'map.channel picks the UV set');material.map.channel=0;
 material.map.matrixAutoUpdate=false;material.map.matrix.set(1,0,.5,0,1,0,0,0,1);
 assert.deepEqual(screenColour(material,uv(0,.5)),[0,0,255],'manual texture matrix');
}
material.map=new THREE.Texture({width:1,height:2,data:atlas.data});
assert.deepEqual(screenColour(material,uv(0,1,0,.5)),[0,0,255],'flipY after matrix');
material.map.flipY=false;assert.deepEqual(screenColour(material,uv(0,1,0,.5)),[255,0,0]);
console.log('ok_linear_mean_normalisation_data_drawable_cache_tint_and_uv_regions');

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

// Both sinks bind mesh geometry, union shared materials, and replace bindings on rebuild.
for(const sink of ['live','preview']){
 const mat=new THREE.MeshStandardMaterial({map:new THREE.Texture(atlas)});
 mat.map.flipY=false;mat.userData={ownGlow:true,fixtureModelGlow:'tv#screen'};
 const a=new THREE.Mesh(uv(.5,1),mat),b=new THREE.Mesh(uv(.5,1),mat),group=new THREE.Group();group.add(a,b);scene.add(group);
 built.group.removeFromParent();
 const api=sink==='live'?mountModes(view,live):mountLightPreview(view,{getPlan:()=>plan,getLayout:()=>plan});
 if(sink==='live'){api.setMode('lights');api.update();}else api.set('tv#screen',true);
 const colour=rgb=>assert.ok(active().color.equals(new THREE.Color().setRGB(...rgb.map(v=>v/255),THREE.SRGBColorSpace)),sink+' sampled mesh geometry');
 colour([0,0,255]);b.geometry=uv(0,.5);scene.dispatchEvent({type:'twinfixturemodelsrebuilt'});colour([255,0,255]);
 api.stop();group.removeFromParent();
}
console.log('ok_live_and_preview_shared_geometry_binding_and_rebuild');
'''

if __name__ == '__main__':
    sys.exit(run(DRIVER, prefix='twin_screen_colour_'))
