"""Model subdivision, point identity, and page allocation in Node."""
from test_twin_baked_layout_js import run

SCRIPT = r"""
const {readPoints} = await baked('point_reader');
const {mergeStatic} = await import(file('static/twin/twin_generator.js'));
const {applyObject} = await import(file('static/twin/objects.js'));

{
    const {walkModelParts} = await baked('model_points');
    const root = new THREE.Group();
    const plan = {site: {furniture: [{id: 'robot', kind: 'mower', object_kind: 'mower', at: [0, 0]},
        {id: 'dock', kind: 'chair', at: [1, 0]}]}};
    for (const id of ['robot', 'dock']) {
        const placeholder = new THREE.Group();
        placeholder.userData = {kind: 'furniture', pieceId: id, pendingImport: true};
        root.add(placeholder);
    }
    assert.deepEqual((await walkModelParts(root, plan)).missing, ['furniture:dock']);
}

{
    const {walkModelParts} = await baked('model_points');
    const root = new THREE.Group(), material = new THREE.MeshStandardMaterial();
    const plan = {site: {furniture: [{id: 'helper', kind: 'chair', at: [0, 0]}, {id: 'good', kind: 'chair', at: [1, 0]}]}};
    const odd = new THREE.PlaneGeometry(.1, .1);
    odd.setDrawRange(1, 4);
    const helper = new THREE.Mesh(odd, material.clone()), good = new THREE.Mesh(new THREE.PlaneGeometry(.1, .1), material);
    helper.material.name = 'water';
    helper.userData = {kind: 'furniture', pieceId: 'helper'};
    good.userData = {kind: 'furniture', pieceId: 'good'};
    root.add(helper, good);
    const excluded = await walkModelParts(root, plan);
    assert.deepEqual([...excluded.copies.keys()], ['furniture:good']);
    assert.equal(excluded.skipped.water, 1);
    helper.material.name = '';
    const malformed = await walkModelParts(root, plan);
    assert.deepEqual([...malformed.copies.keys()], ['furniture:good']);
    assert.equal(malformed.skipped['model range does not align with whole triangles'], 1);
}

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

function yard(loadedLate, split = false) {
    const root = new THREE.Group(), scratch = new THREE.Group();
    root.scale.setScalar(.3048);
    for (const piece of yardPieces) {
        const model = yardSource.clone(true);
        if (split) model.traverse(node => {
            if (node.geometry) node.geometry = node.geometry.clone().scale(14, 12, 1);
        });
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

{
    // The viewer keeps Low's charts on the drawn mesh. The baked layout's own
    // charts say which triangles are model parts.
    const {walkModelParts} = await baked('model_points');
    const charted = pages => {
        const geometry = new THREE.BufferGeometry();
        geometry.setAttribute('position', new THREE.Float32BufferAttribute([0,0,0, 1,0,0, 0,1,0, 0,0,1, 1,0,1, 0,1,1], 3));
        geometry.setAttribute('uv3', new THREE.Float32BufferAttribute(new Array(12).fill(.5), 2));
        geometry.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(pages, 1));
        return geometry;
    };
    const low = charted([0, 0, 0, -1, -1, -1]), own = charted([-1, -1, -1, -1, -1, -1]);
    const root = new THREE.Group(), mesh = new THREE.Mesh(low, new THREE.MeshStandardMaterial({name: 'steel'}));
    mesh.userData = {kind: 'furniture', pieceId: 'fridge'};
    root.add(mesh);
    const plan = {site: {furniture: [{id: 'fridge', kind: 'chair'}]}};
    const corners = async receivers => ((await walkModelParts(root, plan, {receivers})).copies.get('furniture:fridge') || [])
        .reduce((sum, part) => sum + part.count, 0);
    assert.equal(await corners(), 3, 'the bake page reads the mesh itself');
    assert.equal(await corners(new Map([[mesh, own]])), 6, 'the viewer reads the baked receiver');
    assert.equal(await corners(new Map()), 6, 'without a receiver every triangle is a model part');
}

const {walkModelParts} = await baked('model_points');
const yardPlan = {site: {furniture: yardPieces.map(piece => ({kind: 'chair', ...piece}))}};
async function worldParts(root) {
    const parts = new Map(yardPieces.map(({id}) => [id, []]));
    const walk = await walkModelParts(root, yardPlan);
    for (const [id, rows] of walk.copies) for (const part of rows) {
        const position = part.node.geometry.attributes.position;
        parts.get(id.slice('furniture:'.length)).push(Array.from({length: part.corners}, (_, i) =>
            new THREE.Vector3().fromBufferAttribute(position, part.vertex(i)).applyMatrix4(part.matrix)));
    }
    return parts;
}

const onTime = await worldParts(yard(false)), late = await worldParts(yard(true));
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

const {splitLongEdges, pointsOf, modelCopies, placePoints, applyPoints, frontCorner, pointTexel} = await baked('model_points');
const {packPoints, compressPoints} = await baked('point_map');
const decode = async (copies, points) => {
    const raw = packPoints(copies, points);
    return readPoints(await compressPoints(raw), raw.length);
};

{
    const id = 'furniture:close-parts', plan = {site: {furniture: [{id: 'close-parts', kind: 'chair'}]}};
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute([0, 0, 0, .05, 0, 0, 0, .05, 0], 3));
    const make = offsets => {
        const owner = new THREE.Group();
        owner.userData = {kind: 'furniture', pieceId: 'close-parts'};
        for (const x of offsets) {
            const mesh = new THREE.Mesh(geometry, sharedMaterial);
            mesh.position.x = x;
            owner.add(mesh);
        }
        return owner;
    };
    async function pair(saved, drawn, expected) {
        const copies = await modelCopies(make(saved), plan);
        const points = placePoints(copies, {page: 64});
        const file = await decode(copies, points);
        const rows = file.get(id).parts;
        // Control the order independently of the exporter's geometry hash.
        rows.sort((a, b) => saved.indexOf(a.check.find(([i]) => i === 0)[1])
            - saved.indexOf(b.check.find(([i]) => i === 0)[1]));
        const bound = await applyPoints(make(drawn), plan, file, points.models);
        if (expected) {
            assert.deepEqual(bound.unlit, []);
            assert.deepEqual(bound.lit[0].parts.map(part => part.geometry.attributes.bakedPoint.getX(0)),
                expected.map(x => rows.find(row => row.check.find(([i]) => i === 0)[1] === x).points[0]));
        } else {
            assert.deepEqual(bound.lit, []);
            assert.deepEqual(bound.unlit, [{id, reason: 'A drawn part differs from the baked model'}]);
        }
    }
    await pair([0, .0015], [.00065, 0], [.0015, 0]);
    await pair([.0015, 0], [0, .00065], [0, .0015]);
    await pair([0, .0015, .003], [.00065, .00215, 0], [.0015, .003, 0]);
    await pair([0, .0015], [.0014, .0001], [.0015, 0]);
    await pair([0, .0015], [.0008, .0007], [.0015, 0]);
    await pair([0, .0015, .003], [.00065, .00215, .005], null);
}

{
// All four vertices still occur in the same order after adding a third face.
const indexed = new THREE.Mesh(new THREE.PlaneGeometry(.08, .08), new THREE.MeshStandardMaterial());
indexed.geometry.userData.bakeExcluded = true;
indexed.userData = {kind: 'furniture', pieceId: 'indexed'};
const indexedPlan = {site: {furniture: [{id: 'indexed', kind: 'chair', at: [0, 0]}]}};
const indexedCopies = await modelCopies(indexed, indexedPlan);
const indexedPoints = placePoints(indexedCopies, {page: 64});
const indexedMap = await decode(indexedCopies, indexedPoints);
indexed.geometry.setIndex([...indexed.geometry.index.array, 0, 2, 1]);
assert.deepEqual((await applyPoints(indexed, indexedPlan, indexedMap, indexedPoints.models)).unlit.map(row => row.id),
    ['furniture:indexed']);
}

function faceData(geometry, matrix, mirrored, number) {
    const p = geometry.attributes.position, n = geometry.attributes.normal;
    const normalMatrix = new THREE.Matrix3().getNormalMatrix(matrix);
    const corners = [];
    for (let i = 0; i < (geometry.index?.count ?? p.count); i++) {
        const offset = frontCorner(i, mirrored);
        const vertex = geometry.index?.getX(offset) ?? offset;
        corners.push({point: number(vertex),
            world: new THREE.Vector3().fromBufferAttribute(p, vertex).applyMatrix4(matrix),
            normal: new THREE.Vector3().fromBufferAttribute(n, vertex).applyNormalMatrix(normalMatrix)});
    }
    for (let i = 0; i < corners.length; i += 3) {
        const [a, b, c] = corners.slice(i, i + 3);
        const normal = b.world.clone().sub(a.world).cross(c.world.clone().sub(a.world)).normalize();
        for (const corner of [a, b, c]) assert.ok(normal.dot(corner.normal) > .9999);
    }
    return corners;
}

function sameFaces(expected, actual) {
    assert.equal(expected.length, actual.length);
    for (let i = 0; i < expected.length; i++) {
        assert.equal(actual[i].point, expected[i].point);
        assert.ok(actual[i].world.distanceTo(expected[i].world) < .00001, `corner ${i} differed`);
    }
}

async function transfer(from, to, plan, expectSplit) {
    const copies = await modelCopies(from, plan);
    const points = placePoints(copies, {page: 1024});
    const file = await decode(copies, points);
    const result = await applyPoints(to, plan, file, points.models);
    assert.deepEqual(result.unlit, []);
    assert.equal(result.lit.length, copies.length);
    for (const {id, parts} of result.lit) {
        const {meshes} = copies.find(copy => copy.id === id);
        const model = points.models.find(model => model.id === id);
        assert.equal(parts.length, meshes.length);
        const expected = meshes.map(mesh => {
            assert.equal(mesh.addedTriangles > 0, expectSplit);
            return faceData(mesh.geometry, mesh.matrix, mesh.matrix.determinant() < 0,
                i => model.first + mesh.first + mesh.points.index[i]);
        });
        for (const {node, geometry, matrix} of parts) {
            assert.equal(node.geometry.attributes.bakedPoint, undefined);
            assert.ok(geometry.attributes.bakedPoint.array instanceof Int32Array);
            const actual = faceData(geometry, matrix, matrix.determinant() < 0,
                i => geometry.attributes.bakedPoint.getX(i));
            const match = expected.findIndex(corners => corners[0].world.distanceTo(actual[0].world) < .00001);
            assert.ok(match >= 0, id);
            sameFaces(expected.splice(match, 1)[0], actual);
        }
    }
}
function compareCopies(onTimeCopies, lateCopies) {
    assert.deepEqual(onTimeCopies.map(copy => copy.id), lateCopies.map(copy => copy.id));
    for (const [i, copy] of onTimeCopies.entries()) {
        const faces = mesh => faceData(mesh.geometry, mesh.matrix, mesh.matrix.determinant() < 0,
            vertex => mesh.points.index[vertex]);
        const lateParts = lateCopies[i].meshes.map(faces);
        for (const mesh of copy.meshes) {
            const expected = faces(mesh);
            const match = lateParts.findIndex(part => part[0].world.distanceTo(expected[0].world) < .00001);
            assert.ok(match >= 0, copy.id);
            sameFaces(expected, lateParts.splice(match, 1)[0]);
        }
    }
}

for (const split of [false, true]) {
    const earlyRoot = yard(false, split), lateRoot = yard(true, split);
    compareCopies(await modelCopies(earlyRoot, yardPlan), await modelCopies(lateRoot, yardPlan));
    await transfer(earlyRoot, lateRoot, yardPlan, split);
    await transfer(lateRoot, earlyRoot, yardPlan, split);
}
for (const indexed of [false, true]) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute([0, .6, 1.2].flatMap(x =>
        [x, 0, 0, x + .4, 0, 0, x, .05, 0]), 3));
    geometry.setAttribute('uv3', new THREE.Float32BufferAttribute(new Float32Array(18), 2));
    geometry.setAttribute('lmLightPage', new THREE.Float32BufferAttribute([-1, -1, -1, 0, 0, 0, -1, -1, -1], 1));
    if (indexed) geometry.setIndex([0, 1, 2, 3, 4, 5, 6, 7, 8]);
    geometry.computeVertexNormals();
    const mesh = new THREE.Mesh(geometry, sharedMaterial);
    mesh.userData = {kind: 'furniture', pieceId: 'charted-mirror'};
    mesh.scale.x = -1;
    const plan = {site: {furniture: [{id: 'charted-mirror', kind: 'chair'}]}};
    const parts = (await walkModelParts(mesh, plan)).copies.get('furniture:charted-mirror');
    assert.equal(parts.length, 1);
    assert.equal(parts[0].count, 6);
    await transfer(mesh, mesh, plan, true);
}
const nested = new THREE.Group(), indexedPlan = {site: {furniture: []}};
nested.scale.x = -1;
for (const [id, scale] of [['indexed-mirror', 1], ['double-mirror', -1]]) {
    const source = new THREE.PlaneGeometry(.1, .13);
    source.userData.bakeExcluded = true;
    const mesh = new THREE.Mesh(source, sharedMaterial);
    mesh.userData = {kind: 'furniture', pieceId: id};
    mesh.scale.x = scale;
    nested.add(mesh);
    indexedPlan.site.furniture.push({id, kind: 'chair', at: [0, 0]});
}
const nestedParts = (await walkModelParts(nested, indexedPlan)).copies;
assert.deepEqual([...nestedParts.get('furniture:indexed-mirror')[0].vertices], [1, 2, 0, 3]);
assert.deepEqual([...nestedParts.get('furniture:double-mirror')[0].vertices], [0, 2, 1, 3]);
await transfer(nested, nested, indexedPlan, false);
const indexedCopies = await modelCopies(nested, indexedPlan);
const indexedPoints = placePoints(indexedCopies, {page: 1024});
const indexedFile = await decode(indexedCopies, indexedPoints);
const boundIndexed = await applyPoints(nested, indexedPlan, indexedFile, indexedPoints.models);
for (const {parts: [{node, geometry}]} of boundIndexed.lit) {
    assert.equal(geometry.index, node.geometry.index);
    assert.equal(geometry.attributes.position, node.geometry.attributes.position);
}
const largeIndexed = nested.clone(true);
largeIndexed.children.forEach(mesh => { mesh.scale.multiplyScalar(10); });
await transfer(largeIndexed, largeIndexed, indexedPlan, true);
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
assert.equal(copies[0].hash, copies[1].hash);
assert.equal(copies[0].meshes[0].geometry, copies[1].meshes[0].geometry);
assert.ok(placed.models[2].count > placed.models[1].count);
assert.equal(placed.vertexPages, 2);
assert.deepEqual(pointTexel(256, {page: 16, pages: 3}), {page: 4, x: 0, y: 0});
const large = placePoints([{id: 'a', count: 1024 ** 2},
    {id: 'b', count: 1, hash: placed.models[1].hash}], {page: 1024, pages: 3});
assert.equal(large.vertexPages, 2);
assert.deepEqual(pointTexel(large.models[1].first, {page: 1024, pages: 3}), {page: 4, x: 0, y: 0});
const rugFile = await decode(copies, placed);
const initial = await applyPoints(root, plan, rugFile, placed.models);
assert.equal(initial.lit.length, 3);
assert.equal(rug.attributes.bakedPoint, undefined);
assert.ok(initial.lit[0].parts[0].geometry.attributes.bakedPoint.array instanceof Int32Array);
root.children.reverse();
plan.site.furniture.reverse();
assert.deepEqual(placePoints(await modelCopies(root, plan), {page: 16, pages: 3}), placed);
root.children.find(mesh => mesh.userData.pieceId === 'b').position.x = .00000001;
assert.deepEqual(placePoints(await modelCopies(root, plan), {page: 16, pages: 3}), placed);
const bMesh = root.children.find(mesh => mesh.userData.pieceId === 'b');
bMesh.position.x = .0002;
assert.equal((await applyPoints(root, plan, rugFile, placed.models)).lit.length, 3);
bMesh.position.x = .005;
const moved = await modelCopies(root, plan);
const updated = placePoints(moved, {page: 16, pages: 3});
assert.deepEqual(updated.models.filter(m => m.id !== 'furniture:b'), placed.models.filter(m => m.id !== 'furniture:b'));
assert.deepEqual((await applyPoints(root, plan, rugFile, placed.models)).unlit.map(entry => entry.id), ['furniture:b']);
console.log('Invented rugs', JSON.stringify({points: placed.total,
    addedTriangles: copies.reduce((sum, copy) => sum + copy.addedTriangles, 0)}));

const turned = root.children.find(mesh => mesh.userData.pieceId === 'b');
const stationary = root.children.find(mesh => mesh.userData.pieceId === 'a');
stationary.scale.set(1, 1.25, .85);
turned.rotation.set(.39, .82, .57);
turned.scale.set(-1.000001, 1.25, .85);
const rotated = await modelCopies(root, plan);
assert.deepEqual(rotated[0].meshes[0].points.count, rotated[1].meshes[0].points.count);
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
const farCopies = await modelCopies(lod, plan);
const farPoints = placePoints(farCopies, {page: 1024});
const lodFile = await decode(farCopies, farPoints);
assert.equal((await applyPoints(lod, plan, lodFile, farPoints.models)).lit[0].parts[0].node, lod.levels[2].object);
lod.removeLevel(20);
assert.deepEqual((await applyPoints(lod, plan, lodFile, farPoints.models)).unlit.map(row => row.id), ['furniture:a']);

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
const batchPoints = placePoints(batched, {page: 1024});
const batchFile = await decode(batched, batchPoints);
const appliedBatch = await applyPoints(batchMesh, plan, batchFile, batchPoints.models);
assert.equal(appliedBatch.lit.length, 2);
for (const {parts: [{start, count, geometry}]} of appliedBatch.lit) {
    assert.deepEqual([...geometry.attributes.position.array], [...batch.attributes.position.array.slice(start * 3, (start + count) * 3)]);
}
const groupPoints = placePoints(originalOrder, {page: 1024});
const groupFile = await decode(originalOrder, groupPoints);
assert.equal((await applyPoints(group, plan, groupFile, groupPoints.models)).lit[0].parts.length, 2);
group.children[0].position.x += .005;
const brokenPart = await applyPoints(group, plan, groupFile, groupPoints.models);
assert.equal(brokenPart.lit.length, 0);
assert.deepEqual(brokenPart.unlit.map(row => row.id), ['furniture:a']);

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
    const bakedHouse = await modelCopies(house, housePlan);
    const housePoints = placePoints(bakedHouse, {page: 1024});
    const houseFile = await decode(bakedHouse, housePoints);
    let pauses = 0, largestSlice = 0;
    const start = performance.now();
    let last = start;
    const result = await applyPoints(house, housePlan, houseFile, housePoints.models, {pause: async () => {
        largestSlice = Math.max(largestSlice, performance.now() - last);
        pauses++;
        await new Promise(resolve => setImmediate(resolve));
        last = performance.now();
    }});
    const viewerMs = performance.now() - start;
    assert.equal(result.lit.length, 54);
    assert.deepEqual(result.unlit, []);
    console.log(JSON.stringify({viewerMs, largestSlice, pauses, corners: 83 * 27711, copies: result.lit.length}));
}

console.log('Model point subdivision, sharing, validation and allocation passed.');
"""


if __name__ == '__main__':
    import sys
    run(SCRIPT, {'benchmark': '--benchmark' in sys.argv})
