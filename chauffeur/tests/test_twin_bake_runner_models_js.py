"""Run the PC page, mounted viewer and lamp shadow pass against local glTF fixtures."""
from test_twin_bake_model_occluders_js import MOUNTED_MODEL_FIXTURE, MOUNTED_PREFIX, ROOT
from twin_editor_dom import run_node


PREFIX = MOUNTED_PREFIX.replace(
    "const {mountTwin}=",
    r"""registerHooks({load(url,ctx,next){
  const loaded=next(url,ctx);
  if(url.endsWith('/ColladaLoader.js'))return {...loaded,source:`
    export class ColladaLoader {
      constructor(manager){this.manager=manager;}
      setResourcePath(){return this;}
      loadAsync(){return globalThis.loadTestCollada(this.manager);}
    }`};
  if(!url.endsWith('/bake/runtime.js'))return loaded;
  return {...loaded,source:String(loaded.source).replace('export function mountBake(', 'function mountBakeImpl(')+
    '\nexport function mountBake(view,root,options){\n'+
    ' const api=(path,init)=>path==="api/house/models"?new Promise(()=>{}):options.api(path,init);\n'+
    ' return globalThis.probeRunnerBake(view,root,mountBakeImpl(view,root,{...options,api}),options);\n}'};
}});
const {mountTwin}=""",
)
DRIVER = PREFIX + MOUNTED_MODEL_FIXTURE + r"""
const {bootRunner} = await import(file('static/twin/bake_runner.js'));
const {renderPage} = await import(file('static/twin/bake/bake_pass.js'));
const {receiverKitRoles} = await import(file('static/twin/bake/key_inputs.js'));
const {requestDeadline} = await import(file('static/twin/request_deadline.js'));
await test('requestDeadline fallback passes on abort and disposes its timer and listener',()=>{
  const nativeAny=AbortSignal.any, nativeTimer=setTimeout, nativeClear=clearTimeout;
  const parent=new AbortController(), reason=new Error('cancelled by parent');
  let added, removed, timer, cleared;
  parent.signal.addEventListener=(_event,listener)=>{added=listener;};
  parent.signal.removeEventListener=(_event,listener)=>{removed=listener;};
  try {
    AbortSignal.any=undefined;
    globalThis.setTimeout=()=>timer={};
    globalThis.clearTimeout=id=>{cleared=id;};
    const pending=requestDeadline(30,parent.signal);
    parent.abort(reason);added();
    assert.equal(pending.signal.reason,reason);
    pending.dispose();
    assert.equal(removed,added);
    assert.equal(cleared,timer);
    const already=requestDeadline(30,parent.signal);
    assert.equal(already.signal.reason,reason);
    already.dispose();
  } finally {
    AbortSignal.any=nativeAny;globalThis.setTimeout=nativeTimer;globalThis.clearTimeout=nativeClear;
  }
});
window.chfBase='/';window.chfRunnerVersion='test-version';
location.href='http://house.test/house/twin/bake-runner?runner=test';
window.location=location;
if(!input.fault)await test('runner modelRead waits for Collada texture success or failure and honours abort',async()=>{
  const {loadModel} = await import(file('static/twin/twin_library.js'));
  for (const [index, outcome] of ['good','missing','abort'].entries()) {
    const controller = new AbortController();
    const id = 'import-' + String(index + 1).repeat(32);
    const texture = new THREE.Texture(), scene = new THREE.Group();
    const geometry = new THREE.BoxGeometry();
    let disposed = 0, settled = false, manager;
    geometry.addEventListener('dispose', () => disposed++);
    scene.add(new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({map:texture})));
    globalThis.loadTestCollada = async loading => {
      manager = loading; manager.itemStart('model.dae'); manager.itemStart('texture.png'); manager.itemEnd('model.dae');
      return {scene};
    };
    rememberImport({id, model:'model.dae', files:{'model.dae':true,'texture.png':true}});
    const pending = loadModel(id, {bakeSignal:controller.signal}, undefined, {editor:true, source:true})
      .then(model => {settled = true; return model;});
    await new Promise(resolve => setImmediate(resolve));
    assert.ok(manager); assert.equal(settled, false, outcome);
    if (outcome === 'good') {
      texture.image = {width:1,height:1}; texture.needsUpdate = true;
    } else if (outcome === 'missing') manager.itemError('texture.png');
    else controller.abort();
    if (outcome !== 'abort') manager.itemEnd('texture.png');
    const model = await pending;
    if (outcome === 'abort') {
      await new Promise(resolve => setImmediate(resolve));
      assert.equal(model, null); assert.equal(disposed, 1);
      manager.itemEnd('texture.png');
    } else {
      assert.ok(model);
      assert.equal(!!model.userData.modelTextureFailed, outcome === 'missing');
      assert.equal(texture.version, outcome === 'good' ? 1 : 0);
    }
  }
});
globalThis.history={replaceState(_state,_title,href){location.href=href;}};
const storage=new Map();
globalThis.sessionStorage={getItem:key=>storage.get(key),setItem:(key,value)=>storage.set(key,value),removeItem:key=>storage.delete(key)};
let reloads=0;location.reload=()=>reloads++;
const makeElement=document.createElement.bind(document);
document.createElement=tag=>{
  const el=makeElement(tag);
  if(tag==='canvas'){
    const context=el.getContext.bind(el);
    el.getContext=kind=>kind==='webgl2'?{getExtension:()=>null,getParameter:()=>'Test GPU'}:context(kind);
  }
  return el;
};
const runnerHost=document.getElementById('runner-scene');
assert.equal(runnerHost.closest('.editor-shell'),null);
const lampAsset='import-'+'e'.repeat(32);
rememberImport({id:lampAsset,model:'model.gltf',files:{'model.gltf':true,'mesh.bin':true,'far.bin':true,'lod2.glb':true},
  lods:[{name:'lod2.glb'}]});
plan.site.furniture.push({id:'yard-lamp',asset:lampAsset,object_kind:'lamp',at:[32,30]});
plan.buildings[0].items.push({id:'cleaner',object_kind:'robot_vacuum',asset,host:{floor:'r',u:.25,v:.25}});
plan.buildings[0].items.push({id:'dock',object_kind:'cleaner_dock',asset,host:{floor:'r',u:.75,v:.75}});
plan.buildings[0].levels.push({id:'upper',elevation:9,ceiling:8,outline:rect});
plan.buildings[0].rooms.push({id:'up',level:'upper',polygon:rect});
plan.buildings[0].items.push({id:'upper-chair',asset,host:{floor:'up',u:.5,v:.5}});
plan.site.planting=[{id:'shrub',asset,at:[34,30]}];
plan.light_fixtures={'light.test':[{id:'shade',shape:'model',model:asset,ref:'absolute',at:[15,15,8]}]};
const fault=input.fault;
const {bakeLights} = await import(file('static/twin/bake/runtime.js'));
const textured=['opaque404','image404','image500','imageDecode','slowDecode'].includes(fault);
let imageAttempts=0, startDecode, releaseDecode;
const decodeStarted=new Promise(resolve=>{startDecode=resolve;});
const decodeGate=new Promise(resolve=>{releaseDecode=resolve;});
if(textured){
  globalThis.self=globalThis;
  globalThis.createImageBitmap=async()=>{
    if(fault==='imageDecode')throw new Error('Invalid image');
    if(fault==='slowDecode'){startDecode();await decodeGate;}
    return {width:1,height:1};
  };
}
const missingModels=Array.from({length:6},(_,i)=>({id:'import-'+String(i).repeat(32),name:'Missing '+i,
  model:'model.gltf',files:{'model.gltf':true}}));
if(fault==='manyMissing')for(const record of missingModels){
  rememberImport(record);
  plan.site.furniture.push({id:record.id,asset:record.id,at:[36,30]});
}
const badAsset='import-'+'f'.repeat(32), badRecord={id:badAsset,name:'Test cabinet',model:'model.gltf',
  files:{'model.gltf':true,'mesh.bin':true,'mid.bin':true,'lod1.glb':true},lods:[{name:'lod1.glb'}]};
if(fault){
  plan.site.furniture.push({id:'bad',asset:badAsset,at:[36,30]});
  if(textured){badRecord.files['missing.png']=true;badRecord.lods=[];}
  if(!fault.startsWith('record'))rememberImport(badRecord);
}
const job={id:'shadow-test',round:1,key:'test-key'}, house={plan,round:1,kit_id:'kit',live:{markers:[]}};
const fetchModel=globalThis.fetch, requests=[];
let finished, startMid, releaseMid, releaseBadMid, badAttempts=0, recordAttempts=0, cancel=false, badStarted, retryDelay=0;
const midStarted=new Promise(resolve=>{startMid=resolve;});
const midGate=new Promise(resolve=>{releaseMid=resolve;});
const badMidRead=new Promise(resolve=>{releaseBadMid=resolve;});
globalThis.fetch=async (input,init)=>{
  const {pathname:path}=new URL(typeof input==='string'?input:input.url);
  if(path.endsWith('/claim'))return Response.json({job});
  if(path.endsWith('/house'))return Response.json(house);
  if(path.endsWith('/progress'))return Response.json({cancel});
  if(path.endsWith('/finish'))return Response.json({state:finished.ok?'done':'failed',baked:finished.baked,message:finished.message});
  if(path.endsWith('/kit/kit'))return Response.json(kit);
  if(path.endsWith('/bakes/test-key'))return Response.json({complete:true});
  if(path.endsWith('/bake-runner'))return new Response('');
  if(path.endsWith('/plant-mixes'))return Response.json({revision:0,mixes:{}});
  if(path.endsWith('/plants'))return Response.json({revision:0,species:{}});
  if(path.endsWith('/models/'+badAsset)){
    recordAttempts++;
    if(fault==='record500' || fault==='recordRetry' && recordAttempts===1)return new Response(null,{status:503});
    if(fault==='record404')return new Response(null,{status:404});
    return Response.json(badRecord);
  }
  if(path.includes(badAsset+'/') && path.endsWith('model.gltf')){
    badAttempts++;
    if(fault==='server' && badAttempts===2)await badMidRead;
    if(fault==='server' || fault==='retry' && badAttempts===1)return new Response(null,{status:503});
    if(fault==='network')throw new TypeError('fetch failed');
    if(fault==='missing' || fault==='nothingBaked')return new Response(null,{status:404});
    if(fault==='damaged')return new Response('invalid glTF');
    if(fault==='bodyRetry' && badAttempts===1)return new Response(new ReadableStream({
      pull(controller){controller.error(new TypeError('connection lost during transfer'));}
    }));
    if(fault==='slow'){
      const bytes=new Uint8Array(await (await fetchModel(input)).arrayBuffer());
      let offset=0;
      return new Response(new ReadableStream({
        async pull(controller){
          await new Promise(resolve=>setTimeout(resolve,45));
          controller.enqueue(bytes.slice(offset,offset+=Math.ceil(bytes.length/6)));
          if(offset>=bytes.length)controller.close();
        }
      }));
    }
    if(fault==='stall' || fault==='cancel'){
      badStarted=true;
      cancel=fault==='cancel';
      const signal=init?.signal || input.signal;
      return new Response(new ReadableStream({start(controller){
        if(fault==='cancel')signal?.addEventListener('abort',()=>controller.error(signal.reason),{once:true});
      }}));
    }
  }
  if(fault==='manyMissing' && missingModels.some(record=>path.includes(record.id+'/')))
    return new Response(null,{status:404});
  if(path.includes(badAsset+'/') && path.endsWith('/lod1.glb')){
    if(fault==='mid404')return new Response(null,{status:404});
    if(fault==='midDamaged')return new Response('invalid glTF');
  }
  if(fault==='far404' && path.includes(lampAsset+'/') && path.endsWith('/lod2.glb'))
    return new Response(null,{status:404});
  if(textured && path.includes(badAsset+'/')){
    if(path.endsWith('/missing.png')){
      imageAttempts++;
      return fault.endsWith('404')?new Response(null,{status:404}):
        fault==='image500'?new Response(null,{status:503}):new Response('fixture image');
    }
    if(path.endsWith('/model.gltf')){
      const model=structuredClone(doc);
      model.images=[{uri:'missing.png'}];model.textures=[{source:0}];
      model.materials=[{}, {alphaMode:fault==='opaque404'?'OPAQUE':'MASK',pbrMetallicRoughness:{baseColorTexture:{index:0}}}];
      const primitive=model.meshes[0].primitives[0];
      model.meshes[0].primitives=[{...primitive,material:0},{...primitive,material:1}];
      return Response.json(model);
    }
  }
  if(path.includes('/imports/')){
    requests.push(path);
    if(path.includes(asset+'/')&&path.endsWith('/lod1.glb')){startMid();await midGate;}
    if(path.includes(badAsset+'/')&&path.endsWith('/mid.bin'))releaseBadMid();
    return fetchModel(input);
  }
  return path.includes('materials/manifest')?fetchModel(input):new Response('',{status:404});
};
const request=globalThis.fetch;
globalThis.fetch=(url,init)=>{
  if(String(url).endsWith('/finish'))finished=JSON.parse(init.body);
  return request(url,init);
};
const mountRoots=[], renderChecks=[];
let probeError;
globalThis.probeRunnerBake=(view,root,controller,options)=>{
  mountRoots.push(root);
  const first=mountRoots.length===1;
  let settled=false;
  // The queue/atlas are tested separately. Use the real controller's source
  // and have the real lamp pass submit depth faces to a recording renderer.
  controller.state=()=>({key:job.key,done:0,total:1,baked:fault==='nothingBaked'?[]:['test-lamp'],settled,checking:!settled,error:probeError?.message});
  const draw=async()=>{
    assert.equal(view.tier,'max');
    assert.equal(options.unattended,true);
    let robots=0;view.scene.traverse(node=>{if(node.userData.twinRobot)robots++;});
    assert.ok(robots,'the placed mobile robot really exists in the drawn scene');
    const viewerOnly=['robot','car','person','marker','label','weather','neighbourhood-house','thumbnail'];
    const overlays=new THREE.Group();view.scene.add(overlays);
    for(const kind of viewerOnly){
      const mesh=new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshStandardMaterial({name:kind}));
      mesh.position.set(2,0,0);mesh.geometry.userData.bakeExcluded=true;
      mesh.userData=kind==='neighbourhood-house'?{kind:'item',buildingId:'neighbour',pieceId:kind}:{kind,pieceId:kind};
      overlays.add(mesh);
    }
    const atlas={sourceRoot:root,room:{plan:view.plan,charts:[]}};
    const roles=receiverKitRoles(view,atlas,[],{});
    const before=Object.create(view,{bake:{value:null}});
    assert.deepEqual(roles,receiverKitRoles(before,atlas,[],{}),'runner roles match the former source with no model root');
    if(fault==='far404')assert.ok(bakeLights({},view.scene,view.plan).some(light=>light.device==='object:site:yard-lamp'));
    const renderer=view.renderer3;
    renderer.readRenderTargetPixels=(_t,_x,_y,_w,_h,raw)=>raw.fill(THREE.DataUtils.toHalfFloat(1));
    const render=renderer.render, faces=[];
    renderer.render=(scene,camera)=>{
      if(camera.isPerspectiveCamera && scene.overrideMaterial?.uniforms?.farPlane){
        const blockers=scene.children.filter(mesh=>mesh.userData.modelCopyId || viewerOnly.includes(mesh.material.name));
        faces.push(blockers.map(mesh=>[mesh.userData.modelCopyId,mesh.geometry.drawRange.count]).sort());
      }
      return render.call(renderer,scene,camera);
    };
    try {
      await renderPage(view,renderer,[],4,{absolute:true,at:[0,0,12],range:80,rangeUnit:'m'},{},atlas);
      const expected=[['fixture:shade',6],['furniture:yard-chair',6],['furniture:yard-lamp',3],
        [first?'item:b:chair':'item:b:moved-chair',6],['item:b:dock',6],['item:b:upper-chair',6],
        ['opening:b:door',6],['planting:shrub',6]];
      if(![null,'missing','nothingBaked','damaged','record404'].includes(fault))
        expected.push(['furniture:bad',textured || ['mid404','midDamaged'].includes(fault)?3:6]);
      if(fault==='opaque404')expected.push(['furniture:bad',3]);
      expected.sort();
      assert.equal(faces.length,96);
      for(const face of faces)assert.deepEqual(face,expected,`each cube face draws the placed mid or full model (${JSON.stringify(face)})`);
      renderChecks.push(first);
    } finally {
      renderer.render=render;overlays.removeFromParent();
      overlays.traverse(mesh=>{mesh.geometry?.dispose();mesh.material?.dispose();});
    }
    if(first){
      const next=structuredClone(view.plan);
      next.buildings[0].items[0].id='moved-chair';
      await view.rebuild(next);
    }else settled=true;
  };
  draw().catch(error=>{probeError=error;});
  return controller;
};
await test('runner renders placed models after a slow load and again after rebuilding',async()=>{
  const timer=setTimeout, clear=clearTimeout, watchdogs=new Set();
  globalThis.setTimeout=(fn,ms,...args)=>{
    if(ms===2000)retryDelay++;
    if(ms===180000){
      const id=timer(()=>{watchdogs.delete(id);fn();},fault==='cancel'?5000:180);
      watchdogs.add(id);
      return id;
    }
    return timer(fn,ms===15000?10:ms===2000?10:ms,...args);
  };
  globalThis.clearTimeout=id=>{watchdogs.delete(id);clear(id);};
  const interval=setInterval;
  globalThis.setInterval=(fn,ms,...args)=>interval(fn,ms===2000?20:ms,...args);
  try {
    const boot=bootRunner();
    await midStarted;
    await new Promise(resolve=>timer(resolve,80));
    const mountedWhileLoading=mountRoots.length;
    releaseMid();
    if(fault==='slowDecode'){
      await decodeStarted;
      await new Promise(resolve=>timer(resolve,300));
      releaseDecode();
    }
    await boot;
    if(probeError)throw probeError;
    assert.equal(watchdogs.size,0,'watchdog cleaned up');
    assert.equal(mountedWhileLoading,0,'no controller or lamp before the delayed mid LOD is ready');
    if(['server','network','record500','stall','cancel','image500'].includes(fault)){
      assert.equal(finished?.ok,false,JSON.stringify(finished));
      assert.equal(mountRoots.length,0);
      if(fault==='cancel'){assert.ok(badStarted);assert.equal(finished.error,undefined);}
      else assert.match(finished.error,new RegExp(fault==='record500'?badAsset:'Test cabinet'));
      if(fault==='record500')assert.equal(recordAttempts,2);
      else if(fault==='image500'){assert.equal(imageAttempts,2);assert.equal(retryDelay,1);}
      else assert.equal(badAttempts,['stall','cancel'].includes(fault)?1:2);
      return;
    }
    assert.equal(finished?.ok,true,JSON.stringify(finished));
    assert.equal(reloads,1);
    assert.deepEqual(renderChecks,[true,false]);
    assert.notEqual(mountRoots[0],mountRoots[1]);
    assert.equal(globalThis.__modelYardAttempts ?? 0,0,'reuse the drawn yard');
    assert.equal(requests.filter(path=>path.includes(asset+'/')&&path.endsWith('/lod1.glb')).length,1);
    if(fault!=='far404')assert.deepEqual(requests.filter(path=>path.endsWith('/lod2.glb')).map(path=>path.split('/').at(-2)),[lampAsset]);
    if(['retry','bodyRetry'].includes(fault)){assert.equal(badAttempts,2);assert.equal(retryDelay,1);}
    if(fault==='recordRetry'){assert.equal(recordAttempts,2);assert.equal(badAttempts,1);assert.equal(retryDelay,1);}
    if(fault==='opaque404')assert.equal(imageAttempts,0,'opaque images are never needed for baking');
    else if(textured)assert.ok(imageAttempts>0,'the fixture requested its cutout image');
    if(fault==='nothingBaked')assert.equal(storage.get('chf.bake-runner.message'),'');
    else if(fault==='manyMissing')assert.equal(finished.message,
      'Baked without the shadows of: Missing 0, Missing 1, Missing 2, Missing 3, Missing 4 and 1 more');
    else if(!['missing','damaged','record404'].includes(fault))assert.equal(finished.message,undefined);
    if(['missing','damaged','record404'].includes(fault)){
      assert.equal(finished.message,'Baked without the shadows of: '+(fault==='record404'?badAsset:'Test cabinet'));
      assert.equal(storage.get('chf.bake-runner.message'),finished.message);
      assert.equal(fault==='record404'?recordAttempts:badAttempts,1);
    }
  } finally { globalThis.setTimeout=timer;globalThis.clearTimeout=clear;globalThis.setInterval=interval; }
});
finish();
"""


if __name__ == '__main__':
    import sys

    for fault in sys.argv[1:] or [None, 'slow', 'retry', 'bodyRetry', 'recordRetry', 'server',
                                  'network', 'record500', 'missing', 'damaged', 'record404', 'stall', 'cancel',
                                  'mid404', 'midDamaged', 'far404', 'opaque404', 'image404', 'imageDecode',
                                  'image500', 'slowDecode', 'manyMissing', 'nothingBaked']:
        code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'fault': fault}, timeout=30, below_normal=True)
        print(f'{fault or "normal"}: {output}', end='')
        if code:
            raise SystemExit(code)
