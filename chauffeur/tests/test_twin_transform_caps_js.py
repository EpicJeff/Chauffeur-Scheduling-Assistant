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
  area: [light(5), 'mx my mz rz sx sy'], effect: [{ kind: 'effect_fixture', id: F(6) }, 'mx my mz'],
  device: [{ kind: 'device', id: 'dev1', building: 'b' }, 'mx my mz rz'],
  hostedDevice: [{ kind: 'item', id: 'cam', building: 'b' }, 'mx my mz rz'],
  item: [{ kind: 'item', id: 'chair', building: 'b' }, 'mx my mz rz suniform sx sy sz'],
  planting: [{ kind: 'planting', id: 'tree' }, 'mx my mz rz suniform sx sy sz'],
  furniture: [{ kind: 'furniture', id: 'bench' }, 'mx my mz rx ry rz suniform sx sy sz'],
  bed: [{ kind: 'beds', id: 'bed' }, 'mx my mz rz sx sy'],
};
for (const [label, [ref, want]] of Object.entries(expect)) {
  const c = transformCaps(plan, ref); assert.ok(c, label); assert.equal(on(c), want, label);
}
assert.equal(transformCaps(plan, { kind: 'item', id: 'chair', building: 'b' }).frame.building, 'b');
assert.equal(transformCaps(plan, light(1)).frame.building, null);
assert.equal(transformCaps(plan, { kind: 'planting', id: 'missing' }), null);
console.log('PASS transform caps for placed things');
"""

LEGACY_YAW = COMMON + r"""
const {applyLocal} = await import(file('static/twin/editor/local_ops.js'));
for (const [kind, piece] of [
 ['item',{id:'legacy',host:{floor:'r',u:.5,v:.5},pitch:10,rotation:15,roll:-5}],
 ['anchor',{id:'legacy',kind:'switch',host:{floor:'r',u:.5,v:.5},pitch:10,rotation:15}],
 ['item',{id:'legacy',device:'camera.linked',position:[1,2,0],pitch:10,rotation:15}],
 ['anchor',{id:'legacy',kind:'switch',device:'sensor.linked',position:[1,2,0],pitch:10,rotation:15}]
]) {
 const p=structuredClone(plan);p.buildings[0][kind==='item'?'items':'anchors'].push(piece);
 const op=transformOperation(p,{kind,id:'legacy',building:'b'},{rotate:{axis:'z',deg:30}});
 assert.deepEqual(op,{op:'set_object',building:'b',id:'legacy',properties:{rotation:45}});
 const next=applyLocal(p,op).plan.buildings[0][kind==='item'?'items':'anchors'].find(q=>q.id==='legacy');
 assert.equal(next.rotation,45);assert.equal(next.pitch,10);assert.equal(next.roll,piece.roll);
}
console.log('PASS legacy hosted/linked yaw emits only rotation and previews');
"""

FREE_LEVEL = COMMON + r"""
const {applyLocal} = await import(file('static/twin/editor/local_ops.js'));
const b=plan.buildings[0];b.levels.push({id:'L2',elevation:10,ceiling:9});
for(const kind of ['item','anchor']) {
 b[kind==='item'?'items':'anchors'].push({id:'upper',level:'L2',position:[4,5],rotation:10});
 const result=applyLocal(plan,{op:'set_object',building:'b',id:'upper',properties:{rotation:30}});
 assert.equal(result.level,'L2','free '+kind+' preview targets upper level');
 assert.equal(result.building,'b');
 assert.deepEqual(result.touched,{[kind==='item'?'items':'anchors']:['upper']});
 assert.equal(b[kind==='item'?'items':'anchors'].at(-1).rotation,10,'input unchanged');
 b[kind==='item'?'items':'anchors'].pop();
}
console.log('PASS free upper-level item/anchor preview level');
"""

PARKING_CAPS = COMMON + r"""
plan.buildings[0].anchors.push({id:'parking',kind:'parking',level:'L',position:[1,2,0]});
const ref={kind:'anchor',id:'parking',building:'b'};
assert.deepEqual(transformCaps(plan,ref).rotate,{x:false,y:false,z:true});
for(const axis of ['x','y'])assert.throws(()=>transformOperation(plan,ref,{rotate:{axis,deg:20}}),/supported/);
assert.deepEqual(transformOperation(plan,ref,{rotate:{axis:'z',deg:20}}).properties,{rotation:20});
console.log('PASS free parking anchors stay yaw-only');
"""

TILT = COMMON + r"""
const T = await import('three');
const {applyLocal} = await import(file('static/twin/editor/local_ops.js'));
const {groupTransform, transformOperations} = await import(file('static/twin/editor/group_transform.js'));
const p = structuredClone(plan), b = p.buildings[0];
b.items.push({id:'free',asset:'chair',position:[2,3,4],pitch:0,rotation:0,roll:0});
b.anchors.push({id:'anchor',kind:'switch',position:[3,4,0]});
p.site.planting.push({id:'import',asset:'import-tree',at:[4,5]}, {id:'preset',preset:'oak',height:20,at:[8,9]});
const ref = (kind,id,building) => ({kind,id,...(building ? {building} : {})});
for (const [r,tilts] of [[ref('item','free','b'),true], [ref('anchor','anchor','b'),true],
 [ref('item','chair','b'),false], [ref('item','cam','b'),false], [ref('planting','import'),true],
 [ref('planting','preset'),true], [ref('furniture','bench'),true]]) {
 assert.deepEqual(transformCaps(p,r).rotate,{x:tilts,y:tilts,z:true},JSON.stringify(r));
}
b.anchors[0].host={floor:'r',u:.5,v:.5};
assert.deepEqual(transformCaps(p,ref('anchor','anchor','b')).rotate,{x:false,y:false,z:true});
delete b.anchors[0].host;
b.items.push({id:'free-device',device:'camera.free',position:[1,2,0]});
assert.deepEqual(transformCaps(p,ref('item','free-device','b')).rotate,{x:false,y:false,z:true});
const free=ref('item','free','b'), piece=b.items.find(q=>q.id==='free');
nearAll(transformCaps(p,free).frame.origin,[2,3,4],'free origin');
// Tiltable pieces expose pitch and roll (0 when absent) on frame; non-tiltable pieces omit them.
for (const [r, hasTilt] of [
  [free, true], [ref('anchor','anchor','b'), true], [ref('furniture','bench'), true],
  [ref('planting','import'), true], [ref('planting','preset'), true],
  [ref('item','chair','b'), false], [ref('item','cam','b'), false],
  [ref('item','free-device','b'), false], [ref('planting','tree'), false],
  [light(3), false], [light(5), false], [ref('beds','bed'), false],
]) {
  const f = transformCaps(p, r).frame;
  assert.equal('pitch' in f, hasTilt, `frame.pitch presence for ${JSON.stringify(r)}`);
  assert.equal('roll' in f, hasTilt, `frame.roll presence for ${JSON.stringify(r)}`);
  if (hasTilt) {
    assert.equal(f.pitch, 0, `default frame.pitch 0 for ${JSON.stringify(r)}`);
    assert.equal(f.roll, 0, `default frame.roll 0 for ${JSON.stringify(r)}`);
  }
}
const benchPiece = p.site.furniture.find(q => q.id === 'bench');
Object.assign(benchPiece, { pitch: 20, rotation: 25, roll: -12 });
const benchFrame = transformCaps(p, ref('furniture', 'bench')).frame;
near(benchFrame.yaw, 25, 'tilted bench frame.yaw');
near(benchFrame.pitch, 20, 'tilted bench frame.pitch');
near(benchFrame.roll, -12, 'tilted bench frame.roll');
const quaternion = q => new T.Quaternion().setFromEuler(new T.Euler(
 (q.pitch||0)*Math.PI/180,(q.rotation||0)*Math.PI/180,(q.roll||0)*Math.PI/180,'YXZ'));
const equalOrientation = (actual,expected,label) => {
 // Compare rotated basis vectors, avoiding Euler ambiguity and quaternion sign.
 for(const v of [[1,0,0],[0,1,0],[0,0,1]]) {
  const a=new T.Vector3(...v).applyQuaternion(actual), e=new T.Vector3(...v).applyQuaternion(expected);
  assert.ok(a.distanceTo(e)<5e-8,label+': '+a.distanceTo(e));
 }
};
const expected = (q,deg,about) => new T.Quaternion().setFromAxisAngle(
 new T.Vector3(about[0],about[2],-about[1]).normalize(),deg*Math.PI/180).multiply(quaternion(q));
// Local Z rotation with explicit `about` (piece's local up) on a tilted bench turns about local up,
// changing pitch/roll/rotation while preserving the model up vector.
{
  const qBench = quaternion(benchPiece);
  const upThree = new T.Vector3(0, 1, 0).applyQuaternion(qBench).normalize();
  const aboutLocalUp = [upThree.x, -upThree.z, upThree.y];
  const localZOp = transformOperation(p, ref('furniture', 'bench'), { rotate: { axis: 'z', deg: 35, about: aboutLocalUp } });
  assert.equal(localZOp.op, 'set_object');
  assert.deepEqual(Object.keys(localZOp.properties).sort(), ['pitch', 'roll', 'rotation']);
  equalOrientation(quaternion(localZOp.properties), expected(benchPiece, 35, aboutLocalUp), 'tilted bench local Z about local up');
  const upAfter = new T.Vector3(0, 1, 0).applyQuaternion(quaternion(localZOp.properties)).normalize();
  assert.ok(upAfter.distanceTo(upThree) < 5e-8, 'local Z preserves model up axis');
  assert.ok(Math.abs(localZOp.properties.pitch - benchPiece.pitch) > 1, 'local Z changes stored pitch on tilted bench');
  assert.ok(Math.abs(localZOp.properties.roll - benchPiece.roll) > 1, 'local Z changes stored roll on tilted bench');
  // Without `about`, Z stays about world up [0, 0, 1].
  const worldZOp = transformOperation(p, ref('furniture', 'bench'), { rotate: { axis: 'z', deg: 35 } });
  equalOrientation(quaternion(worldZOp.properties), expected(benchPiece, 35, [0, 0, 1]), 'tilted bench world Z without about');
}
Object.assign(benchPiece, { pitch: 0, rotation: 0, roll: 0 });
// Untilted bench without `about` emits rotation-only (unchanged); hosted item with `about` ignores it and stays yaw-only.
assert.deepEqual(transformOperation(p, ref('furniture', 'bench'), { rotate: { axis: 'z', deg: 20 } }).properties, { rotation: 20 });
assert.deepEqual(transformOperation(p, ref('item', 'chair', 'b'), { rotate: { axis: 'z', deg: 20, about: [0, 0.5, 0.866] } }).properties, { rotation: 30 });
let operation=transformOperation(p,free,{rotate:{axis:'x',deg:90}});
assert.equal(operation.op,'set_object'); assert.deepEqual(Object.keys(operation.properties).sort(),['pitch','roll','rotation']);
near(operation.properties.pitch,90,'X pitch');near(operation.properties.rotation,0,'unchanged yaw');
equalOrientation(quaternion(operation.properties),expected(piece,90,[1,0,0]),'X 90');
for(const [start,delta] of [
 [{rotation:30},{axis:'x',deg:20}], [{pitch:90,rotation:15,roll:27},{axis:'z',deg:30}],
 [{pitch:89.99999,rotation:25,roll:-31},{axis:'z',deg:30}],
 [{pitch:-90,rotation:15,roll:27},{axis:'y',deg:30}],
 [{pitch:18,rotation:71,roll:-22},{axis:'x',deg:20,about:[.6,.8,.25]}],
 [{pitch:25,rotation:312,roll:18},{axis:'y',deg:-40}],
 [{pitch:25,rotation:312,roll:18},{axis:'z',deg:53}]
]) {
 Object.assign(piece,{pitch:0,rotation:0,roll:0},start);
 const before=structuredClone(p), operation=transformOperation(p,free,{rotate:delta});
 const about=delta.axis==='z'?[0,0,1]:delta.about || (delta.axis==='x'?[1,0,0]:[0,1,0]);
 equalOrientation(quaternion(operation.properties),expected(piece,delta.deg,about),'composed '+JSON.stringify(start));
 assert.deepEqual(p,before,'pure operation');
 const next=applyLocal(p,operation).plan.buildings[0].items.find(q=>q.id==='free');
 equalOrientation(quaternion(next),expected(piece,delta.deg,about),'local preview');
 for(const [field,value] of Object.entries(operation.properties)) {
  assert.ok(field==='rotation'?value>=0&&value<360:value>-180&&value<=180,'wrapped '+field);
  near(value*1e6,Math.round(value*1e6),'six decimal places');
 }
}
for(const deg of [0,360,-720,1e-10]) assert.equal(transformOperation(p,free,{rotate:{axis:'x',deg}}),null,'no change '+deg);
assert.throws(()=>transformOperation(p,ref('item','chair','b'),{rotate:{axis:'x',deg:20}}),/supported/);
// A group yaw pre-multiplies world up: YXZ yaw addition is already equivalent,
// and must preserve the stored tilt fields verbatim (including a gimbal case).
for(const pitch of [25,90]) {
 const groupPlan=structuredClone(p), tilted=groupPlan.site.furniture[0];
 Object.assign(tilted,{pitch,rotation:42,roll:-17});
 const ops=transformOperations(groupTransform(groupPlan,[ref('furniture','bench'),ref('planting','import')],'rotate'),{angle:37});
 const next=applyLocal(groupPlan,{op:'batch',ops}).plan.site.furniture[0];
 assert.equal(next.pitch,tilted.pitch);assert.equal(next.roll,tilted.roll);
 equalOrientation(quaternion(next),expected(tilted,37,[0,0,1]),'group world yaw');
}
console.log('PASS free/hosted caps, quaternion tilt, gimbal lock, plan axes, local preview, no-ops and group yaw');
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
op = transformOperation(plan, light(3), { rotate: { axis: 'x', deg: 30, about: [1, 0, 0] } });
nearAll(op.change.mount_normal, [0, -.5, Math.sqrt(3) / 2], 'model tilt about [1,0,0] matches x');
const tiltY = transformOperation(plan, light(3), { rotate: { axis: 'y', deg: 30 } });
nearAll(tiltY.change.mount_normal, [.5, 0, Math.sqrt(3) / 2], 'model tilt about y');
op = transformOperation(plan, light(3), { rotate: { axis: 'y', deg: 30, about: [0, 1, 0] } });
nearAll(op.change.mount_normal, tiltY.change.mount_normal, 'model tilt about [0,1,0] matches y');
// Tilt about a 30-degree heading axis (Rodrigues, right-handed).
const h30 = [Math.cos(Math.PI / 6), Math.sin(Math.PI / 6), 0];
op = transformOperation(plan, light(3), { rotate: { axis: 'x', deg: 30, about: h30 } });
nearAll(op.change.mount_normal, [.25, -Math.sqrt(3) / 4, Math.sqrt(3) / 2], 'model tilt about 30 deg heading');
// Non-zero component along about is preserved by Rodrigues.
const tiltedPlan = structuredClone(plan);
tiltedPlan.light_fixtures['light.a'][2].mount_normal = [Math.cos(Math.PI / 6), Math.sin(Math.PI / 6), 0];
assert.equal(transformOperation(tiltedPlan, light(3), { rotate: { axis: 'x', deg: 45, about: h30 } }), null, 'rotating normal about itself is a no-op');
// Zero or malformed about throws.
for (const bad of [[0, 0, 0], [0, 0], 'x', null, [NaN, 0, 0], [Infinity, 0, 0]]) {
  assert.throws(() => transformOperation(plan, light(3), { rotate: { axis: 'x', deg: 30, about: bad } }), /axis/i, `bad about ${JSON.stringify(bad)}`);
}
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
const sidewaysPlan = structuredClone(plan);
sidewaysPlan.light_fixtures['light.a'][4].facing = [0, 1, 0];
sidewaysPlan.light_fixtures['light.a'][4].rotation_deg = 30;
op = transformOperation(sidewaysPlan, light(5), { rotate: { axis: 'z', deg: -30 } });
near(op.change.rotation_deg, 0, 'sideways area rotate updates rotation_deg');
assert.equal('facing' in op.change, false, 'sideways area rotate preserves array facing');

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

// Hostless (free) building items and anchors refuse horizontal moves with a plain Error (never TypeError),
// while pure vertical lift still updates elevation and hosted items still produce move_hosted.
{
  const rotated = structuredClone(plan);
  rotated.buildings[0].rotation = 30;
  rotated.buildings[0].items.push({ id: 'free-tilted', asset: 'chair', position: [6, 6, 0], rotation: 25, pitch: 20, roll: -12 });
  rotated.buildings[0].anchors.push({ id: 'free-anchor', kind: 'switch', position: [6, 6, 0], rotation: 25, pitch: 20, roll: -12 });
  for (const ref of [{ kind: 'item', id: 'free-tilted', building: 'b' }, { kind: 'anchor', id: 'free-anchor', building: 'b' }]) {
    for (const delta of [{ move: [2, 0, 0] }, { move: [0.5, -0.3, 1.8] }]) {
      assert.throws(() => transformOperation(rotated, ref, delta), err => {
        assert.ok(err instanceof Error && !(err instanceof TypeError), `plain Error (not TypeError) for ${ref.kind} ${JSON.stringify(delta)}: ${err}`);
        assert.match(err.message, /Choose a host surface before moving this piece sideways\./);
        return true;
      });
    }
    assert.deepEqual(transformOperation(rotated, ref, { move: [0, 0, 2] }),
      { op: 'set_object', building: 'b', id: ref.id, properties: { elevation: 2 } },
      `pure vertical lift commits elevation on free ${ref.kind}`);
  }
  const hostedMove = transformOperation(rotated, { kind: 'item', id: 'chair', building: 'b' }, { move: [2, 0, 0] });
  assert.equal(hostedMove.op, 'move_hosted', 'hosted item move still produces move_hosted');
  nearAll(hostedMove.host.at, [7, 5], 'hosted item horizontal move in rotated building');
}

op = transformOperation(plan, { kind: 'planting', id: 'tree' }, { move: [3, 0, 0] });
assert.equal(op.op, 'move_site_item'); assert.deepEqual(op.at, [33, 30]);
op = transformOperation(plan, { kind: 'planting', id: 'tree' }, { move: [0, 0, 2] });
assert.equal(op.op, 'set_object'); assert.equal(op.list, 'planting'); assert.equal(op.properties.elevation, 2);

assert.equal(transformOperation(plan, light(1), { move: [0, 0, 0] }), null);
assert.equal(transformOperation(plan, { kind: 'item', id: 'chair', building: 'b' }, { scale: { axis: 'uniform', factor: 1 } }), null);
console.log('PASS transform operations for placed things');
"""

STRUCTURE_COMMON = COMMON + r"""
const structure = structuredClone(plan), b = structure.buildings[0];
structure.units='ft'; structure.schema=3;
b.position=[40,-20]; b.rotation=30; b.base=2;
b.levels[0].outline=[[0,0],[20,0],[20,20],[0,20]];
b.joints=[[0,0],[20,0],[20,20],[0,20]].map((at,i)=>({id:'j'+i,level:'L',at}));
b.walls=b.joints.map((j,i)=>({id:i===0?'w':'w'+i,level:'L',joints:[j.id,b.joints[(i+1)%4].id],from:j.at,to:b.joints[(i+1)%4].at,thickness:.5,height:9}));
b.rooms[0].joints=b.joints.map(j=>j.id); b.rooms[0].floor_offset_ft=.5;
b.rooms.push({id:'porch',kind:'porch',level:'L',polygon:[[0,-8],[20,-8],[20,0],[0,0]],joints:['p0','p1','j1','j0'],floor_offset_ft:-.5});
b.joints.push({id:'p0',level:'L',at:[0,-8]},{id:'p1',level:'L',at:[20,-8]});
b.walls.push({id:'pw',kind:'separator',level:'L',joints:['p0','p1'],from:[0,-8],to:[20,-8]},
 {id:'pw1',kind:'separator',level:'L',joints:['p1','j1'],from:[20,-8],to:[20,0]},
 {id:'pw2',kind:'separator',level:'L',joints:['j0','p0'],from:[0,0],to:[0,-8]});
b.porches_detail=[{id:'porch',level:'L',floor:0,polygon:b.rooms[1].polygon,columns:[{at:[2,-7],size:.5}],stairs:[{at:[10,-8],width_ft:4,riser_in:7,tread_in:11,treads:true}]}];
b.porches=structuredClone(b.porches_detail);
b.openings=[{id:'door',kind:'door',wall:'w',at:5,width:3,sill:0,head:7},
 {id:'window',kind:'window',wall:'w1',at:10,width:3,sill:2,head:6}];
b.stairs=[{id:'stair',level:'L',from:[4,10],to:[16,10],width:3,rise_to:9,risers:15}];
b.roofs=['gable','hip','shed','flat'].map((kind,i)=>({id:kind,kind,level:'L',area:[[0,0],[20,0],[20,20],[0,20]],plate:9,overhang:1,pitch:kind==='flat'?0:4,ridge:'x',low_side:'y0',
 edges:['y0','x1','y1','x0'].map(side=>({setting:kind==='flat'?'level':kind==='gable'&&side[0]==='x'?'gable':'sloped',pitch:kind==='flat'?0:4}))}));
b.roofs.push({...structuredClone(b.roofs[1]),id:'corner',area:[[0,0],[20,0],[20,10],[10,10],[10,20],[0,20]],edges:Array.from({length:6},()=>({setting:'sloped',pitch:4}))});
b.openings.push({id:'gable-window',kind:'window',gable:{roof:'gable',edge:1},at:10,width:3,sill:1,head:3});
const sr=(kind,id=kind)=>({kind,id,building:'b'});
"""

STRUCTURE = STRUCTURE_COMMON + r"""
const axes=c=>[...Object.keys(c.move).filter(a=>c.move[a]).map(a=>'m'+a),...Object.keys(c.rotate).filter(a=>c.rotate[a]).map(a=>'r'+a),...Object.keys(c.scale).filter(a=>c.scale[a]).map(a=>'s'+a)].join(' ');
for (const [kind,id,want] of [
 ['building','b','mx my mz rz'],['room','r','mx my mz'],['room','porch','mx my mz'],['porch','porch','mx my mz'],
 ['wall','w','my'],['opening','door','mx mz sx'],['opening','window','mx mz sx'],
 ['opening','gable-window','mx mz sx'],
 ...['gable','hip','shed','flat','corner'].map(id=>['roof',id,'mx my mz']),
 ['porch_post','post:porch:0','mx my'],['porch_stair','pstair:porch:0','mx my'],['stair','stair','mx my rz']]) {
 const c=transformCaps(structure,sr(kind,id));assert.ok(c,kind+id);assert.equal(axes(c),want,kind+id);
 assert.equal(c.frame.building,kind==='building'?null:'b');
}
nearAll(transformCaps(structure,sr('room','r')).frame.origin,[10,10,.5],'room centre');
nearAll(transformCaps(structure,sr('room','porch')).frame.origin,[10,-4,-.5],'porch centre');
nearAll(transformCaps(structure,sr('wall','w')).frame.origin,[10,0,0],'wall handle');
nearAll(transformCaps(structure,sr('opening','door')).frame.origin,[5,0,4],'door centre includes floor reference');
nearAll(transformCaps(structure,sr('opening','gable-window')).frame.origin,[20,10,11],'gable opening centre');
nearAll(transformCaps(structure,sr('roof','gable')).frame.origin,[10,10,9],'roof centre');
nearAll(transformCaps(structure,sr('porch_post','post:porch:0')).frame.origin,[2,-7,-.5],'post centre');
nearAll(transformCaps(structure,sr('porch_stair','pstair:porch:0')).frame.origin,[10,-8,-.5],'porch stair handle');
nearAll(transformCaps(structure,sr('stair')).frame.origin,[10,10,4.5],'stair centre');
near(transformCaps(structure,sr('opening','window')).frame.yaw,90,'wall heading');
near(transformCaps(structure,sr('stair')).frame.yaw,0,'stair heading');
const rotatedRoof=structuredClone(structure);rotatedRoof.buildings[0].roofs[0].roof_frame={origin:[0,0],angle:Math.PI/2};
nearAll(transformCaps(rotatedRoof,sr('roof','gable')).frame.origin,[-10,10,9],'rotated roof centre');
near(transformCaps(rotatedRoof,sr('roof','gable')).frame.yaw,90,'roof local heading');
const ghost=structuredClone(structure);ghost.buildings[0].rooms[1].state='ghost';
assert.equal(transformCaps(ghost,sr('porch_post','post:porch:0')),null);
assert.equal(transformCaps(ghost,sr('porch_stair','pstair:porch:0')),null);
for(const [list,id,kind] of [['rooms','porch','porch_post'],['rooms','porch','porch_stair'],['roofs','gable','roof'],['rooms','r','room'],['stairs','stair','stair']]){
 const proposal=structuredClone(structure);proposal.buildings[0][list].find(p=>p.id===id).state='proposal';
 const target=kind==='porch_post'?'post:porch:0':kind==='porch_stair'?'pstair:porch:0':id;
 assert.equal(transformCaps(proposal,sr(kind,target)),null,'proposal '+kind);
}
console.log('PASS structure transform caps and origins');
"""

BATH_COPY = COMMON + r'''
const b=plan.buildings[0];b.runs=[{id:'run:0',kind:'bath_floor',host:{floor:'r'},at:[10,10],elements:[{type:'freestanding_tub'}]}];
const ref={kind:'run',pieceId:'run:0',buildingId:'b'};
assert.throws(()=>transformOperation(plan,ref,{move:[0,0,1]}),/Move the tub on its room floor/);
assert.throws(()=>transformOperation(plan,ref,{rotate:{axis:'x',deg:30}}),/Turn the tub about its vertical axis/);
assert.throws(()=>transformOperation(plan,ref,{scale:{axis:'x',factor:2}}),/Change tub widths in its card/);
console.log('PASS tub transform language');
'''

if __name__ == '__main__':
    only = sys.argv[1] if len(sys.argv) > 1 else None
    for name, driver in (('caps', CAPS), ('ops', OPS), ('structure', STRUCTURE), ('tilt', TILT),
                         ('legacy_yaw', LEGACY_YAW), ('parking', PARKING_CAPS), ('free_level', FREE_LEVEL), ('bath_copy', BATH_COPY)):
        if only and only != name:
            continue
        code, output = run_node(PRELUDE + driver, {'root': ROOT.as_posix()})
        print(output)
        assert code == 0, output
