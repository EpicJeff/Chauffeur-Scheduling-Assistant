"""Exercise the real light-sum scheduler and draw inputs with a CPU renderer."""
import subprocess

SCRIPT = r"""
import assert from 'node:assert/strict';
import {Color, Vector4} from './static/vendor/three-r187/three.module.js';
import {createLightSum, lightSumSupported} from './static/twin/baked/sum.js';
import {tilePlace, unpackLayer} from './static/twin/baked/format.js';

class CpuRenderer {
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
        const i = region.min.y * 64 * 4;
        this.uploads.push([position.x, position.y]);
        this.staging.set(`${position.x},${position.y}`, Array.from(source.image.data.subarray(i, i + 3)));
    }
    render(scene) {
        const {geometry, material} = scene.children[0];
        assert.ok(this.compiled.has(material.name), material.name);
        this.draws.push(material.name);
        const attr = geometry.attributes;
        for (let i = 0; i < geometry.instanceCount; i++) {
            const source = `${attr.sourceSlot.getX(i)},${attr.sourceSlot.getY(i)}`;
            const dest = `${attr.destination.getX(i)},${attr.destination.getY(i)}`;
            if (material.name === 'baked-add') {
                const prior = this.accumulation.get(dest) ?? [0, 0, 0];
                const light = [attr.multiplier.getX(i), attr.multiplier.getY(i), attr.multiplier.getZ(i)];
                this.accumulation.set(dest, this.staging.get(source).map((byte, c) => prior[c] + (byte / 255) ** 2 * light[c]));
            } else {
                const value = this.accumulation.get(source) ?? [0, 0, 0];
                this.output.set(`${this.layer}:${this.level}:${dest}`, value);
            }
        }
    }
}

const shape = {width: 1024, height: 1024, pages: 4};
const all = Array.from({length: 1024}, (_, i) => i);
const lampTiles = [0, 257, 768];
const layer = (id, kind, tiles, scale, value) => ({id, kind, lamp: id, tiles, scale, value, columns: 1});
const layers = [layer('sky', 'sky', all, 1, 64), layer('lamp', 'lamp', lampTiles, 2, 200)];
const manifest = {page: 1024, pages: 3, vertexPages: 1, layers};
const renderer = new CpuRenderer();
const original = () => [renderer.target, renderer.layer, renderer.level, renderer.viewport.toArray(),
    renderer.scissor.toArray(), renderer.currentViewport.toArray(), renderer.currentScissor.toArray(),
    renderer.scissorTest, renderer.currentScissorTest, renderer.autoClear, renderer.color.toArray(),
    renderer.alpha, renderer.info.autoReset];
const state = original();
assert.equal(lightSumSupported(renderer, manifest).ok, true);
renderer.float = false;
assert.equal(lightSumSupported(renderer, manifest).ok, false);
renderer.float = true;
renderer.complete = false;
assert.equal(lightSumSupported(renderer, manifest).ok, false);
renderer.complete = true;
assert.equal(lightSumSupported(renderer, {...manifest, pages: 260}).ok, false);
assert.deepEqual(original(), state);

let held = [], retryCalls = 0, fail = false;
const store = {
    tiles(requests, {signal}) {
        return new Promise(resolve => {
            held.push(() => {
                if (signal.aborted) return;
                const tileBytes = 64 * 64 * 4;
                const pixels = new Uint8Array(requests.reduce((n, request) => n + request.tiles.length, 0) * tileBytes);
                let offset = 0;
                const failed = [];
                for (const {layer: id, tiles} of requests) {
                    const bad = fail && id === 'lamp';
                    if (bad) failed.push(id);
                    for (const _ of tiles) {
                        if (!bad) pixels.fill(layers.find(layer => layer.id === id).value, offset, offset + tileBytes);
                        offset += tileBytes;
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
const sum = createLightSum({renderer, manifest, store, direct, tilesPerStep: 256});
sum.setSky([1, 1, 1]);
sum.setLamp('lamp', [0.5, 0.25, 0.75]);
const tick = async (still = true, release = true) => {
    const n = renderer.uploads.length;
    const active = sum.step({still});
    assert.ok(renderer.uploads.length - n <= 256);
    assert.deepEqual(original(), state);
    if (release) held.splice(0).forEach(send => send());
    await Promise.resolve();
    return active;
};
async function drain() {
    for (let i = 0; i < 100; i++) if (!(await tick())) return;
    assert.fail('Batches did not settle');
}
const savedCounts = [renderer.draws.length, renderer.uploads.length];
await tick(false);
assert.deepEqual([renderer.draws.length, renderer.uploads.length], savedCounts);
let firstFinish = 0;
for (let step = 0; step < 40 && !sum.ready; step++) {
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
assert.ok(readTile(0).every((value, channel) => Math.abs(value - expectedSky - expectedLamp * [0.5, 0.25, 0.75][channel]) < 1 / 255));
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
assert.deepEqual(readTile(0), [expectedSky, expectedSky, expectedSky]);
sum.setLamp('lamp', [1, 1, 1]);
await drain();
assert.ok(readTile(0)[0] > expectedSky);

const partial = sum.stats().restarts;
sum.setLamp('lamp', [0.2, 0.2, 0.2]);
await tick();
const uploads = renderer.uploads.length;
await tick();
assert.ok(renderer.uploads.length > uploads);
sum.setLamp('lamp', [0.8, 0.8, 0.8]);
await drain();
assert.equal(sum.stats().restarts, partial + 1);
assert.ok(Math.abs(readTile(0)[0] - expectedSky - expectedLamp * 0.8) < 1 / 255);

sum.setLamp('lamp', [0.2, 0.2, 0.2]);
await tick(true, false);
assert.equal(held.length, 1);
await tick(true, false);
assert.equal(held.length, 1);
const startRestarts = sum.stats().restarts;
sum.setLamp('lamp', [0.3, 0.3, 0.3]);
await tick(true, false);
sum.setLamp('lamp', [0.4, 0.4, 0.4]);
await tick(true, false);
sum.setLamp('lamp', [0.5, 0.5, 0.5]);
await tick();
assert.equal(sum.stats().restarts - startRestarts, 2);
const sliderStart = sum.stats().batches;
for (let i = 0; i < 12; i++) {
    sum.setLamp('lamp', [0.6 + i / 10, 0.6 + i / 10, 0.6 + i / 10]);
    await tick();
}
assert.ok(sum.stats().batches > sliderStart);
await drain();
assert.ok(Math.abs(readTile(0)[0] - expectedSky - expectedLamp * 1.7) < 1 / 255);

fail = true;
sum.setLamp('lamp', [0.1, 0.1, 0.1]);
await drain();
assert.deepEqual([...sum.problems], ['lamp']);
sum.retry();
await drain();
assert.equal(retryCalls, 1);
assert.deepEqual([...sum.problems], []);
assert.ok(readTile(0)[0] > expectedSky);
sum.setSky([0, 0, 0]);
sum.setLamp('lamp', [0, 0, 0]);
await drain();
assert.deepEqual(readTile(0), [0, 0, 0]);

const texture = sum.texture;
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
"""

if __name__ == '__main__':
    subprocess.run(['node', '--input-type=module', '-'], input=SCRIPT, text=True, check=True, timeout=55)
