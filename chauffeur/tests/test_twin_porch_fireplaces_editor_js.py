"""Mounted fireplace card, controls, handles and Scene integration."""
import json
import sys
from pathlib import Path
from twin_editor_dom import run_node
from test_twin_porch_posts_editor_js import DRIVER as POSTS_DRIVER
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DRIVER = POSTS_DRIVER.split('// ---------------------------------------------------------------------------\n// 1.')[0] + r"""
const {fireplaceHandleChange}=await import(file('static/twin/porch_fireplaces.js'));
const {roomSide}=await import(file('static/twin/porch_stairs.js'));
const {porchSidesLine}=await import(file('static/twin/editor/library.js'));
await test('gizmo off-side refusals name the selected porch piece',async()=>{
 const {transformOperation}=await import(file('static/twin/editor/transform_caps.js'));
 for(const [kind,collection,prefix,message] of [
  ['porch_door','doors','pdoor','Keep the door on a clear open porch side.'],
  ['porch_stair','stairs','pstair','Keep the stairs on a clear open porch side.'],
  ['porch_fireplace','fireplaces','pfire','Keep the fireplace on an open porch side.']
 ]){
  const p=makePatioPlan(),b=p.buildings[0],id=`${prefix}:patio:0`;
  b.porches[0][collection]=[{id,at:[8,0]}];
  const before=structuredClone(p),ref={kind,id,building:b.id};
  assert.throws(()=>transformOperation(p,ref,{move:[0,-3,0]}),{message});
  assert.deepEqual(p,before,'a refused gizmo move leaves the plan alone');
 }
});
await test('fireplace Width maximum follows a gizmo move to another side',async()=>{
 const {transformOperation}=await import(file('static/twin/editor/transform_caps.js'));
 const p=makePatioPlan(),b=p.buildings[0],id='pfire:patio:0';b.porches[0].fireplaces=[{id,at:[8,0]}];
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:id,buildingId:b.id});
  const width=()=>document.getElementById('piece-card').querySelector('[aria-label="Width (ft)"]');
  assert.equal(Number(width().max),12);
  for(const [move,max] of [[[8,4,0],8],[[-8,-4,0],12]]){
   const operation=transformOperation(h.getPlan(),{kind:'porch_fireplace',id,building:b.id},{move});
   const result=applyLocal(h.getPlan(),operation);assert.ok(result);
   h.setPlanOnly(result.plan);await h.view.settle(h.getPlan());h.tools.refresh();
   assert.equal(Number(width().max),max);
  }
 }finally{h.dispose();}
});
await test('shed check patches replace owned checks and retain gable-only and unrelated checks',async()=>{
 const {installOpeningPatch}=await import(file('static/twin/opening_patch.js'));
 const map=()=>new Map(),pieces=Object.assign(map(),{touch(){}});
 const old={flattened:false},fresh={flattened:true};
 const model={materials:map(),pieces,pieceBounds:map(),pickObjects:map(),
  fireplaceShedChecks:new Map([['b:edited',old],['b:removed',old],['b:gable',old],['b:other',old]])};
 const patch={materials:map(),pieceBounds:map(),pickObjects:map(),
  fireplaceShedChecks:new Map([['b:edited',fresh],['b:gable',fresh],['b:other',fresh],['b:outside',fresh]])};
 installOpeningPatch(model,patch,new Set(['b:edited','b:removed','b:gable']),{gableOnly:new Set(['b:gable'])});
 assert.deepEqual([...model.fireplaceShedChecks],[['b:gable',old],['b:other',old],['b:edited',fresh]]);
 installOpeningPatch(model,{...patch,fireplaceShedChecks:map()},new Set(['b:edited']));
 assert.ok(!model.fireplaceShedChecks.has('b:edited'),'a cleared warning is removed');
});
await test('side add, fireplace controls, materials, Scene and delete',async()=>{
 const p=makePatioPlan(),b=p.buildings[0],h=await mountRealEditor(p);
 try{
  h.tools.select({kind:'porch_side',pieceId:'patio',buildingId:b.id,edge:0});
  const card=document.getElementById('piece-card');
  const add=[...card.querySelectorAll('button')].find(b=>b.textContent==='Add fireplace');assert.ok(add);
  fire(add,'click');await flush();assert.equal(h.ops[0].op,'add_porch_fireplace');assert.equal(h.ops[0].edge,0);
  const id=h.tools.selected().pieceId;assert.equal(h.tools.selected().kind,'porch_fireplace');
  const band=card.querySelector('[aria-label="Stone band (in)"]');assert.ok(band);band.value='4';const beforeBand=h.ops.length;
  fire(band,'change');fire(band,'keydown',{key:'Enter',preventDefault(){}});await flush();assert.equal(h.ops.length,beforeBand+1);assert.equal(h.ops.at(-1).band_in,4);
  for(const [label,value,key,expected] of [['Width (ft)',8,'width_ft',8],['Depth (ft)',3,'depth_ft',3],['Placement','bump_out','placement','bump_out'],['Surround height (ft)',5,'surround_ft',5]]){
   const input=card.querySelector(`[aria-label="${label}"]`);assert.ok(input,label);input.value=String(value);fire(input,'change');await flush();
   assert.equal(h.ops.at(-1).op,'update_porch_fireplace');assert.equal(h.ops.at(-1).fireplace,id);assert.equal(h.ops.at(-1)[key],expected);
  }
  for(const [label,key] of [['Mantel','mantel'],['Hearth','hearth']]){
   const input=card.querySelector(`[aria-label="${label}"]`);input.checked=true;fire(input,'change');await flush();assert.deepEqual(h.ops.at(-1)[key],{});
  }
  const style=card.querySelector('[aria-label="Mantel style"]');assert.ok(style);style.value='full';const beforeStyle=h.ops.length;
  fire(style,'change');fire(style,'keydown',{key:'Enter',preventDefault(){}});await flush();assert.equal(h.ops.length,beforeStyle+1);assert.deepEqual(h.ops.at(-1).mantel,{style:'full'});

  for(const label of ['Firebox width (in)','Firebox height (in)','Mantel height (in)','Mantel depth (in)','Mantel thickness (in)','Hearth depth (in)','Hearth raise (in)'])assert.ok(card.querySelector(`[aria-label="${label}"]`),label);
  for(const [label,value,key,field] of [['Firebox width (in)',40,'firebox','width_in'],['Firebox height (in)',32,'firebox','height_in'],['Mantel height (in)',60,'mantel','height_in'],['Mantel depth (in)',10,'mantel','depth_in'],['Mantel thickness (in)',6,'mantel','thick_in'],['Hearth depth (in)',24,'hearth','depth_in'],['Hearth raise (in)',4,'hearth','raise_in']]){
   const input=card.querySelector(`[aria-label="${label}"]`);input.value=String(value);fire(input,'change');await flush();assert.equal(h.ops.at(-1)[key][field],value);
  }
  const on=card.querySelector('[aria-label="Fire on"]');assert.ok(on);on.checked=true;fire(on,'change');await flush();assert.equal(h.ops.at(-1).fire.on,true);
  for(const label of ['Surround','Upper','Outside','Mantel','Hearth'])assert.ok(card.querySelector(`[data-material-slot="${label}"]`));
  const outside=card.querySelector('[data-material-slot="Outside"]');
  assert.ok(!outside.querySelector('[data-slot-name]').textContent.includes('From the porch'),'Outside must not invent a porch parent');
  fire(outside,'chf-library-slot-drag',{detail:{phase:'drop',entry:{id:'porch_brick',kind:'material',name:'Brick'}}});await flush();
  assert.deepEqual(h.ops.at(-1).materials.outside,{id:'porch_brick'});
  assert.deepEqual(h.getPlan().buildings[0].porches[0].fireplaces[0].materials.outside,{id:'porch_brick'});
  fire(card.querySelector('[data-material-slot="Outside"] [data-slot-clear]'),'click');await flush();
  assert.equal(h.ops.at(-1).materials.outside,null);
  assert.ok(card.querySelector('[data-library-slot="Model"]'));assert.ok(card.querySelector('[aria-label="Fire switch"]'));
  fire(card.querySelector('[data-library-slot="Model"]'),'chf-library-slot-drag',{detail:{phase:'drop',entry:{id:'demo-fire',kind:'model',anchors:[{kind:'effect',effect:'fire',at:[0,0,0]}]}}});await flush();assert.equal(h.ops.at(-1).model,'demo-fire');
  fire(card.querySelector('[data-library-slot="Model"] [data-slot-clear]'),'click');await flush();assert.equal(h.ops.at(-1).model,null);
  const linked=card.querySelector('[aria-label="Fire switch"]');linked.value='switch.demo';fire(linked,'change');await flush();assert.equal(h.ops.at(-1).fire.switch,'switch.demo');assert.ok(!card.querySelector('[aria-label="Fire on"]'));
  const clear=card.querySelector('[aria-label="Fire switch"]');clear.value='';fire(clear,'change');await flush();assert.equal(h.ops.at(-1).fire.switch,null);assert.ok(card.querySelector('[aria-label="Fire on"]'));
  const row=sceneRows(h.getPlan()).find(r=>r.id===id);assert.equal(row.name,'Fireplace');assert.equal(row.parent.id,'patio');
  assert.equal(h.tools.handles().filter(h=>h.kind==='porch_fireplace_end').length,2);
  fire([...card.querySelectorAll('button')].find(b=>b.textContent==='Delete'),'click');await flush();assert.equal(h.ops.at(-1).op,'delete_porch_fireplace');assert.equal(h.tools.selected().pieceId,'patio');
 }finally{h.dispose();}
});
await test('card displays exact renderer shed refusals and flattened notes',async()=>{
 const {drawPorchFireplaceShelf}=await import(file('static/twin/editor/porch_fireplace_shelf.js'));
 const {BUMP_OUT_TOO_DEEP_ERROR,bumpOutShedPitch}=await import(file('static/twin/porch_fireplaces.js'));
 const p=makePatioPlan(),b=p.buildings[0],fp={id:'pfire:patio:0',at:[8,0],placement:'bump_out'};b.porches[0].fireplaces=[fp];
 for(const check of [bumpOutShedPitch(1,.3,.8,4,4),bumpOutShedPitch(1,.3,0,4,4)]){
  const host=document.createElement('div'),slots=[];
  drawPorchFireplaceShelf(host,{kind:'porch_fireplace',building:b,porchId:'patio',piece:fp,room:b.rooms[0]},
   {getPlan:()=>p,getKit:()=>({}),canEdit:()=>true,queue:fn=>fn(),op:()=>{},report:()=>{},ownSlot:s=>slots.push(s),view:{fireplaceShedCheck:()=>check}});
  assert.equal(host.querySelector('[data-fireplace-warning]').textContent,check.error?BUMP_OUT_TOO_DEEP_ERROR:'Shed roof flattened to clear the eave.');
  slots.forEach(s=>s.dispose?.());
 }
});
await test('switch hides manual fire, warning and handles',async()=>{
 const p=makePatioPlan(),b=p.buildings[0];b.porches[0].fireplaces=[{at:[8,0],placement:'bump_out',fire:{switch:'switch.demo'}}];
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'pfire:patio:0',buildingId:b.id});const card=document.getElementById('piece-card');
  assert.ok(!card.querySelector('[aria-label="Fire on"]'));assert.ok(card.querySelector('[data-fire-state]'));
 }finally{h.dispose();}
 const side=roomSide(b.rooms[0],0),fp={at:[8,0]};
 assert.deepEqual(fireplaceHandleChange(side,fp,'porch_fireplace_end',100),{width_ft:12});
 assert.deepEqual(fireplaceHandleChange(side,fp,'porch_fireplace_end',-100),{width_ft:3});
 assert.deepEqual(fireplaceHandleChange(side,fp,'porch_fireplace_middle',100),{at:[13,0]});
 assert.ok(porchSidesLine({fireplaces:[fp]}).includes('1 fireplace'));
});
await test('house side has no add fireplace',async()=>{
 const p=makePatioPlan(),b=p.buildings[0];b.walls.push({id:'closed',level:'L1',kind:'solid',from:[0,0],to:[16,0],height:9,thickness:.5,state:'settled'});
 const h=await mountRealEditor(p);try{h.tools.select({kind:'porch_side',pieceId:'patio',buildingId:b.id,edge:0});assert.ok(![...document.getElementById('piece-card').querySelectorAll('button')].some(b=>b.textContent==='Add fireplace'));}finally{h.dispose();}
});
await test('fireplace pointer preview, cancel, typed slide and width commit',async()=>{
 const p=makePatioPlan(),b=p.buildings[0],id='pfire:patio:0';b.porches[0].fireplaces=[{at:[8,0]}];
 const h=await mountRealEditor(p);try{
  h.view.setPlanCamera(`${b.id}:L1`);h.view.setView(`${b.id}:L1`);h.tools.select({pieceId:id,buildingId:b.id});
  const drawn=()=>{const vertices=[];h.view.scene.traverse(o=>{if(!o.isMesh||o.layers.isEnabled(31))return;for(const r of o.userData.snapRanges||[])if(r.pieceId===id)vertices.push(...o.geometry.attributes.position.array.slice(r.start*3,(r.start+r.count)*3));});assert.ok(vertices.length);return vertices;};
  const handles=createHandles({view:h.view,getPlan:h.getPlan,getSelection:()=>({kind:'porch_fireplace',id,building:b.id}),canEdit:()=>true,drag:{},signal:h.abort.signal,
   onCommit:async op=>{h.ops.push(op);h.setPlanOnly(applyLocal(h.getPlan(),op).plan);await h.view.settle(h.getPlan());}});
  const event=at=>{const [clientX,clientY]=h.view.screenOfFloor(at[0],at[1],`${b.id}:L1`,at[2]);return{clientX,clientY};};
  let middle=handles.handles().find(x=>x.kind==='porch_fireplace_middle'),before=drawn();
  assert.ok(handles.begin(event(middle.at),middle));handles.update(event([9,0,middle.at[2]]));assert.notDeepEqual(drawn(),before);
  await handles.finish(true);drawn().forEach((v,i)=>near(v,before[i]));assert.equal(h.ops.length,0);
  middle=handles.handles().find(x=>x.kind==='porch_fireplace_middle');handles.begin(event(middle.at),middle);await handles.commit(2.125);
  assert.equal(h.ops.at(-1).op,'update_porch_fireplace');near(h.ops.at(-1).at[0],10.125);
  const end=handles.handles().find(x=>x.kind==='porch_fireplace_end');handles.begin(event(end.at),end);await handles.commit(3.5);assert.equal(h.ops.at(-1).width_ft,3.5);
 }finally{h.dispose();}
});
await test('model slot reads fire anchors from the catalogue and linked switch state is read-only',async()=>{
 const {drawPorchFireplaceShelf}=await import(file('static/twin/editor/porch_fireplace_shelf.js'));
 const {rememberImport}=await import(file('static/twin/twin_library.js'));
 rememberImport({id:'demo-existing-fire',model:'fire.glb',parts_version:1,parts:[{key:'box'},{key:'back'}]});
 const p=makePatioPlan(),b=p.buildings[0],fp={id:'pfire:patio:0',at:[8,0],model:'demo-existing-fire',fire:{switch:'switch.demo'}};b.porches[0].fireplaces=[fp];
 const previous=globalThis.fetch,slots=[],operations=[],host=document.createElement('div');
 globalThis.fetch=async url=>{
  const data=String(url).endsWith('/models')?{models:[{id:'catalogue-fire',kind:'model',anchors:[{kind:'effect',effect:'fire',at:[0,0,0]}]}]}:String(url).includes('card/states')?{reachable:true,states:{'switch.demo':{state:'on'}}}:[];
  return {ok:true,status:200,json:async()=>data,text:async()=>JSON.stringify(data)};
 };
 try{
  drawPorchFireplaceShelf(host,{kind:'porch_fireplace',building:b,porchId:'patio',piece:fp,room:b.rooms[0]},
   {getPlan:()=>p,getKit:()=>({}),canEdit:()=>true,queue:fn=>fn(),op:op=>operations.push(op),report:e=>{throw e;},ownSlot:s=>slots.push(s)});
  await flush();assert.equal(host.querySelector('[data-fire-state]').textContent,'Switch state: on');assert.ok(!host.querySelector('[aria-label="Fire on"]'));
  const density=host.querySelector('[data-copy-on-low] [data-look-field="texture_density"]');
  assert.ok(density); density.value='64'; await fire(density,'change');await flush();
  assert.deepEqual(operations.at(-1),{op:'update_porch_fireplace',building:b.id,porch:'patio',fireplace:fp.id,texture_density:64});
  fire(host.querySelector('[data-library-slot="Model"]'),'chf-library-slot-drag',{detail:{phase:'drop',entry:{id:'catalogue-fire',kind:'furniture'}}});await flush();
  assert.equal(operations.at(-1).op,'update_porch_fireplace');assert.equal(operations.at(-1).model,'catalogue-fire');
 }finally{slots.forEach(s=>s.dispose?.());globalThis.fetch=previous;}
});
finish();
"""
if __name__ == '__main__':
    from test_twin_awning_materials import patio
    from services import twin_model_bridge as bridge
    kit = json.loads((ROOT/'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8')); kit['manifest'] = {}
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'patioPlan': bridge.flatten(patio()), 'household': {}, 'kit': kit}, timeout=180)
    print(output); sys.exit(code or 0)
