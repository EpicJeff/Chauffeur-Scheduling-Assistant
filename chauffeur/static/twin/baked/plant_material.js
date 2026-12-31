import {patchPlantCardLight, PLANT_CARD_SNOW_GLSL, PLANT_CLUSTER_SNOW_GLSL, PLANT_CARD_SNOW_AVERAGE_GLSL} from '../plant_card_light.js';
export {BAKED_PLANT_PARAMS, evaluateBakedPlantLight} from '../plant_card_light.js';
import * as THREE from 'three';
import {cardSurfacePatch} from '../sky/seasons.js';
import {environmentBindings, ownEnvironmentBindings} from '../sky/stage_haze.js';
import {PLANT_SNOW_WEATHER_GLSL} from '../sky/weather_surface.js';

const cookInputs = new WeakMap();
export const bakedPlantInputs = material => cookInputs.get(material) ?? null;

function patchPlantSnow(shader) {
    // Under a roof no snow falls: the same openness the other surfaces read.
    shader.vertexShader = 'attribute float weatherOpen;\nvarying float vBakedPlantSky;\n' + shader.vertexShader.replace(
        'vBakedPlantWorldPos = (modelMatrix * bpLocal).xyz;', '$&\n  vBakedPlantSky = clamp(weatherOpen, 0.0, 1.0);');
    shader.fragmentShader = 'uniform vec4 weatherSurface;\nvarying float vBakedPlantSky;\n' + PLANT_SNOW_WEATHER_GLSL + PLANT_CARD_SNOW_GLSL + shader.fragmentShader;
    shader.fragmentShader = shader.fragmentShader.replace('  vec3 outgoingLight = diffuseColor.rgb *', `  if (weatherSurface.y > 0.0) {
    float snowAmount = weatherSnow(1.0, weatherSurface.y, weatherEdge(vBakedPlantWorldPos.xz)) * vBakedPlantSky;
    #ifdef USE_PLANT_SURFACE_MAP
${PLANT_CLUSTER_SNOW_GLSL}
    #else
    // Capture slopes before the spatial amount branch (all lanes agree on cover).
    vec2 bpSnowCoords = vec2(vBakedPlantWorldPos.x + vBakedPlantWorldPos.z, vBakedPlantWorldPos.y * 1.7) * 7.0;
    float bpSnowFade = smoothstep(.5, 1.5, max(length(dFdx(bpSnowCoords)), length(dFdy(bpSnowCoords))));
    if (snowAmount > 0.0) {
      vec3 bpSnowLeaf = diffuseColor.rgb;
      diffuseColor.rgb = plantCardSnow(bpSnowLeaf, snowAmount, bpNormal, bpOpen, weatherNoise(bpSnowCoords));
      if (bpSnowFade > 0.0) {
        vec3 bpSnowFar = vec3(0.0);
${PLANT_CARD_SNOW_AVERAGE_GLSL.replaceAll('woodSnowAmount', 'snowAmount').replaceAll('woodSnow', 'bpSnow')}
        diffuseColor.rgb = mix(diffuseColor.rgb, bpSnowFar * .125, bpSnowFade);
      }
    }
    #endif
  }
  vec3 outgoingLight = diffuseColor.rgb *`);
}

export function bakedPlantMaterial(source, lightUniforms) {
    const surfaceMap = source.userData?.plantSurfaceMap || null;
    const textureUnits = 1 + Number(Boolean(surfaceMap));
    if (textureUnits > 2) throw new Error('Baked plant material exceeds two texture units.');

    const env = environmentBindings(source);
    const weatherBinding = [...env.bindings].find(([name]) => name.startsWith('weather-surface-'))?.[1];
    const weatherSurface = {value: weatherBinding?.uniforms.weatherSurface.value || new THREE.Vector4()};
    const keepBindings = [...env.bindings].filter(([name]) => name === 'stage-haze-1');
    const cardBinding = env.bindings.get('plant-card-surface-1') || null;
    const cardAtlas = source.userData?.seasonCardAtlas ?? 0;
    const seasonFoliage = source.userData?.seasonFoliage;
    const cardUniforms = cardBinding
        ? cardBinding.uniforms
        : {
            seasonFoliage: {value: new THREE.Vector3(1, 0, 0)},
            seasonCardAtlas: {value: cardAtlas},
            seasonCardSurface: {
                value: new THREE.Vector2(
                    Number(seasonFoliage === 'card'),
                    Number(Boolean(source.map?.isRenderTargetTexture)),
                ),
            },
        };

    const material = new THREE.MeshBasicMaterial({
        color: source.color ? source.color.clone() : new THREE.Color(0xffffff),
        map: source.map,
        alphaTest: source.alphaTest,
        alphaHash: source.alphaHash,
        side: source.side,
        fog: source.fog,
        transparent: source.transparent,
        opacity: source.opacity,
        depthWrite: source.depthWrite,
        depthTest: source.depthTest,
        clippingPlanes: source.clippingPlanes,
        clipIntersection: source.clipIntersection,
        toneMapped: source.toneMapped,
        premultipliedAlpha: source.premultipliedAlpha,
        alphaToCoverage: source.alphaToCoverage,
        dithering: source.dithering,
        polygonOffset: source.polygonOffset,
        polygonOffsetFactor: source.polygonOffsetFactor,
        polygonOffsetUnits: source.polygonOffsetUnits,
        forceSinglePass: source.forceSinglePass,
    });
    material.visible = source.visible;
    material.name = `Baked ${source.name || 'plant card'}`;
    material.defines = {...source.defines};
    if (surfaceMap) material.defines.USE_PLANT_SURFACE_MAP = 1;
    material.defaultAttributeValues = {...source.defaultAttributeValues, plantSunShade: [1, 1, 1], weatherOpen: [1]};
    material.userData = {
        bakedPlant: true,
        bakedPlantUniforms: {...cardUniforms, weatherSurface},
        textureUnits,
        viewingOpaque: source.userData?.viewingOpaque,
        seasonCardAtlas: cardAtlas,
        seasonFoliage,
        plantCrownCenterFrac: source.userData?.plantCrownCenterFrac,
    };
    if (surfaceMap) Object.defineProperty(material.userData, 'plantSurfaceMap', {value: surfaceMap, configurable: true});
    if (source.userData?.plantCaster) {
        Object.defineProperty(material.userData, 'plantCaster', {value: source.userData.plantCaster, configurable: true});
    }

    const surfaceUniform = {value: surfaceMap};
    const key = `baked-plant-2:${Boolean(surfaceMap)}:${Boolean(material.defines.PLANT_CARD_INSTANCING)}:${cardAtlas}:${keepBindings.map(([n]) => n).join(',')}`;
    material.customProgramCacheKey = () => key;

    material.onBeforeCompile = shader => {
        for (const [, {uniforms, patch}] of keepBindings) {
            Object.assign(shader.uniforms, uniforms);
            patch?.(shader);
        }
        Object.assign(shader.uniforms, cardUniforms, lightUniforms);
        if (surfaceMap) shader.uniforms.plantSurfaceMap = surfaceUniform;
        cardSurfacePatch(shader);

        patchPlantCardLight(shader);
        shader.uniforms.weatherSurface = weatherSurface;
        patchPlantSnow(shader);
    };

    const owned = [...keepBindings];
    if (cardBinding) owned.push(['plant-card-surface-1', cardBinding]);
    ownEnvironmentBindings(material, owned);
    cookInputs.set(material, {source});
    return material;
}

