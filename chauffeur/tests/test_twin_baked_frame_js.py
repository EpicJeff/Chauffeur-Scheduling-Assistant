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
yard.add(new THREE.Mesh(new THREE.PlaneGeometry(.1, .1), sourceMaterial));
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
const renderer = {localClippingEnabled: true, compileAsync: async root => {
    let programs = 0;
    let weatherPrograms = 0, clippedPrograms = 0;
    root.traverse(node => {
        const material = node.material;
        if (!material?.userData.bakedFrame) return;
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
    assert.ok(programs > 1, 'warm-up covers the draw variants');
    assert.ok(weatherPrograms > 0 && clippedPrograms > 0);
}};
const frame = createBakedFrame({renderer, scene, plan: input.plan, manifest, points, sum,
    pieceVisibility: visibility, camera: new THREE.PerspectiveCamera()});
let pauses = 0;
await frame.apply({pause: async () => {pauses++; await new Promise(resolve => setImmediate(resolve));}});
assert.ok(pauses > 0, 'preparation calls the supplied pause helper');
const stats = frame.stats();
console.log('Demo frame', JSON.stringify(stats));
assert.ok(stats.before.draws > 0 && stats.color.draws > 0 && stats.depth.draws > 0);
assert.ok(stats.programs >= 3 && stats.textureUnits <= 3);
assert.ok(stats.low['no baked chart'] > 0);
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
const modelDepth = generated.find(node => node.material.userData.bakedFrame === 'depth'
    && node.userData.snapRanges.some(range => range.pieceId === 'frame-one'));
const depthRange = modelDepth.userData.snapRanges.find(range => range.pieceId === 'frame-one');
const depthIndexCount = () => new Set(modelDepth.geometry.index.array.slice(depthRange.start, depthRange.start + depthRange.count)).size;
assert.deepEqual(Object.keys(modelDepth.geometry.attributes), ['position']);
assert.equal(depthIndexCount(), 1);
visibility.set([], []);
visibility.apply(scene);
frame.beforeRender();
assert.ok(indexCount(firstRange) > 1);
assert.ok(depthIndexCount() > 1);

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
"""


if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
    from tools.demo_seed import demo_furniture_glbs, demo_plan
    from services.twin_library import kit

    furniture = {key: b64encode(data).decode('ascii') for key, (_, _, data) in demo_furniture_glbs().items()}
    run(SCRIPT, {'plan': demo_plan(), 'kit': {**kit('modern_farmhouse'), 'manifest': {}}, 'furniture': furniture})
