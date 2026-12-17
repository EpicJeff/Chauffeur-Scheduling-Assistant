"""Real Node frame math and kitchen buffers for an invented 200-wall house."""
import shutil
import sys
from twin_live_node_rig import run


DRIVER = r"""
const {performance}=await import('node:perf_hooks');
const {mergeGeometries}=await import('three/addons/utils/BufferGeometryUtils.js');
const {wallFaceLine}=await import(file('static/twin/wall_face.js'));
const {normalizeRuns,runFit,runCorners}=await import(file('static/twin/kitchen_runs.js'));
const {buildKitchenRuns}=await import(file('static/twin/kitchen_run_geometry.js'));
const b={id:'synthetic',levels:[{id:'L',elevation:0,ceiling:9}],joints:[],walls:[],runs:[],openings:[],fireplaces:[],
 rooms:[{id:'room',level:'L',polygon:[[-1,0],[400,0],[400,20],[-1,20]]}]};
function wall(a,z){
 const id='wall:'+b.walls.length,joints=[a,z].map(at=>{const id='joint:'+b.joints.length;b.joints.push({id,at,level:'L'});return id;});
 b.walls.push({id,joints,level:'L',thickness:.5});return id;
}
for(let i=0;i<10;i++){
 const x=i*40;let host;
 if(i<3){
  wall([x,0],[x+6,0]);host=wall([x+6,0],[x+12,0]);wall([x+12,0],[x+20,0]);
  wall([x+6,0],[x+6,-4]);wall([x+12,0],[x+12,-4]);
 }else host=wall([x,0],[x+20,0]);
 b.runs.push({id:'run:'+i,host:{wall:host,side:'left'},at:i<3?11:17,
  elements:Array.from({length:4},()=>({type:'base',width_in:48}))});
}
while(b.walls.length<200){const n=b.walls.length;wall([1000+n*3,40],[1000+n*3,50]);}
b.runs.push({id:'run:10',kind:'island',host:{floor:'room'},at:[10,10],rotation:37,
 elements:[{type:'sink',width_in:36},{type:'dishwasher',width_in:24},{type:'base',width_in:18,variant:'drawers'}]});
assert.equal(b.walls.length,200);assert.equal(b.runs.length,11);
for(const r of b.runs.slice(0,3))assert.equal(wallFaceLine(b,r.host).walls.length,3);
const finish=new THREE.MeshStandardMaterial();
const ctx={THREE,boxGeometry:(...d)=>new THREE.BoxGeometry(...d),bakeMatrix:(g,m)=>g.applyMatrix4(m),
 mergeParts:parts=>{const gs=parts.map(g=>g.index?g.toNonIndexed():g),merged=mergeGeometries(gs);for(const g of new Set([...parts,...gs]))g.dispose();return merged;},
 mesh:(parent,geometry,material)=>{const o=new THREE.Mesh(geometry,material);parent.add(o);return o;},tagPart:o=>o,
 mat:()=>finish,kindMat:()=>finish,kindRef:()=>null,surfaceRef:()=>null,use(){},batch(){},dark:finish,glass:finish,red:()=>finish};
let meshes=0,triangles=0;
function dragFrame(){
 normalizeRuns(b);
 const corners=runCorners(b);
 for(const r of b.runs)assert.deepEqual(runFit(b,r,corners),[]);
 const group=new THREE.Group();
 buildKitchenRuns(ctx,{building:b,runs:b.runs,level:b.levels[0],group,tier:'high'}).merge();
 meshes=0;triangles=0;
 group.traverse(o=>{if(o.isMesh){meshes++;triangles+=(o.geometry.index?.count??o.geometry.attributes.position.count)/3;o.geometry.dispose();}});
}
function average(fn,n){const start=performance.now();for(let i=0;i<n;i++)fn();return (performance.now()-start)/n;}
// Best of rounds: a parallel test run can pause any one round; the frame math is gated, the full drag is reported.
function best(fn,n,rounds=5){return Math.min(...Array.from({length:rounds},()=>average(fn,n)));}
function frameMath(){normalizeRuns(b);const corners=runCorners(b);for(const r of b.runs)runFit(b,r,corners);}
// Compile/warm the real paths before measuring steady interactive work.
for(let i=0;i<10;i++)wallFaceLine(b,b.runs[i].host);
for(let i=0;i<3;i++)dragFrame();
const line=best(()=>wallFaceLine(b,b.runs[0].host),100);
const corners=best(()=>runCorners(b),10);
const math=best(frameMath,5);
const drag=best(dragFrame,3);
assert.ok(meshes>0&&triangles>0,'benchmark must build actual kitchen meshes');
console.log(`200 walls / 10 runs (3 across splits) + 1 island, High geometry: wallFaceLine ${line.toFixed(3)} ms; runCorners ${corners.toFixed(3)} ms; frame math ${math.toFixed(3)} ms; drag frame (reported) ${drag.toFixed(3)} ms; ${meshes} meshes / ${triangles} triangles`);
assert.ok(line<5,`wallFaceLine best ${line} ms exceeds 5 ms`);
assert.ok(corners<25,`runCorners best ${corners} ms exceeds 25 ms`);
assert.ok(math<50,`drag frame math best ${math} ms exceeds 50 ms`);
finish.dispose();
"""


if __name__ == '__main__':
    if not shutil.which('node'):
        raise SystemExit('Node is required for the performance gate.')
    sys.exit(run(DRIVER))
