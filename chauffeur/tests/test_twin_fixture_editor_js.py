"""Task 5: run the real fixture card, placement and shared aim tool in node."""
import json
import sys
from pathlib import Path
from uuid import uuid4

from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const modules=async()=>await import(file('static/twin/editor/fixtures.js'));
const byText=(root,text)=>root.querySelectorAll('button').find(n=>textOf(n)===text);
const evt=(x,y=10)=>({clientX:x,clientY:y,button:0,pointerId:1});
const fixture={id:'fixture:00000000-0000-4000-8000-000000000001',shape:'spot',ref:'absolute',at:[10,10,6],aim:[20,10,0],cone_deg:90,softness:.3};
function setup(){
 const plan={buildings:[],site:{lot:[[0,0],[100,0],[100,100],[0,100]]},light_fixtures:{'light.a':[structuredClone(fixture)]}};
 const sent=[],errors=[],canvas=document.createElement('canvas'),view={scene:new THREE.Group(),renderer3:{domElement:canvas},controls:{enabled:true},camera:new THREE.PerspectiveCamera(),pick:()=>null};
 document.body.append(canvas);const bar=document.getElementById('device-tools');bar.replaceChildren();const done=document.createElement('button');done.id='device-cancel';bar.append(document.getElementById('device-note'),done);const signal=new AbortController();let editable=true;
 const library={surfaceAt:()=>null,ground:e=>[e.clientX,e.clientY]};
 return {plan,sent,errors,view,library,signal,canEdit:()=>editable,lock:()=>editable=false,
  op:async o=>{sent.push(o);},getPlan:()=>plan,prepare(){},tools:{setTool(){},select(){},selection:()=>({}),haLink:{state:()=>({devices:[]})}}};
}
const THREE=await import('three');
await test('ground_fixture_mesh_and_preview_follow_yard_surface_edits',async()=>{
 const {createFixtureEditor}=await modules(),s=setup();
 Object.assign(s.plan.light_fixtures['light.a'][0],{ref:'ground',at:[10,10,0],aim:[20,10,0]});
 s.plan.site.beds=[{polygon:[[0,0],[30,0],[30,30],[0,30]]}];
 const e=createFixtureEditor({...s,signal:s.signal.signal});e.refresh();
 const mesh=()=>s.view.scene.getObjectByName('editor-light-fixtures').children.find(m=>m.userData.fixtureId===fixture.id);
 assert.ok(Math.abs(mesh().position.y-.27*.3048)<1e-8);
 const preview=structuredClone(s.plan);preview.light_fixtures['light.a'][0].at[0]=12;
 e.preview(preview);assert.ok(Math.abs(mesh().position.y-.27*.3048)<1e-8);
 s.plan.site.beds[0].elevation=.5;e.refresh();assert.ok(Math.abs(mesh().position.y-.77*.3048)<1e-8);
 s.plan.site.beds=[];s.plan.site.hardscape=[{polygon:[[0,0],[30,0],[30,30],[0,30]]}];e.refresh();
 assert.ok(Math.abs(mesh().position.y-.45*.3048)<1e-8);
 s.plan.site.pool={polygon:[[5,5],[15,5],[15,15],[5,15]]};e.refresh();assert.equal(mesh().position.y,0);
 assert.equal(s.plan.light_fixtures['light.a'][0].at[2],0);s.signal.abort();
});
await test('preview toggle only for light fixtures, tracks switch and quota without saving',async()=>{
 const {fixtureCard}=await modules(),s=setup();let enabled=false,notify=()=>{};
 const preview={on:()=>enabled,set(id,on){assert.equal(id,fixture.id);enabled=on;notify();},overflow:()=>enabled?[fixture.id]:[],onChange(fn){notify=fn;return()=>{};}};
 const card=fixtureCard({...s,library:undefined,entity_id:'light.a',preview}),toggle=byText(card,'Preview light');assert.ok(toggle);assert.equal(toggle.getAttribute('aria-pressed'),'false');
 await click(toggle);assert.equal(toggle.getAttribute('aria-pressed'),'true');assert.ok(textOf(card).includes("Glow only: this tier's real lights are full."));assert.equal(s.sent.length,0);
 s.plan.light_fixtures['light.a']=[{...fixture,shape:'model',model:'empty',model_frame:{anchors:[]}}];
 const empty=fixtureCard({...s,library:undefined,entity_id:'light.a',preview}),mountToggle=byText(empty,'Preview light');assert.ok(mountToggle);
 await click(mountToggle);assert.equal(mountToggle.getAttribute('aria-pressed'),'false');assert.equal(s.sent.length,0);
});
await test('model fixture summary and body show actual light shapes including legacy anchors',async()=>{
 const {fixtureCard,createFixtureEditor}=await modules(),s=setup(),previous=window.twinManifest,previousFetch=globalThis.fetch;
 window.twinManifest={tv:{kind:'lamp',name:'TV'}};globalThis.fetch=async()=>new Response('[]',{status:200});
 const anchor=(id,extra={})=>({id,kind:'light',at:[0,0,0],dir:[0,-1,0],...extra});
 try{
  for(const [anchors,label] of [
   [[anchor('area',{shape:'area',size:[1,1]})],'1 area light'],
   [[anchor('a',{cone_deg:40}),anchor('b',{shape:'spot',cone_deg:50})],'2 spot lights'],
   [[anchor('point'),anchor('area',{shape:'area',size:[1,1]})],'1 point, 1 area'],
   [[anchor('line',{shape:'line',to:[1,0,0]})],'1 line light'],
   [[],'lights from its mount']]){
   s.plan.light_fixtures['light.a']=[{...fixture,shape:'model',model:'tv',model_frame:{anchors}}];
   const card=fixtureCard({...s,library:undefined,entity_id:'light.a'}),row=card.querySelector('details');
   assert.ok(row.querySelector('summary').textContent.includes(label));
   assert.equal(row.querySelector('[data-fixture-model-info]').textContent,'TV · '+label);
   // Device and selected-fixture cards both mount the same fixtureCard builder.
   const signal=new AbortController(),editor=createFixtureEditor({...s,library:undefined,signal:signal.signal});editor.showDevice({entity_id:'light.a',name:'TV',device_id:'tv'});
   assert.ok(textOf(document.getElementById('piece-card')).includes(label));
   editor.showDevice({entity_id:'light.a',name:'TV',device_id:'tv'},fixture.id);
   assert.ok(textOf(document.getElementById('piece-card')).includes(label));signal.abort();
  }
 }finally{window.twinManifest=previous;globalThis.fetch=previousFetch;s.signal.abort();}
});
const gableFixtures=[];
for(const ridge of ['x','y'])for(const gable of ['front','rear'])for(const resolved of [true,false])await test(`gable_window_${ridge}_${gable}_${resolved?'floor':'absolute'}_point_and_line_save`,async()=>{
 const {createFixtureEditor}=await modules(),s=setup();
 const piece={id:'window',model:'window-model',section:'section',gable,width:2,sill:1,head:4,...(ridge==='x'?{y:4}:{x:6})};
 const b={id:'house',position:[10,20],rotation:37,base:2,
  levels:[{id:'L3',elevation:25,ceiling:9},...(resolved?[{id:'L1',elevation:0,ceiling:9},{id:'L2',elevation:11,ceiling:9}]:[])],
  roof:{sections:[{id:'section',ridge,rect:[0,0,12,8],plate:20}]},openings:[piece],walls:[],rooms:[]};
 s.plan.buildings=[b];
 s.library.surfaceAt=ev=>({kind:'model-part',pieceKind:'opening',pieceId:piece.id,building:b,piece,point:[ev.clientX,4,22],normal:[0,0,1]});
 s.library.ground=()=>{throw Error('gable-window click fell to ground');};
 const e=createFixtureEditor({...s,signal:s.signal.signal,report:err=>s.errors.push(err)});
 try{
  e.add('light.a','point');e.pointerDown(evt(10));await e.pointerUp(evt(10));
  e.add('light.a','line');for(const x of [10,20]){e.pointerDown(evt(x));await e.pointerUp(evt(x));}
  await fire(document,'keydown',{key:'Enter'});
  assert.deepEqual(s.errors,[]);assert.equal(s.sent.length,2);
  assert.deepEqual(s.sent.map(o=>o.fixture.shape),['point','line']);
  for(const {fixture:f} of s.sent){
   assert.equal(f.ref,resolved?'floor':'absolute');
   if(resolved){assert.equal(f.building,'house');assert.equal(f.level,'L2');}
   else{assert.equal(f.building,undefined);assert.equal(f.level,undefined);}
   const anchors=f.shape==='line'?f.anchors:[f.anchor];
   assert.ok(anchors.every(a=>a?.host.kind==='opening'&&a.host.id===piece.id&&a.host.frame==='piece'));
   gableFixtures.push(f);
  }
 }finally{s.signal.abort();}
});
await test('gable_window_level_prefers_section_then_roof_then_plate_then_absolute',async()=>{
 for(const expected of ['section','roof','plate','absolute']){
  const {createFixtureEditor}=await modules(),s=setup();
  const piece={id:'window',section:'roof-section',gable:'front'};
  const b={id:'house',position:[0,0],levels:expected==='absolute'?[]:[{id:'L1',elevation:0,ceiling:9},{id:'L2',elevation:11,ceiling:9}],
   roofs:expected==='roof'?[{id:'roof-section',level:'L1'}]:[],roof:{sections:[{id:'roof-section',plate:20,...(expected==='section'?{level:'L1'}:{})}]},openings:[piece]};
  s.plan.buildings=[b];s.library.surfaceAt=()=>({kind:'model-part',pieceKind:'opening',pieceId:piece.id,piece,building:b,point:[1,1,22],normal:[0,0,1]});
  const e=createFixtureEditor({...s,signal:s.signal.signal,report:err=>s.errors.push(err)});
  try{e.add('light.a','point');e.pointerDown(evt(10));await e.pointerUp(evt(10));const f=s.sent.at(-1)?.fixture;
   assert.equal(f?.ref,expected==='absolute'?'absolute':'floor',JSON.stringify(s.errors));
   assert.equal(f.level,expected==='absolute'?undefined:expected==='plate'?'L2':'L1');
  }finally{s.signal.abort();}
 }
});
for(const site of [false,true])await test('point_spot_place_on_'+(site?'yard':'house')+'_model',async()=>{
 const {createFixtureEditor}=await modules(),s=setup();
 const piece={id:'model-host',asset:'chair',at:[4,5,3],level:'L2',rotation:0};
 const b={id:'house',position:[10,20],rotation:90,base:2,levels:[{id:'L2',elevation:11,ceiling:9}],items:[piece],walls:[],rooms:[]};
 if(site)s.plan.site.furniture=[piece];else s.plan.buildings=[b];
 s.library.surfaceAt=()=>({kind:'model-part',pieceKind:site?'furniture':'item',pieceId:piece.id,buildingId:site?null:b.id,building:site?null:b,piece,point:[4,5,site?6:17],normal:[1,0,0]});
 s.library.ground=()=>{throw Error('model click fell to ground');};
 const e=createFixtureEditor({...s,signal:s.signal.signal,report:err=>s.errors.push(err)});
 try{for(const shape of ['point','spot']){e.add('light.a',shape);e.pointerDown(evt(10));await e.pointerUp(evt(10));
  const f=s.sent.at(-1)?.fixture;assert.ok(f,JSON.stringify(s.errors));
  assert.equal(f.ref,site?'absolute':'floor');if(!site){assert.equal(f.building,'house');assert.equal(f.level,'L2');}assert.equal(f.anchor.host.kind,site?'furniture':'item');assert.equal(f.anchor.host.id,piece.id);
  assert.ok(Math.abs(f.at[2]-6)<1e-6);assert.equal(f.anchor.local.length,3);
 }assert.deepEqual(s.errors,[]);}finally{s.signal.abort();}
});
for(const site of [false,true])await test('lamp_model_placed_on_'+(site?'yard':'L2_house')+'_model_anchors_without_gap',async()=>{
 const {createFixtureEditor}=await modules(),s=setup(),piece={id:'table',asset:'chair',at:[4,5],elevation:2,level:'L2'};const b={id:'house',position:[0,0],base:2,levels:[{id:'L2',elevation:11}],items:[piece]};if(site)s.plan.site.furniture=[piece];else s.plan.buildings=[b];
 window.twinManifest={lamp:{kind:'lamp',name:'Lamp'}};window.promptChoice=async()=> 'lamp';
 s.library.surfaceAt=()=>({kind:'model-part',pieceKind:site?'furniture':'item',pieceId:piece.id,piece,building:site?null:b,point:[4,5,site?5:16],normal:[0,0,1]});
 s.library.ground=()=>{throw Error('model click fell to ground');};
 const e=createFixtureEditor({...s,signal:s.signal.signal,report:err=>s.errors.push(err)});
 try{await e.addLampModel('light.a');e.pointerDown(evt(10));await e.pointerUp(evt(10));const f=s.sent.at(-1)?.fixture;
 assert.equal(f?.shape,'model',JSON.stringify(s.errors));assert.deepEqual(f.at,[4,5,5]);assert.equal(f.anchor.host.id,'table');assert.equal(f.ref,site?'absolute':'floor');if(!site){assert.equal(f.building,'house');assert.equal(f.level,'L2');}assert.deepEqual(f.mount_normal,[0,0,1]);}
 finally{s.signal.abort();window.twinManifest={};}
});
const nearVector=(actual,expected)=>{
 assert.equal(actual?.length,expected.length);
 actual.forEach((v,i)=>assert.ok(Math.abs(v-expected[i])<1e-9,`${actual} != ${expected}`));
};
async function fireplaceSetup(rotation,side='left',placement='breast'){
 const s=setup(),{fireplaceSurface}=await import(file('static/twin/editor/library.js'));
 const wall={id:'w1',from:[0,0],to:[20,0],thickness:.5,level:'L1',...(placement==='flush'?{exterior:true}:{})};
 const piece={id:'fp1',host:{wall:'w1',side},at:10,placement,width_ft:6,depth_ft:2};
 const b={id:'house',position:[40,30],rotation,base:2,levels:[{id:'L1',elevation:0,ceiling:9}],walls:[wall],fireplaces:[piece],
  rooms:[{id:'room',level:'L1',polygon:[[0,0],[20,0],[20,15],[0,15]].map(([x,y])=>[x,side==='right'?-y:y])}]};
 s.plan.buildings=[b];
 s.library.surfaceAt=ev=>fireplaceSurface(b,piece,[ev.clientX,0,ev.clientY]);
 s.library.ground=()=>{throw Error('fireplace click fell to ground');};
 const a=rotation*Math.PI/180;
 const sign=side==='right'?-1:1;
 return {...s,b,wall,normal:[-Math.sin(a)*sign,Math.cos(a)*sign,0],
  lotPoint:(x,y,z)=>[40+x*Math.cos(a)-y*Math.sin(a),30+x*Math.sin(a)+y*Math.cos(a),z]};
}
for(const rotation of [0,90])for(const kind of ['fireplace','wall'])await test(`lamp_model_on_${kind}_rotation_${rotation}_faces_out_without_gap`,async()=>{
 const {createFixtureEditor}=await modules(),s=await fireplaceSetup(rotation),previous=window.twinManifest,previousChoice=window.promptChoice;
 if(kind==='wall')s.library.surfaceAt=()=>({building:s.b,kind:'wall',piece:s.wall,side:'left',level:'L1',point:[10,0,6]});
 else{const hit=s.library.surfaceAt(evt(10,6));assert.equal(hit.kind,'fireplace');assert.equal(hit.normal,undefined);nearVector(hit.point,[10,2.25,6]);}
 window.twinManifest={lamp:{kind:'lamp',name:'Lamp'}};window.promptChoice=async()=> 'lamp';
 const e=createFixtureEditor({...s,signal:s.signal.signal,report:err=>s.errors.push(err)});
 try{
  await e.addLampModel('light.a');e.pointerDown(evt(10,6));await e.pointerUp(evt(10,6));
  assert.deepEqual(s.errors,[]);assert.equal(s.sent.length,1);assert.equal(s.sent[0].op,'add_light_fixture');
  const f=s.sent[0].fixture;assert.equal(f.shape,'model');assert.equal(f.ref,'floor');assert.equal(f.building,'house');assert.equal(f.level,'L1');
  nearVector(f.mount_normal,s.normal);nearVector(f.at,s.lotPoint(10,kind==='wall'?.25:2.25,6));
 }finally{s.signal.abort();window.twinManifest=previous;window.promptChoice=previousChoice;}
});
for(const [side,placement,y] of [['right','breast',-2.25],['left','flush',.25]])await test(`lamp_model_on_${side}_${placement}_fireplace_front`,async()=>{
 const {createFixtureEditor}=await modules(),s=await fireplaceSetup(0,side,placement),previous=window.twinManifest,previousChoice=window.promptChoice;
 window.twinManifest={lamp:{kind:'lamp',name:'Lamp'}};window.promptChoice=async()=> 'lamp';
 const e=createFixtureEditor({...s,signal:s.signal.signal,report:err=>s.errors.push(err)});
 try{
  const hit=s.library.surfaceAt(evt(10,6));nearVector(hit.point,[10,y,6]);
  assert.equal(hit.room?.id,'room');if(placement==='flush')assert.equal(s.wall.exterior,true);
  await e.addLampModel('light.a');e.pointerDown(evt(10,6));await e.pointerUp(evt(10,6));
  assert.deepEqual(s.errors,[]);assert.equal(s.sent.length,1);assert.equal(s.sent[0].op,'add_light_fixture');
  const f=s.sent[0].fixture;assert.equal(f.shape,'model');assert.equal(f.ref,'floor');assert.equal(f.building,'house');assert.equal(f.level,'L1');
  nearVector(f.mount_normal,side==='right'?[0,-1,0]:[0,1,0]);nearVector(f.at,s.lotPoint(10,y,6));
 }finally{s.signal.abort();window.twinManifest=previous;window.promptChoice=previousChoice;}
});
for(const rotation of [0,90])await test(`move_model_to_fireplace_rotation_${rotation}_faces_out_without_gap`,async()=>{
 const {createFixtureEditor}=await modules(),s=await fireplaceSetup(rotation);
 s.plan.light_fixtures['light.a']=[{id:fixture.id,shape:'model',model:'lamp',ref:'absolute',at:[10,10,0],mount_normal:[0,0,1]}];
 const e=createFixtureEditor({...s,signal:s.signal.signal,report:err=>s.errors.push(err)});
 try{
  e.move('light.a',s.plan.light_fixtures['light.a'][0]);e.pointerDown(evt(10,6));await e.pointerUp(evt(10,6));
  assert.deepEqual(s.errors,[]);assert.equal(s.sent.length,1);assert.equal(s.sent[0].op,'update_light_fixture');assert.equal(s.sent[0].id,fixture.id);
  const c=s.sent[0].change;assert.equal(c.ref,'floor');assert.equal(c.building,'house');assert.equal(c.level,'L1');
  nearVector(c.mount_normal,s.normal);nearVector(c.at,s.lotPoint(10,2.25,6));
 }finally{s.signal.abort();}
});
for(const rotation of [0,90])await test(`spot_on_fireplace_rotation_${rotation}_has_outward_gap_and_keeps_default_aim`,async()=>{
 const {createFixtureEditor}=await modules(),s=await fireplaceSetup(rotation),e=createFixtureEditor({...s,signal:s.signal.signal,report:err=>s.errors.push(err)});
 try{
  e.add('light.a','spot');e.pointerDown(evt(10,6));await e.pointerUp(evt(10,6));assert.deepEqual(s.errors,[]);
  const f=s.sent.at(-1)?.fixture;assert.equal(f?.shape,'spot');nearVector(f.at,s.lotPoint(10,2.25+1/12,6));
  nearVector(f.aim,[f.at[0]+20,f.at[1],f.at[2]]);
 }finally{s.signal.abort();}
});
// Explicit Out keeps its existing fixed lot direction; Clicked face follows the host rotation.
for(const rotation of [0,90])for(const facing of (rotation===0?['surface','out']:['surface']))await test(`area_on_fireplace_rotation_${rotation}_facing_${facing}`,async()=>{
 const {createFixtureEditor}=await modules(),s=await fireplaceSetup(rotation),e=createFixtureEditor({...s,signal:s.signal.signal,report:err=>s.errors.push(err)});
 try{
  e.add('light.a','area');e.pointerDown(evt(9,5));
  const select=document.getElementById('device-tools').querySelector('[aria-label="Facing"]');
  assert.equal(select.value,'surface','vertical fireplace defaults to the clicked face');
  if(facing==='out'){select.value='out';await fire(select,'change');}
  e.pointerMove(evt(11,7));await e.pointerUp(evt(11,7));await click(byText(document.getElementById('device-tools'),'Finish'));
  assert.deepEqual(s.errors,[]);const f=s.sent.at(-1)?.fixture;assert.equal(f?.shape,'area');assert.equal(f.ref,'floor');
  if(facing==='surface')nearVector(f.facing,s.normal);else assert.equal(f.facing,'out');
  nearVector(f.at,s.lotPoint(10,2.25+1/12,6));nearVector(f.size_ft,[2,2]);
 }finally{s.signal.abort();}
});
for(const site of [false,true])await test('line_area_place_on_'+(site?'yard':'house')+'_model',async()=>{
 const {createFixtureEditor}=await modules(),s=setup(),piece={id:'model-host',asset:'chair',at:[4,5,3],level:'L2'};
 const b={id:'house',position:[0,0],levels:[{id:'L2',elevation:11,ceiling:9}],items:[piece],walls:[],rooms:[]};
 if(site)s.plan.site.furniture=[piece];else s.plan.buildings=[b];
 s.library.surfaceAt=ev=>({kind:'model-part',pieceKind:site?'furniture':'item',pieceId:piece.id,buildingId:site?null:b.id,building:site?null:b,piece,partKey:'screen',point:[ev.clientX,ev.clientY,site?6:17],normal:[0,0,1]});
 s.library.ground=()=>{throw Error('model click fell to ground');};
 const e=createFixtureEditor({...s,signal:s.signal.signal,report:err=>s.errors.push(err)});
 try{
  e.add('light.a','line');for(const x of [10,20]){e.pointerDown(evt(x));await e.pointerUp(evt(x));}
  await fire(document,'keydown',{key:'Enter'});const line=s.sent.at(-1)?.fixture;assert.equal(line?.shape,'line',JSON.stringify(s.errors));
  assert.equal(line.ref,site?'absolute':'floor');if(!site){assert.equal(line.building,'house');assert.equal(line.level,'L2');}assert.ok(line.anchors.every(a=>a.host.id===piece.id));assert.ok(line.path.every(p=>p[2]>6));
  e.add('light.a','area');e.pointerDown(evt(10,10));e.pointerMove(evt(16,14));await e.pointerUp(evt(16,14));
  await click(byText(document.getElementById('device-tools'),'Finish'));const area=s.sent.at(-1)?.fixture;
  assert.equal(area?.shape,'area',JSON.stringify(s.errors));assert.equal(area.ref,site?'absolute':'floor');if(!site){assert.equal(area.building,'house');assert.equal(area.level,'L2');};assert.equal(area.anchor.host.id,piece.id);assert.equal(area.glow_part,'screen');assert.ok(area.at[2]>6);assert.deepEqual(area.facing,[0,0,1]);assert.deepEqual(s.errors,[]);
 }finally{s.signal.abort();}
});

for(const site of [false,true])await test('effect_point_on_'+(site?'yard':'house')+'_keeps_anchor',async()=>{
 const {createFixtureEditor}=await modules(),s=setup(),piece={id:'model-host',asset:'chair',at:[4,5,3],level:'L2'};
 const b={id:'house',position:[0,0],base:2,levels:[{id:'L2',elevation:11}],items:[piece]};
 if(site)s.plan.site.furniture=[piece];else s.plan.buildings=[b];
 s.library.surfaceAt=()=>({kind:'model-part',pieceKind:site?'furniture':'item',pieceId:piece.id,piece,building:site?null:b,point:[4,5,site?6:17],normal:[0,0,1]});
 window.promptChoice=async()=> 'fire';
 const e=createFixtureEditor({...s,signal:s.signal.signal,report:err=>s.errors.push(err)});
 try{await e.addEffect('switch.demo');e.pointerDown(evt(10));await e.pointerUp(evt(10));const f=s.sent.at(-1)?.fixture;
 assert.equal(f?.type,'fire',JSON.stringify(s.errors));assert.equal(f.anchor.host.id,piece.id);assert.equal(f.ref,site?'absolute':'floor');assert.deepEqual(s.errors,[]);
 }finally{s.signal.abort();}
});

await test('upward_fixture_gate_reads_the_mitred_porch_height',async()=>{
 const {createFixtureEditor}=await modules(),s=setup();
 const sections=[
  {id:'leg-a',roof:'leg-a',roof_group:'porch',kind:'shed',rect:[-12,0,6,6],plate:9,pitch:3,low_side:'y1',overhang:0},
  {id:'leg-b',roof:'leg-b',roof_group:'porch',kind:'shed',rect:[0,-12,6,6],plate:9,pitch:3,low_side:'x1',overhang:0}];
 const b={id:'b',position:[0,0],base:0,levels:[{id:'L1',elevation:0,ceiling:10}],walls:[],
  rooms:[{id:'porch',kind:'porch',level:'L1',polygon:[[0,0],[6,0],[6,6],[0,6]]}],roof:{sections}};
 s.plan.buildings=[b];s.plan.light_fixtures={};
 s.library.surfaceAt=()=>({building:b,point:[0,1,10.5],level:'L1',kind:'roof',piece:sections[1]});
 s.library.ceilingAt=()=>null;
 const rect=s.view.renderer3.domElement.getBoundingClientRect(),ev=evt(rect.left+rect.width/2,rect.top+rect.height/2);
 const editor=createFixtureEditor({...s,signal:s.signal.signal,report:e=>s.errors.push(e)});
 try{
  // At (5,1), the drawn hip is 9.25 ft and the discarded plane is 10.25 ft.
  for(const [height,count] of [[9,0],[9.6,1]]){
   s.view.camera.position.set(5*.3048,height*.3048,-1*.3048);
   s.view.camera.lookAt(0,10.5*.3048,-1*.3048);s.view.camera.updateProjectionMatrix();s.view.camera.updateMatrixWorld(true);
   editor.add('light.a','point');editor.pointerDown(ev);await editor.pointerUp(ev);
   assert.equal(s.sent.length,count,'inside is below the hip; above its lower plane is outside');
  }
  assert.equal(s.sent[0].op,'add_light_fixture');assert.deepEqual(s.errors,[]);
 }finally{s.signal.abort();}
});
for(const heavy of [false,true])await test((heavy?'unbatched':'merged')+'_model_surface_selects_one_fixture_and_device_card',async()=>{
 const {createFixtureEditor}=await modules(),{buildFixtureModels}=await import(file('static/twin/fixture_models.js'));
 const {disposeObject}=await import(file('static/twin/twin_library.js')),s=setup();
 s.plan.light_fixtures['light.a']=[{id:'surface:a',shape:'model',model:'sconce',at:[0,0,0],ref:'floor',building:'house',level:'L2',model_frame:{glow:['glass']}},
  {id:'surface:b',shape:'model',model:'sconce',at:[20,0,0],model_frame:{glow:['glass']}}];
 s.plan.buildings=[{id:'house',position:[0,0],levels:[{id:'L2',elevation:0,ceiling:8}],rooms:[],walls:[]}];
 const built=buildFixtureModels(s.plan,{},'low',{load:async()=>{const root=new THREE.Group();
  for(const partKey of ['glass','shade']){const mesh=new THREE.Mesh(new THREE.BoxGeometry(2,2,2,heavy?30:1,heavy?30:1,heavy?30:1),new THREE.MeshStandardMaterial());mesh.userData.partKey=partKey;root.add(mesh);}return root;}});
 await built.ready;const floor=new THREE.Group();s.view.groups={site:built.group,levels:{'house:L2':floor}};s.view.scene.add(built.group);
 s.view.camera.position.set(0,0,20);s.view.camera.lookAt(0,0,0);s.view.camera.updateProjectionMatrix();
 const editor=createFixtureEditor({...s,signal:s.signal.signal,report:e=>s.errors.push(e)});
 try{
  assert.equal(built.batches.size,heavy?0:1,'exercise the intended surface path');
  const rect=s.view.renderer3.domElement.getBoundingClientRect(),hits=editor.hits(rect.left+rect.width/2,rect.top+rect.height/2);
  assert.ok(hits.length);assert.equal(hits[0].fixtureId,'surface:a');assert.equal(hits[0].entity_id,'light.a');
  assert.equal(editor.selectPick(hits[0]),true);
  assert.ok(document.getElementById('piece-card').querySelector('[data-fixture-id="surface:a"]'));
  const {selectionBoxFor}=await import(file('static/twin/editor/selection_bounds.js'));
  const bounds=selectionBoxFor({yard:built.group,plan:s.plan,pieceId:'surface:a',buildingId:'house',kind:'light_fixture'});
  assert.equal(bounds?.entity_id,'light.a','batched and unbatched bounds preserve the same entity');
  floor.visible=false;assert.equal(editor.hits(rect.left+rect.width/2,rect.top+rect.height/2).length,0,'hidden floor models are unpickable like their markers');
  floor.visible=true;assert.equal(editor.hits(rect.left+rect.width/2,rect.top+rect.height/2)[0]?.fixtureId,'surface:a');
 }finally{s.signal.abort();disposeObject(built.group);}
});
await test('multi_drop_posts_one_op_per_click',async()=>{
 const {createFixtureEditor}=await modules(),s=setup(),editor=createFixtureEditor({...s,signal:s.signal.signal,report:e=>s.errors.push(e)});
 editor.add('light.a','point');for(const x of [10,20,30]){assert.equal(editor.pointerDown(evt(x)),true);await editor.pointerUp(evt(x));}
 assert.deepEqual(s.sent.map(o=>o.op),['add_light_fixture','add_light_fixture','add_light_fixture']);
 assert.deepEqual(s.sent.map(o=>o.fixture.at),[[10,10,0],[20,10,0],[30,10,0]]);
 await click(byText(document.getElementById('device-tools'),'Done'));assert.equal(editor.pointerDown(evt(40)),false);
 assert.equal(s.view.controls.enabled,true);s.signal.abort();assert.deepEqual(s.errors,[]);
});
await test('refresh_before_any_house_exists',async()=>{
 // A household that has not built a house yet has no plan; the editor must still open.
 const {createFixtureEditor}=await modules(),s=setup();let plan=null;
 const editor=createFixtureEditor({...s,getPlan:()=>plan,signal:s.signal.signal,report:e=>s.errors.push(e)});
 editor.refresh();plan=s.plan;editor.refresh();
 assert.ok(s.view.scene.children.length>0);s.signal.abort();assert.deepEqual(s.errors,[]);
});
await test('aim_drag_commits_once_with_cone',async()=>{
 const {aimTool}=await import(file('static/twin/editor/aim_tool.js'));const commits=[],s=setup();
 const tool=aimTool({at:fixture.at,aim:fixture.aim,cone_deg:90,onCommit:v=>commits.push(v)});
 assert.equal(tool.dragging(),false);tool.begin();assert.equal(tool.dragging(),true);
 tool.move([25,10,0]);tool.move([30,10,0]);tool.cone(60);assert.equal(commits.length,0);
 await tool.end();await tool.end();assert.deepEqual(commits,[{aim:[30,10,0],cone_deg:60}]);
 assert.equal(tool.dragging(),false);
 assert.ok(tool.preview.children.length);tool.begin();tool.move([40,10,0]);await tool.end(true);assert.equal(tool.dragging(),false);assert.equal(commits.length,1);
 tool.begin();tool.stop();assert.equal(tool.dragging(),false);tool.begin();assert.equal(tool.dragging(),false);
});
await test('camera_facing_maps_to_aim',async()=>{
 const {cameraView}=await modules();const m={entity_id:'camera.a',at:[2,3,5],facing_deg:90};
 const v=cameraView({},m);assert.equal(v.fov_deg,90);assert.ok(Math.abs(v.aim[0]-2)<1e-8);assert.deepEqual(v.aim.slice(1),[23,5]);
 const saved={at:[1,2,3],aim:[4,5,0],fov_deg:70};assert.deepEqual(cameraView({camera_views:{'camera.a':saved}},m),{...saved,at:m.at});
 const s=setup(),{createFixtureEditor}=await modules();const e=createFixtureEditor({...s,signal:s.signal.signal});
 e.aimCamera(m);assert.equal(e.dragging(),false);e.pointerDown(evt(10));assert.equal(e.dragging(),true);
 e.pointerMove(evt(20));await e.pointerUp(evt(20));assert.equal(e.dragging(),false);
 assert.equal(s.sent.length,1);assert.equal(s.sent[0].op,'set_camera_view');assert.equal(s.sent[0].entity_id,'camera.a');s.signal.abort();
});
await test('rows_edit_duplicate_delete_no_browser_dialogs',async()=>{
 for(const name of ['alert','confirm','prompt'])window[name]=()=>{throw Error('browser dialog');};
 const {fixtureCard}=await modules(),s=setup(),confirms=[];window.promptConfirm=async(...args)=>{confirms.push(args);return true;};
 const node=fixtureCard({entity_id:'light.a',getPlan:s.getPlan,canEdit:s.canEdit,op:s.op});document.body.append(node);
 const share=node.querySelector('[aria-label="Share"]');share.value='2';await fire(share,'change');
 assert.deepEqual(s.sent[0],{op:'update_light_fixture',entity_id:'light.a',id:fixture.id,change:{share:2}});
 share.value='';await fire(share,'change');assert.deepEqual(s.sent.at(-1).change,{share:null});
 const softness=node.querySelector('[aria-label="Softness"]');softness.value='.7';await fire(softness,'change');assert.equal(s.sent.at(-1).change.softness,.7);
 await click(byText(node,'Duplicate'));assert.equal(s.sent.at(-1).op,'add_light_fixture');assert.equal(s.sent.at(-1).fixture.id,undefined);
 await click(byText(node,'Delete'));assert.equal(confirms.length,1);assert.equal(s.sent.at(-1).op,'delete_light_fixture');
 const output=node.querySelector('[aria-label="Output (lm)"]');output.value='1200';await fire(output,'change');assert.equal(s.sent.at(-1).output_lm,1200);
});
await test('area_glow_picker_lists_host_parts_and_none_clears',async()=>{
 const {fixtureCard}=await modules(),s=setup();
 const host={id:'tv',asset:'demo-tv',at:[0,0]};s.plan.site.furniture=[host];
 s.plan.light_fixtures['light.a']=[{...fixture,shape:'area',size_ft:[3,2],glow_part:'screen',anchor:{host:{kind:'furniture',id:'tv'},local:[0,0,0]}}];
 window.twinManifest={'demo-tv':{kind:'furniture',parts:[{key:'screen',name:'Screen'},{key:'body',name:'Body'}]}};
 const node=fixtureCard({entity_id:'light.a',getPlan:s.getPlan,canEdit:s.canEdit,op:s.op,report:e=>s.errors.push(e)});
 const select=node.querySelector('[aria-label="Glow part"]');assert.ok(select);assert.equal(select.value,'screen');
 assert.deepEqual(select.children.map(o=>o.value),['','screen','body']);
 select.value='';await fire(select,'change');assert.deepEqual(s.sent.at(-1).change,{glow_part:null});
 s.lock();select.value='body';await fire(select,'change');assert.equal(s.sent.length,1,'read-only cannot set a glow part');
 window.twinManifest={};
});
await test('removed_area_glow_part_stays_selected_until_none_clears',async()=>{
 const {fixtureCard}=await modules(),s=setup();
 s.plan.site.furniture=[{id:'tv',asset:'demo-tv',at:[0,0]}];
 s.plan.light_fixtures['light.a']=[{...fixture,shape:'area',size_ft:[3,2],glow_part:'screen',anchor:{host:{kind:'furniture',id:'tv'},local:[0,0,0]}}];
 window.twinManifest={'demo-tv':{kind:'furniture',parts:[{key:'body',name:'Body'}]}};
 const node=fixtureCard({entity_id:'light.a',getPlan:s.getPlan,canEdit:s.canEdit,op:s.op,report:e=>s.errors.push(e)});
 const select=node.querySelector('[aria-label="Glow part"]');
 assert.equal(select.value,'screen');assert.equal(select.children.find(o=>o.value==='screen').textContent,'screen (part removed)');
 select.value='';await fire(select,'change');assert.deepEqual(s.sent.at(-1).change,{glow_part:null});
 assert.equal(s.plan.light_fixtures['light.a'][0].glow_part,'screen','card waits for save');
 window.twinManifest={};
});
await test('read_only_for_non_parents',async()=>{
 const {fixtureCard,createFixtureEditor}=await modules(),s=setup();s.lock();
 const node=fixtureCard({entity_id:'light.a',getPlan:s.getPlan,canEdit:s.canEdit,op:s.op});
 assert.ok(textOf(node).includes('Spot'));assert.ok(node.querySelectorAll('input,select,button').every(n=>n.disabled));
 for(const n of node.querySelectorAll('input')){n.value='4';await fire(n,'change');}
 const e=createFixtureEditor({...s,signal:s.signal.signal});e.add('light.a','point');assert.equal(e.pointerDown(evt(10)),false);assert.deepEqual(s.sent,[]);s.signal.abort();
});
await test('real_device_card_wiring_and_line_controls',async()=>{
 const {createHaLink}=await import(file('static/twin/editor/ha_link.js'));
 const {createDevicePlacement}=await import(file('static/twin/editor/device_placement.js'));
 const s=setup(),device={device_id:'d',entity_id:'light.a',entities:['light.a','switch.b'],name:'Garden lights',kind:'light',area_id:'garden'};
 s.plan.site.yard_rooms=[{id:'yard',ha_area:'garden',polygon:[[0,0],[90,0],[90,90],[0,90]]}];
 s.plan.light_fixtures['light.a'].push({id:'fixture:line',shape:'line',ref:'absolute',path:[[0,0,1],[10,0,1]],facing:'out',width_in:.5,share:2,
  snap:{host:{kind:'wall',id:'w'},edge:{from:[0,0],to:[10,0]},t0:0,t1:1}});
 const link=createHaLink({api:{request:async()=>({available:true,areas:[{area_id:'garden',name:'Garden'}],rooms:[{room:'yard',building:null,ha_area:'garden'}],devices:[device]}),report:e=>{throw e;}},
  onCommit:s.op,signal:s.signal.signal,getPlan:s.getPlan,canEdit:s.canEdit});s.tools.haLink=link;await link.refresh();
 const placement=createDevicePlacement({...s,signal:s.signal.signal});
 const host=document.createElement('div'),record={kind:'yard_rooms',piece:s.plan.site.yard_rooms[0],building:null};link.draw(host,record);
 await click(byText(host,'Fixtures'));const card=document.getElementById('piece-card');assert.equal(card.querySelectorAll('[data-fixture-entity]').length,2);
 const line=card.querySelector('[data-fixture-id="fixture:line"]');assert.equal(line.querySelector('[aria-label="Share"]').disabled,false);
 for(const name of ['Redraw','Duplicate','Delete','Pick another edge'])assert.ok(byText(line,name));
 await click(byText(card,'Add point fixtures'));assert.equal(document.getElementById('device-tools').hidden,false);
 placement.pointerDown(evt(12));await placement.pointerUp(evt(12));assert.equal(s.sent.at(-1).op,'add_light_fixture');
 placement.cancel();s.lock();link.draw(host,record);await click(byText(host,'Fixtures'));assert.ok(card.querySelectorAll('input,select').every(n=>n.disabled));
 assert.ok(card.querySelectorAll('button').filter(n=>textOf(n)!=='Close').every(n=>n.disabled));
 s.signal.abort();
});
await test('floor_drop_move_and_wall_aim_keep_raw_lot_coordinates',async()=>{
 const {createFixtureEditor}=await modules(),s=setup();
 const building={id:'b',rotation:90,position:[20,30],base:2,levels:[{id:'L1',elevation:9,ceiling:9}],rooms:[],walls:[]};s.plan.buildings=[building];
 s.library.surfaceAt=()=>({building,point:[2,3,15],level:'L1',kind:'wall'});
 const e=createFixtureEditor({...s,signal:s.signal.signal});e.add('light.a','spot');e.pointerDown(evt(10));await e.pointerUp(evt(10));
 const f=s.sent[0].fixture;assert.ok(Math.abs(f.at[0]-17)<1e-8);assert.equal(f.at[1],32);assert.equal(f.at[2],6);assert.equal(f.ref,'floor');
 const saved={...f,id:fixture.id};s.library.surfaceAt=()=>({building,point:[5,3,15],level:'L1',kind:'wall'});e.aim('light.a',saved);e.pointerDown(evt(10));e.pointerMove(evt(20));await e.pointerUp(evt(20));
 assert.equal(s.sent[1].change.aim[2],6);assert.equal(s.sent[1].change.cone_deg,90);
 e.move('light.a',saved);s.library.surfaceAt=()=>null;e.pointerDown(evt(40));await e.pointerUp(evt(40));
 assert.deepEqual(s.sent.at(-1).change.at,[40,10,0]);assert.equal(s.sent.at(-1).change.ref,'ground');s.signal.abort();
});
await test('ground_aim_preview_starts_at_displayed_fixture_and_keeps_saved_target',async()=>{
 const {createFixtureEditor}=await modules(),s=setup();
 const f={...fixture,ref:'ground',at:[10,10,0],offset_ft:.2};
 s.plan.light_fixtures['light.a']=[f];
 s.plan.site.beds=[{polygon:[[0,0],[30,0],[30,30],[0,30]],elevation:.5}];
 const e=createFixtureEditor({...s,signal:s.signal.signal});
 try{
  e.aim('light.a',f);
  const root=s.view.scene.getObjectByName('editor-light-fixtures');
  const preview=root.children.find(c=>c.children.some(o=>o.userData.aimHandle));
  const line=preview.children.find(c=>c.isGroup).children[0],positions=line.geometry.attributes.position;
  const origin=new THREE.Vector3().fromBufferAttribute(positions,2);
  assert.ok(origin.distanceTo(new THREE.Vector3(10*.3048,.77*.3048,-10*.3048))<1e-6,'cone starts at the lifted fixture');
  const target=preview.children.find(c=>c.userData.aimHandle);
  assert.deepEqual(target.position.toArray(),[20*.3048,0,-10*.3048]);
  const slider=document.getElementById('device-tools').querySelector('input[type="range"]');
  slider.value='55';await fire(slider,'input');await fire(slider,'change');
  assert.deepEqual(s.sent.at(-1).change,{aim:f.aim,cone_deg:55});
  assert.deepEqual(f.at,[10,10,0]);assert.deepEqual(f.aim,[20,10,0]);
 }finally{s.signal.abort();}
});
await test('cancelled_drag_failed_save_and_slider_are_single_edits',async()=>{
 const {createFixtureEditor}=await modules(),s=setup(),e=createFixtureEditor({...s,signal:s.signal.signal});
 e.aim('light.a',fixture);e.pointerDown(evt(10));e.pointerMove(evt(20));await e.pointerUp(evt(20),true);assert.equal(s.sent.length,0);
 const slider=document.getElementById('device-tools').querySelector('input[type="range"]');slider.value='55';await fire(slider,'input');assert.equal(s.sent.length,0);
 await fire(slider,'change');assert.equal(s.sent.length,1);assert.equal(s.sent[0].change.cone_deg,55);
 s.lock();e.pointerDown(evt(10));await e.pointerUp(evt(20));assert.equal(s.sent.length,1);e.refresh();assert.equal(s.view.controls.enabled,true);s.signal.abort();
 const {aimTool}=await import(file('static/twin/editor/aim_tool.js'));const tool=aimTool({at:fixture.at,aim:fixture.aim,onCommit:async()=>{throw Error('failed');}});
 tool.begin();tool.move([30,30,0]);await assert.rejects(tool.end(),/failed/);await tool.commit();tool.stop();
});
await test('scene_fixture_selection_opens_its_row_and_survives_card_refresh',async()=>{
 const {createFixtureEditor}=await modules(),{createCards}=await import(file('static/twin/editor/cards.js')),s=setup();
 const target=new THREE.Vector3(10*.3048,6*.3048,-10*.3048);s.view.camera.position.copy(target).add(new THREE.Vector3(0,2,5));s.view.camera.aspect=1440/900;s.view.camera.updateProjectionMatrix();s.view.camera.lookAt(target);s.view.camera.updateMatrixWorld(true);
 const e=createFixtureEditor({...s,signal:s.signal.signal});e.refresh();assert.equal(e.pointerDown(evt(720,450)),true);await e.pointerUp(evt(720,450));
 const host=document.getElementById('piece-card'),row=host.querySelector(`[data-fixture-id="${fixture.id}"]`);assert.ok(row.open);
 const cards=createCards({getPlan:s.getPlan,getLabel:()=>'',getKit:()=>({}),canEdit:s.canEdit,op:s.op,select(){},edit(){},ask(){}});cards.draw(null);assert.equal(host.hidden,false);assert.ok(row.open);s.signal.abort();delete host.dataset.fixtureCard;
});
await test('saved_camera_frustum_uses_shared_cone_and_invalidates_live_layout',async()=>{
 const {mountSecurity}=await import(file('static/twin/live/security.js')),{layoutKey}=await import(file('static/twin/live/live.js'));
 const s=setup(),camera={at:[10,10,6],aim:[25,15,0],fov_deg:65},marker={kind:'camera',device_id:'cam',entity_id:'camera.a',at:[10,10,6],building:null};
 const layout={markers:[marker],rooms:[],camera_views:{'camera.a':camera}};s.view.plan=s.plan;
 const live={layout:()=>layout,stale:()=>false,state:()=>({state:'idle'}),peek:()=>({})};
 const layer=mountSecurity({view:s.view,live});layer.update('security');let cone;s.view.scene.traverse(o=>{if(o.userData.cameraCone)cone=o;});
 assert.ok(cone.visible);assert.equal(cone.userData.cameraCone.fov_deg,65);assert.equal(cone.children[0].isLineSegments,true);
 const before=layoutKey(layout,s.plan);camera.aim=[30,20,0];assert.notEqual(layoutKey(layout,s.plan),before);layer.stop();s.signal.abort();
});

await test('camera_view_origin_follows_replacement_in_editor_and_viewer',async()=>{
 const {createFixtureEditor,cameraView}=await modules(),{mountSecurity}=await import(file('static/twin/live/security.js')),s=setup();
 const marker={kind:'camera',device_id:'cam',entity_id:'camera.a',at:[10,10,6],building:null};
 const editor=createFixtureEditor({...s,signal:s.signal.signal});editor.aimCamera(marker);editor.pointerDown(evt(10));await editor.pointerUp(evt(30));
 const saved=s.sent[0].view;s.plan.camera_views={'camera.a':saved};marker.at=[40,20,8];
 assert.deepEqual(cameraView(s.plan,marker),{at:marker.at,aim:saved.aim,fov_deg:saved.fov_deg});
 const legacy={...saved,at:[1,2,3]},layout={markers:[marker],rooms:[],camera_views:{'camera.a':legacy}};s.view.plan=s.plan;
 const layer=mountSecurity({view:s.view,live:{layout:()=>layout,stale:()=>false,state:()=>({state:'idle'}),peek:()=>({})}});
 const cone=layer.warmObjects().find(o=>o.userData.cameraCone),positions=cone.children[0].geometry.attributes.position;
 const origin=new THREE.Vector3(marker.at[0]*.3048,marker.at[2]*.3048,-marker.at[1]*.3048);
 assert.ok(Array.from({length:positions.count},(_,i)=>new THREE.Vector3().fromBufferAttribute(positions,i)).some(p=>p.distanceTo(origin)<1e-6));
 assert.equal(layer.key().items.find(item=>item.swatch==='cone').label,'Camera view');assert.equal('at' in saved,false);layer.stop();s.signal.abort();
});
await test('real_surface_hits_store_fixture_outside_clicked_wall_face_and_slabs',async()=>{
 const {createFixtureEditor}=await modules(),{createLibrary}=await import(file('static/twin/editor/library.js')),s=setup();
 const wall={id:'wall',level:'L1',from:[0,0],to:[20,0],thickness:.5},room={id:'room',level:'L1',polygon:[[0,0],[20,0],[20,20],[0,20]]};
 const building={id:'b',position:[0,0],rotation:0,base:0,levels:[{id:'L1',elevation:0,ceiling:9}],rooms:[room],walls:[wall],roof:{sections:[]}};
 s.plan.buildings=[building];s.view.controls.addEventListener=()=>{};s.view.controls.removeEventListener=()=>{};
 s.view.pick=()=>({building:'b',kind:'wall',id:'wall'});
 s.library=createLibrary({...s,kit:{},signal:s.signal.signal});
 const editor=createFixtureEditor({...s,signal:s.signal.signal});
 function look(at,target){s.view.camera.position.set(at[0]*.3048,at[2]*.3048,-at[1]*.3048);s.view.camera.lookAt(target[0]*.3048,target[2]*.3048,-target[1]*.3048);s.view.camera.updateMatrixWorld(true);}
 for(const [side,y] of [['left',10],['right',-10]]){
  look([10,y,5],[10,0,5]);assert.equal(s.library.surfaceAt(evt(720,450)).side,side);
  editor.add('light.a','point');editor.pointerDown(evt(720,450));await editor.pointerUp(evt(720,450));
  assert.ok(Math.abs(s.sent.at(-1).fixture.at[1]-(side==='left'?1:-1)*(.25+1/12))<1e-6);
 }
 editor.move('light.a',fixture);editor.pointerDown(evt(720,450));await editor.pointerUp(evt(720,450));
 assert.ok(Math.abs(s.sent.at(-1).change.at[1]+.25+1/12)<1e-6);
 s.view.pick=()=>({building:'b',kind:'room',id:'room'});
 for(const [camera,target,z] of [[[10,10,6],[10,10,0],1/12],[[10,10,3],[10,10,9],9-1/12]]){
  look(camera,target);editor.add('light.a','spot');editor.pointerDown(evt(720,450));await editor.pointerUp(evt(720,450));
  const f=s.sent.at(-1).fixture;assert.ok(Math.abs(f.at[2]-z)<1e-6);
  if(z>1){assert.deepEqual(f.aim.slice(0,2),f.at.slice(0,2));assert.equal(f.aim[2],0);}
 }
 s.signal.abort();
});
await test('stair_draft_and_abort_release_fixture_card_ownership',async()=>{
 const {createFixtureEditor}=await modules(),{createDraw}=await import(file('static/twin/editor/draw.js')),{createCards}=await import(file('static/twin/editor/cards.js')),s=setup();
 const building={id:'b',levels:[{id:'L1',elevation:0,ceiling:9},{id:'L2',elevation:9,ceiling:9}],walls:[],rooms:[]};s.plan.buildings=[building];
 const cards=createCards({getPlan:s.getPlan,getLabel:()=>'',getKit:()=>({}),canEdit:s.canEdit,op:s.op,select(){},edit(){},ask(){}});
 s.tools.floor=()=>({building,level:building.levels[0],key:'b:L1'});s.tools.select=next=>cards.draw(next);
 const editor=createFixtureEditor({...s,signal:s.signal.signal}),draw=createDraw({...s,gesture:f=>f(),signal:s.signal.signal,panel:{message:assert.fail}});
 const host=document.getElementById('piece-card'),device={device_id:'d',entity_id:'light.a',name:'Lamp'};
 editor.showDevice(device);await click(document.getElementById('rail-add-stair'));
 assert.equal(host.dataset.fixtureCard,undefined);s.plan.light_fixtures_meta={'light.a':{output_lm:1000}};editor.refresh();assert.ok(textOf(host).includes('Add stair'));
 draw.cancel();cards.draw(null);editor.refresh();assert.equal(host.hidden,true);
 editor.showDevice(device);s.signal.abort();assert.equal(host.dataset.fixtureCard,undefined);cards.draw(null);assert.equal(host.hidden,true);
});


await test('escape_cancels_only_current_aim_drag_then_ends_idle_aim',async()=>{
 const {createFixtureEditor}=await modules(),s=setup(),e=createFixtureEditor({...s,signal:s.signal.signal});
 e.aim('light.a',fixture);e.pointerDown(evt(10));e.pointerMove(evt(20));await fire(document,'keydown',{key:'Escape'});
 assert.equal(e.active(),true);assert.equal(s.view.controls.enabled,true);assert.equal(s.sent.length,0);
 assert.equal(e.pointerUp(evt(20)),false);e.pointerDown(evt(10));await e.pointerUp(evt(30));assert.equal(s.sent.length,1);
 await fire(document,'keydown',{key:'Escape'});assert.equal(e.active(),false);s.signal.abort();
});
await test('fixture_markers_follow_floor_visibility_and_leave_front_piece_presses',async()=>{
 const {createFixtureEditor}=await modules(),s=setup();s.plan.buildings=[{id:'b',levels:[{id:'up',elevation:0}]}];
 Object.assign(s.plan.light_fixtures['light.a'][0],{ref:'floor',building:'b',level:'up'});s.view.groups={levels:{'b:up':{visible:true}}};
 const target=new THREE.Vector3(10*.3048,6*.3048,-10*.3048);s.view.camera.position.copy(target).add(new THREE.Vector3(0,2,5));s.view.camera.lookAt(target);s.view.camera.updateMatrixWorld(true);
 const editor=createFixtureEditor({...s,signal:s.signal.signal});editor.refresh();
 const mesh=s.view.scene.getObjectByName('editor-light-fixtures').children[0];assert.equal(mesh.visible,true);assert.equal(mesh.material.depthTest,true);
 s.view.groups.levels['b:up'].visible=false;editor.draw();assert.equal(mesh.visible,false);assert.equal(editor.pointerDown(evt(720,450)),false);
 s.view.groups.levels['b:up'].visible=true;editor.draw();assert.equal(mesh.visible,true);
 const front=new THREE.Mesh(new THREE.BoxGeometry(.5,.5,.5),new THREE.MeshBasicMaterial());front.position.copy(s.view.camera.position).lerp(target,.5);front.updateMatrixWorld(true);
 const ray=new THREE.Raycaster();ray.setFromCamera(new THREE.Vector2(0,0),s.view.camera);const hit=ray.intersectObject(front)[0];assert.ok(hit);
 s.view.pick=()=>({pieceId:'wall',point:hit.point.toArray()});assert.equal(editor.pointerDown(evt(720,450)),false);
 s.view.pick=()=>null;assert.equal(editor.pointerDown(evt(720,450)),true);await editor.pointerUp(evt(720,450),true);s.signal.abort();front.geometry.dispose();front.material.dispose();
});
await test('read_only_scene_press_passes_through_real_scene_tools_to_fixture_card',async()=>{
 const {createSceneTools}=await import(file('static/twin/editor/scene_tools.js')),{createDevicePlacement}=await import(file('static/twin/editor/device_placement.js'));
 for(const reason of ['non-parent','history preview']){
  const s=setup();s.lock();s.view.state={view:'ext'};s.view.controls.addEventListener=()=>{};s.view.controls.removeEventListener=()=>{};
  const target=new THREE.Vector3(10*.3048,6*.3048,-10*.3048);s.view.camera.position.copy(target).add(new THREE.Vector3(0,2,5));s.view.camera.lookAt(target);s.view.camera.updateMatrixWorld(true);
  const tools=createSceneTools({...s,getModel:s.getPlan,getKit:()=>({}),getSheets:()=>({}),signal:s.signal.signal,panel:{clearSelection(){}},api:{request:async()=>({available:false}),report:assert.fail}});
  const placement=createDevicePlacement({...s,tools,signal:s.signal.signal});placement.refresh();
  tools.delegate({pointerBrowse:placement.pointerBrowse,pointerDown:assert.fail,pointerMove:placement.pointerMove,pointerUp:placement.pointerUp});
  await fire(s.view.renderer3.domElement,'pointerdown',evt(720,450));await fire(s.view.renderer3.domElement,'pointerup',evt(720,450));
  const host=document.getElementById('piece-card');assert.equal(host.hidden,false,reason);assert.ok(host.querySelector(`[data-fixture-id="${fixture.id}"]`).open,reason);
  assert.ok(host.querySelectorAll('input,select').every(n=>n.disabled));assert.ok(host.querySelectorAll('button').filter(n=>textOf(n)!=='Close').every(n=>n.disabled));assert.deepEqual(s.sent,[]);s.signal.abort();
 }
});


await test('placed_camera_reaim_uses_current_wall_marker_and_legacy_rotated_facing',async()=>{
 const {createDevicePlacement}=await import(file('static/twin/editor/device_placement.js')),s=setup();
 const b={id:'b',position:[20,30],rotation:90,base:2,levels:[{id:'L1',elevation:0,ceiling:9}],rooms:[],anchors:[],
  walls:[{id:'w1',from:[0,0],to:[20,0],level:'L1',thickness:.5},{id:'w2',from:[0,10],to:[20,10],level:'L1',thickness:.5}],
  devices:[{device:'cam',host:{wall:'w1',side:'left',at:5,z:6},offset:0,facing_deg:30}]};s.plan.buildings=[b];
 const device={device_id:'cam',entity_id:'camera.a',kind:'camera',name:'Camera',entities:['camera.a']};
 s.tools.haLink={state:()=>({devices:[device]}),setPlacement(){}};
 const placement=createDevicePlacement({...s,signal:s.signal.signal}),host=document.createElement('div');placement.drawFixtures(host,device);
 await click(byText(host,'Fixtures and camera view'));const card=document.getElementById('piece-card');await click(byText(card,'Aim camera'));
 let preview=s.view.scene.getObjectByName('editor-light-fixtures').children.find(c=>c.children.length),target=preview.children.find(c=>c.userData.aimHandle).position;
 const initial=[19.75,35,8],angle=120*Math.PI/180;
 assert.ok(Math.abs(target.x/.3048-(initial[0]+20*Math.cos(angle)))<1e-6);assert.ok(Math.abs(-target.z/.3048-(initial[1]+20*Math.sin(angle)))<1e-6);
 placement.pointerDown(evt(10));await placement.pointerUp(evt(30));s.plan.camera_views={'camera.a':s.sent.at(-1).view};
 const saved=structuredClone(s.plan.camera_views['camera.a']);b.devices[0].host={wall:'w2',side:'left',at:10,z:6};
 // The old card button must re-read the placement even before the next poll redraw.
 await click(byText(card,'Aim camera'));
 preview=s.view.scene.getObjectByName('editor-light-fixtures').children.find(c=>c.children.length);
 const positions=preview.children[0].children[0].geometry.attributes.position,origin=new THREE.Vector3(9.75*.3048,8*.3048,-40*.3048);
 assert.ok(Array.from({length:positions.count},(_,i)=>new THREE.Vector3().fromBufferAttribute(positions,i)).some(p=>p.distanceTo(origin)<1e-6));
 assert.deepEqual(s.plan.camera_views['camera.a'],saved);s.signal.abort();
});

await test('model_slot_assigns_swaps_and_clears_lamp_models',async()=>{
 const {fixtureCard}=await modules(),s=setup();
 const prevManifest=window.twinManifest,prevChoice=window.promptChoice,prevFetch=globalThis.fetch;
 const imports=[
  {id:'import-pendant',kind:'lamp',name:'Brass Pendant',thumbnail:'thumb.png'},
  {id:'import-door',kind:'door',name:'Oak Door',thumbnail:'door.png'},
 ];
 window.twinManifest={
  builtin_sconce:{kind:'lamp',name:'Wall Sconce'},
  builtin_chair:{kind:'model',name:'Chair'},
 };
 globalThis.fetch=async url=>{
  if(String(url).includes('/imports'))return new Response(JSON.stringify(imports),{status:200});
  return new Response('[]',{status:200});
 };
 let selected=null;const listeners=new Set();
 const slotLib={selected:()=>selected,onSelect:fn=>{listeners.add(fn);return()=>listeners.delete(fn);},reveal:async()=>{}};
 const select=entry=>{selected=entry;for(const fn of listeners)fn(entry);};
 try{
  const building={id:'b',position:[0,0],rotation:0,base:0,levels:[{id:'L1',elevation:0,ceiling:9}],rooms:[],walls:[]};
  s.plan.buildings=[building];
  const pointWall={id:'fixture:00000000-0000-4000-8000-000000000010',shape:'point',ref:'floor',building:'b',level:'L1',at:[5,5,4]};
  const pointCeil={id:'fixture:00000000-0000-4000-8000-000000000011',shape:'point',ref:'floor',building:'b',level:'L1',at:[5,5,9-1/12]};
  const spotRot={id:'fixture:00000000-0000-4000-8000-000000000012',shape:'spot',ref:'ground',at:[10,10,6],aim:[10,10,0],cone_deg:90,softness:.3,rotation_deg:45};
  const modelRow={id:'fixture:00000000-0000-4000-8000-000000000013',shape:'model',ref:'floor',building:'b',level:'L1',at:[10,0.25,5],
   model:'builtin_sconce',mount_normal:[0,1,0],rotation_deg:30,offset_ft:.5,
   model_frame:{anchors:[{id:'m1',kind:'mount',at:[0,0,0],dir:[0,0,-1]},{id:'l1',kind:'light',at:[0,.2,.1],dir:[0,-1,0]}]}};
  const lineRow={id:'fixture:00000000-0000-4000-8000-000000000014',shape:'line',ref:'absolute',path:[[0,0,1],[10,0,1]],facing:'down'};
  s.plan.light_fixtures['light.a']=[pointWall,pointCeil,spotRot,modelRow,lineRow];
  const node=fixtureCard({entity_id:'light.a',getPlan:s.getPlan,canEdit:s.canEdit,op:s.op,library:slotLib});
  document.body.append(node);
  await new Promise(r=>setTimeout(r,20));
  const rowOf=id=>node.querySelector(`[data-fixture-id="${id}"]`);
  assert.equal(rowOf(lineRow.id).querySelector('[data-library-slot="Model"]'),null);
  const pSlot=rowOf(pointWall.id).querySelector('[data-library-slot="Model"]');
  assert.ok(pSlot);
  assert.equal(pSlot.querySelector('[data-slot-name]').textContent,'None');
  assert.equal(pSlot.querySelector('[data-slot-clear]'),null);
  select({id:'import-door',kind:'door',name:'Oak Door'});
  assert.equal(pSlot.querySelector('[data-slot-use]').disabled,true);
  select({id:'builtin_sconce',kind:'lamp',name:'Wall Sconce'});
  assert.equal(pSlot.querySelector('[data-slot-use]').disabled,false);
  await click(pSlot.querySelector('[data-slot-use]'));
  assert.deepEqual(s.sent.at(-1),{op:'update_light_fixture',entity_id:'light.a',id:pointWall.id,
   change:{shape:'model',model:'builtin_sconce',mount_normal:[0,0,1],rotation_deg:0}});
  assert.ok(textOf(rowOf(pointWall.id)).includes('Use Move to set the mounting surface.'));
  let choices=[];
  window.promptChoice=async(_t,_m,opts)=>{choices=opts;return 'import-pendant';};
  await click(rowOf(pointCeil.id).querySelector('[data-slot-choose]'));
  assert.deepEqual(choices.map(c=>c.value).sort(),['builtin_sconce','import-pendant']);
  assert.deepEqual(s.sent.at(-1),{op:'update_light_fixture',entity_id:'light.a',id:pointCeil.id,
   change:{shape:'model',model:'import-pendant',mount_normal:[0,0,-1],rotation_deg:0}});
  await click(rowOf(spotRot.id).querySelector('[data-library-slot="Model"] [data-slot-use]'));
  assert.deepEqual(s.sent.at(-1),{op:'update_light_fixture',entity_id:'light.a',id:spotRot.id,
   change:{shape:'model',model:'builtin_sconce',mount_normal:[0,0,1],rotation_deg:45}});
  const mNode=rowOf(modelRow.id);
  assert.equal(textOf(mNode.querySelector('summary')),`Model · Wall Sconce · 1 point light · ${modelRow.id.slice(-8)}`);
  assert.ok(textOf(mNode).includes('Wall Sconce'));
  assert.ok(textOf(mNode).includes('1 point light'));
  const rot=mNode.querySelector('[aria-label="Rotation (degrees)"]');
  rot.value='90';await fire(rot,'change');
  assert.deepEqual(s.sent.at(-1),{op:'update_light_fixture',entity_id:'light.a',id:modelRow.id,change:{rotation_deg:90}});
  const size=mNode.querySelector('[aria-label="Scale"]');
  assert.equal(Number(size.value),1);assert.equal(Number(size.min),.05);assert.equal(Number(size.max),20);
  size.value='2.5';await fire(size,'change');
  assert.deepEqual(s.sent.at(-1),{op:'update_light_fixture',entity_id:'light.a',id:modelRow.id,change:{scale:2.5}});
  const sent=s.sent.length;size.value='30';await fire(size,'change');
  assert.equal(s.sent.length,sent);
  const off=mNode.querySelector('[aria-label="Offset (ft)"]');
  off.value='1.5';await fire(off,'change');
  assert.deepEqual(s.sent.at(-1),{op:'update_light_fixture',entity_id:'light.a',id:modelRow.id,change:{offset_ft:1.5}});
  select({id:'import-pendant',kind:'lamp',name:'Brass Pendant'});
  await click(mNode.querySelector('[data-library-slot="Model"] [data-slot-use]'));
  assert.deepEqual(s.sent.at(-1),{op:'update_light_fixture',entity_id:'light.a',id:modelRow.id,change:{model:'import-pendant'}});
  const clearBtn=mNode.querySelector('[data-library-slot="Model"] [data-slot-clear]');
  assert.equal(textOf(clearBtn),'No model');
  await click(clearBtn);
  assert.deepEqual(s.sent.at(-1),{op:'update_light_fixture',entity_id:'light.a',id:modelRow.id,change:{shape:'point'}});
 }finally{
  window.twinManifest=prevManifest;window.promptChoice=prevChoice;globalThis.fetch=prevFetch;
 }
});

await test('add_lamp_model_places_on_surface_without_standoff_and_ends_mode',async()=>{
 const {createFixtureEditor}=await modules(),{createLibrary}=await import(file('static/twin/editor/library.js')),s=setup();
 const prevManifest=window.twinManifest,prevChoice=window.promptChoice,prevFetch=globalThis.fetch;
 window.twinManifest={builtin_sconce:{kind:'lamp',name:'Wall Sconce'}};
 globalThis.fetch=async()=>new Response('[]',{status:200});
 window.promptChoice=async()=>'builtin_sconce';
 try{
  const wall={id:'wall',level:'L1',from:[0,0],to:[20,0],thickness:.5},room={id:'room',level:'L1',polygon:[[0,0],[20,0],[20,20],[0,20]]};
  const building={id:'b',position:[0,0],rotation:0,base:0,levels:[{id:'L1',elevation:0,ceiling:9}],rooms:[room],walls:[wall],roof:{sections:[]}};
  s.plan.buildings=[building];s.view.controls.addEventListener=()=>{};s.view.controls.removeEventListener=()=>{};
  s.view.pick=()=>({building:'b',kind:'wall',id:'wall'});
  s.library=createLibrary({...s,kit:{},signal:s.signal.signal});
  const editor=createFixtureEditor({...s,signal:s.signal.signal,report:e=>s.errors.push(e)});
  const look=(at,target)=>{s.view.camera.position.set(at[0]*.3048,at[2]*.3048,-at[1]*.3048);s.view.camera.lookAt(target[0]*.3048,target[2]*.3048,-target[1]*.3048);s.view.camera.updateMatrixWorld(true);};
  const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
  // Left wall face: on-surface y = +0.25 (no 1-inch stand-off), normal = [0,1,0].
  look([10,10,5],[10,0,5]);
  await editor.addLampModel('light.a');
  assert.equal(editor.active(),true);
  assert.equal(document.getElementById('device-note').textContent,'Click a wall, ceiling or the ground to mount the lamp. Escape cancels.');
  assert.equal(editor.pointerDown(evt(720,450)),true);await editor.pointerUp(evt(720,450));
  assert.equal(editor.active(),false,'one click ends lamp placement mode');
  let added=s.sent.at(-1);
  assert.equal(added.op,'add_light_fixture');assert.equal(added.fixture.shape,'model');assert.equal(added.fixture.model,'builtin_sconce');
  assert.equal(added.fixture.ref,'floor');assert.equal(added.fixture.building,'b');assert.equal(added.fixture.level,'L1');
  assert.equal(added.fixture.rotation_deg,0);
  close(added.fixture.at[1],.25);
  added.fixture.mount_normal.forEach((v,i)=>close(v,[0,1,0][i]));
  // Right wall face: on-surface y = -0.25, normal = [0,-1,0].
  look([10,-10,5],[10,0,5]);
  await editor.addLampModel('light.a');
  editor.pointerDown(evt(720,450));await editor.pointerUp(evt(720,450));
  added=s.sent.at(-1).fixture;
  close(added.at[1],-.25);
  added.mount_normal.forEach((v,i)=>close(v,[0,-1,0][i]));
  // Ceiling hit: on-surface z = 9 (no 1-inch stand-off), normal = [0,0,-1].
  s.view.pick=()=>({building:'b',kind:'room',id:'room'});
  look([10,10,3],[10,10,9]);
  await editor.addLampModel('light.a');
  editor.pointerDown(evt(720,450));await editor.pointerUp(evt(720,450));
  added=s.sent.at(-1).fixture;
  close(added.at[2],9);
  assert.deepEqual(added.mount_normal,[0,0,-1]);
  // Ground hit: normal = [0,0,1], ref = ground.
  s.view.pick=()=>null;
  look([30,30,10],[30,35,0]);
  await editor.addLampModel('light.a');
  editor.pointerDown(evt(720,450));await editor.pointerUp(evt(720,450));
  added=s.sent.at(-1).fixture;
  assert.equal(added.ref,'ground');assert.equal(added.building,undefined);assert.equal(added.level,undefined);
  close(added.at[2],0);assert.deepEqual(added.mount_normal,[0,0,1]);
  s.signal.abort();assert.deepEqual(s.errors,[]);
 }finally{
  window.twinManifest=prevManifest;window.promptChoice=prevChoice;globalThis.fetch=prevFetch;
 }
});

await test('move_model_fixture_updates_at_and_mount_normal',async()=>{
 const {createFixtureEditor}=await modules(),{createLibrary}=await import(file('static/twin/editor/library.js')),s=setup();
 const wall={id:'wall',level:'L1',from:[0,0],to:[20,0],thickness:.5},room={id:'room',level:'L1',polygon:[[0,0],[20,0],[20,20],[0,20]]};
 const building={id:'b',position:[0,0],rotation:0,base:0,levels:[{id:'L1',elevation:0,ceiling:9}],rooms:[room],walls:[wall],roof:{sections:[]}};
 s.plan.buildings=[building];s.view.controls.addEventListener=()=>{};s.view.controls.removeEventListener=()=>{};
 s.library=createLibrary({...s,kit:{},signal:s.signal.signal});
 const modelFixture={id:'fixture:00000000-0000-4000-8000-000000000020',shape:'model',model:'builtin_sconce',ref:'floor',building:'b',level:'L1',at:[10,.25,5],mount_normal:[0,1,0],rotation_deg:0};
 s.plan.light_fixtures['light.a']=[modelFixture];
 const editor=createFixtureEditor({...s,signal:s.signal.signal,report:e=>s.errors.push(e)});
 const look=(at,target)=>{s.view.camera.position.set(at[0]*.3048,at[2]*.3048,-at[1]*.3048);s.view.camera.lookAt(target[0]*.3048,target[2]*.3048,-target[1]*.3048);s.view.camera.updateMatrixWorld(true);};
 const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
 s.view.pick=()=>({building:'b',kind:'room',id:'room'});
 look([10,10,3],[10,10,9]);
 editor.move('light.a',modelFixture);
 editor.pointerDown(evt(720,450));await editor.pointerUp(evt(720,450));
 assert.equal(s.sent.at(-1).op,'update_light_fixture');
 close(s.sent.at(-1).change.at[2],9);
 assert.deepEqual(s.sent.at(-1).change.mount_normal,[0,0,-1]);
 assert.equal(editor.active(),false);
 s.view.pick=()=>null;
 look([30,30,10],[30,35,0]);
 editor.move('light.a',modelFixture);
 editor.pointerDown(evt(720,450));await editor.pointerUp(evt(720,450));
 assert.equal(s.sent.at(-1).change.ref,'ground');
 assert.deepEqual(s.sent.at(-1).change.mount_normal,[0,0,1]);
 s.signal.abort();assert.deepEqual(s.errors,[]);
});

await test('duplicate_model_fixture_strips_model_frame_and_no_light_points_hint',async()=>{
 const {fixtureCard}=await modules(),s=setup();
 const prevManifest=window.twinManifest,prevFetch=globalThis.fetch;
 window.twinManifest={sconce_empty:{kind:'lamp',name:'Empty Sconce'},sconce_lit:{kind:'lamp',name:'Lit Sconce'}};
 globalThis.fetch=async()=>new Response('[]',{status:200});
 try{
  const noLights={id:'fixture:00000000-0000-4000-8000-000000000030',shape:'model',ref:'ground',at:[10,10,4],
   model:'sconce_empty',mount_normal:[0,1,0],rotation_deg:15,
   model_frame:{anchors:[{id:'m',kind:'mount',at:[0,0,0],dir:[0,0,-1]}],glow:[]}};
  const withLights={id:'fixture:00000000-0000-4000-8000-000000000031',shape:'model',ref:'ground',at:[15,10,4],
   model:'sconce_lit',mount_normal:[0,1,0],rotation_deg:0,
   model_frame:{anchors:[{id:'l1',kind:'light',at:[0,.2,0],dir:[0,-1,0]},{id:'l2',kind:'light',at:[0,.4,0],dir:[0,-1,0]}],glow:[]}};
  s.plan.light_fixtures['light.a']=[noLights,withLights];
  const node=fixtureCard({entity_id:'light.a',getPlan:s.getPlan,canEdit:s.canEdit,op:s.op});
  document.body.append(node);
  const emptyRow=node.querySelector(`[data-fixture-id="${noLights.id}"]`);
  const litRow=node.querySelector(`[data-fixture-id="${withLights.id}"]`);
  assert.ok(textOf(emptyRow).includes('This lamp has no light points yet. It lights from its mount.'));
  const link=emptyRow.querySelector('a');
  assert.ok(link);assert.equal(link.href,'/house/library?model=sconce_empty');
  assert.ok(!textOf(litRow).includes('This lamp has no light points yet.'));
  assert.ok(textOf(litRow).includes('2 point lights'));
  await click(byText(emptyRow,'Duplicate'));
  const dup=s.sent.at(-1);
  assert.equal(dup.op,'add_light_fixture');
  assert.equal(dup.fixture.shape,'model');assert.equal(dup.fixture.model,'sconce_empty');
  assert.equal('id' in dup.fixture,false);assert.equal('model_frame' in dup.fixture,false);
  assert.deepEqual(dup.fixture.mount_normal,[0,1,0]);
 }finally{
  window.twinManifest=prevManifest;globalThis.fetch=prevFetch;
 }
});

await test('single_model_placement_while_save_is_pending',async()=>{
 const {createFixtureEditor}=await modules(),s=setup();
 const prevManifest=window.twinManifest,prevChoice=window.promptChoice,prevFetch=globalThis.fetch;
 window.twinManifest={builtin_sconce:{kind:'lamp',name:'Wall Sconce'}};
 globalThis.fetch=async()=>new Response('[]',{status:200});
 window.promptChoice=async()=>'builtin_sconce';
 try{
  let resolveOp;
  const op=o=>{s.sent.push(o);return new Promise(r=>{resolveOp=r;});};
  const editor=createFixtureEditor({...s,op,signal:s.signal.signal,report:e=>s.errors.push(e)});
  await editor.addLampModel('light.a');
  assert.equal(editor.active(),true);
  assert.equal(editor.pointerDown(evt(20,20)),true);
  const first=editor.pointerUp(evt(20,20));
  assert.equal(s.sent.length,1);
  assert.equal(s.sent[0].op,'add_light_fixture');
  assert.equal(s.sent[0].fixture.shape,'model');
  // Second click before the first save resolves must not send another add_light_fixture.
  editor.pointerDown(evt(30,30));
  const second=editor.pointerUp(evt(30,30));
  assert.equal(s.sent.length,1,'only one add_light_fixture sent while save is pending');
  assert.equal(second,false);
  assert.equal(s.view.controls.enabled,true);
  resolveOp();
  await first;
  assert.equal(editor.active(),false,'mode ended after save resolved');
  assert.equal(s.sent.length,1);
  assert.deepEqual(s.errors,[]);
  s.signal.abort();
 }finally{
  window.twinManifest=prevManifest;window.promptChoice=prevChoice;globalThis.fetch=prevFetch;
 }
});

await test('single_model_placement_failed_save_restores_mode_for_retry',async()=>{
 const {createFixtureEditor}=await modules(),s=setup();
 const prevManifest=window.twinManifest,prevChoice=window.promptChoice,prevFetch=globalThis.fetch;
 window.twinManifest={builtin_sconce:{kind:'lamp',name:'Wall Sconce'}};
 globalThis.fetch=async()=>new Response('[]',{status:200});
 window.promptChoice=async()=>'builtin_sconce';
 try{
  let pending;
  const op=o=>{s.sent.push(o);return new Promise((resolve,reject)=>{pending={resolve,reject};});};
  const editor=createFixtureEditor({...s,op,signal:s.signal.signal,report:e=>s.errors.push(e)});
  await editor.addLampModel('light.a');
  assert.equal(editor.pointerDown(evt(20,20)),true);
  const first=editor.pointerUp(evt(20,20));
  assert.equal(s.sent.length,1);
  // While failing save is still pending, extra clicks do nothing.
  editor.pointerDown(evt(25,25));
  const second=editor.pointerUp(evt(25,25));
  assert.equal(s.sent.length,1);
  assert.equal(second,false);
  pending.reject(new Error('save failed'));
  await first;
  assert.equal(s.errors.length,1);
  assert.match(s.errors[0].message,/save failed/);
  assert.equal(editor.active(),true,'failed save restores lamp placement mode for retry');
  // Retry click now succeeds and ends placement mode.
  assert.equal(editor.pointerDown(evt(35,35)),true);
  const retry=editor.pointerUp(evt(35,35));
  assert.equal(s.sent.length,2);
  assert.equal(s.sent[1].op,'add_light_fixture');
  assert.equal(s.sent[1].fixture.model,'builtin_sconce');
  assert.deepEqual(s.sent[1].fixture.at,[35,35,0]);
  pending.resolve();
  await retry;
  assert.equal(editor.active(),false,'successful retry ends placement mode');
  // Cancelling while a failing save is in flight must not resurrect placement mode.
  await editor.addLampModel('light.a');
  assert.equal(editor.pointerDown(evt(40,40)),true);
  const cancelled=editor.pointerUp(evt(40,40));
  editor.cancel();
  assert.equal(editor.active(),false);
  pending.reject(new Error('cancelled save failed'));
  await cancelled;
  assert.equal(editor.active(),false);
  assert.equal(s.errors.length,2);
  s.signal.abort();
 }finally{
  window.twinManifest=prevManifest;window.promptChoice=prevChoice;globalThis.fetch=prevFetch;
 }
});

console.log('GABLE_FIXTURES '+JSON.stringify(gableFixtures));
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print('\n'.join(line for line in output.splitlines() if not line.startswith('GABLE_FIXTURES ')))
    if code == 0:
        sys.path.insert(0, str(ROOT))
        from services.twin_fixtures import validate

        fixtures = json.loads(next(line.removeprefix('GABLE_FIXTURES ') for line in output.splitlines()
                                   if line.startswith('GABLE_FIXTURES ')))
        assert len(fixtures) == 16
        for fixture in fixtures:
            validate({**fixture, 'id': 'fixture:' + str(uuid4())})
        print('16 gable-window editor fixtures accepted by server validate')
    sys.exit(code if code is not None else 1)
