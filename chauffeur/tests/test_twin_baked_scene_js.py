"""Run the neutral scene exporter with an invented room and placed assets."""
import sys
from base64 import b64encode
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
const {exportScene, reportCoincidentReceivers} = await baked('scene_export');
const {buildTwin} = await import(file('static/twin/twin_generator.js'));
const {garagePose} = await import(file('static/twin/garage_door.js'));
const {rememberImport} = await import(file('static/twin/twin_library.js'));
const {runError} = await import(file('static/twin/kitchen_runs.js'));
const {roomFireplaceError} = await import(file('static/twin/room_fireplaces.js'));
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

{
    const {exportBakedHouse} = await baked('bake_job');
    const room = new THREE.Group(), surface = floor.clone();
    surface.geometry = floor.geometry.clone();
    room.add(surface);
    const house = {plan:{buildings:[],site:{}}, site:{lat:40,lon:-75}, live:{markers:[
        {kind:'light', placed:true, device_id:'runner-light', entity_id:'light.test', room:'yard', yard:true, at:[0,0,5]},
    ]}};
    let held = false, uploaded = false;
    const {files, message} = await exportBakedHouse({
        view:{holdDrawing:() => {held = true;}, kitMaterials:{}, materialManifest:{}},
        root:() => room, message:() => 'Model warning.',
    }, house, async (path, init) => {
        assert.ok(held);
        assert.match(path, /^api\/house\/atlases\/baked-/);
        assert.equal(init.method, 'PUT');
        uploaded = true;
        return new Response();
    }, new AbortController().signal);
    const scene = JSON.parse(new TextDecoder().decode(files['scene.json']));
    assert.ok(uploaded);
    assert.deepEqual(Object.keys(files).sort(), ['chart.i32','mat.u16','nor.f32','point.i32','pos.f32','scene.json','uv.f32']);
    assert.equal(files['pos.f32'].byteLength, scene.triangles * 9 * 4);
    assert.deepEqual(scene.lamps.map(lamp => lamp.id), ['runner-light']);
    assert.match(message, /Model warning\./);
}

{
    const root = new THREE.Group(), level = new THREE.Group();
    Object.assign(level.userData, {buildingId: 'house', levelId: 'L1'});
    root.add(level);
    const plan = {buildings: [{id: 'house', levels: [{id: 'L1', elevation: 0}]}], site: {}};
    const material = new THREE.MeshStandardMaterial({name: 'interior_wall'});
    function surface(parent, x) {
        const mesh = new THREE.Mesh(new THREE.PlaneGeometry(2, 2).rotateX(-Math.PI / 2), material);
        mesh.userData.merged = true;
        mesh.position.x = x;
        parent.add(mesh);
    }
    const imported = new THREE.Group();
    imported.userData.modelParts = [];
    level.add(imported);
    surface(level, 0);
    surface(root, 4);
    surface(imported, 8);
    const atlas = bakedAtlas(root, plan), copies = await modelCopies(root, plan);
    const {scene, buffers} = await exportScene({root, plan, atlas, copies,
        points: placePoints(copies, {page: 1024}), lamps: []});
    assert.deepEqual(scene.materials.filter(m => m.name === material.name).map(m => m.envShare ?? 1).sort(), [.3, 1]);
    for (const x of [0, 4, 8]) {
        const faces = [...buffers.mat].filter((_, i) => Math.abs(buffers.pos[9 * i] - x) <= 1);
        assert.ok(faces.length, `Missing exported surface at ${x}`);
        assert.ok(faces.every(id => (scene.materials[id].envShare ?? 1) === (x === 0 ? .3 : 1)));
    }
}

{
    const problems = [];
    const figures = {coincidentReceiverArea: 3.4e-9, coincidentReceiverShare: 3.4e-9 / 40924};
    reportCoincidentReceivers(figures, problems);
    assert.deepEqual(problems, []);
    assert.equal(figures.coincidentReceiverArea, 3.4e-9);
    reportCoincidentReceivers({coincidentReceiverArea: .01, coincidentReceiverShare: 1e-6}, problems);
    assert.deepEqual(problems, []);
    reportCoincidentReceivers({coincidentReceiverArea: .02, coincidentReceiverShare: 2e-6}, problems);
    assert.deepEqual(problems, [{reason: 'Coincident baked receivers remain', area: .02}]);
}

{
    const root = new THREE.Group(), plan = {buildings: []};
    function surface(name, width, segments, x, z) {
        const mesh = new THREE.Mesh(new THREE.PlaneGeometry(width, 2, segments, 1),
            new THREE.MeshStandardMaterial({name}));
        mesh.userData.merged = true;
        mesh.position.set(x, 0, z);
        root.add(mesh);
    }
    surface('base', 2, 1, 0, 0);
    surface('patio_concrete', 2, 2, 1, .0015);
    surface('trim', 1, 3, 0, .001);
    const atlas = bakedAtlas(root, plan), copies = await modelCopies(root, plan);
    const {scene} = await exportScene({root, plan, atlas, copies, points: placePoints(copies, {page: 1024}), lamps: []});
    assert.equal(scene.figures.coincidentReceiverArea, 0);
    assert.ok(Math.abs(scene.figures.receiverArea - 6) < 1e-6);
    assert.ok(Math.abs(scene.figures.coDrawnReceiverMaterials['patio_concrete from base'] - 2) < 1e-6);
    assert.ok(Math.abs(scene.figures.coDrawnReceiverMaterials['trim from base'] - 2) < 1e-6);
    assert.ok(scene.receiverCopies.length > 4);
    assert.equal(root.children.length, 3);
}

{
    // Normals fall on opposite sides of a .001-wide rounded bin but still
    // satisfy the plane comparison. Both receiver triangles must find the donor.
    const {resolveReceiverPlanes} = await baked('receiver_planes');
    const positions = [0, 0, 0, 1, 0, .00049, 0, 1, 0, .1, .1, 0, .7, .1, .6 * .00051, .1, .7, 0];
    const normals = Array.from({length: 6}, () => [0, 0, 1]).flat();
    const result = resolveReceiverPlanes({positions, normals,
        uvs: [0, 0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 1], mats: [0, 0], charts: [0, 0, 1, 0],
        rows: [{i: 0}, {i: 1}], materials: [{name: 'plane'}]});
    assert.equal(result.receivers.length, 1);
    assert.equal(result.copies.length, 1);
}

for (const indexed of [false, true]) for (const sliver of [false, true]) {
    const gaps = new THREE.Group();
    const plan = {site: {furniture: [{id: 'gaps', kind: 'chair'}]}};
    const pages = sliver ? [-1, -1, -1, 0] : [-1, 0, -1];
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(pages.flatMap((_, face) => {
        const x = face * .1;
        return [x, 0, 0, x + .05, 0, 0, x, sliver && face === 1 ? .00001 : .05, 0];
    }), 3));
    geometry.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(pages.flatMap(page => [page, page, page]), 1));
    geometry.setAttribute('uv3', new THREE.Float32BufferAttribute(pages.flatMap(() => [0, 0, 1, 0, 0, 1]), 2));
    if (indexed) geometry.setIndex(pages.flatMap((_, face) => [3 * face + 1, 3 * face + 2, 3 * face]));
    const mesh = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial());
    mesh.userData = {kind: 'furniture', pieceId: 'gaps'};
    gaps.add(mesh);
    const chart = {mesh, id: 0, page: 0, faces: [pages.indexOf(0)], rect: {x: 0, y: 0, w: 3, h: 3}};
    const atlas = {key: 'gaps', room: {charts: [chart], pages: 1, rooms: []}};
    const copies = await modelCopies(gaps, plan);
    assert.deepEqual(copies[0].meshes[0].part.ranges, [{start: 0, end: 3}, {start: 6, end: 9}]);
    const {scene, buffers} = await exportScene({root: gaps, atlas, copies, plan, lamps: [],
        points: placePoints(copies, {page: 64, pages: 1})});
    assert.deepEqual(scene.groups.map(({count}) => count), [1, 0, 2, Number(sliver)]);
    const faces = Array.from({length: scene.triangles}, (_, i) => {
        const offset = i * 9;
        return Math.round(10 * Math.min(buffers.pos[offset], buffers.pos[offset + 3], buffers.pos[offset + 6]));
    });
    assert.deepEqual(faces.sort((a, b) => a - b), pages.map((_, i) => i));
}

// Real opening builders create rigid door leaves and a tracked, skinned garage leaf.
{
    const plan = structuredClone(input.demo);
    const building = plan.buildings[0];
    const door = building.openings.find(opening => opening.kind === 'door');
    const window = building.openings.find(opening => opening.kind === 'window');
    const garage = {...door, id: 'test-garage', kind: 'garage', wall: 'w2', at: 21, width: 8};
    const slider = {...door, id: 'test-slider', kind: 'slider', wall: 'w2', at: 8, width: 6};
    building.openings = building.openings.filter(opening => opening.wall !== garage.wall);
    if (!building.openings.includes(door)) {
        door.wall = 'w0'; door.at = 4;
        building.openings.push(door);
    }
    if (!building.openings.includes(window)) {
        window.wall = 'w0'; window.at = 13;
        building.openings.push(window);
    }
    building.openings.push(garage, slider);
    const asset = 'import-baked-test-cabinet';
    const kitchen = {id: 'run:0', at: 10, host: {wall: 'w1', side: 'left'},
        elements: [{type: 'fridge', width_in: 36, model: asset, upper: {type: 'none'}}]};
    building.runs = [kitchen];
    const fireplace = {id: 'fire:0', host: {wall: 'w3', side: 'left'}, at: 12,
        placement: 'breast', width_ft: 6, depth_ft: 2, model: asset};
    building.fireplaces = [fireplace];
    const stair = building.porches[0].stairs[0];
    stair.materials = {tread: {id: 'trim'}};
    assert.equal(runError(building, kitchen), null);
    assert.equal(roomFireplaceError(building, fireplace), null);
    rememberImport({id: asset, kind: 'furniture', model: 'model.glb', files: {'model.glb': true},
        size: [.6, 1.5, .6], keep_materials: true});
    globalThis.ProgressEvent ||= class extends Event {};
    const oldFetch = globalThis.fetch;
    window.chfBase = 'http://localhost/';
    globalThis.fetch = async request => {
        const url = request.url || String(request);
        return url.includes(asset) && url.endsWith('.glb')
            ? new Response(Buffer.from(input.model, 'base64')) : new Response(null, {status: 404});
    };
    async function build() {
        const twin = buildTwin(plan, input.kit, 'low', {viewing: true});
        await twin.ready;
        const atlas = bakedAtlas(twin.root, plan);
        let moving;
        twin.root.traverse(node => { if (node.userData.garageOpening) moving = node; });
        assert.ok(moving, 'real garage builder emitted a moving leaf');
        return {root: twin.root, atlas, moving};
    }
    async function bake({root, atlas}) {
        const copies = await modelCopies(root, plan);
        const points = placePoints(copies, {page: 1024});
        const output = await exportScene({root, atlas, copies, points, lamps: [], plan, textureAverage: () => [1, 1, 1]});
        return {output, copies};
    }
    const closed = await build(), open = await build();
    globalThis.fetch = oldFetch;
    delete window.chfBase;
    garagePose(open.moving, 1);
    const {output, copies} = await bake(closed);
    const {scene} = output;
    for (const name of ['interior_wall', 'floor', 'ceiling']) {
        assert.ok(scene.materials.some(row => row.name === name && row.envShare === .3),
            `The generated viewing scene exports indoor environment share for ${name}`);
    }
    console.log('Viewing demo', JSON.stringify({pages: scene.pages, charts: scene.charts.length,
        receivers: scene.groups.find(row => row.name === 'receivers').count,
        covers: scene.groups.find(row => row.name === 'covers').count,
        receiverOnly: scene.receiverOnly, figures: scene.figures}));
    const wallTops = [];
    closed.root.traverse(node => { if (node.material?.name === 'viewing_wall_top') wallTops.push(node); });
    assert.ok(wallTops.length, 'viewing demo generates cut wall tops');
    assert.ok(!closed.atlas.room.charts.some(chart => wallTops.includes(chart.mesh)));
    assert.ok(!scene.materials.some(material => material.name === 'viewing_wall_top'));
    assert.ok(!copies.some(copy => copy.meshes.some(mesh => wallTops.includes(mesh.part.node))));
    assert.equal(scene.figures?.coincidentReceiverArea, 0);
    assert.ok(scene.figures?.copiedReceiverArea > 0, 'the viewing build has matching wall faces');
    const ids = [door, window, garage, slider].map(piece => `opening:${building.id}:${piece.id}`);
    const runId = `run:${building.id}:${kitchen.id}`;
    ids.push(runId, `room_fireplace:${building.id}:${fireplace.id}`, `porch_stair:${building.id}:${stair.id}`);
    for (const id of ids) {
        assert.ok(output.scene.models.some(model => model.id === id), id);
        const copy = copies.find(copy => copy.id === id);
        if (id.startsWith('run:')) assert.ok(copy.meshes.some(mesh => mesh.part.node.geometry.userData.bakeExcluded),
            'the imported refrigerator reached the points walk');
    }
    const {output: openOutput} = await bake(open);
    assert.deepEqual(openOutput, output, 'the sensor pose must not change the export');
    const pointMap = await readPoints(output.pointFile, output.scene.points.raw);
    const closedBound = await applyPoints(closed.root, plan, pointMap, output.scene.models);
    const bound = await applyPoints(open.root, plan, pointMap, output.scene.models);
    const faceNumbers = result => result.lit.map(({id, parts}) =>
        [id, ...parts.map(part => part.geometry.attributes.bakedPoint.array)]);
    assert.deepEqual(faceNumbers(bound), faceNumbers(closedBound));
    assert.deepEqual(bound.unlit, []);
    const incomplete = new Map(pointMap), savedRun = incomplete.get(runId);
    assert.ok(savedRun.parts.length > 1);
    incomplete.set(runId, {...savedRun, parts: savedRun.parts.slice(1)});
    const unpaired = await applyPoints(open.root, plan, incomplete, output.scene.models);
    assert.deepEqual(unpaired.unlit.map(({id}) => id), [runId]);
    assert.ok(!unpaired.lit.some(({id}) => id === runId));
    assert.equal(open.moving.userData.garageOpening.travel, 1);
    for (let face = 0; face < output.scene.triangles; face++) {
        assert.ok(output.buffers.chart[face * 2] < 0 || output.buffers.point[face * 3] < 0,
            'a triangle cannot have both a lightmap chart and points');
    }
    const {createBakedFrame} = await baked('frame');
    const {createPieceVisibility} = await import(file('static/twin/twin_visibility.js'));
    const visibility = createPieceVisibility();
    const frame = createBakedFrame({renderer: {}, scene: open.root, plan, manifest: output.scene,
        points: pointMap, sum: {texture: new THREE.DataArrayTexture()}, pieceVisibility: visibility});
    await frame.apply();
    assert.deepEqual(frame.stats().unlitModels, []);
    const leaf = open.moving.children.find(node => node.isSkinnedMesh);
    const draw = leaf.children.find(node => node.material?.userData.bakedFrame === 'model');
    assert.ok(draw?.isSkinnedMesh && draw.skeleton === leaf.skeleton, 'the Baked leaf follows the original track');
    const pointNumbers = draw.geometry.attributes.bakedPoint.array.slice();
    const openCorner = draw.getVertexPosition(0, new THREE.Vector3());
    garagePose(open.moving, 0);
    frame.beforeRender();
    assert.ok(draw.getVertexPosition(0, new THREE.Vector3()).distanceTo(openCorner) > .1);
    assert.deepEqual(draw.geometry.attributes.bakedPoint.array, pointNumbers);
    visibility.set([kitchen.id], []);
    visibility.apply(open.root);
    frame.beforeRender();
    let hiddenRun = 0;
    open.root.traverse(node => {
        if (node.material?.userData.bakedFrame !== 'model') return;
        for (const range of node.userData.snapRanges.filter(range => range.pieceId === kitchen.id)) {
            assert.equal(range.frameRow.pieceVisible, false);
            hiddenRun++;
        }
    });
    assert.ok(hiddenRun);
    frame.restore();
    assert.equal(draw.parent, null);
    console.log('Augmented demo', JSON.stringify({models: output.scene.models.map(({id, count}) => [id, count]),
        groups: output.scene.groups, skips: output.scene.skipped}));
}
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
assert.deepEqual(scene.skipped, {glass: 1, robot: 1, 'unowned solid: Mesh': 1});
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
assert.ok(authoredGlow.scene.models.some(model => model.id === 'furniture:authored-glow'));
const authoredGlowRows = authoredGlow.scene.materials.filter(m => m.glow.some(v => v > 0));
assert.equal(authoredGlowRows.length, 1, 'steady emission exports exactly once');
assert.deepEqual(authoredGlowRows[0].glow, fixed.material.emissive.toArray());
assert.ok(!authoredGlow.scene.problems.some(problem => problem.copy === 'furniture:authored-glow'));
// Use the real lamp builder and visibility hook on two batched copies.
const {buildFixtureModels, SOURCE_LAYER} = await import(file('static/twin/fixture_models.js'));
const {createPieceVisibility} = await import(file('static/twin/twin_visibility.js'));
const fixture = {id: 'one', shape: 'model', model: 'lamp', at: [0, 0, 4]};
const fixturePlan = {light_fixtures: {'light.test': [fixture, {...fixture, id: 'two', at: [4, 0, 4]}]}};
const loadLamp = async () => {
    const group = new THREE.Group();
    for (const key of ['base', 'shade']) {
        const mesh = new THREE.Mesh(new THREE.BoxGeometry(.01, .01, .01).translate(key === 'base' ? 0 : .05, 0, 0), new THREE.MeshStandardMaterial());
        mesh.userData.partKey = key;
        group.add(mesh);
    }
    return group;
};
const lampsBuilt = buildFixtureModels(fixturePlan, {}, 'low', {load: loadLamp});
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
const {createBakedFrame} = await baked('frame');
const lampsFrame = createBakedFrame({renderer: {}, scene: lampsBuilt.group, plan: fixturePlan,
    manifest: {page: 1024, pages: 1, models: lampPoints.models},
    points: savedLamps, sum: {texture: new THREE.DataArrayTexture()}, pieceVisibility});
const maskedPositions = batch.slice();
const savedPerformance = globalThis.performance;
let fixtureTime = 0, fixturePauses = 0;
globalThis.performance = {now: () => (fixtureTime += 6)};
try {
    await lampsFrame.apply({pause: async () => {
        fixturePauses++;
        assert.deepEqual(batch, maskedPositions);
    }});
    assert.ok(fixturePauses > 1);
    assert.deepEqual(lampsFrame.stats().unlitModels, []);
    let paintedParts = 0;
    lampsBuilt.group.traverse(node => {
        if (node.material?.userData.bakedFrame !== 'model') return;
        for (const range of node.userData.snapRanges.filter(range => range.fixtureId === 'one')) {
            assert.equal(range.frameRow.pieceVisible, false);
            paintedParts++;
        }
    });
    assert.equal(paintedParts, 2);
} finally {
    globalThis.performance = savedPerformance;
    lampsFrame.dispose();
}
pieceVisibility.restore();
const lampExport = await exportScene({root: lampsBuilt.group, atlas: bakedAtlas(lampsBuilt.group, fixturePlan),
    copies: lampCopies, points: lampPoints, lamps: [{device: 'light.test', emitters: [{shape: 'point',
        position: [0, 1, 0], range: 10, output_lm: 100, output_fraction: 1, model_fixture_id: 'one'}]}], plan: fixturePlan});
assert.deepEqual(lampExport.scene.groups.slice(2).map(group => group.count), [48, 0]);
assert.deepEqual(lampExport.scene.owners.map(({id, count, casts}) => [id, count, casts]),
    [['fixture:one', 24, true], ['fixture:two', 24, true]]);
assert.ok(lampExport.scene.owners.every(({box}) => box[3] - box[0] > .05));
assert.ok(lampExport.scene.lamps[0].samples.every(({fixture}) => fixture === 'one'));

for (const id of ['one', 'fixture:one']) {
    const single = {light_fixtures: {'light.test': [fixture]}};
    const previous = buildFixtureModels(single, {}, 'low', {load: loadLamp});
    await previous.ready;
    const visibility = createPieceVisibility();
    visibility.set([id], []);
    visibility.apply(previous.group);
    // The namespaced filter can hide the batch row independently of the root.
    const model = previous.entries.get('one').model;
    if (id === 'fixture:one') model.visible = false;
    assert.equal(model.visible, false);
    const rebuilt = buildFixtureModels(fixturePlan, {}, 'low', {previous, load: loadLamp});
    await rebuilt.ready;
    const frame = createBakedFrame({renderer: {}, scene: rebuilt.group, plan: fixturePlan,
        manifest: {page: 1024, pages: 1, models: lampPoints.models}, points: savedLamps,
        sum: {texture: new THREE.DataArrayTexture()}, pieceVisibility: visibility});
    await frame.apply();
    assert.deepEqual(frame.stats().unlitModels, [], id);
    frame.dispose();
}

for (const sound of [false, true]) {
    const root = new THREE.Group(), plan = {site: {furniture: [{id: 'a'}, {id: 'b'}]}};
    const geometry = new THREE.PlaneGeometry(.15, .15, 2, 1).toNonIndexed();
    geometry.userData.bakeExcluded = true;
    const material = new THREE.MeshStandardMaterial();
    const bad = new THREE.Mesh(geometry, material);
    bad.userData.snapRanges = [[0, 6, 'a'], [6, 4, 'b'], [10, 2, 'a']].map(([start, count, pieceId]) =>
        ({start, count, kind: 'furniture', pieceId}));
    root.add(bad);
    if (sound) {
        const mesh = new THREE.Mesh(geometry, material);
        mesh.userData = {kind: 'furniture', pieceId: 'a'};
        root.add(mesh);
    }
    const atlas = bakedAtlas(root, plan);
    const copies = await modelCopies(root, plan), points = placePoints(copies, {page: 1024});
    const {scene} = await exportScene({root, atlas, copies, points, plan, lamps: []});
    assert.deepEqual(scene.models, []);
    assert.deepEqual(scene.problems.map(row => row.copy), ['furniture:a', 'furniture:b']);
    const frame = createBakedFrame({renderer: {}, scene: root, plan,
        manifest: {...scene, pages: 1}, points: new Map(), sum: {texture: new THREE.DataArrayTexture()}});
    await frame.apply();
    assert.deepEqual(frame.stats().unlitModels.map(row => row.id), ['furniture:a', 'furniture:b']);
    frame.dispose();
}

{
    const root = new THREE.Group(), geometry = new THREE.PlaneGeometry(.5, .5, 2, 1).toNonIndexed();
    geometry.setAttribute('uv3', geometry.attributes.uv);
    geometry.setDrawRange(1, 9);
    const mesh = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial());
    mesh.name = 'offset draw';
    root.add(mesh);
    const chart = {mesh, id: 0, page: 0, faces: [1], rect: {x: 0, y: 0, w: 3, h: 3}};
    const atlas = {key: 'offset', room: {charts: [chart], pages: 1, rooms: []}};
    const copies = await modelCopies(root, {});
    const {scene} = await exportScene({root, atlas, copies, plan: {}, lamps: [],
        points: placePoints(copies, {page: 1024})});
    assert.equal(scene.groups[3].count, 0);
    assert.ok(scene.problems.some(row => row.mesh === 'offset draw'));
}

for (const ownerRange of [false, true]) {
    const root = new THREE.Group(), geometry = new THREE.PlaneGeometry(.5, .5, 2, 1).toNonIndexed();
    const mesh = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial());
    mesh.name = 'loose blocker tail';
    if (ownerRange) mesh.userData.snapRanges = [{start: 0, count: 10, pieceId: 'wall'}];
    else geometry.setDrawRange(0, 10);
    root.add(mesh);
    const {scene} = await exportScene({root, atlas: bakedAtlas(root, {}), copies: [], plan: {}, lamps: [],
        points: placePoints([], {page: 1024})});
    assert.equal(scene.groups.find(group => group.name === 'blockers').count, 3);
    assert.ok(scene.problems.some(row => row.mesh === mesh.name));
}

{
    assert.equal(scene.suns.length, 12);
    assert.ok(scene.suns.every(dir => Math.abs(Math.hypot(...dir) - 1) < 1e-12 && dir[1] > Math.sin(Math.PI / 36)));
    const post = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshStandardMaterial());
    post.geometry.userData.bakeExcluded = true;
    post.onBeforeRender = () => {};
    post.userData = {kind: 'furniture', pieceId: 'post'};
    const root = new THREE.Group();
    root.add(post);
    const piece = {id: 'post', kind: 'post', at: [0, 0]};
    const plan = {site: {furniture: [piece]}};
    const atlas = bakedAtlas(root, plan), copies = await modelCopies(root, plan);
    const args = {root, atlas, copies, plan, lamps: [], points: placePoints(copies, {page: 1024})};
    const site = {lat: 38, lon: -117, front_bearing_deg: 90};
    const base = (await exportScene({...args, site})).scene;
    assert.equal(base.pointRule,1);
    assert.equal(base.fillRule,1);
    const rotated = (await exportScene({...args, site: {...site, front_bearing_deg: 180}})).scene;
    assert.notEqual(base.inputs, rotated.inputs);
    assert.ok(rotated.suns.every(([x, y, z], i) => Math.abs(x - base.suns[i][2]) < 1e-12
        && y === base.suns[i][1] && Math.abs(z + base.suns[i][0]) < 1e-12));
    piece.casts_shadow = false;
    const noShadow = (await exportScene({...args, site})).scene;
    assert.notEqual(noShadow.inputs, base.inputs);
    assert.deepEqual(noShadow.owners.map(({id, casts}) => [id, casts]), [['furniture:post', false]]);
    assert.equal(noShadow.owners[0].first, noShadow.groups[3].first);
    assert.equal(noShadow.owners[0].count, noShadow.groups[3].count);
    assert.ok(noShadow.owners[0].box);
    post.position.x += .000001;
    const rounding = (await exportScene({...args, site})).scene;
    assert.notDeepEqual(rounding.owners[0].box, noShadow.owners[0].box);
    assert.equal(rounding.inputs, noShadow.inputs);
    const badSpot = {device: 'bad', kind: 1, emitters: [
        {shape: 'spot', position: [0, 2, 0], output_lm: 100, output_fraction: 1, cone_deg: 60, softness: .2, range: 20},
    ]};
    const noAim = (await exportScene({...args, site, lamps: [badSpot]})).scene;
    assert.ok(noAim.lamps[0].samples.every(row => row.spot && row.axis == null));
    const unknown = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshStandardMaterial());
    unknown.name = 'cabinet panel';
    unknown.geometry.userData.bakeExcluded = true;
    unknown.userData = {kind: 'furniture', pieceId: 'cabinet',
        snapRanges: [{start: 0, count: 10, kind: 'furniture', pieceId: 'trim'}]};
    root.add(unknown);
    const withCabinet = (await exportScene({...args, site})).scene;
    assert.equal(withCabinet.owners.find(row => row.id === 'furniture:cabinet').box, null);
    assert.equal(withCabinet.owners.find(row => row.id === 'furniture:cabinet').count, 8);
    assert.ok(withCabinet.problems.some(row => row.mesh === 'cabinet panel' && row.reason.includes('whole triangles')));
}

{
    const root = new THREE.Group();
    const texture = new THREE.Texture();
    const geometry = new THREE.PlaneGeometry();
    const leaves = new THREE.MeshStandardMaterial({map: texture, alphaTest: .5});
    const panes = new THREE.MeshStandardMaterial({map: texture, alphaTest: .5});
    panes.name = 'glass';
    const cards = new THREE.InstancedMesh(geometry, leaves, 2);
    cards.setMatrixAt(1, new THREE.Matrix4().makeTranslation(0, 2, 0));
    root.add(cards, new THREE.Mesh(geometry, panes));
    const blocks = await exportScene({root, atlas: bakedAtlas(root, {}), copies: [],
        points: placePoints([], {page: 1024}), lamps: [], plan: {},
        readMask: (source, channel) => {
            assert.equal(source, texture);
            assert.equal(channel, 3);
            return {width: 2, height: 1, alpha: 'fixture'};
        }});
    assert.deepEqual(blocks.scene.groups.slice(-2).map(({name, count}) => [name, count]),
        [['blockers', 0], ['fillBlockers', 4]]);
    assert.equal(blocks.scene.fillMasks.length, 1);
    const first = blocks.scene.groups.at(-1).first;
    assert.deepEqual([...blocks.buffers.uv.slice(first * 6, first * 6 + 6)], [0, 1, 0, 0, 1, 1]);
    assert.equal(blocks.buffers.pos[(first + 2) * 9 + 1] - blocks.buffers.pos[first * 9 + 1], 2);
}

for (const cloned of [false, true]) for (const charted of [[0, 1], [0]]) {
    const root = new THREE.Group();
    const geometry = new THREE.PlaneGeometry();
    geometry.setAttribute('uv3', geometry.attributes.uv);
    const material = new THREE.MeshStandardMaterial({map: new THREE.Texture(), alphaTest: .5});
    const mesh = new THREE.Mesh(geometry, material);
    root.add(mesh);
    const sourceRoot = cloned ? root.clone() : undefined;
    const chart = {mesh: sourceRoot?.children[0] ?? mesh,
        id: 0, page: 0, faces: charted, rect: {x: 0, y: 0, w: 3, h: 3}};
    const atlas = {key: 'cutouts', sourceRoot, room: {charts: [chart], pages: 1, rooms: []}};
    let reads = 0;
    const {scene, buffers} = await exportScene({root, atlas, copies: [], plan: {}, lamps: [],
        points: placePoints([], {page: 1024}), textureAverage: () => [1, 1, 1],
        readMask: () => { reads++; return {width: 1, height: 1, alpha: 'fixture'}; }});
    const fill = scene.groups.find(group => group.name === 'fillBlockers');
    assert.equal(fill?.count ?? 0, 2 - charted.length);
    assert.equal(reads, 2 - charted.length);
    assert.equal(scene.materials.filter(row => row.fillMask !== undefined).length, 2 - charted.length);
    if (fill) assert.deepEqual([...buffers.uv.slice(fill.first * 6)], [0, 0, 1, 0, 1, 1]);
}

{
    // The model point walk prefers Far. Fill reads the Full level, where this
    // part still uses the original alpha-tested material.
    const root = new THREE.Group();
    const lod = new THREE.LOD();
    lod.userData = {kind: 'furniture', pieceId: 'chair'};
    const geometry = new THREE.PlaneGeometry(.15, .15);
    const material = new THREE.MeshStandardMaterial({map: new THREE.Texture(), alphaTest: .5});
    const full = new THREE.Mesh(geometry, material);
    const far = new THREE.Mesh(geometry.clone(), new THREE.MeshStandardMaterial());
    far.userData.modelMaterialKey = ['chair', 'lod2.glb'];
    lod.addLevel(full, 0);
    lod.addLevel(far, 10);
    root.add(lod);
    const plan = {site: {furniture: [{id: 'chair', model: 'chair'}]}};
    const atlas = bakedAtlas(root, plan), copies = await modelCopies(root, plan);
    assert.equal(copies[0].meshes[0].part.node, far);
    let maskReads = 0;
    const {scene} = await exportScene({root, atlas, copies, points: placePoints(copies, {page: 1024}), plan,
        lamps: [], readMask: () => { maskReads++; return {width: 1, height: 1, alpha: 'fixture'}; }});
    assert.equal(scene.groups.find(group => group.name === 'models').count, 2);
    assert.ok(!scene.groups.some(group => group.name === 'fillBlockers'));
    assert.equal(maskReads, 0);
}

for (const prior of ['receiver-only', 'covers', 'blockers']) {
    // World coordinates are in metres. The offset crosses a centroid cell boundary
    // and the receiver lists its corners in a different order.
    const root = new THREE.Group();
    const step = .001;
    const makeFace = (positions, material) => {
        const geometry = new THREE.BufferGeometry();
        geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
        geometry.setAttribute('uv', new THREE.Float32BufferAttribute([0, 0, 1, 0, 0, 1], 2));
        geometry.setAttribute('uv3', geometry.attributes.uv);
        geometry.computeVertexNormals();
        return new THREE.Mesh(geometry, material);
    };
    const boundary = step * 20;
    const surface = boundary - .2 * step;
    const receiver = makeFace([surface, 0, 1, surface, 1, 0, surface, 0, 0], new THREE.MeshStandardMaterial());
    const sourceRoot = new THREE.Group();
    const chart = {mesh: receiver, id: 0, page: 0, faces: [0], rect: {x: 0, y: 0, w: 3, h: 3}};
    const charts = [];
    if (prior === 'blockers') root.add(receiver);
    else if (prior === 'covers') {
        sourceRoot.add(receiver);
        charts.push({...chart, faces: [], proxies: [{mesh: receiver, faces: [0]}]});
    } else {
        sourceRoot.userData.viewingWalls = 'cut';
        sourceRoot.add(receiver);
        charts.push(chart);
    }
    const atlas = {key: 'cutout-offsets', sourceRoot, room: {charts, pages: 1, rooms: []}};
    const material = new THREE.MeshStandardMaterial({map: new THREE.Texture(), alphaTest: .5});
    const face = makeFace([surface, 0, 0, surface, 1, 0, surface, 0, 1], material);
    const cards = new THREE.InstancedMesh(face.geometry, material, 3);
    cards.setMatrixAt(0, new THREE.Matrix4().makeTranslation(.4 * step, 0, 0));
    cards.setMatrixAt(1, new THREE.Matrix4().makeTranslation(5 * step, 0, 0));
    cards.setMatrixAt(2, new THREE.Matrix4().makeTranslation(.8 * step, .8 * step, 0));
    root.add(cards);
    const {scene, buffers} = await exportScene({root, atlas, copies: [], points: placePoints([], {page: 1024}),
        plan: {}, lamps: [], readMask: () => ({width: 1, height: 1, alpha: 'fixture'})});
    assert.equal(scene.receiverOnly, prior === 'receiver-only' ? 1 : 0);
    if (prior !== 'receiver-only') assert.equal(scene.groups.find(group => group.name === prior).count, 1);
    const fill = scene.groups.find(group => group.name === 'fillBlockers');
    assert.equal(fill?.count, 2);
    assert.ok(Math.abs(buffers.pos[fill.first * 9] - (surface + 5 * step)) < 1e-6);
}

{
    const root = new THREE.Group();
    const source = new THREE.WebGLRenderTarget(4, 2);
    const material = new THREE.MeshStandardMaterial({map: source.texture, alphaTest: .5});
    material.name = 'fixture card';
    material.userData.seasonCardAtlas = 1;
    root.add(new THREE.Mesh(new THREE.PlaneGeometry(), material));
    const args = {root, atlas: bakedAtlas(root, {}), copies: [], plan: {}, lamps: [],
        points: placePoints([], {page: 1024})};
    const reason = 'Fill caster alpha texture unavailable';
    assert.ok((await exportScene(args)).scene.problems.some(row => row.material === material.name && row.reason === reason));

    const previous = new THREE.WebGLRenderTarget(16, 16);
    previous.viewport.set(1, 2, 3, 4);
    let target = previous, layer = 3, level = 1, disposed = false;
    let activeViewport = new THREE.Vector4(5, 6, 7, 8);
    let activeScissor = new THREE.Vector4(9, 10, 11, 12);
    let activeScissorTest = true;
    const gl = {isEnabled: () => activeScissorTest, getParameter: () => activeScissor.toArray()};
    const renderer = {
        autoClear: true, info: {autoReset: true, render: {calls: 17}}, xr: {enabled: true},
        getContext: () => gl,
        getRenderTarget: () => target, getActiveCubeFace: () => layer, getActiveMipmapLevel: () => level,
        getViewport: out => out.set(0, 0, 20, 20), getScissor: out => out.set(0, 0, 20, 20),
        getCurrentViewport: out => out.copy(activeViewport), getScissorTest: () => false,
        getClearColor: out => out.setRGB(.1, .2, .3), getClearAlpha: () => .4,
        setViewport() {}, setScissor() {}, setScissorTest() {}, setClearColor() {},
        setRenderTarget(next, face = 0, mip = 0) {
            target = next;
            layer = face;
            level = mip;
            activeViewport = target.viewport.clone();
            activeScissor = target.scissor.clone();
            activeScissorTest = target.scissorTest;
        },
        render(scene) {
            const shader = scene.children[0].material;
            assert.equal(shader.uniforms.source.value, source.texture);
            assert.equal(shader.uniforms.atlas.value, true);
            assert.ok(shader.fragmentShader.includes('clamp(texel.x * .5, .002, .498)'));
            assert.equal(this.xr.enabled, false);
            this.info.render.calls++;
        },
        readRenderTargetPixels(read, x, y, width, height, bytes) {
            assert.equal(target, read);
            assert.deepEqual([x, y, width, height], [0, 0, 2, 2]);
            assert.equal(read.texture.type, THREE.UnsignedByteType);
            read.addEventListener('dispose', () => { disposed = true; });
            for (const [i, alpha] of [11, 22, 33, 44].entries()) bytes[4 * i + 3] = alpha;
        },
    };
    const {scene, buffers} = await exportScene({...args, renderer});
    assert.equal(scene.problems.some(row => row.reason === reason), false);
    assert.equal(scene.fillMasks.length, 1);
    const mask = scene.fillMasks[0];
    const {inflateSync} = await import('node:zlib');
    assert.deepEqual([...inflateSync(Buffer.from(mask.alpha, 'base64'))], [11, 22, 33, 44]);
    assert.deepEqual([...buffers.uv.slice(-12)], [0, 1, 0, 0, 1, 1, 0, 0, 1, 0, 1, 1]);
    assert.equal(target, previous);
    assert.deepEqual([layer, level, activeScissorTest], [3, 1, true]);
    assert.deepEqual(activeViewport.toArray(), [5, 6, 7, 8]);
    assert.deepEqual(activeScissor.toArray(), [9, 10, 11, 12]);
    assert.deepEqual(previous.viewport.toArray(), [1, 2, 3, 4]);
    assert.deepEqual([renderer.autoClear, renderer.info.autoReset, renderer.xr.enabled, renderer.info.render.calls],
        [true, true, true, 17]);
    assert.equal(disposed, true);

    const offscreenCanvas = globalThis.OffscreenCanvas;
    let drawAttempts = 0;
    source.texture.isRenderTargetTexture = false;
    globalThis.OffscreenCanvas = class {
        getContext() {
            return {drawImage() { drawAttempts++; throw new TypeError('No drawable image'); }};
        }
    };
    try {
        const fallback = await exportScene({...args, renderer});
        assert.equal(drawAttempts, 1);
        assert.deepEqual(fallback.scene.fillMasks, [mask]);
    } finally {
        globalThis.OffscreenCanvas = offscreenCanvas;
    }
}

// The real yard builder draws a proposed piece like a settled one, so it is lit, not a blocker.
registerHooks({resolve(spec, ctx, next) {
    return spec === '@dgreenheck/ez-tree' ? {url: file('static/vendor/ez-tree/ez-tree.es.js'), shortCircuit: true} : next(spec, ctx);
}});
const element = () => ({style: {}, addEventListener() {}, removeEventListener() {}, getContext: () => null});
globalThis.document ||= {createElementNS: element, createElement: element};
const {buildYard} = await import(file('static/twin/twin_yard.js'));
{
    const lot = [[0, 0], [20, 0], [20, 20], [0, 20]];
    const pad = {id: 'demo-pad', polygon: [[4, 4], [10, 4], [10, 10], [4, 10]],
        height: 2, blend: 0, edges: Array.from({length: 4}, () => ({edge: 'sharp'}))};
    const plan = {buildings: [], site: {lot, terraces: [pad]}};
    const built = await buildYard(plan, input.kit, 'low', {viewing: true});
    const yard = built.isObject3D ? built : built.root || built.group;
    await built.ready;
    const atlas = bakedAtlas(yard, plan);
    const copies = await modelCopies(yard, plan);
    const lawn = copies.find(copy => copy.id === 'terrain:lawn');
    assert.ok(lawn && atlas.room.charts.some(chart => chart.field), 'chart the lawn top and point-light its earth skirts');
    for (const {part} of lawn.meshes) {
        const page = part.node.geometry.attributes.lmLightPage;
        for (let i = 0; i < part.corners; i++) assert.equal(page.getX(part.vertex(i)), -1);
    }
}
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

{
    const {coincidentCutouts} = await baked('scene_export');
    const earlierCount = 1_520_000, candidateCount = 31_768;
    const earlier = [], candidates = [];
    for (let i = 0; i < earlierCount; i++) {
        const x = (i % 1250) * .2, z = Math.floor(i / 1250) * .2;
        earlier.push(x, 0, z, x + .16, 0, z, x, 0, z + .16);
    }
    for (let i = 0; i < candidateCount; i++) {
        const offset = i * 47 * 9, y = i % 7 === 0 ? .005 : 0;
        const x = earlier[offset], z = earlier[offset + 2];
        candidates.push(x, y, z + .16, x, y, z, x + .16, y, z);
    }
    let start = performance.now(), longest = 0;
    const started = start;
    const pause = async () => {
        longest = Math.max(longest, performance.now() - start);
        await new Promise(resolve => setImmediate(resolve));
        start = performance.now();
    };
    const matched = await coincidentCutouts(earlier, candidates, pause);
    longest = Math.max(longest, performance.now() - start);
    console.log(`Cutout index and scan: ${(performance.now() - started).toFixed(1)} ms, longest slice ${longest.toFixed(1)} ms`);
    assert.equal(matched.reduce((a, b) => a + b, 0), candidateCount - Math.ceil(candidateCount / 7));
}
"""

if __name__ == '__main__':
    from tools.demo_seed import demo_kitchen_model_glb, demo_plan

    run(SCRIPT, {'kit': {**kit('modern_farmhouse'), 'manifest': {}}, 'demo': demo_plan(),
                 'model': b64encode(demo_kitchen_model_glb((28, 62, 24), 0)).decode('ascii')})
