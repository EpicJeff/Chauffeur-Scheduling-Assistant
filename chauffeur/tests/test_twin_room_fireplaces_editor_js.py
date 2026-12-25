"""Room fireplace hand path through the mounted editor and real local preview."""
import json
import sys
from pathlib import Path
from twin_editor_dom import run_node
from test_twin_porch_posts_editor_js import DRIVER as POSTS_DRIVER
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DRIVER = POSTS_DRIVER.split('// ---------------------------------------------------------------------------\n// 1.')[0] + r"""
const roomPlan=()=>structuredClone(input.roomPlan);
await test('room fireplace saves Low settings on its normal operation',async()=>{
 const {drawRoomFireplaceShelf}=await import(file('static/twin/editor/room_fireplace_shelf.js'));
 const {rememberImport}=await import(file('static/twin/twin_library.js'));
 const asset='import-test-firebox';
 rememberImport({id:asset,model:'fire.glb',parts_version:1,parts:[{key:'box'},{key:'back'}]});
 const p=roomPlan(),b=p.buildings[0],piece={id:'fire:0',host:{wall:'middle',side:'left'},at:8,model:asset};
 const host=document.createElement('div'),ops=[],slots=[];
 const options={getPlan:()=>p,getKit:()=>baseKit,canEdit:()=>true,queue:fn=>fn(),op:op=>ops.push(op),
   report:error=>{throw error;},ownSlot:slot=>slots.push(slot)};
 try{
  b.fireplaces=[piece]; drawRoomFireplaceShelf(host,{kind:'room_fireplace',building:b,piece},options);
  const control=host.querySelector('[data-copy-on-low] [data-look-field="keep_materials"]');
  assert.ok(control); control.value='true'; await fire(control,'change'); await flush();
  assert.deepEqual(ops.at(-1),{op:'update_fireplace',building:b.id,fireplace:piece.id,keep_materials:true});
 }finally{slots.forEach(slot=>slot.dispose());}
});
await test('external kitchen delete falls back to its room and restores on undo',async()=>{
 const p=roomPlan(),b=p.buildings[0];b.runs=[{id:'run:0',host:{wall:'middle',side:'left'},at:8,elements:[{type:'base'}]}];
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'run:0',buildingId:b.id});assert.equal(h.tools.selectedMembers()[0].porchId,'left');
  const after=applyLocal(h.getPlan(),{op:'delete_run',building:b.id,run:'run:0'}).plan;
  await h.setPlan(after);h.tools.refresh();assert.equal(h.tools.selected().pieceId,'left');
  await h.setPlan(p);h.tools.refresh();assert.equal(h.tools.selected().pieceId,'run:0');
 }finally{h.dispose();}
});
await test('structure menu tools arm with hints and keep the summary active',async()=>{
 const h=await mountRealEditor(roomPlan());let draw;try{
  const menu=document.createElement('details');menu.id='editor-structure-menu';const summary=document.createElement('summary');menu.append(summary);document.body.append(menu);
  for(const tool of ['add-fireplace','add-chimney'])menu.append(document.getElementById('rail-'+tool));
  draw=createDraw({view:h.view,tools:h.tools,getPlan:h.getPlan,canEdit:()=>true,signal:h.abort.signal,panel:{message(){}},gesture:fn=>fn(),op:async()=>{}});
  for(const [tool,hint] of [['add-fireplace','Click a wall inside a room where the fireplace goes.'],['add-chimney','Click a roof or an outside wall to place a chimney.']]){
   document.getElementById('rail-'+tool).click();await flush();assert.equal(document.getElementById('draw-note').textContent,hint);
   assert.equal(summary.getAttribute('aria-pressed'),'true');assert.equal(document.getElementById('rail-'+tool).getAttribute('aria-pressed'),'true');
  }
  draw.cancel();h.tools.setTool('select');assert.equal(summary.getAttribute('aria-pressed'),'false');
 }finally{draw?.cancel();h.dispose();}
});
await test('locked room hint resolves the parent of a fireplace hit without parent metadata',async()=>{
 const p=roomPlan(),b=p.buildings[0];b.fireplaces=[{id:'fire:0',host:{wall:'middle',side:'left'},at:8}];
 const h=await mountRealEditor(p);try{
  h.view.pickAll=()=>[{id:'fire:0',kind:'room_fireplace',building:b.id}];h.view.pick=()=>null;
  h.visibility.lock('left');h.clickCanvas(400,400);await flush();
  assert.equal(document.getElementById('editor-status').dataset.lockedHint,'fire:0');
  assert.match(document.getElementById('editor-status').textContent,/This fireplace is locked/);
 }finally{h.dispose();}
});
await test('wide and shallow fireplaces add chimneys through real server model ops',async()=>{
 for(const [width_ft,depth_ft,expected] of [[10,3,[3,8]],[6,1,[1.5,6]]]){
  const p=roomPlan(),b=p.buildings[0];b.fireplaces=[{id:'fire:0',host:{wall:'east',side:'left'},at:8,width_ft,depth_ft}];
  const h=await mountRealEditor(p);try{
   // Python replays these exact UI-generated operations through the real
   // twin_model_ops.apply below, with the matching wide/shallow fireplace.
   h.setOnOp(async operation=>console.log('SERVER_CHIMNEY '+JSON.stringify({operation,width_ft,depth_ft})));
   h.tools.select({pieceId:'fire:0',buildingId:b.id});
   fire([...document.getElementById('piece-card').querySelectorAll('button')].find(b=>b.textContent==='Add chimney above'),'click');await flush();
   assert.deepEqual(h.alerts,[]);assert.deepEqual(h.ops.at(-1).size_ft,expected);
  }finally{h.dispose();}
 }
});
await test('room fireplace batch delete asks precisely and returns to its common room',async()=>{
 const p=roomPlan(),b=p.buildings[0];b.fireplaces=[4,12].map((at,i)=>({id:`fire:${i}`,host:{wall:'middle',side:'left'},at,width_ft:3}));
 const h=await mountRealEditor(p);try{
  h.tools.selectionStore.set(b.fireplaces.map(f=>({pieceId:f.id,buildingId:b.id,kind:'room_fireplace'})));
  fire(document.body,'keydown',{key:'Delete'});await flush();
  assert.deepEqual(h.confirms.at(-1),['Delete 2 selected fireplaces?','Undo restores the whole selection.','Delete','Cancel']);
  assert.equal(h.getPlan().buildings[0].fireplaces.length,0);assert.equal(h.tools.selected().pieceId,'left');
 }finally{h.dispose();}
});
await test('external fireplace delete falls back to its room and restores on undo',async()=>{
 const p=roomPlan(),b=p.buildings[0];b.fireplaces=[{id:'fire:0',host:{wall:'middle',side:'left'},at:8}];
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'fire:0',buildingId:b.id});
  const after=applyLocal(h.getPlan(),{op:'delete_fireplace',building:b.id,fireplace:'fire:0'}).plan;
  await h.setPlan(after);h.tools.refresh();assert.equal(h.tools.selected().pieceId,'left');
  await h.setPlan(p);h.tools.refresh();assert.equal(h.tools.selected().pieceId,'fire:0');
 }finally{h.dispose();}
});
await test('upper finish names its wall inheritance and survives a vanished fireplace',async()=>{
 const p=roomPlan(),b=p.buildings[0];b.walls.find(w=>w.id==='middle').faces={left:{id:'porch_brick'}};b.fireplaces=[{id:'fire:0',host:{wall:'middle',side:'left'},at:8}];
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'fire:0',buildingId:b.id});const upper=document.getElementById('piece-card').querySelector('[data-material-slot="Upper"]');
  assert.ok(upper.textContent.includes('From the wall: '),upper.textContent);
  const after=structuredClone(h.getPlan());after.buildings[0].fireplaces=[];h.setPlanOnly(after);
  document.dispatchEvent(new CustomEvent('chf-material-catalogue',{detail:{materials:[]}}));await flush();assert.deepEqual(h.alerts,[]);
 }finally{h.dispose();}
});
await test('orphan card delete clears selection',async()=>{
 const {createCards}=await import(file('static/twin/editor/cards.js'));
 const p=roomPlan(),b=p.buildings[0];b.rooms=[];b.fireplaces=[{id:'fire:0',host:{wall:'middle',side:'left'},at:8}];
 document.body.replaceChildren();const host=document.createElement('div');host.id='piece-card';document.body.append(host);const selected=[];
 const cards=createCards({getPlan:()=>p,getKit:()=>baseKit,getLabel:()=>'',edit:async()=>{},op:async()=>{},canEdit:()=>true,select:ref=>selected.push(ref)});
 try{cards.draw({pieceId:'fire:0',buildingId:b.id});await cards.remove();assert.deepEqual(selected,[null]);}finally{cards.dispose();}
});
await test('queued keyboard move ignores a fireplace or building deleted before execution',async()=>{
 for(const removeBuilding of [false,true]){
  const p=roomPlan(),b=p.buildings[0];b.fireplaces=[{id:'fire:0',host:{wall:'middle',side:'left'},at:8}];
  const h=await mountRealEditor(p);let release;try{
   h.tools.select({pieceId:'fire:0',buildingId:b.id});
   const gate=new Promise(r=>release=r);h.setOnOp(async()=>gate);
   const width=document.getElementById('piece-card').querySelector('[aria-label="Width (ft)"]');width.value='5';fire(width,'change');await flush();
   fire(document.body,'keydown',{key:'ArrowRight'});
   const after=structuredClone(h.getPlan());if(removeBuilding)after.buildings=[];else after.buildings[0].fireplaces=[];h.setPlanOnly(after);release();await flush();
   assert.deepEqual(h.alerts,[]);assert.equal(h.ops.length,1);
  }finally{release?.();h.dispose();}
 }
});
await test('tool uses the clicked wall face, side and position; fit and save refusals are visible',async()=>{
 for(const [wallId,side,point,expected] of [['middle','left',[9.8,6,7],6],['middle','right',[10.2,10,7],10],['east','left',[19.75,1,7],3.25]]){
  const p=roomPlan(),h=await mountRealEditor(p),b=h.getPlan().buildings[0];try{
   h.view.setPlanCamera('demo:ground');h.view.setView('demo:ground');let refuseSave=false;const wall=b.walls.find(w=>w.id===wallId);
   const draw=createDraw({view:h.view,tools:h.tools,getPlan:h.getPlan,canEdit:()=>true,signal:h.abort.signal,panel:{message(){}},gesture:fn=>fn(),op:async operation=>{if(refuseSave)throw new Error('Server fireplace refusal.');h.ops.push(operation);h.setPlanOnly(applyLocal(h.getPlan(),operation).plan);await h.view.settle(h.getPlan());h.tools.refresh();},surfaceAt:()=>({kind:'wall',piece:wall,building:b,side,point})});
   const click=async()=>{const [clientX,clientY]=h.view.screenOfFloor(...point.slice(0,2),'demo:ground');const ev={pointerId:9,clientX,clientY};draw.pointerDown(ev);draw.pointerUp(ev,false);await flush();};
   document.getElementById('rail-add-fireplace').click();await flush();assert.equal(document.getElementById('draw-note').textContent,'Click a wall inside a room where the fireplace goes.');await click();
   assert.equal(h.ops.at(-1).op,'add_fireplace');assert.equal(h.ops.at(-1).wall,wallId);assert.equal(h.ops.at(-1).side,side);near(h.ops.at(-1).at,expected);assert.equal(h.tools.selected().kind,'room_fireplace');
   // Fill that face so there is nowhere for a second default-width fireplace.
   const full=structuredClone(h.getPlan());full.buildings[0].openings=[{id:'blocked',wall:wallId,at:8,width:30,sill:0,head:7}];h.setPlanOnly(full);
   document.getElementById('rail-add-fireplace').click();await flush();await click();assert.equal(h.ops.length,1);assert.equal(document.getElementById('draw-note').textContent,'The fireplace overlaps a door or window.');draw.cancel();
   h.setPlanOnly(p);refuseSave=true;document.getElementById('rail-add-fireplace').click();await flush();await click();assert.equal(document.getElementById('draw-note').textContent,'Server fireplace refusal.');draw.cancel();
  }finally{h.dispose();}
 }
});
await test('room fireplace card, scene, visibility, lock and delete',async()=>{
 const p=roomPlan(),b=p.buildings[0];b.fireplaces=[{id:'fire:0',host:{wall:'middle',side:'left'},at:8,mantel:{},hearth:{}}];
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'fire:0',buildingId:b.id});
  const card=document.getElementById('piece-card');
  for(const label of ['Placement','Width (ft)','Depth (ft)','Surround height (ft)','Firebox width (in)','Firebox height (in)','Mantel','Hearth','Fire on','Fire switch'])assert.ok(card.querySelector(`[aria-label="${label}"]`),label);
  for(const [label,value,key] of [['Stone band (in)','4','band_in'],['Mantel style','full','mantel']]) {
   const input=card.querySelector(`[aria-label="${label}"]`);assert.ok(input,label);const before=h.ops.length;
   input.value=value;fire(input,'change');fire(input,'keydown',{key:'Enter',preventDefault(){}});await flush();
   assert.equal(h.ops.length,before+1,'one operation per field edit');assert.deepEqual(h.ops.at(-1)[key],key==='mantel'?{style:'full'}:4);
  }
  const flushOption=[...card.querySelector('[aria-label="Placement"]').children].find(o=>o.value==='flush');assert.ok(flushOption.disabled);
  assert.ok(card.textContent.includes('Flush needs an outside wall.'));
  assert.ok(!card.querySelector('[data-material-slot="Outside"]'));
  assert.ok(card.querySelector('[data-library-slot="Model"]'));
  const {propertyPath}=await import(file('static/twin/editor/dock.js'));assert.deepEqual(propertyPath(findPiece(h.getPlan(),'fire:0',b.id)).crumbs,['left','Fireplace']);
  const focus=createRoomSelection({view:h.view,getPlan:h.getPlan});focus.select({kind:'room_fireplace',id:'fire:0',building:b.id});focus.back();assert.equal(focus.current().id,'left');focus.focusRoom('left',b.id);assert.ok(focus.inside({kind:'room_fireplace',id:'fire:0',building:b.id}));focus.select({kind:'room_fireplace',id:'fire:0',building:b.id});focus.back();assert.equal(focus.current().id,'left');
  const row=sceneRows(h.getPlan()).find(r=>r.id==='fire:0');assert.equal(row.parent.id,'left');assert.equal(row.name,'Fireplace');
  const {sceneSearch}=await import(file('static/twin/editor/scene_tree.js'));assert.ok(sceneSearch(sceneRows(h.getPlan()),'fireplace').matches.has(row.key));
  h.visibility.lock('left');assert.ok(!h.visibility.isPickable(row));h.visibility.unlock('left');
  h.visibility.hide('fire:0');assert.ok(!h.visibility.isPickable(row));h.visibility.show('fire:0');h.visibility.lock('fire:0');assert.ok(!h.visibility.isPickable(row));h.visibility.unlock('fire:0');assert.ok(h.visibility.isPickable(row));
  const width=card.querySelector('[aria-label="Width (ft)"]');width.value='8';fire(width,'change');await flush();assert.equal(h.ops.at(-1).op,'update_fireplace');assert.equal(h.ops.at(-1).width_ft,8);
  const depth=card.querySelector('[aria-label="Depth (ft)"]');depth.value='3';fire(depth,'change');await flush();assert.equal(h.ops.at(-1).depth_ft,3);
  const on=card.querySelector('[aria-label="Fire on"]');on.checked=true;fire(on,'change');await flush();assert.equal(h.ops.at(-1).fire.on,true);
  const switchInput=card.querySelector('[aria-label="Fire switch"]');switchInput.value='switch.demo';fire(switchInput,'change');await flush();assert.equal(h.ops.at(-1).fire.switch,'switch.demo');assert.ok(!card.querySelector('[aria-label="Fire on"]'));
  fire(card.querySelector('[data-library-slot="Model"]'),'chf-library-slot-drag',{detail:{phase:'drop',entry:{id:'demo-fire',kind:'model',anchors:[{kind:'effect',effect:'fire',at:[0,0,0]}]}}});await flush();assert.equal(h.ops.at(-1).model,'demo-fire');
  fire(card.querySelector('[data-material-slot="Surround"]'),'chf-library-slot-drag',{detail:{phase:'drop',entry:{id:'porch_brick',kind:'material',name:'Brick'}}});await flush();assert.deepEqual(h.ops.at(-1).materials.surround,{id:'porch_brick'});
  const blocked=structuredClone(h.getPlan());blocked.buildings[0].openings=[{id:'window',wall:'middle',at:12.75,width:1,sill:0,head:7}];h.setPlanOnly(blocked);
  const refused=card.querySelector('[aria-label="Width (ft)"]');refused.value='10';fire(refused,'change');await flush();assert.equal(card.querySelector('[role="status"]').textContent,'The fireplace overlaps a door or window.');assert.equal(h.getPlan().buildings[0].fireplaces[0].width_ft,8);
  fire([...card.querySelectorAll('button')].find(b=>b.textContent==='Delete'),'click');await flush();assert.equal(h.ops.at(-1).op,'delete_fireplace');assert.equal(h.confirms.at(-1)[0],'Delete this fireplace?');
 }finally{h.dispose();}
});
await test('exterior card adds a separate chimney sized over the body',async()=>{
 for(const placement of ['breast','flush']){
  const p=roomPlan(),b=p.buildings[0];b.fireplaces=[{id:'fire:0',host:{wall:'east',side:'left'},at:8,placement,width_ft:7,depth_ft:3}];
  const h=await mountRealEditor(p);try{
   h.setOnOp(async operation=>{assert.equal(operation.op,'add_chimney');const after=structuredClone(h.getPlan());after.buildings[0].chimneys=[input.chimney];await h.setPlan(after);h.tools.refresh();});
   h.tools.select({pieceId:'fire:0',buildingId:b.id});const card=document.getElementById('piece-card');
   assert.equal(!!card.querySelector('[data-material-slot="Outside"]'),placement==='flush');
   fire([...card.querySelectorAll('button')].find(b=>b.textContent==='Add chimney above'),'click');await flush();
   assert.equal(h.ops.at(-1).op,'add_chimney');assert.deepEqual(h.ops.at(-1).size_ft,[placement==='flush'?2:3,7]);assert.deepEqual(h.ops.at(-1).at,[placement==='flush'?21.25:18.25,8]);assert.equal(h.tools.selected().kind,'chimney');
  }finally{h.dispose();}
 }
});
await test('slide and width handles preview, cancel and typed commit',async()=>{
 const p=roomPlan(),b=p.buildings[0];b.fireplaces=[{id:'fire:0',host:{wall:'middle',side:'left'},at:8}];
 const h=await mountRealEditor(p);try{
  h.view.setPlanCamera('demo:ground');h.view.setView('demo:ground');h.tools.select({pieceId:'fire:0',buildingId:b.id});
  const drawn=()=>{const vertices=[];h.view.scene.traverse(o=>{if(!o.isMesh||o.layers.isEnabled(31))return;for(const r of o.userData.snapRanges||[])if(r.pieceId==='fire:0')vertices.push(...o.geometry.attributes.position.array.slice(r.start*3,(r.start+r.count)*3));});assert.ok(vertices.length);return vertices;};
  const before=drawn();
  const handles=createHandles({view:h.view,getPlan:h.getPlan,getSelection:()=>({kind:'room_fireplace',id:'fire:0',building:b.id}),canEdit:()=>true,drag:{},signal:h.abort.signal,onCommit:async (op,{local})=>{const {buildTwin}=await import(file('static/twin/twin_generator.js'));const {fingerprintScene}=await import(file('static/twin/scene_parity.js'));const cold=buildTwin(input.serverPlans[h.ops.length],kit(),'high',{editableLevel:'demo:ground'});await cold.ready;const signature=root=>[...fingerprintScene(root).values()].filter(r=>r.owner==='demo:fire:0').map(r=>[r.hash,r.count]).sort((a,b)=>a[0]-b[0]);assert.deepEqual(signature(h.view.scene),signature(cold.root),'generated preview matches server cold geometry');const actual=local.buildings[0].fireplaces[0],expected=input.serverFireplaces[h.ops.length];for(const key of ['host','at','width_ft'])assert.deepEqual(actual[key],expected[key],`server parity ${key}`);h.ops.push(op);h.setPlanOnly(applyLocal(h.getPlan(),op).plan);await h.view.settle(h.getPlan());}});
  const event=at=>{const [clientX,clientY]=h.view.screenOfFloor(...at.slice(0,2),'demo:ground',at[2]);return{clientX,clientY};};
  let middle=handles.handles().find(h=>h.kind==='room_fireplace_middle');assert.ok(middle);assert.equal(handles.handles().filter(h=>h.kind==='room_fireplace_end').length,2);
  assert.ok(handles.begin(event(middle.at),middle));handles.update(event([middle.at[0],9,middle.at[2]]));await h.view.previewRoomFireplace();assert.notDeepEqual(drawn(),before);await handles.finish(true);drawn().forEach((v,i)=>near(v,before[i]));assert.equal(h.ops.length,0);
  middle=handles.handles().find(h=>h.kind==='room_fireplace_middle');handles.begin(event(middle.at),middle);await handles.commit(1.125);assert.equal(h.ops.at(-1).op,'update_fireplace');near(h.ops.at(-1).at,9.125);
  const end=handles.handles().find(h=>h.kind==='room_fireplace_end');handles.begin(event(end.at),end);await handles.commit(3.5);assert.equal(h.ops.at(-1).width_ft,3.5);
 }finally{h.dispose();}
});
await test('room fireplace gizmo slides along the wall and restores cancel',async()=>{
 const {createGizmo3d}=await import(file('static/twin/editor/gizmo3d.js'));
 const p=roomPlan(),b=p.buildings[0];b.fireplaces=[{id:'fire:0',host:{wall:'middle',side:'left'},at:8}];
 const h=await mountRealEditor(p);let gizmo;
 try{
  h.view.setPlanCamera('demo:ground');h.view.setView('demo:ground');
  const layer=document.createElement('div');document.body.append(layer);
  gizmo=createGizmo3d({view:h.view,layer,getPlan:h.getPlan,getSelection:()=>({kind:'room_fireplace',id:'fire:0',building:b.id}),getTool:()=> 'move',op:async op=>{h.ops.push(op);h.setPlanOnly(applyLocal(h.getPlan(),op).plan);await h.view.settle(h.getPlan());}});
  gizmo.setSpace('local');gizmo.draw();const handle=gizmo.handles().find(h=>h.kind==='gizmo_move_x');assert.ok(handle);
  const [clientX,clientY]=h.view.screenOfFloor(handle.at[0],handle.at[1],'demo:ground',handle.at[2]);assert.ok(gizmo.begin({clientX,clientY},handle));await gizmo.commit(1.25);
  assert.equal(h.ops.at(-1).op,'update_fireplace');near(h.ops.at(-1).at,9.25);
  gizmo.draw();const again=gizmo.handles().find(h=>h.kind==='gizmo_move_x');const [x,y]=h.view.screenOfFloor(again.at[0],again.at[1],'demo:ground',again.at[2]);assert.ok(gizmo.begin({clientX:x,clientY:y},again));gizmo.update({clientX:x,clientY:y},{free:true,typed:1});await gizmo.pointerUp({clientX:x,clientY:y},true);assert.equal(h.ops.length,1);near(h.getPlan().buildings[0].fireplaces[0].at,9.25);
 }finally{gizmo?.dispose();h.dispose();}
});
finish();
"""
if __name__ == '__main__':
    from test_twin_room_fireplaces_contract import building
    from services import twin_model, twin_model_bridge as bridge, twin_model_ops
    model = twin_model.normalize(dict(schema=twin_model.SCHEMA, units='ft', site={}, buildings=[building()]))[0]
    plan = bridge.flatten(model)
    chimney_model = twin_model_ops.apply(model, dict(op='add_chimney', building='demo', at=[18,8], size_ft=[3,7], top_ft=3, cap=True))[0]
    chimney = bridge.flatten(chimney_model)['buildings'][0]['chimneys'][0]
    server_model = twin_model_ops.apply(model, dict(op='add_fireplace', building='demo', wall='middle', side='left', at=8))[0]
    server_fireplaces = []
    server_plans = []
    for patch in [dict(at=9.125), dict(width_ft=3.5)]:
        server_model = twin_model_ops.apply(server_model, dict(op='update_fireplace', building='demo', fireplace='fire:0', **patch))[0]
        server_plans.append(bridge.flatten(server_model))
        server_fireplaces.append(bridge.flatten(server_model)['buildings'][0]['fireplaces'][0])
    kit = json.loads((ROOT/'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8')); kit['manifest'] = {}
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'roomPlan': plan, 'chimney': chimney, 'serverFireplaces': server_fireplaces, 'serverPlans': server_plans, 'patioPlan': plan, 'household': {}, 'kit': kit}, timeout=180)
    requests = [json.loads(line.removeprefix('SERVER_CHIMNEY ')) for line in output.splitlines() if line.startswith('SERVER_CHIMNEY ')]
    assert len(requests) == 2, output
    for request in requests:
        fireplace_model = twin_model_ops.apply(model, dict(op='add_fireplace', building='demo', wall='east', side='left', at=8,
                                              width_ft=request['width_ft'], depth_ft=request['depth_ft']))[0]
        added = bridge.flatten(twin_model_ops.apply(fireplace_model, request['operation'])[0])['buildings'][0]['chimneys']
        assert len(added) == 1 and added[0]['size_ft'] == request['operation']['size_ft'], added
    print('  ok real twin_model_ops.apply adds both wide/shallow fireplace chimneys')
    print(output); sys.exit(code or 0)
