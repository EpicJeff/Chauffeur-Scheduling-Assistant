"""Production frame path: fire selection stays cached; light and ember pulses animate."""
import sys
import json
import twin_live_node_rig as rig

HOOKS = r"""
// Observe private cache state and rig updates without adding production test APIs.
globalThis.rigUpdates=0;
globalThis.rigScales=0;
globalThis.fillWrites=0;
registerHooks({resolve(spec,ctx,next){
 if(spec==='@dgreenheck/ez-tree')return {url:'data:text/javascript,export class Tree {}',shortCircuit:true};
 return next(spec,ctx);
}});
registerHooks({load(url,ctx,next){
 const out=next(url,ctx);
 if(url.endsWith('/bake/model_lighting.js'))return {...out,source:String(out.source).replace(
  'function writeFills() {','function writeFills() { globalThis.fillWrites++;')};
 if(url.endsWith('/live/modes.js')) return {...out,source:String(out.source).replace(
  'draw, update, warm,','__selection:()=>[lastKey,revision,effectLampKey], draw, update, warm,')};
 if(url.endsWith('/live/real_lights.js')) return {...out,source:String(out.source).replace(
  'const baked = new Set(fresh);','globalThis.rigUpdates++; const baked = new Set(fresh);').replace(
  'scale(device, factor) {','scale(device, factor) { globalThis.rigScales++;')};
 return out;
}});
"""

DRIVER = r"""
const {mountModes}=await import(file('static/twin/live/modes.js'));
const {buildFirePit,fireFlameMaterial}=await import(file('static/twin/fire_pits.js'));
const {mergeStatic}=await import(file('static/twin/twin_generator.js'));
const flicker=await import(file('static/twin/effects/fire_flicker.js'));
const {resolveEmitters,fireEffectEmitters}=await import(file('static/twin/live/emitters.js'));
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-7,`${a} != ${b}`);
let seconds=10;
Object.defineProperty(globalThis,'performance',{value:{now:()=>seconds*1000},configurable:true});
const pits=[{id:'a',at:[0,0],radius:2,fuel:'wood',entity:'switch.a'},
 {id:'b',at:[8,0],radius:2,fuel:'wood',entity:'switch.b'}];
const scene=new THREE.Scene(),cache=new Map();
const plain=(name,color,extra={})=>{
 if(!cache.has(name))cache.set(name,extra.fireShader?fireFlameMaterial():new THREE.MeshStandardMaterial({name,color,...extra}));
 return cache.get(name);
};
for(const pit of pits)buildFirePit(scene,pit,0,{id:'fire_pit:'+pit.id,plain,mat:()=>new THREE.MeshStandardMaterial()});
mergeStatic(scene);
const embers=scene.children.filter(m=>m.material?.name==='fire embers');
assert.equal(embers.length,1,'all pits keep the one shared ember draw after batching');
for(const name of ['fire logs','fire log ends'])
 assert.equal(scene.children.filter(m=>m.material?.name===name).length,1,'log tint adds no draw');
assert.ok(embers[0].geometry.attributes.emberData,'batching preserves ember phases and switch slots');
const states=Object.fromEntries(pits.map(p=>[p.entity,{state:'on',attributes:{}}]));
let stale=false,fresh=[],calls=[];
const effectFixture={id:'porch-fire',type:'fire',at:[16,0,0],ref:'absolute',entity:'switch.effect'};
states['switch.effect']={state:'on',attributes:{}};
const effectTime={value:2.25};
const view={tier:'high',scene,plan:{buildings:[],site:{fire_pit:pits},effect_fixtures:[effectFixture]},
 effects:{fixtures:[{fixture:effectFixture,active:true,opacity:1,t:1,size:1,group:{children:[{material:{uniforms:{time:effectTime}}}]}}]},
 renderer3:{domElement:document.createElement('canvas')},camera:new THREE.PerspectiveCamera(),
 groups:{levels:{}},controls:{target:new THREE.Vector3()},setLiveLamps(){},
 bake:{fresh:()=>fresh,light:(id,rgb,intensity,options)=>calls.push({id,rgb,intensity,options}),
  run(){throw Error('no bake');},rebake(){throw Error('no rebake');}}};
const live={layout:()=>({rooms:[],devices:[],markers:[]}),peek:()=>states,stale:()=>stale,
 subscribe:()=>()=>{},looks:()=>({})};
const mode=mountModes(view,live);mode.setMode('lights');
const selection=()=>JSON.stringify(mode.__selection());
const lightAt=x=>scene.children.find(m=>m.isPointLight&&Math.abs(m.position.x-x*.3048)<1e-6&&m.intensity>0);
const lamps=()=>mode.lights();
const a=lightAt(0),b=lightAt(8);assert.ok(a&&b);
const resolved=resolveEmitters(live.layout(),states,view.plan);
const steadyA=resolved.find(e=>e.fixture_id==='fixture:fire_pit:a').cd;
const steadyB=resolved.find(e=>e.fixture_id==='fixture:fire_pit:b').cd;
const effect=lightAt(16),effectSteady=fireEffectEmitters(view.plan,states,false,view.effects.fixtures)[0].cd;
assert.ok(effect);
const initial=selection(),updates=rigUpdates,properties=JSON.stringify(lamps()),values=[];
for(let i=0;i<60;i++){
 seconds=10+i/60;mode.draw();values.push(a.intensity);
 close(a.intensity,steadyA*flicker.fireFlicker(seconds,flicker.firePhase('fire_pit:a')));
 close(b.intensity,steadyB*flicker.fireFlicker(seconds,flicker.firePhase('fire_pit:b')));
 close(effect.intensity,effectSteady*flicker.fireFlicker(effectTime.value,flicker.firePhase(effectFixture.id)));
 assert.ok(a.intensity>=steadyA*.75&&a.intensity<=steadyA*1.1);
 assert.equal(selection(),initial);assert.equal(rigUpdates,updates);assert.equal(JSON.stringify(lamps()),properties);
}
assert.ok(Math.max(...values)-Math.min(...values)>.01);
assert.notEqual(a.intensity/steadyA,b.intensity/steadyB);
effectTime.value=0;mode.draw();
close(effect.intensity,effectSteady*flicker.fireFlicker(0,flicker.firePhase(effectFixture.id)));
effectTime.value=2.25;
// Freshness changes are accompanied by the existing live refresh, as in runtime.js.
fresh=['switch.a','switch.b'];mode.update();calls=[];
const bakedSteady=lamps().find(l=>l.fixture_id==='fixture:fire_pit:a').intensity;
const bakedKey=selection(),bakedUpdates=rigUpdates;
for(let i=0;i<60;i++){
 seconds=11+i/60;mode.draw();
 close(calls.at(-2).intensity,bakedSteady*flicker.fireFlicker(seconds,flicker.firePhase('fire_pit:a')));
 assert.equal(selection(),bakedKey);assert.equal(rigUpdates,bakedUpdates);
}
assert.equal(calls.length,120);
// Lost freshness must stop animation writes even before the next live refresh.
fresh=[];calls=[];mode.draw();assert.equal(calls.length,0);
fresh=['switch.a','switch.b'];
for(const stop of [()=>{states['switch.a'].state='off';states['switch.b'].state='off';},()=>{stale=true;},
 ()=>mode.setModes([]),()=>{view.groups.levels['undefined:undefined']={visible:false};}]){
 stale=false;states['switch.a'].state='on';states['switch.b'].state='on';
 mode.setMode('lights');mode.update();
 stop();mode.update();calls=[];seconds+=1;mode.draw();assert.equal(calls.length,0);
 assert.ok(!lightAt(0)&&!lightAt(8));
}
delete view.groups.levels['undefined:undefined'];
stale=true;mode.update();
assert.equal(embers[0].material.emissiveIntensity,0);
stale=false;states['switch.a'].state='on';states['switch.b'].state='off';mode.setMode('lights');
const material=embers[0].material,data=material.userData.fireEmbers;
assert.deepEqual(data.levels.value,[1,0]);
close(data.time.value,seconds);
material.onBeforeRender({toneMappingExposure:1.2});close(material.emissiveIntensity,1.6);
material.onBeforeRender({toneMappingExposure:1});close(material.emissiveIntensity,.9);
const phases=new Set();const attr=embers[0].geometry.attributes.emberData;
for(let i=0;i<attr.count;i++)phases.add(attr.getX(i));assert.equal(phases.size,24);
for(const phase of phases)for(let i=0;i<120;i++){
 const pulse=flicker.fireEmberPulse(i/60,phase);assert.ok(pulse>=.55&&pulse<=1);
}
assert.notEqual(flicker.fireEmberPulse(.7,[...phases][0]),flicker.fireEmberPulse(.7,[...phases][1]));
const shader={uniforms:{},vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader};
material.onBeforeCompile(shader);
assert.ok(shader.vertexShader.includes('emberData'));assert.ok(shader.fragmentShader.includes('fireEmberPulse'));
assert.ok(!shader.fragmentShader.includes('sampler2D ember'));
assert.equal(embers[0].geometry.userData.bakeExcluded,true);
const logs=scene.children.find(m=>m.material?.name==='fire logs');
const logShader={uniforms:{},vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader};
logs.material.onBeforeCompile(logShader);
assert.ok(logShader.vertexShader.includes('mix(.25*smoothstep(.1,.7,normal.y),1.,vEmberPulse)'));
assert.equal(logShader.vertexShader,shader.vertexShader);assert.equal(logShader.fragmentShader,shader.fragmentShader);
assert.equal(logs.material.customProgramCacheKey(),material.customProgramCacheKey());
// Three days of panel uptime retains one bounded clock for all pit shaders and light.
states['switch.b'].state='off';fresh=[];mode.setMode('lights');
seconds=3*24*3600+17.25;mode.draw();
const uniformTime=scene.children.find(m=>m.userData.fireFlame).material.uniforms.time.value;
close(uniformTime,17.25);assert.ok(uniformTime<3600);
for(const m of scene.children.filter(m=>m.userData.fireSmoke))close(m.material.uniforms.time.value,uniformTime);
close(data.time.value,uniformTime);
close(lightAt(0).intensity,steadyA*flicker.fireFlicker(uniformTime,flicker.firePhase('fire_pit:a')));
const {buildEffects}=await import(file('static/twin/effects/index.js'));
const clockEffects=buildEffects(view.plan);
clockEffects.update(states,false,seconds-1);clockEffects.update(states,false,seconds);
view.effects.fixtures=clockEffects.fixtures;mode.update();
const effectUniform=clockEffects.fixtures[0].group.children[0].material.uniforms.time.value;
close(effectUniform,uniformTime);assert.ok(effectUniform<3600);
const clockSteady=fireEffectEmitters(view.plan,states,false,view.effects.fixtures)[0].cd;
close(lightAt(16).intensity,clockSteady*flicker.fireFlicker(effectUniform,flicker.firePhase(effectFixture.id)));
mode.stop();assert.equal(material.emissiveIntensity,0);
// The yard retains plain materials while rebuilding the fire-pit part.
const {buildYard}=await import(file('static/twin/twin_yard.js'));
let previous=null;
const yardPlan={buildings:[],site:{fire_pit:structuredClone(pits)}};
let originalSlots;
for(let rebuild=0;rebuild<3;rebuild++){
 yardPlan.site.fire_pit[0].height_in=17+rebuild;
 yardPlan.site.fire_pit[0].entity=rebuild?'switch.relinked':'switch.a';
 const yard=await buildYard(yardPlan,config.kit,'high',{previous});
 const yardScene=new THREE.Scene();yardScene.add(yard.group);
 const emberMats=[...yard.group.userData.materials.values()].filter(m=>m.userData.fireEmbers);
 assert.equal(emberMats.length,3);
 const slots=emberMats.map(m=>[m.customProgramCacheKey(),m.userData.fireEmbers.levels.value.length]);
 if(originalSlots)assert.deepEqual(slots,originalSlots,'yard rebuild never grows ember slots or changes programs');
 originalSlots=slots;
 states['switch.relinked']={state:'off',attributes:{}};states['switch.b'].state='on';
 const yardMode=mountModes({...view,scene:yardScene,plan:yardPlan,effects:null,bake:null},live);
 yardMode.setMode('lights');
 for(const m of emberMats)assert.deepEqual(m.userData.fireEmbers.levels.value,rebuild?[0,1]:[1,1]);
 states[yardPlan.site.fire_pit[0].entity].state='on';states['switch.b'].state='off';yardMode.update();
 for(const m of emberMats)assert.deepEqual(m.userData.fireEmbers.levels.value,[1,0]);
 yardMode.stop();previous=yard.group;
}
// The old yard stays drawn until adoption: a rebuild keeps each pit's current level.
const keptMats=[...previous.userData.materials.values()].filter(m=>m.userData.fireEmbers);
for(const m of keptMats)m.userData.fireEmbers.levels.value.splice(0,2,1,0);
await buildYard(yardPlan,config.kit,'high',{previous});
for(const m of keptMats){assert.deepEqual(m.userData.fireEmbers.levels.value,[1,0]);assert.equal(m.userData.fireEmbers.carry,undefined);}
// Removing every wood pit leaves one unlit slot, never a zero-length GLSL array.
await buildYard({buildings:[],site:{fire_pit:[]}},config.kit,'high',{previous});
for(const m of keptMats){
 assert.deepEqual([m.userData.fireEmbers.entities,m.userData.fireEmbers.levels.value],[[null],[0]]);
 assert.equal(m.customProgramCacheKey(),'fire-embers-v2:1');
}
states['switch.a'].state='on';states['switch.b'].state='on';
// Three fresh fires share one model-fill flush at the end of the frame.
const {mountModelLighting}=await import(file('static/twin/bake/model_lighting.js'));
const {gridLayout}=await import(file('static/twin/bake/grid_layout.js'));
const {encodeGridChunk}=await import(file('static/twin/bake/grid_chunk.js'));
const {tintSum}=await import(file('static/twin/bake/lightmap_material.js'));
for(const withFill of [true,false]){
 const modelPlan={buildings:[{id:'b',position:[0,0],levels:[{id:'l',elevation:0,ceiling:8}],
  rooms:[{id:'r',level:'l',polygon:[[0,0],[10,0],[10,10],[0,10]]}],walls:[]}],site:{}};
 const modelScene=new THREE.Scene(),brick=new THREE.Mesh(new THREE.BoxGeometry(.3,.3,.3),new THREE.MeshStandardMaterial());
 brick.position.set(.6,.6,-.6);brick.geometry.userData.bakeExcluded=true;brick.userData.pieceId='brick';modelScene.add(brick);
 const grid=gridLayout(modelPlan),ids=['switch.a','switch.b','effect-fire:porch-fire'];
 const bytes=await encodeGridChunk({layoutHash:grid.hash,device:ids[0],emitters:1,
  indices:Uint32Array.from({length:grid.count},(_,i)=>i),values:new Uint8Array(grid.count).fill(254)});
 const entries=Object.fromEntries(ids.map(id=>[id,{...(withFill?{fill:[.2]}:{})}]));
 Object.assign(entries[ids[0]],{grid:'chunk',gridLayout:grid.hash});
 const models=mountModelLighting({scene:modelScene,plan:modelPlan,renderer3:{domElement:{}},render(){}},
  {manifest:{key:'frame',lights:entries},layout:grid,fresh:ids,tints:new Map(),
   lights:[{device:ids[0],absolute:true,at:[5,5,6],range:20}],api:async()=>new Response(bytes)});
 await models.update(ids);assert.ok(models.textures,'exercise actual brick fill writes');
 const frameView={...view,scene:new THREE.Scene(),bake:{fresh:()=>ids,
  light(id,rgb,intensity,options){models.setTint(id,tintSum([{rgb,intensity}],true),options);},
  flushFrame(){models.flushFrame();}}};
 const frameMode=mountModes(frameView,live);frameMode.setMode('lights');fillWrites=0;
 const before=Array.from(models.textures.lamps.image.data);
 seconds+=.1;frameMode.draw();
 assert.equal(fillWrites,withFill?1:0,'one fill pass per frame, zero for fires without fill terms');
 if(withFill)assert.notDeepEqual(Array.from(models.textures.lamps.image.data),before,'deferred fills reach the actual texture');
 models.flushFrame();assert.equal(fillWrites,withFill?1:0,'flushed work never carries into the next frame');
 frameMode.stop();models.stop();
}
// Imported/object-only fires have no derived emitter; their shader id still owns phase.
states['switch.b'].state='off';
const objectScene=new THREE.Scene(),objectCache=new Map();
const objectPlain=(name,color,extra={})=>{
 if(!objectCache.has(name))objectCache.set(name,extra.fireShader?fireFlameMaterial():new THREE.MeshStandardMaterial({name,color,...extra}));
 return objectCache.get(name);
};
buildFirePit(objectScene,{...pits[0],fuel:'gas'},0,{id:'object-only',plain:objectPlain,mat:()=>new THREE.MeshStandardMaterial()});
const objectView={...view,scene:objectScene,effects:null,plan:{buildings:[]},bake:{fresh:()=>[],light(){throw Error('no fresh object bake');}}};
const objectMode=mountModes(objectView,live);objectMode.setMode('lights');
const objectLight=objectScene.children.find(m=>m.isPointLight&&m.intensity>0);
assert.ok(objectLight);
const {CANDELA}=await import(file('static/twin/live/real_lights.js'));
for(let i=0;i<60;i++){
 seconds=20+i/60;objectMode.draw();
 close(objectLight.intensity,.5*CANDELA*flicker.fireFlicker(seconds,flicker.firePhase('object-only')));
}
objectMode.stop();
// Low keeps both pit and effect lights steady, with no animation writes. Exercise
// real lights first, then fresh baked channels, through the actual draw path.
for(const tier of ['low',{id:'low'},'medium']){
 const tierScene=new THREE.Scene(),tierCalls=[];
 let tierFresh=[];
 const tierView={...view,tier,scene:tierScene,
  effects:{fixtures:[{...view.effects.fixtures[0],t:.4,opacity:.5,
   group:{children:[{material:{uniforms:{time:{value:0}}}}]}}]},
  bake:{fresh:()=>tierFresh,light:(id,rgb,intensity,options)=>tierCalls.push({id,rgb,intensity,options})}};
 const tierMode=mountModes(tierView,live);tierMode.setMode('lights');
 const isLow=tier!=='medium';
 const expected=fireEffectEmitters(tierView.plan,states,false,tierView.effects.fixtures)[0].cd;
 const tierLightAt=x=>tierScene.children.find(m=>m.isPointLight&&Math.abs(m.position.x-x*.3048)<1e-6&&m.intensity>0);
 const pitLight=tierLightAt(0),effectLight=tierLightAt(16);
 assert.ok(pitLight&&effectLight,'pit and effect occupy real light slots');
 const scales=rigScales,tierUpdates=rigUpdates;
 for(let i=0;i<60;i++){
  seconds=30+i/60;tierMode.draw();
  close(pitLight.intensity,steadyA*(isLow?1:flicker.fireFlicker(seconds,flicker.firePhase('fire_pit:a'))));
  close(effectLight.intensity,expected*(isLow?1:flicker.fireFlicker(0,flicker.firePhase(effectFixture.id))));
 }
 assert.equal(rigScales-scales,isLow?0:120);
 assert.equal(rigUpdates,tierUpdates,'steady frames retain the selected rig');
 tierFresh=['switch.a','effect-fire:porch-fire'];tierMode.update();
 const tints=new Map(tierCalls.map(row=>[row.id,row.intensity]));
 if(isLow){close(tints.get('switch.a'),.5);close(tints.get('effect-fire:porch-fire'),.15);}
 tierCalls.length=0;
 const bakedScales=rigScales,bakedSelections=rigUpdates;
 for(let i=0;i<60;i++){seconds=31+i/60;tierMode.draw();}
 assert.equal(tierCalls.filter(row=>row.options?.frame).length,isLow?0:120);
 assert.equal(tierCalls.length,isLow?0:120,'Low leaves the selected baked tints untouched');
 assert.equal(rigScales,bakedScales);
 assert.equal(rigUpdates,bakedSelections);
 tierMode.stop();
}
console.log('PASS: 60 real/baked frames, stable selection, independent phases, off/stale/mode gates, shared ember draw and pulse, two yard rebuilds without slot growth or lost levels, one slot with no pits, one/zero model-fill passes, three-day shader/light clock, Low steady and Medium flickering lights');
"""

if __name__ == '__main__':
    rig.PRELUDE = rig.PRELUDE.replace('const THREE =', HOOKS + '\nconst THREE =', 1)
    kit = json.loads((rig.ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    sys.exit(rig.run(DRIVER, {'kit': kit}))
