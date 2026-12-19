"""Cold/live scene parity, exercised through the real generator and mounted view."""
from pathlib import Path
import sys
from twin_editor_dom import run_node
from test_twin_building_reuse_js import DRIVER as BUILDING_DRIVER

ROOT = Path(__file__).resolve().parents[1]
PREFIX = BUILDING_DRIVER.split('await test(', 1)[0].replace('return next(spec, ctx);', """
  if (spec === './twin_generator.js') return {url:data(`
    export * from '${file('static/twin/twin_generator.js')}';
    import {buildTwin as build} from '${file('static/twin/twin_generator.js')}';
    export function buildTwin(...args) {
      const twin=build(...args);
      if(globalThis.parityReadyGate) twin.ready=Promise.all([twin.ready,globalThis.parityReadyGate]);
      globalThis.parityPlans?.push(args[0]);
      return twin;
    }`),shortCircuit:true};
  return next(spec, ctx);""")
DRIVER = PREFIX + r"""
const {fingerprintScene:fp,diffFingerprints:diff,PARITY_PROVEN,planContentKey,planRenderKey}=await import(file('static/twin/scene_parity.js'));
const geometry=()=>new T.BufferGeometry().setAttribute('position',new T.Float32BufferAttribute([0,0,0,1,0,0,0,1,0],3));
const mesh=(id='wall')=>{const m=new T.Mesh(geometry(),new T.MeshStandardMaterial({name:'wall',color:0xabcdef}));Object.assign(m.userData,{buildingId:'a',pieceId:id});return m;};
await test('render_key_ignores_provenance_but_retains_geometry',()=>{
 const before={buildings:[{id:'a',openings:[{id:'window',at:4,width:3,src:{step:'draft'}}]}]};
 const answer={buildings:[{openings:[{src:{person:true},width:3,at:4,id:'window'}],id:'a'}]};
 assert.notEqual(planContentKey(before),planContentKey(answer));
 assert.equal(planRenderKey(before),planRenderKey(answer));
 for(const field of ['at','width','wall','model','materials','future_shape']){
  const corrected=structuredClone(answer);corrected.buildings[0].openings[0][field]='changed';
  assert.notEqual(planRenderKey(answer),planRenderKey(corrected),field+' must still invalidate');
 }
});
await test('batch_order_and_indexing',()=>{
 const a=mesh(),b=mesh();b.geometry.setIndex([0,1,2]);b.position.x=2;
 const root=new T.Group().add(a,b),other=new T.Group().add(b.clone(),a.clone());
 assert.deepEqual(fp(root),fp(other));assert.equal([...fp(root).values()][0].count,2);// The edit corpus asserts exact membership across all operation variants.
 assert.ok(PARITY_PROVEN instanceof Set);
 const batch=reverse=>{
  const g=new T.BufferGeometry(),positions=[],ranges=[];
  for(const id of reverse?['right','left']:['left','right']){
   const start=positions.length/3,x=id==='right'?3:0;positions.push(x,0,0,x+1,0,0,x,1,0);
   ranges.push({start,count:3,buildingId:'a',pieceId:id});
  }
  g.setAttribute('position',new T.Float32BufferAttribute(positions,3));g.userData.snapRanges=ranges;
  return new T.Mesh(g,a.material);
 };
 assert.deepEqual(fp(batch(false)),fp(batch(true)));
});
await test('moved_vertex_hidden_and_material',()=>{
 const a=mesh(),before=fp(a);a.geometry.attributes.position.setX(0,.1);
 assert.deepEqual(diff(before,fp(a)).map(({owner,kind})=>({owner,kind})),[{owner:'a:wall',kind:'changed'}]);
 a.visible=false;assert.deepEqual(diff(before,fp(a)).map(({owner,kind})=>({owner,kind})),[{owner:'a:wall',kind:'missing'}]);
 a.visible=true;a.material.color.set(0xff0000);
 // A material is part of the bucket identity: replacing it removes and adds a bucket.
 assert.deepEqual(diff(before,fp(a)).map(d=>d.kind).sort(),['extra','missing']);
});
await test('unnamed_materials_fall_back_to_type',()=>{
 const a=mesh(),b=mesh();
 a.material=new T.MeshStandardMaterial({color:0xabcdef});
 b.material=new T.MeshBasicMaterial({color:0xabcdef});
 a.material.userData.materialKey='';b.material.userData.materialKey='';
 assert.notDeepEqual(fp(a),fp(b));
 assert.deepEqual(diff(fp(a),fp(b)).map(d=>d.kind).sort(),['extra','missing']);
});
await test('pick_selection_and_hidden_ancestors',()=>{
 const root=new T.Group(),pick=mesh();pick.layers.set(31);root.add(pick);
 const line=new T.LineSegments(geometry(),new T.LineBasicMaterial());line.userData.selectionKey='wall';root.add(line);
 const hidden=new T.Group();hidden.visible=false;hidden.add(mesh());root.add(hidden);
 assert.equal(fp(root).size,0);assert.equal(fp([mesh()],{skip:()=>true}).size,0);
});
await test('groups_ranges_instances_lines_points_and_world_normals',()=>{
 const g=geometry();g.setAttribute('normal',new T.Float32BufferAttribute([0,0,1,0,0,1,0,0,1],3));
 g.setAttribute('weatherOpen',new T.Float32BufferAttribute([.2,.2,.2],1));
 g.setIndex([0,1,2]);g.addGroup(0,3,1);
 const materials=[new T.MeshStandardMaterial({name:'unused'}),new T.MeshStandardMaterial({name:'used'})];
 const inst=new T.InstancedMesh(g,materials,3);inst.count=2;
 inst.userData.snapRanges=[{start:0,count:3,buildingId:'a',pieceId:'instance'}];
 inst.setMatrixAt(0,new T.Matrix4());inst.setMatrixAt(1,new T.Matrix4().makeTranslation(2,0,0));
 const single=new T.Group();for(let x of [0,2]){const m=new T.Mesh(g,materials);m.position.x=x;Object.assign(m.userData,{buildingId:'a',pieceId:'instance'});single.add(m);}
 assert.deepEqual(fp(inst),fp(single));
 const lines=new T.LineSegments(new T.BufferGeometry().setFromPoints([new T.Vector3(),new T.Vector3(1,0,0)]),materials[1]);
 assert.equal([...fp(lines).values()][0].count,1);
 const points=new T.Points(g,materials[1]);assert.equal([...fp(points).values()][0].count,3);
 const before=fp(inst);g.attributes.weatherOpen.setX(0,.8);assert.equal(diff(before,fp(inst))[0].kind,'changed');
});
async function mount(p=fixture()){location.search='?test=1';const shell=new Element();shell.className='editor-shell';const host=new Element();shell.append(host);return mountTwin(host,{plan:p,kit,tier:'low',bake:false});}
await test('porch_sides_screened_railing_skip_and_open_match_cold_builds',async()=>{
 const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
 const p=fixture(),b=p.buildings[0];
 b.porches=[{id:'porch',level:'L1',polygon:[[0,-6],[12,-6],[12,0],[0,0]],floor:0,
  columns:[{at:[0,-6],size:.5},{at:[12,-6],size:.5}],screened:true}];
 b.roof.sections.push({id:'porch-roof',kind:'shed',rect:[0,-6,12,0],plate:8,pitch:2,low_side:'y0',overhang:.5});
 const v=await mount(p);
 try {
  for(const fields of [{type:'railing'},{type:'screened',lower:'knee_wall'},{type:'railing'},
   {type:'screened'},{type:'railing',lower:'cable'},{skip:[[6,-6],[6.5,-6]]},{type:'open',lower:'pickets',skip:[]}]) {
   const operation={op:'update_porch_sides',building:'a',porch:'porch',...fields};
   const local=applyLocal(v.plan,operation);assert.ok(local);
   const neighbor=v.groups.levels['b:L1'],level=v.groups.levels['a:L1'];
   const settled=await v.settle(local.plan);assert.equal(settled.path,'patch');
   assert.equal(v.groups.levels['b:L1'],neighbor);assert.equal(v.groups.levels['a:L1'],level);
   while(v.yardSettling || v.houseSettling)await new Promise(r=>setTimeout(r,5));
   const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result));
  }
 } finally {v.dispose();}
});
await test('porch_door_add_update_delete_match_cold_builds',async()=>{
 const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
 const p=fixture(),b=p.buildings[0];
 b.porches=[{id:'porch',level:'L1',polygon:[[0,-6],[12,-6],[12,0],[0,0]],floor:0,
  columns:[{at:[0,-6],size:.5},{at:[12,-6],size:.5}],sides:{type:'screened'}}];
 b.roof.sections.push({id:'porch-roof',kind:'shed',rect:[0,-6,12,0],plate:8,pitch:2,low_side:'y0',overhang:.5});
 const v=await mount(p);
 try {
  for(const operation of [
   {op:'add_porch_door',at:[6,-6]},
   {op:'update_porch_door',door:'pdoor:porch:0',width_ft:5},
   {op:'update_porch_door',door:'pdoor:porch:0',hinge:'right'},
   {op:'update_porch_door',door:'pdoor:porch:0',model:null},
   {op:'delete_porch_door',door:'pdoor:porch:0'}]) {
   if(operation.model===null){const withModel=structuredClone(v.plan);withModel.buildings[0].porches[0].doors[0].model='retired-demo-door';await v.rebuild(withModel);}
   Object.assign(operation,{building:'a',porch:'porch'});
   const local=applyLocal(v.plan,operation);assert.ok(local);
   const level=v.groups.levels['a:L1'],neighbor=v.groups.levels['b:L1'];
   const result=await v.settle(local.plan);assert.equal(result.path,'patch',JSON.stringify(operation));
   assert.equal(v.groups.levels['a:L1'],level);assert.equal(v.groups.levels['b:L1'],neighbor);
   while(v.yardSettling || v.houseSettling)await new Promise(r=>setTimeout(r,5));
   const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity));
  }
 }finally{v.dispose();}
});
await test('freestanding_tub_add_and_rotation_match_cold_builds',async()=>{
 const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));const v=await mount(fixture());
 try{for(const operation of [{op:'add_run',building:'a',kind:'bath_floor',room:'room',at:[6,6]}, {op:'update_run',building:'a',run:'run:0',rotation:37}, {op:'update_run',building:'a',run:'run:0',elements:[{type:'freestanding_tub',filler:'back'}]}]){
  const local=applyLocal(v.plan,operation);assert.ok(local);await v.settle(local.plan);
  while(v.yardSettling||v.houseSettling)await new Promise(r=>setTimeout(r,5));
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity));
 }}finally{v.dispose();}
});
await test('bath_preset_and_element_update_match_cold_builds',async()=>{
 const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
 const v=await mount(fixture());
 try {for(const operation of [
  {op:'add_run',building:'a',wall:'w0',side:'left',at:8,kind:'bath',preset:'vanity_tower'},
  {op:'update_run',building:'a',run:'run:0',elements:[{type:'vessel_vanity',variant:'floating',upper:{type:'medicine',mount:'surface'}}]},
  {op:'update_run',building:'a',run:'run:0',elements:[{type:'tub',shower:'glass'}]},
  {op:'update_run',building:'a',run:'run:0',elements:[{type:'shower',variant:'walk_in',glass_side:'right'}]},
  {op:'update_run',building:'a',run:'run:0',elements:[{type:'shower',variant:'walk_in',glass_side:'right',front:'door',tile_top:'glass',frame:'framed'}],materials:{pan:{color:'#334455'},frame:{color:'#112233'}}},
  ...['none','semi','framed'].flatMap(frame=>['bullnose','metal','none'].map(trim=>({op:'update_run',building:'a',run:'run:0',elements:[{type:'shower',variant:'walk_in',front:'door',frame,trim,tile_top:'glass'}]}))),
  {op:'update_run',building:'a',run:'run:0',elements:[{type:'toilet',variant:'wall_hung'}]}]){
  const local=applyLocal(v.plan,operation);assert.ok(local,JSON.stringify(operation));await v.settle(local.plan);
  while(v.yardSettling||v.houseSettling)await new Promise(r=>setTimeout(r,5));
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity));
 }}finally{v.dispose();}
});
await test('built_in_add_update_fill_and_delete_match_cold_builds',async()=>{
 const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
 const p=fixture(),b=p.buildings[0];
 b.fireplaces=[{id:'fire:0',host:{wall:'w0',side:'left'},at:6,width_ft:3}];
 const v=await mount(p);
 try {
  for(const operation of [
   {op:'add_run',building:'a',wall:'w0',side:'left',kind:'built_in',preset:'fireplace_alcoves'},
   {op:'update_fireplace',building:'a',fireplace:'fire:0',at:7},
   {op:'add_run',building:'a',wall:'w1',side:'left',kind:'built_in',preset:'mudroom_bench'},
   {op:'update_run',building:'a',run:'run:2',top:{height_in:96},style:{crown:true,face_frame:false}},
   {op:'delete_run',building:'a',run:'run:1'}]) {
   const local=applyLocal(v.plan,operation);assert.ok(local,JSON.stringify(operation));
   await v.settle(local.plan);
   while(v.yardSettling || v.houseSettling)await new Promise(r=>setTimeout(r,5));
   const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity));
  }
 } finally {v.dispose();}
});
await test('porch_fireplace_add_update_delete_match_cold_builds',async()=>{
 const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
 const p=fixture(),b=p.buildings[0];
 b.porches=[{id:'porch',level:'L1',polygon:[[0,-6],[12,-6],[12,0],[0,0]],floor:0,
  columns:[{at:[0,-6],size:.5},{at:[12,-6],size:.5}],sides:{type:'screened'}}];
 b.roof.sections.push({id:'porch-roof',kind:'shed',rect:[0,-6,12,0],plate:8,pitch:2,low_side:'y0',overhang:.5});
 const v=await mount(p);
 try {
  for(const operation of [
   {op:'add_porch_fireplace',at:[6,-6]},
   {op:'update_porch_fireplace',fireplace:'pfire:porch:0',width_ft:8},
   {op:'update_porch_fireplace',fireplace:'pfire:porch:0',placement:'bump_out'},
   {op:'update_porch_fireplace',fireplace:'pfire:porch:0',fire:{on:true}},
   {op:'update_porch_fireplace',fireplace:'pfire:porch:0',model:null},
   {op:'delete_porch_fireplace',fireplace:'pfire:porch:0'}]) {
   if(operation.model===null){const withModel=structuredClone(v.plan);withModel.buildings[0].porches[0].fireplaces[0].model='retired-demo-door';await v.rebuild(withModel);}
   Object.assign(operation,{building:'a',porch:'porch'});
   const local=applyLocal(v.plan,operation);assert.ok(local);
   const level=v.groups.levels['a:L1'],neighbor=v.groups.levels['b:L1'];
   const result=await v.settle(local.plan);assert.equal(result.path,'patch',JSON.stringify(operation));
   assert.equal(v.groups.levels['a:L1'],level);assert.equal(v.groups.levels['b:L1'],neighbor);
   while(v.yardSettling || v.houseSettling)await new Promise(r=>setTimeout(r,5));
   const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity));
  }
 }finally{v.dispose();}
});
for(const scenario of ['resize','off-beam move']) await test('fireplace_ends_post_'+scenario,async()=>{
 const p=fixture(),b=p.buildings[0];b.walls=[];b.rooms=[];b.openings=[];
 const post={id:'post:porch:0',at:scenario==='resize'?[-.15,-5.5]:[6,-4],size:.5};
 b.porches=[{id:'porch',level:'L1',polygon:[[0,-8],[16,-8],[16,0],[0,0]],floor:0,
  columns:[post],fireplaces:[{id:'fp',at:scenario==='resize'?[3.12,-8]:[8,-8],mantel:{},hearth:{}}]}];
 b.roof.sections=[{id:'roof',roof:'roof',kind:'gable',rect:[0,-8,16,0],plate:8,pitch:4,ridge:'y',overhang:.5}];
 const generated=buildTwin(p,kit,'low',{editableLevel:'a:L1'});await generated.ready;
 const nextPorch=structuredClone(b.porches[0]);
 if(scenario==='resize')nextPorch.columns[0].size=.8;else nextPorch.columns[0].at=[6,-5.5];
 const posts=generated.buildings.get('a').model.postGeometry,model=posts.get('porch');
 const oldRows=posts.screenRows(b.porches),newRows=posts.screenRows([nextPorch]);
 assert.deepEqual(oldRows.get(b.porches[0]),newRows.get(nextPorch),'beam rows unchanged');
 assert.notEqual(model.screenKey(b.porches[0],oldRows),model.screenKey(nextPorch,newRows),
  'resolved fireplace ends invalidate the column-only fast path');
 disposeObject(generated.root);
 const v=await mount(p);
 try {
  assert.equal((await v.verifyParity()).ok,true,'initial cold scene matches');
  const next=structuredClone(v.plan),column=next.buildings[0].porches[0].columns[0];
  if(scenario==='resize')column.size=.8;else column.at=[6,-5.5];
  // Use the editor's real post preview and release, preserving the post id.
  v.rebuildLevel('a','L1',next,{columns:[post.id]},{postPreview:true});
  await v.settle(next);
  while(v.yardSettling || v.houseSettling)await new Promise(r=>setTimeout(r,5));
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity));
 } finally {v.dispose();}
});
await test('fresh_rebuild_and_settle_observation',async()=>{
 const v=await mount();try{
  assert.deepEqual(await v.verifyParity().then(r=>({ok:r.ok,diffs:r.diffs})),{ok:true,diffs:[]});
  const p=structuredClone(v.plan);p.buildings[0].walls[1].from[0]++;p.buildings[0].walls[1].to[0]++;p.buildings[0].openings[0].at++;
  await v.rebuild(p);const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result.diffs));console.log('FIXTURE_PARITY_MS '+result.ms);
  const next=structuredClone(v.plan);next.buildings[0].openings[0].at++;
  await v.settle(next);while(v.yardSettling)await new Promise(r=>setTimeout(r,5));
  console.log('DOOR_SETTLE_PARITY '+JSON.stringify(await v.verifyParity()));
 }finally{v.dispose();}
});
await test('presentation_and_resources_survive_and_calls_serialize',async()=>{
 const v=await mount();try{
  v.showLevels(['a:L1'],{faint:['b:L1']});
  v.setSelection({selected:{pieceId:'door',buildingId:'a',kind:'opening'}});await v.selectionReady;
  v.setUnlit(true);v.setHiddenPieces(['w0'],[]);
  const snapshot=()=>{const rows=[];v.scene.traverse(o=>{if(o.geometry)rows.push([o,o.material,o.visible,JSON.stringify(o.geometry.groups)]);});return rows;};
  const before=snapshot(),materials=new Set(before.flatMap(r=>[].concat(r[1]||[]))),geometries=new Set(before.map(r=>r[0].geometry));let disposed=0;
  for(const resource of [...materials,...geometries])resource.addEventListener('dispose',()=>disposed++);
  const first=v.verifyParity(),second=v.verifyParity();assert.notEqual(first,second);
  const [a,b]=await Promise.all([first,second]);assert.equal(a.ok,true,JSON.stringify(a));assert.equal(b.ok,true,JSON.stringify(b));assert.deepEqual(a.diffs,b.diffs);assert.deepEqual(snapshot(),before);assert.equal(disposed,0);
  const work=v.rebuild(structuredClone(v.plan));assert.equal((await v.verifyParity()).ok,null);await work;
 }finally{v.dispose();}
 assert.equal((await v.verifyParity()).ok,null);
});
await test('kept_drag_invalidates_pending_check_and_next_caller_checks_current_plan',async()=>{
 const v=await mount();let release;
 try{
  globalThis.parityPlans=[];
  globalThis.parityReadyGate=new Promise(resolve=>release=resolve);
  const first=v.verifyParity();assert.equal(parityPlans.length,1);
  const next=structuredClone(v.plan);next.buildings[0].openings[0].at++;
  const before=v.worldBox('door','a');
  v.rebuildLevel('a','L1',next,{openings:['door']},{keep:true});
  assert.equal(v.plan,next);assert.notDeepEqual(v.worldBox('door','a'),before);
  const second=v.verifyParity();assert.notEqual(first,second);
  assert.equal(parityPlans.length,1,'second caller waits before building');
  delete globalThis.parityReadyGate;release();
  assert.deepEqual(await first,{ok:null,reason:'The scene changed during the check.'});
  const result=await second;assert.notEqual(result.ok,null);
  assert.equal(parityPlans.length,2);assert.deepEqual(parityPlans[1],next);
  const current=await v.verifyParity();assert.equal(result.ok,current.ok);assert.deepEqual(result.diffs,current.diffs);
 }finally{release?.();delete globalThis.parityReadyGate;delete globalThis.parityPlans;v.dispose();}
});
await test('room_focus_and_ghost_extras',async()=>{
 const p=fixture();p.buildings[0].openings.push({id:'loose',level:'L1',kind:'door',position:[7,7],width:2,sill:0,head:7,state:'ghost'});
 const v=await mount(p);try{
  v.setSelection({selected:{pieceId:'room',buildingId:'a',kind:'room'},room:{id:'room',building:'a',level:'L1',allowed:['room','door'],walls:['w0','w1','w2','w3']}});
  await v.selectionReady;
  const objects=[];v.scene.traverse(o=>{if(o.material)objects.push([o,o.material,JSON.stringify(o.geometry?.groups)]);});
  const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result));
  for(const [o,m,g] of objects){assert.equal(o.material,m);assert.equal(JSON.stringify(o.geometry?.groups),g);}
 }finally{v.dispose();}
});
await test('viewer_presentation',async()=>{
 location.search='?test=1';const host=new Element();const v=await mountTwin(host,{plan:fixture(),kit,tier:'low',bake:false});
 try{const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result));}finally{v.dispose();}
});
await test('shared_geometry_material_and_texture_keep_sets',()=>{
 const source=mesh(),texture=new T.DataTexture(new Uint8Array([255,255,255,255]),1,1);source.material.map=texture;
 const cold=source.clone(),released=[];
 for(const r of [source.geometry,source.material,texture])r.addEventListener('dispose',()=>released.push(r));
 disposeObject(cold,{keepMaterials:new Set([source.material]),keepGeometries:new Set([source.geometry])});
 assert.equal(released.length,0);disposeObject(source);assert.equal(released.length,3);
});
await test('yard_fireplace_scene',async()=>{
 const p=fixture();p.site.fireplaces=[{id:'yard_fire:0',at:[25,-12],rotation:37,band_in:4,mantel:{style:'full'},hearth:{},fire:{on:true}}];
 const host=new Element(),v=await mountTwin(host,{plan:p,kit,tier:'low',bake:false});
 try{const result=await v.verifyParity();assert.equal(result.ok,true,JSON.stringify(result));}finally{v.dispose();}
});
finish();
"""

if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=120)
    print(out)
    sys.exit(code or 0)
