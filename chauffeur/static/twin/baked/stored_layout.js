import {BufferAttribute, BufferGeometry} from '../../vendor/three-r187/three.module.js';
import {decodeAtlas, encodeAtlas, geometryData, geometryFrom} from '../bake/atlas_transport.js';
import {fingerprint} from '../bake/geometry_key.js';
import {authoredBakeGeometry, bakeAuthoredMaterial, replaceBakeGeometry, withBakeGeometryReplacement} from '../bake/source.js';
import {BAKED_ROOM, drawnBakedReceivers} from './layout.js';
import {loadingPause, readLoadingBody} from '../loading_budget.js';

const VERSION = 1;
const fields = {uv3: 2, lmRoom: 1, lmLightPage: 1};
const hexKey = /^[0-9a-f]{32}$/;
const shapes = new WeakMap(), warned = new Set();
let cached;

function address(key) {
    if (typeof key !== 'string' || !hexKey.test(key)) throw new TypeError('Invalid finished light layout key.');
    return 'api/house/atlases/baked-' + key;
}

function receiverShape({geometry, ranges}) {
    const hash = fingerprint(), {userData: data} = geometry;
    hash.add(JSON.stringify([data.bakeHeightfield, data.bakeTerrainStep, data.gutterFaceRanges, ranges, geometry.name]));
    // A replacement also carries base UVs and other interpolated attributes.
    const attributes = Object.keys(geometry.attributes).filter(name => !Object.hasOwn(fields, name)).sort();
    for (const name of attributes) {
        const attr = geometry.attributes[name], array = attr.array;
        hash.add(JSON.stringify([name, attr.itemSize, attr.normalized, array.constructor.name, array.length]));
        hash.add(array);
    }
    if (geometry.index) {
        const array = geometry.index.array;
        hash.add(JSON.stringify(['index', array.constructor.name, array.length]));
        hash.add(array);
    }
    return {key: hash.key(), vertices: geometry.attributes.position.count};
}

function rememberedShape(mesh) {
    return shapes.get(mesh.geometry);
}

export function trackBakedGeometry(root, run) {
    return withBakeGeometryReplacement((mesh, geometry, authored) => {
        for (let node = mesh; node; node = node.parent) {
            if (node !== root) continue;
            shapes.set(geometry, rememberedShape(mesh) ?? receiverShape(authored));
            break;
        }
    }, run);
}

function identity(mesh, root, shape, finish = true) {
    const hash = fingerprint(), path = [], owner = mesh.userData;
    for (let node = mesh; node; node = node.parent) {
        path.push([node.name, node.userData.buildingId, node.userData.viewingWalls]);
        if (node === root) break;
    }
    hash.add(JSON.stringify([path, mesh.matrixWorld.elements, finish ? (bakeAuthoredMaterial(root, mesh) ?? mesh.material).name : null,
        owner.yardPart, owner.buildingId, owner.pieceId, owner.kind, owner.bakePart ?? owner.part, shape.key]));
    return hash.key();
}

export async function captureBakedReceivers(root, {signal, withPieces, pause = loadingPause({signal})} = {}) {
    const groups = new Map();
    const capture = mesh => {
        const {geometry} = mesh;
        const authored = authoredBakeGeometry(geometry);
        const remembered = rememberedShape(mesh);
        const shape = remembered ?? receiverShape(authored ??
            {geometry, ranges: geometry.userData.snapRanges ?? mesh.userData.snapRanges});
        const id = identity(mesh, root, shape);
        if (!groups.has(id)) groups.set(id, []);
        const unmaskedShape = withPieces && (remembered || authored)
            ? receiverShape({geometry, ranges: geometry.userData.snapRanges ?? mesh.userData.snapRanges})
            : null;
        const reuseShape = unmaskedShape ?? (remembered ? receiverShape(authored ??
            {geometry, ranges: geometry.userData.snapRanges ?? mesh.userData.snapRanges}) : shape);
        const reuseKey = identity(mesh, root, reuseShape, false);
        groups.get(id).push({mesh, geometry, authored, remembered, shape, unmaskedShape, reuseKey});
    };
    if (withPieces) {
        // The hide masks can replace the geometry as well as collapsing
        // positions. Never leave the cutaway restored across a yield.
        withPieces(() => { for (const mesh of drawnBakedReceivers(root)) capture(mesh); });
    } else for (const mesh of drawnBakedReceivers(root)) {
        await pause();
        capture(mesh);
    }
    return groups;
}

const sameArray = (a, b) => a === b || !!a && !!b && a.constructor === b.constructor && a.length === b.length &&
    a.every((value, i) => Object.is(value, b[i]));

function sameRecord(a, b) {
    if (Object.is(a, b)) return true;
    if (!a || !b || typeof a !== 'object' || typeof b !== 'object') return false;
    if (ArrayBuffer.isView(a)) return sameArray(a, b);
    const keys = Object.keys(a);
    return keys.length === Object.keys(b).length && keys.every(key => Object.hasOwn(b, key) && sameRecord(a[key], b[key]));
}

function sameGeometry(before, after) {
    if (before === after) return true;
    const names = geometry => Object.keys(geometry.attributes).filter(name => !Object.hasOwn(fields, name));
    return before.name === after.name && sameArray(before.index?.array, after.index?.array) &&
        JSON.stringify(before.userData) === JSON.stringify(after.userData) && names(before).length === names(after).length &&
        names(before).every(name => {
            const left = before.attributes[name], right = after.attributes[name];
            return left.itemSize === right?.itemSize && left.normalized === right.normalized && sameArray(left.array, right.array);
        });
}

/** Name a stored layout after its charts and the meshes it was made for. A finish
 *  can change how walls are batched without changing the charts. */
export function storedLayoutKey(atlas, receivers, source) {
    const hash = fingerprint();
    hash.add(JSON.stringify([VERSION, atlas.key, [...receivers].map(([id, group]) => [id, group.length]).sort(),
        ...(source ? [source] : [])]));
    return hash.key();
}

export async function saveBakedAtlas(atlas, receivers, api, {signal, source} = {}) {
    const records = {}, key = storedLayoutKey(atlas, receivers, source), pause = loadingPause({signal});
    for (const [id, group] of receivers) {
        const rows = [];
        for (const {mesh, geometry: before, authored, remembered} of group) {
            await pause();
            const {geometry} = mesh;
            if (!Object.keys(fields).every(name => geometry.hasAttribute(name))) {
                rows.push(null);
            } else if ((!remembered || authored) && sameGeometry(authored?.geometry ?? before, geometry)) {
                rows.push({attributes: Object.fromEntries(Object.keys(fields).map(name => [name, geometry.getAttribute(name).array]))});
            } else {
                const ranges = mesh.userData.snapRanges;
                rows.push({geometry: geometryData(geometry, false), name: geometry.name,
                    meshRanges: ranges === geometry.userData.snapRanges && ranges ? true : ranges ?? null});
            }
        }
        records[id] = rows.every(row => sameRecord(row, rows[0])) ? {shared: rows[0]} : rows;
    }
    const body = await encodeAtlas({version: VERSION, key, pages: atlas.room.pages, page: BAKED_ROOM.page, records,
        ...(source ? {source} : {})}, {signal});
    const response = await api(address(key), {method: 'PUT', body, signal,
        headers: {'Content-Type': 'application/octet-stream'}});
    if (!response.ok) throw Object.assign(new Error(`Could not save the finished light layout (HTTP ${response.status}).`),
        {status: response.status});
}

function validateRecord(record, pageCount) {
    if (record === null) return;
    const geometry = record?.geometry;
    const attrs = geometry ? Object.fromEntries(Object.entries(geometry.attributes).map(([name, attr]) => [name, attr.array]))
        : record?.attributes;
    const count = attrs?.uv3?.length / 2;
    if (!Number.isInteger(count) || !Object.entries(fields).every(([name, size]) => attrs[name] instanceof Float32Array &&
        attrs[name].length === count * size && attrs[name].every(Number.isFinite)) ||
        !attrs.lmLightPage.every(page => Number.isInteger(page) && page >= -1 && page < pageCount))
        throw new Error('Invalid finished light attributes.');
    if (!geometry) return;
    const index = geometry.index;
    if (!geometry.userData || typeof record.name !== 'string' || geometry.attributes.position?.itemSize !== 3 ||
        Object.entries(geometry.attributes).some(([name, attr]) => !ArrayBuffer.isView(attr.array) ||
            !Number.isInteger(attr.itemSize) || attr.itemSize < 1 || (fields[name] ?? attr.itemSize) !== attr.itemSize ||
            typeof attr.normalized !== 'boolean' || attr.array.length !== count * attr.itemSize) ||
        (index === null ? count % 3 : !(index instanceof Uint16Array || index instanceof Uint32Array || index instanceof Uint8Array) ||
            index.length % 3 || index.some(value => value >= count))) throw new Error('Invalid finished light geometry.');
    const meshRanges = record.meshRanges === true ? geometry.userData.snapRanges : record.meshRanges;
    for (const ranges of [meshRanges, geometry.userData.snapRanges, geometry.userData.gutterFaceRanges]) {
        if (ranges == null) continue;
        const length = index?.length ?? count;
        if (!Array.isArray(ranges) || ranges.some(range => !Number.isInteger(range?.start) || range.start < 0 ||
            !Number.isInteger(range.count) || range.count < 0 || range.start + range.count > length))
            throw new Error('Invalid finished light piece ranges.');
    }
}

function warnLayout(path, error) {
    if (warned.has(path)) return;
    console.warn('Could not read the stored finished light layout.', error);
    warned.add(path);
    if (warned.size > 8) warned.delete(warned.values().next().value);
}

async function readLayout(key, path, api, signal, pause, strict, retain = true) {
    if (retain && cached?.key === key && cached.data) return cached.data;
    const entry = {key, data: null};
    if (retain) cached = entry;
    try {
        const response = await api(path, {signal});
        pause.progress?.();
        if (response.status === 404 && !strict) return null;
        if (!response.ok) throw new Error(`Could not read the finished light layout (HTTP ${response.status}).`);
        const bytes = await readLoadingBody(response, {signal, progress:pause.progress});
        pause.progress?.();
        const data = await decodeAtlas(bytes, {signal, pause});
        if (data?.version !== VERSION || data.key !== key || data.page !== BAKED_ROOM.page ||
            !Number.isInteger(data.pages) || data.pages < 0 || !data.records ||
            typeof data.records !== 'object' || Array.isArray(data.records))
            throw new Error('Invalid finished light layout.');
        for (const [id, group] of Object.entries(data.records)) {
            const rows = Array.isArray(group) ? group : group && Object.hasOwn(group, 'shared') ? [group.shared] : [];
            if (!hexKey.test(id) || !rows.length) throw new Error('Invalid finished light receiver.');
            for (const row of rows) { await pause(); validateRecord(row, data.pages); }
        }
        if (cached === entry) entry.data = data;
        return data;
    } catch (error) {
        signal?.throwIfAborted();
        if (strict) throw error;
        warnLayout(path, error);
        return null;
    }
}

export function releaseBakedAtlas(layoutKey) {
    if (layoutKey === undefined || cached?.key === layoutKey) cached = undefined;
    if (layoutKey === undefined) warned.clear();
    else warned.delete(address(layoutKey));
}

export async function readBakedLayoutSource(layoutKey, api, {signal} = {}) {
    const pause = loadingPause({signal});
    const data = await readLayout(layoutKey, address(layoutKey), api, signal, pause, true, false);
    return data?.source;
}

export async function loadBakedAtlas(root, layoutKey, {signal, withPieces, strict = false, isolated = false, layoutData,
    reuseReceiver, onProgress, pause = loadingPause({signal, onProgress}), api = (path, init) =>
    fetch((globalThis.window?.chfBase ?? '../') + path, init)} = {}) {
    signal?.throwIfAborted();
    const path = address(layoutKey);
    const data = layoutData?.key === layoutKey ? layoutData : await readLayout(layoutKey, path, api, signal, pause, strict);
    signal?.throwIfAborted();
    if (!data) return null;
    const groups = await captureBakedReceivers(root, {signal, withPieces, pause}), missing = [], missingNodes = [], edits = [];
    // The viewer keeps Low's own chart topology and uv3/lmRoom installed.
    // The Baked receivers are CPU inputs for its batches, never live meshes.
    const receivers = isolated ? new WeakMap() : null;
    const receiverIdentities = isolated ? new WeakMap() : null;
    let matchedVertices = 0;
    for (const [id, group] of groups) {
        const rows = data.records[id];
        // Equal identities use their occurrence in the traversal. If the group
        // changed size, there is no way to pair the remaining occurrences safely.
        for (const [index, {mesh, geometry, authored, remembered, shape, unmaskedShape, reuseKey}] of group.entries()) {
            await pause();
            receiverIdentities?.set(mesh, reuseKey);
            const row = Array.isArray(rows) ? rows.length === group.length ? rows[index] : null : rows?.shared;
            const markMissing = () => {
                missing.push({name: mesh.name, vertices: mesh.geometry.attributes.position.count});
                missingNodes.push(mesh);
                if (isolated) return;
                for (const name of Object.keys(fields)) mesh.geometry.deleteAttribute(name);
            };
            const replace = (replacement, ranges) => {
                if (receivers) {
                    replacement.userData = {...replacement.userData, snapRanges: ranges};
                    receivers.set(mesh, replacement);
                    return;
                }
                const previousRanges = geometry.userData.snapRanges ?? mesh.userData.snapRanges;
                if (ranges == null) delete mesh.userData.snapRanges;
                else mesh.userData.snapRanges = ranges;
                replaceBakeGeometry(mesh, replacement, previousRanges);
                shapes.set(replacement, shape);
            };
            let apply;
            if (!row) {
                // A viewer may keep an accepted chart for the same mesh/shape
                // of this bake when only its finish (including its name) changed.
                const accepted = isolated && reuseReceiver?.(mesh, reuseKey);
                if (accepted) {
                    matchedVertices += shape.vertices;
                    apply = () => receivers.set(mesh, accepted);
                } else apply = markMissing;
            } else if (row.geometry) {
                matchedVertices += shape.vertices;
                // Dragging and hiding pieces write into a mesh's arrays, so
                // the kept layout must not share them.
                const replacement = geometryFrom(structuredClone(row.geometry));
                replacement.name = row.name;
                const ranges = row.meshRanges === true ? replacement.userData.snapRanges : structuredClone(row.meshRanges);
                apply = () => replace(replacement, ranges);
            } else {
                matchedVertices += shape.vertices;
                if (row.attributes.lmRoom.length !== shape.vertices) {
                    if (cached?.data === data) cached = undefined;
                    const error = new Error('Finished light vertex count does not match its receiver.');
                    if (strict) throw error;
                    warnLayout(path, error);
                    return null;
                }
                const attrs = Object.entries(fields).map(([name, size]) =>
                    [name, new BufferAttribute(row.attributes[name].slice(), size)]);
                const ranges = geometry.userData.snapRanges ?? mesh.userData.snapRanges;
                if (receivers) {
                    const source = authored?.geometry ?? geometry;
                    const chart = new BufferGeometry();
                    chart.attributes = {...source.attributes, ...Object.fromEntries(attrs)};
                    chart.index = source.index;
                    chart.drawRange = {...source.drawRange};
                    chart.userData = {...source.userData, snapRanges: authored?.ranges ?? ranges};
                    apply = () => { receivers.set(mesh, chart); };
                } else if (remembered || authored) {
                    if ((unmaskedShape ?? receiverShape({geometry, ranges})).key === shape.key) {
                        apply = () => { for (const [name, attr] of attrs) geometry.setAttribute(name, attr); };
                    } else if (authored) {
                        const raw = geometryData(authored.geometry);
                        const replacement = geometryFrom({...raw, userData: structuredClone(raw.userData)});
                        replacement.name = authored.geometry.name;
                        for (const [name, attr] of attrs) replacement.setAttribute(name, attr);
                        apply = () => replace(replacement, structuredClone(authored.ranges));
                    } else apply = markMissing;
                } else apply = () => { for (const [name, attr] of attrs) geometry.setAttribute(name, attr); };
            }
            edits.push(() => isolated || mesh.geometry === geometry ? apply() : markMissing());
        }
    }
    signal?.throwIfAborted();
    const commit = () => { for (const apply of edits) apply(); };
    if (withPieces) withPieces(commit);
    else commit();
    warned.delete(path);
    return {key: data.key, pages: data.pages, page: data.page, missing,
        ...(receivers && {receivers, receiverIdentities, layoutData: data, missingNodes}),
        ...(data.source ? {matchedVertices, source: data.source} : {})};
}
