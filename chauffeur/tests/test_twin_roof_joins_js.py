"""Roof solid joins: invented plans, real generator and rain/gutter consumers."""
from pathlib import Path

from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const R=await import(file('static/twin/twin_roof.js'));
const G=await import(file('static/twin/twin_generator.js'));
const E=await import(file('static/twin/sky/eave_streams.js'));
const U=await import(file('static/twin/gutters.js'));
const rect=(x,y,X,Y)=>[[x,y],[X,y],[X,Y],[x,Y]];
const gable=(id,r,extra={})=>({id,roof:id,kind:'gable',rect:r,ridge:'y',plate:10,pitch:6,overhang:0,level:'L1',...extra});
const shed=(id,r,extra={})=>({...gable(id,r),kind:'shed',low_side:'x1',pitch:3,...extra});
const building=(sections,outline=rect(0,0,20,20))=>({id:'b',base:0,position:[0,0],rotation:0,
 levels:[{id:'L1',elevation:0,ceiling:8,outline}],walls:[],rooms:[],openings:[],roofs:[],
 roof:{sections,flags:[],extensions:[]},porches:[],stairs:[],fixtures:[],items:[],anchors:[],lights:[]});
const plan=b=>({buildings:[b],site:{},materials:{}});
const tri=(mesh,t)=>[0,3,6].map(i=>Array.from(mesh.positions.slice(t*9+i,t*9+i+3)));
function contains(p,a){const signs=a.map((v,i)=>{const w=a[(i+1)%3];return (w[0]-v[0])*(p[1]-v[1])-(w[1]-v[1])*(p[0]-v[0]);});return signs.every(v=>v>=-1e-5)||signs.every(v=>v<=1e-5);}
function hit(m,section,x,y){return Array.from(m.section).some((s,t)=>s===section&&contains([x,y],tri(m,t)));}
function valid(m,ss,interior){
 for(let t=0;t<m.section.length;t++){
  const a=ss[m.section[t]],points=tri(m,t);
  // Interior barycentric samples catch a triangle crossing either forbidden region.
  for(const weights of [[1/3,1/3,1/3],[.8,.1,.1],[.1,.8,.1],[.1,.1,.8]]){
   const p=[0,1,2].map(k=>points.reduce((v,q,i)=>v+q[k]*weights[i],0));
   for(const b of ss){if((a.roof||a.id)===(b.roof||b.id)||(!a.support&&b.support))continue;
    const z=R.sectionHeight(b,p[0],p[1]);if(z===null)continue;
    const inside=interior(b).some(poly=>poly.length===3?contains(p,poly):p[0]>poly[0][0]+1e-5&&p[0]<poly[2][0]-1e-5&&p[1]>poly[0][1]+1e-5&&p[1]<poly[2][1]-1e-5);
    assert.ok(p[2]>=z-1e-5||(!inside&&(a.support&&!b.support||p[2]<=z-(b.thickness_ft??.25)+1e-5)),JSON.stringify({a:a.id,b:b.id,p,z}));
   }
  }
 }
}
async function build(b){const out=G.buildTwin(plan(b),{materials:{}},'low',{viewing:true});await out.ready;return out;}
const dispose=out=>out.root.traverse(o=>{o.geometry?.dispose();});
function buffers(out,id){
 const rows=[];
 for(const o of out.pieces.get('b:'+id)||[]){
  if(!o.isMesh||o.layers.isEnabled(31))continue;
  const g=o.geometry,ranges=o.userData.snapRanges?.filter(r=>r.pieceId===id)||[{start:0,count:g.attributes.position.count}];
  for(const {start,count} of ranges)rows.push([o.material.name,Object.entries(g.attributes).map(([name,a])=>{
   const values=a.array.subarray(start*a.itemSize,(start+count)*a.itemSize);
   return [name,a.itemSize,a.normalized,Buffer.from(values.buffer,values.byteOffset,values.byteLength).toString('hex')];
  })]);
 }return rows;
}
function triangles(out,id,include=()=>true){const result=[];
 for(const o of out.pieces.get('b:'+id)||[]){if(!o.isMesh||o.layers.isEnabled(31))continue;
 const g=o.geometry,p=g.attributes.position,ii=g.index?.array||Array.from({length:p.count},(_,i)=>i);
 const ranges=o.userData.snapRanges?.filter(r=>r.pieceId===id)||[{start:0,count:ii.length}];
 for(const range of ranges)if(include(o,range))for(let t=range.start;t<range.start+range.count;t+=3)
  result.push(Array.from(ii.slice(t,t+3),i=>[p.getX(i),-p.getZ(i),p.getY(i)]));
 }return result;
}
await test('crossing gables trim the entire assembly and omit valley bands',async()=>{
 const ss=[gable('a',[0,0,20,12]),gable('b',[5,-4,15,20],{ridge:'x'})],inside=()=>[rect(-1,-5,21,21)];
 const m=R.roofSolids(ss,{retainLower:true,interior:inside});valid(m,ss,inside);
 const out=await build(building(ss,inside()[0]));
 const surface=out.roofSurfaces.get('b');valid(surface,ss,inside);
 let bottoms=0,valleys=0;
 for(let j=0;j<ss.length;j++)for(const a of triangles(out,ss[j].id)){
  const mid=[0,1,2].map(k=>a.reduce((v,p)=>v+p[k]/3,0));
  const top=R.sectionHeight(ss[j],...mid);
  if(top!==null&&Math.abs(mid[2]-(top-.25))<1e-4){bottoms++;assert.ok(hit(m,j,mid[0],mid[1]),'soffit stays under kept top');}
  const other=ss[1-j];
  const topEdge=a.filter(p=>Math.abs(p[2]-(R.sectionHeight(ss[j],p[0],p[1])??Infinity))<1e-4);
  const bottom=a.filter(p=>Math.abs(p[2]+.25-(R.sectionHeight(ss[j],p[0],p[1])??Infinity))<1e-4);
  if(topEdge.length===2&&bottom.length===1){
   const [p,q]=topEdge,dx=q[0]-p[0],dy=q[1]-p[1],len=Math.hypot(dx,dy),x=(p[0]+q[0])/2,y=(p[1]+q[1])/2;
   if(len>.01)assert.ok(!(hit(m,j,x-dy/len*.002,y+dx/len*.002)&&hit(m,j,x+dy/len*.002,y-dx/len*.002)),'no internal triangulation band');
  }
  const onJoin=a.filter(p=>{const z=R.sectionHeight(other,p[0],p[1]);return z!==null&&Math.abs(p[2]-R.sectionHeight(ss[j],p[0],p[1]))<1e-4&&Math.abs(p[2]-z)<1e-4;});
  if(onJoin.length===2&&Math.abs(a[0][2]-a[1][2])+Math.abs(a[1][2]-a[2][2])>.01){
   const edge=onJoin[0].map((v,k)=>(v+onJoin[1][k])/2);
   if(Math.hypot(onJoin[0][0]-onJoin[1][0],onJoin[0][1]-onJoin[1][1])>.01){valleys++;assert.ok(a.every(p=>Math.abs(p[2]-R.sectionHeight(ss[j],p[0],p[1]))<1e-4),'no vertical band at valley');}
  }
 }assert.ok(bottoms>0,'real soffit geometry was checked');assert.ok(valleys>0,'real valley geometry was checked');
 dispose(out);
});
await test('pool house shed and gable keep their winning planes',()=>{
 const ss=[gable('house',[0,0,31,20],{pitch:11}),shed('patio',[29.5,0,38,20])];
 const interior=()=>[rect(0,0,31,20)],m=R.roofSolids(ss,{retainLower:true,interior});valid(m,ss,interior);
 assert.ok(hit(m,1,30,10));assert.ok(!hit(m,0,30,10));
 assert.ok(hit(m,0,29,10));assert.ok(!hit(m,1,29,10));
 // With more overdraw the actual intersection (x=28.375) is in both footprints.
 const crossed=[ss[0],{...ss[1],rect:[27.5,0,38,20]}];
 const joined=R.roofSolids(crossed,{retainLower:true,interior});valid(joined,crossed,interior);
 assert.ok(hit(joined,0,28,10));assert.ok(!hit(joined,1,28,10));
 assert.ok(hit(joined,1,29,10));assert.ok(!hit(joined,0,29,10));
});
await test('porch under an upper eave stays outside walls and keeps its cut band',async()=>{
 const ss=[gable('upper',[0,0,10,10],{plate:15,overhang:2}),shed('porch',[8,2,16,8],{plate:8})];
 const interior=()=>[rect(0,0,10,10)],m=R.roofSolids(ss,{retainLower:true,interior});
 assert.ok(hit(m,1,11,5));assert.ok(!hit(m,1,9,5));
 const b=building(ss,rect(0,0,10,10));b.levels[0].ceiling=15;const out=await build(b);
 assert.ok(triangles(out,'porch').some(t=>t.every(p=>Math.abs(p[0]-10)<1e-4)&&Math.max(...t.map(p=>p[2]))-Math.min(...t.map(p=>p[2]))>.2),'wall-end thickness band retained');dispose(out);
});
await test('supported awning trims against house without changing house buffers',async()=>{
 const house=gable('house',[0,0,20,20],{pitch:12}),awning=shed('awning',[18,2,26,18],{support:{kind:'post'},plate:9,thickness_ft:.4});
 const before=await build(building([house])),after=await build(building([house,awning]));
 assert.deepEqual(triangles(after,'house'),triangles(before,'house'));
 const m=after.roofSurfaces.get('b');valid(m,[house,awning],()=>[rect(0,0,20,20)]);
 assert.ok(!hit(m,1,18.1,10));assert.ok(hit(m,1,19.5,10));dispose(before);dispose(after);
});
await test('supported flat ceilings and closed ends follow the trimmed slab footprint',async()=>{
 const ss=[gable('house',[0,0,20,20],{pitch:12}),shed('box',[18,2,26,18],{
  kind:'flat',plate:9,pitch:0,support:{kind:'post',count:0},
  thickness_ft:.4,underside:{kind:'flat',drop_ft:.5},ends:{'0':'closed','1':'closed','2':'closed','3':'closed'}})];
 const out=await build(building(ss));
 const bottom=triangles(out,'box').filter(t=>t.every(p=>Math.abs(p[2]-8.1)<1e-4));
 assert.ok(bottom.length,'real flat ceiling was checked');
 assert.ok(bottom.every(t=>t.every(p=>p[0]>=20-1e-4)),'flat underside cannot survive below the house interior');
 const walls=triangles(out,'box').filter(t=>Math.max(...t.map(p=>p[2]))-Math.min(...t.map(p=>p[2]))>.1);
 assert.ok(walls.length);assert.ok(walls.every(t=>t.every(p=>p[0]>=20-1e-4)),'closed ends cannot survive in the removed part');
 dispose(out);
});
await test('gutter and cold eave extraction stop at the roof cut',async()=>{
 const ss=[shed('low',[0,0,12,8],{low_side:'y0',gutters:{y0:true}}),gable('high',[6,-2,14,12],{plate:12})];
 const b=building(ss,rect(6,-2,14,12)),p=plan(b),out=await build(b);
 for(const roofs of [null,out.roofSurfaces]){
  const eaves=E.extractEaves(p,roofs).filter(e=>e.section===0&&e.side==='y0');
  assert.ok(eaves.length);assert.ok(eaves.every(e=>Math.max(e.a[0],e.b[0])<=6*.3048+1e-5));
  const runs=U.gutterRuns(p,roofs).flatMap(r=>r.segments).filter(s=>s.roof==='low');
  assert.ok(runs.length);assert.ok(runs.every(s=>Math.max(s.a[0],s.b[0])<=6*.3048+1e-5));
 }dispose(out);
});
await test('supported slabs use the other roof thickness and allow exact soffit contact',()=>{
 const high=shed('high',[0,0,10,10],{kind:'flat',plate:12,support:{kind:'post'},thickness_ft:1});
 const low=shed('low',[2,2,8,8],{kind:'flat',plate:11.5,support:{kind:'post'},thickness_ft:.1});
 assert.ok(!R.roofMeshGroups([low,high]).section.includes(0),'inside thick supported slab is removed');
 assert.ok(R.roofMeshGroups([{...low,plate:11},high]).section.includes(0),'at the soffit is kept');
 assert.ok(R.roofMeshGroups([{...low,plate:10},high]).section.includes(0),'below soffit outside walls is kept');
 const siblings=[{...low,roof:'high'},high];
 assert.deepEqual(R.roofMeshGroups(siblings),R.roofMesh(siblings),'authored partitions retain their existing shared envelope');
});
await test('rotated faces use building coordinates for solid cuts and interiors',()=>{
 const frame={origin:[0,0],angle:.63},rotate=([x,y])=>[x*Math.cos(.63)-y*Math.sin(.63),x*Math.sin(.63)+y*Math.cos(.63)];
 const ss=[gable('a',[0,0,20,12],{roof_frame:frame}),gable('b',[5,-4,15,20],{ridge:'x',roof_frame:frame})];
 const poly=rect(-1,-5,21,21).map(rotate),polygons=new Map([['L1',[poly]]]);
 const interior=R.roofInteriors([{id:'L1',elevation:0,ceiling:8}],polygons);
 const m=R.roofSolids(ss,{retainLower:true,interior});
 // Convex winding test independent of the production clipping implementation.
 for(let t=0;t<m.section.length;t++){
  const p=[0,1,2].map(k=>tri(m,t).reduce((n,q)=>n+q[k]/3,0)),other=ss[1-m.section[t]],z=R.sectionHeight(other,p[0],p[1]);
  assert.ok(z===null||p[2]>=z-1e-5,'no lower slab under the rotated occupied footprint');
 }
});
await test('no-overlap solids equal the current unjoined roof mesh',()=>{
 const ss=[gable('a',[0,0,10,10]),shed('b',[20,0,30,8])];
 assert.deepEqual(R.roofSolids(ss),R.roofMesh(ss));
 assert.deepEqual(R.roofSolids(ss,{retainLower:true}),R.roofMesh(ss,{retainLower:true}));
 const supported=[ss[0],{...ss[1],support:{kind:'post'}}];
 const joined=R.roofMeshGroups(supported);
 try{globalThis.__roofJoinDisabledForTests=true;assert.deepEqual(joined,R.roofMeshGroups(supported));}
 finally{delete globalThis.__roofJoinDisabledForTests;}
});
await test('migration awning keeps its full slab and wall connection under a one-foot eave',async()=>{
 const house=gable('main',[0,0,20,12],{ridge:'x',plate:8,pitch:4,overhang:1});
 const awning=shed('shade',[3,-3,15,0],{low_side:'y0',plate:7,pitch:3,support:{kind:'bracket',count:2}});
 const before=await build(building([house],rect(0,0,20,12))),after=await build(building([house,awning],rect(0,0,20,12)));
 assert.deepEqual(buffers(after,'main'),buffers(before,'main'),'every house vertex attribute remains byte-identical');
 assert.deepEqual(triangles(after,'main'),triangles(before,'main'),'house buffers are untouched');
 const m=after.roofSurfaces.get('b'),area=(m,index)=>Array.from(m.section).reduce((sum,s,t)=>{
  if(s!==index)return sum;const [a,b,c]=tri(m,t);return sum+Math.abs((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))/2;
 },0);
 assert.ok(Math.abs(area(m,1)-36)<1e-6,'all 36 square feet survive');
 const expected=R.roofMesh([awning]);
 assert.deepEqual(Array.from(m.positions).filter((_,i)=>m.section[Math.floor(i/9)]===1),Array.from(expected.positions));
 for(const y of [-1,-.5,0]){
  const z=R.sectionHeight(awning,9,y),soffit=R.sectionHeight(house,9,y)-.25;
  assert.ok(z-soffit<=1/12+1e-6,'slab graze is at most one inch');
 }
 dispose(before);dispose(after);
});
await test('cold sky cover and solar agree with drawing inside a walled roof',async()=>{
 const {createSkyCover}=await import(file('static/twin/sky/sky_cover.js'));
 const {solarPlanes}=await import(file('static/twin/twin_solar.js'));
 const ss=[gable('house',[0,0,20,20]),shed('awning',[2,2,8,8],{plate:7,support:{kind:'post'}})];
 const b=building(ss),p=plan(b),out=await build(b),m=out.roofSurfaces.get('b');
 assert.ok(!m.section.includes(1),'drawing removes the interior awning');
 assert.deepEqual(E.buildingRoofMesh(b).positions,m.positions);
 assert.deepEqual(solarPlanes(b),solarPlanes(b,m),'solar uses the drawn interiors');
 assert.ok(!solarPlanes(b).some(p=>p.roof==='awning'));
 const cold=createSkyCover(p),drawn=createSkyCover(p,out.roofSurfaces),FT=.3048;
 for(const x of [3,5,7])for(const y of [3,5,7])for(const z of [6,7.5,10,16]){
  const point=[x*FT,z*FT,-y*FT];
  assert.equal(cold.roofHeight(...point),drawn.roofHeight(...point));
  assert.equal(cold.open(...point),drawn.open(...point));
 }dispose(out);
});
const pool=()=>[gable('house',[0,0,31,22],{pitch:11}),shed('patio',[29.5,0,38,22])];
async function unextended(b){try{globalThis.__roofJoinDisabledForTests=true;return await build(b);}
 finally{delete globalThis.__roofJoinDisabledForTests;}}
function checkPoolJoin(out,ss,rotate=p=>p){
 const mesh=out.roofSurfaces.get('b'),x=28.375;
 for(const y of [1,5,11,17,21]){
  const p=rotate([x,y]);
  assert.ok(hit(mesh,0,...rotate([x-.002,y])),'gable reaches the join');
  assert.ok(hit(mesh,1,...rotate([x+.002,y])),'shed reaches the join without a plan gap');
  const vertices=Array.from(mesh.section).flatMap((s,t)=>s===1?tri(mesh,t):[]);
  const edge=vertices.filter(q=>Math.abs((q[0]-p[0])*(rotate([x,22])[1]-rotate([x,0])[1])-(q[1]-p[1])*(rotate([x,22])[0]-rotate([x,0])[0]))<1e-3);
  assert.ok(edge.length>=2,'shed has a real intersection edge');
  for(const q of edge)assert.ok(Math.abs(q[2]-Math.min(...R.planes(ss[0]).map(v=>v[0]*q[0]+v[1]*q[1]+v[2])))<1e-3,'edge lies on gable top');
 }
 for(const t of triangles(out,'patio')){
  const local=t.map(p=>ss[1].roof_frame?RPoint(p,ss[1]):p);
  if(local.every(p=>Math.abs(p[0]-x)<1e-3))assert.ok(Math.max(...local.map(p=>p[2]))-Math.min(...local.map(p=>p[2]))<1e-3,'no vertical step or band on join');
 }
}
const {roofPoint:RPointImpl}=await import(file('static/twin/roof_supports.js'));
const RPoint=(p,s)=>RPointImpl(s,p,true);
await test('high edge joins the pool gable without mutating the plan',async()=>{
 const ss=pool(),b=building(ss,rect(0,0,31,22)),before=structuredClone(b),out=await build(b);
 checkPoolJoin(out,ss);assert.deepEqual(b,before);assert.deepEqual(E.buildingRoofMesh(b).positions,out.roofSurfaces.get('b').positions);dispose(out);
});
await test('cold roof snapshots carry the joined sections used by their mesh',async()=>{
 const {solarPlanes}=await import(file('static/twin/twin_solar.js'));
 const b=building(pool(),rect(0,0,31,22)),out=await build(b),cold=E.buildingRoofMesh(b),hot=out.roofSurfaces.get('b');
 assert.deepEqual(cold.sections,hot.sections);assert.deepEqual(cold.sections,R.joinedSections(b.roof.sections));
 assert.notDeepEqual(cold.sections[1].rect,b.roof.sections[1].rect);
 assert.deepEqual(solarPlanes(b),solarPlanes(b,hot));
 assert.deepEqual(E.extractEaves(plan(b)),E.extractEaves(plan(b),out.roofSurfaces));dispose(out);
});
await test('extension keeps its plane, closes the full slab and recomputes after edits',()=>{
 const ss=pool(),joined=R.joinedSections(ss);
 assert.equal(joined[0],ss[0]);assert.ok(Math.abs(joined[1].rect[0]-28.375)<1e-9);
 assert.deepEqual(R.planes(joined[1]),R.planes(ss[1]),'low-edge anchoring preserves slope and height');
 assert.equal(R.joinedSections([ss[1]])[0],ss[1],'deleting target removes extension');
 assert.equal(R.joinedSections([ss[0],{...ss[1],roof:'house'}])[1].rect,ss[1].rect,'same roof is excluded');
 ss[0].rect=[-50,0,-19,22];assert.equal(R.joinedSections(ss)[1],ss[1],'moving target removes extension');
 const thin=[gable('house',[0,0,31,22],{pitch:11}),shed('patio',[28.5,0,38,22])];
 assert.ok(R.joinedSections(thin)[1].rect[0]<28.5,'a slab already straddling the top still closes');
 // Each uphill direction must grow only the high coordinate, through soffit contact.
 for(const [side,r,other,edge,sign] of [
  ['x1',[11,2,19,18],[0,0,10,20],0,-1],['x0',[-19,2,-11,18],[-10,0,0,20],2,1],
  ['y1',[2,11,18,19],[0,0,20,10],1,-1],['y0',[2,-19,18,-11],[0,-10,20,0],3,1]]){
  const a=shed('a',r,{low_side:side,pitch:12,plate:2}),b=gable('b',other,{plate:10,pitch:24,ridge:side[0]==='x'?'y':'x'});
  const j=R.joinedSections([a,b])[0];assert.ok(Math.abs(j.rect[edge]-(r[edge]+sign*2))<1e-9,side);
  assert.deepEqual(R.planes(j),R.planes(a));assert.equal(j.rect.filter((v,i)=>v!==r[i]).length,1);
 }
});
for(const [label,ss] of [
  ['walled',[gable('house',[0,0,10,20],{kind:'flat',plate:12,pitch:0}),shed('shade',[11,2,19,18],{pitch:12,plate:2})]],
  ['supported',[gable('house',[0,0,20,20],{pitch:4,plate:12,overhang:1}),shed('shade',[22,2,30,18],{pitch:12,plate:3,support:{kind:'post',count:2}})]]
 ])await test(`from-below ${label} shed keeps authored sections and geometry`,async()=>{
  const joined=R.joinedSections(ss);ss.forEach((s,i)=>assert.equal(joined[i],s,'from-below section identity'));
  const outline=rect(...ss[0].rect),b=building(ss,outline);
  b.walls=outline.map((from,i)=>({id:'w'+i,from,to:outline[(i+1)%4],level:'L1',height:12,thickness:.5,exterior:true}));
  const off=await unextended(b),on=await build(b);
  assert.deepEqual(buffers(on,'shade'),buffers(off,'shade'),'from-below build unchanged');dispose(on);dispose(off);
});
await test('high edge four feet away and a join beyond six feet stay byte identical',async()=>{
 for(const ss of [[gable('house',[0,0,31,22],{pitch:11}),shed('patio',[35,0,43,22])],
  [gable('house',[0,0,31,22],{pitch:11,plate:20}),shed('patio',[29.5,0,38,22])]]){
  assert.equal(R.joinedSections(ss)[1],ss[1]);
  const b=building(ss),off=await unextended(b),on=await build(b);
  assert.deepEqual(buffers(on,'patio'),buffers(off,'patio'));dispose(on);dispose(off);
 }
});
await test('supported shed grows a closed slab and rake trim, keeping authored ceiling ends and supports',async()=>{
 for(const kind of ['post','bracket']){
  const ss=[gable('house',[0,0,20,20],{pitch:24,plate:11}),shed('shade',[21,2,29,18],{
   plate:3,pitch:12,support:{kind,count:2},underside:{kind:'flat',drop_ft:.5},ends:{0:'closed',1:'closed',2:'closed',3:'closed'}})];
  const b=building(ss),before=structuredClone(b);
  const joined=R.joinedSections(ss);assert.ok(joined[1].rect[0]<20,'slab reaches house');
  const q=[joined[1].rect[0],10];assert.ok(Math.abs(R.sectionHeight(joined[1],...q)-R.sectionHeight(ss[0],...q))<1e-6,'top reaches gable top');
  const off=await unextended(b),on=await build(b),m=on.roofSurfaces.get('b');
  assert.ok(Array.from(m.section).some((s,t)=>s===1&&tri(m,t).some(p=>p[0]<21)));
  assert.ok(hit(m,1,20.5,10),'built slab covers the grown strip outside the house');
  const slabBottom=triangles(on,'shade').filter(t=>t.every(p=>Math.abs(p[2]-(R.sectionHeight(joined[1],p[0],p[1])-.25))<1e-4));
  assert.ok(slabBottom.some(t=>contains([20.5,10],t)),'slab bottom covers the grown strip outside the house');
  const shell=triangles(on,'shade',o=>o.material.name==='roof');
  for(const y of [2,18])assert.ok(shell.some(t=>t.every(p=>Math.abs(p[1]-y)<1e-4)
   &&contains([20.5,R.sectionHeight(joined[1],20.5,y)-.125],t.map(p=>[p[0],p[2]]))), 'thickness band covers grown side');
  const fascia=triangles(on,'shade',(o,r)=>o.material.name==='trim'&&!/^(underside|end:|support:)/.test(r.part||r.bakePart||''));
  assert.ok(!fascia.some(t=>t.every(p=>Math.abs(p[0]-20.99)<1e-4)),'no fascia on authored high edge');
  for(const y of [1.99,18.01])assert.ok(fascia.some(t=>t.every(p=>Math.abs(p[1]-y)<1e-4)&&t.some(p=>p[0]<20.5)), 'rake trim covers grown side');
  const parts=out=>{const rows=[];out.root.traverse(o=>{if(!o.isMesh||o.layers.isEnabled(31))return;
   const ranges=o.userData.snapRanges||[];for(const r of ranges)if(r.pieceId==='shade'&&/^(underside|end:|support:)/.test(r.part||r.bakePart||'')){
    // weatherOpen is a derived exposure sample: the new slab correctly shelters
    // the existing parts. Their intrinsic geometry buffers must be unchanged.
    // A new slab face can make batching expand an indexed assembly mesh.
    // Compare the same triangle vertex order in both builds, byte for byte.
    const vertices=Array.from({length:r.count},(_,i)=>o.geometry.index?.array[r.start+i]??r.start+i);
    rows.push([(r.part||r.bakePart)+':'+o.material.name,Object.entries(o.geometry.attributes).filter(([k])=>k!=='weatherOpen').sort(([a],[b])=>a.localeCompare(b)).map(([k,a])=>{
     const values=new a.array.constructor(vertices.flatMap(i=>Array.from(a.array.slice(i*a.itemSize,(i+1)*a.itemSize))));
     return [k,Buffer.from(values.buffer).toString('hex')];
    })]);
   }});return rows.sort((a,b)=>a[0].localeCompare(b[0]));};
  const actual=parts(on),expected=parts(off);assert.ok(actual.length,'checked real assembly buffers');
  for(const prefix of ['underside:','end:','support:'])assert.ok(actual.some(r=>r[0].startsWith(prefix)),`checked ${kind} ${prefix} buffers`);
  assert.equal(actual.length,expected.length,'assembly part count');
  actual.forEach((row,i)=>{assert.equal(row[0],expected[i][0]);row[1].forEach(([name,a],j)=>assert.deepEqual(a,expected[i][1][j][1],`assembly ${i} ${row[0]} ${name}`));});
  assert.deepEqual(b,before);dispose(on);dispose(off);
 }
});
await test('rotated high edge gives the same pool join',async()=>{
 const angle=.63,c=Math.cos(angle),s=Math.sin(angle),rotate=([x,y])=>[c*x-s*y,s*x+c*y];
 const ss=pool().map(v=>({...v,roof_frame:{origin:[0,0],angle}})),b=building(ss,rect(0,0,31,22).map(rotate)),out=await build(b);
 checkPoolJoin(out,ss,rotate);dispose(out);
});
await test('wall hung migration awning does not extend',async()=>{
 const ss=[gable('main',[0,0,20,12],{ridge:'x',plate:8,pitch:4,overhang:1}),
  shed('shade',[3,-3,15,0],{low_side:'y0',plate:7,pitch:3,support:{kind:'bracket',count:2}})];
 assert.equal(R.joinedSections(ss)[1],ss[1]);const b=building(ss,rect(0,0,20,12)),off=await unextended(b),on=await build(b);
 assert.deepEqual(buffers(on,'shade'),buffers(off,'shade'));dispose(on);dispose(off);
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=180)
    print(output)
    raise SystemExit(code)
