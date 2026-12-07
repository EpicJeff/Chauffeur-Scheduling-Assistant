"""Gizmo contract: which axes each placed piece takes (piece 1), and the plan
operation each gizmo delta becomes. Design: docs/design/gizmos-on-everything.md."""
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
COMMON = r"""
const {transformCaps, transformOperation} = await import(file('static/twin/editor/transform_caps.js'));
const F = n => `fixture:00000000-0000-4000-8000-00000000000${n}`;
const plan = {
  buildings: [{ id: 'b', position: [0, 0], rotation: 0, base: 0, levels: [{ id: 'L', elevation: 0, ceiling: 9 }],
    walls: [{ id: 'w', level: 'L', from: [0, 0], to: [20, 0], joints: [] }], joints: [], roofs: [],
    rooms: [{ id: 'r', level: 'L', polygon: [[0, 0], [20, 0], [20, 20], [0, 20]] }],
    items: [{ id: 'chair', host: { ground: true, at: [5, 5] }, rotation: 10, elevation: 0 },
            { id: 'cam', device: 'camera.door', host: { wall: 'w', at: 4 }, offset: 7 }],
    anchors: [], devices: [{ id: 'dev1', device: 'sensor.motion', host: { wall: 'w', at: 6 }, offset: 5 }] }],
  site: { planting: [{ id: 'tree', at: [30, 30] }], furniture: [{ id: 'bench', at: [40, 10], rotation: 0 }],
    beds: [{ id: 'bed', polygon: [[-2, -2], [2, -2], [2, 2], [-2, 2]] }], devices: [] },
  light_fixtures: { 'light.a': [
    { id: F(1), shape: 'point', ref: 'absolute', at: [1, 2, 8] },
    { id: F(2), shape: 'spot', ref: 'absolute', at: [0, 0, 8], aim: [10, 0, 0] },
    { id: F(3), shape: 'model', model: 'lamp_a', ref: 'absolute', at: [3, 3, 6], mount_normal: [0, 0, 1], rotation_deg: 0 },
    { id: F(4), shape: 'line', ref: 'absolute', path: [[0, 0, 9], [10, 0, 9]], facing: 'down' },
    { id: F(5), shape: 'area', ref: 'absolute', at: [5, 5, 9], size_ft: [2, 4], facing: 'down', rotation_deg: 0 }] },
  effect_fixtures: [{ id: F(6), type: 'fire', shape: 'point', at: [12, 12, 0] }],
};
const near = (a, b, label) => assert.ok(Math.abs(a - b) < 1e-6, `${label}: ${a} near ${b}`);
const nearAll = (a, b, label) => { assert.equal(a.length, b.length, label); a.forEach((v, i) => near(v, b[i], `${label}[${i}]`)); };
const light = n => ({ kind: 'light_fixture', id: F(n), entity_id: 'light.a' });
"""

CAPS = COMMON + r"""
const on = c => [...Object.entries(c.move).filter(([, v]) => v).map(([a]) => 'm' + a),
  ...Object.entries(c.rotate).filter(([, v]) => v).map(([a]) => 'r' + a),
  ...Object.entries(c.scale).filter(([, v]) => v).map(([a]) => 's' + a)].join(' ');
const expect = {
  point: [light(1), 'mx my mz rz'], spot: [light(2), 'mx my mz rz'],
  model: [light(3), 'mx my mz rx ry rz suniform'], line: [light(4), 'mx my mz rz'],
  area: [light(5), 'mx my mz rz sx sy'], effect: [{ kind: 'effect_fixture', id: F(6) }, 'mx my mz rz'],
  device: [{ kind: 'device', id: 'dev1', building: 'b' }, 'mx my mz rz'],
  hostedDevice: [{ kind: 'item', id: 'cam', building: 'b' }, 'mx my mz rz'],
  item: [{ kind: 'item', id: 'chair', building: 'b' }, 'mx my mz rz suniform sx sy sz'],
  planting: [{ kind: 'planting', id: 'tree' }, 'mx my mz rz suniform sx sy sz'],
  furniture: [{ kind: 'furniture', id: 'bench' }, 'mx my mz rz suniform sx sy sz'],
  bed: [{ kind: 'beds', id: 'bed' }, 'mx my mz rz sx sy'],
};
for (const [label, [ref, want]] of Object.entries(expect)) {
  const c = transformCaps(plan, ref); assert.ok(c, label); assert.equal(on(c), want, label);
}
assert.equal(transformCaps(plan, { kind: 'item', id: 'chair', building: 'b' }).frame.building, 'b');
assert.equal(transformCaps(plan, light(1)).frame.building, null);
// Piece 1 leaves structure to its existing handles; piece 2 turns these on.
for (const ref of [{ kind: 'wall', id: 'w', building: 'b' }, { kind: 'room', id: 'r', building: 'b' }, { kind: 'building', id: 'b' }])
  assert.equal(transformCaps(plan, ref), null, ref.kind);
assert.equal(transformCaps(plan, { kind: 'planting', id: 'missing' }), null);
console.log('PASS transform caps for placed things');
"""

OPS = COMMON + r"""
// Origins match the old gizmo's centres (absolute fixtures: at + 0).
nearAll(transformCaps(plan, light(1)).frame.origin, [1, 2, 8], 'point origin');
nearAll(transformCaps(plan, { kind: 'planting', id: 'tree' }).frame.origin, [30, 30, 0], 'tree origin');

let op = transformOperation(plan, light(1), { move: [1, 2, .5] });
assert.equal(op.op, 'update_light_fixture'); assert.equal(op.entity_id, 'light.a'); assert.equal(op.id, F(1));
nearAll(op.change.at, [2, 4, 8.5], 'point at');

op = transformOperation(plan, light(2), { move: [0, 3, 1] });
nearAll(op.change.at, [0, 3, 9], 'spot at'); nearAll(op.change.aim, [10, 3, 1], 'spot aim follows');

op = transformOperation(plan, light(3), { rotate: { axis: 'x', deg: 30 } });
nearAll(op.change.mount_normal, [0, -.5, Math.sqrt(3) / 2], 'model tilt about x');
op = transformOperation(plan, light(3), { rotate: { axis: 'z', deg: 45 } });
near(op.change.rotation_deg, 45, 'model yaw');
op = transformOperation(plan, light(3), { scale: { axis: 'uniform', factor: 2 } });
near(op.change.scale, 2, 'model lamp scale');

op = transformOperation(plan, light(4), { move: [0, 2, -1] });
nearAll(op.change.path[0], [0, 2, 8], 'line start'); nearAll(op.change.path[1], [10, 2, 8], 'line end');
op = transformOperation(plan, light(4), { rotate: { axis: 'z', deg: 90 } });
nearAll(op.change.path[0], [5, -5, 9], 'line turns about its centre'); nearAll(op.change.path[1], [5, 5, 9], 'line end turned');

op = transformOperation(plan, light(5), { scale: { axis: 'x', factor: 2 } });
nearAll(op.change.size_ft, [4, 4], 'area width');

op = transformOperation(plan, { kind: 'effect_fixture', id: F(6) }, { move: [0, 0, 2] });
assert.equal(op.op, 'update_effect_fixture'); nearAll(op.change.at, [12, 12, 2], 'effect lifted');

op = transformOperation(plan, { kind: 'device', id: 'dev1', building: 'b' }, { move: [0, 0, 1.5] });
assert.equal(op.op, 'place_device'); assert.equal(op.device, 'sensor.motion'); near(op.offset, 6.5, 'device lifted');

op = transformOperation(plan, { kind: 'item', id: 'chair', building: 'b' }, { move: [0, 0, 1] });
assert.deepEqual(op, { op: 'set_object', building: 'b', id: 'chair', properties: { elevation: 1 } });
op = transformOperation(plan, { kind: 'item', id: 'chair', building: 'b' }, { move: [2, 0, 1] });
assert.equal(op.op, 'batch'); assert.deepEqual(op.ops.map(o => o.op).sort(), ['move_hosted', 'set_object']);
op = transformOperation(plan, { kind: 'item', id: 'chair', building: 'b' }, { scale: { axis: 'z', factor: 2 } });
assert.deepEqual(op.properties.scale_axes, [1, 2, 1]);
op = transformOperation(plan, { kind: 'item', id: 'chair', building: 'b' }, { rotate: { axis: 'z', deg: 20 } });
near(op.properties.rotation, 30, 'item yaw');

op = transformOperation(plan, { kind: 'planting', id: 'tree' }, { move: [3, 0, 0] });
assert.equal(op.op, 'move_site_item'); assert.deepEqual(op.at, [33, 30]);
op = transformOperation(plan, { kind: 'planting', id: 'tree' }, { move: [0, 0, 2] });
assert.equal(op.op, 'set_object'); assert.equal(op.list, 'planting'); assert.equal(op.properties.elevation, 2);

assert.equal(transformOperation(plan, light(1), { move: [0, 0, 0] }), null);
assert.equal(transformOperation(plan, { kind: 'item', id: 'chair', building: 'b' }, { scale: { axis: 'uniform', factor: 1 } }), null);
console.log('PASS transform operations for placed things');
"""

if __name__ == '__main__':
    only = sys.argv[1] if len(sys.argv) > 1 else None
    for name, driver in (('caps', CAPS), ('ops', OPS)):
        if only and only != name:
            continue
        code, output = run_node(PRELUDE + driver, {'root': ROOT.as_posix()})
        print(output)
        assert code == 0, output
