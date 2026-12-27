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
let hidden = true, complete = false, allowBaked = true, lampRGB, outstanding = 0, clock = 0, manifestKey = 'key';
Object.defineProperty(globalThis, 'performance', {value: {now: () => clock}, configurable: true});
const visibility = new EventTarget();
const retryTimers = new Map(), actualSet = globalThis.setTimeout, actualClear = globalThis.clearTimeout;
globalThis.setTimeout = (fn, delay, ...args) => {
    if (delay < 5000) return actualSet(fn, delay, ...args);
    const id = Symbol();
    retryTimers.set(id, {delay, run() { retryTimers.delete(id); fn(...args); }});
    return id;
};
globalThis.clearTimeout = id => {
    if (typeof id === 'symbol') retryTimers.delete(id);
    else actualClear(id);
};
const own = (name, fields) => {
    outstanding++;
    fields.dispose = () => { outstanding--; calls.push('dispose ' + name); };
    return fields;
};
const layers = [{id:'tv', kind: 'lamp', lamp: 'media_player.tv'}, {id:'removed', kind: 'lamp', lamp: 'light.removed'},
    {id:'sky', kind:'sky'}];
const loader = createBakedViewer({
    renderer: {domElement: events}, scene: {}, camera: () => null, events, visibility,
    status: text => messages.push(text), wake() {}, showBaked: () => allowBaked,
    onPresentation: shown => calls.push(shown ? 'suspend Low lightmaps' : 'restore Low lightmaps'),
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
            json: async () => ({key: manifestKey, layout: 'layout', points: {raw: 1}, layers}),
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
        createLightSum({store}) {
            const sum = own('sum', {
                get settled() { return complete; }, get problems() { return faults.tile ? [faults.tile] : []; },
                retry() { calls.push('retry lamp'); if (!faults.offline) delete faults.tile; },
                step({moving}) { calls.push(moving ? 'moving sum' : 'sum'); return !complete; },
                setLamp(id, rgb) { (lampRGB ??= new Map()).set(id, rgb); },
            });
            const dispose = sum.dispose;
            sum.dispose = () => { dispose(); store.dispose(); };
            return sum;
        },
        createBakedGlow: () => own('glow', {setLamps() {}, update() {}}),
        createReflections: () => own('reflections', {apply() {}, step() { calls.push('reflection'); return false; }}),
        createBakedFrame: () => own('frame', {
            async apply() { calls.push('frame'); }, hasState() { return true; },
            setPresented(value) { calls.push(value ? 'Baked' : 'Low'); },
            setLight(look) { calls.push(look.clock ?? 'sky'); }, beforeRender() {},
        }),
        daylightLook: ({clock}) => ({clock, apply() { calls.push('light'); }}),
        sourceKey: () => 'current',
    },
});
loader.light({look: {}});
const lamp = (key, rgb, intensity) => ({key, rgb, intensity, marker: {device_id: key}, position: [0, 1, 0]});
loader.lamps([lamp('media_player.tv', [128, 64, 255], .5), lamp('light.new', [255, 255, 255], 1)], () => true);
await loader.rebuild({root, plan: {}});
assert(messages.some(text => text?.includes('Loading baked lighting')));
assert(calls.indexOf('api/house/baked') < calls.indexOf('layout'));
assert(calls.indexOf('api/house/baked') < calls.indexOf('points'));
assert(calls.indexOf('frame') < calls.indexOf('light'));
assert(hidden);
assert.deepEqual(lampRGB.get('light.removed'), [0, 0, 0]);
assert(Math.abs(lampRGB.get('media_player.tv')[0] - .10793) < .0001);
loader.step({still: false});
assert(calls.includes('moving sum'), 'the first sum runs during an idle orbit');
assert(!calls.includes('Baked'));
loader.step({still: true});
assert(!calls.includes('Baked'));
complete = true;
clock += 130000;
loader.step({still: false});
assert(calls.includes('Baked'));
assert.deepEqual(calls.slice(-2), ['Baked', 'suspend Low lightmaps']);
assert(messages.some(text => text?.includes('light.new')));
const sums = calls.filter(call => call === 'sum').length;
loader.step({still: true});
assert.equal(calls.filter(call => call === 'sum').length, sums);
allowBaked = false;
loader.beforeRender();
assert.deepEqual(calls.slice(-2), ['Low', 'restore Low lightmaps']);
allowBaked = true;
loader.beforeRender();
assert.deepEqual(calls.slice(-2), ['Baked', 'suspend Low lightmaps']);

// Same root, new complete revision. Keep the old picture through preparation.
manifestKey = 'replacement';
complete = false;
await loader.rebuild({root, plan: {}, key: manifestKey});
assert(calls.includes('api/house/baked/replacement'));
assert.equal(loader.status().key, 'key');
assert.equal(loader.displayed, true);
loader.step({still:false});
assert.equal(loader.status().key, 'key');
complete = true;
loader.step({still:false});
assert.equal(loader.status().key, 'replacement');
assert.equal(outstanding, 6);

// Thirty frames a second through ten minutes of an idle orbit.
const reflects = calls.filter(call => call === 'reflection').length;
for (let i = 0; i < 18000; i++) {
    clock += 1000 / 30;
    if (i % 1800 === 0) loader.light({look:{}, clock:`minute-${i / 1800}`});
    if (i === 9000) loader.lamps([], () => false);
    loader.step({still:false});
}
assert(calls.includes('minute-9'));
assert.deepEqual(lampRGB.get('media_player.tv'), [0, 0, 0]);
assert.equal(calls.filter(call => call === 'reflection').length, reflects);

faults.tile = 'tv';
faults.offline = true;
loader.step({still:false});
assert.equal(loader.status().state, 'partial');
assert(messages.at(-1).includes('could not be loaded for media_player.tv'));
assert.equal(loader.displayed, true);
const retryRows = () => [...retryTimers.values()].filter(row => row.delay < 120000);
assert.equal(retryRows()[0].delay, 5000);
retryRows()[0].run();
loader.step({still:false});
assert.equal(retryRows()[0].delay, 10000);
delete faults.offline;
visibility.hidden = false;
visibility.dispatchEvent(new Event('visibilitychange'));
loader.step({still:false});
assert.equal(loader.status().state, 'ready');
assert(calls.includes('retry lamp'));
assert.equal(retryRows().length, 0);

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
loader.step({still:true});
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
faults.tile = 'sky';
loader.step({still: true});
assert.equal(outstanding, 0);
assert.equal(messages.at(-1), bakedStatus.failed);
delete faults.tile;
faults.wait = true;
const pending = loader.rebuild({root, plan: {}});
loader.dispose();
await pending;
assert.equal(outstanding, 0);
assert.equal(retryTimers.size, 0);
globalThis.setTimeout = actualSet;
globalThis.clearTimeout = actualClear;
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
window.twinManifest = {};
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
location.search = '?tier=baked';
const runner = await mount({tier: 'low', bakedSource: true, bake: {mount() {}}});
assert(!importedBaked());
let finishStatus;
const statusReady = new Promise(resolve => { finishStatus = resolve; });
const viewer = await mount({viewer: true, bakedStatus: text => {
    if (text.startsWith('There is no')) finishStatus(text);
}, bake: {mount(view) { view.bake = {stop() {}, fresh: () => [], light() {}}; }}});
assert.equal(viewer.tier, 'baked');
assert.equal(viewer.renderTier, 'low');
assert.equal(await statusReady, 'There is no baked lighting for this house yet.');
assert(viewer.bake, 'Low lighting mounts underneath Baked');
assert.equal(viewer.bakedViewer.status().state, 'low', 'mountTwin provides the live getter');
assert.equal(viewer.lightingStatus().step, 'empty');
assert(importedBaked());
assert(fetchPaths.includes('/test-ingress/api/house/baked'));
location.search = '?test=1&tier=low';
const low = await mount({viewer:true, bake:false});
const {bakedAtlas, captureBakedReceivers, loadBakedAtlas, saveBakedAtlas, storedLayoutKey} =
    await import(file('static/twin/baked/layout.js'));
const {sourceKey} = await import(file('static/twin/baked/source_key.js'));
const {bakedHouseSource} = await import(file('static/twin/baked/bake_job.js'));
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

const source = await bakedHouseSource(runner, input.plan, runner.site);
assert.equal(source, await viewer.bakedSourceKey());
assert.throws(() => sourceKey(input.plan, viewer.site));
const named = structuredClone(input.plan);
named.buildings[0].rooms[0].name = 'Office';
assert.equal(source, await bakedHouseSource(runner, named, runner.site));
const changed = structuredClone(input.plan);
changed.buildings[0].rooms[0].floor_material = {id:'test-floor'};
assert.notEqual(source, await bakedHouseSource(runner, changed, runner.site));
const first = await bakedHouseSource(runner, changed, runner.site);
runner.materialManifest['test-floor'] = {revision: 1};
assert.notEqual(first, await bakedHouseSource(runner, changed, runner.site));
const updated = await bakedHouseSource(runner, changed, runner.site);
runner.materialManifest.unrelated = {revision: 99};
assert.equal(updated, await bakedHouseSource(runner, changed, runner.site));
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
    signal: controller.signal, api: async () => new Response(layoutBytes), withPieces, isolated: true,
});
assert.deepEqual(loadedLayout.missing, []);
assert.equal(loadedLayout.source, source);
const receiver = [...viewReceivers.values()][0][0].mesh;
assert(loadedLayout.receivers.get(receiver).attributes.lmLightPage);
assert.equal(receiver.geometry.attributes.lmLightPage, undefined, 'Baked never overwrites Low chart coordinates');
await assert.rejects(loadBakedAtlas(hidden, '0'.repeat(32), {
    signal: controller.signal, api: async () => new Response(null, {status:404}), strict:true, isolated:true,
}), /HTTP 404/, 'a missing storage file must be retried by the viewer');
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

// Run the production mode selection against the same layer identities the bake
// exports. GPU work is the only stand-in in this lighting path.
const {mountModes} = await import(file('static/twin/live/modes.js'));
const {bakeLights} = await import(file('static/twin/bake/runtime.js'));
const {createBakedViewer} = await import(file('static/twin/baked/viewer.js'));
const room = input.plan.buildings[0].rooms[0], house = input.plan.buildings[0];
const controlsHost = document.createElement('div');
controlsHost.id = 'twin-controls';
document.body.append(controlsHost);
const markers = Array.from({length: 7}, (_, i) => ({
    device_id: `d${i}`, entity_id: `light.d${i}`, kind:'light', placed:true,
    building:house.id, room:room.id, level:room.level, at:[3 + i, 4, 7],
}));
markers[0].accessories = [{kind:'light', entity_id:'light.trim'}];
const liveLayout = {markers, rooms:[{building:house.id, room:room.id, level:room.level}]};
viewer.plan.site.fire_pit = [
    {id:'pit-1', at:[12, 4], radius:2, entity:'switch.fire'},
    {id:'pit-2', at:[16, 4], radius:2, entity:'switch.fire'},
];
const states = Object.fromEntries([...markers.map(marker => [marker.entity_id,{state:'on',attributes:{}}]),
    ['light.trim',{state:'on',attributes:{}}], ['switch.fire',{state:'on',attributes:{}}]]);
const lights = bakeLights(liveLayout, viewer.houseRoot, viewer.plan);
const shared = lights.find(lamp => lamp.members?.includes('d0'));
assert.deepEqual(shared.members, ['d0', 'd0|light.trim']);
assert.equal(lights.find(lamp => lamp.device === 'switch.fire').emitters.length, 2);
const sumRGB = new Map(), visibleLow = [];
let requests = 0, stable = false;
const actual = createBakedViewer({
    renderer: viewer.renderer3, scene: viewer.scene, camera: () => viewer.camera, status() {}, wake() {},
    onPresentation: shown => visibleLow.push(!shown),
    api: async () => Response.json({key:'mode-check', layout:'layout',
        layers:lights.map((lamp,i) => ({id:`lamp-${i}`, lamp:lamp.device, kind:'lamp'}))}),
    modules: {
        validateBaked: manifest => manifest, lightSumSupported: () => true,
        loadBakedAtlas: async () => ({source, matchedVertices:1, missing:[]}), releaseBakedAtlas() {},
        sourceKey: () => source, createTileStore: () => ({dispose() {}}),
        createLightSum: () => ({get settled() { return stable; }, problems:[], step() { return !stable; },
            setLamp: (id, rgb) => sumRGB.set(id, rgb), dispose() {}}),
        createDaylight: () => ({ready:true, settled:true, dispose() {}}),
        createBakedGlow: () => ({setLamps() {}, update() {}, dispose() {}}),
        createReflections: () => ({apply() {}, request() { requests++; }, step() { return false; }, dispose() {}}),
        createBakedFrame: () => ({apply:async () => {}, setLight() {}, hasState:() => true,
            beforeRender() {}, setPresented() {}, dispose() {}}),
        daylightLook: () => ({apply() {}}),
    },
});
Object.defineProperty(viewer, 'bakedViewer', {configurable:true, value:actual});
const live = {layout: () => liveLayout, peek: () => states, stale: () => false, looks: () => ({}),
    subscribe: () => () => {}};
const mode = mountModes(viewer, live);
mode.setMode('lights');
actual.light({look:{}});
await actual.rebuild({plan:viewer.plan, root:viewer.houseRoot});
let wash;
viewer.scene.traverse(node => { if (node.userData.lightWash) wash = node; });
assert(wash.parent.visible && wash.material.opacity > 0, 'Low still washes overflow lamps while loading');
assert.equal(sumRGB.get(shared.device)[0], 2);
assert.equal(sumRGB.get('switch.fire')[0], 1, 'multi-source fire uses the normalized level');
stable = true;
actual.step({still:false});
mode.draw();
assert.equal(wash.material.opacity, 0, 'Baked lamp membership clears the wash on presentation');
assert.deepEqual(visibleLow, [false]);
const beforeFlicker = requests;
for (let i = 0; i < 60; i++) mode.draw();
assert.equal(requests, beforeFlicker, 'fire flicker does not invalidate reflection captures');
mode.setModes([]);
actual.evening([{ids:['d0'], rgb:[255,201,138], intensity:.25}]);
assert.equal(actual.displayed, true);
assert.equal(sumRGB.get(shared.device)[0], .25, 'the synthetic evening light reaches the shared layer');
assert.deepEqual(sumRGB.get('d1'), [0,0,0]);
actual.evening([{ids:['no-layer'], rgb:[255,201,138], intensity:.25}]);
assert.equal(actual.displayed, true, 'sky and fill keep drawing without a lamp layer');
assert.deepEqual(sumRGB.get(shared.device), [0,0,0]);
mode.stop();
actual.dispose();
delete viewer.bakedViewer;
for (const view of [runner, viewer, low]) view.dispose();

// The public page keeps its initial status visible while Low mounts.
const bootHost = document.getElementById('twin-canvas');
const bootStatus = document.getElementById('twin-status');
bootStatus.hidden = false;
bootStatus.textContent = 'Loading the house preview';
let observedStatus;
const append = bootHost.appendChild.bind(bootHost);
bootHost.appendChild = node => {
    observedStatus ??= Boolean(bootStatus.hidden);
    return append(node);
};
location.search = '?tier=low';
const priorFetch = globalThis.fetch;
const priorInterval = globalThis.setInterval, intervals = [];
globalThis.setInterval = (...args) => {
    const interval = priorInterval(...args);
    intervals.push(interval);
    return interval;
};
globalThis.fetch = async address => {
    const path = String(address);
    if (path.endsWith('/api/house/twin')) return Response.json({plan:input.plan, kit_id:'demo',
        revision:{round:1, kit_id:'demo'}});
    if (path.endsWith('/kit/demo')) return Response.json(input.kit);
    if (path.endsWith('/revision')) return Response.json({round:1, kit_id:'demo'});
    return priorFetch(address);
};
try {
    await import(file('static/twin/twin_view.js') + '?check-loading-order');
    for (let i = 0; i < 200 && !bootStatus.hidden; i++) await new Promise(resolve => setTimeout(resolve, 10));
    assert.equal(observedStatus, false);
    assert.equal(bootStatus.hidden, true);
} finally {
    window.dispatchEvent(new Event('pagehide'));
    window.__twin?.dispose();
    for (const interval of intervals) clearInterval(interval);
    globalThis.setInterval = priorInterval;
    globalThis.fetch = priorFetch;
}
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
                            'kit': kit('modern_farmhouse'), 'furniture': furniture}, timeout=120)
    print(output, end='')
    assert code == 0
