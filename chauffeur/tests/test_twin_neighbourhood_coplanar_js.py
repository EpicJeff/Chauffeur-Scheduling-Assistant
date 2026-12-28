"""Check overlapping surfaces on the generated traced street."""
import sys

from twin_neighbourhood_template_gate import DRIVER_SETUP, run_template_shards


LOADER, IMPORTS = DRIVER_SETUP.split("const THREE=", 1)
DRIVER = LOADER + r"""
// Observe the original perimeter of every recessed triangle. That includes
// any cut shared with an untouched cap in the next wall panel or triangle.
const capEdges=[];
registerHooks({load(url,ctx,next){
 const loaded=next(url,ctx);
 if(url!==file('static/twin/twin_generator.js'))return loaded;
 const source=String(loaded.source);
 const anchor='        cuts.set(i,triangles);';
 assert.equal(source.split(anchor).length,2,'unique cap recess observation point');
 return {...loaded,source:source.replace(anchor,`
        for(const {points:poly,depth} of triangles)if(depth){
          const placement=new THREE.Matrix4().makeRotationY((b.rotation||0)*Math.PI/180)
            .setPosition(local.roof.position);
          const ring=poly.map(([u,v])=>{
            const [x,y,z]=points[0].map((n,k)=>(1-u-v)*n+u*points[1][k]+v*points[2][k]);
            return new THREE.Vector3(x,z,-y).applyMatrix4(placement);
          });
          globalThis.observeCapEdges(activePiece.pieceId,ring);
        }
`+anchor)};
}});
globalThis.observeCapEdges=(id,ring)=>ring.forEach((a,i)=>capEdges.push({id,a,b:ring[(i+1)%ring.length]}));
""" + "const THREE=" + IMPORTS + r"""
const {typePlan}=await import(file('static/twin/neighbourhood/types.js'));
const {loadKits}=await import(file('static/twin/neighbourhood/kits.js'));
const {kitColours}=await import(file('static/twin/neighbourhood/kit.js'));
const {extractExterior}=await import(file('static/twin/neighbourhood/bake.js'));
const {PICK_LAYER}=await import(file('static/twin/twin_generator.js'));
const {porchRoofEdges,rakeSides,framingLineAt}=await import(file('static/twin/porch_beams.js'));
const ft=.3048, tolerance=.005, minArea=.01;
const garageProbes=[[1.206,-28.776],[10.883,-28.658]];
const ledgeProbes={
 neo_traditional_d:['main-w4','mudroom-hip',[.94,.08]],
 // Probe the exposed garage eave ahead of the entry roof's new valley.
 suburban_garage_a:['garage-w3-1','garage-gable',[.02,-6.65]],
 suburban_1990s_e:['garage-w3-1','garage-roof',[.06,-.14]],
};
// Existing conditions in landed templates, in all three depth fits. Compare
// exact wall and roof-side names so a new finding cannot extend a pin.
const rimPins={
 suburban_1990s_d:['garage-double-w0','main-w0','main-w0-1'],
};
const openRakePins={
 contemporary_farmhouse_b:['inset-porch-shed:x0','inset-porch-shed:x1'],
 contemporary_farmhouse_c:['front-porch-shed:x0','front-porch-shed:x1'],
 craftsman_a:['porch-shed:x0','porch-shed:x1'],
 craftsman_b:['entry-shed:x0','entry-shed:x1','wrap-front-shed:x0','wrap-return-shed:y1'],
 craftsman_c:['porch-shed:x0','porch-shed:x1'],
 neo_traditional_b:['porch-sweep:x0','porch-sweep:x1'],
 suburban_1990s_a:['porch-front-roof:x0'],
 suburban_1990s_d:['garage-skirt:x0'],
 suburban_garage_a:['entry-shed:x0'],
};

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

function ledgeContact(body,{roof,wall},[wallId,roofId,offset]) {
 const point=body.walls.find(w=>w.id===wallId).from.map((n,i)=>n+offset[i]);
 const shingle=verticalHit(roof.filter(f=>f.id===roofId),point,40,-1);
 const cap=verticalHit(wall.filter(f=>f.id===wallId),point,40,-1);
 assert.ok(shingle-cap>.01&&shingle-cap<.25,`${wallId} must terminate inside ${roofId} at ${point}`);
}

function openShedRakes(body,{beam,wallSide}) {
 const findings=[];
 for(const row of porchRoofEdges(body,body.roof.sections,{fitPosts:true})) {
  const {porch,owner,section,side,axis,other,low,high}=row;
  if(section.kind!=='shed'||owner.porch_beam===false||!rakeSides(section).includes(side))continue;
  const sign=side.endsWith('0')?-1:1;
  for(const fraction of [.2,.5,.8]) {
   const u=low+(high-low)*fraction, p=[];
   p[other]=u;p[axis]=framingLineAt(row,u);
   const beamTop=verticalHit(beam.filter(f=>f.id===porch.id),p,100,-1);
   const roofBottom=R.heightAt([section],...p)+(body.base||0)-.26;
   if(!Number.isFinite(beamTop)||roofBottom-beamTop<.08)continue;
   const origin=new THREE.Vector3(p[0],(roofBottom+beamTop)/2,-p[1]);
   const outward=axis?new THREE.Vector3(0,0,-sign):new THREE.Vector3(sign,0,0);
   const ray=new THREE.Ray(origin.addScaledVector(outward,.4),outward.clone().negate());
   const hit=new THREE.Vector3();
   if(!wallSide.some(f=>f.id===section.id&&ray.intersectTriangle(...f.points,true,hit)&&hit.distanceTo(origin)<.8)) {
    findings.push(`${section.id}:${side}`);
    break;
   }
  }
 }
 return findings;
}

function modernPorchContacts(body,{roof,beam},id) {
 if(id==='modern_box_a') {
  const slider=body.openings.find(o=>o.id==='front-slider');
  const carrier=body.walls.find(w=>w.id===slider.wall);
  const x=carrier.from[0]+slider.at, y=body.porches[0].columns[0].at[1];
  const underside=verticalHit(beam.filter(f=>f.id==='front-porch'),[x,y],0,1);
  assert.ok(underside>body.base+slider.head,'front porch beam projects across the slider head');
 }
 if(id==='modern_box_b') {
  const porch=body.porches.find(p=>p.id==='entry-porch');
  const wall=body.walls.find(w=>w.id==='main-w4');
  const y=wall.from[1]-wall.thickness/2-.02;
  const x=porch.columns[0].at[0];
  assert.ok(Number.isFinite(verticalHit(roof.filter(f=>f.id==='entry-shed'),[x,y],100,-1)),
   'entry roof must shelter the left recess up to the wall');
  assert.ok(Number.isFinite(verticalHit(beam.filter(f=>f.id===porch.id),[x,y],0,1)),
   'left porch beam must reach the recessed wall');
 }
}

function boulderSteps(body,steps) {
 const porch=body.porches.find(p=>p.id==='entry-porch');
 const {at:[x,y],tread_in}=porch.stairs[0],tread=tread_in/12;
 const first=verticalHit(steps,[x,y-tread/2],100,-1);
 const second=verticalHit(steps,[x,y-1.5*tread],100,-1);
 assert.ok(first<body.base+porch.floor&&first-second>.1&&second>.1,
  'two exposed steps must descend from the deck to grade');
}

function denverCorner(body,slots) {
 const w=body.walls.find(w=>w.id==='main-w3');
 const [x,y]=w.to, half=w.thickness/2;
 const material=new THREE.MeshBasicMaterial();
 const meshes=slots.filter(g=>g.userData.slot.slot==='cladding').map(g=>new THREE.Mesh(g,material));
 try {
  for(const height of [1,4,8,9.5,10.05,13,17])for(const offset of [.002,.03,.12]) {
   const z=body.base+height;
   const probes=[[[x+half+.45,z,-y+half+offset],[-1,0,0]],
    [[x+half+offset,z,-y+half+.45],[0,0,-1]]];
   for(const [origin,direction] of probes) {
    const ray=new THREE.Raycaster(new THREE.Vector3(...origin).multiplyScalar(ft),new THREE.Vector3(...direction),0,.6*ft);
    const hit=ray.intersectObjects(meshes,false)[0];
    assert.ok(hit&&Math.abs(hit.distance/ft-.45)<.001&&hit.face.normal.dot(ray.ray.direction)<-.999,
     `exterior cladding must meet at the Denver return, ${height} ft above the floor and ${offset} ft from the mitre`);
   }
  }
 } finally {material.dispose();}
}

// Intersect the whole edge with the projected roof triangles and their
// height half-spaces, then check their combined coverage for gaps.
function exposedCapEdges(roof, edges) {
 const point=p=>[p.x,-p.z], margin=.0001;
 return edges.filter(({a,b})=>{
  const length=Math.hypot(b.x-a.x,b.z-a.z);
  if(length<1e-5)return false;
  const intervals=[];
  for(const {points,normal,box} of roof) {
   if(box.min.x>Math.max(a.x,b.x)+margin||box.max.x<Math.min(a.x,b.x)-margin||
      box.min.z>Math.max(a.z,b.z)+margin||box.max.z<Math.min(a.z,b.z)-margin)continue;
   const poly=points.map(point), sign=Math.sign(area2(poly));
   const distances=poly.map((p,i)=>{
    const q=poly[(i+1)%3],scale=Math.hypot(q[0]-p[0],q[1]-p[1]);
    return v=>sign*cross(p,q,point(v))+margin*scale;
   });
   distances.push(v=>.0061-normal.dot(v.clone().sub(points[0])));
   let lo=0,hi=1;
   for(const distance of distances) {
    const from=distance(a),to=distance(b);
    if(from<0&&to<0){hi=-1;break;}
    if(from<0)lo=Math.max(lo,from/(from-to));
    if(to<0)hi=Math.min(hi,from/(from-to));
   }
   if(lo<=hi)intervals.push([lo,hi]);
  }
  let end=0;
  for(const [lo,hi] of intervals.sort(([a],[b])=>a-b)) {
   if((lo-end)*length>1e-5)break;
   end=Math.max(end,hi);
  }
  return (1-end)*length>1e-5;
 });
}

function faceKind(range, material) {
 const part=range.bakePart||range.part;
 if(range.kind==='foundation'&&range.pieceId==='foundation')return 'foundation';
 if(part==='porch-beam')return 'beam';
 if(range.kind==='porch_stair')return 'stairs';
 if(range.part==='floor'&&material.name==='siding')return 'rim';
 if(range.kind==='porch_post'&&part==='column')return 'post';
 if(range.kind==='wall'&&['siding','interior_wall','cladding'].includes(material.name))return 'wall';
 if(['gable-skin','gable-end-wall','roof-step','dormer-wall'].includes(part)||
    range.kind==='roof'&&['siding','interior_wall'].includes(material.name))return 'wall';
 if(material.name==='roof')return 'roof';
}

function collectFaces(twin) {
 const faces={roof:[],wall:[],wallSide:[],rim:[],beam:[],post:[],stairs:[],foundation:[]};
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
    if(kind==='roof'&&normal.y<=1e-5)continue;
    if(kind==='rim'&&Math.abs(normal.y)>1e-5)continue;
    const verticalWall=kind==='wall'&&Math.abs(normal.y)<=1e-5;
    if(verticalWall&&material.name==='interior_wall')continue;
    if(kind==='wall'&&!verticalWall&&normal.y<=1e-5)continue;
    const box=new THREE.Box3().setFromPoints(points);
    const bucket=verticalWall?'wallSide':kind;
    faces[bucket].push({points,normal,box,id:range.pieceId,
     material:material.userData.materialId||material.userData.bakeMaterialId||material.name});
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

function proudWallCaps({roof,wall}) {
 const down=new THREE.Vector3(0,-1,0), ray=new THREE.Ray(), hit=new THREE.Vector3();
 const project=face=>face.points.map(p=>[p.x,-p.z]);
 const roofs=roof.map(face=>({...face,plan:project(face)}));
 const findings=new Map();
 let rays=0;
 for(const face of wall) {
  const plan=project(face);
  const overlapping=roofs.filter(({box})=>box.min.x<=face.box.max.x&&box.max.x>=face.box.min.x&&
   box.min.z<=face.box.max.z&&box.max.z>=face.box.min.z);
  // Project every up-facing wall triangle and probe inside each roof
  // overlap as well as its centre. A cap can cross only a sliver of an eave.
  const centre=poly=>poly.reduce((sum,p)=>sum.map((n,k)=>n+p[k]/poly.length),[0,0]);
  const samples=[centre(plan)];
  for(const shingle of overlapping) {
   const poly=intersection(plan,shingle.plan);
   if(poly.length<3||Math.abs(area2(poly))<1e-7)continue;
   const mid=centre(poly);
   samples.push(mid,...poly.map(p=>p.map((v,k)=>v*.99+mid[k]*.01)));
  }
  for(const [x,y] of samples) {
   ray.set(ray.origin.set(x,1000,-y),down);
   rays++;
   if(!ray.intersectTriangle(...face.points,true,hit))continue;
   const cap=hit.y;
   let surface=-Infinity,roofId;
   for(const shingle of overlapping)if(ray.intersectTriangle(...shingle.points,true,hit)&&hit.y>surface) {
    surface=hit.y;roofId=shingle.id;
   }
   const gap=cap-surface;
   // A roof within its own slab depth is a bearing contact. A separate
   // lower roof under a window head or higher gable is not a contact.
   if(gap<=.008||gap>.258)continue;
   const key=JSON.stringify([face.id,roofId]);
   if(!findings.has(key)||findings.get(key).gap<gap)
    findings.set(key,{wall:face.id,roof:roofId,gap,point:[x,y,cap].map(v=>+v.toFixed(3))});
  }
 }
 return {faces:wall.length,rays,proud:[...findings.values()].map(row=>({...row,gap:+row.gap.toFixed(3)}))};
}

function overlaps(first,second,{probes=[],distinctMaterials=true}={}) {
 const found=new Map();
 const sameMesh=first===second, planeTolerance=sameMesh?2e-5:tolerance;
 for(const a of first) {
  const {x,y,z}=a.normal;
  // Drop the dominant axis. Divide the projected area by the corresponding
  // normal component to recover square feet on the actual surface.
  const scale=Math.max(Math.abs(x),Math.abs(y),Math.abs(z));
  const project=p=>scale===Math.abs(y)?[p.x,-p.z]:scale===Math.abs(x)?[-p.z,p.y]:[p.x,p.y];
  const subject=a.points.map(project);
  const bounds=a.box.clone().expandByScalar(planeTolerance);
  for(const b of second) {
   const facing=a.normal.dot(b.normal);
   if(a===b||(distinctMaterials&&a.material===b.material)||!bounds.intersectsBox(b.box)||
      (sameMesh?Math.abs(facing):facing)<1-1e-7)continue;
   if(b.points.some(p=>Math.abs(a.normal.dot(p.clone().sub(a.points[0])))>planeTolerance))continue;
   const polygon=intersection(subject,b.points.map(project));
   const area=Math.abs(area2(polygon))/2/scale;
   if(area<(sameMesh ? .00005 : 1e-8))continue;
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
 return [...found.values()].filter(row=>row.area>(sameMesh ? .0001 : minArea))
  .map(row=>({...row,area:+row.area.toFixed(4),probes:[...row.probes]}));
}

const {kits,templates:kitTemplates,problems}=await loadKits(url=>JSON.parse(readFileSync(url,'utf8')));
assert.deepEqual(problems,[]);
let checkedEdges=0;
for(const template of input.templates) {
 const [kitId]=[...kitTemplates].find(([,rows])=>rows.some(row=>row.id===template.id));
 const colours=kitColours(kits.get(kitId),template.id);
 const limit=T.axisLimit(template,'y')*template.depth_ft;
 for(const [fit,depth] of [['authored',0],['min',-limit],['max',limit]]) {
  const plan=typePlan({id:template.id,own:true,template,spec:{template:template.id,
   delta:[0,depth],colours,optional:template.optional.map(o=>o.id)}});
  await test(template.id+' '+fit+' coplanar faces',async()=>{
   capEdges.length=0;
   const twin=buildTwin(plan,input.kit,'high',{viewing:true,exteriorBake:true});
   let slots=[];
   try {
    await twin.ready;
    const faces=collectFaces(twin), {roof,wall,wallSide,rim,beam,post,foundation}=faces;
    assert.ok(roof.length&&wall.length,'the generated roof and wall faces must be surveyed');
    if(plan.buildings[0].rooms.some(r=>r.floor_offset_ft<0)){
     assert.ok(foundation.length,'the garage and house foundation must be surveyed');
     assert.deepEqual(overlaps(foundation,foundation,{distinctMaterials:false}),[],
      'the stepped foundation has coincident faces');
    }
    const probes=template.id==='suburban_garage_c'&&fit==='authored'?garageProbes:[];
    if(probes.length)assert.ok(beam.length&&post.length,'the reported porch framing must be surveyed');
    const roofContacts=overlaps(wall,roof,{probes});
    // Framing can share the trim material and still fight because its
    // independent UVs and normals produce different shading.
    const postContacts=overlaps(post,beam,{distinctMaterials:false});
    const rimContacts=overlaps(wallSide,rim,{});
    const openRakes=openShedRakes(plan.buildings[0],faces).sort();
    slots=Object.values(extractExterior(twin,plan,'high'));
    if(template.id==='split_level_a'){
     assert.ok(beam.length&&post.length,'the arcade has built beams and piers');
     const beamSlots=slots.filter(g=>g.userData.partRanges.some(r=>r.kind==='porch-beam'));
     assert.deepEqual(beamSlots.map(g=>g.userData.slot.id),['white_plaster_02'],
      'the arcade beam bakes with the stucco finish');
    }
    await test(template.id+' '+fit+' street normals',()=>{
     const origin=new THREE.Vector3(),edge=new THREE.Vector3(),winding=new THREE.Vector3(),normal=new THREE.Vector3();
     const short=new Set(),misaligned=new Set();
     let checkedCladding=0;
     for(const g of slots) {
      const {position,normal:normals}=g.attributes, index=g.index;
      const vertex=i=>index?index.getX(i):i;
      const {slot,id}=g.userData.slot;
      // Cladding is flat, so its normals must match the winding. The other slots only
      // have to face the right way: trim is the one that reads lower, down to 0.863.
      const flat=slot==='cladding';
      for(let i=0;i<(index?.count??position.count);i+=3) {
       const a=vertex(i),b=vertex(i+1),c=vertex(i+2);
       origin.fromBufferAttribute(position,a);
       edge.fromBufferAttribute(position,b).sub(origin);
       winding.fromBufferAttribute(position,c).sub(origin).crossVectors(edge,winding);
       // Skip Float32 rounding slivers below 0.0001 sq ft for flat cladding.
       if(winding.length()/2<=(flat?1e-4*ft*ft:1e-6))continue;
       if(flat)checkedCladding++;
       winding.normalize();
       for(const j of [a,b,c]) {
        normal.fromBufferAttribute(normals,j);
        if(!(normal.length()>=.5))short.add(slot);
        if(!(normal.dot(winding)>=(flat?.999:0)))misaligned.add(slot+':'+id);
       }
      }
     }
     assert.ok(checkedCladding>0,'each fit must check flat cladding triangles');
     assert.ok(!short.size&&!misaligned.size,JSON.stringify({short:[...short].sort(),misaligned:[...misaligned].sort()}));
    });
    const triangles=slots.reduce((sum,g)=>sum+(g.index?.count??g.attributes.position.count)/3,0);
    const exposed=exposedCapEdges(roof,capEdges);
    const wallCaps=proudWallCaps(faces);
    checkedEdges+=capEdges.length;
    console.log('COPLANAR '+JSON.stringify({id:template.id,fit,roofContacts,postContacts,rimContacts,openRakes,capEdges:capEdges.length,
     exposed,wallCaps,triangles,draws:slots.length}));
    if(template.id.startsWith('modern_box_')) {
     await test(`${template.id} ${fit} porch contacts`,()=>modernPorchContacts(plan.buildings[0],faces,template.id));
     await test(`${template.id} ${fit} modern window types`,()=>{
      const windows=plan.buildings[0].openings.filter(o=>o.kind==='window');
      assert.ok(windows.length&&windows.every(o=>['fixed','picture','casement','slider','awning'].includes(o.window_type)));
     });
     if(template.id==='modern_box_b')await test(`${template.id} ${fit} porch steps`,()=>boulderSteps(plan.buildings[0],faces.stairs));
     if(template.id==='modern_box_a')await test(template.id+' '+fit+' buff brick slot',()=>{
      assert.ok(slots.some(g=>g.userData.slot.slot==='cladding'&&g.userData.slot.id==='brick_buff'));
      const slabs=slots.filter(g=>g.userData.slot.slot==='foundation'&&g.userData.slot.id==='painted_trim'
       &&g.userData.slot.accent==='#8c8985');
      assert.equal(slabs.length,1,'the authored slab grey has its own foundation draw');
      assert.equal(slots.length,14);
     });
     if(template.id==='modern_box_a')await test(`${template.id} ${fit} cladding meets at the inside corner`,()=>denverCorner(plan.buildings[0],slots));
    }
    assert.deepEqual([...roofContacts,...postContacts],[],'exposed surfaces share a plane');
    assert.deepEqual([...new Set(rimContacts.map(row=>row.parts[0]))].sort(),rimPins[template.id]||[],
     'differently finished vertical walls and storey rims share a plane');
    assert.deepEqual(openRakes,openRakePins[template.id]||[],'open wedge between a shed rake and its porch beam');
    assert.deepEqual(exposed,[],'every recessed cap edge is covered by the generated roof skin');
    assert.deepEqual(wallCaps.proud,[],'wall caps at a bearing contact must stay within the shingles');
    if(probes.length)garageContacts(plan.buildings[0],faces);
    if(ledgeProbes[template.id])ledgeContact(plan.buildings[0],faces,ledgeProbes[template.id]);
   } finally {slots.forEach(g=>g.dispose());disposeBuiltTwin(twin);}
  });
 }
}
assert.ok(checkedEdges>0,'the cap recess gate must survey built geometry');
console.log('SHARD_RESULT '+JSON.stringify({passed,failed}));
if(failed)process.exitCode=1;
"""


def main():
    code, reports = run_template_shards(DRIVER, 'COPLANAR ', 240)
    passed = sum(report['passed'] for report in reports)
    failed = sum(report['failed'] for report in reports)
    print(f'{passed} coplanar checks passed; {failed} failed')
    # Foursquare and farmhouse add the same per-template checks as bungalow and Tudor: two checks at each of three fits.
    assert passed + failed == 243, 'coplanar check count'
    return code


if __name__ == '__main__':
    sys.exit(main())
