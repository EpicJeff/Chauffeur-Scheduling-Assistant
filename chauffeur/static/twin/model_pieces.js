import * as THREE from 'three';
import { GLTFExporter } from 'three/addons/exporters/GLTFExporter.js';
import * as SkeletonUtils from 'three/addons/utils/SkeletonUtils.js';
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

function isVisibleInSubtree(obj, root, subtreeNodes) {
  if (!obj || !subtreeNodes.has(obj)) return false;
  for (let cur = obj; cur; cur = cur.parent) {
    if (!cur.visible) return false;
    if (cur === root) return true;
  }
  return false;
}

function skinBonesInside(mesh, root, subtreeNodes) {
  const bones = mesh.skeleton?.bones;
  return Array.isArray(bones) && bones.length > 0
    && bones.every(bone => isVisibleInSubtree(bone, root, subtreeNodes));
}

function bakeSkinnedGeometry(src) {
  const geo = src.geometry.clone();
  const hasSkeleton = !!(src.skeleton?.bones?.length && geo.attributes.skinIndex && geo.attributes.skinWeight);
  const pos = geo.attributes.position;
  if (pos) {
    const v = new THREE.Vector3();
    for (let i = 0; i < pos.count; i++) {
      if (hasSkeleton) src.getVertexPosition(i, v);
      else THREE.Mesh.prototype.getVertexPosition.call(src, i, v);
      pos.setXYZ(i, v.x, v.y, v.z);
    }
    pos.needsUpdate = true;
  }
  const norm = geo.attributes.normal;
  if (norm && hasSkeleton) {
    const n4 = new THREE.Vector4();
    const n3 = new THREE.Vector3();
    for (let i = 0; i < norm.count; i++) {
      n4.set(norm.getX(i), norm.getY(i), norm.getZ(i), 0);
      src.applyBoneTransform(i, n4);
      n3.set(n4.x, n4.y, n4.z);
      if (n3.lengthSq() > 0) n3.normalize();
      norm.setXYZ(i, n3.x, n3.y, n3.z);
    }
    norm.needsUpdate = true;
  }
  const tang = geo.attributes.tangent;
  if (tang && hasSkeleton) {
    const t4 = new THREE.Vector4();
    const t3 = new THREE.Vector3();
    for (let i = 0; i < tang.count; i++) {
      const w = tang.getW(i);
      t4.set(tang.getX(i), tang.getY(i), tang.getZ(i), 0);
      src.applyBoneTransform(i, t4);
      t3.set(t4.x, t4.y, t4.z);
      if (t3.lengthSq() > 0) t3.normalize();
      tang.setXYZW(i, t3.x, t3.y, t3.z, w);
    }
    tang.needsUpdate = true;
  }
  geo.deleteAttribute('skinIndex');
  geo.deleteAttribute('skinWeight');
  geo.morphAttributes = {};
  geo.computeBoundingBox();
  geo.computeBoundingSphere();
  return geo;
}

function replaceWithStaticMesh(dst, geometry, material, { zeroTransform = false } = {}) {
  const staticMesh = new THREE.Mesh(geometry, material);
  THREE.Object3D.prototype.copy.call(staticMesh, dst, false);
  if (zeroTransform) {
    staticMesh.position.set(0, 0, 0);
    staticMesh.quaternion.identity();
    staticMesh.scale.set(1, 1, 1);
    staticMesh.updateMatrix();
  }
  while (dst.children.length) staticMesh.add(dst.children[0]);
  if (dst.parent) {
    const parent = dst.parent;
    const idx = parent.children.indexOf(dst);
    parent.add(staticMesh);
    dst.removeFromParent();
    if (idx >= 0) {
      const curIdx = parent.children.indexOf(staticMesh);
      if (curIdx !== idx) {
        parent.children.splice(curIdx, 1);
        parent.children.splice(idx, 0, staticMesh);
      }
    }
  }
  return staticMesh;
}

/**
 * Clone `node`, bake its world matrix (including every wrapper's scale/rotation)
 * and re-centre to bottom centre, export a binary GLB preserving userData extras,
 * and dispose every geometry and material created during the export.
 */
export async function exportPiece(node) {
  if (!node) throw new Error('No model piece to export.');
  updateFromTop(node);

  const subtreeNodes = new Set();
  node.traverse(o => subtreeNodes.add(o));

  const keptSkins = new Set();
  const bakedSkins = new Set();
  let hasOtherDynamic = false;
  node.traverse(o => {
    if (!o.isMesh) return;
    if (o.isSkinnedMesh) {
      if (skinBonesInside(o, node, subtreeNodes)) keptSkins.add(o);
      else bakedSkins.add(o);
    } else if (o.isInstancedMesh || Object.keys(o.geometry?.morphAttributes || {}).length > 0) {
      hasOtherDynamic = true;
    }
  });
  const hasDynamicMesh = keptSkins.size > 0 || hasOtherDynamic;

  const worldBox = new THREE.Box3().setFromObject(node, keptSkins.size > 0 || bakedSkins.size > 0);
  const recenter = new THREE.Matrix4();
  if (!worldBox.isEmpty()) {
    const centre = worldBox.getCenter(new THREE.Vector3());
    recenter.makeTranslation(-centre.x, -worldBox.min.y, -centre.z);
  }

  const createdGeometries = new Set();
  const createdMaterials = new Set();
  const createdSkeletons = new Set();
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

  const cloneMaterials = mat => (Array.isArray(mat) ? mat.map(cloneMaterial) : cloneMaterial(mat));

  try {
    let clone;
    if (keptSkins.size > 0) {
      const missingSkeletons = [];
      for (const mesh of bakedSkins) {
        if (!mesh.skeleton) {
          mesh.skeleton = new THREE.Skeleton([]);
          missingSkeletons.push(mesh);
        }
      }
      try {
        clone = SkeletonUtils.clone(node);
      } finally {
        for (const mesh of missingSkeletons) mesh.skeleton = undefined;
      }
      clone.traverse(o => {
        if (o.isSkinnedMesh && o.skeleton) createdSkeletons.add(o.skeleton);
      });
    } else {
      clone = node.clone(true);
    }
    let target = clone;

    if (!hasDynamicMesh) {
      const walk = (src, dst) => {
        let out = dst;
        if (bakedSkins.has(src) && src.geometry) {
          const geo = bakeSkinnedGeometry(src);
          const baked = recenter.clone().multiply(src.matrixWorld);
          bakeMatrix(geo, baked);
          createdGeometries.add(geo);
          const mat = src.material ? cloneMaterials(src.material) : dst.material;
          out = replaceWithStaticMesh(dst, geo, mat, { zeroTransform: true });
          if (dst === clone) clone = out;
        } else {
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
            dst.material = cloneMaterials(src.material);
          }
        }
        const count = Math.min(src.children.length, out.children.length);
        for (let i = 0; i < count; i++) walk(src.children[i], out.children[i]);
      };
      walk(node, clone);
      clone.updateMatrixWorld(true);
      target = clone;
    } else {
      const walkDynamic = (src, dst) => {
        let out = dst;
        if (bakedSkins.has(src) && src.geometry) {
          const geo = bakeSkinnedGeometry(src);
          createdGeometries.add(geo);
          const mat = src.material ? cloneMaterials(src.material) : dst.material;
          out = replaceWithStaticMesh(dst, geo, mat);
          if (dst === clone) clone = out;
        } else {
          if (src.isMesh && src.geometry) {
            const geo = src.geometry.clone();
            dst.geometry = geo;
            createdGeometries.add(geo);
          }
          if (src.material) {
            dst.material = cloneMaterials(src.material);
          }
        }
        const count = Math.min(src.children.length, out.children.length);
        for (let i = 0; i < count; i++) walkDynamic(src.children[i], out.children[i]);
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
    for (const skel of createdSkeletons) skel.dispose();
    for (const geo of createdGeometries) geo.dispose();
    for (const mat of createdMaterials) mat.dispose();
  }
}
