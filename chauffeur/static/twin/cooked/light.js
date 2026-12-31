import * as THREE from 'three';
import {makeDirectPass} from '../baked/direct_pass.js';
import {makePlaceUniformsGroup} from '../baked/place_table.js';
import {lampValues} from '../baked/lamp_values.js';
import {createBakedGlow} from '../baked/glow.js';

export function rebuildGlow(light, {renderer, scene, camera}) {
    const glow = createBakedGlow({renderer, scene, camera});
    glow.setLamps(light.glow?.items ?? []);
    for (const bulb of light.glow?.bulbs ?? []) glow.update(bulb.key, bulb.rgb, bulb.level);
    for (const lamp of light.lamps ?? []) glow.update(lamp.id, lamp.glow.rgb, lamp.glow.level);
    return glow;
}

export function applySum(light, sum) {
    sum.setSky(light.sum.sky); sum.setFill(light.sum.fill);
    sum.setSun(light.sum.sun.direction, light.sum.sun.rgb);
}
const arrays = (data, files, readArray, joined) => {
    if (joined?.has(data)) return joined.get(data);
    const chunks = data.map(a => readArray(a, files));
    const result = new chunks[0].constructor(chunks.reduce((n, a) => n + a.length, 0));
    let at = 0; for (const chunk of chunks) { result.set(chunk, at); at += chunk.length; }
    return result;
};
// Cooked-only preparation: bounded copies for the contiguous texture inputs.
export async function prepareLightArrays(light, {files, readArray}, pause) {
    const joined = new Map();
    const lists = [...(light.sun ? [light.sun.data] : []), ...(light.reflections?.levels.map(l => l.data) ?? [])];
    for (const data of lists) {
        const chunks = data.map(a => readArray(a, files));
        if (chunks.length === 1) {joined.set(data, chunks[0]); continue;}
        const result = new chunks[0].constructor(chunks.reduce((n, a) => n + a.length, 0));
        let at = 0;
        for (const chunk of chunks) {
            const step = 1048576 / chunk.BYTES_PER_ELEMENT;
            for (let i = 0; i < chunk.length; i += step) {
                const part = chunk.subarray(i, i + step); result.set(part, at); at += part.length;
                await pause();
            }
        }
        joined.set(data, result);
    }
    return joined;
}
export function rebuildSun(light, {files, readArray, joined}) {
    const row = light.sun;
    if (!row) return {direct:Object.assign(() => {}, {busy:false}), texture:null, dispose() {}};
    const texture = new THREE.DataArrayTexture(arrays(row.data, files, readArray, joined), row.page, row.page, row.layers);
    Object.assign(texture, {format:THREE.RedFormat, type:THREE.UnsignedByteType, internalFormat:'R8',
        minFilter:THREE.NearestFilter, magFilter:THREE.NearestFilter, generateMipmaps:false});
    texture.needsUpdate = true;
    const pass = makeDirectPass(texture), camera = new THREE.Camera();
    pass.material.uniforms.sunRgb.value.fromArray(row.rgb);
    const direct = ({renderer, slots}) => {
        if (!slots?.length) return;
        const data = pass.data.array, uniforms = pass.material.uniforms;
        for (let start = 0; start < slots.length;) {
            const layer = slots[start].page;
            let end = start;
            while (end < slots.length && slots[end].page === layer) {
                const {x, y, slotX, slotY} = slots[end];
                const at = (end++ - start) * 4;
                data[at] = x; data[at + 1] = y; data[at + 2] = slotX; data[at + 3] = slotY;
            }
            pass.update(end - start); uniforms.inputLayer.value = layer;
            renderer.render(pass.scene, camera); start = end;
        }
    };
    direct.busy = false;
    return {direct, texture, dispose() {pass.dispose(); texture.dispose();}};
}
export function rebuildReflections(light, {files, readArray, joined}) {
    const row = light.reflections;
    if (!row) return null;
    const mipmaps = row.levels.map(level => ({data:arrays(level.data, files, readArray, joined), width:level.size, height:level.size, depth:row.layers}));
    const texture = new THREE.DataArrayTexture(mipmaps[0].data, row.size, row.size, row.layers);
    Object.assign(texture, {mipmaps, format:row.format === 'RGBA16F' ? THREE.RGBAFormat : THREE.RGBFormat,
        type:row.format === 'RGBA16F' ? THREE.HalfFloatType : THREE.UnsignedInt101111Type, internalFormat:row.format,
        minFilter:THREE.LinearMipmapNearestFilter, magFilter:THREE.LinearFilter,
        wrapS:THREE.ClampToEdgeWrapping, wrapT:THREE.ClampToEdgeWrapping, generateMipmaps:false});
    texture.needsUpdate = true;
    const handle = makePlaceUniformsGroup(row.tableCapacity), uniforms = {
        bakedRefl:{value:texture}, bakedReflMaxLod:{value:row.maxLod}, bakedReflSize:{value:row.size},
        bakedPlaceCount:{value:row.placeCount}, bakedCaptureMode:{value:0},
        bakedSunDir:{value:new THREE.Vector3(...row.sunDir)}, bakedSunRgb:{value:new THREE.Vector3(...row.sunRgb)},
        bakedSkyFillLum:{value:new THREE.Vector3(...row.skyFillLum)},
    };
    for (const [i, name] of ['centre','min','max','avg'].entries()) {
        const values = readArray(row[name], files), uniform = handle.group.uniforms[i];
        uniform.value.forEach((v, j) => v.fromArray(values, j * 4));
        uniforms['bakedPlace' + name[0].toUpperCase() + name.slice(1)] = uniform;
    }
    const places = Array.from({length:row.placeCount}, (_, i) => ({index:i, slot:i,
        centre:new THREE.Vector3().copy(handle.centre[i]), layer:handle.centre[i].w,
        box:new THREE.Box3(new THREE.Vector3().copy(handle.min[i]), new THREE.Vector3().copy(handle.max[i])),
        avg:new THREE.Vector3().copy(handle.avg[i]), ready:handle.centre[i].w >= 0}));
    return {texture, uniforms, tableCapacity:row.tableCapacity, placeGroup:handle.group, places, settled:true,
        dispose() {texture.dispose(); handle.release();}};
}
// r187's data-array branch only uploads level zero. Allocate through Three (which
// counts mipmaps for storage), then upload every saved level before first draw.
export function uploadReflections(renderer, rebuilt) {
    if (!rebuilt || rebuilt.uploaded) return;
    const texture = rebuilt.texture, gl = renderer.getContext();
    renderer.initTexture(texture);
    const active = gl.getParameter(gl.ACTIVE_TEXTURE), previous = gl.getParameter(gl.TEXTURE_BINDING_2D_ARRAY);
    const names = ['UNPACK_ALIGNMENT','UNPACK_ROW_LENGTH','UNPACK_IMAGE_HEIGHT','UNPACK_SKIP_PIXELS','UNPACK_SKIP_ROWS','UNPACK_SKIP_IMAGES'];
    const values = names.map(name => gl.getParameter(gl[name]));
    const buffer = gl.getParameter(gl.PIXEL_UNPACK_BUFFER_BINDING);
    try {
        gl.bindBuffer(gl.PIXEL_UNPACK_BUFFER, null);
        names.forEach((name, i) => gl.pixelStorei(gl[name], i ? 0 : 1));
        gl.bindTexture(gl.TEXTURE_2D_ARRAY, renderer.properties.get(texture).__webglTexture);
        texture.mipmaps.forEach((mip, level) => gl.texSubImage3D(gl.TEXTURE_2D_ARRAY, level, 0, 0, 0,
            mip.width, mip.height, texture.image.depth, texture.format === THREE.RGBFormat ? gl.RGB : gl.RGBA,
            texture.type === THREE.HalfFloatType ? gl.HALF_FLOAT : gl.UNSIGNED_INT_10F_11F_11F_REV, mip.data));
        gl.texParameteri(gl.TEXTURE_2D_ARRAY, gl.TEXTURE_MAX_LEVEL, texture.mipmaps.length - 1);
        if (gl.getError() !== gl.NO_ERROR) throw new Error('Cooked reflection upload failed.');
        rebuilt.uploaded = true;
    } finally {
        names.forEach((name, i) => gl.pixelStorei(gl[name], values[i]));
        gl.bindBuffer(gl.PIXEL_UNPACK_BUFFER, buffer);
        gl.bindTexture(gl.TEXTURE_2D_ARRAY, previous); gl.activeTexture(active);
    }
}
export function rebuildLamps(light, {sum, glow = null, diffusers = []}) {
    // rgb overrides use the saved representation: linear summed light, as
    // supplied to setLamp, rather than the device's 0..255 sRGB colour.
    const lamps = structuredClone(light.lamps);
    const bulbs = structuredClone(light.glow?.bulbs ?? []);
    function updateDiffusers() {
        for (const row of diffusers) {
            const active = row.lamps.map(id=>lamps.find(l=>l.id===id)).filter(l=>l?.on);
            const rgb = active.length ? active.reduce((v,l)=>v.map((x,c)=>x+l.glow.rgb[c]),[0,0,0]).map(x=>x/active.length) : [0,0,0];
            for(let i=0;i<row.count;i++) for(let c=0;c<3;c++) row.attribute.array[(row.start+i)*3+c]=row.base[i*3+c]+rgb[c]*row.gain;
            row.attribute.needsUpdate=true;
        }
    }
    updateDiffusers();
    function setLamps(list) {
        for (const change of list) {
            const lamp = lamps.find(lamp => lamp.id === change.id || lamp.members.includes(change.id));
            if (!lamp) continue;
            lamp.on = change.on;
            if (change.rgb) lamp.onRgb = [...change.rgb];
            const values = lampValues([], false, lamp.on ? lamp.onRgb : [0,0,0]);
            lamp.rgb = values.rgb; lamp.glow = values.glow;
            for (const bulb of bulbs) if (bulb.layer === lamp.id) {
                // Layer overrides are linear; live bulb updates accept linear
                // RGB too. Keep each bulb's own intensity, never the layer sum.
                bulb.on = change.on;
                if (change.rgb) {
                    // The glow reads values above 1 as 0..255 device colours.
                    const peak = Math.max(1, ...change.rgb);
                    bulb.onRgb = change.rgb.map(value => value / peak);
                }
                bulb.rgb = bulb.on ? [...bulb.onRgb] : bulb.rgb;
                bulb.level = bulb.on ? bulb.onLevel : 0;
                glow?.update(bulb.key, bulb.rgb, bulb.level);
            }
            sum.setLamp(lamp.id, lamp.rgb); glow?.update(lamp.id, lamp.glow.rgb, lamp.glow.level);
        }
        updateDiffusers();
    }
    for (const lamp of lamps) {sum.setLamp(lamp.id, lamp.rgb); glow?.update(lamp.id, lamp.glow.rgb, lamp.glow.level);}
    return {setLamps, lamps, bulbs};
}
