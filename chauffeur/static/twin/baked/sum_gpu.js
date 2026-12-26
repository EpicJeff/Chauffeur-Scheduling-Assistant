import {
    Box2, BufferAttribute, Camera, Color, CustomBlending, DynamicDrawUsage, GLSL3, HalfFloatType,
    InstancedBufferGeometry, InstancedInterleavedBuffer, InterleavedBufferAttribute, LinearFilter,
    LinearMipmapLinearFilter, Mesh, NearestFilter, NoBlending, OneFactor, RawShaderMaterial,
    RGBFormat, Scene, Sphere, UnsignedInt101111Type, Vector2, Vector3, Vector4, WebGLRenderTarget,
} from '../../vendor/three-r187/three.module.js';
import {WebGLArrayRenderTarget} from '../../vendor/three-r187/three.core.js';
import {TILE, isFillKind} from './format.js';
import {stagingHeight, STAGE_TILES_ACROSS as ACROSS, STAGE_WIDTH as SIDE} from './tile_worker.js';

export const BATCH_TILES = ACROSS ** 2;

const vertex = `
    precision highp float;
    precision highp int;
    in vec2 position;
    in vec2 sourceSlot;
    in vec2 destination;
    #ifdef ADD_LIGHT
        in vec3 multiplier;
        in float encodingPower;
        flat out vec3 gain;
        flat out float power;
    #endif
    #ifdef FILL_LIGHT
        in vec3 sideMultiplier;
        in vec3 downMultiplier;
        flat out vec3 sideGain;
        flat out vec3 downGain;
    #endif
    uniform float targetSize;
    uniform float tileSize;
    flat out ivec2 source;
    flat out ivec2 origin;
    void main() {
        source = ivec2(sourceSlot);
        origin = ivec2(destination);
        #ifdef ADD_LIGHT
            gain = multiplier;
            power = encodingPower;
        #endif
        #ifdef FILL_LIGHT
            sideGain = sideMultiplier;
            downGain = downMultiplier;
        #endif
        vec2 uv = (destination + position * tileSize) / targetSize;
        gl_Position = vec4(uv * 2.0 - 1.0, 0.0, 1.0);
    }
`;

const fragment = `
    precision highp float;
    precision highp int;
    #ifdef SEED_LIGHT
        uniform highp sampler2DArray inputTexture;
        uniform int inputLayer;
    #else
        uniform highp sampler2D inputTexture;
    #endif
    uniform bool dither;
    uniform float ditherPhase;
    flat in ivec2 source;
    flat in ivec2 origin;
    #ifdef ADD_LIGHT
        flat in vec3 gain;
        flat in float power;
    #endif
    #ifdef FILL_LIGHT
        flat in vec3 sideGain;
        flat in vec3 downGain;
    #endif
    out vec4 color;

    vec3 quantize(vec3 light, ivec2 pixel) {
        vec3 maximum = vec3(65024.0, 65024.0, 64512.0);
        light = clamp(light, vec3(0.0), maximum);
        float threshold = 0.5;
        if (dither) {
            // Interleave two Bayer digits for thresholds strictly between zero and one.
            ivec2 lo = pixel & 1;
            ivec2 hi = (pixel >> 1) & 1;
            int first = ((lo.x ^ lo.y) << 1) | lo.y;
            int second = ((hi.x ^ hi.y) << 1) | hi.y;
            threshold = (float(4 * first + second) + 0.5) / 16.0;
            threshold = clamp(fract(threshold + ditherPhase), 0.0000152587890625, 0.9999847412109375);
        }
        // Read the exponent directly so values just below powers of two stay in their bin.
        uvec3 bits = floatBitsToUint(max(light, vec3(0.00006103515625)));
        vec3 quantum = uintBitsToFloat(bits & 0xff800000u) * vec3(0.015625, 0.015625, 0.03125);
        return min(floor(light / quantum + threshold) * quantum, maximum);
    }

    void main() {
        ivec2 pixel = ivec2(gl_FragCoord.xy);
        ivec2 at = pixel - origin;
        #ifdef ADD_LIGHT
            vec3 sampleValue = texelFetch(inputTexture, source + at, 0).rgb;
            vec3 light = sampleValue * sampleValue;
            if (power == 5.0) light *= light * sampleValue;
            #ifdef FILL_LIGHT
                if (power == 0.0) {
                    color = vec4(light.r * gain + light.g * sideGain + light.b * downGain, 0.0);
                    return;
                }
            #endif
            color = vec4(light * gain, 0.0);
        #elif defined(SEED_LIGHT)
            color = vec4(texelFetch(inputTexture, ivec3(source + at, inputLayer), 0).rgb, 0.0);
        #else
            #ifdef SMALL_MIP
                at = source + at * 2;
                vec3 light = 0.25 * (texelFetch(inputTexture, at, 0).rgb
                    + texelFetch(inputTexture, at + ivec2(1, 0), 0).rgb
                    + texelFetch(inputTexture, at + ivec2(0, 1), 0).rgb
                    + texelFetch(inputTexture, at + ivec2(1, 1), 0).rgb);
            #else
                vec3 light = texelFetch(inputTexture, source + at, 0).rgb;
            #endif
            color = vec4(quantize(light, pixel), 1.0);
        #endif
    }
`;

function makeArray({page, pages, vertexPages = 0}) {
    const target = new WebGLArrayRenderTarget(page, page, pages + vertexPages, {
        format: RGBFormat, type: UnsignedInt101111Type, internalFormat: 'R11F_G11F_B10F',
        minFilter: LinearMipmapLinearFilter, magFilter: LinearFilter,
        depthBuffer: false, generateMipmaps: false,
    });
    // r187 allocates a level for each entry and caps TEXTURE_MAX_LEVEL.
    // These are render-target descriptors, so Three never uploads pixel data.
    target.texture.mipmaps = [{width: page, height: page}, {width: page / 2, height: page / 2}];
    return target;
}

export function lightSumLimits(renderer, {page, pages, vertexPages = 0}) {
    const gl = renderer.getContext();
    if (gl.isContextLost() || !gl.getExtension('EXT_color_buffer_float')) {
        return {ok: false, reason: 'Float color render targets are unavailable.'};
    }
    if (pages + vertexPages > gl.getParameter(gl.MAX_ARRAY_TEXTURE_LAYERS)) {
        return {ok: false, reason: 'Baked light needs more texture array layers than this GPU supports.'};
    }
    if (Math.max(page, SIDE) > gl.getParameter(gl.MAX_TEXTURE_SIZE)) {
        return {ok: false, reason: 'Baked light textures exceed this GPU’s texture size limit.'};
    }
    return {ok: true, reason: null};
}

function checkArray(renderer, target) {
    const gl = renderer.getContext();
    renderer.setRenderTarget(target, target.depth - 1, 0);
    if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) return false;
    renderer.setRenderTarget(target, 0, 1);
    return gl.checkFramebufferStatus(gl.FRAMEBUFFER) === gl.FRAMEBUFFER_COMPLETE;
}

// queryScissor: false skips gl.getParameter(SCISSOR_BOX) / gl.isEnabled(SCISSOR_TEST).
// Three does not expose the active scissor override rectangle, so callers passing
// queryScissor: false must run only between frames when no scissor override is open.
export function preserveRenderer(renderer, {queryScissor = true} = {}) {
    const viewport = new Vector4(), scissor = new Vector4();
    const activeViewport = new Vector4(), activeScissor = new Vector4();
    const targetViewport = new Vector4(), targetScissor = new Vector4();
    const color = new Color();
    return work => {
        const gl = renderer.getContext();
        const target = renderer.getRenderTarget();
        const layer = renderer.getActiveCubeFace(), level = renderer.getActiveMipmapLevel();
        const autoClear = renderer.autoClear, autoReset = renderer.info.autoReset;
        const localClipping = renderer.localClippingEnabled;
        const shadowEnabled = renderer.shadowMap ? renderer.shadowMap.enabled : false;
        const scissorTest = renderer.getScissorTest();
        // Three uses frame to decide whether to upload changed geometry.
        const {frame: _frame, ...savedInfo} = renderer.info?.render ?? {};
        renderer.getViewport(viewport);
        renderer.getCurrentViewport(activeViewport);
        renderer.getScissor(scissor);
        let activeScissorTest;
        if (queryScissor) {
            activeScissorTest = gl.isEnabled(gl.SCISSOR_TEST);
            activeScissor.fromArray(gl.getParameter(gl.SCISSOR_BOX));
        } else if (target) {
            activeScissorTest = Boolean(target.scissorTest);
            activeScissor.copy(target.scissor);
        } else {
            activeScissorTest = scissorTest;
            const pr = renderer.getPixelRatio?.() ?? 1;
            activeScissor.copy(scissor).multiplyScalar(pr).round();
        }
        renderer.getClearColor(color);
        const alpha = renderer.getClearAlpha();
        try {
            renderer.autoClear = false;
            renderer.info.autoReset = false;
            renderer.localClippingEnabled = false;
            if (renderer.shadowMap) renderer.shadowMap.enabled = false;
            return work();
        } finally {
            renderer.autoClear = autoClear;
            renderer.info.autoReset = autoReset;
            renderer.localClippingEnabled = localClipping;
            if (renderer.shadowMap) renderer.shadowMap.enabled = shadowEnabled;
            if (renderer.info?.render) Object.assign(renderer.info.render, savedInfo);
            renderer.setClearColor(color, alpha);
            if (target) {
                renderer.setViewport(viewport);
                renderer.setScissor(scissor);
                renderer.setScissorTest(scissorTest);
                const targetScissorTest = target.scissorTest;
                targetViewport.copy(target.viewport);
                targetScissor.copy(target.scissor);
                target.viewport.copy(activeViewport);
                target.scissor.copy(activeScissor);
                target.scissorTest = activeScissorTest;
                try { renderer.setRenderTarget(target, layer, level); }
                finally {
                    target.viewport.copy(targetViewport);
                    target.scissor.copy(targetScissor);
                    target.scissorTest = targetScissorTest;
                }
            } else {
                renderer.setRenderTarget(null, layer, level);
                renderer.setViewport(viewport);
                renderer.setScissor(scissor);
                renderer.setScissorTest(scissorTest);
                renderer.state.viewport(activeViewport);
                renderer.state.scissor(activeScissor);
                renderer.state.setScissorTest(activeScissorTest);
            }
        }
    };
}

export function lightSumSupported(renderer, manifest = {page: 1024, pages: 1}) {
    const limits = lightSumLimits(renderer, manifest);
    if (!limits.ok) return limits;
    const target = makeArray({page: manifest.page, pages: 2});
    try {
        const ok = preserveRenderer(renderer)(() => checkArray(renderer, target));
        return {ok, reason: ok ? null : 'The packed float light array is incomplete as a draw target.'};
    } catch (error) {
        return {ok: false, reason: `The packed float light array could not be initialized: ${error.message}`};
    } finally {
        target.dispose();
    }
}

function instances(corner, stride) {
    const data = new InstancedInterleavedBuffer(new Float32Array(stride * BATCH_TILES), stride)
        .setUsage(DynamicDrawUsage);
    const geometry = new InstancedBufferGeometry();
    geometry.boundingSphere = new Sphere(new Vector3(0.5, 0.5, 0), 1);
    geometry.setAttribute('position', corner);
    geometry.setAttribute('sourceSlot', new InterleavedBufferAttribute(data, 2, 0));
    geometry.setAttribute('destination', new InterleavedBufferAttribute(data, 2, 2));
    if (stride >= 8) {
        geometry.setAttribute('multiplier', new InterleavedBufferAttribute(data, 3, 4));
        geometry.setAttribute('encodingPower', new InterleavedBufferAttribute(data, 1, 7));
    }
    if (stride === 14) {
        geometry.setAttribute('sideMultiplier', new InterleavedBufferAttribute(data, 3, 8));
        geometry.setAttribute('downMultiplier', new InterleavedBufferAttribute(data, 3, 11));
    }
    const range = {start: 0, count: 0};
    return {
        geometry, data,
        update(count) {
            geometry.instanceCount = count;
            range.count = count * stride;
            data.updateRanges[0] = range;
            data.needsUpdate = true;
        },
    };
}

function pass(name, geometry, inputTexture, targetSize, tileSize, defines = {}) {
    const additive = Boolean(defines.ADD_LIGHT);
    const material = new RawShaderMaterial({
        name, defines, vertexShader: vertex, fragmentShader: fragment, glslVersion: GLSL3,
        uniforms: {inputTexture: {value: inputTexture}, targetSize: {value: targetSize},
            tileSize: {value: tileSize}, dither: {value: false}, ditherPhase: {value: 0}, inputLayer: {value: 0}},
        depthTest: false, depthWrite: false, toneMapped: false,
        blending: additive ? CustomBlending : NoBlending, blendSrc: OneFactor, blendDst: OneFactor,
    });
    const scene = new Scene();
    const mesh = new Mesh(geometry, material);
    mesh.frustumCulled = false;
    scene.add(mesh);
    return {scene, material};
}

export function createSumGpu(renderer, manifest) {
    const {page, pages, vertexPages = 0} = manifest;
    const output = makeArray(manifest);
    const stage = new WebGLRenderTarget(SIDE, SIDE, {
        depthBuffer: false, minFilter: NearestFilter, magFilter: NearestFilter,
    });
    const target = new WebGLRenderTarget(SIDE, SIDE, {
        depthBuffer: false, type: HalfFloatType, minFilter: NearestFilter, magFilter: NearestFilter,
    });
    // The upload descriptor is CPU-only. copyTextureToTexture calls texSubImage2D
    // with the worker's view and restores Three's pixel-store state.
    const upload = {isDataTexture: true, image: {data: null, width: SIDE, height: TILE}};
    const region = new Box2(new Vector2(), new Vector2(SIDE, TILE));
    const destination = new Vector2();
    const camera = new Camera();
    const corner = new BufferAttribute(new Float32Array([0, 0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 1]), 2);
    const add = instances(corner, 8), finish = instances(corner, 4);
    const addPass = pass('baked-add', add.geometry, stage.texture, SIDE, TILE, {ADD_LIGHT: 1});
    const mixed = manifest.layers?.some(layer => isFillKind(layer.kind) && layer.scale > 0) ? instances(corner, 14) : null;
    const mixedPass = mixed && pass('baked-add-fill', mixed.geometry, stage.texture, SIDE, TILE,
        {ADD_LIGHT: 1, FILL_LIGHT: 1});
    const seedPass = pass('baked-seed', finish.geometry, output.texture, SIDE, TILE, {SEED_LIGHT: 1});
    const copyPass = pass('baked-copy', finish.geometry, target.texture, page, TILE);
    const mipPass = pass('baked-mip', finish.geometry, target.texture, page / 2, TILE / 2, {SMALL_MIP: 1});
    const preserve = preserveRenderer(renderer);

    return {
        texture: output.texture,
        graphicsBytes: {
            surfacePages: page * page * pages * 4,
            vertexPages: page * page * vertexPages * 4,
            mipLevel: (page / 2) ** 2 * (pages + vertexPages) * 4,
            staging: SIDE * SIDE * 4,
            accumulation: SIDE * SIDE * 8,
            instanceBuffers: add.data.array.byteLength + (mixed?.data.array.byteLength ?? 0)
                + finish.data.array.byteLength + corner.array.byteLength,
        },
        compile() {
            return preserve(() => {
                const gl = renderer.getContext();
                if (gl.isContextLost()) throw new Error('The baked light graphics context was lost.');
                if (!checkArray(renderer, output)) throw new Error('The packed float light array is incomplete.');
                renderer.initRenderTarget(stage);
                renderer.setRenderTarget(target);
                if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) {
                    throw new Error('The floating point light accumulator is incomplete.');
                }
                const adding = renderer.compileAsync(addPass.scene, camera);
                const addingFill = mixedPass && renderer.compileAsync(mixedPass.scene, camera);
                const seeding = renderer.compileAsync(seedPass.scene, camera);
                renderer.setRenderTarget(output, 0, 0);
                const copying = renderer.compileAsync(copyPass.scene, camera);
                renderer.setRenderTarget(output, 0, 1);
                const reducing = renderer.compileAsync(mipPass.scene, camera);
                return Promise.all([adding, addingFill, seeding, copying, reducing]);
            });
        },
        preserve,
        clear() {
            renderer.setRenderTarget(target);
            renderer.setClearColor(0, 0);
            renderer.state.buffers.color.setMask(true);
            renderer.clear(true, false, false);
        },
        seed(slots) {
            renderer.setRenderTarget(target);
            const data = finish.data.array;
            for (let start = 0; start < slots.length;) {
                const layer = slots[start].page;
                let end = start;
                while (end < slots.length && slots[end].page === layer) {
                    const {x, y, slotX, slotY} = slots[end];
                    const at = (end++ - start) * 4;
                    data[at] = x;
                    data[at + 1] = y;
                    data[at + 2] = slotX;
                    data[at + 3] = slotY;
                }
                finish.update(end - start);
                seedPass.material.uniforms.inputLayer.value = layer;
                renderer.render(seedPass.scene, camera);
                start = end;
            }
        },
        add(pixels, contributions, slots, offset, count, hasFill = false) {
            upload.image.data = pixels;
            upload.image.height = stagingHeight(contributions.length);
            region.min.y = offset / ACROSS * TILE;
            region.max.y = region.min.y + stagingHeight(count);
            destination.set(0, region.min.y);
            renderer.copyTextureToTexture(upload, stage.texture, region, destination);
            upload.image.data = null;
            // Fill contributions keep their original position within the batch.
            // Lamp-only steps use the original attributes and shader.
            const instances = hasFill ? mixed : add;
            const {array: data, stride} = instances.data;
            for (let i = 0; i < count; i++) {
                const index = offset + i;
                const {slot, multiplier, power = 2} = contributions[index];
                const {slotX, slotY} = slots[slot];
                const x = (index % ACROSS) * TILE, y = Math.floor(index / ACROSS) * TILE;
                const at = i * stride;
                data[at] = x;
                data[at + 1] = y;
                data[at + 2] = slotX;
                data[at + 3] = slotY;
                data[at + 4] = multiplier[0];
                data[at + 5] = multiplier[1];
                data[at + 6] = multiplier[2];
                data[at + 7] = power;
                if (hasFill && multiplier.length === 9) {
                    data[at + 7] = 0;
                    for (let c = 3; c < 9; c++) data[at + c + 5] = multiplier[c];
                }
            }
            instances.update(count);
            renderer.setRenderTarget(target);
            renderer.render((hasFill ? mixedPass : addPass).scene, camera);
        },
        finish(slots, direct, quickPhase = null) {
            renderer.setRenderTarget(target);
            direct?.({renderer, target, slots});
            renderer.autoClear = false;
            const data = finish.data.array;
            for (let start = 0; start < slots.length;) {
                const layer = slots[start].page;
                let end = start + 1;
                while (end < slots.length && slots[end].page === layer) end++;
                for (let level = 0; level < (layer < pages ? 2 : 1); level++) {
                    for (let i = start; i < end; i++) {
                        const {x, y, slotX, slotY} = slots[i];
                        const at = (i - start) * 4;
                        data[at] = slotX;
                        data[at + 1] = slotY;
                        data[at + 2] = x >> level;
                        data[at + 3] = y >> level;
                    }
                    finish.update(end - start);
                    output.viewport.set(0, 0, page >> level, page >> level);
                    const {scene, material} = level === 0 ? copyPass : mipPass;
                    material.uniforms.dither.value = layer < pages || quickPhase !== null;
                    material.uniforms.ditherPhase.value = quickPhase ?? 0;
                    renderer.setRenderTarget(output, layer, level);
                    renderer.render(scene, camera);
                }
                start = end;
            }
        },
        dispose() {
            for (const {material} of [addPass, seedPass, copyPass, mipPass]) material.dispose();
            mixedPass?.material.dispose();
            mixed?.geometry.dispose();
            add.geometry.dispose();
            finish.geometry.dispose();
            stage.dispose();
            target.dispose();
            output.dispose();
        },
    };
}
