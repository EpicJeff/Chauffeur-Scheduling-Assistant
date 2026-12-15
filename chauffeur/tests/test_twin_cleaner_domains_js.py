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
  '$& if(assetId===\'test-single-mobile\'){globalThis.lateMobile=onLate;return new THREE.Mesh(new THREE.BoxGeometry(.3,.1,.3),new THREE.MeshStandardMaterial());}')};
 return result;
}});
const T=await import('three');
""")
DRIVER = PREFIX + r"""
const {buildStructurePatch}=await import(file('static/twin/twin_generator.js'));
const {structurePatch}=await import(file('static/twin/structure_patch.js'));
const {installOpeningPatch}=await import(file('static/twin/opening_patch.js'));
const cleanerPlan=(asset='builtin-robot-vacuum')=>{
 const p=fixture();p.buildings[0].items=[{id:'robot',object_kind:'robot_vacuum',asset,host:{floor:'room',u:.3,v:.3},state:'settled'}];return p;
};
await test('viewing_item_patch_preserves_cleaner_domain_and_mesh_taps',async()=>{
 const p=cleanerPlan(),old=await build(p,{viewing:true}),entry=old.buildings.get('a');
 assert.equal(old.pickObjects.has('a:robot'),false,'no static mobile pick');
 assert.ok(entry.domains.cleaners.includes(old.pieceBounds.get('a:robot').group));
 const next=structuredClone(p);next.buildings[0].items[0].rotation=55;
 const scope=structurePatch(p.buildings[0],next.buildings[0]);assert.equal(scope.fallback,null);
 const patch=buildStructurePatch(next,next.buildings[0],scope,kit,'low',{viewing:true});await patch.ready;
 const replacement=patch.pieces.get('a:robot')[0];
 installOpeningPatch(entry.model,patch,new Set([...scope.owners].map(id=>'a:'+id)),{domains:entry.domains});
 disposeObject(patch.root,{keepMaterials:new Set(entry.model.materials.values())});
 let present=false;old.root.traverse(o=>{if(o===replacement)present=true;});assert.equal(present,true);
 assert.equal(old.pickObjects.has('a:robot'),false);
});
await test('building_reuse_retains_mobile_domain',async()=>{
 const p=cleanerPlan(),old=await build(p,{viewing:true}),group=old.buildings.get('a').domains.cleaners[0];
 const next=await build(p,{viewing:true,previous:old});next.adoptBuildings();
 assert.ok(next.buildingsReused.includes('a'));assert.equal(group.parent,next.groups.cleaners);
});
await test('late_single_mesh_swap_keeps_the_cleaner_domain_attached',async()=>{
 const p=cleanerPlan('test-single-mobile'),model=await build(p,{viewing:true}),entry=model.buildings.get('a');
 const group=entry.domains.cleaners[0],parent=group.parent;
 const source=new T.Mesh(new T.BoxGeometry(.4,.1,.4),new T.MeshStandardMaterial());
 assert.ok(model.pieces.get('a:robot').some(o=>o.parent===group),'initial asset is a direct single mesh');
 assert.equal(typeof globalThis.lateMobile,'function');globalThis.lateMobile(source);
 assert.equal(group.parent,parent);assert.ok(group.children.length);
 let present=false;model.root.traverse(o=>{if(o.userData.pieceId==='robot'&&!o.userData.pickProxy)present=true;});assert.equal(present,true);
 assert.equal(model.pickObjects.has('a:robot'),false);
});
finish();
"""
if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=240)
    print(out)
    sys.exit(code or 0)
