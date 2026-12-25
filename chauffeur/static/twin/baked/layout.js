import {buildAtlas} from '../bake/atlas.js';

export const BAKED_ROOM = Object.freeze({density: 4, page: 1024, gutter: 2});

export function bakedAtlas(root, plan) {
    // This root and its receiving geometry belong to Baked alone. The atlas
    // writes uv3, lmRoom and lmLightPage onto them.
    return buildAtlas(root, plan, {room: BAKED_ROOM});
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
