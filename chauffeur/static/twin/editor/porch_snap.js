// Pure geometry rule for dragging a porch against an outside wall.
// Mirrors the server's _snap_porch_corners / _porch_outline in
// services/twin_model_ops.py so the preview matches what the server saves.

const EPS = 1e-9;
const REACH = 1;
const MIN_SIZE = 4;

const REASON_NO_HOST = 'Draw the porch against an outside wall.';
const REASON_TOO_SMALL = 'A porch needs at least 4 by 4 feet.';
const REASON_CLAMPED_SMALL = 'Not enough room for a porch here: it needs 4 by 4 feet clear of rooms.';
const REASON_UNSETTLED = 'A porch corner lands just off another corner or wall: end it on that corner or at least 1 ft away.';
const REASON_ANGLED_ROOF = 'On an angled wall, choose None for the porch roof.';

const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const roundInch = v => Math.round(v * 12) / 12;

function clean(v) {
  if (Math.abs(v) < 1e-9) return 0;
  const twelfth = Math.round(v * 12) / 12;
  if (Math.abs(v - twelfth) < 1e-9) return Object.is(twelfth, -0) ? 0 : twelfth;
  const rounded = Math.round(v * 1e9) / 1e9;
  return Object.is(rounded, -0) ? 0 : rounded;
}

const cleanExact = v => (Object.is(v, -0) || Math.abs(v) < 1e-12 ? 0 : v);

function pointInPolygon(poly, [x, y]) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [ax, ay] = poly[j], [bx, by] = poly[i], dx = bx - ax, dy = by - ay;
    const len2 = dx * dx + dy * dy;
    const t = len2 ? Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / len2)) : 0;
    if (Math.hypot(x - ax - t * dx, y - ay - t * dy) < 1e-7) return true;
    if ((ay > y) !== (by > y) && x < ax + dx * (y - ay) / dy) inside = !inside;
  }
  return inside;
}

function clipHalfPlane(poly, inside, intersect) {
  if (!poly.length) return [];
  const out = [];
  let prev = poly[poly.length - 1];
  let prevIn = inside(prev);
  for (const curr of poly) {
    const currIn = inside(curr);
    if (currIn) {
      if (!prevIn) out.push(intersect(prev, curr));
      out.push(curr);
    } else if (prevIn) {
      out.push(intersect(prev, curr));
    }
    prev = curr;
    prevIn = currIn;
  }
  return out;
}

function clipToRect(poly, uMin, uMax, vMin, vMax) {
  let out = poly;
  out = clipHalfPlane(out, p => p[0] >= uMin, (a, b) => {
    const t = (uMin - a[0]) / (b[0] - a[0]);
    return [uMin, a[1] + t * (b[1] - a[1])];
  });
  out = clipHalfPlane(out, p => p[0] <= uMax, (a, b) => {
    const t = (uMax - a[0]) / (b[0] - a[0]);
    return [uMax, a[1] + t * (b[1] - a[1])];
  });
  out = clipHalfPlane(out, p => p[1] >= vMin, (a, b) => {
    const t = (vMin - a[1]) / (b[1] - a[1]);
    return [a[0] + t * (b[0] - a[0]), vMin];
  });
  out = clipHalfPlane(out, p => p[1] <= vMax, (a, b) => {
    const t = (vMax - a[1]) / (b[1] - a[1]);
    return [a[0] + t * (b[0] - a[0]), vMax];
  });
  return out;
}

function polygonArea(poly) {
  let sum = 0;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    sum += poly[j][0] * poly[i][1] - poly[i][0] * poly[j][1];
  }
  return Math.abs(sum) / 2;
}

function outwardNormal(wall, len, uHat, uClamped, proj, press, drag, rooms) {
  const nLeft = [-uHat[1], uHat[0]];
  const nRight = [uHat[1], -uHat[0]];
  const inset = Math.min(0.25, len / 2);
  const uTest = Math.max(inset, Math.min(len - inset, uClamped));
  const pTest = [wall.from[0] + uTest * uHat[0], wall.from[1] + uTest * uHat[1]];
  const leftIn = rooms.some(r => pointInPolygon(r.polygon, [pTest[0] + 0.25 * nLeft[0], pTest[1] + 0.25 * nLeft[1]]));
  const rightIn = rooms.some(r => pointInPolygon(r.polygon, [pTest[0] + 0.25 * nRight[0], pTest[1] + 0.25 * nRight[1]]));
  if (leftIn && !rightIn) return nRight;
  if (rightIn && !leftIn) return nLeft;
  const dDrag = (drag[0] - proj[0]) * nLeft[0] + (drag[1] - proj[1]) * nLeft[1];
  if (Math.abs(dDrag) > EPS) return dDrag >= 0 ? nLeft : nRight;
  const dPress = (press[0] - proj[0]) * nLeft[0] + (press[1] - proj[1]) * nLeft[1];
  return dPress >= 0 ? nLeft : nRight;
}

export function snapPorchCorners(walls, joints, polygon) {
  const targetsAt = points => points.map(point => {
    let target = null;
    let exactAxes = [false, false];
    let bestDist = Infinity;
    for (const j of joints) {
      const d = dist(j, point);
      if (d < REACH && d < bestDist) {
        bestDist = d;
        target = j;
        exactAxes = [true, true];
      }
    }
    if (target === null) {
      let bestProj = null;
      let bestProjDist = Infinity;
      let bestProjExact = [false, false];
      for (const wall of walls) {
        if (wall.state === 'ghost' || wall.state === 'proposal') continue;
        const a = wall.from, b = wall.to;
        const vx = b[0] - a[0], vy = b[1] - a[1];
        const len2 = vx * vx + vy * vy;
        if (len2 <= EPS) continue;
        const t = ((point[0] - a[0]) * vx + (point[1] - a[1]) * vy) / len2;
        if (t <= 0 || t >= 1) continue;
        const projected = [a[0] + t * vx, a[1] + t * vy];
        const d = dist(point, projected);
        if (d < REACH && d < bestProjDist) {
          bestProjDist = d;
          bestProj = projected;
          bestProjExact = [vx === 0, vy === 0];
        }
      }
      if (bestProj !== null) {
        target = bestProj;
        exactAxes = bestProjExact;
        let bestJoint = null;
        let bestJointDist = Infinity;
        for (const j of joints) {
          const d = dist(j, target);
          if (d < REACH && d < bestJointDist) {
            bestJointDist = d;
            bestJoint = j;
          }
        }
        if (bestJoint !== null) {
          target = bestJoint;
          exactAxes = [true, true];
        }
      }
    }
    return target ? { point: target, exact: exactAxes } : null;
  });

  let cleaned;
  for (let pass = 0; pass < 4; pass++) {
    const targets = targetsAt(polygon);
    const snapped = polygon.map(p => [p[0], p[1]]);
    const exact = polygon.map(() => [false, false]);
    for (const axis of [0, 1]) {
      const remaining = new Set(polygon.map((_, i) => i));
      for (let index = 0; index < polygon.length; index++) {
        if (!remaining.has(index)) continue;
        const shared = [...remaining].sort((a, b) => a - b)
          .filter(i => Math.abs(polygon[i][axis] - polygon[index][axis]) <= EPS);
        for (const i of shared) remaining.delete(i);
        let candidates = shared.filter(i => targets[i] !== null);
        if (candidates.length) {
          // Prefer an actual move on this axis over an on-wall zero move.
          const moving = candidates.filter(i => Math.abs(polygon[i][axis] - targets[i].point[axis]) > EPS);
          if (moving.length) candidates = moving;
          let nearest = candidates[0];
          let bestD = dist(polygon[nearest], targets[nearest].point);
          for (let k = 1; k < candidates.length; k++) {
            const idx = candidates[k];
            const d = dist(polygon[idx], targets[idx].point);
            if (d < bestD) {
              bestD = d;
              nearest = idx;
            }
          }
          for (const i of shared) {
            snapped[i][axis] = targets[nearest].point[axis];
            exact[i][axis] = targets[nearest].exact[axis];
          }
        }
      }
    }

    cleaned = snapped.map((p, i) => [
      exact[i][0] ? cleanExact(p[0]) : clean(p[0]),
      exact[i][1] ? cleanExact(p[1]) : clean(p[1]),
    ]);
    const nextTargets = targetsAt(cleaned);
    if (cleaned.every((p, i) => !nextTargets[i] || dist(p, nextTargets[i].point) <= EPS)) break;
    if (pass === 3) return null;
    polygon = cleaned;
  }

  const outline = [];
  for (const point of cleaned) {
    if (!outline.length || Math.abs(point[0] - outline[outline.length - 1][0]) > EPS
      || Math.abs(point[1] - outline[outline.length - 1][1]) > EPS) {
      outline.push(point);
    }
  }
  if (outline.length > 1
    && Math.abs(outline[0][0] - outline[outline.length - 1][0]) <= EPS
    && Math.abs(outline[0][1] - outline[outline.length - 1][1]) <= EPS) {
    outline.pop();
  }
  return outline;
}

function clampAtRooms(u0, u1, v0, v1, roomsUV) {
  const inset = 1e-8;
  function firstOverlap(curU1, curV1) {
    const uMin = Math.min(u0, curU1), uMax = Math.max(u0, curU1);
    if (uMax - uMin <= 2 * inset || curV1 - v0 <= 2 * inset) return null;
    for (const poly of roomsUV) {
      const clipped = clipToRect(poly, uMin + inset, uMax - inset, v0 + inset, curV1 - inset);
      if (clipped.length >= 3 && polygonArea(clipped) > 1e-7) return clipped;
    }
    return null;
  }

  if (!firstOverlap(u1, v1)) return { clamped: false, failed: false, u1, v1 };

  const memo = new Map();
  function solve(curU1, curV1, budget) {
    const key = `${curU1},${curV1}`;
    if (memo.has(key)) return memo.get(key);
    const result = solveUncached(curU1, curV1, budget);
    if (budget > 0) memo.set(key, result);
    return result;
  }
  function solveUncached(curU1, curV1, budget) {
    const uMin = Math.min(u0, curU1), uMax = Math.max(u0, curU1);
    if (uMax - uMin < MIN_SIZE - EPS || curV1 - v0 < MIN_SIZE - EPS) return null;
    const overlap = firstOverlap(curU1, curV1);
    if (!overlap) return { u1: curU1, v1: curV1, area: (uMax - uMin) * (curV1 - v0) };
    if (budget <= 0) return null;

    let best = null;
    // Option A: cut depth to clipped part's min v.
    const minV = Math.min(...overlap.map(p => p[1]));
    if (minV - v0 >= MIN_SIZE - EPS && minV < curV1 - EPS) {
      const candA = solve(curU1, minV, budget - 1);
      if (candA && (!best || candA.area > best.area + EPS)) best = candA;
    }

    // Option B: cut far span end (away from press u0) to clipped part's nearest u.
    const nearU = curU1 > u0
      ? Math.min(...overlap.map(p => p[0]))
      : Math.max(...overlap.map(p => p[0]));
    const validB = curU1 > u0
      ? (nearU - u0 >= MIN_SIZE - EPS && nearU < curU1 - EPS)
      : (u0 - nearU >= MIN_SIZE - EPS && nearU > curU1 + EPS);
    if (validB) {
      const candB = solve(nearU, curV1, budget - 1);
      if (candB && (!best || candB.area > best.area + EPS)) best = candB;
    }
    return best;
  }

  const solved = solve(u1, v1, roomsUV.length * 2 + 4);
  if (!solved) return { clamped: true, failed: true };
  return { clamped: true, failed: false, u1: solved.u1, v1: solved.v1 };
}

function collinearOverlap(wall, polygon) {
  const a = wall.from, b = wall.to;
  const len = dist(a, b);
  if (len <= EPS) return 0;
  const dx = (b[0] - a[0]) / len, dy = (b[1] - a[1]) / len;
  let best = 0;
  for (let i = 0; i < polygon.length; i++) {
    const c = polygon[i], e = polygon[(i + 1) % polygon.length];
    if (Math.abs(dx * (c[1] - a[1]) - dy * (c[0] - a[0])) >= 1e-6) continue;
    if (Math.abs(dx * (e[1] - a[1]) - dy * (e[0] - a[0])) >= 1e-6) continue;
    const tc = (c[0] - a[0]) * dx + (c[1] - a[1]) * dy;
    const te = (e[0] - a[0]) * dx + (e[1] - a[1]) * dy;
    const lo = Math.min(tc, te), hi = Math.max(tc, te);
    const ov = Math.max(0, Math.min(len, hi) - Math.max(0, lo));
    if (ov > best) best = ov;
  }
  return best;
}

export function porchRect(floor, press, drag, { roof = 'none' } = {}) {
  const walls = floor?.walls || [];
  const joints = (floor?.joints || []).filter(j => !j.derived).map(j => j.at ?? j);
  const rooms = (floor?.rooms || []).filter(
    r => r.state !== 'ghost' && r.state !== 'proposal' && r.polygon?.length >= 3
  );
  const outsideWalls = walls.filter(
    w => w.exterior && w.kind !== 'separator' && w.state !== 'ghost' && w.state !== 'proposal'
  );
  const solidWalls = walls.filter(w => w.state !== 'ghost' && w.state !== 'proposal');

  // 1. Host wall: nearest outside wall within 1 ft of press.
  const hostCandidates = [];
  for (const wall of outsideWalls) {
    const dx = wall.to[0] - wall.from[0], dy = wall.to[1] - wall.from[1];
    const len = Math.hypot(dx, dy);
    if (len <= EPS) continue;
    const uHat = [dx / len, dy / len];
    const uPressRaw = (press[0] - wall.from[0]) * uHat[0] + (press[1] - wall.from[1]) * uHat[1];
    const uClamped = Math.max(0, Math.min(len, uPressRaw));
    const proj = [wall.from[0] + uClamped * uHat[0], wall.from[1] + uClamped * uHat[1]];
    const d = dist(press, proj);
    if (d <= REACH + EPS) {
      const uDragRaw = (drag[0] - wall.from[0]) * uHat[0] + (drag[1] - wall.from[1]) * uHat[1];
      const uLo = Math.min(uPressRaw, uDragRaw), uHi = Math.max(uPressRaw, uDragRaw);
      const overlap = Math.max(0, Math.min(len, uHi) - Math.max(0, uLo));
      const vHat = outwardNormal(wall, len, uHat, uClamped, proj, press, drag, rooms);
      const vDrag = (drag[0] - wall.from[0]) * vHat[0] + (drag[1] - wall.from[1]) * vHat[1];
      hostCandidates.push({ wall, len, uHat, vHat, uPressRaw, uDragRaw, overlap, vDrag, d });
    }
  }
  if (!hostCandidates.length) return { reason: REASON_NO_HOST };

  hostCandidates.sort((a, b) => {
    if (Math.abs(a.d - b.d) > 1e-6) return a.d - b.d;
    if (Math.abs(a.overlap - b.overlap) > 1e-6) return b.overlap - a.overlap;
    return (b.vDrag > 0 ? 1 : 0) - (a.vDrag > 0 ? 1 : 0);
  });
  const chosen = hostCandidates[0];
  const { wall: host, uHat, vHat } = chosen;
  const origin = host.from;

  const toUV = p => [
    (p[0] - origin[0]) * uHat[0] + (p[1] - origin[1]) * uHat[1],
    (p[0] - origin[0]) * vHat[0] + (p[1] - origin[1]) * vHat[1],
  ];
  const toPlan = (u, v) => [
    clean(origin[0] + u * uHat[0] + v * vHat[0]),
    clean(origin[1] + u * uHat[1] + v * vHat[1]),
  ];

  // 2. Span and folded depth, rounded to 1/12 ft.
  const uPress = roundInch(chosen.uPressRaw);
  const uDrag = roundInch(chosen.uDragRaw);
  const depth = roundInch(Math.abs(chosen.vDrag));

  // 3. Initial corner snap before clamping so nearby house corners align.
  const initialPoly = [
    toPlan(uPress, 0),
    toPlan(uDrag, 0),
    toPlan(uDrag, depth),
    toPlan(uPress, depth),
  ];
  const invalid = (reason, preview = initialPoly) => ({ reason, preview });
  if (roof !== 'none' && Math.abs(uHat[0]) > EPS && Math.abs(uHat[1]) > EPS) {
    return invalid(REASON_ANGLED_ROOF);
  }
  const snapped1 = snapPorchCorners(solidWalls, joints, initialPoly);
  // Clamping can remove conflicting snap targets inside a neighbouring room.
  const pre = snapped1 || initialPoly;
  if (pre.length !== 4) return invalid(REASON_TOO_SMALL);

  const uv0 = toUV(pre[0]);
  const uv1 = toUV(pre[1]);
  const uv2 = toUV(pre[2]);
  const uv3 = toUV(pre[3]);
  const u0 = uv0[0];
  const u1 = uv1[0];
  const v0 = Math.min(uv0[1], uv1[1]);
  const v1 = Math.max(uv2[1], uv3[1]);

  if (Math.abs(u1 - u0) < MIN_SIZE - EPS || v1 - v0 < MIN_SIZE - EPS) {
    return invalid(REASON_TOO_SMALL, pre);
  }

  // 4. Clamp against non-ghost, non-proposal rooms.
  const roomsUV = rooms.map(r => r.polygon.map(toUV));
  const clamp = clampAtRooms(u0, u1, v0, v1, roomsUV);
  if (clamp.failed) return invalid(REASON_CLAMPED_SMALL, pre);

  // 5. Build plan rectangle and run corner snap last so it matches the server.
  const rectPoly = clamp.clamped
    ? [
      toPlan(u0, v0),
      toPlan(clamp.u1, v0),
      toPlan(clamp.u1, clamp.v1),
      toPlan(u0, clamp.v1),
    ]
    : pre;

  const finalPoly = snapPorchCorners(solidWalls, joints, rectPoly);
  if (!finalPoly) return invalid(REASON_UNSETTLED, rectPoly);
  if (finalPoly.length !== 4) {
    return invalid(clamp.clamped ? REASON_CLAMPED_SMALL : REASON_TOO_SMALL, rectPoly);
  }

  const finalSpan = dist(finalPoly[0], finalPoly[1]);
  const finalDepth = dist(finalPoly[1], finalPoly[2]);
  if (Math.min(finalSpan, finalDepth) < MIN_SIZE - EPS) {
    return invalid(clamp.clamped ? REASON_CLAMPED_SMALL : REASON_TOO_SMALL, finalPoly);
  }

  // Ensure the final snapped polygon still does not overlap any room.
  const fUV = finalPoly.map(toUV);
  const fUMin = Math.min(...fUV.map(p => p[0])), fUMax = Math.max(...fUV.map(p => p[0]));
  const fVMin = Math.min(...fUV.map(p => p[1])), fVMax = Math.max(...fUV.map(p => p[1]));
  for (const poly of roomsUV) {
    const clipped = clipToRect(poly, fUMin + 1e-7, fUMax - 1e-7, fVMin + 1e-7, fVMax - 1e-7);
    if (clipped.length >= 3 && polygonArea(clipped) > 1e-6) {
      return invalid(REASON_CLAMPED_SMALL, finalPoly);
    }
  }

  // Confirm an outside wall overlaps the final snapped polygon (prefer the initial host).
  let hostId = host.id;
  if (collinearOverlap(host, finalPoly) <= 1e-6) {
    let bestOv = 1e-6;
    hostId = null;
    for (const wall of outsideWalls) {
      const ov = collinearOverlap(wall, finalPoly);
      if (ov > bestOv) {
        bestOv = ov;
        hostId = wall.id;
      }
    }
    if (!hostId) return invalid(REASON_NO_HOST, finalPoly);
  }

  return { polygon: finalPoly, host: hostId };
}
