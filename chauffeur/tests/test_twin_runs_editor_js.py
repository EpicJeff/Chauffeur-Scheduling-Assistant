"""Kitchen hand path through the mounted editor, with real server slide parity."""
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
await test('slide handle and gizmo cross both joints and clamp at true ends',async()=>{
 const {transformOperation}=await import(file('static/twin/editor/transform_caps.js'));
 const p=structuredClone(input.joinedPlan),b=p.buildings[0];b.runs=[{id:'run:0',host:{wall:'south',side:'left'},at:5,elements:[{type:'base',width_in:36}]}];
 const h=await mountRealEditor(p);try{
  h.view.setPlanCamera('demo:ground');h.view.setView('demo:ground');
  const selection={kind:'run',id:'run:0',building:'demo'};
  const handles=createHandles({view:h.view,getPlan:h.getPlan,getSelection:()=>selection,canEdit:()=>true,drag:{},signal:h.abort.signal,
   onCommit:async(op,{local})=>{h.ops.push(op);h.setPlanOnly(local);await h.view.settle(local);}});
  const event=at=>{const [clientX,clientY]=h.view.screenOfFloor(...at.slice(0,2),'demo:ground',at[2]);return{clientX,clientY};};
  for(const [by,at] of [[-6,-1],[11,10],[20,11.75],[-50,-2.75]]){
   const middle=handles.handles().find(x=>x.kind==='run_middle');assert.ok(middle);
   assert.ok(handles.begin(event(middle.at),middle));await handles.commit(by);near(h.ops.at(-1).at,at);
   assert.equal(h.getPlan().buildings[0].runs[0].host.wall,'south');
  }
  near(transformOperation(h.getPlan(),selection,{move:[12,0,0]}).at,9.25);
  near(transformOperation(h.getPlan(),selection,{move:[50,0,0]}).at,11.75);
  const right=structuredClone(p);right.buildings[0].runs[0].host.side='right';
  const wall=right.buildings[0].walls.find(w=>w.id==='south');[wall.from,wall.to]=[wall.to,wall.from];wall.joints?.reverse();
  near(transformOperation(right,selection,{move:[50,0,0]}).at,-5.75);
  near(transformOperation(right,selection,{move:[-50,0,0]}).at,8.75);
 }finally{h.dispose();}
});
await test('arrow keys cross split joints and stop without an op at true ends',async()=>{
 const p=structuredClone(input.joinedPlan);p.buildings[0].runs=[{id:'run:0',host:{wall:'south',side:'left'},at:5.5,elements:[{type:'base',width_in:36}]}];
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  const key=async(key,shiftKey=false)=>{fire(document.body,'keydown',{key,shiftKey});await flush();};
  await key('ArrowRight');near(h.ops.at(-1).at,5.5+1/12);
  await key('ArrowUp',true);near(h.ops.at(-1).at,6.5+1/12);
  assert.equal(h.getPlan().buildings[0].runs[0].host.wall,'south');
  for(let i=0;i<6;i++)await key('ArrowRight',true);
  near(h.ops.at(-1).at,11.75);let count=h.ops.length;
  await key('ArrowUp');await key('ArrowRight',true);assert.equal(h.ops.length,count);
  for(let i=0;i<15;i++)await key('ArrowDown',true);
  near(h.ops.at(-1).at,-2.75);count=h.ops.length;
  await key('ArrowLeft');await key('ArrowDown',true);assert.equal(h.ops.length,count);
  await key('ArrowUp');near(h.ops.at(-1).at,-2.75+1/12);
  await key('ArrowLeft');near(h.ops.at(-1).at,-2.75);
 }finally{h.dispose();}
});
await test('appliance type changes discard Library model; tall uppers are hidden',async()=>{
 const h=await mountRealEditor(withRun([{type:'fridge',model:'old'}]));try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});await change('Element 1 type','dishwasher');
  assert.equal('model' in h.ops.at(-1).elements[0],false);
  for(const type of ['pantry','oven_tower']){await change('Element 1 type',type);assert.equal(card().querySelector('[aria-label="Element 1 upper"]'),null);}
 }finally{h.dispose();}
});
await test('room contract building mounts finite pick proxies and walls still pick',async()=>{
 const h=await mountRealEditor(roomPlan());try{
  let walls=0;h.view.scene.traverse(o=>{if(o.isMesh&&o.layers.isEnabled(31)&&o.userData.kind==='wall'){
   walls++;assert.ok(Array.from(o.geometry.attributes.position.array).every(Number.isFinite),'finite wall pick '+o.userData.pieceId);
   o.geometry.computeBoundingBox();assert.ok(Number.isFinite(o.geometry.boundingBox.min.x));
   o.updateWorldMatrix(true,false);const centre=o.geometry.boundingBox.getCenter(new THREE.Vector3()).applyMatrix4(o.matrixWorld);
   const ray=new THREE.Raycaster(centre.clone().add(new THREE.Vector3(0,0,100)),new THREE.Vector3(0,0,-1));
   // Test both axes since the contract includes north/south and east/west walls.
   ray.layers.enable(31);let hits=ray.intersectObject(o);if(!hits.length){ray.set(centre.clone().add(new THREE.Vector3(100,0,0)),new THREE.Vector3(-1,0,0));hits=ray.intersectObject(o);}
   assert.ok(hits.length,'wall proxy still picks');
  }});assert.ok(walls>=4);
 }finally{h.dispose();}
});
await test('refused card edits restore number, select and checkbox and mark invalid',async()=>{
 const {drawRunShelf}=await import(file('static/twin/editor/run_shelf.js'));
 const p=withRun(),host=document.createElement('div');document.body.append(host);
 drawRunShelf(host,{kind:'run',piece:p.buildings[0].runs[0],building:p.buildings[0]},
  {getPlan:()=>p,getKit:kit,canEdit:()=>true,queue:fn=>fn(),op:async()=>{throw Error('Refused');},report(){},ownSlot(){}});
 for(const [label,value,original] of [['Element 1 width (in)','42','18'],['Door','slab','shaker'],['Crown',true,false]]){
  const el=host.querySelector(`[aria-label="${label}"]`);if(el.type==='checkbox')el.checked=value;else el.value=value;
  fire(el,'change');await flush();assert.equal(el.type==='checkbox'?el.checked:el.value,original);assert.equal(el.getAttribute('aria-invalid'),'true');
 }
 host.remove();
});
await test('cleared and non-finite card numbers restore baseline without saving',async()=>{
 const {drawRunShelf}=await import(file('static/twin/editor/run_shelf.js'));
 const p=withRun(),host=document.createElement('div'),ops=[],errors=[];document.body.append(host);
 try{
  drawRunShelf(host,{kind:'run',piece:p.buildings[0].runs[0],building:p.buildings[0]},
   {getPlan:()=>p,getKit:kit,canEdit:()=>true,queue:fn=>fn(),op:async op=>ops.push(op),report:err=>errors.push(err.message),ownSlot(){}});
  const el=host.querySelector('[aria-label="Element 1 width (in)"]');
  for(const value of ['', '1e309']){
   el.value=value;fire(el,'change');await flush();
   assert.equal(el.value,'18');assert.equal(el.getAttribute('aria-invalid'),'true');
   assert.deepEqual(ops,[]);assert.equal(errors.at(-1),'Choose a finite number.');
  }
  el.value='24';fire(el,'change');await flush();assert.equal(ops.length,1);assert.equal(el.getAttribute('aria-invalid'),'false');
 }finally{host.remove();}
});
await test('Kitchen cost uses singular and plural draws',async()=>{
 const {drawRunShelf}=await import(file('static/twin/editor/run_shelf.js'));
 const p=withRun(),host=document.createElement('div');document.body.append(host);let refresh,draws=1;
 try{
  drawRunShelf(host,{kind:'run',piece:p.buildings[0].runs[0],building:p.buildings[0]},
   {getPlan:()=>p,getKit:kit,canEdit:()=>true,queue:fn=>fn(),op:async()=>{},report(){},ownSlot:slot=>{if(slot.refresh)refresh=slot.refresh;},kitchenStats:()=>({triangles:12,tier:'High',draws})});
  const cost=host.querySelector('[data-run-cost]');assert.ok(cost.textContent.includes('1 draw for all kitchens'));
  draws=2;refresh();assert.ok(cost.textContent.includes('2 draws for all kitchens'));
 }finally{host.remove();}
});
await test('handles and gizmo origins use run midpoint on both wall sides',async()=>{
 const {runFrame}=await import(file('static/twin/kitchen_runs.js'));
 const {transformCaps,transformOrigin,transformRecord}=await import(file('static/twin/editor/transform_caps.js'));
 for(const side of ['left','right']){
  const p=withRun([{type:'base',width_in:36}],6);p.buildings[0].runs[0].host.side=side;
  const h=await mountRealEditor(p);try{
   const selection={kind:'run',id:'run:0',building:'demo'},f=runFrame(p.buildings[0],p.buildings[0].runs[0]);
   const expected=[...f.face.map((v,i)=>v+f.along[i]*(side==='left'?-1:1)*f.width_ft/2),f.floor];
   const handles=createHandles({view:h.view,getPlan:h.getPlan,getSelection:()=>selection,canEdit:()=>true,drag:{},signal:h.abort.signal,onCommit(){}});
   handles.handles().find(x=>x.kind==='run_middle').at.forEach((v,i)=>near(v,expected[i]));
   transformCaps(p,selection).frame.origin.forEach((v,i)=>near(v,expected[i]));
   transformOrigin(p,transformRecord(p,selection)).forEach((v,i)=>near(v,expected[i]));
  }finally{h.dispose();}
 }
});
await test('refused slide onto a wall outside the room sends no operation',async()=>{
 const p=withRun();p.buildings[0].rooms.find(r=>r.id==='left').polygon=[[0,4],[10,4],[10,16],[0,16]];
 const h=await mountRealEditor(p);try{
  h.view.setPlanCamera('demo:ground');h.view.setView('demo:ground');
  const handles=createHandles({view:h.view,getPlan:h.getPlan,getSelection:()=>({kind:'run',id:'run:0',building:'demo'}),canEdit:()=>true,drag:{},signal:h.abort.signal,onCommit:op=>h.ops.push(op)});
  const middle=handles.handles().find(x=>x.kind==='run_middle'),e=at=>{const [clientX,clientY]=h.view.screenOfFloor(...at.slice(0,2),'demo:ground',at[2]);return {clientX,clientY};};
  assert.ok(handles.begin(e(middle.at),middle));handles.update(e([middle.at[0],middle.at[1]-6,middle.at[2]]),{free:true});await handles.finish();assert.deepEqual(h.ops,[]);
 }finally{h.dispose();}
});
await test('Kitchen cost reads the current merged meshes and add has no count cap',async()=>{
 const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
 const p=withRun(Array.from({length:41},()=>({type:'base',width_in:9,upper:{type:'none'}})),15);
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  const stats=kitchenStats(h.view.scene,{building:'demo',run:'run:0',tier:h.view.tier});
  assert.ok(stats.triangles>0&&stats.draws>0);assert.deepEqual(h.view.kitchenStats('demo','run:0'),stats);
  const cost=card().querySelector('[data-run-cost]');assert.ok(cost.textContent.includes(stats.triangles.toLocaleString()+' triangles'));assert.ok(cost.textContent.includes(stats.draws+' draws'));
  assert.equal([...card().querySelectorAll('button')].find(b=>b.textContent==='Add element').disabled,false);await press('Add element');assert.equal(h.ops.at(-1).elements.length,42);
 }finally{h.dispose();}
});
await test('Kitchen tool uses clicked wall face, side, left end, default and refusal',async()=>{
 for(const side of ['left','right']){
  const h=await mountRealEditor(roomPlan());let draw;try{
   const menu=document.createElement('details');menu.id='editor-structure-menu';const summary=document.createElement('summary');menu.append(summary,document.getElementById('rail-add-run'));document.body.append(menu);
   h.view.setPlanCamera('demo:ground');h.view.setView('demo:ground');let refuse=false,point=[10,8,6];
   draw=createDraw({view:h.view,tools:h.tools,getPlan:h.getPlan,canEdit:()=>true,signal:h.abort.signal,panel:{message(){}},gesture:fn=>fn(),op:async op=>{if(refuse)throw new Error('Kitchen refused.');h.ops.push(op);h.setPlanOnly(applyLocal(h.getPlan(),op).plan);await h.view.settle(h.getPlan());h.tools.refresh();},surfaceAt:()=>({kind:'wall',piece:h.getPlan().buildings[0].walls.find(w=>w.id==='middle'),building:h.getPlan().buildings[0],side,point})});
   const add=async()=>{document.getElementById('rail-add-run').click();await flush();assert.equal(document.getElementById('draw-note').textContent,'Click a wall inside a room where the kitchen goes.');assert.equal(summary.getAttribute('aria-pressed'),'true');const [clientX,clientY]=h.view.screenOfFloor(10,8,'demo:ground');draw.pointerDown({pointerId:9,clientX,clientY});draw.pointerUp({pointerId:9,clientX,clientY},false);await flush();};
   await add();assert.equal(h.ops[0].op,'add_run');assert.equal(h.ops[0].wall,'middle');assert.equal(h.ops[0].side,side);near(h.ops[0].at,8);assert.equal(h.tools.selected().kind,'run');assert.equal(h.ops[0].elements.length,3);
   // At a blocked clicked end, leave placement to the op's free-span default.
   point=[10,8,6];await add();assert.equal('at' in h.ops[1],false);assert.equal(h.ops[1].op,'add_run');
   // Clamp the clicked left end to the clear wall span in either direction.
   await h.setPlan(roomPlan());h.tools.refresh();point=[10,side==='left'?1:15,6];await add();const placed=h.ops.at(-1);near(placed.at,side==='left'?6.75:9.25);
   refuse=true;await add();assert.equal(document.getElementById('draw-note').textContent,'Kitchen refused.');draw.cancel();
  }finally{draw?.cancel();h.dispose();}
 }
});
await test('Kitchen add preserves clicked end across a joint on a short anchor',async()=>{
 const h=await mountRealEditor(structuredClone(input.joinedPlan));let draw;try{
  h.view.setPlanCamera('demo:ground');h.view.setView('demo:ground');
  draw=createDraw({view:h.view,tools:h.tools,getPlan:h.getPlan,canEdit:()=>true,signal:h.abort.signal,panel:{message(){}},gesture:fn=>fn(),
   op:async op=>{h.ops.push(op);h.setPlanOnly(applyLocal(h.getPlan(),op).plan);await h.view.settle(h.getPlan());h.tools.refresh();},
   surfaceAt:()=>({kind:'wall',piece:h.getPlan().buildings[0].walls.find(w=>w.id==='south'),building:h.getPlan().buildings[0],side:'left',point:[8,0,1]})});
  document.getElementById('rail-add-run').click();await flush();
  const [clientX,clientY]=h.view.screenOfFloor(8,0,'demo:ground');
  draw.pointerDown({pointerId:9,clientX,clientY});draw.pointerUp({pointerId:9,clientX,clientY},false);await flush();
  assert.equal(h.ops.length,1);near(h.ops[0].at,2);assert.equal(h.ops[0].elements.length,3);
  near(h.getPlan().buildings[0].runs[0].at,2);
 }finally{draw?.cancel();h.dispose();}
});
await test('element rows reset type defaults and emit whole arrays for every action',async()=>{
 const h=await mountRealEditor(withRun([{type:'fridge',variant:'panel',width_in:48,upper:{type:'glass'},model:'old'},{type:'sink'}]));try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});assert.equal(card().querySelectorAll('[data-run-element]').length,2);
  await change('Element 1 type','pantry');assert.deepEqual(h.ops.at(-1).elements[0],{type:'pantry',width_in:24});
  await change('Element 1 type','base');await change('Element 1 width (in)',100);assert.equal(h.ops.at(-1).elements[0].width_in,48);
  await change('Element 1 variant','drawers');await change('Element 1 upper','shelf');assert.equal(h.ops.at(-1).elements[0].upper.type,'shelf');
  await press('Move right',card().querySelector('[data-run-element="0"]'));assert.equal(h.ops.at(-1).elements[1].variant,'drawers');
  await press('Move left',card().querySelector('[data-run-element="1"]'));assert.equal(h.ops.at(-1).elements[0].variant,'drawers');
  await press('Remove',card().querySelector('[data-run-element="1"]'));assert.equal(h.ops.at(-1).elements.length,1);assert.ok([...card().querySelectorAll('button')].find(b=>b.textContent==='Remove').disabled);
  await press('Add element');assert.deepEqual(h.ops.at(-1).elements.at(-1),{type:'base',width_in:18});
  await change('Element 1 type','dishwasher');const row=card().querySelector('[data-run-element="0"]');fire(row.querySelector('[data-library-slot="Model"]'),'chf-library-slot-drag',{detail:{phase:'drop',entry:{id:'demo-dishwasher',kind:'model',object_kind:'dishwasher'}}});await flush();assert.equal(h.ops.at(-1).elements[0].model,'demo-dishwasher');
  assert.ok(h.ops.every(op=>op.op==='update_run'));assert.deepEqual(h.alerts,[]);
 }finally{h.dispose();}
});
await test('style, uppers, materials, fit and delete through Kitchen card',async()=>{
 const p=withRun([{type:'sink'}],1);p.buildings[0].openings=[{id:'window',wall:'middle',kind:'window',at:1,width:3,sill:2,head:7}];
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});assert.ok(card().textContent.includes('Kitchen'));assert.ok(card().querySelector('[data-run-fit]').textContent.includes('past the wall end'));assert.equal(card().querySelector('[data-run-fit]').querySelector('[data-danger]').style.color,'#f87171');assert.ok(card().textContent.includes('stops at the window'));
  for(const [label,value,key] of [['Door','slab','door'],['Hardware','cup','hardware'],['Toe kick',false,'toe_kick'],['Crown',true,'crown']]){await change(label,value);assert.equal(h.ops.at(-1).style[key],value);}
  await change('Bottom height (in)',60);assert.equal(h.ops.at(-1).uppers.bottom_in,60);await change('Height (in)',24);assert.equal(h.ops.at(-1).uppers.height_in,24);
  fire(card().querySelector('[data-material-slot="Counter"]'),'chf-library-slot-drag',{detail:{phase:'drop',entry:{id:'porch_brick',kind:'material',name:'Brick'}}});await flush();assert.deepEqual(h.ops.at(-1).materials.counter,{id:'porch_brick'});
  await press('Delete');assert.deepEqual(h.confirms.at(-1),['Delete this kitchen?','Undo restores the kitchen.','Delete','Cancel']);assert.equal(h.ops.at(-1).op,'delete_run');assert.equal(h.tools.selected().pieceId,'left');
 }finally{h.dispose();}
 const clean=await mountRealEditor(withRun());try{clean.tools.select({pieceId:'run:0',buildingId:'demo'});assert.ok(card().textContent.includes('Fits the wall.'));assert.equal(card().querySelector('[data-run-fit]').querySelector('h4').textContent,'Fit');assert.ok(!card().querySelector('[aria-label="Corner"]'));}finally{clean.dispose();}
});
await test('corner controls belong to owner and explain short arms',async()=>{
 const p=roomPlan(),b=p.buildings[0];b.runs=[{id:'run:0',host:{wall:'middle',side:'left'},at:.25,corners:{start:'lazy_susan'},elements:[{type:'base',width_in:24}]},{id:'run:1',host:{wall:'south',side:'left'},at:9.8,elements:[{type:'base',width_in:24}]}];
 const {runCorners}=await import(file('static/twin/kitchen_runs.js'));assert.equal(runCorners(b)[0].owner,'run:0');
 const h=await mountRealEditor(p);try{h.tools.select({pieceId:'run:0',buildingId:'demo'});const section=card().querySelector('[aria-label="Corner"]');assert.ok(section);assert.equal(section.querySelector('select').value,'blind');assert.ok(section.textContent.includes('Lazy susan needs both arms 36 in or longer.'));assert.ok([...section.querySelector('select').children].find(o=>o.value==='lazy_susan').disabled);h.tools.select({pieceId:'run:1',buildingId:'demo'});assert.ok(!card().querySelector('[aria-label="Corner"]'));
 const long=structuredClone(p);long.buildings[0].runs.forEach(r=>{r.elements=[{type:'base',width_in:36}];delete r.corners;});await h.setPlan(long);h.tools.select({pieceId:'run:0',buildingId:'demo'});await change('Left corner','lazy_susan');assert.equal(h.ops.at(-1).corners.start,'lazy_susan');}finally{h.dispose();}
});
await test('corner style is disabled when the owner end is a 30 in range',async()=>{
 const p=roomPlan(),b=p.buildings[0];b.runs=[{id:'run:0',host:{wall:'middle',side:'left'},at:.25,elements:[{type:'range',width_in:30},{type:'base',width_in:36}]},{id:'run:1',host:{wall:'south',side:'left'},at:9.8,elements:[{type:'base',width_in:48}]}];
 const {runCorners}=await import(file('static/twin/kitchen_runs.js'));assert.equal(runCorners(b)[0].owner_end,'start');
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  const section=card().querySelector('[aria-label="Corner"]');assert.ok(section);
  assert.equal(section.querySelector('select').disabled,true);
  assert.ok(section.textContent.includes('The end cabinet must be a base 36 in or wider.'));
  assert.ok(!section.textContent.includes('Lazy susan needs both arms'));
 }finally{h.dispose();}
});
await test('scene Kitchen row, search, focus, hide, lock, batch and vanished selection',async()=>{
 const p=withRun();p.buildings[0].runs.push({...p.buildings[0].runs[0],id:'run:1',at:12});const h=await mountRealEditor(p);try{
  const {propertyPath}=await import(file('static/twin/editor/dock.js'));assert.deepEqual(propertyPath(findPiece(h.getPlan(),'run:0','demo')).crumbs,['left','Kitchen']);
  const row=sceneRows(h.getPlan()).find(r=>r.id==='run:0');assert.equal(row.name,'Kitchen');assert.equal(row.parent.id,'left');const {sceneSearch}=await import(file('static/twin/editor/scene_tree.js'));assert.ok(sceneSearch(sceneRows(h.getPlan()),'kitchen').matches.has(row.key));
  const focus=createRoomSelection({view:h.view,getPlan:h.getPlan});focus.select({kind:'run',id:'run:0',building:'demo'});focus.back();assert.equal(focus.current().id,'left');
  h.tools.select({pieceId:'run:0',buildingId:'demo'});h.visibility.hide('run:0');assert.ok(!h.visibility.isPickable(row));h.visibility.show('run:0');h.tools.select(null);h.visibility.lock('left');assert.ok(!h.visibility.isPickable(row));h.view.pickAll=()=>[{id:'run:0',kind:'run',building:'demo'}];h.view.pick=()=>null;h.clickCanvas(400,400);await flush();assert.match(document.getElementById('editor-status').textContent,/This kitchen is locked/);h.visibility.unlock('left');h.tools.select({pieceId:'run:0',buildingId:'demo'});
  await h.setPlan(applyLocal(p,{op:'delete_run',building:'demo',run:'run:0'}).plan);h.tools.refresh();assert.equal(h.tools.selected().pieceId,'left');await h.setPlan(p);h.tools.refresh();assert.equal(h.tools.selected().pieceId,'run:0');
  h.tools.selectionStore.set(p.buildings[0].runs.map(r=>({pieceId:r.id,buildingId:'demo',kind:'run'})));fire(document.body,'keydown',{key:'Delete'});await flush();assert.equal(h.getPlan().buildings[0].runs.length,0);assert.equal(h.tools.selected().pieceId,'left');
 }finally{h.dispose();}
});
await test('slide preview and typed entry match the real server, cancel restores',async()=>{
 const h=await mountRealEditor(withRun());try{
  h.view.setPlanCamera('demo:ground');h.view.setView('demo:ground');h.tools.select({pieceId:'run:0',buildingId:'demo'});
  const handles=createHandles({view:h.view,getPlan:h.getPlan,getSelection:()=>({kind:'run',id:'run:0',building:'demo'}),canEdit:()=>true,drag:{},signal:h.abort.signal,onCommit:async(op,{local})=>{assert.equal(op.op,'update_run');near(op.at,9.125);assert.deepEqual(local.buildings[0].runs[0],input.serverPlan.buildings[0].runs[0]);
   const {buildTwin}=await import(file('static/twin/twin_generator.js'));const {fingerprintScene}=await import(file('static/twin/scene_parity.js'));
   const cold=buildTwin(input.serverPlan,kit(),'high',{editableLevel:'demo:ground'});await cold.ready;
   const signature=root=>[...fingerprintScene(root).values()].filter(r=>r.owner==='demo:run:0').map(r=>[r.hash,r.count]).sort((a,b)=>a[0]-b[0]);
   assert.deepEqual(signature(h.view.scene),signature(cold.root),'drawn slide preview matches server cold geometry');h.ops.push(op);h.setPlanOnly(local);await h.view.settle(local);}});
  const event=at=>{const [clientX,clientY]=h.view.screenOfFloor(...at.slice(0,2),'demo:ground',at[2]);return{clientX,clientY};};
  const middle=handles.handles().find(h=>h.kind==='run_middle');assert.ok(middle);assert.equal(handles.handles().filter(h=>h.kind.startsWith('run_')).length,1);assert.ok(handles.begin(event(middle.at),middle));handles.update(event([middle.at[0],9,middle.at[2]]));await h.view.previewRun();await handles.finish(true);assert.equal(h.ops.length,0);
  handles.begin(event(middle.at),middle);await handles.commit(1.125);assert.equal(h.ops.length,1);
  const {transformOperation,transformCaps}=await import(file('static/twin/editor/transform_caps.js'));const ref={kind:'run',pieceId:'run:0',buildingId:'demo'};assert.ok(transformCaps(h.getPlan(),ref));near(transformOperation(h.getPlan(),ref,{move:[0,1,0]}).at,10.125);
 }finally{h.dispose();}
});
await test('Kitchen gizmo slides, commits and restores cancellation',async()=>{
 const {createGizmo3d}=await import(file('static/twin/editor/gizmo3d.js'));
 const h=await mountRealEditor(withRun());let gizmo;try{
  h.view.previewRun=h.view.previewRoomFireplace.bind(h.view);
  h.view.previewRoomFireplace=()=>{throw Error('Kitchen must use previewRun');};
  h.view.setPlanCamera('demo:ground');h.view.setView('demo:ground');const layer=document.createElement('div');document.body.append(layer);
  gizmo=createGizmo3d({view:h.view,layer,getPlan:h.getPlan,getSelection:()=>({kind:'run',id:'run:0',building:'demo'}),getTool:()=> 'move',op:async op=>{h.ops.push(op);h.setPlanOnly(applyLocal(h.getPlan(),op).plan);await h.view.settle(h.getPlan());}});
  gizmo.setSpace('local');gizmo.draw();const handle=gizmo.handles().find(h=>h.kind==='gizmo_move_x');assert.ok(handle);
  const event=handle=>{const [clientX,clientY]=h.view.screenOfFloor(handle.at[0],handle.at[1],'demo:ground',handle.at[2]);return{clientX,clientY};};
  assert.ok(gizmo.begin(event(handle),handle));await gizmo.commit(1.25);assert.equal(h.ops.at(-1).op,'update_run');near(h.ops.at(-1).at,9.25);
  gizmo.draw();const again=gizmo.handles().find(h=>h.kind==='gizmo_move_x'),e=event(again);gizmo.begin(e,again);gizmo.update(e,{free:true,typed:1});await gizmo.pointerUp(e,true);assert.equal(h.ops.length,1);near(h.getPlan().buildings[0].runs[0].at,9.25);
 }finally{gizmo?.dispose();h.dispose();}
});
finish();
"""

if __name__ == '__main__':
    from test_twin_runs_contract import joined_building
    from test_twin_room_fireplaces_contract import building
    from services import twin_model, twin_model_bridge as bridge, twin_model_ops
    model = twin_model.normalize(dict(schema=twin_model.SCHEMA, units='ft', site={}, buildings=[building()]))[0]
    plan = bridge.flatten(model)
    joined_plan=bridge.flatten(twin_model.normalize(dict(schema=twin_model.SCHEMA,units='ft',site={},buildings=[joined_building()]))[0])
    model = twin_model_ops.apply(model, dict(op='add_run', building='demo', wall='middle', side='left', at=8, elements=[dict(type='base')]))[0]
    server_plan = bridge.flatten(twin_model_ops.apply(model, dict(op='update_run', building='demo', run='run:0', at=9.125))[0])
    kit = json.loads((ROOT/'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8')); kit['manifest'] = {}
    code, output = run_node(DRIVER, dict(root=ROOT.as_posix(),roomPlan=plan,joinedPlan=joined_plan,serverPlan=server_plan,patioPlan=plan,household={},kit=kit), timeout=180)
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
