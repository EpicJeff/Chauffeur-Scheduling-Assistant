"""Any-house-surface placement, using invented geometry and executable JS."""
import copy
import json
from pathlib import Path
import unittest
from test_twin_piece_hosts import fixture, host, REFS, run, bridge, twin_model, ops, hosts


class PieceEditor(unittest.TestCase):
    def test_area_draw_out_and_move_preserve_surface_and_aim(self):
        self._area_draw_and_move('down')

    def test_area_draw_out_moves_to_another_face(self):
        self._area_draw_and_move('out')

    def test_area_default_draw_moves_to_another_face(self):
        self._area_draw_and_move(None)

    def _area_draw_and_move(self, facing):
        from twin_editor_dom import PRELUDE, run_node
        b=fixture();b['rotation']=37
        model=twin_model.normalize(dict(schema=3,units='ft',site={},buildings=[b]))[0]
        code,output=run_node(PRELUDE+r'''
const THREE=await import('three');
const {createFixtureEditor}=await import(file('static/twin/editor/fixtures.js'));
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {pieceFrame,pieceVector}=await import(file('static/twin/piece_frames.js'));
const {resolveFixture}=await import(file('static/twin/live/emitters.js'));
const {updatePieceFixtureNormal,followPieceFixtures}=await import(file('static/twin/piece_fixture_hosts.js'));
let plan=input.plan;const operations=[],snapshots=[],errors=[];
const b=plan.buildings[0],ref={kind:'chimney',id:'chimney:0'},frame=pieceFrame(b,ref);
const canvas=document.createElement('canvas');document.body.append(canvas);
const view={scene:new THREE.Group(),renderer3:{domElement:canvas},controls:{enabled:true},camera:new THREE.PerspectiveCamera(),pick:()=>null};
const signal=new AbortController(),event=(x,y)=>({clientX:x,clientY:y,button:0,pointerId:1});
let faceNormal=[0,1,0];
const library={surfaceAt:e=>({kind:'piece',building:plan.buildings[0],ref,piece:b.chimneys[0],level:'ground',
 point:faceNormal[0] ? [frame.origin[0]+1.5,frame.origin[1]+e.clientX/100,4+e.clientY/100]
 : [frame.origin[0]+e.clientX/100,frame.origin[1]+1.5,4+e.clientY/100],normal:faceNormal,local:{normal:faceNormal}}),ground:()=>null};
const op=async operation=>{
 const next=applyLocal(plan,operation);
 if(next)plan=next.plan;
 else {
  // Adds and context-changing moves await a server answer in the editor.
  // Resolve their captured payload through the shared JS fixture mirror here;
  // replay the exact payloads through Python ops below.
  plan=structuredClone(plan);
  const rows=(plan.light_fixtures ||= {})['light.invented'] ||= [];
  if(operation.op==='add_light_fixture')rows.push({id:'fixture:00000000-0000-4000-8000-000000000001',...structuredClone(operation.fixture)});
  else {assert.equal(operation.op,'update_light_fixture');Object.assign(rows[0],structuredClone(operation.change));updatePieceFixtureNormal(plan,rows[0],operation.change);}
  followPieceFixtures(plan);
 }
 operations.push(operation);snapshots.push(structuredClone(plan.light_fixtures['light.invented'][0]));
};
const editor=createFixtureEditor({view,library,getPlan:()=>plan,op,canEdit:()=>true,signal:signal.signal,
 report:e=>errors.push(String(e)),prepare(){},tools:{setTool(){},select(){},selection:()=>({}),haLink:{state:()=>({devices:[]})}}});
editor.add('light.invented','area');
const select=document.getElementById('device-tools').querySelector('[aria-label="Facing"]');
if(input.facing){select.value=input.facing;await fire(select,'change');}
editor.pointerDown(event(10,10));editor.pointerMove(event(16,14));await editor.pointerUp(event(16,14));
await click(document.getElementById('device-tools').querySelectorAll('button').find(n=>textOf(n)==='Finish'));
assert.deepEqual(errors,[]);assert.equal(operations.length,1,'draw committed through encode');
const drawn=plan.light_fixtures['light.invented'][0],normal=pieceVector({yaw_deg:b.rotation},[0,1,0]);
const near=(a,b)=>a.forEach((v,i)=>assert.ok(Math.abs(v-b[i])<1e-6,`${a} != ${b}`));
near(drawn.anchor.normal,[0,1,0]);
if(input.facing==='down'){near(drawn.anchor.facing,[0,0,-1]);near(drawn.facing,[0,0,-1]);}
else {assert.equal(drawn.anchor.facing,undefined);near(drawn.facing,normal);}
faceNormal=[1,0,0];
editor.move('light.invented',drawn);editor.pointerDown(event(30,20));await editor.pointerUp(event(30,20));
const moved=plan.light_fixtures['light.invented'][0],sideNormal=pieceVector({yaw_deg:b.rotation},faceNormal);
near(moved.anchor.normal,faceNormal);
if(input.facing==='down'){near(moved.facing,[0,0,-1]);near(moved.anchor.facing,[0,0,-1]);assert.ok('facing' in operations.at(-1).change);}
else {near(moved.facing,sideNormal);assert.equal(moved.anchor.facing,undefined);assert.ok(!('facing' in operations.at(-1).change));}
assert.notDeepEqual(moved.anchor.local,drawn.anchor.local,'move changes the mount');
near(resolveFixture(moved,plan).facing,moved.facing);
await op({op:'update_light_fixture',entity_id:'light.invented',id:drawn.id,change:{facing:'out'}});
const restored=plan.light_fixtures['light.invented'][0];assert.equal(restored.anchor.facing,undefined);
near(restored.anchor.normal,faceNormal);near(restored.facing,sideNormal);near(resolveFixture(restored,plan).facing,sideNormal);
faceNormal=[0,1,0];
editor.move('light.invented',restored);editor.pointerDown(event(40,30));await editor.pointerUp(event(40,30));
const movedOut=plan.light_fixtures['light.invented'][0];
assert.equal(movedOut.anchor.facing,undefined);assert.ok(!('facing' in operations.at(-1).change));
near(movedOut.anchor.normal,faceNormal);near(movedOut.facing,normal);near(resolveFixture(movedOut,plan).facing,normal);
assert.deepEqual(errors,[]);
signal.abort();console.log('DRAW_OPERATIONS '+JSON.stringify({operations,snapshots}));
''',dict(root=Path(__file__).resolve().parents[1].as_posix(),plan=bridge.flatten(model),facing=facing))
        self.assertEqual(code,0,output)
        captured=json.loads(next(line.removeprefix('DRAW_OPERATIONS ') for line in output.splitlines() if line.startswith('DRAW_OPERATIONS ')))
        for operation,expected in zip(captured['operations'],captured['snapshots']):
            if operation['op']=='update_light_fixture':
                operation=dict(operation,id=model['light_fixtures']['light.invented'][0]['id'])
            model,_=ops.apply(model,operation)
            actual=model['light_fixtures']['light.invented'][0]
            for field in ('at','facing'):
                for a,v in zip(actual[field],expected[field]):self.assertAlmostEqual(a,v)
            for field in ('local','normal','facing'):
                self.assertEqual(field in actual['anchor'],field in expected['anchor'])
                for a,v in zip(actual['anchor'].get(field,[]),expected['anchor'].get(field,[])):self.assertAlmostEqual(a,v)

    def test_device_move_group_projection_and_handles(self):
        self.assertEqual(run(r'''
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {transformCaps,transformOperation}=await import(file('static/twin/editor/transform_caps.js'));
const {groupTransform,transformOperations}=await import(file('static/twin/editor/group_transform.js'));
const b=config.building,plan={buildings:[b],site:{}};
const h={piece:{kind:'chimney',id:'chimney:0'},at:[1.5,0,4],normal:[1,0,0]};
b.devices=[{id:'device:hung',device:'invented',host:structuredClone(h)}];
const ref={kind:'device',building:b.id,id:'device:hung'};
assert.ok(!Object.values(transformCaps(plan,ref).scale).some(Boolean),'hung device has no scale handles');
const next=applyLocal(plan,{op:'move_hosted',building:b.id,id:ref.id,host:{...h,at:[1.5,1,4]}});
assert.deepEqual(next.plan.buildings[0].devices[0].host.at,[1.5,1,4]);
b.items=[{id:'one',asset:'box',host:structuredClone(h),elevation:2},{id:'two',asset:'box',host:structuredClone(h),elevation:3}];
const refs=b.items.map(p=>({kind:'item',id:p.id,building:b.id}));
const g=groupTransform(plan,refs,'move');assert.ok(g);
for(const op of transformOperations(g,{by:[2,1]})) {
 assert.deepEqual(op.host.at,[1.5,1,4],'group stays on face and keeps stored height');
}
assert.deepEqual(transformOperation(plan,refs[0],{move:[2,1,0]}).host.at,[1.5,1,4]);
''',dict(building=bridge.flatten(dict(buildings=[fixture()]))['buildings'][0])),0)

    def test_duplicate_post_ids_reseat_and_pick_separately(self):
        from services import twin_library
        b=fixture();other=copy.deepcopy(b['porches_detail'][0]);other['id']='porch-two'
        other['polygon']=[[x+30,y] for x,y in other['polygon']]
        for rows in ('columns','stairs','doors','fireplaces'):
            for p in other[rows]:p['at'][0]+=30
        b['porches_detail'].append(other)
        b['rooms'].append(dict(b['rooms'][-1],id=other['id'],polygon=other['polygon']))
        kit=twin_library.kit('modern_farmhouse');kit['manifest']={}
        self.assertEqual(run(r'''
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const {pieceRenderMeshes,pieceRenderMeshIndex,pieceHostKey,pieceRayHit,pieceMeshOwner}=await import(file('static/twin/piece_host_reseat.js'));
const {pieceSurfaceAt}=await import(file('static/twin/editor/library.js'));
const {pieceFrame}=await import(file('static/twin/piece_frames.js'));
const plan=config.plan,b=plan.buildings[0],built=buildTwin(plan,config.kit,'low',{showAnchors:true});await built.ready;
const proxies=[...built.pickObjects.entries()].filter(([,m])=>m.userData.kind==='porch_post'&&m.userData.pieceId==='post:0');
assert.equal(proxies.length,2,'duplicate ids have distinct pick proxies');
assert.ok(proxies.every(([key,m])=>key.includes(m.userData.parentPieceId)));
let collections=0;const traverse=built.root.traverse.bind(built.root);
built.root.traverse=fn=>{collections++;return traverse(fn);};
built.root.visible=false;
const hidden=pieceRenderMeshIndex(built.root,{includeHidden:true}),visible=pieceRenderMeshIndex(built.root);
assert.equal(collections,1,'one traversal collects every hidden host');
built.root.traverse=traverse;built.root.visible=true;
for(const porch of ['porch','porch-two']){
 const key=pieceHostKey(b.id,{kind:'porch_post',id:'post:0',porch});
 assert.ok(hidden.get(key)?.length);assert.ok(!visible.has(key));
 assert.deepEqual(hidden.get(key),pieceRenderMeshes(built.root,b.id,{kind:'porch_post',id:'post:0',porch},{includeHidden:true}));
}
for(const porch of ['porch','porch-two']) {
 const ref={kind:'porch_post',id:'post:0',porch};
 assert.equal(pieceMeshOwner({buildingId:b.id,kind:ref.kind,pieceId:ref.id,parentPieceId:porch==='porch'?'porch-two':'porch'},b.id,ref),false);
 const frame=pieceFrame(b,ref),root=built.root;root.updateMatrixWorld(true);
 const meshes=pieceRenderMeshes(root,b.id,ref);assert.ok(meshes.length);
 const group=built.groups.levels[b.id+':ground'].children.find(g=>g.userData.buildingId===b.id);
 const point=new THREE.Vector3(frame.origin[0],frame.origin[2]+2,-frame.origin[1]+2).applyMatrix4(group.matrixWorld);
 const direction=new THREE.Vector3(0,0,-1).transformDirection(group.matrixWorld);
 const ray=new THREE.Ray(point,direction),hit=pieceRayHit(ray,meshes,b.id,ref);assert.ok(hit);
 const cache={},local=p=>{const v=group.worldToLocal(p.clone());return [v.x,-v.z,v.y];};
 let traversals=0;const traverse=root.traverseVisible.bind(root);root.traverseVisible=fn=>{traversals++;return traverse(fn);};
 for(let i=0;i<3;i++)assert.equal(pieceSurfaceAt(b,{kind:ref.kind,id:ref.id,parentPieceId:porch},ray,root,{worldToLocal:local,cache}).ref.porch,porch);
 assert.equal(traversals,1,'one mesh collection per hover target');root.traverseVisible=traverse;
}
''',dict(plan=bridge.flatten(dict(schema=3,units='ft',site={},buildings=[b])),kit=kit)),0)
        from twin_editor_dom import run_node
        from test_twin_scene_parity_js import PREFIX
        code, output = run_node(PREFIX+r'''
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
window.location={href:'http://test/house/twin'};
globalThis.fetch=async()=>new Response('{}',{status:404});
const host=document.createElement('div');document.body.append(host);
const v=await mountTwin(host,{plan:input.plan,kit,tier:'low',editor:true,bake:false,showAnchors:true});
await v.rebuild(input.plan);
const b=input.plan.buildings[0];
const picks=['porch','porch-two'].map(parentPieceId=>({kind:'porch_post',id:'post:0',building:b.id,parentPieceId}));
for(const pick of picks){
 v.setSelection({selected:pick});
 const lines=[];v.scene.traverse(o=>{if(o.userData.selectionKey===`${b.id}:post:0:${pick.parentPieceId}`)lines.push(o);});
 assert.equal(lines.length,1,'one outline belongs to the selected porch');
 assert.ok(v.pieceInfo(pick.id,b.id,pick),'piece registry reader uses pick parent');
 assert.ok(v.screenOf(pick.id,b.id,pick));assert.ok(v.worldBox(pick.id,b.id,pick));
}
const boxes=picks.map(p=>v.worldBox(p.id,b.id,p));
assert.ok(boxes[0].max[0]<boxes[1].min[0],'bounds stay separate');
const op={op:'update_porch_post',building:b.id,porch:'porch',post:'post:0',at:[2,26]};
const next=applyLocal(input.plan,op);assert.ok(next);
v.rebuildLevel(b.id,'ground',next.plan,next.touched,{keep:true});
const moved=v.worldBox('post:0',b.id,picks[0]),untouched=v.worldBox('post:0',b.id,picks[1]);
assert.ok(Math.abs(moved.min[0]-boxes[0].min[0]-2)<1e-5,'drag preview deforms the selected post');
assert.deepEqual(untouched,boxes[1],'same id on another porch stays unchanged');
v.dispose();
''',dict(root=Path(__file__).resolve().parents[1].as_posix(),plan=bridge.flatten(dict(schema=3,units='ft',site={},buildings=[b])),kit=kit),timeout=180)
        self.assertEqual(code,0,output)

    def test_fixture_facing_edits_survive_resolve(self):
        from services import twin_fixtures
        b=fixture(); b['rotation']=37
        model=twin_model.normalize(dict(schema=3,units='ft',site={},buildings=[b]))[0]
        cases = [('area','facing','down'), ('area','facing',[1,0,0]),
                 ('model','mount_normal',[0,1,0]), ('model','mount_normal','down'),
                 ('model','mount_normal',[1,0,0])]
        for shape,field,changed in cases:
            f=dict(shape=shape,building=b['id'],host=dict(piece=REFS[0],face='front'),**{field:[0,0,1]})
            if shape=='area':f['size_ft']=[1,1]
            else:f['model']='house_sconce'
            placed,_=ops.apply(model,dict(op='add_light_fixture',entity_id='light.invented',fixture=f))
            original=copy.deepcopy(placed['light_fixtures']['light.invented'][0])
            fid=original['id']
            op=dict(op='update_light_fixture',entity_id='light.invented',id=fid,change={field:changed})
            after,_=ops.apply(placed,op)
            actual=after['light_fixtures']['light.invented'][0]
            expected=[0,0,-1] if changed=='down' else changed
            self.assertTrue(all(abs(a-v)<1e-6 for a,v in zip(actual[field],expected)),actual)
            self.assertEqual(actual['anchor']['normal'],original['anchor']['normal'])
            self.assertIn('facing',actual['anchor'])
            twin_fixtures._resolve(after,actual)
            self.assertTrue(all(abs(a-v)<1e-6 for a,v in zip(actual[field],expected)))
            out_op=dict(op,change={field:'out'})
            if shape=='model':
                deferred=copy.deepcopy(after)
                twin_fixtures.apply_op(deferred,out_op,_defer_resolve=True)
                deferred_fixture=deferred['light_fixtures']['light.invented'][0]
                self.assertNotIn('facing',deferred_fixture['anchor'])
                for a,v in zip(deferred_fixture[field],original[field]):self.assertAlmostEqual(a,v)
            restored,_=ops.apply(after,out_op)
            restored_fixture=restored['light_fixtures']['light.invented'][0]
            twin_fixtures._resolve(restored,restored_fixture)
            self.assertNotIn('facing',restored_fixture['anchor'])
            self.assertEqual(restored_fixture['anchor']['normal'],original['anchor']['normal'])
            self.assertTrue(all(abs(a-v)<1e-6 for a,v in zip(restored_fixture[field],original[field])))
            self.assertEqual(run(r'''
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {resolveFixture}=await import(file('static/twin/live/emitters.js'));
const {followPieceFixtures}=await import(file('static/twin/piece_fixture_hosts.js'));
const next=applyLocal(config.plan,config.op);assert.ok(next);
followPieceFixtures(next.plan);
const f=next.plan.light_fixtures['light.invented'][0],resolved=resolveFixture(f,next.plan);
for(const fixture of [f,resolved])fixture[config.field].forEach((v,i)=>assert.ok(Math.abs(v-config.expected[i])<1e-6));
assert.deepEqual(f.anchor,config.anchor);
assert.deepEqual(f.anchor.normal,config.original.anchor.normal);
const out=applyLocal(next.plan,config.outOp);assert.ok(out);followPieceFixtures(out.plan);
const restored=out.plan.light_fixtures['light.invented'][0];
assert.ok(!('facing' in restored.anchor));assert.deepEqual(restored.anchor,config.original.anchor);
for(const fixture of [restored,resolveFixture(restored,out.plan)])fixture[config.field].forEach((v,i)=>assert.ok(Math.abs(v-config.original[config.field][i])<1e-6));
''',dict(plan=bridge.flatten(placed),op=op,outOp=out_op,field=field,expected=expected,anchor=actual['anchor'],original=original)),0)

    def test_gizmo_2d_piece_projection(self):
        from test_twin_gizmo_js import DRIVER
        from twin_editor_dom import PRELUDE, run_node
        extra=r'''
{
 const b=plan.buildings[0],p=b.items[0];
 b.chimneys=[{id:'stack',at:[5,5],size_ft:[3,3],top_ft:9}];
 p.host={piece:{kind:'chimney',id:'stack'},at:[0,1.5,4],normal:[0,1,0]};p.elevation=2;
 selected={kind:'item',id:p.id,building:b.id};tool='move';
 const result=await drag('gizmo_move_free',h=>[h.at[0]+1,h.at[1]+2,h.at[2]],true);
 near(result.host.at[0],1);near(result.host.at[1],1.5);near(result.host.at[2],4);
}
'''
        driver=DRIVER.replace("console.log('PASS gizmo",extra+"\nconsole.log('PASS gizmo")
        code,output=run_node(PRELUDE+driver,dict(root=Path(__file__).resolve().parents[1].as_posix()),timeout=180)
        self.assertEqual(code,0,output)

    def test_surface_and_fixture_editor_entry_points(self):
        self.assertEqual(run(r'''
const {createLibrary}=await import(file('static/twin/editor/library.js'));
const {createFixtureEditor}=await import(file('static/twin/editor/fixtures.js'));
const {createDevicePlacement}=await import(file('static/twin/editor/device_placement.js'));
const {pieceFrame,pieceVector}=await import(file('static/twin/piece_frames.js'));
const b=config.building,plan={buildings:[b],site:{}},scene=new THREE.Scene(),canvas=document.createElement('canvas');
for(const id of ['library-panel','rail-library','piece-card','device-tools','device-options','device-note','device-cancel','device-options-note','editor-scene']) {
 if(!document.getElementById(id)){const node=document.createElement(id==='rail-library'?'button':'div');node.id=id;document.body.append(node);}
}
document.body.append(canvas);const camera=new THREE.PerspectiveCamera(45,1,.001,1000),abort=new AbortController(),sent=[];
document.elementFromPoint=()=>canvas;
canvas.getBoundingClientRect=()=>({left:0,top:0,width:1000,height:1000});
const view={scene,camera,renderer3:{domElement:canvas},controls:new THREE.EventDispatcher(),pick:()=>picked};
const tools={setTool(){},selected:()=>null,selection:()=>({}),haLink:{state:()=>({devices:[]}),setPlacement(){}}};
const library=createLibrary({view,kit:{},getPlan:()=>plan,tools,op:async o=>sent.push(o),canEdit:()=>true,signal:abort.signal});
const fixtures=createFixtureEditor({view,tools,library,getPlan:()=>plan,op:async o=>sent.push(o),canEdit:()=>true,signal:abort.signal,prepare(){}});
const devices=createDevicePlacement({view,tools,library,getPlan:()=>plan,op:async o=>sent.push(o),canEdit:()=>true,signal:abort.signal,prepare(){}});
let picked;
for(const ref of config.refs.filter(r=>['run','porch_fireplace','porch_post'].includes(r.kind))) {
 const frame=pieceFrame(b,ref),centre=frame.origin.map((v,i)=>v+(i===2?3:0));
 const mesh=new THREE.Mesh(new THREE.BoxGeometry(2,2,2),new THREE.MeshBasicMaterial());
 mesh.position.set(centre[0],centre[2],-centre[1]);mesh.userData={kind:ref.kind,pieceId:ref.id,buildingId:b.id,parentPieceId:ref.porch};
 const root=new THREE.Group();root.scale.setScalar(.3048);root.add(mesh);scene.add(root);
 camera.position.set(centre[0]*.3048,centre[2]*.3048,(-centre[1]+10)*.3048);camera.lookAt(centre[0]*.3048,centre[2]*.3048,-centre[1]*.3048);camera.updateMatrixWorld(true);
 picked={kind:ref.kind,id:ref.id,building:b.id,parentPieceId:ref.porch,point:[999,999,999]};
 const event={clientX:500,clientY:500,button:0,pointerId:7};
 const s=library.surfaceAt(event,{modelParts:false,pieceSurfaces:true});assert.equal(s.kind,'piece');assert.ok(Math.abs(s.point[1]-(centre[1]-1))<1e-6);
 if(ref.kind==='porch_post') {
  assert.equal(library.surfaceAt(event,{modelParts:false}).role,'column','material lookup keeps the column surface');
  const postPick=picked;picked={kind:'porch',id:ref.porch,building:b.id,part:'screen',point:[0,0,0]};
  assert.equal(library.surfaceAt(event,{modelParts:false}).role,'screen','material lookup keeps porch part surfaces');picked=postPick;
 }
 fixtures.add('light.invented','point');assert.ok(fixtures.pointerDown(event));await fixtures.pointerUp(event);
 const f=sent.at(-1).fixture;assert.equal(sent.at(-1).op,'add_light_fixture');assert.equal(f.anchor.host.piece_kind,ref.kind);
 assert.equal(f.anchor.host.id,ref.id);fixtures.cancel();
 const row=document.createElement('div');document.body.append(row);
 devices.startDrag({button:0,target:row,currentTarget:row,pointerId:9,clientX:0,clientY:0,preventDefault(){}},{device_id:'invented',name:'Device'});
 document.dispatchEvent(new PointerEvent('pointermove',{pointerId:9,clientX:500,clientY:500}));
 document.dispatchEvent(new PointerEvent('pointerup',{pointerId:9,clientX:500,clientY:500}));await wait(1);
 assert.equal(sent.at(-1).op,'place_device');assert.equal(sent.at(-1).host.piece.id,ref.id);
 root.removeFromParent();
}
assert.deepEqual(domErrors,[]);abort.abort();
''',dict(building=bridge.flatten(dict(buildings=[fixture()]))['buildings'][0],refs=REFS)),0)

    def test_gizmo_rays_and_wall_regression(self):
        from test_twin_gizmo3d_js import DRIVER
        from twin_editor_dom import PRELUDE, run_node
        extra = r'''
// Piece axes are face tangents in World and Local, including a horizontal face.
{
 const saved=structuredClone(plan);plan=makePlan();const b=plan.buildings[0],chair=b.items[0];
 b.chimneys=[{id:'stack',at:[5,5],size_ft:[3,3],top_ft:9}];
 chair.host={piece:{kind:'chimney',id:'stack'},at:[0,1.5,4],normal:[0,1,0]};chair.rotation=0;
 selected={kind:'item',id:'chair',building:'b'};tool='move';setPerspective([14,-15,14],[5,5,4]);gizmo.draw();
 assert.ok(handle('gizmo_move_x'));assert.ok(handle('gizmo_move_y'));assert.ok(!gizmo.handles().some(h=>h.kind==='gizmo_move_z'));
 let result=await drag('gizmo_move_y',h=>[h.at[0],h.at[1],h.at[2]+1],true);
 near(result.host.at[2],5,'vertical face tangent moves up');near(result.host.at[1],1.5,'face depth unchanged');
 const traversal=view.scene.traverseVisible.bind(view.scene);let hostCollections=0;
 view.scene.traverseVisible=fn=>{if(String(fn).includes('pieceMeshOwner'))hostCollections++;return traversal(fn);};
 const held=handle('gizmo_move_x');assert.ok(gizmo.begin(projectEvent(held.at),held));
 for(const dx of [.2,.4,.6])gizmo.update(projectEvent([held.at[0]+dx,held.at[1],held.at[2]]),{free:true});
 await gizmo.pointerUp(projectEvent([held.at[0]+.6,held.at[1],held.at[2]]),false);
 assert.equal(hostCollections,1,'one host mesh collection per drag');view.scene.traverseVisible=traversal;
 const unchanged=structuredClone(chair.host);tool='move';pointerSurface={kind:'wall',building:b,piece:b.walls[0],side:'left',point:[8,.25,4]};
 result=await drag('gizmo_move_x',h=>[h.at[0]+1,h.at[1],h.at[2]],true);
 assert.ok(result.host.piece,'axis drag keeps piece host despite another pointer surface');
 chair.host={wall:'w0',side:'left',at:5,z:4};gizmo.draw();
 pointerSurface={kind:'piece',building:b,ref:{kind:'chimney',id:'stack'},piece:b.chimneys[0],point:[5,6.5,4],local:{at:[0,1.5,4],normal:[0,1,0]}};
 result=await drag('gizmo_move_x',h=>[h.at[0]+1,h.at[1],h.at[2]],true);
 assert.ok(result.host.wall,'plain wall axis keeps its wall');
 result=await drag('gizmo_move_xz',h=>[h.at[0]+1,h.at[1],h.at[2]+1],true);
 assert.ok(applyLocal(plan,result).plan.buildings[0].items[0].host.wall,'plain wall plane keeps its wall');
 pointerSurface={kind:'room',building:b,piece:b.rooms[0],surface:'floor',point:[5,5,0]};
 result=await drag('gizmo_move_free',h=>[h.at[0]+1,h.at[1],h.at[2]],true);
 assert.ok(result.host.wall,'plain wall free drag over floor keeps its wall');
 pointerSurface={kind:'piece',building:b,ref:{kind:'chimney',id:'stack'},piece:b.chimneys[0],point:[5,6.5,4],local:{at:[0,1.5,4],normal:[0,1,0]}};
 result=await drag('gizmo_move_free',h=>[h.at[0]+1,h.at[1],h.at[2]],true);
 assert.ok(result.host.piece,'free drag rehosts wall to piece');
 pointerSurface=null;plan=saved;
}
'''
        driver = DRIVER.replace('gizmo.dispose();\nconsole.log', extra+'\ngizmo.dispose();\nconsole.log')
        code, output = run_node(PRELUDE+driver, {'root':Path(__file__).resolve().parents[1].as_posix()}, timeout=180)
        self.assertEqual(code,0,output)

    def test_porch_frame_follow_and_cascade(self):
        from services.twin_piece_frames import piece_frame
        b = fixture(); ref = dict(kind='porch', id='porch')
        self.assertEqual(piece_frame(b, ref), dict(origin=[0, 16, 3.25], yaw_deg=0, level='ground'))
        self.assertEqual(run(r'''
const {pieceFrame,cascadePieceItems}=await import(file('static/twin/piece_frames.js'));
const {hostPoint}=await import(file('static/twin/twin_hosts.js'));
assert.deepEqual(pieceFrame(config.building,{kind:'porch',id:'porch'}),{origin:[0,16,3.25],yaw_deg:0,level:'ground'});
const b=config.building,h={piece:{kind:'porch',id:'porch'},at:[.2,.3,2],normal:[0,1,0]},old=hostPoint(b,h);
b.porches[0].polygon=b.porches[0].polygon.map(p=>[p[0]+2,p[1]+1]);
assert.deepEqual(hostPoint(b,h),[old[0]+2,old[1]+1,old[2]]);
b.items=[{id:'hung',host:h}];const before={buildings:[structuredClone(b)]};b.porches=[];delete b.porch;
cascadePieceItems(before,{buildings:[b]});assert.deepEqual(b.items,[]);
''',dict(building=bridge.flatten(dict(buildings=[b]))['buildings'][0])),0)
        b['items'] = [dict(id='hung', asset='box', host=host(ref))]
        before = hosts.world_point(b, b['items'][0]['host'])
        b['porches_detail'][0]['polygon'] = [[x+2,y+1] for x,y in b['porches_detail'][0]['polygon']]
        self.assertEqual(hosts.world_point(b, b['items'][0]['host']), [before[0]+2,before[1]+1,before[2]])
        from services.twin_piece_frames import cascade_piece_items
        old = dict(buildings=[copy.deepcopy(b)]); b['porches_detail'] = []
        cascade_piece_items(old, dict(buildings=[b])); self.assertEqual(b['items'], [])

    def test_agent_faces_and_devices(self):
        from services.twin_piece_frames import resolve_piece_host
        b = fixture(); ref = REFS[0]
        for face, normal in [('front',[0,1,0]),('top',[0,0,1]),('left',[1,0,0]),('right',[-1,0,0])]:
            h = resolve_piece_host(b, dict(piece=ref,face=face,u=.5,**({'z':2} if face!='top' else {})))
            self.assertEqual(h['normal'], normal)
            self.assertNotIn('face', h)
            self.assertIsNone(twin_model._host_error(h,b))
        front=resolve_piece_host(b,dict(piece=ref,face='front'))
        self.assertEqual(front['at'],[-1.5,2,3.75])
        side=resolve_piece_host(b,dict(piece=ref,face='left',u=.7,z=2.5))
        self.assertEqual(side['at'],[0,.7,2.5])
        from services.twin_piece_frames import piece_vector, piece_frame, piece_record
        for winding in (False, True):
            porch = b['porches_detail'][0]; room = b['rooms'][-1]
            if winding:
                porch['polygon'] = list(reversed(porch['polygon']))
                room['polygon'] = porch['polygon']
            for r, builder in [(REFS[-1], 'porch_fireplace_frame'), (REFS[-2], 'porch_door_frame'), (REFS[-3], 'porch_stair_frame')]:
                import importlib
                module = importlib.import_module('services.twin_'+r['kind']+'s')
                frame = getattr(module, builder)(b, room, piece_record(b,r))
                h = resolve_piece_host(b,dict(piece=r,face='front'))
                normal = piece_vector(piece_frame(b,r),h['normal'])
                self.assertAlmostEqual(sum(a*v for a,v in zip(normal,frame.get('inward',[-v for v in frame['out']]))),1, msg=(r,winding))
                if r['kind']=='porch_fireplace':
                    point = hosts.world_point(b,h)
                    self.assertAlmostEqual(sum((point[i]-frame['face'][i])*normal[i] for i in (0,1)),0)
        for side_name, sign in [('left',1),('right',-1)]:
            b['runs'][0]['host']['side'] = side_name
            for face, x in [('left',sign),('right',-sign)]:
                self.assertEqual(resolve_piece_host(b,dict(piece=ref,face=face))['normal'],[x,0,0])
        b['runs'][0]['host']['side'] = 'left'
        chimney = resolve_piece_host(b,dict(piece=REFS[2],face='front'))
        self.assertEqual(chimney['normal'],[0,1,0]); self.assertEqual(chimney['at'][1],1.5)
        from services.twin_piece_frames import piece_bounds
        for ref_kind in [*REFS,dict(kind='porch',id='porch')]:
            lo,hi=piece_bounds(b,ref_kind)
            self.assertTrue(all(a<=v for a,v in zip(lo,hi)),ref_kind)
        b['runs'].append(dict(id='run:7',kind='island',host=dict(floor='left'),at=[5,8],elements=[dict(type='base',width_in=36)]))
        self.assertEqual(resolve_piece_host(b,dict(piece=dict(kind='run',id='run:7'),face='top'))['at'][2],3.125)
        model = twin_model.normalize(dict(schema=3,units='ft',site={},buildings=[b]))[0]
        after,_ = ops.apply(model,dict(op='place_device',building=b['id'],device='invented',host=dict(piece=ref,face='front')))
        self.assertIn('at',after['buildings'][0]['devices'][0]['host'])
        deleted,_ = ops.apply(after,dict(op='delete_run',building=b['id'],run=ref['id']))
        self.assertEqual(deleted['buildings'][0]['devices'],[])
        self.assertEqual(run(r'''
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {hostPoint}=await import(file('static/twin/twin_hosts.js'));
const before=config.plan,b=before.buildings[0],p=b.devices[0],old=hostPoint(b,p.host);
const move=applyLocal(before,{op:'update_run',building:b.id,run:'run:0',at:11});assert.ok(move);
assert.notDeepEqual(hostPoint(move.plan.buildings[0],p.host),old);
const del=applyLocal(move.plan,{op:'delete_run',building:b.id,run:'run:0'});assert.deepEqual(del.plan.buildings[0].devices,[]);
''',dict(plan=bridge.flatten(after))),0)
        f,_=ops.apply(model,dict(op='add_light_fixture',entity_id='light.invented',fixture=dict(
            shape='model',building=b['id'],model='wooden_lantern_01',host=dict(piece=ref,face='front',z=4))))
        stored=f['light_fixtures']['light.invented'][0]
        self.assertNotIn('host',stored); self.assertEqual(stored['anchor']['local'],[-1.5,2,4])

    def test_demo_render_meshes_reseat_all_three(self):
        from tools.demo_seed import piece_hosts_demo_model
        from services import twin_library
        kit=twin_library.kit('modern_farmhouse');kit['manifest']=twin_library.manifest()
        self.assertEqual(run(r'''
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const {GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js');
const {pieceHostChecks}=await import(file('static/twin/piece_host_checks.js'));
const {sceneRows}=await import(file('static/twin/editor/scene_tree.js'));
window.location={href:'http://test/house/twin'};globalThis.fetch=async()=>new Response('{}',{status:404});
GLTFLoader.prototype.loadAsync=async function(url) {
 const asset=String(url).includes('house_tv')?'house_tv':'house_sconce';
 const bytes=readFileSync(new URL(file('twin_library/bundled/'+asset+'.glb')));
 return this.parseAsync(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength),'');
};
const built=buildTwin(config.plan,config.kit,'high',{editableLevel:'synth-house:L1'});await built.ready;
window.twinManifest=config.kit.manifest;
assert.deepEqual(sceneRows(config.plan).filter(r=>r.kind==='item').map(r=>r.name).sort(),['Television','Wall sconce','Wall sconce']);
assert.deepEqual(pieceHostChecks(config.plan),[],'all three demo items sit on drawn faces');
for(const i of config.plan.buildings[0].items)assert.ok(built.pieces.get('synth-house:'+i.id)?.length,i.asset+' renders');
''',dict(plan=bridge.flatten(piece_hosts_demo_model()),kit=kit)),0)

    def test_piece_fixture_both_mirrors(self):
        from services import twin_fixtures
        b = fixture(); ref = REFS[3]
        model = twin_model.normalize(dict(schema=3,units='ft',site={},buildings=[b]))[0]
        f = dict(shape='point',ref='absolute',at=[0,26,5.25],anchor=dict(
            host=dict(kind='piece',id=ref['id'],piece_kind=ref['kind'],porch='porch',building=b['id']),
            local=[0,0,2],normal=[1,0,0]))
        placed,_ = ops.apply(model,dict(op='add_light_fixture',entity_id='light.invented',fixture=f))
        move = dict(op='update_porch_post',building=b['id'],porch='porch',post=ref['id'],at=[2,26])
        moved,_ = ops.apply(placed,move)
        self.assertEqual(moved['light_fixtures']['light.invented'][0]['at'],[2,26,5])
        delete = dict(op='delete_porch_post',building=b['id'],porch='porch',post=ref['id'])
        deleted,_ = ops.apply(moved,delete)
        self.assertEqual(deleted.get('light_fixtures',{}).get('light.invented',[]),[])
        self.assertEqual(run(r'''
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {resolveFixture}=await import(file('static/twin/live/emitters.js'));
const moved=applyLocal(config.plan,config.move);assert.ok(moved);
assert.deepEqual(resolveFixture(moved.plan.light_fixtures['light.invented'][0],moved.plan).at,[2,26,5]);
const deleted=applyLocal(moved.plan,config.delete);assert.ok(deleted);
assert.equal(deleted.plan.light_fixtures['light.invented'].length,0);
''',dict(plan=bridge.flatten(placed),move=move,delete=delete)),0)

    def test_fixture_rotation_and_shape_parity(self):
        from services import twin_fixtures, twin_library
        b=fixture();model=twin_model.normalize(dict(schema=3,units='ft',site={},buildings=[b]))[0]
        anchor=dict(host=dict(kind='piece',id='run:0',piece_kind='run',building=b['id']),local=[-1,2,3],normal=[0,0,1])
        for shape in ('point','spot','model','area','line'):
            geometry=dict(at=[0,0,0],anchor=anchor)
            if shape=='spot':geometry['aim']=[4,5,3]
            if shape=='model':geometry.update(model='house_sconce',mount_normal=[0,0,1])
            if shape=='area':geometry.update(size_ft=[1,1],facing=[0,0,1])
            if shape=='line':geometry=dict(path=[[0,0,0],[1,0,0]],anchors=[anchor,dict(anchor,local=[-2,2,3])],facing='out')
            model,_=ops.apply(model,dict(op='add_light_fixture',entity_id='light.invented',fixture=dict(shape=shape,ref='absolute',**geometry)))
        op=dict(op='rotate_building',building=b['id'],rotation=90)
        after,_=ops.apply(model,op)
        self.assertEqual(run(r'''
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {resolveFixture}=await import(file('static/twin/live/emitters.js'));
window.twinManifest=config.manifest;
const moved=applyLocal(config.plan,config.op);assert.ok(moved);
const near=(a,b)=>{if(Array.isArray(a))a.forEach((v,i)=>near(v,b[i]));else assert.ok(Math.abs(a-b)<1e-5,`${a} != ${b}`);};
for(const expected of config.expected.light_fixtures['light.invented']) {
 const actual=moved.plan.light_fixtures['light.invented'].find(f=>f.id===expected.id);
 for(const field of ['at','aim','path','mount_normal','facing','rotation_deg'])if(expected[field]!==undefined) {
  if(typeof expected[field]==='string')assert.equal(actual[field],expected[field]);else near(actual[field] ?? 0,expected[field]);
 }
 const live=resolveFixture(actual,moved.plan);if(actual.shape==='model')near(live.mount_normal,[0,0,1]);
}
''',dict(plan=bridge.flatten(model),expected=bridge.flatten(after),op=op,manifest=twin_library.manifest())),0)

    def test_library_and_surface_meshes(self):
        self.assertEqual(run(r'''
const {pieceFrame,pieceVector}=await import(file('static/twin/piece_frames.js'));
const {pieceSurfaceAt,itemOperation,itemDragOperation}=await import(file('static/twin/editor/library.js'));
const {hostPoint}=await import(file('static/twin/twin_hosts.js'));
const {transformOperation,transformCaps}=await import(file('static/twin/editor/transform_caps.js'));
const b=config.building,scene=new THREE.Group();
const near=(a,b)=>a.forEach((v,i)=>assert.ok(Math.abs(v-b[i])<1e-6,`${a} != ${b}`));
for(const ref of [...config.refs,{kind:'porch',id:'porch'}]) {
 const f=pieceFrame(b,ref);assert.ok(f);
 const p=f.origin.map((v,i)=>v+(i===2?2:0));
 const render=new THREE.Mesh(new THREE.BoxGeometry(2,2,2),new THREE.MeshBasicMaterial());
 render.position.set(p[0],p[2],-p[1]);render.userData={kind:ref.kind,pieceId:ref.id,buildingId:b.id,parentPieceId:ref.porch};scene.add(render);
 const proxy=render.clone();proxy.geometry=new THREE.BoxGeometry(4,4,4);proxy.layers.set(31);scene.add(proxy);
 scene.updateMatrixWorld(true);
 const ray=new THREE.Ray(new THREE.Vector3(p[0],p[2],-p[1]+10),new THREE.Vector3(0,0,-1));
 const s=pieceSurfaceAt(b,{kind:ref.kind,id:ref.id,parentPieceId:ref.porch},ray,scene,{worldToLocal:p=>[p.x,-p.z,p.y]});
 assert.ok(s,ref.kind);assert.equal(s.kind,'piece');near(s.point,[p[0],p[1]-1,p[2]]);
 near(hostPoint(b,{piece:s.ref,...s.local}),s.point);
 near(pieceVector(f,s.local.normal),s.normal);
 for(const item of [{id:'tv',kind:'furniture'},{id:'lamp',kind:'lamp'},{id:'import-'+'a'.repeat(32),kind:'decor'}]) {
  const op=itemOperation(s,item);assert.equal(op.op,'add_item');assert.deepEqual(op.host,{piece:ref,...s.local});
 }
 for(const kind of ['door','window','plant','mix'])assert.throws(()=>itemOperation(s,{id:'import-'+'a'.repeat(32),kind}));
 scene.clear();
}
const ref=config.refs[0],f=pieceFrame(b,ref),s={building:b,kind:'piece',ref,local:{at:[.2,.3,2],normal:[0,1,0]},point:f.origin};
const item={id:'hung',asset:'box',host:{wall:'middle',side:'left',at:8,z:2}};
const mounted=itemDragOperation(s,b,item);assert.ok(mounted);item.host=mounted.host;b.items=[item];
const wall={building:b,kind:'wall',piece:b.walls.find(w=>w.id==='middle'),side:'left',point:[10,8,6]};
assert.ok(itemDragOperation(wall,b,item).host.wall);
const plan={buildings:[b],site:{}},pick={kind:'item',building:b.id,id:item.id};
assert.ok(transformCaps(plan,pick).move.x);
const moved=transformOperation(plan,pick,{move:[0,0,1]});assert.equal(moved.op,'move_hosted');
near(hostPoint(b,moved.host),hostPoint(b,item.host).map((v,i)=>v+(i===2?1:0)));
assert.equal(transformOperation(plan,pick,{rotate:{axis:'z',deg:30}}).properties.rotation,30);
const {groupTransform,transformOperations}=await import(file('static/twin/editor/group_transform.js'));
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const group=groupTransform(plan,[pick,{kind:'run',building:b.id,id:ref.id}],'move');
assert.equal(group.records.length,2);
const operations=transformOperations(group,{by:[0,1]});assert.ok(!operations.some(o=>o.op==='move_hosted'));
const next=applyLocal(plan,{op:'batch',ops:operations});assert.ok(next);assert.deepEqual(next.plan.buildings[0].items[0].host,item.host);
''',dict(building=bridge.flatten(dict(buildings=[fixture()]))['buildings'][0],refs=REFS)),0)


if __name__ == '__main__':
    unittest.main()
