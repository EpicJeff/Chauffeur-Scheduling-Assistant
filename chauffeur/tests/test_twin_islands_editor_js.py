"""Island paths through the mounted editor."""
import json
import sys
from pathlib import Path
from twin_editor_dom import run_node
from test_twin_porch_posts_editor_js import DRIVER as POSTS_DRIVER

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DRIVER = POSTS_DRIVER.split('// ---------------------------------------------------------------------------\n// 1.')[0] + r"""
location.search='?test=1&tier=high';
const roomPlan=()=>structuredClone(input.roomPlan);
const withRun=(elements=[{type:'base'}],at=8)=>{const p=roomPlan();p.buildings[0].runs=[{id:'run:0',host:{wall:'middle',side:'left'},at,elements}];return p;};
const card=()=>document.getElementById('piece-card');
const change=async(label,value)=>{const el=card().querySelector(`[aria-label="${label}"]`);assert.ok(el,label);if(el.type==='checkbox')el.checked=value;else el.value=String(value);fire(el,'change');await flush();};
const press=async(text,host=card())=>{const b=[...host.querySelectorAll('button')].find(b=>b.textContent===text);assert.ok(b,text);fire(b,'click');await flush();};
const withIsland=()=>{const p=roomPlan();p.buildings[0].runs=[{id:'run:0',kind:'island',host:{floor:'left'},at:[5,8],rotation:0,elements:[{type:'sink',width_in:36},{type:'dishwasher',width_in:24},{type:'base',width_in:18,variant:'drawers'}]}];return p;};
await test('Task 32 table toggle, presets, materials, handles and Add',async()=>{
 const h=await mountRealEditor(withIsland());try{
  h.view.setPlanCamera('demo:ground');h.tools.select({pieceId:'run:0',buildingId:'demo'});
  const {kitchenRun}=await import(file('static/twin/kitchen_runs.js'));const original=kitchenRun(h.getPlan().buildings[0].runs[0]);
  await press('Table');assert.equal(card().querySelector('h3').textContent,'Table');
  assert.ok(!('elements' in h.getPlan().buildings[0].runs[0]));
  assert.equal(card().querySelector('[aria-label="Faces"]'),null);assert.equal(card().querySelector('[aria-label="Door"]'),null);
  for(const label of ['Length (in)','Width (in)','Height (in)','Legs'])assert.ok(card().querySelector(`[aria-label="${label}"]`),label);
  for(const label of ['Top','Base'])assert.ok(card().querySelector(`[data-material-slot="${label}"]`),label);
  const centre=structuredClone(h.getPlan().buildings[0].runs[0].at);
  await change('Length (in)',84);await change('Width (in)',42);await change('Legs','inset');
  assert.deepEqual(h.getPlan().buildings[0].runs[0].at,centre,'card dimensions resize about the centre');
  for(const [text,height] of [['Table 30',30],['Bar 42',42],['Counter 36',36]]){await press(text);assert.equal(h.getPlan().buildings[0].runs[0].height_in??36,height);}
  await press('Island');assert.deepEqual(kitchenRun(h.getPlan().buildings[0].runs[0]).elements,original.elements);assert.ok(!('length_in' in h.getPlan().buildings[0].runs[0]));
  await press('Table');assert.equal(h.getPlan().buildings[0].runs[0].length_in,84);assert.equal(h.getPlan().buildings[0].runs[0].legs,'inset');
  assert.equal(sceneRows(h.getPlan()).find(r=>r.id==='run:0').name,'Table');
  const ref={kind:'run',id:'run:0',building:'demo',level:'ground'};
  const handles=createHandles({view:h.view,getPlan:h.getPlan,getSelection:()=>ref,canEdit:()=>true,drag:{},signal:h.abort.signal,onCommit:async op=>{h.ops.push(op);h.setPlanOnly(applyLocal(h.getPlan(),op).plan);}});
  for(const [kind,inches] of [['table_end',96],['table_side',48]]){
   handles.refresh();const handle=handles.handles().find(r=>r.kind===kind);assert.ok(handle,kind);
   const [clientX,clientY]=h.view.screenOfFloor(...handle.at.slice(0,2),'demo:ground',handle.at[2]);
   assert.ok(handles.begin({clientX,clientY,pointerId:1},handle));await handles.commit(inches/12);
   assert.equal(h.ops.at(-1)[kind==='table_end'?'length_in':'width_in'],inches);
  }
  assert.ok(document.getElementById('rail-add-table'),'Table next to Island in Add');
 }finally{h.dispose();}
});
await test('Task 32 form cache changes only after a successful save',async()=>{
 const {drawRunShelf}=await import(file('static/twin/editor/run_shelf.js'));
 let p=withIsland(),refuse=true,saved=0;const b=p.buildings[0],r=b.runs[0],key=JSON.stringify([b.id,r.id]),cached={table:{length_in:96}},runForms=new Map([[key,cached]]),owned=[];
 const host=document.createElement('div');document.body.append(host);
 try{
  drawRunShelf(host,{kind:'run',building:b,piece:r},{getPlan:()=>p,getKit:()=>input.kit,canEdit:()=>true,queue:fn=>fn(),runForms,ownSlot:s=>{owned.push(s);return s;},report:()=>{},
   op:async op=>{assert.equal(runForms.get(key),cached,'cache is unchanged while saving');if(refuse)throw new Error('Switch refused');p=applyLocal(p,op).plan;},
   onSaved:()=>{assert.deepEqual(runForms.get(key).island.elements,r.elements,'cache is set before the card rebuild');saved++;}});
  await press('Table',host);assert.equal(saved,0);assert.equal(runForms.get(key),cached);assert.ok(!('island' in cached));
  refuse=false;await press('Table',host);assert.equal(saved,1);assert.equal(p.buildings[0].runs[0].length_in,96);assert.ok(!('island' in cached),'existing cache object was not mutated');
 }finally{owned.forEach(s=>s.dispose?.());host.remove();}
});
await test('Task 32 table handles anchor the opposite edge of the demo peninsula',async()=>{
 const {islandFrame,runFit}=await import(file('static/twin/kitchen_runs.js'));
 for(const [kind,end] of [['table_end',-1],['table_end',1],['table_side',-1],['table_side',1]]){
  const h=await mountRealEditor(structuredClone(input.tableDemo));let handles;try{
   const b=h.getPlan().buildings[0],r=b.runs.find(r=>r.form==='table'),f=islandFrame(b,r),key=kind==='table_end'?'length_in':'width_in',initial=r[key]??(kind==='table_end'?72:36),axis=kind==='table_end'?f.along:f.inward;
   h.view.setPlanCamera(`${b.id}:${f.room.level}`);
   const ref={kind:'run',id:r.id,building:b.id,level:f.room.level};
   handles=createHandles({view:h.view,getPlan:h.getPlan,getSelection:()=>ref,canEdit:()=>true,drag:{},signal:h.abort.signal,onCommit:async op=>{h.ops.push(op);h.setPlanOnly(applyLocal(h.getPlan(),op).plan);}});
   handles.refresh();assert.equal(handles.handles().filter(h=>h.kind===kind).length,2,'handle on each edge');
   const handle=handles.handles().find(h=>h.kind===kind&&h.end===end);assert.ok(handle);
   const event=at=>{const [clientX,clientY]=h.view.screenOfFloor(...at.slice(0,2),`${b.id}:${f.room.level}`,at[2]);return {clientX,clientY,pointerId:1};};
   const opposite=f.centre.map((v,i)=>v-axis[i]*end*initial/24),amount=kind==='table_end'?12:.5;
   assert.ok(handles.begin(event(handle.at),handle));
   const target=handle.at.map((v,i)=>v+(i<2?axis[i]*end*amount/12:0)),ev={...event(target),shiftKey:true};
   handles.update(ev);await handles.finish(false,false);
   assert.equal(h.ops.length,1,'resize is one atomic op');
   const op=h.ops[0];near(op[key],initial+amount);assert.ok(op.at,'centre travels with the dragged edge');
   const next=h.getPlan().buildings[0],table=next.runs.find(p=>p.id===r.id),nf=islandFrame(next,table);
   opposite.forEach((v,i)=>near(nf.centre[i]-axis[i]*end*(initial+amount)/24,v));
   nf.centre.forEach((v,i)=>near(v,f.centre[i]+axis[i]*end*amount/24));
   if(kind==='table_side'||end===-1){
    near(Math.max(...nf.footprint.map(p=>p[1])),19.625);assert.deepEqual(runFit(next,table),[],'butt and empty fit survive resizing the free edge');
   }else{
    near(Math.max(...nf.footprint.map(p=>p[1])),20.625);near(Math.min(...nf.footprint.map(p=>p[1])),13.625);
   }
  }finally{h.dispose();}
 }
});
await test('Task 32 Add Table places a default table and selects its card',async()=>{
 const h=await mountRealEditor(roomPlan());let draw;try{
  h.view.setPlanCamera('demo:ground');h.view.setView('demo:ground');
  draw=createDraw({view:h.view,tools:h.tools,getPlan:h.getPlan,canEdit:()=>true,signal:h.abort.signal,visibility:h.visibility,panel:{message(){}},gesture:fn=>fn(),
   op:async op=>{h.ops.push(op);h.setPlanOnly(applyLocal(h.getPlan(),op).plan);await h.view.settle(h.getPlan());h.tools.refresh();},surfaceAt:(event,options)=>h.library.surfaceAt(event,{...options,modelParts:false})});
  document.getElementById('rail-add-table').click();await flush();assert.equal(document.getElementById('draw-note').textContent,'Click a room floor where the table goes.');
  const [clientX,clientY]=h.view.screenOfFloor(5,8,'demo:ground',.5),event={clientX,clientY,pointerId:9};draw.pointerDown(event);draw.pointerUp(event,false);await flush();
  assert.equal(h.ops.at(-1).form,'table');const r=h.getPlan().buildings[0].runs[0];assert.equal(r.form,'table');assert.ok(!('elements' in r));
  const {kitchenRun}=await import(file('static/twin/kitchen_runs.js'));const p=kitchenRun(r);assert.deepEqual([p.length_in,p.width_in,p.height_in,p.legs],[72,36,36,'corner']);assert.equal(card().querySelector('h3').textContent,'Table');
 }finally{draw?.cancel();h.dispose();}
});
await test('Task 25 appliance card controls save records',async()=>{
 const {drawRunShelf}=await import(file('static/twin/editor/run_shelf.js'));
 for(const type of ['rangetop','beverage_fridge','appliance_bay','filler']){
  const p=withRun([{type}]),b=p.buildings[0],r=b.runs[0],host=document.createElement('div'),ops=[],owned=[];
  r.kind='island';r.host={floor:'left'};r.at=[5,8];
  document.body.append(host);
  try{
   const draw=()=>drawRunShelf(host,{kind:'run',piece:r,building:b},{getPlan:()=>p,getKit:kit,canEdit:()=>true,queue:fn=>fn(),op:async o=>{ops.push(o);Object.assign(r,{elements:o.elements??r.elements,materials:o.materials??r.materials});},report:e=>{throw e;},ownSlot:s=>owned.push(s)});
   const save=async(label,value)=>{const el=host.querySelector(`[aria-label="Element 1 ${label}"]`);assert.ok(el,label);if(el.type==='checkbox')el.checked=value;else el.value=String(value);fire(el,'change');await flush();};
   draw();
   const types=[...host.querySelector('[aria-label="Element 1 type"]').children].map(o=>o.value);
   for(const t of ['rangetop','beverage_fridge','appliance_bay'])assert.ok(types.includes(t),t);
   const forward=host.querySelector('[aria-label="Element 1 pull-forward (in)"]');assert.equal(forward.placeholder,'0');
   await save('pull-forward (in)',2);assert.equal(ops.at(-1).elements[0].forward_in,2);
   if(type==='filler'){await save('variant','fluted');assert.equal(ops.at(-1).elements[0].variant,'fluted');}
   if(type==='rangetop'){
    const select=host.querySelector('[aria-label="Element 1 variant"]');assert.equal(select.value,'drawers');
    assert.deepEqual([...select.children].map(o=>[o.value,o.textContent]),[['drawers','Drawers'],['doors','Doors']]);
    await save('variant','doors');assert.equal(ops.at(-1).elements[0].variant,'doors');
   }
   if(type==='wine_column'){await save('variant','double');assert.equal(ops.at(-1).elements[0].variant,'double');assert.ok(ops.at(-1).elements[0].width_in>=36);}
   if(type==='fridge'){await save('Alcove',true);assert.equal(ops.at(-1).elements[0].alcove,true);owned.forEach(s=>s.dispose?.());host.replaceChildren();draw();assert.equal(host.querySelector('[aria-label="Element 1 upper"]'),null);}
   assert.ok(host.querySelector('[data-material-slot="Sink"]'),'Sink material control');
   fire(host.querySelector('[data-material-slot="Sink"]'),'chf-library-slot-drag',{detail:{phase:'drop',entry:{id:'stainless',kind:'material',name:'Steel'}}});await flush();assert.deepEqual(ops.at(-1).materials.sink,{id:'stainless'});
   const nextType=type==='beverage_fridge'?'appliance_bay':'beverage_fridge';await save('type',nextType);assert.equal(ops.at(-1).elements[0].type,nextType);assert.ok(!('alcove' in ops.at(-1).elements[0]));
  }finally{owned.forEach(s=>s.dispose?.());host.remove();}
 }
});
await test('Island tool places on a room floor only, selects and opens its card',async()=>{
 const h=await mountRealEditor(roomPlan());let draw;try{
  h.view.setPlanCamera('demo:ground');h.view.setView('demo:ground');
  const surfaceAt=(event,options)=>h.library.surfaceAt(event,{...options,modelParts:false});
  draw=createDraw({view:h.view,tools:h.tools,getPlan:h.getPlan,canEdit:()=>true,signal:h.abort.signal,visibility:h.visibility,panel:{message(){}},gesture:fn=>fn(),
   op:async op=>{h.ops.push(op);h.setPlanOnly(applyLocal(h.getPlan(),op).plan);await h.view.settle(h.getPlan());h.tools.refresh();},surfaceAt});
  document.getElementById('rail-add-island').click();await flush();
  assert.equal(document.getElementById('draw-note').textContent,'Click a room floor where the island goes.');
  const event=(x,y,height=.5)=>{const [clientX,clientY]=h.view.screenOfFloor(x,y,'demo:ground',height);return {pointerId:9,clientX,clientY};};
  const place=async ev=>{draw.pointerDown(ev);draw.pointerUp(ev,false);await flush();};
  const outside=event(-5,8);assert.equal(surfaceAt(outside),null);
  await place(outside);assert.equal(h.ops.length,0,'outside the room is not a floor');
  h.view.setCameraState({position:[5*.3048,7*.3048,-8*.3048],target:[5*.3048,12*.3048,-8*.3048]});
  const ceiling=event(5,8,9);assert.equal(surfaceAt(ceiling)?.surface,'ceiling');
  await place(ceiling);assert.equal(h.ops.length,0,'a real ceiling hit is refused');
  h.view.setPlanCamera('demo:ground');
  const floor=event(5,8),hit=surfaceAt(floor);assert.equal(hit?.kind,'room');assert.equal(hit.surface,'floor');near(hit.point[0],5);near(hit.point[1],8);
  await place(floor);assert.equal(h.ops.length,1);assert.equal(h.ops[0].kind,'island');assert.deepEqual(h.ops[0].host,{floor:'left'});near(h.ops[0].at[0],5);near(h.ops[0].at[1],8);assert.equal(h.ops[0].rotation,0);
  assert.equal(h.tools.selected().pieceId,'run:0');assert.equal(card().querySelector('h3').textContent,'Island');assert.ok(card().querySelector('[aria-label="Faces"]'));
 }finally{draw?.cancel();h.dispose();}
});
await test('Island card fields, elements, slots and fit warnings use island ops',async()=>{
 const h=await mountRealEditor(withIsland());try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  const types=[...card().querySelector('[aria-label="Element 1 type"]').children].map(o=>o.value);
  assert.deepEqual(types,['base','sink','dishwasher','range','cooktop','filler','rangetop','beverage_fridge','appliance_bay']);
  for(const label of ['Uppers','Corner','Fill space','Top','Element 1 upper','Counter extension'])assert.equal(card().querySelector(`[aria-label="${label}"]`),null,label);
  for(const label of ['Box','Doors','Counter','Hardware','Appliance'])assert.ok(card().querySelector(`[data-material-slot="${label}"]`),label);
  assert.equal(card().querySelector('[data-material-slot="Backsplash"]'),null);
  await change('Seating side','none');await change('Faces','both');assert.equal(h.ops.at(-1).faces,'both');
  assert.ok(card().querySelector('[aria-label="Seating overhang (in)"]').disabled);
  assert.ok([...card().querySelectorAll('small')].some(s=>s.textContent==='Choose a seating side to set its overhang.'));
  await change('Seating side','left');
  assert.equal(card().querySelector('[aria-label="Seating overhang (in)"]').disabled,false);
  const back=[...card().querySelector('[aria-label="Seating side"]').children].find(o=>o.value==='back');assert.ok(!back.disabled);
  await change('Seating overhang (in)',20);assert.deepEqual(h.ops.at(-1).seating,{side:'left',overhang_in:20});
  await change('Left end','waterfall');await change('Right end','legs');assert.deepEqual(h.ops.at(-1).ends,{left:'waterfall',right:'legs'});
  await change('Rotation (degrees)',370);assert.equal(h.ops.at(-1).rotation,10);
  await change('Door','slab');assert.equal(h.ops.at(-1).style.door,'slab');
  await change('Element 1 type','base');await change('Element 1 variant','drawers');await change('Element 1 width (in)',24);assert.equal(h.ops.at(-1).elements[0].width_in,24);
  await press('Move right',card().querySelector('[data-run-element="0"]'));assert.equal(h.ops.at(-1).elements[1].variant,'drawers');
  await press('Remove',card().querySelector('[data-run-element="1"]'));await press('Add element');assert.equal(h.ops.at(-1).elements.at(-1).type,'base');
  const p=withIsland();p.buildings[0].runs[0].at=[5,8];await h.setPlan(p);h.tools.refresh();
  const fit=card().querySelector('[data-run-fit]');assert.ok(fit.textContent.includes('Walkway'));assert.ok(fit.querySelectorAll('[data-warning]').length>0);assert.ok([...fit.querySelectorAll('[data-warning]')].every(l=>!l.hasAttribute('data-danger')));
  assert.ok(card().textContent.includes('The island shows red while it runs outside the room or overlaps something.'));
  assert.deepEqual(h.alerts,[]);
 }finally{h.dispose();}
});
await test('Task 31 back layout and end controls save and hint without red',async()=>{
 const h=await mountRealEditor(withIsland());try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  await change('Faces','both');assert.equal(h.getPlan().buildings[0].runs[0].seating?.side??'back','back');
  await change('Back depth (in)',9);assert.equal(h.ops.at(-1).back.depth_in,9);
  await change('Seating overhang (in)',9);
  const hint=[...card().querySelectorAll('p')].find(p=>p.textContent==='Under 12 in of knee room.');
  assert.ok(hint);assert.ok(!hint.hasAttribute('data-danger'));assert.ok(!hint.hasAttribute('data-warning'));
  await change('Back layout','custom');assert.ok(h.ops.at(-1).back.elements.length);
  assert.deepEqual([...card().querySelector('[aria-label="Back element 1 type"]').children].map(o=>o.value),['base','shelves','filler']);
  await change('Back element 1 type','shelves');assert.equal(h.ops.at(-1).back.elements[0].type,'shelves');
  await change('Back element 1 width (in)',24);assert.equal(h.ops.at(-1).back.elements[0].width_in,24);
  assert.equal(card().querySelector('[aria-label="Back element 1 pull-forward (in)"]'),null);
  await press('Add back element');assert.equal(h.ops.at(-1).back.elements.at(-1).type,'base');
  const rows=card().querySelectorAll('[data-run-back-element]');
  await press('Move left',rows[1]);assert.equal(h.ops.at(-1).back.elements[0].type,'base');
  await press('Remove',card().querySelectorAll('[data-run-back-element]')[0]);
  await change('Back layout','even');assert.ok(!h.getPlan().buildings[0].runs[0].back.elements);
  await change('Left end','cabinet');await change('Right end','full_panel');await change('End depth (in)',15);
  assert.deepEqual(h.ops.at(-1).ends,{left:'cabinet',right:'full_panel',depth_in:15});
  await change('Left end','shelves');assert.equal(h.ops.at(-1).ends.left,'shelves');
  await change('Faces','front');assert.equal(card().querySelector('[aria-label="Back depth (in)"]'),null);
  assert.deepEqual(h.alerts,[]);
 }finally{h.dispose();}
});
await test('Task 31 custom back seeds eighth-inch bays with an exact total',async()=>{
 const p=withIsland();p.buildings[0].runs[0].elements=[{type:'base',width_in:36},{type:'base',width_in:36},{type:'base',width_in:28}];
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});await change('Faces','both');await change('Back layout','custom');
  const widths=h.ops.at(-1).back.elements.map(e=>e.width_in);
  assert.deepEqual(widths,[33.375,33.375,33.25]);assert.equal(widths.reduce((a,b)=>a+b,0),100);
  for(const [i,w] of widths.entries()){assert.equal(w*8,Math.round(w*8));assert.equal(card().querySelector(`[aria-label="Back element ${i+1} width (in)"]`).value,String(w));}
  assert.deepEqual(h.alerts,[]);
 }finally{h.dispose();}
});
await test('Storage ends seed custom back widths over the squeezed span with exact eighths',async()=>{
 for(const [left,right,total,expected] of [['cabinet','shelves',130,[33.375,33.375,33.25]],['cabinet','panel',115,[33.375,33.375,33.25]],['panel','shelves',115,[33.375,33.375,33.25]]]){
  const p=withIsland(),r=p.buildings[0].runs[0];r.elements=[{type:'base',width_in:48},{type:'base',width_in:48},{type:'base',width_in:total-96}];r.ends={left,right,depth_in:15};r.faces='both';
  const h=await mountRealEditor(p);try{
   h.tools.select({pieceId:'run:0',buildingId:'demo'});await change('Back layout','custom');
   const widths=h.ops.at(-1).back.elements.map(e=>e.width_in);assert.deepEqual(widths,expected);assert.equal(widths.reduce((a,b)=>a+b,0),100);
   assert.ok(widths.every(w=>w*8===Math.round(w*8)));assert.deepEqual(h.alerts,[]);
   assert.ok(card().textContent.includes('rear cabinets fit between the two end cabinets'));
  }finally{h.dispose();}
 }
});
await test('Task 31 seating and storage end choices disable incompatible options with reasons',async()=>{
 const h=await mountRealEditor(withIsland());try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  const option=(label,value)=>[...card().querySelector(`[aria-label="${label}"]`).children].find(o=>o.value===value);
  const reason=text=>assert.ok([...card().querySelectorAll('small')].some(s=>s.textContent===text),text);
  for(const side of ['left','right']){
   const label=side==='left'?'Left end':'Right end',other=side==='left'?'Right end':'Left end';
   await change('Seating side',side);
   for(const kind of ['cabinet','shelves']){assert.equal(option(label,kind).disabled,true);assert.ok(!option(other,kind).disabled);}
   for(const kind of ['panel','full_panel','waterfall','legs','none'])assert.ok(!option(label,kind).disabled,kind);
   reason(`Choose another seating side to use a cabinet or shelves on the ${side}.`);
   await change('Seating side','back');
   for(const kind of ['cabinet','shelves']){
    await change(label,kind);assert.equal(option('Seating side',side).disabled,true);
    assert.ok(!option('Seating side','back').disabled);assert.ok(!option('Seating side','none').disabled);
    reason(`Choose legs, a panel or nothing on the ${side} end for seating there.`);
   }
   await change(label,'none');assert.ok(!option('Seating side',side).disabled);
  }
  assert.deepEqual(h.alerts,[]);
 }finally{h.dispose();}
});
await test('Counter extension is kitchen only and sends null when removed',async()=>{
 const h=await mountRealEditor(withRun());try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});await change('Counter extension','start');assert.deepEqual(h.ops.at(-1).extension,{end:'start',length_in:36});
  await change('Extension length (in)',72);assert.deepEqual(h.ops.at(-1).extension,{end:'start',length_in:72});
  await change('Counter extension','end');assert.deepEqual(h.ops.at(-1).extension,{end:'end',length_in:72});
  await change('Counter extension','none');assert.equal(h.ops.at(-1).extension,null);
  const p=roomPlan();p.buildings[0].runs=[{id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:8,elements:[{type:'bookcase'}]}];
  await h.setPlan(p);h.tools.refresh();assert.equal(card().querySelector('[aria-label="Counter extension"]'),null);
 }finally{h.dispose();}
});
await test('Island transform caps, move, normalised yaw and no wall slide handles',async()=>{
 const {transformCaps,transformOperation}=await import(file('static/twin/editor/transform_caps.js'));
 const p=withIsland(),ref={kind:'run',id:'run:0',building:'demo'},c=transformCaps(p,ref);
 assert.deepEqual(c.move,{x:true,y:true,z:false});assert.deepEqual(c.rotate,{x:false,y:false,z:true});assert.deepEqual(c.frame.origin,[5,8,3.5]);
 assert.deepEqual(transformOperation(p,ref,{move:[2,-1,0]}),{op:'update_run',building:'demo',run:'run:0',at:[7,7]});
 assert.equal(transformOperation(p,ref,{rotate:{axis:'z',deg:-15}}).rotation,345);
 assert.throws(()=>transformOperation(p,ref,{move:[0,0,1]}),/island/);
 const missing=structuredClone(p);missing.buildings[0].rooms=[];assert.equal(transformCaps(missing,ref),null);
 const h=await mountRealEditor(p);try{
  const handles=createHandles({view:h.view,getPlan:h.getPlan,getSelection:()=>ref,canEdit:()=>true,drag:{},signal:h.abort.signal,onCommit(){}});
  assert.equal(handles.handles().filter(x=>x.kind.startsWith('run_')).length,0);
 }finally{h.dispose();}
});
await test('Island scene row, search, crumbs, lock, visibility and single/batch delete',async()=>{
 const p=withIsland(),h=await mountRealEditor(p);try{
  const {propertyPath}=await import(file('static/twin/editor/dock.js'));
  const {selectionSummary}=await import(file('static/twin/editor/selection_card.js'));
  const {sceneSearch}=await import(file('static/twin/editor/scene_tree.js'));
  assert.deepEqual(propertyPath(findPiece(h.getPlan(),'run:0','demo')).crumbs,['left','Island']);
  const summary=selectionSummary(h.getPlan(),[{pieceId:'run:0',buildingId:'demo'}])[0];assert.equal(summary.kind,'island');assert.equal(summary.label,'island');
  const rows=sceneRows(h.getPlan()),row=rows.find(r=>r.id==='run:0');assert.equal(row.name,'Island');assert.equal(row.parent.id,'left');
  for(const word of ['island','kitchen','counter','seating'])assert.ok(sceneSearch(rows,word).matches.has(row.key),word);
  h.visibility.hide('left');assert.equal(h.visibility.isPickable({id:'run:0',kind:'run',parentPieceId:'left'}),false);h.visibility.show('left');
  h.visibility.lock('left');h.view.pickAll=()=>[{id:'run:0',kind:'run',building:'demo'}];h.view.pick=()=>null;h.clickCanvas(400,400);await flush();
  assert.match(document.getElementById('editor-status').textContent,/This island is locked/);h.visibility.unlock('left');
  h.tools.select({pieceId:'run:0',buildingId:'demo'});await press('Delete');assert.deepEqual(h.confirms.at(-1),['Delete this island?','Undo restores the island.','Delete','Cancel']);assert.equal(h.ops.at(-1).op,'delete_run');
  const two=withIsland();two.buildings[0].runs.push({...structuredClone(two.buildings[0].runs[0]),id:'run:1',at:[5,13]});await h.setPlan(two);h.tools.refresh();
  h.tools.selectionStore.set(two.buildings[0].runs.map(r=>({pieceId:r.id,buildingId:'demo',kind:'run'})));fire(document.body,'keydown',{key:'Delete'});await flush();
  assert.equal(h.confirms.at(-1)[0],'Delete 2 selected islands?');assert.equal(h.ops.at(-1).op,'batch');assert.equal(h.ops.at(-1).ops.length,2);assert.equal(h.getPlan().buildings[0].runs.length,0);
 }finally{h.dispose();}
});
await test('Island gizmo moves and rotates with 15 degree snap and Shift for free yaw',async()=>{
 const {createGizmo3d}=await import(file('static/twin/editor/gizmo3d.js'));
 const h=await mountRealEditor(withIsland());let gizmo,tool='move';try{
  h.view.setPlanCamera('demo:ground');h.view.setView('demo:ground');h.tools.select({pieceId:'run:0',buildingId:'demo'});const layer=document.createElement('div');document.body.append(layer);
  gizmo=createGizmo3d({view:h.view,layer,getPlan:h.getPlan,getSelection:()=>({kind:'run',id:'run:0',building:'demo'}),getTool:()=>tool,
   op:async op=>{h.ops.push(op);h.setPlanOnly(applyLocal(h.getPlan(),op).plan);await h.view.settle(h.getPlan());h.tools.refresh();h.tools.revealSelection();}});
  const treeIds=()=>[...document.getElementById('scene-tree').querySelectorAll('[data-scene-id]')].map(r=>r.dataset.sceneId);
  assert.ok(treeIds().indexOf('run:0')<treeIds().indexOf('right'),'island starts under left room');
  const event=at=>{const [clientX,clientY]=h.view.screenOfFloor(...at.slice(0,2),'demo:ground',at[2]);return {clientX,clientY};};
  const handle=kind=>{gizmo.draw();const found=gizmo.handles().find(h=>h.kind===kind);assert.ok(found,kind);return found;};
  let m=handle('gizmo_move_x');assert.ok(gizmo.begin(event(m.at),m));await gizmo.commit(1.25);assert.deepEqual(h.ops.at(-1).at,[6.25,8]);
  m=handle('gizmo_move_x');assert.ok(gizmo.begin(event(m.at),m));await gizmo.commit(8.75);
  assert.deepEqual(h.ops.at(-1).host,{floor:'right'});assert.equal(h.getPlan().buildings[0].runs[0].host.floor,'right');
  assert.equal(sceneRows(h.getPlan()).find(r=>r.id==='run:0').parent.id,'right');
  assert.ok(treeIds().indexOf('run:0')>treeIds().indexOf('right'),'mounted scene row moves under right room');
  tool='rotate';
  for(const [shiftKey,expected] of [[false,45],[true,95]]){
   const r=handle('gizmo_turn'),a=50*Math.PI/180,d=r.at.map((v,i)=>v-r.centre[i]);
   const target=[r.centre[0]+d[0]*Math.cos(a)-d[1]*Math.sin(a),r.centre[1]+d[0]*Math.sin(a)+d[1]*Math.cos(a),r.at[2]];
   assert.ok(gizmo.begin(event(r.at),r));gizmo.update({...event(target),shiftKey});await gizmo.pointerUp(event(target),false);
   assert.equal(h.ops.at(-1).op,'update_run');near(h.ops.at(-1).rotation,expected,shiftKey ? .01 : 1e-4);
  }
 }finally{gizmo?.dispose();h.dispose();}
});
await test('Island arrow nudge rehosts only to a live room on the same level',async()=>{
 const p=withIsland(),b=p.buildings[0];b.runs[0].at=[9.5,8];
 b.rooms.unshift({...structuredClone(b.rooms[1]),id:'ghost-room',state:'ghost'},
  {...structuredClone(b.rooms[1]),id:'proposal-room',state:'proposal'},
  {...structuredClone(b.rooms[1]),id:'other-level',level:'upper'});
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  fire(document.body,'keydown',{key:'ArrowRight',shiftKey:true});await flush();
  assert.deepEqual(h.ops.at(-1).host,{floor:'right'});assert.deepEqual(h.ops.at(-1).at,[10.5,8]);
  assert.equal(sceneRows(h.getPlan()).find(r=>r.id==='run:0').parent.id,'right');
  fire(document.body,'keydown',{key:'ArrowLeft',shiftKey:true});await flush();
  assert.deepEqual(h.ops.at(-1).host,{floor:'left'});
  // Past every room: the host stays and the island shows red.
  const {runFit}=await import(file('static/twin/kitchen_runs.js'));
  const maxX=Math.max(...h.getPlan().buildings[0].rooms.flatMap(r=>r.polygon.map(v=>v[0])));
  for(let i=0;i<Math.ceil(maxX-9.5)+2;i++){fire(document.body,'keydown',{key:'ArrowRight',shiftKey:true});await flush();}
  const last=h.ops.at(-1),island=h.getPlan().buildings[0].runs[0];
  assert.ok(last.at[0]>maxX,'nudged past the plan');assert.equal('host' in last,false);
  assert.ok(runFit(h.getPlan().buildings[0],island).some(i=>i.kind==='room'),JSON.stringify(runFit(h.getPlan().buildings[0],island)));
 }finally{h.dispose();}
});
finish();
"""

if __name__ == '__main__':
    from tools.demo_seed import kitchen_table_demo_model
    from test_twin_runs_contract import joined_building
    from test_twin_room_fireplaces_contract import building
    from services import twin_model, twin_model_bridge as bridge, twin_model_ops
    model = twin_model.normalize(dict(schema=twin_model.SCHEMA, units='ft', site={}, buildings=[building()]))[0]
    plan = bridge.flatten(model)
    joined_plan=bridge.flatten(twin_model.normalize(dict(schema=twin_model.SCHEMA,units='ft',site={},buildings=[joined_building()]))[0])
    model = twin_model_ops.apply(model, dict(op='add_run', building='demo', wall='middle', side='left', at=8, elements=[dict(type='base')]))[0]
    server_plan = bridge.flatten(twin_model_ops.apply(model, dict(op='update_run', building='demo', run='run:0', at=9.125))[0])
    kit = json.loads((ROOT/'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8')); kit['manifest'] = {}
    code, output = run_node(DRIVER, dict(root=ROOT.as_posix(),roomPlan=plan,joinedPlan=joined_plan,serverPlan=server_plan,patioPlan=plan,tableDemo=bridge.flatten(kitchen_table_demo_model()),household={},kit=kit), timeout=120)
    if code:
        print(output)
    else:
        # Three dumps entire geometries for each bad bound. Keep successful
        # runs readable while still reporting every diagnostic's count; failed
        # assertions retain the complete output above.
        print('\n'.join(line for line in output.splitlines() if line.startswith('  ok ') or line.endswith('passed')))
        warnings = output.count('Computed min/max have NaN')
        if warnings:
            print(f'  warning: {warnings} Three NaN-bound diagnostics during default-run generation')
    sys.exit(code or (1 if 'Computed min/max have NaN' in output else 0))
