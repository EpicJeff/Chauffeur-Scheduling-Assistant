"""The model defaults and Merged button through the mounted Library page."""
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node


DRIVER = PRELUDE + r"""
const THREE = await import('three');
const {mountModels} = await import(file('static/twin/library_page/models.js'));
const {mergedCost} = await import(file('static/twin/library_page/merged_model.js'));
const {LOOK_REASONS, lowLookControls} = await import(file('static/twin/low_look_controls.js'));
const host = document.createElement('main'); document.body.append(host);
const id = 'import-merged-test', other = 'other-model';
const records = new Map([[id, {id,name:'Bench',kind:'furniture',model:'model.glb',size:[1,1,1],
  parts_version:1,revision:1,bytes:1,thumbnail:'thumb.png',
  parts:['seat','base'].map(key=>({key,name:key,triangles:12,has_normal_map:key==='seat'})),
  lods:[{name:'lod1.glb',percent:55},{name:'lod2.glb',percent:20}]}]]);
records.set(other,{...records.get(id),id:other,builtin:true,normal_maps:true,
  parts:records.get(id).parts.map(part=>({...part,has_normal_map:false}))});
const slow='import-slow-test'; records.set(slow,{...records.get(id),id:slow});
const calls=[], requests=[], alerts=[], jobs=[];
window.showGlobalAlert=message=>alerts.push(message);
window.twinManifest={}; window.twinKit={materials:{},manifest:{}};
globalThis.fetch=async (url, init)=>{requests.push({url,method:init?.method});return new Response('',{status:404});};
const clone=structuredClone, pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function until(check) {
  for(let i=0;i<100;i++) { if(check())return; await pause(15); }
  assert.fail('Expected state did not arrive');
}
function mesh() {
  const geometry = new THREE.BoxGeometry(), material = new THREE.MeshStandardMaterial({map:new THREE.Texture()});
  const freed=[];
  for (const [resource,type] of [[geometry,'geometry'],[material,'material'],[material.map,'texture']])
    resource.addEventListener('dispose',()=>freed.push(type));
  const root=new THREE.Group(); root.add(new THREE.Mesh(geometry,material));
  return {root,freed};
}
const displayed = {model:null, comparison:null,wireframe:false,light:'studio'};
let fail=false, hold=false, previewOptions, releaseSlow;
const page=mountModels(host,{initialModelId:id,
  async api(path, method, body) {
    calls.push({path,method,body});
    if(path==='models')return {models:[...records.values()].map(record=>clone(record))};
    if(path==='materials')return {materials:[]};
    const record=records.get(path.split('/')[1]);
    if(method==='PATCH'){const {revision,...fields}=body;assert.equal(revision,record.revision);Object.assign(record,fields);record.revision++;}
    return clone(record);
  },
  async loadModel(asset,kit,late,options) {
    if (options.lookSource) assert.equal(options.tier,'low');
    if (asset===slow && !options.lookSource && !options.source) await new Promise(resolve=>{releaseSlow=resolve;});
    return mesh().root;
  },
  async makeLook(model,look,{signal}) {
    const result=mesh(),job={...result,signal,look};
    jobs.push(job);
    if(fail)throw new Error('The texture could not load.');
    if(hold) await new Promise(resolve=>{job.release=resolve;});
    return {root:result.root,bytes:new ArrayBuffer(128),info:{width:1024,height:512,triangles:2410,draws:1,textureBytes:1048576,halved:true}};
  },
  createPreview(canvas,options) {
    previewOptions=options;
    return {setModel:model=>displayed.model=model,setComparison:(model,options)=>{displayed.comparison=options;options?.onLayout(false,1);},
      setLight:value=>displayed.light=value,setWireframe:on=>displayed.wireframe=on,isWireframe:()=>displayed.wireframe,
      dispose(){},captureThumbnail(){},highlightPart(){},partAt(){},setActive(){}};
  },
  async buildLevels(record,source) { return record; },
});
const field=key=>host.querySelector(`[data-look-field="${key}"]`);
const action=key=>host.querySelector(`[data-action="${key}"]`);
const selected=()=>host.querySelector('[data-model-level][aria-pressed="true"]')?.dataset.modelLevel;
const cost=()=>host.querySelector('[data-look-cost]').textContent;
const change=(control,properties)=>fire(Object.assign(control,properties),'change');
const get=()=>records.get(id);
try {
  await page.ready;
  assert.deepEqual(alerts,[]);
  for (const [reason,words] of Object.entries(LOOK_REASONS)) assert.equal(mergedCost({reason}),words);
  assert.match(cost(),/Press Merged/);
  assert.deepEqual(Array.from(field('normal_maps').children, option=>[option.value,option.textContent]),
    [['','Auto'],['true','On'],['false','Off']]);
  const preview = {info:{draws:1,originalDraws:2,width:4,height:4,textureBytes:400},bytes:new ArrayBuffer(400)};
  assert.match(mergedCost({preview}),/under 0.1 MB of texture memory.*under 0.1 MB file/);
  assert.equal(mergedCost({preview:{...preview,bytes:{byteLength:51*1024*1024}}}),
    'This merged model is 51 MB. The limit is 50 MB. Lower its texture resolution.');
  assert.ok(field('texture_density').parentElement.classList.contains('merged-select'));
  assert.ok(field('normal_maps').parentElement.classList.contains('merged-select'));
  preview.info.textureBytes = 1294567;
  assert.match(mergedCost({preview}),/about 1.2 MB of texture memory/);
  const copyControls = document.createElement('div');
  const paintCopy = lowLookControls({host:copyControls,copy:true});
  const copyBump = copyControls.querySelector('[data-look-field="normal_maps"]');
  for (const [value, autoBump, expected] of [[null,true,'Auto: on'],[null,false,'Auto: off'],
    [true,false,'on'],[false,false,'off']]) {
    paintCopy({model:{normal_maps:value},hasBump:true,autoBump});
    assert.equal(copyBump.children[0].textContent,`As the model (${expected})`);
  }
  paintCopy({reason:'no_parts_stamp',hasBump:false});
  assert.doesNotMatch(copyControls.textContent,/parts have not been recorded/);
  assert.doesNotMatch(copyControls.textContent,/No part of this model/);
  paintCopy({reason:'keep_materials',model:{keep_materials:true}});
  assert.doesNotMatch(copyControls.textContent,/bump detail do not apply/);
  paintCopy({model:{keep_materials:true},piece:{texture_density:42}});
  const copyDensity=copyControls.querySelector('[data-look-field="texture_density"]');
  assert.equal(copyDensity.disabled,false);
  assert.deepEqual([...copyDensity.children].filter(option=>!option.disabled).map(option=>option.value),['','custom']);
  assert.equal(copyControls.querySelector('[data-look-field="custom_density"]').disabled,true);
  paintCopy({hasBump:false});
  assert.equal(copyBump.disabled,true);
  assert.match(copyControls.textContent,/No part of this model has bump detail/);
  paintCopy({piece:{normal_maps:false},hasBump:false});
  assert.equal(copyBump.disabled,false);
  await change(field('texture_density'),{value:'64'}); await until(()=>get().texture_density===64);
  await change(field('texture_density'),{value:'custom'});
  assert.equal(field('custom_density').parentElement.hidden,false);
  await change(field('custom_density'),{value:'5096.25'}); await until(()=>get().texture_density===5096.25);
  assert.equal(field('texture_density').value,'custom'); assert.equal(field('custom_density').value,'5096.25');
  await change(field('keep_materials'),{checked:true}); await until(()=>get().keep_materials===true);
  assert.equal(field('texture_density').disabled,false);
  await change(field('texture_density'),{value:''}); await until(()=>get().texture_density===null);
  assert.ok(field('texture_density').disabled && field('normal_maps').disabled);
  assert.equal(cost(),LOOK_REASONS.keep_materials);
  await change(field('keep_materials'),{checked:false}); await until(()=>get().keep_materials===false);
  await change(field('normal_maps'),{value:'true'}); await until(()=>get().normal_maps===true);
  hold=true;
  await fire(action('level-merged'),'click'); await until(()=>jobs.length===1);
  assert.match(host.querySelector('[data-model-progress]').textContent,/Making the merged model/);
  await fire(action('level-1'),'click'); assert.ok(jobs[0].signal.aborted);
  jobs[0].release(); await until(()=>jobs[0].freed.length===3);
  hold=false;
  await fire(action('level-merged'),'click'); await until(()=>cost().includes('Halved'));
  assert.equal(jobs[1].look.scale,1); assert.equal(jobs[1].look.density,'auto'); assert.equal(jobs[1].look.normals,true);
  assert.match(cost(),/1 draw instead of 1.*1024 \u00d7 512.*about 1 MB/);
  assert.match(host.querySelector('[data-merged-model]').textContent,/Bump detail adds about/);
  await fire(action('compare'),'click'); await until(()=>displayed.comparison?.showRight);
  await fire(action('compare-in-use'),'click');
  assert.equal(displayed.comparison.level,3);
  assert.match(host.querySelector('.library-compare-canvas').textContent,/Original .*Merged \u00b7 2,410 triangles \u00b7 1 draw/);
  assert.match(host.textContent,/Low uses this at every distance/);
  await fire(action('wireframe'),'click'); assert.ok(displayed.wireframe);
  await fire(action('sun'),'click'); assert.equal(displayed.light,'sun');
  assert.equal(previewOptions.canPickPart(),false);
  previewOptions.onPartDrop('@look','wood');
  assert.equal(alerts.at(-1),'Choose Full, Mid or Far to change a part.');
  await change(field('texture_density'),{value:'32'}); await until(()=>get().texture_density===32);
  await pause(100); assert.equal(jobs.length,2); assert.equal(jobs[1].freed.length,3);
  await until(()=>jobs.length===3 && displayed.model===jobs[2].root);
  await fire(action('level-1'),'click');
  await change(field('texture_density'),{value:'128'}); await until(()=>get().texture_density===128);
  await pause(650); assert.equal(jobs.length,3);
  fail=true;
  await fire(action('level-merged'),'click'); await until(()=>alerts.at(-1)==='The texture could not load.');
  assert.equal(selected(),'1');
  fail=false;
  await fire(action('level-merged'),'click'); await until(()=>jobs.length===5 && displayed.model===jobs[4].root);
  get().lods[1].revision=2; get().revision++;
  document.dispatchEvent(new Event('chf-twin-update'));
  await until(()=>jobs.length===6 && displayed.model===jobs[5].root);
  assert.equal(jobs[5].look.revision,2,'external Far upload remakes the Merged preview');
  hold=true;
  await change(field('normal_maps'),{value:'false'});
  await until(()=>jobs.length===7);
  await page.select(other);
  assert.ok(jobs[6].signal.aborted,'selecting another model aborts the make');
  jobs[6].release();await until(()=>jobs[6].freed.length===3);
  assert.equal(field('normal_maps').disabled,false,'saved On can be cleared after bump detail disappears');
  await change(field('normal_maps'),{value:'false'}); await until(()=>records.get(other).normal_maps===false);
  assert.equal(field('normal_maps').disabled,false,'saved Off can also be cleared');
  await change(field('normal_maps'),{value:''}); await until(()=>records.get(other).normal_maps===null);
  assert.equal(field('normal_maps').disabled,true);
  assert.match(host.querySelector('[data-merged-model]').textContent,/No part of this model has bump detail/);
  hold=false;
  // Merged pressed while the ordinary model is still loading, which that press cancels.
  const picked=page.select(slow); await until(()=>releaseSlow);
  await fire(action('level-merged'),'click'); await until(()=>displayed.model===jobs.at(-1).root && jobs.at(-1).look.asset===slow);
  assert.equal(action('compare').disabled,false,'Compare needs only the merged model');
  displayed.comparison=null;
  await fire(action('compare'),'click'); await until(()=>displayed.comparison?.showRight);
  releaseSlow(); await picked;
  assert.equal(displayed.model,jobs.at(-1).root);
  assert.ok(calls.every(call=>!call.method || call.method==='PATCH' && call.path.startsWith('models/')));
  assert.ok(requests.every(call=>!call.method || call.method==='GET'));
} finally { page.stop(); }
"""


if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(output)
    if not code:
        print('Merged controls, local preview, Compare, cancellation and remaking passed.')
    raise SystemExit(code)
