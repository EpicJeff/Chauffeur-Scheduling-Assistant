"""Audio lifecycle, budget, mix, preferences and mounting through node."""
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node
from twin_sound_fake import FAKE_AUDIO
from test_twin_untouched_house_js import COMMON

DRIVER = PRELUDE + FAKE_AUDIO + r"""
// Test the engine against the contract, independently of placeholder synthesis.
globalThis.voiceRecords=[];
registerHooks({resolve(spec,ctx,next){if(spec==='./voices.js'&&ctx.parentURL?.endsWith('/sound/engine.js'))return {url:data(`
 export function createVoice(ctx,type,{seed}){const output=ctx.createGain();output.kind='voice';
 const record={type,seed,params:[],output};globalThis.voiceRecords.push(record);
 return {output,set(params,when){record.params.push({...params,when});},stop(){output.stopped=true;}};}`),shortCircuit:true};return next(spec,ctx);}});
const {createSoundEngine}=await import(file('static/twin/sound/engine.js'));
const P=await import(file('static/twin/sound/prefs.js'));
await test('disabled construction and update allocate no Web Audio or read the plan',()=>{
 const count=contexts.length,e=createSoundEngine({tier:'high',getPlan:()=>{throw Error('disabled plan read');}});
 for(let i=0;i<10;i++)update(e);assert.equal(contexts.length,count);assert.deepEqual(e.stats(),{enabled:false,voices:0,sources:0,mainMs:0});e.dispose();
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
await test('distance ease 150 to 400 ft and all engine ramps use .3 seconds',async()=>{
 const e=createSoundEngine({getPlan:()=>plan(1)});await e.enable();const ctx=contexts.at(-1),master=ctx.nodes.find(n=>n.kind==='gain');
 e.setVolume(.7);for(const [distance,factor] of [[0,1],[150,1],[275,.625],[400,.25],[900,.25]]){update(e,{cameraDistanceFt:distance});near(master.gain.value,.7*factor);}
 for(const n of ctx.nodes)for(const key of ['positionX','positionY','positionZ','frequency','gain'])if(n[key]?.calls)for(const call of n[key].calls)assert.equal(call[2],.3);
 e.dispose();
});
await test('half openings, multiple walls and three-wall lowpass floor',async()=>{
 const p=plan(1);p.effect_fixtures[0].at=[20,3,4];p.buildings=[{levels:[{id:'L',elevation:0,ceiling:8}],walls:[],openings:[]}];
 const e=createSoundEngine({getPlan:()=>p});await e.enable();const ctx=contexts.at(-1),l={...listener,position:[0,4*.3048,-3*.3048]};
 for(const n of [.5,2,3,5]){const b=p.buildings[0];b.walls=Array.from({length:Math.ceil(n)},(_,i)=>({id:'w'+i,level:'L',from:[2+i,0],to:[2+i,10]}));b.openings=n===.5?[{wall:'w0',at:2,width:2,sill:0,head:7}]:[];p.revision=n;update(e,{listener:l});
  const filter=ctx.nodes.find(n=>n.kind==='biquad');near(filter.out[0].gain.value,.5*.5**n);near(filter.frequency.value,20000*(600/20000)**(Math.min(n,3)/3));
 }e.dispose();
});
await test('hidden suspends, visible resumes only when enabled, rain roof and disposal',async()=>{
 let p=plan(0);p.buildings=[{levels:[{id:'L',elevation:0,ceiling:8}],rooms:[{level:'L',polygon:[[-5,-5],[5,-5],[5,5],[-5,5]]}]}];
 const e=createSoundEngine({getPlan:()=>p});await e.enable();const ctx=contexts.at(-1);update(e,{weather:{precip:'rain',rate:1}});assert.equal(e.stats().voices,1);assert.equal(ctx.nodes.filter(n=>n.kind==='panner').length,0);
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
 const root=document.createElement('fieldset');root.id='twin-sound';document.body.append(root);
 for(const [tag,id] of [['button','twin-sound-toggle'],['label','twin-sound-volume-label'],['input','twin-sound-volume']]){const el=document.createElement(tag);el.id=id;root.append(el);}
 const toggle=root.querySelector('button'),volume=root.querySelector('input'),label=root.querySelector('label');
 P.writeSoundPrefs({on:true,volume:.4});const before=contexts.length,mount=mountSound({plan:plan(1),tier:'low'});
 assert.equal(contexts.length,before);assert.equal(toggle.getAttribute('aria-pressed'),'true');assert.equal(label.hidden,false);
 fire(document,'pointerdown');assert.equal(contexts.length,before+1);await new Promise(r=>setTimeout(r,0));
 const THREE=await import('three'),camera=new THREE.PerspectiveCamera();camera.position.set(0,4,0);const target=new THREE.Vector3(0,4,0);
 mount.update({states:{},stale:false,weather:{},camera,target,seconds:0});assert.equal(mount.stats().voices,1);
 volume.value='.2';fire(volume,'input');near(P.readSoundPrefs().volume,.2);click(toggle);assert.equal(mount.stats().enabled,false);assert.equal(label.hidden,true);
 const count=contexts.at(-1).nodes.length;mount.update({});assert.equal(contexts.at(-1).nodes.length,count);
 click(toggle);await new Promise(r=>setTimeout(r,0));assert.equal(mount.stats().enabled,true);assert.equal(contexts.length,before+1);
 mount.stop();assert.equal(contexts.at(-1).closed,1);root.remove();
});
await test('preferences default off/.7, clamp, round-trip, invalid and denied storage',()=>{
 localStorage.clear();assert.deepEqual(P.readSoundPrefs(),{on:false,volume:.7});P.writeSoundPrefs({on:true,volume:.4});assert.deepEqual(P.readSoundPrefs(),{on:true,volume:.4});
 assert.equal(localStorage.getItem('chf.twin.sound'),'on');assert.equal(localStorage.getItem('chf.twin.soundMusic'),null);
 P.writeSoundPrefs({on:false,volume:5});assert.deepEqual(P.readSoundPrefs(),{on:false,volume:1});localStorage.setItem('chf.twin.soundVolume','bad');near(P.readSoundPrefs().volume,.7);
 const storage={getItem(){throw Error('denied');},setItem(){throw Error('denied');}};assert.deepEqual(P.readSoundPrefs(storage),{on:false,volume:.7});P.writeSoundPrefs({on:true,volume:1},storage);
});
await test('demo-sized cached updates main-thread measurement',async()=>{
 const p=plan(40);p.buildings=Array.from({length:3},(_,k)=>({id:'b'+k,position:[k*30,30],levels:[{id:'L',elevation:0,ceiling:9}],walls:Array.from({length:20},(_,i)=>({id:'w'+i,level:'L',from:[i,0],to:[i,20]})),rooms:[{level:'L',polygon:[[0,0],[25,0],[25,20],[0,20]]}]}));
 const e=createSoundEngine({getPlan:()=>p});await e.enable();for(let i=0;i<100;i++)update(e,{seconds:i/60});let sum=0,max=0;for(let i=0;i<1000;i++){update(e,{seconds:(i+100)/60});sum+=e.stats().mainMs;max=Math.max(max,e.stats().mainMs);}console.log('SOUND_BENCH',JSON.stringify({sources:e.stats().sources,voices:e.stats().voices,frames:1000,meanMs:sum/1000,maxMs:max}));e.dispose();
});
finish();
"""

WIRING_DRIVER = COMMON + FAKE_AUDIO + r"""
const {mountTwin}=await import(file('static/twin/twin_view.js'));
const {mountSound}=await import(file('static/twin/sound/mount.js'));
await test('real frame hook updates sound once and preserves every scene resource',async()=>{
 const host=new Element(),p={units:'ft',materials:{},buildings:[],site:{lot:square(-20,-20,80)}};
 location.search='?test=1&tier=low';const view=await mountTwin(host,{plan:p,kit:kit(),tier:'low',bake:false});
 const root=document.createElement('fieldset');root.id='twin-sound';document.body.append(root);
 for(const [tag,id] of [['button','twin-sound-toggle'],['label','twin-sound-volume-label'],['input','twin-sound-volume']]){const el=document.createElement(tag);el.id=id;root.append(el);}
 const resources=()=>{const rows=[];view.scene.traverse(o=>{if(o.isMesh)rows.push([o,o.geometry,o.material]);});return rows;};
 const before=resources(),mounted=mountSound(view);let frames=0,received;
 view.sound={update(frame){frames++;received=frame;mounted.update(frame);},stop:()=>mounted.stop()};
 view.live={draw(){},peek:()=>({'switch.fake':{state:'on'}}),stale:()=>false};view.setWeatherPreview('rain');
 click(root.querySelector('button'));await new Promise(r=>setTimeout(r,0));frames=0;view.render();
 assert.equal(frames,1,'one sound update per frame');assert.equal(received.camera,view.camera);assert.equal(received.target,view.controls.target);assert.equal(received.stale,false);
 assert.ok(mounted.stats().voices>0,'weather preview creates sound voices');assert.deepEqual(resources(),before,'sound adds no meshes, geometry or materials');
 const ctx=contexts.at(-1);view.live=null;view.dispose();assert.equal(ctx.closed,1);root.remove();
});finish();
"""
if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(output)
    wiring_code, output = run_node(WIRING_DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(output)
    sys.exit((code if code is not None else 1) or (wiring_code if wiring_code is not None else 1))
