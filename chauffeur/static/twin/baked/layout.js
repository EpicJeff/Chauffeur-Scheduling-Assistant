import {buildAtlas} from '../bake/atlas.js';
import {fingerprint} from '../bake/geometry_key.js';
import {inTransientBakeTree, isViewingWallTop} from './scene_membership.js';
import {joinBakedCharts} from './chart_seams.js';
import {viewingWallKind} from './receiver_planes.js';
import {atlasJob, applyAtlas, covered, decodeAtlas, encodeAtlas, packAtlas} from '../bake/atlas_transport.js';
import {bakeSource, withAuthoredMaterials} from '../bake/source.js';

export const BAKED_ROOM = Object.freeze({density: 4, page: 1024, gutter: 2});

const cacheLayout = {room: BAKED_ROOM, version: 'continuous-receivers-v1'};

function withBakedReceivers(root, run) {
    // This root and its receiving geometry belong to Baked alone. The atlas
    // writes uv3, lmRoom and lmLightPage onto them.
    const exclusions = [];
    root.traverse(mesh => {
        if (!mesh.isMesh || mesh.userData.noBake) return;
        if (inTransientBakeTree(mesh) || isViewingWallTop(mesh.material)) {
            exclusions.push([mesh, mesh.userData.noBake]);
            mesh.userData.noBake = true;
            return;
        }
        for (let node = mesh; node; node = node.parent) {
            if (!node.userData.fixtureModelBatch && node.userData.fixtureModel == null) continue;
            // The fixture batching path can produce atlas-eligible geometry.
            // Its copies already share the model point map.
            exclusions.push([mesh, mesh.userData.noBake]);
            mesh.userData.noBake = true;
            break;
        }
    });
    try {
        return withAuthoredMaterials(root, run);
    } finally {
        for (const [mesh, previous] of exclusions) {
            if (previous === undefined) delete mesh.userData.noBake;
            else mesh.userData.noBake = previous;
        }
    }
}

function atlasInput(root, plan) {
    const source = bakeSource(root, true), meshes = covered(source);
    const {cacheKey, uvKey, plantRevisions} = atlasJob(source, plan, cacheLayout,
        {copyGeometry: false, exactTerrain: true});
    return {source, meshes, cacheKey: 'baked-' + cacheKey, uvKey, plantRevisions};
}

export function bakedAtlas(root, plan, {store = false} = {}) {
    return withBakedReceivers(root, () => {
        const input = store ? atlasInput(root, plan) : null;
        let packed;
        const beforeBind = input && (atlas => {
            packed = packAtlas(atlas, input.meshes, {copyGeometry: false});
        });
        const seams = {joined: 0, occluded: 0, pageLimit: 0, areaLimit: 0, overlap: 0};
        const atlas = buildAtlas(root, plan, {room: BAKED_ROOM, independentCharts: true, canonicalSource: true,
            shareCharts: (charts, context) => joinBakedCharts(charts, context, seams),
            canProxy: chart => viewingWallKind(chart.mesh) !== 'cut', beforeBind: beforeBind || undefined});
        const hash = fingerprint();
        hash.add(JSON.stringify([cacheLayout.version, atlas.key]));
        const key = hash.key();
        if (!input) return {...atlas, key, seams};
        const {cacheKey, uvKey, meshes} = input;
        const data = {...(packed || packAtlas(atlas, meshes, {copyGeometry: false})), key, uvKey, seams};
        return {...atlas, key, seams, storage: {cacheKey, data}};
    });
}

const atlasPath = key => 'api/house/atlases/' + key;

export async function saveBakedAtlas(atlas, api, {signal} = {}) {
    const {cacheKey, data} = atlas.storage;
    const body = await encodeAtlas(data, {signal});
    const response = await api(atlasPath(cacheKey), {method: 'PUT', body, signal,
        headers: {'Content-Type': 'application/octet-stream'}});
    if (!response.ok) throw new Error(`Could not save the finished light layout (HTTP ${response.status}).`);
}

export async function loadBakedAtlas(root, plan, {signal, api = (path, init) =>
    fetch((globalThis.window?.chfBase ?? '../') + path, init)} = {}) {
    signal?.throwIfAborted();
    const input = withBakedReceivers(root, () => atlasInput(root, plan));
    let data;
    try {
        const response = await api(atlasPath(input.cacheKey), {signal});
        if (response.ok) data = await decodeAtlas(await response.arrayBuffer(), {signal});
    } catch { /* A failed cache read still allows a local layout. */ }
    signal?.throwIfAborted();
    if (data?.uvKey === input.uvKey && /^[0-9a-f]{32}$/.test(data.key) &&
        data.geometries?.length === input.meshes.length && Array.isArray(data.room?.charts) &&
        data.room.charts.every(c => input.meshes[c?.mesh] && (!c.proxies ||
            Array.isArray(c.proxies) && c.proxies.every(p => input.meshes[p?.mesh])))) {
        const current = {...data, room: {...data.room, plan}};
        return withBakedReceivers(root, () => ({
            ...applyAtlas(current, root, cacheLayout, input), seams: data.seams, plantRevisions: input.plantRevisions,
        }));
    }
    return bakedAtlas(root, plan);
}

export function layoutReport({room: {pages, charts}}) {
    let texels = 0;
    let thin = 0;
    for (const {rect: {w, h}} of charts) {
        texels += w * h;
        if (w < 2 || h < 2) thin++;
    }
    return {pages, charts: charts.length, texels, fill: pages ? texels / (pages * BAKED_ROOM.page ** 2) : 0, thin};
}
