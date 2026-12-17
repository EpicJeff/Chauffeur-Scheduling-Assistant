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
await test('appliance and laundry model slots accept furniture imports and explain refused selections',async()=>{
 const {drawRunShelf}=await import(file('static/twin/editor/run_shelf.js'));
 for(const type of ['fridge','laundry']){
  const p=withRun([{type}]),b=p.buildings[0],r=b.runs[0];if(type==='laundry')r.kind='built_in';
  let selected={id:'import-fridge',kind:'furniture',name:'Imported fridge'};const listeners=new Set(),refresh=()=>listeners.forEach(fn=>fn());const host=document.createElement('div'),ops=[],owned=[];
  document.body.append(host);
  try{
   drawRunShelf(host,{kind:'run',piece:r,building:b},{getPlan:()=>p,getKit:()=>({...kit(),manifest:{'builtin-lamp':{kind:'lamp',name:'Floor lamp'},'builtin-oak':{kind:'material',name:'Oak'}}}),canEdit:()=>true,queue:fn=>fn(),op:async op=>ops.push(op),report(){},ownSlot:slot=>owned.push(slot),library:{selected:()=>selected,onSelect:fn=>{listeners.add(fn);return()=>listeners.delete(fn);},reveal:async()=>{}}});
   const use=host.querySelector('[data-slot-use]');assert.equal(use.disabled,false);assert.equal(use.textContent,'Use Imported fridge');
   fire(use,'click');await flush();assert.equal(ops.at(-1).elements[0].model,'import-fridge');
   for(const entry of [{id:'import-oak',kind:'material',name:'Oak'},{id:'import-door',kind:'door',name:'Door'},{id:'import-window',kind:'window',name:'Window'},{id:'mix-demo',kind:'mix',name:'Plant mix'}]){
    selected=entry;refresh();assert.equal(use.disabled,true);assert.equal(use.textContent,'Use selected');
    assert.ok(use.title.includes(`${entry.name} is a ${entry.kind}`));assert.equal(use.getAttribute('aria-label'),use.title);
    const count=ops.length;fire(use,'click');await flush();assert.equal(ops.length,count,'refusal cannot save');
   }
   selected={id:'builtin-lamp',name:'Floor lamp'};refresh();assert.equal(use.disabled,false,'manifest lamp is a 3D model');
   fire(use,'click');await flush();assert.equal(ops.at(-1).elements[0].model,'builtin-lamp');
   selected={id:'builtin-oak'};refresh();assert.equal(use.disabled,true);
   assert.equal(use.title,'Pick a 3D model in the Library (Oak is a material)','reason uses merged manifest record');
   selected={id:'missing-kind',name:'Unknown'};refresh();assert.equal(use.disabled,true);
   assert.equal(use.title,'Pick a 3D model in the Library (Unknown is not a 3D model)');
   selected={id:'import-other',kind:'decor',name:'Other import'};refresh();assert.equal(use.disabled,false);
   fire(use,'click');await flush();assert.equal(ops.at(-1).elements[0].model,'import-other');
  }finally{owned.forEach(s=>s.dispose?.());host.remove();}
 }
});
await test('firebox slot accepts furniture imports without widening mount suggestions',async()=>{
 const {drawRoomFireplaceShelf}=await import(file('static/twin/editor/room_fireplace_shelf.js'));
 const {fitsFirebox}=await import(file('static/twin/model_anchors.js'));
 const p=roomPlan(),b=p.buildings[0],fp={id:'fire:0',host:{wall:'middle',side:'left'},at:8};b.fireplaces=[fp];
 let selected={id:'import-plain',kind:'furniture',name:'Plain import'};const listeners=new Set(),slots=[],ops=[],host=document.createElement('div');
 try{
  drawRoomFireplaceShelf(host,{kind:'room_fireplace',building:b,piece:fp,room:b.rooms[0]},
   {getPlan:()=>p,getKit:kit,canEdit:()=>true,queue:fn=>fn(),op:async op=>ops.push(op),report:e=>{throw e;},ownSlot:s=>slots.push(s),library:{selected:()=>selected,onSelect:fn=>{listeners.add(fn);return()=>listeners.delete(fn);},reveal:async()=>{}}});
  const use=host.querySelector('[data-slot-use]');assert.equal(use.disabled,false);assert.equal(fitsFirebox(selected),false,'Library mount rule stays strict');
  fire(use,'click');await flush();assert.equal(ops.at(-1).model,'import-plain');
  for(const kind of ['material','door','window']){
   selected={id:'import-'+kind,kind,name:kind,anchors:[{kind:'effect',effect:'fire'}]};listeners.forEach(fn=>fn());assert.equal(use.disabled,true,kind+' refused even with fire anchor');
  }
 }finally{slots.forEach(s=>s.dispose?.());host.remove();}
});
await test('card preview uses live fit and settled refresh keeps the ordinary fit path',async()=>{
 const {drawRunShelf}=await import(file('static/twin/editor/run_shelf.js'));
 const p=withRun(),b=p.buildings[0],r=b.runs[0],host=document.createElement('div');let shelf,calls=0;
 try{
  drawRunShelf(host,{kind:'run',piece:r,building:b},{getPlan:()=>p,getKit:kit,canEdit:()=>true,queue:fn=>fn(),op:async()=>{},report(){},ownSlot:s=>{if(s.previewRun)shelf=s;},liveRunFit:(building,run)=>{calls++;assert.equal(building.id,b.id);assert.equal(run.id,r.id);return [{kind:'run',message:'Cached live fit'}];}});
  assert.equal(calls,0);shelf.previewRun(p);assert.equal(calls,1);assert.match(host.querySelector('[data-run-fit]').textContent,/Cached live fit/);
  shelf.refresh();assert.equal(calls,1);assert.ok(!host.querySelector('[data-run-fit]').textContent.includes('Cached live fit'));
 }finally{host.remove();}
});
await test('built-in depth fields save lower and upper depths',async()=>{
 const p=withRun([{type:'cabinet'}]);p.buildings[0].runs[0].kind='built_in';
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  assert.equal(card().querySelector('[aria-label="Element 1 Depth (in)"]').placeholder,'15');
  await change('Element 1 Depth (in)',30);await change('Element 1 Upper depth (in)',18);
  assert.equal(h.ops.at(-1).elements[0].depth_in,30);assert.equal(h.ops.at(-1).elements[0].upper.depth_in,18);
 }finally{h.dispose();}
});
await test('hook fields hide depth and fillers inherit the neighbour placeholder',async()=>{
 const p=withRun([{type:'hook_rail'},{type:'seat',upper:{type:'hooks'}},{type:'desk',depth_in:24},{type:'filler'}]);p.buildings[0].runs[0].kind='built_in';
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  assert.equal(card().querySelector('[aria-label="Element 1 Depth (in)"]'),null);
  assert.equal(card().querySelector('[aria-label="Element 2 Upper depth (in)"]'),null);
  assert.equal(card().querySelector('[aria-label="Element 4 Depth (in)"]').placeholder,'24');
 }finally{h.dispose();}
});
await test('low upper bottom shows a card-only neutral hint',async()=>{
 const p=withRun();p.buildings[0].runs[0].uppers={bottom_in:24};const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  const hint=[...card().querySelectorAll('p')].find(p=>p.textContent==='Uppers start below the counter top.');
  assert.ok(hint);assert.equal(hint.dataset.danger,undefined);assert.equal(hint.dataset.warning,undefined);
  const {runFit}=await import(file('static/twin/kitchen_runs.js'));assert.ok(!runFit(p.buildings[0],p.buildings[0].runs[0]).some(i=>i.message===hint.textContent));
 }finally{h.dispose();}
});
await test('upper hint stops at the 36 inch counter surface',async()=>{
 const p=withRun();p.buildings[0].runs[0].uppers={bottom_in:36};const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});assert.ok(!card().textContent.includes('Uppers start below the counter top.'));
 }finally{h.dispose();}
});
await test('missing live drag controller still commits exactly once and cancels to the authored plan',async()=>{
 const {createGizmo3d}=await import(file('static/twin/editor/gizmo3d.js'));
 for(const mode of ['handles','gizmo']){
  const h=await mountRealEditor(withRun());let control;try{
   h.view.setPlanCamera('demo:ground');h.view.setView('demo:ground');
   h.view.beginRunDrag=()=>null;
   const save=async op=>{h.ops.push(op);h.setPlanOnly(applyLocal(h.getPlan(),op).plan);await h.view.settle(h.getPlan());};
   if(mode==='handles')control=createHandles({view:h.view,getPlan:h.getPlan,getSelection:()=>({kind:'run',id:'run:0',building:'demo'}),canEdit:()=>true,drag:{},signal:h.abort.signal,onCommit:save});
   else{const layer=document.createElement('div');document.body.append(layer);control=createGizmo3d({view:h.view,layer,getPlan:h.getPlan,getSelection:()=>({kind:'run',id:'run:0',building:'demo'}),getTool:()=> 'move',op:save});control.setSpace('local');}
   const begin=()=>{control.draw?.();const handle=control.handles().find(h=>h.kind===(mode==='handles'?'run_middle':'gizmo_move_x'));assert.ok(handle);
    const [clientX,clientY]=h.view.screenOfFloor(handle.at[0],handle.at[1],'demo:ground',handle.at[2]);const e={clientX,clientY};assert.ok(control.begin(e,handle));return e;};
   begin();await control.commit(1.25);assert.equal(h.ops.length,1,mode+' one operation');near(h.getPlan().buildings[0].runs[0].at,9.25);
   const authored=structuredClone(h.getPlan()),e=begin();
   if(mode==='gizmo'){control.update(e,{free:true,typed:1});await h.view.previewRoomFireplace();assert.notDeepEqual(h.view.plan,authored);await control.pointerUp(e,true);}
   else{const moved=structuredClone(authored);moved.buildings[0].runs[0].at+=1;await h.view.dragRun(moved);assert.notDeepEqual(h.view.plan,authored);await control.finish(true);}
   assert.equal(h.ops.length,1);assert.deepEqual(h.view.plan,authored,mode+' cancel restores scene');
  }finally{control?.dispose?.();h.dispose();}
 }
});
await test('beginRunDrag replaces a stale run controller',async()=>{
 const p=withRun();p.buildings[0].runs.push({...structuredClone(p.buildings[0].runs[0]),id:'run:1',at:13});const h=await mountRealEditor(p);try{
  const first=h.view.beginRunDrag('demo','run:0');assert.equal(h.view.beginRunDrag('demo','run:0'),first);
  const second=h.view.beginRunDrag('demo','run:1');assert.notEqual(first,second);assert.equal(first.parent,null);await h.view.endRunDrag({commit:false});
 }finally{h.dispose();}
});
await test('live run drag transforms one group, release settles once and cancel does not settle',async()=>{
 for(const island of [false,true]){
  const p=withRun(),b=p.buildings[0],r=b.runs[0];
  if(island){r.kind='island';r.host={floor:b.rooms[0].id};r.at=[4.75,8];}
  const h=await mountRealEditor(p);try{
   let settles=0;const settle=h.view.settle.bind(h.view);h.view.settle=async(...args)=>{settles++;return settle(...args);};
   const g=h.view.beginRunDrag('demo','run:0');assert.ok(g?.isGroup);
   for(let i=1;i<=5;i++){
    const next=structuredClone(p),nr=next.buildings[0].runs[0];
    if(island){nr.at=[4.75+i/12,8];nr.rotation=i*15;}else nr.at+=i/12;
    await h.view.dragRun(next);assert.equal(settles,0);assert.equal(g.parent!==null,true);
    const {runFit}=await import(file('static/twin/kitchen_runs.js'));assert.deepEqual(h.view.liveRunFit(next.buildings[0],nr),runFit(next.buildings[0],nr));
   }
   if(island)near(g.rotation.y,75*Math.PI/180);
   await h.view.endRunDrag({commit:false});assert.equal(settles,0);assert.equal(g.parent,null);
   h.view.beginRunDrag('demo','run:0');const next=structuredClone(p);if(island)next.buildings[0].runs[0].at[0]+=.25;else next.buildings[0].runs[0].at+=.25;
   await h.view.dragRun(next);await h.view.endRunDrag({commit:true,plan:next});assert.equal(settles,1);
  }finally{h.dispose();}
 }
});
await test('dragRun exposes synchronous preview failures to promise catch',async()=>{
 const h=await mountRealEditor(withRun());try{
  h.view.beginRunDrag('demo','run:0');const next=structuredClone(h.getPlan());
  Object.defineProperty(next.buildings[0].runs[0],'elements',{get(){throw new Error('invented preview failure');}});
  let caught=false;const result=h.view.dragRun(next);assert.equal(typeof result.catch,'function');
  await result.catch(e=>{assert.match(e.message,/invented preview failure/);caught=true;});assert.equal(caught,true);
  await h.view.endRunDrag({commit:false});
 }finally{h.dispose();}
});
await test('run fit preview refreshes the card without replacing its inputs',async()=>{
 const {drawRunShelf}=await import(file('static/twin/editor/run_shelf.js'));
 const p=withRun(),b=p.buildings[0],r=b.runs[0],host=document.createElement('div');document.body.append(host);let shelf;
 try{
  drawRunShelf(host,{kind:'run',piece:r,building:b},{getPlan:()=>p,getKit:kit,canEdit:()=>true,queue:fn=>fn(),op:async()=>{},report(){},ownSlot:row=>{if(row.previewRun)shelf=row;}});
  const width=host.querySelector('[aria-label="Element 1 width (in)"]'),before=host.querySelector('[data-run-fit]').textContent;
  const next=structuredClone(p);next.buildings[0].runs[0].at=100;shelf.previewRun(next);
  assert.notEqual(host.querySelector('[data-run-fit]').textContent,before);assert.equal(host.querySelector('[aria-label="Element 1 width (in)"]'),width);
  shelf.previewRun(p);assert.equal(host.querySelector('[data-run-fit]').textContent,before);
 }finally{host.remove();}
});
await test('shape and host fallback is discarded on cancel without settling',async()=>{
 const p=withRun([{type:'cabinet'}]);p.buildings[0].runs[0].kind='built_in';p.buildings[0].runs[0].fill=true;
 const h=await mountRealEditor(p);try{
  let settles=0;const settle=h.view.settle.bind(h.view);h.view.settle=async(...args)=>{settles++;return settle(...args);};
  const group=h.view.beginRunDrag('demo','run:0'),next=structuredClone(p);next.buildings[0].runs[0].elements[0].depth_in=30;
  await h.view.dragRun(next);assert.equal(settles,0);assert.ok(group.children.length);
  await h.view.endRunDrag({commit:false});assert.equal(settles,0);assert.equal(group.parent,null);assert.deepEqual(h.view.plan,p);
 }finally{h.dispose();}
});
await test('kitchen details options, backsplash and hood material edit through the shared card',async()=>{
 const {drawRunShelf}=await import(file('static/twin/editor/run_shelf.js'));
 for(const kind of ['kitchen','built_in','island']){
  const p=withRun([{type:kind==='built_in'?'cabinet':'base',width_in:36}]),b=p.buildings[0],r=b.runs[0];r.kind=kind;
  if(kind==='island'){r.host={floor:b.rooms[0].id};r.at=[5,5];}
  const host=document.createElement('div'),ops=[];document.body.append(host);
  try{
   drawRunShelf(host,{kind:'run',piece:r,building:b},{getPlan:()=>p,getKit:kit,canEdit:()=>true,queue:fn=>fn(),op:async o=>ops.push(o),report(){},ownSlot(){}});
   const splash=host.querySelector('[aria-label="Backsplash"]');
   assert.equal(!!splash,kind==='kitchen');
   assert.equal(!!host.querySelector('[data-material-slot="Hood and shelves"]'),kind==='kitchen');
   if(kind==='kitchen'){
    const select=host.querySelector('[aria-label="Element 1 upper"]');
    for(const [v,label] of [['stacked','Stacked to ceiling'],['hutch','Hutch'],['niche','Niche'],['floating_shelf','Floating shelves']])assert.equal([...select.children].find(o=>o.value===v)?.textContent,label);
    assert.ok(![...select.children].some(o=>o.value==='chimney_hood'),'hood only on cooking elements');
    select.value='stacked';fire(select,'change');await flush();assert.equal(ops.at(-1).elements[0].upper.type,'stacked');
    splash.value='full';fire(splash,'change');await flush();assert.equal(ops.at(-1).backsplash,'full');
   }
  }finally{host.remove();}
 }
 const p=withRun([{type:'range'}]),host=document.createElement('div');document.body.append(host);
 try{
  drawRunShelf(host,{kind:'run',piece:p.buildings[0].runs[0],building:p.buildings[0]}, {getPlan:()=>p,getKit:kit,canEdit:()=>true,queue:fn=>fn(),op:async()=>{},report(){},ownSlot(){}});
  assert.equal([...host.querySelector('[aria-label="Element 1 upper"]').children].find(o=>o.value==='chimney_hood')?.textContent,'Chimney hood');
 }finally{host.remove();}
});
await test('niche width reason and width or type edits remove an undersized niche',async()=>{
 const h=await mountRealEditor(withRun([{type:'base',width_in:18}]));try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  let upper=card().querySelector('[aria-label="Element 1 upper"]');
  assert.equal([...upper.children].find(o=>o.value==='niche').disabled,true);
  assert.ok(card().textContent.includes('A niche needs an upper at least 24 in wide.'));
  await change('Element 1 width (in)',30);
  upper=card().querySelector('[aria-label="Element 1 upper"]');
  assert.ok(![...upper.children].find(o=>o.value==='niche').disabled);
  await change('Element 1 upper','niche');assert.equal(h.ops.at(-1).elements[0].upper.type,'niche');
  await change('Element 1 width (in)',23);assert.equal(h.ops.at(-1).elements[0].upper.type,'none');
  await change('Element 1 width (in)',30);await change('Element 1 upper','niche');
  await change('Element 1 type','sink');await change('Element 1 type','base');assert.equal(h.ops.at(-1).elements[0].upper.type,'none');
 }finally{h.dispose();}
});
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
   {getPlan:()=>p,getKit:()=>({...kit(),manifest:{'builtin-lamp':{kind:'lamp',name:'Floor lamp'},'builtin-oak':{kind:'material',name:'Oak'}}}),canEdit:()=>true,queue:fn=>fn(),op:async op=>ops.push(op),report:err=>errors.push(err.message),ownSlot(){}});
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
 const long=structuredClone(p);long.buildings[0].runs.forEach(r=>{r.elements=[{type:'base',width_in:36}];delete r.corners;});await h.setPlan(long);h.tools.select({pieceId:'run:0',buildingId:'demo'});await change('Left corner','lazy_susan');assert.equal(h.ops.at(-1).corners.start,'lazy_susan');
 // A 24 in arm with a 12 in extension (total width_ft 3 ft, element width 2 ft) still fails the 36 in lazy_susan gate (Nit 5).
 const shortWithExt=structuredClone(long);shortWithExt.buildings[0].runs[1].elements=[{type:'base',width_in:24}];shortWithExt.buildings[0].runs[1].extension={end:'end',length_in:12};
 await h.setPlan(shortWithExt);h.tools.select({pieceId:'run:0',buildingId:'demo'});
 const extSec=card().querySelector('[aria-label="Corner"]');assert.ok(extSec);
 assert.ok(extSec.textContent.includes('Lazy susan needs both arms 36 in or longer.'));
 assert.ok([...extSec.querySelector('select').children].find(o=>o.value==='lazy_susan').disabled);
 }finally{h.dispose();}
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
  h.view.previewRoomFireplace=()=>{throw Error('Kitchen must use dragRun');};
  h.view.setPlanCamera('demo:ground');h.view.setView('demo:ground');const layer=document.createElement('div');document.body.append(layer);
  gizmo=createGizmo3d({view:h.view,layer,getPlan:h.getPlan,getSelection:()=>({kind:'run',id:'run:0',building:'demo'}),getTool:()=> 'move',op:async op=>{h.ops.push(op);h.setPlanOnly(applyLocal(h.getPlan(),op).plan);await h.view.settle(h.getPlan());}});
  gizmo.setSpace('local');gizmo.draw();const handle=gizmo.handles().find(h=>h.kind==='gizmo_move_x');assert.ok(handle);
  const event=handle=>{const [clientX,clientY]=h.view.screenOfFloor(handle.at[0],handle.at[1],'demo:ground',handle.at[2]);return{clientX,clientY};};
  assert.ok(gizmo.begin(event(handle),handle));await gizmo.commit(1.25);assert.equal(h.ops.at(-1).op,'update_run');near(h.ops.at(-1).at,9.25);
  gizmo.draw();const again=gizmo.handles().find(h=>h.kind==='gizmo_move_x'),e=event(again);gizmo.begin(e,again);gizmo.update(e,{free:true,typed:1});await gizmo.pointerUp(e,true);assert.equal(h.ops.length,1);near(h.getPlan().buildings[0].runs[0].at,9.25);
 }finally{gizmo?.dispose();h.dispose();}
});
await test('Built-in tool offers alcoves only with a fireplace, adds preset as one undo step and Escape cancels picker',async()=>{
 const p=roomPlan();
 const h=await mountRealEditor(p);let draw;try{
  const menu=document.createElement('details');menu.id='editor-structure-menu';const summary=document.createElement('summary');
  menu.append(summary,document.getElementById('rail-add-built-in'));document.body.append(menu);
  h.view.setPlanCamera('demo:ground');h.view.setView('demo:ground');
  const wall=()=>h.getPlan().buildings[0].walls.find(w=>w.id==='middle');
  draw=createDraw({view:h.view,tools:h.tools,getPlan:h.getPlan,canEdit:()=>true,signal:h.abort.signal,visibility:h.visibility,
   panel:{message(){}},gesture:fn=>fn(),
   op:async op=>{h.ops.push(op);h.setPlanOnly(applyLocal(h.getPlan(),op).plan);await h.view.settle(h.getPlan());h.tools.refresh();},
   surfaceAt:()=>({kind:'wall',piece:wall(),building:h.getPlan().buildings[0],side:'left',point:[10,8,4]})});
  const clickWall=async()=>{
   document.getElementById('rail-add-built-in').click();await flush();
   assert.equal(summary.getAttribute('aria-pressed'),'true');
   const [clientX,clientY]=h.view.screenOfFloor(10,8,'demo:ground');
   draw.pointerDown({pointerId:9,clientX,clientY});draw.pointerUp({pointerId:9,clientX,clientY},false);await flush();
  };
  await clickWall();
  const picker=()=>document.querySelector('#built-in-preset-picker');
  assert.ok(picker(),'preset picker opens');
  assert.equal(picker().getAttribute('role'),'menu');
  assert.equal(picker().getAttribute('aria-labelledby'),'built-in-preset-title');
  assert.equal(picker().getAttribute('aria-label'),null);
  const heading=picker().querySelector('#built-in-preset-title');
  assert.ok(heading&&heading.getAttribute('role')==='presentation');
  const names=()=>[...picker().querySelectorAll('button')].map(b=>b.textContent);
  assert.deepEqual(names(),['Bookcase wall','Mudroom bench','Laundry wall','Nook bench','Window seat','Desk','Hook rail']);
  fire(document.body,'keydown',{key:'Escape'});await flush();
  assert.equal(picker(),null,'Escape cancels the picker');assert.equal(h.ops.length,0);
  assert.equal(document.activeElement,document.getElementById('rail-add-built-in'),'Escape restores focus to Built-in button');
  // Outside pointerdown closes the picker and cancels the pending wall.
  await clickWall();
  assert.ok(picker(),'picker reopens');
  fire(document.body,'pointerdown',{pointerId:11});await flush();
  assert.equal(picker(),null,'outside pointerdown closes picker');
  assert.equal(document.getElementById('draw-note').textContent,'Click a wall inside a room where the built-in goes.');
  assert.equal(h.ops.length,0);
  // Direct canvas pointerDown while picker is open closes it without re-opening on release.
  await clickWall();
  assert.ok(picker());
  const [cx,cy]=h.view.screenOfFloor(10,8,'demo:ground');
  draw.pointerDown({pointerId:12,clientX:cx,clientY:cy});draw.pointerUp({pointerId:12,clientX:cx,clientY:cy},false);await flush();
  assert.equal(picker(),null,'canvas pointerDown dismisses picker without reopening');
  assert.equal(h.ops.length,0);
  // Trusted events run a microtask checkpoint between document capture and
  // the canvas listener. The closing press must still be swallowed then.
  await clickWall();assert.ok(picker());
  const closing=makeEvent('pointerdown',{pointerId:13,clientX:cx,clientY:cy});
  document.body.dispatchEvent(closing);await Promise.resolve();
  assert.equal(picker(),null);
  draw.pointerDown(closing);draw.pointerUp({...closing,type:'pointerup'},false);await flush();
  assert.equal(picker(),null,'microtasks cannot clear the dismissed-press marker');assert.equal(h.ops.length,0);
  // Add a fireplace on the face: Fireplace alcoves now appears and adds two runs in one op.
  const withFp=roomPlan();withFp.buildings[0].fireplaces=[{id:'fire:0',host:{wall:'middle',side:'left'},at:8}];
  await h.setPlan(withFp);h.tools.refresh();
  await clickWall();
  assert.deepEqual(names(),['Bookcase wall','Fireplace alcoves','Mudroom bench','Laundry wall','Nook bench','Window seat','Desk','Hook rail']);
  await press('Fireplace alcoves',picker());
  assert.equal(picker(),null);assert.equal(h.ops.length,1,'single undo step for two runs');
  assert.equal(document.activeElement,document.getElementById('rail-add-built-in'),'picking a preset restores focus to Built-in button');
  assert.equal(h.ops[0].op,'add_run');assert.equal(h.ops[0].kind,'built_in');assert.equal(h.ops[0].preset,'fireplace_alcoves');
  assert.equal(h.getPlan().buildings[0].runs.length,2);
  assert.equal(h.tools.selected().pieceId,'run:0','selects the first added run');
 }finally{draw?.cancel();h.dispose();}
});
await test('Built-in tool clamps non-fill presets to the face and preserves window seat centring',async()=>{
 const {runFit}=await import(file('static/twin/kitchen_runs.js'));
 for(const side of ['left','right']){
  const h=await mountRealEditor(roomPlan());let draw;try{
   h.view.setPlanCamera('demo:ground');h.view.setView('demo:ground');
   const wall=()=>h.getPlan().buildings[0].walls.find(w=>w.id==='middle');
   let point=[10,side==='left'?1.25:14.75,4];
   draw=createDraw({view:h.view,tools:h.tools,getPlan:h.getPlan,canEdit:()=>true,signal:h.abort.signal,visibility:h.visibility,
    panel:{message(){}},gesture:fn=>fn(),
    op:async op=>{h.ops.push(op);h.setPlanOnly(applyLocal(h.getPlan(),op).plan);await h.view.settle(h.getPlan());h.tools.refresh();},
    surfaceAt:()=>({kind:'wall',piece:wall(),building:h.getPlan().buildings[0],side,point})});
   const pickPreset=async label=>{
    document.getElementById('rail-add-built-in').click();await flush();
    const [clientX,clientY]=h.view.screenOfFloor(point[0],point[1],'demo:ground');
    draw.pointerDown({pointerId:9,clientX,clientY});draw.pointerUp({pointerId:9,clientX,clientY},false);await flush();
    await press(label,document.querySelector('#built-in-preset-picker'));
   };
   // Mudroom bench (48 in = 4 ft) clicked 1 ft from the right end clamps fully onto the face.
   await pickPreset('Mudroom bench');
   const placed=h.getPlan().buildings[0].runs[0];
   near(h.ops.at(-1).at,side==='left'?4.25:11.75);
   assert.deepEqual(runFit(h.getPlan().buildings[0],placed),[],'clamped mudroom bench has no wall_end issue');
   // Clicking on the already-occupied end drops at so the op falls back to a free span.
   await pickPreset('Mudroom bench');
   assert.equal('at' in h.ops.at(-1),false,'blocked non-fill preset drops at');
   assert.deepEqual(runFit(h.getPlan().buildings[0],h.getPlan().buildings[0].runs[1]),[]);
   // Window seat with a window on the face passes raw click at so builtInPreset centres under the clicked window.
   const withWin=roomPlan();
   withWin.buildings[0].openings=[{id:'win:0',wall:'middle',kind:'window',at:8,width:4,sill:2,head:7}];
   await h.setPlan(withWin);h.tools.refresh();
   point=[10,side==='left'?1.25:14.75,4];
   await pickPreset('Window seat');
   near(h.ops.at(-1).at,point[1]);
   near(h.getPlan().buildings[0].runs[0].at,side==='left'?10:6);
   // Two windows on the face: clicking near the second window seats the run under that window.
   const twoWin=roomPlan();
   twoWin.buildings[0].openings=[
    {id:'win:0',wall:'middle',kind:'window',at:4,width:3,sill:2,head:7},
    {id:'win:1',wall:'middle',kind:'window',at:12,width:3,sill:2,head:7},
   ];
   await h.setPlan(twoWin);h.tools.refresh();
   point=[10,13.5,4];
   await pickPreset('Window seat');
   near(h.ops.at(-1).at,13.5);
   near(h.getPlan().buildings[0].runs[0].at,side==='left'?14:10);
   point=[10,2.5,4];
   await pickPreset('Window seat');
   near(h.ops.at(-1).at,2.5);
   near(h.getPlan().buildings[0].runs[1].at,side==='left'?6:2);
  }finally{draw?.cancel();h.dispose();}
 }
});
await test('Built-in card shows built-in types, Auto width, Top, vaulted note, Face frame, slots and cost wording',async()=>{
 const {runSpan}=await import(file('static/twin/kitchen_runs.js'));
 const p=roomPlan(),b=p.buildings[0];
 b.runs=[{id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:8,fill:true,
  elements:[{type:'bookcase'},{type:'media',width_in:60,upper:{type:'panel'}},{type:'bookcase'}]}];
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  assert.equal(card().querySelector('section').getAttribute('aria-label'),'Built-in');
  assert.equal(card().querySelector('h3').textContent,'Built-in');
  assert.equal(card().querySelector('[aria-label="Uppers"]'),null);
  assert.equal(card().querySelector('[aria-label="Corner"]'),null);
  const fill=card().querySelector('[aria-label="Fill space"]');assert.ok(fill&&fill.checked);
  assert.ok(card().querySelector('[aria-label="Top"]').value==='ceiling');
  assert.ok(card().querySelector('[aria-label="Face frame"]').checked);
  for(const slot of ['Box','Doors','Top','Back','Seat','Hardware','Appliance'])
   assert.ok(card().querySelector(`[data-material-slot="${slot}"]`),slot);
  assert.equal(card().querySelector('[data-material-slot="Counter"]'),null);
  const cost=card().querySelector('[data-run-cost]');
  assert.ok(cost.textContent.includes('for all kitchens, islands and built-ins in the house'),cost.textContent);
  // Bookcase has only none upper -> upper control hidden; media has upper control with built-in uppers.
  assert.equal(card().querySelector('[aria-label="Element 1 upper"]'),null);
  const mediaUpper=card().querySelector('[aria-label="Element 2 upper"]');
  assert.ok(mediaUpper);assert.ok([...mediaUpper.children].some(o=>o.value==='lockers')&&[...mediaUpper.children].some(o=>o.value==='stacked'));
  // Element 1 has no width_in -> Auto shown once in placeholder from runSpan, no repeated <small>.
  const span=runSpan(h.getPlan().buildings[0],h.getPlan().buildings[0].runs[0]);
  const w1=card().querySelector('[aria-label="Element 1 width (in)"]');
  assert.equal(w1.value,'');assert.equal(w1.placeholder,`Auto (${Math.round(span.widths_in[0]*10)/10} in)`);
  assert.equal(card().querySelector('[data-run-auto]'),null,'no repeated Auto small tag');
  // Typing a width sets it; clearing it returns it to shared.
  await change('Element 1 width (in)','30');assert.equal(h.ops.at(-1).elements[0].width_in,30);
  await change('Element 1 width (in)','');assert.equal('width_in' in h.ops.at(-1).elements[0],false);
  // Top switch to fixed height and Face frame toggle.
  await change('Top','custom');assert.equal(typeof h.ops.at(-1).top,'object');
  await change('Top height (in)',84);assert.equal(h.ops.at(-1).top.height_in,84);
  await change('Face frame',false);assert.equal(h.ops.at(-1).style.face_frame,false);
  // Vaulted room adds "Top follows the roof here" when Top is ceiling.
  await change('Top','ceiling');
  const vaulted=structuredClone(h.getPlan());vaulted.buildings[0].rooms.find(r=>r.id==='left').flat_ceiling=false;
  await h.setPlan(vaulted);h.tools.refresh();
  assert.ok(card().textContent.includes('Top follows the roof here'));
 }finally{h.dispose();}
});
await test('Turning Fill space off writes start at and shared element widths rounded down to 0.5 in and clamped',async()=>{
 const {runSpan,runFit}=await import(file('static/twin/kitchen_runs.js'));
 // Span [0.25, 10.97] = 10.72 ft = 128.64 in; media 60 in -> shared bookcases 34.32 in -> rounded down to 34 in.
 const p=roomPlan(),b=p.buildings[0];
 b.openings=[{id:'d:0',wall:'middle',kind:'door',at:12.47,width:3,sill:0,head:7}];
 b.runs=[{id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:5,fill:true,
  elements:[{type:'bookcase'},{type:'media',width_in:60,upper:{type:'panel'}},{type:'bookcase'}]}];
 const origSpan=runSpan(b,b.runs[0]);
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  await change('Fill space',false);
  const op=h.ops.at(-1);
  assert.equal(op.op,'update_run');assert.equal(op.fill,false);
  near(op.at,origSpan.hi_ft);
  assert.deepEqual(op.elements.map(e=>e.width_in),[34,60,34]);
  const afterB=h.getPlan().buildings[0],afterRun=afterB.runs[0],afterSpan=runSpan(afterB,afterRun);
  assert.deepEqual(runFit(afterB,afterRun),[],'fill off produces no fit issues');
  assert.ok(afterSpan.lo_ft>=origSpan.lo_ft-1e-6&&afterSpan.hi_ft<=origSpan.hi_ft+1e-6,'covered span sits inside original filled span');
  // Right-side fill off uses lo_ft as start at and keeps covered span inside the original filled span.
  const rightP=roomPlan(),rb=rightP.buildings[0];
  rb.openings=[{id:'d:0',wall:'middle',kind:'door',at:12.47,width:3,sill:0,head:7}];
  rb.runs=[{id:'run:0',kind:'built_in',host:{wall:'middle',side:'right'},at:5,fill:true,
   elements:[{type:'bookcase'},{type:'media',width_in:60,upper:{type:'panel'}},{type:'bookcase'}]}];
  const rightOrig=runSpan(rb,rb.runs[0]);
  await h.setPlan(rightP);h.tools.refresh();h.tools.select({pieceId:'run:0',buildingId:'demo'});
  await change('Fill space',false);
  near(h.ops.at(-1).at,rightOrig.lo_ft);
  assert.deepEqual(h.ops.at(-1).elements.map(e=>e.width_in),[34,60,34]);
  const rAfterB=h.getPlan().buildings[0],rAfterSpan=runSpan(rAfterB,rAfterB.runs[0]);
  assert.deepEqual(runFit(rAfterB,rAfterB.runs[0]),[],'right-side fill off produces no fit issues');
  assert.ok(rAfterSpan.lo_ft>=rightOrig.lo_ft-1e-6&&rAfterSpan.hi_ft<=rightOrig.hi_ft+1e-6);
  // Full 15.5 ft span (186 in) -> shared bookcases 63 in -> clamped to bookcase max 48 in.
  const wide=roomPlan();
  wide.buildings[0].runs=[{id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:8,fill:true,
   elements:[{type:'bookcase'},{type:'media',width_in:60,upper:{type:'panel'}},{type:'bookcase'}]}];
  const wideOrig=runSpan(wide.buildings[0],wide.buildings[0].runs[0]);
  await h.setPlan(wide);h.tools.refresh();h.tools.select({pieceId:'run:0',buildingId:'demo'});
  await change('Fill space',false);
  near(h.ops.at(-1).at,wideOrig.hi_ft);
  assert.deepEqual(h.ops.at(-1).elements.map(e=>e.width_in),[48,60,48]);
  const wideAfterB=h.getPlan().buildings[0],wideAfterSpan=runSpan(wideAfterB,wideAfterB.runs[0]);
  assert.deepEqual(runFit(wideAfterB,wideAfterB.runs[0]),[]);
  assert.ok(wideAfterSpan.lo_ft>=wideOrig.lo_ft-1e-6&&wideAfterSpan.hi_ft<=wideOrig.hi_ft+1e-6);
  // Tiny span clamps shared elements to their minimums, including 54 in for side_by_side laundry.
  const tight=roomPlan();
  tight.buildings[0].fireplaces=[{id:'fire:0',host:{wall:'middle',side:'left'},at:8,width_ft:6}];
  tight.buildings[0].runs=[{id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:8,fill:true,
   elements:[{type:'bookcase'},{type:'laundry',variant:'side_by_side'}]}];
  await h.setPlan(tight);h.tools.refresh();h.tools.select({pieceId:'run:0',buildingId:'demo'});
  await change('Fill space',false);
  near(h.ops.at(-1).at,8);
  assert.deepEqual(h.ops.at(-1).elements.map(e=>e.width_in),[12,54]);
  // Fireplace alcove on the high side (span [11, 15.75]) anchors at the fireplace end (lo=11) when Fill turns off.
  const alcove=roomPlan();
  alcove.buildings[0].fireplaces=[{id:'fire:0',host:{wall:'middle',side:'left'},at:8,width_ft:6}];
  alcove.buildings[0].runs=[{id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:13,fill:true,
   elements:[{type:'cabinet'}]}];
  await h.setPlan(alcove);h.tools.refresh();h.tools.select({pieceId:'run:0',buildingId:'demo'});
  await change('Fill space',false);
  // Span is 4.75 ft = 57 in -> clamped to cabinet max 48 in = 4 ft; anchored at lo=11 -> at = 11 + 4 = 15 (covers [11, 15], snug to breast).
  near(h.ops.at(-1).at,15);
  assert.deepEqual(h.ops.at(-1).elements.map(e=>e.width_in),[48]);
 }finally{h.dispose();}
});
await test('Laundry variant switch drops upper for stacked and raises width to 54 for side_by_side',async()=>{
 const p=roomPlan(),b=p.buildings[0];
 b.runs=[{id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:10,
  elements:[{type:'laundry',width_in:60,variant:'side_by_side',upper:{type:'cabinet'}}]}];
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  assert.ok(card().querySelector('[aria-label="Element 1 upper"]'));
  await change('Element 1 variant','stacked');
  assert.equal(h.ops.at(-1).elements[0].variant,'stacked');
  assert.equal(h.ops.at(-1).elements[0].upper?.type??'none','none');
  assert.equal(card().querySelector('[aria-label="Element 1 upper"]'),null);
  await change('Element 1 width (in)',30);assert.equal(h.ops.at(-1).elements[0].width_in,30);
  await change('Element 1 variant','side_by_side');
  assert.equal(h.ops.at(-1).elements[0].variant,'side_by_side');
  assert.equal(h.ops.at(-1).elements[0].width_in,54);
 }finally{h.dispose();}
});
await test('Scene Built-in row, search, crumbs, locked hint, single and multi-delete wording',async()=>{
 const p=roomPlan(),b=p.buildings[0];
 b.runs=[
  {id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:6,elements:[{type:'bookcase',width_in:30}]},
  {id:'run:1',kind:'built_in',host:{wall:'middle',side:'left'},at:12,elements:[{type:'seat',width_in:48}]},
 ];
 const h=await mountRealEditor(p);try{
  const {propertyPath}=await import(file('static/twin/editor/dock.js'));
  assert.deepEqual(propertyPath(findPiece(h.getPlan(),'run:0','demo')).crumbs,['left','Built-in']);
  const {selectionSummary}=await import(file('static/twin/editor/selection_card.js'));
  const summary=selectionSummary(h.getPlan(),[{pieceId:'run:0',buildingId:'demo'}])[0];
  assert.equal(summary.kind,'built_in');assert.equal(summary.label,'built-in');assert.ok(summary.text.startsWith('1 built-in'));
  const rows=sceneRows(h.getPlan()),row=rows.find(r=>r.id==='run:0');
  assert.equal(row.name,'Built-in');assert.equal(row.parent.id,'left');
  const {sceneSearch}=await import(file('static/twin/editor/scene_tree.js'));
  for(const word of ['built-in','bookcase','bench','shelves','laundry','desk'])
   assert.ok(sceneSearch(rows,word).matches.has(row.key),word);
  h.visibility.lock('left');h.view.pickAll=()=>[{id:'run:0',kind:'run',building:'demo'}];h.view.pick=()=>null;
  h.clickCanvas(400,400);await flush();
  assert.match(document.getElementById('editor-status').textContent,/This built-in is locked/);
  h.visibility.unlock('left');
  // Multi-delete two built-ins says "built-ins".
  h.tools.selectionStore.set(b.runs.map(r=>({pieceId:r.id,buildingId:'demo',kind:'run'})));
  fire(document.body,'keydown',{key:'Delete'});await flush();
  assert.equal(h.confirms.at(-1)[0],'Delete 2 selected built-ins?');
  // Multi-delete mix of kitchen and built-in says "pieces".
  const mix=roomPlan();
  mix.buildings[0].runs=[
   {id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:6,elements:[{type:'bookcase',width_in:30}]},
   {id:'run:1',kind:'kitchen',host:{wall:'middle',side:'left'},at:12,elements:[{type:'base',width_in:24}]},
  ];
  await h.setPlan(mix);h.tools.refresh();
  h.tools.selectionStore.set(mix.buildings[0].runs.map(r=>({pieceId:r.id,buildingId:'demo',kind:'run'})));
  fire(document.body,'keydown',{key:'Delete'});await flush();
  assert.equal(h.confirms.at(-1)[0],'Delete 2 selected pieces?');
  // Single delete built-in wording.
  const single=roomPlan();
  single.buildings[0].runs=[{id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:6,elements:[{type:'bookcase',width_in:30}]}];
  await h.setPlan(single);h.tools.refresh();
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  await press('Delete');
  assert.deepEqual(h.confirms.at(-1),['Delete this built-in?','Undo restores the built-in.','Delete','Cancel']);
 }finally{h.dispose();}
});
await test('Fill run with no free span draws nothing but is selectable from scene tree and shows fill issue',async()=>{
 const p=roomPlan(),b=p.buildings[0];
 b.fireplaces=[{id:'fire:0',host:{wall:'middle',side:'left'},at:8,width_ft:6}];
 b.runs=[{id:'run:0',kind:'built_in',host:{wall:'middle',side:'left'},at:8,fill:true,elements:[{type:'cabinet'}]}];
 const h=await mountRealEditor(p);try{
  const stats=h.view.kitchenStats('demo','run:0');
  assert.equal(stats.triangles,0,'unpickable fill run draws nothing');
  // Expand tree to the Built-in row and click it.
  const tree=document.getElementById('scene-tree');
  const expand=id=>{const row=tree.querySelector(`[data-scene-id="${id}"]`);const btn=row?.querySelector('[data-row-disclosure]');if(btn&&btn.getAttribute('aria-expanded')==='false')fire(btn,'click');};
  expand('demo');expand('ground');expand('left');
  const runRow=tree.querySelector('[data-scene-id="run:0"]');assert.ok(runRow,'fill run row exists in tree');
  assert.equal(runRow.getAttribute('aria-label'),'Built-in');
  fire(runRow.querySelector('[data-scene-select]'),'click');await flush();
  assert.equal(h.tools.selected().pieceId,'run:0');
  const fit=card().querySelector('[data-run-fit]');
  assert.ok(fit.textContent.includes('No free span'),fit.textContent);
  assert.ok(fit.querySelector('[data-danger]'));
  // Owner can delete it from the card.
  await press('Delete');assert.equal(h.getPlan().buildings[0].runs.length,0);
 }finally{h.dispose();}
});
const withIsland=()=>{const p=roomPlan();p.buildings[0].runs=[{id:'run:0',kind:'island',host:{floor:'left'},at:[5,8],rotation:0,elements:[{type:'sink',width_in:36},{type:'dishwasher',width_in:24},{type:'base',width_in:18,variant:'drawers'}]}];return p;};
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
  assert.deepEqual(types,['base','sink','dishwasher','range','cooktop','filler']);
  for(const label of ['Uppers','Corner','Fill space','Top','Element 1 upper','Counter extension'])assert.equal(card().querySelector(`[aria-label="${label}"]`),null,label);
  for(const label of ['Box','Doors','Counter','Hardware','Appliance'])assert.ok(card().querySelector(`[data-material-slot="${label}"]`),label);
  assert.equal(card().querySelector('[data-material-slot="Backsplash"]'),null);
  await change('Faces','both');assert.equal(h.ops.at(-1).faces,'both');assert.equal(h.ops.at(-1).seating.side,'none');
  assert.ok(card().querySelector('[aria-label="Seating overhang (in)"]').disabled);
  assert.ok([...card().querySelectorAll('small')].some(s=>s.textContent==='Choose a seating side to set its overhang.'));
  await change('Seating side','left');
  assert.equal(card().querySelector('[aria-label="Seating overhang (in)"]').disabled,false);
  const back=[...card().querySelector('[aria-label="Seating side"]').children].find(o=>o.value==='back');assert.ok(back.disabled);
  assert.ok([...card().querySelectorAll('small')].some(s=>s.textContent==='Seating on the back needs a one-sided island.'));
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
