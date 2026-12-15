"""Shared-model parity and actual path geometry, including underside ray coverage."""
import math
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node
from twin_solid_normals import NORMAL_CHECKS
from test_twin_stair_paths import PATHS, REFUSALS, TWO_POINT_REFUSALS, fixture, stacking_cases
from services.twin_stairs import stair_flights, stair_path_problem, stair_footprint

ROOT = Path(__file__).resolve().parents[1]
# Reuse the frozen stair tests' geometric overlap oracle without running that driver.
from test_twin_stairs_js import DRIVER as STRAIGHT_DRIVER
OVERLAP = STRAIGHT_DRIVER[STRAIGHT_DRIVER.index('function coplanarOverlap'):STRAIGHT_DRIVER.index('// Prove the overlap check')]
DRIVER = PRELUDE + NORMAL_CHECKS + r'''
const THREE=await import(three);
const {boxGeometry}=await import(file('static/twin/twin_generator.js'));
const {stairGeometry}=await import(file('static/twin/twin_stairs.js'));
const {stairFlights,stairFootprint,stairPathProblem,stairPolygonOverlap}=await import(file('static/twin/stair_path.js'));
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
 assert.equal(stairProblem({levels:[{id:'L1',elevation:c.start}],walls:[],stairs:[]},c.stair),c.localProblem);
}
const square=[[0,0],[2,0],[2,2],[0,2]];
for(const p of [[],[[0,0]],[[0,0],[2,0]]]){
 assert.equal(stairPolygonOverlap(p,square),0);assert.equal(stairPolygonOverlap(square,p),0);
}
for(const [building,message] of input.stacking){
 for(const candidate of building.stairs){
  if(JSON.stringify(candidate.from)===JSON.stringify(candidate.to))continue;
  assert.equal(stairProblem(building,candidate),message);
  // Missing/invalid riser counts must still obey the foot rule.
  for(const risers of [undefined,0,-2]) assert.equal(stairProblem(building,{...candidate,risers}),message);
 }
}
for(const [pathIndex,source] of input.geometry.entries())for(const style of ['solid','open','closed'])for(const start of [0,7]) {
 const path=source.path,s={...source,rise_to:start+source.rise_to,style,rail:'none'};
 const resolved=stairFlights(s,start),parts=stairGeometry(s,start,boxGeometry),step=source.rise_to/s.risers;
 const ys=p=>Array.from(p.geometry.attributes.position.array).filter((v,i)=>i%3===1);
 const tops=parts.filter(p=>p.kind==='stair_tread'&&p.part!=='landing');
 assert.equal(tops.length,s.risers);tops.forEach((p,i)=>near(Math.max(...ys(p)),start+step*(i+1)));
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
  // Seal parts are the vertical underside faces at flight/landing joins.
  const isSeal=p=>p.part==='underside'&&trianglesOf(p.geometry).every(t=>Math.abs(t.normal.y)<1e-6);
  const withoutSeals=parts.filter(p=>!isSeal(p)).map(p=>new THREE.Mesh(p.geometry,new THREE.MeshBasicMaterial()));
  const directions=[new THREE.Vector3(0,1,0)];
  for(let i=1;i<path.length;i++){
   const dx=path[i][0]-path[i-1][0],dy=path[i][1]-path[i-1][1],size=Math.hypot(dx,dy);
   directions.push(new THREE.Vector3(dx/size,1,-dy/size).normalize(),new THREE.Vector3(-dx/size,1,dy/size).normalize());
  }
  const flightBottom=(f,u)=>f.base+step+(f.top-f.base)/f.length*(u+1/12)-11/12*Math.hypot(1,(f.top-f.base)/f.length);
  const landingBottom=l=>Math.max(start,Math.min(flightBottom(resolved.flights.find(f=>f.leg===l.legs[0]),resolved.flights.find(f=>f.leg===l.legs[0]).length),
    flightBottom(resolved.flights.find(f=>f.leg===l.legs[1]),0)));
  let checked=0,missingWithoutUndersides=0,missingWithoutSeals=0;
  if(source.contrasting){
   const [a,b]=resolved.flights,pitches=[a,b].map(f=>Math.atan((f.top-f.base)/f.length)*180/Math.PI);
   assert.ok(pitches[0]>21&&pitches[0]<23&&pitches[1]>42&&pitches[1]<44);
   assert.ok(Math.abs(flightBottom(a,a.length)-flightBottom(b,0))>.2);
   assert.ok(parts.some(isSeal),'contrasting pitches must generate a vertical seal');
  }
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
     const unsealed=new THREE.Raycaster(origin,direction).intersectObjects(withoutSeals,false);
     if(!unsealed.length||unsealed[0].point.y>expected+1e-5)missingWithoutSeals++;
    }
   }
  }
  if(source.contrasting)for(const l of resolved.landings){
   for(const [leg,head] of [[l.legs[0],true],[l.legs[1],false]]){
    const f=resolved.flights.find(f=>f.leg===leg),u=head?f.length:0;
    const low=landingBottom(l),high=flightBottom(f,u);
    if(high-low<=.2)continue;
    const axis=f.to.map((v,i)=>(v-f.from[i])/f.length),end=head?f.to:f.from;
    const direction=new THREE.Vector3((head?1:-1)*axis[0],1,(head?-1:1)*axis[1]).normalize();
    for(let side=-s.width/2+.125;side<s.width/2;side+=.25)for(const fraction of [.25,.5,.75]){
     const target=new THREE.Vector3(end[0]-axis[1]*side,low+(high-low)*fraction,-end[1]-axis[0]*side);
     const origin=target.clone().addScaledVector(direction,-(target.y-start+1)/direction.y);
     const hits=new THREE.Raycaster(origin,direction).intersectObjects(meshes,false);
     assert.ok(hits.length&&hits[0].point.distanceTo(target)<1e-5,'the vertical landing step must be sealed');
     const unsealed=new THREE.Raycaster(origin,direction).intersectObjects(withoutSeals,false);
     assert.ok(!unsealed.length||unsealed[0].point.y>target.y+1e-5,'removing only seals must expose the landing step');
     missingWithoutSeals++;
    }
   }
  }
  assert.ok(checked>500);
  assert.ok(missingWithoutUndersides>100,'ray oracle must reject a stair with its undersides removed');
  if(source.contrasting)assert.ok(missingWithoutSeals>0,'ray oracle must reject a stair with only its seal faces removed');
 }
 if(style==='closed'&&start===0){
  const rail={...s,railing:{look:'wood_spindles',left:'open',right:'open',guard:true}};
  const counts=stairGeometry(rail,start,boxGeometry,{levels:[{id:'L1',elevation:0},{id:'L2',elevation:s.rise_to}],walls:[],rooms:[]});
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
// Two-point validation uses the supplied path ends even before persistence syncs from/to.
assert.equal(stairProblem(building,{...s,path:[[0,0],[1,0]]}),'Make the stair longer (maximum pitch is 45 degrees).');
assert.equal(stairProblem(building,{...s,path:[[0,0],[40,0]]}),'Make the stair shorter (minimum pitch is 20 degrees).');
const changedPath=[[0,0],[3.05,0],[3.05,2.17]],changedRise={...s,path:changedPath,from:changedPath[0],to:changedPath.at(-1),rise_to:1.6,risers:2};
assert.equal(stairPathProblem(changedRise,0),'Make the stair longer (maximum pitch is 45 degrees).');
assert.equal(stairProblem(building,changedRise),null,'candidate rise must derive 3 risers instead of keeping the old 2');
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
    fixtures += [s for s,_ in TWO_POINT_REFUSALS]
    for path in (PATHS[0], [[2,4],[14,4]]):
        for risers in (None, 0, -2):
            candidate=fixture(path,risers=risers)
            if risers is None: candidate.pop('risers')
            fixtures.append(candidate)
        fixtures += [fixture(path,rise_to=rise) for rise in (0,-1)]
    for s in fixtures:
        for start in (0, -2.5):
            rise=s['rise_to']-start
            local_problem=stair_path_problem({**s,'risers':math.ceil(rise/(7.5/12))},start)
            if rise<=0:
                local_problem='The stair must reach above its starting level.'
            elif not local_problem and len(s.get('path') or [])<3:
                a,b=(s['path'][0],s['path'][-1]) if s.get('path') else (s['from'],s['to'])
                run=math.dist(a,b)
                if rise>run+1e-9: local_problem='Make the stair longer (maximum pitch is 45 degrees).'
                elif rise<run*math.tan(math.radians(20))-1e-9: local_problem='Make the stair shorter (minimum pitch is 20 degrees).'
            if start==0:
                for stair,message in TWO_POINT_REFUSALS:
                    if s==stair: assert local_problem==message
            cases.append(dict(stair=s,start=start,flights=stair_flights(s,start),
                              footprint=stair_footprint(s,start),problem=stair_path_problem(s,start),localProblem=local_problem))
    contrasting=fixture([[0,0],[3.05,0],[3.05,2.17]],rise_to=1.25,risers=2,contrasting=True)
    c,s=math.cos(math.pi/4),math.sin(math.pi/4)
    rotated=fixture([[c*(x-2)-s*(y-4),s*(x-2)+c*(y-4)] for x,y in PATHS[1]])
    geometry=[fixture(p) for p in PATHS]+[contrasting,rotated]
    code,out=run_node(DRIVER,dict(root=ROOT.as_posix(),cases=cases,paths=PATHS,geometry=geometry,stacking=stacking_cases()))
    print(out)
    assert code==0,out

if __name__=='__main__': run()
