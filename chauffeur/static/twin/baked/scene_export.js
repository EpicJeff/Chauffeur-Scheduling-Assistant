import * as THREE from 'three';
import {boundMaterials, materialParts} from '../bake/bindings.js';
import {bakeSamples} from '../bake/fixture_terms.js';
import {fingerprint} from '../bake/geometry_key.js';
import {placedCopies} from '../bake/model_occluders.js';
import {bakeAuthoredGlow, bakeAuthoredMaterial} from '../bake/source.js';
import {SOURCE_LAYER} from '../fixture_models.js';
import {sunPosition} from '../sky/ephemeris.js';
import {modelDirection, resolveSite} from '../sky/look.js';
import {BAKED_ROOM} from './layout.js';
import {materialSkip, movingReason, pieceId, pointOwner, rounded} from './model_points.js';
import {compressPoints, packPoints} from './point_map.js';
import {inTransientBakeTree, isViewingWallTop, transientBakeNode} from './scene_membership.js';
import {resolveReceiverPlanes, viewingWallGroup} from './receiver_planes.js';
import {createSumGpu} from './sum_gpu.js';

const valueOrder = (a, b) => a < b ? -1 : a > b ? 1 : 0;
const vector = value => value?.toArray() ?? null;
const quantizeColor = value => Math.round(255 * Math.max(0, Math.min(1, value)));
const linear = byte => {
    const value = byte / 255;
    return value <= .04045 ? value / 12.92 : ((value + .055) / 1.055) ** 2.4;
};

// The reader returns mean linear RGB. Alpha weights exclude transparent pixels.
export function textureAverage(texture) {
    const canvas = new OffscreenCanvas(32, 32);
    const context = canvas.getContext('2d', {willReadFrequently: true});
    context.drawImage(texture.image, 0, 0, 32, 32);
    const {data} = context.getImageData(0, 0, 32, 32);
    const sum = [0, 0, 0];
    let weight = 0;
    for (let i = 0; i < data.length; i += 4) {
        const alpha = data[i + 3] / 255;
        weight += alpha;
        for (let k = 0; k < 3; k++) sum[k] += linear(data[i + k]) * alpha;
    }
    if (!weight) throw new Error('The texture has no opaque pixels.');
    return sum.map(value => value / weight);
}

function cutoutTexture(material) {
    if (!material || Array.isArray(material) || material.name === 'glass' || material.transmission > 0
        || material.userData.castsShadow === false || material.userData.grassUniforms) return null;
    if (material.alphaTest > 0 || material.userData.seasonFoliage || material.userData.seasonCardAtlas
        || material.userData.alphaMode === 'cutout') return material.alphaMap || material.map;
    return null;
}

function readMaskPixels(renderer, texture, width, height, atlas) {
    const target = new THREE.WebGLRenderTarget(width, height, {depthBuffer: false});
    const geometry = new THREE.PlaneGeometry(2, 2);
    const material = new THREE.RawShaderMaterial({
        uniforms: {source: {value: texture}, atlas: {value: atlas}},
        vertexShader: `
            attribute vec3 position;
            attribute vec2 uv;
            varying vec2 texel;
            void main() { texel = uv; gl_Position = vec4(position, 1.0); }
        `,
        fragmentShader: `
            precision highp float;
            uniform sampler2D source;
            uniform bool atlas;
            varying vec2 texel;
            void main() {
                float u = atlas ? clamp(texel.x * .5, .002, .498) : texel.x;
                gl_FragColor = texture2D(source, vec2(u, texel.y));
            }
        `,
        blending: THREE.NoBlending, depthTest: false, depthWrite: false, toneMapped: false,
    });
    const scene = new THREE.Scene();
    const quad = new THREE.Mesh(geometry, material);
    quad.frustumCulled = false;
    scene.add(quad);
    const camera = new THREE.Camera();
    // Use the light sum's state guard. Its own targets are never used or uploaded.
    const guard = createSumGpu(renderer, {page: 2, pages: 1});
    const stats = {...renderer.info.render};
    const xrEnabled = renderer.xr?.enabled;
    try {
        return guard.preserve(() => {
            if (renderer.xr) renderer.xr.enabled = false;
            renderer.setRenderTarget(target);
            renderer.render(scene, camera);
            const pixels = new Uint8Array(width * height * 4);
            renderer.readRenderTargetPixels(target, 0, 0, width, height, pixels);
            return pixels;
        });
    } finally {
        if (renderer.xr) renderer.xr.enabled = xrEnabled;
        Object.assign(renderer.info.render, stats);
        guard.dispose();
        target.dispose();
        geometry.dispose();
        material.dispose();
    }
}

async function textureMask(texture, channel, {renderer, atlas}) {
    const image = texture.image;
    const sourceWidth = image.width / (atlas ? 2 : 1), sourceHeight = image.height;
    const scale = Math.min(1, 512 / Math.max(sourceWidth, sourceHeight));
    const width = Math.max(1, Math.floor(sourceWidth * scale));
    const height = Math.max(1, Math.floor(sourceHeight * scale));
    let data, flipY = false;
    try {
        if (texture.isRenderTargetTexture) throw new Error('The texture is on the GPU.');
        const canvas = new OffscreenCanvas(width, height);
        const context = canvas.getContext('2d', {willReadFrequently: true});
        context.drawImage(image, 0, 0, sourceWidth, sourceHeight, 0, 0, width, height);
        data = context.getImageData(0, 0, width, height).data;
        flipY = texture.flipY;
    } catch (error) {
        if (!renderer) throw error;
        data = readMaskPixels(renderer, texture, width, height, atlas);
    }
    const alpha = new Uint8Array(width * height);
    for (let y = 0; y < height; y++) {
        const row = flipY ? height - 1 - y : y;
        for (let x = 0; x < width; x++) alpha[y * width + x] = data[4 * (row * width + x) + channel];
    }
    const stream = new Blob([alpha]).stream().pipeThrough(new CompressionStream('deflate'));
    const bytes = new Uint8Array(await new Response(stream).arrayBuffer());
    const chunks = [];
    for (let i = 0; i < bytes.length; i += 8192) {
        chunks.push(String.fromCharCode(...bytes.subarray(i, i + 8192)));
    }
    return {width, height, alpha: btoa(chunks.join(''))};
}

function lampRows(plan, lamps) {
    return lamps.map(light => {
        const missingAim = new Set();
        const emitters = light.emitters?.map((emitter, index) => {
            if (emitter.shape !== 'spot'
                || (Array.isArray(emitter.aim) && emitter.aim.length === 3 && emitter.aim.every(Number.isFinite))) return emitter;
            missingAim.add(index);
            // Keep the shared sample builder's strength calculation. The
            // exported null below tells Cycles the direction is invalid.
            return {...emitter, aim: [0, 0, 0]};
        });
        return {
            id: light.device, kind: light.kind || 0, shapes: emitters?.map(e => e.shape) || null,
            room: light.room ?? null, level: light.level ?? null, building: light.building ?? null,
            samples: bakeSamples(plan, {...light, emitters}).map(s => ({
                source: vector(s.source), origin: vector(s.origin), range: s.range, cd: s.cd, weight: s.weight,
                normal: vector(s.normal), axis: missingAim.has(s.emitter) ? null : vector(s.axis),
                outer: s.outer, inner: s.inner, ...(missingAim.has(s.emitter) ? {spot: true} : {}),
                fixture: emitters?.[s.emitter]?.model_fixture_id ?? null,
                piece: s.piece ? {position: vector(s.piece.position), u: vector(s.piece.u), v: vector(s.piece.v)} : null,
            })),
        };
    }).sort((a, b) => valueOrder(a.id, b.id) || valueOrder(JSON.stringify(a), JSON.stringify(b)));
}

function sunDirections(site) {
    // Use a fixed calendar for reproducible inputs. Longitude anchors each solar day.
    const {lat, lon, front_bearing_deg: front} = resolveSite(site, new Date(Date.UTC(2026, 2, 20, 12)));
    return [[2, 20], [5, 21], [11, 21]].flatMap(([month, day]) => {
        const noon = Date.UTC(2026, month, day, 12) - lon / 15 * 3600000;
        const position = minute => sunPosition(new Date(noon + minute * 60000), lat, lon);
        const daySamples = Array.from({length: 289}, (_, i) => ({minute: i * 5 - 720, ...position(i * 5 - 720)}));
        const daylight = daySamples.filter(({altitude}) => altitude > 5 * Math.PI / 180);
        // At polar sites a season may have no sun above the threshold. Keep
        // samples near the highest sun instead of inventing a different site.
        const peak = daySamples.reduce((a, b) => a.altitude >= b.altitude ? a : b).minute;
        const start = daylight[0]?.minute ?? peak - 45, end = daylight.at(-1)?.minute ?? peak + 45;
        return Array.from({length: 4}, (_, i) => {
            const {azimuth, altitude} = position(start + (end - start) * (i + .5) / 4);
            return modelDirection(azimuth, altitude, front);
        });
    });
}

function* ownerRanges(node, start, stop, owner) {
    const geometry = node.geometry;
    let next = start;
    for (const range of node.userData.snapRanges || geometry.userData.snapRanges || []) {
        const first = Math.max(next, range.start), end = Math.min(stop, range.start + range.count);
        if (end <= first) continue;
        if (first > next) yield {start: next, stop: first, id: owner};
        const id = range.fixtureModel != null ? `fixture:${range.fixtureModel}` : pieceId(range) || owner;
        yield {start: first, stop: end, id};
        next = end;
    }
    if (next < stop) yield {start: next, stop, id: owner};
}

function ownerBounds(root, known) {
    const byId = new Map(), position = new THREE.Vector3();
    const owners = new WeakMap();
    function visit(node, id = null) {
        if (transientBakeNode(node) || node.userData.viewingWalls === 'cut' || node.userData.ghost || movingReason(node)) return;
        id = pointOwner(node) || id;
        if (node.isLOD) {
            const far = node.levels.find(({object}) => object.userData.modelMaterialKey?.[1] === 'lod2.glb');
            const level = far || node.levels[0];
            if (level) visit(level.object, id);
            return;
        }
        const {geometry} = node;
        if (node.isMesh && geometry?.attributes.position && !node.layers.isEnabled(31)
            && !node.layers.isEnabled(SOURCE_LAYER) && !node.userData.bakeOnlyReceiver) {
            owners.set(node, id);
            const attribute = geometry.attributes.position;
            const {start, count} = geometry.drawRange;
            for (const range of ownerRanges(node, start, Math.min(start + count, geometry.index?.count ?? attribute.count), id)) {
                const alignedStop = range.stop - range.stop % 3;
                const alignedStart = Math.ceil(range.start / 3) * 3;
                if (!known.has(range.id) || alignedStop <= alignedStart) continue;
                if (!byId.has(range.id)) byId.set(range.id, new THREE.Box3());
                const box = byId.get(range.id);
                for (let corner = alignedStart; corner < alignedStop; corner++) {
                    const vertex = geometry.index?.getX(corner) ?? corner;
                    if (!node.userData.readUnmaskedPosition?.(vertex, position)) position.fromBufferAttribute(attribute, vertex);
                    box.expandByPoint(position.applyMatrix4(node.matrixWorld));
                }
            }
        }
        for (const child of node.children) visit(child, id);
    }
    visit(root);
    return {owners, byId};
}

function blockerKey(mesh) {
    const hash = fingerprint();
    const {geometry} = mesh;
    for (const attribute of [geometry.attributes.position, geometry.index]) {
        if (!attribute) continue;
        const values = new Float32Array(attribute.count * attribute.itemSize);
        for (let i = 0; i < values.length; i++) {
            values[i] = attribute.getComponent(Math.floor(i / attribute.itemSize), i % attribute.itemSize);
        }
        hash.add(values);
    }
    hash.add(JSON.stringify([mesh.matrixWorld.elements.map(rounded), geometry.drawRange]));
    return hash.key();
}

function* blockerMeshes(node, mapped, modelNodes, malformed, problems, skip) {
    if (transientBakeNode(node) || node.isLOD || node.userData.viewingWalls === 'cut'
        || node.userData.bakeOnlyReceiver || movingReason(node)) return;
    const geometry = node.geometry;
    if (node.isMesh && geometry?.attributes.position && !node.userData.solarConduit && !node.userData.solarConduitHalo
        && !node.layers.isEnabled(31)
        && !node.layers.isEnabled(SOURCE_LAYER)) {
        const material = bakeAuthoredMaterial(null, node) || node.material;
        const reason = materialSkip(material, node);
        if (!reason && !node.isInstancedMesh && !node.userData.noBake && !node.userData.pendingImport
            && !node.userData.ghost && !geometry.userData.bakeHeightfield) {
            const total = geometry.index?.count ?? geometry.attributes.position.count;
            const {start, count} = geometry.drawRange;
            const stop = Math.min(total, start + count), used = mapped.get(node);
            if (stop > start && (start % 3 || stop % 3)) {
                problems.push({mesh: node.name || node.type, reason: 'Blocker draw range does not align with whole triangles'});
            }
            if (!malformed?.has(node) && stop - start >= 3 && (!used || used.size < (stop - start) / 3)) {
                yield {node, material, start, stop, used, key: blockerKey(node)};
            }
        } else if (reason && !mapped.has(node) && !modelNodes.has(node)) skip(reason);
    }
    for (const child of node.children) yield* blockerMeshes(child, mapped, modelNodes, malformed, problems, skip);
}

export function reportCoincidentReceivers(figures, problems) {
    if (figures.coincidentReceiverShare > 1e-6) {
        problems.push({reason: 'Coincident baked receivers remain', area: figures.coincidentReceiverArea});
    }
}

// Build bakedAtlas first, then modelCopies and placePoints. The atlas marks
// charted faces so modelCopies only assigns points to the remaining faces.
export async function exportScene({root, atlas, copies, points, lamps, plan, site = plan.site,
    renderer, textureAverage: readAverage = textureAverage, readMask = textureMask, pause = async () => {}}) {
    root.updateWorldMatrix(true, true);
    atlas.sourceRoot?.updateWorldMatrix(true, true);
    const numbers = new Map(points.models.map(model => [model.id, model]));
    const positions = [], normals = [], uvs = [], mats = [], charts = [], corners = [];
    const groups = [], materials = [], materialIds = new Map(), averages = new Map();
    const problems = [...(copies.problems || []),
        ...(copies.missing || []).map(copy => ({copy, reason: 'Model missing from the scene'}))];
    const skipped = {...copies.skipped}, seen = new Map();
    const skip = reason => { skipped[reason] = (skipped[reason] || 0) + 1; };
    const p = new THREE.Vector3(), n = new THREE.Vector3(), normalMatrix = new THREE.Matrix3();
    const castsById = new Map(placedCopies(plan).map(copy => [copy.id, copy.castsShadow]));
    for (const b of plan.buildings || []) for (const o of b.openings || []) {
        castsById.set(`opening:${b.id}:${o.id}`, o.casts_shadow !== false);
    }
    for (const fixture of Object.values(plan.light_fixtures || {}).flat()) {
        castsById.set(`fixture:${fixture.id}`, fixture.casts_shadow !== false);
    }
    const bounds = ownerBounds(root, castsById);
    const owners = [];
    function recordOwner(id, material, first) {
        const count = mats.length - first;
        if (!count) return;
        const boundsBox = bounds.byId.get(id);
        const box = boundsBox ? [...boundsBox.min.toArray(), ...boundsBox.max.toArray()] : null;
        const casts = castsById.get(id) !== false && material.userData.castsShadow !== false;
        const previous = owners.at(-1);
        if (previous?.id === id && previous.casts === casts && previous.first + previous.count === first
            && first !== groups.at(-1).first) previous.count += count;
        else owners.push({id, first, count, box, casts});
    }

    async function materialId(material, vertexMean) {
        const key = vertexMean?.join(',') ?? '';
        if (!materialIds.has(material)) materialIds.set(material, new Map());
        const ids = materialIds.get(material);
        if (ids.has(key)) return ids.get(key);
        const name = material.name || '';
        let rgb = vector(material.color) || [.5, .5, .5];
        if (vertexMean) rgb = rgb.map((value, k) => value * vertexMean[k]);
        if (material.map) {
            if (!averages.has(material.map)) {
                let mean = null;
                try {
                    const result = await readAverage(material.map);
                    if (result?.length === 3 && Array.from(result).every(Number.isFinite)) mean = Array.from(result);
                } catch { /* Use the material's own colour when the image cannot be read. */ }
                averages.set(material.map, mean);
            }
            const mean = averages.get(material.map);
            if (mean) rgb = rgb.map((value, k) => value * mean[k]);
            else problems.push({material: name, reason: 'Texture average unavailable'});
        }
        const glow = [...bakeAuthoredGlow(material)];
        if (materials.length > 65535) throw new Error('The scene exceeds the 16-bit material index.');
        const id = materials.length;
        materials.push({name, rgb, side: material.side, glow});
        ids.set(key, id);
        return id;
    }

    async function write({geometry, matrix, material, faces, atlasUV, chart = -1, page = -1, pointIndex, first}) {
        const {position, normal, uv3, color} = geometry.attributes;
        const hasColors = material.vertexColors && color?.itemSize >= 3;
        const firstFace = mats.length;
        const rgb = [0, 0, 0];
        const faceColor = hasColors ? [0, 0, 0] : null;
        const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3();
        let area = 0;
        normalMatrix.getNormalMatrix(matrix);
        for (const face of faces) {
            const start = positions.length;
            faceColor?.fill(0);
            for (let k = 0; k < 3; k++) {
                const offset = face * 3 + k;
                const i = geometry.index?.getX(offset) ?? offset;
                p.fromBufferAttribute(position, i).applyMatrix4(matrix);
                positions.push(p.x, p.y, p.z);
                if (faceColor) for (let channel = 0; channel < 3; channel++) {
                    faceColor[channel] += color.getComponent(i, channel);
                }
                if (normal) n.fromBufferAttribute(normal, i).applyNormalMatrix(normalMatrix);
                else n.set(0, 0, 0);
                normals.push(n.x, n.y, n.z);
                if (atlasUV) uvs.push(uv3.getX(i), uv3.getY(i));
                else uvs.push(-1, -1);
                corners.push(pointIndex ? first + pointIndex[i] : -1);
            }
            if (faceColor) {
                a.fromArray(positions, start);
                b.fromArray(positions, start + 3).sub(a);
                c.fromArray(positions, start + 6).sub(a);
                // Cross product length is twice the world-space area.
                const weight = b.cross(c).length();
                area += weight;
                for (let channel = 0; channel < 3; channel++) rgb[channel] += faceColor[channel] * weight;
            }
            mats.push(0);
            charts.push(chart, page);
        }
        const id = await materialId(material, area > 0 ? rgb.map(value => value / (3 * area)) : null);
        mats.fill(id, firstFace);
    }

    const group = name => groups.push({name, first: mats.length});
    const roomCharts = atlas.room.charts;
    const rows = [];
    for (const proxy of [false, true]) {
        const byMesh = new Map();
        for (const chart of roomCharts) {
            const parts = boundMaterials(chart) ? materialParts(chart) : [];
            const selected = parts.length ? parts.filter(part => !!part.proxy === proxy)
                : proxy ? chart.proxies || [] : [chart];
            for (const part of selected) {
                const {mesh} = part;
                if (inTransientBakeTree(mesh) || isViewingWallTop(bakeAuthoredMaterial(root, mesh) || mesh.material)) continue;
                if (!byMesh.has(mesh)) byMesh.set(mesh, []);
                byMesh.get(mesh).push({chart, faces: part.faces});
            }
        }
        for (const [mesh, batches] of byMesh) {
            const material = bakeAuthoredMaterial(root, mesh) || mesh.material;
            const wall = viewingWallGroup(mesh);
            const cut = wall?.userData.viewingWalls === 'cut';
            if (!seen.has(mesh)) seen.set(mesh, new Set());
            const used = seen.get(mesh);
            for (const {chart, faces} of batches) {
                const unique = faces.filter(face => {
                    if (used.has(face)) return false;
                    used.add(face);
                    return true;
                });
                if (!unique.length) continue;
                const first = mats.length;
                await write({geometry: mesh.geometry, matrix: mesh.matrixWorld, material, faces: unique,
                    atlasUV: true, chart: chart.id, page: chart.page});
                for (let i = first; i < mats.length; i++) rows.push({i, cut, proxy, wallLevel: wall?.parent});
            }
            await pause();
        }
    }
    const {receivers, copies: receiverCopies, figures} = resolveReceiverPlanes({positions, normals, uvs, mats, charts, rows, materials});
    const roomMaterials = mats.slice(), roomPages = charts.slice();
    positions.length = normals.length = uvs.length = mats.length = charts.length = corners.length = 0;
    function appendReceiver({vertices, i}) {
        for (const {position, normal, uv} of vertices) {
            positions.push(position.x, position.y, position.z);
            normals.push(normal.x, normal.y, normal.z);
            uvs.push(uv.x, uv.y);
            corners.push(-1);
        }
        mats.push(roomMaterials[i]);
        charts.push(roomPages[2 * i], roomPages[2 * i + 1]);
    }
    group('receivers');
    for (const row of receivers) if (!row.proxy && !row.cut) appendReceiver(row);
    group('covers');
    for (const row of receivers) if (row.proxy && !row.cut) appendReceiver(row);
    const isolatedStart = mats.length;
    for (const row of receivers) if (row.cut) appendReceiver(row);
    const receiverOnly = mats.length - isolatedStart;
    reportCoincidentReceivers(figures, problems);

    function* facesBetween(start, stop, used) {
        for (let offset = Math.ceil(start / 3) * 3; offset + 2 < stop; offset += 3) {
            const face = offset / 3;
            if (!used?.has(face)) yield face;
        }
    }

    group('models');
    for (const copy of [...copies].sort((a, b) => valueOrder(a.id, b.id))) {
        const model = numbers.get(copy.id);
        if (!model || model.count !== copy.count) {
            throw new Error(`Model points do not match copy ${copy.id}.`);
        }
        if (model.first + model.count > 2 ** 31) throw new Error('The scene exceeds the signed model point index.');
        for (const mesh of copy.meshes) {
            const {node, start: sourceStart, count: sourceCount, ranges} = mesh.part;
            if (!seen.has(node)) seen.set(node, new Set());
            const used = seen.get(node);
            for (const range of ranges ?? [{start: sourceStart, end: sourceStart + sourceCount}]) {
                for (const face of facesBetween(range.start, range.end)) {
                    if (used.has(face)) throw new Error(`Triangle has multiple baked receivers in ${copy.id}. Build the baked atlas before modelCopies.`);
                    used.add(face);
                }
            }
            // Model geometry is exported in world space using the shared walk's front-facing order.
            const geometry = mesh.front;
            const total = geometry.index?.count ?? geometry.attributes.position.count;
            const {start, count} = geometry.drawRange;
            const first = mats.length;
            await write({...mesh, geometry, faces: facesBetween(start, Math.min(start + count, total)),
                pointIndex: mesh.points.index, first: model.first + mesh.first});
            recordOwner(copy.id, mesh.material, first);
            await pause();
        }
    }

    group('blockers');
    const blockers = [...blockerMeshes(root, seen, copies.drawnNodes || new Set(), copies.malformed, problems, skip)];
    blockers.sort((a, b) => valueOrder(a.key, b.key));
    for (const {node, material, start, stop, used} of blockers) {
        const trackCutout = cutoutTexture(bakeAuthoredMaterial(root, node) || node.material);
        for (const range of ownerRanges(node, start, stop, bounds.owners.get(node) ?? null)) {
            if (range.start % 3 || range.stop % 3) {
                problems.push({mesh: node.name || node.type, copy: range.id,
                    start: range.start, end: range.stop, reason: 'Blocker owner range does not align with whole triangles'});
            }
            const first = mats.length;
            await write({geometry: node.geometry, matrix: node.matrixWorld, material, faces: facesBetween(range.start, range.stop, used)});
            recordOwner(range.id, material, first);
            if (trackCutout && mats.length > first) {
                const exported = seen.get(node) ?? new Set();
                for (const face of facesBetween(range.start, range.stop)) exported.add(face);
                seen.set(node, exported);
            }
        }
        await pause();
    }
    // Keep alpha-tested casters separate so adding fill does not change any
    // previously baked lamp, sky, bounce, or model point burial calculation.
    const fillMasks = [], masks = new Map();
    const fillBlockers = {name: 'fillBlockers', first: mats.length};
    const instance = new THREE.Matrix4(), matrix = new THREE.Matrix4(), texel = new THREE.Vector2();
    async function writeCutouts(node, owner = null) {
        if (transientBakeNode(node) || movingReason(node) || node.userData.viewingWalls === 'cut'
            || node.userData.noBake || node.userData.ghost || node.userData.bakeOnlyReceiver
            || node.userData.castsShadow === false) return;
        owner = pointOwner(node) || owner;
        if (castsById.get(owner) === false) return;
        if (node.isLOD) {
            if (node.levels.length) await writeCutouts(node.levels[0].object, owner);
            return;
        }
        const {geometry} = node;
        const material = node.isMesh && (bakeAuthoredMaterial(root, node) || node.material);
        const texture = cutoutTexture(material);
        const {position, uv} = geometry?.attributes || {};
        let faces = [];
        if (texture && position && uv && !node.layers.isEnabled(31) && !node.layers.isEnabled(SOURCE_LAYER)) {
            const {start, count} = geometry.drawRange;
            const stop = Math.min(start + count, geometry.index?.count ?? position.count);
            faces = [...facesBetween(start, stop, seen.get(node))];
        }
        if (faces.length) {
            const channel = material.alphaMap ? 1 : 3;
            if (!masks.has(texture)) masks.set(texture, new Map());
            const byChannel = masks.get(texture);
            if (!byChannel.has(channel)) {
                let index = null;
                try {
                    const mask = await readMask(texture, channel, {renderer, atlas: material.userData.seasonCardAtlas > 0});
                    index = fillMasks.push(mask) - 1;
                } catch {
                    problems.push({material: material.name, reason: 'Fill caster alpha texture unavailable'});
                }
                byChannel.set(channel, index);
            }
            const mask = byChannel.get(channel);
            if (mask !== null) {
                if (texture.matrixAutoUpdate) texture.updateMatrix();
                const id = materials.length;
                if (id > 65535) throw new Error('The scene exceeds the 16-bit material index.');
                const wrap = value => value === THREE.RepeatWrapping ? 'repeat' : value === THREE.MirroredRepeatWrapping
                    ? 'mirror' : 'extend';
                materials.push({name: material.name, rgb: [0, 0, 0], side: 2, glow: [0, 0, 0],
                    fillMask: mask, cutoff: (material.alphaTest || .5) / Math.max(material.opacity, 1e-8),
                    wrap: [wrap(texture.wrapS), wrap(texture.wrapT)]});
                const instanced = node.isInstancedMesh;
                for (let copy = 0; copy < (instanced ? node.count : 1); copy++) {
                    if (instanced) node.getMatrixAt(copy, instance);
                    matrix.copy(node.matrixWorld);
                    if (instanced) matrix.multiply(instance);
                    for (const face of faces) {
                        for (let k = 0; k < 3; k++) {
                            const offset = face * 3 + k;
                            const vertex = geometry.index?.getX(offset) ?? offset;
                            p.fromBufferAttribute(position, vertex).applyMatrix4(matrix);
                            texel.fromBufferAttribute(uv, vertex).applyMatrix3(texture.matrix);
                            positions.push(p.x, p.y, p.z);
                            uvs.push(texel.x, texel.y);
                            normals.push(0, 0, 0);
                            corners.push(-1);
                        }
                        mats.push(id);
                        charts.push(-1, -1);
                    }
                }
                await pause();
            }
        }
        for (const child of node.children) await writeCutouts(child, owner);
    }
    await writeCutouts(root);
    if (mats.length > fillBlockers.first) groups.push(fillBlockers);
    groups.forEach((group, i) => { group.count = (groups[i + 1]?.first ?? mats.length) - group.first; });

    const layout = atlas.key;
    const sortedLamps = lampRows(plan, lamps);
    const suns = sunDirections(site);
    const hash = fingerprint();
    // Only the PC computes inputs. Round sample numbers for the fingerprint
    // while keeping the samples' full precision for the baker.
    const lampKeys = sortedLamps.map(({samples, ...lamp}) => [lamp, JSON.stringify(samples,
        (_, value) => typeof value === 'number' && Number.isFinite(value) ? rounded(value) / 1e4 : value)]);
    const ownerKeys = owners.map(owner => ({...owner, box: owner.box?.map(rounded) ?? null}));
    hash.add(JSON.stringify([layout, lampKeys, points.models, ownerKeys, suns,
        [...copies].sort((a, b) => valueOrder(a.id, b.id)).map(copy => copy.hash)]));
    const colors = materials.map(({rgb, side, glow}) =>
        JSON.stringify([...rgb.map(quantizeColor), side, ...glow.map(quantizeColor)]));
    const palette = [...new Set(colors)].sort();
    const colorIds = new Map(palette.map((color, i) => [color, i]));
    const assignments = colors.map(color => colorIds.get(color));
    hash.add(JSON.stringify(palette));
    hash.add(Uint16Array.from(mats, id => assignments[id]));
    hash.add(JSON.stringify([receiverOnly, receiverCopies]));
    hash.add(Float32Array.from(positions.slice(0, groups[2].first * 9)));
    hash.add(Float32Array.from(uvs.slice(0, groups[2].first * 6)));
    for (const blocker of blockers) hash.add(blocker.key);
    if (fillMasks.length) {
        hash.add(JSON.stringify([fillMasks, materials.filter(row => row.fillMask !== undefined)]));
        hash.add(Float32Array.from(positions.slice(fillBlockers.first * 9)));
        hash.add(Float32Array.from(uvs.slice(fillBlockers.first * 6)));
        hash.add(Uint16Array.from(mats.slice(fillBlockers.first)));
    }

    const rawPoints = points.models.length ? packPoints(copies, points) : null;
    const pointFile = rawPoints ? await compressPoints(rawPoints) : null;
    const scene = {
        page: BAKED_ROOM.page, pages: atlas.room.pages, vertexPages: points.vertexPages,
        layout, models: points.models, points: pointFile ? {bytes: pointFile.byteLength, raw: rawPoints.byteLength} : null,
        inputs: hash.key(), triangles: mats.length,
        groups, owners, materials, lamps: sortedLamps, suns, skipped, problems, figures, receiverOnly, receiverCopies,
        ...(fillMasks.length ? {fillMasks} : {}),
        charts: roomCharts.map(c => ({id: c.id, page: c.page, rect: [c.rect.x, c.rect.y, c.rect.w, c.rect.h],
            room: c.room, outdoor: c.outdoor, density: c.density, field: !!c.heightfield})),
        rooms: atlas.room.rooms.map(r => ({id: r.id, name: r.name ?? null, outdoor: !!r.outdoor,
            building: r.building ?? null, level: r.level ?? null})),
    };
    return {scene, pointFile, buffers: {pos: new Float32Array(positions), nor: new Float32Array(normals), uv: new Float32Array(uvs),
        mat: new Uint16Array(mats), chart: new Int32Array(charts), point: new Int32Array(corners)}};
}
