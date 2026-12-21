"""Offline stairwell geometry and real generator batching, with optional --read export."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from test_twin_untouched_house_js import COMMON
from test_twin_flat_ceilings_js import owner_plan
from twin_editor_dom import run_node

DRIVER = COMMON + r"""
const {flatCeilingPatches, prepareCeilingCaps, stairwellSoffit, stairHoleEdges, stairOpening} = await import(file('static/twin/twin_ceilings.js'));
const {cutPolygons,clipHalf} = await import(file('static/twin/pool_features.js'));
const near=(a,b,e=.0001)=>assert.ok(Math.abs(a-b)<e,`${a} != ${b}`);
const tris=positions=>Array.from({length:positions.length/9},(_,i)=>[0,3,6].map(j=>positions.slice(i*9+j,i*9+j+3)));
const area=positions=>tris(positions).reduce((s,[a,b,c])=>s+Math.abs((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))/2,0);
const area3D=positions=>tris(positions).reduce((sum,[a,b,c])=>sum+new THREE.Vector3(...b).sub(new THREE.Vector3(...a)).cross(new THREE.Vector3(...c).sub(new THREE.Vector3(...a))).length()/2,0);
const flatten=patches=>[...patches.values()].flat();
const hole=[[2,5.5],[14,5.5],[14,2.5],[2,2.5]];
const stair={id:'stair',level:'L1',to_level:'L2',from:[2,4],to:[14,4],width:3,rise_to:9,risers:15,state:'settled'};
const roof={group:'roof',positions:[0,0,25,20,0,25,20,20,25,0,0,25,20,20,25,0,20,25]};
function fixtureStair(){
 const b=building('a');b.base=0;b.porches=[];b.openings=[];b.fixtures=[];
 b.levels=[{id:'L1',elevation:0,ceiling:9,outline:square(0,0,20)}, {id:'L2',elevation:9,ceiling:9,outline:square(0,0,20)}];
 b.walls=['L1','L2'].flatMap(level=>square(0,0,20).map((from,i,p)=>({id:level+'w'+i,level,from,to:p[(i+1)%4],height:9,thickness:.5,exterior:true,state:'settled'})));
 b.rooms=[{id:'r1',level:'L1',polygon:square(0,0,20),state:'settled'},
 {id:'r2',level:'L2',polygon:[[0,0],[20,0],[20,20],[0,20],[0,5.5],[14,5.5],[14,2.5],[0,2.5]],state:'settled'}];
 b.roof.sections=[{id:'roof',kind:'gable',rect:[0,0,20,20],plate:18,pitch:6,ridge:'y',overhang:1,level:'L2'}];
 b.stairs=[structuredClone(stair)];return {buildings:[b],materials:{},site:{}};
}
registerHooks({resolve(spec,ctx,next){if(spec==='without-stair-ceilings')return {url:file('static/twin/twin_generator.js')+'?without-stair-ceilings',shortCircuit:true};return next(spec,ctx);},
 load(url,ctx,next){if(!url.endsWith('?without-stair-ceilings'))return next(url,ctx);
 const r=next(url.split('?')[0],ctx);assert.ok(r.source.includes('// Stairwell ceilings begin'));
 return {...r,source:r.source.replace(/\/\/ Stairwell ceilings begin[\s\S]*?\/\/ Stairwell ceilings end/,'')};}});
const old=await import('without-stair-ceilings');
function positionsFor(out,id,bid=null,kind='stair',anyPart=false){const result=[];out.root.traverse(o=>{
 if(!o.isMesh||o.layers.isEnabled(31)||!anyPart&&o.userData.part!=='ceiling')return;
 const pos=o.geometry.attributes.position;
 for(const r of o.userData.snapRanges||[])if(r.pieceId===id&&r.kind===kind&&(!bid||r.buildingId===bid))for(let i=r.start;i<r.start+r.count;i++)result.push(pos.getX(i),-pos.getZ(i),pos.getY(i));
 });return result;}
function counts(out){const m=rendered(out);return {draws:m.length,ceilingDraws:m.filter(o=>o.userData.part==='ceiling').length,materialCount:new Set(m.map(o=>o.material.uuid)).size,materials:[...new Set(m.map(o=>o.material.name))].sort()};}
function slabTriangles(out,bid){const result=[];out.root.traverse(o=>{
 if(!o.isMesh||o.layers.isEnabled(31)||o.material.name!=='interior_wall')return;
 const p=o.geometry.attributes.position,idx=o.geometry.index;
 for(const r of o.userData.snapRanges||[])if(r.buildingId===bid&&['room','floor'].includes(r.kind))
  for(let i=r.start;i<r.start+r.count;i+=3)result.push([0,1,2].map(k=>{const j=idx?idx.getX(i+k):i+k;return [p.getX(j),-p.getZ(j),p.getY(j)];}));
 });return result;}
function coplanarOverlap(a,b){
 const n=new THREE.Vector3(...a[1]).sub(new THREE.Vector3(...a[0])).cross(new THREE.Vector3(...a[2]).sub(new THREE.Vector3(...a[0]))).normalize();
 if(b.some(p=>Math.abs(n.dot(new THREE.Vector3(...p).sub(new THREE.Vector3(...a[0]))))>1e-4))return 0;
 const axis=[0,1,2].sort((i,j)=>Math.abs(n.getComponent(j))-Math.abs(n.getComponent(i)))[0];
 const project=t=>t.map(p=>p.filter((_,i)=>i!==axis));let poly=project(a);const clip=project(b);
 const sign=Math.sign((clip[1][0]-clip[0][0])*(clip[2][1]-clip[0][1])-(clip[1][1]-clip[0][1])*(clip[2][0]-clip[0][0]));
 if(!sign)return 0;
 for(let i=0;i<3&&poly.length;i++)poly=clipHalf(poly,clip[i],clip[(i+1)%3],sign);
 return Math.abs(poly.reduce((s,p,i)=>{const q=poly[(i+1)%poly.length];return s+p[0]*q[1]-p[1]*q[0];},0))/2/Math.abs(n.getComponent(axis));
}
function cutEdgeOverlaps(out,b,s){
 const floors=b.levels.filter(l=>l.elevation>(b.levels.find(l=>l.id===s.level)?.elevation??Infinity)&&l.elevation<=s.rise_to);
 const slabs=slabTriangles(out,b.id);assert.ok(slabs.length,'actual slab triangles inspected');
 // Band faces may now extend below the slab; include them in the overlap proof.
 const edges=tris(positionsFor(out,s.id,b.id)).filter(t=>area(t.flat())<1e-8&&floors.some(l=>{
  const floor=l.elevation+(b.rooms.find(r=>r.level===l.id&&G.contains(r.polygon,s.to))?.floor_offset_ft||0);
  const lo=Math.min(...t.map(p=>p[2])),hi=Math.max(...t.map(p=>p[2]));return s.ceiling==='sloped'||Math.abs(hi-floor)<1e-4&&lo<=floor-.8+1e-4;
 }));
 assert.ok(edges.length,'actual vertical stair ceiling faces inspected');
 return edges.reduce((sum,t)=>sum+slabs.filter(slab=>coplanarOverlap(t,slab)>1e-6).length,0);
}
function stairFaceOverlaps(out,b,s){
 const faces=tris(positionsFor(out,s.id,b.id)).filter(t=>area(t.flat())<1e-8&&area3D(t.flat())>1e-8);
 const normal=t=>new THREE.Vector3(...t[1]).sub(new THREE.Vector3(...t[0])).cross(new THREE.Vector3(...t[2]).sub(new THREE.Vector3(...t[0]))).normalize();
 let pairs=0;
 for(let i=0;i<faces.length;i++)for(let j=i+1;j<faces.length;j++)
  if(normal(faces[i]).dot(normal(faces[j]))>.99&&coplanarOverlap(faces[i],faces[j])>1e-6)pairs++;
 return pairs;
}
// Capture the actual drawn roof layers, before material batching, independently
// of the stair geometry. No owner labels or other household data are printed.
const drawnRoofs=new Map();
globalThis.__stairRoofProbe=(b,roof,sections)=>drawnRoofs.set(b.id,tris(Array.from(roof.positions)).map((t,i)=>{
 const [a,b,c]=t,den=(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);if(Math.abs(den)<1e-8)return null;
 const dx=((b[2]-a[2])*(c[1]-a[1])-(c[2]-a[2])*(b[1]-a[1]))/den,dy=((b[0]-a[0])*(c[2]-a[2])-(c[0]-a[0])*(b[2]-a[2]))/den;
 const section=sections[roof.section[i]],thickness=section.support?.kind&&section.support.kind!=='walls'?section.thickness_ft??.25:.25;
 return {t,height:p=>a[2]+dx*(p[0]-a[0])+dy*(p[1]-a[1])-thickness*Math.hypot(1,dx,dy)-.02};
}).filter(Boolean));
registerHooks({resolve(spec,ctx,next){return spec==='stair-roof-probe'?{url:file('static/twin/twin_generator.js')+'?stair-roof-probe',shortCircuit:true}:next(spec,ctx);},
 load(url,ctx,next){if(!url.endsWith('?stair-roof-probe'))return next(url,ctx);const r=next(url.split('?')[0],ctx);
 const anchor="    allEnvelope = combinedRoof('visibleRoof'); allRoofLayers = combinedRoof('roofLayers');";assert.ok(r.source.includes(anchor));
 return {...r,source:r.source.replace(anchor,anchor+'\n    globalThis.__stairRoofProbe(b,allRoofLayers,allSections);')};}});
const probe=await import('stair-roof-probe');
for(const ceiling of ['flat','sloped'])await test(`stacked_${ceiling}_leaves_upper_flight_volume_open`,async()=>{
 const p=fixtureStair(),b=p.buildings[0],s=b.stairs[0];
 Object.assign(s,{style:'closed',opening:'headroom',ceiling,rail:'none'});
 b.levels.push({id:'L3',elevation:18,ceiling:9,outline:square(0,0,20)});
 for(const r of b.rooms)r.polygon=square(0,0,20);
 b.rooms.push({id:'r3',level:'L3',polygon:square(0,0,20)});
 b.stairs.push({...s,id:'upperFlight',level:'L2',to_level:'L3',rise_to:18});
 b.roof.sections[0].plate=27;b.roof.sections[0].level='L3';
 const out=await build(p),ray=new THREE.Raycaster(new THREE.Vector3(10*.3048,15.5*.3048,-4*.3048),new THREE.Vector3(0,1,0));
 const hits=ray.intersectObjects(rendered(out),false).filter(h=>h.object.userData.snapRanges?.some(r=>
  r.pieceId===s.id&&r.kind==='stair'&&h.faceIndex*3>=r.start&&h.faceIndex*3<r.start+r.count));
 assert.equal(hits.length,0,'upward ray on upper flight must not hit the lower flight');
 // Clip actual ceiling/shaft triangles against the upper flight's open volume.
 // This catches a crossing face even when its centroid lies outside the flight.
 const clip=(poly,axis,bound,sign)=>poly.flatMap((v,i)=>{
  const w=poly[(i+1)%poly.length],a=sign*(v[axis]-bound),c=sign*(w[axis]-bound),points=a>=0?[v]:[];
  if(a*c<0)points.push(v.map((x,j)=>x+(w[j]-x)*a/(a-c)));return points;
 });
 const faces=tris(positionsFor(out,s.id,b.id));
 assert.ok(faces.some(t=>t.every(v=>v[2]>=8.2-1e-4&&v[2]<=9+1e-4)&&area3D(t.flat())>1e-8),
  'lower flight retains the L2 slab cut-edge finish');
 for(const t of faces){
  let poly=t;
  for(const [axis,lo,hi] of [[0,2,14],[1,2.5,5.5],[2,9,18]]){
   poly=clip(poly,axis,lo+1e-4,1);poly=clip(poly,axis,hi-1e-4,-1);
  }
  const clipped=poly.slice(1,-1).flatMap((v,i)=>[poly[0],v,poly[i+2]]).flat();
  assert.ok(area3D(clipped)<1e-8,'lower ceiling/shaft must not cross upper flight volume');
 }
});
for(const elevation of [10,11])await test(`room_ceiling_cut_matches_next_slab_at_${elevation}`,async()=>{
 const p=fixtureStair(),b=p.buildings[0],s=b.stairs[0];
 Object.assign(s,{style:'closed',opening:'headroom',rise_to:elevation});
 b.levels[1].elevation=elevation;b.rooms[1].polygon=square(0,0,20);
 b.roof.sections[0].plate=elevation+9;
 const out=await build(p),ceilings=rendered(out).filter(o=>o.userData.part==='ceiling');
 const roomHit=x=>new THREE.Raycaster(new THREE.Vector3(x*.3048,8*.3048,-4*.3048),new THREE.Vector3(0,1,0))
  .intersectObjects(ceilings,false).find(h=>h.object.userData.snapRanges?.some(r=>r.pieceId==='r1'&&h.faceIndex*3>=r.start&&h.faceIndex*3<r.start+r.count));
 for(const x of [3.71,4.11]){const hit=roomHit(x);assert.ok(hit,`room ceiling retained at x=${x}`);near(hit.point.y/.3048,9);}
 const edge=stairOpening(s,0,{start:0,elevation})[0][0];
 const cutVertices=tris(positionsFor(out,'r1',b.id,'room')).flat().filter(v=>v[0]>2&&v[0]<14.01&&v[1]>=2.5-1e-5&&v[1]<=5.5+1e-5);
 near(Math.min(...cutVertices.map(v=>v[0])),edge);
 const floors=piece(out,'r2').filter(o=>o.material.name==='floor');
 const floorHit=x=>new THREE.Raycaster(new THREE.Vector3(x*.3048,(elevation+.1)*.3048,-4*.3048),new THREE.Vector3(0,-1,0),0,.2*.3048).intersectObjects(floors,false).length>0;
 for(const [x,expected] of [[edge-.02,true],[edge+.02,false]]){
  assert.equal(!!roomHit(x),expected,'room ceiling agrees with slab cut edge');
  assert.equal(floorHit(x),expected,'actual upper slab agrees with ceiling edge');
 }
});
await test('headroom_holes_and_trimmed_soffit_in_two_and_three_storeys',async()=>{
 const {HEADROOM_FT,FLOOR_SLAB_FT}=await import(file('static/twin/twin_ceilings.js'));
 const p=fixtureStair(),b=p.buildings[0],s=b.stairs[0];s.opening='headroom';s.style='closed';
 b.rooms[1].polygon=square(0,0,20);
 const u0=(9-FLOOR_SLAB_FT-HEADROOM_FT-9/15)/(9/12)-1/12,cut={start:0,elevation:9},trim=stairOpening(s,0,cut);
 near(trim[0][0],2+u0);near(trim[1][0],14);
 assert.deepEqual(stairOpening({...s,opening:'full'},0,cut),hole);
 const legacy=fixtureStair(),explicitFull=structuredClone(legacy);explicitFull.buildings[0].stairs[0].opening='full';
 assert.deepEqual(signature(await build(legacy)),signature(await build(explicitFull)),'explicit full preserves all legacy generated geometry');
 assert.deepEqual(stairOpening(s),hole,'no cut retains the legacy rectangle');
 const inset=stairOpening(s,.01,cut);near(inset[0][0],trim[0][0]+.01);near(inset[0][1],5.49);
 const soffit=stairwellSoffit(s,9,18,9,{polygon:trim});
 near(area(soffit.soffit),(12-u0)*3);
 for(const v of tris(soffit.soffit).flat())near(v[2],9+9*(v[0]-2-u0)/(12-u0));
 for(const stack of [false,true]){
  if(stack){b.levels.push({id:'L3',elevation:18,ceiling:9,outline:square(0,0,20)});b.rooms.push({id:'r3',level:'L3',polygon:square(0,0,20)});
   b.stairs.push({...s,id:'upperFlight',level:'L2',to_level:'L3',rise_to:18});b.roof.sections[0].plate=27;b.roof.sections[0].level='L3';}
  const out=await build(p),floor=[];
  out.root.traverse(o=>{if(o.isMesh&&!o.layers.isEnabled(31)&&o.material.name==='floor'&&o.userData.snapRanges?.some(r=>r.pieceId==='r2'))floor.push(o);});
  const hit=x=>new THREE.Raycaster(new THREE.Vector3(x*.3048,9.1*.3048,-4*.3048),new THREE.Vector3(0,-1,0),0,.2*.3048).intersectObjects(floor,false).length>0;
  out.root.updateMatrixWorld(true);assert.ok(hit(2.2),'L2 foot retains floor');assert.ok(!hit(2+u0+.2),'only trimmed flight cuts L2');
 }
});
await test('each_crossed_floor_uses_its_own_trim_and_generated_sloped_soffit_starts_there',async()=>{
 const p=fixtureStair(),b=p.buildings[0],s=b.stairs[0];
 b.levels.push({id:'L3',elevation:18,ceiling:9,outline:square(0,0,40)});
 for(const l of b.levels)l.outline=square(0,0,40);
 for(const r of b.rooms)r.polygon=square(0,0,40);
 b.rooms.push({id:'r3',level:'L3',polygon:square(0,0,40)});
 Object.assign(s,{opening:'headroom',ceiling:'sloped',to:[26,4],rise_to:18,to_level:'L3',risers:29});
 b.roof.sections=[];
 const out=await build(p),faces=tris(positionsFor(out,s.id,b.id));
 for(const elevation of [9,18]){
  const opening=stairOpening(s,.01,{start:0,elevation});
  assert.ok(faces.some(t=>t.every(v=>Math.abs(v[0]-opening[0][0])<1e-4)&&t.some(v=>Math.abs(v[2]-elevation)<1e-4)),`cut finish at level ${elevation}'s trimmed foot`);
 }
 const trim=stairOpening(s,0,{start:0,elevation:18}),u0=trim[0][0];
 const sloping=faces.filter(t=>area(t.flat())>1e-8&&t.some(v=>v[2]>18+.01));
 assert.ok(sloping.length);
 for(const v of sloping.flat()){assert.ok(v[0]>=u0-1e-4);near(v[2],9+18*(v[0]-u0)/(26-u0));}
});
function containsTriangle(p,t){const signs=t.map((a,i)=>{const b=t[(i+1)%3];return (b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0]);});return signs.every(v=>v>=-1e-5)||signs.every(v=>v<=1e-5);}
function aboveRoof(out,b,s){let max=0,checked=0;const roofs=drawnRoofs.get(b.id);
 for(const t of tris(positionsFor(out,s.id,b.id)))for(const p of [...t,...t.map((a,i)=>a.map((v,j)=>(v+t[(i+1)%3][j])/2)),[0,1,2].map(j=>t.reduce((sum,p)=>sum+p[j],0)/3)]){
  const hits=roofs.filter(r=>containsTriangle(p,r.t));if(!hits.length)continue;checked++;max=Math.max(max,p[2]-Math.min(...hits.map(r=>r.height(p))));
 }assert.ok(checked,'stair vertices, midpoints and centroids checked against drawn roof');return max;}
await test('cut_edges_do_not_overlap_hole_or_notched_slab',async()=>{
 let total=0;
 for(const notch of [false,true])for(const ceiling of ['flat','sloped']){const p=fixtureStair(),b=p.buildings[0];if(!notch)b.rooms[1].polygon=square(0,0,20);
 b.stairs[0].ceiling=ceiling;
 const overlaps=cutEdgeOverlaps(await build(p),b,b.stairs[0]);console.log(JSON.stringify({notch,ceiling,cutEdgeSlabOverlaps:overlaps}));total+=overlaps;}
 assert.equal(total,0);
});
await test('closures_do_not_overlap_cut_edges_with_or_without_head_offset',async()=>{
 let total=0;
 for(const offset of [0,.6])for(const ceiling of ['flat','sloped']){
  const p=fixtureStair(),b=p.buildings[0];b.rooms[1].floor_offset_ft=offset;b.stairs[0].ceiling=ceiling;
  const overlaps=stairFaceOverlaps(await build(p),b,b.stairs[0]);
  console.log(JSON.stringify({offset,ceiling,stairFaceOverlaps:overlaps}));total+=overlaps;
 }
 assert.equal(total,0,'closures and cut edges have no same-facing coplanar overlap');
});
// Slice the actual closure triangles at each sampled point, then check their
// union covers the entire vertical interval. Vertex contact alone misses a
// whole absent side, and two triangles can share a sample's vertical span.
function assertClosureCoverage(result,s,lo,hi,slab,caps,inset=0){
 const polygon=stairOpening(s,inset),dx=s.to[0]-s.from[0],dy=s.to[1]-s.from[1],run2=dx*dx+dy*dy;
 for(const edge of [0,2,3]){
  const a=polygon[edge],b=polygon[(edge+1)%4],ex=b[0]-a[0],ey=b[1]-a[1],len2=ex*ex+ey*ey;
  const faces=tris(edge===3?result.foot:result.sides).filter(t=>t.every(v=>Math.abs(ex*(v[1]-a[1])-ey*(v[0]-a[0]))<1e-5*Math.sqrt(len2)));
  const along=v=>((v[0]-a[0])*ex+(v[1]-a[1])*ey)/len2;
  for(let i=0;i<200;i++){
   const u=(i+.5)/200,p=[a[0]+u*ex,a[1]+u*ey];
   const roof=Math.min(Infinity,...caps.filter(c=>containsTriangle(p,c.tri)).map(c=>c.height(p)));
   const bottom=Math.min(slab,roof),top=Math.min(lo+(hi-lo)*((p[0]-s.from[0])*dx+(p[1]-s.from[1])*dy)/run2,roof);
   const spans=[];
   for(const t of faces){const zs=[];
    for(let j=0;j<3;j++){
     const v=t[j],w=t[(j+1)%3],tv=along(v),tw=along(w);
     if(Math.abs(tv-u)<1e-9)zs.push(v[2]);
     if(Math.abs(tw-tv)>1e-9&&u>=Math.min(tv,tw)-1e-9&&u<=Math.max(tv,tw)+1e-9)zs.push(v[2]+(w[2]-v[2])*(u-tv)/(tw-tv));
    }
    if(zs.length)spans.push([Math.min(...zs),Math.max(...zs)]);
   }
   let covered=bottom;
   for(const [low,high] of spans.sort((a,b)=>a[0]-b[0]))if(low<=covered+1e-5)covered=Math.max(covered,high);
   assert.ok(covered>=Math.max(bottom,top)-1e-5,`edge ${edge} sample ${i}: closure stops at ${covered}, expected ${top}`);
  }
 }
}
const gable=(ridge,height)=>{
 const p=(x,y)=>[x,y,height-.5*Math.abs(y-ridge)];
 return [...p(0,0),...p(20,0),...p(20,ridge),...p(0,0),...p(20,ridge),...p(0,ridge),
  ...p(0,ridge),...p(20,ridge),...p(20,20),...p(0,ridge),...p(20,20),...p(0,20)];
};
for(const ridge of [5.47,5.45,2.53])await test(`sloped_ridge_near_edge_${ridge}_keeps_whole_soffit_and_closures`,()=>{
 const caps=prepareCeilingCaps(gable(ridge,16));
 for(const inset of [0,.01]){
  const result=stairwellSoffit(stair,9,18,8.2,{preparedCaps:caps,closureInset:inset});
  assertClosureCoverage(result,stair,9,18,8.2,caps,inset);
  near(area(result.soffit),36,1e-3);
 }
});
await test('raised_head_floor_clips_closures_at_the_soffit_crossing',()=>{
 const caps=prepareCeilingCaps(roof.positions),result=stairwellSoffit(stair,9,18,9.6,{preparedCaps:caps,closureInset:.01});
 near(area(result.soffit),36,.001);
 assertClosureCoverage(result,stair,9,18,9.6,caps,.01);
 assert.equal(result.foot.length,0,'cut edge owns the foot below the raised floor');
 for(const t of tris([...result.sides,...result.foot]))for(const p of t)
  assert.ok(p[2]>=9.6-1e-5,'closures stay above the floor top');
});
const rotated={...stair,from:[3,15],to:[15,6]},diagonal={...stair,from:[2,2],to:[12,16]};
await test('sloped_lean_to_step_within_edge_strip_has_no_open_seam',()=>{
 const stepY=5.47,p=(x,y)=>[x,y,12+.1*x];
 const lean=[...p(0,stepY),...p(20,stepY),...p(20,20),...p(0,stepY),...p(20,20),...p(0,20)];
 const caps=prepareCeilingCaps([...lean,...roof.positions]);
 const result=stairwellSoffit(stair,9,18,9,{preparedCaps:caps,closureInset:.01});
 near(area(result.soffit),36,.001);
 const faces=tris(result.soffit).filter(t=>t.every(v=>Math.abs(v[1]-stepY)<1e-6));
 const low=x=>caps[0].height([x,stepY]),high=x=>9+.75*(x-2);
 const expected=[[10,low(10)],[13,low(13)],[13,high(13)],[10,high(10)]];
 const missing=cutPolygons(expected,faces.map(t=>t.map(v=>[v[0],v[2]])))
  .reduce((sum,poly)=>sum+Math.abs(poly.reduce((s,p,i)=>{const q=poly[(i+1)%poly.length];return s+p[0]*q[1]-p[1]*q[0];},0))/2,0);
 near(missing,0,1e-5);
});
const shed=[0,0,7,20,0,17,20,20,17,0,0,7,20,20,17,0,20,7],lowGrid=[];
for(let i=0;i<40;i++)for(let j=0;j<40;j++){
 const p=(x,y)=>[x,y,10-.4*Math.abs(y-20)];
 lowGrid.push(...p(i,j),...p(i+1,j),...p(i+1,j+1),...p(i,j),...p(i+1,j+1),...p(i,j+1));
}
for(const [name,s,lo,hi,roof] of [['rotated_shed_8_19',rotated,8,19,shed],['rotated_shed_9_18',rotated,9,18,shed],['diagonal_low_roof',diagonal,9,18,lowGrid]])
await test(`sloped_corner_slivers_${name}`,()=>{
 const result=stairwellSoffit(s,lo,hi,8.2,{preparedCaps:prepareCeilingCaps(roof)});
 const surfaces=tris(result.soffit).filter(t=>area(t.flat())>1e-9).map(t=>t.map(v=>v.slice(0,2)));
 const missing=cutPolygons(stairOpening(s),surfaces).reduce((sum,poly)=>sum+Math.abs(poly.reduce((sum,p,i)=>{const q=poly[(i+1)%poly.length];return sum+p[0]*q[1]-p[1]*q[0];},0))/2,0);
 console.log(JSON.stringify({cornerSliver:name,missingArea:missing}));near(missing,0,1e-4);
});
await test('sloped_ghost_head_room_offset_matches_cut_edges',async()=>{
 const p=fixtureStair(),b=p.buildings[0];b.stairs[0].ceiling='sloped';
 b.rooms[1].floor_offset_ft=.2;
 b.rooms.unshift({id:'ghost',level:'L2',polygon:square(0,0,20),state:'ghost',floor_offset_ft:.6});
 const out=await build(p),faces=tris(positionsFor(out,'stair')).filter(t=>area(t.flat())<1e-8);
 const closures=faces.filter(t=>Math.max(...t.map(p=>p[2]))>9.6+1e-4);
 assert.ok(closures.length);near(Math.min(...closures.flat().map(p=>p[2])),9.6);
 assert.equal(cutEdgeOverlaps(out,b,b.stairs[0]),0);
});
await test('sloped_low_roof_clamps_soffit_and_closures',async()=>{
 const p=fixtureStair(),b=p.buildings[0];b.roof.sections[0].plate=11;b.roof.sections[0].ridge='x';b.stairs[0].ceiling='sloped';
 const out=await build(p,kit(),probe),positions=positionsFor(out,'stair'),surfaces=tris(positions).filter(t=>area(t.flat())>1e-8),faces=tris(positions).filter(t=>area(t.flat())<1e-8);
 const above=aboveRoof(out,b,b.stairs[0]);console.log(JSON.stringify({lowRoofSlopedMaxAbove:above}));assert.ok(above<1e-4,'sloped stair stays below roof');
 near(area(surfaces.flat(2)),36,.01);
 // The full opening stays covered; shaft faces sit .01 ft inside its edge.
 // Sample complete vertical spans there against the independently drawn roof.
 const caps=drawnRoofs.get(b.id).map(r=>({tri:r.t,height:r.height}));
 const isCutEdge=t=>Math.abs(Math.min(...t.map(p=>p[2]))-8.2)<1e-4&&Math.abs(Math.max(...t.map(p=>p[2]))-9)<1e-4;
 const cutEdges=faces.filter(isCutEdge),closures=faces.filter(t=>!isCutEdge(t));
 assert.ok(cutEdges.length&&closures.length,'cut edges and closures inspected separately');
 assertClosureCoverage({sides:closures.flat(2),foot:closures.flat(2)},b.stairs[0],9,18,9,caps,.01);
});
await test('roof_below_slab_clips_both_ends_of_closing_faces',()=>{
 const roof=[0,0,7,20,0,17,20,20,17,0,0,7,20,20,17,0,20,7];
 const result=stairwellSoffit(stair,9,18,9,{preparedCaps:prepareCeilingCaps(roof)});
 near(area(result.soffit),36,.01);
 for(const t of tris([...result.soffit,...result.sides,...result.foot]))for(const p of t)assert.ok(p[2]<=7+.5*p[0]-.02+1e-5);
 for(const p of tris(result.soffit).flat())near(p[2],7+.5*p[0]-.02);
 assert.equal(result.foot.length,0,'foot closes at roof when roof is below slab');
 assert.ok(tris(result.sides).flat().some(p=>Math.abs(p[2]-9)<1e-5),'side still meets floor top where roof is higher');
});
await test('sloped_storey_visibility_head_room_offset_and_empty_flight',async()=>{
 const p=fixtureStair(),b=p.buildings[0];b.stairs[0].ceiling='sloped';b.rooms[1].floor_offset_ft=.6;
 const out=await build(p),pos=positionsFor(out,'stair'),surfaces=tris(pos).filter(t=>area(t.flat())>1e-8);
 assert.ok(surfaces.length);near(Math.min(...tris(pos).flat().map(p=>p[2])),8.8);
 for(const z of [8.8,9.6])assert.ok(tris(pos).flat().some(p=>Math.abs(p[2]-z)<1e-4),'cut edges follow offset');
 out.groups.roof.visible=false;
 const visible=[];out.root.traverseVisible(o=>{if(o.isMesh&&(o.userData.snapRanges||[]).some(r=>r.pieceId==='stair')&&o.userData.part==='ceiling')visible.push(o);});
 assert.ok(visible.some(o=>o.parent.name==='a:L2'&&tris(positionsFor({root:o},'stair')).some(t=>area(t.flat())>1e-8)),'soffit stays visible with roof hidden');
 b.stairs[0].to=[...b.stairs[0].from];assert.deepEqual(G.stairHoles(b,b.levels[1]),[]);
});
await test('flat_patch_area_line_and_room_overlap',()=>{
 const p=flatten(flatCeilingPatches({polygon:hole},[roof],18,{cuts:[],fallbackGroup:'roof'}));near(area(p),36,.01);
 for(const t of tris(p))for(const v of t)near(v[2],18);
 const covered=flatten(flatCeilingPatches({polygon:hole},[roof],18,{cuts:[hole],fallbackGroup:'roof'}));assert.equal(covered.length,0);
 near(area(flatten(flatCeilingPatches({polygon:hole},[roof],18,{cuts:[square(2,2.5,6,3)],fallbackGroup:'roof'}))),18,.01);
});
await test('flat_patch_follows_low_roof_and_closes_steps',()=>{
 const low={group:'roof',positions:[0,0,14,20,0,24,20,20,24,0,0,14,20,20,24,0,20,14],offset:0};
 const p=flatten(flatCeilingPatches({polygon:hole},[low],18,{fallbackGroup:'roof'}));near(area(p),36,.01);
 for(const t of tris(p))for(const v of t)near(v[2],Math.min(18,14+v[0]/2));
});
await test('sloped_endpoints_constant_clearance_rotated_width_and_closures',()=>{
 for(const [from,to] of [[[2,4],[14,4]],[[4,2],[4,14]],[[2,2],[10.485281374,10.485281374]]]){
 const s={...stair,from,to};const result=stairwellSoffit(s,9,18,8.2);
 near(area(result.soffit),36,.01);assert.ok(result.sides.length&&result.foot.length);
 near(area3D(result.sides),2*12*((9+18)/2-8.2),.01);near(area3D(result.foot),3*(9-8.2),.01);
 const dx=to[0]-from[0],dy=to[1]-from[1],len2=dx*dx+dy*dy;
 for(const t of tris(result.soffit))for(const v of t){const u=((v[0]-from[0])*dx+(v[1]-from[1])*dy)/len2;near(v[2],9+9*u);}
 for(let i=0;i<5;i++){
 const u=i/4,point=[from[0]+dx*u,from[1]+dy*u];
 const triangle=tris(result.soffit).find(t=>{const signs=t.map((a,j)=>{const b=t[(j+1)%3];return (b[0]-a[0])*(point[1]-a[1])-(b[1]-a[1])*(point[0]-a[0]);});return signs.every(v=>v>=-1e-6)||signs.every(v=>v<=1e-6);});assert.ok(triangle);
 const [a,b,c]=triangle,den=(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
 const v=((point[0]-a[0])*(c[1]-a[1])-(point[1]-a[1])*(c[0]-a[0]))/den;
 const w=((b[0]-a[0])*(point[1]-a[1])-(b[1]-a[1])*(point[0]-a[0]))/den;
 const nosing=9*u+9/stair.risers;
 near(a[2]+v*(b[2]-a[2])+w*(c[2]-a[2])-nosing,9-9/stair.risers);
 }
 const faces=[...tris(result.sides),...tris(result.foot)];
 for(const t of tris(result.soffit))for(const v of t)assert.ok(faces.some(t=>t.some(p=>p.every((n,i)=>Math.abs(n-v[i])<.01))),'soffit edge closed');
 assert.ok(faces.flat().some(p=>Math.abs(p[2]-8.2)<.01));
 }
 const unequal=stairwellSoffit(stair,8,19,8.2);assert.ok(unequal.sides.every(Number.isFinite));
 near(Math.min(...tris(unequal.soffit).flat().map(p=>p[2])),8);near(Math.max(...tris(unequal.soffit).flat().map(p=>p[2])),19);
});
await test('floor_cut_edges_cover_thickness_and_face_hole_for_both_windings',()=>{
 for(const poly of [hole,[...hole].reverse()]){
 const p=stairHoleEdges(poly,8.2,9);assert.equal(tris(p).length,8);
 for(let edge=0;edge<4;edge++){
 const ts=tris(p).slice(edge*2,edge*2+2),a=poly[edge],b=poly[(edge+1)%4];
 for(const xy of [a,b])for(const z of [8.2,9])assert.ok(ts.flat().some(v=>Math.hypot(v[0]-xy[0],v[1]-xy[1],v[2]-z)<.01));
 for(const [a,b,c] of ts){const normal=[(b[1]-a[1])*(c[2]-a[2])-(b[2]-a[2])*(c[1]-a[1]),(b[2]-a[2])*(c[0]-a[0])-(b[0]-a[0])*(c[2]-a[2])];
 assert.ok(normal[0]*(8-a[0])+normal[1]*(4-a[1])>0,'normal faces hole');}
 }
 }
});
await test('generator_stair_patch_room_overlap_sloped_and_no_upper_footprint',async()=>{
 const p=fixtureStair();let out=await build(p),pos=positionsFor(out,'stair');near(area(pos),36,.01);assert.ok(pos.length);
 for(const v of tris(pos).flat())if(v[2]>10)near(v[2],18);
 p.buildings[0].rooms[1].polygon=square(0,0,20);out=await build(p);near(area(positionsFor(out,'stair')),0,.01);
 p.buildings[0].stairs[0].ceiling='sloped';out=await build(p);near(area(positionsFor(out,'stair')),36,.01);
 p.buildings[0].stairs[0].ceiling='flat';p.buildings[0].levels[1].outline=square(16,16,4);p.buildings[0].rooms[1].polygon=square(16,16,4);
 p.buildings[0].walls=p.buildings[0].walls.filter(w=>w.level==='L1');out=await build(p);pos=positionsFor(out,'stair');near(area(pos),36,.01);assert.ok(tris(pos).flat().some(v=>v[2]>18.1),'vaulted opening follows roof');
 p.buildings[0].levels.pop();p.buildings[0].rooms.pop();delete p.buildings[0].stairs[0].to_level;
 out=await build(p);pos=positionsFor(out,'stair');near(area(pos),36,.01);assert.ok(tris(pos).flat().some(v=>v[2]>18.1),'no target storey uses roof underside');
});
await test('owning_flat_room_keeps_stair_patch_and_soffit_at_equal_plate',async()=>{
 for(const ceiling of ['flat','sloped'])for(const owned of [true,false]){
  const p=fixtureStair(),b=p.buildings[0];
  Object.assign(b.stairs[0],{from:[2,1.6],to:[14,1.6],width:3,ceiling});
  b.rooms[1].polygon=owned?[[0,0],[20,0],[20,20],[0,20],[0,3.1],[13.9,3.1],[13.9,.1],[0,.1]]:square(16,16,4);
  Object.assign(b.roof.sections[0],{ridge:'x',plate:18});
  const out=await build(p),pos=positionsFor(out,'stair');
  const surfaces=tris(pos).filter(t=>area(t.flat())>1e-8);
  assert.ok(surfaces.length,'stair overhead geometry inspected');
  if(owned){
   if(ceiling==='flat')for(const v of surfaces.flat())near(v[2],18);
   else for(const v of surfaces.flat())near(v[2],9+9*(v[0]-2)/12);
  }else{
   const depth=.25*Math.hypot(1,.5)+.02;
   for(const v of surfaces.flat())assert.ok(v[2]<=18+.5*v[1]-depth+1e-4,'unowned opening keeps roof-following cap');
  }
  console.log('STAIR_BEARING_COST '+JSON.stringify({ceiling,owned,draws:counts(out).draws,triangles:pos.length/9}));
 }
});
await test('generator_low_roof_caps_flat_patch_and_every_crossed_floor_has_edges',async()=>{
 const p=fixtureStair(),b=p.buildings[0];b.roof.sections[0].plate=11;b.roof.sections[0].ridge='x';
 let out=await build(p),pos=positionsFor(out,'stair');near(area(pos),36,.01);
 const depth=.25*Math.hypot(1,.5)+.02;
 for(const t of tris(pos).filter(t=>area(t.flat())>1e-8))for(const v of t)near(v[2],Math.min(18,11+.5*Math.min(v[1],20-v[1])-depth));
 const multi=fixtureStair(),mb=multi.buildings[0];
 mb.levels.push({id:'L3',elevation:18,ceiling:9,outline:square(0,0,20)});
 mb.rooms.push({id:'r3',level:'L3',polygon:structuredClone(mb.rooms[1].polygon),state:'settled'});
 mb.stairs[0].rise_to=18;mb.stairs[0].to_level='L3';mb.stairs[0].to=[20,4];
 mb.roof.sections[0].plate=27;mb.roof.sections[0].level='L3';
 out=await build(multi);pos=positionsFor(out,'stair');
 const vertical=tris(pos).filter(t=>area(t.flat())<1e-8);
 for(const floor of [9,18])for(const z of [floor-.8,floor])assert.ok(vertical.flat().some(v=>Math.abs(v[2]-z)<.01),`floor ${floor} closed to ${z}`);
});
for(const [name,p] of [['fixture',fixtureStair()],['household',input.household],['owner',input.owner]])
await test(name+'_batches_materials_closure_and_overlaps',async()=>{
 if(!p){console.log('SKIP owner export absent; pass --read');return;}
 const before=counts(await build(p,kit(),old)),out=await build(p,kit(),probe),after=counts(out);
 console.log(JSON.stringify({name,before,after}));assert.deepEqual(after,before,'no extra draws or material names');
 const sloped=structuredClone(p);for(const b of sloped.buildings)for(const s of b.stairs||[])s.ceiling='sloped';
 const slopedOut=await build(sloped,kit(),probe),slopedCounts=counts(slopedOut);console.log(JSON.stringify({name,sloped:slopedCounts}));
 assert.deepEqual(slopedCounts,before,'sloped ceilings keep the existing draw/material budget');
 let eligible=0,closed=0;
 for(const b of p.buildings)for(const s of b.stairs||[]){
 const overlaps=cutEdgeOverlaps(out,b,s),slopedOverlaps=cutEdgeOverlaps(slopedOut,b,{...s,ceiling:'sloped'}),flatAbove=aboveRoof(out,b,s),slopedAbove=aboveRoof(slopedOut,b,s);
 const flatStairOverlaps=stairFaceOverlaps(out,b,s),slopedStairOverlaps=stairFaceOverlaps(slopedOut,b,s);
 console.log(JSON.stringify({fixture:name,stair:eligible+1,cutEdgeSlabOverlaps:overlaps,slopedClosureSlabOverlaps:slopedOverlaps,flatStairOverlaps,slopedStairOverlaps,flatMaxAbove:flatAbove,slopedMaxAbove:slopedAbove}));
 assert.equal(flatStairOverlaps,0);assert.equal(slopedStairOverlaps,0);
 assert.equal(overlaps,0);assert.equal(slopedOverlaps,0);assert.ok(flatAbove<1e-4&&slopedAbove<1e-4,'Flat and Sloped stay under drawn roof');
 const pos=positionsFor(out,s.id,b.id);assert.ok(pos.every(Number.isFinite));
 const upper=b.levels.find(l=>l.id===s.to_level)||b.levels.find(l=>Math.abs(l.elevation-s.rise_to)<1e-5);
 const {stairOpening,polygonsOverlap,trimHole}=await import(file('static/twin/twin_ceilings.js'));
 const opening=stairOpening(s);
 const roomPositions=(b.rooms||[]).filter(r=>r.level===upper?.id).flatMap(r=>positionsFor(out,r.id,b.id,'room'));
 // A stacked flight cuts its own opening through the upstairs ceiling;
 // its body counts as closure only inside that flight's own opening.
 const stackedPositions=result=>(b.stairs||[])
  .filter(o=>o!==s&&o.level===upper?.id&&polygonsOverlap(stairOpening(o),opening))
  .flatMap(o=>tris(positionsFor(result,o.id,b.id,'stair',true))
   .filter(t=>area(t.flat())>1e-8)
   .flatMap(t=>trimHole(t.map(v=>v.slice(0,2)),stairOpening(o))));
 // A retained low roof can already close part of a legacy stair below its
 // authored head height. Count those actual upstairs ceiling faces too.
 const overhead=[...tris([...pos,...roomPositions]).filter(t=>area(t.flat())>1e-8)
  .map(t=>t.map(v=>v.slice(0,2))),...stackedPositions(out)];
 const missing=cutPolygons(opening,overhead).reduce((sum,poly)=>sum+Math.abs(poly.reduce((s,a,i)=>{const q=poly[(i+1)%poly.length];return s+a[0]*q[1]-a[1]*q[0];},0))/2,0);
 const slopedOverhead=[...tris([...positionsFor(slopedOut,s.id,b.id),
  ...(b.rooms||[]).filter(r=>r.level===upper?.id).flatMap(r=>positionsFor(slopedOut,r.id,b.id,'room'))])
  .filter(t=>area(t.flat())>1e-8).map(t=>t.map(v=>v.slice(0,2))),...stackedPositions(slopedOut)];
 const slopedMissing=cutPolygons(opening,slopedOverhead).reduce((sum,poly)=>sum+Math.abs(poly.reduce((s,a,i)=>{const q=poly[(i+1)%poly.length];return s+a[0]*q[1]-a[1]*q[0];},0))/2,0);
 eligible++;if(missing<.01)closed++;
 console.log(JSON.stringify({fixture:name,stair:eligible,closureArea:area(pos),roomArea:area(roomPositions),missing,slopedMissing,rise:s.rise_to,height:pos.length?[Math.min(...tris(pos).flat().map(v=>v[2])),Math.max(...tris(pos).flat().map(v=>v[2]))]:null}));
 assert.ok(missing<.01,`${name} building stair has ${missing} sq ft without an overhead closure`);
 assert.ok(slopedMissing<.01,`${name} Sloped stair has ${slopedMissing} sq ft without an overhead closure`);
 }
 console.log(`${name}: stair openings with closure=${closed}, generated=${eligible}, stored stairs=${p.buildings.reduce((n,b)=>n+(b.stairs||[]).length,0)}`);
 if(name==='owner')assert.ok(closed>0,'owner building stairs closed');
 if(name==='fixture'){
 const explicit=structuredClone(p);explicit.buildings[0].stairs[0].ceiling='flat';assert.deepEqual(signature(out),signature(await build(explicit)));
 explicit.buildings[0].stairs[0].ceiling='sloped';assert.deepEqual(counts(await build(explicit)),before);
 }
});
await test('porch_and_open_air_target_unchanged',async()=>{
 for(const kind of ['porch','open_air']){
 const p=fixtureStair();p.buildings[0].levels[1].kind=kind;
 assert.deepEqual(signature(await build(p)),signature(await build(p,kit(),old)));
 }
 const p=fixtureStair();p.buildings[0].rooms[1].kind='porch';p.buildings[0].porches=[{id:'porch',level:'L2',floor:9,polygon:square(0,0,20)}];
 assert.deepEqual(signature(await build(p)),signature(await build(p,kit(),old)));
});
finish();
"""


def owner_with_finishes(path):
    """Keep structural finish references, without forwarding labels or assets."""
    plan = owner_plan(path)
    raw = json.loads(path.read_text(encoding='utf-8-sig'))
    model = raw.get('model', raw)

    def reference(value):
        if not isinstance(value, dict):
            return {}
        return {k: v for k, v in value.items() if k in ('id', 'color', 'uv')}

    def finishes(target, source):
        if isinstance(source.get('materials'), dict):
            target['materials'] = {role: reference(ref) for role, ref in source['materials'].items()}
        for field in ('ceiling_material', 'floor_material', 'wall_material'):
            if isinstance(source.get(field), dict):
                target[field] = reference(source[field])

    finishes(plan, model)
    for building in plan['buildings']:
        source = next(b for b in model['buildings'] if b['id'] == building['id'])
        finishes(building, source)
        for field in ('levels', 'rooms', 'walls', 'stairs'):
            sources = {p['id']: p for p in source.get(field, [])}
            for piece in building.get(field, []):
                finishes(piece, sources.get(piece.get('id'), {}))
    return plan


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--read', type=Path)
    args = parser.parse_args()
    household = json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8'))
    owner = owner_with_finishes(args.read) if args.read and args.read.is_file() else None
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'household': household, 'owner': owner}, timeout=240)
    print(output)
    sys.exit(code if code is not None else 1)
