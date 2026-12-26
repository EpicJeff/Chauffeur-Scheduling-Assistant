import * as THREE from 'three';
import {SOURCE_LAYER} from '../fixture_models.js';
import {bakeAuthoredGlow} from '../bake/source.js';
import {programReady, waitForLinks} from '../program_links.js';
import {taskYielder} from '../task_yielder.js';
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

function* spans(mesh, parts, pages, area) {
    const geometry = mesh.geometry;
    const first = geometry.drawRange.start, last = Math.min(countOf(geometry), first + geometry.drawRange.count);
    const owners = mesh.userData.snapRanges || geometry.userData.snapRanges || [];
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

async function makeBatch(rows, layout, parent, material, clock, depth = false, reflections = null) {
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
    const inverse = parent.matrixWorld.clone().invert();
    const bounds = new THREE.Box3();
    const batchRich = rows[0].rich || null;
    let vertices = 0, corners = 0;
    for (const {geometry, start, count, selected} of rows) {
        vertices += !selected && geometry.index && start === 0 && count === geometry.index.count
            ? geometry.attributes.position.count : count;
        corners += count;
        if (clock.due()) await clock.yield();
    }
    const rowsForDraw = [], buffers = [];
    for (const [name, size] of layout) {
        const ArrayType = name === 'bakedPoint' ? Int32Array : name === 'bakedPlace' ? Uint8Array : Float32Array;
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
                const segBox = new THREE.Box3();
                const segCentre = new THREE.Vector3();
                const toCentre = new THREE.Vector3();
                if (!isWater && !isGlass && !forcedExterior && reflections && count > 0) {
                    for (let i = 0; i < count; i++) {
                        const corner = selected ? selected[Math.floor(i / 3)] + i % 3 : start + i;
                        const vertex = native ? i : vertexAt(source, corner);
                        if (readPosition) readPosition(vertex, worldPos);
                        else worldPos.fromBufferAttribute(posAttr, vertex);
                        segBox.expandByPoint(worldPos.applyMatrix4(row.record.node.matrixWorld));
                    }
                    segBox.getCenter(segCentre);
                }
                for (let i = 0; i < count; i++) {
                    if (isWater || forcedExterior || !reflections) {
                        array[vertexOffset + i] = 0;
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
                            const p1 = reflections.placeForPoint(worldPos, worldNor);
                            negNor.copy(worldNor).negate();
                            const p2 = reflections.placeForPoint(worldPos, negNor);
                            array[vertexOffset + i] = (p1 === 0 || p2 === 0) ? 0 : p1;
                        } else {
                            // Nudge boundary vertices 2 cm toward the piece's centre so room-edge floor/counter
                            // vertices never fall outside their room polygon into yard layer 0.
                            toCentre.subVectors(segCentre, worldPos);
                            const dist = toCentre.length();
                            if (dist > 1e-4) worldPos.addScaledVector(toCentre, Math.min(0.02, dist * 0.25) / dist);
                            array[vertexOffset + i] = reflections.placeForPoint(worldPos, worldNor);
                        }
                    }
                    if ((i + 1) % batchSize === 0 && clock.due()) await clock.yield();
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
                    vector.toArray(array, at);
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
        rowsForDraw.push({row, start: indexOffset, end: indexOffset + cornerCount, shown: true});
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

async function warmPrograms(renderer, scene, camera, batches, clock, cancelled, linkStops) {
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
        await waitForLinks(() => submitted.every(programReady), cancelled, linkStops);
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
                pending.push(Promise.resolve(renderer.compileAsync(warm, camera, scene)).then(() => null, error => ({error})));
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
    daylight = null, reflections = null}) {
    let state = null, pending = null, revision = 0, disposed = false;
    let activeReflections = reflections;
    const linkStops = new Set();
    const plants = createBakedPlants({renderer, scene});

    function beforeRender() {
        if (!state) return;
        plants.beforeRender();
        for (const record of state.records) {
            const {node, source, cutout, optical} = record;
            const material = node.material;
            if (!optical && material === source && (record.compile !== source.onBeforeCompile || record.programKey !== source.customProgramCacheKey)) {
                record.compile = source.onBeforeCompile;
                record.programKey = source.customProgramCacheKey;
                record.liveFallback = frameFallback(node, detail);
            }
            // The room selection owner can temporarily install its own material
            // groups for a tint or ghost. Let that original mesh draw the groups.
            const original = !!record.liveFallback || material !== source || node.geometry !== record.geometry
                || source.map !== record.map || source.alphaMap !== record.alphaMap
                || !source.color.equals(record.color);
            const draw = node.visible && !original && source.visible;
            const settled = !optical && source.opacity === 1 && source.depthWrite && !source.userData.styledFade
                && (!source.clippingPlanes?.length || source.clippingPlanes.length === 1 &&
                    source.clippingPlanes[0].normal.x === 0 && source.clippingPlanes[0].normal.y === -1 &&
                    source.clippingPlanes[0].normal.z === 0 && source.clippingPlanes[0].constant >= neutralPlane - .01);
            const solid = settled || (!optical && cutout && !source.clippingPlanes?.length && !source.transparent);
            node.layers.mask = original ? record.mask : 0;
            if (record.draw === draw && record.settled === settled && record.solid === solid &&
                record.opacity === source.opacity && record.depthWrite === source.depthWrite) continue;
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
            }
            updateBatch(batch, useDepth);
        }
        for (const batch of state.depth) if (batch.dirty) updateBatch(batch, useDepth, true);
    }

    async function prepare(stamp, {pause} = {}) {
        const yielder = pause == null ? taskYielder() : null;
        const wait = pause ?? yielder.yield;
        const cancelled = {};
        pause = async () => {
            await wait();
            if (stamp !== revision) throw cancelled;
        };
        const clock = budget(pause);
        const positionReader = pieceVisibility?.positionReader;
        const color = [], depth = [], records = [], nodes = [], low = {}, missing = [];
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
            for (const group of depthParents.values()) group.removeFromParent();
            for (const {mesh} of [...color, ...depth]) {
                mesh.removeFromParent();
                mesh.geometry.dispose();
            }
            for (const material of materials) material.dispose();
        };
        try {
            if (clock.due()) await clock.yield();
            const bound = await applyPoints(scene, plan, points, manifest.models || [], {
                pause, positionReader,
                attributes: (node, material) => {
                    const nodeRich = activeReflections ? richKind(material, node.geometry) : null;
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
                if (node !== scene) node.updateWorldMatrix(false, false);
                for (let i = node.children.length - 1; i >= 0; i--) {
                    stack.push(node.children[i]);
                    if (i % batchSize === 0 && clock.due()) await clock.yield();
                }
                if (!node.material || node.layers.isEnabled(pickLayer) || node.layers.isEnabled(SOURCE_LAYER)) continue;
                nodes.push(node);
                if (isShown(node)) add(before, drawCounts(node));
                if (isBakedPlantCard(node)) continue;
                const rawReason = frameFallback(node, detail)
                    || (bound.malformed.has(node) ? 'model range does not align with whole triangles' : null);
                const parts = byNode.get(node) || [];
                byNode.delete(node);
                const geometry = node.geometry;
                const chart = hasChartAttributes(geometry);
                const nodeRich = activeReflections ? richKind(node.material, geometry) : null;
                const takeOptical = Boolean(activeReflections && (nodeRich === 'glass' || nodeRich === 'water')
                    && (rawReason === 'glass' || rawReason === 'water')
                    && !(node.userData.noBake || node.userData.ghost || node.userData.pendingImport)
                    && !node.isInstancedMesh && !node.isBatchedMesh && !node.morphTargetInfluences);
                const takeUnbakedMirror = Boolean(activeReflections && nodeRich === 'mirror' && !rawReason
                    && !parts.length && !chart
                    && !(node.userData.noBake || node.userData.ghost || node.userData.pendingImport));
                const reason = takeOptical ? null : rawReason;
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
                const record = {node, source, geometry, readPosition, mask: node.layers.mask, cutout, optical: takeOptical,
                    castShadow: node.castShadow, receiveShadow: node.receiveShadow,
                    batches: new Set(), colorBatches: [], rayRows: [], map: source.map, alphaMap: source.alphaMap,
                    color: source.color.clone(), glow: bakeAuthoredGlow(source),
                    compile: source.onBeforeCompile, programKey: source.customProgramCacheKey};
                parts.sort((a, b) => a.start - b.start);
                const rows = record.rayRows;
                let transformed = false, hasLow = false;
                if (takeOptical || takeUnbakedMirror) {
                    const first = geometry.drawRange.start;
                    const last = Math.min(countOf(geometry), first + geometry.drawRange.count);
                    if (last - first >= 3) {
                        transformed = true;
                        rows.push({owner: node.userData, geometry, start: first, count: last - first,
                            kind: 'surface', rich: nodeRich, sourceStart: first, sourceEnd: last, record, pieceVisible: true});
                    }
                } else {
                    for (const span of spans(node, parts, manifest.pages, area)) {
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
                    // Clipping planes and their authored opacity identify independently fading channels.
                    // Sources with a live material-param owner stay separate.
                    const live = source.userData.fixtureWeatherOpen || source.userData.releaseMaterialParams
                        || source.userData.styledFade || rowRich === 'water';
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

            for (const {rows, layout, parent, vertexGlow, rich} of shapes.values()) {
                const {kind, record: {source, cutout}} = rows[0];
                let material = source, variants;
                if (kind !== 'low') {
                    const options = {sum, detail, manifest, kind, vertexGlow, rich, reflections: activeReflections};
                    if (vertexGlow) layout.push(['bakedGlow', 3]);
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
                    }
                }
                const batch = await makeBatch(rows, layout, parent, material, clock, false, activeReflections);
                batch.variants = variants;
                color.push(batch);
                // Point subdivision can allocate temporary copies of large
                // buffers. The draw and ray paths only need the recorded span.
                if (kind === 'model') for (const row of rows) {
                    row.geometry = null;
                    if (clock.due()) await clock.yield();
                }
                if (stamp !== revision) { disposeBuilt(); return; }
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
            const programs = await warmPrograms(renderer, scene, camera, [...color, ...depth], clock,
                () => stamp !== revision, linkStops);
            if (stamp !== revision) { disposeBuilt(); return; }
            for (const batch of color) batch.parent.add(batch.mesh);
            for (const [parent, group] of depthParents) parent.add(group);
            plants.apply();
            daylight?.setPlants?.(plants);
            pieceVisibility?.apply(scene);
            state = {before, color, depth, depthParents, records, nodes, low, missing, materials, programs, omittedUnchartedTriangles};
        } catch (error) {
            disposeBuilt();
            if (error !== cancelled) throw error;
        } finally {
            yielder?.dispose();
        }
        beforeRender();
    }

    function restore() {
        revision++;
        for (const stop of linkStops) stop();
        if (!state) return;
        daylight?.setPlants?.(null);
        plants.restore();
        pieceVisibility?.restore({keepHiddenPads: true});
        for (const record of state.records) record.node.layers.mask = record.mask;
        for (const group of state.depthParents.values()) group.removeFromParent();
        for (const {mesh} of [...state.color, ...state.depth]) {
            mesh.removeFromParent(); mesh.geometry.dispose();
        }
        for (const material of state.materials) material.dispose();
        state = null;
        pieceVisibility?.apply(scene);
    }

    return {
        apply(options) {
            if (disposed) throw new Error('Baked frame is disposed');
            if (state) {
                if (plants.apply()) daylight?.refreshPlants?.();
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
            daylight?.refreshPlants?.();
            return changed;
        },
        beforeRender, restore,
        setLight(look) {
            plants.setLight(look);
            activeReflections?.setSun?.(look?.sun?.direction ?? null, look?.sun?.rgb ?? null);
        },
        setReflections(next) { activeReflections = next || null; },
        setCaptureMode(active) {
            if (activeReflections?.uniforms?.bakedCaptureMode) {
                activeReflections.uniforms.bakedCaptureMode.value = active ? 1 : 0;
            }
        },
        get plants() { return plants; },
        get reflections() { return activeReflections; },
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
                plants: plants.stats()};
        },
        dispose() { restore(); plants.dispose(); disposed = true; },
    };
}
