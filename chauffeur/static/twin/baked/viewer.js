import {Vector3} from '../../vendor/three-r187/three.module.js';
import {CANDELA, FT} from '../twin_light_math.js';
import {roomAt} from '../twin_floors.js';
import {buildingGround} from '../twin_ground.js';
import {fillStrength} from '../bake/fixture_terms.js';
import {authoredBakeGeometry, lightingMaterialSource} from '../bake/source.js';
import {drawnBakedReceivers} from './layout.js';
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
import {expectsModelPoints} from './model_points.js';
import {inTransientBakeTree} from './scene_membership.js';
import {createReflections, LIGHT_DEBOUNCE_MS, MAX_LIGHT_WAIT_MS} from './reflections.js';
import {createBakedGlow, glowItems, wallsFor} from './glow.js';
import {sourceKey} from './source_key.js';

const defaults = {
    validateBaked, loadBakedAtlas, releaseBakedAtlas, loadPoints, createTileStore, createLightSum,
    lightSumSupported, createDaylight, daylightLook, createBakedFrame, createReflections, createBakedGlow, sourceKey,
    drawnBakedReceivers,
};
export const bakedStatus = {
    empty: 'There is no baked lighting for this house yet.',
    stale: 'The house has changed since its lighting was baked.',
    unsupported: 'This browser cannot draw baked lighting.',
    start: 'Baked lighting could not start, so this screen shows Low.',
    failed: 'The baked lighting files could not be loaded. The viewer will retry.',
    loading: 'Loading baked lighting…',
};
const zero = [0, 0, 0];
const modelNotice = 'twinfixturemodelsrebuilt';
const loadTimeout = 120000;
const retryDelay = attempt => Math.min(300000, 5000 * 2 ** Math.min(attempt, 6));
const sameValues = (left, right) => left?.every((value, i) => value === right[i]);
const sameRoom = (a, b) => a.building === b.building && a.level === b.level && a.room === b.room;
const receiverGeometry = mesh => (authoredBakeGeometry(mesh.geometry)?.geometry ?? mesh.geometry).attributes.position;

function bulbInRoom(plan, lamp, [x, y, z]) {
    const b = plan?.buildings?.find(row => row.id === lamp.building);
    const level = b?.levels?.find(row => row.id === lamp.level);
    if (!level || !lamp.room) return false;
    const [bx, by] = b.position ?? [0, 0];
    const dx = x / FT - bx, dy = -z / FT - by;
    const angle = (b.rotation ?? 0) * Math.PI / 180;
    const c = Math.cos(angle), s = Math.sin(angle);
    const point = [dx * c + dy * s, dy * c - dx * s];
    const height = y / FT - buildingGround(plan, b) - (b.base ?? 0);
    const floor = b.levels.filter(row => row.elevation <= height).reduce((top, row) =>
        !top || row.elevation > top.elevation ? row : top, null);
    return floor === level && height <= level.elevation + (level.ceiling || 8) &&
        roomAt(b, level.id, point)?.id === lamp.room;
}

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
    api, base, status, wake, restoreContext, showBaked = () => true, canRebind = () => true,
    onPresentation = () => {}, onLowFallback = () => {},
    events = globalThis.window, visibility = globalThis.document, modules = {}}) {
    const use = {...defaults, glowItems, ...modules};
    const lifetime = new AbortController();
    let current, active, target, skyState, liveLamps = [], eveningLamps = [], shown = () => false;
    let panelLamp = null;
    let topologyDirty = false, lowFallback = false, replacementTurn = true;
    let lost = false, resumeLoad, lastStatus, fallbackReason, presentation = 0, displayed = false, retryTimer, retryAttempts = 0;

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

    function setLowFallback(value) {
        if (value === lowFallback) return;
        lowFallback = value;
        presentation++;
        onLowFallback(value);
    }

    function receiverSnapshot(root) {
        return new Map(use.drawnBakedReceivers(root).map(mesh => {
            const material = lightingMaterialSource(mesh.material);
            const color = material?.color;
            return [mesh, [mesh.parent, receiverGeometry(mesh), material, material?.map, material?.alphaMap, color?.r, color?.g, color?.b]];
        }));
    }

    function sameReceivers(job, snapshot) {
        if (job.meshes.size !== snapshot.size) return false;
        for (const [mesh, attributes] of snapshot) if (!sameValues(job.meshes.get(mesh), attributes)) return false;
        return true;
    }

    function releaseAll() {
        if (current !== active) release(current);
        release(active);
        active = current = null;
        setDisplayed(false);
        setLowFallback(false);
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

    function fallback(job, reason) {
        if (job !== active && job !== current) return;
        const failedReplacement = !!active && job !== active;
        release(job);
        if (job === active) {
            active = null;
            setDisplayed(false);
            setLowFallback(false);
        }
        if (job === current) current = active;
        fallbackReason = current && !active ? null : reason;
        if (active) publishStatus(active);
        else writeStatus(current ? bakedStatus.loading : bakedStatus[reason]);
        if (fallbackReason && (reason === 'failed' || failedReplacement)) {
            clearTimeout(retryTimer);
            retryTimer = setTimeout(recover, retryDelay(retryAttempts++));
        }
        wake();
    }

    function armLoadTimeout(job) {
        clearTimeout(job.timer);
        if (lost || visibility?.hidden || job.frameReady) return;
        job.timer = setTimeout(() => { if (current === job) fallback(job, 'failed'); }, loadTimeout);
    }

    function waitForContext(signal) {
        if (!lost) return;
        return new Promise((resolve, reject) => {
            const abort = () => { resumeLoad = null; reject(signal.reason); };
            signal.addEventListener('abort', abort, {once:true});
            resumeLoad = () => {
                signal.removeEventListener('abort', abort);
                resolve();
            };
        });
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
            if (!lamp.position || !lamp.room || !sameRoom(row.marker, lamp)) continue;
            const distance = row.position?.distanceTo?.(lamp.position) ?? Infinity;
            if (distance < nearest) {
                nearest = distance;
                member = id;
            }
        }
        if (member || !lamp.position) return member;
        for (const layer of job.layersById.values()) {
            const members = sharedLightMembers(layer.lamp);
            for (const {position} of layer.glow?.bulbs ?? []) {
                if (!bulbInRoom(job.plan, lamp, position)) continue;
                const point = lamp.position;
                const distance = Math.hypot(point.x - position[0], point.y - position[1], point.z - position[2]);
                if (distance < nearest) {
                    nearest = distance;
                    member = members[0];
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
            const visible = shown(lamp);
            job.glow.update(lamp.key, lamp.rgb, visible ? lamp.intensity : 0);
            pickBakeTint(levels, id, lamp, visible, job.counts);
            const name = lamp.marker.name || lamp.marker.label || lamp.marker.entity_id || id;
            job.lampNames.set(id, name);
            if (!job.memberLayers.has(id)) job.missingLamps.set(id, name);
        }
        if (job.eveningList !== eveningLamps || job.eveningLiveList !== liveLamps) {
            job.eveningList = eveningLamps;
            job.eveningLiveList = liveLamps;
            job.evening = new Map();
            const emitters = new Map();
            for (const row of liveLamps) {
                if (!row.emitter || row.emitter.legacy) continue;
                const id = lampBakeId(row);
                if (!emitters.has(id)) emitters.set(id, []);
                emitters.get(id).push(row.emitter);
            }
            for (const lamp of eveningLamps) {
                const id = eveningMember(job, lamp);
                if (!id) continue;
                const fixture = emitters.get(id);
                // Divide the High area light's on-axis candela by the full-output layer's candela.
                const intensity = lamp.candela == null ? lamp.intensity :
                    lamp.candela / (fixture ? CANDELA * fillStrength({emitters: fixture}) : CANDELA);
                if (intensity > (job.evening.get(id)?.intensity ?? 0)) job.evening.set(id, {...lamp, intensity});
            }
        }
        for (const [id, lamp] of job.evening) levels.set(id, lamp);
        if (panelLamp) levels.set(panelLamp.id, {rgb:[255, 180, 100], intensity:panelLamp.intensity});
        let changed = false;
        for (const [id, members] of job.layers) {
            const tints = members.map(member => levels.get(member)).filter(tint => tint?.intensity > 0);
            const rgb = tintSum(tints).toArray();
            const glowLevel = job.failedLamps.has(job.lampFiles.get(id)) ? 0 : Math.max(0, ...rgb);
            const glowRGB = glowLevel ? rgb.map(value => value / glowLevel) : zero;
            job.glow.update(id, glowRGB, glowLevel);
            if (!sameValues(job.lampColors.get(id), rgb)) {
                job.lampColors.set(id, rgb);
                job.sum.setLamp(id, rgb);
                job.sumWork = true;
                changed = true;
            }
        }
        if (changed) requestReflections(job);
        if (job === active) publishStatus(job);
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
        if (!active) writeStatus(bakedStatus.loading);
        const {root, plan, site, kit, key} = next;
        const job = current = {root, plan, controller: new AbortController(), lampColors: new Map(),
            missingLamps: new Map(), lampNames: new Map(), failedLamps: new Set(), lampAttempts: 0,
            added: [], known: new WeakSet(), failedModels: new Set(), retriedModels: new WeakSet(),
            sumWork: true, reflectionWork: true, modelsDirty: true};
        const {signal} = job.controller;
        armLoadTimeout(job);
        let failure = 'failed';
        try {
            const snapshot = receiverSnapshot(root);
            if (active) setLowFallback(active.incomplete || !sameReceivers(active, snapshot));
            const response = await api(key ? `api/house/baked/${encodeURIComponent(key)}` : 'api/house/baked', {signal});
            signal.throwIfAborted();
            if (response.status === 404 && !key) return fallback(job, 'empty');
            if (!response.ok) throw new Error('The bake manifest could not be loaded.');
            const manifest = job.manifest = use.validateBaked(await response.json());
            signal.throwIfAborted();
            if (active?.manifest.key === manifest.key && active.root === root && sameReceivers(active, receiverSnapshot(root)) &&
                active.source === use.sourceKey(plan, site, kit)) {
                release(job);
                current = active;
                publishStatus(active);
                return;
            }
            if (!manifest.layout) return fallback(job, 'stale');
            const supported = use.lightSumSupported(renderer, manifest);
            if (supported === false || supported?.ok === false) return fallback(job, 'unsupported');
            await next.settled?.(signal);
            signal.throwIfAborted();
            job.meshes = receiverSnapshot(root);
            const [atlas, points] = await Promise.all([
                use.loadBakedAtlas(root, manifest.layout, {signal, api, withPieces, strict: true, isolated: true,
                    layoutData: active?.layoutData}),
                active?.manifest.key === manifest.key ? active.frameOptions.points : readPoints(manifest, signal),
            ]);
            signal.throwIfAborted();
            const matched = atlas?.matchedVertices || 0;
            const missing = atlas?.missing.reduce((sum, mesh) => sum + mesh.vertices, 0) || 0;
            if (!atlas?.source || !matched || missing > matched) return fallback(job, 'stale');
            if (atlas.pages !== manifest.pages || atlas.page !== manifest.page) return fallback(job, 'failed');
            job.layoutData = atlas.layoutData;
            job.source = use.sourceKey(plan, site, kit);
            job.incomplete = missing > 0;
            job.stale = job.incomplete || atlas.source !== job.source;
            job.baseIncomplete = job.incomplete;
            job.baseStale = job.stale;
            const lamps = manifest.layers.filter(layer => layer.kind === 'lamp');
            job.layersById = new Map(lamps.map(layer => [layer.id, layer]));
            job.lampFiles = new Map(lamps.map(layer => [layer.lamp, layer.id]));
            job.layers = new Map(lamps.map(layer => [layer.lamp, sharedLightMembers(layer.lamp)]));
            job.memberLayers = new Map([...job.layers].flatMap(([id, members]) => members.map(member => [member, id])));
            if (lost) await waitForContext(signal);
            signal.throwIfAborted();
            job.store = use.createTileStore({key: manifest.key, layers: manifest.layers, base});
            failure = 'start';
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
            if (job.frame.hasChangedModels?.()) job.incomplete = job.stale = true;
            clearTimeout(job.timer);
            for (const node of job.frame.sourceNodes?.() || []) job.known.add(node);
            job.frameReady = true;
            applyLamps(job);
            applyLight(job);
            wake();
        } catch (error) {
            if (signal.aborted) return;
            console.warn('Baked lighting:', error);
            fallback(job, failure);
        }
    }

    function refreshModelFallback(job) {
        for (const node of job.failedModels) {
            let attached = false;
            for (let owner = node; owner; owner = owner.parent) if (owner === scene) attached = true;
            if (!attached) {
                job.failedModels.delete(node);
                job.known.delete(node);
            }
        }
        const changed = job.frame.hasChangedModels?.() || job.added.some(frame => frame.hasChangedModels?.())
            || job.failedModels.size > 0;
        job.incomplete = job.baseIncomplete || changed;
        job.stale = job.baseStale || changed;
        if (job === active) {
            setLowFallback(job.incomplete || !sameReceivers(job, receiverSnapshot(job.root)));
            publishStatus(job);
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
        refreshModelFallback(job);
        job.dayWork = !job.day.settled;
        const nodes = new Set();
        scene.traverse?.(node => {
            if (!node.isMesh || node.material?.userData?.bakedFrame || job.known.has(node) || inTransientBakeTree(node)) return;
            job.known.add(node);
            nodes.add(node);
        });
        if (nodes.size) void addLateFrame(job, nodes);
    }

    async function addLateFrame(job, nodes) {
        let frame;
        job.loadingModels = true;
        try {
            frame = use.createBakedFrame({...job.frameOptions, modelNodes: nodes, presented: !!job.displayed});
            job.added.push(frame);
            await frame.apply();
            if (job.controller.signal.aborted) return;
            frame.setPresented(!!job.displayed);
            for (const node of nodes) job.failedModels.delete(node);
            if (frame.hasChangedModels?.()) {
                for (const node of frame.changedModelNodes?.() || []) job.failedModels.add(node);
            }
            if (!frame.sourceNodes().length) {
                frame.dispose();
                job.added.splice(job.added.indexOf(frame), 1);
            } else requestReflections(job);
        } catch (error) {
            if (job.controller.signal.aborted) return;
            if (frame) {
                frame.dispose();
                job.added.splice(job.added.indexOf(frame), 1);
            }
            for (const node of nodes) {
                if (expectsModelPoints(scene, node, job.manifest)) job.failedModels.add(node);
                if (!job.retriedModels.has(node)) {
                    job.retriedModels.add(node);
                    job.known.delete(node);
                    job.modelsDirty = true;
                }
            }
            console.warn('Baked model lighting:', error);
        } finally {
            job.loadingModels = false;
            if (!job.controller.signal.aborted) refreshModelFallback(job);
            if (!job.controller.signal.aborted) wake();
        }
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
            fallback(job, 'failed');
            return false;
        }
        let changed = false;
        for (const id of job.failedLamps) {
            const recovered = job.sum.layerRecovered?.(id) || (job.sum.settled && !failures.includes(id));
            if (recovered) changed = job.failedLamps.delete(id) || changed;
        }
        if (failures.length) {
            for (const id of failures) {
                if (job.failedLamps.has(id)) continue;
                job.failedLamps.add(id);
                changed = true;
            }
            job.lampTimer ??= setTimeout(() => retryLamps(job), retryDelay(job.lampAttempts++));
        } else if (!job.failedLamps.size) {
            clearTimeout(job.lampTimer);
            job.lampTimer = null;
            job.lampAttempts = 0;
        }
        if (changed) applyLamps(job);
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
        if (fallbackReason === 'failed' || (active && fallbackReason)) void rebuild(target, {retrying: true});
        if (active?.lampTimer) retryLamps(active);
        if (current !== active && current?.lampTimer) retryLamps(current);
    }

    function stepJob(job, still) {
        if (!job?.frameReady) return false;
        let changed = false;
        try {
            const now = performance.now();
            applyLate(job);
            if (job.lampSetDirty) applyLamps(job);
            applyLight(job);
            if (job.dayWork && (!job.day.ready || job.day.busy || !job.sum.exactWaiting)) {
                // The sun cache's page work is already one page per frame and
                // entirely in house space, independent of the moving camera.
                job.dayWork = job.day.step({still: true});
            }
            if (job.sumWork) job.sumWork = job.sum.step({still: true, moving: !still});
            if (!checkLayers(job)) return true;
            if (!job.presented) {
                const progress = (job.sum.progress ?? 0) + (job.day.progress ?? 0);
                // Count awake time since the last completed compute or read step.
                const elapsed = now - job.lastFrame;
                job.firstLightMs = progress !== job.progress ? 0 : (job.firstLightMs ?? 0) + (elapsed <= 500 ? elapsed : 0);
                job.lastFrame = now;
                job.progress = progress;
                if (job.firstLightMs > loadTimeout) { fallback(job, 'failed'); return true; }
            }
            if (!job.presented && job.skyState && job.day.ready && job.sum.settled) {
                // Retire the previous source masks before the new frame takes over.
                if (active !== job) release(active);
                active = job;
                job.presented = true;
                presentation++;
                const receiversChanged = !sameReceivers(job, receiverSnapshot(job.root));
                topologyDirty ||= receiversChanged;
                setLowFallback(job.incomplete || receiversChanged);
                retryAttempts = 0;
                clearTimeout(job.timer);
                publishStatus(job);
                changed = true;
            }
            if (job === active) syncPresentation(job);
            // A new resting view may expose stale places left outside the old
            // frustum. Probe once, without invalidating already fresh captures
            // or restarting the light debounce/deadline.
            if (still && job.displayed && job.reflectionViewDirty && job.sum.settled) {
                job.reflectionViewDirty = false;
                job.reflectionWork = true;
            }
            const due = now >= job.reflectionAt && (job.sum.settled || now >= job.reflectionDeadline);
            if (still && job.displayed && (job.reflectionWork || due)) {
                if (due) {
                    job.reflectionAt = Infinity;
                    job.reflectionDeadline = undefined;
                }
                const more = job.reflections.step({still});
                job.reflectionWork = Boolean(more);
                // Unfinished light can stop a capture part-way. Look again once it settles.
                if (!more && !job.sum.settled) job.reflectionViewDirty = true;
                changed ||= Boolean(more);
            }
            return changed || job.sumWork;
        } catch (error) {
            console.warn('Baked frame:', error);
            fallback(job, 'start');
            return true;
        }
    }

    function step({still}) {
        if (!still) viewChanged();
        if (!active || active === current) return stepJob(current, still);
        if (!current?.frameReady) return stepJob(active, still);
        const visibleWork = active.sumWork || active.dayWork || active.skyState !== skyState || active.modelsDirty || active.lampSetDirty;
        // A moving frame gets one compute slice. A still frame can spend its
        // larger slice on either job on its own turn.
        const visibleReflections = still && active.displayed && ((active.reflectionViewDirty && active.sum.settled) || active.reflectionWork
            || performance.now() >= active.reflectionAt);
        if (!visibleWork && !visibleReflections) return stepJob(current, still);
        replacementTurn = !replacementTurn;
        return stepJob(replacementTurn ? current : active, still && !replacementTurn);
    }

    const options = {signal: lifetime.signal};
    function viewChanged() {
        if (current) current.reflectionViewDirty = true;
        if (active) active.reflectionViewDirty = true;
    }
    const modelsChanged = () => {
        topologyDirty = true;
        viewChanged();
        if (current) current.modelsDirty = current.lampSetDirty = true;
        if (active) active.modelsDirty = active.lampSetDirty = true;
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
        if (current && current !== active && !current.store) {
            clearTimeout(current.timer);
            release(active);
            active = null;
            setDisplayed(false);
            setLowFallback(false);
            writeStatus(bakedStatus.loading);
        } else releaseAll();
    }, options);
    renderer.domElement.addEventListener('webglcontextrestored', () => {
        lost = false;
        restoreContext?.();
        if (current) {
            armLoadTimeout(current);
            resumeLoad?.();
            resumeLoad = null;
        } else void rebuild();
    }, options);

    return {
        rebuild, step, modelsChanged, viewChanged,
        fail(error) { console.warn('Baked frame:', error); fallback(active ?? current, 'start'); },
        light(next) { skyState = next; },
        evening(lamps) {
            eveningLamps = lamps;
            applyLamps(active);
            if (current !== active) applyLamps(current);
        },
        lamps(list, visible) {
            liveLamps = list; shown = visible;
            applyLamps(active);
            if (current !== active) applyLamps(current);
        },
        beforeRender() {
            try {
            if (topologyDirty) {
                topologyDirty = false;
                if (active) {
                    const changed = !sameReceivers(active, receiverSnapshot(active.root));
                    setLowFallback(active.incomplete || changed);
                    if (changed && current === active && target?.root === active.root && canRebind()) void rebuild(target);
                }
            }
            syncPresentation(active);
            if (!active?.displayed) return;
            active.frame.beforeRender();
            for (const frame of active.added) frame.beforeRender();
            } catch (error) {
                console.warn('Baked frame:', error);
                fallback(active ?? current, 'start');
            }
        },
        get displayed() { return displayed; },
        get needsLowLight() { return displayed && lowFallback; },
        fresh: () => displayed ? active.memberLayers.keys() : null,
        presentationRevision: () => presentation,
        recover,
        stats() { return active?.displayed ? {frame: active.frame.stats(), sum: active.sum.stats(),
            daylight: active.day.stats(), reflections: active.reflections.stats()} : null; },
        settled: () => Boolean(active && !active.sumWork && !active.dayWork && !active.reflectionWork
            && active.sum.settled && active.day.settled && active.reflections.settled),
        // Presentation only. The live list and HA's state are never changed.
        panelTestLamp(id) {
            if (!active?.memberLayers.has(id) || panelLamp) return null;
            const before = active.evening.get(id)?.intensity || liveLamps.find(l => lampBakeId(l) === id)?.intensity || 0;
            panelLamp = {id, intensity:before > .5 ? .25 : 1};
            const restore = () => {
                panelLamp = null; applyLamps(active);
                if (current !== active) applyLamps(current);
            };
            try {
                applyLamps(active);
                if (current !== active) applyLamps(current);
            } catch (error) {
                try { restore(); } catch { /* Keep the activation error. */ }
                throw error;
            }
            return restore;
        },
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
