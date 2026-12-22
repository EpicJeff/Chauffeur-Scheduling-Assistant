"""Task 3: gutter/downspout geometry, surface kind, stream suppression & pours (Node)."""
import json
import os
from pathlib import Path
import sys
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const crypto = await import('node:crypto');
const THREE = await import('three');
const { buildTwin, buildingKey, _gutterPlacementStats } = await import(file('static/twin/twin_generator.js'));
const G = await import(file('static/twin/gutters.js'));
const E = await import(file('static/twin/sky/eave_streams.js'));
const { eaveRunoff } = await import(file('static/twin/sky/roof_water.js'));
const { KINDS, kindRow } = await import(file('static/twin/surface_kinds.js'));
const { BAKE_GENERATOR_VERSION, keyInputs } = await import(file('static/twin/bake/key_inputs.js'));
const { buildAtlas } = await import(file('static/twin/bake/atlas.js'));
const { releaseBakeSource } = await import(file('static/twin/bake/source.js'));

const FT = 0.3048;
const clone = structuredClone;
const near = (a, b, e = 1e-3) => assert.ok(Math.abs(a - b) < e, `${a} != ${b} (eps ${e})`);
const rect = (x0, y0, x1, y1) => [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];

function house(length = 30, kind = 'gable', poly = rect(0, 0, length, 20), overhang = 1) {
  const b = {
    id: 'b', position: [0, 0], base: 0, rotation: 0,
    levels: [{ id: 'L1', elevation: 0, ceiling: 10, outline: poly }],
    rooms: [],
    walls: poly.map((a, i) => ({
      id: 'w' + i, from: a, to: poly[(i + 1) % poly.length],
      exterior: true, height: 10, thickness: 0.5, level: 'L1',
    })),
    openings: [],
    roof: { sections: [], extensions: [] },
    roofs: [],
  };
  const p = { units: 'ft', buildings: [b], site: {} };
  addRoof(p, 'r', [0, 0, length, 20], kind, { overhang });
  return p;
}

function addRoof(p, id, bounds, kind = 'hip', extra = {}) {
  const s = {
    id, roof: id, kind, ridge: 'x', pitch: 6, plate: 10, overhang: 1, level: 'L1', rect: bounds,
    plane_edges: { y0: 0, x1: 1, y1: 2, x0: 3 }, ...extra,
  };
  const low = s.low_side;
  const settings = ['y0', 'x1', 'y1', 'x0'].map(side =>
    kind === 'shed' ? (side === low ? 'sloped' : 'gable')
      : kind === 'gable' && side[0] === s.ridge ? 'gable' : 'sloped');
  const r = {
    id, area: rect(...bounds), overhang: s.overhang,
    edges: settings.map(setting => ({ setting, gutter: setting === 'sloped' })),
  };
  s.gutters = Object.fromEntries(['y0', 'x1', 'y1', 'x0'].filter((_, i) => settings[i] === 'sloped').map(side => [side, true]));
  p.buildings[0].roofs.push(r);
  p.buildings[0].roof.sections.push(s);
  return s;
}

function geometryDigest(root) {
  root.updateMatrixWorld(true);
  let triangles = 0;
  const h = crypto.createHash('sha256');
  const meshes = [];
  root.traverse(o => {
    if (!o.isMesh || !o.geometry?.attributes?.position) return;
    if (o.layers.isEnabled(31)) return;
    meshes.push(o);
  });
  for (const m of meshes) {
    const g = m.geometry;
    const pos = g.attributes.position;
    const idx = g.index;
    triangles += idx ? idx.count / 3 : pos.count / 3;
    const arr = new Float32Array(pos.array.buffer, pos.array.byteOffset, pos.array.byteLength / 4);
    h.update(Buffer.from(arr.buffer, arr.byteOffset, arr.byteLength));
    if (idx) h.update(Buffer.from(idx.array.buffer, idx.array.byteOffset, idx.array.byteLength));
  }
  return { meshes: meshes.length, triangles, posHash: h.digest('hex') };
}

function gutterTriangles(root) {
  root.updateMatrixWorld(true);
  const tris = [];
  const taggedMeshes = [];
  const v = [new THREE.Vector3(), new THREE.Vector3(), new THREE.Vector3()];
  root.traverse(o => {
    if (!o.isMesh || o.layers.isEnabled(31) || !o.geometry?.attributes?.position) return;
    const pos = o.geometry.attributes.position;
    const ranges = o.userData.snapRanges;
    const hasGutterRange = Array.isArray(ranges) && ranges.some(r => r.surfaceKind === 'gutter');
    if (o.userData.surfaceKind === 'gutter' || hasGutterRange) {
      taggedMeshes.push(o);
      const emitRange = (start, count) => {
        for (let i = start; i < start + count; i += 3) {
          for (let k = 0; k < 3; k++) v[k].fromBufferAttribute(pos, i + k).applyMatrix4(o.matrixWorld);
          tris.push(v.map(p => [p.x, p.y, p.z]));
        }
      };
      if (hasGutterRange) {
        for (const r of ranges) if (r.surfaceKind === 'gutter') emitRange(r.start, r.count);
      } else {
        emitRange(0, pos.count);
      }
    }
  });
  return { tris, taggedMeshes };
}

const disposeTwin = twin => {
  for (const g of Object.values(twin.groups)) {
    if (g?.traverse) g.traverse(o => o.geometry?.dispose?.());
    else if (g && typeof g === 'object') for (const sub of Object.values(g)) sub?.traverse?.(o => o.geometry?.dispose?.());
  }
};

// Baseline captured from base commit before Task 3 edits on household-2026-11-09.json
// Roof solid joins trim the household's overlapping walled roofs (main house
// ~123 ft², pool house ~28 ft²; no awning changes): 67978 -> 66636 triangles.
// With the join forced off the previous values (67978, 110f5efa...bb612) return.
// Default flat ceilings (v2.499.1037) add the household's ceilings: 66636 -> 67635;
// Room cover excludes ceilings: 29 courtyard streams again hit room 6ce76's
// floor-level pick box (roof @ +0.005 ft), rather than terrain after the
// full-height pick box rose above their eaves. The pre-ceiling stream hash returns.
// Wall tops, roof tucks and ceilings under the roof (build 079509) add
// closed ceiling steps and refit wall tops: 67635 -> 69234 tris, no new draws.
// Stairwell ceilings add floor cut edge faces for the 3 stairs: 69234 -> 69258.
// Inset stair cut finishes by .01 ft to hide slab walls: still 69258 tris, new position hash.
// Porch beams (+486) and fascia aprons (+40): 69258 -> 69784 triangles.
// Beam cover stays independent of the room/column proxy: all 1088 streams
// retain their pre-beam landing heights and digest exactly.
// Geometric clip order for porch/deck receivers re-triangulates five porch
// meshes (26 + 64 + 22 + 12 + 2 fewer triangles): 69784 -> 69658.
// Porch sides (build 4dbccf) frame the fixture's legacy screened porch: plate,
// mid rail, top rail and mullions replace the flat sheet: 69658 -> 70070.
// Dormer clipping, retained lower roofs and sheltered fascia (-40), then ceiling-owned stitching (+29).
// Covered roof stop (build 0a6258 task 3) removes the lower roof shell under a
// higher cover; with the stop removed in memory the old 70059/hash returns: 70059 -> 69521.
// Review fixes restore wall-approach strips and remove covered rake/shed bands:
// 69521 -> 69715 (+194): roof +131, soffit -16, ceilings +24, trim +55.
// Existing roof-dependent beam/fascia clipping follows the restored strips;
// no framing code changed. Full per-piece deltas are in the task 3 fix report.
// Exterior-wall span checks remove false opposite-side, diagonal and corner
// strips: 69715 -> 69384 (-331): roof -229, soffit -1, ceilings -24, trim -77.
// Trim includes -52 beam triangles as the screened porch ceiling returns to
// 9.677 ft; framing code is unchanged. Net from the first stop is -137 tris.
// Wall-strip overhang fix (task 3 review 3): finite exterior-wall spans now
// include a bay's side overhangs, merge probe-sized gaps and require occupied
// floor data for sheds. Household geometry is unchanged: 69384 -> 69384,
// with the same position/stream hashes; no baseline values need renumbering.
// Porch framing (build 0a6258 task 4): post-aligned beams are clipped at the
// existing roof envelope: porch 2d8254 -8; tolerant wall-edge matching removes
// two formerly false open-edge beams on porch 0afda4 (-24); shorter apron on
// roof 16659f -4; boxed soffits on 0cb2f1 +2, 16659f +6, 522b18 +4 and
// pool-house 828b78 +2. Net -22 triangles; draw/material counts unchanged.
// Task 4 review N1: only polygon endpoints own corners; roof split endpoints
// no longer borrow an adjacent beam's corner. Beam porch 2d8254: 160 -> 162
// (+2); apron roof 16659f: 4 -> 8 (+4). Net +6, with no new batches/materials.
// Position-only changes: beam 0afda4 (48), apron 0cb2f1 (5), soffits 16659f
// (6) and 522b18 (4). M1-only replay retains the previous count/hash exactly.
// Main has 78457 triangles after its later roof, dormer and stair changes.
// This build's continuing-wall fix closes wall-to-slab and roof contacts.
const EXPECTED_HOUSEHOLD_TRIS = 79686;
// Task 4 moves the supported slab/brackets into their own level batches. The
// traversal order changes; the owner geometry proof retains every vertex exactly.
// Previous traversal hash: ba229fe1cb8a11951a92d25779ecd88c46e6506826af93d3ceacb577de75d94f.
// Hash before build 079509: 9b375b11d16c8469ba717bbdbd08f728074402260ac17910e367620ef378aac1.
// Hash before stairwell ceilings: 4d17754a6457106d80fbd304c413a52a5eaa94d61f958588e8fbf097aa6e62c3.
// Hash before the stair cut inset: 4346d10b135d218589c2da699d87d1ed1507d671ae3d4d31d304e83cb9cd9d81.
// Before porch beams/aprons: d0ef724f00a4e0e7bbd037e2c7852b7f343f365925714c87b98fae54822c5402.
// Before universal geometric clip order: 47ad5ea2e1bc8900aaec7d84b1cfb6903083cb1fa6f2c2521c3ccf14de5b6da9.
// Before porch sides: 204c01b9ca2b353460c500be4ed71d0e5d5a064296241e3dacdc134dcf34e547.
// Before the covered roof stop: b5419a8fe66cf3bfc4bf10923d28201d3b85c0db6e47e027b5983528fa4fe957.
// Before exterior-wall spans: 31f4fda13cdaf99c356d16a180273ff682a2eec8e6dc7bc84c45285cfd77f89a.
// Before porch framing: bee469685c12dad4e28298e6e48e794115a34ed13adade4216105605850c627a.
// Before the N1 corner ownership fix: 1a07528d5538a28a68a8c3ad2dffadc544a0ca2647727f0e50115d5b238a1f95.
// Foundation posts and beams now merge in separate source order; positions and
// triangle count are unchanged, but their traversal hash changes.
const EXPECTED_HOUSEHOLD_HASH = '2625f63b8038f828d9a74a33d03cc92e2bce25b23a5aa4e1ba548b2af86738cf';
const EXPECTED_STREAM_COUNT = 1088;
// Porch sides: excluded from room cover; porches with sides use real rendered
// surfaces only (no flat proxy box at post/frame height). All 53 streams over
// the screened porch return to the roof; digest matches pre-sides 8b28ce74.
const EXPECTED_STREAM_HASH = '2b02e0aacdb8dc31f2ffc5d59bbe32771e087fa41dea365a1679a69bc2869535';

await test('test_free_pipe_drawn_closed_finite_in_existing_trim_batch', async () => {
 const p=house(),b=p.buildings[0];b.walls=[];b.levels[0].outline=rect(100,100,130,120);
 b.roofs[0].edges[0].downspouts=[{at:.5}];b.roof.sections[0].downspouts={y0:[{at:.5}]};
 const twin=buildTwin(p,input.kit,'high');await twin.ready;
 try {
  const sp=twin.gutters.spouts.find(s=>s.exact);assert.ok(sp);assert.equal(sp.mount,'free');
  const {tris,taggedMeshes}=gutterTriangles(twin.root);assert.ok(tris.flat(2).every(Number.isFinite));
  assert.equal(taggedMeshes.length,1);assert.equal(taggedMeshes[0].material,twin.materials.get('trim'));
  const vertical=tris.filter(t=>t.every(v=>v[1]<8*FT)&&t.some(v=>v[1]<2*FT));
  assert.ok(vertical.length>=16,'vertical tube and curved elbow drawn');
  const quant=v=>v.map(x=>Math.round(x*1e5)).join(',');
  const pipe=tris.filter(t=>t.every(v=>Math.abs(v[0]-sp.top[0])<.2&&v[1]<=sp.top[1]+1e-5));
  const edges=new Map();for(const t of pipe)for(let k=0;k<3;k++){
   const key=[quant(t[k]),quant(t[(k+1)%3])].sort().join('|');edges.set(key,(edges.get(key)||0)+1);
  }
  assert.ok(pipe.length>=32,'full pipe sweep isolated from gutter shell');
  assert.ok([...edges.values()].every(count=>count===2),'every pipe edge is paired: closed tube and caps');
  // Both the gutter joint and the elbow mouth are capped by the ordinary sweep.
  const mouth=tris.filter(t=>t.every(v=>Math.hypot(v[0]-sp.outlet.at[0],v[2]-sp.outlet.at[2])<.15&&Math.abs(v[1]-sp.outlet.at[1])<.15));
  assert.ok(mouth.length>=2,'closed mouth');
  const pours=E.eaveInstances(p,twin.roofSurfaces,input.kit,twin.gutters).pours;
  const pour=pours.find(v=>v.spout.id===sp.id);assert.ok(pour);assert.ok(pour.top[1]>pour.bottom);
 } finally {disposeTwin(twin);}
});

await test('test_no_gutters_identical_geometry', async () => {
  const twin = buildTwin(clone(input.plan), input.kit, 'high');
  await twin.ready;
  try {
    const d = geometryDigest(twin.root);
    assert.equal(d.triangles, EXPECTED_HOUSEHOLD_TRIS, `triangles ${d.triangles} != ${EXPECTED_HOUSEHOLD_TRIS}`);
    assert.equal(d.posHash, EXPECTED_HOUSEHOLD_HASH, `posHash ${d.posHash} != ${EXPECTED_HOUSEHOLD_HASH}`);
    const { taggedMeshes } = gutterTriangles(twin.root);
    assert.equal(taggedMeshes.length, 0, 'no gutter meshes when gutters are off');
  } finally { disposeTwin(twin); }
});

await test('test_gutter_follows_run_with_mitres_and_end_caps', async () => {
  // Hip roof with 2 adjacent guttered edges (y0 and x1) -> 1 open run with a 90 deg corner mitre and 2 free end caps.
  const p = house(30, 'hip', rect(0, 0, 30, 20), 1);
  p.buildings[0].roofs[0].edges[2].gutter = false;
  p.buildings[0].roofs[0].edges[3].gutter = false;
  delete p.buildings[0].roof.sections[0].gutters.y1;
  delete p.buildings[0].roof.sections[0].gutters.x0;
  // Also build an identical unguttered copy to confirm draw count does not grow.
  const pOff = clone(p);
  pOff.buildings[0].roofs[0].edges.forEach(e => e.gutter = false);
  pOff.buildings[0].roof.sections[0].gutters = {};

  const twinOff = buildTwin(pOff, input.kit, 'high'); await twinOff.ready;
  const twinOn = buildTwin(p, input.kit, 'high'); await twinOn.ready;
  try {
    const roofDraws = root => {
      let n = 0;
      root.getObjectByName('roof').traverse(o => { if (o.isMesh && !o.layers.isEnabled(31)) n++; });
      return n;
    };
    assert.equal(roofDraws(twinOn.root), roofDraws(twinOff.root), 'gutters merge into fascia/trim batch with 0 extra draws');
    const { tris, taggedMeshes } = gutterTriangles(twinOn.root);
    assert.ok(taggedMeshes.length > 0, 'gutter mesh tagged with userData.surfaceKind="gutter"');
    assert.ok(tris.length > 20, `expected gutter + downspout triangles, got ${tris.length}`);

    const runs = G.gutterRuns(p, twinOn.roofSurfaces);
    assert.equal(runs.length, 1);
    assert.equal(runs[0].segments.length, 2);
    const eaveY = runs[0].segments[0].a[1]; // world metres
    const pts = tris.flat();
    // Top of gutter is level with roof edge (within 1 cm), never significantly above it.
    const maxY = Math.max(...pts.map(pt => pt[1]));
    assert.ok(Math.abs(maxY - eaveY) < 0.015, `gutter top ${maxY} should match eave ${eaveY}`);

    // Mitre corner at (x = 31 ft, y = -1 ft) in plan -> world X = 31*FT, Z = +1*FT.
    // Outward 5 in (5/12 ft) along BOTH +X and +Z meets at (31 + 0.012 + 5/12, -1 - 0.012 - 5/12) in plan.
    const mitreX = (31 + 0.012 + 5 / 12) * FT;
    const mitreZ = (1 + 0.012 + 5 / 12) * FT;
    const hasMitreLip = pts.some(pt => Math.abs(pt[0] - mitreX) < 0.015 && Math.abs(pt[2] - mitreZ) < 0.015 && Math.abs(pt[1] - eaveY) < 0.015);
    assert.ok(hasMitreLip, `missing 45-degree mitred outer corner vertex near (${mitreX.toFixed(3)}, ${eaveY.toFixed(3)}, ${mitreZ.toFixed(3)})`);

    // End caps: at x = -1*FT (free end of y0) and z = -21*FT (free end of x1), there must be triangles
    // whose normal points along the run tangent (-X at start of y0, -Z at end of x1).
    const startX = -1 * FT, endZ = -21 * FT;
    const triNormal = t => {
      const a = new THREE.Vector3(...t[0]), b = new THREE.Vector3(...t[1]), c = new THREE.Vector3(...t[2]);
      return new THREE.Vector3().crossVectors(b.sub(a), c.sub(a)).normalize();
    };
    const startCaps = tris.filter(t => t.every(pt => Math.abs(pt[0] - startX) < 0.01 && pt[1] <= eaveY + 0.01 && pt[1] >= eaveY - 0.15) && Math.abs(triNormal(t).x) > 0.95);
    const endCaps = tris.filter(t => t.every(pt => Math.abs(pt[2] - endZ) < 0.01 && pt[1] <= eaveY + 0.01 && pt[1] >= eaveY - 0.15) && Math.abs(triNormal(t).z) > 0.95);
    assert.ok(startCaps.length >= 3, `expected flat end cap at run start, got ${startCaps.length} tris`);
    assert.ok(endCaps.length >= 3, `expected flat end cap at run end, got ${endCaps.length} tris`);

    // Open top: no horizontal triangles at eaveY spanning across the gutter top.
    const topFaces = tris.filter(t => t.every(pt => Math.abs(pt[1] - eaveY) < 0.005) && Math.abs(triNormal(t).y) > 0.9);
    assert.equal(topFaces.length, 0, 'gutter must be open on top (no top face)');
  } finally { disposeTwin(twinOff); disposeTwin(twinOn); }
});

await test('test_downspout_ends_in_curved_elbow', async () => {
  const p = house(30, 'gable', rect(0, 0, 30, 20), 1.5);
  const twin = buildTwin(p, input.kit, 'high'); await twin.ready;
  try {
    const runs = G.gutterRuns(p, twin.roofSurfaces);
    const spouts = G.downspouts(p, runs);
    assert.ok(spouts.length >= 2);
    const { tris } = gutterTriangles(twin.root);
    const pts = tris.flat();

    for (const s of spouts) {
      assert.equal(s.mount, 'wall');
      const wallBot = s.path.at(-2), out = s.outlet.at;
      const dx = out[0] - wallBot[0], dz = out[2] - wallBot[2];
      const reachFt = Math.hypot(dx, dz) / FT;
      // 1) Mouth reaches 0.5 ft out along outlet.dir, with no straight extension.
      near(reachFt, G.GUTTER.elbowFt, 0.01);
      const dotDir = (dx * s.outlet.dir[0] + dz * s.outlet.dir[2]) / Math.hypot(dx, dz);
      assert.ok(dotDir > 0.999, `elbow outlet aligns with outlet.dir: dot=${dotDir}`);
      // 2) Mouth centre is ~4 in above surface; rendered mouth bottom lip is 3-4 in above surface.
      near(out[1] / FT, 4 / 12, 0.02);
      // Extract the lower-elbow triangles around this spout (y < 1.2 ft, within 0.6 m XZ of wallBot).
      const elbowTris = tris.filter(tri =>
        tri.every(pt => pt[1] < 1.2 * FT && Math.hypot(pt[0] - wallBot[0], pt[2] - wallBot[2]) < 0.6)
      );
      assert.ok(elbowTris.length >= 32, `curved elbow needs >= 4 segments (>= 32 tris), got ${elbowTris.length}`);
      const elbowPts = elbowTris.flat();
      // No straight extension: max outward reach of any elbow vertex is ~0.55 ft (< 0.75 ft, never 3 ft).
      const outDistsFt = elbowPts.map(pt => ((pt[0] - wallBot[0]) * s.outlet.dir[0] + (pt[2] - wallBot[2]) * s.outlet.dir[2]) / FT);
      const maxOutFt = Math.max(...outDistsFt);
      assert.ok(maxOutFt >= 0.45 && maxOutFt <= 0.65, `mouth reaches ~0.5 ft with no straight extension (maxOut=${maxOutFt.toFixed(3)} ft)`);
      // Bottom of the mouth is 3-4 in above the receiving surface (0 ft).
      const mouthPts = elbowPts.filter(pt => {
        const d = ((pt[0] - wallBot[0]) * s.outlet.dir[0] + (pt[2] - wallBot[2]) * s.outlet.dir[2]) / FT;
        return d > maxOutFt - 0.08;
      });
      assert.ok(mouthPts.length >= 4, 'rendered mouth ring vertices present');
      const mouthBottomIn = (Math.min(...mouthPts.map(pt => pt[1])) / FT) * 12;
      const mouthCenterIn = ((Math.min(...mouthPts.map(pt => pt[1])) + Math.max(...mouthPts.map(pt => pt[1]))) / 2 / FT) * 12;
      assert.ok(mouthBottomIn >= 2.8 && mouthBottomIn <= 4.1, `mouth bottom must be 3-4 in above surface (got ${mouthBottomIn.toFixed(2)} in)`);
      assert.ok(mouthCenterIn >= 3.0 && mouthCenterIn <= 4.3, `mouth centre must be ~4 in above surface (got ${mouthCenterIn.toFixed(2)} in)`);

      // 3) Measure actual curved elbow segments directly from outer-bend face normals in the (outDir, y) plane:
      //    each segment of the bend has a distinct outward normal rotating from horizontal (+outDir, 0) to tilted (+outDir, +y).
      const alongX = -s.outlet.dir[2], alongZ = s.outlet.dir[0];
      const bendAngles = [];
      for (const tri of elbowTris) {
        const a = new THREE.Vector3(...tri[0]), bPt = new THREE.Vector3(...tri[1]), c = new THREE.Vector3(...tri[2]);
        const n = bPt.clone().sub(a).cross(c.clone().sub(a));
        if (n.length() < 1e-9) continue;
        n.normalize();
        // Keep only the convex outer-bend wall faces (normal strictly in the (outDir, y) plane, facing outward & upward).
        const nAlong = Math.abs(n.x * alongX + n.z * alongZ);
        const nOut = n.x * s.outlet.dir[0] + n.z * s.outlet.dir[2];
        if (nAlong > 0.05 || nOut < 0.05 || n.y < -0.05) continue;
        const deg = (Math.atan2(Math.max(0, n.y), nOut) * 180) / Math.PI;
        if (!bendAngles.some(prev => Math.abs(prev - deg) < 1.0)) bendAngles.push(deg);
      }
      bendAngles.sort((a, b) => a - b);
      // Expect vertical drop (0 deg) + >= 4 curved arc segments + mouth (75 deg) -> >= 5 distinct angles.
      assert.ok(bendAngles.length >= 5, `curved elbow must have >= 4 bend segments (>= 5 face orientations), got ${JSON.stringify(bendAngles.map(a => +a.toFixed(1)))}`);
      assert.ok(bendAngles.at(-1) >= 60 && bendAngles.at(-1) <= 80, `mouth exit angle should be 60-80 deg from vertical, got ${bendAngles.at(-1).toFixed(1)} deg`);
      for (let i = 0; i + 1 < bendAngles.length; i++) {
        const step = bendAngles[i + 1] - bendAngles[i];
        assert.ok(step < 30, `elbow bend step ${i} must be < 30 deg, got ${step.toFixed(1)} deg`);
      }

      // Verify 2x3 in cross-section on vertical drop (slice triangles at mid-wall height) with 3 in side along wall.
      const midY = (s.top[1] + wallBot[1]) / 2;
      const slicePts = [];
      for (const tri of tris) {
        const ys = tri.map(pt => pt[1]);
        if (Math.min(...ys) > midY || Math.max(...ys) < midY) continue;
        for (let k = 0; k < 3; k++) {
          const a = tri[k], b = tri[(k + 1) % 3];
          if ((a[1] - midY) * (b[1] - midY) <= 0 && Math.abs(b[1] - a[1]) > 1e-6) {
            const f = (midY - a[1]) / (b[1] - a[1]);
            const ix = a[0] + (b[0] - a[0]) * f, iz = a[2] + (b[2] - a[2]) * f;
            if (Math.hypot(ix - wallBot[0], iz - wallBot[2]) < 0.2) slicePts.push([ix, midY, iz]);
          }
        }
      }
      assert.ok(slicePts.length >= 4, 'vertical wall drop cross-section present at mid-wall');
      const spanX = Math.max(...slicePts.map(pt => pt[0])) - Math.min(...slicePts.map(pt => pt[0]));
      const spanZ = Math.max(...slicePts.map(pt => pt[2])) - Math.min(...slicePts.map(pt => pt[2]));
      near(spanX, 3 / 12 * FT, 0.008);
      near(spanZ, 2 / 12 * FT, 0.008);
    }
  } finally { disposeTwin(twin); }
});

await test('test_elbow_swivels_toward_grass_beside_walkway', async () => {
  _gutterPlacementStats.clearCache();
  const p = house(30, 'gable', rect(0, 0, 30, 20), 1);
  // Pin y0 spout to corner x=0 with a narrow walkway directly in front of the straight mouth; grass lies just to the side.
  p.buildings[0].roofs[0].edges[0].downspouts = [0];
  p.buildings[0].roof.sections[0].downspouts = { y0: [0] };
  p.site = { hardscape: [{ id: 'walk', kind: 'walkway', polygon: rect(-0.25, -7, 0.25, 0) }] };
  const twin = buildTwin(p, input.kit, 'high'); await twin.ready;
  try {
    const s = twin.gutters.spouts.find(v => v.edge.edge === 0);
    assert.ok(s && s.mount === 'wall', 'y0 wall spout exists');
    assert.equal(s.outlet.lands, 'grass', 'swiveled elbow reaches grass beside walkway');
    assert.ok(Math.abs(s.outlet.dir[0]) > 0.5, `elbow must swivel sideways off walkway (dir=${JSON.stringify(s.outlet.dir)})`);
    assert.ok(s.outlet.dir[2] >= -1e-4, 'swivel angle stays within 90 deg of outward normal');
    const wb = s.path.at(-2), out = s.outlet.at;
    near(Math.hypot(out[0] - wb[0], out[2] - wb[2]) / FT, G.GUTTER.elbowFt, 0.01);

    // Drawn elbow mouth and water pour both match the swiveled outlet position and direction.
    const res = E.eaveInstances(p, twin.roofSurfaces, input.kit, twin.gutters);
    const pour = res.pours.find(pr => pr.spout.id === s.id);
    assert.ok(pour && pour.lands === 'grass', 'pour lands on grass from swiveled elbow');
    assert.ok(Math.abs(pour.pourDir[0] - s.outlet.dir[0]) < 1e-4 && Math.abs(pour.pourDir[2] - s.outlet.dir[2]) < 1e-4);
    const { tris } = gutterTriangles(twin.root);
    const minDist = Math.min(...tris.flat().map(pt =>
      Math.hypot(pt[0] - pour.top[0], pt[1] - pour.top[1], pt[2] - pour.top[2])
    ));
    assert.ok(minDist < 0.06, `drawn swiveled elbow mouth matches pour top (dist=${minDist.toFixed(4)} m)`);
  } finally { disposeTwin(twin); }
});

await test('test_hang_stub_has_no_kickout', async () => {
  const p = house(30, 'gable', rect(0, 0, 30, 20), 1);
  p.buildings[0].roof.sections[0].plate = 22; // walls stop at 10 ft -> mount: 'hang'
  const twin = buildTwin(p, input.kit, 'high'); await twin.ready;
  try {
    const runs = G.gutterRuns(p, twin.roofSurfaces);
    const spouts = G.downspouts(p, runs);
    assert.ok(spouts.length >= 2);
    assert.ok(spouts.every(s => s.mount === 'hang' && s.flags.includes('hang') && s.flags.includes('stub')));
    const { tris } = gutterTriangles(twin.root);
    const pts = tris.flat();
    const minY = Math.min(...pts.map(pt => pt[1]));
    const lowestOutletY = Math.min(...spouts.map(s => s.outlet.at[1]));
    // No wall drop down toward ground; everything stays up near the eave/stub.
    assert.ok(minY >= lowestOutletY - 0.06, `hang stub must not drop below outlet (${minY} vs ${lowestOutletY})`);
    // Stub vertices exist right at the outlet.
    for (const s of spouts) {
      const stubPts = pts.filter(pt => Math.abs(pt[1] - s.outlet.at[1]) < 0.05 && Math.hypot(pt[0] - s.outlet.at[0], pt[2] - s.outlet.at[2]) < 0.1);
      assert.ok(stubPts.length >= 4, 'hang stub geometry exists at outlet');
    }
  } finally { disposeTwin(twin); }
});

await test('test_surface_kind_defaults_to_trim', async () => {
  const row = kindRow('gutter');
  assert.ok(row, 'gutter surface kind must exist in KINDS');
  assert.equal(row.scope, 'building');
  assert.deepEqual(row.fallback, { role: 'trim' });
  assert.equal(row.item, null);

  // Default: gutter uses same material as trim/fascia.
  const p = house(30, 'gable');
  const twinDefault = buildTwin(p, input.kit, 'high'); await twinDefault.ready;
  try {
    const { taggedMeshes } = gutterTriangles(twinDefault.root);
    assert.ok(taggedMeshes.length > 0);
    const trimMat = twinDefault.materials.get('trim');
    assert.ok(trimMat, 'trim material exists');
    assert.equal(taggedMeshes[0].material, trimMat, 'gutter defaults to trim/fascia material');
  } finally { disposeTwin(twinDefault); }

  // Custom override: building.materials.gutter overrides gutter without changing trim/fascia.
  const pCustom = clone(p);
  pCustom.buildings[0].materials = { gutter: { id: 'black_metal' } };
  const twinCustom = buildTwin(pCustom, input.kit, 'high'); await twinCustom.ready;
  try {
    const { taggedMeshes } = gutterTriangles(twinCustom.root);
    assert.ok(taggedMeshes.length > 0);
    const trimMat = twinCustom.materials.get('trim');
    assert.notEqual(taggedMeshes[0].material, trimMat, 'gutter override produces its own material');
    assert.equal(taggedMeshes[0].material.color.getHexString(), '1b1c1e', 'black_metal finish applied to gutter');
  } finally { disposeTwin(twinCustom); }
});

await test('test_guttered_edges_shed_no_streams', async () => {
  // 1) Roof section: gutter y0 only, leave y1 unguttered.
  const p = house(30, 'gable');
  p.buildings[0].roofs[0].edges[2].gutter = false;
  delete p.buildings[0].roof.sections[0].gutters.y1;
  const res = E.eaveInstances(p, new Map(), input.kit);
  assert.ok(res.eaves.every(e => e.side !== 'y0'), 'guttered edge y0 must shed no stream eaves');
  assert.ok(res.eaves.some(e => e.side === 'y1'), 'unguttered edge y1 must still stream');
  const streamOnly = res.instances.filter(i => !i.pour);
  assert.ok(streamOnly.length > 0 && streamOnly.every(i => i.eave.side === 'y1'), 'only y1 emits eave stream instances');

  // 2) Porch gutter: porch roof eaves shed no streams when porch.gutter = true.
  const pPorch = house(30, 'gable');
  pPorch.buildings[0].roof.sections = [];
  pPorch.buildings[0].roofs = [];
  const ps = addRoof(pPorch, 'porchroof', [0, -8, 30, 0], 'shed', { low_side: 'y0', plate: 8, pitch: 3, overhang: 1 });
  ps.gutters = {};
  pPorch.buildings[0].roofs[0].edges.forEach(e => e.gutter = false);
  pPorch.buildings[0].porches = [{ id: 'p', gutter: true, polygon: rect(0, -8, 30, 0), floor: 0, columns: [{ at: [0, -8], size: 0.5 }, { at: [30, -8], size: 0.5 }] }];
  const porchRes = E.eaveInstances(pPorch, new Map(), input.kit);
  assert.equal(porchRes.eaves.length, 0, 'guttered porch sheds no eave streams');
  assert.equal(porchRes.instances.filter(i => !i.pour).length, 0);

  // 3) An old awning crosses the real Python migration boundary before drawing.
  const pAw = clone(input.awningPlan);
  const twinAw = buildTwin(pAw, input.kit, 'high'); await twinAw.ready;
  try {
    const awRes = E.eaveInstances(pAw, twinAw.roofSurfaces, input.kit);
    assert.equal(awRes.eaves.filter(e => pAw.buildings[0].roof.sections[e.section]?.support).length, 0, 'guttered awning sheds no streams');
    assert.equal(awRes.instances.filter(i => !i.pour).length, 0, 'all guttered house+awning has 0 eave streams');
    assert.ok(awRes.instances.filter(i => i.pour).length >= 3, 'house + awning downspouts emit pours');
  } finally { disposeTwin(twinAw); }
});

await test('test_unguttered_roof_stream_instances_unchanged', async () => {
  const { inPolygon } = await import(file('static/twin/twin_ground.js'));
  const plan = clone(input.plan);
  const twin = buildTwin(plan, input.kit, 'high'); await twin.ready;
  try {
    twin.root.updateMatrixWorld(true);
    const res = E.eaveInstances(plan, twin.roofSurfaces, input.kit);
    assert.equal(res.eaves.length, 26);
    assert.equal(res.instances.length, EXPECTED_STREAM_COUNT);

    // Downward raycast against rendered meshes only (pick-layer proxies excluded):
    // every stream endpoint must lie within 1 mm of a rendered surface or on the
    // ground/site surface. Porch-with-sides cover never invents an air box.
    const renderedMeshes = [];
    twin.root.traverse(o => {
      if (o.isMesh && !o.layers.isEnabled(31) && o.visible) renderedMeshes.push(o);
    });
    const ray = new THREE.Raycaster();
    const down = new THREE.Vector3(0, -1, 0);
    const mainHouse = plan.buildings.find(b => b.id === 'main-house');
    const screenedPorch = mainHouse.porches.find(po => po.screened);
    const ang = -(mainHouse.rotation || 0) * Math.PI / 180;
    const toMainLocal = (wx, wz) => {
      const px = wx / FT - (mainHouse.position?.[0] || 0), py = -wz / FT - (mainHouse.position?.[1] || 0);
      return [Math.cos(ang) * px - Math.sin(ang) * py, Math.sin(ang) * px + Math.cos(ang) * py];
    };
    let screenedCount = 0;
    const preExistingProxyMisses = { '0.0015': 0, '3.3528': 0, '3.0717': 0 };
    for (const inst of res.instances) {
      const [x, topY, z] = inst.top;
      const bot = inst.bottom;
      const [lx, ly] = toMainLocal(x, z);
      const overScreened = inPolygon(screenedPorch.polygon, lx, ly);
      if (overScreened) screenedCount++;
      assert.ok(Math.abs(bot - 4.6465067) > 0.001, `stream must not stop in empty air at 4.6465 m (got ${bot})`);
      if (['ground', 'hardscape', 'bed', 'water'].includes(inst.landing)) continue;
      ray.set(new THREE.Vector3(x, topY, z), down);
      const hits = ray.intersectObjects(renderedMeshes, false);
      const minErr = hits.length ? Math.min(...hits.map(h => Math.abs(h.point.y - bot))) : Infinity;
      if (overScreened) {
        assert.ok(minErr <= 0.001, `screened-porch stream endpoint must lie within 1 mm of a rendered surface (err=${(minErr * 1000).toFixed(3)} mm, bot=${bot.toFixed(4)})`);
      } else if (minErr > 0.001) {
        // Non-porch-with-sides cover is untouched; pin only the exact pre-existing
        // non-porch-with-sides proxy artifacts (room:6ce76, floor:L2, open porch).
        const bucket = bot.toFixed(4);
        assert.ok(Object.hasOwn(preExistingProxyMisses, bucket),
          `unexpected stream endpoint not within 1 mm of rendered surface: bot=${bot.toFixed(4)}, err=${(minErr * 1000).toFixed(2)} mm`);
        preExistingProxyMisses[bucket]++;
      }
    }
    assert.ok(screenedCount >= 53, `expected >= 53 streams over screened porch, got ${screenedCount}`);
    assert.deepEqual(preExistingProxyMisses, { '0.0015': 29, '3.3528': 12, '3.0717': 1 });

    const eh = crypto.createHash('sha256');
    eh.update(JSON.stringify(res.instances.map(i => [i.top, i.bottom, i.landing, i.seed, i.rank, i.eaveS, i.cellStep, i.sheetCap, i.angle])));
    assert.equal(eh.digest('hex'), EXPECTED_STREAM_HASH, 'unguttered household stream instances must be identical');
  } finally { disposeTwin(twin); }

  // Synthetic 2-storey house with a screened porch and tall peak column under an upper eave:
  // 100% of streams (zero exceptions) must end within 1 mm of a rendered surface or ground.
  const p2 = house(24, 'gable', rect(0, 0, 24, 16), 1);
  const b2 = p2.buildings[0];
  b2.roofs[0].edges.forEach(e => { e.gutter = false; });
  b2.roof.sections[0].gutters = {};
  b2.roof.sections[0].plate = 20;
  b2.levels.push({ id: 'L2', elevation: 10, ceiling: 10, outline: rect(0, 0, 24, 16) });
  b2.walls.push(...b2.walls.map(w => ({ ...clone(w), id: w.id + '_L2', level: 'L2' })));
  b2.roof.sections[0].level = 'L2';
  const porchPoly = rect(4, -10, 20, 0);
  b2.rooms.push({ id: 'sp', kind: 'porch', level: 'L1', polygon: porchPoly, floor_offset_ft: 0 });
  b2.porches = [{
    id: 'sp', level: 'L1', polygon: porchPoly, floor: 0,
    columns: [{ at: [4.25, -9.75], size: 0.5 }, { at: [12, -9.75], size: 0.5 }, { at: [19.75, -9.75], size: 0.5 }],
    sides: { type: 'screened', lower: 'pickets', rail_in: 36 },
  }];
  const ps2 = addRoof(p2, 'sp-roof', [4, -10, 20, 0], 'gable', { ridge: 'y', pitch: 8, plate: 9, overhang: 1 });
  ps2.gutters = {};
  b2.roofs[1].edges.forEach(e => { e.gutter = false; });
  const twin2 = buildTwin(p2, input.kit, 'high'); await twin2.ready;
  try {
    twin2.root.updateMatrixWorld(true);
    const meshes2 = [];
    twin2.root.traverse(o => { if (o.isMesh && !o.layers.isEnabled(31) && o.visible) meshes2.push(o); });
    const ray2 = new THREE.Raycaster(), down2 = new THREE.Vector3(0, -1, 0);
    const res2 = E.eaveInstances(p2, twin2.roofSurfaces, input.kit);
    assert.ok(res2.instances.length > 0, 'synthetic house emits streams');
    for (const inst of res2.instances) {
      if (inst.landing === 'ground') {
        assert.ok(Math.abs(inst.bottom) <= 0.001, `ground stream at ${inst.bottom}`);
        continue;
      }
      ray2.set(new THREE.Vector3(inst.top[0], inst.top[1], inst.top[2]), down2);
      const hits = ray2.intersectObjects(meshes2, false);
      const minErr = hits.length ? Math.min(...hits.map(h => Math.abs(h.point.y - inst.bottom))) : Infinity;
      assert.ok(minErr <= 0.001, `synthetic screened-porch stream must hit rendered surface within 1 mm (err=${(minErr * 1000).toFixed(3)} mm, bot=${inst.bottom.toFixed(4)})`);
    }
  } finally { disposeTwin(twin2); }
});

await test('test_pours_follow_runoff_and_share', async () => {
  // 40 ft gable: each run gets 2 downspouts (share 0.5); 30 ft gable gets 1 downspout per run (share 1.0).
  const p1 = house(30, 'gable');
  const p2 = house(40, 'gable');
  const res1 = E.eaveInstances(p1, new Map(), input.kit);
  const res2 = E.eaveInstances(p2, new Map(), input.kit);
  const pours1 = res1.instances.filter(i => i.pour);
  const pours2 = res2.instances.filter(i => i.pour);
  assert.equal(pours1.length, 2);
  assert.equal(pours2.length, 4);

  // Curved elbow pour shape: falls ~4 in (0.33 ft), throws ~0.16-0.25 ft forward along outlet.dir.
  for (const pr of pours1) {
    near(pr.share, 1.0, 1e-4);
    near(pr.top[1] - pr.bottom, (4 / 12) * FT, 0.03);
    assert.ok(pr.pourForward >= 0.14 * FT && pr.pourForward <= 0.30 * FT, `pourForward=${(pr.pourForward / FT).toFixed(3)} ft`);
    assert.ok(Math.abs(Math.hypot(...pr.pourDir) - 1) < 1e-4);
  }
  // Share scaling: share=1.0 pour has strictly larger width and share magnitude than share=0.5 pour.
  assert.ok(pours1[0].pourWidth > pours2[0].pourWidth, `share=1 width (${pours1[0].pourWidth}) > share=0.5 width (${pours2[0].pourWidth})`);
  assert.ok(pours1[0].share > pours2[0].share);

  // Hang/stub pour uses landing sampler for full-height fall to receiving surface.
  const pHang = house(30, 'gable');
  pHang.buildings[0].roof.sections[0].plate = 22;
  const hangPours = E.eaveInstances(pHang, new Map(), input.kit).instances.filter(i => i.pour);
  assert.ok(hangPours.length >= 2);
  for (const pr of hangPours) {
    assert.ok(pr.top[1] - pr.bottom > 5.0, `hang stub pour must fall full height to ground, got ${(pr.top[1] - pr.bottom).toFixed(2)} m`);
  }

  // lands: 'roof' gets a short pour onto the lower roof.
  const pUpper = house(30, 'gable');
  const b = pUpper.buildings[0];
  b.roof.sections[0].plate = 20;
  b.levels.push({ id: 'L2', elevation: 10, ceiling: 10, outline: rect(0, 0, 30, 20) });
  b.walls.push(...b.walls.map(w => ({ ...clone(w), id: w.id + 'up', level: 'L2' })));
  b.roof.sections[0].level = 'L2';
  addRoof(pUpper, 'lower', [-5, -8, 35, -0.1], 'flat', { plate: 7, overhang: 0 });
  const roofPours = E.eaveInstances(pUpper, new Map(), input.kit).instances.filter(i => i.pour && i.lands === 'roof');
  assert.ok(roofPours.length >= 1, 'expected roof-landing pour');
  assert.ok(roofPours[0].bottom >= 7 * FT - 0.05 && roofPours[0].top[1] - roofPours[0].bottom < 0.6, 'short pour onto lower roof');

  // Driven by eaveFlow via eaveRunoff: at eaveRunoff === 0 there is NO pour; at heavy rain pours run.
  const scene = new THREE.Scene();
  const sys = E.createEaveStreams(scene, { tier: 'high' });
  sys.setPlan(p1, new Map(), input.kit);
  assert.ok(sys.streams && sys.mist, 'pour uses existing streams and mist meshes');
  assert.equal(sys.streams.material.vertexShader, sys.mist.material.vertexShader, 'same program');
  assert.equal(sys.streams.material.fragmentShader, sys.mist.material.fragmentShader, 'same program');
  assert.ok(!sys.streams.material.fragmentShader.includes('sampler'), 'no new sampler');

  const dryRunoff = eaveRunoff({ flow: 1, wet: 0.1 }); // wet < 0.25 -> eaveRunoff === 0
  assert.equal(dryRunoff, 0);
  sys.update({ flow: dryRunoff, wet: 0.1 }, 10);
  assert.equal(sys.group.visible, false, 'no pour when eaveRunoff is 0');
  assert.equal(sys.streams.geometry.instanceCount, 0, '0 pour instances drawn when eaveRunoff is 0');

  const wetRunoff = eaveRunoff({ flow: 1, wet: 1 });
  assert.equal(wetRunoff, 1);
  sys.update({ flow: wetRunoff, wet: 1 }, 11);
  assert.equal(sys.group.visible, true, 'pours visible when eaveRunoff > 0');
  assert.equal(sys.streams.geometry.instanceCount, 2, 'all 2 downspouts pour');
  sys.dispose();
});

await test('test_drains_to_runs_get_no_pour', async () => {
  const p = house(30, 'gable');
  // Suppress downspouts on edge 0 -> edge 0 run gets drainsTo pointing to edge 2's downspout.
  p.buildings[0].roofs[0].edges[0].downspouts = [];
  p.buildings[0].roof.sections[0].downspouts = { y0: [] };
  const runs = G.gutterRuns(p);
  const spouts = G.downspouts(p, runs);
  assert.equal(runs.length, 2);
  assert.equal(spouts.length, 1);
  assert.ok(runs.some(r => r.drainsTo === spouts[0].id), 'orphan run drainsTo receiving spout');

  const res = E.eaveInstances(p, new Map(), input.kit);
  const pours = res.instances.filter(i => i.pour);
  assert.equal(pours.length, 1, 'drainsTo run gets no pour of its own');
  assert.equal(pours[0].spout.id, spouts[0].id);
  near(pours[0].share, 1.0, 1e-4);
});

await test('test_line_corner_generator_stamp_is_selective', async () => {
  const stamp = rows => keyInputs({plan:{light_fixtures:{'light.test':rows}}}).generator;
  const line = path => ({shape:'line',path});
  assert.equal(stamp([]),BAKE_GENERATOR_VERSION);
  assert.equal(stamp([line([[0,0,4],[3,0,4]])]),BAKE_GENERATOR_VERSION);
  assert.equal(stamp([line([[0,0,4],[3,0,4],[24,0,4]])]),BAKE_GENERATOR_VERSION);
  assert.equal(stamp([line([[0,0,4],[0,0,4],[60,0,4]])]),BAKE_GENERATOR_VERSION);
  assert.equal(stamp([line([[0,0,4],[3,0,4],[0,0,4]])]),BAKE_GENERATOR_VERSION+'+line-corners-1','reversing direction starts a new run');
  assert.equal(stamp([{shape:'area',path:[[0,0,4],[3,0,4],[3,11,4]]}]),BAKE_GENERATOR_VERSION);
  assert.equal(stamp([line([[0,0,4],[3,0,4],[3,11,4]])]),BAKE_GENERATOR_VERSION+'+line-corners-1');
  const plan={light_fixtures:{'light.a':[line([[0,0,4],[3,0,4]])],'light.b':[line([[0,0,4],[3,0,4],[3,11,4]])]}};
  assert.equal(keyInputs({plan}).generator,BAKE_GENERATOR_VERSION+'+line-corners-1');
  assert.equal(keyInputs({plan,bakePlan:{}}).generator,BAKE_GENERATOR_VERSION,'bakePlan remains authoritative');
});

await test('test_mantel_ends_generator_stamp_is_selective', async () => {
  const stamp = b => keyInputs({plan:{buildings:[b]}}).generator;
  const make = (at=[3,-8]) => ({
    levels:[{id:'L1',elevation:3,ceiling:9}],walls:[],
    rooms:[{id:'p',kind:'porch',level:'L1',polygon:[[0,-8],[16,-8],[16,0],[0,0]]}],
    porches:[{id:'p',level:'L1',polygon:[[0,-8],[16,-8],[16,0],[0,0]],columns:[],
      fireplaces:[{at,mantel:{},hearth:{}}]}],
  });
  const cut = b => stamp(b).includes('+mantel-ends-1');
  assert.ok(cut(make()),'flush inset cuts at open polygon edge');
  assert.ok(!cut(make([8,-8])),'mid-side stays on existing bake stamp');
  const missing=make();delete missing.porches[0].fireplaces[0].mantel;
  assert.ok(!cut(missing),'hearth within the body is unchanged');
  const post=make([3.12,-8]);post.porches[0].columns=[{at:[-.15,-7.5],size:.5}];
  post.porches[0].fireplaces[0].placement='bump_out';
  assert.ok(cut(post),'post alone cuts a bump-out mantel');
  const screen=make([3.12,-8]);screen.porches[0].sides={type:'screened'};
  assert.ok(cut(screen),'side frame cuts an end');
  const stored=make();stored.porches_detail=stored.porches;delete stored.porches;
  assert.ok(cut(stored),'stored porch setup shares the rule');
  for(const state of ['ghost','proposal']) for(const owner of ['porch','room','fireplace']) {
    const b=make();
    (owner==='porch'?b.porches[0]:owner==='room'?b.rooms[0]:b.porches[0].fireplaces[0]).state=state;
    assert.ok(!cut(b),state+' '+owner+' does not invalidate');
  }
});

await test('test_mantel_ends_porch_only_room_fallback', async () => {
  // .18 ft clears the house wall, but not a phantom .75 in screen frame.
  for (const id of ['legacy-porch', undefined]) {
    const p={id,polygon:[[0,-8],[16,-8],[16,0],[0,0]],columns:[],sides:{type:'screened'},
      fireplaces:[{at:[16,-3.18],placement:'bump_out',width_ft:6,mantel:{}}]};
    const b={levels:[{id:'L1',elevation:3,ceiling:9}],
      walls:[{level:'L1',from:[0,0],to:[16,0],exterior:true}],
      // An id-less unrelated room must never be mistaken for the porch.
      rooms:[{polygon:p.polygon,level:'L1'}],porches:[p]};
    assert.ok(!keyInputs({plan:{buildings:[b]}}).generator.includes('+mantel-ends-1'),
      'porch-only fallback recognizes house wall, including omitted level/id');
  }
});


await test('fireplace_full_stamp_only_for_settled_options',async()=>{
 const stamp=b=>keyInputs({plan:{buildings:[b]}}).generator.includes('+fireplace-full-1');
 for(const collection of ['room','porches','porches_detail'])for(const options of [{band_in:4},{mantel:{style:'full'}}]){
  const make=fp=>collection==='room'?{fireplaces:[fp]}:{[collection]:[{fireplaces:[fp]}]};
  assert.ok(stamp(make(options)));
  for(const state of ['ghost','proposal'])assert.ok(!stamp(make({...options,state})));
  for(const defaults of [{},{band_in:0},{mantel:{style:'shelf'}}])assert.ok(!stamp(make(defaults)));
  if(collection!=='room')for(const state of ['ghost','proposal'])assert.ok(!stamp({[collection]:[{state,fireplaces:[options]}]}));
 }
});

await test('built_in_bake_stamp_is_conditional', async () => {
  const stamp = b => keyInputs({plan:{buildings:[b]}}).generator;
  const outline = rect(0, 0, 20, 16);
  const make = (runs = []) => ({
    id: 'b', levels: [{id: 'L1', elevation: 0, ceiling: 9, outline}],
    rooms: [{id: 'room', level: 'L1', polygon: outline}],
    walls: [{id: 'w0', level: 'L1', from: [0, 0], to: [20, 0], height: 9, thickness: 0.5}],
    runs,
  });
  assert.ok(!stamp(make()).includes('+built-ins-1'), 'absent without runs');
  assert.ok(!stamp(make([{id:'run:0',kind:'kitchen',host:{wall:'w0',side:'left'},at:10,elements:[{type:'base',width_in:36}]}])).includes('+built-ins-1'), 'kitchen-only omits +built-ins-1');
  const bi = {id:'run:0',kind:'built_in',host:{wall:'w0',side:'left'},at:10,elements:[{type:'cabinet'}]};
  assert.ok(stamp(make([bi])).includes('+built-ins-1'), 'settled built-in adds +built-ins-1');
  assert.ok(stamp(make([bi])).includes('+runs-1'), 'settled built-in keeps +runs-1');
  for (const state of ['ghost', 'proposal']) assert.ok(!stamp(make([{...bi, state}])).includes('+built-ins-1'), state + ' built-in omits stamp');
  assert.ok(!stamp(make([{...bi, host:{wall:'missing',side:'left'}}])).includes('+built-ins-1'), 'invalid built-in omits stamp');
});

await test('island_and_extension_bake_stamp_is_conditional', async () => {
  const stamp = b => keyInputs({plan:{buildings:[b]}}).generator;
  const outline = rect(0, 0, 20, 16);
  const make = (runs = []) => ({
    id: 'b', levels: [{id: 'L1', elevation: 0, ceiling: 9, outline}],
    rooms: [{id: 'room', level: 'L1', polygon: outline}],
    walls: [{id: 'w0', level: 'L1', from: [0, 0], to: [20, 0], height: 9, thickness: 0.5}],
    runs,
  });
  assert.ok(!stamp(make()).includes('+islands-1'), 'absent without runs');
  const kr = {id:'run:0',kind:'kitchen',host:{wall:'w0',side:'left'},at:10,elements:[{type:'base',width_in:36}]};
  assert.ok(!stamp(make([kr])).includes('+islands-1'), 'plain kitchen omits +islands-1');
  const isl = {id:'run:0',kind:'island',host:{floor:'room'},at:[10,8],elements:[{type:'base',width_in:36}]};
  assert.ok(stamp(make([isl])).includes('+islands-1'), 'settled island adds +islands-1');
  assert.ok(!stamp(make([isl])).includes('+runs-1'), 'settled island omits +runs-1');
  for (const state of ['ghost', 'proposal']) assert.ok(!stamp(make([{...isl, state}])).includes('+islands-1'), state + ' island omits stamp');
  assert.ok(!stamp(make([{...isl, host:{floor:'missing'}}])).includes('+islands-1'), 'invalid island omits stamp');
  const ext = {...kr, extension:{end:'end',length_in:36}};
  assert.ok(stamp(make([ext])).includes('+islands-1') && stamp(make([ext])).includes('+runs-1'), 'settled extension adds +islands-1 and +runs-1');
  for (const state of ['ghost', 'proposal']) assert.ok(!stamp(make([{...ext, state}])).includes('+islands-1'), state + ' extension omits stamp');
  assert.ok(!stamp(make([{...ext, host:{wall:'missing',side:'left'}}])).includes('+islands-1'), 'invalid extension omits stamp');
});

await test('kitchen_details_bake_stamp_is_conditional', async () => {
  const b=house().buildings[0],w=b.walls[0],stamp=b=>keyInputs({plan:{buildings:[b]}}).generator;
  b.rooms=[{id:'kitchen',level:w.level,polygon:b.levels[0].outline}];
  const basic={id:'run:0',kind:'kitchen',host:{wall:w.id,side:'left'},at:8,elements:[{type:'base',width_in:36}]};
  const has=r=>stamp({...b,runs:[r]}).includes('+kitchen-details-1');
  assert.equal(has(basic),false);
  for(const type of ['stacked','chimney_hood','hutch','niche','floating_shelf']){
    const r={...basic,elements:[{type:type==='chimney_hood'?'range':'base',width_in:36,upper:{type}}]};
    assert.equal(has(r),true,type);
    for(const state of ['ghost','proposal'])assert.equal(has({...r,state}),false);
  }
  assert.equal(has({...basic,backsplash:'full'}),true);
  assert.equal(has({...basic,backsplash:'uppers'}),false);
  assert.equal(has({...basic,kind:'built_in',elements:[{type:'cabinet',upper:{type:'stacked'}}]}),false);
  assert.equal(has({...basic,backsplash:'bad'}),false);
});

await test('kitchen_appliances_stamp_and_sink_role',async()=>{
 const p=house(),b=p.buildings[0];b.rooms=[{id:'kitchen',level:'L1',polygon:b.levels[0].outline}];
 const r={id:'run:0',host:{wall:'w0',side:'left'},at:10,elements:[{type:'base'}]};b.runs=[r];
 const has=()=>keyInputs({plan:p}).generator.includes('+kitchen-appliances-1');assert.equal(has(),false);
 for(const e of [{type:'rangetop'},{type:'base',forward_in:1},{type:'filler',variant:'fluted'},{type:'beverage_fridge'},{type:'wine_column'},{type:'appliance_bay'},{type:'fridge',alcove:true},{type:'sink',style:'apron'}]){
  r.elements=[e];assert.equal(has(),true,JSON.stringify(e));
  for(const state of ['ghost','proposal']){r.state=state;assert.equal(has(),false);}delete r.state;
  r.host.wall='missing';assert.equal(has(),false);r.host.wall='w0';
 }
 r.elements=[{type:'sink'}];assert.equal(has(),false);
 r.materials={sink:{id:'invented-sink-finish'}};const kit=clone(input.kit);
 kit.manifest['invented-sink-finish']={kind:'material',household:true,revision:1,color:'#ffffff'};
 const key=()=>buildingKey(p,b,kit,'high'),before=key();kit.manifest['invented-sink-finish'].revision=2;
 assert.notEqual(key(),before,'sink stainless role tracks library revisions');
});

await test('kitchen_hood_and_box_finish_revisions_invalidate_bake_key', async () => {
  for (const slot of ['box','hood']) {
    const p=house(),b=p.buildings[0],id='invented-run-finish';
    b.rooms=[{id:'kitchen',level:'L1',polygon:b.levels[0].outline}];
    b.runs=[{id:'run:0',kind:'kitchen',host:{wall:'w0',side:'left'},at:8,
      elements:[{type:'range',width_in:36,upper:{type:'chimney_hood'}}],materials:{[slot]:{id}}}];
    const kit=clone(input.kit);
    kit.manifest[id]={kind:'material',household:true,revision:1,color:'#888888'};
    const key=()=>buildingKey(p,b,kit,'high'),before=key();
    kit.manifest[id].revision=2;
    assert.notEqual(key(),before,slot+' revision of the same material must invalidate retained bake/atlas geometry');
  }
});

await test('room_fireplace_bake_stamp_is_conditional', async () => {
  const stamp=b=>keyInputs({plan:{buildings:[b]}}).generator;
  assert.equal(stamp({}),BAKE_GENERATOR_VERSION);
  assert.equal(stamp({fireplaces:[]}),BAKE_GENERATOR_VERSION);
  for(const state of ['ghost','proposal'])assert.equal(stamp({fireplaces:[{state,model:'insert'}]}),BAKE_GENERATOR_VERSION);
  assert.equal(stamp({fireplaces:[{id:'fire:0'}]}),BAKE_GENERATOR_VERSION+'+room-fireplaces-1');
  assert.equal(stamp({fireplaces:[{id:'fire:0',model:'insert'}]}),BAKE_GENERATOR_VERSION+'+room-fireplaces-1+fireplace-model-fit-1');
});

await test('test_generator_version_bumped', async () => {
  // Surviving-roof wall caps require a rebake even on plain houses.
  // Gutter preferences and inactive pieces do not control the universal stamp.
  assert.equal(BAKE_GENERATOR_VERSION, 'windows-wall-cap-1');
  assert.equal(keyInputs({plan:house()}).generator,BAKE_GENERATOR_VERSION);
  const stamp = building => keyInputs({plan:{buildings:[building]}}).generator;
  assert.equal(stamp({stairs:[{}]}),BAKE_GENERATOR_VERSION+'+stair-wall-fit-2');
  assert.equal(stamp({porches:[{foundation:{type:'solid'}}]}),BAKE_GENERATOR_VERSION);
  assert.equal(stamp({porches:[{sides:{type:'screened'}}]}),BAKE_GENERATOR_VERSION+'+porch-sides-1+porch-posts-1');
  assert.equal(stamp({porches:[{sides:{type:'railing'}}]}),BAKE_GENERATOR_VERSION+'+porch-sides-1+porch-posts-1');
  assert.equal(stamp({porch:{screened:true}}),BAKE_GENERATOR_VERSION+'+porch-sides-1+porch-posts-1');
  assert.equal(stamp({porches:[{foundation:{type:'enclosed'}}]}),BAKE_GENERATOR_VERSION+'+porch-skirt-2+porch-posts-1');
  assert.equal(stamp({porches_detail:[{foundation:{type:'enclosed'},sides:{type:'screened'}}]}),BAKE_GENERATOR_VERSION+'+porch-sides-1+porch-skirt-2+porch-posts-1');
  assert.equal(stamp({porches:[{foundation:{type:'posts'}}]}),BAKE_GENERATOR_VERSION+'+porch-posts-1');
  assert.equal(stamp({porches_detail:[{sides:{type:'railing'}}]}),BAKE_GENERATOR_VERSION+'+porch-sides-1+porch-posts-1');
  assert.equal(stamp({porches:[{screened:true,sides:{type:'open'}}]}),BAKE_GENERATOR_VERSION+'+porch-posts-1');
  assert.equal(stamp({porches:[{screened:false}]}),BAKE_GENERATOR_VERSION+'+porch-posts-1');
  assert.equal(stamp({porches:[{sides:{type:'open',rail_in:40}}]}),BAKE_GENERATOR_VERSION+'+porch-posts-1');
  assert.equal(stamp({porches:[{doors:[{at:[8,-6]}]}]}),BAKE_GENERATOR_VERSION+'+porch-posts-1+porch-doors-1');
  assert.equal(stamp({porches_detail:[{sides:{type:'screened'},doors:[{at:[8,-6]}]}]}),BAKE_GENERATOR_VERSION+'+porch-sides-1+porch-posts-1+porch-doors-1');
  assert.equal(stamp({porches_detail:[{foundation:{type:'enclosed'},sides:{type:'screened'},doors:[{at:[8,-6]}]}]}),BAKE_GENERATOR_VERSION+'+porch-sides-1+porch-skirt-2+porch-posts-1+porch-doors-1');
  assert.equal(stamp({porches:[{doors:[]}]}),BAKE_GENERATOR_VERSION+'+porch-posts-1');
  assert.equal(stamp({porches:[{fireplaces:[{at:[8,-6]}]}]}),BAKE_GENERATOR_VERSION+'+porch-posts-1+porch-fireplaces-4+fireplace-battens-1');
  assert.equal(stamp({porches:[{fireplaces:[{at:[8,-6],model:'insert'}]}]}),BAKE_GENERATOR_VERSION+'+porch-posts-1+porch-fireplaces-3+fireplace-model-fit-1+fireplace-battens-1','model-only fireplace invalidates its fitted placement');
  assert.equal(stamp({porches:[{fireplaces:[{model:'insert'},{}]}]}),BAKE_GENERATOR_VERSION+'+porch-posts-1+porch-fireplaces-4+fireplace-model-fit-1+fireplace-battens-1','mixed fireplaces invalidate model placement and built-in receiving geometry');
  assert.equal(stamp({porches_detail:[{fireplaces:[{model:'insert'}]}]}),BAKE_GENERATOR_VERSION+'+porch-posts-1+porch-fireplaces-3+fireplace-model-fit-1+fireplace-battens-1','stored porch models also invalidate placement');
  assert.equal(stamp({porches_detail:[{sides:{type:'screened'},fireplaces:[{at:[8,-6]}]}]}),BAKE_GENERATOR_VERSION+'+porch-sides-1+porch-posts-1+porch-fireplaces-4+fireplace-battens-1');
  assert.equal(stamp({porches_detail:[{foundation:{type:'enclosed'},sides:{type:'screened'},doors:[{at:[8,-6]}],fireplaces:[{at:[4,-6]}]}]}),BAKE_GENERATOR_VERSION+'+porch-sides-1+porch-skirt-2+porch-posts-1+porch-doors-1+porch-fireplaces-4+fireplace-battens-1');
  assert.equal(stamp({porches:[{fireplaces:[]}]}),BAKE_GENERATOR_VERSION+'+porch-posts-1');

  assert.equal(stamp({porches:[{state:'ghost',foundation:{type:'posts'}}]}),BAKE_GENERATOR_VERSION);
  assert.equal(stamp({porches:[{state:'proposal',foundation:{type:'posts'}}]}),BAKE_GENERATOR_VERSION+'+porch-posts-1');
  for (const state of ['ghost','proposal']) {
    // A proposal porch still bakes its posts; only its doors and fireplaces stay out.
    const posts = state === 'proposal' ? '+porch-posts-1' : '';
    assert.equal(stamp({stairs:[{state}]}),BAKE_GENERATOR_VERSION);
    assert.equal(stamp({porches:[{state}]}),BAKE_GENERATOR_VERSION+posts);
    assert.equal(stamp({porches:[{state,doors:[{at:[8,-6]}]}]}),BAKE_GENERATOR_VERSION+posts);
    assert.equal(stamp({porches:[{state,fireplaces:[{at:[8,-6]}]}]}),BAKE_GENERATOR_VERSION+posts);
    assert.equal(stamp({rooms:[{kind:'porch',state}]}),BAKE_GENERATOR_VERSION);
  }
  for (const building of [{porch:{}}, {porches:[{}]}, {porches_detail:[{}]},
    {rooms:[{kind:'porch'}]}, {roof:{sections:[{gable_ends:{x0:'closed'}}]}}]) {
    const posts = building.roof || building.rooms ? '' : '+porch-posts-1';
    assert.equal(stamp(building),BAKE_GENERATOR_VERSION+posts);
    assert.equal(stamp({...building,stairs:[{}]}),BAKE_GENERATOR_VERSION+posts+'+stair-wall-fit-2');
  }
  assert.equal(stamp({roof:{sections:[{gable_ends:{}}]}}),BAKE_GENERATOR_VERSION);
  assert.equal(keyInputs({plan:input.plan}).generator,BAKE_GENERATOR_VERSION+'+porch-sides-1+porch-posts-1');
});

await test('test_two_building_garage_under_eave_pipe_and_pour_agree', async () => {
  // Reproduces review I-1: a separate flat-roofed garage building under the house's y0 eave.
  const p = house(30, 'gable', rect(0, 0, 30, 20), 1);
  const b = p.buildings[0];
  b.levels.push({ id: 'L2', elevation: 10, ceiling: 10, outline: rect(0, 0, 30, 20) });
  b.walls.push(...b.walls.map(w => ({ ...clone(w), id: w.id + '_L2', level: 'L2' })));
  b.roof.sections[0].plate = 20;
  b.roof.sections[0].level = 'L2';

  const gPoly = rect(0, 0, 40, 14);
  const garage = {
    id: 'garage', position: [-5, -14], base: 0, rotation: 0,
    levels: [{ id: 'G1', elevation: 0, ceiling: 7, outline: gPoly }],
    rooms: [],
    walls: gPoly.map((a, i) => ({
      id: 'gw' + i, from: a, to: gPoly[(i + 1) % 4],
      exterior: true, height: 7, thickness: 0.5, level: 'G1',
    })),
    openings: [],
    roof: {
      sections: [{
        id: 'gr', roof: 'gr', kind: 'flat', ridge: 'x', pitch: 0, plate: 7, overhang: 0, level: 'G1',
        rect: [0, 0, 40, 14], plane_edges: { y0: 0, x1: 1, y1: 2, x0: 3 },
      }],
      extensions: [],
    },
    roofs: [{
      id: 'gr', area: gPoly, overhang: 0,
      edges: [0, 1, 2, 3].map(() => ({ setting: 'gable', gutter: false })),
    }],
  };
  p.buildings.push(garage);

  _gutterPlacementStats.clearCache();
  const twin = buildTwin(p, input.kit, 'high');
  await twin.ready;
  try {
    const res = E.eaveInstances(p, twin.roofSurfaces, input.kit, twin.gutters);
    const roofSpout = twin.gutters.spouts.find(s => s.outlet.lands === 'roof');
    assert.ok(roofSpout, 'house y0 downspout must land on neighbouring garage roof');
    const roofPour = res.pours.find(pr => pr.spout.id === roofSpout.id);
    assert.ok(roofPour, 'matching roof-landing pour must exist');
    assert.equal(roofPour.lands, 'roof');

    // Drawn pipe outlet in twin.root must agree with pour top within 0.05 m (both at garage roof ~7.4 ft, not ground!).
    const { tris } = gutterTriangles(twin.root);
    const nearOutlet = tris.flat().filter(pt =>
      Math.hypot(pt[0] - roofPour.top[0], pt[2] - roofPour.top[2]) < 0.15
    );
    assert.ok(nearOutlet.length >= 4, 'drawn pipe vertices exist at garage-roof outlet');
    const drawnMinY = Math.min(...nearOutlet.map(pt => pt[1]));
    const drawnMaxNearOutletY = Math.min(...nearOutlet.map(pt => Math.abs(pt[1] - roofPour.top[1])));
    assert.ok(drawnMaxNearOutletY < 0.05, `drawn pipe outlet must match pour top within 0.05 m (gap=${drawnMaxNearOutletY.toFixed(4)} m)`);
    assert.ok(drawnMinY >= 7 * FT - 0.05, `drawn pipe must stop at garage roof (~${(7*FT).toFixed(2)} m), not plunge to ground (minY=${drawnMinY.toFixed(3)} m)`);
  } finally { disposeTwin(twin); }
});

await test('test_site_path_edit_invalidates_building_key_and_moves_kickout', async () => {
  // Reproduces review I-2: adding/editing a walkway under a kick-out must change buildingKey and rebuild geometry.
  _gutterPlacementStats.clearCache();
  const p1 = house(30, 'gable', rect(0, 0, 30, 20), 1);
  const key1 = buildingKey(p1, p1.buildings[0], input.kit, 'high');
  const twin1 = buildTwin(p1, input.kit, 'high');
  await twin1.ready;
  try {
    const s1 = twin1.gutters.spouts[0];
    assert.ok(s1 && s1.mount === 'wall');
    const ox = s1.outlet.at[0] / FT, oy = -s1.outlet.at[2] / FT;

    // Place a narrow path directly across s1's landing spot so the kick-out must turn aside.
    const p2 = clone(p1);
    p2.site = {
      hardscape: [{
        id: 'walk1', kind: 'path', width: 2.5,
        points: [[ox, oy - 6], [ox, oy + 2]],
      }],
    };
    const key2 = buildingKey(p2, p2.buildings[0], input.kit, 'high');
    assert.notEqual(key2, key1, 'site path edit under kick-out must change buildingKey');

    const twin2 = buildTwin(p2, input.kit, 'high', { previous: twin1 });
    await twin2.ready;
    try {
      assert.ok(twin2.buildingsRebuilt.includes('b'), 'building with moved kick-out must be rebuilt, not reused');
      const s2 = twin2.gutters.spouts.find(s => s.id === s1.id);
      assert.ok(s2, 'matching spout exists after rebuild');
      const shift = Math.hypot(s2.outlet.at[0] - s1.outlet.at[0], s2.outlet.at[2] - s1.outlet.at[2]);
      assert.ok(shift > 0.2, `kick-out must turn off the path (shift=${shift.toFixed(3)} m)`);

      // Drawn geometry and pour must both sit at the moved kick-out outlet.
      const res2 = E.eaveInstances(p2, twin2.roofSurfaces, input.kit, twin2.gutters);
      const pour2 = res2.pours.find(pr => pr.spout.id === s2.id);
      assert.ok(pour2);
      const { tris } = gutterTriangles(twin2.root);
      const minDist = Math.min(...tris.flat().map(pt =>
        Math.hypot(pt[0] - pour2.top[0], pt[1] - pour2.top[1], pt[2] - pour2.top[2])
      ));
      assert.ok(minDist < 0.06, `drawn kick-out must match turned pour position (dist=${minDist.toFixed(4)} m)`);
    } finally { disposeTwin(twin2); }
  } finally { disposeTwin(twin1); }
});

await test('test_single_placement_per_build_and_zero_per_frame', async () => {
  _gutterPlacementStats.clearCache();
  E._eaveGutterStats.reset();
  const p = house(30, 'gable', rect(0, 0, 30, 20), 1);
  const twin1 = buildTwin(p, input.kit, 'high');
  await twin1.ready;
  assert.equal(_gutterPlacementStats.calls, 1, 'exactly 1 placement call on initial buildTwin');

  const scene = new THREE.Scene();
  const sys = E.createEaveStreams(scene, { tier: 'high' });
  sys.setPlan(p, twin1.roofSurfaces, input.kit, twin1.gutters);
  for (let frame = 1; frame <= 10; frame++) sys.update({ flow: 1, wet: 1 }, frame);
  assert.equal(_gutterPlacementStats.calls, 1, '0 extra placement calls during setPlan + 10 frames');
  assert.equal(E._eaveGutterStats.fallbackCalls, 0, 'eaves.setPlan uses twin.gutters with 0 fallback calls');

  // Material-only edit hits memo cache -> 0 new placement calls.
  const pMat = clone(p);
  pMat.buildings[0].materials = { gutter: { id: 'black_metal' } };
  const twin2 = buildTwin(pMat, input.kit, 'high', { previous: twin1 });
  await twin2.ready;
  assert.equal(_gutterPlacementStats.calls, 1, 'material-only edit hits placement memo cache (0 new calls)');
  assert.ok(_gutterPlacementStats.hits >= 1, 'memo cache recorded a hit');

  // Bake rebuild reuses placement -> 0 third pass!
  const atlas = buildAtlas(twin2.root, pMat, { room: { density: 4, page: 2048, gutter: 2 } });
  assert.ok(atlas.room.charts.length > 0);
  assert.equal(_gutterPlacementStats.calls, 1, 'bake source rebuild makes 0 additional placement calls');

  sys.dispose();
  releaseBakeSource(twin2.root);
  disposeTwin(twin1);
  disposeTwin(twin2);
});

await test('test_downspout_sweeps_path_directly_without_inside_stub', async () => {
  // Verify our renderer side of I-4: sweeps directly from path[0] with zero geometry above path[0],
  // and when given a gutter-bottom path that drops below the soffit before elbowing, clears the soffit cleanly.
  const p = house(30, 'gable', rect(0, 0, 30, 20), 1.5);
  const eaveY = 9.25, gutterBotY = eaveY - G.GUTTER.profileIn / 12, soffitY = eaveY - G.GUTTER.fasciaFt;
  const x0 = 0.25, yFascia = -1.5, yTrough = yFascia - (G.GUTTER.fasciaProudFt + G.GUTTER.profileIn / 24), yWall = -0.08;
  const toW = (x, y, z) => [x * FT, z * FT, -y * FT];
  const runs = [{
    id: 'b:r:0', building: 'b', length: 33, corners: [],
    segments: [{
      roof: 'r', edge: 0, porch: null,
      a: toW(-1.5, yFascia, eaveY), b: toW(31.5, yFascia, eaveY), outward: [0, -1],
    }],
  }];
  const contractPath = [
    toW(x0, yTrough, gutterBotY),
    toW(x0, yTrough, Math.min(gutterBotY, soffitY) - G.GUTTER.soffitClearIn / 12),
    toW(x0, yWall, Math.min(gutterBotY, soffitY) - G.GUTTER.soffitClearIn / 12 - (yWall - yTrough)),
    toW(x0, yWall, 0.5),
    toW(x0, yWall - 0.5, 4 / 12),
  ];
  const spouts = [{
    id: 'b:r:0:0', run: 'b:r:0', edge: { roof: 'r', edge: 0, porch: null, fraction: 0.05 },
    top: contractPath[0], mount: 'wall', path: contractPath,
    outlet: { at: contractPath.at(-1), dir: [0, 0, 1], lands: 'grass' }, share: 1, source: 'auto', flags: [],
  }];
  const twin = buildTwin(p, input.kit, 'high', { gutters: { runs, spouts } });
  await twin.ready;
  try {
    const { tris } = gutterTriangles(twin.root);
    const inOverhangAboveSoffit = tris.filter(t => t.some(pt => {
      const planY = -pt[2] / FT, planZ = pt[1] / FT;
      return planY > yFascia + 0.01 && planY < -0.01 && planZ > soffitY + 0.005;
    }));
    assert.equal(inOverhangAboveSoffit.length, 0, 'no swept pipe geometry above soffit between fascia and wall');
    const pipeTopNear = tris.flat().filter(pt => {
      const planX = pt[0] / FT, planY = -pt[2] / FT, planZ = pt[1] / FT;
      return Math.abs(planX - x0) < 0.2 && Math.abs(planY - yTrough) < 0.2 && Math.abs(planZ - gutterBotY) < 0.02;
    });
    assert.ok(pipeTopNear.length >= 4, 'downspout top meets gutter bottom cleanly');
  } finally { disposeTwin(twin); }
});

await test('test_downspout_meets_gutter_bottom_and_clears_soffit', async () => {
  // Contract test for I-4 (passes now that Codex's gutters.js path update has merged).
  const p = house(30, 'gable', rect(0, 0, 30, 20), 1.5);
  _gutterPlacementStats.clearCache();
  const twin = buildTwin(p, input.kit, 'high');
  await twin.ready;
  try {
    const s = twin.gutters.spouts.find(v => v.mount === 'wall' && v.edge.edge === 0);
    assert.ok(s, 'wall downspout on y0 eave exists');
    const run = twin.gutters.runs.find(r => r.id === s.run);
    const eaveY = run.segments[0].a[1] / FT; // 10 - 1.5 * 6/12 = 9.25 ft at overhang lip
    const gutterBotY = eaveY - G.GUTTER.profileIn / 12; // 8.8333 ft
    const soffitY = eaveY - G.GUTTER.fasciaFt;          // 8.90 ft
    const fasciaY = -1.5;
    const topZ = s.path[0][1] / FT;
    const topPlanY = -s.path[0][2] / FT;
    assert.ok(
      Math.abs(topZ - gutterBotY) <= 0.01,
      `downspout path[0] height ${topZ.toFixed(4)} ft should meet gutter bottom ${gutterBotY.toFixed(4)} ft`
    );
    assert.ok(
      topPlanY <= fasciaY - G.GUTTER.fasciaProudFt + 1e-3 && topPlanY >= fasciaY - G.GUTTER.fasciaProudFt - G.GUTTER.profileIn / 12 - 1e-3,
      `downspout path[0] planY=${topPlanY.toFixed(4)} ft must lie inside gutter trough`
    );
    assert.ok(
      s.path[1][1] / FT <= Math.min(gutterBotY, soffitY) - G.GUTTER.soffitClearIn / 12 + 1e-3,
      `downspout path[1] must drop at least ${G.GUTTER.soffitClearIn} in below gutter/soffit`
    );
    for (let i = 0; i + 1 < s.path.length; i++) {
      const a = s.path[i], bPt = s.path[i + 1];
      for (const frac of [0.1, 0.5, 0.9]) {
        const py = -(a[2] + (bPt[2] - a[2]) * frac) / FT;
        const pz = (a[1] + (bPt[1] - a[1]) * frac) / FT;
        if (py > fasciaY + 0.01 && py < -0.01) {
          assert.ok(pz <= soffitY + 1e-3, `pipe segment ${i} at planY=${py.toFixed(3)} lies above soffit (${pz.toFixed(3)} > ${soffitY.toFixed(3)} ft)`);
        }
      }
    }
    // Also verify the swept rendered mesh itself has no vertices above the soffit between fascia and wall.
    const { tris } = gutterTriangles(twin.root);
    const overhangViolations = tris.filter(t => t.some(pt => {
      const py = -pt[2] / FT, pz = pt[1] / FT;
      return py > fasciaY + 0.02 && py < -0.02 && pz > soffitY + 0.005;
    }));
    assert.equal(overhangViolations.length, 0, 'rendered downspout geometry must clear soffit between fascia and wall');
  } finally { disposeTwin(twin); }
});

await test('test_auto_foundation_offset_and_room_footprint_invalidate_memo', async () => {
  // Ruling 1 (I-1): raising foundation.offset_ft from 0 to 2 on an auto-foundation building must move runs & geometry by +2 ft.
  _gutterPlacementStats.clearCache();
  const p1 = house(30, 'hip', rect(0, 0, 30, 20), 1);
  p1.site = { terraces: [{ id: 't1', polygon: rect(-10, -10, 40, 30), height: 1, blend: 2 }] };
  p1.buildings[0].foundation = { mode: 'auto', offset_ft: 0 };
  const twin1 = buildTwin(p1, input.kit, 'high');
  await twin1.ready;
  const callsAfter1 = _gutterPlacementStats.calls;
  const y1Run = twin1.gutters.runs[0].segments[0].a[1] / FT;
  const y1Drawn = Math.max(...gutterTriangles(twin1.root).tris.flat().map(pt => pt[1])) / FT;

  const p2 = clone(p1);
  p2.buildings[0].foundation.offset_ft = 2;
  const twin2 = buildTwin(p2, input.kit, 'high', { previous: twin1 });
  await twin2.ready;
  try {
    assert.equal(_gutterPlacementStats.calls, callsAfter1 + 1, 'foundation.offset_ft edit must miss placement memo');
    const y2Run = twin2.gutters.runs[0].segments[0].a[1] / FT;
    const y2Drawn = Math.max(...gutterTriangles(twin2.root).tris.flat().map(pt => pt[1])) / FT;
    near(y2Run - y1Run, 2.0, 1e-3);
    near(y2Drawn - y1Drawn, 2.0, 0.02);
  } finally { disposeTwin(twin1); disposeTwin(twin2); }

  // Non-porch room polygon edit on an auto-foundation building without level.outline must also invalidate memo.
  _gutterPlacementStats.clearCache();
  const r1 = house(20, 'gable', rect(0, 0, 20, 16), 1);
  delete r1.buildings[0].levels[0].outline;
  r1.buildings[0].rooms = [{ id: 'living', name: 'Living', level: 'L1', polygon: rect(0, 0, 20, 16) }];
  r1.buildings[0].foundation = { mode: 'auto', offset_ft: 0 };
  r1.site = { terraces: [{ id: 't2', polygon: rect(25, -5, 40, 20), height: 2, blend: 0 }] };
  const twA = buildTwin(r1, input.kit, 'high'); await twA.ready;
  const yA = twA.gutters.runs[0].segments[0].a[1] / FT;
  const r2 = clone(r1);
  r2.buildings[0].rooms[0].polygon = rect(0, 0, 30, 16); // overlaps the 2 ft terrace
  const twB = buildTwin(r2, input.kit, 'high', { previous: twA }); await twB.ready;
  try {
    const yB = twB.gutters.runs[0].segments[0].a[1] / FT;
    near(yB - yA, 2.0, 1e-3);
  } finally { disposeTwin(twA); disposeTwin(twB); }
});

await test('test_outlet_blocked_hole_and_spill_no_nan_or_zero_area', async () => {
  // Ruling 4: jammed gutter above lower roof -> outlet-blocked hole collar only (no pipe sweep), short spill, no NaN/zero-area tris.
  _gutterPlacementStats.clearCache();
  const p = house(20, 'gable', rect(0, 0, 20, 16), 1);
  const b = p.buildings[0];
  // Remove y1 gutter so only y0 is tested; place y0 eave at 10 - 0.5 = 9.5 ft right above a lower flat roof at 9.25 ft.
  b.roofs[0].edges[2].gutter = false;
  delete b.roof.sections[0].gutters.y1;
  b.roof.sections[0].plate = 10;
  // Remove walls reaching below y0 so it falls back to hang/stub right over the flat roof at 9.25 ft.
  b.levels[0].elevation = 10;
  b.levels[0].ceiling = 10;
  b.roof.sections[0].plate = 20;
  b.roof.sections[0].pitch = 6; // eave at 20 - 0.5 = 19.5 ft, gutterBottom = 19.083 ft
  // Add a lower flat roof spanning directly underneath y0 at plate 19.2 ft (above gutterBottom -> outlet-blocked!).
  b.roof.sections.push({
    id: 'low', roof: 'low', kind: 'flat', ridge: 'x', pitch: 0, plate: 19.2, overhang: 0, level: 'L1',
    rect: [-4, -8, 24, 0], plane_edges: { y0: 0, x1: 1, y1: 2, x0: 3 },
  });
  b.roofs.push({
    id: 'low', area: rect(-4, -8, 24, 0), overhang: 0,
    edges: [0, 1, 2, 3].map(() => ({ setting: 'gable', gutter: false })),
  });
  const twin = buildTwin(p, input.kit, 'high');
  await twin.ready;
  try {
    const blocked = twin.gutters.spouts.find(s => (s.flags || []).includes('outlet-blocked'));
    assert.ok(blocked, `expected an outlet-blocked spout, got: ${JSON.stringify(twin.gutters.spouts.map(s => s.flags))}`);
    assert.deepEqual(blocked.path[0], blocked.path[1], 'outlet-blocked path has two identical points');

    const { tris } = gutterTriangles(twin.root);
    assert.ok(tris.length > 0, 'gutter + outlet hole geometry emitted');
    for (const tri of tris) {
      for (const pt of tri) assert.ok(pt.every(Number.isFinite), `NaN/Inf vertex found: ${pt}`);
      const a = new THREE.Vector3(...tri[0]), bPt = new THREE.Vector3(...tri[1]), c = new THREE.Vector3(...tri[2]);
      const area = bPt.clone().sub(a).cross(c.clone().sub(a)).length() * 0.5;
      assert.ok(area > 1e-9, `zero-area triangle found (area=${area})`);
    }
    // Outlet hole collar sits flush on the gutter bottom (even when blocked.top is raised),
    // with all faces wound outward (FrontSide) and NO downward pipe sweep.
    const run = twin.gutters.runs.find(r => r.id === blocked.run);
    const gutterBotM = run.segments[0].a[1] - (G.GUTTER.profileIn / 12) * FT;
    assert.ok(blocked.top[1] > gutterBotM + 0.05 * FT, 'fixture exercises raised blocked.top above gutter bottom');
    const maxEdgeLen = tri => Math.max(
      Math.hypot(tri[1][0] - tri[0][0], tri[1][1] - tri[0][1], tri[1][2] - tri[0][2]),
      Math.hypot(tri[2][0] - tri[1][0], tri[2][1] - tri[1][1], tri[2][2] - tri[1][2]),
      Math.hypot(tri[0][0] - tri[2][0], tri[0][1] - tri[2][1], tri[0][2] - tri[2][2]),
    );
    const collarTris = tris.filter(tri =>
      maxEdgeLen(tri) < 0.15 && tri.every(pt =>
        Math.hypot(pt[0] - blocked.top[0], pt[2] - blocked.top[2]) < 0.18 && pt[1] <= gutterBotM + 0.05 * FT
      )
    );
    assert.equal(collarTris.length, 16, `expected 16 outlet collar triangles seated on gutter floor, got ${collarTris.length}`);
    const collarPts = collarTris.flat();
    const collarYs = collarPts.map(pt => pt[1]);
    const collarMinY = Math.min(...collarYs), collarMaxY = Math.max(...collarYs);
    const collarCenterX = (Math.min(...collarPts.map(p => p[0])) + Math.max(...collarPts.map(p => p[0]))) / 2;
    const collarCenterZ = (Math.min(...collarPts.map(p => p[2])) + Math.max(...collarPts.map(p => p[2]))) / 2;
    near(collarMinY / FT, gutterBotM / FT, 1e-4);
    near(collarMaxY / FT, gutterBotM / FT + 0.018, 1e-4);
    let sideFaces = 0, topFaces = 0;
    for (const tri of collarTris) {
      const a = new THREE.Vector3(...tri[0]), bPt = new THREE.Vector3(...tri[1]), c = new THREE.Vector3(...tri[2]);
      const n = bPt.clone().sub(a).cross(c.clone().sub(a)).normalize();
      const mid = a.clone().add(bPt).add(c).multiplyScalar(1 / 3);
      if (Math.abs(n.y) > 0.9) {
        topFaces++;
        assert.ok(n.y > 0.99, `collar top rim face must face upward (+Y), got ny=${n.y.toFixed(4)}`);
      } else {
        sideFaces++;
        const outDot = (mid.x - collarCenterX) * n.x + (mid.z - collarCenterZ) * n.z;
        assert.ok(outDot > 0.01, `collar outer wall must face outward, got dot=${outDot.toFixed(5)}`);
      }
    }
    assert.equal(sideFaces, 8, '8 outward-facing collar wall triangles');
    assert.equal(topFaces, 8, '8 upward-facing collar top rim triangles');

    const floorLimit = gutterBotM - 0.04 * FT;
    const belowHole = tris.flat().filter(pt =>
      Math.hypot(pt[0] - blocked.top[0], pt[2] - blocked.top[2]) < 0.15 && pt[1] < floorLimit
    );
    assert.equal(belowHole.length, 0, 'outlet-blocked must not emit a downward pipe sweep');

    // Pour is a short spill onto the receiving lower roof (finite, positive fall, stays above lower roof).
    const res = E.eaveInstances(p, twin.roofSurfaces, input.kit, twin.gutters);
    const spill = res.pours.find(pr => pr.spout.id === blocked.id);
    assert.ok(spill, 'outlet-blocked emits a short spill pour');
    assert.ok(spill.top.every(Number.isFinite) && Number.isFinite(spill.bottom), 'spill coordinates are finite');
    assert.ok(spill.top[1] > spill.bottom && spill.top[1] - spill.bottom <= 0.6 * FT,
      `spill fall should be short (${((spill.top[1] - spill.bottom) / FT).toFixed(3)} ft)`);
  } finally { disposeTwin(twin); }
});

await test('test_outlet_blocked_spill_clamps_when_receiving_roof_ends_just_past_outlet', async () => {
  // Fix round 3 (M-2): when the receiving roof ends within 0.30 ft outward of a blocked outlet,
  // the spill must still clamp to a short spill onto that roof and never plunge to ground below.
  _gutterPlacementStats.clearCache();
  const p = house(20, 'gable', rect(0, 0, 20, 16), 1);
  const b = p.buildings[0];
  b.roofs[0].edges[2].gutter = false;
  delete b.roof.sections[0].gutters.y1;
  b.levels[0].elevation = 10;
  b.levels[0].ceiling = 10;
  b.roof.sections[0].plate = 20;
  b.roof.sections[0].pitch = 6; // y0 eave at y = -1.0 ft, gutter trough centred at y = -1.23 ft, gutterBot = 19.083 ft
  // Receiving roof extends only 0.12 ft past the outlet centre (-1.35 ft), so 0.30 ft forward (-1.53 ft) misses the roof!
  b.roof.sections.push({
    id: 'low_narrow', roof: 'low_narrow', kind: 'flat', ridge: 'x', pitch: 0, plate: 19.2, overhang: 0, level: 'L1',
    rect: [-4, -1.35, 24, 0], plane_edges: { y0: 0, x1: 1, y1: 2, x0: 3 },
  });
  b.roofs.push({
    id: 'low_narrow', area: rect(-4, -1.35, 24, 0), overhang: 0,
    edges: [0, 1, 2, 3].map(() => ({ setting: 'gable', gutter: false })),
  });
  const twin = buildTwin(p, input.kit, 'high');
  await twin.ready;
  try {
    const run = twin.gutters.runs[0];
    assert.ok(run, 'gutter run exists on y0');
    // Verify with an explicit outlet-blocked spout right over the narrow receiving roof edge
    // (outlet at y = -1.23 ft is over [-1.35, 0], while +0.30 ft outward at y = -1.53 ft drops 19 ft to ground).
    const outletY = -1.23;
    const blockedSpout = {
      id: `${run.id}:blocked-edge`, run: run.id,
      edge: { roof: 'r', edge: 0, porch: null, fraction: 0.1 },
      top: [2 * FT, 19.2833 * FT, -outletY * FT],
      mount: 'hang',
      path: [[2 * FT, 19.2833 * FT, -outletY * FT], [2 * FT, 19.2833 * FT, -outletY * FT]],
      outlet: { at: [2 * FT, 19.2833 * FT, -outletY * FT], dir: [0, 0, 1], lands: 'roof' },
      share: 1, source: 'auto', flags: ['hang', 'stub', 'outlet-blocked'],
    };
    const res = E.eaveInstances(p, twin.roofSurfaces, input.kit, { runs: twin.gutters.runs, spouts: [blockedSpout] });
    const spill = res.pours.find(pr => pr.spout.id === blockedSpout.id);
    assert.ok(spill, 'short spill emitted for blocked outlet near roof edge');
    const fallFt = (spill.top[1] - spill.bottom) / FT;
    assert.ok(fallFt >= 0.08 - 1e-4 && fallFt <= 0.12,
      `spill must land on the narrow receiving roof (~0.083 ft), not plunge past its edge (got ${fallFt.toFixed(3)} ft)`);
    near(spill.bottom / FT, 19.20, 0.04);

    // Even if both the outlet and forward ray miss the narrow roof entirely, fall must still clamp at <= 0.55 ft.
    const pastEdgeSpout = {
      ...blockedSpout, id: `${run.id}:blocked-past`,
      top: [2 * FT, 19.2833 * FT, -(-1.45) * FT],
      path: [[2 * FT, 19.2833 * FT, -(-1.45) * FT], [2 * FT, 19.2833 * FT, -(-1.45) * FT]],
      outlet: { at: [2 * FT, 19.2833 * FT, -(-1.45) * FT], dir: [0, 0, 1], lands: 'roof' },
    };
    const resPast = E.eaveInstances(p, twin.roofSurfaces, input.kit, { runs: twin.gutters.runs, spouts: [pastEdgeSpout] });
    const spillPast = resPast.pours.find(pr => pr.spout.id === pastEdgeSpout.id);
    assert.ok(spillPast, 'short spill emitted even when past edge');
    const fallPastFt = (spillPast.top[1] - spillPast.bottom) / FT;
    assert.ok(fallPastFt >= 0.08 - 1e-4 && fallPastFt <= 0.55 + 1e-4,
      `blocked spill clamp must cap fall at 0.55 ft (got ${fallPastFt.toFixed(3)} ft)`);
  } finally { disposeTwin(twin); }
});

await test('test_merged_fascia_batch_not_tagged_gutter_at_mesh_level', async () => {
  // M-1: merged fascia + gutter batch must NOT be tagged gutter at mesh level; only gutter snapRanges carry surfaceKind='gutter'.
  const p = house(30, 'gable');
  const twinDef = buildTwin(p, input.kit, 'high');
  await twinDef.ready;
  try {
    let foundMerged = 0;
    twinDef.root.traverse(o => {
      if (!o.isMesh || o.layers.isEnabled(31)) return;
      const ranges = o.userData.snapRanges || [];
      const gutterRanges = ranges.filter(r => r.surfaceKind === 'gutter');
      if (!gutterRanges.length) return;
      foundMerged++;
      const nonGutterRanges = ranges.filter(r => r.surfaceKind !== 'gutter');
      assert.ok(nonGutterRanges.length > 0, 'default gutter merges with fascia/trim batch');
      assert.notEqual(o.userData.surfaceKind, 'gutter', 'merged fascia+gutter mesh must NOT be tagged gutter at mesh level');
    });
    assert.equal(foundMerged, 1, 'found 1 merged fascia+gutter batch');
  } finally { disposeTwin(twinDef); }

  // Custom gutter material lives in its own bucket -> mesh-level tag is allowed because EVERY entry is gutter.
  const pCust = clone(p);
  pCust.buildings[0].materials = { gutter: { id: 'black_metal' } };
  const twinCust = buildTwin(pCust, input.kit, 'high');
  await twinCust.ready;
  try {
    let foundGutterOnly = 0;
    twinCust.root.traverse(o => {
      if (!o.isMesh || o.layers.isEnabled(31)) return;
      const ranges = o.userData.snapRanges || [];
      if (!ranges.some(r => r.surfaceKind === 'gutter')) return;
      foundGutterOnly++;
      assert.ok(ranges.every(r => r.surfaceKind === 'gutter'), 'custom gutter batch contains only gutter ranges');
      assert.equal(o.userData.surfaceKind, 'gutter', 'gutter-only mesh carries mesh-level surfaceKind=gutter');
    });
    assert.equal(foundGutterOnly, 1);
  } finally { disposeTwin(twinCust); }
});

await test('test_gutter_honours_section_and_level_finish_overrides', async () => {
  // M-2: gutters honour per-section and per-level finish overrides just like fascia.
  const p = house(30, 'gable', rect(0, 0, 30, 20), 1);
  const b = p.buildings[0];
  // Add a second level and second roof section on L2.
  b.levels.push({ id: 'L2', elevation: 10, ceiling: 10, outline: rect(0, 0, 14, 20) });
  const l2Poly = rect(0, 0, 14, 20);
  b.walls.push(...l2Poly.map((a, i) => ({
    id: 'w2_' + i, from: a, to: l2Poly[(i + 1) % 4], exterior: true, height: 10, thickness: 0.5, level: 'L2',
  })));
  addRoof(p, 'r2', [0, 0, 14, 20], 'gable', { plate: 20, overhang: 1, level: 'L2' });

  // Case A: per-section override on r2 only.
  const pSec = clone(p);
  pSec.buildings[0].roof.sections[1].materials = { gutter: { id: 'black_metal' } };
  assert.notEqual(
    buildingKey(pSec, pSec.buildings[0], input.kit, 'high'),
    buildingKey(p, p.buildings[0], input.kit, 'high'),
    'per-section gutter material override invalidates buildingKey'
  );
  const twinSec = buildTwin(pSec, input.kit, 'high');
  await twinSec.ready;
  try {
    const { taggedMeshes } = gutterTriangles(twinSec.root);
    const mats = new Set(taggedMeshes.map(m => m.material.color.getHexString()));
    assert.ok(mats.has('1b1c1e'), 'section override applied black_metal to r2 gutters');
    assert.ok(taggedMeshes.some(m => m.material === twinSec.materials.get('trim')), 'r1 gutters still inherit default trim');
  } finally { disposeTwin(twinSec); }

  // Case B: per-level override on L2 only.
  const pLvl = clone(p);
  pLvl.buildings[0].levels[1].materials = { gutter: { id: 'black_metal' } };
  assert.notEqual(
    buildingKey(pLvl, pLvl.buildings[0], input.kit, 'high'),
    buildingKey(p, p.buildings[0], input.kit, 'high'),
    'per-level gutter material override invalidates buildingKey'
  );
  const twinLvl = buildTwin(pLvl, input.kit, 'high');
  await twinLvl.ready;
  try {
    const { taggedMeshes } = gutterTriangles(twinLvl.root);
    const mats = new Set(taggedMeshes.map(m => m.material.color.getHexString()));
    assert.ok(mats.has('1b1c1e'), 'level override applied black_metal to L2 gutters');
    assert.ok(taggedMeshes.some(m => m.material === twinLvl.materials.get('trim')), 'L1 gutters still inherit default trim');
  } finally { disposeTwin(twinLvl); }
});

await test('test_gutter_inner_and_outer_share_lightmap_chart', async () => {
  // M-3: inner and outer gutter faces share one lightmap chart (identical uv3 & lmRoom, halved charts).
  const p = house(30, 'gable', rect(0, 0, 30, 20), 1);
  const twin = buildTwin(p, input.kit, 'high');
  await twin.ready;
  try {
    const atlas = buildAtlas(twin.root, p, { room: { density: 4, page: 2048, gutter: 2 } });
    // Find the merged roof mesh with gutter snapRanges.
    let roofMesh = null;
    twin.root.traverse(o => {
      if (o.isMesh && !o.layers.isEnabled(31) && (o.userData.snapRanges || []).some(r => r.surfaceKind === 'gutter'))
        roofMesh = o;
    });
    assert.ok(roofMesh, 'roof mesh with gutter snapRanges exists');
    const g = roofMesh.geometry;
    const pos = g.attributes.position, uv3 = g.attributes.uv3, lmRoom = g.attributes.lmRoom, lmPage = g.attributes.lmLightPage;
    assert.ok(uv3 && lmRoom && lmPage, 'atlas wrote uv3, lmRoom and lmLightPage');

    const gutterRanges = roofMesh.userData.snapRanges.filter(r => r.surfaceKind === 'gutter');
    const isGutterFace = f => gutterRanges.some(r => f * 3 >= r.start && f * 3 < r.start + r.count);
    const vKey = i => [pos.getX(i), pos.getY(i), pos.getZ(i)].map(x => Math.round(x * 1e4)).join(',');

    // Group gutter triangles by sorted vertex keys to find exact back-to-back outer/inner pairs.
    const byTri = new Map();
    for (let f = 0; f < pos.count / 3; f++) {
      if (!isGutterFace(f)) continue;
      const tk = [vKey(3 * f), vKey(3 * f + 1), vKey(3 * f + 2)].sort().join('|');
      if (!byTri.has(tk)) byTri.set(tk, []);
      byTri.get(tk).push(f);
    }
    let pairedCount = 0;
    for (const group of byTri.values()) {
      if (group.length !== 2) continue;
      pairedCount++;
      const [f0, f1] = group;
      assert.ok(lmRoom.getX(3 * f0) >= 0 && lmRoom.getX(3 * f1) >= 0, 'both faces have valid lmRoom');
      assert.equal(lmRoom.getX(3 * f0), lmRoom.getX(3 * f1), 'inner & outer twins share lmRoom');
      assert.equal(lmPage.getX(3 * f0), lmPage.getX(3 * f1), 'inner & outer twins share lmLightPage');
      // For each shared vertex key, uv3 must match verbatim!
      const uvMap = f => new Map([0, 1, 2].map(k => [vKey(3 * f + k), [uv3.getX(3 * f + k), uv3.getY(3 * f + k)]]));
      const m0 = uvMap(f0), m1 = uvMap(f1);
      for (const [vk, [u0, v0]] of m0) {
        const [u1, v1] = m1.get(vk);
        assert.ok(Math.abs(u0 - u1) < 1e-6 && Math.abs(v0 - v1) < 1e-6, `twin uv3 mismatch: (${u0},${v0}) vs (${u1},${v1})`);
      }
    }
    assert.ok(pairedCount >= 20, `expected >= 20 back-to-back gutter triangle pairs, got ${pairedCount}`);

    // Confirm EVERY back-to-back gutter shell pair has one face in a chart and its twin in proxies (0 extra charts for inner faces).
    const hostFaces = new Set(atlas.room.charts.filter(c => c.mesh === roofMesh).flatMap(c => c.faces));
    const proxyFaces = new Set(atlas.room.charts.flatMap(c => (c.proxies || []).filter(pr => pr.mesh === roofMesh).flatMap(pr => pr.faces)));
    let sharedTwinCharts = 0;
    for (const group of byTri.values()) {
      if (group.length !== 2) continue;
      const [f0, f1] = group;
      // Neither pair may put both faces into chart.faces (which would allocate 2 charts for one thin wall).
      assert.ok(!(hostFaces.has(f0) && hostFaces.has(f1)), `back-to-back gutter faces ${f0},${f1} must not both own separate charts`);
      assert.ok(proxyFaces.has(f0) || proxyFaces.has(f1), `at least one face of back-to-back pair ${f0},${f1} must be a proxy`);
      sharedTwinCharts++;
    }
    assert.equal(sharedTwinCharts, pairedCount, 'every back-to-back gutter triangle pair shares one lightmap chart');
  } finally {
    releaseBakeSource(twin.root);
    disposeTwin(twin);
  }
});

await test('test_raised_porch_post_geometry_clears_rim_and_pour_uncapped', async () => {
  _gutterPlacementStats.clearCache();
  const p = house(30, 'gable', rect(0, 0, 30, 20), 1);
  const b = p.buildings[0];
  b.base = 7;
  b.roof.sections = [];
  b.roofs = [];
  const ps = addRoof(p, 'porchroof', [0, -8, 30, 0], 'shed', { low_side: 'y0', plate: 8, pitch: 3, overhang: 1 });
  ps.gutters = {};
  b.roofs[0].edges.forEach(e => e.gutter = false);
  // Flush rim column on a 7 ft raised porch above a mulch bed at world ~0.12 ft.
  b.porches = [{ id: 'p', gutter: true, polygon: rect(0, -8, 30, 0), floor: 0, columns: [{ at: [0.25, -7.75], size: 0.5 }, { at: [29.75, -7.75], size: 0.5 }] }];
  p.site.beds = [{ id: 'bed', polygon: rect(-5, -14, 35, -7.5), elevation: 0 }];
  const twin = buildTwin(p, input.kit, 'high');
  await twin.ready;
  try {
    assert.equal(twin.gutters.spouts.length, 1);
    const sp = twin.gutters.spouts[0];
    assert.equal(sp.mount, 'post');
    assert.equal(sp.outlet.lands, 'bed');
    const bedFt = 0.12;
    const { tris } = gutterTriangles(twin.root);
    const pts = tris.flat();
    // Every pipe vertex passing below deck level (y < 7 ft) must stay strictly outside the flush deck rim (planY = -z/FT < -8.015).
    const lowerPts = pts.filter(pt => pt[1] / FT < 7.0 - 0.05);
    assert.ok(lowerPts.length > 20, 'rendered pipe continues below the 7 ft deck rim');
    const maxPlanYBelowDeck = Math.max(...lowerPts.map(pt => -pt[2] / FT));
    assert.ok(maxPlanYBelowDeck <= -8.0 - 0.015, `pipe below deck must clear flush rim y=-8 (maxPlanY=${maxPlanYBelowDeck.toFixed(4)})`);
    // Rendered elbow mouth bottom lip sits 3-4 in above the bed (~0.12 ft).
    const wb = sp.path.at(-2);
    const elbowPts = pts.filter(pt => pt[1] / FT < bedFt + 1.2 && Math.hypot(pt[0] - wb[0], pt[2] - wb[2]) < 0.6);
    const outDists = elbowPts.map(pt => ((pt[0] - wb[0]) * sp.outlet.dir[0] + (pt[2] - wb[2]) * sp.outlet.dir[2]) / FT);
    const maxOut = Math.max(...outDists);
    const mouthPts = elbowPts.filter((_, i) => outDists[i] > maxOut - 0.08);
    const mouthBottomIn = (Math.min(...mouthPts.map(pt => pt[1])) / FT - bedFt) * 12;
    assert.ok(mouthBottomIn >= 2.8 && mouthBottomIn <= 4.1, `mouth bottom must be 3-4 in above bed (got ${mouthBottomIn.toFixed(2)} in)`);

    // Pour lands directly on the bed.
    const res = E.eaveInstances(p, twin.roofSurfaces, input.kit, twin.gutters);
    assert.equal(res.pours.length, 1);
    assert.equal(res.pours[0].lands, 'bed');
    near(res.pours[0].bottom / FT, bedFt, 0.03);

    // Mounted spout whose sampled ground is > 2 ft below its mouth is NOT capped at 1.5 ft by eave_streams.js.
    const highOutletSpout = {
      ...clone(sp),
      id: `${sp.run}:uncapped`,
      outlet: { ...sp.outlet, at: [sp.outlet.at[0], (bedFt + 3.0) * FT, sp.outlet.at[2]] },
    };
    const resTall = E.eaveInstances(p, twin.roofSurfaces, input.kit, { runs: twin.gutters.runs, spouts: [highOutletSpout] });
    const tallPour = resTall.pours.find(pr => pr.spout.id === highOutletSpout.id);
    assert.ok(tallPour, 'tall mounted pour emitted');
    assert.ok((tallPour.top[1] - tallPour.bottom) / FT > 2.5, `mounted pour fall must not clamp at 1.5 ft (got ${((tallPour.top[1] - tallPour.bottom) / FT).toFixed(3)} ft)`);
    near(tallPour.bottom / FT, bedFt, 0.03);
  } finally { disposeTwin(twin); }
});

finish();
"""

if __name__ == '__main__':
    os.environ.pop('HA_BASE_URL', None)
    sys.path.insert(0, str(ROOT))
    from services import twin_surface_kinds
    from services.twin_model_bridge import assemble, flatten
    from twin_awning_test_fixtures import migrated_awning_house
    fixture = json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8'))
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    plan = flatten(assemble(fixture)[0])
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'plan': plan, 'awningPlan': migrated_awning_house(), 'kit': kit}, timeout=180)
    print(output)
    # Also verify Python surface kind table has gutter in sync.
    row = next((r for r in twin_surface_kinds.KINDS if r['kind'] == 'gutter'), None)
    assert row is not None, 'gutter missing from services/twin_surface_kinds.py'
    assert row['scope'] == 'building' and row['fallback'] == {'role': 'trim'} and row['item'] is None, row
    sys.exit(1 if code is None else code)
