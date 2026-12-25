"""Exercise the Baked frame with the invented Low house and its real builders."""
import sys
from base64 import b64encode

from test_twin_baked_layout_js import ROOT, run


SCRIPT = r"""
const {createBakedFrame} = await baked('frame');
const {bakedAtlas} = await baked('layout');
const {modelCopies, placePoints} = await baked('model_points');
const {readPoints} = await baked('point_reader');
const {packPoints, compressPoints} = await baked('point_map');
const {buildTwin} = await import(file('static/twin/twin_generator.js'));
const {createViewing} = await import(file('static/twin/viewing.js'));
const {createPieceVisibility} = await import(file('static/twin/twin_visibility.js'));
const {installWeatherSurface} = await import(file('static/twin/sky/weather_surface.js'));
const {installStageHaze} = await import(file('static/twin/sky/stage_haze.js'));
const {GLTFLoader} = await import('three/addons/loaders/GLTFLoader.js');
const twin = buildTwin(input.plan, input.kit, 'low', {viewing: true});
await twin.ready;
const scene = new THREE.Scene(), root = twin.root;
scene.add(root);
const atlas = bakedAtlas(root, input.plan);
const building = input.plan.buildings[0];
building.items ||= [];
for (const [i, [asset, bytes]] of Object.entries(input.furniture).entries()) {
    const {scene: model} = await new GLTFLoader().parseAsync(Uint8Array.from(Buffer.from(bytes, 'base64')).buffer, '');
    model.userData = {kind: 'item', buildingId: building.id, pieceId: asset};
    model.scale.setScalar(1 / .3048);
    model.position.set(7 + i * 2, .02, -12);
    building.items.push({id: asset, asset, host: {floor: 'rm1', u: (7 + i * 2) / 36, v: 12 / 22}});
    model.traverse(node => { if (node.geometry) node.geometry.userData.bakeExcluded = true; });
    twin.groups.levels[`${building.id}:${building.levels[0].id}`].add(model);
}
const floor = input.plan.buildings[0].levels[0];
const floorKey = `${input.plan.buildings[0].id}:${floor.id}`;
const viewing = createViewing({plan: input.plan, camera: new THREE.PerspectiveCamera(),
    controls: {target: new THREE.Vector3()}, roomLights: [], renderer3: {shadowMap: {}}}, twin, () => 0, () => {}, {explicit: true});
viewing.update(251);

const yard = new THREE.Group();
root.add(yard);
input.plan.site.furniture ||= [];
const sourceGeometry = new THREE.PlaneGeometry(.3, .3);
sourceGeometry.userData.bakeExcluded = true;
const sourceMaterial = new THREE.MeshStandardMaterial();
const copies = ['frame-one', 'frame-two'].map((pieceId, i) => {
    input.plan.site.furniture.push({id: pieceId, kind: 'chair', at: [i, 0]});
    const mesh = new THREE.Mesh(sourceGeometry, sourceMaterial);
    mesh.userData = {pieceId, kind: 'furniture'};
    mesh.position.x = i;
    yard.add(mesh);
    return mesh;
});
const unnamedParent = new THREE.Group();
unnamedParent.name = 'Invented cabinet insert';
unnamedParent.add(new THREE.Mesh(new THREE.PlaneGeometry(.1, .1), sourceMaterial));
yard.add(unnamedParent);
const stayLow = (name, data, flags = {}, material = new THREE.MeshStandardMaterial()) => {
    material.name = name;
    Object.assign(material.userData, flags);
    const mesh = new THREE.Mesh(sourceGeometry, material);
    Object.assign(mesh.userData, data);
    yard.add(mesh);
    return mesh;
};
const remaining = [stayLow('water', {}, {waterSurface: true}), stayLow('flame', {fireFlame: true}),
    stayLow('robot', {mobileRobot: true}), stayLow('door', {kind: 'porch_door'}),
    stayLow('card', {}, {seasonFoliage: 'card'}), stayLow('wind', {}, {plantWind: 'leaves'})];
const sprite = new THREE.Sprite(); yard.add(sprite); remaining.push(sprite);
const merged = new THREE.Mesh(new THREE.PlaneGeometry(.4, .12, 2, 1).toNonIndexed(), sourceMaterial);
merged.geometry.userData.bakeExcluded = true;
merged.position.x = 3;
merged.userData.snapRanges = ['frame-atlas-copy', 'frame-missing-copy'].map((pieceId, i) => {
    input.plan.site.furniture.push({id: pieceId, kind: 'chair', at: [3 + i, 0]});
    return {pieceId, kind: 'furniture', start: i * 6, count: 6};
});
root.add(merged);
const weather = installWeatherSurface(scene);
const haze = installStageHaze(scene);
weather.prepare(scene); haze.prepare(scene);
const modelParts = await modelCopies(root, input.plan);
const manifest = {page: 1024, pages: atlas.room.pages, ...placePoints(modelParts, {page: 1024})};
const raw = packPoints(modelParts, manifest);
const points = await readPoints(await compressPoints(raw), raw.length);
points.delete('furniture:frame-missing-copy');
const visibility = createPieceVisibility();
visibility.set(['frame-one'], []);
visibility.apply(scene);
const sum = {texture: new THREE.DataArrayTexture()};
const originals = new Map(), owners = new Map();
scene.traverse(node => {
    originals.set(node, {geometry: node.geometry, material: node.material, mask: node.layers.mask,
        visible: node.visible, children: [...node.children]});
    for (const list of node.userData.pieceObjectLists || []) owners.set(list, [...list]);
});
let programs = 0, weatherPrograms = 0, clippedPrograms = 0, warmCalls = 0;
let releaseLinks;
let holdLinks = new Promise(resolve => { releaseLinks = resolve; });
const renderer = {localClippingEnabled: true, compileAsync: async root => {
    warmCalls++;
    let materials = 0;
    root.traverse(node => {
        const material = node.material;
        if (!material?.userData.bakedFrame) return;
        materials++;
        programs++;
        if (material.clippingPlanes?.length && material.transparent) clippedPrograms++;
        const shader = {...THREE.ShaderLib.basic, uniforms: {}};
        material.onBeforeCompile(shader);
        assert.ok(!shader.fragmentShader.includes('#include <lights_pars_begin>'));
        if (shader.uniforms.weatherSurface) {
            weatherPrograms++;
            assert.ok(shader.fragmentShader.includes('diffuseColor.rgb *= weatherWetScale'));
            assert.ok(shader.vertexShader.includes('weatherCopyOpen>=0.0'));
        }
    });
    assert.ok(materials <= 2, 'warm-up submits at most two materials at once');
    await holdLinks;
}};
const frame = createBakedFrame({renderer, scene, plan: input.plan, manifest, points, sum,
    pieceVisibility: visibility, camera: new THREE.PerspectiveCamera()});
let pauses = 0;
const preparing = frame.apply({pause: async () => {pauses++; await new Promise(resolve => setImmediate(resolve));}});
let preparationError;
preparing.catch(error => { preparationError = error; });
for (let i = 0; i < 200 && warmCalls < 2 && !preparationError; i++) {
    await new Promise(resolve => setTimeout(resolve, 5));
}
assert.ok(warmCalls > 1, 'submissions continue while the first program is still linking');
assert.equal(frame.stats().color.draws, 0, 'nothing publishes while programs link');
releaseLinks();
await preparing;
assert.ok(pauses > 0, 'preparation calls the supplied pause helper');
const stats = frame.stats();
console.log('Demo frame', JSON.stringify(stats));
let lowTriangles = stats.color.triangles;
scene.traverse(node => {
    if (!node.layers.isEnabled(0) || !['model', 'surface'].includes(node.material?.userData.bakedFrame)) return;
    for (let parent = node; parent; parent = parent.parent) if (!parent.visible) return;
    const passes = node.material.transparent && node.material.side === THREE.DoubleSide && !node.material.forceSinglePass ? 2 : 1;
    lowTriangles -= passes * node.geometry.index.count / 3;
});
console.log('Demo totals', JSON.stringify({parts: modelParts.reduce((n, copy) => n + copy.meshes.length, 0),
    points: manifest.total, draws: stats.color.draws + stats.depth.draws, lowTriangles}));
assert.ok(warmCalls > 1 && programs > 1 && weatherPrograms > 0 && clippedPrograms > 0);
assert.equal(warmCalls, stats.programs);
assert.ok(stats.before.draws > 0 && stats.color.draws > 0 && stats.depth.draws > 0);
assert.ok(stats.programs >= 3 && stats.textureUnits <= 3);
assert.ok(stats.low.glass > 0);
assert.equal(stats.low['unlit model ranges'], 1);
assert.deepEqual(stats.unlitModels.map(row => row.id), ['furniture:frame-missing-copy']);
for (const reason of ['water', 'live effect or glow', 'robot', 'door', 'seasonal plant cards or foliage', 'moving vertices', 'sprite']) {
    assert.equal(stats.low[reason], 1, reason);
}
for (const node of remaining) assert.equal(node.layers.mask, originals.get(node).mask);
const generated = [];
scene.traverse(node => {if (node.material?.userData.bakedFrame) generated.push(node);});
assert.ok(generated.some(node => node.geometry.attributes.uv3));
let chartCorners = 0;
for (const [node, {geometry}] of originals) {
    const pages = geometry?.attributes.lmLightPage;
    if (!pages || !node.geometry.attributes.uv3) continue;
    for (let i = 0; i < (geometry.index?.count ?? pages.count); i += 3) {
        const pageAt = j => pages.getX(geometry.index?.getX(j) ?? j);
        if (pageAt(i) >= 0 && pageAt(i) === pageAt(i + 1) && pageAt(i) === pageAt(i + 2)) chartCorners += 3;
    }
}
assert.equal(generated.filter(node => node.material.userData.bakedFrame === 'surface')
    .reduce((count, node) => count + node.geometry.index.count, 0), chartCorners);
const pointDraws = generated.filter(node => node.geometry.attributes.bakedPoint && node.parent === yard);
assert.equal(pointDraws.length, 1, 'compatible models share a draw');
assert.equal(pointDraws[0].userData.snapRanges.length, 2);
assert.equal(sourceGeometry.attributes.bakedPoint, undefined);
assert.notEqual(copies[0].layers.mask, originals.get(copies[0]).mask);
const modelDraw = pointDraws[0];
const firstRange = modelDraw.userData.snapRanges.find(range => range.pieceId === 'frame-one');
const indexCount = range => new Set(modelDraw.geometry.index.array.slice(range.start, range.start + range.count)).size;
assert.equal(indexCount(firstRange), 1);
assert.ok(generated.filter(node => node.material.userData.bakedFrame === 'depth').every(node =>
    Object.keys(node.geometry.attributes).join() === 'position'
    && !node.userData.snapRanges.some(range => range.pieceId === 'frame-one')));
visibility.set([], []);
visibility.apply(scene);
frame.beforeRender();
assert.ok(indexCount(firstRange) > 1);

// Keep the original owner and raycast geometry available while Baked draws the copies.
const ray = new THREE.Raycaster(new THREE.Vector3(copies[1].getWorldPosition(new THREE.Vector3()).x, 0, 1), new THREE.Vector3(0, 0, -1));
const hits = [];
copies[1].raycast(ray, hits);
assert.ok(hits.length);
const floorGroup = twin.groups.levels[floorKey];
floorGroup.visible = false;
frame.beforeRender();
assert.ok(frame.stats().depth.draws < stats.depth.draws);
floorGroup.visible = true;

const focused = [...originals.keys()].find(node => node.material?.userData?.viewingOpaque
    && node.geometry?.attributes.uv3 && node.layers.mask === 0);
const normalMaterial = focused.material;
const focusVariant = normalMaterial.clone();
focusVariant.opacity = .25; focusVariant.depthWrite = false;
focused.material = focusVariant;
frame.beforeRender();
assert.equal(focused.layers.mask, originals.get(focused).mask);
assert.equal(frame.stats().low['active Low presentation'], 1);
focused.material = normalMaterial;
frame.beforeRender();
assert.equal(focused.layers.mask, 0);

viewing.select(floorKey);
viewing.update(300);
frame.beforeRender();
assert.ok(generated.some(node => node.visible && node.geometry.attributes.uv3 && node.material.transparent));
assert.ok(frame.stats().depth.draws <= stats.depth.draws);
viewing.update(650);
frame.beforeRender();
viewing.select('ext');
viewing.update(700);
viewing.update(1000);
frame.beforeRender();
assert.equal(frame.stats().depth.draws, stats.depth.draws);
const traverse = scene.traverse;
scene.traverse = () => {throw Error('idle frame walked the scene');};
for (let i = 0; i < 10; i++) frame.beforeRender();
scene.traverse = traverse;

frame.setDepthFirst(false);
frame.beforeRender();
assert.equal(frame.stats().depth.draws, 0);
frame.restore();
for (const [node, old] of originals) {
    assert.equal(node.geometry, old.geometry);
    assert.equal(node.material, old.material);
    assert.equal(node.layers.mask, old.mask);
    assert.equal(node.visible, old.visible || node === copies[0]);
    assert.deepEqual(node.children, old.children);
}
for (const [list, old] of owners) assert.deepEqual(list, old);
frame.dispose();

const smallScene = new THREE.Scene(), wallGroup = new THREE.Group();
smallScene.add(wallGroup);
wallGroup.scale.setScalar(.5);
function wall(size, color, glow, x, id, page = 0, materialOptions = {}) {
    const geometry = new THREE.PlaneGeometry(size, size).toNonIndexed();
    geometry.setAttribute('uv3', geometry.attributes.uv.clone());
    geometry.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(new Array(6).fill(page), 1));
    geometry.setAttribute('weatherOpen', new THREE.Float32BufferAttribute(new Array(6).fill(1), 1));
    const material = new THREE.MeshStandardMaterial({color: new THREE.Color(...color),
        emissive: new THREE.Color(...glow), ...materialOptions});
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.x = x;
    mesh.userData.snapRanges = [{start: 0, count: 6, pieceId: id}];
    wallGroup.add(mesh);
    return mesh;
}
const large = wall(1, [.25, .5, .75], [0, 0, 0], -3, 'large');
const small = wall(.5, [.001, .002, .003], [.02, 0, 0], -1, 'small');
const low = wall(1, [.2, .3, .4], [0, 0, 0], 3, 'low', -1);
const tiny = wall(.001, [.2, .3, .4], [0, 0, 0], 5, 'tiny', -1);
const lowPositions = low.geometry.attributes.position;
const mixed = wall(1, [.1, .2, .3], [0, 0, 0], 1, 'mixed', 0, {vertexColors: true});
mixed.geometry.setAttribute('color', new THREE.Float32BufferAttribute(new Array(24).fill(.5), 4));
mixed.geometry.attributes.weatherOpen.array.fill(.25);
mixed.geometry.attributes.lmLightPage.array.fill(-1, 3);
const masks = createPieceVisibility();
const smallWeather = installWeatherSurface(smallScene);
smallWeather.prepare(smallScene);
const cast = (x, y = .06) => new THREE.Raycaster(new THREE.Vector3(x * .5, y, 1),
    new THREE.Vector3(0, 0, -1)).intersectObjects(smallScene.children, true);
smallScene.updateMatrixWorld(true);
const expected = [-3, -1, .8, 1.2, 3].map(x => cast(x));
assert.notEqual(expected[2][0].faceIndex, expected[3][0].faceIndex);
const smallFrame = createBakedFrame({renderer, scene: smallScene, plan: {buildings: []},
    manifest: {page: 1024, pages: 1}, sum, pieceVisibility: masks});
await smallFrame.apply();
const smallStats = smallFrame.stats();
assert.equal(smallStats.depth.triangles, 3, 'two large triangles and one charted triangle of the mixed wall');
assert.equal(smallStats.omittedUnchartedTriangles, 2);
assert.equal(tiny.layers.mask, 0);
assert.equal(low.geometry.attributes.position, lowPositions);
assert.equal(low.layers.mask, 1, 'a wholly uncharted large mesh stays on Low');
assert.equal(smallStats.color.draws, 4, 'the plain walls merge and the mixed wall keeps its Low part');
const batches = wallGroup.children.filter(node => node.material?.userData.bakedFrame === 'surface');
const plain = batches.find(node => node.userData.snapRanges.some(range => range.pieceId === 'small'));
const vertexColor = batches.find(node => node !== plain);
assert.ok(plain.userData.snapRanges.some(range => range.pieceId === 'large'));
assert.equal(plain.geometry.attributes.color.array.constructor, Float32Array);
assert.ok(plain.geometry.attributes.color.array.includes(Math.fround(.001)));
assert.ok(plain.geometry.attributes.bakedGlow.array.includes(Math.fround(.02)));
assert.equal(vertexColor.geometry.attributes.bakedGlow, undefined);
assert.equal(vertexColor.geometry.attributes.color.getX(0), Math.fround(.05));
assert.equal(vertexColor.geometry.attributes.color.getW(0), .5);
assert.equal(plain.material.depthWrite, true);
assert.equal(plain.material.depthFunc, THREE.LessEqualDepth);
assert.equal(plain.geometry.attributes.lmLightPage.array.constructor, Uint8Array);
assert.equal(plain.geometry.attributes.normal.array.constructor, Int8Array);
assert.equal(plain.geometry.attributes.weatherOpen.array.constructor, Uint8Array);
assert.equal(vertexColor.geometry.attributes.weatherOpen.array.constructor, Float32Array);
const hitsAt = x => cast(x).map(({object, distance, faceIndex}) => [object, distance, faceIndex]);
smallScene.updateMatrixWorld(true);
for (const [i, x] of [-3, -1, .8, 1.2, 3].entries()) {
    assert.ok(expected[i].length);
    assert.deepEqual(hitsAt(x), expected[i].map(({object, distance, faceIndex}) => [object, distance, faceIndex]));
}
const originalRaycast = mixed.raycast;
let mixedCalls = 0;
mixed.raycast = function(...args) { mixedCalls++; originalRaycast.apply(this, args); };
cast(.8);
assert.equal(mixedCalls, 1, 'one call even with charted and Low batches');
masks.set(['large', 'mixed'], []);
masks.apply(smallScene);
smallFrame.beforeRender();
assert.equal(cast(-3).length, 0);
assert.equal(cast(.8).length, 0);
assert.equal(hitsAt(-1)[0][0], small);
assert.equal(smallFrame.stats().depth.draws, 0);
masks.set([], []);
masks.apply(smallScene);
large.material = large.material.clone();
smallFrame.beforeRender();
assert.equal(hitsAt(-3).length, expected[0].length, 'Low presentation gets exactly its native hits');
smallFrame.restore();
const allDepth = createBakedFrame({renderer, scene: smallScene, plan: {buildings: []},
    manifest: {page: 1024, pages: 1}, sum, depthArea: 0, depthFirst: false});
await allDepth.apply();
assert.equal(allDepth.stats().depth.triangles, 0);
allDepth.setDepthFirst(true);
assert.equal(allDepth.stats().depth.triangles, 5);
allDepth.dispose();

const fixtureScene = new THREE.Scene();
function faceMesh(faces, charted) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.Float32BufferAttribute(faces.flatMap(([x, height]) =>
        [x, 0, 0, x + .05, 0, 0, x, height, 0]), 3));
    geometry.computeVertexNormals();
    if (charted) {
        geometry.setAttribute('uv3', new THREE.Float32BufferAttribute(faces.flatMap(() => [0, 0, 1, 0, 0, 1]), 2));
        geometry.setAttribute('lmLightPage', new THREE.Float32BufferAttribute(faces.flatMap(([, , page]) =>
            [page, page, page]), 1));
    }
    const mesh = new THREE.Mesh(geometry, sourceMaterial);
    fixtureScene.add(mesh);
    return mesh;
}
const slivers = faceMesh([[0, .05], [.1, .00001], [.2, .05], [.3, .00001],
    [.4, .00001], [.5, .05], [.6, .00001], [.7, .05]], false);
slivers.geometry.setIndex(Array.from({length: 24}, (_, i) => i));
slivers.userData.snapRanges = ['sliver-a', 'sliver-b'].map((pieceId, i) =>
    ({kind: 'furniture', pieceId, start: i * 12, count: 12}));
const charted = faceMesh([[1, .05, 0], [1.1, .00001, -1], [1.2, .05, 0], [1.3, .05, -1],
    [1.4, .00001, -1], [1.5, .05, 0], [1.6, .05, -1]], true);
charted.userData = {kind: 'furniture', pieceId: 'charted'};
const fixturePlan = {site: {furniture: ['sliver-a', 'sliver-b', 'charted'].map(id => ({id, kind: 'chair'}))}};
const fixtureCopies = await modelCopies(fixtureScene, fixturePlan);
const fixtureManifest = {page: 64, pages: 1, ...placePoints(fixtureCopies, {page: 64})};
const fixtureRaw = packPoints(fixtureCopies, fixtureManifest);
const fixturePoints = await readPoints(await compressPoints(fixtureRaw), fixtureRaw.length);
const fixture = createBakedFrame({renderer, scene: fixtureScene, plan: fixturePlan, manifest: fixtureManifest,
    points: fixturePoints, sum, depthFirst: false});
await fixture.apply();
const fixtureStats = fixture.stats();
console.log('Sliver fixture', JSON.stringify({parts: fixtureCopies.map(copy => copy.meshes.length),
    points: fixtureManifest.total, draws: fixtureStats.color.draws,
    lowTriangles: fixtureScene.children.filter(node => node.name === 'Baked colour' && !node.material.userData.bakedFrame)
        .reduce((count, node) => count + node.geometry.index.count / 3, 0)}));
assert.deepEqual(fixtureCopies.map(copy => copy.meshes.length), [1, 1, 1]);
assert.deepEqual(fixtureStats.low, {});
assert.equal(fixtureStats.color.triangles, 13);
assert.equal(fixtureStats.omittedUnchartedTriangles, 2);
assert.equal(fixtureStats.color.draws, 2);
assert.equal(stats.low['unowned solid: Invented cabinet insert'], 1);
const fixtureHits = (x, y) => new THREE.Raycaster(new THREE.Vector3(x, y, 1), new THREE.Vector3(0, 0, -1))
    .intersectObjects(fixtureScene.children, true).map(hit => hit.faceIndex);
assert.deepEqual(fixtureHits(1.321, .01), [3]);
assert.deepEqual(fixtureHits(1.421, .000001), [], 'a model row must not pick the slivers in its gaps');
assert.deepEqual(fixtureHits(1.521, .01), [5], 'the chart in the gap remains pickable exactly once');
assert.deepEqual(fixtureHits(1.621, .01), [6]);
const litDraw = fixtureScene.children.find(node => node.material?.userData.bakedFrame === 'model');
for (const {id, meshes: [part]} of fixtureCopies) {
    const model = fixtureManifest.models.find(model => model.id === id);
    const range = litDraw.userData.snapRanges.find(range => range.pieceId === id.split(':')[1]);
    const actual = litDraw.geometry.index.array.slice(range.start, range.start + range.count)
        .map(i => litDraw.geometry.attributes.bakedPoint.getX(i));
    const expected = Array.from({length: part.geometry.index?.count ?? part.geometry.attributes.position.count},
        (_, i) => model.first + part.points.index[part.geometry.index?.getX(i) ?? i]);
    assert.deepEqual([...actual], expected);
}
fixture.dispose();

const missingChartPoints = new Map(fixturePoints);
missingChartPoints.delete('furniture:charted');
const partial = createBakedFrame({renderer, scene: fixtureScene, plan: fixturePlan, manifest: fixtureManifest,
    points: missingChartPoints, sum, depthFirst: false});
await partial.apply();
assert.equal(partial.stats().low['uncharted surface triangles'], 1);
assert.equal(partial.stats().color.triangles, 13);
const lowDraw = fixtureScene.children.find(node => node.name === 'Baked colour' && !node.material.userData.bakedFrame);
assert.equal(lowDraw.geometry.index.count / 3, 2);
partial.dispose();

const originalScheduler = globalThis.scheduler;
const originalPerformance = globalThis.performance;
let defaultPauses = 0;
try {
    let now = 0;
    globalThis.performance = {now: () => (now += 3)};
    globalThis.scheduler = {yield: async () => {
        defaultPauses++;
        await new Promise(resolve => setImmediate(resolve));
        fixtureCancelled.restore();
    }};
    const fixtureCancelled = createBakedFrame({renderer, scene: fixtureScene, plan: fixturePlan,
        manifest: fixtureManifest, points: fixturePoints, sum});
    await fixtureCancelled.apply();
    assert.equal(defaultPauses, 1, 'apply stops at the first default pause after restore');
    assert.equal(fixtureCancelled.stats().color.draws, 0);
    assert.equal(fixtureScene.children.length, 2);
    assert.equal(slivers.layers.mask, 1);
    globalThis.scheduler.yield = () => new Promise(resolve => setImmediate(resolve));
    await fixtureCancelled.apply();
    assert.equal(fixtureCancelled.stats().color.triangles, 13);
    fixtureCancelled.dispose();
} finally {
    globalThis.scheduler = originalScheduler;
    globalThis.performance = originalPerformance;
}
"""


if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
    from tools.demo_seed import demo_furniture_glbs, demo_plan
    from services.twin_library import kit

    furniture = {key: b64encode(data).decode('ascii') for key, (_, _, data) in demo_furniture_glbs().items()}
    run(SCRIPT, {'plan': demo_plan(), 'kit': {**kit('modern_farmhouse'), 'manifest': {}}, 'furniture': furniture})
