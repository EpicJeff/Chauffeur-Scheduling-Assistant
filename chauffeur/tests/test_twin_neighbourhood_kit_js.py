"""The style-kit contract (static/twin/neighbourhood/kit.js) under Node.

Run from chauffeur/: python tests/test_twin_neighbourhood_kit_js.py
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]


def cape():
    # An invented Cape Cod kit: 1.5 storeys, side gable, dormers, a garage wing.
    roof = {'form': [['gable', 1]], 'ridge': [['along', 1]], 'pitch': [10, 12], 'eave_ft': [0.5, 1]}
    return {
        'version': 1, 'id': 'cape_cod', 'name': 'Cape Cod', 'source': {'kind': 'library'},
        'main': {'storeys': [[1.5, 3], [1, 1]], 'roof': roof},
        'parts': [
            {'role': 'garage', 'chance': 0.5, 'side': [['left', 1], ['right', 1]], 'width': [0.35, 0.45],
             'depth': [0.6, 0.8], 'storeys': [[1, 1]], 'roof': {**roof, 'ridge': [['across', 1]], 'pitch': [6, 8]}},
            {'role': 'porch', 'chance': 0.4, 'side': [['front', 1]], 'width': [0.3, 0.5], 'depth': [0.15, 0.2],
             'storeys': [[1, 1]]},
            {'role': 'ell', 'chance': 0.3, 'side': [['back-left', 1], ['back-right', 1]], 'width': [0.3, 0.4],
             'depth': [0.4, 0.5], 'storeys': [[1, 1]], 'roof': roof},
        ],
        'cladding': {'lower': [['lap_siding', 3], ['shingle_siding', 1]], 'upper': None, 'split': [['none', 1]],
                     'front_only': 0},
        'roof_material': [['asphalt_shingle', 1]],
        'openings': {
            'window': {'width_ft': [2.5, 3], 'height_ft': [4, 4.5], 'spacing_ft': [6, 8],
                       'grid': [['six_over_six', 2], ['none', 1]], 'shutters': 0.6,
                       'shutter_style': [['louvred', 1], ['panel', 1]], 'paired': 0.1},
            'door': {'place': [['centre', 1]], 'style': [['panel', 1]]},
            'garage': {'chance': 0.3, 'doors': [[1, 2], [2, 1]], 'width_ft': [8, 9], 'style': [['carriage', 1], ['panel', 1]]},
        },
        'features': {
            'chimney': {'chance': 0.7, 'place': [['ridge', 1], ['end_wall', 1]], 'material': [['brick', 1]]},
            'porch': {'chance': 0.3, 'kind': [['portico', 1], ['stoop', 2]], 'depth_ft': [4, 6]},
            'dormers': {'chance': 0.5, 'count': [2, 3], 'form': [['gable', 1]]},
        },
        'palette': {'walls': ['#e8e4da', '#c9d3d8', '#d9c9a8'], 'trim': ['#f6f4ef'], 'door': ['#5a1f1b', '#1f2f45'],
                    'roof': ['#3b3a38', '#4a4038'], 'jitter': 0.06},
    }


DRIVER = r"""
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
const input = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const k = await import(pathToFileURL(input.root + '/static/twin/neighbourhood/kit.js').href);
let failed = 0;
const test = (name, fn) => { try { fn(); console.log('ok', name); } catch (e) { failed++; console.log('FAIL', name, e.message); } };
const kit = input.kit, fp = {width_ft: 44, depth_ft: 30};

test('all 24 library files validate and carry provenance', () => {
  const directory = pathToFileURL(input.root + '/static/twin/neighbourhood/kits/');
  const index = JSON.parse(readFileSync(new URL('index.json', directory), 'utf8'));
  assert.equal(index.kits.length, 24); assert.equal(new Set(index.kits).size, 24);
  assert.deepEqual(index.kits.slice(0, 4), ['ranch', 'dutch_colonial', 'craftsman', 'suburban_garage']);
  for (const id of index.kits) {
    const library = JSON.parse(readFileSync(new URL(id + '.json', directory), 'utf8'));
    assert.equal(library.id, id); assert.deepEqual(k.kitProblems(library), [], id);
    assert.equal(library.source.kind, 'library');
    assert.ok(library.source.era?.trim(), id + ' era'); assert.ok(library.source.notes?.trim(), id + ' notes');
  }
});

test('the sample kit validates', () => assert.deepEqual(k.kitProblems(kit), []));
test('rectangle carving drops oversized strips and caps front/back depth', () => {
  const main={role:'main',rect:[-22,-16,22,16]},part=(side,rect)=>({role:'wing',side,rect});
  const original=[main,part('left',[-22,-16,2,16])];
  assert.equal(k.carvedParts(original).length,1,'more than half the width is dropped');
  assert.deepEqual(original[0].rect,[-22,-16,22,16],'input remains the map box');
  const blocks=k.carvedParts([main,part('front',[-6,-16,6,8]),part('back',[-6,-8,6,16])]);
  assert.equal(blocks.length,2,'opposing strips that leave less than half depth are dropped');
  assert.deepEqual(blocks[0].rect,[-22,-4.800000000000001,22,16]);
  assert.equal(blocks[1].rect[3]-blocks[1].rect[1],32*.35);
});
test('resolved specs reject overlapping solid parts', () => {
  const s=k.houseFromKit(kit,fp,'overlap');s.parts=[s.parts[0]];s.garage=null;
  const part={...structuredClone(s.parts[0]),role:'wing',side:'front-left',rect:[-22,-15,-8,-6]};
  s.parts.push(part,{...part,side:'front',rect:[-18,-15,-4,-6]});
  assert.deepEqual(k.houseSpecProblems(s),['parts overlap']);
});
test('kit problems are named per part', () => {
  const cases = {
    'version': x => { x.version = 3; },
    'id': x => { x.id = 'Cape Cod'; },
    'source': x => { x.source = {kind: 'web'}; },
    'main.storeys': x => { x.main.storeys = [[4, 1]]; },
    'main.roof.form': x => { x.main.roof.form = [['mansard', 1]]; },
    'main.roof.pitch': x => { x.main.roof.pitch = [12, 10]; },
    'parts.0.side': x => { x.parts[0].side = [['left', 0]]; },
    'parts.1.size': x => { x.parts[1].width = [0, 0.5]; },
    'parts.2.role': x => { x.parts[2].role = 'tower'; },
    'cladding': x => { x.cladding.lower = [['vinyl', 1]]; },
    'roof_material': x => { x.roof_material = [['thatch', 1]]; },
    'openings.window': x => { x.openings.window.shutters = 2; },
    'openings.door': x => { x.openings.door.style = []; },
    'openings.garage': x => { x.openings.garage.doors = [[4, 1]]; },
    'features.chimney': x => { x.features.chimney.place = [['roof', 1]]; },
    'features.porch': x => { x.features.porch.depth_ft = [1, 2]; },
    'features.dormers': x => { x.features.dormers.form = [['eyebrow', 1]]; },
    'palette': x => { x.palette.walls = ['beige']; },
  };
  for (const [part, spoil] of Object.entries(cases)) {
    const x = structuredClone(kit); spoil(x); assert.deepEqual(k.kitProblems(x), [part], part);
  }
  assert.deepEqual(k.kitProblems(null), ['not an object']);
});
test('v2 kits: the upgraded sample validates and keeps shared fields', () => {
  const v2 = k.upgradeKit(kit);
  assert.equal(v2.version, k.KIT_VERSION); assert.equal(v2.version, 2);
  assert.deepEqual(k.kitProblems(v2), []);
  assert.equal(kit.version, 1, 'upgrade copies'); assert.equal(k.upgradeKit(v2), v2, 'v2 passes through');
  assert.ok(!('main' in v2) && !('parts' in v2));
  const [c] = v2.compositions;
  // Garage offered left or right -> one row beside the main, mirrored half the time.
  assert.deepEqual(c.front.map(v => v.role), ['main', 'garage']); assert.equal(c.mirror, 0.5);
  assert.deepEqual(c.front[1].setback_ft, [0, 0], 'a deep side garage stays on the main face');
  assert.equal(c.front[1].side_entry, 0);
  // The ell (back-left or back-right) sits behind the main; the porch part folds into features.
  assert.deepEqual(c.back.map(v => [v.role, v.behind]), [['ell', 0]]);
  assert.deepEqual(c.back[0].align, [['left', 1], ['right', 1]]);
  assert.equal(v2.features.porch.chance, 0.4);
  assert.deepEqual(v2.palette, kit.palette); assert.deepEqual(v2.openings, kit.openings);
});
test('v2 upgrade: front parts stand forward, shallow side parts set back, left-only stays left', () => {
  const x = structuredClone(kit);
  x.parts = [{...kit.parts[0], side: [['front-left', 1]], depth: [0.3, 0.4]},
    {...kit.parts[2], role: 'wing', side: [['right', 1]], depth: [0.4, 0.5]}];
  const c = k.upgradeKit(x).compositions[0];
  assert.deepEqual(c.front.map(v => v.role), ['garage', 'main', 'wing']); assert.equal(c.mirror, 0);
  assert.deepEqual(c.front[0].setback_ft, [-6, -2]); assert.deepEqual(c.front[2].setback_ft, [2, 6]);
  assert.deepEqual(c.back, []);
});
test('v2 every library kit upgrades to a valid composition', () => {
  const directory = pathToFileURL(input.root + '/static/twin/neighbourhood/kits/');
  for (const id of JSON.parse(readFileSync(new URL('index.json', directory), 'utf8')).kits) {
    const v2 = k.upgradeKit(JSON.parse(readFileSync(new URL(id + '.json', directory), 'utf8')));
    assert.deepEqual(k.kitProblems(v2), [], id);
  }
});
test('v2 composition problems are named per volume', () => {
  const base = k.upgradeKit(kit);
  const cases = {
    'compositions': x => { x.compositions = []; },
    'compositions.0.weight': x => { x.compositions[0].weight = 0; },
    'compositions.0.mirror': x => { x.compositions[0].mirror = 2; },
    'compositions.0.volumes': x => { x.compositions[0].back.push(...Array(2).fill(x.compositions[0].back[0])); },
    'compositions.0.front.1.role': x => { x.compositions[0].front[1].role = 'tower'; },
    'compositions.0.front.1.width': x => { x.compositions[0].front[1].width = [0, 0.4]; },
    'compositions.0.front.1.setback_ft': x => { x.compositions[0].front[1].setback_ft = [-20, 0]; },
    'compositions.0.front.1.depth': x => { x.compositions[0].front[1].depth = [0.5, 1.5]; },
    'compositions.0.front.1.floor_ft': x => { x.compositions[0].front[1].floor_ft = [0, 8]; },
    'compositions.0.front.1.side_entry': x => { x.compositions[0].front[1].side_entry = 1.5; },
    'compositions.0.front.0.side_entry': x => { x.compositions[0].front[0].side_entry = 0.5; },
    'compositions.0.back.0.align': x => { x.compositions[0].back[0].align = [['middle', 1]]; },
    'compositions.0.back.0.behind': x => { x.compositions[0].back[0].behind = 5; },
    'compositions.0.back.0.width': x => { x.compositions[0].back[0].width = [0.1, 0.5]; },
    'compositions.0.main': x => { x.compositions[0].front[0].setback_ft = [-2, 0]; },
    'compositions.0.front.1.roof.form': x => { x.compositions[0].front[1].roof.form = [['mansard', 1]]; },
  };
  for (const [part, spoil] of Object.entries(cases)) {
    const x = structuredClone(base); spoil(x); assert.deepEqual(k.kitProblems(x), [part], part);
  }
  const two = structuredClone(base); two.compositions[0].front[1].role = 'main'; delete two.compositions[0].front[1].side_entry;
  assert.deepEqual(k.kitProblems(two), ['compositions.0.main'], 'exactly one main');
  const nomain = structuredClone(base); nomain.compositions[0].front[0].chance = 0.5;
  assert.deepEqual(k.kitProblems(nomain), ['compositions.0.main'], 'the main always appears');
});
test('a porch part needs no roof; other parts do', () => {
  const x = structuredClone(kit); delete x.parts[1].roof; assert.deepEqual(k.kitProblems(x), []);
  delete x.parts[0].roof; assert.deepEqual(k.kitProblems(x), ['parts.0.roof']);
});
test('mixes name known kits once with positive weights', () => {
  assert.deepEqual(k.mixProblems([{kit: 'cape_cod', weight: 2}, {kit: 'ranch', weight: 1}], ['cape_cod', 'ranch']), []);
  assert.deepEqual(k.mixProblems([], ['ranch']), ['empty']);
  assert.deepEqual(k.mixProblems([{kit: 'ranch', weight: 0}, {kit: 'ranch', weight: 1}, {kit: 'tudor', weight: 1}], ['ranch']),
    ['weight 0', 'duplicate 1', 'kit 2']);
});
test('choose honours weights and never picks a zero weight', () => {
  const counts = {a: 0, b: 0, c: 0};
  for (let i = 0; i < 4000; i++) counts[k.choose([['a', 3], ['b', 1], ['c', 0]], 'w' + i)]++;
  assert.equal(counts.c, 0);
  assert.ok(counts.a / counts.b > 2.4 && counts.a / counts.b < 3.7, JSON.stringify(counts));
  const lots = {cape_cod: 0, ranch: 0};
  for (let i = 0; i < 2000; i++) lots[k.kitForLot([{kit: 'cape_cod', weight: 1}, {kit: 'ranch', weight: 1}], 'lot' + i)]++;
  assert.ok(lots.cape_cod > 850 && lots.ranch > 850, JSON.stringify(lots));
});
test('houseFromKit is deterministic per seed and valid', () => {
  const a = k.houseFromKit(kit, fp, 'lot-7'), b = k.houseFromKit(structuredClone(kit), {...fp}, 'lot-7');
  assert.deepEqual(a, b);
  assert.deepEqual(Object.keys(a).sort(), [...k.HOUSE_SPEC_FIELDS].sort());
  assert.deepEqual(k.houseSpecProblems(a), []);
  assert.equal(a.parts[0].role, 'main'); assert.deepEqual(a.parts[0].rect, [-22, -15, 22, 15]);
});
test('one kit yields many distinct houses, all valid and inside the footprint', () => {
  const seen = new Set(), roles = new Set(), extras = {garage: 0, chimney: 0, dormers: 0, shutters: 0};
  for (let i = 0; i < 200; i++) {
    const s = k.houseFromKit(kit, {width_ft: 36 + i % 20, depth_ft: 26 + i % 9}, 'lot-' + i);
    assert.deepEqual(k.houseSpecProblems(s), [], 'lot-' + i);
    assert.ok(s.parts.length <= 1 + k.MAX_PARTS);
    const sides = s.parts.slice(1).map(p => p.side); assert.equal(new Set(sides).size, sides.length, 'one part per side');
    for (const p of s.parts.slice(1)) {
      roles.add(p.role);
      assert.ok(p.storeys <= s.parts[0].storeys, 'a part never outgrows the main block');
      if (p.role === 'porch') assert.ok(p.side.startsWith('front') && p.roof === null);
    }
    if (s.garage) { extras.garage++; const w = s.garage.part === null ? s.width_ft : s.parts[s.garage.part].rect[2] - s.parts[s.garage.part].rect[0];
      assert.ok(w >= s.garage.doors * s.garage.width_ft + (s.garage.doors + 1) * 2, 'garage doors fit their wall'); }
    if (s.chimney) extras.chimney++;
    if (s.dormers) extras.dormers++;
    if (s.windows.shutters) extras.shutters++;
    if (s.porch) assert.ok(!s.parts.some(p => p.role === 'porch'), 'porch feature only without a porch part');
    seen.add(JSON.stringify([s.parts.map(p => [p.role, p.side, p.storeys, p.roof?.pitch]), s.cladding.lower, s.colours.wall,
      s.windows.grid, !!s.chimney, !!s.dormers]));
  }
  assert.ok(seen.size >= 150, 'distinct houses ' + seen.size);
  assert.deepEqual([...roles].sort(), ['ell', 'garage', 'porch']);
  for (const [name, n] of Object.entries(extras)) assert.ok(n > 20 && n < 190, name + ' ' + n);
});
test('chance 0 and 1 are exact', () => {
  const x = structuredClone(kit);
  x.features.chimney.chance = 0; x.openings.window.shutters = 1; x.parts[0].chance = 1; x.main.storeys = [[1, 1]];
  x.features.dormers.chance = 0;
  for (let i = 0; i < 50; i++) {
    const s = k.houseFromKit(x, fp, i);
    assert.equal(s.chimney, null); assert.ok(s.windows.shutters); assert.equal(s.dormers, null);
    assert.equal(s.parts[1].role, 'garage');
  }
});
test('a half storey always gets dormers', () => {
  const x = structuredClone(kit); x.main.storeys = [[1.5, 1]]; x.features.dormers.chance = 0;
  for (let i = 0; i < 20; i++) assert.ok(k.houseFromKit(x, fp, i).dormers);
});
test('a split cladding picks an upper; none repeats the lower', () => {
  const x = structuredClone(kit); x.cladding = {lower: [['brick', 1]], upper: [['lap_siding', 1]], split: [['sill', 1]], front_only: 1};
  assert.deepEqual(k.kitProblems(x), []);
  const s = k.houseFromKit(x, fp, 1); assert.deepEqual(s.cladding, {lower: 'brick', upper: 'lap_siding', split: 'sill', front_only: true});
  x.cladding.split = [['none', 1]]; assert.equal(k.houseFromKit(x, fp, 1).cladding.upper, 'brick');
});
test('a tiny footprint gets no house', () => {
  assert.equal(k.houseFromKit(kit, {width_ft: 10, depth_ft: 30}, 1), null);
});
test('colours jitter within the kit range', () => {
  const one = structuredClone(kit); one.palette.walls = ['#e8e4da'];
  const seen = new Set();
  for (let i = 0; i < 100; i++) {
    const c = k.houseFromKit(one, fp, i).colours.wall; seen.add(c);
    assert.match(c, /^#[0-9a-f]{6}$/);
    for (const [j, base] of [[1, 0xe8], [3, 0xe4], [5, 0xda]].map(([j, b]) => [j, b]))
      assert.ok(Math.abs(parseInt(c.slice(j, j + 2), 16) - base) <= Math.ceil(base * 0.06), c);
  }
  assert.ok(seen.size > 20, 'jitter varies one colour ' + seen.size);
  const x = structuredClone(kit); x.palette.walls = ['#e8e4da']; x.palette.jitter = 0;
  assert.equal(k.houseFromKit(x, fp, 3).colours.wall, '#e8e4da');
});
test('spec problems are named', () => {
  const s = k.houseFromKit(kit, fp, 'lot-7');
  const cases = {
    parts: x => { x.parts[0].rect = [-40, -15, 22, 15]; },
    cladding: x => { x.cladding.upper = 'vinyl'; },
    windows: x => { x.windows.shutters = 'fake'; },
    colours: x => { x.colours.door = 'red'; },
  };
  for (const [part, spoil] of Object.entries(cases)) {
    const x = structuredClone(s); spoil(x); assert.deepEqual(k.houseSpecProblems(x), [part], part);
  }
});
if (failed) { console.log(failed + ' failed'); process.exit(1); }
"""


def main():
    code, out = run_node(DRIVER, {'root': ROOT.as_posix(), 'kit': cape()})
    print(out)
    if code is None:
        return 0
    return code


if __name__ == '__main__':
    sys.exit(main())
