"""Screen-height thresholds and hysteresis with the real Three camera and LOD."""
import sys

from twin_live_node_rig import run

DRIVER = r"""
const {addPlantCardLevels, plantCardDistance, handPlantHeight, handPlantLodGroups} =
  await import(file('static/twin/plant_card_lod.js'));
const near = (a, b) => assert.ok(Math.abs(a - b) < .001, `${a} != ${b}`);
near(plantCardDistance(25, .08, 38), 453.783);
near(plantCardDistance(25, .16, 38), 226.891);
near(plantCardDistance(25, .08, 90), 156.25);
near(handPlantHeight({height: 3, scale: 2, scale_axes: [1, 1.5, 1]}), 9);
const camera = new THREE.PerspectiveCamera(38), ft = .3048;
let cell = new THREE.LOD();
const mesh = new THREE.Group(), card = new THREE.Group();
addPlantCardLevels(cell, mesh, card, [3, 25, 6], 'high');
const at = feet => {
  camera.position.x = feet * ft;
  camera.updateMatrixWorld(true);
  cell.update(camera);
  return card.visible;
};
assert.equal(at(200), false);
assert.equal(at(430), false);
assert.equal(at(600), true);
assert.equal(at(430), true);
assert.equal(at(400), false);
camera.fov = 90;
assert.equal(at(200), true);
camera.zoom = 2;
assert.equal(at(200), false);
addPlantCardLevels(cell = new THREE.LOD(), mesh, card, [3], 'high');
camera.fov = 38; camera.zoom = 1;
const ortho = new THREE.OrthographicCamera(-1, 1, 1, -1);
const frameAt = feet => 2 * feet * ft * Math.tan(38 * Math.PI / 360);
const inFrameAt = feet => {
  ortho.zoom = 2 / frameAt(feet);
  cell.update(ortho);
  return card.visible;
};
for (const tier of ['high', 'medium']) {
  addPlantCardLevels(cell = new THREE.LOD(), mesh, card, [3], tier);
  assert.equal(at(119), false);
  assert.equal(at(133), true);
  assert.equal(at(109), true);
  assert.equal(at(107), false);
  camera.zoom = 2;
  assert.equal(at(239), false);
  assert.equal(at(242), true);
  camera.zoom = 1;
  assert.equal(inFrameAt(107), false);
  assert.equal(inFrameAt(119), false);
  assert.equal(inFrameAt(133), true);
  assert.equal(inFrameAt(109), true);
  assert.equal(inFrameAt(107), false);
  addPlantCardLevels(cell = new THREE.LOD(), mesh, card, [25], tier);
  const threshold = plantCardDistance(25, tier === 'high' ? .08 : .16, 38);
  for (const update of [at, inFrameAt]) {
    assert.equal(update(threshold * .99), false);
    assert.equal(update(threshold * 1.01), true);
    assert.equal(update(threshold * .95), true);
    assert.equal(update(threshold * .89), false);
  }
}
const tree = {p:{height:25}, meshes:[{geometry:new THREE.BoxGeometry()}]};
const shrubs = Array.from({length: 10}, () => ({p:{height:3}, meshes:tree.meshes}));
assert.deepEqual(handPlantLodGroups([tree, ...shrubs]), [[tree], shrubs]);
assert.deepEqual(handPlantLodGroups([tree, {p:{height:3}, meshes:[]}]).length, 1);
"""

if __name__ == '__main__':
    sys.exit(run(DRIVER, {}))
