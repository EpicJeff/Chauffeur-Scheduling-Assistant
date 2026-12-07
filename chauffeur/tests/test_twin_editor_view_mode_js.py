"""View mode and Game view seams through real mountTwin (no browser)."""
import json
import sys
from test_twin_editor_ortho_js import BASE_DRIVER, ROOT
from twin_editor_dom import run_node

DRIVER = BASE_DRIVER + r"""
const {EDITOR_LAYER,VIEW_MODES,markEditorOverlay}=await import(file('static/twin/view_modes.js'));
const {SOURCE_LAYER}=await import(file('static/twin/fixture_models.js'));
const {PICK_LAYER}=await import(file('static/twin/twin_generator.js'));
await test('editor_layer_is_free_and_on_by_default',()=>{
  assert.ok(![SOURCE_LAYER,PICK_LAYER,0].includes(EDITOR_LAYER));
  assert.equal(view.viewMode(),'lit');assert.equal(view.gameView(),false);
  pose();assert.ok(view.camera.layers.isEnabled(EDITOR_LAYER));assert.ok(view.camera.layers.isEnabled(0));
  view.setOrtho('front');assert.ok(view.camera.layers.isEnabled(EDITOR_LAYER));view.setPerspective();
});
await test('view_modes_drive_unlit_and_reject_unknown',()=>{
  assert.deepEqual(VIEW_MODES,['lit','unlit','wireframe','litwire','clay']);
  for(const mode of VIEW_MODES){assert.equal(view.setViewMode(mode),true);assert.equal(view.viewMode(),mode);assert.equal(view.state.unlit,mode==='unlit');}
  view.setViewMode('clay');assert.equal(view.setViewMode('shaded'),false);assert.equal(view.viewMode(),'clay');
  view.setViewMode('lit');assert.equal(view.state.unlit,false);
});
await test('game_view_hides_marked_overlays_in_every_camera',()=>{
  const overlay=markEditorOverlay(new THREE.Group());const child=new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshBasicMaterial());
  overlay.add(child);markEditorOverlay(overlay);const plain=new THREE.Mesh();
  assert.equal(child.layers.mask,1<<EDITOR_LAYER);
  pose();assert.ok(child.layers.test(view.camera.layers));
  assert.equal(view.setGameView(true),true);assert.equal(view.gameView(),true);
  assert.ok(!child.layers.test(view.camera.layers));assert.ok(plain.layers.test(view.camera.layers));
  view.setOrtho('top');assert.ok(!child.layers.test(view.camera.layers));assert.ok(plain.layers.test(view.camera.layers));
  view.setPerspective();view.setGameView(false);assert.ok(child.layers.test(view.camera.layers));
  view.setOrtho('left');assert.ok(child.layers.test(view.camera.layers));view.setPerspective();
});
await test('default_raycaster_misses_overlays_until_it_enables_the_layer',()=>{
  const mesh=markEditorOverlay(new THREE.Mesh(new THREE.BoxGeometry(2,2,2),new THREE.MeshBasicMaterial()));mesh.updateMatrixWorld(true);
  const ray=new THREE.Raycaster(new THREE.Vector3(0,0,10),new THREE.Vector3(0,0,-1));
  assert.equal(ray.intersectObject(mesh).length,0);ray.layers.enable(EDITOR_LAYER);assert.ok(ray.intersectObject(mesh).length>0);
});
await test('restore_view_keeps_device_mode_and_game_view',()=>{
  pose();const saved=view.saveView();view.setViewMode('wireframe');view.setGameView(true);
  view.restoreView(saved);assert.equal(view.viewMode(),'wireframe');assert.equal(view.gameView(),true);
  assert.ok(!view.camera.layers.isEnabled(EDITOR_LAYER));
  view.setViewMode('unlit');view.restoreView(saved);assert.equal(view.state.unlit,true);
  view.setViewMode('lit');view.setGameView(false);
});
const {mountGameView}=await import(file('static/twin/editor/game_view.js'));
await test('batching_keeps_editor_markers_separate_from_house_geometry',async()=>{
  const {mergeStatic}=await import(file('static/twin/twin_generator.js'));
  const root=new THREE.Group(),material=new THREE.MeshBasicMaterial();
  for(let i=0;i<4;i++){const mesh=new THREE.Mesh(new THREE.BoxGeometry(),material);if(i<2)markEditorOverlay(mesh);root.add(mesh);}
  mergeStatic(root);assert.equal(root.children.length,2,'markers still batch together');
  assert.deepEqual(root.children.map(o=>o.layers.mask).sort((a,b)=>a-b),[1,1<<EDITOR_LAYER]);
  root.traverse(o=>o.geometry?.dispose());material.dispose();
});
await test('recreated_aim_and_build_ghost_descendants_are_editor_only',async()=>{
  const {aimTool}=await import(file('static/twin/editor/aim_tool.js'));
  const {ghostGroup}=await import(file('static/twin/editor/ghost_geometry.js'));
  const {createBuildGhosts}=await import(file('static/twin/editor/build_ghosts.js'));
  const check=root=>root.traverse(o=>assert.equal(o.layers.mask,1<<EDITOR_LAYER));
  const aim=aimTool({at:[0,0,1],aim:[5,0,1],onCommit:async()=>{}});check(aim.preview);
  aim.begin();aim.move([6,1,2]);check(aim.preview);await aim.end(true);check(aim.preview);aim.stop();
  const ghost=ghostGroup(new THREE.BoxGeometry());check(ghost.group);
  ghost.group.traverse(o=>{o.geometry?.dispose();o.material?.dispose();});
  const ghosts=createBuildGhosts(view),b=plan.buildings[0],wall=b.walls[0];
  ghosts.add({seq:1,type:'piece',step:'walls',kind:'wall',building:b.id,piece:{...wall,state:'ghost'}});
  assert.equal(ghosts.count(),1);check(view.scene.getObjectByName('editor-build-ghosts'));ghosts.clear();
});
const button=new Element('button');button.dataset.editorGameView='';shell.append(button);
const savedGame=new Map(),storage={getItem:k=>savedGame.get(k)??null,setItem:(k,v)=>savedGame.set(k,v)};
const gameAbort=new AbortController();
const game=mountGameView(view,shell,{storage,signal:gameAbort.signal});
await test('real_selection_and_hover_outlines_use_editor_layer_only',()=>{
  pose();view.setView('ext');const wall=view.selectionWorldBounds().find(r=>r.kind==='wall');assert.ok(wall);
  tools.select({kind:'wall',id:wall.pieceId,building:wall.buildingId});tools.setTool('move');
  view.setSelection({selected:{kind:'wall',id:wall.pieceId,building:wall.buildingId},hover:{kind:'wall',id:wall.pieceId,building:wall.buildingId}});
  const lines=[];view.scene.traverse(o=>{if(o.userData.selectionKey||o.userData.isHover!==undefined)lines.push(o);});
  assert.ok(lines.length>=2);for(const line of lines)assert.equal(line.layers.mask,1<<EDITOR_LAYER);
  const walls=[];view.scene.traverse(o=>{if(o.isMesh&&(o.userData.kind==='wall'||o.userData.snapRanges?.some(r=>r.kind==='wall')))walls.push(o);});
  assert.ok(walls.length);assert.ok(walls.some(o=>o.layers.isEnabled(0)));assert.ok(walls.every(o=>!o.layers.isEnabled(EDITOR_LAYER)));
  const yard=[];view.groups.site.traverse(o=>{if(o.isMesh)yard.push(o);});assert.ok(yard.length);assert.ok(yard.some(o=>o.layers.isEnabled(0)));assert.ok(yard.every(o=>!o.layers.isEnabled(EDITOR_LAYER)));
  view.setOrtho('top');tools.refresh();
  assert.ok(tools.handles().length,'real DOM handles are present');
});
await test('button_key_storage_and_selection_survive_game_view',()=>{
  const selected=structuredClone(tools.selectedMembers());
  ev(button,'click');assert.equal(view.gameView(),true);assert.ok(shell.classList.contains('editor-game-view'));
  assert.equal(button.getAttribute('aria-pressed'),'true');assert.equal(storage.getItem('chf.editor.gameView'),'true');
  ev(canvas,'keydown',{code:'KeyG',key:'g'});assert.equal(view.gameView(),false);assert.ok(!shell.classList.contains('editor-game-view'));
  assert.equal(button.getAttribute('aria-pressed'),'false');assert.deepEqual(tools.selectedMembers(),selected);
  const outlines=[];view.scene.traverse(o=>{if(o.userData.isHover!==undefined)outlines.push(o);});assert.ok(outlines.length,'outline returns after Game view');
  game.select(true);gameAbort.abort();
  const restored=mountGameView(view,shell,{storage,signal:abort.signal});assert.equal(view.gameView(),true);
  restored.select(false);
});
await test('game_key_ignores_fields_modifiers_repeat_and_blocked_tools',()=>{
  for(const tag of ['input','textarea','select']){const field=new Element(tag);shell.append(field);field.focus();ev(field,'keydown',{code:'KeyG',key:'g'});assert.equal(view.gameView(),false);field.remove();document.activeElement=null;}
  for(const extra of [{ctrlKey:true},{altKey:true},{metaKey:true},{shiftKey:true},{repeat:true}]){ev(canvas,'keydown',{code:'KeyG',key:'g',...extra});assert.equal(view.gameView(),false);}
  ctl.enabled=false;ev(canvas,'keydown',{code:'KeyG',key:'g'});assert.equal(view.gameView(),false);ctl.enabled=true;
});
await test('real_handle_pointer_grabs_only_outside_game_view',async()=>{
  pose();view.setOrtho('top');tools.setTool('move');tools.refresh();
  const node=shell.querySelector('.editor-handle');assert.ok(node);
  const x=parseFloat(node.style.left),y=parseFloat(node.style.top);assert.ok(Number.isFinite(x)&&Number.isFinite(y));
  assert.ok(tools.handleAt({clientX:x,clientY:y,button:0}));
  ptr('pointerdown',x,y,0);assert.ok(tools.dragging());ptr('pointerup',x,y,0);
  await Promise.resolve();view.setGameView(true);
  assert.equal(tools.handleAt({clientX:x,clientY:y,button:0}),false);
  ptr('pointerdown',x,y,0);assert.equal(tools.dragging(),false);ptr('pointerup',x,y,0);
  view.setGameView(false);view.setPerspective();
});
await test('real_dom_gizmo_hit_and_explicit_begin_are_blocked_in_game_view',async()=>{
  const {createGizmo}=await import(file('static/twin/editor/gizmo.js'));
  const localPlan={buildings:[],site:{planting:[{id:'tree',at:[0,0]}]}};
  const layer=new Element();shell.append(layer);pose();view.setOrtho('top');
  view.setCameraState({position:view.camera.position.clone().sub(ctl.target).toArray(),target:[0,0,0]});
  const gizmo=createGizmo({view,layer,getPlan:()=>localPlan,getSelection:()=>({kind:'planting',id:'tree'}),getTool:()=> 'move',op:async()=>{}});
  gizmo.draw();const marker=layer.querySelector('[data-gizmo="gizmo_move_free"]');assert.ok(marker);
  const event={clientX:parseFloat(marker.style.left),clientY:parseFloat(marker.style.top)};
  const handle=gizmo.hit(event);assert.ok(handle);assert.equal(gizmo.begin(event,handle),true);await gizmo.finish(true);
  view.setGameView(true);assert.equal(gizmo.hit(event),null);assert.equal(gizmo.begin(event,handle),false);
  view.setGameView(false);assert.ok(gizmo.hit(event));layer.remove();view.setPerspective();
});
await test('generated_ghost_meshes_and_edges_keep_editor_layer_after_rebuild',async()=>{
  const draft=structuredClone(plan);draft.buildings[0].walls[0].state='ghost';await view.rebuild(draft);
  const ghosts=[];view.scene.traverse(o=>{if(o.userData.ghost&&(o.isMesh||o.isLine)&&!o.layers.isEnabled(31))ghosts.push(o);});
  assert.ok(ghosts.length);for(const o of ghosts)assert.equal(o.layers.mask,1<<EDITOR_LAYER);
  view.setGameView(true);view.setOrtho('front');assert.ok(ghosts.every(o=>!o.layers.test(view.camera.layers)));
  view.setPerspective();assert.ok(ghosts.every(o=>!o.layers.test(view.camera.layers)));view.setGameView(false);
  await view.rebuild(plan);
});

await test('sheet_underlay_uses_editor_layer_without_changing_visible_state',()=>{
  const load=THREE.TextureLoader.prototype.load,b=plan.buildings[0],level=b.levels[0];
  THREE.TextureLoader.prototype.load=function(url,done){const texture=new THREE.Texture({width:100,height:80});done(texture);return texture;};
  try {
    view.setView(`${b.id}:${level.id}`);
    view.setSheet({buildingId:b.id,levelId:level.id,url:'test-sheet',masterSize:[100,80],reg:{scale:.1,origin_px:[0,0],offset:[0,0]}});
    const info=view.sheetInfo();assert.equal(info.ready,true);assert.equal(info.visible,true);
    let sheet;view.scene.traverse(o=>{if(o.userData.kind==='sheet')sheet=o;});assert.ok(sheet);
    assert.equal(sheet.layers.mask,1<<EDITOR_LAYER);
    view.setGameView(true);assert.deepEqual(view.sheetInfo(),info);assert.ok(!sheet.layers.test(view.camera.layers));
    view.setGameView(false);assert.deepEqual(view.sheetInfo(),info);assert.ok(sheet.layers.test(view.camera.layers));
  } finally {THREE.TextureLoader.prototype.load=load;view.setSheet(null);view.setGameView(false);view.setView('ext');}
});
await test('parking_markers_are_editor_only_and_game_view_cannot_pick_them',async()=>{
  const draft=structuredClone(plan),b=draft.buildings[0];
  b.anchors??=[];b.anchors.push({id:'test-parking',kind:'parking',host:{ground:true,at:[200,200]},width:9,depth:18});
  const show=view.showAnchors;view.showAnchors=true;
  try {
    await view.rebuild(draft);view.setView('ext');view.setOrtho('top');
    const meshes=[];view.scene.traverse(o=>{if(o.isMesh&&['parking_outline','parking_icon'].includes(o.material?.name))meshes.push(o);});
    assert.deepEqual([...new Set(meshes.map(o=>o.material.name))].sort(),['parking_icon','parking_outline']);
    for(const mesh of meshes)assert.equal(mesh.layers.mask,1<<EDITOR_LAYER);
    const row=view.selectionWorldBounds().find(r=>r.pieceId==='test-parking');assert.ok(row);
    const centre=row.box.getCenter(new THREE.Vector3()),offset=view.camera.position.clone().sub(ctl.target);
    view.setCameraState({position:centre.clone().add(offset).toArray(),target:centre.toArray()});
    const p=row.box.getCenter(new THREE.Vector3()).project(view.camera),rect=canvas.getBoundingClientRect();
    const x=rect.left+(p.x+1)*rect.width/2,y=rect.top+(1-p.y)*rect.height/2;
    assert.ok(view.pickAll(x,y).some(h=>h.id==='test-parking'),'parking marker is pickable in editor');
    view.setGameView(true);assert.ok(!view.pickAll(x,y).some(h=>h.id==='test-parking'),'parking proxy also excluded');
  } finally {view.setGameView(false);view.setPerspective();view.showAnchors=show;await view.rebuild(plan);}
});
await test('direct_game_view_toggle_renders_even_before_selection_is_initialized',async()=>{
  const fresh=await mountTwin(new Element(),{plan,kit,tier:'low',bake:false});
  fresh.looping=false;fresh.renderer3.setAnimationLoop(null);
  const renderer=fresh.renderer3,draw=renderer.render;let frames=0;
  renderer.render=function(scene,camera){if(scene===fresh.scene)frames++;return draw.call(this,scene,camera);};
  try {
    assert.ok(!fresh.looping);
    for(const on of [true,false]){const before=frames;fresh.setGameView(on);assert.ok(frames>before,`direct toggle ${on} draws`);}
  } finally {renderer.render=draw;fresh.dispose();}
});
await test('game_view_draws_deferred_yard_adoption_with_selection_style',async()=>{
  const renderer=view.renderer3,draw=renderer.render,loop=renderer.loop,looping=view.looping;let frames=0;
  view.looping=false;renderer.setAnimationLoop(null);
  renderer.render=function(scene,camera){if(scene===view.scene)frames++;return draw.call(this,scene,camera);};
  const draft=structuredClone(plan);
  draft.site.hardscape??=[];draft.site.hardscape.push({id:'game-path',kind:'path',points:[[200,200],[210,200]],width:3,material:'paving'});
  try {
    view.setSelection({selected:null,hover:null});view.setGameView(true);assert.ok(!view.looping);
    const adopted=new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>reject(Error('deferred yard did not finish')),15000);
      host.addEventListener('twinyardrebuilt',()=>{clearTimeout(timer);resolve(frames);},{once:true});
    });
    await view.rebuild(draft,{yardLater:true});assert.equal(view.yardSettling,true);
    const before=frames,after=await adopted;assert.equal(view.yardError,null);assert.ok(after>before,'adoption draws without camera input');
  } finally {renderer.render=draw;view.looping=looping;renderer.setAnimationLoop(loop);view.setGameView(false);await view.rebuild(plan);}
});
await test('game_view_multi_selection_body_press_keeps_navigation_and_propagation',()=>{
  pose();view.setView('ext');view.setOrtho('top');
  const rows=view.selectionWorldBounds().filter(r=>r.kind==='roof'),refs=rows.slice(0,2).map(r=>({kind:r.kind,pieceId:r.pieceId,buildingId:r.buildingId}));
  assert.equal(refs.length,2);tools.selectionStore.set(refs);tools.setTool('move');view.setGameView(true);
  const p=rows[0].box.getCenter(new THREE.Vector3()).project(view.camera),rect=canvas.getBoundingClientRect();
  const x=rect.left+(p.x+1)*rect.width/2,y=rect.top+(1-p.y)*rect.height/2;
  const picked=tools.pick(x,y);assert.ok(picked&&picked.kind!=='building');
  const other=refs.find(r=>r.pieceId!==picked.id||r.buildingId!==picked.building);assert.ok(other);
  tools.selectionStore.set([other,{kind:picked.kind,pieceId:picked.id,buildingId:picked.building}]);
  const capture=canvas.setPointerCapture,begin=tools.gizmo.begin;let captures=0,bubbled=0,begins=0,editorCaptures=null;
  canvas.setPointerCapture=()=>captures++;
  tools.gizmo.begin=(...args)=>{begins++;const started=begin(...args);assert.equal(started,false);return started;};
  // Observe ownership before OrbitControls' ordinary navigation capture.
  const captureListener=()=>{editorCaptures=captures;},listener=()=>bubbled++;
  canvas.addEventListener('pointerdown',captureListener,{capture:true});canvas.addEventListener('pointerdown',listener);
  try {
    ptr('pointerdown',x,y,0);
    assert.equal(begins,1,'selected body reaches the refusing group gizmo');
    assert.equal(tools.dragging(),false);assert.equal(ctl.enabled,true);assert.equal(editorCaptures,0);assert.equal(bubbled,1);
  } finally {ptr('pointerup',x,y,0);canvas.setPointerCapture=capture;tools.gizmo.begin=begin;canvas.removeEventListener('pointerdown',captureListener);canvas.removeEventListener('pointerdown',listener);view.setGameView(false);tools.select(null);view.setPerspective();}
});
await test('focused_room_device_opacity_repaints_on_direct_game_view_changes',async()=>{
  const {createDevicePlacement}=await import(file('static/twin/editor/device_placement.js'));
  const b=plan.buildings[0],room=b.rooms[0],localAbort=new AbortController();
  const link={state:()=>({available:true,areas:[{area_id:'test-area'}],rooms:[{ha_area:'test-area'}],devices:[{device_id:'test-device',kind:'light',area_id:'test-area',auto:{building:b.id,level:room.level,room:room.id,at:[0,0],z:3}}]}),setPlacement(){}};
  const placement=createDevicePlacement({view,tools:{haLink:link,selection:()=>({kind:'room',building:b.id,room:'another-room'})},library:{},getPlan:()=>plan,op:async()=>{},canEdit:()=>true,signal:localAbort.signal,prepare(){}});
  const live=view.live;view.live={draw:placement.draw};
  try {
    placement.refresh();const sprite=view.scene.getObjectByName('editor-device-markers').children[0];assert.ok(sprite);assert.equal(sprite.material.opacity,.2);
    view.setGameView(true);assert.equal(sprite.material.opacity,1);
    view.setGameView(false);assert.equal(sprite.material.opacity,.2);
  } finally {view.live=live;localAbort.abort();view.setGameView(false);}
});
await test('game_view_button_and_key_toggle_the_current_view_state',()=>{
  try {
    view.setGameView(true);ev(button,'click');assert.equal(view.gameView(),false);
    view.setGameView(true);ev(canvas,'keydown',{code:'KeyG',key:'g'});assert.equal(view.gameView(),false);
  } finally {view.setGameView(false);}
});
await test('game_view_css_keeps_status_text_beside_cancel_and_history_controls',()=>{
  const css=readFileSync(new URL(file('static/twin/editor/editor.css')),'utf8');
  const rule=css.match(/\.editor-game-view\s+:is\(([^)]+)\)/);assert.ok(rule);
  for(const id of ['draw-note','device-note','roof-note','time-chip'])assert.ok(!rule[1].includes('#'+id),id+' remains visible');
  assert.ok(rule[1].includes('.editor-handles'));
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
