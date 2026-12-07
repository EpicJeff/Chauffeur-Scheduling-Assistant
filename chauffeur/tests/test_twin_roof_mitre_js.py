"""Wraparound shed hips: invented plans, real meshes and warm/cold water paths."""
from pathlib import Path

from twin_editor_dom import run_node
from test_twin_wall_tops_js import SETUP

ROOT = Path(__file__).resolve().parents[1]
DRIVER = SETUP.split('// Both complete pre-change modules')[0] + r"""
const E=await import(file('static/twin/sky/eave_streams.js'));
const U=await import(file('static/twin/gutters.js'));
function legs(overhang=0){return [
 roof('a',[-12,0,6,6],{roof:'porch',kind:'shed',low_side:'y1',plate:9,pitch:3,overhang,support:{kind:'posts'},gutters:{y1:true}}),
 roof('b',[0,-12,6,6],{roof:'porch',kind:'shed',low_side:'x1',plate:9,pitch:3,overhang,support:{kind:'posts'},gutters:{x1:true}})];}
function porch(overhang=0){const b=fixture();b.walls=[];b.levels[0].outline=rect(-30,-30,-20,-20);b.roof.sections=legs(overhang);return b;}
const plan=b=>({buildings:[b],site:{},materials:{}});
const signedArea=p=>p.reduce((sum,a,i)=>{const b=p[(i+1)%p.length];return sum+a[0]*b[1]-a[1]*b[0];},0)/2;
function intersection(poly,cutter){
 for(let i=0;i<cutter.length&&poly.length;i++){
  const a=cutter[i],b=cutter[(i+1)%cutter.length],d=p=>(b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0]);
  const out=[];let p=poly.at(-1),dp=d(p);
  for(const q of poly){const dq=d(q);if((dp<0)!==(dq<0))out.push(p.map((v,k)=>v+dp/(dp-dq)*(q[k]-v)));
   if(dq>=0)out.push(q);p=q;dp=dq;}poly=out;
 }return poly;
}
function cornerCoverage(mesh,overhang){
 const square=rect(-overhang,-overhang,6+overhang,6+overhang),pieces=[];
 for(let t=0;t<mesh.section.length;t++){
  const tri=[0,3,6].map(i=>Array.from(mesh.positions.slice(t*9+i,t*9+i+2)));
  if(signedArea(tri)<0)tri.reverse();
  const p=intersection(tri,square);if(p.length&&Math.abs(signedArea(p))>1e-10)pieces.push(p);
 }
 const sum=pieces.reduce((n,p)=>n+Math.abs(signedArea(p)),0);
 assert.ok(Math.abs(sum-(6+2*overhang)**2)<1e-6,`complete corner area ${sum}`);
 for(let i=0;i<pieces.length;i++)for(let j=i+1;j<pieces.length;j++)
  assert.ok(Math.abs(signedArea(intersection(pieces[i],pieces[j])))<1e-8,'no overlapping corner triangles');
}
await test('outside corner takes the lower plane and assigns the diagonal once',()=>{
 const input=legs(),before=JSON.stringify(input),s=R.mitredSections(input),query=R.createRoofHeightQuery();
 for(const [x,y,index] of [[5,1,1],[1,5,0],[3,3,0],[6,6,0],[0,0,0]]){
  near(R.heightAt(s,x,y),R.sectionHeight(input[index],x,y));
  near(query(s,x,y),R.heightAt(s,x,y));
 }
 for(const u of [0,1,3,6])assert.equal(s.filter(s=>R.sectionHeight(s,u,u)!==null).length,1,'one diagonal owner');
 near(R.heightAt(s,6,6),9);cornerCoverage(R.roofMesh(s),0);
 cornerCoverage(R.roofMesh(s,{retainLower:true}),0);
 assert.equal(JSON.stringify(input),before,'no stored plan edits');
 assert.equal(R.roofClippedAt(s[0],5,1),true);assert.ok(R.roofTuckPolygons(s[0]).length);
 console.log('COST roof triangles before='+R.roofMesh(input).section.length+' after='+R.roofMesh(s).section.length);
});
await test('overhang corner is partitioned without a gap or double coverage',()=>{
 const s=R.mitredSections(legs(1));cornerCoverage(R.roofMesh(s),1);
 for(const u of [-1,0,3,6,7]){near(R.heightAt(s,u,u),10.5-u/4);assert.equal(s.filter(s=>R.sectionHeight(s,u,u)!==null).length,1);}
 near(R.heightAt(s,6.9,-.9),8.775);
});
await test('all outside corner orientations and input orders use the same hip',()=>{
 for(const mx of [false,true])for(const my of [false,true])for(const reverse of [false,true]){
  const input=legs(),move=([x,y])=>[mx?-x:x,my?-y:y];
  for(const s of input){const p=[move(s.rect.slice(0,2)),move(s.rect.slice(2))];s.rect=[Math.min(p[0][0],p[1][0]),Math.min(p[0][1],p[1][1]),Math.max(p[0][0],p[1][0]),Math.max(p[0][1],p[1][1])];
   if((s.low_side[0]==='x'&&mx)||(s.low_side[0]==='y'&&my))s.low_side=s.low_side[0]+(s.low_side[1]==='0'?'1':'0');}
  if(reverse)input.reverse();const s=R.mitredSections(input);
  near(R.heightAt(s,...move([5,1])),9.25);near(R.heightAt(s,...move([1,5])),9.25);
 }
});
await test('inside corner valleys and unrelated roofs keep their original meshes and array identity',()=>{
 const valley=legs();valley[0].low_side='y0';valley[1].low_side='x0';
 for(const input of [valley,legs().map((s,i)=>({...s,roof:'separate'+i})),[legs()[0]],
  [legs()[0],roof('house',[-12,-12,0,0])],legs().map(s=>({...s,roof_frame:{origin:[0,0],angle:.3}}))]){
  const before=R.roofMesh(input);assert.equal(R.mitredSections(input),input);
  assert.deepEqual(R.roofMesh(R.mitredSections(input)).positions,before.positions);
 }
});
await test('tucking after a mitre preserves both cuts on the copied section',()=>{
 const input=legs().map(s=>({...s,support:null}));
 input.push(roof('upper',[-12,2,-4,4],{kind:'flat',plate:12,pitch:0,overhang:0}));
 const mitred=R.mitredSections(input),s=R.tuckedSections(mitred,[{elevation:0,ceiling:12}],input);
 assert.equal(R.sectionHeight(s[0],5,1),null,'mitre survives a tuck copy');
 assert.equal(R.sectionHeight(s[0],-8,3),null,'new tuck survives too');
 assert.notEqual(R.sectionHeight(s[0],1,5),null);
});
await test('drawn fascia and shell omit cut rakes and the hip has no vertical end',async()=>{
 for(const overhang of [0,1]){
  const b=porch(overhang),out=await build(b),m=out.roofSurfaces.get('b');cornerCoverage(m,overhang);
  const end=6+overhang;
  for(const [id,axis] of [['a',0],['b',1]]){
   const tris=triangles(out,[id]);assert.ok(tris.length,'actual generator geometry');
   for(const t of tris){
    const vertical=Math.abs(signedArea(t.map(p=>p.slice(0,2))))<1e-8;
    if(!vertical)continue;
    const centre=t[0].map((_,i)=>t.reduce((sum,p)=>sum+p[i],0)/3);
    assert.ok(!(t.every(p=>Math.abs(p[axis]-end)<.04)&&centre[1-axis]>-overhang+.1&&centre[1-axis]<end-.1),'no shell/fascia on removed rake');
    assert.ok(!(t.every(p=>Math.abs(p[0]-p[1])<1e-5)&&centre[0]>-overhang+.1&&centre[0]<end-.1),'no vertical hip band');
   }
   const low=1-axis,fascia=tris.filter(t=>Math.abs(signedArea(t.map(p=>p.slice(0,2))))<1e-8&&t.every(p=>Math.abs(p[low]-end)<.04));
   assert.ok(fascia.some(t=>t.some(p=>Math.abs(p[axis]-end)<1e-4)),'own eave fascia reaches corner');
   const shell=fascia.filter(t=>t.every(p=>Math.abs(p[low]-end)<1e-5));
   assert.ok(shell.some(t=>t.some(p=>Math.abs(p[axis]-end)<1e-4)),'exposed eave shell still closes at corner');
  }
 }
});
await test('warm and cold gutters and streams retain both complete eaves only',async()=>{
 for(const overhang of [0,1]){
  const b=porch(overhang),p=plan(b),out=await build(b),end=6+overhang;
  for(const snapshots of [null,out.roofSurfaces]){
   const eaves=E.extractEaves(p,snapshots);assert.equal(eaves.length,2);
   assert.deepEqual(eaves.map(e=>e.side).sort(),['x1','y1']);
   for(const e of eaves)assert.ok([e.a,e.b].some(q=>Math.abs(q[0]/.3048-end)<1e-4&&Math.abs(-q[2]/.3048-end)<1e-4),'stream eave reaches corner');
   const segments=U.gutterRuns(p,snapshots).flatMap(r=>r.segments);assert.equal(segments.length,2);
   assert.deepEqual(segments.map(s=>s.edge).sort(),[1,2]);
   for(const s of segments)assert.ok([s.a,s.b].some(q=>Math.abs(q[0]/.3048-end)<1e-4&&Math.abs(-q[2]/.3048-end)<1e-4),'gutter reaches corner');
  }
 }
});
await test('mitre reuses existing draw batches and material types',async()=>{
 const b=porch();let before;
 globalThis.__roofJoinDisabledForTests=true;
 try{before=await build(b);}finally{globalThis.__roofJoinDisabledForTests=false;}
 const after=await build(b),cost=out=>{
  let draws=0;const materials=new Set();out.root.traverse(o=>{if(!o.isMesh||o.layers.isEnabled(31))return;
   draws+=o.geometry.groups.length||1;
   for(const m of Array.isArray(o.material)?o.material:[o.material])materials.add(m.type+':'+m.name);
  });return {draws,materials:[...materials].sort()};
 };
 const oldCost=cost(before),newCost=cost(after);
 assert.ok(newCost.draws<=oldCost.draws,'no additional draw batches');assert.deepEqual(newCost.materials,oldCost.materials);
 console.log('COST scene draw batches before='+oldCost.draws+' after='+newCost.draws);
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=240)
    print(output)
    raise SystemExit(code)
