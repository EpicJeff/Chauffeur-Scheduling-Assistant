"""Actual generated slabs, cut finishes and roofed stairwell ceilings for paths."""
from pathlib import Path
from twin_editor_dom import run_node
from test_twin_stairwell_ceilings_js import DRIVER as CEILINGS

ROOT=Path(__file__).resolve().parents[1]
DRIVER=CEILINGS.split("for(const ceiling of ['flat','sloped'])await test",1)[0]+r'''
const {stairHoles}=G;
for(const path of [[[4,6],[12,6],[12,14]],[[4,6],[12,6],[12,9],[4,9]]]){
 const p=fixtureStair(),b=p.buildings[0],s=b.stairs[0];
 Object.assign(s,{path,from:path[0],to:path.at(-1),risers:15,style:'closed',opening:'headroom'});
 b.rooms[1].polygon=square(0,0,20);
 const hole=stairOpening(s,0,{start:0,elevation:9});
 assert.deepEqual(stairHoles(b,b.levels[1]),[hole]);
 const out=await build(p),slabs=slabTriangles(out,b.id).filter(t=>t.every(v=>Math.abs(v[2]-9)<1e-5||Math.abs(v[2]-8.2)<1e-5));
 assert.ok(slabs.length);
 for(const tri of slabs){
  const centre=[0,1].map(k=>tri.reduce((n,v)=>n+v[k],0)/3);
  assert.ok(!G.contains(hole,centre),'slab centroid inside path opening');
 }
 const inset=stairOpening(s,.01,{start:0,elevation:9}),faces=tris(positionsFor(out,s.id,b.id)).filter(t=>
   t.every(v=>v[2]>=8.2-1e-4&&v[2]<=9+1e-4)&&area(t.flat())<1e-8);
 for(let i=0;i<inset.length;i++){
  const a=inset[i],c=inset[(i+1)%inset.length],dx=c[0]-a[0],dy=c[1]-a[1],size=Math.hypot(dx,dy);
  const onEdge=v=>Math.abs((v[0]-a[0])*dy-(v[1]-a[1])*dx)<1e-4&&
    (v[0]-a[0])*dx+(v[1]-a[1])*dy>=-1e-4&&(v[0]-a[0])*dx+(v[1]-a[1])*dy<=size*size+1e-4;
  near(faces.filter(t=>t.every(onEdge)).reduce((n,t)=>n+area3D(t.flat()),0),size*.8,1e-3);
 }
 // Leave room ceiling coverage only past the stair head; the stair owns the
 // roof-capped flat finish over the complete opening, rather than a room.
 b.rooms[1].polygon=square(0,17,20,3);
 const roofed=await build(p),ceiling=tris(positionsFor(roofed,s.id,b.id)).filter(t=>area(t.flat())>1e-8&&t.every(v=>v[2]>9.01));
 assert.ok(ceiling.length,'roofed flat stairwell ceiling emitted');
 near(ceiling.reduce((n,t)=>n+area(t.flat()),0),
   Math.abs(hole.reduce((n,a,i)=>{const c=hole[(i+1)%hole.length];return n+a[0]*c[1]-a[1]*c[0];},0))/2,1e-3);
 for(const t of ceiling){
  assert.ok(G.contains(hole,[0,1].map(k=>t.reduce((n,v)=>n+v[k],0)/3)));
  assert.ok(!slabTriangles(roofed,b.id).some(slab=>coplanarOverlap(t,slab)>1e-6));
 }
 // An un-normalized sloped path must still receive the flat ceiling finish.
 s.ceiling='sloped';
 const fallback=await build(p),fallbackCeiling=tris(positionsFor(fallback,s.id,b.id)).filter(t=>area(t.flat())>1e-8&&t.every(v=>v[2]>9.01));
 assert.ok(fallbackCeiling.length,'sloped path falls back to flat ceiling');
 near(fallbackCeiling.reduce((n,t)=>n+area(t.flat()),0),ceiling.reduce((n,t)=>n+area(t.flat()),0),1e-3);
 console.log('PASS actual path slab, all cut edges and flat roofed stairwell ceiling');
}
'''

def run():
    code,out=run_node(DRIVER,dict(root=ROOT.as_posix()))
    print(out)
    assert code==0,out

if __name__=='__main__': run()
