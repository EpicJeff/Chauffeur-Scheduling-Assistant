import * as THREE from 'three';
import {preserveRenderer} from '../baked/sum_gpu.js';
import {loadingPause} from '../loading_budget.js';
import {pack111110} from './light_bits.js';
import {encodeUniform} from './materials.js';
import {BODY_UNIFORMS, STAR_UNIFORMS} from './sky_fields.js';

// A private READ framebuffer leaves the live target and its attachments untouched.
// Restore pixel-pack state too: readPixels is otherwise affected by an in-flight PBO.
export function readLightLayer(renderer, texture, size, layer, level, format, cube = false) {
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
            if (cube) gl.framebufferTexture2D(gl.READ_FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_CUBE_MAP_POSITIVE_X + layer, handle, level);
            else gl.framebufferTextureLayer(gl.READ_FRAMEBUFFER, gl.COLOR_ATTACHMENT0, handle, level, layer);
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

export const readSkyFace = (renderer, texture, size, face) => readLightLayer(renderer, texture, size, face, 0, 'RGBA16F', true);

async function writeSky(source, packer, renderer, wait) {
    const background = source.scene.background;
    if (!background?.isCubeTexture) return null;
    const sky = source.sky, deadline = performance.now() + 30000;
    const pending = async () => {
        while (sky?.pending) {
            if (performance.now() >= deadline) throw new Error('Sky cube did not finish refreshing within 30 s.');
            await wait();
        }
    };
    const nodes = new Map();
    (sky?.object ?? source.scene).traverse(node => { if (node.material) nodes.set(node.name, node); });
    const saveMesh = async (name, spec) => {
        const mesh = nodes.get(name);
        if (!mesh) return null;
        const uniforms = {};
        for (const key of Object.keys(spec)) uniforms[key] = await encodeUniform(mesh.material.uniforms[key]?.value,
            () => {throw new Error('Sky asset must not be embedded.');}, `${name}.${key}`);
        let visible = mesh.material.visible;
        for (let node = mesh; node; node = node.parent) visible &&= node.visible;
        return {uniforms, visible, renderOrder:mesh.renderOrder};
    };
    // A refresh starting while we yield invalidates the six-face snapshot. Retry
    // only once that refresh has finished; never mix two cloud snapshots.
    for (;;) {
        await pending();
        const size = background.image?.[0]?.width ?? background.source?.data?.[0]?.width;
        if (!Number.isSafeInteger(size) || size < 1 || background.type !== THREE.HalfFloatType)
            throw new Error('Sky background is not a resident RGBA16F cube.');
        const row = {cube:{size, format:'RGBA16F', faces:[]}, bodies:{sun:await saveMesh('sky-sun', BODY_UNIFORMS),
            moon:await saveMesh('sky-moon', BODY_UNIFORMS), moonLoaded:false}, stars:await saveMesh('sky-stars', STAR_UNIFORMS)};
        const moon = nodes.get('sky-moon')?.material.uniforms.moonMap.value;
        row.bodies.moonLoaded = !!moon && (moon.image?.width > 1 || !!moon.image?.src);
        if (row.stars) row.stars.loaded = (nodes.get('sky-stars').geometry.attributes.position?.count ?? 0) > 0;
        let retry = false;
        for (let face = 0; face < 6; face++) {
            row.cube.faces.push(packer.array(readSkyFace(renderer, background, size, face)));
            await wait();
            if (sky?.pending) {retry = true; break;}
            if (source.scene.background !== background) throw new Error('Sky background changed during cook.');
        }
        if (!retry) return row;
        if (performance.now() >= deadline) throw new Error('Sky cube did not finish refreshing within 30 s.');
    }
}

export async function writeCookedLight({scene, packer, source, renderer = source.renderer, pause = loadingPause()}) {
    const check = () => { if (source.current && !source.current()) throw new Error('Finished light changed during cook.'); };
    const wait = async () => { await pause(); check(); };
    check();
    const look = source.look;
    if (!look?.palettes) throw new Error('Baked source has no finished sum inputs.');
    const light = {sum: {baked:source.baked, sky:look.sky, fill:look.palettes,
        sun:{direction:look.bounce.direction, rgb:look.bounce.rgb}}, sun:null, reflections:null,
        lamps:source.lamps, sky:null, background:source.scene.background?.isColor ? {color:source.scene.background.toArray()} : null,
        glow:source.glowState ?? {items:[], bulbs:[]}, renderer:{toneMapping:renderer.toneMapping, exposure:renderer.toneMappingExposure,
            outputColorSpace:renderer.outputColorSpace, backgroundIntensity:source.scene.backgroundIntensity,
            environmentIntensity:source.scene.environmentIntensity}, time:source.time ?? null};
    // Freeze CPU values before the first yield. Accessors are appended below.
    const saved = JSON.parse(JSON.stringify(light));
    saved.sky = await writeSky(source, packer, renderer, wait);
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
    const handled = new Map([
        ['sky background', saved.sky || saved.background ? null : 'No cube or plain colour background to save.'],
        ['sky-sun', saved.sky?.bodies.sun ? null : 'Sun mesh was unavailable.'],
        ['sky-moon', saved.sky?.bodies.moon ? null : 'Moon mesh was unavailable.'],
        ['sky-stars', saved.sky?.stars ? null : 'Star mesh was unavailable.'],
        ['Baked lamp glow', source.glowState ? null : 'Lamp glow inputs were unavailable.'],
        ['reflection capture', saved.reflections ? null : 'Reflection texture was unavailable.'],
    ]);
    for (const report of scene.report ?? []) report.left = report.left.flatMap(row => {
        if (row.reason !== 'light writer' || !handled.has(row.name)) return [row];
        const reason = handled.get(row.name);
        return reason ? [{...row, reason}] : [];
    });
    return saved;
}
