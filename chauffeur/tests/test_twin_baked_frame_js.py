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
const wallTops = [...originals.keys()].filter(node => node.material?.name === 'viewing_wall_top');
assert.ok(wallTops.length, 'viewing demo generates cut wall tops');
for (const node of wallTops) {
    assert.equal(node.material, originals.get(node).material);
    assert.equal(node.layers.mask, originals.get(node).mask);
    assert.equal(node.geometry.attributes.uv3, undefined);
}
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

const failures = [];
async function regression(name, test) {
    try { await test(); }
    catch (error) { failures.push(new Error(name, {cause: error})); }
}
function indexedWall(x) {
    const geometry = new THREE.PlaneGeometry(1, 1);
    geometry.setAttribute('uv3', geometry.attributes.uv.clone());
    geometry.setAttribute('lmLightPage', new THREE.Float32BufferAttribute([0, 0, 0, 0], 1));
    const mesh = new THREE.Mesh(geometry, sourceMaterial);
    mesh.position.x = x;
    return mesh;
}
const frameManifest = {page: 64, pages: 1};
function fixtureFrame(scene, options = {}) {
    return createBakedFrame({renderer: {}, scene, plan: {}, manifest: frameManifest, sum, ...options});
}
const realTask = () => new Promise(resolve => setImmediate(resolve));

await regression('model retirement preserves neighbouring rows and source masks', async () => {
    const scene = new THREE.Scene(), a = indexedWall(0), b = indexedWall(2);
    scene.add(a,b);
    const frame = fixtureFrame(scene);
    await frame.apply();frame.beforeRender();
    assert.equal(a.layers.mask,0);assert.equal(b.layers.mask,0);
    const batches=scene.children.filter(n=>n.material?.userData.bakedFrame==='surface');
    frame.removeModels(new Set([a]));frame.beforeRender();
    assert.equal(a.layers.mask,1);assert.equal(b.layers.mask,0);
    assert(!frame.sourceNodes().includes(a));assert(frame.sourceNodes().includes(b));
    assert(batches.some(n=>n.parent&&n.visible),'the neighbour retains its prepared frame');
    frame.setPresented(false);frame.setPresented(true);frame.beforeRender();
    assert.equal(a.layers.mask,1,'retired source is never hidden again');
    frame.dispose();assert.equal(b.layers.mask,1);
});

await regression('visibility uploads do not change the copied position version', async () => {
    const scene = new THREE.Scene(), mesh = new THREE.Mesh(new THREE.PlaneGeometry().toNonIndexed(),sourceMaterial);
    mesh.userData.snapRanges=[{kind:'furniture',pieceId:'hidden',start:0,count:3}];scene.add(mesh);
    const visibility=createPieceVisibility(), position=mesh.geometry.attributes.position;
    const version=visibility.positionVersion(position);visibility.set(['hidden'],[]);
    for(let i=0;i<4;i++){visibility.apply(scene);visibility.restore();assert.equal(visibility.positionVersion(position),version);}
    position.needsUpdate=true;assert.equal(visibility.positionVersion(position),version+1,'real geometry edits still invalidate');
    const data=new THREE.InterleavedBuffer(new Float32Array(9),3);
    const interleaved=new THREE.InterleavedBufferAttribute(data,3,0);
    assert.equal(visibility.positionVersion(interleaved),0,'interleaved attributes read the shared buffer version');
    data.needsUpdate=true;assert.equal(visibility.positionVersion(interleaved),1);
});

await regression('full and cut walls draw from one chart when their footprints match', async () => {
    const scene = new THREE.Scene(), full = new THREE.Group(), cut = new THREE.Group();
    full.userData.viewingWalls = 'full';
    cut.userData.viewingWalls = 'cut';
    for (const group of [full, cut]) {
        const wall = indexedWall(0);
        wall.geometry.translate(4, 0, -4);
        wall.userData.merged = true;
        group.add(wall);
        scene.add(group);
    }
    cut.position.z = .001;
    const atlas = bakedAtlas(scene, {});
    assert.equal(atlas.room.charts.length, 1);
    const frame = createBakedFrame({renderer: {}, scene, plan: {}, manifest: {page: 1024, pages: 1}, sum});
    cut.visible = false;
    await frame.apply();
    frame.beforeRender();
    const fullBatch = full.children.find(node => node.material?.userData.bakedFrame === 'surface');
    const cutBatch = cut.children.find(node => node.material?.userData.bakedFrame === 'surface');
    assert.ok(fullBatch && cutBatch);
    assert.deepEqual(fullBatch.geometry.attributes.uv3.array, cutBatch.geometry.attributes.uv3.array);
    assert.equal(frame.stats().color.draws, 1);
    full.visible = false;
    cut.visible = true;
    frame.beforeRender();
    assert.equal(frame.stats().color.draws, 1);
    frame.dispose();
});

await regression('apply and restore take effect in call order', async () => {
    const scene = new THREE.Scene(), source = indexedWall(0);
    scene.add(source);
    const frame = fixtureFrame(scene);
    let time = 0;
    globalThis.performance = {now: () => (time += 6)};
    try {
        const first = frame.apply({pause: realTask});
        assert.equal(frame.apply(), first);
        await Promise.resolve();
        frame.restore();
        const replacement = frame.apply({pause: realTask});
        const freshPromise = replacement !== first;
        await Promise.all([first, replacement]);
        assert.equal(frame.stats().color.draws, 1);
        assert.ok(freshPromise);
        frame.restore();
        assert.equal(source.layers.mask, 1);
        const cancelled = frame.apply({pause: realTask});
        await Promise.resolve();
        frame.restore();
        const alsoCancelled = frame.apply({pause: realTask});
        frame.restore();
        await Promise.all([cancelled, alsoCancelled]);
        assert.deepEqual(scene.children, [source]);
        await assert.rejects(frame.apply({pause: async () => {throw Error('failed pause');}}), /failed pause/);
        await frame.apply();
        assert.equal(frame.stats().color.draws, 1);
        frame.restore();
        const failing = frame.apply({pause: async () => {await realTask(); throw Error('old failure');}});
        await Promise.resolve();
        frame.restore();
        const retry = frame.apply({pause: realTask});
        await assert.rejects(failing, /old failure/);
        await retry;
        assert.equal(frame.stats().color.draws, 1);
        frame.restore();
        const pending = frame.apply({pause: realTask});
        frame.restore();
        const queued = frame.apply({pause: realTask});
        frame.dispose();
        await Promise.all([pending, queued]);
        assert.deepEqual(scene.children, [source]);
        assert.equal(source.layers.mask, 1);
        assert.throws(() => frame.apply(), /disposed/);
    } finally {
        globalThis.performance = originalPerformance;
        frame.dispose();
    }
});

await regression('preparation reads full shapes while keeping source visibility live', async () => {
    const scene = new THREE.Scene();
    const model = new THREE.Mesh(new THREE.PlaneGeometry(.4, .12, 2, 1).toNonIndexed(), sourceMaterial);
    model.geometry.userData.bakeExcluded = true;
    model.userData.snapRanges = ['left', 'right'].map((pieceId, i) => ({pieceId, kind: 'furniture', start: i * 6, count: 6}));
    const wall = indexedWall(2);
    wall.geometry = wall.geometry.toNonIndexed();
    wall.userData.snapRanges = [{pieceId: 'wall', start: 0, count: 6}];
    const whole = indexedWall(4);
    whole.userData.pieceId = 'whole';
    scene.add(model, wall, whole);
    const plan = {site: {furniture: ['left', 'right'].map(id => ({id, kind: 'chair'}))}};
    const copies = await modelCopies(scene, plan);
    const manifest = {...frameManifest, ...placePoints(copies, frameManifest)};
    const raw = packPoints(copies, manifest);
    const points = await readPoints(await compressPoints(raw), raw.length);
    const visibility = createPieceVisibility(), frame = fixtureFrame(scene, {plan, manifest, points, pieceVisibility: visibility});
    const modelPosition = model.geometry.attributes.position.array;
    const wallPosition = wall.geometry.attributes.position.array;
    const originalModel = modelPosition.slice(), originalWall = wallPosition.slice();
    const collapsed = (array, start = 0) => array[start] === array[start + 3] && array[start + 1] === array[start + 4]
        && array[start + 2] === array[start + 5];
    const samples = [];
    const watch = () => [!whole.visible, collapsed(modelPosition), collapsed(modelPosition, 18), collapsed(wallPosition)];
    visibility.set(['whole', 'left'], []);
    visibility.apply(scene);
    let time = 0;
    globalThis.performance = {now: () => (time += 6)};
    try {
        await frame.apply({pause: async () => {
            samples.push(watch());
            if (samples.length === 1) {
                visibility.set(['whole', 'left', 'right', 'wall'], []);
                visibility.apply(scene);
            }
            await realTask();
        }});
        assert.deepEqual(samples[0], [true, true, false, false]);
        assert.ok(samples.length > 2);
        assert.ok(samples.slice(1).every(sample => sample.every(Boolean)));
        assert.ok(watch().every(Boolean));
        assert.deepEqual(frame.stats().unlitModels, []);
        const color = scene.children.filter(node => node.name === 'Baked colour');
        for (const mesh of color) {
            assert.equal(mesh.visible, false);
            const {position} = mesh.geometry.attributes;
            for (const range of mesh.userData.snapRanges) {
                // The first two source vertices are distinct even while the row is hidden.
                const at = range.pieceId === 'right' ? 18 : 0;
                const original = range.kind === 'furniture' ? originalModel : range.pieceId === 'wall'
                    ? originalWall : whole.geometry.attributes.position.array;
                const offset = range.pieceId === 'wall' ? 2 : range.pieceId === 'whole' ? 4 : 0;
                for (let i = at; i < at + 6; i += 3) {
                    assert.ok(Array.from({length: position.count}, (_, vertex) => vertex).some(vertex =>
                        Math.abs(position.getX(vertex) - (original[i] + offset)) < 1e-6
                        && position.getY(vertex) === original[i + 1] && position.getZ(vertex) === original[i + 2]));
                }
            }
        }
        visibility.set([], []);
        visibility.apply(scene);
        frame.beforeRender();
        assert.equal(frame.stats().color.triangles, 8);
        assert.ok(color.every(mesh => mesh.visible));
        for (const {geometry} of color) {
            const {index, attributes: {position}} = geometry;
            const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3();
            for (let i = 0; i < index.count; i += 3) {
                a.fromBufferAttribute(position, index.getX(i));
                b.fromBufferAttribute(position, index.getX(i + 1)).sub(a);
                c.fromBufferAttribute(position, index.getX(i + 2)).sub(a);
                assert.ok(b.cross(c).lengthSq() > 0);
            }
        }
    } finally {
        globalThis.performance = originalPerformance;
        frame.dispose();
    }
});

await regression('shader links are polled on a timer and can be cancelled', async () => {
    const scene = new THREE.Scene();
    scene.add(indexedWall(0));
    let polls = 0, uniforms = 0, ready = false;
    const renderer = {shadowMap: {}, getRenderTarget: () => null, *createProgramWarmup() {
        yield {isReady() {polls++; return ready;}, getUniforms() {uniforms++;}};
    }};
    const frame = fixtureFrame(scene, {renderer});
    const makeReady = setTimeout(() => {ready = true;}, 140);
    try {
        await frame.apply();
        assert.ok(polls >= 2 && polls <= 24, `Expected a poll about every 10 ms, got ${polls}`);
        assert.equal(uniforms, 1);
        frame.restore();
        ready = false;
        const cancelled = frame.apply();
        setTimeout(() => frame.restore(), 25);
        await cancelled;
        assert.equal(uniforms, 1);
        assert.equal(frame.stats().color.draws, 0);
    } finally {
        clearTimeout(makeReady);
        frame.dispose();
    }
});

await regression('dispose releases an outstanding asynchronous compile', async () => {
    const scene = new THREE.Scene(), source = indexedWall(0);
    scene.add(source);
    let submitted;
    const started = new Promise(resolve => { submitted = resolve; });
    const renderer = {compileAsync() { submitted(); return new Promise(() => {}); }};
    const frame = fixtureFrame(scene, {renderer});
    const preparing = frame.apply();
    await started;
    frame.dispose();
    let timeout;
    try {
        await Promise.race([preparing, new Promise((_, reject) => {
            timeout = setTimeout(() => reject(Error('Preparation is still pending after disposal')), 500);
        })]);
        assert.deepEqual(scene.children, [source]);
    } finally {
        clearTimeout(timeout);
    }
});

await regression('indexed depth batches mask indices without touching positions', async () => {
    const scene = new THREE.Scene(), visibility = createPieceVisibility();
    for (const [i, pieceId] of ['first', 'second'].entries()) {
        const mesh = indexedWall(i * 2);
        mesh.userData.pieceId = pieceId;
        scene.add(mesh);
    }
    const frame = fixtureFrame(scene, {pieceVisibility: visibility});
    await frame.apply();
    const depth = scene.children.find(node => node.name === 'Baked depth pass').children[0];
    assert.equal(depth.geometry.attributes.position.count, 8);
    const positions = depth.geometry.attributes.position.array.slice();
    const indices = depth.geometry.index.array.slice();
    visibility.set(['first'], []);
    visibility.apply(scene);
    frame.beforeRender();
    assert.deepEqual(depth.geometry.attributes.position.array, positions);
    assert.equal(new Set(depth.geometry.index.array.slice(0, 6)).size, 1);
    assert.deepEqual(depth.geometry.index.array.slice(6), indices.slice(6));
    frame.dispose();
});

await regression('colour batches preserve independent shadow flags', async () => {
    const scene = new THREE.Scene();
    for (const [i, flags] of [[false, false], [true, false], [false, true], [true, false]].entries()) {
        const wall = indexedWall(i * 2);
        [wall.castShadow, wall.receiveShadow] = flags;
        scene.add(wall);
    }
    const frame = fixtureFrame(scene);
    await frame.apply();
    const colour = scene.children.filter(node => node.name === 'Baked colour');
    assert.deepEqual(colour.map(mesh => [mesh.castShadow, mesh.receiveShadow, mesh.geometry.index.count]),
        [[false, false, 6], [true, false, 12], [false, true, 6]]);
    frame.dispose();
});

await regression('the stage finds its haze already bound, so the warmed programs are the drawn ones', async () => {
    const scene = new THREE.Scene(), stage = installStageHaze(scene);
    const wall = indexedWall(0);
    scene.add(wall);
    stage.prepare(scene);
    const frame = fixtureFrame(scene);
    await frame.apply();
    const draw = scene.children.find(node => node.name === 'Baked colour');
    const materials = [];
    for (const clipped of [false, true]) {
        wall.material.opacity = clipped ? .5 : 1;
        wall.material.depthWrite = !clipped;
        frame.beforeRender();
        const material = draw.material;
        materials.push(material);
        assert.equal(material.transparent, clipped);
        const before = [material.customProgramCacheKey(), material.onBeforeCompile];
        stage.prepare(scene);
        assert.deepEqual([material.customProgramCacheKey(), material.onBeforeCompile], before);
    }
    assert.notEqual(materials[0], materials[1]);
    const nextStage = installStageHaze(new THREE.Scene());
    nextStage.set({radius: 17});
    const before = draw.material.onBeforeCompile;
    nextStage.prepare(scene);
    assert.notEqual(draw.material.onBeforeCompile, before);
    const rebound = draw.material.onBeforeCompile;
    nextStage.prepare(scene);
    assert.equal(draw.material.onBeforeCompile, rebound);
    frame.dispose();
});

await regression('rich surfaces, glass, mirror and water run in the Baked frame with reflections and restore cleanly', async () => {
    const {createReflections} = await baked('reflections');
    const scene = new THREE.Scene();
    const wall = indexedWall(0);
    wall.material = new THREE.MeshStandardMaterial({name: 'interior_wall', roughness: 0.85, metalness: 0});
    const metal = indexedWall(2);
    metal.material = new THREE.MeshStandardMaterial({name: 'stainless', color: 0xd0d4d8, roughness: 0.25, metalness: 0.9});
    const mirror = indexedWall(4);
    mirror.material = new THREE.MeshStandardMaterial({name: 'bath-mirror', color: 0xfafbfc, roughness: 0.03, metalness: 1.0});
    const glassGeo = new THREE.PlaneGeometry(1, 1);
    const glassMat = new THREE.MeshStandardMaterial({name: 'glass', color: 0xb9d7db, transparent: true, opacity: 0.26, roughness: 0.1, depthWrite: false});
    const glass = new THREE.Mesh(glassGeo, glassMat);
    glass.position.x = 6;
    const waterGeo = new THREE.PlaneGeometry(2, 2);
    waterGeo.rotateX(-Math.PI / 2);
    const waterMat = new THREE.MeshStandardMaterial({name: 'water', color: 0x7fd0e6, transparent: true, opacity: 0.65, roughness: 0.12, depthWrite: false});
    waterMat.userData.waterSurface = {
        waterTime: {value: 0}, waterMotion: {value: new THREE.Vector3()},
        waterBaseOpacity: {value: 0.65}, waterLookWave: {value: new THREE.Vector4(1, 1, 0, 0)},
        waterMotionTime: {value: new THREE.Vector4(0, 0, 0, 0)},
    };
    const water = new THREE.Mesh(waterGeo, waterMat);
    water.position.x = 8;
    scene.add(wall, metal, mirror, glass, water);

    const plan = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
        rooms: [{id: 'r1', level: 'L1', polygon: [[-10, -10], [20, -10], [20, 10], [-10, 10]]}]}]};
    const refl = createReflections({renderer: {getContext: () => ({isContextLost: () => true}), domElement: new EventTarget()}, scene, plan, sum});
    const frame = fixtureFrame(scene, {plan, reflections: refl});
    refl.apply(frame);
    for (let pass = 0; pass < 2; pass++) {
        await frame.apply();
        const stats = frame.stats();
        assert.ok(stats.textureUnits <= 5, `textureUnits ${stats.textureUnits} exceeds 5`);
        assert.equal(stats.low.glass || 0, 0, 'Baked takes over glass');
        assert.equal(stats.low.water || 0, 0, 'Baked takes over water');
        assert.equal(glass.layers.mask, 0, 'Low glass hidden');
        assert.equal(water.layers.mask, 0, 'Low water hidden');
        assert.equal(mirror.layers.mask, 0, 'Low mirror hidden');
        assert.equal(metal.layers.mask, 0, 'Low metal hidden');
        const bakedNodes = scene.children.filter(n => n.material?.userData?.bakedFrame);
        assert.ok(bakedNodes.some(n => n.material.userData.bakedRich === null), 'plain wall stays plain');
        assert.ok(bakedNodes.some(n => n.material.userData.bakedRich === 'rich'), 'metal is rich');
        assert.ok(bakedNodes.some(n => n.material.userData.bakedRich === 'mirror'), 'mirror is mirror');
        assert.ok(bakedNodes.some(n => n.material.userData.bakedRich === 'glass'), 'glass is glass');
        assert.ok(bakedNodes.some(n => n.material.userData.bakedRich === 'water'), 'water is water');
        frame.restore();
        assert.equal(glass.layers.mask, 1);
        assert.equal(water.layers.mask, 1);
        assert.equal(mirror.layers.mask, 1);
        assert.equal(metal.layers.mask, 1);
        assert.equal(scene.children.length, 5);
    }
    frame.dispose();
    refl.dispose();
});

await regression('skinned glass stays on the Low path and is reported in stats', async () => {
    const {createReflections} = await baked('reflections');
    const scene = new THREE.Scene();
    const glassGeo = new THREE.PlaneGeometry(1, 1);
    const vc = glassGeo.attributes.position.count;
    glassGeo.setAttribute('skinIndex', new THREE.Uint16BufferAttribute(new Uint16Array(vc * 4), 4));
    const weights = new Float32Array(vc * 4);
    for (let i = 0; i < vc; i++) weights[i * 4] = 1;
    glassGeo.setAttribute('skinWeight', new THREE.Float32BufferAttribute(weights, 4));
    const glassMat = new THREE.MeshStandardMaterial({name: 'glass', color: 0xb9d7db, transparent: true, opacity: 0.26, roughness: 0.1, depthWrite: false});
    const doorPane = new THREE.SkinnedMesh(glassGeo, glassMat);
    const bone = new THREE.Bone();
    doorPane.add(bone);
    doorPane.bind(new THREE.Skeleton([bone]));
    doorPane.userData.garageDoor = true;
    scene.add(doorPane);

    const plan = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
        rooms: [{id: 'r1', level: 'L1', polygon: [[-10, -10], [20, -10], [20, 10], [-10, 10]]}]}]};
    const refl = createReflections({renderer: {getContext: () => ({isContextLost: () => true}), domElement: new EventTarget()}, scene, plan, sum});
    const frame = fixtureFrame(scene, {plan, reflections: refl});
    refl.apply(frame);
    await frame.apply();
    assert.equal(doorPane.layers.mask, 1, 'skinned glass must stay on the Low source path');
    assert.ok((frame.stats().low['skinned glass'] || 0) >= 1, 'stats() must report skinned glass kept on Low');
    assert.equal(scene.children.filter(n => n.material?.userData?.bakedRich === 'glass').length, 0, 'no static glass replacement created');
    frame.dispose();
    refl.dispose();
});

await regression('batched glass preserves snapRanges and per-piece visibility through optical takeover', async () => {
    const {createReflections} = await baked('reflections');
    const scene = new THREE.Scene(), visibility = createPieceVisibility();
    const glassGeo = new THREE.PlaneGeometry(2, 1, 2, 1).toNonIndexed();
    const glassMat = new THREE.MeshStandardMaterial({name: 'glass', color: 0xb9d7db, transparent: true, opacity: 0.26, roughness: 0.1, depthWrite: false});
    const mesh = new THREE.Mesh(glassGeo, glassMat);
    mesh.userData.snapRanges = [
        {pieceId: 'open-a', kind: 'window', start: 0, count: 6},
        {pieceId: 'open-b', kind: 'window', start: 6, count: 6},
    ];
    scene.add(mesh);

    const plan = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
        rooms: [{id: 'r1', level: 'L1', polygon: [[-10, -10], [20, -10], [20, 10], [-10, 10]]}]}]};
    const refl = createReflections({renderer: {getContext: () => ({isContextLost: () => true}), domElement: new EventTarget()}, scene, plan, sum});
    const frame = fixtureFrame(scene, {plan, reflections: refl, pieceVisibility: visibility});
    refl.apply(frame);
    await frame.apply();
    const bakedGlass = scene.children.find(n => n.material?.userData?.bakedRich === 'glass');
    assert.ok(bakedGlass, 'glass taken over by Baked');
    assert.equal(bakedGlass.userData.snapRanges.length, 2, 'snapRanges preserved on baked glass');
    visibility.set(['open-a'], []);
    visibility.apply(scene);
    frame.beforeRender();
    const rangeA = bakedGlass.userData.snapRanges.find(r => r.pieceId === 'open-a');
    const rangeB = bakedGlass.userData.snapRanges.find(r => r.pieceId === 'open-b');
    assert.equal(new Set(bakedGlass.geometry.index.array.slice(rangeA.start, rangeA.start + rangeA.count)).size, 1, 'hidden pane range collapsed');
    assert.ok(new Set(bakedGlass.geometry.index.array.slice(rangeB.start, rangeB.start + rangeB.count)).size > 1, 'visible pane range intact');
    frame.dispose();
    refl.dispose();
});

await regression('independent optical panes do not interfere on fade or in-place tint and keep authored base opacity', async () => {
    const {createReflections} = await baked('reflections');
    const scene = new THREE.Scene();
    const matA = new THREE.MeshStandardMaterial({name: 'glass', color: 0xb9d7db, transparent: true, opacity: 0.26, roughness: 0.1, depthWrite: false});
    const matB = new THREE.MeshStandardMaterial({name: 'glass', color: 0xb9d7db, transparent: true, opacity: 0.26, roughness: 0.1, depthWrite: false});
    const paneA = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), matA);
    const paneB = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), matB);
    paneB.position.x = 2;
    scene.add(paneA, paneB);

    const plan = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
        rooms: [{id: 'r1', level: 'L1', polygon: [[-10, -10], [20, -10], [20, 10], [-10, 10]]}]}]};
    const refl = createReflections({renderer: {getContext: () => ({isContextLost: () => true}), domElement: new EventTarget()}, scene, plan, sum});
    const frame = fixtureFrame(scene, {plan, reflections: refl});
    refl.apply(frame);
    await frame.apply();
    const bakedGlass = scene.children.filter(n => n.material?.userData?.bakedRich === 'glass');
    assert.equal(bakedGlass.length, 2, 'separate material owners stay in separate glass batches');
    const shaderA = {...THREE.ShaderLib.basic, uniforms: {}};
    bakedGlass[0].material.onBeforeCompile(shaderA);
    matA.opacity = 0.05;
    matA.color.setHex(0xffccaa);
    frame.beforeRender();
    assert.equal(paneA.layers.mask, 0, 'in-place tint change keeps Baked optical draw');
    assert.ok(Math.abs(bakedGlass[0].material.opacity - 0.05) < 1e-6, 'pane A opacity updated');
    assert.ok(Math.abs(bakedGlass[1].material.opacity - 0.26) < 1e-6, 'pane B opacity untouched');
    assert.ok(Math.abs(shaderA.uniforms.uPaneBaseOpacity.value - 0.26) < 1e-6, 'uPaneBaseOpacity stays at authored 0.26, not live 0.05');
    assert.equal(bakedGlass[0].material.color.getHex(), 0xffccaa, 'pane A tint synced in place');
    frame.dispose();
    refl.dispose();
});

await regression('frame owns its store and place table across store rebinding, room reorder, mid-capture rebuild, and store disposal', async () => {
    const {createReflections} = await baked('reflections');
    function makeMockRenderer() {
        return {
            domElement: new EventTarget(),
            autoClear: true, localClippingEnabled: true, clippingPlanes: [],
            toneMapping: THREE.ACESFilmicToneMapping, xr: {enabled: false},
            shadowMap: {enabled: false, autoUpdate: true, needsUpdate: false},
            info: {autoReset: true, render: {frame: 1, calls: 0, triangles: 0, points: 0, lines: 0}},
            viewport: new THREE.Vector4(0, 0, 100, 100), scissor: new THREE.Vector4(0, 0, 100, 100),
            scissorTest: false, clearColor: new THREE.Color(), clearAlpha: 1, target: null,
            state: {viewport() {}, scissor() {}, setScissorTest() {}, buffers: {color: {setMask() {}}}},
            gl: {
                FRAMEBUFFER: 1, FRAMEBUFFER_COMPLETE: 2, SCISSOR_BOX: 3, SCISSOR_TEST: 4,
                getExtension: () => ({}), isContextLost: () => false,
                getParameter: () => [0, 0, 100, 100], isEnabled: () => false, checkFramebufferStatus: () => 2,
            },
            getContext() { return this.gl; },
            getRenderTarget() { return this.target; },
            getActiveCubeFace: () => 0, getActiveMipmapLevel: () => 0,
            setRenderTarget(t) { this.target = t; },
            getViewport(o) { return o.copy(this.viewport); }, getCurrentViewport(o) { return o.copy(this.viewport); },
            getScissor(o) { return o.copy(this.scissor); }, getScissorTest: () => false,
            setViewport() {}, setScissor() {}, setScissorTest() {},
            getClearColor(o) { return o.copy(this.clearColor); }, getClearAlpha: () => 1,
            setClearColor() {}, clear() {}, render() {},
            readRenderTargetPixels(_rt, _x, _y, _w, _h, out) { out.set([0.4, 0.4, 0.4, 1.0]); },
        };
    }
    const plan = {
        buildings: [{
            id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [
                {id: 'kitchen', level: 'L1', polygon: [[0, 0], [12, 0], [12, 12], [0, 12]]},
                {id: 'bath', level: 'L1', polygon: [[20, 0], [32, 0], [32, 12], [20, 12]]},
            ],
        }],
    };
    const scene = new THREE.Scene();
    const kMetal = indexedWall(0);
    kMetal.position.set(6 * 0.3048, 1.0, -6 * 0.3048);
    kMetal.material = new THREE.MeshStandardMaterial({name: 'stainless', roughness: 0.2, metalness: 0.9});
    const bMetal = indexedWall(0);
    bMetal.position.set(26 * 0.3048, 1.0, -6 * 0.3048);
    bMetal.material = new THREE.MeshStandardMaterial({name: 'chrome', roughness: 0.15, metalness: 0.95});
    scene.add(kMetal, bMetal);

    const mockR = makeMockRenderer();
    const sumReady = {texture: sum.texture, settled: true};
    const storeA = createReflections({renderer: mockR, scene, plan, sum: sumReady, size: 64});
    const storeB = createReflections({renderer: mockR, scene, plan, sum: sumReady, size: 64});
    const frame = fixtureFrame(scene, {plan, reflections: storeA, sum: sumReady});
    storeA.apply(frame);
    await frame.apply();

    // Capture both rooms on storeA
    let guard = 0;
    while (!storeA.settled && guard++ < 200) storeA.step({still: true});
    assert.equal(storeA.settled, true);
    const kPlaceBefore = storeA.places.find(p => p.roomId === 'kitchen');
    const bPlaceBefore = storeA.places.find(p => p.roomId === 'bath');
    const kLayerBefore = kPlaceBefore.layer;
    const bLayerBefore = bPlaceBefore.layer;
    assert.ok(kLayerBefore >= 0 && bLayerBefore >= 0);

    // Reverse room order in plan: table must NOT corrupt live batches until frame.apply() swaps both together!
    plan.buildings[0].rooms.reverse();
    storeA.apply(frame);
    // Reapply frame: publishes new table + remapped batches together, preserving finished pictures for unchanged rooms!
    await frame.apply();
    const kPlaceAfter = storeA.places.find(p => p.roomId === 'kitchen');
    const bPlaceAfter = storeA.places.find(p => p.roomId === 'bath');
    assert.equal(kPlaceAfter.index, 2, 'kitchen moved to index 2');
    assert.equal(bPlaceAfter.index, 1, 'bath moved to index 1');
    assert.equal(kPlaceAfter.ready, true, 'unchanged kitchen kept its finished picture');
    assert.equal(bPlaceAfter.ready, true, 'unchanged bath kept its finished picture');
    assert.equal(kPlaceAfter.layer, kLayerBefore, 'kitchen kept its layer');
    assert.equal(bPlaceAfter.layer, bLayerBefore, 'bath kept its layer');
    const bakedRichMeshes = scene.children.filter(n => n.material?.userData?.bakedRich === 'rich');
    const placeValues = new Set();
    for (const m of bakedRichMeshes) {
        for (const v of m.geometry.attributes.bakedPlace.array) placeValues.add(v);
    }
    assert.ok(placeValues.has(1) && placeValues.has(2), 'bakedPlace vertices updated to match new indices');

    // Mid-capture frame replacement drops active capture so faces cannot mix across frames
    storeA.request('immediate');
    assert.equal(storeA.step({still: true}), true); // face 0 rendered
    assert.equal(storeA.stats().activeCapture, true, 'capture is in progress');
    frame.restore();
    await frame.apply();
    assert.equal(storeA.stats().activeCapture, false, 'mid-capture dropped at frame swap');

    // Store rebinding takes effect at the next apply(), NOT on live materials
    const liveMat = scene.children.find(n => n.material?.userData?.bakedRich === 'rich').material;
    const liveShader = {...THREE.ShaderLib.basic, uniforms: {}};
    liveMat.onBeforeCompile(liveShader);
    assert.equal(liveShader.uniforms.bakedRefl, storeA.uniforms.bakedRefl);
    frame.setReflections(storeB);
    const stillAShader = {...THREE.ShaderLib.basic, uniforms: {}};
    liveMat.onBeforeCompile(stillAShader);
    assert.equal(stillAShader.uniforms.bakedRefl, storeA.uniforms.bakedRefl, 'live material unchanged before next apply()');
    await frame.apply();
    const nextMat = scene.children.find(n => n.material?.userData?.bakedRich === 'rich').material;
    const nextShader = {...THREE.ShaderLib.basic, uniforms: {}};
    nextMat.onBeforeCompile(nextShader);
    assert.equal(nextShader.uniforms.bakedRefl, storeB.uniforms.bakedRefl, 'new frame binds storeB');

    // Disposing storeA clears its texture uniform so no material holds a disposed texture
    storeA.dispose();
    assert.equal(storeA.uniforms.bakedRefl.value, null, 'disposed storeA clears bakedRefl uniform');
    storeB.dispose();
    assert.equal(storeB.uniforms.bakedRefl.value, null, 'disposed storeB clears bakedRefl uniform');
    frame.dispose();
});

await regression('frame beforeRender does not mutate displayed batches during capture and cleanup runs even when uncut throws', async () => {
    const {createReflections} = await baked('reflections');
    const scene = new THREE.Scene();
    const wall = indexedWall(0);
    wall.material = new THREE.MeshStandardMaterial({name: 'interior_wall', roughness: 0.85, metalness: 0});
    const glass = new THREE.Mesh(
        new THREE.PlaneGeometry(1, 1),
        new THREE.MeshStandardMaterial({name: 'glass', color: 0xb9d7db, transparent: true, opacity: 0.26, roughness: 0.1, depthWrite: false}),
    );
    glass.position.set(1, 1, -1);
    scene.add(wall, glass);

    const plan = {buildings: [{id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
        rooms: [{id: 'r1', level: 'L1', polygon: [[-10, -10], [20, -10], [20, 10], [-10, 10]]}]}]};
    let frameRef = null;
    let throwUncutRestore = false;
    const mockR = {
        domElement: new EventTarget(),
        autoClear: true, localClippingEnabled: true, clippingPlanes: [],
        toneMapping: THREE.ACESFilmicToneMapping, xr: {enabled: false},
        shadowMap: {enabled: false, autoUpdate: true, needsUpdate: false},
        info: {autoReset: true, render: {frame: 1, calls: 0, triangles: 0, points: 0, lines: 0}},
        viewport: new THREE.Vector4(0, 0, 100, 100), scissor: new THREE.Vector4(0, 0, 100, 100),
        scissorTest: false, clearColor: new THREE.Color(), clearAlpha: 1, target: null,
        state: {viewport() {}, scissor() {}, setScissorTest() {}, buffers: {color: {setMask() {}}}},
        gl: {
            FRAMEBUFFER: 1, FRAMEBUFFER_COMPLETE: 2, SCISSOR_BOX: 3, SCISSOR_TEST: 4,
            getExtension: () => ({}), isContextLost: () => false,
            getParameter: () => [0, 0, 100, 100], isEnabled: () => false, checkFramebufferStatus: () => 2,
        },
        getContext() { return this.gl; },
        getRenderTarget() { return this.target; },
        getActiveCubeFace: () => 0, getActiveMipmapLevel: () => 0,
        setRenderTarget(t) { this.target = t; },
        getViewport(o) { return o.copy(this.viewport); }, getCurrentViewport(o) { return o.copy(this.viewport); },
        getScissor(o) { return o.copy(this.scissor); }, getScissorTest: () => false,
        setViewport() {}, setScissor() {}, setScissorTest() {},
        getClearColor(o) { return o.copy(this.clearColor); }, getClearAlpha: () => 1,
        setClearColor() {}, clear() {},
        render() {
            // Simulate a scene render hook invoking frame.beforeRender() during capture!
            frameRef?.beforeRender();
        },
    };
    const sumReady = {texture: sum.texture, settled: true};
    const refl = createReflections({
        renderer: mockR, scene, plan, sum: sumReady, size: 64,
        uncut: () => () => { if (throwUncutRestore) throw new Error('uncut undo boom'); },
    });
    const frame = fixtureFrame(scene, {plan, reflections: refl, sum: sumReady});
    frameRef = frame;
    refl.apply(frame);
    await frame.apply();
    const bakedGlass = scene.children.find(n => n.material?.userData?.bakedRich === 'glass');
    const beforeIndices = Array.from(bakedGlass.geometry.index.array);
    assert.equal(bakedGlass.visible, true);

    // Step capture while render hook runs frame.beforeRender()
    refl.step({still: true});
    assert.deepEqual(Array.from(bakedGlass.geometry.index.array), beforeIndices, 'displayed glass indices untouched by capture');
    assert.equal(bakedGlass.visible, true, 'displayed glass remains visible after capture');
    assert.equal(refl.uniforms.bakedCaptureMode.value, 0, 'capture mode restored');

    // Now force uncut restore to throw and verify cleanup STILL runs!
    throwUncutRestore = true;
    assert.throws(() => refl.step({still: true}), /uncut undo boom/);
    assert.equal(refl.uniforms.bakedCaptureMode.value, 0, 'capture mode restored even after uncut throw');
    assert.equal(bakedGlass.visible, true, 'glass visibility restored even after uncut throw');
    assert.equal(glass.visible, true, 'source glass visibility restored even after uncut throw');
    // And normal beforeRender still works afterward!
    glass.visible = false;
    frame.beforeRender();
    assert.equal(bakedGlass.visible, false, 'beforeRender resumes working after failed capture cleanup');

    frame.dispose();
    refl.dispose();
});

await regression('round-2 Must 1: failed rebuild or disposed/replaced store leaves live frame, layers, plants, and visibility intact', async () => {
    const {createReflections} = await baked('reflections');
    function makeR() {
        return {
            domElement: new EventTarget(),
            autoClear: true, localClippingEnabled: true, clippingPlanes: [],
            toneMapping: THREE.ACESFilmicToneMapping, xr: {enabled: false},
            shadowMap: {enabled: false, autoUpdate: true, needsUpdate: false},
            info: {autoReset: true, render: {frame: 1, calls: 0, triangles: 0, points: 0, lines: 0}},
            viewport: new THREE.Vector4(0, 0, 100, 100), scissor: new THREE.Vector4(0, 0, 100, 100),
            scissorTest: false, clearColor: new THREE.Color(), clearAlpha: 1, target: null,
            state: {viewport() {}, scissor() {}, setScissorTest() {}, buffers: {color: {setMask() {}}}},
            gl: {
                FRAMEBUFFER: 1, FRAMEBUFFER_COMPLETE: 2, SCISSOR_BOX: 3, SCISSOR_TEST: 4,
                getExtension: () => ({}), isContextLost: () => false,
                getParameter: () => [0, 0, 100, 100], isEnabled: () => false, checkFramebufferStatus: () => 2,
            },
            getContext() { return this.gl; },
            getRenderTarget() { return this.target; },
            getActiveCubeFace: () => 0, getActiveMipmapLevel: () => 0,
            setRenderTarget(t) { this.target = t; },
            getViewport(o) { return o.copy(this.viewport); }, getCurrentViewport(o) { return o.copy(this.viewport); },
            getScissor(o) { return o.copy(this.scissor); }, getScissorTest: () => false,
            setViewport() {}, setScissor() {}, setScissorTest() {},
            getClearColor(o) { return o.copy(this.clearColor); }, getClearAlpha: () => 1,
            setClearColor() {}, clear() {}, render() {},
            readRenderTargetPixels(_rt, _x, _y, _w, _h, out) { out.set([0.4, 0.4, 0.4, 1.0]); },
        };
    }
    const plan = {
        buildings: [{
            id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [
                {id: 'kitchen', level: 'L1', polygon: [[0, 0], [12, 0], [12, 12], [0, 12]]},
                {id: 'bath', level: 'L1', polygon: [[20, 0], [32, 0], [32, 12], [20, 12]]},
            ],
        }],
    };
    const scene = new THREE.Scene();
    const kMetal = indexedWall(0);
    kMetal.position.set(6 * 0.3048, 1.0, -6 * 0.3048);
    kMetal.material = new THREE.MeshStandardMaterial({name: 'stainless', roughness: 0.2, metalness: 0.9});
    kMetal.userData.pieceId = 'k-metal';
    const bMetal = indexedWall(0);
    bMetal.position.set(26 * 0.3048, 1.0, -6 * 0.3048);
    bMetal.material = new THREE.MeshStandardMaterial({name: 'chrome', roughness: 0.15, metalness: 0.95});
    bMetal.userData.pieceId = 'b-metal';
    scene.add(kMetal, bMetal);

    const visibility = createPieceVisibility();
    visibility.set(['b-metal'], []);
    visibility.apply(scene);

    const mockR = makeR();
    const sumReady = {texture: sum.texture, settled: true};
    const storeA = createReflections({renderer: mockR, scene, plan, sum: sumReady, size: 64});
    let releaseWarm = null;
    const warmRenderer = {
        localClippingEnabled: true,
        compileAsync() {
            if (!releaseWarm) return Promise.resolve();
            return new Promise(resolve => { const r = releaseWarm; releaseWarm = () => { r(); resolve(); }; });
        },
    };
    const frame = fixtureFrame(scene, {renderer: warmRenderer, plan, reflections: storeA, sum: sumReady, pieceVisibility: visibility});
    storeA.apply(frame);
    await frame.apply();
    const origRichMeshes = scene.children.filter(n => n.material?.userData?.bakedRich === 'rich');
    assert.ok(origRichMeshes.length >= 1, 'initial rich meshes attached');
    assert.equal(kMetal.layers.mask, 0, 'kMetal drawn by Baked');
    assert.equal(frame.hasState(), true);

    // 1. Throw from commitTable() during rebuild -> old frame MUST stay intact!
    const origCommit = storeA.commitTable;
    storeA.commitTable = () => { throw new Error('boom commitTable'); };
    plan.buildings[0].rooms.reverse();
    storeA.apply(frame);
    await assert.rejects(frame.apply(), /boom commitTable/);
    assert.equal(frame.hasState(), true, 'old frame state survives commitTable throw');
    assert.equal(kMetal.layers.mask, 0, 'source mesh stays on layer 0 after commitTable throw');
    for (const m of origRichMeshes) assert.equal(m.parent, scene, 'old rich mesh stays attached after commitTable throw');
    assert.equal(scene.children.filter(n => n.material?.userData?.bakedRich === 'rich').length, origRichMeshes.length, 'no draft meshes leaked');
    storeA.commitTable = origCommit;

    // 2. Throw from pieceVisibility.apply() during rebuild -> old frame MUST stay intact!
    const origVisApply = visibility.apply.bind(visibility);
    let failVisOnce = true;
    visibility.apply = (...args) => {
        if (failVisOnce) { failVisOnce = false; throw new Error('boom visibility'); }
        return origVisApply(...args);
    };
    await assert.rejects(frame.apply(), /boom visibility/);
    assert.equal(frame.hasState(), true, 'old frame state survives visibility throw');
    assert.equal(kMetal.layers.mask, 0, 'source mesh stays on layer 0 after visibility throw');
    for (const m of origRichMeshes) assert.equal(m.parent, scene, 'old rich mesh stays attached after visibility throw');
    visibility.apply = origVisApply;

    // 3. Store disposed while links are awaited -> commitTable returns false / caller obeys and keeps old frame!
    const heldResolves = [];
    warmRenderer.compileAsync = () => new Promise(resolve => { heldResolves.push(resolve); });
    const storeB = createReflections({renderer: mockR, scene, plan, sum: sumReady, size: 64});
    frame.setReflections(storeB);
    const pendingApply = frame.apply();
    await new Promise(resolve => setTimeout(resolve, 10));
    storeB.dispose();
    heldResolves.splice(0).forEach(r => r());
    await pendingApply;
    assert.equal(frame.hasState(), true, 'old frame kept when pending store is disposed mid-link');
    assert.equal(kMetal.layers.mask, 0, 'source stays on layer 0 when pending store disposed');
    for (const m of origRichMeshes) assert.equal(m.parent, scene, 'old rich mesh still attached when pending store disposed');
    assert.equal(frame.reflections, storeA, 'frame still owns storeA after aborted storeB rebuild');

    // 4. Store replaced while links are awaited -> aborted draft does NOT overwrite live frame!
    const storeC = createReflections({renderer: mockR, scene, plan, sum: sumReady, size: 64});
    const storeD = createReflections({renderer: mockR, scene, plan, sum: sumReady, size: 64});
    frame.setReflections(storeC);
    const pendingApply2 = frame.apply();
    await new Promise(resolve => setTimeout(resolve, 10));
    frame.setReflections(storeD);
    heldResolves.splice(0).forEach(r => r());
    await pendingApply2;
    assert.equal(frame.hasState(), true, 'old frame kept when store replaced mid-link');
    for (const m of origRichMeshes) assert.equal(m.parent, scene, 'old rich mesh still attached when store replaced mid-link');

    storeC.dispose();
    storeD.dispose();
    storeA.dispose();
    frame.dispose();
});

await regression('round-2 Should 1, 2, 5: capture eligibility shares display predicate, doorway chunks included, plant proxies reused with live instance bounds, unchanged index selection skips upload', async () => {
    const {createReflections} = await baked('reflections');
    const FT = 0.3048;
    const plan = {
        buildings: [{
            id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [
                {id: 'roomA', level: 'L1', polygon: [[0, 0], [12, 0], [12, 12], [0, 12]]},
                {id: 'roomB', level: 'L1', polygon: [[12, 0], [32, 0], [32, 12], [12, 12]]},
            ],
        }],
    };
    const scene = new THREE.Scene();

    // Stainless mesh in roomA (will have material replaced!)
    const stainlessMat = new THREE.MeshStandardMaterial({name: 'stainless', roughness: 0.2, metalness: 0.9});
    const stainless = indexedWall(0);
    stainless.position.set(6 * FT, 1.0, -6 * FT);
    stainless.material = stainlessMat;

    // Cutout mesh in roomA (authored alphaTest) in front of camera looking +X
    const cutoutMat = new THREE.MeshStandardMaterial({name: 'screen', roughness: 0.85, metalness: 0, alphaTest: 0.5});
    const cutout = indexedWall(0);
    cutout.position.set(8 * FT, 1.0, -6 * FT);
    cutout.material = cutoutMat;

    // Far wall chunk inside adjacent roomB at x = 28 ft (~4.88 m past roomA boundary at x = 12 ft!)
    const adjWallMat = new THREE.MeshStandardMaterial({name: 'interior_wall', roughness: 0.9, metalness: 0});
    const adjWall = indexedWall(0);
    adjWall.position.set(28 * FT, 1.0, -6 * FT);
    adjWall.material = adjWallMat;

    // Second mesh sharing adjWallMat in roomA so batch is dynamic (2 chunks)
    const ownWall = indexedWall(0);
    ownWall.position.set(2 * FT, 1.0, -6 * FT);
    ownWall.material = adjWallMat;

    // Instanced baked plant card whose base geometry is at (0,0,0) but its single instance is translated 20 m away!
    const plantGeo = new THREE.PlaneGeometry(1, 2);
    const vc = plantGeo.attributes.position.count;
    const crown = new Float32Array(vc * 9);
    for (let i = 0; i < vc; i++) { crown[i * 9] = 0.5; crown[i * 9 + 4] = 0.5; crown[i * 9 + 8] = 1; }
    plantGeo.setAttribute('plantCardCrown', new THREE.BufferAttribute(crown, 9));
    const plantTex = new THREE.DataTexture(new Uint8Array([0, 200, 0, 255]), 1, 1, THREE.RGBAFormat);
    const plantMat = new THREE.MeshStandardMaterial({name: 'plant', map: plantTex, alphaTest: 0.5});
    plantMat.userData.seasonFoliage = 'card';
    const plantInst = new THREE.InstancedMesh(plantGeo, plantMat, 1);
    plantInst.setMatrixAt(0, new THREE.Matrix4().makeTranslation(20, 1, 0));
    plantInst.instanceMatrix.needsUpdate = true;

    scene.add(stainless, cutout, adjWall, ownWall, plantInst);

    const refl = createReflections({
        renderer: {getContext: () => ({isContextLost: () => true}), domElement: new EventTarget()},
        scene, plan, sum, size: 64,
    });
    const frame = fixtureFrame(scene, {plan, reflections: refl, depthFirst: false});
    refl.apply(frame);
    await frame.apply();
    frame.beforeRender();

    const roomA = refl.places.find(p => p.roomId === 'roomA');
    const yard = refl.places[0];
    const cam = new THREE.PerspectiveCamera(90, 1, 0.1, 100);
    cam.position.copy(roomA.centre);
    cam.lookAt(30 * FT, 1.0, -6 * FT); // looking +X toward roomB!
    cam.updateMatrixWorld(true);
    const frustum = new THREE.Frustum().setFromProjectionMatrix(
        new THREE.Matrix4().multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse));

    // Should 1a: Initially stainless & cutout & roomB far chunk are in capture scene
    const capScene = new THREE.Scene();
    let cleanup = frame.populateCaptureScene(capScene, {place: roomA, frustum, places: refl.places});
    const hasCutout = capScene.children.some(m => m.material.alphaTest === 0.5);
    assert.equal(hasCutout, true, 'authored cutout is drawn in capture with alphaTest');
    const dynWalls = capScene.children.find(m => m.geometry.index?.count === 12);
    assert.ok(dynWalls && dynWalls.geometry.drawRange.count >= 6, 'adjacent roomB chunk past 1.25 m is included through open room boundary');
    cleanup();

    // Should 1b: Replace stainless material -> display returns it to Low AND capture MUST omit stale proxy!
    stainless.material = new THREE.MeshStandardMaterial({name: 'override', color: 0xff0000});
    frame.beforeRender();
    assert.equal(stainless.layers.mask, 1, 'replaced stainless draws via Low source');
    const capScene2 = new THREE.Scene();
    // Look straight at stainless
    cam.lookAt(6 * FT, 1.0, -6 * FT);
    cam.updateMatrixWorld(true);
    const f2 = new THREE.Frustum().setFromProjectionMatrix(
        new THREE.Matrix4().multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse));
    cleanup = frame.populateCaptureScene(capScene2, {place: roomA, frustum: f2, places: refl.places});
    const staleStainless = capScene2.children.some(m => m.material.name.includes('stainless'));
    assert.equal(staleStainless, false, 'stale stainless capture proxy must be excluded after live material replacement');
    cleanup();
    stainless.material = stainlessMat;
    frame.beforeRender();

    // Should 2: Plant proxy reused (same object ID) and live instance bounds at x=20m pass frustum!
    const w1 = frame.captureWarmupTargets();
    const w2 = frame.captureWarmupTargets();
    const p1 = w1.meshes.find(m => m.isInstancedMesh);
    const p2 = w2.meshes.find(m => m.isInstancedMesh);
    assert.ok(p1 && p2 && p1 === p2 && p1.id === p2.id, 'plant proxy must be reused with same object id');
    const plantCam = new THREE.PerspectiveCamera(45, 1, 0.1, 100);
    plantCam.position.set(20, 1, 5);
    plantCam.lookAt(20, 1, 0); // Frustum covers (20,1,0) and EXCLUDES origin (0,0,0)!
    plantCam.updateMatrixWorld(true);
    const plantFrustum = new THREE.Frustum().setFromProjectionMatrix(
        new THREE.Matrix4().multiplyMatrices(plantCam.projectionMatrix, plantCam.matrixWorldInverse));
    const capYard = new THREE.Scene();
    cleanup = frame.populateCaptureScene(capYard, {place: yard, frustum: plantFrustum, places: refl.places});
    const capturedPlant = capYard.children.find(m => m.isInstancedMesh);
    assert.ok(capturedPlant && capturedPlant.id === p1.id, 'instanced plant translated 20 m from origin must pass frustum with reused proxy');
    cleanup();

    // Should 5: Identical consecutive selection MUST NOT bump dynamic index buffer version or upload bytes!
    const wideCam = new THREE.PerspectiveCamera(90, 1, 0.1, 100);
    wideCam.position.set(6 * FT, 1.0, 10);
    wideCam.lookAt(6 * FT, 1.0, -6 * FT);
    wideCam.updateMatrixWorld(true);
    const wideFrustum = new THREE.Frustum().setFromProjectionMatrix(
        new THREE.Matrix4().multiplyMatrices(wideCam.projectionMatrix, wideCam.matrixWorldInverse));
    const mOut1 = {indexUploadBytes: 0}, mOut2 = {indexUploadBytes: 0};
    cleanup = frame.populateCaptureScene(capScene, {place: roomA, frustum: wideFrustum, places: refl.places, metricsOut: mOut1});
    const dynCap = capScene.children.find(m => m.geometry.index?.count === 12);
    const verAfterFirst = dynCap.geometry.index.version;
    cleanup();
    cleanup = frame.populateCaptureScene(capScene, {place: roomA, frustum: wideFrustum, places: refl.places, metricsOut: mOut2});
    assert.equal(dynCap.geometry.index.version, verAfterFirst, 'unchanged selection must not bump capture index version');
    assert.equal(mOut2.indexUploadBytes, 0, 'unchanged selection uploads 0 index bytes');
    cleanup();

    frame.dispose();
    refl.dispose();
});

await regression('round-3 Must 2: plant proxies persist across 50 rebuilds and retire cleanly without deleting live buffers', async () => {
    const {createReflections} = await baked('reflections');
    const FT = 0.3048;
    const plan = {
        buildings: [{
            id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [{id: 'r0', level: 'L1', polygon: [[0, 0], [10, 0], [10, 10], [0, 10]]}],
        }],
    };
    const scene = new THREE.Scene();
    const plantGeo = new THREE.PlaneGeometry(1, 2);
    const vc = plantGeo.attributes.position.count;
    const crown = new Float32Array(vc * 9);
    for (let i = 0; i < vc; i++) { crown[i * 9] = 0.5; crown[i * 9 + 4] = 0.5; crown[i * 9 + 8] = 1; }
    plantGeo.setAttribute('plantCardCrown', new THREE.BufferAttribute(crown, 9));
    const plantTex = new THREE.DataTexture(new Uint8Array([0, 200, 0, 255]), 1, 1, THREE.RGBAFormat);
    const plantMat = new THREE.MeshStandardMaterial({name: 'plant', map: plantTex, alphaTest: 0.5});
    plantMat.userData.seasonFoliage = 'card';
    const inst = new THREE.InstancedMesh(plantGeo, plantMat, 2);
    inst.setMatrixAt(0, new THREE.Matrix4().makeTranslation(0, 1, -2));
    inst.setMatrixAt(1, new THREE.Matrix4().makeTranslation(2, 1, -2));
    inst.instanceMatrix.needsUpdate = true;
    scene.add(inst);

    const refl = createReflections({
        renderer: {getContext: () => ({isContextLost: () => true}), domElement: new EventTarget()},
        scene, plan, sum, size: 32,
    });
    const frame = fixtureFrame(scene, {plan, reflections: refl, depthFirst: false});
    refl.apply(frame);
    await frame.apply();
    const firstProxy = frame.captureWarmupTargets().meshes.find(m => m.isInstancedMesh);
    assert.ok(firstProxy, 'initial instanced plant proxy created');
    const firstId = firstProxy.id;
    let liveMatrixDisposed = 0;
    const origMatDispose = inst.instanceMatrix.dispose?.bind(inst.instanceMatrix);
    inst.instanceMatrix.dispose = () => { liveMatrixDisposed++; origMatDispose?.(); };

    // 50 rebuilds with a changing place table while inst stays in scene -> proxy id MUST stay identical!
    for (let i = 0; i < 50; i++) {
        plan.buildings[0].rooms[0].polygon = [[i * 0.1, 0], [10 + i * 0.1, 0], [10 + i * 0.1, 10], [i * 0.1, 10]];
        refl.apply(frame);
        await frame.apply();
        const curProxy = frame.captureWarmupTargets().meshes.find(m => m.isInstancedMesh);
        assert.equal(curProxy.id, firstId, `rebuild ${i}: retained plant proxy id must stay unchanged`);
    }

    // Remove and re-add inst 10 times: departing proxy dispatches dispose without disposing live instanceMatrix!
    let proxyDisposeEvents = 0;
    for (let i = 0; i < 10; i++) {
        const p = frame.captureWarmupTargets().meshes.find(m => m.isInstancedMesh);
        p.addEventListener('dispose', () => { proxyDisposeEvents++; });
        scene.remove(inst);
        plan.buildings[0].rooms[0].polygon = [[20 + i, 0], [30 + i, 0], [30 + i, 10], [20 + i, 10]];
        refl.apply(frame);
        await frame.apply();
        scene.add(inst);
        plan.buildings[0].rooms[0].polygon = [[40 + i, 0], [50 + i, 0], [50 + i, 10], [40 + i, 10]];
        refl.apply(frame);
        await frame.apply();
    }
    assert.equal(proxyDisposeEvents, 10, 'each removed plant proxy dispatches dispose on retirement');
    assert.equal(liveMatrixDisposed, 0, 'retiring plant proxies must NEVER dispose live instanceMatrix');
    frame.dispose();
    refl.dispose();
    plantGeo.dispose(); plantMat.dispose(); plantTex.dispose();
});

await regression('round-3 Should 1: post-commit old-batch dispose error keeps new frame intact; second-plant throw rolls back cleanly', async () => {
    const {createReflections} = await baked('reflections');
    const FT = 0.3048;
    const plan = {
        buildings: [{
            id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [
                {id: 'rA', level: 'L1', polygon: [[0, 0], [12, 0], [12, 12], [0, 12]]},
                {id: 'rB', level: 'L1', polygon: [[20, 0], [32, 0], [32, 12], [20, 12]]},
            ],
        }],
    };
    const scene = new THREE.Scene();
    const sharedWall = indexedWall(0);
    sharedWall.position.set(6 * FT, 1, -6 * FT);
    sharedWall.material = new THREE.MeshStandardMaterial({name: 'stainless', roughness: 0.2, metalness: 0.9});
    const departingWall = indexedWall(0);
    departingWall.position.set(26 * FT, 1, -6 * FT);
    departingWall.material = new THREE.MeshStandardMaterial({name: 'chrome', roughness: 0.15, metalness: 0.95});

    const mkPlant = (x) => {
        const g = new THREE.PlaneGeometry(1, 2);
        const vc = g.attributes.position.count;
        const cr = new Float32Array(vc * 9);
        for (let i = 0; i < vc; i++) { cr[i * 9] = 0.5; cr[i * 9 + 4] = 0.5; cr[i * 9 + 8] = 1; }
        g.setAttribute('plantCardCrown', new THREE.BufferAttribute(cr, 9));
        const tex = new THREE.DataTexture(new Uint8Array([0, 180, 0, 255]), 1, 1, THREE.RGBAFormat);
        const mat = new THREE.MeshStandardMaterial({name: 'plant', map: tex, alphaTest: 0.5});
        mat.userData.seasonFoliage = 'card';
        const m = new THREE.Mesh(g, mat);
        m.position.set(x, 1, -4 * FT);
        return {m, g, mat, tex};
    };
    const p1 = mkPlant(2);
    scene.add(sharedWall, departingWall, p1.m);

    const refl = createReflections({
        renderer: {getContext: () => ({isContextLost: () => true}), domElement: new EventTarget()},
        scene, plan, sum, size: 32,
    });
    const frame = fixtureFrame(scene, {plan, reflections: refl, depthFirst: false});
    refl.apply(frame);
    await frame.apply();
    const oldBatches = scene.children.filter(n => n.material?.userData?.bakedFrame);
    assert.ok(oldBatches.length >= 2);
    // Attach throwing dispose listeners to old batches
    for (const b of oldBatches) {
        b.geometry.addEventListener('dispose', () => { throw new Error('boom old batch dispose'); });
    }
    // Remove departingWall from scene (so its record departs) and change plan to trigger rebuild!
    scene.remove(departingWall);
    plan.buildings[0].rooms.reverse();
    refl.apply(frame);
    const logged = [];
    const origErr = console.error;
    console.error = (...a) => logged.push(a.join(' '));
    try {
        await frame.apply();
    } finally {
        console.error = origErr;
    }
    assert.equal(frame.hasState(), true, 'new frame stays published despite old batch dispose throw');
    const newBatches = scene.children.filter(n => n.material?.userData?.bakedFrame);
    assert.equal(newBatches.length, 1, 'only new batch for sharedWall is attached');
    assert.ok(!oldBatches.includes(newBatches[0]), 'old batches detached, new batch attached');
    assert.equal(sharedWall.layers.mask, 0, 'shared source mask stays 0');
    assert.equal(departingWall.layers.mask, 1, 'departing source mask restored to 1 before throwing dispose');
    assert.equal(p1.m.material.userData.bakedPlant, true, 'plant material stays baked');
    assert.equal(refl.places[1].roomId, 'rB', 'new table remained committed');
    assert.equal(logged.length, 1, `first retirement error logged once, got ${logged.length}`);

    // Now test second plant attribute install throwing during frame rebuild!
    const p2 = mkPlant(6);
    const p3 = mkPlant(10);
    p3.g.setAttribute = (name, attr) => {
        if (name === 'plantSunShade') throw new Error('boom second new plant attr');
        return THREE.BufferGeometry.prototype.setAttribute.call(p3.g, name, attr);
    };
    scene.add(p2.m, p3.m);
    const tableBeforeFail = refl.places.map(p => p.roomId);
    const batchesBeforeFail = [...newBatches];
    plan.buildings[0].rooms.reverse();
    refl.apply(frame);
    await assert.rejects(frame.apply(), /boom second new plant attr/);
    assert.equal(frame.hasState(), true, 'old frame survives plant throw');
    assert.deepEqual(scene.children.filter(n => n.material?.userData?.bakedFrame), batchesBeforeFail, 'old batches stayed attached');
    assert.equal(sharedWall.layers.mask, 0, 'shared source mask stayed 0');
    assert.equal(p1.m.material.userData.bakedPlant, true, 'existing plant stayed baked');
    assert.equal(p2.m.material, p2.mat, 'first new plant rolled back to source material');
    assert.equal(p2.g.attributes.plantSunShade, undefined, 'first new plant shade attribute rolled back');
    assert.equal(p3.m.material, p3.mat, 'failing new plant left on source material');
    assert.deepEqual(refl.places.map(p => p.roomId), tableBeforeFail, 'reflection table stayed at old table');

    frame.dispose();
    refl.dispose();
    for (const p of [p1, p2, p3]) { p.g.dispose(); p.mat.dispose(); p.tex.dispose(); }
});

await regression('round-3 Should 3: disposing bound store marks frame for rebuild and holds UniformsGroup until detach', async () => {
    const {createReflections} = await baked('reflections');
    const FT = 0.3048;
    const plan = {
        buildings: [{
            id: 'b1', levels: [{id: 'L1', elevation: 0, wall_height: 9}],
            rooms: [{id: 'r1', level: 'L1', polygon: [[0, 0], [12, 0], [12, 12], [0, 12]]}],
        }],
    };
    const scene = new THREE.Scene();
    const metal = indexedWall(0);
    metal.position.set(6 * FT, 1, -6 * FT);
    metal.material = new THREE.MeshStandardMaterial({name: 'stainless', roughness: 0.2, metalness: 0.9});
    scene.add(metal);

    const refl = createReflections({
        renderer: {getContext: () => ({isContextLost: () => true}), domElement: new EventTarget()},
        scene, plan, sum, size: 32,
    });
    const frame = fixtureFrame(scene, {plan, reflections: refl, depthFirst: false});
    refl.apply(frame);
    await frame.apply();
    const richMesh = scene.children.find(n => n.material?.userData?.bakedRich === 'rich');
    assert.ok(richMesh, 'rich mesh attached');
    const group = richMesh.material.uniformsGroups[0];
    let groupDisposed = 0;
    group.addEventListener('dispose', () => { groupDisposed++; });

    // Dispose store while frame still uses it -> group MUST NOT dispose yet!
    refl.dispose();
    assert.equal(groupDisposed, 0, 'UniformsGroup must stay alive while old frame still holds it');

    // Next frame.apply() rebuilds without the disposed store and releases the old UniformsGroup!
    await frame.apply();
    assert.equal(groupDisposed, 1, 'UniformsGroup disposed once old frame detached on rebuild');
    assert.equal(scene.children.filter(n => n.material?.userData?.bakedRich).length, 0, 'rebuilt frame has plain Baked batches, no stale rich batches');
    frame.dispose();
});

await regression('round-4 Item 5: frame suspends glow on restore/dispose and resumes on apply while keeping rows current', async () => {
    const {createBakedGlow} = await baked('glow');
    const scene = new THREE.Scene();
    scene.add(indexedWall(0));
    const mockR = {
        domElement: new EventTarget(),
        toneMappingExposure: 1.2,
        shadowMap: {enabled: false},
        getRenderTarget: () => null,
        getCurrentViewport: v => v.set(0, 0, 1920, 962),
    };
    const glow = createBakedGlow({renderer: mockR, scene, camera: new THREE.PerspectiveCamera()});
    glow.setLamps([
        {id: 'lampA', position: [1, 2, 0], kind: 'point', radius: 0.1},
        {id: 'lampB', position: [5, 2, 0], kind: 'point', radius: 0.1},
    ]);
    glow.update('lampA', [255, 241, 201], 1.0);

    const frame = fixtureFrame(scene, {renderer: mockR, glow});
    assert.equal(glow.mesh.visible, false, 'a lit glow is hidden until the frame has published');
    let duringApply = null;
    const realClock = globalThis.performance;
    let clockMs = 0;
    globalThis.performance = {now: () => (clockMs += 6)}; // every step is over its time, so the apply pauses
    try {
        await assert.rejects(frame.apply({pause: async () => { duringApply = glow.mesh.visible; throw Error('failed pause'); }}), /failed pause/);
    } finally { globalThis.performance = realClock; }
    assert.equal(duringApply, false, 'hidden while the first apply runs');
    assert.equal(glow.mesh.visible, false, 'hidden after a failed first apply');
    await frame.apply();
    assert.equal(glow.mesh.visible, true, 'glow visible after apply');
    assert.equal(glow.stats().draws, 1);
    assert.equal(frame.stats().glow.draws, 1);

    // restore() suspends glow (no halo, no draw)
    frame.restore();
    assert.equal(glow.mesh.visible, false, 'restore hides glow');
    assert.equal(glow.stats().draws, 0, 'restore leaves 0 glow draws');
    assert.equal(frame.stats().glow.draws, 0);

    // Lamp change while suspended keeps rows current without showing halo
    glow.update('lampA', [255, 241, 201], 0);
    glow.update('lampB', [160, 255, 220], 1.0);
    assert.equal(glow.mesh.visible, false, 'suspended glow stays hidden on lamp update');
    assert.equal(glow.stats().draws, 0);
    assert.equal(glow.stats().instances, 1);

    // apply() resumes glow with the new state
    await frame.apply();
    assert.equal(glow.mesh.visible, true, 'apply resumes glow');
    assert.equal(glow.stats().draws, 1);
    assert.equal(glow.mesh.geometry.attributes.iPosRad.data.array[0], 5, 'resumed glow carries updated lampB');

    // frame.dispose() suspends glow without disposing caller-owned glow
    frame.dispose();
    assert.equal(glow.mesh.visible, false, 'frame.dispose suspends glow');
    assert.equal(glow.stats().draws, 0);
    assert.equal(scene.children.includes(glow.mesh), true, 'frame.dispose does not dispose caller-owned glow');
    glow.dispose();
    assert.equal(scene.children.includes(glow.mesh), false);

    // Without a glow the frame behaves unchanged
    const plainFrame = fixtureFrame(scene, {renderer: mockR});
    await plainFrame.apply();
    assert.equal('glow' in plainFrame.stats(), false);
    plainFrame.restore();
    plainFrame.dispose();
});
if (failures.length) throw new AggregateError(failures);
"""


if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
    from tools.demo_seed import demo_furniture_glbs, demo_plan
    from services.twin_library import kit

    furniture = {key: b64encode(data).decode('ascii') for key, (_, _, data) in demo_furniture_glbs().items()}
    run(SCRIPT, {'plan': demo_plan(), 'kit': {**kit('modern_farmhouse'), 'manifest': {}}, 'furniture': furniture})
