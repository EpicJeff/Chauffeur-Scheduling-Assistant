"""Library drop rules for imported lamp models on walls, ceilings, floors and ground."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
from twin_editor_dom import PRELUDE, run_node

DRIVER = PRELUDE + r"""
const { itemOperation } = await import(file('static/twin/editor/library.js'));

const building = {
  id: 'house-1',
  levels: [{ id: 'L1', elevation: 1, ceiling: 9 }],
};
const wall = { id: 'wall-1', level: 'L1', from: [0, 0], to: [12, 0] };
const room = { id: 'room-1', level: 'L1', polygon: [[0, 0], [12, 0], [12, 10], [0, 10]] };
const roof = { id: 'roof-1', rect: [0, 0, 12, 10], plate: 10 };

const lamp = { id: 'import-' + 'a'.repeat(32), name: 'Wall sconce', kind: 'lamp' };
const chair = { id: 'import-' + 'b'.repeat(32), name: 'Armchair', kind: 'furniture' };
const decor = { id: 'import-' + 'c'.repeat(32), name: 'Vase', kind: 'decor' };

const wallSurface = { building, piece: wall, kind: 'wall', side: 'left', point: [4, 0, 6.5] };
const ceilingSurface = { building, piece: room, kind: 'room', surface: 'ceiling', point: [6, 5, 10] };
const floorSurface = { building, piece: room, kind: 'room', surface: 'floor', point: [6, 5, 1] };
const roofSurface = { building, piece: roof, kind: 'roof', point: [6, 0, 10] };

await test('opening_models_fit_short_walls_and_clamp_at_both_ends', () => {
  for (const length of [.3, .5, 1.5, 2, 6]) for (const kind of ['door', 'window']) {
    for (const x of [-1, length / 2, length + 1]) {
      const surface = {...wallSurface, piece: {...wall, to: [length, 0]}, point: [x, 0, 1]};
      const item = {id: 'import-' + 'd'.repeat(32), kind};
      if (length < .5) { assert.throws(() => itemOperation(surface, item), /at least 0.5/); continue; }
      const op = itemOperation(surface, item), width = Math.min(kind === 'door' ? 3 : 4, length);
      assert.equal(op.width, width);
      assert.equal(op.at, Math.max(width / 2, Math.min(length - width / 2, x)));
    }
  }
});

await test('lamp_drop_on_wall_makes_hosted_add_item', () => {
  const op = itemOperation(wallSurface, lamp, [20, 20]);
  assert.deepEqual(op, {
    op: 'add_item',
    building: 'house-1',
    asset: lamp.id,
    object_kind: 'lamp',
    host: { wall: 'wall-1', side: 'left', at: 4, z: 5.5 },
  });
});

await test('lamp_drop_on_ceiling_makes_hosted_add_item', () => {
  const op = itemOperation(ceilingSurface, lamp, [20, 20]);
  assert.deepEqual(op, {
    op: 'add_item',
    building: 'house-1',
    asset: lamp.id,
    object_kind: 'lamp',
    host: { ceiling: 'room-1', u: 0.5, v: 0.5 },
  });
});

await test('lamp_drop_on_floor_and_ground_unchanged', () => {
  const floorOp = itemOperation(floorSurface, lamp, [20, 20]);
  assert.deepEqual(floorOp, {
    op: 'add_item',
    building: 'house-1',
    asset: lamp.id,
    object_kind: 'lamp',
    host: { floor: 'room-1', u: 0.5, v: 0.5 },
  });
  const groundOp = itemOperation(null, lamp, [22, 33]);
  assert.deepEqual(groundOp, {
    op: 'add_site_item',
    list: 'furniture',
    asset: lamp.id,
    object_kind: 'lamp',
    at: [22, 33],
  });
});

await test('lamp_drop_on_roof_refused', () => {
  assert.throws(() => itemOperation(roofSurface, lamp, [20, 20]), /wall, ceiling, floor or the ground/);
});

await test('non_lamp_import_still_refuses_wall_and_ceiling_with_same_message', () => {
  for (const item of [chair, decor]) {
    assert.throws(() => itemOperation(wallSurface, item, [20, 20]), /^Error: Drop this model onto a floor or the ground\.$/);
    assert.throws(() => itemOperation(ceilingSurface, item, [20, 20]), /^Error: Drop this model onto a floor or the ground\.$/);
    const floorOp = itemOperation(floorSurface, item, [20, 20]);
    assert.equal(floorOp.op, 'add_item');
    assert.equal(floorOp.host.floor, 'room-1');
  }
});

finish();
"""


if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    if code:
        raise SystemExit(code)
