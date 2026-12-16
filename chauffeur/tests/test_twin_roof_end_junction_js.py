"""Real generator probes for lower roofs meeting a higher gable end."""
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
// Count actual clipper executions on each geometry, including deferred shell
// stitching; a source needle cannot establish that the path was exercised.
registerHooks({load(url,ctx,next){
 const loaded=next(url,ctx);
 if(url.endsWith('/twin_generator.js'))return {...loaded,source:loaded.source.toString().replace(
  'function clipRoofGeometry(geometry, covers, options) {',
  `function clipRoofGeometry(geometry, covers, options) {
   if(options?.faces?.length&&options.tuck===0&&Object.keys(options).every(k=>['faces','tuck'].includes(k))){
    globalThis.__rakeClipCounts??=new WeakMap();
    const n=(globalThis.__rakeClipCounts.get(geometry)||0)+1;
    globalThis.__rakeClipCounts.set(geometry,n);globalThis.__rakeClipCalls=(globalThis.__rakeClipCalls||0)+1;
    if(n>1)globalThis.__duplicateRakeClips=(globalThis.__duplicateRakeClips||0)+1;
   }`)};
 return loaded;
}});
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
// A genuinely lower perpendicular gable can meet an end wall too. Its
// ridge remains outside the higher bearing area; unlike a T-valley wing.
{
 const b=P.endJunctionFixtures()[1];b.roof.sections[1].ridge='y';
 const out=await build(b);
 assert.equal(P.buriedRakeTriangles(out,b,'main','lower').triangles,0,'lower perpendicular gable has no buried main rake');
 assert.equal(P.throughRoofHits(out,b).length,0,'lower perpendicular gable preserves through-roof rule');
}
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

// Wall nodes have two buildingId ancestors; the innermost one carries the
// world transform. Compare the actual drawn wall vertices after a house move.
{
 const b=P.overhangJunctionFixture();
 for(const w of b.walls){const a=w.from,c=w.to,len=Math.hypot(c[0]-a[0],c[1]-a[1]),n=[-(c[1]-a[1])/len*.25,(c[0]-a[0])/len*.25];
  w.footprint=[a.map((v,k)=>v+n[k]),c.map((v,k)=>v+n[k]),c.map((v,k)=>v-n[k]),a.map((v,k)=>v-n[k])];}
 b.roof.sections[1].gable_ends={y0:'closed',y1:'closed'};
 const flat=await build(b);
 const moved=structuredClone(b);moved.position=[73,-41];moved.rotation=270;
 const transformed=await build(moved);
 const walls=(out,b)=>P.drawnTriangles(out,b).filter(r=>r.kind==='wall').map(r=>
  [r.pieceId,r.material,r.tri.map(p=>p.map(v=>Math.round(v*1e5)/1e5))]);
 assert.ok(walls(flat,b).length>10,'transformed fixture includes drawn walls');
 assert.deepEqual(walls(transformed,moved),walls(flat,b),'drawn walls retain building-local vertices after translation and 270 degree rotation');
 for(const out of [flat,transformed]){assert.equal(P.throughRoofHits(out,b).length,0,'closed centred junction preserves through-roof rule');}
 for(const out of [flat,transformed])for(const v of P.junctionVisibility(out,b,'main','lower'))
  assert.equal(v.gaps,0,'gable wall closes below the shed top in the transformed fixture');
}
// Cap generation uses precomputed contacts and only surviving upper faces.
{
 const b=P.visibilityJunctionFixture(),[main,lower]=b.roof.sections;
 const faces=R.gableRakeClipFaces(main,[main,lower],R.sectionFaces,true);
 assert.ok(faces.length,'cap test exercises a contact');
 assert.equal(R.gableRakeCaps(main,[lower],.25,()=>{throw Error('redundant contact/face computation');},[]).length,0,
  'empty precomputed contacts avoid all cap work');
 assert.equal(R.gableRakeCaps(main,[lower],.25,s=>s===main?[]:R.sectionFaces(s),faces).length,0,
  'removed main faces cannot spawn floating caps');
}
// Neighbourhood extraction must classify the new closing faces as fascia.
{
 const b=P.visibilityJunctionFixture(),plan={buildings:[b],site:{},materials:{},neighbourhoodType:{}};
 const out=G.buildTwin(plan,{materials:{}},'low',{viewing:true});await out.ready;
 const trim=P.triangles(out,b).filter(r=>r.pieceId==='main'&&r.material==='trim');
 assert.ok(trim.length>5,'neighbourhood cap fixture has trim');
 assert.ok(trim.every(r=>r.bakePart==='fascia'),'all rake caps participate in fascia extraction');
}
// The reviewer's cost fixture contains ordinary eaves and valleys only.
{
 const b=P.largeFixture(),ss=R.joinedSections(b.roof.sections);
 assert.ok(ss.every(s=>R.gableRakeClipFaces(s,ss).length===0),'junction-free fixture does not enter the rake path');
 const out=await build(b),c=P.cost(out,0);
 assert.equal(c.draws,17,'junction-free baseline draws');
 // The parent opening has no inward roof thickness bands (26 triangles).
 assert.equal(c.triangles,29199,'junction-free fixture includes its now-open attic dormer');
}
// Pins come from e75bd3e0, before rake clipping. Ordinary valleys and roofs
// above this storey must keep all position/normal/UV buffers byte for byte.
const negativePins=['cdc53543146938b87badc4e50c718d43f282801cb84eda6f8dd3c0537117fef2',
 'fd3d114cb680e8e87e33bd9b7b1e2288e3e36eee31b440114523bcb890b14b8e'];
for(const [i,b] of P.rakeNegativeFixtures().entries()){
 const out=await build(b);
 const hash=createHash('sha256').update(JSON.stringify(P.pieceTriangleBuffers(out,b,'main'))).digest('hex');
 if(hash!==negativePins[i])failures.push(b.id+': negative-control buffer pin');
 if(R.gableRakeClipFaces(...[b.roof.sections[0],b.roof.sections]).length)failures.push(b.id+': false rake contact');
}
const main={id:'g',roof:'g',kind:'gable',ridge:'x',rect:[0,0,30,20],plate:10,pitch:8,overhang:1};
const shed={id:'s',roof:'s',kind:'shed',low_side:'x1',rect:[30,0,40,20],plate:10,pitch:3,overhang:1};
const flush={kind:'flat',rect:[-5,-1,0,21],plate:10+10*8/12,pitch:0,overhang:1};
const points=[[ -1,9.9,16.6],[-1,10.1,16.6]];
assert.deepEqual(G.fasciaEdgeRuns(main,...points,0,-1,[flush],R.gableRakeClipFaces(main,[shed])),
 G.fasciaEdgeRuns(main,...points,0,-1,[flush]),'opposite end retains flush-cover suppression');
const partition={...shed,roof:'g'};
assert.equal(R.gableRakeClipFaces(main,[main,partition]).length,0,'sameRoof partitions do not cut a rake');
const supported={...shed,support:{kind:'brace',count:0}};
assert.equal(R.gableRakeClipFaces(main,[main,supported]).length,0,'supported cutters cannot cut a walled roof');
const b=P.visibilityJunctionFixture(),ss=R.joinedSections(b.roof.sections),visible=R.roofSolids(ss,{retainLower:true});
const lower=ss[1],axis=1;
const ends=()=>R.stepFaces(ss,{section:1,visible});
assert.ok(ends().length,'junction shed has end fills');
const occupied=R.stepFaces(ss,{section:1,visible,exclude:[[],[P.rect(-100,-100,100,100)]]});
assert.equal(occupied.length,0,'occupied upper floor subtracts shed end fills');
const walled=R.stepFaces(ss,{section:1,visible,wallCover:()=>[[[-100,-100],[100,-100],[100,100],[-100,100]]]});
assert.equal(walled.length,0,'wall/window coverage subtracts shed end fills');
const closed=ss.map(s=>s===lower?{...s,gable_ends:{y0:'closed',y1:'closed'}}:s);
const closedFills=R.stepFaces(closed,{section:1,visible});
assert.ok(closedFills.length,'high-edge slot still closes behind a porch end fill');
for(let t=0;t<closedFills.length;t+=9)
 assert.ok([0,3,6].every(k=>closedFills[t+k]<=lower.rect[0]+1e-5),'porch framing alone owns the bearing triangle');
const open=ss.map(s=>s===lower?{...s,gable_ends:{y0:'open',y1:'open'}}:s);
assert.equal(R.stepFaces(open,{section:1,visible}).length,0,'explicit open shed ends remain open');
assert.ok(globalThis.__rakeClipCalls>10,'real roof clip paths were exercised');
assert.equal(globalThis.__duplicateRakeClips||0,0,'deferred stitching is clipped once');
assert.deepEqual(failures,[]);

"""

FIX4_DRIVER = PRELUDE + r"""
const G=await import(file('static/twin/twin_generator.js'));
const R=await import(file('static/twin/twin_roof.js'));
const P=await import(file('tests/twin_through_roof_probe.mjs'));
const {roofPoint}=await import(file('static/twin/roof_supports.js'));
const build=async b=>{const out=G.buildTwin({buildings:[b],site:{},materials:{}},{materials:{}},'low',{viewing:true});await out.ready;return out;};
await test('surviving shed skin bounds both high-edge end fills',()=>{
 for(const mirror of [false,true]){
  const b=P.visibilityJunctionFixture();
  if(mirror)for(const s of b.roof.sections){s.rect=[64-s.rect[2],s.rect[1],64-s.rect[0],s.rect[3]];if(s.low_side)s.low_side='x0';}
  const ss=R.joinedSections(b.roof.sections),lower=ss[1];
  const xs=mirror?[24,32]:[32,40],ys=[lower.rect[1],lower.rect[3]];
  const point=(x,y)=>[x,y,R.sectionHeight(lower,x,y)];
  const visible={section:[1,1],positions:new Float32Array([
   ...point(xs[0],ys[0]),...point(xs[1],ys[0]),...point(xs[1],ys[1]),
   ...point(xs[0],ys[0]),...point(xs[1],ys[1]),...point(xs[0],ys[1])])};
  const ends=R.stepFaces(ss,{section:1,visible});assert.ok(ends.length,'surviving skin has an end fill');
  for(let i=0;i<ends.length;i+=3)assert.ok(mirror?ends[i]<=32+1e-5:ends[i]>=32-1e-5,'no fill beyond surviving high edge');
 }
});
await test('mixed supported sections preserve skin, contacts and end offset',()=>{
 const b=P.visibilityJunctionFixture(),ss=R.joinedSections(b.roof.sections);
 const visible=R.roofSolids(ss,{retainLower:true}),rakeContacts=new Map(ss.map(s=>[s,R.gableRakeClipFaces(s,ss)]));
 const options={section:1,visible,rakeContacts,endOffset:(i,axis,sign)=>{assert.equal(i,1,'original callback index');return sign*.25;}};
 const expected=R.stepFaces(ss,options);assert.ok(expected.length,'mixed test exercises end fills');
 const extra={...ss[1],support:{kind:'brace',count:0}};
 const mixed=[extra,...ss],shifted={...visible,section:Array.from(visible.section,i=>i+1)};
 const offset=(i,axis,sign)=>{assert.equal(i,2,'mixed callback index');return sign*.25;};
 assert.deepEqual(R.stepFaces(mixed,{...options,section:2,visible:shifted,endOffset:offset}),expected,'filtering supported sections preserves exact end-fill vertices');
 // An explicit empty contact map must stay authoritative through recursion.
 const none=new Map(ss.map(s=>[s,[]]));
 assert.deepEqual(R.stepFaces(mixed,{section:2,visible:shifted,rakeContacts:none}),R.stepFaces(ss,{section:1,visible,rakeContacts:none}));
});
function outerWalls(b){
 b.levels[0].outline=P.rect(.25,.25,27.75,17.75);
 for(const w of b.walls){
  const a=w.from,c=w.to,len=Math.hypot(c[0]-a[0],c[1]-a[1]),inward=[-(c[1]-a[1])/len,(c[0]-a[0])/len];
  w.thickness=.5;w.from=a.map((v,k)=>v+inward[k]*.25);w.to=c.map((v,k)=>v+inward[k]*.25);
  w.footprint=[a.map((v,k)=>v+inward[k]*.5),c.map((v,k)=>v+inward[k]*.5),c,a];
 }
}
await test('onOuterFace clearance strips sit flush on the actual wall face',async()=>{
 const b=P.overhangJunctionFixture();outerWalls(b);
 const out=await build(b),rows=P.triangles(out,b).filter(r=>r.pieceId==='main'&&r.material==='siding');
 const strips=rows.filter(r=>r.tri.every(p=>Math.abs(p[1]-r.tri[0][1])<1e-5));
 assert.ok(strips.length>0,'recovered clearance strip is emitted');
 for(const r of strips)assert.ok(r.tri.every(p=>Math.min(Math.abs(p[1]),Math.abs(p[1]-18))<1e-5),'no strip floats outside the wall face');
 for(const v of P.junctionVisibility(out,b,'main','lower'))assert.equal(v.gaps,0,'flush strip closes junction');
});
await test('rotated overhang junction closes the wall clearance band',async()=>{
 for(const footprint of [false,true]){
  const b=P.overhangJunctionFixture();if(footprint)outerWalls(b);
  const frame={angle:.31,origin:[3,-2]},turn=p=>roofPoint({roof_frame:frame},p);
  for(const s of b.roof.sections)s.roof_frame=frame;
  b.levels[0].outline=b.levels[0].outline.map(turn);
  for(const w of b.walls){w.from=turn(w.from);w.to=turn(w.to);if(w.footprint)w.footprint=w.footprint.map(turn);}
  const out=await build(b),views=P.junctionVisibility(out,b,'main','lower');
  console.log(JSON.stringify({fixture:'rotated-overhang-junction',footprint,views}));
  for(const v of views){assert.equal(v.buried,0,'rotated rake stays above lower skin');assert.equal(v.gaps,0,'rotated wall clearance has zero gaps');}
 }
});
finish();
"""

FIX5_DRIVER = PRELUDE + r"""
// Old sources are supplied by git show, without changing the checkout or Git.
registerHooks({load(url,ctx,next){
 const key=url.endsWith('/twin_generator.js')?'generator':url.endsWith('/twin_roof.js')?'roof':null;
 if(key&&input.starting)return {format:'module',source:input.starting[key],shortCircuit:true};
 return next(url,ctx);
}});
const G=await import(file('static/twin/twin_generator.js'));
const R=await import(file('static/twin/twin_roof.js'));
const P=await import(file('tests/twin_through_roof_probe.mjs'));
const {roofPoint}=await import(file('static/twin/roof_supports.js'));
const build=async b=>{const out=G.buildTwin({buildings:[b],site:{},materials:{}},{materials:{}},'low',{viewing:true});await out.ready;return out;};
await test('mixed frames retain rotated world-space gables',async()=>{
 const b=P.rotateRoofFixture(P.visibilityJunctionFixture());
 b.roof.sections.push({id:'remote',roof:'remote',kind:'shed',low_side:'x1',rect:[80,0,90,10],plate:8,pitch:3,overhang:1,level:'L1'});
 const out=await build(b),views=P.junctionVisibility(out,b,'main','lower');
 assert.ok(P.triangles(out,b).some(r=>r.pieceId==='main'&&r.material==='siding'),'main siding survives unrelated frame');
 for(const v of views){assert.equal(v.gaps,0);assert.equal(v.buried,0);}
 // An overlapping different-frame roof must still cut in world coordinates.
 const ss=out.roofSurfaces.get(b.id).sections,main=ss.find(s=>s.id==='main');
 const ends=R.gableEnds(ss,ss.indexOf(main),.5);
 const cover={id:'cover',kind:'flat',rect:[-100,-100,100,100],plate:100,overhang:0};
 assert.ok(ends.length);assert.equal(R.gableEnds([...ss,cover],ss.indexOf(main),.5).length,0);
});
for(const name of ['visibility','below-plate'])await test('rotated '+name+' wall recovery closes uphill gaps',async()=>{
 const b=name==='visibility'?P.visibilityJunctionFixture():P.overhangJunctionFixture();
 if(name==='visibility')b.walls=P.overhangJunctionFixture().walls;
 else {b.roof.sections[0].plate=10;b.roof.sections[1].plate=8;for(const w of b.walls)w.height=8;}
 const flat=await build(b);for(const v of P.junctionVisibility(flat,b,'main','lower'))assert.equal(v.gaps,0,'unrotated control');
 P.rotateRoofFixture(b);const out=await build(b),views=P.junctionVisibility(out,b,'main','lower');
 console.log(JSON.stringify({case:name,views}));
 for(const v of views){assert.equal(v.gaps,0);assert.equal(v.buried,0);}
});
await test('rotated shed end walls preserve windows and footprint offsets',async()=>{
 for(const footprint of [false,true]){
  const b=P.rotateRoofFixture(P.shedEndWindowFixture(footprint)),out=await build(b);
  const lower=out.roofSurfaces.get(b.id).sections.find(s=>s.id==='lower');
  const rows=P.triangles(out,b).filter(r=>r.pieceId==='lower'&&r.material==='siding').map(r=>({...r,tri:r.tri.map(p=>roofPoint(lower,p,true))}));
  for(const [end,x] of [[0,34],[20,35.5]]){
   assert.equal(P.sidingCovers(rows,1,end+(footprint ? (end ? .25 : -.25) : 0),x,11.0),false,'shed fill leaves window clear');
   if(footprint)assert.ok(rows.some(r=>r.tri.every(p=>Math.abs(p[1]-(end+(end? .25:-.25)))<1e-4)),'fill follows footprint outer face');
  }
 }
});
await test('supported recursion preserves non-enumerable cut metadata',()=>{
 const ss=[{id:'a',kind:'flat',rect:[0,0,10,10],plate:12,overhang:0},{id:'b',kind:'flat',rect:[10,0,20,10],plate:10,overhang:0}];
 const extra={id:'support',kind:'flat',rect:[80,0,90,10],plate:8,support:{kind:'brace',count:0}};
 for(const key of ['removed','mitreRemoved']){
  const visible={section:[],positions:new Float32Array()};
  Object.defineProperty(visible,key,{value:[[P.rect(0,0,10,10)],[]]});
  assert.equal(R.stepFaces(ss,{visible}).length,0,'removed skin cannot grow a step');
  const shifted={section:[],positions:visible.positions};
  Object.defineProperty(shifted,key,{value:[[],...visible[key]]});
  assert.deepEqual(R.stepFaces([extra,...ss],{visible:shifted}),R.stepFaces(ss,{visible}),'cut metadata survives filtering and index remap');
 }
});
await test('rotated gable ownership retains partial upper-cap splits',async()=>{
 for(const rotated of [false,true]){
  const b=P.overhangJunctionFixture();b.roof.sections.pop();
  b.levels.push({id:'L2',elevation:11,ceiling:8,outline:P.rect(3,0,14,9)});
  b.openings.push({id:'gable-window',kind:'window',section:'main',gable:'front',x:18,width:2,sill:2,head:5});
  if(rotated)P.rotateRoofFixture(b);
  const out=await build(b),main=out.roofSurfaces.get(b.id).sections[0];
  const rows=P.triangles(out,b).filter(r=>r.pieceId==='main'&&r.material==='siding').map(r=>({...r,tri:r.tri.map(p=>roofPoint(main,p,true))}));
  assert.ok(P.sidingCovers(rows,1,-.25,8,14),'gable fills above the partial upper slab cap');
  assert.equal(P.sidingCovers(rows,1,-.25,18,14),false,'uncapped wall keeps ownership of its span');
  const wallRows=P.drawnTriangles(out,b).filter(r=>r.kind==='wall'&&r.material==='siding').map(r=>({...r,tri:r.tri.map(p=>roofPoint(main,p,true))}));
  assert.equal(P.sidingCovers(wallRows,1,0,18,12),false,'owning wall preserves the gable opening in the roof frame');
 }
});
await test('junction sheds have no dangling high fascia or eave slab',async()=>{
 for(const angle of [0,.31]){
  const b=P.endJunctionFixtures()[0];if(angle)P.rotateRoofFixture(b);
  const out=await build(b),leaks=P.shedHighEdgeLeaks(out,b);assert.deepEqual(leaks,{fascia:0,slab:0,siding:0});
  const solo=structuredClone(b);solo.roof.sections.shift();
  const alone=await build(solo);assert.ok(P.shedHighEdgeLeaks(alone,solo).fascia>0,'ordinary shed keeps high-edge fascia');
  assert.ok(P.shedHighEdgeLeaks(alone,solo).slab>0,'ordinary shed keeps high-edge slab');
 }
});
finish();
"""

FIX6_DRIVER = PRELUDE + r"""
registerHooks({load(url,ctx,next){
 const key=url.endsWith('/twin_generator.js')?'generator':url.endsWith('/twin_roof.js')?'roof':null;
 if(key&&input.starting)return {format:'module',source:input.starting[key],shortCircuit:true};
 return next(url,ctx);
}});
const G=await import(file('static/twin/twin_generator.js'));
const R=await import(file('static/twin/twin_roof.js'));
const P=await import(file('tests/twin_through_roof_probe.mjs'));
const {roofPoint}=await import(file('static/twin/roof_supports.js'));
const build=async b=>{const out=G.buildTwin({buildings:[b],site:{},materials:{}},{materials:{}},'low',{viewing:true});await out.ready;return out;};
function roofHit(rows,x,y,z){
 return rows.some(({tri:[a,b,c]})=>{
  const det=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1]);
  if(Math.abs(det)<1e-10)return false;
  const u=((b[1]-c[1])*(x-c[0])+(c[0]-b[0])*(y-c[1]))/det;
  const v=((c[1]-a[1])*(x-c[0])+(a[0]-c[0])*(y-c[1]))/det;
  return u>=-1e-6&&v>=-1e-6&&u+v<=1+1e-6&&Math.abs(u*a[2]+v*b[2]+(1-u-v)*c[2]-z)<.002;
 });
}
// Non-shed contacts still need an inward continuation within bearing walls.
// Its two eave bands must retain the wall plane in either roof frame.
for(const lowerKind of ['gable','hip'])for(const angle of [0,.31])await test(lowerKind+' cutter interior shift is bounded by bearing span angle='+angle,()=>{
 const b=P.endJunctionFixtures().find(b=>b.roof.sections[1].kind===lowerKind);
 if(angle)P.rotateRoofFixture(b);
 const main=b.roof.sections[0],contacts=R.gableRakeClipFaces(main,b.roof.sections);
 const interior=R.gableRakeInteriorFaces(main,contacts);
 assert.ok(interior.length&&contacts.length,'real non-shed junction is exercised');
 let outside=0,inside=0;
 for(const face of interior)for(const p of face.polygon){
  const q=roofPoint(main,p,true);
  if(q[0]>31.01)continue;
  if(q[1]<-1e-4||q[1]>20+1e-4){outside++;assert.ok(q[0]>=31-1e-6,'exterior soffit cut stays at the wall');}
  if(q[0]<31-.1){inside++;assert.ok(q[1]>=-1e-6&&q[1]<=20+1e-6,'inward cut belongs to bearing span');}
 }
 assert.ok(outside&&inside,'both exterior retention and interior shift are exercised');
});
// Hip sections can have a gable junction end while keeping their opposite hip.
for(const kind of ['gable','hip'])for(const angle of [0,.31]){
 const b=P.endJunctionFixtures()[0],main=b.roof.sections[0];main.kind=kind;
 if(kind==='hip')main.ends={x1:'gable'};
 if(angle)P.rotateRoofFixture(b,{angle,origin:[3,-2]});
 const out=await build(b),rows=P.triangles(out,b).map(r=>({...r,tri:r.tri.map(p=>roofPoint(main,p,true))}));
 const label=kind+' angle='+angle;
 await test(label+' shed shell stops at higher wall across full width',()=>{
  assert.deepEqual(P.shedHighEdgeLeaks(out,b),{fascia:0,slab:0,siding:0});
 });
 await test(label+' main top and soffit have continuous coverage',()=>{
  const top=rows.filter(r=>r.pieceId==='main'&&r.material==='roof');
  const soffit=rows.filter(r=>r.pieceId==='main'&&['soffit','porch_ceiling'].includes(r.material));
  let topMisses=0,soffitMisses=0;
  for(let x=28.51;x<31;x+=.073)for(let y=-1.4;y<3.5;y+=.083){
   const z=R.sectionHeight({...main,roof_frame:null},x,y);
   if(!roofHit(top,x,y,z))topMisses++;
   if(!roofHit(soffit,x,y,z-.25))soffitMisses++;
  }
  assert.deepEqual({topMisses,soffitMisses},{topMisses:0,soffitMisses:0});
 });
 await test(label+' front wall stays under main roof',()=>{
  const wall=rows.filter(r=>r.pieceId==='w0'&&r.material==='siding');
  assert.ok(wall.length,'wall test is not vacuous');
  for(let x=28.51;x<31;x+=.071){
   assert.ok(P.sidingCovers(wall,1,0,x,9.8),'front wall reaches its own roof');
   assert.equal(P.sidingCovers(wall,1,0,x,10.3),false,'front wall cannot rise to porch fascia');
  }
  for(const r of wall)for(const p of r.tri)if(p[0]>=28.5-1e-4&&p[0]<=31+1e-4)
   assert.ok(p[2]<=10.001,'front wall vertex remains at main plate');
 });
 await test(label+' exterior eave soffit and stitching reach wall plane',()=>{
  const soffit=rows.filter(r=>r.pieceId==='main'&&['soffit','porch_ceiling'].includes(r.material));
  const stitching=rows.filter(r=>r.pieceId==='main'&&r.material==='roof');
  for(const y of [-1.4,-1.01,-.5,-.01,20.01,20.5,21.01,21.4]){
   const z=R.sectionHeight({...main,roof_frame:null},30.999,y);
   assert.ok(roofHit(soffit,30.999,y,z-.25),'soffit reaches bearing wall at y='+y);
   assert.ok(P.sidingCovers(stitching,0,31,y,z-.125),'wall-plane cut edge is stitched at y='+y);
  }
 });
}
finish();
"""

FASCIA_DRIVER = PRELUDE + r"""
const G=await import(file('static/twin/twin_generator.js'));
const P=await import(file('tests/twin_through_roof_probe.mjs'));
const b=P.endJunctionFixtures()[0];
Object.assign(b.roof.sections[0],{overhang:.5,pitch:4});
Object.assign(b.roof.sections[1],{overhang:1,plate:8.2,pitch:2.5});
const solo=structuredClone(b);solo.roof.sections.pop();
const build=async b=>{const o=G.buildTwin({buildings:[b],site:{},materials:{}},{materials:{}},'low',{viewing:true});await o.ready;return o;};
const eaveArea=o=>P.areaInBox(P.triangles(o,b).filter(r=>r.pieceId==='main'&&r.material==='trim'&&r.tri.every(p=>Math.abs(p[1]+.51)<.002||Math.abs(p[1]-20.51)<.002)),[0,-1,-100],[31,21,100]);
const before=eaveArea(await build(solo)),after=eaveArea(await build(b));
assert.ok(before>20,'main eave fascia measured');
assert.ok(Math.abs(before-after)<3e-5,`discarded shed must not notch main fascia: ${before} vs ${after}`);
console.log('PASS discarded shed fascia area');
"""

if __name__ == '__main__':
    import sys
    import subprocess
    if any(arg in sys.argv for arg in ['--fix5-baseline', '--fix6-baseline']):
        flag = '--fix6-baseline' if '--fix6-baseline' in sys.argv else '--fix5-baseline'
        baseline = sys.argv[sys.argv.index(flag) + 1]
        starting = {key: subprocess.check_output(['git', 'show', f'{baseline}:chauffeur/static/twin/{name}.js'], cwd=ROOT, text=True, encoding='utf-8')
                    for key, name in [('generator', 'twin_generator'), ('roof', 'twin_roof')]}
        code, output = run_node(FIX6_DRIVER if flag == '--fix6-baseline' else FIX5_DRIVER, {'root': ROOT.as_posix(), 'starting': starting}, timeout=180)
        print(output)
        raise SystemExit(code)
    codes = []
    for driver in (DRIVER, FIX4_DRIVER, FIX5_DRIVER, FIX6_DRIVER, FASCIA_DRIVER):
        code, output = run_node(driver, {'root': ROOT.as_posix()}, timeout=180)
        print(output)
        codes.append(code)
    raise SystemExit(next((code for code in codes if code), 0))
