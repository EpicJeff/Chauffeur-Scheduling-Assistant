"""Exercise baked point file round trips and damaged files in Node."""
from test_twin_baked_layout_js import run

SCRIPT = r"""
const {modelCopies, placePoints} = await baked('model_points');
const {packPoints, compressPoints, readPoints} = await baked('point_map');
const geometry = new THREE.PlaneGeometry(1, .8);
geometry.userData.bakeExcluded = true;
const mesh = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial());
mesh.userData = {kind: 'furniture', pieceId: 'rug'};
const plan = {site: {furniture: [{id: 'rug', kind: 'rug', at: [0, 0]}]}};
const copies = await modelCopies(mesh, plan);
const points = placePoints(copies, {page: 64});
const raw = packPoints(copies, points);
const compressed = await compressPoints(raw);
const decoded = await readPoints(compressed);
const {count, parts: [part]} = decoded.get('furniture:rug');
assert.equal(count, points.total);
assert.equal(part.corners, 4);
assert.ok(part.parents.length > 2);
assert.deepEqual([...part.triangles], [...copies[0].meshes[0].front.index.array]);
assert.deepEqual(part.points, copies[0].meshes[0].points.index);
assert.equal(part.check.length, 4);
assert.deepEqual(await readPoints(await compressPoints(packPoints([], {models: []}))), new Map());

const view = new DataView(raw.buffer);
const payload = 12 + view.getUint32(8, true);
const triangles = payload + part.parents.length * 4;
const numbers = triangles + part.triangles.length * 4;
const check = numbers + part.points.length * 4;
const damaged = /The baked model points file is damaged/;
for (const [offset, value] of [[0, 0], [4, 0], [8, raw.length], [payload, 0], [payload, 5],
    [triangles, part.points.length], [numbers, -count], [check, part.corners]]) {
    const bytes = raw.slice();
    new DataView(bytes.buffer).setInt32(offset, value, true);
    await assert.rejects(readPoints(await compressPoints(bytes)), damaged);
}
const badCoordinate = raw.slice();
new DataView(badCoordinate.buffer).setFloat64(check + 4, Infinity, true);
await assert.rejects(readPoints(await compressPoints(badCoordinate)), damaged);
await assert.rejects(readPoints(await compressPoints(raw.subarray(0, -1))), damaged);
const extra = new Uint8Array(raw.length + 1);
extra.set(raw);
await assert.rejects(readPoints(await compressPoints(extra)), damaged);
await assert.rejects(readPoints(compressed.subarray(0, -1)), damaged);
console.log('Point map round trips and rejects damaged headers, indices, point numbers and checks.');
"""

if __name__ == '__main__':
    run(SCRIPT)
