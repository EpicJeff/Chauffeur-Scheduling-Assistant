import * as THREE from 'three';
import { groundAt, buildingBase, segmentIntersection } from './twin_ground.js';
import { terrainGeometry } from './twin_terrain_mesh.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

import { sectionHeight } from './twin_roof.js';

// Include edges: a wall on the next floor's outline supports its slab too.
export function contains(poly, [x, y]) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [ax, ay] = poly[j], [bx, by] = poly[i], dx = bx - ax, dy = by - ay;
    const t = Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy || 1)));
    if (Math.hypot(x - ax - t * dx, y - ay - t * dy) < 1e-7) return true;
    if ((ay > y) !== (by > y) && x < ax + dx * (y - ay) / dy) inside = !inside;
  }
  return inside;
}

export function matchingPorchRoom(building, porch, firstLevel) {
  return (building.rooms || []).find(room => room.kind === 'porch' && room.polygon?.length >= 3
    && room.level === (porch.level || firstLevel) && (room.id === porch.id
      || room.polygon.every(p => contains(porch.polygon, p)) && porch.polygon.every(p => contains(room.polygon, p))));
}

// A deck can omit its foundation when one built flat roof supports its footprint.
export function porchRestsOnRoof(porch, slabBottom, sections) {
  return porch.polygon?.length >= 3 && sections.some(section => section.kind === 'flat'
    && section.state !== 'ghost' && section.state !== 'proposal'
    && porch.polygon.every(([x, y]) => {
      const top = sectionHeight(section, x, y);
      return top !== null && Math.abs(slabBottom - top) <= .5;
    }));
}

export const PORCH_SLAB_FT = .25;
export const porchFoundationRole = material => ({ stone: 'base', brick: 'porch_brick', concrete: 'patio_concrete' }[material] || 'base');

// Intersect inward-offset edge lines. Mitres preserve the requested lip on
// angled and concave outlines, in either winding (not a centroid scale).
export function insetPorch(poly, lip) {
  poly = poly.filter((p, i) => Math.hypot(p[0] - poly[(i + poly.length - 1) % poly.length][0], p[1] - poly[(i + poly.length - 1) % poly.length][1]) > 1e-9);
  if (poly.length < 3) return [];
  const area = poly.reduce((sum, p, i) => { const q = poly[(i + 1) % poly.length]; return sum + p[0] * q[1] - p[1] * q[0]; }, 0);
  const ring = area > 0 ? poly : [...poly].reverse();
  if (!lip) return ring.map(p => [...p]);
  const lines = ring.map((p, i) => {
    const q = ring[(i + 1) % ring.length], dx = q[0] - p[0], dy = q[1] - p[1], length = Math.hypot(dx, dy);
    return { p: [p[0] - dy / length * lip, p[1] + dx / length * lip], d: [dx / length, dy / length] };
  });
  return lines.map((line, i) => {
    const prev = lines[(i + lines.length - 1) % lines.length], [dx, dy] = prev.d, [ex, ey] = line.d;
    const den = dx * ey - dy * ex;
    if (Math.abs(den) < 1e-9) return line.p;
    const t = ((line.p[0] - prev.p[0]) * ey - (line.p[1] - prev.p[1]) * ex) / den;
    return [prev.p[0] + dx * t, prev.p[1] + dy * t];
  });
}

export function porchPlinthGeometry(plan, building, porch, top, base) {
  const outline = insetPorch(porch.polygon, (porch.foundation?.lip_in ?? 1) / 12);
  const angle = (building.rotation || 0) * Math.PI / 180, pos = building.position || [0, 0];
  const world = p => [pos[0] + Math.cos(angle) * p[0] - Math.sin(angle) * p[1], pos[1] + Math.sin(angle) * p[0] + Math.cos(angle) * p[1]];
  const points = outline.map(world), positions = [], uvs = [];
  const emit = (...vertices) => vertices.forEach(([p, h, u]) => { positions.push(p[0], h, -p[1]); uvs.push(u, h); });
  outline.forEach((a, i) => {
    const b = outline[(i + 1) % outline.length], wa = points[i], wb = points[(i + 1) % points.length];
    const length = Math.hypot(b[0] - a[0], b[1] - a[1]), cuts = [0, 1];
    for (let d = 1; d < length; d++) cuts.push(d / length);
    // Split at every layer boundary. Each interval samples from its own side
    // of a sharp step: two heights at one x/y give a vertical skirt, no ramp.
    for (const pad of plan.site?.terraces || []) pad.polygon.forEach((c, j) => {
      const hit = segmentIntersection(wa, wb, c, pad.polygon[(j + 1) % pad.polygon.length]);
      if (hit) cuts.push(Math.hypot(hit[0] - wa[0], hit[1] - wa[1]) / length);
    });
    cuts.sort((a, b) => a - b);
    const point = t => a.map((v, k) => v + (b[k] - v) * t);
    const bottom = t => Math.min(top, groundAt(plan, ...world(point(t))) - base);
    for (let j = 0; j + 1 < cuts.length; j++) {
      const lo = cuts[j], hi = cuts[j + 1]; if (hi - lo < 1e-8) continue;
      const p = point(lo), q = point(hi), epsilon = Math.min(1e-7, (hi - lo) * 1e-5);
      const p0 = [p, bottom(lo + epsilon), lo * length], q0 = [q, bottom(hi - epsilon), hi * length];
      const p1 = [p, top, lo * length], q1 = [q, top, hi * length];
      // insetPorch is CCW in lot XY; mapping Y to -Z makes this order outward.
      emit(p0, q0, q1, p0, q1, p1);
    }
  });
  const sides = new THREE.BufferGeometry();
  sides.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  sides.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2)); sides.computeVertexNormals();
  const cap = new THREE.ShapeGeometry(new THREE.Shape(outline.map(p => new THREE.Vector2(...p))))
    .rotateX(-Math.PI / 2).translate(0, top, 0);
  // Close the underside against the same layered terrain, including its step
  // skirts. All tiers use this same authored tessellation for baked lighting.
  const ground = terrainGeometry(plan, points, 'high', { skirts: true, retainWallSkirts: true });
  const gp = ground.attributes.position;
  for (let i = 0; i < gp.count; i++) gp.setY(i, Math.min(base + top, gp.getY(i)));
  const index = ground.index;
  for (let i = 0; i < index.count; i += 3) { const a = index.getX(i); index.setX(i, index.getX(i + 2)); index.setX(i + 2, a); }
  ground.translate(-pos[0], -base, pos[1]).rotateY(-angle); ground.computeVertexNormals();
  const capPlain = cap.index ? cap.toNonIndexed() : cap, groundPlain = ground.toNonIndexed();
  const result = mergeGeometries([capPlain, sides, groundPlain]);
  for (const geometry of new Set([cap, capPlain, ground, groundPlain, sides])) geometry.dispose();
  return result;
}


export const POST_SLAB_FT = 4 / 12;
export const PORCH_BEAM_FT = 8 / 12;
export function porchFoundation(value = {}) {
  const { skirt, material, ...fields } = value;
  return { type: 'posts', lip_in: 1, post_in: 6, post_shape: 'square', spacing_ft: 8, skirt_inset_in: 0,
    ...fields, materials: { posts: null, beams: null, skirt: null,
      solid: material ? { id: porchFoundationRole(material) } : null, ...value.materials,
      ...(skirt && !value.materials?.skirt ? { skirt: { id: skirt === 'panel' ? 'siding' : 'lattice' } } : {}) } };
}
const worldPoint = (building, p) => {
  const a = (building.rotation || 0) * Math.PI / 180, pos = building.position || [0, 0];
  return [pos[0] + Math.cos(a) * p[0] - Math.sin(a) * p[1], pos[1] + Math.sin(a) * p[0] + Math.cos(a) * p[1]];
};
export function porchOnGrade(plan, building, porch, floor, base = buildingBase(plan, building)) {
  return porch.polygon.every(p => Math.abs(base + floor - groundAt(plan, ...worldPoint(building, p))) <= 9 / 12 + 1e-8);
}

function merged(parts) {
  if (!parts.length) return null;
  const plain = parts.map(g => g.index ? g.toNonIndexed() : g);
  const result = mergeGeometries(plain);
  for (const g of new Set([...parts, ...plain])) g.dispose();
  return result;
}
// A closed half-inch surface also reads from inside with ordinary FrontSide
// library materials. ExtrudeGeometry's cap UVs are the authored [u, height] feet.
export function panelPrism(poly, a, unit, depth) {
  const shape = new THREE.Shape(poly.map(p => new THREE.Vector2(...p)));
  const g = new THREE.ExtrudeGeometry(shape, { depth, bevelEnabled: false, steps: 1 });
  const x = new THREE.Vector3(unit[0], 0, -unit[1]), y = new THREE.Vector3(0, 1, 0);
  const z = new THREE.Vector3().crossVectors(x, y);
  return g.translate(0, 0, -depth / 2).applyMatrix4(new THREE.Matrix4().makeBasis(x, y, z).setPosition(a[0], 0, -a[1]));
}

// Project placed solids in building-local feet. Keep CylinderGeometry's unwrapped
// angle (including its duplicated seam), scaled to arc length on round sides.
export function worldFeetUVs(geometry) {
  const g = geometry.index ? geometry.toNonIndexed() : geometry;
  const p = g.attributes.position, uv = g.attributes.uv;
  const radius = geometry.type === 'CylinderGeometry' ? geometry.parameters.radiusTop : null;
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3();
  for (let i = 0; i < p.count; i += 3) {
    a.fromBufferAttribute(p, i); b.fromBufferAttribute(p, i + 1); c.fromBufferAttribute(p, i + 2);
    const normal = b.sub(a).cross(c.sub(a)).normalize();
    const cap = Math.abs(normal.y) >= Math.max(Math.abs(normal.x), Math.abs(normal.z));
    const horizontal = Math.hypot(normal.x, normal.z);
    for (let j = i; j < i + 3; j++) {
      const x = p.getX(j), y = p.getY(j), z = p.getZ(j);
      uv.setXY(j, cap ? x : radius !== null ? uv.getX(j) * 2 * Math.PI * radius
        : (x * normal.z - z * normal.x) / horizontal, cap ? z : y);
    }
  }
  if (g !== geometry) geometry.dispose();
  return g;
}

// Geometry is authored once, in building-local feet, independent of render tier.
// Return the layout too so the shelf/tests can describe the actual construction.
export function porchSupportGeometry(plan, building, porch, floor, base = buildingBase(plan, building)) {
  const f = porchFoundation(porch.foundation), width = f.post_in / 12;
  const skirtDepth = .5 / 12, enclosed = f.type === 'enclosed';
  const slabBottom = floor - POST_SLAB_FT, beamBottom = slabBottom - PORCH_BEAM_FT;
  // Lip is to the outer post faces; the corner centres sit half a post farther in.
  const outline = insetPorch(porch.polygon, f.lip_in / 12 + width / 2);
  const postLayout = [], spans = [], postGeoms = [], beamGeoms = [], skirts = [];
  const ground = p => groundAt(plan, ...worldPoint(building, p)) - base;
  const postTop = enclosed ? beamBottom : slabBottom;
  const rawInset = Number.isFinite(f.skirt_inset_in) ? f.skirt_inset_in : 0;
  const skirtInset = Math.max(0, Math.min(Math.max(0, f.post_in - .5), rawInset)) / 12;
  const skirtOutShift = width / 2 - skirtInset - skirtDepth / 2;
  const orientSquare = enclosed && f.post_shape === 'square';
  const edges = outline.map((a, edge) => {
    const b = outline[(edge + 1) % outline.length], length = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (length < 1e-8) return null;
    const unit = [(b[0] - a[0]) / length, (b[1] - a[1]) / length];
    return { a, b, length, unit, out: [unit[1], -unit[0]] };
  });
  const cornerInfo = outline.map((_, edge) => {
    const curr = edges[edge];
    if (!orientSquare || !curr) return { setback: width / 2, miter: null };
    let prev = null;
    for (let step = 1; step < outline.length; step++) {
      prev = edges[(edge - step + outline.length) % outline.length];
      if (prev) break;
    }
    if (!prev) return { setback: width / 2, miter: null };
    const dot = prev.unit[0] * curr.unit[0] + prev.unit[1] * curr.unit[1];
    const cross = prev.unit[0] * curr.unit[1] - prev.unit[1] * curr.unit[0];
    // 90-degree (and collinear) corners keep a standard edge-aligned square box:
    // both outer faces sit flush on the two adjacent skirt planes and meet both panels.
    const standardSquare = Math.abs(dot) < 1e-6 || Math.abs(cross) < 1e-6;
    const half = width / 2;
    const cOut = standardSquare ? [0, 0] : [(half * curr.out[1] - prev.out[1] * half) / cross, (prev.out[0] * half - half * curr.out[0]) / cross];
    const cIn = [-cOut[0], -cOut[1]];
    const proj = Math.abs(cOut[0] * curr.unit[0] + cOut[1] * curr.unit[1]);
    const setback = Math.max(half, proj);
    // Build the full, simple strip junction before limiting its extent. Moving
    // only the strip ends inside cOut/cIn folds the contour on short edges.
    const rawPts = standardSquare ? [
      [-half, -half], [half, -half], [half, half], [-half, half],
    ].map(([u, v]) => [curr.unit[0] * u + curr.out[0] * v, curr.unit[1] * u + curr.out[1] * v]) : [
      [-prev.unit[0] * setback + prev.out[0] * half, -prev.unit[1] * setback + prev.out[1] * half],
      cOut,
      [curr.unit[0] * setback + curr.out[0] * half, curr.unit[1] * setback + curr.out[1] * half],
      [curr.unit[0] * setback - curr.out[0] * half, curr.unit[1] * setback - curr.out[1] * half],
      // A convex corner can fill the inner strip notch while retaining both
      // panel end planes. A concave corner must keep its inside mitre.
      ...(cross < 0 ? [cIn] : []),
      [-prev.unit[0] * setback - prev.out[0] * half, -prev.unit[1] * setback - prev.out[1] * half],
    ];
    const clean = pts => pts.filter((p, i) => {
      const q = pts[(i + pts.length - 1) % pts.length];
      return Math.hypot(p[0] - q[0], p[1] - q[1]) > 1e-7;
    });
    let poly = clean(rawPts), clipped = false;
    // Each end owns at most half of an adjacent segment. Clip the entire
    // footprint to those planes, so two short-edge posts meet without overlap.
    for (const [unit, limit] of [[curr.unit, curr.length / 2], [prev.unit.map(v => -v), prev.length / 2]]) {
      const distance = p => p[0] * unit[0] + p[1] * unit[1] - limit;
      if (poly.every(p => distance(p) <= 1e-9)) continue;
      const next = [];
      poly.forEach((p, i) => {
        const q = poly[(i + 1) % poly.length], dp = distance(p), dq = distance(q);
        if (dp <= 0) next.push(p);
        if ((dp <= 0) !== (dq <= 0)) next.push(p.map((v, k) => v + (q[k] - v) * dp / (dp - dq)));
      });
      poly = clean(next); clipped = true;
    }
    // Panel cuts come from the final footprint, separately for the two edges.
    return {
      setback: Math.max(...poly.map(p => p[0] * curr.unit[0] + p[1] * curr.unit[1])),
      incomingSetback: Math.max(...poly.map(p => -p[0] * prev.unit[0] - p[1] * prev.unit[1])),
      miter: standardSquare && !clipped ? null : poly,
    };
  });
  outline.forEach((a, edge) => {
    const info = edges[edge];
    if (!info) return;
    const { length, unit, out } = info;
    const count = Math.max(1, Math.ceil(length / f.spacing_ft));
    const along = t => a.map((v, i) => v + unit[i] * t);
    const edgeAngle = Math.atan2(unit[1], unit[0]);
    const startSetback = cornerInfo[edge].setback;
    const endCorner = cornerInfo[(edge + 1) % outline.length];
    const endSetback = endCorner.incomingSetback ?? endCorner.setback;
    const beam = new THREE.BoxGeometry(length + width, PORCH_BEAM_FT, width);
    beam.rotateY(edgeAngle).translate((a[0] + info.b[0]) / 2, (slabBottom + beamBottom) / 2, -(a[1] + info.b[1]) / 2);
    beamGeoms.push(worldFeetUVs(beam));
    for (let j = 0; j < count; j++) {
      const at = along(length * j / count), bottom = Math.min(slabBottom, ground(at));
      postLayout.push({ at, bottom, top: slabBottom, edge });
      if (bottom < postTop - 1e-8) {
        let g;
        if (f.post_shape === 'round') {
          g = new THREE.CylinderGeometry(width / 2, width / 2, postTop - bottom, 16)
            .translate(at[0], (bottom + postTop) / 2, -at[1]);
        } else if (orientSquare && j === 0 && cornerInfo[edge].miter) {
          const shape = new THREE.Shape(cornerInfo[edge].miter.map(p => new THREE.Vector2(...p)));
          g = new THREE.ExtrudeGeometry(shape, { depth: postTop - bottom, bevelEnabled: false, steps: 1 })
            .rotateX(-Math.PI / 2).translate(at[0], bottom, -at[1]);
        } else {
          g = new THREE.BoxGeometry(width, postTop - bottom, width);
          if (orientSquare) g.rotateY(edgeAngle);
          g.translate(at[0], (bottom + postTop) / 2, -at[1]);
        }
        postGeoms.push(worldFeetUVs(g));
      }
      const lo = orientSquare && j === 0 ? startSetback : length * j / count + width / 2;
      const hi = orientSquare && j === count - 1 ? length - endSetback : length * (j + 1) / count - width / 2;
      if (hi <= lo || (orientSquare && hi - lo < 1e-8)) continue;
      spans.push({ edge, from: along(lo), to: along(hi), top: beamBottom });
      if (!enclosed) continue;
      const spanLen = hi - lo;
      const pLo = [a[0] + unit[0] * lo + out[0] * skirtOutShift, a[1] + unit[1] * lo + out[1] * skirtOutShift];
      const pHi = [a[0] + unit[0] * hi + out[0] * skirtOutShift, a[1] + unit[1] * hi + out[1] * skirtOutShift];
      const skirtAt = u => [pLo[0] + unit[0] * u, pLo[1] + unit[1] * u];
      const wa = worldPoint(building, pLo), wb = worldPoint(building, pHi), cuts = [0, spanLen];
      for (let u = 1; u < spanLen; u++) cuts.push(u);
      for (const pad of plan.site?.terraces || []) pad.polygon.forEach((c, i) => {
        const hit = segmentIntersection(wa, wb, c, pad.polygon[(i + 1) % pad.polygon.length]);
        if (hit) cuts.push(Math.hypot(hit[0] - wa[0], hit[1] - wa[1]));
      });
      cuts.sort((x, y) => x - y);
      const panels = [];
      for (let k = 0; k + 1 < cuts.length; k++) {
        const u0 = cuts[k], u1 = cuts[k + 1], epsilon = Math.min(1e-7, (u1 - u0) / 10);
        if (u1 - u0 < 1e-8) continue;
        const bottom0 = Math.min(beamBottom, ground(skirtAt(u0 + epsilon)));
        const bottom1 = Math.min(beamBottom, ground(skirtAt(u1 - epsilon)));
        if (Math.min(bottom0, bottom1) >= beamBottom - 1e-8) continue;
        // Retain terrain samples on bends and both sides of a pad step, but
        // coalesce collinear intervals: a flat span is exactly one slab.
        const prev = panels.at(-1), slope = (bottom1 - bottom0) / (u1 - u0);
        if (prev && Math.abs(prev[1][0] - u0) < 1e-8 && Math.abs(prev[1][1] - bottom0) < 1e-6
            && Math.abs((prev[1][1] - prev[0][1]) / (prev[1][0] - prev[0][0]) - slope) < 1e-6) {
          prev[1] = [u1, bottom1]; prev[2] = [u1, beamBottom];
        } else {
          panels.push([[u0, bottom0], [u1, bottom1], [u1, beamBottom], [u0, beamBottom]]);
        }
      }
      for (const panel of panels) skirts.push(panelPrism(panel, pLo, unit, skirtDepth));
    }
  });
  return { posts: merged(postGeoms), beams: merged(beamGeoms), skirt: merged(skirts), postLayout, spans, outline, slabBottom, beamBottom };
}
