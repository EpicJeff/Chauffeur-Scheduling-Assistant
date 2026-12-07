"""Orthographic editing through real mountTwin and real OrbitControls (no browser)."""
import json
import sys
from test_twin_editor_camera_js import DRIVER as CAMERA_DRIVER, ROOT
from twin_editor_dom import run_node

BASE_DRIVER = CAMERA_DRIVER.split("await test('editor_mouse_map")[0].replace('const abort=new AbortController(),ops=[];', r"""
for(const name of ['3d','top','front','back','left','right']) {
  const b=new Element('button');b.dataset.editorView=name;shell.append(b);
}
const abort=new AbortController(),ops=[];
""")
DRIVER = BASE_DRIVER + r"""
const axes={top:[[0,-1,0],[0,0,-1]],front:[[0,0,-1],[0,1,0]],back:[[0,0,1],[0,1,0]],left:[[1,0,0],[0,1,0]],right:[[-1,0,0],[0,1,0]]};
canvas.toDataURL=()=> 'data:image/png;base64,test';
const vec=(a,b,eps=1e-7)=>assert.ok(a.distanceTo(b)<eps,`${a.toArray()} != ${b.toArray()}`);
await test('axes_kind_and_up',()=>{
  pose();for(const [name,[axis,up]] of Object.entries(axes)) {
    view.setOrtho(name);assert.ok(view.camera.isOrthographicCamera);
    assert.equal(view.state.camera,'ortho-'+name);assert.equal(view.orthoName(),name);
    assert.equal(view.cameraKind(),'orthographic-'+name);
    vec(view.camera.getWorldDirection(new THREE.Vector3()),new THREE.Vector3(...axis));vec(view.camera.up,new THREE.Vector3(...up));
    ctl.update();vec(view.camera.getWorldDirection(new THREE.Vector3()),new THREE.Vector3(...axis));
    ptr('pointerdown',700,400,0,{pointerType:'touch'});ctl.update();ptr('pointerup',700,400,0,{pointerType:'touch'});
    vec(view.camera.getWorldDirection(new THREE.Vector3()),new THREE.Vector3(...axis));
  }
});
await test('entry_frames_selection_and_scene_depth_never_clips',()=>{
  pose();view.setView('ext');const selected=view.selectionWorldBounds().find(r=>r.kind==='wall');assert.ok(selected);
  tools.select({kind:'wall',id:selected.pieceId,building:selected.buildingId});view.setOrtho('front');
  vec(ctl.target,selected.box.getCenter(new THREE.Vector3()));
  for(const name of Object.keys(axes)) {
    view.setOrtho(name);view.camera.updateMatrixWorld(true);
    for(const row of view.selectionWorldBounds()) for(const x of [row.box.min.x,row.box.max.x]) for(const y of [row.box.min.y,row.box.max.y]) for(const z of [row.box.min.z,row.box.max.z]) {
      const p=new THREE.Vector3(x,y,z).project(view.camera);assert.ok(p.z>=-1&&p.z<=1);
    }
  }
  tools.select(null);
});
await test('ortho_changes_keep_target_scale_and_restore_exact_perspective',()=>{
  pose([8,18,29],[2,4,-3]);const p=view.camera.position.clone(),t=ctl.target.clone(),q=view.camera.quaternion.clone();
  view.setOrtho('top');view.camera.zoom=1.7;view.camera.updateProjectionMatrix();
  const target=ctl.target.clone(),span=(view.camera.top-view.camera.bottom)/view.camera.zoom;
  for(const name of Object.keys(axes)){view.setOrtho(name);vec(ctl.target,target);near((view.camera.top-view.camera.bottom)/view.camera.zoom,span);}
  view.setPerspective();vec(view.camera.position,p);vec(ctl.target,t);assert.ok(view.camera.quaternion.angleTo(q)<1e-7);
  assert.equal(view.state.camera,'front');assert.equal(view.orthoName(),null);assert.equal(ctl.zoomToCursor,false);
});
await test('rebuild_keeps_ortho',async()=>{
  view.setOrtho('back');const target=ctl.target.clone(),span=(view.camera.top-view.camera.bottom)/view.camera.zoom;
  await view.rebuild(plan);assert.equal(view.orthoName(),'back');vec(ctl.target,target);near((view.camera.top-view.camera.bottom)/view.camera.zoom,span);
});
await test('legacy_plan_restores_its_clipping_and_camera_kind',()=>{
  pose();view.setOrtho('front');view.setPlanCamera('pool-house:L1');
  assert.equal(view.orthoName(),null);assert.equal(view.cameraKind(),'orthographic-top');
  view.camera.updateMatrixWorld(true);const target=ctl.target.clone().project(view.camera);assert.ok(target.z>=-1&&target.z<=1);
});
await test('right_pan_distance_rotation_and_context_click',()=>{
  pose();view.setOrtho('front');const c=view.camera,p=c.position.clone(),t=ctl.target.clone(),q=c.quaternion.clone(),r=canvas.getBoundingClientRect();
  const expected=new THREE.Vector3(-60*(c.right-c.left)/c.zoom/r.width,30*(c.top-c.bottom)/c.zoom/r.height,0);
  down();ptr('pointermove',760,430);ptr('pointerup',760,430);vec(sameDelta(p,t),expected);assert.ok(c.quaternion.angleTo(q)<1e-7);
  ev(canvas,'contextmenu',{button:2,clientX:760,clientY:430});assert.equal(document.getElementById('editor-context-menu').hidden,true);
  down();release();ev(canvas,'contextmenu',{button:2,clientX:700,clientY:400});assert.equal(document.getElementById('editor-context-menu').hidden,false);closeMenu();
});
await test('wheel_keeps_world_point_under_cursor_in_every_view',()=>{
  for(const name of Object.keys(axes)) {
    pose();view.setOrtho(name);const c=view.camera,r=canvas.getBoundingClientRect(),x=r.width*.7,y=r.height*.35;
    const hit=()=>{c.updateMatrixWorld(true);const ray=new THREE.Raycaster();ray.setFromCamera(new THREE.Vector2(x/r.width*2-1,1-y/r.height*2),c);return ray.ray.intersectPlane(new THREE.Plane().setFromNormalAndCoplanarPoint(c.getWorldDirection(new THREE.Vector3()),ctl.target),new THREE.Vector3());};
    const before=hit(),z=c.zoom;ev(canvas,'wheel',{deltaY:-100,deltaMode:0,clientX:x,clientY:y});assert.ok(c.zoom>z);vec(hit(),before,1e-3);
  }
});
await test('alt_drag_leaves_ortho_at_same_pivot_and_orbits',()=>{
  for(const name of Object.keys(axes)) {
    pose();view.setOrtho(name);const t=ctl.target.clone();ptr('pointerdown',700,400,0,{altKey:true});
    assert.ok(view.camera.isPerspectiveCamera);assert.equal(view.state.camera,'orbit');vec(ctl.target,t);
    const p=view.camera.position.clone();ptr('pointermove',770,440,0,{altKey:true});ptr('pointerup',770,440,0,{altKey:true});
    assert.ok(view.camera.position.distanceTo(p)>.01);vec(ctl.target,t);
  }
});
const num=(code,ctrlKey=false,target=canvas)=>ev(target,'keydown',{code,key:code.slice(-1),ctrlKey});
await test('numpad_views_toggle_and_blocked_inputs',()=>{
  pose();for(const [code,ctrl,name] of [['Numpad7',false,'top'],['Numpad1',false,'front'],['Numpad1',true,'back'],['Numpad3',false,'right'],['Numpad3',true,'left']]){num(code,ctrl);assert.equal(view.orthoName(),name);}
  num('Numpad5');assert.ok(view.camera.isPerspectiveCamera);num('Numpad5');assert.equal(view.orthoName(),'left');
  for(const tag of ['input','textarea','select']){const field=new Element(tag);shell.append(field);field.focus();num('Numpad7',false,field);assert.equal(view.orthoName(),'left');field.remove();document.activeElement=null;}
});
await test('camera_row_clicks_and_shortcuts_sync_pressed_state',()=>{
  const buttons=[...document.querySelectorAll('[data-editor-view]')];assert.equal(buttons.length,6);
  for(const button of buttons) {
    ev(button,'click');assert.equal(view.orthoName(),button.dataset.editorView==='3d'?null:button.dataset.editorView);
    assert.deepEqual(buttons.filter(b=>b.getAttribute('aria-pressed')==='true'),[button]);
  }
  num('Numpad7');assert.equal(buttons.find(b=>b.dataset.editorView==='top').getAttribute('aria-pressed'),'true');
});
await test('capture_and_saved_view_restore_frustum_up_zoom_and_perspective_memory',async()=>{
  pose([8,18,29],[2,4,-3]);const p=view.camera.position.clone();view.setOrtho('top');view.camera.zoom=2;view.camera.updateProjectionMatrix();
  const saved=view.saveView();await view.capture(['front','back'],800,600);vec(view.camera.up,saved.up);vec(view.camera.position,saved.position);near(view.camera.zoom,2);assert.equal(view.orthoName(),'top');
  view.setOrtho('left');view.camera.zoom=3;view.restoreView(saved);vec(view.camera.up,saved.up);vec(view.camera.position,saved.position);near(view.camera.zoom,2);assert.equal(view.orthoName(),'top');
  view.setPerspective();vec(view.camera.position,p);
});
await test('probe_restores_ortho_pose_up_and_zoom',async()=>{
  pose();view.setOrtho('left');view.camera.zoom=1.8;view.camera.updateProjectionMatrix();const saved=view.saveView();
  const probe=view.runProbe(.001);for(let i=0;i<8;i++)frame(1100);await probe;
  assert.equal(view.orthoName(),'left');vec(view.camera.position,saved.position);vec(view.camera.up,saved.up);near(view.camera.zoom,1.8);
});
await test('top_keeps_roofs_pickable',()=>{
  pose();view.setView('ext');view.setOrtho('top');
  const roofs=view.selectionWorldBounds().filter(row=>row.kind==='roof');assert.ok(roofs.length);
  const picked=roofs.some(row=>{const p=row.box.getCenter(new THREE.Vector3()).project(view.camera),r=canvas.getBoundingClientRect();
    return view.pickAll(r.left+(p.x+1)*r.width/2,r.top+(1-p.y)*r.height/2).some(h=>h.kind==='roof');});assert.ok(picked);
});
await test('side_measure_and_gizmos_use_real_camera_rays',async()=>{
  const {createGizmo}=await import(file('static/twin/editor/gizmo.js'));
  const {createMeasure}=await import(file('static/twin/editor/measure.js'));
  const localPlan={buildings:[],site:{planting:[{id:'tree',at:[0,0]}]}};
  const layer=new Element();shell.append(layer);let tool='move';const changes=[];
  const gizmo=createGizmo({view,layer,getPlan:()=>localPlan,getSelection:()=>({kind:'planting',id:'tree'}),getTool:()=>tool,op:o=>changes.push(o)});
  for(const name of ['front','back','left','right']) {
    pose();view.setView('ext');view.setOrtho(name);view.setCameraState({position:view.camera.position.clone().sub(ctl.target).toArray(),target:[0,0,0]});
    for(tool of ['move','rotate','scale']) {
      gizmo.draw();const kind=tool==='move'?'gizmo_move_free':tool==='rotate'?'gizmo_turn':'gizmo_scale';
      const marker=layer.querySelector('[data-gizmo="'+kind+'"]');assert.ok(marker,name+' '+tool);
      const x=parseFloat(marker.style.left),y=parseFloat(marker.style.top),h=gizmo.hit({clientX:x,clientY:y});assert.equal(h.kind,kind);
      const count=changes.length;assert.ok(gizmo.begin({clientX:x,clientY:y},h));gizmo.update({clientX:x+60,clientY:y-40},{free:true});await gizmo.commit();
      assert.equal(changes.length,count+1);assert.equal(changes.at(-1).op,tool==='move'?'move_site_item':'set_object');
    }
    const measureLayer=new Element();shell.append(measureLayer);const measure=createMeasure({view,getPlan:()=>plan,layer:measureLayer});measure.arm();
    ptr('pointerdown',500,350,0,{shiftKey:true});ptr('pointerup',500,350,0,{shiftKey:true});
    ptr('pointerdown',600,250,0,{shiftKey:true});ptr('pointerup',600,250,0,{shiftKey:true});
    assert.ok(measureLayer.querySelector('.editor-measure-label'));assert.ok(document.getElementById('editor-status').textContent.includes('Esc clears'));measure.disarm();measureLayer.remove();
  }
  gizmo.dispose?.();layer.remove();
});
await test('side_joint_handles_drag_on_their_constrained_plane',async()=>{
  const {createHandles}=await import(file('static/twin/editor/handles.js'));
  const {createDrag}=await import(file('static/twin/editor/drag.js'));
  const {buildingGround}=await import(file('static/twin/twin_ground.js'));
  const b=plan.buildings.find(b=>b.id==='pool-house'),w=b.walls[0],changes=[],handleAbort=new AbortController();
  const drag=createDrag({view,model:()=>plan,onPreview:()=>{},onCommit:o=>changes.push(o)});
  const handles=createHandles({view,getPlan:()=>plan,getSelection:()=>({kind:'wall',id:w.id,building:b.id}),canEdit:()=>true,drag,onCommit:o=>changes.push(o),signal:handleAbort.signal});
  try { for(const name of ['front','back','left','right']) {
    pose();view.setView(b.id+':L1');view.setOrtho(name);handles.show(null);
    const h=handles.handles().find(h=>h.kind==='joint');assert.ok(h);
    const angle=(b.rotation||0)*Math.PI/180,at=new THREE.Vector3((Math.cos(angle)*h.at[0]-Math.sin(angle)*h.at[1]+b.position[0])*FT,(h.at[2]+(b.base||0)+buildingGround(plan,b))*FT,-(Math.sin(angle)*h.at[0]+Math.cos(angle)*h.at[1]+b.position[1])*FT);
    const pixel=p=>{const q=p.clone().project(view.camera),r=canvas.getBoundingClientRect();return {clientX:r.left+(q.x+1)*r.width/2,clientY:r.top+(1-q.y)*r.height/2};};
    const before=changes.length;assert.ok(handles.begin(pixel(at)));
    handles.update(pixel(at.clone().add(new THREE.Vector3(1,0,0).applyQuaternion(view.camera.quaternion).multiplyScalar(2*FT))),{free:true});
    await handles.finish();assert.equal(changes.length,before+1);assert.equal(changes.at(-1).op,'move_joint');
  } } finally { handleAbort.abort(); }
});
await test('side_draw_refuses_and_offers_top',async()=>{
  const {createDraw}=await import(file('static/twin/editor/draw.js'));
  const drawing=createDraw({view,tools,getPlan:()=>plan,op:async o=>ops.push(o),gesture:fn=>fn(),canEdit:()=>true,signal:abort.signal,panel:{message(){}}});
  for(const name of ['draw-wall','draw-room','add-porch']) {
    view.setOrtho('front');const e=ev(document.getElementById('rail-'+name),'click');await Promise.all(e._promises);
    assert.ok(document.getElementById('draw-note').textContent.includes('Draw from Top or 3D'));
    assert.equal(drawing.pointerDown(makeEvent('pointerdown',{clientX:700,clientY:400})),false);
    const top=document.getElementById('draw-note').querySelector('button');assert.ok(top);ev(top,'click');assert.equal(view.orthoName(),'top');
  }
});
await test('path_draw_refuses_side_views_before_arming',async()=>{
  const {createTerrainTools}=await import(file('static/twin/editor/terrain_tools.js'));
  const terrainAbort=new AbortController();
  const terrain=createTerrainTools({view,tools,getPlan:()=>plan,op:async o=>ops.push(o),canEdit:()=>true,signal:terrainAbort.signal});
  for(const name of ['front','back','left','right']) {
    view.setOrtho(name);terrain.startDrawing('path');
    assert.ok(document.getElementById('draw-note').textContent.includes('Draw from Top or 3D'));
    assert.equal(terrain.pointerArmedDown({button:0,clientX:700,clientY:400}),false);
    ev(document.getElementById('draw-note').querySelector('button'),'click');assert.equal(view.orthoName(),'top');
  }
  terrainAbort.abort();
});
assert.equal(ops.length,0);abort.abort();view.dispose();finish();
"""

if __name__ == '__main__':
    from services.twin_model_bridge import assemble, flatten
    fixture = json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8'))
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    code, out = run_node(DRIVER, {'root': ROOT.as_posix(), 'flat': flatten(assemble(fixture)[0]), 'kit': kit}, timeout=240)
    print(out)
    sys.exit(code or 0)
