"""Cooked file worker, strict compression limits and timer-free sum slices."""
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_twin_baked_layout_js import PREFIX, ROOT
from twin_editor_dom import run_node
from services import twin_cooked_format as F

SCRIPT = r"""
const F=await import(file('static/twin/cooked/format.js'));
const {loadFile,unpackFile,boundedBody,plainFileLoader}=await import(file('static/twin/cooked/load_core.js'));
const {installLoadWorker}=await import(file('static/twin/cooked/load_worker.js'));
const {loadCooked,workerFileLoader,fileAddress,messages}=await import(file('static/twin/cooked/loader.js'));
const {createSumLoop}=await import(file('static/twin/cooked/sum_loop.js'));
assert.equal(typeof CompressionStream,'function'); assert.equal(typeof DecompressionStream,'function');
const raw=new Uint8Array(100000).fill(7);
const zipped=new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(new CompressionStream('gzip'))).arrayBuffer());
const row={id:F.sha256(zipped),bytes:zipped.length,gzip:true,unpacked:raw.length};
assert.deepEqual(await unpackFile(row,zipped),raw);
for(const n of [raw.length-1,raw.length+1]) await assert.rejects(()=>unpackFile({...row,unpacked:n},zipped));
await assert.rejects(()=>unpackFile({...row,id:'0'.repeat(64)},zipped));
let reads=0,cancelled=0;
const stream=new ReadableStream({pull(c){reads++;c.enqueue(new Uint8Array(8));},cancel(){cancelled++;}},{highWaterMark:0});
await assert.rejects(()=>boundedBody(stream,4)); assert.equal(reads,1); assert.equal(cancelled,1,'overflow cancels before another chunk');

// One actual worker handler, including its transfer list. The receiving end
// structured-clones exactly as a browser does, detaching the sending buffers.
let requestCount=0,active=0,peak=0,requests=[],failAddress=null;
const sources=new Map();
const fetchFile=async(address,{signal}={})=>{
 requestCount++;requests.push(address);active++;peak=Math.max(peak,active);
 try {await new Promise(r=>setTimeout(r,0));signal?.throwIfAborted();return new Response(sources.get(address),{status:address===failAddress?500:200});}
 finally {active--;}
};
let terminations=0,transferred=0;
class FakeWorker {
 constructor(url,options){assert(String(url).endsWith('/cooked/load_worker.js'));assert.equal(options.type,'module');
  this.closed=false;this.scope={postMessage:(data,transfer=[])=>{
   const result=structuredClone(data,{transfer});for(const b of transfer){assert.equal(b.byteLength,0);transferred++;}
   queueMicrotask(()=>{if(!this.closed)this.onmessage?.({data:result});});
  }};installLoadWorker(this.scope,{fetch:fetchFile});
 }
 postMessage(data){queueMicrotask(()=>{if(!this.closed)this.scope.onmessage({data});});}
 terminate(){this.closed=true;terminations++;this.scope.onmessage({data:{type:'cancel'}});}
}
const address='http://test/ingress/token/file?sign=in';
sources.set(address,raw);
const types=[Float32Array,Uint32Array,Int32Array,Uint16Array,Int16Array,Uint8Array,Int8Array];
const buffer=new Uint8Array(256),ranges=[];
for(const [i,Type]of types.entries()){
 const a=new Type([1,2,3,4]);buffer.set(new Uint8Array(a.buffer),i*32);
 ranges.push({file:F.sha256(buffer),type:Type.name,offset:i*32,length:4,itemSize:1,normalized:false});
}
const id=F.sha256(buffer);for(const a of ranges)a.file=id;
sources.set(address,buffer);
const transport=workerFileLoader({WorkerClass:FakeWorker});
const output=await transport.load({file:{id,bytes:256,gzip:false,unpacked:256},address,ranges});
for(const [i,[,a]]of output.arrays.entries()){assert.deepEqual(a,new types[i]([1,2,3,4]));assert.deepEqual(new Uint8Array(a.buffer),buffer.slice(i*32,i*32+a.byteLength));}
const floatBits=new Uint32Array([0x7fc12345,0x80000000,0x3f800000]),floatBytes=new Uint8Array(floatBits.buffer);sources.set('float-bits',floatBytes);
const floatId=F.sha256(floatBytes),floatResult=await transport.load({file:{id:floatId,bytes:12,gzip:false,unpacked:12},address:'float-bits',ranges:[{file:floatId,type:'Float32Array',offset:0,length:3,itemSize:1,normalized:false}]});
assert.deepEqual(new Uint32Array(floatResult.arrays[0][1].buffer),floatBits,'NaN payloads and negative zero keep their bits');
assert.equal(transferred,8);assert(requests.includes(address));transport.dispose();
assert.equal(fileAddress('api/file',{base:'/ingress/x/',pageURL:'http://test/ingress/x/page',auth:u=>u+'?signed=1'}),'http://test/ingress/x/api/file?signed=1');

const pack=F.createPacker({chunkBytes:64});
const scene={version:2,views:[{name:'overview',camera:{position:[0,0,3],target:[0,0,0],up:[0,1,0],fov:40,near:.1,far:100},limits:{}}],
 geometries:Array.from({length:9},(_,i)=>({attributes:{position:pack.array(new Float32Array(18).fill(i+1),{itemSize:3})}})),
 textures:[],materials:[],draws:[],bindings:{},light:{},report:[{draws:0,triangles:0,left:[]}]};
const packed=await pack.finish(scene,{baked:'a'.repeat(32),round:1});
for(const [key,value]of packed.files)sources.set('signed:'+key,value);
const api=async()=>Response.json(packed.cook),progress=[];
const loader=options=>workerFileLoader({...options,WorkerClass:FakeWorker});
const signed=path=>'signed:'+path.split('/').at(-1);
peak=0;const loaded=await loadCooked({api,address:signed,createFileLoader:loader,status:x=>progress.push(x)});
assert.equal(peak,3);assert.equal(progress.length,packed.cook.files.length);assert.equal(loaded.bytes,[...packed.files.values()].reduce((n,b)=>n+b.length,0));
for(const g of scene.geometries)assert.deepEqual(loaded.readArray(g.attributes.position),new Float32Array(18).fill(scene.geometries.indexOf(g)+1));
loaded.release();assert.throws(()=>loaded.readArray(scene.geometries[0].attributes.position));
failAddress='signed:'+packed.cook.scene;const before=requestCount;
await assert.rejects(()=>loadCooked({api,address:signed,createFileLoader:loader}),e=>e.message===messages.damaged);
assert.equal(requestCount-before,1,'failed scene is never retried');
failAddress='signed:'+packed.cook.files.find(f=>f.id!==packed.cook.scene).id;
const failedFile=failAddress;await assert.rejects(()=>loadCooked({api,address:signed,createFileLoader:loader}),e=>e.code==='damaged');
assert.equal(requests.filter(url=>url===failedFile).length,2,'one successful load above, one failure; no retry');failAddress=null;
let starts=0;
await assert.rejects(()=>loadCooked({api,createFileLoader:()=>{starts++;throw Error('worker denied');}}),e=>e.code==='damaged');assert.equal(starts,1);
for(const event of ['onerror','onmessageerror']){
 class BrokenWorker{postMessage(){queueMicrotask(()=>this[event]?.({}));}terminate(){}}
 await assert.rejects(()=>loadCooked({api,address:signed,createFileLoader:o=>workerFileLoader({...o,WorkerClass:BrokenWorker})}),e=>e.code==='damaged');
}
const abort=new AbortController(),cancelTransport=workerFileLoader({signal:abort.signal,WorkerClass:FakeWorker});
const cancelledLoad=cancelTransport.load({file:row,address});abort.abort();await assert.rejects(()=>cancelledLoad);assert(terminations>=4);
// Worker-level cancellation aborts an active fetch and posts no reply.
let fetchAbort=false,replies=0;
const scope={postMessage(){replies++;}};
installLoadWorker(scope,{fetch:(_url,{signal})=>new Promise((resolve,reject)=>signal.addEventListener('abort',()=>{fetchAbort=true;reject(signal.reason);} ))});
await scope.onmessage({data:{type:'init',coreURL:file('static/twin/cooked/load_core.js')}});
const waiting=scope.onmessage({data:{id:1,args:{file:row,address}}});
await new Promise(r=>setTimeout(r,0));await scope.onmessage({data:{type:'cancel'}});await waiting;assert(fetchAbort);assert.equal(replies,0);

let time=0,steps=0,turns=1;
const sum={progress:0,get settled(){return steps===120;},step(){steps++;this.progress++;time++;}};
const loop=createSumLoop({sum,now:()=>time,yieldTurn:async()=>{turns++;}});await loop.run();
assert.equal(steps,120);assert.equal(turns,10);console.log('Sum fake clock: before 120 steps / 120 turns / 1920 ms timer waits; after 120 steps / 10 turns / 0 ms fixed waits (1 ms work per step).');
let arrive=false,timer,wakes=0;
const blocked={progress:0,settled:false,step(){if(arrive){this.progress++;this.settled=true;}}};
const awake=createSumLoop({sum:blocked,now:()=>0,setTimer:fn=>{timer=fn;return 1;},clearTimer:()=>{},yieldTurn:async()=>{wakes++;}});
const settled=awake.run();assert(timer);arrive=true;awake.changed();await settled;assert.equal(wakes,0);assert(blocked.settled);
const controller=new AbortController();blocked.settled=false;arrive=false;
const disposed=createSumLoop({sum:blocked,signal:controller.signal});const stopped=disposed.run();controller.abort();await assert.rejects(()=>stopped);
let orbitSteps=0,frames=0;const orbit={progress:0,get settled(){return orbitSteps===3;},step(options){assert(options.moving);orbitSteps++;this.progress++;}};
await createSumLoop({sum:orbit,moving:()=>true,frame:async()=>{frames++;}}).run();assert.equal(frames,2);

// Both languages must accept and refuse identical stored/unpacked manifests.
const lists=[{cook:packed.cook,ok:true}];
for(const change of [c=>c.version=1,c=>c.files[0].unpacked=0,c=>c.files[0].gzip='yes',c=>c.files[0].unpacked=F.MAX_FILE_BYTES+1,
 c=>c.files[0].bytes=F.MAX_FILE_BYTES+1,c=>c.files[0].extra=true,c=>c.files.push(c.files[0]),c=>c.files[0].gzip=false]){
 const c=structuredClone(packed.cook);change(c);c.key=F.cookKey(c);lists.push({cook:c,ok:false});
}
for(const total of [16,17]){
 const c=structuredClone(packed.cook);c.files=Array.from({length:total},(_,i)=>({id:i.toString(16).padStart(64,'0'),bytes:F.MAX_FILE_BYTES,gzip:false,unpacked:F.MAX_FILE_BYTES}));c.scene=c.files[0].id;c.key=F.cookKey(c);lists.push({cook:c,ok:total===16});
 const zippedList=structuredClone(c);for(const row of zippedList.files){row.bytes=100;row.gzip=true;}zippedList.key=F.cookKey(zippedList);lists.push({cook:zippedList,ok:total===16});
}
const tooMany=structuredClone(packed.cook);tooMany.files=Array.from({length:F.MAX_FILES+1},(_,i)=>({id:i.toString(16).padStart(64,'0'),bytes:1,gzip:false,unpacked:1}));tooMany.scene=tooMany.files[0].id;tooMany.key=F.cookKey(tooMany);lists.push({cook:tooMany,ok:false});
for(const {cook,ok}of lists){if(ok)F.validateCook(cook);else assert.throws(()=>F.validateCook(cook));}
console.log('PASS worker all array types, detached transfers, addresses, cancellation, concurrency, messages/no retry, bounded inflation, sum arrival/disposal/orbit');
const benchmark=structuredClone(scene);
while(JSON.stringify(benchmark).length < 2300000)benchmark.geometries.push(...benchmark.geometries.slice(0,100));
const json=JSON.stringify(benchmark),parseStart=performance.now(),parsed=JSON.parse(json),parseEnd=performance.now();F.validateScene(parsed,packed.cook);
console.log(`Synthetic scene ${json.length} bytes: parse ${(parseEnd-parseStart).toFixed(1)} ms, validate ${(performance.now()-parseEnd).toFixed(1)} ms (both run in worker).`);
console.log(JSON.stringify(lists));
"""

def main():
    code, output = run_node(PREFIX + SCRIPT, {'root': ROOT.as_posix()}, timeout=120)
    lines = output.strip().splitlines()
    if code:
        raise AssertionError(output)
    lists = json.loads(lines[-1])
    for row in lists:
        try:
            F.validate_cook(row['cook'])
            accepted = True
        except ValueError:
            accepted = False
        assert accepted == row['ok'], row
    print('\n'.join(lines[:-1]))
    print('PASS JavaScript/Python good and bad manifest agreement')

if __name__ == '__main__':
    main()
