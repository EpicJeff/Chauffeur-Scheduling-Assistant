"""Scoped cold roof generation: retained neighbours, covers and release lanes."""
from pathlib import Path
import sys
from twin_editor_dom import run_node
from test_twin_structure_patch_js import DRIVER as STRUCTURE

ROOT = Path(__file__).resolve().parents[1]
DRIVER = STRUCTURE.split("for(const ceiling of", 1)[0] + r"""
const {solarPlanes}=await import(file('static/twin/twin_solar.js'));
const {extractEaves}=await import(file('static/twin/sky/eave_streams.js'));
const {gutterPlacement}=await import(file('static/twin/gutters.js'));
await test('generation_height_query_matches_cold_roofs_and_refreshes_between_builds',async()=>{
 const {createRoofHeightQuery,heightAt,joinedSections,tuckedSections}=await import(file('static/twin/twin_roof.js'));
 for(const kind of ['gable','hip','shed','flat']){
  const authored=[{id:'low',kind,rect:[0,0,12,12],plate:8,pitch:4,ridge:'x',low_side:'x0',overhang:.5},
   {id:'high',kind:'shed',rect:[6,0,14,12],plate:11,pitch:3,low_side:'y0',overhang:.5}];
  const sections=tuckedSections(joinedSections(authored),[{id:'L1',elevation:0,ceiling:8}],authored);
  const query=createRoofHeightQuery();
  for(let x=-1;x<=15;x+=.25)for(let y=-1;y<=13;y+=.5)assert.equal(query(sections,x,y),heightAt(sections,x,y));
 }
 const s={id:'rotated',kind:'gable',rect:[0,0,12,12],plate:8,pitch:4,ridge:'x',overhang:.5,roof_frame:{angle:.3,origin:[6,6]}};
 for(const plate of [8,12]){
  s.plate=plate;const query=createRoofHeightQuery();
  for(let x=-1;x<=15;x+=.5)for(let y=-1;y<=13;y+=.5)assert.equal(query([s],x,y),heightAt([s],x,y));
 }
});
function roofFixture(){
 input.case='move_wall_roof_join';const p=corpusFixture();delete input.case;
 const b=p.buildings[0];b.porches=[];
 b.roofs[0].edges.forEach(e=>{if(e.setting==='sloped')e.gutter=true;});
 b.roof.sections.push({id:'remote-roof',roof:'remote-roof',kind:'gable',rect:[40,0,52,12],plate:17,pitch:6,ridge:'x',overhang:1});
 const plane=solarPlanes(b).find(p=>p.roof==='roof');
 // This lies on a real face and must survive every test, not an empty zone.
 const centre=[0,1].map(axis=>plane.triangles[0].reduce((n,p)=>n+p[axis]/3,0));
 b.solar_zones=[{id:'solar',roof:'roof',plane:plane.plane,rect:[centre[0]-.15,centre[1]-.15,centre[0]+.15,centre[1]+.15],panel_width:.1,panel_height:.1,gap:0}];
 return p;
}
await test('chimneys_refresh_for_wall_and_floor_patches_without_mutating_scope',async()=>{
 for(const field of ['walls','floors','roofs'])for(const sliced of [false,true]) {
  const p=roofFixture(),b=p.buildings[0];
  b.chimneys=[{id:'outside-chimney',at:[20,-3],size_ft:[2,2],top_ft:3}];
  const scope={walls:new Set(),rooms:new Set(),floors:new Set(),roofs:new Set(),porches:new Set(),children:new Set(),owners:new Set()};
  const id=field==='walls'?b.walls[0].id:field==='floors'?b.rooms[0].id:b.roof.sections[0].id;
  scope[field].add(id);scope.owners.add(id);
  const original=structuredClone(scope);
  const patch=buildStructurePatch(p,b,scope,kit,'low',sliced?{slices:{yieldFrame:async()=>{}}}:{});
  await patch.ready;
  try {
   assert.deepEqual(scope,original,'caller scope stays unchanged');
   assert.notEqual(patch.structureOwners,scope.owners,'replacement owners are a local copy');
   assert.ok(patch.structureOwners.has('outside-chimney'),'replacement removes old chimney geometry');
   assert.ok(patch.pieces.has('a:outside-chimney'),'fallback chimney regenerated on '+field);
  } finally {patch.discard ? patch.discard() : disposeObject(patch.root);}
 }
});
await test('children_only_patch_keeps_chimneys',async()=>{
 for(const sliced of [false,true]) {
  const p=roofFixture(),b=p.buildings[0];
  b.chimneys=[{id:'outside-chimney',at:[20,-3],size_ft:[2,2],top_ft:3}];
  const scope={walls:new Set(),rooms:new Set(),floors:new Set(),roofs:new Set(),porches:new Set(),children:new Set(['some-item']),owners:new Set(['some-item']),childrenOnly:true};
  const patch=buildStructurePatch(p,b,scope,kit,'low',sliced?{slices:{yieldFrame:async()=>{}}}:{});
  await patch.ready;
  try {
   assert.ok(!patch.structureOwners.has('outside-chimney'),'children-only patch never builds chimneys, so must not replace them');
  } finally {patch.discard ? patch.discard() : disposeObject(patch.root);}
 }
});
await test('room_scope_pads_unlinked_wall_faces',()=>{
 const b=corpusFixture().buildings[0];b.roof.sections=[];
 b.rooms[1].joints=['upper-j0','upper-j1','upper-j2','upper-j3'];
 b.walls.push({id:'touching',level:'L2',from:[12.2,4],to:[12.2,8],thickness:.5,exterior:false,height:8});
 const next=structuredClone(b);next.rooms[1].flat_ceiling=false;
 assert.ok(structurePatch(b,next).walls.has('touching'),'wall face reaches the room beyond its centreline');
});
await test('roof_scope_covers_join_partners_but_excludes_remote_section',()=>{
 const p=roofFixture(),local=applyLocal(p,{op:'move_wall',building:'a',wall:'upper-w1',by:-1});
 const scope=structurePatch(p.buildings[0],local.plan.buildings[0]);
 assert.equal(scope.fallback,null);assert.deepEqual([...scope.roofs].sort(),['join','roof']);
 for(const id of ['gable-window','solar','roof-item'])assert.ok(scope.owners.has(id),id);
});
await test('roof_scope_reads_old_and_new_upper_floor_cutters',()=>{
 const p=roofFixture(),b=p.buildings[0];b.roof.sections.find(s=>s.id==='remote-roof').plate=8;
 const next=structuredClone(b);next.levels[1].outline=square(40,0);next.walls[0].height=7;
 const scope=structurePatch(b,next);
 assert.equal(scope.fallback,null);assert.ok(scope.roofs.has('remote-roof'),'new slab coverage cuts a roof remote from the changed wall');
});
await test('ambiguous_roof_ownership_keeps_fallback',()=>{
 const b=corpusFixture().buildings[0];delete b.roof.sections[0].rect;
 const next=structuredClone(b);next.walls[0].height=7;
 assert.equal(structurePatch(b,next).fallback,'ambiguous roof ownership');
});
await test('carried_roof_coordinates_require_existing_scoped_owners',()=>{
 const b=roofFixture().buildings[0];
 const edited=()=>{const next=structuredClone(b);next.walls.find(w=>w.id==='upper-w1').height=7;return next;};
 const carried=edited();carried.roof.sections.find(s=>s.id==='roof').rect[2]--;
 carried.roofs[0].area[1][0]--;carried.roofs[0].area[2][0]--;
 assert.equal(structurePatch(b,carried).fallback,null,'scoped cold roof owns carried coordinates');
 const remote=edited();remote.roof.sections.find(s=>s.id==='remote-roof').rect[2]++;
 assert.equal(structurePatch(b,remote).fallback,'roof changes','remote envelope is not silently retained');
 for(const field of ['materials','support','thickness_ft']){
  const next=edited();next.roof.sections[0][field]=field==='materials'?{roof:{color:'#ff0000'}}:field==='support'?{kind:'post',count:2}:.8;
  assert.equal(structurePatch(b,next).fallback,'roof changes',field+' still needs the explicit roof path');
 }
 for(const remove of [false,true]){
  const next=edited();if(remove)next.roof.sections.pop();else next.roof.sections.push({...next.roof.sections[0],id:'added'});
  assert.equal(structurePatch(b,next).fallback,'roof changes','section ownership must remain stable');
 }
});
await test('explicit_roof_geometry_edit_without_structure_still_rebuilds',async()=>{
 const p=roofFixture(),v=await mount(p);
 try{
  const next=structuredClone(p);next.buildings[0].roof.sections[0].rect[2]--;
  assert.equal(structurePatch(p.buildings[0],next.buildings[0]),null);
  assert.equal((await v.settle(next)).path,'rebuild');await idle(v);
  assert.equal((await v.verifyParity()).ok,true);
 }finally{v.dispose();}
});
await test('supported_roof_scope_reads_authored_posts_beyond_the_slab',()=>{
 input.case='move_wall_roof_awning';const p=corpusFixture();delete input.case;
 const b=p.buildings[0],roof=b.roofs.find(r=>r.id==='awning');roof.support.at={'0':[40,6]};
 b.rooms.push({id:'remote-ground',level:'L1',joints:['rg0','rg1','rg2','rg3'],polygon:square(38,4,4),state:'settled'});
 const next=structuredClone(b);next.rooms.find(r=>r.id==='remote-ground').floor_offset_ft=.5;
 const scope=structurePatch(b,next);
 assert.equal(scope.fallback,null);assert.ok(scope.roofs.has('awning'),'post footing samples the edited room');
});
await test('drainage_changes_outside_scoped_roofs_keep_fallback',()=>{
 const p=roofFixture();p.buildings[1].roof.sections[0].gutters={y0:true,y1:true};
 const local=applyLocal(p,{op:'move_wall',building:'a',wall:'upper-w1',by:-1}),scope=structurePatch(p.buildings[0],local.plan.buildings[0]);
 assert.equal(structureGuttersCovered(gutterPlacement(p),gutterPlacement(local.plan),p.buildings[0],local.plan.buildings[0],scope),true);
 const other=structuredClone(local.plan);other.buildings[1].position[0]++;
 assert.ok(gutterPlacement(other).runs.some(r=>r.building==='b'),'neighbour has real gutter geometry');
 assert.notDeepEqual(gutterPlacement(other),gutterPlacement(local.plan),'new immutable plan moves neighbour drainage');
 assert.equal(structureGuttersCovered(gutterPlacement(p),gutterPlacement(other),p.buildings[0],other.buildings[0],scope),false);
});
for(const lane of ['non-kept','equal-plan','escape'])await test('roof_patch_'+lane,async()=>{
 const p=roofFixture(),v=await mount(p),other=v.groups.levels['b:L1'],level=v.groups.levels['a:L2'];
 try{
  const neighbours=new Set(['a:remote-roof','b:w0','b:room','b:roof']);
  const bytes=raw(v.scene,neighbours),remoteSurface=v.roofSurfaces.get('b');
  const remoteObjects=[];v.scene.traverse(o=>{if(o.userData.snapRanges?.some(r=>r.pieceId==='remote-roof'))remoteObjects.push(o);});
  const initial=await v.verifyParity();assert.equal(initial.ok,true,JSON.stringify(initial.diffs));
  // Pin real panels, gutters and the gable window in the drawn fixture.
  const fp=fingerprintScene(v.scene);
  assert.ok([...fp.values()].some(r=>r.owner==='a:solar'),'fixture draws solar panels');
  assert.ok([...fp.values()].some(r=>r.owner==='a:gable-window'),'fixture draws gable opening');
  assert.ok(gutterPlacement(p).runs.length,'fixture draws gutter runs');
  globalThis.parityPlans=[];
  const local=applyLocal(p,{op:'move_wall',building:'a',wall:'upper-w1',by:-1});
  if(lane!=='non-kept'){
   v.rebuildLevel('a','L2',local.plan,local.touched,{keep:true});
   assert.equal(parityPlans.length,0,'preview performs no regeneration');
  }
  if(lane==='escape')v.rebuildLevel('a','L2',p,local.touched,{keep:true});
  const next=lane==='escape'?p:local.plan;
  assert.equal((await v.settle(next)).path,'patch');await idle(v);
  assert.equal(parityPlans.length,0);assert.equal(v.hasPendingPreview(),false);
  assert.equal(v.groups.levels['b:L1'],other);assert.equal(v.groups.levels['a:L2'],level);
  assert.equal(v.roofSurfaces.get('b'),remoteSurface);
  assert.deepEqual(raw(v.scene,neighbours),bytes,'retained CPU arrays are byte identical');
  for(const object of remoteObjects)assert.ok(object.parent,'untouched section render object retained');
  const cold=buildTwin(next,kit,'low');await cold.ready;
  try{
   assert.deepEqual(extractEaves(next,v.roofSurfaces,kit),extractEaves(next,cold.roofSurfaces,kit),'rain receives complete cold envelope');
   const expected=cold.roofSurfaces.get('a'),actual=v.roofSurfaces.get('a');
   for(const name of ['positions','section','side','edge'])assert.deepEqual(actual[name],expected[name],name);
   for(const owner of ['a:roof','a:join','a:solar'])assert.deepEqual(actual.coverParts.get(owner),expected.coverParts.get(owner),owner+' cover');
  }finally{disposeObject(cold.root,{keepMaterials:new Set(lastMaterials(v))});}
  await check(v,new Set(['a:roof','a:join','a:gable-window','a:solar','a:upper-w1','a:upper']));
 }finally{v.dispose();delete globalThis.parityPlans;}
});
await test('supported_roof_repeated_patches_do_not_duplicate_nested_domains',async()=>{
 input.case='move_wall_roof_awning';const p=corpusFixture();delete input.case;
 const v=await mount(p);
 try{
  for(const by of [-1,-2,0]){
   const local=by?applyLocal(p,{op:'move_wall',building:'a',wall:'upper-w1',by}):{plan:p};
   assert.equal((await v.settle(local.plan)).path,'patch');await idle(v);
   await check(v,new Set(['a:awning','a:roof','a:upper-w1']));
  }
 }finally{v.dispose();}
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=180)
    print(output)
    sys.exit(code)
