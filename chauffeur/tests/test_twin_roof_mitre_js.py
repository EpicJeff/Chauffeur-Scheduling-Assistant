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
function porch(overhang=0){const b=fixture();b.walls=[];b.levels[0].outline=rect(-30,-30,-20,-20);b.roof.sections=legs(overhang);
 b.roofs=[{...b.roof.sections[0],id:'porch',area:[[-12,0],[0,0],[0,-12],[6,-12],[6,6],[-12,6]]}];return b;}
registerHooks({load(url,ctx,next){
 if(!url.endsWith('?without-mitre'))return next(url,ctx);
 return {format:'module',source:readFileSync(new URL(url),'utf8').replaceAll('mitredSections(', '((sections) => sections)('),shortCircuit:true};
}});
const noMitre=await import(file('static/twin/twin_generator.js')+'?without-mitre');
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
function horizontalUnderside(out){const tris=[];
 out.root.traverse(o=>{
  if(!o.isMesh||o.layers.isEnabled(31))return;
  const p=o.geometry.attributes.position,ii=o.geometry.index?.array||Array.from({length:p.count},(_,i)=>i);
  for(const r of o.userData.snapRanges||[]){
   if((r.part||r.bakePart)!=='underside')continue;
   for(let t=r.start;t<r.start+r.count;t+=3){
    const tri=Array.from(ii.slice(t,t+3),i=>[p.getX(i),-p.getZ(i),p.getY(i)]);
    if(tri.every(q=>Math.abs(q[2]-tri[0][2])<1e-5)&&Math.abs(signedArea(tri))>1e-8)tris.push(tri);
   }
  }
 });assert.ok(tris.length,'actual horizontal ceiling and back face');return tris;
}
const horizontalArea=tris=>tris.reduce((sum,t)=>sum+Math.abs(signedArea(t)),0);
function ceilingCovers(tris,x,y){return tris.some(t=>{
 const signs=t.map((p,i)=>{const q=t[(i+1)%3];return (q[0]-p[0])*(y-p[1])-(q[1]-p[1])*(x-p[0]);});
 return signs.every(s=>s>=-1e-5)||signs.every(s=>s<=1e-5);
});}
await test('shared L roof keeps its whole flat ceiling under the mitred hip',async()=>{
 const b=porch();for(const record of [...b.roofs,...b.roof.sections])record.underside={kind:'flat'};
 const ordinary=horizontalUnderside(await build(b,noMitre)),actual=horizontalUnderside(await build(b));
 const before=horizontalArea(ordinary),after=horizontalArea(actual);
 console.log(`CEILING shared L mitre-off=${before} mitre-on=${after} sq ft (underside plus back face)`);
 near(before,360,'whole authored L ceiling control');near(after,before,'mitre preserves the ceiling area');
 for(const p of [[2,3],[3,2],[-6,3],[3,-6]]){
  assert.ok(ceilingCovers(ordinary,...p),`control covers ${p}`);
  assert.ok(ceilingCovers(actual,...p),`mitred ceiling covers ${p}`);
 }
});
await test('plain roof fixture keeps the same ceiling coverage as mitre off',async()=>{
 const b=porch();b.roofs=[];for(const s of b.roof.sections)s.underside={kind:'flat'};
 const ordinary=horizontalUnderside(await build(b,noMitre)),actual=horizontalUnderside(await build(b));
 for(const p of [[2,3],[3,2],[-6,3],[3,-6]])
  assert.equal(ceilingCovers(actual,...p),ceilingCovers(ordinary,...p),`plain fixture coverage at ${p}`);
 for(const p of [[2,3],[3,2]])assert.ok(ceilingCovers(actual,...p),`corner remains covered at ${p}`);
 near(horizontalArea(actual),horizontalArea(ordinary),'plain fixture ceiling area unchanged');
});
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
await test('unequal depths at the same pitch keep the ordinary join unchanged',()=>{
 const input=legs();input[0].rect[2]=8;input[1].rect[2]=8;
 const before=R.roofMesh(input),s=R.mitredSections(input);
 assert.equal(s,input,'unequal wall-line heights fall back without copies');
 assert.deepEqual(R.roofMesh(s),before,'fallback mesh is byte-identical');
});
await test('unequal depths with equal pitch times depth share a non-square hip',()=>{
 const input=legs();input[0].rect[2]=8;input[1].rect[2]=8;input[1].pitch=2.25;
 const s=R.mitredSections(input);assert.notEqual(s,input);
 assert.ok(s.every(s=>R.roofTuckPolygons(s).length),'both legs have cut rows');
 for(const u of [0,.1,.5,.9,1]){
  const x=8*u,y=6*u;
  near(R.sectionHeight(input[0],x,y),R.sectionHeight(input[1],x,y),'hip joins house and porch corners');
  assert.equal(s.filter(s=>R.sectionHeight(s,x,y)!==null).length,1,'exact diagonal ownership');
  if(u>0&&u<1){
   assert.equal(R.sectionHeight(s[0],x+.01,y),null);assert.notEqual(R.sectionHeight(s[1],x+.01,y),null);
   assert.notEqual(R.sectionHeight(s[0],x-.01,y),null);assert.equal(R.sectionHeight(s[1],x-.01,y),null);
  }
 }
 near(R.heightAt(s,0,0),10.5);near(R.heightAt(s,8,6),9);
 const mesh=R.roofMesh(s),square=rect(0,0,8,6);
 const area=Array.from(mesh.section).reduce((sum,_,t)=>{
  const tri=[0,3,6].map(i=>Array.from(mesh.positions.slice(t*9+i,t*9+i+2)));
  if(signedArea(tri)<0)tri.reverse();return sum+Math.abs(signedArea(intersection(tri,square)));
 },0);near(area,48,'complete overlap coverage');
});
await test('one-sided uphill growth keeps slab and authored ceiling/ends on the ordinary join',async()=>{
 const b=porch();
 for(const s of [...b.roofs,...b.roof.sections])Object.assign(s,{underside:{kind:'flat',drop_ft:.5},ends:{0:'closed',1:'closed',2:'closed',3:'closed'}});
 b.roof.sections.push(roof('house',[-12,-10,-2,-1],{ridge:'x',pitch:12,plate:10,overhang:0}));
 // Another valid pair exercises the generator's building-wide authored pass.
 b.roof.sections.push(...legs().map(s=>({...s,id:'other-'+s.id,roof:'other-porch',rect:s.rect.map(v=>v+40)})));
 const input=b.roof.sections,joined=R.joinedSections(input);
 assert.ok(joined[0].rect[1]<input[0].rect[1],'only the first leg grows uphill');assert.equal(joined[1],input[1]);
 assert.equal(R.mitredSections(joined.slice(0,2))[0],joined[0],'grown pair falls back');
 const actual=await build(b),ordinary=await build(b,noMitre);
 assert.deepEqual(triangles(actual,['a','b']),triangles(ordinary,['a','b']),'slab, flat ceiling and closed ends match the ordinary join');
 const parts=[];actual.root.traverse(o=>{for(const r of o.userData.snapRanges||[])if(['a','b'].includes(r.pieceId))parts.push(r.part||r.bakePart||'');});
 assert.ok(parts.some(p=>p.startsWith('underside:')),'checked real ceiling geometry');
 assert.ok(parts.some(p=>p.startsWith('end:')),'checked real closed ends');
});
await test('coplanar partitions are not mistaken for the mitre partner at shell edges',async()=>{
 const b=porch();b.roof.sections.push({...legs()[0],id:'partition',rect:[-12,-6,0,0],plate:10.5});
 const s=R.mitredSections(b.roof.sections),a=[-10,0,10.5],c=[-2,0,10.5];
 assert.ok(R.roofTuckPolygons(s[0]).length,'first leg has its real hip partner');
 assert.equal(R.roofValleyEdge(s[0],a,c,s),false,'coplanar partition seam is not a hip');
 assert.equal(R.roofValleyEdge(s[0],[0,0,10.5],[6,6,9],s),true,'real partner still suppresses the hip shell');
 for(const ids of [[undefined,undefined,undefined],['a','b','b']]){
  const input=b.roof.sections.map((section,i)=>({...section,id:ids[i]})),derived=R.mitredSections(input);
  assert.equal(R.roofValleyEdge(derived[0],a,c,derived),false,'id-less or shared-id partition is not the partner');
  assert.equal(R.roofValleyEdge(derived[0],[0,0,10.5],[6,6,9],derived),true,'partner matches by section index');
 }
 const out=await build(b),shell=triangles(out,['a']).filter(t=>t.every(p=>Math.abs(p[1])<1e-5)
  &&Math.max(...t.map(p=>p[2]))-Math.min(...t.map(p=>p[2]))>.2);
 assert.ok(shell.some(t=>t.some(p=>p[0]<-2)),'non-hip partition seam retains its eave shell');
});
await test('authored cuts follow a joined mitre even when authored bounds alone would reject it',()=>{
 const input=legs();input[0].rect[1]=1;
 input.push(roof('house',[-12,-10,-2,1],{ridge:'x',pitch:12,plate:9.5,overhang:0}));
 assert.equal(R.mitredSections(input),input,'authored pair alone has unequal wall-line heights');
 const joined=R.joinedSections(input);near(joined[0].rect[1],0,'joining aligns wall-line heights');assert.equal(joined[1],input[1]);
 const slab=R.mitredSections(joined),authored=R.mitredSections(input,{source:slab});
 assert.ok([0,1].every(i=>R.roofTuckPolygons(slab[i]).length&&R.roofTuckPolygons(authored[i]).length),'both passes mitre the same pair');
 for(let x=0;x<=6;x++)for(let y=1;y<=6;y++)for(const i of [0,1])
  assert.equal(R.sectionHeight(authored[i],x,y),R.sectionHeight(slab[i],x,y),'authored and slab clipping/ownership agree');
 const supportedAuthored=authored.slice(0,2),rects=input.slice(0,2).map(s=>s.rect);
 for(let ix=-120;ix<=60;ix++)for(let iy=-120;iy<=60;iy++){
  const x=ix/10,y=iy/10;
  if(!rects.some(([x0,y0,x1,y1])=>x>=x0&&x<=x1&&y>=y0&&y<=y1))continue;
  assert.equal(supportedAuthored.filter(s=>R.sectionHeight(s,x,y)!==null).length,1,`one authored owner at ${x},${y}`);
 }
 assert.ok(R.roofTuckPolygons(authored[0]).flat().every(p=>p[1]>=1-1e-9),'authored cuts stay inside the original outline');
 assert.equal(R.sectionHeight(authored[0],.5,.5),null,'authored ceiling never grows uphill');
});
await test('tucking after a mitre preserves both cuts on the copied section',()=>{
 const input=legs().map(s=>({...s,support:null}));
 input.push(roof('upper',[-12,2,-4,4],{kind:'flat',plate:12,pitch:0,overhang:0}));
 const mitred=R.mitredSections(input),s=R.tuckedSections(mitred,[{elevation:0,ceiling:12}],input);
 assert.equal(R.sectionHeight(s[0],5,1),null,'mitre survives a tuck copy');
 assert.equal(R.sectionHeight(s[0],-8,3),null,'new tuck survives too');
 assert.notEqual(R.sectionHeight(s[0],1,5),null);
});
await test('mitre cut records stay separate from real tuck removals',()=>{
 const plain=R.roofMesh(R.mitredSections(legs()));
 assert.deepEqual(R.roofRemovedPolygons([],plain),[],'an internal hip removes no area below the roof');
 for(const cuts of plain.mitreRemoved)near(cuts.reduce((sum,p)=>sum+Math.abs(signedArea(p)),0),18,'per-leg mitre cut');
 const input=legs().map(s=>({...s,support:null}));
 input.push(roof('upper',[-12,2,-4,4],{kind:'flat',plate:12,pitch:0,overhang:0}));
 const sections=R.tuckedSections(R.mitredSections(input),[{elevation:0,ceiling:12}],input),mesh=R.roofMesh(sections,{retainLower:true});
 assert.ok(mesh.mitreRemoved[0].length&&mesh.removed[0].length,'copied section records both cut kinds');
 const cuts=R.roofRemovedPolygons(sections,mesh);
 assert.ok(cuts.length,'real tucks still trim supported parts');
 assert.ok(cuts.flat().every(p=>p[0]<=-4+1e-5),'mitre half is absent from the below-roof cutters');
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
