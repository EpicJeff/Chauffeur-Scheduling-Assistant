"""Real generator through-roof rays. Optional --house export diagnostic."""
import json
import sys
from pathlib import Path
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const G=await import(file('static/twin/twin_generator.js'));
const R=await import(file('static/twin/twin_roof.js'));
const P=await import(file('tests/twin_through_roof_probe.mjs'));
const houses=input.plan?.buildings||P.fixtures();let failed=0;
const signature=rows=>rows.map(t=>t.flat().map(v=>Math.round(v*1e4)).join(',')).sort();
for(const b of houses){
 const start=performance.now();
 const out=G.buildTwin({buildings:[b],site:{},materials:{}},{materials:{}},'low',{viewing:true});await out.ready;
 const ms=performance.now()-start,hits=P.throughRoofHits(out,b);
 console.log(JSON.stringify({fixture:b.id,...P.cost(out,ms),hits:hits.length,examples:hits.slice(0,8)}));
 if(input.plan)for(const hit of hits)console.log(JSON.stringify({building:b.id,hit}));
 failed+=hits.length;
 if(!input.plan&&!input.diagnostic){
  const budget={gable:[12,7],hip:[10,7],shed:[10,7],valley:[13,7],screens:[9,7],flush:[10,7],mid:[10,7],'hip-dormer':[10,7],'upper-wall':[13,9]}[b.id];
  const measured=P.cost(out,ms);assert.ok(measured.draws<=budget[0]&&measured.materials<=budget[1],'clipping stays in existing draw/material budgets');
  const rows=P.triangles(out,b);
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
"""

if __name__ == '__main__':
    payload = {'root': ROOT.as_posix(), 'diagnostic': '--diagnostic' in sys.argv}
    if '--house' in sys.argv:
        path = Path(sys.argv[sys.argv.index('--house') + 1])
        sys.path.insert(0, str(ROOT))
        from test_twin_flat_ceilings_js import owner_plan
        payload['plan'] = owner_plan(str(path))
    code, output = run_node(DRIVER, payload, timeout=180)
    print(output)
    raise SystemExit(code)
