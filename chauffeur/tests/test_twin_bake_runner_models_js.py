"""Run the PC page, mounted viewer and lamp shadow pass against local glTF fixtures."""
from test_twin_bake_model_occluders_js import MOUNTED_MODEL_FIXTURE, MOUNTED_PREFIX, ROOT
from twin_editor_dom import run_node


PREFIX = MOUNTED_PREFIX.replace(
    "const {mountTwin}=",
    r"""registerHooks({load(url,ctx,next){
  const loaded=next(url,ctx);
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
window.chfBase='/';window.chfRunnerVersion='test-version';
location.href='http://house.test/house/twin/bake-runner?runner=test';
window.location=location;
globalThis.history={replaceState(_state,_title,href){location.href=href;}};
globalThis.sessionStorage={getItem(){},setItem(){},removeItem(){}};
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
const job={id:'shadow-test',round:1,key:'test-key'}, house={plan,round:1,kit_id:'kit',live:{markers:[]}};
const fetchModel=globalThis.fetch, requests=[];
let finished, startMid, releaseMid;
const midStarted=new Promise(resolve=>{startMid=resolve;});
const midGate=new Promise(resolve=>{releaseMid=resolve;});
globalThis.fetch=async input=>{
  const {pathname:path}=new URL(typeof input==='string'?input:input.url);
  if(path.endsWith('/claim'))return Response.json({job});
  if(path.endsWith('/house'))return Response.json(house);
  if(path.endsWith('/progress'))return Response.json({});
  if(path.endsWith('/finish'))return Response.json({});
  if(path.endsWith('/kit/kit'))return Response.json(kit);
  if(path.endsWith('/bakes/test-key'))return Response.json({complete:true});
  if(path.endsWith('/bake-runner'))return new Response('');
  if(path.endsWith('/plant-mixes'))return Response.json({revision:0,mixes:{}});
  if(path.endsWith('/plants'))return Response.json({revision:0,species:{}});
  if(path.includes('/imports/')){
    requests.push(path);
    if(path.endsWith('/lod1.glb')){startMid();await midGate;}
    return fetchModel(input);
  }
  return path.includes('materials/manifest')?fetchModel(input):new Response('',{status:404});
};
const request=globalThis.fetch;
globalThis.fetch=(url,init)=>{
  if(String(url).endsWith('/finish'))finished=JSON.parse(init.body);
  return request(url);
};
const mountRoots=[], renderChecks=[];
let probeError;
globalThis.probeRunnerBake=(view,root,controller,options)=>{
  mountRoots.push(root);
  const first=mountRoots.length===1;
  let settled=false;
  // The queue/atlas are tested separately. Use the real controller's source
  // and have the real lamp pass submit depth faces to a recording renderer.
  controller.state=()=>({key:job.key,done:0,total:1,baked:[],settled,checking:!settled,error:probeError?.message});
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
      const expected=[['furniture:yard-chair',6],['furniture:yard-lamp',3],
        [first?'item:b:chair':'item:b:moved-chair',6],['opening:b:door',6]];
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
  const timer=setTimeout;
  globalThis.setTimeout=(fn,ms,...args)=>timer(fn,ms===15000?10:ms,...args);
  try {
    const boot=bootRunner();
    await midStarted;
    await new Promise(resolve=>timer(resolve,80));
    const mountedWhileLoading=mountRoots.length;
    releaseMid();
    await boot;
    if(probeError)throw probeError;
    assert.equal(mountedWhileLoading,0,'no controller or lamp before the delayed mid LOD is ready');
    assert.equal(finished?.ok,true,JSON.stringify(finished));
    assert.equal(reloads,1);
    assert.deepEqual(renderChecks,[true,false]);
    assert.notEqual(mountRoots[0],mountRoots[1]);
    assert.equal(globalThis.__modelYardAttempts ?? 0,0,'reuse the drawn yard');
    assert.equal(requests.filter(path=>path.endsWith('/lod1.glb')).length,1);
    assert.deepEqual(requests.filter(path=>path.endsWith('/lod2.glb')).map(path=>path.split('/').at(-2)),[lampAsset]);
  } finally { globalThis.setTimeout=timer; }
});
finish();
"""


if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=30, below_normal=True)
    print(output, end='')
    if code:
        raise SystemExit(code)
