"""Procedural door geometry and real generator/material integration."""
import sys
from test_twin_untouched_house_js import COMMON, ROOT, run_node

DRIVER = COMMON + r"""
const D=await import(file('static/twin/door_leaf.js'));
const styles=['six_panel','two_panel','three_panel','four_panel','five_panel','flush','full_lite','half_lite','fifteen_lite','louvered'];
const glazed=s=>['full_lite','half_lite','fifteen_lite'].includes(s);
const material=part=>new THREE.MeshStandardMaterial({name:part});
const make=(opts={})=>D.buildDoorLeaf({width:3,height:6.67,material,...opts});
const tris=g=>g.children.reduce((n,o)=>n+(o.geometry.index?.count??o.geometry.attributes.position.count)/3,0);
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
  const doors=parts.filter(o=>o.userData.part==='door');
  const strips=doors.filter(o=>Math.abs(bounds(o).max.x-bounds(o).min.x-1.5/12)<1e-5);
  const leaves=doors.filter(o=>!strips.includes(o)),count=Math.min(n,4),hinges=D.leafHinges(count,hinge);
  assert.equal(leaves.length,count);assert.equal(strips.length,tier==='low'?0:Math.floor(count/2));
  leaves.sort((a,b)=>bounds(a).min.x-bounds(b).min.x);
  assert.ok(Math.abs(leaves.reduce((sum,o)=>sum+bounds(o).max.x-bounds(o).min.x,0)-(6-.16))<1e-5);
  for(let i=0;i<count;i++){
   const box=bounds(leaves[i]);assert.ok(Math.abs(box.min.x-(10-(6-.16)/2+i*(6-.16)/count))<1e-5);
   assert.ok(Math.abs((box.min.z+box.max.z)/2)<1e-5,'closed and centred');
  }
  for(const strip of strips){const box=bounds(strip),x=(box.min.x+box.max.x)/2;
   assert.ok(hinges.some((h,i)=>h==='left'&&hinges[i+1]==='right'&&Math.abs(x-(10-(6-.16)/2+(i+1)*(6-.16)/count))<1e-5));
   assert.ok(Math.abs(box.max.z-(1.75/24+.25/12))<1e-5);assert.ok(Math.abs(box.min.z+(1.75/24+.25/12))<1e-5);
   assert.ok(Math.abs(box.max.y-box.min.y-(7-.08))<1e-5);
  }
  const hardware=parts.filter(o=>o.userData.part==='door_hardware');assert.equal(hardware.length,tier==='low'?0:count);
  hardware.sort((a,b)=>bounds(a).min.x-bounds(b).min.x);
  for(let i=0;i<hardware.length;i++){
   const pos=hardware[i].geometry.attributes.position,xs=[];let front=false,back=false;
   for(let j=0;j<pos.count;j++)if(Math.abs(pos.getY(j)-(bounds(leaves[i]).min.y+3))<.15){xs.push(pos.getX(j));front ||= pos.getZ(j)>1.75/24;back ||= pos.getZ(j)<-1.75/24;}
   const centre=10-(6-.16)/2+(i+.5)*(6-.16)/count;
   assert.ok(xs.length&&xs.every(x=>hinges[i]==='left'?x>centre:x<centre));assert.ok(front&&back);
  }
  const triangles=parts.filter(o=>['door','door_hardware'].includes(o.userData.part)).reduce((sum,o)=>sum+o.geometry.index.count/3,0);
  if(hinge==='left'&&n<=4)console.log(`LEAF_TRIANGLES six_panel ${tier} ${n} ${triangles}`);
  if(n===2)assert.ok(triangles<=2*{high:700,medium:200,low:30}[tier]+100,`${tier}: ${triangles}`);
  assert.equal(b.openings[0].swing,'out');assert.equal(b.openings[0].panels,n);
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
  assert.ok(bounds.min.x>=-width/2-1e-6&&bounds.max.x<=width/2+1e-6);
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
 for(const tier of ['high','medium']){const g=make({width:1.25,tier});assert.ok(tris(g)<tris(make({tier})));const b=new THREE.Box3().setFromObject(g);assert.ok(b.min.x>=-.625-1e-6&&b.max.x<=.625+1e-6);}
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
