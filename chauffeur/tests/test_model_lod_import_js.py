"""Run real LOD simplification/export and binary chunk upload, without Chromium."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from test_twin_drag_js import DRIVER as BASE

ROOT = Path(__file__).resolve().parents[1]
DRIVER = BASE.split('const {createDrag, piecesOnMovedJoints}')[0] + r'''
const THREE=await import(three);
const {generateVersions,mountImports}=await import(file('static/twin/editor/imports.js'));
const {handleLodMessage}=await import(file('static/twin/lod_worker.js'));
const {GLTFLoader}=await import(file('static/vendor/three-r187/addons/loaders/GLTFLoader.js'));
globalThis.ProgressEvent=class {constructor(type,values){Object.assign(this,values);}};
globalThis.FileReader=class {
 readAsArrayBuffer(blob){blob.arrayBuffer().then(value=>{this.result=value;this.onloadend?.();});}
 readAsDataURL(blob){blob.arrayBuffer().then(value=>{this.result='data:'+blob.type+';base64,'+Buffer.from(value).toString('base64');this.onloadend?.();});}
};
Element.prototype.toDataURL=()=> 'data:image/png;base64,preview';
window.chfBase='../';window.location={href:'http://house.test/house/editor'};
let workerStarts=0,workerStops=0;
window.chfLodWorker={worker:file('static/twin/lod_worker.js')+'?v=1',simplifier:file('static/vendor/meshoptimizer-1.3.0/meshopt_simplifier.js')+'?v=1'};
globalThis.Worker=class {
 constructor(url,options){assert.equal(url,window.chfLodWorker.worker);assert.equal(options.type,'module');workerStarts++;}
 postMessage(message,transfers){
  const copy=structuredClone(message,{transfer:transfers});
  setTimeout(()=>handleLodMessage(copy,(data,transfers)=>{
   if(!this.stopped)this.onmessage({data:structuredClone(data,{transfer:transfers})});
  }),0);
 }
 terminate(){this.stopped=true;workerStops++;}
};
const source=new THREE.Group(),geometry=new THREE.SphereGeometry(2,112,112),material=new THREE.MeshStandardMaterial();
const mesh=new THREE.Mesh(geometry,material);source.add(mesh);
const {stampParts, pendingLevels, buildLevels}=await import(file('static/twin/model_levels.js'));
const {DEFAULT_LOD_REDUCE, lodReduce}=await import(file('static/twin/model_parts.js'));
const {modelAssetKey, modelRecord, rememberImport}=await import(file('static/twin/twin_library.js'));
const id='import-'+ '8'.repeat(32),entry={id,kind:'car',model:'original.glb',files:{'original.glb':true},lods:[],revision:0,lod_percent:[100,25,5],parts:stampParts(source)};
let upload=null,buffer=null,calls=[];
globalThis.fetch=async (input,opts={})=>{
 const url=typeof input==='string'?input:input.url;
 const reply=value=>new Response(JSON.stringify(value),{status:200});calls.push([url,opts.method]);
 if(url.endsWith('/models/'+id)&&opts.method==='PATCH'){
  const body=JSON.parse(opts.body);assert.equal(body.revision,entry.revision);assert.equal(body.parts_version,1);assert.deepEqual(body.parts,entry.parts);
  Object.assign(entry,body);entry.revision++;return reply(entry);
 }
 if(url.endsWith('/imports/uploads')){
  upload=JSON.parse(opts.body);assert.equal(upload.asset_id,id);assert.ok(['lod1.glb','lod2.glb'].includes(upload.lod));
  assert.equal(upload.percent,entry.lod_percent[Number(upload.lod[3])]);
  assert.deepEqual(upload.reduce,DEFAULT_LOD_REDUCE);assert.equal(upload.reduce_result,undefined);
  assert.deepEqual(upload.files,[{name:upload.lod,size:upload.size}]);buffer=new Uint8Array();return reply({upload_id:'derived',chunk_bytes:4194304});
 }
 if(url.endsWith('/derived/0')){buffer=new Uint8Array(await opts.body.arrayBuffer());assert.equal(buffer.byteLength,upload.size);return reply({received:buffer.byteLength,index:1});}
 if(url.endsWith('/derived/finish')){
  assert.equal(new DataView(buffer.buffer).getUint32(0,true),0x46546c67,'actual binary GLB');
  const decoded=await new GLTFLoader().parseAsync(buffer.buffer,'');let triangles=0;
  decoded.scene.traverse(o=>{if(o.isMesh)triangles+=(o.geometry.index?.count||o.geometry.attributes.position.count)/3;});
  entry.lods.push({name:upload.lod,triangles,bytes:buffer.byteLength,percent:upload.percent,revision:1});entry.files[upload.lod]=true;entry.revision++;return reply(entry);
 }
 throw new Error('Unexpected derived request '+url);
};
const progress=[];
const abort=new AbortController(),rows=await generateVersions(entry,source,abort.signal,text=>progress.push(text));
assert.equal(rows.length,2,'generation must reach exporter and uploads instead of swallowing an error');
assert.deepEqual(entry.lods.map(l=>l.name),['lod1.glb','lod2.glb']);
rows.forEach((row,i)=>assert.equal(row.triangles,entry.lods[i].triangles));
assert.ok(entry.lods[1].bytes<entry.lods[0].bytes);assert.equal(source.children[0].geometry,geometry);assert.equal(source.children[0].material,material);
assert.equal(calls.length,7);assert.ok(rows.every(r=>r.picture.startsWith('data:image/png')));
assert.deepEqual(progress,['Making lighter versions… 1 of 2','Making lighter versions… 2 of 2']);
assert.equal(workerStarts,2);assert.equal(workerStops,2,'both versions release their worker');
console.log('ok actual LOD generation, GLTFExporter binary export, two chunk uploads on same import, decoded counts and compact bytes');

{
 const defaultRow = DEFAULT_LOD_REDUCE, reducer = { method:'crude', drift:2, doubled:true };
 const untouched = { ...entry, id:'import-'+'6'.repeat(32), revision:3 };
 rememberImport(untouched);
 const expected = '{"kind":"car","model":"original.glb","files":{"original.glb":true,"lod1.glb":true,"lod2.glb":true},"revision":3,"lod_percent":[100,25,5],"lods":[{"name":"lod1.glb","percent":25,"revision":1},{"name":"lod2.glb","percent":5,"revision":1}],"fix":null,"parts_version":1,"materials":{}}';
 assert.equal(JSON.stringify(modelAssetKey(untouched.id,{})),expected);
 assert.deepEqual(pendingLevels(untouched),[]);
 const normal = await modelRecord(untouched.id);
 assert.deepEqual(normal.lod_reduce,[defaultRow,defaultRow,defaultRow]);
 assert.deepEqual(pendingLevels(normal),[]);
 const legacyCareful = {...defaultRow, doubled:true};
 const legacy = {...normal, lods:normal.lods.map(lod => ({...lod, reduce:legacyCareful}))};
 assert.deepEqual(pendingLevels(legacy),[],'Careful upload metadata with doubled faces matches default');

 assert.equal(JSON.stringify(modelAssetKey(untouched.id,{})),expected);
 const custom = { ...normal, lod_reduce:[defaultRow,reducer,defaultRow] };
 rememberImport(custom);
 assert.deepEqual(pendingLevels(custom).map(level=>level.name),['lod1.glb']);
 assert.deepEqual(modelAssetKey(custom.id,{}).lod_reduce,custom.lod_reduce);
 const rebuilt = await buildLevels(custom,source,{upload:async(files,progress,signal,derived)=>{
   assert.equal(files.length,1);assert.equal(files[0].name,'lod1.glb');
   assert.deepEqual(derived.reduce,reducer);
   const decoded = await new GLTFLoader().parseAsync(await files[0].arrayBuffer(),'');
   const bounds = new THREE.Box3().setFromObject(source);
   let stats, anchor, foundPart;
   decoded.scene.traverse(node=>{
     if (node.userData.reduceResult) stats=node.userData.reduceResult;
     if (node.userData.modelLevelAnchor) anchor=node.userData.modelLevelAnchor;
     if (node.isMesh) foundPart=node.material.userData.partKey;
   });
   assert.equal(foundPart,material.userData.partKey);
   assert.deepEqual(stats,derived.reduce_result);
   assert.deepEqual(anchor,{ original:['original.glb',100,0],min:bounds.min.toArray(),max:bounds.max.toArray() });
   const updated = { ...custom.lods[0], reduce:derived.reduce, reduce_result:stats, revision:2 };
   return { ...custom, lods:[updated,custom.lods[1]], revision:4 };
 }});
 assert.deepEqual(pendingLevels(rebuilt),[]);
 const cached = await modelRecord(custom.id);
 assert.deepEqual(lodReduce(cached,1),reducer);
 assert.deepEqual(cached.lods[0].reduce_result,rebuilt.lods[0].reduce_result);
 console.log('ok untouched asset key and pending levels, reducer upload extras and original model anchor');
}
globalThis.fetch=async()=>{throw new Error('upload offline');};
assert.deepEqual(await generateVersions({...entry,lods:[]},source,new AbortController().signal),[]);
abort.abort();assert.deepEqual(await generateVersions(entry,source,abort.signal),[]);
console.log('ok failed and cancelled optional generation return quietly and preserve original');

const ProtocolWorker=globalThis.Worker;delete globalThis.Worker;
const huge=new THREE.Mesh(new THREE.SphereGeometry(2,390,390),material);
const skipped=await generateVersions({...entry,lods:[]},huge,new AbortController().signal);
assert.equal(skipped.length,0);assert.match(skipped.note,/200,000 triangles.*worker is unavailable/);
assert.equal(huge.geometry.attributes.position.count,391*391);
console.log('ok no-worker oversized mesh returns no LODs, keeps its original and reports the quiet skip reason');

// Drive the actual add() entry point, including loadModel and details(), with
// a manually advanced rAF queue. Generation must wait until after dialog paint.
const {GLTFExporter}=await import(file('static/vendor/three-r187/addons/exporters/GLTFExporter.js'));
const modelBytes=await new GLTFExporter().parseAsync(source,{binary:true});
const picker=new Element(),status=new Element(),jobStatus=new Element(),scene=new Element(),host=new Element(),canvas=new Element();
host.append(scene);picker.files=[new File([modelBytes],'dialog.glb')];
document.getElementById=id=>({'library-import-files':picker,'library-status':status,'library-jobs':jobStatus,'editor-scene':scene}[id]||null);
Element.prototype.focus=function(){};
Object.defineProperty(Element.prototype,'isConnected',{get(){return !!this.parentElement;}});
window.twinObjectSchema={kinds:{car:{},furniture:{},door:{},window:{}}};
window.showGlobalAlert=message=>{throw new Error(message);};
const fresh={id:'import-'+'9'.repeat(32),name:'dialog',model:'original.glb',files:{'original.glb':true},lods:[],revision:0,lod_percent:[100,25,5],parts:[]};
let deleted=false;
globalThis.fetch=async(input,opts={})=>{
 const url=typeof input==='string'?input:input.url;
 const json=value=>new Response(JSON.stringify(value));
 if(url.endsWith('/import-settings'))return json({limit_mb:50,unpacked_limit_mb:200});
 if(url.endsWith('/models/'+fresh.id)&&opts.method==='PATCH'){const body=JSON.parse(opts.body);assert.equal(body.revision,fresh.revision);assert.ok(body.parts.length);Object.assign(fresh,body);fresh.revision++;return json(fresh);}
 if(url.endsWith('/imports/uploads'))return json({upload_id:'dialog',chunk_bytes:4194304});
 if(url.endsWith('/dialog/0'))return json({});
 if(url.endsWith('/dialog/finish'))return json(fresh);
 if(url.includes(fresh.id)&&url.endsWith('original.glb'))return new Response(modelBytes);
 if(url.endsWith('/imports/'+fresh.id)&&opts.method==='DELETE'){deleted=true;return json({});}
 if(url.endsWith('/imports'))return json([]);
 throw new Error('unexpected dialog request '+url);
};
const frames=[];globalThis.requestAnimationFrame=fn=>{frames.push(fn);return frames.length;};
globalThis.cancelAnimationFrame=()=>{};
globalThis.requestIdleCallback=fn=>setTimeout(fn,0);globalThis.cancelIdleCallback=clearTimeout;
const lifecycle=new AbortController();
mountImports({canvas,kit:{},canEdit:()=>true,signal:lifecycle.signal,changed:async()=>{}});
picker.dispatchEvent(new Event('change'));
for(let i=0;i<100&&!host.children.some(n=>n.role==='dialog');i++)await new Promise(r=>setTimeout(r,5));
const dialog=host.children.find(n=>n.role==='dialog');assert.ok(dialog,'details() appended the actual import dialog');
const text=dialog.children.find(n=>n.textContent==='Making lighter versions…');assert.ok(text);
assert.equal(frames.length,1);assert.equal(text.textContent,'Making lighter versions…','generation has not started before rAF');
frames.shift()();await new Promise(r=>setTimeout(r,0));
assert.equal(text.textContent,'Making lighter versions…','first rAF leaves the dialog a paint opportunity');
assert.equal(frames.length,1);
frames.shift()();await new Promise(r=>setTimeout(r,0));
assert.equal(text.textContent,'Making lighter versions… 1 of 2','generation starts after dialog render and frame');
// Cancel while generation awaits its next frame; cleanup must not depend on
// another frame arriving (a closed/background tab may never deliver one).
dialog.children.find(n=>n.textContent==='Cancel').dispatchEvent(new Event('click'));
for(let i=0;i<100&&!deleted;i++)await new Promise(r=>setTimeout(r,5));
assert.equal(deleted,true);assert.equal(host.children.some(n=>n.role==='dialog'),false);
lifecycle.abort();delete globalThis.requestAnimationFrame;
console.log('ok actual mountImports/add renders details before two fake animation frames start generation; Cancel cleans up without another frame');

// Accept more imports while the first worker is deliberately blocked. The
// foreground picker must be free, with exactly one background job at a time.
globalThis.Worker=ProtocolWorker;
let releaseWorker;
const workerGate=new Promise(resolve=>{releaseWorker=resolve;});
let activeWorkers=0,maxWorkers=0;
globalThis.Worker=class extends ProtocolWorker {
 constructor(...args){super(...args);activeWorkers++;maxWorkers=Math.max(maxWorkers,activeWorkers);}
 postMessage(...args){workerGate.then(()=>{if(!this.stopped)super.postMessage(...args);});}
 terminate(){if(!this.stopped)activeWorkers--;super.terminate();}
};
const entries=new Map(),uploads=new Map(),derived=[],changes=[];
let picked=0,uploadSerial=0;
globalThis.fetch=async(input,opts={})=>{
 const url=typeof input==='string'?input:input.url,json=value=>new Response(JSON.stringify(value));
 if(url.endsWith('/import-settings'))return json({limit_mb:50,unpacked_limit_mb:200});
 if(url.endsWith('/imports'))return json([...entries.values()]);
 const stamp=url.match(/\/models\/(import-\d{32})$/);
 if(stamp&&opts.method==='PATCH'){const e=entries.get(stamp[1]),body=JSON.parse(opts.body);assert.ok(e);assert.equal(body.revision,e.revision);assert.ok(body.parts.length);assert.equal(body.parts_version,1);Object.assign(e,body);e.revision++;return json(e);}
 if(url.endsWith('/imports/uploads')){
  const body=JSON.parse(opts.body),key='queue'+(++uploadSerial);uploads.set(key,body);
  return json({upload_id:key,chunk_bytes:4194304});
 }
 const chunk=url.match(/\/(queue\d+)\/(0|finish)$/);
 if(chunk){
  const body=uploads.get(chunk[1]);if(chunk[2]==='0')return json({});
  if(body.asset_id){const e=entries.get(body.asset_id);assert.ok(e,'cancelled/deleted entries never upload');
   assert.equal(body.percent,e.lod_percent[Number(body.lod[3])]);e.lods.push({name:body.lod,percent:body.percent,revision:1});e.files[body.lod]=true;e.revision++;derived.push([e.id,body.lod]);return json(e);}
  const e={...fresh,id:'import-'+String(++picked).repeat(32),name:body.name,lods:[],files:{'original.glb':true},revision:0,parts:[],parts_version:undefined};
  entries.set(e.id,e);return json(e);
 }
 const asset=url.match(/\/(import-\d{32})(?:\/original.glb)?$/);
 if(asset){const e=entries.get(asset[1]);
  if(url.endsWith('original.glb'))return new Response(modelBytes);
  if(opts.method==='PATCH'){Object.assign(e,JSON.parse(opts.body));return json(e);}
  if(opts.method==='DELETE'){entries.delete(asset[1]);return json({});}
 }
 throw new Error('unexpected queue request '+url);
};
const queueLife=new AbortController();
const queueControl=mountImports({canvas,kit:{},canEdit:()=>true,signal:queueLife.signal,changed:async(e,options)=>changes.push([e?.id,options])});
const until=async(test,label,pump=false)=>{
 for(let i=0;i<2000&&!test();i++){
  if(pump){const batch=frames.splice(0);batch.forEach(fn=>fn());}
  await new Promise(r=>setTimeout(r,2));
 }
 assert.ok(test(),label);
};
globalThis.requestAnimationFrame=fn=>{frames.push(fn);return frames.length;};
const open=async name=>{
 picker.value=name+'.glb';picker.files=[new File([modelBytes],name+'.glb')];picker.dispatchEvent(new Event('change'));
 await until(()=>host.children.some(n=>n.role==='dialog'),'next import dialog opens while worker is blocked');
 return host.children.find(n=>n.role==='dialog');
};
const added='Model added. Drag its thumbnail onto a floor, the ground or a wall.';
const accept=async dialog=>{dialog.dispatchEvent(new Event('submit',{cancelable:true}));
 await until(()=>status.textContent!=='Loading model…'&&picker.value==='','accept releases the picker');
 assert.equal(status.textContent,added,'the action confirmation survives background progress');};
const firstDialog=await open('First');
firstDialog.children.find(n=>n.textContent==='Name').children[0].value='Kia EV9';
await accept(firstDialog);
await until(()=>activeWorkers===1,'first job reaches the worker',true);
await accept(await open('Second'));
const cancelled=await open('Cancelled');cancelled.children.find(n=>n.textContent==='Cancel').dispatchEvent(new Event('click'));
await until(()=>!entries.has('import-'+'3'.repeat(32))&&picker.value==='','queued Cancel deletes its import');
await accept(await open('Deleted'));
const removed='import-'+'4'.repeat(32);queueControl.cancel(removed);entries.delete(removed);
assert.match(jobStatus.textContent,/Making lighter versions for Kia EV9/);
assert.equal(status.textContent,added);
assert.equal(derived.length,0,'acceptance does not await optional generation');
assert.equal(activeWorkers,1,'later imports do not start another worker');
const alerts=[];window.showGlobalAlert=message=>alerts.push(message);
picker.value='unsupported.skp';picker.files=[new File(['unsupported'],'unsupported.skp')];picker.dispatchEvent(new Event('change'));
await until(()=>picker.value===''&&/SketchUp/.test(status.textContent),'import errors remain on the action status line');
const actionError=status.textContent;
assert.deepEqual(alerts,[actionError]);
assert.match(jobStatus.textContent,/Making lighter versions for Kia EV9/);
releaseWorker();
await until(()=>derived.length===4,'both accepted originals finish their background versions',true);
await until(()=>activeWorkers===0,'workers are released',true);
assert.equal(maxWorkers,1);
assert.equal(status.textContent,actionError,'background completion preserves the action error');
assert.match(jobStatus.textContent,/Lighter versions ready for Second/);
assert.deepEqual(derived.map(([id,name])=>[id.at(-1),name]),[['1','lod1.glb'],['1','lod2.glb'],['2','lod1.glb'],['2','lod2.glb']]);
assert.equal(changes.filter(([,options])=>options?.added).length,3);
assert.ok(changes.some(([id,options])=>id.endsWith('2')&&!options),'background metadata reaches the library');
let heldWorker=false;
globalThis.Worker=class extends ProtocolWorker {postMessage(){heldWorker=true;}};
await accept(await open('Close active'));
await until(()=>heldWorker,'closing scenario reaches an active worker',true);
await accept(await open('Close queued'));
const beforeCloseStops=workerStops;queueLife.abort();
await until(()=>workerStops>beforeCloseStops,'closing terminates the active worker');
assert.equal(derived.length,4,'closing cancels active and pending jobs without uploading');
delete globalThis.requestAnimationFrame;
const {forgetImport}=await import(file('static/twin/twin_library.js'));
for(const e of entries.values())forgetImport(e.id);
console.log('ok accepting consecutive imports frees the picker during a blocked worker; one queue survives imports, cancels and deletion');

// Existing imports take the same worker/export/upload path in background.
globalThis.Worker=ProtocolWorker;
const background={...fresh,id:'import-'+'7'.repeat(32),lods:[],revision:0,parts:[],parts_version:undefined};
let derivedName,backgroundUploads=0;
globalThis.fetch=async(input,opts={})=>{
 const url=typeof input==='string'?input:input.url;
 const json=value=>new Response(JSON.stringify(value));
 if(url.endsWith('/import-settings'))return json({limit_mb:50,unpacked_limit_mb:200});
 if(url.endsWith('/imports'))return json([background]);
 if(url.includes(background.id)&&url.endsWith('original.glb'))return new Response(modelBytes);
 if(url.endsWith('/models/'+background.id)&&opts.method==='PATCH'){const body=JSON.parse(opts.body);assert.equal(body.revision,background.revision);assert.ok(body.parts.length);Object.assign(background,body);background.revision++;return json(background);}
 if(url.endsWith('/imports/uploads')){
  const body=JSON.parse(opts.body);assert.equal(body.asset_id,background.id);derivedName=body.lod;
  return json({upload_id:'background',chunk_bytes:4194304});
 }
 if(url.endsWith('/background/0'))return json({});
 if(url.endsWith('/background/finish')){
  backgroundUploads++;background.lods.push({name:derivedName,percent:background.lod_percent[Number(derivedName[3])],revision:1});background.files[derivedName]=true;background.revision++;return json(background);
 }
 throw new Error('unexpected background request '+url);
};
const backgroundLife=new AbortController(),workersBefore=workerStarts;
mountImports({canvas,kit:{},canEdit:()=>true,signal:backgroundLife.signal,changed:async()=>{}});
for(let i=0;i<1000&&backgroundUploads<2;i++)await new Promise(r=>setTimeout(r,5));
backgroundLife.abort();
assert.equal(backgroundUploads,2);assert.equal(workerStarts-workersBefore,2);
assert.deepEqual(background.lods.map(l=>l.name),['lod1.glb','lod2.glb']);
console.log('ok existing-import background job uses the same worker, real exporter and derived upload path');

// Early file picks (!canEdit) and picks while another import is busy must show
// a status line in #library-status, clear picker.value, never open a dialog,
// and never start an upload.
{
  for (const name of ['alert', 'confirm', 'prompt']) window[name] = () => { throw new Error('browser dialog forbidden'); };
  window.showGlobalAlert = msg => { throw new Error('unexpected global alert: ' + msg); };
  let editable = false, uploadRequests = 0, releaseHeldSettings;
  const heldSettings = new Promise(resolve => { releaseHeldSettings = resolve; });
  let settingsCalls = 0;
  globalThis.fetch = async (input, opts = {}) => {
    const url = typeof input === 'string' ? input : input.url;
    const json = value => new Response(JSON.stringify(value));
    if (url.endsWith('/import-settings')) {
      settingsCalls++;
      // Call 1 is mountImports initial fetch; call 2 is the first active add() call held to keep busy=true.
      if (settingsCalls === 2) await heldSettings;
      return json({ limit_mb: 50, unpacked_limit_mb: 200 });
    }
    if (url.endsWith('/imports')) return json([]);
    if (url.includes('/imports/uploads')) {
      uploadRequests++;
      return json({ upload_id: 'unexpected', chunk_bytes: 4194304 });
    }
    throw new Error('unexpected guard request ' + url);
  };
  const guardLife = new AbortController();
  status.textContent = 'Opening the library…';
  mountImports({ canvas, kit: {}, canEdit: () => editable, signal: guardLife.signal, changed: async () => {} });
  await new Promise(r => setTimeout(r, 10));

  // 1) canEdit() false: status message shown, picker cleared, no upload.
  picker.value = 'C:\\fakepath\\early.glb';
  picker.files = [new File([modelBytes], 'early.glb')];
  picker.dispatchEvent(new Event('change'));
  await new Promise(r => setTimeout(r, 10));
  assert.equal(uploadRequests, 0, 'canEdit false must not start an upload');
  assert.equal(picker.value, '', 'canEdit false clears picker.value so the same file can be picked again');
  assert.match(status.textContent, /Importing is paused/i, 'canEdit false shows a paused status message');

  // 2) busy true: start one import held in flight, then pick another file -> status message + picker cleared.
  editable = true;
  picker.value = 'C:\\fakepath\\first.glb';
  picker.files = [new File([modelBytes], 'first.glb')];
  picker.dispatchEvent(new Event('change'));
  await new Promise(r => setTimeout(r, 10));

  picker.value = 'C:\\fakepath\\second.glb';
  picker.files = [new File([modelBytes], 'second.glb')];
  picker.dispatchEvent(new Event('change'));
  await new Promise(r => setTimeout(r, 10));
  assert.equal(uploadRequests, 0, 'busy pick must not start an upload');
  assert.equal(picker.value, '', 'busy pick clears picker.value so the same file can be picked again');
  assert.match(status.textContent, /already running/i, 'busy pick shows an import-already-running status message');

  guardLife.abort();
  releaseHeldSettings();
  await new Promise(r => setTimeout(r, 20));
  console.log('ok early (!canEdit) and busy file picks show #library-status, clear picker.value and skip upload');
}
'''

if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='lod_export_') as temp:
        driver, config = Path(temp) / 'driver.mjs', Path(temp) / 'config.json'
        driver.write_text(DRIVER, encoding='utf-8')
        config.write_text(json.dumps({'root': ROOT.as_posix()}), encoding='utf-8')
        result = subprocess.run([shutil.which('node'), str(driver), str(config)], capture_output=True, text=True, timeout=280)
        print(result.stdout, end='')
        if result.returncode:
            raise AssertionError(result.stderr)
