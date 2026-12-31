import * as THREE from 'three';
import {transparentSort} from './render_order.js';

export function configureHouseRenderer(renderer, {pixelRatio = 1, clipping = true} = {}) {
    renderer.setPixelRatio(pixelRatio);
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.info.autoReset = false;
    renderer.localClippingEnabled = clipping;
    renderer.setTransparentSort?.(transparentSort);
}
