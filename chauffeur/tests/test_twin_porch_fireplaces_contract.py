"""Contract for porch fireplaces: services/twin_porch_fireplaces.py and static/twin/porch_fireplaces.js agree.

docs/design/porch-options.md, piece 3. Also the model fire point (anchor kind
`effect`, `effect: 'fire'`). Plain script; the JS half runs through Node.
"""
import json
import os
from pathlib import Path
import sys

os.environ.pop('HA_BASE_URL', None)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from twin_live_node_rig import run
from services import twin_porch_fireplaces as fires
from services import twin_porch_sides as sides
from services import twin_model_anchors as anchors
from test_twin_porch_sides_contract import house


CASES = [
    ('no fireplaces', {}),
    ('inset south', {'fireplaces': [{'at': [8, -6]}]}),
    ('bump-out south', {'fireplaces': [{'at': [8, -6], 'placement': 'bump_out', 'depth_ft': 3}]}),
    ('wide clamps', {'fireplaces': [{'at': [8, -6], 'width_ft': 20, 'depth_ft': .2, 'surround_ft': 1,
                                     'firebox': {'width_in': 200, 'height_in': 5}}]}),
    ('shallow inset', {'fireplaces': [{'at': [8, -6], 'depth_ft': 1, 'hearth': {'raise_in': 6}}]}),
    ('narrow firebox', {'fireplaces': [{'at': [8, -6], 'width_ft': 3, 'firebox': {'width_in': 40}}]}),
    ('east side', {'fireplaces': [{'at': [12.3, -3], 'width_ft': 4}]}),
    ('lost', {'fireplaces': [{'at': [30, 30]}]}),
    ('house side', {'fireplaces': [{'at': [8, 0]}]}),
    ('screened gap', {'sides': {'type': 'screened'}, 'fireplaces': [{'at': [8, -6], 'width_ft': 4}]}),
    ('over stairs', {'stairs': [{'at': [8, -6], 'width_ft': 4}], 'fireplaces': [{'at': [8, -6]}]}),
    ('over door', {'doors': [{'at': [6, -6]}], 'fireplaces': [{'at': [8.5, -6], 'width_ft': 3}]}),
    ('beside door', {'doors': [{'at': [10.5, -6]}], 'fireplaces': [{'at': [6, -6], 'width_ft': 3}]}),
    ('two fireplaces', {'fireplaces': [{'at': [6, -6], 'width_ft': 4}, {'at': [9, -6], 'width_ft': 4}]}),
]


def py_results():
    out = {}
    for name, porch in CASES:
        building, room, detail = house(**porch)
        frames = [fires.porch_fireplace_frame(building, room, f) for f in detail.get('fireplaces', [])]
        out[name] = {'frames': frames, 'gaps': fires.fireplace_gaps(building, room, detail),
                     'overlap': fires.porch_fireplace_overlap_error(building, room, detail),
                     'runs': sides.side_runs(building, room, detail),
                     'rows': [fires.built_in_fire_row(f, r) if f else None
                              for f, r in zip(frames, detail.get('fireplaces', []))],
                     'building': building, 'room': room, 'detail': detail}
    return out


def near(a, b):
    return abs(a - b) < 1e-9


def test_python():
    r = py_results()
    assert r['no fireplaces']['frames'] == [] and r['no fireplaces']['gaps'] == {}
    # South side (edge 2) runs 12,-6 -> 4,-6: 8 ft, axis -x, out -y. A 6 ft fireplace centred at 4 ft.
    f = r['inset south']['frames'][0]
    assert f['edge'] == 2 and near(f['start'], 1) and near(f['length'], 6) and f['placement'] == 'inset', f
    assert [round(v, 9) for v in f['inward']] == [0, 1] and [round(v, 9) for v in f['face']] == [8, -4], f
    assert [[round(v, 9) for v in p] for p in f['footprint']] == [[11, -6], [5, -6], [5, -4], [11, -4]], f
    assert near(f['firebox']['width_ft'], 3) and near(f['firebox']['height_ft'], 2.5) \
        and near(f['firebox']['depth_ft'], 16 / 12), f
    row = r['inset south']['rows'][0]
    # Firebox 3 ft wide: a 2 ft row, centred half the recess behind the face, on the log line.
    assert [round(v, 9) for v in row['from']] == [9, round(-4 - 8 / 12, 9), round(4 / 12, 9)], row
    assert [round(v, 9) for v in row['to']] == [7, round(-4 - 8 / 12, 9), round(4 / 12, 9)], row
    f = r['bump-out south']['frames'][0]
    assert [round(v, 9) for v in f['face']] == [8, -6] and near(f['depth_ft'], 3), f
    assert [[round(v, 9) for v in p] for p in f['footprint']] == [[11, -6], [5, -6], [5, -9], [11, -9]], f
    f = r['wide clamps']['frames'][0]
    # Width clamps to 12 then to the 8 ft side; depth to 1; surround to 2.5; firebox to the body.
    assert near(f['start'], 0) and near(f['length'], 8) and near(f['depth_ft'], 1), f
    assert near(f['firebox']['width_ft'], 6) and near(f['firebox']['height_ft'], 1.5) \
        and near(f['firebox']['depth_ft'], 10 / 12), f
    row = r['shallow inset']['rows'][0]
    assert near(row['from'][2], 6 / 12 + 4 / 12) and near(row['from'][1], -5 - 5 / 12), row
    f = r['narrow firebox']['frames'][0]
    assert near(f['firebox']['width_ft'], 3 - 8 / 12), f
    row = r['narrow firebox']['rows'][0]
    assert near(abs(row['to'][0] - row['from'][0]), 3 - 8 / 12 - .5), row
    assert r['east side']['frames'][0]['edge'] == 1
    assert r['lost']['frames'] == [None] and r['house side']['frames'] == [None]
    south = [x for x in r['screened gap']['runs'] if x['edge'] == 2]
    assert [(x['from'], x['to']) for x in south] == [(0, 2), (6, 8)], south
    assert r['over stairs']['overlap'] == 'A fireplace cannot overlap a door or stairs on this porch.'
    assert r['over door']['overlap'] and r['beside door']['overlap'] is None
    assert r['two fireplaces']['overlap'] == 'Those fireplaces overlap each other on this porch.'
    print('  ok python fireplace frames, gaps, overlap and fire row')


def test_lit():
    lit = fires.fireplace_lit
    assert lit({'at': [0, 0]}) is False and lit({'at': [0, 0], 'fire': {'on': True}}) is True
    linked = {'at': [0, 0], 'fire': {'switch': 'switch.porch_fire', 'on': True}}
    assert lit(linked, {}) is False, 'a missing switch is off, whatever the toggle says'
    assert lit(linked, {'switch.porch_fire': {'state': 'on'}}) is True
    assert lit(linked, {'switch.porch_fire': {'state': 'off'}}) is False
    assert lit(linked, {'switch.porch_fire': {'state': 'unavailable'}}) is False
    assert lit(linked, {'switch.porch_fire': {'state': 'on', 'stale': True}}) is False
    assert lit(linked, {'switch.porch_fire': {'state': 'on'}}, stale=True) is False
    print('  ok python fireplace_lit')


def test_record_error():
    for band, style in [(0, 'shelf'), (4, 'full'), (-1, 'full'), (20, 'full')]:
        record = dict(at=[0, 0], band_in=band, mantel={'style': style})
        assert fires.record_error(record) is None, record
        assert record.get('band_in', 0) == max(0, min(12, band))
        assert record['mantel'] == ({} if style == 'shelf' else {'style': 'full'})
    assert fires.record_error(dict(at=[0, 0], mantel={'style': 'columns'})) == 'Choose shelf or full for the mantel style.'
    ok = {'at': (8, -6), 'placement': 'inset', 'width_ft': 6, 'depth_ft': 2, 'surround_ft': 4.5,
          'firebox': {'width_in': 36, 'height_in': 30}, 'mantel': None, 'model': None,
          'fire': {'switch': None, 'on': False}, 'materials': {'surround': None}}
    assert fires.record_error(ok) is None and ok == {'at': [8, -6]}, ok
    outside = {'at': [8, -6], 'materials': {'outside': {'id': 'siding', 'color': '#aabbcc'}}}
    assert fires.record_error(outside) is None, outside
    assert fires.porch_fireplace(outside)['materials']['outside'] == outside['materials']['outside']
    assert fires.porch_fireplace({'at': [8, -6]})['materials']['outside'] is None
    assert fires.record_error({'at': [8, -6], 'materials': {'outside': {'id': 42}}})
    kept = {'id': 'pfire:porch1:0', 'at': [8, -6], 'placement': 'bump_out', 'width_ft': 8,
            'firebox': {'width_in': 42, 'height_in': 30}, 'mantel': {'height_in': 54}, 'hearth': {'depth_in': 24},
            'model': 'import-abc', 'fire': {'switch': 'input_boolean.porch_fire', 'on': True}}
    assert fires.record_error(kept) is None, kept
    assert kept['placement'] == 'bump_out' and kept['firebox'] == {'width_in': 42} and kept['mantel'] == {} \
        and kept['hearth'] == {'depth_in': 24} and kept['fire'] == {'switch': 'input_boolean.porch_fire', 'on': True}, kept
    for bad in ({'at': [1]}, {'at': [0, 0], 'width_ft': 2}, {'at': [0, 0], 'width_ft': 13},
                {'at': [0, 0], 'depth_ft': 5}, {'at': [0, 0], 'surround_ft': 2}, {'at': [0, 0], 'placement': 'out'},
                {'at': [0, 0], 'firebox': {'width_in': 10}}, {'at': [0, 0], 'firebox': {'depth_in': 20}},
                {'at': [0, 0], 'mantel': {'height_in': 200}}, {'at': [0, 0], 'mantel': True},
                {'at': [0, 0], 'hearth': {'raise_in': -1}}, {'at': [0, 0], 'fire': {'switch': 'sensor.temp'}},
                {'at': [0, 0], 'fire': {'on': 'yes'}}, {'at': [0, 0], 'fire': {'colour': 'red'}},
                {'at': [0, 0], 'materials': {'brick': None}}, {'at': [0, 0], 'colour': 'red'},
                {'at': [0, 0], 'id': 'fire:1'}, {'at': [0, 0], 'model': ''}, 'fireplace'):
        assert fires.record_error(bad), bad
    print('  ok record_error')


def test_bump_out_shed_pitch():
    err_msg = 'The bump-out is too deep for the porch eave height; make it shallower.'
    assert fires.BUMP_OUT_TOO_DEEP_ERROR == err_msg
    # Accepted case: plenty of height -> keeps exact porch pitch.
    ok = fires.bump_out_shed_pitch(9.0, 0.35, 2.0, 3.58, 6)
    assert near(ok['slope'], 6 / 12) and ok['flattened'] is False and ok['error'] is None, ok
    # Just-clears boundary: zHighTop - thick - (6/12)*3.58 == 2.0 -> keeps exact porch pitch.
    exact = fires.bump_out_shed_pitch(2.0 + 0.35 + (6 / 12) * 3.58, 0.35, 2.0, 3.58, 6)
    assert near(exact['slope'], 6 / 12) and exact['flattened'] is False and exact['error'] is None, exact
    # Flattened case (review fixture: plate 6, pitch 12, depth 4 -> zHighTop 4.63, thick 0.35, bottom 2.0, run 3.58).
    flat = fires.bump_out_shed_pitch(4.63, 0.35, 2.0, 3.58, 12)
    assert near(flat['slope'], (4.63 - 0.35 - 2.0) / 3.58) and flat['flattened'] is True and flat['error'] is None, flat
    # Impossible case: even 1:12 cannot clear framingBottom -> keeps 1:12 and returns error.
    bad = fires.bump_out_shed_pitch(3.33, 0.35, 2.75, 3.58, 6)
    assert near(bad['slope'], 1 / 12) and bad['flattened'] is True and bad['error'] == err_msg, bad
    print('  ok python bump_out_shed_pitch')


def test_fire_anchor():
    out = anchors.validate_anchors([{'id': 'logs', 'kind': 'effect', 'effect': 'fire', 'name': 'Logs',
                                     'at': [-.3, .1, 0], 'to': [.3, .1, 0], 'dir': [0, 1, 0]},
                                    {'id': 'spark', 'kind': 'effect', 'effect': 'fire',
                                     'at': [0, .1, 0], 'dir': [0, 1, 0]}])
    assert out[0]['effect'] == 'fire' and out[0]['to'] == [.3, .1, 0] and 'to' not in out[1], out
    for bad in ({'effect': 'smoke'}, {}, {'effect': 'fire', 'to': [1, 2]}):
        try:
            anchors.validate_anchors([{'id': 'x', 'kind': 'effect', 'at': [0, 0, 0], 'dir': [0, 1, 0], **bad}])
        except ValueError:
            continue
        raise AssertionError(bad)
    print('  ok fire anchors validate')


DRIVER = r"""
const m = await import(file('static/twin/porch_fireplaces.js'));
const s = await import(file('static/twin/porch_sides.js'));
const a = await import(file('static/twin/model_anchors.js'));
const round = (k, v) => typeof v === 'number' ? Math.round(v * 1e9) / 1e9 + 0 : v;
const near = (x, y) => JSON.stringify(x, round) === JSON.stringify(y, round);
for (const [name, c] of Object.entries(config.cases)) {
  const building = { ...c.building, porches: c.building.porches_detail };
  const frames = (c.detail.fireplaces || []).map(f => m.porchFireplaceFrame(building, c.room, f));
  assert.ok(near(frames, c.frames), `${name}: porchFireplaceFrame ${JSON.stringify(frames)} vs ${JSON.stringify(c.frames)}`);
  const gaps = Object.fromEntries([...m.fireplaceGaps(building, c.room, c.detail)].map(([k, v]) => [String(k), v]));
  assert.ok(near(gaps, c.gaps), `${name}: fireplaceGaps`);
  assert.equal(m.porchFireplaceOverlapError(building, c.room, c.detail), c.overlap, `${name}: overlap`);
  const runs = s.sideRuns(building, c.room, c.detail).map(r => ({ edge: r.edge, from: r.from, to: r.to }));
  assert.ok(near(runs, c.runs), `${name}: sideRuns ${JSON.stringify(runs)} vs ${JSON.stringify(c.runs)}`);
  const rows = frames.map((f, i) => f ? m.builtInFireRow(f, c.detail.fireplaces[i]) : null);
  assert.ok(near(rows, c.rows), `${name}: builtInFireRow ${JSON.stringify(rows)} vs ${JSON.stringify(c.rows)}`);
}
console.log('  ok JS matches Python on every case');
const b = { ...config.cases['two fireplaces'].building };
b.porches = b.porches_detail;
assert.equal(m.porchFireplaces(b).length, 2);
assert.equal(m.findPorchFireplace(b, 'pfire:porch1:1').index, 1);
assert.equal(m.findPorchFireplace(b, 'pfire:porch1:9'), null);
const d = m.porchFireplace({ at: [0, 0] });
assert.ok(m.PORCH_FIREPLACE.slots.includes('outside'));
assert.equal(d.materials.outside, null);
assert.deepEqual(m.porchFireplace({at:[0,0],materials:{outside:{id:'siding',color:'#aabbcc'}}}).materials.outside,{id:'siding',color:'#aabbcc'});
assert.deepEqual([d.placement, d.mantel, d.hearth, d.model, d.fire], ['inset', null, null, null, { switch: null, on: false }]);
assert.deepEqual(m.porchFireplace({ at: [0, 0], mantel: {} }).mantel, { height_in: 54, depth_in: 8, thick_in: 8, style:'shelf' });
for(const [band,expected] of [[-2,0],[4,4],[20,12]]) {
 const d=m.porchFireplace({band_in:band,mantel:{style:'full'}});
 assert.equal(d.band_in,expected);assert.deepEqual(d.mantel,{height_in:54,depth_in:8,thick_in:8,style:'full'});
}
const linked = { at: [0, 0], fire: { switch: 'switch.porch_fire', on: true } };
assert.equal(m.fireplaceLit({ at: [0, 0] }), false);
assert.equal(m.fireplaceLit({ at: [0, 0], fire: { on: true } }), true);
assert.equal(m.fireplaceLit(linked, {}), false);
assert.equal(m.fireplaceLit(linked, { 'switch.porch_fire': { state: 'on' } }), true);
assert.equal(m.fireplaceLit(linked, { 'switch.porch_fire': { state: 'unavailable' } }), false);
assert.equal(m.fireplaceLit(linked, { 'switch.porch_fire': { state: 'on' } }, true), false);
console.log('  ok JS listing, defaults and lit');
// A fire row in a model turned a quarter and doubled, placed 1 m up: both ends move with it.
const frame = { size: [1, 1, 1], fix: {}, anchors: [
  { id: 'logs', kind: 'effect', effect: 'fire', at: [-.3, .1, 0], to: [.3, .1, 0], dir: [0, 1, 0] },
  { id: 'lamp', kind: 'light', at: [0, 1, 0], dir: [0, -1, 0] }] };
const q = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), Math.PI / 2);
const pts = a.modelFirePoints(frame, { position: new THREE.Vector3(0, 1, 0), quaternion: q, scale: [2, 2, 2] });
assert.equal(pts.length, 1);
assert.ok(near(pts[0].from.toArray(), [0, 1.2, .6]) && near(pts[0].to.toArray(), [0, 1.2, -.6]), JSON.stringify(pts));
assert.deepEqual(a.modelFirePoints({ anchors: [] }, { position: new THREE.Vector3(), quaternion: q }), []);
console.log('  ok JS model fire points');
const shedCases = [
  [9.0, 0.35, 2.0, 3.58, 6],
  [2.0 + 0.35 + (6 / 12) * 3.58, 0.35, 2.0, 3.58, 6],
  [4.63, 0.35, 2.0, 3.58, 12],
  [3.33, 0.35, 2.75, 3.58, 6],
];
assert.equal(m.BUMP_OUT_TOO_DEEP_ERROR, config.shedError);
for (let i = 0; i < shedCases.length; i++) {
  assert.ok(near(m.bumpOutShedPitch(...shedCases[i]), config.shedResults[i]), `bumpOutShedPitch case ${i}`);
}
console.log('  ok JS bumpOutShedPitch matches Python');
"""


if __name__ == '__main__':
    test_python()
    test_lit()
    test_record_error()
    test_bump_out_shed_pitch()
    test_fire_anchor()
    cases = {name: {k: v[k] for k in ('frames', 'gaps', 'overlap', 'runs', 'rows', 'building', 'room', 'detail')}
             for name, v in py_results().items()}
    cases = json.loads(json.dumps(cases))
    shed_cases = [
        (9.0, 0.35, 2.0, 3.58, 6),
        (2.0 + 0.35 + (6 / 12) * 3.58, 0.35, 2.0, 3.58, 6),
        (4.63, 0.35, 2.0, 3.58, 12),
        (3.33, 0.35, 2.75, 3.58, 6),
    ]
    shed_results = [fires.bump_out_shed_pitch(*args) for args in shed_cases]
    sys.exit(run(DRIVER, {'cases': cases, 'shedError': fires.BUMP_OUT_TOO_DEEP_ERROR, 'shedResults': shed_results}, timeout=45))
