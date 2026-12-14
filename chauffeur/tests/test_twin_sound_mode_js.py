"""Sound is a device control beside visual modes, with persistent Legend nodes."""
import sys
from twin_live_node_rig import run
from twin_sound_fake import FAKE_AUDIO

DRIVER = FAKE_AUDIO + r"""
window.localStorage=localStorage;
registerHooks({load(url,ctx,next){const result=next(url,ctx);if(url===file('static/twin/sound/engine.js'))return {...result,source:String(result.source).replace('update(frame) {','update(frame) { globalThis.soundFrame = {...frame};')};return result;}});
registerHooks({resolve(spec,ctx,next){
 if(spec==='./music.js'&&ctx.parentURL?.endsWith('/sound/mount.js'))return {
  url:'data:text/javascript,'+encodeURIComponent(`export function createMusicMirror({onStatus}){
   globalThis.soundStatus=onStatus;return {setEnabled(on){globalThis.musicEnabled=on;},dispose(){},update(){},select(){},stop(){}};}`),shortCircuit:true};
 return next(spec,ctx);
}});
const {mountSound}=await import(file('static/twin/sound/mount.js'));
const {writeSoundPrefs,readSoundPrefs}=await import(file('static/twin/sound/prefs.js'));
const {LEGEND_STORAGE_KEY}=await import(file('static/twin/live/mode_key.js'));
const {MODE_STORAGE_KEY}=await import(file('static/twin/live/mode_state.js'));
const checks=[],check=(name,fn)=>checks.push([name,fn]);
const button=id=>document.querySelector(`[data-mode="${id}"]`);
const section=()=>document.querySelector('[data-mode-key="sound"]');
check('no mode bar means no sound mount',()=>{
 assert.equal(mountSound({}),null);
});
check('mount forwards each view level and clears omitted levels to null',async()=>{
 localStorage.clear();writeSoundPrefs({on:false,env:false});
 const t=await rig({devices:[]}),sound=mountSound(t.view);
 try{await press(button('sound'));
  for(const level of ['house','building','floor','room',null,undefined]){
   sound.update({camera:t.view.camera,target:t.view.controls.target,level});assert.equal(soundFrame.level,level??null);
  }
 }finally{sound.stop();t.cleanup();}
});
check('live stops before sound: remove owned strips and retain static strips',async()=>{
 for(const staticStrip of [false,true]){
  localStorage.clear();writeSoundPrefs({on:false,envVolume:.4,env:false});
  let strip;
  if(staticStrip){
   strip=document.createElement('fieldset');strip.id='twin-modes';document.getElementById('twin-controls').append(strip);
  }
  const t=await rig({devices:[]}),sound=mountSound(t.view);
  strip=document.getElementById('twin-modes');
  try{
   await press(button('sound'));assert.ok(section());
   t.live.stop();
   assert.equal(document.getElementById('twin-modes'),strip,'sound keeps the strip until its own stop');
   assert.ok(button('sound'));assert.ok(section());
   sound.stop();
   assert.equal(document.getElementById('twin-modes'),staticStrip?strip:null);
   assert.equal(document.getElementById('twin-mode-key'),null);
   assert.equal(strip.querySelector('button'),null);
  }finally{sound?.stop();t.cleanup();strip.remove();}
 }
});
check('Sound follows visual buttons and stays outside All, solo, storage and names',async()=>{
 localStorage.clear();writeSoundPrefs({on:false,envVolume:.4,env:false});
 const t=await rig({devices:[]});const sound=mountSound(t.view);
 try{
  const strip=document.getElementById('twin-modes'),s=button('sound');assert.ok(s);
  assert.equal(s.getAttribute('aria-label'),'Sound');assert.ok(s.querySelector('svg'));
  assert.deepEqual([...strip.querySelectorAll('[data-mode]')].map(n=>n.dataset.mode),['all','lights','climate','energy','security','mowing','sound']);
  for(const on of [false,true]){
   if(readSoundPrefs().on!==on)await press(s);
   for(const change of [()=>t.live.toggleMode('all'),()=>t.live.setMode('lights'),()=>t.live.setModes(['climate','security'])]){
    change();assert.equal(readSoundPrefs().on,on);assert.equal(s.getAttribute('aria-pressed'),String(on));
   }
   await press(button('climate')); // shift/hold/right-click retain their visual-only handlers
   for(const event of [new MouseEvent('click',{bubbles:true,shiftKey:true}),new MouseEvent('contextmenu',{bubbles:true,cancelable:true}),
     new KeyboardEvent('keydown',{bubbles:true,key:'Enter',shiftKey:true})]){
    button('lights').dispatchEvent(event);assert.equal(readSoundPrefs().on,on);
   }
   button('lights').dispatchEvent(new PointerEvent('pointerdown',{bubbles:true}));await wait(550);
   button('lights').dispatchEvent(new PointerEvent('pointerup',{bubbles:true}));assert.equal(readSoundPrefs().on,on);
   t.live.setMode('all');assert.equal(button('all').getAttribute('aria-pressed'),'true');assert.equal(t.live.mode,'all');
   t.live.setModes([]);assert.equal(button('all').getAttribute('aria-pressed'),'false');
   assert.ok(!JSON.parse(localStorage.getItem(MODE_STORAGE_KEY)).includes('sound'));
  }
 }finally{sound?.stop();t.cleanup();}
});
check('Sound alone opens Legend once, keeps controls/listeners on status refresh, and disappears off',async()=>{
 localStorage.clear();writeSoundPrefs({on:false,envVolume:.4,env:false});localStorage.setItem(LEGEND_STORAGE_KEY,'false');
 const t=await rig({devices:[]});const sound=mountSound(t.view);
 try{
  t.live.setModes([]);assert.equal(section(),null);const before=contexts.length;
  await press(button('sound'));assert.equal(contexts.length,before+1);
  const card=document.getElementById('twin-mode-key'),keyButton=document.getElementById('twin-mode-key-button');
  assert.equal(card.hidden,false);assert.equal(keyButton.hidden,false);assert.equal(section().querySelector('h2').textContent,'Sound');
  const slider=section().querySelector('#twin-sound-volume'),env=section().querySelector('#twin-sound-env');
  assert.ok(slider);assert.ok(env);const status=section().querySelector('#twin-sound-music-status');assert.ok(status);
  assert.deepEqual([...env.parentNode.children].filter(n=>n.id).map(n=>n.id),['twin-sound-env','twin-sound-volume-label','twin-sound-music-status']);
  assert.equal(section().querySelector('#twin-sound-music'),null);assert.equal(slider.getAttribute('aria-label'),'Environment volume');
  assert.equal(env.hidden,false);assert.equal(slider.parentNode.hidden,false);assert.equal(globalThis.musicEnabled,true);
  assert.equal(env.getAttribute('aria-pressed'),'false');assert.equal(env.textContent,'Environment off');
  assert.equal(localStorage.getItem(LEGEND_STORAGE_KEY),'false','automatic show does not persist');
  slider.value='.25';slider.dispatchEvent(new Event('input'));assert.equal(readSoundPrefs().envVolume,.25);
  await press(env);const ctx=contexts.at(-1),envFilter=ctx.nodes.find(n=>n.kind==='biquad'),envBus=ctx.nodes.find(n=>n.out.includes(envFilter));near(envBus.gain.value,.25);assert.equal(readSoundPrefs().env,true);assert.equal(env.getAttribute('aria-pressed'),'true');assert.equal(env.textContent,'Environment on');
  slider.value='.6';slider.dispatchEvent(new Event('input'));near(envBus.gain.value,.6);assert.equal(readSoundPrefs().envVolume,.6);
  await press(env);near(envBus.gain.value,0);assert.equal(readSoundPrefs().env,false);assert.equal(env.textContent,'Environment off');assert.equal(slider.parentNode.hidden,false);
  await press(keyButton);assert.equal(card.hidden,true);soundStatus('Song · Artist');
  assert.equal(card.hidden,true,'status refresh does not reopen Legend');assert.equal(section().querySelector('#twin-sound-volume'),slider);
  assert.equal(section().querySelector('output').textContent,'Song · Artist');
  assert.equal(section().querySelector('output').getAttribute('aria-live'),'polite');
  await press(button('sound'));assert.equal(section(),null);assert.equal(keyButton.hidden,true);assert.equal(env.hidden,true);assert.equal(slider.parentNode.hidden,true);assert.equal(globalThis.musicEnabled,false);
  await press(button('sound'));assert.equal(section().querySelector('#twin-sound-volume'),slider);assert.equal(card.hidden,false);
  t.live.setModes(['security','climate']);assert.deepEqual([...card.querySelectorAll('[data-mode-key]')].map(n=>n.dataset.modeKey),['climate','security','sound']);
  t.live.stop();t.live=await liveModule.mountLive(t.view,{api:t.api});
  assert.equal(document.querySelectorAll('[data-mode="sound"]').length,1);assert.equal(section().querySelector('#twin-sound-volume'),slider);
 }finally{sound?.stop();t.cleanup();}
});
check('music status scrolls only when hidden becomes shown, with optional scroll API',async()=>{
 localStorage.clear();writeSoundPrefs({on:false,envVolume:.4,env:false});
 const t=await rig({devices:[]}),sound=mountSound(t.view);
 try{
  await press(button('sound'));
  const status=section().querySelector('output'),scrolls=[];
  status.scrollIntoView=options=>{assert.equal(status.hidden,false);scrolls.push(options);};
  soundStatus('');assert.deepEqual(scrolls,[]);
  soundStatus('Song A');assert.deepEqual(scrolls,[{block:'nearest'}]);
  soundStatus('Song B');assert.equal(scrolls.length,1);
  soundStatus('');soundStatus('Song C');assert.equal(scrolls.length,2);
  status.scrollIntoView = undefined;soundStatus('');assert.doesNotThrow(()=>soundStatus('Song D'));
 }finally{sound.stop();t.cleanup();}
});
check('sound mounts before live modes; remembered on waits for gesture and does not open Legend',async()=>{
 localStorage.clear();writeSoundPrefs({on:true,envVolume:.6,env:true});localStorage.setItem(LEGEND_STORAGE_KEY,'false');
 const t=await rig({devices:[]});t.live.stop();
 const strip=document.createElement('fieldset');strip.id='twin-modes';document.getElementById('twin-controls').append(strip);
 const before=contexts.length,sound=mountSound(t.view);
 try{
  assert.equal(button('sound').getAttribute('aria-pressed'),'true');assert.equal(contexts.length,before);
  assert.ok(section(),'settings are reachable before the live layer mounts');
  t.live=await liveModule.mountLive(t.view,{api:t.api});t.live.setModes([]);
  assert.ok(section());assert.equal(document.getElementById('twin-mode-key').hidden,true);assert.equal(contexts.length,before);
  await press(button('sound'));assert.equal(readSoundPrefs().on,true);assert.equal(contexts.length,before+1);
  assert.equal(section().querySelector('#twin-sound-env').getAttribute('aria-pressed'),'true');
  const ctx=contexts.at(-1),filter=ctx.nodes.find(n=>n.kind==='biquad');near(ctx.nodes.find(n=>n.out.includes(filter)).gain.value,.6);
 }finally{sound.stop();t.cleanup();strip.remove();}
});
let failed=0;for(const[n,f]of checks)try{await f();console.log('PASS '+n);}catch(e){failed++;console.log('FAIL '+n+' '+e.stack);}
assert.deepEqual(domErrors,[]);assert.deepEqual(escaped,[]);process.exit(failed?1:0);
"""

if __name__ == '__main__':
    sys.exit(run(DRIVER))
