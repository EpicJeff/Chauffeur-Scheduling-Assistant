"""Fire anchors use the actual Library click, row-edit and PATCH save paths."""
import sys
from pathlib import Path
from twin_editor_dom import run_node
from test_twin_library_models_js import DRIVER as LIBRARY_DRIVER
ROOT = Path(__file__).resolve().parents[1]
DRIVER = LIBRARY_DRIVER.split("await test('tab_and_deeplink'")[0] + r"""
await test('fire point add move line clear delete saves model-frame anchors',async()=>{
 const rec=makeModel(MODEL_ID,{anchors:[],fix:{turn:90,height_m:.8}});
 const c=createHarness({models:[rec]}),page=mountLibraryPage(c.host,{api:c.api});
 try{
  await page.ready;await pause(40);
  page.modelsView.preview.hitAt=()=>({point:new THREE.Vector3(.4,.6,-.2),normal:new THREE.Vector3(0,1,0)});
  const canvas=c.host.querySelector('.library-preview canvas');
  await click(c.host.querySelector('[data-action="add-fire-anchor"]'));
  await fire(canvas,'pointerdown',{pointerId:1,button:0,clientX:100,clientY:100});
  await fire(canvas,'pointerup',{pointerId:1,button:0,clientX:100,clientY:100});await pause(40);
  let a=c.models.get(MODEL_ID).anchors[0];assert.equal(a.kind,'effect');assert.equal(a.effect,'fire');assert.equal(a.id,'fire-1');
  assert.deepEqual(a.at,modelPoint(rec,new THREE.Vector3(.4,.6,-.2)));
  const row=()=>c.host.querySelector('[data-anchor-row="fire-1"]');
  await edit(row().querySelector('[aria-label="X position in inches"]'),'change',{value:'12'});await pause(40);
  assert.ok(Math.abs(c.models.get(MODEL_ID).anchors[0].at[0]-.3048)<1e-6);
  await edit(row().querySelector('[aria-label="Line"]'),'change',{checked:true});await pause(40);
  a=c.models.get(MODEL_ID).anchors[0];assert.equal(a.to.length,3);
  await edit(row().querySelector('[aria-label="To Y position in inches"]'),'change',{value:'6'});await pause(40);
  assert.equal(c.models.get(MODEL_ID).anchors[0].to[1],.1524);
  await edit(row().querySelector('[aria-label="Line"]'),'change',{checked:false});await pause(40);
  assert.ok(!('to' in c.models.get(MODEL_ID).anchors[0]));
  const patches=c.calls.filter(x=>x.path===`models/${MODEL_ID}`&&x.method==='PATCH');assert.ok(patches.length>=5);
  assert.ok(patches.every(p=>Number.isInteger(p.body.revision)&&Array.isArray(p.body.anchors)));
  assert.ok(patches.at(-1).body.anchors.every(a=>a.kind==='effect'&&a.effect==='fire'));
  await click(row().querySelector('[data-action="delete-anchor"]'));await pause(40);
  assert.deepEqual(c.models.get(MODEL_ID).anchors,[]);
 }finally{c.cleanup(page);}
});
finish();
"""
if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output); sys.exit(code or 0)
