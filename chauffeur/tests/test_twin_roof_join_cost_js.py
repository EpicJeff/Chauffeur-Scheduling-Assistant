"""Roof joins: real scene byte parity off the join and rebuild-local cold work."""
import json
from pathlib import Path

from twin_editor_dom import PRELUDE, run_node
from roof_profile import HOOK, instrument

ROOT = Path(__file__).resolve().parents[1]
SETUP = r"""
globalThis.__roofProfile={};
const THREE=await import('three');
const G=await import(file('static/twin/twin_generator.js'));
const E=await import(file('static/twin/sky/eave_streams.js'));
const R=await import(file('static/twin/twin_roof.js'));
const U=await import(file('static/twin/gutters.js'));
const {createHash}=await import('node:crypto');
const rect=(x,y,X,Y)=>[[x,y],[X,y],[X,Y],[x,Y]];
const section=(id,r,extra={})=>({id,roof:id,level:'L1',kind:'gable',rect:r,ridge:'y',plate:10,pitch:6,overhang:0,...extra});
const house=()=>({id:'b',base:0,position:[0,0],rotation:0,materials:{},
 levels:[{id:'L1',elevation:0,ceiling:8,outline:rect(0,0,20,20)}],
 walls:[],rooms:[],roof:{sections:[section('house',[0,0,20,20])],flags:[],extensions:[]},
 roofs:[],porches:[],stairs:[],fixtures:[],items:[],lights:[],anchors:[],openings:[]});
const supported=(r,extra={})=>section('box',r,{kind:'flat',pitch:0,plate:9,fascia:true,
 thickness_ft:.4,support:{kind:'post',count:0},underside:{kind:'flat',drop_ft:.5},
 ends:{0:'closed',1:'closed',2:'closed',3:'closed'},...extra});
const plan=b=>({buildings:[b],materials:{},site:{}});
async function build(b){const out=G.buildTwin(plan(b),{materials:{}},'high',{viewing:true});await out.ready;return out;}
const hash=a=>a?createHash('sha256').update(Buffer.from(a.array.buffer,a.array.byteOffset,a.array.byteLength)).digest('hex'):null;
const signature=out=>{const rows=[];out.root.traverse(o=>{if(o.isMesh)rows.push([
 o.name,o.layers.mask,o.material.name,o.material.side,o.material.transparent,o.material.opacity,
 Object.entries(o.geometry.attributes).map(([name,a])=>[name,a.itemSize,a.normalized,hash(a)]),hash(o.geometry.index),
 o.geometry.groups,o.userData.snapRanges]);});return rows;};
"""

DRIVER = PRELUDE.replace('const ALL = [];', HOOK + '\nconst ALL = [];') + SETUP + r"""
globalThis.__roofJoinDisabledForTests = !!input.joinOff;
if(input.signatures){
 const signatures=[];
 for(const kind of ['flat','shed','gable']){
  const b=house();b.roof.sections.push(supported([30,2,38,18],{kind,pitch:kind==='flat'?0:3,low_side:'x1'}));
  signatures.push(signature(await build(b)));
 }
 console.log('SIGNATURES '+JSON.stringify(signatures));
}else{
 await test('nonoverlapping buildings run no solid cuts or shell repair',async()=>{
  const b=house();b.roof.sections.push(supported([30,2,38,18]));globalThis.__roofProfile={};
  await build(b);
  assert.equal(globalThis.__roofProfile.joinedSections[1],1,'one extension pass per building');
  assert.equal(globalThis.__roofProfile.dormerParentsMap[1],1,'one dormer parent lookup per building');
  for(const name of ['solidPieces','roofRemovedPolygons','trimRoofPart','splitRoofEdges','roofValleyEdge','visibleRoofAt','isDormerOf','clipTrianglesAboveSections','createSectionClipper'])
   assert.equal(globalThis.__roofProfile[name]?.[1]||0,0,name+' must stay cold');
 });
 await test('split roof partitions run no dormer relationship scans',async()=>{
  // to_sections splits an L roof into ordinary~1, ordinary~2 sharing roof 'ordinary'.
  const parts=[];for(let k=0;k<12;k++)for(const n of [1,2])
   parts.push({...section('r'+k+'~'+n,[k*30,n*10,k*30+20,n*10+8]),roof:'r'+k});
  globalThis.__roofProfile={};
  assert.equal(R.dormerParentsMap(parts),null);
  assert.equal(globalThis.__roofProfile.isDormerOf?.[1]||0,0,'no relationship checks without a dormer');
 });
 await test('box assembly uses recorded cuts once and keeps its outside ceiling',async()=>{
  const b=house();b.roof.sections.push(supported([18,2,28,18]));globalThis.__roofProfile={};
  const out=await build(b),m=out.roofSurfaces.get('b');
  assert.equal(globalThis.__roofProfile.roofRemovedPolygons[1],1);
  assert.ok(globalThis.__roofProfile.trimRoofPart[1]>0);
  const roof=R.roofSolids(b.roof.sections,{retainLower:true,interior:()=>[rect(0,0,20,20)]});
  const removed=R.roofRemovedPolygons(b.roof.sections,roof);
  const area=poly=>Math.abs(poly.reduce((v,p,i)=>{const q=poly[(i+1)%poly.length];return v+p[0]*q[1]-p[1]*q[0];},0))/2;
  assert.ok(Math.abs(removed.reduce((n,p)=>n+area(p),0)-32)<1e-6,'only the 2 x 16 ft overdraw is removed');
  assert.ok(m.section.includes(1),'outside slab survives');
 });
 await test('cold stream rebuild computes each building mesh once and observes later edits',()=>{
  const b=house();b.roof.sections.push(supported([18,2,28,18]));globalThis.__roofProfile={};
  const p=plan(b),a=E.eaveInstances(p);
  assert.equal(globalThis.__roofProfile['eave_streams.buildingRoofMesh'][1],1);
  b.roof.sections[0].rect[2]=22;globalThis.__roofProfile={};
  const next=E.eaveInstances(p);
  assert.equal(globalThis.__roofProfile['eave_streams.buildingRoofMesh'][1],1);
  assert.notDeepEqual(next,a,'in-place edits cannot reuse stale snapshots');
 });
 await test('standalone gutter rebuild computes each building mesh once',()=>{
  const b=house();b.roof.sections[0].gutters={y0:true,y1:true};globalThis.__roofProfile={};
  U._gutterPlacementStats.clearCache();U.gutterPlacement(plan(b));
  assert.equal(globalThis.__roofProfile['eave_streams.buildingRoofMesh'][1],1);
 });
 finish();
}
"""


def main():
    rows = []
    paths = ['static/twin/' + p for p in ('twin_roof.js', 'twin_generator.js', 'gutters.js', 'sky/eave_streams.js')]
    profiled, wrapped = instrument({p: (ROOT / p).read_text(encoding='utf-8') for p in paths})
    expected = {'joinedSections', 'solidPieces', 'roofRemovedPolygons', 'trimRoofPart', 'splitRoofEdges', 'roofValleyEdge', 'visibleRoofAt'}
    assert expected <= wrapped, f'Missing profiling wrappers: {expected - wrapped}'
    for join_off in (True, False):
        code, output = run_node(DRIVER, dict(root=ROOT.as_posix(), roofSources=profiled, joinOff=join_off,
                                            signatures=True), timeout=120)
        if code:
            print(output)
            return code
        rows.append(json.loads(next(line[11:] for line in output.splitlines() if line.startswith('SIGNATURES '))))
    assert rows[0] == rows[1], 'nonoverlapping flat, shed and gable full-scene buffers must stay byte-identical'
    print('  ok   nonoverlapping flat, shed and gable full-scene buffers equal with join off and on')
    code, output = run_node(DRIVER, dict(root=ROOT.as_posix(), roofSources=profiled), timeout=120)
    print(output)
    return code


if __name__ == '__main__':
    raise SystemExit(main())
