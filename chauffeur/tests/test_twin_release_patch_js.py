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
# Use the editor DOM with the real generator, yard, cover and view modules.
PREFIX = STRUCTURE.split('function stairFixture(', 1)[0]
a, b = PREFIX.index('const ALL ='), PREFIX.index('const RendererTypes =')
dom = LIVE_DOM[LIVE_DOM.index('const escaped ='):LIVE_DOM.index('// Serialise a node:')]
dom += "\nconst Element=class extends El {constructor(tag='div'){super(tag);}};globalThis.ResizeObserver=class {observe(){}disconnect(){}};globalThis.CustomEvent=class extends Event {constructor(n,o){super(n);this.detail=o?.detail;}};\n"
PREFIX = (PREFIX[:a] + dom + PREFIX[b:]).replace("new Element('canvas')", "document.createElement('canvas')")
PREFIX = PREFIX.replace("  if(url.endsWith('/twin_yard.js')){", r"""
  if(url.endsWith('/sky/sky_cover.js')){
    const loaded=next(url,{...ctx,format:'module'});
    const source=String(loaded.source).replace('export function writeWeatherOpen(', 'function writeWeatherOpenImpl(');
    return {...loaded,format:'module',source:source+`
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
PREFIX = PREFIX.replace('const patch=structureBuild(...args);', "const started=performance.now();const patch=structureBuild(...args);globalThis.releaseGeneration?.push({stage:globalThis.releasePhase,ms:performance.now()-started});")
PREFIX = PREFIX.replace("'$& globalThis.watchedYardBuilds?.push(plan);')", r"""'$& globalThis.watchedYardBuilds?.push(plan);').replace(
      'root.userData.adoptParts = () => {', 'const adoptParts = () => {').replace(
      '  const stopMaterials = part(\'materials\');',
      `  root.userData.adoptParts=()=>{const start=performance.now();try{return adoptParts();}finally{globalThis.releaseAdoptions?.push({stage:globalThis.releasePhase||'yard',ms:performance.now()-start});}};
         const stopMaterials = part('materials');`)""")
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
const {before,operation,answer}=input.row;
const ids=input.ids;for(const id of ids){if(!document.getElementById(id)){const n=document.createElement('div');n.id=id;document.body.append(n);}}
const v=await mount(before);v.afterNextRender=async()=>{};globalThis.editorView=v;await v.setEditableLevel(operation.building+':L1');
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
globalThis.releaseProfile=[];globalThis.releaseGeneration=[];globalThis.releaseAdoptions=[];
const stages=[];const settle=v.settle.bind(v);v.settle=async(p,o)=>{const start=performance.now();globalThis.releasePhase=o.op?'local':'answer';try{const result=await settle(p,o);stages.push({phase:releasePhase,path:result.path,ms:performance.now()-start});return result;}finally{globalThis.releasePhase=null;}};
globalThis.parityPlans=[];globalThis.structuralPatchCalls=[];
const save=window.__twinEditor.op(operation,{drag:true,local:local.plan,selection:{pieceId:operation.wall,buildingId:operation.building}});
for(let i=0;i<400&&!stages.length;i++)await wait(5);
assert.equal(stages[0]?.path,'patch','the actual editor local release must patch');
releaseAnswer();await save;for(let i=0;i<1000&&stages.length<2;i++)await wait(5);assert.equal(stages.length,2,'answer settle completes');await idle(v);
assert.equal(parityPlans.length,0,'no full generation in either editor settle');
assert.ok(stages.every(s=>s.path!=='rebuild'));
assert.ok(releaseAdoptions.every(row=>row.stage==='yard'),'yard adoption has its own task outside settles');
console.log('RELEASE_STAGES '+JSON.stringify({house:input.row.house,siteKeys:Object.keys(before.site||{}),yardChildren:v.scene.getObjectByName('yard')?.children.length,stages,patches:structuralPatchCalls.length,generation:releaseGeneration,weather:releaseProfile,adoptions:releaseAdoptions}));
const coldStart=releaseProfile.length;
const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
console.log('COLD_EXPOSURE '+JSON.stringify({house:input.row.house,weather:releaseProfile.slice(coldStart)}));
await wait(30);assert.deepEqual(escaped,[],'no asynchronous errors');assert.deepEqual(domErrors,[],'no UI callback errors');assert.deepEqual(notices,[],'no editor failures');window.dispatchEvent(new Event('pagehide'));v.dispose();console.log('Real editor release/answer parity passed');process.exit(0);
}catch(error){console.error(error);process.exit(1);}

"""

if __name__ == '__main__':
    try:
        kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
        kit['manifest'] = {}
        for row in answers():
            if row['operation']['op'] != 'move_wall':
                continue
            code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'row': row,
                'houseKit': kit, 'ids': template_ids(), 'stubs': STUBS}, timeout=300)
            print(output, flush=True)
            if code is None or code:
                sys.exit(code or 1)
    finally:
        from services import storage
        storage.db.close()
        gc.collect()
        shutil.rmtree(DATA_DIR)
