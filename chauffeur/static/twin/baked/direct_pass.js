import * as THREE from 'three';
import {BATCH_TILES} from './sum_gpu.js';
import {TILE} from './format.js';
import {STAGE_WIDTH as SIDE} from './tile_worker.js';

const FULLSCREEN_VERTEX = `
precision highp float;
in vec2 position;
void main() {
    gl_Position = vec4(position * 2.0 - 1.0, 0.0, 1.0);
}
`;

const DIRECT_VERTEX = `
precision highp float;
precision highp int;
in vec2 position;
in vec2 sourceSlot;
in vec2 destination;
uniform float targetSize;
uniform float tileSize;
flat out ivec2 source;
flat out ivec2 origin;
void main() {
    source = ivec2(sourceSlot);
    origin = ivec2(destination);
    vec2 uv = (destination + position * tileSize) / targetSize;
    gl_Position = vec4(uv * 2.0 - 1.0, 0.0, 1.0);
}
`;

const DIRECT_FRAGMENT = `
precision highp float;
precision highp int;
uniform highp sampler2DArray cacheTexture;
uniform int inputLayer;
uniform vec3 sunRgb;
flat in ivec2 source;
flat in ivec2 origin;
out vec4 color;
void main() {
    ivec2 at = ivec2(gl_FragCoord.xy) - origin;
    float cached = texelFetch(cacheTexture, ivec3(source + at, inputLayer), 0).r;
    if (cached <= 0.0) {
        color = vec4(0.0);
        return;
    }
    float lit = clamp((cached * 255.0 - 1.0) / 254.0, 0.0, 1.0);
    color = vec4(sunRgb * lit, 0.0);
}
`;

export function makeDirectPass(cacheTexture) {
    const corner = new THREE.BufferAttribute(new Float32Array([0, 0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 1]), 2);
    const data = new THREE.InstancedInterleavedBuffer(new Float32Array(4 * BATCH_TILES), 4).setUsage(THREE.DynamicDrawUsage);
    const geometry = new THREE.InstancedBufferGeometry();
    geometry.boundingSphere = new THREE.Sphere(new THREE.Vector3(0.5, 0.5, 0), 1);
    geometry.setAttribute('position', corner);
    geometry.setAttribute('sourceSlot', new THREE.InterleavedBufferAttribute(data, 2, 0));
    geometry.setAttribute('destination', new THREE.InterleavedBufferAttribute(data, 2, 2));
    const range = {start: 0, count: 0};

    const material = new THREE.RawShaderMaterial({
        name: 'daylight-direct',
        glslVersion: THREE.GLSL3,
        vertexShader: DIRECT_VERTEX,
        fragmentShader: DIRECT_FRAGMENT,
        uniforms: {
            cacheTexture: {value: cacheTexture},
            inputLayer: {value: 0},
            targetSize: {value: SIDE},
            tileSize: {value: TILE},
            sunRgb: {value: new THREE.Vector3()},
        },
        depthTest: false,
        depthWrite: false,
        toneMapped: false,
        blending: THREE.CustomBlending,
        blendSrc: THREE.OneFactor,
        blendDst: THREE.OneFactor,
    });
    const scene = new THREE.Scene();
    const mesh = new THREE.Mesh(geometry, material);
    mesh.frustumCulled = false;
    scene.add(mesh);
    return {
        scene, material, geometry, data,
        byteLength: data.array.byteLength + corner.array.byteLength,
        update(count) {
            geometry.instanceCount = count;
            range.count = count * 4;
            data.updateRanges[0] = range;
            data.needsUpdate = true;
        },
        dispose() {
            geometry.dispose();
            material.dispose();
        },
    };
}

export function makeFullscreenPass(name, fragmentShader, uniforms, defines = {}) {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array([0, 0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 1]), 2));
    geometry.boundingSphere = new THREE.Sphere(new THREE.Vector3(0.5, 0.5, 0), 1);
    const material = new THREE.RawShaderMaterial({
        name,
        glslVersion: THREE.GLSL3,
        defines,
        uniforms,
        vertexShader: FULLSCREEN_VERTEX,
        fragmentShader,
        depthTest: false,
        depthWrite: false,
        toneMapped: false,
        blending: THREE.NoBlending,
    });
    const scene = new THREE.Scene();
    const mesh = new THREE.Mesh(geometry, material);
    mesh.frustumCulled = false;
    scene.add(mesh);
    return {
        scene, material,
        dispose() { geometry.dispose(); material.dispose(); },
    };
}

