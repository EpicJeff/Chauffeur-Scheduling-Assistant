"""Contract for porch doors: services/twin_porch_doors.py and static/twin/porch_doors.js agree.

docs/design/porch-options.md, piece 2. Plain script; the JS half runs through Node.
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
from services import twin_porch_doors as doors
from services import twin_porch_sides as sides
from test_twin_porch_sides_contract import house


CASES = [
    ('no doors', {}),
    ('south door', {'doors': [{'at': [8, -6]}]}),
    ('wide door clamps', {'doors': [{'at': [8, -6], 'width_ft': 9, 'height_in': 120, 'hinge': 'up'}]}),
    ('double door', {'doors': [{'at': [8, -6], 'width_ft': 5, 'hinge': 'right', 'swing': 'in'}]}),
    ('door at corner', {'doors': [{'at': [4.5, -6]}]}),
    ('east door', {'doors': [{'at': [12.3, -3], 'width_ft': 2.5}]}),
    ('lost door', {'doors': [{'at': [30, 30]}]}),
    ('house side door', {'doors': [{'at': [8, 0]}]}),
    ('door over stairs', {'sides': {'type': 'screened'}, 'stairs': [{'at': [8, -6], 'width_ft': 4}],
                          'doors': [{'at': [8, -6]}]}),
    ('door beside stairs', {'sides': {'type': 'railing'}, 'stairs': [{'at': [6, -6], 'width_ft': 4}],
                            'doors': [{'at': [10, -6], 'width_ft': 3}]}),
    ('overlapping doors', {'doors': [{'at': [7, -6]}, {'at': [9, -6]}]}),
    ('touching doors', {'doors': [{'at': [6.5, -6]}, {'at': [9.5, -6]}]}),
]


def frames(building, room, detail):
    return [doors.porch_door_frame(building, room, d) for d in detail.get('doors', [])]


def py_results():
    out = {}
    for name, porch in CASES:
        building, room, detail = house(**porch)
        out[name] = {'frames': frames(building, room, detail), 'gaps': doors.door_gaps(building, room, detail),
                     'overlap': doors.porch_door_overlap_error(building, room, detail),
                     'runs': sides.side_runs(building, room, detail),
                     'stair_centre': doors.first_centre_on_edge(building, room, detail, 2, 'stairs'),
                     'door_centre': doors.first_centre_on_edge(building, room, detail, 2, 'doors'),
                     'building': building, 'room': room, 'detail': detail}
    return out


def near(a, b):
    return abs(a - b) < 1e-9


def test_python():
    r = py_results()
    assert r['no doors']['frames'] == [] and r['no doors']['gaps'] == {}
    f = r['south door']['frames'][0]
    # South side (edge 2) runs 12,-6 -> 4,-6: 8 ft long; a 3 ft door centred at 4 ft.
    assert f['edge'] == 2 and near(f['start'], 2.5) and near(f['length'], 3), f
    assert near(f['height_ft'], 80 / 12) and f['double'] is False and f['hinge'] == 'left' and f['swing'] == 'out'
    assert f['out'] == [0, -1] or [round(v, 9) for v in f['out']] == [0, -1], f['out']
    f = r['wide door clamps']['frames'][0]
    assert near(f['length'], 6) and near(f['height_ft'], 8) and f['double'] is True and f['hinge'] == 'left', f
    f = r['double door']['frames'][0]
    assert f['double'] is True and f['hinge'] == 'right' and f['swing'] == 'in'
    f = r['door at corner']['frames'][0]
    assert near(f['start'], 5) and near(f['length'], 3), 'a door near a corner slides inside its side'
    f = r['east door']['frames'][0]
    assert f['edge'] == 1 and near(f['length'], 2.5)
    assert r['lost door']['frames'] == [None] and r['house side door']['frames'] == [None]
    # A 3 ft door over 4 ft stairs: only the door cuts; the side runs to its jambs.
    south = [x for x in r['door over stairs']['runs'] if x['edge'] == 2]
    assert [(x['from'], x['to']) for x in south] == [(0, 2.5), (5.5, 8)], south
    assert r['door over stairs']['stair_centre'] == [8, -6] and r['door over stairs']['door_centre'] == [8, -6]
    south = [x for x in r['door beside stairs']['runs'] if x['edge'] == 2]
    # Door 0.5-3.5 ft and stairs 4-8 ft: two 0.5 ft runs remain, at the corner and between them.
    assert [(round(x['from'], 9), round(x['to'], 9)) for x in south] == [(0, 0.5), (3.5, 4)], south
    assert r['overlapping doors']['overlap'] and r['touching doors']['overlap'] is None
    assert r['no doors']['stair_centre'] is None
    print('  ok python door frames, gaps, overlap and centring')


def test_record_error():
    ok = {'at': (8, -6), 'width_ft': 3, 'height_in': 80, 'hinge': 'left', 'swing': 'out', 'model': None,
          'materials': {'frame': None}}
    assert doors.record_error(ok) is None and ok == {'at': [8, -6]}, ok
    kept = {'id': 'pdoor:porch1:0', 'at': [8, -6], 'width_ft': 5, 'height_in': 84, 'hinge': 'right', 'swing': 'in',
            'model': 'import-abc'}
    assert doors.record_error(kept) is None and kept['width_ft'] == 5 and kept['swing'] == 'in', kept
    for bad in ({'at': [1]}, {'at': [0, 0], 'width_ft': 7}, {'at': [0, 0], 'width_ft': 1.5},
                {'at': [0, 0], 'height_in': 100}, {'at': [0, 0], 'hinge': 'top'}, {'at': [0, 0], 'swing': 'both'},
                {'at': [0, 0], 'materials': {'leaf': None}}, {'at': [0, 0], 'colour': 'red'},
                {'at': [0, 0], 'id': 'door:1'}, {'at': [0, 0], 'model': ''}, 'door'):
        assert doors.record_error(bad), bad
    print('  ok record_error')


DRIVER = r"""
const m = await import(file('static/twin/porch_doors.js'));
const s = await import(file('static/twin/porch_sides.js'));
const near = (a, b) => JSON.stringify(a, (k, v) => typeof v === 'number' ? Math.round(v * 1e9) / 1e9 + 0 : v)
  === JSON.stringify(b, (k, v) => typeof v === 'number' ? Math.round(v * 1e9) / 1e9 + 0 : v);
for (const [name, c] of Object.entries(config.cases)) {
  const building = { ...c.building, porches: c.building.porches_detail };
  const frames = (c.detail.doors || []).map(d => m.porchDoorFrame(building, c.room, d));
  assert.ok(near(frames, c.frames), `${name}: porchDoorFrame ${JSON.stringify(frames)} vs ${JSON.stringify(c.frames)}`);
  const gaps = Object.fromEntries([...m.doorGaps(building, c.room, c.detail)].map(([k, v]) => [String(k), v]));
  assert.ok(near(gaps, c.gaps), `${name}: doorGaps ${JSON.stringify(gaps)} vs ${JSON.stringify(c.gaps)}`);
  assert.equal(m.porchDoorOverlapError(building, c.room, c.detail), c.overlap, `${name}: overlap`);
  const runs = s.sideRuns(building, c.room, c.detail).map(r => ({ edge: r.edge, from: r.from, to: r.to }));
  assert.ok(near(runs, c.runs), `${name}: sideRuns ${JSON.stringify(runs)} vs ${JSON.stringify(c.runs)}`);
  assert.ok(near(m.firstCentreOnEdge(building, c.room, c.detail, 2, 'stairs'), c.stair_centre), `${name}: stair centre`);
  assert.ok(near(m.firstCentreOnEdge(building, c.room, c.detail, 2, 'doors'), c.door_centre), `${name}: door centre`);
}
console.log('  ok JS matches Python on every case');
const b = { ...config.cases['double door'].building };
b.porches = b.porches_detail;
const found = m.porchDoors(b);
assert.equal(found.length, 1);
assert.equal(found[0].id, 'pdoor:porch1:0');
assert.equal(m.findPorchDoor(b, 'pdoor:porch1:0').piece.hinge, 'right');
assert.equal(m.findPorchDoor(b, 'pdoor:porch1:9'), null);
assert.deepEqual(m.porchDoor({ at: [0, 0] }).materials, { frame: null, screen: null });
console.log('  ok JS door listing and defaults');
"""


if __name__ == '__main__':
    test_python()
    test_record_error()
    cases = {name: {k: v[k] for k in ('frames', 'gaps', 'overlap', 'runs', 'stair_centre', 'door_centre',
                                      'building', 'room', 'detail')} for name, v in py_results().items()}
    cases = json.loads(json.dumps(cases))
    sys.exit(run(DRIVER, cases and {'cases': cases}, timeout=45))
