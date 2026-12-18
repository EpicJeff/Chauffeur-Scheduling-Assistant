"""Exercise the outdoor card, scene row and transformations in a fake DOM."""
import sys
import json
import os
import tempfile
from pathlib import Path
from twin_live_node_rig import run
from twin_editor_dom import run_node
from test_twin_porch_posts_editor_js import DRIVER as POSTS_DRIVER
DRIVER=r'''
globalThis.fetch=async()=>new Response(JSON.stringify({materials:[],items:[],models:[]}));
const {drawYardFireplaceShelf}=await import(file('static/twin/editor/yard_fireplace_shelf.js'));
const {transformOperation,transformCaps}=await import(file('static/twin/editor/transform_caps.js'));
const {siteRecord}=await import(file('static/twin/objects.js'));
const p={site:{fireplaces:[{id:'yard_fire:0',at:[20,30]}]},buildings:[],materials:{}};
const host=document.createElement('div');document.body.append(host);const ops=[];
drawYardFireplaceShelf(host,siteRecord(p,'yard_fire:0'),{getPlan:()=>p,getKit:()=>({}),canEdit:()=>true,queue:fn=>fn(),op:async o=>ops.push(o),report:e=>{throw e;},ownSlot:()=>{},library:{onSelect:()=>()=>{},selected:()=>null},onSaved:()=>{}});
for(const label of ['Width (ft)','Depth (ft)','Height (ft)','Chimney height (ft)','Rotation (degrees)','Firebox width (in)','Firebox height (in)','Mantel','Hearth','Stone band (in)','Fire switch','Fire on'])assert.ok(host.querySelector(`[aria-label="${label}"]`),label);
const input=host.querySelector('[aria-label="Height (ft)"]');input.value='9';input.dispatchEvent(new Event('change'));await Promise.resolve();await Promise.resolve();assert.equal(ops.at(-1).height_ft,9);assert.equal(ops.at(-1).list,'fireplaces');
const ref={pieceId:'yard_fire:0',kind:'fireplaces'};
assert.equal(transformCaps(p,ref).move.x,true);
assert.equal(transformOperation(p,ref,{rotate:{axis:'z',deg:37}}).rotation,37);
const {createSiteDrawing}=await import(file('static/twin/editor/site_drawing.js'));
const drawn=[];const drawing=createSiteDrawing({getPlan:()=>p,commit:async o=>drawn.push(o)});
drawing.start('fireplaces');drawing.add([40,50],true);assert.equal(drawn.length,0);assert.equal(await drawing.finish(),true);
assert.deepEqual(drawn,[{op:'add_site_shape',list:'fireplaces',at:[40,50]}]);
'''
MOUNTED=POSTS_DRIVER.split('// ---------------------------------------------------------------------------\n// 1.')[0]+r'''
await test('Library revision invalidates only the outdoor fireplace part',async()=>{
 const {yardPartKeys}=await import(file('static/twin/twin_yard.js'));
 const {rememberImport}=await import(file('static/twin/twin_library.js'));
 const p=structuredClone(input.patioPlan);p.site.fireplaces=[{id:'yard_fire:0',at:[25,-12],model:'key-insert'}];
 const entry={id:'key-insert',kind:'model',files:{'key-insert.gltf':{}},size:[1,.8,.4]};rememberImport(entry);
 const before=yardPartKeys(p,baseKit,'high');rememberImport({...entry,revision:2});const after=yardPartKeys(p,baseKit,'high');
 assert.notEqual(before.fireplaces,after.fireplaces);assert.equal(before.fire_pits,after.fire_pits);
});
await test('Outdoor fireplace yard tool arms with the exact hint',async()=>{
 const h=await mountRealEditor(structuredClone(input.patioPlan));let terrain;
 try{
  const {createTerrainTools}=await import(file('static/twin/editor/terrain_tools.js'));
  terrain=createTerrainTools({view:h.view,tools:h.tools,getPlan:h.getPlan,op:async()=>{},canEdit:()=>true,signal:h.abort.signal,dock:h.dock});
  terrain.show();const tool=[...document.getElementById('terrain-card').querySelectorAll('button')].find(b=>b.textContent==='Outdoor fireplace');assert.ok(tool);fire(tool,'click');await flush();
  assert.equal(document.getElementById('draw-note').textContent,'Click the yard where the fireplace goes.');
 }finally{terrain?.cancel();h.dispose();}
});
await test('outdoor live gizmo drag draws its footprint and cancellation saves nothing',async()=>{
 const p=structuredClone(input.patioPlan);p.site.fireplaces=[{id:'yard_fire:0',at:[25,-12]}];
 const h=await mountRealEditor(p);let gizmo;
 try{
  const {createGizmo3d}=await import(file('static/twin/editor/gizmo3d.js'));
  h.tools.select({pieceId:'yard_fire:0',buildingId:null});const layer=document.createElement('div');document.body.append(layer);
  gizmo=createGizmo3d({view:h.view,layer,getPlan:h.getPlan,getSelection:()=>({kind:'fireplaces',id:'yard_fire:0',building:null}),getTool:()=> 'move',op:async()=>{throw Error('Cancelled drag must not save');}});
  gizmo.draw();const handle=gizmo.handles().find(h=>h.kind==='gizmo_move_x');assert.ok(handle);
  const pos=new THREE.Vector3(handle.at[0]*.3048,handle.at[2]*.3048,-handle.at[1]*.3048).project(h.view.camera);
  const event={clientX:(pos.x+1)*720,clientY:(1-pos.y)*450};assert.ok(gizmo.begin(event,handle));
  const times=[];for(let i=1;i<=60;i++){const start=performance.now();gizmo.update(event,{free:true,typed:i/60});times.push(performance.now()-start);}
  await gizmo.pointerUp(event,true);assert.deepEqual(h.getPlan().site.fireplaces[0].at,[25,-12]);assert.equal(h.ops.length,0);
  times.sort((a,b)=>a-b);console.log('YARD_DRAG_CPU_MS '+JSON.stringify({median:times[30],p95:times[57],frames:60}));
 }finally{gizmo?.dispose();h.dispose();}
});
await test('outdoor card, scene, visibility, lock, move, rotation and exact delete',async()=>{
 const p=structuredClone(input.patioPlan);p.site.fireplaces=[{id:'yard_fire:0',at:[25,-12],band_in:4,mantel:{style:'full'},hearth:{}}];
 const h=await mountRealEditor(p);try{
  h.tools.select({pieceId:'yard_fire:0',buildingId:null});await flush();
  const card=document.getElementById('piece-card');assert.ok(card.querySelector('[aria-label="Chimney height (ft)"]'));
  const row=sceneRows(h.getPlan()).find(r=>r.id==='yard_fire:0');assert.equal(row.parent.id,'yard');assert.equal(row.kind,'fireplaces');
  h.visibility.hide('yard_fire:0');assert.equal(h.visibility.isHidden('yard_fire:0'),true);h.visibility.show('yard_fire:0');
  h.visibility.lock('yard_fire:0');assert.equal(h.visibility.isLocked('yard_fire:0'),true);h.visibility.unlock('yard_fire:0');
  const rotation=card.querySelector('[aria-label="Rotation (degrees)"]');rotation.value='37';fire(rotation,'change');await flush();
  assert.equal(h.getPlan().site.fireplaces[0].rotation,37);
  fire(document.body,'keydown',{key:'ArrowRight'});await flush();assert.equal(h.getPlan().site.fireplaces[0].at[0],26);
  const del=[...document.getElementById('piece-card').querySelectorAll('button')].find(b=>b.textContent==='Delete');assert.ok(del);fire(del,'click');await flush();
  assert.deepEqual(h.confirms.at(-1),['Delete this fireplace?','Undo restores the fireplace.','Delete','Cancel']);assert.equal(h.getPlan().site.fireplaces.length,0);assert.deepEqual(h.alerts,[]);
 }finally{h.dispose();}
});
finish();
'''
if __name__=='__main__':
    code=run(DRIVER,{})
    if code: sys.exit(code)
    from test_twin_room_fireplaces_contract import building
    os.environ['CHAUFFEUR_DATA_DIR']=tempfile.mkdtemp(prefix='yard_fire_editor_')
    from services import twin_model, twin_model_bridge as bridge
    root=Path(__file__).resolve().parents[1]
    plan=bridge.flatten(twin_model.normalize(dict(schema=twin_model.SCHEMA,units='ft',site={},materials={},buildings=[building()]))[0])
    kit=json.loads((root/'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'));kit['manifest']={}
    code,output=run_node(MOUNTED,dict(root=root.as_posix(),patioPlan=plan,roomPlan=plan,household={},kit=kit),timeout=90)
    print(output);sys.exit(code or 0)
