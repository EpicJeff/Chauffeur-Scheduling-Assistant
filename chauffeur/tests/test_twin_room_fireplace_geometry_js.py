"""Execute room fireplace geometry on invented rooms, including wall cuts."""
import json
import sys
from pathlib import Path
from twin_live_node_rig import run

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r"""
const {buildTwin, ROOF_THICKNESS} = await import(file('static/twin/twin_generator.js'));
const {roomFireplaceFrame} = await import(file('static/twin/room_fireplaces.js'));
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-4,`${a} != ${b}`);
function plan(placement='breast', exterior=false, vaulted=false) {
 const b={id:'b',position:[0,0],base:0,materials:{},
  levels:[{id:'L',elevation:3,ceiling:9,outline:[[0,0],[20,0],[20,16],[0,16]]}],
  rooms:[{id:'room',level:'L',flat_ceiling:!vaulted,polygon:[[0,0],[20,0],[20,16],[0,16]],wall_material:{color:'#123456'}}],
  walls:[{id:'host',level:'L',from:[0,0],to:[20,0],exterior,height:9,thickness:.5}],
  openings:[],items:[],fixtures:[],stairs:[],
  fireplaces:[{id:'fire:0',host:{wall:'host',side:'left'},at:10,placement,mantel:{},hearth:{},fire:{on:true}}],
  roof:{sections:[{id:'roof',level:'L',kind:'gable',ridge:'y',rect:[0,0,20,16],plate:12,pitch:6,overhang:1}]}};
 return {units:'ft',site:{terraces:[]},materials:{},buildings:[b]};
}
async function build(p,opts={}) {const o=buildTwin(p,config.kit,'high',{editableLevel:'b:L',...opts});await o.ready;return o;}
const objects=o=>(o.pickObjects.get('b:fire:0')?.userData.partObjects||[]).map(p=>p.object).filter(x=>x.isMesh&&!x.layers.isEnabled(31));
const vertices=rows=>rows.flatMap(o=>{const p=o.geometry.attributes.position;return Array.from({length:p.count},(_,i)=>[p.getX(i),-p.getZ(i),p.getY(i)]);});
const part=(o,s)=>objects(o).filter(x=>x.userData.bakePart===`room-fireplace-${s}`);
const triangles=rows=>rows.flatMap(o=>{
 const p=o.geometry.index?o.geometry.toNonIndexed():o.geometry,v=vertices([{geometry:p}]),out=[];
 for(let i=0;i<v.length;i+=3)out.push(v.slice(i,i+3));
 if(p!==o.geometry)p.dispose();return out;
});
const smooth=b=>{b.fireplaces[0].materials={outside:{id:'painted_trim',color:'#abcdef'}};};
const openingFace=t=>{
 const [x,y,z]=t.reduce((a,p)=>a.map((v,i)=>v+p[i]/3),[0,0,0]);
 const inside=x>=8.5-1e-4&&x<=11.5+1e-4&&y>=-.834&&y<=.516&&z>=3.125-1e-4&&z<=5.625+1e-4;
 return inside&&(t.every(p=>Math.abs(p[0]-8.5)<1e-4)||t.every(p=>Math.abs(p[0]-11.5)<1e-4)||t.every(p=>Math.abs(p[2]-5.625)<1e-4));
};

// Options reuse the existing slots at every tier. Inspect triangles in plan XYZ.
async function checkFullOptions(tier,vaulted=false) {
 const p=plan('breast',false,vaulted),fp=p.buildings[0].fireplaces[0];fp.fire.on=false;
 const buildTier=async p=>{const o=buildTwin(p,config.kit,tier,{editableLevel:'b:L'});await o.ready;return o;};
 const baseline=await buildTier(p);
 fp.band_in=4;fp.mantel={style:'full'};
 const out=await buildTier(p),frame=roomFireplaceFrame(p.buildings[0],fp);
 const faceY=frame.face[1]+frame.depth_ft,floor=frame.floor,fbBot=floor+.125,fbTop=fbBot+2.5,bandTop=fbTop+4/12;
 const faces=slot=>triangles(part(out,slot)).filter(t=>t.every(v=>Math.abs(v[1]-faceY)<1e-4));
 const surround=faces('surround');assert.ok(surround.length);
 for(const t of surround){const x=t.reduce((a,v)=>a+v[0]/3,0),z=t.reduce((a,v)=>a+v[2]/3,0);
  assert.ok(z>=fbBot-1e-4 && z<=bandTop+1e-4);
  assert.ok(Math.abs(x-10)<=1.5+4/12+1e-4);
  assert.ok(z>=fbTop-1e-4 || Math.abs(x-10)>=1.5-1e-4);
 }
 const upper=faces('upper');assert.ok(upper.some(t=>t.every(v=>v[2]<=fbBot+1e-4)),'upper reaches floor');
 assert.ok(upper.some(t=>t.some(v=>v[2]>bandTop+1)),'upper reaches ceiling');
 // Every material-boundary edge has the same endpoints on both sides: no T junctions.
 const ts=[...surround,...upper],edges=[];
 for(const t of ts)for(let i=0;i<3;i++)edges.push([t[i],t[(i+1)%3]]);
 for(const [a,b] of edges)for(const v of ts.flat()){
  const dx=b[0]-a[0],dz=b[2]-a[2],len=dx*dx+dz*dz;if(len<1e-10)continue;
  const u=((v[0]-a[0])*dx+(v[2]-a[2])*dz)/len;
  if(u>1e-4 && u<1-1e-4)assert.ok(Math.abs(dx*(v[2]-a[2])-dz*(v[0]-a[0]))>1e-5,'no face vertex inside an unsplit edge');
 }
 const mantel=vertices(part(out,'mantel')),mBot=floor+46/12;
 assert.ok(mantel.some(v=>Math.abs(v[2]-fbBot)<1e-4 && Math.abs(v[1]-faceY-2/12)<1e-4),'legs rise from hearth');
 assert.ok(mantel.some(v=>Math.abs(v[2]-bandTop)<1e-4 && Math.abs(v[1]-faceY-1/12)<1e-4),'frieze starts at band top');
 assert.ok(mantel.some(v=>Math.abs(v[2]-mBot)<1e-4),'legs end under shelf');
 const count=o=>objects(o).reduce((n,o)=>n+(o.geometry.index?.count||o.geometry.attributes.position.count)/3,0);
 assert.equal(objects(out).length,objects(baseline).length,'options reuse draws');
 console.log(`FIREPLACE_TRIANGLES ${tier} vaulted=${vaulted}: default=${count(baseline)} full=${count(out)} delta=${count(out)-count(baseline)}`);
 for(const height of [45,30]){
  fp.mantel.height_in=height;const low=await buildTier(p);
  assert.ok(!vertices(part(low,'mantel')).some(v=>Math.abs(v[1]-faceY-1/12)<1e-4),'short or negative frieze skipped');
 }
}
for(const tier of ['high','medium','low','max'])for(const vaulted of [false,true])await checkFullOptions(tier,vaulted);


// Each option also works alone; with no hearth the legs start on the floor.
for(const band_in of [0,4]){
 const p=plan(),fp=p.buildings[0].fireplaces[0];delete fp.hearth;fp.band_in=band_in;fp.mantel={style:'full'};
 const o=await build(p),v=vertices(part(o,'mantel')),f=roomFireplaceFrame(p.buildings[0],fp),face=f.face[1]+f.depth_ft;
 near(Math.min(...v.map(p=>p[2])),f.floor);
 assert.ok(v.some(p=>Math.abs(p[1]-face-1/12)<1e-4&&Math.abs(p[2]-f.floor-2.5-(band_in||4)/12)<1e-4),'full frieze uses band or opening margin');
 fp.mantel={};const shelf=await build(p);
 assert.ok(!vertices(part(shelf,'mantel')).some(p=>p[2]<f.floor+46/12-1e-4),'shelf style has no legs');
}
for(const height of [2,9]){
 const p=plan(),b=p.buildings[0],fp=b.fireplaces[0];fp.width_ft=3;fp.band_in=4;fp.mantel={style:'full'};delete fp.hearth;
 b.walls.push({id:'tee',level:'L',from:[8.2,0],to:[8.2,8],height,thickness:.5});
 const o=await build(p),f=roomFireplaceFrame(b,fp),face=f.face[1]+f.depth_ft;
 const legs=vertices(part(o,'mantel')).filter(p=>p[2]<f.floor+46/12-1e-4&&Math.abs(p[1]-face-2/12)<1e-4);
 near(Math.min(...legs.map(p=>p[0])),8.45);
}
console.log('PASS independent band/full options, no hearth, and leg trimming at low/high wall within 2 in');

// A Library insert retains its surround-lined opening when the face is banded.
{
 const p=plan(),fp=p.buildings[0].fireplaces[0];fp.band_in=4;fp.model='missing-demo-insert';
 const o=await build(p),f=roomFireplaceFrame(p.buildings[0],fp),v=triangles(part(o,'surround'));
 const jambs=v.filter(t=>t.every(p=>Math.abs(p[0]-8.5)<1e-4)&&t.some(p=>p[2]>3.125+1e-4)&&t.some(p=>p[1]<f.face[1]+f.depth_ft-1e-4));
 assert.ok(jambs.length,'insert opening keeps surround-lined jambs');
}


// Review regressions run independently so a red geometry case cannot mask another.
const regressions=[];
async function regression(name,fn){try{await fn();console.log('PASS '+name);}catch(e){console.log('FAIL '+name+': '+e.message);regressions.push(name+': '+e.stack);}}
await regression('equal-plate eave breast reaches the flat 10 ft ceiling',async()=>{
 const p=plan('breast',true),b=p.buildings[0];
 Object.assign(b.levels[0],{elevation:0,ceiling:10});b.walls[0].height=10;
 Object.assign(b.roof.sections[0],{ridge:'x',plate:10,pitch:6});
 const o=await build(p),v=vertices(part(o,'upper'));
 assert.ok(v.length,'chimney breast body inspected');
 const tops=triangles(part(o,'upper')).filter(t=>t.some(v=>v[2]>9)
  &&Math.abs((t[1][0]-t[0][0])*(t[2][1]-t[0][1])-(t[1][1]-t[0][1])*(t[2][0]-t[0][0]))>1e-8);
 assert.ok(tops.length,'entire chimney breast cap inspected, including its back at the eave');
 console.log('FIREPLACE_BEARING_COST '+JSON.stringify({draws:objects(o).length,triangles:triangles(objects(o)).length,minTop:Math.min(...tops.flat().map(v=>v[2]))}));
 for(const v of tops.flat())near(v[2],10);
 // The existing bearing stamp covers this room and its fireplace receivers.
 const {keyInputs}=await import(file('static/twin/bake/key_inputs.js'));
 assert.ok(keyInputs({plan:p}).generator.includes('+flat-ceiling-bearing-1'));
});
for(const raise_in of [0,18])await regression(`full mantel hearth supports both entire legs ${raise_in}`,async()=>{
 const p=plan(),b=p.buildings[0],fp=b.fireplaces[0];Object.assign(fp,{band_in:4,mantel:{style:'full'},hearth:{raise_in}});
 const o=await build(p),f=roomFireplaceFrame(b,fp),face=f.face[1]+f.depth_ft;
 const legs=vertices(part(o,'mantel')).filter(v=>Math.abs(v[1]-face-2/12)<1e-4);
 const hearth=vertices(part(o,'hearth')),inner=1.5+4/12,outer=inner+6/12;
 near(Math.min(...legs.map(v=>v[2])),f.floor+Math.max(1.5,raise_in)/12);
 near(Math.min(...hearth.map(v=>v[0])),10-outer-4/12);
 near(Math.max(...hearth.map(v=>v[0])),10+outer+4/12);
 assert.ok(legs.every(v=>v[0]>=Math.min(...hearth.map(v=>v[0]))&&v[0]<=Math.max(...hearth.map(v=>v[0]))));
});
await regression('frieze ends meet the inner leg faces',async()=>{
 const p=plan(),b=p.buildings[0],fp=b.fireplaces[0];Object.assign(fp,{band_in:4,mantel:{style:'full'}});
 const o=await build(p),f=roomFireplaceFrame(b,fp),face=f.face[1]+f.depth_ft;
 const frieze=vertices(part(o,'mantel')).filter(v=>Math.abs(v[1]-face-1/12)<1e-4);
 assert.ok(frieze.length);assert.ok(frieze.every(v=>Math.abs(v[0]-10)<=1.5+4/12+1e-4));
});
await regression('shelf overhang follows the leg trimmed by a low half wall',async()=>{
 const p=plan(),b=p.buildings[0],fp=b.fireplaces[0];Object.assign(fp,{width_ft:3,band_in:4,mantel:{style:'full'}});delete fp.hearth;
 b.walls.push({id:'half',level:'L',from:[8.2,0],to:[8.2,8],height:2,thickness:.5});
 const o=await build(p),f=roomFireplaceFrame(b,fp),face=f.face[1]+f.depth_ft,m=vertices(part(o,'mantel'));
 const legs=m.filter(v=>Math.abs(v[1]-face-2/12)<1e-4),shelf=m.filter(v=>Math.abs(v[2]-f.floor-54/12)<1e-4);
 near(Math.min(...legs.map(v=>v[0]))-Math.min(...shelf.map(v=>v[0])),2/12);
 near(Math.max(...shelf.map(v=>v[0]))-Math.max(...legs.map(v=>v[0])),2/12);
});
await regression('low wall below raised hearth still constrains an otherwise unsupported leg',async()=>{
 const p=plan(),b=p.buildings[0],fp=b.fireplaces[0];Object.assign(fp,{width_ft:3,band_in:4,mantel:{style:'full'},hearth:{raise_in:18}});
 b.walls.push({id:'low',level:'L',from:[8.2,0],to:[8.2,8],height:1,thickness:.5});
 const o=await build(p),f=roomFireplaceFrame(b,fp),face=f.face[1]+f.depth_ft;
 const legs=vertices(part(o,'mantel')).filter(v=>Math.abs(v[1]-face-2/12)<1e-4);
 near(Math.min(...legs.map(v=>v[0])),8.45);near(Math.min(...legs.map(v=>v[2])),f.floor+18/12);
});
await regression('flush full mantel legs and frieze seat against the host wall',async()=>{
 const p=plan('flush',true),b=p.buildings[0],fp=b.fireplaces[0];Object.assign(fp,{width_ft:3,band_in:4,mantel:{style:'full'}});
 const o=await build(p),f=roomFireplaceFrame(b,fp),v=vertices(part(o,'mantel')),mBot=f.floor+46/12;
 const legs=v.filter(v=>v[2]<mBot-1e-4&&Math.abs(v[0]-10)>1.5+1e-4);
 const frieze=triangles(part(o,'mantel')).filter(t=>t.every(v=>Math.abs(v[0]-10)<=1.5+1e-4&&v[2]>=f.floor+2.625+4/12-1e-4&&v[2]<=mBot+1e-4));
 assert.ok(legs.length&&frieze.length);near(Math.min(...legs.map(v=>v[1])),f.face[1]);
 near(Math.min(...frieze.flat().map(v=>v[1])),f.face[1]);
});
for(const placement of ['breast','flush'])await regression(`banded Library insert keeps recess back and entire floor in surround ${placement}`,async()=>{
 const p=plan(placement,placement==='flush'),b=p.buildings[0],fp=b.fireplaces[0];fp.band_in=4;fp.model='missing-demo-insert';
 const o=await build(p),f=roomFireplaceFrame(b,fp),face=f.face[1]+f.depth_ft,bot=f.floor+.125,top=bot+2.5,back=face-16/12;
 const recess=t=>{
  const c=t.reduce((a,v)=>a.map((x,i)=>x+v[i]/3),[0,0,0]);
  return c[0]>8.5+1e-4&&c[0]<11.5-1e-4&&c[1]>=back-1e-4&&c[1]<face-1e-4
   &&(t.every(v=>Math.abs(v[2]-bot)<1e-4)||c[2]>bot&&c[2]<top&&t.every(v=>Math.abs(v[1]-back)<1e-4));
 };
 const lining=triangles(part(o,'surround')).filter(recess);assert.ok(lining.length>=4,'back and floor present');
 assert.equal(triangles(part(o,'upper')).filter(recess).length,0,'no upper material in recess');
 for(const t of lining)assert.ok(t.every(v=>v[2]>=bot-1e-4&&v[2]<=top+1e-4));
 const floors=lining.filter(t=>t.every(v=>Math.abs(v[2]-bot)<1e-4));
 const area=t=>Math.abs((t[1][0]-t[0][0])*(t[2][1]-t[0][1])-(t[1][1]-t[0][1])*(t[2][0]-t[0][0]))/2;
 near(floors.reduce((n,t)=>n+area(t),0),3*(16/12+(placement==='flush'?.015:0)));
 for(const t of floors)for(const v of t)assert.ok(v[0]>=8.5-1e-4&&v[0]<=11.5+1e-4&&v[1]>=back-1e-4&&v[1]<=face+.015+1e-4,'floor is confined to the opening, including chase');
 const backs=lining.filter(t=>t.every(v=>Math.abs(v[1]-back)<1e-4));assert.equal(backs.length,2,'entire recess back is surround');
});
await regression('upper storey chase ignores gutters below its floor',async()=>{
 const p=plan('flush',true),b=p.buildings[0];smooth(b);
 const lower=structuredClone(b.levels[0]);lower.id='lower';lower.elevation=0;
 b.levels[0].elevation=10;b.levels.unshift(lower);
 Object.assign(b.roof.sections[0],{ridge:'x',plate:19});
 b.roof.sections.push({id:'lower-roof',level:'lower',kind:'gable',ridge:'x',rect:[0,-.5,20,16],plate:9,pitch:6,overhang:1,gutters:{y0:true}});
 const {gutterPlacement}=await import(file('static/twin/gutters.js'));
 assert.ok(gutterPlacement(p).runs.some(r=>r.segments.some(s=>s.roof==='lower-roof')),'lower eave has a real gutter');
 const height=async p=>Math.max(...vertices(part(await build(p),'outside')).map(p=>p[2]));
 const withLower=await height(p),bare=structuredClone(p);bare.buildings[0].roof.sections.pop();
 near(withLower,await height(bare));near(withLower,18.13);
 assert.ok(withLower>12.625,'chase encloses upper firebox');
});
await regression('structure patch chase ignores another building gutter',async()=>{
 const {gutterPlacement}=await import(file('static/twin/gutters.js'));
 const {structurePatch}=await import(file('static/twin/structure_patch.js'));
 const {buildStructurePatch}=await import(file('static/twin/twin_generator.js'));
 const {installOpeningPatch}=await import(file('static/twin/opening_patch.js'));
 const {fingerprintScene,diffFingerprints}=await import(file('static/twin/scene_parity.js'));
 const before=plan('flush',true),a=before.buildings[0];smooth(a);
 Object.assign(a.roof.sections[0],{ridge:'x',gutters:{y1:true}});
 const other=structuredClone(a);other.id='other';other.fireplaces=[];
 Object.assign(other.roof.sections[0],{plate:9,gutters:{y0:true}});before.buildings.push(other);
 const after=structuredClone(before);after.buildings[0].roof.sections[0].pitch=7;
 const scope=structurePatch(a,after.buildings[0]);assert.equal(scope.fallback,null);assert.ok(scope.owners.has('fire:0'));
 const gutters=gutterPlacement(after);assert.ok(gutters.runs.some(r=>r.building==='other'));
 const live=await build(before),cold=await build(after),entry=live.buildings.get('b');
 const patch=buildStructurePatch(after,after.buildings[0],scope,config.kit,'high',{
  gutters,editableLevel:'b:L',reuseMaterials:entry.model.materials,slices:{}});
 await patch.ready;
 installOpeningPatch(entry.model,patch,new Set([...scope.owners].map(id=>'b:'+id)),{domains:entry.domains});
 const chaseRoot=o=>{const g=new THREE.Group();for(const row of part(o,'outside'))g.add(row.clone());return g;};
 assert.deepEqual(diffFingerprints(fingerprintScene(chaseRoot(live)),fingerprintScene(chaseRoot(cold))),[]);
});
await regression('partly covered high rake chase stops exactly at wall top',async()=>{
 const p=plan('flush',true);smooth(p.buildings[0]);
 near(Math.max(...vertices(part(await build(p),'outside')).map(p=>p[2])),12);
});
await regression('fully covered stepped roof chase has a closed riser',async()=>{
 for(const [left,right] of [[9,10],[10,9]]){
 const p=plan('flush',true),b=p.buildings[0];smooth(b);
 b.roof.sections=[
  {id:'left',level:'L',kind:'flat',rect:[0,-3,10,16],plate:left,pitch:0,overhang:0},
  {id:'right',level:'L',kind:'flat',rect:[10,-3,20,16],plate:right,pitch:0,overhang:0}];
 const ts=triangles(part(await build(p),'outside'));
 const risers=ts.filter(t=>t.every(p=>Math.abs(p[0]-10)<1e-4)&&Math.max(...t.map(p=>p[2]))-Math.min(...t.map(p=>p[2]))>.5);
 assert.ok(risers.length,'vertical step riser');
 for(const [a,b,c] of risers){
  const nx=(b[1]-a[1])*(c[2]-a[2])-(b[2]-a[2])*(c[1]-a[1]);
  assert.ok(nx*(left-right)>0,'riser faces the lower cap');
 }
 // Split collinear edges at every mesh vertex before counting, so a longer
 // perimeter edge meeting the riser is checked for closure too.
 const points=ts.flat(),edges=new Map(),key=p=>p.map(v=>Math.round(v*1e4)).join(',');
 for(const t of ts)for(let i=0;i<3;i++){
  const a=t[i],b=t[(i+1)%3],d=b.map((v,k)=>v-a[k]),len2=d.reduce((s,v)=>s+v*v,0);
  const cuts=[0,1];for(const p of points){const u=p.reduce((s,v,k)=>s+(v-a[k])*d[k],0)/len2;
   if(u>1e-5&&u<1-1e-5&&p.every((v,k)=>Math.abs(v-a[k]-u*d[k])<1e-4))cuts.push(u);}
  const sorted=[...new Set(cuts.map(u=>Math.round(u*1e6)/1e6))].sort((a,b)=>a-b);
  for(let j=1;j<sorted.length;j++){
   const c=a.map((v,k)=>v+sorted[j-1]*d[k]),e=a.map((v,k)=>v+sorted[j]*d[k]);
   const k=[key(c),key(e)].sort().join('|'),row=edges.get(k)||{a:c,b:e,n:0};row.n++;edges.set(k,row);
  }
 }
 for(const {a,b,n} of edges.values())assert.equal(n,Math.abs(a[1])<1e-4&&Math.abs(b[1])<1e-4?1:2,`open step edge ${key(a)} -> ${key(b)}`);
 }
 // Coplanar caps (including round-off below the seam tolerance) add no partition.
 for(const step of [0,5e-5]){
  const p=plan('flush',true),b=p.buildings[0];smooth(b);
  b.roof.sections=[{id:'left',level:'L',kind:'flat',rect:[0,-3,10,16],plate:9,overhang:0},
   {id:'right',level:'L',kind:'flat',rect:[10,-3,20,16],plate:9+step,overhang:0}];
  const ts=triangles(part(await build(p),'outside'));
  assert.equal(ts.filter(t=>t.every(p=>Math.abs(p[0]-10)<1e-4)&&Math.max(...t.map(p=>p[2]))-Math.min(...t.map(p=>p[2]))>1e-5).length,0,'continuous roof has no internal wall');
 }
});
await regression('crossing roof caps and one-sided wall-top split have outward closed risers',async()=>{
 for(const [plate,flat,crossing] of [[9,11,true],[11,10,false]]){
  const p=plan('flush',true),b=p.buildings[0];smooth(b);
  b.roof.sections=[
   {id:'sloped',level:'L',kind:'shed',low_side:'y0',rect:[0,-3,10,16],plate,pitch:12,overhang:0},
   {id:'flat',level:'L',kind:'flat',rect:[10,-3,20,16],plate:flat,pitch:0,overhang:0}];
  const ts=triangles(part(await build(p),'outside'));
  const delta=y=>Math.min(12,plate+y+3-ROOF_THICKNESS*Math.sqrt(2))-(flat-ROOF_THICKNESS);
  if(crossing)assert.ok(delta(-2)*delta(0)<0,'cap heights cross on their shared edge');
  const risers=ts.filter(t=>t.every(p=>Math.abs(p[0]-10)<1e-4)&&Math.abs((t[1][1]-t[0][1])*(t[2][2]-t[0][2])-(t[1][2]-t[0][2])*(t[2][1]-t[0][1]))>1e-6);
  assert.ok(risers.length>=2);
  const directions=new Set();
  for(const [a,b,c] of risers){
   const nx=(b[1]-a[1])*(c[2]-a[2])-(b[2]-a[2])*(c[1]-a[1]),y=(a[1]+b[1]+c[1])/3;
   assert.ok(nx*delta(y)>0,'riser faces the lower cap');directions.add(Math.sign(nx));
  }
  if(crossing)assert.equal(directions.size,2,'both sides of the crossing have an outward riser');
  else {
   const clipped=ts.flat().filter(p=>Math.abs(p[0]-10)<1e-4&&Math.abs(p[2]-12)<1e-4&&p[1]<-1e-4&&p[1]>-2+1e-4);
   assert.ok(clipped.length,'wall top splits the sloped side within the shared seam');
  }
  const points=ts.flat(),edges=new Map(),key=p=>p.map(v=>Math.round(v*1e4)).join(',');
  for(const t of ts)for(let i=0;i<3;i++){
   const a=t[i],b=t[(i+1)%3],d=b.map((v,k)=>v-a[k]),len2=d.reduce((s,v)=>s+v*v,0);if(len2<1e-12)continue;
   const cuts=[0,1];for(const p of points){const u=p.reduce((s,v,k)=>s+(v-a[k])*d[k],0)/len2;
    if(u>1e-5&&u<1-1e-5&&p.every((v,k)=>Math.abs(v-a[k]-u*d[k])<1e-4))cuts.push(u);}
   const sorted=[...new Set(cuts.map(u=>Math.round(u*1e9)/1e9))].sort((a,b)=>a-b);
   for(let j=1;j<sorted.length;j++){
    const c=a.map((v,k)=>v+sorted[j-1]*d[k]),e=a.map((v,k)=>v+sorted[j]*d[k]);
    const k=[key(c),key(e)].sort().join('|'),row=edges.get(k)||{a:c,b:e,n:0};row.n++;edges.set(k,row);
   }
  }
  for(const {a,b,n} of edges.values())assert.equal(n,Math.abs(a[1])<1e-4&&Math.abs(b[1])<1e-4?1:2,`open crossed/split edge ${key(a)} -> ${key(b)}`);
 }
});
await regression('all flush jamb and lintel triangles use firebox material',async()=>{
 for(const thickness of [.5,.005,0]){
  const p=plan('flush',true);p.buildings[0].walls[0].thickness=thickness;
  const o=await build(p);
  assert.equal(triangles(part(o,'surround')).filter(openingFace).length,0,'surround material on opening face');
  const faces=triangles(part(o,'firebox')).filter(openingFace);assert.ok(faces.length>=6,'both jambs and whole lintel');
  for(const [axis,value] of [[0,8.5],[0,11.5],[2,5.625]])assert.ok(faces.filter(t=>t.every(p=>Math.abs(p[axis]-value)<1e-4)).length>=2);
 }
});
for(const [ridge,overhang] of [['y',1],['x',.5]])for(const model of [false,true])await regression(`opening raycasts exclude outside ${ridge}/${overhang}/${model}`,async()=>{
 const p=plan('flush',true),b=p.buildings[0];Object.assign(b.roof.sections[0],{ridge,overhang});smooth(b);
 if(model)b.fireplaces[0].model='unavailable-insert';
 const o=await build(p),rows=part(o,'outside');o.root.updateMatrixWorld(true);
 for(const row of rows)row.material.side=THREE.DoubleSide;
 const point=p=>new THREE.Vector3(p[0]*FT,p[2]*FT,-p[1]*FT);
 for(const [a,b] of [[[8.6,.1,4.5],[11.4,.1,4.5]],[[9,.4,4.5],[9,-.8,4.5]],[[9.3,.4,3.5],[10.7,-.8,5.2]],[[10.2,.4,5],[10.4,-.8,4]]]){
  const start=point(a),delta=point(b).sub(start),ray=new THREE.Raycaster(start,delta.clone().normalize(),0,delta.length());
  assert.equal(ray.intersectObjects(rows,false).length,0,`Outside blocks opening ${a} -> ${b}`);
 }
});
await regression('flush surround stays in wall except inset recess lining',async()=>{
 for(const model of [false,true]){
  const p=plan('flush',true),b=p.buildings[0];smooth(b);if(model)b.fireplaces[0].model='unavailable-insert';
  const o=await build(p),inside=triangles(part(o,'surround')),outside=triangles(part(o,'outside'));
  for(const t of inside)for(const [x,y,z] of t)if(y<-1e-4)assert.ok(x>7+1e-4&&x<13-1e-4&&z>=3.125-1e-4&&z<=5.625+1e-4,`full-width surround behind wall: ${x},${y},${z}`);
  // Compare vertical planes with overlapping positive-area rectangles, not just matching vertices.
  const rect=(t,axis)=>[Math.min(...t.map(p=>p[axis])),Math.max(...t.map(p=>p[axis]))];
  for(const a of inside)for(const b of outside)for(const axis of [0,1]){
   if(!a.every(p=>Math.abs(p[axis]-a[0][axis])<1e-4)||!b.every(p=>Math.abs(p[axis]-a[0][axis])<1e-4))continue;
   const axes=[0,1,2].filter(k=>k!==axis);
   assert.ok(!axes.every(k=>{const u=rect(a,k),v=rect(b,k);return Math.min(u[1],v[1])-Math.max(u[0],v[0])>1e-4;}),'coplanar surround and Outside faces');
  }
 }
});
await regression('low steep eave does not expose surround through roof',async()=>{
 const p=plan('flush',true),b=p.buildings[0];Object.assign(b.roof.sections[0],{ridge:'x',plate:8.4,pitch:12,overhang:3});smooth(b);
 const v=vertices(part(await build(p),'surround'));assert.ok(v.length);
 for(const [x,y,z] of v)assert.ok(z<=8.4+y-ROOF_THICKNESS*Math.sqrt(2)+1e-4,`surround pierces low roof: ${x},${y},${z}`);
});
for(const spec of [
 {ridge:'x',plate:12,pitch:6,overhang:1}, {ridge:'x',plate:12,pitch:6,overhang:1.95},
 {ridge:'y',plate:12,pitch:6,overhang:1,at:3.25}, {ridge:'y',plate:10,wallTop:12,pitch:12,overhang:1,at:3.5},
])for(const gutter of [false,true])await regression(`partly covered chase is one flat closed cap ${JSON.stringify(spec)}/${gutter}`,async()=>{
 const p=plan('flush',true),b=p.buildings[0];Object.assign(b.roof.sections[0],spec);smooth(b);
 b.fireplaces[0].at=spec.at??10;if(gutter)b.roof.sections[0].gutters={y0:true,y1:true,x0:true,x1:true};
 const o=await build(p),ts=triangles(part(o,'outside')),top=ts.filter(t=>Math.abs((t[1][0]-t[0][0])*(t[2][1]-t[0][1])-(t[1][1]-t[0][1])*(t[2][0]-t[0][0]))>1e-5&&t.some(p=>p[2]>3));
 assert.ok(top.length);const h=top[0][0][2];for(const t of top)for(const v of t)near(v[2],h);
 const slope=spec.pitch/12,under=(x,y)=>spec.plate+(spec.ridge==='x'?Math.min(y,16-y):Math.min(x,20-x))*slope-ROOF_THICKNESS*Math.sqrt(1+slope*slope);
 const minCovered=spec.ridge==='x'?under(10,-spec.overhang):under((spec.at??10)-3,-spec.overhang);
 assert.ok(h<=minCovered-.02+1e-4,'below whole covered roof');
 const minRoofTop=minCovered+ROOF_THICKNESS*Math.sqrt(1+slope*slope);
 assert.ok(h<=minRoofTop-.35-.02+1e-4,'below fascia bottom with clearance');
 if(gutter&&spec.ridge==='x')assert.ok(h<=minRoofTop-5/12-.02+1e-4,'below gutter bottom with clearance');
 // The exterior skin meets the buried host face at y=0. Every other edge
 // must be shared twice, including cap/side seams (no T-junctions).
 const edges=new Map(),key=p=>p.map(v=>Math.round(v*1e4)).join(',');
 for(const t of ts)for(let i=0;i<3;i++){
  const a=t[i],b=t[(i+1)%3],k=[key(a),key(b)].sort().join('|');
  const e=edges.get(k)||{a,b,n:0};e.n++;edges.set(k,e);
 }
 for(const {a,b,n} of edges.values())assert.equal(n,Math.abs(a[1])<1e-4&&Math.abs(b[1])<1e-4?1:2,`open or nonmanifold edge ${key(a)} -> ${key(b)}`);
});
await regression('chase gutter clearance uses intersecting runs in the building frame',async()=>{
 const heights=[];
 for(const [gutters,rotation,base] of [[{},0,0],[{y1:true},0,0],[{y0:true},0,0],[{y0:true},37,7]]){
  const p=plan('flush',true),b=p.buildings[0];Object.assign(b.roof.sections[0],{ridge:'x',gutters});smooth(b);
  Object.assign(b,{rotation,base,position:[-17,24]});
  heights.push(Math.max(...vertices(part(await build(p),'outside')).map(p=>p[2])));
 }
 near(heights[0],11.13);near(heights[1],heights[0]);near(heights[2],11.5-5/12-.02);near(heights[3],heights[2]);
});
for(const [ridge,overhang,vaulted] of [['x',1,false],['x',2,false],['y',1,true]])await regression(`independent chase ${ridge}/${overhang}/${vaulted}`,async()=>{
 const p=plan('flush',true,vaulted),b=p.buildings[0];Object.assign(b.roof.sections[0],{ridge,overhang});
 // Smooth finish isolates the prism from its intentionally proud battens.
 smooth(b);
 const o=await build(p),v=vertices(part(o,'outside')),under=(x,y)=>12+(ridge==='x'?Math.min(y,16-y):Math.min(x,20-x))*.5-ROOF_THICKNESS*Math.sqrt(1.25);
 assert.ok(v.length);
 for(const [x,y,z] of v){
  assert.ok(y<=1e-4,'chase sides end at outside wall face');
  const roofAbove=y>=-overhang-1e-5;
  assert.ok(z<=Math.min(12,roofAbove?under(x,y):12)+1e-4,`chase pierces roof at ${x},${y},${z}`);
 }
 o.root.updateMatrixWorld(true);
 // Probe the whole top, including either side of the eave boundary: a single
 // connected solid runs from foundation to min(wall top, actual underside).
 for(const y of [-1.99,-1.51,-1.01,-.99,-.51,-.01]){
  const ray=new THREE.Raycaster(new THREE.Vector3(10*FT,20*FT,-y*FT),new THREE.Vector3(0,-1,0));
  const hit=ray.intersectObjects(part(o,'outside'),false)[0];assert.ok(hit,'missing chase top at '+y);
  const top=overhang<2?Math.min(12,Math.min(under(10,-overhang),under(7,-overhang)+ROOF_THICKNESS*Math.sqrt(1.25)-.35)-.02):Math.min(12,under(10,y));near(hit.point.y/FT,top);
  const sideRay=new THREE.Raycaster(new THREE.Vector3(5*FT,(top-.02)*FT,-y*FT),new THREE.Vector3(1,0,0));
  assert.ok(sideRay.intersectObjects(part(o,'outside'),false).length,'gap below chase top');
 }
 // At the wall, flat-room bodies reach the ceiling while exterior chases keep the raw roof cap.
 const top=vaulted?12-ROOF_THICKNESS*Math.sqrt(1.25):12;
 if(ridge==='x')assert.ok(vertices(part(o,'upper')).some(([x,y,z])=>Math.abs(y)<1e-4&&Math.abs(z-top)<1e-4),'body/chase roof seam');
});
await regression('flush surround is proud beside and above opening',async()=>{
 const o=await build(plan('flush',true));o.root.updateMatrixWorld(true);
 for(const [x,z] of [[7.5,4.5],[10,6.3],[10,9]]){
  const ray=new THREE.Raycaster(new THREE.Vector3(x*FT,z*FT,-3*FT),new THREE.Vector3(0,0,1));
  const hits=ray.intersectObjects(o.root.children,true).filter(h=>h.object.isMesh&&!h.object.layers.isEnabled(31)&&!h.object.userData.effectFixture);
  assert.ok(hits.length);near(-hits[0].point.z/FT,.515);
  assert.ok(hits[0].object.userData.kind==='room_fireplace'||hits[0].object.userData.snapRanges?.some(r=>r.kind==='room_fireplace'));
 }
});
await regression('legacy exterior T wall trims mantel',async()=>{
 const p=plan('breast',true),b=p.buildings[0];b.fireplaces[0].at=10.25;
 b.walls.push({id:'tee',level:'L',from:[7,.5],to:[7,8],height:9,thickness:.5});
 near(Math.min(...vertices(part(await build(p),'mantel')).map(p=>p[0])),7.25);
});
await regression('breast omits buried outside draw',async()=>{
 const o=await build(plan());assert.equal(part(o,'outside').length,0);
 assert.equal((o.pieces.get('b:fire:0')||[]).filter(x=>x.isMesh&&!x.layers.isEnabled(31)).length,4);
});
await regression('vaulted hip breast omits outside draw',async()=>{
 const p=plan('breast',false,true);Object.assign(p.buildings[0].roof.sections[0],{kind:'hip',ridge:'y'});p.buildings[0].fireplaces[0].at=3.25;
 const o=await build(p);assert.equal(part(o,'outside').length,0);
 assert.equal((o.pieces.get('b:fire:0')||[]).filter(x=>x.isMesh&&!x.layers.isEnabled(31)).length,4);
});
await regression('thick flush chase has no battens in wall',async()=>{
 const p=plan('flush',true);p.buildings[0].walls[0].thickness=.75;
 const o=await build(p),v=vertices(part(o,'outside'));assert.ok(v.length);
 assert.ok(v.every(p=>p[1]<=1e-4),'Outside batten inside wall thickness');
});
await regression('room bodies retain sloped roof caps facing toward the host',async()=>{
 for(const placement of ['breast','flush']){
  const p=plan(placement,placement==='flush',true);p.buildings[0].roof.sections[0].ridge='x';
  const o=await build(p),y=placement==='flush'?.3:1;o.root.updateMatrixWorld(true);
  const ray=new THREE.Raycaster(new THREE.Vector3(10*FT,30*FT,-y*FT),new THREE.Vector3(0,-1,0));
  const hit=ray.intersectObjects(part(o,'upper'),false)[0];assert.ok(hit,'missing sloped cap '+placement);
  near(hit.point.y/FT,12+y*.5-ROOF_THICKNESS*Math.sqrt(1.25));
 }
});
await regression('uncovered flush chase stops at wall top',async()=>{
 const p=plan('flush',true);p.buildings[0].roof.sections=[];
 const v=vertices(part(await build(p),'outside'));assert.ok(v.length);near(Math.max(...v.map(p=>p[2])),12);
});
assert.deepEqual(regressions,[]);
for(const placement of ['breast','flush']) {
 const p=plan(placement,placement==='flush'),saved=structuredClone(p),o=await build(p),rows=objects(o);
 assert.ok(rows.length,'room fireplace has real meshes');assert.deepEqual(p,saved,'virtual opening does not mutate plan');
 const proxy=o.pickObjects.get('b:fire:0');assert.ok(proxy);assert.equal(proxy.userData.kind,'room_fireplace');
 assert.equal(proxy.userData.pieceId,'fire:0');assert.equal(proxy.userData.parentPieceId,'room');
 for(const row of rows) {assert.equal(row.userData.kind,'room_fireplace');assert.equal(row.userData.levelId,'L');}
 const v=vertices(rows),frame=roomFireplaceFrame(p.buildings[0],p.buildings[0].fireplaces[0]);
 near(Math.max(...v.map(p=>p[2])),12);
 if(placement==='breast') {near(Math.min(...v.map(p=>p[2])),3);assert.ok(v.every(p=>p[1]>=frame.face[1]-1e-4));
  near(Math.max(...vertices(part(o,'upper')).map(p=>p[1])),frame.face[1]+2);
  assert.equal(part(o,'upper')[0].material.color.getHexString(),'123456');
 } else {
  const outside=vertices(part(o,'outside'));assert.ok(outside.length);assert.ok(Math.min(...outside.map(p=>p[2]))<3,'chase reaches foundation');
  assert.ok(Math.min(...outside.map(p=>p[1]))<=-2,'2 ft chase plus siding battens');near(Math.max(...outside.map(p=>p[2])),12);
  // A ray from the opening front reaches its firebox, never host wall material.
  const ray=new THREE.Raycaster(new THREE.Vector3(10*FT,4.5*FT,-3*FT),new THREE.Vector3(0,0,1));
  o.root.updateMatrixWorld(true);
  const hits=ray.intersectObjects(o.root.children,true).filter(h=>h.object.isMesh&&!h.object.layers.isEnabled(31)&&!h.object.userData.effectFixture);
  assert.ok(hits.length);assert.ok(hits[0].object.userData.kind==='room_fireplace' || hits[0].object.userData.snapRanges?.some(r=>r.kind==='room_fireplace'));
  const bare=structuredClone(p);bare.buildings[0].fireplaces=[];const before=await build(bare);
  const hostRows=out=>(out.pieces.get('b:host')||[]).filter(x=>x.isMesh&&!x.layers.isEnabled(31));
  const probe=out=>ray.intersectObjects(hostRows(out),false).filter(h=>h.distance<3.25*FT);
  before.root.updateMatrixWorld(true);assert.ok(probe(before).length);assert.equal(probe(o).length,0,'wall opening cut');
 }
 const triangles=rows.reduce((n,x)=>n+(x.geometry.index?.count??x.geometry.attributes.position.count)/3,0);
 const draws=(o.pieces.get('b:fire:0')||[]).filter(x=>x.isMesh&&!x.layers.isEnabled(31)).length;
 const fire=[];o.root.traverse(x=>{if(x.isMesh&&x.userData.effectFixture)fire.push(x);});
 const fireTriangles=fire.reduce((n,x)=>n+(x.geometry.index?.count??x.geometry.attributes.position.count)/3,0);
 console.log(`COST ${placement}: draws=${draws} slotParts=${rows.length} triangles=${triangles} fireDraws=${fire.length} fireTriangles=${fireTriangles} newPrograms=0`);
 assert.equal(draws,placement==='breast'?4:5);assert.equal(triangles,placement==='breast'?88:224);
 assert.equal(fire.length,2,'shared flame and ember draws');
}
{
 const p=plan('flush',true);p.buildings[0].roof.sections[0].ridge='x';
 const o=await build(p),rows=objects(o),draws=(o.pieces.get('b:fire:0')||[]).filter(x=>x.isMesh&&!x.layers.isEnabled(31)).length;
 const count=rows.reduce((n,x)=>n+(x.geometry.index?.count??x.geometry.attributes.position.count)/3,0);
 console.log(`COST flush partly under eave: draws=${draws} slotParts=${rows.length} triangles=${count} newPrograms=0`);
 assert.equal(draws,5);assert.equal(count,224);
}
{
 const p=plan('breast',false,true),o=await build(p),v=vertices(part(o,'upper'));
 assert.ok(Math.max(...v.map(p=>p[2]))>12,'vault follows roof above level ceiling');
 const tops=v.filter(p=>p[2]>12.01);assert.ok(tops.length);
 for(const [x,y,z] of tops)near(z,12+Math.min(x,20-x)*.5-ROOF_THICKNESS*Math.sqrt(1.25));
}
{
 const p=plan(),b=p.buildings[0];b.fireplaces[0].at=3.25;
 b.walls.push({id:'corner',level:'L',from:[0,0],to:[0,16],height:9,thickness:.5});
 const o=await build(p),v=vertices(part(o,'mantel'));near(Math.min(...v.map(p=>p[0])),.25);near(Math.max(...v.map(p=>p[0])),6.25+2/12);
}
{
 const p=plan('breast',true),b=p.buildings[0];b.fireplaces[0].at=3.5;
 b.walls.push({id:'corner',level:'L',from:[0,0],to:[0,16],height:9,thickness:.5,exterior:true});
 const o=await build(p),v=vertices(part(o,'mantel'));near(Math.min(...v.map(p=>p[0])),.5);
 // A T wall meeting the middle of a host constrains the same room face.
 const t=plan();t.buildings[0].fireplaces[0].at=10.25;
 t.buildings[0].walls.push({id:'tee',level:'L',from:[7,0],to:[7,8],height:9,thickness:.5});
 near(Math.min(...vertices(part(await build(t),'mantel')).map(p=>p[0])),7.25);
}
for(const state of ['ghost','proposal','invalid']) {const p=plan();if(state==='invalid')p.buildings[0].fireplaces[0].host.wall='missing';else p.buildings[0].fireplaces[0].state=state;
 const o=await build(p);assert.equal(objects(o).length,0);}
// Flat rooms also work with no roof cells, and may set a lower room ceiling.
for(const ceiling of [undefined,7]){
 const p=plan(),b=p.buildings[0];b.roof.sections=[];b.rooms[0].floor_offset_ft=.5;
 if(ceiling!==undefined)b.rooms[0].ceiling=ceiling;
 const o=await build(p),v=vertices(objects(o));near(Math.min(...v.map(p=>p[2])),3.5);near(Math.max(...v.map(p=>p[2])),3+(ceiling??9));
}
// Real glTF loading exercises the shared fit, pending placeholder and fire point.
{
 const savedFetch=globalThis.fetch,savedBase=window.chfBase,nativeTimeout=globalThis.setTimeout;
 globalThis.ProgressEvent ||= class ProgressEvent extends Event {constructor(type,init={}){super(type,init);Object.assign(this,init);}};
 const g=new THREE.BoxGeometry(1,.8,.4).translate(0,.4,0).toNonIndexed(),pos=g.attributes.position.array,buf=Buffer.from(pos.buffer);
 const gltf=JSON.stringify({asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],
  meshes:[{primitives:[{attributes:{POSITION:0}}]}],buffers:[{uri:'data:application/octet-stream;base64,'+buf.toString('base64'),byteLength:buf.byteLength}],
  bufferViews:[{buffer:0,byteOffset:0,byteLength:buf.byteLength}],accessors:[{bufferView:0,componentType:5126,count:pos.length/3,type:'VEC3',min:[-.5,0,-.2],max:[.5,.8,.2]}]});
 let release;const gate=new Promise(r=>release=r);
 globalThis.fetch=async url=>{if((typeof url==='string'?url:url?.url||String(url)).includes('room-insert')){await gate;return new Response(gltf,{status:200,headers:{'content-type':'model/gltf+json'}});}if((typeof url==='string'?url:url?.url||String(url)).startsWith('data:'))return savedFetch(url);throw new Error('Unexpected model test fetch');};
 window.chfBase='http://localhost/';globalThis.setTimeout=(fn,ms,...args)=>nativeTimeout(fn,ms===15000?15:ms,...args);
 try{
  const p=plan('flush',true);p.buildings[0].fireplaces[0].model='room-insert';
  config.kit.manifest['room-insert']={kind:'model',files:{'room-insert.gltf':{}},size:[1,.8,.4],
   anchors:[{id:'logs',kind:'effect',effect:'fire',at:[-.25,.15,0],to:[.25,.15,0]}]};
  const {rememberImport}=await import(file('static/twin/twin_library.js'));
  rememberImport({id:'room-insert',...config.kit.manifest['room-insert']});
  const o=await build(p);assert.equal(o.buildings.get('b').model.pendingFireplaceModels.size,1);
  assert.ok((o.pieces.get('b:fire:0')||[]).some(x=>x.userData.pendingImport),'pending placeholder');
  release();
  for(let i=0;i<50&&!o.fireplaceModelFrames.has('b:fire:0');i++)await new Promise(r=>nativeTimeout(r,10));
  assert.ok(o.fireplaceModelFrames.has('b:fire:0'));assert.equal(o.buildings.get('b').model.pendingFireplaceModels.size,0);
  assert.ok(!(o.pieces.get('b:fire:0')||[]).some(x=>x.userData.pendingImport));
  assert.equal(o.effects.fixtures.length,1);assert.equal(o.effects.fixtures[0].fixture.id,'fire:0#logs');
 }finally{release();globalThis.fetch=savedFetch;globalThis.setTimeout=nativeTimeout;window.chfBase=savedBase;g.dispose();}
}
// Structural patches include room bodies and the former/new virtual wall cuts.
{
 const {structurePatch,installPatchCover}=await import(file('static/twin/structure_patch.js'));
 const {createSkyCover,writeWeatherOpen}=await import(file('static/twin/sky/sky_cover.js'));
 const {buildStructurePatch}=await import(file('static/twin/twin_generator.js'));
 const {installOpeningPatch}=await import(file('static/twin/opening_patch.js'));
 const before=plan('flush',true),after=structuredClone(before);after.buildings[0].fireplaces[0].at=12;
 const scope=structurePatch(before.buildings[0],after.buildings[0]);assert.ok(scope);assert.equal(scope.fallback,null);
 assert.ok(scope.owners.has('fire:0'));assert.ok(scope.walls.has('host'));
 const live=await build(before),cold=await build(after),entry=live.buildings.get('b');
 const patch=buildStructurePatch(after,after.buildings[0],scope,config.kit,'high',{editableLevel:'b:L',reuseMaterials:entry.model.materials,slices:{}});
 await patch.ready;
 assert.ok(patch.pickObjects.has('b:fire:0'));
 const keys=new Set([...scope.owners].map(id=>'b:'+id));installOpeningPatch(entry.model,patch,keys,{domains:entry.domains});
 const {fingerprintScene,diffFingerprints}=await import(file('static/twin/scene_parity.js'));
 installPatchCover(live.roofSurfaces.get('b'),patch.roofSurfaces.get('b'),keys);
 writeWeatherOpen(live.root,createSkyCover(after,live.roofSurfaces));
 const opts={skip:o=>o.userData.effectFixture};
 const diffs=diffFingerprints(fingerprintScene(live.root,opts),fingerprintScene(cold.root,opts));assert.deepEqual(diffs,[]);
}
console.log('PASS room geometry, ceilings, chase, cut, picks, materials, ends, skips and costs');
"""

if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    sys.exit(run(DRIVER, {'kit': kit}))
