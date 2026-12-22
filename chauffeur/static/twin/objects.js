import { cloneMaterial } from './material_clone.js';
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { twinGlass, twinText } from './palette.js';
import { LUCIDE } from '../vendor/lucide/icons.js';
import { anchorsOf, copyPoint, modelFrame } from './model_anchors.js';
import { ownGlow, emissiveCopy } from './own_glow.js';
import { rememberLitParts, holdLitParts, keepLitPartsOnClone } from './lit_extents.js';

const FT = .3048;
export const siteShapeLabels = { beds: 'Planting bed', hardscape: 'Path / hardscape', edges: 'Edge planting', pool: 'Pool', fire_pit: 'Fire pit', fireplaces: 'Outdoor fireplace', fence: 'Fence', yard_rooms: 'Yard room', mow_zones: 'Mowing zone' };
export const siteShapeKinds = Object.keys(siteShapeLabels);
export const sitePoints = piece => piece.polygon || piece.points || piece.polyline || (piece.at ? [piece.at] : []);
export const sitePieces = value => Array.isArray(value) ? value : value ? [value] : [];
export function siteRecords(plan) {
  return ['planting', 'furniture', ...siteShapeKinds].flatMap(kind => {
    const value = plan?.site?.[kind], pieces = sitePieces(value);
    return pieces.map((piece, index) => ({ kind, index, building: null, piece: { ...piece, id: piece.id || `${kind}:${index}` } }));
  });
}
export const siteRecord = (plan, id) => siteRecords(plan).find(record => record.piece.id === id);
export const schema = () => window.twinObjectSchema;
export const hasHostedTilt = record => !!(record && (['item', 'anchor'].includes(record.kind) || record.kind==='furniture'&&record.piece.host?.piece?.site===true)
  && record.piece.host && (record.piece.pitch || record.piece.roll));
export const objectKind = (piece, collection) => piece.object_kind || (collection === 'planting' || ['tree', 'shrub'].includes(piece.kind) ? 'plant' : 'furniture');
export const objectReferenceChoices = (plan, kind) => [
  ['', 'None'], ...[...['planting', 'furniture'].flatMap(name => plan?.site?.[name] || []),
    ...(plan?.buildings || []).flatMap(b => [...b.items || [], ...b.anchors || []])]
    .filter(piece => piece.id && (Array.isArray(kind) ? kind : [kind]).includes(piece.object_kind) && piece.state !== 'ghost')
    .map(piece => [piece.id, piece.name || piece.id])];
export function objectPinHint(plan, piece, field) {
  if (field === 'map_anchor' && piece.object_kind === 'cleaner_dock' && !piece.map_anchor) {
    const robots = [...(plan?.site?.furniture || []), ...(plan?.buildings || []).flatMap(b => [...b.items || [], ...b.anchors || []])]
      .filter(p => p.id && p.state !== 'ghost' && ['robot_vacuum', 'robot_mop'].includes(p.object_kind));
    const linked = robots.filter(p => piece.robot && p.id === piece.robot || piece.id && p.dock === piece.id);
    if (linked.some(p => p.vacuum_entity)) return 'Pins itself the next time it docks with the house view open.';
    if (!linked.length) return 'Link a robot, then it pins itself when it docks.';
  }
  if (field === 'gps_anchor' && !piece.gps_anchor && piece.mower_entity)
    return piece.dock ? 'Pins itself the next time it docks with the house view open.'
      : 'Link a dock, then it pins itself the next time it docks with the house view open.';
}
export function propertyFields(piece, collection) {
  const s = schema();
  const fields = { ...s.common, ...s.kinds[objectKind(piece, collection)], ...(collection === 'planting' ? s.kinds.plant : {}) };
  if (!(collection === 'planting' && piece.preset && !piece.asset?.startsWith('import-'))) {
    delete fields.height; delete fields.seed;
  }
  if (['robot_vacuum','robot_mop','cleaner_dock'].includes(objectKind(piece, collection))) {
    const first = {};
    for (const key of ['name', 'vacuum_entity', 'dock', 'robot', 'map_anchor', 'map_rotation_deg', 'map_mirror']) if (key in fields) first[key] = fields[key];
    return { ...first, ...fields };
  }
  return fields;
}
export const propertyValue = (piece, field, collection) => piece[field] ?? propertyFields(piece, collection)[field]?.default;
export const objectShown = (piece, editor) => (piece.visible_in || ['viewer', 'editor']).includes(editor ? 'editor' : 'viewer');
export const objectMaterialKey = (piece, id, record = null) => JSON.stringify([piece.tint, piece.casts_shadow,
  piece.object_kind === 'lamp' ? [id, piece.emissive, piece.emissive_color, piece.light_entity,
    ...(record?.glow?.length ? [record.glow] : [])] : null]);

// glTF is metres, Y up. A wrapper preserves authored transforms and places the
// origin at bottom-centre without changing the model's physical size.
export function normaliseModel(source) {
  source.updateMatrixWorld(true);
  const box = new THREE.Box3().setFromObject(source);
  if (box.isEmpty()) throw new Error('The model has no visible geometry.');
  const centre = box.getCenter(new THREE.Vector3());
  const group = new THREE.Group();
  source.position.sub(new THREE.Vector3(centre.x, box.min.y, centre.z));
  group.add(source); group.updateMatrixWorld(true);
  return group;
}

export function suggestKind(size) {
  const [width, height, depth] = size.map(n => n / FT);
  if (depth < .5 && height > width && height >= 6.5 && height <= 8) return 'door';
  if (depth < .5) return 'window';
  return 'furniture';
}

export function modelBudget(root, { resizeTextures = true } = {}) {
  let triangles = 0;
  const textures = new Set();
  root.traverse(o => {
    if (o.isMesh) triangles += (o.geometry.index?.count || o.geometry.attributes.position?.count || 0) / 3 * (o.isInstancedMesh ? o.count : 1);
    for (const material of o.material ? [].concat(o.material) : [])
      for (const texture of Object.values(material)) if (texture?.isTexture) textures.add(texture);
  });
  if (triangles > 1000000) throw new Error('This model exceeds 1,000,000 triangles. Simplify it before importing.');
  if (resizeTextures) for (const texture of textures) {
    const image = texture.image, width = image?.width, height = image?.height;
    if (!(Math.max(width, height) > 2048)) continue;
    const canvas = document.createElement('canvas'), ratio = 2048 / Math.max(width, height);
    canvas.width = Math.max(1, Math.round(width * ratio)); canvas.height = Math.max(1, Math.round(height * ratio));
    canvas.getContext('2d').drawImage(image, 0, 0, canvas.width, canvas.height);
    texture.image = canvas; texture.needsUpdate = true;
  }
  return { triangles, heavy: triangles > 300000,
    warning: triangles > 300000 ? `Heavy model: ${Math.round(triangles / 1000)}k triangles. It shows in full on the High setting; the wall panel shows a simple stand-in.`
      : triangles > 100000 ? 'Large model: over 100,000 triangles.' : null };
}

// Preserve physical material extensions except transmission, which would add
// a scene pre-pass. Reuse the converted instance across all matching meshes.
export function singlePassMaterial(material) {
  if (!(material.transmission > 0)) return material;
  const out = new THREE.MeshStandardMaterial();
  THREE.MeshStandardMaterial.prototype.copy.call(out, material);
  out.transparent = true;
  out.opacity = Math.max(.05, (material.opacity ?? 1) * (1 - material.transmission));
  out.depthWrite = false;
  return out;
}

// A baked reflection loses Object3D's front-face flip. Keep winding and normals
// together, including every non-indexed attribute used by the bake atlas.
export function bakeMatrix(geometry, matrix) {
  geometry.applyMatrix4(matrix);
  if (matrix.determinant() >= 0) return geometry;
  if (geometry.index) {
    const index = geometry.index;
    for (let i = 0; i + 2 < index.count; i += 3) {
      const value = index.getX(i); index.setX(i, index.getX(i + 2)); index.setX(i + 2, value);
    }
    index.needsUpdate = true;
  } else for (const attr of Object.values(geometry.attributes)) {
    for (let i = 0; i + 2 < attr.count; i += 3) for (let c = 0; c < attr.itemSize; ++c) {
      const value = attr.getComponent(i, c); attr.setComponent(i, c, attr.getComponent(i + 2, c)); attr.setComponent(i + 2, c, value);
    }
    attr.needsUpdate = true;
  }
  return geometry;
}

export function mergeByMaterial(source) {
  source.updateMatrixWorld(true);
  const groups = new Map(), originals = new Set(), meshes = [];
  source.traverse(mesh => {
    // Animated/deformed geometry must retain its hierarchy and skin bindings.
    if (!mesh.isMesh || mesh.isSkinnedMesh || mesh.instanceColor || mesh.morphTexture || Object.keys(mesh.geometry.morphAttributes).length) return;
    if (!mesh.geometry.attributes.position) return;
    for (let p = mesh; p; p = p.parent) if (!p.visible) return;
    meshes.push(mesh); originals.add(mesh.geometry);
    const geo = mesh.geometry.index ? mesh.geometry.toNonIndexed() : mesh.geometry.clone();
    if (!geo.attributes.normal) geo.computeVertexNormals();
    const materials = [].concat(mesh.material);
    const ranges = Array.isArray(mesh.material) ? geo.groups : [{ start: 0, count: geo.attributes.position.count, materialIndex: 0 }];
    for (let instance = 0; instance < (mesh.isInstancedMesh ? mesh.count : 1); ++instance) {
      const matrix = mesh.matrixWorld.clone();
      if (mesh.isInstancedMesh) { const local = new THREE.Matrix4(); mesh.getMatrixAt(instance, local); matrix.multiply(local); }
      for (const range of ranges) {
        const start = Math.max(range.start, geo.drawRange.start), end = Math.min(range.start + range.count, geo.drawRange.start + geo.drawRange.count, geo.attributes.position.count);
        const material = materials[range.materialIndex];
        if (!material || end <= start) continue;
        const part = new THREE.BufferGeometry();
        for (const [key, attr] of Object.entries(geo.attributes)) {
          const values = new Float32Array((end - start) * attr.itemSize);
          for (let i = start; i < end; ++i) for (let c = 0; c < attr.itemSize; ++c) values[(i - start) * attr.itemSize + c] = attr.getComponent(i, c);
          part.setAttribute(key, new THREE.BufferAttribute(values, attr.itemSize));
        }
        bakeMatrix(part, matrix);
        const key = material.userData.partKey || material;
        if (!groups.has(key)) groups.set(key, { material, parts: [] });
        groups.get(key).parts.push(part);
      }
    }
    geo.dispose();
  });
  const result = new THREE.Group();
  result.add(source);
  for (const { material, parts } of groups.values()) {
    const attributes = new Map();
    parts.forEach(part => Object.entries(part.attributes).forEach(([key, attr]) => attributes.set(key, Math.max(attributes.get(key) || 0, attr.itemSize))));
    // glTF can omit an optional attribute on some primitives of one material.
    for (const part of parts) for (const [key, size] of attributes) if (part.attributes[key]?.itemSize !== size) {
      const old = part.attributes[key];
      const values = new Float32Array(part.attributes.position.count * size);
      if (key === 'color') values.fill(1);
      if (key === 'tangent') for (let i = 0; i < values.length; i += size) { values[i] = 1; values[i + 3] = 1; }
      if (old) for (let i = 0; i < old.count; ++i) for (let c = 0; c < old.itemSize; ++c) values[i * size + c] = old.getComponent(i, c);
      part.setAttribute(key, new THREE.BufferAttribute(values, size));
    }
    const geometry = mergeGeometries(parts);
    if (!geometry) throw new Error('Could not merge the model geometry.');
    const mesh = new THREE.Mesh(geometry, material);
    if (material.userData.partKey) mesh.userData.partKey = material.userData.partKey;
    mesh.castShadow = mesh.receiveShadow = true; result.add(mesh);
    parts.forEach(part => part.dispose());
  }
  // Keep non-mesh descendants and their transforms in the original hierarchy.
  for (const mesh of meshes) {
    const replacement = new THREE.Group(); THREE.Object3D.prototype.copy.call(replacement, mesh, false);
    if (mesh.children.length) replacement.add(...mesh.children);
    mesh.parent?.add(replacement); mesh.removeFromParent();
  }
  const retained = new Set(); source.traverse(o => { if (o.geometry) retained.add(o.geometry); });
  originals.forEach(g => { if (!retained.has(g)) g.dispose(); });
  return result;
}

export function heavyStandIn(size, kind) {
  const group = new THREE.Group(); group.userData.heavyStandIn = true;
  const rgb = twinGlass.match(/[\d.]+/g).map(Number);
  const material = new THREE.MeshStandardMaterial({ color: new THREE.Color().setRGB(rgb[0] / 255, rgb[1] / 255, rgb[2] / 255, THREE.SRGBColorSpace), transparent: true, opacity: rgb[3], depthWrite: false });
  const box = new THREE.Mesh(new THREE.BoxGeometry(...size.map(n => Math.max(.001, n))), material);
  box.position.y = size[1] / 2; group.add(box);
  if (kind === 'car') {
    const canvas = document.createElement('canvas'); canvas.width = canvas.height = 192;
    const ctx = canvas.getContext('2d'); ctx.scale(8, 8); ctx.strokeStyle = twinText; ctx.lineWidth = 1.5; ctx.lineCap = ctx.lineJoin = 'round';
    for (const [tag, a] of LUCIDE.car) {
      if (tag === 'path' && typeof Path2D === 'function') ctx.stroke(new Path2D(a.d));
      if (tag === 'circle') { ctx.beginPath(); ctx.arc(Number(a.cx), Number(a.cy), Number(a.r), 0, Math.PI * 2); ctx.stroke(); }
    }
    const texture = new THREE.CanvasTexture(canvas); texture.colorSpace = THREE.SRGBColorSpace;
    const glyph = new THREE.Mesh(new THREE.PlaneGeometry(Math.max(size[0], .1), Math.max(size[0], .1)), new THREE.MeshStandardMaterial({ map: texture, transparent: true, side: THREE.DoubleSide, depthWrite: false }));
    glyph.rotation.x = -Math.PI / 2; glyph.position.y = size[1] + .01; group.add(glyph);
  }
  return group;
}

// Dimensions are plan feet. Model dimensions are metres; after fitting the
// geometry is in feet, like every other builder in twin_generator.
export function fitOpening(model, width, height, thickness) {
  model = normaliseModel(model);
  const box = new THREE.Box3().setFromObject(model), size = box.getSize(new THREE.Vector3());
  if (!(size.x > 0 && size.y > 0)) throw new Error('The opening model needs width and height.');
  const sx = width / size.x, sy = height / size.y;
  const sz = (sx + sy) / 2;
  const edge = size.x * .06, head = size.y * .06, point = new THREE.Vector3();
  const strips = Array.from({ length: 3 }, () => ({ minZ: Infinity, maxZ: -Infinity }));
  // A leaf hinged at a jamb can contaminate that strip. Measure each jamb and
  // the head separately; the narrowest depth range best represents the frame.
  // Include authored child transforms in the normalised model frame.
  const inverse = model.matrixWorld.clone().invert();
  model.traverse(object => {
    const positions = object.geometry?.attributes.position;
    if (!positions) return;
    const matrix = inverse.clone().multiply(object.matrixWorld);
    for (let i = 0; i < positions.count; i++) {
      point.fromBufferAttribute(positions, i).applyMatrix4(matrix);
      const inside = [point.x <= box.min.x + edge, point.x >= box.max.x - edge, point.y >= box.max.y - head];
      strips.forEach((strip, j) => {
        if (inside[j]) {
          strip.minZ = Math.min(strip.minZ, point.z); strip.maxZ = Math.max(strip.maxZ, point.z);
        }
      });
    }
  });
  const frame = strips.filter(s => Number.isFinite(s.minZ)).sort((a, b) => (a.maxZ - a.minZ) - (b.maxZ - b.minZ))[0];
  // normaliseModel returns an identity group, so this offset is in the same
  // frame as the measurements, inside the scaled/mirrored placement wrapper.
  model.position.z -= frame ? (frame.minZ + frame.maxZ) / 2 : (box.min.z + box.max.z) / 2;
  const wrapper = new THREE.Group(); wrapper.scale.set(sx, sy, sz); wrapper.add(model);
  return wrapper;
}

// The record a lamp is placed by. `size` is optional on an import, and the default wall mount needs one:
// the loaded model answers then, at its full level. Drawing and baking must both use this frame.
export function placementFrame(model, record = model?.userData?.modelRecord) {
  const size = record?.size || model?.userData?.modelSize || model?.levels?.[0]?.object?.userData?.modelSize;
  return size && size !== record?.size ? { ...record, size } : record || {};
}

// Copy-frame centroid of a model record's light anchors, or null when none exist.
export function objectLightCentroid(model, record = model?.userData?.modelRecord) {
  const lights = anchorsOf(record, 'light');
  if (!lights.length) return null;
  const frame = placementFrame(model, record);
  const sum = new THREE.Vector3();
  for (const a of lights) {
    const point = copyPoint(frame, a.at);
    sum.add(new THREE.Vector3(point.x, point.y, point.z));
  }
  return sum.multiplyScalar(1 / lights.length).toArray();
}

export function objectLightFrame(mesh, object) {
  for (let p = mesh; p; p = p.parent) {
    if (p.userData?.objectLightRoot === object?.id) return p;
  }
  return mesh;
}

// A lamp's lit parts in the model's own frame, before any placement. A model with LODs answers for its
// full level only: a decimated level has other bounds. A Low viewer has nothing but the level or the
// stand-in it draws (loadModel), so there a lamp without a light point answers for that substitute.
function litParts(model, id) {
  const parts = [];
  const visit = (o, matrix) => {
    if (o.isMesh && [].concat(o.material).some(m => m?.userData?.objectLight?.id === id)) parts.push({ geometry: o.geometry, matrix });
    for (const child of o.children) {
      if (child.matrixAutoUpdate) child.updateMatrix();
      visit(child, matrix.clone().multiply(child.matrix));
    }
  };
  visit(model.isLOD ? model.levels[0].object : model, new THREE.Matrix4());
  return parts;
}

// What bake/lamp_placement.js needs to place this lamp's light from the plan alone. Call after
// applyObject; syncObjectLight then hands it to the lamp's materials. `frame` is the placementFrame the
// lamp was hung by.
export function placeObjectLight(model, piece, id, seat = 0, frame = placementFrame(model)) {
  delete model.userData.objectLightPlaced;
  if (piece.object_kind !== 'lamp') return;
  const point = model.userData.objectLightAt, lit = point ? null : rememberLitParts(litParts(model, id));
  if (!point && !lit) return;
  const placed = { frame: { ...modelFrame(frame), size: frame.size }, seat, ...(point ? { point: [...point] } : {}) };
  model.userData.objectLightPlaced = lit ? holdLitParts(placed, lit) : placed;
}

// The drawn light point, for live lamps and for baked lights the plan does not place.
export function objectLightAt(mesh, object) {
  if (object?.fireLightAt) return mesh.parent.localToWorld(new THREE.Vector3(...object.fireLightAt));
  if (object?.lightAt) return objectLightFrame(mesh, object).localToWorld(new THREE.Vector3(...object.lightAt));
  return null;
}

export function resolveObjectLightPosition(position, box, object = null) {
  if (position) return position.clone();
  const fallback = box.getCenter(new THREE.Vector3());
  fallback.y = object?.ceiling ? box.min.y - .05 : box.max.y + .05;
  return fallback;
}

// Refresh cached lamp materials with the current placement's local light point and ceiling flag.
export function syncObjectLight(model, matrix = null) {
  const base = model?.userData?.objectLightAt;
  const next = base ? (matrix ? new THREE.Vector3(...base).applyMatrix4(matrix).toArray() : [...base]) : null;
  const ceiling = !!model?.userData?.objectLightCeiling, placed = model?.userData?.objectLightPlaced;
  const seen = new Set();
  model?.traverse(o => {
    for (const material of o.material ? [].concat(o.material) : []) {
      const tag = material?.userData?.objectLight;
      if (!tag || seen.has(material)) continue;
      seen.add(material);
      if (next) tag.lightAt = [...next];
      else delete tag.lightAt;
      if (ceiling) tag.ceiling = true;
      else delete tag.ceiling;
      if (placed) tag.placed = placed;
      else delete tag.placed;
      if (placed?.lit) keepLitPartsOnClone(material);
    }
  });
}

const MATERIAL_IDENTITY = ['releaseMaterialParams', 'materialId', 'materialRevision', 'materialRef', 'materialKey', 'ready'];
const appliedObjectState = new WeakMap();
const appliedObjectMaterials = new WeakSet();
const borrowedSources = new WeakMap();

export function sourceMaterialOf(material) {
  return (material && (borrowedSources.get(material) || material.userData?.sourceMaterial)) || null;
}

export function expandKeepMaterials(keepMaterials) {
  const expanded = new Set(keepMaterials || []);
  for (const material of expanded) {
    const dependency = sourceMaterialOf(material);
    if (dependency && !expanded.has(dependency)) expanded.add(dependency);
  }
  return expanded;
}

function syncOverrideMaterial(source, target, tint) {
  for (const key of ['map', 'normalMap', 'roughnessMap', 'metalnessMap', 'aoMap', 'alphaMap',
    'roughness', 'metalness', 'aoMapIntensity', 'alphaTest', 'side']) target[key] = source[key];
  if (source.color && target.color) {
    target.color.copy(source.color);
    if (tint) target.color.multiply(new THREE.Color(tint));
  }
  if (source.normalScale && target.normalScale) target.normalScale.copy(source.normalScale);
  if (target.userData.viewingOpaque !== undefined) {
    target.userData.viewingOpacity = source.opacity;
    target.userData.viewingDepthWrite = source.depthWrite;
  } else if (!target.userData.styledFade) {
    for (const key of ['transparent', 'opacity', 'depthWrite']) target[key] = source[key];
  }
  if (target.userData.styledFade) target.alphaTest = source.alphaTest * target.opacity;
  if (source.userData?.materialId) {
    target.userData.sourceMaterialId = source.userData.materialId;
    target.userData.sourceMaterialRevision = source.userData.materialRevision;
  }
  const sourceKey = source.userData?.materialKey || source.userData?.materialId || source.userData?.bakeMaterialId;
  if (sourceKey) target.userData.sourceMaterialKey = sourceKey;
  if (source.userData && 'alphaMode' in source.userData) target.userData.alphaMode = source.userData.alphaMode;
  target.needsUpdate = true;
  target.dispatchEvent({ type: 'materialparamschange' });
}

export function applyObjectMaterials(model, piece, { id = piece.id, record = model.userData?.modelRecord } = {}) {
  const isLamp = piece.object_kind === 'lamp';
  const lightAt = isLamp ? objectLightCentroid(model, record) : null;
  if (lightAt) {
    model.userData.objectLightRoot = id;
    model.userData.objectLightAt = lightAt;
  } else if (isLamp) {
    delete model.userData.objectLightRoot;
    delete model.userData.objectLightAt;
  }
  if (isLamp) {
    if (piece.host?.ceiling) model.userData.objectLightCeiling = true;
    else delete model.userData.objectLightCeiling;
  }
  const glow = isLamp && !model.userData?.heavyStandIn && record?.glow?.length ? new Set(record.glow) : null;
  const copies = new Map(), glowCopies = new Map();
  model.traverse(o => {
    if (!o.isMesh) return;
    o.castShadow = piece.casts_shadow ?? true;
    const copy = source => {
      if (appliedObjectMaterials.has(source)) { if (source.userData.ownGlow) o.castShadow=false; return source; }
      const own = piece.own_glow?.find(g => g.part === (o.userData.partKey || source.userData?.partKey));
      const lightsUp = !!own || isLamp && (!glow || glow.has(o.userData.partKey || source.userData?.partKey));
      if (!piece.tint && piece.casts_shadow !== false && !lightsUp) return source;
      const bucket = lightsUp ? glowCopies : copies;
      const copyKey = own ? `${source.uuid}:${own.emitter}` : source;
      if (!bucket.has(copyKey)) {
        const material = own ? cloneMaterial(source, emissiveCopy(source)) : cloneMaterial(source);
        for (const hook of ['onBeforeCompile', 'customProgramCacheKey'])
          if (Object.hasOwn(source, hook)) material[hook] = source[hook];
        const sourceId = source.userData?.materialId;
        const sourceKey = source.userData?.materialKey || sourceId || source.userData?.bakeMaterialId;
        const isSharedSource = !!(sourceId || source.userData?.materialKey || source.userData?.bakeMaterialId);
        if (isSharedSource) {
          for (const key of MATERIAL_IDENTITY) delete material.userData[key];
          material.userData.borrowedMaps = true;
          borrowedSources.set(material, source);
          Object.defineProperty(material.userData, 'sourceMaterial', {
            value: source,
            configurable: true,
            enumerable: false,
          });
          if (sourceKey) material.userData.sourceMaterialKey = sourceKey;
          if (sourceId) {
            material.userData.sourceMaterialId = sourceId;
            material.userData.sourceMaterialRevision = source.userData.materialRevision;
          }
          if (sourceId || source.userData?.ready) {
            let disposed = false, version = source.version;
            const sync = () => {
              if (disposed) return;
              version = source.version;
              syncOverrideMaterial(source, material, piece.tint);
            };
            source.addEventListener('materialparamschange', sync);
            source.userData.ready?.then?.(() => {
              if (!disposed && source.version !== version) sync();
            }, () => {});
            material.addEventListener('dispose', () => {
              disposed = true;
              source.removeEventListener('materialparamschange', sync);
            });
          }
        }
        material.userData.castsShadow = piece.casts_shadow ?? true;
        if (piece.tint && material.color) material.color.multiply(new THREE.Color(piece.tint));
        if (lightsUp && material.emissive) {
          material.emissive.set(piece.emissive_color || '#ffd89a');
          material.emissiveIntensity = piece.light_entity ? 0 : piece.emissive ? 1 : 0;
          material.userData.objectLight = { id, entity: piece.light_entity, on: !!piece.emissive, color: piece.emissive_color || '#ffd89a',
            ...(piece.host?.ceiling ? { ceiling: true } : {}),
            ...(lightAt ? { lightAt: [...lightAt] } : {}) };
          if (own) {
            delete material.userData.objectLight;
            material.userData.fixtureModelGlow = own.emitter;
            material.emissiveIntensity = 0;
            ownGlow(material);
            o.castShadow = false;
          }
        }
        appliedObjectMaterials.add(material);
        bucket.set(copyKey, material);
      }
      return bucket.get(copyKey);
    };
    if (o.material) o.material = Array.isArray(o.material) ? o.material.map(copy) : copy(o.material);
  });
  appliedObjectState.set(model, { piece, id, record });
  return model;
}

export function reapplyObjectMaterials(model, record = model?.userData?.modelRecord) {
  const state = model && appliedObjectState.get(model);
  if (!state) return model;
  return applyObjectMaterials(model, state.piece, { id: state.id, record: state.record || record });
}

// Shared by the editor, viewer, yard and opening builders. Clone material
// instances before multiplying colour: changing one chair never tints another.
export function applyObject(model, piece, { units = 1 / FT, id = piece.id, rotate = true, record = model.userData?.modelRecord } = {}) {
  const axes = piece.scale_axes || [1, 1, 1], scale = piece.scale ?? 1;
  model.scale.multiply(new THREE.Vector3(axes[0] * scale * units * (piece.mirror_x ? -1 : 1),
    axes[1] * scale * units, axes[2] * scale * units * (piece.mirror_y ? -1 : 1)));
  if (rotate) model.rotation.set(THREE.MathUtils.degToRad(piece.pitch || 0), THREE.MathUtils.degToRad(piece.rotation || 0), THREE.MathUtils.degToRad(piece.roll || 0), 'YXZ');
  return applyObjectMaterials(model, piece, { id, record });
}

export function objectOperation(record, properties) {
  return { op: 'set_object', ...(record.building ? { building: record.building.id, id: record.piece.id }
    : { list: record.kind, index: record.index }), properties };
}

export function transformObject(piece, action, reverse = false) {
  if (action === 'rotate') return { rotation: ((piece.rotation || 0) + (reverse ? -15 : 15) + 360) % 360 };
  return { scale: Math.max(.05, Math.min(20, (piece.scale ?? 1) * (reverse ? 1 / 1.1 : 1.1))) };
}
