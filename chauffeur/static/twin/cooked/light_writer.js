import * as THREE from 'three';
import {preserveRenderer} from '../baked/sum_gpu.js';
import {loadingPause} from '../loading_budget.js';
import {pack111110} from './light_bits.js';

// A private READ framebuffer leaves the live target and its attachments untouched.
// Restore pixel-pack state too: readPixels is otherwise affected by an in-flight PBO.
export function readLightLayer(renderer, texture, size, layer, level, format) {
    return preserveRenderer(renderer)(() => {
        const gl = renderer.getContext();
        const read = gl.getParameter(gl.READ_FRAMEBUFFER_BINDING);
        const pack = gl.getParameter(gl.PIXEL_PACK_BUFFER_BINDING);
        const names = ['PACK_ALIGNMENT', 'PACK_ROW_LENGTH', 'PACK_SKIP_PIXELS', 'PACK_SKIP_ROWS'];
        const values = names.map(name => gl.getParameter(gl[name]));
        const fb = gl.createFramebuffer();
        try {
            const handle = renderer.properties.get(texture).__webglTexture;
            if (!handle) throw new Error('Finished light texture is not resident.');
            gl.bindFramebuffer(gl.READ_FRAMEBUFFER, fb);
            gl.framebufferTextureLayer(gl.READ_FRAMEBUFFER, gl.COLOR_ATTACHMENT0, handle, level, layer);
            gl.readBuffer(gl.COLOR_ATTACHMENT0);
            if (gl.checkFramebufferStatus(gl.READ_FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE)
                throw new Error('Finished light read framebuffer is incomplete.');
            gl.bindBuffer(gl.PIXEL_PACK_BUFFER, null);
            names.forEach((name, i) => gl.pixelStorei(gl[name], i ? 0 : 1));
            const offeredFormat = gl.getParameter(gl.IMPLEMENTATION_COLOR_READ_FORMAT);
            const offeredType = gl.getParameter(gl.IMPLEMENTATION_COLOR_READ_TYPE);
            const n = size * size;
            let data;
            if (format === 'R8') {
                if (offeredFormat === gl.RED && offeredType === gl.UNSIGNED_BYTE) {
                    data = new Uint8Array(n); gl.readPixels(0, 0, size, size, gl.RED, gl.UNSIGNED_BYTE, data);
                } else {
                    const rgba = new Uint8Array(n * 4);
                    gl.readPixels(0, 0, size, size, gl.RGBA, gl.UNSIGNED_BYTE, rgba);
                    data = Uint8Array.from({length:n}, (_, i) => rgba[i * 4]);
                }
            } else if (format === 'R11F_G11F_B10F' && offeredFormat === gl.RGB && offeredType === gl.UNSIGNED_INT_10F_11F_11F_REV) {
                data = new Uint32Array(n);
                gl.readPixels(0, 0, size, size, gl.RGB, gl.UNSIGNED_INT_10F_11F_11F_REV, data);
            } else if (format === 'RGBA16F' && offeredFormat === gl.RGBA && offeredType === gl.HALF_FLOAT) {
                data = new Uint16Array(n * 4);
                gl.readPixels(0, 0, size, size, gl.RGBA, gl.HALF_FLOAT, data);
            } else {
                const rgba = new Float32Array(n * 4);
                gl.readPixels(0, 0, size, size, gl.RGBA, gl.FLOAT, rgba);
                if (rgba.some(Number.isNaN)) throw new Error('NaN in cooked reflection light.');
                data = format === 'RGBA16F' ? Uint16Array.from(rgba, value => {
                    // All finite half floats (including subnormals) are exact in float32.
                    if (Math.abs(value) === Infinity) return value < 0 ? 0xfc00 : 0x7c00;
                    return THREE.DataUtils.toHalfFloat(value);
                }) : Uint32Array.from({length:n}, (_, i) => pack111110(...rgba.subarray(i * 4, i * 4 + 3)));
            }
            if (gl.getError() !== gl.NO_ERROR) throw new Error('Finished light readPixels failed.');
            return data;
        } finally {
            names.forEach((name, i) => gl.pixelStorei(gl[name], values[i]));
            gl.bindBuffer(gl.PIXEL_PACK_BUFFER, pack);
            gl.bindFramebuffer(gl.READ_FRAMEBUFFER, read);
            gl.deleteFramebuffer(fb);
        }
    });
}

export async function writeCookedLight({scene, packer, source, renderer = source.renderer, pause = loadingPause()}) {
    const check = () => { if (source.current && !source.current()) throw new Error('Finished light changed during cook.'); };
    const wait = async () => { await pause(); check(); };
    check();
    const look = source.look;
    if (!look?.palettes) throw new Error('Baked source has no finished sum inputs.');
    const light = {sum: {baked:source.baked, sky:look.sky, fill:look.palettes,
        sun:{direction:look.bounce.direction, rgb:look.bounce.rgb}}, sun:null, reflections:null,
        lamps:source.lamps, renderer:{toneMapping:renderer.toneMapping, exposure:renderer.toneMappingExposure,
            outputColorSpace:renderer.outputColorSpace, backgroundIntensity:source.scene.backgroundIntensity,
            environmentIntensity:source.scene.environmentIntensity}, time:source.time ?? null};
    // Freeze CPU values before the first yield. Accessors are appended below.
    const saved = JSON.parse(JSON.stringify(light));
    const day = source.day.cookSource();
    if (day.cache && day.current.sun.rgb.some(value => value > 0)) {
        const {width:page, depth:layers} = day.cache;
        saved.sun = {direction:[...day.current.sun.direction], rgb:[...day.current.sun.rgb], page, layers, format:'R8', data:[]};
        for (let layer = 0; layer < layers; layer++) {
            saved.sun.data.push(packer.array(readLightLayer(renderer, day.cache.texture, page, layer, 0, 'R8')));
            await wait();
        }
    }
    const refl = source.reflections, texture = refl?.texture;
    if (texture) {
        const u = refl.uniforms, stats = refl.stats(), layers = texture.image.depth;
        const row = {size:stats.size, maxLod:stats.maxLod, layers, format:stats.format, levels:[],
            tableCapacity:refl.tableCapacity, placeCount:u.bakedPlaceCount.value,
            sunDir:u.bakedSunDir.value.toArray(), sunRgb:u.bakedSunRgb.value.toArray(), skyFillLum:u.bakedSkyFillLum.value.toArray()};
        for (const name of ['centre','min','max','avg']) {
            const vectors = u['bakedPlace' + name[0].toUpperCase() + name.slice(1)].value;
            row[name] = packer.array(new Float32Array(vectors.flatMap(v => v.toArray())), {itemSize:4});
        }
        for (let level = 0; level <= row.maxLod; level++) {
            const size = row.size >> level, data = [];
            for (let layer = 0; layer < layers; layer++) {
                data.push(packer.array(readLightLayer(renderer, texture, size, layer, level, row.format)));
                await wait();
            }
            row.levels.push({size, data});
        }
        saved.reflections = row;
    }
    check(); scene.light = saved;
    return saved;
}
