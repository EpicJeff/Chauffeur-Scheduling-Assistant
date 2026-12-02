import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

// Feet, with the pivot at the head. All sections move as one overhead door.
export function buildGarageDoor(opening, { material, inward = -1, setback = .4 } = {}) {
  const width = opening.width, height = opening.head - opening.sill;
  const sections = Math.max(3, Math.round(height / (21 / 12)));
  const columns = opening.panels > 1 ? opening.panels : Math.max(2, Math.round(width / 4));
  const style = opening.style || 'raised', depth = 2 / 12, joint = .025, frame = .12;
  const group = new THREE.Group(), parts = new Map();
  group.position.y = height;
  group.userData.garageOpening = { opening: opening.id, sections, columns, inward, setback, height };
  const box = (part, x, y, w, h, d = depth, z = 0) => {
    if (!(w > 0 && h > 0 && d > 0)) return;
    const geometry = new THREE.BoxGeometry(w, h, d).toNonIndexed();
    geometry.translate(x, y, z);
    if (!parts.has(part)) parts.set(part, []);
    parts.get(part).push(geometry);
  };
  const cellWidth = (width - .16) / columns, sectionHeight = (height - .16) / sections;
  for (let row = 0; row < sections; row++) {
    const y = -.08 - sectionHeight * (row + .5), h = sectionHeight - joint;
    const glazed = style === 'full_view' || row === 0 && opening.lites === 'top';
    if (style === 'flat' && !glazed) {
      box('garage_door', 0, y, width - .16, h);
      continue;
    }
    for (let column = 0; column < columns; column++) {
      const x = -(width - .16) / 2 + cellWidth * (column + .5), w = cellWidth - joint;
      const part = style === 'full_view' ? 'window_frame' : 'garage_door';
      if (glazed || style === 'raised') {
        // A shallow inset bounded by real rails and stiles, on both faces.
        const rail = glazed ? frame : Math.min(.22, w / 5, h / 5), groove = Math.min(.1, rail / 2);
        for (const side of [-1, 1]) {
          box(part, x + side * (w - rail) / 2, y, rail, h);
          box(part, x, y + side * (h - rail) / 2, w - 2 * rail, rail);
        }
        box(glazed ? 'pane' : part, x, y, w - 2 * rail, h - 2 * rail,
          glazed ? .025 : depth - .11);
        // The raised field stands proud of a groove round it.
        if (!glazed) box(part, x, y, w - 2 * rail - 2 * groove, h - 2 * rail - 2 * groove, depth - .02);
      } else {
        const boards = Math.max(2, Math.round(w / .5));
        for (let i = 0; i < boards; i++) box(part, x - w / 2 + w * (i + .5) / boards, y, w / boards - .035, h);
      }
    }
  }
  if (style === 'carriage') {
    box('garage_door', 0, -height / 2, .3, height - .16, .07, depth / 2 + .035);
    for (const side of [-1, 1]) box('garage_door', side * (width - .16 + .3) / 4,
      -.08 - sectionHeight, (width - .16 - .3) / 2, .3, .07, depth / 2 + .035);
  }
  for (const [part, geometries] of parts) {
    const geometry = mergeGeometries(geometries);
    geometries.forEach(g => g.dispose());
    geometry.userData.bakeExcluded = true;
    const mesh = new THREE.Mesh(geometry, material(part));
    mesh.userData.garageDoor = true; mesh.userData.part = part;
    mesh.castShadow = !mesh.material.transparent; mesh.receiveShadow = true;
    group.add(mesh);
  }
  return group;
}

export function garagePose(group, open) {
  const { inward, setback } = group.userData.garageOpening;
  group.rotation.x = open ? -inward * Math.PI / 2 : 0;
  group.position.z = open ? inward * setback : 0;
  group.updateMatrixWorld(true);
}

// Contract for the garage link and motion build (docs/design/garage-door-ha-link.md).
// What drives a door: the entity picked on the opening wins, else a device placed
// on it (a garage cover, or a binary_sensor). `plan` is the house plan.
// Returns { entity: string|null, source: 'picked'|'placed'|null, device: string|null }.
export function garageLink(layout, plan, building, opening) {
  const picked = plan?.buildings?.find(b => b.id === building)?.openings?.find(o => o.id === opening)?.entity;
  if (picked) return { entity: picked, source: 'picked', device: null };
  const placed = (layout?.devices || layout?.markers || []).find(device => device.building === building
    && device.host?.opening === opening && (device.kind === 'garage' && device.entity_id?.startsWith('cover.')
      || device.entity_id?.startsWith('binary_sensor.')));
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
  throw new Error('garageDriver is not built yet');
}

export function garageEntity(layout, building, opening) {
  return garageLink(layout, {}, building, opening).entity;
}
