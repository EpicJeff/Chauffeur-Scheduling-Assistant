"""Run the real generated voices against a recording audio clock, without a browser."""
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

FAKE = r"""
const timers=new Map();let serial=0;
globalThis.setInterval=(fn,ms)=>{assert.equal(ms,50);const id=++serial;timers.set(id,fn);return id;};
globalThis.clearInterval=id=>timers.delete(id);
const param=v=>({value:v,calls:[],setTargetAtTime(v,t,c){this.value=v;this.calls.push([v,t,c]);},cancelScheduledValues(t){this.cancelledAt=t;}});
class Node {constructor(ctx,kind){this.ctx=ctx;this.kind=kind;this.out=[];this.edges=[];this.disconnected=false;ctx.nodes.push(this);}
 connect(n,output=0,input=0){assert.ok(n!==this.ctx.destination||(this.ctx.allowOutput&&this.kind==='shaper'));this.out.push(n);this.edges.push({node:n,output,input});return n;}
 disconnect(){this.disconnected=true;this.out=[];}
 start(...args){this.started=args;}stop(t){this.ends=t;}
 setPeriodicWave(wave){this.wave=wave;}}
function context(){const c={currentTime:0,sampleRate:48000,nodes:[],buffers:[],destination:{}};
 const make=(kind,attrs)=>Object.assign(new Node(c,kind),attrs);
 Object.assign(c,{
 createGain:()=>make('gain',{gain:param(1)}),
 createBiquadFilter:()=>make('filter',{frequency:param(350),Q:param(1)}),
 createWaveShaper:()=>make('shaper',{}),
 createChannelMerger:channels=>make('merger',{channels}),
 createOscillator:()=>make('osc',{frequency:param(440)}),
 createBufferSource:()=>make('buffer',{playbackRate:param(1)}),
 createPeriodicWave:(real,imag,options)=>({real,imag,options}),
 createBuffer:(channels,length,rate)=>{const rows=Array.from({length:channels},()=>new Float32Array(length));
  const b={length,sampleRate:rate,duration:length/rate,getChannelData:i=>rows[i]};c.buffers.push(b);return b;},
 });return c;}
function advance(c,n=1){for(let i=0;i<n;i++){c.currentTime+=.05;for(const fn of [...timers.values()])fn();
 for(const s of c.nodes)if(s.ends<=c.currentTime&&!s.ended){s.ended=true;s.onended?.();}}}
const grains=c=>c.nodes.filter(n=>n.kind==='buffer'&&!n.loop);
registerHooks({load(url,ctx,next){const result=next(url,ctx);if(url===file('static/twin/sound/voices.js'))return {...result,source:String(result.source).replace('    output,', '    output, timeline,')};return result;}});
const {createVoice}=await import(file('static/twin/sound/voices.js'));
const {SOUND_TYPES}=await import(file('static/twin/sound/types.js'));
// External music is covered by the MediaStream harness, not synthesis probes.
const generatedTypes=Object.keys(SOUND_TYPES).filter(type=>!SOUND_TYPES[type].external);
const grainTypes=['waterfall','sheer','fountain','deck_jet','bubbler','spa_jet','pool_surface','fire','rain','garage_door'];
"""

DRIVER = PRELUDE + FAKE + r"""
await test('all types are silent but alive at zero; graph budget is at most 12',()=>{
 for(const type of generatedTypes){const c=context(),v=createVoice(c,type,{seed:8});
  assert.ok(c.nodes.length<=12,`${type}: ${c.nodes.length}`);console.log('VOICE_NODES',type,c.nodes.length);
  v.set({t:0});advance(c,10);assert.equal(grains(c).length,0,type);
  assert.equal(c.nodes[0].gain.value,0,type+' master must be silent');
  assert.equal(v.output.channelCount,SOUND_TYPES[type].positional?1:2,type);
  assert.equal(v.output.curve[2048],0,type+' zero must stay zero through normalization');
  assert.ok(v.output.curve.every(x=>Math.abs(x)<10**(-1/20)),type+' output ceiling');
  v.stop();advance(c,30);
  assert.ok(c.nodes.every(n=>n.disconnected),type);}
 assert.equal(timers.size,0);
});
await test('all grain types produce scheduled source/gain pairs at one',()=>{
 for(const type of grainTypes){const c=context(),v=createVoice(c,type,{seed:17});v.set({t:1});advance(c,100);
  assert.ok(grains(c).length>0,type);assert.ok(grains(c).every(g=>g.ends>g.started[0]),type);
  if(!['fire','rain','garage_door'].includes(type))assert.ok(grains(c).every(g=>g.ends-g.started[0]<=.008001),type+' droplets exceed 8ms');
  assert.ok(grains(c).every(g=>g.out.length===0||g.out[0].kind==='gain'),type);v.stop();advance(c,10);}
});
await test('pump pitch rises; partial settings retain pitch and all updates ramp from when',()=>{
 const c=context(),v=createVoice(c,'pump');const fundamental=c.nodes.find(n=>n.kind==='osc');
 v.set({t:.2},1);const low=fundamental.frequency.value;v.set({size_ft:5},2);assert.equal(fundamental.frequency.value,low);
 v.set({t:1},3);assert.ok(fundamental.frequency.value>low);
 assert.equal(fundamental.frequency.calls.at(-1)[1],3);v.stop();advance(c,10);
});
await test('machine motors, blade modulation, vent swell and seeded chain rattle',()=>{
 const m=context(),mower=createVoice(m,'mower');const motor=m.nodes.find(n=>n.kind==='osc');
 mower.set({t:0});assert.equal(motor.frequency.value,160);mower.set({t:1});assert.equal(motor.frequency.value,220);
 assert.ok(motor.wave.imag.length>=4);assert.ok(m.nodes.some(n=>n.kind==='osc'&&n.frequency.value>=3&&n.frequency.value<=5));
 assert.ok(m.nodes.some(n=>n.type==='bandpass'&&n.frequency.value===1500&&n.Q.value===1));mower.stop();advance(m,10);
 const f=context(),fan=createVoice(f,'fan');const blade=f.nodes.find(n=>n.kind==='osc');
 fan.set({t:.25});assert.equal(blade.frequency.value,6);fan.set({t:1});assert.equal(blade.frequency.value,12);
 assert.ok(f.nodes.some(n=>n.type==='lowpass'&&n.frequency.value===700));fan.stop();advance(f,10);
  const h=context(),hvac=createVoice(h,'hvac');hvac.set({t:1},2);assert.deepEqual(h.nodes[0].gain.calls.at(-1),[1,2,1.5]);
   hvac.stop(.1);assert.deepEqual(h.nodes[0].gain.calls.at(-1),[0,.1,.2]);
   const tau=h.nodes[0].gain.calls.at(-1)[2];
   assert.ok(Math.exp(-1.2/tau)<.0025,'vent tail falls to e^-6 before the cut');
  assert.ok(h.nodes.filter(n=>n.started).every(n=>Math.abs(n.ends-1.3)<1e-6));
  advance(h,10);assert.ok(h.nodes.some(n=>!n.disconnected),'vent release survives half a second');advance(h,20);
  assert.ok(h.nodes.every(n=>n.disconnected));
 const chain=seed=>{const c=context(),v=createVoice(c,'garage_door',{seed});v.set({t:1});advance(c,100);
  assert.equal(c.nodes[0].gain.calls.at(-1)[2],.15);const g=grains(c);assert.ok(g.length>=65&&g.length<=90);
  assert.ok(c.nodes.some(n=>n.type==='sawtooth'&&n.frequency.value===95));
  assert.ok(c.nodes.some(n=>n.type==='highpass'&&n.frequency.value===2000));
  const times=g.map(n=>n.started[0]);v.set({t:0});advance(c,4);const count=grains(c).length;advance(c,10);assert.equal(grains(c).length,count);
  v.stop();advance(c,10);return times;};
 assert.deepEqual(chain(8),chain(8));assert.notDeepEqual(chain(8),chain(9));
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
 for(const type of generatedTypes){const c=context(),v=createVoice(c,type);v.set({t:1});advance(c,10);v.stop(c.currentTime+.1);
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
await test('100 identical or clamped-equivalent sets add no automation or nodes on every type',()=>{
 for(const type of generatedTypes){const c=context(),v=createVoice(c,type);
  v.set({t:1,size_ft:8,roof:1,gust:1});
  const params=c.nodes.flatMap(n=>Object.values(n).filter(p=>p?.calls));
  const calls=params.map(p=>p.calls.length),count=c.nodes.length;
  for(let i=0;i<100;i++)v.set({t:2,size_ft:8,roof:2,gust:2},i);
  assert.deepEqual(params.map(p=>p.calls.length),calls,type);assert.equal(c.nodes.length,count,type);
  v.stop();advance(c,10);}
});
await test('updates only target parameters whose controls changed',()=>{
 const c=context(),v=createVoice(c,'spa_jet');v.set({t:.5,size_ft:3});
 const body=c.nodes.find(n=>n.kind==='filter'&&n.type==='lowpass');
 const lfo=c.nodes.find(n=>n.kind==='osc'),splash=c.nodes.find(n=>n.kind==='filter'&&n.type==='highpass');
 const bodyCalls=body.frequency.calls.length,lfoCalls=lfo.frequency.calls.length;
 v.set({t:1});assert.equal(body.frequency.calls.length,bodyCalls);
 const splashCalls=splash.frequency.calls.length;v.set({size_ft:8});
 assert.equal(lfo.frequency.calls.length,lfoCalls+1);assert.equal(splash.frequency.calls.length,splashCalls+1);
 v.stop();advance(c,10);
});
await test('an earlier size update preserves future level and splash automation',()=>{
 for(const type of ['fire','waterfall']){const c=context(),v=createVoice(c,type);
  v.set({t:1},2);v.set({size_ft:8},0);const master=c.nodes[0];
  assert.ok(master.gain.calls.every(([value,when])=>when>=2||value===0),type+' opened before t changed');
  assert.ok(master.gain.calls.some(([value,when])=>when===2&&value>0),type+' lost future activation');
  if(type==='waterfall'){
   const splash=c.nodes.find(n=>n.kind==='filter'&&n.type==='highpass');
   assert.ok(splash.frequency.calls.some(([value,when])=>when===0&&Math.abs(value-(5000-2500*8/12))<1e-6));
   assert.ok(splash.frequency.calls.some(([value,when])=>when===2&&Math.abs(value-(5000-2500*8/12-700))<1e-6));
  }
  v.stop();advance(c,10);}
});
await test('no-op compares against latest scheduled value per key, not the last call',()=>{
 const c=context(),v=createVoice(c,'pump');v.set({t:1},2);v.set({t:0},0);v.set({t:0},3);
 assert.ok(c.nodes[0].gain.calls.some(([value,when])=>when===3&&value===0));
 v.stop();advance(c,10);
});
await test('200 updates at a frozen clock merge into one pending timeline entry',()=>{
 const c=context(),v=createVoice(c,'waterfall');
 for(let i=0;i<200;i++)v.set({t:(i+1)/200,size_ft:4+i/100},0);
 assert.equal(v.timeline.length,1);assert.equal(v.timeline[0].params.t,1);assert.equal(v.timeline[0].params.size_ft,5.99);
 v.stop();advance(c,10);
});
await test('rain routes fifty grains to both seeded stereo sides with source plus gain only',()=>{
 const route=seed=>{const c=context(),v=createVoice(c,'rain',{seed}),persistent=c.nodes.length;
  assert.ok(persistent<=11);v.set({t:1,roof:1});
  while(grains(c).length<50)advance(c);
  const sides=grains(c).slice(0,50).map(g=>{
   const amp=g.edges[0].node,band=amp.edges[0].node,edge=band.edges[0];
   assert.equal(amp.kind,'gain');assert.equal(band.kind,'filter');assert.equal(edge.node.kind,'merger');
   assert.equal(edge.node.channels,2);return edge.input;
  });
  assert.deepEqual([...new Set(sides)].sort(),[0,1]);
  assert.equal(c.nodes.length,persistent+2*grains(c).length);
  v.stop();advance(c,10);return sides;};
 assert.deepEqual(route(12),route(12));assert.notDeepEqual(route(12),route(13));
});
await test('ceiling has unity slope through 0.8 and a smooth bounded knee with 2x oversampling',()=>{
 const c=context(),v=createVoice(c,'pump'),curve=v.output.curve;
 assert.equal(v.output.oversample,'2x');
 const dx=2/(curve.length-1),middle=(curve.length-1)/2;
 const slope=(curve[middle+1]-curve[middle-1])/(2*dx);assert.ok(Math.abs(slope-1)<.02);
 for(let i=0;i<curve.length;i++){
  const x=i*dx-1;assert.ok(Math.abs(curve[i])<=.88);
  if(Math.abs(x)<=.8)assert.ok(Math.abs(curve[i]-x)<1e-6);
  if(i)assert.ok(curve[i]>=curve[i-1]&&curve[i]-curve[i-1]<=dx*1.02);
 }
 v.stop();advance(c,10);
});
await test('sheer is narrow; wind sums two independently phased non-integer-rate gust LFOs',()=>{
 const c=context(),v=createVoice(c,'sheer');
 const splash=c.nodes.find(n=>n.kind==='filter'&&n.type==='bandpass');assert.ok(splash.Q.value>=1.5&&splash.Q.value<=2);
 v.stop();advance(c,10);
 const w=context(),wind=createVoice(w,'wind',{seed:8});assert.ok(w.nodes.length<=12);
 const lfos=w.nodes.filter(n=>n.kind==='osc');assert.equal(lfos.length,2);
 assert.notDeepEqual(lfos[0].wave,lfos[1].wave);
 wind.set({gust:0});const rate=lfos[0].frequency.value,depth=lfos[0].out[0].gain.value;
 wind.set({gust:1});assert.ok(lfos[0].frequency.value>rate);assert.ok(lfos[0].out[0].gain.value>depth);
 assert.ok(Math.abs(lfos[1].frequency.value/lfos[0].frequency.value-1.618)<1e-6);
 assert.equal(lfos[0].out[0],lfos[1].out[0],'sum LFOs through shared depth gain');
 wind.stop();advance(w,10);
});
await test('pump keeps motor range and carries stronger 3x/5x plus bandpassed mid noise',()=>{
 const c=context(),v=createVoice(c,'pump'),oscs=c.nodes.filter(n=>n.kind==='osc');
 v.set({t:1});assert.equal(oscs[0].frequency.value,120);v.set({t:0});assert.equal(oscs[0].frequency.value,50);
 assert.equal(oscs.length,1);const wave=oscs[0].wave;
 assert.deepEqual(Array.from(wave.real),[0,0,0,0,0,0]);
 for(const [i,value] of [[1,.28],[2,.09],[3,.13],[4,0],[5,.09]])assert.ok(Math.abs(wave.imag[i]-value)<1e-6);
 assert.equal(wave.options.disableNormalization,true);
 const band=c.nodes.find(n=>n.kind==='filter'&&n.type==='bandpass');assert.ok(band.frequency.value>=800&&band.frequency.value<=1500);
 assert.ok(c.nodes.find(n=>n.loop).out.includes(band));assert.equal(band.out[0].kind,'gain');assert.equal(band.out[0].gain.value,.5);assert.ok(c.nodes.length<=12);
 v.stop();advance(c,10);
});
await test('cost harness renders 10s per type plus the eight-voice mix without suspending',async()=>{
 const rendered=[];
 globalThis.OfflineAudioContext=class {
  constructor(channels,length,rate){const c=context();c.allowOutput=true;
   c.suspend=()=>{throw Error('cost mode must not suspend');};c.resume=c.suspend;
   c.startRendering=async()=>{rendered.push(c);return null;};
   assert.equal(length,10*rate);return c;
  }
 };
 registerHooks({resolve(spec,ctx,next){
  if(ctx.parentURL===file('tests/twin_sound_render.mjs')&&['./voices.js','./types.js'].includes(spec))
   return {url:file('static/twin/sound/'+spec.slice(2)),shortCircuit:true};
  return next(spec,ctx);
 }});
 const {renderCost}=await import(file('tests/twin_sound_render.mjs'));
 const results=await renderCost();assert.equal(results.length,generatedTypes.length+1);assert.equal(rendered.length,results.length);
 for(let i=0;i<results.length;i++){
  const result=results[i],c=rendered[i];assert.equal(result.duration,10);assert.equal(result.t,1);
  assert.ok(Number.isFinite(result.wall_ms)&&result.wall_ms>=0);assert.ok(Number.isFinite(result.setup_ms));
  assert.equal(c.currentTime,0,'prescheduling must not mutate the real context clock');
  if(grainTypes.includes(result.type)||result.type==='mix_8')
   assert.ok(grains(c).some(g=>g.started[0]>9.5),result.type+' grains must span the render');
 }
 assert.deepEqual(results.at(-1).types,['pump','pool_surface','waterfall','fire','rain','wind','fountain','spa_jet']);
 assert.equal(rendered.at(-1).nodes.filter(n=>n.kind==='shaper').length,8);
 assert.equal(timers.size,0,'harness must restore and clear timers');
});
await test('live cost steps every 50ms with 100ms lookahead and subtracts a matching silent gain baseline',async()=>{
 const rendered=[];
 globalThis.OfflineAudioContext=class {
  constructor(channels,length,rate){const c=context();c.allowOutput=true;c.channels=channels;c.gates=[];
   const gain=c.createGain;c.createGain=()=>{const n=gain();const connect=n.connect;n.connect=function(node){if(node===c.destination){this.out.push(node);return node;}return connect.call(this,node);};return n;};
   c.suspend=time=>new Promise(done=>c.gates.push({time,done}));c.resume=async()=>{};
   c.startRendering=async()=>{rendered.push(c);
    for(const {time,done} of c.gates){c.currentTime=time;done();await Promise.resolve();await Promise.resolve();
     assert.ok(grains(c).every(g=>g.started[0]<=time+.100001),'only live lookahead may be scheduled');
     for(const n of c.nodes)if(n.ends<=time&&!n.ended){n.ended=true;n.onended?.();}
    }return null;};
   assert.equal(length,10*rate);return c;
  }
 };
 const {renderCostLive}=await import(file('tests/twin_sound_render.mjs'));
 const results=await renderCostLive();assert.equal(results.length,generatedTypes.length+1);assert.equal(rendered.length,results.length*2);
 for(let i=0;i<results.length;i++){
  const baseline=rendered[2*i],live=rendered[2*i+1],result=results[i];
  assert.equal(baseline.nodes.length,1);assert.equal(baseline.nodes[0].kind,'gain');assert.equal(baseline.nodes[0].gain.value,0);
  assert.equal(live.channels,baseline.channels);assert.equal(live.gates.length,199);assert.equal(baseline.gates.length,199);
  assert.equal(result.wall_ms,result.render_wall_ms-result.baseline_wall_ms);
  if(grainTypes.includes(result.type)||result.type==='mix_8')assert.ok(grains(live).some(g=>g.started[0]>9.5));
 }
 assert.deepEqual(results.at(-1).types,['pump','pool_surface','waterfall','fire','rain','wind','fountain','spa_jet']);
 assert.equal(timers.size,0);
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(output)
    sys.exit(code or 0)
