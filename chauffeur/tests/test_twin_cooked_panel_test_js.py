"""Cooked stages on the real demo cook, with clocks and rendering controlled."""
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.demo_seed import COOKED_VIEWER_FIXTURE
from test_twin_baked_layout_js import PREFIX, ROOT
from twin_editor_dom import run_node

SCRIPT = r"""
const {createCookedStages,COOKED_STAGES,withoutReflectionLookups,kitchenLamp}=await import(file('static/twin/cooked/panel_stages.js'));
const {createPanelTest,STAGES}=await import(file('static/twin/panel_test.js'));
const {rebuildDraws}=await import(file('static/twin/cooked/viewer.js'));
const {rebuildMaterial}=await import(file('static/twin/cooked/materials.js'));
const {uploadDraws}=await import(file('static/twin/cooked/upload.js'));
const {plainLoad}=await import(file('tests/cooked_helpers.js'));
assert.deepEqual(COOKED_STAGES,['rest','orbit','orbit-half','no-plants','no-models','no-reflections','no-textures','empty','room','room-look','lamp','rest-again']);
assert.deepEqual(STAGES,['rest','orbit','orbit-half','empty','no-models','no-plants','room','room-look','room-walk','lamp','home-update','rest-again']);
const f=await fixture(undefined,undefined,false,true);
const loaded=await plainLoad({api:async p=>p==='api/house/cooked'?Response.json(f.packed.cook):new Response(f.packed.files.get(p.split('/').at(-1)))});
const {rebuildTextures}=await import(file('static/twin/cooked/materials.js'));
const maps=await rebuildTextures(loaded.scene,loaded.files,{readArray:loaded.readArray});
const badKinds=structuredClone(loaded.scene);badKinds.draws[0].kinds[0]={unknown:2};
assert.throws(()=>F.validateScene(badKinds,loaded.cook),/invalid kinds/);
const saved=loaded.scene,scene=new THREE.Scene(),camera=new THREE.PerspectiveCamera();
const materials=saved.materials.map(d=>rebuildMaterial(d,{textures:maps,bindings:saved.bindings,sum:{texture:null},manifest}));
const draws=await rebuildDraws(saved,{files:loaded.files,readArray:loaded.readArray,materials,scene,pause:async()=>{}});
let clock=0,ratio=1,compiles=0,settleAt=0,sumSteps=0,pendingSteps=0;
const view={saved,scene,camera,draws,textures:maps,views:saved.views.map(v=>v.name),view:'overview',
 controls:{target:new THREE.Vector3(),enabled:true,autoRotate:false},lamps:structuredClone(saved.light.lamps),lightRevision:0,
 renderer:{getPixelRatio:()=>ratio,setPixelRatio:x=>ratio=x},
 go(name){this.view=name;const i=this.views.indexOf(name);draws.show(i);camera.position.fromArray(saved.views[i].camera.position);this.controls.target.fromArray(saved.views[i].camera.target);},
 buildMaterial:(data,textures=maps)=>rebuildMaterial(data,{textures,bindings:saved.bindings,sum:{texture:null},manifest}),
 compile:async()=>{compiles++;},render(){},
 settled(){if(pendingSteps && clock>=settleAt){sumSteps+=pendingSteps;pendingSteps=0;}return !pendingSteps && clock>=settleAt;},
 async waitForLight(){if(pendingSteps){sumSteps+=pendingSteps;pendingSteps=0;}clock=Math.max(clock,settleAt);},
 setLamps(changes){for(const c of changes){this.lamps.find(l=>l.id===c.id).on=c.on;}settleAt=clock+100;pendingSteps=3;},
};
view.go('overview');
// The fixture has no glow positions by default. Add one invented saved point.
saved.light.glow.items=[{id:'test',lamp:'invented',kind:'point',position:[0,1,0]}];
view.lamps.push({...structuredClone(view.lamps[0]),id:'far',members:['far'],onRgb:[100,100,100]});
saved.light.glow.items.push({id:'far',lamp:'far',kind:'point',position:[100,100,100]});
assert.equal(kitchenLamp(view).id,'lamp','position and intensity choose the strongest light near the target');
const enter=createCookedStages(view,()=>clock),state=()=>draws.rows.map(r=>[r.mesh.visible,r.mesh.material,r.mesh.parent,r.mesh.geometry,r.mesh.frustumCulled,r.mesh.matrixAutoUpdate,r.mesh.matrixWorldAutoUpdate]);
for(const name of COOKED_STAGES){
 const before=state(),undo=[],was=ratio,original=camera.position.clone();
 const stage=await enter(name,{defer:f=>undo.push(f)});
 const prepared=compiles;
 stage.frame?.(3000);stage.beforeDraw?.();stage.afterDraw?.();
 assert.equal(compiles,prepared,'No compile during frames');
 if(name==='no-plants')assert(draws.rows.filter(r=>r.pass==='plant' || r.kinds?.[0]?.plant).every(r=>!r.mesh.visible));
if(name==='no-models')assert(draws.rows.filter(r=>r.kinds?.[0]?.model).every(r=>!r.mesh.visible));
 if(name==='empty')assert(draws.rows.every(r=>!r.mesh.visible));
 if(name==='no-textures') {
  for(const row of draws.rows) if(row.mesh.visible && row.mesh.material.map) assert.equal(row.mesh.material.map.image.width,1);
 }
 if(name==='orbit-half')assert.equal(ratio,.5);
 if(name==='lamp'){
  assert.equal(view.lamps[0].on,true);stage.measure();stage.beforeDraw();
  clock+=25;view.lightRevision++;stage.afterDraw();assert.equal(stage.metrics.first_change_ms,25);
  clock+=75;stage.afterDraw();assert.equal(stage.metrics.settled_light_ms,100);
 }
 for(const f of undo.reverse())f();
 assert.deepEqual(state(),before,name+' exact restore');assert.equal(ratio,was);assert(camera.position.equals(original));
}
// Plant normal pictures are part of no-textures, too; light arrays stay intact.
const textured=saved.materials.find(m=>m.maps.map!==undefined);
textured.options.data.plantSurfaceMap={type:'Texture',value:textured.maps.map};
let surfaceUndo=[];await enter('no-textures',{defer:f=>surfaceUndo.push(f)});
const surface=draws.rows.map(r=>r.mesh.material.userData.plantSurfaceMap).find(Boolean);
assert.equal(surface.image.width,1);surfaceUndo.reverse().forEach(f=>f());
delete textured.options.data.plantSurfaceMap;
// Finding 14a: ORM roughnessMap+metalnessMap sharing an index reuse one 1x1 texture so the ORM shader matches.
const ormMat=saved.materials.find(m=>m.options?.rich==='rich');
assert(ormMat,'fixture has a rich material');
{
 const sharedIdx=saved.materials.find(m=>m.maps.map!==undefined).maps.map;
 const origRough=ormMat.maps.roughnessMap, origMetal=ormMat.maps.metalnessMap;
 ormMat.maps.roughnessMap=sharedIdx; ormMat.maps.metalnessMap=sharedIdx;
 const origBuilt=view.buildMaterial(ormMat,maps);
 let ormUndo=[];await enter('no-textures',{defer:f=>ormUndo.push(f)});
 const replaced=draws.rows.find(r=>saved.draws[draws.rows.indexOf(r)].show[0]?.material===saved.materials.indexOf(ormMat)).mesh.material;
 assert.equal(replaced.customProgramCacheKey(),origBuilt.customProgramCacheKey(),'no-textures keeps ORM 1-sample program');
 origBuilt.dispose(); ormUndo.reverse().forEach(f=>f());
 if(origRough===undefined)delete ormMat.maps.roughnessMap;else ormMat.maps.roughnessMap=origRough;
 if(origMetal===undefined)delete ormMat.maps.metalnessMap;else ormMat.maps.metalnessMap=origMetal;
}
// Finding 14b: single-key kinds like {other:N} do not fall back to the legacy heuristic.
const plantRow=draws.rows.find(r=>r.pass==='plant');
assert(plantRow,'fixture has a plant draw');
{
 const savedKinds=plantRow.kinds; plantRow.kinds=[{other:2},{other:2}];
 let kUndo=[];await enter('no-plants',{defer:f=>kUndo.push(f)});
 assert(plantRow.mesh.visible,'{other:2} must not fall back to legacy plant heuristic');
 kUndo.reverse().forEach(f=>f()); plantRow.kinds=savedKinds;
}
const modelRow=draws.rows.find(r=>r.pass==='color');
assert(modelRow,'fixture has a color draw');
{
 const mData=saved.materials[saved.draws[draws.rows.indexOf(modelRow)].show[0].material];
 const savedKind=mData.options.kind, savedKinds=modelRow.kinds;
 mData.options.kind='model'; modelRow.kinds=[{other:2},{other:2}];
 let kUndo=[];await enter('no-models',{defer:f=>kUndo.push(f)});
 assert(modelRow.mesh.visible,'{other:2} must not fall back to legacy model heuristic');
 kUndo.reverse().forEach(f=>f()); mData.options.kind=savedKind; modelRow.kinds=savedKinds;
}
// A mixed draw uses the majority, and explicitly reports the wrong triangles.
const row=draws.rows.find(r=>r.pass==='low');row.kinds=[{model:1,other:1},null];
let undo=[];let stage=await enter('no-models',{defer:f=>undo.push(f)});
assert(!row.mesh.visible);assert.equal(stage.metrics.mixed_hidden_triangles,1);undo.reverse().forEach(f=>f());
row.kinds[0]={model:0,other:2};
// Shader variants keep light uniforms, but remove reflection texture reads.
const rich=materials.find(m=>m.userData.bakedRich);assert(rich);
withoutReflectionLookups(rich);const shader={...THREE.ShaderLib.basic,uniforms:{}};rich.onBeforeCompile(shader);
assert(!shader.fragmentShader.includes('textureLod(bakedRefl,'));assert(shader.fragmentShader.includes('bakedSum'));
// Batched uploads: an identical variant shared by two views is uploaded once.
const meshStates=state(),parents=draws.rows.map(r=>[r.mesh.parent,[...r.mesh.parent.children]]);
const renderer={getScissorTest:()=>false,getScissor:v=>v.set(0,0,64,64),setScissor(){},setScissorTest(){},
 render(helper){assert(helper.children.length);batches++;clock+=helper.children.length*2;for(const mesh of helper.children){assert(!uploaded.has(mesh.geometry));uploaded.add(mesh.geometry);}},initTexture(t){assert(!tex.has(t));tex.add(t);clock++;}};
let batches=0,uploaded=new Set(),tex=new Set(),yields=0;
await uploadDraws({renderer,scene,camera,rows:draws.rows,textures:[maps[0],maps[0],{}],now:()=>clock,yieldTurn:async()=>{yields++;},record(){}});
assert(batches<draws.rows.reduce((n,r)=>n+r.variants.filter(Boolean).length,0));assert.equal(uploaded.size,draws.geometries.size);assert.equal(tex.size,2);assert(yields>0);
console.log('Upload fake clock: '+draws.rows.reduce((n,r)=>n+r.variants.filter(Boolean).length,0)+' old small draws -> '+batches+' batched draws; '+uploaded.size+' unique geometries.');
assert.deepEqual(state(),meshStates);for(const [p,children] of parents)assert.deepEqual(p.children,children);
let abort=false;
await assert.rejects(()=>uploadDraws({renderer:{...renderer,render(){abort=true;throw Error('upload failed');}},scene,camera,rows:draws.rows,check(){if(abort)throw Error('cancelled');}}),/failed/);
assert.deepEqual(state(),meshStates);
let cancelled=false;
await assert.rejects(()=>uploadDraws({renderer:{...renderer,render(){clock+=12;}},scene,camera,rows:draws.rows,now:()=>clock,
 check(){if(cancelled)throw Error('cancelled');},yieldTurn:async()=>{cancelled=true;}}),/cancelled/);
assert.deepEqual(state(),meshStates,'cancellation restores flags and borrowed objects');
// Actual runner: every stage cleans up after stop or an exception, including
// asynchronous preparation. The emitted body is checked by Python's validator.
const flush=async()=>{for(let i=0;i<40;i++)await Promise.resolve();};
const canvas={width:128,height:128,addEventListener(){},removeEventListener(){}};
let savedBody;
function runner(extra={}){return createPanelTest({id:'b'.repeat(32),tier:'cooked',stages:COOKED_STAGES,canvas,text:{},
 ready:()=>true,settled:()=>view.settled(),lightingState:()=>'ready',stats:()=>({drawCalls:4,triangles:8,baked:{sum:{steps:sumSteps,tilesRebuilt:0,batches:0,restarts:0}}}),
 save:async data=>{savedBody=data;},now:()=>clock,memory:()=>null,setTimer:()=>0,clearTimer(){},enter,...extra});}
for(const name of ['no-plants','no-models','empty','no-reflections','no-textures']){
 const before=state();const test=runner({stages:[name]});test.beforeFrame(clock);await flush();await test.stop();assert.deepEqual(state(),before);
 const broken=runner({stages:[name],enter:async(n,scope)=>{await enter(n,scope);throw Error('stage');}});
 broken.beforeFrame(clock);await flush();await broken.saved;assert.deepEqual(state(),before);
}
const absent=runner({ready:()=>false,unavailable:()=>true});absent.beforeFrame(clock);await absent.saved;
assert.equal(savedBody.failure_code,'cooked-not-shown');assert.equal(savedBody.state,'failed');
console.log('VALIDATE_RUN:'+JSON.stringify(savedBody));
const test=runner();
for(let i=0;i<300&&!test.done;i++){
 clock+=1000;test.beforeFrame(clock);await flush();test.beforeDraw();test.afterDraw();test.afterFrame(clock,2,true);await flush();
}
await test.saved;assert.equal(savedBody.state,'finished');assert.deepEqual(savedBody.stages.map(r=>r.stage),COOKED_STAGES);
// Finding 8: rest-again awaits lamp's restored light before taking its baseline (0 leftover sum steps).
const restAgain=savedBody.stages.find(r=>r.stage==='rest-again');
assert.equal(restAgain.work.sum.steps,0,'rest-again must have zero leftover sum work from lamp restore');
console.log('VALIDATE_RUN:'+JSON.stringify(savedBody));
draws.dispose();materials.forEach(m=>m.dispose());
console.log('PASS cooked stages, restores, upload batching/dedup, lamp clocks, shader variants, saved runner and missing cook');
"""

if __name__ == '__main__':
    code, output = run_node(PREFIX + COOKED_VIEWER_FIXTURE + SCRIPT, {'root':ROOT.as_posix()}, timeout=90)
    print('\n'.join(line for line in output.splitlines() if not line.startswith('VALIDATE_RUN:')))
    assert code == 0
    from services.twin_panel_tests import validate
    for line in output.splitlines():
        if line.startswith('VALIDATE_RUN:'):
            validate(json.loads(line.partition(':')[2]))
