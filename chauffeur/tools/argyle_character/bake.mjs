/**
 * Offline deterministic mesh baker for Argyle "Drop" (v2).
 *
 * Runs in Node (never in the browser) to sculpt Drop's smooth round-orb body
 * with small lower limbs, separate liquid-glass swirl tip, and round eye domes,
 * then packs them into a compact quantized binary (`drop.mesh.bin`, <= 150 KB).
 *
 * Usage:
 *   node chauffeur/tools/argyle_character/bake.mjs
 *   node chauffeur/tools/argyle_character/bake.mjs --out path/to/drop.mesh.bin
 */
import { writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import {
  clamp,
  findSdfFrontZ,
  mix,
  sdEllipsoid,
  sdFloorFlatten,
  sdRoundCone,
  sdfGradient,
  smin,
  smoothstep,
} from './common.js';

const HERE = dirname(fileURLToPath(import.meta.url));
const DEFAULT_OUT = resolve(HERE, '../../static/argyle_character.mesh.bin');

// ---------------------------------------------------------------------------
// Drop v2 Analytical Sculpt (pre-normalization coordinates)
// ---------------------------------------------------------------------------
// Reads as today's round glass orb first (plump spherical body), with small
// tucked lower arms, neat close-set glass feet, and a separate rising swirl
// of liquid glass on top (not a pointed Luma cone or star limbs).

const ORB_CENTER = [0.0, 0.435, 0.0];
const ORB_RADII = [0.368, 0.354, 0.348];

const SHOULDER_L = [-0.308, 0.335, 0.044];
const SHOULDER_R = [0.308, 0.335, 0.044];
const ARM_TIP_L = [-0.398, 0.270, 0.110];
const ARM_TIP_R = [0.398, 0.270, 0.110];

const TIP_BASE = [0.0, 0.785, -0.004];

export function orbOnlySdf(x, y, z) {
  return sdEllipsoid(
    x, y, z,
    ORB_CENTER[0], ORB_CENTER[1], ORB_CENTER[2],
    ORB_RADII[0], ORB_RADII[1], ORB_RADII[2],
  );
}

export function dropBodySdf(x, y, z) {
  let body = orbOnlySdf(x, y, z);

  // Small, cozy lower arms tucked gently downward/forward along lower orb curve
  const armL = sdRoundCone(
    x, y, z,
    SHOULDER_L[0], SHOULDER_L[1], SHOULDER_L[2],
    ARM_TIP_L[0], ARM_TIP_L[1], ARM_TIP_L[2],
    0.058, 0.044,
  );
  const armR = sdRoundCone(
    x, y, z,
    SHOULDER_R[0], SHOULDER_R[1], SHOULDER_R[2],
    ARM_TIP_R[0], ARM_TIP_R[1], ARM_TIP_R[2],
    0.058, 0.044,
  );
  body = smin(body, armL, 0.058);
  body = smin(body, armR, 0.058);

  // Small neat glass feet tucked closely underneath the orb belly
  const footL = sdRoundCone(x, y, z, -0.104, 0.118, 0.012, -0.116, 0.054, 0.068, 0.068, 0.054);
  const footR = sdRoundCone(x, y, z, 0.104, 0.118, 0.012, 0.116, 0.054, 0.068, 0.068, 0.054);
  body = smin(body, footL, 0.056);
  body = smin(body, footR, 0.056);

  return sdFloorFlatten(body, y, 0.0, 0.018);
}

function computeArmWeightSigned(x, y, z) {
  const side = x < 0 ? -1 : 1;
  const sx = side < 0 ? SHOULDER_L[0] : SHOULDER_R[0];
  const sy = side < 0 ? SHOULDER_L[1] : SHOULDER_R[1];
  const sz = side < 0 ? SHOULDER_L[2] : SHOULDER_R[2];
  const tx = side < 0 ? ARM_TIP_L[0] : ARM_TIP_R[0];
  const ty = side < 0 ? ARM_TIP_L[1] : ARM_TIP_R[1];
  const tz = side < 0 ? ARM_TIP_L[2] : ARM_TIP_R[2];

  let dx = tx - sx, dy = ty - sy, dz = tz - sz;
  const len = Math.hypot(dx, dy, dz) || 1;
  dx /= len; dy /= len; dz /= len;

  const qx = x - sx, qy = y - sy, qz = z - sz;
  const proj = qx * dx + qy * dy + qz * dz;
  const pc = Math.max(proj, 0);
  const px = qx - dx * pc, py = qy - dy * pc, pz = qz - dz * pc;
  const perp = Math.hypot(px, py, pz);

  const orbD = orbOnlySdf(x, y, z);
  const wOrb = smoothstep(-0.022, 0.036, orbD);
  const wTube = smoothstep(0.145, 0.062, perp);
  const wFwd = smoothstep(-0.045, 0.025, proj);
  const wY = smoothstep(0.15, 0.22, y);
  return side * clamp(wOrb * wTube * wFwd * wY, 0, 1);
}

// ---------------------------------------------------------------------------
// High-quality Surface Nets SDF mesher (pure JS, no Three.js dependency)
// ---------------------------------------------------------------------------

const CUBE_EDGES = [
  [0, 1], [2, 3], [4, 5], [6, 7],
  [0, 2], [1, 3], [4, 6], [5, 7],
  [0, 4], [1, 5], [2, 6], [3, 7],
];

const CORNER_OFFSETS = [
  [0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0],
  [0, 0, 1], [1, 0, 1], [0, 1, 1], [1, 1, 1],
];

function buildSmoothSdfPart({ sdf, bounds, res, smoothPasses = 6, aoScale = 0.85 }) {
  const [minX, minY, minZ, maxX, maxY, maxZ] = bounds;
  const [nx, ny, nz] = res;
  const dx = (maxX - minX) / nx;
  const dy = (maxY - minY) / ny;
  const dz = (maxZ - minZ) / nz;
  const sx = nx + 1, sy = ny + 1, sz = nz + 1;
  const grid = new Float32Array(sx * sy * sz);

  let idx = 0;
  for (let k = 0; k < sz; k++) {
    const z = minZ + k * dz;
    for (let j = 0; j < sy; j++) {
      const y = minY + j * dy;
      for (let i = 0; i < sx; i++) {
        grid[idx++] = sdf(minX + i * dx, y, z);
      }
    }
  }

  const gIdx = (i, j, k) => i + sx * (j + sy * k);
  const cIdx = (i, j, k) => i + nx * (j + ny * k);
  const cellVert = new Int32Array(nx * ny * nz);
  cellVert.fill(-1);

  const verts = [];
  const cornerVal = new Float32Array(8);

  for (let k = 0; k < nz; k++) {
    for (let j = 0; j < ny; j++) {
      for (let i = 0; i < nx; i++) {
        let mask = 0;
        for (let c = 0; c < 8; c++) {
          const co = CORNER_OFFSETS[c];
          const v = grid[gIdx(i + co[0], j + co[1], k + co[2])];
          cornerVal[c] = v;
          if (v < 0) mask |= (1 << c);
        }
        if (mask === 0 || mask === 255) continue;

        let px = 0, py = 0, pz = 0, crossings = 0;
        for (let e = 0; e < 12; e++) {
          const a = CUBE_EDGES[e][0], b = CUBE_EDGES[e][1];
          const va = cornerVal[a], vb = cornerVal[b];
          if ((va < 0) === (vb < 0)) continue;
          const t = va / (va - vb);
          const ca = CORNER_OFFSETS[a], cb = CORNER_OFFSETS[b];
          px += ca[0] + t * (cb[0] - ca[0]);
          py += ca[1] + t * (cb[1] - ca[1]);
          pz += ca[2] + t * (cb[2] - ca[2]);
          crossings++;
        }
        if (crossings === 0) continue;
        const inv = 1 / crossings;
        const vi = verts.length / 3;
        verts.push(
          minX + (i + px * inv) * dx,
          minY + (j + py * inv) * dy,
          minZ + (k + pz * inv) * dz,
        );
        cellVert[cIdx(i, j, k)] = vi;
      }
    }
  }

  const indices = [];
  const emitQuad = (v0, v1, v2, v3, flip) => {
    if (v0 < 0 || v1 < 0 || v2 < 0 || v3 < 0) return;
    const d02 = Math.hypot(
      verts[v0 * 3] - verts[v2 * 3],
      verts[v0 * 3 + 1] - verts[v2 * 3 + 1],
      verts[v0 * 3 + 2] - verts[v2 * 3 + 2],
    );
    const d13 = Math.hypot(
      verts[v1 * 3] - verts[v3 * 3],
      verts[v1 * 3 + 1] - verts[v3 * 3 + 1],
      verts[v1 * 3 + 2] - verts[v3 * 3 + 2],
    );
    if (!flip) {
      if (d02 <= d13) indices.push(v0, v1, v2, v0, v2, v3);
      else indices.push(v0, v1, v3, v1, v2, v3);
    } else {
      if (d02 <= d13) indices.push(v0, v2, v1, v0, v3, v2);
      else indices.push(v0, v3, v1, v1, v3, v2);
    }
  };

  for (let k = 0; k < nz; k++) {
    for (let j = 0; j < ny; j++) {
      for (let i = 0; i < nx; i++) {
        const s0 = grid[gIdx(i, j, k)] < 0;
        if (j > 0 && k > 0) {
          const s1 = grid[gIdx(i + 1, j, k)] < 0;
          if (s0 !== s1) {
            emitQuad(
              cellVert[cIdx(i, j - 1, k - 1)],
              cellVert[cIdx(i, j, k - 1)],
              cellVert[cIdx(i, j, k)],
              cellVert[cIdx(i, j - 1, k)],
              s0,
            );
          }
        }
        if (i > 0 && k > 0) {
          const s1 = grid[gIdx(i, j + 1, k)] < 0;
          if (s0 !== s1) {
            emitQuad(
              cellVert[cIdx(i - 1, j, k - 1)],
              cellVert[cIdx(i - 1, j, k)],
              cellVert[cIdx(i, j, k)],
              cellVert[cIdx(i, j, k - 1)],
              s0,
            );
          }
        }
        if (i > 0 && j > 0) {
          const s1 = grid[gIdx(i, j, k + 1)] < 0;
          if (s0 !== s1) {
            emitQuad(
              cellVert[cIdx(i - 1, j - 1, k)],
              cellVert[cIdx(i, j - 1, k)],
              cellVert[cIdx(i, j, k)],
              cellVert[cIdx(i - 1, j, k)],
              s0,
            );
          }
        }
      }
    }
  }

  const vCount = verts.length / 3;
  const pos = new Float32Array(verts);

  // Deduplicated neighbor list for uniform tangential relaxation
  const adjSet = Array.from({ length: vCount }, () => new Set());
  for (let t = 0; t < indices.length; t += 3) {
    const a = indices[t], b = indices[t + 1], c = indices[t + 2];
    adjSet[a].add(b); adjSet[a].add(c);
    adjSet[b].add(a); adjSet[b].add(c);
    adjSet[c].add(a); adjSet[c].add(b);
  }
  const adj = adjSet.map((s) => Array.from(s));

  const tmp = new Float32Array(pos.length);
  for (let pass = 0; pass < smoothPasses; pass++) {
    for (let v = 0; v < vCount; v++) {
      const nb = adj[v];
      const nLen = nb.length;
      if (nLen === 0) {
        tmp[v * 3] = pos[v * 3];
        tmp[v * 3 + 1] = pos[v * 3 + 1];
        tmp[v * 3 + 2] = pos[v * 3 + 2];
        continue;
      }
      let ax = 0, ay = 0, az = 0;
      for (let m = 0; m < nLen; m++) {
        const u = nb[m] * 3;
        ax += pos[u]; ay += pos[u + 1]; az += pos[u + 2];
      }
      const inv = 1 / nLen;
      const vx = pos[v * 3], vy = pos[v * 3 + 1], vz = pos[v * 3 + 2];
      let lx = ax * inv - vx, ly = ay * inv - vy, lz = az * inv - vz;
      const [gx, gy, gz] = sdfGradient(sdf, vx, vy, vz);
      const dn = lx * gx + ly * gy + lz * gz;
      lx -= dn * gx; ly -= dn * gy; lz -= dn * gz;
      let nxP = vx + lx * 0.58;
      let nyP = vy + ly * 0.58;
      let nzP = vz + lz * 0.58;
      for (let st = 0; st < 3; st++) {
        const d = sdf(nxP, nyP, nzP);
        const [pxg, pyg, pzg, mag] = sdfGradient(sdf, nxP, nyP, nzP);
        const step = clamp(d / Math.max(mag, 0.35), -dx * 0.65, dx * 0.65);
        nxP -= pxg * step;
        nyP -= pyg * step;
        nzP -= pzg * step;
      }
      tmp[v * 3] = nxP;
      tmp[v * 3 + 1] = nyP;
      tmp[v * 3 + 2] = nzP;
    }
    pos.set(tmp);
  }

  const norm = new Float32Array(vCount * 3);
  const extra = new Uint8Array(vCount * 3); // [ao, thickness, param]

  const aoDists = [0.022, 0.055, 0.11, 0.20, 0.33];
  const aoWeights = [0.28, 0.26, 0.22, 0.14, 0.10];
  const thDists = [0.04, 0.09, 0.16, 0.26, 0.40];

  for (let v = 0; v < vCount; v++) {
    const x = pos[v * 3], y = pos[v * 3 + 1], z = pos[v * 3 + 2];
    const [gx, gy, gz] = sdfGradient(sdf, x, y, z);
    norm[v * 3] = gx;
    norm[v * 3 + 1] = gy;
    norm[v * 3 + 2] = gz;

    let occ = 0;
    for (let k = 0; k < aoDists.length; k++) {
      const dist = aoDists[k];
      const sd = sdf(x + gx * dist, y + gy * dist, z + gz * dist);
      occ += aoWeights[k] * clamp((dist - sd) / dist, 0, 1);
    }
    const ao = clamp(1.0 - occ * 1.10 * aoScale, 0.24, 1.0);

    let thSum = 0;
    for (let k = 0; k < thDists.length; k++) {
      const dist = thDists[k];
      const sd = sdf(x - gx * dist, y - gy * dist, z - gz * dist);
      thSum += clamp(-sd / dist, 0, 1);
    }
    const thickness = clamp(thSum / thDists.length, 0, 1);

    const wSigned = computeArmWeightSigned(x, y, z); // -1..+1
    extra[v * 3] = Math.round(ao * 255);
    extra[v * 3 + 1] = Math.round(thickness * 255);
    extra[v * 3 + 2] = clamp(Math.round(128 + wSigned * 127), 0, 255);
  }

  // Enforce outward triangle winding
  for (let t = 0; t < indices.length; t += 3) {
    const ia = indices[t], ib = indices[t + 1], ic = indices[t + 2];
    const ax = pos[ia * 3], ay = pos[ia * 3 + 1], az = pos[ia * 3 + 2];
    const ux = pos[ib * 3] - ax, uy = pos[ib * 3 + 1] - ay, uz = pos[ib * 3 + 2] - az;
    const vx = pos[ic * 3] - ax, vy = pos[ic * 3 + 1] - ay, vz = pos[ic * 3 + 2] - az;
    const fnx = uy * vz - uz * vy;
    const fny = uz * vx - ux * vz;
    const fnz = ux * vy - uy * vx;
    const anx = norm[ia * 3] + norm[ib * 3] + norm[ic * 3];
    const any = norm[ia * 3 + 1] + norm[ib * 3 + 1] + norm[ic * 3 + 1];
    const anz = norm[ia * 3 + 2] + norm[ib * 3 + 2] + norm[ic * 3 + 2];
    if (fnx * anx + fny * any + fnz * anz < 0) {
      indices[t + 1] = ic;
      indices[t + 2] = ib;
    }
  }

  return { matId: 0, hasUv: false, pos, norm, extra, uv: null, indices };
}

// ---------------------------------------------------------------------------
// Parametric Liquid-Glass Swirl Tip (separate mesh part — removable for hats)
// ---------------------------------------------------------------------------
// Wide molten-glass meniscus flowing seamlessly out of the orb crown in one
// continuous curve and tapering into a small liquid curl. Every base vertex
// drapes cleanly onto/just inside the orb ellipsoid with matched normal, AO,
// and thickness (zero crease, zero stray hairline, spotless crown if tip=false).

function orbTopYAt(x, z) {
  const dx = (x - ORB_CENTER[0]) / ORB_RADII[0];
  const dz = (z - ORB_CENTER[2]) / ORB_RADII[2];
  const r2 = Math.min(dx * dx + dz * dz, 0.96);
  return ORB_CENTER[1] + ORB_RADII[1] * Math.sqrt(1 - r2);
}

function evalTipCurve(t) {
  // Launches vertically from orb crown so the liquid meniscus base is symmetric,
  // then sweeps smoothly into a compact, sleek blown-glass droplet curl that
  // keeps the round orb silhouette dominant.
  const p0 = [0.0, 0.785, -0.004];
  const p1 = [0.0, 0.858, -0.006];
  const p2 = [0.082, 0.916, 0.004];
  const p3 = [0.118, 0.868, 0.015];
  const u = 1 - t;
  const u2 = u * u, u3 = u2 * u;
  const t2 = t * t, t3 = t2 * t;
  const x = u3 * p0[0] + 3 * u2 * t * p1[0] + 3 * u * t2 * p2[0] + t3 * p3[0];
  const y = u3 * p0[1] + 3 * u2 * t * p1[1] + 3 * u * t2 * p2[1] + t3 * p3[1];
  const z = u3 * p0[2] + 3 * u2 * t * p1[2] + 3 * u * t2 * p2[2] + t3 * p3[2];
  return [x, y, z];
}

function evalTipRadius(t) {
  // Smooth continuous liquid-glass fillet (r≈0.142 at crown: wider than a stem,
  // sleeker than a cone so the orb stays unmistakably round) -> delicate curl.
  const meniscus = 0.098 * Math.pow(Math.max(1 - t, 0), 3.6);
  const taper = mix(0.044, 0.020, smoothstep(0.06, 0.86, t));
  const bead = 0.006 * Math.sin(clamp((t - 0.68) / 0.32, 0, 1) * Math.PI);
  return meniscus + taper + bead;
}

function buildLiquidSwirlTipPart() {
  const segT = 24;
  const capRings = 4;
  const totalRings = segT + capRings;
  const segR = 16;
  const cols = segR + 1;

  const centers = [];
  const tangents = [];
  const radii = [];
  const tVals = [];

  for (let j = 0; j <= segT; j++) {
    const t = j / segT;
    tVals.push(t);
    centers.push(evalTipCurve(t));
    radii.push(evalTipRadius(t));
    const t0 = Math.max(0, t - 0.005);
    const t1 = Math.min(1, t + 0.005);
    const a = evalTipCurve(t0);
    const b = evalTipCurve(t1);
    let tx = b[0] - a[0], ty = b[1] - a[1], tz = b[2] - a[2];
    const tl = Math.hypot(tx, ty, tz) || 1;
    tangents.push([tx / tl, ty / tl, tz / tl]);
  }

  // Hemispherical end-cap rings closing cleanly onto the droplet curl tip
  const endC = centers[segT];
  const endT = tangents[segT];
  const endR = radii[segT];
  for (let c = 1; c <= capRings; c++) {
    const phi = (c / capRings) * (Math.PI * 0.5);
    const rr = endR * Math.cos(phi);
    const fwd = endR * Math.sin(phi);
    tVals.push(1.0);
    centers.push([endC[0] + endT[0] * fwd, endC[1] + endT[1] * fwd, endC[2] + endT[2] * fwd]);
    radii.push(Math.max(rr, 0.0008));
    tangents.push(endT);
  }

  // Parallel transport normal/binormal frames
  const framesN = [];
  const framesB = [];
  {
    const t0 = tangents[0];
    let nx = 0, ny = 0, nz = 1;
    const dot = nx * t0[0] + ny * t0[1] + nz * t0[2];
    nx -= dot * t0[0]; ny -= dot * t0[1]; nz -= dot * t0[2];
    const nl = Math.hypot(nx, ny, nz) || 1;
    nx /= nl; ny /= nl; nz /= nl;
    const bx = t0[1] * nz - t0[2] * ny;
    const by = t0[2] * nx - t0[0] * nz;
    const bz = t0[0] * ny - t0[1] * nx;
    framesN.push([nx, ny, nz]);
    framesB.push([bx, by, bz]);
  }
  for (let j = 1; j <= totalRings; j++) {
    const prevN = framesN[j - 1];
    const T = tangents[j];
    const d = prevN[0] * T[0] + prevN[1] * T[1] + prevN[2] * T[2];
    let nx = prevN[0] - d * T[0];
    let ny = prevN[1] - d * T[1];
    let nz = prevN[2] - d * T[2];
    const nl = Math.hypot(nx, ny, nz) || 1;
    nx /= nl; ny /= nl; nz /= nl;
    const bx = T[1] * nz - T[2] * ny;
    const by = T[2] * nx - T[0] * nz;
    const bz = T[0] * ny - T[1] * nx;
    framesN.push([nx, ny, nz]);
    framesB.push([bx, by, bz]);
  }

  const vCount = (totalRings + 1) * cols;
  const pos = new Float32Array(vCount * 3);
  const norm = new Float32Array(vCount * 3);
  const extra = new Uint8Array(vCount * 3);

  const crownTopY = orbTopYAt(0.0, -0.004);
  const thDists = [0.04, 0.09, 0.16, 0.26, 0.40];

  // Pass 1: compute draped liquid-meniscus positions
  for (let j = 0; j <= totalRings; j++) {
    const C = centers[j];
    const N = framesN[j];
    const B = framesB[j];
    const r = radii[j];
    const tVal = tVals[j];
    const drapeW = Math.pow(Math.max(1 - tVal, 0), 2.3);

    for (let i = 0; i <= segR; i++) {
      const ang = (i / segR) * Math.PI * 2;
      const ca = Math.cos(ang), sa = Math.sin(ang);
      const rx = N[0] * ca + B[0] * sa;
      const ry = N[1] * ca + B[1] * sa;
      const rz = N[2] * ca + B[2] * sa;

      const px = C[0] + rx * r;
      let py = C[1] + ry * r;
      const pz = C[2] + rz * r;

      const yOrb = orbTopYAt(px, pz);
      // Drape the wide base smoothly down along the curved orb dome
      py -= Math.max(crownTopY - yOrb, 0) * drapeW;
      if (j === 0) {
        // Strictly seat the bottom ring slightly inside the orb skin (zero overhang / hairline)
        py = yOrb - 0.0028;
      } else if (j === 1) {
        py = Math.max(py, yOrb + 0.0005);
      }

      const vi = j * cols + i;
      pos[vi * 3] = px;
      pos[vi * 3 + 1] = py;
      pos[vi * 3 + 2] = pz;
    }
  }

  // Pass 2: exact grid normals blended seamlessly into the orb SDF normal at the meniscus base
  for (let j = 0; j <= totalRings; j++) {
    const tVal = tVals[j];
    const isCap = j > segT;
    const capPhi = isCap ? ((j - segT) / capRings) * (Math.PI * 0.5) : 0;
    const T = tangents[j];
    const N = framesN[j];
    const B = framesB[j];
    const jPrev = Math.max(0, j - 1);
    const jNext = Math.min(totalRings, j + 1);

    for (let i = 0; i <= segR; i++) {
      const vi = j * cols + i;
      const px = pos[vi * 3], py = pos[vi * 3 + 1], pz = pos[vi * 3 + 2];

      let nx, ny, nz;
      if (isCap) {
        const ang = (i / segR) * Math.PI * 2;
        const ca = Math.cos(ang), sa = Math.sin(ang);
        const rx = N[0] * ca + B[0] * sa;
        const ry = N[1] * ca + B[1] * sa;
        const rz = N[2] * ca + B[2] * sa;
        const cr = Math.cos(capPhi), ct = Math.sin(capPhi);
        nx = rx * cr + T[0] * ct;
        ny = ry * cr + T[1] * ct;
        nz = rz * cr + T[2] * ct;
      } else {
        const iPrev = (i - 1 + segR) % segR;
        const iNext = (i + 1) % segR;
        const vL = j * cols + iPrev;
        const vR = j * cols + iNext;
        const vD = jPrev * cols + i;
        const vU = jNext * cols + i;

        const dux = pos[vR * 3] - pos[vL * 3];
        const duy = pos[vR * 3 + 1] - pos[vL * 3 + 1];
        const duz = pos[vR * 3 + 2] - pos[vL * 3 + 2];
        const dvx = pos[vU * 3] - pos[vD * 3];
        const dvy = pos[vU * 3 + 1] - pos[vD * 3 + 1];
        const dvz = pos[vU * 3 + 2] - pos[vD * 3 + 2];

        // Outward normal from dU x dV (verify direction against radial vector)
        nx = duy * dvz - duz * dvy;
        ny = duz * dvx - dux * dvz;
        nz = dux * dvy - duy * dvx;
        const radX = px - centers[j][0], radY = py - centers[j][1], radZ = pz - centers[j][2];
        if (nx * radX + ny * radY + nz * radZ < 0) {
          nx = -nx; ny = -ny; nz = -nz;
        }
        const nl0 = Math.hypot(nx, ny, nz) || 1;
        nx /= nl0; ny /= nl0; nz /= nl0;
      }

      // Seamless G1 normal blend onto exact orb dome normal across the lower meniscus
      if (tVal < 0.28) {
        const u = 1 - tVal / 0.28;
        const blend = u * u * (3 - 2 * u);
        const [ox, oy, oz] = sdfGradient(orbOnlySdf, px, py, pz);
        nx = mix(nx, ox, blend);
        ny = mix(ny, oy, blend);
        nz = mix(nz, oz, blend);
      }
      const nl = Math.hypot(nx, ny, nz) || 1;
      nx /= nl; ny /= nl; nz /= nl;

      norm[vi * 3] = nx;
      norm[vi * 3 + 1] = ny;
      norm[vi * 3 + 2] = nz;

      // Match orb body AO & thickness seamlessly at the base (zero dark join ring!)
      let orbTh = 0;
      for (let k = 0; k < thDists.length; k++) {
        const dist = thDists[k];
        const sd = orbOnlySdf(px - nx * dist, py - ny * dist, pz - nz * dist);
        orbTh += clamp(-sd / dist, 0, 1);
      }
      orbTh /= thDists.length;
      const tipTh = clamp(radii[j] / 0.085, 0.24, 0.78);
      const baseMatch = Math.pow(Math.max(1 - tVal / 0.34, 0), 1.6);
      const thickness = mix(tipTh, orbTh, baseMatch);

      // Keep AO clean (1.0) at the orb join so no crease shadow forms
      const ao = 1.0;
      extra[vi * 3] = Math.round(ao * 255);
      extra[vi * 3 + 1] = Math.round(clamp(thickness, 0, 1) * 255);
      extra[vi * 3 + 2] = Math.round(tVal * 255);
    }
  }

  const indices = [];
  for (let j = 0; j < totalRings; j++) {
    for (let i = 0; i < segR; i++) {
      const a = j * cols + i;
      const b = a + 1;
      const c = (j + 1) * cols + i;
      const d = c + 1;
      indices.push(a, b, c, b, d, c);
    }
  }

  // Verify outward winding
  for (let t = 0; t < indices.length; t += 3) {
    const ia = indices[t], ib = indices[t + 1], ic = indices[t + 2];
    const ax = pos[ia * 3], ay = pos[ia * 3 + 1], az = pos[ia * 3 + 2];
    const ux = pos[ib * 3] - ax, uy = pos[ib * 3 + 1] - ay, uz = pos[ib * 3 + 2] - az;
    const vx = pos[ic * 3] - ax, vy = pos[ic * 3 + 1] - ay, vz = pos[ic * 3 + 2] - az;
    const fnx = uy * vz - uz * vy;
    const fny = uz * vx - ux * vz;
    const fnz = ux * vy - uy * vx;
    const anx = norm[ia * 3] + norm[ib * 3] + norm[ic * 3];
    const any = norm[ia * 3 + 1] + norm[ib * 3 + 1] + norm[ic * 3 + 1];
    const anz = norm[ia * 3 + 2] + norm[ib * 3 + 2] + norm[ic * 3 + 2];
    if (fnx * anx + fny * any + fnz * anz < 0) {
      indices[t + 1] = ic;
      indices[t + 2] = ib;
    }
  }

  return { matId: 2, hasUv: false, pos, norm, extra, uv: null, indices };
}

// ---------------------------------------------------------------------------
// Round Awake Glossy Eye Domes (smooth shader-drawn outline strictly inside mesh)
// ---------------------------------------------------------------------------

function rotateYXZ(x, y, z, rx, ry, rz) {
  // Apply Z, then X, then Y (matches THREE.Euler(rx, ry, rz, 'YXZ'))
  const cz = Math.cos(rz), sz = Math.sin(rz);
  let x1 = x * cz - y * sz;
  let y1 = x * sz + y * cz;
  let z1 = z;
  const cx = Math.cos(rx), sx = Math.sin(rx);
  let x2 = x1;
  let y2 = y1 * cx - z1 * sx;
  let z2 = y1 * sx + z1 * cx;
  const cy = Math.cos(ry), sy = Math.sin(ry);
  return [
    x2 * cy + z2 * sy,
    y2,
    -x2 * sy + z2 * cy,
  ];
}

function buildRoundEyesPart(eyeL, eyeR) {
  // Shader draws the smooth analytical eye outline strictly inside r = 0.88,
  // while the mesh wraps smoothly past r = 1.18 into the orb body (zero polygon corners!).
  const segU = 28;
  const segV = 12;
  const cols = segU + 1;
  const rows = segV + 1;
  const perEyeV = cols * rows;
  const vCount = perEyeV * 2;
  const pos = new Float32Array(vCount * 3);
  const norm = new Float32Array(vCount * 3);
  const uv = new Float32Array(vCount * 2);
  const extra = new Uint8Array(vCount * 3);
  const indices = [];

  const specs = [
    { center: eyeL, side: -1, rotY: -0.25, rotX: -0.04 },
    { center: eyeR, side: 1, rotY: 0.25, rotX: -0.04 },
  ];

  // Physical pad slightly larger than visible eye (shader edge at r = 0.88 -> ~0.086 visual radius)
  const rx = 0.095, ry = 0.097, rz = 0.056;
  const maxTheta = Math.PI * 0.56;
  const uvThetaRef = Math.PI * 0.45; // r = 1.0 at theta = 0.45*PI, r = 1.24 at mesh rim

  for (let e = 0; e < 2; e++) {
    const sp = specs[e];
    const vOff = e * perEyeV;
    let vi = vOff;

    for (let j = 0; j <= segV; j++) {
      const theta = (j / segV) * maxTheta;
      const st = Math.sin(theta);
      const ct = Math.cos(theta);
      const rUv = theta / uvThetaRef;
      for (let i = 0; i <= segU; i++) {
        const phi = (i / segU) * Math.PI * 2;
        const cp = Math.cos(phi);
        const sphi = Math.sin(phi);

        const lx = st * cp * rx;
        const ly = st * sphi * ry;
        const lz = ct * rz;

        let nx = lx / (rx * rx), ny = ly / (ry * ry), nz = lz / (rz * rz);
        const nl = Math.hypot(nx, ny, nz) || 1;
        nx /= nl; ny /= nl; nz /= nl;

        const [px, py, pz] = rotateYXZ(lx, ly, lz, sp.rotX, sp.rotY, 0);
        const [rnx, rny, rnz] = rotateYXZ(nx, ny, nz, sp.rotX, sp.rotY, 0);

        pos[vi * 3] = px + sp.center[0];
        pos[vi * 3 + 1] = py + sp.center[1];
        pos[vi * 3 + 2] = pz + sp.center[2];
        norm[vi * 3] = rnx;
        norm[vi * 3 + 1] = rny;
        norm[vi * 3 + 2] = rnz;
        // Monotonic polar UV so shader outline at r=0.88 is strictly interior to the dome
        uv[vi * 2] = rUv * cp;
        uv[vi * 2 + 1] = rUv * sphi;

        extra[vi * 3] = 255;
        extra[vi * 3 + 1] = 185;
        extra[vi * 3 + 2] = sp.side < 0 ? 0 : 255;
        vi++;
      }
    }

    for (let j = 0; j < segV; j++) {
      for (let i = 0; i < segU; i++) {
        const a = vOff + j * cols + i;
        const b = a + 1;
        const c = vOff + (j + 1) * cols + i;
        const d = c + 1;
        indices.push(a, c, b, b, c, d);
      }
    }
  }

  return { matId: 1, hasUv: true, pos, norm, extra, uv, indices };
}

// ---------------------------------------------------------------------------
// Quantization + Octahedral Normal + ZigZag VarInt Packing
// ---------------------------------------------------------------------------

export function encodeOctNormal(nx, ny, nz) {
  const l1 = Math.abs(nx) + Math.abs(ny) + Math.abs(nz) || 1;
  let ox = nx / l1;
  let oy = ny / l1;
  if (nz < 0) {
    const tmpX = (1 - Math.abs(oy)) * (ox >= 0 ? 1 : -1);
    const tmpY = (1 - Math.abs(ox)) * (oy >= 0 ? 1 : -1);
    ox = tmpX;
    oy = tmpY;
  }
  return [
    clamp(Math.round(ox * 32767), -32767, 32767),
    clamp(Math.round(oy * 32767), -32767, 32767),
  ];
}

export function encodeIndicesDeltaVarint(indices) {
  const out = [];
  let prev = 0;
  for (let i = 0; i < indices.length; i++) {
    const d = indices[i] - prev;
    prev = indices[i];
    let zz = d >= 0 ? d * 2 : (-d) * 2 - 1;
    while (zz >= 0x80) {
      out.push((zz & 0x7f) | 0x80);
      zz >>>= 7;
    }
    out.push(zz);
  }
  return new Uint8Array(out);
}

// ---------------------------------------------------------------------------
// Exported Body Distance Field (normalized Drop space; zero change to baked mesh)
// ---------------------------------------------------------------------------

let _cachedBodyField = null;

function computeDropPartsAndNorm() {
  const body = buildSmoothSdfPart({
    sdf: dropBodySdf,
    bounds: [-0.47, -0.02, -0.39, 0.47, 0.82, 0.39],
    res: [42, 40, 36],
    smoothPasses: 6,
    aoScale: 0.82,
  });

  const tip = buildLiquidSwirlTipPart();

  const ex = 0.130, ey = 0.472;
  const ezL = findSdfFrontZ(dropBodySdf, -ex, ey) - 0.028;
  const ezR = findSdfFrontZ(dropBodySdf, ex, ey) - 0.028;
  const eyes = buildRoundEyesPart([-ex, ey, ezL], [ex, ey, ezR]);

  const parts = [body, tip, eyes];

  // Normalize all 3 parts together: lowest point y = 0, total height = 1.0, centered in X & Z
  let minY = Infinity, maxY = -Infinity;
  let minX = Infinity, maxX = -Infinity;
  let minZ = Infinity, maxZ = -Infinity;
  for (const p of parts) {
    const a = p.pos;
    for (let i = 0; i < a.length; i += 3) {
      const x = a[i], y = a[i + 1], z = a[i + 2];
      if (x < minX) minX = x;
      if (x > maxX) maxX = x;
      if (y < minY) minY = y;
      if (y > maxY) maxY = y;
      if (z < minZ) minZ = z;
      if (z > maxZ) maxZ = z;
    }
  }
  const scale = 1.0 / Math.max(maxY - minY, 1e-4);
  const cx = (minX + maxX) * 0.5;
  const cz = (minZ + maxZ) * 0.5;

  const xf = (pt) => [
    (pt[0] - cx) * scale,
    (pt[1] - minY) * scale,
    (pt[2] - cz) * scale,
  ];

  for (const p of parts) {
    const a = p.pos;
    for (let i = 0; i < a.length; i += 3) {
      a[i] = (a[i] - cx) * scale;
      a[i + 1] = (a[i + 1] - minY) * scale;
      a[i + 2] = (a[i + 2] - cz) * scale;
    }
  }

  return { body, tip, eyes, parts, ex, ey, ezL, ezR, minY, cx, cz, scale, xf };
}

export function getDropBodyField() {
  if (_cachedBodyField) return _cachedBodyField;
  const { body, eyes, ex, ey, ezL, ezR, minY, cx, cz, scale, xf } = computeDropPartsAndNorm();
  const invScale = 1.0 / scale;

  const toPre = (nx, ny, nz) => [nx * invScale + cx, ny * invScale + minY, nz * invScale + cz];
  const bodySdf = (nx, ny, nz) => dropBodySdf(nx * invScale + cx, ny * invScale + minY, nz * invScale + cz) * scale;
  const orbSdf = (nx, ny, nz) => orbOnlySdf(nx * invScale + cx, ny * invScale + minY, nz * invScale + cz) * scale;

  const eyeSpec = [
    { c: [-ex, ey, ezL], rotY: -0.25, rotX: -0.04 },
    { c: [ex, ey, ezR], rotY: 0.25, rotX: -0.04 },
  ];
  const eyeRx = 0.095, eyeRy = 0.097, eyeRz = 0.056;
  const eyeSdf = (nx, ny, nz) => {
    const px = nx * invScale + cx;
    const py = ny * invScale + minY;
    const pz = nz * invScale + cz;
    let best = 1e9;
    for (let e = 0; e < 2; e++) {
      const sp = eyeSpec[e];
      const dx = px - sp.c[0], dy = py - sp.c[1], dz = pz - sp.c[2];
      // Inverse YXZ rotation: undo Y, then undo X
      const cy = Math.cos(-sp.rotY), sy = Math.sin(-sp.rotY);
      const x1 = dx * cy + dz * sy;
      const z1 = -dx * sy + dz * cy;
      const cxe = Math.cos(-sp.rotX), sxe = Math.sin(-sp.rotX);
      const y2 = dy * cxe - z1 * sxe;
      const z2 = dy * sxe + z1 * cxe;
      const d = sdEllipsoid(x1, y2, z2, 0, 0, 0, eyeRx, eyeRy, eyeRz);
      if (d < best) best = d;
    }
    return best * scale;
  };
  const bodyAndEyesSdf = (nx, ny, nz) => Math.min(bodySdf(nx, ny, nz), eyeSdf(nx, ny, nz));

  const bridgeZ = findSdfFrontZ(dropBodySdf, 0, ey);
  const mouthY = 0.372;
  const mouthZ = findSdfFrontZ(dropBodySdf, 0, mouthY);
  const orbTopY = ORB_CENTER[1] + ORB_RADII[1];

  const meta = {
    orbCenter: xf(ORB_CENTER),
    orbRadii: [ORB_RADII[0] * scale, ORB_RADII[1] * scale, ORB_RADII[2] * scale],
    shoulderL: xf(SHOULDER_L),
    shoulderR: xf(SHOULDER_R),
    armTipL: xf(ARM_TIP_L),
    armTipR: xf(ARM_TIP_R),
    tipBase: xf(TIP_BASE),
    mouthCenter: xf([0.0, mouthY, mouthZ]),
    eyeL: xf([-ex, ey, ezL]),
    eyeR: xf([ex, ey, ezR]),
    anchorHat: xf([0.0, orbTopY - 0.008, -0.004]),
    anchorGlasses: xf([0.0, ey, bridgeZ + 0.012]),
    anchorScarf: xf([0.0, 0.215, 0.014]),
  };

  _cachedBodyField = {
    scale, cx, minY, cz, toNorm: xf, toPre,
    bodySdf, orbSdf, eyeSdf, bodyAndEyesSdf,
    meta,
    bodyVertices: body.pos,
    eyeVertices: eyes.pos,
  };
  return _cachedBodyField;
}

// ---------------------------------------------------------------------------
// Main Deterministic Baker
// ---------------------------------------------------------------------------

export function bakeDropBinary() {
  const { parts, ey, scale, xf } = computeDropPartsAndNorm();

  // Compute exact anchors & shader landmarks in normalized character space
  const bridgeZ = findSdfFrontZ(dropBodySdf, 0, ey);
  const mouthY = 0.372;
  const mouthZ = findSdfFrontZ(dropBodySdf, 0, mouthY);
  const orbTopY = ORB_CENTER[1] + ORB_RADII[1];

  const meta = new Float32Array([
    ...xf(ORB_CENTER),                             // 0..2: orbCenter
    ORB_RADII[0] * scale, ORB_RADII[1] * scale, ORB_RADII[2] * scale, // 3..5: orbRadii
    ...xf(SHOULDER_L),                             // 6..8: shoulderL
    ...xf(SHOULDER_R),                             // 9..11: shoulderR
    ...xf(TIP_BASE),                               // 12..14: tipBase
    ...xf([0.0, mouthY, mouthZ]),                  // 15..17: mouthCenter
    ...xf([0.0, orbTopY - 0.008, -0.004]),         // 18..20: anchorHat
    ...xf([0.0, ey, bridgeZ + 0.012]),             // 21..23: anchorGlasses
    ...xf([0.0, 0.215, 0.014]),                    // 24..26: anchorScarf
  ]);

  // Pack binary chunks
  const chunks = [];
  const pushBytes = (u8) => chunks.push(u8);

  // Header: 'DRP2' (4) + version (2) + partCount (2) + metaCount (2) + pad (2) = 12 bytes
  const hdr = new ArrayBuffer(12);
  const hdrV = new DataView(hdr);
  hdrV.setUint8(0, 0x44); // 'D'
  hdrV.setUint8(1, 0x52); // 'R'
  hdrV.setUint8(2, 0x50); // 'P'
  hdrV.setUint8(3, 0x32); // '2'
  hdrV.setUint16(4, 1, true);
  hdrV.setUint16(6, parts.length, true);
  hdrV.setUint16(8, meta.length, true);
  hdrV.setUint16(10, 0, true);
  pushBytes(new Uint8Array(hdr));

  // Metadata float32 array (little-endian)
  const metaBuf = new ArrayBuffer(meta.length * 4);
  const metaView = new DataView(metaBuf);
  for (let i = 0; i < meta.length; i++) metaView.setFloat32(i * 4, meta[i], true);
  pushBytes(new Uint8Array(metaBuf));

  const stats = { parts: [], totalTriangles: 0, totalVertices: 0 };

  for (const p of parts) {
    const vCount = p.pos.length / 3;
    const iCount = p.indices.length;
    stats.totalVertices += vCount;
    stats.totalTriangles += iCount / 3;

    // Part bounding box for tight 16-bit quantization
    let pMinX = Infinity, pMinY = Infinity, pMinZ = Infinity;
    let pMaxX = -Infinity, pMaxY = -Infinity, pMaxZ = -Infinity;
    for (let i = 0; i < p.pos.length; i += 3) {
      const x = p.pos[i], y = p.pos[i + 1], z = p.pos[i + 2];
      if (x < pMinX) pMinX = x; if (x > pMaxX) pMaxX = x;
      if (y < pMinY) pMinY = y; if (y > pMaxY) pMaxY = y;
      if (z < pMinZ) pMinZ = z; if (z > pMaxZ) pMaxZ = z;
    }
    const pScX = Math.max(pMaxX - pMinX, 1e-5);
    const pScY = Math.max(pMaxY - pMinY, 1e-5);
    const pScZ = Math.max(pMaxZ - pMinZ, 1e-5);

    const idxBytes = encodeIndicesDeltaVarint(p.indices);

    // Part header: flags(1), matId(1), pad(2), vCount(4), iCount(4), idxByteLen(4), bounds(24) = 40 bytes
    const ph = new ArrayBuffer(40);
    const phV = new DataView(ph);
    phV.setUint8(0, p.hasUv ? 1 : 0);
    phV.setUint8(1, p.matId);
    phV.setUint16(2, 0, true);
    phV.setUint32(4, vCount, true);
    phV.setUint32(8, iCount, true);
    phV.setUint32(12, idxBytes.length, true);
    phV.setFloat32(16, pMinX, true);
    phV.setFloat32(20, pMinY, true);
    phV.setFloat32(24, pMinZ, true);
    phV.setFloat32(28, pScX, true);
    phV.setFloat32(32, pScY, true);
    phV.setFloat32(36, pScZ, true);
    pushBytes(new Uint8Array(ph));

    // Quantized positions (vCount * 3 * Uint16)
    const qPos = new ArrayBuffer(vCount * 6);
    const qPosV = new DataView(qPos);
    for (let i = 0; i < vCount; i++) {
      const x = clamp(Math.round(((p.pos[i * 3] - pMinX) / pScX) * 65535), 0, 65535);
      const y = clamp(Math.round(((p.pos[i * 3 + 1] - pMinY) / pScY) * 65535), 0, 65535);
      const z = clamp(Math.round(((p.pos[i * 3 + 2] - pMinZ) / pScZ) * 65535), 0, 65535);
      qPosV.setUint16(i * 6, x, true);
      qPosV.setUint16(i * 6 + 2, y, true);
      qPosV.setUint16(i * 6 + 4, z, true);
    }
    pushBytes(new Uint8Array(qPos));

    // Quantized octahedral normals (vCount * 2 * Int16)
    const qNrm = new ArrayBuffer(vCount * 4);
    const qNrmV = new DataView(qNrm);
    for (let i = 0; i < vCount; i++) {
      const [ox, oy] = encodeOctNormal(p.norm[i * 3], p.norm[i * 3 + 1], p.norm[i * 3 + 2]);
      qNrmV.setInt16(i * 4, ox, true);
      qNrmV.setInt16(i * 4 + 2, oy, true);
    }
    pushBytes(new Uint8Array(qNrm));

    // Extra attributes (vCount * 3 * Uint8)
    pushBytes(p.extra);

    // Optional UV (vCount * 2 * Int16)
    if (p.hasUv) {
      const qUv = new ArrayBuffer(vCount * 4);
      const qUvV = new DataView(qUv);
      for (let i = 0; i < vCount; i++) {
        const u = clamp(Math.round((p.uv[i * 2] / 1.5) * 32767), -32767, 32767);
        const v = clamp(Math.round((p.uv[i * 2 + 1] / 1.5) * 32767), -32767, 32767);
        qUvV.setInt16(i * 4, u, true);
        qUvV.setInt16(i * 4 + 2, v, true);
      }
      pushBytes(new Uint8Array(qUv));
    }

    // Delta-varint indices
    pushBytes(idxBytes);

    stats.parts.push({
      matId: p.matId,
      vertices: vCount,
      triangles: iCount / 3,
      indexBytes: idxBytes.length,
    });
  }

  let totalLen = 0;
  for (const c of chunks) totalLen += c.length;
  const out = new Uint8Array(totalLen);
  let off = 0;
  for (const c of chunks) {
    out.set(c, off);
    off += c.length;
  }

  stats.bytes = totalLen;
  return { bytes: out, stats };
}

// CLI entrypoint
const isMain = process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url;
if (isMain) {
  let outPath = DEFAULT_OUT;
  const outIdx = process.argv.indexOf('--out');
  if (outIdx >= 0 && process.argv[outIdx + 1]) {
    outPath = resolve(process.argv[outIdx + 1]);
  }
  const t0 = performance.now();
  const { bytes, stats } = bakeDropBinary();
  writeFileSync(outPath, bytes);
  const dt = performance.now() - t0;
  console.log(JSON.stringify({
    out: outPath,
    bake_ms: +dt.toFixed(1),
    ...stats,
  }, null, 2));
}
