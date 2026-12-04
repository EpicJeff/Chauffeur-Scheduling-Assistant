"""Gable-end dependencies use cold owner patches and preserve porch beams."""
from pathlib import Path
import sys
from twin_editor_dom import run_node
from test_twin_structure_patch_js import DRIVER as STRUCTURE

ROOT = Path(__file__).resolve().parents[1]
DRIVER = STRUCTURE.split('for(const ceiling of', 1)[0] + r"""
const {extractEaves}=await import(file('static/twin/sky/eave_streams.js'));

// Neither the thin wall nor this short-overhang roof overlaps the porch's
// spatial scope. The generator's one-foot aligned-wall read still moves its beam.
function thinWallFixture(){
 input.case='set_closed_end_wall';const p=corpusFixture();delete input.case;
 const b=p.buildings[0],s=b.roof.sections.find(s=>s.id==='porch-roof');
 b.roof.sections=[s];b.roofs=b.roofs.filter(r=>r.id===s.id);
 s.rect=[2,-.9,10,-.8];s.overhang=.1;
 b.porches[0].polygon=b.porches[0].polygon.map(([x,y])=>[x,y+5]);
 b.porches[0].columns.forEach(c=>c.at[1]+=5);
 const w=b.walls.find(w=>w.id==='end-source');w.from=[-2,-.9];w.to=[2,-.9];w.thickness=.3;
 // Isolate the porch read from ordinary walls/rooms under the same roof.
 b.walls=[w];b.rooms=[];b.openings=[];b.items=[];b.anchors=[];
 return p;
}
await test('thin_aligned_wall_outside_spatial_scope_replaces_porch_beam_bytes',async()=>{
 const p=thinWallFixture(),b=p.buildings[0],next=structuredClone(p),w=next.buildings[0].walls.find(w=>w.id==='end-source');
 w.from[1]-=.2;w.to[1]-=.2;
 const scope=structurePatch(b,next.buildings[0]);assert.equal(scope.fallback,null);assert.ok(scope.roofs.has('porch-roof'));
 const v=await mount(p),cold=buildTwin(next,kit,'low');await cold.ready;
 const beams=root=>raw(root,new Set(['a:porch'])).filter(row=>JSON.parse(row).slice(2,4).includes('porch-beam'));
 try{
  const expected=beams(cold.root);assert.ok(expected.length,'fixture emits porch beam');
  assert.notDeepEqual(beams(v.scene),expected,'edit moves the beam off its old supplying wall');
  assert.equal((await v.settle(next)).path,'patch');await idle(v);
  assert.deepEqual(beams(v.scene),expected,'thin aligned wall beam bytes match cold');
  assert.ok(scope.porches.has('porch'));assert.ok(scope.owners.has('porch'));
  await check(v,new Set([...scope.owners].map(id=>'a:'+id)));
 }finally{disposeObject(cold.root,{keepMaterials:new Set(lastMaterials(v))});v.dispose();}
});
await test('changed_rows_scope_generator_porch_ids_and_room_owners_in_both_plans',()=>{
 for(const kind of ['collection','singular','room']){
  const b=thinWallFixture().buildings[0],po=b.porches[0];let id;
  if(kind==='room'){
   po.id='room-porch';po.kind='porch';b.rooms=[po];b.porches=[];id=po.id;
  }else{
   delete po.id;id=kind==='singular'?'porch':'porch:0';
   if(kind==='singular'){b.porch=po;b.porches=[];}
  }
  const next=structuredClone(b),s=next.roof.sections[0],w=next.walls[0];
  s.rect=[20,-.9,28,-.8];w.from[1]-=.2;w.to[1]-=.2;
  // The row exists only in b. Reverse the edit to exercise new-plan rows too.
  for(const [before,after] of [[b,next],[next,b]]){
   const scope=structurePatch(before,after);assert.equal(scope.fallback,null);
   assert.ok(scope.porches.has(id),kind+' porch scope');assert.ok(scope.owners.has(id),kind+' owner');
   if(kind==='room')assert.ok(scope.rooms.has(id),'room-owned porch is regenerated');
   else for(const post of po.columns)assert.ok(scope.owners.has(post.id),'dependent post owner');
  }
 }
});
await test('far_wall_with_closed_end_retains_roof_and_porch_bytes',async()=>{
 input.case='set_closed_end_wall';const p=corpusFixture();delete input.case;
 const b=p.buildings[0];b.roof.sections.find(s=>s.id==='porch-roof').plate=12;
 b.walls.push({id:'far',level:'L1',from:[60,40],to:[64,40],height:2,thickness:.5,exterior:false});
 const next=structuredClone(p);next.buildings[0].walls.find(w=>w.id==='far').thickness=.8;
 const scope=structurePatch(b,next.buildings[0]);assert.equal(scope.fallback,null);assert.equal(scope.roofs.size,0);assert.equal(scope.porches.size,0);
 const v=await mount(p),owners=new Set(['a:porch','a:porch-roof']),before=raw(v.scene,owners);
 try{
  assert.equal((await v.settle(next)).path,'patch');await idle(v);
  assert.deepEqual(raw(v.scene,owners),before,'unrelated closed end stays byte identical');await check(v,new Set([...scope.owners].map(id=>'a:'+id)));
 }finally{v.dispose();}
});
for(const inferred of [false,true])await test('pent_without_porch_reads_its_short_aligned_wall_'+inferred,async()=>{
 input.case='set_closed_end_wall';const p=corpusFixture();delete input.case;
 const b=p.buildings[0],s=b.roof.sections.find(s=>s.id==='porch-roof');s.plate=12;s.gable_ends={y0:'pent'};b.porches=[];
 if(inferred){delete s.level;b.levels.find(l=>l.id==='L2').elevation=20;b.roof.sections.find(s=>s.id==='roof').plate=28;}
 const next=structuredClone(p),wall=next.buildings[0].walls.find(w=>w.id==='end-source');wall.from[1]-=.5;wall.to[1]-=.5;
 const scope=structurePatch(b,next.buildings[0]);assert.equal(scope.fallback,null);assert.ok(scope.roofs.has(s.id));
 const v=await mount(p);
 try{assert.equal((await v.settle(next)).path,'patch');await idle(v);await check(v,new Set([...scope.owners].map(id=>'a:'+id)));}finally{v.dispose();}
});
// A low source wall cannot be found by roof-cut height alone. Check old and
// new aligned planes, section-owned additions and all raw surface attributes.
for(const kind of ['gable','shed'])for(const style of ['closed','pent'])for(const turned of [false,true])
await test('end_source_cold_patch_'+kind+'_'+style+'_'+turned,async()=>{
 input.case='set_closed_end_wall';const p=corpusFixture();delete input.case;
 const b=p.buildings[0],s=b.roof.sections.find(s=>s.id==='porch-roof');s.kind=kind;s.low_side='x1';s.plate=12;s.gable_ends={y0:style};
 if(turned){
  const {roofPoint}=await import(file('static/twin/roof_supports.js'));s.roof_frame={origin:[0,0],angle:Math.PI/6};
  b.porches[0].polygon=b.porches[0].polygon.map(p=>roofPoint(s,p));
  b.porches[0].columns.forEach(c=>c.at=roofPoint(s,c.at));
  const wall=b.walls.find(w=>w.id==='end-source');wall.from=roofPoint(s,wall.from);wall.to=roofPoint(s,wall.to);
 }
 const v=await mount(p);
 try{
  const next=structuredClone(p),w=next.buildings[0].walls.find(w=>w.id==='end-source');
  w.thickness=.8;w.materials={siding:{id:'ceramic',color:'#aabbcc'}};
  const scope=structurePatch(b,next.buildings[0]);assert.equal(scope.fallback,null);assert.ok(scope.roofs.has(s.id));assert.ok(scope.porches.has('porch'));
  const cold=buildTwin(next,kit,'low');await cold.ready;
  try{
   const additions=[];cold.root.traverse(o=>{for(const r of o.userData.snapRanges||[])if(['porch-beam','porch-fascia-extension','gable-end-wall','gable-pent','gable-pent-soffit','gable-pent-fascia'].includes(r.part||r.bakePart))additions.push(r);});
   assert.ok(additions.some(r=>(r.part||r.bakePart)==='gable-end-wall'));
   for(const r of additions)assert.equal(r.pieceId,(r.part||r.bakePart)==='porch-beam'?'porch':s.id,'addition owner '+(r.part||r.bakePart));
   assert.equal((await v.settle(next)).path,'patch');await idle(v);
   assert.deepEqual(extractEaves(next,v.roofSurfaces,kit),extractEaves(next,cold.roofSurfaces,kit),'end attachments feed rain');
  }finally{disposeObject(cold.root,{keepMaterials:new Set(lastMaterials(v))});}
  await check(v,new Set([...scope.owners].map(id=>'a:'+id)));
  // Moving the source out of the one-foot read band must replace the old end.
  const moved=structuredClone(next),source=moved.buildings[0].walls.find(w=>w.id==='end-source');source.from[1]-=3;source.to[1]-=3;
  const leaving=structurePatch(next.buildings[0],moved.buildings[0]);assert.equal(leaving.fallback,null);assert.ok(leaving.roofs.has(s.id));
  assert.equal((await v.settle(moved)).path,'patch');await idle(v);await check(v,new Set([...leaving.owners].map(id=>'a:'+id)));
 }finally{v.dispose();}
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=240)
    print(output)
    sys.exit(code)
