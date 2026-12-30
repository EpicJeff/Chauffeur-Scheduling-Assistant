"""Execute the panel controller in node; time and graphics are deterministic doubles."""
import subprocess
import tempfile
from pathlib import Path
import sys

SCRIPT = r"""
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {registerHooks} from 'node:module';
const rootUrl = new URL('../', pathToFileURL(process.argv[2]));
registerHooks({resolve(spec,ctx,next){if(spec==='three')return {url:new URL('vendor/three-r187/three.module.js',rootUrl).href,shortCircuit:true};if(spec.startsWith('three/addons/'))return {url:new URL('vendor/three-r187/addons/'+spec.slice(13),rootUrl).href,shortCircuit:true};return next(spec,ctx);}});
const {createPanelTest, STAGES, createViewerStages, createGpuTimer, contentRoom} = await import(pathToFileURL(process.argv[2]));
assert.deepEqual(STAGES, ['rest','orbit','orbit-half','empty','no-models','no-plants','room','room-look','room-walk','lamp','home-update','rest-again']);
const flush = async () => { for(let i=0;i<30;i++) await Promise.resolve(); };
function harness({gap=1000, clockScale=1, failStage=null, failures=0, status=null, settle=true, street=true, lampSettled=true, restoreFails=false, lighting='ready',tier='baked',plantCards=tier==='baked'?'baked':'plain',neighbourhood={enabled:false,showing:false}}={}) {
  let liveCount=0, clock=0, entered=[], restored=[], saves=[], calls=0, draws=0, changed=false;
  const timers=new Map(); let seq=0;
  const canvas={width:1920,height:1080,listeners:{},addEventListener(n,f){this.listeners[n]=f;},removeEventListener(n){delete this.listeners[n];}};
  const text={textContent:''};
  const test=createPanelTest({id:'a'.repeat(32), tier,plantCards,gpu:'Test GPU',canvas,text,
    now:()=>clock*clockScale, ready:()=>true, settled:()=>settle, lightingWaits:()=>settle?[]:['exposure'], streetSettled:()=>street, lightingState:()=> lighting,neighbourhood:()=>({...neighbourhood}),
    stats:()=>({drawCalls:12,triangles:100,baked:{reflections:{steps:draws,captures:draws},sum:{steps:draws,tilesRebuilt:draws},daylight:{redraws:draws}}}),
    memory:()=>null, timer:null, liveUpdates:()=>({count:liveCount,ms:liveCount*3}),
    setTimer:(f,ms)=>{const id=++seq;timers.set(id,{at:clock+ms,f});return id;},clearTimer:id=>timers.delete(id),
    save:async data=>{calls++;if(calls<=failures)throw Object.assign(Error('offline'),{status});saves.push(structuredClone(data));},
    enter:(stage,scope)=>{entered.push(stage);changed=true;scope.defer(()=>{changed=false;restored.push(stage);if(restoreFails)throw Error('restore');});
      if(stage===failStage) throw Error('synthetic');
      return {frame(){draws++;},settled:()=>stage!=='lamp'||lampSettled};}
  });
  const tick=async()=>{clock+=gap;liveCount++;for(const [id,t]of [...timers])if(t.at<=clock){timers.delete(id);t.f();}
    test.beforeFrame(clock);test.beforeDraw();test.afterDraw();test.afterFrame(clock,7);await flush();};
  return {test,canvas,text,tick,entered,restored,saves,set lighting(v){lighting=v;},set street(v){street=v;},get changed(){return changed;},get clock(){return clock;},get calls(){return calls;}};
}
async function finish(h){for(let i=0;i<1300&&!h.test.done;i++) await h.tick();assert.equal(h.test.done,true);}
let probe=harness({tier:'low',lighting:{state:'failed',reason:'No usable baked lighting'}});
await finish(probe);assert.equal(probe.saves.at(-1).lighting_details.reason,'No usable baked lighting');
console.log('VALIDATE_RUN:'+JSON.stringify(probe.saves.at(-1)));
probe=harness({tier:'low',lighting:{state:'failed',reason:'x'.repeat(161)}});
await finish(probe);assert.equal(probe.saves.at(-1).lighting_details.reason.length,160);
for(const reason of [null,42,'']) {
 const p=harness({tier:'low',lighting:{state:'failed',reason}});await p.tick();
 assert.equal(p.saves.at(-1).lighting_details.reason,undefined);await p.test.stop();
}
const {readFileSync}=await import('node:fs');
const source=readFileSync(new URL('twin/twin_view.js',rootUrl),'utf8');
const waitsSource=source.slice(source.indexOf('    lightingWaits() {'),source.indexOf('    get houseRoot()',source.indexOf('    lightingWaits() {')));
const makeWaits=new Function('view','firstPictureReady','compiling','rebuildWork','plantsPending','wantsBaked','lightingStatus','bakedViewer','lightingHandover',
 'return ({'+waitsSource+'});');
for(const baked of [false,true]) {
 for(const blocker of [null,'house','first-picture','compiling','rebuild','plants','yard','house-settling','exposure',...(baked?['baked-light']:['handover','live-lighting','lighting'])]) {
  const view={ready:blocker!=='house',yardSettling:blocker==='yard',houseSettling:blocker==='house-settling',exposureSettling:blocker==='exposure',live:{lightingReady:()=>blocker!=='live-lighting'}};
  const obj=makeWaits(view,blocker!=='first-picture',blocker==='compiling',blocker==='rebuild',blocker==='plants',baked,
   ()=>({state:blocker==='lighting'?'loading':'ready'}),{settled:()=>blocker!=='baked-light'},{pending:()=>blocker==='handover'});
  view.lightingWaits=obj.lightingWaits;
  assert.deepEqual(obj.lightingWaits(),blocker?[blocker]:[]);
  assert.equal(obj.lightingSettled(),blocker===null);
 }
}
for (const failures of [1,10000]) {
 const p=harness({status:400,failures});await p.tick();
 assert.equal(p.calls,failures===1?3:4);
 await p.test.stop();
 assert.match(p.text.textContent,failures===1?/last step is saved/:/could not be saved/);
 if(failures===1){assert.equal(p.saves[0].lighting_details,undefined);assert.equal(p.saves[0].loading,undefined);}
}
probe=harness({settle:false,street:false});
for(let i=0;i<95;i++)await probe.tick();
assert.deepEqual(probe.saves.at(-1).loading.map(r=>r.at_ms),[30000,60000,90000]);
assert.ok(probe.saves.at(-1).loading.every(r=>r.frames>0&&r.waiting_for.includes('exposure')&&r.waiting_for.includes('street')));
probe.canvas.listeners.webglcontextlost({});await flush();
assert.equal(probe.saves.at(-1).state,'context-lost');assert.equal(probe.saves.at(-1).loading.at(-1).at_ms,95000);
// Exercise twenty minutes of scheduler ticks with a slower measurement clock
// so the existing ten-minute load deadline does not terminate the retention test.
probe=harness({settle:false,clockScale:.4});
for(let i=0;i<1200;i++)await probe.tick();
const retained=probe.saves.at(-1).loading;
assert.equal(retained.length,24);
assert.deepEqual(retained.slice(0,4).map(r=>r.at_ms),[12000,24000,36000,48000]);
assert.equal(retained.at(-1).at_ms,480000);
await probe.test.stop();
let h=harness();await finish(h);
assert.deepEqual(h.entered,STAGES);assert.deepEqual(h.restored,STAGES);assert.equal(h.changed,false);
assert.equal(h.saves.at(-1).state,'finished');assert.match(h.text.textContent,/Finished. The numbers are saved/);
for(const s of h.saves.at(-1).stages){assert.ok(s.frames>=5);assert.ok(s.measure_ms>=5000);assert.equal(s.mean_ms,1000);assert.equal(s.script_ms,7);assert.equal(s.gpu_ms,null);assert.equal(s.memory,null);assert.ok(s.live_updates>0);assert.equal(s.live_update_ms,3);assert.ok(s.work.reflections.steps>0);}
assert.equal(h.saves.filter(s=>s.stages.at(-1)?.state==='started').length,12);
console.log('PASS stage order, measurements, counters and success restore');
for(const plantCards of ['plain','live-pending','live','baked']){
 const probe=harness({tier:'low',plantCards});await probe.tick();
 assert.equal(probe.saves.at(-1).plant_cards,plantCards);await probe.test.stop();
}
let actualCards='live';const changing=harness({tier:'low',plantCards:()=>actualCards});
await changing.tick();assert.equal(changing.saves.at(-1).plant_cards,'live');
actualCards='plain';await changing.test.stop();assert.equal(changing.saves.at(-1).plant_cards,'plain');
actualCards='live';
let kind='live';const sticky=harness({tier:'low',plantCards:()=>kind});await sticky.tick();kind='plain';
for(let i=0;i<20;i++)await sticky.tick();kind='live-pending';await finish(sticky);assert.equal(sticky.saves.at(-1).plant_cards,'live-pending');
console.log('PASS plant card kind saved at save time, including pending and late fallback');
for(const enabled of [false,true])for(const showing of [false,true]){
 const neighbourhood={enabled,showing};h=harness({neighbourhood});await h.tick();
 assert.equal(h.saves.at(-1).neighbourhood_enabled,enabled);assert.equal(h.saves.at(-1).neighbourhood_showing,showing);
 assert.equal(h.saves.at(-1).stages[0].neighbourhood_showing,showing);
 neighbourhood.showing=!showing;await finish(h);
 assert(h.saves.at(-1).stages.slice(1).every(s=>s.neighbourhood_showing===!showing));
}
console.log('PASS neighbourhood enabled/showing header and per-stage showing');
h=harness({lighting:{state:'partial',reason:'receivers-missing',pieces:2,totalPieces:4,vertices:12,totalVertices:24,
  names:['yard: driveway'],fullLow:false,tryingAgain:false}});await finish(h);
for(const value of [h.saves.at(-1),...h.saves.at(-1).stages]) {
  assert.equal(value.lighting_state,'partial');assert.equal(value.lighting_details.reason,'receivers-missing');
  assert.equal(value.lighting_details.vertices,12);assert.deepEqual(value.lighting_details.names,['yard: driveway']);
}
h=harness({lighting:{state:'ready',updating:true,lightCover:false,fullLow:false,pieces:0,totalPieces:4}});await finish(h);
for(const value of [h.saves.at(-1),...h.saves.at(-1).stages]) {
  assert.equal(value.lighting_state,'ready');assert.equal(value.lighting_details.lightCover,false);
  assert.equal(value.lighting_details.fullLow,false);assert.equal(value.lighting_details.pieces,0);
}
h=harness({failStage:'empty'});await finish(h);assert.equal(h.saves.at(-1).state,'finished');assert.equal(h.changed,false);assert.deepEqual(h.entered,STAGES);assert.equal(h.saves.at(-1).stages.find(s=>s.stage==='empty').state,'failed');
h=harness({restoreFails:true});await finish(h);assert.equal(h.saves.at(-1).state,'failed');assert.deepEqual(h.entered,['rest']);
console.log('PASS restore after throw');
h=harness({gap:5000});await finish(h);for(const s of h.saves.at(-1).stages){assert.ok(s.elapsed_ms<=60000);assert.ok(s.frames>=5);assert.equal(s.mean_ms,5000);}
console.log('PASS five-second frames are bounded');
h=harness({gap:5000,lampSettled:false});await finish(h);
const lampLimit=h.saves.at(-1).stages.find(s=>s.stage==='lamp');assert.equal(lampLimit.limited,true);assert.equal(lampLimit.elapsed_ms,60000);assert.equal(lampLimit.settled,false);
console.log('PASS an unsettled lamp hits its sixty-second ceiling');
h=harness({failures:2});await finish(h);assert.equal(h.calls,h.saves.length+2);assert.equal(h.saves.at(-1).state,'finished');
h=harness({failures:10000});await finish(h);assert.deepEqual(h.entered,STAGES);assert.match(h.text.textContent,/could not be saved/);
console.log('PASS two retries and exhausted saves do not stop stages');
h=harness();await h.tick();await h.tick();h.canvas.listeners.webglcontextlost({});await flush();
assert.equal(h.test.done,true);assert.equal(h.saves.at(-1).state,'context-lost');assert.equal(h.saves.at(-1).stage,'rest');assert.equal(h.changed,false);
console.log('PASS lost context is saved with active stage');
h=harness({settle:false,gap:5000});while(!h.entered.length)await h.tick();assert.equal(h.saves.at(-1).start_reason,'timeout');assert.ok(h.saves.at(-1).load_ms>=600000);h.test.stop();await flush();
console.log('PASS ten-minute load deadline');
h=harness({street:false});await h.tick();assert.deepEqual(h.entered,[]);assert.match(h.text.textContent,/waiting for the street/);
h.street=true;await h.tick();assert.deepEqual(h.entered,['rest']);assert.equal(h.saves.at(-1).street_settled,true);h.test.stop();await flush();
h=harness({street:false,gap:5000});while(!h.entered.length)await h.tick();assert.equal(h.saves.at(-1).start_reason,'timeout');assert.equal(h.saves.at(-1).street_settled,false);h.test.stop();await flush();
h=harness({street:true,neighbourhood:{enabled:false,showing:false}});await h.tick();assert.deepEqual(h.entered,['rest']);assert.equal(h.saves.at(-1).street_settled,true);h.test.stop();await flush();
console.log('PASS street late, street deadline and neighbourhood off');

for(const lighting of ['low','loading',{state:'partial',fullLow:true},{state:'ready',lightCover:true}]) {
 h=harness({lighting,gap:5000});await h.tick();assert.deepEqual(h.entered,[]);
 assert.match(h.text.textContent,/waiting for Baked.*still showing Low/);
 await finish(h);assert.equal(h.saves.at(-1).state,'failed');assert.equal(h.saves.at(-1).failure_code,'baked-not-shown');
 assert.deepEqual(h.entered,[]);assert.match(h.text.textContent,/Baked is not showing/);
}
h=harness({lighting:{state:'partial',fullLow:true,changed:{map:1}}});await h.tick();h.lighting={state:'partial',fullLow:false};await h.tick();
assert.deepEqual(h.entered,['rest']);h.lighting={state:'partial',fullLow:true,changed:{position:1}};await h.tick();
assert.match(h.text.textContent,/Baked is not showing; this run does not count/);
h.lighting='ready';await finish(h);assert.match(h.text.textContent,/Baked is not showing; this run does not count/);
assert.equal(h.saves.at(-1).stages[0].lighting_state,'partial');assert.deepEqual(h.saves.at(-1).stages[0].lighting_details.changed,{position:1});
h=harness({tier:'low',lighting:'low'});await finish(h);assert.deepEqual(h.entered,STAGES);
console.log('PASS Baked waiting, failure, recovery, persistent warning, recorded Low step and unchanged Low tier');
const rooms={buildings:[{id:'b',items:[{room:'small'},{room:'small'}],lights:[{room:'large'}],rooms:[{id:'small',polygon:[[0,0],[1,0],[1,1]]},{id:'large',polygon:[[0,0],[5,0],[5,5]]}]}]};
assert.equal(contentRoom(rooms).room,'small');rooms.buildings[0].items.pop();assert.equal(contentRoom(rooms).room,'large');rooms.buildings[0].rooms[0].polygon=rooms.buildings[0].rooms[1].polygon;assert.equal(contentRoom(rooms).room,'large');rooms.buildings[0].rooms.reverse();assert.equal(contentRoom(rooms).room,'large');
// Exercise the real stage adapter, including ephemeral hiding and local lamp restoration.
class V {constructor(x=0,y=0,z=0){Object.assign(this,{x,y,z});}clone(){return new V(this.x,this.y,this.z);}sub(v){this.x-=v.x;this.y-=v.y;this.z-=v.z;return this;}set(x,y,z){Object.assign(this,{x,y,z});return this;}}
let ratio=1, nav=[], lampRestored=0, localLamps=0, restores=0;
const mesh=(data)=>({isMesh:true,visible:true,userData:data,material:{name:'test'},parent:null});
const imported=mesh({modelLod:true}), plant=mesh({kind:'planting'}), wall=mesh({kind:'wall'});
const view={plan:{buildings:[{id:'b',rooms:[{id:'small',polygon:[[0,0],[1,0],[1,1],[0,1]]},{id:'large',polygon:[[0,0],[5,0],[5,5],[0,5]]}]}]},
  controls:{enabled:true,autoRotate:false,target:new V()},camera:{position:new V(10,8,10),lookAt(){}},
  scene:{traverse(fn){[imported,plant,wall].forEach(fn);}},
  renderer3:{getPixelRatio:()=>ratio,setPixelRatio:v=>{ratio=v;}},
  saveView:()=>({state:{view:'ext'}}),restoreView(){restores++;},cancelCameraMotion(){},
  levels:{go(n){nav.push(n);return true;}},
  live:{panelTestLamp(room){assert.equal(room.room,'large');localLamps++;return ()=>lampRestored++;}},
  lightingSettled:()=>true};
const stages=createViewerStages(view);
for(const name of STAGES){const clean=[];const s=stages(name,{defer:f=>clean.push(f)});s.frame?.(1000);
  if(name==='orbit-half')assert.equal(ratio,.5);
  s.beforeDraw?.();
  if(name==='empty')assert.ok([imported,plant,wall].every(o=>!o.visible));
  if(name==='no-models'){assert.equal(imported.visible,false);assert.equal(wall.visible,true);}
  if(name==='no-plants'){assert.equal(plant.visible,false);assert.equal(wall.visible,true);}
  s.afterDraw?.();for(const f of clean.reverse())f();assert.equal(ratio,1);assert.ok([imported,plant,wall].every(o=>o.visible));assert.equal(view.controls.enabled,true);
}
assert.equal(localLamps,1);assert.equal(lampRestored,1);assert.ok(nav.some(n=>n.room==='large'));assert.equal(restores,12);
// A combined Baked batch must not silently hide unrelated house geometry.
const mixed=mesh({snapRanges:[{count:6,frameRow:{kind:'model',record:{node:imported}}},{count:3,frameRow:{kind:'surface',record:{node:wall}}}]});
const traverse=view.scene.traverse;view.scene.traverse=fn=>fn(mixed);
const undo=[];const mixedStage=stages('no-models',{defer:f=>undo.push(f)});
mixedStage.beforeDraw();assert.equal(mixed.visible,false);assert.equal(mixedStage.metrics.mixed_hidden_triangles,1);mixedStage.afterDraw();
let walks=0;view.scene.traverse=fn=>{walks++;fn(mixed);};mixedStage.beforeDraw();mixedStage.afterDraw();mixedStage.beforeDraw();mixedStage.afterDraw();assert.equal(walks,0);
for(const f of undo.reverse())f();view.scene.traverse=traverse;
view.scene.traverse=fn=>fn(mixed);mixed.userData.snapRanges[0].count=1;const kept=stages('no-models',{defer(){}});kept.beforeDraw();assert.equal(mixed.visible,true);assert.equal(kept.metrics.mixed_kept_triangles,1/3);kept.afterDraw();
console.log('PASS real adapter room area, render scale, hiding and local lamp');
// A graphics query reports real nanoseconds only when available and never while disjoint.
assert.equal(createGpuTimer({getExtension:()=>null}),null);
let deleted=0,disjoint=false;const gl={QUERY_RESULT_AVAILABLE:1,QUERY_RESULT:2,getExtension:()=>({TIME_ELAPSED_EXT:3,GPU_DISJOINT_EXT:4}),
 createQuery:()=>({}),beginQuery(){},endQuery(){},getParameter:()=>disjoint,getQueryParameter:(q,k)=>k===1?true:7000000,deleteQuery(){deleted++;}};
const timer=createGpuTimer(gl);timer.begin();timer.end();assert.deepEqual(timer.read(),[7]);disjoint=true;timer.begin();timer.end();assert.deepEqual(timer.read(),[]);timer.stop();assert.equal(deleted,2);
// Real scene events refresh the cache once when a late object attaches.
const {Group,Mesh,BoxGeometry,MeshBasicMaterial,PerspectiveCamera,Vector3}=await import(new URL('vendor/three-r187/three.module.js',rootUrl));
const scene=view.scene;view.scene=new Group();let visited=0;const original=view.scene.traverse.bind(view.scene);view.scene.traverse=fn=>{visited++;original(fn);};
const clean=[],cached=stages('no-models',{defer:f=>clean.push(f)});const late=new Mesh(new BoxGeometry(),new MeshBasicMaterial());late.userData.modelLod=true;view.scene.add(late);cached.beforeDraw();assert.equal(late.visible,false);cached.afterDraw();cached.beforeDraw();cached.afterDraw();assert.equal(visited,2);for(const f of clean.reverse())f();view.scene=scene;
// Exercise actual camera poses: a look turns around the eye and walking stays
// on the inside of a short room even though the requested distance is one metre.
view.camera=new PerspectiveCamera();view.controls.target=new Vector3(0,1,-1);
view.levels.go=n=>{view.camera.position.set(0,1,0);return true;};
view.plan={buildings:[{id:'b',rooms:[{id:'r',polygon:[[-1,-1],[1,-1],[1,1],[-1,1]]}]}]};
let updates=0;view.live.panelTestUpdate=()=>updates++;
const adapter=createViewerStages(view);
const lookStage=adapter('room-look',{defer(){}}), eye=view.camera.position.clone();
lookStage.frame(2500);lookStage.beforeDraw();assert.ok(view.camera.position.equals(eye));
const direction=view.camera.getWorldDirection(new Vector3());assert.ok(Math.abs(direction.x)>.1);
const walkStage=adapter('room-walk',{defer(){}});
for(let ms=0;ms<=10000;ms+=100){walkStage.frame(ms);walkStage.beforeDraw();assert.ok(Math.abs(view.camera.position.z)<.3048);}
assert.ok(view.camera.position.distanceTo(eye)>.01);
const home=adapter('home-update',{defer(){}});
for(const ms of [0,500,1000,1500,2000,3000]){home.frame(ms);home.beforeDraw();}
assert.equal(updates,3);assert.equal(home.metrics.updates,3);assert.ok(home.metrics.update_ms>=0);assert.ok(home.metrics.update_worst_ms>=home.metrics.update_ms);
// Low batching retains provenance even after its model parent is detached.
const {mergeStatic}=await import(new URL('twin/twin_generator.js',rootUrl));
const batchRoot=new Group(),modelRoot=new Group(),material=new MeshBasicMaterial();modelRoot.userData.modelMaterialKey=['invented'];
modelRoot.add(new Mesh(new BoxGeometry(),material));batchRoot.add(modelRoot);batchRoot.add(new Mesh(new BoxGeometry(),material));
mergeStatic(batchRoot);let batch;batchRoot.traverse(o=>{if(o.userData.merged)batch=o;});
assert.ok(batch);assert.equal(batch.userData.snapRanges.filter(r=>r.panelModel).length,1);
view.scene=batchRoot;const low=adapter('no-models',{defer(){}});low.beforeDraw();assert.equal(batch.visible,false);assert.equal(low.metrics.mixed_hidden_triangles,12);low.afterDraw();
console.log('PASS fixed-eye look, bounded walking, local update cadence and Low model provenance');
console.log('PASS optional graphics timer and disjoint rejection');
"""

MOUNT_CHECK = r"""
const panelLoaded = () => loaded.some(url => url.endsWith('/panel_test.js'));
location.search = '?tier=low';
const plain = await mount({viewer:true, tier:'low', bake:false});
assert.equal(plain.panelTest,undefined);assert.equal(panelLoaded(),false);plain.dispose();
location.search = '?tier=low&paneltest=1&plantlight=1';
const editor = await mount({viewer:true, tier:'low', bake:false}, 'editor-shell');
assert.equal(editor.panelTest,undefined);assert.equal(panelLoaded(),false);editor.dispose();
const saved = [];
const otherFetch = globalThis.fetch;
globalThis.fetch = async (path, init) => {
  if (String(path).endsWith('/panel-tests')) {saved.push(JSON.parse(init.body));return Response.json({});}
  return otherFetch(path,init);
};
const tested = await mount({viewer:true, tier:'low', bake:false});
assert(tested.panelTest);assert(panelLoaded());
for(let j=0;j<30;j++)await Promise.resolve();
assert.equal(saved.at(-1).plant_cards,'live-pending','fixture has no planted trees');
// A card that falls back after the test was mounted must reach the saved run.
Object.defineProperty(tested,'plantCards',{configurable:true,get:()=>'plain'});
assert.equal(saved.at(-1).neighbourhood_enabled,tested.neighbourhoodEnabled);
assert.equal(saved.at(-1).neighbourhood_showing,!!tested.neighbourhood?.group.parent);
assert.equal(document.querySelector('.twin-panel-test').style.cssText.includes('pointer-events:none'),true);
const {createViewerStages} = await import(file('static/twin/panel_test.js'));
const {GLTFLoader} = await import('three/addons/loaders/GLTFLoader.js');
const glb = Object.values(input.furniture)[0];
const importedScene = (await new GLTFLoader().parseAsync(Uint8Array.from(Buffer.from(glb,'base64')).buffer,'')).scene;
importedScene.userData.modelMaterialKey = ['invented-demo-glb'];
tested.houseRoot.add(importedScene);
// A real imported GLB mesh is hidden only for its draw, never detached or rebound.
let imported;
importedScene.traverse(o=>{if(o.isMesh && o.visible)imported??=o;});
assert(imported, 'invented house has an imported model');
const undo=[], stage=createViewerStages(tested)('no-models',{defer:fn=>undo.push(fn)});
const parent=imported.parent, geometry=imported.geometry;
stage.beforeDraw();assert.equal(imported.visible,false);stage.afterDraw();
for(const fn of undo.reverse())fn();
assert.equal(imported.visible,true);assert.equal(imported.parent,parent);assert.equal(imported.geometry,geometry);
// Run the entry point and actual animation callback; no browser or graphics context is opened.
let at=performance.now();const realNow=performance.now;
Object.defineProperty(performance,'now',{configurable:true,value:()=>at});
try {
  for(let i=0;i<200&&!tested.panelTest.done;i++){
    at+=5000;tested.renderer3.animationLoop();
    for(let j=0;j<30;j++)await Promise.resolve();
  }
  assert.equal(tested.panelTest.done,true);
  for(let j=0;j<30;j++)await Promise.resolve();
  assert.equal(saved.at(-1).state,'finished');
  assert.equal(saved.at(-1).plant_cards,'plain','the mounted test reads the kind late');
  assert.deepEqual(saved.at(-1).stages.map(s=>s.stage),['rest','orbit','orbit-half','empty','no-models','no-plants','room','room-look','room-walk','lamp','home-update','rest-again']);
  assert(!fetchPaths.some(path=>/control|turn_on|turn_off|toggle/.test(path)));
} finally {Object.defineProperty(performance,'now',{configurable:true,value:realNow});tested.dispose();}
console.log('PASS real viewer entry point, lazy import, editor isolation, imported models and local-only requests');
"""

if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / 'panel.mjs'
        script.write_text(SCRIPT, encoding='utf-8')
        result = subprocess.run(['node', str(script), str(root / 'static/twin/panel_test.js')],
                                capture_output=True, text=True, encoding='utf-8')
    print('\n'.join(line for line in result.stdout.splitlines() if not line.startswith('VALIDATE_RUN:')) + result.stderr)
    if result.returncode:
        raise SystemExit(result.returncode)
    import json
    sys.path.insert(0, str(root))
    from services.twin_panel_tests import validate
    for line in result.stdout.splitlines():
        if line.startswith('VALIDATE_RUN:'):
            validate(json.loads(line.partition(':')[2]))
    from test_twin_baked_viewer_js import MOUNT
    from twin_editor_dom import PRELUDE, run_node
    sys.path.insert(0, str(root))
    from services.twin_library import kit
    from tools.demo_seed import demo_plan, demo_furniture_glbs
    from base64 import b64encode
    prefix = MOUNT[:MOUNT.index('const importedBaked')]
    code, output = run_node(PRELUDE + prefix + MOUNT_CHECK, {'root':root.as_posix(), 'plan':demo_plan(),
        'kit':kit('modern_farmhouse'), 'furniture':{k:b64encode(v).decode('ascii')
            for k, (_, _, v) in demo_furniture_glbs().items()}}, timeout=180)
    print(output)
    raise SystemExit(code)
