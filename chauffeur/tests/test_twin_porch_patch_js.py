"""Porch dependencies use cold owner patches and preserve unrelated domains."""
from pathlib import Path
import json
import sys
from twin_editor_dom import run_node
from test_twin_structure_patch_js import DRIVER as STRUCTURE

ROOT = Path(__file__).resolve().parents[1]
DRIVER = STRUCTURE.split('for(const ceiling of', 1)[0] + r"""
const {extractEaves}=await import(file('static/twin/sky/eave_streams.js'));
function porchFixture(screened=true){
 input.case='move_wall_porch_room'+(screened?'_screened':'');const p=corpusFixture();delete input.case;
 const b=p.buildings[0];
 if(screened)b.porches[0].foundation={type:'solid'};
 b.porches[0].gutter=true;
 b.roof.sections.find(s=>s.id==='porch-roof').gutters={x0:true,x1:true};
 b.rooms.push({id:'remote-room',level:'L1',polygon:square(60,40,4),state:'settled'});
 b.porches.push({id:'remote-porch',level:'L1',polygon:square(60,-5,4),floor:1,columns:[{id:'remote-post',at:[61,-4],size:.5}]});
 b.roof.sections.push({id:'remote-roof',kind:'gable',rect:[60,-5,64,-1],plate:8,pitch:4,ridge:'y',overhang:.5,gable_beam:true,gable_ends:{y0:'pent'}});
 return p;
}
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
for(const screened of [false,true])for(const lane of ['normal','kept','escape'])await test('porch_cold_patch_'+screened+'_'+lane,async()=>{
 const p=porchFixture(screened),v=await mount(p);await v.setEditableLevel(null);
 try{
  const neighbours=new Set(['a:remote-room','a:remote-porch','a:remote-post','a:remote-roof','b:w0','b:room','b:roof']);
  const bytes=raw(v.scene,neighbours),level=v.groups.levels['a:L1'],other=v.groups.levels['b:L1'],surface=v.roofSurfaces.get('b');
  assert.ok(bytes.length);assert.equal((await v.verifyParity()).ok,true);
  const local=applyLocal(p,{op:'move_wall',building:'a',wall:'w0',by:-1});
  const scope=structurePatch(p.buildings[0],local.plan.buildings[0]);
  assert.equal(scope.fallback,null);assert.deepEqual([...scope.porches],['porch']);
  for(const id of ['porch','porch-roof','post:porch:0','post:porch:1','pstair:porch:0'])assert.ok(scope.owners.has(id),id);
  const patch=buildStructurePatch(local.plan,local.plan.buildings[0],scope,kit,'low');await patch.ready;
  for(const key of patch.pieces.keys())assert.ok(scope.owners.has(key.slice(2)),'only scoped owners: '+key);
  disposeObject(patch.root,{keepMaterials:new Set(lastMaterials(v))});
  globalThis.parityPlans=[];
  if(lane!=='normal')v.rebuildLevel('a','L1',local.plan,local.touched,{keep:true});
  if(lane==='escape')v.rebuildLevel('a','L1',p,local.touched,{keep:true});
  const next=lane==='escape'?p:local.plan;
  assert.equal((await v.settle(next)).path,'patch');await idle(v);
  assert.equal(parityPlans.length,0);assert.equal(v.hasPendingPreview(),false);
  assert.ok(v.groups.levels['a:L1']===level);assert.ok(v.groups.levels['b:L1']===other);assert.ok(v.roofSurfaces.get('b')===surface);
  assert.deepEqual(raw(v.scene,neighbours),bytes,'neighbour bytes');
  const cold=buildTwin(next,kit,'low');await cold.ready;
  try{
   for(const owner of scope.owners)assert.deepEqual(v.roofSurfaces.get('a').coverParts.get('a:'+owner),cold.roofSurfaces.get('a').coverParts.get('a:'+owner),'cover '+owner);
   assert.deepEqual(extractEaves(next,v.roofSurfaces,kit),extractEaves(next,cold.roofSurfaces,kit),'rain cover/eaves');
  }finally{disposeObject(cold.root,{keepMaterials:new Set(lastMaterials(v))});}
  await check(v,new Set([...scope.owners].map(id=>'a:'+id)));
  // Equal answers reuse the patch; later patches cannot leave old gable beams,
  // roof-check lines, screen ranges or flights in the retained material batch.
  assert.equal((await v.settle(structuredClone(next))).path,'deform');
  const again=applyLocal(p,{op:'move_wall',building:'a',wall:'w0',by:-2});
  assert.equal((await v.settle(again.plan)).path,'patch');await idle(v);
  await check(v,new Set([...scope.owners].map(id=>'a:'+id)));
 }finally{v.dispose();delete globalThis.parityPlans;}
});
await test('post_after_structure_patch_uses_live_cold_context',async()=>{
 const p=porchFixture(false),v=await mount(p);
 try{
  const next=structuredClone(p);next.buildings[0].rooms.find(r=>r.id==='porch').floor_offset_ft=.5;
  assert.equal((await v.settle(next)).path,'patch');await idle(v);
  const post=applyLocal(next,{op:'update_porch_post',building:'a',porch:'porch',post:'post:porch:0',at:[2,-4],size:.75});
  v.rebuildLevel('a','L1',post.plan,{columns:['post:porch:0']},{postPreview:true});
  await v.settle(post.plan);await idle(v);
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
 }finally{v.dispose();}
});
await test('legacy_polygon_match_lost_emits_independent_porch_slab',async()=>{
 const p=porchFixture(false),b=p.buildings[0];b.rooms.find(r=>r.id==='porch').id='legacy-room';
 const next=structuredClone(p);next.buildings[0].rooms.find(r=>r.id==='legacy-room').polygon=square(25,-5,5);
 const scope=structurePatch(b,next.buildings[0]);assert.equal(scope.fallback,null);assert.ok(scope.porches.has('porch'));
 const v=await mount(p);
 try{assert.equal((await v.settle(next)).path,'patch');await idle(v);await check(v,new Set([...scope.owners].map(id=>'a:'+id)));}finally{v.dispose();}
});
await test('explicit_porch_configuration_keeps_precise_fallback',()=>{
 const b=porchFixture().buildings[0],next=structuredClone(b);next.walls[0].height=7;next.porches[0].screened=false;
 assert.equal(structurePatch(b,next).fallback,'porch configuration changes');
});
for(const lane of ['normal','kept','escape'])await test('owner_fixture_porch_wall_'+lane,async()=>{
 Object.assign(kit,input.houseKit);
 const p=input.plan,b=p.buildings.find(b=>b.id==='pool-house');
 // Same exterior segment as test_twin_edit_parity_live._wall_operation.
 const w=b.walls.find(w=>w.level==='L1' && w.exterior && w.from[1]===0 && w.to[1]===0
  && Math.min(w.from[0],w.to[0])<15.5 && Math.max(w.from[0],w.to[0])>15.5);
 assert.ok(w);const local=applyLocal(p,{op:'move_wall',building:b.id,wall:w.id,by:1});assert.ok(local);
 const scope=structurePatch(b,local.plan.buildings.find(x=>x.id===b.id));assert.equal(scope.fallback,null);
 assert.ok(scope.porches.size);assert.ok(scope.roofs.size);
 globalThis.__THREE_BOX=T.BoxGeometry;globalThis.__THREE_MESH=T.Mesh;globalThis.__THREE_STD=T.MeshStandardMaterial;
 const v=await mount(p),other=p.buildings.find(x=>x.id!==b.id),level=v.groups.levels[b.id+':L1'],identity=v.groups.levels[other.id+':L1'];
 try{
  const neighbours=new Set([...fingerprintScene(v.scene).values()].filter(r=>r.owner.startsWith(other.id+':')).map(r=>r.owner));
  const bytes=raw(v.scene,neighbours);
  if(lane!=='normal')v.rebuildLevel(b.id,'L1',local.plan,local.touched,{keep:true});
  if(lane==='escape')v.rebuildLevel(b.id,'L1',p,local.touched,{keep:true});
  assert.equal((await v.settle(lane==='escape'?p:local.plan)).path,'patch');await idle(v);
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
  assert.ok(v.groups.levels[b.id+':L1']===level);assert.ok(v.groups.levels[other.id+':L1']===identity);
  assert.deepEqual(raw(v.scene,neighbours),bytes);assert.equal(v.hasPendingPreview(),false);
 }finally{v.dispose();}
});
finish();
"""

if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
    from services import twin_model_bridge, twin_plan
    plan, _ = twin_plan.normalize(json.loads((ROOT / 'tests/fixtures/twin_model/household-2026-11-09.json').read_text(encoding='utf-8')))
    model, _ = twin_model_bridge.assemble(plan)
    house_kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    house_kit['manifest'] = {}
    code, output = run_node(DRIVER, {'root': ROOT.as_posix(), 'plan': twin_model_bridge.flatten(model), 'houseKit': house_kit}, timeout=240)
    print(output)
    sys.exit(code)
