"""Real-mesh horizontal seam rays; invented fixtures and an opt-in export."""
import os
import json
import sys
from pathlib import Path

from twin_editor_dom import PRELUDE, run_node
from roof_profile import HOOK, instrument

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE.replace('const ALL = [];', HOOK + '\nconst ALL = [];') + r"""
globalThis.__roofProfile={};
const G=await import(file('static/twin/twin_generator.js'));
const R=await import(file('static/twin/twin_roof.js'));
const E=await import(file('static/twin/sky/eave_streams.js'));
const U=await import(file('static/twin/gutters.js'));
const {seamGaps,elevatedSeamGaps}=await import(file('tests/twin_seam_probe.mjs'));
const rect=(x,y,X,Y)=>[[x,y],[X,y],[X,Y],[x,Y]];
const roof=(id,r,extra={})=>({id,roof:id,kind:'gable',rect:r,ridge:'y',plate:10.08,pitch:12,overhang:1,level:'L1',...extra});
const house=ss=>({id:'b',base:0,position:[0,0],rotation:0,
 levels:[{id:'L1',elevation:0,ceiling:10,outline:rect(0,0,22,24)}],walls:[],rooms:[],openings:[],roofs:[],
 roof:{sections:ss,flags:[],extensions:[]},porches:[],stairs:[],fixtures:[],items:[],anchors:[],lights:[]});
async function build(b){globalThis.__fasciaGeometry=[];const out=G.buildTwin({buildings:[b],site:{},materials:{}},{materials:{}},'low',{viewing:true});await out.ready;out.fasciaGeometry=globalThis.__fasciaGeometry;return out;}
function pieceTriangles(out,bid,id,domain=null,materialName=null){
 const result=[];
 for(const o of out.pieces.get(`${bid}:${id}`)||[]){
  if(!o.isMesh||o.layers.isEnabled(31))continue;
  if(domain&&o.parent?.name!==`${bid}:${domain}`)continue;
  if(materialName&&o.material.name!==materialName)continue;
  const g=o.geometry,p=g.attributes.position,ii=g.index?.array||Array.from({length:p.count},(_,i)=>i);
  const ranges=o.userData.snapRanges?.filter(r=>r.pieceId===id)||[{start:0,count:ii.length}];
  for(const r of ranges)for(let t=r.start;t<r.start+r.count;t+=3)
   result.push(Array.from(ii.slice(t,t+3),i=>[p.getX(i),-p.getZ(i),p.getY(i)]));
 }
 return result;
}
function gutterTriangles(out){
 const result=[],meshes=new Set();
 out.root.traverse(o=>{
  if(!o.isMesh||o.layers.isEnabled(31))return;
  const ranges=(o.userData.snapRanges||[]).filter(r=>r.part==='gutter');
  if(!ranges.length)return;
  meshes.add(o);
  const g=o.geometry,p=g.attributes.position,ii=g.index?.array||Array.from({length:p.count},(_,i)=>i);
  for(const r of ranges)for(let t=r.start;t<r.start+r.count;t+=3)
   result.push(Array.from(ii.slice(t,t+3),i=>[p.getX(i),-p.getZ(i),p.getY(i)]));
 });
 return {tris:result,meshes:[...meshes]};
}
function triCovers2D(tri,x,y){
 const signs=tri.map((p,i)=>{const q=tri[(i+1)%3];return (q[0]-p[0])*(y-p[1])-(q[1]-p[1])*(x-p[0]);});
 return signs.every(s=>s>=-1e-5)||signs.every(s=>s<=1e-5);
}
function assertDormerClipped(out,b,dormerId,parentId,label){
 const sections=out.roofSurfaces.get(b.id).sections;
 const parent=sections.find(s=>s.id===parentId);
 const dormer=sections.find(s=>s.id===dormerId);
 const authoredParent=b.roof.sections.find(s=>s.id===parentId);
 assert.ok(parent&&dormer&&authoredParent,`${label}: parent and dormer sections exist`);
 const dormerTris=pieceTriangles(out,b.id,dormerId);
 assert.ok(dormerTris.length>0,`${label}: dormer has drawn triangles`);
 let worst=0,worstAt=null;
 for(const tri of dormerTris){
  const mid=[0,1,2].map(k=>(tri[0][k]+tri[1][k]+tri[2][k])/3);
  const samples=[...tri,mid,
   ...tri.map((p,i)=>p.map((v,k)=>(v+tri[(i+1)%3][k])/2)),
   ...tri.map(p=>p.map((v,k)=>v*.999+mid[k]*.001))];
  for(const p of samples){
   const pz=R.sectionHeight(parent,p[0],p[1]);
   if(pz!==null&&pz-p[2]>worst){worst=pz-p[2];worstAt={p,pz};}
  }
 }
 assert.ok(worst<=1e-3,`${label}: dormer triangle drops ${worst.toFixed(4)} ft below parent at ${JSON.stringify(worstAt)}`);
 // Parent's drawn top skin under the dormer footprint stays closed against its authored height and footprint.
 const parentPlanes=R.planes(authoredParent);
 const planeZ=(x,y)=>Math.min(...parentPlanes.map(q=>q[0]*x+q[1]*y+q[2]));
 const parentTop=pieceTriangles(out,b.id,parentId).filter(tri=>{
  const area=Math.abs((tri[1][0]-tri[0][0])*(tri[2][1]-tri[0][1])-(tri[1][1]-tri[0][1])*(tri[2][0]-tri[0][0]))/2;
  if(area<=1e-7)return false;
  const mid=[0,1,2].map(k=>(tri[0][k]+tri[1][k]+tri[2][k])/3);
  const pmz=R.sectionHeight(authoredParent,mid[0],mid[1]);
  return pmz!==null&&Math.abs(mid[2]-pmz)<1e-3&&tri.every(p=>Math.abs(p[2]-planeZ(p[0],p[1]))<1e-3);
 });
 assert.ok(parentTop.length>0,`${label}: parent has drawn top-skin triangles`);
 const [dx0,dy0,dx1,dy1]=dormer.rect;
 let checked=0;
 for(const fx of [.2,.5,.8])for(const fy of [.15,.5,.85]){
  const x=dx0+(dx1-dx0)*fx,y=dy0+(dy1-dy0)*fy;
  const authoredZ=R.sectionHeight(authoredParent,x,y);
  if(authoredZ===null)continue;
  checked++;
  const preparedZ=R.sectionHeight(parent,x,y);
  assert.ok(preparedZ!==null&&Math.abs(preparedZ-authoredZ)<1e-3,
   `${label}: parent prepared height missing or altered at (${x.toFixed(2)},${y.toFixed(2)}): got ${preparedZ}, authored ${authoredZ.toFixed(4)}`);
  assert.ok(parentTop.some(tri=>triCovers2D(tri,x,y)),`${label}: parent top skin closed under dormer at (${x.toFixed(2)},${y.toFixed(2)})`);
 }
 assert.ok(checked>=6,`${label}: checked multiple parent samples under dormer`);
 return {dormerTris:dormerTris.length,worst};
}
const bay=()=>house([roof('front',[0.0033333333333,.5833333333333,22,24]),
 roof('bay',[6,0,16,1],{kind:'hip',ridge:'x',plate:10,pitch:6})]);
await test('bay hip overhang meets the gable across the open wall',async()=>{
 const b=bay(),out=await build(b),gaps=seamGaps(out,b).filter(g=>g.roof==='bay'&&g.against==='front:gable:0');
 if(input.noCarry)assert.ok(gaps.length,'negative control must find the missing carried siding');
 else assert.deepEqual(gaps,[]);
});
const shallowBay=()=>{
 const b=house([roof('front',[.004,1,22,25],{plate:10+1/12}),
  roof('bay',[6,0,16,7/6],{kind:'hip',ridge:'y',plate:10,pitch:6})]);
 b.levels[0].outline=[[0,1],[6,1],[6,0],[16,0],[16,1],[22,1],[22,25],[0,25]];
 return b;
};
const trueL=()=>{
 const b=house([roof('main',[0,0,20,24],{ridge:'x',plate:10}),roof('wing',[20,0,32,14],{plate:10})]);
 b.levels[0].outline=[[0,0],[32,0],[32,14],[20,14],[20,24],[0,24]];return b;
};
const triple=()=>{
 const b=shallowBay();b.roof.sections[0].plate=10.5;
 b.roof.sections.push(roof('wing',[11,-3,22,10],{plate:10.2,pitch:6}));return b;
};
function assertNondegenerate(out,label){
 let count=0;
 out.root.traverse(o=>{
  if(!o.isMesh||o.layers.isEnabled(31)||!['roof','siding'].includes(o.material.name))return;
  const p=o.geometry.attributes.position,ii=o.geometry.index?.array||Array.from({length:p.count},(_,i)=>i);
  for(let t=0;t<ii.length;t+=3){
   const a=new THREE.Vector3().fromBufferAttribute(p,ii[t]),b=new THREE.Vector3().fromBufferAttribute(p,ii[t+1]),c=new THREE.Vector3().fromBufferAttribute(p,ii[t+2]);
   assert.ok(b.sub(a).cross(c.sub(a)).length()/2>1e-8,label+' nondegenerate '+o.parent.name);count++;
  }
 });
 assert.ok(count>0,label+' checks roof and siding triangles');
}
const THREE=await import('three');
await test('equal-plate L adds zero gable triangles against d49d9161',async()=>{
 const b=trueL(),out=await build(b);
 // Literal d49d9161 counts, including the eight-foot cutaway split.
 for(const domain of ['gableFull','gableCut'])
  assert.deepEqual(['main','wing'].map(id=>pieceTriangles(out,b.id,id,domain).length),domain==='gableFull'?[2,3]:[4,3]);
 // The old horizontal probe missed a real roof slot here too (33 elevated
 // misses at d49d9161). Restoring roof/soffit legitimately changes their
 // triangulation, while the unrelated gable triangle counts stay identical.
 const elevated=elevatedSeamGaps(out,b,'wing','main');
 if(input.noCarry)assert.ok(elevated.length);else assert.deepEqual(elevated,[]);
});
await test('three overlapping roofs do not stack bridges or bury siding',async()=>{
 const b=triple(),out=await build(b),ss=out.roofSurfaces.get(b.id).sections;
 const tris=pieceTriangles(out,b.id,'front','gableFull'),seen=new Set();
 for(const tri of tris){
  assert.ok(tri.every(p=>Math.abs(p[1]-tri[0][1])<1e-5),'only vertical gable siding');
  const key=JSON.stringify(tri.map(p=>p.map(v=>v.toFixed(5))).sort());
  assert.ok(!seen.has(key),'no stacked siding');seen.add(key);
  const mid=[0,1,2].map(k=>tri.reduce((sum,p)=>sum+p[k],0)/3);
  for(const p of [mid,...tri.map(p=>p.map((v,k)=>v*.999+mid[k]*.001))])for(const s of ss){
   if(s.id==='front')continue;
   const h=R.sectionHeight(s,p[0],p[1]);
   assert.ok(h===null||p[2]>=h-1e-4,'siding stays outside '+s.id+' solid');
  }
 }
});
await test('all roof and siding triangles in seam fixtures have area above 1e-8',async()=>{
 for(const [label,b] of [['bay',bay()],['shallow',shallowBay()],['trueL',trueL()],['triple',triple()],['household',input.household.buildings[0]]])
  assertNondegenerate(await build(b),label);
});
await test('shallow bay stops under the gable overhang with no backing wall',async()=>{
 const b=shallowBay();
 const out=await build(b),gaps=seamGaps(out,b).filter(g=>g.roof==='bay'&&g.against==='front:gable:0');
 console.log('SHALLOW_BAY_MISSES '+gaps.length);
 if(input.noCarry)assert.ok(gaps.length,'negative control must detect the absent shallow-bay carry');
 else assert.deepEqual(gaps,[]);
 const elevated=elevatedSeamGaps(out,b,'bay','front');
 if(input.noCarry)assert.ok(elevated.length,'negative control opens the roof from above');
 else assert.deepEqual(elevated,[],'FrontSide roof closes the top of the bay');
});
await test('shallow bay carries on either axis and end, with world transforms',async()=>{
 for(const rear of [false,true])for(const transpose of [false,true]){
  const b=shallowBay(),move=([x,y])=>{if(rear)y=26-y;return transpose?[y,x]:[x,y];};
  b.levels[0].outline=b.levels[0].outline.map(move);
  for(const s of b.roof.sections){
   const corners=[move(s.rect.slice(0,2)),move(s.rect.slice(2))];
   s.rect=[...corners[0].map((v,i)=>Math.min(v,corners[1][i])),...corners[0].map((v,i)=>Math.max(v,corners[1][i]))];
   if(transpose)s.ridge='x';
  }
  b.position=[37,-14];b.rotation=31;b.base=7;
  const out=await build(b),gaps=seamGaps(out,b).filter(g=>g.roof==='bay'&&g.against===`front:gable:${rear?1:0}`);
  if(input.noCarry)assert.ok(gaps.length);else assert.deepEqual(gaps,[]);
  const elevated=elevatedSeamGaps(out,b,'bay','front');
  if(input.noCarry)assert.ok(elevated.length);else assert.deepEqual(elevated,[],'elevated rays honour transforms');
 }
});
await test('shallow bay roof edits keep scoped gable triangles equal to cold builds',async()=>{
 const {structurePatch}=await import(file('static/twin/structure_patch.js'));
 const before=shallowBay(),b=structuredClone(before);b.roof.sections[1].plate=9.97;
 const scope=structurePatch(before,b);
 assert.equal(scope.fallback,null);
 for(const id of ['front','bay'])assert.ok(scope.roofs.has(id),'scope includes '+id);
 const cold=await build(b),warm=G.buildStructurePatch({buildings:[b],site:{},materials:{}},b,scope,{materials:{}},'low',{viewing:true});
 await warm.ready;
 for(const id of ['front','bay'])assert.deepEqual(pieceTriangles(warm,b.id,id),pieceTriangles(cold,b.id,id),'cold/patch '+id);
});
await test('shallow bay gable window patches retain the carried siding',async()=>{
 const b=shallowBay();b.openings=[{id:'window',section:'front',gable:'front',x:11,width:2,sill:3,head:5,kind:'window'}];
 const p={buildings:[b],site:{},materials:{}},cold=await build(b);
 for(const openingRoofContext of [null,cold.buildings.get(b.id).model.openingRoofContexts.get(b.id)]){
  const warm=G.buildOpeningPatch(p,b,[],{materials:{}},'low',{viewing:true,gableSections:new Set(['front']),openingRoofContext});
  await warm.ready;
  for(const domain of ['gableFull','gableCut'])
   assert.deepEqual(pieceTriangles(warm,b.id,'front',domain),pieceTriangles(cold,b.id,'front',domain),'cold/opening-patch '+domain);
 }
});
await test('supported porch first preserves cold roof pick proxies in every opening context',async()=>{
 const b=shallowBay();
 b.roof.sections.unshift(roof('porch0',[-8,-4,-2,5],{kind:'shed',low_side:'x0',plate:8,pitch:3,support:{kind:'post',count:2}}));
 b.openings=[{id:'window',section:'front',gable:'front',x:11,width:2,sill:3,head:5,kind:'window'}];
 const p={buildings:[b],site:{},materials:{}},cold=await build(b);
 const context=cold.buildings.get(b.id).model.openingRoofContexts.get(b.id);
 const partial={...context};delete partial.roofLayers;
 const proxy=out=>{const o=out.pickObjects.get('b:front');return o?Array.from(o.geometry.attributes.position.array):[];};
 assert.ok(proxy(cold).length,'cold roof has a proxy');
 for(const openingRoofContext of [null,context,partial]){
  const warm=G.buildOpeningPatch(p,b,[],{materials:{}},'low',{viewing:true,gableSections:new Set(['front']),openingRoofContext});
  await warm.ready;assert.deepEqual(proxy(warm),proxy(cold),'cold/patch pick proxy');
 }
});
await test('wall-only opening patches skip lower layers; gable proxies compute them on demand',async()=>{
 const b=shallowBay(),p={buildings:[b],site:{},materials:{}};
 for(const gableSections of [null,new Set(),new Set(['front'])]){
  globalThis.__roofLayerPasses=0;
  const out=G.buildOpeningPatch(p,b,[],{materials:{}},'low',{viewing:true,gableSections,openingRoofContext:null});
  await out.ready;assert.equal(globalThis.__roofLayerPasses,gableSections?.size?1:0);
 }
});
await test('consecutive wall-only patches reuse envelope and storey positions, then lazily cache gable layers',async()=>{
 const b=shallowBay();
 b.walls=[{id:'wall',from:[0,1],to:[0,25],level:'L1',height:10,thickness:.5,exterior:true}];
 const p={buildings:[b],site:{},materials:{}};
 const patch=(openingRoofContext,gableSections=null)=>G.buildOpeningPatch(p,b,['wall'],{materials:{}},'low',
  {viewing:true,gableSections,openingRoofContext});
 globalThis.__roofEnvelopeCalls=0;
 const first=patch(null);await first.ready;
 const context=first.openingRoofContexts.get(b.id);
 assert.ok(globalThis.__roofEnvelopeCalls>0);assert.equal(context.roofLayers,null);
 assert.ok(context.storeyPositions.has('L1'),'first patch cached the wall storey');
 globalThis.__roofEnvelopeCalls=0;
 const second=patch(context);await second.ready;
 const warm=second.openingRoofContexts.get(b.id);
 assert.equal(globalThis.__roofEnvelopeCalls,0,'wall drag frame is entirely cached');
 assert.equal(warm.envelope,context.envelope);
 assert.equal(warm.storeyPositions.get('L1'),context.storeyPositions.get('L1'));
 globalThis.__roofEnvelopeCalls=0;
 const gable=patch(warm,new Set(['front']));await gable.ready;
 assert.equal(globalThis.__roofEnvelopeCalls,1,'only the missing lower-layer pass runs');
 assert.ok(warm.roofLayers,'lazy layers are stored back on the supplied context');
 globalThis.__roofEnvelopeCalls=0;
 const again=patch(warm,new Set(['front']));await again.ready;
 assert.equal(globalThis.__roofEnvelopeCalls,0,'subsequent gable patch reuses lazy layers');
});
await test('shallow bay fascia and true L rake reach the wall without entering another roof slab',async()=>{
 if(input.noCarry)return; // The intentional roof mutation removes the supporting edge.
 for(const [b,id,axis,line,along,wall,shelteredEnd] of [[shallowBay(),'bay',0,5,1,1,0],[trueL(),'wing',1,15,0,20,21]]){
  const out=await build(b),tris=pieceTriangles(out,b.id,id,null,'trim');
  assert.ok(tris.length,'painted trim is drawn');
  const edge=tris.filter(t=>t.every(p=>Math.abs(p[axis]-line)<.03));
  assert.ok(edge.some(t=>t.some(p=>Math.abs(p[along]-wall)<1e-4)),'trim reaches bearing wall');
  const sections=out.roofSurfaces.get(b.id).sections;
  const own=sections.find(s=>s.id===id);
  for(const f of [.1,.3,.5,.7,.9]){
   const run=wall+(shelteredEnd-wall)*f,p=[];p[axis]=line;p[along]=run;
   const z=Math.min(...R.planes(own).map(q=>q[0]*p[0]+q[1]*p[1]+q[2]))-.15;
   assert.ok(edge.some(t=>triCovers2D(t.map(p=>[p[along],p[2]]),run,z)),'paint covers the whole sheltered band');
  }
  for(const tri of tris)for(let u=0;u<=10;u++)for(let v=0;v<=10-u;v++){
   const p=[0,1,2].map(k=>tri[0][k]*(1-(u+v)/10)+tri[1][k]*u/10+tri[2][k]*v/10);
   for(const other of sections){
    if(other.id===id)continue;
    const z=R.sectionHeight(other,p[0],p[1]);
    assert.ok(z===null||p[2]>=z-1e-4||p[2]<=z-.25+1e-4,'trim clears '+other.id+' solid');
   }
  }
 }
});
function assertTrimClear(out,b,label){
 const sections=out.roofSurfaces.get(b.id).sections;
 let count=0;
 for(const {id,positions} of out.fasciaGeometry){
  count+=positions.length/9;
  for(let i=0;i<positions.length;i+=9){
   // Match Float32 storage in the actual mesh, sampling inside each triangle
   // so contact edges on a neighbour's top do not count as penetration.
   const tri=[0,3,6].map(j=>positions.slice(i+j,i+j+3).map(Math.fround));
   for(const weights of [[1/3,1/3,1/3],[.8,.1,.1],[.1,.8,.1],[.1,.1,.8]]){
    const p=[0,1,2].map(k=>tri.reduce((s,v,j)=>s+v[k]*weights[j],0));
    for(const other of sections){
     if(other.id===id)continue;
     const z=R.sectionHeight(other,p[0],p[1]),depth=z===null?null:z-p[2];
     assert.ok(depth===null||depth<1e-4||depth>.35-1e-4,
      `${label}: trim intersects a neighbour slab or leaves an under-soffit stub (depth ${depth})`);
    }
   }
  }
 }
 return count;
}
await test('true L and crossing gables have no hanging fascia stubs',async()=>{
 if(input.noCarry)return;
 const crossing=house([roof('main',[0,0,20,24],{plate:10,pitch:8}),
  roof('wing',[14,4,30,18],{plate:10,pitch:8})]);
 for(const [label,b] of [['trueL',trueL()],['crossing',crossing]]){
  const count=assertTrimClear(await build(b),b,label);
  console.log('FASCIA '+label+' '+count);
  assert.ok(count>0,'exposed fascia remains');
 }
});
await test('abutting gables suppress shared fascia without a positive-area join',async()=>{
 if(input.noCarry)return;
 const b=house([roof('left',[0,0,10,12],{ridge:'x',plate:10,pitch:6,overhang:0}),
  roof('right',[10,0,20,12],{ridge:'x',plate:10,pitch:6,overhang:0})]);
 assert.equal(assertTrimClear(await build(b),b,'abutting'),16,'same exposed fascia as e451ee74');
});
await test('sloped cover retains fascia after clearing the board band',async()=>{
 if(input.noCarry)return;
 const b=house([roof('lower',[0,10,10,20],{kind:'shed',low_side:'y0',plate:10,pitch:4,overhang:0}),
  roof('upper',[0,8,4,16],{kind:'shed',low_side:'x0',plate:10,pitch:2.04,overhang:0})]);
 // No occupied storey below this crossing: retain the sheltered lower eave.
 b.levels[0].outline=rect(100,100,120,120);
 b.levels[0].ceiling=7;
 // Exercise the exact crossing before solid/tuck triangulation can subdivide
 // it differently: the old midpoint skip drops this whole x=0..4 run.
 const runs=G.fasciaEdgeRuns(b.roof.sections[0],[0,10,10],[4,10,10],1,-1,[b.roof.sections[1]]);
 assert.ok(runs.some(([a,c])=>a[0]<3&&c[0]>3),'flush crossing preserves the clear end at x=3');
 assert.ok(runs.every(([a])=>a[0]>2.05),'flush part of the crossing is skipped');
 const out=await build(b);
 assertTrimClear(out,b,'sloped cover');
 const atX3=out.fasciaGeometry.some(({id,positions})=>{
  if(id!=='lower')return false;
  for(let i=0;i<positions.length;i+=9){
   const tri=[0,3,6].map(k=>positions.slice(i+k,i+k+3));
   if(!tri.every(p=>Math.abs(p[1]-9.99)<1e-4))continue;
   if(triCovers2D(tri.map(p=>[p[0],p[2]]),3,9.8))return true;
  }
  return false;
 });
 assert.ok(atX3,'lower y=10 eave has fascia at x=3 after the sloped cover clears it');
});
await test('shed against a taller wall is closed',async()=>{
 const b=house([roof('shed',[0,0,8,12],{kind:'shed',low_side:'x1',pitch:3,plate:8,overhang:0,
  support:{kind:'bracket',count:0}})]);
 b.levels[0].outline=rect(-8,0,0,12);
 b.walls=[{id:'back',from:[0,0],to:[0,12],level:'L1',height:13,thickness:.5,exterior:true}];
 const out=await build(b);assert.deepEqual(seamGaps(out,b),[]);
 const sides=new Map();out.root.traverse(o=>{if(o.isMesh)sides.set(o.material,o.material.side);});
 const walls=out.pieces.get('b:back').filter(o=>o.isMesh&&!o.layers.isEnabled(31));
 const visibility=walls.map(o=>o.visible);walls.forEach(o=>o.visible=false);
 assert.ok(seamGaps(out,b).some(g=>g.against==='back'),'missing wall must produce seam misses');
 walls.forEach((o,i)=>o.visible=visibility[i]);
 for(const [m,side] of sides)assert.equal(m.side,side,'probe restores material sides');
});
await test('translated rotated bay rays use scene transforms and the derived base',async()=>{
 const b=bay();b.position=[37,-14];b.rotation=31;b.base=7;
 const out=await build(b),gaps=seamGaps(out,b).filter(g=>g.roof==='bay'&&g.against==='front:gable:0');
 if(input.noCarry)assert.ok(gaps.length);else assert.deepEqual(gaps,[]);
});
await test('shared-record lower shed remains available to cap a wall',()=>{
 const parent=roof('parent',[0,0,12,12],{plate:17,pitch:6,overhang:.5});
 const lower=roof('lean',[10.5,0,16,12],{roof:'parent',kind:'shed',plate:13,pitch:3,low_side:'x1',overhang:.5});
 assert.equal(R.isDormerOf(lower,parent),false,'sharing a roof record does not make a shed a dormer');
 assert.equal(R.dormerParentsMap([parent,lower]),null,'ordinary lower shed has no dormer parent');
 const sections=R.tuckedSections([parent,lower],[{id:'L2',elevation:9,ceiling:8}]);
 assert.equal(R.roofClippedAt(sections[1],11.5,6),false,'lower roof covers the inside wall face');
 assert.equal(R.sectionHeight(sections[1],11.5,6),14.125,'wall query can reach the lower roof');
 assert.equal(R.isDormerOf({...lower,kind:'gable'},parent),true,'shared-record cross gable still clips as a dormer');
 assert.equal(R.isDormerOf({...lower,dormer_of:parent.rect},parent),true,'explicit legacy dormer marker still wins');
});
await test('dormer clipped by parent roof; parent stays closed and seams stay clean',async()=>{
 const parent=roof('parent',[0,0,20,24],{ridge:'x',pitch:7,plate:16});
 const b=house([parent,roof('dormer',[6,0,14,12],{roof:'parent',plate:16,pitch:10})]);
 const out=await build(b);
 assertDormerClipped(out,b,'dormer','parent','invented dormer');
 assert.deepEqual(seamGaps(out,b).filter(g=>g.roof==='dormer'),[]);
});
await test('dormer gutters and rain never run under parent roof',async()=>{
 const FT=.3048;
 // Flush dormer: side eaves lie completely beneath parent, so 0 eaves and 0 gutters.
 const flushParent=roof('parent',[0,0,20,24],{ridge:'x',pitch:7,plate:16,gutters:{y0:true,y1:true}});
 const flushDormer=roof('dormer',[6,0,14,12],{roof:'parent',plate:16,pitch:10,gutters:{x0:true,x1:true}});
 const bFlush=house([flushParent,flushDormer]),pFlush={buildings:[bFlush],site:{},materials:{}};
 const outFlush=await build(bFlush);
 for(const roofs of [null,outFlush.roofSurfaces]){
  assert.deepEqual(E.extractEaves(pFlush,roofs).filter(e=>e.section===1),[],'no hidden flush dormer eave');
  assert.deepEqual(E.eaveInstances(pFlush,roofs).instances.filter(i=>i.eave?.section===1),[],'no hidden flush dormer stream');
  assert.deepEqual(U.gutterRuns(pFlush,roofs).flatMap(r=>r.segments).filter(s=>s.edge===1||s.edge===3),[],'no hidden flush dormer gutter');
 }
 // Elevated dormer: side eaves at z=17.5 sit above parent (plate 16, pitch 12) for y<1.5 and below for y>1.5.
 const steepParent=roof('parent',[0,0,20,24],{ridge:'x',pitch:12,plate:16});
 const raisedDormer=roof('dormer',[6,0,14,12],{roof:'parent',plate:18,pitch:6,gutters:{x0:true,x1:true}});
 const bRaised=house([steepParent,raisedDormer]),pRaised={buildings:[bRaised],site:{},materials:{}};
 const outRaised=await build(bRaised);
 assertDormerClipped(outRaised,bRaised,'dormer','parent','elevated dormer');
 assert.deepEqual(seamGaps(outRaised,bRaised).filter(g=>g.roof==='dormer'),[]);
 const parentSec=outRaised.roofSurfaces.get('b').sections[0];
 const assertSegmentAboveParent=(a,c,kind)=>{
  for(const t of [0,.25,.5,.75,1]){
   const x=(a[0]+(c[0]-a[0])*t)/FT,y=-(a[2]+(c[2]-a[2])*t)/FT,z=(a[1]+(c[1]-a[1])*t)/FT;
   const pz=R.sectionHeight(parentSec,x,y);
   assert.ok(pz===null||z>=pz-1e-3,`${kind} runs below parent at (${x.toFixed(2)},${y.toFixed(2)},${z.toFixed(2)}) < ${pz}`);
  }
 };
 for(const roofs of [null,outRaised.roofSurfaces]){
  const eaves=E.extractEaves(pRaised,roofs).filter(e=>e.section===1);
  assert.ok(eaves.length>0,'exposed elevated dormer eaves exist');
  for(const e of eaves)assertSegmentAboveParent(e.a,e.b,'eave stream');
  const runs=U.gutterRuns(pRaised,roofs).flatMap(r=>r.segments).filter(s=>s.roof==='parent'&&(s.edge===1||s.edge===3));
  assert.ok(runs.length>0,'exposed elevated dormer gutters exist');
  for(const s of runs)assertSegmentAboveParent(s.a,s.b,'gutter segment');
 }
 const assertGutterAboveParent=(out,parentSec,label)=>{
  const {tris,meshes}=gutterTriangles(out);
  assert.ok(tris.length>0,`${label}: rendered gutter triangles exist`);
  let worst=0,worstAt=null;
  for(const tri of tris){
   for(const p of tri){
    const pz=R.sectionHeight(parentSec,p[0],p[1]);
    if(pz!==null&&pz-p[2]>worst){worst=pz-p[2];worstAt={p,pz};}
   }
  }
  assert.ok(worst<=1e-3,`${label}: gutter vertex drops ${worst.toFixed(4)} ft below parent at ${JSON.stringify(worstAt)}`);
  return {tris,meshes};
 };
 const coldGutter=assertGutterAboveParent(outRaised,parentSec,'elevated dormer rendered gutter');
 // Warm/cold parity: structure patch emits the exact same clipped gutter triangles.
 const patchScope={roofs:new Set(['parent','dormer']),porches:new Set(),owners:new Set(['parent','dormer']),walls:new Set(),rooms:new Set(),floors:new Set()};
 const outPatch=G.buildStructurePatch(pRaised,bRaised,patchScope,{materials:{}},'low',{viewing:true});
 await outPatch.ready;
 const warmGutter=assertGutterAboveParent(outPatch,parentSec,'elevated dormer warm-patch gutter');
 assert.deepEqual(warmGutter.tris,coldGutter.tris,'warm/cold gutter triangle parity');
 // Parent + dormer gutters share one material batch and clip only the dormer's profile.
 const bBoth=house([roof('parent',[0,0,20,24],{ridge:'x',pitch:12,plate:16,gutters:{y0:true,y1:true}}),
  roof('dormer',[6,0,14,12],{roof:'parent',plate:18,pitch:6,gutters:{x0:true,x1:true}})]);
 const outBoth=await build(bBoth);
 const bothGutter=gutterTriangles(outBoth);
 assert.equal(bothGutter.meshes.length,1,'parent and dormer gutters share one material batch');
 assert.ok(bothGutter.tris.length>coldGutter.tris.length,'parent gutters remain emitted alongside dormer gutters');
 const bothParentSec=outBoth.roofSurfaces.get('b').sections[0];
 for(const tri of bothGutter.tris){
  // Parent eaves sit at y=-1 and y=25; dormer side gutters sit along x=5 and x=15.
  if(!tri.every(p=>Math.abs(p[0]-5)<.6||Math.abs(p[0]-15)<.6))continue;
  for(const p of tri){
   const pz=R.sectionHeight(bothParentSec,p[0],p[1]);
   assert.ok(pz===null||pz-p[2]<=1e-3,`combined-batch dormer gutter drops below parent at ${JSON.stringify(p)} < ${pz}`);
  }
 }
 // Translated and rotated building still clips the dormer gutter profile in local coordinates.
 const bRot=house([steepParent,raisedDormer]);bRot.position=[37,-14];bRot.rotation=31;bRot.base=7;
 const outRot=await build(bRot);
 assertGutterAboveParent(outRot,outRot.roofSurfaces.get('b').sections[0],'rotated elevated dormer gutter');
 // Without gutters, exposed elevated dormer eaves emit rain stream instances only above parent.
 const bNoGutter=house([steepParent,roof('dormer',[6,0,14,12],{roof:'parent',plate:18,pitch:6})]);
 const pNoGutter={buildings:[bNoGutter],site:{},materials:{}},outNoGutter=await build(bNoGutter);
 for(const roofs of [null,outNoGutter.roofSurfaces]){
  const inst=E.eaveInstances(pNoGutter,roofs).instances.filter(i=>i.eave?.section===1);
  assert.ok(inst.length>0,'exposed unguttered elevated dormer stream instances exist');
  for(const i of inst)assertSegmentAboveParent(i.eave.a,i.eave.b,'stream instance');
 }
});
await test('legacy dormer_of without shared roof keeps parent closed across matching storey',async()=>{
 const parent={id:'parent',kind:'gable',rect:[0,0,20,24],ridge:'x',plate:16,pitch:7,overhang:1,level:'L2'};
 const dormer={id:'dormer',kind:'gable',rect:[6,0,14,12],ridge:'y',plate:16,pitch:10,overhang:1,level:'L2',dormer_of:[0,0,20,24]};
 const b=house([parent,dormer]);
 b.levels.push({id:'L2',elevation:8,ceiling:8,outline:rect(0,0,20,24)});
 const out=await build(b);
 const parentSec=out.roofSurfaces.get('b').sections.find(s=>s.id==='parent');
 const h=R.sectionHeight(parentSec,10,1),authoredH=R.sectionHeight(parent,10,1);
 assert.ok(h!==null&&Math.abs(h-authoredH)<1e-3,`legacy parent height at (10,1) should be ${authoredH.toFixed(4)}, got ${h}`);
 assertDormerClipped(out,b,'dormer','parent','legacy dormer_of');
 assert.deepEqual(seamGaps(out,b).filter(g=>g.roof==='dormer'),[]);
});
await test('ordinary buildings without dormers skip per-section dormer scan and clipping',async()=>{
 const bPlain=house([
  roof('r0',[0,0,10,10],{gutters:{x0:true,x1:true}}),
  roof('r1',[20,0,30,10],{gutters:{x0:true,x1:true}}),
  roof('r2',[0,20,10,30]),
  roof('r3',[20,20,30,30]),
 ]);
 globalThis.__roofProfile={};
 await build(bPlain);
 assert.equal(globalThis.__roofProfile.dormerParentsMap?.[1],1,'one dormer parent lookup per building');
 assert.equal(globalThis.__roofProfile.isDormerOf?.[1]||0,0,'no isDormerOf scan for buildings without dormers');
 assert.equal(globalThis.__roofProfile.clipTrianglesAboveSections?.[1]||0,0,'no triangle clipping without dormers');
 assert.equal(globalThis.__roofProfile.createSectionClipper?.[1]||0,0,'no gutter clipper without dormers');
 const bMixed=house([
  roof('parent',[0,0,20,24],{ridge:'x',pitch:12,plate:16}),
  roof('dormer',[6,0,14,12],{roof:'parent',plate:18,pitch:6,gutters:{x0:true,x1:true}}),
  roof('wingA',[30,0,40,10]),
  roof('wingB',[30,20,40,30]),
 ]);
 globalThis.__roofProfile={};
 await build(bMixed);
 assert.equal(globalThis.__roofProfile.dormerParentsMap?.[1],1,'still one dormer parent lookup per building with dormers');
 const clipCalls=globalThis.__roofProfile.clipTrianglesAboveSections?.[1]||0;
 assert.ok(clipCalls>0&&clipCalls<=4,'only the dormer section invokes triangle clipping');
 const trimCalls=globalThis.__roofProfile.clipTrianglesOutsideSlabs?.[1]||0;
 assert.equal(globalThis.__roofProfile.createSectionClipper?.[1],clipCalls+trimCalls+1,'one clipper per triangle batch and one shared gutter clipper per dormer parent list');
});
await test('SKIPPED patio shed over gable eave: expected covered-roof gap task 3',async()=>{
 const b=house([roof('main',[0,0,30,20],{pitch:11,plate:10,gutters:{x1:true}}),
  roof('patio',[28.5,0,37,20],{kind:'shed',low_side:'x1',pitch:3,plate:10})]);
 const out=await build(b),gaps=seamGaps(out,b);
 assert.ok(Array.isArray(gaps));
 // Task 3 enables assert.deepEqual(gaps,[]) alongside the covered-part check.
 console.log('SKIP patio seam assertion until covered-roof stop (task 3); measured misses: '+gaps.length);
});
const ownerBuilt=new Map();
async function buildOwner(b){if(!ownerBuilt.has(b.id))ownerBuilt.set(b.id,await build(b));return ownerBuilt.get(b.id);}
await test('owner fascia has no hanging stubs or slab penetration',async()=>{
 if(!input.owner||input.noCarry)return;
 let total=0;
 for(const [index,b] of input.owner.buildings.entries()){
  const out=await buildOwner(b),count=assertTrimClear(out,b,'owner '+index);
  total+=count;
  console.log('OWNER_FASCIA '+JSON.stringify({building:index,triangles:count}));
  // e451ee74: 114 / 24 (the latter includes eight supported-roof triangles).
  if(index===0){
   const sections=out.roofSurfaces.get(b.id).sections;
   assert.ok(out.fasciaGeometry.some(({id,positions})=>{
    for(let i=0;i<positions.length;i+=3){
     const p=positions.slice(i,i+3);
     if(sections.some(s=>s.id!==id&&R.sectionHeight(s,p[0],p[1])>p[2]+.35
       &&[0,1].some(axis=>[0,2].some(end=>Math.abs(p[axis]-s.rect[axis+end])<1e-4))))return true;
    }
    return false;
   }),'owner sheltered trim still reaches a bearing wall');
  }
 }
 assert.ok(total<=(114+24)*1.25,'wall-reaching sheltered trim stays within 25% of the original owner fascia budget');
});
await test('owner export front bay seam',async()=>{
 if(!input.owner){console.log('SKIP owner export absent; set TWIN_OWNER_EXPORT');return;}
 let checked=0;
 for(const b of input.owner.buildings){
  if(!b.roof.sections.some(s=>s.id==='roof:1'))continue;
  checked++;
  const out=await buildOwner(b),gaps=seamGaps(out,b).filter(g=>g.roof==='roof:1'&&g.against.includes('57976c'));
  console.log('OWNER_BAY_MISSES '+gaps.length);
  const upper=b.roof.sections.find(s=>s.id.includes('57976c'));
  const elevated=elevatedSeamGaps(out,b,'roof:1',upper.id);
  console.log('OWNER_BAY_ELEVATED_MISSES '+elevated.length);
  if(input.noCarry)assert.ok(elevated.length,'negative control opens the owner roof from above');
  else assert.deepEqual(elevated,[]);
  if(input.noCarry)assert.ok(gaps.length,'owner negative control must detect the absent carry');
  else assert.deepEqual(gaps,[]);
 }
 assert.equal(checked,1,'exactly one structural front bay was tested');
});
await test('owner export dormer clipped by parent upper gable',async()=>{
 if(!input.owner){console.log('SKIP owner export absent; set TWIN_OWNER_EXPORT');return;}
 let checked=0;
 for(const b of input.owner.buildings){
  const parent=b.roof.sections.find(s=>s.id?.includes('923d34')&&!s.dormer_of);
  if(!parent)continue;
  const dormer=b.roof.sections.find(s=>s.roof===parent.id&&s.id!==parent.id);
  assert.ok(dormer,'main house dormer on 923d34 exists');
  checked++;
  const out=await buildOwner(b);
  const stats=assertDormerClipped(out,b,dormer.id,parent.id,'owner dormer');
  console.log('OWNER_DORMER_STATS '+JSON.stringify(stats));
 }
 assert.equal(checked,1,'exactly one owner dormer on 923d34 was tested');
});
finish();
"""


if __name__ == '__main__':
    owner = None
    owner_path = os.environ.get('TWIN_OWNER_EXPORT')
    if owner_path and Path(owner_path).is_file():
        sys.path.insert(0, str(ROOT))
        from test_twin_flat_ceilings_js import owner_plan
        owner = owner_plan(owner_path)
    payload = {'root': ROOT.as_posix(), 'owner': owner,
               'household': json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8'))}
    base_roof_src = (ROOT / 'static/twin/twin_roof.js').read_text(encoding='utf-8')
    needle = 'if (floor !== null) for (let j = 0; j < sections.length; j++)'
    assert base_roof_src.count(needle) == 1
    bearing_needle = 'for (const line of insideEdges(bearing)) interiorBelow = clip(interiorBelow, line);'
    assert base_roof_src.count(bearing_needle) == 1
    for no_carry in (False, True):
        # Mutation only in Node's in-memory module loader: saved production
        # code stays untouched. Remove the roof contact and its carry together:
        # the surviving roof alone now closes the owner's old horizontal rays.
        roof_src = base_roof_src.replace(needle, 'if (false) for (let j = 0; j < sections.length; j++)') if no_carry else base_roof_src
        if no_carry:
            roof_src = roof_src.replace(bearing_needle, '')
        roof_src = roof_src.replace('export function roofEnvelope(sections, options) {',
            'export function roofEnvelope(sections, options) { globalThis.__roofEnvelopeCalls=(globalThis.__roofEnvelopeCalls||0)+1; if(options?.retainLower) globalThis.__roofLayerPasses=(globalThis.__roofLayerPasses||0)+1;')
        profiled, _ = instrument({'static/twin/twin_roof.js': roof_src})
        generator_src = (ROOT / 'static/twin/twin_generator.js').read_text(encoding='utf-8')
        trim_needle = "if (drawnTrim.length) mesh(roofGroup, roofGeometry(drawnTrim), kindMat('fascia', section)"
        assert generator_src.count(trim_needle) == 1
        profiled['static/twin/twin_generator.js'] = generator_src.replace(trim_needle,
            'globalThis.__fasciaGeometry.push({id:section.id,positions:drawnTrim}); ' + trim_needle)
        payload.update(noCarry=no_carry, roofSources=profiled)
        print('NEGATIVE CONTROL (bearing restriction and carry removed in memory)' if no_carry else 'NORMAL BUILD')
        code, output = run_node(DRIVER, payload, timeout=180)
        print(output)
        if code:
            raise SystemExit(code)
