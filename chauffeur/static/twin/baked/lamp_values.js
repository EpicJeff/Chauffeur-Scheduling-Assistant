import * as THREE from 'three';
// Shared arithmetic from applyLamps. rgbOverride is already linear sum light.
export function lampValues(tints, failed = false, rgbOverride = null) {
    const sum = new THREE.Color(0, 0, 0);
    if (!rgbOverride) for (const {rgb, intensity} of tints)
        sum.add(new THREE.Color().setRGB(...rgb.map(x => x / 255), THREE.SRGBColorSpace).multiplyScalar(intensity));
    const rgb = rgbOverride ? [...rgbOverride] : sum.toArray();
    const level = failed ? 0 : Math.max(0, ...rgb);
    return {rgb, glow: {rgb: level ? rgb.map(value => value / level) : [0, 0, 0], level}};
}
