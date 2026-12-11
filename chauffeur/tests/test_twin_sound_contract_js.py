"""Twin sound contract (docs/design/twin-sounds.md): the types table and the
voice interface every voice in static/twin/sound/voices.js must keep."""
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

DRIVER = PRELUDE + r"""
const T=await import(file('static/twin/sound/types.js'));
const V=await import(file('static/twin/sound/voices.js'));
// A recording fake: enough Web Audio for voices to build, set and stop.
const param=v=>({value:v,calls:[],setTargetAtTime(x,t,c){this.calls.push(['target',x,t,c]);this.value=x;return this;},
 setValueAtTime(x,t){this.calls.push(['set',x,t]);this.value=x;return this;},
 linearRampToValueAtTime(x,t){this.calls.push(['linear',x,t]);this.value=x;return this;},
 exponentialRampToValueAtTime(x,t){this.calls.push(['exp',x,t]);this.value=x;return this;},cancelScheduledValues(){return this;}});
class Node{constructor(ctx,kind){this.ctx=ctx;this.kind=kind;this.out=[];ctx.nodes.push(this);}
 connect(n){this.out.push(n);if(n===this.ctx.destination)this.ctx.direct.push(this);return n;}disconnect(){this.out=[];}}
const makeCtx=()=>{const ctx={sampleRate:48000,currentTime:0,nodes:[],direct:[],destination:{kind:'destination'}};
 const node=(kind,extra)=>()=>Object.assign(new Node(ctx,kind),extra());
 Object.assign(ctx,{
  createGain:node('gain',()=>({gain:param(1)})),
  createBiquadFilter:node('biquad',()=>({type:'lowpass',frequency:param(350),Q:param(1),gain:param(0)})),
  createOscillator:node('osc',()=>({type:'sine',frequency:param(440),detune:param(0),setPeriodicWave(wave){this.wave=wave;},start(){},stop(){}})),
  createConstantSource:node('const',()=>({offset:param(1),start(){},stop(){}})),
  createBufferSource:node('buffer',()=>({buffer:null,loop:false,playbackRate:param(1),start(){},stop(){}})),
  createWaveShaper:node('shaper',()=>({curve:null,oversample:'none'})),
  createDelay:node('delay',()=>({delayTime:param(0)})),
  createStereoPanner:node('pan',()=>({pan:param(0)})),
  createChannelMerger:node('merge',()=>({})),
  createDynamicsCompressor:node('comp',()=>({threshold:param(-24),knee:param(30),ratio:param(12),attack:param(.003),release:param(.25)})),
  createBuffer:(channels,length,rate)=>{const data=[...Array(channels)].map(()=>new Float32Array(length));
   return {numberOfChannels:channels,length,sampleRate:rate,getChannelData:i=>data[i]};},
  createPeriodicWave:()=>({}),
 });return ctx;};
await test('types table: every type has ref, positional, indoor and a level in 0..1',()=>{
 const types=Object.entries(T.SOUND_TYPES);assert.ok(types.length>=14);
 for(const [name,row] of types){
  assert.equal(typeof row.positional,'boolean',name);assert.equal(typeof row.indoor,'boolean',name);
  assert.ok(row.level>0&&row.level<=1,name);assert.ok(row.positional?row.ref_ft>0:row.ref_ft===0,name);
 }
 assert.equal(T.SOUND_TYPES.rain.positional,false);assert.equal(T.SOUND_TYPES.wind.positional,false);
 for(const [type,ref_ft,indoor,level] of [['mower',6,false,.4],['garage_door',6,false,.45],['fan',4,true,.18],['hvac',5,true,.2]])
  assert.deepEqual(T.SOUND_TYPES[type],{ref_ft,positional:true,indoor,level});
 assert.deepEqual([...T.VOICE_PARAMS],['t','size_ft','roof','gust']);
});
await test('every type builds a voice with output, set and stop, never wired to the destination',()=>{
 for(const type of Object.keys(T.SOUND_TYPES)){
  const ctx=makeCtx(),voice=V.createVoice(ctx,type,{seed:3});
  assert.ok(voice.output instanceof Node,type);assert.equal(typeof voice.set,'function',type);assert.equal(typeof voice.stop,'function',type);
  voice.set({t:0});voice.set({t:.5,size_ft:3,roof:1,gust:.5},1);voice.set({});voice.stop(2);voice.stop(3);voice.set({t:1});
  assert.equal(ctx.direct.length,0,type+' connects to ctx.destination');
 }
});
await test('unknown types are refused',()=>{assert.throws(()=>V.createVoice(makeCtx(),'kazoo'));});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(output); sys.exit(code or 0)
