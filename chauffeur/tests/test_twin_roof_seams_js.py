"""Real-mesh horizontal seam rays; invented fixtures and an opt-in export."""
import os
import sys
from pathlib import Path

from twin_editor_dom import PRELUDE, run_node
from roof_profile import HOOK

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const G=await import(file('static/twin/twin_generator.js'));
const R=await import(file('static/twin/twin_roof.js'));
const E=await import(file('static/twin/sky/eave_streams.js'));
const U=await import(file('static/twin/gutters.js'));
const {seamGaps}=await import(file('tests/twin_seam_probe.mjs'));
const rect=(x,y,X,Y)=>[[x,y],[X,y],[X,Y],[x,Y]];
const roof=(id,r,extra={})=>({id,roof:id,kind:'gable',rect:r,ridge:'y',plate:10.08,pitch:12,overhang:1,level:'L1',...extra});
const house=ss=>({id:'b',base:0,position:[0,0],rotation:0,
 levels:[{id:'L1',elevation:0,ceiling:10,outline:rect(0,0,22,24)}],walls:[],rooms:[],openings:[],roofs:[],
 roof:{sections:ss,flags:[],extensions:[]},porches:[],stairs:[],fixtures:[],items:[],anchors:[],lights:[]});
async function build(b){const out=G.buildTwin({buildings:[b],site:{},materials:{}},{materials:{}},'low',{viewing:true});await out.ready;return out;}
function pieceTriangles(out,bid,id){
 const result=[];
 for(const o of out.pieces.get(`${bid}:${id}`)||[]){
  if(!o.isMesh||o.layers.isEnabled(31))continue;
  const g=o.geometry,p=g.attributes.position,ii=g.index?.array||Array.from({length:p.count},(_,i)=>i);
  const ranges=o.userData.snapRanges?.filter(r=>r.pieceId===id)||[{start:0,count:ii.length}];
  for(const r of ranges)for(let t=r.start;t<r.start+r.count;t+=3)
   result.push(Array.from(ii.slice(t,t+3),i=>[p.getX(i),-p.getZ(i),p.getY(i)]));
 }
 return result;
}
function triCovers2D(tri,x,y){
 const signs=tri.map((p,i)=>{const q=tri[(i+1)%3];return (q[0]-p[0])*(y-p[1])-(q[1]-p[1])*(x-p[0]);});
 return signs.every(s=>s>=-1e-5)||signs.every(s=>s<=1e-5);
}
function assertDormerClipped(out,b,dormerId,parentId,label){
 const sections=out.roofSurfaces.get(b.id).sections;
 const parent=sections.find(s=>s.id===parentId);
 const dormer=sections.find(s=>s.id===dormerId);
 assert.ok(parent&&dormer,`${label}: parent and dormer sections exist`);
 const dormerTris=pieceTriangles(out,b.id,dormerId);
 assert.ok(dormerTris.length>0,`${label}: dormer has drawn triangles`);
 let worst=0,worstAt=null;
 for(const tri of dormerTris){
  const mid=[0,1,2].map(k=>(tri[0][k]+tri[1][k]+tri[2][k])/3);
  const samples=[...tri,mid,
   ...tri.map((p,i)=>p.map((v,k)=>(v+tri[(i+1)%3][k])/2)),
   ...tri.map(p=>p.map((v,k)=>v*.999+mid[k]*.001))];
  for(const p of samples){
   const pz=R.sectionHeight(parent,p[0],p[1]);
   if(pz!==null&&pz-p[2]>worst){worst=pz-p[2];worstAt={p,pz};}
  }
 }
 assert.ok(worst<=1e-3,`${label}: dormer triangle drops ${worst.toFixed(4)} ft below parent at ${JSON.stringify(worstAt)}`);
 // Parent's drawn top skin under the dormer footprint stays closed.
 const parentPlanes=R.planes(parent);
 const planeZ=(x,y)=>Math.min(...parentPlanes.map(q=>q[0]*x+q[1]*y+q[2]));
 const parentTop=pieceTriangles(out,b.id,parentId).filter(tri=>{
  const area=Math.abs((tri[1][0]-tri[0][0])*(tri[2][1]-tri[0][1])-(tri[1][1]-tri[0][1])*(tri[2][0]-tri[0][0]))/2;
  if(area<=1e-7)return false;
  const mid=[0,1,2].map(k=>(tri[0][k]+tri[1][k]+tri[2][k])/3);
  const pmz=R.sectionHeight(parent,mid[0],mid[1]);
  return pmz!==null&&Math.abs(mid[2]-pmz)<1e-3&&tri.every(p=>Math.abs(p[2]-planeZ(p[0],p[1]))<1e-3);
 });
 assert.ok(parentTop.length>0,`${label}: parent has drawn top-skin triangles`);
 const [dx0,dy0,dx1,dy1]=dormer.rect;
 let checked=0;
 for(const fx of [.2,.5,.8])for(const fy of [.15,.5,.85]){
  const x=dx0+(dx1-dx0)*fx,y=dy0+(dy1-dy0)*fy;
  if(R.sectionHeight(parent,x,y)===null)continue;
  checked++;
  assert.ok(parentTop.some(tri=>triCovers2D(tri,x,y)),`${label}: parent top skin closed under dormer at (${x.toFixed(2)},${y.toFixed(2)})`);
 }
 assert.ok(checked>=6,`${label}: checked multiple parent samples under dormer`);
 return {dormerTris:dormerTris.length,worst};
}
const bay=()=>house([roof('front',[0.0033333333333,.5833333333333,22,24]),
 roof('bay',[6,0,16,1],{kind:'hip',ridge:'x',plate:10,pitch:6})]);
await test('bay hip overhang meets the gable across the open wall',async()=>{
 const b=bay(),out=await build(b),gaps=seamGaps(out,b).filter(g=>g.roof==='bay'&&g.against==='front:gable:0');
 if(input.noCarry)assert.ok(gaps.length,'negative control must find the missing carried siding');
 else assert.deepEqual(gaps,[]);
});
await test('shed against a taller wall is closed',async()=>{
 const b=house([roof('shed',[0,0,8,12],{kind:'shed',low_side:'x1',pitch:3,plate:8,overhang:0,
  support:{kind:'bracket',count:0}})]);
 b.levels[0].outline=rect(-8,0,0,12);
 b.walls=[{id:'back',from:[0,0],to:[0,12],level:'L1',height:13,thickness:.5,exterior:true}];
 const out=await build(b);assert.deepEqual(seamGaps(out,b),[]);
 const sides=new Map();out.root.traverse(o=>{if(o.isMesh)sides.set(o.material,o.material.side);});
 const walls=out.pieces.get('b:back').filter(o=>o.isMesh&&!o.layers.isEnabled(31));
 const visibility=walls.map(o=>o.visible);walls.forEach(o=>o.visible=false);
 assert.ok(seamGaps(out,b).some(g=>g.against==='back'),'missing wall must produce seam misses');
 walls.forEach((o,i)=>o.visible=visibility[i]);
 for(const [m,side] of sides)assert.equal(m.side,side,'probe restores material sides');
});
await test('translated rotated bay rays use scene transforms and the derived base',async()=>{
 const b=bay();b.position=[37,-14];b.rotation=31;b.base=7;
 const out=await build(b),gaps=seamGaps(out,b).filter(g=>g.roof==='bay'&&g.against==='front:gable:0');
 if(input.noCarry)assert.ok(gaps.length);else assert.deepEqual(gaps,[]);
});
await test('dormer clipped by parent roof; parent stays closed and seams stay clean',async()=>{
 const parent=roof('parent',[0,0,20,24],{ridge:'x',pitch:7,plate:16});
 const b=house([parent,roof('dormer',[6,0,14,12],{roof:'parent',plate:16,pitch:10})]);
 const out=await build(b);
 assertDormerClipped(out,b,'dormer','parent','invented dormer');
 assert.deepEqual(seamGaps(out,b).filter(g=>g.roof==='dormer'),[]);
});
await test('dormer gutters and rain never run under parent roof',async()=>{
 const FT=.3048;
 // Flush dormer: side eaves lie completely beneath parent, so 0 eaves and 0 gutters.
 const flushParent=roof('parent',[0,0,20,24],{ridge:'x',pitch:7,plate:16,gutters:{y0:true,y1:true}});
 const flushDormer=roof('dormer',[6,0,14,12],{roof:'parent',plate:16,pitch:10,gutters:{x0:true,x1:true}});
 const bFlush=house([flushParent,flushDormer]),pFlush={buildings:[bFlush],site:{},materials:{}};
 const outFlush=await build(bFlush);
 for(const roofs of [null,outFlush.roofSurfaces]){
  assert.deepEqual(E.extractEaves(pFlush,roofs).filter(e=>e.section===1),[],'no hidden flush dormer eave');
  assert.deepEqual(E.eaveInstances(pFlush,roofs).instances.filter(i=>i.eave?.section===1),[],'no hidden flush dormer stream');
  assert.deepEqual(U.gutterRuns(pFlush,roofs).flatMap(r=>r.segments).filter(s=>s.edge===1||s.edge===3),[],'no hidden flush dormer gutter');
 }
 // Elevated dormer: side eaves at z=17.5 sit above parent (plate 16, pitch 12) for y<1.5 and below for y>1.5.
 const steepParent=roof('parent',[0,0,20,24],{ridge:'x',pitch:12,plate:16});
 const raisedDormer=roof('dormer',[6,0,14,12],{roof:'parent',plate:18,pitch:6,gutters:{x0:true,x1:true}});
 const bRaised=house([steepParent,raisedDormer]),pRaised={buildings:[bRaised],site:{},materials:{}};
 const outRaised=await build(bRaised);
 assertDormerClipped(outRaised,bRaised,'dormer','parent','elevated dormer');
 assert.deepEqual(seamGaps(outRaised,bRaised).filter(g=>g.roof==='dormer'),[]);
 const parentSec=outRaised.roofSurfaces.get('b').sections[0];
 const assertSegmentAboveParent=(a,c,kind)=>{
  for(const t of [0,.25,.5,.75,1]){
   const x=(a[0]+(c[0]-a[0])*t)/FT,y=-(a[2]+(c[2]-a[2])*t)/FT,z=(a[1]+(c[1]-a[1])*t)/FT;
   const pz=R.sectionHeight(parentSec,x,y);
   assert.ok(pz===null||z>=pz-1e-3,`${kind} runs below parent at (${x.toFixed(2)},${y.toFixed(2)},${z.toFixed(2)}) < ${pz}`);
  }
 };
 for(const roofs of [null,outRaised.roofSurfaces]){
  const eaves=E.extractEaves(pRaised,roofs).filter(e=>e.section===1);
  assert.ok(eaves.length>0,'exposed elevated dormer eaves exist');
  for(const e of eaves)assertSegmentAboveParent(e.a,e.b,'eave stream');
  const runs=U.gutterRuns(pRaised,roofs).flatMap(r=>r.segments).filter(s=>s.roof==='parent'&&(s.edge===1||s.edge===3));
  assert.ok(runs.length>0,'exposed elevated dormer gutters exist');
  for(const s of runs)assertSegmentAboveParent(s.a,s.b,'gutter segment');
 }
 // Without gutters, exposed elevated dormer eaves emit rain stream instances only above parent.
 const bNoGutter=house([steepParent,roof('dormer',[6,0,14,12],{roof:'parent',plate:18,pitch:6})]);
 const pNoGutter={buildings:[bNoGutter],site:{},materials:{}},outNoGutter=await build(bNoGutter);
 for(const roofs of [null,outNoGutter.roofSurfaces]){
  const inst=E.eaveInstances(pNoGutter,roofs).instances.filter(i=>i.eave?.section===1);
  assert.ok(inst.length>0,'exposed unguttered elevated dormer stream instances exist');
  for(const i of inst)assertSegmentAboveParent(i.eave.a,i.eave.b,'stream instance');
 }
});
await test('SKIPPED patio shed over gable eave: expected covered-roof gap task 3',async()=>{
 const b=house([roof('main',[0,0,30,20],{pitch:11,plate:10,gutters:{x1:true}}),
  roof('patio',[28.5,0,37,20],{kind:'shed',low_side:'x1',pitch:3,plate:10})]);
 const out=await build(b),gaps=seamGaps(out,b);
 assert.ok(Array.isArray(gaps));
 // Task 3 enables assert.deepEqual(gaps,[]) alongside the covered-part check.
 console.log('SKIP patio seam assertion until covered-roof stop (task 3); measured misses: '+gaps.length);
});
const ownerBuilt=new Map();
async function buildOwner(b){if(!ownerBuilt.has(b.id))ownerBuilt.set(b.id,await build(b));return ownerBuilt.get(b.id);}
await test('owner export front bay seam',async()=>{
 if(!input.owner){console.log('SKIP owner export absent; set TWIN_OWNER_EXPORT');return;}
 let checked=0;
 for(const b of input.owner.buildings){
  if(!b.roof.sections.some(s=>s.id==='roof:1'))continue;
  checked++;
  const out=await buildOwner(b),gaps=seamGaps(out,b).filter(g=>g.roof==='roof:1'&&g.against.includes('57976c'));
  console.log('OWNER_BAY_MISSES '+gaps.length);
  if(input.noCarry)assert.ok(gaps.length,'owner negative control must detect the absent carry');
  else assert.deepEqual(gaps,[]);
 }
 assert.equal(checked,1,'exactly one structural front bay was tested');
});
await test('owner export dormer clipped by parent upper gable',async()=>{
 if(!input.owner){console.log('SKIP owner export absent; set TWIN_OWNER_EXPORT');return;}
 let checked=0;
 for(const b of input.owner.buildings){
  const parent=b.roof.sections.find(s=>s.id?.includes('923d34')&&!s.dormer_of);
  if(!parent)continue;
  const dormer=b.roof.sections.find(s=>s.roof===parent.id&&s.id!==parent.id);
  assert.ok(dormer,'main house dormer on 923d34 exists');
  checked++;
  const out=await buildOwner(b);
  const stats=assertDormerClipped(out,b,dormer.id,parent.id,'owner dormer');
  console.log('OWNER_DORMER_STATS '+JSON.stringify(stats));
 }
 assert.equal(checked,1,'exactly one owner dormer on 923d34 was tested');
});
finish();
"""


if __name__ == '__main__':
    owner = None
    owner_path = os.environ.get('TWIN_OWNER_EXPORT')
    if owner_path and Path(owner_path).is_file():
        sys.path.insert(0, str(ROOT))
        from test_twin_flat_ceilings_js import owner_plan
        owner = owner_plan(owner_path)
    payload = {'root': ROOT.as_posix(), 'owner': owner}
    for no_carry in (False, True):
        driver = DRIVER
        if no_carry:
            # Mutation only in Node's in-memory module loader: saved production
            # code stays untouched. A passing baseline alone cannot prove that
            # the rays actually interrogate the carried siding.
            source = (ROOT / 'static/twin/twin_roof.js').read_text(encoding='utf-8')
            needle = 'if (floor !== null) for (let j = 0; j < sections.length; j++)'
            assert source.count(needle) == 1
            payload.update(noCarry=True, roofSources={
                'static/twin/twin_roof.js': source.replace(needle, 'if (false) for (let j = 0; j < sections.length; j++)')})
            driver = driver.replace('const ALL = [];', HOOK + '\nconst ALL = [];')
        print('NEGATIVE CONTROL (carry removed in memory)' if no_carry else 'NORMAL BUILD')
        code, output = run_node(driver, payload, timeout=180)
        print(output)
        if code:
            raise SystemExit(code)
