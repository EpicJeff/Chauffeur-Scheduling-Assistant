/**
 * Shared procedural sculpting, geometry, and shader primitives for Argyle
 * character explorations (drop.js, mochi.js, lantern.js).
 *
 * Pure ES module on vendored three.js r187 — zero external libraries, zero
 * image or model files, zero texture units.
 */

// ---------------------------------------------------------------------------
// Scalar / SDF math primitives
// ---------------------------------------------------------------------------

export function clamp(x, lo, hi) {
  return x < lo ? lo : x > hi ? hi : x;
}

export function mix(a, b, t) {
  return a + (b - a) * t;
}

export function smoothstep(e0, e1, x) {
  const t = clamp((x - e0) / (e1 - e0), 0, 1);
  return t * t * (3 - 2 * t);
}

/** Polynomial smooth minimum (Inigo Quilez) for seamless organic blends. */
export function smin(a, b, k) {
  if (k <= 0) return Math.min(a, b);
  const h = Math.max(k - Math.abs(a - b), 0) / k;
  return Math.min(a, b) - h * h * k * 0.25;
}

/** Smooth maximum (used for smooth subtraction: smax(a, -b, k)). */
export function smax(a, b, k) {
  return -smin(-a, -b, k);
}

export function sdSphere(px, py, pz, cx, cy, cz, r) {
  const dx = px - cx, dy = py - cy, dz = pz - cz;
  return Math.hypot(dx, dy, dz) - r;
}

export function sdEllipsoid(px, py, pz, cx, cy, cz, rx, ry, rz) {
  const dx = px - cx, dy = py - cy, dz = pz - cz;
  const k0 = Math.hypot(dx / rx, dy / ry, dz / rz);
  if (k0 < 1e-6) return -Math.min(rx, ry, rz);
  const k1 = Math.hypot(dx / (rx * rx), dy / (ry * ry), dz / (rz * rz));
  return (k0 * (k0 - 1.0)) / k1;
}

export function sdCapsule(px, py, pz, ax, ay, az, bx, by, bz, r) {
  const pax = px - ax, pay = py - ay, paz = pz - az;
  const bax = bx - ax, bay = by - ay, baz = bz - az;
  const denom = bax * bax + bay * bay + baz * baz;
  const h = denom > 1e-9 ? clamp((pax * bax + pay * bay + paz * baz) / denom, 0, 1) : 0;
  return Math.hypot(pax - bax * h, pay - bay * h, paz - baz * h) - r;
}

/** Tapered capsule (round cone) with different start and end radii. */
export function sdRoundCone(px, py, pz, ax, ay, az, bx, by, bz, r1, r2) {
  const bax = bx - ax, bay = by - ay, baz = bz - az;
  const l2 = bax * bax + bay * bay + baz * baz;
  if (l2 < 1e-9) return Math.hypot(px - ax, py - ay, pz - az) - Math.max(r1, r2);
  const rr = r1 - r2;
  const a2 = l2 - rr * rr;
  const il2 = 1.0 / l2;
  const pax = px - ax, pay = py - ay, paz = pz - az;
  const y = pax * bax + pay * bay + paz * baz;
  const z = y - l2;
  const x2 = Math.pow(pax * l2 - bax * y, 2) + Math.pow(pay * l2 - bay * y, 2) + Math.pow(paz * l2 - baz * y, 2);
  const y2 = y * y * l2;
  const z2 = z * z * l2;
  const k = Math.sign(rr) * rr * rr * x2;
  if (Math.sign(z) * a2 * z2 > k) return Math.sqrt(x2 + z2) * il2 - r2;
  if (Math.sign(y) * a2 * y2 < k) return Math.sqrt(x2 + y2) * il2 - r1;
  return (Math.sqrt(x2 * a2 * il2) + y * rr) * il2 - r1;
}

/** Distance to a quadratic Bezier tube with smoothly varying radius. */
export function sdBezierTube(px, py, pz, p0, p1, p2, r0, r1, r2, steps = 8) {
  let best = 1e9;
  let ax = p0[0], ay = p0[1], az = p0[2], ra = r0;
  for (let i = 1; i <= steps; i++) {
    const t = i / steps;
    const u = 1 - t;
    const bx = u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0];
    const by = u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1];
    const bz = u * u * p0[2] + 2 * u * t * p1[2] + t * t * p2[2];
    const rb = u * u * r0 + 2 * u * t * r1 + t * t * r2;
    const d = sdRoundCone(px, py, pz, ax, ay, az, bx, by, bz, ra, rb);
    if (d < best) best = d;
    ax = bx; ay = by; az = bz; ra = rb;
  }
  return best;
}

/** Smooth flat ground cut (rounds the bottom edge where a soft body settles). */
export function sdFloorFlatten(d, py, floorY, k) {
  return smax(d, floorY - py, k);
}

// ---------------------------------------------------------------------------
// Surface Nets SDF Mesher + Tangential Smoothing + Analytical Normals/AO/Thickness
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

export function sdfGradient(sdf, x, y, z, eps = 0.0016) {
  const gx = sdf(x + eps, y, z) - sdf(x - eps, y, z);
  const gy = sdf(x, y + eps, z) - sdf(x, y - eps, z);
  const gz = sdf(x, y, z + eps) - sdf(x, y, z - eps);
  const len = Math.hypot(gx, gy, gz) || 1;
  return [gx / len, gy / len, gz / len, len / (2 * eps)];
}

/** Find the exact front (+Z) surface coordinate of an SDF at (x, y). */
export function findSdfFrontZ(sdf, x, y, zStart = 0.65) {
  let z = zStart;
  for (let i = 0; i < 40; i++) {
    const d = sdf(x, y, z);
    if (Math.abs(d) < 1e-4) break;
    z -= d * 0.85;
    if (z < -0.5) break;
  }
  return z;
}

/**
 * Extract a silky-smooth organic BufferGeometry from an analytical 3D SDF.
 *
 * Produces attributes:
 *  - position (vec3)
 *  - normal (vec3) — exact analytical SDF gradient
 *  - uv (vec2) — spherical-ish / cylindrical param
 *  - aExtra (vec4) — [matId, bakedAO, bakedThickness, regionWeight]
 *  - aAux (vec4) — optional per-vertex custom vector from `classify(x,y,z,nx,ny,nz)`
 */
export function buildSdfMesh(THREE, {
  sdf,
  bounds,          // [minX, minY, minZ, maxX, maxY, maxZ]
  res = [44, 48, 44],
  smoothPasses = 4,
  matId = 0,
  classify = null, // (x, y, z, nx, ny, nz) => [matId, regionWeight, aux0, aux1, aux2, aux3]
  aoScale = 1.0,
}) {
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
    // Choose diagonal that splits more evenly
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
        // X-edge: (i,j,k) -> (i+1,j,k), shared by cells (i, j-1..j, k-1..k)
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
        // Y-edge: (i,j,k) -> (i,j+1,k), shared by cells (i-1..i, j, k-1..k)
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
        // Z-edge: (i,j,k) -> (i,j,k+1), shared by cells (i-1..i, j-1..j, k)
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

  // Build adjacency for tangential smoothing
  const adj = Array.from({ length: vCount }, () => []);
  for (let t = 0; t < indices.length; t += 3) {
    const a = indices[t], b = indices[t + 1], c = indices[t + 2];
    adj[a].push(b, c);
    adj[b].push(a, c);
    adj[c].push(a, b);
  }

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
      // Tangential projection so thin tips/ears never shrink
      const [gx, gy, gz] = sdfGradient(sdf, vx, vy, vz);
      const dn = lx * gx + ly * gy + lz * gz;
      lx -= dn * gx; ly -= dn * gy; lz -= dn * gz;
      let nxP = vx + lx * 0.55;
      let nyP = vy + ly * 0.55;
      let nzP = vz + lz * 0.55;
      // 2 Newton steps onto exact sdf(p) = 0
      for (let st = 0; st < 2; st++) {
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

  // Exact normals, baked SDF AO, baked SDF local thickness, UVs, and custom attrs
  const norm = new Float32Array(vCount * 3);
  const uv = new Float32Array(vCount * 2);
  const extra = new Float32Array(vCount * 4);
  const aux = new Float32Array(vCount * 4);

  const aoDists = [0.022, 0.055, 0.11, 0.20, 0.33];
  const aoWeights = [0.28, 0.26, 0.22, 0.14, 0.10];
  const thDists = [0.04, 0.09, 0.16, 0.26, 0.40];

  for (let v = 0; v < vCount; v++) {
    const x = pos[v * 3], y = pos[v * 3 + 1], z = pos[v * 3 + 2];
    const [gx, gy, gz] = sdfGradient(sdf, x, y, z);
    norm[v * 3] = gx;
    norm[v * 3 + 1] = gy;
    norm[v * 3 + 2] = gz;

    uv[v * 2] = Math.atan2(x, z) / (Math.PI * 2) + 0.5;
    uv[v * 2 + 1] = clamp((y - minY) / Math.max(maxY - minY, 1e-4), 0, 1);

    // Baked SDF AO
    let occ = 0;
    for (let k = 0; k < aoDists.length; k++) {
      const dist = aoDists[k];
      const sd = sdf(x + gx * dist, y + gy * dist, z + gz * dist);
      occ += aoWeights[k] * clamp((dist - sd) / dist, 0, 1);
    }
    const ao = clamp(1.0 - occ * 1.15 * aoScale, 0.18, 1.0);

    // Baked SDF thickness: 0 = razor thin, 1 = deep thick core
    let thSum = 0;
    for (let k = 0; k < thDists.length; k++) {
      const dist = thDists[k];
      const sd = sdf(x - gx * dist, y - gy * dist, z - gz * dist);
      // Negative sd means still inside solid at depth `dist`
      thSum += clamp(-sd / dist, 0, 1);
    }
    const thickness = clamp(thSum / thDists.length, 0, 1);

    let mId = matId, regW = 0, a0 = 0, a1 = 0, a2 = 0, a3 = 0;
    if (classify) {
      const c = classify(x, y, z, gx, gy, gz);
      mId = c[0]; regW = c[1];
      a0 = c[2] || 0; a1 = c[3] || 0; a2 = c[4] || 0; a3 = c[5] || 0;
    }
    extra[v * 4] = mId;
    extra[v * 4 + 1] = ao;
    extra[v * 4 + 2] = thickness;
    extra[v * 4 + 3] = regW;

    aux[v * 4] = a0;
    aux[v * 4 + 1] = a1;
    aux[v * 4 + 2] = a2;
    aux[v * 4 + 3] = a3;
  }

  // Enforce consistent outward triangle winding using exact SDF normals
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

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setAttribute('normal', new THREE.BufferAttribute(norm, 3));
  geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  geo.setAttribute('aExtra', new THREE.BufferAttribute(extra, 4));
  geo.setAttribute('aAux', new THREE.BufferAttribute(aux, 4));
  geo.setIndex(indices);
  geo.computeBoundingBox();
  geo.computeBoundingSphere();
  return geo;
}

// ---------------------------------------------------------------------------
// Parametric smooth eye, eyelid, and mouth geometry builders + geometry merger
// ---------------------------------------------------------------------------

/**
 * Smooth parametric eye dome facing +Z in local space, then oriented/placed by
 * center + Euler rotation. `uv` encodes normalized [-1, 1] frontal eye coords.
 */
export function buildEyeDomeGeo(THREE, {
  rx = 0.085,
  ry = 0.10,
  rz = 0.068,
  segU = 28,
  segV = 20,
  matId = 1,
  side = -1,      // -1 left (viewer left, -X), +1 right (+X)
  center = [0, 0, 0],
  rotY = 0,
  rotX = 0,
  rotZ = 0,
}) {
  const cols = segU + 1;
  const rows = segV + 1;
  const vCount = cols * rows;
  const pos = new Float32Array(vCount * 3);
  const norm = new Float32Array(vCount * 3);
  const uv = new Float32Array(vCount * 2);
  const extra = new Float32Array(vCount * 4);
  const aux = new Float32Array(vCount * 4);

  const m = new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(rotX, rotY, rotZ, 'YXZ'));
  const nm = new THREE.Matrix3().getNormalMatrix(m);
  const p = new THREE.Vector3();
  const n = new THREE.Vector3();

  let vi = 0;
  // Build front hemisphere + slight wrap past equator (theta from 0 to 0.68*PI)
  const maxTheta = Math.PI * 0.68;
  for (let j = 0; j <= segV; j++) {
    const v = j / segV;
    const theta = v * maxTheta;
    const st = Math.sin(theta);
    const ct = Math.cos(theta);
    for (let i = 0; i <= segU; i++) {
      const u = i / segU;
      const phi = u * Math.PI * 2;
      const cp = Math.cos(phi);
      const sp = Math.sin(phi);

      const lx = st * cp * rx;
      const ly = st * sp * ry;
      const lz = ct * rz;

      // Exact ellipsoid normal
      n.set(lx / (rx * rx), ly / (ry * ry), lz / (rz * rz)).normalize().applyMatrix3(nm).normalize();
      p.set(lx, ly, lz).applyMatrix4(m);

      pos[vi * 3] = p.x + center[0];
      pos[vi * 3 + 1] = p.y + center[1];
      pos[vi * 3 + 2] = p.z + center[2];
      norm[vi * 3] = n.x;
      norm[vi * 3 + 1] = n.y;
      norm[vi * 3 + 2] = n.z;

      // Clean frontal eye UV in [-1, 1] for iris/pupil/catchlight math
      uv[vi * 2] = lx / rx;
      uv[vi * 2 + 1] = ly / ry;

      extra[vi * 4] = matId;
      extra[vi * 4 + 1] = 1.0;
      extra[vi * 4 + 2] = 0.5;
      extra[vi * 4 + 3] = side;

      aux[vi * 4] = center[0];
      aux[vi * 4 + 1] = center[1];
      aux[vi * 4 + 2] = center[2];
      aux[vi * 4 + 3] = ct;
      vi++;
    }
  }

  const indices = [];
  for (let j = 0; j < segV; j++) {
    for (let i = 0; i < segU; i++) {
      const a = j * cols + i;
      const b = a + 1;
      const c = (j + 1) * cols + i;
      const d = c + 1;
      indices.push(a, c, b, b, c, d);
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setAttribute('normal', new THREE.BufferAttribute(norm, 3));
  geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  geo.setAttribute('aExtra', new THREE.BufferAttribute(extra, 4));
  geo.setAttribute('aAux', new THREE.BufferAttribute(aux, 4));
  geo.setIndex(indices);
  return geo;
}

/**
 * Smooth sculpted upper eyelid cap hugging the TOP arc of an eye dome with a
 * graceful arched almond contour and rolled rim lip.
 * Covers from the upper crown (lat = +0.52*PI) down to `rimLat` (e.g. 0.56 rad,
 * covering only the upper ~22% of the eye), leaving the glossy iris wide open!
 */
export function buildEyelidCapGeo(THREE, {
  rx = 0.091,
  ry = 0.106,
  rz = 0.074,
  thickness = 0.011,
  rimLat = 0.56,   // radians above equator (+0.56 -> upper ~22% covered)
  archDrop = 0.22, // corners dip gracefully lower than the center arch
  segU = 36,
  segV = 12,
  matId = 2,
  side = -1,
  center = [0, 0, 0],
  rotY = 0,
  rotX = 0,
  rotZ = 0,
}) {
  const cols = segU + 1;
  const rows = segV + 1;
  const vCount = cols * rows;
  const pos = new Float32Array(vCount * 3);
  const norm = new Float32Array(vCount * 3);
  const uv = new Float32Array(vCount * 2);
  const extra = new Float32Array(vCount * 4);
  const aux = new Float32Array(vCount * 4);

  const m = new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(rotX, rotY, rotZ, 'YXZ'));
  const nm = new THREE.Matrix3().getNormalMatrix(m);
  const p = new THREE.Vector3();
  const n = new THREE.Vector3();

  // Start near top-back pole (+0.48*PI) and sweep DOWN to the arched eyelid rim
  const latStart = Math.PI * 0.48;

  let vi = 0;
  for (let j = 0; j <= segV; j++) {
    const v = j / segV;
    const isLip = v > 0.78;
    const lipT = isLip ? (v - 0.78) / 0.22 : 0;
    const sweepT = Math.min(v / 0.78, 1);

    for (let i = 0; i <= segU; i++) {
      const u = i / segU;
      const uu = u * 2 - 1; // -1..+1 across eye width
      // Azimuth across front half of the eye
      const lon = uu * 0.56 * Math.PI;
      // Arched eyelid contour: higher in center, curving softly down at corners
      const cornerLat = rimLat - archDrop * uu * uu;
      const lat = mix(latStart, cornerLat, sweepT);

      // Rolled inner rim lip tucks smoothly inward toward the eye surface
      const lipTuck = 1.0 - Math.sin(lipT * Math.PI * 0.5) * (thickness / Math.max(rx, 0.04));
      const lipOut = Math.sin(lipT * Math.PI) * thickness * 0.35;

      const cl = Math.cos(lat);
      const sl = Math.sin(lat);
      const lx = Math.sin(lon) * cl * (rx + lipOut) * lipTuck;
      const ly = sl * (ry + lipOut * 0.5) * lipTuck;
      const lz = Math.cos(lon) * cl * (rz + lipOut) * lipTuck;

      // Outward normal curves smoothly downward along the rolled lip edge
      const nxL = lx / (rx * rx);
      const nyL = ly / (ry * ry) - lipT * 7.5;
      const nzL = lz / (rz * rz);
      n.set(nxL, nyL, nzL).normalize().applyMatrix3(nm).normalize();
      p.set(lx, ly, lz).applyMatrix4(m);

      pos[vi * 3] = p.x + center[0];
      pos[vi * 3 + 1] = p.y + center[1];
      pos[vi * 3 + 2] = p.z + center[2];
      norm[vi * 3] = n.x;
      norm[vi * 3 + 1] = n.y;
      norm[vi * 3 + 2] = n.z;

      uv[vi * 2] = u;
      uv[vi * 2 + 1] = v;

      extra[vi * 4] = matId;
      extra[vi * 4 + 1] = mix(1.0, 0.55, lipT);
      extra[vi * 4 + 2] = 0.25;
      extra[vi * 4 + 3] = side;

      aux[vi * 4] = center[0];
      aux[vi * 4 + 1] = center[1];
      aux[vi * 4 + 2] = center[2];
      aux[vi * 4 + 3] = lipT;
      vi++;
    }
  }

  const indices = [];
  for (let j = 0; j < segV; j++) {
    for (let i = 0; i < segU; i++) {
      const a = j * cols + i;
      const b = a + 1;
      const c = (j + 1) * cols + i;
      const d = c + 1;
      // Verified outward CCW winding: (a->c) is -Y, (a->b) is +X -> (-Y)x(+X) = +Z
      indices.push(a, c, b, b, c, d);
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setAttribute('normal', new THREE.BufferAttribute(norm, 3));
  geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  geo.setAttribute('aExtra', new THREE.BufferAttribute(extra, 4));
  geo.setAttribute('aAux', new THREE.BufferAttribute(aux, 4));
  geo.setIndex(indices);
  return geo;
}

/**
 * Smooth 3D sculpted crescent smile conforming strictly to `sdf`'s front surface
 * at every point along the arc (zero clipping, zero forked corners, smooth
 * rounded capsule tips). Opens cleanly along local Y via `uMouthOpen`.
 */
export function buildMouthGeo(THREE, {
  sdf = null,
  width = 0.068,
  thickness = 0.0065,
  smileCurve = 0.018,
  segU = 26,
  segV = 10,
  matId = 3,
  center = [0, 0, 0],
  rotZ = 0,
}) {
  const cols = segU + 1;
  const rows = segV + 1;
  const vCount = cols * rows;
  const pos = new Float32Array(vCount * 3);
  const norm = new Float32Array(vCount * 3);
  const uv = new Float32Array(vCount * 2);
  const extra = new Float32Array(vCount * 4);
  const aux = new Float32Array(vCount * 4);

  const cz = Math.cos(rotZ), sz = Math.sin(rotZ);

  let vi = 0;
  for (let j = 0; j <= segV; j++) {
    const v = j / segV;          // 0 = bottom edge, 1 = top edge
    const vv = v * 2 - 1;        // -1..+1
    const angleV = vv * Math.PI * 0.5;
    const cv = Math.cos(angleV); // 1 at centerline, 0 at top/bottom tuck
    const sv = Math.sin(angleV); // -1 bottom, +1 top

    for (let i = 0; i <= segU; i++) {
      const u = i / segU;
      const uu = u * 2 - 1;      // -1..+1 across width
      // Smooth rounded capsule end-cap taper (hemispherical tips, zero sharp corners!)
      const endCap = Math.pow(Math.max(1 - uu * uu, 0), 0.42);
      const r = thickness * (0.18 + 0.82 * endCap);

      // Gentle upward-curving U-smile arc in local face XY
      const arcX = uu * width * 0.5;
      const arcY = (uu * uu - 0.55) * smileCurve;
      // Tangent to the arc for perpendicular thickness offset
      const dYdX = (2 * uu * smileCurve) / Math.max(width * 0.5, 1e-4);
      const tLen = Math.hypot(1, dYdX);
      const perpX = -dYdX / tLen;
      const perpY = 1 / tLen;

      const lx = arcX + perpX * sv * r;
      const ly = arcY + perpY * sv * r;

      // Rotate by character's idle tilt around mouth center
      const wx = center[0] + lx * cz - ly * sz;
      const wy = center[1] + lx * sz + ly * cz;

      // Project onto exact SDF front surface so every point hugs the face cleanly
      const baseZ = sdf ? findSdfFrontZ(sdf, wx, wy) : center[2];
      // Rounded 3D profile bulging gently proud in center and tucking cleanly into skin at rim
      const proudZ = (cv * 1.15 - 0.35) * r;
      const wz = baseZ + proudZ;

      // Smooth rounded tube normal
      let nx = perpX * sv * 0.65 + uu * (1 - endCap) * 0.4;
      let ny = perpY * sv * 0.65;
      let nz = Math.max(cv, 0.25);
      const nl = Math.hypot(nx, ny, nz) || 1;
      nx /= nl; ny /= nl; nz /= nl;

      pos[vi * 3] = wx;
      pos[vi * 3 + 1] = wy;
      pos[vi * 3 + 2] = wz;
      norm[vi * 3] = nx * cz - ny * sz;
      norm[vi * 3 + 1] = nx * sz + ny * cz;
      norm[vi * 3 + 2] = nz;

      uv[vi * 2] = uu;
      uv[vi * 2 + 1] = vv;

      extra[vi * 4] = matId;
      extra[vi * 4 + 1] = mix(0.75, 1.0, cv);
      extra[vi * 4 + 2] = endCap;
      extra[vi * 4 + 3] = 0;

      // Lower lip opens downward when uMouthOpen > 0
      aux[vi * 4] = center[0];
      aux[vi * 4 + 1] = center[1];
      aux[vi * 4 + 2] = center[2];
      aux[vi * 4 + 3] = (vv < 0 ? vv : vv * 0.2) * endCap;
      vi++;
    }
  }

  const indices = [];
  for (let j = 0; j < segV; j++) {
    for (let i = 0; i < segU; i++) {
      const a = j * cols + i;
      const b = a + 1;
      const c = (j + 1) * cols + i;
      const d = c + 1;
      indices.push(a, b, c, b, d, c);
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setAttribute('normal', new THREE.BufferAttribute(norm, 3));
  geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  geo.setAttribute('aExtra', new THREE.BufferAttribute(extra, 4));
  geo.setAttribute('aAux', new THREE.BufferAttribute(aux, 4));
  geo.setIndex(indices);
  return geo;
}

/** Merge multiple indexed BufferGeometries sharing the same attributes. */
export function mergeGeometries(THREE, geos) {
  const attrNames = ['position', 'normal', 'uv', 'aExtra', 'aAux'];
  let totalVerts = 0;
  let totalIdx = 0;
  for (const g of geos) {
    totalVerts += g.attributes.position.count;
    totalIdx += g.index ? g.index.count : g.attributes.position.count;
  }

  const merged = new THREE.BufferGeometry();
  for (const name of attrNames) {
    const itemSize = geos[0].attributes[name].itemSize;
    const out = new Float32Array(totalVerts * itemSize);
    let offset = 0;
    for (const g of geos) {
      const arr = g.attributes[name].array;
      out.set(arr, offset);
      offset += arr.length;
    }
    merged.setAttribute(name, new THREE.BufferAttribute(out, itemSize));
  }

  const idxOut = totalVerts > 65535 ? new Uint32Array(totalIdx) : new Uint16Array(totalIdx);
  let iOff = 0;
  let vOff = 0;
  for (const g of geos) {
    if (g.index) {
      const src = g.index.array;
      for (let i = 0; i < src.length; i++) idxOut[iOff++] = src[i] + vOff;
    } else {
      const count = g.attributes.position.count;
      for (let i = 0; i < count; i++) idxOut[iOff++] = i + vOff;
    }
    vOff += g.attributes.position.count;
  }
  merged.setIndex(new THREE.BufferAttribute(idxOut, 1));
  merged.computeBoundingBox();
  merged.computeBoundingSphere();

  for (const g of geos) g.dispose();
  return merged;
}

/**
 * Shift and uniformly scale an array of BufferGeometries together so their
 * combined lowest point sits cleanly at `y = 0` and total height equals `targetHeight`.
 */
export function normalizeGeometriesToGround(geos, targetHeight = 1.0, offsetY = 0) {
  let minY = Infinity, maxY = -Infinity;
  let minX = Infinity, maxX = -Infinity;
  let minZ = Infinity, maxZ = -Infinity;
  for (const g of geos) {
    const p = g.attributes.position;
    for (let i = 0; i < p.count; i++) {
      const x = p.getX(i), y = p.getY(i), z = p.getZ(i);
      if (y < minY) minY = y;
      if (y > maxY) maxY = y;
      if (x < minX) minX = x;
      if (x > maxX) maxX = x;
      if (z < minZ) minZ = z;
      if (z > maxZ) maxZ = z;
    }
  }
  const h = Math.max(maxY - minY, 1e-4);
  const scale = targetHeight / h;
  const cx = (minX + maxX) * 0.5;
  const cz = (minZ + maxZ) * 0.5;

  for (const g of geos) {
    const p = g.attributes.position;
    const aux = g.attributes.aAux;
    const extra = g.attributes.aExtra;
    for (let i = 0; i < p.count; i++) {
      p.setXYZ(
        i,
        (p.getX(i) - cx) * scale,
        (p.getY(i) - minY) * scale + offsetY,
        (p.getZ(i) - cz) * scale,
      );
      // Scale stored eye/mouth pivot coordinates in aAux for matId >= 1
      if (aux && extra && extra.getX(i) >= 0.5) {
        aux.setXYZ(
          i,
          (aux.getX(i) - cx) * scale,
          (aux.getY(i) - minY) * scale + offsetY,
          (aux.getZ(i) - cz) * scale,
        );
      }
    }
    p.needsUpdate = true;
    if (aux) aux.needsUpdate = true;
    g.computeBoundingBox();
    g.computeBoundingSphere();
  }
  return { scale, minY, maxY, cx, cz };
}

// ---------------------------------------------------------------------------
// Shared GLSL studio lighting, noise, and soft ground contact shadow/glow
// ---------------------------------------------------------------------------

export const GLSL_STUDIO_COMMON = /* glsl */ `
float hash31(vec3 p) {
  p = fract(p * 0.1031);
  p += dot(p, p.yzx + 33.33);
  return fract((p.x + p.y) * p.z);
}

float vnoise3(vec3 p) {
  vec3 i = floor(p);
  vec3 f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  float n000 = hash31(i + vec3(0.0, 0.0, 0.0));
  float n100 = hash31(i + vec3(1.0, 0.0, 0.0));
  float n010 = hash31(i + vec3(0.0, 1.0, 0.0));
  float n110 = hash31(i + vec3(1.0, 1.0, 0.0));
  float n001 = hash31(i + vec3(0.0, 0.0, 1.0));
  float n101 = hash31(i + vec3(1.0, 0.0, 1.0));
  float n011 = hash31(i + vec3(0.0, 1.0, 1.0));
  float n111 = hash31(i + vec3(1.0, 1.0, 1.0));
  float nx00 = mix(n000, n100, f.x);
  float nx10 = mix(n010, n110, f.x);
  float nx01 = mix(n001, n101, f.x);
  float nx11 = mix(n011, n111, f.x);
  return mix(mix(nx00, nx10, f.y), mix(nx01, nx11, f.y), f.z);
}

float fbm3(vec3 p) {
  float v = 0.0;
  float a = 0.5;
  for (int i = 0; i < 3; i++) {
    v += a * vnoise3(p);
    p = p * 2.04 + vec3(13.7, 5.3, 9.1);
    a *= 0.5;
  }
  return v;
}

float studioSoftbox(vec3 d, vec3 dir, vec2 halfSize, float softness) {
  vec3 z = normalize(dir);
  vec3 up = abs(z.y) > 0.95 ? vec3(0.0, 0.0, 1.0) : vec3(0.0, 1.0, 0.0);
  vec3 x = normalize(cross(up, z));
  vec3 y = cross(z, x);
  float k = dot(d, z);
  if (k <= 0.05) return 0.0;
  vec2 uv = vec2(dot(d, x), dot(d, y)) / k;
  vec2 q = abs(uv) - halfSize;
  float dist = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0);
  return 1.0 - smoothstep(-softness, softness, dist);
}

// Procedural studio environment dome tuned for light and dark pages
vec3 sampleStudioEnv(vec3 d, float dark, float roughness) {
  float h = clamp(d.y * 0.5 + 0.5, 0.0, 1.0);
  // Light: warm cream-lilac zenith, soft cool sky horizon, bright clean table bounce
  vec3 skyTopL = vec3(0.99, 0.96, 0.98);
  vec3 skyMidL = vec3(0.84, 0.82, 0.94);
  vec3 skyBotL = vec3(0.76, 0.73, 0.88);
  vec3 envL = mix(skyBotL, mix(skyMidL, skyTopL, smoothstep(0.35, 0.95, h)), smoothstep(0.05, 0.65, h));

  // Dark: deep velvety twilight violet-slate with crisp gallery rim lights
  vec3 skyTopD = vec3(0.28, 0.24, 0.42);
  vec3 skyMidD = vec3(0.14, 0.13, 0.24);
  vec3 skyBotD = vec3(0.08, 0.08, 0.15);
  vec3 envD = mix(skyBotD, mix(skyMidD, skyTopD, smoothstep(0.35, 0.95, h)), smoothstep(0.05, 0.65, h));

  vec3 col = mix(envL, envD, dark);

  // Studio floor bounce split (gives realistic glassy horizon contrast)
  float floorMask = smoothstep(0.06, -0.14, d.y);
  col *= mix(1.0, mix(0.84, 0.72, dark), floorMask);

  // Two sculpted studio softboxes (matching Argyle orb signature + rim strip)
  float soft = mix(0.06, 0.42, roughness);
  float sbKey = studioSoftbox(d, vec3(-0.52, 0.56, 0.64), vec2(0.36, 0.24), soft);
  float sbRim = studioSoftbox(d, vec3(0.76, 0.34, 0.44), vec2(0.14, 0.38), soft * 1.1);
  float sbBack = studioSoftbox(d, vec3(0.28, 0.62, -0.72), vec2(0.45, 0.22), soft * 1.3);

  vec3 keyCol = mix(vec3(1.00, 0.98, 0.96), vec3(0.96, 0.92, 1.00), dark);
  vec3 rimCol = mix(vec3(0.92, 0.90, 1.00), vec3(0.84, 0.74, 1.00), dark);
  col += keyCol * sbKey * mix(0.85, 1.15, dark) * (1.0 - roughness * 0.55);
  col += rimCol * sbRim * mix(0.55, 0.95, dark) * (1.0 - roughness * 0.5);
  col += vec3(0.95, 0.90, 1.00) * sbBack * mix(0.45, 0.85, dark) * (1.0 - roughness * 0.45);
  return col;
}

// Filmic tone curve + gamma-safe soft shoulder (keeps pastels creamy, never clipped neon)
vec3 softTonemap(vec3 c) {
  c = max(c, 0.0);
  return (c * (2.51 * c + 0.03)) / (c * (2.43 * c + 0.59) + 0.14);
}
`;

/**
 * Soft transparent contact shadow / caustic / floating glow disc sitting at y = 0.
 * Fades strictly to alpha = 0 well before the geometry edge (zero visible plate).
 */
export function buildGroundContact(THREE, {
  radius = 0.46,
  y = 0.0005,
  mode = 'shadow', // 'shadow' | 'caustic' | 'glow'
  dark = false,
}) {
  const geo = new THREE.PlaneGeometry(radius * 2, radius * 2, 1, 1);
  geo.rotateX(-Math.PI / 2);
  geo.translate(0, y, 0);

  const modeId = mode === 'caustic' ? 1.0 : mode === 'glow' ? 2.0 : 0.0;

  const mat = new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    uniforms: {
      uDark: { value: dark ? 1.0 : 0.0 },
      uMode: { value: modeId },
      uPulse: { value: 0.0 },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv * 2.0 - 1.0;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      precision highp float;
      uniform float uDark;
      uniform float uMode;
      uniform float uPulse;
      varying vec2 vUv;

      void main() {
        // Slightly elliptical to match organic stance
        vec2 q = vec2(vUv.x * 0.96, vUv.y * 1.06);
        float r = length(q);
        // Guaranteed zero at r >= 0.96 -> no visible quad edge ever
        float edgeFade = 1.0 - smoothstep(0.62, 0.96, r);
        float soft = exp(-r * r * 4.4) * edgeFade;
        float core = exp(-r * r * 11.0) * edgeFade;

        vec3 col = vec3(0.0);
        float alpha = 0.0;

        if (uMode < 0.5) {
          // Soft ambient contact shadow (Mochi)
          vec3 shL = vec3(0.26, 0.21, 0.42);
          vec3 shD = vec3(0.04, 0.03, 0.09);
          col = mix(shL, shD, uDark);
          alpha = (soft * 0.24 + core * 0.22) * mix(1.0, 0.85, uDark);
        } else if (uMode < 1.5) {
          // Glass contact shadow + focused inner lavender caustic pool (Drop)
          vec3 shL = vec3(0.28, 0.20, 0.48);
          vec3 shD = vec3(0.05, 0.03, 0.12);
          vec3 causL = vec3(0.76, 0.62, 1.00);
          vec3 causD = vec3(0.64, 0.46, 0.98);
          float causSpot = exp(-dot(q - vec2(0.08, -0.06), q - vec2(0.08, -0.06)) * 18.0) * edgeFade;
          float shadowA = (soft * 0.26 + core * 0.14) * mix(1.0, 0.65, uDark);
          float causA = causSpot * mix(0.26, 0.34, uDark);
          alpha = clamp(shadowA + causA, 0.0, 0.55);
          col = mix(mix(shL, shD, uDark), mix(causL, causD, uDark), clamp(causA / max(alpha, 1e-4) * 1.25, 0.0, 1.0));
        } else {
      // Floating warm-lavender lantern contact glow + soft grounding shadow on light (Lantern)
          float pulse = 1.0 + 0.08 * uPulse;
          vec3 glowL = vec3(0.76, 0.60, 0.96);
          vec3 warmL = vec3(1.00, 0.86, 0.68);
          vec3 glowD = vec3(0.62, 0.48, 0.94);
          vec3 warmD = vec3(1.00, 0.80, 0.56);

          vec3 glowCol = mix(mix(glowL, glowD, uDark), mix(warmL, warmD, uDark), smoothstep(0.0, 0.85, core));
          // Soft diffused ambient grounding shadow blended smoothly on light (no bullseye ring)
          vec3 shL = vec3(0.46, 0.38, 0.66);
          float glowA = (soft * 0.30 + core * 0.24) * pulse * mix(0.78, 0.96, uDark);
          float shA = soft * 0.14 * (1.0 - uDark) * smoothstep(0.08, 0.55, r);
          alpha = clamp(glowA + shA, 0.0, 0.58);
          col = mix(glowCol, shL, clamp(shA / max(alpha, 1e-4) * 0.65, 0.0, 0.5));
        }

        if (alpha < 0.002) discard;
        gl_FragColor = vec4(col, alpha);
      }
    `,
  });

  const mesh = new THREE.Mesh(geo, mat);
  mesh.name = 'ground_contact';
  mesh.renderOrder = -1;
  return { mesh, geo, mat };
}

/** Standard deterministic pose curve helper shared across all 3 directions. */
export function computePoseParams(name, t = 0, level = 0) {
  const lv = clamp(Number.isFinite(level) ? level : 0, 0, 1);
  const time = Number.isFinite(t) ? t : 0;
  const p = {
    bobY: 0,
    tiltZ: 0,
    tiltX: 0,
    turnY: 0,
    squash: 0,
    blink: 0,
    mouthOpen: lv,
    smile: 0,
    eyeMood: 0,    // 0 idle, 1 listening, 2 thinking, 3 speaking, 4 done, 5 couldnt, 6 asking
    gazeX: 0,
    gazeY: 0,
    glowBoost: 0,
  };

  if (name === 'idle') {
    p.bobY = Math.sin(time * 1.9) * 0.008;
    p.tiltZ = Math.sin(time * 0.95) * 0.025;
    p.squash = Math.sin(time * 1.9 - 0.5) * 0.012;
    // Occasional gentle blink every ~4.6 s (only when t > 0 so t=0 still is wide awake & warm)
    const cyc = time % 4.6;
    if (time > 0.2 && cyc > 4.38) {
      const b = Math.sin(((cyc - 4.38) / 0.22) * Math.PI);
      p.blink = clamp(b, 0, 1);
    }
  } else if (name === 'listening') {
    p.eyeMood = 1;
    p.tiltZ = 0.09 + Math.sin(time * 2.4) * 0.02;
    p.tiltX = -0.05;
    p.bobY = 0.012 + Math.sin(time * 3.1) * 0.008;
    p.glowBoost = 0.35;
  } else if (name === 'thinking') {
    p.eyeMood = 2;
    p.tiltZ = -0.08 + Math.sin(time * 1.5) * 0.03;
    p.tiltX = -0.08;
    p.gazeX = 0.28 * Math.cos(time * 1.2);
    p.gazeY = 0.26;
    p.glowBoost = 0.45;
  } else if (name === 'speaking') {
    p.eyeMood = 3;
    p.bobY = lv * 0.016 + Math.sin(time * 4.0) * 0.006;
    p.squash = lv * 0.035;
    p.tiltZ = Math.sin(time * 2.6) * 0.04;
    p.glowBoost = 0.25 + lv * 0.55;
  } else if (name === 'done') {
    p.eyeMood = 4;
    p.bobY = Math.abs(Math.sin(time * 5.0)) * 0.03;
    p.smile = 0.9;
    p.blink = 0.32;
    p.glowBoost = 0.5;
  } else if (name === 'couldnt') {
    p.eyeMood = 5;
    p.tiltZ = -0.11;
    p.tiltX = 0.09;
    p.gazeY = -0.18;
    p.smile = -0.6;
    p.blink = 0.25;
  } else if (name === 'asking') {
    p.eyeMood = 6;
    p.tiltZ = 0.13;
    p.tiltX = -0.04;
    p.gazeX = 0.12;
    p.glowBoost = 0.25;
  }
  return p;
}

/** Recursively dispose every geometry, material, and texture under `root`. */
export function disposeCharacter(root) {
  const geos = new Set();
  const mats = new Set();
  const texs = new Set();
  root.traverse((obj) => {
    if (obj.geometry) geos.add(obj.geometry);
    if (obj.material) {
      const list = Array.isArray(obj.material) ? obj.material : [obj.material];
      for (const m of list) {
        mats.add(m);
        if (m.uniforms) {
          for (const u of Object.values(m.uniforms)) {
            if (u && u.value && typeof u.value.dispose === 'function') texs.add(u.value);
          }
        }
      }
    }
  });
  for (const t of texs) t.dispose();
  for (const m of mats) m.dispose();
  for (const g of geos) g.dispose();
}
