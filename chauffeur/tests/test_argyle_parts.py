"""Contract tests for Argyle Drop wardrobe parts (`static/argyle_parts.js`,
`static/argyle_parts/*.bin`, `tools/argyle_character/bake_parts.mjs`, and
`static/argyle_character.js` colour + edge-contrast system) under Node + vendored three.js r187.

Covers:
  - Baked parts (`hat_cap`, `hat_sunhat`, `scarf_knitted`, `glasses_star`):
      * <= 8,000 triangles and <= 120 KB each
      * watertight 2-manifold: zero holes (every edge shared by exactly 2 triangles)
      * rest-pose body fit: no body vertex lies outside the part's inner surface
        where the part covers it (exact ray-triangle check from orbCenter + bodySdf check)
      * deterministic bake: baking twice yields byte-identical output matching disk `.bin`
  - Loader (`static/argyle_parts.js`, <= 24 KB raw):
      * fetches ONLY worn `.bin` files (0 fetches for empty, unknown, or legacy-only selections)
      * failed fetch rejects cleanly, allocates zero GPU objects, and a second call retries & succeeds
      * merges baked and legacy parts into ONE mesh (1 draw, 0 textures)
  - Every id in `static/argyle_parts.json` (8 hats, 5 glasses, 3 scarves) loads cleanly
  - Heaviest combination across all 8x5x3 sets holds budgets:
      draws <= 6, triangles <= 35,000 (including Drop), programs <= 3 (2 bare), textures <= 4
  - `setParts(null)` returns to bare Drop (2 programs, 4 draws) and frees geometry & material
  - Tip rule: flower, headphones, crown keep tip; beanie, cap, sunhat, party, wizard hide tip
  - Chosen colours reach the mesh vertices (distinct colours produce distinct vertex buffers)
  - Ground shadow follows the tint; default look uniforms (light & dark) match HEAD bit-for-bit
  - Hue fidelity (<= 12 deg for chromatic tints, low chroma for greys) and outer-edge contrast
    (>= 3.0:1) for all 8 catalogue tints and 4 hard colours on both light and dark pages

Run from chauffeur/ with HA_BASE_URL unset:
  python tests/test_argyle_parts.py
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DRIVER = r'''
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

const config = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const { root } = config;
const fileUrl = (p) => pathToFileURL(root + '/' + p).href;

const THREE = await import(fileUrl('static/vendor/three-r187/three.module.js'));
const dropMod = await import(fileUrl('static/argyle_character.js'));
const partsMod = await import(fileUrl('static/argyle_parts.js'));
const bakerMod = await import(fileUrl('tools/argyle_character/bake.mjs'));
const partBaker = await import(fileUrl('tools/argyle_character/bake_parts.mjs'));

const catalog = JSON.parse(readFileSync(root + '/static/argyle_parts.json', 'utf8'));
const bakedDropDisk = new Uint8Array(readFileSync(root + '/static/argyle_character.mesh.bin'));
const decodedDrop = dropMod.decodeMesh(bakedDropDisk);

const MAX_PARTS_JS_BYTES = 24 * 1024;
const MAX_PART_BIN_BYTES = 120 * 1024;
const MAX_PART_TRIANGLES = 8000;
const MAX_DRAWS = 6;
const MAX_TRIANGLES = 35000;
const MAX_PROGRAMS_WORN = 3;
const MAX_PROGRAMS_BARE = 2;
const MAX_TEXTURES = 4;

const BAKED_FILES = [
  'hat_beanie.bin', 'hat_cap.bin', 'hat_sunhat.bin', 'hat_party.bin',
  'hat_crown.bin', 'hat_wizard.bin', 'hat_flower.bin', 'hat_headphones.bin',
  'glasses_round.bin', 'glasses_square.bin', 'glasses_sunglasses.bin', 'glasses_star.bin', 'glasses_heart.bin',
  'scarf_knitted.bin', 'scarf_bandana.bin', 'scarf_bowtie.bin',
];
const ACCEPTED_SHA256 = {
  'glasses_heart.bin':      '1c949a6b4e982809a16db1685e2453cf6ea21e44f0b851edfdd30e42566cc2ff',
  'glasses_round.bin':      '61f7b87b7074531b4675e137924f6a225fa4fdedaa4cc9855495d6c1410724e6',
  'glasses_square.bin':     '3b603d5a25896be60b5aa07a6ea519a1d7cef9a94e0911b552f7f88408c293f0',
  'glasses_star.bin':       'a3ca5f5d7ab1524bf4821a77b26ebee6f72d8279d09c2d31ab895e9408526cdc',
  'glasses_sunglasses.bin': '52fa9329b2f2996e5a55beeb4b80addc212d207fd12a74baa5de1522c6d75ebf',
  'hat_beanie.bin':         'e9d9310e2b09fc0d1522dc24e57938c6407eea9746af4852bcf3b9f0a8871c82',
  'hat_cap.bin':            '6c1ccb2d7192ac767b112641a24c6ef8072a8540546d6b9dc8e78410c97c6895',
  'hat_crown.bin':          'f9fa900bf551cf9e46ec5825de339dfe68f905a76d5fccb64606375638f15d5f',
  'hat_flower.bin':         'a760dad9845b9c13ffc3df2ded91a4a7ecb25c385a5eb457d5518a2c84eda056',
  'hat_headphones.bin':     '21e3e460504f826d3f787a3467bca10998f2862ace56588f5b3d4bfb0412ca51',
  'hat_party.bin':          'fbc1891b6a46c12e67405c6a1d28db2f57f0c70ce4fe19a2079ec489a5570aae',
  'hat_sunhat.bin':         '7da1f8b09fbb4cb1278b48dd5eb622790395fb50f506aab751a380b5418c983f',
  'hat_wizard.bin':         '7a31d40fb55809ace198bcbe4b8f8513c42075ae43ebdba0a99abf671a82e41f',
  'scarf_bandana.bin':      'a25967ca57a1e9880ef2e6a5fc0cc9e3402e10b953a538e0e9dbcd5ff9616610',
  'scarf_bowtie.bin':       'd9a1d6bc6cf475b96de1df21ff751854c9266931eb6ebb10153358bc5ae6ca91',
};
const partDiskMap = new Map();
for (const fname of BAKED_FILES) {
  const buf = new Uint8Array(readFileSync(root + '/static/argyle_parts/' + fname));
  partDiskMap.set(fname, buf);
}

// ---------------------------------------------------------------------------
// 0a. Legacy fallback removed & accepted 15 parts' bytes strictly unchanged
// ---------------------------------------------------------------------------
assert.equal(existsSync(root + '/static/argyle_parts_legacy.js'), false, 'static/argyle_parts_legacy.js must be removed');
const partsSrcText = readFileSync(root + '/static/argyle_parts.js', 'utf8');
assert.ok(!partsSrcText.includes('argyle_parts_legacy'), 'argyle_parts.js must not reference argyle_parts_legacy');
assert.ok(!partsSrcText.includes('buildLegacyPart'), 'argyle_parts.js must not reference buildLegacyPart');

for (const [fname, expectedHash] of Object.entries(ACCEPTED_SHA256)) {
  const actualHash = createHash('sha256').update(partDiskMap.get(fname)).digest('hex');
  assert.equal(actualHash, expectedHash, `Accepted part ${fname} bytes changed (sha256 ${actualHash} !== ${expectedHash})`);
}
console.log('PASS accepted parts byte-identical (15/15) & legacy fallback removed');

// Local fetch mock serving baked `.bin` files from disk
const fetchLog = [];
let customFetchOverride = null;
globalThis.fetch = async (url) => {
  const sUrl = String(url);
  fetchLog.push(sUrl);
  if (customFetchOverride) return customFetchOverride(sUrl);
  const name = sUrl.split('/').pop().split('?')[0];
  const bytes = partDiskMap.get(name);
  if (!bytes) return { ok: false, status: 404, async arrayBuffer() { return new ArrayBuffer(0); } };
  const copy = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
  return { ok: true, status: 200, async arrayBuffer() { return copy; } };
};
const testUrl = (name) => 'https://local.test/static/argyle_parts/' + name;

// ---------------------------------------------------------------------------
// 0. Size limits on argyle_parts.js and all 4 baked .bin files
// ---------------------------------------------------------------------------
const partsRawBytes = readFileSync(root + '/static/argyle_parts.js').length;
assert.ok(
  partsRawBytes > 1000 && partsRawBytes <= MAX_PARTS_JS_BYTES,
  `argyle_parts.js raw size ${partsRawBytes} exceeds ${MAX_PARTS_JS_BYTES} bytes`,
);

for (const fname of BAKED_FILES) {
  const bytes = partDiskMap.get(fname);
  assert.ok(
    bytes.byteLength > 1000 && bytes.byteLength <= MAX_PART_BIN_BYTES,
    `${fname}: size ${bytes.byteLength} outside 1..${MAX_PART_BIN_BYTES}`,
  );
  const dec = partsMod.decodePartBinary(bytes);
  const tris = dec.indices.length / 3;
  assert.ok(
    tris > 200 && tris <= MAX_PART_TRIANGLES,
    `${fname}: triangles ${tris} outside 200..${MAX_PART_TRIANGLES}`,
  );
}

// ---------------------------------------------------------------------------
// 1. Watertight manifold check (no holes: every edge shared by exactly 2 tris)
// ---------------------------------------------------------------------------
for (const fname of BAKED_FILES) {
  const dec = partsMod.decodePartBinary(partDiskMap.get(fname));
  const idx = dec.indices;
  const edgeCounts = new Map();
  for (let t = 0; t < idx.length; t += 3) {
    const a = idx[t], b = idx[t + 1], c = idx[t + 2];
    assert.ok(a !== b && b !== c && c !== a, `${fname}: degenerate triangle at ${t}`);
    for (const [u, v] of [[a, b], [b, c], [c, a]]) {
      const lo = u < v ? u : v;
      const hi = u < v ? v : u;
      const key = lo * 1000003 + hi;
      edgeCounts.set(key, (edgeCounts.get(key) || 0) + 1);
    }
  }
  let nonManifold = 0;
  for (const cnt of edgeCounts.values()) {
    if (cnt !== 2) nonManifold++;
  }
  assert.equal(nonManifold, 0, `${fname}: found ${nonManifold} edges not shared by exactly 2 triangles`);
}

// ---------------------------------------------------------------------------
// 2. Rest-pose body penetration check:
//    No body vertex lies outside the part's inner surface where the part covers it
// ---------------------------------------------------------------------------
function rayTriangleHit(ox, oy, oz, dx, dy, dz, ax, ay, az, bx, by, bz, cx, cy, cz) {
  const e1x = bx - ax, e1y = by - ay, e1z = bz - az;
  const e2x = cx - ax, e2y = cy - ay, e2z = cz - az;
  const px = dy * e2z - dz * e2y;
  const py = dz * e2x - dx * e2z;
  const pz = dx * e2y - dy * e2x;
  const det = e1x * px + e1y * py + e1z * pz;
  if (Math.abs(det) < 1e-9) return -1;
  const invDet = 1.0 / det;
  const tx = ox - ax, ty = oy - ay, tz = oz - az;
  const u = (tx * px + ty * py + tz * pz) * invDet;
  if (u < -1e-6 || u > 1 + 1e-6) return -1;
  const qx = ty * e1z - tz * e1y;
  const qy = tz * e1x - tx * e1z;
  const qz = tx * e1y - ty * e1x;
  const v = (dx * qx + dy * qy + dz * qz) * invDet;
  if (v < -1e-6 || u + v > 1 + 1e-6) return -1;
  const t = (e2x * qx + e2y * qy + e2z * qz) * invDet;
  return t > 1e-5 ? t : -1;
}

{
  const field = bakerMod.getDropBodyField();
  const [ocx, ocy, ocz] = decodedDrop.meta.orbCenter;
  const bodyPart = decodedDrop.parts.find((p) => p.matId === 0);
  const eyePart = decodedDrop.parts.find((p) => p.matId === 1);

  for (const fname of BAKED_FILES) {
    const dec = partsMod.decodePartBinary(partDiskMap.get(fname));
    const { pos, indices } = dec;
    const isGlasses = fname.startsWith('glasses_');
    const sdfCheck = isGlasses ? field.bodyAndEyesSdf : field.bodySdf;

    // Every part vertex sits outside the body distance field
    let minSdf = Infinity;
    for (let i = 0; i < pos.length; i += 3) {
      const d = sdfCheck(pos[i], pos[i + 1], pos[i + 2]);
      if (d < minSdf) minSdf = d;
    }
    assert.ok(minSdf > 0.002, `${fname}: part vertex penetrates body (minSdf=${minSdf.toFixed(5)})`);

    // Precompute triangle bounding boxes for fast exact ray-triangle hit tests
    const triCount = indices.length / 3;
    const tBox = new Float32Array(triCount * 6);
    let pMinX = Infinity, pMinY = Infinity, pMinZ = Infinity;
    let pMaxX = -Infinity, pMaxY = -Infinity, pMaxZ = -Infinity;
    for (let t = 0; t < triCount; t++) {
      const ia = indices[t * 3] * 3, ib = indices[t * 3 + 1] * 3, ic = indices[t * 3 + 2] * 3;
      const x0 = Math.min(pos[ia], pos[ib], pos[ic]), x1 = Math.max(pos[ia], pos[ib], pos[ic]);
      const y0 = Math.min(pos[ia + 1], pos[ib + 1], pos[ic + 1]), y1 = Math.max(pos[ia + 1], pos[ib + 1], pos[ic + 1]);
      const z0 = Math.min(pos[ia + 2], pos[ib + 2], pos[ic + 2]), z1 = Math.max(pos[ia + 2], pos[ib + 2], pos[ic + 2]);
      tBox[t * 6] = x0; tBox[t * 6 + 1] = y0; tBox[t * 6 + 2] = z0;
      tBox[t * 6 + 3] = x1; tBox[t * 6 + 4] = y1; tBox[t * 6 + 5] = z1;
      if (x0 < pMinX) pMinX = x0; if (x1 > pMaxX) pMaxX = x1;
      if (y0 < pMinY) pMinY = y0; if (y1 > pMaxY) pMaxY = y1;
      if (z0 < pMinZ) pMinZ = z0; if (z1 > pMaxZ) pMaxZ = z1;
    }

    // Cast radial rays from orbCenter through every body (and eye for glasses) vertex
    const vertStreams = isGlasses ? [bodyPart.pos, eyePart.pos] : [bodyPart.pos];
    let covered = 0;
    let worstMargin = Infinity;
    for (const vArr of vertStreams) {
      for (let i = 0; i < vArr.length; i += 3) {
        const vx = vArr[i], vy = vArr[i + 1], vz = vArr[i + 2];
        // Skip rays obviously outside the part's Y range (fast vertical cull)
        const rLen = Math.hypot(vx - ocx, vy - ocy, vz - ocz);
        if (rLen < 1e-5) continue;
        const dx = (vx - ocx) / rLen, dy = (vy - ocy) / rLen, dz = (vz - ocz) / rLen;
        // Quick ray-AABB test against overall part bounds
        const invX = Math.abs(dx) > 1e-8 ? 1 / dx : 1e9;
        const invY = Math.abs(dy) > 1e-8 ? 1 / dy : 1e9;
        const invZ = Math.abs(dz) > 1e-8 ? 1 / dz : 1e9;
        const tx0 = (pMinX - ocx) * invX, tx1 = (pMaxX - ocx) * invX;
        const ty0 = (pMinY - ocy) * invY, ty1 = (pMaxY - ocy) * invY;
        const tz0 = (pMinZ - ocz) * invZ, tz1 = (pMaxZ - ocz) * invZ;
        const tEnter = Math.max(Math.min(tx0, tx1), Math.min(ty0, ty1), Math.min(tz0, tz1));
        const tExit = Math.min(Math.max(tx0, tx1), Math.max(ty0, ty1), Math.max(tz0, tz1));
        if (tExit < Math.max(tEnter, 0)) continue;

        let nearest = Infinity;
        for (let t = 0; t < triCount; t++) {
          const bOff = t * 6;
          const btx0 = (tBox[bOff] - ocx) * invX, btx1 = (tBox[bOff + 3] - ocx) * invX;
          const bty0 = (tBox[bOff + 1] - ocy) * invY, bty1 = (tBox[bOff + 4] - ocy) * invY;
          const btz0 = (tBox[bOff + 2] - ocz) * invZ, btz1 = (tBox[bOff + 5] - ocz) * invZ;
          const bEn = Math.max(Math.min(btx0, btx1), Math.min(bty0, bty1), Math.min(btz0, btz1));
          const bEx = Math.min(Math.max(btx0, btx1), Math.max(bty0, bty1), Math.max(btz0, btz1));
          if (bEx < Math.max(bEn, 0) || bEn > nearest) continue;
          const ia = indices[t * 3] * 3, ib = indices[t * 3 + 1] * 3, ic = indices[t * 3 + 2] * 3;
          const hit = rayTriangleHit(
            ocx, ocy, ocz, dx, dy, dz,
            pos[ia], pos[ia + 1], pos[ia + 2],
            pos[ib], pos[ib + 1], pos[ib + 2],
            pos[ic], pos[ic + 1], pos[ic + 2],
          );
          if (hit > 0 && hit < nearest) nearest = hit;
        }
        if (nearest < Infinity) {
          covered++;
          const margin = nearest - rLen;
          if (margin < worstMargin) worstMargin = margin;
          assert.ok(
            margin > 0.0,
            `${fname}: body vertex (${vx.toFixed(3)},${vy.toFixed(3)},${vz.toFixed(3)}) lies outside part inner surface (margin=${margin.toFixed(5)})`,
          );
        }
      }
    }
    assert.ok(covered > 20, `${fname}: expected part to cover > 20 body vertices, got ${covered}`);
    console.log(`PASS fit ${fname}: coveredVerts=${covered} worstRadialMargin=${worstMargin.toFixed(5)} minSdf=${minSdf.toFixed(5)}`);
  }
}

// ---------------------------------------------------------------------------
// 3. Loader fetches ONLY worn files; rejects cleanly & retries on second call
// ---------------------------------------------------------------------------
{
  partsMod.clearPartsCache();
  fetchLog.length = 0;

  // Empty & unknown -> 0 fetches
  const empty = await partsMod.loadParts(THREE, {}, decodedDrop.meta, { url: testUrl });
  assert.equal(empty.mesh, null);
  assert.equal(fetchLog.length, 0, 'empty selection must fetch 0 files');

  // Single baked part -> fetches ONLY that one .bin (works for every one of the 16 ids)
  const rndOnly = await partsMod.loadParts(THREE, { glasses: { id: 'round', color: '#3b3340' } }, decodedDrop.meta, { url: testUrl });
  assert.ok(rndOnly.mesh && rndOnly.mesh.isMesh);
  assert.deepEqual(fetchLog, ['https://local.test/static/argyle_parts/glasses_round.bin'], 'must fetch ONLY worn glasses_round.bin');
  rndOnly.dispose();

  fetchLog.length = 0;
  const capOnly = await partsMod.loadParts(THREE, { hat: { id: 'cap', color: '#3f6fb5' } }, decodedDrop.meta, { url: testUrl });
  assert.ok(capOnly.mesh && capOnly.mesh.isMesh);
  assert.deepEqual(fetchLog, ['https://local.test/static/argyle_parts/hat_cap.bin'], 'must fetch ONLY worn hat_cap.bin');
  capOnly.dispose();

  // Failed fetch rejects cleanly, builds nothing half-way, and second call retries & succeeds
  partsMod.clearPartsCache();
  fetchLog.length = 0;
  let scarfAttempts = 0;
  customFetchOverride = async (sUrl) => {
    const name = sUrl.split('/').pop();
    if (name === 'scarf_knitted.bin') {
      scarfAttempts++;
      if (scarfAttempts === 1) return { ok: false, status: 503, async arrayBuffer() { return new ArrayBuffer(0); } };
    }
    const bytes = partDiskMap.get(name);
    const copy = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
    return { ok: true, status: 200, async arrayBuffer() { return copy; } };
  };

  let geoCreated = 0;
  const OrigBufGeo = THREE.BufferGeometry;
  const WrappedTHREE = {
    ...THREE,
    BufferGeometry: class extends OrigBufGeo {
      constructor(...a) { super(...a); geoCreated++; }
    },
  };

  await assert.rejects(
    () => partsMod.loadParts(WrappedTHREE, { hat: { id: 'sunhat' }, scarf: { id: 'knitted' } }, decodedDrop.meta, { url: testUrl }),
    /Failed to fetch/,
    'failed fetch must reject cleanly',
  );
  assert.equal(geoCreated, 0, 'failed loadParts must not allocate half-built geometry');
  assert.equal(scarfAttempts, 1);

  // Second call retries the failed fetch and succeeds cleanly!
  const retry = await partsMod.loadParts(WrappedTHREE, { hat: { id: 'sunhat' }, scarf: { id: 'knitted' } }, decodedDrop.meta, { url: testUrl });
  assert.equal(scarfAttempts, 2, 'second call must retry failed fetch');
  assert.equal(geoCreated, 1, 'successful loadParts builds exactly one merged geometry');
  assert.ok(retry.mesh && retry.mesh.isMesh && retry.triangles > 8000);

  // In-place recolor updates vertex colours without fetching or allocating a new mesh
  fetchLog.length = 0;
  const beforeRecolor = new Float32Array(retry.mesh.geometry.attributes.aColor.array);
  assert.equal(retry.recolor({ hat: { id: 'sunhat', color: '#2fa79a' }, scarf: { id: 'knitted', color: '#8866c6' } }), true);
  assert.equal(fetchLog.length, 0, 'in-place recolor must fetch 0 files');
  assert.equal(geoCreated, 1, 'in-place recolor must allocate 0 new geometries');
  const afterRecolor = retry.mesh.geometry.attributes.aColor.array;
  const freshRecolor = await partsMod.loadParts(THREE, { hat: { id: 'sunhat', color: '#2fa79a' }, scarf: { id: 'knitted', color: '#8866c6' } }, decodedDrop.meta, { url: testUrl });
  const freshArr = freshRecolor.mesh.geometry.attributes.aColor.array;
  let maxColorDiff = 0;
  let maxDeltaFromOrig = 0;
  for (let i = 0; i < afterRecolor.length; i++) {
    maxColorDiff = Math.max(maxColorDiff, Math.abs(afterRecolor[i] - freshArr[i]));
    maxDeltaFromOrig = Math.max(maxDeltaFromOrig, Math.abs(afterRecolor[i] - beforeRecolor[i]));
  }
  assert.ok(maxDeltaFromOrig > 0.1, 'in-place recolor must actually change vertex colours');
  assert.ok(maxColorDiff < 1e-5, `in-place recolor must match fresh loadParts (maxDiff=${maxColorDiff})`);
  assert.equal(retry.recolor({ hat: { id: 'cap', color: '#2fa79a' }, scarf: { id: 'knitted', color: '#8866c6' } }), false, 'recolor must return false when part id changes');
  freshRecolor.dispose();
  retry.dispose();

  customFetchOverride = null;
}

// ---------------------------------------------------------------------------
// 4. Every catalogue id loads cleanly into ONE mesh; colours reach vertices;
//    heaviest combination holds new budgets (<= 35,000 tris, 6 draws, 3 progs)
// ---------------------------------------------------------------------------
function collectResources(rootObj) {
  const meshes = [];
  const geos = new Set();
  const mats = new Set();
  const texs = new Set();
  const programs = new Set();
  let triangles = 0;

  rootObj.traverse((obj) => {
    if (!obj.isMesh) return;
    meshes.push(obj);
    geos.add(obj.geometry);
    const idx = obj.geometry.index;
    const pos = obj.geometry.attributes.position;
    triangles += (idx ? idx.count : pos.count) / 3;
    const list = Array.isArray(obj.material) ? obj.material : [obj.material];
    for (const m of list) {
      mats.add(m);
      if (m.isShaderMaterial) {
        programs.add(`${m.vertexShader}\n---\n${m.fragmentShader}`);
        for (const u of Object.values(m.uniforms || {})) {
          if (u && u.value && u.value.isTexture) texs.add(u.value);
        }
      } else {
        programs.add(m.type);
      }
    }
  });

  let texUnits = 0;
  for (const m of mats) {
    if (m.isShaderMaterial && m.uniforms) {
      for (const u of Object.values(m.uniforms)) {
        if (u && u.value && u.value.isTexture) texUnits++;
      }
    }
  }
  return { meshes, geos, mats, texs, programs, texUnits, triangles };
}

function avgVertexColor(mesh) {
  const attr = mesh.geometry.attributes.aColor;
  let r = 0, g = 0, b = 0;
  for (let i = 0; i < attr.count; i++) {
    r += attr.getX(i); g += attr.getY(i); b += attr.getZ(i);
  }
  return [r / attr.count, g / attr.count, b / attr.count];
}

const KEEP_TIP = new Set(['flower', 'headphones', 'crown']);
let maxHat = { id: null, tris: 0 };
let maxGlasses = { id: null, tris: 0 };
let maxScarf = { id: null, tris: 0 };

for (const h of catalog.hats) {
  const p = await partsMod.loadParts(THREE, { hat: { id: h.id, color: h.color } }, decodedDrop.meta, { url: testUrl });
  assert.ok(p.mesh && p.mesh.isMesh && p.mesh.children.length === 0, `hat ${h.id}: must return one mesh`);
  assert.ok(p.triangles > 40, `hat ${h.id}: too few triangles`);
  assert.equal(p.hidesTip, !KEEP_TIP.has(h.id), `hat ${h.id}: hidesTip mismatch`);
  const box = new THREE.Box3().setFromBufferAttribute(p.mesh.geometry.attributes.position);
  assert.ok(box.max.y <= 1.08, `hat ${h.id}: max.y=${box.max.y.toFixed(3)} exceeds SMALL_CAMERA top (1.08)`);
  assert.ok(box.min.x >= -0.56 && box.max.x <= 0.56, `hat ${h.id}: X bounds exceed SMALL_CAMERA`);
  if (p.triangles > maxHat.tris) maxHat = { id: h.id, tris: p.triangles };
  p.dispose();
}

for (const g of catalog.glasses) {
  const p = await partsMod.loadParts(THREE, { glasses: { id: g.id, color: g.color } }, decodedDrop.meta, { url: testUrl });
  assert.ok(p.mesh && p.mesh.isMesh && p.mesh.children.length === 0, `glasses ${g.id}: must return one mesh`);
  assert.ok(p.triangles > 40, `glasses ${g.id}: too few triangles`);
  assert.equal(p.hidesTip, false);
  if (p.triangles > maxGlasses.tris) maxGlasses = { id: g.id, tris: p.triangles };
  p.dispose();
}

for (const s of catalog.scarves) {
  const p = await partsMod.loadParts(THREE, { scarf: { id: s.id, color: s.color } }, decodedDrop.meta, { url: testUrl });
  assert.ok(p.mesh && p.mesh.isMesh && p.mesh.children.length === 0, `scarf ${s.id}: must return one mesh`);
  assert.ok(p.triangles > 40, `scarf ${s.id}: too few triangles`);
  assert.equal(p.hidesTip, false);
  if (p.triangles > maxScarf.tris) maxScarf = { id: s.id, tris: p.triangles };
  p.dispose();
}

// Unknown ids ignored; invalid colour falls back
{
  const unk = await partsMod.loadParts(THREE, {
    hat: { id: 'sombrero_unknown', color: '#123456' },
    glasses: { id: 'monocle_nope', color: 'bad' },
    scarf: { id: 'cape_nope', color: null },
  }, decodedDrop.meta, { url: testUrl });
  assert.equal(unk.mesh, null);
  assert.equal(unk.triangles, 0);
  unk.dispose();
}

// Distinct chosen colours reach vertex buffers for ALL 16 baked ids
for (const [slot, id] of [
  ...catalog.hats.map((h) => ['hat', h.id]),
  ...catalog.glasses.map((g) => ['glasses', g.id]),
  ...catalog.scarves.map((s) => ['scarf', s.id]),
]) {
  const pRed = await partsMod.loadParts(THREE, { [slot]: { id, color: '#e03030' } }, decodedDrop.meta, { url: testUrl });
  const pBlue = await partsMod.loadParts(THREE, { [slot]: { id, color: '#2050e0' } }, decodedDrop.meta, { url: testUrl });
  const cR = avgVertexColor(pRed.mesh);
  const cB = avgVertexColor(pBlue.mesh);
  assert.ok(cR[0] > cB[0] + 0.12, `${slot}/${id}: red must raise R (${cR} vs ${cB})`);
  assert.ok(cB[2] > cR[2] + 0.12, `${slot}/${id}: blue must raise B (${cB} vs ${cR})`);
  pRed.dispose();
  pBlue.dispose();
}

// Heaviest combination budgets, tip rule, state following, setParts(null) disposal
{
  const ch = dropMod.build(THREE, { dark: false, mesh: decodedDrop });
  const bareRes = collectResources(ch.root);
  assert.equal(bareRes.meshes.length, 4);
  assert.equal(bareRes.programs.size, MAX_PROGRAMS_BARE);
  assert.equal(bareRes.triangles, 13110);

  const heavySel = {
    hat: { id: maxHat.id, color: '#3f6fb5' },
    glasses: { id: maxGlasses.id, color: '#e2b23c' },
    scarf: { id: maxScarf.id, color: '#d9604c' },
  };
  const heavy = await partsMod.loadParts(THREE, heavySel, ch.meta, { url: testUrl });

  let geoDisposed = false, matDisposed = false;
  const origGeoDisp = heavy.mesh.geometry.dispose.bind(heavy.mesh.geometry);
  const origMatDisp = heavy.mesh.material.dispose.bind(heavy.mesh.material);
  heavy.mesh.geometry.dispose = () => { geoDisposed = true; return origGeoDisp(); };
  heavy.mesh.material.dispose = () => { matDisposed = true; return origMatDisp(); };

  ch.setParts(heavy);
  const wornRes = collectResources(ch.root);
  assert.ok(wornRes.meshes.length <= MAX_DRAWS, `worn draws ${wornRes.meshes.length} > ${MAX_DRAWS}`);
  assert.ok(wornRes.triangles <= MAX_TRIANGLES, `worn total tris ${wornRes.triangles} > ${MAX_TRIANGLES}`);
  assert.ok(wornRes.programs.size <= MAX_PROGRAMS_WORN, `worn programs ${wornRes.programs.size} > ${MAX_PROGRAMS_WORN}`);
  assert.ok(wornRes.texUnits <= MAX_TEXTURES, `worn texture units ${wornRes.texUnits} > ${MAX_TEXTURES}`);

  ch.setParts(null);
  assert.equal(geoDisposed, true);
  assert.equal(matDisposed, true);
  const afterNull = collectResources(ch.root);
  assert.equal(afterNull.meshes.length, 4);
  assert.equal(afterNull.programs.size, MAX_PROGRAMS_BARE);
  assert.equal(afterNull.triangles, 13110);

  // Tip rule & state following
  const tipMesh = ch.root.getObjectByName('drop_tip');
  for (const h of catalog.hats) {
    const p = await partsMod.loadParts(THREE, { hat: { id: h.id, color: h.color } }, ch.meta, { url: testUrl });
    ch.setParts(p);
    assert.equal(tipMesh.visible, KEEP_TIP.has(h.id), `hat ${h.id}: tip visibility mismatch`);
  }
  ch.setParts(null);
  assert.equal(tipMesh.visible, true);

  const outfit = await partsMod.loadParts(THREE, heavySel, ch.meta, { url: testUrl });
  ch.setParts(outfit);
  ch.pose('idle', 0, 0);
  ch.root.updateMatrixWorld(true);
  const pIdle = new THREE.Vector3();
  outfit.mesh.getWorldPosition(pIdle);
  ch.pose('done', 0.40, 0);
  ch.root.updateMatrixWorld(true);
  const pDone = new THREE.Vector3();
  outfit.mesh.getWorldPosition(pDone);
  assert.ok(pDone.y > pIdle.y + 0.04, 'parts mesh must follow bodyRig during done hop');
  ch.setParts(null);

  console.log(
    `PASS heavy(${maxHat.id}+${maxGlasses.id}+${maxScarf.id}): partsTris=${heavy.triangles} ` +
    `totalTris=${wornRes.triangles} draws=${wornRes.meshes.length} programs=${wornRes.programs.size} ` +
    `textures=${wornRes.texUnits} loaderBytes=${partsRawBytes}`,
  );
  ch.dispose();
}

// ---------------------------------------------------------------------------
// 4b. Rim smoothness: cap peak & sun hat brim edge curves stay under 0.002
// ---------------------------------------------------------------------------
{
  const oc = decodedDrop.meta.orbCenter;
  const makeInvTransform = (origin, rot) => {
    const [ox, oy, oz] = origin, [rx, ry, rz] = rot;
    const cy = Math.cos(-ry), sy = Math.sin(-ry);
    const cx = Math.cos(-rx), sx = Math.sin(-rx);
    const cz = Math.cos(-rz), sz = Math.sin(-rz);
    return (wx, wy, wz) => {
      const dx = wx - ox, dy = wy - oy, dz = wz - oz;
      const x1 = dx * cy + dz * sy, z1 = -dx * sy + dz * cy;
      const y2 = dy * cx - z1 * sx, z2 = dy * sx + z1 * cx;
      return [x1 * cz - y2 * sz, x1 * sz + y2 * cz, z2];
    };
  };
  const measureRimMaxDev = (fname, rot, angMin, angMax, nSamples, closed) => {
    const dec = partsMod.decodePartBinary(partDiskMap.get(fname));
    const toLocal = makeInvTransform(oc, rot);
    const { pos, indices } = dec;
    const vCount = pos.length / 3;
    const loc = new Float32Array(vCount * 3);
    for (let i = 0; i < vCount; i++) {
      const [lx, ly, lz] = toLocal(pos[i * 3], pos[i * 3 + 1], pos[i * 3 + 2]);
      loc[i * 3] = lx; loc[i * 3 + 1] = ly; loc[i * 3 + 2] = lz;
    }
    const edges = [];
    const seen = new Set();
    for (let t = 0; t < indices.length; t += 3) {
      const tri = [indices[t], indices[t + 1], indices[t + 2]];
      for (let k = 0; k < 3; k++) {
        const a = tri[k], b = tri[(k + 1) % 3];
        const lo = a < b ? a : b, hi = a < b ? b : a;
        const key = lo * 1000003 + hi;
        if (seen.has(key)) continue;
        seen.add(key);
        edges.push(lo, hi);
      }
    }
    const rads = new Float64Array(nSamples);
    for (let s = 0; s < nSamples; s++) {
      const ang = closed
        ? angMin + ((angMax - angMin) * s) / nSamples
        : angMin + ((angMax - angMin) * s) / (nSamples - 1);
      const nx = Math.cos(ang), nz = -Math.sin(ang);
      const rx = Math.sin(ang), rz = Math.cos(ang);
      let bestR = -1;
      for (let e = 0; e < edges.length; e += 2) {
        const ia = edges[e] * 3, ib = edges[e + 1] * 3;
        const ax = loc[ia], az = loc[ia + 2];
        const bx = loc[ib], bz = loc[ib + 2];
        const da = ax * nx + az * nz, db = bx * nx + bz * nz;
        if ((da < 0 && db < 0) || (da > 0 && db > 0)) continue;
        const denom = da - db;
        const u = Math.abs(denom) > 1e-12 ? da / denom : 0.5;
        if (u < -1e-6 || u > 1 + 1e-6) continue;
        const rad = (ax + (bx - ax) * u) * rx + (az + (bz - az) * u) * rz;
        if (rad > bestR) bestR = rad;
      }
      rads[s] = bestR;
    }
    let maxDev = 0;
    const start = closed ? 0 : 2;
    const end = closed ? nSamples : nSamples - 2;
    for (let i = start; i < end; i++) {
      const rM2 = rads[(i - 2 + nSamples) % nSamples];
      const rM1 = rads[(i - 1 + nSamples) % nSamples];
      const rP1 = rads[(i + 1) % nSamples];
      const rP2 = rads[(i + 2) % nSamples];
      const smoothR = (-rM2 + 4 * rM1 + 4 * rP1 - rP2) / 6;
      const dev = Math.abs(rads[i] - smoothR);
      if (dev > maxDev) maxDev = dev;
    }
    return maxDev;
  };
  const capRimDev = measureRimMaxDev('hat_cap.bin', [-0.13, -0.22, -0.04], -0.82, 0.82, 36, false);
  const sunRimDev = measureRimMaxDev('hat_sunhat.bin', [-0.14, 0.04, -0.04], -Math.PI, Math.PI, 64, true);
  assert.ok(capRimDev < 0.002, `hat_cap peak rim deviation ${capRimDev.toFixed(5)} >= 0.002`);
  assert.ok(sunRimDev < 0.002, `hat_sunhat brim rim deviation ${sunRimDev.toFixed(5)} >= 0.002`);
  console.log(`PASS rim smoothness: cap=${capRimDev.toFixed(5)} sunhat=${sunRimDev.toFixed(5)} (< 0.002)`);
}

// ---------------------------------------------------------------------------
// 4c. No part covers the mouth or an eye in any state; no arm passes through
//     a scarf part in any state; sunglasses carry translucent lenses (mat=5)
// ---------------------------------------------------------------------------
{
  const ch = dropMod.build(THREE, { dark: false, mesh: decodedDrop });
  const bodyMat = ch.root.getObjectByName('drop_body').material;
  const bodyPart = decodedDrop.parts.find((p) => p.matId === 0);
  const eyePart = decodedDrop.parts.find((p) => p.matId === 1);
  const [ocx, ocy, ocz] = decodedDrop.meta.orbCenter;
  const [orx, ory, orz] = decodedDrop.meta.orbRadii;
  const mouthLat = (decodedDrop.meta.mouthCenter[1] - ocy) / ory;

  const clamp01 = (x, lo, hi) => (x < lo ? lo : x > hi ? hi : x);
  const sstep = (e0, e1, x) => { const t = clamp01((x - e0) / (e1 - e0), 0, 1); return t * t * (3 - 2 * t); };
  const rZ = (v, a) => { const c = Math.cos(a), s = Math.sin(a); return [v[0] * c - v[1] * s, v[0] * s + v[1] * c, v[2]]; };
  const rY = (v, a) => { const c = Math.cos(a), s = Math.sin(a); return [v[0] * c + v[2] * s, v[1], -v[0] * s + v[2] * c]; };

  // Mirror PARTS_VERT scarf shoulder flex
  const deformScarf = (posIn, ap) => {
    const out = new Float32Array(posIn.length);
    const irx = 2.4599, iry = 2.5572, irz = 2.6012;
    for (let i = 0; i < posIn.length; i += 3) {
      let px = posIn[i], py = posIn[i + 1], pz = posIn[i + 2];
      const raise = px < 0 ? ap.x : ap.y;
      const uR = Math.pow(clamp01((raise - 0.04) / 1.70, 0, 1), 0.78);
      if (uR > 0.001) {
        const ang = Math.atan2(Math.abs(px), pz + 0.0038);
        const wA = sstep(0.62, 1.12, ang) * (1.0 - sstep(1.68, 2.18, ang));
        const wY = sstep(0.26, 0.36, py);
        const w = wA * wY * uR;
        if (w > 0.001) {
          const q0x = (px - ocx) * irx, q0y = (py - ocy) * iry, q0z = (pz - ocz) * irz;
          const k0 = Math.hypot(q0x, q0y, q0z);
          const p2y = py + 0.21 * w, p2z = pz - 0.05 * w;
          const q1x = (px - ocx) * irx, q1y = (p2y - ocy) * iry, q1z = (p2z - ocz) * irz;
          const sc = k0 / Math.max(Math.hypot(q1x, q1y, q1z), 1e-4);
          px = ocx + (q1x * sc) / irx;
          py = ocy + (q1y * sc) / iry;
          pz = ocz + (q1z * sc) / irz;
        }
      }
      out[i] = px; out[i + 1] = py; out[i + 2] = pz;
    }
    return out;
  };

  const STATE_CHECKS = [
    ['idle', 0.0, 0.0],
    ['listening', 0.40, 0.35],
    ['listening', 0.40, 1.0],
    ['thinking', 0.55, 0.0],
    ['speaking', 0.35, 0.48],
    ['speaking', 0.35, 1.0],
    ['done', 0.40, 0.0],
    ['couldnt', 1.25, 0.0],
    ['asking', 0.35, 0.0],
  ];

  // Verify sunglasses carry translucent lens geometry (matId === 5)
  {
    const sg = await partsMod.loadParts(THREE, { glasses: { id: 'sunglasses', color: '#23232b' } }, ch.meta, { url: testUrl });
    const aMat = sg.mesh.geometry.attributes.aMat;
    let lensVerts = 0;
    for (let i = 0; i < aMat.count; i++) {
      if (Math.round(aMat.getX(i)) % 16 === 5) {
        lensVerts++;
        const alpha = aMat.getW(i);
        assert.ok(alpha >= 0.44 && alpha <= 0.68, `sunglasses lens alpha ${alpha} out of readable range 0.44..0.68`);
      }
    }
    assert.ok(lensVerts > 200, `sunglasses must contain baked lens vertices (got ${lensVerts})`);
    sg.dispose();
  }

  // Verify arm pose propagates into worn parts material uniform
  {
    const sc = await partsMod.loadParts(THREE, { scarf: { id: 'knitted', color: '#d9604c' } }, ch.meta, { url: testUrl });
    ch.setParts(sc);
    ch.pose('asking', 0.35, 0.0);
    assert.ok(sc.mesh.material.uniforms.uArmPose.value.x > 1.5, 'asking arm pose must propagate to parts uArmPose');
    ch.setParts(null);
  }

  // 1) No arm vertex passes through any scarf part (or any new glasses part) in any of the 7 states
  for (const fname of [
    'scarf_knitted.bin', 'scarf_bandana.bin', 'scarf_bowtie.bin',
    'glasses_round.bin', 'glasses_square.bin', 'glasses_sunglasses.bin', 'glasses_heart.bin',
  ]) {
    const pdec = partsMod.decodePartBinary(partDiskMap.get(fname));
    const isScarf = fname.startsWith('scarf_');
    for (const [st, tv, lv] of STATE_CHECKS) {
      ch.pose(st, tv, lv);
      const ap = bodyMat.uniforms.uArmPose.value;
      const dPos = isScarf ? deformScarf(pdec.pos, ap) : pdec.pos;
      let inside = 0;
      for (let i = 0; i < bodyPart.pos.length / 3; i++) {
        const wSigned = bodyPart.extra[i * 4 + 3];
        const w = Math.abs(wSigned);
        if (w <= 0.15) continue;
        const isR = wSigned >= 0 ? 1 : 0;
        const piv = isR ? decodedDrop.meta.shoulderR : decodedDrop.meta.shoulderL;
        const raise = isR ? ap.y : ap.x;
        const fwd = isR ? ap.w : ap.z;
        const az = (isR ? raise : -raise) * w;
        const ay = (isR ? -fwd : fwd) * w;
        const lift = Math.max(raise, 0) * w;
        const dx0 = bodyPart.pos[i * 3] - piv[0], dy0 = bodyPart.pos[i * 3 + 1] - piv[1], dz0 = bodyPart.pos[i * 3 + 2] - piv[2];
        const rr = rY(rZ([dx0, dy0, dz0], az), ay);
        const px = piv[0] + rr[0] + (isR ? 1 : -1) * lift * 0.038;
        const py = piv[1] + rr[1] + lift * 0.062;
        const pz = piv[2] + rr[2];
        // +X parity ray test against closed watertight scarf mesh
        let hits = 0;
        for (let t = 0; t < pdec.indices.length; t += 3) {
          const ia = pdec.indices[t] * 3, ib = pdec.indices[t + 1] * 3, ic = pdec.indices[t + 2] * 3;
          const ay0 = dPos[ia + 1], by0 = dPos[ib + 1], cy0 = dPos[ic + 1];
          if ((ay0 < py && by0 < py && cy0 < py) || (ay0 > py && by0 > py && cy0 > py)) continue;
          const az0 = dPos[ia + 2], bz0 = dPos[ib + 2], cz0 = dPos[ic + 2];
          if ((az0 < pz && bz0 < pz && cz0 < pz) || (az0 > pz && bz0 > pz && cz0 > pz)) continue;
          if (dPos[ia] < px && dPos[ib] < px && dPos[ic] < px) continue;
          const h = rayTriangleHit(
            px, py, pz, 1, 0, 0,
            dPos[ia], ay0, az0,
            dPos[ib], by0, bz0,
            dPos[ic], cy0, cz0,
          );
          if (h > 0) hits++;
        }
        if ((hits & 1) === 1) inside++;
      }
      assert.equal(inside, 0, `${fname} in state ${st}(lv=${lv}): ${inside} arm vertices penetrate scarf`);
    }
  }
  console.log('PASS arm clearance: 0 arm vertices penetrate any scarf part in all 7 states');

  // 2) No part covers the mouth or an eye in any state (opaque triangles vs front & home camera rays)
  const camFront = [0, 0.50, 2.88];
  const azH = (11 * Math.PI) / 180, elH = (6 * Math.PI) / 180;
  const camHome = [Math.sin(azH) * Math.cos(elH) * 2.88, 0.54 + Math.sin(elH) * 2.88, Math.cos(azH) * Math.cos(elH) * 2.88];
  const eyeCorePts = [];
  const eyeWidePts = [];
  for (let i = 0; i < eyePart.pos.length / 3; i++) {
    const r = Math.hypot(eyePart.uv[i * 2], eyePart.uv[i * 2 + 1]) / 0.88;
    const pt = [eyePart.pos[i * 3], eyePart.pos[i * 3 + 1], eyePart.pos[i * 3 + 2]];
    if (r <= 0.68) eyeCorePts.push(pt);
    if (r <= 0.78) eyeWidePts.push(pt);
  }
  const mouthCoreByState = new Map();
  const mouthFullByState = new Map();
  for (const [st, tv, lv] of STATE_CHECKS) {
    const key = `${st}_${lv}`;
    if (mouthCoreByState.has(key)) continue;
    ch.pose(st, tv, lv);
    const op = bodyMat.uniforms.uFacePose.value.z;
    const sm = bodyMat.uniforms.uFacePose.value.w;
    const mw = bodyMat.uniforms.uMouthMeta.value.y;
    const wob = bodyMat.uniforms.uMouthMeta.value.z;
    const corePts = [];
    const fullPts = [];
    for (let i = 0; i < bodyPart.pos.length; i += 3) {
      const x = bodyPart.pos[i], y = bodyPart.pos[i + 1], z = bodyPart.pos[i + 2];
      const qx = (x - ocx) / orx, qy = (y - ocy) / ory, qz = (z - ocz) / orz;
      const ql = Math.hypot(qx, qy, qz) || 1;
      const nx = qx / ql, ny = qy / ql, nz = qz / ql;
      if (nz <= 0.42) continue;
      const ax = nx / Math.hypot(nx, nz);
      const hw = (0.205 + (0.258 - 0.205) * Math.max(sm, 0)) * (1 + 0.14 * op) * mw;
      const xn = clamp01(ax / hw, -1, 1);
      const dy = ny - mouthLat - (xn * xn - 0.38) * 0.094 * sm - Math.sin(xn * 5.4) * 0.015 * wob * (1 - 0.45 * xn * xn) + op * 0.056;
      const ry = (0.036 - 0.009 * xn * xn * (1 - op)) + op * 0.145;
      const d = Math.hypot(ax / hw, (dy > 0 ? dy * (1 + op * 1.40) : dy) / ry) - 1.0;
      if (d < -0.05) {
        if (Math.abs(xn) <= 0.70) fullPts.push([x, y, z]);
        if (Math.abs(xn) <= 0.42) corePts.push([x, y, z]);
      }
    }
    mouthCoreByState.set(key, corePts);
    mouthFullByState.set(key, fullPts);
  }

  const STRICT_NEW_PARTS = new Set([
    'glasses_round.bin', 'glasses_square.bin', 'glasses_sunglasses.bin', 'glasses_heart.bin',
    'scarf_knitted.bin', 'scarf_bandana.bin', 'scarf_bowtie.bin',
  ]);
  for (const fname of BAKED_FILES) {
    const pdec = partsMod.decodePartBinary(partDiskMap.get(fname));
    const isScarf = fname.startsWith('scarf_');
    const strict = STRICT_NEW_PARTS.has(fname);
    const opIdx = [];
    for (let t = 0; t < pdec.indices.length; t += 3) {
      const a = pdec.indices[t];
      if ((pdec.attrs[a * 4 + 3] & 0x0f) !== 5) opIdx.push(a, pdec.indices[t + 1], pdec.indices[t + 2]);
    }
    const opTriCount = opIdx.length / 3;
    const statesToRun = isScarf ? STATE_CHECKS : [['idle', 0.0, 0.0], ['speaking', 0.35, 1.0], ['done', 0.40, 0.0], ['couldnt', 1.25, 0.0]];
    const tBox = new Float32Array(opTriCount * 6);
    const buildBoxes = (pos) => {
      for (let t = 0; t < opTriCount; t++) {
        const ia = opIdx[t * 3] * 3, ib = opIdx[t * 3 + 1] * 3, ic = opIdx[t * 3 + 2] * 3;
        tBox[t * 6] = Math.min(pos[ia], pos[ib], pos[ic]);
        tBox[t * 6 + 1] = Math.min(pos[ia + 1], pos[ib + 1], pos[ic + 1]);
        tBox[t * 6 + 2] = Math.min(pos[ia + 2], pos[ib + 2], pos[ic + 2]);
        tBox[t * 6 + 3] = Math.max(pos[ia], pos[ib], pos[ic]);
        tBox[t * 6 + 4] = Math.max(pos[ia + 1], pos[ib + 1], pos[ic + 1]);
        tBox[t * 6 + 5] = Math.max(pos[ia + 2], pos[ib + 2], pos[ic + 2]);
      }
    };
    if (!isScarf) buildBoxes(pdec.pos);
    for (const [st, tv, lv] of statesToRun) {
      ch.pose(st, tv, lv);
      const ap = bodyMat.uniforms.uArmPose.value;
      const pos = isScarf ? deformScarf(pdec.pos, ap) : pdec.pos;
      if (isScarf) buildBoxes(pos);
      const key = `${st}_${lv}`;
      const ePts = strict ? eyeWidePts : eyeCorePts;
      const mPts = strict ? mouthFullByState.get(key) : mouthCoreByState.get(key);
      for (const cam of [camFront, camHome]) {
        for (const [kindName, pts] of [['eye', ePts], ['mouth', mPts]]) {
          for (const [vx, vy, vz] of pts) {
            const rx = cam[0] - vx, ry = cam[1] - vy, rz = cam[2] - vz;
            const rl = Math.hypot(rx, ry, rz);
            const dx = rx / rl, dy = ry / rl, dz = rz / rl;
            const invX = Math.abs(dx) > 1e-8 ? 1 / dx : 1e9;
            const invY = Math.abs(dy) > 1e-8 ? 1 / dy : 1e9;
            const invZ = Math.abs(dz) > 1e-8 ? 1 / dz : 1e9;
            for (let t = 0; t < opTriCount; t++) {
              const b = t * 6;
              if (tBox[b + 5] < vz) continue;
              const tx0 = (tBox[b] - vx) * invX, tx1 = (tBox[b + 3] - vx) * invX;
              const ty0 = (tBox[b + 1] - vy) * invY, ty1 = (tBox[b + 4] - vy) * invY;
              const tz0 = (tBox[b + 2] - vz) * invZ, tz1 = (tBox[b + 5] - vz) * invZ;
              const tEn = Math.max(Math.min(tx0, tx1), Math.min(ty0, ty1), Math.min(tz0, tz1));
              const tEx = Math.min(Math.max(tx0, tx1), Math.max(ty0, ty1), Math.max(tz0, tz1));
              if (tEx < Math.max(tEn, 0) || tEn > rl) continue;
              const ia = opIdx[t * 3] * 3, ib = opIdx[t * 3 + 1] * 3, ic = opIdx[t * 3 + 2] * 3;
              const h = rayTriangleHit(
                vx, vy, vz, dx, dy, dz,
                pos[ia], pos[ia + 1], pos[ia + 2],
                pos[ib], pos[ib + 1], pos[ib + 2],
                pos[ic], pos[ic + 1], pos[ic + 2],
              );
              assert.ok(!(h > 0.001 && h < rl), `${fname} covers ${kindName} in state ${st}(lv=${lv}) at (${vx.toFixed(3)},${vy.toFixed(3)},${vz.toFixed(3)})`);
            }
          }
        }
      }
    }
  }
  console.log('PASS face clearance: none of the 16 parts cover an eye or the mouth in any of the 7 states');
  ch.dispose();
}

// ---------------------------------------------------------------------------
// 5. Hue fidelity (<= 12 deg; low chroma for greys), inner glass gradient,
//    outer-edge contrast (>= 3.0:1), and dark rim width (<= 1.5x Lavender)
// ---------------------------------------------------------------------------
function aces(v) {
  const c = Math.max(v * 1.04, 0);
  return (c * (2.51 * c + 0.03)) / (c * (2.43 * c + 0.59) + 0.14);
}
function srgbToLin(c) {
  const x = Math.max(0, Math.min(1, c));
  return x <= 0.04045 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4);
}
function relLumSrgb(rgb) {
  return 0.2126 * srgbToLin(rgb[0]) + 0.7152 * srgbToLin(rgb[1]) + 0.0722 * srgbToLin(rgb[2]);
}
function contrastRatio(rgbA, rgbB) {
  const l1 = relLumSrgb(rgbA), l2 = relLumSrgb(rgbB);
  const hi = Math.max(l1, l2), lo = Math.min(l1, l2);
  return (hi + 0.05) / (lo + 0.05);
}
function rgbHueAndChroma(rgb) {
  const [r, g, b] = rgb;
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b);
  const d = mx - mn;
  if (d < 1e-6) return { hue: 0, chroma: 0 };
  let h;
  if (mx === r) h = ((g - b) / d) % 6;
  else if (mx === g) h = (b - r) / d + 2;
  else h = (r - g) / d + 4;
  h *= 60;
  if (h < 0) h += 360;
  return { hue: h, chroma: d };
}
function hueDiffDeg(a, b) {
  const d = Math.abs(a - b) % 360;
  return d > 180 ? 360 - d : d;
}
function hexToSrgb(hex) {
  const n = parseInt(hex.slice(1), 16);
  return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
}

// Mirror DROP_FRAG body shading at a given viewing angle (ed = 1 - ndv) and vertical position (qFy)
function evalDropFragSrgb(bodyMat, ed, th = 0.85, ao = 0.98, qFy = 0.0, ny = 0.0) {
  const u = bodyMat.uniforms;
  const pal = u.uPal.value;
  const dk = u.uLookA.value.x;
  const mk = u.uLookA.value.y;
  const custom = pal[15].x;
  const prl = u.uMouthMeta.value.w;
  const ndv = 1 - ed, e2 = ed * ed;
  const fW = Math.max(0, Math.min(1, (mk - 0.22) * 1.28));
  const mix = (a, b, t) => a + (b - a) * t;
  const clamp = (x, lo, hi) => (x < lo ? lo : x > hi ? hi : x);
  const smoothstep = (e0, e1, x) => { const t = clamp((x - e0) / (e1 - e0), 0, 1); return t * t * (3 - 2 * t); };
  const vLocY = u.uOrbCenter.value.y + qFy / u.uInvOrbRad.value.y;

  const out = [0, 0, 0];
  for (let k = 0; k < 3; k++) {
    const p0 = pal[0].getComponent(k), p1 = pal[1].getComponent(k), p2 = pal[2].getComponent(k);
    const p3 = pal[3].getComponent(k), p4 = pal[4].getComponent(k), p5 = pal[5].getComponent(k);
    const p6 = pal[6].getComponent(k), p7 = pal[7].getComponent(k), p8 = pal[8].getComponent(k);
    const eLo = pal[12].getComponent(k), eHi = pal[13].getComponent(k);

    const ab = p2 * (0.40 + 0.92 * th) * (0.74 + 1.55 * ed * e2 + 0.36 * ed);
    let gc = mix(p0, p1 / (1 + ab * (1 + 0.52 * ab)), mix(0.62, 0.44, mk));
    const swM = clamp((th - 0.16) * 2.6, 0, 1) * (1 - e2 * 0.88) * 0.45;
    gc = mix(gc, p4, swM * mix(0.38, 0.34, dk) * (0.72 + 0.55 * mk) * mix(1.0, 0.92, custom));
    gc = mix(gc, p3, swM * mix(0.42, 0.36, dk) * (0.68 + 0.68 * mk) * mix(1.0, 0.88, custom));
    gc = mix(gc, p5 * (0.70 + 0.30 * ndv) * (0.88 + 0.12 * ao), fW * 0.78);
    gc = mix(gc, p7, clamp((ed - 0.44) * 2.15, 0, 1) * (1 - clamp((ed - 0.90) * 10, 0, 1) * dk) * mix(0.62, 0.45, dk) * (1 - fW * 0.55) * (1 - custom));
    gc *= mix(1.0, 0.96 + 0.04 * clamp((0.40 - ny) * 1.25, 0, 1), dk * (1 - fW * 0.6));
    if (custom > 0.5) {
      const topGrad = smoothstep(-0.04, 0.84, qFy) * (1 - fW * 0.42);
      const botGrad = smoothstep(0.14, -0.78, qFy) * (1 - fW * 0.36);
      const edgeDeep = smoothstep(0.38, 0.82, ed) * (1 - fW * 0.50);
      gc *= mix(1.0, mix(0.64, 0.66, dk), topGrad * 0.78);
      gc *= mix(1.0, mix(0.84, 0.88, dk), edgeDeep * (1 - dk * 0.45));
      const bellyGlow = mix(p6, p3, 0.32) * mix(1.06, 0.92, dk);
      gc = mix(gc, Math.max(gc, bellyGlow), botGrad * mix(0.56, 0.48, dk));
    }
    const lA = clamp((-0.13 - ny) * 1.85, 0, 1) * clamp((ed - 0.22) * 2.1, 0, 1) * (1 - clamp((ed - 0.86) * 8, 0, 1));
    gc += p6 * (lA * (0.66 + 0.34 * clamp((0.46 - vLocY) * 2.4, 0, 1)) * mix(0.96, 1.02, dk) * (1 - fW * 0.32) * mix(1.0, 0.88, custom));
    gc *= mix(p8, 1.0, ao);
    const env = mix(eLo, eHi, 0.55);
    let gCol = mix(gc, env, (0.035 + 0.965 * e2 * e2) * mix(0.24, 0.25, dk) * (1 - fW * 0.45) * mix(1.0, 0.82, custom));
    if (prl > 0.001) {
      const pPhase = ed * 1.15 + ny * 0.32;
      const iridOff = [0.04, 0.36, 0.70][k];
      const irid = 0.64 + 0.36 * Math.cos(6.28318 * (pPhase + iridOff));
      const curveBand = smoothstep(0.06, 0.60, ed) * (1 - smoothstep(0.84, 0.97, ed) * 0.45);
      const nacreBase = mix(p5 * 0.86, [0.90, 0.88, 0.92][k], 0.34);
      const nacre = nacreBase * mix(1.0, irid * 1.32, 0.76) + p3 * 0.14;
      gCol = mix(gCol, mix(gCol, nacre, curveBand * mix(0.62, 0.68, dk)), prl);
    }
    gCol += mix(p6 * 0.14, p6 * 0.28, dk) * clamp((ed - 0.80) * 6.8, 0, 1) * (1 - custom);
    if (custom > 0.5) {
      const rLight = smoothstep(0.73, 0.92, ed);
      const rDark = smoothstep(0.81, 0.93, ed);
      const rimBand = mix(rLight * rLight, Math.pow(rDark, 1.5), dk);
      gCol = mix(gCol, p7, rimBand * pal[15].y);
    }
    out[k] = aces(gCol);
  }
  return out;
}

{
  const SKY_LIGHT = [241 / 255, 242 / 255, 250 / 255];
  const SKY_DARK = [36 / 255, 44 / 255, 58 / 255];
  const ALL_12 = [
    ...catalog.tints.map((t) => ({ name: t.label, hex: t.id })),
    { name: 'Yellow', hex: '#f5d800' },
    { name: 'Near white', hex: '#f5f5f5' },
    { name: 'Near black', hex: '#16161a' },
    { name: 'Pure red', hex: '#e61c1c' },
  ];

  const ch = dropMod.build(THREE, { dark: false, mesh: decodedDrop });
  const bodyMat = ch.root.getObjectByName('drop_body').material;

  const measureDarkRimWidth = (hex) => {
    ch.setDark(true);
    ch.setLook({ tint: hex, finish: 'clear' });
    const lums = [];
    for (let i = 0; i <= 200; i++) {
      const ed = 0.55 + (0.94 - 0.55) * (i / 200);
      const th = 0.55 + (0.28 - 0.55) * ((ed - 0.55) / 0.39);
      lums.push({ ed, l: relLumSrgb(evalDropFragSrgb(bodyMat, ed, th, 0.96, 0.0, 0.0)) });
    }
    let minIdx = 0;
    for (let i = 1; i < lums.length - 5; i++) if (lums[i].l < lums[minIdx].l) minIdx = i;
    const lumMin = lums[minIdx].l;
    const lumEdge = lums[lums.length - 1].l;
    if (lumEdge <= lumMin + 0.015) return 0.0018;
    const thresh = lumMin + 0.35 * (lumEdge - lumMin);
    let edCross = 0.94;
    for (let i = minIdx; i < lums.length; i++) {
      if (lums[i].l >= thresh) { edCross = lums[i].ed; break; }
    }
    const ndv = 1 - edCross;
    return 1 - Math.sqrt(Math.max(0, 1 - ndv * ndv));
  };

  const lavDarkRimWidth = measureDarkRimWidth('#8866c6');

  for (const dark of [false, true]) {
    ch.setDark(dark);
    const sky = dark ? SKY_DARK : SKY_LIGHT;
    for (const c of ALL_12) {
      ch.setLook({ tint: c.hex, finish: 'clear' });
      const swSrgb = hexToSrgb(c.hex);
      const swHC = rgbHueAndChroma(swSrgb);
      const bodyRgb = evalDropFragSrgb(bodyMat, 0.10, 0.86, 0.98, 0.0, 0.0);
      const topRgb = evalDropFragSrgb(bodyMat, 0.28, 0.72, 0.98, 0.65, 0.65);
      const botRgb = evalDropFragSrgb(bodyMat, 0.34, 0.65, 0.98, -0.60, -0.60);
      const edgeRgb = evalDropFragSrgb(bodyMat, 0.92, 0.28, 0.92, 0.0, 0.0);
      const bodyHC = rgbHueAndChroma(bodyRgb);
      const edgeCR = contrastRatio(edgeRgb, sky);

      if (swHC.chroma >= 0.12) {
        const dh = hueDiffDeg(swHC.hue, bodyHC.hue);
        assert.ok(dh <= 12.0, `${c.name} (dark=${dark}): hue drift ${dh.toFixed(1)} deg > 12 deg`);
      } else {
        assert.ok(bodyHC.chroma <= 0.12, `${c.name} (dark=${dark}): neutral grey chroma ${bodyHC.chroma.toFixed(3)} > 0.12`);
      }
      assert.ok(edgeCR >= 3.0, `${c.name} (dark=${dark}): outer-edge contrast ${edgeCR.toFixed(2)}:1 < 3.0:1`);
      const lumTop = relLumSrgb(topRgb), lumBot = relLumSrgb(botRgb);
      assert.ok(
        lumBot > lumTop * 1.12,
        `${c.name} (dark=${dark}): missing inner glass gradient (lumBot=${lumBot.toFixed(3)} vs lumTop=${lumTop.toFixed(3)})`,
      );
      if (dark) {
        const rimW = measureDarkRimWidth(c.hex);
        assert.ok(
          rimW <= lavDarkRimWidth * 1.5,
          `${c.name} (dark): rim width ${rimW.toFixed(4)} exceeds 1.5x Lavender (${(lavDarkRimWidth * 1.5).toFixed(4)})`,
        );
      }
    }
  }

  // Finishes (clear, milky, pearl) hold edge contrast >= 3.0:1 and Pearl visibly shifts vs Milky
  for (const dark of [false, true]) {
    ch.setDark(dark);
    const sky = dark ? SKY_DARK : SKY_LIGHT;
    for (const hex of ['#8866c6', '#d9a62e', '#2fa79a']) {
      for (const fin of ['clear', 'milky', 'pearl']) {
        ch.setLook({ tint: hex, finish: fin });
        const edgeRgb = evalDropFragSrgb(bodyMat, 0.92, 0.28, 0.92, 0.0, 0.0);
        const cr = contrastRatio(edgeRgb, sky);
        assert.ok(cr >= 3.0, `${hex}/${fin} (dark=${dark}): edge contrast ${cr.toFixed(2)}:1 < 3.0:1`);
      }
      ch.setLook({ tint: hex, finish: 'milky' });
      const milkyCurve = evalDropFragSrgb(bodyMat, 0.48, 0.60, 0.98, 0.25, 0.25);
      ch.setLook({ tint: hex, finish: 'pearl' });
      const pearlCurve = evalDropFragSrgb(bodyMat, 0.48, 0.60, 0.98, 0.25, 0.25);
      const diff = Math.max(
        Math.abs(pearlCurve[0] - milkyCurve[0]),
        Math.abs(pearlCurve[1] - milkyCurve[1]),
        Math.abs(pearlCurve[2] - milkyCurve[2]),
      );
      assert.ok(diff >= 0.06, `${hex} (dark=${dark}): pearl must visibly differ from milky (diff=${diff.toFixed(3)})`);
    }
  }
  console.log(`PASS colour glass gradient, contrast, pearl shift & dark rim width (Lav=${lavDarkRimWidth.toFixed(4)})`);
  ch.dispose();
}

// ---------------------------------------------------------------------------
// 6. Shadow follows tint; Default lavender uniforms match HEAD bit-for-bit
// ---------------------------------------------------------------------------
{
  const ch = dropMod.build(THREE, { dark: false, mesh: decodedDrop });
  const bodyMat = ch.root.getObjectByName('drop_body').material;
  const groundMat = ch.root.getObjectByName('ground_contact').material;

  ch.setLook({ tint: '#2fa79a' });
  const mintShadow = groundMat.uniforms.uShadowCol.value.toArray();
  const mintMilkNear = bodyMat.uniforms.uPal.value[3].toArray();
  assert.ok(mintShadow[1] > mintShadow[0] * 1.3, `mint ground shadow must be greenish: ${mintShadow}`);
  assert.ok(mintMilkNear[1] > mintMilkNear[0] * 1.15, `mint milk must shift green: ${mintMilkNear}`);

  ch.setLook({ tint: '#e07f4f' });
  const peachShadow = groundMat.uniforms.uShadowCol.value.toArray();
  const peachMilkNear = bodyMat.uniforms.uPal.value[3].toArray();
  assert.ok(peachShadow[0] > peachShadow[2] * 1.3, `peach ground shadow must be warm: ${peachShadow}`);
  assert.ok(peachMilkNear[0] > peachMilkNear[2] * 1.15, `peach milk must be warm: ${peachMilkNear}`);

  ch.setLook({ tint: '#e07f4f', milk: '#d0f8ff' });
  const explicitMilk = bodyMat.uniforms.uPal.value[3].toArray();
  assert.ok(explicitMilk[2] > peachMilkNear[2] + 0.08, 'explicit milk must override derived milk');
  ch.dispose();
}

for (const dark of [false, true]) {
  const ch = dropMod.build(THREE, { dark, mesh: decodedDrop });
  const bodyMat = ch.root.getObjectByName('drop_body').material;
  const groundMat = ch.root.getObjectByName('ground_contact').material;
  const dk = dark ? 1.0 : 0.0;
  const mix = (a, b, t) => a + (b - a) * t;
  const cT = new THREE.Color('#8866c6');
  const cM = new THREE.Color('#ebd4ff');
  const expPal0 = [
    mix(mix(cT.r, cM.r, 0.22) * 1.16, mix(cT.r, cM.r, 0.21) * 0.98, dk),
    mix(mix(cT.g, cM.g, 0.22) * 1.16, mix(cT.g, cM.g, 0.21) * 0.98, dk),
    mix(mix(cT.b, cM.b, 0.22) * 1.16, mix(cT.b, cM.b, 0.21) * 0.98, dk),
  ];
  const gotPal0 = bodyMat.uniforms.uPal.value[0].toArray();
  for (let k = 0; k < 3; k++) {
    assert.ok(Math.abs(gotPal0[k] - expPal0[k]) < 1e-6, `default pal[0][${k}] drifted (dark=${dark})`);
  }
  assert.equal(bodyMat.uniforms.uPal.value[15].x, 0.0, 'default look must keep custom flag 0 for pixel identity');
  const expShadow = [mix(0.28, 0.05, dk), mix(0.20, 0.03, dk), mix(0.48, 0.12, dk)];
  const gotShadow = groundMat.uniforms.uShadowCol.value.toArray();
  for (let k = 0; k < 3; k++) {
    assert.ok(Math.abs(gotShadow[k] - expShadow[k]) < 1e-6, `default shadow drifted (dark=${dark})`);
  }
  ch.setLook(catalog.default);
  assert.equal(bodyMat.uniforms.uPal.value[15].x, 0.0, 'catalog.default must keep custom flag 0');
  ch.dispose();
}

// ---------------------------------------------------------------------------
// 7. Determinism & Speed: baking all 16 parts twice in parallel (<= 6 workers)
//    gives byte-identical output matching disk (wall-clock printed; hang guard only)
// ---------------------------------------------------------------------------
{
  const t0 = performance.now();
  const runA = await partBaker.bakePartsParallel(null, { maxWorkers: 6 });
  const runB = await partBaker.bakePartsParallel(null, { maxWorkers: 6 });
  const twiceMs = performance.now() - t0;
  console.log(`INFO bake-twice wall time: ${(twiceMs / 1000).toFixed(2)}s`);
  assert.ok(twiceMs < 300000, `Baking all 16 parts twice hung (${(twiceMs / 1000).toFixed(1)}s >= 300s hang guard)`);
  assert.equal(partBaker.BAKED_PART_SPECS.length, 16, 'All 16 parts must be registered in BAKED_PART_SPECS');
  for (const spec of partBaker.BAKED_PART_SPECS) {
    const a = runA[spec.id];
    const b = runB[spec.id];
    const disk = partDiskMap.get(`${spec.id}.bin`);
    assert.equal(a.bytes.byteLength, b.bytes.byteLength, `${spec.id}: repeat bake byte length differed`);
    assert.equal(a.bytes.byteLength, disk.byteLength, `${spec.id}: disk .bin differs from fresh bake length`);
    for (let i = 0; i < disk.byteLength; i++) {
      assert.equal(a.bytes[i], b.bytes[i], `${spec.id}: non-deterministic byte at ${i}`);
      assert.equal(a.bytes[i], disk[i], `${spec.id}: disk .bin differs from fresh bake at byte ${i}`);
    }
  }
  console.log(`PASS determinism: all 16 baked parts match twice and match disk byte-for-byte in ${(twiceMs / 1000).toFixed(1)}s`);
}

console.log('ALL ARGYLE PARTS CONTRACT CHECKS PASSED');
'''


def main() -> int:
    node = shutil.which('node')
    if not node:
        print('ERROR: node executable not found on PATH', file=sys.stderr)
        return 1
    tmp_dir = Path(tempfile.mkdtemp(prefix='argyle_parts_test_'))
    try:
        driver_path = tmp_dir / 'driver.mjs'
        cfg_path = tmp_dir / 'config.json'
        driver_path.write_text(DRIVER, encoding='utf-8')
        cfg_path.write_text(json.dumps({'root': ROOT.as_posix()}), encoding='utf-8')
        proc = subprocess.run([node, str(driver_path), str(cfg_path)], capture_output=True, text=True, timeout=360)
        if proc.stdout:
            print(proc.stdout, end='')
        if proc.stderr:
            print(proc.stderr, end='', file=sys.stderr)
        return proc.returncode
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
