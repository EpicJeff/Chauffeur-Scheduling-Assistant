"""Lowest-roof wall tops and closed gable carries, using invented plans only."""
from pathlib import Path
import subprocess

from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
SETUP = PRELUDE + r"""
const R=await import(file('static/twin/twin_roof.js'));
const G=await import(file('static/twin/twin_generator.js'));
const rect=(x,y,X,Y)=>[[x,y],[X,y],[X,Y],[x,Y]];
const roof=(id,r,extra={})=>({id,roof:id,kind:'gable',rect:r,ridge:'y',plate:10.08,pitch:12,overhang:1,level:'L1',...extra});
const wall=(id,from,to,extra={})=>({id,from,to,level:'L1',height:10,thickness:.5,exterior:true,state:'settled',...extra});
const fixture=()=>({id:'b',base:0,position:[0,0],rotation:0,
 levels:[{id:'L1',elevation:0,ceiling:10,outline:rect(0,0,20,20)}],
 walls:[wall('bay',[5,0],[15,0])],rooms:[],openings:[],roofs:[],porches:[],stairs:[],fixtures:[],items:[],anchors:[],lights:[],
 roof:{sections:[roof('high',[0,.6,20,20]),roof('low',[5,0,15,8],{kind:'hip',plate:10,pitch:4,overhang:0})],flags:[],extensions:[]}});
async function build(b,module=G,extra={}){const out=module.buildTwin({buildings:[b],site:{},materials:{},...extra},{materials:{}},'low',{});await out.ready;return out;}
function triangles(out,ids,domain=null){const result=[];
 for(const id of ids)for(const o of out.pieces.get('b:'+id)||[]){
  if(!o.isMesh||o.layers.isEnabled(31))continue;
  if(domain&&o.parent?.name!=='b:'+domain)continue;
  const p=o.geometry.attributes.position,ii=o.geometry.index?.array||Array.from({length:p.count},(_,i)=>i);
  const ranges=o.userData.snapRanges?.filter(r=>r.pieceId===id)||[{start:0,count:ii.length}];
  for(const range of ranges)for(let t=range.start;t<range.start+range.count;t+=3)
   result.push(Array.from(ii.slice(t,t+3),i=>[p.getX(i),-p.getZ(i),p.getY(i)]));
 }return result;
}
// Expectations read the roofs the generator keeps: same-storey tucks removed.
const tucked=b=>R.tuckedSections(R.joinedSections(b.roof.sections),b.levels,b.roof.sections);
const near=(a,b,msg='')=>assert.ok(Math.abs(a-b)<2e-4,`${msg}: ${a} != ${b}`);
function covers(tris,x,y,z){return tris.some(t=>{
 if(!t.every(p=>Math.abs(p[1]-y)<1e-4))return false;
 const signs=t.map((p,i)=>{const q=t[(i+1)%3];return (q[0]-p[0])*(z-p[2])-(q[2]-p[2])*(x-p[0]);});
 const area=(t[1][0]-t[0][0])*(t[2][2]-t[0][2])-(t[1][2]-t[0][2])*(t[2][0]-t[0][0]);
 return Math.abs(area)>1e-7&&(signs.every(s=>s>=-1e-5)||signs.every(s=>s<=1e-5));
 });}
function overlapArea(a,b,y){
 if(![...a,...b].every(p=>Math.abs(p[1]-y)<1e-4))return 0;
 let poly=a.map(p=>[p[0],p[2]]);const clip=b.map(p=>[p[0],p[2]]);
 const cross=(a,b,c)=>(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
 const sign=Math.sign(cross(...clip));if(!sign)return 0;
 for(let i=0;i<3&&poly.length;i++){
  const next=[],a=clip[i],b=clip[(i+1)%3];let p=poly.at(-1),dp=sign*cross(a,b,p);
  for(const q of poly){const dq=sign*cross(a,b,q);
   if((dp>=0)!==(dq>=0))next.push(p.map((v,k)=>v+dp/(dp-dq)*(q[k]-v)));
   if(dq>=0)next.push(q);p=q;dp=dq;
  }poly=next;
 }
 return Math.abs(poly.reduce((sum,p,i)=>{const q=poly[(i+1)%poly.length];return sum+p[0]*q[1]-p[1]*q[0];},0))/2;
}
function surfaceTop(tris,x,y){const hits=[];
 for(const t of tris){if(!t.every(p=>Math.abs(p[1]-y)<1e-4))continue;
  for(let i=0;i<3;i++){const a=t[i],b=t[(i+1)%3];if(Math.abs(a[0]-b[0])<1e-8)continue;
   const u=(x-a[0])/(b[0]-a[0]);if(u>=-1e-6&&u<=1+1e-6)hits.push(a[2]+u*(b[2]-a[2]));}
 }assert.ok(hits.length,'sample hits actual wall face');return Math.max(...hits);}
// Both complete pre-change modules come from the named baseline commit.
registerHooks({resolve(spec,ctx,next){
 if(spec==='pre-volumes-generator')return {url:file('static/twin/twin_generator.js')+'?preVolumes',shortCircuit:true};
 if(ctx.parentURL?.endsWith('?preVolumes')&&spec==='./twin_roof.js')return {url:file('static/twin/twin_roof.js')+'?preVolumes',shortCircuit:true};
 if(spec==='old-wall-generator')return {url:file('static/twin/twin_generator.js')+'?baseline',shortCircuit:true};
 if(ctx.parentURL?.endsWith('?baseline')&&spec==='./twin_roof.js')return {url:file('static/twin/twin_roof.js')+'?baseline',shortCircuit:true};
 return next(spec,ctx);},load(url,ctx,next){
 if(!url.endsWith('?baseline')&&!url.endsWith('?preVolumes'))return next(url,ctx);
 const name=url.includes('twin_generator.js')?'twin_generator.js':'twin_roof.js';
 return {format:'module',source:(url.endsWith('?preVolumes')?input.preVolumes:input.baseline)[name],shortCircuit:true};}});
const old=await import('old-wall-generator');
const preVolumes=await import('pre-volumes-generator');
function buffers(out,id){return (out.pieces.get('b:'+id)||[]).filter(o=>o.isMesh&&!o.layers.isEnabled(31)).map(o=>
 [...Object.entries(o.geometry.attributes),['index',o.geometry.index]].filter(([,a])=>a).map(([name,a])=>[name,Buffer.from(a.array.buffer,a.array.byteOffset,a.array.byteLength).toString('hex')]));}
"""

DRIVER = SETUP + r"""
for(const variant of ['stacked','thin-upper','thick-upper','cantilever','setback','wall-less','gambrel-flush','gambrel-inset'])
await test('hand-made byte parity before task 27: '+variant,async()=>{
 const b=fixture(),gambrel=variant.startsWith('gambrel');
 const upper=variant==='cantilever'?rect(0,-2,20,18):variant==='setback'?rect(1,1,19,19):variant==='gambrel-inset'?rect(0,2,20,18):rect(0,0,20,20);
 b.levels=[{id:'L1',elevation:0,ceiling:9,outline:rect(0,0,20,20)},
  {id:'L2',elevation:9,ceiling:gambrel?5:9,outline:gambrel?rect(0,0,20,20):upper,...(gambrel?{half:true}:{})}];
 const ring=(p,level,thickness,height)=>p.map((from,i)=>{
  const to=p[(i+1)%p.length],dx=to[0]-from[0],dy=to[1]-from[1],len=Math.hypot(dx,dy),n=[-dy/len*thickness/2,dx/len*thickness/2];
  return wall(level+'w'+i,from,to,{level,height,thickness,faces:{left:{},right:{}},
   footprint:[from.map((v,k)=>v+n[k]),to.map((v,k)=>v+n[k]),to.map((v,k)=>v-n[k]),from.map((v,k)=>v-n[k])]});
 });
 b.walls=[...ring(b.levels[0].outline,'L1',.5,9),...(variant==='wall-less'?[]:ring(upper,'L2',variant==='thin-upper'?.35:variant==='thick-upper'?.7:.5,gambrel?5:9))];
 b.roof.sections=[roof('top',[0,0,20,20],{level:'L2',plate:gambrel?9:18,pitch:6,overhang:0,
  ...(gambrel?{gambrel:{break_ft:4,lower_pitch:18}}:{})})];
 const out=await build(b),before=await build(b,preVolumes);
 assert.ok(buffers(before,'floor:L2').length,'actual upper slab buffers compared');
 assert.ok(buffers(before,'top').length,'actual roof and gable buffers compared');
 const ids=[...b.walls.map(w=>w.id),...b.levels.map(l=>'floor:'+l.id),'top'];
 for(const id of ids){
  assert.deepEqual(buffers(out,id),buffers(before,id),variant+' '+id+' wall/slab/gable buffers');
  const tops=o=>triangles(o,[id]).map(t=>Math.max(...t.map(p=>p[2])));
  assert.deepEqual(tops(out),tops(before),variant+' '+id+' wall tops');
 }
 for(const built of [out,before])built.root.traverse(o=>{if(o.isMesh)o.geometry.dispose();});
});
await test('neighbourhood volume flag invalidates the building key',async()=>{
 const b=fixture(),plan={buildings:[b],site:{},materials:{},neighbourhoodType:{id:'test'}};
 const templateKey=G.buildingKey(plan,b,{materials:{}},'low');
 plan.neighbourhoodType.volume=true;
 assert.notEqual(G.buildingKey(plan,b,{materials:{}},'low'),templateKey,'volume geometry needs a distinct cache key');
});
await test('ghost and separator walls cannot continue a neighbourhood wall',async()=>{
 const b=fixture();b.levels[0].ceiling=9;
 b.levels.push({id:'L2',elevation:9,ceiling:9,outline:rect(0,0,20,20)});
 const base=wall('base',[0,0],[20,0],{height:9,footprint:[[0,.25],[20,.25],[20,-.25],[0,-.25]]});
 b.walls=[base];b.roof.sections=[roof('top',[0,0,20,20],{level:'L2',plate:18})];
 const out=await build(b,G,{neighbourhoodType:{id:'test',volume:true}});
 near(surfaceTop(triangles(out,['base']),10,.25),9,'volume branch reaches full wall height');
 const expected=buffers(out,'base');
 for(const extra of [{state:'ghost'},{kind:'separator'}]){
  b.walls=[base,{...structuredClone(base),id:'unused',level:'L2',...extra}];
  assert.deepEqual(buffers(await build(b,G,{neighbourhoodType:{id:'test',volume:true}}),'base'),expected);
 }
});
await test('bay wall takes its low hip instead of the higher overhanging gable',async()=>{
 const b=fixture(),out=await build(b),tris=triangles(out,['bay']);
 for(const x of [5.1,6.7,10,13.3,14.9])near(surfaceTop(tris,x,0),R.sectionHeight(b.roof.sections[1],x,0)-.08,'lower roof underside');
});
await test('centred exterior bay faces belong to the shallow hip through their inside face',async()=>{
 const b=fixture();b.levels[0].outline=[[0,1],[5,1],[5,0],[15,0],[15,1],[20,1],[20,20],[0,20]];
 const centred=(id,from,to)=>{
  const w=wall(id,from,to),dx=to[0]-from[0],dy=to[1]-from[1],length=Math.hypot(dx,dy);
  const offset=[-dy/length*.25,dx/length*.25];
  return {...w,footprint:[from.map((v,i)=>v+offset[i]),to.map((v,i)=>v+offset[i]),
   to.map((v,i)=>v-offset[i]),from.map((v,i)=>v-offset[i])]};
 };
 b.walls=[centred('front',[5,0],[15,0]),centred('left',[5,1],[5,0]),centred('right',[15,0],[15,1])];
 b.roof.sections[1]=roof('low',[5,0,15,1],{kind:'hip',plate:10,pitch:4,overhang:.5});
 const out=await build(b),low=b.roof.sections[1];
 for(const x of [5.1,6.7,10,13.3,14.9])for(const y of [-.25,.25])
  assert.ok(surfaceTop(triangles(out,['front']),x,y)<=R.sectionHeight(low,x,y)+1e-5,`front hip cap at ${x},${y}`);
 for(const [id,x] of [['left',5],['right',15]])for(const face of [x-.25,x+.25]){
  const turned=triangles(out,[id]).map(t=>t.map(p=>[p[1],p[0],p[2]]));
  // y >= .6 lies inside the gable's footprint, where the tucked hip is gone.
  for(const y of [.26,.5])assert.ok(surfaceTop(turned,y,face)<=R.sectionHeight(low,face,y)+1e-5,`${id} hip cap at ${face},${y}`);
 }
 await noGap(b,.6);
 const walls=triangles(out,b.walls.map(w=>w.id)),fill=triangles(out,['high'],'gableFull');
 assert.ok(fill.length,'full upper gable geometry checked independently of its hidden cutaway');
 for(let i=0;i<fill.length;i++)for(let j=i+1;j<fill.length;j++)
  assert.ok(overlapArea(fill[i],fill[j],.6)<1e-7,'upper gable has no double coverage');
 for(const y of [-.25,.25,.6])for(const a of walls)for(const c of fill)
  assert.ok(overlapArea(a,c,y)<1e-7,'centred bay and gable fill have no coplanar overlap');
});
await test('single roof wall buffers remain byte identical to heightAt',async()=>{
 for(const kind of ['gable','hip','shed']){const b=fixture();b.roof.sections=[roof('only',[0,0,20,20],{kind,low_side:'x1',plate:10})];
  const out=await build(b),before=await build(b,old);assert.deepEqual(buffers(out,'bay'),buffers(before,'bay'));
  assert.ok(triangles(out,['bay']).length,'real wall checked');}
});
async function noGap(b,y){const out=await build(b),tris=triangles(out,[...b.walls.map(w=>w.id),'high']);
 for(const x of [5.01,5.1,6,8,10,12,14,14.9,14.99]){
  const low=R.sectionHeight(b.roof.sections[1],x,y),high=R.sectionHeight(b.roof.sections[0],x,y);
  for(const z of [low+.002,low+.02,low+.06,...[.1,.3,.5,.8,.98].map(t=>low+(high-low)*t)])
   assert.ok(covers(tris,x,y,z),`open gable at (${x},${y},${z}), roof ${low}..${high}`);
 }}
await test('unowned gable meets the low roof even below its plate',()=>noGap(fixture(),.6));
await test('wall stopped by a low roof relinquishes the upper gable fill',async()=>{
 const b=fixture();b.roof.sections[0].rect[1]=0;b.walls[0].from=[0,0];b.walls[0].to=[20,0];
 await noGap(b,0);
 const out=await build(b),walls=triangles(out,['bay']),fill=triangles(out,['high']);
 for(const a of walls)for(const c of fill)assert.ok(overlapArea(a,c,0)<1e-7,'wall and gable fill have no coplanar overlap');
 for(let x=.13;x<20;x+=.37)for(let z=10.11;z<R.sectionHeight(b.roof.sections[0],x,0)-.1;z+=.43)
  assert.ok(!(covers(walls,x,0,z)&&covers(fill,x,0,z)),`double siding at ${x},${z}`);
});
await test('partly owned gable retains the window cut in its owning wall span',async()=>{
 const b=fixture();b.roof.sections[0].rect[1]=0;b.walls=[wall('bay',[0,0],[20,0])];
 b.openings=[{id:'window',section:'high',gable:'front',x:2,width:1,sill:.3,head:1.3,kind:'window'}];
 const out=await build(b);
 assert.ok(!covers(triangles(out,['bay','high']),2,0,11),'window remains open in the owned span');
 assert.ok((out.pieces.get('b:window')||[]).some(o=>o.isMesh),'window frame remains drawn');
});
await test('a partial wall leaves both single-roof gable wings filled without overlap',async()=>{
 const b=fixture();b.roof.sections=[roof('only',[0,0,20,20],{overhang:0})];
 b.walls=[wall('partial',[4,0],[16,0])];
 const out=await build(b),walls=triangles(out,['partial']),fill=triangles(out,['only'],'gableFull');
 const {Raycaster,Vector3}=await import('three');out.root.updateMatrixWorld(true);
 const targets=[...new Set(['partial','only'].flatMap(id=>out.pieces.get('b:'+id)||[]))]
  .filter(o=>o.isMesh&&!o.layers.isEnabled(31)&&o.parent?.name!=='b:gableCut');
 assert.ok(fill.length,'actual full-view gable fill checked');
 for(const x of [.1,2,3.99,4,4.01,15.99,16,16.01,18,19.9]){
  const top=R.sectionHeight(b.roof.sections[0],x,0);
  for(const z of [10.09,10.08+(top-10.08)*.5,top-.1]){
   if(z<10.08)continue;
   assert.ok(covers(walls,x,0,z)||covers(fill,x,0,z),`outside gap at ${x},${z}`);
   const ray=new Raycaster(new Vector3(x*.3048,z*.3048,5*.3048),new Vector3(0,0,-1));
   assert.ok(ray.intersectObjects(targets,false).some(h=>Math.abs(h.distance-5*.3048)<1e-4),`outside ray reaches siding at ${x},${z}`);
  }
 }
 for(const x of [2,3.99,16.01,18])assert.ok(covers(fill,x,0,10.5),'released wing is filled');
 for(const x of [4.01,10,15.99])assert.ok(!covers(fill,x,0,11),'wall span has no fill');
 for(const a of walls)for(const c of fill)assert.ok(overlapArea(a,c,0)<1e-7,'no coplanar wall/fill overlap');
});
await test('a shed grown strip does not claim a wall outside its authored footprint',async()=>{
 const b=fixture();b.levels[0].outline=rect(0,-1,38,23);
 b.roof.sections=[roof('main',[0,0,31,22],{plate:10,pitch:11,overhang:1}),
  roof('shed',[29.5,-1,38,23],{kind:'shed',low_side:'x1',plate:10,pitch:3,overhang:1}),
  roof('over',[28,0,40,22],{plate:11.9,pitch:12,overhang:1})];
 b.walls=[wall('strip',[29.39,-.75],[29.41,-.75],{thickness:.1,height:30})];
 const out=await build(b),ss=out.roofSurfaces.get('b').sections;
 assert.ok(ss[1].rect[0]<29.39,'shed actually grows across the wall');
 assert.ok(29.41<b.roof.sections[1].rect[0],'both wall faces outside authored shed');
 near(surfaceTop(triangles(out,['strip']),29.4,-.75),R.sectionHeight(ss[2],29.4,-.75)-.08,'higher overhang caps the unclaimed wall');
});
await test('gable outside the wall storey contributes its own off-centre ridge cut',async()=>{
 const b=fixture();b.walls=[wall('bay',[0,0],[20,0])];
 b.roof.sections=[roof('high',[0,0,20,20],{plate:.1,pitches:{x0:240,x1:240/19},overhang:0}),
  roof('low',[0,0,20,20],{kind:'flat',plate:10,pitch:0,overhang:0})];
 const out=await build(b);
 assert.ok(covers(triangles(out,['high']),1,0,15),'fill closes the peak missed by endpoint and midpoint samples');
});
await test('a lean-to touching one face cannot lower the eave wall, with or without overhang',async()=>{
 for(const overhang of [0,1]){
  const b=fixture();b.walls=[wall('eave',[20,0],[20,20])];
  b.roof.sections=[roof('main',[0,0,20,20],{plate:10,overhang:1}),
   roof('porch',[20,5,28,15],{kind:'shed',low_side:'x1',plate:7.5,pitch:3,overhang})];
  assert.deepEqual(buffers(await build(b),'eave'),buffers(await build(b,old),'eave'));
 }
});
await test('two roofs with no lower roof covering the wall preserve every wall buffer',async()=>{
 const b=fixture();b.walls=[wall('eave',[0,0],[0,20])];
 b.roof.sections=[roof('main',[0,0,20,20],{plate:10}),roof('remote',[30,2,38,18],{kind:'hip',plate:7.5,pitch:3})];
 assert.deepEqual(buffers(await build(b),'eave'),buffers(await build(b,old),'eave'));
});
await test('upper-storey wall behind the bay leaves no open strip at the gable plane',async()=>{
 const b=fixture();b.levels.push({id:'L2',elevation:12,ceiling:8,outline:rect(0,1,20,20)});
 b.walls.push(wall('behind',[0,1],[20,1],{level:'L2',height:8}));await noGap(b,.6);
});
await test('windowed gable also meets the lower roof below its plate',async()=>{
 const b=fixture();b.openings=[{id:'window',section:'high',gable:'front',x:10,width:2,sill:3,head:5,kind:'window'}];
 const out=await build(b),tris=triangles(out,['high']);
 for(const x of [5.01,5.1,14.9,14.99])for(const dz of [.002,.02,.04]){
  const z=R.sectionHeight(b.roof.sections[1],x,.6)+dz;assert.ok(covers(tris,x,.6,z),`windowed base gap at ${x},${z}`);
 }
});
await test('hidden hip boundaries split the wall rather than interpolating across them',async()=>{
 const b=fixture();b.walls=[wall('bay',[0,2],[20,2])];
 const tris=triangles(await build(b),['bay']);
 for(const x of [4.99,5.01,5.2,6.49,6.51,10,13.49,14.8,14.99,15.01]){
  const z=Math.min(...[2,1.5].map(y=>R.lowestRoofAbove(tucked(b),x,y,.5)))-.08;
  near(surfaceTop(tris,x,2),z,`hidden hip x=${x}`);
 }
});
await test('two sloping roofs split at their lowest-roof exchange',async()=>{
 const b=fixture();b.walls=[wall('bay',[0,0],[20,0])];
 b.roof.sections=[roof('a',[0,0,20,20],{kind:'shed',low_side:'x0',plate:8,pitch:6,overhang:0}),
  roof('b',[0,0,20,20],{kind:'shed',low_side:'x1',plate:5.3,pitch:6,overhang:0})];
 const tris=triangles(await build(b),['bay']);
 for(const x of [7.1,7.29,7.3,7.31,7.5])near(surfaceTop(tris,x,0),R.lowestRoofAbove(tucked(b),x,0,.5)-.08,'roof exchange');
});
await test('uncovered first face retains authored wall height',async()=>{
 const b=fixture();b.walls[0].height=7;
 b.roof.sections=[roof('only',[0,.25,20,20],{overhang:0})];
 near(surfaceTop(triangles(await build(b),['bay']),10,0),7,'first-face fallback');
});
await test('all-section visible envelope still caps a knee wall',async()=>{
 const b=fixture();b.levels[0].ceiling=6;b.walls[0].height=30;
 b.roof.sections=[roof('upper',[0,0,20,20],{kind:'flat',pitch:0,plate:12})];
 near(surfaceTop(triangles(await build(b),['bay']),10,0),11.92,'visible roof cap');
});
await test('upper slab still caps walls below the lowest roof',async()=>{
 const b=fixture();b.levels.push({id:'L2',elevation:8.8,ceiling:8,outline:rect(0,0,20,20)});
 near(surfaceTop(triangles(await build(b),['bay']),10,0),8,'slab underside');
});
await test('gable carry ignores a roof entirely below its supporting floor',()=>{
 const ss=[roof('upper',[0,0,20,20],{plate:20,level:'L2'}),roof('below',[5,0,15,8],{kind:'flat',plate:8,pitch:0})];
 assert.deepEqual(R.gableEnds(ss,0,11.5),R.gableEnds(ss,0),'no floating carry to a roof below this floor');
});
await test('gable carry clips a roof sloping through its supporting floor',()=>{
 const ss=[roof('upper',[0,0,20,20],{plate:20,level:'L2'}),roof('below',[5,0,15,8],{kind:'shed',plate:8,pitch:6,low_side:'x0',overhang:0})];
 const positions=R.gableEnds(ss,0,10),tris=[];
 for(let i=0;i<positions.length;i+=9)tris.push([0,3,6].map(k=>positions.slice(i+k,i+k+3)));
 assert.ok(covers(tris,10,0,11),'carry present over the above-floor part');
 assert.ok(covers(tris,14,0,13),'carry follows the rising contact');
 assert.ok(!covers(tris,8,0,11),'no carry over the below-floor part');
 assert.ok(!covers(tris,10,0,10.25),'no strip below the other roof');
 for(const t of tris)for(const p of t)assert.ok(p[2]>=10-1e-6,'no floating strip below the floor');
});
await test('interior wall between flat rooms stops at their lower ceiling',async()=>{
 const b=fixture();b.walls=[wall('inside',[10,1],[10,19],{exterior:false})];
 b.rooms=[{id:'left',level:'L1',polygon:rect(0,0,10,20)},{id:'right',level:'L1',polygon:rect(10,0,20,20)}];
 b.roof.sections=[roof('left',[0,0,10,20],{kind:'flat',plate:8.5,pitch:0,overhang:0}),roof('right',[10,0,20,20],{kind:'flat',plate:10,pitch:0,overhang:0})];
 const out=await build(b),tris=triangles(out,['inside']);near(Math.max(...tris.flat().map(p=>p[2])),8.5-.25-.02,'lower flat ceiling');
});
await test('flat interior ceilings cap a wall below a taller single roof',async()=>{
 const b=fixture();b.walls=[wall('inside',[10,1],[10,19],{exterior:false})];
 b.rooms=[{id:'left',level:'L1',polygon:rect(0,0,10,20)},{id:'right',level:'L1',polygon:rect(10,0,20,20)}];
 b.roof.sections=[roof('high',[0,0,20,20],{plate:12})];
 near(Math.max(...triangles(await build(b),['inside']).flat().map(p=>p[2])),10,'flat ceiling line');
});
await test('an offset room keeps the wall cap in the actual drawn flat ceiling plane',async()=>{
 const b=fixture();b.walls=[wall('inside',[10,1],[10,19],{exterior:false})];
 b.rooms=[{id:'left',level:'L1',polygon:rect(0,0,10,20),floor_offset_ft:-2},
  {id:'right',level:'L1',polygon:rect(10,0,20,20),floor_offset_ft:1}];
 b.roof.sections=[roof('high',[0,0,20,20],{plate:12})];
 const out=await build(b),walls=triangles(out,['inside']);
 near(Math.max(...walls.flat().map(p=>p[2])),10,'level ceiling line despite floor offsets');
 for(const id of ['left','right']){
  const ceiling=(out.pieces.get('b:'+id)||[]).filter(o=>o.isMesh&&o.userData.part==='ceiling');
  assert.ok(ceiling.length,'actual ceiling geometry present');
  for(const o of ceiling)for(let i=0;i<o.geometry.attributes.position.count;i++)near(o.geometry.attributes.position.getY(i),10,'drawn ceiling');
 }
});
finish();
"""

# Benchmark in a fresh process, so the functional cases cannot leave either
# generator with a different amount of collectible geometry or JIT warmup.
COST = SETUP + r"""
await test('24 sections and 72 walls retain exterior triangle count within 1.15x baseline time',async()=>{
 const b=fixture();b.levels[0].outline=rect(0,0,200,40);b.roof.sections=[];b.walls=[];
 for(let i=0;i<24;i++){
  const x=i*200/24,X=(i+1)*200/24;
  b.roof.sections.push(roof('r'+i,[x,0,X,40],{kind:i%2?'hip':'gable',plate:10,pitch:6,overhang:0}));
  b.walls.push(wall('front'+i,[x,0],[X,0]),wall('back'+i,[X,40],[x,40]),wall('inside'+i,[(x+X)/2,1],[(x+X)/2,39],{exterior:false}));
 }
 const count=out=>b.walls.filter(w=>w.exterior).reduce((n,w)=>n+triangles(out,[w.id]).length,0);
 const times=[[],[]],counts=[[],[]];
  for(let i=0;i<11;i++)for(const k of i%2?[1,0]:[0,1]){
  const start=performance.now(),out=await build(b,k?G:old),elapsed=performance.now()-start;
   if(i>=2){times[k].push(elapsed);counts[k].push(count(out));}
  out.root.traverse(o=>{if(o.isMesh)o.geometry.dispose();});
 }
  // Fastest of nine: machine load only ever adds time, so the minimum is the stable cost.
  const fastest=xs=>Math.min(...xs),before=fastest(times[0]),after=fastest(times[1]);
 console.log('COST '+JSON.stringify({before_ms:before,after_ms:after,ratio:after/before,before_triangles:counts[0],after_triangles:counts[1]}));
 assert.deepEqual(counts[1],counts[0],'unchanged exterior triangle count');
 assert.ok(after<=before*1.15,`build ratio ${after/before} exceeds 1.15`);
});
finish();
"""

TUCK_COST = SETUP.split('// Both complete pre-change modules')[0] + r"""
registerHooks({resolve(spec,ctx,next){
 if(spec==='tuck-off-generator')return {url:file('static/twin/twin_generator.js')+'?tuckoff',shortCircuit:true};
 if(ctx.parentURL?.endsWith('?tuckoff')&&spec==='./twin_roof.js')return {url:file('static/twin/twin_roof.js')+'?tuckoff',shortCircuit:true};
 return next(spec,ctx);},load(url,ctx,next){
 if(!url.endsWith('?tuckoff'))return next(url,ctx);
 const source=readFileSync(new URL(url),'utf8');
 return {format:'module',shortCircuit:true,source:source.replace(
  'export function tuckedSections(sections, levels, authored = sections) {',
  'export function tuckedSections(sections, levels, authored = sections) { return sections;')};
}});
const off=await import('tuck-off-generator');
await test('overlapping shed and crossing gables build within 1.15x tuck-off time',async()=>{
 const b=fixture();b.levels[0].outline=rect(0,0,70,24);
 b.roof.sections=[roof('pool',[0,0,31,22],{plate:10,pitch:11}),
  roof('patio',[29.5,0,38,22],{kind:'shed',low_side:'x1',plate:10,pitch:3}),
  roof('crossY',[42,0,62,24],{plate:10,pitch:8}),
  roof('crossX',[40,6,68,18],{ridge:'x',plate:10,pitch:10})];
 b.walls=[wall('front',[0,0],[38,0]),wall('rear',[38,22],[0,22]),
  wall('crossFront',[42,0],[62,0]),wall('crossRear',[62,24],[42,24]),
  wall('crossLeft',[40,6],[40,18]),wall('crossRight',[68,18],[68,6]),
  wall('crossInside',[50,2],[50,22],{exterior:false})];
 assert.ok(tucked(b).filter(s=>R.roofTuckPolygons(s).length).length>=3,'fixture exercises shed and crossing tucks');
 const times=[[],[]];
 for(let i=0;i<8;i++)for(const k of i%2?[1,0]:[0,1]){
  // Five builds per sample: one ~200 ms build is too short to time against machine noise.
  const start=performance.now(),outs=[];for(let r=0;r<5;r++)outs.push(await build(b,k?G:off));
  const elapsed=performance.now()-start;
  if(i)times[k].push(elapsed);
  for(const out of outs)out.root.traverse(o=>{if(o.isMesh)o.geometry.dispose();});
 }
 const fastest=xs=>Math.min(...xs),before=fastest(times[0]),after=fastest(times[1]);
 console.log('TUCK_COST '+JSON.stringify({off_ms:before,on_ms:after,ratio:after/before,samples:times}));
 assert.ok(after<=before*1.15,`tuck build ratio ${after/before} exceeds 1.15`);
});
finish();
"""

if __name__ == '__main__':
    baseline = {name: subprocess.check_output(
        ['git', 'show', f'89d9275d:chauffeur/static/twin/{name}'], cwd=ROOT,
        encoding='utf-8') for name in ('twin_generator.js', 'twin_roof.js')}
    pre_volumes = {name: subprocess.check_output(
        ['git', 'show', f'389e44f7^:chauffeur/static/twin/{name}'], cwd=ROOT,
        encoding='utf-8') for name in ('twin_generator.js', 'twin_roof.js')}
    failed = 0
    for driver in (DRIVER, COST, TUCK_COST):
        code, output = run_node(driver, {'root': ROOT.as_posix(), 'baseline': baseline, 'preVolumes': pre_volumes}, timeout=240)
        print(output)
        failed = failed or code
    if failed:
        raise SystemExit(failed)
