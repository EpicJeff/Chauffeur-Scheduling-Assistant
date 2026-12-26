import {versioned} from '../versioned.js';
import {DEFAULT_CACHE} from './tile_worker.js';

export function createTileStore({
    key, layers, cacheBytes = DEFAULT_CACHE,
    base = globalThis.window?.chfBase ?? '../',
    pageURL = globalThis.location?.href,
    url = layer => base + `api/house/baked/${encodeURIComponent(key)}/${encodeURIComponent(layer)}.png`,
    WorkerClass = globalThis.Worker,
}) {
    const pageOrigin = new URL(pageURL).origin;
    const sources = layers.filter(layer => layer.kind !== 'detail').map(({id, tiles, columns}) => ({id, tiles, columns}));
    function addressFor(id) {
        const address = new URL(url(id), pageURL);
        const authUrl = globalThis.window?.chfAuthUrl;
        return authUrl && address.origin === pageOrigin && /^https?:$/.test(address.protocol)
            ? authUrl(address.href) : address.href;
    }
    const worker = new WorkerClass(versioned('./tile_worker.js', import.meta.url), {type: 'module', name: 'baked-tiles'});
    let nextId = 0, failure = null;
    let latest = {decodedBytes: 0, fetches: 0, decodes: 0, decodeMilliseconds: 0};
    const pending = new Map();

    function end(error) {
        if (failure) return;
        failure = error;
        worker.terminate();
        latest.decodedBytes = 0;
        for (const request of pending.values()) request.finish(error);
    }

    worker.onmessage = ({data}) => {
        if (failure) return;
        if (data.stats) latest = data.stats;
        pending.get(data.id)?.finish(data.error ? new Error(data.error) : null, data);
    };
    worker.onerror = () => end(new Error('The baked tile worker stopped.'));
    worker.onmessageerror = () => end(new Error('The baked tile worker returned unreadable data.'));
    worker.postMessage({
        type: 'init', layers: sources, cacheBytes, decoderURL: versioned('./png_tiles.js', import.meta.url),
    });

    return {
        tiles(requests, {signal} = {}) {
            if (failure) return Promise.reject(failure);
            if (signal?.aborted) return Promise.reject(signal.reason);
            const id = nextId++;
            return new Promise((resolve, reject) => {
                function finish(error, data) {
                    signal?.removeEventListener('abort', abort);
                    pending.delete(id);
                    if (error !== null) reject(error);
                    else resolve({pixels: data.pixels, failed: data.failed});
                }
                function abort() {
                    finish(signal.reason ?? new DOMException('Tile request cancelled.', 'AbortError'));
                    worker.postMessage({type: 'cancel', id});
                }
                pending.set(id, {finish});
                signal?.addEventListener('abort', abort, {once: true});
                try {
                    const addresses = new Map();
                    for (const {layer} of requests) {
                        if (!addresses.has(layer)) addresses.set(layer, addressFor(layer));
                    }
                    worker.postMessage({type: 'tiles', id, requests, addresses});
                }
                catch (error) { finish(error); }
            });
        },
        want(ids) { if (!failure) worker.postMessage({type: 'want', ids: [...ids]}); },
        retry() { if (!failure) worker.postMessage({type: 'retry'}); },
        stats() { return {...latest}; },
        dispose() { end(new Error('The baked tile store was disposed.')); },
    };
}
