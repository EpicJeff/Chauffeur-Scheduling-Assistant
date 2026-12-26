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
function cachedAtlas(root, plan) {
    const source = bakeSource(root);
    const packed = packAtlas(buildAtlas(source, plan, options), covered(source));
    return applyAtlas(packed, root, options);
}

if (input.benchmark) {
    const plan = structuredClone(input.kitchen), building = plan.buildings[0];
    plan.buildings = Array.from({length: 12}, (_, i) => ({...structuredClone(building),
        id: `demo-${i}`, position: [i * 90, 0]}));
    const root = await boot(plan), source = bakeSource(root);
    const atlas = buildAtlas(source, plan, options);
    const meshes = bakeReceiverRoots(root).flatMap(node => prepareReceivers(node, plan));
    const charts = atlas.room.charts.map(c => ({...c}));
    const times = [];
    for (let i = 0; i < 22; i++) {
        const sample = {...atlas, room: {...atlas.room, charts: charts.map(c => ({...c}))}};
        const start = performance.now();
        bindReceivers(sample, meshes, options.room.page);
        const elapsed = performance.now() - start;
        assert.equal(sample.transportMeshes, meshes, 'the default house takes the whole-mesh shortcut');
        if (i >= 5) times.push(elapsed);
    }
    const hash = createHash('sha256');
    for (const mesh of meshes) for (const name of attributes) {
        const array = mesh.geometry.attributes[name].array;
        hash.update(new Uint8Array(array.buffer, array.byteOffset, array.byteLength));
    }
    const triangles = meshes.reduce((n, m) => n + m.geometry.attributes.position.count / 3, 0);
    const median = times.sort((a, b) => a - b)[Math.floor(times.length / 2)];
    const digest = hash.digest('hex');
    assert.equal(digest, '18f7c1282b9faea3b180f5a7a6fa693c9be9ec6e964e012fd84bee0289a132bf');
    console.log(`${triangles} triangles, ${meshes.length} meshes, median binding ${median.toFixed(2)} ms, ${digest}`);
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
function binding(sources, drawn) {
    const charts = sources.map((mesh, id) => {
        for (const name of attributes.slice(0, 2)) mesh.geometry.setAttribute(name,
            new THREE.Float32BufferAttribute([id, id, id], 1));
        return {id, mesh, faces: [0], room: id, page: id, rect: {x: 0, y: 0, w: 3, h: 3}};
    });
    const atlas = {key: 'fixture', room: {charts, pages: 3, rooms: []}};
    bindReceivers(atlas, [drawn], 1024);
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

{
    const root = new THREE.Group(), plan = {site: {furniture: [{id: 'fixture', kind: 'chair'}]}};
    const drawn = surface('trim', triangle, owner('fixture', {kind: 'furniture'}));
    root.add(drawn);
    const duplicate = surface('cabinet', triangle);
    const unique = surface('cabinet', triangle.map((v, i) => i % 3 === 0 ? v + 2 : v));
    const reverse = surface('cabinet', [...triangle.slice(0, 3), ...triangle.slice(6), ...triangle.slice(3, 6)]);
    const atlas = binding([duplicate, unique, reverse], drawn);
    const copies = await modelCopies(root, plan);
    const {scene, buffers} = await exportScene({root, atlas, copies, plan, lamps: [], points: placePoints(copies, {page: 1024})});
    assert.equal(scene.figures.unboundCharts, 3);
    assert.equal(scene.figures.unboundChartArea, 1.5);
    assert.ok(scene.groups.find(g => g.name === 'models').count > 1, 'the model face is split for points');
    assert.equal(scene.groups.find(g => g.name === 'receivers').count, 2);
    assert.deepEqual([...buffers.chart].slice(0, 4), [1, 1, 2, 2], 'unique and reverse-facing neutral faces are retained');
}

const laundry = structuredClone(input.bath);
laundry.buildings[0].runs = [{id: 'run:0', host: laundry.buildings[0].runs[0].host, at: 10, kind: 'built_in',
    elements: [{type: 'laundry', variant: 'single', width_in: 27}]}];
const shower = input.bath.buildings[0].runs.find(r => r.elements.some(e => e.type === 'shower')).id;
input.kit.materials.shower_tile = {asset: 'demo-tile', color: '#40535d'};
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
    const base = await boot(plan), defaultAtlas = atlasFor(base, plan);
    const finished = structuredClone(plan);
    const item = finished.buildings[0].runs.find(r => r.id === run);
    item.materials = {...item.materials, ...slots};
    const root = await boot(finished), atlas = atlasFor(root, finished);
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
    code, output = run_node(PREFIX + SCRIPT, {
        'root': ROOT.as_posix(), 'kitchen': flatten(kitchen_demo_model()),
        'bath': flatten(bath_vanities_demo_model(wet=True, shower_options=True)), 'kit': demo_kit,
        'benchmark': '--benchmark' in sys.argv,
    }, timeout=180)
    print(output, end='')
    assert code == 0
