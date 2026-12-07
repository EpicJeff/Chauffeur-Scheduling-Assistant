"""Real editor release, live cover sampling and answer on the fixture/demo wall."""
from pathlib import Path
import gc
import json
import shutil
import sys
from twin_editor_dom import run_node
from twin_live_node_rig import PRELUDE as LIVE_DOM
from test_twin_structure_patch_js import DRIVER as STRUCTURE
from test_twin_server_answer_patch_js import answers, DATA_DIR
from test_twin_edit_queue_editor_js import STUBS, template_ids

ROOT = Path(__file__).resolve().parents[1]
def replace_checked(source, needle, replacement):
    assert needle in source, f'Missing test source patch: {needle}'
    return source.replace(needle, replacement)

# Use the editor DOM with the real generator, yard, cover and view modules.
PREFIX = STRUCTURE.split('function stairFixture(', 1)[0]
a, b = PREFIX.index('const ALL ='), PREFIX.index('const RendererTypes =')
dom = LIVE_DOM[LIVE_DOM.index('const escaped ='):LIVE_DOM.index('// Serialise a node:')]
dom += "\nconst Element=class extends El {constructor(tag='div'){super(tag);}};globalThis.ResizeObserver=class {observe(){}disconnect(){}};globalThis.CustomEvent=class extends Event {constructor(n,o){super(n);this.detail=o?.detail;}};\n"
PREFIX = replace_checked(PREFIX[:a] + dom + PREFIX[b:], "new Element('canvas')", "document.createElement('canvas')")
PREFIX = replace_checked(PREFIX, "  if(url.endsWith('/twin_yard.js')){", r"""
  if(url.endsWith('/twin_yard.js')){
    const loaded=next(url,{...ctx,format:'module'});
    let source=replaceSource(String(loaded.source),/export async function buildYard\([^\r\n]+\) \{/,
      '$& globalThis.watchedYardBuilds?.push(plan);');
    source=replaceSource(source,'root.userData.adoptParts = ({exposure = true} = {}) => {','const adoptParts = ({exposure = true} = {}) => {');
    source=replaceSource(source,"  const stopMaterials = part('materials');",
      `  root.userData.adoptParts=(...args)=>{const start=performance.now();try{return adoptParts(...args);}finally{globalThis.releaseAdoptions?.push({stage:globalThis.releasePhase||'yard',ms:performance.now()-start});}};
         const stopMaterials = part('materials');`);
    return {...loaded,format:'module',source};
  }
  if(url.endsWith('/twin_view.js')){
    const loaded=next(url,{...ctx,format:'module'});
    return {...loaded,format:'module',source:String(loaded.source).replace(
      'const sameCover = nextCover.key === twin.skyCover.key;',
      'const sameCover = nextCover.key === twin.skyCover.key; globalThis.postCoverChecks?.push({sameCover,postsOnly,staticSame:nextCover.staticKey===twin.skyCover.staticKey});')};
  }
  if(['/structure_patch.js','/opening_patch.js'].some(name=>url.endsWith(name))){
    const loaded=next(url,{...ctx,format:'module'});
    const name=url.endsWith('/structure_patch.js')?'structurePatch':'installOpeningPatch';
    const phase=name==='structurePatch'?'scope':'merge';
    const source=String(loaded.source).replace('export function '+name+'(', 'function '+name+'Impl(');
    return {...loaded,format:'module',source:source+`
      export function ${name}(...args){if('${phase}'==='merge'&&globalThis.generationPainted===false)throw Error('install ran before generation yielded');const start=performance.now();try{return ${name}Impl(...args);}
      finally{globalThis.releasePhases?.push({stage:globalThis.releasePhase||'release-check',phase:'${phase}',ms:performance.now()-start});}}`};
  }
  if(url.endsWith('/sky/sky_cover.js')){
    const loaded=next(url,{...ctx,format:'module'});
    let source=replaceSource(String(loaded.source),'export function writeWeatherOpen(', 'function writeWeatherOpenImpl(');
    source=replaceSource(source,'export function createSkyCover(', 'function createSkyCoverImpl(');
    source=replaceSource(source,'export async function writeWeatherOpenSliced(', 'async function writeWeatherOpenSlicedImpl(');
    source=replaceSource(source,'const pieces=previousPieces?restorePieces(previousPieces,coverTop,reuse.heightDirty):[];',
      '$& globalThis.releaseEdgeGraphs?.push({reused:!!reuse,restored:!!previousPieces,pieces:pieces.length});');
    return {...loaded,format:'module',source:source+`
      export function createSkyCover(...args){const start=performance.now();try{const cover=createSkyCoverImpl(...args);globalThis.releaseCovers?.push(cover);globalThis.releaseCoverReuse?.push({previous:!!args[2],warm:!!args[2]&&edgePieces.has(stateOf(args[2])),reused:reusePieces.has(stateOf(cover))});return cover;}
       finally{globalThis.releasePhases?.push({stage:globalThis.releasePhase||'yard',phase:'cover',ms:performance.now()-start});}}
      export function writeWeatherOpenSliced(root,cover,scale,previous,options={}){
        globalThis.releaseExposureRequests?.push({house:!!options.exclude,prepareEdges:!!options.prepareEdges});
        globalThis.releaseExposureActive=(globalThis.releaseExposureActive||0)+1;
        return writeWeatherOpenSlicedImpl(root,cover,scale,previous,{...options,
          ...(options.exclude&&globalThis.houseYield?{yieldFrame:()=>globalThis.houseYield?.()||Promise.resolve()}:{}),
          ...(!options.exclude&&globalThis.yardYield?{budget:0,yieldFrame:()=>globalThis.yardYield?.()||Promise.resolve()}:{}),
          onSlice:row=>{globalThis.releaseSlices?.push({...row,house:!!options.exclude});
          if(options.exclude)globalThis.houseSliceStarted=true;else globalThis.yardSliceStarted=true;options.onSlice?.(row);}})
          .finally(()=>globalThis.releaseExposureActive--);
      }
      export function writeWeatherOpen(root,cover,...args){
        if(!globalThis.releaseProfile)return writeWeatherOpenImpl(root,cover,...args);
        const start=performance.now(),row={stage:globalThis.releasePhase||'yard',name:root.name,samples:0,slabs:0,edges_ms:0};
        const sample=cover.staticOpen,slab=cover.slabOpen,edges=cover.clipEdges;
        cover.staticOpen=(...a)=>{row.samples++;return sample(...a);};
        cover.slabOpen=(...a)=>{row.slabs++;return slab(...a);};
        cover.clipEdges=(...a)=>{const t=performance.now();try{return edges(...a);}finally{row.edges_ms+=performance.now()-t;}};
        try{return writeWeatherOpenImpl(root,cover,...args);}
        finally{cover.staticOpen=sample;cover.slabOpen=slab;cover.clipEdges=edges;row.ms=performance.now()-start;globalThis.releaseProfile.push(row);}
      }`};
  }
  if(url.endsWith('/twin_yard.js')){ """)
PREFIX = replace_checked(PREFIX, 'const patch=structureBuild(...args);', "const started=performance.now();const patch=structureBuild(...args);globalThis.releaseGeneration?.push({stage:globalThis.releasePhase,ms:performance.now()-started});")
PREFIX = replace_checked(PREFIX, 'const patch=structureBuild(...args);', r"""
if(args[5]?.slices)args[5]={...args[5],slices:{...args[5].slices,onSlice:row=>{
 if(row.phase==='complete'){globalThis.generationPainted=false;setTimeout(()=>globalThis.generationPainted=true,0);}
 globalThis.releaseBuildSlices?.push(row);globalThis.onBuildSlice?.(row);
}}};
const patch=structureBuild(...args);globalThis.releaseBuilt?.push(patch);
""")
# Assert every loaded-module patch, including the inherited yard/scope loader.
PREFIX = replace_checked(PREFIX, 'String(loaded.source).replace(', 'replaceSource(String(loaded.source),')
PREFIX = r"""
function replaceSource(source,needle,replacement){
 if(typeof needle==='string'?!source.includes(needle):!needle.test(source))throw Error('Missing module patch: '+needle);
 return source.replace(needle,replacement);
}
""" + PREFIX
DRIVER = PREFIX + r"""
try {
setTimeout(()=>{console.error("RELEASE TIMEOUT");process.exit(1);},90000);
Object.assign(kit,input.houseKit);const notices=[];window.showGlobalAlert=text=>notices.push(text);window.promptConfirm=async()=>true;
// Chrome also runs the wet-ground field in idle tasks. Exercise that lane
// explicitly; the default Node rig has no requestIdleCallback at all.
const idleTasks=new Set();
globalThis.requestIdleCallback=fn=>{
 const timer=setTimeout(()=>{idleTasks.delete(timer);const start=performance.now();try{fn({timeRemaining:()=>5});}
  finally{globalThis.releaseProfile?.push({stage:'idle',ms:performance.now()-start});}},0);
 idleTasks.add(timer);return timer;
};
globalThis.cancelIdleCallback=timer=>{idleTasks.delete(timer);clearTimeout(timer);};
globalThis.__THREE_MESH=T.Mesh;globalThis.__THREE_BOX=T.BoxGeometry;globalThis.__THREE_STD=T.MeshStandardMaterial;
const {before,operation}=input.row;
let answer=input.row.answer;
if(input.equalAnswer){answer=structuredClone(applyLocal(before,operation).plan);answer.buildings[0].src={person:true};}
const {planRenderKey}=await import(file('static/twin/scene_parity.js'));
const equalRender=planRenderKey(answer)===planRenderKey(applyLocal(before,operation).plan);
const ids=input.ids;for(const id of ids){if(!document.getElementById(id)){const n=document.createElement('div');n.id=id;document.body.append(n);}}
const v=await mount(before);v.afterNextRender=async()=>{};globalThis.editorView=v;await v.setEditableLevel(operation.building+':L1');
assert.ok(input.stubs.includes('CARDS_URL'),'stub module patch exists');
const stubs=data(input.stubs.replace('CARDS_URL',file('static/twin/editor/cards.js')));
registerHooks({resolve(spec,ctx,next){
 if(ctx.parentURL===file('static/twin/editor/editor.js')&&!['./api.js','./history.js','./lighting.js','./edit_queue.js','./local_ops.js','./icons.js','./dock.js','./dialog.js','./context_menu.js','./house_materials.js','./visibility.js','./device_placement.js','../scene_parity.js'].includes(spec))return {url:stubs,shortCircuit:true};
 return next(spec,ctx);
}});
let shown=before,round=0,releaseAnswer;const gate=new Promise(r=>releaseAnswer=r);
const response=body=>({ok:true,status:200,text:async()=>JSON.stringify(body),json:async()=>body});
const state=()=>({plan:shown,model:shown,rounds:[{id:round}],round,cost:{},build:null});
globalThis.fetch=window.fetch=async(url,init={})=>{
 const path=String(url).split('api/house/')[1];
 if(path.startsWith('editor/state'))return response(state());
 if(path==='editor/session')return response({});
 if(path==='editor/sheets')return response({sources:[],page_roles:[],place:{buildings:[]}});
 if(path==='materials'||path==='editor/library')return response([]);
 if(path==='twin/weather-state')return response({lawn:{grass_type:'cool'}});
 if(path==='twin/kit/modern_farmhouse')return response(kit);
 if(path==='editor/op'){await gate;shown=answer;round++;return response({...state(),words:'Saved',summary:'Saved'});}
 return {ok:false,status:404,json:async()=>({}),text:async()=>''};
};
const {boot}=await import(file('static/twin/editor/editor.js'));await boot();
assert.ok(window.__editor.ready,'real editor boot');
v.setWeatherPreview('rain');
assert.ok(v.state.weatherPreview,'real wet weather preview is active');
for(let i=0;i<2000&&idleTasks.size;i++)await wait(5);
assert.equal(idleTasks.size,0,'initial weather field is warm before measuring release');
for(const id of ['houses-panel','cc-confirm-modal','cc-input-modal','cc-choice-modal']){const n=document.getElementById(id);if(n){n.hidden=true;n.classList.add('hidden');}}
const local=applyLocal(before,operation);assert.ok(local);
v.rebuildLevel(operation.building,'L1',local.plan,local.touched,{keep:true});
globalThis.releaseProfile=[];globalThis.releaseGeneration=[];globalThis.releaseAdoptions=[];globalThis.releasePhases=[];globalThis.releaseSlices=[];
globalThis.releaseBuildSlices=[];
const stages=[];const settle=v.settle.bind(v);v.settle=async(p,o)=>{const start=performance.now();globalThis.releasePhase=o.op?'local':'answer';try{const result=await settle(p,o);stages.push({phase:releasePhase,path:result.path,ms:performance.now()-start});return result;}finally{globalThis.releasePhase=null;}};
globalThis.parityPlans=[];globalThis.structuralPatchCalls=[];
let cpu=null;
if(input.profileCPU){const {Session}=await import('node:inspector');cpu=new Session();cpu.connect();await new Promise((r,j)=>cpu.post('Profiler.enable',e=>e?j(e):r()));await new Promise((r,j)=>cpu.post('Profiler.start',e=>e?j(e):r()));}
let resumeHouse;const houseGate=new Promise(r=>resumeHouse=r);
globalThis.houseYield=()=>houseGate;globalThis.houseSliceStarted=false;
const save=window.__twinEditor.op(operation,{drag:true,local:local.plan,selection:{pieceId:operation.wall,buildingId:operation.building}});
for(let i=0;i<2000&&!globalThis.houseSliceStarted;i++)await wait(5);
assert.ok(houseSliceStarted,'release reaches deferred house exposure');
assert.equal(stages.length,0,'settled signal waits for final exposure slice');
assert.equal(v.houseSettling,true);assert.equal(window.__editor.editRefreshIdle(),false);
assert.equal((await v.verifyParity()).ok,null,'parity cannot certify partial house exposure');
delete globalThis.houseYield;resumeHouse();
for(let i=0;i<400&&!stages.length;i++)await wait(5);
assert.equal(stages[0]?.path,'patch','the actual editor local release must patch');
if(cpu){const {profile}=await new Promise((r,j)=>cpu.post('Profiler.stop',(e,v)=>e?j(e):r(v)));cpu.disconnect();const nodes=new Map(profile.nodes.map(n=>[n.id,n.callFrame])),times=new Map();for(let i=0;i<profile.samples.length;i++){const frame=nodes.get(profile.samples[i]),key=frame.functionName+' '+frame.url.split('/').at(-1);times.set(key,(times.get(key)||0)+profile.timeDeltas[i]/1000);}console.log('RELEASE_CPU '+JSON.stringify([...times].sort((a,b)=>b[1]-a[1]).slice(0,25)));}
const geometryBefore=new Map();v.scene.traverse(o=>{if(!o.geometry)return;for(let p=o;p;p=p.parent)if(p.name==='yard')return;geometryBefore.set(o,o.geometry);});
releaseAnswer();await save;await wait(50);
if(equalRender){
 assert.equal(stages.length,1,'equal-render answer installs nothing, including provenance changes');
 for(const [o,g] of geometryBefore)assert.equal(o.geometry,g,'equal answer keeps geometry');
}else{
 for(let i=0;i<1000&&stages.length<2;i++)await wait(5);assert.equal(stages.length,2,'answer settle completes');
}
await idle(v);
assert.equal(parityPlans.length,0,'no full generation in either editor settle');
assert.ok(stages.every(s=>s.path!=='rebuild'));
assert.ok(releaseAdoptions.every(row=>row.stage==='yard'),'yard adoption has its own task outside settles');
assert.ok(releaseBuildSlices.length>1,'release generation yields in multiple tasks');
const sliceSummary=rows=>({count:rows.length,total_ms:rows.reduce((sum,r)=>sum+r.ms,0),max_ms:Math.max(0,...rows.map(r=>r.ms))});
const installs=Object.groupBy(releasePhases.filter(r=>r.phase!=='scope'),r=>r.stage);
console.log('RELEASE_STEPS '+JSON.stringify({generation:releaseBuildSlices,exposure:releaseSlices,
 house:sliceSummary(releaseSlices.filter(r=>r.house)),yard:sliceSummary(releaseSlices.filter(r=>!r.house)),
 largest_ms:Math.max(0,...releaseBuildSlices.map(r=>r.ms),...releaseSlices.map(r=>r.ms),
  ...Object.values(installs).map(rows=>rows.reduce((sum,r)=>sum+r.ms,0)))}));
console.log('RELEASE_STAGES '+JSON.stringify({house:input.row.house,equalRender,siteKeys:Object.keys(before.site||{}),yardChildren:v.scene.getObjectByName('yard')?.children.length,stages,patches:structuralPatchCalls.length,generation:releaseGeneration,phases:releasePhases,weather:releaseProfile,adoptions:releaseAdoptions,slices:{count:releaseSlices.length,total_ms:releaseSlices.reduce((n,r)=>n+r.ms,0),max_ms:Math.max(0,...releaseSlices.map(r=>r.ms))}}));
const coldStart=releaseProfile.length;
const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
assert.deepEqual(parityPlans.at(-1),v.plan,'parity uses the accepted public plan, including provenance');
console.log('COLD_EXPOSURE '+JSON.stringify({house:input.row.house,weather:releaseProfile.slice(coldStart)}));
await wait(30);assert.deepEqual(escaped,[],'no asynchronous errors');assert.deepEqual(domErrors,[],'no UI callback errors');assert.deepEqual(notices,[],'no editor failures');window.dispatchEvent(new Event('pagehide'));v.dispose();console.log('Real editor release/answer parity passed');process.exit(0);
}catch(error){console.error(error);process.exit(1);}

"""

POST_DRIVER = DRIVER.split('const local=applyLocal(before,operation);assert.ok(local);', 1)[0] + r"""
// The live harness selects the first porch post, moves its handle one foot
// along X, then releases through the real editor op/answer lane.
const {createHandles}=await import(file('static/twin/editor/handles.js'));
const b=before.buildings.find(b=>b.id===operation.building),abort=new AbortController();
v.setPlanCamera(b.id+':L1');v.setView(b.id+':L1');
const publications=[],setWeatherPlan=v.precipitation.setPlan.bind(v.precipitation);
v.precipitation.setPlan=(...args)=>{publications.push({exposing:!!globalThis.releaseExposureActive,dragging:handles.active()});return setWeatherPlan(...args);};
const handles=createHandles({view:v,getPlan:()=>shown,
 getSelection:()=>({kind:'porch_post',id:operation.post,building:b.id}),canEdit:()=>true,drag:{},signal:abort.signal,
 onCommit:op=>{answer=structuredClone(applyLocal(before,op).plan);answer.buildings.find(b=>b.id===op.building).src={person:true};
  return window.__twinEditor.op(op,{drag:true,selection:{pieceId:operation.post,buildingId:b.id}});}});
const handle={...handles.handles().find(h=>h.kind==='porch_post'),building:b.id,level:'L1'};
assert.equal(handle.id,operation.post);
const event=at=>{const p=v.screenOfFloor(at[0],at[1],b.id+':L1');return {clientX:p[0],clientY:p[1],button:0};};
assert.ok(handles.begin(event(handle.at),handle));
const dragFrames=[];
for(let step=1;step<=10;step++){
 const start=performance.now();handles.update(event([handle.at[0]+step/10,handle.at[1],handle.at[2]]),{free:false});
 dragFrames.push(performance.now()-start);
}
console.log('POST_DRAG_FRAMES '+JSON.stringify({house:input.row.house,ms:dragFrames,max_ms:Math.max(...dragFrames)}));
globalThis.releaseProfile=[];globalThis.releaseSlices=[];globalThis.releasePhases=[];globalThis.postCoverChecks=[];globalThis.releaseCovers=[];globalThis.releaseCoverReuse=[];globalThis.releaseEdgeGraphs=[];
const stages=[],settle=v.settle.bind(v);
v.settle=async(p,o)=>{const start=performance.now();const result=await settle(p,o);stages.push({path:result.path,ms:performance.now()-start});return result;};
// Sum synchronous execution including promise continuations into each Node
// timer/immediate task. Waiting time is excluded; every post-release task is
// printed, while regression assertions below describe work, never CPU speed.
const {createHook}=await import('node:async_hooks');const kinds=new Map(),tasks=[];
const releaseAt=performance.now();let current={kind:'pointerup',at:0,ms:0},started=0;tasks.push(current);
const hook=createHook({init(id,type){kinds.set(id,type);},destroy(id){kinds.delete(id);},
 before(id){const kind=kinds.get(id);if(kind==='Timeout'||kind==='Immediate'){current={kind,at:performance.now()-releaseAt,ms:0};tasks.push(current);}started=performance.now();},
 after(){current.ms+=performance.now()-started;}});
hook.enable();const start=performance.now(),save=handles.finish(false);current.ms+=performance.now()-start;
for(let i=0;i<2000&&!stages.length;i++)await wait(5);
assert.ok(stages.length,'post cover debt must be settled before the answer');
releaseAnswer();await save;
for(let i=0;i<2000&&(!window.__editor.editRefreshIdle()||v.yardSettling||v.exposureSettling);i++)await wait(5);
await wait(100);hook.disable();
console.log('POST_RELEASE_TASKS '+JSON.stringify({baseline:input.baseline||null,stages,
 largest_ms:Math.max(...tasks.map(t=>t.ms)),tasks,cover:postCoverChecks,edgeGraphs:releaseEdgeGraphs,publications,phases:releasePhases,weather:releaseProfile,slices:releaseSlices}));
if(!input.measureOnly){
 assert.equal(stages.length,1,'one settle pays the deferred post cover; equal answer installs nothing');
 assert.equal(stages[0].path,'patch','post release replaces the complete porch owner');
 assert.ok(releaseCoverReuse.some(c=>c.previous&&c.warm&&c.reused),'post release inherits the warm edge pieces from the previous live cover');
 // An identical demo cover inherits its complete cached graph and builds
 // nothing. Any graph work that is needed must consume the previous pieces.
 assert.ok(releaseEdgeGraphs.every(g=>g.reused),'post release never builds a cold graph');
 assert.ok(releaseSlices.some(s=>s.phase==='edges'),'post prepares graph before weather render');
 assert.ok(publications.length,'weather eventually accepts the released cover');
 assert.ok(publications.every(p=>!p.exposing&&!p.dragging),'weather never starts a cold graph before post exposure prepares reuse');
}
const liveCover=releaseCovers.at(-1),{createSkyCover}=await import(file('static/twin/sky/sky_cover.js'));
const coldCover=createSkyCover(v.plan,v.roofSurfaces);
assert.deepEqual(liveCover.clipEdges(),coldCover.clipEdges(),'reused sliced graph equals cold graph exactly');
const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
assert.deepEqual(escaped,[]);assert.deepEqual(domErrors,[]);assert.deepEqual(notices,[]);
abort.abort();window.dispatchEvent(new Event('pagehide'));v.dispose();process.exit(0);
}catch(error){console.error(error);process.exit(1);}
"""

CANCEL_DRIVER = PREFIX + r"""
Object.assign(kit,input.houseKit);
globalThis.__THREE_MESH=T.Mesh;globalThis.__THREE_BOX=T.BoxGeometry;globalThis.__THREE_STD=T.MeshStandardMaterial;
const {before,operation}=input.row,local=applyLocal(before,operation);
// Refusal boundaries for schema-3 local wall following, including batches.
{
 const p=corpusFixture(),b=p.buildings[0];b.roofs[0].plate=17;
 b.roofs[0].edges[1]={wall:'upper-w1',wall_offset:0};
 const op={op:'move_wall',building:'a',wall:'upper-w1',by:-1};
 assert.equal(applyLocal(p,op),null,'roof-hosted point waits for the authoritative changed roof');
 assert.equal(applyLocal(p,{op:'batch',ops:[op]}),null,'batch also discards unsupported roof-point preview');
 b.items=b.items.filter(p=>!p.host?.roof);
 assert.ok(applyLocal(p,op),'same roof move without hosted points is supported');
 const window=b.openings.find(o=>o.id==='window');window.width=11;
 const shorten={op:'move_joint',building:'a',joint:'j2',to:[12,10]};
 assert.equal(applyLocal(p,shorten),null,'wall-hosted piece no longer fits');
 window.width=9+5e-10;
 const exact=applyLocal(p,shorten);assert.ok(exact,'within EPS of exact fit keeps the local preview');
 assert.equal(exact.plan.buildings[0].openings.find(o=>o.id==='window').at,.5+window.width/2,'near-fit preview clamps like the server');
 window.width=9+5e-8;
 assert.equal(applyLocal(p,shorten),null,'clearly over exact fit refuses the preview');
 window.width=3;assert.ok(applyLocal(p,shorten),'narrow piece still follows');
 b.roof.choices=[{stale:true}];for(const s of b.roof.sections)delete s.block;
 assert.equal(applyLocal(p,op).plan.buildings[0].roof.choices,undefined,'empty derived choices drop stale records');
}
const v=await mount(before);
try{
 v.rebuildLevel(operation.building,'L1',local.plan,local.touched,{keep:true});
 globalThis.releaseBuilt=[];globalThis.releaseBuildSlices=[];globalThis.releasePhases=[];
 let replaced=false;
 globalThis.onBuildSlice=()=>{
  if(replaced)return;replaced=true;
  // A real newer preview arrives while the old detached patch has geometry.
  v.rebuildLevel(operation.building,'L1',before,null,{keep:true});
 };
 const result=await v.settle(local.plan);
 assert.equal(result.path,'superseded');assert.ok(replaced);
 assert.ok(releaseBuilt.length);assert.ok(releaseBuilt.every(p=>p.root.userData.disposed),'superseded partial roots disposed');
 assert.equal(releasePhases.filter(r=>r.phase==='merge').length,0,'no stale patch installed');
 delete globalThis.onBuildSlice;
 assert.equal((await v.settle(before)).path,'patch');await idle(v);
 assert.equal((await v.verifyParity()).ok,true,'newest preview can pay retained debt');
 // A second settle increments the actual view revision, independently of
 // the per-building preview stamp tested above.
 let newer=null;releasePhases.length=0;
 globalThis.onBuildSlice=()=>{delete globalThis.onBuildSlice;newer=v.settle(before);};
 assert.equal((await v.settle(local.plan)).path,'superseded');assert.ok(newer);await newer;await idle(v);
 assert.equal(releasePhases.filter(r=>r.phase==='merge').length,0,'new revision installs no old owners');
 assert.ok(releaseBuilt.at(-1).root.userData.disposed);
 assert.equal((await v.verifyParity()).ok,true);
 // Gesture start also abandons off-scene generation, preserving preview debt.
 let gesture=false;v.isGestureActive=()=>gesture;
 globalThis.onBuildSlice=()=>{gesture=true;};
 assert.equal((await v.settle(local.plan)).path,'superseded');
 assert.ok(releaseBuilt.at(-1).root.userData.disposed);gesture=false;
 delete globalThis.onBuildSlice;
 assert.equal((await v.settle(local.plan)).path,'patch');await idle(v);
 assert.equal((await v.verifyParity()).ok,true);
 // A preview after installation can cancel an unfinished exposure pass. A
 // later opening-only settle must still finish that house debt.
 let resume;const exposureGate=new Promise(r=>resume=r);
 globalThis.houseSliceStarted=false;globalThis.houseYield=()=>exposureGate;
 const exposing=v.settle(before);
 for(let i=0;i<2000&&!globalThis.houseSliceStarted;i++)await wait(5);
 assert.ok(houseSliceStarted);
 const latest=structuredClone(before),b=latest.buildings.find(b=>b.id===operation.building);
 const opening=b.openings.find(o=>o.wall&&o.at>1);assert.ok(opening);opening.at+=.2;
 v.rebuildLevel(operation.building,'L1',latest,null,{keep:true});
 delete globalThis.houseYield;resume();
 assert.equal((await exposing).path,'superseded');assert.equal(v.exposureSettling,true);
 await v.settle(latest);await idle(v);assert.equal(v.exposureSettling,false);
 const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
 console.log('Generation cancellation, disposal and retry passed');
}finally{delete globalThis.onBuildSlice;delete globalThis.houseYield;v.dispose();}
process.exit(0);
"""

INTERRUPT_DRIVER = DRIVER.split('const local=applyLocal(before,operation);assert.ok(local);', 1)[0] + r"""
const local=applyLocal(before,operation);v.rebuildLevel(operation.building,'L1',local.plan,local.touched,{keep:true});
let dragging=false,pressed=false;globalThis.editorTestDragging=()=>dragging;
const paths=[],settle=v.settle.bind(v);
v.settle=async(...args)=>{const r=await settle(...args);paths.push(r.path);return r;};
globalThis.onBuildSlice=()=>{if(pressed)return;pressed=true;dragging=true;};
const save=window.__twinEditor.op(operation,{drag:true,local:local.plan});
for(let i=0;i<2000&&!paths.length;i++)await wait(5);
assert.equal(paths[0],'superseded');assert.equal(v.houseSettling,false);
assert.equal(v.hasPendingPreview(),true);assert.equal(window.__editor.editRefreshIdle(),false);
assert.equal((await v.verifyParity()).ok,null,'stretched preview cannot certify parity');
delete globalThis.onBuildSlice;
if(input.end==='escape')document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
dragging=false;
if(input.end==='escape')document.dispatchEvent(new KeyboardEvent('keyup',{key:'Escape',bubbles:true}));
else {const event=new Event('pointerup');event.pointerId=7;document.dispatchEvent(event);}
await sceneOptions.onGestureEnd();
for(let i=0;i<2000&&!paths.includes('patch');i++)await wait(5);
assert.ok(paths.includes('patch'),'gesture end retries superseded scope without another commit');
releaseAnswer();await save;await idle(v);
for(let i=0;i<2000&&!window.__editor.editRefreshIdle();i++)await wait(5);
assert.equal(window.__editor.editRefreshIdle(),true);
assert.equal(v.hasPendingPreview(),false);assert.equal((await v.verifyParity()).ok,true);
assert.deepEqual(notices,[]);console.log('Gesture '+input.end+' repays superseded generation');
window.dispatchEvent(new Event('pagehide'));v.dispose();process.exit(0);
}catch(error){console.error(error);process.exit(1);}
"""

EXPOSURE_DEBT_DRIVER = DRIVER.split('const local=applyLocal(before,operation);assert.ok(local);', 1)[0] + r"""
const yard=v.scene.getObjectByName('yard'),neutral=yard.userData.bakeNeutral;
const matrix=neutral.matrix.clone(),auto=neutral.matrixAutoUpdate;
const assertNeutral=()=>{assert.deepEqual(neutral.matrix.elements,matrix.elements);assert.equal(neutral.matrixAutoUpdate,auto);};
let resumeYard;const yardGate=new Promise(r=>resumeYard=r);
let resumePaused;const pausedGate=new Promise(r=>resumePaused=r);let yardWaits=0;
globalThis.yardSliceStarted=false;globalThis.yardYield=()=>{assertNeutral();return ++yardWaits===1?yardGate:pausedGate;};
await v.settle(before);
for(let i=0;i<2000&&!globalThis.yardSliceStarted;i++)await wait(5);
assert.ok(yardSliceStarted,'old yard exposure has yielded');assertNeutral();
let dragging=true;globalThis.editorTestDragging=()=>dragging;
resumeYard();
for(let i=0;i<2000&&yardWaits<2;i++)await wait(5);
assert.ok(yardWaits>=2,'yard writer pauses on the active gesture');
const {createHandles}=await import(file('static/twin/editor/handles.js'));
const abort=new AbortController();let releasedOp;
v.setPlanCamera(operation.building+':L1');v.setView(operation.building+':L1');
const handles=createHandles({view:v,getPlan:()=>shown,
 getSelection:()=>({kind:'porch_post',id:operation.post,building:operation.building}),canEdit:()=>true,drag:{},signal:abort.signal,
 onCommit:op=>{releasedOp=op;}});
const handle={...handles.handles().find(h=>h.kind==='porch_post'),building:operation.building,level:'L1'};
const event=at=>{const p=v.screenOfFloor(at[0],at[1],operation.building+':L1');return {clientX:p[0],clientY:p[1],button:0};};
assert.ok(handles.begin(event(handle.at),handle));handles.update(event([handle.at[0]+1,handle.at[1],handle.at[2]]),{free:false});
await handles.finish(false);assert.ok(releasedOp);
const local=applyLocal(before,releasedOp);assert.ok(local);
assert.equal(v.hasPendingPreview(),true);assertNeutral();
let resumeHouse;const houseGate=new Promise(r=>resumeHouse=r);
globalThis.houseSliceStarted=false;globalThis.houseYield=()=>houseGate;
dragging=false;delete globalThis.yardYield;resumePaused();
const releasing=v.settle(local.plan,{op:operation.op,buildingId:operation.building,levelId:'L1'});
for(let i=0;i<2000&&!globalThis.houseSliceStarted;i++)await wait(5);
assert.ok(houseSliceStarted,'post release reaches house exposure');assertNeutral();
const latest=structuredClone(local.plan),b=latest.buildings.find(b=>b.id===operation.building);
const opening=b.openings.find(o=>o.wall&&o.at>1);assert.ok(opening);opening.at+=.2;
v.rebuildLevel(b.id,'L1',latest,{openings:[opening.id]},{keep:true});
assert.equal(v.hasPendingPreview(),true,'cancelled house exposure remains payable');
assert.equal(window.__editor.editRefreshIdle(),false);
delete globalThis.houseYield;resumeHouse();
await releasing;
globalThis.releaseExposureRequests=[];
const publications=[],publish=v.precipitation.setPlan.bind(v.precipitation);
v.precipitation.setPlan=(...args)=>{publications.push(args[0]);return publish(...args);};
await v.settle(latest);await idle(v);assertNeutral();
assert.ok(releaseExposureRequests.some(r=>r.house&&r.prepareEdges),'opening settle repays the superseded porch graph preparation');
assert.equal(v.hasPendingPreview(),false);assert.equal(v.exposureSettling,false);
assert.equal(window.__editor.editRefreshIdle(),true);
assert.ok(publications.includes(latest),'weather consumers republish after exposure debt clears');
const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
console.log('Paused yard, post release and opening preview repay exposure with cold parity');abort.abort();
window.dispatchEvent(new Event('pagehide'));v.dispose();process.exit(0);
}catch(error){console.error(error);process.exit(1);}
"""

if __name__ == '__main__':
    try:
        kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
        kit['manifest'] = {}
        for row in answers():
            if row['operation']['op'] == 'update_porch_post':
                code, output = run_node(POST_DRIVER, {'root': ROOT.as_posix(), 'row': row,
                    'houseKit': kit, 'ids': template_ids(), 'stubs': STUBS}, timeout=300)
                print(output, flush=True)
                if code is None or code:
                    sys.exit(code or 1)
                if row['house'] == 'fixture':
                    code, output = run_node(EXPOSURE_DEBT_DRIVER, {'root': ROOT.as_posix(), 'row': row,
                        'houseKit': kit, 'ids': template_ids(), 'stubs': STUBS}, timeout=300)
                    print(output, flush=True)
                    if code is None or code:
                        sys.exit(code or 1)
            if row['operation']['op'] != 'move_wall':
                continue
            code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'row': row,
                'houseKit': kit, 'ids': template_ids(), 'stubs': STUBS}, timeout=300)
            print(output, flush=True)
            if code is None or code:
                sys.exit(code or 1)
            if row['house'] == 'fixture':
                code, output = run_node(CANCEL_DRIVER, {'root': ROOT.as_posix(), 'row': row,
                    'houseKit': kit}, timeout=300)
                print(output, flush=True)
                if code is None or code:
                    sys.exit(code or 1)
                for end in ['click', 'escape']:
                    code, output = run_node(INTERRUPT_DRIVER, {'root': ROOT.as_posix(), 'row': row,
                        'houseKit': kit, 'ids': template_ids(), 'stubs': STUBS, 'end': end}, timeout=300)
                    print(output, flush=True)
                    if code is None or code:
                        sys.exit(code or 1)
            if row['house'] == 'demo':
                code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'row': row,
                    'houseKit': kit, 'ids': template_ids(), 'stubs': STUBS, 'equalAnswer': True}, timeout=300)
                print(output, flush=True)
                if code is None or code:
                    sys.exit(code or 1)
    finally:
        from services import storage
        storage.db.close()
        gc.collect()
        shutil.rmtree(DATA_DIR)
