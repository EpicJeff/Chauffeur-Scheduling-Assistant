"""Procedural door geometry and real generator/material integration."""
import sys
from test_twin_untouched_house_js import COMMON, ROOT, run_node

DRIVER = COMMON.replace('const G=await import', r"""
// Observe each primitive before merging/disposal; assertions still run the real builder.
registerHooks({load(url,ctx,next){const result=next(url,ctx);
 if(url===file('static/twin/door_leaf.js'))return {...result,source:String(result.source).replace(
  'const geometry = mergeGeometries(geometries);',
  'globalThis.captureDoorParts?.(part, geometries); const geometry = mergeGeometries(geometries);')};
 return result;
}});
const G=await import""") + r"""
const D=await import(file('static/twin/door_leaf.js'));
const styles=['six_panel','two_panel','three_panel','four_panel','five_panel','flush','full_lite','half_lite','fifteen_lite','louvered'];
const glazed=s=>['full_lite','half_lite','fifteen_lite'].includes(s);
const material=part=>new THREE.MeshStandardMaterial({name:part});
const make=(opts={})=>D.buildDoorLeaf({width:3,height:6.67,material,...opts});
await test('max_keeps_high_leaf_panels_and_hardware_for_every_style',()=>{
 const buffers=door=>door.children.map(m=>[m.userData.part,
  Object.fromEntries(Object.entries(m.geometry.attributes).map(([name,a])=>[name,Array.from(a.array)])),
  Array.from(m.geometry.index.array)]);
 for(const style of styles)for(const exterior of [true,false])for(const hingeLeft of [true,false])
  assert.deepEqual(buffers(make({style,exterior,hingeLeft,tier:'max'})),
   buffers(make({style,exterior,hingeLeft,tier:'high'})),`${style} ${exterior} ${hingeLeft}`);
});
await test('all_door_geometries_use_model_lighting_on_every_tier',()=>{
 for(const style of styles)for(const tier of ['high','medium','low'])for(const exterior of [true,false]){
  const door=make({style,tier,exterior});
  assert.ok(door.children.length);
  for(const mesh of door.children)assert.equal(mesh.geometry.userData.bakeExcluded,true,`${style} ${tier} ${exterior} ${mesh.userData.part}`);
 }
});
await test('merged_doors_leave_atlas_keep_frames_and_receive_grid_lighting',async()=>{
 const {gridLayout}=await import(file('static/twin/bake/grid_layout.js'));
 const {encodeGridChunk}=await import(file('static/twin/bake/grid_chunk.js'));
 const {mountModelLighting}=await import(file('static/twin/bake/model_lighting.js'));
 const {modelOccluderMeshes}=await import(file('static/twin/bake/model_occluder_meshes.js'));
 const keys=[];
 for(const tier of ['high','medium','low']){
  const p=fixture(),b=p.buildings[0];p.buildings=[b];
  b.openings=[{id:'single',level:'L1',wall:'L1w0',kind:'door',at:6,width:3,sill:0,head:7,door_style:'six_panel',state:'settled'},
   {id:'double',level:'L1',wall:'L1w0',kind:'door',at:16,width:6,sill:0,head:7,panels:2,door_style:'six_panel',state:'settled'}];
  const out=G.buildTwin(p,kit(),tier,{viewing:true});await out.ready;out.root.updateMatrixWorld(true);
  const doors=meshes(out).filter(o=>['door','door_hardware'].includes(o.material.name));
  assert.ok(doors.length);assert.ok(doors.every(o=>o.userData.merged));
  for(const o of doors){assert.equal(o.geometry.userData.bakeExcluded,true);assert.equal(A.atlasMesh(o),false);}
  const receivers=meshes(out).filter(A.atlasMesh);
  for(const part of ['casing'])assert.ok(receivers.some(o=>
   o.userData.snapRanges?.some(r=>['single','double'].includes(r.pieceId)&&r.part===part)),`${part} stays a receiver`);
  const frames=meshes(out).filter(o=>o.userData.snapRanges?.some(r=>
   ['single','double'].includes(r.pieceId)&&r.part==='window_frame'));
  assert.ok(frames.length);assert.ok(frames.every(o=>o.geometry.userData.bakeExcluded&&!A.atlasMesh(o)));
  assert.ok(receivers.every(o=>![].concat(o.material).some(m=>['door','door_hardware'].includes(m.name))));
  const counts=doors.map(o=>o.geometry.attributes.position.count);
  keys.push(A.buildAtlas(out.root,p,layout).key);
  assert.deepEqual(doors.map(o=>o.geometry.attributes.position.count),counts,'atlas binding preserves every door vertex');
  const occluders=modelOccluderMeshes(out.root,p,new THREE.Vector3(3,2,3),100);
  for(const id of ['single','double'])assert.ok(occluders.some(o=>
   o.userData.modelCopyId===`opening:a:${id}`&&o.userData.part==='door'),'door leaves still occlude the bake');
  const grid=gridLayout(p),lamp={device:'door-lamp',absolute:true,at:[10,2,6],range:30};
  const bytes=await encodeGridChunk({layoutHash:grid.hash,device:lamp.device,emitters:1,
   indices:Uint32Array.from({length:grid.count},(_,i)=>i),values:new Uint8Array(grid.count).fill(254)});
  const scene=new THREE.Scene();scene.add(out.root);
  const lighting=mountModelLighting({scene,plan:p,renderer3:{domElement:{parentElement:new EventTarget()}},render(){}},
   {manifest:{key:keys.at(-1),lights:{[lamp.device]:{grid:'chunk',gridLayout:grid.hash,fill:[.2]}}},layout:grid,
    fresh:[lamp.device],tints:new Map(),lights:[lamp],api:async()=>new Response(bytes)});
  await lighting.update([lamp.device]);
  for(const o of doors){const indices=o.geometry.attributes.mvBrick;
   assert.ok(indices,`${tier} ${o.material.name} accepted by model lighting`);
   assert.ok(indices.array.every(i=>i>0),`${tier} all door vertices receive grid lighting`);}
  lighting.stop();
 }
 assert.equal(new Set(keys).size,1,`door atlas keys differ: ${keys.join(', ')}`);
});
const tris=g=>g.children.reduce((n,o)=>n+(o.geometry.index?.count??o.geometry.attributes.position.count)/3,0);
const primitives=opts=>{const rows=[];globalThis.captureDoorParts=(part,gs)=>gs.forEach(g=>{
 g.computeBoundingBox();rows.push({part,type:g.type,parameters:g.parameters,box:g.boundingBox.clone(),geometry:g.clone()});
});try{make(opts);}finally{delete globalThis.captureDoorParts;}return rows;};
await test('raised_panels_have_flat_face_normals_without_extra_triangles',()=>{
 for(const style of ['six_panel','half_lite'])for(const width of [3,1.25]){
  const panels=primitives({style,width,exterior:false}).filter(o=>o.type==='BufferGeometry');
  assert.ok(panels.length,'raised fields exist');
  for(const {geometry:g} of panels){assert.equal(g.attributes.position.count,56);assert.equal(g.index.count/3,28);
   const p=g.attributes.position,n=g.attributes.normal,v=i=>new THREE.Vector3().fromBufferAttribute(p,i);
   for(let i=0;i<g.index.count;i+=3){const ids=[0,1,2].map(j=>g.index.getX(i+j));
    const geometric=v(ids[1]).sub(v(ids[0])).cross(v(ids[2]).sub(v(ids[0]))).normalize();
    for(const id of ids)assert.ok(new THREE.Vector3().fromBufferAttribute(n,id).distanceTo(geometric)<1e-4,'flat quad normal');
   }
  }
 }
});
await test('hinge_barrels_project_from_hinge_edge_and_swing_face',()=>{
 for(const exterior of [true,false])for(const hingeLeft of [true,false]){
  const barrels=primitives({hingeLeft,exterior}).filter(o=>o.type==='CylinderGeometry'&&o.parameters.radiusTop===.035);
  assert.equal(barrels.length,3);const depth=(exterior?1.75:1.375)/12;
  for(const {box} of barrels){assert.ok(Math.abs((box.min.x+box.max.x)/2-(hingeLeft?-1.5:1.5))<1e-6);
   assert.ok(Math.abs((box.min.z+box.max.z)/2-depth/2)<1e-6);assert.ok(box.max.z>depth/2+.02);}
 }
});
await test('half_lite_lower_fields_have_relief_and_narrow_leaf_fallback',()=>{
 for(const tier of ['high','medium','low'])for(const width of [3,1.25]){
  const rows=primitives({style:'half_lite',tier,width,exterior:false}),depth=1.375/12;
  const fields=rows.filter(o=>o.part==='door'&&o.box.min.y>=.75-1e-6&&o.box.max.y<3.1&&o.box.max.z<depth/2-1e-6);
  assert.equal(fields.length,tier==='low'?0:width===3?2:1);
  if(tier!=='low')assert.ok(fields.every(o=>o.type===(tier==='high'?'BufferGeometry':'BoxGeometry')));
  assert.ok(tris(make({style:'half_lite',tier,width}))<={high:700,medium:200,low:100}[tier]);
 }
});
await test('stiles_rails_and_muntins_do_not_overlap_in_volume',()=>{
 for(const style of ['six_panel','four_panel','fifteen_lite'])for(const tier of ['high','medium'])for(const width of [3,1.25]){
  const boxes=primitives({style,tier,width,exterior:false}).filter(o=>o.type==='BoxGeometry');
  for(let i=0;i<boxes.length;i++)for(let j=i+1;j<boxes.length;j++)if(boxes[i].part===boxes[j].part){
   const a=boxes[i].box,b=boxes[j].box;
   assert.ok(!['x','y','z'].every(k=>Math.min(a.max[k],b.max[k])-Math.max(a.min[k],b.min[k])>1e-6),`${style} ${tier}: overlapping boxes ${i}/${j}`);
  }
 }
});
await test('card_finite_guard_excludes_already_validated_panels',async()=>{
 const {readFileSync}=await import('node:fs');const source=readFileSync(new URL(file('static/twin/editor/cards.js')),'utf8');
 const guard=source.match(/if \(\[([^\]]+)\]\.includes\(field\) && \(!input.value.trim\(\) \|\| !Number.isFinite\(value\)\)\)/);
 assert.ok(guard);assert.ok(!guard[1].includes("'panels'"));
});
await test('leaf_hinges_table',()=>{
 for(const hinge of ['left','right'])for(let n=1;n<=4;n++){
  const expected=n===1?[hinge]:n===2?['left','right']:n===4?['left','right','left','right']:
   hinge==='left'?['left','right','left']:['right','left','right'];
  assert.deepEqual(D.leafHinges(n,hinge),expected);
 }
 assert.deepEqual(D.leafHinges(1),['left']);
});
await test('generator_leaves_meet_widths_hardware_astragals_and_cost',async()=>{
 for(const tier of ['high','medium','low'])for(const n of [1,2,3,4,7])for(const hinge of ['left','right']){
  const p=fixture(),b=p.buildings[0];p.buildings=[b];
  b.openings=[{id:'door',wall:'L1w0',kind:'door',at:10,width:6,sill:0,head:7,panels:n,hinge,swing:'out',door_style:'six_panel',state:'settled'}];
  const out=G.buildTwin(p,kit(),tier);await out.ready;
  const parts=out.pickObjects.get('a:door').userData.partObjects.map(p=>p.object);
  const bounds=o=>{o.geometry.computeBoundingBox();return o.geometry.boundingBox;};
  const frames=parts.filter(o=>o.userData.part==='window_frame');
  assert.ok(frames.length);const plane=(bounds(frames[0]).min.z+bounds(frames[0]).max.z)/2;
  assert.ok(Math.abs(plane+.25)<1e-5,'exterior frame centre plane');
  const doors=parts.filter(o=>o.userData.part==='door');
  const strips=doors.filter(o=>Math.abs(bounds(o).max.x-bounds(o).min.x-1.5/12)<1e-5);
  const leaves=doors.filter(o=>!strips.includes(o)),count=Math.min(n,4),hinges=D.leafHinges(count,hinge);
  assert.equal(leaves.length,count);assert.equal(strips.length,tier==='low'?0:Math.floor(count/2));
  leaves.sort((a,b)=>bounds(a).min.x-bounds(b).min.x);
  assert.ok(Math.abs(leaves.reduce((sum,o)=>sum+bounds(o).max.x-bounds(o).min.x,0)-(6-.16))<1e-5);
  for(let i=0;i<count;i++){
   const box=bounds(leaves[i]);assert.ok(Math.abs(box.min.x-(10-(6-.16)/2+i*(6-.16)/count))<1e-5);
   assert.ok(Math.abs((box.min.z+box.max.z)/2-plane)<1e-5,'leaf centred on frame');
  }
  for(const strip of strips){const box=bounds(strip),x=(box.min.x+box.max.x)/2;
   assert.ok(hinges.some((h,i)=>h==='left'&&hinges[i+1]==='right'&&Math.abs(x-(10-(6-.16)/2+(i+1)*(6-.16)/count))<1e-5));
   assert.ok(Math.abs(box.max.z-plane-(1.75/24+.25/12))<1e-5);assert.ok(Math.abs(box.min.z-plane+(1.75/24+.25/12))<1e-5);
   assert.ok(Math.abs(box.max.y-box.min.y-(7-.08))<1e-5);
  }
  const hardware=parts.filter(o=>o.userData.part==='door_hardware');assert.equal(hardware.length,tier==='low'?0:count);
  hardware.sort((a,b)=>bounds(a).min.x-bounds(b).min.x);
  for(let i=0;i<hardware.length;i++){
   const pos=hardware[i].geometry.attributes.position,xs=[];let front=false,back=false;
   for(let j=0;j<pos.count;j++)if(Math.abs(pos.getY(j)-(bounds(leaves[i]).min.y+3))<.15){xs.push(pos.getX(j));front ||= pos.getZ(j)>plane+1.75/24;back ||= pos.getZ(j)<plane-1.75/24;}
   assert.ok(Math.abs((bounds(hardware[i]).min.z+bounds(hardware[i]).max.z)/2-plane)<1e-5,'hardware centred on frame');
   assert.ok(bounds(hardware[i]).min.z>=-.5-2.5/12&&bounds(hardware[i]).max.z<=2.5/12,'knob wall projection');
   const centre=10-(6-.16)/2+(i+.5)*(6-.16)/count;
   assert.ok(xs.length&&xs.every(x=>hinges[i]==='left'?x>centre:x<centre));assert.ok(front&&back);
  }
  const triangles=parts.filter(o=>['door','door_hardware'].includes(o.userData.part)).reduce((sum,o)=>sum+o.geometry.index.count/3,0);
  if(hinge==='left'&&n<=4)console.log(`LEAF_TRIANGLES six_panel ${tier} ${n} ${triangles}`);
  if(n===2)assert.ok(triangles<=2*{high:700,medium:200,low:30}[tier]+100,`${tier}: ${triangles}`);
  assert.equal(b.openings[0].swing,'out');assert.equal(b.openings[0].panels,n);
 }
});
await test('explicit_nonzero_wall_offset_centres_all_door_parts',async()=>{
 const p=fixture(),b=p.buildings[0];p.buildings=[b];b.walls.find(w=>w.id==='L1w0').thickness=1;
 b.openings=[{id:'offset-door',wall:'L1w0',kind:'door',at:10,width:6,sill:0,head:7,panels:2,state:'settled'}];
 const out=G.buildTwin(p,kit(),'high');await out.ready;
 for(const {object:o} of out.pickObjects.get('a:offset-door').userData.partObjects){
  if(!['window_frame','door','door_hardware'].includes(o.userData.part))continue;
  o.geometry.computeBoundingBox();const box=o.geometry.boundingBox;
  assert.ok(Math.abs((box.min.z+box.max.z)/2+.5)<1e-5,`${o.userData.part} ignores wall offset`);
  assert.ok(box.min.z>=-1-2.5/12&&box.max.z<=2.5/12);
 }
});
assert.deepEqual(D.DOOR_STYLES,styles);
for(const style of styles)for(const tier of ['high','medium','low'])for(const width of [3,1.5]){
 await test(`geometry:${style}:${tier}:${width}`,()=>{
  const g=make({style,tier,width}),bounds=new THREE.Box3().setFromObject(g);
  assert.ok(g.isGroup);assert.ok(g.children.length<=3);
  assert.equal(new Set(g.children.map(o=>o.userData.part)).size,g.children.length);
  for(const o of g.children){assert.ok(['door','pane','door_hardware'].includes(o.userData.part));assert.equal(o.material.name,o.userData.part);
   assert.ok(o.geometry.index,'indexed geometry');assert.ok([...o.geometry.attributes.position.array].every(Number.isFinite));}
  assert.equal(g.children.some(o=>o.userData.part==='pane'),glazed(style));
  assert.equal(g.children.some(o=>o.userData.part==='door_hardware'),tier!=='low');
  assert.ok(bounds.min.x>=-width/2-(tier==='high'?.035:0)-1e-6&&bounds.max.x<=width/2+1e-6);
  assert.ok(bounds.min.y>=-1e-6&&bounds.max.y<=6.67+1e-6);
  if(tier==='high')assert.ok(tris(g)<=1200,`${style}: ${tris(g)}`);
  if(style==='six_panel')assert.ok(tris(g)<={high:700,medium:200,low:30}[tier],`${tier}: ${tris(g)}`);
  if(width===3)console.log(`TRIANGLES ${style} ${tier} ${tris(g)}`);
 });
}
await test('thickness_threshold_and_fallback',()=>{
 const a=make({tier:'low'}),b=make({tier:'low',exterior:false});
 const size=g=>new THREE.Box3().setFromObject(g).getSize(new THREE.Vector3());
 assert.ok(Math.abs(size(b).z-1.375/12)<1e-6);assert.ok(size(a).z>1.75/12);
 const pos=a.children[0].geometry.attributes.position;let threshold=false,leafDepth=0;
 for(let i=0;i<pos.count;i++)if(pos.getY(i)>.5/12+1e-6)leafDepth=Math.max(leafDepth,Math.abs(pos.getZ(i)));
 assert.ok(Math.abs(leafDepth-1.75/24)<1e-6);
 for(let i=0;i<pos.count;i++)if(Math.abs(pos.getZ(i))>1.75/24+1e-6){threshold=true;assert.ok(pos.getY(i)>=-1e-6&&pos.getY(i)<=.5/12+1e-6);}
 assert.ok(threshold);
 assert.deepEqual(make({style:'unknown'}).children.map(o=>hash(o.geometry.attributes.position)),make().children.map(o=>hash(o.geometry.attributes.position)));
});
await test('very_narrow_leaf_drops_panel_columns',()=>{
 for(const tier of ['high','medium']){const g=make({width:1.25,tier});assert.ok(tris(g)<tris(make({tier})));const b=new THREE.Box3().setFromObject(g);assert.ok(b.min.x>=-.625-(tier==='high'?.035:0)-1e-6&&b.max.x<=.625+1e-6);}
});
await test('hardware_on_free_edge_both_faces',()=>{
 for(const tier of ['high','medium'])for(const hingeLeft of [true,false]){
  const g=make({tier,hingeLeft,exterior:false}),o=g.children.find(o=>o.userData.part==='door_hardware'),p=o.geometry.attributes.position;
  // High also has barrels on the hinge edge; restrict to knob-height hardware.
  const xs=[];let front=false,back=false;
  for(let i=0;i<p.count;i++)if(Math.abs(p.getY(i)-3)<.15){xs.push(p.getX(i));front ||= p.getZ(i)>1.375/24;back ||= p.getZ(i)<-1.375/24;}
  assert.ok(xs.length);assert.ok(xs.every(x=>hingeLeft?x>0:x<0));assert.ok(front&&back);
 }
});
await test('glass_has_open_sightline_both_directions_even_on_low',()=>{
 for(const style of styles.filter(glazed))for(const tier of ['high','medium','low']){
  const g=make({style,tier});g.updateMatrixWorld(true);
  const pane=g.children.find(o=>o.userData.part==='pane');pane.geometry.computeBoundingBox();
  const centre=pane.geometry.boundingBox.getCenter(new THREE.Vector3());
  // Offset off the fifteen-lite centre muntin.
  centre.x=.13;centre.y+=.13;
  for(const side of [-1,1]){const ray=new THREE.Raycaster(new THREE.Vector3(centre.x,centre.y,side*2),new THREE.Vector3(0,0,-side));
   assert.equal(ray.intersectObject(g).filter(h=>h.object.userData.part==='door').length,0);}
 }
});
await test('generator_parts_materials_legacy_and_reuse',async()=>{
 const p=fixture(),o=p.buildings[0].openings.find(o=>o.id==='door');delete o.glass;
 const buildHigh=async(p,previous)=>{const out=G.buildTwin(p,kit(),'high',{previous});await out.ready;return out;};
 const doorParts=out=>out.pickObjects.get('a:door')?.userData.partObjects?.map(p=>p.object)||[];
 const out=await buildHigh(p);assert.ok(doorParts(out).some(o=>o.userData.part==='door'));
 const hardware=doorParts(out).filter(o=>o.userData.part==='door_hardware');assert.ok(hardware.length);
 for(const h of hardware){assert.equal(h.material.transparent,false);assert.equal(h.material.metalness,1);assert.equal(h.material.roughness,.35);assert.equal(h.material.color.getHexString(),'b8b6b0');}
 o.glass='half';const legacy=await buildHigh(p);assert.ok(doorParts(legacy).some(o=>o.userData.part==='pane'));
 o.door_style='flush';const changed=await buildHigh(p,legacy);assert.deepEqual(changed.buildingsRebuilt,['a']);assert.deepEqual(changed.buildingsReused,['b']);
 assert.ok(!doorParts(changed).some(o=>o.userData.part==='pane'));
 o.materials={door_hardware:{id:'choice'}};const custom=await buildHigh(p);assert.ok(doorParts(custom).some(o=>o.userData.part==='door_hardware'&&o.material.userData.materialId==='choice'));
 const {materialLines}=await import(file('static/twin/editor/library.js'));
 for(const style of styles){o.door_style=style;const rows=materialLines({kind:'opening',piece:o,building:p.buildings[0]},p,kit());assert.ok(rows.some(r=>r.target.part==='door_hardware'&&r.label==='Hardware'));assert.equal(rows.some(r=>r.target.part==='pane'),glazed(style));}
});
await test('hardware_defaults_share_material_and_invalidate_reuse',async()=>{
 const p=fixture(),b=p.buildings[0],k=kit();
 const hardware=out=>out.pickObjects.get('a:door').userData.partObjects.map(p=>p.object).filter(o=>o.userData.part==='door_hardware');
 const generate=async(previous)=>{const out=G.buildTwin(p,k,'high',{previous});await out.ready;return out;};
 const old=await generate();assert.ok(hardware(old).length);assert.equal(new Set(hardware(old).map(o=>o.material)).size,1);
 p.materials.door_hardware={id:'choice'};const house=await generate(old);assert.deepEqual(house.buildingsRebuilt,['a','b']);
 assert.ok(hardware(house).every(o=>o.material.userData.materialId==='choice'));
 b.levels[0].materials={door_hardware:{id:'blend'}};const level=await generate(house);assert.deepEqual(level.buildingsRebuilt,['a']);
 assert.ok(hardware(level).every(o=>o.material.userData.materialId==='blend'));
 b.openings.find(o=>o.id==='door').materials={door_hardware:{id:'choice'}};
 assert.ok(hardware(await generate()).every(o=>o.material.userData.materialId==='choice'));
});
finish();
"""

if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=180)
    print(output)
    sys.exit(code or 0)
