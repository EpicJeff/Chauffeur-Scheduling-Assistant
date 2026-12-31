"""Real writer -> verified load -> standalone drawing; no browser or household data."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_twin_baked_layout_js import run

from tools.demo_seed import COOKED_VIEWER_FIXTURE as FIXTURE

SCRIPT = r"""
const {messages}=await import(file('static/twin/cooked/loader.js'));
const {plainLoad:loadCooked}=await import(file('tests/cooked_helpers.js'));
const {rebuildDraws}=await import(file('static/twin/cooked/viewer.js'));
const {rebuildMaterial}=await import(file('static/twin/cooked/materials.js'));
const {chosenViewer}=await import(file('static/twin/viewer_start.js'));
const {pickTier,QUALITY_CHOICES}=await import(file('static/twin/twin_tiers.js'));
const search=x=>new URLSearchParams(x),storage=value=>({getItem:()=>value});
for(const [address,stored,want] of [['tier=cooked','low','cooked'],['tier=high','cooked','live'],['','cooked','cooked'],['','automatic','live']])
 assert.equal(chosenViewer(search(address),storage(stored)),want);
assert.equal(chosenViewer(search(''),{getItem(){throw Error('blocked');}}),'live');
assert.equal(pickTier(search('tier=cooked'),{getExtension:()=>null}),'high');
assert.equal(pickTier(search('tier=cooked'),{getExtension:()=>({UNMASKED_RENDERER_WEBGL:1}),getParameter:()=> 'V3D'}),'low');
assert.equal(QUALITY_CHOICES[QUALITY_CHOICES.indexOf('baked')+1],'cooked');
const {existsSync}=await import('node:fs');const graph=new Set();
function visit(url){if(graph.has(url))return;graph.add(url);assert(!/\/(twin_view|twin_generator|plan_watch|import_loaders)\.js$|\/editor\//.test(url),url);
 for(const m of readFileSync(new URL(url),'utf8').matchAll(/(?:from\s*|import\s*)['"]([^'"]+)['"]/g))if(m[1].startsWith('.')){const child=new URL(m[1],url);if(existsSync(child))visit(child.href);}}
visit(file('static/twin/cooked/viewer.js'));
assert(graph.has(file('static/twin/panel_test.js')));
assert.equal((readFileSync(new URL(file('static/twin/viewer_start.js')),'utf8').match(/from ['"]/g)||[]).length,1);
const f=await fixture();let active=0,peak=0,progress=[];
const request=async path=>{
 if(path==='api/house/cooked')return Response.json(f.packed.cook);
 assert(path.startsWith('api/house/cooked/'+f.packed.cook.key+'/files/'));
 active++;peak=Math.max(peak,active);await new Promise(r=>setTimeout(r,1));active--;
 return new Response(f.packed.files.get(path.split('/').at(-1)));
};
const loaded=await loadCooked({api:request,status:x=>progress.push(x),pause:async()=>{}});
assert(peak<=3);assert(progress.some(s=>s.startsWith('Loading the cooked house:')));
const mats=loaded.scene.materials.map(row=>rebuildMaterial(row,{bindings:loaded.scene.bindings,manifest,sum:{texture:null}}));
assert.equal(new Set(mats.map(m=>m.customProgramCacheKey())).size,new Set(f.live.map(m=>m.customProgramCacheKey())).size);
const scene=new THREE.Scene();const draws=await rebuildDraws(loaded.scene,{files:loaded.files,readArray:loaded.readArray,materials:mats,scene,pause:async()=>{}});
assert(draws.rows.some(r=>r.pass==='depth'&&r.mesh.parent.renderOrder===-Infinity));
assert(draws.rows.some(r=>r.mesh.isInstancedMesh&&r.mesh.count===2));
const initial=[...draws.geometries].map(g=>[g.index,...Object.values(g.attributes)]);
for(let view=0;view<2;view++){
 draws.show(view);let calls=0,triangles=0;
 for(const {mesh,variants}of draws.rows){assert.equal(mesh.matrixAutoUpdate,false);assert.equal(mesh.visible,!!variants[view]);if(!mesh.visible)continue;calls++;triangles+=mesh.geometry.index.count/3*(mesh.isInstancedMesh?mesh.count:1);}
 assert.equal(calls,loaded.scene.report[view].draws);assert.equal(triangles,loaded.scene.report[view].triangles);
}
assert.deepEqual([...draws.geometries].map(g=>[g.index,...Object.values(g.attributes)]),initial);
let freed=0;draws.geometries.forEach(g=>g.addEventListener('dispose',()=>freed++));draws.dispose();assert.equal(freed,draws.geometries.size);
// Finding 17b: aborting rebuildDraws mid-loop disposes partial geometries and removes depth group.
const partialScene=new THREE.Scene();let partialDisposed=0, drawPauses=0;
const origDispose=THREE.BufferGeometry.prototype.dispose;
THREE.BufferGeometry.prototype.dispose=function(){partialDisposed++;return origDispose.call(this);};
try {
 await assert.rejects(()=>rebuildDraws(loaded.scene,{files:loaded.files,readArray:loaded.readArray,materials:mats,scene:partialScene,pause:async()=>{
  if(partialScene.children.length && ++drawPauses===2)throw Error('aborted mid-draws');
 }}),/aborted mid-draws/);
 assert(partialDisposed>0,'partial geometries disposed on abort');
 assert.equal(partialScene.children.length,0,'depth group and partial meshes removed on abort');
} finally {THREE.BufferGeometry.prototype.dispose=origDispose;}
await assert.rejects(()=>loadCooked({api:async()=>new Response('',{status:404})}),e=>e.message===messages.absent);
await assert.rejects(()=>loadCooked({api:async p=>p==='api/house/cooked'?Response.json(f.packed.cook):new Response(new Uint8Array(12))}),e=>e.message===messages.damaged);
await assert.rejects(()=>loadCooked({api:async p=>{if(p==='api/house/cooked')return Response.json(f.packed.cook);const bytes=f.packed.files.get(p.split('/').at(-1)).slice();bytes[0]^=1;return new Response(bytes);}}),e=>e.message===messages.damaged);
loaded.release();mats.forEach(m=>m.dispose());console.log('PASS choosing, isolated graph, real writer/load/draws, per-view counts, program sharing, corruption refusal, release');
"""

LIFECYCLE = r"""
const THREE=await import('three');
const baked=n=>import(file('static/twin/baked/'+n+'.js'));
const counters={lamps:[],steps:0,disposed:0};let supported=true;
registerHooks({resolve(spec,ctx,next){
 if(ctx.parentURL?.endsWith('/cooked/viewer.js')&&spec==='../baked/sum.js')return {shortCircuit:true,url:data(`
  export const lightSumSupported=()=>({ok:globalThis.supportedFlag});
  export function createLightSum(){let left=0;return {texture:null,problems:[],get settled(){return !left;},get progress(){return globalThis.sumCounters.steps;},
   setSky(){},setFill(){},setSun(){},setLamp(...v){globalThis.sumCounters.lamps.push(v);left=2;},
   step(){globalThis.sumCounters.steps++;left=Math.max(0,left-1);return !!left;},stats:()=>({graphicsBytes:{}}),
   dispose(){globalThis.sumCounters.disposed++;}};}`)};
 if(ctx.parentURL?.endsWith('/cooked/viewer.js')&&spec==='./sky.js')return {shortCircuit:true,url:data(`
  import {rebuildSky as real} from '${file('static/twin/cooked/sky.js')}';
  export const rebuildSky=(...args)=>globalThis.starFixture?Promise.resolve({background:null,object:new (globalThis.RealGroup)(),ready:Promise.resolve(),frame(){},dispose(){}}):real(...args);`)};
 if(ctx.parentURL?.endsWith('/cooked/viewer.js')&&spec==='../baked/tile_store.js')return {shortCircuit:true,url:data('export const createTileStore=()=>({dispose(){}});')};
 return next(spec,ctx);
}});
globalThis.supportedFlag=true;globalThis.sumCounters=counters;globalThis.RealGroup=THREE.Group;
globalThis.Renderer.prototype.compileAsync=()=>Promise.resolve();
const originalRender=globalThis.Renderer.prototype.render;
globalThis.Renderer.prototype.render=function(...args){
 this.drawnFrames=(this.drawnFrames || 0)+1;
 originalRender.apply(this,args);this.info.memory={geometries:0,textures:0};this.info.programs=[];
};
const {plainLoad}=await import(file('tests/cooked_helpers.js'));
const {mountCooked,bootCooked,lampLabel}=await import(file('static/twin/cooked/viewer.js'));
assert.equal(lampLabel('light.porch_left, light.porch_right'),'Porch left, Porch right');assert.equal(lampLabel('Reading light'),'Reading light');
const {mountTierMenu}=await import(file('static/twin/quality_menu.js'));
const {messages}=await import(file('static/twin/cooked/loader.js'));
""" + FIXTURE + r"""
const f=await fixture();
const response=async path=>path==='api/house/cooked'?Response.json(f.packed.cook):path.startsWith('api/house/baked/')?Response.json(manifest):new Response(f.packed.files.get(path.split('/').at(-1)));
const el=document.createElement('div');document.body.append(el);el.clientWidth=128;el.clientHeight=128;
const handle=mountCooked(el,{api:response,base:'http://test/',load:plainLoad});await handle.ready;
for(const name of ['fetchMs','sumMs','uploadMs','compileMs','longestStallMs'])assert(Number.isFinite(handle.stats()[name]),name);assert.equal(typeof handle.stats().longestStallIn,'string');
assert(handle.readyState);assert.deepEqual(handle.views,['overview','kitchen']);assert(handle.settled());
handle.go('kitchen');tick();assert(handle.settled());assert.equal(handle.view,'kitchen');assert.equal(handle.controls.minDistance,1);
for(const change of [{id:'lamp',on:false},{id:'lamp',on:true},{id:'lamp',on:true,rgb:[.2,.4,.8]}]){
 handle.setLamps([change]);assert(!handle.settled());for(let i=0;i<4;i++){await new Promise(r=>setTimeout(r,0));tick();}assert(handle.settled());
}
const steps=counters.steps;for(let i=0;i<10;i++)tick();assert.equal(counters.steps,steps,'no idle frames');
assert.deepEqual(counters.lamps.at(-1),['lamp',[.2,.4,.8]]);
fire(handle.renderer.domElement,'webglcontextlost');assert.equal(document.getElementById('twin-status').textContent,messages.lost);
assert.equal(counters.disposed,1);handle.dispose();assert.equal(counters.disposed,1);
for(const kind of ['absent','damaged','light','unsupported']){
 globalThis.supportedFlag=kind!=='unsupported';
 const request=async path=>kind==='absent'?new Response('',{status:404}):kind==='damaged'?Response.json({}):kind==='light'&&path.startsWith('api/house/baked/')?new Response('',{status:404}):response(path);
 let failedBody;const failurePanel={id:'f'.repeat(32),text:{},save:async data=>{failedBody=data;}};
 const view=mountCooked(el,{api:request,base:'http://test/',load:plainLoad,panel:failurePanel});await assert.rejects(view.ready,e=>e.message===messages[kind]);
 await view.panelTest.saved;assert.equal(failedBody.failure_code,'cooked-not-shown');assert.equal(failedBody.state,'failed');
 console.log('VALIDATE_RUN:'+JSON.stringify(failedBody));
 document.getElementById('twin-quality-menu').hidden=true;
 const unmenu=mountTierMenu('cooked','cooked');const toggle=document.getElementById('twin-tier');click(toggle);
 assert(!document.getElementById('twin-quality-menu').hidden);assert.equal(toggle.disabled,false);unmenu();view.dispose();
}
globalThis.starFixture=true;globalThis.supportedFlag=true;
const starLoad=async args=>{const value=await plainLoad(args);value.scene.light.sky={stars:{visible:true}};return value;};
const stars=mountCooked(el,{api:response,base:'http://test/',load:starLoad});await stars.ready;
for(let i=0;i<3;i++){await new Promise(r=>setTimeout(r,20));assert(stars.settled(),'twinkle-only pending RAF is settled');tick();assert(stars.settled());}
stars.dispose();globalThis.starFixture=false;
// The mounted panel requests another frame even with a still camera and no sky.
let lastBody;const panel={id:'e'.repeat(32),text:{},save:async data=>{lastBody=data;}};
const measured=mountCooked(el,{api:response,base:'http://test/',load:plainLoad,panel});await measured.ready;
const frameStart=measured.renderer.drawnFrames;
for(let i=0;i<6;i++){tick();await Promise.resolve();}
assert.equal(measured.renderer.drawnFrames-frameStart,6,'still panel stage draws on every display tick');
assert(measured.panelTest && !measured.panelTest.done);await measured.panelTest.stop();await measured.panelTest.saved;
console.log('VALIDATE_RUN:'+JSON.stringify(lastBody));
assert.equal(lastBody.tier,'cooked');assert(lastBody.cooked.key.length===12);measured.dispose();
// Finding 9: post-load runtime failure saves failure_code 'stage-error' with the active stage, not 'cooked-not-shown'.
let postLoadBody;const postPanel={id:'d'.repeat(32),text:{},save:async data=>{postLoadBody=data;}};
const postView=mountCooked(el,{api:response,base:'http://test/',load:plainLoad,panel:postPanel});await postView.ready;
for(let i=0;i<10;i++){tick();await Promise.resolve();}
assert.equal(postLoadBody.stage,'rest');
const prevRender=postView.renderer.render;
postView.renderer.render=()=>{throw Object.assign(new Error('light failure'),{code:'light'});};
tick();await Promise.resolve();await postView.panelTest.saved;
assert.equal(postLoadBody.state,'failed');
assert.equal(postLoadBody.failure_code,'stage-error');
assert.equal(postLoadBody.stage,'rest');
assert.equal(postLoadBody.stages.at(-1).state,'failed');
console.log('VALIDATE_RUN:'+JSON.stringify(postLoadBody));
postView.renderer.render=prevRender;postView.dispose();
// Finding 15: selecting Cooked in the quality menu clears chauffeur.twin.baked-crash.
const crashKey='chauffeur.twin.baked-crash';
const ss=new Map([[crashKey,JSON.stringify({crashed:true,panel:true})]]);
globalThis.sessionStorage={getItem:k=>ss.get(k) ?? null,setItem:(k,v)=>ss.set(k,v),removeItem:k=>ss.delete(k)};
document.getElementById('twin-quality-menu').replaceChildren();
const origReload=location.reload, origAssign=location.assign;
location.reload=()=>{};location.assign=()=>{};
const unmenuCrash=mountTierMenu('low','low');
const cookedBtn=[...document.getElementById('twin-quality-menu').querySelectorAll('button')].find(b=>b.textContent==='Cooked');
assert(cookedBtn);click(cookedBtn);
assert.equal(ss.has(crashKey),false,'selecting Cooked clears baked-crash');
unmenuCrash();location.reload=origReload;location.assign=origAssign;
// Finding 17a: bootCooked registers only one pagehide listener.
let pagehideAdds=0;
const origWinAdd=window.addEventListener.bind(window);
window.addEventListener=(type,...rest)=>{if(type==='pagehide')pagehideAdds++;return origWinAdd(type,...rest);};
const origFetch=globalThis.fetch;
globalThis.fetch=async url=>{
 const p=new URL(url,'http://test/').pathname.replace(/^\//,'');
 if(p==='api/house/cooked-status')return Response.json({current:true});
 return response(p);
};
globalThis.Worker=class{
 constructor(){this.closed=false;}
 postMessage(m){if(m.type==='init')return;
  const load=async()=>{const res=await response('api/house/cooked/'+f.packed.cook.key+'/files/'+m.args.file.id);
   const bytes=new Uint8Array(await res.arrayBuffer());
   const {unpackFile,arrayKey}=await import(file('static/twin/cooked/load_core.js'));
   const raw=await unpackFile(m.args.file,bytes);
   if(m.args.cook){return {scene:JSON.parse(new TextDecoder().decode(raw))};}
   const types={Float32Array,Uint32Array,Int32Array,Uint16Array,Int16Array,Uint8Array,Int8Array};
   const arrays=(m.args.ranges||[]).map(a=>[arrayKey(a),new types[a.type](raw.buffer,raw.byteOffset+a.offset,a.length)]);
   return {arrays};
  };
  load().then(result=>this.onmessage?.({data:{id:m.id,result}}),e=>this.onmessage?.({data:{id:m.id,error:e.message}}));
 }
 terminate(){this.closed=true;}
};
const canvasHost=document.createElement('div');canvasHost.id='twin-canvas';canvasHost.clientWidth=128;canvasHost.clientHeight=128;document.body.append(canvasHost);
const twinStatus=document.getElementById('twin-status');twinStatus.textContent='';
window.chfBase='http://test/';
await bootCooked();
assert.equal(pagehideAdds,1,'bootCooked must register a single pagehide listener');
window.__cooked?.dispose();document.getElementById('twin-cooked-controls')?.remove();canvasHost.remove();
window.addEventListener=origWinAdd;globalThis.fetch=origFetch;
console.log('PASS mount, lamp changes, settled idle, saved limits, lost context and all failure messages with usable menu');
"""

if __name__ == '__main__':
    run(FIXTURE + SCRIPT)
    from twin_editor_dom import PRELUDE, run_node
    from test_twin_baked_layout_js import ROOT
    code, output = run_node(PRELUDE + LIFECYCLE, {'root': ROOT.as_posix()}, timeout=90)
    print('\n'.join(line for line in output.splitlines() if not line.startswith('VALIDATE_RUN:')))
    assert code == 0
    import json
    from services.twin_panel_tests import validate
    for line in output.splitlines():
        if line.startswith('VALIDATE_RUN:'):
            validate(json.loads(line.partition(':')[2]))
