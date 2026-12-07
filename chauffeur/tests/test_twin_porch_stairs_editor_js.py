"""Porch stair editor through the real view, cards, handles and local ops."""
import json
import os
from pathlib import Path
import sys

os.environ.pop('HA_BASE_URL', None)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from twin_editor_dom import run_node
from test_twin_porch_posts_editor_js import DRIVER as POSTS_DRIVER

# Share the real editor mount rather than maintaining a second mock editor.
DRIVER = POSTS_DRIVER.split('// ---------------------------------------------------------------------------\n// 1.')[0] + r"""
const {defaultSideStair, stairHandleChange, roomSide, stairSide, findPorchStair} = await import(file('static/twin/porch_stairs.js'));
const {visibilityKind} = await import(file('static/twin/twin_visibility.js'));
const {createSelectionFocus} = await import(file('static/twin/selection_focus.js'));
const {deleteOperation} = await import(file('static/twin/editor/piece_operations.js'));
const stairPlan = () => {
  const p=makePatioPlan(), b=p.buildings[0], po=b.porches[0];
  b.rooms[0].floor_offset_ft=3; po.floor=3;
  po.stairs=[{at:[8,0],width_ft:4,riser_in:7,tread_in:11,treads:true}];
  return p;
};
await test('side default uses middle then longest free span on that side',()=>{
  const p=stairPlan(),b=p.buildings[0],po=b.porches[0],room=b.rooms[0];
  assert.deepEqual(defaultSideStair(b,po,room,0),{at:[3,0],width_ft:4});
  po.stairs=[];
  assert.deepEqual(defaultSideStair(b,po,room,0),{at:[8,0],width_ft:4});
  po.stairs=[{at:[8,0],width_ft:14}];
  assert.throws(()=>defaultSideStair(b,po,room,0),/overlap/);
});
await test('partial open spans constrain stair drags, typed width and width input',async()=>{
  const p=stairPlan(),b=p.buildings[0],room=b.rooms[0],po=b.porches[0];
  b.walls=[{id:'cover-left',level:room.level,kind:'solid',from:[0,0],to:[4,0]},
    {id:'cover-right',level:room.level,kind:'solid',from:[10,0],to:[16,0]}]
    .map(w=>({...w,height:9,thickness:.5,exterior:true,state:'settled'}));
  po.stairs=[{at:[7,0],width_ft:4,riser_in:7,tread_in:11,treads:true}];
  const s=po.stairs[0],side=stairSide(b,room,s);
  assert.deepEqual(side.span,[4,10]);
  assert.deepEqual(stairHandleChange(side,s,'porch_stair_middle',-100),{at:[6,0]});
  assert.deepEqual(stairHandleChange(side,s,'porch_stair_middle',100),{at:[8,0]});
  assert.deepEqual(stairHandleChange(side,s,'porch_stair_middle',0,false,1,-100),{at:[6,0]});
  assert.deepEqual(stairHandleChange(side,{...s,width_ft:20},'porch_stair_middle',100),{at:[7,0]});
  assert.deepEqual(stairHandleChange(side,s,'porch_stair_end',100),{width_ft:6});
  assert.deepEqual(stairHandleChange(side,s,'porch_stair_end',0,false,1,16),{width_ft:6});
  const h=await mountRealEditor(p);
  try {
    h.tools.select({pieceId:'pstair:patio:0',buildingId:b.id});
    const input=document.getElementById('piece-card').querySelector('[aria-label="Width (ft)"]');
    assert.equal(Number(input.max),6);
    input.value='7';fire(input,'change');await flush();
    assert.equal(input.getAttribute('aria-invalid'),'true');assert.equal(h.ops.length,0);
  }finally{h.dispose();}
});
await test('side still click, add, all fields, delete and parent selection',async()=>{
  const p=stairPlan();p.buildings[0].porches[0].stairs=[];
  const h=await mountRealEditor(p);
  try {
    const bid=p.buildings[0].id;
    h.view.setPlanCamera(`${bid}:L1`); h.view.setView(`${bid}:L1`);
    h.tools.select({pieceId:'patio',buildingId:bid});
    const handle=h.tools.handles().find(x=>x.kind==='room_side'&&x.edge===0);
    const xy=h.view.screenOfFloor(...handle.at.slice(0,2),`${bid}:L1`,handle.at[2]);
    h.clickCanvas(...xy);await flush();
    assert.equal(h.tools.selection().kind,'porch_side');
    assert.equal(h.tools.selection().edge,0);
    assert.equal(h.ops.length,0);
    assert.ok(document.getElementById('editor-drag-outline').getAttribute('points'));
    assert.ok(h.tools.handles().some(x=>x.kind==='room_side'));
    const card=document.getElementById('piece-card');
    assert.equal(card.querySelector('h3').textContent,'Porch side');
    fire(document.body,'keydown',{key:'Delete'});await flush();
    assert.equal(card.querySelector('[role="status"]').textContent,'Select the porch to delete it.');
    assert.equal(h.ops.length,0,'Delete on a side sends no operation');
    assert.equal(h.confirms.length,0,'Delete on a side asks no delete confirmation');
    assert.equal(h.tools.selection().kind,'porch_side');
    fire([...card.querySelectorAll('button')].find(b=>b.textContent==='Add stairs'),'click');await flush();
    assert.deepEqual(h.ops[0],{op:'add_porch_stair',building:bid,porch:'patio',at:[8,0],width_ft:4});
    assert.equal(h.tools.selected().kind,'porch_stair');
    const id=h.tools.selected().pieceId;
    const change=async(label,value)=>{
      const input=card.querySelector(`[aria-label="${label}"]`);assert.ok(input,label);
      if(input.type==='checkbox')input.checked=value;else input.value=String(value);
      fire(input,'change');await flush();
      assert.equal(h.ops.at(-1).op,'update_porch_stair');assert.equal(h.ops.at(-1).stair,id);
    };
    await change('Width (ft)',5);assert.equal(h.ops.at(-1).width_ft,5);
    await change('Step height (in)',6);assert.equal(h.ops.at(-1).riser_in,6);
    await change('Tread depth (in)',12);assert.equal(h.ops.at(-1).tread_in,12);
    await change('Treads',false);assert.equal(h.ops.at(-1).treads,false);
    await change('Rails','cable');assert.equal(h.ops.at(-1).rail.style,'cable');
    await change('Rail height (in)',40);assert.equal(h.ops.at(-1).rail.height_in,40);
    assert.ok(card.querySelector('[data-material-slot="Riser"]'));
    assert.ok(card.querySelector('[data-material-slot="Tread"]'));
    assert.ok(card.querySelector('[data-material-slot="Rail"]'));
    // Server words stay on the card on refusal.
    h.setOnOp(async()=>{throw Error('Those stairs overlap other stairs on this porch.');});
    await change('Width (ft)',6);
    assert.ok(card.textContent.includes('Those stairs overlap other stairs on this porch.'));
    h.setOnOp(null);
    fire([...card.querySelectorAll('button')].find(b=>b.textContent==='Delete'),'click');await flush();
    assert.deepEqual(h.confirms.at(-1).slice(0,2),['Delete these stairs?','Undo restores the stairs.']);
    assert.equal(h.ops.at(-1).op,'delete_porch_stair');assert.equal(h.tools.selected().pieceId,'patio');
  }finally{h.dispose();}
});
await test('stair record, tree, visibility and constrained middle/end handles',async()=>{
  const p=stairPlan(),b=p.buildings[0],po=b.porches[0],id='pstair:patio:0';
  const record=findPiece(p,id,b.id);assert.equal(record.kind,'porch_stair');assert.equal(record.index,0);
  assert.equal(record.porchId,'patio');assert.deepEqual(record.piece.at,[8,0]);
  assert.equal(deleteOperation(p,{pieceId:id,buildingId:b.id}).op,'delete_porch_stair');
  const rows=sceneRows(p),row=rows.find(r=>r.id===id);
  assert.equal(row.name,'Stairs 1');assert.equal(row.parent.id,'patio');
  assert.equal(visibilityKind('porch_stair'),'room');
  const side=roomSide(b.rooms[0],0),s=po.stairs[0];
  assert.deepEqual(stairHandleChange(side,s,'porch_stair_middle',2.04),{at:[10,0]});
  assert.deepEqual(stairHandleChange(side,s,'porch_stair_middle',100),{at:[14,0]});
  assert.deepEqual(stairHandleChange(side,{...s,width_ft:20},'porch_stair_middle',100),{at:[8,0]},
    'a stair wider than its side stays centred on the side');
  assert.deepEqual(stairHandleChange(side,s,'porch_stair_middle',.04,true),{at:[8.04,0]});
  assert.deepEqual(stairHandleChange(side,s,'porch_stair_end',1,false,1),{width_ft:6});
  const h=await mountRealEditor(p);
  try{
    h.view.setPlanCamera(`${b.id}:L1`);h.view.setView(`${b.id}:L1`);
    h.tools.select({pieceId:id,buildingId:b.id});
    assert.ok(h.view.levelFocusMembers(b.id,'L1').includes(id));
    const flightPixel=h.view.screenOfFloor(8,-.4,`${b.id}:L1`,5.9);
    const picked=h.view.pick(...flightPixel);
    assert.equal(picked?.kind,'porch_stair');assert.equal(picked?.id,id);
    const handles=createHandles({view:h.view,getPlan:h.getPlan,getSelection:()=>({kind:'porch_stair',id,building:b.id}),canEdit:()=>true,drag:{},signal:h.abort.signal,
      onCommit:async op=>{h.ops.push(op);h.setPlanOnly(applyLocal(h.getPlan(),op).plan);await h.view.settle(h.getPlan());}});
    const event=at=>{const xy=h.view.screenOfFloor(at[0],at[1],`${b.id}:L1`,at[2]);return{clientX:xy[0],clientY:xy[1],button:0};};
    let hs=handles.handles();assert.equal(hs.filter(x=>x.kind==='porch_stair_end').length,2);
    const middle={...hs.find(x=>x.kind==='porch_stair_middle'),building:b.id,level:'L1'};
    assert.ok(handles.begin(event(middle.at),middle));handles.update(event([middle.at[0]+2.04,middle.at[1],middle.at[2]]));
    assert.equal(h.ops.length,0,'preview sends no operations');await handles.finish(false);
    assert.equal(h.ops.length,1);assert.deepEqual(h.ops[0].at,[10,0]);
    hs=handles.handles();const end={...hs.filter(x=>x.kind==='porch_stair_end')[1],building:b.id,level:'L1'};
    handles.begin(event(end.at),end);handles.update(event([end.at[0]+1,end.at[1],end.at[2]]));await handles.finish(false);
    assert.equal(h.ops.length,2);assert.equal(h.ops[1].width_ft,6);
    h.tools.refresh();fire(document.body,'keydown',{key:'ArrowRight'});await flush();
    near(h.ops.at(-1).at[0],10+1/12);
    fire(document.body,'keydown',{key:'ArrowLeft',shiftKey:true});await flush();near(h.ops.at(-1).at[0],9+1/12);
  }finally{h.dispose();}
});
await test('multi stair delete, undo selection, hide/lock and no duplicate',async()=>{
  const p=stairPlan(),b=p.buildings[0];
  b.porches[0].stairs=[{at:[3,0],width_ft:4},{at:[10,0],width_ft:4}];
  const h=await mountRealEditor(p);
  try{
    const refs=[0,1].map(i=>({kind:'porch_stair',pieceId:`pstair:patio:${i}`,buildingId:b.id,porchId:'patio'}));
    h.tools.selectionStore.set(refs);
    fire(document.body,'keydown',{key:'Delete'});await flush();
    assert.equal(h.ops.at(-1).op,'batch');
    assert.deepEqual(h.ops.at(-1).ops.map(o=>[o.op,o.stair]),[
      ['delete_porch_stair','pstair:patio:1'],['delete_porch_stair','pstair:patio:0']]);
    assert.equal(h.getPlan().buildings[0].porches[0].stairs.length,0);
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
await test('typed values, cancel and live drawn stair range',async()=>{
  const p=stairPlan(),b=p.buildings[0],id='pstair:patio:0',h=await mountRealEditor(p);
  try{
    h.view.setPlanCamera(`${b.id}:L1`);h.view.setView(`${b.id}:L1`);h.tools.select({pieceId:id,buildingId:b.id});
    const drawn=()=>{const vertices=[];h.view.scene.traverse(o=>{if(!o.isMesh||o.layers.isEnabled(31))return;
      for(const r of o.userData.snapRanges||[])if(r.pieceId===id)vertices.push(...o.geometry.attributes.position.array.slice(r.start*3,(r.start+r.count)*3));
    });assert.ok(vertices.length);return vertices;};
    const handles=createHandles({view:h.view,getPlan:h.getPlan,getSelection:()=>({kind:'porch_stair',id,building:b.id}),canEdit:()=>true,drag:{},signal:h.abort.signal,
      onCommit:async op=>{h.ops.push(op);h.setPlanOnly(applyLocal(h.getPlan(),op).plan);await h.view.settle(h.getPlan());}});
    const event=at=>{const [clientX,clientY]=h.view.screenOfFloor(at[0],at[1],`${b.id}:L1`,at[2]);return{clientX,clientY};};
    let middle=handles.handles().find(x=>x.kind==='porch_stair_middle'),before=drawn();
    handles.begin(event(middle.at),middle);handles.update(event([9,0,middle.at[2]]));
    assert.notDeepEqual(drawn(),before,'owned rendered vertices move during pointer preview');
    await handles.finish(true);assert.equal(drawn().length,before.length);drawn().forEach((v,i)=>near(v,before[i]));assert.equal(h.ops.length,0);
    middle=handles.handles().find(x=>x.kind==='porch_stair_middle');
    handles.begin(event(middle.at),middle);await handles.commit(2.125);
    near(h.ops.at(-1).at[0],10.125);
    const end=handles.handles().find(x=>x.kind==='porch_stair_end');
    handles.begin(event(end.at),end);await handles.commit(3.5);assert.equal(h.ops.at(-1).width_ft,3.5);
  }finally{h.dispose();}
});
await test('stair selection partitions only its merged range',async()=>{
  const root=new THREE.Group(),geometry=new THREE.BufferGeometry();
  geometry.setAttribute('position',new THREE.BufferAttribute(new Float32Array(27),3));
  const material=new THREE.MeshStandardMaterial(),mesh=new THREE.Mesh(geometry,material);root.add(mesh);
  mesh.userData.snapRanges=[{start:0,count:3,kind:'room',buildingId:'b',pieceId:'patio'},
    {start:3,count:3,kind:'porch_stair',buildingId:'b',pieceId:'s1'},
    {start:6,count:3,kind:'porch_stair',buildingId:'b',pieceId:'s2'}];
  const focus=createSelectionFocus({render(){}});
  await focus.apply(root,null,'#00ffff','#aabbcc',{pieces:new Map([['b:s1',[mesh]]]),members:[{kind:'porch_stair',building:'b',pieceId:'s1'}]});
  assert.equal(geometry.groups.length,3);assert.equal(mesh.material[0],material);assert.notEqual(mesh.material[1],material);
  assert.equal(mesh.material[2],undefined);assert.equal(geometry.groups[2].materialIndex,0);
  focus.dispose();geometry.dispose();material.dispose();
});
finish();
"""


if __name__ == '__main__':
    from test_twin_awning_materials import patio
    from services import twin_model_bridge as bridge
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'patioPlan': bridge.flatten(patio()),
                                   'household': {}, 'kit': kit}, timeout=180)
    print(output)
    sys.exit(code or 0)
