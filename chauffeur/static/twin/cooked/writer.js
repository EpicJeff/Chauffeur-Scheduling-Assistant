import * as THREE from 'three';
import {COOK_VERSION, createPacker} from './format.js';
import {createMaterialWriter} from './materials.js';
import {loadingPause} from '../loading_budget.js';
import {cookBulb, cookLowPiece, lowPieceReason} from './low_pieces.js';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';
import {environmentBindings} from '../sky/stage_haze.js';

const category = (node, pass) => {
    if (pass === 'plant') return 'plant';
    for (let p=node;p;p=p.parent) {
        const d=p.userData ?? {};
        if (d.kind === 'planting' || d.kind === 'bed_plant' || ['plants','lawn','grass'].includes(d.yardPart) || p.material?.name === 'lawn') return 'plant';
        if (d.modelLod || d.modelRecord || d.modelMaterialKey || d.fixtureModel || d.fixtureModelBatch) return 'model';
    }
    return pass === 'plant' ? 'plant' : 'other';
};

const countOf = geometry => geometry?.index?.count ?? geometry?.attributes?.position?.count ?? 0;
const instancedAttribute = attr => attr.isInstancedBufferAttribute || attr.data?.isInstancedInterleavedBuffer;
const copiesOf = mesh => {
    if (mesh.isInstancedMesh) return mesh.count;
    if (!mesh.geometry?.isInstancedBufferGeometry) return 1;
    const attrs = Object.values(mesh.geometry.attributes).filter(instancedAttribute);
    return Math.min(mesh.geometry.instanceCount, ...attrs.map(attr => attr.count * (attr.meshPerAttribute ?? attr.data?.meshPerAttribute ?? 1)));
};
const rawComponent = (attr, index, lane) => attr.isInterleavedBufferAttribute
    ? attr.data.array[index * attr.data.stride + attr.offset + lane] : attr.array[index * attr.itemSize + lane];
const poseOf = mesh => mesh.isSkinnedMesh ? JSON.stringify([mesh.bindMatrix.elements, mesh.bindMatrixInverse.elements,
    mesh.skeleton.bones.map(bone => bone.matrixWorld.elements), mesh.skeleton.boneInverses.map(matrix => matrix.elements)]) : null;
const visible = node => {
    if (!(node.layers.mask & 1)) return false;
    if (!Array.isArray(node.material) && node.material?.visible === false) return false;
    for (let owner = node; owner; owner = owner.parent) if (!owner.visible) return false;
    return true;
};
const vector = value => value?.toArray ? value.toArray() : [...value];
const jsonCopy = value => JSON.parse(JSON.stringify(value));
// Snapshot the exact drawn transform, including manually owned world matrices.
// show() owns rendering/updating it; the writer never updates the live graph.
const matrixOf = mesh => mesh.matrixWorld.toArray();

function groupsOf(mesh) {
    const geometry = mesh.geometry, start = geometry?.drawRange?.start ?? 0;
    const end = Math.min(countOf(geometry), start + (geometry?.drawRange?.count ?? Infinity));
    const groups = Array.isArray(mesh.material) ? geometry.groups : [{start, count: end - start, materialIndex: 0}];
    return groups.map((group, i) => ({key: i, material: Array.isArray(mesh.material) ? mesh.material[group.materialIndex] : mesh.material,
        start: Math.max(start, group.start), end: Math.min(end, group.start + group.count)}))
        .filter(group => group.material?.visible && group.end > group.start);
}

function plainBasic(material) {
    if (!material?.isMeshBasicMaterial) return false;
    const env = environmentBindings(material);
    return env.base === THREE.Material.prototype.onBeforeCompile && (env.bindings.size > 0
        || material.customProgramCacheKey === THREE.Material.prototype.customProgramCacheKey);
}

// A viewer.cookSource() snapshot (or a function returning it). show() alone owns
// view changes. Cancellation and publication checks also run after every yield.
export async function writeCookedScene({source, views, readTexture, pause = loadingPause()} = {}) {
    const getSource = typeof source === 'function' ? source : null;
    source = getSource ? getSource() : source;
    if (!source) throw new Error('A cook needs a finished, shown Baked source.');
    const frames = source.frames ?? [source.frame ?? source];
    const check = () => {
        if (source.current && !source.current()) throw new Error('Baked frame or finished light was replaced during the cook.');
        if (getSource) {
            const now = getSource(), current = now?.frames ?? [now?.frame ?? now];
            if (!now || now.baked !== source.baked || now.round !== source.round || current.length !== frames.length
                || frames.some((frame, i) => frame.identity !== current[i]?.identity)) throw new Error('Baked frame was replaced during the cook.');
        }
    };
    const wait = async () => { await pause(); check(); };
    const packer = createPacker(), scene = {version: COOK_VERSION, views: [], geometries: [], textures: [],
        materials: [], draws: [], bindings: {}, light: {}, report: []};
    readTexture ??= browserReadTexture({renderer: source.renderer});
    const materials = createMaterialWriter({scene, packer, readTexture, pause: wait});
    const captures = new Map(), geometryCaptures = new Map(), shortIndices = new WeakMap();

    async function capture(mesh, pass, group, indices, view, kinds = null) {
        if (!indices.length) return;
        if (pass !== 'depth' && !Number.isFinite(mesh.renderOrder)) throw new Error(`Non-finite render order in ${mesh.name}`);
        let geometry = geometryCaptures.get(mesh);
        const matrix = matrixOf(mesh);
        if (!geometry) {
            geometry = {mesh, used: new Map(), attributes: {}, draws: [], matrix, pose: poseOf(mesh)};
            geometryCaptures.set(mesh, geometry);
        } else if (matrix.some((v, i) => v !== geometry.matrix[i])) {
            throw new Error(`World matrix changed between cooked views: ${mesh.name}`);
        }
        if (geometry.pose !== poseOf(mesh)) throw new Error(`Pose changed between cooked views: ${mesh.name}`);
        let groups = captures.get(mesh);
        if (!groups) captures.set(mesh, groups = new Map());
        const key = `${pass}:${group.key}`;
        let draw = groups.get(key);
        if (!draw) {
            draw = {name: mesh.name || mesh.uuid, pass, geometry: null, matrix,
                renderOrder: Number.isFinite(mesh.renderOrder) ? mesh.renderOrder : 0,
                layers: mesh.layers.mask >>> 0, instances: null, show: views.map(() => null)};
            groups.set(key, draw); geometry.draws.push(draw); scene.draws.push(draw);
            if (mesh.userData.cookedDiffusers?.length) draw.diffusers = mesh.userData.cookedDiffusers.map(row => ({...row,
                base: packer.array(new Float32Array(row.base), {itemSize:3})}));
            if (mesh.userData.cookedBulb) draw.bulb = mesh.userData.cookedBulb;
        }
        const rewritten = new Uint32Array(indices.length);
        let maxIndex = 0;
        for (let i = 0; i < indices.length; i++) {
            const old = indices[i];
            if (!Number.isInteger(old) || old < 0 || old >= mesh.geometry.attributes.position.count) throw new Error(`Bad triangle index in ${mesh.name}`);
            if (!geometry.used.has(old)) geometry.used.set(old, geometry.used.size);
            rewritten[i] = geometry.used.get(old);
            maxIndex = Math.max(maxIndex, rewritten[i]);
            if (i % 4096 === 0) await wait();
        }
        draw.kinds ??= views.map(() => null);
        draw.kinds[view] = kinds ?? {[category(mesh, pass)]: indices.length / 3};
        draw.show[view] = {index: rewritten, material: await materials.save(group.material, {pass})};
        shortIndices.set(draw.show[view], maxIndex <= 65535);
        const copies = copiesOf(mesh);
        if (copies < 1) throw new Error('An empty instance draw reached the cook.');
        if (mesh.isInstancedMesh) {
            const attrs = {matrix: mesh.instanceMatrix, ...(mesh.instanceColor ? {instanceColor: mesh.instanceColor} : {})};
            for (const [name, attr] of Object.entries(mesh.geometry.attributes)) if (instancedAttribute(attr)) {
                if (name === 'matrix') throw new Error(`Reserved instance attribute matrix in ${mesh.name}`);
                attrs[name] = attr;
            }
            const instances = {};
            for (const [name, attr] of Object.entries(attrs)) {
                const values = new (attr.array ?? attr.data.array).constructor(copies * attr.itemSize);
                for (let i = 0; i < copies; i++) {
                    const from = Math.floor(i / (attr.meshPerAttribute ?? attr.data?.meshPerAttribute ?? 1));
                    if (from >= attr.count) throw new Error(`Missing instance ${name} in ${mesh.name}`);
                    for (let j = 0; j < attr.itemSize; j++) values[i * attr.itemSize + j] = rawComponent(attr, from, j);
                    if (i % 1024 === 0) await wait();
                }
                instances[name] = packer.array(values, {itemSize: attr.itemSize, normalized: attr.normalized});
            }
            if (draw.instances && JSON.stringify(draw.instances) !== JSON.stringify(instances)) throw new Error(`Instances changed between cooked views: ${mesh.name}`);
            draw.instances = instances;
            draw.instanceGpuTypes = Object.fromEntries(Object.entries(attrs)
                .filter(([, attr]) => attr.gpuType !== undefined && attr.gpuType !== THREE.FloatType)
                .map(([name, attr]) => [name, attr.gpuType]));
        }
        scene.report[view].draws++;
        scene.report[view].triangles += indices.length / 3 * copies;
    }

    for (const [view, entry] of views.entries()) {
        check(); await entry.show(); check();
        if (source.beforeRender) source.beforeRender();
        else for (const frame of frames) frame.beforeRender?.();
        check();
        const camera = entry.camera;
        scene.views.push({name: entry.name, camera: {position: vector(camera.position), target: vector(camera.target),
            up: vector(camera.up), fov: camera.fov, near: camera.near, far: camera.far}, limits: jsonCopy(entry.limits ?? {})});
        scene.report.push({draws: 0, triangles: 0, left: []});
        const handled = new Set(), pendingLow = new Map();
        async function addLow(node, group) {
            const cooked = await cookLowPiece(node, group, source, camera, wait);
            const id = await materials.save(cooked.material, {pass:'low'});
            // Transparent objects retain their own sortable draw. Opaque pieces
            // with matching state can safely share one world-space draw.
            const sorting = cooked.material.transparent ? `:${node.uuid}:${group.key}` : '';
            const key = `${id}:${node.renderOrder}:${node.layers.mask}${sorting}`;
            if (!pendingLow.has(key)) pendingLow.set(key, []);
            cooked.userData.panelCategory=category(node, 'low');
            pendingLow.get(key).push(cooked);
        }
        for (const frame of frames) for (const pass of ['color', 'depth']) for (const batch of frame[pass]) {
            const mesh = batch.mesh; handled.add(mesh);
            if (!visible(mesh)) continue;
            for (const group of groupsOf(mesh)) {
                const indices = [], kinds = {model:0, plant:0, other:0};
                for (const row of batch.rows) if (row.shown) {
                    const start = Math.max(row.start, group.start), end = Math.min(row.end, group.end);
                    const r=row.row ?? row, source=r.record?.source;
                    const kind=r.kind === 'model' ? 'model' : source?.name === 'lawn' ? 'plant' : 'other';
                    kinds[kind] += Math.max(0,end-start)/3;
                    for (let i = start; i < end; i++) {
                        indices.push(batch.saved[i]);
                        if (i % 4096 === 0) await wait();
                    }
                }
                if (indices.length % 3) throw new Error(`Broken triangle range in ${mesh.name}`);
                if (pass !== 'depth' && !plainBasic(group.material) && !group.material.userData?.bakedFrame) {
                    scene.report[view].left.push({name: mesh.name, triangles: indices.length / 3, reason: 'lit by Low: batch shader'});
                } else await capture(mesh, pass, group, indices, view, kinds);
            }
            await wait();
        }
        // Lamps' glowing shapes, also of lamps that are off: one draw for each
        // light layer and state, which the reader shows while that lamp is on.
        const bulbs = new Map();
        for (const row of source.bulbShapes?.() ?? []) {
            const state = source.glowState?.bulbs.find(bulb => bulb.key === row.key);
            if (!state || row.layer === null || !row.node.geometry?.attributes.position || !(row.node.layers.mask & 1)) continue;
            handled.add(row.node);
            if (!row.placed) continue;
            const mesh = cookBulb(row), id = await materials.save(mesh.material, {pass:'low'});
            const key = JSON.stringify([id, row.layer, state.on, mesh.renderOrder, mesh.layers.mask]);
            if (!bulbs.has(key)) bulbs.set(key, {bulb:row.key, meshes:[]});
            bulbs.get(key).meshes.push(mesh);
            await wait();
        }
        for (const {bulb, meshes} of bulbs.values()) {
            const [first] = meshes, merged = new THREE.Mesh(mergeGeometries(meshes.map(mesh => mesh.geometry)), first.material);
            merged.name = 'Cooked lamp bulbs'; merged.renderOrder = first.renderOrder; merged.layers.mask = first.layers.mask;
            merged.userData.cookedBulb = bulb;
            await capture(merged, 'low', {key:0, material:first.material}, [...merged.geometry.index.array], view);
        }
        const plants = new Set(frames.flatMap(frame => frame.plantNodes));
        const nodes = new Set(frames.flatMap(frame => [...frame.plantNodes, ...frame.nodes]));
        // Frame nodes exclude Baked's glow. Include the drawn scene so task 73
        // has an explicit ledger for effects and late-arriving Low pieces too.
        source.scene?.traverse(node => { if (node.material) nodes.add(node); });
        for (const node of nodes) {
            if (handled.has(node) || !visible(node) || copiesOf(node) === 0) continue;
            const light = node.userData?.bakedGlow || node.material?.userData?.bakedGlow || node.userData?.sky
                || node.name?.startsWith('sky-') || node === source.glow?.mesh || node === source.reflections?.mesh;
            const groups = groupsOf(node);
            if (!node.geometry?.attributes?.position) {
                scene.report[view].left.push({name: node.name || node.uuid, triangles: node.isSprite ? 2 : 0,
                    reason: light ? 'light writer' : node.isSprite ? 'not in this test: sprite' : 'lit by Low: non-mesh'});
                continue;
            }
            for (const group of groups) {
                const copies = copiesOf(node);
                const triangles = node.isMesh ? Math.floor((group.end - group.start) / 3) * copies : 0;
                const standard = group.material.isMeshStandardMaterial && source.look;
                const excluded = node.userData.fireFlame || node.userData.fireSmoke;
                const unsupported = excluded ? 'not in this test: flame or smoke' : light ? 'light writer' : node.isSprite ? 'not in this test: sprite' : !node.isMesh ? 'lit by Low: non-mesh' : node.isSkinnedMesh && (!standard || !node.skeleton) ? 'lit by Low: skinned mesh'
                    : node.geometry.isInstancedBufferGeometry && !node.isInstancedMesh ? 'lit by Low: procedural instances'
                    : node.isBatchedMesh ? 'lit by Low: batched mesh' : node.morphTargetInfluences?.some(v => v !== 0) ? 'lit by Low: morph targets'
                    : !plants.has(node) && !plainBasic(group.material) ? (standard ? lowPieceReason(node, group.material) : 'lit by Low: material shader') : null;
                if (unsupported) {
                    scene.report[view].left.push({name: node.name || node.uuid, triangles, reason: unsupported});
                } else if (standard && !plants.has(node)) {
                    await addLow(node, group);
                } else {
                    const indices = [];
                    for (let i = group.start; i < group.end; i++) {
                        indices.push(node.geometry.index?.getX(i) ?? i);
                        if (i % 4096 === 0) await wait();
                    }
                    await capture(node, plants.has(node) ? 'plant' : 'low', group, indices, view);
                }
            }
            await wait();
        }
        for (const pieces of pendingLow.values()) {
            const mesh = pieces[0], ranges = []; let start = 0;
            for (const piece of pieces) {
                for (const row of piece.userData.cookedDiffusers) ranges.push({...row, start:row.start + start});
                start += piece.geometry.attributes.position.count;
            }
            const merged = new THREE.Mesh(mergeGeometries(pieces.map(p => p.geometry)), mesh.material);
            merged.name = 'Cooked Low pieces'; merged.renderOrder = mesh.renderOrder; merged.layers.mask = mesh.layers.mask;
            merged.userData.cookedDiffusers = ranges;
            const kinds={model:0,plant:0,other:0};
            for (const piece of pieces) kinds[piece.userData.panelCategory] += piece.geometry.attributes.position.count/3;
            await capture(merged, 'low', {key:0,material:mesh.material}, Array.from({length:start},(_,i)=>i), view, kinds);
            // Arrays are copied by capture's final packing pass; these detached
            // resources were never attached to or disposed from the live scene.
        }
        if (source.sky || source.scene?.background) scene.report[view].left.push({name: 'sky background', triangles: 0, reason: 'light writer'});
        if (source.reflections) scene.report[view].left.push({name: 'reflection capture', triangles: 0, reason: 'light writer'});
    }
    for (const geometry of geometryCaptures.values()) {
        const {mesh, used} = geometry;
        if (geometry.pose !== poseOf(mesh)) throw new Error(`Pose changed during cook: ${mesh.name}`);
        for (const [name, attr] of Object.entries(mesh.geometry.attributes)) {
            if (instancedAttribute(attr)) continue;
            if (mesh.isSkinnedMesh && ['skinIndex', 'skinWeight'].includes(name)) continue;
            const posed = mesh.isSkinnedMesh && ['position', 'normal'].includes(name);
            const Type = posed ? Float32Array : (attr.array ?? attr.data.array).constructor;
            const values = new Type(used.size * attr.itemSize);
            for (const [old, index] of used) {
                // Copy raw storage, preserving normalized and integer attributes.
                if (posed && name === 'position') mesh.getVertexPosition(old, new THREE.Vector3()).toArray(values, index * 3);
                else if (posed) {
                    const normal = new THREE.Vector3().fromBufferAttribute(attr, old);
                    const v = mesh.applyBoneTransform(old, new THREE.Vector4(normal.x, normal.y, normal.z, 0));
                    values.set([v.x, v.y, v.z], index * 3);
                } else for (let lane = 0; lane < attr.itemSize; lane++) values[index * attr.itemSize + lane] = rawComponent(attr, old, lane);
                if (index % 1024 === 0) await wait();
            }
            geometry.attributes[name] = packer.array(values, {itemSize: attr.itemSize, normalized: posed ? false : attr.normalized});
        }
        const index = scene.geometries.length;
        const gpuTypes = Object.fromEntries(Object.entries(mesh.geometry.attributes)
            .filter(([name, attr]) => geometry.attributes[name] && attr.gpuType !== undefined && attr.gpuType !== THREE.FloatType)
            .map(([name, attr]) => [name, attr.gpuType]));
        scene.geometries.push({attributes: geometry.attributes, gpuTypes});
        for (const draw of geometry.draws) {
            draw.geometry = index;
            for (const shown of draw.show) if (shown) shown.index = packer.array(shortIndices.get(shown) ? new Uint16Array(shown.index) : shown.index);
        }
        if (geometry.pose !== poseOf(mesh)) throw new Error(`Pose changed during cook: ${mesh.name}`);
        await wait();
    }
    check();
    return {scene, packer};
}

// Browser adapter. The renderer's target is never changed, rendered or cleared.
// r187 records target ownership in renderer properties; renderTargetFor lets a
// future renderer adapter supply that association without changing the writer.
export function browserReadTexture({renderer, renderTargetFor = texture => renderer?.properties?.get(texture)?.__renderTarget,
    fetch: fetchFile = globalThis.fetch} = {}) {
    return async texture => {
        const image = texture.image;
        if (texture.isRenderTargetTexture) {
            const target = renderTargetFor(texture);
            if (!target || !renderer) throw new Error(`No render target supplied for ${texture.name || texture.uuid}`);
            if (target.isWebGLCubeRenderTarget || target.depth > 1) throw new Error('Layered/cube targets need the light writer.');
            const Type = texture.type === THREE.FloatType ? Float32Array : texture.type === THREE.HalfFloatType ? Uint16Array
                : texture.type === THREE.UnsignedByteType ? Uint8Array : null;
            if (!Type || texture.format !== THREE.RGBAFormat) throw new Error('Unsupported render-target pixel format');
            const data = new Type(target.width * target.height * 4);
            await renderer.readRenderTargetPixelsAsync(target, 0, 0, target.width, target.height, data);
            return {data, width: target.width, height: target.height};
        }
        if (image?.data && ArrayBuffer.isView(image.data)) return {data: image.data, width: image.width, height: image.height, depth: image.depth ?? 1};
        const src = image?.currentSrc || image?.src;
        if (src && typeof location !== 'undefined') {
            const url = new URL(src, location.href);
            if (url.origin === location.origin && ['http:', 'https:'].includes(url.protocol)) {
                const response = await fetchFile(url.href);
                if (!response.ok) throw new Error(`Could not read texture ${url.pathname}`);
                const mime = response.headers.get('content-type')?.split(';')[0];
                if (!mime?.startsWith('image/')) throw new Error(`Texture ${url.pathname} is not an image`);
                return {bytes: new Uint8Array(await response.arrayBuffer()), mime,
                    width: image.naturalWidth || image.width, height: image.naturalHeight || image.height};
            }
        }
        const width = image?.width, height = image?.height;
        if (!width || !height) throw new Error(`No pixels for texture ${texture.name || texture.uuid}`);
        const canvas = new OffscreenCanvas(width, height), context = canvas.getContext('2d', {willReadFrequently: true});
        context.drawImage(image, 0, 0);
        const pixels = context.getImageData(0, 0, width, height).data;
        return {data: new Uint8Array(pixels.buffer, pixels.byteOffset, pixels.byteLength), width, height};
    };
}
