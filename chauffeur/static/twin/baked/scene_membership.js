import {EDITOR_LAYER, GIZMO_LAYER} from '../view_modes.js';

export function markLiveOverlay(object) {
    object.userData.liveOverlay = true;
    return object;
}

export function transientBakeNode(node) {
    return node.userData.liveOverlay || node.layers.isEnabled(EDITOR_LAYER)
        || node.layers.isEnabled(GIZMO_LAYER);
}

export function inTransientBakeTree(node) {
    for (let ancestor = node; ancestor; ancestor = ancestor.parent) {
        if (transientBakeNode(ancestor)) return true;
    }
    return false;
}

// The viewing generator gives cut-wall caps their flat plan material.
export const isViewingWallTop = material => material?.name === 'viewing_wall_top';
