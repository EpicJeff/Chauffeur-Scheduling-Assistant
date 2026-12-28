"""Exercise the real light-sum scheduler and draw inputs with a CPU renderer."""
import subprocess

SCRIPT = r"""
import assert from 'node:assert/strict';
import {Color, Vector4} from './static/vendor/three-r187/three.module.js';
import {createLightSum, lightSumSupported, QUICK_PASS_LIMIT} from './static/twin/baked/sum.js';
import {preserveRenderer} from './static/twin/baked/sum_gpu.js';
import {tilePlace, unpackLayer} from './static/twin/baked/format.js';

function packedStep(value, channel) {
    return 2 ** (Math.floor(Math.log2(Math.max(value, 2 ** -14))) - (channel === 2 ? 5 : 6));
}

function packed(value, channel, dither, sample = 0, phase = 0) {
    const top = channel === 2 ? 64512 : 65024;
    const light = Math.max(0, Math.min(top, value));
    const step = packedStep(light, channel);
    const shifted = ((sample + 0.5) / 16 + phase) % 1;
    const threshold = dither ? Math.max(1 / 65536, Math.min(1 - 1 / 65536, shifted)) : 0.5;
    return Math.min(top, Math.floor(light / step + threshold) * step);
}

class CpuRenderer {
    drawnArrayDepths = [];
    domElement = new EventTarget();
    autoClear = true;
    info = {autoReset: true};
    target = {viewport: new Vector4(2, 3, 4, 5), scissor: new Vector4(6, 7, 8, 9), scissorTest: true};
    layer = 4;
    level = 1;
    viewport = new Vector4(1, 2, 3, 4);
    scissor = new Vector4(2, 3, 4, 5);
    currentViewport = new Vector4(7, 8, 9, 10);
    currentScissor = new Vector4(8, 9, 10, 11);
    scissorTest = false;
    currentScissorTest = true;
    state = {
        viewport: value => this.currentViewport.copy(value),
        scissor: value => this.currentScissor.copy(value),
        setScissorTest: value => { this.currentScissorTest = value; },
        buffers: {color: {setMask() {}}},
    };
    color = new Color(0.5, 0.6, 0.7);
    alpha = 0.5;
    uploads = [];
    draws = [];
    compiled = new Set();
    staging = new Map();
    accumulation = new Map();
    output = new Map();
    samples = 1;
    round = value => value;
    gl = {
        MAX_ARRAY_TEXTURE_LAYERS: 1, MAX_TEXTURE_SIZE: 2, SCISSOR_BOX: 3, SCISSOR_TEST: 4,
        FRAMEBUFFER: 5, FRAMEBUFFER_COMPLETE: 6,
        getExtension: () => this.float ? {} : null,
        isContextLost: () => false,
        getParameter: key => key === 1 ? 256 : key === 2 ? 4096 : this.currentScissor.toArray(),
        isEnabled: () => this.currentScissorTest,
        checkFramebufferStatus: () => this.complete ? 6 : 0,
    };
    float = true;
    complete = true;
    getContext() { return this.gl; }
    getRenderTarget() { return this.target; }
    getActiveCubeFace() { return this.layer; }
    getActiveMipmapLevel() { return this.level; }
    setRenderTarget(target, layer = 0, level = 0) {
        if (target?.isWebGLArrayRenderTarget) this.drawnArrayDepths.push(target.depth);
        Object.assign(this, {target, layer, level});
        this.currentViewport.copy(target?.viewport ?? this.viewport);
        this.currentScissor.copy(target?.scissor ?? this.scissor);
        this.currentScissorTest = target?.scissorTest ?? this.scissorTest;
    }
    getViewport(out) { return out.copy(this.viewport); }
    getCurrentViewport(out) { return out.copy(this.currentViewport); }
    getScissor(out) { return out.copy(this.scissor); }
    getScissorTest() { return this.scissorTest; }
    setViewport(value) { this.viewport.copy(value); this.currentViewport.copy(value); }
    setScissor(value) { this.scissor.copy(value); this.currentScissor.copy(value); }
    setScissorTest(value) { this.scissorTest = value; this.currentScissorTest = value; }
    getClearColor(out) { return out.copy(this.color); }
    getClearAlpha() { return this.alpha; }
    setClearColor(color, alpha) { this.color.set(color); this.alpha = alpha; }
    initRenderTarget() {}
    async compileAsync(scene) { this.compiled.add(scene.children[0].material.name); }
    clear() { this.accumulation.clear(); this.draws.push('clear'); }
    copyTextureToTexture(source, _dest, region, position) {
        assert.equal(source.image.width, 2048);
        assert.equal(region.max.x, 2048);
        this.uploads.push([position.x, position.y]);
        for (let y = 0; y < region.max.y - region.min.y; y += 64) {
            for (let x = 0; x < 2048; x += 64) {
                const i = ((region.min.y + y) * 2048 + x) * 4;
                this.staging.set(`${position.x + x},${position.y + y}`, Array.from(source.image.data.subarray(i, i + 3)));
            }
        }
    }
    render(scene) {
        const {geometry, material} = scene.children[0];
        assert.ok(this.compiled.has(material.name), material.name);
        assert.ok(Number.isFinite(geometry.boundingSphere?.radius));
        assert.notEqual(material.uniforms.inputTexture.value, this.target.texture);
        this.draws.push(material.name);
        const attr = geometry.attributes;
        for (let i = 0; i < geometry.instanceCount; i++) {
            const source = `${attr.sourceSlot.getX(i)},${attr.sourceSlot.getY(i)}`;
            const dest = `${attr.destination.getX(i)},${attr.destination.getY(i)}`;
            const phase = material.uniforms.ditherPhase?.value ?? 0;
            for (let sample = 0; sample < this.samples; sample++) {
                const suffix = sample ? `/${sample}` : '';
                const key = dest + suffix;
                if (material.defines.ADD_LIGHT) {
                    const prior = this.accumulation.get(key) ?? [0, 0, 0];
                    const light = [attr.multiplier.getX(i), attr.multiplier.getY(i), attr.multiplier.getZ(i)];
                    const power = attr.encodingPower.getX(i);
                    const bytes = this.staging.get(source);
                    if (power === 0) {
                        assert.equal(material.defines.FILL_LIGHT, 1);
                        const {sideMultiplier: side, downMultiplier: down} = attr;
                        const columns = [light, [side.getX(i), side.getY(i), side.getZ(i)],
                            [down.getX(i), down.getY(i), down.getZ(i)]];
                        this.accumulation.set(key, prior.map((value, c) => this.round(value
                            + bytes.reduce((sum, byte, k) => sum + (byte / 255) ** 2 * columns[k][c], 0))));
                    } else {
                        this.accumulation.set(key, bytes.map((byte, c) =>
                            this.round(prior[c] + (byte / 255) ** power * light[c])));
                    }
                } else if (material.name === 'baked-seed') {
                    const page = material.uniforms.inputLayer.value;
                    this.accumulation.set(key, this.output.get(`${page}:0:${source}${suffix}`));
                } else {
                    const value = this.accumulation.get(source + suffix) ?? [0, 0, 0];
                    this.output.set(`${this.layer}:${this.level}:${key}`, value.map((v, c) =>
                        packed(v, c, material.uniforms.dither.value, sample, phase)));
                }
            }
        }
    }
}

const shape = {width: 1024, height: 1024, pages: 4};
const all = Array.from({length: 1024}, (_, i) => i);
const lampTiles = [0, 257, 768, ...Array.from({length: 62}, (_, i) => i + 2)].sort((a, b) => a - b);
const layer = (id, kind, tiles, scale, value) => ({id, kind, lamp: id, tiles, scale, value, columns: 1});
const layers = [layer('sky', 'sky', all, 1, 64), layer('lamp', 'lamp', lampTiles, 2, 200)];
layers[1].power = 5;
for (let i = 0; i < 10; i++) layers.push(layer(`other-${i}`, 'lamp', all, 1, 35 + i));
const manifest = {page: 1024, pages: 3, vertexPages: 1, layers};
const renderer = new CpuRenderer();
const original = () => [renderer.target, renderer.layer, renderer.level, renderer.viewport.toArray(),
    renderer.scissor.toArray(), renderer.currentViewport.toArray(), renderer.currentScissor.toArray(),
    renderer.scissorTest, renderer.currentScissorTest, renderer.autoClear, renderer.color.toArray(),
    renderer.alpha, renderer.info.autoReset];
const state = original();
assert.equal(lightSumSupported(renderer, manifest).ok, true);
assert.deepEqual(renderer.drawnArrayDepths, [2, 2]);
renderer.float = false;
assert.equal(lightSumSupported(renderer, manifest).ok, false);
renderer.float = true;
renderer.complete = false;
assert.equal(lightSumSupported(renderer, manifest).ok, false);
renderer.complete = true;
assert.equal(lightSumSupported(renderer, {...manifest, pages: 260}).ok, false);
assert.deepEqual(original(), state);

let held = [], retryCalls = 0, fail = false, now = 0;
const requested = [], wanted = [];
const store = {
    want(ids) { wanted.push([...ids]); },
    tiles(requests, {signal}) {
        requested.push(requests.map(({layer}) => layer));
        return new Promise(resolve => {
            held.push(() => {
                if (signal.aborted) return;
                const count = requests.reduce((n, request) => n + request.tiles.length, 0);
                const pixels = new Uint8Array(Math.ceil(count / 32) * 64 * 2048 * 4);
                let slot = 0;
                const failed = [];
                for (const {layer: id, tiles} of requests) {
                    const bad = fail && id === 'lamp';
                    if (bad) failed.push(id);
                    for (const _ of tiles) {
                        const offset = (Math.floor(slot / 32) * 64 * 2048 + slot % 32 * 64) * 4;
                        if (!bad) pixels.fill(layers.find(layer => layer.id === id).value, offset, offset + 4);
                        slot++;
                    }
                }
                resolve({pixels, failed});
            });
        });
    },
    stats: () => ({decodes: 0}),
    retry: () => { retryCalls++; fail = false; },
    dispose() {},
};
const direct = ({target, slots}) => {
    assert.equal(renderer.target, target);
    for (const {tile, page, x, y, slotX, slotY} of slots) {
        assert.deepEqual({page, x, y}, tilePlace(tile, shape));
        if (tile === 1) renderer.accumulation.set(`${slotX},${slotY}`, [0.25, 0.25, 0.25]);
    }
    renderer.setViewport(new Vector4(3, 4, 5, 6));
    renderer.setScissor(new Vector4(5, 6, 7, 8));
    renderer.setScissorTest(true);
};
assert.throws(() => createLightSum({renderer, manifest, store, tilesPerStep: 33}), /32/);
const sum = createLightSum({renderer, manifest, store, direct, tilesPerStep: 32, clock: () => now});
sum.setSky([1, 1, 1]);
sum.setLamp('lamp', [0.5, 0.25, 0.75]);
const tick = async (still = true, release = true) => {
    const n = renderer.uploads.length;
    const active = sum.step({still});
    assert.ok(renderer.uploads.length - n <= 1);
    assert.deepEqual(original(), state);
    if (release) held.splice(0).forEach(send => send());
    await Promise.resolve();
    return active;
};
async function drain() {
    for (let i = 0; i < 1200; i++) {
        now += 1000;
        if (!(await tick())) return;
    }
    assert.fail('Batches did not settle');
}
const savedCounts = [renderer.draws.length, renderer.uploads.length];
await tick(false);
assert.deepEqual([renderer.draws.length, renderer.uploads.length], savedCounts);
let firstFinish = 0;
for (let step = 0; step < 50 && !sum.ready; step++) {
    const count = renderer.output.size;
    await tick();
    if (renderer.output.size !== count) firstFinish = renderer.output.size;
}
assert.equal(sum.ready, true);
assert.equal(firstFinish, 1024 + 768);
assert.equal(sum.stats().batches, 1);
assert.equal(sum.stats().tilesRebuilt, 1024);
assert.equal(renderer.draws.filter(name => name === 'baked-clear' || name === 'clear').length, 1);
const readTile = tile => {
    const {page, x, y} = tilePlace(tile, shape);
    return renderer.output.get(`${page}:0:${x},${y}`);
};
const expectedLamp = unpackLayer({...shape, ...layers[1], pixels: new Uint8Array(lampTiles.length * 64 * 64 * 3).fill(200)})[0];
const expectedSky = (64 / 255) ** 2;
assert.deepEqual(readTile(0), [0.5, 0.25, 0.75].map((gain, channel) =>
    packed(expectedSky + expectedLamp * gain, channel, true)));
assert.deepEqual(readTile(1), [0.25, 0.25, 0.25]);
assert.equal(renderer.output.has('3:1:0,0'), false);
const touches = sum.stats().tilesRebuilt;
sum.touchDirect([1]);
await drain();
assert.equal(sum.stats().tilesRebuilt, touches + 1);

const before = sum.stats().tilesRebuilt;
sum.setLamp('lamp', [0, 0, 0]);
await drain();
assert.equal(sum.stats().tilesRebuilt - before, lampTiles.length);
assert.deepEqual(readTile(0), [0, 1, 2].map(c => packed(expectedSky, c, true)));
sum.setLamp('lamp', [1, 1, 1]);
await drain();
assert.ok(readTile(0)[0] > expectedSky);

for (let i = 0; i < 10; i++) sum.setLamp(`other-${i}`, [0.5, 0.6, 0.7]);
await drain();
function lamp(gain) {
    sum.setLamp('lamp', [gain, gain, gain]);
}
async function exactPicture() {
    const finished = new Map(renderer.output);
    sum.touchDirect();
    await drain();
    assert.deepEqual(renderer.output, finished);
}

requested.length = 0;
const lightBefore = readTile(0)[0];
lamp(0.2);
const start = sum.stats();
await tick(); // Request once, with no network delay after this tick.
const movingCounts = [renderer.draws.length, renderer.uploads.length];
assert.equal(await tick(false), true);
assert.deepEqual([renderer.draws.length, renderer.uploads.length], movingCounts);
for (let i = 0; i < Math.ceil(lampTiles.length / 32) + 1; i++) await tick();
assert.deepEqual(requested, [['lamp']]);
assert.equal(sum.stats().quickTiles - start.quickTiles, lampTiles.length);
assert.equal(sum.stats().steps - start.steps, Math.ceil(lampTiles.length / 32) + 1);
assert.ok(readTile(0)[0] < lightBefore);
assert.equal(sum.settled, false);
assert.equal(await tick(), true);
assert.equal(sum.stats().exactBatches, start.exactBatches);
await drain();
assert.equal(sum.settled, true);
await exactPicture();

let random = 314159;
for (let i = 0; i < 200; i++) {
    random = (Math.imul(random, 1664525) + 1013904223) >>> 0;
    const n = random % 11;
    const gain = (random >>> 16) / 65535;
    if (n === 10) lamp(gain);
    else sum.setLamp(`other-${n}`, [gain, gain, gain]);
    await tick();
}
await drain();
await exactPicture();

lamp(0.25);
await tick();
await tick();
const sliderStart = sum.stats().quickBatches;
lamp(0.5);
await tick();
lamp(0.75);
for (let i = 0; i < 15 && sum.stats().quickBatches < sliderStart + 2; i++) await tick();
assert.equal(sum.stats().quickBatches, sliderStart + 2);
const sliderValue = readTile(0)[0];
await drain();
assert.ok(Math.abs(readTile(0)[0] - sliderValue) < 3 / 128);

const exactStart = sum.stats();
for (let i = 0; i < 3; i++) {
    lamp(0.125 + i * 0.125);
    const goal = sum.stats().quickBatches + 1;
    for (let step = 0; step < 20 && sum.stats().quickBatches < goal; step++) await tick();
    now += 1000;
    await tick(); // Exact is in flight when the next change arrives.
}
for (let i = 0; i < 50 && sum.stats().exactBatches === exactStart.exactBatches; i++) {
    lamp(i % 2 ? 0.6 : 0.8);
    await tick();
}
assert.equal(sum.stats().restarts - exactStart.restarts, 2);
assert.ok(sum.stats().exactBatches > exactStart.exactBatches);
await drain();
await exactPicture();

fail = true;
lamp(0.1);
const failStart = sum.stats();
await tick();
for (let i = 0; i < 4; i++) await tick();
assert.equal(sum.stats().quickBatches, failStart.quickBatches + 1);
assert.deepEqual(sum.problems, ['lamp']);
sum.retry();
await drain();
assert.equal(retryCalls, 1);
assert.deepEqual(sum.problems, []);
await exactPicture();

const texture = sum.texture;
for (const mode of ['quick', 'exact']) {
    if (mode === 'quick') lamp(0.9);
    else sum.touchDirect(lampTiles);
    await tick();
    await tick();
    const lost = new Event('webglcontextlost', {cancelable: true});
    renderer.domElement.dispatchEvent(lost);
    assert.equal(lost.defaultPrevented, true);
    assert.equal(sum.ready, false);
    const lostCounts = [renderer.draws.length, renderer.uploads.length];
    await tick();
    assert.deepEqual([renderer.draws.length, renderer.uploads.length], lostCounts);
    renderer.domElement.dispatchEvent(new Event('webglcontextrestored'));
    await drain();
    assert.equal(sum.ready, true);
    assert.equal(sum.texture, texture);
    await exactPicture();
}
sum.setSky([0, 0, 0]);
lamp(0);
for (let i = 0; i < 10; i++) sum.setLamp(`other-${i}`, [0, 0, 0]);
await drain();
assert.deepEqual(readTile(0), [0, 0, 0]);
assert.deepEqual(wanted.at(-1), []);
sum.dispose();
assert.equal(sum.step({still: true}), false);

const bigRenderer = new CpuRenderer();
const big = createLightSum({renderer: bigRenderer, manifest: {...manifest, pages: 5, vertexPages: 0, layers: []}, store});
for (let i = 0; i < 20 && big.stats().batches === 0; i++) {
    big.step({still: true});
    await Promise.resolve();
}
assert.equal(big.stats().tilesRebuilt, 1024);
assert.equal(big.ready, false);
assert.equal(big.step({still: true}), false);
assert.equal(big.stats().tilesRebuilt, 1280);
assert.equal(big.ready, true);
big.dispose();
const orbit = createLightSum({renderer:new CpuRenderer(), manifest:{...manifest, layers:[]}, store});
for (let i = 0; i < 30 && orbit.stats().batches === 0; i++) {
    orbit.step({still:true, moving:true});
    await Promise.resolve();
}
assert.equal(orbit.stats().tilesRebuilt, 64, 'an orbit commits only two staging rows at a time');
orbit.dispose();

async function measureDrift() {
    const results = {};
    const cases = {
        flicker: [0.2, i => i % 2 ? 0.95 : 1.05],
        random: [0.2, () => {
            seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
            return 0.75 + 0.35 * seed / 2 ** 32;
        }],
        slider: [0.5, i => Math.abs((i % 20) / 10 - 1)],
        fade: [0.5, i => 1 - i / 300],
    };
    let seed = 314159;
    for (const [name, [share, gainAt]] of Object.entries(cases)) {
        const renderer = new CpuRenderer();
        renderer.samples = 16;
        renderer.round = Math.f16round;
        const total = 1.6;
        const sky = total * (1 - share), lamp = total * share;
        const manifest = {page: 64, pages: 1, vertexPages: 1, layers: [
            layer('sky', 'sky', [0, 1], sky, 255), layer('lamp', 'lamp', [0, 1], lamp, 255),
        ]};
        const store = {
            want() {}, dispose() {}, stats() {},
            async tiles() { return {pixels: new Uint8Array(64 * 2048 * 4).fill(255), failed: []}; },
        };
        let now = 0;
        const sum = createLightSum({renderer, manifest, store, clock: () => now});
        sum.setSky([1, 1, 1]);
        const stats = Array.from({length: 2}, () => [0, 0, 0, 0]);
        let quickBatches = 0, exactBatches = 0, lastPassWasQuick = false;
        for (let i = 0; i <= 300; i++) {
            now = i * 200;
            const gain = i ? gainAt(i) : 1;
            sum.setLamp('lamp', [gain, gain, gain]);
            // Let every draw finish while the clock stays at this slider update.
            for (let step = 0; step < 16; step++) {
                if (!sum.step({still: true})) break;
                await Promise.resolve();
            }
            const statsNow = sum.stats();
            if (statsNow.quickBatches !== quickBatches || statsNow.exactBatches !== exactBatches) {
                lastPassWasQuick = statsNow.quickBatches !== quickBatches;
                quickBatches = statsNow.quickBatches;
                exactBatches = statsNow.exactBatches;
            }
            const expected = sky + lamp * gain;
            for (const [page, result] of stats.entries()) {
                for (let channel = 0; channel < 3; channel++) {
                    let total = 0;
                    for (let sample = 0; sample < 16; sample++) {
                        const key = `${page}:0:0,0${sample ? `/${sample}` : ''}`;
                        const actual = renderer.output.get(key)[channel];
                        result[0] = Math.max(result[0], Math.abs(actual - expected) / packedStep(expected, channel));
                        total += actual;
                    }
                    const mean = Math.abs(total / 16 - expected) / expected * 100;
                    result[1] = Math.max(result[1], mean);
                    const phase = lastPassWasQuick ? 2 : 3;
                    result[phase] = Math.max(result[phase], mean);
                }
            }
        }
        results[name] = stats;
        sum.dispose();
    }
    console.log('Drift [worst texel in steps, worst tile mean error %, quick mean %, exact mean %] by surface and vertex:', JSON.stringify(results));
    for (const [surface, vertex] of Object.values(results)) {
        assert.ok(surface[0] <= 6 && vertex[0] <= 6, 'both page types stay within six packed steps');
        assert.ok(surface[1] <= 1, `surface tile mean error ${surface[1]}%`);
        // Nearest B10F alone can exceed 1% across a uniform vertex tile.
        assert.ok(vertex[1] <= 1.3, `vertex tile mean error ${vertex[1]}%`);
    }
}

await measureDrift();

const brokenRenderer = new CpuRenderer();
brokenRenderer.complete = false;
const broken = createLightSum({renderer: brokenRenderer, manifest: {...manifest, layers: []}, store});
broken.step({still: true});
for (const still of [true, false]) assert.throws(() => broken.step({still}), /incomplete/);
brokenRenderer.domElement.dispatchEvent(new Event('webglcontextlost', {cancelable: true}));
assert.throws(() => broken.step({still: true}), /incomplete/);
brokenRenderer.complete = true;
brokenRenderer.domElement.dispatchEvent(new Event('webglcontextrestored'));
for (let i = 0; i < 16 && !broken.ready; i++) {
    broken.step({still: true});
    await Promise.resolve();
}
assert.ok(broken.ready);
broken.dispose();

const lostAtStart = new CpuRenderer();
const losing = createLightSum({renderer: lostAtStart, manifest: {...manifest, layers: []}, store});
lostAtStart.gl.isContextLost = () => true;
losing.step({still: true});
assert.throws(() => losing.step({still: true}), /context was lost/);
lostAtStart.domElement.dispatchEvent(new Event('webglcontextlost', {cancelable: true}));
assert.throws(() => losing.step({still: true}), /context was lost/);
lostAtStart.gl.isContextLost = () => false;
lostAtStart.domElement.dispatchEvent(new Event('webglcontextrestored'));
for (let i = 0; i < 16 && !losing.ready; i++) {
    losing.step({still: true});
    await Promise.resolve();
}
assert.ok(losing.ready);
losing.dispose();

const fillRenderer = new CpuRenderer();
const fillLayers = [
    layer('lamp', 'lamp', [0, 1, 2, 3], 1, 255),
    layer('fill', 'fill', [0, 1], 1, 255),
    layer('fill-env', 'fill-env', [0, 2], 1, 255),
];
const fillStore = {
    want() {}, dispose() {}, stats() {},
    async tiles(requests) {
        const pixels = new Uint8Array(64 * 2048 * 4);
        let slot = 0;
        for (const {layer, tiles} of requests) for (const tile of tiles) {
            const rgb = layer === 'lamp' ? [255, 255, 255] : [0, 0, 0];
            if (layer === 'fill') rgb[tile] = 255;
            if (layer === 'fill-env') rgb[tile] = 255;
            pixels.set(rgb, slot++ * 64 * 4);
        }
        return {pixels, failed: []};
    },
};
const fillRequests = [];
const trackedFillStore = {...fillStore, tiles(requests) {
    fillRequests.push(...requests);
    return fillStore.tiles(requests);
}};
let fillClock = 0;
const fillSum = createLightSum({renderer: fillRenderer, manifest: {page: 128, pages: 1, layers: fillLayers},
    store: trackedFillStore, clock: () => fillClock});
async function settleFill() {
    for (let i = 0; i < 30; i++) {
        const ready = fillSum.step({still: true});
        await Promise.resolve();
        if (!ready) return;
        if (fillSum.ready && i === 15) fillClock += 1000;
    }
    assert.fail('Fill sum did not settle');
}
const hemi = {up: [1, 0, 0], side: [0, 1, 0], down: [0, 0, 1]};
const env = {up: [0, .5, 0], side: [.5, 0, 0], down: [0, 0, 1]};
const palette = {hemi, env};
fillSum.setFill(palette);
fillSum.setLamp('lamp', [.25, .25, .25]);
await settleFill();
const fillPixel = (x, y) => fillRenderer.output.get(`0:0:${x},${y}`);
assert.deepEqual([fillPixel(0, 0), fillPixel(64, 0), fillPixel(0, 64), fillPixel(64, 64)],
    [[1.25, .75, .25], [.25, 1.25, .25], [.25, .25, 1.25], [.25, .25, .25]]);
assert.equal(fillRenderer.draws.filter(name => name === 'baked-add-fill').length, 1);
fillRequests.length = 0;
fillSum.setFill({hemi, env: {...env, down: [0, 1, 0]}});
await settleFill();
const envChanges = fillRequests.filter(request => request.layer === 'fill-env');
assert.ok(envChanges.length > 0);
for (const {tiles} of envChanges) assert.deepEqual(tiles, [0, 2]);
assert.ok(fillRequests.every(({tiles}) => !tiles.includes(1) && !tiles.includes(3)));
assert.deepEqual(fillPixel(0, 64), [.25, 1.25, .25]);
assert.deepEqual(fillPixel(64, 0), [.25, 1.25, .25]);
fillSum.setFill(palette);
await settleFill();
fillSum.setLamp('lamp', [.5, .5, .5]);
await settleFill();
assert.deepEqual(fillPixel(0, 64), [.5, .5, 1.5]);
assert.ok(fillRenderer.draws.includes('baked-add'));
fillSum.setFill(null);
await settleFill();
assert.deepEqual(fillPixel(0, 64), [.5, .5, .5]);
fillSum.setFill(palette);
fillRenderer.domElement.dispatchEvent(new Event('webglcontextlost', {cancelable: true}));
fillRenderer.domElement.dispatchEvent(new Event('webglcontextrestored'));
await settleFill();
assert.deepEqual(fillPixel(0, 64), [.5, .5, 1.5]);
fillSum.dispose();

const oneFill = new CpuRenderer();
const oneSum = createLightSum({renderer: oneFill, manifest: {page: 128, pages: 1,
    layers: [fillLayers[0], {...fillLayers[1], tiles: [2]}]}, store: fillStore});
const advance = async () => {
    for (let i = 0; i < 10; i++) {
        oneSum.step({still: true});
        await Promise.resolve();
    }
};
oneSum.setLamp('lamp', [.5, .5, .5]);
const legacyEnv = {up: [0, 0, 0], side: [0, 0, 0], down: [0, .5, 0]};
oneSum.setFill({hemi, env: legacyEnv});
await advance();
const firstFill = oneSum.stats();
oneSum.setFill({hemi: {...hemi, down: [0, 0, 1.004]}, env: legacyEnv});
await advance();
assert.equal(oneSum.stats().tilesRebuilt, firstFill.tilesRebuilt);
oneSum.setFill({hemi: {...hemi, down: [1, 0, 1]}, env: legacyEnv});
await advance();
assert.equal(oneSum.stats().tilesRebuilt, firstFill.tilesRebuilt + 1);
assert.equal(oneSum.stats().quickTiles, firstFill.quickTiles + 1);
assert.deepEqual(oneFill.output.get('0:0:0,64'), [1.5, 1, 1.5]);
oneSum.dispose();

function twoRooms({missing = [], hold = false, darkFailedLamps = false} = {}) {
    const renderer = new CpuRenderer();
    const layers = [
        layer('sky', 'sky', [0, 1], 1, 255),
        layer('west', 'lamp', [0], 1, 255),
        layer('east', 'lamp', [1], 1, 255),
        layer('fill', 'lamp', [0, 1], 1, 255),
    ];
    let time = 0;
    const failures = new Set(missing);
    const calls = [], pending = [];
    const store = {
        want() {}, dispose() {}, stats() {},
        retry() { failures.clear(); },
        tiles(requests) {
            calls.push(requests.map(({layer}) => layer));
            const pixels = new Uint8Array(64 * 2048 * 4);
            const failed = [];
            let slot = 0;
            for (const {layer, tiles} of requests) {
                if (failures.has(layer)) failed.push(layer);
                for (const _ of tiles) {
                    if (!failures.has(layer)) pixels.fill(255, slot * 256, slot * 256 + 3);
                    slot++;
                }
            }
            const result = {pixels, failed};
            if (hold) return new Promise(resolve => pending.push(() => resolve(result)));
            return Promise.resolve(result);
        },
    };
    const sum = createLightSum({renderer, manifest: {page: 64, pages: 2, layers}, store, clock: () => time, darkFailedLamps});
    const lamp = (id, gain) => sum.setLamp(id, [gain, gain, gain]);
    sum.setSky([0.75, 0.75, 0.75]);
    lamp('east', 0.25);
    lamp('west', 0.25);
    lamp('fill', 0.5);
    const step = async (release = true) => {
        sum.step({still: true});
        if (release) pending.splice(0).forEach(send => send());
        await Promise.resolve();
    };
    return {
        sum, calls, failures, step, lamp,
        async draw(at = time) {
            time = at;
            for (let i = 0; i < 24; i++) await step();
        },
        read: page => renderer.output.get(`${page}:0:0,0`),
    };
}

const rooms = twoRooms();
await rooms.draw();
rooms.lamp('west', 0.3);
await rooms.draw();
const westQuick = rooms.read(0);
for (let i = 1; i <= QUICK_PASS_LIMIT; i++) {
    const before = rooms.sum.stats();
    rooms.lamp('east', i % 2 ? 0.45 : 0.25);
    await rooms.draw(i * 200);
    assert.equal(rooms.sum.stats().quickTiles, before.quickTiles + 1);
    assert.equal(rooms.sum.stats().exactTiles, before.exactTiles);
    assert.equal(rooms.read(0), westQuick);
}
rooms.lamp('east', 0.65);
const capped = rooms.sum.stats();
await rooms.step(); // Begin the cap-forced exact batch before the quiet period.
rooms.lamp('west', 0.35);
await rooms.draw(800);
assert.equal(rooms.sum.stats().restarts, capped.restarts + 1);
assert.equal(rooms.sum.stats().quickTiles, capped.quickTiles + 1);
assert.equal(rooms.sum.stats().exactTiles, capped.exactTiles + 1);
rooms.sum.dispose();

const quiet = twoRooms();
await quiet.draw();
quiet.lamp('west', 0.35);
await quiet.draw();
const beforeQuiet = quiet.read(0);
for (let i = 1; i <= 5; i++) {
    quiet.lamp('east', i % 2 ? 0.45 : 0.25);
    await quiet.draw(i * 200);
    if (i < 5) assert.equal(quiet.read(0), beforeQuiet);
}
assert.notEqual(quiet.read(0), beforeQuiet);
assert.deepEqual(quiet.read(0), [0, 1, 2].map(channel => packed(1.6, channel, true)));
quiet.sum.dispose();

const missingSky = twoRooms({missing: ['sky']});
await missingSky.draw();
assert.deepEqual(missingSky.sum.problems, ['sky']);
missingSky.calls.length = 0;
missingSky.lamp('west', 0.4);
await missingSky.draw();
assert.deepEqual(missingSky.calls, [['west']]);
assert.ok(Math.abs(missingSky.read(0)[0] - 0.9) < 0.02);
missingSky.sum.retry();
await missingSky.draw();
const scratch = twoRooms();
scratch.lamp('west', 0.4);
await scratch.draw();
assert.deepEqual(missingSky.read(0), scratch.read(0));
assert.deepEqual(missingSky.read(1), scratch.read(1));
assert.deepEqual(missingSky.sum.problems, []);

const stale = twoRooms({hold: true});
await stale.draw();
stale.failures.add('west');
stale.lamp('west', 0.4);
await stale.step(false);
stale.sum.retry();
await stale.step(); // The pre-retry response failed.
assert.deepEqual(stale.sum.problems, []);
await stale.draw();
assert.deepEqual(stale.read(0), scratch.read(0));
assert.deepEqual(stale.sum.problems, []);

const quickFailure = twoRooms();
await quickFailure.draw();
quickFailure.failures.add('west');
quickFailure.lamp('west', 0.4);
await quickFailure.draw();
quickFailure.lamp('fill', 0.7);
await quickFailure.draw();
assert.deepEqual(quickFailure.calls.at(-1), ['fill']);
assert.ok(Math.abs(quickFailure.read(0)[0] - 1.7) < 0.04);
quickFailure.sum.retry();
scratch.lamp('fill', 0.7);
scratch.sum.touchDirect();
await scratch.draw();
await quickFailure.draw();
assert.deepEqual(quickFailure.read(0), scratch.read(0));
const dark = twoRooms({darkFailedLamps:true});
await dark.draw();
dark.failures.add('west');
dark.lamp('west', 0.4);
await dark.draw();
assert.ok(Math.abs(dark.read(0)[0] - 1.25) < 0.04, 'remove earlier output when a lamp layer fails');
assert.ok(Math.abs(dark.read(1)[0] - 1.5) < 0.04, 'leave the other room lit');
assert.equal(dark.sum.layerRecovered('west'), false);
dark.sum.retry();
assert.equal(dark.sum.layerRecovered('west'), false, 'retry does not yet have the layer');
for (let i = 0; i < 5 && !dark.sum.layerRecovered('west'); i++) await dark.step();
assert.equal(dark.sum.layerRecovered('west'), true, 'the successful read clears its own failure');
assert.equal(dark.sum.settled, false, 'other sum work can still be queued');
await dark.draw();
assert.ok(Math.abs(dark.read(0)[0] - 1.65) < 0.04);
for (const {sum} of [missingSky, stale, quickFailure, scratch, dark]) sum.dispose();

// preserveRenderer with queryScissor: false derives active scissor from Three state with zero GL queries.
{
    const noQueryRenderer = new CpuRenderer();
    let getParamCalls = 0, isEnabledCalls = 0;
    noQueryRenderer.pixelRatio = 2;
    noQueryRenderer.getPixelRatio = () => noQueryRenderer.pixelRatio;
    noQueryRenderer.gl.getParameter = () => { getParamCalls++; return [0, 0, 0, 0]; };
    noQueryRenderer.gl.isEnabled = () => { isEnabledCalls++; return false; };

    // Case 1: active render target -> uses target.scissor & target.scissorTest
    noQueryRenderer.target = {viewport: new Vector4(2, 3, 4, 5), scissor: new Vector4(6, 7, 8, 9), scissorTest: true};
    const p = preserveRenderer(noQueryRenderer, {queryScissor: false});
    p(() => {
        noQueryRenderer.setRenderTarget(null);
        noQueryRenderer.setScissor(new Vector4(10, 11, 12, 13));
        noQueryRenderer.setScissorTest(false);
    });
    assert.equal(getParamCalls, 0, 'preserveRenderer({queryScissor:false}) must not call gl.getParameter with target');
    assert.equal(isEnabledCalls, 0, 'preserveRenderer({queryScissor:false}) must not call gl.isEnabled with target');
    assert.deepEqual(noQueryRenderer.currentScissor.toArray(), [6, 7, 8, 9]);
    assert.equal(noQueryRenderer.currentScissorTest, true);

    // Case 2: null render target -> derives from getScissor() * pixelRatio rounded and getScissorTest()
    noQueryRenderer.target = null;
    noQueryRenderer.scissor.set(1.2, 2.4, 30.6, 40.3);
    noQueryRenderer.scissorTest = true;
    p(() => {
        noQueryRenderer.setScissor(new Vector4(0, 0, 1, 1));
        noQueryRenderer.setScissorTest(false);
    });
    assert.equal(getParamCalls, 0, 'preserveRenderer({queryScissor:false}) must not call gl.getParameter without target');
    assert.equal(isEnabledCalls, 0, 'preserveRenderer({queryScissor:false}) must not call gl.isEnabled without target');
    assert.deepEqual(noQueryRenderer.currentScissor.toArray(), [Math.round(1.2 * 2), Math.round(2.4 * 2), Math.round(30.6 * 2), Math.round(40.3 * 2)]);
    assert.equal(noQueryRenderer.currentScissorTest, true);
}

"""

if __name__ == '__main__':
    subprocess.run(['node', '--input-type=module', '-'], input=SCRIPT, text=True, check=True, timeout=55)
