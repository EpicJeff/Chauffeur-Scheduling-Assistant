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
const pick=row=>({kind:row.kind,id:row.pieceId,building:row.buildingId});
const fits=box=>{
 view.camera.updateMatrixWorld(true);
 for(const x of [box.min.x,box.max.x]) for(const y of [box.min.y,box.max.y]) for(const z of [box.min.z,box.max.z]) {
  const p=new THREE.Vector3(x,y,z).project(view.camera);
  assert.ok(Math.abs(p.x)<=1&&Math.abs(p.y)<=1&&Math.abs(p.z)<=1,`clipped corner ${p.toArray()}`);
 }
};
await test('perspective_frame_selection_unions_members_keeps_direction_and_fits_landscape_and_portrait',()=>{
 pose();view.setView('ext');const rows=view.selectionWorldBounds().filter(r=>r.kind==='wall');assert.ok(rows.length>1);
 const members=[rows[0],rows.at(-1)],focus=members.reduce((box,row)=>box.union(row.box),new THREE.Box3());
 view.setSelection({members:members.map(pick),selected:pick(rows[1])});
 const width=host.clientWidth,height=host.clientHeight,cw=canvas.clientWidth,ch=canvas.clientHeight,aspect=view.camera.aspect;
 try {for(const [w,h] of [[1440,900],[400,1000]]) {
  host.clientWidth=canvas.clientWidth=w;host.clientHeight=canvas.clientHeight=h;view.camera.aspect=w/h;view.camera.updateProjectionMatrix();
  const direction=view.camera.position.clone().sub(ctl.target).normalize(),name=view.state.camera;
  assert.equal(view.frameSelection(),true);vec(ctl.target,focus.getCenter(new THREE.Vector3()));
  vec(view.camera.position.clone().sub(ctl.target).normalize(),direction);assert.equal(view.state.camera,name);fits(focus);
  const halfFov=Math.atan(Math.tan(view.camera.fov*Math.PI/360)*Math.min(1,w/h));
  near(view.camera.position.distanceTo(ctl.target),Math.max(6*FT,focus.getBoundingSphere(new THREE.Sphere()).radius/Math.sin(halfFov)*1.25));
 }} finally {host.clientWidth=width;host.clientHeight=height;canvas.clientWidth=cw;canvas.clientHeight=ch;view.camera.aspect=aspect;view.camera.updateProjectionMatrix();tools.select(null);}
});
await test('tiny_selection_uses_selected_fallback_and_six_foot_minimum',()=>{
 pose();view.setView('ext');
 const root=new THREE.Group();root.name='editor-light-fixtures';
 const marker=new THREE.Mesh(new THREE.BoxGeometry(.02,.02,.02),new THREE.MeshBasicMaterial());
 marker.userData.fixtureId='frame-tiny';marker.position.set(2,3,4);root.add(marker);view.scene.add(root);view.refreshSelection();
 try {
  const row=view.selectionWorldBounds().find(r=>r.pieceId==='frame-tiny');assert.ok(row);
  view.setSelection({members:[],selected:pick(row)});assert.equal(view.frameSelection(),true);
  vec(ctl.target,row.box.getCenter(new THREE.Vector3()));near(view.camera.position.distanceTo(ctl.target),6*FT);fits(row.box);
 } finally {tools.select(null);root.removeFromParent();marker.geometry.dispose();marker.material.dispose();view.refreshSelection();}
});
await test('row_fallback_frames_only_when_selection_focus_is_empty_without_changing_selection',()=>{
 for(const name of [null,'front']) {
  pose();tools.select(null);if(name)view.setOrtho(name);
  const rows=view.selectionWorldBounds().filter(r=>r.kind==='wall'),row=rows[0];assert.ok(rows.length>1);
  assert.equal(view.frameSelection(pick(row)),true);vec(ctl.target,row.box.getCenter(new THREE.Vector3()));fits(row.box);
  assert.equal(view.frameSelection(),false,'fallback does not become selection');
  assert.equal(view.frameSelection({kind:'wall',id:'missing'}),false);
  tools.select(pick(rows.at(-1)));assert.equal(view.frameSelection(pick(row)),true);
  vec(ctl.target,rows.at(-1).box.getCenter(new THREE.Vector3()));
 }
 tools.select(null);
});
await test('ortho_frame_selection_keeps_axis_camera_and_scene_depth_and_refits_zoom',()=>{
 for(const name of Object.keys(axes)) {
  pose();view.setView('ext');tools.select(null);view.setOrtho(name);
  const camera=view.camera,axis=camera.position.clone().sub(ctl.target).normalize(),direction=camera.getWorldDirection(new THREE.Vector3()),up=camera.up.clone();
  const rows=view.selectionWorldBounds().sort((a,b)=>a.box.getCenter(new THREE.Vector3()).dot(axis)-b.box.getCenter(new THREE.Vector3()).dot(axis));
  assert.ok(rows.length>1);
  for(const row of [rows[0],rows.at(-1)]) {
   tools.select(pick(row));camera.zoom=3;camera.updateProjectionMatrix();assert.equal(view.frameSelection(),true);
   assert.equal(view.camera,camera);assert.equal(view.state.camera,'ortho-'+name);assert.equal(view.orthoName(),name);
   vec(ctl.target,row.box.getCenter(new THREE.Vector3()));vec(camera.position.clone().sub(ctl.target).normalize(),axis);
   vec(camera.getWorldDirection(new THREE.Vector3()),direction);vec(camera.up,up);near(camera.zoom,1);fits(row.box);
   camera.updateMatrixWorld(true);
   for(const sceneRow of view.selectionWorldBounds()) for(const x of [sceneRow.box.min.x,sceneRow.box.max.x]) for(const y of [sceneRow.box.min.y,sceneRow.box.max.y]) for(const z of [sceneRow.box.min.z,sceneRow.box.max.z]) {
    const p=new THREE.Vector3(x,y,z).project(camera);assert.ok(p.z>=-1&&p.z<=1,`${name} framing ${row.pieceId} clips ${sceneRow.pieceId}: ${p.z}`);
   }
  }
 }
 tools.select(null);
});
await test('ortho_frame_selection_dispatches_change_when_only_frustum_changes',()=>{
 pose();tools.select(null);const row=view.selectionWorldBounds().find(r=>r.kind==='wall');assert.ok(row);
 tools.select(pick(row));view.setOrtho('front');
 const position=view.camera.position.clone(),target=ctl.target.clone();let changes=0;
 // A different frustum with the same pose does not make OrbitControls emit change.
 view.camera.top*=2;view.camera.bottom*=2;view.camera.left*=2;view.camera.right*=2;view.camera.updateProjectionMatrix();
 const onChange=()=>changes++;ctl.addEventListener('change',onChange);
 try {assert.equal(view.frameSelection(),true);assert.equal(changes,1);vec(view.camera.position,position);vec(ctl.target,target);fits(row.box);}
 finally {ctl.removeEventListener('change',onChange);tools.select(null);}
});
await test('frame_selection_zero_offset_uses_camera_direction_in_both_projections',()=>{
 for(const name of [null,'front']) {
  pose();tools.select(null);if(name)view.setOrtho(name);
  const row=view.selectionWorldBounds().find(r=>r.kind==='wall');tools.select(pick(row));
  const axis=view.camera.getWorldDirection(new THREE.Vector3()).negate();view.camera.position.copy(ctl.target);
  assert.equal(view.frameSelection(),true);vec(view.camera.position.clone().sub(ctl.target).normalize(),axis);fits(row.box);
 }
 tools.select(null);
});
await test('empty_or_unresolved_selection_does_not_move_either_camera',()=>{
 for(const name of [null,'front']) {
  pose();if(name)view.setOrtho(name);
  for(const selection of [{members:[]},{selected:{kind:'wall',id:'missing',building:'missing'}}]) {
   view.setSelection(selection);const saved=view.saveView(),camera=view.camera;
   assert.equal(view.frameSelection(),false);assert.equal(view.camera,camera);
   vec(camera.position,saved.position);vec(ctl.target,saved.target);assert.equal(view.state.camera,saved.name);
   assert.ok(camera.quaternion.angleTo(saved.quaternion)<1e-7);near(camera.zoom,saved.zoom);
  }
 }
 tools.select(null);
});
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
await test('alt_modified_left_drag_pans_without_leaving_ortho',()=>{
  for(const modifier of ['shiftKey','ctrlKey','metaKey']) {
    pose();view.setOrtho('front');const p=view.camera.position.clone(),t=ctl.target.clone(),q=view.camera.quaternion.clone();
    const mods={altKey:true,[modifier]:true};
    ptr('pointerdown',700,400,0,mods);ptr('pointermove',760,430,0,mods);ptr('pointerup',760,430,0,mods);
    assert.equal(view.orthoName(),'front');assert.ok(sameDelta(p,t).length()>.01);assert.ok(view.camera.quaternion.angleTo(q)<1e-7);
  }
});
const num=(code,ctrlKey=false,target=canvas)=>ev(target,'keydown',{code,key:code.slice(-1),ctrlKey});
await test('numpad_views_toggle_and_blocked_inputs',()=>{
  pose();for(const [code,ctrl,name] of [['Numpad7',false,'top'],['Numpad1',false,'front'],['Numpad1',true,'back'],['Numpad3',false,'right'],['Numpad3',true,'left']]){num(code,ctrl);assert.equal(view.orthoName(),name);}
  num('Numpad5');assert.ok(view.camera.isPerspectiveCamera);num('Numpad5');assert.equal(view.orthoName(),'left');
  for(const tag of ['input','textarea','select']){const field=new Element(tag);shell.append(field);field.focus();num('Numpad7',false,field);assert.equal(view.orthoName(),'left');field.remove();document.activeElement=null;}
});
await test('numpad_ignores_disabled_controls_repeats_and_alt_meta_chords',()=>{
  pose();view.setOrtho('left');
  for(const code of ['Numpad7','Numpad1','Numpad3','Numpad5']) {
    for(const extra of [{repeat:true},{altKey:true},{metaKey:true}]) {
      ev(canvas,'keydown',{code,key:code.slice(-1),...extra});assert.equal(view.orthoName(),'left');
    }
    ctl.enabled=false;
    try {num(code);assert.equal(view.orthoName(),'left');} finally {ctl.enabled=true;}
  }
});
await test('ortho_sky_is_solid_and_celestials_hidden_only_during_render_even_on_error',async()=>{
  const {sampleRadiance}=await import(file('static/twin/sky/atmosphere.js'));
  const {resolveSite,previewDate,modelDirection}=await import(file('static/twin/sky/look.js'));
  const {sunPosition,moonPosition,moonIllumination}=await import(file('static/twin/sky/ephemeris.js'));
  const ACES_IN=new THREE.Matrix3().set(.59719,.35458,.04823,.076,.90834,.01566,.0284,.13383,.83777);
  const ACES_OUT=new THREE.Matrix3().set(1.60475,-.53108,-.07367,-.10208,1.10813,-.00605,-.00327,-.07276,1.07602);
  const aces=(rgb,exposure)=>{
    const v=new THREE.Vector3(...rgb).multiplyScalar(exposure/.6).applyMatrix3(ACES_IN);
    const fit=x=>(x*(x+.0245786)-.000090537)/Math.max(x*(.983729*x+.432951)+.238081,1e-4);
    v.set(fit(v.x),fit(v.y),fit(v.z)).applyMatrix3(ACES_OUT);
    return v.toArray().map(c=>Math.max(0,Math.min(1,c)));
  };
  const renderer=view.renderer3,draw=renderer.render,sky=view.scene.getObjectByName('twin-celestial');assert.ok(sky);
  const hemi=view.scene.children.find(o=>o.isHemisphereLight);assert.ok(hemi);
  const colours={};
  const stamp='2026-12-07T17:00:00Z';
  const expectedRadiance=(mode,dir)=>{
    const now=new Date(stamp),located=resolveSite(plan.site||{},now),date=previewDate(now,mode,located);
    const solar=sunPosition(date,located.lat,located.lon),lunar=moonPosition(date,located.lat,located.lon);
    return sampleRadiance(dir,{sunDir:modelDirection(solar.azimuth,solar.altitude,located.front_bearing_deg),
      moonDir:modelDirection(lunar.azimuth,lunar.altitude,located.front_bearing_deg),
      moonFraction:moonIllumination(date).fraction,overcast:0,fog:0});
  };
  try {
    view.setClock(stamp);
    for(const mode of ['day','night','now','live']) {
      renderer.render=draw;view.setLiveWeather(mode==='live');view.setTime(mode==='live'?'now':mode);view.setUnlit(false);
      const background=view.scene.background,visible=sky.visible,matrixAuto=view.scene.matrixWorldAutoUpdate;
      assert.ok(background.isCubeTexture);
      for(const fail of [false,true]) {
        renderer.render=function(scene,camera) {
          if(scene===view.scene) {
            assert.ok(scene.background.isColor);assert.equal(sky.visible,false);
            if(!fail)colours[mode]=scene.background.clone();
            if(fail)throw Error('beauty failed');
          }
          return draw.call(this,scene,camera);
        };
        if(fail)assert.throws(()=>view.render(),/beauty failed/);
        else {view.setOrtho('front');view.render();}
        assert.equal(view.scene.background,background);assert.equal(sky.visible,visible);assert.equal(view.scene.matrixWorldAutoUpdate,matrixAuto);
      }
      let seen=0;
      renderer.render=function(scene,camera) {
        if(scene===view.scene) {++seen;assert.equal(scene.background,background);assert.equal(sky.visible,visible);}
        return draw.call(this,scene,camera);
      };
      view.setPerspective();view.render();assert.ok(seen>0);
    }
    assert.ok(!colours.day.equals(colours.night),'Day and Night use their own lighting colours');
    // Horizon radiance (tone-mapped), not timeLook.skyColor (normalized zenith blue).
    renderer.render=draw;view.setLiveWeather(false);view.setTime('day');
    // The hemisphere now carries the white-balanced fill, so form the raw
    // peak-normalised sky irradiance (timeLook.skyColor) the same way the view does.
    const {sampleSkyIrradiance}=await import(file('static/twin/sky/atmosphere.js'));
    const dayState=(()=>{const now=new Date(stamp),located=resolveSite(plan.site||{},now),date=previewDate(now,'day',located);
      const solar=sunPosition(date,located.lat,located.lon),lunar=moonPosition(date,located.lat,located.lon);
      return {sunDir:modelDirection(solar.azimuth,solar.altitude,located.front_bearing_deg),
        moonDir:modelDirection(lunar.azimuth,lunar.altitude,located.front_bearing_deg),moonFraction:moonIllumination(date).fraction,overcast:0,fog:0};})();
    const zenith=sampleSkyIrradiance(dayState).top,dayHemi={b:zenith[2]/Math.max(...zenith)};
    assert.ok(Math.abs(colours.day.b-dayHemi.b)>.15,'Day ortho sky must not be normalized zenith skyColor');
    const sideDirs={front:[0,0,-1],back:[0,0,1],left:[1,0,0],right:[-1,0,0],top:[0,0,-1]};
    const sideColours={};
    for(const [name,dir] of Object.entries(sideDirs)) {
      const want=aces(expectedRadiance('day',dir),renderer.toneMappingExposure);
      let seen=null;
      renderer.render=function(scene,camera){if(scene===view.scene)seen=scene.background.clone();return draw.call(this,scene,camera);};
      view.setOrtho(name);view.render();assert.ok(seen);sideColours[name]=seen;
      seen.toArray().forEach((c,i)=>near(c,want[i],1e-4));
    }
    assert.ok(!sideColours.front.equals(sideColours.left),'Front and Left sample their own horizon directions');
    assert.ok(!sideColours.front.equals(sideColours.back),'Front and Back sample their own horizon directions');
    assert.ok(sideColours.top.equals(sideColours.front),'Top uses a horizontal horizon direction');
    // Night must be dark, not blue skyColor.
    renderer.render=draw;view.setTime('night');
    const nightWant=aces(expectedRadiance('night',[0,0,-1]),renderer.toneMappingExposure);
    colours.night.toArray().forEach((c,i)=>near(c,nightWant[i],1e-4));
    assert.ok(Math.max(...colours.night.toArray())<.05,'Night ortho sky must be dark');
    assert.ok(hemi.color.b>.9,'Sanity: skyColor stays peak-normalized blue at night');
    // Through post.js (high tier), RenderPass receives linear horizon radiance so OutputPass tone-maps it once like the 3D cube.
    const savedClock=clock,savedSearch=location.search;clock=null;location.search='?test=1&tier=high';
    const highView=await mountTwin(new Element(),{plan,kit,tier:'high',bake:false});
    location.search=savedSearch;clock=savedClock;
    try {
      assert.ok(highView.post,'high tier mounts post');
      highView.setClock(stamp);highView.setTime('day');highView.setOrtho('front');
      const highDraw=highView.renderer3.render;let beautyBg=null;
      highView.renderer3.render=function(scene,camera){
        if(scene===highView.scene&&!scene.overrideMaterial)beautyBg=scene.background.clone();
        return highDraw.call(this,scene,camera);
      };
      highView.render();assert.ok(beautyBg?.isColor);
      const wantLinear=expectedRadiance('day',[0,0,-1]);
      beautyBg.toArray().forEach((c,i)=>near(c,wantLinear[i],1e-4));
      highView.renderer3.render=highDraw;
    } finally {highView.dispose();}
  } finally {renderer.render=draw;view.setLiveWeather(false);view.setClock(null);view.setTime('day');}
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
await test('top_pick_keeps_front_roof_over_walls_below_it',()=>{
  pose();view.setView('ext');view.setOrtho('top');let overlaps=0;
  const skip=[...new Set(view.selectionWorldBounds().map(row=>row.kind))].filter(kind=>!['roof','wall'].includes(kind));
  for(const roof of view.selectionWorldBounds().filter(row=>row.kind==='roof')) {
    for(const x of [.1,.3,.5,.7,.9]) for(const z of [.1,.3,.5,.7,.9]) {
      const p=new THREE.Vector3(THREE.MathUtils.lerp(roof.box.min.x,roof.box.max.x,x),roof.box.max.y,THREE.MathUtils.lerp(roof.box.min.z,roof.box.max.z,z)).project(view.camera),r=canvas.getBoundingClientRect();
      const px=r.left+(p.x+1)*r.width/2,py=r.top+(1-p.y)*r.height/2,hits=view.pickAll(px,py,{skip});
      if(hits[0]?.kind==='roof'&&hits.some(h=>h.kind==='wall')) {++overlaps;assert.equal(view.pick(px,py,{skip})?.kind,'roof');}
    }
  }
  assert.ok(overlaps>0,'exercise a roof above a wall');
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
await test('side_gizmos_tolerate_clipped_centre_and_axis_projections',async()=>{
  const {createGizmo}=await import(file('static/twin/editor/gizmo.js'));
  const layer=new Element();shell.append(layer);let tool='rotate';
  const gizmo=createGizmo({view,layer,getPlan:()=>({buildings:[],site:{planting:[{id:'tree',at:[0,0]}]}}),getSelection:()=>({kind:'planting',id:'tree'}),getTool:()=>tool,op:()=>assert.fail('clipped gesture must not save')});
  pose();view.setOrtho('left');const c=view.camera,far=c.far;
  try {
    for(tool of ['rotate','scale','move']) {
      c.far=far;c.updateProjectionMatrix();
      view.setCameraState({position:c.position.clone().sub(ctl.target).toArray(),target:[0,0,0]});gizmo.draw();
      const h=gizmo.handles().find(h=>h.kind===(tool==='rotate'?'gizmo_turn':tool==='scale'?'gizmo_scale':'gizmo_move_x'));assert.ok(h);
      c.far=.11;c.updateProjectionMatrix();
      if(tool!=='move')assert.equal(gizmo.begin({clientX:700,clientY:400},h),false);
      else {
        assert.doesNotThrow(()=>gizmo.begin({clientX:700,clientY:400},h));await gizmo.finish(true);
        // Centre is visible, but +x points farther away from the left camera
        // and falls outside the far plane: exercise the other null guard too.
        c.far=Math.abs(c.position.x)+FT/2;c.updateProjectionMatrix();
        const centre=new THREE.Vector3().project(c),along=new THREE.Vector3(FT,0,0).project(c);
        assert.ok(centre.z>=-1&&centre.z<=1);assert.ok(along.z>1);
        assert.doesNotThrow(()=>gizmo.begin({clientX:700,clientY:400},h));await gizmo.finish(true);
      }
    }
  } finally {c.far=far;c.updateProjectionMatrix();await gizmo.finish(true);gizmo.dispose?.();layer.remove();}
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
await test('armed_path_cancelled_in_side_view_refreshes_drawing_card',async()=>{
  const {createTerrainTools}=await import(file('static/twin/editor/terrain_tools.js'));
  const terrainAbort=new AbortController();
  const terrain=createTerrainTools({view,tools,getPlan:()=>plan,op:async o=>ops.push(o),canEdit:()=>true,signal:terrainAbort.signal});
  try {
    view.setOrtho('top');terrain.startDrawing('path');const card=document.getElementById('terrain-card');assert.equal(card.hidden,false);
    assert.ok(card.textContent.includes('Finish'));
    view.setOrtho('left');assert.equal(terrain.pointerArmedDown({button:0,clientX:700,clientY:400}),false);
    assert.ok(card.hidden||!card.textContent.includes('Finish'));
    assert.ok(document.getElementById('draw-note').textContent.includes('Draw from Top or 3D'));
  } finally {terrainAbort.abort();}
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
