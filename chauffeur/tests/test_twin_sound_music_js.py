"""Real music controller and engine with fake Sendspin, MediaStream and HTTP."""
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node
from twin_sound_fake import FAKE_AUDIO

DRIVER = PRELUDE + FAKE_AUDIO + r"""
const M=await import(file('static/twin/sound/music.js'));
const P=await import(file('static/twin/sound/prefs.js'));
const {createSoundEngine}=await import(file('static/twin/sound/engine.js'));
const {musicSources}=await import(file('static/twin/sound/music_sources.js'));
globalThis.MediaStream=class MediaStream{};
AudioContext.prototype.createMediaStreamSource=function(stream){return this.node('stream',{stream});};
let players=[],requests=[],sockets=[],beacons=[];
Object.defineProperty(globalThis,'navigator',{value:{sendBeacon:(...args)=>{beacons.push(args);return true;}},configurable:true});
globalThis.MusicLogic={deviceId:()=> 'device-1234',authUrl:u=>u+'?device_token=fake',
 sendspinSocket:()=>{const socket={readyState:1,close(){this.closed=true;}};sockets.push(socket);return {socket,host:'test'};},
 loadSendspin:async()=>class Player{
  constructor(opts){this.opts=opts;players.push(this);}
  async connect(){this.opts.audioElement.srcObject=new MediaStream();}
  setVolume(v){this.volume=v;} async disconnect(){this.closed=true;}
 }};
const send=async(url,options)=>{requests.push({url,body:JSON.parse(options.body)});return {ok:true,json:async()=>({state:'playing',title:'Test song',artist:'Test artist'})};};
function make(){const ctx=new AudioContext();return {ctx,m:M.createMusicMirror({context:()=>ctx,send,logic:async()=>MusicLogic})};}
const a={id:'music:a',room:'a',entity_id:'media_player.a',type:'music',at:[0,0,4],t:1,size_ft:1,version:1};
const b={...a,id:'music:b',room:'b',entity_id:'media_player.b',at:[30,0,4]};

// Drive the real controller's timers without wall-clock sleeps or network.
function fakeClock(){
 const original={setTimeout,clearTimeout,setInterval,clearInterval,now:Date.now};
 let now=0,id=0;const timers=new Map(),delays=[];
 globalThis.setTimeout=(fn,ms)=>{delays.push(ms);timers.set(++id,{fn,at:now+ms});return id;};
 globalThis.setInterval=(fn,ms)=>{timers.set(++id,{fn,at:now+ms,interval:ms});return id;};
 globalThis.clearTimeout=globalThis.clearInterval=id=>timers.delete(id);Date.now=()=>now;
 const flush=async()=>{for(let i=0;i<80;i++)await Promise.resolve();};
 return {delays,flush,async tick(ms){const end=now+ms;await flush();
  while(true){const next=[...timers].filter(([,t])=>t.at<=end).sort((a,b)=>a[1].at-b[1].at)[0];if(!next)break;
   const [id,t]=next;now=t.at;if(t.interval)t.at+=t.interval;else timers.delete(id);t.fn();await flush();
  }now=end;await flush();},restore(){Object.assign(globalThis,{setTimeout:original.setTimeout,clearTimeout:original.clearTimeout,setInterval:original.setInterval,clearInterval:original.clearInterval});Date.now=original.now;}};
}
await test('reconnect rebuilds with 1/2/4 second backoff, caps at four, and renewal retries',async()=>{
 const clock=fakeClock(),ctx=new AudioContext(),statuses=[];let calls=0,result={state:'pending',reason:'reconnect'};
 players=[];
 const m=M.createMusicMirror({context:()=>ctx,logic:async()=>MusicLogic,onStatus:text=>statuses.push(text),
  send:async url=>({ok:true,json:async()=>{if(url.endsWith('/listen'))calls++;return result;}})});
 try{m.setEnabled(true);m.select(a);await clock.flush();assert.equal(calls,1);assert.ok(players[0].closed);
  assert.equal(statuses.at(-1),'Starting\u2026');await clock.tick(999);assert.equal(calls,1);
  await clock.tick(1);assert.equal(calls,2);await clock.tick(1999);assert.equal(calls,2);
  await clock.tick(1);assert.equal(calls,3);await clock.tick(3999);assert.equal(calls,3);
  await clock.tick(1);assert.equal(calls,4);assert.equal(players.length,4);
  assert.equal(statuses.at(-1),"Couldn't play this here");assert.deepEqual(clock.delays,[1000,2000,4000]);
  await clock.tick(2999);assert.equal(calls,4);result={state:'playing'};
  await clock.tick(1);assert.equal(calls,5);assert.equal(players.length,5);
  result={state:'pending',reason:'reconnect'};m.select({...a,version:2});await clock.flush();
  assert.equal(calls,6);await clock.tick(1000);assert.equal(calls,7,'new selection resets the cap');
  result={state:'playing'};await clock.tick(2000);assert.equal(calls,8);
 }finally{m.setEnabled(false);await clock.tick(4000);await m.dispose();clock.restore();}
});
await test('CLOSING socket rebuilds on renewal',async()=>{
 const {m}=make();players=[];
 try{m.setEnabled(true);await m.select(a);sockets.at(-1).readyState=2;await m.renew();
  assert.equal(players.length,2);assert.ok(players[0].closed);
 }finally{await m.dispose();}
});
await test('reconnect backoff cancels on selection change or hidden grace',async()=>{
 const clock=fakeClock(),ctx=new AudioContext(),calls=[];let result={state:'pending',reason:'reconnect'};
 const m=M.createMusicMirror({context:()=>ctx,logic:async()=>MusicLogic,
  send:async(url,options)=>{calls.push({url,body:JSON.parse(options.body)});return {ok:true,json:async()=>result};}});
 players=[];
 try{m.setEnabled(true);m.select(a);await clock.flush();assert.equal(calls.length,1);
  result={state:'playing'};m.select(b);await clock.flush();assert.equal(calls.length,2);
  assert.equal(calls.at(-1).body.room,'b','a new room need not wait for the old backoff');
  await clock.tick(1000);assert.equal(calls.length,2,'old backoff was cancelled');
  result={state:'pending',reason:'reconnect'};m.renew();await clock.flush();assert.equal(calls.length,3);
  document.hidden=true;document.dispatchEvent(new Event('visibilitychange'));await clock.tick(4000);
  assert.equal(calls.length,3);assert.equal(players.length,2,'hidden grace cannot rebuild');
 }finally{document.hidden=false;await m.dispose();clock.restore();}
});
await test('stale reconnect reply cannot release a newly selected room',async()=>{
 const clock=fakeClock(),ctx=new AudioContext();let reply,first=true;
 const m=M.createMusicMirror({context:()=>ctx,logic:async()=>MusicLogic,
  send:async()=>({ok:true,json:()=>first?(first=false,new Promise(resolve=>reply=resolve)):Promise.resolve({state:'playing'})})});
 players=[];
 try{m.setEnabled(true);m.select(a);await clock.flush();m.select(b);
  reply({state:'pending',reason:'reconnect'});await clock.flush();
  assert.equal(players.length,1);assert.ok(!players[0].closed);assert.equal(clock.delays.length,0);
 }finally{await m.dispose();clock.restore();}
});
await test('unchanged selection preserves watchdog rebuild queued during renewal',async()=>{
 const clock=fakeClock(),ctx=new AudioContext();let reply,listens=0;
 const m=M.createMusicMirror({context:()=>ctx,logic:async()=>MusicLogic,
  send:async url=>({ok:true,json:()=>url.endsWith('/listen')&&++listens===2?
   new Promise(resolve=>reply=resolve):Promise.resolve({state:'playing'})})});
 players=[];
 try{m.setEnabled(true);await m.select(a);const old=players[0],oldSocket=sockets.at(-1);
  old.isPlaying=false;await clock.tick(6000);
  const renewal=m.renew();await clock.flush();assert.ok(reply,'renewal is in flight');
  await clock.tick(2000);assert.equal(players.length,1,'rebuild waits for the worker');
  m.select({...a});await clock.flush();
  reply({state:'playing'});await renewal;await m.settled();
  assert.equal(players.length,2,'unchanged render frame must preserve queued rebuild');
  assert.ok(old.closed);assert.ok(oldSocket.closed);assert.ok(!players.at(-1).closed);
  assert.equal(listens,3,'rebuilt player renews the selected room');
 }finally{reply?.({state:'playing'});await m.settled();await m.dispose();clock.restore();}
});
await test('watchdog rebuild serializes a room handover while disconnect is pending',async()=>{
 const clock=fakeClock(),{m}=make();players=[];requests=[];let finish;
 try{m.setEnabled(true);await m.select(a);const old=players[0],oldSocket=sockets.at(-1);
  old.isPlaying=false;old.scheduler={audioBufferQueue:[],scheduledSources:[]};
  old.disconnect=()=>new Promise(resolve=>finish=()=>{old.closed=true;resolve();});
  await clock.tick(8000);assert.ok(finish,'watchdog began a rebuild');
  m.select(b);await clock.flush();
  assert.equal(requests.filter(r=>r.body.room==='b').length,0,'handover waits for teardown');
  finish();await clock.flush();await m.settled();
  assert.equal(players.length,2);assert.ok(old.closed);assert.ok(oldSocket.closed);
  assert.ok(!players.at(-1).closed);assert.ok(!sockets.at(-1).closed);
  assert.equal(requests.at(-1).body.room,'b');
  await m.renew();assert.equal(players.length,2,'the new player stays installed');
 }finally{finish?.();await clock.flush();await m.dispose();clock.restore();}
});
await test('release snapshots cannot clear a player built while disconnect awaits',async()=>{
 // Expose only lifecycle seams on this module instance to exercise overlapping
 // release/build directly; all lifecycle code still runs from the real source.
 const source=readFileSync(new URL(file('static/twin/sound/music.js')),'utf8');
 const lifecycle=await import(data(source.replace('return mirror;',
  'return Object.assign(mirror, {releasePlayer, ensurePlayer});')));
 const ctx=new AudioContext(),m=lifecycle.createMusicMirror({context:()=>ctx,send,logic:async()=>MusicLogic});
 players=[];let finish,release;
 try{m.setEnabled(true);const voice=m.createVoice(ctx,a);await m.select(a);
  const old=players[0],oldSocket=sockets.at(-1),oldAudio=old.opts.audioElement;
  old.disconnect=()=>new Promise(resolve=>finish=()=>{old.closed=true;resolve();});
  release=m.releasePlayer();await m.ensurePlayer();
  assert.equal(players.length,2,'release detaches handles before awaiting disconnect');
  const fresh=players.at(-1),freshSocket=sockets.at(-1),freshAudio=fresh.opts.audioElement;
  finish();await release;
  assert.ok(oldSocket.closed);assert.equal(oldAudio.parentElement,null);
  assert.ok(!freshSocket.closed);assert.ok(!fresh.closed);assert.ok(freshAudio.parentElement);
  assert.ok(ctx.nodes.filter(n=>n.kind==='stream').at(-1).out.includes(voice.output));
  await m.renew();assert.equal(players.length,2,'late cleanup retains the fresh player');
 }finally{finish?.();await release;await m.dispose();}
});
await test('watchdog observes false isPlaying without a scheduler for eight seconds',async()=>{
 const clock=fakeClock(),{m}=make();players=[];
 try{m.setEnabled(true);await m.select(a);players[0].isPlaying=false;
  await clock.tick(7999);assert.equal(players.length,1);
  await clock.tick(1);assert.equal(players.length,2);
 }finally{await m.dispose();clock.restore();}
});
await test('watchdog requires eight observed seconds after healthy audio becomes silent',async()=>{
 const clock=fakeClock(),{m}=make();players=[];
 try{m.setEnabled(true);await m.select(a);const p=players[0];
  p.isPlaying=true;p.scheduler={audioBufferQueue:[{}],scheduledSources:[]};
  await clock.tick(2000);p.isPlaying=false;
  await clock.tick(7999);assert.equal(players.length,1,'six seconds of samples is too early');
  await clock.tick(1);assert.equal(players.length,1,'only six observed seconds at the 10 s sample');
  await clock.tick(1999);assert.equal(players.length,1);
  await clock.tick(1);assert.equal(players.length,2);
 }finally{await m.dispose();clock.restore();}
});
await test('watchdog rebuilds after eight silent seconds and only once per sixty seconds',async()=>{
 const clock=fakeClock(),{m}=make();players=[];
 try{m.setEnabled(true);await m.select(a);let p=players.at(-1);
  p.isPlaying=false;p.scheduler={audioBufferQueue:[{}],scheduledSources:[{}]};
  await clock.tick(7999);assert.equal(players.length,1);await clock.tick(1);assert.equal(players.length,2);
  p=players.at(-1);p.isPlaying=true;p.scheduler={audioBufferQueue:[],scheduledSources:[]};
  await clock.tick(59999);assert.equal(players.length,2);await clock.tick(1);assert.equal(players.length,3);
 }finally{await m.dispose();clock.restore();}
});
await test('watchdog ignores healthy and unknown fields; stream start resets silence',async()=>{
 const clock=fakeClock(),{m}=make();players=[];
 try{m.setEnabled(true);await m.select(a);const p=players[0];
  await clock.tick(20000);assert.equal(players.length,1,'older players without state fields stay untouched');
  p.isPlaying=true;p.scheduler={audioBufferQueue:[{}],scheduledSources:[]};
  await clock.tick(20000);assert.equal(players.length,1);
  p.scheduler={audioBufferQueue:[],scheduledSources:[{}]};await clock.tick(20000);assert.equal(players.length,1);
  p.isPlaying=false;p.scheduler.scheduledSources=[];await clock.tick(8000);assert.equal(players.length,1,'only six seconds observed since the first silent sample');
  p.isPlaying=true;await clock.tick(2000);assert.equal(players.length,1,'Stream started gives a new song time');
  await clock.tick(6000);assert.equal(players.length,1);await clock.tick(2000);assert.equal(players.length,2);
 }finally{await m.dispose();clock.restore();}
});
await test('watchdog is cleared for hidden grace, deselection, disable and unload',async()=>{
 for(const action of ['hidden','deselect','disable','unload']){
  const clock=fakeClock(),{m}=make();players=[];
  try{m.setEnabled(true);await m.select(a);const p=players[0];
   p.isPlaying=false;p.scheduler={audioBufferQueue:[],scheduledSources:[]};await clock.tick(6000);
   if(action==='hidden'){document.hidden=true;document.dispatchEvent(new Event('visibilitychange'));}
   if(action==='deselect')await m.select(null);
   if(action==='disable')m.setEnabled(false);
   if(action==='unload')fire(window,'pagehide');
   await clock.tick(30000);assert.equal(players.length,1,action);
  }finally{document.hidden=false;await m.dispose();clock.restore();}
 }
});
await test('environment preferences are independent of Sound and legacy Music preference is ignored',()=>{
 stored.clear();stored.set('chf.twin.soundMusic','off');assert.deepEqual(P.readSoundPrefs(),{on:false,env:false,envVolume:.5});
 P.writeSoundPrefs({on:true,envVolume:.3,env:true});assert.deepEqual(P.readSoundPrefs(),{on:true,envVolume:.3,env:true});
 assert.equal(stored.get('chf.twin.soundMusic'),'off');assert.equal(stored.get('chf.twin.soundEnv'),'on');
});
await test('stable identity reuses one id per device',()=>{
 stored.clear();const first=M.musicIdentity(MusicLogic);const second=M.musicIdentity(MusicLogic);
 assert.equal(first.id,'chauffeur-twin-device-1234');assert.deepEqual(second,first);
 assert.equal(first.name,'Chauffeur twin devi');assert.equal(stored.get('chf.twin.musicPlayerId'),first.id);
});
await test('reason text is fixed and title/artist displayed',()=>{
 for(const [reason,text] of Object.entries({no_item:"TV sound can't be mirrored",no_match:'No match for this track',not_ma:"This speaker isn't in Music Assistant",no_token:'Needs the Music Assistant token',refused:"Couldn't play this here"}))
  assert.equal(M.musicStatus({state:'unavailable',reason}),text);
 assert.equal(M.musicStatus({state:'playing',title:'Song',artist:'Artist'}),'Song · Artist');
 assert.equal(M.musicStatus({state:'pending',title:'T'}),'Starting… · T');
 assert.equal(M.musicStatus({state:'pending'}),'Starting…');
 assert.equal(M.musicStatus({state:'unavailable',reason:'reconnect'}),'Starting…');
});
await test('deselection mutes now, stops once after thirty seconds and reselection cancels grace',async()=>{
 const set=globalThis.setTimeout,clear=globalThis.clearTimeout;let now=0,id=0;const timers=new Map();
 globalThis.setTimeout=(fn,ms)=>{timers.set(++id,{fn,at:now+ms,ms});return id;};globalThis.clearTimeout=id=>timers.delete(id);
 const advance=async ms=>{now+=ms;for(const [id,t] of [...timers])if(t.at<=now){timers.delete(id);t.fn();}await m.settled();};
 const {ctx,m}=make();requests=[];
 try{m.setEnabled(true);const voice=m.createVoice(ctx,a);await m.select(a);voice.set({t:1});
  await m.select(null);assert.equal(voice.output.gain.value,0,'deselected voice muted');assert.ok(requests.at(-1).url.endsWith('/listen'));
  await advance(29999);assert.equal(requests.filter(r=>r.url.endsWith('/stop')).length,0);
  await m.select(a);assert.equal(timers.size,0,'reselection clears timer');assert.ok(requests.at(-1).url.endsWith('/listen'));
  await advance(1);assert.equal(requests.filter(r=>r.url.endsWith('/stop')).length,0);
  await m.select(null);await advance(29999);await m.select(null);
  assert.equal([...timers.values()].filter(t=>t.ms===30000).length,1,'repeated frames keep one original timer');
  await advance(1);assert.equal(requests.filter(r=>r.url.endsWith('/stop')).length,1);
  await advance(30000);assert.equal(requests.filter(r=>r.url.endsWith('/stop')).length,1);
  await m.select(a);await m.select(null);document.hidden=true;document.dispatchEvent(new Event('visibilitychange'));await m.settled();
  assert.equal(requests.filter(r=>r.url.endsWith('/stop')).length,1);assert.equal(timers.size,1,'hidden keeps the existing grace');
  await advance(30000);assert.equal(requests.filter(r=>r.url.endsWith('/stop')).length,2);assert.equal(timers.size,0);
  document.hidden=false;await m.select(a);await m.select(null);m.setEnabled(false);await m.settled();
  assert.equal(requests.filter(r=>r.url.endsWith('/stop')).length,3);assert.equal(timers.size,0,'disabled clears timer');
 }finally{document.hidden=false;await m.dispose();globalThis.setTimeout=set;globalThis.clearTimeout=clear;}
});
await test('hide during the first connection listens immediately on return without a renewal',async()=>{
 const original=MusicLogic.loadSendspin,set=globalThis.setTimeout,clear=globalThis.clearTimeout;
 let connected,id=0;const timers=new Map();
 globalThis.setTimeout=(fn,ms)=>{timers.set(++id,{fn,ms});return id;};globalThis.clearTimeout=id=>timers.delete(id);
 MusicLogic.loadSendspin=async()=>class{
  constructor(opts){this.opts=opts;}
  async connect(){await new Promise(resolve=>connected=resolve);this.opts.audioElement.srcObject=new MediaStream();}
  disconnect(){}
 };
 const {ctx,m}=make();requests=[];
 try{m.setEnabled(true);m.createVoice(ctx,a);const starting=m.select(a);
  for(let i=0;i<20&&!connected;i++)await Promise.resolve();
  assert.ok(connected);assert.equal(requests.length,0,'first listen has not gone out');
  document.hidden=true;document.dispatchEvent(new Event('visibilitychange'));connected();await starting;
  assert.equal(requests.length,0);
  document.hidden=false;document.dispatchEvent(new Event('visibilitychange'));await m.select(a);
  assert.equal(requests.length,1,'return listens immediately without waiting for the ten-second renewal');
  assert.ok(requests[0].url.endsWith('/listen'));assert.equal(timers.size,0);
 }finally{connected?.();document.hidden=false;await m.dispose();MusicLogic.loadSendspin=original;globalThis.setTimeout=set;globalThis.clearTimeout=clear;}
});
await test('Sound off hide for thirty seconds has no timer or status callback',async()=>{
 const set=globalThis.setTimeout,clear=globalThis.clearTimeout;let id=0;const timers=new Map(),statuses=[];
 globalThis.setTimeout=(fn,ms)=>{timers.set(++id,{fn,ms});return id;};globalThis.clearTimeout=id=>timers.delete(id);
 const ctx=new AudioContext(),m=M.createMusicMirror({context:()=>ctx,send,logic:async()=>MusicLogic,onStatus:(...args)=>statuses.push(args)});
 requests=[];
 try{document.hidden=true;document.dispatchEvent(new Event('visibilitychange'));
  assert.equal(timers.size,0,'nothing to keep means no grace timer');
  for(const [id,t] of [...timers])if(t.ms<=30000){timers.delete(id);t.fn();}
  await m.settled();assert.deepEqual(statuses,[]);assert.deepEqual(requests,[]);
 }finally{document.hidden=false;await m.dispose();globalThis.setTimeout=set;globalThis.clearTimeout=clear;}
});
await test('short hides keep the lease, restore gain and follow a changed song on return',async()=>{
 const set=globalThis.setTimeout,clear=globalThis.clearTimeout;let now=0,id=0;const timers=new Map();
 globalThis.setTimeout=(fn,ms)=>{timers.set(++id,{fn,at:now+ms});return id;};globalThis.clearTimeout=id=>timers.delete(id);
 const {ctx,m}=make();requests=[];
 const advance=async ms=>{now+=ms;for(const [id,t] of [...timers])if(t.at<=now){timers.delete(id);t.fn();}await m.settled();};
 try{m.setEnabled(true);const voice=m.createVoice(ctx,a);await m.select(a);voice.set({t:1});
  document.hidden=true;document.dispatchEvent(new Event('visibilitychange'));await m.settled();
  assert.equal(voice.output.gain.value,0);assert.deepEqual(voice.output.gain.calls.at(-1),[0,0,.3]);
  assert.equal(requests.length,1);assert.equal(timers.size,1);
  await advance(1000);document.hidden=false;document.dispatchEvent(new Event('visibilitychange'));await m.select(a);voice.set({t:1});
  assert.equal(timers.size,0);assert.equal(requests.length,1,'same source on return makes no request');
  assert.equal(voice.output.gain.value,1);assert.deepEqual(voice.output.gain.calls.at(-1),[1,0,.3],'gain ramps back after mute');
  await m.renew();assert.equal(requests.length,2,'only the normal renewal listens');
  await advance(30000);assert.equal(requests.length,2,'cancelled hide grace cannot stop');
  document.hidden=true;document.dispatchEvent(new Event('visibilitychange'));await advance(1000);
  document.hidden=false;document.dispatchEvent(new Event('visibilitychange'));await m.select({...a,version:2});
  assert.equal(requests.length,3,'changed song listens immediately');assert.ok(requests.every(r=>r.url.endsWith('/listen')));
  assert.equal(timers.size,0);
 }finally{document.hidden=false;await m.dispose();globalThis.setTimeout=set;globalThis.clearTimeout=clear;}
});
await test('long hide mutes immediately and stops exactly once, with one shared deselection timer',async()=>{
 for(const deselect of [false,true]){
  const set=globalThis.setTimeout,clear=globalThis.clearTimeout;let now=0,id=0;const timers=new Map();
  globalThis.setTimeout=(fn,ms)=>{timers.set(++id,{fn,at:now+ms});return id;};globalThis.clearTimeout=id=>timers.delete(id);
  const {ctx,m}=make();requests=[];
  const advance=async ms=>{now+=ms;for(const [id,t] of [...timers])if(t.at<=now){timers.delete(id);t.fn();}await m.settled();};
  try{m.setEnabled(true);const voice=m.createVoice(ctx,a);await m.select(a);voice.set({t:1});
   document.hidden=true;document.dispatchEvent(new Event('visibilitychange'));await m.settled();
   assert.equal(voice.output.gain.value,0);assert.equal(requests.length,1);
   await advance(1000);if(deselect){await m.select(null);await m.select(null);}
   document.dispatchEvent(new Event('visibilitychange'));assert.equal(timers.size,1,'hide and deselection share the original timer');
   await advance(28999);assert.equal(requests.filter(r=>r.url.endsWith('/stop')).length,0);
   await advance(1);assert.equal(requests.filter(r=>r.url.endsWith('/stop')).length,1);assert.equal(timers.size,0);
   await advance(30000);assert.equal(requests.filter(r=>r.url.endsWith('/stop')).length,1);
  }finally{document.hidden=false;await m.dispose();globalThis.setTimeout=set;globalThis.clearTimeout=clear;}
 }
});
await test('not_ma retains status on empty/idle renewals while every renewal and version change posts',async()=>{
 const ctx=new AudioContext(),statuses=[],calls=[];let result={state:'unavailable',reason:'not_ma'};
 const m=M.createMusicMirror({context:()=>ctx,logic:async()=>MusicLogic,onStatus:(text)=>statuses.push(text),
  send:async(url,options)=>{calls.push({url,body:JSON.parse(options.body)});return {ok:true,json:async()=>result};}});
 try{m.setEnabled(true);await m.select(a);const message="This speaker isn't in Music Assistant";
  assert.equal(statuses.at(-1),message);result={state:'idle'};
  await m.renew();assert.equal(statuses.at(-1),message);assert.equal(calls.length,2);
  result={};await m.select({...a,version:2});
  assert.equal(statuses.at(-1),message);assert.equal(calls.length,3);
  result={state:'idle',title:'Stale metadata'};await m.renew();
  assert.equal(statuses.at(-1),message);assert.equal(calls.length,4);
  result={};await m.select(b);assert.equal(statuses.at(-1),'');assert.equal(calls.length,5);
  await m.select(null);result={state:'playing',title:'Recovered'};await m.select(a);
  assert.equal(statuses.at(-1),'Recovered','deselection resets the entity error');
 }finally{await m.dispose();}
});
await test('not_ma retries and recovers on same-entity renewal for playing, paused and other reasons',async()=>{
 for(const result of [{state:'playing',title:'Recovered'},{state:'paused',title:'Paused song'},
                      {state:'unavailable',reason:'no_match'}]){
  const ctx=new AudioContext(),statuses=[];let response={state:'unavailable',reason:'not_ma'},calls=0;
  const m=M.createMusicMirror({context:()=>ctx,logic:async()=>MusicLogic,onStatus:text=>statuses.push(text),
   send:async()=>{calls++;return {ok:true,json:async()=>response};}});
  try{m.setEnabled(true);await m.select(a);response=result;await m.renew();
   assert.equal(calls,2);assert.equal(statuses.at(-1),M.musicStatus(result));
   response={state:'idle'};await m.renew();assert.equal(statuses.at(-1),'','recovery clears the latch');
  }finally{await m.dispose();}
 }
});
await test('not_ma follows posted entity: a mutable stable source retries the resolvable sibling',async()=>{
 const ctx=new AudioContext(),statuses=[],calls=[];let result={state:'unavailable',reason:'not_ma'};
 const m=M.createMusicMirror({context:()=>ctx,logic:async()=>MusicLogic,onStatus:text=>statuses.push(text),
  send:async(url,options)=>{calls.push(JSON.parse(options.body));return {ok:true,json:async()=>result};}});
 const source={...a};
 try{m.setEnabled(true);await m.select(source);source.entity_id='media_player.a_ma';
  result={state:'playing',title:'Sibling song'};await m.select(source);
  assert.equal(calls.length,2);assert.equal(calls.at(-1).entity_id,source.entity_id);assert.equal(statuses.at(-1),'Sibling song');
  result={state:'unavailable',reason:'not_ma'};await m.renew();
  source.entity_id='media_player.a_other';source.version++;result={state:'idle'};await m.select(source);
  assert.equal(calls.length,4);assert.equal(statuses.at(-1),'','new entity clears the old diagnosis even if idle');
 }finally{await m.dispose();}
});
await test('other unavailable reasons still renew and recover',async()=>{
 for(const reason of ['refused','no_token','no_match','no_item']){
  const ctx=new AudioContext(),statuses=[];let result={state:'unavailable',reason},calls=0;
  const m=M.createMusicMirror({context:()=>ctx,logic:async()=>MusicLogic,onStatus:text=>statuses.push(text),
   send:async()=>{calls++;return {ok:true,json:async()=>result};}});
  try{m.setEnabled(true);await m.select(a);result={state:'playing',title:'Recovered'};await m.renew();
   assert.equal(statuses.at(-1),'Recovered');assert.equal(calls,2);
  }finally{await m.dispose();}
 }
});
await test('one lazy muted player taps its MediaStream into the voice, renews and follows entity changes',async()=>{
 players=[];requests=[];const {ctx,m}=make();assert.equal(players.length,0);
 const v=m.createVoice(ctx,a);v.set({t:1});await m.select(a);assert.equal(players.length,0,'off until enabled');
 m.setEnabled(true);await m.select(a);await m.settled();
 assert.equal(players.length,1);assert.equal(players[0].opts.outputMode,'media-element');assert.equal(players[0].opts.audioElement.muted,true);
 const stream=ctx.nodes.find(n=>n.kind==='stream');assert.ok(stream);assert.ok(stream.out.includes(v.output));
 assert.equal(stream.out.includes(ctx.destination),false);assert.equal(players[0].volume,100);
 assert.equal(requests.filter(r=>r.url.endsWith('/listen')).length,1);
 await m.select(a);assert.equal(requests.length,1,'unchanged frame does not renew');
 await m.renew();assert.equal(requests.length,2);
 await m.select({...a,version:2});assert.equal(requests.length,3,'live update follows immediately');
 await m.dispose();assert.ok(players[0].closed);
});
await test('handover uses the same player, ramps both paths and stops on Music/Sound off and explicit stop',async()=>{
 players=[];requests=[];const {ctx,m}=make();m.setEnabled(true);
 const first=m.createVoice(ctx,a);first.set({t:1});await m.select(a);
 const second=m.createVoice(ctx,b);second.set({t:1});first.stop(ctx.currentTime);await m.select(b);
 assert.equal(players.length,1);assert.equal(requests.at(-1).body.room,'b');
 assert.ok(first.output.gain.calls.some(c=>c[0]===0&&c[2]===.3));assert.ok(second.output.gain.calls.some(c=>c[0]===1&&c[2]===.3));
 m.setEnabled(false);await m.settled();assert.ok(requests.at(-1).url.endsWith('/stop'));
 m.setEnabled(true);await m.select(a);second.set({t:1});assert.equal(second.output.gain.value,1);
 document.hidden=true;fire(document,'visibilitychange');await m.settled();
 assert.ok(requests.at(-1).url.endsWith('/listen'));assert.equal(second.output.gain.value,0);document.hidden=false;fire(document,'visibilitychange');
 await m.select(a);await m.stop();assert.ok(requests.at(-1).url.endsWith('/stop'));
 await m.select(a);fire(window,'pagehide');assert.ok(beacons.at(-1)[0].includes('/stop?device_token='));
 await m.dispose();
});
await test('no stream gives one warning and no unpanned fallback',async()=>{
 const original=MusicLogic.loadSendspin;let warnings=0;const warn=console.warn;
 MusicLogic.loadSendspin=async()=>class {async connect(){} disconnect(){}};console.warn=()=>warnings++;
 const {ctx,m}=make();try{m.setEnabled(true);const v=m.createVoice(ctx,a);await m.select(a);await m.renew();
 assert.equal(warnings,1);assert.equal(ctx.nodes.some(n=>n.kind==='stream'),false);assert.equal(v.output.out.length,0);
 }finally{await m.dispose();MusicLogic.loadSendspin=original;console.warn=warn;}
});
await test('a rejected stream tap retains one player across renewals and warns once',async()=>{
 players=[];requests=[];let warnings=0;const warn=console.warn;console.warn=()=>warnings++;
 const {ctx,m}=make();ctx.createMediaStreamSource=()=>{throw Error('stream rejected');};
 try{m.setEnabled(true);m.createVoice(ctx,a);await m.select(a);await m.renew();await m.renew();
  assert.equal(players.length,1);assert.equal(warnings,1);assert.equal(requests.length,3);
  assert.equal(ctx.nodes.some(n=>n.kind==='stream'),false);
 }finally{await m.dispose();console.warn=warn;}
});
await test('a failed stream connection disconnects every path and retains the player',async()=>{
 players=[];requests=[];let warnings=0;const warn=console.warn;console.warn=()=>warnings++;
 const {ctx,m}=make(),create=ctx.createMediaStreamSource;let node;
 ctx.createMediaStreamSource=function(stream){node=create.call(this,stream);let connections=0;
  const connect=node.connect;node.connect=function(output){connect.call(this,output);if(++connections===2)throw Error('connect rejected');return output;};return node;};
 try{m.setEnabled(true);m.createVoice(ctx,a);m.createVoice(ctx,b);await m.select(a);await m.renew();await m.renew();
  assert.equal(players.length,1);assert.equal(warnings,1);assert.deepEqual(node.out,[]);
 }finally{await m.dispose();console.warn=warn;}
});
await test('delayed stream does not warn on connect and taps on playing',async()=>{
 const original=MusicLogic.loadSendspin,warn=console.warn;let warnings=0,element;
 MusicLogic.loadSendspin=async()=>class{constructor(opts){element=opts.audioElement;}async connect(){}disconnect(){}};
 console.warn=()=>warnings++;
 const ctx=new AudioContext();let resolve;
 const m=M.createMusicMirror({context:()=>ctx,logic:async()=>MusicLogic,
  send:url=>url.endsWith('/stop')?Promise.resolve({ok:true,json:async()=>({state:'idle'})}):new Promise(r=>resolve=r)});
 try{m.setEnabled(true);const v=m.createVoice(ctx,a);const pending=m.select(a);
  for(let i=0;i<20&&!resolve;i++)await Promise.resolve();
  assert.ok(resolve);assert.equal(warnings,0,'connect alone is too early to warn');
  element.srcObject=new MediaStream();await fire(element,'playing');
  assert.ok(ctx.nodes.find(n=>n.kind==='stream').out.includes(v.output));
  resolve({ok:true,json:async()=>({state:'playing'})});await pending;assert.equal(warnings,0);
 }finally{resolve?.({ok:true,json:async()=>({state:'playing'})});await m.settled();await m.dispose();MusicLogic.loadSendspin=original;console.warn=warn;}
});
await test('unload sends one beacon and persisted pageshow restores prior enabled state despite changed preferences',async()=>{
 beacons=[];requests=[];P.writeSoundPrefs({on:true,volume:.7,music:true});const {m}=make();
 try{m.setEnabled(true);await m.select(a);await fire(window,'pagehide');await fire(window,'beforeunload');assert.equal(beacons.length,1);
  await fire(window,'pageshow',{persisted:true});const before=requests.length;await m.select(a);
  assert.equal(requests.length,before+1);assert.ok(requests.at(-1).url.endsWith('/listen'));
  await fire(window,'pagehide');assert.equal(beacons.length,2);
  P.writeSoundPrefs({on:true,volume:.7,music:false});await fire(window,'pageshow',{persisted:true});
  const restored=requests.length;await m.select(a);assert.equal(requests.length,restored+1);
  assert.ok(requests.at(-1).url.endsWith('/listen'));
  m.setEnabled(false);await m.settled();await fire(window,'pagehide');
  P.writeSoundPrefs({on:true,volume:.7,music:true});await fire(window,'pageshow',{persisted:true});
  const count=requests.length;await m.select(a);assert.equal(requests.length,count);
 }finally{await m.dispose();}
});
await test('paused music keeps selection and position-only updates wait for renewal',async()=>{
 const p={},layout={markers:[{entity_id:'media_player.a',at:[0,0,4]}]},states={'media_player.a':{state:'playing',attributes:{media_title:'Song'}}};
 const {m}=make();requests=[];m.setEnabled(true);
 try{let rows=[];musicSources(p,layout,states,false,rows);await m.select(rows[0]);const version=rows[0].version;
  states['media_player.a'].attributes.media_position=20;states['media_player.a'].attributes.media_position_updated_at='later';
  states['media_player.a'].last_updated='later';rows=[];musicSources(p,layout,states,false,rows);
  assert.equal(rows[0].version,version);await m.select(rows[0]);assert.equal(requests.length,1);
  for(const state of ['paused','playing']){states['media_player.a'].state=state;rows=[];musicSources(p,layout,states,false,rows,'music:media_player.a');
   assert.equal(rows.length,1);assert.equal(rows[0].t,1);await m.select(rows[0]);}
  assert.equal(requests.length,3);assert.ok(requests.every(r=>r.url.endsWith('/listen')));
 }finally{await m.dispose();}
});
await test('a nearer paused room never takes selection, while a selected room holds through pause and resume',async()=>{
 const p={},layout={markers:[{entity_id:'media_player.a',at:[0,0,4]},{entity_id:'media_player.b',at:[30,0,4]}]};
 const states={'media_player.a':{state:'paused'},'media_player.b':{state:'playing'}};
 const {m}=make(),e=createSoundEngine({music:m,getPlan:()=>p});requests=[];m.setEnabled(true);await e.enable();
 try{const rows=[];musicSources(p,layout,states,false,rows);assert.deepEqual(rows.map(r=>r.entity_id),['media_player.b']);
  update(e,{layout,states});await m.settled();assert.equal(requests.at(-1).body.entity_id,'media_player.b');
  for(const [time,state] of [[5,'paused'],[10,'playing']]){e.context().currentTime=time;states['media_player.b'].state=state;
   update(e,{layout,states});await m.settled();assert.equal(e.stats().types.music,1);
   assert.equal(requests.at(-1).body.entity_id,'media_player.b');}
  assert.equal(requests.length,3);assert.ok(requests.every(r=>r.url.endsWith('/listen')));
  e.disable();await e.enable();states['media_player.b'].state='paused';
  update(e,{layout,states});await m.settled();assert.equal(e.stats().types.music,0,'a cleared selection cannot be taken by a paused room');
 }finally{e.dispose();await m.dispose();}
});
await test('cancel during lazy load never starts a copy',async()=>{
 let resolve;const loading=new Promise(r=>resolve=r);const ctx=new AudioContext();requests=[];
 const m=M.createMusicMirror({context:()=>ctx,send,logic:()=>loading});m.setEnabled(true);
 const pending=m.select(a);m.setEnabled(false);resolve(MusicLogic);await pending;await m.settled();
 assert.equal(requests.filter(r=>r.url.endsWith('/listen')).length,0);await m.dispose();
});
await test('mounted Sound always plays music; Environment toggles never stop it',async()=>{
 const {mountSound}=await import(file('static/twin/sound/mount.js'));
 const {PerspectiveCamera,Vector3}=await import('three');
 const root=document.createElement('fieldset');root.id='twin-modes';document.body.append(root);
 window.chfControlFetch=send;requests=[];P.writeSoundPrefs({on:false,envVolume:.5,env:false});
 const view={plan:{},tier:'low'},mount=mountSound(view),toggle=root.querySelector('[data-mode="sound"]');
 const {modeControlSections}=await import(file('static/twin/live/modes.js'));
 const camera=new PerspectiveCamera(),target=new Vector3(0,4*.3048,0);camera.position.set(0,4*.3048,0);
 const frame={states:{'media_player.a':{state:'playing'}},stale:false,weather:{},camera,target,seconds:0,
  layout:{markers:[{entity_id:'media_player.a',room:'living',at:[0,0,4]}]}};
 try{await click(toggle);const [env,,status]=modeControlSections(view)[0].key.content;mount.update(frame);for(let i=0;i<30&&!requests.length;i++)await new Promise(r=>setTimeout(r,5));
  assert.ok(requests.at(-1)?.url.endsWith('/listen'));
  assert.equal(status.textContent,'Test song · Test artist');
  await click(env);assert.equal(P.readSoundPrefs().env,true);assert.equal(requests.filter(r=>r.url.endsWith('/stop')).length,0);
  await click(env);assert.equal(P.readSoundPrefs().env,false);mount.update(frame);await new Promise(r=>setTimeout(r,10));assert.ok(requests.at(-1).url.endsWith('/listen'));
  await click(toggle);assert.ok(requests.at(-1).url.endsWith('/stop'));assert.equal(mount.stats().enabled,false);
 }finally{mount.stop();root.remove();delete window.chfControlFetch;}
});
await test('placed music sources share marker terrain position and exclude hidden players/stale state',()=>{
 const layout={markers:[{kind:'media_player',device_id:'one',entity_id:'media_player.a',room:'room',yard:true,at:[1,2,3]},
 {kind:'media_player',device_id:'two',entity_id:'media_player.hidden',at:[5,5,3]}]};
 const states={'media_player.a':{state:'playing',attributes:{media_title:'Song'}},'media_player.hidden':{state:'playing',attributes:{mass_player_id:'chauffeur-twin-other'}}};
 const p={},rows=[];musicSources(p,layout,states,false,rows);assert.equal(rows.length,1);assert.deepEqual(rows[0].at,[1,2,3]);
 assert.equal(rows[0].entity_id,'media_player.a');const version=rows[0].version;states['media_player.a'].attributes.media_title='Next';
 rows.length=0;musicSources(p,layout,states,false,rows);assert.notEqual(rows[0].version,version);
 rows.length=0;musicSources(p,layout,states,true,rows);assert.equal(rows.length,0);
});
await test('device chooses its live MA sibling per frame, with playing fallback and every id deduplicated',()=>{
 const sonos='media_player.pool_lounge',ma='media_player.pool_lounge_2';
 const p={},layout={devices:[{entity_id:sonos,entities:[sonos,ma,ma,'switch.crossfade'],room:'pool',at:[1,2,3]},
  {entity_id:ma,at:[4,5,6]}]},states={[sonos]:{state:'playing'},[ma]:{state:'playing',attributes:{mass_player_id:'RINCON_X'}}};
 let rows=[];musicSources(p,layout,states,false,rows);
 assert.equal(rows.length,1);assert.equal(rows[0].entity_id,ma);assert.equal(rows[0].id,'music:'+sonos);
 const source=rows[0],version=source.version;
 delete states[ma];rows=[];musicSources(p,layout,states,false,rows);
 assert.equal(rows.length,1);assert.equal(rows[0].entity_id,sonos);assert.equal(rows[0],source);
 assert.equal(rows[0].id,'music:'+sonos);assert.ok(rows[0].version>version);
 states[ma]={state:'playing',attributes:{mass_player_id:'RINCON_X'}};rows=[];musicSources(p,layout,states,false,rows);
 assert.equal(rows.length,1);assert.equal(rows[0].entity_id,ma,'cache does not pin entity choice');
 states[ma]={state:'playing',attributes:{mass_player_id:'chauffeur-twin-demo'}};rows=[];musicSources(p,layout,states,false,rows);
 assert.equal(rows[0].entity_id,sonos,'a twin is never preferred over the real playing speaker');
});
await test('idle MA sibling cannot hide the playing Sonos and paused preference changes retain stable selection',()=>{
 const sonos='media_player.pool_lounge',ma=sonos+'_2',p={},
  layout={devices:[{entity_id:sonos,entities:[ma],at:[1,2,3]}]},
  states={[sonos]:{state:'playing'},[ma]:{state:'idle',attributes:{mass_player_id:'RINCON_X'}}};
 let rows=[];musicSources(p,layout,states,false,rows);
 assert.equal(rows.length,1);assert.equal(rows[0].entity_id,sonos);
 const source=rows[0],id=source.id,version=source.version;
 states[sonos].state='paused';states[ma].state='paused';rows=[];musicSources(p,layout,states,false,rows,id);
 assert.equal(rows.length,1);assert.equal(rows[0],source);assert.equal(source.id,id);
 assert.equal(source.entity_id,ma);assert.ok(source.version>version);
});
await test('a playing speaker beats a paused MA sibling and a twin entity is never chosen',()=>{
 const sonos='media_player.pool_lounge',ma=sonos+'_2',twin='media_player.twin',p={},
  layout={devices:[{entity_id:twin,entities:[ma,sonos],at:[1,2,3]}]},
  states={[twin]:{state:'playing',attributes:{mass_player_id:'chauffeur-twin-pool'}},
   [ma]:{state:'paused',attributes:{mass_player_id:'RINCON_X'}},[sonos]:{state:'playing'}};
 let rows=[];musicSources(p,layout,states,false,rows);
 assert.equal(rows.length,1);assert.equal(rows[0].entity_id,sonos);
 states[ma].state='playing';rows=[];musicSources(p,layout,states,false,rows);
 assert.equal(rows[0].entity_id,ma);
});
await test('device falls back to a playing sibling when primary is idle and keeps the paused rule',()=>{
 const p={},layout={markers:[{entity_id:'media_player.idle',entities:['media_player.song'],at:[0,0,4]}]};
 const states={'media_player.idle':{state:'idle'},'media_player.song':{state:'playing'}};
 let rows=[];musicSources(p,layout,states,false,rows);assert.equal(rows[0].entity_id,'media_player.song');
 states['media_player.song'].state='paused';rows=[];musicSources(p,layout,states,false,rows);assert.equal(rows.length,0);
 musicSources(p,layout,states,false,rows,'music:media_player.idle');assert.equal(rows.length,1);
});
await test('an authored media fixture uses the visual emitter position instead of the fallback marker',()=>{
 const p={},layout={markers:[{entity_id:'media_player.a',at:[1,2,3]}],
  light_fixtures:{'media_player.a':[{id:'speaker',shape:'point',ref:'absolute',at:[9,8,7]}]}};
 const out=[];musicSources(p,layout,{'media_player.a':{state:'playing'}},false,out);
 assert.deepEqual(out[0].at,[9,8,7]);
 const onlyFixture={light_fixtures:layout.light_fixtures,devices:[{entity_id:'media_player.a',room:'room'}]};
 const standalone=[];musicSources({},onlyFixture,{'media_player.a':{state:'playing'}},false,standalone);
 assert.deepEqual(standalone[0].at,[9,8,7]);assert.equal(standalone[0].room,'room');
});
await test('a fixture on the second media entity supplies the whole device position once',()=>{
 const layout={devices:[{entity_id:'media_player.a',entities:['media_player.a_2'],at:[1,2,3]}],
  light_fixtures:{'media_player.a_2':[{id:'speaker',shape:'point',ref:'absolute',at:[9,8,7]}]}};
 const rows=[];musicSources({},layout,{'media_player.a':{state:'playing'}},false,rows);
 assert.equal(rows.length,1);assert.deepEqual(rows[0].at,[9,8,7]);
});
await test('engine picks one music room in the reserved slot and hands over with stereo panning',async()=>{
 const selections=[],voices=[];const music={select:s=>selections.push(s),createVoice(ctx,s){const output=ctx.createGain();const v={output,set(){},stop(){v.stopped=true;}};voices.push(v);return v;}};
 const e=createSoundEngine({music,getPlan:()=>({})});await e.enable();
 update(e,{machines:[a,b]});assert.equal(e.stats().types.music,1);assert.equal(selections.at(-1).id,a.id);
 const first=voices[0];e.context().currentTime=4;update(e,{machines:[a,b],listener:{...listener,position:[30*.3048,1.2192,0]}});
 assert.equal(selections.at(-1).id,b.id);assert.ok(first.stopped);assert.equal(e.stats().types.music,1);
 const ctx=e.context(),pan=ctx.nodes.filter(n=>n.kind==='stereo').at(-1);near(pan.pan.value,0);assert.equal(ctx.nodes.filter(n=>n.kind==='panner').length,0);
 e.disable();update(e,{machines:[a,b]});assert.equal(e.stats().types.music,0);assert.equal(selections.at(-1),null);
 e.disable();e.dispose();
});
await test('walls can make the farther room win, and music retains its reserved slot',async()=>{
 const selected=[],music={select:s=>selected.push(s),createVoice(ctx){return {output:ctx.createGain(),set(){},stop(){}};}};
 const p={buildings:[{id:'house',position:[0,0],levels:[{id:'L',elevation:0,ceiling:9}],
  walls:[{id:'wall',level:'L',from:[5,-20],to:[5,20]}],rooms:[]}]};
 const nearRoom={...a,at:[10,0,4]},farRoom={...b,at:[0,14,4]};const e=createSoundEngine({music,getPlan:()=>p});
 try{await e.enable();update(e,{machines:[nearRoom,farRoom]});assert.equal(selected.at(-1).id,farRoom.id);
  const loud=Array.from({length:12},(_,i)=>({id:'waterfall:'+i,type:'waterfall',at:[0,0,4],t:1,size_ft:1}));
  update(e,{machines:[...loud,nearRoom,farRoom]});assert.equal(selected.at(-1).id,farRoom.id);assert.equal(e.stats().types.music,1);
 }finally{e.dispose();}
});
await test('orbiting two music rooms respects four-second dwell for twenty seconds',async()=>{
 const chosen=[],music={select:s=>chosen.push(s?.id),createVoice(ctx){return {output:ctx.createGain(),set(){},stop(){}};}};
 const e=createSoundEngine({music,getPlan:()=>({})});await e.enable();let previous,changedAt=-4,handovers=0;
 try{for(let frame=0;frame<1200;frame++){const t=frame/60;e.context().currentTime=t;
   const x=15+8*Math.sin(t*8);update(e,{machines:[a,b],listener:{...listener,position:[x*.3048,1.2192,0]}});
   const current=chosen.at(-1);assert.ok(current);assert.equal(e.stats().types.music,1);
   if(previous&&current!==previous){assert.ok(t-changedAt>=4-1e-6);changedAt=t;handovers++;}
   else if(!previous)changedAt=t;previous=current;
  }assert.ok(handovers>0);assert.ok(handovers<=4);
 }finally{e.dispose();}
});
await test('music at the voice budget edge stays selected against small level changes',async()=>{
 const chosen=[],music={select:s=>chosen.push(s?.id),createVoice(ctx){return {output:ctx.createGain(),set(){},stop(){}};}};
 const {SOUND_TYPES}=await import(file('static/twin/sound/types.js'));
 const e=createSoundEngine({tier:'low',music,getPlan:()=>({})});await e.enable();
 const loud=Array.from({length:7},(_,i)=>({id:'waterfall:'+i,type:'waterfall',at:[0,0,4],t:1,size_ft:1}));
 const edge={id:'waterfall:edge',type:'waterfall',at:[0,0,4],t:0,size_ft:1};
 try{update(e,{machines:[...loud,a]});for(let i=0;i<1200;i++){e.context().currentTime=i/60;
   edge.t=SOUND_TYPES.music.level/SOUND_TYPES.waterfall.level*(i%2?1.05:.95);
   update(e,{machines:[...loud,a,edge]});assert.equal(chosen.at(-1),a.id);assert.equal(e.stats().voices,8);
  }
 }finally{e.dispose();}
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(output); sys.exit(code or 0)
