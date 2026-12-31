// Inputs, never shader text. Shared by the PC writer and the standalone reader.
import * as THREE from 'three';
import {bakedMaterial, bakedMaterialInputs} from '../baked/frame_material.js';
import {bakedPlantMaterial, bakedPlantInputs} from '../baked/plant_material.js';
import {environmentBindings, ownEnvironmentBindings, bindEnvironmentMaterial, ensureStageHazeChunks} from '../sky/stage_haze.js';
import {lawnPatch, cardSurfacePatch} from '../sky/seasons.js';
import {patchLit, ensureWeatherSurfaceChunks} from '../sky/weather_surface.js';
import {waterLookUniforms} from '../effects/water_surface.js';

const vectorTypes = ['Vector2', 'Vector3', 'Vector4', 'Color', 'Matrix3', 'Matrix4', 'Plane'];
const arrayTypes = ['Float32Array', 'Float64Array', 'Uint32Array', 'Int32Array', 'Uint16Array', 'Int16Array', 'Uint8Array', 'Uint8ClampedArray', 'Int8Array'];
const mapSlots = ['map', 'alphaMap', 'normalMap', 'roughnessMap', 'metalnessMap', 'aoMap', 'lightMap', 'envMap', 'specularMap'];
const materialFields = ['color', 'opacity', 'transparent', 'visible', 'side', 'shadowSide', 'vertexColors', 'fog',
    'alphaTest', 'alphaHash', 'alphaToCoverage', 'premultipliedAlpha', 'depthWrite', 'depthTest', 'depthFunc', 'colorWrite',
    'clipIntersection', 'clipShadows', 'clippingPlanes', 'toneMapped', 'dithering', 'polygonOffset', 'polygonOffsetFactor',
    'polygonOffsetUnits', 'forceSinglePass', 'flatShading', 'blending', 'blendSrc', 'blendDst', 'blendEquation',
    'blendSrcAlpha', 'blendDstAlpha', 'blendEquationAlpha', 'blendColor', 'blendAlpha', 'stencilWrite', 'stencilWriteMask',
    'stencilFunc', 'stencilRef', 'stencilFuncMask', 'stencilFail', 'stencilZFail', 'stencilZPass', 'wireframe',
    'wireframeLinewidth', 'roughness', 'metalness', 'normalScale', 'normalMapType', 'lightMapIntensity', 'aoMapIntensity',
    'reflectivity', 'refractionRatio', 'combine', 'precision'];
const dataFields = ['viewingOpaque', 'paneBaseOpacity', 'baseOpacity', 'seasonLawn', 'grassField', 'seasonFoliage',
    'seasonCardAtlas', 'plantCrownCenterFrac', 'plantSurfaceMap'];
const textureFields = ['mapping', 'wrapS', 'wrapT', 'wrapR', 'magFilter', 'minFilter', 'anisotropy', 'colorSpace', 'flipY',
    'premultiplyAlpha', 'channel', 'generateMipmaps', 'format', 'internalFormat', 'type', 'unpackAlignment',
    'matrixAutoUpdate', 'matrix', 'offset', 'repeat', 'rotation', 'center'];
const canonical = value => JSON.stringify(value, (_, v) => v && typeof v === 'object' && !Array.isArray(v)
    ? Object.fromEntries(Object.keys(v).sort().map(key => [key, v[key]])) : v);

export async function encodeUniform(value, saveTexture, name) {
    if (value === null || ['number', 'boolean', 'string'].includes(typeof value)) {
        if (typeof value === 'number' && !Number.isFinite(value)) throw new Error(`Non-finite uniform ${name}`);
        return value;
    }
    if (value?.isTexture) return {type: 'Texture', value: await saveTexture(value)};
    const numeric = (type, values) => {
        if (!values.every(Number.isFinite)) throw new Error(`Non-finite uniform ${name}`);
        return {type, value: values};
    };
    if (value?.isPlane) return numeric('Plane', [...value.normal.toArray(), value.constant]);
    for (const type of vectorTypes) if (value?.[`is${type}`]) return numeric(type, value.toArray());
    if (ArrayBuffer.isView(value) && arrayTypes.includes(value.constructor.name)) return numeric(value.constructor.name, [...value]);
    if (Array.isArray(value)) return Promise.all(value.map((v, i) => encodeUniform(v, saveTexture, `${name}[${i}]`)));
    throw new Error(`Unknown uniform type: ${name} (${value?.constructor?.name ?? typeof value})`);
}

export function decodeUniform(value, textures) {
    if (Array.isArray(value)) return value.map(v => decodeUniform(v, textures));
    if (!value || typeof value !== 'object') return value;
    if (value.type === 'Texture') {
        if (!textures[value.value]) throw new Error(`Missing cooked texture ${value.value}`);
        return textures[value.value];
    }
    if (value.type === 'Plane') return new THREE.Plane(new THREE.Vector3().fromArray(value.value), value.value[3]);
    if (vectorTypes.includes(value.type)) return new THREE[value.type]().fromArray(value.value);
    if (arrayTypes.includes(value.type)) return new globalThis[value.type](value.value);
    throw new Error(`Unknown saved uniform type ${value.type}`);
}

const decodeRecord = (record, textures) => Object.fromEntries(Object.entries(record).map(([k, v]) => [k, decodeUniform(v, textures)]));
const uniformRecord = values => Object.fromEntries(Object.entries(values).map(([k, v]) => [k, {value: v}]));

function bindingPatch(name, flags) {
    if (name === 'stage-haze-1') return null;
    if (name === 'season-lawn-1') return lawnPatch(Boolean(flags.grassUniforms));
    if (name === 'plant-card-surface-1') return cardSurfacePatch;
    const mode = /^weather-surface-(solid|lawn|roof)-1$/.exec(name)?.[1];
    if (mode) return patchLit(mode, flags.grassField ? 'field' : Boolean(flags.grassUniforms));
    throw new Error(`Unknown cooked binding ${name}`);
}

// A cut plane parked far above the house cuts nothing, but would still make the
// graphics card compile a second shader for the same surface.
const parked = planes => planes?.length > 0 && planes.every(p => p.normal.x === 0 && p.normal.z === 0 && p.normal.y === -1 && p.constant > 1e5);
const drawState = material => { const out = Object.fromEntries(materialFields.filter(key => material[key] !== undefined).map(key => [key, material[key]]));
    if (parked(out.clippingPlanes)) out.clippingPlanes = null; return out; };

export function createMaterialWriter({scene, packer, readTexture, pause = async () => {}}) {
    const textures = [], images = new WeakMap(), sourceIds = new WeakMap(), materialKeys = new Map(), textureKeys = new Map(), bindingKeys = new Map();
    let nextSourceId = 0;
    const record = async (values, prefix, uniforms = false) => {
        const out = {};
        for (const [key, value] of Object.entries(values)) {
            if (value === undefined && uniforms) throw new Error(`Unknown uniform type: ${prefix}.${key} (undefined)`);
            if (value !== undefined) out[key] = await encodeUniform(value, saveTexture, `${prefix}.${key}`);
        }
        return out;
    };
    const picked = (object, fields) => Object.fromEntries(fields.filter(key => object[key] !== undefined).map(key => [key, object[key]]));
    async function saveTexture(texture) {
        await pause();
        if (texture.mipmaps?.length || texture.isCubeTexture || texture.isCompressedTexture) throw new Error('Cooked texture needs an explicit lossless mip/cube reader.');
        const image = texture.source?.data ?? texture.image;
        if (!image || typeof image !== 'object') throw new Error(`Texture ${texture.name || texture.uuid} has no readable image`);
        let pending = images.get(image);
        if (!pending) {
            if (!readTexture) throw new Error('A cook needs readTexture(texture).');
            pending = (async () => {
                const read = await readTexture(texture);
                const data = read.data instanceof Uint8ClampedArray ? new Uint8Array(read.data.buffer, read.data.byteOffset, read.data.byteLength) : read.data;
                const source = data ? packer.array(data) : {file: packer.file(read.bytes), mime: read.mime};
                return {source, width: read.width ?? image.width, height: read.height ?? image.height, depth: read.depth ?? image.depth ?? 1};
            })();
            images.set(image, pending);
        }
        const read = await pending;
        // Read the existing matrix without calling updateMatrix() on the live texture.
        const params = await record(picked(texture, textureFields), 'texture');
        params.kind = texture.isDataArrayTexture ? 'array' : texture.isData3DTexture ? '3d' : texture.isDataTexture ? 'data' : 'image';
        const saved = {...read, params};
        if (!sourceIds.has(read.source)) sourceIds.set(read.source, nextSourceId++);
        // Accessor.file changes when the packer seals a chunk. It is not a
        // stable cache key while a writer is still collecting the scene.
        const sourceKey = read.source.mime ? read.source : sourceIds.get(read.source);
        const key = canonical({...saved, source: sourceKey});
        if (textureKeys.has(key)) return textureKeys.get(key);
        const index = scene.textures.length;
        scene.textures.push(saved); textures.push(texture); textureKeys.set(key, index);
        return index;
    }
    async function binding(name, uniforms) {
        const saved = await record(Object.fromEntries(Object.entries(uniforms).map(([k, u]) => [k, u.value])), name, true);
        const key = name + canonical(saved);
        if (bindingKeys.has(key)) return bindingKeys.get(key);
        const id = `${name}#${Object.keys(scene.bindings).length}`;
        scene.bindings[id] = saved; bindingKeys.set(key, id);
        return id;
    }
    async function save(material, {pass} = {}) {
        const baked = bakedMaterialInputs(material), plant = bakedPlantInputs(material);
        const source = baked?.source ?? plant?.source ?? material;
        const type = baked ? 'baked' : plant ? 'plant' : pass === 'depth' ? 'depth' : 'low';
        const maps = {};
        // Save the inputs this builder actually reads. A source's unused High
        // environment/occlusion maps are not samplers in the Baked program.
        const slots = plant ? ['map'] : !baked ? mapSlots : !baked.rich ? ['map', 'alphaMap']
            : baked.rich === 'water' ? [] : baked.rich === 'glass' ? (material.userData.cookedGlass ? ['map', 'normalMap', 'alphaMap'] : ['map', 'normalMap'])
            : baked.rich === 'mirror' ? ['map', 'alphaMap', 'normalMap'] : mapSlots.slice(0, 5);
        for (const key of slots) {
            const texture = baked?.ormMap && ['roughnessMap', 'metalnessMap'].includes(key) ? baked.ormMap : source[key];
            if (texture) maps[key] = await saveTexture(texture);
        }
        if (baked?.detail) {
            const shader = {...THREE.ShaderLib.basic, uniforms: {}};
            material.onBeforeCompile(shader);
            if (!shader.uniforms.bakedDetail?.value) throw new Error('Baked detail has no texture.');
            maps.bakedDetail = await saveTexture(shader.uniforms.bakedDetail.value);
        }
        const flags = picked(source.userData ?? {}, dataFields);
        // Only the presence matters to the owner's patch factory.
        if (source.userData?.grassUniforms) flags.grassUniforms = true;
        if (source.userData?.grassField) flags.grassField = true;
        const options = {source: await record(drawState(source), 'source'),
            data: await record(flags, 'source.userData'), defines: source.defines === undefined ? null : {...source.defines},
            defaults: source.defaultAttributeValues === undefined ? null : await record(source.defaultAttributeValues, 'defaultAttributeValues')};
        if (baked) Object.assign(options, {kind: material.userData.cookedGlass ? 'glass' : baked.kind, rich: baked.rich, vertexGlow: baked.vertexGlow,
            detail: baked.detail, tableCapacity: baked.tableCapacity});
        if (source.userData?.waterSurface) options.water = await record(Object.fromEntries(
            Object.entries(waterLookUniforms(source.userData.waterSurface)).map(([key, u]) => [key, u.value])), 'waterSurface', true);
        const bindings = [];
        for (const [name, {uniforms}] of environmentBindings(material).bindings) {
            bindingPatch(name, flags); // Fail closed for a new patch; never save shader text.
            bindings.push(await binding(name, uniforms));
        }
        if (plant) {
            const shader = {...THREE.ShaderLib.basic, uniforms: {}};
            material.onBeforeCompile(shader);
            // Include fallback card uniforms and the current weather, even if the
            // source was made before seasons/weather bound it.
            const card = Object.fromEntries(['seasonFoliage', 'seasonCardAtlas', 'seasonCardSurface'].map(k => [k, shader.uniforms[k]]));
            const cardId = await binding('plant-card-surface-1', card);
            const old = bindings.findIndex(name => name.startsWith('plant-card-surface-1#'));
            if (old >= 0) bindings.splice(old, 1, cardId); else bindings.push(cardId);
            options.plantWeather = await record({weatherSurface: shader.uniforms.weatherSurface.value}, 'plantWeather', true);
            options.plantLight = await record(Object.fromEntries(Object.entries(shader.uniforms)
                .filter(([k]) => k.startsWith('bakedPlant')).map(([k, u]) => [k, u.value])), 'plantLight', true);
        }
        const saved = {type, params: await record(drawState(material), 'material'), maps, options, bindings};
        const key = canonical(saved);
        if (materialKeys.has(key)) return materialKeys.get(key);
        const index = scene.materials.length;
        scene.materials.push(saved); materialKeys.set(key, index);
        return index;
    }
    return {save, saveTexture, textures};
}

export function rebuildMaterial(saved, {textures = [], bindings = {}, sum, detail, manifest, reflections, placeGroup} = {}) {
    const options = saved.options, source = new THREE.MeshBasicMaterial();
    Object.assign(source, decodeRecord(options.source, textures));
    for (const [key, index] of Object.entries(saved.maps)) source[key] = decodeUniform({type: 'Texture', value: index}, textures);
    source.userData = decodeRecord(options.data, textures);
    if (options.defines !== null) source.defines = {...options.defines};
    if (options.defaults !== null) source.defaultAttributeValues = decodeRecord(options.defaults, textures);
    if (options.water) source.userData.waterSurface = uniformRecord(decodeRecord(options.water, textures));
    const owned = [];
    for (const name of saved.bindings) {
        if (!Object.hasOwn(bindings, name)) throw new Error(`Cooked material needs missing binding ${name}`);
        const base = name.split('#')[0];
        if (base === 'stage-haze-1') ensureStageHazeChunks();
        if (base.startsWith('weather-surface-')) ensureWeatherSurfaceChunks();
        owned.push([base, {uniforms: uniformRecord(decodeRecord(bindings[name], textures)), patch: bindingPatch(base, source.userData)}]);
    }
    if (options.plantWeather) owned.push(['weather-surface-solid-1', {uniforms: uniformRecord(decodeRecord(options.plantWeather, textures)), patch: null}]);
    if (['baked', 'plant'].includes(saved.type)) ownEnvironmentBindings(source, owned);
    else for (const [name, {uniforms, patch}] of owned) bindEnvironmentMaterial(source, name, uniforms, patch);
    let material;
    if (options.detail && !textures[saved.maps.bakedDetail] && !detail) throw new Error('Cooked material needs its baked detail texture.');
    if (saved.type === 'baked') material = bakedMaterial(source, {sum, detail: options.detail ? (textures[saved.maps.bakedDetail] ?? detail) : null, manifest,
        kind: options.kind === 'glass' ? 'model' : options.kind, rich: options.rich, vertexGlow: options.vertexGlow, tableCapacity: options.tableCapacity, reflections, placeGroup});
    else if (saved.type === 'plant') material = bakedPlantMaterial(source, uniformRecord(decodeRecord(options.plantLight, textures)));
    else material = source;
    if (saved.type === 'baked' && options.kind === 'glass') material.alphaMap = source.alphaMap;
    Object.assign(material, decodeRecord(saved.params, textures));
    return material;
}

// decodeImage may be injected by a viewer/test. Typed pixel data needs no DOM.
async function browserImage(bytes, mime) {
    // Texture.flipY/premultiplyAlpha apply to Image elements. Three ignores both
    // for ImageBitmap, so decoding all files to bitmaps would turn maps upside down.
    const url = URL.createObjectURL(new Blob([bytes], {type: mime}));
    try { const image = new Image(); image.src = url; await image.decode(); return image; }
    finally { URL.revokeObjectURL(url); }
}
export async function rebuildTextures(scene, files, {readArray, decodeImage = browserImage, pause = async () => {}} = {}) {
    const images = new Map(), textures = [];
    try {
        for (const saved of scene.textures) {
            await pause();
            const key = JSON.stringify(saved.source);
            if (!images.has(key)) images.set(key, saved.source.mime
                ? await decodeImage(files.get(saved.source.file), saved.source.mime) : readArray(saved.source, files));
            const data = images.get(key), {width, height, depth} = saved;
            const texture = saved.source.mime ? new THREE.Texture(data)
                : saved.params.kind === 'array' ? new THREE.DataArrayTexture(data, width, height, depth)
                : saved.params.kind === '3d' ? new THREE.Data3DTexture(data, width, height, depth)
                : new THREE.DataTexture(data, width, height);
            const {kind, ...params} = saved.params;
            Object.assign(texture, decodeRecord(params, textures)); texture.needsUpdate = true; textures.push(texture);
        }
        return textures;
    } catch (error) {textures.forEach(texture => texture.dispose()); throw error;}
}
