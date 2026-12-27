import {buildAtlas} from '../bake/atlas.js';
import {fingerprint} from '../bake/geometry_key.js';
import {inTransientBakeTree, isViewingWallTop} from './scene_membership.js';
import {joinBakedCharts} from './chart_seams.js';
import {viewingWallKind} from './receiver_planes.js';

export const BAKED_ROOM = Object.freeze({density: 4, page: 1024, gutter: 2});

export function bakedAtlas(root, plan) {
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
        const seams = {joined: 0, occluded: 0, pageLimit: 0, areaLimit: 0, overlap: 0};
        const atlas = buildAtlas(root, plan, {room: BAKED_ROOM, independentCharts: true, canonicalSource: true,
            shareCharts: (charts, context) => joinBakedCharts(charts, context, seams),
            canProxy: chart => viewingWallKind(chart.mesh) !== 'cut'});
        const hash = fingerprint();
        hash.add(JSON.stringify(['continuous-receivers-v1', atlas.key]));
        return {...atlas, key: hash.key(), seams};
    } finally {
        for (const [mesh, previous] of exclusions) {
            if (previous === undefined) delete mesh.userData.noBake;
            else mesh.userData.noBake = previous;
        }
    }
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
