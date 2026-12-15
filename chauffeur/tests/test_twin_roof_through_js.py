"""Real generator rays, conserved wall areas, and five-run build costs.

--house export [--area-diff] prints hits and drawn wall areas; --cost benchmarks
fixtures and a large invented house against the merge-base modules in memory.
"""
import json
import sys
import subprocess
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
registerHooks({resolve(spec,ctx,next){
 if(ctx.parentURL?.endsWith('?starting')&&spec==='./twin_roof.js')return {url:file('static/twin/twin_roof.js')+'?starting',shortCircuit:true};
 return next(spec,ctx);
},load(url,ctx,next){
 if(url.endsWith('?starting'))return {format:'module',source:input.starting[url.includes('twin_generator')?'generator':'roof'],shortCircuit:true};
 return next(url,ctx);
}});
const B=await import(file('static/twin/twin_generator.js')+'?starting');
const G=await import(file('static/twin/twin_generator.js'));
const R=await import(file('static/twin/twin_roof.js'));
const P=await import(file('tests/twin_through_roof_probe.mjs'));
// Analytic vertical panel: top=10+y/2, y in [0,10], z in [10,14].
// Bearing 12, tolerance .05 splits support/cover at y=4.1.
// Removed support area=4.2025; removed cover area=4.1209 sq ft.
if(!input.plan){
 const s={kind:'shed',rect:[0,0,10,10],low_side:'y0',plate:10,pitch:6,overhang:0};
 const face=R.sectionFaces(s).map(f=>({...f,section:s}));
 let ts=[[[5,0,10],[5,10,10],[5,10,14]],[[5,0,10],[5,10,14],[5,0,14]]];
 for(const keep of ['above','below']){
  const clip=R.createSectionClipper([s],{faces:face,baseZ:12,keep,thickness:keep==='below'?.08:null,tuck:0});
  ts=ts.flatMap(([a,b,c])=>(clip(a,b,c)??[[[0,0],[1,0],[0,1]]]).flatMap(poly=>poly.slice(1,-1).map((p,i)=>[poly[0],p,poly[i+2]].map(([u,v])=>a.map((x,k)=>x+u*(b[k]-x)+v*(c[k]-x))))));
 }
 assert.ok(Math.abs(ts.reduce((a,t)=>a+P.triangleArea(t),0)-31.6766)<1e-3,'point-wise support and cover removed areas match analytic integrals');
 const abut={kind:'flat',rect:[-10,0,0,10],plate:10,pitch:0,overhang:0};
 const clip=R.createSectionClipper([abut],{faces:R.sectionFaces(abut).map(f=>({...f,section:abut})),
  keep:'below',baseZ:0,thickness:.08,tuck:0,wallSpan:{from:[0,0],normal:[1,0],half:.25}});
 assert.equal(clip([0,1,0],[0,9,20],[0,9,0]),null,'abutting roof cannot clip a wall without spanning its thickness');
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
 if(b.id.startsWith('area-')||input.areaDiff){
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
 console.log(JSON.stringify({fixture:b.id,...P.cost(out,ms),hits:hits.length,examples:hits.slice(0,8)}));
 if(input.plan)for(const hit of hits)console.log(JSON.stringify({building:b.id,hit}));
 failed+=hits.length;
 if(!input.plan&&!input.diagnostic){
  const budget={gable:[12,7],hip:[10,7],shed:[10,7],valley:[13,7],screens:[9,7],flush:[10,7],mid:[10,7],'hip-dormer':[10,7],'upper-wall':[13,9]}[b.id];
  const measured=P.cost(out,ms);if(budget)assert.ok(measured.draws<=budget[0]&&measured.materials<=budget[1],'clipping stays in existing draw/material budgets');
  const rows=P.triangles(out,b);
  if(b.id==='corner-skirt'){
   const before=B.buildTwin({buildings:[b],site:{},materials:{}},{materials:{}},'low',{viewing:true});await before.ready;
   const siding=o=>P.triangles(o,b).filter(r=>r.kind==='roof'&&r.pieceId==='upper'&&r.material==='siding');
   const boxArea=(o,x0,x1)=>P.areaInBox(siding(o),[x0,13.329,10.6],[x1,13.331,19.51]);
   const oldOutside=boxArea(before,37.0001,38.01),outside=boxArea(out,37.0001,38.01);
   const oldInside=boxArea(before,14.33,36.9999),inside=boxArea(out,14.33,36.9999);
   console.log(JSON.stringify({cornerSkirt:{oldOutside,outside,oldInside,inside}}));
   assert.ok(oldOutside>.1,'exact wall-free corner reproduces hanging skirt');
   assert.ok(outside<1e-5,'own storey outline excludes rake-overhang skirt');
   assert.ok(oldInside>.1&&Math.abs(inside-oldInside)<oldInside*.01,'inside skirt area conserved within 1%');
  }
  if(b.id==='underside-skirt'){
   const siding=rows.filter(r=>r.kind==='roof'&&r.material==='siding');
   const area=P.areaInBox(siding,[37.5,12.9,10.6],[38.1,13.999,19.5]);
   const before=B.buildTwin({buildings:[b],site:{},materials:{}},{materials:{}},'low',{viewing:true});await before.ready;
   const oldArea=P.areaInBox(P.triangles(before,b).filter(r=>r.kind==='roof'&&r.material==='siding'),[37.5,12.9,10.6],[38.1,13.999,19.5]);
   console.log(JSON.stringify({skirtOutside:area,before:oldArea,parts:siding.map(r=>({id:r.pieceId,part:r.bakePart})).filter((v,i,a)=>i===a.findIndex(x=>x.id===v.id&&x.part===v.part))}));
   assert.ok(oldArea>.1,'starting code reproduces siding beyond the wall end');
   assert.ok(area<1e-5,'zero skirt outside landing wall above lower roof');
  }
  if(b.porches.length){
   assert.ok(rows.some(r=>r.kind==='porch_post'),'posts actually drawn');
   assert.ok(rows.some(r=>r.bakePart==='porch-beam'),'beams actually drawn');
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
    base = subprocess.check_output(['git', 'merge-base', 'HEAD', 'main'], cwd=ROOT, text=True).strip()
    starting = {key: subprocess.check_output(['git', 'show', f'{base}:chauffeur/static/twin/{name}.js'], cwd=ROOT, text=True, encoding='utf-8')
                for key, name in [('generator', 'twin_generator'), ('roof', 'twin_roof')]}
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
