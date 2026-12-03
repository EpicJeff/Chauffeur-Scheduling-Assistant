import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

export const GARAGE_TRACK_RADIUS = 1.25;

// Overhead sectional track in door-group local feet (pivot at head: y = 0 at
// head, y = -height at sill, closed door plane at z = 0, inward = ±1):
//   - vertical leg from sill (y = -height) to head (y = 0) at z = 0;
//   - quarter arc of radius R (default 1.25 ft / 15 in, reduced for low ceilings)
//     centred at (y = 0, z = inward * R);
//   - horizontal leg at y = +R (head + R) running inward.
// Each section's bottom and top rollers lie on the path at exact chord length
// sectionHeight, so adjacent rollers coincide and rigid sections never overlap.
export function garageTrack({ height, sections, inward = -1, setback = .4, radius = GARAGE_TRACK_RADIUS, margin = 0 } = {}) {
  const R = Number.isFinite(radius) ? radius : GARAGE_TRACK_RADIUS;
  const dir = inward < 0 ? -1 : 1;
  const verticalLen = height - margin;
  const sectionHeight = (height - 2 * margin) / sections;
  const arcLen = Math.PI * R / 2;
  const horizStart = verticalLen + arcLen;
  const openTravel = horizStart + Math.max(0, setback - R);

  function pointAt(s) {
    if (s <= verticalLen) return [-verticalLen + s, 0];
    if (s <= horizStart) {
      const phi = (s - verticalLen) / R;
      return [R * Math.sin(phi), dir * R * (1 - Math.cos(phi))];
    }
    return [R, dir * (R + (s - horizStart))];
  }

  function nextRoller(s0) {
    if (s0 + sectionHeight <= verticalLen || s0 >= horizStart) return s0 + sectionHeight;
    const [y0, z0] = pointAt(s0);
    let lo = s0 + sectionHeight, hi = s0 + sectionHeight + Math.max(sectionHeight, arcLen);
    for (let i = 0; i < 48; i++) {
      const mid = (lo + hi) * .5;
      const [ym, zm] = pointAt(mid);
      if (Math.hypot(ym - y0, zm - z0) < sectionHeight) lo = mid;
      else hi = mid;
    }
    return (lo + hi) * .5;
  }

  function pose(t) {
    const travel = Math.max(0, Math.min(1, Number(t) || 0));
    let s = travel * openTravel;
    const out = [];
    for (let k = 0; k < sections; k++) {
      const bot = pointAt(s);
      const sTop = nextRoller(s);
      const top = pointAt(sTop);
      out.push({ position: bot, angle: Math.atan2(top[1] - bot[1], top[0] - bot[0]) });
      s = sTop;
    }
    return out;
  }

  return { pose, pointAt, height, sections, sectionHeight, radius: R, inward: dir, setback, openTravel };
}

// Feet, with the pivot at the head. One skinned mesh per material part, one
// bone per section (indexed bottom-to-top) sharing one Skeleton.
export function buildGarageDoor(opening, { material, inward = -1, setback = .4, headroom } = {}) {
  const width = opening.width, height = opening.head - opening.sill;
  const sections = Math.max(3, Math.round(height / (21 / 12)));
  const columns = opening.panels > 1 ? opening.panels : Math.max(2, Math.round(width / 4));
  const style = opening.style || 'raised', depth = 2 / 12, joint = .025, frame = .12, margin = .08, hardwareDepth = .07;
  // When open on the horizontal track, inward < 0 turns the +z face up (where carriage hardware sits)
  // and inward >= 0 turns the -z face up.
  const upExtent = depth / 2 + (style === 'carriage' && inward < 0 ? hardwareDepth : 0);
  const radius = Number.isFinite(headroom) ? Math.max(.5, Math.min(GARAGE_TRACK_RADIUS, headroom - upExtent - .05)) : GARAGE_TRACK_RADIUS;
  const group = new THREE.Group(), parts = new Map();
  group.position.y = height;
  const track = garageTrack({ height, sections, inward, setback, radius, margin });
  const bones = Array.from({ length: sections }, () => new THREE.Bone());
  const bindPoses = track.pose(0);
  for (let k = 0; k < sections; k++) {
    bones[k].position.set(0, bindPoses[k].position[0], bindPoses[k].position[1]);
    bones[k].rotation.set(bindPoses[k].angle, 0, 0);
  }
  const box = (part, boneIndex, x, y, w, h, d = depth, z = 0) => {
    if (!(w > 0 && h > 0 && d > 0)) return;
    const geometry = new THREE.BoxGeometry(w, h, d).toNonIndexed();
    geometry.translate(x, y, z);
    const count = geometry.attributes.position.count;
    const skinIndices = new Uint16Array(count * 4), skinWeights = new Float32Array(count * 4);
    for (let i = 0; i < count; i++) {
      skinIndices[i * 4] = boneIndex;
      skinWeights[i * 4] = 1;
    }
    geometry.setAttribute('skinIndex', new THREE.Uint16BufferAttribute(skinIndices, 4));
    geometry.setAttribute('skinWeight', new THREE.Float32BufferAttribute(skinWeights, 4));
    if (!parts.has(part)) parts.set(part, []);
    parts.get(part).push(geometry);
  };
  const cellWidth = (width - .16) / columns, sectionHeight = (height - .16) / sections;
  for (let row = 0; row < sections; row++) {
    const boneIndex = sections - 1 - row;
    const y = -.08 - sectionHeight * (row + .5), h = sectionHeight - joint;
    const glazed = style === 'full_view' || row === 0 && opening.lites === 'top';
    if (style === 'flat' && !glazed) {
      box('garage_door', boneIndex, 0, y, width - .16, h);
      continue;
    }
    for (let column = 0; column < columns; column++) {
      const x = -(width - .16) / 2 + cellWidth * (column + .5), w = cellWidth - joint;
      const part = style === 'full_view' ? 'window_frame' : 'garage_door';
      if (glazed || style === 'raised') {
        // A shallow inset bounded by real rails and stiles, on both faces.
        const rail = glazed ? frame : Math.min(.22, w / 5, h / 5), groove = Math.min(.1, rail / 2);
        for (const side of [-1, 1]) {
          box(part, boneIndex, x + side * (w - rail) / 2, y, rail, h);
          box(part, boneIndex, x, y + side * (h - rail) / 2, w - 2 * rail, rail);
        }
        box(glazed ? 'pane' : part, boneIndex, x, y, w - 2 * rail, h - 2 * rail,
          glazed ? .025 : depth - .11);
        // The raised field stands proud of a groove round it.
        if (!glazed) box(part, boneIndex, x, y, w - 2 * rail - 2 * groove, h - 2 * rail - 2 * groove, depth - .02);
      } else {
        const boards = Math.max(2, Math.round(w / .5));
        for (let i = 0; i < boards; i++) box(part, boneIndex, x - w / 2 + w * (i + .5) / boards, y, w / boards - .035, h);
      }
    }
  }
  if (style === 'carriage') {
    // Split the vertical strap and the seam-straddling cross-bar at section joints
    // so no box spans two bones while preserving the closed door bounds exactly.
    for (let row = 0; row < sections; row++) {
      box('garage_door', sections - 1 - row, 0, -.08 - sectionHeight * (row + .5), .3, sectionHeight, hardwareDepth, depth / 2 + hardwareDepth / 2);
    }
    for (const side of [-1, 1]) {
      const cx = side * (width - .16 + .3) / 4, cw = (width - .16 - .3) / 2;
      box('garage_door', sections - 1, cx, -.08 - sectionHeight + .075, cw, .15, hardwareDepth, depth / 2 + hardwareDepth / 2);
      box('garage_door', sections - 2, cx, -.08 - sectionHeight - .075, cw, .15, hardwareDepth, depth / 2 + hardwareDepth / 2);
    }
  }
  const skeleton = new THREE.Skeleton(bones), meshes = [];
  for (const [part, geometries] of parts) {
    const geometry = mergeGeometries(geometries);
    geometries.forEach(g => g.dispose());
    geometry.userData.bakeExcluded = true;
    const mesh = new THREE.SkinnedMesh(geometry, material(part));
    mesh.userData.garageDoor = true; mesh.userData.part = part;
    mesh.castShadow = !mesh.material.transparent; mesh.receiveShadow = true;
    group.add(mesh);
    meshes.push(mesh);
  }
  // Attach bones to the first SkinnedMesh (identity local transform inside group)
  // so group.children stays strictly the part meshes expected by twin_generator.
  (meshes[0] || group).add(...bones);
  group.updateMatrixWorld(true);
  skeleton.calculateInverses();
  for (const mesh of meshes) mesh.bind(skeleton, mesh.matrixWorld);
  group.userData.garageOpening = { opening: opening.id, sections, columns, inward, setback, height, skeleton, bones, track, travel: 0 };
  return group;
}

export function garagePose(group, t) {
  const data = group.userData.garageOpening;
  const travel = typeof t === 'boolean' ? (t ? 1 : 0) : Math.max(0, Math.min(1, Number(t) || 0));
  const poses = data.track.pose(travel);
  for (let k = 0; k < data.bones.length; k++) {
    data.bones[k].position.set(0, poses[k].position[0], poses[k].position[1]);
    data.bones[k].rotation.set(poses[k].angle, 0, 0);
  }
  data.travel = travel;
  group.updateMatrixWorld(true);
  for (const child of group.children) if (child.isSkinnedMesh) {
    child.boundingBox = null; child.boundingSphere = null;
  }
}

// Contract for the garage link and motion build (docs/design/garage-door-ha-link.md).
// What drives a door: the entity picked on the opening wins, else a device placed
// on it (a garage cover, or a door-like binary_sensor). `plan` is the house plan.
// Returns { entity: string|null, source: 'picked'|'placed'|null, device: string|null }.
const DOOR_SENSOR_CLASSES = new Set(['garage_door', 'door', 'opening']);
function isPlacedDoorSensor(device) {
  if (!device.entity_id?.startsWith('binary_sensor.')) return false;
  const deviceClass = device.device_class ?? device.attributes?.device_class;
  return !deviceClass || DOOR_SENSOR_CLASSES.has(deviceClass);
}
export function garageLink(layout, plan, building, opening) {
  const picked = plan?.buildings?.find(b => b.id === building)?.openings?.find(o => o.id === opening)?.entity;
  if (picked) return { entity: picked, source: 'picked', device: null };
  const placed = (layout?.devices || layout?.markers || []).find(device => device.building === building
    && device.host?.opening === opening && (device.kind === 'garage' && device.entity_id?.startsWith('cover.')
      || isPlacedDoorSensor(device)));
  return placed ? { entity: placed.entity_id, source: 'placed', device: placed.device_id ?? null }
    : { entity: null, source: null, device: null };
}

// Where a door is heading for one entity state. Cover: open/opening = open,
// opening/closing = moving. binary_sensor: on = open, never moving. Anything
// else (missing, unavailable, unknown) = closed, not moving.
// Returns { open: boolean, moving: boolean }.
export function garageTarget(entity, state) {
  if (entity?.startsWith('cover.')) return { open: ['open', 'opening'].includes(state?.state), moving: ['opening', 'closing'].includes(state?.state) };
  return { open: !!entity?.startsWith('binary_sensor.') && state?.state === 'on', moving: false };
}

// One door's motion along its track. travel 0 = closed (bind pose), 1 = open.
// set(open, { animate }) aims the door; animate false jumps there. step(seconds)
// advances it and returns true while it still moves. TRAVEL_S is a full run.
export const GARAGE_TRAVEL_S = 12;
export function garageDriver(group) {
  let travel = group.userData.garageOpening?.travel ?? 0;
  let target = travel;
  return {
    set(open, { animate = true } = {}) {
      target = open ? 1 : 0;
      if (!animate) {
        travel = target;
        garagePose(group, travel);
      }
    },
    step(seconds) {
      if (travel === target) return false;
      const dt = Math.max(0, Number(seconds) || 0);
      const delta = dt / GARAGE_TRAVEL_S;
      travel = target > travel ? Math.min(target, travel + delta) : Math.max(target, travel - delta);
      garagePose(group, travel);
      return travel !== target;
    },
    get t() { return travel; },
  };
}
