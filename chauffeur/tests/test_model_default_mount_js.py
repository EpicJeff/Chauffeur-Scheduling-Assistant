"""Default firebox mount runs through the real Library preview, controls and PATCH path."""
import sys
from pathlib import Path
from twin_editor_dom import run_node
from test_twin_library_models_js import DRIVER as LIBRARY_DRIVER

ROOT = Path(__file__).resolve().parents[1]
DRIVER = LIBRARY_DRIVER.split("await test('tab_and_deeplink'")[0] + r"""
const {fitsFirebox, copyBackMount, copyDir} = await import(file('static/twin/model_anchors.js'));
const {mountAnchorsSection} = await import(file('static/twin/library_page/anchors_section.js'));
const nearV = (a,b) => b.forEach((v,i)=>assert.ok(Math.abs(a[i]-v)<1e-6, `${a} != ${b}`));
const ghostOf = preview => preview.anchorGroup.children.find(o=>o.userData.anchorId==='default-mount');
const defaultLine = host => host.querySelector('[data-default-mount]');
const useDefault = host => host.querySelector('[data-action="use-default-mount"]');
await test('zero-anchor firebox offers one copy-back mount and saves it through Use suggestion',async()=>{
 for(const turn of [0,90]){
  const rec=makeModel(MODEL_ID,{kind:'firebox',anchors:[],fix:{turn,height_m:.8}});
  const c=createHarness({models:[rec]}),page=mountLibraryPage(c.host,{api:c.api});
  try{
   await page.ready;await pause(40);tick();
   const preview=page.modelsView.preview;
   const check=()=>{
    const frame=c.models.get(MODEL_ID),expected=copyBackMount(frame);
    const mounts=preview.anchorGroup.children.filter(o=>['mount','default-mount'].includes(o.userData.anchorId));
    assert.equal(mounts.length,1,'one mount marker, including overlays');
    assert.equal(mounts[0].userData.anchorId,'mount');assert.equal(mounts[0].userData.dimmed,true);
    const marker=mounts[0].children[0];
    nearV(marker.position.toArray(),copyPoint(frame,expected.at).toArray());
    nearV(new THREE.Vector3(0,1,0).applyQuaternion(marker.quaternion).toArray(),[0,0,-1]);
    assert.ok(!shown(defaultLine(c.host)),'no second Default mount offer');
    assert.ok(shown(c.host.querySelector('[data-action="use-anchor-suggestion"]')));
    return expected;
   };
   const before=check();
   await click(c.host.querySelector('[data-action="turn-90"]'));await pause(60);
   const expected=check();assert.ok(Math.hypot(...expected.dir.map((v,i)=>v-before.dir[i]))>1);
   await click(c.host.querySelector('[data-action="use-anchor-suggestion"]'));await pause(60);
   const patch=c.calls.filter(x=>x.method==='PATCH'&&x.body?.anchors).at(-1);
   assert.ok(patch,'Use suggestion runs the actual PATCH path');
   const mount=patch.body.anchors.find(a=>a.kind==='mount');
   assert.equal(patch.body.anchors.filter(a=>a.kind==='mount').length,1);
   nearV(mount.at,expected.at);nearV(mount.dir,expected.dir);
   assert.deepEqual(c.alerts,[]);
  }finally{c.cleanup(page);}
 }
});
await test('fitsFirebox keeps the fire-bearing mount classification',async()=>{
 for(const rec of [{kind:'firebox'},{kind:'fireplace'},{kind:'decor',anchors:[{kind:'effect',effect:'fire'}]}])
  assert.equal(fitsFirebox(rec),true);
 for(const rec of [null,{}, {id:'import-plain',kind:'furniture'}, {id:'import-door',kind:'door'},{id:'import-oak',kind:'material'},{id:'import-window',kind:'window'}, {kind:'lamp'}, {kind:'tree'}, {kind:'lamp',anchors:[{kind:'light',effect:'fire'}]},
  {kind:'decor',anchors:[{kind:'effect',effect:'smoke'}]}]) assert.equal(fitsFirebox(rec),false);
});
await test('default marker follows displayed turn and size, is inert, and becomes a selected saved mount',async()=>{
 const rec=makeModel(MODEL_ID,{kind:'firebox',anchors:[{id:'fire',kind:'effect',effect:'fire',at:[0,.2,0],dir:[0,1,0]}],fix:{turn:0,height_m:.8}});
 const c=createHarness({models:[rec]}), page=mountLibraryPage(c.host,{api:c.api});
 try{
  await page.ready;await pause(40);tick();
  const preview=page.modelsView.preview,canvas=c.host.querySelector('.library-preview canvas');
  const checkGhost=()=>{
   const frame=c.models.get(MODEL_ID), expected=copyBackMount(frame), ghost=ghostOf(preview);
   assert.ok(ghost,'default mount is passed to and drawn by preview');
   assert.equal(ghost.userData.dimmed,true);assert.equal(ghost.userData.selected,false);
   const mount=ghost.children[0];
   nearV(mount.position.toArray(),copyPoint(frame,expected.at).toArray());
   nearV(new THREE.Vector3(0,1,0).applyQuaternion(mount.quaternion).toArray(),copyDir(frame,expected.dir).toArray());
   nearV(copyDir(frame,expected.dir).toArray(),[0,0,-1]);
   ghost.traverse(o=>{assert.equal(o.userData.helper,true);if(o.material)assert.ok(o.material.opacity<=.45);});
   assert.ok(shown(defaultLine(c.host)));assert.equal(useDefault(c.host).disabled,false);
   assert.ok(!(c.models.get(MODEL_ID).anchors||[]).some(a=>a.id==='default-mount'));
   return expected;
  };
  const before=checkGhost();
  assert.equal(c.calls.filter(x=>x.method==='PATCH'&&x.body?.anchors).length,0,'preview never saves anchors');
  // Press and drag the visible default marker: no selection, save, or gizmo.
  const point=ghostOf(preview).children[0].position.clone().project(preview.gizmoView.camera),r=canvas.getBoundingClientRect();
  const event={button:0,pointerId:1,clientX:r.left+(point.x+1)*r.width/2,clientY:r.top+(1-point.y)*r.height/2};
  await fire(canvas,'pointerdown',event);await fire(canvas,'pointermove',{...event,clientX:event.clientX+30});
  await fire(canvas,'pointerup',event);await fire(canvas,'click',event);
  assert.equal(preview.gizmoView.scene.getObjectByName('editor-gizmo3d'),undefined);
  assert.equal(c.host.querySelectorAll('[data-anchor-row][aria-selected="true"]').length,0);
  await click(c.host.querySelector('[data-action="turn-90"]'));await pause(60);
  const after=checkGhost();assert.ok(Math.hypot(...after.dir.map((v,i)=>v-before.dir[i]))>1);
  c.host.querySelector('[data-fix-feet]').value='0';
  await edit(c.host.querySelector('[data-fix-inches]'),'change',{value:'20'});await pause(60);
  assert.ok(Math.abs(c.models.get(MODEL_ID).fix.height_m-.508)<1e-6,'size edit executes the real save path');
  const expected=checkGhost();
  await click(useDefault(c.host));await pause(60);
  const saved=c.models.get(MODEL_ID).anchors;
  assert.equal(saved.length,2);assert.equal(saved[0].id,'fire');
  const mount=saved.find(a=>a.kind==='mount');assert.equal(mount.name,'Mount');
  assert.equal(mount.id,'mount');nearV(mount.at,expected.at);nearV(mount.dir,expected.dir);
  assert.equal(mount.rotation_deg.length,3);
  assert.equal(ghostOf(preview),undefined);assert.ok(!shown(defaultLine(c.host)));
  assert.equal(c.host.querySelector('[data-anchor-row="mount"]').getAttribute('aria-selected'),'true');
  assert.ok(preview.gizmoView.scene.getObjectByName('editor-gizmo3d'),'real mount attaches the gizmo');
  assert.ok(c.calls.filter(x=>x.body?.anchors).every(x=>x.body.anchors.every(a=>a.id!=='default-mount')));
  assert.deepEqual(c.alerts,[]);
 }finally{c.cleanup(page);}
});
await test('only eligible records without real mounts have the line and ghost alongside anchors',async()=>{
 for(const overrides of [
  {kind:'fireplace',anchors:[{id:'fire',kind:'effect',effect:'fire',at:[0,.2,0],dir:[0,1,0]}]},
  {kind:'decor',anchors:[{id:'fire',kind:'effect',effect:'fire',at:[0,.2,0],dir:[0,1,0]}]},
  {kind:'firebox',anchors:[{id:'mount',kind:'mount',at:[0,.2,0],dir:[0,0,-1]}]},
  {kind:'lamp',anchors:[]},{kind:'tree',anchors:[]}
 ]){
  const c=createHarness({models:[makeModel(MODEL_ID,overrides)]}),page=mountLibraryPage(c.host,{api:c.api});
  try{
   await page.ready;await pause(40);
   const eligible=fitsFirebox(overrides)&&!overrides.anchors.some(a=>a.kind==='mount');
   assert.equal(!!ghostOf(page.modelsView.preview),eligible);assert.equal(shown(defaultLine(c.host)),eligible);
   if(eligible){
    const preview=page.modelsView.preview,ghost=ghostOf(preview);
    assert.ok(preview.anchorGroup.children.some(o=>o.userData.anchorId==='fire'));
    assert.equal(ghost.userData.dimmed,true,'default is faint alongside undimmed real anchors');
    ghost.traverse(o=>{if(o.material)assert.ok(o.material.opacity<=.45);});
    // Even an erroneous selected id cannot turn this overlay into a selected marker.
    preview.setAnchors([{...copyBackMount(overrides),id:'default-mount',previewOnly:true}],{frame:overrides,selectedId:'default-mount'});
    assert.equal(ghostOf(preview).userData.selected,false);
    const hits=[];ghostOf(preview).traverse(o=>o.raycast(null,hits));assert.deepEqual(hits,[]);
   }
  }finally{c.cleanup(page);}
 }
});
await test('adoption is guarded while unloaded, at the limit, and against queued changes',async()=>{
 const host=document.createElement('div'),abort=new AbortController();document.body.append(host);
 let rec=makeModel(MODEL_ID,{kind:'firebox',anchors:[]}),frame=rec,model=null,writes=0,selected=null;
 let queued=null;
 const section=mountAnchorsSection(host,{getRecord:()=>rec,getModel:()=>model,getFrame:()=>frame,
  getPlacing:()=>null,setPlacing:()=>{},getSelectedId:()=>selected,setSelectedId:id=>selected=id,
  patchModel:async make=>{writes++;queued=make;},signal:abort.signal});
 try{
  section.sync();assert.equal(useDefault(host).disabled,true);await fire(useDefault(host),'click');assert.equal(writes,0);
  model=new THREE.Group();frame={...rec,id:MODEL_B_ID};section.sync();assert.equal(useDefault(host).disabled,true);
  frame=rec;rec={...rec,anchors:Array.from({length:32},(_,i)=>({id:`fire-${i}`,kind:'effect',effect:'fire',at:[0,0,0],dir:[0,1,0]}))};
  section.sync();assert.equal(useDefault(host).disabled,true);await fire(useDefault(host),'click');assert.equal(writes,0);
  rec={...rec,anchors:[]};section.sync();assert.equal(useDefault(host).disabled,false);
  await fire(useDefault(host),'click');assert.equal(writes,1);
  assert.equal(queued({...rec,anchors:[{id:'mount',kind:'mount'}]}),null,'queued adoption never replaces an existing mount');
  assert.equal(queued({...rec,kind:'tree'}),null,'queued adoption rechecks eligibility');
 }finally{abort.abort();host.remove();}
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    sys.exit(code if code is not None else 1)
