"""Path openings, clearance, rails and navigation through the actual JS entry points."""
import math
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node
from twin_solid_normals import NORMAL_CHECKS
from test_twin_stair_paths import fixture
from test_twin_stairs_js import DRIVER as STRAIGHT_DRIVER
from services.twin_stairs import stair_opening

ROOT = Path(__file__).resolve().parents[1]
PATHS = [[[0, 0], [8, 0], [8, 8]], [[0, 0], [8, 0], [8, 6], [0, 6]],
         [[0, 0], [8, 0], [8, 3], [0, 3]]]
OUTLINES = [
    [[0,-1.5],[0,1.5],[6.5,1.5],[6.5,8],[9.5,8],[9.5,-1.5]],
    [[0,-1.5],[0,1.5],[6.5,1.5],[6.5,4.5],[0,4.5],[0,7.5],[9.5,7.5],[9.5,-1.5]],
    [[0,-1.5],[0,4.5],[9.5,4.5],[9.5,-1.5]],
]
OVERLAP = STRAIGHT_DRIVER[STRAIGHT_DRIVER.index('function coplanarOverlap'):STRAIGHT_DRIVER.index('// Prove the overlap check')]
DRIVER = PRELUDE + NORMAL_CHECKS + r'''
const THREE=await import(three);
const {stairOpening,stairHoleEdges,flatCeilingPatches}=await import(file('static/twin/twin_ceilings.js'));
const {stairGeometry,headClearance,guardStretches,railingStretches}=await import(file('static/twin/twin_stairs.js'));
const {boxGeometry}=await import(file('static/twin/twin_generator.js'));
const {stairFlights}=await import(file('static/twin/stair_path.js'));
const {stairProblem}=await import(file('static/twin/editor/local_ops.js'));
const {roomLinks}=await import(file('static/twin/room_links.js'));
const near=(a,b,e=1e-9)=>assert.ok(Math.abs(a-b)<e,`${a} != ${b}`);
function parity(a,b){if(typeof a==='number')return near(a,b);assert.equal(a.length,b.length);a.forEach((v,i)=>parity(v,b[i]));}
''' + OVERLAP + r'''
for(const c of input.cases)parity(stairOpening(c.s,c.inset,c.cut),c.expected);
const outline=[[-5,-5],[20,-5],[20,20],[-5,20]];
const base={levels:[{id:'L1',elevation:0,ceiling:9},{id:'L2',elevation:9,ceiling:9,outline}],
 walls:[],openings:[],rooms:[{id:'low',level:'L1',polygon:outline},{id:'high',level:'L2',polygon:outline}],stairs:[]};
for(const [index,source] of input.stairs.entries()){
 const s={...source,to_level:'L2',opening:'headroom',railing:{look:'wood_spindles',left:'open',right:'open',guard:true}};
 const b={...structuredClone(base),stairs:[s]};
 assert.ok(headClearance(b,s)>=80/12-1e-8,`default clearance ${index}: ${headClearance(b,s)}`);
 const anonymous={...s};delete anonymous.id;
 near(headClearance({...b,stairs:[anonymous]},anonymous),headClearance(b,s));
 const low=structuredClone(b);low.levels[1].elevation=6;
 assert.ok(headClearance(low,s)<80/12-1e-4,'lower slab must obstruct the last nosing');
 const overhead={...s,id:'above',level:'overhead',rise_to:15};
 const stacked={...b,levels:[...b.levels,{id:'overhead',elevation:6}],stairs:[s,overhead]};
 assert.ok(headClearance(stacked,s)<headClearance(b,s),'path underside must be measured');
 assert.equal(stairProblem(b,{...s,ceiling:'sloped'}),'Sloped stair ceilings work on straight stairs only.');
 const hole=stairOpening(s,0,{start:0,elevation:9}),edges=guardStretches(b,s);
 const last=stairFlights(s,0).flights.at(-1),dir=last.to.map((v,i)=>(v-last.from[i])/last.length);
 const length=(a,b)=>Math.hypot(b[0]-a[0],b[1]-a[1]);
 near(edges.reduce((n,e)=>n+length(e.a,e.b),0),hole.reduce((n,p,i)=>n+length(p,hole[(i+1)%hole.length]),0)-s.width);
 assert.ok(edges.every(e=>{
  const p=e.a.map((v,i)=>(v+e.b[i])/2);
  return Math.abs((p[0]-s.to[0])*dir[0]+(p[1]-s.to[1])*dir[1])>1e-8||
    Math.abs(-(p[0]-s.to[0])*dir[1]+(p[1]-s.to[1])*dir[0])>=s.width/2-1e-8;
 }),'skip only the last flight mouth, including when a U head shares an edge with its foot');
 assert.equal(stairHoleEdges(hole,8.2,9).length,hole.length*18);
 const patches=[...flatCeilingPatches({polygon:hole},[],18,{fallbackGroup:'roof'}).values()].flat();
 const area=poly=>Math.abs(poly.reduce((n,p,i)=>{const q=poly[(i+1)%poly.length];return n+p[0]*q[1]-p[1]*q[0];},0))/2;
 near(Array.from({length:patches.length/9},(_,i)=>area([0,3,6].map(j=>patches.slice(i*9+j,i*9+j+2)))).reduce((a,b)=>a+b,0),area(hole),1e-7);
 const chains=railingStretches(b,s),levelSegments=Object.values(chains).flat().filter(e=>e.landing);
 assert.equal(chains.right.filter(e=>e.landing).length,index===0?2:3,'all outer landing edges have rails');
 assert.equal(chains.left.filter(e=>e.landing).length,index===1?1:0,'only a well has an inner landing edge');
 for(const e of levelSegments){near(e.z0,e.z1);near(e.z0,stairFlights(s,0).landings[0].top+3);}
 if(index===0){near(chains.left[0].b[0],chains.left[1].a[0]);near(chains.left[0].b[1],chains.left[1].a[1]);}
 if(index===2)for(const style of ['closed','open','solid']){
  const inner=railingStretches(b,{...s,style}).left;
  assert.ok(Math.abs(inner[0].a[1]-inner.at(-1).a[1])-5/12>=.25-1e-9,'U caps are at least three inches apart');
 }
 const parts=stairGeometry(s,0,boxGeometry,b);
 const raised=stairGeometry({...s,rise_to:16,railing:{...s.railing,guard:false}},7,boxGeometry);
 assert.ok(raised.some(p=>p.kind==='stair_baluster'),'path railings keep the supplied base without building context');
 for(const p of raised){assert.ok(Array.from(p.geometry.attributes.position.array).every(Number.isFinite));p.geometry.dispose();}
 for(const risers of [undefined,0,-2]){
  const derived=stairGeometry({...s,risers},0,boxGeometry,b);
  assert.equal(derived.length,parts.length);
  for(let i=0;i<parts.length;i++)for(const name of ['position','normal','uv'])
   assert.deepEqual(derived[i].geometry.attributes[name].array,parts[i].geometry.attributes[name].array,'resolved risers determine all body and railing heights');
  derived.forEach(p=>p.geometry.dispose());
 }
 noCoplanarOverlap(parts.filter(p=>['stair_rail','stair_baluster','stair_newel','stair_knee_wall'].includes(p.kind)));
 for(const part of parts.filter(p=>p.kind.startsWith('stair_')&&!['stair_riser','stair_tread'].includes(p.kind))){
  const faces=trianglesOf(part.geometry);
  for(let i=0;i<faces.length;i++)for(let j=i+1;j<faces.length;j++)
    assert.ok(coplanarOverlap(faces[i],faces[j])<=1e-6,`${part.kind}: self-overlapping coplanar faces ${i}/${j}: ${JSON.stringify([faces[i].vertices,faces[j].vertices])}`);
 }
 for(const kind of ['stair_rail','stair_baluster','stair_newel'])assert.equal(parts.filter(p=>p.kind===kind).length,1,kind+' is merged');
 const newels=new THREE.Mesh(parts.find(p=>p.kind==='stair_newel').geometry,new THREE.MeshBasicMaterial({side:THREE.DoubleSide}));
 for(const e of Object.values(chains).flat())for(const p of [e.a,e.b]){
  const ray=new THREE.Raycaster(new THREE.Vector3(p[0],e.z(p)+2,-p[1]),new THREE.Vector3(0,-1,0));
  assert.ok(ray.intersectObject(newels).length,'newel at each open turn/end');
 }
 console.log(`15-riser closed path ${index}: ${parts.reduce((n,p)=>n+trianglesOf(p.geometry).length,0)} triangles, wood spindles and guard`);
 const links=roomLinks({buildings:[b]},undefined,'low');
 const up=links.find(l=>l.kind==='stair-up');assert.ok(up);
 assert.equal(up.path.length,s.path.length+2);
 for(let i=1;i<s.path.length-1;i++){
  parity(up.path[i+1].slice(0,2),s.path[i]);
  near(up.path[i+1][2],stairFlights(s,0).landings.find(l=>l.legs[0]<i&&l.legs[1]>=i).top);
 }
 parity(up.dir,[1,0]);
 parity(roomLinks({buildings:[b]},undefined,'high').find(l=>l.kind==='stair-down').dir,dir.map(v=>-v));
 parts.forEach(p=>p.geometry.dispose());
}
// Auto classification samples the flight and both orthogonal landing edges.
const s={...input.stairs[0],railing:{look:'wood_spindles',left:'none',right:'auto',guard:false}};
const b={...base,walls:[{id:'side',level:'L1',from:[0,-1.5],to:[9.5,-1.5],thickness:.1,height:12},
 {id:'landing',level:'L1',from:[9.5,-1.5],to:[9.5,1.5],thickness:.1,height:12}],stairs:[s]};
const wall=railingStretches(b,s).right;
assert.ok(wall.some(e=>e.flight&&e.kind==='wall'));
assert.equal(wall.filter(e=>e.landing&&e.kind==='wall').length,2);
const walled=stairGeometry(s,0,boxGeometry,b);
assert.ok(walled.some(p=>p.kind==='stair_rail'));
assert.ok(!walled.some(p=>p.kind==='stair_knee_wall'));
for(const source of [input.stairs[0],input.stairs[2]])for(const look of ['posts','wood_spindles','metal_spindles','knee_wall']){
 const p=stairGeometry({...source,style:'open',railing:{look,left:'open',right:'open',guard:true}},0,boxGeometry,base);
 const railParts=p.filter(p=>['stair_rail','stair_baluster','stair_newel','stair_knee_wall'].includes(p.kind));
 noCoplanarOverlap(railParts);
 for(const part of railParts){const faces=trianglesOf(part.geometry);
  for(let i=0;i<faces.length;i++)for(let j=i+1;j<faces.length;j++)
   assert.ok(coplanarOverlap(faces[i],faces[j])<=1e-6,look+' '+part.kind+' overlaps itself '+i+'/'+j+' '+JSON.stringify([faces[i].vertices,faces[j].vertices]));
 }
 p.forEach(p=>p.geometry.dispose());
}
console.log('PASS path opening parity, ceilings, clearance, rails, guard and first person');
'''

def run():
    stairs=[fixture(path) for path in PATHS]
    cases=[]
    for index,s in enumerate(stairs):
        assert stair_opening(s) == OUTLINES[index], stair_opening(s)
        if index==0:
            assert stair_opening(s,.25)==[[.25,-1.25],[.25,1.25],[6.75,1.25],[6.75,7.75],[9.25,7.75],[9.25,-1.25]]
            assert stair_opening(s,1.6)==[]
        # Literal nine-foot headroom outlines, independent of the union helper.
        pitch=4.8/6.5
        trim=(9-.8-80/12-.6)/pitch-1/12
        expected=([[trim,-1.5],[trim,1.5],*OUTLINES[index][2:]] if index==0 else
                  [[0,4.5],[0,7.5],[9.5,7.5],[9.5,-1.5],[trim,-1.5],[trim,1.5],[6.5,1.5],[6.5,4.5]] if index==1 else
                  [[0,1.5],[0,4.5],[9.5,4.5],[9.5,-1.5],[trim,-1.5],[trim,1.5]])
        actual=stair_opening({**s,'opening':'headroom'},cut={'start':0,'elevation':9})
        assert len(actual)==len(expected)
        assert all(math.dist(a,b)<1e-9 for a,b in zip(actual,expected)),actual
        if index==0:
            trim_last=(13-.8-80/12-4.8-.6)/(4.2/6.5)-1/12
            expected=[[6.5,1.5+trim_last],[6.5,8],[9.5,8],[9.5,1.5+trim_last]]
            actual=stair_opening({**s,'opening':'headroom'},cut={'start':0,'elevation':13})
            assert all(math.dist(a,b)<1e-9 for a,b in zip(actual,expected)) and len(actual)==4
        for angle in (0,.173,math.pi/4,-1.2):
            c,sn=math.cos(angle),math.sin(angle)
            path=[[3.4+c*x-sn*y,-.8+sn*x+c*y] for x,y in PATHS[index]]
            for opening in ('full','headroom'):
                st=fixture(path,opening=opening)
                for cut in (None,{'start':0,'elevation':9},{'start':0,'elevation':13}, {'start':0,'elevation':16}):
                    for inset in (0,.0001,.01,.25,1.6):
                        expected=stair_opening(st,inset,cut)
                        for i,p in enumerate(expected):
                            a,b=expected[i-1],expected[(i+1)%len(expected)]
                            assert math.dist(a,p)>1e-9
                            assert abs((p[0]-a[0])*(b[1]-p[1])-(p[1]-a[1])*(b[0]-p[0]))>1e-9
                        assert sum(p[0]*expected[(i+1)%len(expected)][1]-p[1]*expected[(i+1)%len(expected)][0] for i,p in enumerate(expected))<=0
                        cases.append(dict(s=st,inset=inset,cut=cut,expected=expected))
    code,out=run_node(DRIVER,dict(root=ROOT.as_posix(),stairs=stairs,cases=cases))
    print(out)
    assert code==0,out

if __name__=='__main__': run()
