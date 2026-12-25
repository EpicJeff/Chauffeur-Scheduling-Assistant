import {TILE, tilePlace} from './format.js';
import {mix, multiplierChanged, tileLayers} from './light_mix.js';
import {BATCH_TILES, createSumGpu, lightSumLimits} from './sum_gpu.js';

export {lightSumSupported} from './sum_gpu.js';

const WIDE = Math.sqrt(BATCH_TILES);
const channels = rgb => Array.from(rgb, value => Number.isFinite(value) ? Math.max(0, value) : 0);

export function createLightSum({renderer, manifest, store, direct = null, tilesPerStep = 256, onChange}) {
    if (!Number.isSafeInteger(tilesPerStep) || tilesPerStep < 1 || tilesPerStep > BATCH_TILES) {
        throw new Error(`tilesPerStep must be between 1 and ${BATCH_TILES}.`);
    }
    const limits = lightSumLimits(renderer, manifest);
    if (!limits.ok) throw new Error(limits.reason);
    const gpu = createSumGpu(renderer, manifest);
    const index = tileLayers(manifest);
    const shape = {width: manifest.page, height: manifest.page};
    const layers = manifest.layers.filter(layer => layer.kind !== 'detail');
    const layerById = new Map(layers.map(layer => [layer.id, layer]));
    const live = {lamps: new Map(), sky: null, sun: null};
    const multipliers = new Map();
    const dirty = new Set();
    const invalidated = new Set();
    const failed = new Set();
    const built = new Uint8Array(index.length);
    const counts = {tilesRebuilt: 0, steps: 0, batches: 0, restarts: 0};
    let remaining = index.length;
    let batch = null, updated = false, disposed = false, lost = false, compilation = null;

    function notify() { if (!disposed) onChange?.(); }
    function queueAll() { for (let tile = 0; tile < index.length; tile++) dirty.add(tile); }
    queueAll();

    function applyChanges() {
        if (updated) {
            updated = false;
            const next = mix(live, manifest);
            for (const {id, tiles} of layers) {
                if (!multiplierChanged(multipliers.get(id), next.get(id))) continue;
                if (next.has(id)) multipliers.set(id, next.get(id));
                else multipliers.delete(id);
                for (const tile of tiles) invalidated.add(tile);
            }
        }
        if (!invalidated.size) return;
        let overlaps = false;
        for (const tile of Uint32Array.from(invalidated).sort()) {
            dirty.add(tile);
            if (batch?.tileSet.has(tile)) overlaps = true;
        }
        invalidated.clear();
        if (!overlaps) return;
        if (batch.restarts === 2) {
            for (const tile of batch.tiles) dirty.add(tile);
            return;
        }
        batch.controller.abort();
        counts.restarts++;
        batch = prepareBatch(batch.tiles, batch.restarts + 1);
    }

    function prepareBatch(tiles, restarts = 0) {
        const grouped = new Map();
        const slots = Array.from(tiles, (tile, slot) => {
            dirty.delete(tile);
            for (const {id} of index[tile]) {
                if (!multipliers.has(id)) continue;
                if (!grouped.has(id)) grouped.set(id, []);
                grouped.get(id).push(slot);
            }
            return {tile, ...tilePlace(tile, shape), slotX: slot % WIDE * TILE, slotY: Math.floor(slot / WIDE) * TILE};
        });

        // Group by layer for cache reuse. One transfer and staging fill are bounded
        // even when every tile in a batch is lit by every layer.
        const fills = [];
        let requests = [], contributions = [];
        for (const [layer, litSlots] of grouped) {
            const multiplier = multipliers.get(layer);
            let request;
            for (const slot of litSlots) {
                if (!request) {
                    request = {layer, tiles: []};
                    requests.push(request);
                }
                request.tiles.push(tiles[slot]);
                contributions.push({slot, multiplier});
                if (contributions.length === BATCH_TILES) {
                    fills.push({requests, contributions});
                    requests = [];
                    contributions = [];
                    request = null;
                }
            }
        }
        if (contributions.length) fills.push({requests, contributions});
        return {tiles, tileSet: new Set(tiles), slots, fills, restarts, controller: new AbortController(),
            cleared: false, nextFill: 0, transfer: null};
    }

    function requestFill(work) {
        const {requests, contributions} = work.fills[work.nextFill];
        const signal = work.controller.signal;
        const transfer = {contributions, pixels: null, offset: 0};
        work.transfer = transfer;
        store.tiles(requests, {signal}).then(
            result => {
                if (signal.aborted) return;
                transfer.pixels = result.pixels;
                for (const id of result.failed) failed.add(id);
                notify();
            },
            () => {
                if (signal.aborted) return;
                for (const {layer} of requests) failed.add(layer);
                transfer.pixels = new Uint8Array(contributions.length * TILE * TILE * 4);
                notify();
            },
        );
    }

    function step({still}) {
        if (disposed) return false;
        if (lost || !still) return Boolean(lost || !compilation?.ready || updated || batch || dirty.size || invalidated.size);
        if (!compilation) {
            const compiling = {ready: false, error: null};
            compilation = compiling;
            gpu.compile().then(() => { compiling.ready = true; notify(); }, error => {
                compiling.error = error;
                notify();
            });
            return true;
        }
        if (compilation.error) throw compilation.error;
        if (!compilation.ready) return true;
        applyChanges();
        if (!batch) {
            if (!dirty.size) return false;
            const tiles = [];
            for (const tile of dirty) {
                tiles.push(tile);
                if (tiles.length === BATCH_TILES) break;
            }
            batch = prepareBatch(Uint32Array.from(tiles).sort());
        }

        const work = batch;
        if (work.nextFill < work.fills.length) {
            if (!work.transfer) {
                requestFill(work);
                return true;
            }
            const {pixels, contributions, offset} = work.transfer;
            if (!pixels) return true;
            const count = Math.min(tilesPerStep, contributions.length - offset);
            gpu.preserve(() => {
                if (!work.cleared) gpu.clear();
                gpu.add(pixels, contributions, work.slots, offset, count);
            });
            counts.steps++;
            work.cleared = true;
            work.transfer.offset += count;
            if (work.transfer.offset === contributions.length) {
                work.transfer = null;
                work.nextFill++;
                if (work.nextFill < work.fills.length) requestFill(work);
            }
            return true;
        }

        gpu.preserve(() => {
            if (!work.cleared) gpu.clear();
            gpu.finish(work.slots, direct);
        });
        for (const tile of work.tiles) {
            if (!built[tile]) remaining--;
            built[tile] = 1;
        }
        counts.steps++;
        counts.batches++;
        counts.tilesRebuilt += work.tiles.length;
        batch = null;
        notify();
        return Boolean(dirty.size || invalidated.size || updated);
    }

    function contextLost(event) {
        event.preventDefault();
        lost = true;
        compilation = null;
        batch?.controller.abort();
        batch = null;
        remaining = index.length;
        built.fill(0);
        dirty.clear();
        queueAll();
    }

    function contextRestored() {
        lost = false;
        notify();
    }

    renderer.domElement.addEventListener('webglcontextlost', contextLost);
    renderer.domElement.addEventListener('webglcontextrestored', contextRestored);

    return {
        texture: gpu.texture,
        setLamp(device, rgb) { live.lamps.set(device, channels(rgb)); updated = true; notify(); },
        setSky(rgb) { live.sky = channels(rgb); updated = true; notify(); },
        setSun(direction, rgb) {
            const at = Array.isArray(direction) || ArrayBuffer.isView(direction)
                ? Array.from(direction) : direction ? [direction.x, direction.y, direction.z] : null;
            live.sun = {direction: at, rgb: channels(rgb)};
            updated = true;
            notify();
        },
        touchDirect(tiles) {
            if (tiles === undefined) {
                for (let tile = 0; tile < index.length; tile++) invalidated.add(tile);
            } else {
                for (const tile of tiles) {
                    if (Number.isSafeInteger(tile) && tile >= 0 && tile < index.length) invalidated.add(tile);
                }
            }
            notify();
        },
        step,
        get ready() { return remaining === 0 && !disposed; },
        get problems() { return [...failed]; },
        retry() {
            if (disposed) return;
            store.retry();
            for (const id of failed) for (const tile of layerById.get(id)?.tiles ?? []) invalidated.add(tile);
            failed.clear();
            notify();
        },
        stats() { return {...counts, graphicsBytes: {...gpu.graphicsBytes}, store: store.stats()}; },
        dispose() {
            if (disposed) return;
            disposed = true;
            batch?.controller.abort();
            batch = null;
            dirty.clear();
            invalidated.clear();
            renderer.domElement.removeEventListener('webglcontextlost', contextLost);
            renderer.domElement.removeEventListener('webglcontextrestored', contextRestored);
            store.dispose();
            gpu.dispose();
        },
    };
}
