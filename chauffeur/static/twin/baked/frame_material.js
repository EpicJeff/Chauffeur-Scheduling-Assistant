import * as THREE from 'three';
import {environmentBindings, ownEnvironmentBindings} from '../sky/stage_haze.js';
import {patchBakedWeather} from '../sky/weather_surface.js';

const weather = /^weather-surface-(solid|lawn|roof)-1$/;
const plainBindings = new Set(['stage-haze-1', 'season-lawn-1']);

export function frameBindings(source) {
    const {bindings} = environmentBindings(source);
    return [...bindings].filter(([name]) => plainBindings.has(name) || weather.test(name));
}

const surfaceVertex = `
#ifndef USE_UV3
attribute vec2 uv3;
#endif
attribute float lmLightPage;
varying vec2 vBakedUv;
flat varying float vBakedPage;
`;

const modelVertex = `
attribute int bakedPoint;
uniform highp sampler2DArray bakedSum;
uniform ivec2 bakedSize;
varying vec3 vBakedLight;
`;

// See pointTexel. Keep all addressing in integers, including on large pages.
const modelRead = `
    int pageSize = bakedSize.x;
    int pageArea = pageSize * pageSize;
    int withinPage = bakedPoint % pageArea;
    ivec3 texel = ivec3(withinPage % pageSize, withinPage / pageSize, bakedSize.y + bakedPoint / pageArea);
    vBakedLight = texelFetch(bakedSum, texel, 0).rgb;
`;

function surfaceRead(detail) {
    return `
    vec2 dx = dFdx(vBakedUv), dy = dFdy(vBakedUv);
    vec3 chart = vec3(vBakedUv, vBakedPage);
    vec3 bakedLight = textureGrad(bakedSum, chart,
        bakedGradient(dx, dy, float(textureSize(bakedSum, 0).x)),
        bakedGradient(dy, dx, float(textureSize(bakedSum, 0).x))).rgb;
    ${detail ? `bakedLight *= textureGrad(bakedDetail, chart,
        bakedGradient(dx, dy, float(textureSize(bakedDetail, 0).x)),
        bakedGradient(dy, dx, float(textureSize(bakedDetail, 0).x))).r;` : ''}
`;
}

const surfaceFragment = `
uniform highp sampler2DArray bakedSum;
varying vec2 vBakedUv;
flat varying float vBakedPage;
vec2 bakedGradient(vec2 d, vec2 other, float size) {
    return d * min(1.0, 2.0 / max(max(length(d), length(other)) * size, 0.00001));
}
`;

export function bakedMaterial(source, {sum, detail = null, manifest, kind, vertexGlow}) {
    if (kind !== 'surface' && kind !== 'model') throw new Error(`Unknown baked material kind ${kind}`);
    const surface = kind === 'surface';
    const hasDetail = surface && !!detail;
    const bindings = frameBindings(source);
    const textureUnits = 1 + Number(hasDetail) + Number(!!source.map) + Number(!!source.alphaMap);
    if (textureUnits > 3) throw new Error('Baked colour exceeds three texture units');
    const material = new THREE.MeshBasicMaterial({
        color: 0xffffff, map: source.map, alphaMap: source.alphaMap,
        alphaTest: source.alphaTest, alphaHash: source.alphaHash,
        vertexColors: true, side: source.side, fog: source.fog,
        transparent: source.transparent, opacity: source.opacity, depthWrite: source.depthWrite,
        depthTest: source.depthTest, depthFunc: THREE.LessEqualDepth,
        clippingPlanes: source.clippingPlanes, clipIntersection: source.clipIntersection,
        toneMapped: source.toneMapped, premultipliedAlpha: source.premultipliedAlpha,
        alphaToCoverage: source.alphaToCoverage, dithering: source.dithering,
        polygonOffset: source.polygonOffset, polygonOffsetFactor: source.polygonOffsetFactor,
        polygonOffsetUnits: source.polygonOffsetUnits, forceSinglePass: source.forceSinglePass,
    });
    material.flatShading = source.flatShading === true;
    material.name = `Baked ${source.name || kind}`;
    material.defaultAttributeValues = {...source.defaultAttributeValues, weatherOpen: [1]};
    material.userData = {bakedFrame: kind, textureUnits, viewingOpaque: source.userData.viewingOpaque};
    const key = `baked-frame-2:${kind}:${hasDetail}:${vertexGlow}:${bindings.map(([name]) => name).join(',')}`;
    material.customProgramCacheKey = () => key;
    const bakedSum = {value: sum.texture};
    const bakedDetail = {value: detail};
    const bakedSize = {value: new THREE.Vector2(manifest.page, manifest.pages)};
    material.onBeforeCompile = shader => {
        for (const [name, {uniforms, patch}] of bindings) {
            Object.assign(shader.uniforms, uniforms);
            if (weather.test(name)) patchBakedWeather(shader, patch);
            else patch?.(shader);
        }
        shader.uniforms.bakedSum = bakedSum;
        if (hasDetail) shader.uniforms.bakedDetail = bakedDetail;
        if (!surface) shader.uniforms.bakedSize = bakedSize;
        const glowVarying = vertexGlow ? 'varying vec3 vBakedGlow;\n' : '';
        const glow = vertexGlow ? ' + vBakedGlow' : '';
        shader.vertexShader = glowVarying + (vertexGlow ? 'attribute vec3 bakedGlow;\n' : '') +
            (surface ? surfaceVertex : modelVertex) + shader.vertexShader
            .replace('#include <begin_vertex>', `#include <begin_vertex>
                ${vertexGlow ? 'vBakedGlow = bakedGlow;' : ''}
                ${surface ? 'vBakedUv = uv3; vBakedPage = lmLightPage;' : modelRead}`);
        shader.fragmentShader = glowVarying +
            (surface ? surfaceFragment : 'varying vec3 vBakedLight;\n') +
            (hasDetail ? 'uniform highp sampler2DArray bakedDetail;\n' : '') + shader.fragmentShader
                .replace('vec3 outgoingLight = reflectedLight.indirectDiffuse;', surface
                    ? `${surfaceRead(hasDetail)}\nvec3 outgoingLight = diffuseColor.rgb * bakedLight${glow};`
                    : `vec3 outgoingLight = diffuseColor.rgb * vBakedLight${glow};`);
    };
    ownEnvironmentBindings(material, bindings);
    return material;
}
