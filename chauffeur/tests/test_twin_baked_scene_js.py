"""Run the neutral scene exporter with an invented room and placed assets."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_twin_baked_layout_js import run
from services.twin_library import kit

SCRIPT = r"""
const {readPoints} = await baked('point_reader');
const {bakedAtlas} = await baked('layout');
const {modelCopies, placePoints, applyPoints, frontCorner} = await baked('model_points');
const {applyObjectMaterials} = await import(file('static/twin/objects.js'));
const {captureBakeMaterials} = await import(file('static/twin/bake/source.js'));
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
    if (id === 'b') mesh.scale.x = -1;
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
const {scene, buffers, copies, points, pointFile} = await bake();
const repeat = await bake();
assert.deepEqual([repeat.scene, repeat.buffers, repeat.points, repeat.pointFile], [scene, buffers, points, pointFile]);
assert.equal(scene.points.bytes, pointFile.length);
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
const bound = await applyPoints(root, plan, await readPoints(pointFile, scene.points.raw), points.models);
assert.deepEqual(bound.unlit, []);
let corner = scene.groups[2].first * 3;
assert.ok(buffers.point.slice(0, corner).every(number => number === -1));
for (const copy of bound.lit) for (const {geometry, matrix} of copy.parts) {
    const attr = geometry.attributes.bakedPoint;
    const mirrored = matrix.determinant() < 0;
    for (let i = 0; i < (geometry.index?.count ?? attr.count); i++, corner++) {
        const offset = frontCorner(i, mirrored);
        const vertex = geometry.index?.getX(offset) ?? offset;
        assert.equal(buffers.point[corner], attr.getX(vertex));
        const world = new THREE.Vector3().fromBufferAttribute(geometry.attributes.position, vertex).applyMatrix4(matrix);
        assert.ok(world.distanceTo(new THREE.Vector3().fromArray(buffers.pos, corner * 3)) < .00001);
    }
}
// The old export wrote the node's buffer order directly into world space.
const mirror = copiesById.get('b');
const rawFace = [0, 1, 2].map(i => new THREE.Vector3()
    .fromBufferAttribute(mirror.geometry.attributes.position, mirror.geometry.index.getX(i)).applyMatrix4(mirror.matrixWorld));
const rawNormal = new THREE.Vector3().fromBufferAttribute(mirror.geometry.attributes.normal, mirror.geometry.index.getX(0))
    .applyNormalMatrix(new THREE.Matrix3().getNormalMatrix(mirror.matrixWorld));
assert.ok(rawFace[1].sub(rawFace[0]).cross(rawFace[2].sub(rawFace[0])).dot(rawNormal) < 0);
const modelGroup = scene.groups[2];
for (let i = modelGroup.first; i < modelGroup.first + modelGroup.count; i++) {
    const a = new THREE.Vector3().fromArray(buffers.pos, i * 9);
    const b = new THREE.Vector3().fromArray(buffers.pos, i * 9 + 3);
    const c = new THREE.Vector3().fromArray(buffers.pos, i * 9 + 6);
    const n = new THREE.Vector3().fromArray(buffers.nor, i * 9);
    assert.ok(b.sub(a).cross(c.sub(a)).dot(n) > 0, 'World-space model triangle faces its normal');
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
assert.deepEqual(moved.scene.models, scene.models);
assert.equal(moved.copies[0].hash, copies[0].hash);
assert.notEqual(moved.copies[1].hash, copies[1].hash);
assert.deepEqual(moved.scene.lamps, scene.lamps);
const lampOutput = lamps[0].emitters[0].output_lm;
lamps[0].emitters[0].output_lm += 1e-8;
post.position.x += 1e-8;
assert.equal((await bake()).scene.inputs, moved.scene.inputs);
lamps[0].emitters[0].output_lm = lampOutput;
post.position.x = 0;
const nearlySame = await bake(() => [.200001, .400001, .600001]);
assert.equal(nearlySame.scene.inputs, moved.scene.inputs);
lamps[0].emitters[0].output_lm *= 2;
assert.notEqual((await bake()).scene.inputs, moved.scene.inputs);
lamps[0].emitters[0].output_lm /= 2;
const unread = await bake(() => { throw new Error('texture unreadable'); });
assert.ok(unread.scene.problems.length);
assert.deepEqual(unread.scene.materials[0].rgb, [1, 1, 1]);
assert.notEqual(unread.scene.inputs, moved.scene.inputs);
plan.site.furniture.push({id: 'missing', kind: 'table', at: [0, 0]},
    {id: 'absent-mower', kind: 'mower', object_kind: 'mower', at: [0, 0]});
plan.buildings.push({id: 'house', walls: [{id: 'ghost-wall', state: 'ghost'}],
    items: [{id: 'ghost-chair', kind: 'chair', state: 'ghost', at: [0, 0]}],
    openings: [{id: 'window', wall: 'ghost-wall', model: 'window'}]});
const placeholder = new THREE.Mesh(rug, new THREE.MeshStandardMaterial());
placeholder.userData = {kind: 'furniture', pieceId: 'missing', pendingImport: true};
root.add(placeholder);
const missing = await bake();
assert.deepEqual(missing.scene.problems, [{copy: 'furniture:missing', reason: 'Model missing from the scene'}]);
const changedShape = rug.attributes.position;
changedShape.setX(0, changedShape.getX(0) + .01);
changedShape.needsUpdate = true;
assert.notEqual((await bake()).scene.inputs, missing.scene.inputs);

for (const glow of [['shade'], []]) {
    const lamp = new THREE.Group();
    lamp.userData = {kind: 'furniture', pieceId: 'placed-lamp'};
    for (const partKey of ['shade', 'base']) {
        const geometry = new THREE.PlaneGeometry(.1, .1);
        geometry.userData.bakeExcluded = true;
        const part = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial());
        part.userData.partKey = partKey;
        lamp.add(part);
    }
    const piece = {id: 'placed-lamp', kind: 'lamp', at: [0, 0], object_kind: 'lamp', light_entity: 'light.test'};
    applyObjectMaterials(lamp, piece, {record: {glow}});
    root.add(lamp);
    plan.site.furniture.push(piece);
    captureBakeMaterials(root);
    const authored = await bake();
    assert.equal(authored.copies.find(copy => copy.id === 'furniture:placed-lamp')?.meshes.length ?? 0, glow.length);
    for (const [intensity, colour] of [[1, 0x55ffaa], [0, 0xcc4444], [2, 0x5555ff]]) {
        for (const {material} of lamp.children) if (material.userData.objectLight) {
            material.emissive.setHex(colour);
            material.emissiveIntensity = intensity;
        }
        captureBakeMaterials(root);
        const live = await bake();
        assert.equal(live.scene.inputs, authored.scene.inputs);
        assert.deepEqual(live.scene.groups, authored.scene.groups);
        assert.deepEqual(live.scene.problems, authored.scene.problems);
        assert.deepEqual(live.pointFile, authored.pointFile);
    }
    root.remove(lamp);
    plan.site.furniture.pop();
}

const vertexMaterial = new THREE.MeshStandardMaterial({color: new THREE.Color(.5, .75, .25), vertexColors: true});
const docks = new THREE.Group();
const dockPlan = {buildings: [{id: 'house', levels: [{id: 'L1', elevation: 0}], items: []}]};
for (const [id, rgb, moving] of [['dock-a', [1, 0, 0]], ['dock-b', [0, 1, 0]], ['body', [0, 0, 1], true]]) {
    const group = new THREE.Group();
    group.userData = {twinRobot: true, mobileRobot: !!moving, kind: 'item', buildingId: 'house', pieceId: id};
    const geometry = new THREE.BufferGeometry();
    // Two triangles with a 1:2 area ratio. The smaller one has blue vertices.
    geometry.setAttribute('position', new THREE.Float32BufferAttribute([
        0,0,0, .1,0,0, 0,.1,0, 0,0,0, .2,0,0, 0,.1,0], 3));
    geometry.setAttribute('color', new THREE.Float32BufferAttribute([
        0,0,1, 0,0,1, 0,0,1, ...rgb, ...rgb, ...rgb], 3));
    group.add(new THREE.Group());
    group.children[0].add(new THREE.Mesh(geometry, vertexMaterial));
    docks.add(group);
    dockPlan.buildings[0].items.push({id, asset: id, at: [0, 0], level: 'L1',
        object_kind: moving ? 'robot_vacuum' : 'cleaner_dock'});
}
const dockCopies = await modelCopies(docks, dockPlan);
assert.deepEqual(dockCopies.map(copy => copy.id), ['item:house:dock-a', 'item:house:dock-b']);
assert.deepEqual(dockCopies.missing, []);
assert.equal(dockCopies.skipped.robot, 1);
const dockExport = await exportScene({root: docks, atlas: bakedAtlas(docks, dockPlan), copies: dockCopies,
    points: placePoints(dockCopies, {page: 1024}), lamps: [], plan: dockPlan});
assert.deepEqual(dockExport.scene.groups.slice(2).map(group => group.count), [4, 0]);
assert.deepEqual(dockExport.scene.materials.map(m => m.rgb.map(v => +v.toFixed(6))),
    [[.333333, 0, .083333], [0, .5, .083333]]);

const fixed = new THREE.Mesh(new THREE.PlaneGeometry(.1, .1),
    new THREE.MeshStandardMaterial({emissive: 0x884422, emissiveIntensity: 1}));
fixed.geometry.userData.bakeExcluded = true;
fixed.userData = {kind: 'furniture', pieceId: 'authored-glow'};
root.add(fixed);
plan.site.furniture.push({id: 'authored-glow', kind: 'lamp', at: [0, 0]});
captureBakeMaterials(root);
const authoredGlow = await bake();
fixed.material.emissiveIntensity = 0;
captureBakeMaterials(root);
assert.equal((await bake()).scene.inputs, authoredGlow.scene.inputs);
assert.ok(!authoredGlow.scene.models.some(model => model.id === 'furniture:authored-glow'));
assert.ok(!authoredGlow.scene.problems.some(problem => problem.copy === 'furniture:authored-glow'));
// Use the real lamp builder and visibility hook on two batched copies.
const {buildFixtureModels, SOURCE_LAYER} = await import(file('static/twin/fixture_models.js'));
const {createPieceVisibility} = await import(file('static/twin/twin_visibility.js'));
const fixture = {id: 'one', shape: 'model', model: 'lamp', at: [0, 0, 4]};
const fixturePlan = {light_fixtures: {'light.test': [fixture, {...fixture, id: 'two', at: [4, 0, 4]}]}};
const lampsBuilt = buildFixtureModels(fixturePlan, {}, 'low', {load: async () => {
    const group = new THREE.Group();
    for (const key of ['base', 'shade']) {
        const mesh = new THREE.Mesh(new THREE.BoxGeometry(.01, .01, .01).translate(key === 'base' ? 0 : .05, 0, 0), new THREE.MeshStandardMaterial());
        mesh.userData.partKey = key;
        group.add(mesh);
    }
    return group;
}});
await lampsBuilt.ready;
const lampCopies = await modelCopies(lampsBuilt.group, fixturePlan);
let sources = 0;
lampsBuilt.group.traverse(node => { if (node.isMesh && node.layers.isEnabled(SOURCE_LAYER)) sources++; });
assert.ok(sources > 0);
assert.deepEqual(lampCopies.map(copy => copy.meshes.length), [2, 2]);
const lampPoints = placePoints(lampCopies, {page: 1024});
const {packPoints, compressPoints} = await baked('point_map');
const lampRaw = packPoints(lampCopies, lampPoints);
const savedLamps = await readPoints(await compressPoints(lampRaw), lampRaw.length);
const pieceVisibility = createPieceVisibility();
const hiddenPart = lampCopies.find(copy => copy.id === 'fixture:one').meshes[0].part;
const batch = hiddenPart.node.geometry.attributes.position.array;
const originalPositions = batch.slice();
pieceVisibility.set(['fixture:one'], []);
pieceVisibility.apply(lampsBuilt.group);
assert.notDeepEqual(batch, originalPositions, 'Hiding the lamp collapses its batch range');
const collapsed = await applyPoints(lampsBuilt.group, fixturePlan, savedLamps, lampPoints.models);
assert.deepEqual(collapsed.unlit.map(copy => copy.id), ['fixture:one']);
assert.deepEqual(collapsed.lit.map(copy => copy.id), ['fixture:two']);
pieceVisibility.restore();
assert.equal((await applyPoints(lampsBuilt.group, fixturePlan, savedLamps, lampPoints.models)).lit.length, 2);
pieceVisibility.apply(lampsBuilt.group);
pieceVisibility.restore();
const lampExport = await exportScene({root: lampsBuilt.group, atlas: bakedAtlas(lampsBuilt.group, fixturePlan),
    copies: lampCopies, points: lampPoints, lamps: [], plan: fixturePlan});
assert.deepEqual(lampExport.scene.groups.slice(2).map(group => group.count), [48, 0]);

// The real yard builder draws a proposed piece like a settled one, so it is lit, not a blocker.
registerHooks({resolve(spec, ctx, next) {
    return spec === '@dgreenheck/ez-tree' ? {url: file('static/vendor/ez-tree/ez-tree.es.js'), shortCircuit: true} : next(spec, ctx);
}});
const element = () => ({style: {}, addEventListener() {}, removeEventListener() {}, getContext: () => null});
globalThis.document ||= {createElementNS: element, createElement: element};
const {buildYard} = await import(file('static/twin/twin_yard.js'));
const yardGroups = [];
for (const state of ['settled', 'ghost']) {
    const yardPlan = {buildings: [], site: {furniture: [
        {id: 'chair', object_kind: 'furniture', asset: 'builtin-mower', at: [3, 4], state}]}};
    const built = await buildYard(yardPlan, input.kit, 'low', {viewing: true});
    const yard = built.isObject3D ? built : built.root || built.group;
    await built.ready;
    const yardCopies = await modelCopies(yard, yardPlan);
    assert.deepEqual(yardCopies.map(copy => copy.id), ['furniture:chair'], state);
    const out = await exportScene({root: yard, atlas: bakedAtlas(yard, yardPlan), copies: yardCopies,
        points: placePoints(yardCopies, {page: 1024}), lamps: [], plan: yardPlan});
    yardGroups.push(out.scene.groups.map(group => [group.name, group.count]));
}
assert.deepEqual(yardGroups[1], yardGroups[0]);

console.log('Neutral scene groups, model points, sorted lamps and texture fallback passed.');
"""

if __name__ == '__main__':
    run(SCRIPT, {'kit': {**kit('modern_farmhouse'), 'manifest': {}}})
