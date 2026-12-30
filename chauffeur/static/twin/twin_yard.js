let warnedPlantCardSurface = false;
import { plantGeneration, plantGenerationKey, branchInstance } from './plant_generations.js';
import { instanceHandPlants } from './hand_plant_scene.js';
import { plantCardPlane } from './plant_card_geometry.js';
import { createPlantCosts } from './plant_cost.js';
import { grassSpecies, coverageBlades, clumpTriangles } from './yard_grass_species.js';
import { lawnWidthMm, widthGain } from './grass_field.js';
import { applyObject, objectShown, objectMaterialKey, sitePieces, lampRecord, placementFrame, sourceMaterialOf, expandKeepMaterials } from './objects.js';
import { cloneMaterial } from './material_clone.js';
import { LampRecords, bindLampRecords, lampRecordsOf } from './lamp_records.js';
import * as THREE from 'three';
import { reflectionMaterial } from './reflection_probes.js';
import { createSkyCover, writeWeatherOpen, weatherOpenSteps } from './sky/sky_cover.js';
import { plantSeason, seasonHash } from './sky/seasons.js';
import { PLANT_ALPHA_GLSL } from './sky/plant_alpha.js';
import { cleanOptions, plantSpecies, plantLookKey, plantSpeciesMap, plantSpeciesRevisions } from './plant_species.js';
import { plantMixMap, plantMixRevisions } from './plant_mixes.js';
import { bedPlantRecords, bedPlantObstacles, bedPlantRefId } from './bed_plants.js';
import { viewerLooks, lookKeyInput } from './look_set.js';
import { buildBedPlantScene, bedPlantBase, cloneBedAsset } from './bed_plant_scene.js';
import { bedModelScale } from './model_sizing.js';
import * as EZTree from '@dgreenheck/ez-tree';
const { Tree } = EZTree;

// EZ-Tree's loadPreset() copies the preset and generates the whole tree; the saved seed then
// needs a second generate(), so every plant was built twice and the first thrown away (about
// half of all yard build time, found 2026-11-13). Copy the preset's options, set the seed,
// generate once. Without a preset table (a stand-in Tree) it falls back to loadPreset.
export function presetTree(preset, seed, options, season) {
  const tree = new Tree(), presetOptions = EZTree.TreePreset?.[preset];
  if (presetOptions && tree.options?.copy) tree.options.copy(structuredClone(presetOptions));
  else tree.loadPreset(preset);
  if (options) {
    const barkTint = tree.options.bark.tint;
    tree.options.bark.tint = tree.options.leaves.tint = 0xffffff;
    tree.options.copy(cleanOptions(options));
    if (tree.options.bark.textured === false && options.bark?.tint === undefined) tree.options.bark.tint = barkTint;
  }
  tree.options.seed = seed;
  // EZ-Tree builds the trunk and branches into one mesh. Record each branch's
  // attachment weight while generating, so the trunk is EXACTLY still and a
  // branch starts still at its attachment (bark UVs repeat and cannot encode it).
  const generateBranch=tree.generateBranch, weights=[];
  const generateLeaf=tree.generateLeaf, leaves=[];
  let leafIndex=0;const leafPositions=[],leafSizes=[];
  if(generateLeaf)tree.generateLeaf=function(...args){
    const start=this.leaves.verts.length;
    generateLeaf.apply(this,args);
    // Each generateLeaf call emits one leaf (one or two crossed cards). Keep
    // its actual first card centre and edge lengths, without consuming RNG.
    const v=this.leaves.verts,at=new THREE.Vector3();
    for(let i=start;i<start+12;i+=3)at.add(new THREE.Vector3(v[i],v[i+1],v[i+2]));
    at.multiplyScalar(.25);leafPositions.push(...at.toArray());
    leafSizes.push(Math.hypot(v[start+6]-v[start+3],v[start+7]-v[start+4],v[start+8]-v[start+5]),
      Math.hypot(v[start]-v[start+3],v[start+1]-v[start+4],v[start+2]-v[start+5]));
    // Both crossed planes of one leaf share one threshold. This hash never
    // consumes EZ-Tree's RNG, so the generated geometry stays identical.
    const threshold=seasonHash(seed+':leaf:'+leafIndex++),hue=seasonHash('hue:'+seed);
    for(let i=start;i<this.leaves.verts.length;i+=3)leaves.push(threshold,hue);
  };
  if(generateBranch)tree.generateBranch=function(branch){
    const start=this.branches.verts.length;
    generateBranch.call(this,branch);
    for(let i=start;i<this.branches.verts.length;i+=3){
      const p=this.branches.verts;
      weights.push(branch.level===0?0:Math.min(1,Math.hypot(p[i]-branch.origin.x,p[i+1]-branch.origin.y,p[i+2]-branch.origin.z)/Math.max(branch.length,.001)));
    }
  };
  tree.generate();
  if(generateLeaf){
    tree.generateLeaf=generateLeaf;
    tree.leavesMesh.geometry.setAttribute('seasonLeaf',new THREE.Float32BufferAttribute(leaves,2));
  }
  Object.assign(tree.userData,{seasonKind:plantSeason(preset,undefined,season),seasonPreset:preset});
  const leafBounds=tree.leavesMesh?.geometry.attributes.position?new THREE.Box3().setFromBufferAttribute(tree.leavesMesh.geometry.attributes.position):new THREE.Box3();
  const canopy=leafBounds.getSize(new THREE.Vector3());
  tree.seasonLeaves={positions:new Float32Array(leafPositions),sizes:new Float32Array(leafSizes),
    count:leafIndex,canopyArea:canopy.x*canopy.z,texture:tree.leavesMesh?.material.map};
  if(generateBranch){
    tree.generateBranch=generateBranch;
    tree.branchesMesh.geometry.setAttribute('plantBranch',new THREE.Float32BufferAttribute(weights,1));
  }
  return tree;
}
import { FT, addMesh, boxGeometry, boxRect, polygon, mergeStatic, allPorches } from './twin_generator.js';
import { applyPartMaterials, modelMaterialKit, modelMaterialInputs, kitMaterial, materialSlot, materialKey, loadModel, disposeObject, cacheModelMaterials, manifest, modelAssetKey, offsetSurfaceUvs, offsetSurfaceUvParts, copyMaterialParams } from './twin_library.js';
import { hostedGlowParts, hostedGlowPartsByHost } from './own_glow.js';
import { resolveSurfaceMaterial } from './surface_material.js';
import { materialKitWithRefs, yardMaterialRefs } from './material_slot.js';
import { waterDrives, createWaterDrive, driveGains } from './effects/water_drive.js';
import { setWaterDriveGains } from './effects/water_surface.js';
import { withoutSurfaceMaterials } from './bake/geometry_key.js';
import { bakeAuthoredMaterial, captureBakeMaterials, registerBakeSource, BAKE_SOURCE_TIER } from './bake/source.js';
import { groundAt, poolDatum, POOL_SEAT, buildingBase, buildingFootprint, furnitureGround, insideRing } from './twin_ground.js';
import { yardRect } from './yard_bounds.js';
import { span as editSpan } from './edit_timing.js';
import { terrainGeometry, terrainSlabGeometry, drapeGeometry, tintGrade } from './twin_terrain_mesh.js';
import { pathBoundaries, pathSurfacePolygons } from './path_shapes.js';
import { BED_SLAB_TOP_FT, EDGE_SLAB_TOP_FT, EDGE_STRIP_WIDTH_FT, HARDSCAPE_SLAB_TOP_FT, PATH_CURB_TOP_FT, PATH_CURB_WIDTH_FT, PAVER_JOINT_TOP_FT } from './yard_surface_constants.js';
import { yardPavingHoles } from './yard_surface.js';
import { paverSettings } from './paver_layout.js';
import { yardPaverLayout } from './paver_path.js';
import { paverGeometry } from './paver_geometry.js';
import { firePitRings, firePitOptions, roundPit, buildFirePit, fireFlameMaterial } from './fire_pits.js';
import { fireplaceRoles } from './fireplace_body.js';
import { buildYardFireplaces } from './yard_fireplaces.js';
import { porchFoundationRole } from './twin_porch_foundation.js';
import { retainingWallGeometry, retainingWallRole } from './twin_retaining_wall.js';
import { buildFence } from './fence_geometry.js';
import { pieceFrame, pieceVector, sitePieceRecord } from './piece_frames.js';
import { hostPoint } from './twin_hosts.js';
import { hostedLampTransform } from './model_anchors.js';
import { reseatPiecePoint, faceSeat, pieceRenderMeshIndex, pieceHostKey, clearYardSeats, cacheYardSeat, yardSeat } from './piece_host_reseat.js';
import { clearPieceHostChecks, setPieceHostCheck } from './piece_host_checks.js';
import { buildPadEdge, stairTopLift } from './pad_edge_geometry.js';
import { buildPoolFeatures, cutSurface, offsetOutline, outlineNormal, waterlineMaterial, WATERLINE_BELOW } from './pool_features.js';
import { waterBodies, rippleSources, updateRipples, updateChop } from './effects/water_ripples.js';
import { surfaceMaterial, updateWaterLook } from './effects/water_surface.js';
import { underwaterMaterial } from './effects/underwater.js';
import { createWaterSimulation } from './effects/water_sim.js';
import { buildGrassAsync, grassCovers, grassLawn, installGroundLawnMaterial } from './yard_grass.js';
import { rasterLawn } from './grass_lawn_texture.js';
import { resolvedLook } from './yard_look.js';
import { TIERS } from './twin_tiers.js';
import { bakeStage, defaultStage } from './stage_settings.js';
import { clipHalf } from './pool_features.js';

function random(seed) {
  let n = seed | 0;
  return () => { n = n + 0x6d2b79f5 | 0; let t = Math.imul(n ^ n >>> 15, n | 1); t ^= t + Math.imul(t ^ t >>> 7, t | 61); return ((t ^ t >>> 14) >>> 0) / 4294967296; };
}

export function standardTree(tree, cache = null, seasonKind = tree.userData.seasonKind, lookKey = null) {
  const converted = new Map();
  tree.traverse(o => {
    if (!o.isMesh) return;
    const convert = m => {
      const key = 'tree:' + JSON.stringify([m.name, m.map?.uuid, m.normalMap?.uuid, m.alphaMap?.uuid, m.alphaTest, m.side, m.color?.getHex(), seasonKind, ...(lookKey ? [lookKey] : [])]);
      if (!converted.has(m)) converted.set(m, cache?.get(key) || new THREE.MeshStandardMaterial({
        name: m.name, color: lookKey ? m.color : m.map ? '#ffffff' : m.color, map: m.map, normalMap: m.normalMap,
        alphaMap: m.alphaMap, alphaTest: m.alphaTest > 0 ? Math.max(0.5, m.alphaTest) : 0,
        side: m.side, roughness: 0.9, ...(lookKey ? { flatShading: m.flatShading } : {}),
      }));
      if (cache) cache.set(key, converted.get(m));
      if (lookKey) converted.get(m).userData.plantSpeciesLook = lookKey;
      if(['leaves','branches'].includes(m.name))converted.get(m).userData.plantWind=m.name;
      if(m.name==='leaves'&&seasonKind==='deciduous')converted.get(m).userData.seasonFoliage=true;
      return converted.get(m);
    };
    o.material = Array.isArray(o.material) ? o.material.map(convert) : convert(o.material);
    o.castShadow = o.receiveShadow = true;
  });
  converted.forEach((_, original) => original.dispose());
}

async function imagesReady(tree) {
  const textures = new Set();
  tree.traverse(o => {
    for (const m of o.material ? [].concat(o.material) : []) for (const property of ['map', 'normalMap', 'alphaMap']) {
      if (m[property]) textures.add(m[property]);
    }
  });
  await Promise.all([...textures].map(texture => new Promise(resolve => {
    // TextureLoader does not assign texture.image until its ImageLoader has
    // finished. Waiting only for existing images can bake a blank first tree.
    const deadline = performance.now() + 5000;
    const check = () => {
      const img = texture.image;
      if (img) Promise.resolve(img.decode ? img.decode() : undefined).catch(() => {}).then(resolve);
      else if (performance.now() >= deadline) resolve();
      else setTimeout(check, 16);
    };
    check();
  })));
}

function readEffectiveScissor(renderer) {
  const gl = typeof renderer.getContext === 'function' ? renderer.getContext() : null;
  let currentScissor = null;
  let currentScissorTest;
  if (gl && !gl.isContextLost?.()) {
    if (typeof gl.getParameter === 'function' && gl.SCISSOR_BOX !== undefined) {
      const box = gl.getParameter(gl.SCISSOR_BOX);
      if (box && box.length >= 4) currentScissor = new THREE.Vector4(box[0], box[1], box[2], box[3]);
    }
    if (typeof gl.isEnabled === 'function' && gl.SCISSOR_TEST !== undefined) {
      currentScissorTest = !!gl.isEnabled(gl.SCISSOR_TEST);
    }
  }
  if (!currentScissor && typeof renderer.getCurrentScissor === 'function') {
    currentScissor = renderer.getCurrentScissor(new THREE.Vector4());
  }
  if (currentScissorTest === undefined && typeof renderer.getCurrentScissorTest === 'function') {
    currentScissorTest = !!renderer.getCurrentScissorTest();
  }
  return { currentScissor, currentScissorTest };
}
function saveBakeState(renderer) {
  const clearColor = new THREE.Color();
  renderer.getClearColor(clearColor);
  const target = renderer.getRenderTarget();
  const effective = target ? readEffectiveScissor(renderer) : { currentScissor: null, currentScissorTest: undefined };
  return {
    target,
    face: renderer.getActiveCubeFace?.() || 0,
    mip: renderer.getActiveMipmapLevel?.() || 0,
    viewport: renderer.getViewport ? renderer.getViewport(new THREE.Vector4()) : null,
    currentViewport: renderer.getCurrentViewport ? renderer.getCurrentViewport(new THREE.Vector4()) : null,
    scissor: renderer.getScissor ? renderer.getScissor(new THREE.Vector4()) : null,
    scissorTest: renderer.getScissorTest ? renderer.getScissorTest() : undefined,
    currentScissor: effective.currentScissor,
    currentScissorTest: effective.currentScissorTest,
    clearColor,
    clearAlpha: renderer.getClearAlpha(),
    toneMapping: renderer.toneMapping,
    shadowEnabled: renderer.shadowMap.enabled,
    localClipping: renderer.localClippingEnabled,
    clippingPlanes: renderer.clippingPlanes,
    xrEnabled: renderer.xr?.enabled,
    autoClear: renderer.autoClear,
  };
}
function applyBakeState(renderer, target) {
  renderer.setRenderTarget(target);
  renderer.setClearColor(0x000000, 0);
  renderer.toneMapping = THREE.NoToneMapping;
  renderer.shadowMap.enabled = false;
  renderer.localClippingEnabled = false;
  if (renderer.clippingPlanes !== undefined) renderer.clippingPlanes = [];
  if (renderer.xr) renderer.xr.enabled = false;
  renderer.autoClear = true;
}
function restoreBakeState(renderer, saved) {
  renderer.setRenderTarget(saved.target, saved.face, saved.mip);
  if (!saved.target) {
    if (saved.viewport) renderer.setViewport?.(saved.viewport);
    if (saved.scissor) renderer.setScissor?.(saved.scissor);
    if (saved.scissorTest !== undefined) renderer.setScissorTest?.(saved.scissorTest);
  } else {
    if (saved.currentViewport) {
      if (!saved.target.viewport || !saved.currentViewport.equals(saved.target.viewport)) {
        renderer.setViewport?.(saved.currentViewport);
      }
    } else if (saved.viewport) {
      renderer.setViewport?.(saved.viewport);
    }
    if (saved.currentScissor) {
      if (!saved.target.scissor || !saved.currentScissor.equals(saved.target.scissor)) {
        renderer.setScissor?.(saved.currentScissor);
      }
    } else if (saved.scissor && (saved.scissorTest || !saved.target.scissorTest)) {
      renderer.setScissor?.(saved.scissor);
    }
    if (saved.currentScissorTest !== undefined) {
      if (saved.currentScissorTest !== Boolean(saved.target.scissorTest)) {
        renderer.setScissorTest?.(saved.currentScissorTest);
      }
    } else if (saved.scissorTest !== undefined && (saved.scissorTest || !saved.target.scissorTest)) {
      renderer.setScissorTest?.(saved.scissorTest);
    }
  }
  renderer.setClearColor(saved.clearColor, saved.clearAlpha);
  renderer.toneMapping = saved.toneMapping;
  renderer.shadowMap.enabled = saved.shadowEnabled;
  renderer.localClippingEnabled = saved.localClipping;
  if (saved.clippingPlanes !== undefined) renderer.clippingPlanes = saved.clippingPlanes;
  if (renderer.xr && saved.xrEnabled !== undefined) renderer.xr.enabled = saved.xrEnabled;
  renderer.autoClear = saved.autoClear;
}

const cardBakePools = new WeakMap();
const hookedCardRenderers = new WeakSet();
function cardBakePool(renderer) {
  let pool = cardBakePools.get(renderer);
  if (!pool) {
    const scene = new THREE.Scene();
    // Ambient irradiance times Three's Lambert 1/pi yields the source colour.
    // No directional or environment light contributes a specular term.
    scene.add(new THREE.AmbientLight(0xffffff, Math.PI));
    pool = {
      scene, materials: new Map(), bakedMaterials: new Map(), warmed: new WeakSet(), users: new Set(),
      chain: Promise.resolve(), disposed: false,
      depthMaterials: new Map(), surfaceMaterials: new Map(), surfaceDepthTargets: null,
    };
    cardBakePools.set(renderer, pool);
    if (typeof renderer.dispose === 'function' && !hookedCardRenderers.has(renderer)) {
      hookedCardRenderers.add(renderer);
      const origDispose = renderer.dispose;
      renderer.dispose = function(...args) {
        releaseCardBakeMaterials(renderer);
        return origDispose.apply(this, args);
      };
    }
  }
  return pool;
}
export function releaseCardBakeMaterials(renderer) {
  const pool = renderer && cardBakePools.get(renderer);
  if (!pool) return;
  cardBakePools.delete(renderer);
  pool.disposed = true;
  pool.scratch?.dispose();
  pool.scratch = null;
  for (const list of pool.materials.values()) {
    for (const m of list) {
      m.map = m.normalMap = m.alphaMap = null;
      m.dispose();
    }
  }
  pool.materials.clear();
  for (const list of pool.bakedMaterials?.values() || []) {
    for (const m of list) {
      m.map = m.normalMap = m.alphaMap = null;
      m.dispose();
    }
  }
  pool.bakedMaterials?.clear();
  for (const m of pool.depthMaterials?.values() || []) {
    if (m.uniforms?.uMap) m.uniforms.uMap.value = null;
    if (m.uniforms?.uAlphaMap) m.uniforms.uAlphaMap.value = null;
    m.dispose();
  }
  pool.depthMaterials?.clear();
  for (const m of pool.surfaceMaterials?.values() || []) {
    if (m.uniforms?.uMap) m.uniforms.uMap.value = null;
    if (m.uniforms?.uAlphaMap) m.uniforms.uAlphaMap.value = null;
    for (let k = 0; k < 3; k++) if (m.uniforms?.['uOccDepth' + k]) m.uniforms['uOccDepth' + k].value = null;
    m.dispose();
  }
  pool.surfaceMaterials?.clear();
  for (const t of pool.surfaceDepthTargets || []) {
    t.depthTexture?.dispose();
    t.dispose();
  }
  pool.surfaceDepthTargets = null;
  pool.users.clear();
}
function cardMaterialSignature(m) {
  return JSON.stringify([
    !!m.map, m.map ? (m.map.channel ?? 0) : null,
    !!m.normalMap, m.normalMap ? (m.normalMap.channel ?? 0) : null,
    !!m.alphaMap, m.alphaMap ? (m.alphaMap.channel ?? 0) : null,
    m.alphaTest > 0, !!m.flatShading, m.side, !!m.vertexColors,
  ]);
}
function checkoutCardMaterial(pool, src, usedPerSig) {
  const sig = cardMaterialSignature(src);
  const index = usedPerSig.get(sig) || 0;
  usedPerSig.set(sig, index + 1);
  let list = pool.materials.get(sig);
  if (!list) { list = []; pool.materials.set(sig, list); }
  let retained = list[index];
  if (!retained) {
    retained = new THREE.MeshStandardMaterial({
      name: 'plant card bake: ' + sig,
      color: src.color ? src.color.clone() : new THREE.Color(0xffffff),
      map: src.map || null,
      normalMap: src.normalMap || null,
      alphaMap: src.alphaMap || null,
      alphaTest: src.alphaTest || 0,
      side: src.side,
      roughness: src.roughness ?? 0.9,
      flatShading: !!src.flatShading,
      vertexColors: !!src.vertexColors,
    });
    if (src.normalScale) retained.normalScale.copy(src.normalScale);
    list[index] = retained;
  } else {
    if (src.color) retained.color.copy(src.color);
    else retained.color.setHex(0xffffff);
    retained.map = src.map || null;
    retained.normalMap = src.normalMap || null;
    retained.alphaMap = src.alphaMap || null;
    retained.alphaTest = src.alphaTest || 0;
    retained.roughness = src.roughness ?? 0.9;
    if (src.normalScale) retained.normalScale.copy(src.normalScale);
    else retained.normalScale.set(1, 1);
  }
  return retained;
}

function bindCardBakeMaterials(tree, pool, { bakedLeaves = false, leafSet = null } = {}) {
  const usedPerSig = new Map(), mapped = new Map();
  const checkoutBakedLeaf = src => {
    const sig = 'baked-leaf:' + cardMaterialSignature(src);
    const index = usedPerSig.get(sig) || 0;
    usedPerSig.set(sig, index + 1);
    let list = pool.bakedMaterials.get(sig);
    if (!list) { list = []; pool.bakedMaterials.set(sig, list); }
    let retained = list[index];
    if (!retained) {
      retained = new THREE.MeshStandardMaterial({
        name: 'baked plant card bake: ' + sig,
        color: src.color ? src.color.clone() : new THREE.Color(0xffffff),
        map: src.map || null,
        normalMap: src.normalMap || null,
        alphaMap: src.alphaMap || null,
        alphaTest: src.alphaTest || 0,
        side: src.side,
        roughness: src.roughness ?? 0.9,
        flatShading: !!src.flatShading,
        vertexColors: !!src.vertexColors,
      });
      if (src.normalScale) retained.normalScale.copy(src.normalScale);
      retained.customProgramCacheKey = () => 'baked-card-leaf-color-1:' + sig;
      retained.onBeforeCompile = shader => {
        if (!shader.fragmentShader?.includes('#include <map_fragment>')) return;
        // Match High's sky/wind.js leaf shader: undo EZ-Tree's premultiplied-alpha
        // black dilution at minification and preserve needle/leaf fullness across mips.
        shader.fragmentShader = PLANT_ALPHA_GLSL + shader.fragmentShader
          .replace('#include <map_fragment>', `#include <map_fragment>
#if defined(USE_MAP) && defined(USE_ALPHATEST)
  float plantLeafLod = plantMipLod(vMapUv, vec2(textureSize(map, 0)));
  diffuseColor.rgb *= mix(1.0, opacity / max(diffuseColor.a, 0.0001), min(plantLeafLod, 1.0));
#endif`)
          .replace('#include <alphatest_fragment>', `
#if defined(USE_MAP) && defined(USE_ALPHATEST)
  diffuseColor.a = min(opacity, plantMipAlpha(diffuseColor.a, plantLeafLod));
#endif
#include <alphatest_fragment>`);
      };
      list[index] = retained;
    } else {
      if (src.color) retained.color.copy(src.color);
      else retained.color.setHex(0xffffff);
      retained.map = src.map || null;
      retained.normalMap = src.normalMap || null;
      retained.alphaMap = src.alphaMap || null;
      retained.alphaTest = src.alphaTest || 0;
      retained.roughness = src.roughness ?? 0.9;
      if (src.normalScale) retained.normalScale.copy(src.normalScale);
      else retained.normalScale.set(1, 1);
    }
    return retained;
  };
  const bind = (source, isLeaf) => {
    const key = bakedLeaves && isLeaf && source?.map && source.alphaTest > 0 ? source : source;
    const mapKey = bakedLeaves && isLeaf ? 'L:' + source.uuid : source.uuid;
    if (!mapped.has(mapKey)) {
      mapped.set(mapKey, bakedLeaves && isLeaf && key?.map && key.alphaTest > 0
        ? checkoutBakedLeaf(key)
        : checkoutCardMaterial(pool, source, usedPerSig));
    }
    return mapped.get(mapKey);
  };
  tree.traverse(o => {
    if (!o.isMesh || !o.material) return;
    const isLeaf = Boolean(leafSet?.has(o));
    o.material = Array.isArray(o.material) ? o.material.map(m => bind(m, isLeaf)) : bind(o.material, isLeaf);
  });
  return [...mapped.values()];
}

const CARD_WIDTH = 256, CARD_HEIGHT = 512;
const SURFACE_OCC_SIZE = 128;

// Ref-counted shared caster geometry pool: looks that produce identical
// vertex/index buffers (e.g. re-tinted species or same preset+seed) share
// one GPU BufferGeometry and release it when the last look is disposed.
const sharedCasterGeoPool = new Map();
export function plantCasterPoolSize() {
  let n = 0;
  for (const list of sharedCasterGeoPool.values()) n += list.length;
  return n;
}

function hashTypedBytes(arr, seed = 2166136261) {
  const bytes = new Uint8Array(arr.buffer, arr.byteOffset, arr.byteLength);
  let h = seed >>> 0;
  const step = bytes.length > 4096 ? Math.max(1, bytes.length >> 10) : 1;
  for (let i = 0; i < bytes.length; i += step) {
    h = Math.imul(h ^ bytes[i], 16777619) >>> 0;
  }
  return Math.imul(h ^ bytes.length, 16777619) >>> 0;
}

function sameTypedBytes(a, b) {
  if (a === b) return true;
  if (!a || !b || a.constructor !== b.constructor || a.byteLength !== b.byteLength) return false;
  const ba = new Uint8Array(a.buffer, a.byteOffset, a.byteLength);
  const bb = new Uint8Array(b.buffer, b.byteOffset, b.byteLength);
  for (let i = 0; i < ba.length; i++) if (ba[i] !== bb[i]) return false;
  return true;
}

function acquireSharedCasterGeo(posArr, idxArr, uvArr, leafArr) {
  let h = hashTypedBytes(posArr, 2166136261);
  if (idxArr) h = hashTypedBytes(idxArr, h ^ 0x9e3779b9);
  if (uvArr) h = hashTypedBytes(uvArr, h ^ 0x85ebca6b);
  if (leafArr) h = hashTypedBytes(leafArr, h ^ 0xc2b2ae35);
  const key = `${h}:${posArr.length}:${idxArr ? idxArr.length : 0}:${uvArr ? uvArr.length : 0}:${leafArr ? leafArr.length : 0}`;
  let bucket = sharedCasterGeoPool.get(key);
  if (bucket) {
    for (const entry of bucket) {
      if (sameTypedBytes(entry.geo.attributes.position.array, posArr)
        && sameTypedBytes(entry.geo.index?.array ?? null, idxArr)
        && sameTypedBytes(entry.geo.attributes.uv?.array ?? null, uvArr)
        && sameTypedBytes(entry.geo.attributes.seasonLeaf?.array ?? null, leafArr)) {
        entry.refs++;
        return entry;
      }
    }
  } else {
    bucket = [];
    sharedCasterGeoPool.set(key, bucket);
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(posArr.slice(), 3));
  if (idxArr) geo.setIndex(new THREE.BufferAttribute(idxArr.slice(), 1));
  if (uvArr) geo.setAttribute('uv', new THREE.BufferAttribute(uvArr.slice(), 2));
  if (leafArr) geo.setAttribute('seasonLeaf', new THREE.BufferAttribute(leafArr.slice(), 2));
  geo.computeBoundingBox();
  geo.computeBoundingSphere();
  const entry = {key, geo, refs: 1};
  bucket.push(entry);
  return entry;
}

function releaseSharedCasterGeo(entry) {
  if (!entry || entry.refs <= 0) return;
  entry.refs--;
  if (entry.refs === 0) {
    entry.geo.dispose();
    const bucket = sharedCasterGeoPool.get(entry.key);
    if (bucket) {
      const idx = bucket.indexOf(entry);
      if (idx >= 0) bucket.splice(idx, 1);
      if (!bucket.length) sharedCasterGeoPool.delete(entry.key);
    }
  }
}

// Baked keeps one generated tree shape per look, shared with the picture card on screen:
// the shadow matches the visible picture without paying load time and memory for every seed.
function extractPlantCaster(tree, bounds, size, seasonKind, lookKey, seed) {
  tree.updateMatrixWorld(true);
  const parts = [];
  tree.traverse(o => {
    if (!o.isMesh || !o.geometry?.attributes?.position) return;
    const count = o.geometry.index ? o.geometry.index.count : o.geometry.attributes.position.count;
    if (!count) return;
    const mat = Array.isArray(o.material) ? o.material[0] : o.material;
    const isLeaf = [].concat(o.material).every(m => m?.name === 'leaves');
    const seasonFoliage = Boolean(isLeaf && seasonKind === 'deciduous' && o.geometry.attributes.seasonLeaf);
    const alphaTested = Boolean(mat && (mat.alphaTest > 0 || mat.alphaMap || seasonFoliage));
    const posArr = o.geometry.attributes.position.array;
    const idxArr = o.geometry.index ? o.geometry.index.array : null;
    const uvArr = alphaTested && o.geometry.attributes.uv ? o.geometry.attributes.uv.array : null;
    const leafArr = seasonFoliage ? o.geometry.attributes.seasonLeaf.array : null;
    const poolEntry = acquireSharedCasterGeo(posArr, idxArr, uvArr, leafArr);
    parts.push({
      geometry: poolEntry.geo,
      matrix: o.matrixWorld.clone(),
      isLeaf,
      map: alphaTested ? (mat?.map || null) : null,
      alphaMap: alphaTested ? (mat?.alphaMap || null) : null,
      alphaTest: mat?.alphaTest > 0 ? mat.alphaTest : 0,
      side: mat?.side ?? THREE.FrontSide,
      seasonFoliage,
      _poolEntry: poolEntry,
    });
  });
  let disposed = false;
  return {
    key: `${lookKey}:${seed}:${seasonKind}`,
    lookKey,
    seed,
    seasonKind,
    bounds: bounds.clone(),
    size: size.clone(),
    parts,
    get disposed() { return disposed; },
    dispose() {
      if (disposed) return;
      disposed = true;
      for (const part of parts) releaseSharedCasterGeo(part._poolEntry);
    },
  };
}

const CARD_DEPTH_VERTEX = `
varying vec2 vUv;
void main() {
  vUv = uv;
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}
`;
const CARD_DEPTH_FRAGMENT = `
varying vec2 vUv;
#ifdef USE_MAP
uniform sampler2D uMap;
uniform vec2 uMapSize;
#endif
#ifdef USE_ALPHAMAP
uniform sampler2D uAlphaMap;
#endif
uniform float uAlphaTest;
uniform float uIsLeaf;
${PLANT_ALPHA_GLSL}
void main() {
  float a = 1.0;
  #ifdef USE_MAP
    float mapA = texture2D(uMap, vUv).a;
    if (uIsLeaf > 0.5 && uAlphaTest > 0.0) {
      mapA = plantMipAlpha(mapA, plantMipLod(vUv, uMapSize));
    }
    a *= mapA;
  #endif
  #ifdef USE_ALPHAMAP
    a *= texture2D(uAlphaMap, vUv).g;
  #endif
  if (a < uAlphaTest) discard;
  gl_FragColor = vec4(0.0, 0.0, 0.0, 1.0);
}
`;
const CARD_SURFACE_VERTEX = `
varying vec2 vUv;
varying vec3 vTreePos;
varying vec3 vViewNormal;
void main() {
  vUv = uv;
  vec4 treePos = modelMatrix * vec4(position, 1.0);
  vTreePos = treePos.xyz;
  vViewNormal = normalize(normalMatrix * normal);
  gl_Position = projectionMatrix * viewMatrix * treePos;
}
`;
const CARD_SURFACE_FRAGMENT = `
varying vec2 vUv;
varying vec3 vTreePos;
varying vec3 vViewNormal;
#ifdef USE_MAP
uniform sampler2D uMap;
uniform vec2 uMapSize;
#endif
#ifdef USE_ALPHAMAP
uniform sampler2D uAlphaMap;
#endif
uniform float uAlphaTest;
uniform float uIsLeaf;
uniform float uUseDepthOcc;
uniform vec3 uCrownCenter;
uniform vec3 uCrownHalf;
uniform mat4 uOccMat0;
uniform mat4 uOccMat1;
uniform mat4 uOccMat2;
uniform sampler2D uOccDepth0;
uniform sampler2D uOccDepth1;
uniform sampler2D uOccDepth2;
${PLANT_ALPHA_GLSL}

float sampleOccDir(sampler2D depthTex, mat4 mat, vec3 pos) {
  vec4 clip = mat * vec4(pos, 1.0);
  vec3 proj = clip.xyz / clip.w * 0.5 + 0.5;
  if (proj.x < 0.0 || proj.x > 1.0 || proj.y < 0.0 || proj.y > 1.0) return 1.0;
  float stepUv = 1.25 / ${SURFACE_OCC_SIZE}.0;
  float d0 = texture2D(depthTex, proj.xy).r;
  float d1 = texture2D(depthTex, clamp(proj.xy + vec2(stepUv, 0.0), 0.0, 1.0)).r;
  float d2 = texture2D(depthTex, clamp(proj.xy - vec2(stepUv, 0.0), 0.0, 1.0)).r;
  float d3 = texture2D(depthTex, clamp(proj.xy + vec2(0.0, stepUv), 0.0, 1.0)).r;
  float d4 = texture2D(depthTex, clamp(proj.xy - vec2(0.0, stepUv), 0.0, 1.0)).r;
  float v = 0.0;
  v += exp(-max(0.0, proj.z - d0 - 0.008) * 22.0);
  v += exp(-max(0.0, proj.z - d1 - 0.008) * 22.0);
  v += exp(-max(0.0, proj.z - d2 - 0.008) * 22.0);
  v += exp(-max(0.0, proj.z - d3 - 0.008) * 22.0);
  v += exp(-max(0.0, proj.z - d4 - 0.008) * 22.0);
  return v * 0.2;
}

void main() {
  float a = 1.0;
  #ifdef USE_MAP
    float mapA = texture2D(uMap, vUv).a;
    if (uIsLeaf > 0.5 && uAlphaTest > 0.0) {
      mapA = plantMipAlpha(mapA, plantMipLod(vUv, uMapSize));
    }
    a *= mapA;
  #endif
  #ifdef USE_ALPHAMAP
    a *= texture2D(uAlphaMap, vUv).g;
  #endif
  if (a < uAlphaTest) discard;

  vec3 viewN = normalize(vViewNormal);
  if (!gl_FrontFacing) viewN = -viewN;
  vec3 rel = (vTreePos - uCrownCenter) / max(uCrownHalf, vec3(0.01));
  float relLen = length(rel);
  vec3 macroN = relLen > 0.0001 ? rel / relLen : vec3(0.0, 0.0, 1.0);
  vec3 n = uIsLeaf > 0.5 ? normalize(mix(macroN, viewN, 0.55)) : viewN;
  n.z = max(n.z, 0.06);
  n = normalize(n);

  float openness;
  if (uUseDepthOcc > 0.5) {
    float vis0 = sampleOccDir(uOccDepth0, uOccMat0, vTreePos);
    float vis1 = sampleOccDir(uOccDepth1, uOccMat1, vTreePos);
    float vis2 = sampleOccDir(uOccDepth2, uOccMat2, vTreePos);
    if (uIsLeaf > 0.5) {
      float dirVis = 0.38 * vis0 + 0.25 * vis1 + 0.25 * vis2 + 0.12 * min(vis0, min(vis1, vis2));
      float radial = clamp(relLen, 0.0, 1.2);
      float shellCue = clamp(0.36 + 0.44 * radial + 0.20 * clamp(rel.y * 0.5 + 0.5, 0.0, 1.0), 0.18, 1.0);
      openness = clamp(dirVis * (0.48 + 0.52 * shellCue), 0.16, 1.0);
    } else {
      // Trunk/bark sits below or inside the canopy; side visibility avoids crushing it black.
      float sideVis = max(vis1, vis2);
      openness = clamp(0.42 + 0.40 * (0.65 * sideVis + 0.35 * vis0), 0.40, 0.85);
    }
  } else {
    openness = clamp(0.68 + 0.28 * clamp(rel.y * 0.5 + 0.5, 0.0, 1.0), 0.55, 1.0);
  }
  gl_FragColor = vec4(n.x * 0.5 + 0.5, n.y * 0.5 + 0.5, openness, 1.0);
}
`;

function ensureSurfaceDepthTargets(pool) {
  if (pool.surfaceDepthTargets) return pool.surfaceDepthTargets;
  pool.surfaceDepthTargets = [0, 1, 2].map(() => {
    const depthTexture = new THREE.DepthTexture(SURFACE_OCC_SIZE, SURFACE_OCC_SIZE, THREE.UnsignedIntType);
    depthTexture.format = THREE.DepthFormat;
    depthTexture.minFilter = THREE.NearestFilter;
    depthTexture.magFilter = THREE.NearestFilter;
    return new THREE.WebGLRenderTarget(SURFACE_OCC_SIZE, SURFACE_OCC_SIZE, {
      format: THREE.RGBAFormat,
      type: THREE.UnsignedByteType,
      minFilter: THREE.NearestFilter,
      magFilter: THREE.NearestFilter,
      depthBuffer: true,
      stencilBuffer: false,
      depthTexture,
    });
  });
  return pool.surfaceDepthTargets;
}

function textureDim(tex) {
  const w = tex?.image?.width || tex?.source?.data?.width || 1024;
  const h = tex?.image?.height || tex?.source?.data?.height || 1024;
  return new THREE.Vector2(w, h);
}

function checkoutCardDepthMaterial(pool, src, isLeaf, slot) {
  const sig = `${!!src.map}:${!!src.alphaMap}:${src.side}:${isLeaf ? 1 : 0}:${slot}`;
  let m = pool.depthMaterials.get(sig);
  if (!m) {
    const defines = {};
    if (src.map) defines.USE_MAP = 1;
    if (src.alphaMap) defines.USE_ALPHAMAP = 1;
    m = new THREE.ShaderMaterial({
      name: 'plant card depth: ' + sig,
      defines,
      uniforms: {
        uMap: { value: src.map || null },
        uMapSize: { value: textureDim(src.map) },
        uAlphaMap: { value: src.alphaMap || null },
        uAlphaTest: { value: src.alphaTest > 0 ? src.alphaTest : 0.0 },
        uIsLeaf: { value: isLeaf ? 1.0 : 0.0 },
      },
      vertexShader: CARD_DEPTH_VERTEX,
      fragmentShader: CARD_DEPTH_FRAGMENT,
      side: src.side,
      colorWrite: false,
      depthTest: true,
      depthWrite: true,
    });
    pool.depthMaterials.set(sig, m);
  } else {
    m.uniforms.uMap.value = src.map || null;
    m.uniforms.uMapSize.value.copy(textureDim(src.map));
    m.uniforms.uAlphaMap.value = src.alphaMap || null;
    m.uniforms.uAlphaTest.value = src.alphaTest > 0 ? src.alphaTest : 0.0;
    m.uniforms.uIsLeaf.value = isLeaf ? 1.0 : 0.0;
  }
  return m;
}

function checkoutCardSurfaceMaterial(pool, src, isLeaf, sharedUniforms, slot) {
  const sig = `${!!src.map}:${!!src.alphaMap}:${src.side}:${isLeaf ? 1 : 0}:${slot}`;
  let m = pool.surfaceMaterials.get(sig);
  if (!m) {
    const defines = {};
    if (src.map) defines.USE_MAP = 1;
    if (src.alphaMap) defines.USE_ALPHAMAP = 1;
    m = new THREE.ShaderMaterial({
      name: 'plant card surface: ' + sig,
      defines,
      uniforms: {
        uMap: { value: src.map || null },
        uMapSize: { value: textureDim(src.map) },
        uAlphaMap: { value: src.alphaMap || null },
        uAlphaTest: { value: src.alphaTest > 0 ? src.alphaTest : 0.0 },
        uIsLeaf: { value: isLeaf ? 1.0 : 0.0 },
        uUseDepthOcc: sharedUniforms.uUseDepthOcc,
        uCrownCenter: sharedUniforms.uCrownCenter,
        uCrownHalf: sharedUniforms.uCrownHalf,
        uOccMat0: sharedUniforms.uOccMat0,
        uOccMat1: sharedUniforms.uOccMat1,
        uOccMat2: sharedUniforms.uOccMat2,
        uOccDepth0: sharedUniforms.uOccDepth0,
        uOccDepth1: sharedUniforms.uOccDepth1,
        uOccDepth2: sharedUniforms.uOccDepth2,
      },
      vertexShader: CARD_SURFACE_VERTEX,
      fragmentShader: CARD_SURFACE_FRAGMENT,
      side: src.side,
      depthTest: true,
      depthWrite: true,
      toneMapped: false,
    });
    pool.surfaceMaterials.set(sig, m);
  } else {
    m.uniforms.uMap.value = src.map || null;
    m.uniforms.uMapSize.value.copy(textureDim(src.map));
    m.uniforms.uAlphaMap.value = src.alphaMap || null;
    m.uniforms.uAlphaTest.value = src.alphaTest > 0 ? src.alphaTest : 0.0;
    m.uniforms.uIsLeaf.value = isLeaf ? 1.0 : 0.0;
    m.uniforms.uUseDepthOcc = sharedUniforms.uUseDepthOcc;
    m.uniforms.uCrownCenter = sharedUniforms.uCrownCenter;
    m.uniforms.uCrownHalf = sharedUniforms.uCrownHalf;
    m.uniforms.uOccMat0 = sharedUniforms.uOccMat0;
    m.uniforms.uOccMat1 = sharedUniforms.uOccMat1;
    m.uniforms.uOccMat2 = sharedUniforms.uOccMat2;
    m.uniforms.uOccDepth0 = sharedUniforms.uOccDepth0;
    m.uniforms.uOccDepth1 = sharedUniforms.uOccDepth1;
    m.uniforms.uOccDepth2 = sharedUniforms.uOccDepth2;
  }
  return m;
}

// Optional woods hooks borrow the generated source until onSource resolves,
// and the surface target synchronously during readSurface. Neither transfers
// ownership; existing yard callers keep the same bake path and results.
export async function bakePreset(preset, seed, renderer, options, season, { seasonKind, useRenderTarget = false, samples = 4, compileAsync = null, sourceVariant = null, draw = () => true, captureSurface = false, ordinaryLeafColour = false, skipPlantCaster = false, onSource = null, readSurface = null } = {}) {
  let tree, bounds, size, leaves, cleanup, cpuMs = 0;
  let cpuStart = performance.now();
  if (sourceVariant?.meshes?.length) {
    tree = new THREE.Group();
    for (const part of sourceVariant.meshes) {
      const mesh = new THREE.Mesh(part.geometry, part.material);
      mesh.matrixAutoUpdate = false; mesh.matrix.copy(part.matrix);
      tree.add(mesh);
    }
    cpuMs += performance.now() - cpuStart;
    await imagesReady(tree);
    cpuStart = performance.now();
    bounds = sourceVariant.bounds; size = sourceVariant.size; leaves = sourceVariant.leaves;
    cleanup = () => {};
  } else {
    tree = presetTree(preset, seed, options, season);
    standardTree(tree, null, tree.userData.seasonKind, options ? preset : null);
    cpuMs += performance.now() - cpuStart;
    await imagesReady(tree);
    cpuStart = performance.now();
    bounds = new THREE.Box3().setFromObject(tree); size = bounds.getSize(new THREE.Vector3());
    leaves = tree.seasonLeaves;
    const tempMaterials = new Set();
    tree.traverse(o => { for (const m of o.material ? [].concat(o.material) : []) tempMaterials.add(m); });
    cleanup = () => {
      tree.traverse(o => { o.geometry?.dispose(); });
      tempMaterials.forEach(m => m.dispose());
    };
  }
  const center = bounds.getCenter(new THREE.Vector3());
  const height = Math.max(0.01, size.y), width = Math.max(size.x, size.z, height * 0.2) * 1.08;
  const camera = new THREE.OrthographicCamera(-width / 2, width / 2, height * 0.54, -height * 0.54, 0.01, height * 12);
  camera.position.set(center.x, center.y, center.z + height * 4); camera.lookAt(center);
  const leafMeshes = [], bareMeshes = [], allLeafMeshes = [];
  tree.traverse(mesh => {
    if (!mesh.isMesh || !(mesh.geometry.index?.count ?? mesh.geometry.attributes.position?.count)) return;
    const isLeaf = [].concat(mesh.material).every(m => m?.name === 'leaves');
    if (isLeaf) allLeafMeshes.push(mesh);
    if (seasonKind === 'deciduous') (isLeaf ? leafMeshes : bareMeshes).push(mesh);
  });
  let crownCenterFrac = 0.55;
  const crownBounds = new THREE.Box3();
  if (captureSurface) {
    for (const mesh of allLeafMeshes) crownBounds.expandByObject(mesh);
    if (crownBounds.isEmpty()) crownBounds.copy(bounds);
    const crownCenterY = (crownBounds.min.y + crownBounds.max.y) * 0.5;
    crownCenterFrac = Math.max(0.25, Math.min(0.85, (crownCenterY - (center.y - height * 0.54)) / (height * 1.08)));
  }
  // The atlas occupies one sampler. A failed bare pass can still use its left half.
  let texture, surfaceTexture = null, plantCaster = null, surfaceBakeMs = 0, casterExtractMs = 0;
  let cardAtlas = leafMeshes.length && bareMeshes.length ? 2 : 0;
  const textureWidth = cardAtlas ? CARD_WIDTH * 2 : CARD_WIDTH;
  let casterOwned = false;
  try {
    if (!draw()) return null;
    if (onSource) {
      tree.updateMatrixWorld(true);
      const meshes = [];
      tree.traverse(m => { if (m.isMesh) meshes.push({geometry:m.geometry, material:m.material, matrix:m.matrixWorld.clone()}); });
      await onSource({meshes, bounds, size, leaves});
      if (!draw()) return null;
    }
    if (captureSurface && !skipPlantCaster) {
      const casterStart = performance.now();
      plantCaster = extractPlantCaster(tree, bounds, size, seasonKind, preset, seed);
      casterExtractMs = performance.now() - casterStart;
    }
    const pool = cardBakePool(renderer), {scene} = pool;
    if (useRenderTarget) {
      // Render directly into a target on the main WebGL context: avoids spinning up
      // a second context (200+ ms), compiling cold shaders, and CPU pixel readback.
      // Retain renderer-owned plain materials keyed by shader signature so r187
      // keeps their compiled programs alive across sequential looks.
      const run = async () => {
        if (!draw()) return null;
        if (pool.disposed) throw new Error('Card bake renderer disposed');
        let workMs = 0, segStart = performance.now();
        const originalMaterials = new Map();
        tree.traverse(o => { if (o.isMesh && o.material) originalMaterials.set(o, o.material); });
        const leafSetForBake = captureSurface ? new Set(allLeafMeshes) : null;
        const usedRetained = bindCardBakeMaterials(tree, pool, { bakedLeaves: captureSurface && !ordinaryLeafColour, leafSet: leafSetForBake });
        const maxSamples = Number.isFinite(renderer.capabilities?.maxSamples) ? renderer.capabilities.maxSamples : samples;
        const msaa = renderer.capabilities?.isWebGL2 ? Math.max(0, Math.min(samples, maxSamples)) : 0;
        let target = null, targetOwned = false;
        let surfTarget = null, surfOwned = false;
        // The view keeps drawing during a compile wait and may resize or change its
        // clipping, so what is put back is always the state it last had itself.
        let callerState = saveBakeState(renderer), waitedMs = 0;
        const cancelled = new Error('Card bake cancelled');
        // Compilation starts with the exact pass bindings/target. Restore the caller's
        // state and detach the source while its promise waits for the GPU driver.
        const warm = (materials, passTarget, passCamera) => {
          if (!compileAsync || materials.every(m => pool.warmed.has(m))) return;
          const bindings = new Map();
          let compiled;
          try { applyBakeState(renderer, passTarget); compiled = compileAsync(scene, passCamera); }
          finally {
            restoreBakeState(renderer, callerState);
            scene.remove(tree);
            for (const [mesh, original] of originalMaterials) { bindings.set(mesh, mesh.material); mesh.material = original; }
          }
          workMs += performance.now() - segStart;
          const waitStart = performance.now();
          return (async () => {
            try { await compiled; }
            finally {
              segStart = performance.now();
              scene.add(tree);
              for (const [mesh, material] of bindings) mesh.material = material;
              // Every pass applies the bake state itself before it draws.
              // Also when the pool was released: the renderer can outlive it.
              callerState = saveBakeState(renderer);
              waitedMs += segStart - waitStart;
            }
            if (pool.disposed) throw new Error('Card bake renderer disposed');
            if (!draw()) throw cancelled;
            for (const m of materials) pool.warmed.add(m);
          })();
        };
        const picture = () => {
          const result = new THREE.WebGLRenderTarget(textureWidth, CARD_HEIGHT, {
            samples: 0, depthBuffer: false, generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter,
          });
          result.texture.colorSpace = THREE.LinearSRGBColorSpace;
          try {
            // r187 resolves at the end of render(). Its public copy uses
            // copyTexSubImage2D at level zero, then generates destination mipmaps:
            // no shader, sampling, colour conversion, alpha operation or Y flip.
            renderer.initRenderTarget(result);
            renderer.copyTextureToTexture(pool.scratch.texture, result.texture);
            renderer.setRenderTarget(null);
            return result;
          } catch (error) { result.dispose(); throw error; }
        };
        scene.add(tree);
        try {
          const scratch = pool.scratch = new THREE.WebGLRenderTarget(textureWidth, CARD_HEIGHT, { samples: msaa, generateMipmaps: true, minFilter: THREE.LinearMipmapLinearFilter });
          scratch.texture.colorSpace = THREE.LinearSRGBColorSpace;
          const colourWarm = warm(usedRetained, scratch, camera);
          if (colourWarm) await colourWarm;
          if (!draw()) return null;
          try {
            applyBakeState(renderer, scratch);
            renderer.clear();
            if (cardAtlas) {
              // Draw both views before Three resolves MSAA or generates mipmaps.
              // Both cameras share the same orthographic framing and render list.
              const bare = camera.clone();
              camera.viewport = new THREE.Vector4(0, 0, CARD_WIDTH, CARD_HEIGHT);
              bare.viewport = new THREE.Vector4(CARD_WIDTH, 0, CARD_WIDTH, CARD_HEIGHT);
              camera.layers.enable(1);
              for (const mesh of leafMeshes) mesh.layers.set(1);
              camera.updateMatrixWorld();
              bare.updateMatrixWorld();
              const pair = new THREE.ArrayCamera([camera, bare]);
              pair.layers.enable(1);
              pair.position.copy(camera.position);
              pair.quaternion.copy(camera.quaternion);
              pair.projectionMatrix.copy(camera.projectionMatrix);
              let bareStarted = false;
              for (const mesh of bareMeshes) mesh.onBeforeRender = (_renderer, _scene, view) => {
                if (view === bare) bareStarted = true;
              };
              try { renderer.render(scene, pair); }
              catch (error) {
                if (!bareStarted) throw error;
                cardAtlas = 1;
                scratch.viewport.copy(camera.viewport);
                renderer.setRenderTarget(scratch);
                renderer.clear();
                renderer.render(scene, camera);
              }
            } else renderer.render(scene, camera);
            target = picture();

            if (captureSurface) {
              try {
                // Directional depth maps (top, front-left-up, front-right-up) + surface atlas (normal XY + openness).
                const surfStart = performance.now(), waitedBefore = waitedMs;
                const depthTargets = ensureSurfaceDepthTargets(pool);
                const treeSphere = bounds.getBoundingSphere(new THREE.Sphere());
                const occRadius = Math.max(0.1, treeSphere.radius * 1.15);
                const occDirs = [
                  { dir: new THREE.Vector3(0, 1, 0), up: new THREE.Vector3(0, 0, -1) },
                  { dir: new THREE.Vector3(-0.55, 0.55, 0.63).normalize(), up: new THREE.Vector3(0, 1, 0) },
                  { dir: new THREE.Vector3(0.55, 0.55, 0.63).normalize(), up: new THREE.Vector3(0, 1, 0) },
                ];
                const occMats = [new THREE.Matrix4(), new THREE.Matrix4(), new THREE.Matrix4()];
                // Bind alpha-tested depth materials
                let depthSlot = 0;
                const depthBound = [];
                for (const [mesh, origMat] of originalMaterials) {
                  const isLeaf = leafSetForBake.has(mesh);
                  const bindD = m => {
                    const dm = checkoutCardDepthMaterial(pool, m, isLeaf, depthSlot++);
                    depthBound.push(dm);
                    return dm;
                  };
                  mesh.material = Array.isArray(origMat) ? origMat.map(bindD) : bindD(origMat);
                }
                for (let k = 0; k < 3; k++) {
                  const occCam = new THREE.OrthographicCamera(-occRadius, occRadius, occRadius, -occRadius, 0.01, occRadius * 4.5);
                  occCam.position.copy(center).addScaledVector(occDirs[k].dir, occRadius * 2.2);
                  occCam.up.copy(occDirs[k].up);
                  occCam.lookAt(center);
                  occCam.layers.enable(1);
                  occCam.updateMatrixWorld(true);
                  occMats[k].multiplyMatrices(occCam.projectionMatrix, occCam.matrixWorldInverse);
                  const depthWarm = warm(depthBound, depthTargets[k], occCam);
                  if (depthWarm) await depthWarm;
                  applyBakeState(renderer, depthTargets[k]);
                  renderer.clear(true, true, false);
                  renderer.render(scene, occCam);
                }

                // Render surface atlas (R=nx*0.5+0.5, G=ny*0.5+0.5, B=openness, A=coverage)
                const sharedSurfaceUniforms = {
                  uUseDepthOcc: { value: 1.0 },
                  uCrownCenter: { value: crownBounds.getCenter(new THREE.Vector3()) },
                  uCrownHalf: { value: crownBounds.getSize(new THREE.Vector3()).multiplyScalar(0.5) },
                  uOccMat0: { value: occMats[0] },
                  uOccMat1: { value: occMats[1] },
                  uOccMat2: { value: occMats[2] },
                  uOccDepth0: { value: depthTargets[0].depthTexture },
                  uOccDepth1: { value: depthTargets[1].depthTexture },
                  uOccDepth2: { value: depthTargets[2].depthTexture },
                };
                let surfSlot = 0;
                const leafSet = new Set(allLeafMeshes);
                const surfaceBound = [];
                for (const [mesh, origMat] of originalMaterials) {
                  const isLeaf = leafSet.has(mesh);
                  const bindS = m => {
                    const sm = checkoutCardSurfaceMaterial(pool, m, isLeaf, sharedSurfaceUniforms, surfSlot++);
                    surfaceBound.push(sm);
                    return sm;
                  };
                  mesh.material = Array.isArray(origMat) ? origMat.map(bindS) : bindS(origMat);
                }
                scratch.viewport.set(0, 0, textureWidth, CARD_HEIGHT);
                const surfaceWarm = warm(surfaceBound, scratch, camera);
                if (surfaceWarm) await surfaceWarm;
                applyBakeState(renderer, scratch);
                renderer.clear();
                if (cardAtlas) {
                  const surfBare = camera.clone();
                  camera.viewport = new THREE.Vector4(0, 0, CARD_WIDTH, CARD_HEIGHT);
                  surfBare.viewport = new THREE.Vector4(CARD_WIDTH, 0, CARD_WIDTH, CARD_HEIGHT);
                  camera.layers.enable(1);
                  camera.updateMatrixWorld(true);
                  surfBare.updateMatrixWorld(true);
                  const surfPair = new THREE.ArrayCamera([camera, surfBare]);
                  surfPair.layers.enable(1);
                  surfPair.position.copy(camera.position);
                  surfPair.quaternion.copy(camera.quaternion);
                  surfPair.projectionMatrix.copy(camera.projectionMatrix);
                  for (const mesh of leafMeshes) mesh.onBeforeRender = () => { sharedSurfaceUniforms.uUseDepthOcc.value = 1.0; };
                  for (const mesh of bareMeshes) mesh.onBeforeRender = (_r, _s, view) => {
                    sharedSurfaceUniforms.uUseDepthOcc.value = view === surfBare ? 0.0 : 1.0;
                  };
                  renderer.render(scene, surfPair);
                } else {
                  sharedSurfaceUniforms.uUseDepthOcc.value = 1.0;
                  renderer.render(scene, camera);
                }
                surfTarget = picture();
                for (const dm of depthBound) { dm.uniforms.uMap.value = null; dm.uniforms.uAlphaMap.value = null; }
                for (const sm of surfaceBound) {
                  sm.uniforms.uMap.value = null; sm.uniforms.uAlphaMap.value = null;
                  sm.uniforms.uOccDepth0.value = sm.uniforms.uOccDepth1.value = sm.uniforms.uOccDepth2.value = null;
                }
                surfaceBakeMs = performance.now() - surfStart - (waitedMs - waitedBefore);
                if (ordinaryLeafColour && readSurface) readSurface(surfTarget);
              } catch (error) {
                if (error === cancelled || pool.disposed) throw error;
                // Live cards can keep their already rendered ordinary colour.
                // Baked and woods retain the existing all-or-fail contract.
                if (!ordinaryLeafColour) throw error;
                if (!warnedPlantCardSurface) {
                  warnedPlantCardSurface = true;
                  console.warn('Plant card surface picture failed; keeping plain cards until reload.', error);
                }
                surfTarget?.dispose(); surfTarget = null;
                for (const t of pool.surfaceDepthTargets || []) { t.depthTexture?.dispose(); t.dispose(); }
                pool.surfaceDepthTargets = null;
              } finally {
                for (const m of pool.depthMaterials.values()) {
                  m.uniforms.uMap.value = m.uniforms.uAlphaMap.value = null;
                }
                for (const m of pool.surfaceMaterials.values()) {
                  m.uniforms.uMap.value = m.uniforms.uAlphaMap.value = null;
                  m.uniforms.uOccDepth0.value = m.uniforms.uOccDepth1.value = m.uniforms.uOccDepth2.value = null;
                }
              }
            }
          }
          finally { restoreBakeState(renderer, callerState); }
          if (surfTarget && readSurface && !ordinaryLeafColour) readSurface(surfTarget);
          for (const m of usedRetained) pool.warmed.add(m);
          let targetDisposed = false;
          target.texture.addEventListener('dispose', () => {
            if (targetDisposed) return;
            targetDisposed = true;
            target.dispose();
          });
          texture = target.texture;
          targetOwned = true;
          if (surfTarget) {
            let surfDisposed = false;
            surfTarget.texture.addEventListener('dispose', () => {
              if (surfDisposed) return;
              surfDisposed = true;
              surfTarget.dispose();
            });
            surfaceTexture = surfTarget.texture;
            surfOwned = true;
          }
          workMs += performance.now() - segStart;
          return workMs;
        } catch (error) {
          if (error === cancelled) return null;
          throw error;
        } finally {
          scene.remove(tree);
          for (const mesh of leafMeshes) { mesh.layers.set(0); mesh.onBeforeRender = THREE.Object3D.prototype.onBeforeRender; }
          for (const mesh of bareMeshes) mesh.onBeforeRender = THREE.Object3D.prototype.onBeforeRender;
          if (originalMaterials) for (const [mesh, origMat] of originalMaterials) mesh.material = origMat;
          for (const m of usedRetained) { m.map = m.normalMap = m.alphaMap = null; }
          if (target && !targetOwned) target.dispose();
          if (surfTarget && !surfOwned) surfTarget.dispose();
          // One scratch serves both pictures. Release after every bake, including
          // failures, so an idle queue never retains MSAA/depth renderbuffers.
          pool.scratch?.dispose();
          pool.scratch = null;
        }
      };
      cpuMs += performance.now() - cpuStart;
      const queued = pool.chain.then(run, run);
      pool.chain = queued.catch(() => {});
      const workMs = await queued;
      if (workMs === null) return null;
      cpuMs += workMs;
      cpuStart = performance.now();
    } else {
      const usedRetained = bindCardBakeMaterials(tree, pool);
      scene.add(tree);
      try {
        if (renderer.domElement.width !== CARD_WIDTH || renderer.domElement.height !== CARD_HEIGHT) renderer.setSize(CARD_WIDTH, CARD_HEIGHT, false);
        renderer.toneMapping = THREE.NoToneMapping;
        renderer.setClearColor(0, 0); renderer.render(scene, camera);
        // CanvasTexture transfers the pixels between the two WebGL contexts.
        const canvas = document.createElement('canvas'); canvas.width = textureWidth; canvas.height = CARD_HEIGHT;
        const context = canvas.getContext('2d');
        context.drawImage(renderer.domElement, 0, 0);
        if (cardAtlas) {
          try {
            for (const mesh of leafMeshes) mesh.visible = false;
            renderer.render(scene, camera);
            context.drawImage(renderer.domElement, CARD_WIDTH, 0);
          } catch { cardAtlas = 1; }
        }
        texture = new THREE.CanvasTexture(canvas); texture.colorSpace = THREE.SRGBColorSpace;
      } finally {
        scene.remove(tree);
        for (const m of usedRetained) { m.map = m.normalMap = m.alphaMap = null; }
      }
    }
    casterOwned = true;
  } finally {
    cleanup();
    if (plantCaster && !casterOwned) plantCaster.dispose();
  }
  const material = new THREE.MeshStandardMaterial({ name: 'plant card: ' + preset, map: texture, alphaTest: 0.45, side: THREE.DoubleSide, roughness: 1 });
  material.userData.seasonCardAtlas = cardAtlas;
  if (surfaceTexture) {
    Object.defineProperty(material.userData, 'plantSurfaceMap', { value: surfaceTexture, configurable: true });
    material.userData.plantCrownCenterFrac = crownCenterFrac;
    material.userData.plantSurfaceBakeMs = surfaceBakeMs;
  }
  if (plantCaster) {
    Object.defineProperty(material.userData, 'plantCaster', { value: plantCaster, configurable: true });
    material.userData.plantCasterExtractMs = casterExtractMs;
  }
  // Low cards keep this baked preset's real canopy, normalized to the holder's
  // height. It shares EZ-Tree's original leaf map, never the whole-tree card.
  if(leaves){
    const positions=leaves.positions.slice(),sizes=leaves.sizes.slice();
    for(let i=0;i<positions.length;i+=3){positions[i]/=height;positions[i+1]=(positions[i+1]-bounds.min.y)/height;positions[i+2]/=height;}
    for(let i=0;i<sizes.length;i++)sizes[i]/=height;
    material.seasonLeaves={...leaves,positions,sizes,canopyArea:leaves.canopyArea/(height*height)};
  }
  cpuMs += performance.now() - cpuStart;
  return { material, aspect: width / (height * 1.08), texture, surfaceTexture, plantCaster, bakeMs: cpuMs, surfaceBakeMs, casterExtractMs };
}

function yardMaterialKit(plan, kit) {
  return materialKitWithRefs(kit, yardMaterialRefs(plan), manifest(kit));
}

function yardMaterialInputs(plan, kit) {
  const site = plan.site || {}, refs = yardMaterialKit(plan, kit).materials, known = manifest(kit);
  // Only yard roles participate: a siding override must not invalidate the
  // yard. Mirror mat/materialSlot's named-or-asset-alias resolution, retaining
  // full refs/manifest metadata so material revisions also invalidate caches.
  const roles = new Set(), slots = [];
  const use = (fallback, value) => {
    if (value) {
      const resolved = resolveSurfaceMaterial(plan, {role:fallback, ref:value, kit}).ref;
      const role = refs[resolved.id] ? resolved.id : Object.keys(refs).find(k => refs[k].asset === resolved.id);
      const ref = refs[role];
      slots.push([value, role, ref, known[ref?.id || ref?.asset || resolved.id]]);
    } else roles.add(fallback);
  };
  const authoredRole = (value, fallback) => kit.materials?.[value] ? value : fallback;
  if (site.lot?.length >= 3) use('lawn');
  for (const pad of site.terraces || []) pad.polygon.forEach((_, edge) => {
    const e = pad.edges?.[edge];
    if (e?.edge !== 'sharp') return;
    if (e.wall) {
      use(retainingWallRole(e.wall.material), e.wall.materials?.face);
      if (e.wall.cap) use('patio_concrete', e.wall.materials?.cap);
    }
    if (e.stair) {
      use('patio_concrete', e.stair.materials?.riser);
      if (e.stair.treads !== false) use('patio_concrete', e.stair.materials?.tread);
    }
    const rail = (e.wall || e.stair)?.rail;
    if (rail) use('black_metal', rail.materials?.rail);
  });
  for (const h of site.hardscape || []) if (h.kind === 'path' || h.polygon?.length >= 3) {
    use(h.material === 'concrete' ? 'patio_concrete' : authoredRole(h.material, 'paving'), h.materials?.surface);
    if (h.kind === 'path' && ['gravel', 'sand'].includes(paverSettings(h)?.joint)) use(paverSettings(h).joint === 'gravel' ? 'base' : 'paver_sand', h.materials?.joint);
    if (h.kind === 'path' && h.edging === 'curb') use('patio_concrete', h.materials?.edging);
  }
  if (site.pool?.polygon?.length >= 3) {
    for (const part of ['interior','waterline','coping']) if (plan.materials?.['pool_'+part])
      use('paving', plan.materials['pool_'+part]);
    if (plan.materials?.water) use('water', plan.materials.water);
    if (site.pool.materials?.water) use('water', site.pool.materials.water);
    if (site.pool.materials?.interior) use('paving', site.pool.materials.interior);
    if (site.pool.materials?.waterline) use('paving', site.pool.materials.waterline);
    if ((site.pool.coping ?? 1) > 0) use(authoredRole(site.pool.material, 'paving'), site.pool.materials?.coping);
    for (const f of site.pool.features || []) if (f.kind === 'spa') {
      use(authoredRole(site.pool.material, 'paving'), f.materials?.coping || site.pool.materials?.coping);
      if (f.materials?.interior || site.pool.materials?.interior) use('paving', f.materials?.interior || site.pool.materials?.interior);
      if (f.materials?.waterline) use('paving', f.materials.waterline);
      if (f.materials?.water) use('water', f.materials.water);
      use('base', f.materials?.wall);
    }
    for (const f of site.pool.features || []) if (f.kind === 'ledge' || f.kind === 'steps')
      for (const part of ['interior','coping']) if (f.materials?.[part]) use('paving', f.materials[part]);
  }
  for (const f of sitePieces(site.fire_pit)) {
    const options = firePitOptions(f);
    use(porchFoundationRole(options.body), f.materials?.body);
    if (options.top !== 'none') use(options.top === 'granite' ? 'granite' : 'patio_concrete', f.materials?.top);
    if (options.fuel !== 'gas') use('counter');
  }
  for(const f of site.fireplaces||[]){
    const {stone,mantel:wood}=fireplaceRoles(kit);
    for(const part of ['surround','upper','outside','mantel','hearth'])if(part!=='mantel'&&part!=='hearth'||f[part])use(part==='mantel'?wood:stone,f.materials?.[part]);
  }
  for (const bed of site.beds || []) if (bed.polygon?.length >= 3) use(authoredRole(bed.material, 'mulch'), bed.materials?.fill);
  for (const edge of site.edges || []) if (edge.polygon?.length >= 3) use(authoredRole(edge.material, 'lawn'), edge.materials?.strip);
  for (const f of sitePieces(site.fence)) if (f.polyline?.length > 1)
    for (const part of ['boards', 'posts', 'rails']) use('fence', f.materials?.[part]);
  return { roles: [...roles].sort().map(role => [role, refs[role], known[refs[role]?.id || refs[role]?.asset]]), slots };
}

export const yardMaterialKey = (plan, kit, tier) => JSON.stringify([tier, yardMaterialInputs(plan, kit)]);

const fields = (value, names) => names.split(' ').map(k => value?.[k]);
const objectFields = 'id kind asset at elevation visible_in scale scale_axes pitch rotation roll tint casts_shadow object_kind emissive emissive_color light_entity mower_entity dock deck_width_m gps_anchor bearing_fix_deg preset height seed model_materials mirror_x mirror_y';
const objectInputs=p=>[...fields(p,objectFields),...(p.host?.piece?.site===true?[p.host,p.offset]:[])];

function yardHostDependents(plan, devices = false) {
  const result=[...(plan.site?.furniture || []),...(devices?plan.site?.devices || []:[])];
  for(const fixture of Object.values(plan.light_fixtures || {}).flat())for(const a of [fixture.anchor,...fixture.anchors || []])if(a?.host?.kind==='piece'&&a.host.site===true){
    const h=a.host;result.push({...fixture,host:{piece:{kind:h.piece_kind,id:h.id,site:true,...(h.segment!==undefined?{segment:h.segment}:{})},at:a.local,normal:a.normal || [0,0,1]}});
  }
  return result.filter(i=>i.host?.piece?.site===true);
}

function yardHostInputs(plan, dependents = yardHostDependents(plan)) {
  const used=new Map();
  for(const item of dependents){
    const ref=item.host.piece,key=pieceHostKey(null,ref),p=sitePieceRecord(plan,ref);
    if(used.has(key))continue;
    let record=p;
    if(p&&ref.kind==='fence')record={...p,polyline:p.polyline.slice(ref.segment,ref.segment+2)};
    if(p&&ref.kind==='pad'&&p.kind==='path'){
      const curved=p.corner==='rounded'||p.smooth,start=Math.max(0,ref.segment-(curved?1:0)),end=ref.segment+(curved?3:2);
      record={...p,points:p.points.slice(start,end),...(p.widths?{widths:p.widths.slice(start,end)}:{})};
    }
    if(p&&ref.kind==='retaining_wall')record={...p,edges:p.edges?.[ref.segment]};
    if(p&&ref.kind==='spa')record=[p,fields(plan.site.pool,'polygon elevation coping')];
    used.set(key,[ref,record]);
  }
  const anchors=dependents.filter(i=>i.anchor||i.anchors).map(i=>[i.id,i.host]);
  return used.size?[...used.values(),...(anchors.length?[anchors]:[])]:[];
}

const lampSeatKey = f => JSON.stringify([pieceHostKey(null, f.host.piece), f.host.at, f.host.normal]);
function yardSeatingPlan(plan, refs) {
  const site=plan.site || {},ids=kind=>new Set(refs.filter(r=>r.kind===kind).map(r=>r.id));
  const filter=(name,kind)=>{const used=ids(kind);return sitePieces(site[name]).filter(p=>used.has(p.id));};
  return {...plan,light_fixtures:{},site:{lot:site.lot,terraces:site.terraces,grade_marks:site.grade_marks,
    hardscape:filter('hardscape','pad'),fence:filter('fence','fence'),fire_pit:filter('fire_pit','fire_pit'),fireplaces:filter('fireplaces','yard_fireplace'),
    pool:refs.some(r=>['pool','spa'].includes(r.kind))?site.pool:null}};
}
function yardSiteInputs(site) {
  return [site.lot, (site.terraces || []).map(p => [p.id, p.polygon, p.height, p.blend,
    ...(p.rise_ft || p.blends ? [p.rise_ft, p.blends] : []),
    (p.edges || []).map(e => [e.edge, e.wall && fields(e.wall, 'material thickness_in above_in top materials cap rail'),
      e.stair && fields(e.stair, 'riser_in tread_in treads above_in materials rail')])]),
    (site.hardscape || []).map(h => [...fields(h, 'id kind polygon points width corner smooth radius edging elevation material materials pavers'),
      ...(h.widths !== undefined || h.width_blend !== undefined ? [h.widths, h.width_blend] : [])]),
    site.pool && fields({...site.pool, ...(site.pool.features ? {features:site.pool.features.map(({drive, ...feature}) => feature)} : {})}, 'id polygon depth coping elevation material materials features'),
    sitePieces(site.fire_pit).map(f => fields(f, 'id shape at radius rotation polygon fuel body top height_in glass entity elevation materials')),
    (site.beds || []).map(b => fields(b, 'id polygon elevation material materials')),
    (site.edges || []).map(e => fields(e, 'id polygon points polyline elevation material materials')),
    sitePieces(site.fence).map(f => fields(f, 'id polyline height elevation materials' + ('type' in f ? ' type' : ''))),
    (site.planting || []).map(p => objectInputs(p)), (site.furniture || []).map(f => objectInputs(f)),
    ...(site.grade_marks?.length ? [site.grade_marks.map(m => fields(m, 'id kind points heights blends'))] : []),
    ...(site.fireplaces?.length ? [site.fireplaces] : [])];
}

// Yard inputs: site.lot; ordered terraces (polygon/height/blend/edges/walls);
// hardscape, pool, fire_pit, beds, edges, fence, planting and furniture records
// (geometry, elevations, material slots, visibility, transforms, tint, shadows,
// lights, presets/seeds and asset refs). The projections above omit authoring
// metadata. yard_rooms are navigation only, not drawn here.
// Building inputs are placement/rotation, base and auto-foundation mode/offset,
// buildingFootprint (levels' elevation/id/outline, or rooms' level/polygon and
// walls' from/to fallback), first level id,
// allPorches' polygon/level/floor and porch rooms' level/state/polygon/floor offset.
// These position furniture on porches; building/porch foundations are drawn by
// buildTwin, not the yard. Terrain holes/skirts read only terraces and the pool.
// Materials: kit.materials with plan.materials overrides for used yard roles,
// slot id/color refs and alias selection; kit.manifest || window.twinManifest
// entries, including any household revisions;
// model refs resolve through kit.furniture and manifest/import metadata (LODs).
// Finally tier and viewing affect tessellation, maps, trees/cards and visibility.
// No building finish, roof, opening, anchor or indoor furnishing is a yard input.
// Equal outlines compare equal. The server can re-derive a porch or footprint outline
// with extra collinear corners and float noise (found in Chromium, 2026-11-13: the first
// edit after a load re-derived a porch and rebuilt the yard). Rounded to 0.01 ft, repeated
// and collinear corners dropped, counter-clockwise, starting at the lowest-leftmost corner.
export function canonicalOutline(points) {
  if (!Array.isArray(points)) return points ?? null;
  const r = v => Math.round(v * 100) / 100;
  const p = points.map(q => [r(q[0]), r(q[1])])
    .filter((q, i, a) => i === 0 || q[0] !== a[i - 1][0] || q[1] !== a[i - 1][1]);
  if (p.length > 1 && p[0][0] === p.at(-1)[0] && p[0][1] === p.at(-1)[1]) p.pop();
  for (let i = 0; p.length > 3 && i < p.length;) {
    const a = p[(i + p.length - 1) % p.length], b = p[i], c = p[(i + 1) % p.length];
    if (Math.abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) < 1e-3) { p.splice(i, 1); i = 0; } else i++;
  }
  if (p.reduce((sum, q, i) => sum + q[0] * p[(i + 1) % p.length][1] - p[(i + 1) % p.length][0] * q[1], 0) < 0) p.reverse();
  const start = p.reduce((m, q, i) => q[1] < p[m][1] || q[1] === p[m][1] && q[0] < p[m][0] ? i : m, 0);
  return [...p.slice(start), ...p.slice(0, start)];
}

const padStairLifts = (plan, pad) => (pad.edges || [])
  .map((e, edge) => e?.edge === 'sharp' && e.stair ? [edge, stairTopLift(plan, pad, edge).inches] : null)
  .filter(Boolean);

export const YARD_PARTS = ['terrain', 'plants', 'fences', 'hardscape', 'pool', 'fire_pits', 'fireplaces', 'retaining_walls', 'furniture', 'grass'];

export function yardPartKeys(plan, kit, tier, { viewing = false, stage = defaultStage(plan), bakeSource = false, modelSource = false, hostFaces = null, modelTier = tier, looks = null, glowPartsByHost = hostedGlowPartsByHost(plan), bakedPlantCards = false, livePlantCards = false, bakedHouse = false } = {}) {
  const cardKind = plantCardKind(tier, {bakedPlantCards, livePlantCards, bakeSource, modelSource});
  const site = plan.site || {};
  // groundAt and slab subdivision read ordered pads, not their wall finishes.
  const grade = (site.terraces || []).map(p => [p.polygon, p.height, p.blend, (p.edges || []).map(e => e.edge),
    ...(p.rise_ft || p.blends ? [p.rise_ft, p.blends] : [])]);
  if (site.grade_marks?.length) grade.push(['grade_marks', site.grade_marks.map(m => fields(m, 'kind points heights blends'))]);
  const spaHoles = (site.pool?.features || []).filter(f => f.kind === 'spa').map(f => f.polygon);
  const own = yardSiteInputs(site);
  const speciesRevisions = plantSpeciesRevisions(plan);
  const mixBeds = (site.beds || []).filter(b => b.plants).map(b => fields(b, 'id polygon elevation height plants'));
  const mixInputs = mixBeds.length ? [mixBeds, plantMixRevisions(plan), bedPlantObstacles(plan)] : [];
  const mixAssets = mixBeds.length ? [...new Set(bedPlantRecords(plan, plantMixMap()).flatMap(r => r.plants.map(p => p.look.asset).filter(Boolean)))] : [];
  const finishes = names => yardMaterialInputs({ ...plan, site: Object.fromEntries(names.map(n => [n, site[n]])) }, kit);
  const key = (...inputs) => JSON.stringify(inputs);
  const ripples = rippleSources(plan);
  const buildings = bakeSource ? null : (plan.buildings || []).map(b => [b.position, b.rotation, b.base, b.foundation?.mode, b.foundation?.offset_ft,
    canonicalOutline(buildingFootprint(b)), b.levels?.[0]?.id, allPorches(b).map(p => [canonicalOutline(p.polygon), p.level, p.floor]),
    (b.rooms || []).filter(r => r.kind === 'porch').map(r => [r.level, r.state, canonicalOutline(r.polygon), r.floor_offset_ft])]);
  const models = bakeSource ? null : [...(site.furniture || []), ...(site.planting || []).filter(p => p.asset?.startsWith('import-'))]
    .map(f => (f.asset || kit.furniture?.[f.kind] || '').replace(/^polyhaven:/, ''));
  const modelFinishes = bakeSource ? null : [...(site.furniture || []), ...(site.planting || []).filter(p => p.asset?.startsWith('import-'))]
    .flatMap(f => modelMaterialInputs((f.asset || kit.furniture?.[f.kind] || '').replace(/^polyhaven:/, ''), f.model_materials, kit));
  const modelGlows = [...(site.furniture || []).map(f => ['furniture',f]),
    ...(site.planting || []).filter(p => p.asset?.startsWith('import-')).map(f => ['planting',f])]
    .map(([kind,f]) => [f.id,hostedGlowParts(plan,{kind,id:f.id},glowPartsByHost)]).filter(([,g]) => g.length);
  const seatedDevices=bakeSource?[]:(site.devices || []).filter(i=>i.host?.piece?.site===true);
  const lookSet = modelTier === 'low' && viewerLooks(looks, kit, tier, {viewing,bakeSource,modelSource,hostFaces});
  const lookInputs = ids => {
    const matches = ids.map(id => [id, lookSet.keyFor(id)]).filter(([,key]) => key);
    return matches.length ? [['looks', matches]] : [];
  };
  const fireplaceLooks = lookSet ? lookInputs((site.fireplaces || []).map(f => `site:${f.id}`)) : [];
  const furnitureLooks = lookSet ? lookInputs([
    ...(site.furniture || []).map(f => `site:${f.id}`),
    ...(site.planting || []).filter(p => p.asset?.startsWith('import-')).map(p => `site:${p.id}`),
    ...(mixBeds.length ? bedPlantRecords(plan, plantMixMap()).flatMap(({bed, plants}) => plants.map(p => bedPlantRefId(bed.id,p.key))) : []),
  ]) : [];
  const bakedGround = bakedHouse && viewing && !bakeSource && !modelSource;
  const groundStage = bakedGround ? bakeStage(plan, stage) : stage;
  return {
    // Seat/check metadata invalidates whole-yard reuse without rebuilding models.
    ...(seatedDevices.length?{host_seats:key(seatedDevices.map(i=>fields(i,'id device host offset state')),yardHostInputs(plan,seatedDevices))}:{}),
    // terrain: tier, lot; ordered grade; sharp-edge wall/stair presence (suppresses
    // earth skirts); pool polygon and spa polygons only; resolved lawn finish.
    // No hardscape/building holes are cut by the current terrain builder.
    // On Baked the ground is the bake's, whatever scenery is shown (showNeighbourhood).
    terrain: key(tier, site.lot, groundStage.centre, groundStage.radius, !!groundStage.neighbourhood, grade, (site.terraces || []).map(p => (p.edges || []).map(e => !!(e.wall || e.stair))),
      site.pool?.polygon, spaHoles, finishes(['lot'])),
    // plants: tier/viewing; ground grade; planting object fields (see
    // objectFields), including preset/height/seed and applyObject appearance.
    plants: bakeSource ? key(null) : key(tier, viewing, grade, own[8],
      ...(Object.keys(speciesRevisions).length ? [speciesRevisions] : []), ...mixInputs,
      ...(cardKind === 'baked' ? ['baked-plants'] : cardKind === 'live' ? ['live-plants'] : [])),
    // fences: tier; ground grade; polyline/height/elevation/type and boards/posts/
    // rails slots; resolved fence role/slot refs, aliases and manifest revisions.
    fences: key(tier, grade, own[7], finishes(['fence'])),
    // hardscape: tier; ground grade; pool polygon/spa holes; hardscape kind/
    // polygon/points/width/widths/width_blend/corner/smooth/radius/edging/elevation/material/slots;
    // beds polygon/elevation/material/fill; edges polygon/elevation/material/
    // strip (points/polyline are blades only); all resolved surface finishes.
    hardscape: key(tier, grade, site.pool?.polygon, spaHoles, own[2], own[5],
      (site.edges || []).map(e => fields(e, 'id polygon elevation material materials')), finishes(['hardscape', 'beds', 'edges'])),
    // pool: tier; ground grade; polygon/depth/coping/elevation/material/slots;
    // features kind/polygon/depth_in/bench_in/bench_width_in/treads/entry_edge/mode/raise_in/spillover/
    // materials, including spa coping/interior/wall inheritance and revisions.
    pool: key(tier, grade, own[3], finishes(['pool']), ...(ripples.length ? [ripples] : []),
      ...(!bakeSource && waterDrives(plan).length ? [waterDrives(plan).map(row => row.bodyId).sort()] : [])),
    // fire_pits: tier; ground grade; id/shape/at/radius/rotation/polygon/fuel/
    // body/top/height_in/glass/entity/elevation/materials; resolved finishes.
    fire_pits: key(tier, grade, own[4], finishes(['fire_pit'])),
    fireplaces: site.fireplaces?.some(fp=>!['ghost','proposal'].includes(fp.state)) ? key(tier,grade,site.fireplaces,finishes(['fireplaces']),site.fireplaces.filter(f=>f.model).map(f=>[modelAssetKey(f.model,kit),modelMaterialInputs(f.model,f.model_materials,kit)]), ...fireplaceLooks) : key('none'),
    // retaining_walls: tier; ordered grade; wall/cap/stair/rail dimensions,
    // styles and material slots; resolved stair top lifts (manual or Auto from
    // touching hardscape); resolved pad-edge finishes.
    retaining_walls: key(tier, own[1], ...(site.grade_marks?.length ? [grade] : []), (site.terraces || []).flatMap((pad, index) =>
      padStairLifts(plan, pad).map(([edge, inches]) => [pad.id || String(index), edge, inches])), finishes(['terraces'])),
    // furniture: tier/viewing; ground grade; furniture objectFields and imported
    // planting objectFields; resolved asset or kit.furniture[kind], model metadata/
    // LODs; building position/rotation/base/foundation mode+offset, canonical
    // footprint (lowest level or room/wall fallback), first level id, allPorches
    // polygon/level/floor (including alias dedup), porch room level/state/polygon/
    // floor_offset_ft. These place models on porches, never shape lawn.
    furniture: bakeSource ? key(null) : key(tier, viewing, grade, own[9], (site.planting || []).filter(p => p.asset?.startsWith('import-')).map(p => objectInputs(p)),
      ...yardHostInputs(plan),
      buildings, models.map(id => [id, modelAssetKey(id, kit)]), ...(modelFinishes.length ? [modelFinishes] : []),
      ...(modelGlows.length ? [modelGlows] : []), ...mixInputs,
      ...(mixAssets.length ? [mixAssets.map(id => [id, modelAssetKey(id, kit)])] : []), ...furnitureLooks),
    // Field positions come from the GPU lattice and lawn texture. Density and
    // seed and distance radii update the retained field (no yard/raster rebuild);
    // lot/grade/cover geometry, lawn identity
    // and species/clump geometry stay in the key.
    grass: (() => {
      if (bakeSource || !TIERS[tier].lawnBlades) return key(null);
      const look = resolvedLook('lawn', site.look?.lawn);
      const species = grassSpecies(look.type), blades = coverageBlades(species, widthGain(species, lawnWidthMm(look)));
      const defaultSpecies = grassSpecies(), defaultBlades = coverageBlades(defaultSpecies, widthGain(defaultSpecies, lawnWidthMm({})));
      const shapeLook = clumpTriangles(species, blades) !== clumpTriangles(defaultSpecies, defaultBlades) ? [[look.type, blades]] : [];
      return key(tier, grade, site.lot, grassCovers(plan, canonicalOutline), finishes(['lot']),
        TIERS[tier].edgeGrass ? (site.edges || []).map(e => e.polygon || e.points || e.polyline || []) : null, ...shapeLook);
    })(),
  };
}

// The whole-yard fast path is precisely the union of the part keys.
export const yardKey = (plan, kit, tier, options) => JSON.stringify(yardPartKeys(plan, kit, tier, options));

const neutralHandoffs = new WeakMap();
const bedCardReads = new WeakMap();
// The requested kind also identifies a failed live surface capture: a plain-looking
// fallback stays in its live request slot, without rebaking or impersonating Baked.
export const plantCardKind = (tier, {bakedPlantCards = false, livePlantCards = false, bakeSource = false, modelSource = false} = {}) =>
  bakeSource || modelSource ? 'plain' : bakedPlantCards ? 'baked' : livePlantCards ? 'live' : 'plain';
export const plantCardKey = (look, seed, kind = 'plain') => 'plant_card:' + JSON.stringify([look.key, seed,
  ...(look.seasonKind === plantSeason(look.preset, undefined, look.season) ? [] : [look.seasonKind]),
  ...(kind === 'baked' ? ['baked-surface'] : kind === 'live' ? ['live-surface'] : [])]);
function cachedPlantCard(cache, look, seed, kind = 'plain') {
  const key=plantCardKey(look,seed,kind), oldKey='plant_card:'+look.key;
  if(cache.has(key))return cache.get(key);
  if(kind !== 'plain')return null;
  // Accept material maps supplied by older callers, retaining one owner entry.
  const old=cache.get(oldKey);
  if(old && !old.userData.plantSurfaceMap && !old.userData.plantCaster && !old.userData.plantCardLive &&
      (old.userData.cardSeed===undefined || old.userData.cardSeed===seed)){
    cache.delete(oldKey);cache.set(key,old);return old;
  }
  return null;
}
const yieldMacrotask = () => new Promise(resolve => setTimeout(resolve, 0));
function yardOwner(object, fallback) {
  while (object.parent && object.name !== 'yard') object = object.parent;
  return object.name === 'yard' ? object : fallback;
}

// All lazy beds/builds share one offscreen context. Keep it through a task turn
// so a completed look can enqueue the next look before the queue goes idle.
const lazyPlantBakes = [];
let lazyPlantBaking = false;
function queuePlantBake(bake) {
  const result = new Promise((resolve, reject) => lazyPlantBakes.push({bake, resolve, reject}));
  if (!lazyPlantBaking) {
    lazyPlantBaking = true;
    queueMicrotask(async () => {
      let renderer;
      try {
        renderer = new THREE.WebGLRenderer({alpha: true, antialias: true, preserveDrawingBuffer: true});
        while (lazyPlantBakes.length) {
          const job = lazyPlantBakes.shift();
          try { job.resolve(await job.bake(renderer)); } catch (error) { job.reject(error); }
          if (!lazyPlantBakes.length) await new Promise(resolve => setTimeout(resolve, 0));
        }
      } catch (error) {
        for (const job of lazyPlantBakes.splice(0)) job.reject(error);
      } finally {
        if (renderer) { renderer.dispose(); renderer.forceContextLoss(); }
        lazyPlantBaking = false;
      }
    });
  }
  return result;
}

// A build that fails is dropped by its caller and never disposed: it borrows parts and materials from the shown
// yard. Its lamp records are its own, so they let go here, and a model that arrives later writes none. Its model
// requests may never be answered: a closed or failed yard stops waiting for them, or they would keep it whole.
export async function buildYard(plan, kit, tier, options = {}) {
  // No lights are read from the bake's own yard copies.
  const lamps = options.bakeSource || options.modelSource ? null : new LampRecords(), waits = [];
  if (options.bakeSource && !options.seatingRefs) options = {...options, stage: bakeStage(plan, options.stage)};
  try { return await buildYardParts(plan, kit, tier, lamps, waits, options); }
  catch (error) { lamps?.dispose(); for (const wait of waits) wait.abort(); throw error; }
}
// The requests of one group end with it. An unchanged bed moves on to the next yard, and still waits there.
function waitWith(group, waits, onDispose = () => {}) {
  const wait = new AbortController(); waits.push(wait);
  Object.defineProperty(group.userData, 'onDispose', {value: () => { onDispose(); wait.abort(); }});
  return wait.signal;
}

async function buildYardParts(plan, kit, tier, lamps, waits, { viewing = false, materials = null, timing = null, previous = null, stage = defaultStage(plan), skyCover = createSkyCover(plan), bakeSource = false, modelSource = false, modelTier = tier, hostFaces = null, looks = null, seatingRefs = null, notify = () => {}, renderer = null, compileAsync = null, canPrebake = () => true, drawPlantCards = () => true, bakedPlantCards = false, livePlantCards = false, bakedHouse = false, onFireplaceModelLoaded = () => {} } = {}) {
  livePlantCards = livePlantCards && !!renderer; // The surface picture needs the main renderer.
  const cardKind = plantCardKind(tier, {bakedPlantCards, livePlantCards, bakeSource, modelSource});
  const cardTag = cardKind === 'baked' ? ':baked' : cardKind === 'live' ? ':live' : '';
  const lookSet = modelTier === 'low' ? viewerLooks(looks, kit, tier, {viewing,bakeSource,modelSource,hostFaces}) : null;
  const glowPartsByHost = hostedGlowPartsByHost(plan);
  const root = new THREE.Group(); root.name = 'yard';
  Object.defineProperty(root.userData, 'notify', {value: notify});
  if (lamps) bindLampRecords(root, lamps);
  let outsideReceivers;
  const signal = waitWith(root, waits, () => {
    lamps?.dispose();
    if (outsideReceivers) {
      disposeObject(outsideReceivers, {keepMaterials: new Set(mats.values())});
      outsideReceivers.removeFromParent();
      outsideReceivers = null;
    }
  });
  const bakePool = renderer ? cardBakePool(renderer) : null;
  let bakePoolHeld = false;
  if (bakePool) { bakePool.users.add(root); bakePoolHeld = true; }
  const releaseBakePool = () => {
    if (!bakePool || !bakePoolHeld) return;
    bakePoolHeld = false;
    if (bakePool.users.delete(root) && !bakePool.users.size) releaseCardBakeMaterials(renderer);
  };
  const variants = new Set();
  const useVariant = variant => { variants.add(variant); variant.users.add(root); };
  Object.defineProperty(root.userData, 'waterSurfaces', { value: [], writable: true });
  const overdue = new Set(); // furniture models this yard still waits for
  Object.defineProperty(root.userData, 'overdueModels', { value: overdue });
  const bakedGround = bakedHouse && viewing && !bakeSource && !modelSource;
  const groundStage = bakedGround ? bakeStage(plan, stage) : stage;
  const keyOptions = {viewing, stage, bakeSource, modelSource, glowPartsByHost, looks:lookSet, bakedPlantCards, livePlantCards, bakedHouse};
  const keys = yardPartKeys(plan, kit, tier, keyOptions), reused = new Map();
  const plantPlacements = [];
  let grassCommit = null, pendingJointMesh = null, lampSeats = null;
  const site = plan.site || {};
  const DELETED_MAT = Symbol('deleted');
  const targetMaterials = materials && materials !== previous?.userData.materials ? materials : null;
  const backingMats = targetMaterials || new Map(materials || previous?.userData.materials || []);
  const borrowedMaterials = expandKeepMaterials([
    ...(materials ? materials.values() : []),
    ...(previous?.userData.materials ? previous.userData.materials.values() : []),
  ]);
  const writtenMaterials = new Map();
  const writtenKeys = new Map();
  let trackingMats = true;
  const mats = new Proxy(backingMats, {
    get(target, prop, receiver) {
      if (prop === 'set') {
        return (key, value) => {
          if (trackingMats) {
            if (!writtenKeys.has(key)) {
              const existed = target.has(key);
              writtenKeys.set(key, { existed, prev: existed ? target.get(key) : undefined, value });
            } else {
              writtenKeys.get(key).value = value;
            }
            if (value) {
              let keys = writtenMaterials.get(value);
              if (!keys) { keys = []; writtenMaterials.set(value, keys); }
              keys.push(key);
            }
          }
          target.set(key, value);
          return receiver;
        };
      }
      if (prop === 'delete') {
        return key => {
          if (trackingMats) {
            if (!writtenKeys.has(key) && target.has(key)) {
              writtenKeys.set(key, { existed: true, prev: target.get(key), value: DELETED_MAT });
            } else if (writtenKeys.has(key)) {
              writtenKeys.get(key).value = DELETED_MAT;
            }
          }
          return target.delete(key);
        };
      }
      const value = Reflect.get(target, prop, target);
      return typeof value === 'function' ? value.bind(target) : value;
    },
  });
  const prevNeutral = !bakeSource && !modelSource ? (previous?.userData.bakeNeutral || null) : null;
  let neutralGroup = null, neutralAdopted = false, neutralReleased = false, collectOutsideReceivers;
  let activeScratch = null, pendingSimulations = null;
  const cleanupRejected = () => {
    trackingMats = false;
    releaseBakePool();
    for (const variant of variants) {
      variant.users.delete(root);
      if (!variant.users.size) variant.dispose();
    }
    variants.clear();
    if (pendingSimulations) {
      for (const sim of pendingSimulations.values()) sim.dispose();
      pendingSimulations = null;
    }
    if (targetMaterials) {
      for (const [key, rec] of writtenKeys) {
        const stillOurs = rec.value === DELETED_MAT
          ? !targetMaterials.has(key)
          : (targetMaterials.has(key) && targetMaterials.get(key) === rec.value);
        if (!stillOurs) continue;
        if (rec.existed) targetMaterials.set(key, rec.prev);
        else targetMaterials.delete(key);
      }
    }
    const keepMaterials = expandKeepMaterials([
      ...borrowedMaterials,
      ...(materials ? materials.values() : []),
      ...(previous?.userData.materials ? previous.userData.materials.values() : []),
    ]);
    const materialTextures = m => [
      ...Object.values(m).filter(v => v?.isTexture),
      ...[m.userData?.plantSurfaceMap].filter(v => v?.isTexture),
    ];
    const keptCasters = new Set([...keepMaterials].map(m => m.userData?.plantCaster).filter(Boolean));
    const keptTextures = new Set([...keepMaterials].flatMap(materialTextures));
    const disposedMaterials = new Set();
    const castersToDispose = new Set();
    const texturesToDispose = new Set();
    for (const [material, keys] of writtenMaterials) {
      if (keepMaterials.has(material) || disposedMaterials.has(material)) continue;
      disposedMaterials.add(material);
      material.dispose();
      const caster = material.userData?.plantCaster;
      if (caster && !keptCasters.has(caster)) castersToDispose.add(caster);
      const isSharedTex = keys.some(k => k.startsWith('tree:') || k.startsWith('model:plant:'));
      if (!isSharedTex && !material.userData?.borrowedMaps) {
        for (const t of materialTextures(material)) if (!keptTextures.has(t)) texturesToDispose.add(t);
      }
    }
    texturesToDispose.forEach(t => t.dispose());
    castersToDispose.forEach(c => c.dispose());
    if (outsideReceivers) {
      const dead = outsideReceivers;
      outsideReceivers = null;
      disposeObject(dead, { keepMaterials, skipMaterials: disposedMaterials });
      dead.removeFromParent();
    }
    if (pendingJointMesh) {
      const dead = pendingJointMesh;
      pendingJointMesh = null;
      disposeObject(dead, { keepMaterials, skipMaterials: disposedMaterials });
    }
    if (activeScratch) {
      const dead = activeScratch;
      activeScratch = null;
      disposeObject(dead, { keepMaterials, skipMaterials: disposedMaterials });
    }
    disposeObject(root, { keepMaterials, skipMaterials: disposedMaterials });
    if (neutralGroup && !neutralReleased) {
      neutralReleased = true;
      const keepNeutral = new Set(keepMaterials);
      const retainLiveNeutral = source => {
        const seen = new Set();
        while (source && neutralHandoffs.has(source) && !seen.has(source)) {
          seen.add(source);
          source = neutralHandoffs.get(source);
        }
        if (!source || seen.has(source) || source.userData.disposed) return;
        for (const m of expandKeepMaterials(source.userData.materials?.values())) keepNeutral.add(m);
        source.traverse(o => { for (const m of o.material ? [].concat(o.material) : []) for (const dep of expandKeepMaterials([m])) keepNeutral.add(dep); });
      };
      retainLiveNeutral(prevNeutral);
      const disposedNeutral = neutralGroup.userData.releasePlants?.(keepNeutral);
      disposeObject(neutralGroup, { keepMaterials: keepNeutral, skipMaterials: disposedNeutral });
      neutralGroup = null;
    }
  };
  try {
  const grassSubKeys = (() => {
    if (bakeSource || !TIERS[tier].lawnBlades) return { field: null, edge: null, joint: null };
    const grade = (site.terraces || []).map(p => [p.polygon, p.height, p.blend, (p.edges || []).map(e => e.edge),
      ...(p.rise_ft || p.blends ? [p.rise_ft, p.blends] : [])]);
    if (site.grade_marks?.length) grade.push(['grade_marks', site.grade_marks.map(m => fields(m, 'kind points heights blends'))]);
    const lotBox = site.lot?.length >= 3 ? [
      Math.min(...site.lot.map(p => p[0])), Math.min(...site.lot.map(p => p[1])),
      Math.max(...site.lot.map(p => p[0])), Math.max(...site.lot.map(p => p[1])),
    ] : null;
    const look = resolvedLook('lawn', site.look?.lawn);
    const species = grassSpecies(look.type), blades = coverageBlades(species, widthGain(species, lawnWidthMm(look)));
    const defaultSpecies = grassSpecies(), defaultBlades = coverageBlades(defaultSpecies, widthGain(defaultSpecies, lawnWidthMm({})));
    const shapeLook = clumpTriangles(species, blades) !== clumpTriangles(defaultSpecies, defaultBlades) ? [[look.type, blades]] : [];
    const lotFinish = yardMaterialInputs({ ...plan, site: { lot: site.lot } }, kit);
    const hasPaverJoints = (site.hardscape || []).some(h => h.kind === 'path' && paverSettings(h)?.joint === 'grass');
    return {
      field: lotBox ? JSON.stringify([tier, lotBox, lotFinish, ...shapeLook]) : null,
      edge: JSON.stringify([tier, viewing, grade, TIERS[tier].edgeGrass ? (site.edges || []).map(e => e.polygon || e.points || e.polyline || []) : null]),
      joint: hasPaverJoints ? JSON.stringify([tier, viewing, grade, site.lot, grassCovers(plan, canonicalOutline), ...shapeLook]) : 'none',
    };
  })();
  const padParts = (site.terraces || []).some(p => p.edges?.some(e => e.stair || e.wall?.cap || e.wall?.rail));
  const padKeys = {};
  const spas = (site.pool?.features || []).filter(f => f.kind === 'spa').map(f => f.polygon);
  root.userData.materials = mats;
  const surface = (poly, z0, z1 = z0, holes = []) => {
    if (z0 === z1) return terrainGeometry(plan, poly, tier, { holes, offset: z0 });
    return terrainSlabGeometry(plan, poly, tier, z0, z1, holes);
  };
  const materialKit = yardMaterialKit(plan, kit);
  const yardRef = (role, ref = null, parents = []) => resolveSurfaceMaterial(plan, {role, ref, parents, kit}).ref;
  const mat = (role, slot = null) => {
    if (slot) return materialSlot(yardRef(role, slot), role, materialKit, tier, mats, mat);
    if (role === 'black_metal' && !materialKit.materials[role]) return plain('black_metal', '#1b1c1e', { roughness: .42 });
    const sourceRole = role === 'terrain_lawn' ? 'lawn' : role;
    const key = materialKey(materialKit.materials[sourceRole] || {}, role, tier, manifest(materialKit));
    if (!mats.has(key)) mats.set(key, kitMaterial(sourceRole, materialKit, tier));
    if (sourceRole === 'lawn' && grassLawn(materialKit)) {
      const m = mats.get(key);
      m.userData.seasonLawn = true;
      if (!bakeSource && TIERS[tier].lawnBlades) installGroundLawnMaterial(m, site.look?.lawn);
    }
    return mats.get(key);
  };
  const modelKit = modelMaterialKit(materialKit, tier, mats, mat);
  // A random-offset material shifts each surface's base uv by its piece id (server
  // plans give every site piece one); a surface without an id is drawn as made.
  const uvParts = [];
  const surfaceMesh = (group, geometry, material, seed, owner = null, ref = null, part = '') => {
    const offset = (ref || yardRef(material.name)).uv;
    if (offset) uvParts.push({geometry, material, seed, offset, key:JSON.stringify([owner?.pieceId || seed, part || material.name, offset])});
    else offsetSurfaceUvs(geometry, material, seed);
    const mesh = addMesh(group, geometry, material);
    if (owner) Object.assign(mesh.userData, owner);
    if (part) mesh.userData.bakePart = part;
    return mesh;
  };
  const seedOf = (piece, ...rest) => piece?.id ? [piece.id, ...rest].join(':') : null;
  // Wet hard ground receivers (paving/patio/walks/driveway, pool/spa coping,
  // wall caps, stair treads) bind to the yard reflection probe on
  // medium/high/max tiers. Never alters low tier, bakeSource, lawn, roofs, walls or water.
  const groundMat = source => {
    if (tier === 'low' || bakeSource) return source;
    if (!source || source.userData.underwater || source.userData.waterSurface || source.userData.seasonLawn ||
        source.name === 'lawn' || source.userData.materialRole === 'lawn' || source.name === 'roof' || source.userData.materialRole === 'roof') return source;
    const key = 'reflection-ground:' + source.uuid;
    if (!mats.has(key)) {
      const target = source.clone();
      target.onBeforeCompile = source.onBeforeCompile;
      target.customProgramCacheKey = source.customProgramCacheKey;
      reflectionMaterial(target, 'ground', 'yard');
      const sync = () => { for (const m of target.userData.reflection.materials) copyMaterialParams(source, m); };
      source.addEventListener('materialparamschange', sync);
      target.addEventListener('dispose', () => source.removeEventListener('materialparamschange', sync));
      target.userData.ready = Promise.resolve(source.userData.ready).then(sync);
      mats.set(key, target);
    }
    return mats.get(key);
  };
  const plain = (name, color, extra = {}) => {
    if (!mats.has(name)) mats.set(name, extra.fireShader ? fireFlameMaterial() : new THREE.MeshStandardMaterial({ name, color, roughness: 0.85, ...extra }));
    return mats.get(name);
  };
  const poolFinish = (part, ref = null, parents = []) => {
    const role = 'pool_' + part, copingRole = kit.materials?.[site.pool?.material] ? site.pool.material : 'paving';
    const resolution = resolveSurfaceMaterial(plan, {role, ref, parents, kit,
      fallback:part === 'coping' ? resolveSurfaceMaterial(plan, {role:copingRole,kit}) : null,
      defaultRef:{id:role}});
    const resolved = resolution.ref;
    let material;
    if (resolved.id === 'pool_interior' || resolved.id === 'pool_waterline') {
      const tile = part === 'interior', name = tile ? 'pool tile' : 'waterline tile';
      const base = plain(name, tile ? '#5fa8c4' : '#2f6f96', {roughness:tile ? .35 : .25});
      if (resolved.color) {
        const key = JSON.stringify(['pool-tint',name,resolved.color]);
        if (!mats.has(key)) { const tinted = base.clone(); tinted.color.set(resolved.color); mats.set(key,tinted); }
        material = mats.get(key);
      } else material = base;
    } else material = mat(part === 'coping' ? copingRole : 'paving', resolved);
    return {material, ref:resolved, source:resolution.source};
  };
  const part = name => editSpan(timing, 'yard_' + name);
  if (timing) for (const name of ['terrain', 'grass', 'plants', 'fences', 'hardscape', 'pool', 'fire_pits', 'retaining_walls', 'cards', 'batch', 'models', 'furniture', 'materials']) timing['yard_' + name] = 0;
  const pool = site.pool?.polygon;
  const inside = insideRing;
  // Query the owning ground function with a unit-height pad to get its exact
  // influence, including blend bands and sharp-edge taper, even at height zero.
  const visibilityPads = viewing ? [] : [...(site.terraces || [])].reverse().map(pad => ({pad,
    unit: {site:{terraces:[{...pad,height:1,rise_ft:undefined}]}}}));
  const padAt = (x, y) => visibilityPads.find(({unit}) => groundAt(unit, x, y) > 0)?.pad;
  // A spa is a hole in paving only where it reaches into that paving. A spa inside the pool is
  // not: its hole would stand a ring of slab edge on the pool wall, in the same plane as the tile.
  const spasIn = poly => yardPavingHoles(site, poly);
  const groundDisc = () => Array.from({length:128}, (_, i) => {
    const angle = i * Math.PI / 64;
    return [groundStage.centre[0] + groundStage.radius * 1.4 * Math.cos(angle), -groundStage.centre[1] + groundStage.radius * 1.4 * Math.sin(angle)];
  });
  const builders = {
    terrain: async group => {
      const stopTerrain = part('terrain');
      if (site.lot?.length >= 3) {
        // Actual lawn material; no procedural canvas noise or substitute blobs.
        const pool = site.pool?.polygon;
        // Continue the terrain below the lot edge without covering the sunken pool.
        // The distant continuation is flat and cheap. The lot and its blend bands
        // are the sampled surface; don't put a flat sheet through descending pads.
        const [x0,y0,x1,y1] = yardRect(plan);
        const terrainOutline = [[x0,y0],[x1,y0],[x1,y1],[x0,y1]];
        const disc = groundDisc();
        // Subtract the sampled rectangle as disjoint convex pieces. This also
        // handles a small user radius crossing it, without invalid shape holes
        // or a flat sheet covering descending pads and sunken pools.
        let rest = disc;
        for (let i = 0; i < 4 && rest.length; i++) {
          const a = terrainOutline[i], b = terrainOutline[(i+1)%4], outside = clipHalf(rest, a, b, -1);
          if (outside.length && (!stage.neighbourhood || bakedGround)) {
            const skirt = surfaceMesh(group, polygon(outside, -.06, -.06), mat('lawn'), null, null, yardRef('lawn'), 'lawn');
            skirt.userData.terrain = true;
            skirt.userData.distantGround = true;
          }
          rest = clipHalf(rest, a, b, 1);
        }
        const terrain = new THREE.Group(); terrain.userData.viewingWalls = 'terrain'; group.add(terrain);
        const lawn = mat('terrain_lawn');
        // Same kit role, same texture. Vertex colours are always enabled; Grade
        // changes the buffer, never a material define or shader program.
        lawn.vertexColors = true; lawn.side = THREE.DoubleSide;
        const mesh = surfaceMesh(terrain, terrainGeometry(plan, rest, tier, { holes: [...(pool ? [pool] : []), ...spas], offset: -.04, skirts: true }), lawn, null, null, yardRef('lawn'), 'lawn');
        if (!viewing && (site.terraces?.length || site.grade_marks?.length)) {
          // Pads share the sampled terrain, not independent overlay slabs.
          // Give each triangle to the last pad influencing its centroid. Separate
          // vertices let hiding one range leave every neighbouring face intact.
          // Keep ordinary editor/viewer geometry byte-identical. Expand shared
          // vertices only while hiding a pad; the view restores the original.
          mesh.userData.visibilityGeometry = isHidden => {
          if (!visibilityPads.some(({pad}) => isHidden({pieceId:pad.id,kind:'pad'}))) return null;
          const geometry = mesh.geometry.index ? mesh.geometry.toNonIndexed() : mesh.geometry.clone();
          const p = geometry.attributes.position, ranges = [];
          for (let start = 0; start < p.count; start += 3) {
            const point = [0, 0];
            for (let j = 0; j < 3; j++) { point[0] += p.getX(start + j) / 3; point[1] -= p.getZ(start + j) / 3; }
            const pad = padAt(...point);
            const pieceId = pad?.id, last = ranges.at(-1);
            if (last && last.pieceId === pieceId) last.count += 3;
            else ranges.push({ start, count: 3, kind: pad ? 'pad' : undefined, pieceId });
          }
          geometry.userData.snapRanges = ranges;
          return geometry;
          };
        }
        mesh.userData.terrain = true;
        // Grade's vertex colours already keep this grid out of static merging.
        // Keep the exclusion explicit if a future merge path accepts colours.
        mesh.geometry.userData.bakeExcluded = true;
        // Yard lights bake onto the ground (user, 2026-11-13): the atlas charts it top-down.
        mesh.geometry.userData.bakeHeightfield = true;
        mesh.geometry.userData.bakeTerrainStep = tier === 'low' ? 2 : 1;
        tintGrade(mesh.geometry, false);
      }
      stopTerrain();
    },
    retaining_walls: async group => {
      const stopWalls = part('retaining_walls');
      for (const [index, pad] of (site.terraces || []).entries()) {
        if(seatingRefs&&!seatingRefs.some(r=>r.kind==='retaining_wall'&&r.id===pad.id))continue;
        const id = pad.id || String(index), target = padParts ? new THREE.Group() : group;
        if (padParts) {
          const keyPlan = { ...plan, site: { terraces: [pad] } };
          const grade = (site.terraces || []).map(p => [p.polygon, p.height, p.blend, p.edges?.map(e => e.edge),
            ...(p.rise_ft || p.blends ? [p.rise_ft, p.blends] : [])]);
          if (site.grade_marks?.length) grade.push(['grade_marks', site.grade_marks.map(m => fields(m, 'kind points heights blends'))]);
          padKeys[id] = JSON.stringify([tier, grade, yardSiteInputs(keyPlan.site)[1], padStairLifts(plan, pad), yardMaterialInputs(keyPlan, kit)]);
          if (previous?.userData.padEdgeKeys?.[id] === padKeys[id]) {
            reused.set('pad:' + id, previous.children.filter(o => o.userData.padEdgeId === id));
            continue;
          }
        }
        pad.polygon.forEach((_, edge) => {
          if(seatingRefs&&!seatingRefs.some(r=>r.kind==='retaining_wall'&&r.id===pad.id&&r.segment===edge))return;
          if (pad.edges?.[edge]?.edge !== 'sharp') return;
          const wall = pad.edges[edge].wall;
          if (wall) surfaceMesh(target, retainingWallGeometry(plan, pad, edge), mat(retainingWallRole(wall.material), wall.materials?.face), seedOf(pad, 'walls'), {kind:'retaining_wall', pieceId:pad.id}, yardRef(retainingWallRole(wall.material), wall.materials?.face), `edge:${edge}:face`);
          buildPadEdge(plan, pad, edge, (geometry, part, role, slot) => {
            const m = mat(role, slot);
            return surfaceMesh(target, geometry, part === 'cap' || part === 'tread' ? groundMat(m, geometry) : m,
              seedOf(pad, 'walls'), {kind:'retaining_wall', pieceId:pad.id}, yardRef(role, slot), `edge:${edge}:${part}`);
          });
        });
        if (padParts) {
          offsetSurfaceUvParts(uvParts.splice(0));
          mergeStatic(target);
          for (const child of [...target.children]) { child.userData.padEdgeId = id; group.add(child); }
        }
      }
      stopWalls();
    },
    hardscape: async group => {
      const stopHardscape = part('hardscape');
      for (const h of site.hardscape || []) if (h.kind === 'path' || h.polygon?.length >= 3) {
        const owner = {kind:'hardscape', pieceId:h.id};
        const role = h.material === 'concrete' ? 'patio_concrete' : kit.materials?.[h.material] ? h.material : 'paving';
        if (h.kind === 'path') {
          const layout = yardPaverLayout(h), e = h.elevation || 0, joint = paverSettings(h)?.joint;
          if (layout) {
            // The part survives material batching in snapRanges, so the stones stay findable.
            // No random uv offset: each stone carries exactly one tile of its material.
            const stone = mat(role, h.materials?.surface);
            const geo = paverGeometry(plan, h, layout, stone.userData.tileFt);
            surfaceMesh(group, geo, groundMat(stone, geo), null, {...owner, part:'pavers'}, yardRef(role,h.materials?.surface), 'surface');
            if (joint === 'gravel' || joint === 'sand') {
              const fill = h.materials?.joint ? mat(joint === 'gravel' ? 'base' : 'paver_sand', h.materials.joint)
                : joint === 'gravel' ? mat('base') : plain('paver_sand', '#cdb994', {roughness:.95});
              for (const poly of pathSurfacePolygons(h)) surfaceMesh(group, surface(poly, e, e+PAVER_JOINT_TOP_FT), fill, seedOf(h, 'joint'), owner, yardRef(joint === 'gravel' ? 'base' : 'paver_sand',h.materials?.joint), 'joint');
            }
          } else {
            // Swept pieces retain user-drawn crossings without even/odd cancellation.
            const base = mat(role, h.materials?.surface);
            for (const poly of pathSurfacePolygons(h)) {
              const geo = surface(poly, h.elevation || 0, HARDSCAPE_SLAB_TOP_FT + (h.elevation || 0), spasIn(poly));
              surfaceMesh(group, geo, groundMat(base, geo), seedOf(h), owner, yardRef(role,h.materials?.surface), 'surface');
            }
          }
          if (h.edging === 'curb') {
            const inner = pathBoundaries(h), outer = pathBoundaries(h, PATH_CURB_WIDTH_FT);
            const curbBase = mat('patio_concrete', h.materials?.edging);
            for (const side of ['left', 'right']) for (let i = 1; i < inner[side].length; i++) {
              const poly = [inner[side][i - 1], inner[side][i], outer[side][i], outer[side][i - 1]];
              // Both offsets have the same mitre/bevel topology.
              const geo = surface(poly, HARDSCAPE_SLAB_TOP_FT + (h.elevation || 0), PATH_CURB_TOP_FT + (h.elevation || 0), spasIn(poly));
              const curb = surfaceMesh(group, geo, groundMat(curbBase, geo), seedOf(h, 'curb', side), owner, yardRef('patio_concrete',h.materials?.edging), 'curb:'+side);
              curb.geometry.userData.pathCurb = true;
            }
          }
          continue;
        }
        const holes = yardPavingHoles(site, h.polygon, true);
        const geo = surface(h.polygon, h.elevation || 0, HARDSCAPE_SLAB_TOP_FT + (h.elevation || 0), holes);
        surfaceMesh(group, geo, groundMat(mat(role, h.materials?.surface), geo), seedOf(h), owner, yardRef(role,h.materials?.surface), 'surface');
      }
      stopHardscape();
      const stopBeds = part('hardscape');
      for (const bed of site.beds || []) if (bed.polygon?.length >= 3) {
        const role = kit.materials?.[bed.material] ? bed.material : 'mulch';
        surfaceMesh(group, surface(bed.polygon, bed.elevation || 0, BED_SLAB_TOP_FT + (bed.elevation || 0)), mat(role, bed.materials?.fill), seedOf(bed), {kind:'bed', pieceId:bed.id}, yardRef(role,bed.materials?.fill), 'fill');
      }
      for (const edge of site.edges || []) if (edge.polygon?.length >= 3) {
        // Edge planting remains a closed border. Give its ground strip the same
        // authored finish on every tier; High also keeps the existing grass blades.
        for (const poly of pathSurfacePolygons({ points: [...edge.polygon, edge.polygon[0]], width: EDGE_STRIP_WIDTH_FT }))
          surfaceMesh(group, surface(poly, edge.elevation || 0, EDGE_SLAB_TOP_FT + (edge.elevation || 0)), mat(kit.materials?.[edge.material] ? edge.material : 'lawn', edge.materials?.strip), seedOf(edge), {kind:'edge', pieceId:edge.id}, yardRef(kit.materials?.[edge.material] ? edge.material : 'lawn',edge.materials?.strip), 'strip');
      }
      stopBeds();
    },
    pool: async group => {
      const stopPool = part('pool');
      if (pool?.length >= 3) {
        const owner = {kind:'pool', pieceId:site.pool.id || 'pool:0'};
        const poolMesh = (geometry, material, seed, ref = null, part = '') => surfaceMesh(group, geometry, material, seed, owner, ref, part);
        const d = site.pool.depth ?? 5, coping = site.pool.coping ?? 1;
        const poolHeight = poolDatum(plan, site.pool);
        const poolSurface = (poly, z0, z1 = z0, holes = []) => spas.length
          ? cutSurface(poly, spas, poolHeight + z0, poolHeight + z1, holes)
          : polygon(poly, poolHeight + z0, poolHeight + z1, holes);
        const interior = poolFinish('interior', site.pool.materials?.interior);
        const cap = poolFinish('coping', site.pool.materials?.coping);
        const bandFinish = poolFinish('waterline', site.pool.materials?.waterline);
        poolMesh(poolSurface(pool, -d - 0.2, -d), interior.material, seedOf(site.pool, 'floor'), interior.ref, 'interior');
        // Offset each edge outwards by coping width. This works for the convex pool
        // polygons used by the plan and retains the original water outline.
        const outer = offsetOutline(pool, coping), normal = outlineNormal(pool);
        if (coping > 0) poolMesh(poolSurface(outer, 0.3, 0.45, [pool]), cap.material, seedOf(site.pool, 'coping'), cap.ref, 'coping');
        // The coping overhangs the wall. Fill under the overhang from the ground up, so a coping
        // over lawn sits on it. Beside paving the fill is inside the slab and never seen.
        if (coping > 0.25) poolMesh(poolSurface(outer, POOL_SEAT - 0.05, 0.3, [offsetOutline(pool, 0.25)]), cap.material, seedOf(site.pool, 'coping'), cap.ref, 'coping');
        for (let i = 0; i < pool.length; i++) {
          const a = pool[i], b = pool[(i + 1) % pool.length], n = normal(a, b);
          const slab = [a, b, [b[0] + n[0] * 0.25, b[1] + n[1] * 0.25], [a[0] + n[0] * 0.25, a[1] + n[1] * 0.25]];
          // Waterline tile all round: the top of each wall, from just under the water to the coping.
          const band = Math.max(-d, -0.25 - WATERLINE_BELOW);
          if (band > -d) poolMesh(poolSurface(slab, -d, band), interior.material, seedOf(site.pool, 'walls'), interior.ref, 'interior');
          poolMesh(poolSurface(slab, band, 0.3), bandFinish.material, seedOf(site.pool, 'waterline'), bandFinish.ref, 'waterline');
        }
        const waterSlot = site.pool.materials?.water || plan.materials?.water;
        const waterRef = feature => yardRef('water', feature?.materials?.water, [site.pool.materials?.water]);
        // Kit aliases need an isolated receiving role too: water must not
        // borrow and rename a paving/lawn material used elsewhere in the yard.
        const waterCache = { has: key => mats.has('water-slot:' + key), get: key => mats.get('water-slot:' + key),
          set: (key, value) => mats.set('water-slot:' + key, value) };
        const resolveWater = slot => slot ? materialSlot(slot, 'water', kit, tier, waterCache, role => {
          const result = kitMaterial(role, kit, tier); result.name = 'water'; return result;
        }) : plain('water', '#7fd0e6', { transparent: true, opacity: 0.65, roughness: 0.12, depthWrite: false });
        const water = resolveWater(waterSlot ? waterRef() : null);
        if (waterSlot) water.name = 'water';
        const waterGeometry = poolSurface(pool, -0.25);
        if (waterRef().uv) offsetSurfaceUvs(waterGeometry, water, seedOf(site.pool, 'water'), waterRef().uv);
        const waterMesh = addMesh(group, waterGeometry, water);
        Object.assign(waterMesh.userData, { kind: 'pool', pieceId: site.pool.id || 'pool:0', part: 'water' });
        buildPoolFeatures(group, site.pool, poolHeight, { mat, plain, water, finish:poolFinish, surfaceMesh, waterRef,
          spaWater: feature => { const result = feature.materials?.water ? resolveWater(waterRef(feature)) : water; result.name = 'water'; return result; },
          copingRole: kit.materials?.[site.pool.material] ? site.pool.material : 'paving' });
      }
      stopPool();
    },
    fireplaces: async group => {
      await buildYardFireplaces(group,plan,materialKit,tier,{materials:mats,mat:(role,ref)=>mat(role,ref),surfaceMesh,modelsOnly:modelSource,modelTier,viewing,looks:lookSet,liveRoot:root,signal,notify,onFireplaceModelLoaded});
    },
    fire_pits: async group => {
      const stopFirePits = part('fire_pits');
      // Plain materials survive this part; every rebuilt mesh registers anew. The old yard stays
      // drawn until adoption, so each entity keeps its current level through the rebuild.
      const embers = [...mats.values()].map(m => m.userData.fireEmbers).filter(Boolean);
      for (const data of embers) {
        data.carry = new Map(data.entities.map((entity, i) => [entity, data.levels.value[i]]));
        data.entities.length = 0; data.levels.value.length = 0;
      }
      for (const [index, f] of sitePieces(site.fire_pit).entries()) {
        const before = new Set(group.children);
        const { outer } = firePitRings(f);
        const centre = outer.reduce((s,p)=>s.map((v,i)=>v+p[i]/outer.length),[0,0]);
        const height = groundAt(plan, ...centre) + (f.elevation || 0);
        const built = buildFirePit(group,f,height,{mat,plain,tier,id:'fire_pit:'+(f.id || index)});
        for (const name of ['body', 'cap']) if (built[name]) {
          const ref = yardRef(built[name].material.name, f.materials?.[name === 'cap' ? 'top' : name]);
          offsetSurfaceUvs(built[name].geometry, built[name].material, seedOf(f, name), ref.uv);
        }
        if (roundPit(f)) addMesh(group, drapeGeometry(new THREE.CircleGeometry((f.radius ?? 2) + 2, 32).rotateX(-Math.PI / 2).translate(f.at[0], 0.02, -f.at[1]), plan, f.elevation || 0), plain('gravel', '#a59c8f'));
        for (const object of group.children) if (!before.has(object)) Object.assign(object.userData, {kind:'fire_pit', pieceId:f.id || 'fire_pit:' + index});
      }
      // A GLSL array needs one element: a yard with no wood pits left keeps one unlit slot.
      for (const data of embers) {
        delete data.carry;
        if (!data.entities.length) { data.entities.push(null); data.levels.value.push(0); }
      }
      stopFirePits();
    },
    fences: async group => {
      const stopFences = part('fences');
      for (const f of sitePieces(site.fence).filter(f => f.polyline?.length > 1)) {
        const height = f.height || 6;
        const fenceMesh = (geometry, part, ...seed) => {
          const material = mat('fence', f.materials?.[part]);
          if (f.type === 'panel' && (material.transparent || material.alphaTest > 0)) {
            material.userData.surfaceDoubleSide = true; material.side = THREE.DoubleSide;
            material.forceSinglePass = true;
          }
          return surfaceMesh(group, drapeGeometry(geometry, plan, f.elevation || 0), material, seedOf(f, part, ...seed), {kind:'fence', pieceId:f.id,segment:seed[0]}, yardRef('fence',f.materials?.[part]), part);
        };
        if (['picket', 'metal', 'panel'].includes(f.type)) { buildFence(f, fenceMesh); continue; }
        for (let i = 0; i < f.polyline.length - 1; i++) {
          const a = f.polyline[i], b = f.polyline[i + 1], dx = b[0] - a[0], dy = b[1] - a[1], length = Math.hypot(dx, dy), angle = Math.atan2(dy, dx);
          if (!length) continue;
          for (let d = 0.25, n = 0; d < length; d += 0.5, n++) fenceMesh(boxGeometry(0.46, height, 0.06).rotateY(angle).translate(a[0] + dx * d / length, height / 2 + 0.15, -a[1] - dy * d / length), 'boards', i, n);
          for (let d = 0, n = 0; d <= length; d += 8, n++) fenceMesh(boxRect(a[0] + dx * d / length - 0.17, a[1] + dy * d / length - 0.17, a[0] + dx * d / length + 0.17, a[1] + dy * d / length + 0.17, 0, height + 0.3), 'posts', i, n);
          // Rails bend with the ground at the slat spacing, so on a slope or a pad step they ride
          // the slat tops instead of spanning end to end in one straight piece.
          for (const y of [1, height - 0.6]) fenceMesh(boxGeometry(length, 0.3, 0.12, Math.max(1, Math.ceil(length / 0.5))).rotateY(angle).translate((a[0] + b[0]) / 2, y, -(a[1] + b[1]) / 2), 'rails', i, y === 1 ? 'low' : 'high');
        }
      }
      stopFences();
    },
    plants: async group => {
      const stopPlants = part('plants');
      const cards = new Map(), cardSeeds = new Map();
      // Low keeps the existing fresh-build look: every instance of a preset
      // shares the image baked from its first visible, valid planting's seed.
      for (const p of site.planting || []) {
        const look = plantLookKey(p, plantSpeciesMap());
        if (objectShown(p, !viewing) && p.at && p.preset && p.height > 0 && !cardSeeds.has(look)) cardSeeds.set(look, p.seed ?? 1);
      }
      const available = new Map();
      // A caller may reset the presentation material map. Viewer carriers have
      // no meshes to recover these dependencies by traversal, so retain the
      // same procedural/card caches that an ordinary rebuild borrows.
      if(viewing)for(const [key,material] of previous?.userData.materials || [])
        if(!mats.has(key) && /^(tree:|plant_card:|plant-card-season(?:-instanced)?:|model:plant)/.test(key))mats.set(key,material);
      for (const object of previous?.children || []) if (object.userData.yardPart === 'plants' && object.userData.plantAppearance) {
        const key = object.userData.plantAppearance;
        if (!available.has(key)) available.set(key, []);
        available.get(key).push(object);
      }
      const buildPlants = async baker => {
        const handEntries = [];
        let yieldStart=performance.now();
        const sharedCard = async (look, seed, holder, sourceVariant=null) => {
          if(holder.userData.disposed || !drawPlantCards())return null;
          let cache=yardOwner(holder,root).userData.materials;
          let material=cachedPlantCard(cache,look,seed,cardKind), bakeMs=0;
          if(!material){
            if(!bedCardReads.has(cache))bedCardReads.set(cache,new Map());
            const reads=bedCardReads.get(cache), readKey=plantCardKey(look,seed,cardKind);
            if(!reads.has(readKey)){
              const bake=r=>bakePreset(look.preset,seed,r,look.options,look.season,{
                useRenderTarget:!!renderer, samples:4, compileAsync:tier==='low'?null:compileAsync,
                sourceVariant, draw:drawPlantCards, seasonKind:look.seasonKind, captureSurface:cardKind !== 'plain', ordinaryLeafColour:cardKind === 'live', skipPlantCaster:cardKind === 'live',
              });
              reads.set(readKey,{users:new Set(),promise:(renderer?bake(renderer):baker?bake(baker):queuePlantBake(bake)).finally(()=>reads.delete(readKey))});
            }
            const pending=reads.get(readKey);pending.users.add(holder);
            const card=await pending.promise;
            if(!card)return null;
            const release=()=>{if(!pending.released){pending.released=true;card.material.dispose();card.texture.dispose();card.surfaceTexture?.dispose();card.plantCaster?.dispose();}};
            if([...pending.users].every(g=>g.userData.disposed)){release();return null;}
            if(holder.userData.disposed)return null;
            cache=yardOwner(holder,root).userData.materials;
            material=cachedPlantCard(cache,look,seed,cardKind);
            if(material){if(material!==card.material)release();}
            else {
              material=card.material;
              Object.assign(material.userData,{cardAspect:card.aspect,cardSeed:seed,plantSpeciesLook:look.key,plantCardKind:cardKind});
              if (cardKind === 'live' && material.userData.plantSurfaceMap) {
                material.userData.plantCardLive = true;
                material.defines = {...material.defines, USE_PLANT_SURFACE_MAP:1, PLANT_CARD_LIVE:1};
              }
              cache.set(readKey,material);
            }
            bakeMs=card.bakeMs||0;
          }
          return {material,aspect:material.userData.cardAspect,bakeMs,seasonLeaves:material.seasonLeaves};
        };
        for (let index = 0; index < (site.planting || []).length; index++) {
          const p = site.planting[index]; if (!objectShown(p, !viewing)) continue; if (!p.at || !p.preset || !(p.height > 0)) continue;
          const species = plantSpecies(p, plantSpeciesMap()), look = plantLookKey(p, plantSpeciesMap());
          const preset = species?.base ?? p.preset;
          const seasonKind=plantSeason(preset,p.kind,species?.season),hue=seasonHash('hue:'+(p.id||index)+':'+(p.seed??1));
          const generationLook = {key:look, preset, options:species?.options, season:species?.season, seasonKind, speciesLook:species ? look : null};
          // Snapshot every authored appearance field. The fallback identity also
          // covers index-dependent lamp material keys; position and grade do not.
          const cardSeed = cardSeeds.get(look);
          const appearance = JSON.stringify([tier, viewing, p.id || index, tier==='low'?cardSeed:null, look,
            Object.fromEntries(Object.entries(p).filter(([key]) => key !== 'at' && key !== 'elevation').sort(([a], [b]) => a.localeCompare(b))),
            ...(cardKind === 'baked' ? ['baked-plants'] : cardKind === 'live' ? ['live-plants'] : [])]);
          const kept = available.get(appearance)?.shift();
          if (kept) {
            reused.set('plant:' + index, [kept]);
            plantPlacements.push({ object: kept, index, position: [p.at[0], groundAt(plan, ...p.at) + (p.elevation || 0) + kept.userData.plantBaseOffset, -p.at[1]] });
            const used = new Set();
            kept.traverse(o => { for (const m of o.material ? [].concat(o.material) : []) used.add(m); });
            for(const mesh of kept.userData.handPlantSource?.meshes || [])for(const m of [].concat(mesh.material))used.add(m);
            for (const [key, material] of previous.userData.materials || []) if (used.has(material)) mats.set(key, material);
            if(viewing){
              const source=kept.userData.handPlantSource,position=new THREE.Vector3(p.at[0],groundAt(plan,...p.at)+(p.elevation||0)+kept.userData.plantBaseOffset,-p.at[1]);
              if(source.generation)useVariant(source.generation);
              kept.updateMatrix();
              handEntries.push({...source,p,at:p.at,id:p.id||index,index,seed:cardSeed,look:generationLook,hue,carrier:kept,position,matrix:kept.matrix.clone().setPosition(position)});
            }
            continue;
          }
          let object, baseOffset = 0, generation = null;
          if (viewing && tier === 'low') {
            object = new THREE.Object3D();
            object.position.set(p.at[0], groundAt(plan,...p.at)+(p.elevation||0), -p.at[1]);
            // Low leaf metadata follows the old card holder transform.
            applyObject(object,p,{units:1});group.add(object);
          } else
          if (tier === 'low') {
            const holder = new THREE.Group(); holder.userData.placedPlant = true; group.add(holder);
            object = holder;
            if (viewing) { holder.userData.viewingTree = true; holder.name = `tree:${index}`; }
            const imageKey = plantCardKey(generationLook, cardSeed, cardKind);
            if (!cards.has(imageKey)) {
              const card=await sharedCard(generationLook,cardSeed,holder);
              if(!card)return;
              cards.set(imageKey,card);
            }
            const card = cards.get(imageKey), h = p.height * 1.08;
            if(card.material.seasonLeaves){
              const data=card.material.seasonLeaves;
              holder.seasonLeaves={...data,positions:Float32Array.from(data.positions,x=>x*p.height),sizes:Float32Array.from(data.sizes,x=>x*p.height),canopyArea:data.canopyArea*p.height*p.height};
            }
            // Isolate an evergreen kind using a generic deciduous preset.
            // Colour/tint clones made below retain this explicit tag.
            const cardKey='plant-card-season:'+look+':'+seasonKind+':'+cardSeed+cardTag;
            if(!mats.has(cardKey)){
              const material=cloneMaterial(card.material);material.userData.seasonFoliage=seasonKind==='deciduous' && 'card';
              mats.set(cardKey,material);
            }
            for (const angle of [0, Math.PI / 2]) {
              const geometry = plantCardPlane(h * card.aspect, h, angle + (p.seed || 0) * 2.39996);
              const attribute=[];
              for(let i=0;i<geometry.attributes.position.count;i++)attribute.push(seasonHash((p.id||index)+':card:'+angle),hue);
              geometry.setAttribute('seasonLeaf',new THREE.Float32BufferAttribute(attribute,2));
              addMesh(holder, geometry, mats.get(cardKey));
            }
            applyObject(holder, p, { units: 1 }); holder.position.set(p.at[0], groundAt(plan, ...p.at) + (p.elevation || 0), -p.at[1]);
            cacheModelMaterials(holder, 'plant-card:' + look + ':' + seasonKind + ':' + cardSeed + cardTag + ':' + objectMaterialKey(p, p.id || index), mats);
            const caster = mats.get(cardKey)?.userData?.plantCaster;
            if (caster) {
              const bounds = caster.bounds, ch = bounds.max.y - bounds.min.y, scale = p.height / Math.max(0.01, ch);
              const mObj = new THREE.Object3D();
              mObj.scale.setScalar(scale);
              applyObject(mObj, p, { units: 1 });
              const cBaseOffset = -bounds.min.y * scale * (p.scale ?? 1) * (p.scale_axes?.[1] ?? 1);
              mObj.position.set(p.at[0], groundAt(plan, ...p.at) + (p.elevation || 0) + cBaseOffset, -p.at[1]);
              mObj.rotateY((p.seed || 0) * 2.39996);
              mObj.updateMatrix();
              holder.updateMatrix();
              Object.defineProperty(holder.userData, 'plantCasterPlacements', {
                value: [{
                  caster,
                  matrix: holder.matrix.clone().invert().multiply(mObj.matrix),
                  material: holder.children[0]?.material || mats.get(cardKey),
                  castsShadow: p.casts_shadow !== false,
                }],
                configurable: true,
              });
            }
            if (viewing) mergeStatic(holder);
          } else {
            generation = plantGeneration({...generationLook,seasonKind:plantSeason(preset,species?.kind,species?.season)},p.seed ?? 1,mats,presetTree,standardTree);
            useVariant(generation);
            const tree = new THREE.Group();tree.seasonLeaves=generation.leaves;
            Object.defineProperty(tree.userData,'bedVariants',{value:new Set([generation])});
            for (const mesh of generation.meshes) {
              const geometry = viewing ? mesh.geometry : branchInstance(mesh.geometry,generation);
              if(!viewing && mesh.geometry.attributes.seasonLeaf)
                geometry.setAttribute('seasonLeaf',mesh.geometry.attributes.seasonLeaf.clone());
              const attribute=geometry.attributes.seasonLeaf;
              if(!viewing && attribute)for(let i=0;i<attribute.count;i++)attribute.setY(i,hue);
              let material=mesh.material;
              // A legacy kind override changes season response, not the generated shape.
              if (material.name==='leaves' && !!material.userData.seasonFoliage !== (seasonKind==='deciduous')) {
                const key='tree:season:'+material.uuid+':'+seasonKind;
                if(!mats.has(key)){const copy=material.clone();copy.userData.seasonFoliage=seasonKind==='deciduous';mats.set(key,copy);}
                material=mats.get(key);
              }
              const copy=new THREE.Mesh(geometry,material);copy.castShadow=copy.receiveShadow=true;
              copy.matrixAutoUpdate=false;copy.matrix.copy(mesh.matrix);tree.add(copy);
            }
            object = tree;
            const bounds = generation.bounds, h = bounds.max.y - bounds.min.y, scale = p.height / Math.max(0.01, h);
            tree.scale.setScalar(scale);
            applyObject(tree, p, { units: 1 });
            cacheModelMaterials(tree, 'plant:' + look + ':' + seasonKind + ':' + objectMaterialKey(p, p.id || index), mats);
            baseOffset = -bounds.min.y * scale * (p.scale ?? 1) * (p.scale_axes?.[1] ?? 1);
            tree.position.set(p.at[0], groundAt(plan, ...p.at) + (p.elevation || 0) + baseOffset, -p.at[1]);
            // Seeded facing belongs to the model's local geometry. A world
            // yaw here would turn the authored X/Y tilt axes with the seed.
            tree.rotateY((p.seed || 0) * 2.39996); group.add(tree);
            if (viewing) tree.name = `tree:${index}`;
          }
          Object.assign(object.userData, { kind:'planting', pieceId:p.id, plantAppearance: appearance, plantBaseOffset: baseOffset, yardPlantIndex: index, seasonKind, seasonPreset:preset,seasonHue:hue });
          if (viewing) {
            object.name = `tree:${index}`;
            object.updateMatrix();
            const meshes=object.children.map(mesh=>({geometry:mesh.geometry,material:mesh.material,matrix:mesh.matrix.clone(),castShadow:mesh.castShadow}));
            const source={meshes,generation};
            Object.defineProperty(object.userData,'handPlantSource',{value:source});
            handEntries.push({...source,p,at:p.at,id:p.id||index,index,seed:cardSeeds.get(look),look:generationLook,hue,carrier:object,position:object.position.clone(),matrix:object.matrix.clone()});
            object.clear();
          }
          // Let loading/status controls paint while full presets are generated.
          if (performance.now()-yieldStart>=12) {
            await new Promise(resolve => setTimeout(resolve, 0));yieldStart=performance.now();
          }
        }
        if (viewing) await instanceHandPlants(group,handEntries,{tier,mats,useVariant,canPrebake,
          getMaterials:holder=>yardOwner(holder,root).userData.materials,
          cardsReady:holder=>{const owner=yardOwner(holder,root);writeWeatherOpen(holder,skyCover,owner.parent?1:FT);captureBakeMaterials(holder);owner.userData.plantCardsVersion=(owner.userData.plantCardsVersion||0)+1;owner.userData.plantCosts?.refresh();owner.userData.notify?.();},
          cardFor:async(look,seed,cell,source)=>{
            const sourceVariant=source && handEntries.find(e=>e.look.key===look.key && (e.p.seed??1)===seed)?.generation;
            const card=await sharedCard(look,seed,cell,sourceVariant);
            if(cell.userData.disposed||!card)return null;
            const cache=yardOwner(cell,root).userData.materials;
            const kindKey='plant-card-season-instanced:'+look.key+':'+look.seasonKind+':'+seed+cardTag;
            if(!cache.has(kindKey)){
              const copy=cloneMaterial(card.material);copy.userData.seasonFoliage=look.seasonKind==='deciduous' && 'card';
              copy.defines={...copy.defines,PLANT_CARD_INSTANCING:1};cache.set(kindKey,copy);
            }
            return {...card,material:cache.get(kindKey),sourceMaterial:card.material};
          }});
        const cardFor = async (look, bedGroup, sourceVariant = null) => {
          const card=await sharedCard(look,1000,bedGroup,sourceVariant);
          if(bedGroup.userData.disposed||!card)return null;
          card.material.userData.seasonFoliage=look.seasonKind==='deciduous' && 'card';
          return card;
        };
        for (const record of bedPlantRecords(plan, plantMixMap())) {
          const appearance = JSON.stringify([tier, viewing, record.bed, record.mix.revision, record.plants,
            record.plants.map(p => bedPlantBase(plan, record.bed, p.at)),
            ...(cardKind === 'baked' ? ['baked-plants'] : cardKind === 'live' ? ['live-plants'] : [])]);
          const kept = previous?.children.find(o => o.userData.yardPart === 'plants' && o.userData.bedPlantsFor === record.bed.id && o.userData.bedAppearance === appearance);
          if (kept) {
            Object.defineProperty(kept.userData, 'bedPlantRecord', {value: record, configurable: true});
            reused.set('bed:plants:' + record.bed.id, [kept]);
            continue;
          }
          const bedGroup = await buildBedPlantScene(record, {plan, tier, viewing, mats, makeTree: presetTree, standardTree, cardFor, useVariant, deferPrebake: true, canPrebake,
            cardsReady: holder => { delete holder.userData.bedPlantWorldBox; const owner = yardOwner(holder, root); writeWeatherOpen(holder, skyCover, owner.parent ? 1 : FT); captureBakeMaterials(holder); owner.userData.plantCardsVersion = (owner.userData.plantCardsVersion || 0) + 1; owner.userData.plantCosts?.refresh(); owner.userData.notify?.(); }});
          if (bedGroup) {
            bedGroup.userData.bedAppearance = appearance;
            Object.defineProperty(bedGroup.userData, 'bedPlantRecord', {value: record, configurable: true});
            group.add(bedGroup);
          }
        }
      };
      const needsCards = !renderer && ((tier === 'low' && (site.planting || []).some(p => {
        if (!objectShown(p, !viewing) || !p.at || !p.preset || !(p.height > 0)) return false;
        const species = plantSpecies(p, plantSpeciesMap()), preset = species?.base ?? p.preset;
        const key = plantLookKey(p, plantSpeciesMap()), seed = cardSeeds.get(key);
        const look = {key, preset, season:species?.season, seasonKind:plantSeason(preset,p.kind,species?.season)};
        const cached = cachedPlantCard(mats,look,seed,cardKind);
        return !cached || cached.userData.cardSeed !== undefined && cached.userData.cardSeed !== seed;
      })) || (['low', 'medium'].includes(tier) && bedPlantRecords(plan, plantMixMap())
        .some(r => r.plants.some(p => !p.look.asset && !cachedPlantCard(mats,p.look,1000,cardKind)))));
      if (needsCards) await queuePlantBake(buildPlants);
      else await buildPlants(null);
      stopPlants();
    },
    furniture: async group => {
      const stopModels = part('furniture');
      const models = new Map(), ended = new Set();
      const end = id => { ended.add(id); overdue.delete(id); };
      const onLate = (id, places) => source => {
        end(id);
        const beds = new Set();
        try {
          for (const draw of places) {
            const bed = draw.bedPlantGroup, owner = bed ? yardOwner(bed, root) : root;
            if (owner.userData.disposed || bed?.userData.disposed) continue;
            if (bed) { draw(source); beds.add(bed); }
            else draw(source.clone(true), true);
          }
          for (const bed of beds) {
            delete bed.userData.bedPlantWorldBox;
            if (viewing) mergeStatic(bed);
            const owner = yardOwner(bed, root);
            writeWeatherOpen(bed, skyCover, owner.parent ? 1 : FT); captureBakeMaterials(bed);
            owner.userData.plantCosts?.refresh(); owner.userData.notify?.();
          }
        } finally {
          const keep = new Set(mats.values());
          for (const bed of beds) for (const m of yardOwner(bed, root).userData.materials.values()) keep.add(m);
          disposeObject(source, {keepMaterials: keep});
        }
      };
      const requestKey = (id, look) => look ? JSON.stringify([id, look]) : id;
      // Share requests between copies of the same asset and look in one group.
      const request = (models, id, look, signal, place) => {
        const key = requestKey(id, look);
        if (!models.has(key)) {
          const places = [];
          models.set(key, { places, loaded: loadModel(id, modelKit, onLate(key, places), { tier: modelTier, editor: !viewing,
            signal, look, onFailure: lighter => { if (!lighter) end(key); } }) });
        }
        const { places, loaded } = models.get(key);
        places.push(place); return loaded;
      };
      const placements = await Promise.all([...(site.furniture || []), ...(site.planting || []).filter(p => p.asset?.startsWith('import-'))].filter(f => objectShown(f, !viewing)).map(async f => {
        const assetId = (f.asset || kit.furniture?.[f.kind] || '').replace(/^polyhaven:/, '');
        if (!assetId || !f.at) return;
        const place = (model, late = false) => {
          if (root.userData.disposed) { disposeObject(model); return; }
          applyPartMaterials(model, model.userData.modelRecord, f.model_materials || {}, modelKit);
          const own_glow = hostedGlowParts(plan,{kind:(site.planting || []).includes(f)?'planting':'furniture',id:f.id},glowPartsByHost);
          applyObject(model, {...f,own_glow}, { id: `site:${f.id || f.at.join(',')}`,rotate:!f.host?.piece });
          cacheModelMaterials(model, 'yard:' + assetId + ':' + JSON.stringify([model.userData.modelMaterialKey, f.model_materials || {}])
            + ':' + objectMaterialKey(f, `site:${f.id || f.at.join(',')}`, model.userData.modelRecord) + ':' + JSON.stringify(own_glow), mats);
          const elevation = furnitureGround(plan, f.at), modelFrame = placementFrame(model);
          let seat = 0;
          if(f.host?.piece?.site===true){
            const frame=pieceFrame(plan,f.host.piece);if(!frame){disposeObject(model);return;}
            const point=hostPoint(plan,f.host),normal=pieceVector(frame,f.host.normal);
            const canonical=lampSeats?.get(lampSeatKey(f));
            const hit=canonical || yardSeat(plan,f.host.piece,f.host.at,f.host.normal) || {point,hit:false};
            setPieceHostCheck(plan,null,f,frame,point,!hit.hit);
            seat=faceSeat(point,hit.point,normal);
            const at=(canonical?point.map((v,i)=>v+normal[i]*seat):hit.point).map((v,i)=>v+normal[i]*(f.offset || 0));
            const transform=hostedLampTransform(plan,f,at,modelFrame);
            if(transform){model.position.copy(transform.position).multiplyScalar(1/FT);model.quaternion.copy(transform.quaternion);}
            else model.position.set(at[0],at[2]+(f.elevation || 0),-at[1]);
          }else model.position.set(f.at[0], elevation + (f.elevation || 0), -f.at[1]);
          const lampId = `site:${f.id || f.at.join(',')}`, lamp = lamps && lampRecord(model, f, lampId, { seat, frame: modelFrame });
          if (lamp) lamps.set(lampId, lamp);
          model.traverse(object => {
            Object.assign(object.userData, {pieceId:f.id, kind:(site.planting || []).includes(f) ? 'planting' : 'furniture', visibilityKind: f.object_kind === 'lamp' ? 'fixture' : undefined});
          });
          if (viewing && f.object_kind === 'mower') Object.assign(model.userData, {twinRobot: true, mobileRobot: true, twinMower: true});
          if (late) {
            // The late source is released after all placements; meshes own their buffers.
            model.traverse(o => { if (o.geometry) o.geometry = o.geometry.clone(); });
            model.userData.yardPart = 'furniture'; root.add(model); mergeStatic(model);
            writeWeatherOpen(model, skyCover, root.parent ? 1 : FT); captureBakeMaterials(model); root.userData.plantCosts?.refresh(); root.userData.notify?.();
          }
          return model;
        };
        const look = lookSet?.keyFor(`site:${f.id}`), key = requestKey(assetId, look);
        const source = await request(models, assetId, look, signal, place);
        if (!source && !ended.has(key)) overdue.add(key);
        return source ? place(source.clone(true)) : null;
      }));
      placements.filter(Boolean).forEach(model => group.add(model));
      for (const record of bedPlantRecords(plan, plantMixMap())) {
        const imported = record.plants.filter(p => p.look.asset);
        if (!imported.length) continue;
        const appearance = JSON.stringify([tier, viewing, record.bed, record.mix.revision, imported,
          imported.map(p => [bedPlantBase(plan, record.bed, p.at), modelAssetKey(p.look.asset, kit),
            ...lookKeyInput(lookSet?.keyFor(bedPlantRefId(record.bed.id,p.key)))])]);
        const kept = previous?.children.find(o => o.userData.yardPart === 'furniture' && o.userData.bedPlantsFor === record.bed.id && o.userData.bedAppearance === appearance);
        if (kept) {
          Object.defineProperty(kept.userData, 'bedPlantRecord', {value: record, configurable: true});
          reused.set('bed:furniture:' + record.bed.id, [kept]);
          continue;
        }
        const bedGroup = new THREE.Group();
        Object.assign(bedGroup.userData, {bedPlantsFor: record.bed.id, viewingTree: true, bedAppearance: appearance});
        Object.defineProperty(bedGroup.userData, 'bedPlantRecord', {value: record, configurable: true});
        group.add(bedGroup);
        const bedModels = new Map(), bedSignal = waitWith(bedGroup, waits);
        for (const plant of imported) {
          const id = plant.look.asset;
          const place = source => {
            if (bedGroup.userData.disposed || yardOwner(bedGroup, root).userData.disposed) return;
            const model = cloneBedAsset(source, modelTier), bounds = new THREE.Box3().setFromObject(model), size = bounds.getSize(new THREE.Vector3());
            const centre = bounds.getCenter(new THREE.Vector3());
            const holder = new THREE.Group();
            holder.add(model); model.position.sub(new THREE.Vector3(centre.x, bounds.min.y, centre.z));
            holder.scale.set(...bedModelScale(plant.size,size.toArray()));
            holder.rotation.y = plant.rotation * Math.PI / 180;
            holder.position.set(plant.at[0], bedPlantBase(plan, record.bed, plant.at), -plant.at[1]);
            holder.traverse(o => {
              Object.assign(o.userData, {kind: 'bed', pieceId: record.bed.id, bedPlantKey: plant.key});
              if (o.isMesh) o.geometry = o.geometry.clone();
            });
            cacheModelMaterials(holder, 'bed-model:' + id + ':' + model.userData.modelMaterialKey + ':' + modelAssetKey(id, kit), yardOwner(bedGroup, root).userData.materials); bedGroup.add(holder);
            return holder;
          };
          place.bedPlantGroup = bedGroup;
          const source = await request(bedModels, id, lookSet?.keyFor(bedPlantRefId(record.bed.id,plant.key)), bedSignal, place);
          if (source) place(source);
        }
        if (viewing) mergeStatic(bedGroup);
      }
      stopModels();
    },
    grass: async group => {
      const stopGrass = part('grass');
      const lawnSource = TIERS[tier].lawnBlades && site.lot?.length ? mat('lawn') : null;
      const prevField = previous?.userData.grass;
      const canReuseField = Boolean(
        prevField?.animated && prevField.mesh && prevField.levels?.length
        && grassSubKeys.field && previous.userData.grassFieldKey === grassSubKeys.field
        && previous.userData.grassSourceMaterial === lawnSource
      );
      let fringeCount = 0;
      if (canReuseField && previous.userData.grassEdgeKey === grassSubKeys.edge) {
        const prevEdges = previous.children.filter(o => o.userData.yardPart === 'grass' && o !== prevField.mesh);
        if (prevEdges.length) {
          reused.set('grass:edge', prevEdges);
          for (const e of prevEdges) if (e.isInstancedMesh) fringeCount += e.count;
        }
      } else if (TIERS[tier].edgeGrass) {
        const placements = [], rng = random(1);
        for (const edge of site.edges || []) {
          const line = edge.polygon ? [...edge.polygon, edge.polygon[0]] : edge.points || edge.polyline || [];
          for (let i = 0; i < line.length - 1; i++) {
            const a = line[i], b = line[i + 1], length = Math.hypot(b[0] - a[0], b[1] - a[1]);
            for (let d = 0; d < length; d += 0.18) placements.push([a[0] + (b[0] - a[0]) * d / length + (rng() - 0.5) * 0.4, -a[1] - (b[1] - a[1]) * d / length + (rng() - 0.5) * 0.4, rng(), edge.id]);
          }
        }
        if (placements.length) {
          const geo = new THREE.BufferGeometry();
          geo.setAttribute('position', new THREE.Float32BufferAttribute([-0.035, 0, 0, 0.035, 0, 0, 0.03, 0.45, 0], 3));
          geo.computeVertexNormals();
          const grass = new THREE.InstancedMesh(geo, plain('edge grass', '#56783a', { side: THREE.DoubleSide }), placements.length), dummy = new THREE.Object3D();
          grass.material.userData.seasonLawn=true;
          if (!viewing) grass.userData.instances = placements.map(([, , , pieceId]) => ({kind:'edge', pieceId}));
          placements.forEach(([x, z, n], i) => { dummy.position.set(x, groundAt(plan, x, -z) + 0.12, z); dummy.rotation.y = n * Math.PI * 2; dummy.scale.setScalar(0.6 + n); dummy.updateMatrix(); grass.setMatrixAt(i, dummy.matrix); });
          grass.receiveShadow = true; grass.raycast = () => {}; grass.userData.yardGrass = true; group.add(grass);
          fringeCount = placements.length;
        }
      }
      if (canReuseField) {
        reused.set('grass:field', [prevField.mesh]);
        for (const tile of prevField.levels) mats.set('yard-blades:' + tile.material.uuid, tile.material);
        const stagedHiddenPads = prevField.hiddenPads;
        const nextRaster = rasterLawn(plan, { cover: skyCover, hiddenPads: stagedHiddenPads, reachSpread: 1, previous: prevField.raster });
        const rebuildJoints = previous.userData.grassJointKey !== grassSubKeys.joint;
        if (rebuildJoints) {
          pendingJointMesh = prevField.buildJointMesh(plan, nextRaster);
          if (pendingJointMesh) {
            if (!viewing && (site.terraces?.length || site.grade_marks?.length)) {
              const tile = pendingJointMesh;
              tile.userData.instancePiece = index => {
                const matrix = tile.instanceMatrix.array, x = matrix[index * 16 + 12], y = -matrix[index * 16 + 14];
                const pad = padAt(x, y);
                return {kind:pad ? 'pad' : undefined, pieceId:pad?.id};
              };
            }
            mats.set('yard-blades:' + pendingJointMesh.material.uuid, pendingJointMesh.material);
          }
        } else if (prevField.jointMesh) {
          mats.set('yard-blades:' + prevField.jointMesh.material.uuid, prevField.jointMesh.material);
        }
        grassCommit = () => {
          prevField.reraster(plan, { cover: skyCover, raster: nextRaster, rasterHiddenPads: stagedHiddenPads });
          if (rebuildJoints) {
            prevField.replaceJointMesh(pendingJointMesh);
            pendingJointMesh = null;
          }
          prevField.setFringe(fringeCount);
        };
        Object.defineProperty(root.userData, 'grass', {value:prevField});
        root.userData.grassFieldKey = grassSubKeys.field;
        root.userData.grassEdgeKey = grassSubKeys.edge;
        root.userData.grassJointKey = grassSubKeys.joint;
        root.userData.grassSourceMaterial = lawnSource;
        stopGrass();
        if (pendingJointMesh) {
          await yieldMacrotask();
          writeWeatherOpen(pendingJointMesh, skyCover, FT);
        }
        return;
      }
      if (fringeCount || previous) await yieldMacrotask();
      const field = await buildGrassAsync(plan, materialKit, tier, lawnSource, fringeCount, { cover: skyCover });
      if (!viewing && (site.terraces?.length || site.grade_marks?.length) && field.jointMesh) {
        const tile = field.jointMesh;
        tile.userData.instancePiece = index => {
          const matrix = tile.instanceMatrix.array, x = matrix[index * 16 + 12], y = -matrix[index * 16 + 14];
          const pad = padAt(x, y);
          return {kind:pad ? 'pad' : undefined, pieceId:pad?.id};
        };
      }
      if (field.mesh) {
        group.add(field.mesh);
        for (const tile of field.tiles) mats.set('yard-blades:' + tile.material.uuid, tile.material);
      }
      field.instances += fringeCount; field.draws += fringeCount ? 1 : 0;
      Object.defineProperty(root.userData, 'grass', {value:field});
      root.userData.grassFieldKey = grassSubKeys.field;
      root.userData.grassEdgeKey = grassSubKeys.edge;
      root.userData.grassJointKey = grassSubKeys.joint;
      root.userData.grassSourceMaterial = lawnSource;
      stopGrass();
      if (field.jointMesh) {
        await yieldMacrotask();
        writeWeatherOpen(field.jointMesh, skyCover, FT);
      }
    },
  };
  // Lamps on yard pieces hang on one canonical copy of their hosts, whatever tier is drawn and whatever
  // this build kept from the last one: the bake signs the seat. Kept while the hosts and lamps stand still.
  async function seatYardLamps() {
      const lamps=[...(site.furniture || []),...(site.planting || [])].filter(f=>f.object_kind==='lamp'&&f.host?.piece?.site===true);
      if(!lamps.length)return;
      const refs=lamps.map(f=>f.host.piece),seating=yardSeatingPlan(plan,refs),neutral={...kit,manifest:{}};
      const lampStage=bakeStage(plan,stage);
      const key=JSON.stringify([yardPartKeys(seating,neutral,BAKE_SOURCE_TIER,{stage:lampStage,bakeSource:true}),plan.materials,lamps.map(lampSeatKey)]);
      const kept=previous?.userData.lampSeats;
      if(kept?.key===key)lampSeats=kept.seats;
      else{
        const started=performance.now(),source=(await buildYard(seating,neutral,BAKE_SOURCE_TIER,{bakeSource:true,stage:lampStage,skyCover,seatingRefs:refs})).group;
        try{
          const meshes=pieceRenderMeshIndex(source,{includeHidden:true,plan});lampSeats=new Map();
          for(const f of lamps){
            const h=f.host,frame=pieceFrame(plan,h.piece);if(!frame||lampSeats.has(lampSeatKey(f)))continue;
            lampSeats.set(lampSeatKey(f),reseatPiecePoint(hostPoint(plan,h),pieceVector(frame,h.normal),meshes.get(pieceHostKey(null,h.piece)) || [],source,{building:null,ref:h.piece,plan}));
          }
        }finally{disposeObject(source);}
        root.userData.lampSeatingMs=performance.now()-started;
      }
      Object.defineProperty(root.userData,'lampSeats',{value:{key,seats:lampSeats},configurable:true});
  }
  async function seatYardDependents() {
      await seatYardLamps();
      clearPieceHostChecks(plan,null);
      const dependents=yardHostDependents(plan,!modelSource),hasYardHosts=dependents.length>0;
      const refs=dependents.map(i=>i.host.piece),started=performance.now();
      // Retained parts still belong to the live yard until adoption. Seat on
      // copies of their matrices in yard feet, without reparenting live meshes.
      const retained=new THREE.Group();
      // The bake's model-only yard still seats against the same generated
      // structure faces. This neutral build omits furniture, grass and plants.
      const seatingSource=modelSource&&hasYardHosts
        ? (await buildYard(yardSeatingPlan(plan,refs),{...kit,manifest:{}},tier,{bakeSource:true,stage,skyCover,seatingRefs:refs})).group:null;
      if(seatingSource)retained.add(seatingSource);
      if(previous&&hasYardHosts){previous.updateWorldMatrix(true,true);const inverse=previous.matrixWorld.clone().invert();
        for(const [part,objects] of reused)if(part!=='furniture')for(const object of objects)object.traverse(o=>{if(!o.isMesh)return;
          const mesh=new THREE.Mesh(o.geometry,o.material);mesh.userData=o.userData;mesh.layers.mask=o.layers.mask;
          mesh.matrixAutoUpdate=false;mesh.matrix.multiplyMatrices(inverse,o.matrixWorld);retained.add(mesh);
        });}
      const hostMeshes=hasYardHosts?pieceRenderMeshIndex(root,{includeHidden:true,plan}):new Map();
      if(hasYardHosts&&retained.children.length)for(const [key,objects] of pieceRenderMeshIndex(retained,{includeHidden:true,plan}))hostMeshes.set(key,[...hostMeshes.get(key) || [],...objects]);
      clearYardSeats(plan);
      const missing=new Set();
      for(const item of dependents)if(item.host?.piece?.site===true){
        const h=item.host,f=pieceFrame(plan,h.piece);if(!f)continue;
        const point=hostPoint(plan,h),normal=pieceVector(f,h.normal);
        const hit=reseatPiecePoint(point,normal,hostMeshes.get(pieceHostKey(null,h.piece)) || [],root,{building:null,ref:h.piece,plan});
        cacheYardSeat(plan,h.piece,h.at,h.normal,hit);
        if(!hit.hit)missing.add(item.id);
        setPieceHostCheck(plan,null,item,f,point,missing.has(item.id));
      }
      if(seatingSource){
        let meshes=0,triangles=0;seatingSource.traverse(o=>{if(o.isMesh){meshes++;triangles+=(o.geometry.index?.count || o.geometry.attributes.position?.count || 0)/3;}});
        root.userData.hostSeatingCost={ms:performance.now()-started,meshes,triangles,waterSimulations:seatingSource.userData.water?.simulations?.size || 0,hosts:new Set(refs.map(r=>pieceHostKey(null,r))).size};
        disposeObject(seatingSource);
      }
  }
  // The yard root stays flat (its children are the meshes and trees, as before); each child
  // carries userData.yardPart, and root.userData.yardPartKeys records each part's key.
  const previousKeys = previous?.userData.yardPartKeys || {};
  const seatingParts=seatingRefs&&new Set(seatingRefs.map(r=>r.kind==='pad'?(site.terraces?.some(p=>p.id===r.id)?'terrain':'hardscape'):{retaining_wall:'retaining_walls',fence:'fences',pool:'pool',spa:'pool',fire_pit:'fire_pits',yard_fireplace:'fireplaces'}[r.kind]));
  for (const name of YARD_PARTS) {
    if(seatingParts&&!seatingParts.has(name))continue;
    if(name==='furniture'&&!bakeSource)await seatYardDependents();
    if (modelSource && !['furniture','fireplaces'].includes(name)) continue;
    if (bakeSource && ['plants', 'grass', 'furniture'].includes(name)) continue;
    // An overdue model draws into the yard it was asked for, so furniture still waiting for one is built again here.
    if (previous && previousKeys[name] === keys[name] && !(name === 'furniture' && previous.userData.overdueModels?.size)) {
      // Host seats/checks were refreshed above, including device-only changes.
      reused.set(name, previous.children.filter(o => o.userData.yardPart === name));
      if (name === 'grass') {
        Object.defineProperty(root.userData, 'grass', {value:previous.userData.grass});
        root.userData.grassFieldKey = previous.userData.grassFieldKey;
        root.userData.grassEdgeKey = previous.userData.grassEdgeKey;
        root.userData.grassJointKey = previous.userData.grassJointKey;
        root.userData.grassSourceMaterial = previous.userData.grassSourceMaterial;
      }
      if (name === 'pool') root.userData.waterSurfaces = previous.userData.waterSurfaces;
      if (name === 'pool' && previous.userData.water) {
        previous.userData.water.setPlan(plan);
        Object.defineProperty(root.userData, 'water', {value: previous.userData.water});
      }
      if (name === 'pool' && previous.userData.ripples) Object.defineProperty(root.userData, 'ripples', {value: previous.userData.ripples});
      continue;
    }
    const scratch = new THREE.Group();
    activeScratch = scratch;
    await builders[name](scratch);
    if (name === 'pool' && !seatingRefs) {
      root.userData.waterSurfaces = [];
      scratch.traverse(object => { if (object.isMesh && object.userData.part === 'water') root.userData.waterSurfaces.push(object); });
      const bodies = waterBodies(plan), receiving = new Map(rippleSources(plan).map(b => [b.id,b]));
      const rows = [], surfaces = [], submerged = [], simulations = new Map(), tints = new Map();
      const poolBody = bodies.find(b => b.id === (site.pool?.id || 'pool:0'));
      // Library map loads mutate their material. Clone only after all pool
      // finishes have resolved, so a first build keeps every late-loaded map.
      await Promise.all([...mats.values()].map(material => material.userData.ready));
      // Only receiving-material partitioning is canonical. Keep the caller's
      // terrain grid, texture budget and nonreceiving content at its own tier.
      for (const body of receiving.values()) if (bakeSource || tier === 'high' || tier === 'max') {
        const holes = body.id === poolBody?.id ? bodies.filter(b => b !== poolBody).map(b => b.polygon) : [];
        simulations.set(body.id, createWaterSimulation({...body, holes}));
      }
      pendingSimulations = new Map(simulations);
      const driven = new Set(bakeSource ? [] : waterDrives(plan).map(row => row.bodyId));
      const sourced = new Map();
      for (const mesh of root.userData.waterSurfaces) {
        const source = mesh.material, id = mesh.userData.pieceId;
        const body = receiving.get(id), separate = !!body || driven.has(id);
        await source.userData.ready;
        let row = separate && sourced.get(id);
        const cacheKey = 'water-surface:' + source.uuid + ':' + tier;
        if (!row && !separate && mats.has(cacheKey)) {
          const material = mats.get(cacheKey);
          row = {material, uniforms:material.userData.waterSurface};
        }
        if (!row) {
          row = surfaceMaterial(source, body, {tier, simulation:simulations.get(body?.id)});
          row.bodyId = separate ? id : null;
          if (driven.has(id)) setWaterDriveGains(row.uniforms, null, true);
          mats.set(separate ? 'water-ripples:' + id : cacheKey, row.material);
          if (separate) sourced.set(id, row);
          if (body) {
            rows.push(row);
            row.mesh = mesh;
            if (row.simulation) {
              pendingSimulations.delete(body.id);
              row.material.addEventListener('dispose', () => row.simulation.dispose());
            }
          }
        }
        mesh.material = row.material;
        if (tier !== 'low') {
          reflectionMaterial(row.material, 'water', mesh.userData.pieceId);
          const basin = bodies.find(b=>b.id===mesh.userData.pieceId);
          const centre = [0,1].map(k=>(Math.min(...basin.polygon.map(p=>p[k]))+Math.max(...basin.polygon.map(p=>p[k])))/2);
          const values = new Float32Array(mesh.geometry.attributes.position.count*3);
          for (let i=0;i<values.length;i+=3) values.set([centre[0]*FT,basin.height*FT,-centre[1]*FT],i);
          mesh.geometry.setAttribute('reflectionBodyCentre', new THREE.BufferAttribute(values,3));
        }
        tints.set(mesh.userData.pieceId, row.material.color);
        if (!surfaces.some(s => s.material === row.material)) surfaces.push(row);
      }
      scratch.traverse(mesh => {
        if (!mesh.isMesh || mesh.userData.part === 'water' || !poolBody) return;
        // Ledges/steps can also label a finish slot 'coping', below water.
        // Only the pool/spa rim is an always-above-water paving surface.
        if (mesh.userData.bakePart === 'coping' && ['pool', 'spa'].includes(mesh.userData.kind)) {
          mesh.material = groundMat(mesh.material, mesh.geometry);
          return;
        }
        const body = bodies.find(b => b.id === mesh.userData.waterBody) || poolBody;
        const simulation = simulations.get(body.id), source = mesh.material;
        const peers = simulation ? [] : bodies.filter(b => b.height === body.height && !simulations.has(b.id));
        const moving = peers.filter(b => receiving.has(b.id));
        const regions = moving.length && peers.length > 1 ? peers.map(b => ({polygon:b.polygon,
          motion:sourced.get(b.id)?.uniforms.waterMotion || {value:new THREE.Vector3()}})) : [];
        const key = 'underwater:' + source.uuid + ':' + (bakeSource ? 'bake' : tier) + ':' + (simulation ? body.id + ':' + sourced.get(body.id).material.uuid : body.height)
          + (moving.length ? ':chop:' + moving.map(b => sourced.get(b.id).material.uuid).join(':') : '')
          + (driven.has(body.id) ? ':drive:' + body.id : '');
        let material = mats.get(key);
        if (!material) {
          const row = underwaterMaterial(source, body, {tier, simulation, tint:tints.get(body.id) || tints.get(poolBody.id),
            motion:sourced.get(body.id)?.uniforms.waterMotion, regions});
          material = row.material; mats.set(key, material);
        }
        mesh.material = material;
        if (driven.has(body.id)) setWaterDriveGains(material.userData.underwater, null, true);
        if (!submerged.some(s => s.material === material)) submerged.push({material, bodyId:driven.has(body.id) ? body.id : null, uniforms:material.userData.underwater,
          tint:tints.get(body.id) || tints.get(poolBody.id)});
      });
      if (surfaces.length) {
        let waterLook = resolvedLook('water', site.look?.water);
        let lookColor = waterLook.color ? new THREE.Color(waterLook.color) : null;
        const lookState = { clock: null, gust: 1 };
        let currentPlan = plan;
        const drivers = new Map(), gains = new Map();
        const waterRows = [...surfaces, ...submerged];
        const updateDrives = (nextPlan, states, stale, seconds) => {
          const pool = nextPlan?.site?.pool, features = pool?.features;
          let hasDrive = pool?.drive != null;
          for (let i = 0; !hasDrive && i < (features?.length || 0); i++) {
            hasDrive = features[i].kind === 'spa' && features[i].drive != null;
          }
          if (!hasDrive && !drivers.size) return;
          gains.clear();
          if (hasDrive) for (const {bodyId, drive} of waterDrives(nextPlan)) {
            if (!drivers.has(bodyId)) drivers.set(bodyId, createWaterDrive(drive, {low:tier === 'low'}));
            const t = drivers.get(bodyId).update(states, stale, seconds, drive);
            gains.set(bodyId, driveGains(waterLook, drive, t));
          }
          for (const row of waterRows) setWaterDriveGains(row.uniforms, gains.get(row.bodyId) || null);
        };
        const applyTint = () => {
          for (const row of submerged) {
            if (row.uniforms.waterTint && row.tint) row.uniforms.waterTint.value.copy(lookColor || row.tint);
          }
        };
        const water = {rows, surfaces, submerged, simulations,
          setPlan(nextPlan) { currentPlan = nextPlan; },
          setLook(nextLook) {
            waterLook = resolvedLook('water', nextLook);
            lookColor = waterLook.color ? new THREE.Color(waterLook.color) : null;
            applyTint();
          },
          update(fixtures, seconds, {renderer, camera, sun = 3, sunDirection, weather, states = {}, stale = true, plan: nextPlan = currentPlan} = {}) {
            updateDrives(nextPlan, states, stale, seconds);
            updateRipples(rows, fixtures, seconds, tier);
            updateChop(rows, fixtures, seconds, tier);
            updateWaterLook(waterRows, waterLook, weather, seconds, tier, lookState);
            for (const {material, uniforms} of surfaces) {
              // A live Library edit can restore the slot's opaque parameters.
              // The water interface always retains its Fresnel alpha contract.
              if (!material.transparent || material.depthWrite) {
                material.transparent = true; material.depthWrite = false; material.needsUpdate = true;
              }
              uniforms.waterBaseOpacity.value = Math.max(.0001, material.opacity);
            }
            for (const row of waterRows) {
              row.uniforms.waterTime.value = tier === 'low' ? 0 : seconds;
              if (row.uniforms.waterSun) row.uniforms.waterSun.value = sun;
              if (row.uniforms.waterSunDirection && sunDirection) row.uniforms.waterSunDirection.value.copy(sunDirection);
              if (row.uniforms.waterTint && row.tint) row.uniforms.waterTint.value.copy(lookColor || row.tint);
            }
            for (const row of rows) row.simulation?.update(renderer, seconds, row.uniforms, {camera, mesh:row.mesh});
          },
        };
        applyTint();
        Object.defineProperty(root.userData, 'water', {value:water});
        if (rows.length) Object.defineProperty(root.userData, 'ripples', {value:water});
      }
    }
    const stop = part('batch');
    offsetSurfaceUvParts(uvParts.splice(0));
    // Full trees/cards own their materials and viewing domains. Everything else
    // batches only inside its part, so no later edit can replace a sibling buffer.
    if (name !== 'plants' && name !== 'grass' && !(name === 'retaining_walls' && padParts)) mergeStatic(scratch);
    if (name === 'pool') for (const row of root.userData.water?.rows || []) {
      // mergeStatic replaces the original surface objects. Visibility must use
      // the live render mesh and its mounted world transform, not a detached one.
      row.mesh = scratch.children.find(mesh => mesh.material === row.material) || row.mesh;
    }
    if (name === 'terrain') {
      // mergeStatic combines the distant continuation pieces into one mesh and
      // skips the viewingWalls='terrain' sampled grid; carry the tag onto the
      // live mesh(es) so Wireframe can hide the skirt without hiding the lot.
      for (const child of scratch.children) {
        if (child.isMesh && (child.userData.distantGround || child.userData.merged)) {
          child.userData.distantGround = true;
        }
      }
    }
    stop();
    for (const child of [...scratch.children]) { child.userData.yardPart = name; root.add(child); }
    activeScratch = null;
  }
  // Keys are taken after the builds: furniture's key includes imported-model metadata
  // that its loads resolve. Reused parts keep the key they were built with.
  const built = !bakeSource && (!reused.has('furniture') || !reused.has('fireplaces')) ? yardPartKeys(plan, kit, tier, keyOptions) : keys;
  root.userData.yardPartKeys = Object.fromEntries(YARD_PARTS.map(name => [name, reused.has(name) ? previousKeys[name] : built[name]]));
  root.userData.padEdgeKeys = reused.has('retaining_walls') ? previous.userData.padEdgeKeys : padKeys;
  root.userData.yardReusedParts = [...reused.keys()].filter(name => YARD_PARTS.includes(name));
  root.userData.yardRebuiltParts = YARD_PARTS.filter(name => !reused.has(name));
  if (bakedGround) {
    const lawn = site.lot?.length >= 3 ? mat('terrain_lawn') : null;
    let outskirts = null;
    // The bake holds one ground, so the street must never rebuild it: the renderer
    // parents its batches to this root, and a stored light layout identifies a
    // receiver by its ancestors. Hide the flat distance and fill what is left of
    // the neighbourhood's rectangular hole beside the bake's disc.
    root.userData.showNeighbourhood = on => {
      for (const child of root.children) if (child.userData.distantGround) child.visible = !on;
      if (on && !outskirts && lawn) {
        const [x0,y0,x1,y1] = yardRect(plan), outline = [[x0,y0],[x1,y0],[x1,y1],[x0,y1]], disc = groundDisc();
        if (outline.every(p => inside(p, disc))) return;
        let receiver = disc;
        for (let i = 0; i < 4 && receiver.length; i++) receiver = clipHalf(receiver, outline[i], outline[(i+1)%4], 1);
        // The receiver's lattice gives both sides of the join the same heights.
        const geometry = terrainGeometry(plan, outline, tier, {holes:[disc, ...(pool ? [pool] : []), ...spas], offset:-.04, skirts:true,
          gridOrigin:receiver.length ? [0,1].map(k => Math.min(...receiver.map(p => p[k]))) : null});
        if (!geometry.index.count) { geometry.dispose(); return; }
        outskirts = surfaceMesh(root, geometry, lawn, null, null, yardRef('lawn'), 'lawn');
        offsetSurfaceUvParts(uvParts.splice(0));
        Object.assign(outskirts.userData, {noBake:true, terrain:true, yardPart:'outskirts'});
        geometry.userData.bakeExcluded = true;
        tintGrade(geometry, false);
        // Not writeWeatherOpen: that cancels the yard's own pass when it is still running.
        for (const _ of weatherOpenSteps(outskirts, skyCover, root.parent ? 1 : FT)) {}
      }
      if (outskirts) outskirts.visible = !!on;
    };
    root.userData.showNeighbourhood(!!stage.neighbourhood);
  }
  // Commit only after twin_view's revision check. Until then the live scene
  // owns reused groups and can survive a failed/superseded asynchronous rebuild.
  // A pending build owns its references too; cancelling it must release only
  // those references, even while its materials are shared with a live yard.
  for (const objects of reused.values()) for (const object of objects)
    for (const variant of object.userData.bedVariants || []) useVariant(variant);
  root.userData.adoptParts = ({exposure = true} = {}) => {
    if (neutralGroup && !neutralAdopted) {
      neutralAdopted = true;
      if (prevNeutral) neutralHandoffs.set(prevNeutral, neutralGroup);
      neutralGroup.userData.adoptParts?.({exposure});
      collectOutsideReceivers?.();
    }
    for (const objects of reused.values()) for (const object of objects) root.add(object);
    if (reused.has('furniture')) lamps?.take(lampRecordsOf(previous));
    for(const cell of root.children)for(const entry of cell.userData.handPlantEntries || [])
      Object.defineProperty(entry.carrier.userData,'plantRenderCell',{value:cell,writable:true,configurable:true});
    if (grassCommit) { const fn = grassCommit; grassCommit = null; fn(); }
    for (const { object, index, position } of plantPlacements) {
      object.position.set(...position); object.userData.yardPlantIndex = index;
      // A viewer may have frozen this reused plant's local matrix. Cover
      // sampling below must see its new placement before the next frame.
      object.updateMatrix();
      if (viewing) object.name = `tree:${index}`;
    }
    root.userData.plantCosts?.refresh();
    // Stable part order (and stable order within a part) keeps chart packing deterministic.
    const order = o => YARD_PARTS.indexOf(o.userData.yardPart);
    for (const [name, objects] of reused) {
      if (name.startsWith('pad:')) for (const object of objects) object.userData.yardPart = 'retaining_walls';
      else if (name.startsWith('grass:')) for (const object of objects) object.userData.yardPart = 'grass';
    }
    root.children.sort((a, b) => order(a) - order(b) || (a.userData.yardPart === 'plants'
      ? (a.userData.yardPlantIndex ?? Infinity) - (b.userData.yardPlantIndex ?? Infinity)
        || String(a.userData.bedPlantsFor || '').localeCompare(String(b.userData.bedPlantsFor || '')) : 0));
    if (padParts) {
      const padOrder = (site.terraces || []).map((p, i) => p.id || String(i));
      const walls = root.children.filter(o => o.userData.yardPart === 'retaining_walls')
        .sort((a, b) => padOrder.indexOf(a.userData.padEdgeId) - padOrder.indexOf(b.userData.padEdgeId));
      let index = 0;
      root.children = root.children.map(o => o.userData.yardPart === 'retaining_walls' ? walls[index++] : o);
    }
    // The material map started as a copy of the previous yard's, so reused parts keep their
    // materials. Drop what no mesh uses any more (a replaced slot material and its maps),
    // keeping borrowed source dependencies plus the tree and plant-card caches that later
    // builds reuse by key; the previous yard's release then frees the dropped ones.
    const used = new Set();
    const retain = m => {
      for (let cur = m; cur && !used.has(cur); cur = sourceMaterialOf(cur)) used.add(cur);
    };
    root.traverse(o => { for (const m of o.material ? [].concat(bakeAuthoredMaterial(root, o) || o.material) : []) retain(m); });
    for (const mesh of outsideReceivers?.children || []) retain(mesh.material);
    const plantLooks = new Set([...(site.planting || []).map(p => plantLookKey(p, plantSpeciesMap())),
      ...bedPlantRecords(plan, plantMixMap()).flatMap(r => r.plants.map(p => p.look.key))]);
    const variantKeys = new Set([
      ...(site.planting || []).filter(p=>p.preset&&!p.asset?.startsWith('import-')).map(p=>plantGenerationKey(plantLookKey(p,plantSpeciesMap()),p.seed??1)),
      ...bedPlantRecords(plan, plantMixMap()).flatMap(r => r.plants.filter(p => !p.look.asset)
        .flatMap(p => [1000,1001,1002].map(seed => plantGenerationKey(p.look.key,seed))))]);
    for (const [key, material] of mats) if (key.startsWith('tree:plant-generation:') && !variantKeys.has(key)) {
      mats.delete(key);
    }
    // Check the owner maps as well: a cancelled sibling can have introduced a
    // key absent from this yard's material map.
    for (const material of new Set(mats.values())) for (const [key, variant] of material.bedVariants || [])
      if (!variantKeys.has(key) && !variant.users.size) variant.dispose();
    for (const [key, material] of [...mats]) if (!used.has(material) &&
      (material.userData.plantSpeciesLook && !plantLooks.has(material.userData.plantSpeciesLook) ||
       key.startsWith('plant_card:') && (material.userData.plantCardKind || (key.endsWith(',"baked-surface"]') ? 'baked' : key.endsWith(',"live-surface"]') ? 'live' : 'plain')) !== cardKind ||
       !key.startsWith('tree:') && !key.startsWith('plant_card:'))) mats.delete(key);
    if (exposure) writeWeatherOpen(root, skyCover, root.parent ? 1 : FT);
    if (!bakeSource) for (const child of root.children) child.userData.scheduleBedPlantCards?.();
  };
  const stopMaterials = part('materials');
  await Promise.all([...mats.values()].map(m => m.userData.ready));
  stopMaterials();
  let triangles = 0;
  for (const object of [root, ...[...reused.values()].flat()]) object.traverse(o => { if (o.isMesh) triangles += (o.geometry.index?.count || o.geometry.attributes.position.count) / 3 * (o.isInstancedMesh ? o.count : 1); });
  // EZ-Tree textures are shared by its module, unlike all other yard resources.
  const releasedMaterials = new Set();
  root.userData.releasePlants = (keepMaterials = new Set()) => {
    releaseBakePool();
    const keep = expandKeepMaterials(keepMaterials);
    for (const variant of variants) {
      variant.users.delete(root);
      if (!variant.users.size) variant.dispose();
    }
    variants.clear();
    if (pendingJointMesh) {
      const dead = pendingJointMesh;
      pendingJointMesh = null;
      disposeObject(dead, { keepMaterials: keep });
    }
    const materialTextures = m => [
      ...Object.values(m).filter(v => v?.isTexture),
      ...[m.userData?.plantSurfaceMap].filter(v => v?.isTexture),
    ];
    const keptCasters = new Set([...keep].map(m => m.userData?.plantCaster).filter(Boolean));
    const castersToDispose = new Set();
    const textures = new Set(), disposed = new Set(), kept = new Set([...keep].flatMap(materialTextures));
    for (const [key, material] of mats) if (!keep.has(material) && !releasedMaterials.has(material)) {
      releasedMaterials.add(material);
      disposed.add(material);
      material.dispose();
      const caster = material.userData?.plantCaster;
      if (caster && !keptCasters.has(caster)) castersToDispose.add(caster);
      // EZ-Tree's module retains its bark/leaf textures, even after this view.
      if (!key.startsWith('tree:') && !key.startsWith('model:plant:') && !material.userData?.borrowedMaps)
        for (const value of materialTextures(material)) if (!kept.has(value)) textures.add(value);
    }
    textures.forEach(t => t.dispose());
    castersToDispose.forEach(c => c.dispose());
    if (neutralGroup && !neutralReleased) {
      neutralReleased = true;
      const keepNeutral = new Set(keep);
      const retainLiveNeutral = source => {
        const seen = new Set();
        while (source && neutralHandoffs.has(source) && !seen.has(source)) {
          seen.add(source);
          source = neutralHandoffs.get(source);
        }
        if (!source || seen.has(source) || source.userData.disposed) return;
        for (const m of expandKeepMaterials(source.userData.materials?.values())) keepNeutral.add(m);
        source.traverse(o => { for (const m of o.material ? [].concat(o.material) : []) for (const dep of expandKeepMaterials([m])) keepNeutral.add(dep); });
      };
      retainLiveNeutral(neutralHandoffs.get(neutralGroup));
      // A cancelled sibling still shares materials with the predecessor's live
      // successor, even after that predecessor has been released.
      if (!neutralAdopted) retainLiveNeutral(prevNeutral);
      const disposedNeutral = neutralGroup.userData.releasePlants?.(keepNeutral);
      disposeObject(neutralGroup, { keepMaterials: keepNeutral, skipMaterials: disposedNeutral });
    }
    return disposed;
  };
  // Snapshot after loads have resolved imported model metadata. Never compare
  // against a mutable old plan/kit; editor operations can update them in place.
  root.userData.yardKey = JSON.stringify(built);
  root.userData.yardMaterialKey = yardMaterialKey(plan, kit, tier);
  root.userData.yardEdgeKey = JSON.stringify(TIERS[tier].edgeGrass ? (site.edges || []).map(e => e.polygon || e.points || e.polyline || []) : null);
  writeWeatherOpen(root, skyCover, FT);
  if (!bakeSource) captureBakeMaterials(root);
  if (!bakeSource && !modelSource) {
    let neutral;
    neutral = await buildYard(withoutSurfaceMaterials(plan), {...kit,manifest:{}}, tier, {viewing, stage, skyCover, bakeSource: true, previous: prevNeutral});
    neutralGroup = neutral.group;
    Object.defineProperty(root.userData, 'bakeNeutral', { value: neutralGroup });
    if (stage.neighbourhood && !bakedGround) {
      // Preserve the authored lawn finish for reach and rendering the bake.
      // These receivers stay detached while the scenery draws its own terrain.
      outsideReceivers = new THREE.Group(); outsideReceivers.name = root.name;
      outsideReceivers.matrixAutoUpdate = false;
      const lawn = mat('lawn');
      collectOutsideReceivers = () => {
        if (!outsideReceivers || outsideReceivers.children.length) return;
        for (const child of neutralGroup.children) {
          if (!child.userData.distantGround) continue;
          const copy = child.clone(false);
          copy.geometry = child.geometry.clone(); copy.material = lawn;
          copy.userData.bakeOnlyReceiver = true;
          outsideReceivers.add(copy);
        }
      };
      collectOutsideReceivers();
      if (lawn?.userData.ready) await lawn.userData.ready;
    }
    // Keep the neutral bake copy clipped to the same roof drip line whenever
    // a roof edit reuses the drawn yard and re-runs writeWeatherOpen.
    root.userData.bakeCoverSteps = function* (nextCover, scale, matrixWorld) {
      yield* weatherOpenSteps(neutral.group, nextCover, scale, null, {matrixWorld});
    };
    root.userData.syncBakeCover = (...args) => { for (const _ of root.userData.bakeCoverSteps(...args)) {} };
    // Hand bakeSource a fresh geometry clone so atlas preparation and
    // releaseBakeSource never mutate or dispose neutral.group across roof edits.
    // Neutral materials stay shared verbatim (preserving onBeforeCompile,
    // customProgramCacheKey and userData links) and are retained across
    // releaseBakeSource until neutralGroup itself is released.
    const cloneNeutral = node => {
      const copy = node.clone(false);
      if (copy.geometry) copy.geometry = copy.geometry.clone();
      for (const child of node.children) copy.add(cloneNeutral(child));
      return copy;
    };
    const retainNeutralMaterials = () => {
      const owned = new Set(neutral.group.userData.materials?.values() || []);
      neutral.group.traverse(o => { for (const m of o.material ? [].concat(o.material) : []) owned.add(m); });
      return owned;
    };
    registerBakeSource(root, () => cloneNeutral(neutral.group), {extras:false, retainMaterials: retainNeutralMaterials,
      extraReceivers: outsideReceivers ? () => {
        if (!outsideReceivers?.children.length) return null;
        // Alpha classification names the entire path. Give the detached
        // receiver the same named ancestors as the drawn skirt would have.
        outsideReceivers.removeFromParent();
        let parent = outsideReceivers;
        for (let ancestor = root.parent; ancestor && !ancestor.isScene; ancestor = ancestor.parent) {
          if (!ancestor.name) continue;
          const shell = new THREE.Group(); shell.name = ancestor.name;
          shell.add(parent); parent = shell;
        }
        outsideReceivers.matrix.copy(root.matrixWorld);
        outsideReceivers.updateMatrixWorld(true);
        return outsideReceivers;
      } : null});
    if (!reused.has('grass') && root.userData.grass?.tiles?.length) await yieldMacrotask();
  }
  if (!bakeSource && !previous) for (const child of root.children) child.userData.scheduleBedPlantCards?.();
  if (!bakeSource) root.userData.plantCosts = createPlantCosts(root, plan, bedPlantRecords(plan, plantMixMap()), tier);
  trackingMats = false;
  root.userData.materials = backingMats;
  return { group: root, triangles };
  } catch (error) {
    cleanupRejected();
    throw error;
  }
}
