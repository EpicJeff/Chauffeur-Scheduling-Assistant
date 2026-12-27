"""Run the Baked viewer's load and presentation lifecycle without a browser."""
import sys
from base64 import b64encode

from test_twin_baked_layout_js import ROOT, run
from twin_editor_dom import PRELUDE, run_node


SCRIPT = r"""
const {createBakedViewer, bakedStatus} = await baked('viewer');
const {viewerQuality, pickTier} = await import(file('static/twin/twin_tiers.js'));
const search = value => new URLSearchParams(value);
assert.equal(viewerQuality(search('tier=low'), 'baked'), 'low');
assert.equal(viewerQuality(search('tier=baked'), 'low'), 'baked');
assert.equal(viewerQuality(search(''), 'baked'), 'baked');
assert.equal(viewerQuality(search(''), 'bogus'), null);
assert.notEqual(pickTier(search('tier=baked')), 'baked');

const calls = [], messages = [], events = new EventTarget(), root = {name: 'house'};
const faults = {};
let hidden = true, complete = false, allowBaked = true, lampRGB, outstanding = 0;
const own = (name, fields) => {
    outstanding++;
    fields.dispose = () => { outstanding--; calls.push('dispose ' + name); };
    return fields;
};
const layers = [{kind: 'lamp', lamp: 'media_player.tv'}, {kind: 'lamp', lamp: 'light.removed'}];
const loader = createBakedViewer({
    renderer: {domElement: events}, scene: {}, camera: () => null, events,
    status: text => messages.push(text), wake() {}, showBaked: () => allowBaked,
    withPieces(run) {
        assert.equal(hidden, true);
        hidden = false;
        try { return run(); } finally { hidden = true; }
    },
    api: async (path, {signal}) => {
        assert(!signal.aborted);
        calls.push(path);
        if (faults.wait) await new Promise((_, reject) =>
            signal.addEventListener('abort', () => reject(signal.reason), {once: true}));
        if (faults.fetch) throw Error('offline');
        return {ok: !faults.noBake, status: faults.noBake ? 404 : 200,
            json: async () => ({key: 'key', layout: 'layout', points: {raw: 1}, layers}),
            arrayBuffer: async () => new ArrayBuffer(1)};
    },
    modules: {
        validateBaked: manifest => manifest, lightSumSupported: () => !faults.gpu,
        async loadBakedAtlas(node, key, {withPieces}) {
            assert.equal(node, root);
            assert.equal(key, 'layout');
            withPieces(() => assert.equal(hidden, false));
            calls.push('layout');
            return faults.absent ? null : {missing: faults.missing ? [{vertices: 2}] : [],
                matchedVertices: 100, source: 'current'};
        },
        releaseBakedAtlas() { calls.push('release'); },
        async loadPoints(bytes, {signal}) { assert(!signal.aborted); calls.push('points'); return new Map(); },
        createTileStore: () => own('store', {}),
        createDaylight: () => own('day', {ready: true, settled: true, step() { calls.push('day'); }}),
        createLightSum: () => own('sum', {
            get settled() { return complete; }, get problems() { return faults.tile ? ['bad'] : []; },
            step() { calls.push('sum'); return !complete; },
            setLamp(id, rgb) { (lampRGB ??= new Map()).set(id, rgb); },
        }),
        createBakedGlow: () => own('glow', {setLamps() {}, update() {}}),
        createReflections: () => own('reflections', {apply() {}, step() { calls.push('reflection'); return false; }}),
        createBakedFrame: () => own('frame', {
            async apply() { calls.push('frame'); }, hasState() { return true; },
            setPresented(value) { calls.push(value ? 'Baked' : 'Low'); },
            setLight() {}, beforeRender() {},
        }),
        daylightLook: () => ({apply() { calls.push('light'); }}),
        sourceKey: () => 'current',
    },
});
loader.light({look: {}});
const lamp = (key, rgb, intensity) => ({key, rgb, intensity, marker: {device_id: key}, position: [0, 1, 0]});
loader.lamps([lamp('media_player.tv', [128, 64, 255], .5), lamp('light.new', [255, 255, 255], 1)], () => true);
await loader.rebuild({root, plan: {}});
assert(calls.indexOf('api/house/baked') < calls.indexOf('layout'));
assert(calls.indexOf('api/house/baked') < calls.indexOf('points'));
assert(calls.indexOf('frame') < calls.indexOf('light'));
assert(hidden);
assert.deepEqual(lampRGB.get('light.removed'), [0, 0, 0]);
assert(Math.abs(lampRGB.get('media_player.tv')[0] - .10793) < .0001);
loader.step({still: false});
assert(!calls.includes('Baked'));
loader.step({still: true});
assert(!calls.includes('Baked'));
complete = true;
loader.step({still: true});
assert(calls.includes('Baked'));
assert(messages.some(text => text?.includes('light.new')));
const sums = calls.filter(call => call === 'sum').length;
loader.step({still: true});
assert.equal(calls.filter(call => call === 'sum').length, sums);
allowBaked = false;
loader.beforeRender();
assert.equal(calls.at(-1), 'Low');
allowBaked = true;
loader.beforeRender();
assert.equal(calls.at(-1), 'Baked');

for (const failure of ['noBake', 'absent', 'gpu', 'fetch']) {
    faults[failure] = true;
    await loader.rebuild({root, plan: {}});
    assert.equal(outstanding, 0);
    assert.equal(messages.at(-1), bakedStatus[{noBake:'empty', absent:'stale', gpu:'unsupported', fetch:'failed'}[failure]]);
    delete faults[failure];
}
faults.missing = true;
events.dispatchEvent(new Event('online'));
await new Promise(resolve => setTimeout(resolve, 0));
assert.equal(outstanding, 6);
assert(messages.at(-1).includes(bakedStatus.stale));
delete faults.missing;
for (let n = 0; n < 2; n++) {
    events.dispatchEvent(new Event('webglcontextlost', {cancelable: true}));
    assert.equal(outstanding, 0);
    events.dispatchEvent(new Event('webglcontextrestored'));
    await new Promise(resolve => setTimeout(resolve, 0));
    assert.equal(outstanding, 6);
}
for (let n = 0; n < 2; n++) {
    await loader.rebuild({root, plan: {edition: n}});
    assert.equal(outstanding, 6);
    loader.step({still: true});
}
faults.tile = true;
loader.step({still: true});
assert.equal(outstanding, 0);
assert.equal(messages.at(-1), bakedStatus.failed);
delete faults.tile;
faults.wait = true;
const pending = loader.rebuild({root, plan: {}});
loader.dispose();
await pending;
assert.equal(outstanding, 0);
console.log('Baked viewer lifecycle passed');
"""


MOUNT = r"""
const loaded = [];
registerHooks({load(url, ctx, next) {
    if (url.includes('/static/twin/')) loaded.push(url);
    return next(url, ctx);
}});
const fetchPaths = [];
window.chfBase = '/test-ingress/';
globalThis.fetch = async address => {
    const path = String(address);
    fetchPaths.push(path);
    if (path.endsWith('/plants') || path.endsWith('/plant-mixes')) return Response.json({revision:0, species:{}, mixes:{}});
    return new Response(null, {status:404});
};
const {mountTwin} = await import(file('static/twin/twin_view.js'));
const controller = new AbortController();
const makeHost = className => {
    const host = document.createElement('section');
    host.className = className || '';
    document.body.append(host);
    return host;
};
const options = {liveUpdates: false, requiredPlants: controller.signal};
const mount = (extra, className) => mountTwin(makeHost(className), {plan: input.plan,
    kit: structuredClone(input.kit), ...options, ...extra});
const importedBaked = () => loaded.some(url => url.endsWith('/baked/viewer.js'));
for (const tier of ['low', 'medium', 'high', 'max']) {
    location.search = '?test=1';
    const view = await mount({viewer: true, tier, bake: false});
    assert.equal(view.tier, tier);
    assert(!importedBaked());
    view.dispose();
}
location.search = '?test=1&tier=baked';
for (const kind of ['', 'editor-shell']) {
    const view = await mount({tier:'low', bake:false}, kind);
    assert.equal(view.tier, 'low');
    assert(!importedBaked());
    view.dispose();
}
const runner = await mount({tier: 'low', bakedSource: true, bake: {mount() {}}});
assert(!importedBaked());
let finishStatus;
const statusReady = new Promise(resolve => { finishStatus = resolve; });
const viewer = await mount({viewer: true, bakedStatus: text => { if (text) finishStatus(text); }});
assert.equal(viewer.tier, 'baked');
assert.equal(viewer.renderTier, 'low');
assert.equal(await statusReady, 'There is no baked lighting for this house yet.');
assert(importedBaked());
assert(fetchPaths.includes('/test-ingress/api/house/baked'));
location.search = '?test=1&tier=low';
const low = await mount({viewer:true, bake:false});
const {bakedAtlas, captureBakedReceivers, loadBakedAtlas, saveBakedAtlas, storedLayoutKey} =
    await import(file('static/twin/baked/layout.js'));
const {sourceKey} = await import(file('static/twin/baked/source_key.js'));
const {modelCopies, placePoints} = await import(file('static/twin/baked/model_points.js'));
const {compressPoints, packPoints} = await import(file('static/twin/baked/point_map.js'));
const {readPoints} = await import(file('static/twin/baked/point_reader.js'));
const {createBakedFrame} = await import(file('static/twin/baked/frame.js'));
const {createReflections} = await import(file('static/twin/baked/reflections.js'));
const {createHash} = await import('node:crypto');
const {GLTFLoader} = await import('three/addons/loaders/GLTFLoader.js');
const {createPieceVisibility} = await import(file('static/twin/twin_visibility.js'));
function cost(root) {
    let draws = 0, triangles = 0;
    root.traverse(node => {
        if (!node.isMesh || !node.layers.isEnabled(0)) return;
        const geometry = node.geometry;
        draws += Array.isArray(node.material) ? geometry.groups.length : 1;
        triangles += (geometry.index?.count ?? geometry.attributes.position.count) / 3 * (node.count ?? 1);
    });
    return {draws, triangles};
}
const lowCost = cost(low.houseRoot);
const bakedCost = cost(runner.houseRoot);
assert.deepEqual(cost(viewer.houseRoot), bakedCost);
assert(bakedCost.triangles > lowCost.triangles);
console.log('Demo house source meshes', JSON.stringify({low: lowCost, baked: bakedCost}));

const source = sourceKey(input.plan, undefined, viewer.kit);
const runnerReceivers = await captureBakedReceivers(runner.houseRoot);
const viewReceivers = await captureBakedReceivers(viewer.houseRoot);
assert.deepEqual([...runnerReceivers.keys()].sort(), [...viewReceivers.keys()].sort());
const runnerAtlas = bakedAtlas(runner.houseRoot, input.plan);
const bakeKey = storedLayoutKey(runnerAtlas, runnerReceivers, source);
let layoutBytes;
await saveBakedAtlas(runnerAtlas, runnerReceivers, async (_url, {body}) => {
    layoutBytes = body;
    return new Response();
}, {source});
const masks = createPieceVisibility(), hidden = viewer.houseRoot;
masks.set([], ['roof']);
masks.apply(hidden);
const withPieces = fn => {
    masks.restore({keepHiddenPads: true});
    try { return fn(); } finally { masks.apply(hidden); }
};
const loadedLayout = await loadBakedAtlas(hidden, bakeKey, {
    signal: controller.signal, api: async () => new Response(layoutBytes), withPieces,
});
assert.deepEqual(loadedLayout.missing, []);
assert.equal(loadedLayout.source, source);
masks.set([], []);
masks.apply(hidden);
const viewerAtlas = bakedAtlas(viewer.houseRoot, input.plan);
assert.equal(storedLayoutKey(viewerAtlas, viewReceivers, source), bakeKey);

const plan = structuredClone(input.plan);
const building = plan.buildings[0];
building.items ||= [];
const seats = [[13, 18.2], [13, 12.6], [6.8, 11.4], [7, 17.5]];
for (const [i, [asset, bytes]] of Object.entries(input.furniture).entries()) {
    const {scene} = await new GLTFLoader().parseAsync(Uint8Array.from(Buffer.from(bytes, 'base64')).buffer, '');
    scene.userData = {kind:'item', buildingId:building.id, pieceId:asset};
    scene.scale.setScalar(1 / .3048);
    scene.position.set(seats[i][0], .02, -seats[i][1]);
    building.items.push({id:asset, asset, host:{floor:'rm1', u:seats[i][0] / 36, v:seats[i][1] / 22}});
    scene.traverse(node => { if (node.geometry) node.geometry.userData.bakeExcluded = true; });
    runner.houseRoot.add(scene);
    const copy = scene.clone(true);
    copy.traverse(node => { if (node.geometry) node.geometry = node.geometry.clone(); });
    viewer.houseRoot.add(copy);
}
async function points(root, atlas) {
    const copies = await modelCopies(root, plan);
    const placements = placePoints(copies, {page: 1024, pages: atlas.room.pages});
    assert(placements.total > 0);
    const raw = packPoints(copies, placements);
    return {raw, models: placements.models, total: placements.total, vertexPages: placements.vertexPages,
        hash: createHash('sha256').update(raw).digest('hex')};
}
const runnerPoints = await points(runner.houseRoot, runnerAtlas);
const viewPoints = await points(viewer.houseRoot, viewerAtlas);
assert.deepEqual(viewPoints, runnerPoints);
const bakedRenderer = new Renderer();
bakedRenderer.getContext = () => undefined;
const sum = {texture: new RendererTypes.DataArrayTexture(), settled: true};
const ref = createReflections({renderer: bakedRenderer, scene: viewer.scene, plan, sum, camera: viewer.camera});
const maskBefore = new Map();
viewer.houseRoot.traverse(node => maskBefore.set(node, node.layers.mask));
const frame = createBakedFrame({renderer: bakedRenderer, scene: viewer.scene, plan, sum,
    points: await readPoints(await compressPoints(viewPoints.raw), viewPoints.raw.byteLength), presented: false, reflections: ref,
    manifest: {page: 1024, pages: runnerAtlas.room.pages, vertexPages: viewPoints.vertexPages, models: viewPoints.models}});
ref.apply(frame);
await frame.apply();
assert(frame.hasState());
maskBefore.forEach((mask, node) => assert.equal(node.layers.mask, mask));
assert.equal(frame.stats().depth.draws, 0);
frame.setPresented(true);
assert(frame.stats().depth.draws > 0);
assert(frame.stats().textureUnits <= 5);
const {color, depth, textureUnits, programs, addedVertexBytes} = frame.stats();
console.log('Demo Baked frame estimates', JSON.stringify({color, depth, textureUnits, programs, addedVertexBytes}));
frame.dispose();
ref.dispose();
sum.texture.dispose();
maskBefore.forEach((mask, node) => assert.equal(node.layers.mask, mask));
const lowReceivers = await captureBakedReceivers(low.houseRoot);
const lowAtlas = bakedAtlas(low.houseRoot, input.plan);
const lowKey = storedLayoutKey(lowAtlas, lowReceivers);
assert.equal(lowKey, '2be4c469bc5a4d1738108cff57ee63a7', 'Low layout matches the pre-Baked demo layout');
console.log('Demo layout keys and pages', JSON.stringify({
    baked: bakeKey, low: lowKey, pages: runnerAtlas.room.pages,
    modelPoints: {total: runnerPoints.total, vertexPages: runnerPoints.vertexPages, hash: runnerPoints.hash},
}));
for (const view of [runner, viewer, low]) view.dispose();
"""


if __name__ == '__main__':
    run(SCRIPT)
    sys.path.insert(0, str(ROOT))
    from services.twin_library import kit
    from tools.demo_seed import demo_furniture_glbs, demo_plan

    furniture = {key: b64encode(data).decode('ascii') for key, (_, _, data) in demo_furniture_glbs().items()}
    plan = demo_plan()
    for opening in plan['buildings'][0]['openings']:
        if opening['kind'] == 'window':
            opening.update(grille_rows=2, grille_cols=2)
    code, output = run_node(PRELUDE + MOUNT, {'root': ROOT.as_posix(), 'plan': plan,
                            'kit': {**kit('modern_farmhouse'), 'manifest': {}}, 'furniture': furniture}, timeout=120)
    print(output, end='')
    assert code == 0
