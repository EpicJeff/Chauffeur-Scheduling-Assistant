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
await test('music preferences default on, load and save independently of Sound',()=>{
 stored.clear();assert.equal(P.readSoundPrefs().music,true);P.writeSoundPrefs({on:true,volume:.3,music:false});
 assert.deepEqual(P.readSoundPrefs(),{on:true,volume:.3,music:false});
 assert.equal(stored.get('chf.twin.soundMusic'),'off');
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
await test('handover uses the same player, ramps both paths and stops on Music/Sound off and hidden',async()=>{
 players=[];requests=[];const {ctx,m}=make();m.setEnabled(true);
 const first=m.createVoice(ctx,a);first.set({t:1});await m.select(a);
 const second=m.createVoice(ctx,b);second.set({t:1});first.stop(ctx.currentTime);await m.select(b);
 assert.equal(players.length,1);assert.equal(requests.at(-1).body.room,'b');
 assert.ok(first.output.gain.calls.some(c=>c[0]===0&&c[2]===.3));assert.ok(second.output.gain.calls.some(c=>c[0]===1&&c[2]===.3));
 m.setEnabled(false);await m.settled();assert.ok(requests.at(-1).url.endsWith('/stop'));
 m.setEnabled(true);await m.select(a);document.hidden=true;fire(document,'visibilitychange');await m.settled();
 assert.ok(requests.at(-1).url.endsWith('/stop'));document.hidden=false;fire(document,'visibilitychange');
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
await test('cancel during lazy load never starts a copy',async()=>{
 let resolve;const loading=new Promise(r=>resolve=r);const ctx=new AudioContext();requests=[];
 const m=M.createMusicMirror({context:()=>ctx,send,logic:()=>loading});m.setEnabled(true);
 const pending=m.select(a);m.setEnabled(false);resolve(MusicLogic);await pending;await m.settled();
 assert.equal(requests.filter(r=>r.url.endsWith('/listen')).length,0);await m.dispose();
});
await test('mounted Music and Sound buttons stop copies and save the preference',async()=>{
 const {mountSound}=await import(file('static/twin/sound/mount.js'));
 const {PerspectiveCamera,Vector3}=await import('three');
 const root=document.createElement('fieldset');root.id='twin-sound';document.body.append(root);
 for(const [tag,id] of [['button','twin-sound-toggle'],['label','twin-sound-volume-label'],['input','twin-sound-volume'],
  ['button','twin-sound-music'],['output','twin-sound-music-status']]){const el=document.createElement(tag);el.id=id;root.append(el);}
 window.chfControlFetch=send;requests=[];P.writeSoundPrefs({on:false,volume:.7,music:true});
 const mount=mountSound({plan:{},tier:'low'}),toggle=root.querySelector('#twin-sound-toggle'),music=root.querySelector('#twin-sound-music');
 const camera=new PerspectiveCamera(),target=new Vector3(0,4*.3048,0);camera.position.set(0,4*.3048,0);
 const frame={states:{'media_player.a':{state:'playing'}},stale:false,weather:{},camera,target,seconds:0,
  layout:{markers:[{entity_id:'media_player.a',room:'living',at:[0,0,4]}]}};
 try{await click(toggle);mount.update(frame);for(let i=0;i<30&&!requests.length;i++)await new Promise(r=>setTimeout(r,5));
  assert.ok(requests.at(-1)?.url.endsWith('/listen'));
  assert.equal(root.querySelector('#twin-sound-music-status').textContent,'Test song · Test artist');
  await click(music);assert.equal(P.readSoundPrefs().music,false);assert.ok(requests.at(-1).url.endsWith('/stop'));
  await click(music);mount.update(frame);await new Promise(r=>setTimeout(r,10));assert.ok(requests.at(-1).url.endsWith('/listen'));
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
await test('an authored media fixture uses the visual emitter position instead of the fallback marker',()=>{
 const p={},layout={markers:[{entity_id:'media_player.a',at:[1,2,3]}],
  light_fixtures:{'media_player.a':[{id:'speaker',shape:'point',ref:'absolute',at:[9,8,7]}]}};
 const out=[];musicSources(p,layout,{'media_player.a':{state:'playing'}},false,out);
 assert.deepEqual(out[0].at,[9,8,7]);
 const onlyFixture={light_fixtures:layout.light_fixtures,devices:[{entity_id:'media_player.a',room:'room'}]};
 const standalone=[];musicSources({},onlyFixture,{'media_player.a':{state:'playing'}},false,standalone);
 assert.deepEqual(standalone[0].at,[9,8,7]);assert.equal(standalone[0].room,'room');
});
await test('engine picks only loudest music in the common budget and hands over with wall/distance panning',async()=>{
 const selections=[],voices=[];const music={select:s=>selections.push(s),createVoice(ctx,s){const output=ctx.createGain();const v={output,set(){},stop(){v.stopped=true;}};voices.push(v);return v;}};
 const e=createSoundEngine({music,getPlan:()=>({})});await e.enable();e.setMusicEnabled(true);
 update(e,{machines:[a,b]});assert.equal(e.stats().types.music,1);assert.equal(selections.at(-1).id,a.id);
 const first=voices[0];update(e,{machines:[a,b],listener:{...listener,position:[30*.3048,1.2192,0]}});
 assert.equal(selections.at(-1).id,b.id);assert.ok(first.stopped);assert.equal(e.stats().types.music,1);
 const ctx=e.context(),pan=ctx.nodes.filter(n=>n.kind==='panner').at(-1);near(pan.refDistance,6*.3048);near(pan.positionX.value,30*.3048);
 e.setMusicEnabled(false);update(e,{machines:[a,b]});assert.equal(e.stats().types.music,0);assert.equal(selections.at(-1),null);
 e.disable();e.dispose();
});
await test('walls can make the farther room win, and generated voices can displace music from the budget',async()=>{
 const selected=[],music={select:s=>selected.push(s),createVoice(ctx){return {output:ctx.createGain(),set(){},stop(){}};}};
 const p={buildings:[{id:'house',position:[0,0],levels:[{id:'L',elevation:0,ceiling:9}],
  walls:[{id:'wall',level:'L',from:[5,-20],to:[5,20]}],rooms:[]}]};
 const nearRoom={...a,at:[10,0,4]},farRoom={...b,at:[0,14,4]};const e=createSoundEngine({music,getPlan:()=>p});
 try{await e.enable();update(e,{machines:[nearRoom,farRoom]});assert.equal(selected.at(-1).id,farRoom.id);
  const loud=Array.from({length:12},(_,i)=>({id:'pump:'+i,type:'pump',at:[0,0,4],t:1,size_ft:1}));
  update(e,{machines:[...loud,nearRoom,farRoom]});assert.equal(selected.at(-1),null);assert.equal(e.stats().types.music,0);
 }finally{e.dispose();}
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(output); sys.exit(code or 0)
