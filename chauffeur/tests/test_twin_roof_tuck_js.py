"""Same-storey roof tucks: invented geometry, full walls and cold water paths."""
from pathlib import Path

from twin_editor_dom import run_node
from test_twin_wall_tops_js import SETUP

ROOT = Path(__file__).resolve().parents[1]
# Reuse the mesh probes, without loading the separate wall-cost baseline.
DRIVER = SETUP.split('// Both complete pre-change modules')[0] + r"""
const E=await import(file('static/twin/sky/eave_streams.js'));
const U=await import(file('static/twin/gutters.js'));
const S=await import(file('static/twin/sky/sky_cover.js'));
const plan=b=>({buildings:[b],site:{},materials:{}});
function pool(overhang=0){
 const b=fixture();b.levels[0].outline=rect(0,0,38,22);
 b.roof.sections=[roof('house',[0,0,31,22],{plate:10,pitch:11,overhang,gutters:{x1:true}}),
  roof('patio',[29.5,0,38,22],{kind:'shed',low_side:'x1',plate:10,pitch:3,overhang})];
 b.walls=[wall('front',[0,0],[38,0]),wall('rear',[38,22],[0,22])];return b;
}
function area(mesh,index){let sum=0;
 for(let t=0;t<mesh.section.length;t++)if(mesh.section[t]===index){
  const [a,b,c]=[0,3,6].map(i=>Array.from(mesh.positions.slice(t*9+i,t*9+i+2)));
  sum+=Math.abs((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))/2;
 }return sum;
}
await test('tucked gable triangles stop at the authored shed footprint',async()=>{
 const b=pool(),out=await build(b),m=out.roofSurfaces.get('b');
 for(let t=0;t<m.section.length;t++)if(m.section[t]===0)
  for(const i of [0,3,6])assert.ok(m.positions[t*9+i]<=29.5+1e-5,'gable cannot remain below the patio');
 const drawn=triangles(out,['house']).filter(t=>t.every(p=>{
  const h=R.sectionHeight(b.roof.sections[0],p[0],p[1]);return h!==null&&Math.abs(p[2]-h)<1e-4;
 }));
 assert.ok(drawn.length,'actual roof top geometry checked');
 for(const t of drawn)for(const p of t)assert.ok(p[0]<=29.5+1e-5,'drawn retained roof cannot cross tuck');
 const layers=R.roofEnvelope(m.sections,{retainLower:true}).walled;
 // Existing slab-contact trimming can also remove the narrow strip before
 // x=29.5. The new rule must remove everything inside the authored footprint.
 assert.ok(area(layers,0)<=29.5*22+1e-5,'retained area excludes the tuck');
 for(let t=0;t<layers.section.length;t++)if(layers.section[t]===0)
  for(const i of [0,3,6])assert.ok(layers.positions[t*9+i]<=29.5+1e-5,'retained triangles cannot cross tuck');
 assert.equal(R.sectionHeight(m.sections[0],30.9,11),null,'removed section has no height');
 near(R.lowestRoofAbove(m.sections,30.9,11,.5),R.sectionHeight(m.sections[1],30.9,11),'lowest surviving roof');
});
await test('wholly tucked eave has no gutter or stream in warm and cold consumers',async()=>{
 const b=pool(),p=plan(b),out=await build(b);
 for(const snapshots of [null,out.roofSurfaces]){
  assert.ok(!E.extractEaves(p,snapshots).some(e=>e.section===0&&e.side==='x1'),'no hidden stream source');
  assert.ok(!U.gutterRuns(p,snapshots).flatMap(r=>r.segments).some(s=>s.roof==='house'),'no hidden gutter');
  assert.ok(!E.eaveInstances(p,snapshots).instances.some(i=>i.eave?.section===0&&i.eave.side==='x1'),'no hidden stream instance');
 }
});
await test('both pool end walls own the siding up to the shed with exactly one cover',async()=>{
 for(const overhang of [0,1]){
  const b=pool(overhang),out=await build(b),height=R.sectionHeight(b.roof.sections[1],30.9,0)-.08;
  for(const [id,y] of [['front',0],['rear',22]]){
   const walls=triangles(out,[id]),fill=triangles(out,['house'],'gableFull');
   near(surfaceTop(walls,30.9,y),height,'shed underside');
   for(const z of [10.1,10.5,11,11.6,11.69]){
    assert.equal(Number(covers(walls,30.9,y,z))+Number(covers(fill,30.9,y,z)),1,'one siding cover');
   }
   for(const a of walls)for(const c of fill)assert.ok(overlapArea(a,c,y)<1e-7,'wall owns gable without duplicate fill');
  }
 }
});
await test('centred end walls use surviving inside-face membership on both faces',async()=>{
 const b=pool(1);
 b.walls=b.walls.map(w=>{const dx=w.to[0]-w.from[0],dy=w.to[1]-w.from[1],length=Math.hypot(dx,dy);
  const offset=[-dy/length*.25,dx/length*.25];return {...w,footprint:[
   w.from.map((v,i)=>v+offset[i]),w.to.map((v,i)=>v+offset[i]),
   w.to.map((v,i)=>v-offset[i]),w.from.map((v,i)=>v-offset[i])]};});
 const out=await build(b);
 for(const [id,ys] of [['front',[-.25,.25]],['rear',[21.75,22.25]]])
  for(const y of ys)near(surfaceTop(triangles(out,[id]),30.9,y),11.695,'centred shed wall');
 const p=plan(b),warm=S.createSkyCover(p,out.roofSurfaces),cold=S.createSkyCover(p);
 const z=R.sectionHeight(b.roof.sections[1],30.9,11)*.3048;
 near(warm.coverTop(30.9*.3048,-11*.3048),z,'drawn rain cover');
 near(cold.coverTop(30.9*.3048,-11*.3048),z,'cold rain cover');
});
await test('overhang alone and different storeys cannot create a tuck',async()=>{
 const b=pool();b.roof.sections[1].rect=[32,0,38,22];b.roof.sections[1].overhang=4;
 let m=E.buildingRoofMesh(b);assert.notEqual(R.sectionHeight(m.sections[0],30.9,11),null,'upper overhang is not a footprint');
 b.roof.sections[1]=roof('upper',[29.5,0,38,22],{kind:'flat',pitch:0,plate:20,level:'L2'});
 b.levels.push({id:'L2',elevation:12,ceiling:8,outline:rect(0,0,38,22)});
 m=E.buildingRoofMesh(b);assert.notEqual(R.sectionHeight(m.sections[0],30.9,11),null,'different storey');
 b.roof.sections[1].plate=10;b.roof.sections[1].support={kind:'post'};
 m=E.buildingRoofMesh(b);assert.notEqual(R.sectionHeight(m.sections[0],30.9,11),null,'supported roofs never tuck a house');
});
await test('overlapping plate windows assign each roof to its lowest storey only',async()=>{
 const b=fixture();b.levels.push({id:'L2',elevation:11.08,ceiling:10,outline:rect(0,25,20,40)});
 b.walls=[wall('rear',[20,20.75],[0,20.75])];
 b.roof.sections=[roof('wing',[0,0,20,20],{plate:11.583}),
  roof('upper',[0,20.5,20,40],{plate:20,level:'L2'})];
 const alone=structuredClone(b);alone.roof.sections.pop();
 const before=await build(alone),out=await build(b),m=out.roofSurfaces.get('b');
 near(R.sectionHeight(m.sections[0],1,20.75),12.583,'L1 rake overhang survives L2 roof');
 near(surfaceTop(triangles(out,['rear']),1,20.75),surfaceTop(triangles(before,['rear']),1,20.75),'L1 wall top unchanged');
 // Both plates lie in both windows, but both are carried by L1 walls.
 b.roof.sections[1].plate=11.9;
 const shared=E.buildingRoofMesh(b);
 assert.equal(R.sectionHeight(shared.sections[0],1,20.75),null,'two overlap-band L1 roofs still tuck');
 // Level order in saved input cannot change the lowest-storey assignment.
 b.levels.reverse();
 assert.equal(R.sectionHeight(E.buildingRoofMesh(b).sections[0],1,20.75),null);
});
await test('tuck footprint stays authored when the high edge grows and cold gutters retain joined sections',()=>{
 const b=pool(1),m=E.buildingRoofMesh(b);
 assert.ok(m.sections[1].rect[0]<29.5,'fixture actually grows');
 assert.notEqual(R.sectionHeight(m.sections[0],29.45,11),null,'growth cannot enlarge the authored tuck');
 assert.equal(R.sectionHeight(m.sections[0],29.6,11),null);
 assert.notEqual(R.sectionHeight(m.sections[0],30.9,-.1),null,'outside the authored y footprint');
});
await test('rotated tucks and area partitions respect the actual authored footprint',()=>{
 const b=pool(),frame={origin:[0,0],angle:.63},rotate=([x,y])=>[x*Math.cos(.63)-y*Math.sin(.63),x*Math.sin(.63)+y*Math.cos(.63)];
 b.roof.sections=b.roof.sections.map(s=>({...s,roof_frame:frame}));
 let m=E.buildingRoofMesh(b);
 assert.equal(R.sectionHeight(m.sections[0],...rotate([30.9,11])),null);
 assert.notEqual(R.sectionHeight(m.sections[0],...rotate([29,11])),null);
 // A concave area is flattened to these two authored rectangles; its empty
 // corner must never become a cutter through the area's bounding rectangle.
 b.roof.sections=[roof('low',[0,0,10,10],{kind:'flat',pitch:0,plate:8,overhang:0}),
  roof('upper~1',[0,0,10,2],{roof:'upper',kind:'flat',pitch:0,plate:10,overhang:0}),
  roof('upper~2',[0,2,2,10],{roof:'upper',kind:'flat',pitch:0,plate:10,overhang:0})];
 const before=JSON.stringify(b.roof.sections);m=E.buildingRoofMesh(b);
 assert.equal(R.sectionHeight(m.sections[0],1,5),null);assert.equal(R.sectionHeight(m.sections[0],5,1),null);
 near(R.sectionHeight(m.sections[0],5,5),8,'empty area corner remains');
 assert.equal(JSON.stringify(b.roof.sections),before,'authored data unchanged');
});
await test('crossing side-wall caps leave both gable ends covered exactly once',async()=>{
 for(const rear of [false,true])for(const transpose of [false,true])for(const centred of [false,true]){
  const b=fixture();b.levels[0].outline=[[0,1],[5,1],[5,0],[15,0],[15,1],[20,1],[20,20],[0,20]];
  b.walls=[wall('left',[5,1],[5,0]),wall('right',[15,0],[15,1])];
  b.roof.sections[1]=roof('low',[5,0,15,1],{kind:'hip',plate:10,pitch:4,overhang:.5});
  if(centred)for(const w of b.walls){
   const dx=w.to[0]-w.from[0],dy=w.to[1]-w.from[1],length=Math.hypot(dx,dy),offset=[-dy/length*.25,dx/length*.25];
   w.footprint=[w.from.map((v,i)=>v+offset[i]),w.to.map((v,i)=>v+offset[i]),
    w.to.map((v,i)=>v-offset[i]),w.from.map((v,i)=>v-offset[i])];
  }
  const move=([x,y])=>{if(rear)y=20-y;return transpose?[y,x]:[x,y];};
  b.levels[0].outline=b.levels[0].outline.map(move);
  for(const w of b.walls){w.from=move(w.from);w.to=move(w.to);if(w.footprint)w.footprint=w.footprint.map(move);}
  for(const s of b.roof.sections){
   const corners=[move(s.rect.slice(0,2)),move(s.rect.slice(2))];
   s.rect=[...corners[0].map((v,i)=>Math.min(v,corners[1][i])),...corners[0].map((v,i)=>Math.max(v,corners[1][i]))];
   if(transpose)s.ridge='x';
  }
  const out=await build(b),project=tris=>transpose?tris.map(t=>t.map(p=>[p[1],p[0],p[2]])):tris;
  const walls=project(triangles(out,['left','right'])),fill=project(triangles(out,['high'],'gableFull')),end=rear?19.4:.6;
  for(const a of walls)for(const c of fill)assert.ok(overlapArea(a,c,end)<1e-7,'no coplanar wall/gable coverage');
  for(const x of [5.1,14.9]){
   const p=move([x,.6]),low=R.sectionHeight(b.roof.sections[1],...p),high=R.sectionHeight(b.roof.sections[0],...p);
   for(const z of [low-.04,low+.002,low+.1,high-.1])
    assert.ok(covers(walls,x,end,z)||covers(fill,x,end,z),'cap and carry meet without a gap');
  }
 }
});
await test('knee and dormer aliases at one elevation share roof tucks',()=>{
 const sections=[roof('parent',[0,0,28,32],{ridge:'x',plate:11.5,pitch:9}),
  roof('dormer',[6,-4,20,12],{ridge:'y',plate:18,pitch:6})];
 const split=[{id:'main',elevation:0,ceiling:9},{id:'knee',elevation:10,ceiling:1.5},
  {id:'dormer',elevation:10,ceiling:8}];
 const together=[split[0],{id:'upper',elevation:10,ceiling:8}];
 const a=R.tuckedSections(R.joinedSections(sections),split,sections);
 const b=R.tuckedSections(R.joinedSections(sections),together,sections);
 let cuts=0;
 for(let x=0;x<=28;x+=.7)for(let y=-4;y<=32;y+=.7)for(let i=0;i<2;i++){
  assert.equal(R.sectionHeight(a[i],x,y),R.sectionHeight(b[i],x,y),'same physical storey');
  if(R.sectionHeight(b[i],x,y)===null&&R.sectionHeight(sections[i],x,y)!==null)cuts++;
 }
 assert.ok(cuts>0,'actual overlap was tucked');
});
await test('the plate window, rather than level tags, selects shared storeys',()=>{
 const b=pool();b.roof.sections[1].level='different-label';
 let m=E.buildingRoofMesh(b);assert.equal(R.sectionHeight(m.sections[0],30.9,11),null);
 b.roof.sections[1].plate=13;b.roof.sections[1].level='L1';
 m=E.buildingRoofMesh(b);assert.notEqual(R.sectionHeight(m.sections[0],30.9,11),null,'outside L1 plate window');
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=240)
    print(output)
    raise SystemExit(code)
