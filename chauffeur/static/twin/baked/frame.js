import * as THREE from 'three';
import {SOURCE_LAYER} from '../fixture_models.js';
import {authoredBakeGeometry, bakeAuthoredGlow, lightingMaterialSource} from '../bake/source.js';
import {programReady, waitForLinks} from '../program_links.js';
import {taskYielder} from '../task_yielder.js';
import {loadingPause} from '../loading_budget.js';
import {bakedMaterial, frameBindings, richKind} from './frame_material.js';
import {createBakedPlants, isBakedPlantCard} from './plants.js';
import {
    applyPoints, budget, chartPage, frameFallback, frontCorner, hasChartAttributes, minUnchartedArea, triangleArea,
} from './model_points.js';

const countOf = geometry => geometry.index?.count ?? geometry.attributes.position.count;
const vertexAt = (geometry, corner) => geometry.index?.getX(corner) ?? corner;
const neutralPlane = 1e6 * .3048;
const pickLayer = 31;
const batchSize = 1024;
const isVisible = mesh => {
    if (mesh.material?.visible === false) return false;
    for (let node = mesh; node; node = node.parent) if (!node.visible) return false;
    return true;
};
const isShown = mesh => !!(mesh.layers.mask & 1) && isVisible(mesh);

function* spans(mesh, parts, pages, area, geometry = mesh.geometry) {
    const first = geometry.drawRange.start, last = Math.min(countOf(geometry), first + geometry.drawRange.count);
    const owners = geometry === mesh.geometry ? mesh.userData.snapRanges || geometry.userData.snapRanges || []
        : geometry.userData.snapRanges || [];
    const classify = i => {
        if (!area) return 'low';
        const page = chartPage(geometry, i);
        if (page >= 0) return page < pages ? 'surface' : 'low';
        return area(i) < minUnchartedArea ? 'omitted' : 'low';
    };
    let ownerIndex = 0, partIndex = 0, rangeIndex = 0;
    for (let start = first; start + 2 < last;) {
        while (owners[ownerIndex]?.start + owners[ownerIndex]?.count <= start) ownerIndex++;
        const range = owners[ownerIndex], part = parts[partIndex];
        const owner = range?.start <= start ? range : mesh.userData;
        let end = Math.min(last, range ? range.start > start ? range.start : range.start + range.count : last);
        const coverage = part?.ranges?.[rangeIndex];
        const coveredStart = coverage?.start ?? part?.start;
        if (coveredStart === start) {
            // Submit all the part's faces once, then classify only the gaps.
            if (rangeIndex === 0) {
                const drawGeometry = part.geometry;
                const at = drawGeometry.drawRange.start;
                const count = Math.min(countOf(drawGeometry) - at, drawGeometry.drawRange.count);
                yield {owner, geometry: drawGeometry, start: at, count, kind: 'model', moving: part.moving,
                    sourceStart: start, sourceEnd: part.ranges?.at(-1).end ?? start + part.count, sourceRanges: part.ranges};
            }
            start = coverage?.end ?? start + part.count;
            if (++rangeIndex >= (part.ranges?.length ?? 1)) {
                partIndex++;
                rangeIndex = 0;
            }
            continue;
        }
        if (part) end = Math.min(end, coveredStart);
        const rowKind = classify(start);
        let stop = start + 3;
        // Even a single enormous receiver must periodically yield during classification.
        while (stop + 2 < end && stop - start < batchSize * 3 &&
            classify(stop) === rowKind) stop += 3;
        yield {owner, geometry, start, count: stop - start, kind: rowKind, sourceStart: start, sourceEnd: stop};
        start = stop;
    }
}

function coversCorner(row, corner) {
    if (!row.pieceVisible || corner < row.sourceStart || corner >= row.sourceEnd) return false;
    if (!row.sourceRanges) return true;
    let low = 0, high = row.sourceRanges.length;
    while (low < high) {
        const mid = (low + high) >>> 1;
        const {start, end} = row.sourceRanges[mid];
        if (corner < start) high = mid;
        else if (corner >= end) low = mid + 1;
        else return true;
    }
    return false;
}

function attributes(geometry, kind, material, rich = null) {
    if (kind === 'low') return Object.keys(geometry.attributes).filter(name => name !== 'bakedPoint');
    const names = ['position'];
    if (rich !== 'glass' && rich !== 'water') {
        if (kind === 'surface') names.push('uv3', 'lmLightPage');
        else names.push('bakedPoint');
    }
    if (rich) names.push('normal');
    const maps = rich
        ? [material.map, material.alphaMap, material.normalMap, material.roughnessMap, material.metalnessMap]
        : [material.map, material.alphaMap];
    for (const map of maps) {
        if (map) names.push(map.channel ? `uv${map.channel}` : 'uv');
    }
    if (frameBindings(material).some(([name]) => name.startsWith('weather-surface'))) names.push('normal', 'weatherOpen');
    return [...new Set(names)].filter(name => geometry.attributes[name]);
}

async function packAttribute(name, array, clock) {
    // UNORM/SNORM and unnormalized bytes are only used where they round-trip
    // the data. Sloped normals and fractional cover can affect snow and rain.
    const signed = name === 'normal';
    const bytes = new (signed ? Int8Array : Uint8Array)(array.length);
    for (let start = 0; start < array.length; start += batchSize) {
        const stop = Math.min(array.length, start + batchSize);
        for (let i = start; i < stop; i++) {
            const value = array[i], byte = signed ? Math.round(value * 127) : value;
            if (signed ? byte < -127 || byte > 127 || Math.fround(byte / 127) !== value
                : !Number.isInteger(value) || value < 0 || value > 255) return array;
            bytes[i] = byte;
        }
        if (clock.due()) await clock.yield();
    }
    return bytes;
}

async function buildCaptureEntry(batch, captureMaterial, places, clock = null) {
    const srcGeo = batch.mesh.geometry;
    const captureGeo = new THREE.BufferGeometry();
    // Share vertex attributes directly with the display batch (zero duplicate vertex memory).
    const needAttrs = ['position', 'color', 'uv', 'uv1', 'uv2', 'uv3', 'lmLightPage', 'bakedPoint', 'bakedGlow', 'weatherOpen', 'normal'];
    if (batch.mesh.isSkinnedMesh) needAttrs.push('skinIndex', 'skinWeight');
    for (const name of needAttrs) {
        if (srcGeo.attributes[name]) captureGeo.setAttribute(name, srcGeo.attributes[name]);
    }
    const placesList = places || [];
    const findRoomIndex = box => {
        if (placesList.length <= 1 || !box || box.isEmpty()) return -1;
        const c = box.getCenter(new THREE.Vector3());
        for (let i = 1; i < placesList.length; i++) {
            const p = placesList[i];
            if (box.min.x >= p.box.min.x - 0.15 && box.max.x <= p.box.max.x + 0.15
                && box.min.y >= p.box.min.y - 0.15 && box.max.y <= p.box.max.y + 0.15
                && box.min.z >= p.box.min.z - 0.15 && box.max.z <= p.box.max.z + 0.15) {
                return p.index;
            }
        }
        // Check if strictly inside a room by center when box is small
        const sz = box.getSize(new THREE.Vector3());
        if (sz.x < 4 && sz.y < 4 && sz.z < 4) {
            for (let i = 1; i < placesList.length; i++) {
                if (placesList[i].box.containsPoint(c)) return placesList[i].index;
            }
        }
        return -1;
    };

    const chunks = [];
    const saved = batch.saved;
    let captureSaved = saved;
    const posAttr = srcGeo.attributes.position;
    const matW = batch.parent.matrixWorld;
    const tmpA = new THREE.Vector3(), tmpB = new THREE.Vector3(), tmpC = new THREE.Vector3();

    // Check if any row is huge (>2048 tris and >6 m span) and benefits from spatial chunking.
    let needsSpatialReorder = false;
    for (const entry of batch.rows) {
        const count = entry.end - entry.start;
        if (count > 6144 && entry.worldBox && !entry.worldBox.isEmpty()) {
            const sz = entry.worldBox.getSize(new THREE.Vector3());
            if (Math.max(sz.x, sz.y, sz.z) > 6) { needsSpatialReorder = true; break; }
        }
    }

    if (needsSpatialReorder) {
        captureSaved = new saved.constructor(saved.length);
        let writeCursor = 0;
        const CELL = 4.0;
        for (const entry of batch.rows) {
            const count = entry.end - entry.start;
            const sz = entry.worldBox ? entry.worldBox.getSize(new THREE.Vector3()) : null;
            if (count <= 6144 || !sz || Math.max(sz.x, sz.y, sz.z) <= 6) {
                captureSaved.set(saved.subarray(entry.start, entry.end), writeCursor);
                chunks.push({
                    row: entry.row,
                    box: entry.worldBox,
                    roomIndex: findRoomIndex(entry.worldBox),
                    start: writeCursor,
                    count,
                });
                writeCursor += count;
            } else {
                const buckets = new Map();
                for (let i = entry.start; i + 2 < entry.end; i += 3) {
                    const i0 = saved[i], i1 = saved[i + 1], i2 = saved[i + 2];
                    tmpA.fromBufferAttribute(posAttr, i0).applyMatrix4(matW);
                    tmpB.fromBufferAttribute(posAttr, i1).applyMatrix4(matW);
                    tmpC.fromBufferAttribute(posAttr, i2).applyMatrix4(matW);
                    const gx = Math.floor((tmpA.x + tmpB.x + tmpC.x) / (3 * CELL));
                    const gy = Math.floor((tmpA.y + tmpB.y + tmpC.y) / (3 * CELL));
                    const gz = Math.floor((tmpA.z + tmpB.z + tmpC.z) / (3 * CELL));
                    const key = `${gx}:${gy}:${gz}`;
                    let b = buckets.get(key);
                    if (!b) { b = {tris: [], box: new THREE.Box3()}; buckets.set(key, b); }
                    b.tris.push(i0, i1, i2);
                    b.box.expandByPoint(tmpA).expandByPoint(tmpB).expandByPoint(tmpC);
                    if (((i - entry.start) / 3) % batchSize === 0 && clock?.due()) await clock.yield();
                }
                for (const b of buckets.values()) {
                    const start = writeCursor;
                    for (let k = 0; k < b.tris.length; k++) captureSaved[writeCursor++] = b.tris[k];
                    chunks.push({
                        row: entry.row,
                        box: b.box,
                        roomIndex: findRoomIndex(b.box),
                        start,
                        count: b.tris.length,
                    });
                    if (clock?.due()) await clock.yield();
                }
            }
            if (clock?.due()) await clock.yield();
        }
    } else {
        for (const entry of batch.rows) {
            chunks.push({
                row: entry.row,
                box: entry.worldBox,
                roomIndex: findRoomIndex(entry.worldBox),
                start: entry.start,
                count: entry.end - entry.start,
            });
        }
    }

    const dynamic = chunks.length > 1;
    const captureIndex = dynamic
        ? new THREE.BufferAttribute(new captureSaved.constructor(captureSaved.length), 1).setUsage(THREE.DynamicDrawUsage)
        : new THREE.BufferAttribute(captureSaved, 1);
    captureGeo.setIndex(captureIndex);
    captureGeo.boundingBox = srcGeo.boundingBox;
    captureGeo.boundingSphere = srcGeo.boundingSphere;

    const proxy = batch.mesh.isSkinnedMesh
        ? new THREE.SkinnedMesh(captureGeo, captureMaterial)
        : new THREE.Mesh(captureGeo, captureMaterial);
    if (proxy.isSkinnedMesh) {
        proxy.bindMode = batch.mesh.bindMode;
        proxy.bind(batch.mesh.skeleton, batch.mesh.bindMatrix);
    }
    proxy.name = 'Baked capture proxy';
    proxy.frustumCulled = false;
    proxy.matrixAutoUpdate = false;
    return {
        batch,
        proxy,
        geometry: captureGeo,
        material: captureMaterial,
        chunks,
        captureSaved,
        captureIndex,
        dynamic,
        isModel: batch.rows[0]?.row?.kind === 'model',
        lastChunks: [],
        selected: [],
        lastWritten: 0,
    };
}

async function makeBatch(rows, layout, parent, material, clock, depth = false, draftTable = null, usedPlaces = null, richBoxesByIndex = null, richAreaByIndex = null) {
    const geometry = new THREE.BufferGeometry();
    const sourceNode = rows[0].record?.node;
    const mesh = rows[0].moving ? new THREE.SkinnedMesh(geometry, material) : new THREE.Mesh(geometry, material);
    if (mesh.isSkinnedMesh) {
        mesh.bindMode = sourceNode.bindMode;
        mesh.bind(sourceNode.skeleton, sourceNode.bindMatrix);
        mesh.frustumCulled = false;
    }
    const local = new THREE.Matrix4(), normalMatrix = new THREE.Matrix3(), vector = new THREE.Vector3();
    const worldPos = new THREE.Vector3(), worldNor = new THREE.Vector3(), worldNorMatrix = new THREE.Matrix3();
    const negNor = new THREE.Vector3();
    const triA = new THREE.Vector3(), triB = new THREE.Vector3(), triC = new THREE.Vector3();
    const inverse = parent.matrixWorld.clone().invert();
    const bounds = new THREE.Box3();
    const batchRich = rows[0].rich || null;
    const placeCount = draftTable?.places?.length ?? 0;
    const placeArrayType = placeCount > 255 ? Uint16Array : Uint8Array;
    let vertices = 0, corners = 0;
    for (const {geometry, start, count, selected} of rows) {
        vertices += !selected && geometry.index && start === 0 && count === geometry.index.count
            ? geometry.attributes.position.count : count;
        corners += count;
        if (clock.due()) await clock.yield();
    }
    const rowsForDraw = [], buffers = [];
    for (const [name, size] of layout) {
        const ArrayType = name === 'bakedPoint' ? Int32Array : name === 'bakedPlace' ? placeArrayType : Float32Array;
        buffers.push(new ArrayType(vertices * size));
        if (clock.due()) await clock.yield();
    }
    const saved = new (vertices <= 65535 ? Uint16Array : Uint32Array)(corners);
    let vertexOffset = 0, indexOffset = 0;
    for (const segment of rows) {
        const row = segment.row || segment;
        const {geometry: source, start, count: cornerCount, selected} = segment;
        const native = !selected && source.index && start === 0 && cornerCount === source.index.count;
        const count = native ? source.attributes.position.count : cornerCount;
        local.multiplyMatrices(inverse, row.record.node.matrixWorld);
        normalMatrix.getNormalMatrix(local);
        worldNorMatrix.getNormalMatrix(row.record.node.matrixWorld);
        const mirrored = local.determinant() < 0;
        const worldBox = new THREE.Box3();
        const posAttrForBox = source.attributes.position;
        const readPosForBox = posAttrForBox === row.record.geometry.attributes.position ? row.record.readPosition : null;
        for (let i = 0; i < count; i++) {
            const corner = selected ? selected[Math.floor(i / 3)] + i % 3 : start + i;
            const vertex = native ? i : vertexAt(source, corner);
            if (readPosForBox) readPosForBox(vertex, worldPos);
            else worldPos.fromBufferAttribute(posAttrForBox, vertex);
            worldBox.expandByPoint(worldPos.applyMatrix4(row.record.node.matrixWorld));
            if ((i + 1) % batchSize === 0 && clock.due()) await clock.yield();
        }
        for (let k = 0; k < layout.length; k++) {
            const [name, size] = layout[k], attribute = source.attributes[name], array = buffers[k];
            const bakedColor = row.kind !== 'low' && name === 'color';
            const readPosition = (name === 'position' || name === 'bakedPlace')
                && source.attributes.position === row.record.geometry.attributes.position
                ? row.record.readPosition : null;
            if (name === 'bakedPlace') {
                const posAttr = source.attributes.position;
                const norAttr = source.attributes.normal;
                const isWater = row.rich === 'water';
                const isGlass = row.rich === 'glass';
                const forcedExterior = row.record.source.userData?.reflection?.kind === 'exterior';
                const isInteriorRun = row.owner?.kind === 'run' || row.record.node.userData?.kind === 'run';
                const segCentre = worldBox.isEmpty() ? new THREE.Vector3() : worldBox.getCenter(new THREE.Vector3());
                const toCentre = new THREE.Vector3();
                const rowPlaces = new Set();
                for (let i = 0; i < count; i++) {
                    let assigned = 0;
                    if (isWater || forcedExterior || !draftTable) {
                        assigned = 0;
                    } else {
                        const corner = selected ? selected[Math.floor(i / 3)] + i % 3 : start + i;
                        const vertex = native ? i : vertexAt(source, corner);
                        if (readPosition) readPosition(vertex, worldPos);
                        else worldPos.fromBufferAttribute(posAttr, vertex);
                        worldPos.applyMatrix4(row.record.node.matrixWorld);
                        if (norAttr) {
                            worldNor.fromBufferAttribute(norAttr, vertex).applyNormalMatrix(worldNorMatrix).normalize();
                        } else {
                            worldNor.set(0, 1, 0);
                        }
                        if (isGlass) {
                            const p1 = draftTable.placeForPoint(worldPos, worldNor);
                            negNor.copy(worldNor).negate();
                            const p2 = draftTable.placeForPoint(worldPos, negNor);
                            if (isInteriorRun) {
                                assigned = p1 || p2 || draftTable.placeForPoint(segCentre);
                            } else {
                                assigned = (p1 === 0 || p2 === 0) ? 0 : p1;
                            }
                        } else {
                            // Nudge boundary vertices 2 cm toward the piece's centre so room-edge floor/counter
                            // vertices never fall outside their room polygon into yard index 0.
                            toCentre.subVectors(segCentre, worldPos);
                            const dist = toCentre.length();
                            if (dist > 1e-4) worldPos.addScaledVector(toCentre, Math.min(0.02, dist * 0.25) / dist);
                            assigned = draftTable.placeForPoint(worldPos, worldNor);
                        }
                    }
                    array[vertexOffset + i] = assigned;
                    rowPlaces.add(assigned);
                    if ((i + 1) % batchSize === 0 && clock.due()) await clock.yield();
                }
                if (richAreaByIndex) {
                    const readPos = readPosition;
                    const readWorld = (v, out) => {
                        if (readPos) readPos(v, out);
                        else out.fromBufferAttribute(posAttr, v);
                        return out.applyMatrix4(row.record.node.matrixWorld);
                    };
                    for (let t = 0; t + 2 < cornerCount; t += 3) {
                        const lv0 = native ? source.index.getX(t) : t;
                        const lv1 = native ? source.index.getX(t + 1) : t + 1;
                        const lv2 = native ? source.index.getX(t + 2) : t + 2;
                        const sv0 = native ? lv0 : vertexAt(source, selected ? selected[t / 3] : start + t);
                        const sv1 = native ? lv1 : vertexAt(source, selected ? selected[t / 3] + 1 : start + t + 1);
                        const sv2 = native ? lv2 : vertexAt(source, selected ? selected[t / 3] + 2 : start + t + 2);
                        readWorld(sv0, triA);
                        readWorld(sv1, triB).sub(triA);
                        readWorld(sv2, triC).sub(triA);
                        const thirdArea = triB.cross(triC).length() / 6;
                        if (thirdArea > 0) {
                            const p0 = array[vertexOffset + lv0];
                            const p1 = array[vertexOffset + lv1];
                            const p2 = array[vertexOffset + lv2];
                            richAreaByIndex.set(p0, (richAreaByIndex.get(p0) || 0) + thirdArea);
                            richAreaByIndex.set(p1, (richAreaByIndex.get(p1) || 0) + thirdArea);
                            richAreaByIndex.set(p2, (richAreaByIndex.get(p2) || 0) + thirdArea);
                        }
                        if (((t / 3) + 1) % batchSize === 0 && clock.due()) await clock.yield();
                    }
                }
                if (usedPlaces) {
                    for (const pIdx of rowPlaces) {
                        usedPlaces.add(pIdx);
                        if (richBoxesByIndex && !worldBox.isEmpty()) {
                            let list = richBoxesByIndex.get(pIdx);
                            if (!list) { list = []; richBoxesByIndex.set(pIdx, list); }
                            list.push(worldBox);
                        }
                    }
                }
                if (clock.due()) await clock.yield();
                continue;
            }
            for (let i = 0; i < count; i++) {
                const corner = selected ? selected[Math.floor(i / 3)] + i % 3 : start + i;
                const vertex = native ? i : vertexAt(source, corner);
                const at = (vertexOffset + i) * size;
                if (name === 'position' || name === 'normal') {
                    if (readPosition) readPosition(vertex, vector);
                    else vector.fromBufferAttribute(attribute, vertex);
                    if (name === 'position') bounds.expandByPoint(vector.applyMatrix4(local));
                    else vector.applyNormalMatrix(normalMatrix).normalize();
                    // Written here, not with toArray: that shared function sees every array type
                    // and took about half of the whole batch step on a real house.
                    array[at] = vector.x;
                    array[at + 1] = vector.y;
                    array[at + 2] = vector.z;
                } else if (bakedColor) {
                    const rgb = row.record.color;
                    const useColors = row.record.source.vertexColors && attribute;
                    array[at] = rgb.r * (useColors ? attribute.getX(vertex) : 1);
                    array[at + 1] = rgb.g * (useColors ? attribute.getY(vertex) : 1);
                    array[at + 2] = rgb.b * (useColors ? attribute.getZ(vertex) : 1);
                    if (size === 4) array[at + 3] = attribute.getW(vertex);
                } else if (name === 'bakedGlow') array.set(row.record.glow, at);
                else for (let j = 0; j < size; j++) array[at + j] = attribute.getComponent(vertex, j);
                if ((i + 1) % batchSize === 0 && clock.due()) await clock.yield();
            }
            if (clock.due()) await clock.yield();
        }
        for (let i = 0; i < cornerCount; i++) {
            const offset = frontCorner(i, mirrored);
            saved[indexOffset + i] = vertexOffset + (native ? source.index.getX(offset) : offset);
            if ((i + 1) % batchSize === 0 && clock.due()) await clock.yield();
        }
        rowsForDraw.push({row, start: indexOffset, end: indexOffset + cornerCount, shown: true, worldBox});
        indexOffset += cornerCount;
        vertexOffset += count;
        if (clock.due()) await clock.yield();
    }
    for (const [i, [name, size]] of layout.entries()) {
        const allowPack = !depth && rows[0].kind !== 'low'
            && (name === 'lmLightPage' || name === 'weatherOpen' || (name === 'normal' && !batchRich));
        const packed = allowPack ? await packAttribute(name, buffers[i], clock) : buffers[i];
        const attribute = new THREE.BufferAttribute(packed, size, packed instanceof Int8Array);
        if (name === 'bakedPoint') attribute.gpuType = THREE.IntType;
        geometry.setAttribute(name, attribute);
    }
    const working = new saved.constructor(corners);
    for (let offset = 0; offset < corners; offset += batchSize) {
        working.set(saved.subarray(offset, offset + batchSize), offset);
        if (clock.due()) await clock.yield();
    }
    const index = new THREE.BufferAttribute(working, 1).setUsage(THREE.DynamicDrawUsage);
    geometry.setIndex(index);
    geometry.boundingBox = bounds;
    geometry.boundingSphere = bounds.getBoundingSphere(new THREE.Sphere());
    mesh.name = depth ? 'Baked depth' : mesh.isSkinnedMesh ? 'Baked moving door' : 'Baked colour';
    const {record: first} = rows[0].row || rows[0];
    mesh.layers.mask = first.mask;
    mesh.renderOrder = first.node.renderOrder;
    if (!depth) {
        mesh.castShadow = first.castShadow;
        mesh.receiveShadow = first.receiveShadow;
    }
    const batch = {mesh, rows: rowsForDraw, index, saved, parent, dirty: true};
    const sources = new Set(), ranges = [];
    for (const {row, start, end} of rowsForDraw) {
        const range = {...row.owner, start, count: end - start};
        Object.defineProperty(range, 'frameRow', {value: row});
        ranges.push(range);
        row.record.batches.add(batch);
        if (!depth && !sources.has(row.record)) {
            sources.add(row.record);
            row.record.colorBatches.push(batch);
        }
        if (clock.due()) await clock.yield();
    }
    mesh.userData.snapRanges = ranges;
    mesh.userData.setRangeVisibility = depth ? () => {} : (range, visible) => {
        const row = range.frameRow;
        if (row.pieceVisible === visible) return;
        row.pieceVisible = visible;
        for (const batch of row.record.batches) batch.dirty = true;
    };
    mesh.raycast = depth ? () => {} : (raycaster, hits) => {
        if (!isVisible(mesh)) return;
        for (const record of sources) {
            const {node, colorBatches, rayRows} = record;
            if (!record.draw || node.layers.test(raycaster.layers) || !isVisible(node)) continue;
            // All batches for this source share its parent and layers. Only
            // the first visible batch dispatches, even for the arrow mesh list.
            if (colorBatches.find(candidate => isVisible(candidate.mesh)) !== batch) continue;
            const sourceHits = [];
            node.raycast(raycaster, sourceHits);
            for (const hit of sourceHits) {
                const corner = hit.faceIndex * 3;
                if (rayRows.some(row => coversCorner(row, corner))) hits.push(hit);
            }
        }
    };
    return batch;
}

function updateBatch(batch, depthFirst, depth = false) {
    let active = 0;
    for (const entry of batch.rows) {
        const {row, start, end} = entry;
        const record = row.record;
        const shown = record.draw && row.pieceVisible && (!depth || depthFirst && record.settled);
        if (shown) active++;
        if (entry.shown === shown) continue;
        entry.shown = shown;
        if (shown) batch.index.array.set(batch.saved.subarray(start, end), start);
        else batch.index.array.fill(batch.saved[start], start, end);
        batch.index.addUpdateRange(start, end - start);
        batch.index.needsUpdate = true;
    }
    batch.mesh.visible = active > 0;
    batch.dirty = false;
}

function drawCounts(mesh, material = mesh.material) {
    if (mesh.isSprite) return {draws: 1, triangles: 2};
    const geometry = mesh.geometry;
    if (!mesh.isMesh || !geometry?.attributes.position) return {draws: 1, triangles: 0};
    const {start, count} = geometry.drawRange;
    const end = Math.min(countOf(geometry), start + count);
    const passCount = m => m.transparent && m.side === THREE.DoubleSide && !m.forceSinglePass ? 2 : 1;
    const groups = Array.isArray(material) ? geometry.groups : [{start, count: end - start, materialIndex: 0}];
    let draws = 0, triangles = 0;
    for (const group of groups) {
        const m = Array.isArray(material) ? material[group.materialIndex] : material;
        const n = Math.min(end, group.start + group.count) - Math.max(start, group.start);
        if (n <= 0 || !m?.visible) continue;
        const passes = passCount(m);
        draws += passes;
        triangles += passes * n / 3 * (mesh.isInstancedMesh ? mesh.count : 1);
    }
    return {draws, triangles};
}

const add = (out, row) => { out.draws += row.draws; out.triangles += row.triangles; };
const tally = () => ({draws: 0, triangles: 0});

// The renderer supplies its exact key on the normal path. The Basic-only
// signature also supports callers with the stock compile interface.
function basicProgram(mesh, material, scene, renderer) {
    const {attributes} = mesh.geometry;
    const texture = map => map && [map.channel, map.isVideoTexture === true, map.isVideoTexture ? map.colorSpace : null];
    return JSON.stringify([material.customProgramCacheKey(), material.side, material.transparent, material.forceSinglePass,
        texture(material.map), texture(material.alphaMap), material.vertexColors && attributes.color?.itemSize,
        material.alphaTest > 0, material.alphaHash, material.fog, !!scene.fog, !!scene.fog?.isFogExp2, material.alphaToCoverage,
        material.dithering, material.premultipliedAlpha, material.toneMapped, material.flatShading,
        renderer.localClippingEnabled ? material.clippingPlanes?.length || 0 : 0, material.clipIntersection,
        mesh.isSkinnedMesh === true, Object.keys(attributes).sort()]);
}

async function warmPrograms(renderer, scene, camera, batches, clock, cancelled, linkStops, progress) {
    const meshes = [], variants = new Map(), keys = new Set();
    for (const batch of batches) {
        const {mesh} = batch;
        if (!mesh.material.userData.bakedFrame) continue;
        meshes.push(mesh);
        variants.set(mesh, batch.variants ? Object.values(batch.variants) : mesh.material);
        if (clock.due()) await clock.yield();
    }
    if (cancelled()) return 0;
    if (renderer.createProgramWarmup) {
        const programs = new Set();
        const warm = renderer.createProgramWarmup(meshes, camera, scene, {materials: variants, programKeys: keys,
            destination: renderer.getRenderTarget(), shadows: renderer.shadowMap.enabled, prepare() {}});
        for (const program of warm) {
            if (program) programs.add(program);
            if (clock.due()) await clock.yield();
            if (cancelled()) return 0;
        }
        const submitted = [...programs];
        const waiting = new Set(submitted);
        await waitForLinks(() => {
            for (const program of waiting) if (programReady(program)) { waiting.delete(program); progress?.(); }
            return !waiting.size;
        }, cancelled, linkStops);
        for (const program of programs) {
            if (cancelled()) return 0;
            if (!Object.hasOwn(program, 'program') || program.program !== undefined) program.getUniforms();
            if (clock.due()) await clock.yield();
        }
    } else {
        const pending = [];
        for (const mesh of meshes) for (const material of [].concat(variants.get(mesh))) {
            if (cancelled()) break;
            const key = basicProgram(mesh, material, scene, renderer);
            if (keys.has(key)) continue;
            keys.add(key);
            if (!renderer.compileAsync && !renderer.compile) continue;
            const warm = new THREE.Scene();
            const object = mesh.isSkinnedMesh ? new THREE.SkinnedMesh(mesh.geometry, material) : new THREE.Mesh(mesh.geometry, material);
            if (mesh.isSkinnedMesh) object.bind(mesh.skeleton, mesh.bindMatrix);
            object.layers.mask = mesh.layers.mask;
            warm.add(object);
            if (renderer.compileAsync) {
                // Let preparation and link submissions continue while the driver works.
                pending.push(Promise.resolve(renderer.compileAsync(warm, camera, scene)).then(() => { if (!cancelled()) progress?.(); return null; }, error => ({error})));
            } else renderer.compile(warm, camera, scene);
            if (clock.due()) await clock.yield();
        }
        if (pending.length && !cancelled()) {
            let stop;
            const interrupted = new Promise(resolve => {
                stop = () => resolve([]);
                linkStops.add(stop);
            });
            try {
                const failed = (await Promise.race([Promise.all(pending), interrupted])).find(Boolean);
                if (failed) throw failed.error;
            } finally {
                linkStops.delete(stop);
            }
        }
    }
    return keys.size;
}

export function createBakedFrame({renderer, scene, plan, manifest, sum, points, detail = null,
    pieceVisibility = null, camera = new THREE.PerspectiveCamera(), depthFirst: useDepth = true, depthArea = .05,
    daylight = null, reflections = null, glow = null, presented = true, modelNodes = null, sourceMasks = new Map(), receivers = null}) {
    let state = null, pending = null, revision = 0, disposed = false;
    let pendingReflections = reflections || null;
    let captureActive = false;
    glow?.setSuspended?.(true); // no halo over a scene this frame has not published yet
    const linkStops = new Set();
    const plants = createBakedPlants({renderer, scene, presented});
    // Kept for the life of the frame object so retained plant cards reuse their proxy & VAO across rebuilds.
    const plantProxies = new Map();
    const roomExpandScratch = new THREE.Box3();
    const plantBoxScratch = new THREE.Box3();
    const plantInstBoxScratch = new THREE.Box3();
    const plantInstMatScratch = new THREE.Matrix4();
    const adjacentRoomsScratch = new Set();

    function retirePlantProxy(proxy) {
        if (!proxy) return;
        if (proxy.isInstancedMesh) {
            // Detach shared instance buffers before disposing so Three's onInstancedMeshDispose
            // releases this proxy's VAO binding states without deleting the live plant's buffers.
            proxy.instanceMatrix = new THREE.InstancedBufferAttribute(new Float32Array(0), 16);
            proxy.instanceColor = null;
            proxy.morphTexture = null;
            proxy.dispose();
        }
        proxy.geometry = null;
        proxy.material = null;
    }

    function disposeState(targetState, {preserveNodes = null, bestEffort = false} = {}) {
        if (!targetState) return;
        let firstError = null;
        const guard = bestEffort
            ? fn => { try { fn(); } catch (err) { if (!firstError) firstError = err; } }
            : fn => fn();
        // Restore departing source layer masks first so a later disposal error cannot leave them hidden.
        for (const record of targetState.records) {
            if ((presented || !sourceMasks.has(record.node)) && !preserveNodes?.has(record.node)) {
                guard(() => { record.node.layers.mask = record.mask; });
            }
        }
        if (!preserveNodes) {
            guard(() => targetState.reflections?.cancelCapture?.());
        }
        for (const group of targetState.depthParents.values()) {
            guard(() => group.removeFromParent());
        }
        for (const {mesh} of [...targetState.color, ...targetState.depth]) {
            guard(() => mesh.removeFromParent());
            guard(() => mesh.geometry.dispose());
        }
        for (const cap of targetState.capture || []) {
            guard(() => cap.geometry.dispose());
        }
        for (const material of targetState.materials) {
            guard(() => material.dispose());
        }
        if (targetState.placeUboHandle) {
            guard(() => targetState.placeUboHandle.release());
        }
        if (!preserveNodes) {
            for (const proxy of plantProxies.values()) {
                guard(() => retirePlantProxy(proxy));
            }
            plantProxies.clear();
        }
        if (firstError) {
            console.error('Baked frame retirement error:', firstError);
        }
    }

    // Shared display & capture eligibility predicate: true when the Baked frame draws this
    // record's own batch geometry rather than letting the live source mesh draw on Low.
    function recordUsesBaked(record) {
        if (record.retired) return false;
        const {node, optical} = record;
        const material = node.material;
        if (receivers) {
            if (lightingMaterialSource(material) !== record.materialSource) return false;
            const sourceGeometry = authoredBakeGeometry(node.geometry)?.geometry ?? node.geometry;
            if (sourceGeometry !== record.sourceGeometry
                && sourceGeometry?.attributes.position !== record.sourceGeometry.attributes.position) return false;
        } else if (material !== record.source || node.geometry !== record.geometry) return false;
        record.source = material;
        if (!optical && (record.compile !== material.onBeforeCompile || record.programKey !== material.customProgramCacheKey)) {
            record.compile = material.onBeforeCompile;
            record.programKey = material.customProgramCacheKey;
            record.liveFallback = frameFallback(node, detail);
        }
        return !record.liveFallback && node.parent === record.parent && material.map === record.map
            && material.alphaMap === record.alphaMap && (optical || material.color.equals(record.color));
    }

    function rowDrawnByBaked(row, {checkAncestors = false} = {}) {
        const record = row.record;
        if (!row.pieceVisible || !record.source.visible) return false;
        if (checkAncestors ? !isVisible(record.node) : !record.node.visible) return false;
        return recordUsesBaked(record);
    }

    // Retire only a departing model's draw/capture rows. Other models can share
    // a batch, so clear those index ranges and retain the neighbours' buffers.
    function removeModels(nodes) {
        if (!state) return;
        const retiring = state.records.filter(record => nodes.has(record.node));
        for (const record of retiring) {
            record.node.layers.mask = record.mask;
            record.retired = true;
            record.draw = false;
            for (const batch of record.batches) batch.dirty = true;
        }
        for (const key of ['color', 'depth']) state[key] = state[key].filter(batch => {
            if (!batch.rows.some(({row}) => row.record.retired)) return true;
            updateBatch(batch, useDepth, key === 'depth');
            if (batch.rows.some(({row}) => !row.record.retired)) return true;
            batch.mesh.removeFromParent();
            batch.mesh.geometry.dispose();
            for (const cap of state.capture.filter(cap => cap.batch === batch)) cap.geometry.dispose();
            state.capture = state.capture.filter(cap => cap.batch !== batch);
            return false;
        });
        state.records = state.records.filter(record => !nodes.has(record.node));
        state.nodes = state.nodes.filter(node => !nodes.has(node));
        state.changedNodes = state.changedNodes.filter(node => !nodes.has(node));
        const used = new Set(state.capture.map(cap => cap.material));
        for (const batch of [...state.color, ...state.depth]) {
            for (const material of Object.values(batch.variants ?? {material:batch.mesh.material})) used.add(material);
        }
        for (const material of state.materials) if (!used.has(material)) {
            material.dispose();
            state.materials.delete(material);
        }
    }

    function beforeRender() {
        // Never mutate displayed batches while a reflection capture is drawing.
        if (!state || captureActive || !presented) return;
        plants.beforeRender();
        glow?.beforeRender?.();
        for (const record of state.records) {
            const usesBaked = recordUsesBaked(record);
            const {node, source, cutout, optical} = record;
            const colorChanged = !source.color.equals(record.color);
            const clipChanged = optical && source.clippingPlanes !== record.clippingPlanes;
            const original = !usesBaked;
            const draw = node.visible && usesBaked && source.visible;
            const settled = !optical && source.opacity === 1 && source.depthWrite && !source.userData.styledFade
                && (!source.clippingPlanes?.length || source.clippingPlanes.length === 1 &&
                    source.clippingPlanes[0].normal.x === 0 && source.clippingPlanes[0].normal.y === -1 &&
                    source.clippingPlanes[0].normal.z === 0 && source.clippingPlanes[0].constant >= neutralPlane - .01);
            const solid = settled || (!optical && cutout && !source.clippingPlanes?.length && !source.transparent);
            node.layers.mask = original ? record.mask : 0;
            if (record.draw === draw && record.settled === settled && record.solid === solid &&
                record.opacity === source.opacity && record.depthWrite === source.depthWrite &&
                !(optical && (colorChanged || clipChanged))) continue;
            if (optical && colorChanged) record.color.copy(source.color);
            if (optical && clipChanged) record.clippingPlanes = source.clippingPlanes;
            Object.assign(record, {draw, settled, solid, opacity: source.opacity, depthWrite: source.depthWrite});
            for (const batch of record.batches) batch.dirty = true;
        }
        for (const batch of state.color) {
            if (!batch.dirty) continue;
            const record = batch.rows[0].row.record;
            if (batch.variants) {
                const {opaque, clipped} = batch.variants;
                let settled = true;
                for (const {row} of batch.rows) if (row.record.draw && !row.record.solid) { settled = false; break; }
                batch.mesh.material = settled ? opaque : clipped;
                // All merged rows use the same live fade channel and authored alpha.
                clipped.opacity = record.source.opacity;
                clipped.depthWrite = record.source.depthWrite;
            } else if (record.optical) {
                batch.mesh.material.opacity = record.source.opacity;
                batch.mesh.material.color.copy(record.source.color);
                batch.mesh.material.clippingPlanes = record.source.clippingPlanes;
            }
            updateBatch(batch, useDepth);
        }
        for (const batch of state.depth) if (batch.dirty) updateBatch(batch, useDepth, true);
    }

    async function prepare(stamp, {pause} = {}) {
        const yielder = pause == null ? taskYielder() : null;
        const wait = pause?.due ? pause : loadingPause({wait: pause ?? yielder.yield});
        const cancelled = {};
        pause = async () => {
            await wait();
            if (stamp !== revision) throw cancelled;
        };
        pause.due = wait.due;
        const clock = budget(pause);
        const targetReflections = pendingReflections;
        const draftTable = targetReflections?.draftTable ? targetReflections.draftTable() : null;
        let tableCap = null;
        let draftPlaceGroup = null;
        let placeUboHandle = null;
        const usedPlaces = targetReflections ? new Set() : null;
        const richBoxesByIndex = targetReflections ? new Map() : null;
        const richAreaByIndex = targetReflections ? new Map() : null;
        const packedCache = new Map();
        const captureMaterialCache = new Map();
        let published = false;

        const oldState = state;
        const oldRecordsByNode = new Map();
        const oldDepthParents = new Set();
        if (oldState) {
            for (const rec of oldState.records) oldRecordsByNode.set(rec.node, rec);
            for (const g of oldState.depthParents.values()) oldDepthParents.add(g);
        }

        const positionReader = pieceVisibility?.positionReader;
        const color = [], depth = [], capture = [], records = [], nodes = [], plantNodes = [], low = {}, missing = [];
        const before = tally(), materials = new Set(), shapes = new Map(), groups = new Map();
        const depthParents = new Map();
        let omittedUnchartedTriangles = 0;
        const ids = new WeakMap();
        const id = value => {
            if (!value || typeof value !== 'object') return value;
            if (!ids.has(value)) ids.set(value, idsCount++);
            return ids.get(value);
        };
        let idsCount = 1;
        const countLow = reason => { low[reason] = (low[reason] || 0) + 1; };
        const disposeBuilt = () => {
            draftTable?.abort?.();
            for (const group of depthParents.values()) group.removeFromParent();
            for (const {mesh} of [...color, ...depth]) {
                mesh.removeFromParent();
                mesh.geometry.dispose();
            }
            for (const cap of capture) cap.geometry.dispose();
            for (const material of materials) material.dispose();
        };
        try {
            if (clock.due()) await clock.yield();
            const bound = await applyPoints(scene, plan, points, manifest.models || [], {
                pause, positionReader, receivers, modelNodes, pointRule: manifest.pointRule,
                attributes: (node, material) => {
                    const nodeRich = targetReflections ? richKind(material, node.geometry) : null;
                    const names = attributes(node.geometry, 'model', material, nodeRich);
                    if (material.vertexColors) names.push('color');
                    if (node.isSkinnedMesh) names.push('skinIndex', 'skinWeight');
                    return names;
                },
            });
            const byNode = new Map();
            for (const copy of bound.lit) for (const part of copy.parts) {
                if (!byNode.has(part.node)) byNode.set(part.node, []);
                byNode.get(part.node).push(part);
                if (clock.due()) await clock.yield();
            }
            bound.lit.length = 0;
            for (const {id, reason} of bound.unlit) {
                missing.push({id, reason});
                if (clock.due()) await clock.yield();
            }
            const stack = [scene];
            scene.updateWorldMatrix(true, false);
            while (stack.length) {
                if (clock.due()) await clock.yield();
                const node = stack.pop();
                if (oldDepthParents.has(node)) continue;
                if (node !== scene) node.updateWorldMatrix(false, false);
                for (let i = node.children.length - 1; i >= 0; i--) {
                    stack.push(node.children[i]);
                    if (i % batchSize === 0 && clock.due()) await clock.yield();
                }
                if (!node.material || node.material.userData?.bakedFrame || node.material.userData?.bakedGlow || node.layers.isEnabled(pickLayer) || node.layers.isEnabled(SOURCE_LAYER)) continue;
                if (modelNodes && (!modelNodes.has(node) || !byNode.has(node))) continue;
                const effectiveMask = oldRecordsByNode.get(node)?.mask ?? sourceMasks.get(node) ?? node.layers.mask;
                nodes.push(node);
                if (Boolean(effectiveMask & 1) && isVisible(node)) add(before, drawCounts(node));
                if (isBakedPlantCard(node)) { plantNodes.push(node); continue; }
                const rawReason = frameFallback(node, detail)
                    || (bound.malformed.has(node) ? 'model range does not align with whole triangles' : null);
                const parts = byNode.get(node) || [];
                byNode.delete(node);
                const receiver = receivers?.get(node);
                const geometry = receiver ?? node.geometry;
                const chart = (!receivers || receiver) && hasChartAttributes(geometry);
                const nodeRich = targetReflections ? richKind(node.material, geometry) : null;
                const isSkinnedOptical = Boolean(targetReflections && node.isSkinnedMesh
                    && (nodeRich === 'glass' || nodeRich === 'water')
                    && (rawReason === 'glass' || rawReason === 'water'));
                const takeOptical = Boolean(targetReflections && !node.isSkinnedMesh
                    && (nodeRich === 'glass' || nodeRich === 'water')
                    && (rawReason === 'glass' || rawReason === 'water')
                    && !(node.userData.noBake || node.userData.ghost || node.userData.pendingImport)
                    && !node.isInstancedMesh && !node.isBatchedMesh && !node.morphTargetInfluences);
                const takeUnbakedMirror = Boolean(targetReflections && !node.isSkinnedMesh && nodeRich === 'mirror' && !rawReason
                    && !parts.length && !chart
                    && !(node.userData.noBake || node.userData.ghost || node.userData.pendingImport));
                const reason = isSkinnedOptical ? `skinned ${nodeRich}` : (takeOptical ? null : rawReason);
                if (reason || (!takeOptical && !takeUnbakedMirror && !parts.length && !chart)) {
                    countLow(reason || bound.unowned.get(node)
                        || (node.geometry?.userData.bakeExcluded ? 'no baked model points' : 'no baked chart'));
                    continue;
                }
                const source = node.material;
                const cutout = !takeOptical && (source.alphaTest > 0 || source.alphaHash || source.alphaToCoverage || source.userData.alphaMode === 'cutout');
                const eligible = !takeOptical && !cutout && !source.polygonOffset && source.depthTest;
                const readPosition = positionReader?.(node, geometry.attributes.position);
                const area = (!takeOptical && chart) ? triangleArea(geometry, node.matrixWorld, readPosition) : null;
                const record = {node, parent: node.parent, source, geometry, materialSource: lightingMaterialSource(source),
                    sourceGeometry: authoredBakeGeometry(node.geometry)?.geometry ?? node.geometry,
                    readPosition, mask: effectiveMask, cutout, optical: takeOptical,
                    castShadow: node.castShadow, receiveShadow: node.receiveShadow,
                    batches: new Set(), colorBatches: [], rayRows: [], map: source.map, alphaMap: source.alphaMap,
                    color: source.color.clone(), clippingPlanes: source.clippingPlanes, glow: bakeAuthoredGlow(source),
                    compile: source.onBeforeCompile, programKey: source.customProgramCacheKey};
                parts.sort((a, b) => a.start - b.start);
                const rows = record.rayRows;
                let transformed = false, hasLow = false;
                if (takeOptical || takeUnbakedMirror) {
                    // Walk snapRanges through spans() so per-piece visibility survives optical takeover.
                    for (const span of spans(node, [], 0, null)) {
                        transformed = true;
                        const previous = rows.at(-1);
                        if (previous && previous.owner === span.owner && previous.sourceEnd === span.sourceStart) {
                            previous.count += span.count;
                            previous.sourceEnd = span.sourceEnd;
                        } else {
                            rows.push({...span, kind: 'surface', rich: nodeRich, record, pieceVisible: true});
                        }
                        if (clock.due()) await clock.yield();
                    }
                } else {
                    for (const span of spans(node, parts, manifest.pages, area, geometry)) {
                        transformed ||= span.kind !== 'low';
                        hasLow ||= span.kind === 'low';
                        if (span.kind === 'omitted') omittedUnchartedTriangles += span.count / 3;
                        else {
                            const rowRich = span.kind === 'low' ? null : nodeRich;
                            const previous = rows.at(-1);
                            if (span.kind !== 'model' && previous?.kind === span.kind && previous.rich === rowRich
                                && previous.owner === span.owner && previous.sourceEnd === span.sourceStart) {
                                previous.count += span.count;
                                previous.sourceEnd = span.sourceEnd;
                            } else rows.push({...span, rich: rowRich, record, pieceVisible: true});
                        }
                        if (clock.due()) await clock.yield();
                    }
                }
                if (!transformed) { countLow(bound.unowned.get(node) || 'no baked chart'); continue; }
                if (hasLow) countLow(bound.unowned.get(node) || (parts.length ? 'unlit model ranges' : 'uncharted surface triangles'));
                records.push(record);
                for (const row of rows) {
                    const rowRich = row.rich || null;
                    const layout = attributes(row.geometry, row.kind, source, rowRich).map(name => [name, row.geometry.attributes[name].itemSize]);
                    if (row.moving) layout.push(['skinIndex', 4], ['skinWeight', 4]);
                    if (row.kind !== 'low' && rowRich !== 'glass' && rowRich !== 'water') {
                        const alpha = source.vertexColors && row.geometry.attributes.color?.itemSize === 4;
                        layout.push(['color', alpha ? 4 : 3]);
                    }
                    if (rowRich) layout.push(['bakedPlace', 1]);
                    // Optical panes merge only when they share the owner of opacity, tint and clipping (source).
                    const live = source.userData.fixtureWeatherOpen || source.userData.releaseMaterialParams
                        || source.userData.styledFade || rowRich === 'glass' || rowRich === 'water';
                    const parent = row.moving ? node : node.parent;
                    const richKey = rowRich ? [rowRich, source.roughness, source.metalness,
                        id(source.normalMap), source.normalScale?.x, source.normalScale?.y,
                        id(source.roughnessMap), id(source.metalnessMap),
                        (rowRich === 'glass' || rowRich === 'water') ? source.color.getHex() : null] : null;
                    const key = JSON.stringify([parent.id, record.mask, node.renderOrder, row.kind, richKey,
                        record.castShadow, record.receiveShadow,
                        row.kind === 'low' || live ? source.id : null, layout, source.side, id(source.map),
                        id(source.alphaMap), cutout, source.alphaTest, source.alphaHash, source.alphaToCoverage, source.opacity,
                        source.depthWrite, source.depthTest, source.transparent, source.fog, source.toneMapped,
                        source.polygonOffset, source.polygonOffsetUnits, source.polygonOffsetFactor, source.forceSinglePass,
                        source.premultipliedAlpha, source.dithering, source.clipIntersection,
                        source.flatShading, source.wireframe, source.clippingPlanes?.map(id), frameBindings(source).map(([name, {uniforms}]) =>
                            [name, Object.values(uniforms).map(id)])]);
                    if (!shapes.has(key)) shapes.set(key, {rows: [], layout, parent, vertexGlow: false, rich: rowRich});
                    const shape = shapes.get(key);
                    shape.rows.push(row);
                    shape.vertexGlow ||= row.kind !== 'low' && rowRich !== 'glass' && rowRich !== 'water'
                        && record.glow.some(value => value !== 0);
                    if (row.kind === 'surface' && eligible && !takeUnbakedMirror) {
                        const groupKey = JSON.stringify([node.parent.id, record.mask, source.side,
                            source.clippingPlanes?.map(id), source.opacity, source.depthWrite]);
                        let group = groups.get(groupKey);
                        if (depthArea <= 0) {
                            if (!group) groups.set(groupKey, group = {rows: [], parent: node.parent, side: source.side});
                            group.rows.push(row);
                        } else for (let start = row.start; start < row.start + row.count; start += batchSize * 3) {
                            const end = Math.min(row.start + row.count, start + batchSize * 3);
                            const selected = [];
                            for (let corner = start; corner < end; corner += 3) {
                                if (area(corner) >= depthArea) selected.push(corner);
                            }
                            if (selected.length) {
                                if (!group) groups.set(groupKey, group = {rows: [], parent: node.parent, side: source.side});
                                const count = selected.length * 3;
                                group.rows.push({row, geometry: row.geometry, start, count,
                                    selected: count === end - start ? null : selected});
                            }
                            if (clock.due()) await clock.yield();
                        }
                    }
                    if (clock.due()) await clock.yield();
                }
            }

            const getPlainCaptureMaterial = (source, kind, vertexGlow, cutout) => {
                const capKey = JSON.stringify([kind, vertexGlow, source.side, id(source.map), id(source.alphaMap),
                    cutout, source.alphaTest, source.alphaHash, source.alphaToCoverage, source.fog,
                    source.flatShading, frameBindings(source).map(([name, {uniforms}]) =>
                        [name, Object.values(uniforms).map(id)])]);
                if (captureMaterialCache.has(capKey)) return captureMaterialCache.get(capKey);
                const mat = bakedMaterial(source, {sum, detail: null, manifest, kind, vertexGlow, rich: null});
                mat.transparent = false; mat.opacity = 1; mat.clippingPlanes = null;
                mat.depthWrite = cutout ? source.depthWrite : true;
                materials.add(mat);
                captureMaterialCache.set(capKey, mat);
                return mat;
            };

            const richPending = [];
            for (const {rows, layout, parent, vertexGlow, rich} of shapes.values()) {
                const {kind, record: {source, cutout}} = rows[0];
                if (kind !== 'low' && rich) {
                    if (vertexGlow) layout.push(['bakedGlow', 3]);
                    const batch = await makeBatch(rows, layout, parent, null, clock, false,
                        draftTable, usedPlaces, richBoxesByIndex, richAreaByIndex);
                    color.push(batch);
                    richPending.push({batch, source, kind, vertexGlow, cutout, rich});
                } else {
                    let material = source, variants, captureMaterial = null;
                    if (kind !== 'low') {
                        const options = {sum, detail, manifest, kind, vertexGlow, rich: null};
                        if (vertexGlow) layout.push(['bakedGlow', 3]);
                        const opaque = bakedMaterial(source, options), clipped = bakedMaterial(source, options);
                        opaque.transparent = false; opaque.opacity = 1; opaque.clippingPlanes = null;
                        opaque.depthWrite = cutout ? source.depthWrite : true;
                        clipped.transparent = true;
                        clipped.forceSinglePass ||= cutout;
                        material = opaque; variants = {opaque, clipped};
                        materials.add(opaque); materials.add(clipped);
                        captureMaterial = opaque;
                    }
                    const batch = await makeBatch(rows, layout, parent, material, clock, false,
                        draftTable, usedPlaces, richBoxesByIndex, richAreaByIndex);
                    batch.variants = variants;
                    color.push(batch);
                    if (captureMaterial) {
                        capture.push(await buildCaptureEntry(batch, captureMaterial, draftTable?.places, clock));
                    }
                }
                // Point subdivision can allocate temporary copies of large
                // buffers. The draw and ray paths only need the recorded span.
                if (kind === 'model') for (const row of rows) {
                    row.geometry = null;
                    if (clock.due()) await clock.yield();
                }
                if (stamp !== revision) { disposeBuilt(); return; }
            }
            if (targetReflections && draftTable) {
                const finalized = draftTable.finalize
                    ? draftTable.finalize(usedPlaces, richAreaByIndex, richBoxesByIndex, {frameOwned: true})
                    : {
                        slotMap: null,
                        tableCapacity: draftTable.tableCapacity ?? targetReflections.tableCapacity ?? null,
                        placeGroup: draftTable.placeGroup ?? targetReflections.placeGroup ?? null,
                        placeUboHandle: null,
                    };
                tableCap = finalized.tableCapacity;
                draftPlaceGroup = finalized.placeGroup;
                placeUboHandle = finalized.placeUboHandle;
                for (const {batch, source, kind, vertexGlow, cutout, rich} of richPending) {
                    if (finalized.slotMap) {
                        const placeAttr = batch.mesh.geometry.attributes.bakedPlace;
                        if (placeAttr) {
                            const arr = placeAttr.array;
                            for (let i = 0; i < arr.length; i++) arr[i] = finalized.slotMap.get(arr[i]) ?? 0;
                            placeAttr.needsUpdate = true;
                        }
                    }
                    const options = {sum, detail, manifest, kind, vertexGlow, rich,
                        reflections: targetReflections, packedCache, tableCapacity: tableCap,
                        placeGroup: draftPlaceGroup};
                    let material, variants, captureMaterial = null;
                    if (rich === 'glass' || rich === 'water') {
                        material = bakedMaterial(source, options);
                        materials.add(material);
                    } else {
                        const opaque = bakedMaterial(source, options), clipped = bakedMaterial(source, options);
                        opaque.transparent = false; opaque.opacity = 1; opaque.clippingPlanes = null;
                        opaque.depthWrite = cutout ? source.depthWrite : true;
                        clipped.transparent = true;
                        clipped.forceSinglePass ||= cutout;
                        material = opaque; variants = {opaque, clipped};
                        materials.add(opaque); materials.add(clipped);
                        if (rich === 'rich') {
                            // Draw rich surfaces plain during capture so they share plain capture programs.
                            captureMaterial = getPlainCaptureMaterial(source, kind, vertexGlow, cutout);
                        }
                    }
                    batch.mesh.material = material;
                    batch.variants = variants;
                    if (captureMaterial) {
                        capture.push(await buildCaptureEntry(batch, captureMaterial, draftTable.places, clock));
                    }
                    if (stamp !== revision) { disposeBuilt(); return; }
                }
            }
            const depthMaterials = new Map();
            for (const {rows, parent, side} of groups.values()) {
                if (!depthMaterials.has(side)) {
                    const material = new THREE.MeshBasicMaterial({side, colorWrite: false, fog: false,
                        polygonOffset: true, polygonOffsetFactor: 0, polygonOffsetUnits: 1});
                    material.userData.bakedFrame = 'depth';
                    depthMaterials.set(side, material); materials.add(material);
                }
                const batch = await makeBatch(rows, [['position', 3]], parent, depthMaterials.get(side), clock, true);
                depth.push(batch);
                if (!depthParents.has(parent)) {
                    const group = new THREE.Group();
                    group.name = 'Baked depth pass'; group.renderOrder = -Infinity;
                    depthParents.set(parent, group);
                }
                depthParents.get(parent).add(batch.mesh);
                if (stamp !== revision) { disposeBuilt(); return; }
            }
            glow?.warm?.(renderer, scene, camera);
            const programs = await warmPrograms(renderer, scene, camera, [...color, ...depth], clock,
                () => stamp !== revision, linkStops, pause?.progress);
            if (stamp !== revision || disposed) { disposeBuilt(); return; }
            if (targetReflections && (targetReflections !== pendingReflections || targetReflections.isDisposed?.())) {
                disposeBuilt();
                return;
            }
            // Atomic publication with full rollback: never dispose oldState until every
            // scene, plant, visibility and place-table commit succeeds.
            const liveOld = state;
            const detachedOld = [];
            let visChanged = false;
            let plantsApplied = false;
            const rollbackPublication = () => {
                for (const batch of color) batch.mesh.removeFromParent();
                for (const group of depthParents.values()) group.removeFromParent();
                for (const {node, parent} of detachedOld) parent.add(node);
                if (liveOld) {
                    if (plantsApplied) {
                        try { plants.apply(); daylight?.setPlants?.(plants); } catch {}
                    }
                    if (visChanged) {
                        try { pieceVisibility?.restore({keepHiddenPads: true}); pieceVisibility?.apply(scene); } catch {}
                    }
                    try { beforeRender(); } catch {}
                } else {
                    if (plantsApplied) {
                        try { daylight?.setPlants?.(null); plants.restore(); } catch {}
                    }
                    if (visChanged) {
                        try { pieceVisibility?.restore({keepHiddenPads: true}); pieceVisibility?.apply(scene); } catch {}
                    }
                }
            };
            try {
                if (liveOld) {
                    pieceVisibility?.restore({keepHiddenPads: true});
                    visChanged = true;
                    for (const {mesh} of liveOld.color) {
                        if (mesh.parent) { detachedOld.push({node: mesh, parent: mesh.parent}); mesh.removeFromParent(); }
                    }
                    for (const group of liveOld.depthParents.values()) {
                        if (group.parent) { detachedOld.push({node: group, parent: group.parent}); group.removeFromParent(); }
                    }
                }
                for (const batch of color) batch.parent.add(batch.mesh);
                for (const [parent, group] of depthParents) parent.add(group);
                if (!modelNodes) {
                    plants.apply();
                    plantsApplied = true;
                    daylight?.setPlants?.(plants);
                }
                pieceVisibility?.apply(scene);
                visChanged = true;
                if (targetReflections && draftTable) {
                    const committed = targetReflections.commitTable?.(draftTable, usedPlaces, richBoxesByIndex, richAreaByIndex);
                    if (committed === false) {
                        rollbackPublication();
                        disposeBuilt();
                        return;
                    }
                }
            } catch (pubError) {
                rollbackPublication();
                disposeBuilt();
                throw pubError;
            }

            // Publication has succeeded: commit state first; retiring the old frame is best effort
            // and must never tear down the published frame.
            state = {before, color, depth, capture, depthParents, records, nodes, plantNodes,
                low, missing, changedNodes: bound.changedNodes, materials, programs, omittedUnchartedTriangles,
                reflections: targetReflections, table: draftTable?.places ?? null,
                placeUboHandle, lostStore: false};
            published = true;
            glow?.setSuspended?.(!presented);
            if (!presented) for (const batch of [...color, ...depth]) batch.mesh.visible = false;

            syncPlantProxies(plantNodes, {retireMissing: true, bestEffort: true});
            if (liveOld) {
                if (liveOld.reflections && liveOld.reflections !== targetReflections) {
                    try { liveOld.reflections.cancelCapture?.(); } catch {}
                }
                const keptNodes = new Set(records.map(r => r.node));
                disposeState(liveOld, {preserveNodes: keptNodes, bestEffort: true});
            }
        } catch (error) {
            if (!published) disposeBuilt();
            if (error !== cancelled) throw error;
        } finally {
            yielder?.dispose();
        }
        beforeRender();
    }

    function restore() {
        revision++;
        for (const stop of linkStops) stop();
        glow?.setSuspended?.(true);
        if (!state) return;
        daylight?.setPlants?.(null);
        plants.restore();
        pieceVisibility?.restore({keepHiddenPads: true});
        disposeState(state);
        state = null;
        pieceVisibility?.apply(scene);
    }

    function makePlantProxy(node) {
        const proxy = node.isInstancedMesh
            ? new THREE.InstancedMesh(node.geometry, node.material, 0)
            : new THREE.Mesh(node.geometry, node.material);
        if (node.isInstancedMesh) {
            proxy.instanceMatrix = node.instanceMatrix;
            proxy.instanceColor = node.instanceColor;
            proxy.count = node.count;
        }
        proxy.frustumCulled = false;
        proxy.matrixAutoUpdate = false;
        proxy.matrixWorld.copy(node.matrixWorld);
        return proxy;
    }

    function syncPlantProxy(node, proxy) {
        if (proxy.geometry !== node.geometry) proxy.geometry = node.geometry;
        if (proxy.material !== node.material) proxy.material = node.material;
        if (node.isInstancedMesh) {
            proxy.instanceMatrix = node.instanceMatrix;
            proxy.instanceColor = node.instanceColor;
            proxy.count = node.count;
        }
        proxy.matrixWorld.copy(node.matrixWorld);
        return proxy;
    }

    function syncPlantProxies(list, {retireMissing = true, bestEffort = false} = {}) {
        let firstError = null;
        const guard = bestEffort
            ? fn => { try { fn(); } catch (err) { if (!firstError) firstError = err; } }
            : fn => fn();
        const live = new Set();
        for (const node of list) {
            live.add(node);
            const existing = plantProxies.get(node);
            if (existing && Boolean(existing.isInstancedMesh) === Boolean(node.isInstancedMesh)) {
                syncPlantProxy(node, existing);
            } else {
                if (existing) guard(() => retirePlantProxy(existing));
                plantProxies.set(node, makePlantProxy(node));
            }
        }
        if (retireMissing) {
            for (const [node, proxy] of [...plantProxies]) {
                if (!live.has(node)) {
                    plantProxies.delete(node);
                    guard(() => retirePlantProxy(proxy));
                }
            }
        }
        if (firstError) console.error('Baked frame plant proxy retirement error:', firstError);
    }

    function computePlantWorldBox(node, outBox) {
        outBox.makeEmpty();
        const geo = node.geometry;
        if (!geo) return outBox;
        if (!geo.boundingBox) geo.computeBoundingBox();
        if (!geo.boundingBox || geo.boundingBox.isEmpty()) return outBox;
        if (node.isInstancedMesh) {
            for (let i = 0; i < node.count; i++) {
                node.getMatrixAt(i, plantInstMatScratch);
                plantInstBoxScratch.copy(geo.boundingBox).applyMatrix4(plantInstMatScratch);
                outBox.union(plantInstBoxScratch);
            }
            if (!outBox.isEmpty()) outBox.applyMatrix4(node.matrixWorld);
        } else {
            outBox.copy(geo.boundingBox).applyMatrix4(node.matrixWorld);
        }
        return outBox;
    }

    function captureWarmupTargets() {
        if (!state) return {meshes: [], materials: new Map()};
        const meshes = [], matMap = new Map();
        for (const cap of state.capture) {
            meshes.push(cap.proxy);
            matMap.set(cap.proxy, cap.material);
        }
        for (const node of state.plantNodes) {
            if (!node.material?.userData?.bakedPlant) continue;
            let proxy = plantProxies.get(node);
            if (!proxy || Boolean(proxy.isInstancedMesh) !== Boolean(node.isInstancedMesh)) {
                if (proxy) retirePlantProxy(proxy);
                proxy = makePlantProxy(node);
                plantProxies.set(node, proxy);
            } else {
                syncPlantProxy(node, proxy);
            }
            meshes.push(proxy);
            matMap.set(proxy, node.material);
        }
        return {meshes, materials: matMap};
    }

    function populateCaptureScene(captureScene, {place, frustum, places = null, metricsOut = null}) {
        captureScene.children.length = 0;
        if (metricsOut) metricsOut.indexUploadBytes = 0;
        if (!state) return () => { captureScene.children.length = 0; };
        const isRoom = place.kind === 'room';
        adjacentRoomsScratch.clear();
        if (isRoom) {
            roomExpandScratch.copy(place.box).expandByScalar(1.25);
            // Include chunks of rooms touching this room's expanded box so an adjacent room
            // seen through a doorway or open boundary is not clipped off beyond 1.25 m.
            if (places) {
                for (const other of places) {
                    if (other.kind === 'room' && other.index !== place.index
                        && other.box.intersectsBox(roomExpandScratch)) {
                        adjacentRoomsScratch.add(other.index);
                    }
                }
            }
        }
        const chunkInScope = (c, isModel) => {
            if (!c.box || c.box.isEmpty()) return true;
            if (isRoom) {
                const inRoom = c.box.intersectsBox(roomExpandScratch)
                    || (c.roomIndex >= 0 && adjacentRoomsScratch.has(c.roomIndex));
                const allowExt = place.hasExteriorView && c.roomIndex === -1;
                if (!inRoom && !allowExt) return false;
            } else if (isModel && c.roomIndex >= 0) {
                return false;
            }
            return frustum.intersectsBox(c.box);
        };
        const updatedParents = new Set();
        let uploadedBytes = 0;
        // Captures intentionally draw uncut geometry (captureMaterial has clippingPlanes = null
        // while uncut() reveals full walls) and preserve authored cutouts (alphaTest / alphaHash).
        for (const cap of state.capture) {
            const parent = cap.batch.parent;
            if (!updatedParents.has(parent)) {
                parent.updateWorldMatrix(true, false);
                updatedParents.add(parent);
            }
            cap.proxy.matrixWorld.copy(parent.matrixWorld);

            if (!cap.dynamic) {
                const c = cap.chunks[0];
                if (!c) continue;
                if (!rowDrawnByBaked(c.row, {checkAncestors: true})) continue;
                if (!chunkInScope(c, cap.isModel)) continue;
                cap.geometry.setDrawRange(0, c.count);
                captureScene.children.push(cap.proxy);
                continue;
            }

            const selected = cap.selected;
            selected.length = 0;
            for (let ci = 0; ci < cap.chunks.length; ci++) {
                const c = cap.chunks[ci];
                if (!rowDrawnByBaked(c.row, {checkAncestors: true})) continue;
                if (!chunkInScope(c, cap.isModel)) continue;
                selected.push(ci);
            }
            if (!selected.length) continue;

            let same = selected.length === cap.lastChunks.length;
            if (same) {
                for (let i = 0; i < selected.length; i++) {
                    if (selected[i] !== cap.lastChunks[i]) { same = false; break; }
                }
            }
            if (!same) {
                const dst = cap.captureIndex.array;
                const src = cap.captureSaved;
                let written = 0;
                for (let i = 0; i < selected.length; i++) {
                    const c = cap.chunks[selected[i]];
                    dst.set(src.subarray(c.start, c.start + c.count), written);
                    written += c.count;
                }
                cap.captureIndex.clearUpdateRanges();
                cap.captureIndex.addUpdateRange(0, written);
                cap.captureIndex.needsUpdate = true;
                cap.geometry.setDrawRange(0, written);
                cap.lastChunks.length = selected.length;
                for (let i = 0; i < selected.length; i++) cap.lastChunks[i] = selected[i];
                cap.lastWritten = written;
                uploadedBytes += written * dst.BYTES_PER_ELEMENT;
            } else {
                cap.geometry.setDrawRange(0, cap.lastWritten);
            }
            captureScene.children.push(cap.proxy);
        }
        if (metricsOut) metricsOut.indexUploadBytes = uploadedBytes;
        // Include Baked plant cards when capturing yard or a room with exterior view.
        if (!isRoom || place.hasExteriorView) {
            for (const node of state.plantNodes) {
                if (!node.material?.userData?.bakedPlant || !isVisible(node)) continue;
                node.updateWorldMatrix(true, false);
                computePlantWorldBox(node, plantBoxScratch);
                if (!plantBoxScratch.isEmpty() && !frustum.intersectsBox(plantBoxScratch)) continue;
                let proxy = plantProxies.get(node);
                if (!proxy || Boolean(proxy.isInstancedMesh) !== Boolean(node.isInstancedMesh)) {
                    if (proxy) retirePlantProxy(proxy);
                    proxy = makePlantProxy(node);
                    plantProxies.set(node, proxy);
                } else {
                    syncPlantProxy(node, proxy);
                }
                captureScene.children.push(proxy);
            }
        }
        return () => { captureScene.children.length = 0; };
    }

    return {
        apply(options) {
            if (disposed) throw new Error('Baked frame is disposed');
            const needsRebuild = !state
                || Boolean(state.lostStore)
                || Boolean(state.reflections?.isDisposed?.())
                || state.reflections !== pendingReflections
                || Boolean(pendingReflections?.needsFrameRebuild?.(state.table));
            if (state && !needsRebuild) {
                glow?.setSuspended?.(!presented);
                if (plants.apply()) {
                    state.plantNodes.length = 0;
                    scene.traverse(n => { if (isBakedPlantCard(n)) state.plantNodes.push(n); });
                    syncPlantProxies(state.plantNodes);
                    daylight?.refreshPlants?.();
                }
                return Promise.resolve();
            }
            if (pending?.stamp === revision) return pending.promise;
            const wait = pending?.promise.catch(() => {}) ?? Promise.resolve();
            const run = {stamp: revision};
            run.promise = wait.then(() => {
                if (run.stamp === revision) return prepare(run.stamp, options);
            }).finally(() => {
                if (pending === run) pending = null;
            });
            pending = run;
            return run.promise;
        },
        refreshPlants() {
            if (disposed || !state) return false;
            const changed = plants.apply();
            if (changed) {
                state.plantNodes.length = 0;
                scene.traverse(n => { if (isBakedPlantCard(n)) state.plantNodes.push(n); });
                syncPlantProxies(state.plantNodes);
            }
            daylight?.refreshPlants?.();
            return changed;
        },
        beforeRender, restore, removeModels,
        // Read-only references: a cook must reject a publication replaced across an await.
        cookSource() {
            if (!state) return null;
            const {color, depth, plantNodes, nodes, records, low, missing} = state;
            const identity = state, plantRevision = plants.revision;
            return {color, depth, plantNodes, nodes, records, low, missing, identity,
                beforeRender, current: () => state === identity && presented && !disposed && plants.revision === plantRevision
                    && state.color === color && state.depth === depth && state.nodes === nodes && state.records === records};
        },
        hasState() { return Boolean(state); },
        changedModelNodes() { return (state?.changedNodes ?? []).filter(node => {
            for (let owner = node; owner; owner = owner.parent) if (owner === scene) return true;
            return false;
        }); },
        hasChangedModels() { return this.changedModelNodes().length > 0; },
        sourceNodes() { return state?.nodes ?? []; },
        sourceMasks() { return (state?.records ?? []).map(({node, mask}) => [node, mask]); },
        setPresented(value) {
            if (value === presented) return;
            presented = value;
            if (!state) return;
            plants.setPresented(value);
            glow?.setSuspended?.(!value);
            if (value) {
                for (const batch of [...state.color, ...state.depth]) batch.dirty = true;
                beforeRender();
            } else {
                for (const record of state.records) record.node.layers.mask = record.mask;
                for (const batch of [...state.color, ...state.depth]) batch.mesh.visible = false;
            }
        },
        captureWarmupTargets,
        populateCaptureScene,
        setLight(look) {
            plants.setLight(look);
            const store = state?.reflections || pendingReflections;
            if (store?.setLight) store.setLight(look);
            else store?.setSun?.(look?.sun?.direction ?? null, look?.sun?.rgb ?? null);
        },
        setReflections(next) { pendingReflections = next || null; },
        onReflectionsDisposed(store) {
            if (pendingReflections === store) pendingReflections = null;
            if (state?.reflections === store) {
                state.reflections = null;
                state.lostStore = true;
            }
        },
        setCaptureMode(active) {
            captureActive = Boolean(active);
            const store = state?.reflections || pendingReflections;
            if (store?.uniforms?.bakedCaptureMode) {
                store.uniforms.bakedCaptureMode.value = captureActive ? 1 : 0;
            }
        },
        get plants() { return plants; },
        get reflections() { return state?.reflections ?? pendingReflections; },
        get glow() { return glow; },
        setDepthFirst(enabled) {
            if (useDepth === !!enabled) return;
            useDepth = !!enabled;
            if (state) for (const batch of [...state.color, ...state.depth]) batch.dirty = true;
            beforeRender();
        },
        stats() {
            const color = tally(), depth = tally(), before = state?.before || tally();
            let textureUnits = 0, addedVertexBytes = 0;
            const low = {...state?.low};
            if (state) {
                for (const {node, liveFallback} of state.records) if (node.layers.mask) {
                    const reason = liveFallback || 'active Low presentation';
                    low[reason] = (low[reason] || 0) + 1;
                }
                for (const node of state.nodes) if (isShown(node)) add(color, drawCounts(node));
                for (const batch of [...state.color, ...state.depth]) {
                    const {mesh} = batch, {geometry, material} = mesh;
                    if (isShown(mesh)) add(material.userData.bakedFrame === 'depth' ? depth : color, drawCounts(mesh));
                    for (const attribute of Object.values(geometry.attributes)) addedVertexBytes += attribute.array.byteLength;
                    addedVertexBytes += batch.index.array.byteLength + batch.saved.byteLength;
                    const variants = batch.variants ? Object.values(batch.variants) : [material];
                    for (const variant of variants) if (variant.userData.bakedFrame) {
                        textureUnits = Math.max(textureUnits, variant.userData.textureUnits || 0);
                    }
                }
                const plantStats = plants.stats();
                textureUnits = Math.max(textureUnits, plantStats.textureUnits);
            }
            return {before, color, depth, textureUnits, programs: state?.programs ?? 0, addedVertexBytes,
                omittedUnchartedTriangles: state?.omittedUnchartedTriangles ?? 0, low, unlitModels: [...state?.missing || []],
                plants: plants.stats(), ...(glow ? {glow: glow.stats()} : {})};
        },
        dispose() { restore(); plants.dispose(); disposed = true; },
    };
}
