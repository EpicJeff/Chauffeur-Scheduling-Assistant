import * as THREE from 'three';
import { GLTFExporter } from 'three/addons/exporters/GLTFExporter.js';
import { bakeMatrix } from './objects.js';

function updateFromTop(node) {
  let top = node;
  while (top?.parent) top = top.parent;
  top?.updateMatrixWorld(true);
}

function pieceStats(node) {
  let hasMesh = false;
  let triangles = 0;
  node.traverse(o => {
    if (!o.isMesh || !o.geometry) return;
    hasMesh = true;
    const count = o.geometry.index?.count || o.geometry.attributes.position?.count || 0;
    triangles += (count / 3) * (o.isInstancedMesh ? o.count : 1);
  });
  return { hasMesh, triangles: Math.round(triangles) };
}

/**
 * Walk down from `root` through single-child non-mesh wrapper nodes.
 * The children of the first branching node are the pieces; mesh-less pieces are dropped.
 * A single-piece file returns a one-element array.
 */
export function findPieces(root) {
  if (!root) return [];
  let cur = root;
  while (!cur.isMesh && cur.children?.length === 1) {
    cur = cur.children[0];
  }
  const candidates = (!cur.isMesh && (cur.children?.length || 0) > 1) ? cur.children : [cur];
  const pieces = [];
  for (const node of candidates) {
    const { hasMesh, triangles } = pieceStats(node);
    if (!hasMesh) continue;
    const label = String(node.name || '').trim();
    pieces.push({
      node,
      name: label || `Piece ${pieces.length + 1}`,
      triangles,
    });
  }
  return pieces;
}

/**
 * Measure a piece's world-space bounding size [width, height, depth] in metres,
 * including every ancestor wrapper's scale and rotation.
 */
export function pieceWorldSize(node) {
  if (!node) return [0, 0, 0];
  updateFromTop(node);
  const box = new THREE.Box3().setFromObject(node);
  if (box.isEmpty()) return [0, 0, 0];
  return box.getSize(new THREE.Vector3()).toArray();
}

/**
 * Create a lightweight world-positioned clone of `node` for thumbnail rendering
 * without detaching `node` from its parent hierarchy. Shares geometries/materials;
 * callers must not dispose the clone's geometries or materials.
 */
export function wrapPieceForWorld(node) {
  updateFromTop(node);
  const clone = node.clone(true);
  clone.matrixAutoUpdate = false;
  clone.matrix.copy(node.matrixWorld);
  clone.matrixWorld.copy(node.matrixWorld);
  const wrapper = new THREE.Group();
  wrapper.add(clone);
  wrapper.updateMatrixWorld(true);
  return wrapper;
}

/**
 * Produce a safe relative .glb filename accepted by twin_imports.path_name.
 */
export function safePieceFilename(name, index = 0) {
  const stem = String(name || '')
    .replace(/[^a-zA-Z0-9 _-]+/g, '_')
    .replace(/^[._\s]+/, '')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 80);
  return `${stem || `piece_${index + 1}`}.glb`;
}

/**
 * Clone `node`, bake its world matrix (including every wrapper's scale/rotation)
 * and re-centre to bottom centre, export a binary GLB preserving userData extras,
 * and dispose every geometry and material created during the export.
 */
export async function exportPiece(node) {
  if (!node) throw new Error('No model piece to export.');
  updateFromTop(node);
  const worldBox = new THREE.Box3().setFromObject(node);
  const recenter = new THREE.Matrix4();
  if (!worldBox.isEmpty()) {
    const centre = worldBox.getCenter(new THREE.Vector3());
    recenter.makeTranslation(-centre.x, -worldBox.min.y, -centre.z);
  }

  let hasDynamicMesh = false;
  node.traverse(o => {
    if (!o.isMesh) return;
    if (o.isSkinnedMesh || o.isInstancedMesh || Object.keys(o.geometry?.morphAttributes || {}).length > 0) {
      hasDynamicMesh = true;
    }
  });

  const createdGeometries = new Set();
  const createdMaterials = new Set();
  const materialMap = new Map();

  const cloneMaterial = mat => {
    if (!mat) return mat;
    if (!materialMap.has(mat)) {
      const copy = mat.clone();
      materialMap.set(mat, copy);
      createdMaterials.add(copy);
    }
    return materialMap.get(mat);
  };

  try {
    const clone = node.clone(true);
    let target = clone;

    if (!hasDynamicMesh) {
      const walk = (src, dst) => {
        dst.position.set(0, 0, 0);
        dst.quaternion.identity();
        dst.scale.set(1, 1, 1);
        dst.updateMatrix();
        if (src.isMesh && src.geometry) {
          const geo = src.geometry.clone();
          const baked = recenter.clone().multiply(src.matrixWorld);
          bakeMatrix(geo, baked);
          dst.geometry = geo;
          createdGeometries.add(geo);
        }
        if (src.material) {
          dst.material = Array.isArray(src.material)
            ? src.material.map(cloneMaterial)
            : cloneMaterial(src.material);
        }
        const count = Math.min(src.children.length, dst.children.length);
        for (let i = 0; i < count; i++) walk(src.children[i], dst.children[i]);
      };
      walk(node, clone);
      clone.updateMatrixWorld(true);
    } else {
      const walkDynamic = (src, dst) => {
        if (src.isMesh && src.geometry) {
          const geo = src.geometry.clone();
          dst.geometry = geo;
          createdGeometries.add(geo);
        }
        if (src.material) {
          dst.material = Array.isArray(src.material)
            ? src.material.map(cloneMaterial)
            : cloneMaterial(src.material);
        }
        const count = Math.min(src.children.length, dst.children.length);
        for (let i = 0; i < count; i++) walkDynamic(src.children[i], dst.children[i]);
      };
      walkDynamic(node, clone);
      const wrapper = new THREE.Group();
      const parentWorld = node.parent ? node.parent.matrixWorld : new THREE.Matrix4();
      const mat = recenter.clone().multiply(parentWorld);
      mat.decompose(wrapper.position, wrapper.quaternion, wrapper.scale);
      wrapper.add(clone);
      wrapper.updateMatrixWorld(true);
      target = wrapper;
    }

    const exporter = new GLTFExporter();
    const buffer = await exporter.parseAsync(target, { binary: true, onlyVisible: true });
    if (!(buffer instanceof ArrayBuffer)) {
      throw new Error('Could not export this model piece as a binary GLB.');
    }
    return buffer;
  } finally {
    for (const geo of createdGeometries) geo.dispose();
    for (const mat of createdMaterials) mat.dispose();
  }
}
