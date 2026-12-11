"""Run the real generated voices against a recording audio clock, without a browser."""
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

FAKE = r"""
const timers=new Map();let serial=0;
globalThis.setInterval=(fn,ms)=>{assert.equal(ms,50);const id=++serial;timers.set(id,fn);return id;};
globalThis.clearInterval=id=>timers.delete(id);
const param=v=>({value:v,calls:[],setTargetAtTime(v,t,c){this.value=v;this.calls.push([v,t,c]);},cancelScheduledValues(t){this.cancelledAt=t;}});
class Node {constructor(ctx,kind){this.ctx=ctx;this.kind=kind;this.out=[];this.disconnected=false;ctx.nodes.push(this);}
 connect(n){assert.notEqual(n,this.ctx.destination);this.out.push(n);return n;}
 disconnect(){this.disconnected=true;this.out=[];}
 start(...args){this.started=args;}stop(t){this.ends=t;}
 setPeriodicWave(wave){this.wave=wave;}}
function context(){const c={currentTime:0,sampleRate:48000,nodes:[],buffers:[],destination:{}};
 const make=(kind,attrs)=>Object.assign(new Node(c,kind),attrs);
 Object.assign(c,{
 createGain:()=>make('gain',{gain:param(1)}),
 createBiquadFilter:()=>make('filter',{frequency:param(350),Q:param(1)}),
 createWaveShaper:()=>make('shaper',{}),
 createOscillator:()=>make('osc',{frequency:param(440)}),
 createBufferSource:()=>make('buffer',{playbackRate:param(1)}),
 createPeriodicWave:(real,imag)=>({real,imag}),
 createBuffer:(channels,length,rate)=>{const rows=Array.from({length:channels},()=>new Float32Array(length));
  const b={length,sampleRate:rate,duration:length/rate,getChannelData:i=>rows[i]};c.buffers.push(b);return b;},
 });return c;}
function advance(c,n=1){for(let i=0;i<n;i++){c.currentTime+=.05;for(const fn of [...timers.values()])fn();
 for(const s of c.nodes)if(s.ends<=c.currentTime&&!s.ended){s.ended=true;s.onended?.();}}}
const grains=c=>c.nodes.filter(n=>n.kind==='buffer'&&!n.loop);
const {createVoice}=await import(file('static/twin/sound/voices.js'));
const {SOUND_TYPES}=await import(file('static/twin/sound/types.js'));
const grainTypes=['waterfall','sheer','fountain','deck_jet','bubbler','spa_jet','pool_surface','fire','rain'];
"""

DRIVER = PRELUDE + FAKE + r"""
await test('all types are silent but alive at zero; graph budget is at most 12',()=>{
 for(const type of Object.keys(SOUND_TYPES)){const c=context(),v=createVoice(c,type,{seed:8});
  assert.ok(c.nodes.length<=12,`${type}: ${c.nodes.length}`);console.log('VOICE_NODES',type,c.nodes.length);
  v.set({t:0});advance(c,10);assert.equal(grains(c).length,0,type);
  assert.equal(c.nodes[0].gain.value,0,type+' master must be silent');
  assert.equal(v.output.channelCount,SOUND_TYPES[type].positional?1:2,type);
  assert.equal(v.output.curve[2048],0,type+' zero must stay zero through normalization');
  assert.ok(v.output.curve.every(x=>Math.abs(x)<10**(-1/20)),type+' output ceiling');
  v.stop();advance(c,10);
  assert.ok(c.nodes.every(n=>n.disconnected),type);}
 assert.equal(timers.size,0);
});
await test('all grain types produce scheduled source/gain pairs at one',()=>{
 for(const type of grainTypes){const c=context(),v=createVoice(c,type,{seed:17});v.set({t:1});advance(c,100);
  assert.ok(grains(c).length>0,type);assert.ok(grains(c).every(g=>g.ends>g.started[0]),type);
  if(type!=='fire'&&type!=='rain')assert.ok(grains(c).every(g=>g.ends-g.started[0]<=.008001),type+' droplets exceed 8ms');
  assert.ok(grains(c).every(g=>g.out.length===0||g.out[0].kind==='gain'),type);v.stop();advance(c,10);}
});
await test('pump pitch rises; partial settings retain pitch and all updates ramp from when',()=>{
 const c=context(),v=createVoice(c,'pump');const fundamental=c.nodes.find(n=>n.kind==='osc');
 v.set({t:.2},1);const low=fundamental.frequency.value;v.set({size_ft:5},2);assert.equal(fundamental.frequency.value,low);
 v.set({t:1},3);assert.ok(fundamental.frequency.value>low);
 assert.equal(fundamental.frequency.calls.at(-1)[1],3);v.stop();advance(c,10);
});
await test('fire Poisson rate rises, gas has no crackle',()=>{
 const count=(type,t)=>{const c=context(),v=createVoice(c,type,{seed:28});v.set({t});advance(c,800);const n=grains(c).length;v.stop();advance(c,10);return n;};
 assert.ok(count('fire',1)>count('fire',.2)*2);assert.equal(count('gas_fire',1),0);
});
await test('roof darkens rain below 2kHz and gust changes modulation depth',()=>{
 const c=context(),v=createVoice(c,'rain');v.set({t:1,roof:0});const lowpass=c.nodes.find(n=>n.kind==='filter'&&n.type==='lowpass');
 const open=lowpass.frequency.value;v.set({roof:1},.5);assert.ok(lowpass.frequency.value<2000);assert.ok(lowpass.frequency.value<open);v.stop();advance(c,10);
 const w=context(),wind=createVoice(w,'wind');wind.set({t:1,gust:0});
 const lfo=w.nodes.find(n=>n.kind==='osc'),depth=lfo.out[0];const before=depth.gain.value;
 assert.ok(depth.out.every(p=>w.nodes.some(n=>n.kind==='gain'&&n.gain===p)));
 wind.set({gust:1});assert.ok(depth.gain.value>before);wind.stop();advance(w,10);
});
await test('stop is idempotent, clears timers, stops sources and eventually disconnects all nodes',()=>{
 for(const type of Object.keys(SOUND_TYPES)){const c=context(),v=createVoice(c,type);v.set({t:1});advance(c,10);v.stop(c.currentTime+.1);
 const count=c.nodes.length,automations=c.nodes.map(n=>n.gain?.calls.length);v.stop();v.set({t:1});advance(c,30);
 assert.equal(c.nodes.length,count,type);assert.ok(c.nodes.every(n=>n.disconnected),type);
 assert.ok(c.nodes.filter(n=>n.started).every(n=>Number.isFinite(n.ends)),type);
 assert.deepEqual(c.nodes.map(n=>n.gain?.calls.length),automations,type);}
 assert.equal(timers.size,0);
});
await test('future activation does not emit early, and zero stops new grains',()=>{
 const c=context(),v=createVoice(c,'rain');v.set({t:1},2);const master=c.nodes[0];
 v.set({roof:1},0);assert.equal(master.gain.calls.at(-1)[1],2,'roof must not bring forward future level automation');
 advance(c,10);assert.equal(grains(c).length,0);
 advance(c,40);assert.ok(grains(c).length>0);v.set({t:0});advance(c,5);const n=grains(c).length;advance(c,10);assert.equal(grains(c).length,n);v.stop();advance(c,10);
});
await test('same context shares its two buffers; seeds decorrelate looping offsets',()=>{
 const c=context(),a=createVoice(c,'waterfall',{seed:1}),count=c.buffers.length,first=c.nodes.find(n=>n.loop).started[1];
 const marker=c.nodes.length,b=createVoice(c,'waterfall',{seed:2});assert.equal(c.buffers.length,count);assert.ok(count<=2);
 assert.notEqual(c.nodes.slice(marker).find(n=>n.loop).started[1],first);a.stop();b.stop();advance(c,10);
});
await test('scheduled grains release both nodes during playback and retirement cancels future activation',()=>{
 const c=context(),v=createVoice(c,'rain');v.set({t:1});advance(c,400);
 assert.ok(c.nodes.filter(n=>!n.disconnected).length<90,'ended grains must not accumulate live nodes');
 v.set({t:1},30);v.stop(21);const master=c.nodes.find(n=>n.kind==='gain');assert.equal(master.gain.cancelledAt,21);
 advance(c,40);assert.ok(c.nodes.every(n=>n.disconnected));
});
await test('water height controls body darkness and splash; ignored sizes preserve level',()=>{
 const c=context(),v=createVoice(c,'waterfall');v.set({t:1,size_ft:1});
 const body=c.nodes.find(n=>n.kind==='filter'&&n.type==='lowpass'),hz=body.frequency.value,level=c.nodes[0].gain.value;
 v.set({size_ft:12});assert.ok(body.frequency.value<hz);assert.ok(c.nodes[0].gain.value>level);v.stop();advance(c,10);
 for(const type of ['pump','pool_surface','steam','mist','rain','wind']){const c=context(),v=createVoice(c,type);
  v.set({t:.5});const level=c.nodes[0].gain.value;v.set({size_ft:99});assert.equal(c.nodes[0].gain.value,level,type);v.stop();advance(c,10);}
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(output)
    sys.exit(code or 0)
