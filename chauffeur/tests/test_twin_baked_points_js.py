"""Model subdivision, point identity, and page allocation in Node."""
from test_twin_baked_layout_js import run

SCRIPT = r"""
const {mergeStatic} = await import(file('static/twin/twin_generator.js'));
const {applyObject} = await import(file('static/twin/objects.js'));

// Match the two yard merge paths. The on-time merge bakes placement into a
// shared buffer. The late merge leaves placement on each model's parent.
const yardPieces = [
    {id: 'first', at: [4, 2]},
    {id: 'second', at: [8, 2]},
    {id: 'mirrored', at: [12, 2], mirror_x: true},
];
const sharedMaterial = new THREE.MeshStandardMaterial();
const yardSource = new THREE.Group();
for (const offset of [0, .3]) {
    const geometry = new THREE.PlaneGeometry(.1, .12).translate(offset, 0, 0);
    geometry.userData.bakeExcluded = true;
    yardSource.add(new THREE.Mesh(geometry, sharedMaterial));
}

function yard(loadedLate) {
    const root = new THREE.Group(), scratch = new THREE.Group();
    root.scale.setScalar(.3048);
    for (const piece of yardPieces) {
        const model = yardSource.clone(true);
        applyObject(model, {...piece, rotation: 31, scale: 1.4, scale_axes: [1, .85, 1.1]});
        model.position.set(piece.at[0], .25, -piece.at[1]);
        model.traverse(node => Object.assign(node.userData, {pieceId: piece.id, kind: 'furniture'}));
        if (loadedLate) {
            model.traverse(node => { if (node.geometry) node.geometry = node.geometry.clone(); });
            root.add(model);
            mergeStatic(model);
        } else {
            scratch.add(model);
        }
    }
    if (!loadedLate) {
        mergeStatic(scratch);
        root.add(...scratch.children);
    }
    root.updateWorldMatrix(true, true);
    return root;
}

function worldParts(root) {
    const parts = new Map(yardPieces.map(({id}) => [id, []]));
    root.traverse(node => {
        for (const {pieceId, start, count} of node.userData.snapRanges || []) {
            const position = node.geometry.attributes.position;
            parts.get(pieceId).push(Array.from({length: count}, (_, i) => new THREE.Vector3()
                .fromBufferAttribute(position, start + i).applyMatrix4(node.matrixWorld)));
        }
    });
    return parts;
}

const onTime = worldParts(yard(false)), late = worldParts(yard(true));
const cornerOrders = {};
for (const {id} of yardPieces) {
    assert.equal(onTime.get(id).length, 2);
    assert.equal(late.get(id).length, 2);
    cornerOrders[id] = late.get(id).map((part, i) => {
        const expected = onTime.get(id)[i];
        assert.equal(part.length, expected.length);
        return part.map((corner, j) => {
            const triangle = Math.floor(j / 3) * 3;
            const match = expected.slice(triangle, triangle + 3).findIndex(other => corner.distanceTo(other) < .00001);
            assert.notEqual(match, -1, `${id} part ${i} corner ${j} has no matching position in its triangle`);
            return triangle + match;
        });
    });
}
console.log('Late corners mapped to on-time offsets', JSON.stringify(cornerOrders));
for (const [id, parts] of late) assert.deepEqual(cornerOrders[id], parts.map(part => part.map((_, i) => i)),
    `${id} must have the same corner order in both merge paths`);

const {splitLongEdges, pointsOf, modelCopies, placePoints, bindPoints, pointTexel} = await baked('model_points');
const MERGE_DISTANCE = .0005;
const NORMAL_DOT = Math.cos(15 * Math.PI / 180);
const cellKey = (x, y, z) => `${x}:${y}:${z}`;

function referencePointsOf(geometry, matrix = null) {
    const {position: pos, normal: nor} = geometry.attributes;
    const linear = matrix && new THREE.Matrix3().setFromMatrix4(matrix);
    const normalMatrix = matrix && new THREE.Matrix3().getNormalMatrix(matrix);
    const index = new Uint32Array(pos.count);
    const position = [], normal = [], cells = new Map();
    const p = new THREE.Vector3(), n = new THREE.Vector3();
    for (let i = 0; i < pos.count; i++) {
        p.fromBufferAttribute(pos, i);
        if (linear) p.applyMatrix3(linear);
        if (nor) n.fromBufferAttribute(nor, i);
        if (normalMatrix) n.applyMatrix3(normalMatrix);
        n.normalize();
        const x = Math.floor(p.x / MERGE_DISTANCE), y = Math.floor(p.y / MERGE_DISTANCE), z = Math.floor(p.z / MERGE_DISTANCE);
        let first = Infinity;
        for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) for (let dz = -1; dz <= 1; dz++) {
            const candidates = cells.get(cellKey(x + dx, y + dy, z + dz));
            if (!candidates) continue;
            for (const number of candidates) {
                const j = 3 * number;
                if (number >= first || (p.x - position[j]) ** 2 + (p.y - position[j + 1]) ** 2
                    + (p.z - position[j + 2]) ** 2 > MERGE_DISTANCE ** 2) continue;
                if (n.x * normal[j] + n.y * normal[j + 1] + n.z * normal[j + 2] >= NORMAL_DOT
                    || n.x === normal[j] && n.y === normal[j + 1] && n.z === normal[j + 2]) first = number;
            }
        }
        if (first === Infinity) {
            first = position.length / 3;
            position.push(p.x, p.y, p.z);
            normal.push(n.x, n.y, n.z);
            const key = cellKey(x, y, z);
            if (!cells.has(key)) cells.set(key, []);
            cells.get(key).push(first);
        }
        index[i] = first;
    }
    return {count: position.length / 3, index, position: new Float32Array(position), normal: new Float32Array(normal)};
}


let seed = 317;
function random() {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 2 ** 32;
}
const awkward = new THREE.BufferGeometry();
const coords = [], normals = [];
for (let i = -4; i <= 4; i++) {
    const face = i * .002;
    for (const d of [-.00051, -.00049, 0, .00049, .00051, .0008]) {
        coords.push(face + d, face - d, face + d, face + d, face - d, face + d);
        normals.push(0, 0, 0, 0, 0, 1);
    }
}
coords.push(0, 1, 0, .0004, 1, 0, .0008, 1, 0);
normals.push(0, 0, 0, 0, 0, 0, 0, 0, 0);
coords.push(-.0022, 1, 0, -.0018, 1, 0, .0018, 1, 0, .0022, 1, 0);
normals.push(...Array(12).fill(0));
for (let i = 0; i < 6000; i++) {
    coords.push(...Array.from({length: 3}, () => (random() - .5) * .016));
    normals.push(i % 2 ? .1 : 0, 0, i % 3 ? 1 : 0);
}
awkward.setAttribute('position', new THREE.BufferAttribute(new Float64Array(coords), 3));
awkward.setAttribute('normal', new THREE.Float32BufferAttribute(normals, 3));
const shear = new THREE.Matrix4().set(1, .3, 0, 0, 0, 2, .2, 0, 0, 0, .9, 0, 0, 0, 0, 1);
for (const matrix of [null, new THREE.Matrix4().makeScale(2, 1, .5), shear]) {
    assert.deepEqual(pointsOf(awkward, matrix), referencePointsOf(awkward, matrix));
}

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
const copies = await modelCopies(root, plan);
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
assert.deepEqual(placePoints(await modelCopies(root, plan), {page: 16, pages: 3}), placed);
root.children.find(mesh => mesh.userData.pieceId === 'b').position.x = .00000001;
assert.deepEqual(placePoints(await modelCopies(root, plan), {page: 16, pages: 3}), placed);
root.children.find(mesh => mesh.userData.pieceId === 'b').position.x = 1;
const moved = await modelCopies(root, plan);
const updated = placePoints(moved, {page: 16, pages: 3});
assert.deepEqual(updated.models.filter(m => m.id !== 'furniture:b'), placed.models.filter(m => m.id !== 'furniture:b'));
assert.equal(bindPoints(moved, placed.models).get('furniture:b'), null);
console.log('Invented rugs', JSON.stringify({points: placed.total,
    addedTriangles: copies.reduce((sum, copy) => sum + copy.addedTriangles, 0)}));

const turned = root.children.find(mesh => mesh.userData.pieceId === 'b');
const stationary = root.children.find(mesh => mesh.userData.pieceId === 'a');
stationary.scale.set(1, 1.25, .85);
turned.rotation.set(.39, .82, .57);
turned.scale.set(-1.000001, 1.25, .85);
const rotated = await modelCopies(root, plan);
assert.equal(rotated[0].meshes[0].points, rotated[1].meshes[0].points);
assert.equal(rotated[0].meshes[0].geometry, rotated[1].meshes[0].geometry);
assert.notEqual(rotated[0].hash, rotated[1].hash);
const position = rug.attributes.position;
position.setX(0, position.getX(0) - .01);
position.needsUpdate = true;
const edited = await modelCopies(root, plan);
assert.notEqual(edited[0].hash, rotated[0].hash);
assert.notEqual(edited[0].meshes[0].points, rotated[0].meshes[0].points);

const group = new THREE.Group();
group.userData = {kind: 'furniture', pieceId: 'a'};
for (const width of [.15, .21]) {
    const panel = new THREE.PlaneGeometry(width, .12);
    panel.userData.bakeExcluded = true;
    group.add(new THREE.Mesh(panel, new THREE.MeshStandardMaterial()));
}
const originalOrder = await modelCopies(group, plan);
group.children.reverse();
const reloaded = await modelCopies(group.clone(true), plan);
assert.equal(reloaded[0].hash, originalOrder[0].hash);
assert.deepEqual(reloaded[0].meshes.map(m => [m.first, m.points]),
    originalOrder[0].meshes.map(m => [m.first, m.points]));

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
assert.equal((await modelCopies(lod, plan))[0].meshes[0].geometry, lod.levels[2].object.geometry);
lod.removeLevel(20);
assert.equal((await modelCopies(lod, plan))[0].meshes[0].geometry, lod.levels[0].object.geometry);

const batch = new THREE.PlaneGeometry(.2, .1, 2, 1).toNonIndexed();
batch.userData.bakeExcluded = true;
const batchMesh = new THREE.Mesh(batch, new THREE.MeshStandardMaterial());
batchMesh.userData.snapRanges = [
    {kind: 'furniture', pieceId: 'b', start: 0, count: 6},
    {kind: 'furniture', pieceId: 'a', start: 6, count: 6},
];
const batched = await modelCopies(batchMesh, plan);
assert.deepEqual(batched.map(copy => copy.id), ['furniture:a', 'furniture:b']);
assert.deepEqual(batched.map(copy => copy.meshes[0].geometry.attributes.position.count), [6, 6]);
assert.equal(batch.attributes.position.count, 12);

if (input.benchmark) {
    const house = new THREE.Group(), housePlan = {site: {furniture: []}};
    const material = new THREE.MeshStandardMaterial();
    const geometries = Array.from({length: 73}, (_, variant) => {
        const pos = new Float32Array(27711 * 3), nor = new Float32Array(pos.length);
        for (let i = 0; i < 27711; i++) {
            const triangle = Math.floor(i / 3), corner = i % 3;
            const band = Math.floor(triangle / 6), piece = triangle % 6;
            const vertex = (piece + corner) % 5;
            const at = i * 3;
            pos[at] = (band % 64) * .09 + (vertex % 3) * .02;
            pos[at + 1] = Math.floor(band / 64) * .09 + Math.floor(vertex / 3) * .02;
            pos[at + 2] = (band % 13) * .002 + variant * .0001;
            nor[at + 2] = 1;
        }
        const geometry = new THREE.BufferGeometry();
        geometry.setAttribute('position', new THREE.BufferAttribute(pos, 3));
        geometry.setAttribute('normal', new THREE.BufferAttribute(nor, 3));
        geometry.userData.bakeExcluded = true;
        return geometry;
    });
    for (let i = 0; i < 83; i++) {
        const id = String(i % 54);
        const mesh = new THREE.Mesh(geometries[i % 73], material);
        mesh.userData = {kind: 'furniture', pieceId: id, partKey: String(i)};
        mesh.rotation.set(i / 100, i / 137, i / 199);
        house.add(mesh);
        if (i < 54) housePlan.site.furniture.push({id, kind: 'chair', at: [0, 0]});
    }
    let pauses = 0;
    const start = performance.now();
    const first = await modelCopies(house, housePlan, {pause: async () => {
        pauses++;
        await new Promise(resolve => setImmediate(resolve));
    }});
    const middle = performance.now();
    const second = await modelCopies(house, housePlan);
    const end = performance.now();
    assert.deepEqual(first.map(copy => copy.hash), second.map(copy => copy.hash));
    if (!input.baseline) assert.ok(pauses > 0);
    console.log(JSON.stringify({firstMs: middle - start, secondMs: end - middle, pauses,
        vertices: 83 * 27711, copies: first.length, points: first.reduce((n, copy) => n + copy.count, 0)}));
}
console.log('Model point subdivision, sharing, validation and allocation passed.');
"""

if __name__ == '__main__':
    import sys

    run(SCRIPT, {'benchmark': '--benchmark' in sys.argv})
