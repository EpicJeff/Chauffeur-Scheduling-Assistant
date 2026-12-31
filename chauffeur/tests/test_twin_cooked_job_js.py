"""Invented house, fake time/frames/fetch: no browser or GPU required."""
from test_twin_baked_layout_js import run

SCRIPT = r'''
const {runCookedJob,cookClock}=await import(file('static/twin/cooked/cook_job.js'));
const {cookViews}=await import(file('static/twin/cooked/cook_views.js'));
assert.equal(cookClock({timezone:'America/New_York'},new Date('2026-12-31T12:00Z')),'2026-12-31T21:00:00.000Z');
assert.equal(cookClock({longitude:-75},new Date('2026-12-31T12:00Z')),'2026-12-31T21:00:00.000Z');
const plan={buildings:[{id:'b',levels:[{id:'f',elevation:0}],rooms:[{id:'r',kind:'kitchen',level:'f'}]}]};
const v={camera:{position:new THREE.Vector3(1,2,3),up:new THREE.Vector3(0,1,0),fov:50,near:.1,far:100},
 controls:{target:new THREE.Vector3(),minDistance:1,maxDistance:10,minPolarAngle:0,maxPolarAngle:3,minAzimuthAngle:-Infinity},
 levels:{go(target,opts){targets.push(target);assert(opts.immediate);fades=3;}},viewingState:()=>({channels:[{alpha:fades?0.002:0,target:0}]}),
 bakedViewer:{settled:()=>!fades},render(){draws++;}};
let targets=[],fades=0,frames=0,draws=0;
const views=cookViews(v,plan,{frame:async()=>{frames++;if(fades)fades--;}});
assert.deepEqual(views.map(x=>x.name),['overview','main-floor','kitchen']);
for(const view of views){await view.show();assert.equal(fades,0);assert.equal(view.camera.position,v.camera.position);assert(!('minAzimuthAngle' in view.limits));}
assert(frames>=9);assert.equal(draws,3);assert.equal(targets[0].level,'house');assert.equal(targets[1].floor,'f');assert.equal(targets[2].room,'r');
let slept=0;
async function job({reason,abortPhase,fail=false}={}){
 let releases=0,clock,mode,steps=[],uploads=[],t=0,cooked=0,begin=0;
 const abort=new AbortController(), files=new Map([['a',new Uint8Array([1])],['b',new Uint8Array([2])],['c',new Uint8Array([3])]]);
 const view={ready:true,setClock:x=>clock=x,live:{setMode:x=>mode=x},bakedViewer:{status:()=>reason?{state:'low',step:reason}:{state:'ready'},settled:()=>true,cookSource:()=>({})}};
 const promise=runCookedJob({prepare:async()=>({view,house:{site:{timezone:'UTC'},plan,round:7}}),
 report:async x=>{steps.push(x.phase);if(x.phase===abortPhase)abort.abort();},signal:abort.signal,
 beginCommit:async extra=>{begin++;assert.deepEqual(extra,{cookedKey:'key'});return true;},release:()=>releases++,now:()=>t,sleep:async()=>{t+=1000;slept++;},
 views:()=>['overview','main-floor','kitchen'].map(name=>({name,show:async()=>{},camera:{},limits:{}})),
 cook:async({views,round,pause})=>{cooked++;assert.equal(round,7);
  // Yields by time spent. A timer for every small step made a cook many times slower.
  const before=slept;for(let i=0;i<1000;i++)await pause();assert.equal(slept,before);for(const v of views)await v.show();return {files:{cook:{key:'key'},files}};},
 api:async(path)=>{uploads.push(path);return new Response('',{status:fail?400:200});}});
 let result,error;try{result=await promise;}catch(e){error=e;}
 assert.equal(releases,1);
 if(abortPhase || fail){assert(error);assert(!uploads.includes('api/house/cooked/key'));}
 else if(reason){assert.equal(result.needsLight,true);assert.equal(cooked,0);assert.equal(begin,0);}
 else {assert.equal(result.cookedKey,'key');assert.equal(uploads.length,4);assert.equal(uploads.at(-1),'api/house/cooked/key');assert.equal(files.size,0);assert.equal(clock,'1970-01-01T16:00:00.000Z');assert.equal(mode,'lights');}
}
await job();for(const reason of ['empty','stale','source-changed','receivers-missing','receivers-changed','models-missing','lamps-missing'])await job({reason});
for(const abortPhase of ['cooked:house','cooked:light','cooked:write','cooked:upload'])await job({abortPhase});
await job({fail:true});
let released=0;
await assert.rejects(()=>runCookedJob({prepare:async()=>({view:{ready:true,setClock(){},live:{setMode(){}},bakedViewer:{status:()=>({state:'low',step:'failed'})}},house:{}}),
 signal:new AbortController().signal,report:async()=>{},release:()=>released++}),/download finished light/);
assert.equal(released,1);
// Finding 4: missing view.bakedViewer fails with a plain sentence and never falls through to Low lightingStatus.
let lowStatusCalls=0, missingReleased=0;
await assert.rejects(()=>runCookedJob({
 prepare:async()=>({view:{ready:true,setClock(){},live:{setMode(){}},tier:'low',bakedViewer:null,lightingStatus(){lowStatusCalls++;return {state:'ready'};}},house:{site:{timezone:'UTC'}}}),
 signal:new AbortController().signal,report:async()=>{},release:()=>missingReleased++}),
 e=>!(e instanceof TypeError) && /finished light/i.test(e.message));
assert.equal(lowStatusCalls,0,'must not fall through to Low lightingStatus');
assert.equal(missingReleased,1);
// The real viewer arrives after the house: wait for it instead of failing the cook.
let lateTurns=0;
const late={ready:true,tier:'baked',bakedViewer:null,setClock(){},live:{setMode(){}},lightingStatus:()=>({state:'loading',step:'layout'})};
const lateResult=await runCookedJob({prepare:async()=>({view:late,house:{site:{timezone:'UTC'}}}),
 signal:new AbortController().signal,report:async()=>{},release(){},
 sleep:async()=>{if(++lateTurns===3) late.bakedViewer={status:()=>({state:'low',step:'absent'})};}});
assert.deepEqual(lateResult,{needsLight:true}); assert.equal(lateTurns,3);
// A viewer that cannot start says so at once.
await assert.rejects(()=>runCookedJob({prepare:async()=>({view:{ready:true,tier:'baked',bakedViewer:null,setClock(){},live:{setMode(){}},
  lightingStatus:()=>({state:'low',step:'unsupported'})},house:{site:{timezone:'UTC'}}}),
 signal:new AbortController().signal,report:async()=>{},release(){}}),/not available in this viewer/);
// Finding 10: abort during PUT stops immediately without sleeping 10 s.
let abortSlept=0;
const putAbort=new AbortController();
await assert.rejects(()=>runCookedJob({
 prepare:async()=>({view:{ready:true,setClock(){},live:{setMode(){}},bakedViewer:{status:()=>({state:'ready'}),settled:()=>true,cookSource:()=>({})}},house:{site:{timezone:'UTC'},plan,round:7}}),
 report:async()=>{},signal:putAbort.signal,beginCommit:async()=>true,release(){},
 views:()=>[],cook:async()=>({files:{cook:{key:'key'},files:new Map([['a',new Uint8Array([1])]])}}),
 sleep:async()=>{abortSlept++;},
 api:async()=>{putAbort.abort(new DOMException('aborted','AbortError'));throw new DOMException('aborted','AbortError');}
}));
assert.equal(abortSlept,0,'abort during PUT must not sleep before rethrowing');
const {bootRunner}=await import(file('static/twin/bake_runner.js'));
const mounts=[],shows=[],puts=[];let disposed=0,finished,beginCommitBody,mode,clock;
const host={style:{}},status={};
const view={ready:true,levels:{go(target){shows.push(target);return true;}},viewingState:()=>({channels:[]}),render(){},
 camera:{position:new THREE.Vector3(),up:new THREE.Vector3(0,1,0),fov:50,near:.1,far:100},controls:{target:new THREE.Vector3(),minDistance:1,maxDistance:10},
 bakedViewer:{status:()=>({state:'ready'}),settled:()=>true,cookSource:()=>({})},
 live:{setMode:value=>mode=value},setClock:value=>clock=value,dispose:()=>disposed++};
globalThis.cookBootView=view;globalThis.cookBootMounts=mounts;
registerHooks({load(url,ctx,next){
 const source=url.endsWith('/twin_view.js')?`export async function mountTwin(host,opts){globalThis.cookBootMounts.push({host,opts});return globalThis.cookBootView;}`
  :url.endsWith('/live/live.js')?`export async function mountLive(view,opts){if(opts.liveUpdates!==false)throw Error('Live updates during cook');return view.live;}`
  :url.endsWith('/bake/runtime.js')?`export function mountBake(){throw Error('Cook must use the viewer runtime');}`
  :url.endsWith('/twin_library.js')?`export const base=()=>window.chfBase;`
  :url.endsWith('/cooked/cook.js')?`export async function cookHouse({views}){for(const v of views){await v.show();if(!v.camera||!v.limits)throw Error('Missing view pose');}return {files:{cook:{key:'c'.repeat(32)},files:new Map([['file',new Uint8Array([1])]])}};}`:null;
 return source?{source,format:'module',shortCircuit:true}:next(url,ctx);
}});
globalThis.window={chfBase:'http://localhost/',chfRunnerVersion:'version'};
globalThis.document={getElementById:id=>id==='runner-scene'?host:status,
 createElement:()=>({getContext:()=>({RENDERER:1,getExtension:()=>null,getParameter:()=> 'ANGLE NVIDIA'})})};
globalThis.location={href:'http://localhost/house/twin/bake-runner',reload(){}};
globalThis.history={replaceState(a,b,url){location.href=url;}};
globalThis.sessionStorage={getItem:()=>null,setItem(){},removeItem(){}};
globalThis.requestAnimationFrame=fn=>queueMicrotask(fn);
globalThis.fetch=async(url,opts={})=>{
 const path=new URL(url).pathname;
 if(path.endsWith('/claim')){assert.deepEqual(JSON.parse(opts.body).kinds,['lightmap','cooked']);return Response.json({job:{id:'cook',kind:'cooked',round:7,key:'a'.repeat(16)}});}
 if(path.endsWith('/house'))return Response.json({plan,round:7,kit_id:'kit',site:{timezone:'UTC'},lighting:'stored',live:{markers:[]},revision:{}});
 if(path.endsWith('/kit/kit'))return Response.json({});
 if(path.endsWith('/progress'))return Response.json({cancel:false});
 if(path.endsWith('/begin-commit')){beginCommitBody=JSON.parse(opts.body);return Response.json({commit:true});}
 if(opts.method==='PUT')puts.push(path);
 if(path.endsWith('/finish'))finished=JSON.parse(opts.body);
 return Response.json({});
};
await bootRunner();
assert.equal(beginCommitBody.cookedKey,'c'.repeat(32));
assert.equal(mounts.length,1);const opts=mounts[0].opts;
assert.equal(host.style.width,'1280px');assert.equal(host.style.height,'720px');
assert.equal(opts.tier,'baked');assert.equal(opts.viewer,true);assert.equal(opts.viewerTier,'baked');assert.equal(opts.bakedSource,false);assert.equal(opts.bakedRecovery,false);
assert.equal(opts.kit.bakeOnly,undefined);assert.equal(opts.bake,true);assert.equal(opts.liveUpdates,false);assert.equal(opts.lighting,'stored');
assert.equal(mode,'lights');assert.match(clock,/T16:00:00/);assert.equal(disposed,1);
assert.deepEqual(shows.map(s=>s.level),['house','floor','room']);assert.equal(puts.length,2);assert.equal(puts.at(-1),'/api/house/cooked/'+'c'.repeat(32));
assert.equal(finished.cookedKey,'c'.repeat(32));assert.equal(finished.ok,true);
console.log('PASS runner boot uses a 1280 x 720 Baked viewer, stored lighting, no bridge, three views and direct uploads');
console.log('PASS views/fades, fixed clock, missing-light reasons, manifest-last upload, abort and release');
'''

if __name__ == '__main__':
    run(SCRIPT)
