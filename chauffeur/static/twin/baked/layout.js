import {buildAtlas} from '../bake/atlas.js';
import {inTransientBakeTree} from './scene_membership.js';

export const BAKED_ROOM = Object.freeze({density: 4, page: 1024, gutter: 2});

export function bakedAtlas(root, plan) {
    // This root and its receiving geometry belong to Baked alone. The atlas
    // writes uv3, lmRoom and lmLightPage onto them.
    const exclusions = [];
    root.traverse(mesh => {
        if (!mesh.isMesh || mesh.userData.noBake) return;
        if (inTransientBakeTree(mesh)) {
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
        return buildAtlas(root, plan, {room: BAKED_ROOM});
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
