"""Wraparound shed hips: invented plans, real meshes and warm/cold water paths."""
from pathlib import Path

from twin_editor_dom import run_node
from test_twin_wall_tops_js import SETUP

ROOT = Path(__file__).resolve().parents[1]
GUTTER_PROBE = r"""
import {registerHooks as gutterProbeHooks} from 'node:module';
gutterProbeHooks({load(url,ctx,next){
 const result=next(url,ctx);
 if(url.endsWith('/twin_roof.js'))return {...result,source:String(result.source)+'\nexport const mitreProbeHasDerivedPlan=s=>derivedMitrePlans.has(s);'};
 if(!url.endsWith('/gutters.js'))return result;
 const query='(x,y)=>{const z=heightAt(siblings,x,y);return z===null?null:z-(last.thickness_ft??ROOF_THICKNESS);}';
 const source=String(result.source).replace('slabBottomAt:'+query,
  'slabBottomAt:((fn)=>{(ctx.testSlabQueries??=new Map()).set(id,fn);return fn;})('+query+')');
 return {...result,source:source+'\nexport const mitreProbePrepare=prepare;'};
}});
"""
DRIVER = GUTTER_PROBE + SETUP.split('// Both complete pre-change modules')[0] + r"""
const E=await import(file('static/twin/sky/eave_streams.js'));
const U=await import(file('static/twin/gutters.js'));
const P=await import(file('static/twin/sky/precipitation.js'));
const {ROOF_THICKNESS}=await import(file('static/twin/trim_dims.js'));
function legs(overhang=0){return [
 roof('a',[-12,0,6,6],{roof:'porch',kind:'shed',low_side:'y1',plate:9,pitch:3,overhang,support:{kind:'posts'},gutters:{y1:true}}),
 roof('b',[0,-12,6,6],{roof:'porch',kind:'shed',low_side:'x1',plate:9,pitch:3,overhang,support:{kind:'posts'},gutters:{x1:true}})];}
function porch(overhang=0){const b=fixture();b.walls=[];b.levels[0].outline=rect(-30,-30,-20,-20);
 // Canonical records carry area/edge settings; only their flat sections carry rect.
 // Keep the legacy shared-record hip, with each leg emitted by to_sections.
 b.roof.sections=input.serverSections.map((s,i)=>({...structuredClone(s),id:i?'b':'a',roof:'porch',
   plane_edges:input.sharedPlaneEdges[i],overhang,gutters:i?{x1:true}:{y1:true},support:{kind:'posts'}}));
 b.roofs=[{id:'porch',level:'L1',area:[[-12,0],[0,0],[0,-12],[6,-12],[6,6],[-12,6]],
   edges:Array.from({length:6},(_,i)=>[3,4].includes(i)?{setting:'sloped',gutter:true}:{setting:'gable'}),
   plate:9,pitch:3,overhang,support:{kind:'posts'}}];return b;}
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
function cornerCoverage(mesh,overhang,size=6){
 const square=rect(-overhang,-overhang,size+overhang,size+overhang),pieces=[];
 for(let t=0;t<mesh.section.length;t++){
  const tri=[0,3,6].map(i=>Array.from(mesh.positions.slice(t*9+i,t*9+i+2)));
  if(signedArea(tri)<0)tri.reverse();
  const p=intersection(tri,square);if(p.length&&Math.abs(signedArea(p))>1e-10)pieces.push(p);
 }
 const sum=pieces.reduce((n,p)=>n+Math.abs(signedArea(p)),0);
 assert.ok(Math.abs(sum-(size+2*overhang)**2)<1e-6,`complete corner area ${sum}`);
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
await test('different roof records in one porch group mitre and bypass joining',()=>{
 const input=legs().map((s,i)=>({...s,roof:'leg'+i,roof_group:'porch'}));
 const joined=R.joinedSections(input);
 assert.deepEqual(joined,input,'own legs never grow or cut against one another');
 const s=R.mitredSections(joined);
 near(R.heightAt(s,5,1),R.sectionHeight(input[1],5,1));
 assert.notEqual(R.heightAt(s,5,1),R.heightAt(input,5,1),'hip keeps lower plane');
 const separate=input.map((s,i)=>({...s,roof_group:'group'+i}));
 assert.equal(R.mitredSections(separate),separate,'different groups retain ordinary join');
 assert.deepEqual(R.roofMesh(R.joinedSections(separate)),R.roofMesh(R.joinedSections(separate.map(({roof_group,...s})=>s))));
});
await test('a no-mitre build never binds raw records to its derived plan',()=>{
 const raw=legs().map((s,i)=>({...s,roof:'leg'+i,roof_group:'wrap',pitch:i?4:3}));
 const levels=[{elevation:0,ceiling:12}];
 const first=R.tuckedSections(R.mitredSections(R.joinedSections(raw)),levels,raw);
 assert.ok(first.every(s=>!R.roofTuckPolygons(s).length),'unequal pitches start without a hip');
 assert.ok(raw.every(s=>!R.mitreProbeHasDerivedPlan(s)),'raw records carry no derived plan after a build');
 raw[1].pitch=3;
 const repaired=R.mitredSections([...raw]);
 assert.ok(repaired.every(s=>R.roofTuckPolygons(s).length),'an in-place pitch fix forms the hip on a fresh array');
 assert.ok(raw.every(s=>!R.mitreProbeHasDerivedPlan(s)),'the repaired pass also leaves raw records unbound');
});
await test('real server to_sections records carry their group through the hip',()=>{
 const raw=input.serverSections,s=R.mitredSections(R.joinedSections(raw));
 assert.equal(raw.length,2);assert.ok(raw.every(s=>s.plane_edges&&s.roof_group==='porch'));
 assert.ok(s.every(s=>R.roofTuckPolygons(s).length));
 near(R.heightAt(s,5,1),R.sectionHeight(raw[1],5,1));
 near(R.heightAt(s,1,5),R.sectionHeight(raw[0],1,5));
});
await test('unequal porch legs with the default overhang still form a hip',()=>{
 const raw=legs(1).map((s,i)=>({...s,roof:'leg'+i,roof_group:'porch'}));
 raw[0].rect[2]=8;raw[1].rect[2]=8;raw[0].pitch=4;
 const s=R.mitredSections(R.joinedSections(raw));
 near(R.heightAt(s,7,1),R.sectionHeight(raw[1],7,1));
 near(R.heightAt(s,1,5),R.sectionHeight(raw[0],1,5));
 const legacy=raw.map(({roof_group,...s})=>({...s,roof:'porch'}));
 assert.equal(R.mitredSections(legacy),legacy,'ungrouped legacy overhang eligibility stays unchanged');
});
await test('server wraparounds keep the same hip for mesh, rain and both gutter paths',async()=>{
 for(const fixture of input.serverBuildings){
  const b=fixture.building;b.id='b';
  const raw=b.roof.sections,out=await build(b),s=out.roofSurfaces.get('b').sections;
  assert.ok(s.some(s=>R.roofTuckPolygons(s).length),'server roof records actually mitre');
  const p={buildings:[b],site:{},materials:{}},sample=P.createSplashSampler(p,null,{blocked:()=>false});
  const cached=P.createSplashSampler(p,out.roofSurfaces,{blocked:()=>false});
  // Sample both sides of every hip, never just the diagonal tie.
  let checked=0;
  for(let x=-5.5;x<44;x+=.5)for(let y=-7.5;y<6;y+=.5){
   if(raw.filter(s=>x>s.rect[0]+.05&&x<s.rect[2]-.05&&y>s.rect[1]+.05&&y<s.rect[3]-.05).length<2)continue;
   const hits=raw.map(s=>R.sectionHeight(s,x,y)).filter(z=>z!==null);
   if(hits.length<2||Math.max(...hits)-Math.min(...hits)<.05)continue;
   const z=R.heightAt(s,x,y);near(z,Math.min(...hits),'real roof keeps the lower leg');
   for(const [index,sampler] of [sample,cached].entries()){const hit=sampler(x*.3048,-y*.3048);assert.ok(hit,`splash query hits hip ${fixture.name} ${x},${y} cached=${index} z=${z}`);near((hit.position[1]-.006)/.3048,z,'rain uses drawn hip');}
   checked++;
  }
  assert.ok(checked>10,'many off-diagonal corner queries');
  const cold=U.gutterRuns(p),warm=U.gutterRuns(p,out.roofSurfaces);
  assert.deepEqual(cold,warm,'record ids and per-record slab queries agree cold/warm');
  assert.ok(cold.flatMap(r=>r.segments).length>=raw.length,'real porch emits gutters on all legs');
  for(const run of cold)for(let i=1;i<run.segments.length;i++)
   near(Math.hypot(...run.segments[i].a.map((v,k)=>v-run.segments[i-1].b[k])),0,'gutter run joins exactly');
  const eaves=E.extractEaves(p,out.roofSurfaces);
  // At each convex outside corner, the perpendicular extended eaves meet
  // at exactly one point in all three coordinates, including unequal pitches.
  let corners=0;
  for(let i=0;i<eaves.length;i++)for(let j=i+1;j<eaves.length;j++){
   if(eaves[i].side[0]===eaves[j].side[0])continue;
   const distance=Math.min(...[eaves[i].a,eaves[i].b].flatMap(a=>[eaves[j].a,eaves[j].b].map(b=>Math.hypot(...a.map((v,k)=>v-b[k])))));
   if(distance<1e-5){
    corners++;
    const corner=[eaves[i].a,eaves[i].b].find(a=>[eaves[j].a,eaves[j].b].some(b=>Math.hypot(...a.map((v,k)=>v-b[k]))<1e-5));
    const x=corner[0]/.3048,y=-corner[2]/.3048;
    for(const eave of [eaves[i],eaves[j]]){
     const fascia=triangles(out,[raw[eave.section].id]).filter(t=>Math.abs(signedArea(t.map(p=>p.slice(0,2))))<1e-7
      && Math.max(...t.map(p=>p[2]))-Math.min(...t.map(p=>p[2]))>.05);
     const endDistance=Math.min(...fascia.flat().map(p=>Math.hypot(p[0]-x,p[1]-y)));
     near(endDistance,0,'actual fascia reaches the hip eave corner');
     console.log('FASCIA '+fixture.name+' corner plan error='+endDistance+' ft');
    }
    console.log('CORNER '+fixture.name+' at='+JSON.stringify([x,y,corner[1]/.3048])+' ft; eave/gutter separation='+distance+' m');
   }
  }
  assert.equal(corners,raw.length-1,'all hip eaves meet with no gap or overlap');
  const supported=structuredClone(b);
  for(const record of [...supported.roofs,...supported.roof.sections]){
   record.support={kind:'posts'};record.underside={kind:'flat'};
  }
  for(const snapshots of [null,new Map([['b',{sections:R.mitredSections(R.joinedSections(supported.roof.sections))}]])]){
   const ctx=U.mitreProbePrepare({buildings:[supported],site:{}},snapshots).get('b');
   assert.equal(ctx.testSlabQueries.size,raw.length,'one ceiling and slab query per record, not per group');
   for(const section of ctx.sections)assert.notEqual(ctx.supportOptions.ceilingAt(section),null);
   let slabChecks=0;
   for(let x=-5.5;x<44;x+=1)for(let y=-7.5;y<6;y+=1){
    if(raw.filter(s=>x>s.rect[0]+.05&&x<s.rect[2]-.05&&y>s.rect[1]+.05&&y<s.rect[3]-.05).length<2)continue;
    for(const section of ctx.sections){
     const actual=ctx.testSlabQueries.get(section.roof)(x,y),z=R.sectionHeight(section,x,y);
     if(z===null)assert.equal(actual,null,'other hip side is excluded from this record slab');
     else {near(actual,z-(section.thickness_ft??ROOF_THICKNESS),'gutter slab reads the mitred leg');slabChecks++;}
    }
   }
   assert.ok(slabChecks>5);
  }
 }
});
await test('legacy and grouped porch roofs both enter the uncached splash fallback',()=>{
 const b=porch();b.roof.sections=[{...legs()[0],support:null}];b.roofs=[];
 b.porches=[{id:'porch',level:'L1',polygon:rect(-12,0,6,6),floor:0}];
 const legacy=P.createSplashSampler(plan(b),null,{blocked:()=>false});
 const old=legacy(0, -3*.3048);assert.ok(old);assert.ok(old.position[1]>.3048*9);
 b.roof.sections[0].roof_group='porch';
 const grouped=P.createSplashSampler(plan(b),null,{blocked:()=>false});
 near(grouped(0,-3*.3048).position[1],old.position[1],'group metadata never decides porch coverage');
 b.rooms=[{...b.porches[0],kind:'porch',state:'settled'}];b.porches=[];
 delete b.roof.sections[0].roof_group;
 const roomOnly=P.createSplashSampler(plan(b),null,{blocked:()=>false});
 near(roomOnly(0,-3*.3048).position[1],old.position[1],'a porch room alone supplies explicit coverage');
});
await test('uncached splash excludes house roofs touching porches only at walls or overhangs',()=>{
 const cases=[
  {polygon:rect(-12,0,0,6),point:[-6,0],overhang:0},
  {polygon:rect(-12,0,0,6),point:[-6,.5],overhang:1},
  {polygon:[[-12,0],[0,0],[0,-12],[6,-12],[6,6],[-12,6]],point:[.5,.5],overhang:1}
 ];
 for(const {polygon,point,overhang} of cases){
  const b=fixture();b.roof.sections=[roof('house',[-12,-12,0,0],{overhang})];
  b.porches=[{id:'porch',level:'L1',polygon,floor:0}];
  const args=point.map((v,i)=>v*.3048*(i?-1:1));
  const cached=P.createSplashSampler(plan(b),new Map([['b',{sections:b.roof.sections}]]),{blocked:()=>false});
  assert.equal(cached(...args)?.kind,'roof','query actually reaches the house roof or its overhang');
  const sample=P.createSplashSampler(plan(b),null,{blocked:()=>false});
  assert.notEqual(sample(...args)?.kind,'roof','bearing contact without positive area is excluded');
 }
});
await test('splash porch overlap uses framed bearing rectangles and a positive area threshold',()=>{
 for(const frame of [null,{origin:[0,0],angle:Math.PI/2}])for(const depth of [1e-7,1e-4]){
  const b=fixture(),local=[-2,-1,2,1],transform=p=>frame?[-p[1],p[0]]:p;
  b.roof.sections=[roof('house',local,{roof_frame:frame,overhang:1})];
  b.rooms=[{id:'porch',kind:'porch',level:'L1',polygon:rect(2-depth,-.5,4,.5).map(transform)}];
  const [x,y]=transform([2.5,0]),sample=P.createSplashSampler(plan(b),null,{blocked:()=>false});
  assert.equal(sample(x*.3048,-y*.3048)?.kind==='roof',depth>1e-6,'only bearing overlap above 1e-6 sq ft counts');
 }
});
await test('real add_porch pitch and plate edits fall back to ordinary joins',async()=>{
 for(const fixture of input.editedBuildings){
  const b=fixture.building;b.id='b';
  const control=structuredClone(b);
  for(const r of [...control.roofs,...control.roof.sections])delete r.roof_group;
  const actual=await build(b),ordinary=await build(control);
  const sections=actual.roofSurfaces.get('b').sections,expected=ordinary.roofSurfaces.get('b').sections;
  assert.ok(sections.every(s=>R.roofTuckPolygons(s).length),'both edited legs receive ordinary cuts');
  let checked=0;
  for(let x=24.1;x<30;x+=.2)for(let y=-5.9;y<0;y+=.2){
   assert.equal(R.heightAt(sections,x,y),R.heightAt(expected,x,y),fixture.name+' ordinary join envelope');checked++;
  }
  assert.ok(checked>100);
  const mesh=actual.roofSurfaces.get('b');
  assert.deepEqual(Array.from(mesh.positions),Array.from(ordinary.roofSurfaces.get('b').positions),'same single surface geometry');
 }
});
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
await test('grouped independent records partition their flat ceiling at the hip',async()=>{
 const b=porch();b.roof.sections=b.roof.sections.map(s=>({...s,roof:s.id,roof_group:'porch',underside:{kind:'flat'}}));
 b.roofs=b.roof.sections.map(s=>({...s,area:rect(...s.rect)}));
 const ordinary=horizontalUnderside(await build(b,noMitre)),actual=horizontalUnderside(await build(b));
 near(horizontalArea(ordinary),432,'control reproduces the doubled corner');
 near(horizontalArea(actual),360,'ceiling union area including back face');
 for(const [x,y] of [[3,3],[5,1]]){
  const hits=actual.filter(t=>ceilingCovers([t],x,y)).map(t=>Math.round(t[0][2]*1e5)/1e5);
  const heights=[...new Set(hits)];
  assert.equal(heights.length,2,'one ceiling height and one back face');
  // Sum interior triangle coverage on each side of a tiny sample square:
  // exact hip/triangulation boundaries may hit two triangles of one surface.
  for(const z of heights){
   const square=rect(x-.001,y-.001,x+.001,y+.001);
   const area=actual.filter(t=>Math.abs(t[0][2]-z)<1e-5).reduce((sum,t)=>{
    const poly=t.map(p=>p.slice(0,2));if(signedArea(poly)<0)poly.reverse();
    return sum+Math.abs(signedArea(intersection(poly,square)));
   },0);near(area,.000004,'exactly one surface at sample height');
  }
 }
 for(const [x,y] of [[1,5],[5,1],[3,3],[5.9,5.9]])assert.ok(ceilingCovers(actual,x,y),'no ceiling hole');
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
 assert.equal(R.roofMesh(input).section.length,6);assert.equal(R.roofMesh(s).section.length,4);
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
 assert.ok(joined[0].rect[1]<input[0].rect[1],'only the first leg grows uphill');assert.deepEqual(joined[1],input[1],'untouched content survives its pass-owned copy');
 assert.equal(R.mitredSections(joined.slice(0,2))[0],joined[0],'grown pair falls back');
 const actual=await build(b),ordinary=await build(b,noMitre);
 assert.deepEqual(triangles(actual,['a','b']),triangles(ordinary,['a','b']),'slab, flat ceiling and closed ends match the ordinary join');
 const parts=[];actual.root.traverse(o=>{for(const r of o.userData.snapRanges||[])if(['a','b'].includes(r.pieceId))parts.push(r.part||r.bakePart||'');});
 assert.ok(parts.some(p=>p.startsWith('underside:')),'checked real ceiling geometry');
 assert.ok(parts.some(p=>p.startsWith('end:')),'checked real closed ends');
});
await test('grouped L keeps one corner surface with no partner growth on retry',async()=>{
 const b=porch();b.roofs=[];
 // A one-foot overlap keeps the whole square within the ordinary slab join;
 // farther apart than a slab's thickness, ordinary roofs may retain a lower layer.
 b.roof.sections=legs().map(s=>({...s,rect:s.rect.map(v=>v===6?1:v),roof:s.id,roof_group:'wrap'}));
 b.roof.sections.push(roof('house',[-12,-10,-1,-1],{ridge:'x',pitch:12,plate:8.75,overhang:0}));
 const input=b.roof.sections,initial=R.mitredSections(input);
 assert.ok(initial.slice(0,2).every(s=>R.roofTuckPolygons(s).length),'authored pair starts eligible');
 const joined=R.joinedSections(input);
 assert.ok(joined[0].rect[1]<input[0].rect[1],'house grows the first leg uphill');
 assert.deepEqual(joined[1].rect,input[1].rect,'second leg keeps its authored bounds');
 const final=R.mitredSections(joined);
 assert.ok(final.slice(0,2).every(s=>!R.roofTuckPolygons(s).length),'grown pair uses the ordinary join');
 cornerCoverage(R.roofSolids(final.slice(0,2),{cutters:final,cutAll:true}),0,1);
 const out=await build(b);cornerCoverage(out.roofSurfaces.get('b'),0,1);
 const ordinary=structuredClone(b);
 for(const s of ordinary.roof.sections)delete s.roof_group;
 const expected=await build(ordinary);
 assert.deepEqual(Array.from(out.roofSurfaces.get('b').positions),Array.from(expected.roofSurfaces.get('b').positions),'same single surface as ordinary joins');
});
await test('a high-edge continuation on either leg prevents a severing mitre',()=>{
 for(const transpose of [false,true])for(const reverse of [false,true]){
  const input=[
   {...legs()[0],rect:[-1,-2,1,1],roof:'a',roof_group:'wrap'},
   {...legs()[1],rect:[-1,-1,1,1],roof:'b',roof_group:'wrap'}
  ];
  if(transpose)for(const s of input){
   s.rect=[s.rect[1],s.rect[0],s.rect[3],s.rect[2]];
   s.low_side=(s.low_side[0]==='x'?'y':'x')+'1';
  }
  if(reverse)input.reverse();
  assert.equal(R.mitredSections(input),input,'a continuing leg keeps its ordinary join in either order');
 }
});
async function ordinaryRetry(b,firstGrowth,size){
 const input=b.roof.sections,before=structuredClone(input),joined=R.joinedSections(input);
 near(joined[0].rect[1],firstGrowth,'house grows the first leg uphill');
 near(joined[1].rect[0],-1,'retrying the ordinary partner join grows the second leg to soffit contact');
 assert.deepEqual(input,before,'growth never changes authored records');
 const final=R.mitredSections(joined);
 assert.ok(final.slice(0,2).every(s=>!R.roofTuckPolygons(s).length),'demoted pair stays on the ordinary join');
 const solids=R.roofSolids(final.slice(0,2),{cutters:final,cutAll:true});
 cornerCoverage(solids,0,size);
 const out=await build(b),surface=out.roofSurfaces.get('b');
 // Ordinary independent roofs retain layers below each other's slab away from
 // contact. The full upper envelope and the contact square each cover once.
 cornerCoverage(R.roofMesh(surface.sections),0,size);
 cornerCoverage(surface,0,Math.min(size,1));
 const ordinary=structuredClone(b);
 for(const s of ordinary.roof.sections)delete s.roof_group;
 const expected=await build(ordinary);
 assert.deepEqual(Array.from(surface.positions),Array.from(expected.roofSurfaces.get('b').positions),'drawn surfaces keep the ordinary join throughout');
 return {final,solids,surface};
}
await test('a hip invalidated by house growth retries its partner and stays ordinary',async()=>{
 const b=porch();b.roofs=[];
 b.roof.sections=[
  {...legs()[0],rect:[-1,0,1,1],roof:'a',roof_group:'wrap'},
  {...legs()[1],rect:[0,-1,1,1],roof:'b',roof_group:'wrap'},
  roof('house',[-1,-10,-.1,-1],{ridge:'x',pitch:12,plate:8.75,overhang:0})
 ];
 const {final,solids,surface}=await ordinaryRetry(b,-2,1);
 for(const mesh of [solids,surface])for(const x of [.1,.5,.9]){
  const heights=[];
  for(const y of [-1-1e-4,-1+1e-4]){
   const expected=9+(1-y)/4,hits=[];
   near(R.heightAt(final,x,y),expected,'ordinary plane continues through the former cut line');
   for(let t=0;t<mesh.section.length;t++){
    const [a,b,c]=[0,3,6].map(i=>Array.from(mesh.positions.slice(t*9+i,t*9+i+3)));
    const area=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1]);
    if(Math.abs(area)<1e-10)continue;
    const u=((b[1]-c[1])*(x-c[0])+(c[0]-b[0])*(y-c[1]))/area;
    const v=((c[1]-a[1])*(x-c[0])+(a[0]-c[0])*(y-c[1]))/area,w=1-u-v;
    if(Math.min(u,v,w)>=-1e-7)hits.push(u*a[2]+v*b[2]+w*c[2]);
   }
   assert.ok(hits.length,'surface covers both sides of y = -1');
   const top=Math.max(...hits);
   assert.ok(Math.abs(top-expected)<1e-3,'mesh top stays within 1e-3 ft of the continuous plane');
   heights.push(top);
  }
  assert.ok(Math.abs(heights[0]-heights[1])<1e-3,'no step across y = -1');
 }
});
await test('wide legs never re-mitre after ordinary partner growth',async()=>{
 const b=porch();b.roofs=[];
 b.roof.sections=[
  {...legs()[0],rect:[-12,0,6,6],roof:'a',roof_group:'wrap'},
  {...legs()[1],rect:[0,-6,6,6],roof:'b',roof_group:'wrap'},
  roof('house',[-12,-10,-2,0],{ridge:'x',pitch:12,plate:9.75,overhang:0})
 ];
 await ordinaryRetry(b,-1,6);
});
await test('interleaved joins on raw records cannot replace a yielded pass mitre plan',()=>{
 const raw=[
  {...legs()[0],rect:[-12,0,6,6],roof:'a',roof_group:'wrap'},
  {...legs()[1],rect:[0,-6,6,6],roof:'b',roof_group:'wrap'},
  roof('house',[-12,-10,-2,0],{ridge:'x',pitch:12,plate:9.75,overhang:0})
 ],before=structuredClone(raw),first=R.joinedSections(raw);
 // These are uncached arrays held across generateTwinSteps yield points.
 const sections=[...first],cutters=[...first];
 const expected=R.roofSolids([...first],{cutters:[...first],cutAll:true});
 const second=R.joinedSections(raw);
 assert.ok(first.every((s,i)=>s!==raw[i] && s!==second[i]),'even the unchanged house has a pass-owned copy');
 assert.deepEqual(raw,before,'neither join mutates authored records');
 const mitred=R.mitredSections(sections);
 assert.ok(mitred.slice(0,2).every(s=>!R.roofTuckPolygons(s).length),'first demotion survives the interleaved call');
 const solids=R.roofSolids(mitred.slice(0,2),{cutters:[...cutters],cutAll:true});
 cornerCoverage(solids,0,6);
 assert.deepEqual(R.roofSolids(sections,{cutters,cutAll:true}),expected,'resumed consumers keep exactly the first pass join');
 assert.deepEqual(R.roofCeilingMitreCuts(mitred.slice(0,2),mitred),[],'ordinary pair has no hip ceiling cuts');
});
await test('supported authored assemblies retain demotions across interleaved mitre passes',()=>{
 for(const withSource of [true,false]){
  const raw=[
   {...legs()[0],rect:[-12,0,6,6],roof:'a',roof_group:'wrap'},
   {...legs()[1],rect:[0,-6,6,6],roof:'b',roof_group:'wrap'},
   roof('house',[-12,-10,-2,0],{ridge:'x',pitch:12,plate:9.75,overhang:0})
  ],before=structuredClone(raw),first=R.mitredSections(R.joinedSections(raw));
  const supportedAuthored=R.mitredSections(raw,{source:first});
  const assemblyCutters=first.map((s,i)=>i===0?supportedAuthored[i]:s);
  const expected=R.roofSolids([supportedAuthored[0]],{cutters:[...assemblyCutters],cutAll:true});
  // Do not reuse a cached cutter array: these lists are made after yield points.
  const second=R.mitredSections(R.joinedSections(raw));
  if(withSource)R.mitredSections(raw,{source:second});else R.mitredSections(raw);
  assert.deepEqual(R.roofCeilingMitreCuts([supportedAuthored[0]],[...assemblyCutters]),[],
   'the demoted authored/grown pair never acquires a fresh hip');
  assert.deepEqual(R.roofSolids([supportedAuthored[0]],{cutters:[...assemblyCutters],cutAll:true}),expected,
   'the resumed supported assembly keeps its ordinary cutting');
  assert.ok(supportedAuthored.every((s,i)=>s!==raw[i]),'every shared-plan recipient is pass-owned');
  assert.deepEqual(raw,before,'interleaving never edits authored records');
 }
 const raw=[...legs(),roof('house',[-30,-30,-20,-20])],derived=R.mitredSections(raw);
 assert.ok(derived.every((s,i)=>s!==raw[i]),'the no-source pass also owns its untouched house');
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
 const joined=R.joinedSections(input);near(joined[0].rect[1],0,'joining aligns wall-line heights');assert.deepEqual(joined[1],input[1]);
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
   assert.deepEqual(segments.map(s=>s.edge).sort(),[3,4]);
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
 assert.equal(oldCost.draws,5);assert.equal(newCost.draws,5);
 assert.ok(newCost.draws<=oldCost.draws,'no additional draw batches');assert.deepEqual(newCost.materials,oldCost.materials);
 console.log('COST scene draw batches before='+oldCost.draws+' after='+newCost.draws);
});
finish();
"""

def eave_separation(building):
    """Real renderer eave endpoints from a server-flat invented building."""
    import json
    from twin_editor_dom import PRELUDE
    code, output = run_node(PRELUDE + r"""
const E=await import(file('static/twin/sky/eave_streams.js'));
const eaves=E.extractEaves({buildings:[input.building],site:{}});
let distance=Infinity;
for(let i=0;i<eaves.length;i++)for(let j=i+1;j<eaves.length;j++){
 if(eaves[i].side[0]===eaves[j].side[0])continue;
 for(const a of [eaves[i].a,eaves[i].b])for(const b of [eaves[j].a,eaves[j].b])
  distance=Math.min(distance,Math.hypot(...a.map((v,k)=>v-b[k])));
}
console.log('SEPARATION '+JSON.stringify(distance));
""", {'root':ROOT.as_posix(), 'building':building})
    assert code == 0, output
    distance = json.loads(next(line[11:] for line in output.splitlines() if line.startswith('SEPARATION ')))
    assert distance is not None, output
    return distance


if __name__ == '__main__':
    import sys
    sys.path.insert(0, str(ROOT))
    from services.twin_model_roofs import from_section, to_sections
    records = [from_section(dict(id=rid, roof_group='porch', kind='shed', low_side=side,
                                rect=rect, plate=9, pitch=3, overhang=0, level='L1'))
               for rid,side,rect in [('leg-a','y1',[-12,0,6,6]),('leg-b','x1',[0,-12,6,6])]]
    sections = [s for record in records for s in to_sections(record)]
    shared = dict(id='porch', level='L1', area=[[-12,0],[0,0],[0,-12],[6,-12],[6,6],[-12,6]],
                  edges=[dict(setting='sloped' if i in (3,4) else 'gable') for i in range(6)], pitch=3, plate=9)
    shared_plane_edges = [s['plane_edges'] for s in to_sections(shared)]
    from twin_porch_clip_cases import house, wrap_cases
    from services import twin_model_ops as ops, twin_model_bridge as bridge
    buildings, edited = [], []
    for case in wrap_cases():
        if case.get('reason'):
            continue
        model, _ = ops.apply(house(case['house']), dict(op='add_porch', building='B1', level='L1',
                                                       polygon=case['polygon'], roof='shed', host_wall='cw0'))
        if case['name'] == 'wrap equal':
            for field,value in [('pitch',5),('plate',model['buildings'][0]['roofs'][0]['plate']+1)]:
                changed,_ = ops.apply(model, dict(op='set', building='B1',
                                                  id=model['buildings'][0]['roofs'][0]['id'], field=field, value=value))
                edited.append(dict(name=field, building=bridge.flatten(changed)['buildings'][0]))
        # Gutters are opt-in per authored eave; exercise both leg records.
        for record in model['buildings'][0]['roofs']:
            for edge in record['edges']:
                if edge['setting'] == 'sloped':
                    edge['gutter'] = True
        buildings.append(dict(name=case['name'], building=bridge.flatten(model)['buildings'][0]))
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'serverSections': sections, 'sharedPlaneEdges': shared_plane_edges,
                                  'serverBuildings': buildings, 'editedBuildings': edited}, timeout=240)
    print(output)
    raise SystemExit(code)
