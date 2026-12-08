import * as THREE from 'three';
import { groundAt, buildingBase, segmentIntersection } from './twin_ground.js';
import { terrainGeometry } from './twin_terrain_mesh.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';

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
  return { type: 'posts', lip_in: 1, post_in: 6, post_shape: 'square', spacing_ft: 8,
    ...fields, materials: { posts: null, skirt: null,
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

// Closed mitred skirt slab for one coalesced interval along a skirt edge.
// Outer cap sits at +depth/2 along outward normal (lip line), inner cap at
// -depth/2 (lip + depth). End caps mitre cleanly at polygon corners without
// gaps or overhangs; cap UVs stay in feet on both large faces.
function mitredSkirtSlab(b0, b1, top, a, unit, depth, x0Out, x1Out, x0In, x1In) {
  const out = [unit[1], -unit[0]], half = depth / 2;
  const pt = (x, h, side) => [
    a[0] + unit[0] * x + out[0] * side * half,
    h,
    -(a[1] + unit[1] * x + out[1] * side * half),
  ];
  const o00 = pt(x0Out, b0, 1), o10 = pt(x1Out, b1, 1), o11 = pt(x1Out, top, 1), o01 = pt(x0Out, top, 1);
  const i00 = pt(x0In, b0, -1), i10 = pt(x1In, b1, -1), i11 = pt(x1In, top, -1), i01 = pt(x0In, top, -1);
  const positions = [], uvs = [];
  const tri = (p0, u0, p1, u1, p2, u2) => {
    positions.push(...p0, ...p1, ...p2);
    uvs.push(...u0, ...u1, ...u2);
  };
  const leftTall = top - b0 > 1e-9, rightTall = top - b1 > 1e-9;
  if (rightTall) tri(o00, [x0Out, b0], o10, [x1Out, b1], o11, [x1Out, top]);
  if (leftTall) tri(o00, [x0Out, b0], o11, [x1Out, top], o01, [x0Out, top]);
  if (rightTall) tri(i00, [x0In, b0], i11, [x1In, top], i10, [x1In, b1]);
  if (leftTall) tri(i00, [x0In, b0], i01, [x0In, top], i11, [x1In, top]);
  tri(o01, [x0Out, half], o11, [x1Out, half], i11, [x1In, -half]);
  tri(o01, [x0Out, half], i11, [x1In, -half], i01, [x0In, -half]);
  tri(o00, [x0Out, half], i00, [x0In, -half], i10, [x1In, -half]);
  tri(o00, [x0Out, half], i10, [x1In, -half], o10, [x1Out, half]);
  if (leftTall) {
    tri(i00, [-half, b0], o00, [half, b0], o01, [half, top]);
    tri(i00, [-half, b0], o01, [half, top], i01, [-half, top]);
  }
  if (rightTall) {
    tri(o10, [half, b1], i10, [-half, b1], i11, [-half, top]);
    tri(o10, [half, b1], i11, [-half, top], o11, [half, top]);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  g.computeVertexNormals();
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
  const posts = [], spans = [], supports = [], skirts = [];
  const ground = p => groundAt(plan, ...worldPoint(building, p)) - base;
  // On enclosed foundations the flush skirt covers the posts' outer faces below
  // the rim beam; size each below-beam support from its projection onto every
  // adjacent or nearby skirt plane so all vertices stay behind the skirt's
  // inner face (including square posts on diagonal edges and mixed corners),
  // while leaving layout metadata and non-enclosed foundations untouched.
  const lip = f.lip_in / 12;
  const skirtPlanes = enclosed ? (() => {
    const ring = insetPorch(porch.polygon, 0);
    return ring.map((p, i) => {
      const q = ring[(i + 1) % ring.length], dx = q[0] - p[0], dy = q[1] - p[1], len = Math.hypot(dx, dy);
      return len < 1e-8 ? null : { p, q, len, ux: dx / len, uy: dy / len, inX: -dy / len, inY: dx / len };
    });
  })() : null;
  const enclosedPostWidth = (at, edge, j) => {
    const n = skirtPlanes.length, prevEdge = (edge + n - 1) % n;
    const innerLine = lip + skirtDepth;
    const reachLimit = innerLine + width * Math.SQRT2 / 2 + 1e-3;
    let maxHalf = width / 2;
    for (let k = 0; k < n; k++) {
      const sp = skirtPlanes[k];
      if (!sp) continue;
      const dIn = (at[0] - sp.p[0]) * sp.inX + (at[1] - sp.p[1]) * sp.inY;
      const adjacent = k === edge || (j === 0 && k === prevEdge);
      if (!adjacent) {
        if (dIn <= 0) continue;
        const proj = Math.max(0, Math.min(sp.len, (at[0] - sp.p[0]) * sp.ux + (at[1] - sp.p[1]) * sp.uy));
        const segDist = Math.hypot(at[0] - (sp.p[0] + sp.ux * proj), at[1] - (sp.p[1] + sp.uy * proj));
        if (segDist > reachLimit) continue;
      }
      const avail = dIn - innerLine;
      if (avail <= 0) return 0;
      const clearance = Math.min(0.002, avail * 0.5);
      const factor = f.post_shape === 'round' ? 1 : Math.abs(sp.inX) + Math.abs(sp.inY);
      maxHalf = Math.min(maxHalf, (avail - clearance) / factor);
    }
    return Math.max(0, 2 * maxHalf);
  };
  const postTop = enclosed ? beamBottom : slabBottom;
  outline.forEach((a, edge) => {
    const b = outline[(edge + 1) % outline.length], length = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (length < 1e-8) return;
    const unit = b.map((v, i) => (v - a[i]) / length), count = Math.max(1, Math.ceil(length / f.spacing_ft));
    const along = t => a.map((v, i) => v + unit[i] * t);
    const beam = new THREE.BoxGeometry(length + width, PORCH_BEAM_FT, width);
    beam.rotateY(Math.atan2(unit[1], unit[0])).translate((a[0] + b[0]) / 2, (slabBottom + beamBottom) / 2, -(a[1] + b[1]) / 2);
    supports.push(beam);
    for (let j = 0; j < count; j++) {
      const at = along(length * j / count), bottom = Math.min(slabBottom, ground(at));
      posts.push({ at, bottom, top: slabBottom, edge });
      const pw = enclosed ? enclosedPostWidth(at, edge, j) : width;
      if (bottom < postTop - 1e-8 && pw >= 1e-3) {
        const g = f.post_shape === 'round' ? new THREE.CylinderGeometry(pw / 2, pw / 2, postTop - bottom, 16)
          : new THREE.BoxGeometry(pw, postTop - bottom, pw);
        supports.push(g.translate(at[0], (bottom + postTop) / 2, -at[1]));
      }
      const lo = length * j / count + width / 2, hi = length * (j + 1) / count - width / 2;
      if (hi <= lo) continue;
      spans.push({ edge, from: along(lo), to: along(hi), top: beamBottom });
    }
  });
  if (enclosed) {
    const skirtOutline = insetPorch(porch.polygon, lip + skirtDepth / 2);
    const outerOutline = insetPorch(porch.polygon, lip);
    const innerOutline = insetPorch(porch.polygon, lip + skirtDepth);
    skirtOutline.forEach((a, edge) => {
      const next = (edge + 1) % skirtOutline.length, b = skirtOutline[next];
      const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
      if (length < 1e-8) return;
      const unit = [(b[0] - a[0]) / length, (b[1] - a[1]) / length];
      const along = t => [a[0] + unit[0] * t, a[1] + unit[1] * t];
      const proj = p => (p[0] - a[0]) * unit[0] + (p[1] - a[1]) * unit[1];
      const uAOut = proj(outerOutline[edge]), uAIn = proj(innerOutline[edge]);
      const uBOut = proj(outerOutline[next]), uBIn = proj(innerOutline[next]);
      const mitreValid = uBOut > uAOut + 1e-8 && uBIn > uAIn + 1e-8;
      const minCut = mitreValid ? Math.max(0, uAOut, uAIn) + 1e-6 : 1e-6;
      const maxCut = mitreValid ? Math.min(length, uBOut, uBIn) - 1e-6 : length - 1e-6;
      const wa = worldPoint(building, a), wb = worldPoint(building, b), cuts = [0, length];
      for (let u = 1; u < length; u++) if (u > minCut && u < maxCut) cuts.push(u);
      for (const pad of plan.site?.terraces || []) pad.polygon.forEach((c, i) => {
        const hit = segmentIntersection(wa, wb, c, pad.polygon[(i + 1) % pad.polygon.length]);
        if (hit) {
          const u = Math.hypot(hit[0] - wa[0], hit[1] - wa[1]);
          if (u > minCut && u < maxCut) cuts.push(u);
        }
      });
      cuts.sort((x, y) => x - y);
      const panels = [];
      for (let k = 0; k + 1 < cuts.length; k++) {
        const u0 = cuts[k], u1 = cuts[k + 1], epsilon = Math.min(1e-7, (u1 - u0) / 10);
        if (u1 - u0 < 1e-8) continue;
        const bottom0 = Math.min(beamBottom, ground(along(u0 + epsilon)));
        const bottom1 = Math.min(beamBottom, ground(along(u1 - epsilon)));
        if (Math.min(bottom0, bottom1) >= beamBottom - 1e-8) continue;
        // Retain terrain samples on bends and both sides of a pad step, but
        // coalesce collinear intervals: a flat edge is exactly one slab.
        const prev = panels.at(-1), slope = (bottom1 - bottom0) / (u1 - u0);
        if (prev && Math.abs(prev[1][0] - u0) < 1e-8 && Math.abs(prev[1][1] - bottom0) < 1e-6
            && Math.abs((prev[1][1] - prev[0][1]) / (prev[1][0] - prev[0][0]) - slope) < 1e-6) {
          prev[1] = [u1, bottom1]; prev[2] = [u1, beamBottom];
        } else {
          panels.push([[u0, bottom0], [u1, bottom1], [u1, beamBottom], [u0, beamBottom]]);
        }
      }
      for (const panel of panels) {
        const u0 = panel[0][0], u1 = panel[1][0], b0 = panel[0][1], b1 = panel[1][1];
        const x0Out = mitreValid && u0 === 0 ? uAOut : u0;
        const x0In = mitreValid && u0 === 0 ? uAIn : u0;
        const x1Out = mitreValid && u1 === length ? uBOut : u1;
        const x1In = mitreValid && u1 === length ? uBIn : u1;
        skirts.push(mitredSkirtSlab(b0, b1, beamBottom, a, unit, skirtDepth, x0Out, x1Out, x0In, x1In));
      }
    });
  }
  return { supports: merged(supports), skirt: merged(skirts), posts, spans, outline, slabBottom, beamBottom };
}
