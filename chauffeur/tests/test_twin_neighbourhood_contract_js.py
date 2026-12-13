"""The placed-neighbourhood contract (static/twin/neighbourhood/contract.js) under Node.

Run from chauffeur/: python tests/test_twin_neighbourhood_contract_js.py
"""
import base64
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]


def heights(values):
    return base64.b64encode(struct.pack('<%dh' % len(values), *values)).decode()


def house():
    # A 40 x 30 ft one-storey ranch, local x along the outline's first edge.
    return {'id': 'h1', 'outline': [[100, 10], [140, 10], [140, 40], [100, 40]], 'estimated': False,
            'height_source': 'estimate', 'local': {'origin': [100, 10], 'angle_deg': 0.0},
            'storeys': 1, 'plate_ft': 9, 'height_ft': 9,
            'sections': [{'kind': 'gable', 'ridge': 'x', 'rect': [0, 0, 40, 30], 'pitch': 6, 'plate': 9,
                          'overhang': 1.5, 'ends': {'x1': 'hip'}}],
            'front': 0,
            'openings': [{'kind': 'door', 'edge': 0, 'at_ft': 20, 'width_ft': 3, 'height_ft': 6.8, 'sill_ft': 0, 'storey': 0},
                         {'kind': 'window', 'edge': 0, 'at_ft': 10, 'width_ft': 3, 'height_ft': 4.5, 'sill_ft': 2.5, 'storey': 0},
                         {'kind': 'garage', 'edge': 0, 'at_ft': 32, 'width_ft': 16, 'height_ft': 7, 'sill_ft': 0, 'storey': 0}],
            'stoop': {'edge': 0, 'at_ft': 20, 'width_ft': 6, 'depth_ft': 4, 'height_ft': 1},
            'finish': {'cladding': 'lap-siding', 'wall': '#c8c0b0', 'roof_material': 'asphalt-shingle',
                       'roof': '#3a3634', 'trim': '#f4f2ee'},
            'shrubs': [[110, 8, 1.5]], 'trees': [[120, -5, 22]]}


def ready():
    return {
        'status': 'ready', 'version': 2, 'stamp': 'abc', 'fetched_at': '2026-12-11T15:00:00Z', 'missing': [],
        'radius_ft': 1100,
        'frame': {'bearing_deg': 180.0, 'bearing_source': 'map', 'anchor': 'footprint', 'shift_ft': [0, 0]},
        # 3 x 2 grid from (-12, -12), step 12: row 0 = 0, 10, 20 ft; row 1 = 0, 10, no-data.
        'ground': {'origin': [-12, -12], 'step_ft': 12, 'cols': 3, 'rows': 2,
                   'heights_b64': heights([0, 100, 200, 0, 100, -32768])},
        'roads': [{'id': 'r1', 'cls': 'street', 'width_ft': 26, 'points': [[-200, -40], [200, -40]]}],
        'style': {'name': 'ranch', 'source': 'vision', 'stamp': 's1'},
        'houses': [house()],
        'cover': [{'kind': 'wood', 'rings': [[[0, 300], [200, 300], [200, 500], [0, 500]]]}],
    }


DRIVER = r"""
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
const input = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const c = await import(pathToFileURL(input.root + '/static/twin/neighbourhood/contract.js').href);
let failed = 0;
const test = (name, fn) => { try { fn(); console.log('ok', name); } catch (e) { failed++; console.log('FAIL', name, e.message); } };
test('a ready payload validates', () => assert.deepEqual(c.validateNeighbourhood(input.ready), []));
test('optional refresh status validates without changing the payload', () => {
  const original=structuredClone(input.ready);assert.deepEqual(c.refreshState(original),{running:false,error:null,at:null});
  assert.deepEqual(original,input.ready);
  for(const refresh of [{running:true,error:null,at:null},{running:false,error:'Offline',at:'2026-12-11T15:00:00Z'}]){
    const value={...original,refresh};assert.deepEqual(c.validateNeighbourhood(value),[]);assert.deepEqual(c.refreshState(value),refresh);
  }
  for(const refresh of [null,{}, {running:1,error:null,at:null},{running:false,error:4,at:null},{running:false,error:null,at:12}])
    assert.ok(c.validateNeighbourhood({...original,refresh}).includes('refresh'));
});
test('house problems are named per part', () => {
  const h = input.ready.houses[0];
  assert.deepEqual(c.houseProblems(h), []);
  const cases = {
    local: x => { x.local = {origin: [0, 0]}; },
    storeys: x => { x.storeys = 0; },
    sections: x => { x.sections[0].kind = 'mansard'; },
    front: x => { x.front = 4; },
    openings: x => { x.openings[0].kind = 'arch'; },
    stoop: x => { x.stoop = {edge: 0}; },
    finish: x => { x.finish.wall = 'beige'; },
    planting: x => { x.trees = [[0, 0, 0]]; },
  };
  for (const [part, spoil] of Object.entries(cases)) {
    const x = structuredClone(h); spoil(x); assert.deepEqual(c.houseProblems(x), [part], part);
  }
  const plain = structuredClone(h); plain.stoop = null; plain.sections = [{kind: 'flat', rect: [0, 0, 40, 30], plate: 9, overhang: 0}];
  assert.deepEqual(c.houseProblems(plain), [], 'flat roof needs no ridge or pitch; no stoop is fine');
  const noStyle = structuredClone(input.ready); noStyle.style.source = 'guess';
  assert.deepEqual(c.validateNeighbourhood(noStyle), ['style']);
});
test('local house feet map to plan feet', () => {
  const h = structuredClone(input.ready.houses[0]); h.local = {origin: [10, 20], angle_deg: 90};
  const [x, y] = c.housePoint(h, [5, 0]); assert.ok(Math.abs(x - 10) < 1e-9 && Math.abs(y - 25) < 1e-9);
});
test('non-ready payloads need only a status', () => {
  for (const status of ['fetching', 'none', 'unavailable']) assert.deepEqual(c.validateNeighbourhood({status, reason: 'No map key'}), []);
  assert.deepEqual(c.validateNeighbourhood({status: 'maybe'}), ['status']);
});
test('broken pieces are named', () => {
  const bad = structuredClone(input.ready);
  bad.houses[0].sections[0].kind = 'mansard'; bad.roads[0].width_ft = 0; bad.cover[0].kind = 'lava'; bad.ground.cols = 4;
  assert.deepEqual(c.validateNeighbourhood(bad).sort(), ['cover 0', 'ground size', 'house 0', 'road 0']);
  const noGround = structuredClone(input.ready); noGround.ground = null;
  assert.deepEqual(c.validateNeighbourhood(noGround), ['ground missing but not reported']);
  noGround.missing = ['elevation']; assert.deepEqual(c.validateNeighbourhood(noGround), []);
});
test('heights decode in tenths of a foot with no-data as NaN', () => {
  const h = c.decodeHeights(input.ready.ground.heights_b64);
  assert.deepEqual([...h.slice(0, 5)], [0, 10, 20, 0, 10]); assert.ok(Number.isNaN(h[5]));
});
test('the sampler is bilinear and NaN off the grid', () => {
  const at = c.groundSampler(input.ready.ground);
  assert.equal(at(-12, -12), 0); assert.equal(at(0, -12), 10); assert.equal(at(-6, -6), 5);
  assert.ok(Number.isNaN(at(-13, 0))); assert.ok(Number.isNaN(at(12, 0)), 'no-data corner poisons its cell');
  assert.ok(Number.isNaN(c.groundSampler(null)(0, 0)));
});
test('blend: yard edge inside, map height past the band, smooth between', () => {
  const rect = [0, 0, 100, 100], map = () => 20, edge = () => 2;
  assert.equal(c.blendedHeight(map, rect, edge, 50, 50), 2);
  assert.equal(c.blendedHeight(map, rect, edge, 100 + c.BLEND_FT, 50), 20);
  assert.equal(c.blendedHeight(map, rect, edge, 100 + c.BLEND_FT / 2, 50), 11);
  assert.equal(c.blendedHeight(() => NaN, rect, edge, 500, 500), 2, 'no map height keeps the yard edge');
  let seen; c.blendedHeight(map, rect, (x, y) => { seen = [x, y]; return 0; }, 140, -20);
  assert.deepEqual(seen, [100, 0], 'edge height is read at the nearest rectangle point');
});
if (failed) { console.log(failed + ' failed'); process.exit(1); }
"""


def main():
    code, out = run_node(DRIVER, {'root': ROOT.as_posix(), 'ready': ready()})
    print(out)
    if code is None:
        return 0
    return code


if __name__ == '__main__':
    sys.exit(main())
