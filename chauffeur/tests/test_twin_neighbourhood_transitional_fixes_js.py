"""Outer-surface probes for the photographed transitional roof joints."""
import json
from pathlib import Path
import sys
from twin_editor_dom import run_node
from twin_neighbourhood_template_gate import DRIVER_SETUP, template_kit

ROOT = Path(__file__).resolve().parents[1]
DRIVER = DRIVER_SETUP + r"""
const ft=.3048;
const {createTypeBatches}=await import(file('static/twin/neighbourhood/batch.js'));

for(const t of input.templates)for(const fit of input.fits){
 const plan=T.stretchPlan(t.plan,t,[fit*T.axisLimit(t,'x')*t.frontage_ft,fit*T.axisLimit(t,'y')*t.depth_ft]);
 for(const path of t.accent_finishes||[])path.reduce((v,k)=>v[k],plan).accent=true;
 plan.neighbourhoodType={template:t.id};
 const body=plan.buildings[0],a=t.id==='transitional_a';
 if(!a)await test('left upper walls meet on one line '+fit,()=>{
  const rear=body.walls.find(w=>w.id==='upper-w7'),front=body.walls.find(w=>w.id==='tall-w3');
  const seam=rear.to[1];
  assert.equal(front.from[1],seam);
  assert.ok(rear.footprint.filter(p=>Math.abs(p[1]-seam)<1e-7).length===2,'rear carrier has a square end');
  assert.ok(front.footprint.filter(p=>Math.abs(p[1]-seam)<1e-7).length===2,'front carrier has a square end');
  assert.ok(Math.min(...rear.footprint.map(p=>p[1]))>=seam-1e-7);
  assert.ok(Math.max(...front.footprint.map(p=>p[1]))<=seam+1e-7,'no doubled side-wall strip');
 });
 const high=body.roof.sections.find(s=>s.id===(a?'middle-cross':'tall-hip'));
 const lower=body.roof.sections.filter(s=>s.id!==high.id&&!s.porch&&s.id!=='garage-skirt'&&s.id!=='rear-shed');
 const baked=await bakeType(plan,input.kit,'high');
 const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
 const meshes=Object.values(baked.source).map(g=>new THREE.Mesh(g,material));
 const point=p=>new THREE.Vector3(p[0]*ft,(p[2]+body.base)*ft,-p[1]*ft);
 // Test-only spatial subdivision: retain the exact source vertices, winding,
 // slot and intersection routine, but skip triangles outside a ray's boxes.
 const leaves=[];
 function tree(g,triangles){
  const p=g.attributes.position,box=new THREE.Box3(),centres=[];
  for(const i of triangles){const c=new THREE.Vector3();for(let j=0;j<3;j++){const v=new THREE.Vector3().fromBufferAttribute(p,g.index.getX(i+j));box.expandByPoint(v);c.add(v);}centres.push(c.multiplyScalar(1/3));}
  if(triangles.length<=32){
   const slice=new THREE.BufferGeometry();slice.setAttribute('position',p);slice.setIndex(triangles.flatMap(i=>[g.index.getX(i),g.index.getX(i+1),g.index.getX(i+2)]));
   slice.userData=g.userData;slice.boundingBox=box;slice.computeBoundingSphere();
   const mesh=new THREE.Mesh(slice,material);leaves.push(mesh);return {box,mesh};
  }
  const size=box.getSize(new THREE.Vector3()),axis=size.x>=size.y&&size.x>=size.z?'x':size.y>=size.z?'y':'z';
  const order=triangles.map((t,i)=>[t,centres[i][axis]]).sort((a,b)=>a[1]-b[1]).map(r=>r[0]),mid=order.length>>1;
  return {box,children:[tree(g,order.slice(0,mid)),tree(g,order.slice(mid))]};
 }
 const trees=Object.values(baked.source).map(g=>tree(g,Array.from({length:g.index.count/3},(_,i)=>i*3)));
 let casts=0;
 function cast(origin,direction,far){
  const ray=new THREE.Raycaster(origin,direction,0,far),candidates=[];
  function visit(node){if(!ray.ray.intersectsBox(node.box))return;if(node.mesh)candidates.push(node.mesh);else node.children.forEach(visit);}
  trees.forEach(visit);const hits=ray.intersectObjects(candidates);
  if(casts++%257===0){const original=ray.intersectObjects(meshes);assert.equal(!!hits[0],!!original[0]);if(hits[0])assert.ok(Math.abs(hits[0].distance-original[0].distance)<1e-6,'subdivision preserves the exact nearest hit');}
  return hits;
 }

 const misses=[],counts=[0,0,0,0];
 try{
  for(let side=0;side<4;side++){
   const axis=side%2,normal=side<2?-1:1,other=1-axis;
   const face=high.rect[axis+(normal>0?2:0)]+normal*.25;
   for(let u=high.rect[other]+.35;u<high.rect[other+2]-.3;u+=.3){
    const p=[];p[axis]=face;p[other]=u;
    const top=R.sectionHeight(high,...p)-.25,low=R.heightAt(lower,...p)??(a?null:top-.65);
    if(low===null||low>top-.2)continue;
    for(let z=low+.15;z<top;z+=.2){
     const target=[...p,z];
     for(const view of ['side','front','rear','above']){
      const origin=[...target];origin[axis]+=normal*25;
      if(view==='above')origin[2]+=20;
      else {
       origin[2]=5.5-body.base;if(view==='front')origin[other]-=25;if(view==='rear')origin[other]+=25;
       // The stretched rear wing can contain a position 25 ft from this
       // joint. Eye rays must begin outside the entire house.
       const edge=normal>0?Math.max(...body.footprint.map(p=>p[axis]))+2:Math.min(...body.footprint.map(p=>p[axis]))-2;
       origin[axis]=normal>0?Math.max(origin[axis],edge):Math.min(origin[axis],edge);
      }
      const start=point(origin),end=point(target),delta=end.clone().sub(start),length=delta.length();
      const [h]=cast(start,delta.normalize(),length+.6*ft);
      // A nearer roof is valid occlusion. A wall must be the OUTSIDE face;
      // an inside face or distant floor cannot conceal an open joint.
      const slot=h?.object.geometry.userData.slot.slot;
      const tolerance=['glass','trim'].includes(slot)?.6:.12;
      const good=h&&h.distance<=length+tolerance*ft&&h.face.normal.dot(delta)<-.05;
      if(!good&&misses.length<12)misses.push({side,view,target,hit:h&&[h.point.x/ft,h.point.y/ft-body.base,-h.point.z/ft]});
      counts[side]++;
     }
    }
   }
  }
  assert.ok(counts.every(n=>n>0),'probe every side of the joint');
  console.log('JOINTS '+t.id+' '+fit+' '+JSON.stringify({counts,misses}));
  if(misses.length)failed++;
  await test(t.id+' short closed porch '+fit,()=>{
   const s=body.roof.sections.find(s=>s.id==='porch-hip'),front=a?body.walls.find(w=>w.id==='main-w0').from[1]:high.rect[1];
   const limit=front+1.5;
   let samples=0;
   for(const g of Object.values(baked.source))for(const r of g.userData.partRanges||[]){
    if(g.userData.slot.slot!=='roof')continue;
    const p=g.attributes.position;
    for(let i=r.start;i<r.start+r.count;i++){
     const v=new THREE.Vector3().fromBufferAttribute(p,g.index.getX(i));
     if(v.y/ft-body.base>16||-v.z/ft>front+15||v.x/ft<s.rect[0]-s.overhang-.1||v.x/ft>s.rect[2]+s.overhang+.1)continue;
     if(v.x/ft<body.footprint[0][0]-.26||v.x/ft>Math.max(...body.footprint.map(p=>p[0]))+.26)
      assert.ok(-v.z/ft<=limit+.01,'porch side return ends within 1.5 ft: '+(-v.z/ft-limit));
     samples++;
    }
   }
   assert.ok(samples>0,'test inspects real porch geometry');
   assert.equal(R.endKind(s,'y1'),'gable','rear end is closed');
   const end=s.rect[3],x=body.footprint[0][0]-.5,top=R.sectionHeight(s,x,end);
   for(const dz of [.08,.16]){
    const start=point([x,end+.8,top-dz]),direction=new THREE.Vector3(0,0,1);
    const [h]=cast(start,direction,1.1*ft);
    assert.ok(h&&h.face.normal.dot(direction)<-.05,'actual rear roof end is closed below the roof surface');
   }

  });
  if(!a)await test('dark upright patch is clad on the outside '+fit,()=>{
   const x=high.rect[2]+.25,middle=lower.find(s=>s.id==='middle-hip');
   let rays=0;const finishes={};
   for(let y=middle.rect[1]-.5;y<middle.rect[1]+.6;y+=.1){
    const low=R.heightAt(lower,x,y),top=R.sectionHeight(high,x,y)-.25;
    for(let z=low+.15;z<top;z+=.15){
     let [h]=cast(point([x+25,y,z]),new THREE.Vector3(-1,0,0),25.12*ft);
     if(h?.object.geometry.userData.slot.slot==='roof'){
      assert.ok(h.face.normal.x>0,'occluding roof faces outward');
      // Inspect the cladding behind the overlapping roof/soffit.
      // The joint regression above still uses every outer surface.
      // Start between this wall's battens (.09) and the first batten of the
      // middle wall (from .18), so the ray cannot begin inside either.
      [h]=new THREE.Raycaster(point([x+.13,y,z]),new THREE.Vector3(-1,0,0),0,.4*ft).intersectObjects(meshes.filter(m=>m.geometry.userData.slot.slot==='cladding'));
     }
     assert.ok(h&&h.face.normal.x>.9,'upright patch has an outward-facing wall '+JSON.stringify({x,y,z,hit:h&&[h.point.x/ft,h.point.y/ft-body.base,-h.point.z/ft],normal:h?.face.normal.toArray(),slot:h?.object.geometry.userData.slot}));
     const id=h.object.geometry.userData.slot.id;
     assert.ok(['board_and_batten','painted_trim'].includes(id),'patch is clad or covered by exterior corner trim '+JSON.stringify({x,y,z,low,top,id,hit:[h.point.x/ft,h.point.y/ft-body.base,-h.point.z/ft]}));finishes[id]=(finishes[id]||0)+1;rays++;
    }
   }
   assert.ok(rays>0&&finishes.board_and_batten>0);console.log('PATCH '+fit+' '+JSON.stringify(finishes)+' outer-face hits');
  });
  if(!a)await test('garage skirt closes to the tall bay and ends short '+fit,()=>{
   const front=body.walls.find(w=>w.id==='garage-w0').from[1]-.25,middle=body.walls.find(w=>w.id==='upper-w2').from[1]-.35;
   let probes=0;
   // From below the high eaves, every point between the garage front and
   // the middle wall lands on shingles: no wall top or open pocket.
   for(let x=high.rect[2]+.4;x<6.5;x+=x<0?.1:.5)for(let y=front+.05;y<middle;y+=.15){
    const [h]=cast(point([x,y,19]),new THREE.Vector3(0,-1,0),20*ft);
    assert.equal(h?.object.geometry.userData.slot.slot,'roof','roof covers the garage front at '+[x,y]);probes++;
   }
   assert.ok(probes>200);
   // The entry side beam meets the porch roof: from inside the porch, no gap
   // shows between the beam top and the soffit or shingles above it.
   const deck=body.porches[0],pier=deck.columns.at(-1).at;
   let beams=0;
   for(let y=pier[1]+1.2;y<front-.1;y+=.3){
    const [low]=cast(point([pier[0],y,8]),new THREE.Vector3(0,1,0),8*ft);
    assert.ok(low&&low.point.y/ft-body.base>10.2,'porch side beam sits up under its roof: '+(low?.point.y/ft-body.base));beams++;
   }
   assert.ok(beams>0);
   const side=Math.max(...body.footprint.map(p=>p[0]))+.26,limit=body.walls.find(w=>w.id==='upper-w4').from[1]+1.5;
   let beside=0;
   for(const g of Object.values(baked.source))if(g.userData.slot.slot==='roof'){
    const p=g.attributes.position;
    for(let i=0;i<g.index.count;i++){
     const v=new THREE.Vector3().fromBufferAttribute(p,g.index.getX(i));
     if(v.x/ft<side||v.y/ft-body.base>16)continue;
     beside++;assert.ok(-v.z/ft<=limit+.01,'skirt side return is short: '+(-v.z/ft-limit));
    }
   }
   assert.ok(beside>0);
  });
  if(a)assert.equal(body.materials.garage_door.color,body.materials.trim.color);
  if(!a)await test('garage meets grade and retains measured head '+fit,()=>{
   const offset=body.rooms.find(r=>r.id==='garage-floor').floor_offset_ft;
   const door=body.openings.find(o=>o.id==='front-garage');
   assert.ok(Math.abs(body.base+offset+door.sill)<=.2,'garage opening at ground');
   assert.ok(Math.abs(offset+door.head-7.5)<1e-6,'opening head unchanged');
   assert.equal(door.width,16);
   let bottom=Infinity;
   for(const g of Object.values(baked.source))for(const r of g.userData.partRanges||[]){
    if(g.userData.slot.slot!=='garage')continue;
    for(let i=r.start;i<r.start+r.count;i++)bottom=Math.min(bottom,g.attributes.position.getY(g.index.getX(i))/ft);
   }
   assert.ok(Math.abs(bottom)<=.2,'actual garage door meets grade: '+bottom);
   const front=body.walls.find(w=>w.id==='garage-w0').from[1]-.25;
   for(const x of [high.rect[2]+.5,high.rect[2]+1.3,body.footprint[3][0]-.5])for(const worldZ of [.2,.5,.9]){
    const [h]=cast(point([x,front-3,worldZ-body.base]),new THREE.Vector3(0,0,-1),3.5*ft);
    assert.ok(h&&h.face.normal.z>.5,'slab and foundation stay closed beside the garage door '+JSON.stringify({x,worldZ,hit:h&&[h.point.x/ft,h.point.y/ft,-h.point.z/ft],normal:h?.face.normal.toArray()}));
   }

  });
  const triangles=Object.values(baked.source).reduce((n,g)=>n+g.index.count/3,0);
  const palette={wall:'#26384f',trim:'#e8e9e4',roof:'#34383e',door:'#303536'},paint=new THREE.MeshStandardMaterial();
  const batch=createTypeBatches({assign:{probe:{type:'probe',position:[0,0],rotation:0,scale:[1,1],mirror:false,palette}},records:[{id:'probe',outline:body.footprint}],height:()=>0,materialFor:()=>({material:paint,colour:'#ffffff'})});
  try{batch.add({id:'probe'},{source:baked.source,slots:Object.fromEntries(Object.entries(baked.source).map(([k,g])=>[k,g.userData.slot])),dispose(){}});
   console.log('COST '+t.id+' '+fit+' '+JSON.stringify({triangles,slots:Object.keys(baked.source).length,draws:batch.meshes.length}));
  }finally{batch.dispose();paint.dispose();}
 }finally{leaves.forEach(m=>m.geometry.dispose());material.dispose();baked.dispose();}
}
console.log('TRANSITIONAL_FIXES '+passed+' checks passed; '+failed+' failures');
if(failed)process.exitCode=1;
"""

def main():
    templates = [json.loads((ROOT / f'static/twin/neighbourhood/templates/transitional_{s}.json').read_text()) for s in ('a', 'd')]
    code, output = run_node(DRIVER, dict(root=ROOT.as_posix(), kit=template_kit(), templates=templates[1:] if "--d" in sys.argv else templates[:1] if "--quick" in sys.argv else templates, fits=[0] if "--quick" in sys.argv else [0,-1,1]), timeout=600)
    print(output)
    return code

if __name__ == '__main__':
    sys.exit(main())
