/**
 * Offline deterministic SDF wardrobe part baker for Argyle "Drop".
 *
 * Cuts each part (and its separate colour volumes: ribbons, bows, cuffs,
 * pom-poms, dots, frills, buckles, stars, gems, stripes, buttons, cushions)
 * on a fine sparse narrow-band grid (cell <= 0.006), reduces to target
 * triangles with watertight curvature-preserving QEM edge collapse, takes
 * normals strictly from the analytical distance field, bakes combined
 * part + body contact AO, and packs into compact quantized binaries
 * (`static/argyle_parts/<kind>_<id>.bin`, <= 8,000 tris, <= 120 KB each).
 *
 * Supports deterministic parallel baking across up to 6 worker threads.
 *
 * Usage:
 *   node chauffeur/tools/argyle_character/bake_parts.mjs
 *   node chauffeur/tools/argyle_character/bake_parts.mjs --only hat_cap,hat_sunhat
 */
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { Worker } from 'node:worker_threads';
import {
  clamp,
  mix,
  sdCapsule,
  sdEllipsoid,
  sdRoundCone,
  sdfGradient,
  smax,
  smin,
  smoothstep,
} from './common.js';
import {
  encodeIndicesDeltaVarint,
  encodeOctNormal,
  getDropBodyField,
} from './bake.mjs';
import { buildMultiVolumePartMesh } from './qem_mesher.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const DEFAULT_OUT_DIR = resolve(HERE, '../../static/argyle_parts');
const WORKER_FILE = resolve(HERE, 'bake_worker.mjs');

const PI = Math.PI;
const TAU = PI * 2;
const { sin, cos, abs, sqrt, pow, min, max, hypot, atan2, sign, exp } = Math;

// ---------------------------------------------------------------------------
// Local coordinate transforms & analytical SDF helpers
// ---------------------------------------------------------------------------

function makeInvTransform(origin, rot) {
  const [ox, oy, oz] = origin;
  const [rx, ry, rz] = rot;
  const cy = cos(-ry), sy = sin(-ry);
  const cx = cos(-rx), sx = sin(-rx);
  const cz = cos(-rz), sz = sin(-rz);
  return function toLocal(wx, wy, wz) {
    const dx = wx - ox, dy = wy - oy, dz = wz - oz;
    const x1 = dx * cy + dz * sy;
    const z1 = -dx * sy + dz * cy;
    const y2 = dy * cx - z1 * sx;
    const z2 = dy * sx + z1 * cx;
    const x3 = x1 * cz - y2 * sz;
    const y3 = x1 * sz + y2 * cz;
    return [x3, y3, z2];
  };
}

function makeFwdTransform(origin, rot) {
  const [ox, oy, oz] = origin;
  const [rx, ry, rz] = rot;
  const cz = cos(rz), sz = sin(rz);
  const cx = cos(rx), sx = sin(rx);
  const cy = cos(ry), sy = sin(ry);
  return function toWorld(lx, ly, lz) {
    const x1 = lx * cz - ly * sz;
    const y1 = lx * sz + ly * cz;
    const y2 = y1 * cx - lz * sx;
    const z2 = y1 * sx + lz * cx;
    return [x1 * cy + z2 * sy + ox, y2 + oy, -x1 * sy + z2 * cy + oz];
  };
}

function sdBox(px, py, pz, bx, by, bz) {
  const qx = abs(px) - bx, qy = abs(py) - by, qz = abs(pz) - bz;
  return hypot(max(qx, 0), max(qy, 0), max(qz, 0)) + min(max(qx, max(qy, qz)), 0);
}

/** Exact 2D 5-pointed star SDF (Inigo Quilez), top point at +Y, radius r, inner ratio rf. */
function sdStar5(px, py, r, rf) {
  const k1x = 0.809016994375, k1y = -0.587785252292;
  const k2x = -0.809016994375, k2y = -0.587785252292;
  let x = abs(px), y = py;
  let d = 2.0 * max(k1x * x + k1y * y, 0.0);
  x -= d * k1x; y -= d * k1y;
  d = 2.0 * max(k2x * x + k2y * y, 0.0);
  x -= d * k2x; y -= d * k2y;
  x = abs(x);
  y -= r;
  const bax = rf * (-k1y);
  const bay = rf * k1x - 1.0;
  const h = clamp((x * bax + y * bay) / (bax * bax + bay * bay), 0.0, r);
  return hypot(x - bax * h, y - bay * h) * sign(y * bax - x * bay);
}

/** Smoothly find radial surface distance from (0, y, cz) along direction (sin(a), 0, cos(a)). */
function findBodyRadialDist(bodySdf, cz, y, ang) {
  const dx = sin(ang), dz = cos(ang);
  let r = 0.55;
  for (let i = 0; i < 36; i++) {
    const d = bodySdf(dx * r, y, cz + dz * r);
    if (abs(d) < 1e-5) break;
    r -= d * 0.80;
    if (r < 0.05) { r = 0.05; break; }
  }
  return r;
}

/** Project a point onto `sdf(p) = targetD` along the SDF gradient. */
function projectToOffset(sdf, pt, targetD) {
  let x = pt[0], y = pt[1], z = pt[2];
  for (let i = 0; i < 18; i++) {
    const d = sdf(x, y, z) - targetD;
    if (abs(d) < 1e-5) break;
    const [gx, gy, gz] = sdfGradient(sdf, x, y, z);
    x -= gx * d * 0.8;
    y -= gy * d * 0.8;
    z -= gz * d * 0.8;
  }
  return [x, y, z];
}

/** Build an orthonormal tangent/normal local-transform at a point projected onto `sdf`. */
function makeSurfaceFrame(sdf, seedPt, offset = 0.0, upHint = [0, 1, 0]) {
  const c = projectToOffset(sdf, seedPt, offset);
  const [nx, ny, nz] = sdfGradient(sdf, c[0], c[1], c[2]);
  // Tangent U = normalize(upHint x N)
  let ux = upHint[1] * nz - upHint[2] * ny;
  let uy = upHint[2] * nx - upHint[0] * nz;
  let uz = upHint[0] * ny - upHint[1] * nx;
  const ul = hypot(ux, uy, uz) || 1;
  ux /= ul; uy /= ul; uz /= ul;
  // Tangent V = N x U (points roughly along upHint)
  const vx = ny * uz - nz * uy;
  const vy = nz * ux - nx * uz;
  const vz = nx * uy - ny * ux;
  return {
    origin: c,
    normal: [nx, ny, nz],
    toLocal(wx, wy, wz) {
      const dx = wx - c[0], dy = wy - c[1], dz = wz - c[2];
      return [
        dx * ux + dy * uy + dz * uz,
        dx * vx + dy * vy + dz * vz,
        dx * nx + dy * ny + dz * nz,
      ];
    },
  };
}

/** Distance to an open or closed polyline of tapered round cones. */
function sdPolylineTube(px, py, pz, pts, radii, closed = false) {
  let best = 1e9;
  const n = pts.length;
  const segs = closed ? n : n - 1;
  for (let i = 0; i < segs; i++) {
    const a = pts[i];
    const b = pts[(i + 1) % n];
    const d = sdRoundCone(px, py, pz, a[0], a[1], a[2], b[0], b[1], b[2], radii[i], radii[(i + 1) % n]);
    if (d < best) best = d;
  }
  return best;
}

/** Closed azimuthal band SDF with smooth rectangular-pill cross-section (flat knitted ribbon!). */
function sdRibbonRingFast(px, py, pz, cz, samples) {
  const n = samples.length;
  let ang = atan2(px, pz - cz);
  if (ang < 0) ang += TAU;
  const fIdx = (ang / TAU) * n;
  const i0 = Math.floor(fIdx) % n;
  const i1 = (i0 + 1) % n;
  const t = fIdx - Math.floor(fIdx);
  const s0 = samples[i0], s1 = samples[i1];

  const rC = mix(s0.r, s1.r, t);
  const yC = mix(s0.y, s1.y, t);
  const hr = mix(s0.hr, s1.hr, t);
  const hy = mix(s0.hy, s1.hy, t);
  const edgeR = mix(s0.er, s1.er, t);

  const rP = hypot(px, pz - cz);
  const dr = abs(rP - rC) - max(hr - edgeR, 0.001);
  const dy = abs(py - yC) - max(hy - edgeR, 0.001);
  return hypot(max(dr, 0), max(dy, 0)) + min(max(dr, dy), 0) - edgeR;
}

// ---------------------------------------------------------------------------
// Quantized Binary Packer ('DRPP' v1)
// ---------------------------------------------------------------------------

function packPartBinary(mesh) {
  const { pos, norm, attrs, knitUv, indices } = mesh;
  const vCount = pos.length / 3;
  const iCount = indices.length;
  const hasKnitUv = Boolean(knitUv && knitUv.length === vCount * 3);

  let minX = Infinity, minY = Infinity, minZ = Infinity;
  let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
  for (let i = 0; i < pos.length; i += 3) {
    const x = pos[i], y = pos[i + 1], z = pos[i + 2];
    if (x < minX) minX = x; if (x > maxX) maxX = x;
    if (y < minY) minY = y; if (y > maxY) maxY = y;
    if (z < minZ) minZ = z; if (z > maxZ) maxZ = z;
  }
  const scX = max(maxX - minX, 1e-5);
  const scY = max(maxY - minY, 1e-5);
  const scZ = max(maxZ - minZ, 1e-5);

  const idxBytes = encodeIndicesDeltaVarint(indices);

  const hdr = new ArrayBuffer(44);
  const dv = new DataView(hdr);
  dv.setUint8(0, 0x44); // 'D'
  dv.setUint8(1, 0x52); // 'R'
  dv.setUint8(2, 0x50); // 'P'
  dv.setUint8(3, 0x50); // 'P'
  dv.setUint16(4, 1, true);
  dv.setUint16(6, hasKnitUv ? 1 : 0, true);
  dv.setUint32(8, vCount, true);
  dv.setUint32(12, iCount, true);
  dv.setUint32(16, idxBytes.length, true);
  dv.setFloat32(20, minX, true);
  dv.setFloat32(24, minY, true);
  dv.setFloat32(28, minZ, true);
  dv.setFloat32(32, scX, true);
  dv.setFloat32(36, scY, true);
  dv.setFloat32(40, scZ, true);

  const qPos = new ArrayBuffer(vCount * 6);
  const qPosV = new DataView(qPos);
  for (let i = 0; i < vCount; i++) {
    qPosV.setUint16(i * 6, clamp(Math.round(((pos[i * 3] - minX) / scX) * 65535), 0, 65535), true);
    qPosV.setUint16(i * 6 + 2, clamp(Math.round(((pos[i * 3 + 1] - minY) / scY) * 65535), 0, 65535), true);
    qPosV.setUint16(i * 6 + 4, clamp(Math.round(((pos[i * 3 + 2] - minZ) / scZ) * 65535), 0, 65535), true);
  }

  const qNrm = new ArrayBuffer(vCount * 4);
  const qNrmV = new DataView(qNrm);
  for (let i = 0; i < vCount; i++) {
    const [ox, oy] = encodeOctNormal(norm[i * 3], norm[i * 3 + 1], norm[i * 3 + 2]);
    qNrmV.setInt16(i * 4, ox, true);
    qNrmV.setInt16(i * 4 + 2, oy, true);
  }

  let qKnit = null;
  if (hasKnitUv) {
    qKnit = new ArrayBuffer(vCount * 6);
    const qKnitV = new DataView(qKnit);
    for (let i = 0; i < vCount; i++) {
      qKnitV.setInt16(i * 6, clamp(Math.round(knitUv[i * 3] * 32767), -32767, 32767), true);
      qKnitV.setInt16(i * 6 + 2, clamp(Math.round(knitUv[i * 3 + 1] * 32767), -32767, 32767), true);
      qKnitV.setInt16(i * 6 + 4, clamp(Math.round((knitUv[i * 3 + 2] / 32.0) * 32767), -32767, 32767), true);
    }
  }

  const totalLen = 44 + qPos.byteLength + qNrm.byteLength + attrs.byteLength + idxBytes.byteLength + (qKnit ? qKnit.byteLength : 0);
  const out = new Uint8Array(totalLen);
  let off = 0;
  out.set(new Uint8Array(hdr), off); off += 44;
  out.set(new Uint8Array(qPos), off); off += qPos.byteLength;
  out.set(new Uint8Array(qNrm), off); off += qNrm.byteLength;
  out.set(attrs, off); off += attrs.byteLength;
  out.set(idxBytes, off); off += idxBytes.byteLength;
  if (qKnit) out.set(new Uint8Array(qKnit), off);

  return {
    bytes: out,
    stats: {
      vertices: vCount,
      triangles: iCount / 3,
      bytes: totalLen,
      bounds: [+minX.toFixed(4), +minY.toFixed(4), +minZ.toFixed(4), +maxX.toFixed(4), +maxY.toFixed(4), +maxZ.toFixed(4)],
    },
  };
}

// ---------------------------------------------------------------------------
// PART 1: Baseball Cap (hat_cap.bin)
// Clean even rim on the peak, smooth seamless corner transition into the
// crown hem, smooth underside, crisp straight panel seam grooves, clear hem
// line at the back, and a separate crisp top button volume.
// ---------------------------------------------------------------------------

function sculptCap(field) {
  const { bodySdf, meta } = field;
  const oc = meta.orbCenter;
  const toLocal = makeInvTransform(oc, [-0.13, -0.22, -0.04]);
  const clear = 0.006;

  const capBodySdf = (wx, wy, wz) => {
    const dB = bodySdf(wx, wy, wz);
    const [lx, ly, lz] = toLocal(wx, wy, wz);
    const rXZ = hypot(lx, lz);
    const ang = atan2(lx, lz); // 0 = straight forward along peak

    // 6-panel seams as crisp, smooth, fine stitched grooves (wide enough for zero aliasing)
    const apexMask = smoothstep(0.055, 0.120, rXZ) * smoothstep(0.245, 0.295, ly);
    const s3 = sin(ang * 3.0);
    const seamGroove = exp(-(s3 * s3) / 0.0072) * 0.0038 * apexMask;

    // Clean rolled cloth hem line at the back and sides
    const hemY = 0.228 + 0.020 * cos(ang) - 0.008 * sin(ang) * sin(ang);
    const backMask = smoothstep(0.75, 1.20, abs(ang));
    const hemLineY = ly - (hemY + 0.030);
    const hemStitch = exp(-(hemLineY * hemLineY) / 0.000085) * 0.0032 * backMask;
    const hemLip = exp(-pow((ly - (hemY + 0.014)) / 0.015, 2.0)) * 0.0052 * backMask;

    const domeOuter = sdEllipsoid(lx, ly, lz, 0, 0.042, 0.012, 0.438, 0.422, 0.424)
      + seamGroove + hemStitch - hemLip;
    const minShellOuter = dB - (clear + 0.046 - seamGroove - hemStitch + hemLip);
    const crownOuter = min(domeOuter, minShellOuter);

    let cap = smax(crownOuter, hemY - ly, 0.016);

    // Smooth, even curved baseball peak extending ONLY forward, tucking cleanly inside crown at corners
    const peakSpan = 0.96;
    const uAng = clamp(ang / peakSpan, -1.0, 1.0);
    const angFalloff = abs(ang) < peakSpan ? pow(cos(uAng * PI * 0.5), 1.15) : 0.0;
    const rHem = 0.340;
    const peakLen = 0.236 * angFalloff;
    const rOut = (rHem - 0.026) + (peakLen + 0.026 * angFalloff);
    const rIn = 0.220;

    const tRad = clamp((rXZ - rHem) / max(peakLen, 0.04), 0, 1);
    const archY = 0.028 * (1.0 - uAng * uAng) * smoothstep(0.0, 0.55, tRad);
    const slopeY = -0.018 * tRad - 0.018 * tRad * tRad;
    const peakY = (hemY + 0.014 + 0.008 * (1.0 - uAng * uAng)) + archY + slopeY;

    const dRadOut = rXZ - rOut;
    const dRadIn = rIn - rXZ;
    const dAngSide = (abs(ang) - peakSpan * 0.98) * max(rXZ, 0.24);
    const dPlan = max(max(dRadOut, dRadIn), dAngSide);
    const dVert = abs(ly - peakY) - 0.0022;
    const peakEdgeR = 0.0145;
    const dPeak = hypot(max(dPlan, 0), max(dVert, 0)) + min(max(dPlan, dVert), 0) - peakEdgeR;

    cap = smin(cap, dPeak, 0.020);

    return smax(cap, clear - dB, 0.008);
  };

  // Separate top button (squatchee) volume
  const btnSdf = (wx, wy, wz) => {
    const [lx, ly, lz] = toLocal(wx, wy, wz);
    const dBtn = sdEllipsoid(lx, ly, lz, 0, 0.461, 0.012, 0.040, 0.019, 0.040);
    return smax(dBtn, clear - bodySdf(wx, wy, wz), 0.003);
  };

  return buildMultiVolumePartMesh({
    name: 'hat_cap',
    bodySdf,
    aoScale: 0.92,
    volumes: [
      {
        label: 'crown_peak',
        sdf: capBodySdf,
        bounds: [-0.42, 0.60, -0.43, 0.44, 0.98, 0.59],
        cellSize: 0.0058,
        targetTris: 5200,
        rimWeight: 7.5,
        classify: (wx, wy, wz) => {
          const [lx, , lz] = toLocal(wx, wy, wz);
          return { sec: 0, acc: 0, mat: 1, pat: (atan2(lx, lz) / TAU + 1) % 1 };
        },
      },
      {
        label: 'button',
        sdf: btnSdf,
        bounds: [-0.14, 0.86, -0.14, 0.14, 0.99, 0.14],
        cellSize: 0.0042,
        targetTris: 360,
        classify: () => ({ sec: 1.0, acc: 0, mat: 1, pat: 0.5 }),
      },
    ],
  });
}

// ---------------------------------------------------------------------------
// PART 2: Sun Hat (hat_sunhat.bin)
// Smooth straw crown + wide wavy brim with smooth underside (Volume 1) and
// a proud fabric ribbon band + sculpted relief bow clearly visible from both
// home front-3/4 and right-side views (Volume 2, zero stain!).
// ---------------------------------------------------------------------------

function sculptSunhat(field) {
  const { bodySdf, meta } = field;
  const oc = meta.orbCenter;
  const toLocal = makeInvTransform(oc, [-0.14, 0.04, -0.04]);
  const clear = 0.006;

  const crownBaseY = 0.256;
  const crownTopY = 0.484;
  const crownRadiusAtY = (ly) => {
    const tH = clamp((ly - crownBaseY) / (crownTopY - crownBaseY), 0, 1);
    return mix(0.292, 0.244, smoothstep(0.0, 0.88, tH));
  };

  const strawSdf = (wx, wy, wz) => {
    const dB = bodySdf(wx, wy, wz);
    const [lx, ly, lz] = toLocal(wx, wy, wz);
    const rXZ = hypot(lx, lz * 1.03);
    const ang = atan2(lx, lz);

    const crownR = crownRadiusAtY(ly);
    const dCrownSide = rXZ - crownR;
    const dCrownTop = ly - (crownTopY - 0.022 * (rXZ / 0.24) * (rXZ / 0.24));
    const dCrownOuter = smax(dCrownSide, dCrownTop, 0.044);
    const dCrownSafe = min(dCrownOuter, dB - (clear + 0.044));
    const crown = smax(dCrownSafe, crownBaseY - 0.024 - ly, 0.015);

    // Wide soft brim with gentle organic wave + plump rolled straw lip
    const rInner = 0.232;
    const rOuter = 0.464;
    const uBrim = clamp((rXZ - 0.268) / (rOuter - 0.268), 0, 1);
    const u2 = uBrim * uBrim;
    const wave = (0.018 * cos(ang * 2.0 - 0.35) + 0.007 * sin(ang * 3.0 + 0.5) + 0.014 * cos(ang)) * u2;
    const droop = -0.024 * u2;
    const rollLift = 0.012 * pow(smoothstep(0.74, 1.0, uBrim), 1.5);
    const brimY = crownBaseY + 0.006 + droop + wave + rollLift;

    const dBrimRad = max(rXZ - rOuter, rInner - rXZ);
    const brimHalfT = 0.0155 + 0.0048 * smoothstep(0.76, 1.0, uBrim);
    const dBrimVert = abs(ly - brimY) - 0.0018;
    const dBrim = hypot(max(dBrimRad, 0), max(dBrimVert, 0)) + min(max(dBrimRad, dBrimVert), 0) - brimHalfT;

    const hat = smin(crown, dBrim, 0.018);
    return smax(hat, clear - dB, 0.008);
  };

  // Separate closed volume for the proud fabric ribbon band + sculpted bow + tails
  const ribbonSdf = (wx, wy, wz) => {
    const dB = bodySdf(wx, wy, wz);
    const [lx, ly, lz] = toLocal(wx, wy, wz);
    const rXZ = hypot(lx, lz * 1.03);
    const crownR = crownRadiusAtY(ly);

    // Proud ribbon band sitting high enough to show clearly above the front brim from home view!
    const ribY0 = crownBaseY + 0.026;
    const ribY1 = crownBaseY + 0.112;
    const dRibV = max(ribY0 - ly, ly - ribY1);
    const dRibR = max(rXZ - (crownR + 0.018), (crownR - 0.012) - rXZ);
    const dBand = hypot(max(dRibR, 0), max(dRibV, 0)) + min(max(dRibR, dRibV), 0) - 0.0045;

    // Sculpted bow at front-right 3/4 (ang = 0.40) so it's prominently visible from BOTH home AND right views!
    const bowA = 0.40;
    const bowY = crownBaseY + 0.072;
    const bowR = crownRadiusAtY(bowY) + 0.020;
    const bx = sin(bowA) * bowR, by = bowY, bz = cos(bowA) * bowR / 1.03;
    const tx = cos(bowA), tz = -sin(bowA);
    const dxB = lx - bx, dyB = ly - by, dzB = lz - bz;
    const uBow = dxB * tx + dzB * tz;
    const nBow = dxB * sin(bowA) + dzB * cos(bowA);

    const pinchL = 1.0 - 0.30 * smoothstep(0.064, 0.016, abs(uBow + 0.062));
    const loopL = sdEllipsoid(uBow + 0.062, dyB - 0.004, nBow - 0.018, 0, 0, 0, 0.060, 0.036 * pinchL, 0.025);
    const dimpleL = sdEllipsoid(uBow + 0.066, dyB - 0.004, nBow - 0.042, 0, 0, 0, 0.030, 0.014, 0.016);
    const loopLC = smax(loopL, -dimpleL, 0.006);

    const pinchR = 1.0 - 0.30 * smoothstep(0.064, 0.016, abs(uBow - 0.062));
    const loopR = sdEllipsoid(uBow - 0.062, dyB - 0.004, nBow - 0.018, 0, 0, 0, 0.060, 0.036 * pinchR, 0.025);
    const dimpleR = sdEllipsoid(uBow - 0.066, dyB - 0.004, nBow - 0.042, 0, 0, 0, 0.030, 0.014, 0.016);
    const loopRC = smax(loopR, -dimpleR, 0.006);

    const knot = sdEllipsoid(uBow, dyB - 0.002, nBow - 0.024, 0, 0, 0, 0.028, 0.032, 0.024);

    // Two short graceful ribbon tails resting onto the brim beside the bow
    const tailL = sdRoundCone(uBow, dyB, nBow, -0.014, -0.012, 0.016, -0.056, -0.052, 0.058, 0.016, 0.012);
    const tailR = sdRoundCone(uBow, dyB, nBow, 0.014, -0.012, 0.016, 0.056, -0.052, 0.058, 0.016, 0.012);

    let dBow = smin(smin(loopLC, loopRC, 0.006), knot, 0.005);
    dBow = smin(dBow, min(tailL, tailR), 0.006);
    const dAll = smin(dBand, dBow, 0.005);
    return smax(dAll, clear - dB, 0.004);
  };

  return buildMultiVolumePartMesh({
    name: 'hat_sunhat',
    bodySdf,
    aoScale: 0.90,
    volumes: [
      {
        label: 'straw',
        sdf: strawSdf,
        bounds: [-0.52, 0.59, -0.53, 0.52, 1.04, 0.48],
        cellSize: 0.0060,
        targetTris: 4700,
        rimWeight: 7.5,
        classify: (wx, wy, wz) => {
          const [lx, , lz] = toLocal(wx, wy, wz);
          return { sec: 0, acc: 0, mat: 2, pat: (atan2(lx, lz) / TAU + 1) % 1 };
        },
      },
      {
        label: 'ribbon_bow',
        sdf: ribbonSdf,
        bounds: [-0.36, 0.66, -0.36, 0.44, 0.95, 0.44],
        cellSize: 0.0046,
        targetTris: 1700,
        rimWeight: 5.5,
        classify: () => ({ sec: 0, acc: 1.0, mat: 1, pat: 0.5 }),
      },
    ],
  });
}

// ---------------------------------------------------------------------------
// PART 3: Knitted Scarf (scarf_knitted.bin)
// Second pass's path: under the mouth in front, up over the tops of the arms
// at the sides, highest at the back. One fat soft round roll (~25% thinner
// than the second pass), a second smaller fold showing at the front where it
// is tied, real 3D sculptural knit rows visible at 184 px, a plump rounded
// tail clear of the feet with one cream stripe and short yarn fringe.
// ---------------------------------------------------------------------------

/** Shared scarf collar path: under the mouth in front, up over arm tops at sides, highest at back. */
function scarfPathY(ang) {
  const c = cos(ang);
  const f = max(0, c);
  return 0.496 - 0.030 * c - 0.145 * pow(f, 1.45) - 0.077 * f * f;
}

/** Fast O(1) interpolated circular-section ring SDF returning distance + local ring coords. */
function sdRoundRingFast(px, py, pz, cz, samples) {
  const n = samples.length;
  let ang = atan2(px, pz - cz);
  if (ang < 0) ang += TAU;
  const fIdx = (ang / TAU) * n;
  const i0 = Math.floor(fIdx) % n;
  const i1 = (i0 + 1) % n;
  const t = fIdx - Math.floor(fIdx);
  const s0 = samples[i0], s1 = samples[i1];

  const rC = mix(s0.r, s1.r, t);
  const yC = mix(s0.y, s1.y, t);
  const rad = mix(s0.rad, s1.rad, t);
  const rP = hypot(px, pz - cz);
  const dr = rP - rC;
  const dy = py - yC;
  return { d: hypot(dr, dy) - rad, dr, dy, ang, rC, yC, rad };
}

function sculptKnittedScarf(field) {
  const { bodySdf, orbSdf, meta } = field;
  const cz = meta.orbCenter[2];
  const clear = 0.0055;

  // Chunky plump V-stitch scale: ~10 columns across the ~0.12 wrap height (~6 across each 0.078 tail).
  // K_STITCH = 64 courses per 2*PI cycle of (cos(theta), sin(theta)):
  // On wrap: theta = ang * 4.0 -> 256 stitches around ~2.75 circumference -> ~0.0108 units/row (1:1 plump V!)
  // On tie & tails: ROW_PITCH = 0.0108 units/row, COL_PITCH = 0.0126 units/column (exact match!).
  const K_STITCH = 64.0;
  const COL_PITCH = 0.0126;
  const ROW_PITCH = 0.0108;

  // Smooth collar path: under mouth in front (~0.242), sweeps cleanly UP over arm tops at sides (~0.520),
  // higher and softly draped (not ruler-straight!) at the back (~0.532..0.548).
  const wrapPathY = (ang) => {
    const c = cos(ang);
    const f = max(0, c);
    const sideLift = 0.025 * exp(-pow((abs(ang) - 1.24) / 0.42, 2.0));
    const backDrape = -0.018 * exp(-pow((abs(ang) - PI) / 0.72, 2.0));
    return 0.516 - 0.032 * c - 0.132 * pow(f, 1.55) - 0.110 * f * f + sideLift + backDrape;
  };

  // --- Layer 1 (Inner / Upper wrap): snug on body all the way round, soft rolled edges & organic folds ---
  const innerWrapY = (ang) => {
    const c = cos(ang);
    const front = 0.5 + 0.5 * c;
    // Asymmetric organic wrap cross so back & sides look hand-wrapped, never a straight belt
    const cross = -0.014 * sin(ang + 0.30) * (0.55 + 0.45 * front) + 0.010 * sin(ang * 2.0 + 0.9) * (1.0 - 0.4 * front);
    return wrapPathY(ang) + mix(0.019, 0.024, front) + cross;
  };
  const innerWrapSdf = (wx, wy, wz) => {
    const dB = bodySdf(wx, wy, wz);
    const dOrb = orbSdf(wx, wy, wz);
    const ang = atan2(wx, wz - cz);
    const front = 0.5 + 0.5 * cos(ang);
    const yC = innerWrapY(ang);
    const hy = mix(0.041, 0.037, front) + 0.004 * cos(ang * 2.0 - 0.6) * (1.0 - front);
    const thick = mix(0.036, 0.036, front);
    const er = 0.0155;
    // Broad soft cloth drape folds (zero high-frequency noise in geometry)
    const fold = (0.0062 * sin(ang * 3.0 + 0.5 - (wy - yC) * 14.0) + 0.0038 * cos(ang * 2.0 - 0.7)) * (0.55 + 0.45 * front);
    const sOut = clear + thick + fold;
    const sMid = 0.5 * (clear + sOut);
    const hs = 0.5 * (sOut - clear);
    const ds = abs(dOrb - sMid) - max(hs - er, 0.001);
    const dy = abs(wy - yC) - max(hy - er, 0.001);
    const d = hypot(max(ds, 0), max(dy, 0)) + min(max(ds, dy), 0) - er;
    return smax(d, clear - dB, 0.0045);
  };
  const innerWrapKnitUv = (wx, wy, wz) => {
    const dOrb = orbSdf(wx, wy, wz);
    const ang = atan2(wx, wz - cz);
    const yC = innerWrapY(ang);
    const dy = wy - yC;
    const sMid = clear + 0.018;
    const rollBoost = 1.0 + 0.44 * smoothstep(sMid + 0.006, clear, dOrb);
    const vCol = (dy * rollBoost) / COL_PITCH;
    const theta = ang * 4.0;
    return [cos(theta), sin(theta), vCol];
  };

  // --- Layer 2 (Outer / Front overlapping wrap): distinct step & shadow over Layer 1 + 2-3 big soft folds ---
  const outerWrapY = (ang) => {
    const c = cos(ang);
    const front = 0.5 + 0.5 * c;
    // Sweeps diagonally across front toward the off-centre tie, and crosses softly opposite Layer 1 in back
    const diag = 0.019 * sin(ang + 0.34) * pow(front, 1.05);
    const backCross = -0.015 * (1.0 - front) + 0.013 * sin(ang - 0.4) * (1.0 - front) + 0.006 * cos(ang * 2.0 - 0.5) * (1.0 - front);
    return wrapPathY(ang) - 0.025 * front + diag + backCross;
  };
  const outerWrapSdf = (wx, wy, wz) => {
    const dB = bodySdf(wx, wy, wz);
    const dOrb = orbSdf(wx, wy, wz);
    const ang = atan2(wx, wz - cz);
    const front = 0.5 + 0.5 * cos(ang);
    const yC = outerWrapY(ang);
    // Keep clear over shoulder crest so raised arms never touch; plush & wide in front and softly draped in back
    const shNarrow = 0.009 * exp(-pow((abs(ang) - 1.24) / 0.34, 2.0));
    const hy = mix(0.039, 0.046, front) - shNarrow;
    // Proud overlap step over innerWrap in front (0.056 vs 0.036 = 0.020 step & rich shadow!)
    const sOut = clear + mix(0.045, 0.056, pow(front, 1.15));
    const sIn = clear;
    const er = 0.016;
    const dyRel = wy - yC;
    // Two to three big lush soft folds across the front & sides, gently cinched right under the crossover tie!
    let dTieAng = ang - (-0.34);
    if (dTieAng > PI) dTieAng -= TAU;
    if (dTieAng < -PI) dTieAng += TAU;
    const tieCinch = 0.013 * exp(-pow(dTieAng / 0.16, 2.0));
    const bigFolds = (
      0.0085 * cos(ang * 2.5 - 0.25 + dyRel * 18.0) +
      0.0048 * sin(ang * 4.0 + 0.7 - dyRel * 15.0)
    ) * (0.42 + 0.58 * front) * (1.0 - 0.65 * exp(-pow(dTieAng / 0.18, 2.0)));
    const pleatCrease = -0.0062 * exp(-pow((dyRel - 0.007 * sin(ang * 2.0)) / 0.015, 2.0)) * pow(front, 1.35);
    const sOutF = sOut + bigFolds + pleatCrease - tieCinch;
    const sMid = 0.5 * (sIn + sOutF);
    const hs = 0.5 * (sOutF - sIn);
    const ds = abs(dOrb - sMid) - max(hs - er, 0.001);
    const dy = abs(dyRel) - max(hy - er, 0.001);
    const d = hypot(max(ds, 0), max(dy, 0)) + min(max(ds, dy), 0) - er;
    return smax(d, clear - dB, 0.0045);
  };
  const outerWrapKnitUv = (wx, wy, wz) => {
    const dOrb = orbSdf(wx, wy, wz);
    const ang = atan2(wx, wz - cz);
    const yC = outerWrapY(ang);
    const dy = wy - yC;
    const sMid = clear + 0.026;
    const rollBoost = 1.0 + 0.44 * smoothstep(sMid + 0.008, clear, dOrb);
    const vCol = (dy * rollBoost) / COL_PITCH + 0.35;
    const theta = ang * 4.0 + 0.42;
    return [cos(theta), sin(theta), vCol];
  };

  // --- Tie Crossover: folded wool cloth crossing CONTINUOUSLY over the cinched front wrap & tucking top & bottom ---
  const tieAng = -0.34;
  const tieY = outerWrapY(tieAng) + 0.012;
  const tieRSurf = findBodyRadialDist(orbSdf, cz, tieY, tieAng);
  const tieSurfPt = [sin(tieAng) * (tieRSurf + clear + 0.052), tieY, cz + cos(tieAng) * (tieRSurf + clear + 0.052)];
  const tieFrame = makeSurfaceFrame(orbSdf, tieSurfPt, clear + 0.054, [0.40, 0.916, 0.0]);
  const tieSdf = (wx, wy, wz) => {
    const dB = bodySdf(wx, wy, wz);
    const [uT, vT, nT] = tieFrame.toLocal(wx, wy, wz);
    // Arch continuously OVER the cinched outerWrap (zero poke-through!), curving back smoothly over
    // the top rolled edge into innerWrap and underneath the bottom rolled edge where the tails emerge!
    const hlTop = 0.068;
    const hlBot = 0.058;
    const vNorm = vT >= 0 ? clamp(vT / hlTop, 0, 1) : clamp(-vT / hlBot, 0, 1);
    const gather = 1.0 - 0.14 * exp(-pow(vT / 0.034, 2.0)) - 0.16 * pow(vNorm, 2.2);
    const hw = 0.041 * gather;
    const archN = 0.018 - (vT >= 0 ? 0.056 : 0.050) * pow(vNorm, 1.85);
    const strapFold = 0.0038 * cos((uT / max(hw, 0.01)) * PI * 1.35) * (1.0 - 0.45 * vNorm * vNorm);
    const ht = mix(0.0155, 0.0115, pow(vNorm, 1.6));
    const er = min(ht * 0.88, 0.0115);
    const dx = abs(uT) - max(hw - er, 0.001);
    const dy = max(vT - (hlTop - er), -(hlBot - er) - vT);
    const dz = abs(nT - (archN + strapFold)) - max(ht - er, 0.001);
    const d = hypot(max(dx, 0), max(dy, 0), max(dz, 0)) + min(max(dx, max(dy, dz)), 0) - er;
    return smax(d, clear - dB, 0.004);
  };
  const tieKnitUv = (wx, wy, wz) => {
    const [uT, vT] = tieFrame.toLocal(wx, wy, wz);
    const theta = (vT / ROW_PITCH) * (TAU / K_STITCH);
    const vCol = uT / COL_PITCH;
    return [cos(theta), sin(theta), vCol];
  };

  // --- Helper: Wide, flat, softly curved scarf tail ribbon with flush stripe recess ---
  const buildTailSpec = ({
    xTop, yTop, zBiasTop,
    xBot, yBot, zBiasBot,
    yawTop, yawBot,
    hwTop, hwBot, ht,
    stripeBands = [],
    steps = 16,
  }) => {
    const pts = [];
    let arcLen = 0;
    for (let i = 0; i <= steps; i++) {
      const t = i / steps;
      const sx = mix(xTop, xBot, pow(t, 0.90)) + 0.010 * sin(t * PI) * (xBot < xTop ? -1 : 1);
      const sy = mix(yTop, yBot, t);
      const ang = atan2(sx, 0.34);
      const rSurf = findBodyRadialDist(orbSdf, cz, clamp(sy, 0.08, 0.45), ang);
      const zSurf = cz + cos(ang) * rSurf;
      const zNatural = mix(zSurf + clear + zBiasTop, max(zSurf + clear + zBiasBot, 0.248 + zBiasBot * 0.45), smoothstep(0.0, 1.0, t))
        + 0.011 * sin(t * PI);
      const yaw = mix(yawTop, yawBot, t);
      const hw = mix(hwTop, hwBot, smoothstep(0.0, 0.80, t));
      if (i > 0) {
        const prev = pts[i - 1];
        arcLen += hypot(sx - prev.x, sy - prev.y, zNatural - prev.z);
      }
      pts.push({ t, x: sx, y: sy, z: zNatural, yaw, hw, ht, s: arcLen });
    }
    const totalLen = arcLen;

    const evalTail = (wx, wy, wz, inflateW = 0, inflateT = 0, applyStripeRecess = false) => {
      const u = clamp((yTop - wy) / max(yTop - yBot, 0.01), 0, 1);
      const fIdx = u * steps;
      const i0 = min(Math.floor(fIdx), steps - 1);
      const i1 = i0 + 1;
      const f = fIdx - i0;
      const a = pts[i0], b = pts[i1];

      const cx = mix(a.x, b.x, f);
      const cy = mix(a.y, b.y, f);
      const czP = mix(a.z, b.z, f);
      const yaw = mix(a.yaw, b.yaw, f);
      let recess = 0.0;
      if (applyStripeRecess && stripeBands.length > 0) {
        for (let k = 0; k < stripeBands.length; k++) {
          const [y0, y1] = stripeBands[k];
          const m = smoothstep(y0 - 0.002, y0 + 0.001, wy) * (1.0 - smoothstep(y1 - 0.001, y1 + 0.002, wy));
          if (m > recess) recess = m;
        }
      }
      const hw = mix(a.hw, b.hw, f) + inflateW - 0.0028 * recess;
      const hThick = mix(a.ht, b.ht, f) + inflateT - 0.0024 * recess;
      const sArc = mix(a.s, b.s, f);

      const cosY = cos(yaw), sinY = sin(yaw);
      const dx = wx - cx, dz = wz - czP;
      const uAcross = dx * cosY - dz * sinY;
      const uNorm = clamp(uAcross / max(hw, 0.01), -1, 1);
      const camber = 0.0048 * (1.0 - uNorm * uNorm) + 0.0030 * cos(uNorm * PI * 1.4) * sin(u * PI);
      const uThick = dx * sinY + dz * cosY - camber;

      const er = min(hThick * 0.85, 0.0085);
      const dW = abs(uAcross) - max(hw - er, 0.001);
      const dT = abs(uThick) - max(hThick - er, 0.001);
      const dSec = hypot(max(dW, 0), max(dT, 0)) + min(max(dW, dT), 0) - er;
      const dY = max(wy - yTop, yBot - wy);
      const d = hypot(max(dSec, 0), max(dY, 0)) + min(max(dSec, dY), 0) - 0.004;
      return { d, u, uAcross, uThick, sArc, totalLen, hw };
    };

    return { pts, evalTail, totalLen, yTop, yBot, stripeBands };
  };

  const longBands = [[0.068, 0.081], [0.093, 0.106]];
  const shortBands = [[0.109, 0.121], [0.132, 0.144]];

  // Tail 1 (Longer, front/outer, flows cleanly out from under the crossover tuck!)
  const tailLong = buildTailSpec({
    xTop: -0.130, yTop: 0.228, zBiasTop: 0.036,
    xBot: -0.178, yBot: 0.055, zBiasBot: 0.044,
    yawTop: -0.34, yawBot: -0.48,
    hwTop: 0.031, hwBot: 0.0395, ht: 0.0102,
    stripeBands: longBands,
  });

  // Tail 2 (Shorter, tucked slightly behind/right of Tail 1, fanned gently apart; right foot stays 100% visible!)
  const tailShort = buildTailSpec({
    xTop: -0.084, yTop: 0.222, zBiasTop: 0.022,
    xBot: -0.048, yBot: 0.098, zBiasBot: 0.019,
    yawTop: 0.16, yawBot: 0.28,
    hwTop: 0.031, hwBot: 0.0385, ht: 0.0096,
    stripeBands: shortBands,
  });

  const tailLongSdf = (wx, wy, wz) => smax(tailLong.evalTail(wx, wy, wz, 0, 0, true).d, clear - bodySdf(wx, wy, wz), 0.004);
  const tailLongKnitUv = (wx, wy, wz) => {
    const r = tailLong.evalTail(wx, wy, wz);
    const theta = (r.sArc / ROW_PITCH) * (TAU / K_STITCH);
    return [cos(theta), sin(theta), r.uAcross / COL_PITCH];
  };

  const tailShortSdf = (wx, wy, wz) => smax(tailShort.evalTail(wx, wy, wz, 0, 0, true).d, clear - bodySdf(wx, wy, wz), 0.004);
  const tailShortKnitUv = (wx, wy, wz) => {
    const r = tailShort.evalTail(wx, wy, wz);
    const theta = (r.sArc / ROW_PITCH) * (TAU / K_STITCH);
    return [cos(theta), sin(theta), r.uAcross / COL_PITCH];
  };

  // --- Two crisp warm-cream stripes near EACH tail end (flush with the recessed tail surface -> ZERO bleed-through, ZERO cuff bulge!) ---
  const stripeSdfForTail = (tail, wx, wy, wz) => {
    const tOut = tail.evalTail(wx, wy, wz, 0.0005, 0.0008, false);
    const tIn = tail.evalTail(wx, wy, wz, -0.0065, -0.0055, false);
    let best = 1e9;
    for (let k = 0; k < tail.stripeBands.length; k++) {
      const [y0, y1] = tail.stripeBands[k];
      const dBandY = max(y0 - wy, wy - y1);
      const dBand = smax(tOut.d, dBandY, 0.0016);
      if (dBand < best) best = dBand;
    }
    return smax(best, -tIn.d, 0.0016);
  };
  const stripesSdf = (wx, wy, wz) => {
    const d1 = stripeSdfForTail(tailLong, wx, wy, wz);
    const d2 = stripeSdfForTail(tailShort, wx, wy, wz);
    return smax(min(d1, d2), clear - bodySdf(wx, wy, wz), 0.003);
  };
  const stripesKnitUv = (wx, wy, wz) => {
    const d1 = tailLong.evalTail(wx, wy, wz).d;
    const d2 = tailShort.evalTail(wx, wy, wz).d;
    return d1 <= d2 ? tailLongKnitUv(wx, wy, wz) : tailShortKnitUv(wx, wy, wz);
  };

  // --- Short chunky curved yarn fringe on BOTH tails (5 chunky 2-segment organic wool tassels per tail) ---
  const fringeSegs = [];
  const addFringeForTail = (tail, count, lenBase) => {
    const bot = tail.pts[tail.pts.length - 1];
    const cosY = cos(bot.yaw), sinY = sin(bot.yaw);
    for (let k = 0; k < count; k++) {
      const f = (k / (count - 1)) * 2.0 - 1.0;
      const uOff = f * bot.hw * 0.78;
      const sx = bot.x + uOff * cosY;
      const sz = bot.z - uOff * sinY;
      const splay1 = f * 0.0035 + (k % 2 === 0 ? 0.0012 : -0.0010);
      const splay2 = f * 0.0085 + (k % 2 === 0 ? 0.0022 : -0.0018);
      const len = lenBase + (k === 1 || k === 3 ? 0.0025 : k === 2 ? 0.0032 : -0.0012);
      const mx = sx + splay1 * cosY;
      const my = bot.y - len * 0.52;
      const mz = sz - splay1 * sinY + 0.0035 * (1.0 - f * f);
      const ex = sx + splay2 * cosY;
      const ey = max(bot.y - len, 0.018);
      const ez = sz - splay2 * sinY + 0.005 * (1.0 - f * f) + (k % 2 === 0 ? 0.0018 : -0.0014);
      // Two softly curved segments per chunky yarn cord (knot root -> plump waist -> soft yarn tip)
      fringeSegs.push({ ax: sx, ay: bot.y + 0.002, az: sz, bx: mx, by: my, bz: mz, r0: 0.0072, r1: 0.0064 });
      fringeSegs.push({ ax: mx, ay: my, az: mz, bx: ex, by: ey, bz: ez, r0: 0.0064, r1: 0.0056 });
    }
  };
  addFringeForTail(tailLong, 5, 0.023);
  addFringeForTail(tailShort, 5, 0.022);

  const fringeSdf = (wx, wy, wz) => {
    let best = 1e9;
    for (let k = 0; k < fringeSegs.length; k++) {
      const fr = fringeSegs[k];
      const d = sdRoundCone(wx, wy, wz, fr.ax, fr.ay, fr.az, fr.bx, fr.by, fr.bz, fr.r0, fr.r1);
      if (d < best) best = d;
    }
    return smax(best, clear - bodySdf(wx, wy, wz), 0.003);
  };
  const fringeKnitUv = (wx, wy, wz) => [0.5, 0.0, wy * 185.0 + wx * 95.0];

  return buildMultiVolumePartMesh({
    name: 'scarf_knitted',
    bodySdf,
    aoScale: 0.94,
    volumes: [
      {
        label: 'wrap_inner',
        sdf: innerWrapSdf,
        bounds: [-0.49, 0.17, -0.49, 0.49, 0.65, 0.50],
        cellSize: 0.0056,
        targetTris: 1750,
        rimWeight: 6.0,
        classify: () => ({ sec: 0, acc: 0, mat: 0, pat: 0.5 }),
        knitUv: innerWrapKnitUv,
      },
      {
        label: 'wrap_outer',
        sdf: outerWrapSdf,
        bounds: [-0.50, 0.14, -0.50, 0.50, 0.63, 0.53],
        cellSize: 0.0056,
        targetTris: 1950,
        rimWeight: 6.5,
        classify: () => ({ sec: 0, acc: 0, mat: 0, pat: 0.5 }),
        knitUv: outerWrapKnitUv,
      },
      {
        label: 'tie_crossover',
        sdf: tieSdf,
        bounds: [-0.27, 0.12, 0.23, 0.00, 0.36, 0.50],
        cellSize: 0.0044,
        targetTris: 680,
        rimWeight: 5.5,
        classify: () => ({ sec: 0, acc: 0, mat: 0, pat: 0.5 }),
        knitUv: tieKnitUv,
      },
      {
        label: 'tail_long',
        sdf: tailLongSdf,
        bounds: [-0.26, 0.03, 0.18, -0.05, 0.26, 0.46],
        cellSize: 0.0044,
        targetTris: 880,
        rimWeight: 5.5,
        classify: () => ({ sec: 0, acc: 0, mat: 0, pat: 0.5 }),
        knitUv: tailLongKnitUv,
      },
      {
        label: 'tail_short',
        sdf: tailShortSdf,
        bounds: [-0.16, 0.07, 0.18, 0.04, 0.25, 0.44],
        cellSize: 0.0044,
        targetTris: 740,
        rimWeight: 5.5,
        classify: () => ({ sec: 0, acc: 0, mat: 0, pat: 0.5 }),
        knitUv: tailShortKnitUv,
      },
      {
        label: 'tail_stripes',
        sdf: stripesSdf,
        bounds: [-0.25, 0.05, 0.20, 0.03, 0.16, 0.42],
        cellSize: 0.0036,
        targetTris: 740,
        rimWeight: 5.0,
        aoScale: 0.58,
        classify: () => ({ sec: 1.0, acc: 0, mat: 0, pat: 0.5 }),
        knitUv: stripesKnitUv,
      },
      {
        label: 'tail_fringe',
        sdf: fringeSdf,
        bounds: [-0.25, 0.01, 0.19, 0.03, 0.12, 0.40],
        cellSize: 0.0036,
        targetTris: 860,
        rimWeight: 4.5,
        aoScale: 0.65,
        classify: () => ({ sec: 0, acc: 1.0, mat: 0, pat: 0.5 }),
        knitUv: fringeKnitUv,
      },
    ],
  });
}

// ---------------------------------------------------------------------------
// PART 4: Star Glasses (glasses_star.bin)
// ---------------------------------------------------------------------------

function sculptStarGlasses(field) {
  const { bodySdf, bodyAndEyesSdf, meta } = field;
  const clear = 0.006;

  const eyeX = 0.160, eyeY = 0.524, eyeZ = 0.388;
  const starR = 0.130, starRf = 0.640, tipRound = 0.015, frameR = 0.0138;

  const toStarL = makeInvTransform([-eyeX, eyeY, eyeZ], [-0.04, -0.25, 0.04]);
  const toStarR = makeInvTransform([eyeX, eyeY, eyeZ], [-0.04, 0.25, -0.04]);
  const starLToW = makeFwdTransform([-eyeX, eyeY, eyeZ], [-0.04, -0.25, 0.04]);
  const starRToW = makeFwdTransform([eyeX, eyeY, eyeZ], [-0.04, 0.25, -0.04]);

  const tipOuterR = starR + tipRound;
  const tipX = tipOuterR * 0.9511;
  const tipY = tipOuterR * 0.3090;
  const tipCurveZ = -0.013 * (tipX * tipX + tipY * tipY) / (tipOuterR * tipOuterR);

  const bL = starLToW(+tipX * 0.88, tipY * 0.72, tipCurveZ);
  const bR = starRToW(-tipX * 0.88, tipY * 0.72, tipCurveZ);
  const bridgePts = [], bridgeRad = [];
  for (let i = 0; i <= 6; i++) {
    const u = i / 6, k = u * 2 - 1;
    bridgePts.push([
      mix(bL[0], bR[0], u),
      mix(bL[1], bR[1], u) + 0.010 * (1.0 - k * k),
      mix(bL[2], bR[2], u) + 0.012 * (1.0 - k * k),
    ]);
    bridgeRad.push(frameR * 0.84);
  }

  const buildTemple = (side) => {
    const startW = side < 0
      ? starLToW(-tipX * 0.94, tipY * 0.92, tipCurveZ)
      : starRToW(+tipX * 0.94, tipY * 0.92, tipCurveZ);
    const pts = [startW], rads = [frameR * 0.90];
    const zStops = [0.27, 0.19, 0.10, 0.01, -0.08, -0.16];
    const yOffsets = [0.002, 0.003, 0.000, -0.008, -0.022, -0.042];
    for (let i = 0; i < zStops.length; i++) {
      const t = (i + 1) / zStops.length;
      const ty = startW[1] + yOffsets[i], tz = zStops[i];
      const rT = mix(frameR * 0.88, frameR * 0.78, t);
      const targetClear = clear + rT + 0.0012;
      const proj = projectToOffset(bodySdf, [side * 0.42, ty, tz], targetClear);
      const ang = atan2(proj[0], tz - meta.orbCenter[2]);
      const rSurf = findBodyRadialDist(bodySdf, meta.orbCenter[2], ty, ang);
      const rGoal = rSurf + targetClear;
      pts.push([sin(ang) * rGoal, ty, meta.orbCenter[2] + cos(ang) * rGoal]);
      rads.push(rT);
    }
    return { pts, rads };
  };

  const templeL = buildTemple(-1);
  const templeR = buildTemple(1);

  const evalStarFrame = (lx, ly, lz) => {
    const r2 = lx * lx + ly * ly;
    const zCurve = -0.013 * (r2 / (tipOuterR * tipOuterR));
    const dz = lz - zCurve;
    const d2d = abs(sdStar5(lx, ly, starR, starRf) - tipRound);
    return hypot(d2d, dz * 0.92) - frameR;
  };

  const glassesSdf = (wx, wy, wz) => {
    const [lxL, lyL, lzL] = toStarL(wx, wy, wz);
    const [lxR, lyR, lzR] = toStarR(wx, wy, wz);
    const dL = evalStarFrame(lxL, lyL, lzL);
    const dR = evalStarFrame(lxR, lyR, lzR);
    const dBridge = sdPolylineTube(wx, wy, wz, bridgePts, bridgeRad, false);
    const dTL = sdPolylineTube(wx, wy, wz, templeL.pts, templeL.rads, false);
    const dTR = sdPolylineTube(wx, wy, wz, templeR.pts, templeR.rads, false);
    let d = min(dL, dR);
    d = smin(d, dBridge, 0.007);
    d = smin(d, min(dTL, dTR), 0.007);
    return smax(d, clear - bodyAndEyesSdf(wx, wy, wz), 0.0035);
  };

  return buildMultiVolumePartMesh({
    name: 'glasses_star',
    bodySdf: bodyAndEyesSdf,
    aoScale: 0.72,
    volumes: [
      {
        label: 'frames',
        sdf: glassesSdf,
        bounds: [-0.45, 0.34, -0.21, 0.45, 0.72, 0.48],
        cellSize: 0.0052,
        targetTris: 5000,
        rimWeight: 6.0,
        classify: (wx, wy, wz, nx, ny, nz) => ({
          sec: wz > 0.30 && nz > 0.65 ? 0.14 : 0.0,
          acc: wz < -0.04 ? 0.35 : 0.0,
          mat: 4,
          pat: 0.5,
        }),
      },
    ],
  });
}

// ---------------------------------------------------------------------------
// PART 5: Beanie (hat_beanie.bin)
// Soft slouchy knit dome (Vol 1), fat tall folded ribbed cuff hugging the
// head smoothly with zero bottom dimples (Vol 2), fluffy round pom-pom (Vol 3).
// ---------------------------------------------------------------------------

function sculptBeanie(field) {
  const { bodySdf, meta } = field;
  const oc = meta.orbCenter;
  const toLocal = makeInvTransform(oc, [-0.18, 0.0, -0.05]);
  const toWorld = makeFwdTransform(oc, [-0.18, 0.0, -0.05]);
  const clear = 0.006;

  // Soft slouchy knit dome rising generously and slouching gently rearward
  const domeSdf = (wx, wy, wz) => {
    const dB = bodySdf(wx, wy, wz);
    const [lx, ly, lz] = toLocal(wx, wy, wz);
    const rXZ = hypot(lx, lz);
    const ang = atan2(lx, lz);

    const slouchT = smoothstep(0.24, 0.52, ly);
    const sz = lz + 0.072 * slouchT * slouchT;
    const rib = 0.0026 * cos(ang * 22.0) * smoothstep(0.05, 0.18, rXZ) * smoothstep(0.24, 0.32, ly);

    const dDome = sdEllipsoid(lx, ly, sz, 0, 0.112, 0.004, 0.396, 0.414, 0.392) + rib;
    const dShell = min(dDome, dB - (clear + 0.034 - rib));
    const dCut = smax(dShell, 0.250 - ly, 0.018);
    return smax(dCut, clear - dB, 0.008);
  };

  // Precompute smooth azimuthal head-hugging cuff profile (wraps cleanly OUTSIDE dome -> zero poke-through!)
  const N = 64;
  const cuffSamples = [];
  for (let i = 0; i < N; i++) {
    const ang = (i / N) * TAU;
    const c = cos(ang), s = sin(ang);
    const ly = 0.248 + 0.010 * c;
    let r = 0.42;
    for (let it = 0; it < 28; it++) {
      const [wx, wy, wz] = toWorld(s * r, ly, c * r);
      const d = bodySdf(wx, wy, wz);
      if (abs(d) < 1e-4) break;
      r -= d * 0.78;
    }
    cuffSamples.push({ r: r + clear + 0.036, y: ly });
  }

  const cuffSdf = (wx, wy, wz) => {
    const dB = bodySdf(wx, wy, wz);
    const [lx, ly, lz] = toLocal(wx, wy, wz);
    let ang = atan2(lx, lz);
    if (ang < 0) ang += TAU;
    const fIdx = (ang / TAU) * N;
    const i0 = Math.floor(fIdx) % N;
    const i1 = (i0 + 1) % N;
    const f = fIdx - Math.floor(fIdx);
    const rC = mix(cuffSamples[i0].r, cuffSamples[i1].r, f);
    const yC = mix(cuffSamples[i0].y, cuffSamples[i1].y, f);

    const rXZ = hypot(lx, lz);
    // Fat, tall folded cuff wrapping cleanly OUTSIDE the knit dome with plump rounded folds!
    const hr = 0.042;
    const hy = 0.056;
    const edgeR = 0.022;
    const dr = abs(rXZ - rC) - (hr - edgeR);
    const dy = abs(ly - yC) - (hy - edgeR);
    const rib = 0.0032 * cos(ang * 24.0) * smoothstep(0.0, 0.015, rXZ - (rC - 0.010));
    const dCuff = hypot(max(dr, 0), max(dy, 0)) + min(max(dr, dy), 0) - edgeR + rib;
    return smax(dCuff, clear - dB, 0.008);
  };

  // Fluffy round pom-pom perched on the slouchy crown peak
  const pomW = toWorld(0.0, 0.524, -0.068);
  const pomSdf = (wx, wy, wz) => {
    const dx = wx - pomW[0], dy = wy - pomW[1], dz = wz - pomW[2];
    const r = hypot(dx, dy, dz) || 1e-5;
    const nx = dx / r, ny = dy / r, nz = dz / r;
    const fluff = 0.0056 * (sin(nx * 13.0) * cos(ny * 12.0) + 0.65 * cos(nz * 14.0 + nx * 8.0));
    const dPom = r - (0.072 + fluff);
    return smax(dPom, clear - bodySdf(wx, wy, wz), 0.004);
  };

  return buildMultiVolumePartMesh({
    name: 'hat_beanie',
    bodySdf,
    aoScale: 0.96,
    volumes: [
      {
        label: 'dome',
        sdf: domeSdf,
        bounds: [-0.43, 0.62, -0.46, 0.43, 1.03, 0.42],
        cellSize: 0.0058,
        targetTris: 3100,
        rimWeight: 5.5,
        classify: (wx, wy, wz) => {
          const [lx, , lz] = toLocal(wx, wy, wz);
          return { sec: 0, acc: 0, mat: 0, pat: (atan2(lx, lz) / TAU + 1) % 1 };
        },
      },
      {
        label: 'cuff',
        sdf: cuffSdf,
        bounds: [-0.45, 0.57, -0.45, 0.45, 0.90, 0.45],
        cellSize: 0.0056,
        targetTris: 2200,
        rimWeight: 6.5,
        classify: (wx, wy, wz) => {
          const [lx, , lz] = toLocal(wx, wy, wz);
          return { sec: 1.0, acc: 0, mat: 0, pat: (atan2(lx, lz) / TAU + 1) % 1 };
        },
      },
      {
        label: 'pompom',
        sdf: pomSdf,
        bounds: [pomW[0] - 0.11, pomW[1] - 0.11, pomW[2] - 0.11, pomW[0] + 0.11, pomW[1] + 0.11, pomW[2] + 0.11],
        cellSize: 0.0045,
        targetTris: 950,
        rimWeight: 4.0,
        classify: () => ({ sec: 0, acc: 1.0, mat: 0, pat: 0.5 }),
      },
    ],
  });
}

// ---------------------------------------------------------------------------
// PART 6: Party Hat (hat_party.bin)
// Tall cheerful tilted cone sitting ON the head (not in it!), PROUD plump
// relief polka dots on the cone surface, continuous soft wavy ruffled frill
// collar at the base, and a small fluffy pom-pom on top (max.y <= 1.07).
// ---------------------------------------------------------------------------

function sculptPartyHat(field) {
  const { bodySdf } = field;
  const rot = [-0.07, 0.05, 0.22];
  const baseOrigin = [-0.022, 0.788, -0.004];
  const toLocal = makeInvTransform(baseOrigin, rot);
  const toWorld = makeFwdTransform(baseOrigin, rot);
  const clear = 0.0055;

  const coneH = 0.222;
  const rBase = 0.148;
  const rTop = 0.017;

  // Cone sits cleanly ON top of Drop's head (base carved to head contour, max.y ~1.064 <= 1.08)
  const coneSdf = (wx, wy, wz) => {
    const dB = bodySdf(wx, wy, wz);
    const [lx, ly, lz] = toLocal(wx, wy, wz);
    const dCone = sdRoundCone(lx, ly, lz, 0, 0.024, 0, 0, coneH, 0, rBase, rTop);
    const dSeated = smax(dCone, -0.012 - ly, 0.012);
    return smax(dSeated, clear - dB, 0.006);
  };

  // Place EVERY dot right on the exact analytical cone radius at height `ly` so upper & lower rings sit evenly!
  const dotSpecs = [];
  const addDotRing = (count, ly, angOff, rad) => {
    const tH = clamp((ly - 0.024) / (coneH - 0.024), 0, 1);
    const rApprox = mix(rBase, rTop, tH);
    for (let k = 0; k < count; k++) {
      const a = (k / count) * TAU + angOff;
      const seedW = toWorld(sin(a) * rApprox, ly, cos(a) * rApprox);
      const surfW = projectToOffset(coneSdf, seedW, 0.0);
      const [nx, ny, nz] = sdfGradient(coneSdf, surfW[0], surfW[1], surfW[2]);
      dotSpecs.push({
        cx: surfW[0] - nx * (rad * 0.34),
        cy: surfW[1] - ny * (rad * 0.34),
        cz: surfW[2] - nz * (rad * 0.34),
        rad,
      });
    }
  };
  addDotRing(7, 0.088, 0.22, 0.023);
  addDotRing(5, 0.152, 0.04, 0.021);

  const dotsSdf = (wx, wy, wz) => {
    const dB = bodySdf(wx, wy, wz);
    let best = 1e9;
    for (let i = 0; i < dotSpecs.length; i++) {
      const ds = dotSpecs[i];
      const d = hypot(wx - ds.cx, wy - ds.cy, wz - ds.cz) - ds.rad;
      if (d < best) best = d;
    }
    return smax(best, clear - dB, 0.003);
  };

  // Continuous soft ruffled tissue/yarn frill hugging the base rim of the cone on Drop's crown
  const NF = 64;
  const frillRing = [];
  for (let i = 0; i < NF; i++) {
    const a = (i / NF) * TAU;
    const seedW = toWorld(sin(a) * (rBase + 0.006), 0.036, cos(a) * (rBase + 0.006));
    const projW = projectToOffset(bodySdf, seedW, clear + 0.018);
    const [lx, ly, lz] = toLocal(projW[0], projW[1], projW[2]);
    frillRing.push({ r: hypot(lx, lz), y: ly });
  }
  const frillSdf = (wx, wy, wz) => {
    const dB = bodySdf(wx, wy, wz);
    const [lx, ly, lz] = toLocal(wx, wy, wz);
    let ang = atan2(lx, lz);
    if (ang < 0) ang += TAU;
    const fIdx = (ang / TAU) * NF;
    const i0 = Math.floor(fIdx) % NF, i1 = (i0 + 1) % NF;
    const f = fIdx - Math.floor(fIdx);
    // Gentle continuous accordion ruffle wave (11 soft pleats!)
    const ruffleR = 0.011 * sin(ang * 11.0);
    const ruffleY = 0.009 * cos(ang * 11.0);
    const rC = mix(frillRing[i0].r, frillRing[i1].r, f) + ruffleR;
    const yC = mix(frillRing[i0].y, frillRing[i1].y, f) + ruffleY;
    const rXZ = hypot(lx, lz);
    const dTube = hypot((rXZ - rC) * 0.92, (ly - yC) * 1.15) - 0.021;
    return smax(dTube, clear - dB, 0.004);
  };

  // Small fluffy pom-pom perched right on top of the cone
  const pomW = toWorld(0, coneH + 0.022, 0);
  const pomSdf = (wx, wy, wz) => {
    const dx = wx - pomW[0], dy = wy - pomW[1], dz = wz - pomW[2];
    const r = hypot(dx, dy, dz) || 1e-5;
    const fluff = 0.0034 * (sin((dx / r) * 12.0) * cos((dy / r) * 11.0) + 0.6 * cos((dz / r) * 13.0));
    return smax(r - (0.036 + fluff), clear - bodySdf(wx, wy, wz), 0.003);
  };

  return buildMultiVolumePartMesh({
    name: 'hat_party',
    bodySdf,
    aoScale: 0.90,
    volumes: [
      {
        label: 'cone',
        sdf: coneSdf,
        bounds: [-0.28, 0.74, -0.24, 0.22, 1.07, 0.24],
        cellSize: 0.0048,
        targetTris: 2200,
        rimWeight: 6.0,
        classify: () => ({ sec: 0, acc: 0, mat: 4, pat: 0.5 }),
      },
      {
        label: 'dots',
        sdf: dotsSdf,
        bounds: [-0.28, 0.78, -0.24, 0.22, 1.04, 0.24],
        cellSize: 0.0042,
        targetTris: 1650,
        rimWeight: 4.5,
        classify: () => ({ sec: 1.0, acc: 0, mat: 4, pat: 0.5 }),
      },
      {
        label: 'frill',
        sdf: frillSdf,
        bounds: [-0.28, 0.74, -0.24, 0.22, 0.92, 0.24],
        cellSize: 0.0044,
        targetTris: 1550,
        rimWeight: 5.5,
        classify: () => ({ sec: 1.0, acc: 0, mat: 0, pat: 0.5 }),
      },
      {
        label: 'pompom',
        sdf: pomSdf,
        bounds: [pomW[0] - 0.07, pomW[1] - 0.07, pomW[2] - 0.07, pomW[0] + 0.07, pomW[1] + 0.07, pomW[2] + 0.07],
        cellSize: 0.0038,
        targetTris: 580,
        rimWeight: 4.0,
        classify: () => ({ sec: 0, acc: 1.0, mat: 0, pat: 0.5 }),
      },
    ],
  });
}

// ---------------------------------------------------------------------------
// PART 7: Crown (hat_crown.bin)
// Thick rounded gleaming gold coronet ring with smooth bottom rim, 5 points
// with bright gold balls, and 5 rich glossy gems. Open center for Drop's tip!
// ---------------------------------------------------------------------------

function sculptCrown(field) {
  const { bodySdf } = field;
  const clear = 0.0055;
  const origin = [0.0, 0.802, -0.008];
  const rot = [-0.04, 0.0, 0.0];
  const toLocal = makeInvTransform(origin, rot);

  const nPts = 5;
  const baseR = 0.188;
  const flare = 0.036;
  const wallHalfT = 0.0175;

  const crownBandSdf = (wx, wy, wz) => {
    const dB = bodySdf(wx, wy, wz);
    const [lx, ly, lz] = toLocal(wx, wy, wz);
    const rXZ = hypot(lx, lz * 1.03);
    const ang = atan2(lx, lz);

    const wave = 0.5 + 0.5 * cos(ang * nPts);
    const peakH = 0.068 + 0.078 * pow(wave, 1.35);
    const tY = clamp(ly / 0.146, 0, 1);

    const ringR = baseR + flare * pow(tY, 1.15);
    const dRad = abs(rXZ - ringR) - wallHalfT;
    const dVert = max(0.008 - ly, ly - peakH);

    // Smooth thick rounded gold walls + clean rolled base band (zero bottom-rim wrinkle!)
    const dRing = hypot(max(dRad, 0), max(dVert, 0)) + min(max(dRad, dVert), 0) - 0.0095;
    const dBaseMold = hypot(rXZ - (baseR + 0.004), ly - 0.016) - 0.022;
    const dCrown = smin(dRing, dBaseMold, 0.008);
    return smax(dCrown, clear - dB, 0.005);
  };

  // Volume 2: 5 gleaming gold spheres perched right atop the 5 points
  const ballCentersL = [];
  for (let k = 0; k < nPts; k++) {
    const a = (k / nPts) * TAU;
    const rTop = baseR + flare + 0.002;
    ballCentersL.push([sin(a) * rTop, 0.158, cos(a) * rTop / 1.03]);
  }
  const ballsSdf = (wx, wy, wz) => {
    const [lx, ly, lz] = toLocal(wx, wy, wz);
    let best = 1e9;
    for (let k = 0; k < nPts; k++) {
      const c = ballCentersL[k];
      const d = hypot(lx - c[0], ly - c[1], lz - c[2]) - 0.024;
      if (d < best) best = d;
    }
    return smax(best, clear - bodySdf(wx, wy, wz), 0.003);
  };

  // Volume 3: 5 smooth plump cabochon ruby gems centered cleanly below each point
  const gemSpecs = [];
  for (let k = 0; k < nPts; k++) {
    const a = (k / nPts) * TAU;
    const rGem = baseR + flare * 0.24 + wallHalfT + 0.011;
    gemSpecs.push({
      a,
      cx: sin(a) * rGem,
      cy: 0.048,
      cz: cos(a) * rGem / 1.03,
      rx: k === 0 ? 0.027 : 0.023,
      ry: k === 0 ? 0.030 : 0.026,
      rz: 0.018,
    });
  }
  const gemsSdf = (wx, wy, wz) => {
    const [lx, ly, lz] = toLocal(wx, wy, wz);
    let best = 1e9;
    for (let k = 0; k < gemSpecs.length; k++) {
      const g = gemSpecs[k];
      const dx = lx - g.cx, dy = ly - g.cy, dz = lz - g.cz;
      const ca = cos(g.a), sa = sin(g.a);
      const u = dx * ca - dz * sa;
      const n = dx * sa + dz * ca;
      const d = sdEllipsoid(u, dy, n, 0, 0, 0, g.rx, g.ry, g.rz);
      if (d < best) best = d;
    }
    return smax(best, clear - bodySdf(wx, wy, wz), 0.003);
  };

  return buildMultiVolumePartMesh({
    name: 'hat_crown',
    bodySdf,
    aoScale: 0.72,
    volumes: [
      {
        label: 'gold_ring',
        sdf: crownBandSdf,
        bounds: [-0.27, 0.77, -0.27, 0.27, 1.00, 0.27],
        cellSize: 0.0046,
        targetTris: 3600,
        rimWeight: 6.5,
        classify: () => ({ sec: 0, acc: 0, mat: 3, pat: 0.5 }),
      },
      {
        label: 'tip_balls',
        sdf: ballsSdf,
        bounds: [-0.27, 0.91, -0.27, 0.27, 1.02, 0.27],
        cellSize: 0.0042,
        targetTris: 900,
        rimWeight: 4.0,
        classify: () => ({ sec: 1.0, acc: 0, mat: 3, pat: 0.5 }),
      },
      {
        label: 'gems',
        sdf: gemsSdf,
        bounds: [-0.28, 0.79, -0.28, 0.28, 0.91, 0.28],
        cellSize: 0.0040,
        targetTris: 950,
        rimWeight: 4.0,
        classify: () => ({ sec: 0, acc: 1.0, mat: 4, pat: 0.5 }),
      },
    ],
  });
}

// ---------------------------------------------------------------------------
// PART 8: Wizard Hat (hat_wizard.bin)
// Wide soft wavy brim, tall bent storybook crown with TWO clear folds
// (max.y <= 1.065), proud contrasting hat band wrapping strictly OUTSIDE the
// crown, and a chunky gold buckle + TWO crisp 5-point gold stars projected
// directly onto the exact outer surface so they shine proudly in relief!
// ---------------------------------------------------------------------------

function sculptWizardHat(field) {
  const { bodySdf, meta } = field;
  const oc = meta.orbCenter;
  const rot = [-0.11, 0.03, -0.04];
  const toLocal = makeInvTransform(oc, rot);
  const toWorld = makeFwdTransform(oc, rot);
  const clear = 0.006;

  // Spine of the bent wizard crown (6 smooth segments for speed; peak at world y ~1.060 <= 1.08!)
  const spinePts = [
    [0.000, 0.242,  0.000],
    [0.014, 0.340, -0.010],
    [0.056, 0.440, -0.026],
    [0.130, 0.514, -0.046],
    [0.215, 0.534, -0.058],
    [0.316, 0.460, -0.060],
  ];
  const spineRad = [0.248, 0.194, 0.136, 0.086, 0.048, 0.014];

  const fold1C = [0.058, 0.366, -0.010];
  const fold2C = [0.128, 0.454, -0.032];

  const wizardCrownLocal = (lx, ly, lz, dB) => {
    let dCrown = sdPolylineTube(lx, ly, lz, spinePts, spineRad, false);
    const f1Dy = (ly - fold1C[1]) + 0.20 * (lx - fold1C[0]);
    const f1Mask = exp(-pow(hypot(lx - fold1C[0], lz - fold1C[2]) / 0.22, 2.0));
    const f1Crease = exp(-(f1Dy * f1Dy) / 0.00024) * 0.022 * f1Mask;
    const f1Bulge = exp(-pow((f1Dy + 0.022) / 0.016, 2.0)) * 0.011 * f1Mask;

    const f2Dy = (ly - fold2C[1]) + 0.36 * (lx - fold2C[0]);
    const f2Mask = exp(-pow(hypot(lx - fold2C[0], lz - fold2C[2]) / 0.16, 2.0));
    const f2Crease = exp(-(f2Dy * f2Dy) / 0.00022) * 0.018 * f2Mask;
    const f2Bulge = exp(-pow((f2Dy + 0.018) / 0.014, 2.0)) * 0.009 * f2Mask;

    dCrown += f1Crease - f1Bulge + f2Crease - f2Bulge;
    dCrown = min(dCrown, dB - (clear + 0.036));
    return smax(dCrown, (0.242 - 0.020) - ly, 0.015);
  };

  const wizardBodySdf = (wx, wy, wz) => {
    const dB = bodySdf(wx, wy, wz);
    const [lx, ly, lz] = toLocal(wx, wy, wz);
    const rXZ = hypot(lx, lz * 1.03);
    const ang = atan2(lx, lz);

    // Wide soft wavy brim
    const brimBaseY = 0.242;
    const rInner = 0.210;
    const rOuter = 0.456;
    const uBrim = clamp((rXZ - 0.254) / (rOuter - 0.254), 0, 1);
    const u2 = uBrim * uBrim;
    const brimWave = (0.022 * cos(ang * 2.0 - 0.45) + 0.010 * sin(ang * 3.0 + 0.3) + 0.014 * cos(ang)) * u2;
    const brimSag = -0.014 * u2 + 0.015 * pow(smoothstep(0.65, 1.0, uBrim), 1.4);
    const brimY = brimBaseY + brimWave + brimSag;
    const dBrimRad = max(rXZ - rOuter, rInner - rXZ);
    const dBrimVert = abs(ly - brimY) - 0.0020;
    const dBrim = hypot(max(dBrimRad, 0), max(dBrimVert, 0)) + min(max(dBrimRad, dBrimVert), 0) - 0.0155;

    const dCrown = wizardCrownLocal(lx, ly, lz, dB);
    const hat = smin(dCrown, dBrim, 0.018);
    return smax(hat, clear - dB, 0.008);
  };

  // Volume 2: Exact crown-offset hat band (uniform smooth thickness all around, zero wavy shading!)
  const bandSdf = (wx, wy, wz) => {
    const dB = bodySdf(wx, wy, wz);
    const [lx, ly, lz] = toLocal(wx, wy, wz);
    const dCrown = wizardCrownLocal(lx, ly, lz, dB);
    const dShell = max(dCrown - 0.017, -(dCrown + 0.014));
    const dVert = max(0.274 - ly, ly - 0.342);
    const dBand = hypot(max(dShell, 0), max(dVert, 0)) + min(max(dShell, dVert), 0) - 0.005;
    return smax(dBand, clear - dB, 0.005);
  };

  // Volume 3: Full gold buckle centered on the band + TWO crisp 5-point stars cleanly above the band!
  const buckleFrame = makeSurfaceFrame(bandSdf, toWorld(0.012, 0.310, 0.36), 0.008);
  const star1Frame = makeSurfaceFrame(wizardBodySdf, toWorld(-0.072, 0.422, 0.26), 0.005);
  const star2Frame = makeSurfaceFrame(wizardBodySdf, toWorld(0.088, 0.472, 0.20), 0.005);

  const goldTrimSdf = (wx, wy, wz) => {
    const dB = bodySdf(wx, wy, wz);

    // Chunky rounded rectangular gold buckle frame + center prong sitting proudly on the band
    const [bx, by, bz] = buckleFrame.toLocal(wx, wy, wz);
    const dOuter = sdBox(bx, by, bz, 0.044, 0.036, 0.008) - 0.008;
    const dHole = sdBox(bx, by, bz, 0.022, 0.016, 0.035) - 0.004;
    const dFrame = smax(dOuter, -dHole, 0.003);
    const dPin = sdCapsule(bx, by, bz, -0.024, 0, 0.004, 0.024, 0, 0.004, 0.0055);
    const dBuckle = smin(dFrame, dPin, 0.003);

    // Two crisp 5-point gold stars in clear relief on the front of the bent crown!
    const [s1x, s1y, s1z] = star1Frame.toLocal(wx, wy, wz);
    const dS1_2d = sdStar5(s1x, s1y, 0.042, 0.48) - 0.003;
    const dS1 = hypot(max(dS1_2d, 0), max(abs(s1z) - 0.007, 0)) + min(max(dS1_2d, abs(s1z) - 0.007), 0) - 0.005;

    const [s2x, s2y, s2z] = star2Frame.toLocal(wx, wy, wz);
    const dS2_2d = sdStar5(s2x, s2y, 0.032, 0.48) - 0.003;
    const dS2 = hypot(max(dS2_2d, 0), max(abs(s2z) - 0.006, 0)) + min(max(dS2_2d, abs(s2z) - 0.006), 0) - 0.0045;

    const dAll = min(dBuckle, min(dS1, dS2));
    return smax(dAll, clear - dB, 0.003);
  };

  return buildMultiVolumePartMesh({
    name: 'hat_wizard',
    bodySdf,
    aoScale: 0.90,
    volumes: [
      {
        label: 'brim_crown',
        sdf: wizardBodySdf,
        bounds: [-0.52, 0.60, -0.53, 0.52, 1.09, 0.51],
        cellSize: 0.0060,
        targetTris: 4300,
        rimWeight: 6.5,
        classify: (wx, wy, wz) => {
          const [lx, , lz] = toLocal(wx, wy, wz);
          return { sec: 0, acc: 0, mat: 1, pat: (atan2(lx, lz) / TAU + 1) % 1 };
        },
      },
      {
        label: 'band',
        sdf: bandSdf,
        bounds: [-0.42, 0.64, -0.42, 0.42, 0.90, 0.42],
        cellSize: 0.0050,
        targetTris: 1000,
        rimWeight: 5.5,
        classify: () => ({ sec: 1.0, acc: 0, mat: 1, pat: 0.5 }),
      },
      {
        label: 'buckle_stars',
        sdf: goldTrimSdf,
        bounds: [-0.26, 0.66, -0.04, 0.30, 1.03, 0.46],
        cellSize: 0.0042,
        targetTris: 1500,
        rimWeight: 5.5,
        classify: () => ({ sec: 0, acc: 1.0, mat: 3, pat: 0.5 }),
      },
    ],
  });
}

// ---------------------------------------------------------------------------
// PART 9: Flower (hat_flower.bin)
// One BIG simple cheerful blossom with 5 plump petals, a warm golden domed
// centre, and one plump green leaf tucked beside Drop's tip like a hairpin,
// angled slightly forward so its cheerful face shows cleanly from home view!
// ---------------------------------------------------------------------------

function sculptFlower(field) {
  const { bodySdf } = field;
  const clear = 0.0055;

  // Tucked cleanly beside Drop's tip on the viewer's left-front upper crown
  const seedPos = [-0.205, 0.772, 0.210];
  const centerW = projectToOffset(bodySdf, seedPos, clear + 0.028);
  const [gnx0, gny0, gnz0] = sdfGradient(bodySdf, centerW[0], centerW[1], centerW[2]);
  // Nudge normal slightly forward (+Z) so the blossom faces the home camera cheerfully!
  let gnx = gnx0 * 0.90, gny = gny0 * 0.88, gnz = gnz0 + 0.28;
  const gl = hypot(gnx, gny, gnz) || 1;
  gnx /= gl; gny /= gl; gnz /= gl;

  let ux = 1, uy = 0, uz = 0;
  const du = ux * gnx + uy * gny + uz * gnz;
  ux -= du * gnx; uy -= du * gny; uz -= du * gnz;
  const ul = hypot(ux, uy, uz) || 1;
  ux /= ul; uy /= ul; uz /= ul;
  const vx = gny * uz - gnz * uy;
  const vy = gnz * ux - gnx * uz;
  const vz = gnx * uy - gny * ux;

  const toLocal = (wx, wy, wz) => {
    const dx = wx - centerW[0], dy = wy - centerW[1], dz = wz - centerW[2];
    return [
      dx * ux + dy * uy + dz * uz,
      dx * vx + dy * vy + dz * vz,
      dx * gnx + dy * gny + dz * gnz,
    ];
  };

  // Volume 1: 5 big plump rounded petals (~15% fuller, bold cheerful toy proportions!)
  const petalsSdf = (wx, wy, wz) => {
    const dB = bodySdf(wx, wy, wz);
    const [lx, ly, lz] = toLocal(wx, wy, wz);
    const r2 = lx * lx + ly * ly;
    const zCup = lz + 0.36 * r2;
    let best = 1e9;
    const nPetals = 5;
    for (let k = 0; k < nPetals; k++) {
      const a = (k / nPetals) * TAU + 0.32;
      const ca = cos(a), sa = sin(a);
      const pu = lx * ca + ly * sa;
      const pv = -lx * sa + ly * ca;
      const dPet = sdEllipsoid(pu - 0.098, pv, zCup - 0.008, 0, 0, 0, 0.080, 0.068, 0.028);
      best = smin(best, dPet, 0.011);
    }
    return smax(best, clear - dB, 0.005);
  };

  // Volume 2: Plump warm golden domed centre
  const centerSdf = (wx, wy, wz) => {
    const [lx, ly, lz] = toLocal(wx, wy, wz);
    const dDome = sdEllipsoid(lx, ly, lz - 0.020, 0, 0, 0, 0.070, 0.070, 0.048);
    return smax(dDome, clear - bodySdf(wx, wy, wz), 0.004);
  };

  // Volume 3: One big simple plump green leaf peeking out beside the petals
  const leafSdf = (wx, wy, wz) => {
    const dB = bodySdf(wx, wy, wz);
    const [lx, ly, lz] = toLocal(wx, wy, wz);
    const r2 = lx * lx + ly * ly;
    const zCup = lz + 0.44 * r2;
    const a = -2.30;
    const ca = cos(a), sa = sin(a);
    const pu = lx * ca + ly * sa;
    const pv = -lx * sa + ly * ca;
    const widthScale = clamp(1.0 - 0.36 * smoothstep(0.12, 0.23, pu), 0.45, 1.0);
    const dLeaf = sdEllipsoid(pu - 0.148, pv / widthScale, zCup + 0.012, 0, 0, 0, 0.100, 0.056, 0.020);
    return smax(dLeaf, clear - dB, 0.005);
  };

  const bBox = [
    centerW[0] - 0.30, centerW[1] - 0.28, centerW[2] - 0.26,
    centerW[0] + 0.26, centerW[1] + 0.26, centerW[2] + 0.26,
  ];

  return buildMultiVolumePartMesh({
    name: 'hat_flower',
    bodySdf,
    aoScale: 0.88,
    volumes: [
      {
        label: 'petals',
        sdf: petalsSdf,
        bounds: bBox,
        cellSize: 0.0046,
        targetTris: 2800,
        rimWeight: 5.5,
        classify: () => ({ sec: 0, acc: 0, mat: 4, pat: 0.5 }),
      },
      {
        label: 'center',
        sdf: centerSdf,
        bounds: [
          centerW[0] - 0.13, centerW[1] - 0.13, centerW[2] - 0.13,
          centerW[0] + 0.13, centerW[1] + 0.13, centerW[2] + 0.13,
        ],
        cellSize: 0.0040,
        targetTris: 750,
        rimWeight: 4.0,
        classify: () => ({ sec: 0, acc: 1.0, mat: 1, pat: 0.5 }),
      },
      {
        label: 'leaf',
        sdf: leafSdf,
        bounds: bBox,
        cellSize: 0.0045,
        targetTris: 900,
        rimWeight: 5.5,
        classify: () => ({ sec: 1.0, acc: 0, mat: 4, pat: 0.5 }),
      },
    ],
  });
}

// ---------------------------------------------------------------------------
// PART 10: Headphones (hat_headphones.bin)
// Fast O(1) analytical elliptical headband arch following the head just
// outside the tip, plump round padded cups at eye height, soft pillow
// cushions hugging the glass, and bright brushed metallic medallions!
// ---------------------------------------------------------------------------

function sculptHeadphones(field) {
  const { bodySdf, meta } = field;
  const clear = 0.0055;

  const cupY = 0.525;
  const cupZ = -0.012;
  const rSide = findBodyRadialDist(bodySdf, meta.orbCenter[2], cupY, PI * 0.5);
  const cupInX = rSide + clear; // ~0.410
  const archRx = cupInX + 0.070;
  const archRy = 0.510;

  // Fast analytical O(1) elliptical strap arch (15x faster than 48-segment polyline!)
  const sdHeadbandArch = (wx, wy, wz) => {
    const dy = wy - cupY;
    // Angle around ellipse: 0 = right cup, PI/2 = top center, PI = left cup
    const ang = clamp(atan2(dy / archRy, wx / archRx), -0.03, PI + 0.03);
    const ca = cos(ang), sa = sin(ang);
    const cx = ca * archRx;
    const cy = cupY + sa * archRy;
    const cz = cupZ - 0.022 * max(sa, 0);
    // Outward normal of the ellipse in XY
    let nx = ca / archRx, ny = sa / archRy;
    const nl = hypot(nx, ny) || 1;
    nx /= nl; ny /= nl;
    const dx = wx - cx, dyy = wy - cy, dz = wz - cz;
    const dRad = abs(dx * nx + dyy * ny);
    const dTan = abs(-dx * ny + dyy * nx);
    // Strap thickness (radial) & width (Z): sleek thick band widening slightly over the crown
    const thickR = mix(0.021, 0.028, pow(max(sa, 0), 0.7));
    const halfW = mix(0.028, 0.038, pow(max(sa, 0), 0.6));
    const edgeR = 0.014;
    const qR = dRad - max(thickR - edgeR, 0.002);
    const qZ = abs(dz) - max(halfW - edgeR, 0.004);
    const dCross = hypot(max(qR, 0), max(qZ, 0)) + min(max(qR, qZ), 0) - edgeR;
    return hypot(max(dCross, 0), dTan) + min(dCross, 0);
  };

  // Volume 1: Smooth thick headband + outer round ear-cup dome shells
  const bandAndCupsSdf = (wx, wy, wz) => {
    const dB = bodySdf(wx, wy, wz);
    const dBand = sdHeadbandArch(wx, wy, wz);

    const ax = abs(wx);
    const cupOuterX = cupInX + 0.048;
    const dyC = wy - cupY, dzC = wz - cupZ;
    const dCup = sdEllipsoid(ax - cupOuterX, dyC, dzC, 0, 0, 0, 0.056, 0.108, 0.104);
    const dYoke = sdCapsule(ax, wy, wz, archRx - 0.004, cupY + 0.092, cupZ - 0.004, cupOuterX + 0.014, cupY + 0.015, cupZ, 0.023);

    const dShell = smin(smin(dBand, dCup, 0.010), dYoke, 0.010);
    return smax(dShell, clear - dB, 0.005);
  };

  // Volume 2: Plump soft pillowy ear cushions pressed right against Drop's glass head!
  const cushionsSdf = (wx, wy, wz) => {
    const dB = bodySdf(wx, wy, wz);
    const ax = abs(wx);
    const dyC = wy - cupY, dzC = wz - cupZ;
    const rYZ = hypot(dyC, dzC);
    const ringR = 0.080;
    const tubeR = 0.037;
    const cushionX = cupInX + 0.016 - 0.012 * clamp(rYZ / 0.11, 0, 1);
    const dTorus = hypot(rYZ - ringR, (ax - cushionX) * 1.08) - tubeR;
    const dBaffle = sdEllipsoid(ax - (cupInX + 0.024), dyC, dzC, 0, 0, 0, 0.024, 0.086, 0.084);
    const dCush = smin(dTorus, dBaffle, 0.012);
    return smax(dCush, clear - dB, 0.004);
  };

  // Volume 3: Metallic circular trim medallions + subtle metallic accent rings on outer cups
  const trimSdf = (wx, wy, wz) => {
    const ax = abs(wx);
    const cupOuterX = cupInX + 0.048;
    const dyC = wy - cupY, dzC = wz - cupZ;
    const dDisk = sdEllipsoid(ax - (cupOuterX + 0.046), dyC, dzC, 0, 0, 0, 0.016, 0.062, 0.060);
    return smax(dDisk, clear - bodySdf(wx, wy, wz), 0.003);
  };

  return buildMultiVolumePartMesh({
    name: 'hat_headphones',
    bodySdf,
    aoScale: 0.88,
    volumes: [
      {
        label: 'band_cups',
        sdf: bandAndCupsSdf,
        bounds: [-0.56, 0.38, -0.18, 0.56, 1.095, 0.16],
        cellSize: 0.0058,
        targetTris: 3400,
        rimWeight: 6.0,
        classify: () => ({ sec: 0, acc: 0, mat: 4, pat: 0.5 }),
      },
      {
        label: 'cushions',
        sdf: cushionsSdf,
        bounds: [-0.51, 0.38, -0.16, 0.51, 0.68, 0.14],
        cellSize: 0.0048,
        targetTris: 1800,
        rimWeight: 5.0,
        classify: () => ({ sec: 1.0, acc: 0, mat: 1, pat: 0.5 }),
      },
      {
        label: 'trim',
        sdf: trimSdf,
        bounds: [-0.55, 0.44, -0.10, 0.55, 0.61, 0.08],
        cellSize: 0.0042,
        targetTris: 750,
        rimWeight: 4.5,
        classify: () => ({ sec: 0, acc: 1.0, mat: 3, pat: 0.5 }),
      },
    ],
  });
}

// ---------------------------------------------------------------------------
// Shared 2D Shapes & Temple Builder for the Four Remaining Glasses
// ---------------------------------------------------------------------------

/** Exact 2D symmetric rounded trapezoid SDF (wider at top when hwTop > hwBot). */
function sdTrapezoid2D(px, py, hwTop, hwBot, hh, rCorner) {
  const x = abs(px);
  const ht = max(hwTop - rCorner, 0.002);
  const hb = max(hwBot - rCorner, 0.002);
  const h = max(hh - rCorner, 0.002);

  // Distance to the 3 half-segments of the symmetric trapezoid: top, bottom, slanted side
  const dxTop = max(x - ht, 0), dyTop = py - h;
  const dTop2 = dxTop * dxTop + dyTop * dyTop;
  const dxBot = max(x - hb, 0), dyBot = py + h;
  const dBot2 = dxBot * dxBot + dyBot * dyBot;

  const ex = ht - hb, ey = 2.0 * h;
  const wx = x - hb, wy = py + h;
  const t = clamp((wx * ex + wy * ey) / (ex * ex + ey * ey), 0, 1);
  const sx = wx - ex * t, sy = wy - ey * t;
  const dSide2 = sx * sx + sy * sy;

  const minD = sqrt(min(dSide2, min(dTop2, dBot2)));
  const xEdge = mix(hb, ht, clamp((py + h) / (2.0 * h), 0, 1));
  const inside = abs(py) <= h && x <= xEdge;
  return (inside ? -minD : minD) - rCorner;
}

/** Exact 2D Inigo Quilez heart SDF: bottom point (0,0), top notch (0,1), lobes peak ~1.104. */
function sdHeart2D(px, py) {
  const x = abs(px);
  if (py + x > 1.0) {
    return hypot(x - 0.25, py - 0.75) - 0.35355339059327376;
  }
  const t = 0.5 * max(x + py, 0.0);
  const d1 = x * x + (py - 1.0) * (py - 1.0);
  const d2 = (x - t) * (x - t) + (py - t) * (py - t);
  return sqrt(min(d1, d2)) * sign(x - py);
}

/** Shared body-hugging temple builder matching glasses_star finish & clearance. */
function buildGlassesTemple(bodySdf, meta, startW, side, rStart, rEnd, clear) {
  const pts = [startW];
  const rads = [rStart];
  const zStops = [0.27, 0.19, 0.10, 0.01, -0.08, -0.15];
  const yOffsets = [0.008, 0.014, 0.015, 0.009, -0.004, -0.022];
  for (let i = 0; i < zStops.length; i++) {
    const t = (i + 1) / zStops.length;
    const ty = startW[1] + yOffsets[i];
    const tz = zStops[i];
    const rT = mix(rStart * 0.96, rEnd, t);
    const targetClear = clear + rT + 0.0014;
    const proj = projectToOffset(bodySdf, [side * 0.42, ty, tz], targetClear);
    const ang = atan2(proj[0], tz - meta.orbCenter[2]);
    const rSurf = findBodyRadialDist(bodySdf, meta.orbCenter[2], ty, ang);
    const rGoal = rSurf + targetClear;
    pts.push([sin(ang) * rGoal, ty, meta.orbCenter[2] + cos(ang) * rGoal]);
    rads.push(rT);
  }
  return { pts, rads };
}

// ---------------------------------------------------------------------------
// PART 11: Round Glasses (glasses_round.bin)
// Slim, even, true circles framing each eye, like the star pair in finish.
// ---------------------------------------------------------------------------

function sculptRoundGlasses(field) {
  const { bodySdf, bodyAndEyesSdf, meta } = field;
  const clear = 0.006;

  const eyeX = 0.152, eyeY = 0.525, eyeZ = 0.391;
  const ringR = 0.116, frameR = 0.0112;

  const toL = makeInvTransform([-eyeX, eyeY, eyeZ], [-0.04, -0.25, 0.0]);
  const toR = makeInvTransform([eyeX, eyeY, eyeZ], [-0.04, 0.25, 0.0]);
  const lToW = makeFwdTransform([-eyeX, eyeY, eyeZ], [-0.04, -0.25, 0.0]);
  const rToW = makeFwdTransform([eyeX, eyeY, eyeZ], [-0.04, 0.25, 0.0]);

  const zCurveAt = (lx, ly) => -0.013 * ((lx * lx + ly * ly) / (ringR * ringR));

  const bAng = 0.18;
  const bxL = ringR * cos(bAng), byL = ringR * sin(bAng);
  const bL = lToW(+bxL, byL, zCurveAt(bxL, byL));
  const bR = rToW(-bxL, byL, zCurveAt(-bxL, byL));
  const bridgePts = [], bridgeRad = [];
  for (let i = 0; i <= 6; i++) {
    const u = i / 6, k = u * 2 - 1;
    bridgePts.push([
      mix(bL[0], bR[0], u),
      mix(bL[1], bR[1], u) + 0.013 * (1.0 - k * k),
      mix(bL[2], bR[2], u) + 0.011 * (1.0 - k * k),
    ]);
    bridgeRad.push(frameR * 0.86);
  }

  const tAng = 0.40;
  const tx = ringR * cos(tAng), ty = ringR * sin(tAng);
  const startL = lToW(-tx, ty, zCurveAt(-tx, ty));
  const startR = rToW(+tx, ty, zCurveAt(+tx, ty));
  const templeL = buildGlassesTemple(bodySdf, meta, startL, -1, frameR * 0.90, frameR * 0.74, clear);
  const templeR = buildGlassesTemple(bodySdf, meta, startR, 1, frameR * 0.90, frameR * 0.74, clear);

  const evalCircleFrame = (lx, ly, lz) => {
    const r = hypot(lx, ly);
    const dz = lz - zCurveAt(lx, ly);
    return hypot(abs(r - ringR), dz * 0.95) - frameR;
  };

  const frontSdf = (wx, wy, wz) => {
    let d = 1e9;
    if (wx < 0.06) {
      const [lxL, lyL, lzL] = toL(wx, wy, wz);
      d = min(d, evalCircleFrame(lxL, lyL, lzL));
    }
    if (wx > -0.06) {
      const [lxR, lyR, lzR] = toR(wx, wy, wz);
      d = min(d, evalCircleFrame(lxR, lyR, lzR));
    }
    if (abs(wx) < 0.12) {
      d = smin(d, sdPolylineTube(wx, wy, wz, bridgePts, bridgeRad, false), 0.005);
    }
    return smax(d, clear - bodyAndEyesSdf(wx, wy, wz), 0.003);
  };

  const templesSdf = (wx, wy, wz) => {
    const d = wx < 0
      ? sdPolylineTube(wx, wy, wz, templeL.pts, templeL.rads, false)
      : sdPolylineTube(wx, wy, wz, templeR.pts, templeR.rads, false);
    return smax(d, clear - bodyAndEyesSdf(wx, wy, wz), 0.003);
  };

  return buildMultiVolumePartMesh({
    name: 'glasses_round',
    bodySdf: bodyAndEyesSdf,
    aoScale: 0.70,
    volumes: [
      {
        label: 'front',
        sdf: frontSdf,
        bounds: [-0.34, 0.37, 0.25, 0.34, 0.68, 0.47],
        cellSize: 0.0044,
        targetTris: 3400,
        rimWeight: 6.5,
        classify: (wx, wy, wz, nx, ny, nz) => ({
          sec: nz > 0.65 ? 0.18 : 0.0,
          acc: 0.0,
          mat: 4,
          pat: 0.5,
        }),
      },
      {
        label: 'temples',
        sdf: templesSdf,
        bounds: [-0.45, 0.48, -0.20, 0.45, 0.63, 0.40],
        cellSize: 0.0054,
        targetTris: 1400,
        rimWeight: 5.0,
        classify: (wx, wy, wz) => ({
          sec: 0.0,
          acc: wz < -0.04 ? 0.30 : 0.0,
          mat: 4,
          pat: 0.5,
        }),
      },
    ],
  });
}

// ---------------------------------------------------------------------------
// PART 12: Square Glasses (glasses_square.bin)
// Thick rounded-square acetate, a little wider at the top.
// ---------------------------------------------------------------------------

function sculptSquareGlasses(field) {
  const { bodySdf, bodyAndEyesSdf, meta } = field;
  const clear = 0.006;

  const eyeX = 0.151, eyeY = 0.527, eyeZ = 0.394;
  const hwTop = 0.135, hwBot = 0.112, hh = 0.107, rCorn = 0.030;
  const rimW = 0.0132, rimD = 0.0124;

  const toL = makeInvTransform([-eyeX, eyeY, eyeZ], [-0.04, -0.25, 0.0]);
  const toR = makeInvTransform([eyeX, eyeY, eyeZ], [-0.04, 0.25, 0.0]);
  const lToW = makeFwdTransform([-eyeX, eyeY, eyeZ], [-0.04, -0.25, 0.0]);
  const rToW = makeFwdTransform([eyeX, eyeY, eyeZ], [-0.04, 0.25, 0.0]);

  const zCurveAt = (lx, ly) => -0.014 * ((lx * lx + ly * ly) / (0.128 * 0.128));

  const bL = lToW(+0.118, 0.042, zCurveAt(0.118, 0.042));
  const bR = rToW(-0.118, 0.042, zCurveAt(-0.118, 0.042));
  const bridgePts = [], bridgeRad = [];
  for (let i = 0; i <= 6; i++) {
    const u = i / 6, k = u * 2 - 1;
    bridgePts.push([
      mix(bL[0], bR[0], u),
      mix(bL[1], bR[1], u) + 0.008 * (1.0 - k * k),
      mix(bL[2], bR[2], u) + 0.010 * (1.0 - k * k),
    ]);
    bridgeRad.push(0.0138);
  }

  const startL = lToW(-0.123, 0.056, zCurveAt(-0.123, 0.056));
  const startR = rToW(+0.123, 0.056, zCurveAt(+0.123, 0.056));
  const templeL = buildGlassesTemple(bodySdf, meta, startL, -1, 0.0140, 0.0105, clear);
  const templeR = buildGlassesTemple(bodySdf, meta, startR, 1, 0.0140, 0.0105, clear);

  const evalSquareFrame = (lx, ly, lz) => {
    const d2d = sdTrapezoid2D(lx, ly, hwTop, hwBot, hh, rCorn);
    const browBoost = 0.0056 * smoothstep(-0.02, 0.06, ly);
    const qW = abs(d2d) - (rimW * 0.42 + browBoost);
    const qD = abs(lz - zCurveAt(lx, ly)) - (rimD * 0.50);
    const bevel = 0.0068;
    return hypot(max(qW, 0), max(qD, 0)) + min(max(qW, qD), 0) - bevel;
  };

  const frontSdf = (wx, wy, wz) => {
    let d = 1e9;
    if (wx < 0.06) {
      const [lxL, lyL, lzL] = toL(wx, wy, wz);
      d = min(d, evalSquareFrame(lxL, lyL, lzL));
    }
    if (wx > -0.06) {
      const [lxR, lyR, lzR] = toR(wx, wy, wz);
      d = min(d, evalSquareFrame(lxR, lyR, lzR));
    }
    if (abs(wx) < 0.13) {
      d = smin(d, sdPolylineTube(wx, wy, wz, bridgePts, bridgeRad, false), 0.006);
    }
    return smax(d, clear - bodyAndEyesSdf(wx, wy, wz), 0.003);
  };

  const templesSdf = (wx, wy, wz) => {
    const d = wx < 0
      ? sdPolylineTube(wx, wy, wz, templeL.pts, templeL.rads, false)
      : sdPolylineTube(wx, wy, wz, templeR.pts, templeR.rads, false);
    return smax(d, clear - bodyAndEyesSdf(wx, wy, wz), 0.003);
  };

  return buildMultiVolumePartMesh({
    name: 'glasses_square',
    bodySdf: bodyAndEyesSdf,
    aoScale: 0.68,
    volumes: [
      {
        label: 'front',
        sdf: frontSdf,
        bounds: [-0.36, 0.37, 0.24, 0.36, 0.69, 0.48],
        cellSize: 0.0044,
        targetTris: 3600,
        rimWeight: 6.5,
        classify: (wx, wy, wz, nx, ny, nz) => ({
          sec: ny > 0.35 ? 0.20 : (nz > 0.6 ? 0.10 : 0.0),
          acc: 0.0,
          mat: 4,
          pat: 0.5,
        }),
      },
      {
        label: 'temples',
        sdf: templesSdf,
        bounds: [-0.46, 0.49, -0.20, 0.46, 0.65, 0.40],
        cellSize: 0.0054,
        targetTris: 1400,
        rimWeight: 5.0,
        classify: (wx, wy, wz) => ({
          sec: 0.0,
          acc: wz < -0.04 ? 0.28 : 0.0,
          mat: 4,
          pat: 0.5,
        }),
      },
    ],
  });
}

// ---------------------------------------------------------------------------
// PART 13: Sunglasses (glasses_sunglasses.bin)
// Classic Wayfarer shape with real dark translucent lenses (mat=5, separate
// watertight volume in the same single draw), NO gold bar, eyes & happy eyes
// faintly readable through them in every state.
// ---------------------------------------------------------------------------

function sculptSunglasses(field) {
  const { bodySdf, bodyAndEyesSdf, meta } = field;
  const clear = 0.006;

  const eyeX = 0.152, eyeY = 0.527, eyeZ = 0.395;
  const hwTop = 0.136, hwBot = 0.113, hh = 0.107, rCorn = 0.030;
  const rimW = 0.0132, rimD = 0.0124;

  const toL = makeInvTransform([-eyeX, eyeY, eyeZ], [-0.04, -0.25, 0.032]);
  const toR = makeInvTransform([eyeX, eyeY, eyeZ], [-0.04, 0.25, -0.032]);
  const lToW = makeFwdTransform([-eyeX, eyeY, eyeZ], [-0.04, -0.25, 0.032]);
  const rToW = makeFwdTransform([eyeX, eyeY, eyeZ], [-0.04, 0.25, -0.032]);

  const zCurveAt = (lx, ly) => -0.015 * ((lx * lx + ly * ly) / (0.132 * 0.132));

  // Single classic keyhole bridge — NO gold bar!
  const bL = lToW(+0.120, 0.046, zCurveAt(0.120, 0.046));
  const bR = rToW(-0.120, 0.046, zCurveAt(-0.120, 0.046));
  const bridgePts = [], bridgeRad = [];
  for (let i = 0; i <= 6; i++) {
    const u = i / 6, k = u * 2 - 1;
    bridgePts.push([
      mix(bL[0], bR[0], u),
      mix(bL[1], bR[1], u) + 0.008 * (1.0 - k * k),
      mix(bL[2], bR[2], u) + 0.010 * (1.0 - k * k),
    ]);
    bridgeRad.push(0.0144);
  }

  const startL = lToW(-0.128, 0.058, zCurveAt(-0.128, 0.058));
  const startR = rToW(+0.128, 0.058, zCurveAt(+0.128, 0.058));
  const templeL = buildGlassesTemple(bodySdf, meta, startL, -1, 0.0142, 0.0105, clear);
  const templeR = buildGlassesTemple(bodySdf, meta, startR, 1, 0.0142, 0.0105, clear);

  // Classic Wayfarer 2D contour with clean upper-outer wing flare
  const evalSun2D = (lx, ly, side) => {
    const wing = 0.011 * smoothstep(0.01, 0.085, ly) * smoothstep(0.02, 0.115, lx * side);
    return sdTrapezoid2D(lx - side * wing, ly, hwTop, hwBot, hh, rCorn);
  };

  const evalSunFrame = (lx, ly, lz, side) => {
    const d2d = evalSun2D(lx, ly, side);
    const browBoost = 0.0056 * smoothstep(-0.02, 0.06, ly);
    const qW = abs(d2d) - (rimW * 0.42 + browBoost);
    const qD = abs(lz - zCurveAt(lx, ly)) - (rimD * 0.50);
    const bevel = 0.0068;
    return hypot(max(qW, 0), max(qD, 0)) + min(max(qW, qD), 0) - bevel;
  };

  const frontSdf = (wx, wy, wz) => {
    let d = 1e9;
    if (wx < 0.06) {
      const [lxL, lyL, lzL] = toL(wx, wy, wz);
      d = min(d, evalSunFrame(lxL, lyL, lzL, -1));
    }
    if (wx > -0.06) {
      const [lxR, lyR, lzR] = toR(wx, wy, wz);
      d = min(d, evalSunFrame(lxR, lyR, lzR, 1));
    }
    if (abs(wx) < 0.13) {
      d = smin(d, sdPolylineTube(wx, wy, wz, bridgePts, bridgeRad, false), 0.006);
    }
    return smax(d, clear - bodyAndEyesSdf(wx, wy, wz), 0.003);
  };

  const templesSdf = (wx, wy, wz) => {
    const d = wx < 0
      ? sdPolylineTube(wx, wy, wz, templeL.pts, templeL.rads, false)
      : sdPolylineTube(wx, wy, wz, templeR.pts, templeR.rads, false);
    return smax(d, clear - bodyAndEyesSdf(wx, wy, wz), 0.003);
  };

  // Volume 3: Razor-smooth curved dark lenses sitting cleanly inside the frames
  const evalLens = (lx, ly, lz, side) => {
    const d2d = evalSun2D(lx, ly, side) + 0.001;
    const zLens = zCurveAt(lx, ly) + 0.003;
    const dz = abs(lz - zLens) - 0.0022;
    const bevel = 0.0032;
    return hypot(max(d2d, 0), max(dz, 0)) + min(max(d2d, dz), 0) - bevel;
  };

  const lensesSdf = (wx, wy, wz) => {
    let d = 1e9;
    if (wx <= 0.02) {
      const [lxL, lyL, lzL] = toL(wx, wy, wz);
      d = min(d, evalLens(lxL, lyL, lzL, -1));
    }
    if (wx >= -0.02) {
      const [lxR, lyR, lzR] = toR(wx, wy, wz);
      d = min(d, evalLens(lxR, lyR, lzR, 1));
    }
    return smax(d, clear - bodyAndEyesSdf(wx, wy, wz), 0.0025);
  };

  return buildMultiVolumePartMesh({
    name: 'glasses_sunglasses',
    bodySdf: bodyAndEyesSdf,
    aoScale: 0.68,
    volumes: [
      {
        label: 'front',
        sdf: frontSdf,
        bounds: [-0.37, 0.37, 0.24, 0.37, 0.69, 0.48],
        cellSize: 0.0044,
        targetTris: 3300,
        rimWeight: 6.5,
        classify: (wx, wy, wz, nx, ny, nz) => ({
          sec: nz > 0.65 ? 0.12 : 0.0,
          acc: 0.0,
          mat: 4,
          pat: 0.5,
        }),
      },
      {
        label: 'temples',
        sdf: templesSdf,
        bounds: [-0.46, 0.49, -0.20, 0.46, 0.65, 0.40],
        cellSize: 0.0054,
        targetTris: 1300,
        rimWeight: 5.0,
        classify: () => ({ sec: 0.0, acc: 0.0, mat: 4, pat: 0.5 }),
      },
      {
        label: 'lenses',
        sdf: lensesSdf,
        bounds: [-0.34, 0.39, 0.27, 0.34, 0.66, 0.46],
        cellSize: 0.0042,
        targetTris: 1600,
        rimWeight: 4.0,
        aoScale: 0.0,
        classify: () => ({ sec: 0, acc: 0, mat: 5, pat: 0.5 }),
      },
    ],
  });
}

// ---------------------------------------------------------------------------
// PART 14: Heart Glasses (glasses_heart.bin)
// Two plump, clean hearts with a proper notch and point, big enough to frame
// each eye cleanly without ever covering an eye.
// ---------------------------------------------------------------------------

function sculptHeartGlasses(field) {
  const { bodySdf, bodyAndEyesSdf, meta } = field;
  const clear = 0.006;

  // Plump heart contour with fuller lower cheeks, crisp top notch & crisp bottom point,
  // cleanly separated across the nose bridge (0 overlap, full eye & mouth clearance!)
  const sdPlumpHeart2D = (px, py) => {
    const belly = 1.0 + 0.26 * sin(clamp(py / 0.85, 0.0, 1.0) * PI);
    return sdHeart2D(px / belly, py) * 0.92;
  };

  const eyeX = 0.161, eyeY = 0.526, eyeZ = 0.391;
  const hScale = 0.274, xStretch = 0.86, yOff = -0.555 * hScale, frameR = 0.0112;

  const toL = makeInvTransform([-eyeX, eyeY, eyeZ], [-0.04, -0.25, 0.02]);
  const toR = makeInvTransform([eyeX, eyeY, eyeZ], [-0.04, 0.25, -0.02]);
  const lToW = makeFwdTransform([-eyeX, eyeY, eyeZ], [-0.04, -0.25, 0.02]);
  const rToW = makeFwdTransform([eyeX, eyeY, eyeZ], [-0.04, 0.25, -0.02]);

  const zCurveAt = (lx, ly) => -0.013 * ((lx * lx + ly * ly) / (0.140 * 0.140));

  // Exact sdPlumpHeart2D = 0 contour coordinates (sx=0.6602 at sy=0.75, sx=0.6287 at sy=0.80)
  const bxIn = 0.6602 * hScale * xStretch;
  const byIn = 0.75 * hScale + yOff;
  const bL = lToW(+bxIn, byIn, zCurveAt(bxIn, byIn));
  const bR = rToW(-bxIn, byIn, zCurveAt(-bxIn, byIn));
  const bridgePts = [], bridgeRad = [];
  for (let i = 0; i <= 6; i++) {
    const u = i / 6, k = u * 2 - 1;
    bridgePts.push([
      mix(bL[0], bR[0], u),
      mix(bL[1], bR[1], u) + 0.006 * (1.0 - k * k),
      mix(bL[2], bR[2], u) + 0.008 * (1.0 - k * k),
    ]);
    bridgeRad.push(frameR * 0.82);
  }

  const txOut = 0.6287 * hScale * xStretch;
  const tyOut = 0.80 * hScale + yOff;
  const startL = lToW(-txOut, tyOut, zCurveAt(-txOut, tyOut));
  const startR = rToW(+txOut, tyOut, zCurveAt(+txOut, tyOut));
  const templeL = buildGlassesTemple(bodySdf, meta, startL, -1, frameR * 0.88, frameR * 0.74, clear);
  const templeR = buildGlassesTemple(bodySdf, meta, startR, 1, frameR * 0.88, frameR * 0.74, clear);

  const evalHeartFrame = (lx, ly, lz) => {
    const sx = lx / (hScale * xStretch);
    const sy = (ly - yOff) / hScale;
    const d2d = abs(sdPlumpHeart2D(sx, sy) * hScale);
    const dz = lz - zCurveAt(lx, ly);
    return hypot(d2d, dz * 0.92) - frameR;
  };

  const frontSdf = (wx, wy, wz) => {
    let d = 1e9;
    if (wx < 0.02) {
      const [lxL, lyL, lzL] = toL(wx, wy, wz);
      d = min(d, evalHeartFrame(lxL, lyL, lzL));
    }
    if (wx > -0.02) {
      const [lxR, lyR, lzR] = toR(wx, wy, wz);
      d = min(d, evalHeartFrame(lxR, lyR, lzR));
    }
    if (abs(wx) < 0.08) {
      d = smin(d, sdPolylineTube(wx, wy, wz, bridgePts, bridgeRad, false), 0.005);
    }
    return smax(d, clear - bodyAndEyesSdf(wx, wy, wz), 0.003);
  };

  const templesSdf = (wx, wy, wz) => {
    const d = wx < 0
      ? sdPolylineTube(wx, wy, wz, templeL.pts, templeL.rads, false)
      : sdPolylineTube(wx, wy, wz, templeR.pts, templeR.rads, false);
    return smax(d, clear - bodyAndEyesSdf(wx, wy, wz), 0.003);
  };

  return buildMultiVolumePartMesh({
    name: 'glasses_heart',
    bodySdf: bodyAndEyesSdf,
    aoScale: 0.68,
    volumes: [
      {
        label: 'front',
        sdf: frontSdf,
        bounds: [-0.39, 0.35, 0.24, 0.39, 0.71, 0.48],
        cellSize: 0.0044,
        targetTris: 3800,
        rimWeight: 6.5,
        classify: (wx, wy, wz, nx, ny, nz) => ({
          sec: nz > 0.65 ? 0.16 : 0.0,
          acc: 0.0,
          mat: 4,
          pat: 0.5,
        }),
      },
      {
        label: 'temples',
        sdf: templesSdf,
        bounds: [-0.47, 0.50, -0.20, 0.47, 0.67, 0.40],
        cellSize: 0.0054,
        targetTris: 1400,
        rimWeight: 5.0,
        classify: (wx, wy, wz) => ({
          sec: 0.0,
          acc: wz < -0.04 ? 0.30 : 0.0,
          mat: 4,
          pat: 0.5,
        }),
      },
    ],
  });
}

// ---------------------------------------------------------------------------
// PART 15: Bandana (scarf_bandana.bin)
// Folded triangle of cotton following the same path as the scarf, tied at the
// back with two small ends, the point hanging in front under the mouth, soft
// folds, and a clean cream dot + paisley motif in crisp relief.
// ---------------------------------------------------------------------------

function sculptBandana(field) {
  const { bodySdf, orbSdf, meta } = field;
  const cz = meta.orbCenter[2];
  const clear = 0.0055;

  // Folded cotton collar band following scarfPathY snugly
  const N = 64;
  const collarSamples = [];
  for (let i = 0; i < N; i++) {
    const ang = (i / N) * TAU;
    const c = cos(ang);
    const f = 0.5 + 0.5 * c;
    const yC = scarfPathY(ang) + 0.007 * f;
    const hr = mix(0.014, 0.021, f);
    const hy = mix(0.021, 0.028, f);
    const rSurf = findBodyRadialDist(orbSdf, cz, clamp(yC, 0.14, 0.62), ang);
    const rC = rSurf + clear + hr * 0.44;
    collarSamples.push({ r: rC, y: yC, hr, hy, er: 0.012 });
  }

  // Fuller draped front folded cotton triangle: hangs more vertically off the collar so its front
  // face catches the studio key light cleanly (bright soft teal cotton, not dark underside shadow!)
  const triTopY = (ang) => scarfPathY(ang) + 0.012;
  const triBotY = 0.120;
  const [ocx, ocy, ocz] = meta.orbCenter;
  const [orx, ory, orz] = meta.orbRadii;

  const evalTriSdf = (wx, wy, wz) => {
    const rP = hypot(wx, wz - cz);
    const angP = atan2(wx, wz - cz);
    const yTop = triTopY(clamp(angP, -0.82, 0.82));
    const spanY = max(yTop - triBotY, 0.04);
    const v = clamp((yTop - wy) / spanY, 0, 1);

    const halfAng = mix(0.74, 0.045, pow(v, 0.88));
    const uNorm = angP / max(halfAng, 0.045);
    const dAng = (abs(angP) - halfAng) * max(rP, 0.28);

    const dyN = clamp((clamp(wy, 0.10, 0.46) - ocy) / ory, -0.96, 0.96);
    const sY = sqrt(max(1.0 - dyN * dyN, 0.02));
    const sA = sin(angP), cA = cos(angP);
    const rOrb = sY / max(hypot(sA / orx, cA / orz), 1e-4);
    // Natural vertical kerchief drape: gently lifts off the lower belly so the cloth faces forward!
    const drapeLift = 0.048 * pow(v, 1.10);
    const foldEnv = smoothstep(0.0, 0.28, v) * (1.0 - 0.45 * v) * max(0, 1.0 - uNorm * uNorm);
    const folds = 0.0085 * cos(uNorm * PI * 2.0) * foldEnv + 0.005 * sin(v * PI);
    const rCloth = rOrb + clear + 0.014 + drapeLift + folds;

    const halfT = mix(0.012, 0.0095, v);
    const dR = abs(rP - rCloth) - max(halfT - 0.007, 0.002);
    const dY = max(wy - yTop, triBotY - wy);
    const dPlan = max(dAng, dY);
    return hypot(max(dPlan, 0), max(dR, 0)) + min(max(dPlan, dR), 0) - 0.0075;
  };

  // Back knot + two soft flattened cotton tied ends at ang = PI
  const backY = scarfPathY(PI);
  const backR = findBodyRadialDist(orbSdf, cz, backY, PI) + clear + 0.014;
  const backKnot = [0, backY, cz - backR];

  const clothSdf = (wx, wy, wz) => {
    const dB = bodySdf(wx, wy, wz);
    let d = sdRibbonRingFast(wx, wy, wz, cz, collarSamples);
    // Subtle folded-cotton double crease along the collar
    const ang = atan2(wx, wz - cz);
    const yC = scarfPathY(ang) + 0.007 * (0.5 + 0.5 * cos(ang));
    d += exp(-pow((wy - (yC + 0.009)) / 0.008, 2.0)) * 0.0028;
    d += exp(-pow((wy - (yC - 0.008)) / 0.008, 2.0)) * 0.0020 * (0.5 + 0.5 * cos(ang));

    if (wz > 0.10 && wy < 0.46 && abs(wx) < 0.39) {
      const dTri = evalTriSdf(wx, wy, wz);
      d = smin(d, dTri, 0.011);
    }

    if (wz < -0.22 && wy > 0.36 && wy < 0.64) {
      const dKnot = sdEllipsoid(wx - backKnot[0], wy - backKnot[1], wz - backKnot[2], 0, 0, 0, 0.034, 0.025, 0.023);
      const ax = abs(wx);
      // Soft slightly flattened cotton tails fluttering out from the knot
      const dzTail = (wz - (backKnot[2] - 0.014)) * 1.45;
      const dEnd = sdRoundCone(
        ax, wy, backKnot[2] - 0.014 + dzTail,
        0.016, backKnot[1] - 0.003, backKnot[2] - 0.004,
        0.105, backKnot[1] - 0.062, backKnot[2] - 0.036,
        0.017, 0.011,
      ) / 1.25;
      d = smin(d, smin(dKnot, dEnd, 0.007), 0.008);
    }

    return smax(d, clear - dB, 0.0045);
  };

  // Volume 2: Crisp cream dot border + classic central paisley teardrop motif on front triangle
  const patSpecs = [];
  const addDotOnTri = (ang, y, rx, ry) => {
    // Seed strictly OUTSIDE the draped front cloth face so projection always lands on the front surface!
    const rEst = findBodyRadialDist(orbSdf, cz, y, ang) + 0.115;
    const seedW = [sin(ang) * rEst, y, cz + cos(ang) * rEst];
    const surfW = projectToOffset(clothSdf, seedW, 0.0);
    const [nx, ny, nz] = sdfGradient(clothSdf, surfW[0], surfW[1], surfW[2]);
    let ux = nz, uy = 0, uz = -nx;
    const ul = hypot(ux, uy, uz) || 1; ux /= ul; uz /= ul;
    const vx = ny * uz - nz * uy, vy = nz * ux - nx * uz, vz = nx * uy - ny * ux;
    patSpecs.push({
      cx: surfW[0] + nx * 0.0018,
      cy: surfW[1] + ny * 0.0018,
      cz: surfW[2] + nz * 0.0018,
      ux, uy, uz, vx, vy, vz, nx, ny, nz,
      rx, ry, rz: 0.0072,
    });
  };

  // Neat V-border dots following both diagonal edges of the cotton triangle
  for (let k = 1; k <= 4; k++) {
    const v = k / 5.0;
    const y = mix(0.268, 0.134, v);
    const halfA = mix(0.62, 0.06, pow(v, 0.88)) * 0.74;
    addDotOnTri(-halfA, y, 0.0102, 0.0102);
    addDotOnTri(+halfA, y, 0.0102, 0.0102);
  }
  // Classic symmetric bandana rosette motif sitting proudly on the sunlit front cotton face
  addDotOnTri(0.0, 0.144, 0.0108, 0.0108);
  addDotOnTri(0.0, 0.204, 0.0185, 0.0225);
  addDotOnTri(-0.125, 0.214, 0.0100, 0.0100);
  addDotOnTri(+0.125, 0.214, 0.0100, 0.0100);
  addDotOnTri(-0.075, 0.242, 0.0098, 0.0098);
  addDotOnTri(+0.075, 0.242, 0.0098, 0.0098);

  const patternSdf = (wx, wy, wz) => {
    let best = 1e9;
    for (let i = 0; i < patSpecs.length; i++) {
      const p = patSpecs[i];
      const dx = wx - p.cx, dy = wy - p.cy, dz = wz - p.cz;
      const u = dx * p.ux + dy * p.uy + dz * p.uz;
      const v = dx * p.vx + dy * p.vy + dz * p.vz;
      const n = dx * p.nx + dy * p.ny + dz * p.nz;
      const d = sdEllipsoid(u, v, n, 0, 0, 0, p.rx, p.ry, p.rz);
      if (d < best) best = d;
    }
    return smax(best, clear - bodySdf(wx, wy, wz), 0.0025);
  };

  return buildMultiVolumePartMesh({
    name: 'scarf_bandana',
    bodySdf,
    aoScale: 0.72,
    volumes: [
      {
        label: 'cloth',
        sdf: clothSdf,
        bounds: [-0.47, 0.10, -0.52, 0.47, 0.60, 0.47],
        cellSize: 0.0056,
        targetTris: 5000,
        rimWeight: 6.5,
        classify: (wx, wy, wz) => ({ sec: 0, acc: 0, mat: 1, pat: (atan2(wx, wz - cz) / TAU + 1) % 1 }),
      },
      {
        label: 'pattern',
        sdf: patternSdf,
        bounds: [-0.30, 0.10, 0.16, 0.30, 0.31, 0.46],
        cellSize: 0.0042,
        targetTris: 1400,
        rimWeight: 4.5,
        classify: () => ({ sec: 1.0, acc: 0, mat: 1, pat: 0.5 }),
      },
    ],
  });
}

// ---------------------------------------------------------------------------
// PART 16: Bow Tie (scarf_bowtie.bin)
// Plump bow with a centre knot and two crisp pleats per side, sitting cleanly
// on the glass right under the mouth, slightly tilted (band omitted so it
// never reads as a strap across the glass cheeks).
// ---------------------------------------------------------------------------

function sculptBowtie(field) {
  const { bodySdf, orbSdf, meta } = field;
  const cz = meta.orbCenter[2];
  const clear = 0.0055;

  // Bow centered right under the mouth on Drop's front chest, pitched flush to the orb & slightly tilted!
  const bowY = 0.246;
  const bowRSurf = findBodyRadialDist(orbSdf, cz, bowY, 0.0);
  const bowOrigin = [0.0, bowY, cz + bowRSurf + clear + 0.018];
  const toBow = makeInvTransform(bowOrigin, [0.30, 0.0, 0.082]);

  const wingsSdf = (wx, wy, wz) => {
    const dB = bodySdf(wx, wy, wz);
    const [bx, by, bz] = toBow(wx, wy, wz);
    const ax = abs(bx);

    // Plump classic butterfly bow wing flaring from pinched knot (ax=0.012) to lush rounded tip (ax=0.154)
    const u = clamp((ax - 0.012) / 0.140, 0, 1);
    const halfH = mix(0.023, 0.068, pow(u, 0.66)) * (1.0 - 0.18 * pow(max(0, (u - 0.78) / 0.22), 2.0));
    const halfT = mix(0.018, 0.028, sin(u * PI * 0.82)) * (0.72 + 0.28 * cos(clamp(by / max(halfH, 0.01), -1, 1) * PI * 0.5));
    const zCurve = -0.96 * bx * bx + 0.008 * sin(u * PI);

    const vNorm = by / max(halfH, 0.012);
    // Two crisp sculpted pleats per side radiating outward from the centre knot!
    const pleatMask = smoothstep(0.04, 0.22, u) * (1.0 - 0.42 * smoothstep(0.65, 1.0, u));
    const p1 = exp(-pow((vNorm - 0.34) / 0.14, 2.0));
    const p2 = exp(-pow((vNorm + 0.34) / 0.14, 2.0));
    const pleatGroove = (p1 + p2) * 0.0115 * pleatMask;

    const dX = max(0.012 - ax, ax - 0.152);
    const dY = abs(by) - max(halfH - 0.014, 0.004);
    const dZ = abs(bz - zCurve) - max(halfT - 0.012, 0.003);
    const dWing = hypot(max(dX, 0), max(dY, 0), max(dZ, 0)) + min(max(dX, max(dY, dZ)), 0) - 0.0135 + pleatGroove;
    return smax(dWing, clear - dB, 0.004);
  };

  // Volume 2: Plump vertical centre knot with soft waist pinch
  const knotSdf = (wx, wy, wz) => {
    const [bx, by, bz] = toBow(wx, wy, wz);
    const pinch = 1.0 - 0.12 * cos(clamp(by / 0.038, -1, 1) * PI);
    const dKnot = sdEllipsoid(bx / pinch, by, bz - 0.007, 0, 0, 0, 0.031, 0.038, 0.029);
    return smax(dKnot, clear - bodySdf(wx, wy, wz), 0.003);
  };

  return buildMultiVolumePartMesh({
    name: 'scarf_bowtie',
    bodySdf,
    aoScale: 0.78,
    volumes: [
      {
        label: 'wings',
        sdf: wingsSdf,
        bounds: [-0.21, 0.15, 0.24, 0.21, 0.35, 0.46],
        cellSize: 0.0038,
        targetTris: 2900,
        rimWeight: 6.5,
        classify: () => ({ sec: 0, acc: 0, mat: 1, pat: 0.5 }),
      },
      {
        label: 'knot',
        sdf: knotSdf,
        bounds: [-0.07, 0.18, 0.28, 0.07, 0.32, 0.46],
        cellSize: 0.0034,
        targetTris: 1000,
        rimWeight: 5.0,
        classify: () => ({ sec: 1.0, acc: 0, mat: 1, pat: 0.5 }),
      },
    ],
  });
}

// ---------------------------------------------------------------------------
// Body-Fit Rest-Pose Penetration Verification
// ---------------------------------------------------------------------------

function verifyBodyFit(name, mesh, field, checkEyes = false) {
  const sdf = checkEyes ? field.bodyAndEyesSdf : field.bodySdf;
  const { pos } = mesh;
  let minBodyD = Infinity;
  for (let i = 0; i < pos.length; i += 3) {
    const d = sdf(pos[i], pos[i + 1], pos[i + 2]);
    if (d < minBodyD) minBodyD = d;
  }
  if (minBodyD < 0.0025) {
    throw new Error(`${name}: part vertex penetrates/touches body (minBodyD=${minBodyD.toFixed(5)})`);
  }
  return +minBodyD.toFixed(5);
}

// ---------------------------------------------------------------------------
// Public Baker Registry & Parallel Worker Pool (at most 6 worker threads)
// ---------------------------------------------------------------------------

// Ordered heaviest-first so LPT scheduling balances all 6 worker threads cleanly
export const BAKED_PART_SPECS = [
  { id: 'hat_sunhat',         kind: 'hat',     partId: 'sunhat',     sculpt: sculptSunhat,        checkEyes: false, weight: 10 },
  { id: 'hat_wizard',         kind: 'hat',     partId: 'wizard',     sculpt: sculptWizardHat,     checkEyes: false, weight: 10 },
  { id: 'hat_beanie',         kind: 'hat',     partId: 'beanie',     sculpt: sculptBeanie,        checkEyes: false, weight: 9 },
  { id: 'hat_cap',            kind: 'hat',     partId: 'cap',        sculpt: sculptCap,           checkEyes: false, weight: 8 },
  { id: 'scarf_knitted',      kind: 'scarf',   partId: 'knitted',    sculpt: sculptKnittedScarf,  checkEyes: false, weight: 8 },
  { id: 'scarf_bandana',      kind: 'scarf',   partId: 'bandana',    sculpt: sculptBandana,       checkEyes: false, weight: 8 },
  { id: 'hat_headphones',     kind: 'hat',     partId: 'headphones', sculpt: sculptHeadphones,    checkEyes: false, weight: 7 },
  { id: 'scarf_bowtie',       kind: 'scarf',   partId: 'bowtie',     sculpt: sculptBowtie,        checkEyes: false, weight: 6 },
  { id: 'glasses_sunglasses', kind: 'glasses', partId: 'sunglasses', sculpt: sculptSunglasses,    checkEyes: true,  weight: 6 },
  { id: 'glasses_heart',      kind: 'glasses', partId: 'heart',      sculpt: sculptHeartGlasses,  checkEyes: true,  weight: 5 },
  { id: 'glasses_square',     kind: 'glasses', partId: 'square',     sculpt: sculptSquareGlasses, checkEyes: true,  weight: 5 },
  { id: 'glasses_star',       kind: 'glasses', partId: 'star',       sculpt: sculptStarGlasses,   checkEyes: true,  weight: 5 },
  { id: 'glasses_round',      kind: 'glasses', partId: 'round',      sculpt: sculptRoundGlasses,  checkEyes: true,  weight: 5 },
  { id: 'hat_crown',          kind: 'hat',     partId: 'crown',      sculpt: sculptCrown,         checkEyes: false, weight: 4 },
  { id: 'hat_party',          kind: 'hat',     partId: 'party',      sculpt: sculptPartyHat,      checkEyes: false, weight: 4 },
  { id: 'hat_flower',         kind: 'hat',     partId: 'flower',     sculpt: sculptFlower,        checkEyes: false, weight: 3 },
];

export function bakePartBinary(id, field = getDropBodyField()) {
  const spec = BAKED_PART_SPECS.find((s) => s.id === id);
  if (!spec) throw new Error(`Unknown baked part id: ${id}`);
  const t0 = performance.now();
  const mesh = spec.sculpt(field);
  const minClearance = verifyBodyFit(id, mesh, field, spec.checkEyes);
  const packed = packPartBinary(mesh);
  const dt = performance.now() - t0;

  if (packed.stats.triangles > 8000) {
    throw new Error(`${id}: ${packed.stats.triangles} triangles exceeds 8,000 limit`);
  }
  if (packed.stats.bytes > 120 * 1024) {
    throw new Error(`${id}: ${packed.stats.bytes} bytes exceeds 120 KB limit`);
  }
  return {
    id,
    bytes: packed.bytes,
    stats: {
      ...packed.stats,
      minClearance,
      bakeMs: +dt.toFixed(1),
    },
  };
}

export async function bakePartsParallel(ids = null, { maxWorkers = 6 } = {}) {
  const targetIds = ids && ids.length > 0 ? ids : BAKED_PART_SPECS.map((s) => s.id);
  const workerCount = Math.min(Math.max(1, Math.min(maxWorkers, 6)), targetIds.length);

  if (workerCount === 1) {
    const field = getDropBodyField();
    const out = {};
    for (const id of targetIds) out[id] = bakePartBinary(id, field);
    return out;
  }

  // Greedy LPT scheduling: assign heaviest parts to the least-loaded worker
  const sorted = [...targetIds].sort((a, b) => {
    const wa = BAKED_PART_SPECS.find((s) => s.id === a)?.weight ?? 5;
    const wb = BAKED_PART_SPECS.find((s) => s.id === b)?.weight ?? 5;
    return wb - wa;
  });
  const buckets = Array.from({ length: workerCount }, () => []);
  const loads = new Float64Array(workerCount);
  for (const id of sorted) {
    let bestW = 0;
    for (let w = 1; w < workerCount; w++) if (loads[w] < loads[bestW]) bestW = w;
    buckets[bestW].push(id);
    loads[bestW] += BAKED_PART_SPECS.find((s) => s.id === id)?.weight ?? 5;
  }

  const workerPromises = buckets.map((bucket) => new Promise((resolveP, rejectP) => {
    const w = new Worker(WORKER_FILE, { workerData: { ids: bucket } });
    let settled = false;
    w.on('message', (msg) => {
      settled = true;
      resolveP(msg);
    });
    w.on('error', (err) => {
      if (!settled) { settled = true; rejectP(err); }
    });
    w.on('exit', (code) => {
      if (!settled && code !== 0) {
        settled = true;
        rejectP(new Error(`Bake worker exited with code ${code}`));
      }
    });
  }));

  const batches = await Promise.all(workerPromises);
  const out = {};
  for (const batch of batches) {
    for (const item of batch) out[item.id] = item;
  }
  const ordered = {};
  for (const id of targetIds) ordered[id] = out[id];
  return ordered;
}

export async function bakeAllParts(outDir = DEFAULT_OUT_DIR, onlyIds = null, { maxWorkers = 6 } = {}) {
  if (outDir) mkdirSync(outDir, { recursive: true });
  const ids = onlyIds ? BAKED_PART_SPECS.filter((s) => onlyIds.includes(s.id)).map((s) => s.id) : null;
  const results = await bakePartsParallel(ids, { maxWorkers });
  if (outDir) {
    for (const [id, res] of Object.entries(results)) {
      writeFileSync(resolve(outDir, `${id}.bin`), res.bytes);
    }
  }
  return results;
}

const isMain = process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url;
if (isMain) {
  let outDir = DEFAULT_OUT_DIR;
  let onlyIds = null;
  const outIdx = process.argv.indexOf('--out');
  if (outIdx >= 0 && process.argv[outIdx + 1]) outDir = resolve(process.argv[outIdx + 1]);
  const onlyIdx = process.argv.indexOf('--only');
  if (onlyIdx >= 0 && process.argv[onlyIdx + 1]) onlyIds = process.argv[onlyIdx + 1].split(',');

  const t0 = performance.now();
  const res = await bakeAllParts(outDir, onlyIds, { maxWorkers: 6 });
  const totalMs = +(performance.now() - t0).toFixed(1);
  const summary = { totalMs };
  for (const [k, v] of Object.entries(res)) summary[k] = v.stats;
  console.log(JSON.stringify(summary, null, 2));
}
