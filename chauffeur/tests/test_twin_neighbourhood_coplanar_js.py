"""Check overlapping, same-facing surfaces on the generated traced street."""
import json
import sys

from twin_editor_dom import run_node
from twin_neighbourhood_template_gate import DRIVER_SETUP, ROOT, template_kit


DRIVER = DRIVER_SETUP + r"""
const {typePlan}=await import(file('static/twin/neighbourhood/types.js'));
const {loadKits}=await import(file('static/twin/neighbourhood/kits.js'));
const {kitColours}=await import(file('static/twin/neighbourhood/kit.js'));
const {extractExterior}=await import(file('static/twin/neighbourhood/bake.js'));
const {PICK_LAYER}=await import(file('static/twin/twin_generator.js'));
const ft=.3048, tolerance=.005, minArea=.01;
const garageProbes=[[1.206,-28.776],[10.883,-28.658]];

function verticalHit(faces,[x,y],height,direction) {
 const ray=new THREE.Ray(new THREE.Vector3(x,height,-y),new THREE.Vector3(0,direction,0));
 const point=new THREE.Vector3();
 const heights=faces.flatMap(({points})=>ray.intersectTriangle(...points,true,point)?[point.y]:[]);
 return direction>0?Math.min(...heights):Math.max(...heights);
}

function garageContacts(body,{roof,wall,beam,post}) {
 for(const point of garageProbes) {
  const shingle=verticalHit(roof.filter(f=>f.id==='entry-gable'),point,20,-1);
  const cap=verticalHit(wall.filter(f=>f.id==='main-w0'),point,20,-1);
  assert.ok(shingle-cap>.10&&shingle-cap<.16,`main-w0 cap must sit inside the roof slab at ${point}`);
 }
 const porch=body.porches.find(p=>p.id==='entry-porch');
 assert.equal(porch.columns.length,2);
 for(const [i,{at}] of porch.columns.entries()) {
  const underside=verticalHit(beam.filter(f=>f.id===porch.id),at,5,1);
  const top=verticalHit(post.filter(f=>f.id===`post:${porch.id}:${i}`),at,15,-1);
  assert.ok(Math.abs(underside-top)<.005,`entry post ${i} must meet its beam underside`);
 }
}

function faceKind(range, material) {
 const part=range.bakePart||range.part;
 if(part==='porch-beam')return 'beam';
 if(range.kind==='porch_post'&&part==='column')return 'post';
 if(range.kind==='wall'&&['siding','interior_wall','cladding'].includes(material.name))return 'wall';
 if(['gable-skin','gable-end-wall','roof-step','dormer-wall'].includes(part)||
    range.kind==='roof'&&['siding','interior_wall'].includes(material.name))return 'wall';
 if(material.name==='roof')return 'roof';
}

function collectFaces(twin) {
 const faces={roof:[],wall:[],beam:[],post:[]};
 twin.root.updateMatrixWorld(true);
 twin.root.traverseVisible(mesh=>{
  if(!mesh.isMesh||mesh.layers.isEnabled(PICK_LAYER))return;
  for(let object=mesh;object;object=object.parent)
   if(object.userData.viewingWalls==='cut'||object.name==='gableCut'||object.userData.ghost)return;
  const {index,attributes:{position}}=mesh.geometry;
  const total=index?.count??position.count;
  const ranges=mesh.userData.snapRanges||mesh.geometry.userData.snapRanges||
   [{...mesh.userData,start:0,count:total}];
  const groups=Array.isArray(mesh.material)?mesh.geometry.groups:[{start:0,count:total,materialIndex:0}];
  for(const range of ranges)for(const group of groups) {
   const material=Array.isArray(mesh.material)?mesh.material[group.materialIndex]:mesh.material;
   const kind=faceKind(range,material);
   if(!kind||range.ghost)continue;
   const start=Math.max(range.start,group.start),end=Math.min(range.start+range.count,group.start+group.count);
   for(let i=start;i<end;i+=3) {
    const points=[i,i+1,i+2].map(j=>new THREE.Vector3().fromBufferAttribute(position,index?index.getX(j):j)
     .applyMatrix4(mesh.matrixWorld).divideScalar(ft));
    const normal=points[1].clone().sub(points[0]).cross(points[2].clone().sub(points[0]));
    if(normal.lengthSq()<1e-14)continue;
    normal.normalize();
    if(['roof','wall'].includes(kind)&&normal.y<=1e-5)continue;
    const box=new THREE.Box3().setFromPoints(points);
    faces[kind].push({points,normal,box,id:range.pieceId,material:material.userData.materialId||material.name});
   }
  }
 });
 return faces;
}

const cross=(a,b,p)=>(b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0]);
const area2=poly=>poly.reduce((sum,a,i)=>sum+cross([0,0],a,poly[(i+1)%poly.length]),0);
function intersection(poly, clip) {
 const sign=Math.sign(area2(clip));
 for(const [i,a] of clip.entries()) {
  if(!poly.length)break;
  const b=clip[(i+1)%clip.length], output=[];
  let last=poly.at(-1), from=sign*cross(a,b,last);
  for(const point of poly) {
   const to=sign*cross(a,b,point);
   if((from>=0)!==(to>=0))output.push(last.map((v,k)=>v+(point[k]-v)*from/(from-to)));
   if(to>=0)output.push(point);
   last=point;
   from=to;
  }
  poly=output;
 }
 return poly;
}

function overlaps(first,second,{probes=[],distinctMaterials=true}={}) {
 const found=new Map();
 for(const a of first) {
  const {x,y,z}=a.normal;
  // Drop the dominant axis. Divide the projected area by the corresponding
  // normal component to recover square feet on the actual surface.
  const scale=Math.max(Math.abs(x),Math.abs(y),Math.abs(z));
  const project=p=>scale===Math.abs(y)?[p.x,-p.z]:scale===Math.abs(x)?[-p.z,p.y]:[p.x,p.y];
  const subject=a.points.map(project);
  const bounds=a.box.clone().expandByScalar(tolerance);
  for(const b of second) {
   if((distinctMaterials&&a.material===b.material)||!bounds.intersectsBox(b.box)||a.normal.dot(b.normal)<1-1e-7)continue;
   if(b.points.some(p=>Math.abs(a.normal.dot(p.clone().sub(a.points[0])))>tolerance))continue;
   const polygon=intersection(subject,b.points.map(project));
   const area=Math.abs(area2(polygon))/2/scale;
   if(area<1e-8)continue;
   const key=JSON.stringify([a.id,b.id,a.material,b.material]);
   if(!found.has(key))found.set(key,{parts:[a.id,b.id],materials:[a.material,b.material],area:0,probes:new Set()});
   const row=found.get(key);
   row.area+=area;
   if(scale===Math.abs(y))for(const [i,point] of probes.entries()) {
    const sign=Math.sign(area2(polygon));
    if(polygon.every((p,j)=>sign*cross(p,polygon[(j+1)%polygon.length],point)>=-1e-8))row.probes.add(i+1);
   }
  }
 }
 return [...found.values()].filter(row=>row.area>minArea).map(row=>({...row,area:+row.area.toFixed(4),probes:[...row.probes]}));
}

const {kits,templates:kitTemplates,problems}=await loadKits(url=>JSON.parse(readFileSync(url,'utf8')));
assert.deepEqual(problems,[]);
assert.equal(input.templates.length,16);
for(const template of input.templates) {
 const [kitId]=[...kitTemplates].find(([,rows])=>rows.some(row=>row.id===template.id));
 const colours=kitColours(kits.get(kitId),template.id);
 const limit=T.axisLimit(template,'y')*template.depth_ft;
 for(const [fit,depth] of [['authored',0],['min',-limit],['max',limit]]) {
  const plan=typePlan({id:template.id,own:true,template,spec:{template:template.id,
   delta:[0,depth],colours,optional:template.optional.map(o=>o.id)}});
  await test(template.id+' '+fit+' coplanar faces',async()=>{
   const twin=buildTwin(plan,input.kit,'high',{viewing:true,exteriorBake:true});
   let slots=[];
   try {
    await twin.ready;
    const faces=collectFaces(twin), {roof,wall,beam,post}=faces;
    assert.ok(roof.length&&wall.length,'the generated roof and wall faces must be surveyed');
    const probes=template.id==='suburban_garage_c'&&fit==='authored'?garageProbes:[];
    if(probes.length)assert.ok(beam.length&&post.length,'the reported porch framing must be surveyed');
    const roofContacts=overlaps(wall,roof,{probes});
    // Framing can share the trim material and still fight because its
    // independent UVs and normals produce different shading.
    const postContacts=overlaps(post,beam,{distinctMaterials:false});
    slots=Object.values(extractExterior(twin,plan,'high'));
    const triangles=slots.reduce((sum,g)=>sum+(g.index?.count??g.attributes.position.count)/3,0);
    console.log('COPLANAR '+JSON.stringify({id:template.id,fit,roofContacts,postContacts,triangles,draws:slots.length}));
    assert.deepEqual([...roofContacts,...postContacts],[],'exposed surfaces share a plane');
    if(probes.length)garageContacts(plan.buildings[0],faces);
   } finally {slots.forEach(g=>g.dispose());disposeBuiltTwin(twin);}
  });
 }
}
console.log(`${passed} coplanar checks passed; ${failed} failed`);
if(failed)process.exitCode=1;
"""


def main():
    directory = ROOT / 'static/twin/neighbourhood/templates'
    templates = [json.loads(path.read_text(encoding='utf-8')) for path in sorted(directory.glob('*.json'))
                 if not path.name.endswith('.trace.json')]
    code, output = run_node(DRIVER, dict(root=ROOT.as_posix(), kit=template_kit(), templates=templates), timeout=240)
    print(output, end='')
    assert code is not None, 'Node is required'
    return code


if __name__ == '__main__':
    sys.exit(main())
