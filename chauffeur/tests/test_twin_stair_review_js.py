"""Task 8 review regressions through the real geometry and validation entry points."""
import sys
from test_twin_stair_path_openings_js import DRIVER as OPENINGS, ROOT, PATHS
from test_twin_stair_paths import fixture
from twin_editor_dom import run_node
from services.twin_stairs import stair_opening, stair_path_problem

DRIVER = OPENINGS.split('for(const c of input.cases)', 1)[0] + r'''
const outline=[[-5,-5],[20,-5],[20,20],[-5,20]];
const base={levels:[{id:'L1',elevation:0,ceiling:9},{id:'L2',elevation:9,ceiling:9,outline}],walls:[],openings:[],rooms:[],stairs:[]};
const looks=['posts','wood_spindles','metal_spindles','knee_wall'];
const source=(i,extra={})=>({...input.stairs[i],opening:'headroom',railing:{look:'wood_spindles',left:'open',right:'open',guard:true},...extra});
const geometry=s=>stairGeometry(s,0,boxGeometry,{...base,stairs:[s]});
function noOverlap(parts){
 const rails=parts.filter(p=>['stair_rail','stair_baluster','stair_newel','stair_knee_wall'].includes(p.kind));
 noCoplanarOverlap(rails);
 for(const p of rails){const faces=trianglesOf(p.geometry);
  for(let i=0;i<faces.length;i++)for(let j=i+1;j<faces.length;j++)
   assert.ok(coplanarOverlap(faces[i],faces[j])<=1e-6,`${p.kind} self overlap ${i}/${j}`);
 }
 parts.forEach(p=>p.geometry.dispose());
}
if(input.test===1)for(const path of [input.stairs[1].path,[[0,6],[8,6],[8,0],[0,0]]])for(const look of looks){
 const s=source(1,{path,from:path[0],to:path.at(-1),opening:'full',railing:{look,left:'open',right:'open',guard:true}});
 const hole=stairOpening(s),edges=guardStretches(base,s),length=(a,b)=>Math.hypot(b[0]-a[0],b[1]-a[1]);
 near(edges.reduce((n,e)=>n+length(e.a,e.b),0),hole.reduce((n,p,i)=>n+length(p,hole[(i+1)%hole.length]),0)-s.width);
 noOverlap(geometry(s));
}
if(input.test===2)for(const look of looks){
 const s=source(0,{railing:{look,left:'none',right:'auto',guard:false}});
 const b={...base,walls:[{id:'side',level:'L1',from:[0,-1.5],to:[9.5,-1.5],thickness:.1,height:12},
  {id:'landing',level:'L1',from:[9.5,-1.5],to:[9.5,1.5],thickness:.1,height:12}],stairs:[s]};
 noOverlap(stairGeometry(s,0,boxGeometry,b));
 // Keep the actual transformed bracket boxes: coplanar faces alone miss
 // collisions between pitched and level brackets at the same corner.
 for(const pathIndex of [0,1])for(const side of ['left','right']){
  const path=pathIndex===0?[[0,0],[8,0],[8,6]]:[[0,0],[8,0],[8,6],[0,6]];
  const stair=source(pathIndex,{path,from:path[0],to:path.at(-1),railing:{look,left:'none',right:'none',guard:false}});
  stair.railing[side]='wall';
  const brackets=[];
  const parts=stairGeometry(stair,0,(w,h,d,...rest)=>{
   const g=boxGeometry(w,h,d,...rest);
   if(Math.abs(w-.75/12)<1e-9&&Math.abs(h-2.5/12)<1e-9&&Math.abs(d-3/12)<1e-9)brackets.push(g);
   return g;
  },{...base,stairs:[stair]});
  const bounds=brackets.map(g=>{g.computeBoundingBox();return g.boundingBox;});
  assert.ok(bounds.length>3);
  for(let i=0;i<bounds.length;i++)for(let j=i+1;j<bounds.length;j++){
   const a=bounds[i],b=bounds[j];
   assert.ok(['x','y','z'].some(k=>Math.min(a.max[k],b.max[k])-Math.max(a.min[k],b.min[k])<=1e-6),'3D bracket collision');
  }
  if(side==='left'){
   // First flight's wall ends at x=6.5; the perpendicular wall starts at y=1.5.
   for(const a of bounds){
    if(a.max.z> -1.5+1e-6)assert.ok(a.max.x<=6.5+1e-6,'bracket past first wall end');
    if(a.min.x>6.5+1e-6)assert.ok(a.max.z<=-1.5+1e-6,'bracket before landing wall');
   }
   const positions=parts.find(p=>p.kind==='stair_rail').geometry.attributes.position;
   for(let i=0;i<positions.count;i++)assert.ok(positions.getX(i)<=6.5+1e-6||-positions.getZ(i)>=1.5-1e-6,'rail past inner wall end');
  }else{
   // Endpoint brackets are centred at the rail ends. Measure their setbacks
   // from the outer wall corner, including the rail inset, not bracket faces.
   const inset=railingStretches(base,stair)[side][0].inset;
   const limit=Math.max(3.5/12,inset);
   // The nearest brackets on the two walls bound the rail-end gap.
   const first=bounds.filter(a=>Math.abs(a.max.z-1.5)<1e-6),second=bounds.filter(a=>Math.abs(a.max.x-9.5)<1e-6);
   assert.ok(first.length&&second.length);
   near(9.5-Math.max(...first.map(a=>(a.min.x+a.max.x)/2)),limit,1e-6);
   near(1.5-Math.max(...second.map(a=>(a.min.z+a.max.z)/2)),limit,1e-6);
   const gap=Math.min(...first.flatMap(a=>second.filter(b=>a!==b).map(b=>Math.max(0,b.min.x-a.max.x,a.min.z-b.max.z))));
   assert.ok(gap<=3.5/12+1e-6,'outer wall rail gap exceeds 3.5 inches');
  }
  parts.forEach(p=>p.geometry.dispose());
 }
}
if(input.test===3)for(const i of [0,1,2]){
 const s=source(i,{railing:{look:'wood_spindles',left:'wall',right:'wall',guard:true}});
 // With both sides walled, enabling the guard adds only its perimeter rails.
 const parts=geometry(s),wall=geometry({...s,railing:{...s.railing,guard:false}});
 const rail=parts.find(p=>p.kind==='stair_rail'),wallRail=wall.find(p=>p.kind==='stair_rail');
 const guardLength=guardStretches(base,s).reduce((n,e)=>n+e.stretches.length,0);
 assert.equal(trianglesOf(rail.geometry).length-trianglesOf(wallRail.geometry).length,guardLength*12,'floating head connector');
 [...parts,...wall].forEach(p=>p.geometry.dispose());
}
if(input.test===4){
 const hole=stairOpening(source(0),0,{start:0,elevation:12.5});
 assert.equal(hole.length,4);assert.ok(hole.every(p=>p[1]>=1.5),'flight 0 and landing remain covered');
 parity(hole,input.expected);
}
if(input.test===5){
 const path=[[0,0],[2.5,0],[2.5,14]],s=source(0,{path,from:path[0],to:path.at(-1),style:'open',opening:'full'});
 assert.equal(headClearance({...base,stairs:[s]},s),Infinity);
}
if(input.test===6){
 const s=source(2),parts=geometry(s),landing=stairFlights(s,0).landings[0];
 const inner=railingStretches(base,s).left.at(-1).a;
 const pos=parts.find(p=>p.kind==='stair_newel').geometry.attributes.position;
 const heights=[];for(let i=0;i<pos.count;i++)if(Math.abs(pos.getX(i)-inner[0])<.15&&Math.abs(-pos.getZ(i)-inner[1])<.15)heights.push(pos.getY(i));
 near(Math.min(...heights),landing.top,1e-6);
 parts.forEach(p=>p.geometry.dispose());
}
if(input.test===7)for(const i of [0,1,2])noOverlap(geometry({...source(i),railing:undefined,rail:'both'}));
if(input.test===9){
 const {stairPathProblem}=await import(file('static/twin/stair_path.js'));
 const path=[[0,0],[8,0],[8,6],[0,6],[0,1.5]],s=source(0,{path,from:path[0],to:path.at(-1)});
 assert.equal(stairPathProblem(s,0),'The stair cannot loop back onto itself.');
 assert.equal(stairProblem(base,s),'The stair cannot loop back onto itself.');
}
if(input.test===10)for(const [i,count] of [14,18,16].entries()){
 const parts=geometry(source(i)),newels=parts.find(p=>p.kind==='stair_newel');
 assert.equal(trianglesOf(newels.geometry).length,count*20,'hidden newel stem caps');
 console.log(`Triangles ${i}: ${parts.reduce((n,p)=>n+trianglesOf(p.geometry).length,0)}`);
 parts.forEach(p=>p.geometry.dispose());
}
console.log('PASS review regression '+input.test);
'''

def run(number):
    expected = stair_opening(fixture(PATHS[0], opening='headroom'), cut={'start':0,'elevation':12.5})
    code, out = run_node(DRIVER, dict(root=ROOT.as_posix(), stairs=[fixture(p) for p in PATHS], test=number, expected=expected))
    print(out)
    assert code == 0, out
    if number == 4:
        assert len(expected) == 4 and all(p[1] >= 1.5 for p in expected), expected
    if number == 9:
        assert stair_path_problem(fixture([[0,0],[8,0],[8,6],[0,6],[0,1.5]]),0) == 'The stair cannot loop back onto itself.'

if __name__ == '__main__':
    for number in ([int(sys.argv[1])] if len(sys.argv)>1 else [1,2,3,4,5,6,7,9,10]):
        run(number)
