"""Exercise the Baked layout with the invented demo house and oversized floors."""
import os
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import sys

from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]
PREFIX = r"""
import assert from 'node:assert/strict';
import {registerHooks} from 'node:module';
import {pathToFileURL} from 'node:url';
import {readFileSync} from 'node:fs';
const input = JSON.parse(readFileSync(process.argv[2]));
const file = path => pathToFileURL(input.root + '/' + path).href;
registerHooks({
    resolve(spec, ctx, next) {
        if (spec === 'three') return {url: file('static/vendor/three-r187/three.module.js'), shortCircuit: true};
        if (spec.startsWith('three/addons/')) return {url: file('static/vendor/three-r187/addons/' + spec.slice(13)), shortCircuit: true};
        return next(spec, ctx);
    },
    load(url, ctx, next) {
        return url.startsWith('file:') && url.endsWith('.js')
            ? {...next(url, {...ctx, format: 'module'}), format: 'module'} : next(url, ctx);
    }
});
globalThis.window = {location: new URL('http://localhost/')};
const THREE = await import('three');
const baked = name => import(file('static/twin/baked/' + name + '.js'));
"""


def run(script, payload=None):
    code, output = run_node(PREFIX + script, {'root': ROOT.as_posix(), **(payload or {})}, timeout=90)
    print(output, end='')
    assert code == 0


def check_layout_version():
    twin = ROOT / 'static/twin'
    sources = ('baked/chart_seams.js', 'baked/receiver_planes.js', 'baked/scene_membership.js',
               'baked/layout.js', 'baked/stored_layout.js',
               'bake/atlas.js', 'bake/bindings.js', 'bake/source.js', 'bake/alpha_source.js',
               'bake/geometry_key.js')
    digest = sha256()
    for name in sources:
        digest.update(name.encode() + b'\0' + (twin / name).read_text(encoding='utf-8').encode() + b'\0')
    layout = (twin / 'baked/layout.js').read_text(encoding='utf-8')
    version = layout.split("export const BAKED_LAYOUT_VERSION = '", 1)[1].split("'", 1)[0]
    pinned = {'indoor-own-rect-v2': 'd01410235ec5814b0eec40fbf6777db6b7a4e23e0881777672d00bb51cd7072f'}
    assert pinned.get(version) == digest.hexdigest(), (
        'Layout inputs changed. If the result can change, raise BAKED_LAYOUT_VERSION in baked/layout.js '
        'and pin the new digest. For a behavior-preserving edit, refresh the digest for the current version.'
    )


SEAMS = r"""
const {bakedAtlas, BAKED_ROOM} = await baked('layout');
const {buildAtlas} = await import(file('static/twin/bake/atlas.js'));
const {exportScene} = await baked('scene_export');
const {placePoints} = await baked('model_points');
const {createHash} = await import('node:crypto');
const {buildTwin} = await import(file('static/twin/twin_generator.js'));
const {authoredBakeGeometry, cloneBakeGeometry, registerBakeSource} = await import(file('static/twin/bake/source.js'));
const room = (id, x0, x1) => ({id, level: 'L1', polygon: [[x0, 0], [x1, 0], [x1, 8], [x0, 8]]});
const plan = {buildings: [{id: 'hall', levels: [{id: 'L1', elevation: 0, ceiling: 8}],
    rooms: [room('left', 0, 8), room('right', 8, 16)]}]};
function fixture() {
    const root = new THREE.Group();
    root.scale.setScalar(.3048);
    root.userData.buildingId = 'hall';
    const panel = (name, x0, x1, y0, y1, z, parent = root, reverse = false) => {
        const geometry = new THREE.PlaneGeometry(x1 - x0, y1 - y0);
        if (reverse) geometry.rotateY(Math.PI);
        geometry.translate((x0 + x1) / 2, (y0 + y1) / 2, z);
        return surface(name, geometry, parent);
    };
    function surface(name, geometry, parent = root) {
        const mesh = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({name}));
        mesh.name = name;
        mesh.userData.merged = true;
        parent.add(mesh);
        return mesh;
    }
    function walls(kind) {
        const group = new THREE.Group();
        group.userData.viewingWalls = kind;
        root.add(group);
        return group;
    }
    return {root, panel, surface, walls};
}
function openPlan() {
    const f = fixture();
    f.panel('west plaster', 0, 8, 0, 8, -8);
    f.panel('east tile', 8, 16, 0, 8, -8);
    f.surface('ceiling', new THREE.PlaneGeometry(16, 8).rotateX(Math.PI / 2).translate(8, 8, -4));
    return f.root;
}
const high = openPlan();
const highAtlas = buildAtlas(high, plan);
const signature = createHash('sha256').update(JSON.stringify([highAtlas.key,
    highAtlas.room.charts.map(({key, room, page, rect, faces}) => [key, room, page, rect, faces]),
    high.children.map(mesh => [...mesh.geometry.attributes.uv3.array])])).digest('hex');
assert.equal(signature, '4cefbb75ac4e7dc3f34a5f870efa75d623967a414ed31d476ace30111209a70b');
const root = openPlan(), atlas = bakedAtlas(root, plan);
const {shareViewingCharts} = await baked('receiver_planes');
const {fingerprint} = await import(file('static/twin/bake/geometry_key.js'));
const old = fingerprint();
old.add(JSON.stringify(['receiver-plane-copies-v1', buildAtlas(openPlan(), plan,
    {room: BAKED_ROOM, shareCharts: shareViewingCharts}).key]));
assert.equal(atlas.room.charts.length, 2);
assert.notEqual(atlas.key, old.key());
const repeat = bakedAtlas(openPlan(), plan);
assert.equal(repeat.key, atlas.key);
assert.deepEqual(repeat.room.charts.map(c => [c.key, c.rect]), atlas.room.charts.map(c => [c.key, c.rect]));
const {captureBakedReceivers, loadBakedAtlas, releaseBakedAtlas, saveBakedAtlas, storedLayoutKey} = await baked('layout');
const {decodeAtlas, encodeAtlas, geometryData} = await import(file('static/twin/bake/atlas_transport.js'));
function storedFixture() {
    const root = openPlan(), first = root.children[0], second = first.clone();
    second.geometry = first.geometry.clone();
    second.position.x += 8;
    first.userData.snapRanges = [{start:0, count:6, kind:'wall', pieceId:'west'}];
    second.userData.snapRanges = structuredClone(first.userData.snapRanges);
    root.add(second);
    const twin = second.clone();
    twin.geometry = second.geometry.clone();
    root.add(twin);
    return root;
}
const storedRoot = storedFixture(), receivers = await captureBakedReceivers(storedRoot);
let started = performance.now();
assert.ok([...receivers.values()].some(group => group.length === 2));
const storedAtlas = bakedAtlas(storedRoot, plan);
const stored = {key: storedLayoutKey(storedAtlas, receivers), room: storedAtlas.room};
console.log('Synthetic layout build', Math.round(performance.now() - started), 'ms');
let cachePath, container;
await saveBakedAtlas(storedAtlas, receivers, async (path, init) => {
    assert.equal(path, 'api/house/atlases/baked-' + stored.key);
    assert.equal(init.method, 'PUT');
    cachePath = path; container = init.body;
    return new Response();
});
const hitRoot = storedFixture();
const noSource = () => { throw new Error('Viewer called bakeSource'); };
registerBakeSource(hitRoot, noSource, {makeCanonical: noSource});
const geometryOf = root => root.children.map(mesh => ({geometry: geometryData(mesh.geometry), ranges: mesh.userData.snapRanges}));
let reads = 0;
const api = async path => {
    assert.equal(path, cachePath);
    reads++;
    return new Response(container);
};
started = performance.now();
const hit = await loadBakedAtlas(hitRoot, stored.key, {api});
console.log('Synthetic stored layout load', Math.round(performance.now() - started), 'ms');
assert.deepEqual(hit, {key: stored.key, pages: stored.room.pages, page: BAKED_ROOM.page, missing:[]});
assert.deepEqual(geometryOf(hitRoot), geometryOf(storedRoot));
const secondViewer = storedFixture();
assert.deepEqual(await loadBakedAtlas(secondViewer, stored.key, {api}), hit);
for (const [i, mesh] of hitRoot.children.entries()) {
    const first = mesh.geometry.getAttribute('uv3'), second = secondViewer.children[i].geometry.getAttribute('uv3');
    assert.notEqual(first, second);
    assert.notEqual(first.array, second.array);
}
// A drag writes into the drawn arrays. The kept layout stays as it was stored.
const dragged = storedFixture();
await loadBakedAtlas(dragged, stored.key, {api});
for (const {geometry} of dragged.children) for (const attr of [...Object.values(geometry.attributes), geometry.index])
    attr?.array.fill(0);
const afterDrag = storedFixture();
assert.deepEqual(await loadBakedAtlas(afterDrag, stored.key, {api}), hit);
assert.deepEqual(geometryOf(afterDrag), geometryOf(storedRoot));
assert.deepEqual(await loadBakedAtlas(hitRoot, stored.key, {api}), hit);
assert.deepEqual(await loadBakedAtlas(storedRoot, stored.key, {api}), hit);
const lampRoot = storedFixture();
registerBakeSource(lampRoot, () => cloneBakeGeometry(lampRoot));
buildAtlas(lampRoot, plan);
assert.ok(lampRoot.children.some(mesh => authoredBakeGeometry(mesh.geometry)));
assert.deepEqual(await loadBakedAtlas(lampRoot, stored.key, {api}), hit);
assert.deepEqual(geometryOf(lampRoot), geometryOf(storedRoot));
assert.notDeepEqual(hitRoot.children[0].geometry.getAttribute('uv3').array,
    hitRoot.children.at(-1).geometry.getAttribute('uv3').array);
const changed = storedFixture(), moved = changed.children[1];
moved.geometry.attributes.position.setX(0, 0.125);
const before = moved.geometry;
const partial = await loadBakedAtlas(changed, stored.key, {api});
assert.equal(reads, 1);
assert.deepEqual(partial.missing, [{name: moved.name, vertices: before.attributes.position.count}]);
assert.equal(moved.geometry, before);
assert.equal(before.getAttribute('uv3'), undefined);
assert.deepEqual(changed.children[0].geometry.getAttribute('uv3').array,
    storedRoot.children[0].geometry.getAttribute('uv3').array);
// The same mesh object can receive a new geometry during a rebuild.
const changedHit = hitRoot.children[0];
changedHit.geometry = changedHit.geometry.clone();
changedHit.geometry.attributes.position.setX(0, 0.125);
assert.equal((await loadBakedAtlas(hitRoot, stored.key, {api})).missing.length, 1);
for (const attr of ['uv3', 'lmRoom', 'lmLightPage']) assert.equal(changedHit.geometry.getAttribute(attr), undefined);
assert.equal(reads, 1);
releaseBakedAtlas(stored.key);
assert.deepEqual(await loadBakedAtlas(storedFixture(), stored.key, {api}), hit);
assert.equal(reads, 2);
const isolated = await loadBakedAtlas(storedFixture(), stored.key, {api, isolated:true});
releaseBakedAtlas(stored.key);
const newRoot = storedFixture();
const liveGeometry = newRoot.children[0].geometry;
const rebound = await loadBakedAtlas(newRoot, stored.key, {api, isolated:true, layoutData:isolated.layoutData});
assert.equal(reads, 2, 'a retained decoded layout answers after the shared cache was cleared');
assert.equal(newRoot.children[0].geometry, liveGeometry, 'the Low receiver stays installed');
assert(rebound.receivers.get(newRoot.children[0]).getAttribute('uv3'));
// A finish can change its material name (part of stored identity) while the
// receiver shape and its already accepted charts remain exactly the same.
const refinished = newRoot.children[0];
refinished.material = refinished.material.clone();refinished.material.name = 'invented new finish';
const finishRefresh = await loadBakedAtlas(newRoot, stored.key, {api,isolated:true,layoutData:isolated.layoutData,
    reuseReceiver:mesh=>rebound.receivers.get(mesh)});
assert.deepEqual(finishRefresh.missing, []);
assert.equal(reads,2);assert.equal(refinished.geometry,liveGeometry);
assert.equal(finishRefresh.receivers.get(refinished),rebound.receivers.get(refinished));
// Identity without the finish still covers transforms, indices, attributes and ranges.
const reusable=(mesh,key)=>rebound.receiverIdentities.get(mesh)===key?rebound.receivers.get(mesh):null;
const unchanged=await loadBakedAtlas(newRoot,stored.key,{api,isolated:true,layoutData:isolated.layoutData,reuseReceiver:reusable});
assert(unchanged.receivers.get(refinished));
for(const mutate of [
 mesh=>{mesh.parent.position.x+=1;},
 mesh=>{mesh.geometry.setIndex([0,2,1,0,3,2]);},
 mesh=>{mesh.geometry.attributes.normal.array[0]+=.1;},
 mesh=>{mesh.userData.snapRanges[0].pieceId+='changed';}
]) {
 const parentX=refinished.parent.position.x,geometry=refinished.geometry;
 const backup=geometry.clone(),ranges=structuredClone(refinished.userData.snapRanges);
 mutate(refinished);newRoot.updateMatrixWorld(true);
 const changed=await loadBakedAtlas(newRoot,stored.key,{api,isolated:true,layoutData:isolated.layoutData,reuseReceiver:reusable});
 assert(!changed.receivers.get(refinished),'changed identity must not reuse a chart');
 refinished.parent.position.x=parentX;refinished.geometry=backup;refinished.userData.snapRanges=ranges;newRoot.updateMatrixWorld(true);
}

const ambiguousNames = storedFixture(), missingNode = ambiguousNames.children[1];
missingNode.geometry.attributes.position.setX(0, .125);
const isolatedMissing = await loadBakedAtlas(ambiguousNames, stored.key, {api,isolated:true,layoutData:isolated.layoutData});
assert.deepEqual(isolatedMissing.missingNodes, [missingNode], 'runtime identities disambiguate equal receiver names');
const pristine = storedFixture(), untouched = geometryOf(pristine);
const warnings = [], originalWarn = console.warn;
console.warn = (...args) => warnings.push(args);
const miss = await loadBakedAtlas(pristine, stored.key, {api: async () => new Response('', {status:404})});
assert.equal(miss, null);
assert.equal(warnings.length, 0);
const decoded = await decodeAtlas(await new Response(container).arrayBuffer());
assert.equal(decoded.charts, undefined);
assert.ok(Object.values(decoded.records).flatMap(group => group.shared === undefined ? group : [group.shared]).some(row => row?.geometry));
const alternative = {...decoded, key: 'c'.repeat(32), records: {...decoded.records}};
delete alternative.records[[...receivers.keys()][0]];
const different = await loadBakedAtlas(secondViewer, alternative.key, {api: async () =>
    new Response(await encodeAtlas(alternative))});
assert.equal(different.missing.length, 1);
for (const attr of ['uv3', 'lmRoom', 'lmLightPage']) {
    assert.equal(secondViewer.children[0].geometry.getAttribute(attr), undefined);
    assert.ok(secondViewer.children[1].geometry.getAttribute(attr));
}
const wrongVersion = await encodeAtlas({...decoded, version: 0});
const wrongKey = await encodeAtlas({...decoded, key: 'f'.repeat(32)});
for (const broken of [
    () => new Response(new Uint8Array([65, 84, 76])),
    () => new Response(wrongVersion),
    () => new Response(wrongKey),
    () => new Response('', {status:503}),
    () => { throw new TypeError('offline'); },
]) {
    releaseBakedAtlas(stored.key);
    const count = warnings.length;
    assert.equal(await loadBakedAtlas(pristine, stored.key, {api: broken}), null);
    assert.equal(await loadBakedAtlas(pristine, stored.key, {api: broken}), null);
    assert.equal(warnings.length, count + 1);
    assert.deepEqual(geometryOf(pristine), untouched);
}
console.warn = originalWarn;
const abort = new AbortController();
await assert.rejects(loadBakedAtlas(pristine, stored.key, {signal: abort.signal, api: async () => {
    abort.abort();
    return new Response(container);
}}), {name:'AbortError'});
assert.deepEqual(geometryOf(pristine), untouched);
const {exportBakedHouse} = await baked('bake_job');
const saveWarning = 'The light layout could not be stored, so viewers cannot show this bake yet.';
for (const [statuses, expected] of [[[503, 200], ''], [[413, 503], saveWarning], [[401], 401], [[0], 'AbortError']]) {
    const root = openPlan(), control = new AbortController();
    const mounted = {root: () => root, view: {holdDrawing() {}, kitMaterials: {}, materialManifest: {}}, message: () => ''};
    const paths = [];
    let attempts = 0;
    const run = exportBakedHouse(mounted, {plan, live: {}}, async (path, {method}) => {
        assert.match(path, /\/baked-/);
        paths.push(path);
        assert.equal(method, 'PUT');
        const status = statuses[attempts++];
        assert.ok(status !== undefined);
        if (!status) control.abort();
        return new Response(null, {status: status || 503});
    }, control.signal);
    if (expected === 401) await assert.rejects(run, {status: 401});
    else if (expected === 'AbortError') await assert.rejects(run, {name: 'AbortError'});
    else {
        const {files, message} = await run;
        const {layout} = JSON.parse(new TextDecoder().decode(files['scene.json']));
        assert.deepEqual(new Set(paths), new Set(['api/house/atlases/baked-' + layout]));
        assert.equal(message, expected);
    }
    assert.equal(attempts, statuses.length);
}
const [west, east] = root.children;
function uvAt(mesh, point) {
    const {position, uv3} = mesh.geometry.attributes;
    for (let i = 0; i < position.count; i += 3) {
        const triangle = new THREE.Triangle(...[0, 1, 2].map(k => new THREE.Vector3().fromBufferAttribute(position, i + k)));
        const weights = triangle.getBarycoord(point, new THREE.Vector3());
        if (Math.min(...weights) < -1e-6) continue;
        return new THREE.Vector2().fromBufferAttribute(uv3, i).multiplyScalar(weights.x)
            .addScaledVector(new THREE.Vector2().fromBufferAttribute(uv3, i + 1), weights.y)
            .addScaledVector(new THREE.Vector2().fromBufferAttribute(uv3, i + 2), weights.z);
    }
    assert.fail('Point missed the surface');
}
const cm = .01 / .3048;
for (const [a, b, y, z] of [[west, east, 3, -8], [root.children[2], root.children[2], 8, -4]]) {
    const distance = uvAt(a, new THREE.Vector3(8 - cm, y, z)).distanceTo(uvAt(b, new THREE.Vector3(8 + cm, y, z)));
    assert.ok(Math.abs(distance * BAKED_ROOM.page - 2 * cm * BAKED_ROOM.density) < 1e-4);
}
const exported = await exportScene({root, plan, atlas, copies: [],
    points: placePoints([], {page: 1024, pages: atlas.room.pages}), lamps: []});
const materialIds = new Set(exported.scene.materials.flatMap(({name}, i) => /plaster|tile/.test(name) ? [i] : []));
const {first, count} = exported.scene.groups.find(g => g.name === 'receivers');
const wallFaces = [...exported.buffers.mat].flatMap((m, i) => materialIds.has(m) ? [i] : []);
assert.equal(wallFaces.length, 4);
assert.ok(wallFaces.every(i => i >= first && i < first + count));
assert.equal(new Set(wallFaces.map(i => exported.buffers.chart[2 * i])).size, 1);
const boundRoot = openPlan();
registerBakeSource(boundRoot, () => cloneBakeGeometry(boundRoot));
const bound = bakedAtlas(boundRoot, plan);
const boundWall = bound.room.charts.find(chart => chart.mesh.name === west.name);
assert.deepEqual(boundWall.receivers.map(part => [part.mesh.name, !!part.proxy]), [[west.name, false], [east.name, false]]);

const footprint = [[7.75, 0], [8.25, 0], [8.25, 8.25], [7.75, 8.25]];
for (const [variant, wallCount, ceilingCount, fields] of [['solid', 2, 2], ['buried', 3, 2],
    // Faces that 32 bit positions round to one side or the other.
    ...[7.65, 7.7, 7.85, 7.9, 8.1, 8.15].map(at => ['buried', 3, null, {from: [at, 0], to: [at, 8.25]}]), ['door', 1, 2], ['short', 1, 1, {height: 7}],
    ['exterior', 2, 2, {exterior: true}], ['hairline', 2, 2, {height: 7.99}], ['roof gap', 2, 2, {height: 7.92}],
    ['footprint', 2, 2, {footprint}], ['reversed footprint', 2, 2, {footprint: [...footprint].reverse()}]]) {
    const withWall = structuredClone(plan), b = withWall.buildings[0];
    b.position = [0, 0];
    b.levels[0].outline = [[0, 0], [16, 0], [16, 8], [0, 8]];
    b.walls = [{id: 'partition', level: 'L1', from: [8, 0], to: [8, 8.25], thickness: .5,
        height: 8, exterior: false, ...fields}];
    const at = b.walls[0].from[0], label = `${variant} at ${at}`;
    // The notch reaches the adjoining wall so the vertical border includes
    // exposed space below the door head and solid above it.
    if (variant === 'door') b.openings = [{id: 'door', wall: 'partition', kind: 'door', at: 7.25, width: 2,
        sill: 0, head: 6.5}];
    const twin = buildTwin(withWall, input.kit, 'high', {viewing: true});
    await twin.ready;
    const f = openPlan();
    if (variant === 'buried') {
        // A diagonal cuts the strip inside the partition into two slivers.
        // They become one chart, apart from the walls on either side.
        const [left, right] = f.children, [x0, x1] = [at - .25, at + .25];
        left.geometry = new THREE.PlaneGeometry(x0, 8).translate(x0 / 2, 4, -8);
        right.geometry = new THREE.PlaneGeometry(16 - x1, 8).translate((16 + x1) / 2, 4, -8);
        for (const points of [[x0, 0, -8, x1, 0, -8, x0, 8, -8], [x1, 0, -8, x1, 8, -8, x0, 8, -8]]) {
            const sliver = left.clone();
            sliver.name = 'sliver';
            sliver.geometry = new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(points, 3))
                .setAttribute('uv', new THREE.Float32BufferAttribute([0, 0, 1, 0, 0, 1], 2));
            sliver.geometry.computeVertexNormals();
            f.add(sliver);
        }
    }
    twin.root.updateMatrixWorld(true);
    twin.root.traverse(node => {
        if (!node.userData.bakePartitions) return;
        const group = new THREE.Group();
        group.matrixAutoUpdate = false;
        group.matrix.makeScale(1 / .3048, 1 / .3048, 1 / .3048).multiply(node.matrixWorld);
        group.userData.bakePartitions = node.userData.bakePartitions;
        f.add(group);
    });
    assert.ok(f.children.some(node => node.userData.bakePartitions?.length));
    const {room: {charts}} = bakedAtlas(f, withWall);
    assert.equal(charts.filter(c => c.mesh.name !== 'ceiling').length, wallCount, label);
    if (ceilingCount !== null) assert.equal(charts.filter(c => c.mesh.name === 'ceiling').length, ceilingCount, label);
}

{
    // Generated houses: a garage behind an exterior wall, and two buildings
    // that touch. Neither ceiling nor floor may be one chart across the wall.
    const box = (id, x0, x1) => [[[x0, 0], [x1, 0]], [[x1, 0], [x1, 10]], [[x1, 10], [x0, 10]], [[x0, 10], [x0, 0]]]
        .map(([from, to], i) => ({id: id + i, level: 'L1', from, to, thickness: .5, exterior: true}));
    const poly = (x0, x1) => [[x0, 0], [x1, 0], [x1, 10], [x0, 10]];
    const house = (id, x0, x1, rooms) => ({id, position: [0, 0], walls: box(id, x0, x1),
        levels: [{id: 'L1', elevation: 0, ceiling: 9, outline: poly(x0, x1)}],
        rooms: rooms.map(([a, b]) => ({id: `${id}-${a}`, level: 'L1', polygon: poly(a, b)}))});
    const garage = at => {
        const b = house('house', 0, 20, [[0, at], [at, 20]]);
        b.walls.push({id: 'between', level: 'L1', from: [at, 0], to: [at, 10], thickness: .5, exterior: true});
        return {buildings: [b]};
    };
    for (const [name, at, built] of [...[10, 9.7, 10.2, 10.9].map(at => [`garage at ${at}`, at, garage(at)]),
        ['touching', 10, {buildings: [house('a', 0, 10, [[0, 10]]), house('b', 10, 20, [[10, 20]])]}]]) {
        const twin = buildTwin(built, input.kit, 'high', {viewing: true});
        await twin.ready;
        const {room: {charts}} = bakedAtlas(twin.root, built), sides = {};
        for (const chart of charts) {
            const reach = new Map(), v = new THREE.Vector3();
            for (const part of [chart, ...(chart.proxies || []).filter(p => p.receiver)]) {
                const kind = part.mesh.material.name;
                if (kind !== 'ceiling' && kind !== 'floor') continue;
                const {position} = part.mesh.geometry.attributes;
                for (const face of part.faces) for (let k = 0; k < 3; k++) {
                    v.fromBufferAttribute(position, 3 * face + k).applyMatrix4(part.mesh.matrixWorld).multiplyScalar(1 / .3048);
                    if (Math.abs(v.x - at) > 1) (reach.get(kind) || reach.set(kind, new Set()).get(kind)).add(v.x > at);
                }
            }
            for (const [kind, set] of reach) {
                assert.equal(set.size, 1, `${name}: one ${kind} chart lies on both sides of the wall`);
                (sides[kind] ||= new Set()).add([...set][0]);
            }
        }
        assert.deepEqual(Object.values(sides).map(s => s.size), [2, 2], `${name}: ${Object.keys(sides)}`);
    }
}

{
    const f = fixture(), oneRoom = {buildings: [{...plan.buildings[0], rooms: [room('hall', 0, 32)]}]};
    f.panel('long edge', 1, 5, 0, 8, -4);
    f.panel('T edge', 5.01, 9, 2, 8, -4); // 3 mm away
    f.panel('gap', 10, 12, 0, 8, -4);
    f.panel('opposite', 12, 14, 0, 8, -4, f.root, true);
    const {room: {charts}} = bakedAtlas(f.root, oneRoom);
    assert.equal(charts.length, 3);
    assert.equal(charts.find(c => c.mesh.name === 'long edge').proxies[0].mesh.name, 'T edge');
}

{
    // Hand-drawn walls a little out of line are one flat wall; a real corner
    // or a step is not. The texels run on across the bend.
    for (const [name, degrees, step, count] of [['slight bend', .3, 0, 1], ['one degree back', -1, 0, 1], ['hairline step', .3, .001, 1],
        ['corner', 4, 0, 2], ['step', .3, .02, 2]]) {
        const f = fixture();
        f.panel('left', 0, 8, 0, 8, -4);
        const right = f.surface('right', new THREE.PlaneGeometry(8, 8).translate(4, 4, 0)
            .rotateY(degrees * Math.PI / 180).translate(8, 0, step - 4));
        const {room: {charts}} = bakedAtlas(f.root, {buildings: [{...plan.buildings[0], rooms: [room('hall', 0, 32)]}]});
        assert.equal(charts.length, count, name);
        if (count > 1) continue;
        const left = f.root.children.find(m => m.name === 'left'), turn = degrees * Math.PI / 180;
        const a = uvAt(left, new THREE.Vector3(7, 4, -4)), b = uvAt(right, new THREE.Vector3(8 + Math.cos(turn), 4, step - 4 - Math.sin(turn)));
        assert.ok(Math.abs(a.distanceTo(b) * BAKED_ROOM.page - 2 * BAKED_ROOM.density) < .01, name);
    }
}

// Every order of the parts gives the same number of charts.
const orders = list => list.length < 2 ? [list] : list.flatMap((x, i) => orders(list.filter((_, k) => k !== i)).map(o => [x, ...o]));
const hall = {buildings: [{...plan.buildings[0], rooms: [room('hall', -8, 32)]}]};
{
    // Cracks beside a partition: neither the strip inside the wall nor one that
    // reaches out past it may join the rooms.
    const withWall = structuredClone(plan), b = withWall.buildings[0];
    b.position = [0, 0];
    b.levels[0].outline = [[0, 0], [16, 0], [16, 8], [0, 8]];
    b.walls = [{id: 'partition', level: 'L1', from: [8, 0], to: [8, 8.25], thickness: .5, height: 8, exterior: false}];
    const twin = buildTwin(withWall, input.kit, 'high', {viewing: true});
    await twin.ready;
    twin.root.updateMatrixWorld(true);
    for (const [reach, crack] of [[0, .003], [0, .01], [.003, .003], [.003, 0], [.01, .01], [.013, .003]]) {
        const parts = [['left', 0, 7.75 - reach - crack], ['strip', 7.75 - reach, 8.25 + reach], ['right', 8.25 + reach + crack, 16]];
        for (const order of orders(parts)) {
            const f = fixture();
            for (const [name, x0, x1] of order) f.panel(name, x0, x1, 0, 8, -8);
            twin.root.traverse(node => {
                if (!node.userData.bakePartitions) return;
                const group = new THREE.Group();
                group.matrixAutoUpdate = false;
                group.matrix.makeScale(1 / .3048, 1 / .3048, 1 / .3048).multiply(node.matrixWorld);
                group.userData.bakePartitions = node.userData.bakePartitions;
                f.root.add(group);
            });
            const {room: {charts}} = bakedAtlas(f.root, withWall);
            const home = name => charts.findIndex(c => [c, ...c.proxies || []].some(p => p.mesh.name === name));
            assert.notEqual(home('left'), home('right'), `${reach} ${crack} ${order.map(p => p[0])}`);
        }
    }
}

{
    // A wall that jogs along the border hides one half of it from each side.
    const withWalls = structuredClone(plan), b = withWalls.buildings[0], polygon = (x0, x1) => [[x0, 0], [x1, 0], [x1, 16], [x0, 16]];
    b.position = [0, 0];
    b.levels[0].outline = polygon(0, 16);
    b.rooms = [[0, 16]].map(([x0, x1]) => ({id: `from ${x0}`, level: 'L1', polygon: polygon(x0, x1)}));
    for (const [off, crack] of [[.003, 0], [-.01, 0], [0, .006]]) for (const flip of [false, true]) {
        const f = fixture(), group = new THREE.Group(), box = (x0, x1, z0, z1) => ({matrix: new THREE.Matrix4().toArray(),
            footprint: [[x0, z0], [x1, z0], [x1, z1], [x0, z1]], spans: [[x0, x1, 0, 8, 8]]});
        group.userData.bakePartitions = [box(7.5, 8, -8, 0), box(8, 8.5, -16, -8)];
        f.root.add(group);
        for (const [x0, x1] of flip ? [[8 + off + crack, 16], [0, 8 + off]] : [[0, 8 + off], [8 + off + crack, 16]]) {
            f.surface('floor', new THREE.PlaneGeometry(x1 - x0, 16).rotateX(-Math.PI / 2).translate((x0 + x1) / 2, 0, -8));
        }
        // The layout may cut a sliver off at the rooms' border.
        const {room: {charts}} = bakedAtlas(f.root, withWalls);
        assert.equal(charts.filter(c => c.rect.w > 2).length, 2, `${off} ${crack}`);
    }
}

{
    // A doubled surface in one plane is no overlap.
    for (const z of [0, .006]) for (const order of orders([[0, 8, 0], [8, 16, 0], [0, 8, z]])) {
        const f = fixture();
        order.forEach(([x0, x1, z], i) => f.panel(`panel ${i}`, x0, x1, 0, 8, z - 4));
        const {room: {charts}, seams} = bakedAtlas(f.root, hall);
        assert.deepEqual([charts.length, seams.overlap], [1, 0]);
    }
}

{
    // The fork again, each arm in two pieces with a position of its own: the
    // texel plane follows the host as the pieces join.
    const turn = 1.9 * Math.PI / 180, pieces = [['near', -8, 0], ['front 1', 0, 0], ['front 2', 8, 0], ['behind 1', 0, turn], ['behind 2', 8, turn]];
    for (const order of orders(pieces)) {
        const f = fixture();
        for (const [name, along, angle] of order) {
            const shift = 40 * pieces.findIndex(p => p[0] === name);
            f.surface(name, new THREE.PlaneGeometry(8, 8).translate(4 + along, 4, 0).rotateY(angle).translate(-shift, 0, -4))
                .position.x = shift;
        }
        const {room: {charts}, seams} = bakedAtlas(f.root, {buildings: [{...plan.buildings[0], rooms: [room('hall', -300, 300)]}]});
        assert.ok(seams.overlap > 0);
        for (const c of charts) {
            const names = [c, ...c.proxies || []].map(p => p.mesh.name.split(' ')[0]);
            assert.ok(!(names.includes('front') && names.includes('behind')), order.map(p => p[0]).join());
        }
    }
}

{
    // Surfaces that a chain of joints connects may not land on the same texels.
    const turned = degrees => f => f.surface('behind', new THREE.PlaneGeometry(16, 8).translate(8, 4, 0)
        .rotateY(degrees * Math.PI / 180).translate(0, 0, -4));
    const fork = degrees => [f => f.panel('near', -8, 0, 0, 8, -4), f => f.panel('front', 0, 16, 0, 8, -4), turned(degrees)];
    const stack = [[0, 8, 0], [8, 24, .005], [0, 8, .01]].map(([x0, x1, z], i) => f => f.panel(`layer ${i}`, x0, x1, 0, 8, z - 4));
    for (const [name, parts] of [['fork .1', fork(.1)], ['fork 1.9', fork(1.9)], ['stack', stack]]) for (const order of orders(parts)) {
        const f = fixture();
        for (const add of order) add(f);
        const {room: {charts}, seams} = bakedAtlas(f.root, hall);
        assert.equal(charts.length, 2, name);
        assert.ok(seams.overlap > 0, name);
    }
}

{
    // A cut wall on the bent half reads the texels of the full wall behind it.
    const f = fixture(), full = f.walls('full'), cut = f.walls('cut'), turn = 1.5 * Math.PI / 180;
    f.panel('full left', 0, 8, 0, 8, -4, full);
    const bent = (name, height, parent) => f.surface(name, new THREE.PlaneGeometry(8, height).translate(4, height / 2, 0)
        .rotateY(turn).translate(8, 0, -4), parent);
    const right = bent('full right', 8, full), low = bent('cut', 3, cut);
    const {room: {charts}} = bakedAtlas(f.root, hall);
    assert.equal(charts.length, 1);
    for (const u of [.5, 4, 7.5]) {
        const point = new THREE.Vector3(8 + u * Math.cos(turn), 2, -4 - u * Math.sin(turn));
        assert.ok(uvAt(right, point).distanceTo(uvAt(low, point)) * BAKED_ROOM.page < 1e-3);
    }
}

{
    // The ceiling of an L-shaped room is one chart.
    const f = fixture();
    for (const [x, z, w, d] of [[0, 0, 16, 4], [0, -4, 8, 4]]) {
        f.surface('ceiling', new THREE.PlaneGeometry(w, d).rotateX(Math.PI / 2).translate(x + w / 2, 8, z - d / 2));
    }
    const {room: {charts}} = bakedAtlas(f.root, {buildings: [{...plan.buildings[0], rooms: [room('hall', 0, 32)]}]});
    assert.equal(charts.length, 1);
}

{
    // Covers travel with the wall they lie on: a thin batten in front of each
    // half, and the right half is an open gutter shell, drawn back to back.
    const f = fixture();
    f.panel('left wall', 0, 8, 0, 8, -4);
    f.panel('left batten', 3, 3.2, 1, 7, -3.95);
    const double = new THREE.PlaneGeometry(8, 8).toNonIndexed(), back = double.clone();
    const {position, normal} = back.attributes;
    for (const a of [position, normal]) for (let i = 0; i < a.count; i += 3) {
        const one = [a.getX(i + 1), a.getY(i + 1), a.getZ(i + 1)];
        a.setXYZ(i + 1, a.getX(i + 2), a.getY(i + 2), a.getZ(i + 2)); a.setXYZ(i + 2, ...one);
    }
    for (let i = 0; i < normal.count; i++) normal.setXYZ(i, 0, 0, -1);
    const {mergeGeometries} = await import(file('static/vendor/three-r187/addons/utils/BufferGeometryUtils.js'));
    const gutter = f.surface('gutter', mergeGeometries([double, back]).translate(12, 4, -4));
    gutter.geometry.userData.snapRanges = [{surfaceKind: 'gutter', start: 0, count: 12}];
    f.panel('right batten', 12, 12.2, 1, 7, -3.95);
    const {room: {charts}} = bakedAtlas(f.root, plan);
    assert.equal(charts.length, 3);
    const wall = charts.find(c => c.mesh.name === 'left wall');
    const receivers = wall.proxies.filter(p => p.receiver), covers = wall.proxies.filter(p => !p.receiver);
    assert.equal(receivers.length, 1);
    assert.deepEqual(covers.map(p => p.mesh.name).sort(), ['gutter']);
    const mesh = name => f.root.children.find(m => m.name === name);
    const at = (name, x, y, z) => uvAt(mesh(name), new THREE.Vector3(x, y, z)).multiplyScalar(BAKED_ROOM.page);
    const origin = at('left wall', 1, 4, -4);
    for (const [name, x, z] of [['left wall', 7, -4], ['gutter', 9, -4], ['gutter', 15.9, -4]]) {
        const distance = at(name, x, 4, z).distanceTo(origin);
        assert.ok(Math.abs(distance - (x - 1) * BAKED_ROOM.density) < 1e-3, `${name} at ${x}: ${distance}`);
    }
    // Both sides of the double faces read the same texels, up to the very edge.
    const {uv3, position: points} = gutter.geometry.attributes, seen = new Map();
    for (let i = 0; i < points.count; i++) {
        const key = `${points.getX(i)},${points.getY(i)}`, uv = [uv3.getX(i), uv3.getY(i)];
        assert.deepEqual(seen.get(key) ?? uv, uv); seen.set(key, uv);
    }
}

{
    // One building, with both sides of its exterior wall in the same atlas.
    const f = fixture();
    f.panel('indoor wall', 1, 7, 0, 8, -8);
    const inside = f.panel('indoor batten', 3, 3 + .019/.3048, 1, 7, -7.95);
    f.panel('outdoor wall', 1, 7, 0, 8, -8.2, f.root, true);
    const outside = f.panel('outdoor batten', 3, 3 + .019/.3048, 1, 7, -8.25, f.root, true);
    const {room: {charts}} = bakedAtlas(f.root, plan);
    const own = charts.find(c => c.mesh === inside);
    const host = charts.find(c => c.mesh.name === 'outdoor wall');
    assert.ok(own && !own.outdoor, 'indoor batten owns an indoor chart');
    assert.ok(host && host.outdoor, 'exterior wall has an outdoor chart');
    assert.equal(charts.find(c => c.mesh === outside), undefined, 'outdoor batten borrows');
    assert.ok(host.proxies.some(p => p.mesh === outside), 'outdoor batten borrows from exterior wall');
}

for (const outdoor of [false, true]) {
    const f = fixture();
    f.panel('buried cabinet side', 1, 7, 0, 8, -4.2);
    const thin = f.panel('door frame', 3, 3 + .019/.3048, 1, 7, -4);
    const layoutPlan = outdoor ? {buildings: []} : plan;
    const {room: {charts}} = bakedAtlas(f.root, layoutPlan);
    const own = charts.find(c => c.mesh.name === 'door frame');
    const host = charts.find(c => c.mesh.name === 'buried cabinet side');
    if (outdoor) {
        assert.equal(own, undefined, 'outdoor battens still borrow');
        assert.ok(host.proxies.some(p => p.mesh === thin));
    } else {
        assert.ok(own && !own.outdoor, 'indoor thin face owns its rect');
        // Public chart rects exclude the packing gutter.
        assert.equal(Math.min(own.rect.w, own.rect.h), 2);
        assert.ok(!host.proxies?.some(p => p.mesh === thin));
        const uv = thin.geometry.attributes.uv3;
        const pages = thin.geometry.attributes.lmLightPage;
        for (let i = 0; i < uv.count; i++) {
            const x = uv.getX(i)*BAKED_ROOM.page, y = uv.getY(i)*BAKED_ROOM.page;
            assert.ok(x >= own.rect.x-1e-4 && x <= own.rect.x+own.rect.w+1e-4);
            assert.ok(y >= own.rect.y-1e-4 && y <= own.rect.y+own.rect.h+1e-4);
            assert.equal(pages.getX(i), own.page);
        }
        // Stored layouts from the previous proxy policy still install their
        // own attributes, without regenerating them under the new policy.
        const legacy = fixture();
        legacy.panel('buried cabinet side', 1, 7, 0, 8, -4.2);
        legacy.panel('door frame', 3, 3 + .019/.3048, 1, 7, -4);
        const before = await captureBakedReceivers(legacy.root);
        const oldAtlas = buildAtlas(legacy.root, plan, {room: BAKED_ROOM, independentCharts: true,
            canProxy: () => true});
        const key = storedLayoutKey(oldAtlas, before);
        let bytes;
        await saveBakedAtlas(oldAtlas, before, async (_, {body}) => {bytes = body; return new Response();});
        const viewer = fixture();
        viewer.panel('buried cabinet side', 1, 7, 0, 8, -4.2);
        viewer.panel('door frame', 3, 3 + .019/.3048, 1, 7, -4);
        assert.deepEqual((await loadBakedAtlas(viewer.root, key, {api: async () => new Response(bytes)})).missing, []);
        assert.deepEqual(geometryOf(viewer.root), geometryOf(legacy.root));
    }
}

{
    const f = fixture(), full = f.walls('full'), cut = f.walls('cut');
    f.panel('full left', 0, 8, 0, 8, -8, full);
    f.panel('full right', 8, 16, 0, 8, -8, full);
    // The only cut chart is attributed to the right room and overlaps both
    // full wall parts. The donor has to account for both rooms' faces.
    f.panel('cut', 7, 12, 0, 3, -8, cut);
    const {room: {charts}} = bakedAtlas(f.root, plan);
    assert.equal(charts.length, 1);
    assert.deepEqual(charts[0].proxies.map(p => [p.mesh.name, !!p.receiver]), [['full right', true], ['cut', false]]);
}

{
    const f = fixture();
    const oneRoom = {buildings: [{...plan.buildings[0], rooms: [room('hall', 0, 16)]}]};
    const outline = [[0, 0], [3, 0], [3, 6], [6, 6], [6, 0], [16, 0], [16, 8], [0, 8]];
    const shape = new THREE.Shape(outline.map(p => new THREE.Vector2(...p)));
    shape.holes.push(new THREE.Path([[9, 3], [9, 6], [13, 6], [13, 3]].map(p => new THREE.Vector2(...p))));
    const wall = f.surface('openings', new THREE.ShapeGeometry(shape).translate(0, 0, -8));
    const {room: {charts}} = bakedAtlas(f.root, oneRoom);
    assert.equal(charts.length, 1);
    assert.deepEqual([charts[0].rect.w, charts[0].rect.h], [32, 64]);
    const {position} = wall.geometry.attributes;
    let area = 0;
    for (let i = 0; i < position.count; i += 3) {
        const triangle = new THREE.Triangle(...[0, 1, 2].map(k => new THREE.Vector3().fromBufferAttribute(position, i + k)));
        area += triangle.getArea();
        for (const [x, y] of [[4.5, 3], [11, 4.5]]) assert.ok(!triangle.containsPoint(new THREE.Vector3(x, y, -8)));
    }
    assert.equal(area, 16 * 8 - 3 * 6 - 4 * 3);
}

{
    const f = fixture(), yard = {buildings: []};
    f.panel('long outdoor wall', 0, 300, 0, 8, -4);
    f.panel('short outdoor wall', 300, 310, 0, 8, -4);
    const {room: {charts}} = bakedAtlas(f.root, yard);
    assert.equal(charts.length, 2);
    assert.notEqual(charts[0].density, charts[1].density);
}

{
    const f = fixture();
    f.panel('wide', 0, 129, 0, 8, -4);
    f.panel('also wide', 129, 258, 0, 8, -4);
    const wide = {buildings: [{...plan.buildings[0], rooms: [room('left', 0, 129), room('right', 129, 258)]}]};
    const atlas = bakedAtlas(f.root, wide);
    assert.equal(atlas.room.charts.length, 2);
    assert.equal(atlas.seams.pageLimit, 1);
}

{
    const f = fixture();
    f.panel('leg', 0, 2, 0, 8, -4);
    f.panel('foot', 2, 16, 0, 1, -4);
    const atlas = bakedAtlas(f.root, plan);
    assert.equal(atlas.room.charts.length, 2);
    assert.equal(atlas.seams.areaLimit, 1);
}
"""

SCRIPT = r"""
const {readPoints} = await baked('point_reader');
const {buildTwin} = await import(file('static/twin/twin_generator.js'));
const {buildAtlas} = await import(file('static/twin/bake/atlas.js'));
const {BAKED_ROOM, bakedAtlas, captureBakedReceivers, layoutReport, loadBakedAtlas, releaseBakedAtlas, saveBakedAtlas, storedLayoutKey} = await baked('layout');
const {authoredGeometry} = await import(file('static/twin/bake/geometry_key.js'));
const {authoredBakeGeometry, registerBakeSource} = await import(file('static/twin/bake/source.js'));
const {geometryData} = await import(file('static/twin/bake/atlas_transport.js'));
const {modelCopies, placePoints} = await baked('model_points');
const {exportScene} = await baked('scene_export');
const {packPoints} = await baked('point_map');
assert.deepEqual(BAKED_ROOM, {density: 4, page: 1024, gutter: 2});
const demo = buildTwin(input.plan, input.kit, 'low');
await demo.ready;
const shadow = demo.root.clone(true);
shadow.traverse(node => { if (node.geometry) node.geometry = node.geometry.clone(); });
const shadowAtlas = buildAtlas(shadow, input.plan);
const attrs = ['uv3', 'lmRoom', 'lmLightPage'];
const saved = new Map();
shadow.traverse(node => {
    if (node.geometry?.attributes.uv3) saved.set(node, attrs.map(attr => node.geometry.attributes[attr]));
});
assert.ok(saved.size);
const receivers = await captureBakedReceivers(demo.root);
let started = performance.now();
const atlas = bakedAtlas(demo.root, input.plan);
const layoutKey = storedLayoutKey(atlas, receivers);
console.log('Demo layout build', Math.round(performance.now() - started), 'ms');
const files = new Map(), seen = [];
const upload = async (path, {body}) => {
    files.set(path, body);
    return new Response();
};
const download = async path => {
    seen.push(path);
    assert.ok(files.has(path), path);
    return new Response(files.get(path));
};
await saveBakedAtlas(atlas, receivers, upload);
const cachedDemo = buildTwin(input.plan, input.kit, 'low');
await cachedDemo.ready;
const unexpectedSource = () => { throw new Error('Viewer called bakeSource'); };
registerBakeSource(cachedDemo.root, unexpectedSource, {makeCanonical: unexpectedSource});
started = performance.now();
const fromStore = await loadBakedAtlas(cachedDemo.root, layoutKey, {api: download});
console.log('Demo stored layout load', Math.round(performance.now() - started), 'ms');
const lightingOf = root => {
    const rows = [];
    root.traverse(o => {
        if (o.geometry?.attributes.uv3) {
            const {attributes, index, userData} = geometryData(o.geometry);
            rows.push([attributes, index, JSON.stringify([userData, o.userData.snapRanges])]);
        }
    });
    return rows;
};
assert.equal(fromStore.key, layoutKey);
assert.deepEqual(fromStore.missing, []);
assert.deepEqual(lightingOf(cachedDemo.root), lightingOf(demo.root));
assert.deepEqual(await loadBakedAtlas(cachedDemo.root, layoutKey, {api: download}), fromStore);
const lampDemo = buildTwin(input.plan, input.kit, 'low');
await lampDemo.ready;
const lampReceivers = await captureBakedReceivers(lampDemo.root);
buildAtlas(lampDemo.root, input.plan);
const lampAfter = await captureBakedReceivers(lampDemo.root);
const withoutOriginal = [...lampAfter].filter(([id]) => !lampReceivers.has(id)).flatMap(([, group]) => group);
assert.ok(withoutOriginal.every(({mesh}) => !authoredBakeGeometry(mesh.geometry)));
const expectedMissing = withoutOriginal.map(({mesh}) => ({name:mesh.name, vertices:mesh.geometry.attributes.position.count}));
assert.deepEqual(await loadBakedAtlas(lampDemo.root, layoutKey, {api: download}), {...fromStore, missing:expectedMissing});
for (const {mesh} of withoutOriginal) for (const attr of attrs) assert.equal(mesh.geometry.attributes[attr], undefined);
const draft = structuredClone(input.plan);
draft.buildings[0].fireplaces[0].width_ft += 1;
assert.deepEqual(authoredGeometry(draft), authoredGeometry(input.plan));
const draftBake = buildTwin(draft, input.kit, 'low');
await draftBake.ready;
const draftReceivers = await captureBakedReceivers(draftBake.root);
const draftAtlas = bakedAtlas(draftBake.root, draft);
assert.notEqual(draftAtlas.key, atlas.key);
const draftKey = storedLayoutKey(draftAtlas, draftReceivers);
await saveBakedAtlas(draftAtlas, draftReceivers, upload);
assert.equal(files.size, 2);
const draftViewer = buildTwin(draft, input.kit, 'low');
await draftViewer.ready;
assert.deepEqual(await loadBakedAtlas(draftViewer.root, draftKey, {api: download}),
    {...fromStore, key:draftKey, pages:draftAtlas.room.pages});
assert.deepEqual(lightingOf(draftViewer.root), lightingOf(draftBake.root));
assert.deepEqual(await loadBakedAtlas(cachedDemo.root, layoutKey, {api: download}), fromStore);
assert.deepEqual(lightingOf(cachedDemo.root), lightingOf(demo.root));
assert.deepEqual(seen, [layoutKey, draftKey, layoutKey].map(key => 'api/house/atlases/baked-' + key));
// A brick wall in one room keeps the charts but batches the walls differently.
const finish = structuredClone(input.plan);
finish.buildings[0].rooms[0].wall_material = {id: 'brick'};
const finishBake = buildTwin(finish, input.kit, 'low');
await finishBake.ready;
const finishReceivers = await captureBakedReceivers(finishBake.root);
const finishAtlas = bakedAtlas(finishBake.root, finish), finishKey = storedLayoutKey(finishAtlas, finishReceivers);
assert.equal(finishAtlas.key, atlas.key);
assert.notEqual(finishKey, layoutKey);
await saveBakedAtlas(finishAtlas, finishReceivers, upload);
assert.equal(files.size, 3);
for (const [plan, key] of [[input.plan, layoutKey], [finish, finishKey]]) {
    releaseBakedAtlas();
    const viewer = buildTwin(plan, input.kit, 'low');
    await viewer.ready;
    assert.deepEqual(await loadBakedAtlas(viewer.root, key, {api: download}), {...fromStore, key});
}
const report = layoutReport(atlas);
const desk = buildTwin(input.plan, input.kit, 'high');
await desk.ready;
const deskAtlas = bakedAtlas(desk.root, input.plan);
assert.equal(deskAtlas.key, atlas.key);
assert.deepEqual(deskAtlas.room.charts.map(c => [c.key, c.page, c.rect]), atlas.room.charts.map(c => [c.key, c.page, c.rect]));
assert.notEqual(atlas.key, shadowAtlas.key);
assert.deepEqual(report, layoutReport(bakedAtlas(demo.root, input.plan)));
assert.ok(report.charts > 0 && report.fill > 0 && report.fill <= 1);
assert.equal(report.thin, 0);
for (const [mesh, previous] of saved) {
    attrs.forEach((attr, i) => assert.equal(mesh.geometry.attributes[attr], previous[i]));
}
assert.equal(buildAtlas(shadow, input.plan).key, shadowAtlas.key);
console.log('Demo layout', JSON.stringify(report));
// Mount the demo's invented furniture bytes locally without a server.
const {GLTFLoader} = await import('three/addons/loaders/GLTFLoader.js');
const furnished = structuredClone(input.plan);
const living = furnished.buildings[0];
living.items ||= [];
const seats = [[13, 18.2], [13, 12.6], [6.8, 11.4], [7, 17.5]];
for (const [i, [asset, bytes]] of Object.entries(input.furniture).entries()) {
    const {scene} = await new GLTFLoader().parseAsync(Uint8Array.from(Buffer.from(bytes, 'base64')).buffer, '');
    scene.userData = {kind: 'item', buildingId: living.id, pieceId: asset};
    scene.scale.setScalar(1 / .3048);
    scene.position.set(seats[i][0], .02, -seats[i][1]);
    living.items.push({id: asset, asset, host: {floor: 'rm1', u: seats[i][0] / 36, v: seats[i][1] / 22}});
    scene.traverse(node => { if (node.geometry) node.geometry.userData.bakeExcluded = true; });
    demo.root.add(scene);
}
const copies = await modelCopies(demo.root, furnished);
assert.equal(copies.filter(copy => copy.id.startsWith('item:')).length, 4);
assert.ok(copies.some(copy => copy.id.startsWith('opening:')));
const points = placePoints(copies, {page: 1024, pages: report.pages});
console.log('Demo models', JSON.stringify({points: points.total,
    addedTriangles: copies.reduce((sum, copy) => sum + copy.addedTriangles, 0)}));
const demoExport = await exportScene({root: demo.root, atlas, copies, points, lamps: [], plan: furnished});
assert.ok(demoExport.scene.groups[0].count > 0);
assert.ok(demoExport.buffers.uv.every(Number.isFinite));
assert.equal((await readPoints(demoExport.pointFile, demoExport.scene.points.raw)).size, copies.length);
console.log('Demo points file', JSON.stringify({raw: packPoints(copies, points).byteLength,
    compressed: demoExport.pointFile.byteLength}));
console.log('Demo export triangles', JSON.stringify(demoExport.scene.groups));

function floor(buildingId) {
    const root = new THREE.Group();
    root.scale.setScalar(.3048);
    const geometry = new THREE.PlaneGeometry(300, 4);
    geometry.rotateX(-Math.PI / 2).translate(150, 0, -2);
    const mesh = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial());
    mesh.userData = {merged: true, buildingId, levelId: 'L1', part: 'floor'};
    root.add(mesh);
    return root;
}
const outdoor = bakedAtlas(floor(), {buildings: []});
assert.ok(outdoor.room.charts.length > 0);
assert.ok(outdoor.room.charts.every(chart => chart.rect.w <= 1024 && chart.rect.h <= 1024));
console.log('Oversized outdoor floor', JSON.stringify(outdoor.room.charts.map(({density, rect}) => [density, rect.w, rect.h])));
const plan = {buildings: [{id: 'hall', levels: [{id: 'L1', elevation: 0, ceiling: 8}],
    rooms: [{id: 'hall-floor', level: 'L1', polygon: [[0, 0], [300, 0], [300, 4], [0, 4]]}]}]};
assert.throws(() => bakedAtlas(floor('hall'), plan), /exceeds.*page/i);
console.log('Oversized floor: outdoor fits; 300 ft indoor hall exceeds a page.');
"""

if __name__ == '__main__':
    check_layout_version()
    sys.path.insert(0, str(ROOT))
    os.environ.pop('HA_BASE_URL', None)
    from tools.demo_seed import demo_furniture_glbs, demo_plan
    from services.twin_library import kit

    furniture = {key: b64encode(data).decode('ascii') for key, (_, _, data) in demo_furniture_glbs().items()}
    test_kit = {**kit('modern_farmhouse'), 'manifest': {}}
    run(SEAMS, {'kit': test_kit})
    plan = demo_plan()
    living = plan['buildings'][0]
    next(opening for opening in living['openings'] if opening['id'] == 'win1')['at'] = 31
    living['fireplaces'] = [{'id': 'fire:0', 'host': {'wall': 'w2', 'side': 'left'}, 'at': 18,
                             'placement': 'breast', 'width_ft': 6, 'depth_ft': 2}]
    run(SCRIPT, {'plan': plan, 'kit': test_kit, 'furniture': furniture})
