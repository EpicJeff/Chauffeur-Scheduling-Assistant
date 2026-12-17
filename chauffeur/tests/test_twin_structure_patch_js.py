"""Wall/room release patches use cold surfaces and retain neighbouring ranges."""
from pathlib import Path
import sys
from twin_editor_dom import run_node
from test_twin_edit_parity_js import DRIVER as CORPUS, SERVER_WRAP
from test_twin_opening_patch_js import DRIVER as OPENING

ROOT = Path(__file__).resolve().parents[1]
def replace_checked(source, needle, replacement):
    assert needle in source, f'Missing test source patch: {needle}'
    return source.replace(needle, replacement)

# Reuse the real asymmetric-model corpus, not a second imitation generator.
# Include the shared attribute/UV checker without its opening scenarios.
DRIVER = CORPUS.split('const cases={', 1)[0] + 'function attributes(' + OPENING.split('function attributes(', 1)[1].split('await test(', 1)[0]
DRIVER = replace_checked(DRIVER, "import {buildTwin as build}", "import {buildStructurePatch as structureBuild,buildTwin as build}")
DRIVER = replace_checked(DRIVER,
    'export function buildTwin(...args)', r'''export function buildStructurePatch(...args) {
      globalThis.structuralPatchCalls?.push(args[2]);
      const patch=structureBuild(...args);
      if(globalThis.rejectStructurePatch){
        globalThis.failedStructurePatch=patch;
        patch.ready=patch.ready.then(()=>{throw Error('test patch failure');});
      }
      return patch;
    }
    export function buildTwin(...args)''')
DRIVER = replace_checked(DRIVER, 'const twin=build(...args);', 'const twin=build(...args);globalThis.parityBuilt=twin;')
DRIVER = replace_checked(DRIVER, "  return url.startsWith('file:')", r"""
  if(url.endsWith('/twin_yard.js')){
    const loaded=next(url,{...ctx,format:'module'});
    return {...loaded,format:'module',source:String(loaded.source).replace(
      /export async function buildYard\([^\r\n]+\) \{/,
      '$& globalThis.watchedYardBuilds?.push(plan);')};
  }
  if(url.endsWith('/twin_view.js')){
    const loaded=next(url,{...ctx,format:'module'});
    return {...loaded,format:'module',source:String(loaded.source).replace(
      'function paintSelection({ renderNow = true } = {}) {',
      'function paintSelection({ renderNow = true } = {}) { globalThis.selectionPaints?.push({plan,boundsCache});')};
  }
  if(url.endsWith('/structure_patch.js')){
    const loaded=next(url,{...ctx,format:'module'});
    return {...loaded,format:'module',source:String(loaded.source).replace(
      'export function structurePatch(before, after, stretched = null) {',
      'export function structurePatch(before, after, stretched = null) { if(globalThis.rejectFullPreviewScope)throw Error("Full scope during pointer input");').replace(
      'const roofIds = new Set([before, after].flatMap',
      'globalThis.gutterCoverageInputs?.push({previous,next,id:after.id}); const roofIds = new Set([before, after].flatMap')};
  }
  return url.startsWith('file:')""")
DRIVER += r"""
const {structurePatch,structureGuttersCovered,structureRoofsCovered,groundStructureScope}=await import(file('static/twin/structure_patch.js'));
const {buildStructurePatch}=await import(file('static/twin/twin_generator.js'));
const {buildingBase}=await import(file('static/twin/twin_ground.js'));
const {createDrag}=await import(file('static/twin/editor/drag.js'));
await test('edge_matched_roofs_close_over_every_porch_owner',()=>{
 for(const operation of ['set_porch_beam_edge_band','set_gable_ends_edge_band']){
  input.case=operation;const b=corpusFixture().buildings[0];delete input.case;
  const next=structuredClone(b);
  if(operation.startsWith('set_porch'))next.porches[0].porch_beam=false;
  else next.roof.sections.find(s=>s.id==='porch-roof').gable_ends={y1:'closed'};
  const scope=structurePatch(b,next);assert.equal(scope.fallback,null);
  assert.ok(scope.roofs.has('porch-roof'),operation+' scopes edge-matched roof');
  for(const id of ['porch','post:porch:0','post:porch:1','pstair:porch:0'])
   assert.ok(scope.owners.has(id),operation+' owns '+id);
 }
});
await test('standalone_porch_geometry_requires_topology_follow',()=>{
 for(const field of ['polygon','read_geometry']){
  const b=corpusFixture().buildings[0],next=structuredClone(b);
  if(field==='polygon')next.porches[0].polygon[0][0]-=2;else next.porches[0].read_geometry={outline:[[1,2],[3,4]]};
  const scope=structurePatch(b,next);
  assert.equal(scope.fallback,'porch configuration changes',field+' is not a topology follow');
  assert.equal(scope.allowFollow,false);
 }
});
await test('legacy_porch_indices_match_scope_and_coverage',()=>{
 for(const collection of ['porches','porches_detail']){
  const b=corpusFixture().buildings[0],p=b.porches[0];delete p.id;delete b.porches;
  b.porch={polygon:[[40,40],[44,40],[44,44],[40,44]],columns:[]};b[collection]=[p];
  const next=structuredClone(b);next[collection][0].porch_beam=false;
  const scope=structurePatch(b,next);assert.equal(scope.fallback,null,collection);
  assert.ok(scope.porches.has('porch:1'),collection+' accounts for the legacy singleton');
 }
});
await test('porch_gutter_on_unscoped_tall_roof_requires_named_fallback',()=>{
 const b=corpusFixture().buildings[0];b.porches[0].gutter=true;
 b.roof.sections=[{id:'tall',kind:'gable',rect:[0,-5,12,0],plate:16,pitch:4,ridge:'y',overhang:1}];
 const next=structuredClone(b);next.porches[0].columns[0].at[0]+=1;
 const scope=structurePatch(b,next);assert.equal(scope.roofs.has('tall'),false);
 const placement=x=>({runs:[{id:'run',building:b.id,segments:[{roof:null,porch:'porch'}]}],
  spouts:[{id:'spout',run:'run',edge:{roof:null,porch:'porch'},at:[x,0,0]}]});
 assert.equal(structureGuttersCovered(placement(1),placement(2),b,next,scope),false,'unscoped roof owns the changed spout');
 scope.roofs.add('tall');assert.equal(structureGuttersCovered(placement(1),placement(2),b,next,scope),true);
});
await test('porch_only_changes_own_complete_assemblies_without_unrelated_rooms',()=>{
 for(const field of ['columns','stairs','screened','porch_beam'])for(const collection of ['porch','porches','porches_detail']){
  input.case='set_porch_beam_room';const b=corpusFixture().buildings[0];delete input.case;
  const porch=b.porches[0];delete b.porches;
  b[collection]=collection==='porch'?porch:[porch];
  b.rooms.push({id:'unrelated',level:'L1',walls:['remote'],polygon:[[12,-5],[24,-5],[24,0],[12,0]]});
  const next=structuredClone(b),p=collection==='porch'?next.porch:next[collection][0];
  if(field==='columns')p.columns.push({id:'new-post',at:[6,-5],size:.5});
  else if(field==='stairs')p.stairs=[{id:'new-stair',at:[6,-5],width_ft:3}];
  else p[field]=true;
  // The fixture does not store porch_beam, so either boolean is a real edit.
  const scope=structurePatch(b,next);
  assert.ok(scope,collection+' '+field);assert.equal(scope.fallback,null);
  assert.ok(scope.porches.has('porch'));assert.ok(scope.rooms.has('porch'));
  assert.ok(scope.roofs.has('porch-roof'),'roof over the changed porch');
  assert.equal(scope.rooms.has('unrelated'),false,'no level-wide room ownership');
  const unsupported=structuredClone(next),changed=collection==='porch'?unsupported.porch:unsupported[collection][0];
  changed.floor=3;
  assert.equal(structurePatch(b,unsupported).fallback,'porch configuration changes','unproven porch settings keep a named fallback');
 }
});
await test('room_kind_conversion_owns_the_created_porch_details',()=>{
 const p=corpusFixture(),next=applyLocal(p,{op:'set_room_kind',building:'a',room:'room',kind:'porch'}).plan;
 const scope=structurePatch(p.buildings[0],next.buildings[0]);assert.equal(scope.fallback,null);
 assert.ok(scope.porches.has('room'));assert.ok(scope.rooms.has('room'));
 for(let i=0;i<4;i++)assert.ok(scope.owners.has(`post:room:${i}`),'new post owner '+i);
});
await test('room_owned_beam_switch_does_not_scope_the_adjacent_house_room',()=>{
 input.case='set_porch_beam_room';const b=corpusFixture().buildings[0];delete input.case;
 const next=structuredClone(b);next.rooms.find(r=>r.id==='porch').porch_beam=false;
 const scope=structurePatch(b,next);assert.equal(scope.fallback,null);
 assert.ok(scope.porches.has('porch'));assert.ok(scope.rooms.has('porch'));assert.ok(scope.roofs.has('porch-roof'));
 assert.equal(scope.rooms.has('room'),false,'beam switch is not a topology change');
});
await test('porch_post_closes_over_all_sections_of_the_roof_group',()=>{
 input.case='set_porch_beam_room';const b=corpusFixture().buildings[0];delete input.case;
 b.roof.sections=b.roof.sections.filter(s=>s.id!=='porch-roof');
 b.roof.sections.push({id:'leg-a',roof:'leg-a',roof_group:'porch',level:'L1',kind:'shed',rect:[0,-5,6,0],plate:8,pitch:4,low_side:'y0'},
  {id:'leg-b',roof:'leg-b',roof_group:'porch',level:'L1',kind:'shed',rect:[6,-5,12,0],plate:8,pitch:4,low_side:'y0'});
 const next=structuredClone(b);next.porches[0].columns[0].at[0]+=1;
 const scope=structurePatch(b,next);assert.equal(scope.fallback,null);
 for(const id of ['leg-a','leg-b'])assert.ok(scope.roofs.has(id),'roof group includes '+id);
 const placement=roof=>({runs:[{id:'run',building:b.id,segments:[{roof}]}],spouts:[{id:'spout',run:'run',edge:{roof}}]});
 assert.equal(structureGuttersCovered(placement('leg-a'),placement('leg-b'),b,next,scope),true,'both roof legs own drainage');
 assert.equal(structureGuttersCovered(placement('leg-a'),placement('unrelated'),b,next,scope),false,'outside drainage still falls back');
});
await test('roof_closure_uses_the_same_unit_key_beyond_spatial_join_reach',()=>{
 const b=corpusFixture().buildings[0];b.porches=[];
 b.roof.sections=[{id:'near',roof:'near',roof_group:'unit',level:'L1',kind:'shed',rect:[0,-5,12,0],plate:8,pitch:4,low_side:'y0'},
  {id:'far',roof:'far',roof_group:'unit',level:'L1',kind:'shed',rect:[80,-5,92,0],plate:8,pitch:4,low_side:'y0'}];
 const next=structuredClone(b);next.walls.find(w=>w.id==='w0').thickness=.8;
 const scope=structurePatch(b,next);assert.equal(scope.fallback,null);
 assert.ok(scope.roofs.has('near'));assert.ok(scope.roofs.has('far'),'unit closure is not just a bounds overlap');
});
await test('gable_end_only_edit_includes_the_supplying_wall_and_porch',()=>{
 input.case='set_gable_ends';const b=corpusFixture().buildings[0];delete input.case;
 const next=structuredClone(b);
 next.roof.sections.find(s=>s.id==='porch-roof').gable_ends={y0:'closed'};
 next.roofs.find(s=>s.id==='porch-roof').gable_ends={y0:'closed'};
 const scope=structurePatch(b,next);assert.equal(scope.fallback,null);
 assert.ok(scope.porches.has('porch'));assert.ok(scope.roofs.has('porch-roof'));
 assert.ok(scope.walls.has('end-source'),'short supplying wall is a read dependency');
 const unsupported=structuredClone(next);unsupported.roof.sections.find(s=>s.id==='porch-roof').thickness_ft=.8;
 assert.equal(structurePatch(b,unsupported).fallback,'roof changes','other roof settings still refuse');
 const moved=structuredClone(next);moved.roof.sections.find(s=>s.id==='porch-roof').rect[0]-=1;
 assert.equal(structurePatch(b,moved).fallback,'roof changes','gable edit cannot swallow an explicit roof move');
});
await test('explicit_roof_only_diffs_scope_walls_openings_and_exclude_unrelated_roof',()=>{
 for(const [field,value] of [['plate',18],['pitch',9],['overhang',1.5],['kind','hip'],['ridge','y'],['ends',{x0:'clip'}]]){
  input.case='set_roof_plate';const b=corpusFixture().buildings[0];delete input.case;
  b.roof.sections.push({id:'remote-roof',roof:'remote-roof',kind:'gable',rect:[40,0,52,12],plate:17,pitch:6,ridge:'x',overhang:1});
  const next=structuredClone(b);next.roof.sections[0][field]=value;
  const scope=structurePatch(b,next);
  assert.ok(scope,field+' produces a scope');assert.equal(scope.fallback,null,field+' has no fallback');
  assert.ok(scope.roofs.has('roof'),field+' scopes edited roof');
  assert.equal(scope.roofs.has('remote-roof'),false,field+' excludes unrelated roof');
  assert.ok(scope.walls.has('upper-w1'),field+' scopes walls under edited roof');
  assert.ok(scope.rooms.has('upper'),field+' scopes ceiling rooms under edited roof');
  assert.ok(scope.owners.has('gable-window'),field+' scopes gable opening');
  assert.ok(scope.owners.has('roof-item'),field+' scopes roof-hosted item');
 }
 const shedBase=corpusFixture().buildings[0];
 shedBase.roof.sections=[{id:'shed',roof:'shed',kind:'shed',rect:[0,0,12,12],plate:17,pitch:3,low_side:'x0',overhang:.5}];
 const shedNext=structuredClone(shedBase);shedNext.roof.sections[0].low_side='x1';
 const shedScope=structurePatch(shedBase,shedNext);
 assert.equal(shedScope.fallback,null);assert.ok(shedScope.roofs.has('shed'));
});
await test('explicit_roof_edit_closes_over_joins_lower_roofs_dormers_and_roof_groups',()=>{
 input.case='move_wall_roof_join';const b=corpusFixture().buildings[0];delete input.case;
 b.roof.sections.push({id:'remote',roof:'remote',kind:'gable',rect:[40,0,52,12],plate:17,pitch:6,ridge:'x',overhang:1});
 const nextJoin=structuredClone(b);nextJoin.roof.sections.find(s=>s.id==='roof').pitch=9;
 const joinScope=structurePatch(b,nextJoin);
 assert.equal(joinScope.fallback,null);
 assert.ok(joinScope.roofs.has('roof')&&joinScope.roofs.has('join'),'join partner closes into scope');
 assert.equal(joinScope.roofs.has('remote'),false,'unrelated roof stays excluded');

 input.case='move_wall_lower_roof';const bl=corpusFixture().buildings[0];delete input.case;
 const nextLower=structuredClone(bl);nextLower.roof.sections.find(s=>s.id==='lean').plate=14;
 const lowerScope=structurePatch(bl,nextLower);
 assert.equal(lowerScope.fallback,null);
 assert.ok(lowerScope.roofs.has('lean')&&lowerScope.roofs.has('roof'),'lower roof edit closes over upper roof');
 assert.ok(lowerScope.walls.has('upper-w1')&&lowerScope.owners.has('upwin'),'lower roof scopes capped wall and window');

 input.case='move_wall_roof_dormer';const bd=corpusFixture().buildings[0];delete input.case;
 const nextDormer=structuredClone(bd);nextDormer.roof.sections.find(s=>s.id==='roof').pitch=9;
 const dormerScope=structurePatch(bd,nextDormer);
 assert.equal(dormerScope.fallback,null);
 assert.ok(dormerScope.roofs.has('roof')&&dormerScope.roofs.has('dormer'),'dormer closes into parent roof edit');

 const bg=corpusFixture().buildings[0];bg.porches=[];
 bg.roof.sections=[
  {id:'g1',roof:'g1',roof_group:'wrap',level:'L1',kind:'shed',rect:[0,-5,12,0],plate:8,pitch:4,low_side:'y0'},
  {id:'g2',roof:'g2',roof_group:'wrap',level:'L1',kind:'shed',rect:[80,-5,92,0],plate:8,pitch:4,low_side:'y0'},
  {id:'other',roof:'other',level:'L1',kind:'gable',rect:[40,40,52,52],plate:8,pitch:4,ridge:'x'},
 ];
 const nextGroup=structuredClone(bg);nextGroup.roof.sections[0].pitch=6;
 const groupScope=structurePatch(bg,nextGroup);
 assert.equal(groupScope.fallback,null);
 assert.ok(groupScope.roofs.has('g1')&&groupScope.roofs.has('g2'),'roof_group expands for explicit roof edits');
 assert.equal(groupScope.roofs.has('other'),false,'unrelated roof outside group stays excluded');
});
await test('room_bounds_include_touching_wall_faces_on_every_axis_and_end',()=>{
 for(const axis of [0,1])for(const end of [-1,1])for(const reverse of [false,true])for(const thickness of [.5,1]){
  // Explicit topology prevents the legacy all-walls-on-level safety net from
  // making this bounds test pass accidentally. No roof expands the scope.
  const room={id:'room',level:'L1',walls:['boundary'],polygon:[[0,0],[10,0],[10,10],[0,10]]};
  const coordinate=(end<0?0:10)+end*thickness/2;
  const from=axis===0?[coordinate,2]:[2,coordinate],to=axis===0?[coordinate,8]:[8,coordinate];
  const b={id:'a',levels:[{id:'L1',elevation:0,ceiling:8}],rooms:[room],joints:[],openings:[],stairs:[],
   walls:[{id:'touching',level:'L1',exterior:false,thickness,from:reverse?to:from,to:reverse?from:to},
    {id:'outside',level:'L1',exterior:false,thickness,from:from.map((v,i)=>v+(i===axis?end*.01:0)),to:to.map((v,i)=>v+(i===axis?end*.01:0))}]};
  const after=structuredClone(b);after.rooms[0].polygon=room.polygon.map(p=>p.map((v,i)=>v+(i===axis?-end:0)));
  const scope=structurePatch(b,after);
  assert.equal(scope.walls.has('touching'),true,JSON.stringify({axis,end,reverse,thickness}));
  assert.equal(scope.walls.has('outside'),false,'no full-thickness padding or legacy fallback');
 }
});
await test('closed end scopes its short supplying wall but not a far wall',()=>{
 input.case='set_closed_end_wall';const b=corpusFixture().buildings[0];delete input.case;
 b.roof.sections.find(s=>s.id==='porch-roof').plate=12;
 b.walls.push({id:'far',level:'L1',from:[60,40],to:[64,40],height:2,exterior:false,thickness:.5});
 for(const id of ['end-source','far']){
  const next=structuredClone(b);next.walls.find(w=>w.id===id).thickness=.8;
  const scope=structurePatch(b,next);assert.equal(scope.fallback,null,id+' stays scoped');
  assert.equal(scope.roofs.has('porch-roof'),id==='end-source',id+' precise dependency');
 }
});
async function mount(p){location.search='?test=1';const shell=new Element(),host=new Element();shell.className='editor-shell';shell.append(host);return mountTwin(host,{plan:p,kit,tier:'low',bake:false});}
async function idle(v){while(v.yardSettling)await new Promise(r=>setTimeout(r,5));if(v.yardError)throw v.yardError;}
function raw(root,owners){
 const out=[];
 root.traverse(o=>{if(!o.isMesh||o.layers.isEnabled(31))return;
  for(const r of o.userData.snapRanges||[])if(owners.has(`${r.buildingId}:${r.pieceId}`))
   out.push(JSON.stringify([r.buildingId,r.pieceId,r.part||'',r.bakePart||'',o.material.name,
    Object.entries(o.geometry.attributes).filter(([k])=>['position','normal','uv','weatherOpen'].includes(k)).sort().map(([name,a])=>
     [name,a.array.constructor.name,a.itemSize,a.normalized,Array.from(new Uint8Array(a.array.buffer,a.array.byteOffset+r.start*a.itemSize*a.array.BYTES_PER_ELEMENT,r.count*a.itemSize*a.array.BYTES_PER_ELEMENT))])]));
 });return out.sort();
}
function stairFixture(ceiling){
 const p=corpusFixture(),b=p.buildings[0];
 b.stairs=[{id:'stairs',level:'L1',to_level:'L2',from:[2,4],to:[8,4],width:2,rise_to:9,risers:12,state:'settled',ceiling}];
 b.rooms.find(r=>r.id==='upper').polygon=[[0,0],[12,0],[12,12],[0,12],[0,5],[8,5],[8,3],[0,3]];
 return p;
}
await test('path_stair_opening_guard_and_flat_ceiling_patch_equal_cold',async()=>{
 for(const edit of ['upper-room','roof','guard-wall','landing-wall']){
  const p=stairFixture('flat'),b=p.buildings[0];
  b.stairs[0]={id:'stairs',level:'L1',to_level:'L2',from:[2,4],to:[10,10],path:[[2,4],[10,4],[10,10]],
    width:3,rise_to:9,risers:15,style:'closed',opening:'headroom',
    railing:{look:'wood_spindles',left:'auto',right:'open',guard:true}};
  b.rooms.find(r=>r.id==='upper').polygon=square(0,0,12);
  if(edit==='guard-wall')b.walls.push({id:'path-rail-wall',level:'L2',from:[8.5,6],to:[8.5,10],height:9,thickness:.1});
  if(edit==='landing-wall')b.walls.push({id:'path-rail-wall',level:'L1',from:[11.5,2.5],to:[11.5,5.5],height:9,thickness:.1});
  const next=structuredClone(p),after=next.buildings[0];
  if(edit==='upper-room')after.rooms.find(r=>r.id==='upper').floor_offset_ft=.25;
  else if(edit==='roof')after.roof.sections[0].pitch+=2;
  else {after.walls.at(-1).from[0]+=20;after.walls.at(-1).to[0]+=20;}
  const scope=structurePatch(b,after);
  assert.equal(scope.fallback,null);assert.ok(scope.owners.has('stairs'),edit+' owns complete path stair');
  const v=await mount(p);
  try{
   assert.equal((await v.settle(next)).path,'patch');await idle(v);
   const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
   await check(v,new Set([...scope.owners].map(id=>'a:'+id)));
  }finally{v.dispose();}
 }
});
await test('upstairs_guard_wall_and_room_patch_equal_cold',async()=>{
 for(const edit of ['wall-away','wall-near','room-floor']){
  const p=stairFixture('flat'),b=p.buildings[0];b.roof.sections=[];
  b.stairs[0].railing={look:'wood_spindles',left:'open',right:'none',guard:true};
  b.rooms.find(r=>r.id==='upper').polygon=square(0,0,12);
  b.walls.push({id:'guard-side',level:'L2',from:[2,5],to:[8,5],height:9,thickness:.5,state:'settled'});
  if(edit==='wall-near')b.walls.at(-1).from[1]=b.walls.at(-1).to[1]=20;
  const after=structuredClone(p),next=after.buildings[0];
  if(edit==='room-floor')next.rooms.find(r=>r.id==='upper').polygon=[[0,0],[12,0],[12,4.8],[0,4.8]];
  else next.walls.at(-1).from[1]=next.walls.at(-1).to[1]=edit==='wall-away'?20:5;
  const scope=structurePatch(b,next);assert.equal(scope.fallback,null);assert.ok(scope.owners.has('stairs'),edit);
  const v=await mount(p);
  try{
   assert.equal((await v.settle(after)).path,'patch');await idle(v);
   const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
   await check(v,new Set([...scope.owners].map(id=>'a:'+id)));
  }finally{v.dispose();}
 }
});
await test('cross_level_guard_wall_patch_equal_cold',async()=>{
 for(const edge of ['foot','side'])for(const edit of ['away','near','shorten']){
  const p=stairFixture('flat'),b=p.buildings[0];b.roof.sections=[];
  b.stairs[0].railing={look:'wood_spindles',left:edge==='foot'?'auto':'open',right:'none',guard:true};
  b.rooms.find(r=>r.id==='upper').polygon=square(0,0,12);
  b.walls.push({id:'tall-guard',level:'L1',from:edge==='foot'?[2,3]:[2,5],to:edge==='foot'?[2,5]:[8,5],height:15,thickness:.5,state:'settled'});
  const shift=w=>{w.from=w.from.map(x=>x+20);w.to=w.to.map(x=>x+20);};
  if(edit==='near')shift(b.walls.at(-1));
  const after=structuredClone(p),next=after.buildings[0],wall=next.walls.at(-1);
  if(edit==='shorten')wall.height=9;
  else if(edit==='near'){wall.from=edge==='foot'?[2,3]:[2,5];wall.to=edge==='foot'?[2,5]:[8,5];}
  else shift(wall);
  // Turning off guards must omit the stair: neither storey closure nor auto
  // flight wall reads can be responsible for the dependency in this fixture.
  const controlBefore=structuredClone(b),controlAfter=structuredClone(next);
  for(const c of [controlBefore,controlAfter])c.stairs[0].railing.guard=false;
  assert.equal(structurePatch(controlBefore,controlAfter).owners.has('stairs'),false,edge+'/'+edit+' isolates touchesGuard');
  const scope=structurePatch(b,next);assert.equal(scope.fallback,null);
  assert.ok(scope.owners.has('stairs'),edge+'/'+edit+' reads old/new cross-level wall');
  const v=await mount(p);
  try{
   const before=raw(v.scene,new Set(['a:stairs']));
   assert.equal((await v.settle(after)).path,'patch');await idle(v);
   assert.notDeepEqual(raw(v.scene,new Set(['a:stairs'])),before,'guard geometry actually changes');
   const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
   await check(v,new Set([...scope.owners].map(id=>'a:'+id)));
  }finally{v.dispose();}
 }
});
await test('incomplete_stair_has_no_auto_wall_dependency',()=>{
 const b=stairFixture('flat').buildings[0];b.roof.sections=[];
 b.stairs[0].railing={left:'auto',right:'none',guard:true};delete b.stairs[0].from;
 const next=structuredClone(b);next.walls[0].thickness=.6;
 assert.doesNotThrow(()=>structurePatch(b,next));
});
await test('auto_railing_wall_patch_keeps_upper_ceiling_cold_parity',async()=>{
 const p=stairFixture('flat'),b=p.buildings[0];b.roof.sections=[];
 b.stairs[0].railing={look:'wood_spindles',left:'auto',right:'none'};
 // Upper room covers the entire stairwell ceiling: no duplicate flat finish.
 b.rooms.find(r=>r.id==='upper').polygon=square(0,0);
 b.walls.push({id:'rail-side',level:'L1',from:[2,5],to:[8,5],height:20,thickness:.5,state:'settled'});
 for(const move of ['away','near']){
  const before=structuredClone(p),after=structuredClone(p);
  (move==='away'?after:before).buildings[0].walls.find(w=>w.id==='rail-side').from[1]=20;
  (move==='away'?after:before).buildings[0].walls.find(w=>w.id==='rail-side').to[1]=20;
  const scope=structurePatch(before.buildings[0],after.buildings[0]);
  assert.equal(scope.fallback,null);assert.ok(scope.owners.has('stairs'),'old or new wall position pulls stair');
  assert.ok(scope.rooms.has('upper'),'stair owner brings upper room ceiling coverage');
  const v=await mount(before);
  try{
   assert.equal((await v.settle(after)).path,'patch');await idle(v);
   const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
   await check(v,new Set([...scope.owners].map(id=>'a:'+id)));
  }finally{v.dispose();}
 }
});
await test('auto_railing_scope_excludes_unread_walls_and_inactive_stairs',async()=>{
 for(const variant of ['far','skew','separator','ghost-wall','proposal-wall','ghost','proposal','manual','roof-only','rotated-near','rotated-far']){
  const b=stairFixture('flat').buildings[0];b.roof.sections=[];
  b.stairs[0].railing={left:'auto',right:'none'};
  const wall={id:'rail-side',level:'L1',from:[2,5],to:[8,5],height:20,thickness:.5,state:'settled'};
  if(variant==='far')wall.from[1]=wall.to[1]=30;
  if(variant==='skew')wall.to=[2,10];
  if(variant==='separator')wall.kind='separator';
  if(variant.endsWith('-wall'))wall.state=variant.split('-')[0];
  if(['ghost','proposal'].includes(variant))b.stairs[0].state=variant;
  if(variant==='manual')b.stairs[0].railing.left='open';
  if(variant.startsWith('rotated')){
   const turn=p=>[p[0]*Math.cos(Math.PI/6)-p[1]*.5,p[0]*.5+p[1]*Math.cos(Math.PI/6)];
   if(variant==='rotated-far')wall.from[1]=wall.to[1]=30;
   for(const item of [wall,b.stairs[0]]){item.from=turn(item.from);item.to=turn(item.to);}
  }
  b.walls.push(wall);const next=structuredClone(b);
  if(variant==='roof-only'){
   b.roof.sections=[{id:'remote-roof',kind:'gable',rect:[50,50,60,60],plate:8,pitch:4,ridge:'x'}];
   next.roof=structuredClone(b.roof);next.roof.sections[0].pitch=5;
  }else next.walls.find(w=>w.id==='rail-side').thickness=.6;
  const scope=structurePatch(b,next);assert.equal(scope.fallback,variant==='ghost-wall'?'ghost geometry':null,variant);
  assert.equal(scope.owners.has('stairs'),variant==='rotated-near',variant+' precise dependency');
  const generated=buildStructurePatch({...corpusFixture(),buildings:[next]},next,scope,kit,'low');
  await generated.ready;
  assert.equal(generated.structureOwners.has('stairs'),variant==='rotated-near',variant+' generator preserves scope');
 }
});
for(const level of ['L1','L2'])await test('stairwell_closes_room_backed_porch_'+level,async()=>{
 const p=stairFixture('sloped'),b=p.buildings[0],po=b.porches[0];
 po.level=level;po.polygon=square(24,-8,6);po.floor=level==='L1'?1:10;
 po.columns=[{id:'post:porch:0',at:[24,-8],size:.5}];po.screened=true;
 po.stairs=[{id:'pstair:porch:0',at:[27,-8],width_ft:3,riser_in:7,tread_in:11,treads:true}];
 b.rooms.push({id:'porch',kind:'porch',level,polygon:structuredClone(po.polygon),state:'settled'});
 const next=structuredClone(p);
 if(level==='L1')next.buildings[0].roof.sections[0].plate++;
 else next.buildings[0].walls.find(w=>w.id==='upper-w1').thickness=.75;
 const v=await mount(p),other=v.groups.levels['b:L1'];
 try{
  assert.equal((await v.settle(next)).path,'patch');await idle(v);
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
  const scope=structurePatch(b,next.buildings[0]);
  for(const id of ['porch','post:porch:0','pstair:porch:0','stairs'])assert.ok(scope.owners.has(id),id);
  assert.ok(scope.porches.has('porch'));assert.equal(v.groups.levels['b:L1'],other);
 }finally{v.dispose();}
});
for(const edit of ['follow','cape'])await test('stairwell_roof_geometry_'+edit,async()=>{
 const p=stairFixture('sloped'),b=p.buildings[0];b.roof.sections[0].plate=edit==='cape'?0:10;
 if(edit==='cape')b.roof.sections[0].pitch=24;
 const next=structuredClone(p),after=next.buildings[0];
 if(edit==='cape')after.roof.sections[0].pitch+=12;
 else{
  // The lower wall carries a roof envelope without changing its form fields.
  after.walls.find(w=>w.id==='w1').from[0]++;after.walls.find(w=>w.id==='w1').to[0]++;
  after.roof.sections[0].rect[2]++;
  after.roofs[0].area[1][0]++;after.roofs[0].area[2][0]++;
 }
 const v=await mount(p);
 try{
  assert.equal((await v.settle(next)).path,'patch');await idle(v);
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
  assert.ok(structurePatch(b,after).owners.has('stairs'),'changed roof scopes the stair soffit');
 }finally{v.dispose();}
});
await test('flat_stairwell_reads_higher_slab',async()=>{
 const p=stairFixture('flat'),b=p.buildings[0];
 b.levels.push({id:'L3',elevation:18,ceiling:8,outline:square(0,0)});
 b.rooms.push({id:'third',level:'L3',polygon:square(0,0),state:'settled'});
 b.roof.sections[0].plate=26;
 const next=structuredClone(p);next.buildings[0].rooms.find(r=>r.id==='third').polygon=square(6,0);
 const v=await mount(p);
 try{
  assert.equal((await v.settle(next)).path,'patch');await idle(v);
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
  assert.ok(structurePatch(b,next.buildings[0]).owners.has('stairs'));
 }finally{v.dispose();}
});
await test('drainage_checks_receive_only_their_building_slice',async()=>{
 const p=corpusFixture();for(const b of p.buildings){b.roof.sections[0].gutters={y0:true,y1:true};for(const e of b.roofs||[])for(const edge of e.edges||[])if(edge.setting==='sloped')edge.gutter=true;}
 const next=structuredClone(p);for(const b of next.buildings)b.walls[0].thickness=.75;
 const v=await mount(p);
 try{
  globalThis.gutterCoverageInputs=[];
  assert.equal((await v.settle(next)).path,'patch');await idle(v);
  assert.ok(gutterCoverageInputs.length>=2);
  for(const {previous,next,id} of gutterCoverageInputs)for(const placement of [previous,next]){
   assert.ok(placement.runs.every(r=>r.building===id),'coverage must not scan neighbour runs');
   assert.ok(placement.spouts.every(s=>placement.runs.some(r=>r.id===s.run)),'spout stays with its run');
  }
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
 }finally{delete globalThis.gutterCoverageInputs;v.dispose();}
});
await test('site_only_patch_marks_correction_safety_net',async()=>{
 const p=corpusFixture(),next=structuredClone(p);next.site.furniture[0].at[0]++;
 const v=await mount(p);
 try{
  const result=await v.settle(next);await idle(v);
  assert.equal(result.path,'patch');assert.equal(result.siteOnly,true);
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
 }finally{v.dispose();}
});
await test('rebase_updates_frozen_domain_matrices_and_sheet_height',async()=>{
 const p=corpusFixture();p.site.terraces.push({id:'under-a',polygon:square(-6,-6,24),height:0,blend:0});
 const v=await mount(p),entry=parityBuilt.buildings.get('a');
 const groups=new Set([...Object.values(entry.domains).flat(),...Object.values(entry.model.groups.levels).flatMap(g=>g.children)]);
 for(const g of groups){g.updateMatrix();g.matrixAutoUpdate=false;}
 v.setSheet({buildingId:'a',levelId:'L1',url:'test-sheet',masterSize:[12,12],reg:{scale:1,origin_px:[0,0],offset:[0,0]}});
 const elevation=v.sheetInfo().elevationFt;
 const next=structuredClone(p);next.site.terraces.find(t=>t.id==='under-a').height=1;
 try{
  assert.equal((await v.settle(next)).path,'patch');await idle(v);
  assert.equal(v.sheetInfo().elevationFt,elevation+1,'sheet metadata follows base delta');
  for(const g of groups)assert.equal(g.matrix.elements[13],g.position.y,'frozen local matrix follows base delta');
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
 }finally{v.dispose();}
});
await test('settle_paints_selection_from_adopted_plan_and_fresh_bounds',async()=>{
 const p=corpusFixture(),v=await mount(p),next=structuredClone(p);
 next.buildings[0].rooms[0].floor_offset_ft=.5;
 try{
  globalThis.selectionPaints=[];
  assert.equal((await v.settle(next)).path,'patch');
  // Check immediately, before a deferred yard repaint can mask stale data.
  assert.ok(selectionPaints.length);assert.equal(selectionPaints.at(-1).plan,next);
  assert.equal(selectionPaints.at(-1).boundsCache,null);
  await idle(v);const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
 }finally{delete globalThis.selectionPaints;v.dispose();}
});
for(const field of ['hardscape','beds','pool'])await test('site_drainage_'+field,async()=>{
 const {gutterPlacement}=await import(file('static/twin/gutters.js'));
 const p=corpusFixture(),b=p.buildings[0];b.porches=[];b.roof.sections[0].gutters={y0:true,y1:true};for(const edge of b.roofs[0].edges)if(edge.setting==='sloped')edge.gutter=true;
 const old=gutterPlacement(p);assert.ok(old.spouts.length,'fixture has drainage');
 const next=structuredClone(p),spout=old.spouts.find(s=>old.runs.find(r=>r.id===s.run)?.building==='a');
 const x=spout.outlet.at[0]/.3048,y=-spout.outlet.at[2]/.3048,polygon=square(x-2,y-2,4);
 if(field==='pool')next.site.pool={polygon:square(x-6,y-6,12),depth:5};
 else next.site[field]=[{id:'landing',kind:'patio',polygon,elevation:2}];
 assert.notDeepEqual(gutterPlacement(next).spouts,old.spouts,'site edit moves a downspout');
 const v=await mount(p),other=v.groups.levels['b:L1'];
 try{
  const result=await v.settle(next);await idle(v);
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
  assert.ok(result.path==='patch'||result.fallbacks?.a==='unscoped gutter dependencies');
  assert.equal(v.groups.levels['b:L1'],other);
 }finally{v.dispose();}
});
await test('tall_roof_porch_post_spout_falls_back_with_cold_parity',async()=>{
 const {gutterPlacement}=await import(file('static/twin/gutters.js'));
 const p=corpusFixture(),b=p.buildings[0],po=b.porches[0];
 po.gutter=true;po.columns.forEach((c,i)=>c.at=[i?12:0,-5]);
 b.walls=[];b.openings=[];b.items=[];b.anchors=[];b.rooms=[];b.levels=b.levels.slice(0,1);
 b.roofs=[];b.roof.sections=[{id:'tall',kind:'gable',rect:[0,-5,12,0],plate:16,pitch:4,ridge:'y',overhang:1}];
 const next=structuredClone(p);next.buildings[0].porches[0].columns[0].at[0]=4;
 const previous=gutterPlacement(p),fresh=gutterPlacement(next),scope=structurePatch(b,next.buildings[0]);
 assert.ok(previous.spouts.some(s=>s.edge.porch==='porch'&&s.mount==='post'),'real porch post carries a downspout');
 assert.notDeepEqual(previous.spouts,fresh.spouts,'moving its post changes the spout');
 assert.equal(structureGuttersCovered(previous,fresh,b,next.buildings[0],scope),false,'unscoped gutter dependencies');
 const v=await mount(p);
 try{assert.equal((await v.settle(next)).path,'rebuild');await idle(v);
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
 }finally{v.dispose();}
});
await test('direct_porch_polygon_edit_rebuilds_with_cold_parity',async()=>{
 const p=corpusFixture(),next=structuredClone(p);next.buildings[0].porches[0].polygon[0][0]-=2;
 assert.equal(structurePatch(p.buildings[0],next.buildings[0]).fallback,'porch configuration changes');
 const v=await mount(p);
 try{assert.equal((await v.settle(next)).path,'rebuild');await idle(v);assert.equal((await v.verifyParity()).ok,true);}
 finally{v.dispose();}
});
for(const ceiling of ['flat','sloped'])for(const edit of ['floor_offset','cover_opening'])
await test(`stairwell_dependency_${ceiling}_${edit}`,async()=>{
 const p=stairFixture(ceiling),v=await mount(p);
 try{
  assert.equal((await v.verifyParity()).ok,true,'fixture cold parity');
  const next=structuredClone(p),upper=next.buildings[0].rooms.find(r=>r.id==='upper');
  if(edit==='floor_offset')upper.floor_offset_ft=.5;else upper.polygon=square(0,0);
  const scope=structurePatch(p.buildings[0],next.buildings[0]);
  const result=await v.settle(next);await idle(v);
  const parity=await v.verifyParity();
  console.log(JSON.stringify({ceiling,edit,fallback:scope.fallback,path:result.path,parity:parity.ok}));
  assert.equal(scope.fallback,null);assert.equal(result.path,'patch');
  for(const id of ['stairs','floor:L1','floor:L2','room','upper'])assert.ok(scope.owners.has(id),id);
  assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
 }finally{v.dispose();}
});
await test('room_below_stairwell_dependencies_still_patches',async()=>{
 const p=stairFixture('sloped'),v=await mount(p);
 try{
  const next=structuredClone(p);next.buildings[0].rooms.find(r=>r.id==='room').floor_offset_ft=.5;
  assert.equal(structurePatch(p.buildings[0],next.buildings[0]).fallback,null);
  assert.ok(!structurePatch(p.buildings[0],next.buildings[0]).owners.has('stairs'),'lower-only edit leaves stair owner retained');
  assert.equal((await v.settle(next)).path,'patch');await idle(v);
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
 }finally{v.dispose();}
});
await test('stairwell_dependency_scope_includes_cut_head_and_before_after_rooms',()=>{
 for(const variant of ['intermediate','explicit_head','inferred_head','no_upper','removed_room','room_leaves_level','room_enters_level','floor_only']){
  const b=stairFixture('sloped').buildings[0];b.roof.sections=[];
  let room='upper';
  if(variant==='intermediate'){
   b.levels.push({id:'L3',elevation:18,ceiling:8});b.stairs[0].to_level='L3';b.stairs[0].rise_to=18;
  }
  if(variant==='explicit_head')b.stairs[0].rise_to=8;
  if(variant==='inferred_head')delete b.stairs[0].to_level;
  if(variant==='no_upper'){delete b.stairs[0].to_level;b.stairs[0].rise_to=7;room='room';}
  const next=structuredClone(b),changed=next.rooms.find(r=>r.id===room);
  if(variant==='removed_room')next.rooms=next.rooms.filter(r=>r.id!==room);
  else if(variant==='room_leaves_level')changed.level='L1';
  else if(variant==='room_enters_level')next.rooms.find(r=>r.id==='room').level='L2';
  else if(variant==='floor_only'){
   // No room references this wall: the dependency must come from floors.
   next.walls.push({id:'remote',level:'L2',from:[24,0],to:[24,12],height:8,thickness:.5,exterior:true,state:'settled'});
  }else changed.floor_offset_ft=.5;
  const scope=structurePatch(b,next);
  assert.equal(scope.fallback,null,variant);assert.ok(scope.owners.has('stairs'));
  assert.ok(scope.owners.has('floor:L1'));if(variant!=='no_upper')assert.ok(scope.owners.has('floor:L2'));
 }
 for(const state of ['ghost','proposal']){
  const b=stairFixture('sloped').buildings[0];b.stairs[0].state=state;
  const next=structuredClone(b);next.rooms.find(r=>r.id==='upper').floor_offset_ft=.5;
  assert.equal(structurePatch(b,next).fallback,null,state+' stair does not own stairwell geometry');
 }
});
await test('room_scope_covers_old_and_new_polygon_bounds',()=>{
 const b=corpusFixture().buildings[0],room=b.rooms.find(r=>r.id==='upper');
 // Isolate the room's wall-face lookup from the new roof read closure.
 b.roof.sections=[];
 room.joints=['upper-j0','upper-j1','upper-j2','upper-j3'];
 const island=(id,x,extra={})=>({id,level:'L2',from:[x,6],to:[x+4,6],height:8,thickness:.5,exterior:false,...extra});
 b.walls.push(island('old-island',4),island('new-island',24),island('outside',44),
  island('exterior',4,{exterior:true}),island('other-level',4,{level:'L1'}));
 const next=structuredClone(b);next.rooms.find(r=>r.id==='upper').polygon=square(20,0);
 const scope=structurePatch(b,next);
 for(const id of ['old-island','new-island'])assert.ok(scope.walls.has(id),'room scopes '+id);
 for(const id of ['outside','exterior','other-level'])assert.ok(!scope.walls.has(id),'room excludes '+id);
});
await test('room_ceiling_change_recuts_unlinked_interior_wall',async()=>{
 const p=corpusFixture(),b=p.buildings[0];
 b.rooms.find(r=>r.id==='upper').joints=['upper-j0','upper-j1','upper-j2','upper-j3'];
 b.joints.push({id:'ij0',level:'L2',at:[4,6]},{id:'ij1',level:'L2',at:[8,6]});
 b.walls.push({id:'island',level:'L2',from:[4,6],to:[8,6],joints:['ij0','ij1'],exterior:false,height:8,thickness:.5,state:'settled'});
 const v=await mount(p),other=v.groups.levels['b:L1'];
 try{
  assert.equal((await v.verifyParity()).ok,true,'fixture cold parity');
  const next=structuredClone(p);next.buildings[0].rooms.find(r=>r.id==='upper').flat_ceiling=false;
  const result=await v.settle(next);await idle(v);assert.equal(result.path,'patch');
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
  assert.ok(v.groups.levels['b:L1']===other,'room patch retains the other building');
  const scope=structurePatch(b,next.buildings[0]);assert.ok(scope.walls.has('island'));
  await check(v,new Set([...scope.owners].map(id=>'a:'+id)));
 }finally{v.dispose();}
});
for(const ending of ['escape','back_to_start','refused'])await test('drag_restores_and_pays_debt_'+ending,async()=>{
 const p=corpusFixture(),v=await mount(p);
 try{
  const drag=createDrag({view:v,model:()=>p,onCommit:()=>{throw Object.assign(Error('refused'),{refused:true});}});
  assert.equal(drag.begin({kind:'wall',id:'w1',building:'a',level:'L1'},[12,6]),true);
  drag.update([13,6],{free:true});assert.equal(v.hasPendingPreview(),true);
  if(ending==='back_to_start')drag.update([12,6],{free:true});
  if(ending==='refused')await assert.rejects(drag.finish(),e=>e.refused);
  else await drag.finish(ending==='escape');
  await idle(v);assert.equal(v.hasPendingPreview(),false);
  const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result.diffs));
 }finally{v.dispose();}
});
for(const ending of ['escape','back_to_start','failed','refused'])await test('drag_restores_newer_model_'+ending,async()=>{
 const p=corpusFixture(),v=await mount(p);let shown=p,settleCalls=0;
 try{
  const useLane=['failed','refused'].includes(ending);
  const drag=createDrag({view:v,model:()=>shown,
   onSettle:useLane?()=>{settleCalls++;return v.settle(shown);}:undefined,
   onCommit:()=>{throw Object.assign(Error('save failed'),{refused:ending==='refused'});}});
  assert.equal(drag.begin({kind:'wall',id:'w1',building:'a',level:'L1'},[12,6]),true);
  drag.update([13,6],{free:true});
  shown=applyLocal(p,{op:'move_wall',building:'a',wall:'upper-w1',by:-1}).plan;
  await v.settle(shown);
  if(ending==='back_to_start')drag.update([12,6],{free:true});
  if(['failed','refused'].includes(ending))await assert.rejects(drag.finish(),/save failed/);
  else await drag.finish(ending==='escape');
  await idle(v);assert.equal(v.plan,shown,'restore follows the model at finish, not begin');
  assert.equal(settleCalls,useLane?1:0,'drag delegates to the supplied settle lane');
  assert.equal(v.hasPendingPreview(),false);
  const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result.diffs));
 }finally{v.dispose();}
});
await test('roof_wall_escape_counts_generation_and_checks_restored_bytes',async()=>{
 const p=corpusFixture();p.buildings[0].roof.sections[0].plate=8;
 const v=await mount(p),neighbours=new Set(['b:w0','b:room']);
 try{
  const before=raw(v.scene,neighbours),owners=new Set(['a:w0','a:w1','a:w2','a:w3','a:room','a:foundation','a:window','a:door']);
  const baseline=raw(v.scene,owners),rebuildLevel=v.rebuildLevel.bind(v);let restoredExact=null;
  v.rebuildLevel=(bid,lid,next,...args)=>{rebuildLevel(bid,lid,next,...args);if(next===p)restoredExact=JSON.stringify(raw(v.scene,owners))===JSON.stringify(baseline);};
  const drag=createDrag({view:v,model:()=>p,onCommit:()=>assert.fail('Escape cannot save')});
  drag.begin({kind:'wall',id:'w1',building:'a',level:'L1'},[12,6]);
  globalThis.parityPlans=[];drag.update([13,6],{free:true});await drag.finish(true);await idle(v);
  console.log('  Escape restored byte-exact='+restoredExact+' generations='+parityPlans.length);
  assert.equal(restoredExact,false,'stretch restore still needs a cold patch');
  assert.equal(parityPlans.length,0,'Escape restores by patch, without buildTwin');assert.equal(v.hasPendingPreview(),false);
  assert.deepEqual(raw(v.scene,neighbours),before,'Escape retains neighbouring building bytes');
  await check(v,owners);
 }finally{v.dispose();delete globalThis.parityPlans;}
});
await test('lower_porch_room_ceiling_scope_does_not_force_fallback',async()=>{
 const p=corpusFixture(),b=p.buildings[0];b.rooms[0].kind='porch';b.roof.sections=[];
 const local=applyLocal(p,{op:'move_wall',building:'a',wall:'upper-w1',by:-1});
 const scope=structurePatch(b,local.plan.buildings[0]);assert.ok(scope.rooms.has('room'));assert.equal(scope.fallback,null);
 const v=await mount(p);
 try{
  globalThis.parityPlans=[];v.rebuildLevel('a','L2',local.plan,local.touched);
  assert.equal((await v.settle(local.plan)).path,'patch');await idle(v);
  assert.equal(parityPlans.length,0);await check(v,new Set([...scope.owners].map(id=>'a:'+id)));
 }finally{v.dispose();delete globalThis.parityPlans;}
});
await test('authorship_outside_pending_scope_does_not_regenerate',async()=>{
 const p=corpusFixture();p.buildings[0].roof.sections=[];
 const v=await mount(p);
 try{
  const local=applyLocal(p,{op:'move_wall',building:'a',wall:'upper-w1',by:-1});
  const scope=structurePatch(p.buildings[0],local.plan.buildings[0]);
  assert.equal(scope.fallback,null);assert.equal(scope.owners.has('door'),false);
  v.rebuildLevel('a','L2',local.plan,local.touched);
  const answer=structuredClone(local.plan);answer.buildings[0].openings.find(o=>o.id==='door').src={step:'answer'};
  globalThis.parityPlans=[];assert.equal((await v.settle(answer)).path,'patch');await idle(v);
  assert.equal(parityPlans.length,0);assert.equal((await v.verifyParity()).ok,true);
 }finally{v.dispose();delete globalThis.parityPlans;}
});
await test('newer_preview_supersedes_a_failed_patch_rebuild_fallback',async()=>{
 const p=stairFixture('sloped'),b=p.buildings[0];b.roof.sections[0].plate=8;
 b.joints.push({id:'remote-j0',level:'L1',at:[24,0]},{id:'remote-j1',level:'L1',at:[24,12]});
 b.walls.push({id:'remote-wall',level:'L1',joints:['remote-j0','remote-j1'],from:[24,0],to:[24,12],height:8,thickness:.5,exterior:true,state:'settled'});
 const v=await mount(p),other=v.groups.levels['b:L1'];
 try{
  const first=applyLocal(p,{op:'move_wall',building:'a',wall:'w1',by:-1});
  const latest=applyLocal(first.plan,{op:'move_wall',building:'a',wall:'remote-wall',by:-2});
   const scope=structurePatch(b,first.plan.buildings[0]);
   assert.equal(scope.fallback,null);assert.ok(scope.rooms.has('upper'),'cold release includes unchanged roof readers on the stair head floor');
  v.rebuildLevel('a','L1',first.plan,first.touched);
  const rebuild=v.rebuild.bind(v);let fallbackStarted=false;
  v.rebuild=(...args)=>{
   fallbackStarted=true;const work=rebuild(...args);
   v.rebuildLevel('a','L1',latest.plan,latest.touched);
   return work;
  };
  globalThis.rejectStructurePatch=true;
  assert.equal((await v.settle(first.plan)).path,'superseded');
  assert.equal(fallbackStarted,true,'failure reached the rebuild fallback');
  assert.equal(v.plan,latest.plan);assert.equal(v.hasPendingPreview(),true);
  globalThis.rejectStructurePatch=false;v.rebuild=rebuild;
  assert.equal((await v.settle(latest.plan)).path,'patch');await idle(v);
  assert.equal(v.hasPendingPreview(),false);assert.equal(v.groups.levels['b:L1'],other);
  const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result.diffs));
 }finally{v.dispose();delete globalThis.rejectStructurePatch;delete globalThis.failedStructurePatch;}
});
await test('newer_preview_supersedes_an_awaiting_rebuild_fallback',async()=>{
 const p=corpusFixture();p.buildings[0].roof.sections[0].plate=8;
 const v=await mount(p),other=v.groups.levels['b:L1'];
 try{
  const first=applyLocal(p,{op:'move_wall',building:'a',wall:'w1',by:-1});
  v.rebuildLevel('a','L1',first.plan,first.touched);
  const pending=v.settle(first.plan);
  const latest=applyLocal(p,{op:'move_wall',building:'a',wall:'w1',by:-2});
  v.rebuildLevel('a','L1',latest.plan,latest.touched);
  assert.equal((await pending).path,'superseded');assert.equal(v.plan,latest.plan);assert.equal(v.hasPendingPreview(),true);
  await v.settle(latest.plan);await idle(v);assert.equal(v.hasPendingPreview(),false);
  assert.equal(v.groups.levels['b:L1'],other);assert.equal((await v.verifyParity()).ok,true);
 }finally{v.dispose();}
});
for(const cancelFirst of [false,true])for(const upper of [false,true])await test((upper?'upper_window':'post')+(cancelFirst?'_after_cancelled_wall_drag':'_control'),async()=>{
 const p=corpusFixture();
 if(upper)p.buildings[0].openings.push({id:'upper-window',wall:'upper-w1',level:'L2',kind:'window',at:6,width:3,sill:3,head:6,state:'settled'});
 const v=await mount(p);
 try{
  if(cancelFirst){
   const drag=applyLocal(p,{op:'move_wall',building:'a',wall:'w1',by:-1});
   v.rebuildLevel('a','L1',drag.plan,drag.touched);
   v.rebuildLevel('a','L1',p,drag.touched);
  }
  const op=upper?{op:'move_hosted',building:'a',id:'upper-window',at:4}:
   {op:'update_porch_post',building:'a',porch:'porch',post:'post:porch:0',at:[2,-4],size:.75};
  const local=applyLocal(p,op);
  await v.settle(local.plan,{op:op.op,buildingId:'a',levelId:local.level,touched:local.touched});await idle(v);
  const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result.diffs));
  assert.equal(v.hasPendingPreview(),false);
 }finally{v.dispose();}
});
for(const auto of [false,true])await test('joint_move_onto_terrace_'+(auto?'auto':'fixed'),async()=>{
 const p=corpusFixture(),b=p.buildings[0];b.foundation={mode:auto?'auto':'fixed',offset_ft:.5,thickness_ft:1};
 p.site.terraces.push({id:'raised',polygon:square(12.5,0,14),height:2,blend:0});
 const v=await mount(p),other=v.groups.levels['b:L1'];
 try{
  const local=applyLocal(p,{op:'move_joint',building:'a',joint:'j2',to:[13,13]});
  assert.equal(buildingBase(local.plan,local.plan.buildings[0])-buildingBase(p,b),auto?2:0);
  const result=await v.settle(local.plan);await idle(v);
  assert.equal(result.path,'patch');assert.ok(v.groups.levels['b:L1']===other);
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
 }finally{v.dispose();}
});
await test('cancelled_scope_cannot_swallow_an_owned_openings_new_wall',async()=>{
 const p=corpusFixture(),v=await mount(p);
 try{
  const drag=applyLocal(p,{op:'move_wall',building:'a',wall:'w1',by:-1});
  v.rebuildLevel('a','L1',drag.plan,drag.touched);v.rebuildLevel('a','L1',p,drag.touched);
  const next=structuredClone(p),opening=next.buildings[0].openings.find(o=>o.id==='window');
  opening.wall='upper-w1';opening.level='L2';opening.at=4;
  await v.settle(next);await idle(v);
  const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result.diffs));
 }finally{v.dispose();}
});
await test('upper_wall_without_outline_updates_foundation',async()=>{
 const p=corpusFixture();delete p.buildings[0].levels[0].outline;
 const next=structuredClone(p),w=next.buildings[0].walls.find(w=>w.id==='upper-w1');w.from[0]+=2;w.to[0]+=2;
 assert.ok(structurePatch(p.buildings[0],next.buildings[0]).owners.has('foundation'));
 const v=await mount(p);
 try{await v.settle(next);await idle(v);const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result.diffs));}
 finally{v.dispose();}
});
await test('pending_scope_unions_earlier_preview_owners',async()=>{
 const p=corpusFixture(),v=await mount(p);
 try{
  const earlier=applyLocal(p,{op:'move_wall',building:'a',wall:'upper-w1',by:-1});
  v.rebuildLevel('a','L2',earlier.plan,earlier.touched,{keep:true});
  const answer=applyLocal(p,{op:'move_wall',building:'a',wall:'w1',by:-1});
  await v.settle(answer.plan);await idle(v);
  const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result.diffs));
 }finally{v.dispose();}
});
await test('released_fallback_debt_does_not_hold_yard_or_parity_readiness',async()=>{
 const p=stairFixture('sloped'),v=await mount(p);
 try{
  const next=structuredClone(p);next.site.fence=[{polyline:[[0,0],[10,0]],height:4}];
  await v.rebuild(next,{yardLater:true});
  const local=applyLocal(next,{op:'move_wall',building:'a',wall:'upper-w1',by:-1});
  local.plan.buildings[0].stairs[0].width+=.5; // Stair edits remain a named fallback.
  assert.equal(structurePatch(next.buildings[0],local.plan.buildings[0]).fallback,'level or stair changes');
  v.rebuildLevel('a','L2',local.plan,local.touched);
  assert.equal(v.hasPendingPreview(),true);assert.equal(v.hasPendingPreview({release:true}),false);
  v.isGestureActive=()=>false;
  for(let i=0;i<100&&v.yardSettling;i++)await new Promise(r=>setTimeout(r,5));
  assert.equal(v.yardSettling,false,'released fallback may wait forever for an answer without holding the yard');
  assert.equal(v.hasPendingPreview(),true,'no answer paid the fallback debt');
  assert.notEqual((await v.verifyParity()).ok,null,'parity is ready even while fallback debt awaits its answer');
 }finally{v.dispose();}
});
await test('release_eligibility_handles_a_building_removed_during_preview',async()=>{
 const p=corpusFixture(),v=await mount(p);
 try{
  const local=applyLocal(p,{op:'move_wall',building:'a',wall:'w1',by:-1});
  v.rebuildLevel('a','L1',local.plan,local.touched);
  v.plan.buildings=v.plan.buildings.filter(b=>b.id!=='a');
  assert.equal(v.hasPendingPreview({release:true}),false,'a vanished building has no payable release');
 }finally{v.dispose();}
});
await test('roof_bearing_release_patches_once_and_equal_answer_reuses_it',async()=>{
 const p=corpusFixture();p.buildings[0].roof.sections[0].plate=8;
 const v=await mount(p);
 try{
  const local=applyLocal(p,{op:'move_wall',building:'a',wall:'w1',by:-1});
  v.rebuildLevel('a','L1',local.plan,local.touched);
  globalThis.parityPlans=[];globalThis.structuralPatchCalls=[];
  assert.equal(v.hasPendingPreview(),true,'release owes cold roof geometry');
  assert.equal(v.hasPendingPreview({release:true}),true,'roof patch can settle at release');
  assert.equal((await v.settle(local.plan)).path,'patch');
  const release=parityPlans.length;
  assert.equal(release,0,'release never regenerates the building');
  assert.equal(structuralPatchCalls.length,1,'one scoped cold patch on release');
  const answer=structuredClone(local.plan);
  answer.buildings[0].walls.find(w=>w.id==='w1').src={step:'answer'};
  await v.settle(answer);await idle(v);
  console.log('  roof generations release='+release+' answer='+(parityPlans.length-release));
  assert.equal(parityPlans.length,0,'release plus equal rendered answer never calls buildTwin');
  assert.equal(structuralPatchCalls.length,1,'provenance-only answer reuses the settled patch');
  assert.equal((await v.verifyParity()).ok,true);
 }finally{v.dispose();delete globalThis.parityPlans;delete globalThis.structuralPatchCalls;}
});
await test('legacy_polygon_matched_porch_room_has_scoped_cold_owners',()=>{
 const b=corpusFixture().buildings[0];b.rooms[0].kind='porch';
 const next=structuredClone(b);next.rooms[0].polygon[1][0]++;
 const scope=structurePatch(b,next);
 assert.equal(scope.fallback,null);assert.ok(scope.porches.has('porch'));
 for(const id of ['porch','post:porch:0','post:porch:1'])assert.ok(scope.owners.has(id));
});
await test('double_failure_clears_post_preview_cover_debt',async()=>{
 const p=corpusFixture(),v=await mount(p),log=console.error;console.error=()=>{};
 try{
  const local=applyLocal(p,{op:'update_porch_post',building:'a',porch:'porch',post:'post:porch:0',at:[2,-4]});
  v.rebuildLevel('a','L1',local.plan,{columns:['post:porch:0']},{postPreview:true});
  assert.equal(v.hasPendingPreview(),true);
  globalThis.rejectStructurePatch=true;v.rebuild=async()=>{throw Error('fallback failed');};
  await assert.rejects(v.settle(local.plan),/fallback failed/);
  assert.equal(v.hasPendingPreview(),false,'failed fallback clears every preview debt owner');
 }finally{console.error=log;v.dispose();delete globalThis.rejectStructurePatch;}
});
await test('failed_patch_disposes_roots_and_pays_debt_once',async()=>{
 const p=corpusFixture(),v=await mount(p),other=v.groups.levels['b:L1'];
 const log=console.error,errors=[];console.error=(...args)=>errors.push(args);
 try{
  const local=applyLocal(p,{op:'move_wall',building:'a',wall:'w1',by:-1});
  v.rebuildLevel('a','L1',local.plan,local.touched,{keep:true});
  globalThis.rejectStructurePatch=true;globalThis.parityPlans=[];
  assert.equal((await v.settle(local.plan)).path,'rebuild');await idle(v);
  assert.equal(failedStructurePatch.root.userData.disposed,true);
  assert.equal(v.hasPendingPreview(),false);assert.equal(errors.length,1);
  assert.equal(parityPlans.length,1);assert.ok(v.groups.levels['b:L1']===other);
  await v.settle(structuredClone(local.plan));await idle(v);
  assert.equal(parityPlans.length,1,'equal later release cannot retry a rejected patch');
  assert.equal((await v.verifyParity()).ok,true);
 }finally{console.error=log;v.dispose();delete globalThis.rejectStructurePatch;delete globalThis.failedStructurePatch;delete globalThis.parityPlans;}
});
await test('ghost_cover_contributions_equal_cold_arrays',async()=>{
 const p=corpusFixture();p.buildings[0].roof.sections=[{id:'ghost-cover',kind:'flat',level:'L1',rect:[16,-5,24,0],plate:8,overhang:0,state:'ghost',support:{kind:'post'}}];
 const cold=buildTwin(p,kit,'low');await cold.ready;
 try{
  assert.ok(cold.roofSurfaces.get('a').coverParts.get('a:ghostRoofCover')?.roof.length,'fixture exercises the ghost seed');
  for(const surface of cold.roofSurfaces.values()){
   assert.equal([...surface.coverParts.values()].reduce((n,p)=>n+p.roof.length,0),surface.coverPositions.length);
   assert.equal([...surface.coverParts.values()].reduce((n,p)=>n+p.slab.length,0),surface.slabPositions.length);
  }
 }finally{disposeObject(cold.root);}
});
await test('hosted_roof_move_retains_unchanged_cold_slab_cover',async()=>{
 const p=corpusFixture(),v=await mount(p),surface=parityBuilt.roofSurfaces.get('a');
 const slabs=[...surface.slabPositions];
 try{
  const local=applyLocal(p,{op:'move_hosted',building:'a',id:'roof-item',host:{roof:'roof',edge:0,at:7,z:1}});
  await v.settle(local.plan);await idle(v);
  assert.deepEqual(surface.slabPositions,slabs,'hosted-only changes never resample clipped/rounded slab meshes');
  assert.equal((await v.verifyParity()).ok,true);
 }finally{v.dispose();delete globalThis.parityBuilt;}
});
await test('structural_release_retains_neighbour_bytes_and_matches_cold_uvs',async()=>{
 const p=corpusFixture(),b=p.buildings[0];
 b.rooms.push({id:'distant',level:'L1',polygon:square(28,28,4),state:'settled'});
 const v=await mount(p);await v.setEditableLevel(null);
 try{
  const other=v.groups.levels['b:L1'],level=v.groups.levels['a:L1'];
  const neighbours=new Set(['a:distant','a:upper-w0','a:upper-w1','b:w0','b:room']);
  const before=raw(v.scene,neighbours);assert.ok(before.length);
  globalThis.parityPlans=[];
  let next=v.plan;
  for(const by of [-.5,-1]){
   const local=applyLocal(p,{op:'move_wall',building:'a',wall:'w1',by});
   next=local.plan;v.rebuildLevel('a','L1',next,local.touched,{keep:true});
   assert.equal(v.hasPendingPreview(),true);assert.equal(parityPlans.length,0,'drag never generates a building');
  }
  const scope=structurePatch(p.buildings[0],next.buildings[0]);
  assert.equal(scope.fallback,null);
  const patch=buildStructurePatch(next,next.buildings[0],scope,kit,'low');await patch.ready;
  for(const key of patch.pieces.keys())assert.ok(scope.owners.has(key.slice(2)),'generator emits only named owners: '+key);
  assert.equal(patch.groups.roof.children[0].children.some(o=>o.userData.kind==='roof'),false,'patch emits no roof');
  disposeObject(patch.root,{keepMaterials:new Set(lastMaterials(v))});
  const result=await v.settle(next);await idle(v);
  assert.equal(result.path,'patch');assert.equal(parityPlans.length,0,'release never calls buildTwin');
  assert.equal(v.hasPendingPreview(),false);
  assert.ok(v.groups.levels['a:L1']===level);assert.ok(v.groups.levels['b:L1']===other);
  assert.deepEqual(raw(v.scene,neighbours),before,'neighbour ranges remain byte identical');
  await check(v,new Set([...scope.owners].map(id=>'a:'+id)));
  // Undo must not reuse a model which was patched under an old generation key.
  await v.rebuild(p);await idle(v);assert.equal((await v.verifyParity()).ok,true);
 }finally{v.dispose();delete globalThis.parityPlans;}
});
await test('kept_cancellation_regenerates_from_authored_baseline',async()=>{
 const p=corpusFixture(),v=await mount(p);
 try{
  const next=applyLocal(p,{op:'move_room',building:'a',room:'room',by:[1,0]});
  v.rebuildLevel('a','L1',next.plan,next.touched,{keep:true});
  v.rebuildLevel('a','L1',p,next.touched,{keep:true});
  assert.equal(v.hasPendingPreview(),true,'cancellation still owes exact geometry after stretching');
  const result=await v.settle(p);await idle(v);assert.equal(result.path,'patch');
  assert.equal(v.hasPendingPreview(),false);await check(v,new Set(['a:room','a:w0','a:w1','a:w2','a:w3','a:foundation']));
 }finally{v.dispose();}
});
await test('roof_dependent_move_patches_only_edited_building',async()=>{
 const p=corpusFixture(),b=p.buildings[0];b.roof.sections[0].plate=8;
 const v=await mount(p),other=v.groups.levels['b:L1'];
 try{
  const local=applyLocal(p,{op:'move_wall',building:'a',wall:'w1',by:-1});
  assert.equal(structurePatch(b,local.plan.buildings[0]).fallback,null);
  v.rebuildLevel('a','L1',local.plan,local.touched,{keep:true});
  globalThis.parityPlans=[];
  assert.equal((await v.settle(local.plan)).path,'patch');await idle(v);
  assert.equal(parityPlans.length,0);assert.ok(v.groups.levels['b:L1']===other);
  assert.equal(v.hasPendingPreview(),false);assert.equal((await v.verifyParity()).ok,true);
 }finally{v.dispose();delete globalThis.parityPlans;}
});
await test('roof_over_stair_scopes_stair_and_full_slabs',()=>{
 const b=stairFixture('sloped').buildings[0],next=structuredClone(b);next.roof.sections[0].plate++;
 const scope=structurePatch(b,next);assert.equal(scope.fallback,null);
 for(const id of ['stairs','floor:L1','floor:L2','room','upper','roof'])assert.ok(scope.owners.has(id),id);
});
await test('stair_and_level_changes_refuse_structural_patch',()=>{
 const b=corpusFixture().buildings[0],next=structuredClone(b);next.rooms[0].polygon[1][0]++;
 next.stairs.push({id:'s',level:'L1',from:[2,2],to:[2,8]});
 assert.equal(structurePatch(b,next).fallback,'level or stair changes');
 next.stairs=[];next.levels[0].elevation++;
 assert.equal(structurePatch(b,next).fallback,'level or stair changes');
});
await test('removed_wall_and_new_topology_patch_owners_equal_cold',async()=>{
 const p=corpusFixture(),v=await mount(p);
 try{
  const next=structuredClone(p),b=next.buildings[0];
  b.walls=b.walls.filter(w=>w.id!=='w1');b.openings=b.openings.filter(o=>o.wall!=='w1');
  assert.equal((await v.settle(next)).path,'patch');await idle(v);
  assert.equal(v.worldBox('w1','a'),null);
  const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result.diffs));
 }finally{v.dispose();}
});
await test('vaulted_ceiling_and_stair_without_head_storey_patch',async()=>{
 input.case='move_room_vaulted';const p=corpusFixture();delete input.case;
 p.buildings[0].stairs=[{id:'stairs',level:'L1',from:[4,4],to:[8,4],width:2,rise_to:18,risers:12}];
 const v=await mount(p);
 try{
  const local=applyLocal(p,{op:'move_room',building:'a',room:'room',by:[1,0]});
  assert.equal(structurePatch(p.buildings[0],local.plan.buildings[0]).fallback,null);
  assert.equal((await v.settle(local.plan)).path,'patch');await idle(v);
  await check(v,new Set(['a:room','a:foundation','a:stairs']));
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
 }finally{v.dispose();}
});
await test('newer_preview_supersedes_an_awaiting_patch',async()=>{
 const p=corpusFixture(),v=await mount(p);
 try{
  const first=applyLocal(p,{op:'move_wall',building:'a',wall:'w1',by:-1});
  const pending=v.settle(first.plan);
  const latest=applyLocal(p,{op:'move_wall',building:'a',wall:'w1',by:-2});
  v.rebuildLevel('a','L1',latest.plan,latest.touched,{keep:true});
  assert.equal((await pending).path,'superseded');assert.equal(v.plan,latest.plan);
  assert.equal((await v.settle(latest.plan)).path,'patch');await idle(v);
  const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result.diffs));
 }finally{v.dispose();}
});
await test('post_cover_remains_cold_exact_after_a_wall_patch',async()=>{
 const p=corpusFixture(),v=await mount(p);
 try{
  const wall=applyLocal(p,{op:'move_wall',building:'a',wall:'w1',by:-1});
  await v.settle(wall.plan);await idle(v);
  const post=applyLocal(v.plan,{op:'update_porch_post',building:'a',porch:'porch',post:'post:porch:0',at:[2,-4],size:.75});
  v.rebuildLevel('a','L1',post.plan,{columns:['post:porch:0']},{postPreview:true});
  await v.settle(post.plan);await idle(v);
  const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result.diffs));
 }finally{v.dispose();}
});
await test('viewer_wall_domains_patch_with_cold_parity',async()=>{
 const p=corpusFixture(),v=await mountTwin(new Element(),{plan:p,kit,tier:'low',bake:false});
 try{
  const local=applyLocal(p,{op:'move_joint',building:'a',joint:'j2',to:[13,13]});
  assert.equal((await v.settle(local.plan)).path,'patch');await idle(v);
  const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result.diffs));
  const picks=[];v.scene.traverse(o=>{if(o.layers.isEnabled(31)&&o.userData.kind==='foundation')picks.push(o);});
  assert.equal(picks.length,0,'foundation ownership adds no pick surface');
 }finally{v.dispose();}
});
await test('wet_structural_preview_retains_rain_context_until_release',async()=>{
 const p=corpusFixture(),originalNow=Date.now;let stamp=originalNow(),v;
 Date.now=()=>stamp;
 try{
  v=await mount(p);const drag=createDrag({view:v,model:()=>p,onCommit:(_operation,{local})=>v.settle(local)});
  v.setWeatherPreview('pouring');stamp+=90000;v.render();
  assert.ok(v.weather.wetness>.5 && v.weather.rate>0,'exercise wet runoff '+JSON.stringify({wetness:v.weather.wetness,rate:v.weather.rate,preview:v.weather.preview}));
  const reads={eaves:0,precipitation:0,seasonTouches:0};
  for(const name of Object.keys(reads)){
   const setPlan=v[name].setPlan.bind(v[name]);
   v[name].setPlan=(...args)=>{reads[name]++;return setPlan(...args);};
  }
  drag.begin({kind:'wall',id:'w1',building:'a',level:'L1'},[12,6]);
  for(const x of [13,14,13]){drag.update([x,6],{free:true});v.render();}
  assert.deepEqual(reads,{eaves:0,precipitation:0,seasonTouches:0},'no cold weather context or idle bake reset during pointer frames');
  await drag.finish();await idle(v);v.render();
  assert.ok(Object.values(reads).every(n=>n>0),'release rebuilds weather from the accepted cold surfaces '+JSON.stringify(reads));
 }finally{v?.dispose();Date.now=originalNow;}
});
await test('pointer_frames_defer_full_scope_even_on_return_to_start',async()=>{
 const p=corpusFixture(),v=await mount(p);
 const drag=createDrag({view:v,model:()=>p,onCommit:()=>{}});
 try{
  drag.begin({kind:'wall',id:'w1',building:'a',level:'L1'},[12,6]);
  globalThis.rejectFullPreviewScope=true;
  for(const x of [13,14,12])drag.update([x,6],{free:true});
  assert.equal(v.hasPendingPreview(),true);
  delete globalThis.rejectFullPreviewScope;
  await drag.finish(true);await idle(v);
  assert.equal(v.hasPendingPreview(),false);
  assert.equal((await v.verifyParity()).ok,true);
 }finally{delete globalThis.rejectFullPreviewScope;v.dispose();}
});
await test('deferred_yard_waits_through_a_later_structural_gesture',async()=>{
 const p=corpusFixture(),v=await mount(p);
 try{
  const next=applyLocal(p,{op:'move_wall',building:'a',wall:'w1',by:1}).plan;
  await v.settle(next);
  globalThis.watchedYardBuilds=[];
  const drag=createDrag({view:v,model:()=>next,onCommit:()=>{}});
  v.isGestureActive=()=>drag.active();
  drag.begin({kind:'wall',id:'w1',building:'a',level:'L1'},[13,6]);
  drag.update([14,6],{free:true});
  await new Promise(r=>setTimeout(r,100));
  assert.equal(watchedYardBuilds.length,0,'the prior answer cannot start heavy yard work during a later drag');
  assert.equal(v.yardSettling,true,'deferred debt remains visible to completion checks');
  await drag.finish(true);await idle(v);
  assert.ok(watchedYardBuilds.length>0,'release pays the current yard debt');
  assert.equal((await v.verifyParity()).ok,true);
 }finally{delete globalThis.watchedYardBuilds;v.dispose();}
});
await test('wraparound_field_answers_scope_both_legs_and_their_cold_readers',async()=>{
 const {gutterPlacement}=await import(file('static/twin/gutters.js'));
 for(const field of ['pitch','overhang']){
  input.case='set_porch_wrap';const p=corpusFixture(),b=p.buildings[0];delete input.case;
  const next=structuredClone(p),after=next.buildings[0],saved=input.serverWrap.answers[field];
  after.roof.sections=after.roof.sections.filter(s=>s.roof_group!=='porch').concat(structuredClone(saved.sections));
  after.roofs=after.roofs.filter(r=>r.roof_group!=='porch').concat(structuredClone(saved.records));
  const scope=structurePatch(b,after);assert.ok(scope);assert.equal(scope.fallback,null,field);
  assert.equal(scope.allowFollow,false,'field edit does not authorize footprint changes');
  for(const id of ['wrap-front','wrap-side','roof'])assert.ok(scope.roofs.has(id),field+' reads roof '+id);
  for(const id of ['porch','post:porch:0','post:porch:1','w0','w1','room','upper'])
   assert.ok(scope.owners.has(id),field+' replaces ceiling/support/join reader '+id);
  assert.equal(structureGuttersCovered(gutterPlacement(p),gutterPlacement(next),b,after,scope),true,'all changed drainage is owned');
  const partial={...scope,roofs:new Set(['wrap-front'])};
  assert.equal(structureRoofsCovered(b,after,partial),field==='pitch','overhang answer also changes the sibling record');
  for(const mutate of [s=>s.rect[0]-=1,s=>s.plate+=1,s=>s.roof_group='other',s=>s.kind='gable']){
   const unsupported=structuredClone(after);mutate(unsupported.roof.sections.find(s=>s.id==='wrap-front'));
   assert.equal(structureRoofsCovered(b,unsupported,scope),false,'unproven group changes still rebuild');
  }
 }
});
await test('wraparound_zero_overhang_transitions_patch_and_keep_record_edge_checks',()=>{
 input.case='set_porch_wrap';const p=corpusFixture(),nonzero=p.buildings[0];delete input.case;
 const zero=structuredClone(nonzero),saved=input.serverWrap.answers.overhang_zero;
 zero.roof.sections=zero.roof.sections.filter(s=>s.roof_group!=='porch').concat(structuredClone(saved.sections));
 zero.roofs=zero.roofs.filter(r=>r.roof_group!=='porch').concat(structuredClone(saved.records));
 assert.ok(nonzero.roof.sections.filter(s=>s.roof_group==='porch').every(s=>s.edges),'nonzero has flattened edge overrides');
 assert.ok(zero.roof.sections.filter(s=>s.roof_group==='porch').every(s=>!s.edges),'zero omits flattened edges');
 for(const [before,after] of [[nonzero,zero],[zero,nonzero]]){
  const scope=structurePatch(before,after);assert.ok(scope,'both zero transitions patch');assert.equal(scope.fallback,null);
  assert.ok(['wrap-front','wrap-side'].every(id=>scope.roofs.has(id)),'both legs are replaced');
  assert.equal(structureRoofsCovered(before,after,scope),true);
  for(const [key,value] of [['setting','sloped'],['wall','another-wall'],['wall_offset',1],['gutter',true],['downspouts',[.5]],['gutter_ack',true]]){
   const unsupported=structuredClone(after);unsupported.roofs.find(r=>r.id==='wrap-front').edges[1][key]=value;
   assert.equal(structureRoofsCovered(before,unsupported,scope),false,'record '+key+' still requires a rebuild');
  }
  const unsupported=structuredClone(after),section=unsupported.roof.sections.find(s=>s.id==='wrap-front');
  section.edges=section.edges||Array.from({length:4},()=>({setting:'gable'}));section.edges[0].wall_along_offset=1;
  assert.equal(structureRoofsCovered(before,unsupported,scope),false,'non-default flat edge metadata still requires a rebuild');
 }
});

await test('grade_patch_rebuilds_flush_chase_and_matches_cold',async()=>{
 const p=corpusFixture(),b=p.buildings[0];b.foundation.mode='fixed';
 b.fireplaces=[{id:'fire:0',host:{wall:'w2',side:'left'},at:6,placement:'flush',state:'settled'},
  {id:'fire:1',host:{wall:'w2',side:'left'},at:6,placement:'flush',state:'ghost'}];
 p.site.terraces.push({id:'under-chase',polygon:square(-6,-6,24),height:0,blend:0});
 const next=structuredClone(p);next.site.terraces.at(-1).height=-2;
 const scope=groundStructureScope(b,next.buildings[0]);assert.ok(scope.owners.has('fire:0'));assert.ok(!scope.owners.has('fire:1'));
 const v=await mount(p);try{
  const chase=()=>raw(v.scene,new Set(['a:fire:0']));const before=chase();assert.ok(before.length);
  assert.equal((await v.settle(next)).path,'patch');await idle(v);assert.notDeepEqual(chase(),before,'grade changes actual chase geometry');
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
 }finally{v.dispose();}
});
for(const mode of ['auto','fixed'])await test('site_grade_rebases_only_its_ground_readers_'+mode,async()=>{
 const p=corpusFixture(),b=p.buildings[0];b.foundation.mode=mode;
 b.porches[0].floor=2;
 b.porches[0].stairs=[{id:'pstair:porch:0',at:[3,-5],width_ft:3,riser_in:7,tread_in:11,treads:true,rail:{sides:'both'}}];
 b.anchors.push({id:'parking',kind:'parking',host:{ground:true,at:[4,4]},width:8,length:16});
 p.site.terraces.push({id:'under-a',polygon:square(-6,-6,24),height:0,blend:0});
 const v=await mount(p),a=v.groups.levels['a:L1'],other=v.groups.levels['b:L1'];
 try{
  let current=p;
  for(const height of [1,2,0]){
   const next=structuredClone(current);next.site.terraces.find(p=>p.id==='under-a').height=height;
   const result=await v.settle(next);await idle(v);assert.equal(result.path,'patch');
   assert.ok(v.groups.levels['a:L1']===a,'grade retains edited level');assert.ok(v.groups.levels['b:L1']===other);
   const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
   current=next;
  }
 }finally{v.dispose();}
});
await test('simultaneous_wall_and_neighbour_grade_patch_retains_both',async()=>{
 const p=corpusFixture();p.buildings[1].roof.sections[0].gutters={y0:true,y1:true};
 const v=await mount(p),a=v.groups.levels['a:L1'],b=v.groups.levels['b:L1'];
 try{
  const local=applyLocal(p,{op:'move_wall',building:'a',wall:'w1',by:-1});
  local.plan.site.terraces.push({id:'under-b',polygon:square(39,-1,14),height:2,blend:0});
  assert.equal((await v.settle(local.plan)).path,'patch');await idle(v);
  assert.ok(v.groups.levels['a:L1']===a);assert.ok(v.groups.levels['b:L1']===b);
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
 }finally{v.dispose();}
});
await test('gutter_coverage_ignores_changes_owned_by_another_building',()=>{
 const b=corpusFixture().buildings[0],next=structuredClone(b);next.walls[0].thickness=.75;
 const scope=structurePatch(b,next);
 const placement=x=>({runs:[{id:'b-run',building:'b',segments:[{roof:'roof'}],length:x}],spouts:[]});
 assert.equal(structureGuttersCovered(placement(1),placement(2),b,next,scope),false,'global coverage still refuses an unscoped neighbour');
 assert.equal(structureGuttersCovered(placement(1),placement(2),b,next,scope,{buildingOnly:true}),true,'settle checks each building separately');
});

await test('site_grade_under_supported_roof_outside_house_patches_its_supports',async()=>{
 input.case='move_wall_roof_awning';const p=corpusFixture();delete input.case;
 const b=p.buildings[0],support=b.roofs.find(r=>r.id==='awning').support;
 support.at={'0':[18,3],'1':[18,9]};b.roof.sections.find(s=>s.id==='awning').support=structuredClone(support);
 p.site.terraces.push({id:'under-post',polygon:square(17,2,3),height:0,blend:0});
 const v=await mount(p),a=v.groups.levels['a:L1'],other=v.groups.levels['b:L1'];
 try{
  const next=structuredClone(p);next.site.terraces.find(p=>p.id==='under-post').height=1;
  assert.equal(buildingBase(p,b),buildingBase(next,next.buildings[0]),'building base unchanged');
  const result=await v.settle(next);await idle(v);assert.equal(result.path,'patch');
  assert.ok(v.groups.levels['a:L1']===a);assert.ok(v.groups.levels['b:L1']===other);
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity.diffs));
 }finally{v.dispose();}
});
await test('viewing_rebase_moves_mobile_cleaner_domain',async()=>{
 const p=corpusFixture();p.site.terraces.push({id:'under-mobile',polygon:square(-6,-6,24),height:0,blend:0});
 p.buildings[0].items.push({id:'mobile',object_kind:'robot_vacuum',asset:'builtin-robot-vacuum',host:{floor:p.buildings[0].rooms[0].id,u:.5,v:.5},state:'settled'});
 const v=await mountTwin(new Element(),{plan:p,kit,tier:'low',bake:false});
 try{
  const domain=parityBuilt.buildings.get('a').domains.cleaners[0];assert.ok(domain.children.length);
  const before=domain.position.y;domain.updateMatrix();domain.matrixAutoUpdate=false;
  const next=structuredClone(p);next.site.terraces.find(t=>t.id==='under-mobile').height=1;
  assert.equal((await v.settle(next)).path,'patch');await idle(v);
  assert.equal(domain.position.y,before+1);assert.equal(domain.matrix.elements[13],before+1);
  assert.ok(domain.parent);assert.ok(domain.children.length);
 }finally{v.dispose();}
});
finish();
"""

if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix(), 'serverWrap': SERVER_WRAP}, timeout=600)
    print(out)
    sys.exit(code)
