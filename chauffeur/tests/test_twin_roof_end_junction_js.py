"""Real generator probes for lower roofs meeting a higher gable end."""
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const G=await import(file('static/twin/twin_generator.js'));
const R=await import(file('static/twin/twin_roof.js'));
const P=await import(file('tests/twin_through_roof_probe.mjs'));
const {createHash}=await import('node:crypto');
const build=async b=>{const out=G.buildTwin({buildings:[b],site:{},materials:{}},{materials:{}},'low',{viewing:true});await out.ready;return out;};
const signature=rows=>rows.map(r=>JSON.stringify([r.material,r.bakePart||'',r.tri])).sort();
// Intersect a horizontal ray with each vertical siding triangle. Test actual
// rendered triangles, including the gable domains, rather than roof equations.
function covered(rows,axis,line,u,z){
 const along=1-axis;
 return rows.some(({tri})=>{
  if(tri.some(p=>Math.abs(p[axis]-line)>1e-4))return false;
  const [a,b,c]=tri.map(p=>[p[along],p[2]]);
  const det=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1]);
  if(Math.abs(det)<1e-10)return false;
  const s=((b[1]-c[1])*(u-c[0])+(c[0]-b[0])*(z-c[1]))/det;
  const t=((c[1]-a[1])*(u-c[0])+(a[0]-c[0])*(z-c[1]))/det;
  return s>=-1e-6&&t>=-1e-6&&s+t<=1+1e-6;
 });
}
function roofHit(rows,x,y,z){
 return rows.some(({tri:[a,b,c]})=>{
  const det=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1]);
  if(Math.abs(det)<1e-10)return false;
  const u=((b[1]-c[1])*(x-c[0])+(c[0]-b[0])*(y-c[1]))/det;
  const v=((c[1]-a[1])*(x-c[0])+(a[0]-c[0])*(y-c[1]))/det;
  return u>=-1e-6&&v>=-1e-6&&u+v<=1+1e-6&&Math.abs(u*a[2]+v*b[2]+(1-u-v)*c[2]-z)<.002;
 });
}
let failures=[];
for(const fixture of P.endJunctionFixtures())for(const variant of ['base','upper-y']){
 const b=structuredClone(fixture),offset=variant==='upper-y'?11:0;
 if(offset){
  b.id+='-upper-y';
  const swap=p=>[p[1],p[0]];
  b.levels[0].elevation+=offset;b.levels[0].outline=b.levels[0].outline.map(swap);
  b.levels.unshift({id:'ground',elevation:0,ceiling:10,outline:b.levels[0].outline});
  for(const w of b.walls){w.from=swap(w.from);w.to=swap(w.to);}
  for(const s of b.roof.sections){s.rect=[s.rect[1],s.rect[0],s.rect[3],s.rect[2]];s.ridge='y';s.low_side=s.low_side?'y1':undefined;s.plate+=offset;}
 }
 const solo=structuredClone(b);solo.roof.sections.pop();
 const alone=await build(solo),hash=createHash('sha256').update(JSON.stringify(signature(P.triangles(alone,solo).filter(r=>r.pieceId==='main')))).digest('hex');
 console.log('standalone',b.id,hash);
 if(!offset)assert.equal(hash,'d7fae832f9af78b1f472b670903b3ff08c2b9d099c8647fb239b968adc2df4be','standalone roof positions and trim are byte-identical to starting head');
 assert.equal(P.pieceBuffers(alone,solo,'main','roof'),offset?
  'cbf73cab43b90d3b4b3454e90ee12fda70053843aea553214785863bc1014e9c':
  'd85e521427be8605e80e743d08037720006b2bf09e3bf4ff62db849969a2be07',
  'all standalone roof position, normal and UV bytes match starting head');
 const out=await build(b),rows=P.triangles(out,b).map(r=>({...r,tri:r.tri.map(p=>offset?[p[1],p[0],p[2]-offset]:p)}));
 const low=fixture.roof.sections[1],high=fixture.roof.sections[0];
 const check=(ok,message)=>{if(!ok)failures.push(b.id+': '+message);};
 // Sample triangle interiors as well as edges so a long crossing triangle
 // cannot hide a buried rake tip between its vertices.
 let buried=0;
 for(const row of rows.filter(r=>r.pieceId==='main'&&['roof','fascia','soffit','trim','porch_ceiling'].includes(r.material))){
  for(let i=0;i<=8;i++)for(let j=0;j<=8-i;j++){
   const p=[0,1,2].map(k=>row.tri[0][k]+i/8*(row.tri[1][k]-row.tri[0][k])+j/8*(row.tri[2][k]-row.tri[0][k]));
   if(p[0]<=31.0001)continue;
   const top=R.sectionHeight(low,p[0],p[1]);
   if(top!==null&&p[2]<top-.002)buried++;
  }
 }
 check(buried===0,'buried rake/overhang samples: '+buried);
 const lowerSkin=rows.filter(r=>r.pieceId==='lower'&&r.material==='roof');let notches=0;
 for(let x=31.03;x<32.5;x+=.21)for(let y=.07;y<20;y+=.19)
  if(!roofHit(lowerSkin,x,y,R.sectionHeight(low,x,y)))notches++;
 check(notches===0,'lower skin V-notch ray misses: '+notches);
 const siding=rows.filter(r=>r.material==='siding');
 let gaps=0,contact=0;
 for(let y=.07;y<20;y+=.19){
  const top=R.sectionHeight(low,31,y),ceiling=R.sectionHeight(high,31,y);
  if(ceiling<=top+.05)continue;
  contact++;
  for(const dz of [.025,.08,.2])if(top+dz<ceiling-.08&&!covered(siding,0,31,y,top+dz))gaps++;
 }
 check(contact>10&&gaps===0,'gable contact sky gaps: '+gaps);
 let open=0,ends=0;
 if(low.kind==='shed')for(const y of [0,20])for(let x=31.07;x<39.9;x+=.19){
  const top=R.sectionHeight(low,x,y);
  if(top<=10.08)continue;ends++;
  if(!covered(siding,1,y,x,10+(top-10)*.5))open++;
 }
 if(low.kind==='gable')for(let y=.07;y<20;y+=.19){
  const top=R.sectionHeight(low,40,y);if(top<=10.08)continue;ends++;
  if(!covered(siding,0,40,y,10+(top-10)*.5))open++;
 }
 check(low.kind==='hip'||ends>10&&open===0,'lower end triangle open: '+open);
 const hits=P.throughRoofHits(out,b);check(hits.length===0,'through roof hits: '+hits.length+' '+JSON.stringify(hits.slice(0,1)));
 console.log(JSON.stringify({fixture:b.id,buried,notches,gaps,open,hits:hits.length,...P.cost(out,0)}));
 const next=structuredClone(b);next.roof.sections[1].pitch=4;
 const {structurePatch}=await import(file('static/twin/structure_patch.js'));
 const scope=structurePatch(b,next);
 assert.ok(scope&&!scope.fallback,'lower roof edit has a scoped path');
 assert.ok(scope.roofs.has('main')&&scope.roofs.has('lower'),'both junction partners are rebuilt');
 const patch=G.buildStructurePatch({buildings:[next],site:{},materials:{}},next,scope,{materials:{}},'low',{viewing:true});await patch.ready;
 const cold=await build(next);
 for(const id of scope.owners){
  assert.deepEqual(P.pieceTriangleBuffers(patch,next,id),P.pieceTriangleBuffers(cold,next,id),'patch position/normal/UV buffers equal full build for '+id);
 }
}
assert.deepEqual(failures,[]);
// Bearing lines can coincide while the lower overhang crosses both gable
// ends. Exercise actual shell/trim/soffit buffers, also in rotated roof frames.
const {roofPoint}=await import(file('static/twin/roof_supports.js'));
for(const angle of [0,.31]){
 const b=P.overhangJunctionFixture();
 if(angle){
  const frame={angle,origin:[0,0]};
  for(const s of b.roof.sections)s.roof_frame=frame;
  const turn=p=>roofPoint({roof_frame:frame},p);
  b.levels[0].outline=b.levels[0].outline.map(turn);
  for(const w of b.walls){w.from=turn(w.from);w.to=turn(w.to);}
 }
 const out=await build(b),ss=out.roofSurfaces.get(b.id).sections;
 const main=ss.find(s=>s.id==='main'),lower=ss.find(s=>s.id==='lower');
 const contactFaces=R.gableRakeClipFaces(main,[lower]).length;
 const buried=P.buriedRakeTriangles(out,b,'main','lower',true);
 console.log(JSON.stringify({fixture:b.id,angle,contactFaces,...buried}));
 failures.push(...(contactFaces?[]:['overhang-only contact rejected']),...(buried.triangles?['buried main rake/trim/soffit triangles: '+buried.triangles]:[]));
 assert.equal(P.throughRoofHits(out,b).length,0,'overhang junction keeps through-roof invariant');
 const rows=P.triangles(out,b).map(r=>({...r,tri:r.tri.map(p=>roofPoint(main,p,true))}));
 const skin=rows.filter(r=>r.pieceId==='lower'&&r.material==='roof'),siding=rows.filter(r=>r.material==='siding');
 for(let x=28.05;x<36.95;x+=.23){
  const top=R.sectionHeight({...lower,roof_frame:null},x,0);
  for(const y of [0,18])assert.ok(covered(siding,1,y,x,9+(top-9)*.5),'lower shed end triangle stays closed');
  for(const y of [-.8,18.8])assert.ok(roofHit(skin,x,y,top),'lower roof stays continuous beyond main eave');
 }
 const next=structuredClone(b);next.roof.sections[1].pitch=4;
 const {structurePatch}=await import(file('static/twin/structure_patch.js'));
 const scope=structurePatch(b,next);
 const patch=G.buildStructurePatch({buildings:[next],site:{},materials:{}},next,scope,{materials:{}},'low',{viewing:true});await patch.ready;
 const cold=await build(next);
 for(const id of scope.owners)assert.deepEqual(P.pieceTriangleBuffers(patch,next,id),P.pieceTriangleBuffers(cold,next,id),'overhang patch matches full build');
}
assert.deepEqual(failures,[]);
// Camera probes catch geometry seen through the cut, rather than only
// triangles whose plan projection lies in an outside strip.
for(const angle of [0,.31]){
 const b=P.visibilityJunctionFixture();
 if(angle){const frame={angle,origin:[0,0]};
  for(const s of b.roof.sections)s.roof_frame=frame;
  const turn=p=>roofPoint({roof_frame:frame},p);
  b.levels[0].outline=b.levels[0].outline.map(turn);
  for(const w of b.walls){w.from=turn(w.from);w.to=turn(w.to);}
 }
 const out=await build(b),views=P.junctionVisibility(out,b,'main','lower',{resolution:90});
 console.log(JSON.stringify({fixture:b.id,angle,views}));
 for(const [side,v] of views.entries()){
  if(v.buried)failures.push(`visible main soffit/trim below porch top, side ${side}: ${v.buried}`);
  if(v.gaps)failures.push(`open slab cut / sky rays, side ${side}: ${v.gaps}`);
  assert.ok(v.solid>1000&&v.closureRays>10,'camera and closure probes exercise drawn junction');
 }
 // A fascia band must taper to the porch plane, including the last inches
 // before the two top surfaces meet. A pre-shortened top edge leaves a step.
 const ss=out.roofSurfaces.get(b.id).sections,main=ss.find(s=>s.id==='main'),lower=ss.find(s=>s.id==='lower');
 const rows=P.drawnTriangles(out,b).filter(r=>r.pieceId==='main'&&r.material==='trim')
  .map(r=>({...r,tri:r.tri.map(p=>{const q=roofPoint(main,p,true);return [q[0],q[1],p[2]];})}));
 const mp=R.planes({...main,roof_frame:null}).find(p=>p.side==='x1'),lp=R.planes({...lower,roof_frame:null})[0];
 const meet=(lp[2]-mp[2])/(mp[0]-lp[0]);let steps=0,shortened=0;
 for(const end of [-2,20]){
  const points=[-.04,-.2].map(clearance=>{const x=meet-clearance/(lp[0]-mp[0]);return roofPoint(main,[x,end,mp[0]*x+mp[2]]);});
  const runs=G.fasciaEdgeRuns(main,...points,1,end<0?-1:1,[{...lower}],R.gableRakeClipFaces(main,[lower]));
  if(runs.length!==1||runs[0].some((p,j)=>p.some((v,k)=>Math.abs(v-points[j][k])>1e-6)))shortened++;
 }
 if(shortened)failures.push('fascia top pre-shortened before sloped cut: '+shortened);
 console.log(JSON.stringify({fixture:b.id,angle,preShortenedFasciaRuns:shortened}));
 for(const end of [-2.01,20.01])for(const clearance of [.04,.1,.2]){
  const x=meet-clearance/(lp[0]-mp[0]),z=lp[0]*x+lp[2]+.015;
  if(!covered(rows,1,end,x,z))steps++;
 }
 console.log(JSON.stringify({fixture:b.id,angle,fasciaStepMisses:steps}));
 if(steps)failures.push('square-cut fascia step misses: '+steps);
 assert.equal(P.throughRoofHits(out,b).length,0,'visible junction preserves through-roof rule');
 const next=structuredClone(b);next.roof.sections[1].pitch=4;
 const {structurePatch}=await import(file('static/twin/structure_patch.js'));
 const scope=structurePatch(b,next);
 const patch=G.buildStructurePatch({buildings:[next],site:{},materials:{}},next,scope,{materials:{}},'low',{viewing:true});await patch.ready;
 const cold=await build(next);
 for(const id of scope.owners)assert.deepEqual(P.pieceTriangleBuffers(patch,next,id),P.pieceTriangleBuffers(cold,next,id),'visible junction patch matches full build');
}
assert.deepEqual(failures,[]);

"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=180)
    print(output)
    raise SystemExit(code)
