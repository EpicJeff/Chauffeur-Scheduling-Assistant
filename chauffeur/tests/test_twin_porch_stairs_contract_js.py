"""Contract for static/twin/porch_stairs.js (room sides and porch stairs) through Node."""
import os
from pathlib import Path
import shutil
import sys

os.environ.pop('HA_BASE_URL', None)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from twin_live_node_rig import run

DRIVER = r"""
const m = await import(file('static/twin/porch_stairs.js'));

// House 0..20 x 0..10; porch south of it, 4..12 x -6..0, edges are separators.
function house() {
  const walls = [
    { id: 's1', level: 'g', from: [0, 0], to: [20, 0], kind: 'solid', state: 'settled' },
    { id: 'p1', level: 'g', from: [12, 0], to: [12, -6], kind: 'separator', state: 'settled' },
    { id: 'p2', level: 'g', from: [12, -6], to: [4, -6], kind: 'separator', state: 'settled' },
    { id: 'p3', level: 'g', from: [4, -6], to: [4, 0], kind: 'separator', state: 'settled' },
    { id: 'pg', level: 'g', from: [4, -6], to: [12, -6], kind: 'solid', state: 'ghost' },
  ];
  const porch = { id: 'porch1', kind: 'porch', level: 'g', state: 'settled', polygon: [[4, 0], [12, 0], [12, -6], [4, -6]] };
  const room = { id: 'r1', kind: 'room', level: 'g', state: 'settled', polygon: [[0, 0], [0, 10], [20, 10], [20, 0]] };
  return { id: 'b', walls, rooms: [room, porch], porches: [{ id: 'porch1', columns: [], stairs: [
    { at: [8, -6], width_ft: 4 }, { id: 'pstair:custom', at: [12, -1], width_ft: 30 }] }] };
}

{
  const b = house(), porch = b.rooms[1];
  const south = m.roomSide(porch, 2);
  assert.deepEqual(south.out, [0, -1], 'south side faces away from the porch');
  assert.equal(south.length, 8);
  const cw = { polygon: [[4, 0], [4, -6], [12, -6], [12, 0]] };
  assert.deepEqual(m.roomSide(cw, 1).out, [0, -1], 'winding does not flip outward');
  assert.equal(m.roomSide(porch, 9), null);
  console.log('  ok roomSide frame and outward normal');
}

{
  const b = house();
  assert.equal(m.isHouseSide(b, b.rooms[1], 0), true, 'side along the house wall');
  assert.equal(m.isHouseSide(b, b.rooms[1], 2), false, 'separator and ghost walls are not the house');
  assert.deepEqual(m.sideHandleEdges(b, b.rooms[1]), [1, 2, 3], 'porch: open sides only');
  assert.deepEqual(m.sideHandleEdges(b, b.rooms[0]), [0, 1, 2, 3], 'room: every side');
  assert.deepEqual(m.sideHandleEdges(b, { ...b.rooms[0], state: 'ghost' }), []);
  console.log('  ok side handle edges');
}

{
  const b = house(), stairs = m.porchStairs(b);
  assert.deepEqual(stairs.map(s => s.id), ['pstair:porch1:0', 'pstair:custom']);
  assert.equal(m.findPorchStair(b, 'pstair:custom').index, 1);
  const f = m.porchStairFrame(b, b.rooms[1], stairs[0].piece);
  assert.equal(f.edge, 2); assert.deepEqual(f.a, [10, -6]); assert.deepEqual(f.axis, [-1, 0]);
  assert.deepEqual(f.out, [0, -1]); assert.equal(f.length, 4);
  const wide = m.porchStairFrame(b, b.rooms[1], stairs[1].piece);
  assert.equal(wide.edge, 1); assert.equal(wide.length, 6, 'width clamps to the side'); assert.deepEqual(wide.out, [1, 0]);
  assert.equal(m.porchStairFrame(b, b.rooms[1], { at: [8, 0] }), null, 'the house side holds no stair');
  assert.equal(m.porchStairFrame(b, b.rooms[1], { at: [8, -9] }), null, 'lost beyond 1 ft');
  const end = m.porchStairFrame(b, b.rooms[1], { at: [4.5, -6], width_ft: 4 });
  assert.deepEqual(end.a, [8, -6], 'a stair near a corner stays on its side');
  console.log('  ok porch stair refs and frames');
}

assert.deepEqual(domErrors, []);
assert.deepEqual(escaped, []);
for (const c of config.partialCases) {
  assert.deepEqual(m.openSpans(c.building,c.room,c.edge),c.spans);
  assert.deepEqual(m.sideHandleEdges(c.building,c.room),c.handles);
  assert.equal(m.isHouseSide(c.building,c.room,c.edge),c.house);
  const zeros = value => JSON.parse(JSON.stringify(value)); // Python may serialize -0.0.
  for (const [stair,frame] of c.frames) assert.deepEqual(zeros(m.porchStairFrame(c.building,c.room,stair)),zeros(frame));
}
console.log(`  ok ${config.partialCases.length} Python/JS partial wall coverage cases, both windings`);
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
for(const c of config.inchCases){
  assert.deepEqual(m.openSpans(c.building,c.room,c.edge),c.spans);
  assert.equal(m.isHouseSide(c.building,c.room,c.edge),false,'exact two-foot opening remains open');
  const sideDefault=m.defaultSideStair(c.building,{stairs:[]},c.room,c.edge);
  assert.equal(sideDefault.width_ft,2,'side default never stores a sub-minimum width');
  const result=applyLocal({buildings:[c.building]},
    {op:'add_porch_stair',building:'b',porch:'porch',id:'pstair:inch'});
  assert.ok(result,'the local default finds the only open span');
  const stair=result.plan.buildings[0].porches[0].stairs[0];
  assert.equal(stair.width_ft,2,'local default never stores a sub-minimum width');
  for(const at of [sideDefault.at,stair.at])
    at.forEach((v,i)=>assert.ok(Math.abs(v-c.at[i])<1e-9,'default placement matches Python'));
}
console.log('  ok exact two-foot inch-coordinate spans and all default placement paths');
"""


if __name__ == '__main__':
    assert shutil.which('node'), 'Node is required'
    from services import twin_porch_stairs as stairs
    cases = []
    for reverse in (False, True):
        for covering in ([[0, 10]], [[0, 14.5]], [[0, 6], [4, 10]], [[0, 3], [7, 10]], [[0, 16]]):
            room = dict(kind='porch', level='L1', polygon=[[0, 0], [16, 0], [16, 8], [0, 8]])
            if reverse:
                room['polygon'].reverse()
            edge = 2 if reverse else 0
            building = dict(walls=[dict(level='L1', kind='solid', **{'from': [a, 0], 'to': [b, 0]}) for a, b in covering])
            for field, value in [('state', 'ghost'), ('state', 'proposal'), ('kind', 'separator'), ('level', 'L2')]:
                building['walls'].append({'level': 'L1', 'kind': 'solid', 'from': [0, 0], 'to': [16, 0], field: value})
            # Non-collinear coverage is ignored too.
            building['walls'].append(dict(level='L1', kind='solid', **{'from': [0, .01], 'to': [16, .01]}))
            frames = [(dict(at=[x, 0], width_ft=w), stairs.porch_stair_frame(building, room, dict(at=[x, 0], width_ft=w)))
                      for x, w in [(5, 4), (13, 4), (15, 4), (13, 30), (9, 2), (8.9, 2)]]
            cases.append(dict(building=building, room=room, edge=edge, frames=frames,
                              spans=stairs.open_spans(building, room, edge), handles=stairs.side_handle_edges(building, room),
                              house=stairs.is_house_side(building, room, edge)))
    inch_cases = []
    for reverse in (False, True):
        end, covered = 16 + 1/12, 14 + 1/12
        polygon = [[0, 0], [end, 0], [end, 8], [0, 8]]
        walls = [dict(level='L1', kind='solid', **{'from': a, 'to': b})
                 for a, b in [([0, 0], [covered, 0]), *zip(polygon[1:], polygon[2:] + polygon[:1])]]
        room = dict(id='porch', kind='porch', level='L1', polygon=polygon[::-1] if reverse else polygon)
        building = dict(id='b', walls=walls, rooms=[room], levels=[dict(id='L1', elevation=0)])
        edge = 2 if reverse else 0
        spans = stairs.open_spans(building, room, edge)
        assert len(spans) == 1 and abs(spans[0][1] - spans[0][0] - 2) < 1e-9, spans
        at, width = stairs.default_at(building, room, [], 4)
        assert width == 2 and abs(at[0] - (covered + end)/2) < 1e-9 and at[1] == 0
        assert stairs.record_error(dict(at=at, width_ft=width)) is None
        inch_cases.append(dict(building=building, room=room, edge=edge, spans=spans, at=at))
    sys.exit(run(DRIVER, dict(partialCases=cases, inchCases=inch_cases), timeout=45))
