import * as THREE from 'three';
import {SOURCE_LAYER} from '../fixture_models.js';
import {fingerprint} from '../bake/geometry_key.js';
import {copyId, opaque} from '../bake/model_occluder_meshes.js';
import {placedCopies} from '../bake/model_occluders.js';
import {bakeAuthoredGlow, bakeAuthoredMaterial} from '../bake/source.js';
import {MODEL_LIGHT_CACHE_SUFFIX} from '../bake/model_light_material.js';
import {environmentBindings} from '../sky/stage_haze.js';
import {FT} from '../twin_light_math.js';

const countOf = geometry => geometry.index?.count ?? geometry.attributes.position.count;
const vertexAt = (geometry, offset) => geometry.index?.getX(offset) ?? offset;
const compare = (a, b) => a < b ? -1 : a > b ? 1 : 0;
export const rounded = value => Math.round(value * 1e4) || 0;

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

const splitParents = new WeakMap();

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
        const longest = Math.max(ab, bc, ca);
        if (longest <= 1) {
            indices.push(a, b, c);
        } else {
            // Equivalent baked vertices and world matrices can disagree in the
            // last Float32 digits. Prefer the first long edge when lengths tie.
            const tied = length => length > 1 && longest - length <= longest * 1e-6;
            if (!tied(ab)) {
                if (tied(bc)) [a, b, c] = [b, c, a];
                else [a, b, c] = [c, a, b];
            }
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
    splitParents.set(split, Uint32Array.from(parents.flat()));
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
const NORMAL_DOT = 0.9659258262890683;

function axesScale(matrix) {
    const e = matrix.elements;
    const sx = Math.hypot(e[0], e[1], e[2]);
    const sy = Math.hypot(e[4], e[5], e[6]);
    const sz = Math.hypot(e[8], e[9], e[10]);
    const tolerance = 1e-6;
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

export function movingReason({userData: d, isSkinnedMesh}) {
    if (d.mobileRobot || d.twinMower) return 'robot';
    if (d.kind === 'porch_door' && d.pieceId == null) return 'door';
    if (isSkinnedMesh && !d.garageDoor) return 'skinned mesh';
    return null;
}

export function materialSkip(material, node) {
    if (node?.userData.fireFlame || node?.userData.fireSmoke || node?.userData.effectFixture) return 'live effect or glow';
    if (node?.userData.plantCard || node?.geometry?.attributes.plantCardNormal) return 'plant card';
    if (Array.isArray(material)) return 'multiple materials';
    if (!material) return 'missing material';
    if (material.name === 'water' || material.userData.waterSurface || material.userData.litWater) return 'water';
    if (material.userData.seasonFoliage || material.userData.seasonCardAtlas || material.userData.plantWind
        || material.userData.grassUniforms) return 'plant';
    if (material.name === 'glass' || material.transmission > 0) return 'glass';
    if (material.alphaTest > 0 || material.userData.alphaMode === 'cutout') return 'cut-out';
    if (material.name === 'fixture' || material.userData.fixtureModelGlow
        || material.userData.fixtureModelGlowIds?.length || material.userData.objectLight
        || node?.userData.objectLight || node?.userData.fixtureModelGlow || node?.userData.fixtureModelGlowIds?.length
        || material.emissiveMap || bakeAuthoredGlow(material).some(value => value > 0)) return 'glow';
    if (material.transparent && !material.userData.viewingOpaque) return 'transparent';
    return opaque(material) ? null : 'non-shadowing material';
}

export function frameFallback(mesh, detail, {pointWalk = false} = {}) {
    const material = mesh.material, data = mesh.userData, flags = material?.userData || {};
    if (mesh.isSprite) return 'sprite';
    if (!mesh.isMesh || !mesh.geometry?.attributes.position) return 'non-mesh';
    for (let node = mesh; node; node = node.parent) {
        const reason = movingReason(node);
        if (reason) return reason;
        if (!pointWalk && node.isLOD && node.autoUpdate) return 'changing model level';
    }
    if (data.fireFlame || data.fireSmoke || data.effectFixture || flags.objectLight || flags.fixtureModelGlow) return 'live effect or glow';
    if (flags.waterSurface || flags.litWater || data.kind === 'water' || material?.name === 'water') return 'water';
    if (Array.isArray(material) || !material?.color) return 'multiple materials or custom shader';
    if (material.name === 'glass' || material.transmission > 0) return 'glass';
    if (material.transparent && !flags.viewingOpaque && !flags.styledFade) return 'transparent';
    if (material.blending !== THREE.NormalBlending || !material.colorWrite || material.wireframe) return 'special render state';
    if (material.emissiveMap) return 'emissive texture';
    if (data.noBake || data.ghost || data.pendingImport) return 'excluded from bake';
    if (mesh.isInstancedMesh || mesh.isBatchedMesh) return 'instanced or batched mesh';
    if (mesh.morphTargetInfluences || material.displacementMap || flags.plantWind || flags.grassUniforms) return 'moving vertices';
    if (flags.seasonFoliage || flags.seasonCardAtlas || data.plantCard || mesh.geometry.attributes.plantCardNormal) return 'seasonal plant cards or foliage';
    if (mesh.onBeforeRender !== THREE.Object3D.prototype.onBeforeRender) return 'object render hook';
    if (data.visibilityGeometry || data.setRangeVisibility && !data.fixtureModelBatch) return 'custom range visibility';
    const {base} = environmentBindings(material);
    const key = material.customProgramCacheKey();
    for (const hook of ['underwater-6', 'fire-embers-v2', 'solarWave']) {
        if (key.includes(hook)) return 'material shader hook: ' + hook;
    }
    if (base !== THREE.Material.prototype.onBeforeCompile && !key.includes('|lm-') && !key.includes(MODEL_LIGHT_CACHE_SUFFIX)) {
        return 'material shader hook: ' + (material.customProgramCacheKey === THREE.Material.prototype.customProgramCacheKey
            ? base.name || material.name || 'unnamed' : key.split('|')[0]);
    }
    if (detail && material.map && material.alphaMap) return 'texture unit limit';
    return null;
}

export function triangleArea(geometry, matrixWorld) {
    const {position} = geometry.attributes;
    const linear = new THREE.Matrix3().setFromMatrix4(matrixWorld);
    const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3();
    return start => {
        a.fromBufferAttribute(position, vertexAt(geometry, start));
        b.fromBufferAttribute(position, vertexAt(geometry, start + 1)).sub(a).applyMatrix3(linear);
        c.fromBufferAttribute(position, vertexAt(geometry, start + 2)).sub(a).applyMatrix3(linear);
        return b.cross(c).length() / 2;
    };
}

export const minUnchartedArea = 1e-6;

export function chartedFace(geometry, offset, pages = Infinity) {
    const page = geometry.attributes.lmLightPage;
    if (!page || !geometry.attributes.uv3 || geometry.userData.bakeExcluded && !geometry.userData.bakeHeightfield) return false;
    const a = page.getX(vertexAt(geometry, offset));
    return Number.isInteger(a) && a >= 0 && a < pages && a === page.getX(vertexAt(geometry, offset + 1))
        && a === page.getX(vertexAt(geometry, offset + 2));
}

function pieceId(data) {
    if (['item', 'opening'].includes(data.kind) && data.buildingId == null) return null;
    return copyId(data) || (data.kind && data.pieceId != null
        ? [data.kind, data.buildingId, data.pieceId].filter(value => value != null).join(':') : null);
}

function pointOwner(node) {
    const data = node.userData;
    if (data.fixtureModel != null) return `fixture:${data.fixtureModel}`;
    if (data.solarConduitMetal != null) return `solar_conduit:${data.solarConduitMetal}`;
    if (node.geometry?.userData.bakeHeightfield && data.terrain) return 'terrain:lawn';
    return pieceId(data);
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

// A negative world determinant reverses which end of the drawn triangle is first.
export function frontCorner(offset, mirrored) {
    return mirrored ? offset + 2 - 2 * (offset % 3) : offset;
}

function indexAttribute(indices, corners) {
    const ArrayType = corners > 65535 ? Uint32Array : Uint16Array;
    return new THREE.BufferAttribute(new ArrayType(indices), 1);
}

function geometryRange(part) {
    const {node: {geometry}, start, count, mirrored, indices} = part;
    if (part.whole && !mirrored && !geometry.index && !geometry.groups.length) return geometry;
    const cache = geometryState(geometry).ranges, key = `${start}:${count}:${mirrored}`;
    if (cache.has(key)) return cache.get(key);
    const slice = new THREE.BufferGeometry();
    if (indices) slice.setIndex(indexAttribute(indices, part.corners));
    for (const [name, attribute] of Object.entries(geometry.attributes)) {
        const values = new Float32Array(part.corners * attribute.itemSize);
        copyComponents(attribute, part.vertex, values, 0, part.corners);
        slice.setAttribute(name, new THREE.BufferAttribute(values, attribute.itemSize));
    }
    slice.morphAttributes = geometry.morphAttributes;
    cache.set(key, slice);
    return slice;
}

function copyComponents(attribute, vertex, values, from, to) {
    const stride = attribute.itemSize;
    const packed = packedArray(attribute);
    for (let i = from; i < to; i++) {
        const source = vertex(i);
        for (let k = 0; k < stride; k++) {
            values[i * stride + k] = packed ? packed[source * stride + k] : attribute.getComponent(source, k);
        }
    }
}

export function budget(pause) {
    let start = performance.now();
    return {
        due: () => !!pause && performance.now() - start >= 4,
        async yield() {
            await pause();
            start = performance.now();
        },
    };
}

const BATCH = 4096;

async function numberCorners(part, clock) {
    const {node: {geometry}, start, count, mirrored} = part;
    if (!geometry.index) {
        part.corners = count;
        part.vertex = i => start + frontCorner(i, mirrored);
        return;
    }
    const countPosition = geometry.attributes.position.count;
    const sourceToPart = new Uint32Array(countPosition);
    const vertices = new Uint32Array(Math.min(count, countPosition)), indices = new Uint32Array(count);
    const index = geometry.index.array;
    let corners = 0;
    for (let offset = 0; offset < count; offset += BATCH) {
        const stop = Math.min(count, offset + BATCH);
        for (let i = offset; i < stop; i++) {
            const source = index[start + frontCorner(i, mirrored)];
            if (!sourceToPart[source]) {
                vertices[corners] = source;
                sourceToPart[source] = ++corners;
            }
            indices[i] = sourceToPart[source] - 1;
        }
        if (clock.due()) await clock.yield();
    }
    Object.assign(part, {vertices: vertices.subarray(0, corners), indices, corners, vertex: i => vertices[i]});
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

export async function walkModelParts(root, plan, {pause, clock = budget(pause)} = {}) {
    const placed = new Set(placedCopies(plan).map(copy => copy.id));
    const robots = new Set();
    const proposed = new Set();
    const mobile = piece => ['mower', 'robot_vacuum', 'robot_mop'].includes(piece.object_kind);
    for (const b of plan.buildings || []) {
        const ghostWalls = new Set((b.walls || []).filter(wall => wall.state === 'ghost').map(wall => wall.id));
        for (const opening of b.openings || []) {
            const id = copyId({kind: 'opening', buildingId: b.id, pieceId: opening.id});
            if (opening.state === 'ghost' || ghostWalls.has(opening.wall)) proposed.add(id);
            else if (opening.model) placed.add(id);
        }
        for (const item of b.items || []) {
            const id = `item:${b.id}:${item.id}`;
            if (item.state === 'ghost') proposed.add(id);
            if (mobile(item)) robots.add(id);
        }
    }
    for (const kind of ['furniture', 'planting']) for (const piece of plan.site?.[kind] || []) {
        // The yard draws proposed pieces like settled ones, so they stay expected.
        if (kind === 'furniture' && mobile(piece)) robots.add(`${kind}:${piece.id}`);
    }
    for (const id of proposed) placed.delete(id);
    const copies = new Map(), alternates = new Map(), unowned = new Map(), skipped = {};
    const drawnNodes = new Set(), seen = new Set(), unsettled = new Set();
    const skip = reason => { skipped[reason] = (skipped[reason] || 0) + 1; };
    root.updateWorldMatrix(true, false);
    function* visit(node, owner = null, path = [], moving = null, cut = false) {
        yield;
        const d = node.userData;
        cut ||= d.viewingWalls === 'cut';
        const own = pointOwner(node);
        if (own && own !== owner) path = [];
        owner = own || owner;
        moving ||= movingReason(node) || (robots.has(owner) ? 'robot' : null);
        if (moving && placed.has(owner)) seen.add(owner);
        if (d.ghost || d.bakeOnlyReceiver) return;
        if (d.pendingImport) {
            if (owner && !cut) unsettled.add(owner);
            return;
        }
        if (node.isLOD) {
            // Low uses Far when supplied and otherwise uses Full.
            const far = node.levels.find(({object}) => object.userData.modelMaterialKey?.[1] === 'lod2.glb');
            const level = far || node.levels[0];
            if (level) {
                level.object.updateWorldMatrix(false, false);
                yield* visit(level.object, owner, path, moving, cut);
            }
            return;
        }
        const geometry = node.geometry;
        if (node.isMesh && geometry?.attributes.position && !node.layers.isEnabled(31) && !node.layers.isEnabled(SOURCE_LAYER)
            && !d.solarConduit && !d.solarConduitHalo) {
            const total = countOf(geometry);
            const first = geometry.drawRange.start, last = Math.min(total, first + geometry.drawRange.count);
            const entries = d.snapRanges || geometry.userData.snapRanges || [];
            const material = bakeAuthoredMaterial(root, node) || node.material;
            const fallback = moving || frameFallback(node, null, {pointWalk: true});
            const reason = materialSkip(material, node) || fallback;
            const mirrored = node.matrixWorld.determinant() < 0;
            const area = triangleArea(geometry, node.matrixWorld);
            const eligible = offset => !chartedFace(geometry, offset) && area(offset) >= minUnchartedArea;
            let rangeIndex = 0;
            for (let start = first; start + 2 < last;) {
                while (entries[rangeIndex]?.start + entries[rangeIndex]?.count <= start) rangeIndex++;
                const range = entries[rangeIndex];
                const inside = range?.start <= start;
                const end = Math.min(last, inside ? range.start + range.count : range?.start ?? last);
                if (start % 3 || end % 3) throw new Error('Baked model ranges must align with whole triangles.');
                const id = inside ? (range.fixtureModel != null ? `fixture:${range.fixtureModel}` : pieceId(range)) || owner : owner;
                const excluded = reason || (robots.has(id) ? 'robot' : null)
                    || (range?.ghost && inside || proposed.has(id) ? 'excluded from bake' : null)
                    || (id?.startsWith('planting:') ? 'plant' : null);
                if (placed.has(id)) {
                    seen.add(id);
                    drawnNodes.add(node);
                }
                if (excluded) {
                    if (placed.has(id) || excluded.startsWith('material shader hook:')) skip(excluded);
                } else {
                    // Geometry is in the garage door's bind pose. Only its bones move,
                    // so these checks and the exported triangles use the closed leaf.
                    let uncharted = start;
                    for (let offset = start; offset <= end; offset += 3) {
                        if (offset === end || !eligible(offset)) {
                            if (uncharted < offset) {
                                if (!id) {
                                    const label = `unowned solid: ${node.name || material.name || node.type}`;
                                    if (!unowned.has(node)) skip(label);
                                    unowned.set(node, label);
                                    break;
                                }
                                yield {id, node, start: uncharted, count: offset - uncharted, whole: uncharted === 0 && offset === total,
                                    matrix: node.matrixWorld.clone(), material, mirrored, moving: node.isSkinnedMesh, cut,
                                    path: [...path, (inside && range.partKey) || d.partKey || material.name]};
                            }
                            uncharted = offset + 3;
                        }
                        if (offset % (3 * 1024) === 0) yield;
                    }
                }
                start = end;
                yield;
            }
        }
        for (const child of node.children) {
            child.updateWorldMatrix(false, false);
            yield* visit(child, owner, owner ? [...path, child.name] : [], moving, cut);
        }
    }
    for (const part of visit(root)) {
        if (part) {
            await numberCorners(part, clock);
            const target = part.cut ? alternates : copies;
            if (!target.has(part.id)) target.set(part.id, []);
            target.get(part.id).push(part);
        }
        if (clock.due()) await clock.yield();
    }
    for (const id of unsettled) {
        copies.delete(id);
        alternates.delete(id);
    }
    const missing = new Set(unsettled);
    for (const id of placed) if (!seen.has(id) && !robots.has(id)) missing.add(id);
    return {copies, alternates, unowned, skipped, drawnNodes, missing: [...missing].sort(compare)};
}

function nodeWinding(front) {
    const geometry = new THREE.BufferGeometry();
    geometry.attributes = {...front.attributes};
    const count = countOf(front);
    const index = new Uint32Array(count);
    for (let i = 0; i < count; i++) index[i] = vertexAt(front, frontCorner(i, true));
    geometry.setIndex(indexAttribute(index, front.attributes.position.count));
    return geometry;
}

export async function modelCopies(root, plan, {pause} = {}) {
    const clock = budget(pause);
    const {copies, skipped, drawnNodes, missing} = await walkModelParts(root, plan, {clock});
    const ordered = [];
    for (const [id, parts] of [...copies].sort(([a], [b]) => compare(a, b))) {
        const meshes = [];
        for (const part of parts) {
            const source = geometryRange(part);
            const prepared = prepareGeometry(source, part.matrix);
            const front = prepared.geometry;
            meshes.push({path: part.path, geometry: part.mirrored ? nodeWinding(front) : front,
                front, part, points: prepared.points, orderKey: meshHash(prepared.geometryHash, part.matrix),
                matrix: part.matrix, material: part.material,
                addedTriangles: (countOf(front) - part.count) / 3});
            if (clock.due()) await clock.yield();
        }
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
        if (clock.due()) await clock.yield();
    }
    return Object.assign(ordered, {skipped, drawnNodes, missing});
}

export function placePoints(copies, {page}) {
    if (!Number.isSafeInteger(page) || page <= 0) throw new Error('Model points need a positive integer page size.');
    let total = 0;
    const models = [];
    for (const {id, count} of [...copies].sort((a, b) => compare(a.id, b.id))) {
        if (!count) continue;
        models.push({id, first: total, count});
        total += count;
    }
    return {models, vertexPages: Math.ceil(total / page ** 2), total};
}

export function pointTexel(number, {page, pages}) {
    const within = number % (page ** 2);
    return {page: pages + Math.floor(number / page ** 2), x: within % page, y: Math.floor(within / page)};
}

function checkCorners(part) {
    const position = part.node.geometry.attributes.position;
    const p = new THREE.Vector3();
    const at = i => p.fromBufferAttribute(position, part.vertex(i)).applyMatrix4(part.matrix);
    const min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
    const low = [0, 0, 0], high = [0, 0, 0];
    for (let i = 0; i < part.corners; i++) {
        at(i);
        for (let axis = 0; axis < 3; axis++) {
            const v = p.getComponent(axis);
            if (v < min[axis]) { min[axis] = v; low[axis] = i; }
            if (v > max[axis]) { max[axis] = v; high[axis] = i; }
        }
    }
    const chosen = new Set([...low, ...high]);
    const size = Math.min(16, part.corners);
    const spread = size - chosen.size;
    for (let i = 1; i <= spread; i++) chosen.add(Math.floor(i * (part.corners - 1) / (spread + 1)));
    for (let i = 0; chosen.size < size; i++) chosen.add(i);
    return [...chosen].map(i => [i, ...at(i).toArray()]);
}

export function pointMapRows(copies, {models}) {
    const counts = new Map(models.map(model => [model.id, model.count]));
    return copies.map(({id, meshes}) => ({
        id, count: counts.get(id), parts: meshes.map(mesh => {
            const parents = splitParents.get(mesh.front);
            return {corners: mesh.part.corners, sourceTriangles: mesh.part.count / 3, parents, triangles: parents && mesh.front.index.array,
                points: mesh.points.index.map(point => mesh.first + point), check: checkCorners(mesh.part)};
        }),
    }));
}

function matches(part, saved, world) {
    if (part.corners !== saved.corners || part.count / 3 !== saved.sourceTriangles) return false;
    const pos = part.node.geometry.attributes.position;
    for (const [i, x, y, z] of saved.check) {
        world.fromBufferAttribute(pos, part.vertex(i)).applyMatrix4(part.matrix);
        const distance = (world.x - x) ** 2 + (world.y - y) ** 2 + (world.z - z) ** 2;
        if (!(distance <= .001 ** 2)) return false;
    }
    return true;
}

async function litGeometry(part, saved, first, clock, attributeNames) {
    const {node: {geometry: source}, start, whole, mirrored, corners} = part;
    const split = !!saved.parents.length;
    const geometry = new THREE.BufferGeometry();
    geometry.name = source.name;
    const native = !split && (whole || !source.index);
    const numbers = new Int32Array(!split && whole ? source.attributes.position.count : saved.points.length);
    if (native && whole) {
        geometry.attributes = {...source.attributes};
        geometry.index = source.index;
        geometry.morphAttributes = source.morphAttributes;
        geometry.morphTargetsRelative = source.morphTargetsRelative;
        geometry.boundingBox = source.boundingBox?.clone() ?? null;
        geometry.boundingSphere = source.boundingSphere?.clone() ?? null;
        geometry.setDrawRange(source.drawRange.start, source.drawRange.count);
        for (const group of source.groups) geometry.addGroup(group.start, group.count, group.materialIndex);
    } else {
        for (const name of attributeNames ?? Object.keys(source.attributes)) {
            const attribute = source.attributes[name];
            if (!attribute) continue;
            const stride = attribute.itemSize;
            const values = new Float32Array(numbers.length * stride);
            const vertex = native ? i => start + i : part.vertex;
            for (let offset = 0; offset < corners; offset += BATCH) {
                copyComponents(attribute, vertex, values, offset, Math.min(corners, offset + BATCH));
                if (clock.due()) await clock.yield();
            }
            for (let offset = 0; offset < saved.parents.length; offset += 2 * BATCH) {
                const stop = Math.min(saved.parents.length, offset + 2 * BATCH);
                for (let i = offset; i < stop; i += 2) {
                    const dest = (corners + i / 2) * stride;
                    const a = saved.parents[i] * stride, b = saved.parents[i + 1] * stride;
                    for (let k = 0; k < stride; k++) values[dest + k] = (values[a + k] + values[b + k]) / 2;
                }
                if (clock.due()) await clock.yield();
            }
            geometry.setAttribute(name, new THREE.BufferAttribute(values, stride));
        }
        const triangles = split ? saved.triangles : part.indices;
        if (triangles) {
            const ArrayType = numbers.length > 65535 ? Uint32Array : Uint16Array;
            const index = new ArrayType(triangles.length);
            for (let offset = 0; offset < index.length; offset += BATCH) {
                const stop = Math.min(index.length, offset + BATCH);
                for (let i = offset; i < stop; i++) index[i] = triangles[frontCorner(i, mirrored)];
                if (clock.due()) await clock.yield();
            }
            geometry.setIndex(new THREE.BufferAttribute(index, 1));
        }
    }
    const dest = native ? (whole ? part.vertex : i => part.vertex(i) - start) : i => i;
    for (let offset = 0; offset < saved.points.length; offset += BATCH) {
        const stop = Math.min(saved.points.length, offset + BATCH);
        for (let i = offset; i < stop; i++) numbers[dest(i)] = first + saved.points[i];
        if (clock.due()) await clock.yield();
    }
    const attribute = new THREE.BufferAttribute(numbers, 1);
    attribute.gpuType = THREE.IntType;
    geometry.setAttribute('bakedPoint', attribute);
    return geometry;
}

// Call pieceVisibility.restore() before binding against the original buffers,
// then call pieceVisibility.apply(). Split and ranged parts own their positions,
// so the caller drawing those parts must apply their visibility itself.
export async function applyPoints(root, plan, file, models, {pause, attributes} = {}) {
    const clock = budget(pause);
    const {copies, alternates, unowned} = await walkModelParts(root, plan, {clock});
    const world = new THREE.Vector3(), lit = [], unlit = [];
    const byId = new Map(models.map(model => [model.id, model]));
    const ids = new Set([...byId.keys(), ...copies.keys()]);
    for (const id of ids) {
        const parts = copies.get(id), model = byId.get(id), saved = file?.get(id);
        if (!parts || !model || !saved || model.count !== saved.count
            || model.first + model.count > 2 ** 31 || parts.length !== saved.parts.length) {
            unlit.push({id, reason: parts ? 'Baked points are missing or do not cover every drawn part'
                : 'Model missing from the scene'});
            continue;
        }
        const used = new Set(), pairs = [];
        for (const part of parts) {
            let i = 0;
            for (; i < saved.parts.length; i++) {
                if (!used.has(i) && matches(part, saved.parts[i], world)) break;
                if (clock.due()) await clock.yield();
            }
            if (i === saved.parts.length) break;
            used.add(i);
            pairs.push([part, saved.parts[i]]);
            if (clock.due()) await clock.yield();
        }
        if (pairs.length !== parts.length) {
            unlit.push({id, reason: 'A drawn part differs from the baked model'});
            continue;
        }
        // A cutaway may show a second copy of an opening. Its exact matching
        // ranges reuse the physical opening's numbers without adding blockers.
        for (const part of alternates.get(id) || []) {
            let row;
            for (const candidate of saved.parts) {
                if (matches(part, candidate, world)) { row = candidate; break; }
                if (clock.due()) await clock.yield();
            }
            if (row) pairs.push([part, row]);
        }
        const bound = [];
        for (const [part, row] of pairs) {
            const {node, start, count, matrix, material, moving} = part;
            const names = attributes?.(node, node.material);
            const geometry = await litGeometry(part, row, model.first, clock, names);
            bound.push({node, start, count, matrix, material, moving, geometry});
        }
        lit.push({id, parts: bound});
        if (clock.due()) await clock.yield();
    }
    return {lit, unlit, unowned};
}
