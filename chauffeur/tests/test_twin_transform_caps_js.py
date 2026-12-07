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
  furniture: [{ kind: 'furniture', id: 'bench' }, 'mx my mz rz suniform sx sy sz'],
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

if __name__ == '__main__':
    only = sys.argv[1] if len(sys.argv) > 1 else None
    for name, driver in (('caps', CAPS), ('ops', OPS), ('structure', STRUCTURE)):
        if only and only != name:
            continue
        code, output = run_node(PRELUDE + driver, {'root': ROOT.as_posix()})
        print(output)
        assert code == 0, output
