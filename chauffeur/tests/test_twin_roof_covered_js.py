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
function intrusion(tri,rect){
 // Clip in barycentric space, so vertical shell/trim triangles count too.
 let poly=[[0,0],[1,0],[0,1]];
 const at=([u,v],k)=>tri[0][k]+u*(tri[1][k]-tri[0][k])+v*(tri[2][k]-tri[0][k]);
 for(const [axis,sign,end] of [[0,1,rect[0]+.001],[0,-1,rect[2]-.001],[1,1,rect[1]+.001],[1,-1,rect[3]-.001]]){
  let out=[],a=poly.at(-1),da=a?sign*(at(a,axis)-end):0;
  for(const b of poly){const db=sign*(at(b,axis)-end);
   if((da<0)!==(db<0)){const t=da/(da-db);out.push(a.map((v,k)=>v+t*(b[k]-v)));}
   if(db>=0)out.push(b);a=b;da=db;
  }poly=out;
 }
 return poly.length?poly.map(p=>[0,1,2].map(k=>at(p,k))):[];
}
function measure(out,b,id,cover,frame=null){
 const groups={};
 for(const o of out.pieces.get(`${b.id}:${id}`)||[]){
  if(!o.isMesh||o.layers.isEnabled(31))continue;
  const p=o.geometry.attributes.position,ii=o.geometry.index?.array||Array.from({length:p.count},(_,i)=>i);
  const ranges=o.userData.snapRanges?.filter(r=>r.pieceId===id)||[{start:0,count:ii.length}];
  for(const r of ranges)for(let t=r.start;t<r.start+r.count;t+=3){
   const tri=Array.from(ii.slice(t,t+3),i=>[p.getX(i),-p.getZ(i),p.getY(i)]).map(p=>frame?roofPoint(frame,p,true):p),points=intrusion(tri,cover);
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
 try{for(const y of [2,11,20]){
  const z=height(low,[edge,y])+.05;if(z>=height(high,[edge,y])-.25)continue;
  ray.set(world([edge-.01,y,z]),world([edge+.01,y,z]).sub(world([edge-.01,y,z])).normalize());ray.near=1e-7;ray.far=.02*.3048;
  if(!ray.intersectObjects(meshes,false).length)gaps.push([edge,y,z]);
 }}finally{for(const [m,side] of saved)m.side=side;}
 return gaps;
}
async function check(b,lowId,highId,label){
 const out=await build(b),ss=out.roofSurfaces.get(b.id).sections;
 const high=ss.find(s=>s.id===highId),cover=R.roofBounds({...high,roof_frame:null});
 const groups=measure(out,b,lowId,cover,high.roof_frame?high:null);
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
