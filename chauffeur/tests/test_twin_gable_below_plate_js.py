"""Below-plate and low-plate gable clipping, partial upper-slab caps, and bake stamp."""
from test_twin_porch_beams_js import ROOT, PRELUDE, SETUP, run_node

DRIVER = PRELUDE + SETUP + r"""
const THREE = await import('three');
const { BAKE_GENERATOR_VERSION, keyInputs, sameKeyInputs } = await import(file('static/twin/bake/key_inputs.js'));
const FT = 0.3048;
const { buildWindowUnit } = await import(file('static/twin/window_unit.js'));

function lowerGlassElevation(building, openingId) {
  const opening = building.openings.find(o => o.id === openingId);
  const wall = building.walls.find(w => w.id === opening.wall);
  const level = building.levels.find(l => l.id === wall.level);
  const fw = 0.16;
  const unit = buildWindowUnit({ width: opening.width - fw, height: opening.head - opening.sill - fw,
    material: () => new THREE.MeshStandardMaterial() });
  const positions = unit.children.find(o => o.userData.part === 'pane').geometry.attributes.position;
  const lower = [];
  for (let i = 0; i < positions.count; i++) if (positions.getZ(i) < 0) lower.push(positions.getY(i));
  const y = level.elevation + opening.sill + fw / 2 + (Math.min(...lower) + Math.max(...lower)) / 2;
  unit.children.forEach(o => { o.geometry.dispose(); o.material.dispose(); });
  return y;
}

function centredWall(id, level, p0, p1, height, thickness = 0.5, exterior = true) {
  const dx = p1[0] - p0[0], dy = p1[1] - p0[1], len = Math.hypot(dx, dy);
  const nx = -dy / len * thickness / 2, ny = dx / len * thickness / 2;
  return {
    id, level, from: [...p0], to: [...p1], height, thickness, exterior, state: 'settled',
    footprint: [
      [p0[0] + nx, p0[1] + ny], [p1[0] + nx, p1[1] + ny],
      [p1[0] - nx, p1[1] - ny], [p0[0] - nx, p0[1] - ny],
    ],
  };
}

function twoStoreyPartialCapBuilding() {
  const l1 = rect(0, 0, 24, 26);
  const l2 = [[0, 7], [10, 7], [10, 6], [24, 6], [24, 20], [0, 20]];
  const l3 = [[12, 5], [20, 5], [20, 8], [12, 8]];
  return {
    id: 'demo-two-storey', name: 'Demo Two Storey', base: 0, position: [0, 0], rotation: 0, materials: {},
    levels: [
      { id: 'L1', name: 'Ground', elevation: 0, ceiling: 10, outline: l1 },
      { id: 'L2', name: 'Upper', elevation: 11, ceiling: 9, outline: l2 },
      { id: 'L3', name: 'Loft', elevation: 18, ceiling: 9, outline: l3 },
    ],
    walls: [
      centredWall('wall:b2-l1-s', 'L1', [0, 0], [24, 0], 10),
      centredWall('wall:b2-l1-e', 'L1', [24, 0], [24, 26], 10),
      centredWall('wall:b2-l1-n', 'L1', [24, 26], [0, 26], 10),
      centredWall('wall:b2-l1-w', 'L1', [0, 26], [0, 0], 10),
      centredWall('wall:b2-l2-jog', 'L2', [0, 7], [10, 7], 9),
      centredWall('wall:b2-l2-ret', 'L2', [10, 7], [10, 6], 9),
      centredWall('wall:b2-l2-front', 'L2', [10, 6], [24, 6], 9),
      centredWall('wall:b2-l2-e', 'L2', [24, 6], [24, 20], 9),
      centredWall('wall:b2-l2-back', 'L2', [24, 20], [0, 20], 9),
      centredWall('wall:b2-l2-w', 'L2', [0, 20], [0, 7], 9),
    ],
    rooms: [],
    openings: [
      { id: 'opening:b2-l2-jog', wall: 'wall:b2-l2-jog', kind: 'window', at: 5.0, width: 3.0, sill: 2.5, head: 7.5 },
      { id: 'opening:b2-l2-back', wall: 'wall:b2-l2-back', kind: 'window', at: 12.0, width: 3.0, sill: 2.5, head: 7.5 },
    ],
    roof: {
      sections: [
        { id: 'roof:b2-l2', level: 'L2', kind: 'gable', ridge: 'y', rect: [0, 6, 24, 20], plate: 20, pitch: 8, overhang: 1 },
        { id: 'roof:b2-l1-fl', level: 'L1', kind: 'gable', ridge: 'y', rect: [0, 0, 10, 7], plate: 10, pitch: 8, overhang: 1 },
        { id: 'roof:b2-l1-fr', level: 'L1', kind: 'gable', ridge: 'y', rect: [10, 0, 24, 6], plate: 10, pitch: 8, overhang: 1 },
        { id: 'roof:b2-l1-bk', level: 'L1', kind: 'gable', ridge: 'y', rect: [0, 20, 24, 26], plate: 10, pitch: 8, overhang: 1 },
      ],
      extensions: [],
    },
    porches: [], stairs: [], fixtures: [], items: [], anchors: [], lights: [],
  };
}

function lowPlateGableBuilding() {
  // Mirrors an L2 bonus-room gable whose plate sits at L2 floor elevation (<= elevation + 0.5),
  // so roofInStorey excludes it from L2 storeyRoofs and the flush 0.33 ft end wall stops at w.height.
  const l1 = rect(0, 0, 24, 30);
  const l2 = rect(0, 4, 24, 26);
  return {
    id: 'demo-low-plate', name: 'Demo Low Plate', base: 0, position: [0, 0], rotation: 0, materials: {},
    levels: [
      { id: 'L1', name: 'Ground', elevation: 0, ceiling: 10, outline: l1 },
      { id: 'L2', name: 'Upper', elevation: 11, ceiling: 9, outline: l2 },
    ],
    walls: [
      centredWall('wall:lp-l1-s', 'L1', [0, 0], [24, 0], 10),
      centredWall('wall:lp-l1-e', 'L1', [24, 0], [24, 30], 10),
      centredWall('wall:lp-l1-n', 'L1', [24, 30], [0, 30], 10),
      centredWall('wall:lp-l1-w', 'L1', [0, 30], [0, 0], 10),
      centredWall('wall:lp-l2-s', 'L2', [0, 4], [24, 4], 4.5, 0.33),
      centredWall('wall:lp-l2-e', 'L2', [24, 4], [24, 26], 9, 0.33),
      centredWall('wall:lp-l2-n', 'L2', [24, 26], [0, 26], 7, 0.33),
      centredWall('wall:lp-l2-w', 'L2', [0, 26], [0, 4], 9, 0.33),
    ],
    rooms: [],
    openings: [
      { id: 'opening:lp-win-1', wall: 'wall:lp-l2-e', kind: 'window', at: 7.0, width: 4.0, sill: 2.0, head: 7.5 },
      { id: 'opening:lp-win-2', wall: 'wall:lp-l2-e', kind: 'window', at: 15.0, width: 4.0, sill: 2.0, head: 7.5 },
    ],
    roof: {
      sections: [
        { id: 'roof:lp-l2-main', level: 'L2', kind: 'gable', ridge: 'x', rect: [0, 0, 24, 30], plate: 11.1, pitch: 10, overhang: 1 },
      ],
      extensions: [],
    },
    porches: [], stairs: [], fixtures: [], items: [], anchors: [], lights: [],
  };
}

async function buildHigh(b) {
  const plan = { schema: 'chauffeur.twin.plan/2', units: 'ft', site: {}, materials: {}, buildings: [b] };
  const out = buildTwin(plan, { materials: {} }, 'high', { viewing: false });
  await out.ready;
  out.root.updateMatrixWorld(true);
  const meshes = [];
  out.root.traverse(o => { if (o.isMesh && !o.layers.isEnabled(31)) meshes.push(o); });
  return { plan, out, meshes };
}

function castRay(meshes, fromFt, toFt) {
  const a = new THREE.Vector3(fromFt[0] * FT, fromFt[2] * FT, -fromFt[1] * FT);
  const b = new THREE.Vector3(toFt[0] * FT, toFt[2] * FT, -toFt[1] * FT);
  const dir = b.clone().sub(a);
  const dist = dir.length();
  dir.normalize();
  return new THREE.Raycaster(a, dir, 0, dist).intersectObjects(meshes, false).map(h => {
    const m = Array.isArray(h.object.material) ? h.object.material[0] : h.object.material;
    const chain = [];
    for (let p = h.object; p; p = p.parent) if (p.name) chain.push(p.name);
    let range = '';
    if (h.object.userData?.snapRanges && h.faceIndex != null) {
      const vi = h.faceIndex * 3;
      const r = h.object.userData.snapRanges.find(r => vi >= r.start && vi < r.start + r.count);
      if (r) range = `${r.kind}:${r.pieceId}`;
    }
    return {
      material: m?.name || '',
      distFt: +(h.distance / FT).toFixed(3),
      chain: chain.join(' < '),
      range,
    };
  });
}

await test('partial upper-slab cap keeps gableFull siding above the capped wall band', async () => {
  const building = twoStoreyPartialCapBuilding();
  const { meshes } = await buildHigh(building);
  const hits = castRay(meshes, [12.6, 3, 18.1], [12.6, 9, 18.1]);
  assert.ok(hits.length > 0, 'ray (12.6,3,18.1)->(12.6,9,18.1) must not pass through a hole');
  assert.equal(hits[0].material, 'siding', `expected siding first hit, got ${JSON.stringify(hits)}`);
  assert.ok(hits[0].chain.includes('gableFull'), `expected gableFull hit, got ${JSON.stringify(hits[0])}`);
  // Check the entire partial-cap band above the L3 slab (z >= 18.1) hits gableFull siding first,
  // and inside the slab band (z = 17.5) gableFull siding still backs y = 6 behind the slab rim.
  for (let x = 12.5; x <= 19.5; x += 0.5) {
    for (const z of [18.1, 18.6, 19.1, 19.6]) {
      const h = castRay(meshes, [x, 3, z], [x, 9, z]);
      assert.ok(h.length > 0 && h[0].material === 'siding' && h[0].chain.includes('gableFull'),
        `hole above partial slab cap at x=${x}, z=${z}: ${JSON.stringify(h)}`);
    }
    const slabBand = castRay(meshes, [x, 3, 17.5], [x, 9, 17.5]);
    assert.ok(slabBand.some(r => r.material === 'siding' && r.chain.includes('gableFull')),
      `missing gableFull backing behind slab band at x=${x}, z=17.5: ${JSON.stringify(slabBand)}`);
  }
  // Inset jogged window remains clear from both sides, and cantilevered gable above plate stays closed.
  const glassZ = lowerGlassElevation(building, 'opening:b2-l2-jog'); // Sample the lower sash glass centre, clear of its meeting rail.
  for (const [from, to, side] of [[[5.07, 4, glassZ], [5.07, 9, glassZ], 'outside'], [[5.07, 9, glassZ], [5.07, 4, glassZ], 'inside']]) {
    const h = castRay(meshes, from, to);
    assert.ok(h.length >= 1 && h.every(x => x.material === 'glass'),
      `jog window ${side} must hit glass only, got ${JSON.stringify(h)}`);
  }
  const abovePlate = castRay(meshes, [5, 3, 21.5], [5, 9, 21.5]);
  assert.ok(abovePlate.length > 0 && abovePlate[0].material === 'siding' && abovePlate[0].chain.includes('gableFull') && Math.abs(abovePlate[0].distFt - 3) < 0.05,
    `cantilevered gable above plate at y=6 must remain intact: ${JSON.stringify(abovePlate)}`);
});

await test('low-plate L2 flush gable wall clears windows while keeping upper attic siding', async () => {
  const building = lowPlateGableBuilding();
  const { meshes } = await buildHigh(building);
  for (const [label, y] of [['win-1', 11.07], ['win-2', 19.07]]) {
    const glassZ = lowerGlassElevation(building, `opening:lp-${label}`); // Sample the lower sash glass centre, clear of its meeting rail.
    for (const [from, to, side] of [[[27, y, glassZ], [21, y, glassZ], 'outside'], [[21, y, glassZ], [27, y, glassZ], 'inside']]) {
      const h = castRay(meshes, from, to);
      assert.ok(h.length >= 1 && h.every(x => x.material === 'glass'),
        `${label} ${side} must hit glass only, got ${JSON.stringify(h)}`);
    }
  }
  // Above the 9 ft wall (z=20), gableFull siding must still cover the attic triangle up to the ridge (z=23.6).
  for (const z of [20.5, 21.5, 22.5]) {
    const h = castRay(meshes, [27, 15, z], [21, 15, z]);
    assert.ok(h.length > 0 && h[0].material === 'siding' && h[0].chain.includes('gableFull'),
      `attic gable above low-plate wall at z=${z} must be covered: ${JSON.stringify(h)}`);
  }
});

await test('bake generator version advances and invalidates wall-roof-cap-1 manifests', () => {
  assert.equal(BAKE_GENERATOR_VERSION, 'windows-wall-cap-1');
  const plan = { schema: 'chauffeur.twin.plan/2', units: 'ft', site: {}, materials: {}, buildings: [lowPlateGableBuilding()] };
  const current = keyInputs({ plan });
  assert.equal(current.generator, 'windows-wall-cap-1');
  const oldManifest = { ...current, generator: 'wall-roof-cap-1' };
  assert.equal(sameKeyInputs(oldManifest, current), false, 'old wall-roof-cap-1 manifest must read stale');
  assert.equal(sameKeyInputs(current, keyInputs({ plan: structuredClone(plan) })), true, 'identical plan stays fresh');
});

finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=120)
    print(output)
    raise SystemExit(code)
