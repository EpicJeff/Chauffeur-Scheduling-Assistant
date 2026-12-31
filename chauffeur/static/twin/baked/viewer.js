import {Color, SRGBColorSpace, Vector3} from '../../vendor/three-r187/three.module.js';
import {CANDELA, FT} from '../twin_light_math.js';
import {roomAt} from '../twin_floors.js';
import {buildingGround} from '../twin_ground.js';
import {fillStrength} from '../bake/fixture_terms.js';
import {authoredBakeGeometry, lightingMaterialSource} from '../bake/source.js';
import {drawnBakedReceivers} from './layout.js';
import {fixtureRotation, linePieces} from '../live/fixture_geometry.js';
import {bakeEmitterCounts, lampBakeId, pickBakeTint, sharedLightMembers} from '../bake/lamp_tints.js';
import {lampValues} from './lamp_values.js';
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
import {loadingPause, readLoadingBody} from '../loading_budget.js';
import {reflectionPlaceLimit} from '../twin_tiers.js';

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
const sameValues = (left, right) => !!left && !!right && left.length === right.length && left.every((value, i) => value === right[i]);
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

export function createBakedViewer({renderer, scene, camera, sky, cookSky, uncut, pieceVisibility, withPieces,
    api, base, status, wake, restoreContext, showBaked = () => true, canRebind = () => true,
    onPresentation = () => {}, onLowFallback = () => {}, onLightPresentation = () => {},
    events = globalThis.window, visibility = globalThis.document, modules = {}}) {
    const use = {...defaults, glowItems, ...modules};
    const placeLimit = reflectionPlaceLimit(new URLSearchParams(globalThis.window?.location?.search || ''), renderer?.getContext?.());
    const lifetime = new AbortController();
    let current, active, target, skyState, liveLamps = [], eveningLamps = [], shown = () => false, bulbLook = {};
    let panelLamp = null;
    let topologyDirty = false, lowFallback = false, replacementTurn = true;
    let lost = false, resumeLoad, lastStatus, fallbackReason, presentation = 0, displayed = false, retryTimer, retryAttempts = 0;
    let startRetryAttempts = 0;
    let checkAt = Infinity, checkAttempts = 0, lastAttempt, rejectedBinding, topologyObserved = false;
    let lightCoverAt, lightCoverChangedAt;
    let rebindAt = 0, rebindAttempts = 0, lastCoverage;
    let retainedInputs;
    let lightHold = null;

    function endLightHold(apply = false) {
        const held = lightHold;
        lightHold = null;
        if (apply && held) for (const call of held.values()) call();
    }

    function holdLight() {
        if (lifetime.signal.aborted || lost) throw new Error('Baked viewer is unavailable.');
        if (lightHold) throw new Error('Baked light is already held.');
        const held = lightHold = new Map();
        return () => { if (lightHold === held) endLightHold(true); };
    }

    function deferLight(key, call) {
        if (!lightHold) return false;
        // Keep the last call of each kind, in the order those calls arrived.
        lightHold.delete(key);
        lightHold.set(key, call);
        return true;
    }

    function light(next) {
        if (deferLight('light', () => light(next))) return;
        skyState = next;
        if (active?.presented && skyJump(active.skyState, next)) coverLight(true);
        if (lightCoverAt !== undefined) lightCoverChangedAt = performance.now();
    }

    function evening(lamps) {
        if (deferLight('evening', () => evening(lamps))) return;
        eveningLamps = lamps;
        applyLamps(active);
        if (current !== active) applyLamps(current);
    }

    function lamps(list, visible, look = {}) {
        if (deferLight('lamps', () => lamps(list, visible, look))) return;
        liveLamps = list; shown = visible; bulbLook = look;
        applyLamps(active);
        if (current !== active) applyLamps(current);
    }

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
        // Full-Low safety path: restore ALL source masks before changing lights
        // or exposure. Baked models and ground must never survive under Low's look.
        syncPresentation(active);
        onLowFallback(value || lightCoverAt !== undefined);
    }

    function coverLight(value) {
        if (value === (lightCoverAt !== undefined)) return;
        lightCoverAt = value ? performance.now() : undefined;
        if (value) lightCoverChangedAt = lightCoverAt;
        presentation++;
        syncPresentation(active);
        onLowFallback(value || lowFallback);
    }

    function meshSnapshot(nodes, models = false) {
        return new Map(nodes.map(mesh => {
            const material = lightingMaterialSource(mesh.material);
            const color = material?.color;
            const position = receiverGeometry(mesh), map = material?.map, alpha = material?.alphaMap;
            // The draw material retains these texture objects, including later
            // image uploads. Only copied geometry/material inputs need rebinding.
            return [mesh, [mesh.parent, models ? mesh.geometry : null, position, position?.array, pieceVisibility?.positionVersion?.(position) ?? position?.version, material,
                map, alpha,
                color?.r, color?.g, color?.b]];
        }));
    }

    function receiverSnapshot(root) { return meshSnapshot(use.drawnBakedReceivers(root)); }

    function modelSnapshot(manifest, receivers) {
        const nodes = [];
        scene.traverse?.(node => {
            if (node.isMesh && !receivers?.has(node) && !node.material?.userData?.bakedFrame && !node.material?.userData?.bakedGlow &&
                expectsModelPoints(scene, node, manifest)) nodes.push(node);
        });
        return meshSnapshot(nodes, true);
    }

    function sameReceivers(job, snapshot) {
        if (!job?.meshes) return false;
        if (job.meshes.size !== snapshot.size) return false;
        for (const [mesh, attributes] of snapshot) {
            const before = job.meshes.get(mesh);
            if (!sameValues(before, attributes)) return false;
        }
        return true;
    }

    function inputChanges(before, after, changed, nodes) {
        let shape = false, finish = false;
        const add = (key, node) => { changed[key] = (changed[key] ?? 0) + 1; nodes.add(node); };
        for (const [node, values] of before ?? []) {
            const next = after.get(node);
            if (!next) { add('gone', node); shape = true; continue; }
            if (values[0] !== next[0]) { add('parent', node); shape = true; }
            if (!sameValues(values.slice(1, 5), next.slice(1, 5))) { add('position', node); shape = true; }
            for (const [key, start, end] of [['material',5,6], ['map',6,7], ['alphaMap',7,8], ['colour',8,11]]) {
                if (!sameValues(values.slice(start, end), next.slice(start, end))) { add(key, node); finish = true; }
            }
        }
        for (const node of after.keys()) if (!before?.has(node)) { add('added', node); shape = true; }
        return {shape, finish};
    }

    function pieceName(node) {
        for (let owner = node; owner; owner = owner.parent) {
            const data = owner.userData;
            const name = owner.name || data?.pieceId || data?.itemId || data?.id || data?.modelFile || data?.asset || data?.model;
            if (typeof name === 'string' && name.trim()) return name;
        }
        return 'unnamed piece';
    }

    function receiverReport(job, snapshot) {
        const models = modelSnapshot(job.manifest, snapshot);
        job.modelInputsChanged = !sameReceivers({meshes:job.modelMeshes}, models);
        const frameNodes = [...(job.frame?.sourceNodes?.() ?? []), ...job.added.flatMap(frame => frame.sourceNodes?.() ?? [])];
        const attached = node => {
            for (let owner = node; owner; owner = owner.parent) if (owner === scene || owner === job.root) return true;
            return false;
        };
        const nodes = new Set([...snapshot.keys(), ...job.meshes.keys(), ...models.keys(), ...job.modelMeshes.keys(), ...frameNodes.filter(attached)]);
        const changed = {}, affected = new Set();
        const receivers = inputChanges(job.meshes, snapshot, changed, affected);
        inputChanges(job.modelMeshes, models, changed, affected);
        const modelNodes = [...(job.frame?.changedModelNodes?.() ?? []), ...job.failedModels,
            ...job.added.flatMap(frame => frame.changedModelNodes?.() ?? [])];
        for (const node of modelNodes) if (attached(node)) affected.add(node);
        // Missing rows refer to current receivers. Count them once even when
        // the same mesh also has changed inputs.
        const missing = job.missingReceivers ?? [];
        const missingNames = new Set(), unnamedMissing = [];
        for (const [index, row] of missing.entries()) {
            const node = job.missingReceiverNodes?.[index] ?? [...nodes].find(node => node.name === row.name && !missingNames.has(node));
            if (node) { affected.add(node); nodes.add(node); missingNames.add(node); }
            else unnamedMissing.push(row);
        }
        const names = [...affected].map(pieceName);
        names.push(...unnamedMissing.map(row => row.name || 'unnamed piece'));
        const totalPieces = Math.max(nodes.size, affected.size) + unnamedMissing.length;
        const totalVertices = [...nodes].reduce((n, mesh) => n + (receiverGeometry(mesh)?.count || 0), 0)
            || job.receiverVertices || 0;
        job.receiversChanged = receivers.shape;
        job.finishesChanged = receivers.finish;
        const fullLow = job.incomplete || job.receiversChanged;
        const vertices = [...affected].reduce((n, mesh) => n + (receiverGeometry(mesh)?.count || 0), 0)
            + unnamedMissing.reduce((n, row) => n + row.vertices, 0);
        job.details = {pieces:affected.size + unnamedMissing.length, totalPieces,
            vertices, totalVertices:Math.max(totalVertices, vertices), ...(Object.keys(changed).length && {changed}),
            names:[...new Set(names.map(name => String(name).replace(/[\x00-\x1f\x7f]/g, ' ').slice(0, 160)))].slice(0, 8), fullLow};
        if (job === active) setLowFallback(fullLow);
        return models;
    }

    function checkReceivers() {
        const binding = active ?? rejectedBinding;
        if (!binding || target?.root !== binding.root || lost) return;
        const now = performance.now();
        // Keep the pending change while plants, the yard or a replacement run.
        if (current !== active || !canRebind() || (topologyDirty && now < rebindAt)) {
            if (topologyDirty && !topologyObserved) {
                receiverReport(binding, receiverSnapshot(binding.root));
                topologyObserved = true;
                publishStatus(binding);
            }
            return;
        }
        if (!topologyDirty && now < checkAt) return;
        topologyDirty = false;
        const snapshot = receiverSnapshot(binding.root);
        receiverReport(binding, snapshot);
        if (binding.modelInputsChanged) { binding.modelsDirty = true; wake(); }
        const changedSinceTry = !sameReceivers(lastAttempt, snapshot);
        checkAt = now + retryDelay(checkAttempts++);
        if ((binding.baseIncomplete || binding.receiversChanged || binding.finishesChanged) && changedSinceTry) {
            if (now >= rebindAt) void rebuild(target, {retrying:true});
            else {
                topologyDirty = topologyObserved = true;
                checkAt = rebindAt;
            }
        }
        publishStatus(binding);
    }

    function bindingTried(job) {
        const improved = lastCoverage && (job.coverage.missing < lastCoverage.missing || job.coverage.matched > lastCoverage.matched);
        if (!job.details.fullLow || improved) rebindAttempts = 0;
        else rebindAttempts++;
        lastCoverage = job.coverage;
        rebindAt = job.details.fullLow ? performance.now() + retryDelay(Math.max(0, rebindAttempts - 1)) : 0;
        checkAt = performance.now() + retryDelay(0);
        checkAttempts = 0;
    }

    function skyJump(before, after) {
        const a = before?.look?.exposure, b = after?.look?.exposure;
        if (a > 0 && b > 0 && Math.max(a / b, b / a) > 1.5) return true;
        return ['sun', 'moon'].some(body => {
            const direction = state => state?.[body + 'Direction']?.toArray?.() ?? state?.[body + 'Direction'];
            const shines = state => direction(state)?.[1] > 0 && (body === 'sun'
                ? (state.look?.sunClear ?? state.look?.sun ?? 0) * (state.cloudTransmittance ?? 1)
                : state.look?.moon ?? 0) > .001;
            const u = direction(before), v = direction(after);
            return (shines(before) || shines(after)) && u && v && u.reduce((n, x, i) => n + x * v[i], 0) /
                (Math.hypot(...u) * Math.hypot(...v)) < Math.cos(10 * Math.PI / 180);
        });
    }

    function releaseAll() {
        if (current !== active) release(current);
        release(active);
        active = current = null;
        retainedInputs = null;
        lastAttempt = null;
        rejectedBinding = null;
        checkAt = Infinity;
        rebindAt = rebindAttempts = checkAttempts = 0;
        lastCoverage = null;
        topologyObserved = false;
        topologyDirty = false;
        coverLight(false);
        setDisplayed(false);
        setLowFallback(false);
    }

    function publishStatus(job) {
        const warning = [...job.missingLamps.values()];
        const failed = [...job.failedLamps].map(id => {
            const layer = job.layersById.get(id);
            return sharedLightMembers(layer.lamp).map(member => job.lampNames.get(member) ?? member).join(', ');
        });
        if (job.incomplete || job.receiversChanged) return writeStatus('Some pieces do not match the baked lighting, so this screen shows Low.');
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
        if (!job || lifetime.signal.aborted || job !== active && job !== current) return;
        if (lost) {
            release(job);
            if (job === current) current = null;
            if (job === active) active = null;
            return;
        }
        const failedReplacement = !!active && job !== active;
        release(job);
        if (job === active) {
            active = null;
            setDisplayed(false);
            setLowFallback(false);
            coverLight(false);
        }
        if (job === current) current = active;
        if (!active && reason !== 'stale' && reason !== 'failed') rejectedBinding = null;
        fallbackReason = current && !active ? null : reason;
        if (active) publishStatus(active);
        else writeStatus(current ? bakedStatus.loading : bakedStatus[reason]);
        clearTimeout(retryTimer); retryTimer = null;
        if (failedReplacement && active.finishesChanged && !active.details.fullLow) {
            const delay = retryDelay(retryAttempts++);
            rebindAt = performance.now() + delay;
            retryTimer = setTimeout(() => {
                retryTimer = null;
                if (!lost && !lifetime.signal.aborted && target) void rebuild(target, {retrying:true});
            }, delay);
        } else if (fallbackReason && reason === 'start' && startRetryAttempts < 2) {
            retryTimer = setTimeout(() => {
                retryTimer = null;
                if (!lost && !lifetime.signal.aborted && target && fallbackReason === 'start') void rebuild(target, {retrying:true});
            }, [10000, 60000][startRetryAttempts++]);
        } else if (fallbackReason && reason !== 'start' && reason !== 'unsupported' && (reason === 'failed' || failedReplacement)) {
            retryTimer = setTimeout(() => { retryTimer = null; recover(); }, retryDelay(retryAttempts++));
        }
        // A rejected binding is checked for repaired geometry on later frames.
        const geometryRetry = rejectedBinding && checkAt !== Infinity;
        if (!active && !current && !retryTimer && !geometryRetry) retainedInputs = null;
        wake();
    }

    function armLoadTimeout(job) {
        clearTimeout(job.timer);
        if (lost || visibility?.hidden || job.presented) return;
        job.lastProgress ??= performance.now();
        const remaining = loadTimeout - (performance.now() - job.lastProgress);
        job.timer = setTimeout(() => {
            if (current !== job || job.controller.signal.aborted) return;
            if (performance.now() - job.lastProgress >= loadTimeout) fallback(job, 'failed');
            else armLoadTimeout(job);
        }, Math.max(0, remaining));
    }

    function loadProgress(job) {
        if (!job.controller.signal.aborted) job.lastProgress = performance.now();
    }

    function lightProgress(job) {
        job.sumSettledOnce ||= job.sum.settled;
        const sumDone = job.sumSettledOnce && !(job.day.ready && job.day.settled);
        return [sumDone ? 'done' : job.sum.progress ?? 0, job.day.progress ?? 0,
            sumDone ? true : job.sum.settled, job.day.ready, job.day.settled].join(':');
    }

    function noteLightProgress(job) {
        if (!job.sum || !job.day) return;
        const progress = lightProgress(job);
        if (progress !== job.progress) loadProgress(job);
        job.progress = progress;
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
        job.cookLook = look;
        job.frame.setLight(look);
        for (const frame of job.added) frame.setLight(look);
        look.apply(job.sum, job.day);
        requestReflections(job);
        job.dayWork = !job.day.settled;
        job.sumWork = true;
        if (job === active) onLightPresentation();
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
            const items = [...liveLamps.flatMap(lamp => bulbs(lamp, job.manifest, job.memberLayers.get(lampBakeId(lamp)))),
                ...use.glowItems(job.manifest)];
            job.glow.setLamps(items);
            // Read-only cook ledger: leave the exact live call and its inputs alone.
            const plain = value => value?.toArray ? value.toArray() : Array.isArray(value) ? value.map(plain)
                : value && typeof value === 'object' ? Object.fromEntries(Object.entries(value).map(([k,v]) => [k,plain(v)])) : value;
            job.cookGlowItems = plain(items);
            job.counts = bakeEmitterCounts(liveLamps);
        }
        const levels = new Map();
        job.cookBulbs = [];
        job.cookFixtures = {};
        job.missingLamps.clear();
        for (const lamp of liveLamps) {
            const id = lampBakeId(lamp);
            if (!id) continue;
            const visible = shown(lamp);
            job.glow.update(lamp.key, lamp.rgb, visible ? lamp.intensity : 0);
            const rgb = lamp.rgb?.isColor ? lamp.rgb.toArray() : [...(lamp.rgb ?? [255,241,201])];
            const level = visible ? lamp.intensity : 0, on = level > 0;
            job.cookBulbs.push({key:lamp.key, layer:job.memberLayers.get(id) ?? null, on, rgb, level,
                onRgb:on ? [...rgb] : [255,241,201], onLevel:on ? level : 1});
            job.cookFixtures[lamp.key] = [lamp.emitter?.fixture_id, lamp.emitter?.model_fixture_id].filter(Boolean);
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
            const {rgb, glow: {rgb: glowRGB, level: glowLevel}} = lampValues(tints, job.failedLamps.has(job.lampFiles.get(id)));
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

    async function readPoints(manifest, signal, progress) {
        if (!manifest.points) return new Map();
        const response = await api(`api/house/baked/${encodeURIComponent(manifest.key)}/points.bin`, {signal});
        progress();
        if (!response.ok) throw new Error('The model points could not be loaded.');
        const bytes = await readLoadingBody(response, {signal, progress});
        progress();
        const points = await use.loadPoints(bytes, {raw: manifest.points.raw, signal});
        progress();
        return points;
    }

    async function rebuild(next = target, {retrying = false} = {}) {
        clearTimeout(retryTimer);
        retryTimer = null;
        if (!retrying) retryAttempts = 0;
        target = next;
        const previous = current;
        current = null;
        if (rejectedBinding?.root !== next?.root) rejectedBinding = null;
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
        const progress = () => loadProgress(job);
        job.pause = loadingPause({signal, onProgress:progress});
        armLoadTimeout(job);
        let failure = 'failed';
        try {
            const snapshot = receiverSnapshot(root);
            if (active) receiverReport(active, snapshot);
            const response = await api(key ? `api/house/baked/${encodeURIComponent(key)}` : 'api/house/baked', {signal});
            progress();
            signal.throwIfAborted();
            if (response.status === 404 && !key) return fallback(job, 'empty');
            if (!response.ok) throw new Error('The bake manifest could not be loaded.');
            const manifest = job.manifest = use.validateBaked(await response.json());
            progress();
            signal.throwIfAborted();
            const receivers = receiverSnapshot(root);
            if (active?.manifest.key === manifest.key && active.manifest.layout === manifest.layout && !active.details.fullLow) {
                const changes = inputChanges(active.meshes, receivers, {}, new Set());
                job.finishRefresh = changes.finish && !changes.shape;
            }
            if (active?.manifest.key === manifest.key && active.manifest.layout === manifest.layout && active.root === root && sameReceivers(active, receivers) &&
                sameReceivers({meshes:active.modelMeshes}, modelSnapshot(manifest, receivers)) &&
                !active.incomplete && active.source === use.sourceKey(plan, site, kit)) {
                release(job);
                current = active;
                publishStatus(active);
                return;
            }
            if (!manifest.layout) return fallback(job, 'stale');
            const supported = use.lightSumSupported(renderer, manifest);
            if (supported === false || supported?.ok === false) return fallback(job, 'unsupported');
            await next.settled?.(signal);
            progress();
            signal.throwIfAborted();
            job.meshes = receiverSnapshot(root);
            job.modelMeshes = modelSnapshot(manifest, job.meshes);
            lastAttempt = {meshes: job.meshes};
            if (retainedInputs?.key !== manifest.key || retainedInputs.layout !== manifest.layout) {
                retainedInputs = {key:manifest.key, layout:manifest.layout};
            }
            const inputs = retainedInputs;
            const binding = active?.manifest.key === manifest.key && active.manifest.layout === manifest.layout && active.root === root ? active : null;
            const reuseReceiver = (mesh, identity) => identity && binding?.receiverIdentities?.get(mesh) === identity
                ? binding.frameOptions.receivers?.get(mesh) : null;
            const [atlas, points] = await Promise.all([
                use.loadBakedAtlas(root, manifest.layout, {signal, api, withPieces, strict: true, isolated: true,
                    reuseReceiver, pause:job.pause, onProgress:progress, layoutData:inputs.layoutData ?? active?.layoutData})
                    .then(atlas => { signal.throwIfAborted(); inputs.layoutData = atlas?.layoutData; progress(); return atlas; }),
                Promise.resolve(inputs.points ?? (active?.manifest.key === manifest.key ? active.frameOptions.points : readPoints(manifest, signal, progress)))
                    .then(points => { signal.throwIfAborted(); inputs.points = points; progress(); return points; }),
            ]);
            signal.throwIfAborted();
            job.missingReceiverNodes = atlas?.missingNodes;
            const matched = atlas?.matchedVertices || 0;
            const missing = atlas?.missing.reduce((sum, mesh) => sum + mesh.vertices, 0) || 0;
            job.coverage = {matched, missing};
            if (!atlas?.source) return fallback(job, 'stale');
            if (job.finishRefresh && missing) return fallback(job, 'stale');
            if (!matched || missing > matched) {
                job.incomplete = true;
                job.missingReceivers = atlas.missing;
                job.receiverVertices = matched + missing;
                receiverReport(job, receiverSnapshot(root));
                bindingTried(job);
                if (!active) rejectedBinding = job;
                checkAt = performance.now() + retryDelay(0);
                return fallback(job, 'stale');
            }
            if (atlas.pages !== manifest.pages || atlas.page !== manifest.page) return fallback(job, 'failed');
            job.receiverIdentities = atlas.receiverIdentities;
            job.layoutData = atlas.layoutData;
            job.missingReceivers = atlas.missing;
            job.receiverVertices = matched + missing;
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
                onChange() { job.sumWork = true; noteLightProgress(job); }});
            job.progress = lightProgress(job);
            job.glow = use.createBakedGlow({renderer, scene, camera: camera()});
            job.reflections = use.createReflections({renderer, scene, plan, sum: job.sum, camera: camera(), sky, uncut, placeLimit});
            const sourceMasks = new Map([...(active?.frame.sourceMasks?.() ?? []),
                ...(active?.added.flatMap(frame => frame.sourceMasks?.() ?? []) ?? [])]);
            job.frameOptions = {renderer, scene, plan, manifest, sum: job.sum, points, pieceVisibility, camera: camera(), sourceMasks,
                receivers: atlas.receivers};
            job.frame = use.createBakedFrame({...job.frameOptions, presented: false, daylight: job.day,
                reflections: job.reflections, glow: job.glow});
            job.reflections.apply(job.frame);
            job.modelMeshes = modelSnapshot(manifest, job.meshes);
            await job.frame.apply({pause:job.pause});
            progress();
            signal.throwIfAborted();
            if (!job.frame.hasState()) throw new Error('The baked frame was not prepared.');
            if (job.frame.hasChangedModels?.()) job.incomplete = job.stale = true;
            if (job.finishRefresh && job.incomplete) return fallback(job, 'stale');
            for (const node of job.frame.sourceNodes?.() || []) job.known.add(node);
            job.frameReady = true;
            job.modelWaitAt = performance.now();
            receiverReport(job, receiverSnapshot(root));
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
        for (const node of job.modelMeshes.keys()) {
            let attached = false;
            for (let owner = node; owner; owner = owner.parent) if (owner === scene) attached = true;
            if (!attached) job.modelMeshes.delete(node);
        }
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
            receiverReport(job, receiverSnapshot(job.root));
            publishStatus(job);
        }
    }

    function applyLate(job) {
        if (!job.modelsDirty || job.loadingModels) return;
        job.modelsDirty = false;
        const snapshot = modelSnapshot(job.manifest, job.meshes);
        const retiring = new Set([...job.modelMeshes].filter(([node, values]) =>
            !sameValues(values, snapshot.get(node))).map(([node]) => node));
        // A replacement can arrive during the asynchronous first frame build.
        // Its new identity may already be in sourceNodes, but has no accepted inputs.
        for (const node of snapshot.keys()) if (job.known.has(node) && !job.modelMeshes.has(node)) retiring.add(node);
        if (retiring.size) {
            for (const frame of [job.frame, ...job.added]) frame.removeModels?.(retiring);
            for (const node of retiring) {
                job.modelMeshes.delete(node);
                job.known.delete(node);
                job.failedModels.delete(node);
                job.retriedModels.delete(node);
            }
            requestReflections(job);
        }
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
            if (!node.isMesh || node.material?.userData?.bakedFrame || node.material?.userData?.bakedGlow || job.known.has(node) || inTransientBakeTree(node)) return;
            job.known.add(node);
            nodes.add(node);
        });
        if (nodes.size) void addLateFrame(job, nodes);
    }

    async function addLateFrame(job, nodes) {
        let frame;
        const inputs = meshSnapshot([...nodes], true);
        job.loadingModels = true;
        try {
            frame = use.createBakedFrame({...job.frameOptions, modelNodes: nodes, presented: !!job.drawBaked});
            job.added.push(frame);
            await frame.apply({pause:job.pause});
            if (job.controller.signal.aborted) return;
            frame.setPresented(!!job.drawBaked);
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
            if (!job.controller.signal.aborted) {
                // Remember failed attempts too: unchanged failures retry once,
                // rather than being mistaken for a newly arrived model forever.
                const snapshot = modelSnapshot(job.manifest, job.meshes);
                for (const node of nodes) if (snapshot.has(node)) job.modelMeshes.set(node, inputs.get(node));
                if (!sameReceivers({meshes:job.modelMeshes}, snapshot)) job.modelsDirty = true;
            }
            if (!job.controller.signal.aborted) refreshModelFallback(job);
            if (!job.controller.signal.aborted) wake();
        }
    }

    function syncPresentation(job) {
        if (!job?.presented) return;
        const displayed = showBaked();
        const drawBaked = displayed && !lowFallback && lightCoverAt === undefined;
        if (displayed === job.displayed && drawBaked === job.drawBaked) return;
        job.displayed = displayed;
        job.drawBaked = drawBaked;
        job.frame.setPresented(drawBaked);
        for (const frame of job.added) frame.setPresented(drawBaked);
        setDisplayed(displayed);
        job.reflectionWork = drawBaked;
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
        if (lost || lifetime.signal.aborted || !target) return;
        if (fallbackReason === 'failed' || (active && fallbackReason && !['start', 'unsupported'].includes(fallbackReason)))
            void rebuild(target, {retrying: true});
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
                noteLightProgress(job);
                if (!lost && !visibility?.hidden && now - job.lastProgress >= loadTimeout) { fallback(job, 'failed'); return true; }
            }
            if (!job.presented && job.skyState && job.day.ready && job.day.settled && job.sum.settled &&
                (!(job.loadingModels || job.modelsDirty || job.root.userData?.pendingOpeningModels) || now - job.modelWaitAt >= 10000)) {
                // Retire the previous source masks before the new frame takes over.
                if (active !== job) release(active);
                active = job;
                rejectedBinding = null;
                job.presented = true;
                presentation++;
                topologyDirty = true;
                receiverReport(job, receiverSnapshot(job.root));
                bindingTried(job);
                retryAttempts = 0;
                clearTimeout(job.timer);
                publishStatus(job);
                changed = true;
            }
            if (job === active) {
                const lightReady = job.day.ready && job.day.settled && job.sum.settled;
                if (lightCoverAt !== undefined && (lightReady && now - lightCoverChangedAt >= LIGHT_DEBOUNCE_MS || now - lightCoverAt >= 10000)) {
                    coverLight(false);
                    changed = true;
                }
                syncPresentation(job);
                if (changed) onLightPresentation();
            }
            // A new resting view may expose stale places left outside the old
            // frustum. Probe once, without invalidating already fresh captures
            // or restarting the light debounce/deadline.
            if (still && job.drawBaked && job.reflectionViewDirty && job.sum.settled) {
                job.reflectionViewDirty = false;
                job.reflections.viewChanged?.();
                job.reflectionWork = true;
            }
            const due = now >= job.reflectionAt && (job.sum.settled || now >= job.reflectionDeadline);
            if (still && job.drawBaked && (job.reflectionWork || due)) {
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
            return changed || job.sumWork || job.dayWork || job.loadingModels || job.modelsDirty || lightCoverAt !== undefined ||
                (!job.presented && job.root.userData?.pendingOpeningModels && now - job.modelWaitAt < 10000);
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
        const visibleReflections = still && active.drawBaked && ((active.reflectionViewDirty && active.sum.settled) || active.reflectionWork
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
        topologyObserved = false;
        viewChanged();
        if (current) current.modelsDirty = current.lampSetDirty = true;
        if (active) active.modelsDirty = active.lampSetDirty = true;
    };
    scene.addEventListener?.(modelNotice, modelsChanged);
    events?.addEventListener('online', recover, options);
    visibility?.addEventListener('visibilitychange', () => {
        if (current) {
            current.lastProgress = performance.now();
            armLoadTimeout(current);
        }
        if (!visibility.hidden) recover();
    }, options);
    renderer.domElement.addEventListener('webglcontextlost', event => {
        event.preventDefault();
        lost = true;
        clearTimeout(retryTimer); retryTimer = null;
        if (current && current !== active && !current.store) {
            clearTimeout(current.timer);
            release(active);
            active = null;
            setDisplayed(false);
            setLowFallback(false);
            writeStatus(bakedStatus.loading);
        } else releaseAll();
        endLightHold(true); // The newest lamps and sky are what comes back.
    }, options);
    renderer.domElement.addEventListener('webglcontextrestored', () => {
        lost = false;
        restoreContext?.();
        if (current) {
            current.lastProgress = performance.now();
            armLoadTimeout(current);
            resumeLoad?.();
            resumeLoad = null;
        } else void rebuild();
    }, options);

    return {
        rebuild, step, modelsChanged, viewChanged,
        cookSource() {
            const job = active;
            if (!job?.drawBaked || lightCoverAt !== undefined || job.sumWork || job.dayWork || job.modelsDirty || job.loadingModels
                || !job.day.ready || !job.day.settled || !job.sum.settled || job.reflectionWork || !job.reflections.settled) return null;
            const frames = [job.frame, ...job.added], snapshots = frames.map(frame => frame.cookSource());
            if (snapshots.some(frame => !frame)) return null;
            const round = job.manifest.round ?? target?.round ?? 0;
            const lightState = job.skyState, presentationAtCook = presentation;
            const frame = snapshots[0];
            return {frame, frames: snapshots, baked: job.manifest.key, round,
                manifest: job.manifest, sum: job.sum, day: job.day, reflections: job.reflections,
                look: job.cookLook,
                lamps: [...job.layers].map(([id, members]) => {
                    const rgb = [...(job.lampColors.get(id) ?? zero)];
                    const on = rgb.some(value => value > 0);
                    const value = lampValues([], job.failedLamps.has(job.lampFiles.get(id)), rgb);
                    return {id, members: [...members], name: members.map(member => job.lampNames.get(member) ?? member).join(', '),
                        on, rgb, onRgb: on ? [...rgb] : lampValues(members.map(() => ({rgb:[255,241,201], intensity:1}))).rgb, glow:value.glow};
                }),
                time: null,
                glow: job.glow, glowState: structuredClone({items:job.cookGlowItems ?? [], bulbs:job.cookBulbs ?? []}),
                // Which fixtures a bulb lights: a lamp model can have its own id.
                fixtures: structuredClone(job.cookFixtures ?? {}),
                // The small glowing shapes of lamps, on or off. Asked again for each
                // view: a lamp on a hidden floor has none. rgb is what an unlit one shows once on.
                bulbShapes: () => liveLamps.filter(lamp => lamp.bulb && !lamp.objectSource?.fire && !lamp.emitter?.fire_pit).map(lamp => {
                    const saved = job.cookBulbs?.find(bulb => bulb.key === lamp.key);
                    const colour = new Color().setRGB(...(lamp.intensity > 0 ? lamp.rgb : [255,241,201]).map(v => v / 255), SRGBColorSpace)
                        .multiplyScalar((bulbLook.gain ?? 1) * (lamp.glow && lamp.intensity > 0 ? lamp.intensity : 1));
                    return {node:lamp.bulb, key:lamp.key, layer:saved?.layer ?? null, placed:bulbLook.placed?.(lamp) ?? true, rgb:colour.toArray()};
                }),
                sky: cookSky?.() ?? sky?.() ?? scene.background, lightState, scene, renderer,
                beforeRender() { for (const frame of frames) frame.beforeRender(); },
                current: () => active === job && job.drawBaked && lightCoverAt === undefined
                    && job.skyState === lightState && presentation === presentationAtCook
                    && frames.length === 1 + job.added.length
                    && frames.every((frame, i) => frame === [job.frame, ...job.added][i]
                        && frame.cookSource()?.identity === snapshots[i].identity && (snapshots[i].current?.() ?? true))};
        },
        fail(error) { console.warn('Baked frame:', error); fallback(active ?? current, 'start'); },
        holdLight, light, evening, lamps,
        beforeRender() {
            try {
            checkReceivers();
            syncPresentation(active);
            if (!active?.drawBaked) return;
            active.frame.beforeRender();
            for (const frame of active.added) frame.beforeRender();
            } catch (error) {
                console.warn('Baked frame:', error);
                fallback(active ?? current, 'start');
            }
        },
        get displayed() { return displayed; },
        get needsLowLight() { return displayed && (lowFallback || lightCoverAt !== undefined); },
        get shownLook() { return active?.drawBaked ? active.skyState?.look : null; },
        get shownSky() { return active?.drawBaked ? active.skyState : null; },
        fresh: () => active?.drawBaked ? active.memberLayers.keys() : null,
        presentationRevision: () => presentation,
        recover,
        stats() { return active?.displayed ? {frame: active.frame.stats(), sum: active.sum.stats(),
            daylight: active.day.stats(), reflections: active.reflections.stats()} : null; },
        settled: () => Boolean(active && lightCoverAt === undefined && !active.sumWork && !active.dayWork && !active.loadingModels && !active.modelsDirty
            && active.sum.settled && active.day.settled && (!active.drawBaked || !active.reflectionWork && active.reflections.settled)
            || rejectedBinding && !current),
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
            if (active) {
                const reason = active.receiversChanged ? 'receivers-changed' : active.baseIncomplete ? 'receivers-missing' :
                    active.incomplete ? 'models-missing' : active.failedLamps.size ? 'lamp-load-failed' :
                    active.missingLamps.size ? 'lamps-missing' : active.stale ? 'source-changed' : null;
                return {state: reason ? 'partial' : 'ready', key: active.manifest.key,
                    ...active.details, ...(reason && {reason}),
                    tryingAgain: !!(topologyDirty || current !== active || retryTimer || active.lampTimer || active.root.userData?.pendingOpeningModels),
                    ...(current !== active || lightCoverAt !== undefined || active.loadingModels || active.modelsDirty || active.modelInputsChanged ? {updating: true} : {}),
                    ...(lightCoverAt !== undefined && {lightCover:true})};
            }
            if (rejectedBinding) return {state:'partial', reason:'receivers-missing',
                ...rejectedBinding.details, tryingAgain:!!(topologyDirty || current || retryTimer || rejectedBinding.root.userData?.pendingOpeningModels), ...(current && {updating:true})};
            if (fallbackReason) return {state: 'low', step: fallbackReason, tryingAgain:!!retryTimer};
            return {state: 'loading', step: current?.frameReady ? 'first light' : 'layout',
                tryingAgain: !!current?.root.userData?.pendingOpeningModels};
        },
        clear() { target = null; clearTimeout(retryTimer); retryTimer = null; fallbackReason = null; releaseAll(); endLightHold(true); writeStatus(''); },
        dispose() {
            endLightHold();
            lifetime.abort();
            scene.removeEventListener?.(modelNotice, modelsChanged);
            target = null; clearTimeout(retryTimer); retryTimer = null;
            releaseAll();
        },
    };
}
