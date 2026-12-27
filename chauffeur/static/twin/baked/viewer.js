import {Color, SRGBColorSpace, Vector3} from '../../vendor/three-r187/three.module.js';
import {FT} from '../twin_light_math.js';
import {fixtureRotation, linePieces} from '../live/fixture_geometry.js';
import {validateBaked} from './format.js';
import {loadBakedAtlas, releaseBakedAtlas} from './stored_layout.js';
import {loadPoints} from './point_worker.js';
import {createTileStore} from './tile_store.js';
import {createLightSum, lightSumSupported} from './sum.js';
import {createDaylight, daylightLook} from './daylight.js';
import {createBakedFrame} from './frame.js';
import {createReflections, LIGHT_DEBOUNCE_MS} from './reflections.js';
import {createBakedGlow, glowItems, wallsFor} from './glow.js';
import {sourceKey} from './source_key.js';

const defaults = {
    validateBaked, loadBakedAtlas, releaseBakedAtlas, loadPoints, createTileStore, createLightSum,
    lightSumSupported, createDaylight, daylightLook, createBakedFrame, createReflections, createBakedGlow, sourceKey,
};
export const bakedStatus = {
    empty: 'There is no baked lighting for this house yet.',
    stale: 'The house has changed since its lighting was baked.',
    unsupported: 'This browser cannot draw baked lighting.',
    failed: 'The baked lighting files could not be loaded and will be retried when the connection returns.',
};
const zero = [0, 0, 0];
const color = new Color();
const modelNotice = 'twinfixturemodelsrebuilt';
const loadTimeout = 120000;

// The bake groups authored emitters by HA entity and legacy markers by device.
function layerFor(lamp) {
    return lamp.emitter && !lamp.emitter.legacy ? lamp.emitter.entity_id : lamp.marker.device_id;
}

function axes(rotation, width, height) {
    const u = new Vector3(width / 2, 0, 0).applyQuaternion(rotation);
    const v = new Vector3(0, height / 2, 0).applyQuaternion(rotation);
    const normal = new Vector3(0, 0, 1).applyQuaternion(rotation);
    return {u, v, normal};
}

function bulbs(lamp, manifest) {
    const {key: id, emitter, screenMaterial, position} = lamp;
    const lampId = layerFor(lamp);
    if (emitter?.fire_pit || emitter?.fire_effect || lamp.objectSource?.fire) return [];
    if (emitter?.shape === 'line' && emitter.path?.length > 1) {
        return linePieces(emitter).map((piece, index) => {
            const {u, normal} = axes(piece.rotation, piece.width, piece.height);
            return {id: id + ':' + index, position: piece.position, kind: 'line', axis: u, normal, radius: piece.height / 2};
        });
    }
    if (emitter?.shape === 'area' || screenMaterial) {
        const rotation = fixtureRotation(emitter || {});
        const size = inches => inches / 12 * FT;
        return [{id, position, kind: screenMaterial ? 'screen' : 'area', radius: .05,
            ...axes(rotation, size(emitter?.width_in || 24), size(emitter?.height_in || 14))}];
    }
    const normal = emitter?.normal ? new Vector3(0, 0, 1).applyQuaternion(fixtureRotation(emitter)) : zero;
    return [{id, position, kind: 'point', normal, radius: .1, walls: wallsFor(manifest, lampId, position)}];
}

export function createBakedViewer({renderer, scene, camera, sky, uncut, pieceVisibility, withPieces,
    api, base, status, wake, restoreContext, showBaked = () => true, events = globalThis.window, modules = {}}) {
    const use = {...defaults, glowItems, ...modules};
    const lifetime = new AbortController();
    let current, target, skyState, liveLamps = [], shown = () => false, flicker = () => 1;
    let lost = false, retry = false, modelsDirty = false, lampSetDirty = true, lastStatus, fallbackReason;
    const reportedLamps = new Map();

    function release() {
        const old = current;
        if (!old) return;
        current = null;
        old.controller.abort();
        clearTimeout(old.timer);
        for (const resource of [...old.added, old.frame, old.reflections, old.glow, old.sum, old.day, old.store]) {
            try { resource?.dispose(); }
            catch (error) { console.warn('Baked lighting cleanup:', error); }
        }
        if (old.manifest?.layout) use.releaseBakedAtlas(old.manifest.layout);
    }

    function publishStatus(reason) {
        const warning = [...reportedLamps.values()];
        const lamps = warning.length ? `Baked light is missing for ${warning.join(', ')}.` : '';
        writeStatus([bakedStatus[reason], !reason || reason === 'stale' && current?.presented ? lamps : ''].filter(Boolean).join(' '));
    }

    function writeStatus(text) {
        if (text === lastStatus) return;
        lastStatus = text;
        status(text);
    }

    function fallback(reason) {
        release();
        fallbackReason = reason;
        retry = reason === 'failed';
        publishStatus(reason);
        wake();
    }

    function applyLight(job) {
        if (!job.frameReady || !skyState || job.skyState === skyState) return;
        job.skyState = skyState;
        const look = use.daylightLook(skyState);
        job.frame.setLight(look);
        look.apply(job.sum, job.day);
        requestReflections(job);
        job.dayWork = !job.day.settled;
        job.sumWork = true;
    }

    function requestReflections(job) {
        job.reflections.request?.();
        job.reflectionAt = performance.now() + LIGHT_DEBOUNCE_MS;
        job.reflectionWork = true;
    }

    function applyLamps(job) {
        if (!job?.sum) return;
        if (lampSetDirty || job.lampList !== liveLamps) {
            lampSetDirty = false;
            job.lampList = liveLamps;
            job.glow.setLamps([...liveLamps.flatMap(lamp => bulbs(lamp, job.manifest)), ...use.glowItems(job.manifest)]);
            job.lampColors.clear();
        }
        const levels = new Map(), counts = new Map();
        for (const lamp of liveLamps) {
            const id = layerFor(lamp);
            counts.set(id, (counts.get(id) || 0) + 1);
        }
        for (const lamp of liveLamps) {
            const id = layerFor(lamp);
            const factor = job.presented ? flicker(lamp) : 1;
            const active = shown(lamp) ? lamp.intensity * factor : 0;
            job.glow.update(lamp.key, lamp.rgb, active);
            const previous = levels.get(id);
            if (!previous || active > previous.active) levels.set(id, {lamp, active, factor});
            if (!job.layers.has(id) && !reportedLamps.has(id)) {
                reportedLamps.set(id, lamp.marker.name || lamp.marker.label || lamp.marker.entity_id || id);
            }
        }
        for (const [id, {lamp, active}] of levels) job.glow.update(id, lamp.rgb, active);
        let changed = false;
        for (const id of job.layers) {
            const entry = levels.get(id);
            const rgb = !entry?.active ? zero : (() => {
                const {lamp, active, factor} = entry;
                const level = counts.get(id) > 1 && lamp.emitter && !lamp.emitter.fire_pit
                    ? lamp.emitter.brightness * factor : active;
                return color.setRGB(...lamp.rgb.map(channel => channel / 255), SRGBColorSpace)
                    .multiplyScalar(level).toArray();
            })();
            const previous = job.lampColors.get(id);
            if (previous?.every((channel, i) => channel === rgb[i])) continue;
            job.lampColors.set(id, rgb);
            job.sum.setLamp(id, rgb);
            changed = true;
        }
        if (changed) {
            requestReflections(job);
            job.sumWork = true;
        }
        if (job.presented) publishStatus(job.stale ? 'stale' : null);
    }

    async function readPoints(manifest, signal) {
        if (!manifest.points) return new Map();
        const response = await api(`api/house/baked/${encodeURIComponent(manifest.key)}/points.bin`, {signal});
        if (!response.ok) throw new Error('The model points could not be loaded.');
        return use.loadPoints(await response.arrayBuffer(), {raw: manifest.points.raw, signal});
    }

    async function rebuild(next = target) {
        target = next;
        release();
        retry = false;
        fallbackReason = null;
        reportedLamps.clear();
        writeStatus('');
        if (!next?.root || lost || lifetime.signal.aborted) return;
        const job = current = {controller: new AbortController(), lampColors: new Map(),
            added: [], known: new WeakSet(), sumWork: true, reflectionWork: true};
        const {signal} = job.controller, {root, plan, site, kit} = next;
        job.timer = setTimeout(() => { if (current === job) fallback('failed'); }, loadTimeout);
        let failure = 'failed';
        try {
            const response = await api('api/house/baked', {signal});
            signal.throwIfAborted();
            if (response.status === 404) return fallback('empty');
            if (!response.ok) throw new Error('The bake manifest could not be loaded.');
            const manifest = job.manifest = use.validateBaked(await response.json());
            signal.throwIfAborted();
            if (!manifest.layout) return fallback('stale');
            const supported = use.lightSumSupported(renderer, manifest);
            if (supported === false || supported?.ok === false) return fallback('unsupported');
            await next.settled?.(signal);
            signal.throwIfAborted();
            const [atlas, points] = await Promise.all([
                use.loadBakedAtlas(root, manifest.layout, {signal, api, withPieces, strict: true}),
                readPoints(manifest, signal),
            ]);
            signal.throwIfAborted();
            const matched = atlas?.matchedVertices || 0;
            const missing = atlas?.missing.reduce((sum, mesh) => sum + mesh.vertices, 0) || 0;
            if (!atlas?.source || !matched || missing > matched) return fallback('stale');
            if (atlas.pages !== manifest.pages || atlas.page !== manifest.page) return fallback('failed');
            job.stale = missing > 0 || atlas.source !== use.sourceKey(plan, site, kit);
            if (job.stale) publishStatus('stale');
            job.layers = new Set(manifest.layers.filter(layer => layer.kind === 'lamp').map(layer => layer.lamp));
            job.store = use.createTileStore({key: manifest.key, layers: manifest.layers, base});
            failure = 'unsupported';
            job.day = use.createDaylight({renderer, scene, plan, manifest, points, onChange(event) {
                if (event.tiles?.length) job.sum?.touchDirect(event.tiles);
                job.sumWork = true;
                if (event.type === 'retry') { job.dayWork = true; wake(); }
            }});
            job.sum = use.createLightSum({renderer, manifest, store: job.store, direct: job.day.direct,
                onChange() { job.sumWork = true; job.reflectionWork = true; }});
            job.glow = use.createBakedGlow({renderer, scene, camera: camera()});
            job.reflections = use.createReflections({renderer, scene, plan, sum: job.sum, camera: camera(), sky, uncut});
            job.frameOptions = {renderer, scene, plan, manifest, sum: job.sum, points, pieceVisibility, camera: camera()};
            job.frame = use.createBakedFrame({...job.frameOptions, presented: false, daylight: job.day,
                reflections: job.reflections, glow: job.glow});
            job.reflections.apply(job.frame);
            await job.frame.apply();
            signal.throwIfAborted();
            if (!job.frame.hasState()) throw new Error('The baked frame was not prepared.');
            if (job.frame.hasChangedModels?.()) job.stale = true;
            clearTimeout(job.timer);
            for (const node of job.frame.sourceNodes?.() || []) job.known.add(node);
            job.frameReady = true;
            applyLamps(job);
            applyLight(job);
            modelsDirty = true;
            wake();
        } catch (error) {
            if (signal.aborted) return;
            console.warn('Baked lighting:', error);
            fallback(failure);
        }
    }

    function applyLate(job) {
        if (!modelsDirty || job.loadingModels) return;
        modelsDirty = false;
        for (let i = job.added.length - 1; i >= 0; i--) {
            const frame = job.added[i];
            if (frame.sourceNodes().some(node => {
                for (let owner = node; owner; owner = owner.parent) if (owner === scene) return true;
                return false;
            })) continue;
            frame.dispose();
            job.added.splice(i, 1);
        }
        job.frame.refreshPlants?.();
        job.dayWork = !job.day.settled;
        const nodes = new Set();
        scene.traverse?.(node => {
            if (!node.isMesh || node.material?.userData?.bakedFrame || job.known.has(node)) return;
            job.known.add(node);
            nodes.add(node);
        });
        if (!nodes.size) return;
        const frame = use.createBakedFrame({...job.frameOptions, modelNodes: nodes, presented: !!job.displayed});
        job.added.push(frame);
        job.loadingModels = true;
        frame.apply().then(() => {
            if (current !== job) return;
            frame.setPresented(!!job.displayed);
            if (frame.hasChangedModels()) {
                job.stale = true;
                publishStatus('stale');
            }
            if (!frame.sourceNodes().length) {
                frame.dispose();
                job.added.splice(job.added.indexOf(frame), 1);
            } else requestReflections(job);
            wake();
        }).catch(error => {
            if (current !== job) return;
            frame.dispose();
            job.added.splice(job.added.indexOf(frame), 1);
            console.warn('Baked model lighting:', error);
        }).finally(() => { job.loadingModels = false; });
    }

    function syncPresentation(job) {
        if (!job?.presented) return;
        const displayed = showBaked();
        if (displayed === job.displayed) return;
        job.displayed = displayed;
        job.frame.setPresented(displayed);
        for (const frame of job.added) frame.setPresented(displayed);
        if (displayed) job.reflectionWork = true;
    }

    function step({still}) {
        const job = current;
        if (!job?.frameReady) return false;
        if (!still) { job.reflectionWork = true; job.firstStillAt = null; return false; }
        let changed = false;
        try {
            job.firstStillAt ??= performance.now();
            if (!job.presented && performance.now() - job.firstStillAt > loadTimeout) {
                fallback('failed');
                return true;
            }
            applyLate(job);
            applyLight(job);
            if (job.dayWork && (!job.day.ready || job.day.busy || !job.sum.exactWaiting)) {
                job.dayWork = job.day.step({still});
            }
            if (job.sumWork) job.sumWork = job.sum.step({still});
            if (job.sum.problems.length) { fallback('failed'); return true; }
            if (!job.presented && job.skyState && job.day.ready && job.sum.settled) {
                job.presented = true;
                clearTimeout(job.timer);
                publishStatus(job.stale ? 'stale' : null);
                changed = true;
            }
            syncPresentation(job);
            if (job.displayed && (job.reflectionWork || performance.now() >= job.reflectionAt)) {
                if (performance.now() >= job.reflectionAt) job.reflectionAt = Infinity;
                const more = job.reflections.step({still});
                job.reflectionWork = Boolean(more);
                changed ||= Boolean(more);
            }
            return changed || job.sumWork;
        } catch (error) {
            console.warn('Baked frame:', error);
            fallback('unsupported');
            return true;
        }
    }

    const options = {signal: lifetime.signal};
    const modelsChanged = () => { modelsDirty = true; lampSetDirty = true; };
    scene.addEventListener?.(modelNotice, modelsChanged);
    events?.addEventListener('online', () => { if (retry) void rebuild(); }, options);
    renderer.domElement.addEventListener('webglcontextlost', event => {
        event.preventDefault();
        lost = true;
        release();
    }, options);
    renderer.domElement.addEventListener('webglcontextrestored', () => {
        lost = false;
        restoreContext?.();
        void rebuild();
    }, options);

    return {
        rebuild, step, modelsChanged,
        light(next) { skyState = next; },
        lamps(list, visible, factor = () => 1) {
            liveLamps = list; shown = visible; flicker = factor;
            applyLamps(current);
        },
        beforeRender() {
            syncPresentation(current);
            if (!current?.displayed) return;
            current.frame.beforeRender();
            for (const frame of current.added) frame.beforeRender();
        },
        stats() { return current?.displayed ? {frame: current.frame.stats(), sum: current.sum.stats(),
            daylight: current.day.stats(), reflections: current.reflections.stats()} : null; },
        status() {
            if (current?.presented) return {state: current.stale ? 'partial' : 'ready'};
            if (fallbackReason) return {state: 'low', step: fallbackReason};
            return {state: 'loading', step: current?.frameReady ? 'first light' : 'layout'};
        },
        clear() { target = null; release(); writeStatus(''); },
        dispose() {
            lifetime.abort();
            scene.removeEventListener?.(modelNotice, modelsChanged);
            release();
        },
    };
}
