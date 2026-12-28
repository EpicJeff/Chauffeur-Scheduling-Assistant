import {atlasMesh, buildAtlas} from '../bake/atlas.js';
import {fingerprint} from '../bake/geometry_key.js';
import {inTransientBakeTree, isViewingWallTop} from './scene_membership.js';
import {joinBakedCharts} from './chart_seams.js';
import {viewingWallKind} from './receiver_planes.js';
import {withAuthoredMaterials} from '../bake/source.js';
import {trackBakedGeometry} from './stored_layout.js';
export {captureBakedReceivers, loadBakedAtlas, releaseBakedAtlas, saveBakedAtlas, storedLayoutKey} from './stored_layout.js';

export const BAKED_ROOM = Object.freeze({density: 4, page: 1024, gutter: 2});

export const BAKED_LAYOUT_VERSION = 'indoor-own-rect-v2';

function bakedReceiver(mesh) {
    if (inTransientBakeTree(mesh) || isViewingWallTop(mesh.material)) return false;
    for (let node = mesh; node; node = node.parent) {
        if (node.userData.fixtureModelBatch || node.userData.fixtureModel != null) return false;
    }
    return true;
}

export function drawnBakedReceivers(root) {
    const meshes = [];
    root.updateWorldMatrix(true, true);
    withAuthoredMaterials(root, () => root.traverse(mesh => {
        if (atlasMesh(mesh) && bakedReceiver(mesh) && !mesh.userData.bakeOnlyReceiver) meshes.push(mesh);
    }));
    return meshes;
}

function withBakedReceivers(root, run) {
    // This root and its receiving geometry belong to Baked alone. The atlas
    // writes uv3, lmRoom and lmLightPage onto them.
    const exclusions = [];
    root.traverse(mesh => {
        if (!mesh.isMesh || mesh.userData.noBake) return;
        if (!bakedReceiver(mesh)) {
            exclusions.push([mesh, mesh.userData.noBake]);
            mesh.userData.noBake = true;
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

export function bakedAtlas(root, plan) {
    return withBakedReceivers(root, () => trackBakedGeometry(root, () => {
        const seams = {joined: 0, occluded: 0, pageLimit: 0, areaLimit: 0, overlap: 0};
        const atlas = buildAtlas(root, plan, {room: BAKED_ROOM, independentCharts: true, canonicalSource: true,
            shareCharts: (charts, context) => joinBakedCharts(charts, context, seams),
            canProxy: chart => chart.outdoor && viewingWallKind(chart.mesh) !== 'cut'});
        const hash = fingerprint();
        hash.add(JSON.stringify([BAKED_LAYOUT_VERSION, atlas.key]));
        return {...atlas, key: hash.key(), seams};
    }));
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
