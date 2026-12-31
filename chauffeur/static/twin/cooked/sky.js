import * as THREE from 'three';
import {createBodies} from '../sky/bodies.js';
import {createStars} from '../sky/stars.js';
import {createGPUCloudNoise} from '../sky/cloud_noise_gpu.js';
import {decodeUniform} from './materials.js';
import {preserveRenderer} from '../baked/sum_gpu.js';
import {loadingPause} from '../loading_budget.js';

// A render-target cube keeps Three's live background orientation. Data cube
// textures are flipped by WebGLBackground and cannot stand in for this target.
export function uploadSkyCube(renderer, target, faces) {
    const gl = renderer.getContext();
    const read = gl.getParameter(gl.READ_FRAMEBUFFER_BINDING), draw = gl.getParameter(gl.DRAW_FRAMEBUFFER_BINDING);
    try {return preserveRenderer(renderer)(() => {
        const active = gl.getParameter(gl.ACTIVE_TEXTURE);
        // Three allocates targets on its last texture unit. Preserve that unit
        // as well as the caller's, and keep its texture cache in sync.
        const units = [...new Set([active, gl.TEXTURE0 + gl.getParameter(gl.MAX_COMBINED_TEXTURE_IMAGE_UNITS) - 1])];
        const bindings = units.map(unit => {gl.activeTexture(unit); return gl.getParameter(gl.TEXTURE_BINDING_CUBE_MAP);});
        gl.activeTexture(active);
        const names = ['UNPACK_ALIGNMENT','UNPACK_ROW_LENGTH','UNPACK_IMAGE_HEIGHT','UNPACK_SKIP_PIXELS',
            'UNPACK_SKIP_ROWS','UNPACK_SKIP_IMAGES','UNPACK_FLIP_Y_WEBGL','UNPACK_PREMULTIPLY_ALPHA_WEBGL','UNPACK_COLORSPACE_CONVERSION_WEBGL'];
        const values = names.map(name => gl.getParameter(gl[name]));
        const buffer = gl.getParameter(gl.PIXEL_UNPACK_BUFFER_BINDING);
        try {
            gl.bindBuffer(gl.PIXEL_UNPACK_BUFFER, null);
            names.forEach(name => gl.pixelStorei(gl[name], name === 'UNPACK_ALIGNMENT' ? 1
                : name === 'UNPACK_COLORSPACE_CONVERSION_WEBGL' ? gl.NONE : 0));
            renderer.initRenderTarget(target);
            renderer.state.activeTexture(active);
            renderer.state.bindTexture(gl.TEXTURE_CUBE_MAP, renderer.properties.get(target.texture).__webglTexture, active);
            faces.forEach((data, face) => gl.texSubImage2D(gl.TEXTURE_CUBE_MAP_POSITIVE_X + face, 0, 0, 0,
                target.width, target.height, gl.RGBA, gl.HALF_FLOAT, data));
            if (gl.getError() !== gl.NO_ERROR) throw new Error('Cooked sky upload failed.');
        } finally {
            names.forEach((name, i) => gl.pixelStorei(gl[name], values[i]));
            gl.bindBuffer(gl.PIXEL_UNPACK_BUFFER, buffer);
            units.forEach((unit, i) => {
                renderer.state.activeTexture(unit); renderer.state.bindTexture(gl.TEXTURE_CUBE_MAP, bindings[i], unit);
                // bindTexture(null) binds Three's empty cube. An originally
                // unbound unit must actually be unbound, with its cache cleared.
                if (!bindings[i]) renderer.state.unbindTexture();
            });
            renderer.state.activeTexture(active);
        }
    });} finally {
        renderer.state.bindFramebuffer(gl.DRAW_FRAMEBUFFER, draw);
        renderer.state.bindFramebuffer(gl.READ_FRAMEBUFFER, read);
        // Three's FRAMEBUFFER cache does not track changes to the independent
        // READ binding made while allocating a target.
        gl.bindFramebuffer(gl.READ_FRAMEBUFFER, read);
    }
}

export async function rebuildSky(light, {files, readArray, renderer,
    loadMoon = () => new THREE.TextureLoader().loadAsync(new URL('../sky/assets/moon_lroc_1k.jpg', import.meta.url).href),
    loadStars = async () => {
        const response = await fetch(new URL('../sky/assets/stars.json', import.meta.url));
        if (!response.ok) throw new Error('Star catalogue ' + response.status);
        return response.json();
    }, pause = loadingPause()} = {}) {
    const row = light.sky, object = new THREE.Group(); object.name = 'twin-celestial';
    if (!row) return {background:light.background ? new THREE.Color(...light.background.color) : null,
        object, frame() {}, ready:Promise.resolve(), dispose() {object.removeFromParent();}};
    const target = new THREE.WebGLCubeRenderTarget(row.cube.size, {type:THREE.HalfFloatType,
        colorSpace:THREE.LinearSRGBColorSpace, depthBuffer:false, generateMipmaps:false,
        minFilter:THREE.LinearFilter, magFilter:THREE.LinearFilter});
    try {uploadSkyCube(renderer, target, row.cube.faces.map(face => readArray(face, files)));}
    catch (error) {target.dispose(); throw error;}
    const bodies = createBodies(), stars = createStars(null);
    object.add(bodies.object, stars.object);
    function restore(mesh, saved) {
        mesh.visible = !!saved?.visible;
        if (!saved) return;
        mesh.renderOrder = saved.renderOrder;
        for (const [name, value] of Object.entries(saved.uniforms)) mesh.material.uniforms[name].value = decodeUniform(value, []);
    }
    restore(bodies.object.children[0], row.bodies.sun);
    restore(bodies.object.children[1], row.bodies.moon);
    restore(stars.object, row.stars);
    let disposed = false, noise = null, moon = null;
    const meshes = [...bodies.object.children, stars.object];
    const start = call => Promise.resolve().then(call);
    const ready = Promise.all([
        start(async () => {
            if (!meshes.some(mesh => mesh.material.uniforms.cloudCoverage.value > 0 && mesh.material.uniforms.cloudFade.value > 0)) return;
            noise = createGPUCloudNoise(renderer);
            while (!noise.ready && !disposed) {
                preserveRenderer(renderer)(() => noise.step(4));
                if (noise.error) throw noise.error;
                await pause();
            }
            if (disposed) return;
            for (const mesh of meshes) {
                mesh.material.uniforms.cloudBaseNoise.value = noise.base;
                mesh.material.uniforms.cloudDetailNoise.value = noise.detail;
            }
        }),
        start(async () => {
            if (!row.bodies.moonLoaded) return;
            try {
                const map = await loadMoon();
                if (disposed) {map.dispose(); return;}
                moon = map;
                Object.assign(map, {colorSpace:THREE.SRGBColorSpace, generateMipmaps:true,
                    minFilter:THREE.LinearMipmapLinearFilter, magFilter:THREE.LinearFilter, anisotropy:1});
                map.needsUpdate = true; bodies.setMap(map);
            } catch {bodies.object.children[1].visible = false;}
        }),
        start(async () => {
            if (!row.stars?.loaded) return;
            try {const catalogue = await loadStars(); if (!disposed) stars.setCatalogue(catalogue);}
            catch {stars.object.visible = false;}
        }),
    ]).then(() => undefined);
    return {background:target.texture, object, frame:seconds => stars.frame(seconds), ready,
        dispose() {
            if (disposed) return;
            disposed = true; object.removeFromParent(); noise?.dispose(); moon?.dispose(); bodies.dispose(); stars.dispose(); target.dispose();
        }};
}
