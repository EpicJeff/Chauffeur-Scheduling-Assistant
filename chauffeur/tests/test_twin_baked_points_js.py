"""Model subdivision, point identity, and page allocation in Node."""
from test_twin_baked_layout_js import run

SCRIPT = r"""
const {splitLongEdges, pointsOf, modelCopies, placePoints, bindPoints, pointTexel} = await baked('model_points');
const rug = new THREE.PlaneGeometry(2, 1);
const original = rug.index.count;
const split = splitLongEdges(rug, 1);
assert.equal(rug.index.count, original);
assert.ok(split.index.count > original);
const p = split.attributes.position;
const edges = new Map();
for (let i = 0; i < split.index.count; i += 3) {
    const face = [0, 1, 2].map(k => new THREE.Vector3().fromBufferAttribute(p, split.index.getX(i + k)));
    face.forEach((a, k) => {
        const b = face[(k + 1) % 3];
        assert.ok(a.distanceTo(b) <= .3048);
        if (Math.abs(a.x) === 1 && a.x === b.x || Math.abs(a.y) === .5 && a.y === b.y) return;
        const key = [a.toArray().join(), b.toArray().join()].sort().join('/');
        edges.set(key, (edges.get(key) || 0) + 1);
    });
}
assert.ok([...edges.values()].every(count => count === 2));
assert.equal(splitLongEdges(split, 1), split);
assert.ok(splitLongEdges(rug, 2).index.count > split.index.count);
assert.equal(split.attributes.uv.itemSize, 2);
const ranged = rug.clone();
ranged.addGroup(0, 3, 0);
ranged.addGroup(3, 3, 1);
ranged.setDrawRange(3, 3);
const sub = splitLongEdges(ranged, 1);
assert.equal(sub.drawRange.start, sub.groups[1].start);
assert.equal(sub.drawRange.count, sub.groups[1].count);
assert.equal(sub.groups[0].count + sub.groups[1].count, sub.index.count);

const close = new THREE.BufferGeometry();
close.setAttribute('position', new THREE.Float32BufferAttribute([.00049, 0, 0, .00051, 0, 0, .0005, 0, 0], 3));
close.setAttribute('normal', new THREE.Float32BufferAttribute([0, 1, 0, .17, .985, 0, 0, -1, 0], 3));
assert.deepEqual([...pointsOf(close).index], [0, 0, 1]);

const root = new THREE.Group(), plan = {site: {furniture: []}};
rug.userData.bakeExcluded = true;
for (const id of ['z', 'b', 'a']) {
    const mesh = new THREE.Mesh(rug, new THREE.MeshStandardMaterial());
    mesh.userData = {kind: 'furniture', pieceId: id};
    if (id === 'z') mesh.scale.setScalar(2);
    root.add(mesh);
    plan.site.furniture.push({id, kind: 'rug', at: [0, 0]});
}
const copies = modelCopies(root, plan);
const placed = placePoints(copies, {page: 16, pages: 3});
assert.deepEqual(placed.models.map(m => m.id), ['furniture:a', 'furniture:b', 'furniture:z']);
assert.equal(placed.models[0].hash, placed.models[1].hash);
assert.equal(copies[0].meshes[0].geometry, copies[1].meshes[0].geometry);
assert.ok(placed.models[2].count > placed.models[1].count);
assert.equal(placed.vertexPages, 2);
assert.deepEqual(pointTexel(256, {page: 16, pages: 3}), {page: 4, x: 0, y: 0});
const large = placePoints([{id: 'a', count: 1024 ** 2, hash: placed.models[0].hash},
    {id: 'b', count: 1, hash: placed.models[1].hash}], {page: 1024, pages: 3});
assert.equal(large.vertexPages, 2);
assert.deepEqual(pointTexel(large.models[1].first, {page: 1024, pages: 3}), {page: 4, x: 0, y: 0});
const starts = bindPoints(copies, placed.models);
assert.equal(starts.get('furniture:a'), 0);
assert.ok(rug.attributes.bakedPoint === undefined);
assert.ok(copies[0].meshes[0].geometry.attributes.bakedPoint.array instanceof Uint32Array);
root.children.reverse();
plan.site.furniture.reverse();
assert.deepEqual(placePoints(modelCopies(root, plan), {page: 16, pages: 3}), placed);
root.children.find(mesh => mesh.userData.pieceId === 'b').position.x = .00000001;
assert.deepEqual(placePoints(modelCopies(root, plan), {page: 16, pages: 3}), placed);
root.children.find(mesh => mesh.userData.pieceId === 'b').position.x = 1;
const moved = modelCopies(root, plan);
const updated = placePoints(moved, {page: 16, pages: 3});
assert.deepEqual(updated.models.filter(m => m.id !== 'furniture:b'), placed.models.filter(m => m.id !== 'furniture:b'));
assert.equal(bindPoints(moved, placed.models).get('furniture:b'), null);
console.log('Invented rugs', JSON.stringify({points: placed.total,
    addedTriangles: copies.reduce((sum, copy) => sum + copy.addedTriangles, 0)}));

const lod = new THREE.LOD();
lod.userData = {kind: 'furniture', pieceId: 'a'};
for (const [i, level] of ['original.glb', 'lod1.glb', 'lod2.glb'].entries()) {
    const geometry = new THREE.PlaneGeometry(.1, .1, i + 1, 1);
    geometry.userData.bakeExcluded = true;
    const mesh = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial());
    mesh.userData.modelMaterialKey = ['test', level];
    lod.addLevel(mesh, i * 10);
}
lod.levels[2].object.visible = false;
assert.equal(modelCopies(lod, plan)[0].meshes[0].geometry, lod.levels[2].object.geometry);
lod.removeLevel(20);
assert.equal(modelCopies(lod, plan)[0].meshes[0].geometry, lod.levels[0].object.geometry);

const batch = new THREE.PlaneGeometry(.2, .1, 2, 1).toNonIndexed();
batch.userData.bakeExcluded = true;
const batchMesh = new THREE.Mesh(batch, new THREE.MeshStandardMaterial());
batchMesh.userData.snapRanges = [
    {kind: 'furniture', pieceId: 'b', start: 0, count: 6},
    {kind: 'furniture', pieceId: 'a', start: 6, count: 6},
];
const batched = modelCopies(batchMesh, plan);
assert.deepEqual(batched.map(copy => copy.id), ['furniture:a', 'furniture:b']);
assert.deepEqual(batched.map(copy => copy.meshes[0].geometry.attributes.position.count), [6, 6]);
assert.equal(batch.attributes.position.count, 12);
console.log('Model point subdivision, sharing, validation and allocation passed.');
"""

if __name__ == '__main__':
    run(SCRIPT)
