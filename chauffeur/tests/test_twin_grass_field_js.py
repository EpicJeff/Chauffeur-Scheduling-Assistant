"""Camera-centred lawn contract (static/twin/grass_field.js): look migration,
the hierarchical lattice, ring ownership without pops, and block culling."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))

from twin_editor_dom import run_node  # noqa: E402

DRIVER = r"""
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const input = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const F = await import(pathToFileURL(input.field).href);
const S = await import(pathToFileURL(input.species).href);
const results = [];
const test = (name, fn) => { try { fn(); results.push(['PASS', name]); } catch (e) { results.push(['FAIL', name, String(e && e.stack || e)]); } };

test('radii_auto_overrides_and_gap', () => {
  for (const tier of ['medium', 'high', 'max']) {
    assert.deepEqual(F.lawnRadii({}, tier), F.FIELD_TIERS[tier]);
    assert.deepEqual(F.lawnRadii({blades_near_ft:null, blades_far_ft:null}, tier), F.FIELD_TIERS[tier]);
    assert.deepEqual(F.lawnRadii({blades_near_ft:20, blades_far_ft:80}, tier), {near:20, far:80});
  }
  assert.equal(F.lawnRadii({blades_near_ft:20, blades_far_ft:80}, 'low'), null);
  assert.deepEqual(F.lawnRadii({blades_near_ft:200, blades_far_ft:10}, 'high'), {near:200, far:300});
  assert.deepEqual(F.lawnRadii({blades_near_ft:-1, blades_far_ft:9999}, 'medium'), {near:2, far:1000});
  for(const [near,far,wantNear,wantFar] of [[9.2,13.8,9.2,13.8],[9.3,10,9.3,14],[9.4,14.1,9.4,14.1],[12.345,20.678,12.3,20.7]])
    assert.deepEqual(F.lawnRadii({blades_near_ft:near,blades_far_ft:far},'high'),{near:wantNear,far:wantFar});
});

test('layout_overrides_cover_far_once_including_stretched_last_level', () => {
  for (const [near, far] of [[20,80], [2,1000], [200,300]]) {
    const layout = F.fieldLayout({box:{x0:0,y0:0,x1:200,y1:200},density:600,bladesPerClump:5,tier:'high',near,far});
    assert.equal(layout.near, near); assert.equal(layout.far, far);
    assert.equal(layout.levels[0].inner,0); assert.equal(layout.levels.at(-1).outer,far);
    for (let i=1;i<layout.levels.length;i++) assert.equal(layout.levels[i].inner, layout.levels[i-1].outer);
    for (let d=0;d<far;d+=.7) assert.equal(layout.levels.filter(l=>F.ringOwns(l,d)).length,1);
    if (far > near * 2 ** F.LEVEL_MAX) assert.equal(layout.levels.at(-1).level,F.LEVEL_MAX);
  }
});

test('migration_maps_old_density_and_scale', () => {
  assert.deepEqual(F.migrateLawnLook({density: .5, scale: 2, type: 'fine_fescue', cut: .2}),
    {blades_per_sqft: 300, width_mm: 2, type: 'fine_fescue', cut: .2});
  assert.deepEqual(F.migrateLawnLook({density: 1, scale: 1}), {blades_per_sqft: 600, width_mm: 3});
  // New units win; the old fields still go.
  assert.deepEqual(F.migrateLawnLook({density: .25, blades_per_sqft: 2000, scale: .5, width_mm: 1}), {blades_per_sqft: 2000, width_mm: 1});
  assert.deepEqual(F.migrateLawnLook({}), {});
  assert.equal(F.migrateLawnLook(null), null);
});

test('look_values_clamp_and_default_by_species', () => {
  assert.equal(F.lawnDensity({}), 600);
  assert.equal(F.lawnDensity({blades_per_sqft: 99999}), F.LAWN_DENSITY_MAX);
  assert.equal(F.lawnDensity({blades_per_sqft: 1}), F.LAWN_DENSITY_MIN);
  assert.equal(F.lawnWidthMm({type: 'st_augustine'}), 9);
  assert.equal(F.lawnWidthMm({type: 'nope'}), 3);
  assert.equal(F.lawnWidthMm({width_mm: 40}), F.WIDTH_MM_MAX);
  for (const id of Object.keys(S.GRASS_SPECIES)) assert.ok(F.SPECIES_WIDTH_MM[id] > 0, id);
  const blue = S.GRASS_SPECIES.kentucky_bluegrass;
  assert.ok(Math.abs(F.speciesNativeWidthMm(blue) - .092 * 304.8) < 1e-9);
  assert.ok(Math.abs(F.widthGain(blue, 3) * F.speciesNativeWidthMm(blue) - 3) < 1e-9);
});

test('log_slider_round_trips_and_favours_thin', () => {
  for (const v of [.5, 1, 3, 7, 12]) assert.ok(Math.abs(F.fromSlider(F.toSlider(v, .5, 12), .5, 12) - v) < 1e-9);
  assert.ok(F.fromSlider(.5, F.WIDTH_MM_MIN, F.WIDTH_MM_MAX) < 3);
  assert.ok(F.fromSlider(.5, F.LAWN_DENSITY_MIN, F.LAWN_DENSITY_MAX) < 600);
});

test('hash_is_uint32_exact', () => {
  // BigInt reference: what GLSL uint arithmetic computes.
  const M = (1n << 32n) - 1n;
  const mix = x => { x &= M; x ^= x >> 16n; x = (x * 0x7feb352dn) & M; x ^= x >> 15n; x = (x * 0x846ca68bn) & M; x ^= x >> 16n; return x; };
  const hash = (ix, iy, salt, ch) => Number(mix(((BigInt(ix) * 0x8da6b343n) & M) ^ mix(((BigInt(iy) * 0xd8163841n) & M) ^ mix((BigInt(salt) + BigInt(ch)) & M))) >> 8n) / 16777216;
  for (const [ix, iy, salt, ch] of [[0, 0, 0, 0], [1, 2, 3, 4], [70000, 123456, 4294967295, 1], [65535, 1, 99999, 2]]) {
    assert.equal(F.mix32(ix), Number(mix(BigInt(ix))));
    assert.equal(F.cellHash(ix, iy, salt, ch), hash(ix, iy, salt, ch), `${ix},${iy}`);
  }
});

test('seeds_are_hierarchical', () => {
  for (let ix = 0; ix < 300; ix++) for (let iy = 0; iy < 300; iy += 7) {
    const k = F.cellLevel(ix, iy), seed = F.cellSeed(ix, iy, 42);
    assert.ok(seed >= 0 && seed < 1);
    if (k < F.LEVEL_MAX) assert.ok(seed >= 4 ** -(k + 1) && seed < 4 ** -k, `${ix},${iy} k${k} ${seed}`);
    else assert.ok(seed < 4 ** -F.LEVEL_MAX);
  }
  assert.equal(F.cellLevel(0, 0), F.LEVEL_MAX);
  assert.equal(F.cellLevel(4, 12), 2);
});

test('density_falls_as_inverse_square', () => {
  const near = 10;
  for (const d of [5, 10, 20, 40, 80]) {
    let alive = 0, n = 0;
    for (let ix = 0; ix < 512; ix++) for (let iy = 0; iy < 512; iy++) { n++; if (F.cellSeed(ix, iy, 7) < F.keepAt(d, near)) alive++; }
    const want = F.keepAt(d, near);
    assert.ok(Math.abs(alive / n - want) < .02 * Math.max(want, .05), `${d}: ${alive / n} vs ${want}`);
  }
});

test('every_visible_clump_is_walked_by_its_ring_once', () => {
  const layout = F.fieldLayout({box: {x0: 0, y0: 0, x1: 200, y1: 200}, density: 600, bladesPerClump: 5, tier: 'high'});
  assert.deepEqual(layout.levels.map(l => [l.inner, l.outer]), [[0, 24], [24, 48], [48, 96], [96, 140]]);
  let checked = 0;
  for (let ix = 0; ix < 4096; ix += 3) for (let iy = 0; iy < 4096; iy += 5) {
    const [x, y] = F.cellRoot(layout, ix, iy, 9), d = Math.hypot(x - 100, y - 100, 5.5);
    if (F.clumpScale(F.cellSeed(ix, iy, 9), d, layout.near, layout.far) <= 0) continue;
    const owners = layout.levels.filter(l => F.ringOwns(l, d));
    assert.equal(owners.length, 1, `${ix},${iy} ${d}`);
    assert.ok(F.inLevel(ix, iy, owners[0].level), `${ix},${iy} at ${d} needs level ${owners[0].level}, has ${F.cellLevel(ix, iy)}`);
    checked++;
  }
  assert.ok(checked > 1000, checked);
});

test('blocks_cover_every_visible_clump', () => {
  const layout = F.fieldLayout({box: {x0: -50, y0: -50, x1: 150, y1: 150}, density: 300, bladesPerClump: 5, tier: 'medium'});
  for (const cam of [{x: 50, y: 50, lift: 5}, {x: -40, y: 140, lift: 0}, {x: 50, y: 50, lift: 40}]) {
    const covered = layout.levels.map((ring, L) => {
      const list = F.levelBlocks(layout, L, cam), set = new Set();
      for (let i = 0; i < list.length; i += 2) set.add(list[i] + ',' + list[i + 1]);
      return set;
    });
    for (let ix = 0; ix < layout.cells[0]; ix += 2) for (let iy = 0; iy < layout.cells[1]; iy += 3) {
      const [x, y] = F.cellRoot(layout, ix, iy, 1), d = Math.hypot(x - cam.x, y - cam.y, cam.lift);
      if (F.clumpScale(F.cellSeed(ix, iy, 1), d, layout.near, layout.far) <= 0) continue;
      const ring = layout.levels.find(l => F.ringOwns(l, d)), span = F.BLOCK_CELLS * ring.stride;
      const key = Math.floor(ix / span) * span + ',' + Math.floor(iy / span) * span;
      assert.ok(covered[ring.level].has(key), `cam ${JSON.stringify(cam)} cell ${ix},${iy} d ${d}`);
    }
    // A high camera walks no fine blocks under it.
    if (cam.lift >= layout.levels[0].outer) assert.equal(covered[0].size, 0);
  }
  // The caller's frustum test removes blocks.
  assert.equal(F.levelBlocks(layout, 0, {x: 50, y: 50, lift: 0}, () => false).length, 0);
});

test('blocks_cover_true_root_distances_across_ground_heights', () => {
  const layout = F.fieldLayout({box: {x0: -80, y0: -80, x1: 80, y1: 80},
    density: 300, bladesPerClump: 5, tier: 'high', near: 16, far: 360});
  const lo = 0, hi = 6, salt = 9;
  for (const camY of [60, 120, 250, -60, 3]) {
    const cam = {x: 13, y: -7, lift: Math.max(0, camY - hi, lo - camY),
      liftMax: Math.max(Math.abs(camY - lo), Math.abs(camY - hi))};
    const covered = layout.levels.map((ring, L) => {
      const list = F.levelBlocks(layout, L, cam), set = new Set();
      for (let i = 0; i < list.length; i += 2) set.add(list[i] + ',' + list[i + 1]);
      return set;
    });
    let checked = 0;
    for (let ix = 0; ix < layout.cells[0]; ix++) for (let iy = 0; iy < layout.cells[1]; iy++) {
      const [x, y] = F.cellRoot(layout, ix, iy, salt);
      const rootY = lo + ((ix * 17 + iy * 31) % 101) / 100 * (hi - lo);
      const d = Math.hypot(x - cam.x, y - cam.y, camY - rootY);
      if (F.clumpScale(F.cellSeed(ix, iy, salt), d, layout.near, layout.far) <= 0) continue;
      const ring = layout.levels.find(r => F.ringOwns(r, d) && F.inLevel(ix, iy, r.level));
      assert.ok(ring, `owner for ${ix},${iy} at ${d}`);
      const span = F.BLOCK_CELLS * ring.stride;
      const key = Math.floor(ix / span) * span + ',' + Math.floor(iy / span) * span;
      assert.ok(covered[ring.level].has(key), `height ${camY} root ${rootY} cell ${ix},${iy} d ${d} level ${ring.level}`);
      checked++;
    }
    assert.ok(checked > 100, `height ${camY}: ${checked} live cells checked`);
  }
});

test('levelBlocks_typed_out_matches_array_form_across_cameras_and_levels', () => {
  const layout = F.fieldLayout({box: {x0: -50, y0: -50, x1: 150, y1: 150}, density: 600, bladesPerClump: 5, tier: 'high'});
  const cameras = [
    {x: 50, y: 50, lift: 5},
    {x: 50, y: 50, lift: 10, liftMax: 40},
    {x: -40, y: 140, lift: 0},
    {x: 50, y: 50, lift: 40},
    {x: 10, y: 20, lift: 90},
    {x: 50, y: 50, lift: 200},
  ];
  const halfView = (x0, y0, x1, y1) => x1 >= 30 && y1 >= 10;
  const i32 = new Int32Array(10000);
  const f32 = new Float32Array(10000);
  for (const cam of cameras) {
    for (let L = 0; L < layout.levels.length; L++) {
      for (const inView of [undefined, halfView, () => false]) {
        const expected = F.levelBlocks(layout, L, cam, inView);
        const nI32 = F.levelBlocks(layout, L, cam, inView, i32);
        const nF32 = F.levelBlocks(layout, L, cam, inView, f32);
        assert.equal(nI32, expected.length / 2, `Int32Array count mismatch cam=${JSON.stringify(cam)} L=${L}`);
        assert.equal(nF32, expected.length / 2, `Float32Array count mismatch cam=${JSON.stringify(cam)} L=${L}`);
        assert.deepEqual(Array.from(i32.subarray(0, nI32 * 2)), expected);
        assert.deepEqual(Array.from(f32.subarray(0, nF32 * 2)), expected);
      }
    }
  }
});

test('shader_source_carries_the_contract', () => {
  for (const name of ['grassMix', 'grassCellHash', 'grassCellLevel', 'grassCellSeed', 'grassCell(', 'grassCellRoot', 'grassClumpScale', 'grassRingOwns'])
    assert.ok(F.GRASS_FIELD_GLSL.includes(name), name);
  assert.ok(F.GRASS_FIELD_GLSL.includes(String(F.BLOCK_CELLS * F.BLOCK_CELLS)));
});

console.log(JSON.stringify(results));
"""


def main():
    code, output = run_node(DRIVER, {'field': str(ROOT / 'static/twin/grass_field.js'),
                                     'species': str(ROOT / 'static/twin/yard_grass_species.js')})
    if code is None:
        print(output)
        return 0
    if code != 0:
        print(output)
        return 1
    import json
    results = json.loads(output.strip().splitlines()[-1])
    for row in results:
        print(*row)
    return 1 if any(row[0] == 'FAIL' for row in results) else 0


if __name__ == '__main__':
    sys.exit(main())
