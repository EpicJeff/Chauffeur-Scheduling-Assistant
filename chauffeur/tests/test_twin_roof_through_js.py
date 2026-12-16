"""Real generator rays, conserved wall areas, and five-run build costs.

--house export [--area-diff] prints hits and drawn wall areas; --cost benchmarks
fixtures and a large invented house against explicit --baseline <rev> modules in memory.
"""
import json
import sys
import subprocess
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
registerHooks({resolve(spec,ctx,next){
 if(ctx.parentURL?.endsWith('?starting')&&['./twin_roof.js','./roof_underside.js'].includes(spec))return {url:file('static/twin/'+spec.slice(2))+'?starting',shortCircuit:true};
 return next(spec,ctx);
},load(url,ctx,next){
 if(url.endsWith('?starting'))return {format:'module',source:input.starting[url.includes('twin_generator')?'generator':url.includes('roof_underside')?'underside':'roof'],shortCircuit:true};
 if(!input.cost&&url.endsWith('/twin_generator.js')){const loaded=next(url,ctx);return {...loaded,source:loaded.source.toString().replace('function clipRoofGeometry(', 'export function clipRoofGeometry(').replace('const finish = geometry => {', 'const finish = globalThis.__testColumnFinish = geometry => {').replace('const supportedCoverSections =', 'globalThis.__testRoofClip = clipToRoofs; const supportedCoverSections =')};}
 return next(url,ctx);
}});
const B=input.starting?await import(file('static/twin/twin_generator.js')+'?starting'):null;
const G=await import(file('static/twin/twin_generator.js'));
const R=await import(file('static/twin/twin_roof.js'));
const wallPins=JSON.parse(readFileSync(new URL(file('tests/fixtures/twin_roof_wall_pins.json')),'utf8'));
const P=await import(file('tests/twin_through_roof_probe.mjs'));
// Analytic vertical panel: top=10+y/2, y in [0,10], z in [10,14].
// Bearing 12, tolerance .05 splits support/cover at y=4.1.
// Removed support area=4.2025; removed cover area=4.1209 sq ft.
if(!input.plan&&!input.cost){
 const s={kind:'shed',rect:[0,0,10,10],low_side:'y0',plate:10,pitch:6,overhang:0};
 const face=R.sectionFaces(s).map(f=>({...f,section:s}));
 let ts=[[[5,0,10],[5,10,10],[5,10,14]],[[5,0,10],[5,10,14],[5,0,14]]];
 for(const keep of ['above','below']){
  const clip=R.createSectionClipper([s],{faces:face,baseZ:12,keep,thickness:keep==='below'?.08:null,tuck:0});
  ts=ts.flatMap(([a,b,c])=>(clip(a,b,c)??[[[0,0],[1,0],[0,1]]]).flatMap(poly=>poly.slice(1,-1).map((p,i)=>[poly[0],p,poly[i+2]].map(([u,v])=>a.map((x,k)=>x+u*(b[k]-x)+v*(c[k]-x))))));
 }
 assert.ok(Math.abs(ts.reduce((a,t)=>a+P.triangleArea(t),0)-31.6766)<1e-3,'point-wise support and cover removed areas match analytic integrals');
 const abut={kind:'flat',rect:[-10,0,0,10],plate:10,pitch:0,overhang:0};
 const clip=R.createSectionClipper([abut],{keep:'below',baseZ:0,thickness:.08,tuck:0,wallSpan:{from:[0,0],normal:[1,0],half:.25}});
 assert.equal(clip([0,1,0],[0,9,20],[0,9,0]),null,'abutting roof cannot clip a wall without spanning its thickness');
 const THREE=await import('three');
 const malformed=new THREE.BufferGeometry();malformed.setAttribute('position',new THREE.Float32BufferAttribute(new Float32Array(12),3));
 assert.equal(G.clipRoofGeometry(malformed,[s],{keep:'below'}),malformed,'incomplete triangle buffer is preserved');
 const normalized=new THREE.BufferGeometry();
 normalized.setAttribute('position',new THREE.Float32BufferAttribute([2,8,-2,2,14,-2,4,8,-4],3));
 normalized.setAttribute('color',new THREE.Uint8BufferAttribute([255,128,0,255,128,0,255,128,0],3,true));
 G.clipRoofGeometry(normalized,[s],{keep:'below',thickness:.25});
 assert.equal(normalized.attributes.color.normalized,false,'interpolated floats are already normalized');
 assert.ok(normalized.attributes.color.count>0);
 for(let i=0;i<normalized.attributes.color.count;i++)assert.ok(Math.abs(normalized.attributes.color.getY(i)-128/255)<1e-6,'normalized color values preserved');
 const forced=R.createSectionClipper([s],{solid:true,baseZ:0,forceSupport:new Set([s])});
 assert.deepEqual(forced([2,1,1],[3,1,1],[2,2,1]),[],'standalone forceSupport owns section objects');
 // Parallel projected wall-span edges tolerate decimal cancellation and tiny
 // rotation residuals instead of dividing by a near-zero projected length.
 for(const angle of [0,.31]){
  const {roofPoint}=await import(file('static/twin/roof_supports.js'));
  const section={kind:'flat',rect:[0,14.33,10,20],plate:10,overhang:0,...(angle?{roof_frame:{angle,origin:[0,14.33]}}:{})};
  const from=roofPoint(section,[0,14.33+.25]),normal=[-Math.sin(angle),Math.cos(angle)];
  const clip=R.createSectionClipper([section],{keep:'below',baseZ:0,wallSpan:{from,normal,half:.25}});
  const tri=[[2,14.33,12],[8,14.33,12],[2,14.33,14]].map(p=>[...roofPoint(section,p),p[2]]);
  assert.deepEqual(clip(...tri),[],'parallel wall span remains covered within tolerance');
 }
}
const houses=input.plan?.buildings||(input.fixture?P.fixtures().filter(b=>b.id===input.fixture):P.fixtures());let failed=0;
if(input.cost){
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 const batches=out=>{const r={};out.root.traverse(o=>{if(o.isMesh&&!o.layers.isEnabled(31)&&(o.geometry.index?.count??o.geometry.attributes.position.count))r[o.material?.name]=(r[o.material?.name]||0)+1;});return r;};
 for(const b of [...(input.costLarge?[]:houses),P.largeFixture()]){
  const samples=[[],[]],metrics=[];
  for(let i=-(b.id==='large-cost'?7:3);i<5;i++)for(const which of i%2?[1,0]:[0,1]){
   const t=performance.now(),out=[B,G][which].buildTwin({buildings:[b],site:{},materials:{}},{materials:{}},'low',{viewing:true});await out.ready;
   const ms=performance.now()-t;if(i>=0)samples[which].push(ms);
   metrics[which]={...P.cost(out,ms),batches:batches(out)};
   disposeObject(out.root);
  }
  const med=s=>s.toSorted((a,b)=>a-b)[2];
  console.log(JSON.stringify({cost:b.id,before:{...metrics[0],build_ms:med(samples[0])},after:{...metrics[1],build_ms:med(samples[1])},ratio:med(samples[1])/med(samples[0]),samples}));
 }
} else {
const signature=rows=>rows.map(t=>t.flat().map(v=>Math.round(v*1e4)).join(',')).sort();
for(const b of houses){
 const start=performance.now();
 const out=G.buildTwin({buildings:[b],site:{},materials:{}},{materials:{}},'low',{viewing:true});await out.ready;
 const ms=performance.now()-start,hits=P.throughRoofHits(out,b);
 if((b.id.startsWith('area-')||input.areaDiff)&&B){
  const before=B.buildTwin({buildings:[b],site:{},materials:{}},{materials:{}},'low',{viewing:true});await before.ready;
  const old=P.pieceAreas(before,b,!input.areaDiff),now=P.pieceAreas(out,b,!input.areaDiff);
  const ids=input.areaDiff?[...new Set([...old.keys(),...now.keys()])]:(b.walls||[]).map(w=>w.id);
  for(const id of ids){
   const a=old.get(id)||0,c=now.get(id)||0;
   console.log(JSON.stringify({area:b.id,piece:id,before:a,after:c,removed:a-c}));
   if(b.id.startsWith('area-')&&!input.plan&&!input.diagnostic&&(b.walls||[]).some(w=>w.id===id)){
    assert.ok(Math.abs(a-c)<=Math.max(.001,a*.01),b.id+': '+id+' wall area conserved');
    assert.equal(P.wallBuffers(out,b,id),P.wallBuffers(before,b,id),b.id+': '+id+' fitted wall position/normal/UV buffers are byte-identical');
   }
  }
 }
 if(wallPins[b.id]&&!input.diagnostic){
  const now=P.pieceAreas(out,b);
  for(const [id,a] of Object.entries(wallPins[b.id].areas)){assert.ok(Math.abs((now.get(id)||0)-a)<Math.max(.001,a*.01),b.id+': '+id+' pinned area');assert.equal(P.wallBuffers(out,b,id),wallPins[b.id].buffers[id],b.id+': '+id+' pinned fitted buffers');}
 }
 console.log(JSON.stringify({fixture:b.id,...P.cost(out,ms),hits:hits.length,examples:hits.slice(0,8)}));
 if(input.plan)for(const hit of hits)console.log(JSON.stringify({building:b.id,hit}));
 failed+=hits.length;
 if(!input.plan&&!input.diagnostic){
  const budget={gable:[12,7],hip:[10,7],shed:[10,7],valley:[13,7],screens:[9,7],flush:[10,7],mid:[10,7],'hip-dormer':[10,7],'upper-wall':[13,9]}[b.id];
  const measured=P.cost(out,ms);if(budget)assert.ok(measured.draws<=budget[0]&&measured.materials<=budget[1],'clipping stays in existing draw/material budgets');
  const rows=P.triangles(out,b);
  if(b.id==='corner-skirt'){
   const before=B?.buildTwin({buildings:[b],site:{},materials:{}},{materials:{}},'low',{viewing:true});if(before)await before.ready;
   const siding=o=>P.triangles(o,b).filter(r=>r.kind==='roof'&&r.pieceId==='upper'&&r.material==='siding');
   const boxArea=(o,x0,x1)=>P.areaInBox(siding(o),[x0,13.329,10.6],[x1,13.331,19.51]);
   const oldOutside=before?boxArea(before,37.0001,38.01):null,outside=boxArea(out,37.0001,38.01);
   const oldInside=before?boxArea(before,14.33,36.9999):null,inside=boxArea(out,14.33,36.9999);
   console.log(JSON.stringify({cornerSkirt:{oldOutside,outside,oldInside,inside}}));
   if(before)assert.ok(oldOutside>.1,'explicit baseline reproduces hanging skirt');
   assert.ok(outside<1e-5,'own storey outline excludes rake-overhang skirt');
   assert.ok(Math.abs(inside-8.8957762880)<.08895776288,'inside skirt matches pinned area within 1%');
  }
  if(b.id==='underside-skirt'){
   const siding=rows.filter(r=>r.kind==='roof'&&r.material==='siding');
   const area=P.areaInBox(siding,[37.5,12.9,10.6],[38.1,13.999,19.5]);
   const before=B?.buildTwin({buildings:[b],site:{},materials:{}},{materials:{}},'low',{viewing:true});if(before)await before.ready;
   const oldArea=before?P.areaInBox(P.triangles(before,b).filter(r=>r.kind==='roof'&&r.material==='siding'),[37.5,12.9,10.6],[38.1,13.999,19.5]):null;
   console.log(JSON.stringify({skirtOutside:area,before:oldArea,parts:siding.map(r=>({id:r.pieceId,part:r.bakePart})).filter((v,i,a)=>i===a.findIndex(x=>x.id===v.id&&x.part===v.part))}));
   if(before)assert.ok(oldArea>.1,'explicit baseline reproduces siding beyond the wall end');
   assert.ok(area<1e-5,'zero skirt outside landing wall above lower roof');
  }
  if(b.porches.length&&b.id!=='consumed-post'){
   assert.ok(rows.some(r=>r.kind==='porch_post'),'posts actually drawn');
   assert.ok(rows.some(r=>r.bakePart==='porch-beam'),'beams actually drawn');
  }
  if(['knee-dormer','attic-dormer'].includes(b.id)){
   const control=structuredClone(b);control.levels[1].outline=P.rect(0,0,20,16);
   const full=G.buildTwin({buildings:[control],site:{},materials:{}},{materials:{}},'low',{viewing:true});await full.ready;
   const cheeks=o=>P.areaInBox(P.triangles(o,b).filter(r=>r.pieceId==='d'&&r.material==='siding'),[5.49,1,0],[12.51,3.99,30]);
   console.log(JSON.stringify({cheeks:b.id,actual:cheeks(out),expected:cheeks(full)}));
   assert.ok(cheeks(full)>1&&Math.abs(cheeks(out)-cheeks(full))<.01,'dormer retains cheeks outside storey outline');
   const siding=rows.filter(r=>r.pieceId==='d'&&r.material==='siding');
   assert.ok(P.areaInBox(siding,[5,0,-100],[13,.9999,100])+P.areaInBox(siding,[5,7.0001,-100],[13,8,100])<1e-5,'dormer has no front/rear rake-overhang flap');
  }
  if(b.id==='abutting-awning'){
   const control=structuredClone(b);control.roof.sections=[];control.roofs=[];
   const full=G.buildTwin({buildings:[control],site:{},materials:{}},{materials:{}},'low',{viewing:true});await full.ready;
   const area=o=>P.triangles(o,b).filter(r=>r.pieceId==='wall'&&r.material==='siding').reduce((n,r)=>n+P.triangleArea(r.tri),0);
   console.log(JSON.stringify({awningWall:{actual:area(out),expected:area(full)}}));
   assert.ok(Math.abs(area(out)-area(full))<.01,'abutting awning conserves exterior siding');
  }
  if(b.id==='joined-supported'){
   const siding=rows.filter(r=>r.pieceId==='g'&&r.material==='siding');
   const area=siding.reduce((n,r)=>n+P.triangleArea(r.tri),0);
   console.log(JSON.stringify({joinedSiding:area}));
   assert.ok(Math.abs(area-72)<.001,'joined supported gable retains its pinned 72 sq ft of closed-end siding');
  }
  if(b.id==='supported-window'){
   const next=structuredClone(b);next.openings[0].width=3;
   const plan={buildings:[next],site:{},materials:{}};
   const full=G.buildTwin(plan,{materials:{}},'low',{viewing:true});await full.ready;
   const context=out.buildings.get(b.id).model.openingRoofContexts.get(b.id);
   const legacy={...context};delete legacy.allRoofLayers;
   for(const openingRoofContext of [null,context,legacy]){
    const patch=G.buildOpeningPatch(plan,next,['wall'],{materials:{}},'low',{viewing:true,openingRoofContext});await patch.ready;
    assert.deepEqual(P.wallTriangleBuffers(patch,next,'wall'),P.wallTriangleBuffers(full,next,'wall'),'window patch equals full build under supported roof');
    if(openingRoofContext){
     assert.equal(patch.openingRoofContexts.get(b.id).allRoofLayers,openingRoofContext.allRoofLayers,'warm window patch reuses supported layers');
     const changed=structuredClone(next);changed.roofs[0].ends={'1':'closed'};
     const changedPlan={...plan,buildings:[changed]};
     const invalidated=G.buildOpeningPatch(changedPlan,changed,['wall'],{materials:{}},'low',{viewing:true,openingRoofContext});await invalidated.ready;
     assert.notEqual(invalidated.openingRoofContexts.get(b.id).key,openingRoofContext.key,'roof records invalidate opening context');
    }
   }
  }
  if(b.id==='grid-boundary'){
   const THREE=await import('three');
   const g=new THREE.BufferGeometry();
   g.setAttribute('position',new THREE.Float32BufferAttribute([16-1e-6,8,-2,16-1e-6,12,-2,16-1e-6,8,-4],3));
   globalThis.__testRoofClip(g,out.roofSurfaces.get(b.id).sections,{keep:'below',thickness:.25});
   assert.ok(Math.max(...Array.from({length:g.attributes.position.count},(_,i)=>g.attributes.position.getY(i)))<=9.801,'float32 face beside 16 ft grid boundary is clipped');
  }
  if(b.id==='consumed-post'){
   assert.ok(!out.pieceBounds.has(b.id+':consumed'),'consumed post has no pick/selection bounds');
   const columns=out.buildings.get(b.id).model.postGeometry.get('p').columns(b.porches[0]);
   assert.equal(columns.get('consumed'),null,'consumed post in-place update has no geometry');
  }
  if(b.id==='fireplace-post'){
   const THREE=await import('three');
   const g=new THREE.BoxGeometry(1,1,1).translate(4,100,-.4);let disposed=false;
   g.addEventListener('dispose',()=>{disposed=true;});
   assert.equal(globalThis.__testColumnFinish(g).geometry,null,'fireplace residual consumed by roof returns null');
   assert.ok(disposed,'zero-vertex fireplace residual is disposed');
  }
  if(b.id==='screens')assert.ok(rows.some(r=>r.part==='porch_sides'),'screen/knee-wall geometry actually drawn');
  if(b.id==='upper-wall'){
   const top=R.heightAt(out.roofSurfaces.get(b.id).sections,10,8);
   assert.ok(rows.some(r=>r.kind==='chimney'&&r.tri.some(p=>p[2]>top+1)),'chimney still rises through the upper roof');
  }
  if(b.id.includes('dormer')||['flush','mid'].includes(b.id))assert.ok(rows.some(r=>r.kind==='roof'&&r.pieceId==='d'&&r.material==='siding'),'dormer siding actually drawn');
  if(['gable','hip','shed','valley'].includes(b.id)){
   const next=structuredClone(b),po=next.porches[0];
   Object.assign(po.columns[0],{at:[.2,-.55],size:1.25});
   const cold=G.buildTwin({buildings:[next],site:{},materials:{}},{materials:{}},'low',{viewing:true});await cold.ready;
   const generated=out.buildings.get(b.id).model.postGeometry.get('p').columns(po);
   for(const [id,g] of generated){
    assert.ok(g,'post update retains geometry');
    const p=g.attributes.position,ii=g.index?.array||Array.from({length:p.count},(_,i)=>i),ts=[];
    for(let i=0;i<ii.length;i+=3)ts.push(Array.from(ii.slice(i,i+3),j=>[p.getX(j),-p.getZ(j),p.getY(j)]));
    assert.deepEqual(signature(ts),signature(P.triangles(cold,next).filter(r=>r.pieceId===id).map(r=>r.tri)),b.id+': in-place move/size equals full build');
    g.computeBoundingBox();assert.ok(g.boundingBox.equals(cold.pieceBounds.get(`${b.id}:${id}`).box),'pick and selection bounds follow clipped geometry');
   }
   const {structurePatch}=await import(file('static/twin/structure_patch.js'));
   const scope=structurePatch(b,next);assert.ok(scope&&!scope.fallback,'post edit scopes a structure patch');
   const patch=G.buildStructurePatch({buildings:[next],site:{},materials:{}},next,scope,{materials:{}},'low',{viewing:true});await patch.ready;
   for(const id of po.columns.map(c=>c.id))assert.deepEqual(signature(P.triangles(patch,next).filter(r=>r.pieceId===id).map(r=>r.tri)),signature(P.triangles(cold,next).filter(r=>r.pieceId===id).map(r=>r.tri)),'scoped patch equals full build');
   assert.equal(P.throughRoofHits(cold,next).length,0,'moved/resized post stays under slab');
  }
 }
}
if(!input.diagnostic)assert.equal(failed,0,'post/beam/wall/trim through roof hits');
}
"""

if __name__ == '__main__':
    starting = None
    if '--baseline' in sys.argv:
        base = sys.argv[sys.argv.index('--baseline') + 1]
        starting = {key: subprocess.check_output(['git', 'show', f'{base}:chauffeur/static/twin/{name}.js'], cwd=ROOT, text=True, encoding='utf-8')
                    for key, name in [('generator', 'twin_generator'), ('roof', 'twin_roof'), ('underside', 'roof_underside')]}
    if any(arg in sys.argv for arg in ['--cost', '--cost-large', '--area-diff']) and not starting:
        raise SystemExit('--baseline <rev> is required for cost and area comparisons')
    payload = {'root': ROOT.as_posix(), 'diagnostic': '--diagnostic' in sys.argv,
               'areaDiff': '--area-diff' in sys.argv, 'cost': '--cost' in sys.argv or '--cost-large' in sys.argv,
               'costLarge': '--cost-large' in sys.argv, 'starting': starting}
    if '--fixture' in sys.argv:
        payload['fixture'] = sys.argv[sys.argv.index('--fixture') + 1]
    if '--house' in sys.argv:
        path = Path(sys.argv[sys.argv.index('--house') + 1])
        sys.path.insert(0, str(ROOT))
        from test_twin_flat_ceilings_js import owner_plan
        payload['plan'] = owner_plan(str(path))
    code, output = run_node(DRIVER, payload, timeout=180)
    print(output)
    raise SystemExit(code)
