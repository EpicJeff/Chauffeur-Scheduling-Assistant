/**
 * Fast, deterministic, watertight SDF mesher for Argyle Drop wardrobe parts:
 *   1. Sparse narrow-band Surface Nets on a fine isotropic grid (cell <= 0.006)
 *   2. Light tangential relaxation + Newton projection onto exact sdf(p) = 0
 *   3. Garland-Heckbert Quadric Error Metric (QEM) edge collapse with strict
 *      2-manifold Link Condition, curvature-weighted rim/crease preservation,
 *      normal-flip guard, SDF surface snapping, and body-clearance guard
 *   4. Multi-volume composition (clean geometric boundaries for ribbons, bows,
 *      stripes, buckles, gems, stars, buttons, cushions) with exact analytical
 *      SDF normals and combined part+body contact AO.
 *
 * Pure ES module, zero external packages.
 */
import { clamp, sdfGradient } from './common.js';

const { abs, max, min, hypot, sqrt } = Math;

const CUBE_EDGES = [
  [0, 1], [2, 3], [4, 5], [6, 7],
  [0, 2], [1, 3], [4, 6], [5, 7],
  [0, 4], [1, 5], [2, 6], [3, 7],
];

const CORNER_OFFSETS = [
  [0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0],
  [0, 0, 1], [1, 0, 1], [0, 1, 1], [1, 1, 1],
];

// ---------------------------------------------------------------------------
// 1. Sparse Narrow-Band Fine Surface Nets (6x6x6 blocks, isotropic cellSize)
// ---------------------------------------------------------------------------

export function extractSparseSurfaceNets({
  name,
  sdf,
  bounds,
  cellSize = 0.0055,
  preSmoothPasses = 2,
}) {
  const B = 4;
  const B2 = B * B;
  const B3 = B * B * B;
  const h = cellSize;

  const [bMinX, bMinY, bMinZ, bMaxX, bMaxY, bMaxZ] = bounds;
  const cnx = Math.max(2, Math.ceil((bMaxX - bMinX) / (B * h)));
  const cny = Math.max(2, Math.ceil((bMaxY - bMinY) / (B * h)));
  const cnz = Math.max(2, Math.ceil((bMaxZ - bMinZ) / (B * h)));
  const nx = cnx * B;
  const ny = cny * B;
  const nz = cnz * B;

  // Center the rounded-up grid over the requested bounds
  const minX = (bMinX + bMaxX) * 0.5 - nx * h * 0.5;
  const minY = (bMinY + bMaxY) * 0.5 - ny * h * 0.5;
  const minZ = (bMinZ + bMaxZ) * 0.5 - nz * h * 0.5;

  // Coarse grid corners: (cnx+1) x (cny+1) x (cnz+1)
  const csx = cnx + 1, csy = cny + 1, csz = cnz + 1;
  const coarse = new Float32Array(csx * csy * csz);
  const cgIdx = (i, j, k) => i + csx * (j + csy * k);
  const bh = B * h;

  let ci = 0;
  for (let k = 0; k < csz; k++) {
    const z = minZ + k * bh;
    for (let j = 0; j < csy; j++) {
      const y = minY + j * bh;
      for (let i = 0; i < csx; i++) {
        coarse[ci++] = sdf(minX + i * bh, y, z);
      }
    }
  }

  // Mark coarse blocks near the zero isosurface (threshold > blockDiag + 2*h so all 4 cells
  // surrounding any sign-changing fine edge are already inside active blocks without dilation!)
  const blockCount = cnx * cny * cnz;
  const activeCellBlock = new Uint8Array(blockCount);
  const cbIdx = (i, j, k) => i + cnx * (j + cny * k);
  const bandThreshold = bh * 1.12;

  for (let bk = 0; bk < cnz; bk++) {
    const cz = minZ + (bk + 0.5) * bh;
    for (let bj = 0; bj < cny; bj++) {
      const cy = minY + (bj + 0.5) * bh;
      for (let bi = 0; bi < cnx; bi++) {
        let minAbs = Infinity;
        let hasNeg = false, hasPos = false;
        for (let c = 0; c < 8; c++) {
          const co = CORNER_OFFSETS[c];
          const v = coarse[cgIdx(bi + co[0], bj + co[1], bk + co[2])];
          const av = abs(v);
          if (av < minAbs) minAbs = av;
          if (v < 0) hasNeg = true; else hasPos = true;
        }
        if ((hasNeg && hasPos) || minAbs <= bandThreshold) {
          activeCellBlock[cbIdx(bi, bj, bk)] = 1;
        } else {
          const vc = sdf(minX + (bi + 0.5) * bh, cy, cz);
          if (abs(vc) <= bandThreshold || (vc < 0) !== hasNeg) {
            activeCellBlock[cbIdx(bi, bj, bk)] = 1;
          }
        }
      }
    }
  }

  // Allocate sparse node blocks (grid nodes cover 0..nx -> cnx+1 node-blocks per axis)
  const nbx = cnx + 1, nby = cny + 1, nbz = cnz + 1;
  const nbIdx = (i, j, k) => i + nbx * (j + nby * k);
  const nodeBlockId = new Int32Array(nbx * nby * nbz);
  nodeBlockId.fill(-1);
  const activeNodeBlocks = [];

  const cellBlockId = new Int32Array(blockCount);
  cellBlockId.fill(-1);
  const activeCellList = [];

  for (let bk = 0; bk < cnz; bk++) {
    for (let bj = 0; bj < cny; bj++) {
      for (let bi = 0; bi < cnx; bi++) {
        const idx = cbIdx(bi, bj, bk);
        if (!activeCellBlock[idx]) continue;
        cellBlockId[idx] = activeCellList.length / 3;
        activeCellList.push(bi, bj, bk);
        for (let dk = 0; dk <= 1; dk++) {
          for (let dj = 0; dj <= 1; dj++) {
            for (let di = 0; di <= 1; di++) {
              const ni = nbIdx(bi + di, bj + dj, bk + dk);
              if (nodeBlockId[ni] === -1) {
                nodeBlockId[ni] = activeNodeBlocks.length / 3;
                activeNodeBlocks.push(bi + di, bj + dj, bk + dk);
              }
            }
          }
        }
      }
    }
  }

  const numNodeBlocks = activeNodeBlocks.length / 3;
  const numCellBlocks = activeCellList.length / 3;
  const nodeData = new Float32Array(numNodeBlocks * B3);
  nodeData.fill(1e6);

  // Evaluate SDF strictly on fine grid nodes inside active node-blocks
  for (let b = 0; b < numNodeBlocks; b++) {
    const bi = activeNodeBlocks[b * 3];
    const bj = activeNodeBlocks[b * 3 + 1];
    const bk = activeNodeBlocks[b * 3 + 2];
    const baseI = bi * B, baseJ = bj * B, baseK = bk * B;
    const maxLi = min(B, nx + 1 - baseI);
    const maxLj = min(B, ny + 1 - baseJ);
    const maxLk = min(B, nz + 1 - baseK);
    const offB = b * B3;
    for (let lk = 0; lk < maxLk; lk++) {
      const k = baseK + lk;
      const z = minZ + k * h;
      const onBndZ = k === 0 || k === nz;
      for (let lj = 0; lj < maxLj; lj++) {
        const j = baseJ + lj;
        const y = minY + j * h;
        const onBndYZ = onBndZ || j === 0 || j === ny;
        const rowOff = offB + B * (lj + B * lk);
        for (let li = 0; li < maxLi; li++) {
          const i = baseI + li;
          const x = minX + i * h;
          const v = sdf(x, y, z);
          if ((onBndYZ || i === 0 || i === nx) && v <= 0) {
            throw new Error(
              `${name}: SDF touches grid boundary at (${x.toFixed(3)}, ${y.toFixed(3)}, ${z.toFixed(3)}), d=${v.toFixed(4)} — widen bounds`,
            );
          }
          nodeData[rowOff + li] = v;
        }
      }
    }
  }

  const getNodeAddr = (i, j, k) => {
    const bi = (i / B) | 0, bj = (j / B) | 0, bk = (k / B) | 0;
    const b = nodeBlockId[nbIdx(bi, bj, bk)];
    if (b < 0) return -1;
    return b * B3 + (i - bi * B) + B * ((j - bj * B) + B * (k - bk * B));
  };

  const getVal = (i, j, k) => {
    const a = getNodeAddr(i, j, k);
    return a >= 0 ? nodeData[a] : 1e6;
  };

  // Resolve ambiguous checkerboard faces on active cells (guarantees watertight 2-manifold)
  for (let iter = 0; iter < 8; iter++) {
    let fixed = 0;
    const fixFace = (a, b, c, d) => {
      if (a < 0 || b < 0 || c < 0 || d < 0) return;
      const va = nodeData[a], vb = nodeData[b], vc = nodeData[c], vd = nodeData[d];
      const sa = va < 0, sb = vb < 0, sc = vc < 0, sd = vd < 0;
      if (sa === sd && sb === sc && sa !== sb) {
        const n0 = sa ? a : b;
        const n1 = sa ? d : c;
        const target = abs(nodeData[n0]) <= abs(nodeData[n1]) ? n0 : n1;
        nodeData[target] = 1e-5;
        fixed++;
      }
    };
    for (let cb = 0; cb < numCellBlocks; cb++) {
      const bi = activeCellList[cb * 3];
      const bj = activeCellList[cb * 3 + 1];
      const bk = activeCellList[cb * 3 + 2];
      const i0 = bi * B, j0 = bj * B, k0 = bk * B;
      for (let lk = 0; lk < B; lk++) {
        const k = k0 + lk;
        for (let lj = 0; lj < B; lj++) {
          const j = j0 + lj;
          for (let li = 0; li < B; li++) {
            const i = i0 + li;
            const a000 = getNodeAddr(i, j, k);
            const a100 = getNodeAddr(i + 1, j, k);
            const a010 = getNodeAddr(i, j + 1, k);
            const a110 = getNodeAddr(i + 1, j + 1, k);
            const a001 = getNodeAddr(i, j, k + 1);
            const a101 = getNodeAddr(i + 1, j, k + 1);
            const a011 = getNodeAddr(i, j + 1, k + 1);
            if (k > 0) fixFace(a000, a100, a010, a110);
            if (j > 0) fixFace(a000, a100, a001, a101);
            if (i > 0) fixFace(a000, a010, a001, a011);
          }
        }
      }
    }
    if (fixed === 0) break;
  }

  // Emit Surface Nets vertices for active cells
  const cellVert = new Int32Array(numCellBlocks * B3);
  cellVert.fill(-1);
  const getCellVert = (i, j, k) => {
    const bi = (i / B) | 0, bj = (j / B) | 0, bk = (k / B) | 0;
    const cb = cellBlockId[cbIdx(bi, bj, bk)];
    if (cb < 0) return -1;
    return cellVert[cb * B3 + (i - bi * B) + B * ((j - bj * B) + B * (k - bk * B))];
  };

  const verts = [];
  const cornerVal = new Float32Array(8);

  for (let cb = 0; cb < numCellBlocks; cb++) {
    const bi = activeCellList[cb * 3];
    const bj = activeCellList[cb * 3 + 1];
    const bk = activeCellList[cb * 3 + 2];
    const i0 = bi * B, j0 = bj * B, k0 = bk * B;
    const cOff = cb * B3;
    for (let lk = 0; lk < B; lk++) {
      const k = k0 + lk;
      for (let lj = 0; lj < B; lj++) {
        const j = j0 + lj;
        for (let li = 0; li < B; li++) {
          const i = i0 + li;
          let mask = 0;
          for (let c = 0; c < 8; c++) {
            const co = CORNER_OFFSETS[c];
            const v = getVal(i + co[0], j + co[1], k + co[2]);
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
            const ca = CORNER_OFFSETS[a], cb2 = CORNER_OFFSETS[b];
            px += ca[0] + t * (cb2[0] - ca[0]);
            py += ca[1] + t * (cb2[1] - ca[1]);
            pz += ca[2] + t * (cb2[2] - ca[2]);
            crossings++;
          }
          if (crossings === 0) continue;
          const inv = 1 / crossings;
          const vi = verts.length / 3;
          verts.push(
            minX + (i + px * inv) * h,
            minY + (j + py * inv) * h,
            minZ + (k + pz * inv) * h,
          );
          cellVert[cOff + li + B * (lj + B * lk)] = vi;
        }
      }
    }
  }

  // Emit quads across sign-changing edges in active cells
  const indices = [];
  const emitQuad = (v0, v1, v2, v3, flip) => {
    if (v0 < 0 || v1 < 0 || v2 < 0 || v3 < 0) return;
    const d02 = hypot(
      verts[v0 * 3] - verts[v2 * 3],
      verts[v0 * 3 + 1] - verts[v2 * 3 + 1],
      verts[v0 * 3 + 2] - verts[v2 * 3 + 2],
    );
    const d13 = hypot(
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

  for (let cb = 0; cb < numCellBlocks; cb++) {
    const bi = activeCellList[cb * 3];
    const bj = activeCellList[cb * 3 + 1];
    const bk = activeCellList[cb * 3 + 2];
    const i0 = bi * B, j0 = bj * B, k0 = bk * B;
    for (let lk = 0; lk < B; lk++) {
      const k = k0 + lk;
      for (let lj = 0; lj < B; lj++) {
        const j = j0 + lj;
        for (let li = 0; li < B; li++) {
          const i = i0 + li;
          const s0 = getVal(i, j, k) < 0;
          if (j > 0 && k > 0) {
            const s1 = getVal(i + 1, j, k) < 0;
            if (s0 !== s1) {
              emitQuad(
                getCellVert(i, j - 1, k - 1),
                getCellVert(i, j, k - 1),
                getCellVert(i, j, k),
                getCellVert(i, j - 1, k),
                s0,
              );
            }
          }
          if (i > 0 && k > 0) {
            const s1 = getVal(i, j + 1, k) < 0;
            if (s0 !== s1) {
              emitQuad(
                getCellVert(i - 1, j, k - 1),
                getCellVert(i - 1, j, k),
                getCellVert(i, j, k),
                getCellVert(i, j, k - 1),
                s0,
              );
            }
          }
          if (i > 0 && j > 0) {
            const s1 = getVal(i, j, k + 1) < 0;
            if (s0 !== s1) {
              emitQuad(
                getCellVert(i - 1, j - 1, k),
                getCellVert(i, j - 1, k),
                getCellVert(i, j, k),
                getCellVert(i - 1, j, k),
                s0,
              );
            }
          }
        }
      }
    }
  }

  const vCount = verts.length / 3;
  const pos = new Float32Array(verts);
  if (vCount === 0 || indices.length === 0) {
    throw new Error(`${name}: empty isosurface in bounds [${bounds.join(', ')}]`);
  }

  // Enforce consistent outward winding before QEM using SDF normals
  const gradEps = max(0.0007, h * 0.20);
  const initNorm = new Float32Array(vCount * 3);
  for (let v = 0; v < vCount; v++) {
    const [gx, gy, gz] = sdfGradient(sdf, pos[v * 3], pos[v * 3 + 1], pos[v * 3 + 2], gradEps);
    initNorm[v * 3] = gx; initNorm[v * 3 + 1] = gy; initNorm[v * 3 + 2] = gz;
  }
  for (let t = 0; t < indices.length; t += 3) {
    const ia = indices[t], ib = indices[t + 1], ic = indices[t + 2];
    const ax = pos[ia * 3], ay = pos[ia * 3 + 1], az = pos[ia * 3 + 2];
    const ux = pos[ib * 3] - ax, uy = pos[ib * 3 + 1] - ay, uz = pos[ib * 3 + 2] - az;
    const vx = pos[ic * 3] - ax, vy = pos[ic * 3 + 1] - ay, vz = pos[ic * 3 + 2] - az;
    const fnx = uy * vz - uz * vy;
    const fny = uz * vx - ux * vz;
    const fnz = ux * vy - uy * vx;
    const anx = initNorm[ia * 3] + initNorm[ib * 3] + initNorm[ic * 3];
    const any = initNorm[ia * 3 + 1] + initNorm[ib * 3 + 1] + initNorm[ic * 3 + 1];
    const anz = initNorm[ia * 3 + 2] + initNorm[ib * 3 + 2] + initNorm[ic * 3 + 2];
    if (fnx * anx + fny * any + fnz * anz < 0) {
      indices[t + 1] = ic;
      indices[t + 2] = ib;
    }
  }

  // Single fast tangential relaxation + Newton projection onto sdf(p) = 0 reusing initNorm
  if (preSmoothPasses > 0) {
    const adjSet = Array.from({ length: vCount }, () => new Set());
    for (let t = 0; t < indices.length; t += 3) {
      const a = indices[t], b = indices[t + 1], c = indices[t + 2];
      adjSet[a].add(b); adjSet[a].add(c);
      adjSet[b].add(a); adjSet[b].add(c);
      adjSet[c].add(a); adjSet[c].add(b);
    }
    const tmp = new Float32Array(pos.length);
    const maxStep = h * 0.48;

    for (let v = 0; v < vCount; v++) {
      const nb = adjSet[v];
      const nLen = nb.size;
      const vx = pos[v * 3], vy = pos[v * 3 + 1], vz = pos[v * 3 + 2];
      if (nLen === 0) {
        tmp[v * 3] = vx; tmp[v * 3 + 1] = vy; tmp[v * 3 + 2] = vz;
        continue;
      }
      let ax = 0, ay = 0, az = 0;
      for (const m of nb) {
        const u = m * 3;
        ax += pos[u]; ay += pos[u + 1]; az += pos[u + 2];
      }
      const inv = 1 / nLen;
      let lx = ax * inv - vx, ly = ay * inv - vy, lz = az * inv - vz;
      const gx = initNorm[v * 3], gy = initNorm[v * 3 + 1], gz = initNorm[v * 3 + 2];
      const dn = lx * gx + ly * gy + lz * gz;
      lx -= dn * gx; ly -= dn * gy; lz -= dn * gz;
      let nxP = vx + lx * 0.42;
      let nyP = vy + ly * 0.42;
      let nzP = vz + lz * 0.42;
      const d0 = sdf(nxP, nyP, nzP);
      if (abs(d0) > 2e-5) {
        const step0 = clamp(d0, -maxStep, maxStep);
        nxP -= gx * step0;
        nyP -= gy * step0;
        nzP -= gz * step0;
      }
      tmp[v * 3] = nxP;
      tmp[v * 3 + 1] = nyP;
      tmp[v * 3 + 2] = nzP;
    }
    pos.set(tmp);
  }

  return { pos, indices: new Int32Array(indices) };
}

// ---------------------------------------------------------------------------
// 2. Deterministic Binary Min-Heap for QEM Edge Collapse
// ---------------------------------------------------------------------------

class MinHeap {
  constructor() {
    this.items = [];
  }
  get size() { return this.items.length; }
  _less(a, b) {
    const dc = a.cost - b.cost;
    if (abs(dc) > 1e-15) return dc < 0;
    if (a.u !== b.u) return a.u < b.u;
    return a.v < b.v;
  }
  push(item) {
    const arr = this.items;
    arr.push(item);
    let i = arr.length - 1;
    while (i > 0) {
      const p = (i - 1) >> 1;
      if (!this._less(arr[i], arr[p])) break;
      const tmp = arr[p]; arr[p] = arr[i]; arr[i] = tmp;
      i = p;
    }
  }
  pop() {
    const arr = this.items;
    const n = arr.length;
    if (n === 0) return null;
    const top = arr[0];
    const last = arr.pop();
    if (n > 1) {
      arr[0] = last;
      let i = 0;
      const len = n - 1;
      while (true) {
        const l = i * 2 + 1, r = l + 1;
        let smallest = i;
        if (l < len && this._less(arr[l], arr[smallest])) smallest = l;
        if (r < len && this._less(arr[r], arr[smallest])) smallest = r;
        if (smallest === i) break;
        const tmp = arr[smallest]; arr[smallest] = arr[i]; arr[i] = tmp;
        i = smallest;
      }
    }
    return top;
  }
}

// ---------------------------------------------------------------------------
// 3. Garland-Heckbert QEM Edge Collapse (Watertight 2-Manifold, Rim-Preserving)
// ---------------------------------------------------------------------------

function evalQuadric(q00, q01, q02, q03, q11, q12, q13, q22, q23, q33, x, y, z) {
  return (
    q00 * x * x + 2 * q01 * x * y + 2 * q02 * x * z + 2 * q03 * x +
    q11 * y * y + 2 * q12 * y * z + 2 * q13 * y +
    q22 * z * z + 2 * q23 * z +
    q33
  );
}

function solveQuadric3x3(q00, q01, q02, q03, q11, q12, q13, q22, q23) {
  // Symmetric 3x3: A * p = -b
  const c00 = q11 * q22 - q12 * q12;
  const c01 = q02 * q12 - q01 * q22;
  const c02 = q01 * q12 - q02 * q11;
  const det = q00 * c00 + q01 * c01 + q02 * c02;
  if (abs(det) < 1e-13) return null;
  const invD = -1.0 / det;
  const c11 = q00 * q22 - q02 * q02;
  const c12 = q01 * q02 - q00 * q12;
  const c22 = q00 * q11 - q01 * q01;
  return [
    (c00 * q03 + c01 * q13 + c02 * q23) * invD,
    (c01 * q03 + c11 * q13 + c12 * q23) * invD,
    (c02 * q03 + c12 * q13 + c22 * q23) * invD,
  ];
}

export function decimateQEM({
  pos: inPos,
  indices: inIdx,
  targetTris,
  sdf,
  bodySdf = null,
  minClear = 0.0042,
  maxEdgeLen = 0.095,
  rimWeight = 5.0,
}) {
  const vCount = inPos.length / 3;
  const tCount = inIdx.length / 3;
  if (tCount <= targetTris) {
    return { pos: new Float32Array(inPos), indices: Array.from(inIdx) };
  }

  const pos = new Float32Array(inPos);
  const vAlive = new Uint8Array(vCount);
  vAlive.fill(1);
  const vVer = new Int32Array(vCount);

  const tA = new Int32Array(tCount);
  const tB = new Int32Array(tCount);
  const tC = new Int32Array(tCount);
  const tAlive = new Uint8Array(tCount);
  tAlive.fill(1);
  const tNx = new Float32Array(tCount);
  const tNy = new Float32Array(tCount);
  const tNz = new Float32Array(tCount);
  const tArea = new Float32Array(tCount);

  const vTris = Array.from({ length: vCount }, () => []);

  const updateTriNormal = (t) => {
    const ia = tA[t] * 3, ib = tB[t] * 3, ic = tC[t] * 3;
    const ax = pos[ia], ay = pos[ia + 1], az = pos[ia + 2];
    const ux = pos[ib] - ax, uy = pos[ib + 1] - ay, uz = pos[ib + 2] - az;
    const vx = pos[ic] - ax, vy = pos[ic + 1] - ay, vz = pos[ic + 2] - az;
    const nx = uy * vz - uz * vy;
    const ny = uz * vx - ux * vz;
    const nz = ux * vy - uy * vx;
    const len = hypot(nx, ny, nz);
    tArea[t] = len * 0.5;
    if (len > 1e-12) {
      tNx[t] = nx / len; tNy[t] = ny / len; tNz[t] = nz / len;
    } else {
      tNx[t] = 0; tNy[t] = 1; tNz[t] = 0;
    }
  };

  for (let t = 0; t < tCount; t++) {
    const a = inIdx[t * 3], b = inIdx[t * 3 + 1], c = inIdx[t * 3 + 2];
    tA[t] = a; tB[t] = b; tC[t] = c;
    vTris[a].push(t);
    vTris[b].push(t);
    vTris[c].push(t);
    updateTriNormal(t);
  }

  // Estimate per-vertex curvature from analytical SDF normal dispersion across neighbors
  // so rims, peak edges, brim lips, and creases get stronger quadric weights.
  const vCurv = new Float32Array(vCount);
  for (let v = 0; v < vCount; v++) {
    const ts = vTris[v];
    if (ts.length < 2) continue;
    let avgX = 0, avgY = 0, avgZ = 0;
    for (let i = 0; i < ts.length; i++) {
      const t = ts[i];
      avgX += tNx[t]; avgY += tNy[t]; avgZ += tNz[t];
    }
    const al = hypot(avgX, avgY, avgZ) || 1;
    avgX /= al; avgY /= al; avgZ /= al;
    let minDot = 1.0;
    for (let i = 0; i < ts.length; i++) {
      const t = ts[i];
      const d = tNx[t] * avgX + tNy[t] * avgY + tNz[t] * avgZ;
      if (d < minDot) minDot = d;
    }
    vCurv[v] = max(0, 1.0 - minDot);
  }

  // Initialize Garland-Heckbert error quadrics (10 symmetric doubles per vertex)
  const Q = new Float64Array(vCount * 10);
  const addPlaneQuadric = (v, nx, ny, nz, d, w) => {
    const o = v * 10;
    Q[o]     += w * nx * nx;
    Q[o + 1] += w * nx * ny;
    Q[o + 2] += w * nx * nz;
    Q[o + 3] += w * nx * d;
    Q[o + 4] += w * ny * ny;
    Q[o + 5] += w * ny * nz;
    Q[o + 6] += w * ny * d;
    Q[o + 7] += w * nz * nz;
    Q[o + 8] += w * nz * d;
    Q[o + 9] += w * d * d;
  };

  for (let t = 0; t < tCount; t++) {
    const a = tA[t], b = tB[t], c = tC[t];
    const nx = tNx[t], ny = tNy[t], nz = tNz[t];
    const d = -(nx * pos[a * 3] + ny * pos[a * 3 + 1] + nz * pos[a * 3 + 2]);
    const curvBoost = 1.0 + rimWeight * max(vCurv[a], max(vCurv[b], vCurv[c]));
    const w = max(tArea[t], 1e-8) * curvBoost;
    addPlaneQuadric(a, nx, ny, nz, d, w);
    addPlaneQuadric(b, nx, ny, nz, d, w);
    addPlaneQuadric(c, nx, ny, nz, d, w);
  }

  const heap = new MinHeap();
  const snapEps = 0.0010;

  const evalEdgeCandidate = (u, v) => {
    const lo = u < v ? u : v;
    const hi = u < v ? v : u;
    const ux = pos[lo * 3], uy = pos[lo * 3 + 1], uz = pos[lo * 3 + 2];
    const vx = pos[hi * 3], vy = pos[hi * 3 + 1], vz = pos[hi * 3 + 2];
    const eLen = hypot(vx - ux, vy - uy, vz - uz);
    if (eLen > maxEdgeLen) return null;

    const ou = lo * 10, ov = hi * 10;
    const q00 = Q[ou] + Q[ov],     q01 = Q[ou + 1] + Q[ov + 1];
    const q02 = Q[ou + 2] + Q[ov + 2], q03 = Q[ou + 3] + Q[ov + 3];
    const q11 = Q[ou + 4] + Q[ov + 4], q12 = Q[ou + 5] + Q[ov + 5];
    const q13 = Q[ou + 6] + Q[ov + 6], q22 = Q[ou + 7] + Q[ov + 7];
    const q23 = Q[ou + 8] + Q[ov + 8], q33 = Q[ou + 9] + Q[ov + 9];

    const mx = (ux + vx) * 0.5, my = (uy + vy) * 0.5, mz = (uz + vz) * 0.5;
    let px = mx, py = my, pz = mz;
    let bestErr = evalQuadric(q00, q01, q02, q03, q11, q12, q13, q22, q23, q33, mx, my, mz);

    const opt = solveQuadric3x3(q00, q01, q02, q03, q11, q12, q13, q22, q23);
    if (opt && hypot(opt[0] - mx, opt[1] - my, opt[2] - mz) <= max(eLen * 1.15, 0.004)) {
      const eOpt = evalQuadric(q00, q01, q02, q03, q11, q12, q13, q22, q23, q33, opt[0], opt[1], opt[2]);
      if (eOpt <= bestErr + 1e-12) {
        bestErr = eOpt; px = opt[0]; py = opt[1]; pz = opt[2];
      }
    } else {
      const eU = evalQuadric(q00, q01, q02, q03, q11, q12, q13, q22, q23, q33, ux, uy, uz);
      if (eU < bestErr) { bestErr = eU; px = ux; py = uy; pz = uz; }
      const eV = evalQuadric(q00, q01, q02, q03, q11, q12, q13, q22, q23, q33, vx, vy, vz);
      if (eV < bestErr) { bestErr = eV; px = vx; py = vy; pz = vz; }
    }

    // Regularize slightly by edge length so flat areas produce even, well-shaped triangles
    const cost = max(bestErr, 0) + 2.5e-9 * eLen * eLen;
    return { cost, u: lo, v: hi, verU: vVer[lo], verV: vVer[hi], px, py, pz };
  };

  // Seed initial unique edges deterministically
  const seenEdges = new Set();
  for (let t = 0; t < tCount; t++) {
    const a = tA[t], b = tB[t], c = tC[t];
    const pairs = [[a, b], [b, c], [c, a]];
    for (let k = 0; k < 3; k++) {
      const u = pairs[k][0], v = pairs[k][1];
      const lo = u < v ? u : v, hi = u < v ? v : u;
      const key = lo * 1000003 + hi;
      if (seenEdges.has(key)) continue;
      seenEdges.add(key);
      const cand = evalEdgeCandidate(lo, hi);
      if (cand) heap.push(cand);
    }
  }
  seenEdges.clear();

  let liveTris = tCount;
  const nbrU = new Set();
  const nbrV = new Set();

  const collectNeighbors = (v, outSet) => {
    outSet.clear();
    const ts = vTris[v];
    for (let i = 0; i < ts.length; i++) {
      const t = ts[i];
      if (!tAlive[t]) continue;
      const a = tA[t], b = tB[t], c = tC[t];
      if (a !== v) outSet.add(a);
      if (b !== v) outSet.add(b);
      if (c !== v) outSet.add(c);
    }
  };

  const countLiveTris = (v) => {
    let n = 0;
    const ts = vTris[v];
    for (let i = 0; i < ts.length; i++) if (tAlive[ts[i]]) n++;
    return n;
  };

  while (liveTris > targetTris && heap.size > 0) {
    const cand = heap.pop();
    const { u, v, verU, verV } = cand;
    if (!vAlive[u] || !vAlive[v] || verU !== vVer[u] || verV !== vVer[v]) continue;

    // 1. Identify triangles sharing edge (u, v)
    let sharedCount = 0;
    let t1 = -1, t2 = -1, w1 = -1, w2 = -1;
    const uTs = vTris[u];
    for (let i = 0; i < uTs.length; i++) {
      const t = uTs[i];
      if (!tAlive[t]) continue;
      const a = tA[t], b = tB[t], c = tC[t];
      if (a === v || b === v || c === v) {
        const opp = (a !== u && a !== v) ? a : (b !== u && b !== v) ? b : c;
        if (sharedCount === 0) { t1 = t; w1 = opp; }
        else if (sharedCount === 1) { t2 = t; w2 = opp; }
        sharedCount++;
      }
    }
    if (sharedCount !== 2 || w1 === w2 || w1 < 0 || w2 < 0) continue;

    // 2. Strict 2-manifold Link Condition: |N(u) ∩ N(v)| == 2 and deg(w1), deg(w2) >= 4
    collectNeighbors(u, nbrU);
    collectNeighbors(v, nbrV);
    let commonCount = 0;
    let commonOk = true;
    for (const n of nbrU) {
      if (nbrV.has(n)) {
        commonCount++;
        if (n !== w1 && n !== w2) { commonOk = false; break; }
      }
    }
    if (!commonOk || commonCount !== 2) continue;
    if (countLiveTris(w1) < 4 || countLiveTris(w2) < 4) continue;

    // 3. Optimal QEM point (exact Newton projection onto sdf=0 runs on final compact vertices)
    let px = cand.px, py = cand.py, pz = cand.pz;

    // 4. Body-clearance guard (fast bounding-sphere cull skips bodySdf on distant wide brims/crowns)
    if (bodySdf) {
      const bdx = px, bdy = py - 0.475, bdz = pz + 0.004;
      if (bdx * bdx + bdy * bdy + bdz * bdz < 0.24) {
        const bd = bodySdf(px, py, pz);
        if (bd < minClear) continue;
        if (bd < 0.020) {
          let chordBad = false;
          for (const nb of nbrU) {
            if (nb === v) continue;
            if (bodySdf((px + pos[nb * 3]) * 0.5, (py + pos[nb * 3 + 1]) * 0.5, (pz + pos[nb * 3 + 2]) * 0.5) < minClear * 0.60) {
              chordBad = true; break;
            }
          }
          if (chordBad) continue;
          for (const nb of nbrV) {
            if (nb === u) continue;
            if (bodySdf((px + pos[nb * 3]) * 0.5, (py + pos[nb * 3 + 1]) * 0.5, (pz + pos[nb * 3 + 2]) * 0.5) < minClear * 0.60) {
              chordBad = true; break;
            }
          }
          if (chordBad) continue;
        }
      }
    }

    // 5. Normal-flip, degeneracy, and max-edge-length check on all surviving incident triangles
    let geomOk = true;
    const checkList = [vTris[u], vTris[v]];
    for (let li = 0; li < 2 && geomOk; li++) {
      const ts = checkList[li];
      for (let i = 0; i < ts.length; i++) {
        const t = ts[i];
        if (!tAlive[t] || t === t1 || t === t2) continue;
        const a = tA[t], b = tB[t], c = tC[t];
        const ax = (a === u || a === v) ? px : pos[a * 3];
        const ay = (a === u || a === v) ? py : pos[a * 3 + 1];
        const az = (a === u || a === v) ? pz : pos[a * 3 + 2];
        const bx = (b === u || b === v) ? px : pos[b * 3];
        const by = (b === u || b === v) ? py : pos[b * 3 + 1];
        const bz = (b === u || b === v) ? pz : pos[b * 3 + 2];
        const cx = (c === u || c === v) ? px : pos[c * 3];
        const cy = (c === u || c === v) ? py : pos[c * 3 + 1];
        const cz = (c === u || c === v) ? pz : pos[c * 3 + 2];

        const ux = bx - ax, uy = by - ay, uz = bz - az;
        const vx2 = cx - ax, vy2 = cy - ay, vz2 = cz - az;
        const wx2 = cx - bx, wy2 = cy - by, wz2 = cz - bz;
        const e0 = ux * ux + uy * uy + uz * uz;
        const e1 = vx2 * vx2 + vy2 * vy2 + vz2 * vz2;
        const e2 = wx2 * wx2 + wy2 * wy2 + wz2 * wz2;
        if (e0 > maxEdgeLen * maxEdgeLen || e1 > maxEdgeLen * maxEdgeLen || e2 > maxEdgeLen * maxEdgeLen) {
          geomOk = false; break;
        }
        const fnx = uy * vz2 - uz * vy2;
        const fny = uz * vx2 - ux * vz2;
        const fnz = ux * vy2 - uy * vx2;
        const len = hypot(fnx, fny, fnz);
        if (len < 1e-10) { geomOk = false; break; }
        const dot = (fnx * tNx[t] + fny * tNy[t] + fnz * tNz[t]) / len;
        if (dot < 0.35) { geomOk = false; break; }
        // Guard against extreme needle triangles
        const qual = (1.7320508 * len) / (e0 + e1 + e2 + 1e-12);
        if (qual < 0.07) { geomOk = false; break; }
      }
    }
    if (!geomOk) continue;

    // 6. Execute collapse: merge v into u at (px, py, pz)
    pos[u * 3] = px; pos[u * 3 + 1] = py; pos[u * 3 + 2] = pz;
    const ou = u * 10, ov = v * 10;
    for (let k = 0; k < 10; k++) Q[ou + k] += Q[ov + k];

    vAlive[v] = 0;
    tAlive[t1] = 0;
    tAlive[t2] = 0;
    liveTris -= 2;

    // Compact dead triangles out of u's list and append v's surviving triangles
    const newUTris = [];
    for (let i = 0; i < uTs.length; i++) {
      const t = uTs[i];
      if (tAlive[t]) {
        newUTris.push(t);
        updateTriNormal(t);
      }
    }
    const vTs = vTris[v];
    for (let i = 0; i < vTs.length; i++) {
      const t = vTs[i];
      if (!tAlive[t]) continue;
      if (tA[t] === v) tA[t] = u;
      if (tB[t] === v) tB[t] = u;
      if (tC[t] === v) tC[t] = u;
      updateTriNormal(t);
      newUTris.push(t);
    }
    vTris[u] = newUTris;
    vTris[v] = null;

    // Increment version of u and re-push all incident edges of u
    vVer[u]++;
    collectNeighbors(u, nbrU);
    for (const nb of nbrU) {
      if (!vAlive[nb]) continue;
      const nextCand = evalEdgeCandidate(u, nb);
      if (nextCand) heap.push(nextCand);
    }
  }

  // Deterministic compaction preserving ascending vertex & triangle order
  const vRemap = new Int32Array(vCount);
  vRemap.fill(-1);
  let newVCount = 0;
  for (let v = 0; v < vCount; v++) {
    if (vAlive[v] && countLiveTris(v) > 0) {
      vRemap[v] = newVCount++;
    }
  }
  const outPos = new Float32Array(newVCount * 3);
  for (let v = 0; v < vCount; v++) {
    const nv = vRemap[v];
    if (nv >= 0) {
      let sx = pos[v * 3], sy = pos[v * 3 + 1], sz = pos[v * 3 + 2];
      // Exact final projection onto sdf(p) = 0 on the compact surviving vertices
      if (sdf) {
        for (let st = 0; st < 2; st++) {
          const d = sdf(sx, sy, sz);
          if (abs(d) < 2e-5) break;
          const [gx, gy, gz, mag] = sdfGradient(sdf, sx, sy, sz, snapEps);
          const step = clamp(d / max(mag, 0.35), -0.0025, 0.0025);
          const nx = sx - gx * step, ny = sy - gy * step, nz = sz - gz * step;
          if (bodySdf && bodySdf(nx, ny, nz) < minClear) break;
          sx = nx; sy = ny; sz = nz;
        }
      }
      outPos[nv * 3] = sx;
      outPos[nv * 3 + 1] = sy;
      outPos[nv * 3 + 2] = sz;
    }
  }
  const outIdx = [];
  for (let t = 0; t < tCount; t++) {
    if (!tAlive[t]) continue;
    const a = vRemap[tA[t]], b = vRemap[tB[t]], c = vRemap[tC[t]];
    if (a < 0 || b < 0 || c < 0 || a === b || b === c || c === a) continue;
    outIdx.push(a, b, c);
  }
  return { pos: outPos, indices: outIdx };
}

// ---------------------------------------------------------------------------
// 4. Multi-Volume Watertight Part Assembly + Analytical SDF Normals + AO
// ---------------------------------------------------------------------------

/**
 * Build a complete wardrobe part from one or more independent closed SDF
 * volumes (e.g., straw hat + separate ribbon/bow volume; beanie + cuff + pom).
 * Each volume is meshed on a fine sparse grid, decimated by QEM to its own
 * triangle budget, shaded with exact analytical SDF normals from its own SDF,
 * and occluded against the union of ALL volumes + Drop's body SDF.
 */
export function buildMultiVolumePartMesh({
  name,
  volumes,
  bodySdf,
  aoScale = 0.90,
  minClear = 0.0040,
}) {
  const combinedSdf = (x, y, z) => {
    let best = 1e9;
    for (let i = 0; i < volumes.length; i++) {
      const d = volumes[i].sdf(x, y, z);
      if (d < best) best = d;
    }
    return best;
  };

  const aoDists = [0.012, 0.028, 0.060, 0.115, 0.195];
  const aoWeights = [0.30, 0.26, 0.20, 0.14, 0.10];

  const built = [];
  let totalV = 0;
  let totalI = 0;
  const hasAnyKnitUv = volumes.some((v) => typeof v.knitUv === 'function');

  for (let vi = 0; vi < volumes.length; vi++) {
    const vol = volumes[vi];
    const vName = `${name}:${vol.label || vi}`;
    const cellSize = vol.cellSize ?? 0.0055;

    const raw = extractSparseSurfaceNets({
      name: vName,
      sdf: vol.sdf,
      bounds: vol.bounds,
      cellSize,
      preSmoothPasses: vol.preSmoothPasses ?? 2,
    });

    const dec = decimateQEM({
      pos: raw.pos,
      indices: raw.indices,
      targetTris: vol.targetTris,
      sdf: vol.sdf,
      bodySdf: vol.skipBodyGuard ? null : bodySdf,
      minClear: vol.minClear ?? minClear,
      maxEdgeLen: vol.maxEdgeLen ?? 0.095,
      rimWeight: vol.rimWeight ?? 5.5,
    });

    const { pos, indices } = dec;
    const vCount = pos.length / 3;
    const norm = new Float32Array(vCount * 3);
    const attrs = new Uint8Array(vCount * 4);
    const knitUv = hasAnyKnitUv ? new Float32Array(vCount * 3) : null;
    const gradEps = max(0.0008, cellSize * 0.22);

    for (let v = 0; v < vCount; v++) {
      const x = pos[v * 3], y = pos[v * 3 + 1], z = pos[v * 3 + 2];
      // Exact analytical normals from this volume's distance field (NEVER reduced face normals!)
      const [gx, gy, gz] = sdfGradient(vol.sdf, x, y, z, gradEps);
      norm[v * 3] = gx; norm[v * 3 + 1] = gy; norm[v * 3 + 2] = gz;

      let occ = 0;
      const localAoScale = vol.aoScale ?? aoScale;
      for (let k = 0; k < aoDists.length; k++) {
        const dist = aoDists[k];
        const sxp = x + gx * dist, syp = y + gy * dist, szp = z + gz * dist;
        const sd = min(combinedSdf(sxp, syp, szp), bodySdf(sxp, syp, szp));
        occ += aoWeights[k] * clamp((dist - sd) / dist, 0, 1);
      }
      const ao = clamp(1.0 - occ * 1.08 * localAoScale, 0.24, 1.0);

      const cl = vol.classify(x, y, z, gx, gy, gz);
      const wSec = clamp(cl.sec || 0, 0, 1);
      const wAcc = clamp(cl.acc || 0, 0, 1);
      const matId = clamp(Math.round(cl.mat || 0), 0, 15);
      const pat4 = clamp(Math.round(clamp(cl.pat ?? 0, 0, 1) * 15), 0, 15);

      attrs[v * 4] = Math.round(ao * 255);
      attrs[v * 4 + 1] = Math.round(wSec * 255);
      attrs[v * 4 + 2] = Math.round(wAcc * 255);
      attrs[v * 4 + 3] = (pat4 << 4) | matId;

      if (knitUv && typeof vol.knitUv === 'function') {
        const kv = vol.knitUv(x, y, z, gx, gy, gz);
        knitUv[v * 3] = kv[0];
        knitUv[v * 3 + 1] = kv[1];
        knitUv[v * 3 + 2] = kv[2];
      }
    }

    // Enforce outward triangle winding using exact analytical SDF normals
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

    // Verify each volume is strictly watertight 2-manifold
    verifyWatertight(vName, indices);

    built.push({ pos, norm, attrs, knitUv, indices, vCount });
    totalV += vCount;
    totalI += indices.length;
  }

  // Merge all volumes into one contiguous mesh (disjoint closed shells -> still watertight!)
  const pos = new Float32Array(totalV * 3);
  const norm = new Float32Array(totalV * 3);
  const attrs = new Uint8Array(totalV * 4);
  const knitUv = hasAnyKnitUv ? new Float32Array(totalV * 3) : null;
  const indices = new Array(totalI);

  let vOff = 0, iOff = 0;
  for (const b of built) {
    pos.set(b.pos, vOff * 3);
    norm.set(b.norm, vOff * 3);
    attrs.set(b.attrs, vOff * 4);
    if (knitUv && b.knitUv) knitUv.set(b.knitUv, vOff * 3);
    for (let i = 0; i < b.indices.length; i++) {
      indices[iOff++] = b.indices[i] + vOff;
    }
    vOff += b.vCount;
  }

  verifyWatertight(name, indices);
  return knitUv ? { pos, norm, attrs, knitUv, indices } : { pos, norm, attrs, indices };
}

export function verifyWatertight(name, indices) {
  const edgeCounts = new Map();
  for (let t = 0; t < indices.length; t += 3) {
    const a = indices[t], b = indices[t + 1], c = indices[t + 2];
    if (a === b || b === c || c === a) {
      throw new Error(`${name}: degenerate triangle at ${t}`);
    }
    const pairs = [[a, b], [b, c], [c, a]];
    for (let k = 0; k < 3; k++) {
      const u = pairs[k][0], w = pairs[k][1];
      const lo = u < w ? u : w;
      const hi = u < w ? w : u;
      const key = lo * 1000003 + hi;
      edgeCounts.set(key, (edgeCounts.get(key) || 0) + 1);
    }
  }
  let badEdges = 0;
  for (const cnt of edgeCounts.values()) {
    if (cnt !== 2) badEdges++;
  }
  if (badEdges > 0) {
    throw new Error(`${name}: mesh is not watertight (${badEdges} edges not shared by 2 triangles)`);
  }
}
