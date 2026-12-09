"""Covered roof geometry, cold water paths, and scoped rebuild parity."""
import os
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node
from roof_profile import HOOK

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE.replace('const ALL = [];', HOOK + '\nconst ALL = [];') + r"""
const THREE=await import('three');
const G=await import(file('static/twin/twin_generator.js'));
const R=await import(file('static/twin/twin_roof.js'));
const E=await import(file('static/twin/sky/eave_streams.js'));
const U=await import(file('static/twin/gutters.js'));
const {seamGaps}=await import(file('tests/twin_seam_probe.mjs'));
const {roofPoint}=await import(file('static/twin/roof_supports.js'));
const rect=(x,y,X,Y)=>[[x,y],[X,y],[X,Y],[x,Y]];
const roof=(id,r,extra={})=>({id,roof:id,kind:'gable',rect:r,ridge:'y',plate:10.08,pitch:12,overhang:1,level:'L1',...extra});
const house=ss=>({id:'b',base:0,position:[0,0],rotation:0,
 levels:[{id:'L1',elevation:0,ceiling:10,outline:rect(0,0,22,24)}],walls:[],rooms:[],openings:[],roofs:[],
 roof:{sections:ss,flags:[],extensions:[]},porches:[],stairs:[],fixtures:[],items:[],anchors:[],lights:[]});
const plan=b=>({buildings:[b],site:{},materials:{}});
async function build(b){const out=G.buildTwin(plan(b),{materials:{}},'low',{viewing:true});await out.ready;return out;}
function pieceTriangles(out,bid,id,domain=null,materialName=null){
 const result=[];
 for(const o of out.pieces.get(`${bid}:${id}`)||[]){
  if(!o.isMesh||o.layers.isEnabled(31))continue;
  if(domain&&o.parent?.name!==`${bid}:${domain}`)continue;
  if(materialName&&o.material.name!==materialName)continue;
  const g=o.geometry,p=g.attributes.position,ii=g.index?.array||Array.from({length:p.count},(_,i)=>i);
  const ranges=o.userData.snapRanges?.filter(r=>r.pieceId===id)||[{start:0,count:ii.length}];
  for(const r of ranges)for(let t=r.start;t<r.start+r.count;t+=3)
   result.push(Array.from(ii.slice(t,t+3),i=>[p.getX(i),-p.getZ(i),p.getY(i)]));
 }
 return result;
}
const pool=()=>house([roof('main',[0,0,31,22],{pitch:11,plate:10,gutters:{x1:true}}),
 roof('patio',[29.5,0,38,22],{kind:'shed',low_side:'x1',pitch:3,plate:10,edges:[{setting:'gable'},{setting:'sloped',gutter:true},{setting:'gable'},{setting:'gable'}]})]);
function intrusion(tri,rect,topPlanes=[],planPlanes=[]){
 // Clip in barycentric space, so vertical shell/trim triangles count too.
 let poly=[[0,0],[1,0],[0,1]];
 const at=([u,v],k)=>tri[0][k]+u*(tri[1][k]-tri[0][k])+v*(tri[2][k]-tri[0][k]);
 const distances=[[0,1,rect[0]+.001],[0,-1,rect[2]-.001],[1,1,rect[1]+.001],[1,-1,rect[3]-.001]]
  .map(([axis,sign,end])=>p=>sign*(at(p,axis)-end));
 for(const q of topPlanes)distances.push(p=>q[0]*at(p,0)+q[1]*at(p,1)+q[2]-at(p,2)-.001);
 for(const q of planPlanes)distances.push(p=>q[0]*at(p,0)+q[1]*at(p,1)+q[2]);
 for(const distance of distances){
  let out=[],a=poly.at(-1),da=a?distance(a):0;
  for(const b of poly){const db=distance(b);
   if((da<0)!==(db<0)){const t=da/(da-db);out.push(a.map((v,k)=>v+t*(b[k]-v)));}
   if(db>=0)out.push(b);a=b;da=db;
  }poly=out;
 }
 return poly.length?poly.map(p=>[0,1,2].map(k=>at(p,k))):[];
}
function measure(out,b,id,cover,frame=null,topPlanes=[],lowPlanes=[]){
 const groups={};
 for(const o of out.pieces.get(`${b.id}:${id}`)||[]){
  if(!o.isMesh||o.layers.isEnabled(31))continue;
  const p=o.geometry.attributes.position,ii=o.geometry.index?.array||Array.from({length:p.count},(_,i)=>i);
  const ranges=o.userData.snapRanges?.filter(r=>r.pieceId===id)||[{start:0,count:ii.length}];
  for(const r of ranges)for(let t=r.start;t<r.start+r.count;t+=3){
   const tri=Array.from(ii.slice(t,t+3),i=>[p.getX(i),-p.getZ(i),p.getY(i)]).map(p=>frame?roofPoint(frame,p,true):p);
   // At a crossing, the winning lower skin still has a slab below the other
   // top. Only demand a stop where the lower roof's own top is covered too.
   const points=lowPlanes.flatMap(low=>intrusion(tri,cover,topPlanes,[
    ...lowPlanes.map(q=>q.map((v,k)=>v-low[k])),
    ...topPlanes.map(q=>q.map((v,k)=>v-low[k]-(k===2?.001:0)))
   ]));
   if(!points.length)continue;
   const key=o.parent.name.split(':').at(-1)+'/'+o.material.name;
   const g=groups[key]||={triangles:0,min:[Infinity,Infinity,Infinity],max:[-Infinity,-Infinity,-Infinity]};g.triangles++;
   for(const q of points)for(let k=0;k<3;k++){g.min[k]=Math.min(g.min[k],q[k]);g.max[k]=Math.max(g.max[k],q[k]);}
  }
 }return groups;
}
function cost(out){let batches=0,triangles=0;const materials=new Set();out.root.traverse(o=>{
 if(!o.isMesh||o.layers.isEnabled(31))return;
 for(let p=o;p;p=p.parent)if(!p.visible)return;
 batches++;triangles+=(o.geometry.index?.count??o.geometry.attributes.position.count)/3;
 for(const m of Array.isArray(o.material)?o.material:[o.material])materials.add(m.uuid);
 });return {batches,triangles,materials:materials.size};}
function stepRayGaps(out,b,low,high){
 // Probe below the cover slab too: the standard seam rays deliberately ignore
 // contacts more than a slab thickness overhead. A tall step needs siding.
 const edge=R.roofBounds(high)[0],angle=(b.rotation||0)*Math.PI/180,c=Math.cos(angle),s=Math.sin(angle),pos=b.position||[0,0];
 const level=b.levels[0],base=out.levelElevations[`${b.id}:${level.id}`]-level.elevation;
 const world=p=>new THREE.Vector3((pos[0]+c*p[0]-s*p[1])*.3048,(base+p[2])*.3048,(-pos[1]-s*p[0]-c*p[1])*.3048);
 const height=(roof,p)=>Math.min(...R.planes(roof).map(q=>q[0]*p[0]+q[1]*p[1]+q[2]));
 const meshes=[],saved=new Map(),gaps=[],ray=new THREE.Raycaster();out.root.updateMatrixWorld(true);
 out.root.traverse(o=>{if(!o.isMesh||o.layers.isEnabled(31))return;for(let p=o;p;p=p.parent)if(!p.visible)return;
  meshes.push(o);for(const m of Array.isArray(o.material)?o.material:[o.material])if(!saved.has(m)){saved.set(m,m.side);m.side=THREE.DoubleSide;}});
 try{for(const f of [.1,.5,.9]){
  const y=high.rect[1]+f*(high.rect[3]-high.rect[1]);
  const z=height(low,[edge,y])+.05;if(z>=height(high,[edge,y])-.25)continue;
  ray.set(world([edge-.01,y,z]),world([edge+.01,y,z]).sub(world([edge-.01,y,z])).normalize());ray.near=1e-7;ray.far=.02*.3048;
  if(!ray.intersectObjects(meshes,false).length)gaps.push([edge,y,z]);
 }}finally{for(const [m,side] of saved)m.side=side;}
 return gaps;
}
async function check(b,lowId,highId,label){
 const out=await build(b),ss=out.roofSurfaces.get(b.id).sections;
 const high=ss.find(s=>s.id===highId),cover=R.roofBounds({...high,roof_frame:null});
 const inFrame=q=>{
  const at=p=>{const w=roofPoint(high,p);return q[0]*w[0]+q[1]*w[1]+q[2];},z=at([0,0]);
  return [at([1,0])-z,at([0,1])-z,z];
 };
 const low=ss.find(s=>s.id===lowId);
 const groups=measure(out,b,lowId,cover,high.roof_frame?high:null,R.planes(high).map(inFrame),R.planes(low).map(inFrame));
 console.log('COVERED '+JSON.stringify({label,cover,groups,cost:cost(out)}));
 const gaps=seamGaps(out,b).filter(g=>g.roof===lowId&&g.against===highId);
 console.log('STEP '+JSON.stringify({label,misses:gaps.length,sample:gaps.slice(0,3)}));
 if(input.noStop)assert.ok(Object.keys(groups).length,label+': removing the stop restores covered triangles');
 else {assert.deepEqual(groups,{},label+': no lower roof geometry beneath cover');
  assert.deepEqual(gaps,[],label+': closed step');}
 // Warm snapshots and standalone rebuilds must expose the same surviving water edges.
 const p=plan(b),lowIndex=ss.findIndex(s=>s.id===lowId);
 const angle=(b.rotation||0)*Math.PI/180,c=Math.cos(angle),s=Math.sin(angle),pos=b.position||[0,0];
 const level=b.levels[0],base=out.levelElevations[`${b.id}:${level.id}`]-level.elevation;
 const local=p=>{const u=p[0]/.3048-pos[0],v=-p[2]/.3048-pos[1],q=[c*u+s*v,-s*u+c*v,p[1]/.3048-base];
  return high.roof_frame?roofPoint(high,q,true):q;};
 const hidden=e=>intrusion([local(e.a),local(e.b),local(e.b)],cover).length>0;
 for(const snapshots of [null,out.roofSurfaces]){
  const eaves=E.extractEaves(p,snapshots).filter(e=>e.section===lowIndex);
  assert.ok(eaves.every(e=>!hidden(e)),'no hidden rain source');
  assert.ok(!E.eaveInstances(p,snapshots).instances.some(i=>i.eave?.section===lowIndex&&hidden(i.eave)),'no hidden rain instances');
  const segments=U.gutterRuns(p,snapshots).flatMap(r=>r.segments).filter(s=>s.roof===lowId);
  assert.ok(segments.every(s=>!hidden(s)),'no hidden gutter');
 }
 return out;
}
await test('covered gable eave including both patio gable-end overhangs',async()=>{
 await check(pool(),'main','patio','fixture');
});
for(const kind of ['gable','hip'])await test(`${kind} cover stops a parallel lower gable across rake overhangs`,async()=>{
 for(const angle of [0,.63]){
  const b=pool();Object.assign(b.roof.sections[1],{kind,plate:12,edges:undefined});
  if(angle)for(const s of b.roof.sections)s.roof_frame={origin:[10,10],angle};
  await check(b,'main','patio',`${kind} cover, frame ${angle}`);
 }
});
for(const kind of ['shed','hip'])await test(`fully covered shed with high edge ${kind==='shed'?'inside':'on'} bearing`,async()=>{
 const b=house([roof('low_shed',kind==='shed'?[10,0,20,16]:[0,0,20,16],
  {kind:'shed',low_side:'x1',pitch:3,plate:9}),
  roof('upper_cover',kind==='shed'?[8,0,20,16]:[0,0,20,16],
  {kind,low_side:'x1',pitch:4,plate:12})]);
 b.levels[0].ceiling=12;
 await check(b,'low_shed','upper_cover',`${kind} over covered shed`);
});
await test('outward shed keeps only the crossed wall strip, not covered side overhangs',async()=>{
 const b=house([roof('upper',[0,0,20,16],{kind:'shed',low_side:'x1',plate:15,pitch:4}),
  roof('low',[19,0,26,16],{kind:'shed',low_side:'x1',plate:9,pitch:3})]);
 b.levels[0].ceiling=15;b.levels[0].outline=rect(0,0,20,16);
 const out=await build(b),ss=out.roofSurfaces.get(b.id).sections,high=ss.find(s=>s.id==='upper'),low=ss.find(s=>s.id==='low');
 const groups=measure(out,b,'low',[-1,-1,20,17],null,R.planes(high),R.planes(low));
 if(input.noStop)assert.ok(Object.keys(groups).length,'negative control restores covered side bands');
 else assert.deepEqual(groups,{},'side bands beneath cover stop at the crossed wall too');
 assert.ok(pieceTriangles(out,b.id,'low','roof','roof').some(t=>t.some(p=>Math.abs(p[0]-20)<1e-4)),'mounting strip reaches the crossed wall');
});
await test('opposite-side occupied floor does not support a patio cover wall strip',async()=>{
 const b=house([roof('main',[0,0,20,20],{kind:'hip',plate:10,pitch:4}),
  roof('patio',[20,0,30,20],{kind:'hip',plate:13,pitch:4,overhang:2})]);
 b.levels[0].ceiling=13;b.levels[0].outline=rect(0,0,20,20);
 await check(b,'main','patio','opposite-side wall');
});
await test('T-shaped occupied floor internal diagonal is not a bearing wall',async()=>{
 const b=house([roof('upper',[10,0,30,30],{kind:'hip',plate:15,overhang:2}),
  roof('lower',[0,11,15,19],{kind:'hip',plate:9,pitch:4})]);
 b.levels[0].ceiling=15;
 b.levels[0].outline=[[0,10],[10,10],[10,0],[30,0],[30,30],[10,30],[10,20],[0,20]];
 await check(b,'lower','upper','internal diagonal');
});
await test('rotating a T-shaped outline start vertex cannot create a bearing wall',async()=>{
 const outline=[[0,0],[20,0],[20,10],[35,10],[35,20],[20,20],[20,30],[0,30]];
 for(const start of [0,1]){
  const b=house([roof('upper',[0,0,20,30],{kind:'hip',plate:15,overhang:2}),
   roof('lower',[15,11,35,19],{kind:'hip',plate:9,pitch:4})]);
  b.levels[0].ceiling=15;b.levels[0].outline=[...outline.slice(start),...outline.slice(0,start)];
  await check(b,'lower','upper',`rotated start ${start}`);
 }
});
await test('L-shaped floor corner contact cannot keep an open bearing span',async()=>{
 const b=house([roof('upper',[0,0,20,20],{kind:'hip',plate:15,overhang:2}),
  roof('lower',[15,0,30,10],{kind:'hip',plate:9,pitch:4})]);
 b.levels[0].ceiling=15;b.levels[0].outline=[[0,0],[30,0],[30,10],[20,10],[20,20],[0,20]];
 await check(b,'lower','upper','corner-only wall contact');
});
await test('outward shed inside occupied floor stops without a bearing wall',async()=>{
 const b=house([roof('upper',[0,0,20,20],{kind:'hip',plate:15,overhang:2}),
  roof('lower',[15,2,25,18],{kind:'shed',low_side:'x1',plate:9,pitch:3})]);
 b.levels[0].ceiling=15;b.levels[0].outline=rect(0,0,40,20);
 await check(b,'lower','upper','shed without wall');
});
await test('partly open bearing edge keeps only its exterior wall sub-span',async()=>{
 for(const kind of ['hip','shed'])for(const angle of [0,.63]){
  const b=house([roof('upper',[0,0,20,20],{kind:'hip',plate:15,overhang:2}),
   roof('lower',[15,5,30,15],{kind,low_side:'x1',plate:9,pitch:3})]);
  b.levels[0].ceiling=15;
  for(const s of b.roof.sections)s.roof_frame={origin:[10,10],angle};
  b.levels[0].outline=[[0,0],[30,0],[30,10],[20,10],[20,20],[0,20]]
   .map(p=>roofPoint(b.roof.sections[0],p));
  const out=await build(b),low=out.roofSurfaces.get(b.id).sections.find(s=>s.id==='lower');
  const tris=pieceTriangles(out,b.id,'lower','roof','roof');
  for(const y of [4.5,7,13,15.5])for(const x of [20.5,21.5]){
   const p=roofPoint(low,[x,y]),z=Math.min(...R.planes(low).map(q=>q[0]*p[0]+q[1]*p[1]+q[2]));
   const ray=new THREE.Ray(new THREE.Vector3(...p,z+1),new THREE.Vector3(0,0,-1));
   const hit=tris.some(t=>{const hit=ray.intersectTriangle(...t.map(p=>new THREE.Vector3(...p)),false,new THREE.Vector3());return hit&&Math.abs(hit.z-z)<1e-3;});
   assert.equal(hit,input.noStop||y>10,`${kind} wall strip at ${x},${y}, frame ${angle}`);
  }
 }
});
for(const midWall of [false,true])for(const kind of midWall?['hip','gable','shed']:['hip','gable'])
for(const start of [19,20])for(const angle of [0,.63])
await test(`walled ${midWall?'mid-wall ':''}bay ${kind}, start ${start}, frame ${angle} keeps side overhangs and fascia`,async()=>{
 const [y0,y1,end]=midWall?[10,20,30]:[5,15,20];
 const b=house([roof('upper',[0,0,20,end],{kind:midWall?'hip':'gable',plate:15,pitch:6,overhang:2}),
  roof('bay',[start,y0,25,y1],{kind,low_side:'x1',plate:9,pitch:4})]);
 b.levels[0].ceiling=15;b.levels[0].outline=rect(0,0,20,end);
 const frame={origin:[10,10],angle};
 for(const s of b.roof.sections)s.roof_frame=frame;
 b.levels[0].outline=b.levels[0].outline.map(p=>roofPoint(b.roof.sections[0],p));
 b.walls=b.levels[0].outline.map((from,i,a)=>({id:'w'+i,from,to:a[(i+1)%a.length],level:'L1',height:15,thickness:.5,exterior:true}));
 const out=await build(b),ss=out.roofSurfaces.get(b.id).sections,low=ss.find(s=>s.id==='bay');
 const tris=pieceTriangles(out,b.id,'bay','roof','roof');
 // A downward ray tests the entire mounting strip, including the old cut at
 // x=22 which the 1.5-ft horizontal seam probe cannot reach from the wall.
 for(const y of [y0-.5,y0+1,(y0+y1)/2,y1-1,y1+.5])for(const x of [20.01,20.5,21,21.5,21.99]){
  const p=roofPoint(low,[x,y]),z=Math.min(...R.planes(low).map(q=>q[0]*p[0]+q[1]*p[1]+q[2]));
  const ray=new THREE.Ray(new THREE.Vector3(...p,z+1),new THREE.Vector3(0,0,-1));
  assert.ok(tris.some(t=>{const hit=ray.intersectTriangle(...t.map(p=>new THREE.Vector3(...p)),false,new THREE.Vector3());return hit&&Math.abs(hit.z-z)<1e-3;}),`bay roof reaches wall under eave at ${x},${y}, start ${start}, frame ${angle}`);
 }
 for(const y of [y0-1,y1+1]){
  const fascia=pieceTriangles(out,b.id,'bay','roof','trim').map(t=>t.map(p=>roofPoint(low,p,true)))
   .filter(t=>t.every(p=>Math.abs(p[1]-y)<.2));
  assert.ok(fascia.length,'bay side fascia exists');
  assert.ok(Math.min(...fascia.flat().map(p=>p[0]))<=20.001,`side fascia reaches wall at y=${y}`);
 }
});
await test('micro-gap between occupied triangles cannot crack the wall strip',()=>{
 const b=house([roof('upper',[0,0,20,20],{kind:'hip',plate:15,overhang:2}),
  roof('bay',[19,5,25,15],{kind:'hip',plate:9,pitch:4})]);
 b.levels[0].ceiling=15;
 const sections=R.tuckedSections(b.roof.sections,b.levels);
 const occupied=[[[0,0],[20,0],[20,10]],[[0,20],[20,10.00005],[20,20]]];
 const mesh=R.roofSolids(sections,{retainLower:true,interior:()=>occupied});
 const tris=[];
 for(let i=0;i<mesh.section.length;i++)if(mesh.section[i]===1)
  tris.push([0,3,6].map(k=>Array.from(mesh.positions.slice(i*9+k,i*9+k+3))));
 const ray=new THREE.Ray(new THREE.Vector3(21,10.000025,20),new THREE.Vector3(0,0,-1));
 assert.ok(tris.some(t=>ray.intersectTriangle(...t.map(p=>new THREE.Vector3(...p)),false,new THREE.Vector3())),'no hairline ray miss');
 assert.equal(tris.length,input.noStop?10:8,'micro-gap adds no roof triangles');
});
await test('open-sided shed without walls or occupied floor keeps no mounting strip',async()=>{
 const b=house([roof('upper',[0,0,20,20],{kind:'hip',plate:15,overhang:2}),
  roof('lower',[19,-2,26,22],{kind:'shed',low_side:'x1',plate:9,pitch:3})]);
 b.levels[0].ceiling=15;b.levels[0].outline=[];b.walls=[];
 const out=await build(b),tris=pieceTriangles(out,b.id,'lower','roof','roof');
 for(const x of [20.5,21.5])for(const y of [-.5,10,20.5]){
  const ray=new THREE.Ray(new THREE.Vector3(x,y,20),new THREE.Vector3(0,0,-1));
  assert.equal(tris.some(t=>ray.intersectTriangle(...t.map(p=>new THREE.Vector3(...p)),false,new THREE.Vector3())),!!input.noStop,`open mounting strip ${x},${y}`);
 }
});
await test('covered stop follows roof frames and unequal end overhangs',async()=>{
 for(const angle of [0,.63])for(const overhang of [0,1]){
  const b=pool();b.roof.sections[1].overhang=overhang;
  if(angle)for(const s of b.roof.sections)s.roof_frame={origin:[0,0],angle};
  b.position=[37,-14];b.rotation=31;b.base=7;
  await check(b,'main','patio',`frame ${angle}, patio overhang ${overhang}`);
 }
});
await test('a tall cover step carries its closed edge down to the lower surface',async()=>{
 const b=pool();b.levels[0].ceiling=16;b.roof.sections[1].plate=14;
 const out=await check(b,'main','patio','tall step');
 const ss=out.roofSurfaces.get(b.id).sections;
 assert.deepEqual(stepRayGaps(out,b,ss.find(s=>s.id==='main'),ss.find(s=>s.id==='patio')),[],'horizontal rays below the upper slab hit the step siding');
});
await test('covered-roof edits match scoped and cold roof/siding triangles',async()=>{
 const {structurePatch}=await import(file('static/twin/structure_patch.js'));
 const before=pool(),b=structuredClone(before);b.roof.sections[1].plate=10.1;
 const scope=structurePatch(before,b);assert.equal(scope.fallback,null);
 for(const id of ['main','patio'])assert.ok(scope.roofs.has(id),'scope includes '+id);
 const cold=await build(b),warm=G.buildStructurePatch(plan(b),b,scope,{materials:{}},'low',{viewing:true});await warm.ready;
 for(const id of ['main','patio'])assert.deepEqual(pieceTriangles(warm,b.id,id),pieceTriangles(cold,b.id,id),'cold/patch '+id);
});
await test('owner covered pool house roof',async()=>{
 if(!input.owner){console.log('SKIP owner export absent; set TWIN_OWNER_EXPORT');return;}
 const b=input.owner.buildings.find(b=>b.roof.sections.some(s=>s.id.includes('20c704')));
 assert.ok(b,'pool house exists');
 const low=b.roof.sections.find(s=>s.id.includes('20c704')),high=b.roof.sections.find(s=>s.id.includes('79182d'));
 await check(b,low.id,high.id,'owner pool');
 for(const [i,b] of input.owner.buildings.entries())console.log('OWNER_COST '+i+' '+JSON.stringify(cost(await build(b))));
});
finish();
"""

if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
    owner = None
    if os.environ.get('TWIN_OWNER_EXPORT'):
        from test_twin_flat_ceilings_js import owner_plan
        owner = owner_plan(os.environ['TWIN_OWNER_EXPORT'])
    source = (ROOT / 'static/twin/twin_roof.js').read_text(encoding='utf-8')
    needle = 'cover: dormerClip ? null : roofSource(other)'
    assert source.count(needle) == 1
    for no_stop in (False, True):
        print('NEGATIVE CONTROL (covered stop removed in memory)' if no_stop else 'NORMAL BUILD')
        roof_source = source.replace(needle, 'cover: null') if no_stop else source
        code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'owner': owner,
            'roofSources': {'static/twin/twin_roof.js': roof_source}, 'noStop': no_stop}, timeout=240)
        print(output)
        if code:
            raise SystemExit(code)
