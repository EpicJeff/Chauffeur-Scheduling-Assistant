"""Bathroom tool, mounted card and atomic mirror light operations."""
import json
import sys
from pathlib import Path
from twin_editor_dom import run_node
from test_twin_builtins_editor_js import DRIVER as BUILTINS_DRIVER
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
DRIVER=BUILTINS_DRIVER.split("await test(")[0]+r"""
const bathPlan=()=>{const p=roomPlan();p.buildings[0].runs=[{id:'run:0',kind:'bath',host:{wall:'middle',side:'left'},at:8,elements:[{type:'vanity',width_in:60}]}];return p;};
// The normal editor sends unsupported fixture ops to the server. This mounted
// rig supplies the server answer; contract/edit parity tests validate it in Python.
function fixtureServer(h){
 h.setOnOp(async operation=>{
  const apply=(p,o)=>{
   if(o.op==='batch'){for(const child of o.ops)p=apply(p,child);return p;}
   if(['add_light_fixture','delete_light_fixture','update_light_fixture'].includes(o.op)){
    p=structuredClone(p);p.light_fixtures||={};const rows=p.light_fixtures[o.entity_id]||=[];
    if(o.op==='add_light_fixture')rows.push(structuredClone(o.fixture));
    else if(o.op==='delete_light_fixture'){p.light_fixtures[o.entity_id]=rows.filter(f=>f.id!==o.id);if(!p.light_fixtures[o.entity_id].length)delete p.light_fixtures[o.entity_id];}
    else Object.assign(rows.find(f=>f.id===o.id),o.change);
    return p;
   }
   return applyLocal(p,o).plan;
  };
  await h.setPlan(apply(h.getPlan(),operation));h.tools.refresh();
 });
}
await test('Task57 shower bench and fixtures card uses actual edits and model slots',async()=>{
 for(const type of ['shower','tub','vanity','toilet']){
  const p=bathPlan();p.buildings[0].runs[0].elements=[{type}];const h=await mountRealEditor(p);try{
   h.tools.select({pieceId:'run:0',buildingId:'demo'});
   assert.equal(!!card().querySelector('[aria-label="Element 1 Bench"]'),type==='shower');
   assert.equal(!!card().querySelector('[aria-label="Element 1 Fixtures"]'),type==='shower');
   if(type!=='shower')continue;
   const el=()=>h.getPlan().buildings[0].runs[0].elements[0];
   assert.ok(!card().querySelector('[aria-label="Element 1 Bench depth (in)"]'));
   await change('Element 1 Bench','back');assert.deepEqual(el().bench,{wall:'back'});
   await change('Element 1 Bench depth (in)',20);await change('Element 1 Bench height (in)',20);assert.deepEqual(el().bench,{wall:'back',depth_in:20,height_in:20});
   await change('Element 1 Bench depth (in)',15);await change('Element 1 Bench height (in)',18);assert.deepEqual(el().bench,{wall:'back'});
   await change('Element 1 Bench','none');assert.ok(!el().bench);assert.ok(!card().querySelector('[aria-label="Element 1 Bench height (in)"]'));
   await press('Add fixture');assert.deepEqual(el().fixtures,[{kind:'head',wall:'back'}]);
   await change('Element 1 Fixture 1 Wall','left');await change('Element 1 Fixture 1 Position (in)',12);assert.equal(el().fixtures[0].at_in,12);
   assert.ok([...card().querySelectorAll('[data-run-fit] [data-danger]')].some(p=>p.textContent==='A fixture needs a tiled wall; that side is glass.'));
   await change('Element 1 Fixture 1 Position (in)','');assert.ok(!('at_in' in el().fixtures[0]));
   fire(card().querySelector('[data-library-slot="Fixture 1 model"]'),'chf-library-slot-drag',{detail:{phase:'drop',entry:{id:'demo-fixture',kind:'model'}}});await flush();assert.equal(el().fixtures[0].model,'demo-fixture');
   await change('Element 1 Add fixture kind','rain');await press('Add fixture');assert.equal(el().fixtures[1].wall,'ceiling');
   assert.deepEqual([...card().querySelector('[aria-label="Element 1 Fixture 2 Wall"]').children].map(o=>o.value),['ceiling']);
   await press('Remove fixture',card().querySelector('[aria-label="Element 1 Fixture 1"]'));assert.deepEqual(el().fixtures,[{kind:'rain',wall:'ceiling'}]);
   for(let i=1;i<6;i++)await press('Add fixture');assert.equal(el().fixtures.length,6);assert.ok([...card().querySelectorAll('button')].find(b=>b.textContent==='Add fixture').disabled);
   await change('Element 1 Bench','back');await change('Element 1 type','toilet');assert.ok(!el().fixtures&&!el().bench);
  }finally{h.dispose();}
 }
});
await test('Task50 shower controls only where applicable',async()=>{
 for(const e of [{type:'shower',variant:'walk_in'},{type:'shower'},{type:'tub',shower:'glass'},{type:'tub',shower:'head'},{type:'vanity'}]){
  const p=bathPlan();p.buildings[0].runs[0].elements=[e];const h=await mountRealEditor(p);try{
   h.tools.select({pieceId:'run:0',buildingId:'demo'});
   const wet=e.type==='shower'||e.type==='tub'&&e.shower==='glass',walk=e.variant==='walk_in';
   assert.equal(!!card().querySelector('[aria-label="Element 1 Tile top"]'),wet);
   assert.equal(!!card().querySelector('[aria-label="Element 1 Tile trim"]'),wet);
   if(e.type!=='vanity')assert.equal(!!card().querySelector('[aria-label="Element 1 Frame"]'),wet);
   assert.equal(!!card().querySelector('[aria-label="Element 1 Front"]'),walk);
   assert.equal(!!card().querySelector('[data-material-slot="Shower floor"]'),e.type==='shower');assert.equal(!!card().querySelector('[data-material-slot="Frame"]'),wet);
   if(wet){
    assert.deepEqual([...card().querySelector('[aria-label="Element 1 Frame"]').children].map(o=>o.textContent),['Frameless','Semi-frameless','Framed']);
    assert.deepEqual([...card().querySelector('[aria-label="Element 1 Tile trim"]').children].map(o=>o.textContent),['Bullnose','Metal','None']);
    await change('Element 1 Tile top','glass');await change('Element 1 Frame','semi');await change('Element 1 Tile trim','metal');
    const el=()=>h.getPlan().buildings[0].runs[0].elements[0];assert.equal(el().frame,'semi');assert.equal(el().trim,'metal');
    await change('Element 1 Tile trim','bullnose');assert.ok(!('trim' in el()));await change('Element 1 Tile trim','none');assert.equal(el().trim,'none');await change('Element 1 Tile trim','metal');
    await change('Element 1 Frame','framed');assert.equal(el().tile_top,'glass');assert.equal(el().frame,'framed');
    if(e.type==='tub'){await change('Element 1 Shower','head');for(const k of ['tile_top','frame','trim'])assert.ok(!(k in el()));await change('Element 1 Shower','glass');await change('Element 1 Tile trim','metal');await change('Element 1 variant','drop_in');assert.ok(!('trim' in el()));}
    else {await change('Element 1 type','toilet');for(const k of ['tile_top','frame','trim'])assert.ok(!(k in el()));await change('Element 1 type','shower');if(walk)await change('Element 1 variant','walk_in');}
   }
   if(walk){await change('Element 1 Front','door');await change('Element 1 variant','alcove');assert.ok(!h.getPlan().buildings[0].runs[0].elements[0].front);}
  }finally{h.dispose();}
 }
 const p=roomPlan();p.buildings[0].runs=[{id:'run:0',kind:'bath_floor',host:{floor:'left'},at:[5,8],elements:[{type:'freestanding_tub'}]}];const h=await mountRealEditor(p);try{h.tools.select({pieceId:'run:0',buildingId:'demo'});await change('Filler','back');assert.equal(h.getPlan().buildings[0].runs[0].elements[0].filler,'back');}finally{h.dispose();}
});
await test('Freestanding tub tool, card, labels and shared floor transforms',async()=>{
 const p=roomPlan();p.buildings[0].runs=[{id:'run:0',kind:'bath_floor',host:{floor:'left'},at:[5,8],elements:[{type:'freestanding_tub'}]}];
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  assert.equal(card().querySelector('h3').textContent,'Tub');assert.equal(sceneRows(h.getPlan()).find(r=>r.id==='run:0').name,'Tub');
  const {propertyPath}=await import(file('static/twin/editor/dock.js'));assert.equal(propertyPath(findPiece(h.getPlan(),'run:0','demo')).crumbs.at(-1),'Tub');
  const run=()=>h.getPlan().buildings[0].runs[0];
  await change('Width (in)',72);await change('Shape','slipper');await change('Filler','right');await change('Rotation (degrees)',397);
  assert.deepEqual(run().elements,[{type:'freestanding_tub',width_in:72,variant:'slipper',filler:'right'}]);assert.equal(run().rotation,37);
  for(const [name,key] of [['Tub model','model'],['Filler model','faucet_model']]){fire(card().querySelector(`[data-library-slot="${name}"]`),'chf-library-slot-drag',{detail:{phase:'drop',entry:{id:'demo-tub',kind:'model'}}});await flush();assert.equal(run().elements[0][key],'demo-tub');}
  await change('Filler','none');assert.equal(card().querySelector('[data-library-slot="Filler model"]'),null);assert.ok(card().querySelector('[data-library-slot="Tub model"]'));
  assert.equal(run().elements[0].faucet_model,'demo-tub','retain the model for a later filler choice');
  await change('Filler','left');assert.ok(card().querySelector('[data-library-slot="Filler model"]'));assert.equal(run().elements[0].faucet_model,'demo-tub');
  for(const name of ['Fixture','Hardware']){const slot=card().querySelector(`[data-material-slot="${name}"]`);assert.ok(slot);fire(slot,'chf-library-slot-drag',{detail:{phase:'drop',entry:{id:'porch_brick',kind:'material',name:'Brick'}}});await flush();assert.deepEqual(run().materials[name.toLowerCase()],{id:'porch_brick'});}
  assert.equal(card().querySelector('[aria-label="Faces"]'),null);assert.ok(card().querySelector('[data-run-cost]').textContent.includes('triangles'));
  const {transformCaps,transformOperation}=await import(file('static/twin/editor/transform_caps.js'));
  // Execute the same toolbar move and vertical rotation used by islands.
  const ref={kind:'run',id:'run:0',building:'demo'},caps=transformCaps(h.getPlan(),ref);
  assert.deepEqual(caps.move,{x:true,y:true,z:false});assert.deepEqual(caps.rotate,{x:false,y:false,z:true});
  assert.deepEqual(transformOperation(h.getPlan(),ref,{move:[1,-1,0]}).at,[6,7]);assert.equal(transformOperation(h.getPlan(),ref,{rotate:{axis:'z',deg:15}}).rotation,52);
  const handles=createHandles({view:h.view,getPlan:h.getPlan,getSelection:()=>ref,canEdit:()=>true,drag:{},signal:h.abort.signal,onCommit(){}});assert.equal(handles.handles().filter(x=>x.kind.startsWith('run_')).length,0);

  let prompt;const saved=window.promptConfirm;window.promptConfirm=async(...args)=>{prompt=args;return false;};
  try{await press('Delete');assert.equal(prompt[0],'Delete this tub?');assert.equal(prompt[1],'Undo restores the tub.');}finally{window.promptConfirm=saved;}
 }finally{h.dispose();}
 const h2=await mountRealEditor(roomPlan());let draw;try{
  h2.view.setPlanCamera('demo:ground');h2.view.setView('demo:ground');
  draw=createDraw({view:h2.view,tools:h2.tools,getPlan:h2.getPlan,canEdit:()=>true,signal:h2.abort.signal,visibility:h2.visibility,panel:{message(){}},gesture:fn=>fn(),op:async o=>{h2.ops.push(o);await h2.setPlan(applyLocal(h2.getPlan(),o).plan);h2.tools.refresh();},surfaceAt:(event,options)=>h2.library.surfaceAt(event,{...options,modelParts:false})});
  document.getElementById('rail-add-bath-floor').click();await flush();assert.equal(document.getElementById('draw-note').textContent,'Click a bathroom floor where the tub goes.');
  const [clientX,clientY]=h2.view.screenOfFloor(5,8,'demo:ground',.5),event={clientX,clientY,pointerId:9};draw.pointerDown(event);draw.pointerUp(event,false);await flush();
  assert.equal(h2.ops.at(-1).kind,'bath_floor');assert.deepEqual(h2.getPlan().buildings[0].runs[0].elements,[{type:'freestanding_tub'}]);assert.equal(card().querySelector('h3').textContent,'Tub');
 }finally{draw?.cancel();h2.dispose();}
});
await test('Bathroom tool, menu, hint, pressed state, wall and all presets',async()=>{
 const html=readFileSync(new URL(file('templates/house_editor.html')),'utf8');assert.ok(html.includes("tool_button('add-bath', 'Bathroom')"));
 for(const [preset,label] of [['single_vanity','Single vanity'],['double_vanity','Double vanity'],['vanity_tower','Vanity and tower'],['toilet','Toilet'],['alcove_tub','Alcove tub'],['walk_in_shower','Walk-in shower'],['tub_shower','Tub and shower']]){
  const h=await mountRealEditor(roomPlan());let draw;try{
   const menu=document.createElement('details');menu.id='editor-structure-menu';const summary=document.createElement('summary');menu.append(summary,document.getElementById('rail-add-bath'));document.body.append(menu);
   h.view.setPlanCamera('demo:ground');h.view.setView('demo:ground');
   draw=createDraw({view:h.view,tools:h.tools,getPlan:h.getPlan,canEdit:()=>true,signal:h.abort.signal,visibility:h.visibility,panel:{message(){}},gesture:fn=>fn(),
    op:async o=>{h.ops.push(o);await h.setPlan(applyLocal(h.getPlan(),o).plan);h.tools.refresh();},
    surfaceAt:()=>({kind:'wall',piece:h.getPlan().buildings[0].walls.find(w=>w.id==='middle'),building:h.getPlan().buildings[0],side:'left',point:[10,8,4]})});
   document.getElementById('rail-add-bath').click();await flush();assert.equal(summary.getAttribute('aria-pressed'),'true');
   assert.equal(document.getElementById('rail-add-bath').getAttribute('aria-pressed'),'true');
   assert.equal(document.getElementById('draw-note').textContent,'Click a wall inside a room where the bathroom goes.');
   const [clientX,clientY]=h.view.screenOfFloor(10,8,'demo:ground');
   const place=async()=>{draw.pointerDown({pointerId:9,clientX,clientY});draw.pointerUp({pointerId:9,clientX,clientY},false);await flush();};
   await place();assert.ok(document.getElementById('bath-preset-picker'));fire(document.body,'keydown',{key:'Escape'});await flush();assert.equal(document.querySelector('#bath-preset-picker'),null);assert.equal(h.ops.length,0);
   await place();await press(label,document.getElementById('bath-preset-picker'));
   assert.equal(h.ops.length,1);assert.equal(h.ops[0].kind,'bath');assert.equal(h.ops[0].preset,preset);assert.equal(h.getPlan().buildings[0].runs.length,1);
   assert.equal(h.tools.selected().pieceId,'run:0');assert.equal(document.activeElement.id,'rail-add-bath');
  }finally{draw?.cancel();h.dispose();}
 }
});
await test('Bathroom labels, every card setting, models, materials and scene row',async()=>{
 const h=await mountRealEditor(bathPlan());try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  assert.equal(card().querySelector('h3').textContent,'Bathroom');assert.equal(sceneRows(h.getPlan()).find(r=>r.id==='run:0').name,'Bathroom');
  const {propertyPath}=await import(file('static/twin/editor/dock.js'));assert.equal(propertyPath(findPiece(h.getPlan(),'run:0','demo')).crumbs.at(-1),'Bathroom');
  for(const [label,key,value] of [['Counter height (in)','counter_in',36],['Depth (in)','depth_in',22]]){await change(label,value);assert.equal(h.getPlan().buildings[0].runs[0][key],value);}
  for(const [label,key,value] of [['Uppers bottom (in)','bottom_in',44],['Uppers top (in)','top_in',90]]){await change(label,value);assert.equal(h.getPlan().buildings[0].runs[0].uppers[key],value);}
  const run=()=>h.getPlan().buildings[0].runs[0],el=()=>run().elements[0];
  for(const [label,key,value] of [['Door','door','slab'],['Hardware','hardware','knob'],['Toe kick','toe_kick',false]]){await change(label,value);assert.equal(run().style[key],value);}
  for(const name of ['Box','Doors','Counter','Hardware','Fixture','Mirror','Tile']){
   const slot=card().querySelector(`[data-material-slot="${name}"]`);assert.ok(slot,name);
   const count=h.ops.length;fire(slot,'chf-library-slot-drag',{detail:{phase:'drop',entry:{id:'porch_brick',kind:'material',name:'Brick'}}});await flush();
   assert.equal(h.ops.length,count+1);assert.deepEqual(h.getPlan().buildings[0].runs[0].materials[name.toLowerCase()],{id:'porch_brick'});
  }
  assert.ok(card().querySelector('[data-run-cost]').textContent.includes('triangles'));
  await change('Element 1 Sinks',2);assert.equal(el().sinks,2);
  await change('Element 1 variant','floating');assert.equal(el().variant,'floating');
  await change('Element 1 Frame','framed');assert.equal(el().upper.frame,'framed');
  await change('Element 1 Width (in)',48);assert.equal(el().upper.width_in,48);
  await change('Element 1 Height (in)',30);assert.equal(el().upper.height_in,30);
  assert.ok(card().textContent.includes('Basin model'));assert.ok(card().textContent.includes('Faucet model'));assert.ok(card().textContent.includes('Mirror model'));
  for(const [label,key] of [['Basin model','model'],['Faucet model','faucet_model'],['Mirror model','upper']]){
   const count=h.ops.length;fire(card().querySelector(`[data-library-slot="${label}"]`),'chf-library-slot-drag',{detail:{phase:'drop',entry:{id:'demo-model',kind:'model'}}});await flush();
   assert.equal(h.ops.length,count+1);assert.equal(key==='upper'?el().upper.model:el()[key],'demo-model');
  }
  await change('Element 1 upper','medicine');await change('Element 1 Mount','recessed');assert.equal(el().upper.mount,'recessed');
  fire(card().querySelector('[data-library-slot="Medicine cabinet model"]'),'chf-library-slot-drag',{detail:{phase:'drop',entry:{id:'demo-model',kind:'model'}}});await flush();
  assert.equal(el().upper.type,'medicine');assert.equal(el().upper.model,'demo-model');
  await change('Element 1 Width (in)',22);await change('Element 1 Height (in)',28);assert.equal(el().upper.width_in,22);assert.equal(el().upper.height_in,28);
  for(const type of ['vessel_vanity','drawers','tower','knee','filler','vanity']){await change('Element 1 type',type);assert.equal(el().type,type);assert.ok(!el().sinks,'type switch removes sink count');}
  await press('Add element');assert.equal(run().elements.length,2);await change('Element 2 width (in)',24);assert.equal(run().elements[1].width_in,24);
  await press('Move left',card().querySelector('[data-run-element="1"]'));assert.equal(run().elements[0].width_in,24);
  await press('Remove',card().querySelector('[data-run-element="1"]'));assert.equal(run().elements.length,1);
 }finally{h.dispose();}
});
await test('Wet fixture controls save canonical fields and expose Library models and Tile',async()=>{
 const h=await mountRealEditor(bathPlan());try{
  fixtureServer(h);h.tools.select({pieceId:'run:0',buildingId:'demo'});
  const run=()=>h.getPlan().buildings[0].runs[0];
  const pick=async(label,key)=>{fire(card().querySelector(`[data-library-slot="${label}"]`),'chf-library-slot-drag',{detail:{phase:'drop',entry:{id:'wet-model',kind:'model'}}});await flush();assert.equal(run().elements[0][key],'wet-model');};
  await change('Element 1 type','tub');await change('Element 1 Depth (in)',32);await change('Element 1 Shower','glass');
  assert.deepEqual(run().elements[0],{type:'tub',depth_in:32,shower:'glass'});
  assert.ok(card().textContent.includes('Tub model'));assert.ok(card().textContent.includes('Spout model'));assert.ok(card().textContent.includes('Tile'));
  await pick('Tub model','model');await pick('Spout model','faucet_model');
  await change('Element 1 variant','drop_in');assert.equal(run().elements[0].shower,undefined);
  await change('Element 1 type','shower');await change('Element 1 variant','walk_in');await change('Element 1 Glass side','right');
  assert.deepEqual(run().elements[0],{type:'shower',variant:'walk_in',glass_side:'right'});assert.ok(card().textContent.includes('Shower head model'));await pick('Shower head model','model');
  await change('Element 1 Glass side','left');assert.equal(run().elements[0].glass_side,undefined);
  await change('Element 1 variant','alcove');assert.equal(card().querySelector('[aria-label="Element 1 Glass side"]'),null);
  await change('Element 1 type','toilet');await change('Element 1 variant','wall_hung');assert.equal(run().elements[0].variant,'wall_hung');assert.ok(card().textContent.includes('Toilet model'));await pick('Toilet model','model');
  assert.equal(card().querySelector('[aria-label="Element 1 Sinks"]'),null);
 }finally{h.dispose();}
});
for(const direction of ['right','left'])await test(`Moving a lit vanity ${direction} preserves its lights without a prompt or re-place`,async()=>{
 const p=roomPlan(),b=p.buildings[0];b.runs=[];
 const {applyRunOperation}=await import(file('static/twin/kitchen_runs.js'));
 assert.equal(applyRunOperation(b,{op:'add_run',kind:'bath',wall:'middle',side:'left',at:8,preset:'vanity_tower'}),null);
 if(direction==='left')b.runs[0].elements.reverse();
 const index=direction==='right'?0:1,h=await mountRealEditor(p);const prompt=window.promptChoice;
 try{
  fixtureServer(h);h.tools.select({pieceId:'run:0',buildingId:'demo'});
  await press('Sconces',card().querySelector(`[data-run-element="${index}"]`));
  const before=structuredClone(h.getPlan()),lights=before.buildings[0].runs[0].elements[index].upper.lights,n=h.ops.length;let asked=0;
  window.promptChoice=async()=>{asked++;return 'keep';};
  await press(`Move ${direction}`,card().querySelector(`[data-run-element="${index}"]`));
  const run=h.getPlan().buildings[0].runs[0];
  assert.equal(asked,0);assert.deepEqual(run.elements.map(e=>e.type),direction==='right'?['tower','vanity']:['vanity','tower']);
  assert.deepEqual(run.elements[1-index].upper.lights,lights);
  const {mirrorFixtures}=await import(file('static/twin/editor/bath_lights.js'));
  const plan=h.getPlan(),building=plan.buildings[0];
  assert.deepEqual(plan.light_fixtures[lights.entity],mirrorFixtures(plan,building,run,1-index).map((f,i)=>({...f,id:lights.ids[i]})));
  assert.equal(h.ops.length,n+1);assert.equal(h.ops.at(-1).op,'update_run');
 }finally{window.promptChoice=prompt;h.dispose();}
});
for(const style of ['sconces','bar','pendants'])await test(`Mirror ${style}: exact positions, entity, anchors, re-place and remove in one step`,async()=>{
 const h=await mountRealEditor(bathPlan());try{
  fixtureServer(h);h.tools.select({pieceId:'run:0',buildingId:'demo'});
  const input=card().querySelector('[aria-label="Element 1 Light entity"]');assert.equal(input.value,'light.left_vanity');input.value='light.invented_vanity';
  const before=h.ops.length;await press({sconces:'Sconces',bar:'Bar',pendants:'Pendants'}[style]);assert.equal(h.ops.length,before+1);assert.equal(h.ops.at(-1).op,'batch');
  const p=h.getPlan(),b=p.buildings[0],r=b.runs[0],u=r.elements[0].upper;
  assert.equal(u.lights.style,style);assert.equal(u.lights.entity,'light.invented_vanity');
  const rows=p.light_fixtures[u.lights.entity];assert.equal(rows.length,style==='sconces'?2:1);assert.deepEqual(u.lights.ids,rows.map(f=>f.id));
  const {buildingBase}=await import(file('static/twin/twin_ground.js'));const {runFrame,kitchenRun}=await import(file('static/twin/kitchen_runs.js'));const f=runFrame(b,r),e=kitchenRun(r).elements[0],centre=(f.elements[0].lo_ft+f.elements[0].hi_ft)/2,w=e.upper.width_in/12,top=(40+36)/12;
  const expected=style==='bar'?[[centre,top+3/12,0]]:style==='pendants'?[[centre,8.5,10/12]]:[-1,1].map(sign=>[centre+sign*(w/2-4/12),58/12,.25/12]);
  const points=rows.map(v=>v.at);
  // This fixture's wall is x=10, facing left (west), room floor zero.
  for(let i=0;i<points.length;i++){near(points[i][0],10-b.walls.find(w=>w.id==='middle').thickness/2-expected[i][2],.01);near(points[i][1],expected[i][0],.01);near(points[i][2],buildingBase(p,b)+f.floor+expected[i][1],.01);}
  for(const row of rows){assert.equal(row.shape,'model');assert.equal(row.model,{sconces:'house_sconce',bar:'house_vanity_bar',pendants:'house_pendant'}[style]);for(const anchor of row.anchors||[row.anchor]){assert.equal(anchor.host.kind,'wall');assert.equal(anchor.host.id,'middle');assert.equal(anchor.host.building,'demo');}}
  if(style==='bar')assert.deepEqual(rows[0].scale_axes,[(w-4/12)/2,1,1]);
  if(style==='pendants'){assert.deepEqual(rows[0].mount_normal,[0,0,-1]);near(rows[0].pendant_drop_ft,2.5,.01);}
  assert.ok(card().textContent.includes('Lights follow the mirror. Re-place lights resets them.'));
  const moved=structuredClone(p);moved.buildings[0].runs[0].at+=1;await h.setPlan(moved);h.tools.refresh();const n=h.ops.length;
  await press('Re-place lights');assert.equal(h.ops.length,n+1);assert.equal(h.ops.at(-1).op,'batch');const movedRows=h.getPlan().light_fixtures[u.lights.entity];
  const movedPoints=movedRows.map(v=>v.at);for(let i=0;i<points.length;i++)near(movedPoints[i][1],points[i][1]+1,.01);
  // A manually removed fixture is harmless on Re-place and Remove.
  const missing=structuredClone(h.getPlan());missing.light_fixtures[u.lights.entity].shift();await h.setPlan(missing);h.tools.refresh();
  await press('Re-place lights');await press('Remove lights');assert.equal(h.ops.at(-1).op,'batch');assert.ok(!h.getPlan().light_fixtures[u.lights.entity]?.length);assert.ok(!h.getPlan().buildings[0].runs[0].elements[0].upper?.lights);
 }finally{h.dispose();}
});
for(const keep of [true,false])await test(`Delete Bathroom ${keep?'keeps':'deletes'} mirror lights atomically`,async()=>{
 const h=await mountRealEditor(bathPlan());try{
  fixtureServer(h);h.tools.select({pieceId:'run:0',buildingId:'demo'});await press('Sconces');const entity=h.getPlan().buildings[0].runs[0].elements[0].upper.lights.entity;
  window.promptChoice=async(title,body,choices)=>{assert.equal(title,'Keep its lights?');assert.deepEqual(choices.map(c=>c.label),['Keep','Delete']);return keep?'keep':'delete';};
  const n=h.ops.length;await press('Delete');assert.equal(h.ops.length,n+1);assert.equal(h.getPlan().buildings[0].runs.length,0);assert.equal(!!h.getPlan().light_fixtures[entity]?.length,keep);
  assert.deepEqual(h.confirms.at(-1),['Delete this bathroom?','Undo restores the bathroom.','Delete','Cancel']);if(!keep)assert.equal(h.ops.at(-1).op,'batch');
 }finally{h.dispose();}
});
for(const keep of [true,false])await test(`Multi-delete bathrooms ${keep?'keeps':'deletes'} shared light ids once`,async()=>{
 const h=await mountRealEditor(bathPlan());try{
  fixtureServer(h);h.tools.select({pieceId:'run:0',buildingId:'demo'});await press('Sconces');
  const p=structuredClone(h.getPlan()),entity=p.buildings[0].runs[0].elements[0].upper.lights.entity;
  p.buildings[0].runs.push({...structuredClone(p.buildings[0].runs[0]),id:'run:1',at:14});await h.setPlan(p);h.tools.refresh();
  const {selectionSummary}=await import(file('static/twin/editor/selection_card.js'));
  const refs=p.buildings[0].runs.map(r=>({pieceId:r.id,buildingId:'demo',kind:'run'}));assert.equal(selectionSummary(p,refs)[0].kind,'bath');
  window.promptChoice=async()=>keep?'keep':'delete';h.tools.selectionStore.set(refs);const n=h.ops.length;
  fire(document.body,'keydown',{key:'Delete'});await flush();assert.equal(h.ops.length,n+1);assert.equal(h.ops.at(-1).op,'batch');
  assert.equal(h.confirms.at(-1)[0],'Delete 2 selected bathrooms?');assert.equal(h.getPlan().buildings[0].runs.length,0);assert.equal(!!h.getPlan().light_fixtures[entity]?.length,keep);
  if(!keep)assert.equal(h.ops.at(-1).ops.filter(o=>o.op==='delete_light_fixture').length,2);
 }finally{h.dispose();}
});
await test('Changing a light style replaces fixtures in one batch, and cancelling Keep leaves the bathroom',async()=>{
 const h=await mountRealEditor(bathPlan());try{
  fixtureServer(h);h.tools.select({pieceId:'run:0',buildingId:'demo'});assert.equal(card().querySelector('[aria-label="Element 1 House light"]'),null);
  await press('Sconces');const old=h.getPlan().buildings[0].runs[0].elements[0].upper.lights.ids;const n=h.ops.length;
  await press('Bar');assert.equal(h.ops.length,n+1);assert.equal(h.ops.at(-1).ops.filter(o=>o.op==='delete_light_fixture').length,2);
  const lights=h.getPlan().buildings[0].runs[0].elements[0].upper.lights,rows=h.getPlan().light_fixtures[lights.entity];assert.equal(rows.length,1);assert.ok(!old.includes(rows[0].id));
  window.promptChoice=async()=>null;const count=h.ops.length;await press('Delete');assert.equal(h.ops.length,count);assert.equal(h.getPlan().buildings[0].runs.length,1);
 }finally{h.dispose();}
});
await test('Light entity choices put room lights first and work without HA',async()=>{
 const {bathroomLightEntities}=await import(file('static/twin/editor/bath_lights.js'));
 const state={available:true,areas:[{area_id:'bath',name:'Bathroom'}],devices:[{entity_id:'light.a_other',area_id:'other'},{entities:['switch.bad',{entity_id:'light.z_room'}],area_id:'bath'}]};
 assert.deepEqual(bathroomLightEntities(state,{id:'bathroom',ha_area:'bath'},{id:'demo'}),['light.z_room','light.a_other']);
 assert.deepEqual(bathroomLightEntities(state,{id:'bathroom',ha_area:'Bathroom'},{id:'demo'}),['light.z_room','light.a_other']);
 assert.deepEqual(bathroomLightEntities({...state,available:false},{},{}),[]);assert.deepEqual(bathroomLightEntities(null,{},{}),[]);
 const withRegistry={...state,light_entities:[null,{entity_id:'light.zz_group',area_id:'bath'},{entity_id:'light.b_elsewhere',area_id:'other'},{entity_id:'light.c_state_only',area_id:null},{entity_id:'light.z_room',area_id:null}]};
 for(const ha_area of ['bath','Bathroom'])assert.deepEqual(bathroomLightEntities(withRegistry,{id:'bathroom',ha_area},{id:'demo'}),['light.z_room','light.zz_group','light.a_other','light.b_elsewhere','light.c_state_only']);
 const p=bathPlan();p.buildings[0].rooms.find(r=>r.id==='left').ha_area='bath';const h=await mountRealEditor(p);try{
  fixtureServer(h);h.tools.select({pieceId:'run:0',buildingId:'demo'});assert.equal(card().querySelector('[aria-label="Element 1 House light"]'),null);
  h.tools.haLink.state=()=>state;h.tools.refresh();
  const pick=card().querySelector('[aria-label="Element 1 House light"]');assert.ok(pick,'late HA catalogue redraws Bathroom card');
  assert.deepEqual([...pick.children].map(o=>o.value),['','light.z_room','light.a_other']);pick.value='light.z_room';fire(pick,'change');await press('Sconces');
  assert.equal(h.getPlan().buildings[0].runs[0].elements[0].upper.lights.entity,'light.z_room');
 }finally{h.dispose();}
});
await test('Clearance warning is amber, never danger, and a read-only card cannot save',async()=>{
 const p=bathPlan();p.buildings[0].walls.push({id:'obstacle',level:'ground',from:[6.1,0],to:[6.1,16],thickness:.4});
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});const fit=card().querySelector('[data-run-fit]');
  const warning=[...fit.querySelectorAll('p')].find(n=>n.textContent==='Under 21 in of space in front of the vanity.');assert.ok(warning);assert.equal(warning.dataset.danger,undefined);assert.equal(warning.dataset.warning,'');
 }finally{h.dispose();}
 const p2=bathPlan(),host=document.createElement('div');document.body.append(host);
 const {drawRunShelf}=await import(file('static/twin/editor/run_shelf.js'));
 drawRunShelf(host,{kind:'run',building:p2.buildings[0],piece:p2.buildings[0].runs[0]},{getPlan:()=>p2,getKit:()=>baseKit,canEdit:()=>false,queue:fn=>fn(),op:()=>{throw new Error('read-only saved');},report:e=>{throw e;}});
 assert.ok(host.querySelector('[aria-label="Counter height (in)"]').disabled);const sconces=[...host.querySelectorAll('button')].find(b=>b.textContent==='Sconces');assert.ok(sconces.disabled);fire(sconces,'click');await flush();host.remove();
});
for(const preset of ['single_vanity','double_vanity','vanity_tower'])for(const style of ['sconces','bar','pendants'])await test(`${preset} ${style} stays inside its element`,async()=>{
 const {mirrorFixtures}=await import(file('static/twin/editor/bath_lights.js'));
 const {applyRunOperation,runFrame,kitchenRun}=await import(file('static/twin/kitchen_runs.js'));
 const p=roomPlan(),b=p.buildings[0];b.runs=[];assert.equal(applyRunOperation(b,{op:'add_run',kind:'bath',wall:'middle',side:'left',at:8,preset}),null);
 const r=b.runs[0],f=runFrame(b,r),e=kitchenRun(r).elements[0],span=f.elements[0],centre=(span.lo_ft+span.hi_ft)/2;
 const fixtures=mirrorFixtures(p,b,r,0,style),points=fixtures.flatMap(v=>v.path||[v.at]);
 for(const at of points)assert.ok(at[1]>=span.lo_ft+3/12-1e-8&&at[1]<=span.hi_ft-3/12+1e-8,JSON.stringify({at,span}));
 if(style==='sconces')for(const [i,at] of points.entries()){
  near(at[1],centre+[-1,1][i]*(e.upper.width_in/2-4)/12,.0001);
  near(at[0],10-.2-.25/12,.0001);
 }
});
await test('Wall-end limits, outside sconces, glass clearance and both ceiling sources',async()=>{
 const {mirrorFixtures}=await import(file('static/twin/editor/bath_lights.js'));
 const {runFrame}=await import(file('static/twin/kitchen_runs.js'));
 const {buildingBase}=await import(file('static/twin/twin_ground.js'));
 const p=bathPlan(),b=p.buildings[0],r=b.runs[0];r.at=5;r.elements=[{type:'vanity',width_in:60,upper:{type:'mirror',width_in:60}}];
 let f=runFrame(b,r);for(const style of ['sconces','pendants'])for(const v of mirrorFixtures(p,b,r,0,style))assert.ok(v.at[1]>=Math.max(f.elements[0].lo_ft,f.line.start)+.25-1e-8);
 r.at=4.5;r.elements[0].upper.width_in=36;f=runFrame(b,r);
 const sconces=mirrorFixtures(p,b,r,0,'sconces');
 near(sconces[0].at[0],sconces[1].at[0],1e-8);
 near((sconces[0].at[1]+sconces[1].at[1])/2,(f.elements[0].lo_ft+f.elements[0].hi_ft)/2,1e-8);
 r.at=8;r.elements[0].upper={type:'mirror',width_in:24};
 for(const v of mirrorFixtures(p,b,r,0,'sconces'))near(v.at[0],10-.2,.0001);
 r.elements=[{type:'vanity',width_in:18,upper:{type:'mirror',width_in:18,frame:'framed'}}];
 for(const v of mirrorFixtures(p,b,r,0,'sconces'))near(v.at[0],10-.2-.25/12,.0001);
 r.elements=[{type:'vanity',width_in:60,upper:{type:'mirror',height_in:48}}];r.uppers={bottom_in:60};
 const room=runFrame(b,r).room,level=b.levels[0];level.ceiling=9;room.flat_ceiling=false;room.ceiling=12;
 for(const at of [mirrorFixtures(p,b,r,0,'bar')[0].at])near(at[2],buildingBase(p,b)+runFrame(b,r).floor+107/12,.0001);
 r.uppers.bottom_in=40;room.flat_ceiling=true;room.ceiling=7.5;level.ceiling=12;
 for(const at of [mirrorFixtures(p,b,r,0,'bar')[0].at])near(at[2],buildingBase(p,b)+runFrame(b,r).floor+87/12,.0001);
});
await test('Lights use the drawn mirror width after the element narrows',async()=>{
 const {mirrorFixtures}=await import(file('static/twin/editor/bath_lights.js'));
 const {runFrame}=await import(file('static/twin/kitchen_runs.js'));
 const p=bathPlan(),b=p.buildings[0],r=b.runs[0];
 // Fill shrinks a valid stored mirror to the available 30 in element span.
 const wall=b.walls.find(w=>w.id==='middle');delete wall.joints;wall.from=[10,3];wall.to=[10,5.5];
 r.fill=true;r.at=1;r.elements=[{type:'vanity',upper:{type:'mirror',width_in:36}}];
 const f=runFrame(b,r),span=f.elements[0],centre=(span.lo_ft+span.hi_ft)/2;
 for(const [i,v] of mirrorFixtures(p,b,r,0,'sconces').entries())near(v.at[1]-3,centre+[-1,1][i]*(30/2-4)/12,1e-8);
});
await test('HA link reads rebuild the tree only when used light names change',async()=>{
 const p=bathPlan();p.light_fixtures={'light.vanity':[{id:'named',ref:'absolute',shape:'point',at:[3,3,4]}]};
 const h=await mountRealEditor(p);try{
  let name='Vanity',unused='Other';
  h.tools.haLink.state=()=>({available:true,devices:[{entity_id:'light.vanity',attributes:{friendly_name:name}},{entity_id:'light.unused',name:unused}]});
  h.tools.haLink.refresh=async()=>h.tools.haLink.state();
  const tree=document.getElementById('scene-tree'),replace=tree.replaceChildren.bind(tree);let rebuilds=0;
  tree.replaceChildren=(...args)=>{rebuilds++;return replace(...args);};
  await h.tools.refreshLink();await h.tools.refreshLink();assert.equal(rebuilds,1);
  unused='Other renamed';await h.tools.refreshLink();assert.equal(rebuilds,1);
  name='Vanity renamed';await h.tools.refreshLink();assert.equal(rebuilds,2);
  assert.ok(tree.textContent.includes('Vanity renamed'));
  name=null;await h.tools.refreshLink();assert.equal(rebuilds,3);assert.ok(tree.textContent.includes('light.vanity'));
 }finally{h.dispose();}
});
await test('Mirror-preserving element type keeps light ownership without a question',async()=>{
 const h=await mountRealEditor(bathPlan());try{
  fixtureServer(h);h.tools.select({pieceId:'run:0',buildingId:'demo'});await press('Sconces');
  const before=structuredClone(h.getPlan()),lights=before.buildings[0].runs[0].elements[0].upper.lights;
  window.promptChoice=async()=>{throw new Error('mirror is still present');};
  const n=h.ops.length;await change('Element 1 type','vessel_vanity');
  const p=h.getPlan(),b=p.buildings[0],r=b.runs[0];assert.deepEqual(r.elements[0].upper.lights,lights);
  const {mirrorFixtures}=await import(file('static/twin/editor/bath_lights.js'));
  assert.deepEqual(p.light_fixtures[lights.entity],mirrorFixtures(p,b,r,0,lights.style).map((f,i)=>({...f,id:lights.ids[i]})));
  assert.equal(h.ops.length,n+1);assert.equal(h.ops.at(-1).op,'update_run');
 }finally{h.dispose();}
});
for(const path of ['upper','type','remove'])for(const choice of ['keep','delete',null])await test(`${path} mirror removal ${choice||'cancel'} preserves one undo step`,async()=>{
 const p=bathPlan();p.buildings[0].runs[0].elements.push({type:'tower',width_in:18});
 const h=await mountRealEditor(p);try{
  fixtureServer(h);h.tools.select({pieceId:'run:0',buildingId:'demo'});await press('Sconces');
  const before=structuredClone(h.getPlan()),n=h.ops.length;let asked=0;
  window.promptChoice=async(title,body,choices)=>{asked++;assert.equal(title,'Keep its lights?');assert.deepEqual(choices.map(c=>c.label),['Keep','Delete']);return choice;};
  if(path==='upper')await change('Element 1 upper','medicine');else if(path==='type')await change('Element 1 type','tower');else await press('Remove',card().querySelector('[data-run-element="0"]'));
  assert.equal(asked,1);assert.equal(h.ops.length,n+(choice?1:0));
  if(!choice){assert.deepEqual(h.getPlan(),before);return;}
  assert.ok(!h.getPlan().buildings[0].runs[0].elements[0].upper?.lights);
  if(choice==='keep')assert.deepEqual(h.getPlan().light_fixtures,before.light_fixtures);
  else {assert.equal(h.ops.at(-1).op,'batch');assert.equal(h.ops.at(-1).ops.filter(o=>o.op==='delete_light_fixture').length,2);assert.equal(h.ops.at(-1).ops.filter(o=>o.op==='update_run').length,1);assert.ok(!Object.keys(h.getPlan().light_fixtures).length);}
 }finally{h.dispose();}
});
await test('Delete lights uses edit when cards have no op callback',async()=>{
 const h=await mountRealEditor(bathPlan());let cards;try{
  fixtureServer(h);h.tools.select({pieceId:'run:0',buildingId:'demo'});await press('Sconces');const calls=[];
  const {createCards}=await import(file('static/twin/editor/cards.js'));
  cards=createCards({getPlan:h.getPlan,getKit:()=>baseKit,getLabel:()=> 'Bathroom',edit:async o=>calls.push(o),canEdit:()=>true,select:()=>{},setTool:()=>{}});
  cards.draw({pieceId:'run:0',buildingId:'demo'});window.promptChoice=async()=> 'delete';await cards.remove();
  assert.equal(calls.length,1);assert.equal(calls[0].op,'batch');assert.equal(calls[0].ops.filter(o=>o.op==='delete_light_fixture').length,2);assert.equal(calls[0].ops.at(-1).op,'delete_run');
 }finally{cards?.dispose();h.dispose();}
});
await test('Non-ASCII room name uses bathroom entity fallback',async()=>{
 const p=bathPlan();p.buildings[0].rooms.find(r=>r.id==='left').name='浴室';const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});assert.equal(card().querySelector('[aria-label="Element 1 Light entity"]').value,'light.bathroom_vanity');
 }finally{h.dispose();}
});

finish();
"""
TASK94_DRIVER=DRIVER.split("await test(")[0]+r"""
await test('Task94 unique defaults, rebind and idempotent HA-aware repair',async()=>{
 const {defaultMirrorEntity,mirrorLightBatch,mirrorSwitchRepair,mirrorLightOwner}=await import(file('static/twin/editor/bath_lights.js'));
 const p=bathPlan(),b=p.buildings[0],r=b.runs[0];r.elements[0].upper={type:'mirror'};
 b.rooms.forEach(room=>room.name='Bathroom');
 const first=defaultMirrorEntity(p,b.id,'left','Bathroom');assert.equal(first,'light.bathroom_vanity');
 const added=mirrorLightBatch(p,b,r,0,'add',{style:'sconces',entity:first});
 const apply=(plan,batch)=>{
  const p=structuredClone(plan);
  for(const o of batch.ops){
   if(o.op==='add_light_fixture')((p.light_fixtures??={})[o.entity_id]??=[]).push(structuredClone(o.fixture));
   else if(o.op==='delete_light_fixture')p.light_fixtures[o.entity_id]=p.light_fixtures[o.entity_id].filter(f=>f.id!==o.id);
   else if(o.op==='set_light_output')((p.light_fixtures_meta??={})[o.entity_id]??={}).output_lm=o.output_lm;
   else if(o.op==='update_run')p.buildings.find(b=>b.id===o.building).runs.find(r=>r.id===o.run).elements=structuredClone(o.elements);
  }return p;
 };
 let current=apply(p,added),cb=current.buildings[0],cr=cb.runs[0];
 const own=cr.elements[0].upper.lights;
 assert.equal(defaultMirrorEntity(current,b.id,'left','Bathroom',own),first,'own fixtures do not reserve the default');
 assert.equal(defaultMirrorEntity(current,b.id,'right','Bathroom'),'light.bathroom_2_vanity');
 const occupied=structuredClone(current);occupied.light_fixtures['light.bathroom_2_vanity']=[{id:'hand-placed'}];
 assert.equal(defaultMirrorEntity(occupied,b.id,'right','Bathroom'),'light.bathroom_3_vanity');
 current.light_fixtures_meta={[first]:{output_lm:900}};
 current.light_fixtures[first][0].model_frame={glow:['Diffuser']};
 current.light_fixtures[first][0].share=.5;current.light_fixtures[first][0].at[2]+=.5;
 const original=structuredClone(current.light_fixtures[first]);
 const each=mirrorLightBatch(current,cb,cr,0,'entities',{entity:first,entities:[]});
 const eachLights=each.ops.at(-1).elements[0].upper.lights;
 assert.deepEqual(eachLights.entities,[first+'_1',first+'_2']);
 current=apply(current,each);cb=current.buildings[0];cr=cb.runs[0];
 for(const [i,entity] of eachLights.entities.entries()){
  assert.deepEqual(current.light_fixtures[entity],[original[i]]);assert.equal(current.light_fixtures_meta[entity].output_lm,900);
  assert.ok(mirrorLightOwner(current,entity,original[i].id));
 }
 const one=mirrorLightBatch(current,cb,cr,0,'entities',{entity:first,entities:null});
 current=apply(current,one);cb=current.buildings[0];cr=cb.runs[0];
 assert.ok(!cr.elements[0].upper.lights.entities);assert.deepEqual(current.light_fixtures[first],original);
 const other=structuredClone(cr);other.id='run:1';other.host.side='right';
 other.elements[0].upper.lights.ids=original.map((_,i)=>'repair:'+i);cb.runs.push(other);
 current.light_fixtures[first].push(...original.map((f,i)=>({...f,id:'repair:'+i})));
 assert.equal(mirrorSwitchRepair(current,{available:false}),null);
 assert.equal(mirrorSwitchRepair(current,{available:true,devices:[{entities:[{entity_id:first}]}]}),null,'real HA switch stays shared');
 assert.equal(mirrorSwitchRepair(current,{available:true,devices:[],light_entities:[{entity_id:first,area_id:null}]}),null,'deviceless real HA switch stays shared');
 const grouped=structuredClone(current),third=structuredClone(grouped.buildings[0].runs[1]);third.id='run:2';
 third.elements[0].upper.lights.ids=original.map((_,i)=>'grouped:'+i);grouped.buildings[0].runs.push(third);
 grouped.light_fixtures[first].push(...original.map((f,i)=>({...f,id:'grouped:'+i})));
 const fixedGroup=apply(grouped,mirrorSwitchRepair(grouped,{available:true,devices:[]}));
 const groupLights=fixedGroup.buildings[0].runs.slice(1).map(r=>r.elements[0].upper.lights);
 assert.equal(groupLights[0].entity,groupLights[1].entity,'all mirrors sharing a switch in the second room move together');
 assert.notEqual(groupLights[0].entity,first);
 assert.equal(fixedGroup.light_fixtures[groupLights[0].entity].length,4);
 assert.equal(mirrorSwitchRepair(fixedGroup,{available:true,devices:[]}),null);
 const unnamed=structuredClone(current);delete unnamed.buildings[0].rooms.find(r=>r.id==='right').name;
 const fixedUnnamed=apply(unnamed,mirrorSwitchRepair(unnamed,{available:true,devices:[]}));
 assert.equal(fixedUnnamed.buildings[0].runs[1].elements[0].upper.lights.entity,'light.right_vanity','repair defaults match the card for unnamed rooms');
 const baseOnly=structuredClone(current);baseOnly.light_fixtures={};
 for(const [ri,r] of baseOnly.buildings[0].runs.entries()){
  const l=r.elements[0].upper.lights;l.entities=l.ids.map((_,i)=>`light.real_${ri}_${i}`);
  for(const [i,id] of l.ids.entries())baseOnly.light_fixtures[l.entities[i]]=[{...original[i],id}];
 }
 const realBulbs=Object.keys(baseOnly.light_fixtures).map(entity_id=>({entity_id,area_id:null}));
 assert.equal(mirrorSwitchRepair(baseOnly,{available:true,devices:[],light_entities:[{entity_id:first,area_id:null},...realBulbs]}),null,'a real Each-light base stays shared');
 const baseFixed=apply(baseOnly,mirrorSwitchRepair(baseOnly,{available:true,devices:[],light_entities:realBulbs}));
 assert.equal(baseFixed.buildings[0].runs[1].elements[0].upper.lights.entity,'light.bathroom_2_vanity','generated Each-light base is repaired even when active bulbs are real');
 assert.deepEqual(baseFixed.light_fixtures,baseOnly.light_fixtures,'base-only repair keeps bulb bindings and rows');
 assert.equal(mirrorSwitchRepair(baseFixed,{available:true,devices:[],light_entities:realBulbs}),null);
 const repair=mirrorSwitchRepair(current,{available:true,devices:[]});assert.ok(repair);
 const repaired=apply(current,repair);
 assert.equal(repaired.buildings[0].runs[0].elements[0].upper.lights.entity,first);
 assert.equal(repaired.buildings[0].runs[1].elements[0].upper.lights.entity,'light.bathroom_2_vanity');
 assert.equal(mirrorSwitchRepair(repaired,{available:true,devices:[]}),null);
 const reversed=structuredClone(current);reversed.buildings[0].runs.reverse();
 const orderedRepair=apply(reversed,mirrorSwitchRepair(reversed,{available:true,devices:[]}));
 assert.equal(orderedRepair.buildings[0].runs.find(r=>r.id==='run:0').elements[0].upper.lights.entity,first,'room order wins over run order');
 const mixed=structuredClone(current);mixed.light_fixtures['light.real']=[];
 for(const r of mixed.buildings[0].runs){
  const l=r.elements[0].upper.lights;l.entities=[first,'light.real'];
  const at=mixed.light_fixtures[first].findIndex(f=>f.id===l.ids[1]);mixed.light_fixtures['light.real'].push(...mixed.light_fixtures[first].splice(at,1));
 }
 const mixedRepair=mirrorSwitchRepair(mixed,{available:true,devices:[{entity_id:'light.real'}]});assert.ok(mixedRepair);
 const fixedMixed=apply(mixed,mixedRepair);
 assert.equal(fixedMixed.buildings[0].runs[1].elements[0].upper.lights.entities[1],'light.real','a real HA light is retained while its generated neighbour is split');
 assert.notEqual(fixedMixed.buildings[0].runs[1].elements[0].upper.lights.entities[0],first);
 assert.equal(mirrorSwitchRepair(fixedMixed,{available:true,devices:[{entity_id:'light.real'}]}),null);
 cb.runs[1].host.side='left';assert.equal(mirrorSwitchRepair(current,{available:true,devices:[]}),null,'same room stays shared');
});
await test('Task94 mounted card changes switch and placed entities on change',async()=>{
 const p=bathPlan();p.buildings[0].runs[0].elements[0].upper={type:'mirror'};
 const h=await mountRealEditor(p);try{
  fixtureServer(h);h.tools.select({pieceId:'run:0',buildingId:'demo'});
  await press('Sconces');assert.ok(card().querySelector('[aria-label="Element 1 Switch"]'));
  await change('Element 1 Switch','each');
  const lights=()=>h.getPlan().buildings[0].runs[0].elements[0].upper.lights;
  assert.equal(lights().entities.length,2);assert.ok(card().querySelector('[aria-label="Element 1 Light 2"]'));
  await change('Element 1 Light 1','light.custom');assert.equal(lights().entities[0],'light.custom');
  await change('Element 1 Switch','one');assert.ok(!lights().entities);
  await change('Element 1 Light entity','light.new_switch');assert.equal(lights().entity,'light.new_switch');
  h.tools.haLink.state=()=>({available:true,light_entities:[{entity_id:'light.refused',area_id:null},{entity_id:'light.listed',area_id:null}]});h.tools.refresh();
  h.setOnOp(async()=>{throw new Error('Rebind refused for test');});
  await change('Element 1 Light entity','light.refused');
  const refused=card().querySelector('[aria-label="Element 1 Light entity"]');
  assert.equal(refused.value,'light.new_switch');assert.equal(refused.getAttribute('aria-invalid'),'true');
  assert.equal(lights().entity,'light.new_switch');
  await change('Element 1 House light','light.refused');
  assert.equal(refused.value,'light.new_switch');
  assert.equal(card().querySelector('[aria-label="Element 1 House light"]').value,'','unlisted saved value restores the placeholder');
  fixtureServer(h);await change('Element 1 House light','light.listed');assert.equal(lights().entity,'light.listed');
  h.setOnOp(async()=>{throw new Error('Rebind refused for test');});
  await change('Element 1 House light','light.refused');
  assert.equal(card().querySelector('[aria-label="Element 1 Light entity"]').value,'light.listed');
  assert.equal(card().querySelector('[aria-label="Element 1 House light"]').value,'light.listed','listed saved value restores the select');
  const shared=structuredClone(h.getPlan()),other=structuredClone(shared.buildings[0].runs[0]);
  other.id='run:1';other.host.side='right';other.elements[0].upper.lights.ids=['shared:1','shared:2'];shared.buildings[0].runs.push(other);
  await h.setPlan(shared);h.tools.refresh();
  const warnings=[...card().querySelectorAll('p')].filter(p=>p.textContent.startsWith('These lights share'));
  assert.equal(warnings.length,1,'shared switch warning is shown once');
  assert.equal(warnings[0].closest('section').getAttribute('aria-label'),'Element 1 Mirror lights');
 }finally{h.dispose();}
 const fresh=bathPlan();fresh.buildings[0].runs[0].elements[0].upper={type:'mirror'};
 const h2=await mountRealEditor(fresh);try{
  fixtureServer(h2);h2.tools.select({pieceId:'run:0',buildingId:'demo'});
  await change('Element 1 Switch','each');await change('Element 1 Light entity','light.before_add');await press('Sconces');
  assert.deepEqual(h2.getPlan().buildings[0].runs[0].elements[0].upper.lights.entities,['light.before_add_1','light.before_add_2']);
 }finally{h2.dispose();}
});
finish();
"""
if __name__=='__main__':
 from test_twin_room_fireplaces_contract import building
 from services import twin_model, twin_model_bridge as bridge
 model=twin_model.normalize(dict(schema=twin_model.SCHEMA,units='ft',site={},buildings=[building()]))[0]
 plan=bridge.flatten(model)
 kit=json.loads((ROOT/'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'));kit['manifest']={}
 import time
 started=time.monotonic();failed=0
 for name,driver in [('bath',DRIVER),('task94',TASK94_DRIVER)]:
  part=time.monotonic()
  code,output=run_node(driver,dict(root=ROOT.as_posix(),roomPlan=plan,patioPlan=plan,household={},kit=kit),timeout=300 if name=='bath' else 150)
  print(output if code else '\n'.join(line for line in output.splitlines() if line.startswith('  ok ') or line.endswith('passed')))
  print(f'{name} wall time: {time.monotonic()-part:.1f}s')
  failed=failed or code
 print(f'Full-file wall time: {time.monotonic()-started:.1f}s')
 sys.exit(failed)
