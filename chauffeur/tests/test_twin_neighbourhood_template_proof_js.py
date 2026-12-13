"""One photo-traced ordinary plan, including actual build and bake geometry.

Run as a plain script. All Node and subprocess scratch lives in TEMP.
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from twin_editor_dom import run_node
from services.twin_plan import normalize

TEMPLATE = ROOT / 'static/twin/neighbourhood/templates/suburban_1990s_a.json'

# Reuse the exact source geometry gates from the bake regression, rather than
# another approximation of what a complete wall or joined roof means.
from test_twin_neighbourhood_bake_js import DRIVER as BAKE_DRIVER
from test_twin_neighbourhood_types_js import LOADER

GATES = BAKE_DRIVER[BAKE_DRIVER.index('function quality('):BAKE_DRIVER.index('const release=')]

DRIVER = LOADER.split("const {houseTypes", 1)[0] + r"""
const THREE=await import('three');
const R=await import(file('static/twin/twin_roof.js'));
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const {bakeType,SLOTS,disposeBuiltTwin}=await import(file('static/twin/neighbourhood/bake.js'));
const T=await import(file('static/twin/neighbourhood/templates.js'));
const tri=g=>(g?.index?.count||g?.attributes.position.count||0)/3;
""" + GATES + r"""
const template=input.template,plan=template.plan,b=plan.buildings[0];
let count=0;const failures=[];
const test=async(name,fn)=>{try{await fn();count++;console.log('ok',name);}catch(error){failures.push(name);console.log('FAIL',name,error.stack);}};
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-7,`${a} != ${b}`);
const area=p=>Math.abs(p.reduce((n,a,i)=>{const c=p[(i+1)%p.length];return n+a[0]*c[1]-a[1]*c[0];},0)/2);
const openingPoint=(b,o)=>{const w=b.walls.find(w=>w.id===o.wall),l=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);return w.from.map((v,i)=>v+(w.to[i]-v)*o.at/l);};
const bounds=p=>[Math.min(...p.map(p=>p[0])),Math.min(...p.map(p=>p[1])),Math.max(...p.map(p=>p[0])),Math.max(...p.map(p=>p[1]))];
const corners=r=>[[r[0],r[1]],[r[2],r[1]],[r[2],r[3]],[r[0],r[3]]];
const clearPoint=(p,radius=0)=>{for(const [axis,k]of [['x',0],['y',1]])for(const line of template.stretch[axis])assert.ok(Math.abs(p[k]-line)>=radius+1-1e-7,`feature ${p} near ${axis}=${line}`);};
const discrete=p=>{const r=bounds(p);for(const [axis,k]of [['x',0],['y',1]])for(const line of template.stretch[axis])assert.ok(r[k+2]<=line-1+1e-7||r[k]>=line+1-1e-7,`discrete feature ${r} crosses ${axis}=${line}`);};
await test('template header and class',()=>{
 assert.equal(template.class,'L');assert.deepEqual(T.templateProblems(template),[]);
});
await test('wall bounds and ordinary schema',()=>{
 const r=bounds(b.walls.flatMap(w=>[w.from,w.to]));close(template.frontage_ft,r[2]-r[0]);close(template.depth_ft,r[3]-r[1]);
 assert.equal(plan.schema,'chauffeur.twin.plan/2');assert.equal(plan.neighbourhoodType,undefined);
});
await test('zero stretch is the exact identity',()=>assert.deepEqual(T.stretchPlan(plan,template.stretch,[0,0]),plan));
await test('porch uses white square pickets with no fixture substitutes',()=>{
 assert.deepEqual(b.fixtures,[]);
 assert.deepEqual(b.chimneys||[],[],'ordinary chimney minimum is too large for the small metal flue');
 const porch=b.porches[0];assert.equal(porch.level,'main');
 assert.equal(porch.sides.type,'railing');assert.equal(porch.sides.lower,'pickets');
 for(const slot of ['frame','lower'])assert.deepEqual(porch.sides.materials[slot],b.materials.trim);
});
await test('stretch lines clear discrete features and structural breaks',()=>{
 for(const w of b.walls){clearPoint(w.from);clearPoint(w.to);}
 for(const o of b.openings){
  if(o.wall){const w=b.walls.find(w=>w.id===o.wall),l=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]),p=openingPoint(b,o);discrete([-1,1].map(s=>p.map((v,i)=>v+s*o.width/2*(w.to[i]-w.from[i])/l)));}
  else {const s=b.roof.sections.find(s=>s.id===o.section),k=s.ridge==='x'?1:0,p=[s.rect[0],s.rect[1]];p[k]=o[k?'y':'x'];discrete([-1,1].map(sign=>p.map((v,i)=>v+(i===k?sign*o.width/2:0))));}
 }
 for(const s of b.roof.sections){
  // Boundary lines, step ends and gable/eave ends stay clear. Continuous
  // main/garage sections may cross a line. Attached roofs stay rigid.
  for(const p of corners(s.rect))clearPoint(p);
  if(s.dormer_of||s.id.includes('cross')||s.id.includes('bay'))discrete(corners(s.rect));
 }
 for(const p of b.porches){for(const v of p.polygon)clearPoint(v);for(const c of p.columns)clearPoint(c.at,Math.max(c.size,c.base_size||0)/2);for(const s of p.stairs)discrete([[s.at[0]-s.width_ft/2,s.at[1]-6],[s.at[0]+s.width_ft/2,s.at[1]]]);}
 for(const c of b.chimneys||[])discrete([c.at.map((v,i)=>v-c.size_ft[i]/2),c.at.map((v,i)=>v+c.size_ft[i]/2)]);
 for(const f of b.fixtures||[])if(f.rect)discrete(corners(f.rect));
});
await test('unknown coordinate field fails closed, without mutating input',()=>{
 const p=structuredClone(plan);p.buildings[0].walls[0].future_point=[1,2];
 assert.throws(()=>T.stretchPlan(p,template.stretch,[1,1]),/unknown/i);
 const q=structuredClone(plan);q.buildings[0].walls[0].future_x=2;
 assert.throws(()=>T.stretchPlan(q,template.stretch,[0,0]),/unknown/i);
});
const deltas=[[0,0],[-.2*template.frontage_ft,0],[.2*template.frontage_ft,0],[0,-.2*template.depth_ft],[0,.2*template.depth_ft],[-.2*template.frontage_ft,-.2*template.depth_ft],[.2*template.frontage_ft,.2*template.depth_ft],[-.2*template.frontage_ft,.2*template.depth_ft],[.2*template.frontage_ft,-.2*template.depth_ft]];
const original=JSON.stringify(plan);
const variants=[];
for(const delta of deltas)await test('fixed feature sizes and exact area '+delta,()=>{
 const p=T.stretchPlan(plan,template.stretch,delta),c=p.buildings[0];variants.push(p);
 assert.equal(JSON.stringify(plan),original);
 for(const o of b.openings){const n=c.openings.find(n=>n.id===o.id);assert.deepEqual([n.width,n.sill,n.head],[o.width,o.sill,o.head]);if(o.wall){const w=c.walls.find(w=>w.id===n.wall),len=Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);assert.ok(n.at-n.width/2>=-1e-7&&n.at+n.width/2<=len+1e-7,o.id+' fits moved wall');}}
 for(let i=0;i<b.porches.length;i++){const a=b.porches[i],d=c.porches[i];assert.deepEqual(d.columns.map(c=>[c.size,c.base_size,c.base_height]),a.columns.map(c=>[c.size,c.base_size,c.base_height]));assert.deepEqual(d.stairs.map(s=>[s.width_ft,s.riser_in,s.tread_in]),a.stairs.map(s=>[s.width_ft,s.riser_in,s.tread_in]));}
 for(let i=0;i<b.roof.sections.length;i++)assert.equal(c.roof.sections[i].pitch,b.roof.sections[i].pitch);
 for(let i=0;i<b.fixtures.length;i++){const a=b.fixtures[i],n=c.fixtures[i];close(n.rect[2]-n.rect[0],a.rect[2]-a.rect[0]);close(n.rect[3]-n.rect[1],a.rect[3]-a.rect[1]);assert.equal(n.height,a.height);}
 const foot=T.templateFootprint(template),moved=T.templateFootprint({...template,plan:p});
 // Independent strip-area calculation: added full-axis strips plus the
 // intersection term for every x/y cut lying inside the wall footprint.
 const inside=([x,y])=>{let hit=false;for(let i=0,j=foot.length-1;i<foot.length;j=i++){const a=foot[i],d=foot[j];if((a[1]>y)!==(d[1]>y)&&x<(d[0]-a[0])*(y-a[1])/(d[1]-a[1])+a[0])hit=!hit;}return hit;};
 const span=(axis,line)=>{const k=axis==='x'?0:1,kn=1-k,inter=[];for(let i=0;i<foot.length;i++){const a=foot[i],d=foot[(i+1)%foot.length];if((a[k]>line)!==(d[k]>line))inter.push(a[kn]+(d[kn]-a[kn])*(line-a[k])/(d[k]-a[k]));}inter.sort((a,b)=>a-b);return inter.reduce((n,v,i)=>n+(i%2?v:-v),0);};
 const sx=template.stretch.x,sy=template.stretch.y;
 const expected=area(foot)+delta[0]/sx.length*sx.reduce((n,x)=>n+span('x',x),0)+delta[1]/sy.length*sy.reduce((n,y)=>n+span('y',y),0)+delta[0]*delta[1]/sx.length/sy.length*sx.reduce((n,x)=>n+sy.filter(y=>inside([x,y])).length,0);
 close(area(moved),expected);
});
for(const [i,p]of variants.entries())await test('garage fronts flush with body '+deltas[i],()=>{
 const c=p.buildings[0],wall=id=>c.walls.find(w=>w.id===id);
 const double=wall('garage-w0'),single=wall('garage-single-level-w0'),body=wall('main-w0');
 for(const w of [double,single,body])close(w.from[1],w.to[1]);
 assert.ok(Math.abs(double.from[1]-body.from[1])<.05,'double garage and body share the front plane');
 close(single.from[1]-double.from[1],1.5);
 close(double.to[0],body.from[0]);
 const rear=wall('garage-w2');close(rear.from[1]-double.from[1],23.1);
 close(wall('garage-single-level-w2').from[1]-single.from[1],21.6);
 assert.equal(T.outlineClass(T.templateFootprint({...template,plan:p})),'L');
});

await test('derived trace flags and unchanged front evidence',()=>{
 assert.equal(typeof input.trace.derived_openings_rule,'string');
 assert.ok(input.trace.derived_openings_rule.length>100);
 const traced=Object.entries(input.trace.openings).flatMap(([wall,oo])=>oo.map(o=>({...o,wall}))).concat(input.trace.gable_openings);
 const expected=[{"id":"garage-single","kind":"garage","at":6,"width":9,"sill":0,"head":7,"style":"raised","wall":"garage-single-level-w0"},{"id":"garage-double","kind":"garage","at":16,"width":16,"sill":0,"head":7,"style":"raised","wall":"garage-w0"},{"id":"bay-window-left","kind":"window","at":2.1,"width":3,"sill":2,"head":7,"split":"double_hung","wall":"main-w2"},{"id":"bay-window-right","kind":"window","at":5.9,"width":3,"sill":2,"head":7,"split":"double_hung","wall":"main-w2"},{"id":"front-door","kind":"door","at":11.6,"width":3,"sill":0,"head":7,"panels":1,"materials":{"door":{"id":"painted_trim","color":"#51443a"}},"wall":"main-w6"},{"id":"porch-window-left","kind":"window","at":17.1,"width":3,"sill":2,"head":7,"split":"double_hung","wall":"main-w6"},{"id":"porch-window-right","kind":"window","at":21.1,"width":3,"sill":2,"head":7,"split":"double_hung","wall":"main-w6"},{"id":"upper-cross-left","kind":"window","at":5,"width":3,"sill":2,"head":7,"shutters":{"style":"louvred"},"split":"double_hung","wall":"upper-w0"},{"id":"upper-cross-right","kind":"window","at":9,"width":3,"sill":2,"head":7,"shutters":{"style":"louvred"},"split":"double_hung","wall":"upper-w0"},{"id":"upper-single","kind":"window","at":9.55,"width":3,"sill":2,"head":7,"shutters":{"style":"louvred"},"split":"double_hung","wall":"upper-w2"},{"id":"upper-pair-left","kind":"window","at":17.1,"width":3,"sill":2,"head":7,"shutters":{"style":"louvred"},"split":"double_hung","wall":"upper-w2"},{"id":"upper-pair-right","kind":"window","at":21.1,"width":3,"sill":2,"head":7,"shutters":{"style":"louvred"},"split":"double_hung","wall":"upper-w2"}];
 for(const before of expected){assert.deepEqual(traced.find(o=>o.id===before.id),before);assert.ok(!b.openings.find(o=>o.id===before.id).why);}
 const added=traced.filter(o=>!expected.some(e=>e.id===o.id)&&o.id!=='left-gable-vent');
 assert.ok(added.length>=10,'side/rear windows and doors exist');
 for(const o of added){assert.equal(o.derived,'rule',o.id);assert.match(b.openings.find(e=>e.id===o.id).why,/derived.*rule/i);assert.ok(input.trace.estimates.some(e=>e.includes(o.id)&&/derived/i.test(e)),o.id+' estimate');}
 assert.ok(b.openings.some(o=>o.kind==='slider'&&o.width===6&&Math.abs(o.head-20/3)<1e-7));
 assert.equal(b.openings.filter(o=>o.id.startsWith('derived-service-')).length,1);
 const vent=b.openings.find(o=>o.id==='derived-left-gable-vent-rear');assert.ok(vent);assert.equal(vent.gable,'rear');
});
const derived=o=>/^derived-/.test(o.id);
const length=w=>Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
const endpoints=(c,o)=>{const w=c.walls.find(w=>w.id===o.wall),p=openingPoint(c,o);return [-1,1].map(sign=>p.map((v,i)=>v+sign*o.width/2*(w.to[i]-w.from[i])/length(w)));};
for(const [i,p]of variants.entries())await test('derived exterior coverage, clearances and stacking '+deltas[i],()=>{
 const c=p.buildings[0],lines={x:template.stretch.x.map(v=>T.stretchValue(v,template.stretch.x,deltas[i][0])),y:template.stretch.y.map(v=>T.stretchValue(v,template.stretch.y,deltas[i][1]))};
 for(const w of c.walls.filter(w=>w.exterior&&/^(main|upper)-/.test(w.id)&&length(w)>=6)){
  const oo=c.openings.filter(o=>o.wall===w.id);
  assert.ok(oo.length||/clearance/i.test(input.trace.derived_openings_skipped?.[w.id]||''),'opening or clearance reason on '+w.id);
  if(!oo.length){
   const original=b.walls.find(v=>v.id===w.id);
   const shortest=Math.min(...variants.map(p=>length(p.buildings[0].walls.find(v=>v.id===w.id))));
   assert.ok(shortest<7,'blank run really cannot fit front unit and corners: '+original.id);
  }
 }
 for(const o of c.openings.filter(derived)){
  assert.ok(!o.shutters,o.id+' shutters front only');
  if(!o.wall)continue;
  const w=c.walls.find(w=>w.id===o.wall),l=length(w),ends=endpoints(c,o);
  assert.ok(w.exterior,o.id+' not shared');
  const donor=b.openings.find(v=>v.id==='porch-window-left');
  if(o.kind==='window')for(const k of ['width','sill','head','split','lites','materials'])assert.deepEqual(o[k],donor[k],o.id+' front unit '+k);
  for(const porch of c.porches)for(const post of porch.columns){
   const half=post.size/2+1;
   assert.ok(Math.max(...ends.map(p=>p[0]))<=post.at[0]-half||Math.min(...ends.map(p=>p[0]))>=post.at[0]+half||Math.max(...ends.map(p=>p[1]))<=post.at[1]-half||Math.min(...ends.map(p=>p[1]))>=post.at[1]+half,o.id+' post clearance');
  }
  assert.ok(o.at-o.width/2>=2-1e-6&&o.at+o.width/2<=l-2+1e-6,o.id+' corner clearance');
  for(const [axis,k]of [['x',0],['y',1]])for(const cut of lines[axis])assert.ok(Math.max(...ends.map(p=>p[k]))<=cut-1+1e-6||Math.min(...ends.map(p=>p[k]))>=cut+1-1e-6,o.id+' stretch clearance');
  for(const other of c.openings.filter(v=>v.wall===w.id&&v.id!==o.id))assert.ok(Math.abs(o.at-other.at)>=(o.width+other.width)/2+1-1e-6,o.id+' opening gap');
  const floor=c.rooms.find(r=>r.level===w.level&&r.id===w.id.replace(/-w.*/, '-floor'))?.floor_offset_ft||0;
  const z=c.levels.find(v=>v.id===w.level).elevation+floor;
  for(let j=0;j<=12;j++){
   const at=ends[0].map((v,k)=>v+(ends[1][k]-v)*j/12);
   for(const roof of c.roof.sections){
    const r=roof.rect;if(at[0]<r[0]-1e-6||at[0]>r[2]+1e-6||at[1]<r[1]-1e-6||at[1]>r[3]+1e-6)continue;
    const h=R.heightAt([roof],...at);if(h===null)continue;
    assert.ok(h<=z+o.sill-1+1e-6||h>=z+o.head+1-1e-6,o.id+' roof contact '+roof.id);
   }
  }
  if(w.level==='main'&&!w.id.startsWith('garage'))for(const roof of c.roof.sections.filter(r=>r.porch)){
   const r=roof.rect;assert.ok(Math.max(...ends.map(p=>p[0]))<=r[0]-1+1e-6||Math.min(...ends.map(p=>p[0]))>=r[2]+1-1e-6||Math.max(...ends.map(p=>p[1]))<=r[1]-1+1e-6||Math.min(...ends.map(p=>p[1]))>=r[3]+1-1e-6,o.id+' porch clearance');
  }
 }
 for(const w of c.walls.filter(w=>w.exterior)){
  const oo=c.openings.filter(o=>o.wall===w.id&&derived(o));
  if(!w.id.startsWith('garage'))assert.ok(oo.length<=Math.max(1,Math.floor(length(w)/10)),w.id+' density');
  if(w.id.startsWith('garage')&&length(w)>=7&&!w.id.endsWith('-w0'))assert.equal(oo.filter(o=>o.kind==='window').length,1,w.id+' garage window');
 }
 // Where both storeys have derived windows on a shared plane, centres stack.
 for(const w of c.walls.filter(w=>w.level==='main'&&w.exterior&&!w.id.startsWith('garage'))){
  const up=c.walls.find(u=>u.level==='upper'&&u.exterior&&Math.abs(u.from[0]-w.from[0])<1e-6&&Math.abs(u.to[0]-w.to[0])<1e-6&&Math.abs(u.from[1]-w.from[1])<1e-6&&Math.abs(u.to[1]-w.to[1])<1e-6);
  if(up)for(const o of c.openings.filter(o=>o.wall===w.id&&derived(o)&&o.kind==='window'))assert.ok(c.openings.some(v=>v.wall===up.id&&v.kind==='window'&&Math.abs(v.at-o.at)<1e-6),o.id+' stacks');
 }
});

await test('all editor fixture coordinates move, wall openings are remeasured',()=>{
 const p=T.stretchPlan(input.editor,{x:[15],y:[12]},[4,6]),c=p.buildings[0],before=input.editor.buildings[0];
 assert.deepEqual(c.rooms[0].polygon,T.stretchPoints(before.rooms[0].polygon,{x:[15],y:[12]},[4,6]));
 assert.equal(c.openings[1].at,20);assert.deepEqual(c.roof.sections[0].rect,[-2,-3,42,33]);
 const rear=structuredClone(input.editor);rear.buildings[0].openings[1].at=30;
 assert.equal(T.stretchPlan(rear,{x:[15],y:[12]},[4,6]).buildings[0].openings[1].at,34,'reversed wall remeasures from moved start');
 assert.deepEqual(p.site,input.editor.site,'site is independent of building-local stretch');
 assert.deepEqual(c.position,before.position,'world placement stays fixed');
 const extra=structuredClone(plan),e=extra.buildings[0];
 e.fixtures=[{id:'f',rect:[-40,-18,-38,-16],level:'garage',height:2}];e.lights=[{id:'l',at:[-39,-17],level:'garage'}];e.chimneys=[{id:'c',at:[-39,-17],size_ft:[2,2]}];e.roof.sections[0].dormer_of=[-40,-18,-38,-16];
 const m=T.stretchPlan(extra,template.stretch,[4,6]).buildings[0];assert.deepEqual(m.fixtures[0].rect,[-42,-21,-40,-19]);assert.deepEqual(m.lights[0].at,[-41,-20]);assert.deepEqual(m.chimneys[0].size_ft,[2,2]);assert.deepEqual(m.roof.sections[0].dormer_of,[-42,-21,-40,-19]);
 e.roof.sections[0].support={kind:'post',at:{'0':[-39,-17]},size_ft:.5};
 assert.deepEqual(T.stretchPlan(extra,template.stretch,[4,6]).buildings[0].roof.sections[0].support.at,{'0':[-41,-20]});
 e.roof.sections[0].roof_frame={origin:[0,0],angle:.5};
 assert.throws(()=>T.stretchPlan(extra,template.stretch,[4,6]),/unsupported coordinate frame/);
});
// Inspect the real first visible face, including material-batched ownership.
// A double-sided beadboard back face must never pass as roofing from above.
function hitPart(hit){
 const ranges=hit.object.userData.snapRanges||hit.object.geometry.userData.snapRanges||[];
 return ranges.find(r=>hit.faceIndex*3>=r.start&&hit.faceIndex*3<r.start+r.count)||hit.object.userData;
}
for(const [i,p]of variants.entries())await test('continuous wrap porch roof, ceiling, hip and rear end '+deltas[i],async()=>{
 const c=p.buildings[0],po=c.porches[0],front=c.roof.sections.find(s=>s.id==='porch-front-roof'),wrap=c.roof.sections.find(s=>s.id==='porch-wrap-roof');
 const [[left,y0],[right],back,inner]=po.polygon,wallX=inner[0],wallY=po.polygon[4][1],rearY=back[1];
 const top=(s,x,y)=>R.heightAt([s],x,y),samples=[];
 // Dense coverage of both legs, including the strip on either side of y=8
 // which previously only overlapped in its overhangs.
 for(let x=left+.19;x<right;x+=.61)for(let y=y0+.17;y<rearY;y+=.59)
  if(y<wallY||x>wallX)samples.push([x,y]);
 // Analytic intersection of the two authored shed planes. Sample either side
 // and within 0.0001 ft of it from the outside eave to the wall corner.
 // As in the garage seam proof, avoid opposite Float32 rounding at an
 // exact shared vertex; the two flanking rays still bound any real gap.
 const rise=top(front,wallX,wallY)-front.plate;
 for(let j=1;j<80;j++){
  const y=y0+(wallY-y0)*j/80,x=right-(right-wallX)*j/80;
  for(const d of [-.015,.0001,.015])samples.push([x+d,y]);
 }
 // The unphotographed rear end, up to its bearing against the body wall.
 for(let x=wallX+.08;x<right-.08;x+=.19)samples.push([x,rearY-.08]);
 const out=buildTwin(p,input.kit,'high',{viewing:true});await out.ready;
 try{
  out.root.updateMatrixWorld(true);const ft=.3048,roofMeshes=[];
  // Copy the actual batched roof/ceiling ranges with their world transforms.
  // Thousands of baluster and window triangles cannot affect these overhead
  // rays; keeping them out avoids multiplying the proof's runtime by nine.
  out.root.traverse(o=>{
   if(!o.isMesh||o.layers.isEnabled(31))return;
   const ranges=o.userData.snapRanges||[{...o.userData,start:0,count:o.geometry.attributes.position.count}];
   for(const r of ranges){
    if(r.kind!=='roof'&&(r.part||r.bakePart)!=='ceiling')continue;
    const src=o.geometry.attributes.position,positions=[];
    for(let j=r.start;j<r.start+r.count;j++){const k=o.geometry.index?o.geometry.index.getX(j):j;positions.push(src.getX(k),src.getY(k),src.getZ(k));}
    const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(positions,3));
    const m=new THREE.Mesh(g,o.material);m.userData={...r};m.matrixAutoUpdate=false;m.matrixWorld.copy(o.matrixWorld);roofMeshes.push(m);
   }
  });
  const ray=(x,y,z,dir)=>new THREE.Raycaster(new THREE.Vector3(x*ft,(c.base+z)*ft,-y*ft),new THREE.Vector3(0,dir,0),0,8*ft)
   .intersectObjects(roofMeshes,false);
  const check=(x,y)=>{
   const f=top(front,x,y),w=top(wrap,x,y),expected=y<=wallY&&x>=wallX?Math.min(f??Infinity,w??Infinity):(y<=wallY?f:w);
   assert.ok(Number.isFinite(expected),'authored roof covers deck '+[x,y]);
   const above=ray(x,y,expected+1,-1)[0];assert.ok(above,'roof hit '+[x,y]);
   const part=hitPart(above);
   assert.equal(above.object.material.name,'roof','roofing above deck '+[x,y]+' '+JSON.stringify(part));
   assert.ok(above.face.normal.clone().transformDirection(above.object.matrixWorld).y>.9,'shingles face upward');
   assert.ok(Math.abs(above.point.y/ft-c.base-expected)<.035,'continuous hip height '+[x,y]);
   // Perimeter framing sits below this continuous ceiling.
   const below=ray(x,y,6,1).find(h=>(hitPart(h).part||hitPart(h).bakePart)==='ceiling');assert.ok(below,'ceiling hit '+[x,y]);
   const under=hitPart(below);
   assert.equal(under.part||under.bakePart,'ceiling','ceiling below deck '+[x,y]+' '+JSON.stringify(under));
   assert.ok(below.face.normal.clone().transformDirection(below.object.matrixWorld).y<-.9,'ceiling faces downward');
   assert.ok(below.point.y<above.point.y,'ceiling is below shingles');
  };
  for(const point of samples)check(...point);
  assert.ok(Math.abs(top(wrap,wallX,wallY)-front.plate-rise)<1e-6,'hip planes meet at the inside wall corner');
  for(let x=wallX+.4;x<right-.4;x+=.37){
   const underside=ray(x,rearY-.08,6,1).find(h=>(hitPart(h).part||hitPart(h).bakePart)==='ceiling').point.y/ft-c.base;
   for(let z=underside+.1;z<top(wrap,x,rearY)-.3;z+=.2){
    const hits=new THREE.Raycaster(new THREE.Vector3(x*ft,(c.base+z)*ft,-(rearY+.8)*ft),new THREE.Vector3(0,0,1),0,1.2*ft)
     .intersectObject(out.root,true).filter(h=>!h.object.layers.isEnabled(31));
    assert.ok(hits.length,'rear rake closed from ceiling to roof at '+[x,z]);
   }
  }
  // Compare the actual shingle edges along both outward eaves. Avoid fascia
  // thickness by probing 0.08 ft inward from the roof perimeter.
  const a=R.roofBounds(front),z=R.roofBounds(wrap),eaves=[];
  for(let x=left+.3;x<right-.1;x+=.7)eaves.push([x,a[1]+.08]);
  for(let y=y0+.3;y<rearY-.1;y+=.4)eaves.push([z[2]-.08,y]);
  const heights=eaves.map(([x,y])=>{const h=ray(x,y,front.plate+1,-1)[0];assert.ok(h,'eave hit');assert.equal(h.object.material.name,'roof','shingle eave');return h.point.y/ft;});
  assert.ok(Math.max(...heights)-Math.min(...heights)<.01,'one eave height around both legs');
  for(const m of roofMeshes)m.geometry.dispose();
 }finally{disposeBuiltTwin(out);}
});
for(const [i,p]of variants.entries())await test('ordinary buildTwin '+deltas[i],async()=>{
 const t=buildTwin(p,input.kit,'high',{viewing:true});await t.ready;
 try{
  assert.deepEqual(t.notes||[],[]);const parts=[];t.root.traverse(o=>{if(o.isMesh)parts.push(o.userData,...(o.geometry.userData.snapRanges||[]),...(o.userData.snapRanges||[]));});
  const owns=id=>parts.some(d=>d.pieceId===id);
  for(const id of ['garage-single','garage-double','body-cross','bay-pent','front-porch'])assert.ok(owns(id),'built '+id);
  for(const f of p.buildings[0].fixtures)assert.ok(owns(f.id),'built '+f.id);
  assert.deepEqual(p.buildings[0].openings.filter(o=>o.kind==='garage').map(o=>o.width).sort((a,b)=>a-b),[9,16]);
  for(const o of p.buildings[0].openings.filter(o=>o.shutters))assert.ok(parts.some(d=>d.pieceId===o.id&&String(d.part||d.bakePart).includes('shutter')),'built shutters '+o.id);
  assert.equal(p.buildings[0].openings.filter(o=>o.shutters).length,5);
  assert.ok(parts.some(d=>String(d.part||d.kind).includes('stair')),'built porch stair');
  for(let j=0;j<4;j++)assert.ok(owns('post:front-porch:'+j),'built porch column '+j);
  assert.ok(parts.some(d=>d.part==='porch-sides-lower'||d.bakePart==='porch-sides-lower'),'built real pickets');
  assert.ok(!parts.some(d=>d.ghost),'no invalid-host blue ghost boxes');
  assert.ok(!parts.some(d=>d.part==='porch-sides-screen'||d.bakePart==='porch-sides-screen'),'no screen panels');
  // Below the raised body floor the shared partition's solid end closes the
  // seam. It is intentionally classified as interior by the exterior baker,
  // so prove this grade-to-plate closure against the actual rendered house.
  t.root.updateMatrixWorld(true);
  const front=p.buildings[0].walls.find(w=>w.id==='garage-w0'),ft=.3048;
  for(const offset of [-.2,-.05,0,.05,.2])for(let z=.2;z<8.8;z+=.2){
   const ray=new THREE.Raycaster(new THREE.Vector3((front.to[0]+offset)*ft,z*ft,-(front.to[1]-1)*ft),new THREE.Vector3(0,0,-1),0,1.5*ft);
   assert.ok(ray.intersectObject(t.root,true).some(h=>!h.object.layers.isEnabled(31)),'rendered garage/body seam closed at '+offset+','+z);
  }
 }finally{disposeBuiltTwin(t);}
});
for(const [i,p]of variants.entries())await test('existing neighbourhood source bake quality and garage junction '+deltas[i],async()=>{
 const bake=await bakeType(p,input.kit,'high');
 try{
  // extractExterior stores world coordinates. The shared gate's sample plan
  // assumes base=0, so express its height references in that same frame.
  const world=structuredClone(p),body=world.buildings[0],base=body.base;
  for(const l of body.levels)l.elevation+=base;
  for(const s of body.roof.sections)s.plate+=base;
  body.base=0;
  const errors=[];for(const check of [()=>quality(bake,'template'),()=>continuity(bake.source,world,'template'),()=>roofContinuity(bake.source,world,'template')])try{check();}catch(e){errors.push(e.message);}
  // The shared gates sample every exterior wall and joined roof. Add dense
  // rays either side of the front seam so their regular grids cannot miss a
  // narrow gap between the garage jamb and the raised body wall. Match the
  // shared gate's floor-to-plate range; the full build above also checks the
  // below-floor solid partition cap which the exterior filter omits.
  const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide});
  try{
   const meshes=Object.values(bake.source).filter(g=>['cladding','walls','trim','foundation'].includes(g.userData.slot.slot)).map(g=>new THREE.Mesh(g,material));
   const front=body.walls.find(w=>w.id==='garage-w0'),ft=.3048;
   // Merged Float32 surfaces can round the exact shared vertex to opposite
   // sides. Probe 0.0001 ft beside it; the full build also probes exact zero.
   for(const offset of [-.2,-.05,.0001,.05,.2])for(let z=body.levels.find(l=>l.id==='main').elevation+.001;z<8.8;z+=.2){
    const ray=new THREE.Raycaster(new THREE.Vector3((front.to[0]+offset)*ft,z*ft,-(front.to[1]-1)*ft),new THREE.Vector3(0,0,-1),0,1.5*ft);
    assert.ok(ray.intersectObjects(meshes,false).length,'garage/body front seam closed at '+offset+','+z);
   }
   const roofs=Object.values(bake.source).filter(g=>g.userData.slot.slot==='roof').map(g=>new THREE.Mesh(g,material));
   const sections=R.tuckedSections(R.mitredSections(R.joinedSections(body.roof.sections)),body.levels,body.roof.sections);
   const garage=body.roof.sections.find(s=>s.id==='garage-double-roof');
   for(const offset of [-.2,-.05,0,.05,.2])for(let j=1;j<40;j++){
    const x=front.to[0]+offset,y=garage.rect[1]+(garage.rect[3]-garage.rect[1])*j/40,h=R.heightAt(sections,x,y);
    assert.notEqual(h,null,'roof envelope reaches garage/body junction');
    const hits=new THREE.Raycaster(new THREE.Vector3(x*ft,(h+2)*ft,-y*ft),new THREE.Vector3(0,-1,0),0,4*ft).intersectObjects(roofs,false);
    assert.ok(hits.length,'garage/body roof seam closed at '+x+','+y);
    assert.ok(Math.abs(hits[0].point.y/ft-h)<.4,'garage/body roof follows joined envelope');
   }
  }finally{material.dispose();}
  const ranges=Object.values(bake.source).flatMap(g=>g.userData.partRanges||[]);
  console.log('BAKE_DETAIL',JSON.stringify({delta:deltas[i],triangles:Object.values(bake.source).reduce((n,g)=>n+tri(g),0),stats:bake.stats,fixtureParts:ranges.filter(r=>r.kind==='fixture').length,errors}));
  assert.deepEqual(errors,[]);
 }finally{bake.dispose();}
});
for(const [i,p]of input.captures.entries())await test('real upload/flatten porch geometry '+i,async()=>{
 const out=buildTwin(p,input.kit,'high',{viewing:true});await out.ready;
 try {
  const sideMeshes=(out.pieces.get('house:front-porch')||[]).filter(o=>o.isMesh&&
   (o.userData.bakePart==='porch-sides-lower'||o.userData.snapRanges?.some(r=>r.pieceId==='front-porch'&&r.bakePart==='porch-sides-lower'&&r.count>0)));
  assert.ok(sideMeshes.length,'picket geometry survives the actual upload path');
  for(const o of sideMeshes){assert.equal(o.material.color.getHexString(),'f5f4ed');assert.equal(o.material.transparent,false);}
  out.root.traverse(o=>{if(o.isMesh)assert.ok(!o.userData.ghost,'no blue ghost fixture panels in viewer');});
  assert.equal(p.buildings[0].porches[0].level,'main');
 }finally{disposeBuiltTwin(out);}
});
for(const [i,p]of input.captures.entries())await test('uploaded catalogue finishes and closed raised foundations '+i,async()=>{
 const out=buildTwin(p,input.kit,'high',{viewing:true});await out.ready;
 try {
  out.root.updateMatrixWorld(true);
  const rows=[];out.root.traverse(o=>{if(o.isMesh&&!Array.isArray(o.material))for(const r of o.userData.snapRanges||[o.userData])if(r.count!==0)rows.push({o,r});});
  const finish=(id,asset,color)=>assert.ok(rows.some(({o,r})=>r.pieceId===id&&o.material.userData.bakeMaterialId===asset&&o.material.color.getHexString()===color),id+' carries '+asset);
  finish('upper-w2','lap_siding_cedar','e1dcb8');finish('body-main','architectural_shingle','34363a');
  finish('garage-w0','brick_red','ffffff');finish('upper-cross-left','painted_trim','f5f4ed');
  const c=p.buildings[0],main=c.levels.find(l=>l.id==='main');
  close(c.base+main.elevation,3.25);assert.equal(c.foundation.mode,'fixed');
  assert.equal(c.foundation.materials.slab.id,'brick_red');
  assert.equal(c.porches[0].foundation.type,'solid');
  assert.equal(c.porches[0].foundation.materials.solid.id,'brick_red');
  // Real rays prove the stem under the bay/body and the porch closure reach
  // grade. The garage threshold stays at grade instead of gaining a plinth.
  const FT=.3048,ray=(x,y,z)=>new THREE.Raycaster(new THREE.Vector3(x*FT,z*FT,-y*FT),new THREE.Vector3(0,0,-1)).intersectObject(out.root,true).filter(h=>!h.object.layers.isEnabled(31));
  const worldX=x=>T.stretchValue(x-38.2,template.stretch.x,[0,-.2,.2][i]*template.frontage_ft);
  for(const [x,y,z]of [[38,-30,1.5],[44.5,-30,1.5],[73,-30,1.5]]){
   const hit=ray(worldX(x),y,z)[0];assert.ok(hit,'closed foundation at '+x);assert.equal(hit.object.material.userData.bakeMaterialId,'brick_red');
  }
  for(const x of [6,25]){
   const down=new THREE.Raycaster(new THREE.Vector3(worldX(x)*FT,2*FT,12*FT),new THREE.Vector3(0,-1,0));
   const hit=down.intersectObject(out.root,true).find(h=>!h.object.layers.isEnabled(31));
   assert.ok(hit,'garage floor exists');assert.ok(Math.abs(hit.point.y/FT)<.05,'garage slab stays at grade');
  }
  const door=c.openings.find(o=>o.id==='front-door'),at=openingPoint(c,door);
  assert.equal(door.kind,'door');assert.equal(door.panels,1);assert.ok(!door.model);
  const leaf=ray(at[0],at[1]-1,6.5).find(h=>h.object.material.name==='door');
  assert.ok(leaf,'ordinary opaque panel leaf fills the front opening');assert.equal(leaf.object.material.transparent,false);
  assert.equal(leaf.object.material.color.getHexString(),'51443a');
  const roof=c.roof.sections.find(s=>s.id==='bay-pent'),upper=c.levels.find(l=>l.id==='upper');
  assert.ok(R.heightAt([roof],(roof.rect[0]+roof.rect[2])/2,roof.rect[3])>=upper.elevation,'pent meets upper wall');
  const upperOpenings=c.openings.filter(o=>o.wall==='upper-w2');
  const single=upperOpenings.find(o=>o.id==='upper-single'),pair=upperOpenings.find(o=>o.id==='upper-pair-left');
  assert.ok(pair.at-single.at-3-2*(1.5+.33)>.8,'wall gap between full-width shutters');
  for(const before of variants[i].buildings[0].openings.filter(derived)){
   const after=c.openings.find(o=>o.id===before.id);assert.ok(after,before.id+' survives upload');
   for(const key of ['width','sill','head','kind','why'])assert.deepEqual(after[key],before[key]);
   if(before.wall){
    // The connected model splits main-w7 at the porch return and remaps its
    // openings onto main-w7~2. Compare their real positions, not carrier ids.
    const a=openingPoint(variants[i].buildings[0],before),d=openingPoint(c,after);
    a.forEach((v,k)=>close(v,d[k]));
   }
   assert.ok(rows.some(({r})=>r.pieceId===before.id),before.id+' builds actual uploaded geometry');
  }
 }finally{disposeBuiltTwin(out);}
});

await test('offline opening cost against the same house without derived records',async()=>{
 const baseline=structuredClone(plan);baseline.buildings[0].openings=baseline.buildings[0].openings.filter(o=>!derived(o));
 const metrics=[];
 for(const p of [baseline,plan]){
  const bake=await bakeType(p,input.kit,'high');
  try{metrics.push({sourceDraws:Object.keys(bake.source).length,triangles:Object.values(bake.source).reduce((n,g)=>n+tri(g),0)});}finally{bake.dispose();}
 }
 console.log('OPENING_COST '+JSON.stringify({before:metrics[0],after:metrics[1],drawChange:metrics[1].sourceDraws-metrics[0].sourceDraws,triangleChange:metrics[1].triangles-metrics[0].triangles}));
});

await test('uploaded catalogue texture maps attach to the correct surfaces',async()=>{
 const requested=[];
 globalThis.window={chfBase:'/'};
 const load=THREE.TextureLoader.prototype.load;
 THREE.TextureLoader.prototype.load=function(url,done){
  requested.push(url);const texture=new THREE.Texture({width:16,height:16});texture.name=url;
  queueMicrotask(()=>done(texture));return texture;
 };
 const kit={...input.kit,manifest:input.catalogue};
 const out=buildTwin(input.captures[0],kit,'high',{viewing:true});
 try{
  await out.ready;
  await Promise.all([...out.materials.values()].map(m=>m.userData.ready));
  const surfaces=[];out.root.traverse(o=>{if(o.isMesh&&!Array.isArray(o.material))surfaces.push(o);});
  for(const [id,asset]of [['upper-w2','lap_siding_cedar'],['body-main','architectural_shingle'],['garage-w0','brick_red']]){
   const o=surfaces.find(o=>(o.userData.snapRanges||[o.userData]).some(r=>r.pieceId===id)&&o.material.userData.bakeMaterialId===asset);
   assert.ok(o,id+' surface exists');assert.ok(o.material.map,asset+' diffuse map attached');
   assert.ok(o.material.normalMap,asset+' normal map attached');
   assert.ok(o.material.map.name.includes('/'+asset+'/'),asset+' uses its own catalogue URL');
   assert.ok(!o.material.userData.assetFailed);
  }
  assert.ok(requested.some(url=>url.includes('/architectural_shingle/architectural_shingle_diff_')));
 }finally{disposeBuiltTwin(out);THREE.TextureLoader.prototype.load=load;delete globalThis.window;}
});
console.log(`${count} proof checks passed; ${failures.length} failed`);
console.log('STRETCHED_PLANS '+JSON.stringify(variants));
if(failures.length)process.exitCode=1;
"""


def main():
    template = json.loads(TEMPLATE.read_text(encoding='utf-8'))
    normalized, notes = normalize(template['plan'])
    assert not notes, notes
    assert normalized == template['plan'], 'authored plan must already be normalized'
    assert normalize(normalized) == (normalized, [])
    print('ok Python normalize preserves every record and id')
    with tempfile.TemporaryDirectory(prefix='chauffeur_template_proof_') as scratch:
        generated = Path(scratch) / 'template.json'
        for path in (ROOT / 'tests/fixtures').glob('neighbourhood_template_suburban_1990s_a*.house.json'):
            (Path(scratch) / path.name).write_bytes(path.read_bytes())
        subprocess.run([sys.executable, str(ROOT / 'tools/neighbourhood_template.py'),
                        str(TEMPLATE.with_suffix('.trace.json')), str(generated),
                        '--house-exports', scratch], check=True)
        assert json.loads(generated.read_text(encoding='utf-8')) == template
        for path in Path(scratch).glob('*.house.json'):
            assert json.loads(path.read_text(encoding='utf-8')) == json.loads(
                (ROOT / 'tests/fixtures' / path.name).read_text(encoding='utf-8'))
    print('ok offline helper reproduces the committed template')
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    manifest = json.loads((ROOT / 'twin_library/manifest.json').read_text(encoding='utf-8'))
    kit['manifest'] = {k: {**v, 'files': {}} for k, v in manifest.items()}
    editor = json.loads((ROOT / 'tests/fixtures/twin_edit_house.plan.json').read_text(encoding='utf-8'))
    from services import twin_house_saves, twin_store
    from services.twin_model_bridge import flatten
    captures = []
    with tempfile.TemporaryDirectory(prefix='chauffeur_template_upload_') as scratch, patch.object(twin_store, 'DATA_DIR', scratch):
        for suffix in ('', '_s080', '_s120'):
            data = (ROOT / f'tests/fixtures/neighbourhood_template_suburban_1990s_a{suffix}.house.json').read_bytes()
            saved = twin_house_saves.upload(data, None)
            assert not saved['notes'], saved['notes']
            document = twin_house_saves.download(saved['save']['id'])
            captures.append(flatten(document['model']))
    code, output = run_node(DRIVER, dict(root=ROOT.as_posix(), template=template, kit=kit, catalogue=manifest,
                                       editor=editor, captures=captures, trace=json.loads(TEMPLATE.with_suffix('.trace.json').read_text(encoding='utf-8'))), timeout=240)
    for line in output.splitlines():
        if not line.startswith('STRETCHED_PLANS '):
            print(line)
    if code is None:
        raise RuntimeError('Node is required for this proof')
    plans = json.loads(next(line.removeprefix('STRETCHED_PLANS ') for line in output.splitlines() if line.startswith('STRETCHED_PLANS ')))
    for plan in plans:
        normalized, notes = normalize(plan)
        assert not notes, notes
        assert normalized == plan
    from services.twin_house_saves import _normalize
    for suffix, plan in [('', plans[0]), ('_s080', plans[1]), ('_s120', plans[2])]:
        path = ROOT / f'tests/fixtures/neighbourhood_template_suburban_1990s_a{suffix}.house.json'
        document = json.loads(path.read_text(encoding='utf-8'))
        assert document['model'] == plan
        _normalize(document)  # Same pure validator used by house_capture upload.
    print('ok 9 stretched plans normalize and 3 house exports pass upload validation')
    return code


if __name__ == '__main__':
    sys.exit(main())
