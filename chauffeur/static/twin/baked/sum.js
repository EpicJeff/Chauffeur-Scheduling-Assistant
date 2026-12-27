import {TILE, isFillKind, tilePlace} from './format.js';
import {mix, multiplierChanged, tileLayers} from './light_mix.js';
import {BATCH_TILES, createSumGpu, lightSumLimits} from './sum_gpu.js';
import {stagingHeight, STAGE_TILES_ACROSS as WIDE, STAGE_WIDTH} from './tile_worker.js';

export {lightSumSupported} from './sum_gpu.js';

const ZERO = [0, 0, 0];
const EXACT_DELAY = 1000;
export const QUICK_PASS_LIMIT = 3;
const PHASE_STEP = 0.6180339887498949;
function delta(before, after) {
    if (!after) return before?.map(value => -value);
    return before ? after.map((value, channel) => value - before[channel]) : after;
}
const channels = rgb => Array.from(rgb, value => Number.isFinite(value) ? Math.max(0, value) : 0);
const palette = ({up, side, down}) => ({up: channels(up), side: channels(side), down: channels(down)});

export function createLightSum({renderer, manifest, store, direct = null, tilesPerStep = 256,
    darkFailedLamps = false, clock = () => performance.now(), onChange}) {
    if (!Number.isSafeInteger(tilesPerStep) || tilesPerStep < WIDE || tilesPerStep > BATCH_TILES || tilesPerStep % WIDE !== 0) {
        throw new Error(`tilesPerStep must be a multiple of ${WIDE} between ${WIDE} and ${BATCH_TILES}.`);
    }
    const limits = lightSumLimits(renderer, manifest);
    if (!limits.ok) throw new Error(limits.reason);
    const gpu = createSumGpu(renderer, manifest);
    const index = tileLayers(manifest);
    const shape = {width: manifest.page, height: manifest.page};
    const layers = manifest.layers.filter(layer => layer.kind !== 'detail');
    const layerById = new Map(layers.map(layer => [layer.id, layer]));
    const live = {lamps: new Map(), sky: null, sun: null, fill: null};
    let multipliers = new Map();
    const quick = new Set(), exact = new Set();
    // Moving changed tiles to the end keeps the earliest deadline at the front.
    const corrections = new Map();
    const tileRevisions = new Float64Array(index.length);
    const quickPasses = new Uint8Array(index.length);
    const forced = new Set(), failed = new Set(), recovering = new Set();
    let progress = 0;
    // Undefined means unbuilt. A snapshot records the layers actually rendered.
    const snapshots = new Array(index.length);
    const counts = {tilesRebuilt: 0, steps: 0, batches: 0, restarts: 0,
        quickTiles: 0, quickBatches: 0, exactTiles: 0, exactBatches: 0};
    let remaining = index.length, drops = 0, revision = 0, failureEpoch = 0;
    let quickOverExact = false;
    let wasSunBusy = false;
    let batch = null, updated = false, disposed = false, lost = false, compilation = null;

    function notify() { if (!disposed) onChange?.(); }
    function pending() { return Boolean(updated || batch || quick.size || exact.size || corrections.size); }
    function queueAll() { for (let tile = 0; tile < index.length; tile++) exact.add(tile); }
    queueAll();

    function queue(tile, sunBusy = false) {
        quick.delete(tile);
        const before = snapshots[tile];
        if (before && !forced.has(tile)) exact.delete(tile);
        if (!before || (forced.has(tile) && !sunBusy)) {
            exact.add(tile);
            return;
        }
        let changes = 0, lit = 0, lampChanged = false;
        for (const {id} of index[tile]) {
            const previous = before.get(id) ?? ZERO;
            const next = failed.has(id) ? previous : multipliers.get(id) ?? ZERO;
            if (next !== ZERO) lit++;
            if (multiplierChanged(previous, next, 0)) {
                changes++;
                lampChanged ||= sunBusy && layerById.get(id).kind === 'lamp';
            }
        }
        if (forced.has(tile)) exact.add(tile);
        if (changes === 0) return;
        // Keep lamp edits visible while an exact pass is blocked on direct sun.
        // Normally a tile losing its last light rebuilds exactly to clear rounding residue.
        (lampChanged || (!sunBusy && changes < lit && quickPasses[tile] < QUICK_PASS_LIMIT) ? quick : exact).add(tile);
    }

    function applyChanges() {
        if (!updated) return;
        updated = false;
        const next = new Map(multipliers), desired = mix(live, manifest);
        const invalidated = new Set();
        let wantChanged = false, changed = false;
        for (const {id, tiles} of layers) {
            if (!multiplierChanged(multipliers.get(id), desired.get(id))) continue;
            wantChanged ||= multipliers.has(id) !== desired.has(id);
            changed = true;
            if (desired.has(id)) next.set(id, desired.get(id));
            else next.delete(id);
            for (const tile of tiles) invalidated.add(tile);
        }
        if (!changed) return;
        multipliers = next;
        revision++;
        const due = clock() + EXACT_DELAY;
        if (wantChanged) store.want(multipliers.keys());
        for (const tile of invalidated) {
            tileRevisions[tile] = revision;
            queue(tile, direct?.busy);
            corrections.delete(tile);
            corrections.set(tile, due);
        }
    }

    function queueCorrections() {
        const now = clock();
        for (const [tile, due] of corrections) {
            if (due > now) break;
            corrections.delete(tile);
            if (quickPasses[tile] || quick.has(tile)) {
                forced.add(tile);
                if (direct?.busy && quick.has(tile)) exact.add(tile);
                else queue(tile);
            }
        }
    }

    function interruptExact() {
        if (!batch || batch.quick || !quick.size || (drops >= 2 && !direct?.busy)) return;
        // Both passes share the accumulator, so even unrelated exact work yields
        // when it would otherwise make a visible lamp change wait.
        batch.controller.abort();
        for (const tile of batch.forced) forced.add(tile);
        for (const tile of batch.tiles) {
            if (!direct?.busy) queue(tile);
            else if (!quick.has(tile)) exact.add(tile);
        }
        batch = null;
        counts.restarts++;
        drops++;
    }

    function promoteLampEdits() {
        const waiting = new Set(exact);
        if (batch && !batch.quick) {
            for (const tile of batch.tiles) waiting.add(tile);
        }
        for (const tile of waiting) {
            if (!snapshots[tile]) continue;
            const queued = exact.has(tile);
            queue(tile, true);
            if (quick.has(tile)) {
                forced.add(tile);
                exact.add(tile);
            } else if (!queued) {
                // The in-flight exact batch still owns this tile.
                exact.delete(tile);
            }
        }
    }

    function prepareBatch(source, isQuick, maxTiles) {
        const selected = [];
        for (const tile of source) {
            selected.push(tile);
            if (selected.length === maxTiles) break;
        }
        const tiles = Uint32Array.from(selected).sort();
        const grouped = new Map(), requestedExact = [];
        const skipped = new Set(failed);
        const slots = Array.from(tiles, (tile, slot) => {
            quick.delete(tile);
            if (!isQuick || !forced.has(tile)) exact.delete(tile);
            if (!isQuick && forced.delete(tile)) requestedExact.push(tile);
            for (const {id, power} of index[tile]) {
                if (skipped.has(id)) continue;
                const next = multipliers.get(id);
                const gain = isQuick ? delta(snapshots[tile].get(id), next) : next;
                if (!gain?.some(value => value !== 0)) continue;
                if (!grouped.has(id)) grouped.set(id, []);
                grouped.get(id).push({slot, multiplier: gain, layer: id, power});
            }
            return {tile, ...tilePlace(tile, shape), slotX: slot % WIDE * TILE, slotY: Math.floor(slot / WIDE) * TILE};
        });

        // Group by layer for cache reuse. One transfer and staging fill are bounded
        // even when every tile in a batch is lit by every layer.
        const fills = [];
        let requests = [], contributions = [], fillStart = Infinity, fillEnd = 0;
        // A fixed layer order also makes exact results independent of batch composition.
        for (const {id: layer, kind} of layers) {
            const contributionsForLayer = grouped.get(layer);
            if (!contributionsForLayer) continue;
            let request;
            for (const contribution of contributionsForLayer) {
                if (!request) {
                    request = {layer, tiles: []};
                    requests.push(request);
                }
                request.tiles.push(tiles[contribution.slot]);
                if (isFillKind(kind)) {
                    fillStart = Math.min(fillStart, contributions.length);
                    fillEnd = contributions.length + 1;
                }
                contributions.push(contribution);
                if (contributions.length === BATCH_TILES) {
                    fills.push({requests, contributions, fillStart, fillEnd});
                    requests = [];
                    contributions = [];
                    fillStart = Infinity;
                    fillEnd = 0;
                    request = null;
                }
            }
        }
        if (contributions.length) fills.push({requests, contributions, fillStart, fillEnd});
        let snapshot = multipliers;
        if (!isQuick && skipped.size) {
            snapshot = new Map(snapshot);
            for (const id of skipped) snapshot.delete(id);
        }
        return {tiles, slots, fills, quick: isQuick, forced: requestedExact, snapshot, revision,
            skipped, missingByTile: new Map(), controller: new AbortController(),
            started: false, nextFill: 0, transfer: null};
    }

    function requestFill(work) {
        const {requests, contributions} = work.fills[work.nextFill];
        const signal = work.controller.signal;
        const epoch = failureEpoch;
        const transfer = {contributions, pixels: null, offset: 0};
        work.transfer = transfer;
        function received(pixels, failures) {
            if (signal.aborted) return;
            progress++;
            const missing = new Set(failures);
            const currentAttempt = epoch === failureEpoch;
            if (currentAttempt) {
                for (const {layer} of requests) if (!missing.has(layer)) recovering.delete(layer);
                for (const id of missing) {
                    if (failed.has(id)) continue;
                    failed.add(id);
                    // Remove previously drawn contributions from this whole layer.
                    const layer = layerById.get(id);
                    if (darkFailedLamps && layer?.kind === 'lamp') {
                        for (const tile of layer.tiles) {
                            if (!snapshots[tile]?.has(id) && !work.snapshot.has(id)) continue;
                            forced.add(tile);
                            queue(tile);
                        }
                    }
                }
            }
            for (const {slot, layer} of contributions) {
                if (!missing.has(layer)) continue;
                const tile = work.tiles[slot];
                if (!work.missingByTile.has(tile)) work.missingByTile.set(tile, new Set());
                work.missingByTile.get(tile).add(layer);
                if (!currentAttempt && !forced.has(tile)) {
                    forced.add(tile);
                    queue(tile);
                }
            }
            transfer.pixels = pixels;
            notify();
        }
        store.tiles(requests, {signal}).then(
            result => received(result.pixels, result.failed),
            () => received(new Uint8Array(stagingHeight(contributions.length) * STAGE_WIDTH * 4),
                requests.map(({layer}) => layer)),
        );
    }

    function start(work) {
        if (work.started) return;
        if (work.quick) gpu.seed(work.slots);
        else gpu.clear();
        work.started = true;
    }

    function renderedSnapshot(work, tile) {
        const missing = work.missingByTile.get(tile);
        if (!missing && (!work.quick || !work.skipped.size)) return work.snapshot;
        let snapshot = work.snapshot;
        for (const {id} of index[tile]) {
            if (!work.skipped.has(id) && !missing?.has(id)) continue;
            const actual = work.quick ? snapshots[tile].get(id) : undefined;
            if (snapshot.get(id) === actual) continue;
            if (snapshot === work.snapshot) snapshot = new Map(snapshot);
            if (actual === undefined) snapshot.delete(id);
            else snapshot.set(id, actual);
        }
        return snapshot;
    }

    function step({still, moving = false}) {
        if (disposed) return false;
        if (compilation?.error) throw compilation.error;
        if (lost || !still) return Boolean(lost || !compilation?.ready || pending());
        // Two staging rows and a similarly small commit while orbiting.
        const budget = moving ? Math.min(tilesPerStep, WIDE * 2) : tilesPerStep;
        const batchSize = moving ? budget : BATCH_TILES;
        if (!compilation) {
            const compiling = {ready: false, error: null};
            compilation = compiling;
            const compileFailed = error => {
                if (compilation !== compiling) return;
                compiling.error = error;
                notify();
            };
            try {
                gpu.compile().then(() => {
                    if (compilation !== compiling) return;
                    compiling.ready = true;
                    progress++;
                    notify();
                }, compileFailed);
            } catch (error) {
                compileFailed(error);
            }
            return true;
        }
        if (!compilation.ready) return true;
        applyChanges();
        const sunBusy = Boolean(direct?.busy);
        if (sunBusy && !wasSunBusy) promoteLampEdits();
        wasSunBusy = sunBusy;
        interruptExact();
        if (!batch) {
            queueCorrections();
            // Let quick work respond first, then let queued exact work start even
            // if another slider change arrives before the quick batch finishes.
            if (quick.size && (direct?.busy || !exact.size || (!quickOverExact && drops < 2))) {
                quickOverExact = Boolean(exact.size);
                batch = prepareBatch(quick, true, batchSize);
            } else if (exact.size) {
                quickOverExact = false;
                batch = prepareBatch(exact, false, batchSize);
            } else return pending();
        }

        const work = batch;
        if (work.nextFill < work.fills.length) {
            if (!work.transfer) {
                requestFill(work);
                return true;
            }
            const {pixels, contributions, offset} = work.transfer;
            if (!pixels) return true;
            const count = Math.min(budget, contributions.length - offset);
            const {fillStart, fillEnd} = work.fills[work.nextFill];
            gpu.preserve(() => {
                start(work);
                gpu.add(pixels, contributions, work.slots, offset, count,
                    offset < fillEnd && offset + count > fillStart);
            });
            counts.steps++;
            progress++;
            work.transfer.offset += count;
            if (work.transfer.offset === contributions.length) {
                work.transfer = null;
                work.nextFill++;
                if (work.nextFill < work.fills.length) requestFill(work);
            }
            return true;
        }

        // Stage exact work while the cache is busy. Commit it on the first
        // available step between redraws, even while the sun keeps moving.
        if (!work.quick && direct?.busy) return true;
        gpu.preserve(() => {
            start(work);
            // Quick work started with the previous direct light already in the tile.
            const phase = work.quick ? ((counts.quickBatches + 1) * PHASE_STEP) % 1 : null;
            gpu.finish(work.slots, work.quick ? null : direct, phase);
        });
        for (const tile of work.tiles) {
            if (snapshots[tile] === undefined) remaining--;
            snapshots[tile] = renderedSnapshot(work, tile);
            if (work.quick) quickPasses[tile]++;
            else quickPasses[tile] = 0;
            const changed = tileRevisions[tile] > work.revision;
            if (!work.quick && !changed) corrections.delete(tile);
            if (changed || forced.has(tile)) queue(tile, direct?.busy);
        }
        counts.steps++;
        progress++;
        counts.batches++;
        counts.tilesRebuilt += work.tiles.length;
        if (work.quick) {
            counts.quickBatches++;
            counts.quickTiles += work.tiles.length;
        } else {
            counts.exactBatches++;
            counts.exactTiles += work.tiles.length;
            drops = 0;
        }
        batch = null;
        notify();
        return pending();
    }

    function contextLost(event) {
        event.preventDefault();
        lost = true;
        batch?.controller.abort();
        batch = null;
        remaining = index.length;
        drops = 0;
        quickOverExact = false;
        wasSunBusy = false;
        quickPasses.fill(0);
        snapshots.fill(undefined);
        quick.clear();
        exact.clear();
        corrections.clear();
        forced.clear();
        queueAll();
    }

    function contextRestored() {
        compilation = null;
        lost = false;
        notify();
    }

    renderer.domElement.addEventListener('webglcontextlost', contextLost);
    renderer.domElement.addEventListener('webglcontextrestored', contextRestored);

    return {
        texture: gpu.texture,
        setLamp(device, rgb) { live.lamps.set(device, channels(rgb)); updated = true; notify(); },
        setSky(rgb) { live.sky = channels(rgb); updated = true; notify(); },
        setFill(fill) {
            live.fill = fill ? {hemi: palette(fill.hemi), env: palette(fill.env)} : null;
            updated = true;
            notify();
        },
        // This updates baked bounce light. Use touchDirect() to redraw direct sun.
        setSun(direction, rgb) {
            const at = Array.isArray(direction) || ArrayBuffer.isView(direction)
                ? Array.from(direction) : direction ? [direction.x, direction.y, direction.z] : null;
            live.sun = {direction: at, rgb: channels(rgb)};
            updated = true;
            notify();
        },
        touchDirect(tiles = index.keys()) {
            if (!direct?.busy) wasSunBusy = false;
            for (const tile of tiles) {
                if (!Number.isSafeInteger(tile) || tile < 0 || tile >= index.length) continue;
                forced.add(tile);
                if (direct?.busy && quick.has(tile)) exact.add(tile);
                else queue(tile);
            }
            notify();
        },
        step,
        get exactWaiting() { return Boolean(exact.size || batch && !batch.quick); },
        get ready() { return remaining === 0 && !disposed; },
        get settled() { return remaining === 0 && !disposed && !lost && !pending(); },
        get problems() { return [...failed]; },
        get progress() { return progress; },
        layerRecovered(id) { return !failed.has(id) && !recovering.has(id); },
        retry() {
            if (disposed) return;
            failureEpoch++;
            store.retry();
            for (const id of failed) {
                recovering.add(id);
                for (const tile of layerById.get(id)?.tiles ?? []) {
                    forced.add(tile);
                    queue(tile);
                }
            }
            failed.clear();
            notify();
        },
        stats() { return {...counts, graphicsBytes: {...gpu.graphicsBytes}, store: store.stats()}; },
        dispose() {
            if (disposed) return;
            disposed = true;
            batch?.controller.abort();
            batch = null;
            quick.clear();
            exact.clear();
            corrections.clear();
            forced.clear();
            snapshots.fill(undefined);
            renderer.domElement.removeEventListener('webglcontextlost', contextLost);
            renderer.domElement.removeEventListener('webglcontextrestored', contextRestored);
            store.dispose();
            gpu.dispose();
        },
    };
}
