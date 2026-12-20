"""Library drop rules for imported lamp models on walls, ceilings, floors and ground."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
from twin_editor_dom import run_node
from test_twin_tree_once_js import PREFIX as PRELUDE

DRIVER = PRELUDE + r"""
const { itemOperation, mixDropOperation } = await import(file('static/twin/editor/library.js'));

// Match twin_view's opt-in picking of the original, unmerged water surfaces.
function scenePicks(THREE,scene,camera,canvas,x,y,options={}) {
 const rect=canvas.getBoundingClientRect(),caster=new THREE.Raycaster();
 caster.setFromCamera(new THREE.Vector2((x-rect.left)/rect.width*2-1,1-(y-rect.top)/rect.height*2),camera);
 scene.updateMatrixWorld(true);
 const meshes=[],waterHits=[];
 scene.traverseVisible(o=>{
  if(o.isMesh&&o.userData.kind&&o.userData.pieceId&&o.userData.kind!=='bed'&&o.userData.part!=='water')meshes.push(o);
  if(options.water)for(const water of o.userData.waterSurfaces||[]){water.matrixWorld.multiplyMatrices(o.matrixWorld,water.matrix);water.raycast(caster,waterHits);}
 });
 return [...caster.intersectObjects(meshes,false),...waterHits].sort((a,b)=>a.distance-b.distance).map(h=>({...h.object.userData,distance:h.distance}));
}

async function mountedMixDrop(plan,run) {
 const THREE=await import('three'),{createLibrary}=await import(file('static/twin/editor/library.js')),{setPlantMixes}=await import(file('static/twin/plant_mixes.js'));
 const {buildYard}=await import(file('static/twin/twin_yard.js'));
 setPlantMixes([{id:'mix-live',name:'Border',rows:[]}]);
 const panel=document.getElementById('library-panel'),grid=document.getElementById('library-entries');
 panel.append(grid,document.getElementById('library-actions'),document.getElementById('library-search'));
 const canvas=document.createElement('canvas');document.getElementById('editor-scene').append(canvas);document.elementFromPoint=()=>canvas;
 const camera=new THREE.PerspectiveCamera(45,1440/900,.01,1000);camera.position.set(0,10,0);camera.lookAt(0,0,0);camera.updateMatrixWorld();
 const scene=new THREE.Scene(),yard=(await buildYard(plan,{materials:{}},'high',{viewing:false})).group;
 yard.scale.setScalar(.3048);scene.add(yard);scene.updateMatrixWorld(true);
 const pickAll=(x,y,options)=>scenePicks(THREE,scene,camera,canvas,x,y,options);
 const view={scene,renderer3:{domElement:canvas},camera,controls:new EventTarget(),pick:()=>null,pickAll};
 const oldFetch=globalThis.fetch;globalThis.fetch=async url=>new Response(JSON.stringify(String(url).endsWith('/materials')?{materials:[]}:{items:[],materials:[],imports:[]}));
 const abort=new AbortController(),ops=[];
 try{
  const library=createLibrary({view,kit:{},getPlan:()=>plan,tools:{selection:()=>({})},op:async o=>ops.push(o),canEdit:()=>true,signal:abort.signal});
  await library.reveal('item');const tile=grid.querySelector('[data-mix="mix-live"]');assert.ok(tile);
  const drag=async(x=720,y=450)=>{await fire(tile,'pointerdown',{button:0,pointerId:42,clientX:20,clientY:20});await fire(document,'pointerup',{pointerId:42,clientX:x,clientY:y});};
  await run({THREE,scene,yard,camera,library,pickAll,drag,ops});
 }finally{abort.abort();globalThis.fetch=oldFetch;setPlantMixes([]);yard.userData.releasePlants();canvas.remove();}
}

const building = {
  id: 'house-1',
  levels: [{ id: 'L1', elevation: 1, ceiling: 9 }],
};
const wall = { id: 'wall-1', level: 'L1', from: [0, 0], to: [12, 0] };
const room = { id: 'room-1', level: 'L1', polygon: [[0, 0], [12, 0], [12, 10], [0, 10]] };
const roof = { id: 'roof-1', rect: [0, 0, 12, 10], plate: 10 };

const lamp = { id: 'import-' + 'a'.repeat(32), name: 'Wall sconce', kind: 'lamp' };
const chair = { id: 'import-' + 'b'.repeat(32), name: 'Armchair', kind: 'furniture' };
const decor = { id: 'import-' + 'c'.repeat(32), name: 'Vase', kind: 'decor' };

const wallSurface = { building, piece: wall, kind: 'wall', side: 'left', point: [4, 0, 6.5] };
const ceilingSurface = { building, piece: room, kind: 'room', surface: 'ceiling', point: [6, 5, 10] };
const floorSurface = { building, piece: room, kind: 'room', surface: 'floor', point: [6, 5, 1] };
const roofSurface = { building, piece: roof, kind: 'roof', point: [6, 0, 10] };

await test('opening_models_fit_short_walls_and_clamp_at_both_ends', () => {
  for (const length of [.3, .5, 1.5, 2, 6]) for (const kind of ['door', 'window']) {
    for (const x of [-1, length / 2, length + 1]) {
      const surface = {...wallSurface, piece: {...wall, to: [length, 0]}, point: [x, 0, 1]};
      const item = {id: 'import-' + 'd'.repeat(32), kind};
      if (length < .5) { assert.throws(() => itemOperation(surface, item), /at least 0.5/); continue; }
      const op = itemOperation(surface, item), width = Math.min(kind === 'door' ? 3 : 4, length);
      assert.equal(op.width, width);
      assert.equal(op.at, Math.max(width / 2, Math.min(length - width / 2, x)));
    }
  }
});

await test('bundled_sconce_drop_uses_manifest_kind',()=>{
 const manifest=JSON.parse(readFileSync(new URL(file('twin_library/manifest.json')),'utf8'));
 const entry=manifest.house_sconce;
 for(const surface of [wallSurface,{kind:'ground',building,point:[2,3,0]}]) {
  const operation=itemOperation(surface,{id:'house_sconce',name:entry.name,kind:entry.object_kind});
  assert.equal(operation.object_kind,'lamp');assert.equal(operation.asset,'house_sconce');
 }
});

await test('lamp_drop_on_wall_makes_hosted_add_item', () => {
  const op = itemOperation(wallSurface, lamp, [20, 20]);
  assert.deepEqual(op, {
    op: 'add_item',
    building: 'house-1',
    asset: lamp.id,
    object_kind: 'lamp',
    host: { wall: 'wall-1', side: 'left', at: 4, z: 5.5 },
  });
});

await test('lamp_drop_on_ceiling_makes_hosted_add_item', () => {
  const op = itemOperation(ceilingSurface, lamp, [20, 20]);
  assert.deepEqual(op, {
    op: 'add_item',
    building: 'house-1',
    asset: lamp.id,
    object_kind: 'lamp',
    host: { ceiling: 'room-1', u: 0.5, v: 0.5 },
  });
});

await test('lamp_drop_on_floor_and_ground_unchanged', () => {
  const floorOp = itemOperation(floorSurface, lamp, [20, 20]);
  assert.deepEqual(floorOp, {
    op: 'add_item',
    building: 'house-1',
    asset: lamp.id,
    object_kind: 'lamp',
    host: { floor: 'room-1', u: 0.5, v: 0.5 },
  });
  const groundOp = itemOperation(null, lamp, [22, 33]);
  assert.deepEqual(groundOp, {
    op: 'add_site_item',
    list: 'furniture',
    asset: lamp.id,
    object_kind: 'lamp',
    at: [22, 33],
  });
});

await test('lamp_drop_on_roof_refused', () => {
  assert.throws(() => itemOperation(roofSurface, lamp, [20, 20]), /^Error: Drop this lamp onto a floor, wall, fireplace, built-in, porch part or the ground\.$/);
});

await test('non_lamp_import_accepts_wall_and_refuses_ceiling', () => {
  for (const item of [chair, decor]) {
    const mounted = itemOperation(wallSurface, item, [20, 20]);
    assert.deepEqual(mounted.host, {wall:wall.id,side:'left',at:4,z:5.5});
    assert.equal(mounted.object_kind,item.kind);
    assert.throws(() => itemOperation(ceilingSurface, item, [20, 20]), /^Error: Drop this model onto a floor, wall, fireplace, built-in, porch part or the ground\.$/);
    const floorOp = itemOperation(floorSurface, item, [20, 20]);
    assert.equal(floorOp.op, 'add_item');
    assert.equal(floorOp.host.floor, 'room-1');
  }
});

await test('mix_drop_requires_bed_and_keeps_seed',()=>{
 const mix={id:'mix-demo',kind:'mix',name:'Border'};
 const plan={site:{beds:[{id:'bed',plants:{seed:4}}]}};
 const hits=[{kind:'beds',id:'bed',distance:10}];
 assert.equal(mixDropOperation(plan,hits,{kind:'bed',pieceId:'bed',distance:9},mix).plants.seed,4,'generated plant above its own bed accepts the drop');
 assert.equal(mixDropOperation(plan,hits,{kind:'roof',pieceId:'roof',distance:8},mix),null);
 assert.equal(mixDropOperation(plan,[],null,mix),null);
 assert.equal(mixDropOperation(plan,hits,null,mix).id,'bed');
 assert.equal(mixDropOperation(plan,[{kind:'planting',id:'tree',distance:5},...hits],null,mix),null);
 assert.equal(mixDropOperation(plan,[{kind:'furniture',id:'chair',distance:5},...hits],null,mix),null);
 assert.equal(mixDropOperation(plan,hits,{kind:'water',pieceId:'pool',distance:5},mix),null);
 assert.equal(mixDropOperation(plan,[],{kind:'bed',pieceId:'bed',distance:9},mix).id,'bed');
 assert.deepEqual(itemOperation({kind:'beds',piece:{id:'bed',plants:{seed:17}}},mix),{op:'set_bed_plants',list:'beds',id:'bed',plants:{mix:'mix-demo',seed:17}});
 assert.equal(itemOperation({kind:'beds',piece:{id:'bed'}},mix).plants.seed,1);
 for(const surface of [null,floorSurface,wallSurface,roofSurface])assert.throws(()=>itemOperation(surface,mix,[2,3]),/Drop a mix onto a bed\./);
});
await test('mounted_dock_tiles_drop_on_bed_and_elsewhere',async()=>{
 const THREE=await import('three'),{createLibrary}=await import(file('static/twin/editor/library.js')),{setPlantMixes}=await import(file('static/twin/plant_mixes.js'));
 setPlantMixes([{id:'mix-live',name:'Border',rows:[]},{id:'mix-archived',name:'Old',archived:true,rows:[]}]);
 const panel=document.getElementById('library-panel'),grid=document.getElementById('library-entries');panel.append(grid,document.getElementById('library-actions'),document.getElementById('library-search'));
 const canvas=document.createElement('canvas');document.getElementById('editor-scene').append(canvas);document.elementFromPoint=()=>canvas;
 const camera=new THREE.PerspectiveCamera(45,1440/900,.01,1000);camera.position.set(0,10,0);camera.lookAt(0,0,0);camera.updateMatrixWorld();
 const plan={buildings:[],site:{beds:[{id:'bed-live',polygon:[[-5,-5],[5,-5],[5,5],[-5,5]],plants:{seed:11}}]}};
 const scene=new THREE.Scene();
 const {buildYard}=await import(file('static/twin/twin_yard.js'));
 const yard=(await buildYard(plan,{materials:{}},'high',{viewing:false})).group;yard.scale.setScalar(.3048);scene.add(yard);scene.updateMatrixWorld(true);
 let pickCalls=0;
 // The view's picker owns buildings/water; bed meshes need the drop's own raycast.
 const pickAll=(x,y,options)=>{pickCalls++;return scenePicks(THREE,scene,camera,canvas,x,y,options);};
 const view={scene,renderer3:{domElement:canvas},camera,controls:new EventTarget(),pick:()=>null,pickAll};
 const oldFetch=globalThis.fetch;globalThis.fetch=async url=>new Response(JSON.stringify(String(url).endsWith('/materials')?{materials:[]}:{items:[],materials:[],imports:[]}));
 const abort=new AbortController(),ops=[];
 try{
 const library=createLibrary({view,kit:{},getPlan:()=>plan,tools:{selection:()=>({})},op:async o=>ops.push(o),canEdit:()=>true,signal:abort.signal});
 await library.reveal('item');
 assert.ok(grid.querySelector('[data-mix="mix-live"]'));assert.equal(grid.querySelector('[data-mix="mix-archived"]'),null);assert.ok(grid.querySelectorAll('h3').some(n=>n.textContent==='Mixes'));
 const tile=grid.querySelector('[data-mix="mix-live"]');
 const drag=async(x,y)=>{await fire(tile,'pointerdown',{button:0,pointerId:42,clientX:20,clientY:20});await fire(document,'pointerup',{pointerId:42,clientX:x,clientY:y});};
 await drag(720,450);assert.deepEqual(ops[0],{op:'set_bed_plants',list:'beds',id:'bed-live',plants:{mix:'mix-live',seed:11}});
 await drag(1400,20);assert.equal(ops.length,1);assert.equal(document.getElementById('library-status').textContent,'Drop a mix onto a bed.');
 const blocker=new THREE.Mesh(new THREE.BoxGeometry(2,.2,2),new THREE.MeshBasicMaterial());blocker.position.y=2;Object.assign(blocker.userData,{kind:'roof',pieceId:'block-roof'});scene.add(blocker);
 await drag(720,450);assert.equal(ops.length,1,'nearer roof blocks bed drop');scene.remove(blocker);blocker.geometry.dispose();blocker.material.dispose();
 plan.site.planting=[{id:'blocking-tree',preset:'Bush 1',at:[0,0],height:8,seed:1}];
 const blocked=(await buildYard(plan,{materials:{}},'high',{viewing:false})).group;blocked.scale.setScalar(.3048);scene.add(blocked);scene.updateMatrixWorld(true);
 await drag(720,450);assert.equal(ops.length,1,'nearer hand tree blocks bed drop');scene.remove(blocked);plan.site.planting=[];
 const fields=JSON.parse(readFileSync(new URL(file('static/twin/plant_mix_fields.json')),'utf8'));
 const row={id:'r-canopy',plant:{preset:'Bush 1'},...Object.fromEntries(fields.row_fields.map(f=>[f.path,structuredClone(f.default)]))};
 setPlantMixes([{id:'mix-live',name:'Border',fill:1,inset_ft:0,rows:[row]}]);
 plan.site.beds[0].plants={mix:'mix-live',seed:11,holes:[[0,0,20]],pins:[{row:row.id,at:[0,0],size:[6,6,8],rotation:0,seed:1}]};
 const canopy=(await buildYard(plan,{materials:{}},'high',{viewing:false})).group;canopy.scale.setScalar(.3048);scene.add(canopy);scene.updateMatrixWorld(true);
 camera.position.set(0,2,6);camera.lookAt(0,1.6,0);camera.updateMatrixWorld();
 const ground=library.ground({clientX:720,clientY:450});assert.ok(!ground||Math.abs(ground[1])>5,'oblique ground ray misses bed');
 const baseline=pickCalls;await fire(tile,'pointerdown',{button:0,pointerId:51,clientX:20,clientY:20});await fire(document,'pointermove',{pointerId:51,clientX:720,clientY:450});assert.equal(pickCalls,baseline,'mix pointer movement performs no picking');await fire(document,'pointercancel',{pointerId:51});
 await drag(720,450);assert.equal(ops.length,2,'generated canopy resolves to its bed');assert.equal(ops.at(-1).id,'bed-live');
 }finally{abort.abort();globalThis.fetch=oldFetch;setPlantMixes([]);}
});
await test('real_spa_water_in_front_of_bed_refuses_mix_drop',async()=>{
 const polygon=[[-5,-5],[5,-5],[5,5],[-5,5]];
 // The raised spa sits before the bed; the pool itself is beside the ray.
 const plan={buildings:[],site:{beds:[{id:'bed-water',polygon}],pool:{id:'pool-water',polygon:[[5,-12],[15,-12],[15,-6],[5,-6]],features:[{id:'spa-water',kind:'spa',polygon:[[-5,-12],[5,-12],[5,-6],[-5,-6]],mode:'raised',raise_in:36}]}}};
 await mountedMixDrop(plan,async({yard,camera,pickAll,drag,ops})=>{
  camera.position.set(0,2,6);camera.lookAt(0,0,0);camera.updateMatrixWorld();
  assert.ok(yard.userData.waterSurfaces.some(o=>o.userData.kind==='spa'&&o.userData.part==='water'));
  assert.equal(pickAll(720,450).some(h=>h.part==='water'),false);
  assert.equal(pickAll(720,450,{water:true})[0].part,'water');
  await drag();assert.equal(ops.length,0,'water blocks the bed behind it');
  assert.equal(document.getElementById('library-status').textContent,'Drop a mix onto a bed.');
 });
});
await test('raised_merged_bed_fill_accepts_oblique_mix_drop',async()=>{
 const plan={buildings:[],site:{beds:[{id:'other-bed',polygon:[[10,-5],[20,-5],[20,5],[10,5]],elevation:4},{id:'raised-bed',polygon:[[-5,-5],[5,-5],[5,5],[-5,5]],elevation:4}]}};
 await mountedMixDrop(plan,async({yard,camera,library,drag,ops})=>{
  const fill=yard.children.find(o=>o.userData.snapRanges?.some(r=>r.kind==='bed'&&r.pieceId==='raised-bed'));
  assert.ok(fill,'real buildYard merges the bed fill');
  assert.ok(fill.userData.snapRanges.find(r=>r.pieceId==='raised-bed').start>0,'target bed is a later triangle range');
  camera.position.set(0,2,6);camera.lookAt(0,4.12*.3048,0);camera.updateMatrixWorld();
  const ground=library.ground({clientX:720,clientY:450});assert.ok(!ground||Math.abs(ground[1])>5,'ground ray misses raised bed');
  await drag();assert.equal(ops.length,1,'visible raised fill resolves to its bed');assert.equal(ops[0].id,'raised-bed');
  fill.geometry.userData.snapRanges=fill.userData.snapRanges;delete fill.userData.snapRanges;
  await drag();assert.equal(ops.length,2,'geometry metadata also resolves merged fill');assert.equal(ops[1].id,'raised-bed');
  fill.visible=false;await drag();assert.equal(ops.length,2,'hidden fill cannot receive the drop');fill.visible=true;
  const {PICK_LAYER}=await import(file('static/twin/twin_generator.js'));
  fill.layers.enable(PICK_LAYER);await drag();assert.equal(ops.length,2,'selection proxies cannot receive the drop');
 });
});
await test('empty_merged_bed_over_hardscape_or_yard_room_accepts_mix_drop',async()=>{
 for(const kind of ['hardscape','yard_rooms']){
  // Drop at x=0, y=0, inside the bed and on the yard-room boundary.
  const bed={id:'empty-bed',polygon:[[-5,-5],[5,-5],[5,5],[-5,5]]};
  const overlap={id:'behind-bed',kind:'patio',polygon:[[-8,0],[8,0],[8,8],[-8,8]]};
  const plan={buildings:[],site:{beds:[bed],[kind]:[overlap]}};
  await mountedMixDrop(plan,async({drag,ops})=>{
   await drag();assert.equal(ops.length,1,kind+' underneath does not steal bed drop');assert.equal(ops[0].id,bed.id);
  });
 }
});
await test('fireplace_drop_clamps_models_and_rejects_other_kinds',async()=>{
 const fp={id:'fire:0',host:{wall:wall.id,side:'left'},at:6,width_ft:6,depth_ft:2};
 const b={...building,walls:[wall],fireplaces:[fp]},s={building:b,piece:fp,kind:'fireplace',point:[20,2,7]};
 for(const item of [lamp,chair,decor,{id:'box',kind:'furniture'},{id:'import-other',kind:'other'}]){
  const op=itemOperation(s,item);assert.equal(op.op,'add_item');assert.deepEqual(op.host,{fireplace:fp.id,at:3,z:6});
 }
 for(const [height,z] of [[-5,0],[30,9]]) {
  const op=itemOperation({...s,point:[6,2,height]},chair);assert.equal(op.host.z,z);
 }
 const {fireplaceSurface}=await import(file('static/twin/editor/library.js'));
 for(const [height,z] of [[-5,1],[30,10]])assert.equal(fireplaceSurface(b,fp,[6,2,height]).point[2],z);
 for(const kind of ['door','window','plant','mix'])assert.throws(()=>itemOperation(s,{id:'import-test',kind},[20,20]));
});
await test('mounted_library_projects_every_fireplace_body_hit_to_the_face',async()=>{
 const THREE=await import('three'),{createLibrary}=await import(file('static/twin/editor/library.js'));
 const fp={id:'fire:0',host:{wall:wall.id,side:'left'},at:6,depth_ft:2};
 const b={...building,walls:[{...wall,thickness:.5}],rooms:[room],fireplaces:[fp]},plan={buildings:[b],site:{}};
 const canvas=document.createElement('canvas');document.body.append(canvas);
 const camera=new THREE.PerspectiveCamera();camera.updateMatrixWorld();let hit;
 const view={scene:new THREE.Scene(),renderer3:{domElement:canvas},camera,controls:new EventTarget(),pick:()=>hit};
 const abort=new AbortController();
 const lib=createLibrary({view,kit:{},getPlan:()=>plan,tools:{selection:()=>({})},op:async()=>{},canEdit:()=>true,signal:abort.signal});
 try{
  for(const y of [0,1,3]){
   hit={kind:'room_fireplace',pieceId:fp.id,buildingId:b.id,point:[7*.3048,7*.3048,-y*.3048]};
   const s=lib.surfaceAt({clientX:20,clientY:20},{modelParts:false});
   assert.equal(s.kind,'fireplace');assert.ok(Math.abs(s.point[0]-7)<1e-6);assert.ok(Math.abs(s.point[1]-2.25)<1e-6);assert.ok(Math.abs(s.point[2]-7)<1e-6);
   assert.match(s.label,/fireplace$/);
  }
 }finally{abort.abort();canvas.remove();}
});
finish();
"""


if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(output)
    if code:
        raise SystemExit(code)
