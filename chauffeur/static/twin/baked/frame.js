import * as THREE from 'three';
import {SOURCE_LAYER} from '../fixture_models.js';
import {MODEL_LIGHT_CACHE_SUFFIX} from '../bake/model_light_material.js';
import {bakeAuthoredGlow} from '../bake/source.js';
import {environmentBindings} from '../sky/stage_haze.js';
import {bakedMaterial, frameBindings} from './frame_material.js';
import {applyPoints, budget, frontCorner, movingReason, openingDoors} from './model_points.js';

const countOf = geometry => geometry.index?.count ?? geometry.attributes.position.count;
const vertexAt = (geometry, corner) => geometry.index?.getX(corner) ?? corner;
const neutralPlane = 1e6 * .3048;
const pickLayer = 31;
const batchSize = 4096;
const isShown = (mesh, mask = mesh.layers.mask) => {
    if (!(mask & 1) || mesh.material?.visible === false) return false;
    for (let node = mesh; node; node = node.parent) if (!node.visible) return false;
    return true;
};

function fallback(mesh, doors, detail) {
    const material = mesh.material, data = mesh.userData, flags = material?.userData || {};
    if (mesh.isSprite) return 'sprite';
    if (!mesh.isMesh || !mesh.geometry?.attributes.position) return 'non-mesh';
    for (let node = mesh; node; node = node.parent) {
        const reason = movingReason(node, doors);
        if (reason) return reason;
        if (node.isLOD && node.autoUpdate) return 'changing model level';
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
    if (data.setRangeVisibility || data.visibilityGeometry) return 'custom range visibility';
    const {base} = environmentBindings(material);
    const key = material.customProgramCacheKey();
    if (base !== THREE.Material.prototype.onBeforeCompile && !key.includes('|lm-') && !key.includes(MODEL_LIGHT_CACHE_SUFFIX)) {
        return 'material shader hook';
    }
    if (detail && material.map && material.alphaMap) return 'texture unit limit';
    return null;
}

function* spans(mesh, kind, parts, pages) {
    const geometry = mesh.geometry;
    const first = geometry.drawRange.start, last = Math.min(countOf(geometry), first + geometry.drawRange.count);
    const owners = mesh.userData.snapRanges || geometry.userData.snapRanges || [];
    const page = geometry.attributes.lmLightPage;
    const valid = i => {
        if (!page) return false;
        const a = page.getX(vertexAt(geometry, i));
        return Number.isInteger(a) && a >= 0 && a < pages && a === page.getX(vertexAt(geometry, i + 1))
            && a === page.getX(vertexAt(geometry, i + 2));
    };
    let ownerIndex = 0, partIndex = 0;
    for (let start = first; start + 2 < last;) {
        while (owners[ownerIndex]?.start + owners[ownerIndex]?.count <= start) ownerIndex++;
        while (parts[partIndex]?.start + parts[partIndex]?.count <= start) partIndex++;
        const range = owners[ownerIndex], part = parts[partIndex];
        const owner = range?.start <= start ? range : mesh.userData;
        let end = Math.min(last, range ? range.start > start ? range.start : range.start + range.count : last);
        if (part?.start === start) {
            const drawGeometry = part.geometry;
            const at = drawGeometry.drawRange.start;
            const count = Math.min(countOf(drawGeometry) - at, drawGeometry.drawRange.count);
            yield {owner, geometry: drawGeometry, start: at, count, kind: 'model'};
            start += part.count;
            continue;
        }
        if (part) end = Math.min(end, part.start);
        const charted = kind === 'surface' && valid(start);
        let stop = start + 3;
        // Even a single enormous receiver must periodically yield during classification.
        while (stop + 2 < end && stop - start < batchSize * 3 &&
            (kind !== 'surface' || valid(stop) === charted)) stop += 3;
        yield {owner, geometry, start, count: stop - start, kind: charted ? 'surface' : 'low'};
        start = stop;
    }
}

function attributes(row, material) {
    if (row.kind === 'low') return Object.keys(row.geometry.attributes).filter(name => name !== 'bakedPoint');
    const names = ['position'];
    if (row.kind === 'surface') names.push('uv3', 'lmLightPage');
    else names.push('bakedPoint');
    if (material.vertexColors) names.push('color');
    for (const map of [material.map, material.alphaMap]) {
        if (map) names.push(map.channel ? `uv${map.channel}` : 'uv');
    }
    if (frameBindings(material).some(([name]) => name.startsWith('weather-surface'))) names.push('normal', 'weatherOpen');
    return [...new Set(names)].filter(name => row.geometry.attributes[name]);
}

async function makeBatch(rows, names, parent, material, clock, depth = false) {
    const geometry = new THREE.BufferGeometry(), mesh = new THREE.Mesh(geometry, material);
    const local = new THREE.Matrix4(), normalMatrix = new THREE.Matrix3(), vector = new THREE.Vector3();
    const inverse = parent.matrixWorld.clone().invert();
    const bounds = new THREE.Box3();
    let vertices = 0, corners = 0;
    for (const row of rows) {
        const source = row.geometry;
        row.native = !!source.index && row.start === 0 && row.count === source.index.count;
        vertices += row.native ? source.attributes.position.count : row.count;
        corners += row.count;
    }
    const rowsForDraw = [], sizes = names.map(name => rows[0].geometry.attributes[name].itemSize);
    const buffers = names.map((name, i) => new (name === 'bakedPoint' ? Int32Array : Float32Array)(vertices * sizes[i]));
    const saved = new (vertices <= 65535 ? Uint16Array : Uint32Array)(corners);
    let vertexOffset = 0, indexOffset = 0;
    for (const row of rows) {
        const source = row.geometry, count = row.native ? source.attributes.position.count : row.count;
        local.multiplyMatrices(inverse, row.record.node.matrixWorld);
        normalMatrix.getNormalMatrix(local);
        const mirrored = local.determinant() < 0;
        for (let k = 0; k < names.length; k++) {
            const name = names[k], size = sizes[k], attribute = source.attributes[name], array = buffers[k];
            for (let i = 0; i < count; i++) {
                const vertex = row.native ? i : vertexAt(source, row.start + i);
                const at = (vertexOffset + i) * size;
                if (name === 'position' || name === 'normal') {
                    vector.fromBufferAttribute(attribute, vertex);
                    if (name === 'position') bounds.expandByPoint(vector.applyMatrix4(local));
                    else vector.applyNormalMatrix(normalMatrix);
                    vector.toArray(array, at);
                } else for (let j = 0; j < size; j++) array[at + j] = attribute.getComponent(vertex, j);
                if ((i + 1) % batchSize === 0 && clock.due()) await clock.yield();
            }
            if (clock.due()) await clock.yield();
        }
        for (let i = 0; i < row.count; i++) {
            const offset = frontCorner(i, mirrored);
            saved[indexOffset + i] = vertexOffset + (row.native ? source.index.getX(offset) : offset);
            if ((i + 1) % batchSize === 0 && clock.due()) await clock.yield();
        }
        rowsForDraw.push({row, start: indexOffset, end: indexOffset + row.count, shown: true});
        indexOffset += row.count;
        vertexOffset += count;
        if (clock.due()) await clock.yield();
    }
    names.forEach((name, i) => {
        const attribute = new THREE.BufferAttribute(buffers[i], sizes[i]);
        if (name === 'bakedPoint') attribute.gpuType = THREE.IntType;
        geometry.setAttribute(name, attribute);
    });
    const working = new saved.constructor(corners);
    for (let offset = 0; offset < corners; offset += batchSize) {
        working.set(saved.subarray(offset, offset + batchSize), offset);
        if (clock.due()) await clock.yield();
    }
    const index = new THREE.BufferAttribute(working, 1).setUsage(THREE.DynamicDrawUsage);
    geometry.setIndex(index);
    geometry.boundingBox = bounds;
    geometry.boundingSphere = bounds.getBoundingSphere(new THREE.Sphere());
    mesh.name = depth ? 'Baked depth' : 'Baked colour';
    mesh.layers.mask = rows[0].record.mask;
    mesh.renderOrder = rows[0].record.node.renderOrder;
    // Existing pick proxies and their original owner meshes continue to own hits.
    mesh.raycast = () => {};
    mesh.userData.snapRanges = rowsForDraw.map(({row, start, end}) => ({...row.owner, start, count: end - start}));
    if (!depth) mesh.userData.setRangeVisibility = (range, visible) => {
        const row = range.frameRow;
        if (row.pieceVisible === visible) return;
        row.pieceVisible = visible;
        for (const batch of row.record.batches) batch.dirty = true;
    };
    mesh.userData.snapRanges.forEach((range, i) => {
        Object.defineProperty(range, 'frameRow', {value: rowsForDraw[i].row});
    });
    const batch = {mesh, rows: rowsForDraw, index, saved, parent, dirty: true};
    for (const row of rows) row.record.batches.add(batch);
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

export function createBakedFrame({renderer, scene, plan, manifest, sum, points, detail = null,
    pieceVisibility = null, camera = new THREE.PerspectiveCamera(), depthFirst: useDepth = true}) {
    let state = null, pending = null, revision = 0, disposed = false;

    function beforeRender() {
        if (!state) return;
        for (const record of state.records) {
            const {node, source, cutout} = record;
            const material = node.material;
            // The room selection owner can temporarily install its own material
            // groups for a tint or ghost. Let that original mesh draw the groups.
            const original = material !== source || source.map !== record.map || source.alphaMap !== record.alphaMap
                || !source.color.equals(record.color);
            const draw = node.visible && !original && source.visible;
            const settled = source.opacity === 1 && source.depthWrite && !source.userData.styledFade
                && (!source.clippingPlanes?.length || source.clippingPlanes.length === 1 &&
                    source.clippingPlanes[0].normal.x === 0 && source.clippingPlanes[0].normal.y === -1 &&
                    source.clippingPlanes[0].normal.z === 0 && source.clippingPlanes[0].constant >= neutralPlane - .01);
            const solid = settled || cutout && !source.clippingPlanes?.length && !source.transparent;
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
                opaque.depthWrite = !useDepth || !record.eligible;
            }
            updateBatch(batch, useDepth);
        }
        for (const batch of state.depth) if (batch.dirty) updateBatch(batch, useDepth, true);
    }

    async function prepare({pause} = {}) {
        const stamp = revision, clock = budget(pause), doors = openingDoors(plan);
        const color = [], depth = [], records = [], nodes = [], low = {}, missing = [];
        const before = tally(), materials = new Set(), shapes = new Map(), groups = new Map();
        const ids = new WeakMap();
        const id = value => {
            if (!value || typeof value !== 'object') return value;
            if (!ids.has(value)) ids.set(value, idsCount++);
            return ids.get(value);
        };
        let idsCount = 1;
        const countLow = reason => { low[reason] = (low[reason] || 0) + 1; };
        const disposeBuilt = () => {
            for (const batch of [...color, ...depth]) batch.mesh.geometry.dispose();
            for (const material of materials) material.dispose();
        };
        pieceVisibility?.restore({keepHiddenPads: true});
        try {
            // applyPoints reads the original ranges and keeps changes off the source geometry.
            const bound = await applyPoints(scene, plan, points, manifest.models || [], {pause});
            const byNode = new Map();
            for (const copy of bound.lit) for (const part of copy.parts) {
                if (!byNode.has(part.node)) byNode.set(part.node, []);
                byNode.get(part.node).push(part);
            }
            for (const {id, reason} of bound.unlit) missing.push({id, reason});
            const stack = [scene];
            scene.updateWorldMatrix(true, false);
            while (stack.length) {
                if (clock.due()) await clock.yield();
                const node = stack.pop();
                if (node !== scene) node.updateWorldMatrix(false, false);
                for (let i = node.children.length - 1; i >= 0; i--) stack.push(node.children[i]);
                if (!node.material || node.layers.isEnabled(pickLayer) || node.layers.isEnabled(SOURCE_LAYER)) continue;
                nodes.push(node);
                if (isShown(node)) add(before, drawCounts(node));
                const reason = fallback(node, doors, detail);
                const parts = byNode.get(node) || [];
                const chart = !node.geometry?.userData.bakeExcluded || node.geometry.userData.bakeHeightfield;
                if (reason || !parts.length && !(chart && node.geometry?.attributes.uv3 && node.geometry.attributes.lmLightPage)) {
                    countLow(reason || (node.geometry?.userData.bakeExcluded ? 'no baked model points' : 'no baked chart'));
                    continue;
                }
                const source = node.material;
                const cutout = source.alphaTest > 0 || source.alphaHash || source.alphaToCoverage || source.userData.alphaMode === 'cutout';
                const eligible = !cutout && !source.polygonOffset && source.depthTest;
                const record = {node, source, mask: node.layers.mask, eligible, cutout, batches: new Set(),
                    map: source.map, alphaMap: source.alphaMap, color: source.color.clone()};
                parts.sort((a, b) => a.start - b.start);
                const rows = [];
                for (const span of spans(node, chart ? 'surface' : 'model', parts, manifest.pages)) {
                    rows.push({...span, record, pieceVisible: true});
                    if (clock.due()) await clock.yield();
                }
                if (!rows.some(row => row.kind !== 'low')) { countLow('no baked chart'); continue; }
                if (rows.some(row => row.kind === 'low')) countLow(parts.length ? 'unlit model ranges' : 'uncharted surface triangles');
                records.push(record);
                for (const row of rows) {
                    const names = attributes(row, source);
                    // Clipping planes and their authored opacity identify independently fading channels.
                    // Sources with a live material-param owner stay separate.
                    const live = source.userData.fixtureWeatherOpen || source.userData.releaseMaterialParams;
                    const key = JSON.stringify([node.parent.id, record.mask, node.renderOrder, row.kind,
                        row.kind === 'low' || live ? source.id : null, source.color.toArray(), bakeAuthoredGlow(source),
                        names.map(name => [name, row.geometry.attributes[name].itemSize]), source.side, id(source.map),
                        id(source.alphaMap), source.alphaTest, source.alphaHash, source.alphaToCoverage, source.opacity,
                        source.depthWrite, source.depthTest, source.transparent, source.fog, source.toneMapped,
                        source.polygonOffset, source.polygonOffsetUnits, source.polygonOffsetFactor, source.forceSinglePass,
                        source.premultipliedAlpha, source.dithering, source.clipIntersection, source.vertexColors,
                        source.flatShading, source.wireframe, source.clippingPlanes?.map(id), frameBindings(source).map(([name, {uniforms}]) =>
                            [name, Object.values(uniforms).map(id)])]);
                    if (!shapes.has(key)) shapes.set(key, {rows: [], names, parent: node.parent});
                    shapes.get(key).rows.push(row);
                    if (row.kind !== 'low' && eligible) {
                        const groupKey = JSON.stringify([node.parent.id, record.mask, source.side,
                            source.clippingPlanes?.map(id), source.opacity, source.depthWrite]);
                        if (!groups.has(groupKey)) groups.set(groupKey, {rows: [], parent: node.parent, side: source.side});
                        groups.get(groupKey).rows.push(row);
                    }
                    if (clock.due()) await clock.yield();
                }
            }

            const warm = new THREE.Scene();
            for (const {rows, names, parent} of shapes.values()) {
                const {kind, record: {source, cutout}} = rows[0];
                let material = source, variants;
                if (kind !== 'low') {
                    const options = {sum, detail, manifest, kind};
                    const opaque = bakedMaterial(source, options), clipped = bakedMaterial(source, options);
                    opaque.transparent = false; opaque.opacity = 1; opaque.clippingPlanes = null;
                    clipped.transparent = true;
                    clipped.forceSinglePass ||= cutout;
                    material = opaque; variants = {opaque, clipped};
                    materials.add(opaque); materials.add(clipped);
                }
                const batch = await makeBatch(rows, names, parent, material, clock);
                batch.variants = variants;
                color.push(batch);
                if (variants) for (const m of [variants.opaque, variants.clipped]) {
                    const standin = new THREE.Mesh(batch.mesh.geometry, m);
                    standin.layers.mask = batch.mesh.layers.mask; warm.add(standin);
                }
            }
            const depthMaterials = new Map(), depthParents = new Map();
            for (const {rows, parent, side} of groups.values()) {
                if (!depthMaterials.has(side)) {
                    const material = new THREE.MeshBasicMaterial({side, colorWrite: false, fog: false,
                        polygonOffset: true, polygonOffsetFactor: 0, polygonOffsetUnits: 1});
                    material.userData.bakedFrame = 'depth';
                    depthMaterials.set(side, material); materials.add(material);
                }
                const batch = await makeBatch(rows, ['position'], parent, depthMaterials.get(side), clock, true);
                depth.push(batch);
                if (!depthParents.has(parent)) {
                    const group = new THREE.Group();
                    group.name = 'Baked depth pass'; group.renderOrder = -Infinity;
                    depthParents.set(parent, group);
                }
                depthParents.get(parent).add(batch.mesh);
                warm.add(new THREE.Mesh(batch.mesh.geometry, batch.mesh.material));
            }
            if (renderer.compileAsync) await renderer.compileAsync(warm, camera, scene);
            else renderer.compile?.(warm, camera, scene);
            if (stamp !== revision) { disposeBuilt(); return; }
            for (const batch of color) batch.parent.add(batch.mesh);
            for (const [parent, group] of depthParents) parent.add(group);
            state = {before, color, depth, depthParents, records, nodes, low, missing, materials};
        } catch (error) {
            disposeBuilt();
            throw error;
        } finally {
            pieceVisibility?.apply(scene);
        }
        beforeRender();
    }

    function restore() {
        revision++;
        if (!state) return;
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
            if (state) return Promise.resolve();
            if (!pending) pending = prepare(options).finally(() => { pending = null; });
            return pending;
        },
        beforeRender, restore,
        setDepthFirst(enabled) {
            if (useDepth === !!enabled) return;
            useDepth = !!enabled;
            if (state) for (const batch of [...state.color, ...state.depth]) batch.dirty = true;
            beforeRender();
        },
        stats() {
            const color = tally(), depth = tally(), before = state?.before || tally();
            let textureUnits = 0, addedVertexBytes = 0;
            const programs = new Set();
            const low = {...state?.low};
            if (state) {
                for (const {node} of state.records) if (node.layers.mask) low['active Low presentation'] = (low['active Low presentation'] || 0) + 1;
                for (const node of state.nodes) if (isShown(node)) add(color, drawCounts(node));
                for (const batch of [...state.color, ...state.depth]) {
                    const {mesh} = batch, {geometry, material} = mesh;
                    if (isShown(mesh)) add(material.userData.bakedFrame === 'depth' ? depth : color, drawCounts(mesh));
                    for (const attribute of Object.values(geometry.attributes)) addedVertexBytes += attribute.array.byteLength;
                    addedVertexBytes += batch.index.array.byteLength + batch.saved.byteLength;
                    const variants = batch.variants ? Object.values(batch.variants) : [material];
                    for (const variant of variants) if (variant.userData.bakedFrame) {
                        textureUnits = Math.max(textureUnits, variant.userData.textureUnits || 0);
                        programs.add(JSON.stringify([variant.customProgramCacheKey(), variant.side, !!variant.map,
                            variant.map?.channel, !!variant.alphaMap, variant.alphaMap?.channel, variant.vertexColors,
                            geometry.attributes.color?.itemSize, !!variant.alphaTest, variant.alphaHash, variant.fog && !!scene.fog,
                            variant.transparent, variant.clippingPlanes?.length || 0, variant.alphaToCoverage,
                            variant.dithering, variant.premultipliedAlpha, variant.toneMapped, !!variant.flatShading]));
                    }
                }
            }
            return {before, color, depth, textureUnits, programs: programs.size, addedVertexBytes,
                low, unlitModels: [...state?.missing || []]};
        },
        dispose() { restore(); disposed = true; },
    };
}
