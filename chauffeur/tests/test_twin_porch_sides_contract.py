"""Contract for porch sides: services/twin_porch_sides.py and static/twin/porch_sides.js agree.

docs/design/porch-options.md, piece 1. Plain script; the JS half runs through Node.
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
from services import twin_porch_sides as sides


def house(**porch):
    """House 0..20 x 0..10; porch 4..12 x -6..0 south of it; edge 0 is the house side."""
    walls = [
        {'id': 's1', 'level': 'g', 'from': [0, 0], 'to': [20, 0], 'kind': 'solid', 'state': 'settled'},
        {'id': 'p1', 'level': 'g', 'from': [12, 0], 'to': [12, -6], 'kind': 'separator', 'state': 'settled'},
        {'id': 'p2', 'level': 'g', 'from': [12, -6], 'to': [4, -6], 'kind': 'separator', 'state': 'settled'},
        {'id': 'p3', 'level': 'g', 'from': [4, -6], 'to': [4, 0], 'kind': 'separator', 'state': 'settled'},
    ]
    room = {'id': 'porch1', 'kind': 'porch', 'level': 'g', 'state': 'settled',
            'polygon': [[4, 0], [12, 0], [12, -6], [4, -6]]}
    detail = {'id': 'porch1', 'columns': [], **porch}
    return {'id': 'b', 'walls': walls, 'rooms': [room], 'levels': [{'id': 'g', 'elevation': 0}],
            'porches_detail': [detail]}, room, detail


CASES = [
    ('open', {}),
    ('legacy screened', {'screened': True}),
    ('legacy unscreened', {'screened': False}),
    ('screened', {'sides': {'type': 'screened'}}),
    ('railing with stairs', {'sides': {'type': 'railing', 'rail_in': 40, 'lower': 'cable'},
                             'stairs': [{'at': [8, -6], 'width_ft': 4}]}),
    ('screened skip east', {'sides': {'type': 'screened', 'lower': 'knee_wall', 'skip': [[12.4, -3]]}}),
    ('lost skip', {'sides': {'type': 'screened', 'skip': [[30, 30]]}}),
    ('stair at corner', {'sides': {'type': 'screened'}, 'stairs': [{'at': [5, -6], 'width_ft': 2}]}),
    ('bad lower on railing', {'sides': {'type': 'railing', 'lower': 'knee_wall'}}),
]


def py_results():
    out = {}
    for name, porch in CASES:
        building, room, detail = house(**porch)
        out[name] = {'sides': sides.porch_sides(detail), 'runs': sides.side_runs(building, room, detail),
                     'building': building, 'room': room, 'detail': detail}
    return out


def test_python():
    r = py_results()
    assert r['open']['sides']['type'] == 'open' and r['open']['runs'] == []
    legacy = r['legacy screened']['sides']
    assert legacy['type'] == 'screened' and legacy['lower'] == 'screen', legacy
    assert r['legacy unscreened']['runs'] == []
    # Three open sides (east 1, south 2, west 3), the house side (0) never.
    assert [x['edge'] for x in r['screened']['runs']] == [1, 2, 3], r['screened']['runs']
    assert all(abs(x['to'] - x['from'] - (6 if x['edge'] != 2 else 8)) < 1e-9 for x in r['screened']['runs'])
    # A 4 ft stair centred on the south side splits it into two 2 ft runs.
    south = [x for x in r['railing with stairs']['runs'] if x['edge'] == 2]
    assert [(x['from'], x['to']) for x in south] == [(0, 2), (6, 8)], south
    assert r['railing with stairs']['sides']['rail_in'] == 40
    assert [x['edge'] for x in r['screened skip east']['runs']] == [2, 3]
    assert [x['edge'] for x in r['lost skip']['runs']] == [1, 2, 3]
    # A stair 1 ft from the west corner leaves a 6 ft run, no sliver run at the corner.
    south = [x for x in r['stair at corner']['runs'] if x['edge'] == 2]
    assert [(x['from'], x['to']) for x in south] == [(0, 6)], south
    assert r['bad lower on railing']['sides']['lower'] == 'pickets'
    print('  ok python sides and runs')


def test_record_error():
    ok = {'type': 'screened', 'rail_in': 36, 'lower': 'pickets', 'skip': [], 'materials': {'frame': None}}
    assert sides.record_error(ok) is None and ok == {'type': 'screened'}, ok
    assert sides.record_error({'type': 'closed'})
    assert sides.record_error({'type': 'screened', 'rail_in': 50})
    assert sides.record_error({'type': 'railing', 'lower': 'screen'})
    assert sides.record_error({'type': 'screened', 'skip': [[1, 'x']]})
    assert sides.record_error({'type': 'screened', 'colour': 'red'})
    assert sides.record_error({'type': 'screened', 'materials': {'roof': None}})
    kept = {'type': 'railing', 'rail_in': 42, 'lower': 'cable', 'skip': [(1, 2)]}
    assert sides.record_error(kept) is None and kept == {'type': 'railing', 'rail_in': 42, 'lower': 'cable', 'skip': [[1, 2]]}
    building, room, detail = house(screened=True)
    after = sides.with_sides(detail, {'type': 'open'})
    assert 'screened' not in after and 'sides' not in after and detail['screened'] is True
    assert sides.with_sides(detail, {'type': 'railing'})['sides'] == {'type': 'railing'}
    assert sides.skip_point(room, 1) == [12, -3] and sides.skip_edge(building, room, [12, -3]) == 1
    assert sides.skip_edge(building, room, [8, 0]) is None, 'the house side cannot be skipped'
    print('  ok record_error, with_sides and skip points')


DRIVER = r"""
const m = await import(file('static/twin/porch_sides.js'));
const near = (a, b) => JSON.stringify(a, (k, v) => typeof v === 'number' ? Math.round(v * 1e9) / 1e9 : v)
  === JSON.stringify(b, (k, v) => typeof v === 'number' ? Math.round(v * 1e9) / 1e9 : v);
for (const [name, c] of Object.entries(config.cases)) {
  const building = { ...c.building, porches: c.building.porches_detail };
  const got = m.porchSides(c.detail);
  assert.ok(near(got, c.sides), `${name}: porchSides ${JSON.stringify(got)} vs ${JSON.stringify(c.sides)}`);
  const runs = m.sideRuns(building, c.room, c.detail).map(r => ({ edge: r.edge, from: r.from, to: r.to }));
  assert.ok(near(runs, c.runs), `${name}: sideRuns ${JSON.stringify(runs)} vs ${JSON.stringify(c.runs)}`);
  for (const r of m.sideRuns(building, c.room, c.detail)) assert.equal(r.side.edge, r.edge);
}
console.log('  ok JS matches Python on every case');
assert.deepEqual(m.skipPoint(config.cases.open.room, 1), [12, -3]);
assert.equal(m.skipEdge({ ...config.cases.open.building }, config.cases.open.room, [8, 0]), null);
assert.equal(m.sideRuns(config.cases.screened.building, { ...config.cases.screened.room, state: 'ghost' }, config.cases.screened.detail).length, 0);
console.log('  ok JS skip points and ghost porches');
"""


if __name__ == '__main__':
    test_python()
    test_record_error()
    cases = {name: {'sides': v['sides'], 'runs': v['runs'], 'building': v['building'], 'room': v['room'],
                    'detail': v['detail']} for name, v in py_results().items()}
    sys.exit(run(DRIVER, json.loads(json.dumps({'cases': cases})), timeout=45))
