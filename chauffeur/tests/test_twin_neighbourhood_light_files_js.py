"""Offline light files: fast freshness check, then four geometry shards."""
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from twin_neighbourhood_template_gate import DRIVER_SETUP, HORIZONTAL_RAYS, template_kit, run_shards
ROOT = Path(__file__).resolve().parents[1]
DRIVER = DRIVER_SETUP + HORIZONTAL_RAYS + r"""
const {decodeLight,encodeLight}=await import(file('static/twin/neighbourhood/light.js'));
const {lightHash,buildLightHouse}=await import(file('tools/neighbourhood_light_builder.mjs'));
const fs=await import('node:fs');
let total=0;
for(const t of input.templates) await test(t.id,async()=>{
 const bytes=fs.readFileSync(input.root+'/static/twin/neighbourhood/light/'+t.id+'.bin'),h=decodeLight(bytes);
 assert.equal(h.id,t.id);assert.equal(h.hash,lightHash(t),'stale file');
 const edited=structuredClone(t);edited.plan.buildings[0].name='freshness mutation';
 assert.notEqual(h.hash,lightHash(edited),'in-memory plan edit must invalidate file');
 if(input.fast)return;
 let count=0;
 for(const m of h.meshes){
  for(let i=0;i<m.normal.length;i+=3)assert.ok(Math.abs(Math.hypot(...m.normal.slice(i,i+3))-1)<.01,'unit normal');
  for(let i=0;i<m.index.length;i+=3){const v=[0,1,2].map(k=>new THREE.Vector3(...m.position.slice(m.index[i+k]*3,m.index[i+k]*3+3)));
   assert.ok(v[1].sub(v[0]).cross(v[2].sub(v[0])).length()>1e-9,'degenerate triangle');}
  count+=m.index.length/3;
 }
 assert.ok(count<=4000,`triangle budget ${count}`);total+=count;
 const limits={transitional_a:780,dutch_colonial_a:2575,contemporary_farmhouse_c:1452};
 if(limits[t.id])assert.ok(count<=limits[t.id]*1.25,'spike budget');
 const plan=structuredClone(t.plan);for(const path of t.accent_finishes||[])path.reduce((v,k)=>v[k],plan).accent=true;
 plan.buildings[0].id=t.id;plan.neighbourhoodType={id:t.id,template:t.id};
 const full=await bakeType(plan,input.kit,'high');
 try{
  const expected=new Set(Object.values(full.source).flatMap(g=>g.userData.partRanges.filter(r=>r.openingId).map(r=>r.openingId)));
  const actual=new Set(h.meshes.flatMap(m=>m.ranges.map(r=>r.openingId)));
  for(const id of expected)assert.ok(actual.has(id),'missing glass '+id);
  if(input.allRays||['transitional_a','dutch_colonial_a','contemporary_farmhouse_c','split_level_c'].includes(t.id)){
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
 if(t.id==='transitional_a'){
  const a=await buildLightHouse(t,input.kit),b=await buildLightHouse(t,input.kit);
  assert.deepEqual(encodeLight(a),encodeLight(b),'deterministic builds');
  assert.deepEqual(new Uint8Array(bytes),encodeLight(a),'shipped bytes match current builder');
  await assert.rejects(buildLightHouse({...t,optional:[{id:'test'}]},input.kit),/non-empty optional/);
  assert.deepEqual(a.log.missed,[],'all openings placed');
  for(const opening of t.plan.buildings.flatMap(b=>b.openings).filter(o=>o.kind==='slider'))assert.ok(a.log.sliderBars?.some(row=>row.id.endsWith(':'+opening.id)),'slider meeting bar '+opening.id);
 }
});
console.log('SHARD_RESULT '+JSON.stringify({failed,total}));process.exitCode=failed?1:0;
"""

def test_files(fast=False, all_rays=False):
    templates=[json.loads(p.read_text(encoding='utf-8')) for p in sorted((ROOT/'static/twin/neighbourhood/templates').glob('*.json')) if not p.name.endswith('.trace.json')]
    expected={t['id']+'.bin' for t in templates}
    actual={p.name for p in (ROOT/'static/twin/neighbourhood/light').glob('*.bin')}
    assert actual==expected, f'missing {expected-actual}, extra {actual-expected}'
    payloads=[dict(root=ROOT.as_posix(), kit=template_kit(),templates=templates[i::4],fast=fast,allRays=all_rays) for i in range(4)]
    results=run_shards(DRIVER,payloads,1200,max_workers=4)
    totals=[]
    for _,code,lines in results:
        assert code==0
        totals.extend(json.loads(s[13:])['total'] for s in lines if s.startswith('SHARD_RESULT '))
    assert sum(totals)<=60000

if __name__=='__main__':
    test_files('--fast' in sys.argv, '--all-rays' in sys.argv)
