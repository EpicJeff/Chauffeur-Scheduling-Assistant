"""Raycast real merged yard wall/stair receivers and resolve their pad edges."""
import json
import sys
from pathlib import Path
from twin_editor_dom import run_node
from test_twin_retaining_wall_js import PREFIX

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PREFIX + r"""
const THREE = await import(three);
const {buildYard} = await import(file('static/twin/twin_yard.js'));
const {padEdgeOfHit} = await import(file('static/twin/editor/terrain_tools.js'));
const {buildPadEdge,stairTopLift,padStairFall}=await import(file('static/twin/pad_edge_geometry.js'));
const {createHash}=await import('node:crypto');
const fp={id:'frozen',polygon:[[0,0],[4,0],[4,4],[0,4]],height:3,blend:0,
 edges:[{edge:'sharp',stair:{riser_in:7,tread_in:11}},{edge:'slope'},{edge:'sharp'},{edge:'slope'}]};
const stairsPlan={site:{terraces:[fp],hardscape:[{kind:'patio',polygon:[[0,0],[4,0],[4,1],[0,1]],elevation:0}]}};
const goldens=['bcb1870811b91df6b6daed64db8933079bd8636ac51d4e8038f198544361ca01',
 '837f07e388a87564b99ad973d2976bc8dda085bd7c322b0a33ebff178900243c',
 '91adb3fb1fcbd9ec604ba16216262556cd11a21f3d638ece6b83e01072173370'];
for(const [i,lift] of [null,0,6].entries()){
 if(lift===null)delete fp.edges[0].stair.above_in;else fp.edges[0].stair.above_in=lift;
 const h=createHash('sha256');
 buildPadEdge(stairsPlan,fp,0,(g,part)=>{h.update(part);for(const k of Object.keys(g.attributes).sort())h.update(Buffer.from(g.attributes[k].array.buffer));if(g.index)h.update(Buffer.from(g.index.array.buffer));g.dispose();});
 assert.equal(h.digest('hex'),goldens[i],'flat stair geometry equal to HEAD');
 assert.deepEqual(stairTopLift(stairsPlan,fp,0),{inches:lift??3.6,source:lift===null?'patio':'manual'});
}
delete fp.edges[0].stair.above_in;fp.rise_ft=[0,2,1,-1];
assert.equal(padStairFall(fp,0),24);assert.equal(padStairFall(fp,3),12);
// Patio touches the high end of the sloped edge; match its base against hi=5.
stairsPlan.site.hardscape[0].polygon=[[3.9,0],[4,0],[4,1],[3.9,1]];
const lift=stairTopLift(stairsPlan,fp,0);assert.equal(lift.source,'patio');assert.ok(Math.abs(lift.inches-3.6)<.001);
fp.edges[0].stair.above_in=6;
const tops=[],parts=[];buildPadEdge(stairsPlan,fp,0,(g,part)=>parts.push({g,part}),(poly,top)=>tops.push(top));
assert.ok(Math.abs(Math.max(...tops)-(5.5+.25/12))<1e-8,'level top at high corner plus lift');
const pos=parts.find(p=>p.part==='tread').g.attributes.position;
assert.ok(Math.abs(Math.max(...Array.from({length:pos.count},(_,i)=>pos.getY(i)))-(5.5+.25/12))<1e-6);
const {collectCapSurfaces,createCapSurfaceIndex}=await import(file('static/twin/sky/wet_caps.js'));
const caps=collectCapSurfaces(stairsPlan);assert.ok(caps.some(c=>Math.abs(c.top-(5.5+.25/12))<1e-8),'wet stair cap reads lifted top');
assert.ok(createCapSurfaceIndex(stairsPlan)(2,-.1,20).length,'wet cap bounds retain sloped flight');
parts.forEach(p=>p.g.dispose());
// A slope is not a lift: the untreaded inset body still reaches the high corner.
fp.edges[0].stair={riser_in:7,tread_in:11,treads:false,above_in:0};
stairsPlan.site.hardscape=[];
const bareParts=[],bareTops=[];
buildPadEdge(stairsPlan,fp,0,(g,part)=>bareParts.push({g,part}),(poly,top)=>bareTops.push({poly,top}));
const inset=bareParts[0].g.attributes.position,level=5+.25/12;
const insetTop=Array.from({length:inset.count},(_,i)=>inset.getY(i)).filter(y=>y>0);
assert.ok(insetTop.length);assert.ok(insetTop.every(y=>Math.abs(y-level)<1e-6),'entire inset top is level at high corner');
assert.ok(bareTops.some(s=>Math.abs(s.top-level)<1e-9),'untreaded high top emits a receiver');
assert.ok(!bareParts.some(({g})=>Math.abs(Math.max(...Array.from(g.attributes.position.array).filter((_,i)=>i%3===1))-(3+.25/12))<1e-6),'no body tops out at the low corner');
bareParts.forEach(p=>p.g.dispose());
// Outside grade at 4 ft must yield the 1 ft flight from the high (5 ft)
// corner, rather than a 2 ft drop from incorrectly seeding flightLow at 3 ft.
fp.edges[0].stair={riser_in:7,tread_in:11,treads:true,above_in:0};
const grade={id:'outside',polygon:[[-2,-10],[6,-10],[6,-.000001],[-2,-.000001]],height:4,blend:0,
 edges:Array.from({length:4},()=>({edge:'sharp'}))};
const gradePlan={site:{terraces:[fp,grade]}},flightTops=[];
buildPadEdge(gradePlan,fp,0,g=>g.dispose(),(_poly,top)=>flightTops.push(top));
assert.equal(new Set(flightTops.map(top=>Math.round(top*1e6))).size,Math.ceil(12/7),'one-foot drop gives two level tread elevations');
const pad = {id:'edge-pad',polygon:[[0,0],[8,0],[8,8],[0,8]],height:3,blend:0,
  edges:[{edge:'slope'},{edge:'sharp',wall:{material:'block',cap:{thickness_in:2}}},
    {edge:'sharp',stair:{riser_in:7,tread_in:11,treads:true,rail:{style:'pickets'}}},{edge:'sharp'}]};
const plan = {units:'ft',buildings:[],materials:{},site:{terraces:[pad]}};
const {group} = await buildYard(plan,input.kit,'low');
group.updateMatrixWorld(true);
const resolved = new Set();
group.traverse(mesh => {
  if (!mesh.isMesh || mesh.userData.yardPart !== 'retaining_walls') return;
  const ranges = mesh.userData.snapRanges || mesh.geometry.userData.snapRanges;
  assert.ok(ranges?.length,'real merged receivers retain ranges');
  // Shoot at each real triangle from its outward normal, allowing merged parts
  // in front to win just as they do in the picker.
  const pos=mesh.geometry.attributes.position, index=mesh.geometry.index;
  for(const range of ranges) for(let offset=range.start;offset<range.start+range.count;offset+=3){
    const vertices=[0,1,2].map(i=>new THREE.Vector3().fromBufferAttribute(pos,index?index.getX(offset+i):offset+i).applyMatrix4(mesh.matrixWorld));
    const triangle=new THREE.Triangle(...vertices),normal=triangle.getNormal(new THREE.Vector3());
    if(normal.lengthSq()<.5)continue;
    const centre=triangle.getMidpoint(new THREE.Vector3());
    const hit=new THREE.Raycaster(centre.clone().addScaledVector(normal,.01),normal.clone().negate(),0,.02).intersectObject(mesh)[0];
    if(!hit)continue;
    const edge=padEdgeOfHit(hit);assert.equal(edge?.id,pad.id,JSON.stringify({face:hit.faceIndex,ranges}));
    resolved.add(`${edge.edge}:${edge.part}`);
  }
  const hit={object:mesh,faceIndex:ranges[0].start/3};
  const expected=padEdgeOfHit(hit),saved=mesh.userData.snapRanges;
  delete mesh.userData.snapRanges;assert.deepEqual(padEdgeOfHit(hit),expected,'geometry range fallback');mesh.userData.snapRanges=saved;
});
for(const part of ['1:face','1:cap','2:riser','2:tread','2:rail'])assert.ok(resolved.has(part),`raycast ${part}`);
const plain=new THREE.Mesh(new THREE.BoxGeometry(),new THREE.MeshBasicMaterial());
plain.userData={kind:'retaining_wall',pieceId:pad.id,part:'edge:1:face'};
assert.deepEqual(padEdgeOfHit({object:plain,faceIndex:0}),{id:pad.id,edge:1,part:'face'});
plain.userData={kind:'terrain',pieceId:pad.id,part:'edge:1:face'};
assert.equal(padEdgeOfHit({object:plain,faceIndex:0}),null);
assert.equal(padEdgeOfHit(null),null);
// Geometry semantics for sloped flights belong to task 2; existing wall,
// stair and rail builders must still produce finite geometry in task 1.
pad.rise_ft=[0,1,2,-1];pad.blends=[0,2,4,6];
const slopedYard=await buildYard(plan,input.kit,'low');let slopedMeshes=0;
slopedYard.group.traverse(mesh=>{if(!mesh.isMesh)return;slopedMeshes++;
 assert.ok(Array.from(mesh.geometry.attributes.position.array).every(Number.isFinite),'sloped pad edge geometry stays finite');});
assert.ok(slopedMeshes);
console.log('Passed: real merged wall face/cap and stair riser/tread/rail raycasts, geometry fallback, unmerged and non-pad hits');
"""

if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'kit': kit})
    print(output)
    sys.exit(code or 0)
