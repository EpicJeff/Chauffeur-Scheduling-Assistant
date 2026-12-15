"""Shared-model parity and actual path geometry, including underside ray coverage."""
import math
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node
from twin_solid_normals import NORMAL_CHECKS
from test_twin_stair_paths import PATHS, REFUSALS, fixture
from services.twin_stairs import stair_flights, stair_path_problem, stair_footprint

ROOT = Path(__file__).resolve().parents[1]
# Reuse the frozen stair tests' geometric overlap oracle without running that driver.
from test_twin_stairs_js import DRIVER as STRAIGHT_DRIVER
OVERLAP = STRAIGHT_DRIVER[STRAIGHT_DRIVER.index('function coplanarOverlap'):STRAIGHT_DRIVER.index('// Prove the overlap check')]
DRIVER = PRELUDE + NORMAL_CHECKS + r'''
const THREE=await import(three);
const {boxGeometry}=await import(file('static/twin/twin_generator.js'));
const {stairGeometry}=await import(file('static/twin/twin_stairs.js'));
const {stairFlights,stairFootprint,stairPathProblem}=await import(file('static/twin/stair_path.js'));
const {stairProblem,applyLocal:localPreview}=await import(file('static/twin/editor/local_ops.js'));
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-5,`${a} != ${b}`);
''' + OVERLAP + r'''
function parity(a,b) {
 if(typeof a==='number'){assert.ok(Math.abs(a-b)<1e-9,`${a} != ${b}`);return;}
 if(a===null||typeof a!=='object'){assert.equal(a,b);return;}
 assert.deepEqual(Object.keys(a),Object.keys(b));for(const k of Object.keys(a))parity(a[k],b[k]);
}
for(const c of input.cases){parity(stairFlights(c.stair,c.start),c.flights);parity(stairFootprint(c.stair,c.start),c.footprint);
 assert.equal(stairPathProblem(c.stair,c.start),c.problem);
 if(c.stair.path?.length!==2&&c.stair.path!=null)assert.equal(stairProblem({levels:[{id:'L1',elevation:c.start}],walls:[],stairs:[]},c.stair),c.problem);
}
for(const [pathIndex,path] of input.paths.entries())for(const style of ['solid','open','closed'])for(const start of [0,7]) {
 const s={id:'s',level:'L1',path,from:path[0],to:path.at(-1),width:3,risers:15,rise_to:start+9,style,rail:'none'};
 const resolved=stairFlights(s,start),parts=stairGeometry(s,start,boxGeometry),step=9/15;
 const ys=p=>Array.from(p.geometry.attributes.position.array).filter((v,i)=>i%3===1);
 const tops=parts.filter(p=>p.kind==='stair_tread'&&p.part!=='landing');
 assert.equal(tops.length,15);tops.forEach((p,i)=>near(Math.max(...ys(p)),start+step*(i+1)));
 const landings=parts.filter(p=>p.part==='landing');assert.equal(landings.length,resolved.landings.length);
 landings.forEach((p,i)=>{near(Math.max(...ys(p)),resolved.landings[i].top);if(style==='solid')near(Math.min(...ys(p)),start);});
 if(style==='open')assert.equal(parts.filter(p=>p.part==='post').length,4*landings.length);
 for(const p of parts){
  assert.deepEqual(Object.keys(p.geometry.attributes).sort(),['normal','position','uv']);
  const pos=p.geometry.attributes.position,uv=p.geometry.attributes.uv,ix=p.geometry.index;
  for(let i=0;i<(ix?.count??pos.count);i+=3)for(const [a,b] of [[0,1],[1,2],[2,0]]){
   const ia=ix?ix.getX(i+a):i+a,ib=ix?ix.getX(i+b):i+b;
   near(new THREE.Vector3().fromBufferAttribute(pos,ia).distanceTo(new THREE.Vector3().fromBufferAttribute(pos,ib)),
    Math.hypot(uv.getX(ia)-uv.getX(ib),uv.getY(ia)-uv.getY(ib)));
  }
 }
 try {noCoplanarOverlap(parts);}catch(e){console.log('Overlap fixture',pathIndex,style,start);throw e;}
 if(style==='closed') {
  const meshes=parts.map(p=>new THREE.Mesh(p.geometry,new THREE.MeshBasicMaterial()));
  const withoutUndersides=parts.filter(p=>p.part!=='underside').map(p=>new THREE.Mesh(p.geometry,new THREE.MeshBasicMaterial()));
  const directions=[new THREE.Vector3(0,1,0)];
  for(let i=1;i<path.length;i++){
   const dx=path[i][0]-path[i-1][0],dy=path[i][1]-path[i-1][1],size=Math.hypot(dx,dy);
   directions.push(new THREE.Vector3(dx/size,1,-dy/size).normalize(),new THREE.Vector3(-dx/size,1,dy/size).normalize());
  }
  const flightBottom=(f,u)=>f.base+step+(f.top-f.base)/f.length*(u+1/12)-11/12*Math.hypot(1,(f.top-f.base)/f.length);
  const landingBottom=l=>Math.max(start,Math.min(flightBottom(resolved.flights.find(f=>f.leg===l.legs[0]),resolved.flights.find(f=>f.leg===l.legs[0]).length),
    flightBottom(resolved.flights.find(f=>f.leg===l.legs[1]),0)));
  let checked=0,missingWithoutUndersides=0;
  const domains=resolved.flights.map(f=>({poly:stairFootprint({...s,path:null,from:f.from,to:f.to},f.base)[0],flight:f}));
  domains.push(...resolved.landings.map(l=>({poly:l.polygon,landing:l})));
  for(const {poly,flight,landing} of domains){
   const a=poly[0],b=poly[1],d=poly[3],length=Math.hypot(b[0]-a[0],b[1]-a[1]),width=Math.hypot(d[0]-a[0],d[1]-a[1]);
   for(let u=.125;u<length-.124;u+=.25)for(let v=.125;v<width-.124;v+=.25){
    const x=a[0]+(b[0]-a[0])*u/length+(d[0]-a[0])*v/width,y=a[1]+(b[1]-a[1])*u/length+(d[1]-a[1])*v/width;
    // Literal vertical rays cover the whole inset footprint, including the clipped foot.
    const vertical=new THREE.Raycaster(new THREE.Vector3(x,start-1,-y),directions[0]).intersectObjects(meshes,false);
    assert.ok(vertical.length,`vertical hole ${pathIndex} ${x},${y}`);
    // Independently calculate the shell plane. Oblique rays must reach this plane
    // before the treads; aiming from below the floor at its grid avoids rays that
    // simply leave the stair footprint at the foot/head without entering the body.
    const expected=landing?landingBottom(landing):flightBottom(flight,u);
    const footLanding=flight&&resolved.landings.find(l=>l.legs[1]===flight.leg);
    const floor=footLanding?landingBottom(footLanding):flight?.base;
    if(flight&&expected<floor-1e-6)continue;
    const target=new THREE.Vector3(x,expected,-y);
    for(const direction of directions){
     const origin=target.clone().addScaledVector(direction,-(target.y-start+1)/direction.y);
     const hits=new THREE.Raycaster(origin,direction).intersectObjects(meshes,false);
     assert.ok(hits.length&&hits[0].point.y<=expected+1e-5,`underside hole ${pathIndex} ${x},${y}: ${hits[0]?.point.y} > ${expected}`);checked++;
     const without=new THREE.Raycaster(origin,direction).intersectObjects(withoutUndersides,false);
     if(!without.length||without[0].point.y>expected+1e-5)missingWithoutUndersides++;
    }
   }
  }
  assert.ok(checked>500);
  assert.ok(missingWithoutUndersides>100,'ray oracle must reject a stair with its undersides removed');
 }
 if(style==='closed'&&start===0){
  const rail={...s,railing:{look:'wood_spindles',left:'open',right:'open',guard:true}};
  const counts=stairGeometry(rail,start,boxGeometry,{levels:[{id:'L1',elevation:0},{id:'L2',elevation:9}],walls:[],rooms:[]});
  console.log(`closed path ${pathIndex}: ${counts.reduce((n,p)=>n+trianglesOf(p.geometry).length,0)} triangles with wood spindles`);
 }
 parts.forEach(p=>p.geometry.dispose());
}
const path=input.paths[0],s={id:'s',level:'L1',path,from:path[0],to:path.at(-1),width:3,risers:15,rise_to:9,style:'closed'};
const plan={buildings:[{id:'b',levels:[{id:'L1',elevation:0}],stairs:[s]}]};
const preview=localPreview(plan,{op:'update_stair',building:'b',id:'s',from:[20,20],to:[14,32]});
assert.deepEqual(preview.plan.buildings[0].stairs[0].path,[[20,20],[20,32],[14,32]]);
assert.equal(localPreview(plan,{op:'update_stair',building:'b',id:'s',to:[15,10]}),null);
assert.deepEqual(plan.buildings[0].stairs[0].path,path);
// Landing and individual-flight wall tests use their actual heights and plan domains.
const building={levels:[{id:'L1',elevation:0,ceiling:9}],stairs:[],walls:[],openings:[]};
const wall=(from,to,height=9)=>({id:'w',level:'L1',from,to,height,thickness:.1});
for(const w of [wall([12.8,3],[15,3]),wall([13,6],[15,6]),wall([7,3],[7,5])]){
 assert.equal(stairProblem({...building,walls:[w]},s),'The stairs would run into a wall.');
 assert.equal(stairProblem({...building,walls:[{...w,height:.1}]},s),null);
}
assert.equal(stairProblem({...building,walls:[wall([10,5.5],[12,5.5])]},{...s,from:[2,4],to:[2,7],path:input.paths[2]}),'The stairs would run into a wall.');
assert.equal(stairProblem({...building,walls:[wall([5,7],[8,7])]},s),null,'a wall in the endpoint chord is outside the L');
console.log('PASS path parity, geometry, landing joins, undersides and rigid preview');
'''

def run():
    cases=[]
    fixtures=[fixture(p) for p in PATHS]+[s for s,_ in REFUSALS]
    five = [[0,0],[6,0],[6,6],[12,6],[12,12]]
    for p in PATHS+[five]:
        for angle in (.173, math.pi/4, -1.2, 2.7):
            c,s=math.cos(angle),math.sin(angle)
            fixtures.append(fixture([[3.4+c*x-s*y,-.8+s*x+c*y] for x,y in p]))
    fixtures += [fixture([[2,4],[14,4]]), {k:v for k,v in fixture(PATHS[0]).items() if k!='path'}]
    for s in fixtures:
        for start in (0, -2.5):
            cases.append(dict(stair=s,start=start,flights=stair_flights(s,start),
                              footprint=stair_footprint(s,start),problem=stair_path_problem(s,start)))
    code,out=run_node(DRIVER,dict(root=ROOT.as_posix(),cases=cases,paths=PATHS))
    print(out)
    assert code==0,out

if __name__=='__main__': run()
