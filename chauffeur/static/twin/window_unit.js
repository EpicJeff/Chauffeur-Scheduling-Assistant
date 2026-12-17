import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

export const WINDOW_TYPES = ['double_hung', 'single_hung', 'casement', 'slider', 'awning', 'fixed', 'picture'];
export const GRILLES = ['none', 'colonial', 'prairie', 'top_only'];
const lites = (value, size) => Math.max(1, Math.trunc(Number(value)) || Math.round(size / (10 / 12)));

// The transom's Match option shares the exact sash glass width and auto count.
export function windowGrilleColumns({width, height, type = 'double_hung', grilleCols = null}) {
  let glassWidth;
  if (type === 'fixed' || type === 'picture') {
    const stop = Math.min((type === 'picture' ? .5 : .75) / 12, width / 4, height / 4);
    glassWidth = width - 2 * stop;
  } else {
    const sashWidth = type === 'slider' ? width / 2 + Math.min(1 / 12, height / 8, width / 8) : width;
    glassWidth = sashWidth - Math.min(2.25 / 12, sashWidth / 4)
      - Math.min((type === 'slider' ? 1.5 : 2.25) / 12, sashWidth / 4);
  }
  return (type === 'slider' ? 2 : 1) * lites(grilleCols, glassWidth);
}

// Unit-local feet: bottom y=0, centred on x, exterior toward +z. Only the
// panes enter the receiver atlas; the frame parts use the model lighting grid.
export function buildWindowUnit({ width, height, type = 'double_hung', grille = 'none',
  grilleRows = null, grilleCols = null, depth = 1.25 / 12, tier = 'high', material }) {
  if (!WINDOW_TYPES.includes(type)) type = 'double_hung';
  if (!GRILLES.includes(grille)) grille = 'none';
  const group = new THREE.Group(), parts = new Map();
  const add = (part, g, x, y, z) => {
    g.translate(x, y, z);
    if (!parts.has(part)) parts.set(part, []);
    parts.get(part).push(g);
  };
  const box = (part, x, y, w, h, d, z, joined = null, strip = false, face = 1) => {
    if (!(w > 0 && h > 0 && d > 0)) return;
    const g = new THREE.BoxGeometry(w, h, d), indices = Array.from(g.index.array);
    // Remove only ends hidden by joins. Hung meeting stiles and slider
    // meeting rail ends retain their caps on the overlapping sash tracks.
    // BoxGeometry groups: +/-x, +/-y, +/-z. Keep UVs/normals unchanged.
    const hidden = { x: [0, 1], 'x+': [0], 'x-': [1], y: [2, 3], 'y+': [2], 'y-': [3] }[joined] || [];
    g.setIndex(strip ? indices.slice(face > 0 ? 24 : 30, face > 0 ? 30 : 36)
      : indices.filter((_, i) => !hidden.includes(Math.floor(i / 6))));
    add(part, g, x, y, z);
  };
  const frame = (x, y, w, h, z, left, right, bottom, top, d = depth, joinedX = 'x', joinedY = 'y') => {
    for (const [sx, stile] of [[-1, left], [1, right]])
      box('window_frame', x + sx * (w - stile) / 2, y + h / 2, stile, h, d, z, joinedY);
    box('window_frame', x + (left - right) / 2, y + bottom / 2, w - left - right, bottom, d, z, joinedX);
    box('window_frame', x + (left - right) / 2, y + h - top / 2, w - left - right, top, d, z, joinedX);
  };
  const glass = (x, y, w, h, z, upper = false) => {
    box('pane', x, y + h / 2, w, h, .025, z);
    if (tier === 'low' || grille === 'none' || grille === 'top_only' && type.endsWith('_hung') && !upper) return;
    const barW = Math.min(.75 / 12, w / 8, h / 8), proud = .5 / 12;
    let xs, ys;
    if (grille === 'prairie') {
      const insetX = Math.min(3 / 12, w / 3), insetY = Math.min(3 / 12, h / 3);
      xs = [-w / 2 + insetX, w / 2 - insetX]; ys = [insetY, h - insetY];
    } else {
      const cols = lites(grilleCols, w), rows = lites(grilleRows, h);
      xs = Array.from({ length: cols - 1 }, (_, i) => -w / 2 + w * (i + 1) / cols);
      ys = Array.from({ length: rows - 1 }, (_, i) => h * (i + 1) / rows);
    }
    for (const face of [-1, 1]) {
      const bz = z + face * (.025 / 2 + proud / 2), strip = tier === 'medium';
      for (const bx of xs) box('window_frame', x + bx, y + h / 2, barW, h, proud, bz, 'y', strip, face);
      // Split the cross bars at vertical bars: no overlapping volumes or
      // coplanar faces, including the two-sided Medium face strips.
      const ends = [-w / 2, ...xs, w / 2];
      for (const by of ys) for (let i = 0; i < ends.length - 1; i++) {
        const left = ends[i] + (i ? barW / 2 : 0), right = ends[i + 1] - (i < xs.length ? barW / 2 : 0);
        box('window_frame', x + (left + right) / 2, y + by, right - left, barW, proud, bz, 'x', strip, face);
      }
    }
  };
  const sash = (x, y, w, h, z, { left = 2.25 / 12, right = 2.25 / 12,
    bottom = 2.25 / 12, top = 2.25 / 12, upper = false, joinedX = 'x', joinedY = 'y' } = {}) => {
    left = Math.min(left, w / 4); right = Math.min(right, w / 4);
    bottom = Math.min(bottom, h / 4); top = Math.min(top, h / 4);
    frame(x, y, w, h, z, left, right, bottom, top, depth, joinedX, joinedY);
    glass(x + (left - right) / 2, y + bottom, w - left - right, h - bottom - top, z, upper);
  };
  const setback = .65 / 12, overlap = Math.min(1 / 12, height / 8, width / 8);
  if (type === 'double_hung' || type === 'single_hung') {
    const h = height / 2 + overlap;
    sash(0, 0, width, h, -setback, { top: 1.5 / 12, joinedY: 'y-' });
    sash(0, height - h, width, h, setback, { bottom: 1.5 / 12, upper: true, joinedY: 'y+' });
  } else if (type === 'slider') {
    const w = width / 2 + overlap;
    sash(-(width - w) / 2, 0, w, height, setback, { right: 1.5 / 12, joinedX: 'x-' });
    sash((width - w) / 2, 0, w, height, -setback, { left: 1.5 / 12, joinedX: 'x+' });
  } else if (type === 'fixed' || type === 'picture') {
    const stop = Math.min((type === 'picture' ? .5 : .75) / 12, width / 4, height / 4);
    const stopDepth = .5 / 12;
    for (const face of [-1, 1]) frame(0, 0, width, height, face * (.025 / 2 + stopDepth / 2), stop, stop, stop, stop, stopDepth);
    glass(0, stop, width - 2 * stop, height - 2 * stop, 0);
  } else sash(0, 0, width, height, 0, type === 'awning' ? { bottom: 3 / 12 } : {});

  for (const [part, geometries] of parts) {
    const geometry = mergeGeometries(geometries);
    if (part === 'window_frame') geometry.userData.bakeExcluded = true;
    geometries.forEach(g => g.dispose());
    const mesh = new THREE.Mesh(geometry, material(part));
    mesh.userData.part = part;
    mesh.castShadow = !mesh.material.transparent; mesh.receiveShadow = true;
    group.add(mesh);
  }
  return group;
}
