"""View mode and Game view seams through real mountTwin (no browser)."""
import json
import sys
from test_twin_editor_ortho_js import BASE_DRIVER, ROOT
from twin_editor_dom import run_node

DRIVER = BASE_DRIVER.replace('const view=await mountTwin(', "location.search='?test=1&neighbourhood=1';\nconst view=await mountTwin(") + r"""
const {EDITOR_LAYER,GIZMO_LAYER,VIEW_MODES,markEditorOverlay,markGizmoOverlay}=await import(file('static/twin/view_modes.js'));
const {SOURCE_LAYER}=await import(file('static/twin/fixture_models.js'));
const {PICK_LAYER}=await import(file('static/twin/twin_generator.js'));
await test('editor_layer_is_free_and_on_by_default',()=>{
  assert.ok(![SOURCE_LAYER,PICK_LAYER,0].includes(EDITOR_LAYER));
  assert.ok(![SOURCE_LAYER,PICK_LAYER,EDITOR_LAYER,0].includes(GIZMO_LAYER));
  assert.equal(view.viewMode(),'lit');assert.equal(view.gameView(),false);
  pose();assert.ok(view.camera.layers.isEnabled(EDITOR_LAYER));assert.ok(view.camera.layers.isEnabled(0));
  assert.equal(view.camera.layers.isEnabled(GIZMO_LAYER),false,'perspective camera excludes GIZMO_LAYER');
  view.setOrtho('front');assert.ok(view.camera.layers.isEnabled(EDITOR_LAYER));
  assert.equal(view.camera.layers.isEnabled(GIZMO_LAYER),false,'ortho camera excludes GIZMO_LAYER');
  view.setPerspective();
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
const {createModeMaterials}=await import(file('static/twin/view_mode_materials.js'));
const {mountViewMode}=await import(file('static/twin/editor/view_mode.js'));
const {mountLighting}=await import(file('static/twin/editor/lighting.js'));
const {grassMaterial}=await import(file('static/twin/yard_grass.js'));
await test('each_mode_swaps_house_and_yard_keeps_overlays_and_pick_proxies_and_restores',()=>{
  pose();view.setView('ext');view.setViewMode('lit');
  const wall=view.selectionWorldBounds().find(r=>r.kind==='wall');assert.ok(wall);
  view.setSelection({selected:{kind:'wall',id:wall.pieceId,building:wall.buildingId},hover:null});
  const extraOverlayMat=new THREE.MeshBasicMaterial({color:0xff00ff,depthTest:false});
  const extraOverlay=markEditorOverlay(new THREE.Mesh(new THREE.BoxGeometry(),extraOverlayMat));
  view.scene.add(extraOverlay);
  const twinRoot=view.groups.site.parent;assert.ok(twinRoot);
  const houseMeshes=[],yardMeshes=[],overlays=[],proxies=[];
  const yardSet=new Set();view.groups.site.traverse(o=>yardSet.add(o));
  view.scene.traverse(o=>{
    if(!o.material)return;
    if(o.layers.mask===(1<<EDITOR_LAYER)||o.layers.isEnabled(EDITOR_LAYER))overlays.push([o,o.material]);
    else if(o.layers.isEnabled(PICK_LAYER))proxies.push([o,o.material]);
  });
  twinRoot.traverse(o=>{
    if(!o.isMesh||!o.material||o.layers.isEnabled(EDITOR_LAYER)||o.layers.isEnabled(PICK_LAYER)||o.layers.isEnabled(SOURCE_LAYER))return;
    const entry=[o,o.material,o.castShadow,o.receiveShadow];
    if(yardSet.has(o))yardMeshes.push(entry);else houseMeshes.push(entry);
  });
  assert.ok(houseMeshes.length>0,'house meshes present');
  assert.ok(yardMeshes.length>0,'yard meshes present');
  assert.ok(overlays.length>=2,'editor overlays present');
  assert.ok(proxies.length>0,'pick proxies present');
  try {
    // Wireframe: all house & yard meshes use wireframe MeshBasicMaterial, shadows off, overlays & proxies untouched.
    view.setViewMode('wireframe');
    for(const [o] of [...houseMeshes,...yardMeshes]){
      const mats=[].concat(o.material);
      assert.ok(mats.every(m=>m.isMeshBasicMaterial&&m.wireframe===true),'wireframe material');
      assert.equal(o.castShadow,false);assert.equal(o.receiveShadow,false);
    }
    for(const [o,m] of overlays)assert.equal(o.material,m,'overlay unchanged in wireframe');
    for(const [o,m] of proxies)assert.equal(o.material,m,'pick proxy unchanged in wireframe');
    // Clay: all house & yard meshes use neutral grey MeshStandardMaterial, shadow flags kept, overlays & proxies untouched.
    view.setViewMode('clay');
    for(const [o,,cast,receive] of [...houseMeshes,...yardMeshes]){
      const mats=[].concat(o.material);
      assert.ok(mats.every(m=>m.isMeshStandardMaterial&&m.metalness===0&&Math.abs(m.roughness-.8)<1e-6
        &&Math.abs(m.color.r-.5)<1e-3&&Math.abs(m.color.g-.5)<1e-3&&Math.abs(m.color.b-.5)<1e-3),'clay standard grey material');
      assert.equal(o.castShadow,cast);assert.equal(o.receiveShadow,receive);
    }
    for(const [o,m] of overlays)assert.equal(o.material,m,'overlay unchanged in clay');
    for(const [o,m] of proxies)assert.equal(o.material,m,'pick proxy unchanged in clay');
    // Lit wireframe: beauty pass draws originals, wireframe pass draws wireframe on layer 0, overlay pass draws layer 29, originals restored after render.
    const renderer=view.renderer3,draw=renderer.render;
    const passes=[];
    renderer.render=function(scene,camera){
      if(scene===view.scene){
        const sample=houseMeshes[0][0],mats=[].concat(sample.material);
        passes.push({
          layers:camera.layers.mask,
          wireframe:mats.every(m=>m.isMeshBasicMaterial&&m.wireframe===true),
          original:sample.material===houseMeshes[0][1],
          overlayOriginal:extraOverlay.material===extraOverlayMat,
        });
      }
      return draw.call(this,scene,camera);
    };
    try {
      view.setViewMode('litwire');
      assert.ok(passes.length>=3,'litwire renders beauty + wireframe + overlays');
      const beauty=passes[0],wire=passes[1],ov=passes[2];
      assert.equal(beauty.original,true,'beauty pass draws original lit materials');
      assert.equal(beauty.layers&(1<<EDITOR_LAYER),0,'beauty pass defers editor overlays');
      assert.equal(wire.wireframe,true,'second pass draws wireframe');
      assert.equal(wire.overlayOriginal,true,'overlays keep own material during wireframe pass');
      assert.equal(ov.layers,1<<EDITOR_LAYER,'overlay pass draws EDITOR_LAYER on top');
      assert.equal(ov.overlayOriginal,true,'overlay pass keeps original overlay material');
    } finally {renderer.render=draw;}
    for(const [o,m,cast,receive] of [...houseMeshes,...yardMeshes]){
      assert.equal(o.material,m,'litwire restores exact originals after render');
      assert.equal(o.castShadow,cast);assert.equal(o.receiveShadow,receive);
    }
    // Back to Lit: exact original material objects restored.
    view.setViewMode('lit');
    for(const [o,m,cast,receive] of [...houseMeshes,...yardMeshes]){
      assert.equal(o.material,m,'lit restores exact original material object');
      assert.equal(o.castShadow,cast);assert.equal(o.receiveShadow,receive);
    }
    for(const [o,m] of overlays)assert.equal(o.material,m);
    for(const [o,m] of proxies)assert.equal(o.material,m);
  } finally {
    extraOverlay.removeFromParent();extraOverlay.geometry.dispose();extraOverlayMat.dispose();
    view.setViewMode('lit');view.setSelection({selected:null,hover:null});
  }
});
await test('rebuild_while_in_clay_reapplies_to_new_pieces_and_restores_cleanly',async()=>{
  const draft=structuredClone(plan);
  draft.site.hardscape??=[];
  draft.site.hardscape.push({id:'clay-rebuild-path',kind:'path',points:[[190,190],[200,190]],width:4,material:'paving'});
  try {
    view.setViewMode('clay');
    await view.rebuild(draft);
    assert.equal(view.viewMode(),'clay');
    let clayCount=0;
    const twinRoot=view.groups.site.parent;
    twinRoot.traverse(o=>{
      if(!o.isMesh||!o.material||o.layers.isEnabled(EDITOR_LAYER)||o.layers.isEnabled(PICK_LAYER)||o.layers.isEnabled(SOURCE_LAYER))return;
      for(const m of [].concat(o.material)){assert.equal(m.name,'mode:clay','new rebuilt mesh gets clay');clayCount++;}
    });
    assert.ok(clayCount>0);
    view.setViewMode('lit');
    view.scene.traverse(o=>{
      for(const m of [].concat(o.material||[]))assert.notEqual(m.name,'mode:clay','back to lit leaves no clay materials');
    });
  } finally {view.setViewMode('lit');await view.rebuild(plan);}
});
await test('clay_cutout_keeps_alpha_test_texture_side_glass_water_and_grass_hooks',()=>{
  const root=new THREE.Group(),alphaMap=new THREE.Texture(),leafMap=new THREE.Texture();
  const fenceSrc=new THREE.MeshStandardMaterial({color:'#445566',alphaMap,alphaTest:.5,side:THREE.DoubleSide});
  const leafSrc=new THREE.MeshStandardMaterial({color:'#228833',map:leafMap,alphaTest:.45,side:THREE.DoubleSide});
  const glassSrc=new THREE.MeshStandardMaterial({name:'glass',color:'#aaccee',transparent:true,opacity:.3,depthWrite:false,side:THREE.FrontSide});
  const waterSrc=new THREE.MeshStandardMaterial({name:'water',color:'#2299cc',transparent:true,opacity:.5,depthWrite:false,side:THREE.DoubleSide});
  waterSrc.userData.waterSurface={};
  const lawnBase=new THREE.MeshStandardMaterial({color:'#337722'});
  const bladesSrc=grassMaterial(lawnBase);
  const overlaySrc=new THREE.MeshBasicMaterial({color:'#52ccff',depthTest:false});
  const pickSrc=new THREE.MeshBasicMaterial();
  const geom=new THREE.BoxGeometry();
  const fence=new THREE.Mesh(geom,fenceSrc),leaf=new THREE.Mesh(geom,leafSrc),glass=new THREE.Mesh(geom,glassSrc);
  const water=new THREE.Mesh(geom,waterSrc),blades=new THREE.Mesh(geom,bladesSrc);
  const overlay=markEditorOverlay(new THREE.Mesh(geom,overlaySrc));
  const proxy=new THREE.Mesh(geom,pickSrc);proxy.layers.set(PICK_LAYER);
  fence.castShadow=fence.receiveShadow=true;
  root.add(fence,leaf,glass,water,blades,overlay,proxy);
  const modes=createModeMaterials();
  try {
    modes.apply(root,'clay');
    assert.equal(fence.material.alphaTest,.5);assert.equal(fence.material.alphaMap,alphaMap);assert.equal(fence.material.side,THREE.DoubleSide);assert.equal(fence.material.map,null);
    assert.equal(leaf.material.alphaTest,.45);assert.equal(leaf.material.map,leafMap);assert.equal(leaf.material.side,THREE.DoubleSide);
    const leafShader={uniforms:{},vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader};
    leaf.material.onBeforeCompile(leafShader,{});
    assert.ok(leafShader.fragmentShader.includes('diffuseColor.a *= texture2D( map, vMapUv ).a;'),'cutout map keeps alpha only');
    assert.ok(!leafShader.fragmentShader.includes('#include <map_fragment>'),'no RGB texture tint in clay');
    // Water and glass become opaque grey clay, sharing per-side clay materials.
    assert.equal(glass.material.transparent,false);assert.equal(glass.material.opacity,1);assert.equal(glass.material.depthWrite,true);
    assert.equal(water.material.transparent,false);assert.equal(water.material.opacity,1);assert.equal(water.material.depthWrite,true);
    assert.equal(water.material.side,THREE.DoubleSide);
    assert.equal(fence.castShadow,true);assert.equal(fence.receiveShadow,true);
    // Grass blades compile vertex blade displacement without colour tinting.
    const grassClayShader={uniforms:{},vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader};
    blades.material.onBeforeCompile(grassClayShader,{});
    assert.ok(grassClayShader.vertexShader.includes('grassScale'),'clay grass keeps blade geometry');
    assert.ok(!grassClayShader.fragmentShader.includes('grassTint'),'clay grass drops green tint');
    // Overlays and pick proxies untouched.
    assert.equal(overlay.material,overlaySrc);assert.equal(proxy.material,pickSrc);
    // Wireframe grass hook compiles against MeshBasicMaterial without normal chunk.
    modes.apply(root,'wireframe');
    assert.equal(fence.material.wireframe,true);assert.equal(fence.material.side,THREE.DoubleSide);
    assert.equal(fence.castShadow,false);assert.equal(fence.receiveShadow,false);
    const grassWireShader={uniforms:{},vertexShader:THREE.ShaderLib.basic.vertexShader,fragmentShader:THREE.ShaderLib.basic.fragmentShader};
    blades.material.onBeforeCompile(grassWireShader,{});
    assert.ok(grassWireShader.vertexShader.includes('grassScale'),'wireframe grass keeps blade geometry');
    // The basic shader only includes beginnormal_vertex with an env map or
    // skinning, so the field placement must sit outside it.
    const wireMain=grassWireShader.vertexShader.slice(grassWireShader.vertexShader.indexOf('void main() {'));
    assert.ok(wireMain.indexOf('uvec2 grassCellId')>=0&&wireMain.indexOf('uvec2 grassCellId')<wireMain.indexOf('#if'),'wireframe grass places clumps before any conditional chunk');
    assert.equal(overlay.material,overlaySrc);assert.equal(proxy.material,pickSrc);
    // Restore returns exact original material objects and shadow flags.
    modes.restore();
    for(const [mesh,src] of [[fence,fenceSrc],[leaf,leafSrc],[glass,glassSrc],[water,waterSrc],[blades,bladesSrc],[overlay,overlaySrc],[proxy,pickSrc]]){
      assert.equal(mesh.material,src);
    }
    assert.equal(fence.castShadow,true);assert.equal(fence.receiveShadow,true);
  } finally {
    modes.dispose();geom.dispose();alphaMap.dispose();leafMap.dispose();
    for(const m of [fenceSrc,leafSrc,glassSrc,waterSrc,lawnBase,bladesSrc,overlaySrc,pickSrc])m.dispose();
  }
});
await test('mode_row_buttons_storage_remount_migration_and_lighting_drops_unlit',()=>{
  const makeModeHost=()=>{
    const h=new Element();
    for(const m of VIEW_MODES){const b=new Element('button');b.dataset.editorMode=m;h.append(b);}
    return h;
  };
  const makeLightHost=()=>{
    const h=new Element();
    for(const l of ['day','night','now','live']){const b=new Element('button');b.dataset.editorLighting=l;h.append(b);}
    return h;
  };
  const data=new Map(),store={getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,v)};
  const localAbort=new AbortController();
  const modeHost=makeModeHost(),lightHost=makeLightHost();
  const vm=mountViewMode(view,modeHost,{storage:store,signal:localAbort.signal});
  assert.equal(vm.choice(),'lit');assert.equal(view.viewMode(),'lit');
  for(const mode of ['unlit','wireframe','litwire','clay','lit']){
    ev(modeHost.querySelector(`[data-editor-mode="${mode}"]`),'click');
    assert.equal(view.viewMode(),mode);
    assert.equal(store.getItem('chf.editor.viewMode'),mode);
    for(const btn of modeHost.querySelectorAll('[data-editor-mode]')){
      assert.equal(btn.getAttribute('aria-pressed'),String(btn.dataset.editorMode===mode));
    }
  }
  // Remount restores persisted mode.
  ev(modeHost.querySelector('[data-editor-mode="clay"]'),'click');
  localAbort.abort();
  const remountAbort=new AbortController(),modeHost2=makeModeHost();
  const vm2=mountViewMode(view,modeHost2,{storage:store,signal:remountAbort.signal});
  assert.equal(vm2.choice(),'clay');assert.equal(view.viewMode(),'clay');
  assert.equal(modeHost2.querySelector('[data-editor-mode="clay"]').getAttribute('aria-pressed'),'true');
  remountAbort.abort();
  // Migration: saved chf.editor.lighting === 'unlit' moves to chf.editor.viewMode = 'unlit' and lighting = 'day'.
  const migData=new Map([['chf.editor.lighting','unlit']]);
  const migStore={getItem:k=>migData.get(k)??null,setItem:(k,v)=>migData.set(k,v)};
  const migAbort=new AbortController();
  const origSetUnlit=view.setUnlit;let lightingUnlitCalls=0;
  const migMode=mountViewMode(view,makeModeHost(),{storage:migStore,signal:migAbort.signal});
  assert.equal(migMode.choice(),'unlit');assert.equal(view.viewMode(),'unlit');assert.equal(view.state.unlit,true);
  assert.equal(migStore.getItem('chf.editor.viewMode'),'unlit');assert.equal(migStore.getItem('chf.editor.lighting'),'day');
  // Lighting never calls setUnlit and has no unlit option.
  view.setUnlit=(...args)=>{lightingUnlitCalls++;return origSetUnlit.apply(view,args);};
  try {
    const migLight=mountLighting(view,lightHost,{storage:migStore,signal:migAbort.signal});
    assert.equal(migLight.choice(),'day');assert.equal(view.state.unlit,true);
    for(const l of ['night','now','live','day'])ev(lightHost.querySelector(`[data-editor-lighting="${l}"]`),'click');
    migLight.select('unlit');
    assert.equal(migLight.choice(),'day');
    // Even without prior migration, saved 'unlit' in lighting storage falls back to 'day' and never touches setUnlit.
    const legacyStore={getItem:k=>k==='chf.editor.lighting'?'unlit':null,setItem(){}};
    const legacyLight=mountLighting(view,makeLightHost(),{storage:legacyStore,signal:migAbort.signal});
    assert.equal(legacyLight.choice(),'day');
    assert.equal(lightingUnlitCalls,0,'lighting.js never calls setUnlit');
  } finally {view.setUnlit=origSetUnlit;migAbort.abort();view.setViewMode('lit');}
});
await test('game_view_with_every_mode_hides_overlays_and_keeps_mode',()=>{
  const overlay=markEditorOverlay(new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshBasicMaterial()));
  view.scene.add(overlay);
  try {
    for(const mode of VIEW_MODES){
      view.setViewMode(mode);
      view.setGameView(true);
      assert.equal(view.viewMode(),mode,`mode ${mode} kept in Game view`);
      assert.ok(!overlay.layers.test(view.camera.layers),`overlay hidden in ${mode} perspective`);
      view.setOrtho('top');
      assert.equal(view.viewMode(),mode,`mode ${mode} kept in ortho Game view`);
      assert.ok(!overlay.layers.test(view.camera.layers),`overlay hidden in ${mode} ortho`);
      view.setPerspective();
      view.setGameView(false);
      assert.equal(view.viewMode(),mode,`mode ${mode} kept leaving Game view`);
      assert.ok(overlay.layers.test(view.camera.layers),`overlay returns in ${mode}`);
    }
  } finally {overlay.removeFromParent();overlay.geometry.dispose();overlay.material.dispose();view.setGameView(false);view.setViewMode('lit');}
});
const {createUnlit}=await import(file('static/twin/unlit.js'));
for (const mode of ['unlit','clay']) await test(mode+'_plant_cards_sample_only_the_leafy_atlas_half',async()=>{
  const {installPlantWind}=await import(file('static/twin/sky/wind.js'));
  const root=new THREE.Scene(),geometry=new THREE.PlaneGeometry(),map=new THREE.Texture();
  const unlit=createUnlit(),modes=createModeMaterials(),wind=installPlantWind(root);
  const materials=[],cards=[];
  for(const atlas of [undefined,0,1,2]){
    const source=new THREE.MeshStandardMaterial({map,alphaTest:.45});
    if(atlas!==undefined)source.userData.seasonCardAtlas=atlas;
    materials.push(source,source.clone());
  }
  const hook={key:()=> 'existing-hook',hook:shader=>{shader.uniforms.existing={value:1};}};
  const styled=materials[4].clone();
  Object.assign(styled,{transparent:true,opacity:.3,depthWrite:false});
  Object.assign(styled.userData,{styledFade:true,plantWind:'leaves'});
  const hooked=mode==='clay'?['clayHook']:['unlitHook','waterUnlit'];
  for(const name of hooked){
    const source=styled.clone();
    Object.defineProperty(source.userData,name,{value:hook});
    materials.push(source);
  }
  try{
    for(const source of materials){
      const card=new THREE.InstancedMesh(geometry,source,1);
      cards.push(card);root.add(card);
    }
    if(mode==='unlit')unlit.apply(root);else modes.apply(root,mode);
    wind.prepare();
    const keys=cards.map(({material},index)=>{
      const shader={...THREE.ShaderLib[mode==='clay'?'standard':'matcap'],uniforms:{}};
      material.onBeforeCompile(shader,{});
      const atlas=materials[index].userData.seasonCardAtlas>0;
      assert.equal(/#include <uv_vertex>\s*#ifdef USE_MAP\s*vMapUv\.x \*= 0\.5;\s*#endif/.test(shader.vertexShader),atlas,
        'atlas '+materials[index].userData.seasonCardAtlas+' uses leafy UVs');
      assert.equal(material.map,map);assert.equal(material.alphaTest,.45);
      if(mode==='clay'){
        assert.ok(shader.fragmentShader.includes('diffuseColor.a *= texture2D( map, vMapUv ).a;'));
        assert.ok(!shader.fragmentShader.includes('#include <map_fragment>'));
      }
      if(index>=8){
        assert.equal(shader.uniforms.existing.value,1);
        assert.equal(shader.uniforms.plantWind,wind.uniforms.plantWind);
        assert.ok(shader.vertexShader.includes('plantFrame=modelMatrix*instanceMatrix;'));
        assert.equal(material.opacity,.3);assert.equal(material.depthWrite,false);
      }
      return material.customProgramCacheKey();
    });
    assert.equal(new Set(keys.slice(0,4)).size,1);
    assert.equal(new Set(keys.slice(4,8)).size,1);
    assert.notEqual(keys[0],keys[4]);
    assert.deepEqual(map.repeat.toArray(),[1,1]);assert.deepEqual(map.offset.toArray(),[0,0]);
  }finally{
    wind.dispose();unlit.dispose();modes.dispose();materials.forEach(m=>m.dispose());geometry.dispose();map.dispose();
  }
});
await test('unlit_skips_protected_layers_and_keeps_ordinary_conversion',()=>{
  const geom=new THREE.BoxGeometry();
  const makeStd=color=>new THREE.MeshStandardMaterial({color});
  const editorMat=makeStd(0x112233),sourceMat=makeStd(0x223344),pickMat=makeStd(0x334455);
  const comboEditorMat=makeStd(0x445566),comboSourceMat=makeStd(0x556677),comboPickMat=makeStd(0x667788);
  const arrMatA=makeStd(0x778899),arrMatB=makeStd(0x8899aa),protectedArr=[arrMatA,arrMatB];
  const ordinaryMat=makeStd(0x99aabb),ordArrA=makeStd(0xaabbcc),ordArrB=makeStd(0xbbccdd),ordinaryArr=[ordArrA,ordArrB];
  const makeMesh=(mat,configure)=>{
    const m=new THREE.Mesh(geom,mat);
    m.castShadow=true;m.receiveShadow=true;
    configure(m);
    return m;
  };
  const editorMesh=makeMesh(editorMat,m=>m.layers.set(EDITOR_LAYER));
  const sourceMesh=makeMesh(sourceMat,m=>m.layers.set(SOURCE_LAYER));
  const pickMesh=makeMesh(pickMat,m=>m.layers.set(PICK_LAYER));
  const comboEditorMesh=makeMesh(comboEditorMat,m=>{m.layers.set(0);m.layers.enable(EDITOR_LAYER);});
  const comboSourceMesh=makeMesh(comboSourceMat,m=>{m.layers.set(0);m.layers.enable(SOURCE_LAYER);});
  const comboPickMesh=makeMesh(comboPickMat,m=>{m.layers.set(0);m.layers.enable(PICK_LAYER);});
  const protectedArrMesh=makeMesh(protectedArr,m=>{m.layers.set(0);m.layers.enable(EDITOR_LAYER);});
  const ordinaryMesh=makeMesh(ordinaryMat,m=>m.layers.set(0));
  const ordinaryArrMesh=makeMesh(ordinaryArr,m=>m.layers.set(0));
  const protectedEntries=[
    [editorMesh,editorMat,'EDITOR_LAYER'],
    [sourceMesh,sourceMat,'SOURCE_LAYER'],
    [pickMesh,pickMat,'PICK_LAYER'],
    [comboEditorMesh,comboEditorMat,'layer0+EDITOR_LAYER'],
    [comboSourceMesh,comboSourceMat,'layer0+SOURCE_LAYER'],
    [comboPickMesh,comboPickMat,'layer0+PICK_LAYER'],
    [protectedArrMesh,protectedArr,'protected array'],
  ];
  // 1. Direct createUnlit() check.
  const isolated=new THREE.Group();
  isolated.add(...protectedEntries.map(([m])=>m),ordinaryMesh,ordinaryArrMesh);
  const unlit=createUnlit();
  try {
    unlit.apply(isolated);
    for(const [mesh,mat,label] of protectedEntries){
      assert.equal(mesh.material,mat,`unlit keeps identity on ${label}`);
      assert.equal(mesh.castShadow,true,`unlit keeps castShadow on ${label}`);
      assert.equal(mesh.receiveShadow,true,`unlit keeps receiveShadow on ${label}`);
      assert.equal(unlit.sourceOf(mesh),null,`unlit does not record ${label}`);
    }
    assert.equal(protectedArrMesh.material[0],arrMatA);
    assert.equal(protectedArrMesh.material[1],arrMatB);
    assert.equal(ordinaryMesh.material.isMeshMatcapMaterial,true,'ordinary mesh converts in unlit');
    assert.equal(ordinaryMesh.castShadow,false);assert.equal(ordinaryMesh.receiveShadow,false);
    assert.ok(Array.isArray(ordinaryArrMesh.material)&&ordinaryArrMesh.material.every(m=>m.isMeshMatcapMaterial),'ordinary array converts in unlit');
    unlit.restore();
    assert.equal(ordinaryMesh.material,ordinaryMat);
    assert.equal(ordinaryMesh.castShadow,true);assert.equal(ordinaryMesh.receiveShadow,true);
    assert.equal(ordinaryArrMesh.material,ordinaryArr);
  } finally {unlit.dispose();}
  // 2. Mounted view.setViewMode('unlit') check (exercises twin_view.js apply paths).
  const twinRoot=view.groups.site.parent;assert.ok(twinRoot);
  twinRoot.add(isolated);
  try {
    view.setViewMode('unlit');
    for(const [mesh,mat,label] of protectedEntries){
      assert.equal(mesh.material,mat,`mounted unlit keeps identity on ${label}`);
      assert.equal(mesh.castShadow,true,`mounted unlit keeps castShadow on ${label}`);
      assert.equal(mesh.receiveShadow,true,`mounted unlit keeps receiveShadow on ${label}`);
    }
    assert.equal(ordinaryMesh.material.isMeshMatcapMaterial,true,'mounted ordinary mesh converts in unlit');
    assert.ok(Array.isArray(ordinaryArrMesh.material)&&ordinaryArrMesh.material.every(m=>m.isMeshMatcapMaterial),'mounted ordinary array converts in unlit');
    view.setViewMode('lit');
    assert.equal(ordinaryMesh.material,ordinaryMat);
    assert.equal(ordinaryArrMesh.material,ordinaryArr);
    for(const [mesh,mat] of protectedEntries)assert.equal(mesh.material,mat);
  } finally {
    view.setViewMode('lit');
    isolated.removeFromParent();geom.dispose();
    for(const m of [editorMat,sourceMat,pickMat,comboEditorMat,comboSourceMat,comboPickMat,arrMatA,arrMatB,ordinaryMat,ordArrA,ordArrB])m.dispose();
  }
});
await test('replace_model_material_works_during_clay_wireframe_and_unlit',()=>{
  const twinRoot=view.groups.site.parent;assert.ok(twinRoot);
  const group=new THREE.Group(),geom=new THREE.BoxGeometry();
  const texA=new THREE.Texture(),texB=new THREE.Texture();
  const origPlain=new THREE.MeshStandardMaterial({color:0x8899aa});
  const origCutout=new THREE.MeshStandardMaterial({color:0x228833,map:texA,alphaTest:.5,side:THREE.DoubleSide});
  const origUniform=new THREE.MeshStandardMaterial({color:0x336699});
  origUniform.uniforms={drive:{value:1}};
  const origArr0=new THREE.MeshStandardMaterial({color:0x445566}),origArr1=new THREE.MeshStandardMaterial({color:0x556677});
  const origArr=[origArr0,origArr1];
  const plainMesh=new THREE.Mesh(geom,origPlain);
  const siblingMesh=new THREE.Mesh(geom,origPlain);
  const cutoutMesh=new THREE.Mesh(geom,origCutout);
  const uniformMesh=new THREE.Mesh(geom,origUniform);
  const arrayMesh=new THREE.Mesh(geom,origArr);
  group.add(plainMesh,siblingMesh,cutoutMesh,uniformMesh,arrayMesh);
  twinRoot.add(group);
  try {
    for(const mode of ['clay','wireframe','unlit']){
      const warmPlain=origPlain.clone();
      const warmCutout=new THREE.MeshStandardMaterial({color:0x339944,map:texB,alphaTest:.4,side:THREE.DoubleSide});
      const warmUniform=new THREE.MeshStandardMaterial({color:0x336699});
      warmUniform.uniforms={drive:{value:2}};
      const warmArr0=origArr0.clone(),warmArr1=origArr1.clone(),warmArr=[warmArr0,warmArr1];
      const staleMat=new THREE.MeshStandardMaterial({color:0x111111});
      const checkModePresentation=(isWarm)=>{
        if(mode==='clay'){
          assert.equal(plainMesh.material.name,'mode:clay');
          assert.equal(cutoutMesh.material.name,'mode:clay');
          assert.equal(cutoutMesh.material.map,isWarm?texB:texA);
          assert.equal(cutoutMesh.material.alphaTest,isWarm?.4:.5);
          assert.equal(uniformMesh.material.name,'mode:clay');
          assert.equal(uniformMesh.material.uniforms,isWarm?warmUniform.uniforms:origUniform.uniforms);
          assert.ok(Array.isArray(arrayMesh.material)&&arrayMesh.material.every(m=>m.name==='mode:clay'));
        } else if(mode==='wireframe'){
          assert.equal(plainMesh.material.name,'mode:wireframe');
          assert.equal(cutoutMesh.material.name,'mode:wireframe');
          assert.equal(uniformMesh.material.name,'mode:wireframe');
          assert.equal(uniformMesh.material.uniforms,isWarm?warmUniform.uniforms:origUniform.uniforms);
          assert.ok(Array.isArray(arrayMesh.material)&&arrayMesh.material.every(m=>m.name==='mode:wireframe'));
        } else {
          assert.equal(plainMesh.material.isMeshMatcapMaterial,true);
          assert.equal(plainMesh.material.userData.unlitSource,isWarm?warmPlain:origPlain);
          assert.equal(cutoutMesh.material.isMeshMatcapMaterial,true);
          assert.equal(cutoutMesh.material.map,isWarm?texB:texA);
          assert.equal(uniformMesh.material.isMeshMatcapMaterial,true);
          assert.equal(uniformMesh.material.uniforms,isWarm?warmUniform.uniforms:origUniform.uniforms);
          assert.ok(Array.isArray(arrayMesh.material)&&arrayMesh.material.every(m=>m.isMeshMatcapMaterial));
        }
      };
      try {
        view.setViewMode(mode);
        assert.equal(view.modelMaterial(plainMesh),origPlain,`${mode}: modelMaterial unwraps plain`);
        assert.equal(view.modelMaterial(cutoutMesh),origCutout,`${mode}: modelMaterial unwraps cutout`);
        assert.equal(view.modelMaterial(uniformMesh),origUniform,`${mode}: modelMaterial unwraps uniform`);
        assert.equal(view.modelMaterial(arrayMesh),origArr,`${mode}: modelMaterial unwraps array`);
        // Passing the displayed replacement or a wrong expected material must fail without disturbing the swap.
        const displayedBefore=plainMesh.material;
        assert.equal(view.replaceModelMaterial(plainMesh,displayedBefore,warmPlain),false,`${mode}: rejects displayed material as expected`);
        assert.equal(view.replaceModelMaterial(plainMesh,staleMat,warmPlain),false,`${mode}: rejects unrelated expected`);
        assert.equal(plainMesh.material,displayedBefore);
        assert.equal(view.modelMaterial(plainMesh),origPlain);
        // Spy on shared / sibling replacement disposal.
        const sharedCandidate=plainMesh.material,siblingDisplayed=siblingMesh.material,origCutoutDisplayed=cutoutMesh.material;
        let sharedDisposed=0,siblingDisposed=0,origCutoutDisposed=0;
        const onShared=()=>sharedDisposed++,onSibling=()=>siblingDisposed++,onOrigCutout=()=>origCutoutDisposed++;
        sharedCandidate.addEventListener('dispose',onShared);
        siblingDisplayed.addEventListener('dispose',onSibling);
        origCutoutDisplayed.addEventListener('dispose',onOrigCutout);
        try {
          // Install in mode.
          assert.equal(view.replaceModelMaterial(plainMesh,origPlain,warmPlain),true,`${mode}: install plain`);
          assert.equal(view.replaceModelMaterial(cutoutMesh,origCutout,warmCutout),true,`${mode}: install cutout`);
          assert.equal(view.replaceModelMaterial(uniformMesh,origUniform,warmUniform),true,`${mode}: install uniform`);
          assert.equal(view.replaceModelMaterial(arrayMesh,origArr,warmArr),true,`${mode}: install array`);
          assert.equal(view.modelMaterial(plainMesh),warmPlain);
          assert.equal(view.modelMaterial(cutoutMesh),warmCutout);
          assert.equal(view.modelMaterial(uniformMesh),warmUniform);
          assert.equal(view.modelMaterial(arrayMesh),warmArr);
          checkModePresentation(true);
          // Return to Lit: installed replacements survive with exact identity.
          view.setViewMode('lit');
          assert.equal(plainMesh.material,warmPlain,`${mode}->lit keeps installed plain`);
          assert.equal(cutoutMesh.material,warmCutout,`${mode}->lit keeps installed cutout`);
          assert.equal(uniformMesh.material,warmUniform,`${mode}->lit keeps installed uniform`);
          assert.equal(arrayMesh.material,warmArr,`${mode}->lit keeps installed array`);
          assert.equal(siblingMesh.material,origPlain,`${mode}->lit keeps sibling untouched`);
          // Re-enter mode, remove via replaceModelMaterial, dispose temporary warm clones, check no shared disposal.
          view.setViewMode(mode);
          assert.equal(view.modelMaterial(plainMesh),warmPlain);
          assert.equal(view.replaceModelMaterial(plainMesh,warmPlain,origPlain),true,`${mode}: remove plain`);
          assert.equal(view.replaceModelMaterial(cutoutMesh,warmCutout,origCutout),true,`${mode}: remove cutout`);
          assert.equal(view.replaceModelMaterial(uniformMesh,warmUniform,origUniform),true,`${mode}: remove uniform`);
          assert.equal(view.replaceModelMaterial(arrayMesh,warmArr,origArr),true,`${mode}: remove array`);
          checkModePresentation(false);
          for(const m of [warmPlain,warmCutout,warmUniform,warmArr0,warmArr1])m.dispose();
          assert.equal(sharedDisposed,0,`${mode}: disposing warm clone must not dispose shared mode material`);
          assert.equal(siblingDisposed,0,`${mode}: disposing warm clone must not dispose sibling material`);
          assert.equal(origCutoutDisposed,0,`${mode}: disposing warm clone must not dispose orig cutout replacement`);
          // Return to Lit: exact originals restored.
          view.setViewMode('lit');
          assert.equal(plainMesh.material,origPlain,`${mode} remove->lit restores orig plain`);
          assert.equal(cutoutMesh.material,origCutout,`${mode} remove->lit restores orig cutout`);
          assert.equal(uniformMesh.material,origUniform,`${mode} remove->lit restores orig uniform`);
          assert.equal(arrayMesh.material,origArr,`${mode} remove->lit restores orig array`);
        } finally {
          sharedCandidate.removeEventListener('dispose',onShared);
          siblingDisplayed.removeEventListener('dispose',onSibling);
          origCutoutDisplayed.removeEventListener('dispose',onOrigCutout);
        }
      } finally {
        for(const m of [warmPlain,warmCutout,warmUniform,warmArr0,warmArr1,staleMat])m.dispose();
      }
    }
  } finally {
    view.setViewMode('lit');
    group.removeFromParent();geom.dispose();texA.dispose();texB.dispose();
    for(const m of [origPlain,origCutout,origUniform,origArr0,origArr1])m.dispose();
  }
});
await test('wireframe_hides_distant_ground_skirt_during_draw_and_keeps_sampled_terrain',()=>{
  pose();view.setView('ext');view.setViewMode('lit');
  const skirts=[],sampled=[];
  view.groups.site.traverse(o=>{
    if(!o.isMesh)return;
    if(o.userData?.distantGround)skirts.push(o);
    else if(o.userData?.terrain)sampled.push(o);
  });
  assert.ok(skirts.length>0,'distant ground continuation skirt is tagged');
  assert.ok(sampled.length>0,'sampled terrain grid is present');
  assert.ok(skirts.every(o=>o.visible),'skirt visible outside wireframe');
  assert.ok(sampled.every(o=>o.visible),'sampled terrain visible outside wireframe');
  const renderer=view.renderer3,draw=renderer.render;
  const snapshots=[];
  renderer.render=function(scene,camera){
    if(scene===view.scene){
      snapshots.push({
        mode:view.viewMode(),
        skirtsVisible:skirts.map(o=>o.visible),
        sampledVisible:sampled.map(o=>o.visible),
      });
    }
    return draw.call(this,scene,camera);
  };
  try {
    view.setViewMode('wireframe');
    const wf=snapshots.filter(s=>s.mode==='wireframe');
    assert.ok(wf.length>0,'wireframe draw recorded');
    for(const snap of wf){
      assert.ok(snap.skirtsVisible.every(v=>v===false),'distant ground skirt hidden during wireframe draw');
      assert.ok(snap.sampledVisible.every(v=>v===true),'sampled terrain grid stays visible in wireframe');
    }
    assert.ok(skirts.every(o=>o.visible),'distant ground skirt restored after wireframe draw');
    snapshots.length=0;
    for(const mode of ['clay','unlit','lit']){
      view.setViewMode(mode);
      const draws=snapshots.filter(s=>s.mode===mode);
      assert.ok(draws.length>0,`${mode} draw recorded`);
      for(const snap of draws)assert.ok(snap.skirtsVisible.every(v=>v===true),`${mode} keeps distant ground skirt visible`);
    }
    // Restores even if render throws during wireframe.
    view.setViewMode('wireframe');
    renderer.render=function(scene,camera){if(scene===view.scene)throw new Error('forced draw error');return draw.call(this,scene,camera);};
    assert.throws(()=>view.render(),/forced draw error/);
    assert.ok(skirts.every(o=>o.visible),'distant ground skirt restored in finally on throw');
  } finally {renderer.render=draw;view.setViewMode('lit');}
});
await test('gizmo_pass_runs_after_post_and_litwire_overlay_and_skips_game_view',async()=>{
  const savedSearch=location.search,origProtoCompile=Renderer.prototype.compileAsync;
  const compiledTargets=[];
  Renderer.prototype.compileAsync=async function(target,eye,targetScene=null){compiledTargets.push({target,rt:this.getRenderTarget(),targetScene});return target;};
  location.search='?test=1&tier=high';
  const highShell=new Element('main');highShell.className='editor-shell';document.body.append(highShell);
  const highHost=new Element();highShell.append(highHost);
  const highView=await mountTwin(highHost,{plan,kit,tier:'high',bake:false,preserveCamera:true});
  location.search=savedSearch;
  highView.looping=false;highView.renderer3.setAnimationLoop(null);
  assert.ok(highView.post,'high tier mounts post composer');
  const gizmoMat=new THREE.MeshBasicMaterial({color:0xe5483b,transparent:true,depthTest:false,depthWrite:false,fog:false,toneMapped:false});
  const gizmoMesh=markGizmoOverlay(new THREE.Mesh(new THREE.BoxGeometry(),gizmoMat));
  gizmoMesh.name='editor-gizmo3d';
  const overlayMat=new THREE.MeshBasicMaterial({color:0x52ccff,depthTest:false});
  const overlayMesh=markEditorOverlay(new THREE.Mesh(new THREE.BoxGeometry(),overlayMat));
  highView.scene.add(gizmoMesh,overlayMesh);
  const renderer=highView.renderer3,origRender=renderer.render,origClearDepth=renderer.clearDepth,origPostRender=highView.post.render;
  const origCompile=renderer.compileAsync;
  const trace=[];
  highView.post.render=function(...args){
    trace.push({kind:'post:begin'});
    const out=origPostRender.apply(this,args);
    trace.push({kind:'post:end'});
    return out;
  };
  renderer.clearDepth=function(){
    trace.push({kind:'clearDepth',target:this.getRenderTarget(),autoClear:this.autoClear});
    return origClearDepth.call(this);
  };
  renderer.render=function(scene,camera){
    if(scene===highView.scene){
      const callsAdded=camera.layers.mask===(1<<GIZMO_LAYER)?7:11;
      const trisAdded=camera.layers.mask===(1<<GIZMO_LAYER)?70:110;
      trace.push({
        kind:'render',
        layers:camera.layers.mask,
        hasGizmo:(camera.layers.mask&(1<<GIZMO_LAYER))!==0,
        hasEditor:(camera.layers.mask&(1<<EDITOR_LAYER))!==0,
        target:this.getRenderTarget(),
        autoClear:this.autoClear,
        bg:scene.background,
        fog:scene.fog,
        shadows:this.shadowMap.enabled,
        override:!!scene.overrideMaterial,
      });
      this.info.render.calls+=callsAdded;
      this.info.render.triangles+=trisAdded;
    }
    return origRender.call(this,scene,camera);
  };
  try {
    const flush=async()=>{for(let i=0;i<6;i++)await Promise.resolve();};
    // 1. Lit with post: composer runs with GIZMO_LAYER excluded, then clearDepth + GIZMO_LAYER screen pass.
    await flush();
    trace.length=0;
    highView.setViewMode('lit');highView.render();
    const postBegin=trace.findIndex(e=>e.kind==='post:begin');
    const postEnd=trace.findIndex(e=>e.kind==='post:end');
    const gizmoClear=trace.findIndex((e,i)=>i>postEnd&&e.kind==='clearDepth');
    const gizmoDraw=trace.findIndex((e,i)=>i>postEnd&&e.kind==='render'&&e.layers===(1<<GIZMO_LAYER));
    assert.ok(postBegin>=0&&postEnd>postBegin,'post composer ran in lit');
    assert.ok(trace.slice(postBegin,postEnd).every(e=>e.kind!=='render'||!e.hasGizmo),'no post/beauty/AO pass sees GIZMO_LAYER');
    assert.ok(gizmoClear>postEnd,'depth clear runs after composer OutputPass');
    assert.ok(gizmoDraw>gizmoClear,'gizmo pass runs after depth clear');
    assert.equal(trace[gizmoDraw].target,null,'gizmo pass renders straight to screen');
    assert.equal(trace[gizmoDraw].autoClear,false,'gizmo pass preserves colour buffer');
    assert.equal(trace[gizmoDraw].bg,null,'gizmo pass clears scene.background so skybox does not overwrite');
    assert.equal(trace[gizmoDraw].fog,null,'gizmo pass clears scene.fog so program key matches targetScene:null warm-up');
    assert.equal(trace[gizmoDraw].shadows,false,'gizmo pass disables shadowMap');
    assert.equal(highView.camera.layers.isEnabled(GIZMO_LAYER),false,'camera layers restored after render');
    assert.equal(highView.renderer3.autoClear,true,'renderer autoClear restored');
    assert.ok(highView.stats().drawCalls>=7,'frame meter drawCalls includes gizmo pass');

    // 2. Lit-wire with post: post -> wire -> EDITOR_LAYER overlay -> clearDepth -> GIZMO_LAYER screen pass.
    trace.length=0;
    highView.setViewMode('litwire');await flush();
    if(!trace.length)highView.render();
    const lwPostEnd=trace.findIndex(e=>e.kind==='post:end');
    const lwEditor=trace.findIndex((e,i)=>i>lwPostEnd&&e.kind==='render'&&e.layers===(1<<EDITOR_LAYER));
    const lwClear=trace.findIndex((e,i)=>i>lwEditor&&e.kind==='clearDepth');
    const lwGizmo=trace.findIndex((e,i)=>i>lwClear&&e.kind==='render'&&e.layers===(1<<GIZMO_LAYER));
    assert.ok(lwPostEnd>=0&&lwEditor>lwPostEnd,'litwire overlay runs after post');
    assert.ok(trace.slice(0,lwEditor+1).every(e=>e.kind!=='render'||!e.hasGizmo),'beauty, wire, and editor overlay exclude GIZMO_LAYER');
    assert.ok(lwClear>lwEditor&&lwGizmo>lwClear,'gizmo pass runs after litwire overlay pass');
    assert.equal(trace[lwGizmo].target,null,'litwire gizmo pass renders to screen');

    // 3. Clay, Unlit, Wireframe, and Ortho: all exclude GIZMO_LAYER from main render and draw it in the final screen pass.
    for(const [label,fn] of [
      ['clay',async()=>{highView.setViewMode('clay');await flush();if(!trace.length)highView.render();}],
      ['unlit',async()=>{highView.setViewMode('unlit');await flush();if(!trace.length)highView.render();}],
      ['wireframe',async()=>{highView.setViewMode('wireframe');await flush();if(!trace.length)highView.render();}],
      ['ortho-lit',async()=>{highView.setViewMode('lit');await flush();trace.length=0;highView.setOrtho('top');}],
    ]){
      trace.length=0;await fn();
      const renders=trace.filter(e=>e.kind==='render');
      assert.ok(renders.length>=2,`${label} has main render plus final gizmo render`);
      assert.equal(renders.at(-1).layers,1<<GIZMO_LAYER,`${label} last render is GIZMO_LAYER`);
      assert.equal(renders.at(-1).target,null,`${label} gizmo renders to screen`);
      assert.ok(renders.slice(0,-1).every(e=>!e.hasGizmo),`${label} earlier renders exclude GIZMO_LAYER`);
    }
    highView.setPerspective();

    // 4. Game view skips the gizmo pass in lit, litwire, clay, unlit, wireframe, and ortho.
    highView.setGameView(true);
    for(const mode of VIEW_MODES){
      trace.length=0;highView.setViewMode(mode);await flush();highView.render();
      assert.ok(trace.every(e=>e.kind!=='render'||!e.hasGizmo),`Game view skips gizmo pass in ${mode}`);
      assert.ok(trace.every(e=>e.kind!=='clearDepth'),`Game view skips gizmo depth clear in ${mode}`);
    }
    highView.setOrtho('top');trace.length=0;highView.render();
    assert.ok(trace.every(e=>e.kind!=='render'||!e.hasGizmo),'Game view ortho skips gizmo pass');
    highView.setPerspective();highView.setGameView(false);

    // 5. No gizmo attached -> no gizmo pass or clearDepth.
    gizmoMesh.removeFromParent();
    trace.length=0;highView.setViewMode('lit');highView.render();
    assert.ok(trace.every(e=>e.kind!=='render'||!e.hasGizmo),'no gizmo pass when detached');
    assert.ok(trace.every(e=>e.kind!=='clearDepth'),'no clearDepth when gizmo detached');

    // 6. Mode material swaps leave GIZMO_LAYER untouched.
    highView.scene.add(gizmoMesh);
    for(const mode of ['wireframe','clay','unlit']){
      highView.setViewMode(mode);
      assert.equal(gizmoMesh.material,gizmoMat,`${mode} leaves GIZMO_LAYER material untouched`);
    }
    highView.setViewMode('lit');
    // 7. compileModelMaterials honours { renderTarget: null } even when post.target is active.
    assert.ok(highView.post.target,'post target exists in high tier');
    const savedTarget=renderer.getRenderTarget();
    try {
      const sentinelTarget=highView.post.target;
      renderer.setRenderTarget(sentinelTarget);
      compiledTargets.length=0;
      await highView.compileModelMaterials(gizmoMesh,{renderTarget:null,targetScene:null});
      assert.equal(compiledTargets.length,1,'compileAsync called for screen-target gizmo warm-up');
      assert.equal(compiledTargets[0].rt,null,'gizmo warm-up compiles against renderTarget null (screen)');
      assert.equal(compiledTargets[0].targetScene,null,'gizmo warm-up compiles with targetScene null (no scene lights)');
      assert.equal(renderer.getRenderTarget(),sentinelTarget,'compileModelMaterials restores previous render target');
      compiledTargets.length=0;
      await highView.compileModelMaterials(overlayMesh);
      assert.equal(compiledTargets[0].rt,highView.post.target,'default warm-up still targets post.target');
      assert.equal(compiledTargets[0].targetScene,highView.scene,'default warm-up still uses view.scene');
    } finally {renderer.setRenderTarget(savedTarget);}
  } finally {
    location.search=savedSearch;
    if(origProtoCompile===undefined)delete Renderer.prototype.compileAsync;else Renderer.prototype.compileAsync=origProtoCompile;
    renderer.render=origRender;renderer.clearDepth=origClearDepth;highView.post.render=origPostRender;renderer.compileAsync=origCompile;
    gizmoMesh.removeFromParent();gizmoMesh.geometry.dispose();gizmoMat.dispose();
    overlayMesh.removeFromParent();overlayMesh.geometry.dispose();overlayMat.dispose();
    highView.dispose();highShell.remove();
  }
});
await test('neighbourhood_mount_auto_stage_environment_modes_and_fallback',async()=>{
 const previousFetch=globalThis.fetch,plan=structuredClone(view.plan);
 plan.site={...plan.site,lot:[[-30,-30],[30,-30],[30,30],[-30,30]]};
 await view.rebuild(plan);await view.setStage({radius:120,radius_override:null});
 const bytes=Buffer.alloc(201*201*2);
 const payload={status:'ready',version:2,style:{name:'Demo',source:'plan',stamp:'style-1'},stamp:'mode-test',fetched_at:'2026-12-11T00:00:00Z',missing:[],radius_ft:1100,
  frame:{bearing_deg:0,bearing_source:'default',anchor:'geocode',shift_ft:[0,0]},
  ground:{origin:[-1200,-1200],step_ft:12,cols:201,rows:201,heights_b64:bytes.toString('base64')},
  roads:[{id:'road',cls:'street',width_ft:26,points:[[-300,-100],[300,-100]]}],houses:[],cover:[]};
 try {
  globalThis.fetch=async(url,...args)=>String(url).includes('/neighbourhood')?Response.json(payload):previousFetch(url,...args);
  assert.equal(await view.reloadNeighbourhood(),true);
  await view.neighbourhood.setStage(view.stage,{plan:view.plan});
  assert.equal(view.stage.radius,450);assert.equal(view.stage.neighbourhood,true);
  assert.equal(view.neighbourhood.group.parent,view.scene);view.setViewMode('lit');view.render();
  // The renderer double has no render hooks; execute the scene's real per-pass
  // callback just as WebGLRenderer does (no manual material binding).
  view.scene.onBeforeRender(view.renderer3,view.scene,view.camera);
  const mesh=view.neighbourhood.group.children[0],key=mesh.material.customProgramCacheKey();
  assert.match(key,/stage-haze-1/);assert.match(key,/cloud-shadow-1/);assert.match(key,/weather-surface-solid-1/);
  view.scene.onBeforeRender(view.renderer3,view.scene,view.camera);assert.equal(mesh.material.customProgramCacheKey(),key,'per-pass walk does not bind twice');
  const {atlasMesh}=await import(file('static/twin/bake/atlas.js'));mesh.userData.merged=true;assert.equal(atlasMesh(mesh),false,'noBake wins even if scenery is accidentally batched');
  for(const mode of ['wireframe','clay','lit','unlit']){view.setViewMode(mode);view.render();assert.equal(view.neighbourhood.group.visible,!['wireframe','clay'].includes(mode));}
  await view.setStage({radius:220,radius_override:220});assert.equal(view.stage.radius,220,'override wins over the map default');
  payload.status='none';assert.equal(await view.reloadNeighbourhood(),false);assert.equal(view.stage.neighbourhood,false);assert.equal(view.neighbourhood.group.parent,null);
  view.setViewMode('lit');
 } finally {globalThis.fetch=previousFetch;}
});
assert.equal(ops.length,0);abort.abort();view.dispose();finish();
"""

def check_editor_and_viewer_templates():
    """Render /house/editor and /house/twin via TestClient and verify Mode/Lighting DOM."""
    from fastapi.testclient import TestClient
    import main as app_main
    client = TestClient(app_main.app)
    ed = client.get('/house/editor')
    assert ed.status_code == 200, ed.status_code
    html = ed.text
    assert 'id="editor-mode"' in html
    assert html.index('id="editor-mode"') < html.index('id="editor-lighting"')
    assert 'id="editor-mode-help"' in html
    for mode in ('lit', 'unlit', 'wireframe', 'litwire', 'clay'):
        assert f'data-editor-mode="{mode}"' in html, f'missing mode {mode}'
    assert 'data-editor-lighting="unlit"' not in html
    for lighting in ('day', 'night', 'now', 'live'):
        assert f'data-editor-lighting="{lighting}"' in html, f'missing lighting {lighting}'
    tw = client.get('/house/twin')
    assert tw.status_code == 200, tw.status_code
    assert 'data-editor-mode' not in tw.text
    print('  ok   editor_and_viewer_rendered_html_have_mode_row_without_touching_viewer')


if __name__ == '__main__':
    check_editor_and_viewer_templates()
    from services.twin_model_bridge import assemble, flatten
    fixture = json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8'))
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    code, out = run_node(DRIVER, {'root': ROOT.as_posix(), 'flat': flatten(assemble(fixture)[0]), 'kit': kit}, timeout=240)
    print(out)
    sys.exit(code or 0)
