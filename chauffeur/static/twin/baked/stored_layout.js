import {BufferAttribute} from '../../vendor/three-r187/three.module.js';
import {decodeAtlas, encodeAtlas, geometryData, geometryFrom} from '../bake/atlas_transport.js';
import {authoredGeometry, fingerprint} from '../bake/geometry_key.js';
import {BAKE_GENERATOR_VERSION} from '../bake/key_inputs.js';
import {bakeAuthoredMaterial, replaceBakeGeometry} from '../bake/source.js';
import {BAKED_LAYOUT_VERSION, BAKED_ROOM, drawnBakedReceivers} from './layout.js';

const VERSION = 1;
const fields = {uv3: 2, lmRoom: 1, lmLightPage: 1};
const hexKey = /^[0-9a-f]{32}$/;
const cache = new Map(), warned = new Set();

function address(plan) {
    const hash = fingerprint();
    hash.add(JSON.stringify([VERSION, BAKE_GENERATOR_VERSION, BAKED_LAYOUT_VERSION, authoredGeometry(plan)]));
    return 'api/house/atlases/baked-' + hash.key();
}

function makePause(signal) {
    let slice = performance.now();
    return async () => {
        if (performance.now() - slice >= 20) {
            await new Promise(resolve => setTimeout(resolve, 0));
            slice = performance.now();
        }
        signal?.throwIfAborted();
    };
}

function identity(mesh, root) {
    const hash = fingerprint(), geometry = mesh.geometry, path = [];
    const {userData: owner} = mesh, {userData: data} = geometry;
    for (let node = mesh; node; node = node.parent) {
        path.push([node.name, node.userData.buildingId, node.userData.viewingWalls]);
        if (node === root) break;
    }
    hash.add(JSON.stringify([path, mesh.matrixWorld.elements, (bakeAuthoredMaterial(root, mesh) ?? mesh.material).name,
        owner.yardPart, owner.buildingId, owner.pieceId, owner.kind, owner.bakePart ?? owner.part,
        data.bakeHeightfield, data.bakeTerrainStep, data.gutterFaceRanges,
        data.snapRanges ?? owner.snapRanges, geometry.name]));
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
    return hash.key();
}

export async function captureBakedReceivers(root, {signal} = {}) {
    const groups = new Map(), pause = makePause(signal);
    for (const mesh of drawnBakedReceivers(root)) {
        await pause();
        const id = identity(mesh, root);
        if (!groups.has(id)) groups.set(id, []);
        groups.get(id).push({mesh, geometry: mesh.geometry});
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

export async function saveBakedAtlas(plan, atlas, receivers, api, {signal} = {}) {
    const records = {}, pause = makePause(signal);
    for (const [id, group] of receivers) {
        const rows = [];
        for (const {mesh, geometry: before} of group) {
            await pause();
            const {geometry} = mesh;
            if (!Object.keys(fields).every(name => geometry.hasAttribute(name))) {
                rows.push(null);
            } else if (sameGeometry(before, geometry)) {
                rows.push({attributes: Object.fromEntries(Object.keys(fields).map(name => [name, geometry.getAttribute(name).array]))});
            } else {
                const ranges = mesh.userData.snapRanges;
                rows.push({geometry: geometryData(geometry, false), name: geometry.name,
                    meshRanges: ranges === geometry.userData.snapRanges && ranges ? true : ranges ?? null});
            }
        }
        records[id] = rows.every(row => sameRecord(row, rows[0])) ? {shared: rows[0]} : rows;
    }
    const body = await encodeAtlas({version: VERSION, key: atlas.key, pages: atlas.room.pages, page: BAKED_ROOM.page, records}, {signal});
    const response = await api(address(plan), {method: 'PUT', body, signal,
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

async function readLayout(path, api, signal, pause) {
    if (cache.has(path)) return cache.get(path);
    try {
        const response = await api(path, {signal});
        if (!response.ok) return null;
        const data = await decodeAtlas(await response.arrayBuffer(), {signal, pause});
        if (data?.version !== VERSION || !hexKey.test(data.key) || data.page !== BAKED_ROOM.page ||
            !Number.isInteger(data.pages) || data.pages < 0 || !data.records ||
            typeof data.records !== 'object' || Array.isArray(data.records))
            throw new Error('Invalid finished light layout.');
        for (const [id, group] of Object.entries(data.records)) {
            const rows = Array.isArray(group) ? group : group && Object.hasOwn(group, 'shared') ? [group.shared] : [];
            if (!hexKey.test(id) || !rows.length) throw new Error('Invalid finished light receiver.');
            for (const row of rows) { await pause(); validateRecord(row, data.pages); }
        }
        cache.set(path, data);
        if (cache.size > 2) cache.delete(cache.keys().next().value);
        return data;
    } catch (error) {
        signal?.throwIfAborted();
        warnLayout(path, error);
        return null;
    }
}

export function releaseBakedAtlas(plan) {
    if (plan) {
        const path = address(plan);
        cache.delete(path); warned.delete(path);
    } else { cache.clear(); warned.clear(); }
}

export async function loadBakedAtlas(root, plan, {signal, api = (path, init) =>
    fetch((globalThis.window?.chfBase ?? '../') + path, init)} = {}) {
    signal?.throwIfAborted();
    const path = address(plan), pause = makePause(signal), data = await readLayout(path, api, signal, pause);
    signal?.throwIfAborted();
    if (!data) return null;
    const groups = await captureBakedReceivers(root, {signal}), missing = [], edits = [];
    for (const [id, group] of groups) {
        const rows = data.records[id];
        // Equal identities use their occurrence in the traversal. If the group
        // changed size, there is no way to pair the remaining occurrences safely.
        for (const [index, {mesh, geometry}] of group.entries()) {
            await pause();
            const row = Array.isArray(rows) ? rows.length === group.length ? rows[index] : null : rows?.shared;
            const vertices = geometry.attributes.position.count;
            const describe = () => ({name: mesh.name, vertices: mesh.geometry.attributes.position.count});
            if (!row) {
                missing.push(describe());
            } else if (row.geometry) {
                const replacement = geometryFrom(structuredClone(row.geometry));
                replacement.name = row.name;
                const ranges = structuredClone(row.meshRanges);
                edits.push(() => {
                    if (mesh.geometry !== geometry) { missing.push(describe()); return; }
                    if (ranges !== null) mesh.userData.snapRanges = ranges === true ? replacement.userData.snapRanges : ranges;
                    replaceBakeGeometry(mesh, replacement);
                });
            } else {
                if (row.attributes.lmRoom.length !== vertices) {
                    cache.delete(path);
                    warnLayout(path, new Error('Finished light vertex count does not match its receiver.'));
                    return null;
                }
                const attrs = Object.entries(fields).map(([name, size]) =>
                    [name, new BufferAttribute(row.attributes[name].slice(), size)]);
                edits.push(() => {
                    if (mesh.geometry !== geometry) { missing.push(describe()); return; }
                    for (const [name, attr] of attrs) geometry.setAttribute(name, attr);
                });
            }
        }
    }
    signal?.throwIfAborted();
    for (const apply of edits) apply();
    warned.delete(path);
    return {key: data.key, pages: data.pages, page: data.page, missing};
}
