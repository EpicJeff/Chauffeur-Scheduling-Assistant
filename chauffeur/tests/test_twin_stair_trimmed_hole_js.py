"""Boundary-crossing stair holes, exercised through the actual slab/ceiling build."""
from pathlib import Path
import sys
from test_twin_untouched_house_js import COMMON
from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = COMMON + r"""
const C=await import(file('static/twin/twin_ceilings.js'));
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-3,`${a} != ${b}`);
const polyArea=p=>Math.abs(p.reduce((s,a,i)=>{const b=p[(i+1)%p.length];return s+a[0]*b[1]-a[1]*b[0];},0))/2;
function trimFixture(mode='crossing'){
 const poly=square(0,0,20,3),b=building('a');b.base=0;
 b.levels=[{id:'L1',elevation:0,ceiling:8,outline:poly},{id:'L2',elevation:9,ceiling:8,outline:poly}];
 b.rooms=b.levels.map(l=>({id:l.id+'room',level:l.id,polygon:poly,state:'settled',flat_ceiling:true}));
 b.walls=b.levels.flatMap(l=>poly.map((from,i)=>({id:l.id+'w'+i,level:l.id,from,to:poly[(i+1)%4],height:8,thickness:.5,exterior:true,state:'settled'})));
 b.roof={sections:[],flags:[],extensions:[]};b.porches=[];b.openings=[];b.fixtures=[];
 b.stairs=[{id:'s',level:'L1',to_level:'L2',from:[2,mode==='outside'?8:1.5],to:[14,mode==='outside'?8:1.5],
  width:mode==='inside'?2:3+4/12,rise_to:9,risers:15,style:'closed',rail:'none',ceiling:'flat',state:'settled'}];
 return {buildings:[b],site:{},materials:{}};
}
function positions(out,id,kind){const result=[];out.root.traverse(o=>{
 if(!o.isMesh||o.layers.isEnabled(31)||(kind==='ceiling'?o.userData.part!=='ceiling':o.material.name!==(kind==='slab'?'interior_wall':'floor')))return;
 const p=o.geometry.attributes.position;
 for(const r of o.userData.snapRanges||[])if(r.pieceId===id)for(let i=r.start;i<r.start+r.count;i++){
  result.push(p.getX(i),-p.getZ(i),p.getY(i));
 }
 });return result;}
const area=pos=>{let a=0;for(let i=0;i<pos.length;i+=9)a+=polyArea([0,3,6].map(j=>pos.slice(i+j,i+j+2)));return a;};
const atHeight=(pos,z)=>{const out=[];for(let i=0;i<pos.length;i+=9)
 if([2,5,8].every(k=>Math.abs(pos[i+k]-z)<1e-4))out.push(...pos.slice(i,i+9));return out;};
await test('crossing_stair_cuts_actual_slab_and_lower_ceiling',async()=>{
 const p=trimFixture(),b=p.buildings[0],out=await build(p),uncut=trimFixture();uncut.buildings[0].stairs=[];
 const base=await build(uncut);
 const slab=positions(out,'L2room','floor'),ceiling=positions(out,'L1room','ceiling');
 assert.ok(slab.length&&ceiling.length,'actual built surfaces inspected');
 near(area(positions(base,'L2room','floor'))-area(slab),36);
 near(area(positions(base,'L1room','ceiling'))-area(ceiling),36);
 const structural=positions(out,'L2room','slab'),structuralBase=positions(base,'L2room','slab');
 for(const z of [8.2,8.98])near(area(atHeight(structuralBase,z))-area(atHeight(structural,z)),36);
 console.log('TRIANGLES '+JSON.stringify({floorBefore:positions(base,'L2room','floor').length/9,floorAfter:slab.length/9,
  ceilingBefore:positions(base,'L1room','ceiling').length/9,ceilingAfter:ceiling.length/9,
  structuralSlabBefore:structuralBase.length/9,structuralSlabAfter:structural.length/9,trimmedArea:36}));
});
await test('trim_hole_inside_edge_corner_outside_and_concave',()=>{
 const room=square(0,0,10),inside=square(2,2,3);
 assert.equal(C.trimHole(inside,room)[0],inside,'inside preserves the original object');
 for(const [hole,want] of [[square(-1,2,3),6],[square(-1,-1,3),4],[square(-4,-4,2),0]])
  near(C.trimHole(hole,room).reduce((s,p)=>s+polyArea(p),0),want);
 const concave=[[0,0],[4,0],[4,1],[1,1],[1,4],[0,4]];
 near(C.trimHole(square(.5,.5,3),concave).reduce((s,p)=>s+polyArea(p),0),2.75);
 near(C.trimHole(concave,square(.5,.5,3)).reduce((s,p)=>s+polyArea(p),0),2.75);
 const notched=[[0,0],[4,0],[4,4],[3,4],[3,2],[1,2],[1,4],[0,4]];
 near(C.trimHole(square(.5,1,3,2),notched).reduce((s,p)=>s+polyArea(p),0),4);
 const containedInConcave=square(.1,.1,.5);
 assert.equal(C.trimHole(containedInConcave,notched)[0],containedInConcave);
});
await test('disjoint_bbox_and_convex_containment_skip_triangulation',()=>{
 const original=THREE.ShapeUtils.triangulateShape;let calls=0;
 THREE.ShapeUtils.triangulateShape=(...args)=>{calls++;return original(...args);};
 try{
  const room=square(0,0,10),inside=square(2,2,3);
  assert.deepEqual(C.trimHole(square(20,20,2),room),[]);
  assert.equal(C.trimHole(inside,room)[0],inside);
  assert.equal(calls,0);
 }finally{THREE.ShapeUtils.triangulateShape=original;}
});
await test('crossing_slab_normals_and_uvs_for_both_windings',()=>{
 for(const reverseRoom of [false,true])for(const reverseHole of [false,true]){
  const room=square(0,0,20,10),hole=square(2,-1,4,5);
  if(reverseRoom)room.reverse();if(reverseHole)hole.reverse();
  const g=G.stairFloorGeometry(room,8.2,8.98,[hole]),p=g.attributes.position,n=g.attributes.normal;
  for(const a of Object.values(g.attributes))assert.ok([...a.array].every(Number.isFinite));
  for(let i=0;i<p.count;i+=3){
   const tri=[0,1,2].map(j=>new THREE.Vector3().fromBufferAttribute(p,i+j));
   const normal=new THREE.Vector3().fromBufferAttribute(n,i);
   const wound=tri[1].clone().sub(tri[0]).cross(tri[2].clone().sub(tri[0])).normalize();
   assert.ok(wound.dot(normal)>.99,'winding agrees with normal');
   if(Math.abs(normal.y)>.99){
    near(tri[0].y,normal.y>0?8.98:8.2);continue;
   }
   const mid=tri.reduce((s,v)=>s.add(v),new THREE.Vector3()).multiplyScalar(1/3);
   const solid=sign=>{const q=[mid.x+sign*normal.x*.001,-mid.z-sign*normal.z*.001];
    return G.contains(room,q)&&!G.contains(hole,q);};
   assert.ok(!solid(1)&&solid(-1),'side normals point out of solid slab');
  }
 }
});
await test('fully_inside_uses_identical_polygon_and_ceiling_bytes',async()=>{
 const p=trimFixture('inside'),b=p.buildings[0],hole=C.stairOpening(b.stairs[0]);
 for(const [z0,z1] of [[9,9],[8.2,8.98]]){
  const old=G.polygon(b.rooms[1].polygon,z0,z1,[hole]),now=G.stairFloorGeometry(b.rooms[1].polygon,z0,z1,[hole]);
  for(const key of Object.keys(old.attributes))assert.deepEqual(now.attributes[key].array,old.attributes[key].array);
  assert.deepEqual(now.index?.array,old.index?.array);
 }
 // Run the full generator against the former containment-only call sites.
 registerHooks({resolve(spec,ctx,next){return spec==='legacy-contained-stair'?{url:file('static/twin/twin_generator.js')+'?legacy-contained-stair',shortCircuit:true}:next(spec,ctx);},
  load(url,ctx,next){if(!url.endsWith('?legacy-contained-stair'))return next(url,ctx);const r=next(url.split('?')[0],ctx);
   return {...r,source:r.source.replace('const slab = stairFloorGeometry(poly,','const slab = polygon(poly,')
    .replace('mesh(local[l.id], stairFloorGeometry(poly,','mesh(local[l.id], polygon(poly,')
    .replaceAll('.flatMap(h => trimHole(h, piece.polygon))','.filter(h => h.every(p => contains(piece.polygon, p)))')
    .replaceAll('.flatMap(h => trimHole(h, room.polygon))','.filter(h => h.every(p => contains(room.polygon, p)))')};}});
 const legacy=await import('legacy-contained-stair'),now=await build(p),old=await build(p,kit(),legacy);
 for(const [id,kind] of [['L2room','floor'],['L1room','ceiling']])assert.deepEqual(positions(now,id,kind),positions(old,id,kind));
 assert.equal(G.buildingKey(p,b,kit(),'low'),legacy.buildingKey(p,b,kit(),'low'));
});
await test('outside_stair_cuts_nothing',async()=>{
 const p=trimFixture('outside'),out=await build(p);p.buildings[0].stairs=[];const base=await build(p);
 for(const [id,kind] of [['L2room','floor'],['L1room','ceiling']])assert.deepEqual(positions(out,id,kind),positions(base,id,kind));
});
await test('cut_edges_have_no_wall_line_or_triangulation_seams',()=>{
 const hole=square(2,-1,12,5),room=square(0,0,20,3);
 const pos=C.stairHoleEdges(hole,8.2,9,[room]);assert.ok(pos.length);
 near(pos.length/9,4); // Two interior ends; the two room wall lines own their own faces.
 for(let i=0;i<pos.length;i+=9){const tri=[0,3,6].map(j=>pos.slice(i+j,i+j+3));
  assert.ok(tri.every(v=>v[1]>=-1e-6&&v[1]<=3+1e-6));
  assert.ok(tri.every(v=>Math.abs(v[0]-2)<1e-6)||tri.every(v=>Math.abs(v[0]-14)<1e-6));
 }
});
await test('extruded_trimmed_slab_has_only_real_boundary_faces',()=>{
 const room=square(0,0,20,3),hole=square(2,-1,12,5),g=G.stairFloorGeometry(room,8.2,8.98,[hole]);
 const p=g.attributes.position,n=g.attributes.normal;
 let bottom=0,top=0,vertical=0;
 for(let i=0;i<p.count;i+=3){
  const tri=[0,1,2].map(j=>[p.getX(i+j),-p.getZ(i+j)]),a=polyArea(tri);
  if(n.getY(i)>.99)top+=a;else if(n.getY(i)<-.99)bottom+=a;else{
   vertical++;
   assert.ok([0,2,14,20].some(x=>tri.every(v=>Math.abs(v[0]-x)<1e-5))
    || [0,3].some(y=>tri.every(v=>Math.abs(v[1]-y)<1e-5)),'no internal cell walls');
  }
 }
 near(top,24);near(bottom,24);assert.ok(vertical);
});

for(const extra of [false,true])await test('one_edge_crossing_preserves_all_real_slab_sides'+(extra?'_with_contained_hole':''),()=>{
 const room=square(0,0,20,10),hole=square(2,-1,4,5),inside=square(10,3,4,4);
 const g=G.stairFloorGeometry(room,8.2,8.98,extra?[hole,inside]:[hole]);
 const p=g.attributes.position,n=g.attributes.normal,sides=[];
 for(let i=0;i<p.count;i+=3)if(Math.abs(n.getY(i))<.99){
  const tri=[0,1,2].map(j=>[p.getX(i+j),-p.getZ(i+j),p.getY(i+j)]);
  const a=new THREE.Vector3(...tri[0]),b=new THREE.Vector3(...tri[1]),c=new THREE.Vector3(...tri[2]);
  sides.push({tri,length:b.sub(a).cross(c.sub(a)).length()/2/(8.98-8.2)});
 }
 const on=(tri,axis,value,lo,hi)=>tri.every(v=>Math.abs(v[axis]-value)<1e-5&&v[1-axis]>=lo-1e-5&&v[1-axis]<=hi+1e-5);
 const length=(axis,value,lo,hi)=>sides.filter(s=>on(s.tri,axis,value,lo,hi)).reduce((s,t)=>s+t.length,0);
 for(const x of [2,6])near(length(0,x,0,4),4);
 near(length(1,4,2,6),4);
 const boundaries=[[0,0,0,10],[0,20,0,10],[1,0,0,2],[1,0,6,20],[1,10,0,20],
  [0,2,0,4],[0,6,0,4],[1,4,2,6]];
 if(extra){
  boundaries.push([0,10,3,7],[0,14,3,7],[1,3,10,14],[1,7,10,14]);
  for(const [axis,value,lo,hi] of boundaries.slice(-4))near(length(axis,value,lo,hi),4);
 }
 for(const {tri} of sides)assert.ok(boundaries.some(args=>on(tri,...args)),
  'no side face on a cutter-edge extension inside solid slab: '+JSON.stringify(tri));
 near(sides.reduce((s,t)=>s+t.length,0),68+(extra?16:0));
});
await test('stacked_crossing_flight_keeps_its_upper_opening',async()=>{
 const p=trimFixture(),b=p.buildings[0],s=b.stairs[0];
 b.levels.push({id:'L3',elevation:18,ceiling:8,outline:b.rooms[0].polygon});
 b.rooms.push({id:'L3room',level:'L3',polygon:b.rooms[0].polygon,state:'settled',flat_ceiling:true});
 b.stairs.push({...s,id:'upper',level:'L2',to_level:'L3',rise_to:18});
 const out=await build(p);
 near(area(positions(out,'L2room','ceiling')),24);
 // The lower flight must not replace a newly opened upper-flight cutout.
 const pos=positions(out,'s','ceiling'),overhead=[];
 for(let i=0;i<pos.length;i+=9)if([2,5,8].every(k=>pos[i+k]>=9-1e-5))overhead.push(...pos.slice(i,i+9));
 near(area(overhead),0);
});
await test('dormer_flat_cap_leaves_crossing_stair_open',async()=>{
 const P=await import(file('tests/twin_through_roof_probe.mjs'));
 const b=structuredClone(P.openDormerFixtures()[1]),outline=square(0,0,20,16);
 b.id='a';b.levels=[{id:'L1',elevation:0,ceiling:10,outline},
  {id:'L2',elevation:10.8,ceiling:8,outline:square(14,8,6,8)}];
 b.walls.forEach(w=>{w.level='L1';});
 b.rooms=[{...b.rooms[0],id:'lower',level:'L1'},
  {id:'upper',level:'L2',polygon:square(14,8,6,8),flat_ceiling:true}];
 b.roof.sections.forEach(s=>{s.level='L1';});b.roof.sections[0].plate=6;
 Object.assign(b.roof.sections[1],{rect:[6,0,12,3],plate:12});
 b.stairs=[{id:'cap-stair',level:'L1',to_level:'L2',from:[7,1],to:[11,1],width:2+4/12,
  rise_to:10.8,risers:16,opening:'full',ceiling:'flat',style:'closed',rail:'none'}];
 const out=await build({buildings:[b],site:{},materials:{}}),rows=P.triangles(out,b);
 assert.ok(rows.some(r=>r.pieceId==='lower'&&r.part==='dormer-wall'),'actual dormer flat cap path exercised');
 const ceilings=rows.filter(r=>r.pieceId==='lower'&&r.part==='ceiling');assert.ok(ceilings.length);
 const hole=C.stairOpening(b.stairs[0]);
 for(const {tri} of ceilings)assert.ok(!C.polygonsOverlap(tri.map(p=>p.slice(0,2)),hole),'cap triangle crosses stair cut');
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=180)
    print(output)
    sys.exit(code or 0)
