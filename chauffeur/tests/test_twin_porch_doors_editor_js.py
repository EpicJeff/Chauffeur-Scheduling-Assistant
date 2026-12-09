"""Porch door controls and handles mounted in the real editor."""
import json
import os
import sys
from pathlib import Path
os.environ.pop('HA_BASE_URL',None)
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from twin_editor_dom import run_node
from test_twin_porch_posts_editor_js import DRIVER as POSTS_DRIVER
DRIVER=POSTS_DRIVER.split('// ---------------------------------------------------------------------------\n// 1.')[0]+r"""
const {doorHandleChange}=await import(file('static/twin/porch_doors.js'));
const {roomSide,defaultSideStair}=await import(file('static/twin/porch_stairs.js'));
const doorPlan=()=>{const p=makePatioPlan(),b=p.buildings[0];b.rooms[0].floor_offset_ft=3;b.porches[0].floor=3;b.porches[0].doors=[{at:[8,0]}];return p;};
const {porchSidesLine}=await import(file('static/twin/editor/library.js'));
await test('side add, door controls, slots, tree and delete',async()=>{
 const p=makePatioPlan(),b=p.buildings[0],h=await mountRealEditor(p);
 try {
  h.tools.select({kind:'porch_side',pieceId:'patio',buildingId:b.id,edge:0});
  const card=document.getElementById('piece-card');
  const stairs=card.querySelector('section[aria-label="Stairs"]'),doors=card.querySelector('section[aria-label="Doors"]');
  assert.ok(stairs);assert.ok(doors);assert.equal(doors.querySelector('h4').textContent,'Doors');
  assert.ok([...stairs.parentElement.children].indexOf(stairs)<[...doors.parentElement.children].indexOf(doors));
  assert.equal(doors.querySelectorAll('[role="status"]').length,1);
  stairs.querySelector('[role="status"]').textContent='Stair status';
  doors.querySelector('[role="status"]').textContent='Previous door error';
  const add=[...card.querySelectorAll('button')].find(b=>b.textContent==='Add door');assert.ok(add);fire(add,'click');await flush();
  assert.equal(h.ops[0].op,'add_porch_door');assert.equal(h.ops[0].edge,0);
  assert.equal(doors.querySelector('[role="status"]').textContent,'');
  assert.equal(stairs.querySelector('[role="status"]').textContent,'Stair status');
  const id=h.tools.selected().pieceId;assert.equal(h.tools.selected().kind,'porch_door');
  for(const [label,value,key,expected] of [['Width (ft)',5,'width_ft',5],['Height (in)',90,'height_in',90],['Hinge','right','hinge','right'],['Swing','in','swing','in']]) {
   const input=card.querySelector(`[aria-label="${label}"]`);assert.ok(input,label);input.value=String(value);fire(input,'change');await flush();
   assert.equal(h.ops.at(-1).op,'update_porch_door');assert.equal(h.ops.at(-1).door,id);assert.equal(h.ops.at(-1)[key],expected);
  }
  const modelSlot=card.querySelector('[data-library-slot="Model"]');assert.ok(modelSlot);
  fire(modelSlot,'chf-library-slot-drag',{detail:{phase:'drop',entry:{id:'door-demo',kind:'door',name:'Demo door'}}});await flush();assert.equal(h.ops.at(-1).model,'door-demo');
  fire(card.querySelector('[data-library-slot="Model"] [data-slot-clear]'),'click');await flush();assert.equal(h.ops.at(-1).model,null);
  assert.ok(card.querySelector('[data-material-slot="Frame"]'));assert.ok(card.querySelector('[data-material-slot="Screen"]'));
  const row=sceneRows(h.getPlan()).find(r=>r.id===id);assert.equal(row.name,'Double door');assert.equal(row.parent.id,'patio');
  assert.equal(h.tools.handles().filter(h=>h.kind==='porch_door_end').length,2);
  fire([...card.querySelectorAll('button')].find(b=>b.textContent==='Delete'),'click');await flush();assert.equal(h.ops.at(-1).op,'delete_porch_door');assert.equal(h.tools.selected().pieceId,'patio');
 }finally{h.dispose();}
});
await test('door handles clamp and library mentions doors',()=>{
 const p=makePatioPlan(),b=p.buildings[0],side=roomSide(b.rooms[0],0),d={at:[8,0]};
 assert.deepEqual(doorHandleChange(side,d,'porch_door_end',100),{width_ft:6});
 assert.deepEqual(doorHandleChange(side,d,'porch_door_end',-100),{width_ft:2});
 assert.deepEqual(doorHandleChange(side,d,'porch_door_middle',100),{at:[14.5,0]});
 assert.ok(porchSidesLine({doors:[d]}).includes('1 door'));
 const width=2-5e-7,room={...b.rooms[0],polygon:[[0,0],[width,0],[width,8],[0,8]]};
 const placement=defaultSideStair({...b,walls:[]},{doors:[{at:[1,0]}]},room,0);
 assert.equal(placement.width_ft,2,'an open span within EPS of 2 ft still stores the minimum width');
});
await test('typed values, cancel and live drawn door range',async()=>{
  const p=doorPlan(),b=p.buildings[0],id='pdoor:patio:0',h=await mountRealEditor(p);
  try{
    h.view.setPlanCamera(`${b.id}:L1`);h.view.setView(`${b.id}:L1`);h.tools.select({pieceId:id,buildingId:b.id});
    const drawn=()=>{const vertices=[];h.view.scene.traverse(o=>{if(!o.isMesh||o.layers.isEnabled(31))return;
      for(const r of o.userData.snapRanges||[])if(r.pieceId===id)vertices.push(...o.geometry.attributes.position.array.slice(r.start*3,(r.start+r.count)*3));
    });assert.ok(vertices.length);return vertices;};
    const handles=createHandles({view:h.view,getPlan:h.getPlan,getSelection:()=>({kind:'porch_door',id,building:b.id}),canEdit:()=>true,drag:{},signal:h.abort.signal,
      onCommit:async op=>{h.ops.push(op);h.setPlanOnly(applyLocal(h.getPlan(),op).plan);await h.view.settle(h.getPlan());}});
    const event=at=>{const [clientX,clientY]=h.view.screenOfFloor(at[0],at[1],`${b.id}:L1`,at[2]);return{clientX,clientY};};
    let middle=handles.handles().find(x=>x.kind==='porch_door_middle'),before=drawn();
    handles.begin(event(middle.at),middle);handles.update(event([9,0,middle.at[2]]));
    assert.notDeepEqual(drawn(),before,'owned rendered vertices move during pointer preview');
    await handles.finish(true);assert.equal(drawn().length,before.length);drawn().forEach((v,i)=>near(v,before[i]));assert.equal(h.ops.length,0);
    middle=handles.handles().find(x=>x.kind==='porch_door_middle');
    handles.begin(event(middle.at),middle);await handles.commit(2.125);
    near(h.ops.at(-1).at[0],10.125);
    const end=handles.handles().find(x=>x.kind==='porch_door_end');
    handles.begin(event(end.at),end);await handles.commit(3.5);assert.equal(h.ops.at(-1).width_ft,3.5);
  }finally{h.dispose();}
});
await test('multi door delete, undo selection, hide/lock and no duplicate',async()=>{
  const p=doorPlan(),b=p.buildings[0];
  b.porches[0].doors=[{at:[3,0],width_ft:4},{at:[10,0],width_ft:4}];
  const h=await mountRealEditor(p);
  try{
    const refs=[0,1].map(i=>({kind:'porch_door',pieceId:`pdoor:patio:${i}`,buildingId:b.id,porchId:'patio'}));
    h.tools.selectionStore.set(refs);
    fire(document.body,'keydown',{key:'Delete'});await flush();
    assert.equal(h.ops.at(-1).op,'batch');
    assert.deepEqual(h.ops.at(-1).ops.map(o=>[o.op,o.door]),[
      ['delete_porch_door','pdoor:patio:1'],['delete_porch_door','pdoor:patio:0']]);
    assert.equal(h.getPlan().buildings[0].porches[0].doors.length,0);
    assert.equal(h.tools.selected().pieceId,'patio');
    h.setPlanOnly(structuredClone(p));await h.view.settle(h.getPlan());h.tools.refresh();
    assert.deepEqual(h.tools.selectedMembers().map(r=>r.pieceId),refs.map(r=>r.pieceId));
    h.tools.select(refs[0]);assert.equal(document.getElementById('rail-copy').disabled,true);
    h.visibility.hideKind('room');assert.equal(h.visibility.isPickable(refs[0]),false);
    h.visibility.showAll();h.visibility.lock('patio');
    assert.equal(h.visibility.isPickable({...refs[0],parentPieceId:'patio'}),false);
    h.visibility.unlock('patio');
    h.tools.select({kind:'porch_side',pieceId:'patio',buildingId:b.id,edge:0});
    h.tools.select(null);assert.equal(h.tools.selection().kind,null);
    assert.equal(document.getElementById('editor-drag-outline').getAttribute('points'),'');
  }finally{h.dispose();}
});
await test('room converted to porch without detail can add a door',async()=>{
 const p=makePatioPlan(),b=p.buildings[0];
 b.rooms[0].kind='room';b.porches=[];b.porches_detail=[];
 const converted=applyLocal(p,{op:'set_room_kind',building:b.id,room:'patio',kind:'porch'});
 assert.ok(converted);
 converted.plan.buildings[0].porches=[];converted.plan.buildings[0].porches_detail=[];
 const h=await mountRealEditor(converted.plan);try{
  h.tools.select({kind:'porch_side',pieceId:'patio',buildingId:b.id,edge:0});
  const add=[...document.getElementById('piece-card').querySelectorAll('button')].find(b=>b.textContent==='Add door');
  assert.ok(add);fire(add,'click');await flush();
  assert.equal(h.ops.at(-1).op,'add_porch_door');
  assert.equal(h.getPlan().buildings[0].porches[0].doors.length,1);
  assert.equal(h.tools.selected().kind,'porch_door');
 }finally{h.dispose();}
});
await test('door width maximum follows the open span',async()=>{
 const p=doorPlan(),b=p.buildings[0];
 b.walls.push({id:'partial-side',level:'L1',kind:'solid',from:[0,0],to:[12.5,0],height:9,thickness:.5,state:'settled'});
 b.porches[0].doors=[{at:[14.25,0]}];
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'pdoor:patio:0',buildingId:b.id});
  const width=document.getElementById('piece-card').querySelector('[aria-label="Width (ft)"]');
  assert.equal(Number(width.max),3.5);width.value='5';fire(width,'change');await flush();
  assert.equal(h.ops.length,0);assert.equal(width.getAttribute('aria-invalid'),'true');
  width.value='3.5';fire(width,'change');await flush();assert.equal(h.ops.at(-1).width_ft,3.5);
 }finally{h.dispose();}
});
await test('porch summary refreshes after external door add and undo',async()=>{
 const p=makePatioPlan(),b=p.buildings[0],h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'patio',buildingId:b.id});
  const summary=()=>document.getElementById('piece-card').querySelector('section[aria-label="Sides"]').textContent;
  assert.ok(!summary().includes('1 door'));
  const added=applyLocal(h.getPlan(),{op:'add_porch_door',building:b.id,porch:'patio',edge:0});assert.ok(added);
  h.setPlanOnly(added.plan);h.tools.refresh();assert.ok(summary().includes('1 door'));
  h.setPlanOnly(p);h.tools.refresh();assert.ok(!summary().includes('1 door'));
 }finally{h.dispose();}
});
await test('closed house side has no add door',async()=>{
 const p=makePatioPlan(),b=p.buildings[0];
 b.walls.push({id:'closed-side',level:'L1',kind:'solid',from:[0,0],to:[16,0],height:9,thickness:.5,state:'settled'});
 const h=await mountRealEditor(p);try{
  h.tools.select({kind:'porch_side',pieceId:'patio',buildingId:b.id,edge:0});
  assert.ok(![...document.getElementById('piece-card').querySelectorAll('button')].some(b=>b.textContent==='Add door'));
 }finally{h.dispose();}
});
finish();
"""
if __name__=='__main__':
 from test_twin_awning_materials import patio
 from services import twin_model_bridge as bridge
 kit=json.loads((ROOT/'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'));kit['manifest']={}
 code,output=run_node(DRIVER,{'root':ROOT.as_posix(),'patioPlan':bridge.flatten(patio()),'household':{},'kit':kit},timeout=180)
 print(output);sys.exit(code or 0)
