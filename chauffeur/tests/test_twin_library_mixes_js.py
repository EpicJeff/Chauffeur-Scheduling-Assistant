"""Mix Library: real controls, save lifecycle and real sample-bed scene builds."""
from pathlib import Path
import sys
from twin_editor_dom import run_node
from test_twin_tree_once_js import PREFIX

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PREFIX + r"""
Element.prototype.toDataURL=()=> 'data:image/png;base64,plant-thumbnail';
const THREE=await import('three');
THREE.TextureLoader.prototype.load=function(url,done){const t=new THREE.Texture({width:16,height:16});queueMicrotask(()=>done?.(t));return t;};
const {mountPlantMixes,buildMixSample}=await import(file('static/twin/library_page/plant_mixes.js'));
const {mountLibraryPage}=await import(file('static/twin/library_page/page.js'));
const table=JSON.parse(readFileSync(new URL(file('static/twin/plant_mix_fields.json')),'utf8'));
const clone=x=>structuredClone(x),pause=ms=>new Promise(r=>setTimeout(r,ms));
const deferred=()=>{let resolve;const promise=new Promise(r=>resolve=r);return {promise,resolve};};
const row=()=>({id:'r-12345678',plant:{preset:'Bush 1'},...Object.fromEntries(table.row_fields.map(f=>[f.path,clone(f.default)]))});
const seed={id:'mix-demo',name:'Demo border',revision:1,archived:false,fill:.8,inset_ft:.5,rows:[row()]};
const kit={materials:{},shrubs:['Bush 1','Bush 2'],backdrop_trees:['Pine Medium'],specimen_trees:[]};
function harness(extra={}){
 const root=new Element();document.body.append(root);const calls=[],records=new Map([[seed.id,clone(seed)],['mix-old',{...clone(seed),id:'mix-old',name:'Old border',archived:true}]]);
 let current,disposed=0,fail=false;
 const preview={setModel:o=>current=o,setActive(){},captureThumbnail:()=> 'data:image/png;base64,bed',dispose:()=>disposed++};
 const api=async(path,method='GET',body)=>{
  calls.push({path,method,body:clone(body)});
  if(path==='editor/plant-mixes'&&method==='GET')return {mixes:[...records.values()],revision:1};
  if(path==='editor/plants')return {species:[{id:'plant-demo',name:'Demo species',base:'Bush 1',kind:'shrub',options:{},revision:1}]};
  if(path==='models')return {models:[{id:'import-demo',name:'Demo imported plant',kind:'plant'},{id:'import-chair',name:'Chair',kind:'furniture'}]};
  if(path==='materials')return {materials:[]};
  if(path==='editor/plant-mixes'&&method==='POST'){const rec={...clone(seed),...clone(body),id:'mix-new'};records.set(rec.id,rec);return clone(rec);}
  const id=path.split('/')[2],old=records.get(id);assert.ok(old,path);
  if(path.endsWith('/duplicate')){const rec={...clone(old),id:'mix-copy',name:old.name+' copy',archived:false};records.set(rec.id,rec);return clone(rec);}
  if(fail)throw Error('The mix could not be saved: offline test.');
  Object.assign(old,clone(body));old.revision++;return clone(old);
 };
 const fakeBuild=async()=>({group:new THREE.Group(),plants:24,triangles:48000,area:48,buildMs:7,dispose(){}});
 const view=mountPlantMixes(root,{api,kit,initialMixId:seed.id,createPreview:()=>preview,buildSample:fakeBuild,...extra});
 return {root,view,calls,records,api,preview,set fail(v){fail=v;},get current(){return current;},get disposed(){return disposed;}};
}
const action=(h,id)=>h.root.querySelector(`[data-action="${id}"]`);
const field=(h,path,index=0)=>h.root.querySelectorAll(`[data-mix-field="${path}"]`)[index];
async function change(el,value,type='input'){assert.ok(el);if(el.type==='checkbox')el.checked=value;else el.value=String(value);await fire(el,type);}
await test('tiles_names_duplicate_archive_restore_and_new',async()=>{
 const h=harness();try{await h.view.ready;
 assert.ok(h.root.querySelector('[data-mix="mix-demo"]'));assert.equal(h.root.querySelector('[data-mix="mix-old"]'),null);
 await change(h.root.querySelector('[data-show-archived]'),true,'change');assert.ok(h.root.querySelector('[data-mix="mix-old"]'));
 await change(h.root.querySelector('[data-mix-name]'),'Renamed');await click(action(h,'rename-mix'));assert.equal(h.records.get(seed.id).name,'Renamed');
 await click(action(h,'duplicate-mix'));assert.equal(h.calls.at(-1).path,'editor/plant-mixes/mix-demo/duplicate');
 await click(action(h,'archive-mix'));assert.equal(h.records.get('mix-copy').archived,true);
 await click(action(h,'archive-mix'));assert.equal(h.records.get('mix-copy').archived,false);
 await click(action(h,'new-mix'));assert.equal(h.root.querySelector('[data-new-mix-name]').hidden,false);
 await change(h.root.querySelector('[data-new-mix-name]'),'New border');await click(action(h,'create-mix'));assert.equal(h.records.get('mix-new').name,'New border');
 assert.ok(h.root.querySelectorAll('img').some(e=>e.src?.startsWith('data:image')),'sample-bed thumbnail');
 }finally{h.view.stop();assert.equal(h.disposed,1);}
});
await test('every_table_field_ranges_pairs_and_three_picker_groups',async()=>{
 const h=harness();try{await h.view.ready;
 for(const f of [...table.mix_fields,...table.row_fields]){
  const controls=h.root.querySelectorAll(`[data-mix-field="${f.path}"]`);assert.equal(controls.length,f.pair?2:1,f.path);
  for(const el of controls){if(f.enum)assert.deepEqual(el.children.map(e=>e.value),f.enum);else if(f.bool)assert.equal(el.type,'checkbox');else{assert.equal(+el.min,f.min);assert.equal(+el.max,f.max);assert.equal(+el.step,f.step);}}
 }
 const picker=h.root.querySelector('[data-mix-plant]');assert.deepEqual(picker.children.map(e=>e.label),['Kit presets','Library species','Imported plant models']);
 assert.ok(picker.children[1].children.some(e=>e.textContent==='Demo species'));assert.equal(picker.children[2].children.length,1);
 const browser=h.root.querySelector('[data-mix-plant-browser]');browser.open=true;await fire(browser,'toggle');
 for(let i=0;i<50&&!browser.querySelectorAll('img').some(e=>e.src);i++)await pause(10);
 assert.deepEqual(browser.querySelectorAll('h3').map(e=>e.textContent),['Kit presets','Library species','Imported plant models']);
 assert.ok(browser.querySelectorAll('img').some(e=>e.src?.startsWith('data:image')),'picker uses Library plant thumbnails');
 await click(browser.querySelectorAll('[data-action="pick-mix-plant"]')[1]);await h.view.flush();assert.deepEqual(h.calls.at(-1).body.rows[0].plant,{preset:'Bush 2'});
 await change(field(h,'height_ft',0),4);assert.equal(+field(h,'height_ft',1).value,4,'min cannot exceed max');
 await change(field(h,'weight'),999);assert.equal(+field(h,'weight').value,10);
 await change(picker,JSON.stringify({species:'plant-demo'}),'change');await h.view.flush();assert.deepEqual(h.calls.at(-1).body.rows[0].plant,{species:'plant-demo'});
 }finally{h.view.stop();}
});
await test('rows_add_remove_reorder_and_twelve_row_limit',async()=>{
 const h=harness();try{await h.view.ready;
 for(let i=1;i<12;i++)await click(action(h,'add-mix-row'));
 assert.equal(h.root.querySelectorAll('[data-mix-row]').length,12);assert.equal(action(h,'add-mix-row').disabled,true);assert.match(h.root.querySelector('[data-mix-row-limit]').textContent,/12/);
 await click(action(h,'remove-mix-row'));assert.equal(h.root.querySelectorAll('[data-mix-row]').length,11);
 await h.view.flush();assert.equal(h.calls.at(-1).body.rows.length,11);
 assert.equal(new Set(h.calls.at(-1).body.rows.map(r=>r.id)).size,11);
 const order=clone(h.records.get(seed.id).rows.map(r=>r.id));
 await click(h.root.querySelectorAll('[data-action="move-mix-row"]')[1]);await h.view.flush();
 [order[0],order[1]]=[order[1],order[0]];assert.deepEqual(h.records.get(seed.id).rows.map(r=>r.id),order);
 }finally{h.view.stop();}
});
await test('debounced_save_failure_keeps_edit_and_newer_edit_survives_save',async()=>{
 let h,hold=false,release;
 h=harness({api:(...args)=>Promise.resolve().then(async()=>{if(hold&&args[1]==='PATCH')await new Promise(r=>release=r);return h.api(...args);})});
 try{await h.view.ready;await change(field(h,'fill'),.4);await pause(360);assert.equal(h.records.get(seed.id).fill,.4);
 h.fail=true;await change(field(h,'fill'),.6);await assert.rejects(h.view.flush(),/offline test/);assert.equal(+field(h,'fill').value,.6);assert.match(h.root.querySelector('[data-mix-error]').textContent,/offline test/);
 h.fail=false;hold=true;const save=h.view.flush();await pause(1);await change(field(h,'fill'),.7);hold=false;release();await save;await h.view.flush();assert.equal(h.records.get(seed.id).fill,.7);
 assert.equal(+field(h,'fill').value,.7);
 await change(field(h,'weight'),3);await h.view.flush();await change(field(h,'weight'),4);await h.view.flush();assert.equal(h.records.get(seed.id).rows[0].weight,4,'row controls edit the current draft after saves');
 }finally{h.view.stop();}
});
await test('preview_supersede_dispose_seed_shape_cost_and_amber_threshold',async()=>{
 let builds=0,inflight=0,max=0,release,hold=false,freed=0,heavy=false;const entered=deferred();
 const seen=[];const h=harness({buildSample:async(mix,opts)=>{builds++;inflight++;max=Math.max(max,inflight);seen.push(clone({mix,shape:opts.shape,seed:opts.seed}));if(hold){const pending=new Promise(r=>release=r);entered.resolve();await pending;}inflight--;return {group:new THREE.Group(),plants:24,triangles:heavy?48001:48000,area:48,buildMs:7,dispose(){freed++;}};}});
 try{await h.view.ready;const cost=h.root.querySelector('[data-mix-cost]'),warning=h.root.querySelector('[data-mix-warning]');
 assert.equal(+cost.dataset.plants,50);assert.equal(+cost.dataset.triangles,100000);assert.equal(warning.hidden,true,'exact threshold is not above budget');
 assert.ok(cost.parentElement.children.indexOf(cost)>cost.parentElement.children.indexOf(cost.parentElement.querySelector('canvas')));
 hold=true;await change(field(h,'fill'),.3);await entered.promise;assert.ok(release);await change(field(h,'fill'),.4);heavy=true;hold=false;release();await pause(150);
 assert.equal(max,1);assert.ok(freed>0);assert.equal(seen.at(-1).mix.fill,.4);assert.equal(warning.hidden,false);
 const n=h.calls.filter(c=>c.method==='PATCH').length;
 await change(h.root.querySelector('[data-mix-seed]'),7);await click(action(h,'shuffle-mix'));await change(h.root.querySelector('[data-mix-shape]'),'kidney','change');await pause(140);
 assert.equal(seen.at(-1).shape,'kidney');await h.view.flush();assert.ok(h.calls.filter(c=>c.method==='PATCH').slice(n).every(c=>!('seed' in c.body)&&!('shape' in c.body)));
 }finally{h.view.stop();}
});
await test('failed_archive_and_rename_never_enter_the_draft_or_later_patch',async()=>{
 const h=harness();try{await h.view.ready;h.fail=true;
 await click(action(h,'archive-mix'));assert.equal(action(h,'archive-mix').textContent,'Archive');
 assert.match(h.root.querySelector('[data-mix-error]').textContent,/offline test/);
 h.fail=false;await change(field(h,'fill'),.5);await h.view.flush();
 assert.deepEqual(h.calls.at(-1).body,{fill:.5});assert.equal(h.records.get(seed.id).archived,false);
 h.fail=true;await change(h.root.querySelector('[data-mix-name]'),'Retry this name');await click(action(h,'rename-mix'));
 assert.equal(h.root.querySelector('[data-mix-name]').value,'Retry this name');
 h.fail=false;await change(field(h,'fill'),.6);await h.view.flush();
 assert.deepEqual(h.calls.at(-1).body,{fill:.6});assert.equal(h.records.get(seed.id).name,seed.name);
 await click(action(h,'rename-mix'));assert.equal(h.records.get(seed.id).name,'Retry this name');
 }finally{h.view.stop();}
});
await test('selected_kidney_preview_is_never_rebuilt_for_background_thumbnail',async()=>{
 const entered=deferred(),release=deferred(),seen=[];
 const h=harness({buildSample:async(mix,opts)=>{seen.push({fill:mix.fill,shape:opts.shape});if(mix.fill===.61){entered.resolve();await release.promise;}return {group:new THREE.Group(),plants:1,triangles:4,area:48,buildMs:1,dispose(){}};}});
 try{await h.view.ready;await change(h.root.querySelector('[data-mix-shape]'),'kidney','change');await change(field(h,'fill'),.61);await entered.promise;await h.view.flush();release.resolve();await pause(0);
 assert.deepEqual(seen.filter(r=>r.fill===.61).map(r=>r.shape),['kidney']);
 }finally{h.view.stop();}
});
await test('stale_failed_build_continues_latest_request_without_error',async()=>{
 let reject,hold=false;const seen=[],entered=deferred();
 const h=harness({buildSample:async mix=>{seen.push(mix.fill);if(hold){const pending=new Promise((_,r)=>reject=r);entered.resolve();await pending;}return {group:new THREE.Group(),plants:1,triangles:4,area:48,buildMs:1,dispose(){}};}});
 try{await h.view.ready;hold=true;await change(field(h,'fill'),.3);await entered.promise;assert.ok(reject);
 await change(field(h,'fill'),.4);hold=false;reject(Error('stale failure'));await pause(20);
 assert.equal(seen.at(-1),.4);assert.equal(h.root.querySelector('[data-mix-error]').textContent,'');
 }finally{h.view.stop();}
});
await test('inactive_live_preview_released_and_resume_preserves_orbit',async()=>{
 const freed=[],fits=[];let model,detachOptions;
 const h=harness({createPreview:()=>({setModel(o,opts){model=o;if(o&&opts)fits.push(opts.refit);if(!o)detachOptions=opts;},setActive(){},captureThumbnail(){return 'bed';},dispose(){}}),
 buildSample:async mix=>({group:new THREE.Group(),plants:1,triangles:4,area:48,buildMs:1,dispose(){freed.push(mix.fill);}})});
 try{await h.view.ready;h.view.setActive(false);assert.equal(model,null);assert.ok(freed.includes(seed.fill));assert.equal(detachOptions.preserveView,true);
 h.view.setActive(true);await pause(30);assert.ok(model);assert.equal(fits.at(-1),false);
 }finally{h.view.stop();}
});
await test('inactive_and_stopped_failed_builds_are_quiet',async()=>{
 for(const mode of ['inactive','stopped']){
  let reject,hold=false;const entered=deferred();
  const h=harness({buildSample:async()=>{if(hold){const pending=new Promise((_,r)=>reject=r);entered.resolve();await pending;}return {group:new THREE.Group(),plants:1,triangles:4,area:48,buildMs:1,dispose(){}};}});
  try{await h.view.ready;hold=true;await change(field(h,'fill'),.3);await entered.promise;assert.ok(reject);
   if(mode==='inactive')h.view.setActive(false);else h.view.stop();
   reject(Error('abandoned build'));await pause(20);assert.equal(h.root.querySelector('[data-mix-error]').textContent,'');assert.equal(h.current,null);
  }finally{h.view.stop();}
 }
});
await test('resume_refresh_failure_restores_cached_preview',async()=>{
 let fail=false,model=null;
 const h=harness({api:async path=>{if(fail)throw Error('Catalogue offline');if(path==='editor/plant-mixes')return {mixes:[seed]};if(path==='editor/plants')return {species:[]};return {models:[]};},
 createPreview:()=>({setModel:o=>model=o,setActive(){},captureThumbnail:()=> 'bed',dispose(){}})});
 try{await h.view.ready;assert.ok(model);h.view.setActive(false);assert.equal(model,null);fail=true;h.view.setActive(true);await pause(30);assert.ok(model,'cached mix preview restored after failed catalogue refresh');assert.match(h.root.querySelector('[data-mix-error]').textContent,/Catalogue offline/);}
 finally{h.view.stop();}
});
await test('superseded_catalogue_does_not_rebuild_preview',async()=>{
 let hold=false,releases=[],builds=0;
 const h=harness({api:async path=>{if(path==='editor/plant-mixes')return {mixes:[seed]};if(hold)await new Promise(r=>releases.push(r));return path==='editor/plants'?{species:[]}:{models:[]};},
 buildSample:async()=>{builds++;return {group:new THREE.Group(),plants:1,triangles:3,area:48,buildMs:1,dispose(){}};}});
 try{await h.view.ready;hold=true;document.dispatchEvent(new CustomEvent('chf-plant-species'));document.dispatchEvent(new CustomEvent('chf-plant-species'));
 const baseline=builds;releases.splice(0,2).forEach(r=>r());await pause(140);assert.equal(builds,baseline,'superseded refresh must not schedule a preview');
 hold=false;releases.splice(0).forEach(r=>r());await pause(140);assert.ok(builds>baseline,'current refresh rebuilds');}
 finally{releases.forEach(r=>r());h.view.stop();}
});
await test('archived_references_registered_and_catalogues_refreshed',async()=>{
 let h,updated=false;
 const archivedPlant={id:'plant-retired',name:'Retired shrub',archived:true,revision:1,base:'Bush 1',kind:'shrub',options:{}};
 const archivedModel={id:'import-retired',name:'Retired model',archived:true,kind:'plant',size:[2,2,2],model:'plant.glb'};
 h=harness({api:async(...args)=>{
  await pause(0);
  if(args[0]==='editor/plants')return {species:[archivedPlant,...(updated?[{...archivedPlant,id:'plant-new',name:'New shrub',archived:false}]:[])]};
  if(args[0]==='models')return {models:[archivedModel,...(updated?[{...archivedModel,id:'import-new',name:'New model',archived:false}]:[])]};
  return h.api(...args);
 }});
 h.records.get(seed.id).rows=[{...row(),plant:{species:archivedPlant.id}},{...row(),id:'r-87654321',plant:{asset:archivedModel.id}}];
 try{await h.view.ready;
 const options=()=>h.root.querySelectorAll('[data-mix-plant] option').map(e=>e.textContent);
 assert.ok(options().includes('Retired shrub (archived)'));assert.ok(options().includes('Retired model (archived)'));
 const {cachedModelRecord}=await import(file('static/twin/twin_library.js'));assert.equal(cachedModelRecord('import-retired',kit).name,'Retired model');
 updated=true;h.view.setActive(false);h.view.setActive(true);await pause(30);assert.ok(options().includes('New model'));assert.ok(options().includes('New shrub'));
 updated=false;document.dispatchEvent(new CustomEvent('chf-plant-species'));await pause(30);assert.ok(!options().includes('New shrub'));
 }finally{h.view.stop();}
});
await test('field_structure_and_truncation_notice',async()=>{
 const h=harness({buildSample:async()=>({group:new THREE.Group(),truncated:true,plants:1,triangles:4,area:48,buildMs:1,dispose(){}})});
 try{await h.view.ready;
 for(const f of [...table.mix_fields,...table.row_fields]){
  const el=field(h,f.path),wrapper=el.parentElement.parentElement;
  assert.equal(wrapper.dataset.mixPair,f.pair?'true':'false');
  if(f.bool)assert.equal(el.parentElement.childNodes[0],el,'checkbox precedes text');
 }
 assert.equal(h.root.querySelector('[data-mix-truncated]').hidden,false);
 }finally{h.view.stop();}
});
await test('real_species_swap_and_supersession_isolate_material_ownership',async()=>{
 const {setPlantSpecies}=await import(file('static/twin/plant_species.js'));
 setPlantSpecies(Object.fromEntries(['plant-a','plant-b'].map(id=>[id,{id,revision:1,base:'Bush 1',kind:'shrub',options:{}}])));
 const sampleFor=id=>({...clone(seed),rows:[{...row(),plant:{species:id}}]});
 const a=await buildMixSample(sampleFor('plant-a'),{kit});
 const original=new Map(a.group.userData.materials),owned=new Set(original.values());
 const textures=new Set([...owned].flatMap(m=>Object.values(m).filter(v=>v?.isTexture)));let textureDisposals=0;
 textures.forEach(t=>t.addEventListener('dispose',()=>textureDisposals++));assert.ok(textures.size);
 const b=await buildMixSample(sampleFor('plant-b'),{kit,previous:a});
 assert.notEqual(a.group.userData.materials,b.group.userData.materials);assert.deepEqual(a.group.userData.materials,original);
 const fresh=[...new Set(b.group.userData.materials.values())].filter(m=>!owned.has(m));let freed=0;
 fresh.forEach(m=>m.addEventListener('dispose',()=>freed++));assert.ok(fresh.length);
 b.dispose(owned);assert.equal(freed,fresh.length,'superseded build releases its own materials');assert.equal(textureDisposals,0);
 const c=await buildMixSample(sampleFor('plant-b'),{kit,previous:a});a.dispose(new Set(c.group.userData.materials.values()));
 assert.equal(textureDisposals,0,'species swap preserves EZ-Tree singleton textures');c.dispose();assert.equal(textureDisposals,0);
});
await test('inactive_or_stopped_pending_preview_is_disposed_and_resumed_edit_is_drawn',async()=>{
 let hold=false,release,entered=deferred();const freed=[],seen=[];
 const h=harness({buildSample:async(mix)=>{seen.push(mix.fill);if(hold){const pending=new Promise(r=>release=r);entered.resolve();await pending;}const group=new THREE.Group();group.userData.fill=mix.fill;return {group,area:48,plants:1,triangles:4,buildMs:1,dispose(){freed.push(mix.fill);}};}});
 await h.view.ready;hold=true;await change(field(h,'fill'),.3);await entered.promise;assert.ok(release);
 h.view.setActive(false);hold=false;release();await pause(10);assert.ok(freed.includes(.3),'inactive result disposed');assert.ok(freed.includes(seed.fill),'live sample disposed after pending build');
 h.view.setActive(true);await pause(20);assert.equal(h.current.userData.fill,.3,'resume redraws the latest draft');
 hold=true;release=null;entered=deferred();await change(field(h,'fill'),.4);await entered.promise;assert.ok(release);
 h.view.stop();hold=false;release();await pause(10);assert.ok(freed.includes(.4),'stopped result disposed');assert.equal(h.disposed,1);
});
await test('archived_deeplink_and_empty_catalogue_new_path',async()=>{
 const h=harness({initialMixId:'mix-old'});try{await h.view.ready;
 assert.equal(h.root.querySelector('[data-show-archived]').checked,true);assert.equal(h.root.querySelector('[data-mix="mix-old"]').getAttribute('aria-pressed'),'true');
 }finally{h.view.stop();}
 let empty;empty=harness({api:(...args)=>Promise.resolve().then(()=>args[0]==='editor/plant-mixes'&&(!args[1]||args[1]==='GET')?{mixes:[]}:empty.api(...args)),initialMixId:null});
 try{await empty.view.ready;assert.equal(action(empty,'new-mix').disabled,false);await click(action(empty,'new-mix'));await change(empty.root.querySelector('[data-new-mix-name]'),'First mix');await click(action(empty,'create-mix'));assert.equal(empty.records.get('mix-new').name,'First mix');}
 finally{empty.view.stop();}
});
await test('real_scatter_and_high_scene_on_both_sample_beds',async()=>{
 for(const shape of ['rectangle','kidney']){
  const sample=await buildMixSample(seed,{shape,seed:1,kit});
  try{assert.ok(sample.plants>0);assert.ok(sample.triangles>0);assert.ok(sample.area>0);assert.ok(sample.group.children.some(o=>o.userData.bedPlantsFor));
   console.log('MIX_SAMPLE '+JSON.stringify({shape,plants:sample.plants,triangles:sample.triangles,area:sample.area,buildMs:sample.buildMs}));
  }finally{sample.dispose();}
 }
});
await test('imported_sample_measures_completed_real_geometry',async()=>{
 const {rememberImport}=await import(file('static/twin/twin_library.js'));
 const asset='import-'+ 'd'.repeat(32),vertices=new Float32Array([-1,0,-1,1,0,-1,0,2,1]);
 rememberImport({id:asset,kind:'plant',model:'model.gltf',files:{'model.gltf':true,'mesh.bin':true},triangles:1,size:[2,2,2]});
 const doc={asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{attributes:{POSITION:0}}]}],buffers:[{uri:'mesh.bin',byteLength:36}],bufferViews:[{buffer:0,byteLength:36}],accessors:[{bufferView:0,componentType:5126,count:3,type:'VEC3',min:[-1,0,-1],max:[1,2,1]}]};
 const oldFetch=globalThis.fetch,oldLocation=window.location;window.location={href:'http://house.test/house/library'};
 globalThis.ProgressEvent=class{constructor(type,values){this.type=type;Object.assign(this,values);}};
 globalThis.fetch=async request=>{const url=typeof request==='string'?request:request.url;await pause(10);return new Response(url.includes('mesh.bin')?Buffer.from(vertices.buffer):JSON.stringify(doc));};
 try{const sample=await buildMixSample({...clone(seed),rows:[{...row(),plant:{asset}}]},{kit});try{assert.ok(sample.plants>0);assert.equal(sample.triangles,sample.plants,'one real triangle for every imported placement');}finally{sample.dispose();}}
 finally{globalThis.fetch=oldFetch;window.location=oldLocation;}
});
await test('page_mix_deeplink_tab_flush_pagehide_and_failed_switch',async()=>{
 const h=harness();await h.view.ready;h.view.stop();location.search='?mix='+seed.id;window.twinKit=kit;
 const root=new Element();document.body.append(root);const page=mountLibraryPage(root,{api:h.api});
 try{await page.ready;assert.equal(root.querySelector('[data-library-tab="mixes"]').getAttribute('aria-selected'),'true');
 assert.equal(root.querySelector('[data-mix="mix-demo"]').getAttribute('aria-pressed'),'true');
 await change(field({root},'fill'),.4);await click(root.querySelector('[data-library-tab="materials"]'));assert.equal(h.records.get(seed.id).fill,.4);
 await click(root.querySelector('[data-library-tab="mixes"]'));await change(field({root},'fill'),.6);window.dispatchEvent(new Event('pagehide'));await pause(10);assert.equal(h.records.get(seed.id).fill,.6);
 h.fail=true;await change(field({root},'fill'),.7);await click(root.querySelector('[data-library-tab="materials"]'));assert.equal(root.querySelector('[data-library-tab="mixes"]').getAttribute('aria-selected'),'true');assert.equal(+field({root},'fill').value,.7);
 }finally{page.stop();location.search='';root.remove();}
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=300)
    print(output)
    sys.exit(code if code is not None else 1)
