import * as THREE from 'three';
import {fingerprint} from '../bake/geometry_key.js';
import {copyId, opaque} from '../bake/model_occluder_meshes.js';
import {placedCopies} from '../bake/model_occluders.js';
import {bakeAuthoredMaterial} from '../bake/source.js';
import {FT} from '../twin_light_math.js';

const countOf = geometry => geometry.index?.count ?? geometry.attributes.position.count;
const vertexAt = (geometry, offset) => geometry.index?.getX(offset) ?? offset;
const compare = (a, b) => a < b ? -1 : a > b ? 1 : 0;
const rounded = value => Math.round(value * 1e4) || 0;

function packedArray(attribute) {
    if (!attribute || attribute.normalized || attribute.isInterleavedBufferAttribute
        || attribute.isFloat16BufferAttribute) return null;
    return attribute.array;
}

function components(attribute, vertices = null, extra = 0) {
    const count = vertices ? vertices.length : attribute.count;
    const stride = attribute.itemSize;
    const values = new Float32Array((count + extra) * stride);
    const packed = packedArray(attribute);
    if (!vertices && packed) values.set(packed);
    else for (let i = 0; i < count; i++) {
        const vertex = vertices ? vertices[i] : i;
        for (let k = 0; k < stride; k++) {
            values[i * stride + k] = packed ? packed[vertex * stride + k] : attribute.getComponent(vertex, k);
        }
    }
    return values;
}

function triangleEdges(positions, transform, maxFeet) {
    const limit = (maxFeet * FT) ** 2;
    const edge = new THREE.Vector3();
    return (a, b) => {
        edge.set(positions[3 * a] - positions[3 * b], positions[3 * a + 1] - positions[3 * b + 1],
            positions[3 * a + 2] - positions[3 * b + 2]).applyMatrix3(transform);
        return edge.lengthSq() / limit;
    };
}

export function splitLongEdges(geometry, scale, maxFeet = 1) {
    const transform = new THREE.Matrix3();
    if (scale?.isMatrix4) transform.setFromMatrix4(scale);
    else {
        const [x, y, z] = typeof scale === 'number' ? [scale, scale, scale]
            : scale?.isVector3 ? scale.toArray() : scale;
        transform.set(x, 0, 0, 0, y, 0, 0, 0, z);
    }
    if (!Number.isFinite(maxFeet) || maxFeet <= 0 || !transform.elements.every(Number.isFinite)) {
        throw new Error('Model edge splitting needs finite world scale and a positive edge limit.');
    }
    const {position} = geometry.attributes;
    const packed = packedArray(position);
    const positions = packed instanceof Float32Array ? packed : components(position);
    const distance = triangleEdges(positions, transform, maxFeet);
    const total = countOf(geometry);
    const indicesIn = geometry.index?.array;
    let needsSplit = false;
    for (let i = 0; i + 2 < total && !needsSplit; i += 3) {
        const a = indicesIn ? indicesIn[i] : i;
        const b = indicesIn ? indicesIn[i + 1] : i + 1;
        const c = indicesIn ? indicesIn[i + 2] : i + 2;
        needsSplit = Math.max(distance(a, b), distance(b, c), distance(c, a)) > 1;
    }
    if (!needsSplit) return geometry;
    if (Object.keys(geometry.morphAttributes).length) {
        throw new Error('Baked model edge splitting requires static geometry without morph targets.');
    }

    const coords = Array.from(positions);
    const length = triangleEdges(coords, transform, maxFeet);
    const midpoints = new Map();
    const parents = [];
    function midpoint(a, b) {
        const key = a < b ? `${a}:${b}` : `${b}:${a}`;
        if (midpoints.has(key)) return midpoints.get(key);
        const index = coords.length / 3;
        for (let k = 0; k < 3; k++) coords.push(Math.fround((coords[a * 3 + k] + coords[b * 3 + k]) / 2));
        if ([a, b].some(v => [0, 1, 2].every(k => coords[v * 3 + k] === coords[index * 3 + k]))) {
            throw new Error('Model vertices lack the precision needed to split a long edge.');
        }
        parents.push([a, b]);
        midpoints.set(key, index);
        return index;
    }

    const indices = [], offsets = [0];
    // Every edge over the limit is eventually bisected, even across UV seams
    // with separate indices. Short edges are never bisected.
    function emit(a, b, c) {
        const ab = length(a, b), bc = length(b, c), ca = length(c, a);
        if (Math.max(ab, bc, ca) <= 1) {
            indices.push(a, b, c);
        } else {
            if (bc > ab && bc >= ca) { [a, b, c] = [b, c, a]; }
            else if (ca > ab && ca > bc) { [a, b, c] = [c, a, b]; }
            const mid = midpoint(a, b);
            emit(a, mid, c);
            emit(mid, b, c);
        }
    }
    if (total % 3) throw new Error('Baked model geometry needs whole triangles.');
    for (let i = 0; i < total; i += 3) {
        emit(vertexAt(geometry, i), vertexAt(geometry, i + 1), vertexAt(geometry, i + 2));
        offsets.push(indices.length);
    }
    const mapped = offset => {
        if (!Number.isInteger(offset / 3) || offset < 0 || offset > total) {
            throw new Error('Baked model groups and draw ranges must align with whole triangles.');
        }
        return offsets[offset / 3];
    };
    const split = new THREE.BufferGeometry();
    split.name = geometry.name;
    split.userData = {...geometry.userData};
    split.setIndex(indices);
    for (const [name, attribute] of Object.entries(geometry.attributes)) {
        const stride = attribute.itemSize;
        const data = name === 'position' ? new Float32Array(coords) : components(attribute, null, parents.length);
        if (name !== 'position') parents.forEach(([a, b], j) => {
            const dest = (position.count + j) * stride;
            for (let k = 0; k < stride; k++) data[dest + k] = (data[a * stride + k] + data[b * stride + k]) / 2;
        });
        split.setAttribute(name, new THREE.BufferAttribute(data, stride));
    }
    for (const {start, count, materialIndex} of geometry.groups) {
        split.addGroup(mapped(start), mapped(start + count) - mapped(start), materialIndex);
    }
    const {start, count} = geometry.drawRange;
    split.setDrawRange(mapped(start), count === Infinity ? Infinity : mapped(Math.min(total, start + count)) - mapped(start));
    return split;
}

const MERGE_DISTANCE = .0005;
const MERGE_DISTANCE_SQ = MERGE_DISTANCE ** 2;
const CELL_SIZE = MERGE_DISTANCE * 4;
// Look across a face at equality too, allowing for round-off in cell coordinates.
const FACE = .25 + 1e-12;
const NORMAL_DOT = Math.cos(15 * Math.PI / 180);

function axesScale(matrix) {
    const e = matrix.elements;
    const sx = Math.hypot(e[0], e[1], e[2]);
    const sy = Math.hypot(e[4], e[5], e[6]);
    const sz = Math.hypot(e[8], e[9], e[10]);
    const tolerance = 64 * Number.EPSILON;
    if (!(sx > 0 && sy > 0 && sz > 0)
        || Math.abs(e[0] * e[4] + e[1] * e[5] + e[2] * e[6]) > tolerance * sx * sy
        || Math.abs(e[0] * e[8] + e[1] * e[9] + e[2] * e[10]) > tolerance * sx * sz
        || Math.abs(e[4] * e[8] + e[5] * e[9] + e[6] * e[10]) > tolerance * sy * sz) return null;
    // Rotations and reflections preserve distances and angles. The actual world
    // matrix still transforms the exported corners and enters the copy hash.
    return [sx, sy, sz].map(value => Math.round(value * 1e5) / 1e5 || value);
}

export function pointsOf(geometry, matrix = null) {
    return mergePoints(geometry, matrix && axesScale(matrix), matrix);
}

function mergePoints(geometry, scale, matrix) {
    const {position: pos, normal: nor} = geometry.attributes;
    const posArray = pos.itemSize === 3 ? packedArray(pos) : null;
    const norArray = nor?.itemSize === 3 ? packedArray(nor) : null;
    const linear = matrix && !scale ? new THREE.Matrix3().setFromMatrix4(matrix).elements : null;
    const normalMatrix = linear ? new THREE.Matrix3().getNormalMatrix(matrix).elements : null;
    const index = new Uint32Array(pos.count);
    const position = new Float64Array(pos.count * 3);
    const normal = new Float64Array(pos.count * 3);
    const next = new Uint32Array(pos.count + 1);
    const capacity = 2 ** Math.ceil(Math.log2(Math.max(2, pos.count * 2)));
    const mask = capacity - 1;
    const heads = new Uint32Array(capacity);
    const cellX = new Float64Array(capacity), cellY = new Float64Array(capacity), cellZ = new Float64Array(capacity);
    let count = 0;

    function bucket(x, y, z) {
        const hash = Math.imul(x, 73856093) ^ Math.imul(y, 19349663) ^ Math.imul(z, 83492791);
        let slot = (hash ^ (hash >>> 16)) & mask;
        while (heads[slot] && (cellX[slot] !== x || cellY[slot] !== y || cellZ[slot] !== z)) {
            slot = (slot + 1) & mask;
        }
        return slot;
    }

    for (let i = 0, at = 0; i < pos.count; i++, at += 3) {
        let px = posArray ? posArray[at] : pos.getX(i);
        let py = posArray ? posArray[at + 1] : pos.getY(i);
        let pz = posArray ? posArray[at + 2] : pos.getZ(i);
        let nx = norArray ? norArray[at] : nor ? nor.getX(i) : 0;
        let ny = norArray ? norArray[at + 1] : nor ? nor.getY(i) : 0;
        let nz = norArray ? norArray[at + 2] : nor ? nor.getZ(i) : 0;
        if (scale) {
            px *= scale[0]; py *= scale[1]; pz *= scale[2];
            nx /= scale[0]; ny /= scale[1]; nz /= scale[2];
        } else if (linear) {
            const x = px, y = py, z = pz, a = nx, b = ny, c = nz;
            px = linear[0] * x + linear[3] * y + linear[6] * z;
            py = linear[1] * x + linear[4] * y + linear[7] * z;
            pz = linear[2] * x + linear[5] * y + linear[8] * z;
            nx = normalMatrix[0] * a + normalMatrix[3] * b + normalMatrix[6] * c;
            ny = normalMatrix[1] * a + normalMatrix[4] * b + normalMatrix[7] * c;
            nz = normalMatrix[2] * a + normalMatrix[5] * b + normalMatrix[8] * c;
        }
        const length = Math.sqrt(nx * nx + ny * ny + nz * nz);
        if (length !== 1) {
            const inverse = 1 / (length || 1);
            nx *= inverse; ny *= inverse; nz *= inverse;
        }
        const gx = px / CELL_SIZE, gy = py / CELL_SIZE, gz = pz / CELL_SIZE;
        const x = Math.floor(gx), y = Math.floor(gy), z = Math.floor(gz);
        const fracX = gx - x, fracY = gy - y, fracZ = gz - z;
        const loX = fracX <= FACE ? -1 : 0, hiX = fracX >= 1 - FACE ? 1 : 0;
        const loY = fracY <= FACE ? -1 : 0, hiY = fracY >= 1 - FACE ? 1 : 0;
        const loZ = fracZ <= FACE ? -1 : 0, hiZ = fracZ >= 1 - FACE ? 1 : 0;
        const home = bucket(x, y, z);
        let first = count + 1;
        for (let dx = loX; dx <= hiX; dx++) for (let dy = loY; dy <= hiY; dy++) for (let dz = loZ; dz <= hiZ; dz++) {
            const cell = dx || dy || dz ? bucket(x + dx, y + dy, z + dz) : home;
            for (let point = heads[cell]; point; point = next[point]) {
                if (point >= first) continue;
                const j = 3 * (point - 1);
                const ax = px - position[j], ay = py - position[j + 1], az = pz - position[j + 2];
                if (ax * ax + ay * ay + az * az > MERGE_DISTANCE_SQ) continue;
                const bx = normal[j], by = normal[j + 1], bz = normal[j + 2];
                if (nx * bx + ny * by + nz * bz >= NORMAL_DOT || nx === bx && ny === by && nz === bz) first = point;
            }
        }
        if (first > count) {
            const j = 3 * count;
            first = ++count;
            position[j] = px; position[j + 1] = py; position[j + 2] = pz;
            normal[j] = nx; normal[j + 1] = ny; normal[j + 2] = nz;
            cellX[home] = x; cellY[home] = y; cellZ[home] = z;
            next[first] = heads[home];
            heads[home] = first;
        }
        index[i] = first - 1;
    }
    return {count, index, position: new Float32Array(position.subarray(0, count * 3)),
        normal: new Float32Array(normal.subarray(0, count * 3))};
}

export function movingReason({userData: d, isSkinnedMesh}, doors) {
    if (d.mobileRobot || d.twinMower) return 'robot';
    if (d.garageDoor || d.garageOpening || doors.get(copyId(d)) === 'garage') return 'garage door';
    if (d.kind === 'porch_door' || doors.has(copyId(d))) return 'door';
    if (isSkinnedMesh) return 'skinned mesh';
    return null;
}

export function openingDoors(plan) {
    const doors = new Map();
    for (const building of plan.buildings || []) for (const opening of building.openings || []) {
        if (opening.kind === 'door' || opening.kind === 'garage') {
            doors.set(copyId({kind: 'opening', buildingId: building.id, pieceId: opening.id}), opening.kind);
        }
    }
    return doors;
}

export function materialSkip(material) {
    if (Array.isArray(material)) return 'multiple materials';
    if (!material) return 'missing material';
    if (material.name === 'glass' || material.transmission > 0) return 'glass';
    if (material.alphaTest > 0 || material.userData.alphaMode === 'cutout') return 'cut-out';
    if (material.name === 'fixture' || material.userData.fixtureModelGlow
        || material.emissiveMap || material.emissiveIntensity > 0 && material.emissive?.getHex()) return 'glow';
    if (material.transparent && !material.userData.viewingOpaque) return 'transparent';
    return opaque(material) ? null : 'non-shadowing material';
}

const geometryCache = new WeakMap();
function geometryState(geometry) {
    const attributes = Object.entries(geometry.attributes);
    if (geometry.index) attributes.push(['index', geometry.index]);
    const versions = attributes.map(([, attribute]) => attribute.data?.version ?? attribute.version);
    const groups = JSON.stringify(geometry.groups);
    const {start, count} = geometry.drawRange;
    const prior = geometryCache.get(geometry);
    // As with renderer uploads, in-place attribute edits signal needsUpdate.
    if (prior && prior.start === start && prior.count === count && prior.groups === groups
        && prior.attributes.length === attributes.length && attributes.every(([name, attribute], i) =>
            name === prior.attributes[i][0] && attribute === prior.attributes[i][1] && versions[i] === prior.versions[i])) {
        return prior;
    }
    const state = {attributes, versions, start, count, groups, ranges: new Map(), metrics: new Map(), splits: new Set()};
    geometryCache.set(geometry, state);
    return state;
}

function geometryRange(geometry, start, end) {
    if (start === 0 && end === countOf(geometry) && !geometry.groups.length
        && geometry.drawRange.start === 0 && geometry.drawRange.count >= end) return geometry;
    const cache = geometryState(geometry).ranges, key = `${start}:${end}`;
    if (cache.has(key)) return cache.get(key);
    const vertices = [], indices = [], used = new Map();
    for (let offset = start; offset < end; offset++) {
        const vertex = vertexAt(geometry, offset);
        if (!used.has(vertex)) {
            used.set(vertex, vertices.length);
            vertices.push(vertex);
        }
        indices.push(used.get(vertex));
    }
    const slice = new THREE.BufferGeometry();
    if (geometry.index) slice.setIndex(indices);
    for (const [name, attribute] of Object.entries(geometry.attributes)) {
        slice.setAttribute(name, new THREE.BufferAttribute(components(attribute, vertices), attribute.itemSize));
    }
    cache.set(key, slice);
    return slice;
}

function geometryHash(geometry) {
    const state = geometryState(geometry);
    if (state.hash) return state.hash;
    const hash = fingerprint();
    for (const name of ['position', 'normal', 'index']) {
        const attribute = name === 'index' ? geometry.index : geometry.attributes[name];
        if (!attribute) continue;
        const packed = packedArray(attribute);
        hash.add(JSON.stringify([name, attribute.count, attribute.itemSize, packed?.constructor.name]));
        if (packed) hash.add(packed);
        else {
            const width = attribute.itemSize;
            const values = new Float64Array(attribute.count * width);
            for (let i = 0; i < attribute.count; i++) for (let k = 0; k < width; k++) {
                values[i * width + k] = width === 3
                    ? (k === 0 ? attribute.getX(i) : k === 1 ? attribute.getY(i) : attribute.getZ(i))
                    : attribute.getComponent(i, k);
            }
            hash.add(values);
        }
    }
    hash.add(JSON.stringify([state.start, state.count]));
    return state.hash = hash.key();
}

function prepareGeometry(geometry, matrix) {
    const {metrics, splits} = geometryState(geometry);
    const scale = axesScale(matrix);
    const e = matrix.elements;
    const key = scale?.join() ?? [e[0], e[1], e[2], e[4], e[5], e[6], e[8], e[9], e[10]].join();
    if (metrics.has(key)) return metrics.get(key);
    let split = splitLongEdges(geometry, scale ?? matrix);
    for (const prior of splits) {
        // Identical indexed output also implies the same ordered midpoints.
        const a = prior.index.array, b = split.index?.array;
        if (b && split !== geometry && a.length === b.length && a.every((vertex, i) => vertex === b[i])) {
            split = prior;
            break;
        }
    }
    if (split !== geometry) splits.add(split);
    const result = {geometry: split, points: mergePoints(split, scale, matrix), geometryHash: geometryHash(split)};
    metrics.set(key, result);
    return result;
}

function meshHash(geometryHash, matrix) {
    const hash = fingerprint();
    hash.add(geometryHash);
    hash.add(new Float64Array(matrix.elements.map(rounded)));
    return hash.key();
}

export async function modelCopies(root, plan, {pause} = {}) {
    let sliceStart = pause ? performance.now() : 0;
    root.updateWorldMatrix(true, true);
    const doors = openingDoors(plan);
    const placed = new Set(placedCopies(plan).map(copy => copy.id));
    for (const b of plan.buildings || []) for (const opening of b.openings || []) {
        if (opening.model) placed.add(copyId({kind: 'opening', buildingId: b.id, pieceId: opening.id}));
    }
    const copies = new Map(), skipped = {}, drawnNodes = new Set();
    function* visit(node, owner = null, path = [], moving = null, fixture = null) {
        yield;
        const d = node.userData;
        const own = copyId(d) || (d.fixtureModel != null ? `fixture:${d.fixtureModel}` : null);
        if (own && own !== owner) path = [];
        owner = own || owner;
        fixture = d.fixtureModel == null ? fixture : own;
        moving ||= movingReason(node, doors);
        if (node.isLOD) {
            // Low uses Far when supplied and otherwise uses Full.
            const far = node.levels.find(({object}) => object.userData.modelMaterialKey?.[1] === 'lod2.glb');
            const level = far || node.levels[0];
            if (level) yield* visit(level.object, owner, path, moving, fixture);
            return;
        }
        const geometry = node.geometry;
        if (node.isMesh && geometry?.attributes.position && !node.layers.isEnabled(31)
            && (fixture || d.fixtureModelBatch || geometry.userData.bakeExcluded)) {
            const total = countOf(geometry);
            const entries = d.snapRanges || geometry.userData.snapRanges || [{...d, start: 0, count: total}];
            const material = bakeAuthoredMaterial(root, node) || node.material;
            for (const range of entries) {
                const id = (range.fixtureModel != null ? `fixture:${range.fixtureModel}` : null) || copyId(range) || fixture || owner;
                if (!placed.has(id)) continue;
                drawnNodes.add(node);
                const reason = moving || movingReason({userData: range}, doors) || materialSkip(material)
                    || (node.isInstancedMesh ? 'instanced mesh' : null);
                if (reason) {
                    skipped[reason] = (skipped[reason] || 0) + 1;
                    continue;
                }
                const start = Math.max(range.start, geometry.drawRange.start);
                const end = Math.min(range.start + range.count, total, geometry.drawRange.start + geometry.drawRange.count);
                if (end <= start) continue;
                if (start % 3 || end % 3) throw new Error('Baked model ranges must align with whole triangles.');
                const source = geometryRange(geometry, start, end);
                const matrix = node.matrixWorld.clone();
                const prepared = prepareGeometry(source, matrix);
                if (!copies.has(id)) copies.set(id, []);
                const modelPath = [...path, range.partKey || d.partKey || material.name];
                copies.get(id).push({path: modelPath, geometry: prepared.geometry, points: prepared.points,
                    orderKey: meshHash(prepared.geometryHash, matrix), matrix, material, source: node,
                    addedTriangles: (countOf(prepared.geometry) - countOf(source)) / 3});
                yield;
            }
        }
        for (const child of node.children) {
            yield* visit(child, owner, owner ? [...path, child.name] : [], moving, fixture);
        }
    }
    for (const _ of visit(root)) {
        if (pause && performance.now() - sliceStart >= 8) {
            await pause();
            sliceStart = performance.now();
        }
    }
    const ordered = [];
    for (const [id, meshes] of [...copies].sort(([a], [b]) => compare(a, b))) {
        meshes.sort((a, b) => {
            for (let i = 0; i < Math.min(a.path.length, b.path.length); i++) {
                const left = a.path[i], right = b.path[i];
                const order = typeof left === typeof right ? compare(left, right) : compare(typeof left, typeof right);
                if (order) return order;
            }
            return a.path.length - b.path.length
                || compare(a.orderKey, b.orderKey);
        });
        let count = 0, addedTriangles = 0;
        const hash = fingerprint();
        for (const mesh of meshes) {
            hash.add(mesh.orderKey);
            mesh.first = count;
            count += mesh.points.count;
            addedTriangles += mesh.addedTriangles;
        }
        ordered.push({id, meshes, hash: hash.key(), count, addedTriangles});
        if (pause && performance.now() - sliceStart >= 8) {
            await pause();
            sliceStart = performance.now();
        }
    }
    return Object.assign(ordered, {skipped, drawnNodes});
}

export function placePoints(copies, {page}) {
    if (!Number.isSafeInteger(page) || page <= 0) throw new Error('Model points need a positive integer page size.');
    let total = 0;
    const models = [];
    for (const {id, hash, count} of [...copies].sort((a, b) => compare(a.id, b.id))) {
        if (!count) continue;
        models.push({id, hash, first: total, count});
        total += count;
    }
    return {models, vertexPages: Math.ceil(total / page ** 2), total};
}

export function pointTexel(number, {page, pages}) {
    const within = number % (page ** 2);
    return {page: pages + Math.floor(number / page ** 2), x: within % page, y: Math.floor(within / page)};
}

const bindings = new WeakMap();
export function bindPoints(copies, models) {
    const byId = new Map(models.map(model => [model.id, model]));
    const starts = new Map();
    for (const copy of copies) {
        const model = byId.get(copy.id);
        const match = model?.hash === copy.hash && model.count === copy.count;
        starts.set(copy.id, match ? model.first : null);
        for (const mesh of copy.meshes) {
            const source = mesh.unboundGeometry || mesh.geometry;
            if (!match) {
                mesh.geometry = source;
                continue;
            }
            mesh.unboundGeometry = source;
            if (!bindings.has(source)) bindings.set(source, new Map());
            const cache = bindings.get(source);
            const indices = mesh.points.index;
            const key = mesh.first;
            let entries = cache.get(key);
            if (!entries) cache.set(key, entries = []);
            let bound = entries.find(candidate => indices.every((value, i) =>
                value + mesh.first === candidate.attributes.bakedPoint.getX(i)));
            if (!bound) {
                bound = new THREE.BufferGeometry();
                bound.name = source.name;
                bound.userData = {...source.userData};
                bound.index = source.index;
                bound.attributes = {...source.attributes};
                bound.setDrawRange(source.drawRange.start, source.drawRange.count);
                for (const {start, count, materialIndex} of source.groups) bound.addGroup(start, count, materialIndex);
                bound.boundingBox = source.boundingBox?.clone() ?? null;
                bound.boundingSphere = source.boundingSphere?.clone() ?? null;
                const attribute = new THREE.BufferAttribute(indices.map(value => value + mesh.first), 1);
                attribute.gpuType = THREE.IntType;
                bound.setAttribute('bakedPoint', attribute);
                entries.push(bound);
            }
            mesh.geometry = bound;
        }
    }
    return starts;
}
