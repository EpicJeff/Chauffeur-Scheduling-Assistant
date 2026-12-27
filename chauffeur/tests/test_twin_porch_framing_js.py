"""Rule 4: porch framing lines up: beams, ends, soffits, corners and gutters."""
import os
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node
from roof_profile import HOOK

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE.replace('const ALL = [];', HOOK + '\nconst ALL = [];') + r"""
const THREE = await import('three');
const G = await import(file('static/twin/twin_generator.js'));
const R = await import(file('static/twin/twin_roof.js'));
const PB = await import(file('static/twin/porch_beams.js'));
const U = await import(file('static/twin/gutters.js'));
const { FASCIA, ROOF_THICKNESS } = await import(file('static/twin/trim_dims.js'));
const { roofPoint } = await import(file('static/twin/roof_supports.js'));
const { seamGaps } = await import(file('tests/twin_seam_probe.mjs'));
const { structurePatch } = await import(file('static/twin/structure_patch.js'));
const { installOpeningPatch } = await import(file('static/twin/opening_patch.js'));
const { createSkyCover, writeWeatherOpen } = await import(file('static/twin/sky/sky_cover.js'));
const { porchSupportGeometry, porchFoundation } = await import(file('static/twin/twin_porch_foundation.js'));

const FT = 0.3048;
const TOL = 1e-3;
const rect = (x, y, X, Y) => [[x, y], [X, y], [X, Y], [x, Y]];
const near = (a, b, tol = TOL, msg = '') =>
  assert.ok(Math.abs(a - b) <= tol, `${msg ? msg + ': ' : ''}${a.toFixed(5)} != ${b.toFixed(5)} (tol ${tol})`);

function plan(b) { return { buildings: [b], site: {}, materials: {} }; }
async function build(b) {
  const out = G.buildTwin(plan(b), { materials: {} }, 'low', { viewing: true });
  await out.ready;
  return out;
}

function makeGablePorch() {
  const walls = [
    { id: 'w0', level: 'L1', from: [0, 0], to: [16, 0], height: 10, thickness: 0.5, exterior: true },
    { id: 'w1', level: 'L1', from: [16, 0], to: [16, 16], height: 10, thickness: 0.5, exterior: true },
    { id: 'w2', level: 'L1', from: [16, 16], to: [0, 16], height: 10, thickness: 0.5, exterior: true },
    { id: 'w3', level: 'L1', from: [0, 16], to: [0, 0], height: 10, thickness: 0.5, exterior: true },
  ];
  return {
    id: 'gable_porch', position: [0, 0], base: 0, rotation: 0, materials: {},
    levels: [{ id: 'L1', elevation: 0, ceiling: 10, outline: rect(0, 0, 16, 16) }],
    walls, rooms: [], openings: [], anchors: [], items: [], fixtures: [], lights: [], stairs: [], roofs: [],
    roof: {
      sections: [
        { id: 'main', roof: 'main', level: 'L1', kind: 'gable', rect: [0, 0, 16, 16], ridge: 'x', plate: 10, pitch: 8, overhang: 1 },
        { id: 'porch_r', roof: 'porch_r', level: 'L1', kind: 'gable', rect: [2, -8, 14, 0], ridge: 'y', plate: 10, pitch: 6, overhang: 1,
          gable_ends: { y0: 'closed' }, gutters: { x0: true, x1: true } },
      ],
      flags: [], extensions: [],
    },
    porches: [{
      id: 'p1', level: 'L1', floor: 0, polygon: rect(2, -8, 14, 0),
      columns: [
        { at: [2.33, -7.67], size: 0.67 },
        { at: [8.0, -7.67], size: 0.67 },
        { at: [13.67, -7.67], size: 0.67 },
      ],
    }],
  };
}

function makeShedPatio() {
  // Photo case: main gable 31 x 22 pitch 11, patio shed 8.5 deep pitch 3 low side out,
  // closed ends at both ends, posts 0.67 square inset 0.33 at outer corners.
  const walls = [
    { id: 'w0', level: 'L1', from: [0, 0], to: [31, 0], height: 10, thickness: 0.5, exterior: true },
    { id: 'w1', level: 'L1', from: [31, 0], to: [31, 22], height: 10, thickness: 0.5, exterior: true },
    { id: 'w2', level: 'L1', from: [31, 22], to: [0, 22], height: 10, thickness: 0.5, exterior: true },
    { id: 'w3', level: 'L1', from: [0, 22], to: [0, 0], height: 10, thickness: 0.5, exterior: true },
  ];
  return {
    id: 'shed_patio', position: [0, 0], base: 0, rotation: 0, materials: {},
    levels: [{ id: 'L1', elevation: 0, ceiling: 10, outline: rect(0, 0, 31, 22) }],
    walls, rooms: [], openings: [], anchors: [], items: [], fixtures: [], lights: [], stairs: [], roofs: [],
    roof: {
      sections: [
        { id: 'main', roof: 'main', level: 'L1', kind: 'gable', rect: [0, 0, 31, 22], ridge: 'y', plate: 10, pitch: 11, overhang: 1,
          gutters: { x0: true, x1: true } },
        { id: 'patio_r', roof: 'patio_r', level: 'L1', kind: 'shed', rect: [29.5, 0, 38, 22], low_side: 'x1', plate: 10, pitch: 3, overhang: 1,
          gable_ends: { y0: 'closed', y1: 'closed' }, gutters: { x1: true } },
      ],
      flags: [], extensions: [],
    },
    porches: [{
      id: 'patio', level: 'L1', floor: 0, polygon: rect(31, 0, 38, 22),
      columns: [
        { at: [37.67, 0.33], size: 0.67 },
        { at: [37.67, 11.0], size: 0.67 },
        { at: [37.67, 21.67], size: 0.67 },
      ],
    }],
  };
}

function makeWrapPorch() {
  const walls = [
    { id: 'w0', level: 'L1', from: [0, 0], to: [24, 0], height: 13, thickness: 0.5, exterior: true },
    { id: 'w1', level: 'L1', from: [24, 0], to: [24, 20], height: 13, thickness: 0.5, exterior: true },
    { id: 'w2', level: 'L1', from: [24, 20], to: [0, 20], height: 13, thickness: 0.5, exterior: true },
    { id: 'w3', level: 'L1', from: [0, 20], to: [0, 0], height: 13, thickness: 0.5, exterior: true },
  ];
  const poly = [[0, -8], [32, -8], [32, 20], [24, 20], [24, 0], [0, 0]];
  return {
    id: 'wrap_porch', position: [0, 0], base: 0, rotation: 0, materials: {},
    levels: [{ id: 'L1', elevation: 0, ceiling: 13, outline: rect(0, 0, 24, 20) }],
    walls, rooms: [], openings: [], anchors: [], items: [], fixtures: [], lights: [], stairs: [], roofs: [],
    roof: {
      sections: [
        { id: 'main', roof: 'main', level: 'L1', kind: 'gable', rect: [0, 0, 24, 20], ridge: 'x', plate: 13, pitch: 8, overhang: 1 },
        { id: 'leg_s', roof: 'leg_s', roof_group: 'wrap', level: 'L1', kind: 'shed', rect: [0, -8, 32, 0], low_side: 'y0', plate: 10, pitch: 3, overhang: 1,
          edges: [{ setting: 'sloped', overhang_ft: 1, gutter: true }, { setting: 'gable', overhang_ft: 1 }, { setting: 'gable', overhang_ft: 0 }, { setting: 'gable', overhang_ft: 1 }],
          gable_ends: { x0: 'closed' }, gutters: { y0: true } },
        { id: 'leg_e', roof: 'leg_e', roof_group: 'wrap', level: 'L1', kind: 'shed', rect: [24, -8, 32, 20], low_side: 'x1', plate: 10, pitch: 3, overhang: 1,
          edges: [{ setting: 'gable', overhang_ft: 1 }, { setting: 'sloped', overhang_ft: 1, gutter: true }, { setting: 'gable', overhang_ft: 1 }, { setting: 'gable', overhang_ft: 0 }],
          gable_ends: { y1: 'closed' }, gutters: { x1: true } },
      ],
      flags: [], extensions: [],
    },
    porches: [{
      id: 'wrap', level: 'L1', floor: 0, polygon: poly,
      columns: [
        { at: [0.33, -7.67], size: 0.67 },
        { at: [16.0, -7.67], size: 0.67 },
        { at: [31.67, -7.67], size: 0.67 },
        { at: [31.67, 6.0], size: 0.67 },
        { at: [31.67, 19.67], size: 0.67 },
      ],
    }],
  };
}

function snapParts(out, partName, pieceId = null) {
  const rows = [];
  out.root.traverse(o => {
    if (!o.isMesh || o.layers.isEnabled(31)) return;
    const p = o.geometry.attributes.position, idx = o.geometry.index?.array;
    for (const r of o.userData.snapRanges || []) {
      if (r.part !== partName && r.bakePart !== partName) continue;
      if (pieceId && r.pieceId !== pieceId) continue;
      const v = [];
      for (let i = r.start; i < r.start + r.count; i++) {
        const j = idx ? idx[i] : i;
        v.push([p.getX(j), -p.getZ(j), p.getY(j)]);
      }
      const box = [0, 1, 2].map(k => [Math.min(...v.map(pt => pt[k])), Math.max(...v.map(pt => pt[k]))]);
      rows.push({ r, v, box, material: o.material?.name });
    }
  });
  return rows;
}

function visibleMeshes(out) {
  out.root.updateMatrixWorld(true);
  const meshes = [], saved = new Map();
  out.root.traverse(o => {
    if (!o.isMesh || o.layers.isEnabled(31) || /rain/i.test(o.name)) return;
    const mats = Array.isArray(o.material) ? o.material : [o.material];
    if (mats.some(m => /rain/i.test(m?.name || ''))) return;
    for (let p = o; p; p = p.parent) if (!p.visible) return;
    meshes.push(o);
    for (const m of mats) if (!saved.has(m)) { saved.set(m, m.side); m.side = THREE.DoubleSide; }
  });
  return { meshes, restore: () => { for (const [m, side] of saved) m.side = side; } };
}

function worldFn(out, b) {
  const angle = (b.rotation || 0) * Math.PI / 180, c = Math.cos(angle), s = Math.sin(angle), pos = b.position || [0, 0];
  const level = b.levels[0], base = (out.levelElevations[`${b.id}:${level.id}`] ?? ((b.base || 0) + level.elevation)) - level.elevation;
  return p => new THREE.Vector3((pos[0] + c * p[0] - s * p[1]) * FT, (base + p[2]) * FT, (-pos[1] - s * p[0] - c * p[1]) * FT);
}

function probeBoxedSoffit(out, b, section, axis, sign, faceLine, fasciaLine, uLo, uHi, isRake, beamTop, beamBot, label) {
  const { meshes, restore } = visibleMeshes(out);
  const toWorld = worldFn(out, b), ray = new THREE.Raycaster();
  const plain = section.roof_frame ? { ...section, roof_frame: null } : section;
  const roofZAt = (x, y) => Math.min(...R.planes(plain).map(q => q[0] * x + q[1] * y + q[2]));
  const pt2 = (u, line) => axis ? [u, line] : [line, u];
  const toLocal = p3 => section.roof_frame ? [...roofPoint(section, p3.slice(0, 2)), p3[2]] : p3;
  try {
    const overhang = sign * (fasciaLine - faceLine);
    if (overhang <= 0.05) return;
    for (const fu of [0.2, 0.5, 0.8]) {
      const u = uLo + (uHi - uLo) * fu;
      const zFasciaTop = roofZAt(...pt2(u, fasciaLine));
      const zExpected = isRake
        ? zFasciaTop - FASCIA.depthFt
        : Math.min(beamTop, zFasciaTop - FASCIA.depthFt);
      for (const fd of [0.25, 0.5, 0.75]) {
        const line = faceLine + sign * overhang * fd;
        const xy = pt2(u, line);
        const orig = toWorld(toLocal([...xy, beamBot - 1]));
        const dest = toWorld(toLocal([...xy, zExpected + 1]));
        const dir = dest.clone().sub(orig).normalize();
        ray.set(orig, dir); ray.near = 1e-6; ray.far = (zExpected - (beamBot - 1) + 0.5) * FT;
        const hits = ray.intersectObjects(meshes, false);
        assert.ok(hits.length > 0, `${label}: upward soffit ray missed at u=${u.toFixed(2)}, line=${line.toFixed(2)}`);
        const hitZ = hits[0].point.y / FT - ((out.levelElevations[`${b.id}:${b.levels[0].id}`] ?? ((b.base || 0) + b.levels[0].elevation)) - b.levels[0].elevation);
        assert.ok(Math.abs(hitZ - zExpected) <= 0.02,
          `${label}: boxed soffit height ${hitZ.toFixed(4)} != expected ${zExpected.toFixed(4)} at u=${u.toFixed(2)}, line=${line.toFixed(2)}`);
      }
      // Rake-only step ray; eave boxing is checked by the upward rays above.
      const zMidGap = zExpected + 0.05;
      const roofUnder = roofZAt(...pt2(u, faceLine)) - ROOF_THICKNESS;
      if (zMidGap < roofUnder - 0.02 && isRake) {
        const from = toWorld(toLocal([...pt2(u, fasciaLine - sign * 0.05), zMidGap]));
        const to = toWorld(toLocal([...pt2(u, faceLine + sign * 0.02), zMidGap]));
        const delta = to.clone().sub(from);
        ray.set(from, delta.clone().normalize()); ray.near = 1e-6; ray.far = delta.length() + 0.05 * FT;
        const hits = ray.intersectObjects(meshes, false);
        assert.ok(hits.length > 0, `${label}: horizontal ray in rake step hit nothing at u=${u.toFixed(2)}, z=${zMidGap.toFixed(3)}`);
      }
    }
  } finally {
    restore();
  }
}

function assertButtCorner(beams, cornerPost, beamAFilter, beamBFilter, label) {
  const a = beams.find(beamAFilter), b = beams.find(beamBFilter);
  assert.ok(a && b, `${label}: both corner beams exist`);
  // Determine each beam's axis (narrow dim = 0.5)
  const axisOf = row => (row.box[0][1] - row.box[0][0]) < (row.box[1][1] - row.box[1][0]) ? 0 : 1;
  const axA = axisOf(a), axB = axisOf(b);
  assert.notEqual(axA, axB, `${label}: corner beams are perpendicular`);
  const lineA = (a.box[axA][0] + a.box[axA][1]) / 2;
  const lineB = (b.box[axB][0] + b.box[axB][1]) / 2;
  near(lineA, cornerPost[axA], TOL, `${label}: beam A centre on corner post`);
  near(lineB, cornerPost[axB], TOL, `${label}: beam B centre on corner post`);
  // Corner square [lineB - 0.25, lineB + 0.25] x [lineA - 0.25, lineA + 0.25]
  const w = PB.BEAM_WIDTH / 2;
  const cornerMin = [0, 1].map(k => (k === axA ? lineA : lineB) - w);
  const cornerMax = [0, 1].map(k => (k === axA ? lineA : lineB) + w);
  // Check exact overlap area in XY between beam A and beam B must be 0 (butt joint, no overlap!)
  const ovX = Math.max(0, Math.min(a.box[0][1], b.box[0][1]) - Math.max(a.box[0][0], b.box[0][0]));
  const ovY = Math.max(0, Math.min(a.box[1][1], b.box[1][1]) - Math.max(a.box[1][0], b.box[1][0]));
  assert.ok(ovX * ovY <= 1e-5, `${label}: corner beams overlap (${ovX.toFixed(4)} x ${ovY.toFixed(4)})`);
  // Check neither beam protrudes past the corner outer faces
  const coversA = a.box[axB][0] <= cornerMin[axB] + TOL && a.box[axB][1] >= cornerMax[axB] - TOL;
  const coversB = b.box[axA][0] <= cornerMin[axA] + TOL && b.box[axA][1] >= cornerMax[axA] - TOL;
  assert.ok((coversA && !coversB) || (!coversA && coversB),
    `${label}: exactly one beam runs through the corner post box (coversA=${coversA}, coversB=${coversB}, A=${JSON.stringify(a.box.slice(0,2))}, B=${JSON.stringify(b.box.slice(0,2))})`);
  // Check the butting beam touches the through beam's inner face with zero gap
  if (coversA) {
    // B runs along axA; its end nearest lineA must touch cornerMin[axA] or cornerMax[axA]
    const bEnd = Math.abs(b.box[axA][0] - lineA) < Math.abs(b.box[axA][1] - lineA) ? b.box[axA][0] : b.box[axA][1];
    const distToFace = Math.min(Math.abs(bEnd - cornerMin[axA]), Math.abs(bEnd - cornerMax[axA]));
    assert.ok(distToFace <= TOL, `${label}: butting beam B gap ${distToFace.toFixed(4)} at corner`);
  } else {
    const aEnd = Math.abs(a.box[axB][0] - lineB) < Math.abs(a.box[axB][1] - lineB) ? a.box[axB][0] : a.box[axB][1];
    const distToFace = Math.min(Math.abs(aEnd - cornerMin[axB]), Math.abs(aEnd - cornerMax[axB]));
    assert.ok(distToFace <= TOL, `${label}: butting beam A gap ${distToFace.toFixed(4)} at corner`);
  }
}

function assertPostCentres(beam, axis, posts, label) {
  const other = 1 - axis, lo = beam.box[other][0], hi = beam.box[other][1];
  const centreAtEnd = end => {
    const points = beam.v.filter(p => Math.abs(p[other] - end) < 0.01);
    return [axis, other].map(k => (Math.min(...points.map(p => p[k])) + Math.max(...points.map(p => p[k]))) / 2);
  };
  const a = centreAtEnd(lo), c = centreAtEnd(hi);
  for (const p of posts) near(a[0] + (c[0] - a[0]) * (p[other] - a[1]) / (c[1] - a[1]), p[axis], TOL, `${label}: authored post ${p}`);
}

function assertSkewButt(a, b, post, label) {
  const cross = (a, b, p) => (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]);
  const hull = row => {
    const pts = [...new Map(row.v.map(p => [p.slice(0, 2).join(','), p.slice(0, 2)])).values()]
      .sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    const half = points => { const out = []; for (const p of points) {
      while (out.length > 1 && cross(out.at(-2), out.at(-1), p) <= 0) out.pop(); out.push(p);
    } return out.slice(0, -1); };
    return [...half(pts), ...half(pts.slice().reverse())];
  };
  const pa = hull(a), pb = hull(b);
  let overlap = pa;
  for (let i = 0; i < pb.length; i++) {
    const x = pb[i], y = pb[(i + 1) % pb.length], kept = [];
    for (let j = 0; j < overlap.length; j++) {
      const p = overlap[j], q = overlap[(j + 1) % overlap.length], dp = cross(x, y, p), dq = cross(x, y, q);
      if (dp >= 0) kept.push(p);
      if (dp * dq < 0) kept.push(p.map((v, k) => v + dp / (dp - dq) * (q[k] - v)));
    }
    overlap = kept;
  }
  const area = Math.abs(overlap.reduce((s, p, i) => { const q = overlap[(i + 1) % overlap.length]; return s + p[0] * q[1] - p[1] * q[0]; }, 0)) / 2;
  assert.ok(area < 1e-4, `${label}: beam overlap ${area} sq ft`);
  const distance = (p, x, y) => {
    const dx = y[0] - x[0], dy = y[1] - x[1];
    const t = Math.max(0, Math.min(1, ((p[0] - x[0]) * dx + (p[1] - x[1]) * dy) / (dx * dx + dy * dy)));
    return Math.hypot(p[0] - x[0] - t * dx, p[1] - x[1] - t * dy);
  };
  const toEdges = (points, polygon) => Math.min(...points.flatMap(p => polygon.map((x, i) => distance(p, x, polygon[(i + 1) % polygon.length]))));
  assert.ok(Math.min(toEdges(pa, pb), toEdges(pb, pa)) <= TOL, `${label}: butt has no gap`);
  for (const polygon of [pa, pb]) assert.ok(toEdges([post], polygon) <= PB.BEAM_WIDTH / 2 + TOL, `${label}: joint stays over corner post`);
}

function assertGuttersOnFascia(out, b, sectionIds, label) {
  const ss = out.roofSurfaces.get(b.id).sections;
  const runs = U.gutterRuns(plan(b), out.roofSurfaces);
  const gutterRows = snapParts(out, 'gutter').filter(row => sectionIds.includes(row.r.pieceId));
  for (const secId of sectionIds) {
    const sec = ss.find(s => s.id === secId);
    const plain = sec.roof_frame ? { ...sec, roof_frame: null } : sec;
    const rb = R.roofBounds(plain);
    const secRuns = runs.filter(r => r.segments.some(s => s.roof === (sec.roof || sec.id)));
    assert.ok(secRuns.length > 0, `${label}: ${secId} has gutter runs`);
    // Determine which sides of this roof section are open (not mitred to a perpendicular gutter)
    const ang = (b.rotation || 0) * Math.PI / 180, ca = Math.cos(ang), sa = Math.sin(ang);
    const bx = b.position?.[0] || 0, by = b.position?.[1] || 0;
    const base = (out.levelElevations[`${b.id}:${b.levels[0].id}`] ?? ((b.base || 0) + b.levels[0].elevation)) - b.levels[0].elevation;
    const toLoc = p => {
      const u = p[0] / FT - bx, v = -p[2] / FT - by;
      return [ca * u + sa * v, -sa * u + ca * v, p[1] / FT - base];
    };
    const mitredCorners = [];
    for (const r of secRuns) {
      for (let i = 0; i + 1 < r.segments.length; i++) {
        const s0 = r.segments[i], s1 = r.segments[i + 1];
        if (Math.hypot(s0.b[0] - s1.a[0], s0.b[2] - s1.a[2]) <= 0.35 * FT) {
          mitredCorners.push(toLoc(s0.b));
        }
      }
    }
    // Every vertex of gutter+downspout owned by secId must stay within the fascia corner along the eave run
    // (outward trough thickness is allowed only perpendicular to the eave, or at a mitred corner).
    const secMeshRows = gutterRows.filter(row => row.r.pieceId === secId);
    assert.ok(secMeshRows.length > 0, `${label}: ${secId} has drawn gutter geometry`);
    for (const seg of secRuns.flatMap(r => r.segments.filter(s => s.roof === (sec.roof || sec.id)))) {
      const a = toLoc(seg.a), c = toLoc(seg.b);
      const axis = Math.abs(seg.outward[0]) > Math.abs(seg.outward[1]) ? 0 : 1;
      const other = 1 - axis;
      const sign = seg.outward[axis] > 0 ? 1 : -1;
      const fasciaLine = rb[axis + (sign > 0 ? 2 : 0)];
      near(a[axis], fasciaLine, TOL, `${label}: ${secId} gutter segment start on fascia line`);
      near(c[axis], fasciaLine, TOL, `${label}: ${secId} gutter segment end on fascia line`);
      // Check drawn vertices near this eave do not hang past open fascia corners along `other`
      const openLo = !mitredCorners.some(mc => Math.abs(mc[other] - rb[other]) < 0.2);
      const openHi = !mitredCorners.some(mc => Math.abs(mc[other] - rb[other + 2]) < 0.2);
      for (const row of secMeshRows) {
        for (const pt of row.v) {
          if (Math.abs(pt[axis] - fasciaLine) > 1.5) continue;
          if (openLo) assert.ok(pt[other] >= rb[other] - TOL,
            `${label}: ${secId} gutter/downspout hangs past low fascia corner (${pt[other].toFixed(4)} < ${rb[other].toFixed(4)})`);
          if (openHi) assert.ok(pt[other] <= rb[other + 2] + TOL,
            `${label}: ${secId} gutter/downspout hangs past high fascia corner (${pt[other].toFixed(4)} > ${rb[other + 2].toFixed(4)})`);
        }
      }
    }
  }
}

await test('shed patio against gable wall: beam on post line, flush closed ends, boxed soffits, butt corners, gutter on fascia', async () => {
  const b = makeShedPatio(), out = await build(b);
  const beams = snapParts(out, 'porch-beam', 'patio');
  const fills = snapParts(out, 'gable-end-wall', 'patio_r');
  assert.equal(beams.length, 3, 'patio has 3 porch beams');
  assert.equal(fills.length, 2, 'patio has 2 closed ends');

  const south = beams.find(r => r.box[1][1] < 2);
  const north = beams.find(r => r.box[1][0] > 20);
  const east = beams.find(r => r.box[0][0] > 36);
  assert.ok(south && north && east, 'south, north and east beams present');

  // 1. Beam centres on post lines (x = 37.67, y = 0.33, y = 21.67)
  near((east.box[0][0] + east.box[0][1]) / 2, 37.67, TOL, 'east beam centre');
  near((south.box[1][0] + south.box[1][1]) / 2, 0.33, TOL, 'south beam centre');
  near((north.box[1][0] + north.box[1][1]) / 2, 21.67, TOL, 'north beam centre');

  // 2. Closed-end faces coplanar with beam outer faces (y = 0.08, y = 21.92)
  const fillS = fills.find(r => r.box[1][1] < 2);
  const fillN = fills.find(r => r.box[1][0] > 20);
  assert.ok(fillS && fillN, 'south and north closed-end fills present');
  near(fillS.box[1][0], south.box[1][0], TOL, 'south fill outer face == south beam outer face');
  near(fillN.box[1][1], north.box[1][1], TOL, 'north fill outer face == north beam outer face');
  near(fillS.box[2][0], south.box[2][1], TOL, 'south fill sits on south beam top');
  near(fillN.box[2][0], north.box[2][1], TOL, 'north fill sits on north beam top');

  // 3. Boxed soffits: eave x1 (37.92..39) and closed rakes y0 (-1..0.08), y1 (21.92..23)
  const patioSec = out.roofSurfaces.get(b.id).sections.find(s => s.id === 'patio_r');
  const beamTop = east.box[2][1], beamBot = east.box[2][0];
  probeBoxedSoffit(out, b, patioSec, 0, 1, 37.92, 39, 1, 21, false, beamTop, beamBot, 'patio eave x1');
  probeBoxedSoffit(out, b, patioSec, 1, -1, 0.08, -1, 31.5, 37.5, true, beamTop, beamBot, 'patio rake y0');
  probeBoxedSoffit(out, b, patioSec, 1, 1, 21.92, 23, 31.5, 37.5, true, beamTop, beamBot, 'patio rake y1');
  assert.deepEqual(seamGaps(out, b), [], 'shed patio seam probe has 0 gaps');

  // 4. Corner butt joints over corner posts [37.67, 0.33] and [37.67, 21.67]
  assertButtCorner(beams, [37.67, 0.33], r => r === south, r => r === east, 'patio SE corner');
  assertButtCorner(beams, [37.67, 21.67], r => r === north, r => r === east, 'patio NE corner');

  // 5. Gutter ends and downspouts stay on fascia line
  assertGuttersOnFascia(out, b, ['patio_r'], 'shed patio');
});

await test('gable porch with inset front posts: beam on post line, flush closed gable, boxed soffits, butt corners, gutters on fascia', async () => {
  const b = makeGablePorch(), out = await build(b);
  const beams = snapParts(out, 'porch-beam', 'p1');
  const fills = snapParts(out, 'gable-end-wall', 'porch_r');
  assert.equal(beams.length, 3, 'gable porch has 3 beams');
  assert.equal(fills.length, 1, 'gable porch has 1 closed end');

  const front = beams.find(r => r.box[1][1] < -6);
  const west = beams.find(r => r.box[0][1] < 4);
  const east = beams.find(r => r.box[0][0] > 12);
  assert.ok(front && west && east);

  near((front.box[1][0] + front.box[1][1]) / 2, -7.67, TOL, 'gable front beam centre');
  near((west.box[0][0] + west.box[0][1]) / 2, 2.33, TOL, 'gable west beam centre');
  near((east.box[0][0] + east.box[0][1]) / 2, 13.67, TOL, 'gable east beam centre');

  near(fills[0].box[1][0], front.box[1][0], TOL, 'gable closed end flush with front beam outer face');
  near(fills[0].box[2][0], front.box[2][1], TOL, 'gable closed end sits on front beam top');

  assertButtCorner(beams, [2.33, -7.67], r => r === front, r => r === west, 'gable SW corner');
  assertButtCorner(beams, [13.67, -7.67], r => r === front, r => r === east, 'gable SE corner');

  const sec = out.roofSurfaces.get(b.id).sections.find(s => s.id === 'porch_r');
  const beamTop = front.box[2][1], beamBot = front.box[2][0];
  probeBoxedSoffit(out, b, sec, 1, -1, -7.92, -9, 2.5, 13.5, true, beamTop, beamBot, 'gable rake y0');
  probeBoxedSoffit(out, b, sec, 0, -1, 2.08, 1, -7.5, -0.5, false, beamTop, beamBot, 'gable eave x0');
  probeBoxedSoffit(out, b, sec, 0, 1, 13.92, 15, -7.5, -0.5, false, beamTop, beamBot, 'gable eave x1');
  assert.deepEqual(seamGaps(out, b).filter(g => g.roof === 'porch_r'), [], 'gable porch seam probe 0 gaps');

  assertGuttersOnFascia(out, b, ['porch_r'], 'gable porch');
});

await test('wrap porch turning a corner: post lines, butt corner, flush closed ends, boxed soffits, gutters on fascia', async () => {
  const b = makeWrapPorch(), out = await build(b);
  const beams = snapParts(out, 'porch-beam', 'wrap');
  const fills = snapParts(out, 'gable-end-wall');
  assert.ok(beams.length >= 4, 'wrap porch has beams on all open edges');
  assert.equal(fills.length, 2, 'wrap porch has 2 closed ends');

  const southCorner = beams.find(r => (r.box[1][1] - r.box[1][0]) < 1 && r.box[1][1] < -6 && r.box[0][1] > 30);
  const eastCorner = beams.find(r => (r.box[0][1] - r.box[0][0]) < 1 && r.box[0][0] > 30 && r.box[1][0] < -5);
  const westEnd = beams.find(r => (r.box[0][1] - r.box[0][0]) < 1 && r.box[0][1] < 2);
  const northEnd = beams.find(r => (r.box[1][1] - r.box[1][0]) < 1 && r.box[1][0] > 18);
  assert.ok(southCorner && eastCorner && westEnd && northEnd, 'all wrap corner beams found');

  near((southCorner.box[1][0] + southCorner.box[1][1]) / 2, -7.67, TOL, 'wrap south beam centre');
  near((eastCorner.box[0][0] + eastCorner.box[0][1]) / 2, 31.67, TOL, 'wrap east beam centre');
  near((westEnd.box[0][0] + westEnd.box[0][1]) / 2, 0.33, TOL, 'wrap west beam centre');
  near((northEnd.box[1][0] + northEnd.box[1][1]) / 2, 19.67, TOL, 'wrap north beam centre');

  assertButtCorner(beams, [31.67, -7.67], r => r === southCorner, r => r === eastCorner, 'wrap outer SE corner');
  const southWest = beams.find(r => (r.box[1][1] - r.box[1][0]) < 1 && r.box[1][1] < -6 && r.box[0][0] < 1);
  const eastNorth = beams.find(r => (r.box[0][1] - r.box[0][0]) < 1 && r.box[0][0] > 30 && r.box[1][1] > 18);
  assertButtCorner(beams, [0.33, -7.67], r => r === southWest, r => r === westEnd, 'wrap SW corner');
  assertButtCorner(beams, [31.67, 19.67], r => r === northEnd, r => r === eastNorth, 'wrap NE corner');

  const fillW = fills.find(r => r.r.pieceId === 'leg_s');
  const fillN = fills.find(r => r.r.pieceId === 'leg_e');
  near(fillW.box[0][0], westEnd.box[0][0], TOL, 'wrap west closed end flush with west beam');
  near(fillN.box[1][1], northEnd.box[1][1], TOL, 'wrap north closed end flush with north beam');

  const legS = out.roofSurfaces.get(b.id).sections.find(s => s.id === 'leg_s');
  const legE = out.roofSurfaces.get(b.id).sections.find(s => s.id === 'leg_e');
  const beamTop = southCorner.box[2][1], beamBot = southCorner.box[2][0];
  probeBoxedSoffit(out, b, legS, 1, -1, -7.92, -9, 1, 31, false, beamTop, beamBot, 'wrap south eave');
  probeBoxedSoffit(out, b, legE, 0, 1, 31.92, 33, -7, 19, false, beamTop, beamBot, 'wrap east eave');
  probeBoxedSoffit(out, b, legS, 0, -1, 0.08, -1, -7.5, -0.5, true, beamTop, beamBot, 'wrap west rake');
  probeBoxedSoffit(out, b, legE, 1, 1, 19.92, 21, 24.5, 31.5, true, beamTop, beamBot, 'wrap north rake');
  assert.deepEqual(seamGaps(out, b).filter(g => (g.roof === 'leg_s' || g.roof === 'leg_e') && g.against !== 'leg_s' && g.against !== 'leg_e'), [], 'wrap porch seam probe 0 gaps against walls/main');

  assertGuttersOnFascia(out, b, ['leg_s', 'leg_e'], 'wrap porch');
});

await test('beam reaches corner post past porch polygon and no-column edge falls back to polygon edge', async () => {
  const b = makeGablePorch();
  // Shrink porch polygon slightly short of the roof corner posts at [2.33, -7.67] and [13.67, -7.67]
  b.porches[0].polygon = rect(2.5, -7.4, 13.5, 0);
  const out = await build(b);
  const beams = snapParts(out, 'porch-beam', 'p1');
  const front = beams.find(r => r.box[1][1] < -6);
  const west = beams.find(r => r.box[0][1] < 4);
  const east = beams.find(r => r.box[0][0] > 12);
  assertButtCorner(beams, [2.33, -7.67], r => r === front, r => r === west, 'polygon-short SW corner');
  assertButtCorner(beams, [13.67, -7.67], r => r === front, r => r === east, 'polygon-short SE corner');

  // Remove all columns -> beam centres sit on porch polygon edge
  const bNoCols = makeGablePorch();
  bNoCols.porches[0].columns = [];
  const out2 = await build(bNoCols);
  const beams2 = snapParts(out2, 'porch-beam', 'p1');
  const front2 = beams2.find(r => r.box[1][1] < -6);
  const west2 = beams2.find(r => r.box[0][1] < 4);
  const east2 = beams2.find(r => r.box[0][0] > 12);
  near((front2.box[1][0] + front2.box[1][1]) / 2, -8.0, TOL, 'no-col front beam on polygon edge');
  near((west2.box[0][0] + west2.box[0][1]) / 2, 2.0, TOL, 'no-col west beam on polygon edge');
  near((east2.box[0][0] + east2.box[0][1]) / 2, 14.0, TOL, 'no-col east beam on polygon edge');
});

await test('no-column framing follows the porch edge even beside an offset end wall', async () => {
  const b = makeGablePorch();
  b.porches[0].columns = [];
  b.walls.push({ id: 'offset-end', level: 'L1', from: [2, -8.6], to: [14, -8.6],
    height: 8, thickness: 0.5, exterior: true });
  const out = await build(b), front = snapParts(out, 'porch-beam', 'p1').find(r => r.box[1][1] < -6);
  near((front.box[1][0] + front.box[1][1]) / 2, -8, TOL, 'fallback beam centre');
  near(snapParts(out, 'gable-end-wall', 'porch_r')[0].box[1][0], front.box[1][0], TOL, 'fallback fill face');
});

await test('legacy shed pent ends box the overhang exactly like closed ends', async () => {
  const b = makeShedPatio();
  b.roof.sections[1].gable_ends = { y0: 'pent', y1: 'pent' };
  const out = await build(b), sec = out.roofSurfaces.get(b.id).sections.find(s => s.id === 'patio_r');
  const east = snapParts(out, 'porch-beam', 'patio').find(r => r.box[0][0] > 36);
  probeBoxedSoffit(out, b, sec, 1, -1, 0.08, -1, 31.5, 37.5, true, east.box[2][1], east.box[2][0], 'legacy shed rake');
});

await test('slightly skewed authored post lines keep every post centred', async () => {
  const b = makeGablePorch(), cols = b.porches[0].columns;
  cols[0].at[1] = -7.676; cols[2].at[1] = -7.664;
  const out = await build(b), front = snapParts(out, 'porch-beam', 'p1').find(r => r.box[1][1] < -6);
  assertPostCentres(front, 1, cols.map(c => c.at), 'skew front');
});

for (const [label, points] of [
  ['paired corner posts', [[2.33, -7.67], [3, -7.59]]],
  ['paired corner posts with far post', [[2.33, -7.67], [2.9, -7.58], [13.67, -7.2]]],
]) await test(`short-baseline row stays on its mean line: ${label}`, async () => {
  const b = makeGablePorch();
  b.porches[0].columns = points.map(at => ({ at, size: .67 }));
  const out = await build(b);
  const front = snapParts(out, 'porch-beam', 'p1').find(r => r.box[0][1] - r.box[0][0] > 10);
  assert.ok(front, 'front beam spans the porch');
  const mean = (points[0][1] + points[1][1]) / 2;
  for (const p of front.v) assert.ok(Math.abs(p[1] - mean) <= .1 + PB.BEAM_WIDTH / 2 + TOL,
    `front beam drifts from mean post line: ${p[1]} vs ${mean}`);
});

await test('far post still supports the beam beside a short-baseline cluster', async () => {
  const b = makeGablePorch();
  b.porches[0].columns = [[2.33, -7.67], [2.9, -7.58], [13.67, -7.2]].map(at => ({ at, size: .67 }));
  const out = await build(b);
  const front = snapParts(out, 'porch-beam', 'p1').find(r => r.box[0][1] - r.box[0][0] > 10);
  const far = b.porches[0].columns.at(-1);
  assert.ok(front, 'front beam exists');
  // The far post is off the selected row; its authored footprint must still bear the beam.
  const xs = front.v.filter(p => Math.abs(p[0] - far.at[0]) < .7).map(p => p[1]);
  assert.ok(xs.length, 'front beam reaches the far post');
  assert.ok(Math.min(...xs) < far.at[1] + far.size / 2 && Math.max(...xs) > far.at[1] - far.size / 2,
    'far post footprint intersects the front beam');
});

await test('post slope uses the absolute four-foot floor and clamps drift in either direction', async () => {
  for (const [spread, offset, slope] of [[3.99, .08, 0], [4, .02, .005], [4, .08, .1 / 12], [4, -.08, -.1 / 12]]) {
    const b = makeGablePorch();
    b.porches[0].columns = [[2.33, -7.67], [2.33 + spread, -7.67 + offset]].map(at => ({ at, size: .67 }));
    const authored = structuredClone(b);
    const out = await build(b);
    const rows = PB.porchRoofEdges(b, out.roofSurfaces.get(b.id).sections);
    const front = rows.find(r => r.axis === 1 && r.edgeLine === -8);
    assert.ok(front, 'front framing row exists');
    near(front.slope, slope, 1e-8, `spread ${spread}, offset ${offset}`);
    assert.ok(Math.abs(front.slope) * (front.high - front.low) <= .1 + 1e-8, 'full-span drift is bounded');
    assert.deepEqual(b, authored, 'authored values stay unchanged');
  }
});

await test('roof split one foot from porch corner does not overlap beam segments', async () => {
  const b = makeGablePorch(), roof = b.roof.sections.pop();
  b.porches[0].columns = [];
  b.roof.sections.push({ ...roof, id: 'corner-roof', roof: 'corner-roof', rect: [2, -8, 3, 0] },
    { ...roof, id: 'remaining-roof', roof: 'remaining-roof', rect: [3, -8, 14, 0] });
  const out = await build(b);
  const front = snapParts(out, 'porch-beam', 'p1').filter(r => r.box[1][1] < -7).sort((a, b) => a.box[0][0] - b.box[0][0]);
  assert.equal(front.length, 2, 'front edge has two roof-owned segments');
  assert.ok(front[0].box[0][1] <= front[1].box[0][0] + TOL, 'split segments never overlap');
  near(front[0].box[0][1], front[1].box[0][0], TOL, 'split segments meet');
});

await test('open fascia pipe stays inside its corner with an axis-aligned kick-out', async () => {
  const b = makeShedPatio();
  b.roof.sections = [b.roof.sections[1]];
  b.roof.sections[0].downspouts = { x1: [{ at: 0 }, { at: 1 }] };
  b.porches[0].columns = [];
  b.walls = [];
  const out = await build(b);
  const sp = out.gutters.spouts.find(s => s.mount === 'free' && -s.top[2] / FT < 2);
  assert.ok(sp, 'free outlet at the open fascia start');
  const line = -sp.top[2] / FT, topZ = sp.top[1] / FT;
  near(line, -1, TOL, 'authored endpoint placement stays unchanged');
  for (const p of sp.path) near(-p[2] / FT, line, TOL, 'placement kick-out stays perpendicular to fascia');
  const drawnLine = line + Math.hypot(U.GUTTER.spoutIn[1] / 24, U.GUTTER.spoutIn[0] / 24) + .005;
  const vertices = snapParts(out, 'gutter', 'patio_r').flatMap(r => r.v)
    .filter(p => p[2] < topZ - .02 && p[1] < 2);
  assert.ok(vertices.length > 30, 'drawn pipe below gutter isolated');
  for (const p of vertices) assert.ok(Math.abs(p[1] - drawnLine) <= U.GUTTER.spoutIn[1] / 24 + TOL,
    `drawn kick-out bends along fascia: ${p[1]} vs ${drawnLine}`);
  assertGuttersOnFascia(out, b, ['patio_r'], 'open fascia pipe');
});

await test('turned roofs transform authored posts and framing together', async () => {
  const b = makeShedPatio(), expected = await build(b), s = b.roof.sections[1];
  s.roof_frame = { origin: [31, 0], angle: 0.43 };
  b.roof.sections = [s]; b.walls = [];
  b.porches[0].polygon = b.porches[0].polygon.map(p => roofPoint(s, p));
  b.porches[0].columns.forEach(c => { c.at = roofPoint(s, c.at); });
  const out = await build(b), beams = snapParts(out, 'porch-beam', 'patio');
  const east = beams.map(r => {
    const v = r.v.map(p => [...roofPoint(s, p.slice(0, 2), true), p[2]]);
    return { ...r, v, box: [0, 1, 2].map(k => [Math.min(...v.map(p => p[k])), Math.max(...v.map(p => p[k]))]) };
  }).find(r => r.box[0][0] > 36);
  assertPostCentres(east, 0, [[37.67, 0.33], [37.67, 11], [37.67, 21.67]], 'turned eave');
  near(east.box[0][0], snapParts(expected, 'porch-beam', 'patio').find(r => r.box[0][0] > 36).box[0][0], TOL);
});

await test('separate anonymous porches never join one another across a gap', async () => {
  const b = makeGablePorch();
  const roof = b.roof.sections.pop();
  b.roof.sections.push({ ...roof, id: 'left-roof', roof: 'left-roof', rect: [2, -8, 8, 0] },
    { ...roof, id: 'right-roof', roof: 'right-roof', rect: [8.8, -8, 14, 0] });
  b.porches = [
    { level: 'L1', floor: 0, polygon: rect(2, -8, 8, 0), columns: [] },
    { level: 'L1', floor: 0, polygon: rect(8.8, -8, 14, 0), columns: [] },
  ];
  const out = await build(b), beams = snapParts(out, 'porch-beam');
  const left = beams.filter(r => r.r.pieceId === 'porch:0');
  const right = beams.filter(r => r.r.pieceId === 'porch:1');
  assert.ok(left.length && right.length);
  assert.ok(left.every(r => r.box[0][1] <= 8.25 + TOL), 'left porch stops at its own corner');
  assert.ok(right.every(r => r.box[0][0] >= 8.55 - TOL), 'right porch stops at its own corner');
});

await test('screen keys replace only their own anonymous porch and share rows across an edit', async () => {
  const b = makeGablePorch(), roof = b.roof.sections.pop();
  b.roof.sections.push({ ...roof, id: 'left-roof', roof: 'left-roof', rect: [2, -8, 8, 0] },
    { ...roof, id: 'right-roof', roof: 'right-roof', rect: [8.8, -8, 14, 0] });
  b.porches = [
    { level: 'L1', floor: 0, polygon: rect(2, -8, 8, 0), columns: [{ at: [4, -7.67], size: .67 }] },
    { level: 'L1', floor: 0, polygon: rect(8.8, -8, 14, 0), columns: [{ at: [12, -7.67], size: .67 }] },
  ];
  const out = await build(b), geometry = out.buildings.get(b.id).model.postGeometry;
  const model = geometry.get(undefined), left = b.porches[0], right = b.porches[1];
  const next = structuredClone(right); next.columns[0].at[1] = -7.5;
  const compute = geometry.screenRows, calls = [];
  geometry.screenRows = porches => { calls.push(porches); return compute(porches); };
  const key = model.screenKey(next);
  assert.equal(calls[0][0], left, 'anonymous neighbour retains its identity');
  assert.equal(calls[0][1], next, 'only the edited porch is replaced');
  calls.length = 0;
  const oldRows = geometry.screenRows(b.porches), nextRows = geometry.screenRows([left, next]);
  assert.ok(oldRows.has(left) && oldRows.has(right) && nextRows.has(left) && nextRows.has(next));
  assert.notEqual(model.screenKey(right, oldRows), key, 'post movement invalidates framing');
  assert.equal(model.screenKey(next, nextRows), key, 'shared-row key equals standalone key');
  for (let i = 0; i < 4; i++) {
    model.screenKey(right, oldRows); model.screenKey(next, nextRows);
  }
  assert.equal(calls.length, 2, 'one row calculation per old/new edit state, independent of key count');
  const fireOff = { ...right, fireplaces: [{ at: [11, -8], fire: { on: false } }] };
  const fireOn = structuredClone(fireOff); fireOn.fireplaces[0].fire.on = true;
  const fireRows = geometry.screenRows([left, fireOn]);
  assert.notEqual(model.screenKey(fireOff), model.screenKey(fireOn), 'fire-only edit retains fireplaces in the merged screen key');
  assert.equal(model.screenKey(left, oldRows), model.screenKey(left, fireRows), 'fireplace edit leaves neighbour key unchanged');
});

await test('installed roof patch refreshes screen rows for later post edits', async () => {
  const before = makeGablePorch();
  before.roof.sections[1].rect = [4, -6, 12, 0];
  const base = await build(before), model = base.buildings.get(before.id).model;
  const after = structuredClone(before);
  // A wall release can carry a resized attached roof; standalone footprint
  // edits intentionally fall back to a full rebuild.
  after.walls[0].from[1] = after.walls[0].to[1] = -2;
  after.roof.sections[1].rect = [2, -8, 14, 0];
  const scope = structurePatch(before, after, { roofs: new Set(['porch_r']) });
  assert.ok(scope && scope.fallback === null, `roof resize uses a scoped structure patch (${scope?.fallback})`);
  assert.ok(scope.porches.has('p1'), 'roof patch includes the affected porch');
  const cold = await build(after), fresh = cold.buildings.get(after.id).model.postGeometry;
  const oldRows = model.postGeometry.screenRows(after.porches);
  const expected = fresh.screenRows(after.porches);
  assert.notDeepEqual(oldRows, expected, 'roof resize changes the porch edge row set');
  assert.ok((expected.get(after.porches[0]) || []).some(row => row[1] === 'y0'),
    'expanded roof adds framing on the front edge');
  const patch = G.buildStructurePatch(plan(after), after, scope, { materials: {} }, 'low', { viewing: true });
  await patch.ready;
  installOpeningPatch(model, patch, new Set([...scope.owners].map(id => `${after.id}:${id}`)));
  assert.deepEqual(model.postGeometry.screenRows(after.porches), expected,
    'installed patch rows equal a fresh cold build');
  const posts = structuredClone(after.porches);
  posts[0].columns.forEach(c => { c.at[1] = -7.5; });
  const nextRows = model.postGeometry.screenRows(posts);
  assert.deepEqual(nextRows, fresh.screenRows(posts), 'later post edit uses the edited roof context');
  const generator = model.postGeometry.get('p1');
  assert.notEqual(generator.screenKey(after.porches[0], expected), generator.screenKey(posts[0], nextRows),
    'moving posts on the newly covered edge invalidates framing');
});

await test('scoped patches match cold builds on porch post move, sides update and porch_beam toggle', async () => {
  const before = makeShedPatio();
  for (const [label, mutate] of [
    ['move_post', b => { b.porches[0].columns[0].at = [37.5, 0.5]; b.porches[0].columns[1].at = [37.5, 11]; b.porches[0].columns[2].at = [37.5, 21.5]; }],
    ['add_post', b => { b.porches[0].columns.push({ at: [37.67, 5.5], size: 0.67 }); }],
    ['delete_post', b => { b.porches[0].columns.splice(1, 1); }],
    ['toggle_beam', b => { b.porches[0].porch_beam = false; }],
    ['update_sides', b => { b.porches[0].sides = { type: 'screened', lower: 'pickets' }; }],
  ]) {
    const after = structuredClone(before);
    mutate(after);
    const scope = structurePatch(before, after);
    assert.ok(scope && scope.fallback === null, `${label}: scoped patch has no fallback (${scope?.fallback})`);
    const cold = await build(after);
    const warm = G.buildStructurePatch(plan(after), after, scope, { materials: {} }, 'low', { viewing: true });
    await warm.ready;
    for (const part of ['porch-beam', 'gable-end-wall', 'porch-soffit']) {
      assert.deepEqual(snapParts(warm, part).map(r => r.v), snapParts(cold, part).map(r => r.v),
        `${label}: scoped ${part} matches cold`);
    }
  }
});

// Same porch dimensions, columns and fireplace defaults as the fireplace geometry gate.
function makeFireplacePorch(placement, overhang = 1, ridge = 'x') {
  const b = makeGablePorch();
  b.id = 'fireplace';
  b.levels = [{ id: 'L1', elevation: 3, ceiling: 9, outline: rect(0, 0, 20, 12) }];
  b.walls = [{ id: 'w0', level: 'L1', from: [0, 0], to: [20, 0], height: 9, thickness: .5, exterior: true }];
  b.rooms = [{ id: 'p1', kind: 'porch', level: 'L1', polygon: rect(0, -8, 16, 0), flat_ceiling: true }];
  b.porches = [{ id: 'p1', level: 'L1', floor: 3, polygon: rect(0, -8, 16, 0), flat_ceiling: true,
    columns: [[.25, -7.75], [15.75, -7.75], [.25, -.25], [15.75, -.25]].map(at => ({ at, size: .5 })),
    foundation: { type: 'enclosed' }, sides: { type: 'screened', lower: 'pickets' },
    fireplaces: [{ at: [8, -8], placement, width_ft: 6, depth_ft: 2, surround_ft: 4.5 }] }];
  b.roof.sections = [{ id: 'porch-roof', roof: 'porch-roof', level: 'L1', kind: 'gable',
    rect: [0, -8, 16, 0], plate: 12, pitch: 4, ridge, overhang }];
  return b;
}

function framingHeights(out, x, y) {
  const heights = [], ray = new THREE.Ray(new THREE.Vector3(x, 30, -y), new THREE.Vector3(0, -1, 0));
  for (const part of ['porch-beam', 'porch-soffit', 'porch-fascia-extension', 'gable-end-wall']) {
    for (const row of snapParts(out, part)) for (let i = 0; i < row.v.length; i += 3) {
      const pts = row.v.slice(i, i + 3).map(([x, y, z]) => new THREE.Vector3(x, z, -y));
      const hit = ray.intersectTriangle(...pts, false, new THREE.Vector3());
      if (hit) heights.push({ part, z: hit.y });
    }
  }
  return heights;
}

await test('enclosed skirt and butt-joined beams meet the same corner supports in plan', async () => {
  const b = makeFireplacePorch('inset'); b.porches[0].fireplaces = [];
  const po = b.porches[0], out = await build(b), beams = snapParts(out, 'porch-beam');
  const support = porchSupportGeometry(plan(b), b, po, 3, 0);
  const half = porchFoundation(po.foundation).post_in / 24;
  assert.ok(support.skirt && snapParts(out, 'foundation-skirt').length);
  for (const span of support.spans) for (const end of [span.from, span.to])
    near(Math.min(...support.postLayout.map(p => Math.hypot(end[0] - p.at[0], end[1] - p.at[1]))), half, TOL,
      'skirt ends exactly at a full-size support face');
  for (const at of [[.25, -7.75], [15.75, -7.75]]) {
    const post = support.postLayout.find(p => Math.abs(p.at[0] - at[0]) < half && Math.abs(p.at[1] - at[1]) < half);
    assert.ok(post, 'authored beam corner is carried by the skirt corner support');
    assertButtCorner(beams, at, r => r.box[1][1] < -7,
      r => r.box[1][1] > -1 && r.box[0][0] < at[0] + TOL && r.box[0][1] > at[0] - TOL,
      `enclosed corner ${at}`);
  }
  support.posts.dispose(); support.beams.dispose(); support.skirt.dispose();
});

await test('fireplace bodies and shed roofs do not share volume or coplanar faces with porch framing', async () => {
  for (const [placement, overhang, ridge] of [['inset', 1, 'y'], ['bump_out', 1, 'x'], ['bump_out', 3, 'x']]) {
    const b = makeFireplacePorch(placement, overhang, ridge), out = await build(b);
    const ceiling = snapParts(out, 'porch-beam')[0].box[2][1];
    for (const x of [5.1, 6.5, 8, 9.5, 10.9]) for (const depth of [.1, .25, .75, 1.5, 1.9]) {
      const y = -8 + (placement === 'inset' ? depth : -depth);
      // Inset body meets the flat ceiling. The covered bump-out body meets
      // the sloped roof underside; the shed stays strictly below its fascia.
      const covered = depth < overhang;
      const bodyTop = placement === 'inset' ? ceiling : 12 - depth / 3 - ROOF_THICKNESS;
      if (placement === 'inset' || covered) {
        for (const hit of framingHeights(out, x, y)) assert.ok(hit.z > bodyTop + TOL || hit.z < 2 - TOL,
          `${placement}/${overhang}: ${hit.part} at ${x},${y},${hit.z} intersects fireplace body up to ${bodyTop}`);
      }
    }
    // Boxing remains beside the fireplace, so clipping cannot erase the whole run.
    const beside = placement === 'inset' ? [-.5, -4] : [3, -8.5];
    assert.ok(framingHeights(out, ...beside).some(h => h.part === 'porch-soffit'), `${placement}/${overhang}: boxing survives beside body`);
    const shed = snapParts(out, 'porch-fireplace-roof');
    if (overhang === 1 && placement === 'bump_out') {
      assert.ok(shed.length, 'exposed bump-out retains its shed roof');
      for (const row of shed) for (const [x, y, z] of row.v) for (const h of framingHeights(out, x, y))
        assert.ok(h.z > z + .01 || h.z < z - FASCIA.depthFt - .01, 'shed slab clears framing');
    }
  }
});

await test('fireplace and post edits retain screen keys and scoped geometry parity', async () => {
  const before = makeFireplacePorch('inset');
  const base = await build(before), model = base.buildings.get(before.id).model.postGeometry.get('p1');
  for (const [label, mutate] of [
    ['fireplace-width', p => { p.fireplaces[0].width_ft = 8; }],
    ['fireplace-placement', p => { p.fireplaces[0].placement = 'bump_out'; }],
    ['fireplace-delete', p => { p.fireplaces = []; }],
    ['post-move', p => { p.columns[0].at = [.4, -7.6]; }],
  ]) {
    const after = structuredClone(before); mutate(after.porches[0]);
    assert.notEqual(model.screenKey(before.porches[0]), model.screenKey(after.porches[0]), `${label}: key invalidates`);
    const scope = structurePatch(before, after);
    assert.equal(scope.fallback, null);
    const warm = G.buildStructurePatch(plan(after), after, scope, { materials: {} }, 'low', { viewing: true });
    await warm.ready;
    const cold = await build(after);
    writeWeatherOpen(warm.root, createSkyCover(plan(after), cold.roofSurfaces));
    for (const part of ['porch-beam', 'porch-soffit', 'porch-fireplace-upper', 'porch-fireplace-outside', 'porch-fireplace-roof'])
      assert.deepEqual(snapParts(warm, part).map(r => r.v), snapParts(cold, part).map(r => r.v), `${label}: ${part} patch equals cold`);
  }
});

await test('owner export porch framing', async () => {
  if (!input.owner) { console.log('SKIP owner export absent; set TWIN_OWNER_EXPORT'); return; }
  const pool = input.owner.buildings.find(b => b.id === 'pool-house');
  assert.ok(pool, 'owner pool-house present');
  const outPool = await build(pool);
  const patioId = 'porch:a3418f2b65174080938329af3bb58b0d';
  const roofId = 'roof:79182d574f9a4fb7aa34e2b5c7acf1cd';
  const beams = snapParts(outPool, 'porch-beam', patioId);
  const fills = snapParts(outPool, 'gable-end-wall', roofId);
  assert.equal(beams.length, 3, 'owner pool patio has 3 beams');
  assert.equal(fills.length, 2, 'owner pool patio has 2 closed ends');

  const south = beams.find(r => r.box[1][1] < 2);
  const north = beams.find(r => r.box[1][0] > 20);
  const east = beams.find(r => r.box[0][0] > 36);
  near((east.box[0][0] + east.box[0][1]) / 2, 37.67, TOL, 'owner pool east beam centre');
  near((south.box[1][0] + south.box[1][1]) / 2, 0.33, TOL, 'owner pool south beam centre');
  near((north.box[1][0] + north.box[1][1]) / 2, 21.67, TOL, 'owner pool north beam centre');

  const fillS = fills.find(r => r.box[1][1] < 2);
  const fillN = fills.find(r => r.box[1][0] > 20);
  near(fillS.box[1][0], south.box[1][0], TOL, 'owner pool south fill coplanar with beam');
  near(fillN.box[1][1], north.box[1][1], TOL, 'owner pool north fill coplanar with beam');

  assertButtCorner(beams, [37.67, 0.33], r => r === south, r => r === east, 'owner pool SE corner');
  assertButtCorner(beams, [37.67, 21.67], r => r === north, r => r === east, 'owner pool NE corner');

  const patioSec = outPool.roofSurfaces.get(pool.id).sections.find(s => s.id === roofId);
  probeBoxedSoffit(outPool, pool, patioSec, 0, 1, 37.92, 39, 1, 21, false, east.box[2][1], east.box[2][0], 'owner pool eave x1');
  probeBoxedSoffit(outPool, pool, patioSec, 1, -1, 0.08, -1, 31.5, 37.5, true, east.box[2][1], east.box[2][0], 'owner pool rake y0');
  probeBoxedSoffit(outPool, pool, patioSec, 1, 1, 21.92, 23, 31.5, 37.5, true, east.box[2][1], east.box[2][0], 'owner pool rake y1');
  assert.deepEqual(seamGaps(outPool, pool).filter(g => g.roof === roofId), [], 'owner pool patio seam probe 0 gaps');
  assertGuttersOnFascia(outPool, pool, [roofId], 'owner pool patio');

  // Also check owner main-house rear porch (porch:1 under roof:2 with closed y1 end)
  const main = input.owner.buildings.find(b => b.id === 'main-house');
  assert.ok(main, 'owner main-house present');
  const outMain = await build(main);
  const rearBeams = snapParts(outMain, 'porch-beam', 'porch:1');
  const rearFills = snapParts(outMain, 'gable-end-wall', 'roof:2');
  assert.ok(rearBeams.length >= 3, 'owner main rear porch has beams on all 3 open sides');
  assert.equal(rearFills.length, 1, 'owner main rear porch has closed y1 end');
  const rearNorth = rearBeams.find(r => (r.box[1][1] - r.box[1][0]) < 1 && r.box[1][0] > 65);
  const rearEast = rearBeams.find(r => (r.box[0][1] - r.box[0][0]) < 1 && r.box[0][0] > 29);
  const rearWest = rearBeams.find(r => (r.box[0][1] - r.box[0][0]) < 1 && r.box[0][1] < 16);
  assert.ok(rearNorth && rearEast && rearWest, 'owner main rear porch N, E, W beams found');
  near((rearEast.box[0][0] + rearEast.box[0][1]) / 2, 30.75, TOL, 'owner rear porch east beam centre');
  const rearPosts = main.porches.find(p => p.id === 'porch:1').columns.map(c => c.at);
  assertPostCentres(rearWest, 0, rearPosts.filter(p => p[0] > 14.5 && p[0] < 15), 'owner rear west');
  assertPostCentres(rearNorth, 1, rearPosts.filter(p => p[1] > 66), 'owner rear north');
  assertSkewButt(rearNorth, rearWest, rearPosts.find(p => p[0] < 15 && p[1] > 66), 'owner rear NW');
  assertSkewButt(rearNorth, rearEast, rearPosts.find(p => p[0] > 30 && p[1] > 66), 'owner rear NE');
  near(rearFills[0].box[1][1], rearNorth.box[1][1], TOL, 'owner rear porch closed end flush with north beam');
  const rearSec = outMain.roofSurfaces.get(main.id).sections.find(s => s.id === 'roof:2');
  const rearBounds = R.roofBounds(rearSec);
  probeBoxedSoffit(outMain, main, rearSec, 1, 1, rearNorth.box[1][1], rearBounds[3], 16, 29, true,
    rearNorth.box[2][1], rearNorth.box[2][0], 'owner rear rake');
  for (const [beam, sign, face, fascia] of [[rearWest, -1, rearWest.box[0][0], rearBounds[0]],
    [rearEast, 1, rearEast.box[0][1], rearBounds[2]]]) {
    probeBoxedSoffit(outMain, main, rearSec, 0, sign, face, fascia, 60.5, 66, false,
      beam.box[2][1], beam.box[2][0], 'owner rear eave');
  }
  const frontId = main.porches.find(p => p.id !== 'porch:1').id;
  const frontBeams = snapParts(outMain, 'porch-beam', frontId);
  const frontLow = frontBeams.find(r => r.box[1][1] - r.box[1][0] < 1 && r.box[1][1] < 7);
  const frontHigh = frontBeams.find(r => r.box[1][1] - r.box[1][0] < 1 && r.box[1][0] > 7);
  assert.ok(frontLow && frontHigh, 'both front porch roof edges have framing');
  const frontPosts = main.porches.find(p => p.id === frontId).columns.map(c => c.at);
  assertPostCentres(frontLow, 1, frontPosts.filter(p => p[1] < 7), 'owner front low');
  assertPostCentres(frontHigh, 1, frontPosts.filter(p => p[1] > 7), 'owner front high');
  assertGuttersOnFascia(outMain, main, ['roof:2'], 'owner main rear porch');
});

finish();
"""

if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / 'tests'))
    owner = None
    if os.environ.get('TWIN_OWNER_EXPORT'):
        from test_twin_flat_ceilings_js import owner_plan
        owner = owner_plan(os.environ['TWIN_OWNER_EXPORT'])
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'owner': owner, 'roofSources': {}}, timeout=240)
    print(output)
    if code:
        raise SystemExit(code)
    # Negative controls: revert each Rule 4 mechanism in memory and verify assertions catch it.
    beams_src = (ROOT / 'static/twin/porch_beams.js').read_text(encoding='utf-8')
    gen_src = (ROOT / 'static/twin/twin_generator.js').read_text(encoding='utf-8')
    fireplace_src = (ROOT / 'static/twin/fireplace_body.js').read_text(encoding='utf-8')
    patch_src = (ROOT / 'static/twin/opening_patch.js').read_text(encoding='utf-8')
    neg_cases = [
        ('post-line', 'static/twin/porch_beams.js', beams_src,
         'const postLine = edgePostLine(', 'const postLine = null; const _unusedPostLine = edgePostLine('),
        ('corner-butt', 'static/twin/porch_beams.js', beams_src,
         'resolvePorchCorners(rows, [...levelWalls.values()].flat(), fitPosts);',
         '/* corner butt disabled */'),
        ('boxed-soffit', 'static/twin/twin_generator.js', gen_src,
         "if (!isSupported(section) && overhangDepth > 1e-4 && (section.kind === 'shed' || section.gable_ends?.[row.side] !== 'pent') && sHi - sLo > 1e-5) {",
         'if (false && overhangDepth > 1e-4 && sHi - sLo > 1e-5) {'),
        ('gutter-inset', 'static/twin/twin_generator.js', gen_src,
         'const endInset = Math.hypot(halfW, halfD) + 0.005;',
         'const endInset = 0;'),
        ('gutter-upper-approach', 'static/twin/twin_generator.js', gen_src,
         'i < shiftEnd; i++', 'i < Math.min(2, shiftEnd); i++'),
        ('fill-face', 'static/twin/twin_generator.js', gen_src,
         'const outerFace = line + sign * BEAM_WIDTH / 2,',
         'const outerFace = line + sign * BEAM_WIDTH,'),
        ('screen-identity', 'static/twin/twin_generator.js', gen_src,
         'p === po ? next : p', 'p.id === po.id ? next : p'),
        ('screen-shared-rows', 'static/twin/twin_generator.js', gen_src,
         'edgeRows || postGeometry.screenRows', 'null || postGeometry.screenRows'),
        ('screen-patch-context', 'static/twin/opening_patch.js', patch_src,
         'if (patch.postGeometry?.screenRows) model.postGeometry.screenRows = patch.postGeometry.screenRows;',
         '/* screen row context adoption disabled */'),
        ('fireplace-framing-contact', 'static/twin/fireplace_body.js', fireplace_src,
         'for (const object of framing)', 'for (const object of [])'),
        ('short-baseline-floor', 'static/twin/porch_beams.js', beams_src,
         'spread >= 4 && variance > EPS', 'variance > EPS'),
        ('slope-clamp', 'static/twin/porch_beams.js', beams_src,
         'Math.max(-.1 / span, Math.min(.1 / span, fitted))', 'fitted'),
    ]
    for label, mod_path, src, needle, repl in neg_cases:
        assert needle in src, f'Missing negative-control anchor for {label}: {needle}'
        neg_code, _ = run_node(DRIVER, {'root': ROOT.as_posix(), 'owner': None,
            'roofSources': {mod_path: src.replace(needle, repl, 1)}}, timeout=180)
        assert neg_code != 0, f'Negative control {label} MUST fail when disabled!'
        print(f'NEGATIVE CONTROL OK ({label} disabled -> failed as expected)')
    raise SystemExit(0)
