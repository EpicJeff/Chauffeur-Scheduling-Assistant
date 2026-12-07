"""Unit tests for static/twin/editor/porch_snap.js through Node."""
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
const { porchRect, porchTurnsCorner, porchHost, porchRoofReason, porchShedLegs } = await import(file('static/twin/editor/porch_snap.js'));

function twoRooms() {
  const joints = [
    { id: 'j1', at: [0, 0] },
    { id: 'jm0', at: [12, 0] },
    { id: 'j2', at: [20, 0] },
    { id: 'j3', at: [20, 10] },
    { id: 'jm1', at: [12, 10] },
    { id: 'j4', at: [0, 10] },
  ];
  const walls = [
    { id: 's1', from: [0, 0], to: [12, 0], exterior: true, kind: 'solid', state: 'settled' },
    { id: 's2', from: [12, 0], to: [20, 0], exterior: true, kind: 'solid', state: 'settled' },
    { id: 'e', from: [20, 0], to: [20, 10], exterior: true, kind: 'solid', state: 'settled' },
    { id: 'n1', from: [20, 10], to: [12, 10], exterior: true, kind: 'solid', state: 'settled' },
    { id: 'n2', from: [12, 10], to: [0, 10], exterior: true, kind: 'solid', state: 'settled' },
    { id: 'w', from: [0, 10], to: [0, 0], exterior: true, kind: 'solid', state: 'settled' },
    { id: 'mid', from: [12, 0], to: [12, 10], exterior: false, kind: 'solid', state: 'settled' },
  ];
  const rooms = [
    { id: 'kitchen', kind: 'room', state: 'settled', polygon: [[0, 0], [12, 0], [12, 10], [0, 10]] },
    { id: 'dining', kind: 'room', state: 'settled', polygon: [[12, 0], [20, 0], [20, 10], [12, 10]] },
  ];
  return { walls, joints, rooms };
}

function withEastWing(wingX0 = 20, wingX1 = 26) {
  const floor = twoRooms();
  floor.joints.push(
    { id: 'w1', at: [wingX0, -8] },
    { id: 'w2', at: [wingX1, -8] },
    { id: 'w3', at: [wingX1, 10] },
  );
  if (wingX0 !== 20) {
    floor.joints.push(
      { id: 'w0', at: [wingX0, 0] },
      { id: 'w4', at: [wingX0, 10] },
    );
  }
  floor.walls.push(
    { id: 'wing-w', from: [wingX0, 0], to: [wingX0, -8], exterior: true, kind: 'solid', state: 'settled' },
    { id: 'wing-s', from: [wingX0, -8], to: [wingX1, -8], exterior: true, kind: 'solid', state: 'settled' },
    { id: 'wing-e', from: [wingX1, -8], to: [wingX1, 10], exterior: true, kind: 'solid', state: 'settled' },
    { id: 'wing-n', from: [wingX1, 10], to: [wingX0, 10], exterior: true, kind: 'solid', state: 'settled' },
  );
  floor.rooms.push({
    id: 'wing', kind: 'room', state: 'settled',
    polygon: [[wingX0, -8], [wingX1, -8], [wingX1, 10], [wingX0, 10]],
  });
  return floor;
}

function bounds(polygon) {
  const xs = polygon.map(p => p[0]), ys = polygon.map(p => p[1]);
  return [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
}

function assertRect(result, [x0, x1, y0, y1], host) {
  assert.ok(result && result.polygon && !result.reason, `expected polygon, got ${JSON.stringify(result)}`);
  assert.equal(result.polygon.length, 4, `expected 4 corners: ${JSON.stringify(result.polygon)}`);
  assert.deepEqual(bounds(result.polygon), [x0, x1, y0, y1], `bounds mismatch: ${JSON.stringify(result.polygon)}`);
  if (host !== undefined) assert.equal(result.host, host);
  // Ensure clean coordinates (no -0 or float dust).
  for (const [x, y] of result.polygon) {
    assert.ok(!Object.is(x, -0) && !Object.is(y, -0), `unexpected -0 in ${JSON.stringify(result.polygon)}`);
  }
}

// 1. Press (4, 0.3), drag (9, -6): x 4..9, y 0..-6, host is south wall s1.
{
  const r = porchRect(twoRooms(), [4, 0.3], [9, -6]);
  assertRect(r, [4, 9, -6, 0], 's1');
  console.log('  ok case 1: press near south wall snaps to wall and sets host');
}

// 2. Press (4, 0), drag (9, +6) (into the house): folds outward to y 0..-6.
{
  const r = porchRect(twoRooms(), [4, 0], [9, 6]);
  assertRect(r, [4, 9, -6, 0], 's1');
  console.log('  ok case 2: inward drag folds outward');
}

// 3. Press (4, 0), drag (11.4, -6): x snaps to 12.
{
  const r = porchRect(twoRooms(), [4, 0], [11.4, -6]);
  assertRect(r, [4, 12, -6, 0], 's1');
  console.log('  ok case 3: corner within 1 ft of house joint snaps to x=12');
}

// 4. Press (4, 0), drag (25, -6): runs past the corner to x 25 (allowed).
{
  const r = porchRect(twoRooms(), [4, 0], [25, -6]);
  assertRect(r, [4, 25, -6, 0], 's1');
  console.log('  ok case 4: wrap past house corner stays allowed');
}

// 5. L case: east wing x 20..26, y -8..10. Press (14, 0), drag (24, -6): clamps at x=20.
{
  const r = porchRect(withEastWing(20), [14, 0], [24, -6]);
  assertRect(r, [14, 20, -6, 0], 's2');
  console.log('  ok case 5: inside corner L-wing clamps span at x=20');
}

// Conflicting snap targets inside the wing must not prevent its outside clamp.
{
  const floor = withEastWing(20, 30);
  for (const [id, from, to] of [
    ['partition-a', [25, 0], [25, 10]],
    ['partition-b', [24.4, -6], [24.4, -8]],
  ]) {
    floor.joints.push({id:`${id}-a`, at:from}, {id:`${id}-b`, at:to});
    floor.walls.push({id, from, to, exterior:false, kind:'solid', state:'settled'});
  }
  for (const x of [23, 24.5, 26.5]) {
    const result = porchRect(floor, [14, 0], [x, -6]);
    assertRect(result, [14, 20, -6, 0], 's2');
    assert.deepEqual(result.polygon, [[14,0],[20,0],[20,-6],[14,-6]]);
    console.log(`  ok offset partitions inside wing do not block clamping drag x=${x}`);
  }
}

// 6. Press (4, 0), drag (6, -6): drawn smaller than 4x4.
{
  const r = porchRect(twoRooms(), [4, 0], [6, -6]);
  assert.equal(r.reason, 'A porch needs at least 4 by 4 feet.');
  assert.deepEqual(r.preview, [[4,0],[6,0],[6,-6],[4,-6]]);
  console.log('  ok case 6: drawn under 4x4 gives size reason');
}

// 7. Wing moved to x 17..26, press at (15, 0), drag (24, -6): clamped-small reason.
{
  const r = porchRect(withEastWing(17), [15, 0], [24, -6]);
  assert.equal(r.reason, 'Leave at least 4 ft of porch here, or end the drag at the wall.');
  console.log('  ok case 7: clamped under 4x4 gives clamped-small reason');
}

// 8. An open-ground rectangle that never contacts a wall still refuses.
{
  const r = porchRect(twoRooms(), [40, -30], [48, -36]);
  assert.equal(r.reason, 'Draw the porch against an outside wall.');
  console.log('  ok case 8: press away from outside wall gives outside-wall reason');
}

// A room cuts a notch instead of shrinking either extent of the drag.
{
  const floor=twoRooms();
  floor.rooms.push({id:'shed',state:'settled',polygon:[[8,-12],[14,-12],[14,-5],[8,-5]]});
  const r=porchRect(floor,[4,0],[12,-10]);
  assert.deepEqual(r.polygon,[[4,0],[12,0],[12,-5],[8,-5],[8,-10],[4,-10]]);
  assert.equal(r.polygon.length,6);
  console.log('  ok rectangular drag keeps its clipped L outline');
}

// Extra: Ghost and proposal rooms are ignored during clamping; separator/ghost walls are not hosts.
{
  const floor = twoRooms();
  floor.rooms.push(
    { id: 'ghost-wing', kind: 'room', state: 'ghost', polygon: [[8, -8], [14, -8], [14, 0], [8, 0]] },
    { id: 'prop-wing', kind: 'room', state: 'proposal', polygon: [[8, -8], [14, -8], [14, 0], [8, 0]] },
  );
  const r = porchRect(floor, [4, 0], [12, -6]);
  assertRect(r, [4, 12, -6, 0], 's1');

  const sepOnly = {
    walls: [
      { id: 'sep', from: [0, 0], to: [12, 0], exterior: true, kind: 'separator', state: 'settled' },
      { id: 'gh', from: [0, 0], to: [12, 0], exterior: true, kind: 'solid', state: 'ghost' },
    ],
    joints: [{ at: [0, 0] }, { at: [12, 0] }],
    rooms: [],
  };
  assert.deepEqual(porchRect(sepOnly, [4, 0], [10, -6]), { reason: 'Draw the porch against an outside wall.' });
  console.log('  ok ghost/proposal rooms and ghost/separator walls ignored');
}

// Extra: Vertical exterior wall (west wall x=0) folds inward drag outward (x<0) and snaps to corner y=10.
{
  const r = porchRect(twoRooms(), [0, 2], [6, 9.4]);
  assertRect(r, [-6, 0, 2, 10], 'w');
  console.log('  ok vertical wall folds inward drag outward and snaps to corner');
}

// Extra: Concave single L-shaped room touching y=0 and extending south clamps cleanly.
{
  const floor = {
    joints: [
      { at: [0, 0] }, { at: [12, 0] }, { at: [12, -8] },
      { at: [20, -8] }, { at: [20, 10] }, { at: [0, 10] },
    ],
    walls: [
      { id: 's1', from: [0, 0], to: [12, 0], exterior: true, kind: 'solid', state: 'settled' },
      { id: 'wing-w', from: [12, 0], to: [12, -8], exterior: true, kind: 'solid', state: 'settled' },
      { id: 'wing-s', from: [12, -8], to: [20, -8], exterior: true, kind: 'solid', state: 'settled' },
      { id: 'e', from: [20, -8], to: [20, 10], exterior: true, kind: 'solid', state: 'settled' },
      { id: 'n', from: [20, 10], to: [0, 10], exterior: true, kind: 'solid', state: 'settled' },
      { id: 'w', from: [0, 10], to: [0, 0], exterior: true, kind: 'solid', state: 'settled' },
    ],
    rooms: [
      {
        id: 'l-room', kind: 'room', state: 'settled',
        polygon: [[0, 10], [0, 0], [12, 0], [12, -8], [20, -8], [20, 10]],
      },
    ],
  };
  const r = porchRect(floor, [4, 0], [16, -6]);
  assertRect(r, [4, 12, -6, 0], 's1');
  console.log('  ok concave L-shaped single room clamps span without false boundary hits');
}

// Extra: Dragging left (-u direction) into a west wing clamps at the wing's east edge.
{
  const floor = twoRooms();
  floor.joints.push({ at: [-6, -8] }, { at: [0, -8] }, { at: [-6, 10] });
  floor.walls.push(
    { id: 'ww-e', from: [0, 0], to: [0, -8], exterior: true, kind: 'solid', state: 'settled' },
    { id: 'ww-s', from: [0, -8], to: [-6, -8], exterior: true, kind: 'solid', state: 'settled' },
    { id: 'ww-w', from: [-6, -8], to: [-6, 10], exterior: true, kind: 'solid', state: 'settled' },
    { id: 'ww-n', from: [-6, 10], to: [0, 10], exterior: true, kind: 'solid', state: 'settled' },
  );
  floor.rooms.push({
    id: 'west-wing', kind: 'room', state: 'settled',
    polygon: [[-6, -8], [0, -8], [0, 10], [-6, 10]],
  });
  const r = porchRect(floor, [8, 0], [-4, -6]);
  assertRect(r, [0, 8, -6, 0], 's1');
  console.log('  ok leftward drag into west wing clamps at x=0');
}

// Far-corner targets must move their shared axis even when the host end is on a wall.
for (const scenario of ['joint', 'wall']) {
  const floor = twoRooms();
  const [a, b] = scenario === 'joint' ? [[3.3, -6.6], [0, -10]] : [[10.5, -2], [10.5, -12]];
  floor.joints.push({at:a}, {at:b});
  floor.walls.push({id:'garden', from:a, to:b, state:'settled'});
  const result = porchRect(floor, [4, 0], [10, -6], {roof:'none'});
  assertRect(result, scenario === 'joint' ? [3.3, 10, -6.6, 0] : [4, 10.5, -6, 0], 's1');
  const {snapPorchCorners} = await import(file('static/twin/editor/porch_snap.js'));
  assert.deepEqual(snapPorchCorners(floor.walls, floor.joints.map(j=>j.at), result.polygon), result.polygon);
  console.log(`  ok ${scenario} far-corner snap is a fixed point`);
}

{
  const floor = twoRooms();
  floor.joints.push({at:[11.5,-6.6]}, {at:[0,-10]});
  floor.walls.push({id:'garden', from:[11.5,-6.6], to:[0,-10]});
  const result = porchRect(floor, [4,0], [11.4,-6], {roof:'none'});
  assert.equal(result.reason, 'A porch corner lands just off another corner or wall: end it on that corner or at least 1 ft away.');
  assert.ok(result.preview.every(p=>p[1]<=0), 'invalid preview stays folded outward');
  console.log('  ok conflicting targets give the honest snap reason after bounded passes');
}

{
  const floor = twoRooms();
  floor.joints.push({at:[9.5,-6.5], derived:true});
  assertRect(porchRect(floor, [4,0], [10,-6]), [4,10,-6,0], 's1');
  const result = porchRect(twoRooms(), [4,0], [6,6]);
  assert.equal(result.reason, 'A porch needs at least 4 by 4 feet.');
  assert.deepEqual(result.preview, [[4,0],[6,0],[6,-6],[4,-6]]);
  console.log('  ok derived joints ignored and invalid inward drag previews folded rectangle');
}

{
  const floor = {walls:[{id:'angle', from:[0,0], to:[12,12], exterior:true}], joints:[], rooms:[]};
  for (const roof of ['shed', 'gable']) {
    assert.equal(porchRect(floor, [4,4], [14,2], {roof}).reason,
      'On an angled wall, choose None for the porch roof.');
  }
  assert.ok(porchRect(floor, [4,4], [14,2], {roof:'none'}).polygon);
  console.log('  ok angled host requires None for the roof');
}

function sameOutline(actual, expected) {
  return actual?.length===expected.length && [actual,[...actual].reverse()].some(poly=>
    poly.some((_,start)=>expected.every((p,i)=>p.every((v,j)=>Math.abs(v-poly[(start+i)%poly.length][j])<1e-9))));
}

// Open-ground rectangles use the building's local axes, either drag direction
// and room winding. Check outlines, including order, independently of start.
for(const c of config.ground) for(const reverseRoom of [false,true]) for(const reverseDrag of [false,true]) {
  const floor={rooms:[{kind:'room',polygon:reverseRoom?[...c.house].reverse():c.house,state:'settled'}],
    joints:c.house.map(at=>({at})), walls:c.house.map((from,i)=>({
      id:'cw'+i,from,to:c.house[(i+1)%c.house.length],exterior:true,kind:'solid',state:'settled'}))};
  const [press,drag]=reverseDrag?[c.drag,c.press]:[c.press,c.drag];
  // A reversed drag is an open-ground gesture only if its press is outside.
  if(reverseDrag && c.name==='open ground snaps to front') continue;
  const result=porchRect(floor,press,drag,{roof:c.roof||'none'});
  assert.equal(result.reason,c.reason,c.name+JSON.stringify(result));
  if(c.expected) assert.ok(sameOutline(result.polygon||result.preview,c.expected),c.name+JSON.stringify(result));
  if(c.legs) {
    const shed=porchShedLegs(result.polygon,floor.rooms,floor.walls);
    assert.equal(shed.reason,undefined,c.name);
    assert.equal(shed.legs.length,c.legs,c.name);
    assert.deepEqual(shed.legs.map(l=>l.rect).sort((a,b)=>a[0]-b[0]),[[4,-6,30,0],[24,-6,30,6]]);
  }
  console.log('  ok '+c.name+' room reversed='+reverseRoom+' drag reversed='+reverseDrag);
}
{
  assert.deepEqual(porchRect(twoRooms(),[4,5],[30,-6]),{reason:'Draw the porch against an outside wall.'});
  const floor=twoRooms();
  floor.rooms.push({kind:'porch',state:'settled',polygon:[[2,-8],[12,-8],[12,-2],[2,-2]]});
  assert.deepEqual(porchRect(floor,[4,-6],[30,6]),{reason:'Draw the porch against an outside wall.'});
  console.log('  ok presses inside settled rooms and porches retain the old refusal');
}

// Run the same invented clipping corpus independently through Node.
for(const c of config.clips) {
  const floor={rooms:[{polygon:c.house,state:'settled'}],
    joints:c.house.map(at=>({at})), walls:c.house.map((from,i)=>({
      id:'cw'+i,from,to:c.house[(i+1)%c.house.length],exterior:!c.non_exterior?.includes(i),kind:'solid',state:'settled'}))};
  const host=c.polygon&&porchHost(c.polygon,floor.walls,floor.rooms,c.roof);
  const r=c.polygon?{polygon:c.polygon,reason:porchRoofReason(c.polygon,host,floor.rooms,floor.walls,c.roof)}:porchRect(floor,c.press,c.drag,{roof:c.roof||'none'});
  if(c.reason) assert.equal(r.reason,c.reason,c.name);
  else {
    assert.equal(r.reason,undefined,c.name);
    assert.deepEqual(r.polygon,c.expected,c.name);
    const {isHouseSide,sideHandleEdges}=await import(file('static/twin/porch_stairs.js'));
    const room={kind:'porch',level:'L1',polygon:r.polygon,state:'settled'};
    const building={walls:floor.walls.map(w=>({...w,level:'L1'}))};
    const open=sideHandleEdges(building,room);
    for(let edge=0;edge<r.polygon.length;edge++) assert.equal(open.includes(edge),!isHouseSide(building,room,edge));
    if(c.name.startsWith('plain overhang')) assert.equal(open.length,4,'partly open back side keeps a handle');
    else assert.ok(open.length<r.polygon.length,'fully covered house contacts excluded');
  }
  console.log('  ok client clipping corpus '+c.name);
}

// A wall-pressed rectangle starts in front of the host. Corner-by-corner wraps also
// exercise the roof gate with points genuinely behind that infinite line.
for(const c of config.turns) {
  for(const reverseRoom of [false,true]) for(const reverseWall of [false,true]) {
    const rooms=[{polygon:reverseRoom?[...c.house].reverse():c.house}];
    const from=c.house[c.host],to=c.house[(c.host+1)%c.house.length];
    const host=reverseWall?{from:to,to:from}:{from,to};
    assert.equal(porchTurnsCorner(c.polygon,host,rooms),true,c.name);
  }
  console.log('  ok behind-host corner gate '+c.name);
}
for(const c of config.clips.filter(c=>!c.reason&&!c.polygon)) {
  const host={from:c.house[0],to:c.house[1]};
  assert.equal(porchTurnsCorner(c.expected,host,[{polygon:c.house}]),c.name==='outside corner',c.name);
}

{
  const house={kind:'room',polygon:[[0,0],[24,0],[24,10],[0,10]]};
  const porch={kind:'porch',polygon:[[2,0],[8,0],[8,-6],[2,-6]]};
  for(const rooms of [[house,porch],[porch,house]]) {
    assert.equal(porchTurnsCorner([[8,0],[16,0],[16,-6],[8,-6]],{from:[0,0],to:[24,0]},rooms),false);
  }
  for(const vertical of [false,true]) for(const reverse of [false,true]) {
    const rotate=p=>vertical?[-p[1],p[0]]:p;
    const room={kind:'room',polygon:house.polygon.map(rotate)};
    const poly=[[2,0],[6,0],[6,-6],[2,-6]].map(rotate);
    const [from,to]=(reverse?[[24,0],[0,0]]:[[0,0],[24,0]]).map(rotate);
    for(const [gap,turn] of [[0,false],[.5e-9,false],[2e-9,true]]) {
      const walls=[{from:rotate([0,0]),to:rotate([4,0])},{from:rotate([4+gap,0]),to:rotate([24,0])}];
      assert.equal(porchTurnsCorner(poly,{from,to},[room],walls),turn);
    }
  }
  console.log('  ok porch rooms never decide inward; host-line coverage merges wall intervals at EPS');
}
for(const c of config.coverage) {
  for(const vertical of [false,true]) {
    const rotate=p=>vertical?[-p[1],p[0]]:p;
    const room={kind:'room',polygon:[[0,0],[24,0],[24,10],[0,10]].map(rotate)};
    const [a,b]=c.edge;
    const polygon=[a,b,[b[0],-6],[a[0],-6]].map(rotate);
    const walls=c.walls.map(([from,to])=>({from:rotate(from),to:rotate(to)}));
    for(const reverse of [false,true]) {
      const [from,to]=(reverse?[[24,0],[0,0]]:[[0,0],[24,0]]).map(rotate);
      assert.equal(porchTurnsCorner(polygon,{from,to},[room],walls),c.turns,c.name);
    }
  }
  console.log('  ok host-line coverage '+c.name);
}
for(const c of config.corners) {
  const walls=c.house.map((from,i)=>({id:'cw'+i,from,to:c.house[(i+1)%c.house.length],exterior:true}));
  const rooms=[{kind:'room',polygon:c.house}];
  assert.equal(porchHost(c.polygon,walls,rooms,'none').id,'cw2',c.name);
  for(const roof of ['shed','gable']) assert.equal(porchHost(c.polygon,walls,rooms,roof).id,'cw0',c.name);
  console.log('  ok corner host choice '+c.name);
}
// Distance is measured in feet, independent of host length and winding.
for(const length of [8,80]) for(const vertical of [false,true]) {
  const rotate=p=>vertical?[-p[1],p[0]]:p;
  const house=[[0,0],[length,0],[length,10],[0,10]].map(rotate);
  for(const reverseWall of [false,true]) for(const reverseRoom of [false,true]) {
    const host=reverseWall?{from:house[1],to:house[0]}:{from:house[0],to:house[1]};
    const rooms=[{polygon:reverseRoom?[...house].reverse():house}];
    for(const [depth,turn] of [[0,false],[0.5e-9,false],[2e-9,true]]) {
      assert.equal(porchTurnsCorner([[2,-6],[6,-6],[6,depth],[2,depth]].map(rotate),host,rooms),turn);
    }
  }
}

assert.deepEqual(domErrors, []);
assert.deepEqual(escaped, []);
"""


if __name__ == '__main__':
    assert shutil.which('node'), 'Node is required'
    from twin_porch_clip_cases import cases, turn_cases, corner_cases, coverage_cases, open_ground_cases
    sys.exit(run(DRIVER, {'clips': cases(), 'ground': open_ground_cases(), 'turns': turn_cases(), 'corners': corner_cases(), 'coverage': coverage_cases()}, timeout=45))
