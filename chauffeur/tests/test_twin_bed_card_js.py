"""Run bed card controls, scatter conversion and local mirrors under Node."""
import json
import sys
from test_twin_tree_once_js import PREFIX, ROOT
from twin_editor_dom import run_node

DRIVER = PREFIX + r"""
const {drawBedPlants,drawBedPlantCard,handleBedPlantKey,rememberBedPlantNote,libraryMixHref}=await import(file('static/twin/editor/bed_card.js'));
const {drawObjectShelf}=await import(file('static/twin/editor/object_shelf.js'));
const {transformShape,shapeCentre}=await import(file('static/twin/editor/site_shapes.js'));
const {editableBedPlants,editableBedPlant}=await import(file('static/twin/editor/bed_plant_entries.js'));
const {bedPlantRefId,bedPlantRecords}=await import(file('static/twin/bed_plants.js'));
const {transformCaps,transformOperation}=await import(file('static/twin/editor/transform_caps.js'));
const {setPlantMixes}=await import(file('static/twin/plant_mixes.js'));
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {scatterBed}=await import(file('static/twin/bed_scatter.js'));
const table=JSON.parse(readFileSync(new URL(file('static/twin/plant_mix_fields.json')),'utf8'));
const row={id:'r-demo',plant:{preset:'Bush 1'},...Object.fromEntries(table.row_fields.map(f=>[f.path,structuredClone(f.default)]))};
const mix={id:'mix-demo',name:'Border',fill:1,inset_ft:0,rows:[row]};
const archived={...mix,id:'mix-old',name:'Old border',archived:true};
setPlantMixes([mix,archived]);
const bedTick=()=>new Promise(r=>setTimeout(r,0));
const metrics=async()=>({size:[2,4,2],centre:[0,0,0],triangles:20000,draws:2,materials:['branches','leaves']});
const analyse=(plan,bed,mixes)=>editableBedPlants(plan,bed,mixes,{},metrics);
function card(plants={mix:mix.id,seed:1},editable=true,polygon=[[0,0],[10,0],[10,10],[0,10]],planting=[]){
 const bed={id:'bed',polygon,...(plants?{plants}: {})},plan={buildings:[],site:{beds:[bed],planting}},host=new Element(),ops=[],errors=[];
 let pending=Promise.resolve(),confirmed=true,confirmArgs;
 window.promptConfirm=async(...args)=>{confirmArgs=args;return confirmed;};
 drawBedPlants(host,{getPlan:()=>plan,getRecord:()=>({kind:'beds',piece:bed}),getKit:()=>({}),canEdit:()=>editable,queue:fn=>pending=pending.then(fn),op:async o=>{ops.push(o);},report:e=>errors.push(e),onSaved(){},analyse});
 return {host,ops,errors,plan,bed,get confirmArgs(){return confirmArgs;},set confirm(v){confirmed=v;},async settle(){await pending;await bedTick();},field:text=>host.querySelector(`[aria-label="${text}"]`),button:text=>host.querySelectorAll('button').find(n=>n.textContent===text)};
}
await test('picker_archived_link_none_and_ingress',async()=>{
 window.chfBase='/api/hassio_ingress/invented/';const h=card({mix:archived.id,seed:3});await h.settle();
 assert.deepEqual(h.field('Mix').children.map(o=>[o.value,o.textContent]),[['','None'],[mix.id,'Border'],[archived.id,'Old border (archived)']]);
 assert.equal(h.host.querySelector('a').href,'/api/hassio_ingress/invented/house/library?mix=mix-old');
 assert.match(libraryMixHref('mix-a&x'),/mix-a%26x$/);
 const n=card(null);assert.deepEqual(n.field('Mix').children.map(o=>o.textContent),['None','Border']);assert.equal(n.field('Seed').disabled,true);assert.equal(n.host.querySelector('a'),null);
 n.field('Mix').value=mix.id;await fire(n.field('Mix'),'change');await n.settle();assert.deepEqual(n.ops[0],{op:'set_bed_plants',list:'beds',id:'bed',plants:{mix:mix.id}});
});
await test('seed_shuffle_readout_and_truncated_note',async()=>{
 const h=card(),cost=h.host.querySelector('[data-bed-plant-cost]'),warning=cost.parentElement.children[cost.parentElement.children.indexOf(cost)+1];
 assert.equal(warning.hidden,true);assert.match(warning.textContent,/150,000 triangles/);
 await h.settle();const result=await analyse(h.plan,h.bed,{[mix.id]:mix});assert.equal(warning.hidden,result.triangles<=150000);
 assert.match(h.host.querySelector('[data-bed-plant-cost]').textContent,new RegExp(result.count+' plants'));
 assert.match(h.host.querySelector('[data-bed-plant-cost]').textContent,/triangles on High/);
 h.field('Seed').value='17';await fire(h.field('Seed'),'change');await h.settle();assert.equal(h.ops.at(-1).plants.seed,17);
 await click(h.button('Shuffle'));await h.settle();assert.equal(h.ops.at(-1).op,'shuffle_bed_plants');assert.notEqual(h.ops.at(-1).seed,h.bed.plants.seed);assert.equal(applyLocal(h.plan,h.ops.at(-1)).plan.site.beds[0].plants.seed,h.ops.at(-1).seed);
 h.field('Seed').value='-1';await fire(h.field('Seed'),'change');await h.settle();assert.equal(h.ops.length,2);assert.equal(h.errors.length,1);
 const huge=card(undefined,true,[[0,0],[1000,0],[1000,1000],[0,1000]]);await huge.settle();assert.match(huge.host.querySelector('[data-bed-plant-truncated]').textContent,/4,000 candidates/);
});
await test('confirm_conversion_scatter_payload_cancel_and_readonly',async()=>{
 const plants={mix:mix.id,seed:7,holes:[[2,2,2]],pins:[{row:row.id,at:[5,5],size:[2,2,3],rotation:33,seed:4}]};
 const h=card(plants);await h.settle();const expected=await analyse(h.plan,h.bed,{[mix.id]:mix});
 assert.equal(expected.count,scatterBed(h.bed,mix).plants.length);
 h.confirm=false;await click(h.button('Make editable plants'));await h.settle();assert.equal(h.ops.length,0);
 h.confirm=true;await click(h.button('Make editable plants'));await h.settle();
 assert.match(h.confirmArgs[1],new RegExp(expected.count+' plants will be created'));assert.match(h.confirmArgs[1],/bed stops filling itself/);
 const operation=h.ops[0];assert.equal(operation.op,'make_bed_plants_editable');assert.deepEqual(operation.entries.map(({id,...entry})=>entry),expected.entries);
 const local=applyLocal(h.plan,operation);assert.ok(local);assert.equal(local.plan.site.planting.length,expected.count);assert.equal(local.plan.site.beds[0].plants,undefined);assert.ok(h.bed.plants);
 const set=applyLocal(h.plan,{op:'set_bed_plants',id:'bed',plants:{seed:8}});assert.equal(set.plan.site.beds[0].plants.seed,8);assert.deepEqual(set.plan.site.beds[0].plants.holes,plants.holes);
 const none=applyLocal(h.plan,{op:'set_bed_plants',id:'bed',plants:{mix:null}});assert.equal(none.plan.site.beds[0].plants,undefined);
 const ro=card(plants,false);await click(ro.button('Make editable plants'));await click(ro.button('Shuffle'));await ro.settle();assert.equal(ro.ops.length,0);
});
await test('conversion_keeps_size_variant_rotation_and_bed_top',async()=>{
 const h=card();const result=await analyse(h.plan,h.bed,{[mix.id]:mix}),scatter=scatterBed(h.bed,mix).plants;
 result.entries.forEach((p,i)=>{assert.equal(p.height,scatter[i].size[2]);assert.deepEqual(p.at,scatter[i].at);assert.equal(p.seed,1000+scatter[i].seed%3);assert.equal(p.elevation,.12);assert.ok(Math.abs(p.scale_axes[0]*(p.height/4)*2-scatter[i].size[0])<1e-10);});
});
await test('conversion_over_1000_is_enabled_and_costs_shown',async()=>{
 const h=card(undefined,true,[[0,0],[100,0],[100,100],[0,100]],Array.from({length:1000},(_,i)=>({id:'p-'+i,at:[1000+i,1000]})));await h.settle();
 assert.equal(h.button('Make editable plants').disabled,false);
 const result=await analyse(h.plan,h.bed,{[mix.id]:mix});assert.ok(result.count>1000);
 await click(h.button('Make editable plants'));await h.settle();assert.equal(h.ops.length,1);
 const number=n=>Math.round(n).toLocaleString();
 assert.ok(h.confirmArgs[1].includes(`As a bed: ${number(result.count)} plants \u00b7 ${number(result.triangles)} triangles \u00b7 2 draws`));
 assert.ok(h.confirmArgs[1].includes(`As editable plants: ${number(result.count)} plants \u00b7 ${number(result.triangles)} triangles \u00b7 ${number(result.count*2)} draws`));
 const local=applyLocal(h.plan,h.ops[0]);assert.equal(local.plan.site.planting.length,1000+result.count);
});
await test('local_conversion_over_1000_keeps_existing_hand_plants',()=>{
 const h=card(),existing={id:'hand-plant',preset:'Bush 1',at:[1000,1000]};h.plan.site.planting=[existing];
 const before=structuredClone(h.plan),entry={asset:'Bush 1',at:[3,4],height:2,seed:1};
 const local=applyLocal(h.plan,{op:'make_bed_plants_editable',id:'bed',entries:Array.from({length:1001},(_,i)=>({...entry,id:'converted-'+i}))});
 assert.ok(local);assert.equal(local.plan.site.planting.length,1002);assert.deepEqual(local.plan.site.planting[0],existing);
 assert.equal(local.plan.site.beds[0].plants,undefined);assert.deepEqual(h.plan,before);
});
await test('bed_fill_manual_control_uses_same_op_as_guard',async()=>{
 const h=card();h.field('Fill (%)').value='35';await fire(h.field('Fill (%)'),'change');await h.settle();
 assert.deepEqual(h.ops[0],{op:'set_bed_plants',list:'beds',id:'bed',plants:{fill:.35}});
 assert.equal(applyLocal(h.plan,h.ops[0]).plan.site.beds[0].plants.fill,.35);
});
await test('fill_reset_mix_change_and_local_validation',async()=>{
 const h=card({mix:mix.id,seed:7,fill:.4,holes:[[1,1,1]]});await h.settle();
 assert.match(h.host.textContent,/Fill \(%\) · 40% · this bed/);
 assert.equal(h.host.querySelector('[data-bed-plant-cost]').tagName,'P','cost readout is its own <p> block');
 assert.equal(h.host.querySelector('a').parentElement.tagName,'P','Edit mix sits on its own line');
 await click(h.button('Use mix fill'));await h.settle();
 assert.deepEqual(h.ops[0].plants,{fill:null});
 const reset=applyLocal(h.plan,h.ops[0]);assert.equal(reset.plan.site.beds[0].plants.fill,undefined);
 h.field('Mix').value=archived.id;await fire(h.field('Mix'),'change');await h.settle();
 const changed=applyLocal(h.plan,h.ops.at(-1));
 assert.equal(changed.plan.site.beds[0].plants.fill,undefined);assert.deepEqual(changed.plan.site.beds[0].plants.holes,[[1,1,1]]);
 assert.match(card(changed.plan.site.beds[0].plants).host.textContent,/Fill \(%\) · 100% from mix/);
 const normal=card();assert.match(normal.host.textContent,/Fill \(%\) · 100% from mix/);assert.equal(normal.button('Use mix fill'),undefined);
 for(const fill of [0,1.1,NaN,Infinity,true,'0.5'])assert.equal(applyLocal(h.plan,{op:'set_bed_plants',id:'bed',plants:{fill}}),null);
 assert.equal(applyLocal(card(null).plan,{op:'set_bed_plants',id:'bed',plants:{fill:.4}}),null);
});
await test('off_centre_conversion_keeps_world_height_on_a_slope',async()=>{
 const {groundAt}=await import(file('static/twin/twin_ground.js'));
 const h=card({mix:mix.id,seed:1,holes:[[0,0,20]],pins:[{row:row.id,at:[5,5],size:[2,3,4],rotation:31,seed:9}]});
 h.plan.site.grade_marks=[{id:'slope',kind:'line',points:[[-10,0],[20,0]],heights:[0,6],blends:[50,50]}];
 const metric={size:[2,4,2],centre:[1,0,.5],triangles:1};
 const converted=await editableBedPlants(h.plan,h.bed,{[mix.id]:mix},{},async()=>metric);
 const p=converted.entries[0],original=scatterBed(h.bed,mix).plants[0];
 assert.ok(Math.abs(groundAt(h.plan,...original.at)-groundAt(h.plan,...p.at))>1e-4);
 assert.ok(Math.abs(groundAt(h.plan,...p.at)+p.elevation-(groundAt(h.plan,...original.at)+.12))<1e-10);
});
await test('built_high_variants_need_no_new_generations_for_cost',async()=>{
 const EZ=await import('@dgreenheck/ez-tree'),{setPlantSpecies}=await import(file('static/twin/plant_species.js'));
 const {buildYard}=await import(file('static/twin/twin_yard.js'));
 const THREE=await import('three');THREE.TextureLoader.prototype.load=function(url,done){const t=new THREE.Texture({width:16,height:16});queueMicrotask(()=>done?.(t));return t;};
 const species={id:'plant-cost-cache',revision:17,base:'Bush 2',kind:'shrub',options:{}};setPlantSpecies({[species.id]:species});
 const m={...mix,rows:[{...row,plant:{species:species.id}}]},bed={id:'cost-bed',polygon:[[0,0],[10,0],[10,10],[0,10]],plants:{mix:mix.id,seed:77}},plan={buildings:[],site:{beds:[bed]}};
 setPlantMixes([m]);const yard=(await buildYard(plan,{materials:{}},'high',{viewing:false})).group;
 const original=EZ.Tree.prototype.generate;let calls=0;EZ.Tree.prototype.generate=function(...args){calls++;return original.apply(this,args);};
 try{const result=await editableBedPlants(plan,bed,{[m.id]:m});assert.ok(result.count>0);assert.ok(result.triangles>0);assert.equal(calls,0);}
 finally{EZ.Tree.prototype.generate=original;yard.userData.releasePlants();setPlantSpecies({});setPlantMixes([mix,archived]);}
});
await test('failed_model_measurement_rejects_promptly_and_card_reports_failure',async()=>{
 const {rememberImport}=await import(file('static/twin/twin_library.js'));
 const asset='import-'+ 'f'.repeat(32);rememberImport({id:asset,kind:'plant',model:'model.gltf',files:{'model.gltf':true}});
 const m={...mix,rows:[{...row,plant:{asset}}]},bed={id:'failed-bed',polygon:[[0,0],[10,0],[10,10],[0,10]],plants:{mix:mix.id,seed:1}},plan={buildings:[],site:{beds:[bed]}};
 const oldFetch=globalThis.fetch,oldLocation=window.location;window.location={href:'http://house.test/house/editor'};globalThis.fetch=async()=>{throw Error('invented missing model');};
 let timer;
 try{await assert.rejects(Promise.race([editableBedPlants(plan,bed,{[m.id]:m}),new Promise((_,reject)=>timer=setTimeout(()=>reject(Error('measurement waited for timeout')),1000))]),/plant model could not load/);}
 finally{clearTimeout(timer);globalThis.fetch=oldFetch;window.location=oldLocation;}
 setPlantMixes([m]);const host=new Element(),errors=[];
 drawBedPlants(host,{getPlan:()=>plan,getRecord:()=>({piece:bed}),getKit:()=>({}),canEdit:()=>true,queue:fn=>fn(),op:async()=>{},report:e=>errors.push(e)});
 await bedTick();assert.match(host.querySelector('[data-bed-plant-cost]').textContent,/High triangles unavailable/);assert.equal(errors.length,1);setPlantMixes([mix,archived]);
});
await test('unknown_import_measurement_fails_at_once_and_card_reports_unavailable',async()=>{
 const {forgetImport}=await import(file('static/twin/twin_library.js'));
 const asset='import-'+ '9'.repeat(32);forgetImport(asset);
 const m={...mix,rows:[{...row,plant:{asset}}]},bed={id:'unknown-bed',polygon:[[0,0],[10,0],[10,10],[0,10]],plants:{mix:mix.id,seed:1}},plan={buildings:[],site:{beds:[bed]}};
 const oldFetch=globalThis.fetch;const requests=[];
 globalThis.fetch=async request=>{const url=typeof request==='string'?request:request.url;requests.push(url);return new Response(JSON.stringify(url.endsWith('/imports')?[]:{}));};
 // Bound the real 30 s watchdog so a broken path fails without leaving a long timer.
 const oldTimeout=globalThis.setTimeout;let watchdogFired=false;
 globalThis.setTimeout=(fn,ms,...args)=>oldTimeout(ms===30000?()=>{watchdogFired=true;fn(...args);}:fn,ms===30000?100:ms,...args);
 setPlantMixes([m]);
 try{
  await assert.rejects(editableBedPlants(plan,bed,{[m.id]:m}),/plant model could not load/);
  assert.equal(watchdogFired,false,'missing metadata reports failure before measurement watchdog');
  const host=new Element(),errors=[];
  drawBedPlants(host,{getPlan:()=>plan,getRecord:()=>({piece:bed}),getKit:()=>({}),canEdit:()=>true,queue:fn=>fn(),op:async()=>{},report:e=>errors.push(e)});
  for(let i=0;i<10&&!errors.length;i++)await bedTick();
  assert.match(host.querySelector('[data-bed-plant-cost]').textContent,/High triangles unavailable/);assert.equal(errors.length,1);assert.equal(watchdogFired,false);
  assert.ok(requests.some(url=>url.endsWith('/imports')),'unknown id reads the import catalogue');
 }finally{globalThis.fetch=oldFetch;globalThis.setTimeout=oldTimeout;setPlantMixes([mix,archived]);}
});
await test('real_high_conversion_keeps_world_geometry_and_cost',async()=>{
 const THREE=await import('three');
 THREE.TextureLoader.prototype.load=function(url,done){const t=new THREE.Texture({width:16,height:16});queueMicrotask(()=>done?.(t));return t;};
 const {buildYard}=await import(file('static/twin/twin_yard.js'));
 const h=card({mix:mix.id,seed:1,pins:[{row:row.id,at:[5,5],size:[2,3,4],rotation:71,seed:9}]});
 const plan={buildings:[],site:{beds:[{...h.bed,elevation:2,plants:{...h.bed.plants,holes:[[0,0,20]]}}]}};
 const result=await editableBedPlants(plan,plan.site.beds[0],{[mix.id]:mix},{materials:{}});
 assert.equal(result.count,1,'hole leaves only the pin');
 const before=(await buildYard(plan,{materials:{}},'high',{viewing:false})).group;
 const afterPlan={buildings:[],site:{planting:result.entries.map((e,i)=>({...e,preset:e.asset,id:'converted-'+i}))}};
 const after=(await buildYard(afterPlan,{materials:{}},'high',{viewing:false})).group;
 const box=o=>{o.updateMatrixWorld(true);return new THREE.Box3().setFromObject(o,true);};
 const bedGroup=before.children.find(o=>o.userData.bedPlantsFor==='bed');
 const beforeBox=box(bedGroup.levels[0].object),afterBox=box(after.children.find(o=>o.userData.yardPart==='plants'));
 for(const key of ['min','max'])for(const axis of ['x','y','z'])assert.ok(Math.abs(beforeBox[key][axis]-afterBox[key][axis])<1e-4,key+axis+': '+beforeBox[key][axis]+' vs '+afterBox[key][axis]);
 let triangles=0;bedGroup.levels[0].object.traverse(o=>{if(o.isMesh)triangles+=(o.geometry.index?.count||o.geometry.attributes.position.count)/3;});assert.equal(result.triangles,triangles);
 const draws=root=>{let n=0;root.traverse(o=>{if(o.isMesh)n+=Array.isArray(o.material)?o.geometry.groups.length:1;});return n;};
 assert.equal(result.bedDraws,draws(bedGroup.levels[0].object));
 assert.equal(result.draws,draws(after.children.find(o=>o.userData.kind==='planting')));
 before.userData.releasePlants();after.userData.releasePlants();
});
await test('real_import_conversion_keeps_world_size_and_count',async()=>{
 const THREE=await import('three'),{rememberImport}=await import(file('static/twin/twin_library.js')),{buildYard}=await import(file('static/twin/twin_yard.js'));
 const asset='import-'+ 'e'.repeat(32),vertices=new Float32Array([-1,0,-1,1,0,-1,0,2,1]);
 rememberImport({id:asset,kind:'plant',model:'model.gltf',files:{'model.gltf':true,'mesh.bin':true},triangles:1,size:[2,2,2]});
 const doc={asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{attributes:{POSITION:0}}]}],buffers:[{uri:'mesh.bin',byteLength:36}],bufferViews:[{buffer:0,byteLength:36}],accessors:[{bufferView:0,componentType:5126,count:3,type:'VEC3',min:[-1,0,-1],max:[1,2,1]}]};
 const oldFetch=globalThis.fetch,oldLocation=window.location;window.location={href:'http://house.test/house/editor'};
 globalThis.ProgressEvent=class{constructor(type,values){this.type=type;Object.assign(this,values);}};
 globalThis.fetch=async request=>{const url=typeof request==='string'?request:request.url;return new Response(url.includes('mesh.bin')?Buffer.from(vertices.buffer):JSON.stringify(doc));};
 const imported={...mix,rows:[{...row,plant:{asset}}]};setPlantMixes([imported]);
 try{
 const bed={id:'import-bed',polygon:[[0,0],[10,0],[10,10],[0,10]],elevation:3,plants:{mix:mix.id,seed:1,holes:[[0,0,20]],pins:[{row:row.id,at:[5,5],size:[3,4,5],rotation:37,seed:5}]}};
 const plan={buildings:[],site:{beds:[bed]}},result=await editableBedPlants(plan,bed,{[mix.id]:imported},{materials:{}});
 assert.equal(result.count,1);assert.equal(result.triangles,1);
 const before=(await buildYard(plan,{materials:{}},'high',{viewing:false})).group;
 const after=(await buildYard({buildings:[],site:{planting:result.entries.map(e=>({...e,id:'converted-import'}))}},{materials:{}},'high',{viewing:false})).group;
 const box=o=>{o.updateMatrixWorld(true);return new THREE.Box3().setFromObject(o,true);};
 const a=box(before.children.find(o=>o.userData.bedPlantsFor===bed.id)),b=box(after);
 for(const key of ['min','max'])for(const axis of ['x','y','z'])assert.ok(Math.abs(a[key][axis]-b[key][axis])<1e-4,key+axis+': '+a[key][axis]+' vs '+b[key][axis]);
 }finally{globalThis.fetch=oldFetch;window.location=oldLocation;setPlantMixes([mix,archived]);}
});
await test('restore_removed_plants_count_and_reshape_and_dropped_row_notes',async()=>{
 const hNone=card({mix:mix.id,seed:1});await hNone.settle();
 assert.equal(hNone.host.querySelector('[data-bed-plant-restore]'),null,'no restore button without holes');
 const hOne=card({mix:mix.id,seed:1,holes:[[1,1,1]]});await hOne.settle();
 assert.equal(hOne.host.querySelector('[data-bed-plant-restore]').textContent,'Restore 1 removed');
 const hCoveredOnly=card({mix:mix.id,seed:1,holes:[[4,4,1]]},true,[[0,0],[10,0],[10,10],[0,10]],[{id:'hand-1',preset:'Bush 1',at:[4,4],height:4,scale:1}]);await hCoveredOnly.settle();
 assert.equal(hCoveredOnly.host.querySelector('[data-bed-plant-restore]'),null,'holes all covered by hand plant leave nothing to restore');
 const hMixed=card({mix:mix.id,seed:1,holes:[[4,4,1],[8,8,1]]},true,[[0,0],[10,0],[10,10],[0,10]],[{id:'hand-1',preset:'Bush 1',at:[4,4],height:4,scale:1}]);await hMixed.settle();
 assert.equal(hMixed.host.querySelector('[data-bed-plant-restore]').textContent,'Restore 1 removed','covered hole is excluded from Restore count');
 await click(hMixed.host.querySelector('[data-bed-plant-restore]'));await hMixed.settle();
 assert.deepEqual(hMixed.ops.at(-1),{op:'set_bed_plants',list:'beds',id:hMixed.bed.id,plants:{holes:[[4,4,1]]}},'Restore keeps the hole under the hand plant');
 const hFixtureCovered=card({mix:mix.id,seed:1,holes:[[5,5,1]]});
 hFixtureCovered.plan.light_fixtures={'light.path':[{id:'lf-1',ref:'ground',at:[5,5,0]}]};
 const hostFix=new Element();
 drawBedPlants(hostFix,{getPlan:()=>hFixtureCovered.plan,getRecord:()=>({kind:'beds',piece:hFixtureCovered.bed}),getKit:()=>({}),canEdit:()=>true,queue:fn=>fn(),op:async()=>{},report(){},onSaved(){},analyse});
 assert.equal(hostFix.querySelector('[data-bed-plant-restore]'),null,'ground fixture circle excludes hole from Restore count');
 const h=card({mix:mix.id,seed:1,holes:[[1,1,1],[3,3,1],[5,5,1]],pins:[{row:'r-gone',at:[4,4],size:[2,2,2],rotation:0,seed:1}]});
 rememberBedPlantNote('bed','Dropped 2 removed or moved plants that were outside the new outline.');
 const host2=new Element(),ops2=[],errors2=[];let pending2=Promise.resolve();
 drawBedPlants(host2,{getPlan:()=>h.plan,getRecord:()=>({kind:'beds',piece:h.bed}),getKit:()=>({}),canEdit:()=>true,queue:fn=>pending2=pending2.then(fn),op:async o=>{ops2.push(o);},report:e=>errors2.push(e),onSaved(){},analyse});
 await pending2;await bedTick();
 assert.equal(host2.querySelector('[data-bed-plant-removed]'),null,'count is folded into the Restore button label');
 const shuffleBtn=host2.querySelectorAll('button').find(n=>n.textContent==='Shuffle');
 const restoreBtn=host2.querySelector('[data-bed-plant-restore]');
 assert.equal(restoreBtn.textContent,'Restore 3 removed');
 assert.equal(shuffleBtn.parentElement,restoreBtn.parentElement,'Shuffle and Restore share one card row');
 assert.match(shuffleBtn.parentElement.className,/editor-card-row/);
 assert.equal(host2.querySelector('[data-bed-plant-cost]').tagName,'P');
 assert.match(host2.querySelector('[data-bed-plant-note]').textContent,/Dropped 2 removed or moved plants that were outside the new outline\./);
 assert.match(host2.querySelector('[data-bed-plant-dropped-pins]').textContent,/Dropped 1 moved plant/);
 await click(restoreBtn);
 await pending2;await bedTick();
 assert.deepEqual(ops2[0],{op:'set_bed_plants',list:'beds',id:'bed',plants:{holes:[]}});
 rememberBedPlantNote('bed','');
});
await test('bed_plant_card_buttons_keys_gizmo_caps_and_local_ops',async()=>{
 const bed={id:'bed',name:'Front border',polygon:[[0,0],[10,0],[10,10],[0,10]],plants:{mix:mix.id,seed:7}};
 const plan={buildings:[],site:{beds:[bed],planting:[]}};
 const placed=scatterBed(bed,mix).plants;
 const target=placed.find(p=>p.at[0]>=2&&p.at[0]<=8&&p.at[1]>=2&&p.at[1]<=8);
 assert.ok(target,'have an interior generated plant');
 const ref={kind:'bed_plant',bedId:bed.id,key:target.key,pieceId:bedPlantRefId(bed.id,target.key)};
 const host=new Element(),ops=[],errors=[],selected=[],tools=[];
 let pending=Promise.resolve();
 drawBedPlantCard(host,{
  getPlan:()=>plan,getRef:()=>ref,getKit:()=>({}),canEdit:()=>true,
  queue:fn=>pending=pending.then(fn),op:async o=>{ops.push(o);},report:e=>errors.push(e),
  select:r=>selected.push(r),setTool:t=>tools.push(t),
  analyseOne:(p,b,k,m)=>editableBedPlant(p,b,k,m,{},metrics),
 });
 assert.equal(host.querySelector('[data-bed-plant-summary]').textContent,'Bush 1 in Front border, from Border');
 assert.match(host.querySelector('[data-bed-plant-details]').textContent,/Row 1/);
 const btn=text=>host.querySelectorAll('button').find(n=>n.textContent===text);
 await click(btn('Move'));assert.deepEqual(tools,['move']);
 await click(btn('Select bed'));assert.deepEqual(selected.at(-1),{kind:'beds',pieceId:'bed'});
 await click(btn('Remove'));await pending;await bedTick();
 assert.equal(ops[0].op,'set_bed_plants');
 assert.equal(ops[0].plants.holes.length,1);
 assert.deepEqual(ops[0].plants.holes[0].slice(0,2),target.at);
 assert.deepEqual(selected.at(-1),{kind:'beds',pieceId:'bed'});
 await click(btn('Make editable'));await pending;await bedTick();
 const makeOp=ops[1];
 assert.equal(makeOp.op,'make_bed_plant_editable');
 assert.equal(makeOp.id,'bed');
 assert.ok(makeOp.entry.id.startsWith('planting-'));
 assert.deepEqual(makeOp.hole.slice(0,2),target.at);
 const localMake=applyLocal(plan,makeOp);
 assert.equal(localMake.plan.site.planting.length,1);
 assert.equal(localMake.plan.site.planting[0].id,makeOp.entry.id);
 assert.equal(localMake.plan.site.beds[0].plants.holes.length,1);
 assert.deepEqual(selected.at(-1),{kind:'planting',pieceId:makeOp.entry.id});
 const roHost=new Element();
 drawBedPlantCard(roHost,{getPlan:()=>plan,getRef:()=>ref,getKit:()=>({}),canEdit:()=>false,queue:fn=>fn(),op:async()=>{},report(){},select(){},setTool(){}});
 const roBtn=text=>roHost.querySelectorAll('button').find(n=>n.textContent===text);
 assert.equal(roBtn('Remove').disabled,true);assert.equal(roBtn('Move').disabled,true);assert.equal(roBtn('Make editable').disabled,true);
 assert.equal(roBtn('Select bed').disabled,false);
 let curPlan=structuredClone(plan),curRef=ref,keyErrors=[],keySelected=[];
 let keyPending=Promise.resolve();
 const fireKey=key=>{
  let prevented=false;
  const handled=handleBedPlantKey({key,preventDefault(){prevented=true;}},{
   getPlan:()=>curPlan,getRef:()=>curRef,canEdit:()=>true,queue:fn=>keyPending=keyPending.then(fn),
   op:async o=>{curPlan=applyLocal(curPlan,o).plan;ops.push(o);},
   report:e=>keyErrors.push(e),select:r=>{keySelected.push(r);if(r?.kind==='bed_plant')curRef=r;},
  });
  assert.equal(handled,true);assert.equal(prevented,true);
 };
 fireKey('ArrowRight');await keyPending;await bedTick();
 assert.equal(curPlan.site.beds[0].plants.holes?.length||0,0,'first nudge writes no hole');
 assert.equal(curPlan.site.beds[0].plants.pins.length,1,'first nudge creates pin');
 assert.deepEqual(curPlan.site.beds[0].plants.pins[0].at,[target.at[0]+1,target.at[1]]);
 assert.deepEqual(curPlan.site.beds[0].plants.pins[0].from.slice(0,2),target.at,'pin owns its original spot');
 assert.equal(curRef.key,'pin:0','selection transitions to pin:0');
 fireKey('ArrowUp');await keyPending;await bedTick();
 assert.equal(curPlan.site.beds[0].plants.pins.length,1);
 assert.equal(curPlan.site.beds[0].plants.holes?.length||0,0,'re-move writes no hole');
 assert.deepEqual(curPlan.site.beds[0].plants.pins[0].at,[target.at[0]+1,target.at[1]+1]);
 assert.deepEqual(curPlan.site.beds[0].plants.pins[0].from.slice(0,2),target.at,'re-move preserves from');
 fireKey('Delete');await keyPending;await bedTick();
 assert.equal(curPlan.site.beds[0].plants.pins.length,0);
 assert.equal(curPlan.site.beds[0].plants.holes.length,1,'deleting moved pin turns its from into a hole');
 assert.deepEqual(curPlan.site.beds[0].plants.holes[0].slice(0,2),target.at);
 assert.deepEqual(keySelected.at(-1),{kind:'beds',pieceId:'bed'});
 const caps=transformCaps(plan,ref);
 assert.deepEqual(caps.move,{x:true,y:true,z:false});
 assert.deepEqual(caps.rotate,{x:false,y:false,z:false});
 const insideOp=transformOperation(plan,ref,{move:[0.5,0.5,0]});
 assert.equal(insideOp.op,'set_bed_plants');
 assert.throws(()=>transformOperation(plan,ref,{move:[100,0,0]}),/inside its bed/);
 const carryPlan={buildings:[],site:{beds:[{id:'bed',polygon:[[0,0],[10,0],[10,10],[0,10]],plants:{mix:mix.id,seed:1,holes:[[2,2,1],[8,8,1]],pins:[{row:row.id,at:[3,3],size:[2,2,2],rotation:0,seed:1,from:[7,7,1.25]},{row:row.id,at:[9,9],size:[2,2,2],rotation:0,seed:2,from:[1,1,1.25]}]}}]}};
 const reshaped=applyLocal(carryPlan,{op:'update_site_shape',list:'beds',id:'bed',polygon:[[0,0],[5,0],[5,5],[0,5]]});
 assert.equal(reshaped.plan.site.beds[0].plants.holes.length,1);
 assert.equal(reshaped.plan.site.beds[0].plants.pins.length,1);
 assert.deepEqual(reshaped.plan.site.beds[0].plants.pins[0].from,[7,7,1.25],'kept pin retains its from even when from is outside shrunk outline');
 assert.equal(reshaped.bed_note,'Dropped 2 removed or moved plants that were outside the new outline.');
 const movedLocal=applyLocal(carryPlan,{op:'move_site_item',list:'beds',id:'bed',by:[5,-2]});
 assert.deepEqual(movedLocal.plan.site.beds[0].plants.holes,[[7,0,1],[13,6,1]]);
 assert.deepEqual(movedLocal.plan.site.beds[0].plants.pins.map(p=>p.at),[[8,1],[14,7]]);
 assert.deepEqual(movedLocal.plan.site.beds[0].plants.pins.map(p=>p.from),[[12,5,1.25],[6,-1,1.25]],'local move_site_item translates pin.from');
 assert.equal(errors.length,0);assert.equal(keyErrors.length,0);
});
await test('move_far_then_restore_has_no_duplicate_and_remove_of_moved_pin_is_restorable',async()=>{
 const bed={id:'bed',name:'Wide bed',polygon:[[0,0],[20,0],[20,12],[0,12]],plants:{mix:mix.id,seed:7}};
 let plan={buildings:[],site:{beds:[bed],planting:[]}};
 const before=bedPlantRecords(plan,{[mix.id]:mix})[0].plants;
 const target=before.find(p=>p.at[0]<=7&&p.at[1]>=2&&p.at[1]<=10);
 assert.ok(target,'found target plant on left side');
 const ref={kind:'bed_plant',bedId:bed.id,key:target.key,pieceId:bedPlantRefId(bed.id,target.key)};
 const moveOp=transformOperation(plan,ref,{move:[8,0,0]});
 plan=applyLocal(plan,moveOp).plan;
 assert.equal(plan.site.beds[0].plants.holes?.length||0,0,'lone far move creates no holes');
 const cardAfterMove=new Element();
 drawBedPlants(cardAfterMove,{getPlan:()=>plan,getRecord:()=>({kind:'beds',piece:plan.site.beds[0]}),getKit:()=>({}),canEdit:()=>true,queue:fn=>fn(),op:async()=>{},report:e=>{throw e;},onSaved(){},analyse});
 assert.equal(cardAfterMove.querySelector('[data-bed-plant-restore]'),null,'Restore count is 0 after a lone Move');
 // Even if Restore ({holes: []}) runs, the moved pin still owns its original spot and is never duplicated.
 plan=applyLocal(plan,{op:'set_bed_plants',list:'beds',id:bed.id,plants:{holes:[]}}).plan;
 const afterRestore=bedPlantRecords(plan,{[mix.id]:mix})[0].plants;
 assert.equal(afterRestore.find(p=>p.key===target.key),undefined,'original plant stays suppressed after Restore');
 assert.equal(afterRestore.filter(p=>p.seed===target.seed&&JSON.stringify(p.size)===JSON.stringify(target.size)).length,1,'no duplicate after Restore');
 // Removing the moved pin turns its from into a hole, and Restore brings the original back.
 const pinRef={kind:'bed_plant',bedId:bed.id,key:'pin:0',pieceId:bedPlantRefId(bed.id,'pin:0')};
 const pinCard=new Element();let pPending=Promise.resolve();
 drawBedPlantCard(pinCard,{getPlan:()=>plan,getRef:()=>pinRef,getKit:()=>({}),canEdit:()=>true,queue:fn=>pPending=pPending.then(fn),op:async o=>{plan=applyLocal(plan,o).plan;},report:e=>{throw e;},analyseOne:(p,b,k,m)=>editableBedPlant(p,b,k,m,{},metrics)});
 await click(pinCard.querySelectorAll('button').find(n=>n.textContent==='Remove'));await pPending;await bedTick();
 assert.equal(plan.site.beds[0].plants.pins.length,0);
 assert.equal(plan.site.beds[0].plants.holes.length,1);
 assert.equal(bedPlantRecords(plan,{[mix.id]:mix})[0].plants.find(p=>p.key===target.key),undefined,'original stays gone after removing moved pin');
 const cardAfterRemove=new Element();
 drawBedPlants(cardAfterRemove,{getPlan:()=>plan,getRecord:()=>({kind:'beds',piece:plan.site.beds[0]}),getKit:()=>({}),canEdit:()=>true,queue:fn=>fn(),op:async o=>{plan=applyLocal(plan,o).plan;},report:e=>{throw e;},onSaved(){},analyse});
 assert.equal(cardAfterRemove.querySelector('[data-bed-plant-restore]').textContent,'Restore 1 removed');
 await click(cardAfterRemove.querySelector('[data-bed-plant-restore]'));await bedTick();
 assert.ok(bedPlantRecords(plan,{[mix.id]:mix})[0].plants.find(p=>p.key===target.key),'Restore brings the original plant back after moved pin removal');
 // Make editable on a moved pin also turns its from into a hole.
 plan=applyLocal(plan,moveOp).plan;
 const pinCard2=new Element();let pPending2=Promise.resolve();
 drawBedPlantCard(pinCard2,{getPlan:()=>plan,getRef:()=>pinRef,getKit:()=>({}),canEdit:()=>true,queue:fn=>pPending2=pPending2.then(fn),op:async o=>{plan=applyLocal(plan,o).plan;},report:e=>{throw e;},analyseOne:(p,b,k,m)=>editableBedPlant(p,b,k,m,{},metrics)});
 await click(pinCard2.querySelectorAll('button').find(n=>n.textContent==='Make editable'));await pPending2;await bedTick();
 assert.equal(plan.site.beds[0].plants.pins.length,0);
 assert.equal(plan.site.beds[0].plants.holes.length,1,'Make editable on moved pin turns its from into a hole');
 assert.equal(plan.site.planting.length,1);
 assert.equal(bedPlantRecords(plan,{[mix.id]:mix})[0].plants.find(p=>p.key===target.key),undefined,'original stays suppressed after Make editable on moved pin');
});
await test('bed_card_remove_nudge_and_make_editable_keep_untouched_keys_stable_on_demo_mix',async()=>{
 const demoMix={
  id:'mix-demo-border',name:'Demo Border Mix',archived:false,revision:1,fill:0.8,inset_ft:0.5,
  rows:[
   {id:'r-10000001',plant:{preset:'Bush 1'},height_ft:[2.0,3.0],width_ft:[2.0,3.0],depth_ft:[2.0,3.0],keep_proportions:true,weight:3,clump:[1,2],clump_spread:0.4,place:'centre',edge_band_ft:2.0,spacing:1.1,random_facing:true},
   {id:'r-10000002',plant:{preset:'Bush 2'},height_ft:[1.4,2.2],width_ft:[1.4,2.2],depth_ft:[1.4,2.2],keep_proportions:true,weight:4,clump:[2,3],clump_spread:0.5,place:'anywhere',edge_band_ft:2.0,spacing:1.0,random_facing:true},
   {id:'r-10000003',plant:{preset:'Fern 1'},height_ft:[1.0,1.6],width_ft:[1.0,1.6],depth_ft:[1.0,1.6],keep_proportions:true,weight:3,clump:[2,4],clump_spread:0.35,place:'edge',edge_band_ft:2.2,spacing:0.9,random_facing:true},
   {id:'r-10000004',plant:{preset:'Grass 1'},height_ft:[1.2,1.8],width_ft:[1.2,1.8],depth_ft:[1.2,1.8],keep_proportions:true,weight:2,clump:[1,3],clump_spread:0.5,place:'edge',edge_band_ft:2.0,spacing:0.95,random_facing:true},
  ],
 };
 setPlantMixes([mix,archived,demoMix]);
 try{
  const bed={id:'bed-demo-border',name:'Demo border',polygon:[[-8,-24],[7,-24],[7,-14],[-8,-14]],plants:{mix:demoMix.id,seed:1}};
  let plan={buildings:[],site:{beds:[bed],planting:[]}};
  const snap=()=>bedPlantRecords(plan,{[demoMix.id]:demoMix})[0].plants;
  const initial=snap();
  assert.ok(initial.length>=10,'demo mix populates the bed');
  const byKey=new Map(initial.map(p=>[p.key,p]));
  const dist=(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]);
  const phys=p=>Math.max(p.size[0],p.size[1])/2;
  // Pick three well-separated interior generated plants for Remove, Nudge and Make editable.
  const interior=initial.filter(p=>p.at[0]>=-6&&p.at[0]<=5&&p.at[1]>=-22&&p.at[1]<=-16);
  const toRemove=interior[0];
  const toNudge=interior.find(p=>p.key!==toRemove.key&&dist(p.at,toRemove.at)>3);
  const toConvert=interior.find(p=>p.key!==toRemove.key&&p.key!==toNudge.key&&dist(p.at,toRemove.at)>3&&dist(p.at,toNudge.at)>3);
  assert.ok(toRemove&&toNudge&&toConvert,'selected three distinct interior plants');
  const applyOp=async o=>{const next=applyLocal(plan,o);assert.ok(next,'local op succeeds for '+o.op);plan=next.plan;};
  // 1) Remove via bed plant card.
  let pending=Promise.resolve();const host1=new Element();
  const refRemove={kind:'bed_plant',bedId:bed.id,key:toRemove.key,pieceId:bedPlantRefId(bed.id,toRemove.key)};
  drawBedPlantCard(host1,{getPlan:()=>plan,getRef:()=>refRemove,getKit:()=>({}),canEdit:()=>true,queue:fn=>pending=pending.then(fn),op:applyOp,report:e=>{throw e;},analyseOne:(p,b,k,m)=>editableBedPlant(p,b,k,m,{},metrics)});
  await click(host1.querySelectorAll('button').find(n=>n.textContent==='Remove'));await pending;await bedTick();
  const afterRemove=snap();
  assert.equal(afterRemove.length,initial.length-1,'Remove drops exactly the clicked plant');
  for(const p of afterRemove)assert.deepEqual(p,byKey.get(p.key),'untouched key '+p.key+' unchanged after Remove');
  // 2) Nudge via ArrowRight key.
  pending=Promise.resolve();
  const refNudge={kind:'bed_plant',bedId:bed.id,key:toNudge.key,pieceId:bedPlantRefId(bed.id,toNudge.key)};
  handleBedPlantKey({key:'ArrowRight',preventDefault(){}},{getPlan:()=>plan,getRef:()=>refNudge,canEdit:()=>true,queue:fn=>pending=pending.then(fn),op:applyOp,report:e=>{throw e;}});
  await pending;await bedTick();
  const afterNudge=snap();
  const movedPin=afterNudge.find(p=>p.pinned);assert.ok(movedPin,'nudge creates pin:0');
  const expectedAfterNudge=afterRemove.filter(p=>p.key!==toNudge.key&&dist(p.at,movedPin.at)+1e-10>=phys(p)+phys(movedPin));
  assert.deepEqual(afterNudge.filter(p=>!p.pinned),expectedAfterNudge,'nudge touches only the moved plant and any physically overlapped plant');
  // 3) Make editable via bed plant card.
  pending=Promise.resolve();const host3=new Element();
  const refConvert={kind:'bed_plant',bedId:bed.id,key:toConvert.key,pieceId:bedPlantRefId(bed.id,toConvert.key)};
  drawBedPlantCard(host3,{getPlan:()=>plan,getRef:()=>refConvert,getKit:()=>({}),canEdit:()=>true,queue:fn=>pending=pending.then(fn),op:applyOp,report:e=>{throw e;},analyseOne:(p,b,k,m)=>editableBedPlant(p,b,k,m,{},metrics)});
  await click(host3.querySelectorAll('button').find(n=>n.textContent==='Make editable'));await pending;await bedTick();
  assert.equal(plan.site.planting.length,1,'Make editable creates one hand planting');
  const afterConvert=snap();
  const handCircleR=Math.max(0.5,0.18*(plan.site.planting[0].height||0)*(plan.site.planting[0].scale??1));
  const expectedAfterConvert=afterNudge.filter(p=>p.pinned||(p.key!==toConvert.key&&dist(p.at,plan.site.planting[0].at)>=handCircleR));
  assert.deepEqual(afterConvert,expectedAfterConvert,'Make editable touches only the converted plant (and any centre within its hand circle)');
 }finally{setPlantMixes([mix,archived]);}
});
await test('update_site_shape_local_refuses_mix_seed_fill_changes_and_allows_holes_pins',()=>{
 const p={buildings:[],site:{beds:[{id:'bed',polygon:[[0,0],[10,0],[10,10],[0,10]],plants:{mix:mix.id,seed:7,fill:0.6,holes:[[2,2,1]],pins:[]}}]}};
 assert.equal(applyLocal(p,{op:'update_site_shape',list:'beds',id:'bed',plants:{mix:archived.id,seed:7,fill:0.6}}),null,'mix change refused');
 assert.equal(applyLocal(p,{op:'update_site_shape',list:'beds',id:'bed',plants:{mix:mix.id,seed:8,fill:0.6}}),null,'seed change refused');
 assert.equal(applyLocal(p,{op:'update_site_shape',list:'beds',id:'bed',plants:{mix:mix.id,seed:7,fill:0.5}}),null,'fill change refused');
 assert.equal(applyLocal(p,{op:'update_site_shape',list:'beds',id:'bed',plants:{mix:mix.id,seed:7}}),null,'dropping fill refused');
 assert.equal(applyLocal(p,{op:'update_site_shape',list:'beds',id:'bed',plants:null}),null,'clearing plants refused');
 const ok=applyLocal(p,{op:'update_site_shape',list:'beds',id:'bed',plants:{mix:mix.id,seed:7,fill:0.6,holes:[[3,3,1]],pins:[{row:row.id,at:[4,4],size:[2,2,2],rotation:0,seed:1,from:[2,2,1.25]}]}});
 assert.ok(ok,'holes/pins only change succeeds');
 assert.deepEqual(ok.plan.site.beds[0].plants.holes,[[3,3,1]]);
 assert.deepEqual(ok.plan.site.beds[0].plants.pins[0].from,[2,2,1.25],'update_site_shape keeps valid pin.from');
 assert.equal(applyLocal(p,{op:'set_bed_plants',list:'beds',id:'bed',plants:{pins:[{row:row.id,at:[4,4],size:[2,2,2],rotation:0,seed:1,from:[2,2,0.01]}]}}),null,'set_bed_plants refuses invalid pin.from radius');
 const keptFrom=applyLocal(p,{op:'set_bed_plants',list:'beds',id:'bed',plants:{pins:[{row:row.id,at:[4,4],size:[2,2,2],rotation:0,seed:1,from:[2,2,1.25],extra:'strip'}]}});
 assert.deepEqual(keptFrom.plan.site.beds[0].plants.pins[0],{row:row.id,at:[4,4],size:[2,2,2],rotation:0,seed:1,from:[2,2,1.25]},'set_bed_plants keeps from and strips unknown fields');
});
await test('resize_scales_hole_and_pin_positions_not_hole_radii_by_decision',()=>{
 const bed={id:'bed',polygon:[[0,0],[10,0],[10,10],[0,10]],plants:{mix:mix.id,seed:1,holes:[[7,6,1.25]],pins:[{row:row.id,at:[3,8],size:[2,2,2],rotation:15,seed:4,from:[6,4,1.1]}]}};
 assert.deepEqual(shapeCentre(bed),[5,5]);
 const out=transformShape(bed,{scale:[2,1.5]});
 assert.deepEqual(out.plants.holes,[[9,6.5,1.25]],'hole centre scales around centroid, radius stays 1.25 ft');
 assert.deepEqual(out.plants.pins[0].at,[1,9.5],'pin position scales around centroid');
 assert.deepEqual(out.plants.pins[0].from,[7,3.5,1.1],'pin.from position scales around centroid, radius stays 1.1 ft');
});
await test('selecting_preset_or_species_planting_makes_no_models_fetch',async()=>{
 const oldFetch=globalThis.fetch,urls=[];
 globalThis.fetch=async req=>{urls.push(typeof req==='string'?req:req.url);return new Response('{}');};
 try{
  for(const piece of [
   {id:'p-preset',preset:'Bush 1',asset:'Bush 1',at:[5,5],height:2},
   {id:'p-species',species:'plant-abc',preset:'Bush 1',asset:'plant-abc',at:[6,6],height:2},
  ]){
   const host=new Element();
   drawObjectShelf(host,{kind:'planting',index:0,piece},{canEdit:()=>true,queue:fn=>fn(),op:async()=>{},report:e=>{throw e;},getKit:()=>({})});
   await bedTick();
  }
  assert.deepEqual(urls.filter(u=>u.includes('/models/')),[],'preset and species plantings never request /api/house/models/');
 }finally{globalThis.fetch=oldFetch;}
});
finish();
"""

if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'flat': {}, 'kit': kit}, timeout=180)
    print(output)
    sys.exit(code or 0)
