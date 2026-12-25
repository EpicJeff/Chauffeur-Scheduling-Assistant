"""Run the neutral scene exporter with an invented room and placed assets."""
from test_twin_baked_layout_js import run

SCRIPT = r"""
const {bakedAtlas} = await baked('layout');
const {modelCopies, placePoints, bindPoints} = await baked('model_points');
const {exportScene} = await baked('scene_export');
const root = new THREE.Group();
const plan = {buildings: [], site: {furniture: []}};
const floor = new THREE.Mesh(new THREE.PlaneGeometry(4, 4).rotateX(-Math.PI / 2),
    new THREE.MeshStandardMaterial({color: 0xffffff, map: new THREE.Texture()}));
floor.userData.merged = true;
root.add(floor);
const rug = new THREE.PlaneGeometry(1, .6);
rug.userData.bakeExcluded = true;
const copiesById = new Map();
for (const id of ['b', 'a', 'glass', 'robot']) {
    const material = new THREE.MeshStandardMaterial({color: 0xffffff});
    const mesh = new THREE.Mesh(rug, material);
    if (id === 'glass') material.name = 'glass';
    if (id === 'robot') mesh.userData.mobileRobot = true;
    Object.assign(mesh.userData, {kind: 'furniture', pieceId: id});
    root.add(mesh);
    copiesById.set(id, mesh);
    plan.site.furniture.push({id, kind: 'rug', at: [0, 0]});
}
const post = new THREE.Mesh(new THREE.BoxGeometry(.3, .3, .3), new THREE.MeshStandardMaterial());
root.add(post);
const atlas = bakedAtlas(root, plan);
const lamps = [{device: 'lamp', absolute: true, at: [0, 0, 5], on: false, color: 'blue'},
    {device: 'area', color: 'green', emitters: [{shape: 'point', position: [0, 1, 0],
        range: 10, output_lm: 250, output_fraction: 1}]}];
let pauses = 0;
async function bake(readTexture = () => [.2, .4, .6]) {
    const copies = await modelCopies(root, plan);
    const points = placePoints(copies, {page: 1024, pages: atlas.room.pages});
    const result = await exportScene({root, atlas, copies, points, lamps, plan, textureAverage: readTexture,
        pause: async () => { pauses++; }});
    return {copies, points, ...result};
}
const {scene, buffers, copies, points} = await bake();
assert.deepEqual(await bake(), {scene, buffers, copies, points});
assert.ok(pauses > 0);
assert.match(scene.inputs, /^[0-9a-f]{32}$/);
assert.deepEqual(scene.groups.map(group => group.name), ['receivers', 'covers', 'models', 'blockers']);
assert.ok(scene.groups[0].count > 0);
assert.ok(scene.groups[2].count > 0);
assert.equal(scene.groups[3].count, 12);
assert.deepEqual(scene.skipped, {glass: 1, robot: 1});
assert.deepEqual(scene.materials[0].rgb, [.2, .4, .6]);
assert.equal(buffers.pos.length, scene.triangles * 9);
assert.equal(buffers.nor.length, scene.triangles * 9);
assert.equal(buffers.uv.length, scene.triangles * 6);
assert.equal(buffers.chart.length, scene.triangles * 2);
assert.ok(buffers.mat instanceof Uint16Array);
assert.ok(buffers.point instanceof Int32Array);
const binding = bindPoints(copies, points.models);
let corner = scene.groups[2].first * 3;
assert.ok(buffers.point.slice(0, corner).every(number => number === -1));
for (const copy of copies) for (const {geometry} of copy.meshes) {
    const attr = geometry.attributes.bakedPoint;
    for (let i = 0; i < (geometry.index?.count ?? attr.count); i++, corner++) {
        assert.equal(buffers.point[corner], binding.get(copy.id) + attr.getX(geometry.index?.getX(i) ?? i));
    }
}
assert.ok(buffers.point.slice(corner).every(number => number === -1));
root.children.reverse();
lamps.reverse();
lamps[1].on = true;
lamps[1].color = 'red';
const reordered = await bake();
assert.deepEqual(reordered.scene, scene);
assert.deepEqual(reordered.buffers, buffers);
copiesById.get('b').position.z = .75;
const moved = await bake();
assert.notEqual(moved.scene.inputs, scene.inputs);
assert.equal(moved.scene.layout, scene.layout);
assert.equal(moved.scene.models[0].hash, scene.models[0].hash);
assert.notEqual(moved.scene.models[1].hash, scene.models[1].hash);
assert.deepEqual(moved.scene.lamps, scene.lamps);
const nearlySame = await bake(() => [.200001, .400001, .600001]);
assert.equal(nearlySame.scene.inputs, moved.scene.inputs);
lamps[0].emitters[0].output_lm *= 2;
assert.notEqual((await bake()).scene.inputs, moved.scene.inputs);
lamps[0].emitters[0].output_lm /= 2;
const unread = await bake(() => { throw new Error('texture unreadable'); });
assert.ok(unread.scene.problems.length);
assert.deepEqual(unread.scene.materials[0].rgb, [1, 1, 1]);
assert.notEqual(unread.scene.inputs, moved.scene.inputs);
console.log('Neutral scene groups, model points, sorted lamps and texture fallback passed.');
"""

if __name__ == '__main__':
    run(SCRIPT)
