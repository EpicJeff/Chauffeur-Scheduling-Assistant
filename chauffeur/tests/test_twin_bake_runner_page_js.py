"""Exercise the runner controller with fake time, HTTP and a bake adapter."""
from pathlib import Path
import subprocess

DRIVER = r'''
import assert from 'node:assert/strict';
import {registerHooks} from 'node:module';
import {pathToFileURL} from 'node:url';
registerHooks({load(u,c,n){return u.endsWith('.js')?{...n(u,{...c,format:'module'}),format:'module'}:n(u,c);}});
const {credentials, runnerFetch, snapshotAPI, progressReporter, createRunner, installImageAuth, bootRunner} = await import(pathToFileURL(process.cwd()+'/static/twin/bake_runner.js'));
let passed=0,ran=0;
async function test(name, fn){ran++;try{await fn();passed++;console.log('PASS '+name);}catch(e){console.error('FAIL '+name,e);}}
const response = (v,status=200)=>new Response(JSON.stringify(v),{status});
const job={id:'job1',round:7,key:'exact-key'};
const house={plan:{buildings:[]},round:7,kit_id:'kit',live:{available:true,markers:[]},revision:{round:7},site:{},stage:{radius:50}};
function harness(extra={}){
 let now=0,events=[],delays=[],messages=[],reloads=0,disposed=0,cancelled=0,bakes=0,refused=false;
 const api=async(path,init={})=>{
  events.push([path,init.body && JSON.parse(init.body)]);
  if(extra.deny?.(path))throw Object.assign(new Error('refused'),{status:401});
  if(path.endsWith('/claim'))return response({job:extra.idle?null:job});
  if(path.endsWith('/house'))return response(house);
  if(path.endsWith('/progress'))return response({cancel:!!extra.cancel});
  return response({});
 };
 const runner=createRunner({api,runner:'pc-test',mount:async(h,a)=>{
  assert.deepEqual(h,house);assert.equal((await a('api/house/live?draft=1')).status,200);
  return {view:{},dispose(){disposed++;}};
 },key:async()=>extra.key||job.key,bake:async(v,a,progress,signal)=>{
  bakes++;signal.addEventListener('abort',()=>cancelled++);
  await progress({done:1,total:2,phase:'bake'},true);
  if(signal.aborted)return;
  await progress({done:2,total:2,phase:'complete'},true);
 },now:()=>now,sleep:async ms=>{delays.push(ms);now+=ms;},status:s=>messages.push(s),reload:()=>reloads++,onRefused:()=>refused=true});
 return {runner,events,delays,messages,get counts(){return {reloads,disposed,cancelled,bakes,refused};}};
}
await test('token stripped, retained through reload, runner default',()=>{
 const items=new Map(),storage={getItem:k=>items.get(k),setItem:(k,v)=>items.set(k,v)};
 let clean;const location={href:'https://host/ingress/id/house/twin/bake-runner?runner_token=secret&runner=desktop#x'};
 const c=credentials(location,{replaceState:(a,b,u)=>clean=u},storage);
 assert.equal(c.token,'secret');assert.equal(c.runner,'desktop');assert.ok(!clean.includes('runner_token'));assert.ok(clean.includes('runner=desktop'));
 assert.equal(credentials({href:clean},{replaceState(){}},storage).token,'secret');
 assert.equal(credentials({href:'https://host/house/twin/bake-runner'},{replaceState(){}},storage).runner,'pc');
});
await test('all API methods and Request objects carry runner header, never cross origin',async()=>{
 const calls=[];const api=runnerFetch({token:'secret',base:'../../',href:'https://host/prefix/house/twin/bake-runner',fetch:async(u,i)=>{calls.push([u,i]);return response({});}});
 await api('api/house/bake-queue/claim',{method:'POST',headers:{'X-Bake-Owner':'lease'}});
 assert.equal(calls[0][0],'https://host/prefix/api/house/bake-queue/claim');assert.equal(calls[0][1].headers.get('X-Runner-Token'),'secret');assert.equal(calls[0][1].headers.get('X-Bake-Owner'),'lease');
 await api(new Request('https://host/prefix/api/house/models',{headers:{Range:'bytes=0-4'}}));
 assert.equal(calls[1][1].headers.get('Range'),'bytes=0-4');
 await api('https://other.test/image');assert.equal(calls[2][1].headers.get('X-Runner-Token'),null);
});
await test('snapshot layout, twin and revision never hit network',async()=>{
 const api=snapshotAPI(()=>{throw Error('unexpected network');},house);
 assert.deepEqual(await (await api('api/house/live?draft=1')).json(),house.live);
 assert.deepEqual(await (await api('api/house/twin?draft=1')).json(),house);
 assert.deepEqual(await (await api('api/house/twin/revision?draft=1')).json(),house.revision);
});
await test('idle claims every ten seconds',async()=>{
 const h=harness({idle:true});await h.runner.step();await h.runner.step();assert.deepEqual(h.delays,[10000,10000]);assert.equal(h.counts.bakes,0);
});
await test('idle shows last error retained across a reload',async()=>{
 let shown;
 const r=createRunner({api:async()=>response({job:null}),runner:'pc',status:s=>shown=s,lastError:'previous bake failed',sleep:async()=>{}});
 await r.step();assert.equal(shown,'idle; last error: previous bake failed');
});
await test('claim, house, progress, finish then dispose and reload',async()=>{
 const h=harness();await h.runner.step();
 assert.deepEqual(h.events.map(e=>e[0].split('/').at(-1)),['claim','house','progress','progress','progress','finish']);
 assert.deepEqual(h.events.at(-1)[1],{runner:'pc-test',ok:true});assert.equal(h.counts.reloads,1);assert.equal(h.counts.disposed,1);
});
await test('mismatched key never starts baker',async()=>{
 const h=harness({key:'other-key'});await h.runner.step();assert.equal(h.counts.bakes,0);assert.equal(h.events.at(-1)[1].ok,false);assert.equal(h.events.at(-1)[1].error,'key-mismatch: other-key');
});
await test('cancel response aborts bake and finishes false',async()=>{
 const h=harness({cancel:true});await h.runner.step();assert.equal(h.events.at(-1)[1].ok,false);assert.equal(h.counts.bakes,0);
});
await test('cancel during a light aborts the active bake',async()=>{
 let count=0; // Cancellation after initial heartbeat.
 const calls=[];let aborted=false;
 const r=createRunner({api:async(p,i)=>{calls.push([p,i]);if(p.endsWith('/claim'))return response({job});if(p.endsWith('/house'))return response(house);return response({cancel:p.endsWith('/progress')&&++count===2});},runner:'pc',mount:async()=>({view:{},dispose(){}}),key:async()=>job.key,bake:async(v,a,progress,signal)=>{await progress({done:1,total:2,phase:'bake'},true);aborted=signal.aborted;},sleep:async()=>{},status(){},reload(){}});
 await r.step();assert.ok(aborted);assert.equal(JSON.parse(calls.at(-1)[1].body).ok,false);
});
await test('401 pauses claims for sixty seconds without reload',async()=>{
 for(const suffix of ['/claim','/house','/progress','/finish']){
  const h=harness({deny:p=>p.endsWith(suffix)});await h.runner.step();assert.deepEqual(h.delays,[60000]);assert.equal(h.counts.reloads,0);assert.equal(h.messages.at(-1),'Runner token refused');
 }
});
await test('progress heartbeat throttles, finished lights bypass throttle',async()=>{
 let now=0,calls=[];const p=progressReporter(async s=>calls.push(s),()=>now);
 await p({done:0,total:4,phase:'bake'});now=1999;await p({done:0,total:4,phase:'bake'});assert.equal(calls.length,1);
 now=2000;await p({done:0,total:4,phase:'bake'});now=2001;await p({done:1,total:4,phase:'bake'},true);assert.equal(calls.length,3);
});
await test('house-load and bake errors finish failed with trimmed errors',async()=>{
 for(const fail of ['house','bake']){
  let finished;
  const r=createRunner({runner:'pc',api:async(p,i)=>{
   if(p.endsWith('/claim'))return response({job});
   if(p.endsWith('/house')){if(fail==='house')throw new Error('load failed');return response(house);}
   if(p.endsWith('/finish'))finished=JSON.parse(i.body);
   return response({});
  },mount:async()=>({view:{},dispose(){}}),key:async()=>job.key,bake:async()=>{throw new Error('x'.repeat(500));},status(){},reload(){},sleep:async()=>{}});
  assert.equal(await r.step(),'reload');assert.equal(finished.ok,false);assert.equal(finished.error,fail==='house'?'load failed':'x'.repeat(300));
 }
});
await test('image loader authenticates protected image before assigning blob',async()=>{
 globalThis.document={createElementNS(){return {set src(value){loaded=value;queueMicrotask(()=>this.onload());}};}};
 let fetched,loaded;class ImageLoader{constructor(){this.manager={resolveURL:u=>u,itemStart(){},itemEnd(){},itemError(){}};}load(u,ok){loaded=u;const image={};ok?.(image);return image;}}
 const undo=installImageAuth({ImageLoader},async u=>{fetched=u;return new Response(new Blob(['pixels']));},'https://host/prefix/');
 try{await new Promise((resolve,reject)=>new ImageLoader().load('https://host/prefix/api/house/twin/materials/a/x.png',resolve,undefined,reject));assert.ok(fetched.includes('/api/house/'));assert.ok(loaded.startsWith('blob:'));}finally{undo();}
});
await test('production boot mounts the snapshot and finishes a complete manifest before reload',async()=>{
 let mounts=[],options,headers=[],reloads=0,disposals=0;
 const base='https://host/ingress/';
 registerHooks({load(u,c,n){
  const sources={
   '/twin_view.js':`export async function mountTwin(host,options){globalThis.bootMounts.push(options);const view={ready:true,plan:options.plan};options.bake.mount(view,{});return Object.assign(view,{dispose(){globalThis.bootDisposals++;}});}`,
   '/bake/runtime.js':`export function mountBake(view,root,options){globalThis.bootOptions=options;return {state:()=>({key:'exact-key',done:0,total:0,stale:[],blocked:'',baking:false}),cancel(){},stop(){}};}`,
   '/bake/lightmap_material.js':`export async function loadAtlas(){return {key:'exact-key'};}`,
   '/bake/key_inputs.js':`export const keyInputs=view=>({generator:'test'});`,
   '/twin_library.js':`export const base=()=>globalThis.window.chfBase;`
  };
  if(u==='runner-test:three')return {format:'module',shortCircuit:true,source:'export class ImageLoader {load(){}}'};
  for(const [ending,source] of Object.entries(sources))if(u.endsWith(ending))return {format:'module',shortCircuit:true,source};
  return n(u,c);
 },resolve(s,c,n){if(s==='three')return {url:'runner-test:three',shortCircuit:true};return n(s,c);}});
 const status={};globalThis.bootMounts=mounts;globalThis.bootDisposals=0;
 globalThis.window={chfBase:'../../'};globalThis.document={getElementById:id=>id==='runner-status'?status:{}};
 globalThis.location={href:base+'house/twin/bake-runner?runner_token=secret&runner=pc-test',reload(){reloads++;}};
 globalThis.history={replaceState(a,b,u){location.href=u;}};const items=new Map();globalThis.sessionStorage={getItem:k=>items.get(k),setItem:(k,v)=>items.set(k,v)};
 globalThis.fetch=async(u,i)=>{
  headers.push(i.headers.get('X-Runner-Token'));const p=String(u);
  if(p.endsWith('/claim'))return response({job});if(p.endsWith('/house'))return response(house);
  if(p.endsWith('/kit/kit'))return response({manifest:{}});
  if(p.endsWith('/bakes/exact-key'))return response({complete:true});return response({});
 };
 await bootRunner();
 assert.equal(reloads,1);assert.equal(globalThis.bootDisposals,1);assert.equal(mounts[0].tier,'max');
 for(const name of ['plan','round','site','stage'])assert.deepEqual(mounts[0][name],house[name]);
 assert.equal(globalThis.bootOptions.mode,'auto');assert.equal(globalThis.bootOptions.expectedKey,job.key);
 assert.deepEqual(await (await globalThis.bootOptions.api('api/house/live?draft=1')).json(),house.live);
 assert.ok(headers.every(h=>h==='secret'));assert.ok(!location.href.includes('runner_token'));
});
console.log(`${passed}/${ran} passed`);process.exitCode=passed===ran?0:1;
'''

if __name__ == '__main__':
    result = subprocess.run(['node', '--input-type=module', '-'], input=DRIVER,
                            text=True, cwd=Path(__file__).resolve().parents[1])
    raise SystemExit(result.returncode)
