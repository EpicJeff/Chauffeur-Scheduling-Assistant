"""Lowest-roof wall tops and closed gable carries, using invented plans only."""
from pathlib import Path

from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const R=await import(file('static/twin/twin_roof.js'));
const G=await import(file('static/twin/twin_generator.js'));
const rect=(x,y,X,Y)=>[[x,y],[X,y],[X,Y],[x,Y]];
const roof=(id,r,extra={})=>({id,roof:id,kind:'gable',rect:r,ridge:'y',plate:10.08,pitch:12,overhang:1,level:'L1',...extra});
const wall=(id,from,to,extra={})=>({id,from,to,level:'L1',height:10,thickness:.5,exterior:true,state:'settled',...extra});
const fixture=()=>({id:'b',base:0,position:[0,0],rotation:0,
 levels:[{id:'L1',elevation:0,ceiling:10,outline:rect(0,0,20,20)}],
 walls:[wall('bay',[5,0],[15,0])],rooms:[],openings:[],roofs:[],porches:[],stairs:[],fixtures:[],items:[],anchors:[],lights:[],
 roof:{sections:[roof('high',[0,.6,20,20]),roof('low',[5,0,15,8],{kind:'hip',plate:10,pitch:4,overhang:0})],flags:[],extensions:[]}});
async function build(b,module=G){const out=module.buildTwin({buildings:[b],site:{},materials:{}},{materials:{}},'low',{});await out.ready;return out;}
function triangles(out,ids){const result=[];
 for(const id of ids)for(const o of out.pieces.get('b:'+id)||[]){
  if(!o.isMesh||o.layers.isEnabled(31))continue;
  const p=o.geometry.attributes.position,ii=o.geometry.index?.array||Array.from({length:p.count},(_,i)=>i);
  const ranges=o.userData.snapRanges?.filter(r=>r.pieceId===id)||[{start:0,count:ii.length}];
  for(const range of ranges)for(let t=range.start;t<range.start+range.count;t+=3)
   result.push(Array.from(ii.slice(t,t+3),i=>[p.getX(i),-p.getZ(i),p.getY(i)]));
 }return result;
}
const near=(a,b,msg='')=>assert.ok(Math.abs(a-b)<2e-4,`${msg}: ${a} != ${b}`);
function covers(tris,x,y,z){return tris.some(t=>{
 if(!t.every(p=>Math.abs(p[1]-y)<1e-4))return false;
 const signs=t.map((p,i)=>{const q=t[(i+1)%3];return (q[0]-p[0])*(z-p[2])-(q[2]-p[2])*(x-p[0]);});
 const area=(t[1][0]-t[0][0])*(t[2][2]-t[0][2])-(t[1][2]-t[0][2])*(t[2][0]-t[0][0]);
 return Math.abs(area)>1e-7&&(signs.every(s=>s>=-1e-5)||signs.every(s=>s<=1e-5));
 });}
function surfaceTop(tris,x,y){const hits=[];
 for(const t of tris){if(!t.every(p=>Math.abs(p[1]-y)<1e-4))continue;
  for(let i=0;i<3;i++){const a=t[i],b=t[(i+1)%3];if(Math.abs(a[0]-b[0])<1e-8)continue;
   const u=(x-a[0])/(b[0]-a[0]);if(u>=-1e-6&&u<=1+1e-6)hits.push(a[2]+u*(b[2]-a[2]));}
 }assert.ok(hits.length,'sample hits actual wall face');return Math.max(...hits);}
await test('bay wall takes its low hip instead of the higher overhanging gable',async()=>{
 const b=fixture(),out=await build(b),tris=triangles(out,['bay']);
 for(const x of [5.1,6.7,10,13.3,14.9])near(surfaceTop(tris,x,0),R.sectionHeight(b.roof.sections[1],x,0)-.08,'lower roof underside');
});
// Compare every wall vertex attribute with the old query through the real generator.
registerHooks({resolve(spec,ctx,next){return spec==='old-wall-generator'?{url:file('static/twin/twin_generator.js')+'?old-wall',shortCircuit:true}:next(spec,ctx);},
 load(url,ctx,next){if(!url.endsWith('?old-wall'))return next(url,ctx);
 const result=next(url.slice(0,-9),{...ctx,format:'module'});
 const source=result.source.toString(),anchor='lowestRoofAbove(storeyRoof.sections, ...p, l.elevation + 0.5)';
 assert.ok(source.includes(anchor),'legacy comparison replaces the actual wall query');
 return {...result,format:'module',source:source.replace(anchor,'heightAt(storeyRoof.sections, ...p)')};}});
const old=await import('old-wall-generator');
function buffers(out,id){return (out.pieces.get('b:'+id)||[]).filter(o=>o.isMesh&&!o.layers.isEnabled(31)).map(o=>
 Object.entries(o.geometry.attributes).map(([name,a])=>[name,Buffer.from(a.array.buffer,a.array.byteOffset,a.array.byteLength).toString('hex')]));}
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
  const z=Math.min(...[2,1.5].map(y=>R.lowestRoofAbove(b.roof.sections,x,y,.5)))-.08;
  near(surfaceTop(tris,x,2),z,`hidden hip x=${x}`);
 }
});
await test('two sloping roofs split at their lowest-roof exchange',async()=>{
 const b=fixture();b.walls=[wall('bay',[0,0],[20,0])];
 b.roof.sections=[roof('a',[0,0,20,20],{kind:'shed',low_side:'x0',plate:8,pitch:6,overhang:0}),
  roof('b',[0,0,20,20],{kind:'shed',low_side:'x1',plate:5.3,pitch:6,overhang:0})];
 const tris=triangles(await build(b),['bay']);
 for(const x of [7.1,7.29,7.3,7.31,7.5])near(surfaceTop(tris,x,0),R.lowestRoofAbove(b.roof.sections,x,0,.5)-.08,'roof exchange');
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
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=180)
    print(output)
    raise SystemExit(code)
