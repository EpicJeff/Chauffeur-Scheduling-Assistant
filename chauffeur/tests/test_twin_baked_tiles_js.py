"""Exercise the worker cache and page message transport in Node."""
import subprocess

SCRIPT = r"""
import assert from 'node:assert/strict';
import {createTileWorker} from './static/twin/baked/tile_worker.js';
import {createTileStore} from './static/twin/baked/tile_store.js';

const rgbTile = 64 * 64 * 3, rowBytes = 2048 * 4;
const layers = ['a', 'b', 'network', 'server', 'missing', 'damaged', 'later'].map(id => ({id, tiles: [5, 11]}));
const fetches = new Map(), delays = [];
const fetchedUrls = new Map();
let release, signalled, recovered = false;
const hold = new Promise(resolve => { release = resolve; });
const workerLogic = createTileWorker({
    cacheBytes: rgbTile * 2,
    async fetchLayer(id, signal, url) {
        fetches.set(id, (fetches.get(id) ?? 0) + 1);
        fetchedUrls.set(id, url);
        if (id === 'a') await hold;
        if (id === 'later') {
            signalled = signal;
            await new Promise((_, reject) => signal.addEventListener('abort', () => reject(signal.reason), {once: true}));
        }
        if (!recovered && id === 'network') throw new TypeError('network');
        const status = ({server: 503, missing: 404})[id] ?? 200;
        return {ok: status === 200, status, arrayBuffer: async () => new ArrayBuffer(1)};
    },
    async decode(_, layer) {
        if (layer.id === 'damaged') throw new Error('Bad PNG');
        const bytes = new Uint8Array(rgbTile * 2);
        bytes.fill(layer.id.charCodeAt(0), 0, rgbTile);
        bytes.fill(42, rgbTile);
        return bytes;
    },
    wait: async ms => { delays.push(ms); },
});
class LoopbackWorker {
    onmessage;
    postMessage(message) {
        queueMicrotask(() => workerLogic.handle(message, (data, transfer = []) => {
            const cloned = structuredClone(data, {transfer});
            this.onmessage?.({data: cloned});
        }));
    }
    terminate() { workerLogic.dispose(); }
}
globalThis.window = {chfAuthUrl: url => url + '?test-auth=1'};
const page = createTileStore({
    key: 'sample', layers, cacheBytes: rgbTile * 2, WorkerClass: LoopbackWorker,
    pageURL: 'https://example.invalid/ingress/panel/house/view', base: '../',
    url: id => id === 'b' ? 'blob:https://example.invalid/fixture' : `../api/house/baked/sample/${id}.png`,
});
globalThis.window.chfAuthUrl = url => url + '?test-auth=2';
const a = page.tiles([{layer: 'a', tiles: [11, 5, 11]}]);
const shared = page.tiles([{layer: 'a', tiles: [5]}]);
await new Promise(resolve => setImmediate(resolve));
assert.equal(fetches.get('a'), 1);
assert.equal(fetchedUrls.get('a'), 'https://example.invalid/ingress/panel/api/house/baked/sample/a.png?test-auth=2');
release();
const {pixels, failed} = await a;
assert.deepEqual(failed, []);
assert.equal(pixels.length, rowBytes * 64);
assert.deepEqual([pixels[0], pixels[256], pixels[512], pixels[3]], [42, 97, 42, 255]);
assert.equal(pixels[rowBytes + 512], 42);
assert.equal(pixels[rowBytes + 768], 0);
const wrap = await page.tiles([{layer: 'a', tiles: [...Array(32).fill(5), 11]}]);
assert.equal(wrap.pixels.length, 128 * rowBytes);
assert.equal(wrap.pixels[64 * rowBytes], 42);
assert.equal((await shared).pixels[0], 97);
assert.equal(page.stats().decodedBytes, 2 * rgbTile);
const pair = await page.tiles([{layer: 'a', tiles: [5]}, {layer: 'b', tiles: [11]}]);
assert.equal(pair.pixels[256], 42);
assert.equal(fetchedUrls.get('b'), 'blob:https://example.invalid/fixture');
assert.equal(page.stats().decodedBytes, 2 * rgbTile);
globalThis.window.chfAuthUrl = url => url + '?test-auth=3';
await page.tiles([{layer: 'a', tiles: [5]}]);
assert.equal(fetches.get('a'), 2);
assert.ok(fetchedUrls.get('a').endsWith('?test-auth=3'));

const bad = ['network', 'server', 'missing', 'damaged'];
const requests = bad.map(layer => ({layer, tiles: [5]}));
const failures = await page.tiles(requests);
assert.deepEqual(failures.failed, bad);
assert.ok(failures.pixels.every(value => value === 0));
assert.deepEqual(bad.map(id => fetches.get(id)), [2, 2, 1, 1]);
assert.deepEqual(delays, [1000, 1000]);
await page.tiles(requests);
assert.deepEqual(bad.map(id => fetches.get(id)), [2, 2, 1, 1]);
recovered = true;
page.retry();
assert.equal((await page.tiles(requests)).pixels[0], 110);
assert.equal(fetches.get('network'), 3);
assert.ok(page.stats().decodeMilliseconds >= 0);
assert.ok(page.stats().decodes >= 4);
const cancel = new AbortController();
const aborted = page.tiles([{layer: 'later', tiles: [5]}], {signal: cancel.signal});
cancel.abort();
await assert.rejects(aborted, {name: 'AbortError'});
const pending = page.tiles([{layer: 'later', tiles: [5]}]);
await new Promise(resolve => setImmediate(resolve));
page.dispose();
await assert.rejects(pending, /disposed/i);
assert.ok(signalled.aborted);
await assert.rejects(page.tiles([]), /disposed/i);

async function circle(wanted) {
    const sizes = Array.from({length: 14}, (_, i) => ({id: `layer${i}`, tiles: [0], size: i < 4 ? 50 : 10}));
    const worker = createTileWorker({cacheBytes: 256 * 1024,
        fetchLayer: async () => ({ok: true, arrayBuffer: async () => new ArrayBuffer(0)}),
        decode: async (_, layer) => new Uint8Array(layer.size * 1024)});
    const send = message => new Promise(resolve => worker.handle(message, resolve));
    await worker.handle({type: 'init', layers: sizes});
    if (wanted) await worker.handle({type: 'want', ids: sizes.map(({id}) => id)});
    let result;
    for (let round = 0; round < 5; round++) {
        for (const {id} of sizes) result = await send({type: 'tiles', requests: [{layer: id, tiles: [0]}]});
    }
    worker.dispose();
    return result.stats.decodes;
}
const lruDecodes = await circle(false), wantedDecodes = await circle(true);
assert.equal(lruDecodes, 70);
assert.ok(wantedDecodes < lruDecodes);
console.log(`Five cache rounds: ${lruDecodes} LRU decodes, ${wantedDecodes} wanted-first decodes`);

const timeoutLayers = Array.from({length: 6}, (_, i) => ({id: `wait-${i}`, tiles: [0]}));
const starts = [], timers = new Map();
let time = 0, nextTimer = 0, firstChunk, secondChunk, streamAttempts = 0, cancelledStreams = 0;
// Browser timers throw when called as a method of another object; Node's do not.
const nodeTimers = {setTimeout: globalThis.setTimeout, clearTimeout: globalThis.clearTimeout};
for (const [name, timer] of Object.entries(nodeTimers)) globalThis[name] = function (...args) {
    if (this !== undefined && this !== globalThis) throw new TypeError('Illegal invocation');
    return timer(...args);
};
const browserTimers = createTileWorker({
    fetchLayer: async () => ({ok: true, status: 200, arrayBuffer: async () => new ArrayBuffer(1)}),
    decode: async () => new Uint8Array(rgbTile).fill(9), wait: async () => {},
});
await browserTimers.handle({type: 'init', layers: [{id: 'timed', tiles: [5]}]}, () => {});
await browserTimers.handle({type: 'tiles', id: 1, requests: [{layer: 'timed', tiles: [5]}]}, reply => {
    assert.deepEqual(reply.failed, []);
    assert.equal(reply.pixels[0], 9);
});
browserTimers.dispose();
Object.assign(globalThis, nodeTimers);

const slow = createTileWorker({
    timeoutTimers: {
        set(callback, delay) {
            assert.equal(delay, 15000);
            timers.set(++nextTimer, {callback, due: time + delay});
            return nextTimer;
        },
        clear(id) { timers.delete(id); },
    },
    fetchLayer(id, signal) {
        starts.push([id, time, signal]);
        if (id === 'wait-1' && ++streamAttempts === 1) {
            const body = new ReadableStream({start(stream) {
                firstChunk = () => stream.enqueue(new Uint8Array([1]));
                secondChunk = () => { stream.enqueue(new Uint8Array([2])); stream.close(); };
            }});
            return Promise.resolve({ok: true, body});
        }
        if (id === 'wait-2') {
            const body = new ReadableStream({
                start(stream) { stream.enqueue(new Uint8Array([1])); },
                cancel() { cancelledStreams++; },
            });
            return Promise.resolve({ok: true, body});
        }
        return new Promise(() => {});
    },
    wait: async () => {},
    decode(bytes) {
        assert.deepEqual([...new Uint8Array(bytes)], [1, 2]);
        return new Uint8Array(rgbTile).fill(88);
    },
});
const flush = () => new Promise(resolve => setImmediate(resolve));
async function advance(to) {
    time = to;
    for (const [id, {callback, due}] of timers) {
        if (due <= time) {
            timers.delete(id);
            callback();
        }
    }
    await flush();
}
await slow.handle({type: 'init', layers: timeoutLayers});
const slowResult = new Promise(resolve => slow.handle({type: 'tiles',
    requests: timeoutLayers.map(({id}) => ({layer: id, tiles: [0]}))}, resolve));
await flush();
assert.deepEqual(starts.map(([id]) => id), timeoutLayers.slice(0, 4).map(({id}) => id));
assert.equal(timers.size, 4);
await advance(14000);
firstChunk();
await flush();
await advance(15000);
assert.equal(starts[0][2].aborted, true);
assert.equal(starts[1][2].aborted, false);
assert.equal(cancelledStreams, 1);
await advance(28000);
secondChunk();
await flush();
assert.ok(starts.some(([id, at]) => id === 'wait-4' && at === 28000));
await advance(30000);
await advance(43000);
await advance(45000);
await advance(58000);
await advance(60000);
const result = await slowResult;
assert.deepEqual(result.failed, ['wait-0', 'wait-2', 'wait-3', 'wait-4', 'wait-5']);
assert.equal(result.pixels[256], 88);
assert.equal(cancelledStreams, 2);
assert.equal(timers.size, 0);
await slow.handle({type: 'retry'});
void slow.handle({type: 'tiles', requests: [{layer: 'wait-0', tiles: [0]}]}, () => assert.fail('disposed'));
await flush();
assert.equal(timers.size, 1);
slow.dispose();
assert.equal(timers.size, 0);

const oversized = createTileWorker({
    cacheBytes: rgbTile * 2,
    fetchLayer: async () => ({ok: true, arrayBuffer: async () => new ArrayBuffer(0)}),
    decode: async (_, {id}) => new Uint8Array(rgbTile * (id === 'big' ? 3 : 1)),
});
await oversized.handle({type: 'init', layers: ['big', 'small', 'tiny'].map(id => ({id, tiles: [0]}))});
const get = ids => new Promise(resolve => oversized.handle({type: 'tiles',
    requests: ids.map(layer => ({layer, tiles: [0]}))}, resolve));
assert.equal((await get(['big', 'small', 'tiny'])).stats.decodedBytes, 2 * rgbTile);
assert.equal((await get(['small', 'tiny'])).stats.decodes, 3);
oversized.dispose();

let finishOld;
const afterRetry = createTileWorker({
    fetchLayer: async (_, _signal, url) => url === 'old'
        ? new Promise(resolve => { finishOld = resolve; })
        : {ok: true, arrayBuffer: async () => new ArrayBuffer(0)},
    decode: async () => new Uint8Array(rgbTile).fill(77),
});
await afterRetry.handle({type: 'init', layers: [{id: 'west', tiles: [0]}]});
const readWest = (id, address) => new Promise(resolve => afterRetry.handle({
    type: 'tiles', id, requests: [{layer: 'west', tiles: [0]}], addresses: new Map([['west', address]]),
}, resolve));
const old = readWest(1, 'old');
await flush();
await afterRetry.handle({type: 'retry'});
const fresh = readWest(2, 'fresh');
assert.equal((await fresh).pixels[0], 77);
finishOld({ok: false, status: 401});
assert.deepEqual((await old).failed, ['west']);
const cached = await readWest(3, 'fresh');
assert.equal(cached.pixels[0], 77);
assert.equal(cached.stats.fetches, 2);
afterRetry.dispose();

// Real worker residency policy with overlapping layers and house-sized decoded
// buffers. Fetch and PNG data are fixtures so this runs without the add-on.
const layerIds = Array.from({length:42}, (_, i) => `house-${i}`);
const tileIds = Array.from({length:544}, (_, i) => i);
const decodedLayerBytes = tileIds.length * rgbTile;
const decodedWorkingSet = layerIds.length * decodedLayerBytes;
async function toggleWorkingSet(cacheBytes) {
    const house = createTileWorker({cacheBytes,
        fetchLayer: async () => ({ok:true, arrayBuffer:async () => new ArrayBuffer(0)}),
        decode: async () => new Uint8Array(decodedLayerBytes),
    });
    await house.handle({type:'init', layers:layerIds.map(id => ({id, tiles:tileIds}))});
    async function exactPass(ids) {
        await house.handle({type:'want', ids});
        return new Promise(resolve => house.handle({type:'tiles', requests:ids.map(layer => ({layer, tiles:[0]}))}, resolve));
    }
    const initial = (await exactPass(layerIds)).stats;
    const off = (await exactPass(layerIds.slice(1))).stats;
    const on = (await exactPass(layerIds)).stats;
    house.dispose();
    return {decodedBytes:initial.decodedBytes, offReads:off.fetches-initial.fetches, onReads:on.fetches-off.fetches,
        decodes:on.decodes-initial.decodes};
}
const ordinary = await toggleWorkingSet();
const enough = await toggleWorkingSet(decodedWorkingSet);
assert(ordinary.offReads + ordinary.onReads > 0);
assert.deepEqual(enough, {decodedBytes:decodedWorkingSet, offReads:0, onReads:0, decodes:0});
console.log('42-layer cache fixture', JSON.stringify({decodedWorkingSet, ordinary, enough}));
"""

if __name__ == '__main__':
    subprocess.run(['node', '--input-type=module', '-'], input=SCRIPT, text=True, check=True, timeout=55)
