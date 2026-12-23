"""Mobile cleaner domains survive patches, reuse and single-mesh asset upgrades."""
from pathlib import Path
import sys
from twin_editor_dom import run_node
from test_twin_building_reuse_js import DRIVER as BUILDING

ROOT = Path(__file__).resolve().parents[1]
PREFIX = BUILDING.split('await test(', 1)[0]
# Double only the asset delivery: both initial and late calls run the real draw path.
PREFIX = PREFIX.replace("const T=await import('three');", r"""
registerHooks({load(url,ctx,next){
 const result=next(url,ctx);
 if(url.endsWith('/twin_library.js'))return {...result,source:String(result.source).replace(
  /export async function loadModel\([^\n]+\) \{/,
  '$& if(assetId===\'test-single-mobile\' || assetId===\'test-nested-mobile\'){globalThis.lateMobile=onLate;const mesh=new THREE.Mesh(new THREE.BoxGeometry(.3,.1,.3),new THREE.MeshStandardMaterial());if(assetId===\'test-single-mobile\')return mesh;const outer=new THREE.Group(),scene=new THREE.Group();scene.add(mesh,mesh.clone());outer.add(scene);return outer;}')};
 return result;
}});
const T=await import('three');
""")
DRIVER = PREFIX + r"""
async function build(plan=fixture(),opts={}){const twin=buildTwin(plan,kit,'low',opts);await twin.ready;return twin;}
// The real loader answers once, on time or late, and a drawn model leaves the waiting list. The late swaps below
// answer twice, to exchange a wrapper that is already drawn, so they put the robot back on the list.
async function buildAwaited(plan){
 const twin=buildTwin(plan,kit,'low',{viewing:true}),waiting=twin.buildings.get('a').model.pendingItems,pending=waiting.get('a:robot');assert.ok(pending);
 await twin.ready;assert.equal(waiting.size,0);waiting.set('a:robot',pending);return twin;
}
const {buildStructurePatch,FT}=await import(file('static/twin/twin_generator.js'));
const {hostPoint}=await import(file('static/twin/twin_hosts.js'));
const {structurePatch}=await import(file('static/twin/structure_patch.js'));
const {installOpeningPatch}=await import(file('static/twin/opening_patch.js'));
const cleanerPlan=(asset='builtin-robot-vacuum')=>{
 const p=fixture();p.buildings[0].items=[{id:'robot',object_kind:'robot_vacuum',asset,host:{floor:'room',u:.3,v:.3},state:'settled'}];return p;
};
for(const asset of ['builtin-robot-vacuum','builtin-robot-mop','test-nested-mobile'])await test('viewing_item_patch_preserves_cleaner_domain_and_mesh_taps_'+asset,async()=>{
 const p=cleanerPlan(asset),old=await build(p,{viewing:true}),entry=old.buildings.get('a');
 assert.equal(old.pickObjects.has('a:robot'),false,'no static mobile pick');
 assert.ok(entry.domains.cleaners.includes(old.pieceBounds.get('a:robot').group));
 const next=structuredClone(p);next.buildings[0].items[0].rotation=55;
 const scope=structurePatch(p.buildings[0],next.buildings[0]);assert.equal(scope.fallback,null);
 const patch=buildStructurePatch(next,next.buildings[0],scope,kit,'low',{viewing:true});await patch.ready;
 const replacement=patch.pieces.get('a:robot')[0];
 const at=hostPoint(next.buildings[0],next.buildings[0].items[0].host),expected=[at[0],at[2],-at[1]];
 installOpeningPatch(entry.model,patch,new Set([...scope.owners].map(id=>'a:'+id)),{domains:entry.domains});
 disposeObject(patch.root,{keepMaterials:new Set(entry.model.materials.values())});
 let present=false;old.root.traverse(o=>{if(o===replacement)present=true;});assert.equal(present,true);
 const children=entry.domains.cleaners[0].children;assert.equal(children.length,1,'one retained robot wrapper');
 const robot=children[0];assert.equal(robot.userData.twinRobot,true);assert.ok(robot.getObjectById(replacement.id));
 assert.ok(Math.abs(robot.rotation.y-55*Math.PI/180)<1e-9);assert.ok(Math.abs(robot.scale.x-1/FT)<1e-9);
 assert.deepEqual(robot.position.toArray(),expected);assert.notDeepEqual(robot.position.toArray(),[0,0,0]);
 assert.ok(!replacement.userData.disposed);assert.deepEqual(entry.model.pieces.get('a:robot'),patch.pieces.get('a:robot'));
 assert.equal(old.pickObjects.has('a:robot'),false);
});
for(const [kind,asset] of [['cleaner_dock','builtin-cleaner-dock'],['mower','builtin-mower']])await test('viewing_item_patch_preserves_'+kind+'_wrapper',async()=>{
 const p=cleanerPlan();p.buildings[0].items.push({id:'dock',object_kind:kind,asset,host:{floor:'room',u:.6,v:.4},state:'settled'});
 p.buildings[0].items[0].dock='dock';
 const old=await build(p,{viewing:true}),entry=old.buildings.get('a'),group=old.pieceBounds.get('a:dock').group;
 const oldRoot=group.children.find(o=>o.userData.pieceId==='dock'&&o.userData.twinRobot);
 assert.ok(oldRoot?.isGroup);
 const next=structuredClone(p);next.buildings[0].items[1].rotation=55;
 const scope=structurePatch(p.buildings[0],next.buildings[0]);assert.equal(scope.fallback,null);
 const patch=buildStructurePatch(next,next.buildings[0],scope,kit,'low',{viewing:true});await patch.ready;
 const meshes=patch.pieces.get('a:dock'),replacement=meshes[0],at=hostPoint(next.buildings[0],next.buildings[0].items[1].host),expected=[at[0],at[2],-at[1]];
 installOpeningPatch(entry.model,patch,new Set([...scope.owners].map(id=>'a:'+id)),{domains:entry.domains});
 disposeObject(patch.root,{keepMaterials:new Set(entry.model.materials.values())});
 const roots=group.children.filter(o=>o.userData.pieceId==='dock'&&!o.layers.isEnabled(31));
 assert.equal(roots.length,1);const dock=roots[0];assert.equal(dock.userData.twinRobot,true);
 assert.equal(oldRoot.parent===null,true,'old wrapper is detached');oldRoot.traverse(o=>assert.equal(o.userData.disposed,true));assert.ok(dock.getObjectById(replacement.id));
 assert.ok(Math.abs(dock.rotation.y-55*Math.PI/180)<1e-9);assert.ok(Math.abs(dock.scale.x-1/FT)<1e-9);
 assert.deepEqual(dock.position.toArray(),expected);assert.notDeepEqual(dock.position.toArray(),[0,0,0]);assert.ok(!replacement.userData.disposed);
 assert.deepEqual(entry.model.pieces.get('a:dock'),meshes,'only live replacement meshes are indexed');
});
await test('building_reuse_retains_mobile_domain',async()=>{
 const p=cleanerPlan(),old=await build(p,{viewing:true}),group=old.buildings.get('a').domains.cleaners[0];
 const next=await build(p,{viewing:true,previous:old});next.adoptBuildings();
 assert.ok(next.buildingsReused.includes('a'));assert.equal(group.parent,next.groups.cleaners);
});
await test('late_single_mesh_swap_keeps_the_cleaner_domain_attached',async()=>{
 const p=cleanerPlan('test-single-mobile'),model=await buildAwaited(p),entry=model.buildings.get('a');
 const group=entry.domains.cleaners[0],parent=group.parent;
 const source=new T.Mesh(new T.BoxGeometry(.4,.1,.4),new T.MeshStandardMaterial());
 assert.ok(model.pieces.get('a:robot').some(o=>o.parent===group),'initial asset is a direct single mesh');
 assert.equal(typeof globalThis.lateMobile,'function');globalThis.lateMobile(source);
 assert.equal(group.parent,parent);assert.ok(group.children.length);
 let present=false;model.root.traverse(o=>{if(o.userData.pieceId==='robot'&&!o.userData.pickProxy)present=true;});assert.equal(present,true);
 assert.equal(model.pickObjects.has('a:robot'),false);
});
await test('late_nested_mesh_swap_removes_all_empty_wrappers',async()=>{
 const p=cleanerPlan('test-nested-mobile'),model=await buildAwaited(p),entry=model.buildings.get('a');
 const group=entry.domains.cleaners[0],parent=group.parent,oldRoot=group.children[0];
 assert.equal(oldRoot.children[0].children.length,2,'outer wrapper -> scene -> meshes');
 const source=new T.Group();source.add(new T.Mesh(new T.BoxGeometry(.4,.1,.4),new T.MeshStandardMaterial()));
 globalThis.lateMobile(source);
 assert.equal(group.parent,parent);assert.equal(group.children.length,1);const robot=group.children[0];
 assert.equal(oldRoot.parent===null,true,'old wrapper is detached');assert.equal(robot.userData.twinRobot,true);
 assert.equal(robot.children[0].geometry,source.children[0].geometry);
 assert.ok(model.pieces.get('a:robot').every(o=>robot.getObjectById(o.id)));
});
finish();
"""
if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=240)
    print(out)
    sys.exit(code or 0)
