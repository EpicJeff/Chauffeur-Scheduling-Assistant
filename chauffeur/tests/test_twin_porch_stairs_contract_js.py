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
"""


if __name__ == '__main__':
    assert shutil.which('node'), 'Node is required'
    sys.exit(run(DRIVER, {}, timeout=45))
