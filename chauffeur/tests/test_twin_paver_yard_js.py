"""Run the paver yard surface, ownership and bake receiver under Node."""
import json
import sys
from test_twin_ground_js import PREFIX, ROOT
from twin_editor_dom import run_node

DRIVER = PREFIX + r"""
const THREE=await import(three);
const {buildYard,yardPartKeys}=await import(file('static/twin/twin_yard.js'));
const {paverLayout,paverEstimate,PAVER_DEFAULTS}=await import(file('static/twin/paver_layout.js'));
const {paverGeometry}=await import(file('static/twin/paver_geometry.js'));
const {pathPresets,pathSurfacePolygons,pathBoundaries}=await import(file('static/twin/path_shapes.js'));
const {terrainSlabGeometry}=await import(file('static/twin/twin_terrain_mesh.js'));
const {atlasMesh}=await import(file('static/twin/bake/atlas.js'));
const {groundAt}=await import(file('static/twin/twin_ground.js'));
const {yardSurfaceTopAt}=await import(file('static/twin/yard_surface.js'));
const path={id:'walk',kind:'path',points:[[2,5],[14,5]],width:5,material:'paving',pavers:{...PAVER_DEFAULTS}};
const plan=h=>({buildings:[],site:{hardscape:[h]}});
const meshes=async(h,p=plan(h))=>(await buildYard(p,kit,'low')).group.children.filter(o=>o.userData.yardPart==='hardscape');
const triangles=g=>(g.index?.count||g.attributes.position.count)/3;
assert.deepEqual(pathPresets.paver.pavers,PAVER_DEFAULTS);
{
 const angle=32.5*Math.PI/180,x=20*Math.cos(angle),y=20*Math.sin(angle);
 const h={kind:'path',points:[[x,-y],[0,0],[x,y]],width:4,edging:'curb',elevation:.4};
 const tip=pathBoundaries(h,.5).left[1];
 assert.ok(tip[0]<-4.5,'65 degree mitre extends beyond the old path rejection margin');
 assert.ok(Math.abs(yardSurfaceTopAt(plan(h),...tip)-.95)<1e-8,'outer curb tip resolves to the elevated curb top');
}
{
 const h={...path,points:[[0,0],[10,0],[20,0]],width:4,widths:[4,4,10],width_blend:'straight',edging:'curb'};
 const curbs=(await meshes(h)).filter(o=>o.material.name==='patio_concrete');
 assert.ok(curbs.length);
 const vertices=curbs.flatMap(o=>{const a=o.geometry.attributes.position;return Array.from({length:a.count},(_,i)=>[a.getX(i),-a.getZ(i)]);});
 for(const [x,half] of [[0,2],[10,2],[20,5]])for(const sign of [-1,1])for(const offset of [0,.5])
  assert.ok(vertices.some(v=>Math.abs(v[0]-x)<1e-6&&Math.abs(v[1]-sign*(half+offset))<1e-6),'curb follows flare');
 const changed={...h,widths:[4,4,8]};
 assert.notEqual(yardPartKeys(plan(h),kit,'low').hardscape,yardPartKeys(plan(changed),kit,'low').hardscape);
}
const blocks=await meshes(path),layout=paverLayout(path);
assert.equal(paverGeometry(plan(path),path,layout).userData.paverPath,true);
assert.equal(blocks.length,1,'one surface and no continuous slab');
assert.equal(triangles(blocks[0].geometry),layout.pavers.length*18,'bevelled rectangular prism: 2 top, 8 bevel, 8 side triangles (no bottom: it stands in the ground)');
assert.ok(blocks[0].userData.snapRanges.every(r=>r.kind==='hardscape'&&r.pieceId==='walk'));
assert.ok(atlasMesh(blocks[0]),'merged pavers receive bake exactly like the slab');
assert.ok(blocks[0].geometry.attributes.normal&&blocks[0].geometry.attributes.uv);
// Each stone's top carries exactly one tile of its material, edge to edge (owner, 2026-11-18).
{
 const g=paverGeometry(plan(path),path,layout,[3,5]),uv=g.attributes.uv,top=[];
 for(let i=0;i<6;i++)top.push([uv.getX(i),uv.getY(i)]);
 const span=k=>Math.max(...top.map(v=>v[k]))-Math.min(...top.map(v=>v[k])),bevel=.25/12/2;
 assert.ok(Math.abs(span(0)-3*(1-2*bevel))<1e-4&&Math.abs(span(1)-5*(1-2*bevel))<1e-4,`top uv spans one tile: ${span(0)} ${span(1)}`);
 assert.ok(top.every(([u,v])=>u>0&&u<3&&v>0&&v<5),'top uv inside the tile');
}
// Follow the ground: on a slope each corner sits on the ground under it; Level stays flat.
{
 const slope={buildings:[],site:{hardscape:[path],terraces:[{polygon:[[0,7],[20,7],[20,20],[0,20]],height:-2,blend:6}]}};
 assert.ok(Math.abs(groundAt(slope,2,4)-groundAt(slope,2,6))>1e-3,'the walk crosses the pad blend');
 const tops=h=>{const g=paverGeometry(slope,h,paverLayout(h)),a=g.attributes.position;return Array.from({length:6},(_,i)=>a.getY(i));};
 const follow=tops(path),flat=tops({...path,pavers:{...path.pavers,lay:'level'}});
 assert.ok(Math.max(...follow)-Math.min(...follow)>1e-3,'stones tilt with the ground');
 assert.ok(Math.max(...flat)-Math.min(...flat)<1e-9,'level stones stay flat');
}
for(const joint of ['grass','none','sand','gravel']){
 const h={...path,pavers:{...path.pavers,joint}},m=await meshes(h);
 assert.equal(m.length,['sand','gravel'].includes(joint)?2:1,joint);
 if(joint==='sand')assert.ok(m.some(o=>o.material.color.getHexString()==='cdb994'&&o.material.roughness===.95));
 if(joint==='gravel')assert.ok(m.some(o=>o.material.name==='base'));
}
const slotted=await meshes({...path,pavers:{...path.pavers,joint:'gravel'},materials:{joint:{id:'patio_concrete',color:'#cc1122'}}});
assert.ok(slotted.some(o=>o.material.color.getHexString()==='cc1122'),'joint slot resolved');
assert.ok((await meshes({...path,edging:'curb'})).length>1,'curbs retained');
for(const elevation of [0,1]){
 const h={...path,elevation},p=plan(h);p.site.terraces=[{polygon:[[0,0],[20,0],[20,10],[0,10]],height:-2,blend:0}];
 const m=(await meshes(h,p))[0],a=m.geometry.attributes.position,ys=Array.from({length:a.count},(_,i)=>a.getY(i));
 assert.ok(Math.abs(Math.max(...ys)-(groundAt(p,...layout.pavers[0].centre)+elevation+1/12))<1e-6);
 assert.ok(Math.abs(Math.min(...ys)-(-2+elevation-2/12))<1e-6);
}
const old={...path};delete old.pavers;
// Query the same bevelled top triangles as the real mesh, including level
// stones over sloped grade. A grass joint is not a solid slab.
for(const lay of ['ground','level']){
 const h={...path,elevation:.4,pavers:{...path.pavers,lay,joint:'grass',gap_in:6}};
 const p=plan(h);p.site.terraces=[{polygon:[[0,7],[20,7],[20,20],[0,20]],height:-2,blend:6}];
 const geo=paverGeometry(p,h,paverLayout(h)),a=geo.attributes.position;
 const mesh=new THREE.Mesh(geo,new THREE.MeshBasicMaterial({side:THREE.DoubleSide}));mesh.updateMatrixWorld(true);
 for(const triangle of [0,1,4,5,8,9]){
   const centre=new THREE.Vector3();for(let j=0;j<3;j++)centre.add(new THREE.Vector3().fromBufferAttribute(a,triangle*3+j).multiplyScalar(1/3));
   const ray=new THREE.Raycaster(new THREE.Vector3(centre.x,10,centre.z),new THREE.Vector3(0,-1,0));
   const hit=ray.intersectObject(mesh)[0];assert.ok(hit);
   const actual=yardSurfaceTopAt(p,centre.x,-centre.z);
   assert.ok(actual!==null&&Math.abs(actual-hit.point.y)<1e-5,`${lay} triangle ${triangle}: ${actual} != mesh ${hit.point.y} at ${centre.toArray()} stone ${JSON.stringify(paverLayout(h).pavers[0])}`);
 }
 const plain=plan({...h,pavers:{...h.pavers,lay:'ground'}});
 assert.equal(yardSurfaceTopAt(plain,3.25,5),null,'gap between 2 ft stones is bare grass');
}
const slab=await meshes(old),expected=pathSurfacePolygons(old).map(p=>terrainSlabGeometry(plan(old),p,'low',0,.3));
assert.equal(slab.length,1);assert.equal(triangles(slab[0].geometry),expected.reduce((n,g)=>n+triangles(g),0));assert.ok(atlasMesh(slab[0]));
const refused={...path,points:[[0,0],[13.75,0],[13.75,13.75]],smooth:true,width:5,pavers:{...path.pavers,length_in:2,width_in:2,gap_in:0}};
assert.ok(27.5*5*36<=5000&&paverEstimate(refused)>5000,'raw server estimate passes; smoothed client estimate refuses');
let warnings=0;const warn=console.warn;console.warn=()=>warnings++;
try{const m=await meshes(refused);assert.equal(m.length,1);assert.ok(triangles(m[0].geometry)>0);await meshes(structuredClone(refused));assert.equal(warnings,1);}finally{console.warn=warn;}
assert.notEqual(yardPartKeys(plan(path),kit,'low').hardscape,yardPartKeys(plan(old),kit,'low').hardscape,'paver edits invalidate hardscape');
console.log('Paver yard: geometry, joints, slots, curb, grade, legacy slab, cap fallback and atlas passed');
"""

if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'flat': {}, 'kit': kit}, timeout=180)
    print(output)
    sys.exit(code or 0)
