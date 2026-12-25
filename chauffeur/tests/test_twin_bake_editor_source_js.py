"""Mounted editor/viewer neutral bake-source parity, without a browser."""
import json
from pathlib import Path
import sys
from test_twin_yard_reuse_js import PREFIX
from twin_editor_dom import run_node
import test_twin_baker_js as B
ROOT = Path(__file__).resolve().parents[1]
DRIVER = PREFIX.replace("return url.startsWith('file:')", r"""if (url.endsWith('/twin_yard.js')) {
    const loaded=next(url,{...ctx,format:'module'}),source=String(loaded.source);
    return {...loaded,format:'module',source:source.replace('export async function buildYard(', 'async function buildYardImpl(')+
      '\nexport async function buildYard(...args){if(globalThis.__holdYard && !args[3]?.bakeSource)await globalThis.__holdYard;return buildYardImpl(...args);}'};
  }
  return url.startsWith('file:')""").replace("url.startsWith('file:') && url.endsWith('.js')", "url.startsWith('file:') && url.endsWith('.js') && !/basis/i.test(url)") + r"""
import {createRequire} from 'node:module';
const THREE = await import('three');
Object.assign(Renderer.prototype,{getDrawingBufferSize:v=>v.set(1440,900),getViewport:v=>v.set(0,0,1440,900),setViewport(){},getScissor:v=>v.set(0,0,1440,900),setScissor(){},getScissorTest:()=>false,setScissorTest(){}});
globalThis.__THREE_MESH=THREE.Mesh;globalThis.__THREE_BOX=THREE.BoxGeometry;globalThis.__THREE_STD=THREE.MeshStandardMaterial;
const {mountTwin}=await import(file('static/twin/twin_view.js'));
const {buildAtlas}=await import(file('static/twin/bake/atlas.js'));
const {atlasJob}=await import(file('static/twin/bake/atlas_transport.js'));
const {bakeSource,isBakeRoot}=await import(file('static/twin/bake/source.js'));
const {materialParts}=await import(file('static/twin/bake/bindings.js'));
const {createBaker,bakeLayout,encodePage,decodePage}=await import(file('static/twin/bake/baker.js'));
const host=editor=>{const h=new Element();if(editor){const shell=new Element();shell.className='editor-shell';shell.append(h);}return h;};
location.search='?test=1';
globalThis.requestIdleCallback=fn=>setImmediate(fn);
globalThis.fetch=async url=>String(url).endsWith('/plants')?Response.json({revision:0,species:{}})
  :String(url).endsWith('/plant-mixes')?Response.json({revision:0,mixes:{}}):new Promise(()=>{});
const plan=input.plan, kit=input.kit;
plan.site ||= {};plan.site.hardscape ||= [];plan.site.hardscape.push({id:'bake-editor-pad',polygon:[[0,0],[10,0],[10,10],[0,10]],material:'concrete'});
const layout={room:{density:1,page:256,gutter:2}};
const viewer=await mountTwin(host(false),{plan:structuredClone(plan),kit,tier:'high',bake:true});
const editor=await mountTwin(host(true),{plan:structuredClone(plan),kit,tier:'high',bake:true});
let vr,er,v,e;
const roots=()=>{vr=viewer.scene.children.find(isBakeRoot);er=editor.scene.children.find(isBakeRoot);assert.ok(vr&&er);};
try {
 await test('editor_and_viewer_share_atlas_key_and_charts',()=>{
  roots();v=buildAtlas(vr,viewer.plan,layout);e=buildAtlas(er,editor.plan,layout);
  assert.equal(e.key,v.key);assert.equal(e.room.charts.length,v.room.charts.length);
  assert.deepEqual(e.parts,v.parts,'editor and viewer diagnose the same receiving batches');
  const walls=e.room.charts.filter(c=>c.mesh.material.name==='interior_wall');
  assert.ok(walls.length);assert.ok(walls.every(c=>materialParts(c).length),'editor walls receive the neutral charts');
  console.log('  key '+e.key+' charts '+e.room.charts.length);
 });
 await test('focused_finished_selected_scene_excludes_editor_layers',async()=>{
  const building=editor.plan.buildings.find(b=>b.id===input.pool),wall=building.walls[0];
  const edited=structuredClone(editor.plan);edited.buildings.find(b=>b.id===input.pool).walls[0].faces={left:{color:'#445566'},right:{color:'#445566'}};
  await viewer.rebuild(structuredClone(edited));await editor.rebuild(edited);
  editor.showAnchors=true;
  await editor.setEditableLevel(input.pool+':L1');
  editor.setSelection({selected:{kind:'wall',id:wall.id,building:input.pool},members:[{kind:'wall',pieceId:wall.id,buildingId:input.pool}]});
  while(!editor.ready)await new Promise(setImmediate);
  editor.setSelection({selected:null,members:[],room:{building:input.pool,level:'L1',id:input.kitchen,allowed:[input.kitchen],walls:[]}});
  while(!editor.ready)await new Promise(setImmediate);
  roots();
  for(const name of ['ghost-piece','sheet','handle','selection-outline','proposal-preview']){
   const layer=new THREE.Mesh(new THREE.BoxGeometry(100,100,100),new THREE.MeshStandardMaterial({name:'interior_wall'}));
   layer.name=name;layer.userData.ghost=name==='ghost-piece';er.add(layer);
  }
  const source=bakeSource(er);
  for(const name of ['ghost-piece','sheet','handle','selection-outline','proposal-preview'])assert.equal(source.getObjectByName(name),undefined);
  const baseline=atlasJob(vr,viewer.plan,layout),job=atlasJob(er,editor.plan,layout);
  assert.equal(job.cacheKey,baseline.cacheKey,'worker atlas jobs also match');
  v=buildAtlas(vr,viewer.plan,layout);e=buildAtlas(er,editor.plan,layout);
  assert.equal(e.key,v.key);assert.equal(e.room.charts.length,v.room.charts.length);
  const walls=e.room.charts.filter(c=>c.mesh.material.name==='interior_wall');
  assert.ok(walls.every(c=>materialParts(c).length),'focused walls still bind');
 });
 await test('cancelled_handle_preview_keeps_the_same_manual_controller',()=>{
  const controller=editor.bake,authored=editor.plan,building=authored.buildings.find(b=>b.id===input.pool);
  const preview=structuredClone(authored);preview.buildings.find(b=>b.id===input.pool).walls[0].to[0]+=.25;
  editor.rebuildLevel(input.pool,'L1',preview,{walls:[building.walls[0].id]});
  assert.equal(editor.bake,controller);assert.equal(controller.active(),true,'preview does not cancel the bake');
  editor.rebuildLevel(input.pool,'L1',structuredClone(authored),{walls:[building.walls[0].id]});
  editor.syncBake();assert.equal(editor.bake,controller,'cancel restores without a restart');
 });
 await test('Low-only copy settings keep the editor scene and bake',async()=>{
  const {planRenderKey}=await import(file('static/twin/scene_parity.js'));
  const before=editor.plan,after=structuredClone(before);
  const opening=after.buildings.flatMap(b=>b.openings||[])[0];
  assert.ok(opening);
  Object.assign(opening,{texture_density:128,keep_materials:true,normal_maps:true});
  assert.equal(planRenderKey(after),planRenderKey(before),'editor skips settling');
  roots();
  const oldRoot=er,controller=editor.bake,source=bakeSource(er);
  assert.equal(editor.acceptPlan(after),true);
  assert.equal(editor.plan,after,'editor accepts the copy settings');
  editor.syncBake();
  roots();assert.equal(er,oldRoot);assert.equal(editor.bake,controller);assert.equal(bakeSource(er),source);
 });
 await test('an_accepted_plan_with_only_a_new_author_keeps_the_controller_and_its_built_source',()=>{
  roots();const controller=editor.bake,source=bakeSource(er),authored=editor.plan;
  const signed=structuredClone(authored);signed.buildings[0].src={person:true};signed.buildings[0].walls[0].src={person:true};
  assert.equal(editor.acceptPlan(signed),true);
  assert.equal(editor.bake,controller,'no restart');assert.equal(editor.bakePlan,signed);assert.equal(controller.active(),true);
  assert.equal(bakeSource(er),source,'the bake geometry is not built again');
  const moved=structuredClone(signed);moved.buildings[0].walls[0].to[0]+=.0002;
  assert.equal(editor.acceptPlan(moved),true);assert.equal(editor.bakePlan,moved);
  assert.notEqual(editor.bake,controller,'a moved wall starts the bake again');assert.equal(controller.active(),false);assert.equal(editor.bake.active(),true);
  assert.equal(editor.acceptPlan(authored),true);assert.equal(editor.bakePlan,authored);
 });
 await test('mounted_editor_bakes_the_same_light_as_viewer',async()=>{
  const job=input, B={encodePage,decodePage};
"""
DRIVER += B.DRIVER[B.DRIVER.index("// --- the fake GPU"):B.DRIVER.index("// --- the house, the lights")]
DRIVER += B.DRIVER[B.DRIVER.index("const building ="):B.DRIVER.index("async function setup")]
DRIVER += r"""
  const require=createRequire(import.meta.url),quiet={print(){},printErr(){}};
  const E=await require(input.root+'/static/vendor/basis-universal/basis_encoder.js')({...quiet,wasmBinary:readFileSync(input.root+'/static/vendor/basis-universal/basis_encoder.wasm')});E.initializeBasis();
  const T=await require(input.root+'/static/vendor/three-r187/addons/libs/basis/basis_transcoder.js')({...quiet,wasmBinary:readFileSync(input.root+'/static/vendor/three-r187/addons/libs/basis/basis_transcoder.wasm')});T.initializeBasis();
  const codec={encode:async j=>encodePage(E,j),decode:async bytes=>decodePage(T,bytes)},server=fakeServer({leaseRequired:true});
  const vp=bakeLayout(v,layout,[k1]),ep=bakeLayout(e,layout,[k1]);
  assert.deepEqual(ep.entries,vp.entries,'selection tint and the focused scene cannot change physical light freshness');
  const original=editor.bake,renderer=fakeRenderer();
  editor.bake={idle:async()=>{},occlusionRoot:()=>e.sourceRoot};
  try {
   const baker=createBaker(editor,{renderer,atlas:e,layout,lights:[k1],api:server.api,codec,owner:'editor'});
   assert.equal(await baker.bakeNext(),k1.device);assert.ok(renderer.log.renders>0);
   assert.equal(server.manifests.get(e.key).lights[k1.device].key,ep.entries[k1.device].key);
   assert.ok(server.pages.size);assert.deepEqual(server.bad,[]);
  }finally{editor.bake=original;}
 });
 await test('deferred_yard_adoption_precedes_the_editor_key_and_matches_the_viewer',async()=>{
  let release;globalThis.__holdYard=new Promise(resolve=>release=resolve);
  const next=structuredClone(editor.plan);
  next.site.hardscape[0].polygon=next.site.hardscape[0].polygon.map(([x,y])=>[x+3,y]);
  await editor.settle(next,{});assert.equal(editor.yardSettling,true);
  let keyed=false;
  const key=editor.bake.idle().then(()=>{roots();keyed=true;return buildAtlas(er,editor.plan,layout).key;});
  await new Promise(r=>setTimeout(r,2100));assert.equal(keyed,false,'no key for a house with the old yard');
  release();globalThis.__holdYard=null;
  const editorKey=await key;assert.equal(editor.yardSettling,false);
  await viewer.rebuild(structuredClone(next));roots();
  assert.equal(editorKey,buildAtlas(vr,viewer.plan,layout).key);
 });
 await test('authored_alpha_faces_keep_editor_and_viewer_neutral_keys_equal',async()=>{
  kit.manifest['editor-alpha']={household:true,kind:'material',revision:1,params:{alpha_mode:'cutout'},maps:{}};
  const next=structuredClone(editor.plan),wall=next.buildings.find(b=>b.id===input.pool).walls[0];
  wall.faces={left:{id:'editor-alpha'},right:{id:'editor-alpha'}};
  await editor.rebuild(next);await viewer.rebuild(structuredClone(next));roots();
  const a=atlasJob(er,editor.plan,layout),b=atlasJob(vr,viewer.plan,layout);
  assert.equal(a.cacheKey,b.cacheKey,'classification uses authored alpha faces without a physical generation');
  assert.equal(buildAtlas(er,editor.plan,layout).key,buildAtlas(vr,viewer.plan,layout).key);
 });
} finally {editor.dispose();viewer.dispose();}
await test('runner_deferred_mount_uses_viewer_source_and_keeps_default_modes',async()=>{
 let captured=null;
 const runner=await mountTwin(host(false),{plan:structuredClone(input.plan),kit:structuredClone(input.kit),tier:'max',bake:{mount:(view,root,options)=>{captured={view,root,options};}}});
 const normal=await mountTwin(host(false),{plan:structuredClone(input.plan),kit:structuredClone(input.kit),tier:'max',bake:true});
 try {
  assert.equal(captured.view,runner);assert.equal(captured.options.mode,'readonly');
  assert.equal(runner.bake,undefined,'deferred mount does not start a baker');
  assert.ok(normal.bake,'default viewer still mounts its controller');
  while(!runner.ready||!normal.ready||runner.yardSettling||normal.yardSettling)await new Promise(setImmediate);
  const normalRoot=normal.scene.children.find(isBakeRoot);
  const layout={room:{density:1,page:256,gutter:2}};
  assert.equal(buildAtlas(captured.root,runner.bakePlan,layout).key,buildAtlas(normalRoot,normal.bakePlan,layout).key);
 }finally{runner.dispose();normal.dispose();}
});
await test('a_viewer_adopts_the_same_stored_bake_through_neighbourhood_switches',async()=>{
 const {mountBake,bakeLights}=await import(file('static/twin/bake/runtime.js'));
 const {covered,geometryFrom,packAtlas}=await import(file('static/twin/bake/atlas_transport.js'));
 const {transcodePage}=await import(file('static/twin/bake/lightmap_material.js'));
 const job=input,B={encodePage,decodePage};
"""
DRIVER += B.DRIVER[B.DRIVER.index("// --- the fake GPU"):B.DRIVER.index("// --- the house, the lights")]
DRIVER += B.DRIVER[B.DRIVER.index("const building ="):B.DRIVER.index("async function setup")]
DRIVER += r"""
 const require=createRequire(import.meta.url),quiet={print(){},printErr(){}};
 const E=await require(input.root+'/static/vendor/basis-universal/basis_encoder.js')({...quiet,wasmBinary:readFileSync(input.root+'/static/vendor/basis-universal/basis_encoder.wasm')});E.initializeBasis();
 const T=await require(input.root+'/static/vendor/three-r187/addons/libs/basis/basis_transcoder.js')({...quiet,wasmBinary:readFileSync(input.root+'/static/vendor/three-r187/addons/libs/basis/basis_transcoder.wasm')});T.initializeBasis();
 const oldWorker=globalThis.Worker,oldFetch=globalThis.fetch,oldSearch=location.search;
 globalThis.Worker=class{
  constructor(url){this.codec=String(url).includes('codec_worker');if(String(url).includes('bake_clock_worker'))throw Error('use local clock');}
  postMessage(message){setImmediate(()=>{
   try{
    if(this.codec){this.onmessage?.({data:{id:message.id,result:transcodePage(T,message.bytes,message.format)}});return;}
    const source=new THREE.Group();
    for(const row of message.meshes){
     const mesh=new THREE.Mesh(geometryFrom(row.geometry),new THREE.MeshStandardMaterial({name:row.name}));
     mesh.matrixAutoUpdate=false;mesh.matrix.fromArray(row.matrix);mesh.userData={merged:true,buildingId:row.buildingId,atlasPart:row.atlasPart};source.add(mesh);
    }
    this.onmessage?.({data:packAtlas(buildAtlas(source,message.plan,message.layout),covered(source))});
   }catch(error){this.onmessage?.({data:{id:message.id,error:error.message}});}
  });}
  terminate(){}
 };
 const server=fakeServer(), live={markers:[{...k1,device_id:k1.device,placed:true,kind:'light'}]};
 let mounted, editor, desk, pc, mapReads=0, holdMap=false, releaseMap;
 const mapGate=new Promise(resolve=>releaseMap=resolve);
 const api=(path,init)=>path==='api/house/live'?Promise.resolve(Response.json(live)):server.api(path,init);
 const opts={plan:structuredClone(plan),kit,tier:'high',round:42,lighting:'1122334455667788',liveUpdates:false,stage:{radius_override:185}};
 const wait=async(test,message)=>{
  const end=performance.now()+30000;
  while(!test()&&performance.now()<end)await new Promise(r=>setTimeout(r,10));
  assert.ok(test(),message);
 };
 const switchView=async(view,on)=>{
  let timer;
  try{
   await Promise.race([view.setNeighbourhoodEnabled(on),new Promise((_,reject)=>{
    timer=setTimeout(()=>reject(Error(`Neighbourhood switch did not settle (${on})`)),30000);
   })]);
  }finally{clearTimeout(timer);}
 };
 globalThis.fetch=async(url,init)=>{
  const path=String(url).split('?')[0];
  if(path.endsWith('/neighbourhood')){mapReads++;if(holdMap)await mapGate;return Response.json({...input.map,houses:[]});}
  if(path.includes('/atlases/'))return new Response(null,{status:init?.method==='PUT'?403:404});
  return oldFetch(url,init);
 };
 try{
  location.search='?test=1&neighbourhood=0';
  desk=await mountTwin(host(false),{...opts,bake:{mount(){}}});
  const root=desk.scene.children.find(isBakeRoot), atlas=buildAtlas(root,desk.plan,layout), lights=bakeLights(live,root,desk.plan);
  const renderer=fakeRenderer(), codec={encode:async j=>encodePage(E,j),decode:async bytes=>decodePage(T,bytes)};
  const writer=createBaker(desk,{renderer,atlas,layout,lights,api,codec,unattended:true});
  assert.equal(await writer.bakeNext(),k1.device);await writer.settle();
  const saved=server.manifests.get(atlas.key);assert.ok(saved.complete);
  delete saved.canonicalYard; // A stored bake created before the switch fix.
  location.search='?test=1&neighbourhood=1';holdMap=true;
  const {waitForHouse}=await import(file('static/twin/bake_runner.js'));
  pc=await mountTwin(host(false),{...opts,kit:{...kit,bakeOnly:true},tier:'max',bake:{mount(){}}});
  const houseDeadline=AbortSignal.timeout(10000);
  await waitForHouse(pc,undefined,houseDeadline);
  assert.equal(houseDeadline.aborted,false,'the PC settles without the map');
  assert.equal(mapReads,0,'the PC ignores even a forced switch while the map is unavailable');
  assert.equal(buildAtlas(pc.scene.children.find(isBakeRoot),pc.plan,layout).key,atlas.key);
  pc.dispose();pc=null;
  const viewerBake={mount:(view,root,settings)=>{
   view.renderer3.extensions={has:()=>false};
   return mountBake(view,root,{...settings,layout,api,poll:0,parent:true});
  }};
  const bakeHost=new Element();
  const editorBake={...viewerBake,host:bakeHost};
  mounted=await mountTwin(host(false),{...opts,bake:viewerBake});
  editor=await mountTwin(host(true),{...opts,bake:editorBake});
  const adopted=async on=>{
   await wait(()=>mounted.stage.neighbourhood===on&&!mounted.yardSettling&&mounted.bake?.isFresh(k1.device),`stored lamp adopted with scenery ${on}`);
   assert.equal(mounted.bake.state().key,atlas.key);
  };
  const editorStatus=()=>bakeHost.querySelectorAll('output')[0]?.textContent || '';
  assert.ok(mounted.neighbourhoodBusy);
  await adopted(false);await wait(()=>editorStatus().includes('One bake checks it'),'editor offers one bake during the map read');
  holdMap=false;releaseMap();await adopted(true);
  location.search='?test=1'; // Further toggles use the view's device switch.
  for(const on of [false,true]){
   await switchView(mounted,on);await switchView(editor,on);await adopted(on);
   await editor.bake.refresh();assert.match(editorStatus(),/One bake checks it/);
  }
  assert.ok(mapReads>=3);
  const before=server.calls.length;
  await editor.bake.refresh();assert.match(editorStatus(),/One bake checks it/);
  assert.ok(server.calls.slice(before).every(call=>!['PUT','POST'].includes(call.method)));
  await editor.bake.start();
  await wait(()=>server.manifests.get(atlas.key)?.canonicalYard,'one ordinary bake renews the receipt');
  await editor.bake.refresh();assert.match(editorStatus(),/^Lighting is up to date/);
  assert.equal(server.writes(before).filter(call=>call.path.endsWith('.png')).length,0,'unchanged lamps are not rendered again');
 }finally{releaseMap();editor?.dispose();mounted?.dispose();desk?.dispose();pc?.dispose();globalThis.Worker=oldWorker;globalThis.fetch=oldFetch;location.search=oldSearch;}
});
finish();
"""
if __name__ == '__main__':
    from test_twin_neighbourhood_contract_js import ready
    fixture=json.loads((ROOT/'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8'))
    kit=json.loads((ROOT/'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'));kit['manifest']={}
    code,out=run_node(DRIVER,{'root':ROOT.as_posix(),'plan':B.household_pool_house(),'kit':kit,'pool':B.POOL,'kitchen':B.KITCHEN,'hall':B.HALL,'changing':B.CHANGING,'map':ready()},timeout=240)
    print(out);sys.exit(code or 0)
