"""Kitchen card, drag and slide paths through the mounted editor."""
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
await test('Task63 rangetop front choice saves through the existing variant control',async()=>{
 const h=await mountRealEditor(withRun([{type:'rangetop'}]));try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  const select=card().querySelector('[aria-label="Element 1 variant"]');assert.ok(select);
  assert.deepEqual([...select.children].map(o=>[o.value,o.textContent]),[['drawers','Drawers'],['doors','Doors']]);assert.equal(select.value,'drawers');
  await change('Element 1 variant','doors');assert.equal(h.ops.at(-1).elements[0].variant,'doors');
  await change('Element 1 variant','drawers');assert.ok(!h.getPlan().buildings[0].runs[0].elements[0].variant);
 }finally{h.dispose();}
});
await test('Task47 Faces and Hutch controls normalize edits and moves',async()=>{
 const p=withRun([{type:'pantry',width_in:9},{type:'base',width_in:30},{type:'base',width_in:30}]);
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  assert.ok(card().querySelector('[aria-label="Element 1 faces"]'));
  assert.ok(!card().querySelector('[aria-label="Element 2 faces"]'));
  await change('Element 1 faces','end');assert.equal(h.ops.at(-1).elements[0].faces,'end');
  await press('Move right',card().querySelector('[data-run-element="0"]'));assert.ok(!h.ops.at(-1).elements[1].faces);
  await change('Element 2 type','pantry');assert.ok(!card().querySelector('[aria-label="Element 2 faces"]'));
  await change('Element 1 type','filler');assert.equal(card().querySelector('[aria-label="Element 1 upper"]').value,'filler');
  const upper=card().querySelector('[aria-label="Element 1 upper"]');assert.deepEqual([...upper.children].map(o=>o.value),['filler','none','cabinet','glass','shelf','stacked','niche','floating_shelf']);
  assert.ok(!card().querySelector('[aria-label="Element 1 hutch"]'));
  await change('Element 1 type','base');assert.ok(card().querySelector('[aria-label="Element 1 hutch"]'));
  await change('Element 1 hutch','on');assert.equal(h.ops.at(-1).elements[0].upper.hutch,true);
  await change('Element 1 upper','stacked');assert.ok(!h.ops.at(-1).elements[0].upper.hutch);
  await change('Element 1 hutch','on');await change('Element 1 type','sink');assert.ok(!h.ops.at(-1).elements[0].upper?.hutch);
  await change('Element 1 type','base');await change('Element 1 hutch','on');await change('Element 1 upper','shelf');assert.ok(!card().querySelector('[aria-label="Element 1 hutch"]'));
  assert.ok(![...card().querySelector('[aria-label="Element 1 upper"]').children].some(o=>o.value==='hutch'));
 }finally{h.dispose();}
});
await test('Task45 Library shrink warning appears before rendering and uses fix and mount',async()=>{
 const {drawRunShelf}=await import(file('static/twin/editor/run_shelf.js'));
 for(const [size,fix,anchors,expected] of [
  [[19*.0254,35*.0254,15*.0254],{height_m:70*.0254},[], 'Fridge model is 38 in wide; shrunk to the 36 in slot.'],
  [[30*.0254,74*.0254,30*.0254],{},[], 'Fridge model is 74 in tall; shrunk to the 70 in slot.'],
  [[30*.0254,70*.0254,38*.0254],{turn:90},[], 'Fridge model is 38 in wide; shrunk to the 36 in slot.'],
  [[30*.0254,70*.0254,38*.0254],{},[{kind:'mount',at:[0,0,0],dir:[-1,0,0]}], 'Fridge model is 38 in wide; shrunk to the 36 in slot.'],
  [null,{},[],null],[[30*.0254,70*.0254,30*.0254],{},[],null]
 ]){
  const id='task45-editor-'+Math.random(),p=withRun([{type:'fridge',width_in:36,panels:'none',model:id,upper:{type:'none'}}]),b=p.buildings[0],r=b.runs[0],host=document.createElement('div'),owned=[];document.body.append(host);
  try{drawRunShelf(host,{kind:'run',piece:r,building:b},{getPlan:()=>p,getKit:()=>({...kit(),manifest:{[id]:{kind:'model',size,fix,anchors}}}),canEdit:()=>true,queue:fn=>fn(),op:async()=>{},report:e=>{throw e;},ownSlot:s=>owned.push(s)});
   const warnings=[...host.querySelectorAll('[data-run-fit] [data-warning]')].map(p=>p.textContent).filter(s=>s.includes('model is'));
   assert.deepEqual(warnings,expected?[expected]:[]);
  }finally{owned.forEach(s=>s.dispose?.());host.remove();}
 }
});
await test('Task45 bath fixture warnings name the slot and keep Down mounts upright',async()=>{
 const {drawRunShelf}=await import(file('static/twin/editor/run_shelf.js'));
 for(const [type,extra,field,size,label,limit] of [
  ['vanity',{},'faucet_model',[8,6,6],'Faucet',4],
  ['tub',{},'faucet_model',[8,4,4],'Faucet',4],
  ['shower',{},'model',[12,4,4],'Shower head',6]
 ]){
  const id='task45-bath-'+type,p=withRun([{type,...extra,[field]:id}]),b=p.buildings[0],r=b.runs[0];r.kind='bath';
  const host=document.createElement('div'),owned=[];document.body.append(host);
  try{drawRunShelf(host,{kind:'run',piece:r,building:b},{getPlan:()=>p,getKit:()=>({...kit(),manifest:{[id]:{kind:'model',size:size.map(v=>v*.0254),anchors:[{kind:'mount',at:[0,0,0],dir:[0,-1,0]}]}}}),canEdit:()=>true,queue:fn=>fn(),op:async()=>{},report:e=>{throw e;},ownSlot:s=>owned.push(s)});
   const warnings=[...host.querySelectorAll('[data-run-fit] [data-warning]')].map(p=>p.textContent).filter(s=>s.includes('model is'));
   assert.deepEqual(warnings,[`${label} model is ${size[0]} in wide; shrunk to the ${limit} in slot.`]);
  }finally{owned.forEach(s=>s.dispose?.());host.remove();}
 }
});
await test('Task45 warning cache tracks records and building geometry and stays bounded',async()=>{
 const {runModelFitMessages}=await import(file('static/twin/run_model_fit.js'));
 const p=withRun([{type:'fridge',width_in:36,panels:'none',model:'task45-cache',upper:{type:'none'}}]),b=p.buildings[0],r=b.runs[0];
 const record={kind:'model',size:[38,70,30].map(v=>v*.0254)},k={...kit(),manifest:{'task45-cache':record}};
 const add=THREE.Group.prototype.add;let builds=0;
 THREE.Group.prototype.add=function(...args){builds++;return add.apply(this,args);};
 try{
  const first=runModelFitMessages(b,r,k);assert.equal(first.length,1);const n=builds;assert.ok(n>0);
  first.length=0;assert.equal(runModelFitMessages(b,r,k).length,1);assert.equal(builds,n,'cached refresh skips builders and returns an independent list');
  record.size[0]=30*.0254;assert.deepEqual(runModelFitMessages(b,r,k),[]);assert.ok(builds>n);
  record.fix={turn:90};assert.deepEqual(runModelFitMessages(b,r,k),[]);let last=builds;
  record.anchors=[{kind:'mount',at:[0,0,0],dir:[-1,0,0]}];runModelFitMessages(b,r,k);assert.ok(builds>last);last=builds;
  b.levels[0].elevation=1;runModelFitMessages(b,r,k);assert.ok(builds>last);last=builds;
  b.rooms[0].name='Cache room';runModelFitMessages(b,r,k);assert.ok(builds>last);last=builds;
  for(let i=0;i<33;i++){r.at=8+i/100;runModelFitMessages(b,r,k);}
  r.at=8;last=builds;runModelFitMessages(b,r,k);assert.ok(builds>last,'oldest entry evicted after 32 keys');
 }finally{THREE.Group.prototype.add=add;}
});
await test('tub filler None removes the filler model from the submitted record',async()=>{
 const p=roomPlan();p.buildings[0].runs=[{id:'run:0',kind:'bath_floor',host:{floor:'left'},at:[5,8],elements:[{type:'freestanding_tub',faucet_model:'demo-filler'}]}];
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});await change('Filler','none');
  assert.equal(h.ops.at(-1).elements[0].filler,'none');assert.ok(!('faucet_model' in h.ops.at(-1).elements[0]));
 }finally{h.dispose();}
});
await test('bath run shelf now renders the Task 37 controls',async()=>{
 const p=withRun([{type:'vanity'}]);p.buildings[0].runs[0].kind='bath';
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});
  assert.ok(card().querySelector('[aria-label="Counter height (in)"]'));
  assert.ok(card().querySelector('[aria-label="Element 1 Mirror lights"]'));
  await change('Counter height (in)',36);assert.equal(h.getPlan().buildings[0].runs[0].counter_in,36);
 }finally{h.dispose();}
});
await test('Task 34 stacked tall options and stacked-only Doors control',async()=>{
 const {drawRunShelf}=await import(file('static/twin/editor/run_shelf.js'));
 for(const door of ['shaker','glass'])for(const type of ['oven_tower','pantry','wine_column','fridge','base'])for(const upper of ['none','stacked']){
  const p=withRun([{type,upper:{type:upper}}]),b=p.buildings[0],r=b.runs[0],host=document.createElement('div'),ops=[],owned=[];document.body.append(host);
  r.style={door};try{
   drawRunShelf(host,{kind:'run',piece:r,building:b},{getPlan:()=>p,getKit:kit,canEdit:()=>true,queue:fn=>fn(),op:async o=>{ops.push(o);Object.assign(r,o);},report:e=>{throw e;},ownSlot:s=>owned.push(s)});
   assert.ok([...host.querySelector('[aria-label="Element 1 upper"]').children].some(o=>o.value==='stacked'),'stacked offered');
   const doors=host.querySelector('[aria-label="Element 1 doors"]');assert.equal(!!doors,upper==='stacked');
   if(doors){const lower=['base','fridge'].includes(type);assert.equal(doors.value,door==='glass'?'both':'solid');assert.deepEqual([...doors.children].map(o=>o.textContent),lower?['Solid','Glass lower','Glass top','Glass both']:['Solid','Glass top','Glass both']);for(const value of [...(lower?['lower']:[]),'top','both','solid']){doors.value=value;fire(doors,'change');await flush();assert.equal(ops.at(-1).elements[0].upper.glass,value==='solid'&&door!=='glass'?undefined:value);}}
  }finally{owned.forEach(s=>s.dispose?.());host.remove();}
 }
});
await test('Glass lower changes to solid when the lower becomes a stacked tall body; a fridge keeps it',async()=>{
 const {drawRunShelf}=await import(file('static/twin/editor/run_shelf.js'));
 const {recordError}=await import(file('static/twin/kitchen_runs.js'));
 for(const door of ['shaker','glass'])for(const type of ['oven_tower','pantry','wine_column','fridge']){
  const p=withRun([{type:'base',upper:{type:'stacked',glass:'lower'}}]),b=p.buildings[0],r=b.runs[0],host=document.createElement('div'),ops=[],owned=[];
  r.style={door};document.body.append(host);
  try{
   drawRunShelf(host,{kind:'run',piece:r,building:b},{getPlan:()=>p,getKit:kit,canEdit:()=>true,queue:fn=>fn(),op:async o=>{ops.push(o);r.elements=o.elements;},report:e=>{throw e;},ownSlot:s=>owned.push(s)});
   const select=host.querySelector('[aria-label="Element 1 type"]');select.value=type;fire(select,'change');await flush();
   assert.equal(ops.at(-1).elements[0].upper.glass,type==='fridge'?'lower':door==='glass'?'solid':undefined);assert.equal(recordError(structuredClone(r)),null);
  }finally{owned.forEach(s=>s.dispose?.());host.remove();}
 }
});
await test('Task 25 appliance card controls save records',async()=>{
 const {drawRunShelf}=await import(file('static/twin/editor/run_shelf.js'));
 for(const type of ['dishwasher','rangetop','beverage_fridge','appliance_bay','wine_column','filler','fridge']){
  const p=withRun([{type}]),b=p.buildings[0],r=b.runs[0],host=document.createElement('div'),ops=[],owned=[];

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
   if(type==='wine_column'){await save('variant','double');assert.equal(ops.at(-1).elements[0].variant,'double');assert.ok(ops.at(-1).elements[0].width_in>=36);}
   if(type==='fridge'){await save('alcove',true);assert.equal(ops.at(-1).elements[0].alcove,true);owned.forEach(s=>s.dispose?.());host.replaceChildren();draw();assert.equal(host.querySelector('[aria-label="Element 1 upper"]'),null);}
   assert.ok(host.querySelector('[data-material-slot="Sink"]'),'Sink material control');
   fire(host.querySelector('[data-material-slot="Sink"]'),'chf-library-slot-drag',{detail:{phase:'drop',entry:{id:'stainless',kind:'material',name:'Steel'}}});await flush();assert.deepEqual(ops.at(-1).materials.sink,{id:'stainless'});
   const nextType=type==='beverage_fridge'?'appliance_bay':'beverage_fridge';await save('type',nextType);assert.equal(ops.at(-1).elements[0].type,nextType);assert.ok(!('alcove' in ops.at(-1).elements[0]));
  }finally{owned.forEach(s=>s.dispose?.());host.remove();}
 }
});
await test('Task 33 side panel controls on kitchen built-in and island rows',async()=>{
 const {drawRunShelf}=await import(file('static/twin/editor/run_shelf.js'));
 for(const [kind,e] of [ ...['dishwasher','fridge','beverage_fridge','wine_column'].map(type=>['kitchen',{type}]),
  ['built_in',{type:'laundry'}],['island',{type:'dishwasher'}],['island',{type:'beverage_fridge'}],['kitchen',{type:'range'}],['kitchen',{type:'rangetop'}],['kitchen',{type:'fridge',variant:'panel'}]]){
  const p=withRun([e]),b=p.buildings[0],r=b.runs[0],host=document.createElement('div'),owned=[],ops=[];r.kind=kind;
  if(kind==='island'){r.host={floor:b.rooms[0].id};r.at=[5,5];}
  document.body.append(host);
  try{
   drawRunShelf(host,{kind:'run',piece:r,building:b},{getPlan:()=>p,getKit:kit,canEdit:()=>true,queue:fn=>fn(),op:async o=>{ops.push(o);Object.assign(r,o);},report:e=>{throw e;},ownSlot:s=>owned.push(s)});
   const select=host.querySelector('[aria-label="Element 1 side panels"]');
   if(['range','rangetop'].includes(e.type)||e.variant==='panel'){assert.equal(select,null);continue;}
   assert.equal(select.value,'both');assert.deepEqual([...select.children].map(o=>o.textContent),['Both','Left','Right','None']);
   for(const value of ['left','right','none','both']){select.value=value;fire(select,'change');await flush();assert.equal(ops.at(-1).elements[0].panels,value==='both'?undefined:value);}
  }finally{owned.forEach(s=>s.dispose?.());host.remove();}
 }
});
await test('Task 25 sink default descriptions and inherited appliance tint match sink styles',async()=>{
 const {drawRunShelf}=await import(file('static/twin/editor/run_shelf.js'));
 for(const styles of [['apron'],['undermount'],['drop_in'],['apron','undermount']])for(const override of [false,true]){
  const p=withRun(styles.map(style=>({type:'sink',style}))),b=p.buildings[0],r=b.runs[0],host=document.createElement('div'),owned=[];
  r.materials={appliance:{id:'stainless',color:'#182838'},...(override?{sink:{id:'stainless',color:'#456789'}}:{})};document.body.append(host);
  try{
   drawRunShelf(host,{kind:'run',piece:r,building:b},{getPlan:()=>p,getKit:kit,canEdit:()=>true,queue:fn=>fn(),op:async()=>{},report:e=>{throw e;},ownSlot:s=>owned.push(s)});
   const sink=host.querySelector('[data-material-slot="Sink"]'),allApron=styles.every(s=>s==='apron');
   if(allApron&&!override)assert.equal(sink.querySelector('img'),null,'ceramic default has no stainless thumbnail');
   const label=allApron?'Ceramic':styles.includes('apron')?'Ceramic (apron) / appliance finish':'Appliance finish';
   assert.equal(sink.querySelector('[data-slot-name]').textContent,override?'Stainless, set here':`House default: ${label}`);
   assert.equal(sink.querySelector('[aria-label="Sink override tint"]').value,override?'#456789':allApron?'#f2f3f5':'#182838');
  }finally{owned.forEach(s=>s.dispose?.());host.remove();}
 }
});
await test('Task 27 row controls save sink style backsplash and microwave height',async()=>{
 const {drawRunShelf}=await import(file('static/twin/editor/run_shelf.js'));
 for(const type of ['sink','cooktop','range']){
  const p=withRun([{type}]),b=p.buildings[0],r=b.runs[0],host=document.createElement('div'),owned=[],ops=[];document.body.append(host);
  if(type==='range')r.elements[0].upper={type:'microwave'};
  try{
   drawRunShelf(host,{kind:'run',piece:r,building:b},{getPlan:()=>p,getKit:kit,canEdit:()=>true,queue:fn=>fn(),op:async op=>{ops.push(op);Object.assign(r,op);},report:e=>{throw e;},ownSlot:s=>owned.push(s),library:{selected:()=>({id:'import',kind:'furniture',name:'Fixture'}),onSelect:()=>()=>{},reveal:async()=>{}}});
   const save=async(label,value)=>{const el=host.querySelector(`[aria-label="Element 1 ${label}"]`);assert.ok(el,label);el.value=value;fire(el,'change');await flush();};
   await save('backsplash','full');assert.equal(ops.at(-1).elements[0].backsplash,'full');
   if(type==='sink'){await save('sink style','apron');assert.equal(ops.at(-1).elements[0].style,'apron');}
   else if(type==='cooktop'){await save('upper','microwave');assert.equal(ops.at(-1).elements[0].upper.type,'microwave');}
   else{await save('microwave height (in)','18');assert.equal(ops.at(-1).elements[0].upper.height_in,18);}
   const slots=host.querySelector('[data-run-element]').querySelectorAll('[data-slot-use]');assert.equal(slots.length,2);
   const row=host.querySelector('[data-run-element]'),names=[...row.querySelectorAll('[aria-label]')].map(el=>el.getAttribute('aria-label'));
   assert.equal(new Set(names).size,names.length,type+' row aria-labels are unique');
   assert.ok(names.includes(`Show the ${type==='sink'?'faucet':type==='cooktop'?'hood':'microwave'} model in the Library`));
   fire(slots[1],'click');await flush();assert.equal(type==='sink'?ops.at(-1).elements[0].faucet_model:ops.at(-1).elements[0].upper.model,'import');
  }finally{owned.forEach(s=>s.dispose?.());host.remove();}
 }
});
await test('tall rows hide backsplash and changing to tall clears its override',async()=>{
 const {drawRunShelf}=await import(file('static/twin/editor/run_shelf.js'));
 for(const type of ['oven_tower','pantry','fridge']){
  const p=withRun([{type:'base',backsplash:'full'}]),b=p.buildings[0],r=b.runs[0],host=document.createElement('div'),owned=[],ops=[];document.body.append(host);
  const draw=()=>drawRunShelf(host,{kind:'run',piece:r,building:b},{getPlan:()=>p,getKit:kit,canEdit:()=>true,queue:fn=>fn(),op:async op=>{ops.push(op);Object.assign(r,op);},report:e=>{throw e;},ownSlot:s=>owned.push(s)});
  try{
   draw();const select=host.querySelector('[aria-label="Element 1 type"]');select.value=type;fire(select,'change');await flush();
   assert.equal(ops.at(-1).elements[0].type,type);assert.ok(!('backsplash' in ops.at(-1).elements[0]));
   owned.forEach(s=>s.dispose?.());host.replaceChildren();draw();
   assert.equal(host.querySelector('[aria-label="Element 1 Backsplash"]'),null);
  }finally{owned.forEach(s=>s.dispose?.());host.remove();}
 }
});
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
    assert.ok(use.title.includes(`${entry.name} is a ${entry.kind}`));assert.equal(use.getAttribute('aria-label'),`${use.title} for the ${type} model`);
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
    for(const [v,label] of [['stacked','Stacked to ceiling'],['niche','Niche'],['floating_shelf','Floating shelves']])assert.equal([...select.children].find(o=>o.value===v)?.textContent,label);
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
await test('appliance type changes discard Library model; tall uppers offer none or stacked',async()=>{
 const h=await mountRealEditor(withRun([{type:'fridge',model:'old'}]));try{
  h.tools.select({pieceId:'run:0',buildingId:'demo'});await change('Element 1 type','dishwasher');
  assert.equal('model' in h.ops.at(-1).elements[0],false);
  for(const type of ['pantry','oven_tower']){await change('Element 1 type',type);assert.deepEqual([...card().querySelector('[aria-label="Element 1 upper"]').children].map(o=>o.value),['none','stacked']);}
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
   await h.setPlan(roomPlan());h.tools.refresh();point=[10,side==='left'?1:15,6];await add();const placed=h.ops.at(-1);near(placed.at,side==='left'?6.875:9.125);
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
    code, output = run_node(DRIVER, dict(root=ROOT.as_posix(),roomPlan=plan,joinedPlan=joined_plan,serverPlan=server_plan,patioPlan=plan,household={},kit=kit), timeout=240)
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
