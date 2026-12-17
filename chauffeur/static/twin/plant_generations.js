// Shared procedural sources. A species revision covers its base/options/season;
// mix revisions change placement, not the generated tree.
import * as THREE from 'three';
import { rememberBedPlantMetric, bedPlantMaterialKey } from './bed_plant_metrics.js';
export const plantGenerationKey = (look, seed) => 'tree:plant-generation:' + JSON.stringify([look, seed]);

export function branchInstance(source, variant) {
  const geometry = new THREE.BufferGeometry();
  geometry.index = source.index; geometry.attributes = {...source.attributes};
  delete geometry.attributes.weatherOpen;
  geometry.boundingBox = source.boundingBox?.clone() || null;
  geometry.boundingSphere = source.boundingSphere?.clone() || null;
  variant.branchInstances.add(geometry);
  geometry.dispose = () => {
    if (!variant.branchInstances.delete(geometry)) return;
    // CPU owners (notably seasonal shadow pairs) retire immediately while
    // the renderer retains shared GPU buffers until the final source user.
    geometry.dispatchEvent({type:'retire'});
    // THREE deletes every attribute's GPU buffer on geometry disposal. Release
    // only private exposure data while another plant still uses shared buffers.
    // Retain one retired shell per source to release those buffers at final use.
    const previous = variant.retiredBranches.get(source);
    if (previous) {
      const attributes = previous.attributes, index = previous.index;
      previous.attributes = Object.fromEntries(Object.entries(attributes).filter(([key, attr]) => attr !== source.attributes[key]));
      previous.index = index === source.index ? null : index;
      try { THREE.BufferGeometry.prototype.dispose.call(previous); }
      finally { previous.attributes = attributes; previous.index = index; }
    }
    variant.retiredBranches.set(source, geometry);
  };
  return geometry;
}

// Variant branches are shared; only leaves need private per-plant hue buffers.
// Both the material and the yards using a variant participate in its lifetime.
export function plantGeneration(look, seed, mats, makeTree, standardTree) {
  const key = plantGenerationKey(look.key, seed);
  const cachedOwner = mats.get(key) || [...new Set(mats.values())].find(m => m.bedVariants?.has(key));
  const cached = cachedOwner?.bedVariants?.get(key);
  if (cached) { mats.set(key, cachedOwner); return cached; }
  const tree = makeTree(look.preset, seed, look.options, look.season);
  standardTree(tree, mats, look.seasonKind, look.speciesLook);
  tree.updateMatrixWorld(true);
  const bounds = new THREE.Box3().setFromObject(tree), size = bounds.getSize(new THREE.Vector3());
  const meshes = [];
  tree.traverse(o => { if (o.isMesh) meshes.push({geometry: o.geometry, matrix: o.matrixWorld.clone(), material: o.material}); });
  const centre = bounds.getCenter(new THREE.Vector3());
  rememberBedPlantMetric(look, seed, {size:size.toArray(), centre:[centre.x, bounds.min.y, centre.z],
    draws:meshes.reduce((n,m) => n + (Array.isArray(m.material) ? m.geometry.groups.length : 1), 0),
    materials:meshes.flatMap(m => [m.material].flat().map(material => bedPlantMaterialKey(material, look))),
    triangles:meshes.reduce((n, m) => n + (m.geometry.index?.count || m.geometry.attributes.position?.count || 0) / 3, 0)});
  if (!meshes.length) return null;
  const result = {bounds, size, meshes, leaves: tree.seasonLeaves, users: new Set(), branchInstances: new Set(), retiredBranches: new Map()};
  for (const mesh of meshes) if (!mesh.geometry.attributes.seasonLeaf) mesh.geometry.userData.bedVariant = true;
  const owner = meshes[0].material;
  if (!owner.bedVariants) Object.defineProperty(owner, 'bedVariants', {value: new Map()});
  owner.bedVariants.set(key, result); mats.set(key, owner);
  result.dispose = () => {
    if (!owner.bedVariants.delete(key)) return;
    owner.removeEventListener('dispose', result.dispose);
    for (const geometry of [...result.branchInstances, ...result.retiredBranches.values()]) THREE.BufferGeometry.prototype.dispose.call(geometry);
    result.branchInstances.clear(); result.retiredBranches.clear();
    meshes.forEach(m => m.geometry.dispose());
  };
  owner.addEventListener('dispose', result.dispose);
  return result;
}

