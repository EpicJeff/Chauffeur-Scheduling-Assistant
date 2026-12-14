"""Audio lifecycle, budget, mix, preferences and mounting through node."""
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node
from twin_sound_fake import FAKE_AUDIO
from test_twin_untouched_house_js import COMMON

DRIVER = PRELUDE + FAKE_AUDIO + r"""
// Test the engine against the contract, independently of placeholder synthesis.
globalThis.voiceRecords=[];
// Observe private listener storage without adding a diagnostics API to production.
registerHooks({load(url,ctx,next){const result=next(url,ctx);if(url===file('static/twin/sound/engine.js'))return {...result,source:String(result.source).replace('return engine;', 'engine.listenerStorage = () => lastListener; engine.occlusionStorage = () => occlusion; return engine;')};return result;}});
registerHooks({resolve(spec,ctx,next){if(spec==='./voices.js'&&ctx.parentURL?.endsWith('/sound/engine.js'))return {url:data(`
 export function createVoice(ctx,type,{seed}){const output=ctx.createGain();output.kind='voice';
 const record={type,seed,params:[],output};globalThis.voiceRecords.push(record);
 return {output,set(params,when){record.params.push({...params,when});},stop(){output.stopped=true;}};}`),shortCircuit:true};return next(spec,ctx);}});
const {createSoundEngine,musicGain,musicCutoff}=await import(file('static/twin/sound/engine.js'));
const P=await import(file('static/twin/sound/prefs.js'));
await test('music reserves one high-tier slot among twenty louder generated voices',async()=>{
 const selected=[],music={select:s=>selected.push(s),createVoice(ctx){return {output:ctx.createGain(),set(){},stop(){}};}};
 const p=plan(20),source={id:'music:test',type:'music',entity_id:'media_player.test',at:[20,0,4],t:1,size_ft:1};
 const e=createSoundEngine({tier:'high',music,getPlan:()=>p});
 try{await e.enable();update(e,{machines:[source]});assert.equal(selected.at(-1)?.id,source.id);
  assert.equal(e.stats().types.music,1);assert.equal(e.stats().types.fountain,11);assert.equal(e.stats().voices,12);
  update(e);assert.equal(e.stats().types.music,0);assert.equal(e.stats().types.fountain,12);
 }finally{e.dispose();}
});
await test('music gain and cutoff implement distance, walls and silence threshold',()=>{
 for(const [ft,walls,want] of [[10,0,1],[30,0,.5],[10,1,10**(-6/20)],[10,2,10**(-12/20)],[10,3,.1],[10,4,0],[400,2,0]])near(musicGain(ft,walls),want);
 for(const [walls,hz] of [[0,20000],[1,4000],[2,2000],[3,1200],[4,1200]])near(musicCutoff(walls),hz);
 assert.ok(Number.isFinite(musicGain(10,.5)),'openings count as half a wall');
});
const testMusic=()=>({selected:[],outputs:[],select(s){this.selected.push(s);},createVoice(ctx){const output=ctx.createGain();this.outputs.push(output);return {output,set(){},stop(){output.stopped=true;}};}});
await test('stationary music schedules pan once across identical frames',async()=>{
 const music=testMusic(),e=createSoundEngine({music,getPlan:()=>plan(0)});
 const source={id:'music:room',type:'music',at:[20,0,4],t:1,size_ft:1};
 try{await e.enable();update(e,{machines:[source]});const pan=music.outputs[0].out[0].out[0].out[0].pan;
  assert.equal(pan.calls.length,1);near(pan.value,1);
  contexts.at(-1).currentTime=.016;update(e,{machines:[source]});assert.equal(pan.calls.length,1,'unchanged pan adds no automation');
 }finally{e.dispose();}
});
await test('moving listener retains the wall fade until its three-second window ends',async()=>{
 const music=testMusic(),p=plan(0),e=createSoundEngine({music,getPlan:()=>p});
 const source={id:'music:room',type:'music',at:[20,0,4],t:1,size_ft:1};
 try{await e.enable();update(e,{machines:[source]});const ctx=contexts.at(-1),filter=music.outputs[0].out[0],gain=filter.out[0];
  p.buildings=[{levels:[{id:'L',elevation:0,ceiling:8}],walls:[{id:'w',level:'L',from:[5,-5],to:[5,5]}]}];p.revision=1;
  ctx.currentTime=1;update(e,{machines:[source]});near(gain.gain.calls.at(-1)[2],1);near(filter.frequency.calls.at(-1)[2],1);
  const calls=gain.gain.calls.length;
  ctx.currentTime=1.016;update(e,{machines:[source],listener:{...listener,position:[-.1*.3048,1.2192,0]}});
  assert.equal(gain.gain.calls.length,calls+1);near(gain.gain.value,15/20.1*10**(-6/20));near(gain.gain.calls.at(-1)[2],1);
  ctx.currentTime=4.016;update(e,{machines:[source],listener:{...listener,position:[-.2*.3048,1.2192,0]}});
  assert.equal(gain.gain.calls.length,calls+2);near(gain.gain.value,15/20.2*10**(-6/20));near(gain.gain.calls.at(-1)[2],.3);
 }finally{e.dispose();}
});
await test('music bypasses master/room/compressor, pans in listener world axes and ignores overview',async()=>{
 const music=testMusic(),p=plan(0),e=createSoundEngine({music,getPlan:()=>p});
 const source={id:'music:room',type:'music',at:[10,0,4],t:1,size_ft:1};
 try{await e.enable();const ctx=contexts.at(-1);update(e,{machines:[source]});
  const filter=music.outputs[0].out[0],gain=filter.out[0],pan=gain.out[0],bus=pan.out[0];
  assert.equal(filter.kind,'biquad');assert.equal(pan.kind,'stereo');assert.deepEqual(bus.out,[ctx.destination]);near(bus.gain.value,1);
  assert.equal(ctx.nodes.filter(n=>n.kind==='panner').length,0);assert.equal(gain.out.length,1);assert.equal(pan.out.length,1);
  near(gain.gain.value,1);near(filter.frequency.value,20000);near(pan.pan.value,1);near(pan.pan.calls.at(-1)[2],.03);
  update(e,{machines:[source],cameraDistanceFt:400,listener:{...listener,forward:[0,0,1]}});near(gain.gain.value,1);near(pan.pan.value,-1);assert.equal(gain.gain.calls.length,1,'turning never changes the gain target');near(ctx.nodes.find(n=>n.kind==='gain').gain.value,.175);
  source.at=[0,0,4];update(e,{machines:[source]});near(pan.pan.value,0);
  source.at=[0,10,4];update(e,{machines:[source],listener:{...listener,forward:[1,0,0]}});near(pan.pan.value,-1);
 }finally{e.dispose();}
});
await test('music wall changes fade over 1s and silent distant rooms keep the same voice',async()=>{
 const music=testMusic(),p=plan(0),e=createSoundEngine({music,getPlan:()=>p});
 const source={id:'music:room',type:'music',at:[10,0,4],t:1,size_ft:1};
 try{await e.enable();update(e,{machines:[source]});const ctx=contexts.at(-1),filter=music.outputs[0].out[0],gain=filter.out[0];
  p.buildings=[{levels:[{id:'L',elevation:0,ceiling:8}],walls:[{id:'w',level:'L',from:[5,-5],to:[5,5]}]}];p.revision=1;
  update(e,{machines:[source]});near(gain.gain.value,10**(-6/20));near(filter.frequency.value,4000);
  near(gain.gain.calls.at(-1)[2],1);near(filter.frequency.calls.at(-1)[2],1);
  ctx.currentTime=3.1;source.at=[30,0,4];update(e,{machines:[source]});near(gain.gain.value,.5*10**(-6/20));near(gain.gain.calls.at(-1)[2],.3);
  p.buildings[0].walls=Array.from({length:4},(_,i)=>({id:'w'+i,level:'L',from:[5+i,-5],to:[5+i,5]}));p.revision=2;source.at=[400,0,4];
  update(e,{machines:[source]});near(gain.gain.value,0);near(filter.frequency.value,1200);near(gain.gain.calls.at(-1)[2],1);
  ctx.currentTime=10;update(e,{machines:[source]});assert.equal(e.stats().types.music,1);assert.equal(music.outputs.length,1);assert.ok(!music.outputs[0].stopped);assert.equal(music.selected.at(-1),source);
 }finally{e.dispose();}
});
await test('music holds a present silent room for four seconds, then permits handover',async()=>{
 const music=testMusic(),e=createSoundEngine({music,getPlan:()=>plan(0)});
 const a={id:'music:a',type:'music',at:[40000,0,4],t:1},b={...a,id:'music:b',at:[0,0,4]};
 try{await e.enable();update(e,{machines:[a]});const ctx=contexts.at(-1);ctx.currentTime=2;update(e,{machines:[a,b]});assert.equal(music.selected.at(-1).id,a.id);
  ctx.currentTime=5;update(e,{machines:[a,b]});assert.equal(music.selected.at(-1).id,b.id);assert.equal(e.stats().types.music,1);
 }finally{e.dispose();}
});
await test('music without StereoPanner connects gain to destination bus directly',async()=>{
 const create=AudioContext.prototype.createStereoPanner;AudioContext.prototype.createStereoPanner=undefined;
 const music=testMusic(),e=createSoundEngine({music,getPlan:()=>plan(0)});
 try{await e.enable();update(e,{machines:[{id:'music:a',type:'music',at:[0,0,4],t:1}]});assert.deepEqual(music.outputs[0].out[0].out[0].out[0].out,[contexts.at(-1).destination]);}
 finally{e.dispose();AudioContext.prototype.createStereoPanner=create;}
});
await test('environment routing, toggle, clamp, indoor duck/filter and rain roof leave devices intact',async()=>{
 const p=plan(0),e=createSoundEngine({getPlan:()=>p});const machines=[{id:'device',type:'fan',at:[0,0,4],t:1},{id:'surface',type:'pool_surface',at:[0,0,0],t:1}];
 const frame={machines,weather:{precip:'rain',rate:1,windMps:10}};
 try{await e.enable();const ctx=contexts.at(-1);update(e,frame);assert.equal(e.stats().voices,1);assert.equal(e.stats().types.fan,1);
  const envFilter=ctx.nodes.find(n=>n.kind==='biquad'),envBus=ctx.nodes.find(n=>n.out.includes(envFilter));near(envBus.gain.value,0);e.setEnvironment(true);near(envBus.gain.value,.5);e.setEnvironment(false);
  const envMaster=envFilter.out[0],master=ctx.nodes[0],compressor=ctx.nodes.find(n=>n.kind==='compressor');
  assert.equal(envFilter.type,'lowpass');assert.notEqual(envMaster,master);assert.deepEqual(envMaster.out,[compressor]);near(envMaster.gain.value,.7);
  e.setEnvVolume(.4);e.setEnvironment(true);update(e,frame);near(envBus.gain.value,.4);near(envFilter.frequency.value,20000);
  for(const type of ['rain','wind','pool_surface']){assert.equal(e.stats().types[type],1);const voice=voiceRecords.filter(v=>v.type===type).at(-1);
   const gain=voice.output.out[0].out[0],dry=type==='pool_surface'?gain.out[0]:gain;assert.ok(dry.out.includes(envBus),type+' env routing');}
  p.buildings=[{levels:[{id:'L',elevation:0,ceiling:8}],rooms:[{level:'L',polygon:[[-2,-2],[2,-2],[2,2],[-2,2]]}]}];p.revision=1;
  update(e,frame);near(envBus.gain.value,.4*10**(-18/20));near(envFilter.frequency.value,700);assert.equal(voiceRecords.filter(v=>v.type==='rain').at(-1).params.at(-1).roof,1);
  const fan=voiceRecords.filter(v=>v.type==='fan').at(-1),send=fan.output.out[0].out[0].out[0].out.find(n=>n.out.some(o=>o.kind==='convolver'));
  for(const level of ['floor','house','building','floor','room',null,undefined]){
   update(e,{...frame,level});const indoor=!['house','building'].includes(level);
   near(envBus.gain.value,.4*(indoor?10**(-18/20):1));near(envFilter.frequency.value,indoor?700:20000);
   assert.equal(voiceRecords.filter(v=>v.type==='rain').at(-1).params.at(-1).roof,indoor?1:0);
   near(send.gain.value,indoor?.12:0);
  }
  update(e,{...frame,level:'house',cameraDistanceFt:400});near(master.gain.value,.7*.25);near(envBus.gain.value*envMaster.gain.value,.7*.4);
  update(e,{...frame,listener:{...listener,position:[10,1.2192,0]}});near(envBus.gain.value,.4);near(envFilter.frequency.value,20000);
  e.setEnvVolume(5);near(envBus.gain.value,1);e.setEnvVolume(-2);near(envBus.gain.value,0);e.setEnvVolume(.4);
  e.setEnvironment(false);near(envBus.gain.value,0);update(e,frame);assert.equal(e.stats().voices,1);assert.equal(e.stats().types.fan,1);
  for(const type of ['rain','wind','pool_surface'])assert.ok(voiceRecords.filter(v=>v.type===type).at(-1).output.stopped);
 }finally{e.dispose();}
});
await test('environment fades off with devices, stays silent through setters, restores on enable and disconnects on dispose',async()=>{
 const e=createSoundEngine({getPlan:()=>plan(0)});
 try{e.setEnvironment(true);e.setEnvVolume(.4);await e.enable();update(e,{cameraDistanceFt:400});
  const ctx=contexts.at(-1),envFilter=ctx.nodes.find(n=>n.kind==='biquad'),envMaster=envFilter.out[0],master=ctx.nodes[0];
  near(envMaster.gain.value,.7);e.disable();near(master.gain.value,0);near(envMaster.gain.value,0);
  assert.deepEqual(envMaster.gain.calls.at(-1),master.gain.calls.at(-1));
  e.setEnvironment(true);e.setEnvVolume(.8);near(envMaster.gain.value,0);
  await e.enable();near(envMaster.gain.value,.7);near(master.gain.value,.7*.25);
  e.dispose();assert.deepEqual(envMaster.out,[]);assert.deepEqual(envFilter.out,[]);
 }finally{e.dispose();}
});
const gestureTypes=['pointerdown','pointerup','touchend','keydown'];
async function soundControl(){
 const {mountSound}=await import(file('static/twin/sound/mount.js'));
 const root=document.createElement('fieldset');root.id='twin-modes';document.body.append(root);
 const added=[],add=document.addEventListener;document.addEventListener=function(type,fn,options){added.push({type,options});return add.call(this,type,fn,options);};
 P.writeSoundPrefs({on:true,envVolume:.4});let mount;
 try{mount=mountSound({plan:plan(1),tier:'low'});}finally{document.addEventListener=add;}
 const listening=type=>(document._listeners[type]||[]).filter(row=>row.fn.name==='firstGesture').length;
 return {mount,added,listening,toggle:root.querySelector('button'),close(){mount.stop();root.remove();}};
}
await test('disabled construction and update allocate no Web Audio or read the plan',()=>{
 const count=contexts.length,e=createSoundEngine({tier:'high',getPlan:()=>{throw Error('disabled plan read');}});
 for(let i=0;i<10;i++)update(e);assert.equal(contexts.length,count);
 const stats=e.stats();assert.deepEqual({...stats,types:undefined},{enabled:false,voices:0,sources:0,mainMs:0,types:undefined});
 assert.ok(Object.values(stats.types).every(n=>n===0));e.dispose();
});
await test('stats reuse their type counts and count selected voices through retirement and disable',async()=>{
 const p=plan(0),e=createSoundEngine({getPlan:()=>p});
 const machines=[{id:'m',type:'mower',at:[0,0,0],t:1},{id:'f',type:'fan',at:[0,0,0],t:1}];
 try{const stats=e.stats(),types=stats.types;await e.enable();update(e,{machines});
  assert.equal(e.stats(),stats);assert.equal(e.stats().types,types);assert.equal(types.mower,1);assert.equal(types.fan,1);
  update(e,{machines:[machines[1]]});assert.equal(e.stats().types.mower,0);assert.equal(types.fan,1);
  e.disable();assert.ok(Object.values(e.stats().types).every(n=>n===0));
 }finally{e.dispose();}
});
await test('panning and plan changes retain every occlusion entry and its coordinate storage',async()=>{
 const p=plan(20),e=createSoundEngine({getPlan:()=>p});
 try{await e.enable();update(e);const cache=e.occlusionStorage(),refs=new Map(cache),positions=new Map([...cache].map(([id,row])=>[id,row.at]));
  const set=cache.set;let inserted=0;cache.set=function(...args){inserted++;return set.apply(this,args);};
  for(let i=0;i<60;i++){
   update(e,{listener:{...listener,position:[i*2*.3048,1.2192,0]}});
   assert.equal(cache.size,20);for(const [id,row] of refs){assert.equal(cache.get(id),row);assert.equal(row.at,positions.get(id));}
  }
  p.revision=1;update(e);assert.equal(inserted,0,'listener/plan invalidation creates no entries');
  for(const [id,row] of refs)assert.equal(cache.get(id),row);
 }finally{e.dispose();}
});
await test('only plan revisions prune occlusion entries older than the previous generation',async()=>{
  const p=plan(0),e=createSoundEngine({getPlan:()=>p});
  const live={id:'live',type:'fan',at:[0,0,4],t:1},gone={...live,id:'gone'},recent={...live,id:'recent'};
  try{await e.enable();update(e,{machines:[live,gone]});
   const cache=e.occlusionStorage(),row=cache.get('live'),at=row.at;
   const set=cache.set;let inserted=0;cache.set=function(...args){inserted++;return set.apply(this,args);};
   const moved={...listener,position:[2*.3048,1.2192,0]};
   update(e,{machines:[live,recent],listener:moved});
   assert.ok(cache.has('gone'),'listener invalidation does not prune');
   inserted=0;p.revision=1;update(e,{machines:[live],listener:moved});
   assert.equal(cache.has('gone'),false,'old absent id is pruned on revision');
   assert.ok(cache.has('recent'),'previous generation is retained');
   assert.equal(cache.get('live'),row);assert.equal(row.at,at);assert.equal(inserted,0);
   p.revision=2;update(e,{machines:[live],listener:moved});
   assert.equal(cache.has('recent'),false);assert.equal(cache.get('live'),row);assert.equal(inserted,0);
  }finally{e.dispose();}
});
await test('retiring HVAC leaves the routing gain to the voice release',async()=>{
 const p=plan(0),e=createSoundEngine({getPlan:()=>p});try{await e.enable();
  update(e,{machines:[{id:'h',type:'hvac',at:[0,0,4],t:1}]});
  const filter=contexts.at(-1).nodes.filter(n=>n.kind==='biquad').at(-1),gain=filter.out[0],calls=gain.gain.calls.length;
  update(e);assert.equal(e.stats().voices,0);assert.equal(gain.gain.calls.length,calls);near(gain.gain.value,.2);
 }finally{e.dispose();}
});
await test('one context, 12/8 budget, distance model and dropped/rejoining voices',async()=>{
 for(const tier of ['high','medium','low']){let p=plan(20);const e=createSoundEngine({tier,getPlan:()=>p});await e.enable();const ctx=contexts.at(-1);update(e);
  const budget=tier==='low'?8:12;assert.equal(e.stats().voices,budget);assert.equal(e.stats().sources,20);
  for(const pan of ctx.nodes.filter(n=>n.kind==='panner')){assert.equal(pan.panningModel,tier==='low'?'equalpower':'HRTF');assert.equal(pan.distanceModel,'inverse');near(pan.refDistance,8*.3048);assert.equal(pan.rolloffFactor,1);}
  const old=ctx.nodes.filter(n=>n.kind==='voice');p=plan(1);update(e);assert.equal(e.stats().voices,1);assert.equal(old.filter(n=>n.stopped).length,budget-1);
  p=plan(20);update(e);assert.equal(e.stats().voices,budget);e.disable();assert.equal(e.stats().voices,0);assert.ok(ctx.nodes.filter(n=>n.kind==='voice').every(n=>n.stopped));
  await e.enable();assert.equal(contexts.at(-1),ctx);near(ctx.nodes.find(n=>n.kind==='gain').gain.value,.7);e.dispose();assert.equal(ctx.closed,1);
 }
});
await test('wall gain and lowpass formula, indoor room send and cached listener motion',async()=>{
 const p=plan(1);p.effect_fixtures[0].at=[8,3,4];p.buildings=[{id:'b',levels:[{id:'L',elevation:0,ceiling:8}],rooms:[{level:'L',polygon:[[0,0],[10,0],[10,10],[0,10]]}],walls:[{id:'w',level:'L',from:[5,0],to:[5,10]}]}];
 const e=createSoundEngine({getPlan:()=>p});await e.enable();const ctx=contexts.at(-1);const l={...listener,position:[2*.3048,4*.3048,-3*.3048]};update(e,{listener:l});
 const filter=ctx.nodes.filter(n=>n.kind==='biquad').at(-1),gain=filter.out[0];near(gain.gain.value,.5*.5);near(filter.frequency.value,20000*Math.pow(600/20000,1/3));
 assert.ok(ctx.nodes.find(n=>n.kind==='convolver').out.length);assert.ok(ctx.nodes.some(n=>n.out.includes(ctx.nodes.find(n=>n.kind==='convolver'))));
 update(e,{listener:l});assert.equal(filter.frequency.calls.length,1,'occlusion cached at rest');
 update(e,{listener:{...l,position:[9*.3048,4*.3048,-3*.3048]}});near(gain.gain.value,.5);near(filter.frequency.value,20000);e.dispose();
});
await test('layout and machine rows reach the shared 12/8 voice budget',async()=>{
 for(const tier of ['high','low']){
  const fan={device_id:'f',entity_id:'fan.f',kind:'fan',at:[0,0,3],yard:true};
  const machines=Array.from({length:14},(_,i)=>({id:'mower:'+i,type:'mower',at:[i,0,0],t:1,size_ft:1,indoor:false}));
  const e=createSoundEngine({tier,getPlan:()=>plan(0)});try{await e.enable();
   update(e,{layout:{devices:[fan],markers:[fan]},states:{'fan.f':{state:'on'}},machines});
   assert.equal(e.stats().sources,15);assert.equal(e.stats().voices,tier==='low'?8:12);
  }finally{e.dispose();}
 }
});
await test('distance ease 150 to 400 ft and gain/filter ramps use .3 seconds',async()=>{
 const e=createSoundEngine({getPlan:()=>plan(1)});await e.enable();const ctx=contexts.at(-1),master=ctx.nodes.find(n=>n.kind==='gain');
 for(const [distance,factor] of [[0,1],[150,1],[275,.625],[400,.25],[900,.25]]){update(e,{cameraDistanceFt:distance});near(master.gain.value,.7*factor);}
 for(const n of ctx.nodes)for(const key of ['frequency','gain'])if(n[key]?.calls)for(const call of n[key].calls)assert.equal(call[2],.3);
 e.dispose();
});
await test('new panner starts at its source; later moves ramp and listener follows in .03 seconds',async()=>{
 const p=plan(1);p.effect_fixtures[0].at=[25,12,6];
 const e=createSoundEngine({getPlan:()=>p});try{await e.enable();const ctx=contexts.at(-1);update(e);
  const pan=ctx.nodes.find(n=>n.kind==='panner');
  for(const [axis,value] of [['X',25*.3048],['Y',6*.3048],['Z',-12*.3048]]){near(pan['position'+axis].value,value);assert.equal(pan['position'+axis].calls.length,0,'no initial sweep');}
  const moved={position:[2,3,4],forward:[1,0,0],up:[0,1,0]};update(e,{listener:moved});
  for(const name of ['position','forward','up'])for(const [i,axis] of ['X','Y','Z'].entries()){
   const call=ctx.listener[name+axis].calls.at(-1);near(call[0],moved[name][i]);assert.equal(call[2],.03);
  }
  p.effect_fixtures[0].at=[30,12,6];p.revision=1;update(e,{listener:moved});near(pan.positionX.value,30*.3048);assert.equal(pan.positionX.calls.at(-1)[2],.3);
 }finally{e.dispose();}
});
await test('environment volume leaves master settled; overview changes device master only',async()=>{
 const e=createSoundEngine({getPlan:()=>plan(0)});try{e.setEnvVolume(0);await e.enable();update(e);
  const master=contexts.at(-1).nodes.find(n=>n.kind==='gain'),count=master.gain.calls.length;
  for(let i=0;i<100;i++)update(e);assert.equal(master.gain.calls.length,count);
  e.setEnvVolume(1);assert.equal(master.gain.calls.length,count);near(master.gain.value,.7);
  update(e,{cameraDistanceFt:400});assert.equal(master.gain.calls.length,count+1);near(master.gain.value,.175);
 }finally{e.dispose();}
});
await test('a reused mutable mower point moves its panner and refreshes walls at a fixed listener',async()=>{
 const p=plan(0);p.buildings=[{levels:[{id:'L',elevation:0,ceiling:8}],walls:[{level:'L',from:[5,-5],to:[5,5]}]}];
 const machine={id:'mower:m',type:'mower',at:[2,0,4],t:1,size_ft:1,indoor:false};
 const e=createSoundEngine({getPlan:()=>p});try{await e.enable();update(e,{machines:[machine]});
  const ctx=contexts.at(-1),pan=ctx.nodes.find(n=>n.kind==='panner'),filter=ctx.nodes.filter(n=>n.kind==='biquad').at(-1);
  near(pan.positionX.value,2*.3048);near(filter.out[0].gain.value,.4);
  machine.at[0]=8;update(e,{machines:[machine]});near(pan.positionX.value,8*.3048);near(filter.out[0].gain.value,.2);
  assert.equal(pan.positionX.calls.at(-1)[2],.3);
  machine.at[0]=2;update(e,{machines:[machine]});near(pan.positionX.value,2*.3048);near(filter.out[0].gain.value,.4);
 }finally{e.dispose();}
});
await test('listener position, forward and up use a .03 second time constant',async()=>{
 const e=createSoundEngine({getPlan:()=>plan(0)});try{await e.enable();update(e);
  for(const name of ['position','forward','up'])for(const axis of ['X','Y','Z'])assert.equal(contexts.at(-1).listener[name+axis].calls.at(-1)[2],.03);
 }finally{e.dispose();}
});
await test('disable keeps dry routing for 1500ms; re-enable releases old rows before fresh voices',async()=>{
 const e=createSoundEngine({getPlan:()=>plan(1)});await e.enable();update(e);const ctx=contexts.at(-1),master=ctx.nodes.find(n=>n.kind==='gain');
 const set=globalThis.setTimeout,clear=globalThis.clearTimeout,pending=new Map();let serial=0;
 globalThis.setTimeout=(fn,ms)=>{const id=++serial;pending.set(id,{fn,ms});return id;};globalThis.clearTimeout=id=>pending.delete(id);
 try{
  const before=ctx.suspended;e.disable();assert.equal(ctx.suspended,before,'fade runs while context is live');near(master.gain.calls.at(-1)[0],0);assert.equal(master.gain.calls.at(-1)[2],.3);
  const routing=ctx.nodes.filter(n=>['panner','biquad'].includes(n.kind)&&n!==ctx.nodes.find(n=>n.kind==='biquad'));
  assert.ok(routing.every(n=>n.out.length>0),'dry routing stays connected for release');
  assert.ok(ctx.nodes.filter(n=>n.kind==='voice').every(n=>n.stopped),'voice stop is delegated to its own contract');
  assert.equal(pending.size,2);assert.ok([...pending.values()].every(t=>t.ms===1500));
  const first=[...pending.values()].at(-1);await e.enable();assert.equal(pending.size,0,'enable cancels suspension and release timers');
  assert.ok(routing.every(n=>n.out.length===0),'old rows cannot reach master on re-enable');
  update(e);assert.equal(e.stats().voices,1);assert.ok(ctx.nodes.filter(n=>n.kind==='voice').some(n=>!n.stopped));
  first.fn();assert.equal(ctx.suspended,before,'stale callback cannot suspend enabled context');
  e.disable();for(const {fn} of [...pending.values()])fn();pending.clear();assert.equal(ctx.suspended,before+1);
  assert.ok(routing.every(n=>n.out.length===0),'release timer disconnects routing');
  await e.enable();e.disable();assert.ok(pending.size);e.dispose();assert.equal(pending.size,0,'dispose clears the timer');
 }finally{e.dispose();globalThis.setTimeout=set;globalThis.clearTimeout=clear;}
});
await test('listener storage retains its three arrays across fixed and moving frames',async()=>{
 const p=plan(0),e=createSoundEngine({getPlan:()=>p});try{await e.enable();update(e);
  const stored=e.listenerStorage(),arrays=[stored.position,stored.forward,stored.up];
  for(let i=0;i<100;i++){update(e);assert.equal(e.listenerStorage(),stored);for(const [j,k] of ['position','forward','up'].entries())assert.equal(e.listenerStorage()[k],arrays[j]);}
  update(e,{listener:{...listener,position:[1,2,3]}});assert.equal(e.listenerStorage().position,arrays[0]);assert.deepEqual(arrays[0],[1,2,3]);
 }finally{e.dispose();}
});
await test('voice budget keeps incumbents within 25 percent but admits a clear challenger',async()=>{
 for(const tier of ['low','high']){const n=tier==='low'?8:12,p=plan(n+1);p.effect_fixtures.forEach((f,i)=>{f.at=[0,0,4];f.strength=i<n-1?1:i===n-1?.5:.49;});
  const e=createSoundEngine({tier,getPlan:()=>p});try{await e.enable();update(e);const ctx=contexts.at(-1),original=ctx.nodes.filter(n=>n.kind==='voice');assert.equal(original.length,n);
   for(let i=1;i<=6;i++){p.effect_fixtures[n].strength=i%2?.55:.49;p.revision=i;update(e,{seconds:i*2});update(e,{seconds:i*2+1});assert.equal(ctx.nodes.filter(n=>n.kind==='voice').length,n,'small changes must not churn nodes');assert.ok(original.every(n=>!n.stopped));}
   p.effect_fixtures[n].strength=.8;p.revision=7;update(e,{seconds:14});update(e,{seconds:16});assert.equal(ctx.nodes.filter(n=>n.kind==='voice').length,n+1);assert.equal(original.filter(n=>n.stopped).length,1);
  }finally{e.dispose();}
 }
});
await test('half openings, multiple walls and three-wall lowpass floor',async()=>{
 const p=plan(1);p.effect_fixtures[0].at=[20,3,4];p.buildings=[{levels:[{id:'L',elevation:0,ceiling:8}],walls:[],openings:[]}];
 const e=createSoundEngine({getPlan:()=>p});await e.enable();const ctx=contexts.at(-1),l={...listener,position:[0,4*.3048,-3*.3048]};
 for(const n of [.5,2,3,5]){const b=p.buildings[0];b.walls=Array.from({length:Math.ceil(n)},(_,i)=>({id:'w'+i,level:'L',from:[2+i,0],to:[2+i,10]}));b.openings=n===.5?[{wall:'w0',at:2,width:2,sill:0,head:7}]:[];p.revision=n;update(e,{listener:l});
  const filter=ctx.nodes.filter(n=>n.kind==='biquad').at(-1);near(filter.out[0].gain.value,.5*.5**n);near(filter.frequency.value,20000*(600/20000)**(Math.min(n,3)/3));
 }e.dispose();
});
await test('hidden suspends, visible resumes only when enabled, rain roof and disposal',async()=>{
 let p=plan(0);p.buildings=[{levels:[{id:'L',elevation:0,ceiling:8}],rooms:[{level:'L',polygon:[[-5,-5],[5,-5],[5,5],[-5,5]]}]}];
 const e=createSoundEngine({getPlan:()=>p});e.setEnvironment(true);await e.enable();const ctx=contexts.at(-1);update(e,{weather:{precip:'rain',rate:1}});assert.equal(e.stats().voices,1);assert.equal(ctx.nodes.filter(n=>n.kind==='panner').length,0);
 assert.equal(voiceRecords.at(-1).params.at(-1).roof,1);
 document.hidden=true;document.dispatchEvent(new Event('visibilitychange'));assert.ok(ctx.suspended>0);const resumed=ctx.resumed;
 document.hidden=false;document.dispatchEvent(new Event('visibilitychange'));assert.equal(ctx.resumed,resumed+1);e.disable();const off=ctx.resumed;document.dispatchEvent(new Event('visibilitychange'));assert.equal(ctx.resumed,off);e.dispose();
});
await test('budget chooses estimated audibility and stops the displaced voice',async()=>{
 const p=plan(13);p.effect_fixtures[0].at=[1000,0,4];p.effect_fixtures[12].strength=.02;
 const e=createSoundEngine({getPlan:()=>p});await e.enable();update(e);const ctx=contexts.at(-1);
 assert.equal(ctx.nodes.filter(n=>n.kind==='panner').some(n=>n.positionX.value>300),false,'far source loses to quieter nearby source');
 update(e,{listener:{...listener,position:[1000*.3048,4*.3048,0]}});
 assert.ok(ctx.nodes.filter(n=>n.kind==='panner').some(n=>n.positionX.value>300));assert.ok(ctx.nodes.filter(n=>n.kind==='voice').some(n=>n.stopped));e.dispose();
});
await test('mount remembers on but starts only at a gesture, toggles and persists volume',async()=>{
 const {mountSound}=await import(file('static/twin/sound/mount.js'));
 const root=document.createElement('fieldset');root.id='twin-modes';document.body.append(root);
 P.writeSoundPrefs({on:true,envVolume:.4});const before=contexts.length,view={plan:plan(1),tier:'low'},mount=mountSound(view);
 const {modeControlSections}=await import(file('static/twin/live/modes.js'));
 const label=modeControlSections(view)[0].key.content[1],volume=label.querySelector('input'),toggle=root.querySelector('[data-mode="sound"]');
 assert.equal(contexts.length,before);assert.equal(toggle.getAttribute('aria-pressed'),'true');assert.equal(label.hidden,false);
 fire(document,'pointerdown');assert.equal(contexts.length,before+1);await new Promise(r=>setTimeout(r,0));
 const THREE=await import('three'),camera=new THREE.PerspectiveCamera();camera.position.set(0,4,0);const target=new THREE.Vector3(0,4,0);
 mount.update({states:{},stale:false,weather:{},camera,target,seconds:0});assert.equal(mount.stats().voices,1);
 volume.value='.2';fire(volume,'input');near(P.readSoundPrefs().envVolume,.2);click(toggle);assert.equal(mount.stats().enabled,false);assert.equal(label.hidden,true);
 const count=contexts.at(-1).nodes.length;mount.update({});assert.equal(contexts.at(-1).nodes.length,count);
 click(toggle);await new Promise(r=>setTimeout(r,0));assert.equal(mount.stats().enabled,true);assert.equal(contexts.length,before+1);
 mount.stop();assert.equal(contexts.at(-1).closed,1);root.remove();
});
await test('touch retries stay in capture until running, including touchend fallback',async()=>{
 const resume=AudioContext.prototype.resume;let allowed=false;
 AudioContext.prototype.resume=function(){this.resumed++;if(allowed)this.state='running';return Promise.resolve();};
 const control=await soundControl();try{
  const {mount,added,listening}=control;const before=contexts.length;
  await fire(document,'pointerdown',{pointerType:'touch'});const ctx=contexts.at(-1);assert.equal(contexts.length,before+1);assert.equal(ctx.state,'suspended');
  for(const type of gestureTypes){assert.equal(listening(type),1,`${type} retained`);assert.ok(added.some(r=>r.type===type&&(r.options===true||r.options?.capture)),`${type} captures`);}
  allowed=true;await fire(document,'pointerup',{pointerType:'touch'});assert.equal(ctx.resumed,2);assert.equal(ctx.state,'running');
  for(const type of gestureTypes)assert.equal(listening(type),0,`${type} removed after unlock`);
  assert.equal(mount.stats().enabled,true);
 }finally{control.close();AudioContext.prototype.resume=resume;}
 const fallback=await soundControl();try{const before=contexts.length;await fire(document,'touchend');assert.equal(contexts.length,before+1);assert.equal(contexts.at(-1).state,'running');}finally{fallback.close();}
});
await test('remembered on unlocks on keydown and a toggle activation stays on',async()=>{
 for(const onToggle of [false,true]){const c=await soundControl();try{
  const before=contexts.length;await fire(document,'keydown',{key:'Enter',target:onToggle?c.toggle:document});
  assert.equal(contexts.length,before+1);assert.equal(contexts.at(-1).state,'running');
  if(onToggle)await click(c.toggle);
  assert.equal(c.toggle.getAttribute('aria-pressed'),'true');assert.equal(P.readSoundPrefs().on,true);assert.equal(c.mount.stats().enabled,true);
  for(const type of gestureTypes)assert.equal(c.listening(type),0);
 }finally{c.close();}}
});
await test('toggle click while remembered on but suspended retries without switching off',async()=>{
 const resume=AudioContext.prototype.resume;let allowed=false;
 AudioContext.prototype.resume=function(){this.resumed++;if(allowed)this.state='running';return Promise.resolve();};
 const c=await soundControl();try{
  await fire(document,'pointerdown',{pointerType:'touch'});const ctx=contexts.at(-1);assert.equal(ctx.state,'suspended');
  allowed=true;await click(c.toggle);assert.equal(ctx.state,'running');assert.equal(ctx.resumed,2);assert.equal(P.readSoundPrefs().on,true);assert.equal(c.mount.stats().enabled,true);
  await click(c.toggle);assert.equal(P.readSoundPrefs().on,false);for(const type of gestureTypes)assert.equal(c.listening(type),0);
 }finally{c.close();AudioContext.prototype.resume=resume;}
});
await test('toggle pointer sequence that unlocks audio does not immediately switch it off',async()=>{
 const resume=AudioContext.prototype.resume;let allowed=false;
 AudioContext.prototype.resume=function(){this.resumed++;if(allowed)this.state='running';return Promise.resolve();};
 const c=await soundControl();try{
  await fire(document,'pointerdown',{pointerType:'touch',target:c.toggle});assert.equal(contexts.at(-1).state,'suspended');
  allowed=true;await fire(document,'pointerup',{pointerType:'touch',target:c.toggle});await click(c.toggle);
  assert.equal(contexts.at(-1).state,'running');assert.equal(P.readSoundPrefs().on,true);assert.equal(c.mount.stats().enabled,true);
  await click(c.toggle);assert.equal(P.readSoundPrefs().on,false);
 }finally{c.close();AudioContext.prototype.resume=resume;}
});
await test('stop removes pending gestures and running reports actual context state',async()=>{
 const e=createSoundEngine();try{assert.equal(e.running(),false);await e.enable();assert.equal(e.running(),true);await contexts.at(-1).suspend();assert.equal(e.running(),false);}finally{e.dispose();}
 const c=await soundControl(),count=contexts.length;c.close();for(const type of gestureTypes){assert.equal(c.listening(type),0);await fire(document,type);}assert.equal(contexts.length,count);
});
await test('off pointer sequence never resumes a suspended attempted toggle',async()=>{
 const resume=AudioContext.prototype.resume;
 AudioContext.prototype.resume=function(){this.resumed++;return Promise.resolve();};
 const c=await soundControl();try{
  await click(c.toggle);const ctx=contexts.at(-1),before=ctx.resumed;
  await fire(document,'pointerdown',{target:c.toggle});await fire(document,'pointerup',{target:c.toggle});await click(c.toggle);
  assert.equal(ctx.resumed,before);assert.equal(P.readSoundPrefs().on,false);
 }finally{c.close();AudioContext.prototype.resume=resume;}
});
await test('a resolved but suspended toggle retry can be switched off on the next press',async()=>{
 const resume=AudioContext.prototype.resume;
 AudioContext.prototype.resume=function(){this.resumed++;return Promise.resolve();};
 const c=await soundControl();try{
  await click(c.toggle);assert.equal(P.readSoundPrefs().on,true);assert.equal(contexts.at(-1).resumed,1);
  await click(c.toggle);assert.equal(P.readSoundPrefs().on,false);assert.equal(c.mount.stats().enabled,false);
 }finally{c.close();AudioContext.prototype.resume=resume;}
});
await test('cancelled toggle pointer clears its keep-on click before an assistive click',async()=>{
 const c=await soundControl();try{
  await fire(document,'pointerdown',{target:c.toggle});await fire(c.toggle,'pointercancel');
  await click(c.toggle);assert.equal(P.readSoundPrefs().on,false);assert.equal(c.mount.stats().enabled,false);
 }finally{c.close();}
});
await test('preferences default off/off/.5, clamp, round-trip, blank, invalid and denied storage',()=>{
 localStorage.clear();assert.deepEqual(P.readSoundPrefs(),{on:false,env:false,envVolume:.5});
 localStorage.setItem('chf.twin.soundMusic','off');localStorage.setItem('chf.twin.soundVolume','1');
 assert.deepEqual(P.readSoundPrefs(),{on:false,env:false,envVolume:.5});
 P.writeSoundPrefs({on:true,env:true,envVolume:.4});assert.deepEqual(P.readSoundPrefs(),{on:true,env:true,envVolume:.4});
 assert.equal(localStorage.getItem('chf.twin.sound'),'on');assert.equal(localStorage.getItem('chf.twin.soundEnv'),'on');
 assert.equal(localStorage.getItem('chf.twin.soundMusic'),'off');assert.equal(localStorage.getItem('chf.twin.soundVolume'),'1');
 for(const [raw,want] of [['bad',.5],['',.5],['  ',.5],['Infinity',.5],['-2',0],['2',1]]){
  localStorage.setItem('chf.twin.soundEnvVolume',raw);near(P.readSoundPrefs().envVolume,want);
 }
 for(const [raw,want] of [[5,1],[-2,0],['bad',.5]]){P.writeSoundPrefs({on:false,env:false,envVolume:raw});near(P.readSoundPrefs().envVolume,want);}
 const storage={getItem(){throw Error('denied');},setItem(){throw Error('denied');}};
 assert.deepEqual(P.readSoundPrefs(storage),{on:false,env:false,envVolume:.5});P.writeSoundPrefs({on:true,env:true,envVolume:1},storage);
});
await test('demo-sized cached updates main-thread measurement',async()=>{
 const p=plan(40);p.buildings=Array.from({length:3},(_,k)=>({id:'b'+k,position:[k*30,30],levels:[{id:'L',elevation:0,ceiling:9}],walls:Array.from({length:20},(_,i)=>({id:'w'+i,level:'L',from:[i,0],to:[i,20]})),rooms:[{level:'L',polygon:[[0,0],[25,0],[25,20],[0,20]]}]}));
 const e=createSoundEngine({getPlan:()=>p});await e.enable();for(let i=0;i<100;i++)update(e,{seconds:i/60});let sum=0,max=0;for(let i=0;i<1000;i++){update(e,{seconds:(i+100)/60});sum+=e.stats().mainMs;max=Math.max(max,e.stats().mainMs);}console.log('SOUND_BENCH',JSON.stringify({sources:e.stats().sources,voices:e.stats().voices,frames:1000,meanMs:sum/1000,maxMs:max}));e.dispose();
});

await test('disable clears level cache and reapplying a level recomputes room sound',async()=>{
 const {readFileSync}=await import('node:fs');
 const source=readFileSync(new URL(file('static/twin/sound/engine.js')),'utf8');
 assert.match(source.split('disable() {')[1].split('running()')[0],/lastLevel\s*=\s*null/);
 const e=createSoundEngine({getPlan:()=>plan(1)});try{
  await e.enable();update(e,{level:'house'});const ctx=e.context(),before=ctx.nodes.length;
  e.disable();await e.enable();update(e,{level:'house'});
  assert.ok(ctx.nodes.length>before,'same level is applied to fresh voices after disable');
 }finally{e.dispose();}
});
finish();
"""

WIRING_DRIVER = COMMON + FAKE_AUDIO + r"""
const {mountTwin}=await import(file('static/twin/twin_view.js'));
const {mountSound}=await import(file('static/twin/sound/mount.js'));
const {writeSoundPrefs}=await import(file('static/twin/sound/prefs.js'));
await test('real frame hook updates sound once and preserves every scene resource',async()=>{
 const host=new Element(),p={units:'ft',materials:{},buildings:[],site:{lot:square(-20,-20,80)}};
 location.search='?test=1&tier=low';const view=await mountTwin(host,{plan:p,kit:kit(),tier:'low',bake:false});
 const root=document.createElement('fieldset');root.id='twin-modes';document.body.append(root);
 const resources=()=>{const rows=[];view.scene.traverse(o=>{if(o.isMesh)rows.push([o,o.geometry,o.material]);});return rows;};
 writeSoundPrefs({on:false,env:true,envVolume:.5});
 const before=resources(),mounted=mountSound(view);let frames=0,received;
 view.sound={stats:()=>mounted.stats(),update(frame){frames++;received=frame;mounted.update(frame);},stop:()=>mounted.stop()};
 let clones=0;const layout={devices:[],markers:[]},machine={id:'mower:m',type:'mower',at:[0,0,0],t:1,size_ft:1};
 view.live={draw(){},layout:()=>{clones++;return layout;},peek:()=>({'switch.fake':{state:'on'}}),stale:()=>false};
 let points=0;view.mowers={draw(){},soundPoints:()=>{points++;return [machine];},stop(){}};view.setWeatherPreview('rain');
 view.render();assert.equal(points,0,'mounted disabled sound does not build machine points');assert.equal(clones,0);
 click(root.querySelector('button'));await new Promise(r=>setTimeout(r,0));frames=0;view.render();
 assert.equal(frames,1,'one sound update per frame');assert.equal(received.camera,view.camera);assert.equal(received.target,view.controls.target);assert.equal(received.stale,false);
 assert.ok(mounted.stats().types.rain>0,'weather preview creates rain voices');assert.deepEqual(resources(),before,'sound adds no meshes, geometry or materials');
 const args=received,rows=received.machines,count=clones;view.render();assert.equal(received,args);assert.equal(received.machines,rows);
 assert.equal(received.layout,layout);assert.equal(clones,count,'no defensive clone per frame');assert.equal(rows[0],machine);
 view.live={...view.live,layout:()=>{clones++;return {...layout};}};view.render();assert.equal(clones,count+1);
 document.dispatchEvent(new Event('chf-house-layout-changed'));view.render();assert.equal(clones,count+2,'reported layout change refreshes once');
 view.render();assert.equal(clones,count+2);
 click(root.querySelector('button'));const beforeOff=points;frames=0;view.render();
 assert.equal(points,beforeOff,'turning sound off stops machine point collection');assert.equal(frames,0);
 const ctx=contexts.at(-1);view.live=null;view.dispose();assert.equal(ctx.closed,1);root.remove();
});
await test('sound and weather share view levels, yard-room mapping and legacy fallbacks',async()=>{
 const view=await mountTwin(new Element(),{plan:{units:'ft',materials:{},buildings:[],site:{lot:square(-20,-20,80)}},kit:kit(),tier:'low',bake:false});
 const levels=view.levels,seen=[];let received;
 const precipitation=view.precipitation.update,eaves=view.eaves.update;
 view.precipitation.update=(...args)=>{seen.push(args[3].level);return precipitation(...args);};
 view.eaves.update=(...args)=>{seen.push(args[2].level);return eaves(...args);};
 view.sound={stats:()=>({enabled:true}),update:frame=>{received=frame.level;},stop(){}};
 try{
  for(const [snapshot,want] of [[{level:'house'},'house'],[{level:'building',building:'b'},'building'],[{level:'floor',building:'b'},'floor'],[{level:'room',building:'b'},'room'],[{level:'room',building:null},'house']]){
   let reads=0;view.levels={draw(){},snapshot(){reads++;return snapshot;}};seen.length=0;view.render();
   assert.equal(received,want);assert.deepEqual(seen,[want,want]);assert.equal(reads,1,'one snapshot shared per frame');
  }
  view.levels=null;
  for(const [state,want] of [['ext','house'],['b:L','floor']]){view.state.view=state;seen.length=0;view.render();assert.equal(received,want);assert.deepEqual(seen,[want,want]);}
 }finally{view.levels=levels;view.dispose();}
});finish();
"""
if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(output)
    wiring_code, output = run_node(WIRING_DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(output)
    sys.exit((code if code is not None else 1) or (wiring_code if wiring_code is not None else 1))
