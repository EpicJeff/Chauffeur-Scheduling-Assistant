import { Matrix3, Matrix4, Vector3 } from 'three';
import { LOOK_DEFAULTS } from './model_parts.js';

// Every normal and kept case for these operations passes test_twin_edit_parity_js.
// "batch" is a corpus-only label; the editor checks each expanded member op.
// `set` is proven per piece kind + field (e.g. "set:roof.plate").
export const PARITY_PROVEN = new Set(["add_site_shape:fireplaces","move_site_item:fireplaces","update_site_shape:fireplaces","delete_site_item:fireplaces","update_chimney", "add_grade_mark", "update_grade_mark", "delete_grade_mark", "add_porch_fireplace", "update_porch_fireplace", "delete_porch_fireplace", "add_porch_door", "delete_porch_door", "update_porch_door", "add_porch_post", "add_porch_stair", "batch", "delete_porch_post", "delete_porch_stair", "make_bed_plant_editable", "make_bed_plants_editable", "move_hosted", "move_joint", "move_joints", "move_room", "move_site_item", "move_wall", "place_device", "resize_opening", "set:porch.porch_beam", "set:roof.gable_ends", "set:roof.kind", "set:roof.overhang", "set:roof.pitch", "set:roof.plate", "set:roof.ridge", "set:room.floor_offset_ft", "set:wall.thickness", "set_bed_plants", "set_object", "set_room_kind", "set_yard_look", "shuffle_bed_plants", "split_wall", "update_effect_fixture", "update_light_fixture", "update_pad", "update_pool_feature", "update_porch_post", "update_porch_stair", "update_porch_sides", "update_site_shape"]);

export function setPieceKind(plan, operation) {
  const building = plan?.buildings?.find(b => b.id === operation?.building);
  if (!building) return null;
  const id = operation.id ?? operation.piece;
  if (id == null) return 'building';
  if (building.roofs?.some(r => r.id === id)
      || building.roof?.sections?.some(s => s.id === id && !s.dormer_of)) return 'roof';
  if (building.dormers?.some(d => d.id === id)
      || building.roof?.sections?.some(s => s.id === id && s.dormer_of)) return 'dormer';
  if (building.porches?.some(p => p.id === id) || building.porches_detail?.some(p => p.id === id)
      || building.porch?.id === id
      || building.rooms?.some(r => r.id === id && r.kind === 'porch')) return 'porch';
  for (const [kind, list] of [['wall', 'walls'], ['opening', 'openings'], ['room', 'rooms'],
      ['level', 'levels'], ['joint', 'joints'], ['stair', 'stairs'], ['solar_zone', 'solar_zones'],
      ['item', 'items'], ['anchor', 'anchors'], ['device', 'devices'], ['fixture', 'fixtures']]) {
    if (building[list]?.some(p => p.id === id)) return kind;
  }
  return id === building.id ? 'building' : null;
}

export function parityOpKey(operation, plan = null) {
  if (!operation) return null;
  if (typeof operation === 'string') return operation;
  if(operation.list==='fireplaces'&&['add_site_shape','move_site_item','update_site_shape','delete_site_item'].includes(operation.op))return operation.op+':fireplaces';
  if (operation.op === 'set') {
    const kind = setPieceKind(plan, operation);
    return kind && typeof operation.field === 'string' && operation.field ? `set:${kind}.${operation.field}` : 'set';
  }
  return operation.op ?? null;
}

export function parityOpKeys(operation, plan = null) {
  if (!operation) return [];
  if (Array.isArray(operation)) return operation.flatMap(item => parityOpKeys(item, plan));
  if (typeof operation === 'string') return [operation];
  if (operation.op === 'batch') return [...new Set((operation.ops || []).flatMap(member => parityOpKeys(member, plan)))];
  const key = parityOpKey(operation, plan);
  return key ? [key] : [];
}
const PICK_MASK = (1 << 31) >>> 0;
const rounded = (value, precision) => Math.round(value * precision) / precision || 0;
// Provenance and Low-only settings do not affect the editor's scene.
export const renderRecord = record => Object.fromEntries(Object.entries(record)
  .filter(([key]) => key !== 'src' && !Object.hasOwn(LOOK_DEFAULTS, key)));
// Compare plan records at the position fingerprint's precision. Object insertion
// order is transport detail; array order and every authored field still count.
function contentKey(value, renderOnly) {
  return JSON.stringify(value, (_key, item) => {
    if (typeof item === 'number') return rounded(item, 1000);
    if (item && typeof item === 'object' && !Array.isArray(item)) {
      if (renderOnly) item = renderRecord(item);
      return Object.fromEntries(Object.keys(item).sort().map(key => [key, item[key]]));
    }
    return item;
  });
}
export const planContentKey = value => contentKey(value, false);
export const planRenderKey = value => contentKey(value, true);
// The exact text of a whole plan, for comparisons to the last digit. An accepted plan is never changed in place (an
// edit, an answer and a preview each make a new one), so its text is written once.
const planTexts = new WeakMap();
export function planText(plan) {
  if (!plan) return JSON.stringify(plan);
  if (!planTexts.has(plan)) planTexts.set(plan, JSON.stringify(plan));
  return planTexts.get(plan);
}
const editorBakeTexts = new WeakMap();
export function editorBakeText(plan) {
  if (!plan) return JSON.stringify(plan);
  if (!editorBakeTexts.has(plan))
    editorBakeTexts.set(plan, JSON.stringify(plan, (key, value) => Object.hasOwn(LOOK_DEFAULTS, key) ? undefined : value));
  return editorBakeTexts.get(plan);
}
const materialKey = m => JSON.stringify([m.userData?.materialKey || m.name || m.type,
  m.color?.getHexString() ?? null, !!m.transparent, rounded(m.opacity ?? 1, 100), m.side ?? null, !!m.map]);
const named = o => o.name || `${o.type}[${o.parent ? o.parent.children.filter(c => c.type === o.type).indexOf(o) : 0}]`;

export function fingerprintScene(roots, { skip } = {}) {
  const buckets = new Map(), point = new Vector3(), normal = new Vector3();
  const instance = new Matrix4(), world = new Matrix4(), normalMatrix = new Matrix3();
  function visit(object, path) {
    if (object.visible === false || object.layers.mask === PICK_MASK || object.userData.selectionKey
      || object.userData.focusOverlay || object.userData.helper || skip?.(object)) return;
    const geometry = object.geometry, position = geometry?.attributes.position;
    if (position && (object.isMesh || object.isLine || object.isPoints)) {
      const index = geometry.index, size = index?.count ?? position.count;
      const ranges = [...(object.userData.snapRanges ?? geometry.userData.snapRanges ?? [])].sort((a, b) => a.start - b.start);
      const data = object.userData, normals = geometry.attributes.normal, weather = geometry.attributes.weatherOpen;
      const step = object.isPoints ? 1 : object.isLine ? 2 : 3;
      const stride = object.isLine && !object.isLineSegments ? 1 : step;
      const start = Math.max(0, geometry.drawRange.start), end = Math.min(size, start + geometry.drawRange.count);
      for (let n = 0; n < (object.isInstancedMesh ? object.count : 1); n++) {
        world.copy(object.matrixWorld);
        if (object.isInstancedMesh) { object.getMatrixAt(n, instance); world.multiply(instance); }
        normalMatrix.getNormalMatrix(world);
        for (let i = start; i + step <= end; i += stride) {
          const vertices = Array.from({ length: step }, (_, j) => index ? index.getX(i + j) : i + j);
          // Ownership ranges can number in the thousands in a merged house.
          // Binary lookup avoids scanning them for every triangle.
          const lowVertex = Math.min(...vertices), highVertex = Math.max(...vertices);
          let lo = 0, hi = ranges.length;
          while (lo < hi) { const mid = (lo + hi) >>> 1; if (ranges[mid].start <= lowVertex) lo = mid + 1; else hi = mid; }
          const candidate = ranges[lo - 1];
          const range = candidate && highVertex < candidate.start + candidate.count ? candidate : null;
          const ownerData = range || data;
          const owner = ownerData.buildingId != null && ownerData.pieceId != null
            ? `${ownerData.buildingId}:${ownerData.pieceId}` : path;
          const group = geometry.groups.find(g => i >= g.start && i + step <= g.start + g.count);
          const material = Array.isArray(object.material) ? object.material[group?.materialIndex ?? 0] : object.material;
          if (!material || material.visible === false || Array.isArray(object.material) && geometry.groups.length && !group) continue;
          const keyMaterial = materialKey(material), key = `${owner}|${keyMaterial}`;
          if (!buckets.has(key)) buckets.set(key, { owner, material: keyMaterial, records: [] });
          const record = vertices.map(v => {
            point.fromBufferAttribute(position, v).applyMatrix4(world);
            const values = point.toArray().map(x => rounded(x, 1000));
            if (normals) { normal.fromBufferAttribute(normals, v).applyNormalMatrix(normalMatrix); values.push(...normal.toArray().map(x => rounded(x, 100))); }
            if (weather) values.push(rounded(weather.getX(v), 100));
            return values.join(',');
          });
          // Cyclic triangle rotations and segment direction do not change the primitive.
          const variants = record.map((_, j) => record.slice(j).concat(record.slice(0, j)).join(';'));
          buckets.get(key).records.push(`${step}:${variants.sort()[0]}`);
        }
      }
    }
    for (const child of object.children) visit(child, `${path}/${named(child)}`);
  }
  for (const root of Array.isArray(roots) ? roots : [roots]) {
    if (!root) continue;
    let hidden = false;
    for (let p = root.parent; p; p = p.parent) if (p.visible === false) hidden = true;
    if (hidden) continue;
    root.updateWorldMatrix(true, true);
    visit(root, root.name || 'root');
  }
  return new Map([...buckets].sort(([a], [b]) => a.localeCompare(b)).map(([key, { owner, material, records }]) => {
    let hash = 0x811c9dc5;
    const joined = records.sort().join('\n');
    for (let i = 0; i < joined.length; i++) hash = Math.imul(hash ^ joined.charCodeAt(i), 0x01000193) >>> 0;
    return [key, { owner, material, hash, count: records.length }];
  }));
}

// a is the cold reference; b is the live edited scene.
export function diffFingerprints(a, b) {
  return [...new Set([...a.keys(), ...b.keys()])].sort().flatMap(key => {
    const before = a.get(key), after = b.get(key);
    const kind = !before ? 'extra' : !after ? 'missing'
      : before.hash !== after.hash || before.count !== after.count ? 'changed' : null;
    return kind ? [{ owner: (before || after).owner, material: (before || after).material, kind }] : [];
  });
}
