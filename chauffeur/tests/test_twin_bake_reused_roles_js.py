"""A finish may reuse another role without changing receiver ownership."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.twin_library import kit
from services.twin_model_bridge import flatten
from test_twin_baked_layout_js import PREFIX, ROOT
from tools.demo_seed import bath_vanities_demo_model, kitchen_demo_model
from twin_editor_dom import run_node


SCRIPT = r"""
const {createHash} = await import('node:crypto');
const {buildTwin} = await import(file('static/twin/twin_generator.js'));
const {buildAtlas, prepareReceivers} = await import(file('static/twin/bake/atlas.js'));
const {bakeReceiverRoots, bakeSource} = await import(file('static/twin/bake/source.js'));
const {bindReceivers, materialParts} = await import(file('static/twin/bake/bindings.js'));
const {bakeLayout} = await import(file('static/twin/bake/baker.js'));
const {applyAtlas, covered, packAtlas} = await import(file('static/twin/bake/atlas_transport.js'));
const {bakedAtlas} = await baked('layout');
const {modelCopies, placePoints} = await baked('model_points');
const {exportScene} = await baked('scene_export');
const attributes = ['lmRoom', 'lmLightPage', 'uv3'];
const options = {room: {density: 1, page: 1024, gutter: 2}};
const layout = atlas => createHash('sha256').update(JSON.stringify([atlas.key, atlas.room.pages,
    atlas.room.charts.map(c => [c.id, c.key, c.room, c.page, c.rect, c.faces])])).digest('hex');
const boot = async (plan, tier = 'high') => {
    const twin = buildTwin(plan, input.kit, tier, {viewing: true});
    await twin.ready;
    return twin.root;
};
const areaOf = rows => rows.reduce((area, row) => area + new THREE.Triangle(...row.vertices).getArea(), 0);
function meshArea(mesh) {
    const position = mesh.geometry.attributes.position;
    const index = mesh.geometry.index;
    const triangle = new THREE.Triangle(), vertices = [triangle.a, triangle.b, triangle.c];
    let area = 0;
    for (let i = 0; i < (index?.count ?? position.count); i += 3) {
        vertices.forEach((p, k) => p.fromBufferAttribute(position, index?.getX(i + k) ?? i + k).applyMatrix4(mesh.matrixWorld));
        area += triangle.getArea();
    }
    return area;
}
function checkArea(before, after, label) {
    assert.ok(Math.abs(before - after) <= before * 2e-6, `${label}: ${before} before, ${after} after`);
}
function areaChecked(root, plan, atlasFor, label) {
    root.updateWorldMatrix(true, true);
    const meshes = bakeReceiverRoots(root).flatMap(node => prepareReceivers(node, plan));
    const before = meshes.map(meshArea);
    const atlas = atlasFor(root, plan);
    meshes.forEach((mesh, i) => checkArea(before[i], meshArea(mesh), `${label} ${mesh.name || mesh.material.name} #${i}`));
    return atlas;
}
function cachedAtlas(root, plan) {
    const source = bakeSource(root);
    const packed = packAtlas(buildAtlas(source, plan, options), covered(source));
    return applyAtlas(packed, root, options);
}

if (input.benchmark) {
    const binders = [['after', bindReceivers]];
    if (input.baseline) {
        const old = input.baseline.replace('../../vendor/three-r187/three.module.js', file('static/vendor/three-r187/three.module.js'))
            .replace('./source.js', file('static/twin/bake/source.js'));
        const {bindReceivers: before} = await import('data:text/javascript;base64,' + Buffer.from(old).toString('base64'));
        binders.unshift(['before', before]);
    }
    for (const count of [0, 1, 3]) {
        const plan = structuredClone(input.kitchen), building = plan.buildings[0];
        plan.buildings = Array.from({length: 6}, (_, i) => ({...structuredClone(building),
            id: `demo-${i}`, position: [i * 90, 0]}));
        for (const building of plan.buildings) for (const run of building.runs.slice(0, count)) {
            run.materials = {...run.materials, doors: {id: 'painted_trim'}, box: {id: 'painted_trim'}};
        }
        const root = await boot(plan), source = bakeSource(root);
        const atlas = buildAtlas(source, plan, options), meshes = bakeReceiverRoots(root).flatMap(node => prepareReceivers(node, plan));
        const geometry = meshes.map(mesh => mesh.geometry), ranges = meshes.map(mesh => mesh.userData.snapRanges);
        const triangles = geometry.reduce((n, g) => n + g.attributes.position.count / 3, 0);
        const times = Object.fromEntries(binders.map(([label]) => [label, []])), digests = new Map();
        for (let i = 0; i < 9; i++) for (const [label, bind] of i % 2 ? [...binders].reverse() : binders) {
            meshes.forEach((mesh, j) => {
                mesh.geometry = geometry[j];
                mesh.userData.snapRanges = ranges[j];
            });
            const sample = {...atlas, room: {...atlas.room, charts: atlas.room.charts.map(c => ({...c}))}};
            const start = performance.now();
            bind(sample, meshes, options.room.page);
            const elapsed = performance.now() - start;
            if (i >= 2) times[label].push(elapsed);
            if (count === 0 && i === 0) {
                assert.ok(sample.transportMeshes === meshes, `${label}: the default houses take the whole-mesh shortcut`);
                const hash = createHash('sha256');
                for (const mesh of meshes) for (const name of attributes) {
                    const array = mesh.geometry.attributes[name].array;
                    hash.update(new Uint8Array(array.buffer, array.byteOffset, array.byteLength));
                }
                digests.set(label, hash.digest('hex'));
            }
        }
        if (digests.size === 2) assert.equal(digests.get('before'), digests.get('after'), 'default receiver buffers are byte-identical');
        const medians = Object.fromEntries(Object.entries(times).map(([label, samples]) =>
            [label, samples.sort((a, b) => a - b)[Math.floor(samples.length / 2)]]));
        console.log(JSON.stringify({refinishedRuns: count, triangles, meshes: meshes.length, medians}));
    }
    process.exit(0);
}

function taggedFaces(root, piece, part) {
    const rows = [];
    root.updateWorldMatrix(true, true);
    root.traverse(mesh => {
        for (const range of mesh.geometry?.userData.snapRanges || mesh.userData.snapRanges || []) {
            if (range.pieceId !== piece || range.bakePart !== part) continue;
            const {position} = mesh.geometry.attributes;
            for (let i = range.start; i + 2 < range.start + range.count; i += 3) {
                const vertices = [0, 1, 2].map(k => new THREE.Vector3().fromBufferAttribute(position, i + k)
                    .applyMatrix4(mesh.matrixWorld));
                if (new THREE.Triangle(...vertices).getArea() > 1e-10) rows.push({mesh, i, vertices});
            }
        }
    });
    return rows;
}

const vertexKey = p => p.toArray().map(x => Math.round(x * 1e6)).join(',');
const faceKey = vertices => {
    const keys = vertices.map(vertexKey);
    return keys.map((_, i) => [...keys.slice(i), ...keys.slice(0, i)].join('|')).sort()[0];
};
function addresses({mesh, i, vertices}) {
    return vertices.map((p, k) => {
        const {lmRoom, lmLightPage, uv3} = mesh.geometry.attributes;
        return [vertexKey(p), lmRoom.getX(i + k), lmLightPage.getX(i + k), uv3.getX(i + k), uv3.getY(i + k)];
    }).sort((a, b) => a[0].localeCompare(b[0]));
}

const triangle = [0, 0, 0, 1, 0, 0, 0, 1, 0];
const inner = [.1, .1, 0, .8, .1, 0, .1, .8, 0];
const owner = (pieceId, other = {}) => ({kind: 'run', buildingId: 'house', pieceId, bakePart: 'doors', ...other});
function surface(role, points, piece) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(points, 3));
    geometry.computeVertexNormals();
    geometry.setAttribute('uv3', new THREE.Float32BufferAttribute([0, 0, 1, 0, 0, 1], 2));
    geometry.userData.snapRanges = piece ? [{start: 0, count: 3, ...piece}] : [];
    return new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({name: role}));
}
function binding(sources, ...drawn) {
    const charts = sources.map((mesh, id) => {
        for (const name of attributes.slice(0, 2)) mesh.geometry.setAttribute(name,
            new THREE.Float32BufferAttribute([id, id, id], 1));
        return {id, mesh, faces: [0], room: id, page: id, rect: {x: 0, y: 0, w: 3, h: 3}};
    });
    const atlas = {key: 'fixture', room: {charts, pages: 3, rooms: []}};
    bindReceivers(atlas, drawn, 1024);
    return atlas;
}
for (const [label, sources, drawn, page, shortcut] of [
    ['whole mesh', [surface('cabinet', triangle, owner('a'))], surface('trim', triangle, owner('a')), 0, true],
    ['coplanar subtriangle', [surface('cabinet', triangle, owner('a')), surface('siding', inner, owner('b'))],
        surface('trim', inner, owner('a')), 0],
    ['other piece only', [surface('siding', triangle, owner('b'))], surface('trim', inner, owner('a')), -1],
    ['other part only', [surface('siding', triangle, owner('a', {bakePart: 'box'}))], surface('trim', inner, owner('a')), -1],
    ['other building only', [surface('siding', triangle, owner('a', {buildingId: 'shed'}))], surface('trim', inner, owner('a')), -1],
    ['no owner', [surface('cabinet', triangle)], surface('trim', triangle), -1],
    ['role first', [surface('cabinet', triangle, owner('a')), surface('trim', triangle, owner('b'))],
        surface('trim', inner, owner('a')), 1],
    ['exact wins over overlap', [surface('cabinet', triangle, owner('a')), surface('siding', inner, owner('a'))],
        surface('trim', inner, owner('a')), 1],
    ['ambiguous exact', [surface('cabinet', triangle, owner('a')), surface('siding', triangle, owner('a'))],
        surface('trim', triangle, owner('a')), -1],
    ['ambiguous overlap', [surface('cabinet', triangle, owner('a')), surface('siding', triangle, owner('a'))],
        surface('trim', inner, owner('a')), -1],
    ['opposite winding', [surface('cabinet', triangle, owner('a')),
        surface('siding', [...triangle.slice(0, 3), ...triangle.slice(6), ...triangle.slice(3, 6)], owner('a'))],
        surface('trim', triangle, owner('a')), 0],
]) {
    const atlas = binding(sources, drawn);
    assert.deepEqual([...drawn.geometry.attributes.lmLightPage.array], [page, page, page], label);
    if (shortcut) assert.equal(atlas.room.charts[0].mesh, drawn, label);
}

const half = [0, 0, 0, 1, 0, 0, .5, .5, 0];
const halves = [half, [0, 0, 0, .5, .5, 0, 0, 1, 0]];
for (const method of ['role', 'place', 'yard']) {
    const piece = owner('a'), role = method === 'role' ? 'cabinet' : 'trim';
    const mesh = (name, positions) => {
        const result = surface(name, positions, method === 'place' ? piece : null);
        if (method === 'yard') result.userData.yardPart = 'fixture';
        return result;
    };
    for (const [label, parts, scale, lit] of [
        ['half', [half], 1, false],
        ['duplicate half', [half, half], 1, false],
        ['duplicate and both halves', [half, ...halves], 1, true],
        ['three narrow pieces', [0, .49, .51].map((x, i) => {
            const y = [.49, .51, 1][i];
            return [0, 0, 0, 1-x, x, 0, 1-y, y, 0];
        }), 1, true],
        ['very small halves', halves, 1e-7, true],
        ['very small partial face', [half], 1e-7, false],
    ]) {
        const drawn = mesh(role, triangle.map(x => x * scale));
        const before = meshArea(drawn);
        binding(parts.map(points => mesh('cabinet', points.map(x => x * scale))), drawn);
        checkArea(before, meshArea(drawn), `${method}: ${label}`);
        assert.ok([...drawn.geometry.attributes.lmLightPage.array].every(page => lit ? page >= 0 : page === -1),
            `${method}: ${label} has the expected binding`);
    }
    const almost = mesh('cabinet', [0, 0, 0, 1, 0, 0, .0005, .9995, 0]);
    const drawn = mesh(role, triangle);
    binding([almost], drawn);
    checkArea(.5, meshArea(drawn), `${method}: the sub-threshold remainder stays in the mesh`);
    assert.deepEqual(new Set(drawn.geometry.attributes.lmLightPage.array), new Set([0, -1]),
        `${method}: coverage over 99.9% binds and preserves the remainder`);
}

// The same wall cut into other triangles, turned and far from the origin:
// Float32 rounding must not leave it unlit.
let seed = 1;
const random = () => (seed = seed * 48271 % 2147483647) / 2147483647;
for (const reach of [30, 150]) for (let turn = 0; turn < 40; turn++) {
    const rotation = new THREE.Quaternion().setFromEuler(new THREE.Euler(random() * 3, random() * 6, random() * 3));
    const at = new THREE.Vector3(random() * reach, random() * 20, -random() * reach);
    const p = (x, y) => new THREE.Vector3(x, y, 0).applyQuaternion(rotation).add(at).toArray();
    const cuts = [0, ...[random(), random(), random()].map(x => x * 8).sort((a, b) => a - b), 8];
    const parts = cuts.slice(1).flatMap((x, i) => [[...p(cuts[i], 0), ...p(x, 0), ...p(x, 2)], [...p(cuts[i], 0), ...p(x, 2), ...p(cuts[i], 2)]]);
    const drawn = surface('cabinet', [...p(0, 0), ...p(8, 0), ...p(0, 2)]);
    binding(parts.map(points => surface('cabinet', points)), drawn);
    // Only hairline gaps along the cuts may stay without light.
    const {position, lmLightPage} = drawn.geometry.attributes, face = new THREE.Triangle();
    let lit = 0;
    for (let i = 0; i < position.count; i += 3) if (lmLightPage.getX(i) >= 0) {
        lit += face.set(...[0, 1, 2].map(k => new THREE.Vector3().fromBufferAttribute(position, i + k))).getArea();
    }
    assert.ok(Math.abs(lit - 8) < .008, `lit ${lit} of 8 at ${reach}, turn ${turn}`);
}

// Donors of two roles that share a cut only touch, however it is rounded.
for (let turn = 0; turn < 40; turn++) {
    const rotation = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), random() * 6);
    const at = new THREE.Vector3(random() * 30, random() * 20, -random() * 30), cut = 1 + random() * 6;
    const p = (x, y) => new THREE.Vector3(x, y, 0).applyQuaternion(rotation).add(at).toArray();
    const quad = (role, a, b) => [[...p(a, 0), ...p(b, 0), ...p(b, 2)], [...p(a, 0), ...p(b, 2), ...p(a, 2)]].map(points => surface(role, points, owner('a')));
    const drawn = surface('trim', [...p(0, 0), ...p(8, 0), ...p(0, 2)], owner('a'));
    binding([...quad('cabinet', 0, cut), ...quad('siding', cut, 8)], drawn);
    const used = new Set([...drawn.geometry.attributes.lmLightPage.array].filter(page => page >= 0));
    assert.ok(used.size > 1, `both roles light the face, turn ${turn}`);
}

// Copies one Float32 step apart, on either side of a search cell's edge.
{
    const wall = x => [x, 0, 0, x, 0, 3, x, 3, 0];
    const drawn = surface('cabinet', wall(400 - 2 ** -15));
    binding([surface('cabinet', wall(400 + 2 ** -15))], drawn);
    assert.ok([...drawn.geometry.attributes.lmLightPage.array].every(page => page === 0), 'lit across a cell edge');
}

{
    const drawn = surface('trim', [...triangle, 0, 0, 0, 1, 0, 0, .5, 1e-9, 0]);
    drawn.geometry.setAttribute('uv3', new THREE.Float32BufferAttribute(new Float32Array(12), 2));
    binding([surface('cabinet', triangle.map(x => x + 5))], drawn);
    assert.equal(drawn.geometry.attributes.position.count, 3, 'a sliver is not drawn, a face without light is');
}

for (const role of ['trim', 'cabinet']) {
    const drawn = surface(role, triangle, owner('a'));
    const peer = surface('cabinet', half, owner('a'));
    const source = surface('cabinet', triangle, owner('a'));
    const atlas = binding([source], drawn, peer);
    assert.equal(atlas.room.charts[0].mesh, source, `${role}: the shortcut leaves the source for its role peer`);
    assert.ok(drawn.geometry.attributes.lmLightPage.array.every(page => page === 0));
    assert.ok(peer.geometry.attributes.lmLightPage.array.every(page => page === 0));
}

{
    const root = new THREE.Group(), plan = {site: {furniture: [{id: 'fixture', kind: 'chair'}]}};
    const drawn = surface('trim', triangle, owner('fixture', {kind: 'furniture'}));
    root.add(drawn);
    const duplicate = surface('cabinet', triangle);
    const unique = surface('cabinet', triangle.map((v, i) => i % 3 === 0 ? v + 2 : v));
    const reverse = surface('cabinet', [...triangle.slice(0, 3), ...triangle.slice(6), ...triangle.slice(3, 6)]);
    const cap = surface('viewing_wall_top', triangle);
    const detached = surface('lawn', triangle.map((v, i) => i % 3 === 0 ? v + 4 : v));
    const detachedCopy = surface('lawn', [...detached.geometry.attributes.position.array]);
    detachedCopy.userData.bakeOnlyReceiver = true;
    const cut = new THREE.Group();
    cut.userData.viewingWalls = 'cut';
    const unlitCutWall = surface('trim', triangle);
    cut.add(unlitCutWall);
    const cliff = surface('lawn', triangle.map((v, i) => i % 3 === 2 ? v + 9 : v));
    cliff.geometry.userData.bakeHeightfield = true;
    root.add(cliff);
    root.add(cut);
    const atlas = binding([duplicate, unique, reverse, cap, detached], drawn, detachedCopy, unlitCutWall);
    const copies = await modelCopies(root, plan);
    const {scene, buffers} = await exportScene({root, atlas, copies, plan, lamps: [], points: placePoints(copies, {page: 1024})});
    assert.equal(scene.figures.unboundCharts, 3);
    assert.equal(scene.figures.unboundChartArea, 1.5);
    assert.ok(scene.groups.find(g => g.name === 'models').count > 1, 'the model face is split for points');
    assert.equal(scene.groups.find(g => g.name === 'receivers').count, 1);
    assert.deepEqual([...buffers.chart].slice(0, 2), [4, 4], 'the detached bake-only receiver is retained');
    assert.ok(scene.problems.some(p => p.reason === 'Drawn faces missing from baked scene' && p.faces.includes(0)),
        'reports the unlit cut wall face that has no blocker or model fallback');
    assert.ok(scene.problems.some(p => p.reason === 'Steep terrain has no baked light' && p.material === 'lawn'));
}

const laundry = structuredClone(input.bath);
laundry.buildings[0].runs = [{id: 'run:0', host: laundry.buildings[0].runs[0].host, at: 10, kind: 'built_in',
    elements: [{type: 'laundry', variant: 'single', width_in: 27}]}];
const shower = input.bath.buildings[0].runs.find(r => r.elements.some(e => e.type === 'shower')).id;
input.kit.materials.shower_tile = {asset: 'demo-tile', color: '#40535d'};

{
    const plan = structuredClone(input.kitchen), root = await boot(plan);
    const neutral = buildAtlas(bakeSource(root), plan, options);
    const base = areaChecked(root, plan, (root, plan) => buildAtlas(root, plan, options), 'default');
    const building = plan.buildings[0], room = building.rooms[0];
    const lamp = {device: 'kitchen', building: building.id, level: room.level, room: room.id,
        at: [...[0, 1].map(i => room.polygon.reduce((n, p) => n + p[i], 0) / room.polygon.length), 7]};
    const before = bakeLayout(neutral, options, [lamp]).entries.kitchen;
    const defaultEntry = bakeLayout(base, options, [lamp]).entries.kitchen;
    assert.ok(before?.key && before.grid && before.location, 'the default lamp has an exact bake address');
    assert.deepEqual(defaultEntry, before, 'default binding preserves lamp and grid keys');

    const finished = structuredClone(plan);
    finished.buildings[0].runs.find(run => run.id === 'run:1').materials = {backsplash: {id: 'stainless'}};
    const drawn = await boot(finished), tag = 'kitchen-run-backsplash';
    const raw = taggedFaces(drawn, 'run:1', tag);
    const atlas = areaChecked(drawn, finished, (root, plan) => buildAtlas(root, plan, options), 'stainless backsplash');
    const bound = taggedFaces(drawn, 'run:1', tag);
    assert.ok(raw.length && bound.length, 'the fixture draws a backsplash');
    checkArea(areaOf(raw), areaOf(bound), 'stainless backsplash');
    assert.ok(bound.every(({mesh, i}) => mesh.material.name === 'stainless' && mesh.geometry.attributes.lmLightPage.getX(i) >= 0),
        'every stainless backsplash face has a light map');
    assert.equal(layout(atlas), layout(base), 'the stainless backsplash keeps the atlas key, chart IDs and chart addresses');
    const after = bakeLayout(atlas, options, [lamp]).entries.kitchen;
    assert.notEqual(after.key, before.key, 'the affected lamp rebakes');
    assert.notEqual(after.grid, before.grid, 'the affected grid rebakes');
    assert.equal(after.location, before.location, 'the affected lamp keeps its page addresses');
    assert.deepEqual(after.pages, before.pages);
}

{
    const plan = structuredClone(input.kitchen);
    plan.materials = {...plan.materials, siding: {id: 'trim'}, roof: {id: 'floor'}};
    const root = await boot(plan), atlas = areaChecked(root, plan, bakedAtlas, 'smooth siding and roof');
    const copies = await modelCopies(root, plan);
    const {scene, buffers} = await exportScene({root, atlas, copies, plan, lamps: [], points: placePoints(copies, {page: 1024})});
    const written = new Set(buffers.chart.filter((_, i) => i % 2 === 0));
    for (const [role, original, finish] of [['siding', 'board_and_batten', 'painted_trim'], ['roof', 'standing_seam', 'wood_floor']]) {
        const charts = atlas.room.charts.filter(chart => chart.mesh.material.name === role && chart.mesh.material.userData.bakeMaterialId === original);
        const omitted = charts.filter(chart => materialParts(chart).length === 0);
        assert.ok(omitted.length > 10, `the neutral ${role} has its detail strips (${omitted.length}/${charts.length})`);
        assert.ok(omitted.every(chart => !written.has(chart.id)), `no neutral ${role} strip is exported`);
        assert.ok(charts.some(chart => written.has(chart.id) && materialParts(chart).some(({mesh}) => mesh.material.userData.bakeMaterialId === finish)),
            `the drawn ${role} is exported`);
    }
    assert.ok(scene.figures.unboundCharts > 0 && scene.figures.unboundChartArea > 0);
}

const cases = [
    {name: 'trim doors in High', plan: input.kitchen, run: 'run:0', slots: {doors: {id: 'painted_trim'}, box: {id: 'painted_trim'}},
        part: 'doors', role: 'trim', atlasFor: buildAtlas},
    {name: 'trim doors from a cached atlas', plan: input.kitchen, run: 'run:0',
        slots: {doors: {id: 'painted_trim'}, box: {id: 'painted_trim'}}, part: 'doors', role: 'trim', atlasFor: cachedAtlas},
    {name: 'trim doors', plan: input.kitchen, run: 'run:0', slots: {doors: {id: 'painted_trim'}, box: {id: 'painted_trim'}}, part: 'doors', role: 'trim'},
    {name: 'household doors', plan: input.kitchen, run: 'run:0', slots: {doors: {id: 'demo-custom'}, box: {id: 'demo-custom'}}, part: 'doors', role: 'cabinet'},
    {name: 'tiled apron sink', plan: input.kitchen, run: 'run:0', slots: {sink: {id: 'shower_tile'}}, part: 'sink', role: 'shower_tile'},
    {name: 'stainless laundry appliance', plan: laundry, run: 'run:0', slots: {appliance: {id: 'stainless'}}, part: 'appliance', role: 'stainless'},
    {name: 'stainless bath frame', plan: input.bath, run: shower, slots: {frame: {id: 'stainless'}}, part: 'frame', role: 'stainless'},
    {name: 'tiled bath fixture', plan: input.bath, run: 'run:0', slots: {fixture: {id: 'shower_tile'}}, part: 'fixture', role: 'shower_tile'},
];
input.kitchen.buildings[0].runs[0].elements[0].style = 'apron';
for (const {name, plan, run, slots, part, role, atlasFor = bakedAtlas} of cases) {
    // Use the same neutral-source path on both sides of the slot edit.
    plan.buildings[0].rooms[0].floor_material = {color: '#987654'};
    const base = await boot(plan), defaultAtlas = areaChecked(base, plan, atlasFor, `${name} default`);
    const finished = structuredClone(plan);
    const item = finished.buildings[0].runs.find(r => r.id === run);
    item.materials = {...item.materials, ...slots};
    const root = await boot(finished), atlas = areaChecked(root, finished, atlasFor, name);
    assert.equal(layout(atlas), layout(defaultAtlas), `${name} keeps the atlas addresses`);
    const tag = `kitchen-run-${part}`;
    const drawn = taggedFaces(root, run, tag), initial = taggedFaces(base, run, tag);
    const expected = new Map(initial.map(row => [faceKey(row.vertices), row]));
    assert.ok(drawn.length && initial.length, `${name} has tagged faces (${drawn.length}/${initial.length})`);
    assert.deepEqual(new Set(drawn.map(row => row.mesh.material.name)), new Set([role]), name);
    const membership = (atlas) => {
        const result = new Map();
        for (const chart of atlas.room.charts) for (const {mesh, faces} of materialParts(chart)) {
            if (!result.has(mesh)) result.set(mesh, new Map());
            for (const f of faces) result.get(mesh).set(f, chart.id);
        }
        return result;
    };
    const neutralCharts = membership(defaultAtlas), drawnCharts = membership(atlas);
    for (const row of drawn) {
        const source = expected.get(faceKey(row.vertices));
        assert.ok(source, `${name} has a neutral twin`);
        assert.ok(source.mesh.geometry.attributes.lmLightPage.getX(source.i) >= 0, `${name} source chart`);
        const expectedChart = neutralCharts.get(source.mesh)?.get(source.i / 3);
        assert.ok(Number.isInteger(expectedChart), `${name} source chart ID`);
        assert.equal(drawnCharts.get(row.mesh)?.get(row.i / 3), expectedChart, `${name} chart ID`);
        assert.deepEqual(addresses(row), addresses(source), `${name} room, page and UVs`);
    }
    if (name === 'trim doors') {
        const copies = await modelCopies(root, finished);
        const doors = new Map();
        for (const {mesh, i} of drawn) {
            if (!doors.has(mesh)) doors.set(mesh, new Set());
            doors.get(mesh).add(i);
        }
        for (const copy of copies) for (const {part} of copy.meshes) {
            for (const i of doors.get(part.node) || []) {
                assert.ok(!(part.ranges ?? [{start: part.start, end: part.start + part.count}])
                    .some(r => r.start <= i && i < r.end), 'modelCopies excludes drawn doors');
            }
        }
        const {scene, buffers} = await exportScene({root, atlas, copies, plan: finished, lamps: [],
            points: placePoints(copies, {page: 1024, pages: atlas.room.pages})});
        const triangles = ({first, count}) => Array.from({length: count}, (_, f) => faceKey([0, 1, 2]
            .map(k => new THREE.Vector3().fromArray(buffers.pos, (first + f) * 9 + k * 3))));
        const models = scene.groups.find(g => g.name === 'models');
        const receivers = new Set(triangles({first: 0, count: models.first}));
        assert.ok(triangles(models).every(key => !receivers.has(key)),
            'no receiver triangle is also exported as a model face');
    }
    console.log(`${name}: ${drawn.length} faces retain their neutral chart, page and UVs`);
}
"""


if __name__ == '__main__':
    demo_kit = kit('modern_farmhouse')
    demo_kit['manifest'] = {'demo-custom': {'household': True, 'params': {'tint': '#384c5e'}}}
    benchmark = '--benchmark' in sys.argv
    baseline = Path(sys.argv[sys.argv.index('--baseline') + 1]).read_text(encoding='utf-8') if '--baseline' in sys.argv else None
    code, output = run_node(PREFIX + SCRIPT, {
        'root': ROOT.as_posix(), 'kitchen': flatten(kitchen_demo_model()),
        'bath': flatten(bath_vanities_demo_model(wet=True, shower_options=True)), 'kit': demo_kit,
        'benchmark': benchmark, 'baseline': baseline,
    }, timeout=600 if benchmark else 180)
    print(output, end='')
    assert code == 0
