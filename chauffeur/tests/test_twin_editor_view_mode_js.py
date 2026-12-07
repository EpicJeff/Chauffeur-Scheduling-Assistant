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
