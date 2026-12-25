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

function components(attribute, vertices, extra = 0) {
    const values = new Float32Array((vertices.length + extra) * attribute.itemSize);
    vertices.forEach((vertex, i) => {
        for (let k = 0; k < attribute.itemSize; k++) {
            values[i * attribute.itemSize + k] = attribute.getComponent(vertex, k);
        }
    });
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
    const vertices = Array.from({length: position.count}, (_, i) => i);
    const positions = components(position, vertices);
    const distance = triangleEdges(positions, transform, maxFeet);
    const total = countOf(geometry);
    let needsSplit = false;
    for (let i = 0; i + 2 < total && !needsSplit; i += 3) {
        const a = vertexAt(geometry, i), b = vertexAt(geometry, i + 1), c = vertexAt(geometry, i + 2);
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
        const data = name === 'position' ? new Float32Array(coords) : components(attribute, vertices, parents.length);
        if (name !== 'position') parents.forEach(([a, b], j) => {
            const dest = (vertices.length + j) * stride;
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
const NORMAL_DOT = Math.cos(15 * Math.PI / 180);
const cellKey = (x, y, z) => `${x}:${y}:${z}`;

export function pointsOf(geometry, matrix = null) {
    const {position: pos, normal: nor} = geometry.attributes;
    const linear = matrix && new THREE.Matrix3().setFromMatrix4(matrix);
    const normalMatrix = matrix && new THREE.Matrix3().getNormalMatrix(matrix);
    const index = new Uint32Array(pos.count);
    const position = [], normal = [], cells = new Map();
    const p = new THREE.Vector3(), n = new THREE.Vector3();
    for (let i = 0; i < pos.count; i++) {
        p.fromBufferAttribute(pos, i);
        if (linear) p.applyMatrix3(linear);
        if (nor) n.fromBufferAttribute(nor, i);
        if (normalMatrix) n.applyMatrix3(normalMatrix);
        n.normalize();
        const x = Math.floor(p.x / MERGE_DISTANCE), y = Math.floor(p.y / MERGE_DISTANCE), z = Math.floor(p.z / MERGE_DISTANCE);
        let first = Infinity;
        for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) for (let dz = -1; dz <= 1; dz++) {
            const candidates = cells.get(cellKey(x + dx, y + dy, z + dz));
            if (!candidates) continue;
            for (const number of candidates) {
                const j = 3 * number;
                if (number >= first || (p.x - position[j]) ** 2 + (p.y - position[j + 1]) ** 2
                    + (p.z - position[j + 2]) ** 2 > MERGE_DISTANCE ** 2) continue;
                if (n.x * normal[j] + n.y * normal[j + 1] + n.z * normal[j + 2] >= NORMAL_DOT
                    || n.x === normal[j] && n.y === normal[j + 1] && n.z === normal[j + 2]) first = number;
            }
        }
        if (first === Infinity) {
            first = position.length / 3;
            position.push(p.x, p.y, p.z);
            normal.push(n.x, n.y, n.z);
            const key = cellKey(x, y, z);
            if (!cells.has(key)) cells.set(key, []);
            cells.get(key).push(first);
        }
        index[i] = first;
    }
    return {count: position.length / 3, index, position: new Float32Array(position), normal: new Float32Array(normal)};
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

const ranges = new WeakMap();
function geometryRange(geometry, start, end) {
    if (start === 0 && end === countOf(geometry) && !geometry.groups.length
        && geometry.drawRange.start === 0 && geometry.drawRange.count >= end) return geometry;
    if (!ranges.has(geometry)) ranges.set(geometry, new Map());
    const cache = ranges.get(geometry), key = `${start}:${end}`;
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

const subdivisions = new WeakMap();
function splitForWorld(geometry, matrix) {
    if (!subdivisions.has(geometry)) subdivisions.set(geometry, {byMetric: new Map(), results: new Set()});
    const {byMetric, results} = subdivisions.get(geometry);
    const e = matrix.elements;
    const axes = [0, 4, 8].map(i => new THREE.Vector3(e[i], e[i + 1], e[i + 2]));
    const metric = axes.flatMap((a, i) => axes.slice(i).map(b => a.dot(b))).join();
    if (byMetric.has(metric)) return byMetric.get(metric);
    let result = splitLongEdges(geometry, matrix);
    for (const prior of results) {
        // Identical indexed output also implies the same ordered midpoints.
        const a = prior.index.array, b = result.index?.array;
        if (b && prior !== geometry && result !== geometry && a.length === b.length
            && a.every((vertex, i) => vertex === b[i])) {
            result = prior;
            break;
        }
    }
    if (result !== geometry) results.add(result);
    byMetric.set(metric, result);
    return result;
}

function copyHash(meshes) {
    const hash = fingerprint();
    for (const {geometry, matrix} of meshes) {
        hash.add(new Float64Array(matrix.elements.map(rounded)));
        for (const name of ['position', 'normal']) {
            const a = geometry.attributes[name];
            const values = new Float64Array(a ? 3 * a.count : 0);
            for (let i = 0; i < values.length; i++) values[i] = rounded(a.getComponent(Math.floor(i / 3), i % 3));
            hash.add(JSON.stringify([name, values.length]));
            hash.add(values);
        }
        hash.add(JSON.stringify([!!geometry.index, countOf(geometry)]));
        if (geometry.index) hash.add(new Uint32Array(geometry.index.array));
    }
    return hash.key();
}

export function modelCopies(root, plan) {
    root.updateWorldMatrix(true, true);
    const doors = openingDoors(plan);
    const placed = new Set(placedCopies(plan).map(copy => copy.id));
    for (const b of plan.buildings || []) for (const opening of b.openings || []) {
        if (opening.model) placed.add(copyId({kind: 'opening', buildingId: b.id, pieceId: opening.id}));
    }
    const copies = new Map(), skipped = {}, drawnNodes = new Set();
    function visit(node, owner = null, path = [], moving = null, fixture = null) {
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
            if (level) visit(level.object, owner, path, moving, fixture);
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
                const split = splitForWorld(source, matrix);
                if (!copies.has(id)) copies.set(id, []);
                const modelPath = [...path, range.partKey || d.partKey || material.name];
                copies.get(id).push({path: modelPath, geometry: split, matrix, material,
                    source: node, addedTriangles: (countOf(split) - countOf(source)) / 3});
            }
        }
        node.children.forEach((child, i) => visit(child, owner, owner ? [...path, i] : [], moving, fixture));
    }
    visit(root);
    const ordered = [...copies].sort(([a], [b]) => compare(a, b)).map(([id, meshes]) => {
        meshes.sort((a, b) => {
            for (let i = 0; i < Math.min(a.path.length, b.path.length); i++) {
                const left = a.path[i], right = b.path[i];
                const order = typeof left === typeof right ? compare(left, right) : compare(typeof left, typeof right);
                if (order) return order;
            }
            return a.path.length - b.path.length
                || compare(a.orderKey ??= copyHash([a]), b.orderKey ??= copyHash([b]));
        });
        let count = 0, addedTriangles = 0;
        for (const mesh of meshes) {
            mesh.points = pointsOf(mesh.geometry, mesh.matrix);
            mesh.first = count;
            count += mesh.points.count;
            addedTriangles += mesh.addedTriangles;
        }
        return {id, meshes, hash: copyHash(meshes), count, addedTriangles};
    });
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
