import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

export const DOOR_STYLES = Object.freeze(['six_panel', 'two_panel', 'three_panel', 'four_panel',
  'five_panel', 'flush', 'full_lite', 'half_lite', 'fifteen_lite', 'louvered']);

export function leafHinges(leaves, hinge = 'left') {
  const firstLeft = leaves % 2 === 0 || hinge !== 'right';
  return Array.from({ length: leaves }, (_, i) => (i % 2 === 0) === firstLeft ? 'left' : 'right');
}

// Leaf-local feet: bottom at y=0, centre plane z=0. Geometry is closed on
// both faces and merged by receiving part, ready for the building batch.
export function buildDoorLeaf({ width, height, style = 'six_panel', exterior = true,
  tier = 'high', hingeLeft = true, material }) {
  if (!DOOR_STYLES.includes(style)) style = 'six_panel';
  const group = new THREE.Group(), parts = new Map();
  const depth = (exterior ? 1.75 : 1.375) / 12;
  const add = (part, g, x = 0, y = 0, z = 0) => {
    g.translate(x, y, z);
    if (!parts.has(part)) parts.set(part, []);
    parts.get(part).push(g);
  };
  const box = (part, x, y, w, h, d = depth, z = 0, joinedEnds = false) => {
    if (w > 0 && h > 0 && d > 0) {
      const g = new THREE.BoxGeometry(w, h, d);
      // Rails end flush against full-depth stiles. Their hidden +/-x caps
      // can be omitted, keeping split rails within the Medium triangle budget.
      if (joinedEnds) g.setIndex(Array.from(g.index.array).slice(12));
      add(part, g, x, y, z);
    }
  };
  const railBox = (x, y, w, h) => box('door', x, y, w, h, depth, 0, true);
  // Keep the proportions on unusually small leaves without inverted cells.
  const stile = Math.min(4.5 / 12, width / 4), rail = Math.min(4.5 / 12, height / 12);
  const bottom = Math.min(9 / 12, height / 6), lock = Math.min(7.25 / 12, height / 10);
  const innerW = width - 2 * stile, innerH = height - bottom - rail;
  const glass = ['full_lite', 'half_lite', 'fifteen_lite'].includes(style);
  const frame = () => {
    for (const side of [-1, 1]) box('door', side * (width - stile) / 2, height / 2, stile, height);
    railBox(0, bottom / 2, innerW, bottom);
    railBox(0, height - rail / 2, innerW, rail);
  };
  const raised = (x, y, w, h) => {
    // Four perimeter rings: recessed rim, bevelled raised face, mirrored back.
    const bevel = Math.min(.075, w / 6, h / 6), rings = [], vertices = [], indices = [];
    for (const [inset, z] of [[0, -depth * .22], [bevel, -depth * .44],
      [0, depth * .22], [bevel, depth * .44]]) {
      for (const [sx, sy] of [[-1, -1], [1, -1], [1, 1], [-1, 1]])
        rings.push([x + sx * (w / 2 - inset), y + sy * (h / 2 - inset), z]);
    }
    const quad = (...corners) => {
      const base = vertices.length / 3;
      for (const corner of corners) vertices.push(...rings[corner]);
      indices.push(base, base + 1, base + 2, base, base + 2, base + 3);
    };
    for (let i = 0; i < 4; i++) {
      const j = (i + 1) % 4;
      quad(i, i + 4, j + 4, j); // back bevel
      quad(i + 8, j + 8, j + 12, i + 12); // front bevel
      quad(i, j, j + 8, i + 8); // panel edge
    }
    quad(4, 7, 6, 5); quad(12, 13, 14, 15);
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(vertices, 3));
    const uv = [];
    for (let i = 0; i < vertices.length; i += 3) uv.push((vertices[i] + width / 2) / width, vertices[i + 1] / height);
    g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
    g.setIndex(indices); g.computeVertexNormals(); add('door', g);
  };
  const panel = (x, y, w, h) => tier === 'high' ? raised(x, y, w, h)
    : box('door', x, y, w, h, depth * .45);

  if (glass) {
    // The low slab has a real aperture too: an opaque box behind glass would
    // defeat the two-sided sightline. No muntins or panel relief on Low.
    frame();
    let glassBottom = bottom;
    if (style === 'half_lite') {
      const split = Math.max(bottom, height / 2 - lock / 2);
      if (tier === 'low') box('door', 0, (bottom + split) / 2, innerW, split - bottom);
      else {
        const cols = innerW >= 8 / 12 ? 2 : 1, cw = (innerW - (cols - 1) * stile) / cols;
        if (cols > 1) box('door', 0, (bottom + split) / 2, stile, split - bottom);
        for (let c = 0; c < cols; c++) panel(-innerW / 2 + cw / 2 + c * (cw + stile),
          (bottom + split) / 2, cw, split - bottom);
      }
      railBox(0, split + lock / 2, innerW, lock);
      glassBottom = split + lock;
    }
    const glassTop = height - rail, gh = glassTop - glassBottom;
    box('pane', 0, (glassBottom + glassTop) / 2, innerW, gh, .02);
    if (style === 'fifteen_lite' && tier !== 'low') {
      const cols = innerW < 8 / 12 ? 1 : 3, muntin = Math.min(.06, innerW / 10);
      for (let c = 1; c < cols; c++) box('door', -innerW / 2 + innerW * c / cols,
        (glassBottom + glassTop) / 2, muntin, gh);
      for (let r = 1; r < 5; r++) for (let c = 0; c < cols; c++) {
        const left = -innerW / 2 + innerW * c / cols + (c ? muntin / 2 : 0);
        const right = -innerW / 2 + innerW * (c + 1) / cols - (c < cols - 1 ? muntin / 2 : 0);
        railBox((left + right) / 2, glassBottom + gh * r / 5, right - left, muntin);
      }
    }
  } else if (tier === 'low' || style === 'flush') {
    box('door', 0, height / 2, width, height);
  } else {
    frame();
    if (style === 'louvered') {
      const count = Math.max(1, Math.floor(innerH / .15)), pitch = innerH / count;
      for (let i = 0; i < count; i++) {
        const g = new THREE.BoxGeometry(innerW, pitch * 1.05, .035);
        g.rotateX(Math.PI / 5);
        add('door', g, 0, bottom + pitch * (i + .5));
      }
    } else {
      const rows = { six_panel: 3, two_panel: 2, three_panel: 3, four_panel: 2, five_panel: 5 }[style];
      const cols = ['six_panel', 'four_panel'].includes(style) && innerW >= 8 / 12 ? 2 : 1;
      const cw = (innerW - (cols - 1) * stile) / cols;
      const rails = Array.from({ length: rows - 1 }, (_, i) => i === 0 && rows <= 3 ? lock : rail);
      // Six-panel's short upper fields and taller lower fields remain scaled.
      const weights = style === 'six_panel' ? [2, 2, 1] : Array(rows).fill(1);
      const available = innerH - rails.reduce((a, b) => a + b, 0), total = weights.reduce((a, b) => a + b, 0);
      if (cols > 1) box('door', 0, bottom + innerH / 2, stile, innerH);
      let y = bottom;
      for (let r = 0; r < rows; r++) {
        const ph = available * weights[r] / total;
        for (let c = 0; c < cols; c++) panel(-innerW / 2 + cw / 2 + c * (cw + stile), y + ph / 2, cw, ph);
        y += ph;
        if (r < rails.length) {
          for (let c = 0; c < cols; c++) railBox(-innerW / 2 + cw / 2 + c * (cw + stile), y + rails[r] / 2, cw, rails[r]);
          y += rails[r];
        }
      }
    }
  }
  if (exterior) box('door', 0, .25 / 12, width, .5 / 12, depth + .12);
  if (tier !== 'low') {
    const free = hingeLeft ? 1 : -1, x = free * (width / 2 - Math.min(2.375 / 12, width / 4));
    const knobY = Math.min(3, height - .15), boltY = Math.min(knobY + .5, height - .1);
    for (const side of [-1, 1]) {
      for (const y of exterior ? [knobY, boltY] : [knobY]) {
        const g = tier === 'high' ? new THREE.CylinderGeometry(.09, .09, .025, 8)
          : new THREE.CircleGeometry(.09, 4);
        if (tier === 'high') g.rotateX(Math.PI / 2);
        else if (side < 0) g.rotateY(Math.PI);
        add('door_hardware', g, x, y, side * (depth / 2 + .013));
      }
      const knob = tier === 'high' ? new THREE.SphereGeometry(.09, 8, 4) : new THREE.OctahedronGeometry(.09, 0);
      // OctahedronGeometry is non-indexed; merge all parts as indexed geometry.
      if (!knob.index) knob.setIndex(Array.from({ length: knob.attributes.position.count }, (_, i) => i));
      add('door_hardware', knob, x, knobY, side * (depth / 2 + .09));
    }
    if (tier === 'high') for (const y of [height * .15, height * .5, height * .85])
      add('door_hardware', new THREE.CylinderGeometry(.035, .035, .24, 6),
        -free * width / 2, y, depth / 2);
  }
  for (const [part, geometries] of parts) {
    const geometry = mergeGeometries(geometries);
    // Tier-dependent leaves and hardware use the model lighting grid.
    geometry.userData.bakeExcluded = true;
    geometries.forEach(g => g.dispose());
    const mesh = new THREE.Mesh(geometry, material(part));
    mesh.userData.part = part;
    mesh.castShadow = !mesh.material.transparent; mesh.receiveShadow = true;
    group.add(mesh);
  }
  return group;
}
