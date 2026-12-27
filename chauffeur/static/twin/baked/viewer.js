import {Vector3} from '../../vendor/three-r187/three.module.js';
import {FT} from '../twin_light_math.js';
import {fixtureRotation, linePieces} from '../live/fixture_geometry.js';
import {bakeEmitterCounts, lampBakeId, pickBakeTint, sharedLightMembers} from '../bake/lamp_tints.js';
import {tintSum} from '../bake/lightmap_material.js';
import {validateBaked} from './format.js';
import {loadBakedAtlas, releaseBakedAtlas} from './stored_layout.js';
import {loadPoints} from './point_worker.js';
import {createTileStore} from './tile_store.js';
import {createLightSum, lightSumSupported} from './sum.js';
import {createDaylight, daylightLook} from './daylight.js';
import {createBakedFrame} from './frame.js';
import {createReflections, LIGHT_DEBOUNCE_MS, MAX_LIGHT_WAIT_MS} from './reflections.js';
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
    failed: 'The baked lighting files could not be loaded. The viewer will retry.',
    loading: 'Loading baked lighting…',
};
const zero = [0, 0, 0];
const modelNotice = 'twinfixturemodelsrebuilt';
const loadTimeout = 120000;
const retryDelay = attempt => Math.min(300000, 5000 * 2 ** Math.min(attempt, 6));
const sameRGB = (left, right) => left?.every((channel, i) => channel === right[i]);

function axes(rotation, width, height) {
    const u = new Vector3(width / 2, 0, 0).applyQuaternion(rotation);
    const v = new Vector3(0, height / 2, 0).applyQuaternion(rotation);
    const normal = new Vector3(0, 0, 1).applyQuaternion(rotation);
    return {u, v, normal};
}

function bulbs(lamp, manifest, lampId) {
    const {key: id, emitter, screenMaterial, position} = lamp;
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
    api, base, status, wake, restoreContext, showBaked = () => true, onPresentation = () => {},
    events = globalThis.window, visibility = globalThis.document, modules = {}}) {
    const use = {...defaults, glowItems, ...modules};
    const lifetime = new AbortController();
    let current, active, target, skyState, liveLamps = [], eveningLamps = [], shown = () => false, flicker = () => 1;
    let lost = false, lastStatus, fallbackReason, presentation = 0, displayed = false, retryTimer, retryAttempts = 0;

    function release(old) {
        if (!old) return;
        old.controller.abort();
        clearTimeout(old.timer);
        clearTimeout(old.lampTimer);
        for (const resource of [...old.added, old.frame, old.reflections, old.glow, old.sum ?? old.store, old.day]) {
            try { resource?.dispose(); }
            catch (error) { console.warn('Baked lighting cleanup:', error); }
        }
        if (old.manifest?.layout) use.releaseBakedAtlas(old.manifest.layout);
    }

    function setDisplayed(value) {
        if (value === displayed) return;
        displayed = value;
        presentation++;
        onPresentation(value);
    }

    function releaseAll() {
        if (current !== active) release(current);
        release(active);
        active = current = null;
        setDisplayed(false);
    }

    function publishStatus(job) {
        const warning = [...job.missingLamps.values()];
        const failed = [...job.failedLamps].map(id => {
            const layer = job.layersById.get(id);
            return sharedLightMembers(layer.lamp).map(member => job.lampNames.get(member) ?? member).join(', ');
        });
        writeStatus([job.stale && bakedStatus.stale,
            warning.length && `Baked light is missing for ${warning.join(', ')}.`,
            failed.length && `Baked light could not be loaded for ${failed.join(', ')}. The viewer will retry.`]
            .filter(Boolean).join(' '));
    }

    function writeStatus(text) {
        if (text === lastStatus) return;
        lastStatus = text;
        status(text);
    }

    function fallback(reason) {
        releaseAll();
        fallbackReason = reason;
        writeStatus(bakedStatus[reason]);
        if (reason === 'failed') {
            clearTimeout(retryTimer);
            retryTimer = setTimeout(recover, retryDelay(retryAttempts++));
        }
        wake();
    }

    function armLoadTimeout(job) {
        clearTimeout(job.timer);
        if (visibility?.hidden || job.frameReady) return;
        job.timer = setTimeout(() => { if (current === job) fallback('failed'); }, loadTimeout);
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
        const now = performance.now();
        job.reflectionAt = now + LIGHT_DEBOUNCE_MS;
        job.reflectionDeadline ??= now + MAX_LIGHT_WAIT_MS;
        job.reflectionWork = true;
    }

    function eveningMember(job, lamp) {
        const exact = lamp.ids.find(id => job.memberLayers.has(id));
        if (exact) return exact;
        let nearest = 1, member;
        for (const row of liveLamps) {
            const id = lampBakeId(row);
            if (!job.memberLayers.has(id)) continue;
            if (lamp.ids.includes(row.marker.device_id) || lamp.ids.includes(row.marker.entity_id)) return id;
            if (!lamp.position || row.marker.building !== lamp.building || row.marker.level !== lamp.level) continue;
            const distance = row.position?.distanceTo?.(lamp.position) ?? Infinity;
            if (distance < nearest) {
                nearest = distance;
                member = id;
            }
        }
        if (member || !lamp.position) return member;
        for (const layer of job.layersById.values()) {
            for (const {position} of layer.glow?.bulbs ?? []) {
                const point = lamp.position;
                const distance = Math.hypot(point.x - position[0], point.y - position[1], point.z - position[2]);
                if (distance < nearest) {
                    nearest = distance;
                    member = sharedLightMembers(layer.lamp)[0];
                }
            }
        }
        return member;
    }

    function applyLamps(job) {
        if (!job?.sum) return;
        if (job.lampSetDirty || job.lampList !== liveLamps) {
            job.lampSetDirty = false;
            job.lampList = liveLamps;
            job.glow.setLamps([...liveLamps.flatMap(lamp => bulbs(lamp, job.manifest, job.memberLayers.get(lampBakeId(lamp)))),
                ...use.glowItems(job.manifest)]);
            job.counts = bakeEmitterCounts(liveLamps);
        }
        const levels = new Map();
        job.missingLamps.clear();
        for (const lamp of liveLamps) {
            const id = lampBakeId(lamp);
            if (!id) continue;
            const factor = job.presented ? flicker(lamp) : 1;
            const visible = shown(lamp);
            job.glow.update(lamp.key, lamp.rgb, visible ? lamp.intensity * factor : 0);
            pickBakeTint(levels, id, lamp, visible, job.counts);
            const name = lamp.marker.name || lamp.marker.label || lamp.marker.entity_id || id;
            job.lampNames.set(id, name);
            if (!job.memberLayers.has(id)) job.missingLamps.set(id, name);
        }
        if (job.eveningList !== eveningLamps || job.eveningLiveList !== liveLamps) {
            job.eveningList = eveningLamps;
            job.eveningLiveList = liveLamps;
            job.evening = new Map();
            for (const lamp of eveningLamps) {
                const id = eveningMember(job, lamp);
                if (id && lamp.intensity > (job.evening.get(id)?.intensity ?? 0)) job.evening.set(id, lamp);
            }
        }
        for (const [id, lamp] of job.evening) levels.set(id, lamp);
        let steadyChanged = false;
        for (const [id, members] of job.layers) {
            const tints = members.map(member => levels.get(member)).filter(tint => tint?.intensity > 0);
            const steady = tintSum(tints).toArray();
            const animated = job.presented && tints.some(tint => tint.lamp?.firePhase != null);
            const rgb = animated ? tintSum(tints.map(tint => ({...tint,
                intensity: tint.intensity * (tint.lamp ? flicker(tint.lamp) : 1)}))).toArray() : steady;
            const glowLevel = job.failedLamps.has(job.lampFiles.get(id)) ? 0 : Math.max(0, ...rgb);
            const glowRGB = glowLevel ? rgb.map(value => value / glowLevel) : zero;
            job.glow.update(id, glowRGB, glowLevel);
            if (!sameRGB(job.steadyColors.get(id), steady)) {
                job.steadyColors.set(id, steady);
                steadyChanged = true;
            }
            if (!sameRGB(job.lampColors.get(id), rgb)) {
                job.lampColors.set(id, rgb);
                job.sum.setLamp(id, rgb);
                job.sumWork = true;
            }
        }
        if (steadyChanged) requestReflections(job);
        if (job === active && current === active) publishStatus(job);
    }

    async function readPoints(manifest, signal) {
        if (!manifest.points) return new Map();
        const response = await api(`api/house/baked/${encodeURIComponent(manifest.key)}/points.bin`, {signal});
        if (!response.ok) throw new Error('The model points could not be loaded.');
        return use.loadPoints(await response.arrayBuffer(), {raw: manifest.points.raw, signal});
    }

    async function rebuild(next = target, {retrying = false} = {}) {
        clearTimeout(retryTimer);
        if (!retrying) retryAttempts = 0;
        target = next;
        const previous = current;
        current = null;
        if (previous !== active) release(previous);
        if (active && active.root !== next?.root) releaseAll();
        fallbackReason = null;
        if (!next?.root || lost || lifetime.signal.aborted) return;
        writeStatus(bakedStatus.loading);
        const {root, plan, site, kit, key} = next;
        const job = current = {root, controller: new AbortController(), lampColors: new Map(), steadyColors: new Map(),
            missingLamps: new Map(), lampNames: new Map(), failedLamps: new Set(), lampAttempts: 0,
            added: [], known: new WeakSet(), sumWork: true, reflectionWork: true, modelsDirty: true};
        const {signal} = job.controller;
        armLoadTimeout(job);
        let failure = 'failed';
        try {
            const response = await api(key ? `api/house/baked/${encodeURIComponent(key)}` : 'api/house/baked', {signal});
            signal.throwIfAborted();
            if (response.status === 404 && !key) return fallback('empty');
            if (!response.ok) throw new Error('The bake manifest could not be loaded.');
            const manifest = job.manifest = use.validateBaked(await response.json());
            signal.throwIfAborted();
            if (active?.manifest.key === manifest.key && active.root === root && active.source === use.sourceKey(plan, site, kit)) {
                release(job);
                current = active;
                publishStatus(active);
                return;
            }
            if (!manifest.layout) return fallback('stale');
            const supported = use.lightSumSupported(renderer, manifest);
            if (supported === false || supported?.ok === false) return fallback('unsupported');
            await next.settled?.(signal);
            signal.throwIfAborted();
            const [atlas, points] = await Promise.all([
                use.loadBakedAtlas(root, manifest.layout, {signal, api, withPieces, strict: true, isolated: true}),
                readPoints(manifest, signal),
            ]);
            signal.throwIfAborted();
            const matched = atlas?.matchedVertices || 0;
            const missing = atlas?.missing.reduce((sum, mesh) => sum + mesh.vertices, 0) || 0;
            if (!atlas?.source || !matched || missing > matched) return fallback('stale');
            if (atlas.pages !== manifest.pages || atlas.page !== manifest.page) return fallback('failed');
            job.source = use.sourceKey(plan, site, kit);
            job.stale = missing > 0 || atlas.source !== job.source;
            const lamps = manifest.layers.filter(layer => layer.kind === 'lamp');
            job.layersById = new Map(lamps.map(layer => [layer.id, layer]));
            job.lampFiles = new Map(lamps.map(layer => [layer.lamp, layer.id]));
            job.layers = new Map(lamps.map(layer => [layer.lamp, sharedLightMembers(layer.lamp)]));
            job.memberLayers = new Map([...job.layers].flatMap(([id, members]) => members.map(member => [member, id])));
            job.store = use.createTileStore({key: manifest.key, layers: manifest.layers, base});
            failure = 'unsupported';
            job.day = use.createDaylight({renderer, scene, plan, manifest, points, receivers: atlas.receivers,
                positionReader: pieceVisibility?.positionReader, onChange(event) {
                if (event.tiles?.length) job.sum?.touchDirect(event.tiles);
                job.sumWork = true;
                if (event.type === 'retry') { job.dayWork = true; wake(); }
            }});
            job.sum = use.createLightSum({renderer, manifest, store: job.store, direct: job.day.direct, darkFailedLamps: true,
                onChange() { job.sumWork = true; }});
            job.glow = use.createBakedGlow({renderer, scene, camera: camera()});
            job.reflections = use.createReflections({renderer, scene, plan, sum: job.sum, camera: camera(), sky, uncut});
            const sourceMasks = new Map([...(active?.frame.sourceMasks?.() ?? []),
                ...(active?.added.flatMap(frame => frame.sourceMasks?.() ?? []) ?? [])]);
            job.frameOptions = {renderer, scene, plan, manifest, sum: job.sum, points, pieceVisibility, camera: camera(), sourceMasks,
                receivers: atlas.receivers};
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
            wake();
        } catch (error) {
            if (signal.aborted) return;
            console.warn('Baked lighting:', error);
            fallback(failure);
        }
    }

    function applyLate(job) {
        if (!job.modelsDirty || job.loadingModels) return;
        job.modelsDirty = false;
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
            if (job.controller.signal.aborted) return;
            frame.setPresented(!!job.displayed);
            if (frame.hasChangedModels()) {
                job.stale = true;
                if (job === active && current === active) publishStatus(job);
            }
            if (!frame.sourceNodes().length) {
                frame.dispose();
                job.added.splice(job.added.indexOf(frame), 1);
            } else requestReflections(job);
            wake();
        }).catch(error => {
            if (job.controller.signal.aborted) return;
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
        setDisplayed(displayed);
        if (displayed) job.reflectionWork = true;
    }

    function checkLayers(job) {
        const failures = job.sum.problems;
        if (failures.some(id => !job.layersById.has(id))) {
            fallback('failed');
            return false;
        }
        let changed = false;
        if (job.sum.settled) {
            for (const id of job.failedLamps) {
                if (!failures.includes(id)) changed = job.failedLamps.delete(id) || changed;
            }
        }
        if (failures.length) {
            for (const id of failures) {
                if (job.failedLamps.has(id)) continue;
                job.failedLamps.add(id);
                changed = true;
            }
            job.lampTimer ??= setTimeout(() => retryLamps(job), retryDelay(job.lampAttempts++));
        } else if (!job.lampTimer && job.sum.settled) {
            job.lampAttempts = 0;
        }
        if (changed) applyLamps(job);
        if (job === active && current === active) publishStatus(job);
        return true;
    }

    function retryLamps(job) {
        clearTimeout(job.lampTimer);
        job.lampTimer = null;
        if (!job.failedLamps.size || job.controller.signal.aborted) return;
        job.sum.retry?.();
        job.sumWork = true;
        wake();
    }

    function recover() {
        if (fallbackReason === 'failed') void rebuild(target, {retrying: true});
        if (active?.lampTimer) retryLamps(active);
        if (current !== active && current?.lampTimer) retryLamps(current);
    }

    function stepJob(job, still) {
        if (!job?.frameReady) return false;
        let changed = false;
        try {
            const now = performance.now();
            if (!job.presented) {
                // Only count consecutive animation frames. A sleeping screen
                // neither spends its budget nor loses the pending first picture.
                job.firstLightMs = (job.firstLightMs ?? 0) + (now - job.lastFrame <= 500 ? now - job.lastFrame : 0);
                job.lastFrame = now;
                if (job.firstLightMs > loadTimeout) { fallback('failed'); return true; }
            }
            applyLate(job);
            applyLight(job);
            if (job.dayWork && (!job.day.ready || job.day.busy || !job.sum.exactWaiting)) {
                // The sun cache's page work is already one page per frame and
                // entirely in house space, independent of the moving camera.
                job.dayWork = job.day.step({still: true});
            }
            if (job.sumWork) job.sumWork = job.sum.step({still: true, moving: !still});
            if (!checkLayers(job)) return true;
            if (!job.presented && job.skyState && job.day.ready && job.sum.settled) {
                // Retire the previous source masks before the new frame takes over.
                if (active !== job) release(active);
                active = job;
                job.presented = true;
                presentation++;
                retryAttempts = 0;
                clearTimeout(job.timer);
                publishStatus(job);
                changed = true;
            }
            if (job === active) syncPresentation(job);
            const due = now >= job.reflectionAt && (job.sum.settled || now >= job.reflectionDeadline);
            if (still && job.displayed && (job.reflectionWork || due)) {
                if (due) {
                    job.reflectionAt = Infinity;
                    job.reflectionDeadline = undefined;
                }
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

    function step({still}) {
        const replacing = active && current !== active;
        // Split frame time with the replacement. Keep the old scene's lamp
        // and clock changes working while its replacement is prepared.
        const changed = replacing && stepJob(active, false);
        return stepJob(current, still && !replacing) || changed;
    }

    const options = {signal: lifetime.signal};
    const modelsChanged = () => {
        for (const job of new Set([current, active])) {
            if (job) job.modelsDirty = job.lampSetDirty = true;
        }
    };
    scene.addEventListener?.(modelNotice, modelsChanged);
    events?.addEventListener('online', recover, options);
    visibility?.addEventListener('visibilitychange', () => {
        if (current) {
            current.lastFrame = undefined;
            armLoadTimeout(current);
        }
        if (!visibility.hidden) recover();
    }, options);
    renderer.domElement.addEventListener('webglcontextlost', event => {
        event.preventDefault();
        lost = true;
        clearTimeout(retryTimer);
        releaseAll();
    }, options);
    renderer.domElement.addEventListener('webglcontextrestored', () => {
        lost = false;
        restoreContext?.();
        void rebuild();
    }, options);

    return {
        rebuild, step, modelsChanged,
        light(next) { skyState = next; },
        evening(lamps) {
            eveningLamps = lamps;
            applyLamps(active);
            if (current !== active) applyLamps(current);
        },
        lamps(list, visible, factor = () => 1) {
            liveLamps = list; shown = visible; flicker = factor;
            applyLamps(active);
            if (current !== active) applyLamps(current);
        },
        beforeRender() {
            syncPresentation(active);
            if (!active?.displayed) return;
            active.frame.beforeRender();
            for (const frame of active.added) frame.beforeRender();
        },
        get displayed() { return displayed; },
        fresh: () => displayed ? active.memberLayers.keys() : null,
        presentationRevision: () => presentation,
        recover,
        stats() { return active?.displayed ? {frame: active.frame.stats(), sum: active.sum.stats(),
            daylight: active.day.stats(), reflections: active.reflections.stats()} : null; },
        status() {
            if (active) return {state: active.stale || active.failedLamps.size ? 'partial' : 'ready',
                key: active.manifest.key, ...(current !== active && {updating: true})};
            if (fallbackReason) return {state: 'low', step: fallbackReason};
            return {state: 'loading', step: current?.frameReady ? 'first light' : 'layout'};
        },
        clear() { target = null; clearTimeout(retryTimer); releaseAll(); writeStatus(''); },
        dispose() {
            lifetime.abort();
            scene.removeEventListener?.(modelNotice, modelsChanged);
            clearTimeout(retryTimer);
            releaseAll();
        },
    };
}
