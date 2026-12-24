// Shared full-height fireplace body. Coordinates and dimensions are in feet.
// Injected helpers preserve the caller's material, pick and bake registries.
// Obstacles are {side: 'left'|'right', gap} records already clipped to the
// projection's height/depth band. halfW identifies the face they are relative to.
export function fireplaceEnds(halfW, overhang, obstacles = []) {
  const ends = { left: overhang, right: overhang };
  for (const { side, gap } of obstacles || []) {
    if ((side === 'left' || side === 'right') && Number.isFinite(gap)) ends[side] = Math.min(ends[side], Math.max(0, gap));
  }
  return ends;
}

// Shared stone and mantel fallback roles for fireplace finishes and cards.
export function fireplaceRoles(kit, onMissing = () => {}) {
  const m = kit.materials || {};
  function pick(preferred, fallback) {
    for (const role of preferred) {
      if (m[role]) return role;
      onMissing(role);
    }
    return fallback;
  }
  return {stone:pick(['base', 'porch_brick'], 'siding'),
    mantel:pick(['retaining_timber', 'door', 'fence'], 'trim')};
}

// cells.roofEdges partitions the top into roof/ceiling planes. faces supplies
// the roof group and the host surface/polygon for exposed batten tests. The
// caller supplies framing objects, beam height and a lazy roof fallback; the
// shared body never looks up porch records or changes the active pick owner.
export function buildFireplaceBody(ctx, input) {
  const {
    THREE, boxGeometry, clipPolyHalfPlane, polyArea2D, lowestRoofAbove, supportCap, ROOF_THICKNESS,
    FASCIA, sectionHeight, contains, bumpOutShedPitch, fireplaceShedChecks, fireplaceErrors, notes,
    roofTrianglePieces, fireplaceOpeningBase, PORCH_FIREPLACE, material, materialSlot,
    materialSlotAsset, mat, surfaceRef, materialKit, tier, materials, mergeParts, tagPart, mesh,
    roofRef, roofLevel, kindRef, kindMat, roofGeometry, quad,
  } = ctx;
  const {
    frame, parsed, floor, cells, placement, obstacles = {}, ref, seed: fpSeed, group, bakePrefix, faces,
    battenObstacles, first, buildingId, framingBottom, flatCeilingZ, sections, allSections,
    roofFallback, framing, beamBottom, fpSurroundRole, fpMantelRole, fireboxMat,
    upperRole = 'siding', upperSurface = null, roomChase = null, outsideRole = 'siding', bottom = floor, ground,
  } = input;
  const local = { [first.id]: group, roof: faces.roofGroup };
  const getRoofEdges2D = () => cells.roofEdges;

  const W = frame.length, D = roomChase ? Math.max(roomChase.wallDepth, frame.firebox.depth_ft + PORCH_FIREPLACE.backFt) : frame.depth_ft, halfW = W / 2;
  const front = roomChase ? .015 : 0;
  const bodyRear = roomChase ? -roomChase.wallDepth : -D;
  let chaseTopLimit = roomChase?.top;
  const zVec = new THREE.Vector3(frame.inward[0], 0, -frame.inward[1]).normalize();
  const yVec = new THREE.Vector3(0, 1, 0);
  const xVec = new THREE.Vector3().crossVectors(yVec, zVec).normalize();
  const fpMatrix = new THREE.Matrix4().makeBasis(xVec, yVec, zVec).setPosition(frame.face[0], 0, -frame.face[1]);
  const planPt = (lx, lz) => [
    frame.face[0] + xVec.x * lx + zVec.x * lz,
    frame.face[1] - xVec.z * lx - zVec.z * lz,
  ];
  const battenFaces = new Map();
  // Collect only the body's outward perimeter faces, in its local frame.
  // Roof-cell seams and horizontal caps must never grow battens.
  const collectBattenFace = (bucket, p, n, i) => {
    if (bucket !== outsideParts && bucket !== upperParts) return;
    const nx = Math.round(n.getX(i)), nz = Math.round(n.getZ(i));
    if (Math.abs(n.getY(i)) > 1e-4 || Math.abs(nx) + Math.abs(nz) !== 1) return;
    const axis = nx ? 0 : 2, plane = nx ? nx * halfW : nz < 0 ? -(roomChase && bucket === outsideParts ? roomChase.depth : D) : front;
    const points = [i, i + 1, i + 2].map(j => [p.getX(j), p.getY(j), p.getZ(j)]);
    if (!points.every(v => Math.abs(v[axis] - plane) < 1e-4)) return;
    if (!battenFaces.has(bucket)) battenFaces.set(bucket, new Map());
    const faces = battenFaces.get(bucket), key = `${nx}:${nz}`;
    if (!faces.has(key)) faces.set(key, { nx, nz, plane, triangles: [] });
    faces.get(key).triangles.push(points.map(v => [v[nx ? 2 : 0], v[1]]));
  };
  // Route before transforming: normals and coordinates are still in the
  // fireplace frame. Keep every triangle's winding, UVs and flat normal.
  const routeFpGeometry = (g, bucket, router) => {
    if (!router) {
      g.applyMatrix4(fpMatrix);
      bucket.push(g);
      return;
    }
    const ni = g.index ? g.toNonIndexed() : g;
    const p = ni.attributes.position, n = ni.attributes.normal, u = ni.attributes.uv;
    const groups = new Map();
    for (let i = 0; i < p.count; i += 3) {
      const routed = router(n.getX(i), n.getY(i), n.getZ(i),
        (p.getX(i) + p.getX(i + 1) + p.getX(i + 2)) / 3,
        (p.getY(i) + p.getY(i + 1) + p.getY(i + 2)) / 3,
        (p.getZ(i) + p.getZ(i + 1) + p.getZ(i + 2)) / 3);
      if (routed === false) continue; // Buried host/contact face.
      const target = routed || bucket;
      collectBattenFace(target, p, n, i);
      if (!groups.has(target)) groups.set(target, { pos: [], norm: [], uv: [] });
      const row = groups.get(target);
      for (let j = i; j < i + 3; j++) {
        row.pos.push(p.getX(j), p.getY(j), p.getZ(j));
        row.norm.push(n.getX(j), n.getY(j), n.getZ(j));
        row.uv.push(u.getX(j), u.getY(j));
      }
    }
    if (ni !== g) ni.dispose();
    g.dispose();
    for (const [target, row] of groups) {
      const part = new THREE.BufferGeometry();
      part.setAttribute('position', new THREE.Float32BufferAttribute(row.pos, 3));
      part.setAttribute('normal', new THREE.Float32BufferAttribute(row.norm, 3));
      part.setAttribute('uv', new THREE.Float32BufferAttribute(row.uv, 2));
      part.applyMatrix4(fpMatrix);
      target.push(part);
    }
  };
  const addFpBox = (bucket, x0, x1, y0, y1, z0, z1, { skipBottom = false, router = null } = {}) => {
    const bw = x1 - x0, bh = y1 - y0, bd = z1 - z0;
    if (bw <= 1e-5 || bh <= 1e-5 || bd <= 1e-5) return;
    let g = boxGeometry(bw, bh, bd).translate((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2);
    const uv = g.attributes.uv, normal = g.attributes.normal;
    for (let i = 0; i < uv.count; i++) {
      const nx = Math.abs(normal.getX(i)), ny = Math.abs(normal.getY(i));
      if (nx > 0.5) uv.setXY(i, uv.getX(i) + z0, uv.getY(i) + y0);
      else if (ny > 0.5) uv.setXY(i, uv.getX(i) + x0, uv.getY(i) + z0);
      else uv.setXY(i, uv.getX(i) + x0, uv.getY(i) + y0);
    }
    if (skipBottom) {
      const ni = g.index ? g.toNonIndexed() : g;
      const p = ni.attributes.position, n = ni.attributes.normal, u = ni.attributes.uv;
      const keepPos = [], keepNorm = [], keepUv = [];
      for (let i = 0; i < p.count; i += 3) {
        if (n.getY(i) < -0.5) continue;
        for (let j = i; j < i + 3; j++) {
          keepPos.push(p.getX(j), p.getY(j), p.getZ(j));
          keepNorm.push(n.getX(j), n.getY(j), n.getZ(j));
          keepUv.push(u.getX(j), u.getY(j));
        }
      }
      if (ni !== g) ni.dispose();
      g.dispose();
      g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.Float32BufferAttribute(keepPos, 3));
      g.setAttribute('normal', new THREE.Float32BufferAttribute(keepNorm, 3));
      g.setAttribute('uv', new THREE.Float32BufferAttribute(keepUv, 2));
    }
    routeFpGeometry(g, bucket, router);
  };
  const addFpQuad = (bucket, p0, p1, p2, p3, u0, u1, u2, u3) => {
    const g = new THREE.BufferGeometry();
    const pos = new Float32Array([...p0, ...p1, ...p2, ...p0, ...p2, ...p3]);
    const uvs = new Float32Array([...u0, ...u1, ...u2, ...u0, ...u2, ...u3]);
    g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
    g.computeVertexNormals();
    g.applyMatrix4(fpMatrix);
    bucket.push(g);
  };
  // Convex vertical prism in local fireplace (lx, lz) coordinates from yBot up to topYs[i].
  const addFpPrism = (bucket, poly, yBot, topYs, router = null) => {
    if (poly.length < 3) return;
    const tops = topYs.map(y => Math.max(yBot, y));
    if (Math.max(...tops) <= yBot + 1e-5) return;
    let signedArea = 0;
    for (let i = 0; i < poly.length; i++) {
      const p = poly[i], q = poly[(i + 1) % poly.length];
      signedArea += p[0] * q[1] - q[0] * p[1];
    }
    const pts = signedArea < 0 ? [...poly].reverse() : poly;
    const ys = signedArea < 0 ? [...tops].reverse() : tops;
    const pos = [], uvs = [];
    const tri = (a, c, d, ua, uc, ud) => {
      pos.push(...a, ...c, ...d);
      uvs.push(...ua, ...uc, ...ud);
    };
    for (let i = 0; i < pts.length; i++) {
      const j = (i + 1) % pts.length;
      const p0 = pts[i], p1 = pts[j], y0 = ys[i], y1 = ys[j];
      if (y0 <= yBot + 1e-6 && y1 <= yBot + 1e-6) continue;
      const dx = p1[0] - p0[0], dz = p1[1] - p0[1];
      const len = Math.hypot(dx, dz);
      if (len < 1e-6) continue;
      let u0, u1;
      if (Math.abs(dz) < 1e-5) { u0 = p0[0]; u1 = p1[0]; }
      else if (Math.abs(dx) < 1e-5) { u0 = p0[1]; u1 = p1[1]; }
      else { u0 = 0; u1 = len; }
      const b0 = [p0[0], yBot, p0[1]], b1 = [p1[0], yBot, p1[1]];
      const t0 = [p0[0], y0, p0[1]], t1 = [p1[0], y1, p1[1]];
      if (y0 > yBot + 1e-6 && y1 > yBot + 1e-6) {
        tri(b1, b0, t0, [u1, yBot], [u0, yBot], [u0, y0]);
        tri(b1, t0, t1, [u1, yBot], [u0, y0], [u1, y1]);
      } else if (y0 > yBot + 1e-6) {
        tri(b1, b0, t0, [u1, yBot], [u0, yBot], [u0, y0]);
      } else {
        tri(b1, b0, t1, [u1, yBot], [u0, yBot], [u1, y1]);
      }
    }
    const t0 = [pts[0][0], ys[0], pts[0][1]];
    const b0 = [pts[0][0], yBot, pts[0][1]];
    for (let i = 1; i + 1 < pts.length; i++) {
      const p1 = pts[i], p2 = pts[i + 1];
      tri(t0, [p2[0], ys[i + 1], p2[1]], [p1[0], ys[i], p1[1]], pts[0], p2, p1);
      tri(b0, [p1[0], yBot, p1[1]], [p2[0], yBot, p2[1]], pts[0], p1, p2);
    }
    if (!pos.length) return;
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
    g.computeVertexNormals();
    routeFpGeometry(g, bucket, router);
  };
  const localPt = (px, py) => {
    const dx = px - frame.face[0], dy = py - frame.face[1];
    return [dx * xVec.x - dy * xVec.z, dx * zVec.x - dy * zVec.z];
  };

  // Bottom height: porch floor for inset; cantilevered at porch floor framing bottom for bump-out.
  const isBumpOut = placement === 'bump_out';
  const zBot = isBumpOut ? framingBottom : placement === 'freestanding' ? bottom : floor;

  // Partition the fireplace footprint at roof-plane/ridge/eave intersections
  // so ridges, valleys, slope breaks and eave edges are followed exactly
  // without gaps or wedges poking above the roof surface.
  const roofUnderAt = (lx, lz, heightAt = cells.heightAt) => {
    const [px, py] = planPt(lx, lz);
    if (heightAt) return heightAt(px, py);
    const r = lowestRoofAbove(sections, px, py, floor);
    if (r !== null && r !== undefined) return supportCap(px, py, floor, r - ROOF_THICKNESS);
    const sup = supportCap(px, py, floor, Infinity);
    return Number.isFinite(sup) ? sup : null;
  };
  const chaseRoofUnderAt = (lx, lz) => roofUnderAt(lx, lz, cells.chaseHeightAt || cells.heightAt);
  const evalPlane = (pl, p) => pl.a * p[0] + pl.b * p[1] + pl.c;
  const segHitsRect = (ax, az, bx, bz) => {
    let t0 = 0, t1 = 1;
    const dx = bx - ax, dz = bz - az;
    for (const [p, q] of [
      [-dx, ax - (-halfW - 1e-4)], [dx, (halfW + 1e-4) - ax],
      [-dz, az - (-(roomChase?.depth ?? D) - 1e-4)], [dz, front + 1e-4 - az],
    ]) {
      if (Math.abs(p) < 1e-10) { if (q < 0) return false; }
      else {
        const t = q / p;
        if (p < 0) { if (t > t1) return false; if (t > t0) t0 = t; }
        else { if (t < t0) return false; if (t < t1) t1 = t; }
      }
    }
    return t0 <= t1;
  };
  const splitLines = [];
  const seenLines = new Set();
  for (const [a, c] of getRoofEdges2D()) {
    const [ax, az] = localPt(a[0], a[1]), [bx, bz] = localPt(c[0], c[1]);
    const len = Math.hypot(bx - ax, bz - az);
    if (len < 1e-6 || !segHitsRect(ax, az, bx, bz)) continue;
    let nx = -(bz - az) / len, nz = (bx - ax) / len;
    if (nx < -1e-7 || (Math.abs(nx) <= 1e-7 && nz < 0)) { nx = -nx; nz = -nz; }
    const d = nx * ax + nz * az;
    const key = `${Math.round(nx * 1e4)},${Math.round(nz * 1e4)},${Math.round(d * 1e4)}`;
    if (seenLines.has(key)) continue;
    seenLines.add(key);
    splitLines.push([nx, nz, d]);
  }
  const partitionCells = footprint => {
    let cells2D = [footprint];
    for (const [nx, nz, d] of splitLines) {
      const next = [];
      for (const poly of cells2D) {
        let mn = Infinity, mx = -Infinity;
        for (const p of poly) {
          const v = nx * p[0] + nz * p[1] - d;
          if (v < mn) mn = v;
          if (v > mx) mx = v;
        }
        if (mn >= -1e-5 || mx <= 1e-5) { next.push(poly); continue; }
        const neg = clipPolyHalfPlane(poly, nx, nz, d);
        const pos = clipPolyHalfPlane(poly, -nx, -nz, -d);
        if (neg.length >= 3 && polyArea2D(neg) > 1e-6) next.push(neg);
        if (pos.length >= 3 && polyArea2D(pos) > 1e-6) next.push(pos);
      }
      cells2D = next;
    }
    return cells2D;
  };
  const cells2D = partitionCells([[-halfW, bodyRear], [halfW, bodyRear], [halfW, front], [-halfW, front]]);
  const fitCellPlane = (poly, heightAt = roofUnderAt) => {
    const n = poly.length;
    let cx = 0, cz = 0;
    for (const p of poly) { cx += p[0]; cz += p[1]; }
    cx /= n; cz /= n;
    const zc = heightAt(cx, cz);
    if (zc == null) return null;
    let bestArea = 0, p1 = null, p2 = null;
    for (let i = 0; i < n; i++) {
      const a = poly[i], c = poly[(i + 1) % n];
      const area = Math.abs((a[0] - cx) * (c[1] - cz) - (a[1] - cz) * (c[0] - cx));
      if (area > bestArea) {
        bestArea = area;
        p1 = [cx + (a[0] - cx) * 0.5, cz + (a[1] - cz) * 0.5];
        p2 = [cx + (c[0] - cx) * 0.5, cz + (c[1] - cz) * 0.5];
      }
    }
    if (!p1 || bestArea < 1e-10) return { a: 0, b: 0, c: zc };
    const z1 = heightAt(p1[0], p1[1]), z2 = heightAt(p2[0], p2[1]);
    if (z1 == null || z2 == null) return { a: 0, b: 0, c: zc };
    const dx1 = p1[0] - cx, dz1 = p1[1] - cz, dy1 = z1 - zc;
    const dx2 = p2[0] - cx, dz2 = p2[1] - cz, dy2 = z2 - zc;
    const det = dx1 * dz2 - dz1 * dx2;
    if (Math.abs(det) < 1e-10) return { a: 0, b: 0, c: zc };
    const A = (dy1 * dz2 - dz1 * dy2) / det;
    const B = (dx1 * dy2 - dy1 * dx2) / det;
    return { a: A, b: B, c: zc - A * cx - B * cz };
  };
  const capCellsAtZ = (items, limitZ) => {
    const out = [];
    for (const item of items) {
      const zs = item.poly.map(p => evalPlane(item.plane, p));
      const mn = Math.min(...zs), mx = Math.max(...zs);
      if (mx <= limitZ + 1e-5) { out.push(item); continue; }
      if (mn >= limitZ - 1e-5) { out.push({ ...item, plane: { a: 0, b: 0, c: limitZ } }); continue; }
      const { a, b: pb, c } = item.plane;
      const low = clipPolyHalfPlane(item.poly, a, pb, limitZ - c);
      const high = clipPolyHalfPlane(item.poly, -a, -pb, c - limitZ);
      if (low.length >= 3 && polyArea2D(low) > 1e-6) out.push({ ...item, poly: low });
      if (high.length >= 3 && polyArea2D(high) > 1e-6) out.push({ ...item, poly: high, plane: { a: 0, b: 0, c: limitZ } });
    }
    return out;
  };
  let cellItems = cells2D.map(poly => {
    const plane = fitCellPlane(poly);
    return { poly, plane, covered: !!plane };
  });
  let shedRoofSpec = null;
  if (placement === 'freestanding') {
    cellItems = [{poly:[[-halfW,-D],[halfW,-D],[halfW,0],[-halfW,0]],plane:{a:0,b:0,c:floor+parsed.height_ft}}];
  } else if (placement === 'breast' || placement === 'flush') {
    // Room bodies have a defined plane even without a roof. Flat ceilings
    // cap roof cells; vaulted rooms retain the actual underside cell planes.
    cellItems = cellItems.map(item => ({ ...item, plane: item.plane ||
      { a: 0, b: 0, c: flatCeilingZ ?? first.elevation + first.ceiling } }));
    if (flatCeilingZ !== undefined) cellItems = capCellsAtZ(cellItems, flatCeilingZ);
  } else if (placement === 'inset') {
    const fallbackZ = Number.isFinite(beamBottom) ? beamBottom : first.elevation + first.ceiling;
    cellItems = cellItems.map(item => item.covered ? item : { ...item, plane: { a: 0, b: 0, c: fallbackZ } });
    if (flatCeilingZ !== undefined) cellItems = capCellsAtZ(cellItems, flatCeilingZ);
  } else if (placement === 'bump_out') {
    const hasUncovered = cellItems.some(item => !item.covered);
    if (hasUncovered) {
      const SHED_OVERHANG_FT = 0.5;
      const SHED_TUCK_FT = 0.08;
      const SHED_CLEAR_FT = 0.02;
      const SHED_THICK_FT = FASCIA.depthFt;
      let roofSec = null, bestSecZ = Infinity;
      for (const lzProbe of [0.5, 0.05, -0.05]) {
        for (const lxProbe of [0, -halfW * 0.5, halfW * 0.5]) {
          const [px, py] = planPt(lxProbe, lzProbe);
          for (const s of allSections) {
            const z = sectionHeight(s, px, py);
            if (z !== null && z > floor + 1e-4 && z < bestSecZ) { bestSecZ = z; roofSec = s; }
          }
        }
        if (roofSec) break;
      }
      if (!roofSec) {
        roofSec = roofFallback();
      }
      const roofSecIndex = roofSec ? allSections.indexOf(roofSec) : -1;
      const shedPitch = (roofSec && roofSec.kind !== 'flat' && (roofSec.pitch || 0) > 1e-4) ? roofSec.pitch : 4;
      const lxMin = -halfW - SHED_OVERHANG_FT, lxMax = halfW + SHED_OVERHANG_FT;
      const lzLow = -D - SHED_OVERHANG_FT;
      let lzEave = -D;
      for (const item of cellItems) if (!item.covered) {
        for (const p of item.poly) if (p[1] > lzEave) lzEave = p[1];
      }
      lzEave = Math.min(0, lzEave);
      const lzHigh = Math.min(0, lzEave + SHED_TUCK_FT);
      let minFasciaBot = Infinity;
      const lxSamples = [-halfW, 0, halfW];
      for (let k = 0; k <= 16; k++) lxSamples.push(lxMin + (lxMax - lxMin) * (k / 16));
      const lzSamples = [lzEave + 1e-3, lzHigh];
      for (const lzS of lzSamples) {
        for (const lxS of lxSamples) {
          const [px, py] = planPt(lxS, lzS);
          const r = lowestRoofAbove(allSections, px, py, floor);
          if (r !== null && r !== undefined) {
            minFasciaBot = Math.min(minFasciaBot, r - FASCIA.depthFt);
          }
        }
      }
      if (!Number.isFinite(minFasciaBot)) {
        minFasciaBot = Number.isFinite(beamBottom) ? beamBottom : first.elevation + first.ceiling;
      }
      const zHighTop = minFasciaBot - SHED_CLEAR_FT;
      const shedRun = lzHigh - lzLow;
      const shedCheck = bumpOutShedPitch(zHighTop, SHED_THICK_FT, framingBottom, shedRun, shedPitch);
      fireplaceShedChecks.set(`${buildingId}:${ref}`, shedCheck);
      const effShedSlope = shedCheck.slope;
      const zLowTop = zHighTop - effShedSlope * shedRun;
      if (shedCheck.error) {
        notes.push(shedCheck.error);
        fireplaceErrors.set(`${buildingId}:${ref}`, shedCheck.error);
      }
      const shedUnderPlane = { a: 0, b: effShedSlope, c: (zHighTop - SHED_THICK_FT) - effShedSlope * lzHigh };
      cellItems = cellItems.map(item => item.covered ? item : { ...item, plane: shedUnderPlane });
      const clipMinZ = zLowTop - SHED_THICK_FT < framingBottom - 1e-9 ? framingBottom : null;
      shedRoofSpec = { roofSec, roofSecIndex, lxMin, lxMax, lzLow, lzHigh, zHighTop, zLowTop, thick: SHED_THICK_FT, clipMinZ };
    }
  }

  let minTop = Infinity, maxTop = -Infinity;
  for (const item of cellItems) for (const p of item.poly) {
    const z = evalPlane(item.plane, p);
    if (z < minTop) minTop = z;
    if (z > maxTop) maxTop = z;
  }
  if (!cellItems.length || maxTop <= zBot + 1e-4) {
    return null;
  }
  // The fireplace owns its full-height body. Cut framing at those
  // exact roof/ceiling cells, including coplanar tops: inset beams
  // and deep-eave boxing must not run through it. Keep the same
  // geometry objects/attributes for picks, UV offsets and batching.
  for (const object of framing) {
    const geometry = object.geometry, p = geometry.attributes.position;
    const attrs = Object.entries(geometry.attributes), output = Object.fromEntries(attrs.map(([name]) => [name, []]));
    const idx = geometry.index?.array;
    let changed = false;
    for (let i = 0; i < (idx?.length ?? p.count); i += 3) {
      const ids = [0, 1, 2].map(j => idx ? idx[i + j] : i + j);
      const tri = ids.map(j => [...localPt(p.getX(j), -p.getZ(j)), p.getY(j)]);
      const cutters = [];
      for (const item of cellItems) {
        let overlap = [[0, 0], [1, 0], [0, 1]];
        const cut = distances => {
          overlap = clipPolyHalfPlane(overlap, distances[1] - distances[0], distances[2] - distances[0], -distances[0]);
        };
        for (let j = 0; j < item.poly.length && overlap.length; j++) {
          const a = item.poly[j], c = item.poly[(j + 1) % item.poly.length];
          cut(tri.map(q => (c[1] - a[1]) * (q[0] - a[0]) - (c[0] - a[0]) * (q[1] - a[1])));
        }
        if (!overlap.length) continue;
        cut(tri.map(q => q[2] - evalPlane(item.plane, q) - 1e-5));
        if (!overlap.length) continue;
        cut(tri.map(q => zBot - q[2]));
        if (overlap.length >= 3 && polyArea2D(overlap) > 1e-10) cutters.push(overlap);
      }
      const pieces = cutters.length ? roofTrianglePieces([[0, 0], [1, 0], [0, 1]], cutters) : [[[0, 0], [1, 0], [0, 1]]];
      changed ||= cutters.length > 0;
      for (const piece of pieces) for (let j = 1; j + 1 < piece.length; j++)
        for (const [u, v] of [piece[0], piece[j], piece[j + 1]]) for (const [name, attr] of attrs)
          for (let k = 0; k < attr.itemSize; k++) output[name].push(
            (1 - u - v) * attr.array[ids[0] * attr.itemSize + k]
            + u * attr.array[ids[1] * attr.itemSize + k] + v * attr.array[ids[2] * attr.itemSize + k]);
    }
    if (changed) {
      geometry.setIndex(null);
      for (const [name, attr] of attrs) geometry.setAttribute(name, new THREE.Float32BufferAttribute(output[name], attr.itemSize));
      geometry.computeBoundingBox(); geometry.computeBoundingSphere();
    }
  }
  const surroundLevel = floor + parsed.surround_ft;
  const surroundTop = Math.max(zBot, Math.min(minTop, surroundLevel));
  const fbBot = fireplaceOpeningBase(floor, parsed);
  const fbTop = Math.min(surroundTop, fbBot + frame.firebox.height_ft);
  const fbW = frame.firebox.width_ft, fbH = fbTop - fbBot, fbD = frame.firebox.depth_ft;
  const hasFirebox = fbW > 1e-4 && fbH > 1e-4 && fbD > 1e-4;
  const band = hasFirebox ? (parsed.band_in || 0) / 12 : 0;
  const bandHalf = Math.min(halfW, fbW / 2 + band), bandTop = fbTop + band;

  const surroundParts = [], upperParts = [], outsideParts = [], fireboxParts = [], mantelParts = [], hearthParts = [];
  // Route whole inner box faces: portions behind the back or above the
  // jambs are buried. This preserves geometry/UVs without extra draws.
  // Model inserts keep their existing surround-lined opening.
  const bodyRouter = (nx, ny, nz, lx, ly, lz) => {
    // With a band the complete front is tiled below, across both material
    // slots. Remove the old front faces, retaining the opening's recess.
    if (band && nz > .5 && Math.abs(lz - front) < 1e-4) return false;
    if (hasFirebox && (!parsed.model || band) && lz <= front + 1e-4 && lz >= -D - 1e-4) {
      if (parsed.model && band) {
        // The base box's wide top is buried except inside the opening. Emit
        // that exposed floor separately below, with the chase lining material.
        if (ny > .5 && Math.abs(ly - fbBot) < 1e-4) return false;
        if (nz > .5 && Math.abs(lz + fbD) < 1e-4
            && Math.abs(lx) <= fbW / 2 + 1e-4 && ly >= fbBot - 1e-4 && ly <= fbTop + 1e-4)
          return surroundParts;
      }
      const jamb = ly >= fbBot - 1e-4 && ly <= fbTop + 1e-4
        && ((nx > .5 && Math.abs(lx + fbW / 2) < 1e-4)
          || (nx < -.5 && Math.abs(lx - fbW / 2) < 1e-4));
      const lintel = ny < -.5 && Math.abs(ly - fbTop) < 1e-4;
      if (jamb || lintel) return parsed.model ? surroundParts : fireboxParts;
    }
    // Room firebox lining belongs to its interior slot. Its rear is buried in
    // the host/chase; only the separate exterior prism receives Outside.
    if (placement === 'freestanding') {
      if (ny > .5 && Math.abs(ly - (floor+parsed.height_ft)) < 1e-4) return upperParts;
      if (nz < -.5 && Math.abs(lz+D)<1e-4 || Math.abs(nx)>.5 && Math.abs(Math.abs(lx)-halfW)<1e-4) return outsideParts;
      if (nz > .5 && Math.abs(lz-front)<1e-4) return surroundParts;
      return null;
    }
    if ((roomChase || placement === 'breast') && nz < -.5 && Math.abs(ny) < 1e-4 && Math.abs(nx) < 1e-4) return false;
    if (roomChase || placement === 'breast') return null;
    if (Math.abs(ny) > 1e-4) return null;
    if (nz < -1e-4 || (isBumpOut && Math.abs(nx) > .5 && Math.abs(lx) >= halfW - 1e-4)) return outsideParts;
    return null;
  };
  const bodyBox = (bucket, x0, x1, y0, y1, z0, z1, options = {}) =>
    addFpBox(band && bucket === surroundParts ? upperParts : bucket, x0, x1, y0, y1, z0, z1 === 0 ? front : z1, { ...options, router: bodyRouter });
  if (!hasFirebox) {
    bodyBox(surroundParts, -halfW, halfW, zBot, surroundTop, bodyRear, 0, { skipBottom: isBumpOut });
  } else {
    const hasBaseBand = fbBot > zBot + 1e-4;
    if (hasBaseBand) bodyBox(surroundParts, -halfW, halfW, zBot, fbBot, bodyRear, 0, { skipBottom: isBumpOut });
    if (hasBaseBand && parsed.model && band) {
      const rear = Math.max(bodyRear, -fbD);
      addFpQuad(surroundParts, [-fbW/2,fbBot,rear], [-fbW/2,fbBot,front],
        [fbW/2,fbBot,front], [fbW/2,fbBot,rear], [0,rear],[0,front],[fbW,front],[fbW,rear]);
    }
    const skipAtFbBot = isBumpOut && !hasBaseBand;
    bodyBox(surroundParts, -halfW, -fbW / 2, fbBot, fbTop, bodyRear, 0, { skipBottom: skipAtFbBot });
    bodyBox(surroundParts, fbW / 2, halfW, fbBot, fbTop, bodyRear, 0, { skipBottom: skipAtFbBot });
    if (parsed.model) {
      bodyBox(surroundParts, -fbW / 2, fbW / 2, fbBot, fbTop, -D, -fbD, { skipBottom: skipAtFbBot });
    } else {
      const backFront = Math.max(-D + 0.01, -fbD - 0.01);
      bodyBox(surroundParts, -fbW / 2, fbW / 2, fbBot, fbTop, -D, backFront, { skipBottom: skipAtFbBot });
      // Plain near-black firebox back (+Z facing into porch) and floor (+Y facing up).
      addFpQuad(
        fireboxParts,
        [-fbW / 2, fbBot, -fbD], [fbW / 2, fbBot, -fbD],
        [fbW / 2, fbTop, -fbD], [-fbW / 2, fbTop, -fbD],
        [0, 0], [fbW, 0], [fbW, fbH], [0, fbH],
      );
      const floorY = fbBot + 0.005;
      addFpQuad(
        fireboxParts,
        [-fbW / 2, floorY, -fbD], [-fbW / 2, floorY, 0],
        [fbW / 2, floorY, 0], [fbW / 2, floorY, -fbD],
        [0, 0], [0, fbD], [fbW, fbD], [fbW, 0],
      );
    }
    if (surroundTop > fbTop + 1e-4) bodyBox(surroundParts, -halfW, halfW, fbTop, surroundTop, bodyRear, 0);
    if (roomChase && -fbD < bodyRear - 1e-5) {
      // Only the opening lining enters the chase. Full-width surround stays
      // inside the host wall, clear of exterior siding and its roof clip.
      const lining = parsed.model ? surroundParts : fireboxParts;
      addFpQuad(lining, [-fbW/2,fbBot,-fbD], [-fbW/2,fbTop,-fbD],
        [-fbW/2,fbTop,bodyRear], [-fbW/2,fbBot,bodyRear], [0,0],[0,fbH],[fbD+bodyRear,fbH],[fbD+bodyRear,0]);
      addFpQuad(lining, [fbW/2,fbBot,bodyRear], [fbW/2,fbTop,bodyRear],
        [fbW/2,fbTop,-fbD], [fbW/2,fbBot,-fbD], [0,0],[0,fbH],[fbD+bodyRear,fbH],[fbD+bodyRear,0]);
      addFpQuad(lining, [-fbW/2,fbTop,-fbD], [fbW/2,fbTop,-fbD],
        [fbW/2,fbTop,bodyRear], [-fbW/2,fbTop,bodyRear], [0,0],[fbW,0],[fbW,fbD+bodyRear],[0,fbD+bodyRear]);
      if (parsed.model) addFpQuad(lining, [-fbW/2,fbBot,-fbD], [-fbW/2,fbBot,bodyRear],
        [fbW/2,fbBot,bodyRear], [fbW/2,fbBot,-fbD], [0,0],[0,fbD+bodyRear],[fbW,fbD+bodyRear],[fbW,0]);
    }
  }
  if (isBumpOut) {
    // Close the cantilevered underside at framingBottom in Outside.
    addFpQuad(
      outsideParts,
      [-halfW, zBot, -D], [halfW, zBot, -D],
      [halfW, zBot, 0], [-halfW, zBot, 0],
      [0, 0], [W, 0], [W, D], [0, D],
    );
  }

  // Upper wall (and any sloped surround extension) above surroundTop up to partitioned roof cells.
  if (maxTop > surroundTop + 1e-4) {
    if (maxTop - minTop <= 1e-4) {
      const targetBucket = surroundLevel >= maxTop - 1e-4 ? surroundParts : upperParts;
      bodyBox(targetBucket, -halfW, halfW, surroundTop, maxTop, bodyRear, 0);
    } else if (surroundLevel > surroundTop + 1e-4) {
      const surroundCells = capCellsAtZ(cellItems, surroundLevel);
      for (const item of surroundCells) {
        addFpPrism(band ? upperParts : surroundParts, item.poly, surroundTop, item.poly.map(p => evalPlane(item.plane, p)), bodyRouter);
      }
      if (maxTop > surroundLevel + 1e-4) {
        for (const item of cellItems) {
          const zs = item.poly.map(p => evalPlane(item.plane, p));
          if (Math.max(...zs) <= surroundLevel + 1e-4) continue;
          const abovePoly = Math.min(...zs) >= surroundLevel - 1e-5
            ? item.poly
            : clipPolyHalfPlane(item.poly, -item.plane.a, -item.plane.b, item.plane.c - surroundLevel);
          if (abovePoly.length >= 3 && polyArea2D(abovePoly) > 1e-6) {
            addFpPrism(upperParts, abovePoly, surroundLevel, abovePoly.map(p => evalPlane(item.plane, p)), bodyRouter);
          }
        }
      }
    } else {
      for (const item of cellItems) {
        addFpPrism(upperParts, item.poly, surroundTop, item.poly.map(p => evalPlane(item.plane, p)), bodyRouter);
      }
    }
  }

  if (band) {
    // Tile the whole face with a common X/Y grid. Every material boundary
    // shares its vertices; roof-cell boundaries and opening edges also split
    // the neighbouring rectangles, including the sloped ceiling tips.
    const spans = [];
    for (const item of cellItems) {
      const xs = item.poly.filter(p => Math.abs(p[1] - front) < 1e-5).map(p => p[0]);
      if (xs.length >= 2) spans.push({lo:Math.min(...xs),hi:Math.max(...xs),plane:item.plane});
    }
    const ys = [...new Set([zBot, fbBot, fbTop, bandTop, surroundTop, minTop, maxTop])].sort((a,b)=>a-b);
    const xs = [-halfW, -bandHalf, -fbW/2, fbW/2, bandHalf, halfW, ...spans.flatMap(s=>[s.lo,s.hi])];
    for (const s of spans) if (Math.abs(s.plane.a) > 1e-8) for (const y of ys) {
      const x = (y - s.plane.b * front - s.plane.c) / s.plane.a;
      if (x > s.lo && x < s.hi) xs.push(x);
    }
    const cuts = [...new Set(xs)].sort((a,b)=>a-b);
    for (let i=1;i<cuts.length;i++) for (let j=1;j<ys.length;j++) {
      const x0=cuts[i-1],x1=cuts[i],y0=ys[j-1],y1=ys[j],x=(x0+x1)/2,y=(y0+y1)/2;
      if (x1-x0 < 1e-5 || y1-y0 < 1e-5 || hasFirebox && Math.abs(x)<fbW/2 && y>fbBot && y<fbTop) continue;
      const s=spans.find(s=>x>s.lo-1e-6&&x<s.hi+1e-6);if(!s)continue;
      let poly=[[x0,y0],[x1,y0],[x1,y1],[x0,y1]];
      poly=clipPolyHalfPlane(poly,-s.plane.a,1,s.plane.b*front+s.plane.c);
      if(poly.length<3 || polyArea2D(poly)<1e-8)continue;
      const bucket=placement==='freestanding'||y>=fbBot && y<bandTop && Math.abs(x)<bandHalf ? surroundParts : upperParts;
      const pos=[],uv=[];
      for(let k=1;k+1<poly.length;k++)for(const p of [poly[0],poly[k],poly[k+1]]){pos.push(p[0],p[1],front);uv.push(...p);}
      const g=new THREE.BufferGeometry();
      g.setAttribute('position',new THREE.Float32BufferAttribute(pos,3));
      g.setAttribute('uv',new THREE.Float32BufferAttribute(uv,2));g.computeVertexNormals();
      routeFpGeometry(g,bucket,()=>bucket);
    }
  }

  const hearthEnds = fireplaceEnds(fbW / 2, PORCH_FIREPLACE.hearthOverhangFt, obstacles.hearth);
  let fullMantel = null;
  if (parsed.mantel) {
    const mTop = floor + parsed.mantel.height_in / 12;
    const mBot = mTop - parsed.mantel.thick_in / 12;
    const mD = parsed.mantel.depth_in / 12;
    if (parsed.mantel.style === 'full') {
      const inner = Math.min(halfW, fbW / 2 + (band || PORCH_FIREPLACE.fireboxMarginFt));
      const desired = inner + 6/12;
      const legEnds = fireplaceEnds(halfW, Math.max(0, desired-halfW), obstacles.legs);
      const left = Math.min(desired, halfW+legEnds.left), right = Math.min(desired, halfW+legEnds.right);
      if (parsed.hearth) {
        hearthEnds.left = fireplaceEnds(fbW/2, Math.max(fbW/2,left)-fbW/2+PORCH_FIREPLACE.hearthOverhangFt, obstacles.hearth).left;
        hearthEnds.right = fireplaceEnds(fbW/2, Math.max(fbW/2,right)-fbW/2+PORCH_FIREPLACE.hearthOverhangFt, obstacles.hearth).right;
      }
      // A clipped hearth may leave just one leg unsupported. That leg seats
      // on the floor; partial overlap is not enough to raise its whole base.
      const hearthTop = parsed.hearth ? floor+Math.max(1.5,parsed.hearth.raise_in)/12 : floor;
      const leftBottom = left <= fbW/2+hearthEnds.left+1e-7 ? hearthTop : floor;
      const rightBottom = right <= fbW/2+hearthEnds.right+1e-7 ? hearthTop : floor;
      addFpBox(mantelParts,-left,-inner,leftBottom,mBot,0,front+2/12);
      addFpBox(mantelParts,inner,right,rightBottom,mBot,0,front+2/12);
      const friezeBottom = fbTop + (band || PORCH_FIREPLACE.fireboxMarginFt);
      const hasFrieze = mBot-friezeBottom >= 2/12-1e-9;
      if (hasFrieze) addFpBox(mantelParts,-inner,inner,friezeBottom,mBot,0,front+1/12);
      fullMantel = { inner, left, right, leftBottom, rightBottom, mBot, friezeBottom, hasFrieze };
      const shelfLeft = fireplaceEnds(halfW, Math.max(halfW,left)-halfW+PORCH_FIREPLACE.mantelOverhangFt, obstacles.mantel).left;
      const shelfRight = fireplaceEnds(halfW, Math.max(halfW,right)-halfW+PORCH_FIREPLACE.mantelOverhangFt, obstacles.mantel).right;
      addFpBox(mantelParts,-halfW-shelfLeft,halfW+shelfRight,mBot,mTop,0,mD);
    } else {
      const ends = fireplaceEnds(halfW, PORCH_FIREPLACE.mantelOverhangFt, obstacles.mantel);
      addFpBox(mantelParts, -(halfW + ends.left), halfW + ends.right, mBot, mTop, 0, mD);
    }
  }
  if (roomChase) {
    const footprint = [[-halfW, -roomChase.depth], [halfW, -roomChase.depth],
      [halfW, -roomChase.wallDepth], [-halfW, -roomChase.wallDepth]];
    let chaseCells = partitionCells(footprint).map(poly => ({poly, plane:fitCellPlane(poly, chaseRoofUnderAt)}));
    const covered = chaseCells.filter(item=>item.plane);
    if (covered.length && covered.length < chaseCells.length) {
      let obstacleTop = Infinity;
      // One flat cap over the entire partly covered footprint. Reusing the
      // rectangle also removes roof-cell T-junctions from caps and sides.
      for (const item of covered) {
        const {poly,plane} = item;
        for (const p of poly) obstacleTop = Math.min(obstacleTop,evalPlane(plane,p));
        const centre = poly.reduce((a,p)=>[a[0]+p[0]/poly.length,a[1]+p[1]/poly.length],[0,0]);
        for (let i=0;i<poly.length;i++) {
          const a=poly[i],b=poly[(i+1)%poly.length],mid=[(a[0]+b[0])/2,(a[1]+b[1])/2];
          const dx=mid[0]-centre[0],dz=mid[1]-centre[1],len=Math.hypot(dx,dz);
          const perimeter = (Math.abs(Math.abs(a[0])-halfW)<1e-4&&Math.abs(a[0]-b[0])<1e-4)
            || (Math.abs(a[1]-b[1])<1e-4&&(Math.abs(a[1]+roomChase.depth)<1e-4||Math.abs(a[1]+roomChase.wallDepth)<1e-4));
          if (perimeter || !len || chaseRoofUnderAt(mid[0]+dx/len*.001,mid[1]+dz/len*.001)!=null) continue;
          const thickness=ROOF_THICKNESS*Math.sqrt(1+plane.a*plane.a+plane.b*plane.b);
          for (const p of [a,b]) obstacleTop=Math.min(obstacleTop,evalPlane(plane,p)+thickness-FASCIA.depthFt);
        }
      }
      // Actual exposed gutter runs, already resolved by the generator. Clip
      // their eave lines to the chase before considering their bottom height.
      for (const gutter of roomChase.gutters || []) {
        const a=localPt(...gutter.a),b=localPt(...gutter.b),dx=b[0]-a[0],dz=b[1]-a[1];
        let lo=0,hi=1;
        for (const [p,q] of [[-dx,a[0]+halfW],[dx,halfW-a[0]],[-dz,a[1]+roomChase.depth],[dz,-roomChase.wallDepth-a[1]]]) {
          if (Math.abs(p)<1e-10) {if(q<0){hi=-1;break;}}
          else if(p<0)lo=Math.max(lo,q/p);else hi=Math.min(hi,q/p);
        }
        if(lo<=hi)for(const t of [lo,hi])obstacleTop=Math.min(obstacleTop,gutter.a[2]+t*(gutter.b[2]-gutter.a[2]));
      }
      chaseTopLimit = Math.min(roomChase.top, obstacleTop - .02);
      chaseCells=[{poly:footprint,plane:{a:0,b:0,c:chaseTopLimit}}];
    } else {
      chaseCells=capCellsAtZ(chaseCells.map(item=>({...item,plane:item.plane||{a:0,b:0,c:roomChase.top}})),roomChase.top);
    }
    for (const item of chaseCells) {
      addFpPrism(outsideParts, item.poly, roomChase.bottom, item.poly.map(p=>evalPlane(item.plane,p)),
        (nx,ny,nz,lx,ly,lz)=>Math.abs(ny)>1e-4
          || (Math.abs(nx)>.5&&Math.abs(Math.abs(lx)-halfW)<1e-4)
          || (nz<-.5&&Math.abs(lz+roomChase.depth)<1e-4) ? outsideParts : false);
    }
    // Adjacent caps may belong to discontinuous roof sections. Close just the
    // height difference, never the buried partition down to the foundation.
    // Intersect collinear edges: clipping at wall top can split only one side.
    const edges = chaseCells.flatMap((item, cell) => {
      const area = item.poly.reduce((sum,p,i) => {const q=item.poly[(i+1)%item.poly.length];return sum+p[0]*q[1]-q[0]*p[1];},0);
      const poly = area < 0 ? [...item.poly].reverse() : item.poly;
      return poly.map((a,i) => ({a,b:poly[(i+1)%poly.length],plane:item.plane,cell}));
    });
    const capHeight = (edge,p) => Math.max(roomChase.bottom,evalPlane(edge.plane,p));
    for (let i=0;i<edges.length;i++) for (let j=i+1;j<edges.length;j++) {
      const e=edges[i],f=edges[j];
      if(e.cell===f.cell)continue;
      const dx=e.b[0]-e.a[0],dz=e.b[1]-e.a[1],len=Math.hypot(dx,dz);
      if(len<1e-6||[f.a,f.b].some(p=>Math.abs(dx*(p[1]-e.a[1])-dz*(p[0]-e.a[0]))/len>1e-5))continue;
      const along=p=>((p[0]-e.a[0])*dx+(p[1]-e.a[1])*dz)/(len*len);
      const lo=Math.max(0,Math.min(along(f.a),along(f.b))),hi=Math.min(1,Math.max(along(f.a),along(f.b)));
      if((hi-lo)*len<1e-5)continue;
      const at=t=>[e.a[0]+t*dx,e.a[1]+t*dz];
      const delta=t=>capHeight(e,at(t))-capHeight(f,at(t));
      const d0=delta(lo),d1=delta(hi);
      if(Math.max(Math.abs(d0),Math.abs(d1))<=1e-4)continue;
      const cuts=[lo,hi];
      if(d0*d1<0)cuts.splice(1,0,lo+(hi-lo)*d0/(d0-d1));
      for(let k=1;k<cuts.length;k++) {
        if(Math.max(Math.abs(delta(cuts[k-1])),Math.abs(delta(cuts[k])))<=1e-4)continue;
        let a=at(cuts[k-1]),b=at(cuts[k]);
        // A CCW cap edge points with the higher solid on its left.
        if(delta((cuts[k-1]+cuts[k])/2)<0)[a,b]=[b,a];
        const low=p=>Math.min(capHeight(e,p),capHeight(f,p)),high=p=>Math.max(capHeight(e,p),capHeight(f,p));
        const points=[[b[0],low(b),b[1]],[a[0],low(a),a[1]],
          [a[0],high(a),a[1]],[b[0],high(b),b[1]]];
        const width=(cuts[k]-cuts[k-1])*len;
        const uvs=[[width,low(b)],[0,low(a)],[0,high(a)],[width,high(b)]];
        const pos=[],uv=[];
        for(const ids of [[0,1,2],[0,2,3]]) {
          const [p,q,r]=ids.map(id=>new THREE.Vector3(...points[id]));
          if(q.sub(p).cross(r.sub(p)).lengthSq()<1e-12)continue;
          for(const id of ids){pos.push(...points[id]);uv.push(...uvs[id]);}
        }
        if(!pos.length)continue;
        const g=new THREE.BufferGeometry();
        g.setAttribute('position',new THREE.Float32BufferAttribute(pos,3));
        g.setAttribute('uv',new THREE.Float32BufferAttribute(uv,2));
        g.computeVertexNormals();
        routeFpGeometry(g,outsideParts,null);
      }
    }
  }
  if (parsed.hearth) {
    const hTop = floor + Math.max(1.5, parsed.hearth.raise_in) / 12;
    const hHalfW = fbW / 2;
    const hD = parsed.hearth.depth_in / 12;
    const left = -(hHalfW + hearthEnds.left), right = hHalfW + hearthEnds.right;
    const hBottom = placement === 'freestanding'
      ? Math.min(...[[left,0],[right,0],[right,hD],[left,hD]].map(p => ground(...planPt(...p)))) : floor;
    addFpBox(hearthParts, left, right, hBottom, hTop, 0, hD);
  }

  if (placement === 'freestanding' && parsed.chimney.height_ft > 0) {
    const w=Math.max(2,W*.5),d=Math.max(1.5,D-1),top=floor+parsed.height_ft,cap=top+parsed.chimney.height_ft;
    addFpBox(upperParts,-w/2,w/2,top,cap,-D/2-d/2,-D/2+d/2);
    addFpBox(upperParts,-w/2-2/12,w/2+2/12,cap,cap+4/12,-D/2-d/2-2/12,-D/2+d/2+2/12);
    addFpBox(fireboxParts,-4/12,4/12,cap+4/12,cap+4/12+.01,-D/2-4/12,-D/2+4/12);
  }

  const surroundMat = parsed.materials.surround
    ? material(() => materialSlot(parsed.materials.surround, fpSurroundRole, materialKit, tier, materials, mat))
    : mat(fpSurroundRole);
  const surroundRef = parsed.materials.surround
    ? surfaceRef(fpSurroundRole, null, parsed.materials.surround)
    : surfaceRef(fpSurroundRole);
  const upperMat = parsed.materials.upper
    ? material(() => materialSlot(parsed.materials.upper, upperRole, materialKit, tier, materials, mat))
    : upperSurface ? mat(upperRole, first, upperSurface) : mat(upperRole);
  const upperRef = parsed.materials.upper
    ? surfaceRef(upperRole, null, parsed.materials.upper)
    : upperSurface || surfaceRef(upperRole);
  const outsideMat = parsed.materials.outside
    ? material(() => materialSlot(parsed.materials.outside, outsideRole, materialKit, tier, materials, mat))
    : mat(outsideRole);
  const outsideRef = parsed.materials.outside
    ? surfaceRef(outsideRole, null, parsed.materials.outside)
    : surfaceRef(outsideRole);
  const mantelMat = parsed.materials.mantel
    ? material(() => materialSlot(parsed.materials.mantel, fpMantelRole, materialKit, tier, materials, mat))
    : mat(fpMantelRole);
  const mantelRef = parsed.materials.mantel
    ? surfaceRef(fpMantelRole, null, parsed.materials.mantel)
    : surfaceRef(fpMantelRole);
  const hearthMat = parsed.materials.hearth
    ? material(() => materialSlot(parsed.materials.hearth, fpSurroundRole, materialKit, tier, materials, mat))
    : surroundMat;
  const hearthRef = parsed.materials.hearth
    ? surfaceRef(fpSurroundRole, null, parsed.materials.hearth)
    : surroundRef;

  const addFpBattens = (bucket, slotRef, role = 'siding') => {
    const asset = materialSlotAsset(slotRef, role, materialKit);
    if (asset !== 'board_and_batten') return;
    for (const { nx, nz, plane, triangles } of battenFaces.get(bucket)?.values() || []) {
      if (placement === 'breast' && nz < 0) continue; // Buried against the host wall.
      const us = triangles.flatMap(t => t.map(p => p[0]));
      const start = Math.min(...us), end = Math.max(...us);
      // Probe just beyond the face centre in building-local plan feet.
      // Upper must face into the porch; Outside backs/bump-out sides
      // may face out, but neither slot may project into the house.
      const mid = (start + end) / 2;
      const probe = planPt(nx ? plane + nx * .1 : mid, nz ? plane + nz * .1 : mid);
      if (bucket === upperParts && !contains(faces.surface.polygon, probe)
        || battenObstacles.some(poly => contains(poly, probe))) continue;
      const basis = new THREE.Matrix4().makeBasis(
        new THREE.Vector3(nz, 0, -nx), yVec, new THREE.Vector3(nx, 0, nz),
      ).setPosition(nx ? plane : 0, 0, nz ? plane : 0);
      // A vertical slice through the routed triangles supplies the exact
      // lower/upper envelope, including roof ridges and slope breaks.
      const extent = (rows, u) => {
        const ys = [];
        for (const t of rows) for (let j = 0; j < t.length; j++) {
          const a = t[j], b = t[(j + 1) % t.length];
          if (Math.abs(a[0] - u) < 1e-5) ys.push(a[1]);
          if (Math.abs(b[0] - a[0]) > 1e-8 && u >= Math.min(a[0], b[0]) - 1e-5 && u <= Math.max(a[0], b[0]) + 1e-5) {
            const f = Math.max(0, Math.min(1, (u - a[0]) / (b[0] - a[0])));
            ys.push(a[1] + f * (b[1] - a[1]));
          }
        }
        return [Math.min(...ys), Math.max(...ys)];
      };
      for (let centre = start + .5; centre + .07 <= end + 1e-5; centre += 1) {
        const left = centre - .07, right = centre + .07;
        // Subtract horizontal bands from each convex interval before
        // joining its profile: a roof valley can leave separate tips.
        const bands = [];
        if (nz > 0) {
          if (hasFirebox && left < fbW / 2 && right > -fbW / 2) bands.push([fbBot, fbTop]);
          if (band && left < bandHalf && right > -bandHalf) bands.push([fbBot, bandTop]);
          if (parsed.mantel) {
            const top = floor + parsed.mantel.height_in / 12;
            bands.push([top - parsed.mantel.thick_in / 12, top]);
          }
          if (fullMantel) {
            const m = fullMantel;
            if (left < -m.inner && right > -m.left) bands.push([m.leftBottom, m.mBot]);
            if (left < m.right && right > m.inner) bands.push([m.rightBottom, m.mBot]);
            if (m.hasFrieze && left < m.inner && right > -m.inner) bands.push([m.friezeBottom, m.mBot]);
          }
          if (parsed.hearth && left < fbW / 2 + hearthEnds.right && right > -fbW / 2 - hearthEnds.left)
            bands.push([floor, floor + Math.max(1.5, parsed.hearth.raise_in) / 12]);
        }
        let ranges = [[-Infinity, Infinity]];
        for (const [bot, top] of bands) ranges = ranges.flatMap(([lo, hi]) =>
          top <= lo || bot >= hi ? [[lo, hi]] : [
            ...(bot > lo ? [[lo, bot]] : []), ...(top < hi ? [[top, hi]] : []),
          ]);
        // Between triangle vertices the envelope is linear. Evaluate
        // each interval using its own triangles so a roof step cannot
        // pull its neighbour's batten above that neighbour's top.
        const knots = [...new Set([left, right, ...us.filter(u => u > left + 1e-5 && u < right - 1e-5)])].sort((a, b) => a - b);
        const profiles = [];
        let activeProfiles = new Map();
        for (let k = 0; k + 1 < knots.length; k++) {
          const a = knots[k], b = knots[k + 1], mid = (a + b) / 2;
          const rows = triangles.filter(t => Math.min(...t.map(p => p[0])) <= mid && Math.max(...t.map(p => p[0])) >= mid);
          const previous = activeProfiles;
          activeProfiles = new Map();
          if (!rows.length) continue;
          const lo = extent(rows, a), hi = extent(rows, b);
          for (let r = 0; r < ranges.length; r++) {
            const [bot, top] = ranges[r];
            let poly = [[a, lo[0]], [b, hi[0]], [b, hi[1]], [a, lo[1]]];
            if (Number.isFinite(bot)) poly = clipPolyHalfPlane(poly, 0, -1, -bot);
            if (Number.isFinite(top)) poly = clipPolyHalfPlane(poly, 0, 1, top);
            if (poly.length < 3 || polyArea2D(poly) < 1e-6) continue;
            const xs = [...new Set(poly.map(p => p[0]))].sort((x, y) => x - y);
            const lower = [], upper = [];
            for (const u of xs) {
              const [low, high] = extent([poly], u);
              lower.push([u, low]); upper.push([u, high]);
            }
            // Join only across a shared vertical edge with positive
            // height, never across a gap, roof step or touching tip.
            let profile = previous.get(r);
            if (!profile || Math.abs(profile.lower.at(-1)[0] - lower[0][0]) > 1e-5
              || Math.abs(profile.lower.at(-1)[1] - lower[0][1]) > 1e-4
              || Math.abs(profile.upper.at(-1)[1] - upper[0][1]) > 1e-4 || upper[0][1] - lower[0][1] <= 1e-5) {
              profile = { lower: [], upper: [] };
              profiles.push(profile);
            }
            profile.lower.push(...lower); profile.upper.push(...upper);
            activeProfiles.set(r, profile);
          }
        }
        if (!profiles.length) continue;
        // Remove coincident and straight-line points introduced by box
        // bands and triangulation: a rectangular strip stays 12 tris.
        const simplify = points => {
          const out = [];
          for (const p of points) {
            if (out.length && Math.hypot(p[0] - out.at(-1)[0], p[1] - out.at(-1)[1]) < 1e-5) continue;
            while (out.length > 1) {
              const a = out.at(-2), b = out.at(-1);
              if (Math.abs((b[0] - a[0]) * (p[1] - b[1]) - (b[1] - a[1]) * (p[0] - b[0])) > 1e-5) break;
              out.pop();
            }
            out.push(p);
          }
          return out;
        };
        const polygons = profiles.map(({ lower, upper }) => [...simplify(lower), ...simplify(upper).reverse()]);
        for (const poly of polygons) {
          if (polyArea2D(poly) < 1e-6) continue;
          const shape = new THREE.Shape(poly.map(p => new THREE.Vector2((nz || -nx) * p[0], p[1])));
          const g = new THREE.ExtrudeGeometry(shape, { depth: .09, bevelEnabled: false, steps: 1, curveSegments: 1 });
          g.applyMatrix4(basis);
          const p = g.attributes.position, n = g.attributes.normal, uv = g.attributes.uv;
          if (roomChase && bucket === outsideParts) {
            // Battens stand proud of the cladding, so their outboard tips
            // need the roof cap at their own plan point as well.
            for (let i = 0; i < p.count; i++) p.setY(i, Math.min(p.getY(i), chaseTopLimit,
              chaseRoofUnderAt(p.getX(i), p.getZ(i)) ?? roomChase.top));
            g.computeVertexNormals();
          }
          for (let i = 0; i < p.count; i++) {
            if (Math.abs(n.getX(i)) > .5) uv.setXY(i, p.getZ(i), p.getY(i));
            else if (Math.abs(n.getY(i)) > .5) uv.setXY(i, p.getX(i), p.getZ(i));
            else uv.setXY(i, p.getX(i), p.getY(i));
          }
          g.applyMatrix4(fpMatrix);
          bucket.push(g);
        }
      }
    }
  };
  addFpBattens(outsideParts, parsed.materials.outside, outsideRole);
  addFpBattens(upperParts, parsed.materials.upper || upperSurface, upperRole);

  const emitFp = (parts, finish, matRef, bakePart) => {
    const geometry = mergeParts(parts);
    if (!geometry) return;
    tagPart(mesh(local[first.id], geometry, finish, null, fpSeed, matRef, bakePart), 'fireplace');
  };
  if (surroundParts.length) emitFp(surroundParts, surroundMat, surroundRef, `${bakePrefix}-surround`);
  if (upperParts.length) emitFp(upperParts, upperMat, upperRef, `${bakePrefix}-upper`);
  if (outsideParts.length) emitFp(outsideParts, outsideMat, outsideRef, `${bakePrefix}-outside`);
  if (fireboxParts.length) emitFp(fireboxParts, fireboxMat, null, `${bakePrefix}-firebox`);
  if (mantelParts.length) emitFp(mantelParts, mantelMat, mantelRef, `${bakePrefix}-mantel`);
  if (hearthParts.length) emitFp(hearthParts, hearthMat, hearthRef, `${bakePrefix}-hearth`);

  if (shedRoofSpec) {
    const { roofSec: rs, roofSecIndex, lxMin, lxMax, lzLow, lzHigh, zHighTop, zLowTop, thick, clipMinZ } = shedRoofSpec;
    const topPos = [], soffitPos = [], fasciaPos = [];
    if (clipMinZ == null) {
      const pLL = planPt(lxMin, lzLow), pRL = planPt(lxMax, lzLow);
      const pRH = planPt(lxMax, lzHigh), pLH = planPt(lxMin, lzHigh);
      const tLL = [...pLL, zLowTop], tRL = [...pRL, zLowTop], tRH = [...pRH, zHighTop], tLH = [...pLH, zHighTop];
      const bLL = [...pLL, zLowTop - thick], bRL = [...pRL, zLowTop - thick], bRH = [...pRH, zHighTop - thick], bLH = [...pLH, zHighTop - thick];
      quad(topPos, tLL, tLH, tRH, tRL);
      quad(soffitPos, bLL, bRL, bRH, bLH);
      quad(fasciaPos, bLL, tLL, tRL, bRL);
      quad(fasciaPos, bLH, tLH, tLL, bLL);
      quad(fasciaPos, bRL, tRL, tRH, bRH);
      quad(fasciaPos, bRH, tRH, tLH, bLH);
    } else {
      // Clip the (lz, z) profile against z >= clipMinZ so no vertex drops below framingBottom
      // while keeping the 1:12 top pitch intact.
      const rawProfile = [
        [lzLow, zLowTop - thick],
        [lzLow, zLowTop],
        [lzHigh, zHighTop],
        [lzHigh, zHighTop - thick],
      ];
      const clipped = [];
      for (let i = 0; i < rawProfile.length; i++) {
        const a = rawProfile[i], c = rawProfile[(i + 1) % rawProfile.length];
        const aIn = a[1] >= clipMinZ - 1e-9, cIn = c[1] >= clipMinZ - 1e-9;
        if (aIn && cIn) clipped.push([c[0], Math.max(clipMinZ, c[1])]);
        else if (aIn && !cIn) {
          const t = (clipMinZ - a[1]) / (c[1] - a[1]);
          clipped.push([a[0] + (c[0] - a[0]) * t, clipMinZ]);
        } else if (!aIn && cIn) {
          const t = (clipMinZ - a[1]) / (c[1] - a[1]);
          clipped.push([a[0] + (c[0] - a[0]) * t, clipMinZ], [c[0], Math.max(clipMinZ, c[1])]);
        }
      }
      const profile = clipped.filter((p, i) => {
        const q = clipped[(i + clipped.length - 1) % clipped.length];
        return Math.hypot(p[0] - q[0], p[1] - q[1]) > 1e-7;
      });
      if (profile.length >= 3) {
        const pt = (lx, [lz, z]) => [...planPt(lx, lz), Math.max(clipMinZ, z)];
        for (let i = 0; i < profile.length; i++) {
          const p0 = profile[i], p1 = profile[(i + 1) % profile.length];
          const dz = p1[0] - p0[0];
          const bucket = dz > 1e-6 ? topPos : dz < -1e-6 ? soffitPos : fasciaPos;
          quad(bucket, pt(lxMin, p0), pt(lxMin, p1), pt(lxMax, p1), pt(lxMax, p0));
        }
        for (let i = 1; i + 1 < profile.length; i++) {
          fasciaPos.push(...pt(lxMin, profile[0]), ...pt(lxMin, profile[i + 1]), ...pt(lxMin, profile[i]));
          fasciaPos.push(...pt(lxMax, profile[0]), ...pt(lxMax, profile[i]), ...pt(lxMax, profile[i + 1]));
        }
      }
    }
    const rRef = rs ? roofRef(rs) : surfaceRef('roof', first);
    const rMat = rs ? mat('roof', roofLevel(rs), rRef) : mat('roof', first);
    const fRef = rs ? kindRef('fascia', rs) : kindRef('fascia', faces.surface);
    const fMat = rs ? kindMat('fascia', rs) : kindMat('fascia', faces.surface);
    const sRef = rs ? kindRef('soffit', rs) : kindRef('soffit', faces.surface);
    const sMat = rs ? kindMat('soffit', rs) : kindMat('soffit', faces.surface);
    if (topPos.length) {
      const shedTop = tagPart(mesh(local.roof, roofGeometry(topPos), rMat, null, null, rRef, `${bakePrefix}-roof`), 'fireplace');
      if (shedTop) {
        shedTop.userData.bakePart = `${bakePrefix}-roof`;
        if (roofSecIndex >= 0) {
          shedTop.userData.eaveAttachment = roofSecIndex;
          shedTop.userData.eaveAttachmentKey = `${buildingId}:${ref}`;
        }
      }
    }
    if (soffitPos.length) {
      const shedSoffit = tagPart(mesh(local.roof, roofGeometry(soffitPos), sMat, null, null, sRef, `${bakePrefix}-roof-soffit`), 'fireplace');
      if (shedSoffit) shedSoffit.userData.bakePart = `${bakePrefix}-roof-soffit`;
    }
    if (fasciaPos.length) {
      const shedFascia = tagPart(mesh(local.roof, roofGeometry(fasciaPos, true), fMat, null, null, fRef, `${bakePrefix}-roof-fascia`), 'fireplace');
      if (shedFascia) shedFascia.userData.bakePart = `${bakePrefix}-roof-fascia`;
    }
  }
  return { hasFirebox, fbW, fbH, fbD, fbBot, fpMatrix };
}
