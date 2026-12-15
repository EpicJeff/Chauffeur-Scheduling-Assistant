"""Run the pure room-link geometry under Node, with invented plan fixtures."""
from pathlib import Path
import json
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r"""
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {performance} from 'node:perf_hooks';
const demoPlan = JSON.parse(readFileSync(0, 'utf8'));
const pathsURL='data:text/javascript;base64,'+readFileSync(new URL('./stair_path.js',pathToFileURL(process.argv[1]))).toString('base64');
const source=readFileSync(process.argv[1],'utf8').replace("'./stair_path.js'",JSON.stringify(pathsURL));
const {roomLinks, yardLinks, eyePoint, LINK_TUNING} = await import(
  'data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
let passed = 0, total = 0;
function check(name, fn) {
  total++;
  try { fn(); passed++; console.log('PASS ' + name); }
  catch (error) { console.error('FAIL ' + name, error); }
}
const close = (a, b) => {
  assert.equal(a.length, b.length);
  a.forEach((v, i) => b[i] === null ? assert.equal(v, null) :
    assert.ok(Math.abs(v - b[i]) < 1e-8, `${a} != ${b}`));
};
const rect = (x, y, w, h) => [[x,y],[x+w,y],[x+w,y+h],[x,y+h]];
const room = (id, level, polygon) => ({id, name: 'Room ' + id, level, polygon});
function fixture() {
  return {buildings: [{id:'b', position:[100,50], rotation:90,
    levels:[{id:'L1',elevation:0}],
    rooms:[room('B','L1',rect(10,0,10,10)),room('A','L1',rect(0,0,10,10))],
    walls:[{id:'w',level:'L1',from:[10,0],to:[10,10],kind:'solid',thickness:.33}],
    openings:[{id:'d',wall:'w',at:5,kind:'door'}, {id:'window',wall:'w',at:7,kind:'window'}]}]};
}
const lot = ([x,y]) => [100-y,50+x];
function outsideFixture() {
  const p=fixture(), b=p.buildings[0];
  b.rooms=b.rooms.filter(r=>r.id==='A');
  b.walls=[{id:'west',level:'L1',from:[0,0],to:[0,10],thickness:.33,exterior:true},
    {id:'north',level:'L1',from:[0,10],to:[10,10],thickness:.33,exterior:true}];
  b.openings=[{id:'out',wall:'west',at:5,kind:'door'},
    {id:'nowhere',wall:'north',at:5,kind:'passage'}];
  p.site={yard_rooms:[{id:'Y',name:'Garden',polygon:rect(90,40,10,10)}]};
  return p;
}
check('tuning is the frozen public contract',()=>{
  assert.deepEqual(LINK_TUNING,{insetFeet:2,probeFeet:1,snapFeet:3,poleStepFeet:.25});
  assert.ok(Object.isFrozen(LINK_TUNING));
});
check('rotated translated door and its reverse, with windows ignored',()=>{
  const p=fixture(), [a]=roomLinks(p,'b','A'), [b]=roomLinks(p,'b','B');
  assert.equal(roomLinks(p,'b','A').length,1); assert.equal(roomLinks(p,'b','B').length,1);
  assert.deepEqual(a.to,{building:'b',room:'B'}); assert.equal(a.kind,'door');
  assert.equal(a.label,'Room B'); assert.equal(a.level,'L1');
  close(a.at,lot([8,5])); close(a.dir,[0,1]);
  assert.equal(a.path.length,3);
  [[5,5],[10,5],[15,5]].forEach((v,i)=>close(a.path[i],[...lot(v),0]));
  assert.deepEqual(b.to,{building:'b',room:'A'}); close(b.at,lot([12,5])); close(b.dir,[0,-1]);
  b.path.forEach((v,i)=>close(v,a.path[2-i]));
  for (const kind of ['slider','passage']) {
    p.buildings[0].openings[0].kind=kind;
    assert.equal(roomLinks(p,'b','A')[0].kind,'door');
  }
});
check('only the longest separator per target, with zero separator thickness',()=>{
  const p=fixture(), b=p.buildings[0]; b.openings=[];
  b.walls=[{id:'short',level:'L1',kind:'separator',from:[10,0],to:[10,4]},
    {id:'long',level:'L1',kind:'separator',from:[10,4],to:[10,10],thickness:99}];
  const links=roomLinks(p,'b','A'); assert.equal(links.length,1);
  assert.equal(links[0].kind,'separator'); assert.equal(links[0].to.room,'B');
  close(links[0].at,lot([8,7])); close(links[0].dir,[0,1]);
  close(links[0].path[1],[...lot([10,7]),0]);
  b.walls.reverse(); assert.deepEqual(roomLinks(p,'b','A'),links);
});
function stairFixture() {
  return {buildings:[{id:'b',levels:[{id:'L1',elevation:0},{id:'L2',elevation:9}],
    rooms:[room('Low','L1',rect(0,0,10,10)),room('Other','L1',rect(30,0,10,10)),
      room('High','L2',[[10,0],[20,0],[20,10],[10,10],[10,6],[14,6],[14,2],[10,2]])],
    stairs:[{id:'s',level:'L1',to_level:'L2',from:[2,4],to:[14,4]}]}]};
}
function assertVoidLinks(p, buildingId, lowId, highId, voidId) {
  const up=roomLinks(p,buildingId,lowId).filter(l=>l.kind==='stair-up');
  assert.equal(up.length,1); assert.equal(up[0].to.room,highId);
  assert.deepEqual(up[0].path.map(p=>p[2]),[0,0,9,9]);
  const down=roomLinks(p,buildingId,highId).filter(l=>l.kind==='stair-down');
  assert.equal(down.length,1); assert.equal(down[0].to.room,lowId);
  assert.deepEqual(down[0].path,[...up[0].path].reverse());
  for (const r of p.buildings.find(b=>b.id===buildingId).rooms)
    assert.ok(roomLinks(p,buildingId,r.id).every(l=>l.to.room!==voidId),r.id);
  assert.ok(roomLinks(p,buildingId,voidId).some(l=>l.kind==='separator' && l.to.room===highId));
}
check('real flattened demo stairwell links pass the opening and never target its void',()=>{
  assertVoidLinks(demoPlan,demoPlan.buildings[0].id,'rm1','stairwell-upper','room-1');
});
check('inline stairwell void is excluded as a target but retains exits',()=>{
  const p=stairFixture(), b=p.buildings[0];
  b.rooms.push(room('0-void','L2',rect(2,2,12,4)));
  b.walls=[{id:'sep',level:'L2',kind:'separator',from:[14,2],to:[14,6]}];
  assertVoidLinks(p,'b','Low','High','0-void');
  close(roomLinks(p,'b','Low')[0].at,[2,4]);
  close(roomLinks(p,'b','High')[0].at,[14,4]);
  b.walls[0].kind='solid'; b.openings=[{id:'door',wall:'sep',at:2,kind:'door'}];
  assert.deepEqual(roomLinks(p,'b','High').map(l=>l.kind),['stair-down']);
  assert.ok(roomLinks(p,'b','0-void').some(l=>l.kind==='door' && l.to.room==='High'));
  // Exterior door belonging to the void: its yard back-link must be suppressed.
  b.walls.push({id:'west',level:'L2',from:[2,2],to:[2,6]});
  b.openings.push({id:'out',wall:'west',at:2,kind:'door'});
  p.site={yard_rooms:[{id:'Y',polygon:rect(-10,0,12,10)}]};
  assert.ok(roomLinks(p,'b','0-void').some(l=>l.kind==='outside'));
  assert.deepEqual(yardLinks(p,'Y'),[]);
  const noLanding=structuredClone(p);
  noLanding.buildings[0].rooms=noLanding.buildings[0].rooms.filter(r=>r.id!=='High');
  assert.deepEqual(roomLinks(noLanding,'b','Low'),[]); // Endpoint fallback finds only the void.
  // Ghost stairs cannot turn ordinary rooms into voids.
  b.stairs[0].state='ghost';
  assert.ok(roomLinks(p,'b','High').some(l=>l.kind==='door' && l.to.room==='0-void'));
  assert.equal(yardLinks(p,'Y')[0].to.room,'0-void');
});
check('a room another flight lands in is not a void; a void over another flight is',()=>{
  const p=stairFixture(), b=p.buildings[0];
  b.stairs.push({id:'lower',level:'L0',to_level:'L1',from:[2,4],to:[3,4]});
  assert.equal(roomLinks(p,'b','High').find(l=>l.kind==='stair-down').to.room,'Low');
  // This flight runs through Low and lands in Lip, so Low is its void.
  b.rooms.push(room('Lip','L1',rect(0,10,10,2)));
  b.stairs[1]={id:'lower',level:'L0',to_level:'L1',from:[5,3],to:[5,11]};
  assert.deepEqual(roomLinks(p,'b','High'),[]);
  assert.equal(roomLinks(p,'b','Low')[0].to.room,'High');
});
check('an upstairs room drawn over the whole flight is the landing, not a void',()=>{
  const p=stairFixture(), b=p.buildings[0];
  b.rooms=b.rooms.filter(r=>r.id!=='High'); b.rooms.push(room('High','L2',rect(0,0,20,10)));
  assert.equal(roomLinks(p,'b','Low').find(l=>l.kind==='stair-up').to.room,'High');
  assert.equal(roomLinks(p,'b','High').find(l=>l.kind==='stair-down').to.room,'Low');
});
check('stairs probe past both endpoints before using endpoint snap',()=>{
  const p=stairFixture(), b=p.buildings[0];
  b.rooms.push(room('0-low-overlap','L1',rect(2,2,12,4)));
  assert.equal(roomLinks(p,'b','Low')[0].to.room,'High');
  assert.equal(roomLinks(p,'b','High')[0].to.room,'Low');
  b.rooms.push(room('0-landing','L2',rect(15,2,5,4)));
  assert.equal(roomLinks(p,'b','Low')[0].to.room,'0-landing');
});
check('stairs find boundary heads, reverse direction and preserve elevations',()=>{
  const p=stairFixture(), [up]=roomLinks(p,'b','Low'), [down]=roomLinks(p,'b','High');
  assert.equal(roomLinks(p,'b','Low').length,1); assert.equal(roomLinks(p,'b','High').length,1);
  assert.equal(up.kind,'stair-up'); assert.equal(up.to.room,'High'); assert.equal(up.level,'L2');
  assert.deepEqual(up.path.map(v=>v[2]),[0,0,9,9]); close(up.at,[2,4]); close(up.dir,[1,0]);
  close(up.path[1],[2,4,0]); close(up.path[2],[14,4,9]);
  assert.equal(down.kind,'stair-down'); assert.equal(down.to.room,'Low'); assert.equal(down.level,'L1');
  close(down.at,[14,4]); close(down.dir,[-1,0]); assert.deepEqual(down.path,[...up.path].reverse());
  assert.deepEqual(roomLinks(p,'b','Other'),[]);
  p.buildings[0].rooms=p.buildings[0].rooms.filter(r=>r.id!=='High');
  assert.deepEqual(roomLinks(p,'b','Low'),[]);
});
check('stairs and outside doors rotate directions but keep heights relative to the building base',()=>{
  const p=stairFixture(), b=p.buildings[0];
  b.rotation=90; b.position=[100,50]; b.base=99;
  b.levels[0].elevation=2; b.levels[1].elevation=11;
  const [up]=roomLinks(p,'b','Low'), [down]=roomLinks(p,'b','High');
  close(up.at,lot([2,4])); close(up.dir,[0,1]);
  close(up.path[1],[...lot([2,4]),2]); close(up.path[2],[...lot([14,4]),11]);
  assert.deepEqual(up.path.map(p=>p[2]),[2,2,11,11]);
  down.path.forEach((v,i)=>close(v,up.path[3-i])); close(down.dir,[0,-1]);
  const outside=outsideFixture(); outside.buildings[0].base=99;
  outside.buildings[0].levels[0].elevation=7;
  assert.deepEqual(roomLinks(outside,'b','A')[0].path.map(p=>p[2]),[7,7,null]);
  assert.deepEqual(yardLinks(outside,'Y')[0].path.map(p=>p[2]),[null,7,7]);
});
check('stair snap uses nearest boundary within 3 feet; containment and id win ties',()=>{
  const p=stairFixture(), b=p.buildings[0];
  b.rooms=[b.rooms[0],room('Z','L2',rect(17,0,10,10)),room('A','L2',rect(17,0,10,10))];
  assert.equal(roomLinks(p,'b','Low')[0].to.room,'A');
  b.rooms.push(room('Near','L2',rect(16,0,10,10)));
  assert.equal(roomLinks(p,'b','Low')[0].to.room,'Near');
  b.rooms.push(room('Inside','L2',rect(13,0,1,10)));
  assert.equal(roomLinks(p,'b','Low')[0].to.room,'Inside');
  b.stairs[0].to=[14+5e-7,4]; // Counts as contained within the edge tolerance.
  assert.equal(roomLinks(p,'b','Low')[0].to.room,'Inside');
  b.rooms=b.rooms.slice(0,3); b.stairs[0].to=[13.9,4];
  assert.deepEqual(roomLinks(p,'b','Low'),[]);
});
check('transformed outside door and reverse yard link, with yard z null',()=>{
  const p=outsideFixture(), links=roomLinks(p,'b','A'), back=yardLinks(p,'Y');
  assert.equal(links.length,1); assert.equal(back.length,1);
  const [a]=links, [b]=back;
  assert.equal(a.kind,'outside'); assert.deepEqual(a.to,{building:null,room:'Y'});
  assert.equal(a.level,null); assert.equal(a.label,'Garden'); close(a.at,[95,52]); close(a.dir,[0,-1]);
  [[95,55,0],[95,50,0],[95,45,null]].forEach((v,i)=>close(a.path[i],v));
  assert.equal(b.kind,'outside'); assert.deepEqual(b.to,{building:'b',room:'A'});
  assert.equal(b.level,'L1'); assert.equal(b.label,'Room A'); close(b.at,[95,48]); close(b.dir,[0,1]);
  b.path.forEach((v,i)=>close(v,a.path[2-i]));
  delete p.site; assert.deepEqual(roomLinks(p,'b','A'),[]); assert.deepEqual(yardLinks(p,'Y'),[]);
});
check('yards use containment only and first id for overlapping polygons',()=>{
  const p=outsideFixture();
  p.site.yard_rooms.push({...p.site.yard_rooms[0],id:'A',name:undefined});
  assert.equal(roomLinks(p,'b','A')[0].to.room,'A');
  assert.equal(roomLinks(p,'b','A')[0].label,'A');
  assert.deepEqual(yardLinks(p,'Y'),[]); assert.equal(yardLinks(p,'A').length,1);
  p.site.yard_rooms=[{id:'Y',polygon:rect(90,40,10,8)}]; // Outside probe y=48.835, close but outside.
  assert.deepEqual(roomLinks(p,'b','A'),[]); assert.deepEqual(yardLinks(p,'Y'),[]);
});
// Independent boundary-distance and ray-crossing helpers for eye-point assertions.
function edgeDistance(p,a,b) {
  const dx=b[0]-a[0],dy=b[1]-a[1], l2=dx*dx+dy*dy;
  const t=l2?Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/l2)):0;
  return Math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy);
}
function inside(p,poly) {
  let yes=false;
  for(let i=0,j=poly.length-1;i<poly.length;j=i++) {
    const a=poly[i],b=poly[j];
    if((a[1]>p[1])!==(b[1]>p[1]) && p[0]<(b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1])+a[0]) yes=!yes;
  }
  return yes;
}
check('eye point uses the area centroid or the best quarter-foot interior grid point',()=>{
  close(eyePoint(rect(0,0,10,10)),[5,5]);
  close(eyePoint([[0,0],[12,0],[0,6]]),[4,2]);
  const poly=[[0,0],[12,0],[12,3],[3,3],[3,12],[0,12]], eye=eyePoint(poly);
  assert.ok(inside(eye,poly));
  const distance=p=>Math.min(...poly.map((v,i)=>edgeDistance(p,v,poly[(i+1)%poly.length])));
  assert.ok(distance(eye)>=1); close(eye,[1.75,1.75]);
  for(let y=0;y<=12;y+=.25) for(let x=0;x<=12;x+=.25)
    if(inside([x,y],poly)) assert.ok(distance([x,y])<=distance(eye)+1e-9);
  close(eyePoint([...poly].reverse()),eye);
  // A U shape has equally good points in both arms; the lowest y then x wins.
  close(eyePoint([[0,0],[10,0],[10,10],[7,10],[7,3],[3,3],[3,10],[0,10]]),[1.75,1.75]);
});
check('big concave U yard has an interior eye point clear of all edges',()=>{
  const poly=[[0,0],[200,0],[200,150],[170,150],[170,30],[30,30],[30,150],[0,150]];
  const centroid=[100,(200*150*75-140*120*90)/(200*150-140*120)];
  assert.ok(!inside(centroid,poly));
  const start=performance.now(), eye=eyePoint(poly), elapsed=performance.now()-start;
  console.log(`U-yard eyePoint: ${elapsed.toFixed(3)} ms`);
  assert.ok(inside(eye,poly));
  assert.ok(Math.min(...poly.map((v,i)=>edgeDistance(eye,v,poly[(i+1)%poly.length])))>=5);
  close(eyePoint([...poly].reverse()),eye);
});
check('eye point without any contained grid point falls back to the vertex average',()=>{
  const poly=[[0,0],[10,0],[10,10],[7,10],[7,3],[3,3],[3,10],[0,10]]
    .map(([x,y])=>[(x-y)*.01,(x+y)*.01]);
  const average=[0,1].map(axis=>poly.reduce((sum,p)=>sum+p[axis],0)/poly.length);
  close(eyePoint(poly),average);
});
check('walls missing either endpoint are ignored without throwing',()=>{
  for (const endpoint of ['from','to']) {
    const p=fixture(), b=p.buildings[0]; delete b.walls[0][endpoint];
    assert.deepEqual(roomLinks(p,'b','A'),[]);
    b.walls[0].kind='separator'; assert.deepEqual(roomLinks(p,'b','A'),[]);
    p.site={yard_rooms:[{id:'Y',polygon:rect(0,0,200,200)}]};
    assert.deepEqual(yardLinks(p,'Y'),[]);
  }
});
check('ghost pieces and missing polygons are ignored for every connection',()=>{
  for(const key of ['walls','openings','rooms']) {
    const p=fixture(); p.buildings[0][key].forEach(v=>v.state='ghost');
    assert.deepEqual(roomLinks(p,'b','A'),[]);
  }
  for(const polygon of [undefined,[],[[10,0],[20,0]]]) {
    const p=fixture(); p.buildings[0].rooms[0].polygon=polygon;
    assert.deepEqual(roomLinks(p,'b','A'),[]);
  }
  const p=stairFixture(); p.buildings[0].stairs[0].state='ghost';
  assert.deepEqual(roomLinks(p,'b','Low'),[]); assert.deepEqual(roomLinks(p,'b','High'),[]);
  for(const key of ['walls','openings','rooms']) {
    const p=outsideFixture(); p.buildings[0][key].forEach(v=>v.state='ghost');
    assert.deepEqual(roomLinks(p,'b','A'),[]); assert.deepEqual(yardLinks(p,'Y'),[]);
  }
  const outside=outsideFixture(); outside.site.yard_rooms[0].state='ghost';
  assert.deepEqual(roomLinks(outside,'b','A'),[]); assert.deepEqual(yardLinks(outside,'Y'),[]);
});
check('unknown ids, missing arrays and unconnected rooms return empty lists',()=>{
  for(const p of [{},{buildings:[]},fixture()]) {
    assert.deepEqual(roomLinks(p,'unknown','A'),[]); assert.deepEqual(yardLinks(p,'unknown'),[]);
  }
  assert.deepEqual(roomLinks(fixture(),'b','unknown'),[]);
  const p={buildings:[{id:'b',rooms:[room('A','L1',rect(0,0,10,10))]}]};
  assert.deepEqual(roomLinks(p,'b','A'),[]);
  p.site={yard_rooms:[{id:'Y',polygon:rect(0,0,10,10)}]};
  assert.deepEqual(yardLinks(p,'Y'),[]);
});
check('output sorts by kind, target id and at, independently of input order',()=>{
  const p=fixture(), b=p.buildings[0]; b.position=[0,0]; b.rotation=0;
  b.levels.push({id:'L0',elevation:-9},{id:'L2',elevation:9});
  // Keep the landings beyond their flights so these rooms are not stair voids.
  b.rooms.push(room('U','L2',rect(18,0,10,10)),room('D','L0',rect(-10,0,10,10)),
    room('C','L1',rect(0,-10,10,10)));
  delete b.rooms[0].name;
  b.walls.push({id:'sep',level:'L1',kind:'separator',from:[10,0],to:[10,10]},
    {id:'south',level:'L1',from:[0,0],to:[10,0]},
    {id:'west',level:'L1',from:[0,0],to:[0,10]});
  b.openings=[{id:'c',kind:'door',wall:'south',at:5},
    {id:'b7',kind:'door',wall:'w',at:7},{id:'b3',kind:'door',wall:'w',at:3},
    {id:'out',kind:'door',wall:'west',at:5}];
  b.stairs=[{id:'up',level:'L1',to_level:'L2',from:[8,4],to:[18,4]},
    {id:'down',level:'L0',to_level:'L1',from:[-8,4],to:[2,4]}];
  p.site={yard_rooms:[{id:'Y',polygon:rect(-10,0,10,10)}]};
  const links=roomLinks(p,'b','A');
  assert.deepEqual(links.map(l=>[l.kind,l.to.room]),[
    ['door','B'],['door','B'],['door','C'],['separator','B'],
    ['stair-up','U'],['stair-down','D'],['outside','Y']]);
  close(links[0].at,[8,3]); close(links[1].at,[8,7]); assert.equal(links[0].label,'B');
  for(const key of ['rooms','walls','openings','stairs']) b[key].reverse();
  assert.deepEqual(roomLinks(p,'b','A'),links);
});
check('yard links include every building, sort by target and never mutate the plan',()=>{
  const p=outsideFixture(), b=structuredClone(p.buildings[0]);
  b.id='other'; b.rooms[0].id='0'; p.buildings.push(b);
  const before=JSON.stringify(p), links=yardLinks(p,'Y');
  assert.deepEqual(links.map(l=>l.to),[{building:'other',room:'0'},{building:'b',room:'A'}]);
  roomLinks(p,'b','A'); assert.equal(JSON.stringify(p),before);
});
console.log(`${passed}/${total} room-link checks passed`);
process.exit(passed===total?0:1);
"""


if __name__ == '__main__':
    if not shutil.which('node'):
        print('FAIL: Node is required for the room-link tests')
        sys.exit(1)
    sys.path.insert(0, str(ROOT))
    from tools.demo_seed import stairwell_demo_model
    from services.twin_model_bridge import flatten

    demo_plan = flatten(stairwell_demo_model())
    result = subprocess.run(
        ['node', '--input-type=module', '-e', DRIVER,
         str(ROOT / 'static/twin/room_links.js')],
        cwd=ROOT, capture_output=True, text=True, encoding='utf-8', timeout=60,
        input=json.dumps(demo_plan),
    )
    print(result.stdout, end='')
    print(result.stderr, end='', file=sys.stderr)
    sys.exit(result.returncode)
