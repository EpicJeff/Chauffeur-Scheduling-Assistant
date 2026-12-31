"""Offline light files: fast freshness check, then four geometry shards."""
import json
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from twin_neighbourhood_template_gate import DRIVER_SETUP, HORIZONTAL_RAYS, template_kit, run_shards
ROOT = Path(__file__).resolve().parents[1]
BROWSER_DRIVER = DRIVER_SETUP + r"""
const fs=await import('node:fs');
const {encodeLight}=await import(file('static/twin/neighbourhood/light.js'));
const browser=await import(file('static/twin/neighbourhood/light_builder.js'));
const tool=await import(file('tools/neighbourhood_light_builder.mjs'));
assert.deepEqual(Object.keys(browser),['buildLightHouse']);
for(const template of input.templates){
 const progress=[],gaps=[],byStage={};let last=performance.now(),pauses=0,stage='start';
 const built=await browser.buildLightHouse(template,input.kit,{hash:tool.lightHash(template),
  pause:async()=>{const now=performance.now(),gap=now-last;gaps.push(gap);byStage[stage]=Math.max(byStage[stage]||0,gap);pauses++;await new Promise(r=>setTimeout(r,0));last=performance.now();},
  onProgress:value=>{stage=value;progress.push(value);}});
 const bytes=encodeLight(built),path=input.output+'/'+template.id+'.bin';fs.writeFileSync(path,bytes);
 assert.deepEqual(fs.readFileSync(path),fs.readFileSync(input.root+'/static/twin/neighbourhood/light/'+template.id+'.bin'));
 assert.ok(pauses>10,'yields inside the build');assert.ok(progress.includes('Checking wall coverage…'));
 const times=s=>Object.fromEntries(Object.entries(s).filter(([k])=>k.endsWith('_ms')||k==='build_step'));
 console.log('BROWSER_BUILD '+JSON.stringify({id:template.id,bytes:bytes.length,pauses,maxGap:Math.max(...gaps),byStage,
  stats:{full:times(built.stats.full),solid:times(built.stats.solid),roof_ms:built.stats.roof_ms,atomic_ms:built.stats.atomic_ms}}));
}
// All cancellation points use the real reducer. Track the temporary coverage
// geometries as well as the two bake sources through a small, real bake fixture.
const owned=new Set(),freed=new Set();globalThis.lightOwned=owned;globalThis.lightFreed=freed;
const stub=`import * as THREE from 'three';export async function bakeType(plan,kit,tier,options){
 options.signal?.throwIfAborted();await options.beforeExtract();
 const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute([-1,0,0,1,0,0,1,2,0,-1,2,0],3));
 g.setAttribute('normal',new THREE.Float32BufferAttribute([0,0,1,0,0,1,0,0,1,0,0,1],3));g.setAttribute('uv',new THREE.Float32BufferAttribute([0,0,1,0,1,1,0,1],2));g.setIndex([0,1,2,0,2,3]);
 g.userData={slot:{slot:'cladding',id:'test'},partRanges:[{kind:'wall_skin',start:0,count:6}]};
 globalThis.lightOwned.add(g);g.addEventListener('dispose',()=>globalThis.lightFreed.add(g));
 return {source:{test:g},stats:{},dispose(){g.dispose();}};
}`;
registerHooks({resolve(spec,ctx,next){if(spec==='./bake.js'&&ctx.parentURL.includes('light_builder.js?cancel'))return {url:'data:text/javascript,'+encodeURIComponent(stub),shortCircuit:true};return next(spec,ctx);}});
const cancellable=await import(file('static/twin/neighbourhood/light_builder.js')+'?cancel');
const setIndex=THREE.BufferGeometry.prototype.setIndex;
THREE.BufferGeometry.prototype.setIndex=function(...args){owned.add(this);this.addEventListener('dispose',()=>freed.add(this));return setIndex.apply(this,args);};
try{
 for(const stop of ['Building the house…','Building closed walls…','Joining wall faces…','Checking wall coverage…','Finishing the light house…']){
  owned.clear();freed.clear();const controller=new AbortController();let stage;
  await assert.rejects(cancellable.buildLightHouse(input.templates[0],input.kit,{hash:'test',signal:controller.signal,
   onProgress:value=>stage=value,pause:async()=>{if(stage===stop)controller.abort();}}),{name:'AbortError'});
  assert.deepEqual([...owned].filter(g=>!freed.has(g)),[],stop+' frees all geometries');
 }
 // Abort inside the coverage loop, after its temporary geometries exist.
 owned.clear();freed.clear();const controller=new AbortController();let coverage=false;
 await assert.rejects(cancellable.buildLightHouse(input.templates[0],input.kit,{hash:'test',signal:controller.signal,
  onProgress:value=>coverage=value==='Checking wall coverage…',pause:async()=>{if(coverage&&owned.size>2)controller.abort();}}),{name:'AbortError'});
 assert.deepEqual([...owned].filter(g=>!freed.has(g)),[],'coverage cancellation frees temporary geometries');
}finally{THREE.BufferGeometry.prototype.setIndex=setIndex;}
console.log('browser builder bytes, pauses and cancellation ok');
"""


def test_browser_builder():
    from twin_editor_dom import run_node
    templates = [json.loads((ROOT / f'static/twin/neighbourhood/templates/{ident}.json').read_text(encoding='utf-8'))
                 for ident in ('cape_cod_a', 'modern_box_a', 'suburban_1990s_a')]
    with tempfile.TemporaryDirectory(prefix='street-light-bytes-') as scratch:
        code, output = run_node(BROWSER_DRIVER, dict(root=ROOT.as_posix(), output=Path(scratch).as_posix(),
                                                   templates=templates, kit=template_kit()), timeout=300)
        print(output)
        assert code == 0

DRIVER = DRIVER_SETUP + HORIZONTAL_RAYS + r"""
const {decodeLight,encodeLight}=await import(file('static/twin/neighbourhood/light.js'));
const {lightHash,buildLightHouse}=await import(file('tools/neighbourhood_light_builder.mjs'));
const fs=await import('node:fs');
// Independent checks of the decoded, quantized file: sample upward cladding
// and its top edges against actual roof triangles, including sloping faces.
function roofClearance(h){
 const roof=[];
 for(const m of h.meshes)if(m.slot.slot==='roof')for(let i=0;i<m.index.length;i+=3){
  const t=[0,1,2].map(k=>new THREE.Vector3(...m.position.slice(m.index[i+k]*3,m.index[i+k]*3+3)));
  if(t[1].clone().sub(t[0]).cross(t[2].clone().sub(t[0])).y>1e-9)roof.push(t);
 }
 const gapAt=p=>{
  let gap=Infinity;
  for(const [a,b,c] of roof){const det=(b.x-a.x)*(c.z-a.z)-(b.z-a.z)*(c.x-a.x);
   const x=p.x-a.x,z=p.z-a.z,u=(x*(c.z-a.z)-z*(c.x-a.x))/det,v=((b.x-a.x)*z-(b.z-a.z)*x)/det;
   // Samples measure roof surface area; a triangle boundary has no area.
   if(u<=1e-7||v<=1e-7||u+v>=1-1e-7)continue;
   const d=a.y+u*(b.y-a.y)+v*(c.y-a.y)-p.y;if(d>=-1e-6)gap=Math.min(gap,d);
  }return gap;
 };
 let probes=0;const misses=[];
 // 20 mm is over three depth steps at 100 m.
 const near=gap=>gap>=-1e-6&&gap<.02-1e-6;
 const sample=p=>{const gap=gapAt(p);if(!Number.isFinite(gap))return;probes++;
  if(near(gap)&&misses.length<8)misses.push({p:p.toArray(),gap});};
 for(const m of h.meshes)if(m.slot.slot==='cladding'){
  const sides=[];
  for(let i=0;i<m.index.length;i+=3){const t=[0,1,2].map(k=>new THREE.Vector3(...m.position.slice(m.index[i+k]*3,m.index[i+k]*3+3))),n=t[1].clone().sub(t[0]).cross(t[2].clone().sub(t[0])).normalize();
   if(n.y>1e-5){for(let a=1;a<6;a++)for(let b=1;b<6-a;b++)sample(t[0].clone().multiplyScalar(1-(a+b)/6).addScaledVector(t[1],a/6).addScaledVector(t[2],b/6));}
   else if(Math.abs(n.y)<.05)sides.push({t,n,triangle:new THREE.Triangle(...t)});
  }
  // A triangulation diagonal is not a wall top. Require siding immediately
  // below an edge and no coplanar siding immediately above it. This also
  // handles T junctions without relying on a shared vertex index.
  // A wall that continues above a roof has to cross its surface, so a short
  // near-flush stretch is unavoidable there. A long one shows as dots.
  for(const {t,n} of sides)for(let j=0;j<3;j++){
   const a=t[j],b=t[(j+1)%3],length=a.distanceTo(b),steps=Math.max(8,Math.ceil(length/.025));let run=0;
   for(let k=1;k<steps;k++){
   const p=a.clone().lerp(b,k/steps),gap=gapAt(p);if(!Number.isFinite(gap)){run=0;continue;}probes++;
   if(!near(gap)){run=0;continue;}
   const covered=dy=>{const q=p.clone();q.y+=dy;return sides.some(s=>s.n.dot(n)>.99999&&Math.abs(q.clone().sub(s.t[0]).dot(s.n))<1e-5&&s.triangle.getBarycoord(q,new THREE.Vector3()).toArray().every(v=>v>=-1e-6));};
   if(!covered(-.0005)||covered(.0005)){run=0;continue;}
   run+=length/steps;if(run>.25&&misses.length<8)misses.push({p:p.toArray(),gap,run});
   }
  }
 }
 assert.ok(probes>0,'roof clearance actually sampled');assert.deepEqual(misses,[],'cladding within 20 mm below roof');
}
// Fascia and rake board tops stay flush with the lifted roof: none is left
// one lift (40 mm) below a roof face it used to meet.
function boardTops(h){
 const roof=[],points=new Map();
 for(const m of h.meshes)if(m.slot.slot==='roof')for(let i=0;i<m.index.length;i+=3){
  const t=[0,1,2].map(k=>new THREE.Vector3(...m.position.slice(m.index[i+k]*3,m.index[i+k]*3+3)));
  if(t[1].clone().sub(t[0]).cross(t[2].clone().sub(t[0])).y>1e-9)roof.push(t);
 }else if(m.slot.slot==='trim')for(let i=0;i<m.position.length;i+=3){const p=new THREE.Vector3(...m.position.slice(i,i+3));points.set(p.toArray().join(),p);}
 let flush=0,left=0;
 for(const p of points.values()){let gap=Infinity,meets=false;
  for(const [a,b,c] of roof){const det=(b.x-a.x)*(c.z-a.z)-(b.z-a.z)*(c.x-a.x),x=p.x-a.x,z=p.z-a.z,u=(x*(c.z-a.z)-z*(c.x-a.x))/det,v=((b.x-a.x)*z-(b.z-a.z)*x)/det;
   const d=a.y+u*(b.y-a.y)+v*(c.y-a.y)-p.y,inside=u>=-1e-3&&v>=-1e-3&&u+v<=1.001;
   // Two roof edges can meet at one corner at different heights: a board
   // that meets either, within 20 mm of its edge, is where it belongs.
   if(Math.abs(d)<=.007&&(inside||[[a,b],[b,c],[c,a]].some(([e,f])=>{const ex=f.x-e.x,ez=f.z-e.z,t=Math.max(0,Math.min(1,((p.x-e.x)*ex+(p.z-e.z)*ez)/(ex*ex+ez*ez)));return Math.hypot(p.x-e.x-t*ex,p.z-e.z-t*ez)<=.021;})))meets=true;
   if(inside&&Math.abs(d)<Math.abs(gap))gap=d;}
  if(meets)flush++;else if(Math.abs(gap-.04)<=.003)left++;
 }
 assert.ok(flush>0,'boards meet the roof');assert.equal(left,0,`${left} board tops left under the roof, ${flush} flush`);
}
let total=0,newTotal=0;
for(const t of input.templates) await test(t.id,async()=>{
 const bytes=fs.readFileSync(input.root+'/static/twin/neighbourhood/light/'+t.id+'.bin'),h=decodeLight(bytes);
 assert.equal(h.id,t.id);assert.equal(h.hash,lightHash(t),'stale file');
 const edited=structuredClone(t);edited.plan.buildings[0].name='freshness mutation';
 assert.notEqual(h.hash,lightHash(edited),'in-memory plan edit must invalidate file');
 if(input.fast)return;
 let roofError;try{roofClearance(h);}catch(error){roofError=error;console.log('ROOF_CLEARANCE_FAIL '+t.id+' '+error.message);}
 boardTops(h);
 let count=0;
 for(const m of h.meshes){
  for(let i=0;i<m.normal.length;i+=3)assert.ok(Math.abs(Math.hypot(...m.normal.slice(i,i+3))-1)<.01,'unit normal');
  for(let i=0;i<m.index.length;i+=3){const v=[0,1,2].map(k=>new THREE.Vector3(...m.position.slice(m.index[i+k]*3,m.index[i+k]*3+3)));
   assert.ok(v[1].sub(v[0]).cross(v[2].sub(v[0])).length()>1e-9,'degenerate triangle');}
  count+=m.index.length/3;
 }
 assert.ok(count<=input.budgets[t.id],`triangle budget ${count} exceeds ${input.budgets[t.id]}`);total+=count;if(['saltbox_a','modern_prairie_a','prairie_a'].includes(t.id))newTotal+=count;
 const plan=structuredClone(t.plan);for(const path of t.accent_finishes||[])path.reduce((v,k)=>v[k],plan).accent=true;
 plan.buildings[0].id=t.id;plan.neighbourhoodType={id:t.id,template:t.id};
 const full=await bakeType(plan,input.kit,'high');
 try{
  const expected=new Set(Object.values(full.source).flatMap(g=>g.userData.partRanges.filter(r=>r.openingId).map(r=>r.openingId)));
  const actual=new Set(h.meshes.flatMap(m=>m.ranges.map(r=>r.openingId)));
  for(const id of expected)assert.ok(actual.has(id),'missing glass '+id);
  if(input.allRays||['modern_prairie_a','prairie_a','transitional_a','dutch_colonial_a','contemporary_farmhouse_c','split_level_c'].includes(t.id)){
   const material=new THREE.MeshBasicMaterial({side:THREE.DoubleSide}),geometry=(m)=>{const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(m.position,3));g.setIndex([...m.index]);return g;};
   const fullGeometry=Object.values(full.source);
   const lightGeometry=h.meshes.map(geometry);
   const f=horizontalRayMeshes(fullGeometry,material),l=horizontalRayMeshes(lightGeometry,material),bounds=new THREE.Box3();fullGeometry.forEach(g=>{g.computeBoundingBox();bounds.union(g.boundingBox);});
   let probes=0,misses=0;const examples=[];
   for(let side=0;side<4;side++){
    const axis=side%2,dir=new THREE.Vector3(axis?0:side<2?1:-1,0,axis?side<2?1:-1:0);
    const min=axis?bounds.min.x:bounds.min.z,max=axis?bounds.max.x:bounds.max.z;
    for(let y=.5*.3048;y<bounds.max.y;y+=.3048)for(let x=Math.ceil(min/.3048)*.3048+.137;x<max;x+=.3048){
     const origin=axis?new THREE.Vector3(x,y,side<2?bounds.min.z-2:bounds.max.z+2):new THREE.Vector3(side<2?bounds.min.x-2:bounds.max.x+2,y,x);
     const ray=new THREE.Raycaster(origin,dir),a=ray.intersectObjects(f.at(y),false)[0];if(!a)continue;
     const start=a.object.userData.faceStarts[a.faceIndex],range=a.object.geometry.userData.partRanges.find(r=>start>=r.start&&start<r.start+r.count);
     if(!range||!(['wall_skin','storey_rim','gable-skin','roof-step','dormer-wall','door','garage'].includes(range.kind)||['glass','door','garage'].includes(a.object.geometry.userData.slot.slot)))continue;probes++;
     const hits=ray.intersectObjects(l.at(y),false),b=hits.find(hit=>Math.abs(a.distance-hit.distance)<=.75*.3048);if(!b){misses++;if(examples.length<5)examples.push({side,x,y,full:a.distance,light:b?.distance});}
    }
   }
   console.log('RAYS '+JSON.stringify({id:t.id,probes,misses,examples}));
   f.dispose();l.dispose();lightGeometry.forEach(g=>g.dispose());material.dispose();
   assert.equal(misses,0,'closed wall rays');
  }
  for(const g of Object.values(full.source))if(['door','garage'].includes(g.userData.slot.slot)){
   const groups=new Map();
   for(const range of g.userData.partRanges)if(range.pieceId){
    if(!groups.has(range.pieceId))groups.set(range.pieceId,new THREE.Box3());
    for(let i=range.start;i<range.start+range.count;i++)groups.get(range.pieceId).expandByPoint(new THREE.Vector3().fromBufferAttribute(g.attributes.position,g.index.getX(i)));
   }
   for(const [id,bounds] of groups){
    const expanded=bounds.clone().expandByScalar(.2);
    assert.ok(h.meshes.some(m=>m.slot.slot===g.userData.slot.slot&&m.index.some(j=>expanded.containsPoint(new THREE.Vector3(...m.position.slice(j*3,j*3+3))))),'missing door slot '+id);
   }
  }
  for(const slot of ['door','garage'])if(Object.values(full.source).some(g=>g.userData.slot.slot===slot))assert.ok(h.meshes.some(m=>m.slot.slot===slot&&m.index.length),'missing '+slot);
 }finally{full.dispose();}
 // Every default-run shard checks its houses against the current generator
 // and reducer. The fast freshness-only run above still builds nothing.
 const a=await buildLightHouse(t,input.kit);
 assert.deepEqual(new Uint8Array(bytes),encodeLight(a),t.id+' shipped bytes match current builder');
 if(['modern_prairie_a','prairie_a','transitional_a'].includes(t.id)){
  const b=await buildLightHouse(t,input.kit);
  assert.deepEqual(encodeLight(a),encodeLight(b),'deterministic builds');
  await assert.rejects(buildLightHouse({...t,optional:[{id:'test'}]},input.kit),/non-empty optional/);
  assert.deepEqual(a.log.missed,[],'all openings placed');
  for(const opening of t.plan.buildings.flatMap(b=>b.openings).filter(o=>o.kind==='slider'))assert.ok(a.log.sliderBars?.some(row=>row.id.endsWith(':'+opening.id)),'slider meeting bar '+opening.id);
 }
 if(roofError)throw roofError;
});
console.log('SHARD_RESULT '+JSON.stringify({failed,total,newTotal}));process.exitCode=failed?1:0;
"""

def test_files(fast=False, all_rays=False):
    templates=[json.loads(p.read_text(encoding='utf-8')) for p in sorted((ROOT/'static/twin/neighbourhood/templates').glob('*.json')) if not p.name.endswith('.trace.json')]
    expected={t['id']+'.bin' for t in templates}
    actual={p.name for p in (ROOT/'static/twin/neighbourhood/light').glob('*.bin')}
    assert actual==expected, f'missing {expected-actual}, extra {actual-expected}'
    budgets={'saltbox_a': 2000, 'modern_prairie_a': 2000, 'prairie_a': 2000, 'bungalow_a': 578, 'cape_cod_a': 599, 'colonial_c': 1829, 'contemporary_farmhouse_a': 747, 'contemporary_farmhouse_b': 1062, 'contemporary_farmhouse_c': 1601, 'craftsman_a': 1028, 'craftsman_b': 1575, 'craftsman_c': 819, 'craftsman_d': 440, 'dutch_colonial_a': 2829, 'farmhouse_a': 1098, 'foursquare_a': 1679, 'mid_century_a': 537, 'mid_century_b': 2232, 'modern_box_a': 1323, 'modern_box_b': 622, 'neo_traditional_a': 801, 'neo_traditional_b': 825, 'neo_traditional_c': 913, 'neo_traditional_d': 800, 'raised_ranch_a': 1991, 'raised_ranch_b': 751, 'ranch_b': 538, 'shingle_cottage_b': 1566, 'split_level_a': 588, 'split_level_b': 603, 'split_level_c': 1005, 'suburban_1990s_a': 1590, 'suburban_1990s_b': 950, 'suburban_1990s_c': 1011, 'suburban_1990s_d': 895, 'suburban_1990s_e': 871, 'suburban_garage_a': 713, 'suburban_garage_b': 618, 'suburban_garage_c': 864, 'transitional_a': 855, 'transitional_d': 1026, 'tudor_revival_a': 614}
    payloads=[dict(budgets=budgets,root=ROOT.as_posix(), kit=template_kit(),templates=templates[i::4],fast=fast,allRays=all_rays) for i in range(4)]
    results=run_shards(DRIVER,payloads,1200,max_workers=4)
    totals=[]
    for _,code,lines in results:
        assert code==0
        totals.extend(json.loads(s[13:])['total'] for s in lines if s.startswith('SHARD_RESULT '))
    assert sum(totals)<=40969
    print('All 42 light houses:', sum(totals), 'triangles within unchanged shared budget 40969; new houses each <= 2000')

if __name__=='__main__':
    test_browser_builder()
    test_files('--fast' in sys.argv, '--all-rays' in sys.argv)
