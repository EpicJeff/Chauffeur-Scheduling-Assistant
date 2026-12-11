"""Production frame path: fire selection stays cached; light and ember pulses animate."""
import sys
import twin_live_node_rig as rig

HOOKS = r"""
// Observe private cache state and rig updates without adding production test APIs.
globalThis.rigUpdates=0;
globalThis.rigScales=0;
registerHooks({load(url,ctx,next){
 const out=next(url,ctx);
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
mode.stop();assert.equal(material.emissiveIntensity,0);
// Imported/object-only fires have no derived emitter; their shader id still owns phase.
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
console.log('PASS: 60 real/baked frames, stable selection, independent phases, off/stale/mode gates, shared ember draw and pulse, Low steady and Medium flickering lights');
"""

if __name__ == '__main__':
    rig.PRELUDE = rig.PRELUDE.replace('const THREE =', HOOKS + '\nconst THREE =', 1)
    sys.exit(rig.run(DRIVER))
