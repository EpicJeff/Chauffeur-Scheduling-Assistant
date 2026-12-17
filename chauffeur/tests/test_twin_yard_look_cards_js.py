"""Exercise yard look cards, local ops and the mounted view in the editor DOM harness."""
import json
from pathlib import Path
import sys
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
# Give the real view a yard material carrying the contract uniform, without shaders.
PRELUDE = PRELUDE.replace("const group=new Group();group.name='test-yard';return {group};",
    "const group=new Group();group.name='test-yard';group.add(globalThis.lookMesh());return {group};")
DRIVER = PRELUDE + r"""
const THREE=await import('three');
// Observe the real reflection invalidation path without replacing its behavior.
globalThis.reflectionRequests=new Map();
registerHooks({load(url,ctx,next){
 const loaded=next(url,ctx);
 if(url.endsWith('/reflection_probes.js'))return {...loaded,source:String(loaded.source).replace(
  'function request() {','function request() { globalThis.reflectionRequests.set(scene,(globalThis.reflectionRequests.get(scene)||0)+1);')};
 return loaded;
}});
globalThis.fetch=async()=>({ok:true,json:async()=>({revision:0,entries:{}}),text:async()=>JSON.stringify({materials:[],items:[]})});
globalThis.lookMesh=()=>{const m=new THREE.MeshBasicMaterial();m.userData.grassUniforms={grassLook:{value:new THREE.Vector4()}};return new THREE.Mesh(new THREE.BoxGeometry(),m);};
const {houseMaterialsShelf}=await import(file('static/twin/editor/house_materials.js'));
const timers=new Map();let timerId=0;
globalThis.setInterval=(fn,ms)=>{const id=++timerId;timers.set(id,{fn,ms});return id;};
globalThis.clearInterval=id=>timers.delete(id);
const {toSlider, widthGain}=await import(file('static/twin/grass_field.js'));
const {grassSpecies}=await import(file('static/twin/yard_grass_species.js'));
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const library={selected:()=>null,onSelect:()=>()=>{},reveal:async()=>{}};
function make({locked=false,tier='high',budget=null,stats=budget}={}){
 const plan={materials:{lawn:{color:'#123456'},water:{color:'#abcdef'}},buildings:[],site:{}},building={id:'house',materials:{}};
 const host=new Element(),sent=[],previews=[],owned=[],errors=[];document.body.append(host);
 houseMaterialsShelf(host,building,{getPlan:()=>plan,getKit:()=>({}),library,canEdit:()=>!locked,ownSlot:r=>owned.push(r),
  op:async o=>{sent.push(o);Object.assign(plan,applyLocal(plan,o).plan);},report:e=>errors.push(e.message),
  previewYardLook:p=>previews.push(p),getTier:()=>tier,grassDensityBudget:()=>budget,grassStats:()=>typeof stats==='function'?stats():stats,settingsRequest:async()=>({})});
 return {host,sent,previews,plan,owned,errors};
}
const card=(m,part)=>m.host.querySelector(`[data-yard-look="${part}"]`);
const control=(m,part,key)=>card(m,part).querySelector(`[name="${part}_${key}"]`);
const button=(root,text)=>root.querySelectorAll('button').find(n=>textOf(n)===text);
await test('distance pushes and typed saves keep one decimal with an invariant-preserving gap',async()=>{
 const m=make(),a=control(m,'lawn','blades_near_ft'),b=control(m,'lawn','blades_far_ft');
 const n=control(m,'lawn','blades_near_ft_number'),f=control(m,'lawn','blades_far_ft_number');
 try{
  b.value=String(toSlider(13.8,2,1000));await fire(b,'input');
  assert.equal(n.value,'9.2');await fire(b,'change');
  assert.deepEqual(m.sent.at(-1).values,{blades_near_ft:9.2,blades_far_ft:13.8});
  n.value='20';await fire(n,'change');f.focus();f.value='20';await fire(f,'input');
  assert.equal(n.value,'13.3');await fire(f,'change');
  assert.deepEqual(m.sent.at(-1).values,{blades_near_ft:13.3,blades_far_ft:20});
  n.value='9.3';await fire(n,'change');f.value='10';await fire(f,'change');
  n.focus();n.value='9.3';await fire(n,'input');assert.equal(f.value,'14');await fire(n,'change');
  assert.deepEqual(m.sent.at(-1).values,{blades_near_ft:9.3,blades_far_ft:14});
  for(const [source,value] of [[n,'12.345'],[f,'20.678'],[a,String(toSlider(200,2,1000))],[b,'0']]){
   source.value=value;await fire(source,'input');await fire(source,'change');
   const {blades_near_ft:near,blades_far_ft:far}=m.sent.at(-1).values;
   assert.ok(far+1e-9>=near*1.5);assert.ok(near>=2&&near<=200&&far>=10&&far<=1000);
   for(const v of [near,far])assert.match(String(v),/^\d+(\.\d)?$/);
   assert.equal(n.value,String(near));assert.equal(f.value,String(far));
  }
 }finally{n.blur();f.blur();m.owned.forEach(r=>r.dispose());}
});
await test('distance header is independent and Auto follows drafts saves cancellation and permission',async()=>{
 const m=make(),a=control(m,'lawn','blades_near_ft'),row=a.parentElement,auto=button(row,'Auto');
 try{
  const header=row.querySelector('.editor-grass-distance-header');assert.ok(header);
  assert.equal(header.querySelector('output'),row.querySelector('output'));
  assert.equal(textOf(row.querySelector('.editor-grass-distance-near-label')),'Full density');
  assert.equal(textOf(row.querySelector('.editor-grass-distance-far-label')),'Blade distance');
  assert.equal(auto.disabled,true);a.value=String(toSlider(20,2,1000));await fire(a,'input');
  assert.equal(auto.disabled,false);
  const track=row.querySelector('.editor-grass-distance-track');
  assert.match(track.style.cssText,/--grass-near:/);assert.match(track.style.cssText,/--grass-far:/);
  await fire(a,'keydown',{key:'Escape'});assert.equal(auto.disabled,true);assert.equal(m.sent.length,0);
  a.value=String(toSlider(20,2,1000));await fire(a,'change');assert.equal(auto.disabled,false);
  await click(auto);assert.equal(auto.disabled,true);assert.equal(m.sent.length,2);
 }finally{m.owned.forEach(r=>r.dispose());}
 assert.equal(button(control(make({tier:'low'}),'lawn','blades_near_ft').parentElement,'Auto').disabled,true);
});
await test('grass distance is one paired log slider with preview release push cancel and Auto',async()=>{
 for(const [tier,near,far] of [['medium',8,90],['high',12,140],['max',16,200]]){
  const m=make({tier}),a=control(m,'lawn','blades_near_ft'),b=control(m,'lawn','blades_far_ft');
  assert.ok(a&&b);const row=a.parentElement;
  assert.equal(b.parentElement,row);assert.equal(row.querySelectorAll('input').filter(n=>n.type==='range').length,2);
  assert.match(textOf(row),/Grass distance/);assert.equal(a.min,'0');assert.equal(b.max,'1');
  assert.equal(a.value,String(toSlider(near,2,1000)));assert.equal(b.value,String(toSlider(far,2,1000)));
  assert.ok(a.getAttribute('aria-label'));assert.notEqual(a.getAttribute('aria-label'),b.getAttribute('aria-label'));
  const n=control(m,'lawn','blades_near_ft_number'),f=control(m,'lawn','blades_far_ft_number');
  assert.equal(n.value,String(near));assert.equal(f.value,String(far));
  a.value=String(toSlider(100,2,1000));await fire(a,'input');
  const pushedFar=Math.max(far,150);
  assert.equal(m.sent.length,0);assert.deepEqual(m.previews.at(-1).site.look.lawn,{blades_near_ft:100,blades_far_ft:pushedFar});
  m.owned.forEach(r=>r.refresh?.());assert.equal(f.value,String(pushedFar));
  await fire(a,'change');assert.deepEqual(m.sent.at(-1).values,{blades_near_ft:100,blades_far_ft:pushedFar});
  b.value=String(toSlider(30,2,1000));await fire(b,'input');await fire(b,'change');
  assert.deepEqual(m.sent.at(-1).values,{blades_near_ft:20,blades_far_ft:30});
  n.value='200';await fire(n,'input');await fire(n,'change');assert.deepEqual(m.sent.at(-1).values,{blades_near_ft:200,blades_far_ft:300});
  f.value='60';await fire(f,'input');await fire(f,'pointercancel');assert.equal(f.value,'300');assert.equal(m.sent.length,3);
  await click(button(row,'Auto'));assert.deepEqual(m.sent.at(-1).values,{blades_near_ft:null,blades_far_ft:null});
  assert.equal(a.value,String(toSlider(near,2,1000)));assert.equal(f.value,String(far));
  m.owned.forEach(r=>r.dispose());
 }
 const readOnly=card(make({locked:true}),'lawn');assert.match(textOf(readOnly),/Grass distance.*Auto.*12.*140/);
 assert.equal(readOnly.querySelectorAll('input,button').length,0);
});
await test('distance local ops clamp the gap refuse incomplete pairs and keep authored data',()=>{
 const p={buildings:[],site:{}};
 const op=values=>({op:'set_yard_look',part:'lawn',values});
 assert.deepEqual(applyLocal(p,op({blades_near_ft:200,blades_far_ft:10})).plan.site.look.lawn,{blades_near_ft:200,blades_far_ft:300});
 for(const [near,far,wantNear,wantFar] of [[9.2,13.8,9.2,13.8],[9.3,10,9.3,14],[9.4,14.1,9.4,14.1],[12.345,20.678,12.3,20.7]]){
  const values={blades_near_ft:near,blades_far_ft:far};
  const result=applyLocal(p,op(values)).plan.site.look.lawn;
  assert.deepEqual(result,{blades_near_ft:wantNear,blades_far_ft:wantFar});
  assert.deepEqual(applyLocal({buildings:[],site:{look:{lawn:values}}},op({cut:.5})).plan.site.look.lawn,{...result,cut:.5});
 }
 for(const values of [{blades_near_ft:10},{blades_far_ft:30},{blades_near_ft:null,blades_far_ft:30},
  {blades_near_ft:true,blades_far_ft:30},{blades_near_ft:10,blades_far_ft:'bad'}])assert.equal(applyLocal(p,op(values)),null);
 assert.equal(p.site.look,undefined);
});
await test('cards follow the lawn grass choice and water slot in Yard',()=>{
 const m=make(),lawn=card(m,'lawn'),water=card(m,'water'),siblings=lawn.parentElement.children;
 assert.equal(textOf(lawn.querySelector('h5')),'Lawn look');assert.equal(textOf(water.querySelector('h5')),'Water look');
 assert.equal(textOf(lawn.parentElement.querySelector('h4')),'Yard');
 assert.equal(siblings[siblings.indexOf(lawn)-2].querySelector('select').name,'lawn_grass_type');
 assert.equal(siblings[siblings.indexOf(water)-1].dataset.materialSlot,'Water');
 assert.equal(control(m,'lawn','tint').value,'#123456');assert.match(textOf(lawn),/Not set/);
 assert.equal(control(m,'water','color').value,'#abcdef');assert.match(textOf(water),/Not set/);
});
await test('unset colours follow the slots when the library catalogue arrives',async()=>{
 const m=make();m.plan.materials.lawn={id:'demo-yard-lawn'};m.plan.materials.water={id:'demo-yard-water'};
 m.owned.forEach(row=>row.refresh?.());
 const fetchBefore=globalThis.fetch;
 try{
  globalThis.fetch=async url=>({ok:true,text:async()=>JSON.stringify(String(url).endsWith('/materials')
   ?{materials:[{id:'demo-yard-lawn',color:'#345678'},{id:'demo-yard-water',color:'#56789a'}]}:{items:[]})});
  const {readLibraryCatalog}=await import(file('static/twin/editor/material_catalog.js'));
  await readLibraryCatalog();
  assert.equal(control(m,'lawn','tint').value,'#345678');
  assert.equal(control(m,'water','color').value,'#56789a');
  assert.equal(m.sent.length,0);assert.match(textOf(card(m,'lawn')),/Not set/);
 }finally{globalThis.fetch=fetchBefore;m.owned.forEach(row=>row.dispose());}
});
await test('drag previews an isolated plan and release sends exactly one op',async()=>{
 const m=make(),slider=control(m,'lawn','cut');slider.value='.7';await fire(slider,'input');slider.value='.8';await fire(slider,'input');
 assert.equal(m.previews.length,2);assert.equal(m.previews.at(-1).site.look.lawn.cut,.8);assert.equal(m.plan.site.look,undefined);assert.equal(m.sent.length,0);
 m.owned.forEach(row=>row.refresh?.());assert.equal(slider.value,'0.8','poll refresh keeps the in-progress drag');
 await fire(slider,'change');assert.deepEqual(m.sent,[{op:'set_yard_look',part:'lawn',values:{cut:.8}}]);assert.equal(m.errors.length,0);
 const waves=control(m,'water','waves');waves.value='.75';await fire(waves,'input');assert.match(textOf(card(m,'water')),/75%/);await fire(waves,'change');
 assert.deepEqual(m.sent.at(-1),{op:'set_yard_look',part:'water',values:{waves:.75}});
});
await test('cancel and refused saves restore the authored preview',async()=>{
 const m=make(),c=control(m,'lawn','cut');c.value='.8';await fire(c,'input');await fire(c,'pointercancel');
 assert.equal(c.value,'0.33');assert.equal(m.previews.at(-1).site.look,undefined);assert.equal(m.sent.length,0);
 const host=new Element(),errors=[],previews=[];
 houseMaterialsShelf(host,{id:'house'},{getPlan:()=>({buildings:[],site:{}}),library,canEdit:()=>true,
  previewYardLook:p=>previews.push(p),op:async()=>{throw Error('Not saved');},report:e=>errors.push(e.message),settingsRequest:async()=>({})});
 const cut=host.querySelector('[name="lawn_cut"]');cut.value='.9';await fire(cut,'input');await fire(cut,'change');
 assert.equal(previews.at(-1).site.look,undefined);assert.equal(cut.value,'0.33');assert.deepEqual(errors,['Not saved']);
});
await test('seed applies on release while density previews live and type writes only the species',async()=>{
 const m=make();
 const seedCtrl=control(m,'lawn','seed');seedCtrl.value='42';await fire(seedCtrl,'input');assert.equal(m.previews.length,0);await fire(seedCtrl,'change');
 const densCtrl=control(m,'lawn','blades_per_sqft');densCtrl.value=String(toSlider(300,25,5000));await fire(densCtrl,'input');
 assert.equal(m.previews.length,1);assert.equal(m.previews.at(-1).site.look.lawn.blades_per_sqft,300);assert.equal(m.sent.length,1);
 await fire(densCtrl,'change');
 assert.equal(m.sent.length,2);await click(button(card(m,'lawn'),'Perennial ryegrass'));
 assert.deepEqual(m.sent.at(-1),{op:'set_yard_look',part:'lawn',values:{type:'perennial_ryegrass'}});
 assert.equal(m.plan.site.look.lawn.blades_per_sqft,300);assert.equal(m.plan.site.look.lawn.seed,42);
 assert.equal(button(card(m,'lawn'),'Perennial ryegrass').getAttribute('aria-pressed'),'true');
 assert.equal(textOf(button(card(m,'lawn'),'Perennial ryegrass').parentElement.parentElement.querySelector('output')),'Perennial ryegrass');
 assert.equal(button(card(m,'lawn'),'Kentucky bluegrass').getAttribute('aria-pressed'),'false');
 await click(button(card(m,'lawn'),'New seed'));assert.equal(m.sent.at(-1).part,'lawn');assert.ok(Number.isInteger(m.sent.at(-1).values.seed));
 await click(button(card(m,'lawn'),'Reset'));assert.deepEqual(m.sent.at(-1),{op:'set_yard_look',part:'lawn',replace:true,values:{}});
});
await test('density drag previews live on mounted field keeps level meshes saves once and restores on cancel',async()=>{
 const {buildGrass}=await import(file('static/twin/yard_grass.js'));
 const {applyYardLook}=await import(file('static/twin/yard_look.js'));
 const {cellSize}=await import(file('static/twin/grass_field.js'));
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const plan={materials:{lawn:{color:'#58783b'},water:{color:'#abcdef'}},buildings:[],site:{lot:[[0,0],[80,0],[80,70],[0,70]]}};
 const src=new THREE.MeshStandardMaterial({color:'#58783b'});
 const field=buildGrass(plan,{materials:{}},'high',src);
 const host=new Element(),sent=[],owned=[];document.body.append(host);
 houseMaterialsShelf(host,{id:'house',materials:{}},{getPlan:()=>plan,getKit:()=>({}),library,canEdit:()=>true,ownSlot:r=>owned.push(r),
  op:async o=>{sent.push(o);Object.assign(plan,applyLocal(plan,o).plan);applyYardLook(field.mesh,plan);},report:e=>{throw e;},
  previewYardLook:p=>applyYardLook(field.mesh,p),getTier:()=>'high',grassDensityBudget:()=>null,
  grassStats:()=>({placed:field.placedClumps()*field.bladesPerClump,drawnNow:field.instances*field.bladesPerClump,triangles:field.instances*field.trianglesPerClump}),settingsRequest:async()=>({})});
 try{
  const slider=host.querySelector('[data-yard-look="lawn"] [name="lawn_blades_per_sqft"]');
  const meshesBefore=field.levels.slice();
  const u=field.levels[0].material.userData.grassUniforms;
  const cell0Init=field.layout.cell0;
  assert.equal(u.grassCell0.value,cell0Init);

  // Live input drag updates cell0/layout with the same level mesh objects and zero saves.
  slider.value=String(toSlider(1800,25,5000));await fire(slider,'input');
  assert.equal(sent.length,0);
  field.levels.forEach((m,i)=>assert.equal(m,meshesBefore[i],'level mesh preserved during Density drag'));
  const cell0High=cellSize(1800,field.bladesPerClump);
  assert.ok(Math.abs(field.layout.cell0-cell0High)<1e-9,'layout.cell0 updated live');
  assert.ok(Math.abs(u.grassCell0.value-cell0High)<1e-9,'grassCell0 uniform updated live');
  assert.ok(field.layout.cell0<cell0Init);

  // Release saves once.
  await fire(slider,'change');
  assert.equal(sent.length,1);
  assert.deepEqual(sent[0],{op:'set_yard_look',part:'lawn',values:{blades_per_sqft:1800}});
  assert.equal(plan.site.look.lawn.blades_per_sqft,1800);
  field.levels.forEach((m,i)=>assert.equal(m,meshesBefore[i],'level mesh preserved after Density release'));

  // Another drag followed by Escape cancels and restores saved density without saving.
  slider.value=String(toSlider(120,25,5000));await fire(slider,'input');
  assert.ok(Math.abs(field.layout.cell0-cellSize(120,field.bladesPerClump))<1e-9);
  await fire(slider,'keydown',{key:'Escape'});
  assert.equal(sent.length,1,'cancel sends no op');
  assert.ok(Math.abs(field.layout.cell0-cell0High)<1e-9,'Escape restores layout.cell0');
  assert.ok(Math.abs(u.grassCell0.value-cell0High)<1e-9,'Escape restores grassCell0 uniform');
  field.levels.forEach((m,i)=>assert.equal(m,meshesBefore[i],'level mesh preserved after Escape cancel'));

  // Drag followed by pointercancel also restores.
  slider.value=String(toSlider(3000,25,5000));await fire(slider,'input');
  assert.ok(Math.abs(field.layout.cell0-cellSize(3000,field.bladesPerClump))<1e-9);
  await fire(slider,'pointercancel');
  assert.equal(sent.length,1,'pointercancel sends no op');
  assert.ok(Math.abs(field.layout.cell0-cell0High)<1e-9,'pointercancel restores layout.cell0');

  // Distance handles use that same mounted preview path and refresh real stats.
  const near=host.querySelector('[name="lawn_blades_near_ft"]'),far=host.querySelector('[name="lawn_blades_far_ft"]');
  const stats=host.querySelector('[data-grass-stats]'),beforeStats=stats.textContent;
  const raster=field.raster,uVersion=field.levels[0].material.version;
  near.value=String(toSlider(50,2,1000));await fire(near,'input');
  assert.equal(sent.length,1);assert.equal(field.layout.near,50);assert.equal(field.layout.far,140);
  assert.equal(u.grassNear.value,50);assert.notEqual(stats.textContent,beforeStats);
  assert.equal(field.raster,raster);assert.equal(field.levels[0].material.version,uVersion);
  await fire(near,'change');assert.equal(sent.length,2);
  assert.deepEqual(sent.at(-1).values,{blades_near_ft:50,blades_far_ft:140});
  far.value=String(toSlider(1000,2,1000));await fire(far,'input');assert.equal(field.layout.far,1000);
  await fire(far,'keydown',{key:'Escape'});assert.equal(field.layout.far,140);assert.equal(sent.length,2);
 }finally{
  owned.forEach(r=>r.dispose());
  disposeObject(field.mesh);
  src.dispose();
 }
});
await test('saving a slider canonicalizes the saved legacy type and keeps other fields',()=>{
 const plan={buildings:[],site:{look:{lawn:{type:'meadow',cut:.7,scale:.5}}}};
 const result=applyLocal(plan,{op:'set_yard_look',part:'lawn',values:{density:.8}});
 assert.deepEqual(result.plan.site.look.lawn,{type:'perennial_ryegrass',cut:.7,width_mm:1.5,blades_per_sqft:480});
 assert.equal(plan.site.look.lawn.type,'meadow');
 assert.ok(!('type' in applyLocal(result.plan,{op:'set_yard_look',part:'lawn',values:{type:null}}).plan.site.look.lawn));
});
await test('lawn ops refuse invalid units before migration and keep tolerant stored reads',()=>{
 for(const [old,key] of [['density','blades_per_sqft'],['scale','width_mm']]){
  for(const bad of ['bad',true,[],{},NaN,Infinity,-Infinity]){
   for(const values of [{[old]:bad},{[old]:bad,[key]:2},{[old]:1,[key]:bad},{[key]:bad}]){
    const p={buildings:[],site:{look:{lawn:{cut:.7,type:'fine_fescue'}}}},before=structuredClone(p);
    const op={op:'set_yard_look',part:'lawn',values};
    assert.equal(applyLocal(p,op),null,JSON.stringify(values));
    assert.equal(applyLocal(p,{op:'batch',ops:[{op:'set_yard_look',part:'water',values:{waves:.8}},op]}),null);
    assert.deepEqual(p,before);
   }
  }
  const p={buildings:[],site:{look:{lawn:{[old]:1,cut:.7}}}};
  assert.deepEqual(applyLocal(p,{op:'set_yard_look',part:'lawn',values:{[old]:null}}).plan.site.look.lawn,{cut:.7});
  p.site.look.lawn[old]='bad';
  assert.deepEqual(applyLocal(p,{op:'set_yard_look',part:'lawn',values:{seed:42}}).plan.site.look.lawn,{cut:.7,seed:42});
 }
 const p={buildings:[],site:{}};
 assert.deepEqual(applyLocal(p,{op:'set_yard_look',part:'lawn',values:{type:'fine',scale:1}}).plan.site.look.lawn,{type:'fine_fescue',width_mm:1});
});
await test('focused number output slider and default action reconcile typed edits',async()=>{
 const m=make(),n=control(m,'lawn','width_mm_number'),slider=control(m,'lawn','width_mm');
 const output=slider.parentElement.querySelector('output'),reset=button(card(m,'lawn'),'Use type default');
 try{
  assert.equal(reset.disabled,true);
  n.focus();
  for(const bad of ['', '99']){
   n.value='6';await fire(n,'input');assert.equal(textOf(output),'6.0 mm');
   n.value=bad;await fire(n,'input');
   assert.equal(n.value,bad,'do not disturb focused typing');
   assert.equal(textOf(output),'Type default (3.0 mm)');assert.equal(slider.value,String(toSlider(3,.5,12)));
   assert.equal(m.previews.at(-1).site.look,undefined);
  }
  n.value='4.5';await fire(n,'input');await fire(n,'change');
  assert.equal(n.value,'4.5');assert.equal(reset.disabled,false);
  await click(reset);assert.equal(reset.disabled,true);assert.equal(n.value,'3');
  assert.equal(m.sent.length,2);
 }finally{m.owned.forEach(row=>row.dispose());}
 const host=new Element(),owned=[],errors=[];
 houseMaterialsShelf(host,{id:'house'},{getPlan:()=>({buildings:[],site:{}}),library,canEdit:()=>true,ownSlot:r=>owned.push(r),
  op:async()=>{throw Error('Not saved');},report:e=>errors.push(e.message),settingsRequest:async()=>({})});
 try{
  const number=host.querySelector('[name="lawn_width_mm_number"]');number.focus();
  number.value='4.5';await fire(number,'input');await fire(number,'change');
  assert.equal(document.activeElement,number);assert.equal(number.value,'3');assert.deepEqual(errors,['Not saved']);
 }finally{owned.forEach(row=>row.dispose());}
});
await test('plant_card_shares_number_format_poll_cadence_and_disposal',async()=>{
 let stats={placed:420,drawnNow:180,triangles:1200000,draws:38};
 const {yardLookCard}=await import(file('static/twin/editor/yard_look_cards.js'));
 const host=new Element(),owned=[],before=new Set(timers.keys());
 const c=yardLookCard(host,'plants',{getPlan:()=>({site:{}}),canEdit:()=>false,ownSlot:r=>owned.push(r),plantStats:()=>stats});
 const line=c.querySelector('[data-plant-stats]');assert.equal(textOf(line),'Plants 420 placed \u00b7 180 drawn now \u00b7 1.2 M triangles \u00b7 38 draws');
 const ids=[...timers.keys()].filter(id=>!before.has(id));assert.equal(ids.length,1);assert.equal(timers.get(ids[0]).ms,500);
 stats={placed:1001,drawnNow:0,triangles:0,draws:0};timers.get(ids[0]).fn();assert.equal(textOf(line),'Plants 1 k placed \u00b7 0 drawn now \u00b7 0 triangles \u00b7 0 draws');
 assert.equal(c.querySelectorAll('button').length,0);owned.forEach(r=>r.dispose());assert.ok(!timers.has(ids[0]));
});
await test('blade counts format refresh hide and clear their own timer',()=>{
 let stats={placed:1840000,drawnNow:612000,triangles:1100000};const before=new Set(timers.keys());
 const m=make({stats:()=>stats}),line=card(m,'lawn').querySelector('[data-grass-stats]');
 assert.equal(textOf(line),'Blades 1.84 M placed \u00b7 612 k drawn now \u00b7 1.1 M triangles');assert.equal(line.hidden,false);
 const ids=[...timers.keys()].filter(id=>!before.has(id));assert.equal(ids.length,1);assert.equal(timers.get(ids[0]).ms,500);
 stats={placed:999,drawnNow:12345,triangles:999999};timers.get(ids[0]).fn();
 assert.equal(textOf(line),'Blades 999 placed \u00b7 12.3 k drawn now \u00b7 1 M triangles');
 stats=null;timers.get(ids[0]).fn();assert.equal(line.hidden,true);
 m.owned.forEach(r=>r.dispose());assert.ok(!timers.has(ids[0]));
 assert.equal(card(make({tier:'low',stats:{placed:5,drawnNow:5,triangles:15}}),'lawn').querySelector('[data-grass-stats]').hidden,true);
});
await test('budget note follows deferred stats on every poll and hides without stats',()=>{
 let stats={placed:100,drawnNow:50,triangles:150,limited:false,tier:'high'};
 const before=new Set(timers.keys()),m=make({budget:{limited:false,tier:'high'},stats:()=>stats});
 const note=card(m,'lawn').querySelector('small.editor-yard-look-note');
 const id=[...timers.keys()].find(id=>!before.has(id)),poll=timers.get(id).fn;
 assert.equal(note.hidden,true);assert.equal(textOf(note),'');
 stats={...stats,limited:true,tier:'medium'};poll();
 assert.equal(note.hidden,false);assert.equal(textOf(note),'Limited by the Medium quality budget');
 stats={...stats,limited:false};poll();assert.equal(note.hidden,true);assert.equal(textOf(note),'');
 stats={...stats,limited:true};poll();assert.equal(note.hidden,false);
 stats=null;poll();assert.equal(note.hidden,true);assert.equal(textOf(note),'');
 m.owned.forEach(r=>r.dispose());
});
await test('budget note falls back to grassDensityBudget when grassStats is null',()=>{
 let stats=null,budget={limited:true,tier:'medium'};
 const before=new Set(timers.keys());
 const host=new Element(),owned=[];document.body.append(host);
 const plan={materials:{lawn:{color:'#123456'},water:{color:'#abcdef'}},buildings:[],site:{}};
 houseMaterialsShelf(host,{id:'house',materials:{}},{getPlan:()=>plan,getKit:()=>({}),library,canEdit:()=>true,ownSlot:r=>owned.push(r),
  op:async()=>{},report:()=>{},previewYardLook:()=>{},getTier:()=>'medium',
  grassDensityBudget:()=>budget,grassStats:()=>stats,settingsRequest:async()=>({})});
 const lawn=host.querySelector('[data-yard-look="lawn"]');
 const statsLine=lawn.querySelector('[data-grass-stats]');
 const note=lawn.querySelector('small.editor-yard-look-note');
 const id=[...timers.keys()].find(id=>!before.has(id)),poll=timers.get(id).fn;
 assert.equal(statsLine.hidden,true);
 assert.equal(note.hidden,false);assert.equal(textOf(note),'Limited by the Medium quality budget');
 budget={limited:false,tier:'medium'};poll();
 assert.equal(note.hidden,true);assert.equal(textOf(note),'');
 budget={limited:true,tier:'high'};poll();
 assert.equal(note.hidden,false);assert.equal(textOf(note),'Limited by the High quality budget');
 owned.forEach(r=>r.dispose());
 const lowHost=new Element(),lowOwned=[];document.body.append(lowHost);
 houseMaterialsShelf(lowHost,{id:'house',materials:{}},{getPlan:()=>plan,getKit:()=>({}),library,canEdit:()=>true,ownSlot:r=>lowOwned.push(r),
  op:async()=>{},report:()=>{},previewYardLook:()=>{},getTier:()=>'low',
  grassDensityBudget:()=>({limited:true,tier:'low'}),grassStats:()=>null,settingsRequest:async()=>({})});
 assert.equal(lowHost.querySelector('[data-yard-look="lawn"] small.editor-yard-look-note').hidden,true);
 lowOwned.forEach(r=>r.dispose());
});
await test('low explains the tier and enables only tint and amount',()=>{
 const m=make({tier:'low'}),c=card(m,'lawn');assert.equal(textOf(c.querySelector('p.editor-yard-look-note')),'Blades draw on Medium and above. Tint still applies.');
 assert.equal(control(m,'lawn','variation').disabled,true);
 assert.deepEqual(c.querySelectorAll('input').filter(n=>!n.disabled).map(n=>n.name).sort(),['lawn_tint','lawn_tint_amount']);
 assert.ok(c.querySelectorAll('button').filter(n=>textOf(n)!=='Reset').every(n=>n.disabled));
 assert.ok(!textOf(c).includes('Limited by'));assert.match(textOf(card(make({tier:'medium',budget:{limited:true,tier:'medium'}}),'lawn')),/Limited by the Medium quality budget/);
});
await test('tint amount previews and saves the picker colour when tint is unset',async()=>{
 const m=make({tier:'low'}),amount=control(m,'lawn','tint_amount'),tint=control(m,'lawn','tint');
 m.plan.materials.lawn.color='#345678';m.owned.forEach(row=>row.refresh?.());
 assert.equal(tint.value,'#345678');amount.value='.6';await fire(amount,'input');
 assert.deepEqual(m.previews.at(-1).site.look.lawn,{tint_amount:.6,tint:'#345678'});
 assert.equal(m.plan.site.look,undefined);assert.equal(m.sent.length,0);
 await fire(amount,'change');
 assert.deepEqual(m.sent,[{op:'set_yard_look',part:'lawn',values:{tint_amount:.6,tint:'#345678'}}]);
 assert.deepEqual(m.plan.site.look.lawn,{tint_amount:.6,tint:'#345678'});
 // Once a tint is stored, changing its amount leaves that colour alone.
 tint.value='#abcdef';amount.value='.8';await fire(amount,'change');
 assert.deepEqual(m.sent.at(-1),{op:'set_yard_look',part:'lawn',values:{tint_amount:.8}});
 assert.equal(m.plan.site.look.lawn.tint,'#345678');
});
await test('density budget note follows the slider and remains visible read-only',()=>{
 const options={tier:'medium',budget:{limited:true,tier:'medium'}},m=make(options);
 const density=control(m,'lawn','blades_per_sqft'),row=density.parentElement,note=row.querySelector('.editor-yard-look-note');
 assert.equal(row.children.indexOf(note),row.children.length-1,'budget note must follow the Density slider');
 assert.equal(textOf(note),'Limited by the Medium quality budget');assert.equal(note.hidden,false);
 const readOnly=card(make({...options,locked:true}),'lawn'),staticNote=readOnly.querySelector('small.editor-yard-look-note');
 assert.equal(textOf(staticNote),'Limited by the Medium quality budget');assert.equal(staticNote.hidden,false);
 assert.equal(readOnly.querySelectorAll('input,button').length,0);
});
await test('blank seed removes its draft without previewing or disrupting typing on refresh',async()=>{
 const m=make();m.plan.site.look={lawn:{seed:42}};m.owned.forEach(row=>row.refresh?.());
 const seed=control(m,'lawn','seed'),readout=seed.parentElement.querySelector('output');seed.focus();
 try{
  seed.value='17';await fire(seed,'input');assert.equal(textOf(readout),'17');
  seed.value='';await fire(seed,'input');assert.equal(textOf(readout),'17','clearing leaves the readout alone');
  m.owned.forEach(row=>row.refresh?.());
  assert.equal(textOf(readout),'42','refresh uses the saved seed after the draft is deleted');
  assert.equal(seed.value,'','refresh must preserve a focused blank seed');
  await fire(seed,'change');assert.equal(seed.value,'');assert.equal(m.sent.length,0);assert.equal(m.previews.length,0);
  seed.value='123';await fire(seed,'input');await fire(seed,'change');
  assert.deepEqual(m.sent,[{op:'set_yard_look',part:'lawn',values:{seed:123}}]);
 }finally{seed.blur();}
});
await test('look inputs have separate associated captions and no button inside a label',()=>{
 const m=make();for(const part of ['lawn','water']){
  const root=card(m,part);assert.equal(root.querySelectorAll('label button').length,0);
  for(const label of root.querySelectorAll('label'))for(const input of label.querySelectorAll('input'))
   assert.equal(label.getAttribute('for'),input.id,'a containing label may only wrap its associated input');
  for(const input of root.querySelectorAll('input')){
   if(input.name.includes('blades_near_ft')||input.name.includes('blades_far_ft')){
    assert.ok(input.getAttribute('aria-label'));continue;
   }
   const row=input.parentElement,caption=row.querySelector('label');
   assert.equal(row.localName,'div');assert.ok(caption);if(input.name.endsWith('_number')) assert.ok(input.getAttribute('aria-label')); else assert.equal(caption.getAttribute('for'),input.id);
   assert.equal(caption.parentElement,row);assert.equal(caption.querySelectorAll('input,button').length,0);
  }
  const seed=control(m,part,'seed');if(seed)assert.equal(button(root,'New seed').parentElement,seed.parentElement);
 }
});
await test('read only uses the slots static presentation and disposal stops events',async()=>{
 const m=make({locked:true});assert.equal(m.host.querySelectorAll('button,input').length,0);
 const active=make(),slider=control(active,'lawn','cut');active.owned.forEach(r=>r.dispose());slider.value='.9';await fire(slider,'input');await fire(slider,'change');assert.equal(active.sent.length,0);assert.equal(active.previews.length,0);
});
await test('water colour gusts and direction use the same release-only save path',async()=>{
 const m=make();
 const colour=control(m,'water','color');colour.value='#237abc';await fire(colour,'input');
 assert.equal(m.sent.length,0);assert.equal(m.previews.at(-1).site.look.water.color,'#237abc');
 await fire(colour,'change');assert.deepEqual(m.sent.at(-1),{op:'set_yard_look',part:'water',values:{color:'#237abc'}});
 const gusts=control(m,'water','gusts');gusts.checked=true;await fire(gusts,'change');
 assert.deepEqual(m.sent.at(-1),{op:'set_yard_look',part:'water',values:{gusts:true}});
 const direction=control(m,'water','flow_dir');direction.value='120';await fire(direction,'input');
 assert.match(textOf(card(m,'water')),/120\u00b0/);await fire(direction,'change');
 assert.deepEqual(m.sent.at(-1),{op:'set_yard_look',part:'water',values:{flow_dir:120}});
 await click(button(card(m,'water'),'Reset'));assert.deepEqual(m.sent.at(-1),{op:'set_yard_look',part:'water',replace:true,values:{}});
 assert.equal(m.plan.site.look,undefined);assert.equal(colour.value,'#abcdef');
});
await test('a change to read-only restores preview and disables existing controls',async()=>{
 let editable=true;const plan={buildings:[],site:{}},host=new Element(),owned=[],sent=[],previews=[];
 houseMaterialsShelf(host,{id:'house'},{getPlan:()=>plan,library,canEdit:()=>editable,ownSlot:r=>owned.push(r),
  op:async o=>sent.push(o),previewYardLook:p=>previews.push(p),settingsRequest:async()=>({})});
 const cut=host.querySelector('[name="lawn_cut"]');cut.value='.8';await fire(cut,'input');
 editable=false;owned.forEach(r=>r.refresh?.());assert.equal(cut.disabled,true);
 // Disabled native inputs do not send a later change event to cancel the drag.
 assert.equal(previews.at(-1).site.look,undefined);assert.equal(cut.value,'0.33');
 await fire(cut,'change');assert.equal(sent.length,0);
});
await test('building card refresh keeps the drag and follows saved look changes',async()=>{
 const {createCards}=await import(file('static/twin/editor/cards.js'));
 let plan=structuredClone(input.plan);const sent=[],previews=[];
 const cards=createCards({getPlan:()=>plan,getKit:()=>({}),getLabel:()=> 'House',getSelection:()=>({}),
  library,canEdit:()=>true,edit(){},ask(){},view:{tier:'high',previewYardLook:p=>previews.push(p),grassDensityBudget:()=>null},
  op:async operation=>{sent.push(operation);plan=applyLocal(plan,operation).plan;}});
 try{
  cards.draw({pieceId:plan.buildings[0].id,buildingId:plan.buildings[0].id});
  const cut=document.getElementById('piece-card').querySelector('[name="lawn_cut"]');assert.ok(cut);
  cut.value='.8';await fire(cut,'input');cards.draw();
  assert.equal(cut.value,'0.8');assert.equal(sent.length,0);assert.equal(previews.at(-1).site.look.lawn.cut,.8);
  await fire(cut,'change');await cards.queue(async()=>{});cards.draw();
  assert.equal(sent.length,1);assert.equal(cut.value,'0.8');
  plan=structuredClone(plan);delete plan.site.look;cards.draw();assert.equal(cut.value,'0.33');
 }finally{cards.dispose();}
});
await test('local merging clearing replacing and batches keep the source private',()=>{
 const p={buildings:[],site:{look:{lawn:{cut:.5,scale:1},water:{waves:.7}}}},saved=structuredClone(p);
 let r=applyLocal(p,{op:'set_yard_look',part:'lawn',values:{cut:null,density:100}}).plan;
 assert.deepEqual(r.site.look,{lawn:{width_mm:3,blades_per_sqft:5000},water:{waves:.7}});assert.deepEqual(p,saved);
 r=applyLocal(r,{op:'batch',ops:[{op:'set_yard_look',part:'lawn',replace:true,values:{}},{op:'set_yard_look',part:'water',values:{waves:null}}]}).plan;assert.equal(r.site.look,undefined);
 for(const operation of [{op:'set_yard_look',part:'roof',values:{}},{op:'set_yard_look',part:'lawn',values:{unknown:null}},
  {op:'set_yard_look',part:'lawn',values:{cut:'tall'}},{op:'set_yard_look',part:'lawn',values:null}])assert.equal(applyLocal(p,operation),null);
 assert.equal(applyLocal(p,{op:'batch',ops:[{op:'set_yard_look',part:'lawn',values:{cut:.8}},
  {op:'set_yard_look',part:'water',values:{unknown:1}}]}),null);assert.deepEqual(p,saved);
});
await test('local replace requires a boolean and refuses batches atomically',()=>{
 const p={buildings:[],site:{look:{lawn:{cut:.5,seed:42}}}},saved=structuredClone(p);
 for(const replace of ['false','true','',0,1,null,[],{},undefined]){
  const operation={op:'set_yard_look',part:'lawn',replace,values:{}};
  assert.equal(applyLocal(p,operation),null);
  assert.equal(applyLocal(p,{op:'batch',ops:[{op:'set_yard_look',part:'water',values:{waves:.8}},operation]}),null);
  assert.deepEqual(p,saved);
 }
 assert.deepEqual(applyLocal(p,{op:'set_yard_look',part:'lawn',replace:false,values:{scale:1.5}}).plan.site.look.lawn,{cut:.5,seed:42,width_mm:4.5});
 assert.equal(applyLocal(p,{op:'set_yard_look',part:'lawn',replace:true,values:{}}).plan.site.look,undefined);
 assert.deepEqual(p,saved);
});
await test('mounted view applies look after builds reuse and live preview without changing saved plan',async()=>{
 const {mountTwin}=await import(file('static/twin/twin_view.js'));const host=new Element(),shell=new Element();shell.className='editor-shell';shell.append(host);
 const p=structuredClone(input.plan);p.site.look={lawn:{cut:.66}};
 const view=await mountTwin(host,{plan:p,kit:{materials:{}},tier:'low',bake:false});
 try{
  const vector=()=>view.scene.getObjectByName('test-yard').children[0].material.userData.grassUniforms.grassLook.value.toArray();
  assert.equal(vector()[0],2);const preview=structuredClone(p);preview.site.look.lawn={cut:.99,width_mm:4.5};view.previewYardLook(preview);
  assert.deepEqual(vector(),[3,widthGain(grassSpecies(),4.5),1,1]);assert.equal(view.plan.site.look.lawn.cut,.66);
  await view.rebuild(p,{preserveYard:true});assert.equal(vector()[0],2);assert.equal(view.grassDensityBudget(),null);
  const settled=structuredClone(p);settled.site.look.lawn.cut=.99;await view.settle(settled);assert.equal(vector()[0],3);
 }finally{view.dispose();}
});
await test('look never changes the bake geometry key',async()=>{
 const {authoredGeometry}=await import(file('static/twin/bake/geometry_key.js'));
 const p=structuredClone(input.plan),before=JSON.stringify(authoredGeometry(p));p.site.look={lawn:{seed:23,blades_per_sqft:240},water:{waves:.9}};
 assert.equal(JSON.stringify(authoredGeometry(p)),before);
});
await test('mounted grass blade-only saves preserve shadows and reflections while tint and water invalidate',async()=>{
 const {mountTwin}=await import(file('static/twin/twin_view.js'));
 let plan=structuredClone(input.plan);
 const view=await mountTwin(new Element(),{plan,kit:{materials:{}},tier:'high',bake:false});
 try{
  // Let the synthetic star catalogue finish its startup sky invalidation.
  await new Promise(resolve=>setTimeout(resolve,0));
  const sun=view.scene.getObjectByName('real-sun');
  const requestCount=()=>globalThis.reflectionRequests.get(view.scene)||0;
  for(const values of [{blades_near_ft:9.2,blades_far_ft:13.8},{blades_per_sqft:300},{width_mm:4.5},{cut:.5}]){
   const next=applyLocal(plan,{op:'set_yard_look',part:'lawn',values}).plan;
   sun.shadow.needsUpdate=false;const requests=requestCount();
   const result=await view.settle(next);assert.ok(['patch','deform'].includes(result.path));
   assert.equal(sun.shadow.needsUpdate,false,JSON.stringify(values));
   assert.equal(requestCount(),requests,'grass blades do not invalidate reflections');plan=next;
  }
  for(const [part,values] of [['lawn',{tint:'#123456',tint_amount:.5}],['water',{waves:.8}]]){
   const next=applyLocal(plan,{op:'set_yard_look',part,values}).plan;
   sun.shadow.needsUpdate=false;const requests=requestCount();
   await view.settle(next);assert.equal(sun.shadow.needsUpdate,true);
   assert.ok(requestCount()>requests,'ground tint and water still invalidate reflections');plan=next;
  }
 }finally{view.dispose();}
});
finish();
"""

if __name__ == '__main__':
    plan = json.loads((ROOT / 'tests/fixtures/twin_poolhouse.plan.json').read_text(encoding='utf-8'))
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'plan': plan})
    print(output)
    sys.exit(code or 0)
