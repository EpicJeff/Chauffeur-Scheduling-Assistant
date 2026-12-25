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
delete globalThis.window;
const a = page.tiles([{layer: 'a', tiles: [11, 5, 11]}]);
const shared = page.tiles([{layer: 'a', tiles: [5]}]);
await new Promise(resolve => setImmediate(resolve));
assert.equal(fetches.get('a'), 1);
assert.equal(fetchedUrls.get('a'), 'https://example.invalid/ingress/panel/api/house/baked/sample/a.png?test-auth=1');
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
await page.tiles([{layer: 'a', tiles: [5]}]);
assert.equal(fetches.get('a'), 2);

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
"""

if __name__ == '__main__':
    subprocess.run(['node', '--input-type=module', '-'], input=SCRIPT, text=True, check=True, timeout=55)
