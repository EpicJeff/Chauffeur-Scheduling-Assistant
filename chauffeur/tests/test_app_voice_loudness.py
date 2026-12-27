"""Run the real player with deterministic media/context clocks and delayed decoding."""
import os
import pathlib
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = r"""
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const sleep = ms => new Promise(r => setTimeout(r, ms));
function buffer(values) { return {sampleRate: 1000, length: values.length, numberOfChannels: 1,
  getChannelData: () => Float32Array.from(values)}; }
function fresh({fallback=false, fail=false, late=false, offline=true, host=true}={}) {
  const log=[], levels=[]; let resolveDecode, end;
  const decoded=buffer(Array(500).fill(0).concat(Array(500).fill(.4)));
  const audio={currentTime: .7, pause(){}, set src(x){log.push('src');},
    play(){log.push('play'); if(fallback) return Promise.reject(Error('element'));
      setTimeout(()=>{log.push('playing'); this.onplaying();},0); return Promise.resolve();}};
  const ctx={state:'running', currentTime:10, destination:{}, resume:async()=>{},
    decodeAudioData:async()=>decoded, createBufferSource:()=>({connect(){},disconnect(){},stop(){},
      start(){end=()=>this.onended();}})};
  const w={document:{hidden:false,getElementById:()=>null,addEventListener(){}},
    navigator:{}, memberToken:()=> 'test', currentView:'myday', URL:{createObjectURL:()=> 'blob:test', revokeObjectURL(){}},
    fetch:async()=>({ok:true,blob:async()=>({arrayBuffer:async()=>{log.push('array');return new ArrayBuffer(1);}})}),
    setTimeout,clearTimeout,setInterval,clearInterval,performance,AbortController,DOMException,
    addEventListener(){}};
  w.window=w;
  if(offline) w.webkitOfflineAudioContext=class {decodeAudioData(){log.push('decode');
    if(fail) return Promise.reject(Error('bad'));
    if(late) return new Promise(r=>{resolveDecode=()=>r(decoded);}); return Promise.resolve(decoded);}};
  vm.runInNewContext(fs.readFileSync(process.argv[2],'utf8'),w);
  const v=w.ChauffeurPhoneVoice;
  v.token='test';v.player=audio;v.audioContext=ctx;v.turn={request_id:'r'};v.response={};
  v.host={isOpen:()=>true,status(){},...(host?{level:x=>levels.push(x)}:{})};
  v.speechResult=()=>{};
  return {v,w,log,levels,audio,ctx,end:()=>fallback?end():audio.onended(),resolve:()=>resolveDecode?.()};
}
(async()=>{
  const a=fresh();
  assert.equal(typeof a.v.loudnessLevels,'function');
  const list=await a.v.loudnessLevels(buffer(Array(500).fill(0).concat(Array(500).fill(.2))));
  assert.equal(list.length,50); assert.equal(list[0],0); assert(list[40]>.99);
  const p=a.v.play(); await sleep(80);
  assert.deepEqual(a.log.slice(0,3),['src','play','playing']);
  assert(a.log.indexOf('decode')>a.log.indexOf('playing'));assert(a.levels.some(x=>x>.9));
  a.end();await p; const n=a.levels.length;await sleep(50);assert.equal(a.levels.length,n);
  for(const opts of [{fail:true},{offline:false},{host:false},{late:true}]) {
    const b=fresh(opts), play=b.v.play();await sleep(60);
    b.v.generation++;b.v.releaseAudio();b.resolve();await sleep(60);assert.equal(b.levels.length,0);
    await play;
  }
  const c=fresh({fallback:true}), cp=c.v.play();await sleep(80);
  c.ctx.currentTime=10.7;await sleep(60); assert(c.levels.some(x=>x>.9));
  assert(!c.log.includes('decode'));c.end();await cp;
  const d=fresh({late:true}), dp=d.v.play();await sleep(30);d.v.stop(false);d.resolve();await dp;
  await sleep(50);assert.equal(d.levels.length,0);
  console.log('loudness: all passed');
})().catch(e=>{console.error(e);process.exit(1)});
"""
if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='loudness-') as tmp:
        script = pathlib.Path(tmp) / 'test.js'
        script.write_text(SCRIPT, encoding='utf-8')
        p = subprocess.run(['node', str(script), str(ROOT / 'static/app_voice.js')], capture_output=True, text=True, timeout=20)
        print(p.stdout, p.stderr)
        assert p.returncode == 0
