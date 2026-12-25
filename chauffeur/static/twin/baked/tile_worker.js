import {TILE} from './format.js';

const PIXELS_PER_TILE = TILE * TILE;
export const DEFAULT_CACHE = 256 * 1024 * 1024;
export const STAGE_WIDTH = 2048;
export const STAGE_TILES_ACROSS = STAGE_WIDTH / TILE;

export function stagingHeight(count) { return Math.ceil(count / STAGE_TILES_ACROSS) * TILE; }

function waitForRetry(ms, signal) {
    return new Promise((resolve, reject) => {
        signal.throwIfAborted();
        const timer = setTimeout(() => {
            signal.removeEventListener('abort', abort);
            resolve();
        }, ms);
        function abort() {
            clearTimeout(timer);
            reject(signal.reason);
        }
        signal.addEventListener('abort', abort, {once: true});
    });
}

function findTile(tiles, tile) {
    let low = 0, high = tiles.length;
    while (low < high) {
        const middle = (low + high) >>> 1;
        if (tiles[middle] < tile) low = middle + 1;
        else high = middle;
    }
    return tiles[low] === tile ? low : -1;
}

export const defaultTileStats = () => ({decodedBytes: 0, fetches: 0, decodes: 0, decodeMilliseconds: 0});

export function createTileWorker({
    cacheBytes = DEFAULT_CACHE,
    fetchLayer = (_id, signal, url) => fetch(url, {signal, credentials: 'same-origin'}),
    decode, wait = waitForRetry,
} = {}) {
    const controller = new AbortController();
    const signal = controller.signal;
    const cache = new Map();
    let wanted = new Set();
    const failures = new Set();
    const cancelled = new Map();
    const stats = defaultTileStats();
    let layers, decoder, failureEpoch = 0;
    let limit = cacheBytes;

    function evict() {
        if (stats.decodedBytes <= limit) return;
        const candidates = [];
        for (const [id, entry] of cache) {
            if (entry.pins || !entry.rgb) continue;
            if (wanted.has(id)) candidates.push(id);
            else {
                drop(id);
                if (stats.decodedBytes <= limit) return;
            }
        }
        // Keep the oldest wanted layers: a circular read will need those first.
        while (stats.decodedBytes > limit && candidates.length) drop(candidates.pop());
    }

    function drop(id) {
        stats.decodedBytes -= cache.get(id).rgb.byteLength;
        cache.delete(id);
    }

    async function fetchBytes(layer) {
        for (let attempt = 0; attempt < 2; attempt++) {
            try {
                signal.throwIfAborted();
                stats.fetches++;
                const response = await fetchLayer(layer.id, signal, layer.url);
                if (response.ok) return await response.arrayBuffer();
                if (response.status < 500) return null;
            } catch {
                signal.throwIfAborted();
            }
            if (attempt === 0) await wait(1000, signal);
        }
        return null;
    }

    async function load(layer, entry, epoch) {
        try {
            const bytes = await fetchBytes(layer);
            if (bytes === null) return null;
            const {decodeTiles} = await decoder;
            signal.throwIfAborted();
            const start = performance.now();
            stats.decodes++;
            try {
                const rgb = await decodeTiles(bytes, layer);
                signal.throwIfAborted();
                entry.rgb = rgb;
                stats.decodedBytes += rgb.byteLength;
                evict();
                return rgb;
            } finally {
                stats.decodeMilliseconds += performance.now() - start;
            }
        } catch {
            return null;
        } finally {
            if (!entry.rgb) {
                cache.delete(layer.id);
                if (!signal.aborted && epoch === failureEpoch) failures.add(layer.id);
            }
        }
    }

    function acquire(id) {
        const layer = layers.get(id);
        if (!layer || failures.has(id)) return null;
        let entry = cache.get(id);
        if (entry) {
            entry.pins++;
            cache.delete(id);
        } else {
            entry = {pins: 1, rgb: null, promise: null};
            entry.promise = layer.tiles.length ? load(layer, entry, failureEpoch) : Promise.resolve(new Uint8Array(0));
        }
        cache.set(id, entry);
        return entry;
    }

    async function getTiles(requests, requestSignal) {
        const entries = new Map();
        let stop;
        try {
            for (const {layer} of requests) {
                if (!entries.has(layer)) entries.set(layer, acquire(layer));
            }
            const cancelled = new Promise(resolve => {
                stop = resolve;
                requestSignal.addEventListener('abort', stop, {once: true});
            });
            await Promise.race([
                Promise.all(Array.from(entries.values(), entry => entry?.promise)),
                cancelled,
            ]);
            if (requestSignal.aborted || signal.aborted) return null;
            const count = requests.reduce((total, request) => total + request.tiles.length, 0);
            const pixels = new Uint8Array(stagingHeight(count) * STAGE_WIDTH * 4);
            const failed = new Set();
            let slot = 0;
            for (const {layer, tiles} of requests) {
                const rgb = await entries.get(layer)?.promise;
                if (!rgb) {
                    failed.add(layer);
                    slot += tiles.length;
                    continue;
                }
                for (const tile of tiles) {
                    const index = findTile(layers.get(layer).tiles, tile);
                    let from = index * PIXELS_PER_TILE * 3;
                    const x = slot % STAGE_TILES_ACROSS * TILE;
                    const y = Math.floor(slot / STAGE_TILES_ACROSS) * TILE;
                    slot++;
                    for (let row = 0; row < TILE; row++) {
                        let offset = ((y + row) * STAGE_WIDTH + x) * 4;
                        const end = offset + TILE * 4;
                        for (; offset < end; offset += 4) {
                            if (index >= 0) {
                                pixels[offset] = rgb[from++];
                                pixels[offset + 1] = rgb[from++];
                                pixels[offset + 2] = rgb[from++];
                            }
                            pixels[offset + 3] = 255;
                        }
                    }
                }
            }
            return {pixels, failed: [...failed]};
        } finally {
            requestSignal.removeEventListener('abort', stop);
            for (const entry of entries.values()) if (entry) entry.pins--;
            evict();
        }
    }

    async function handle(message, send) {
        if (signal.aborted) return;
        const {type, id} = message;
        if (type === 'init') {
            layers = new Map(message.layers.map(layer => [layer.id, layer]));
            limit = message.cacheBytes ?? cacheBytes;
            decoder = decode ? Promise.resolve({decodeTiles: decode})
                : import(message.decoderURL ?? './png_tiles.js');
            // An initialization error becomes a failed layer when it is requested.
            decoder.catch(() => {});
        } else if (type === 'want') {
            wanted = new Set(message.ids);
            evict();
        } else if (type === 'retry') {
            failureEpoch++;
            failures.clear();
        } else if (type === 'cancel') {
            cancelled.get(id)?.abort();
        } else if (type === 'tiles') {
            const cancel = new AbortController();
            cancelled.set(id, cancel);
            try {
                const result = await getTiles(message.requests, cancel.signal);
                if (result) send({id, ...result, stats: {...stats}}, [result.pixels.buffer]);
            } catch (error) {
                if (!cancel.signal.aborted && !signal.aborted) send({id, error: error.message, stats: {...stats}});
            } finally {
                cancelled.delete(id);
            }
        }
    }

    return {
        handle,
        dispose() {
            controller.abort();
            for (const cancel of cancelled.values()) cancel.abort();
            cache.clear();
            failures.clear();
            stats.decodedBytes = 0;
        },
    };
}

if (typeof WorkerGlobalScope !== 'undefined' && globalThis instanceof WorkerGlobalScope) {
    const worker = createTileWorker();
    globalThis.onmessage = event => worker.handle(event.data, (message, transfer) => postMessage(message, transfer));
}
