"""Every local operation, including the kept gesture path, against a cold build."""
from pathlib import Path
import json
import re
import sys
import time
from twin_test_pool import PRIORITY, run_cases
from twin_editor_dom import run_node
from test_twin_scene_parity_js import PREFIX

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRIORITY + PREFIX + r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {fingerprintScene,PARITY_PROVEN,planContentKey}=await import(file('static/twin/scene_parity.js'));
const {yardKey}=await import(file('static/twin/twin_yard.js'));
// Furnishings must have real, asymmetric geometry: missing assets cannot prove a transform.
const {GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js');
kit.manifest['test-chair']={model:'model.gltf',files:{'model.gltf':true}};
window.location={href:'http://test/house/twin'};globalThis.fetch=async()=>({ok:false,status:404});
GLTFLoader.prototype.loadAsync=async()=>({scene:new T.Group().add(new T.Mesh(new T.BoxGeometry(1,2,3),new T.MeshStandardMaterial({name:'chair'})))});
function corpusFixture(){
 const p=fixture(),b=p.buildings[0];
 b.joints=square(0,0).map((at,i)=>({id:'j'+i,level:'L1',at}));
 b.walls.forEach((w,i)=>w.joints=['j'+i,'j'+((i+1)%4)]);
 b.rooms[0].joints=b.joints.map(j=>j.id);
 b.levels[0].footprint=b.rooms[0].joints;
 b.levels.push({id:'L2',name:'Upper',elevation:9,ceiling:8,outline:square(0,0)});
 b.rooms.push({id:'upper',level:'L2',polygon:square(0,0),state:'settled'});
 b.walls.push(...b.walls.map(w=>({...structuredClone(w),id:'upper-'+w.id,level:'L2',joints:w.joints.map(id=>'upper-'+id)})));
 b.joints.push(...b.joints.map(j=>({...structuredClone(j),id:'upper-'+j.id,level:'L2'})));
 b.roof.sections[0].plate=17;
 b.openings.push({id:'window',wall:'w1',level:'L1',kind:'window',at:6,width:3,sill:3,head:6,state:'settled'});
 b.items=[{id:'item',asset:'test-chair',host:{wall:'w2',at:4,height:4},position:[8,12,4]}];
 b.roofs=[{id:'roof',level:'L2',area:square(0,0),edges:[{setting:'sloped',pitch:6},{setting:'gable'},{setting:'sloped',pitch:6},{setting:'gable'}]}];
 b.items.push({id:'roof-item',asset:'test-chair',host:{roof:'roof',edge:0,at:4,z:1}});
 b.anchors=[{id:'anchor',kind:'outlet',host:{wall:'w3',at:5,height:2},position:[0,7,2]}];
 b.porches=[{id:'porch',level:'L1',polygon:[[0,-5],[12,-5],[12,0],[0,0]],floor:0,screened:false,
  columns:[{id:'post:porch:0',at:[1,-4],size:.5},{id:'post:porch:1',at:[11,-4],size:.5}]}];
 // Edge posts split real screen panels; the front gable beam bears over them.
 // Keep the unscreened fixture intact so both variants must prove each op.
 if(input.case?.includes('_porch_post_screened')){
  b.porches[0].screened=true;
  b.porches[0].columns.forEach(c=>c.at[1]=-5);
  b.roof.sections.push({id:'porch-roof',kind:'gable',rect:[0,-5,12,0],plate:8,pitch:4,ridge:'y',overhang:.5,gable_beam:true});
 }
 // Main added porch-stair ops after the original corpus. Give those cases a
 // raised porch so both their settled and handle-preview paths draw real steps.
 if(input.case?.includes('_porch_stair')){
  b.porches[0].floor=2;
  b.porches[0].stairs=[{id:'pstair:porch:0',at:[3,-5],width_ft:3,riser_in:7,tread_in:11,treads:true}];
 }
 p.light_fixtures={'light.test':[{id:'lamp',shape:'point',ref:'ceiling',building:'a',level:'L1',at:[6,6,0]}]};
 p.effect_fixtures=[{id:'effect',type:'fountain',shape:'point',ref:'ground',at:[25,25,0]}];
 p.site={lot:square(-10,-10,80),terraces:[{id:'pad',polygon:square(18,0,6),height:.5,blend:0}],
  beds:[{id:'bed',polygon:square(24,24,4),elevation:2}],
  hardscape:[{id:'path',kind:'path',points:[[16,0],[16,15]],width:2}],pool:{polygon:square(20,20,10),depth:5,
   features:[{id:'ledge',kind:'ledge',polygon:square(20,20,2),depth_in:10}]},
  furniture:[{id:'chair',asset:'test-chair',at:[30,0]}],look:{lawn:{tint:'#224422',amount:.2}}};
 return p;
}
const cases={
 add_porch_stair:{op:'add_porch_stair',building:'a',porch:'porch',id:'pstair:porch:1',at:[9,-5],width_ft:3,riser_in:7,tread_in:11,treads:true},
 update_porch_stair:{op:'update_porch_stair',building:'a',porch:'porch',stair:'pstair:porch:0',at:[4,-5]},
 delete_porch_stair:{op:'delete_porch_stair',building:'a',porch:'porch',stair:'pstair:porch:0'},
 add_porch_post:{op:'add_porch_post',building:'a',porch:'porch',at:[6,-4],size:.5},
 delete_porch_post:{op:'delete_porch_post',building:'a',porch:'porch',post:'post:porch:0'},
 add_porch_post_screened:{op:'add_porch_post',building:'a',porch:'porch',at:[6,-5],size:.5},
 delete_porch_post_screened:{op:'delete_porch_post',building:'a',porch:'porch',post:'post:porch:0'},
 update_porch_post_screened:{op:'update_porch_post',building:'a',porch:'porch',post:'post:porch:0',at:[2,-5],size:.75},
 move_hosted_opening:{op:'move_hosted',building:'a',id:'door',at:5},
 move_hosted_item:{op:'move_hosted',building:'a',id:'item',host:{wall:'w2',at:6,height:4}},
 move_hosted_anchor:{op:'move_hosted',building:'a',id:'anchor',host:{wall:'w3',at:7,height:2}},
 move_hosted_roof:{op:'move_hosted',building:'a',id:'roof-item',host:{roof:'roof',edge:0,at:7,z:1}},
 move_joint:{op:'move_joint',building:'a',joint:'j2',to:[13,13]},
 move_joints:{op:'move_joints',building:'a',joints:[{joint:'j2',to:[13,12]}]},
 move_room:{op:'move_room',building:'a',room:'room',by:[1,0]},
 move_wall:{op:'move_wall',building:'a',wall:'w1',by:-1},
 resize_opening:{op:'resize_opening',building:'a',id:'door',width:4},
 set_object:{op:'set_object',building:'a',id:'item',properties:{scale:1.2}},
 set_object_site:{op:'set_object',list:'furniture',id:'chair',properties:{rotation:45}},
 set_object_rotate:{op:'set_object',building:'a',id:'item',properties:{rotation:45}},
 set_room_kind:{op:'set_room_kind',building:'a',room:'room',kind:'porch'},
 set_yard_look:{op:'set_yard_look',part:'lawn',values:{tint:'#335533'}},
 split_wall:{op:'split_wall',building:'a',wall:'w2',at:6},
 update_effect_fixture:{op:'update_effect_fixture',id:'effect',change:{at:[26,25,0]}},
 update_light_fixture:{op:'update_light_fixture',entity_id:'light.test',id:'lamp',change:{at:[7,6,0]}},
 update_pad:{op:'update_pad',id:'pad',height:1},
 update_pool_feature:{op:'update_pool_feature',id:'ledge',depth_in:20},
 update_porch_post:{op:'update_porch_post',building:'a',porch:'porch',post:'post:porch:0',at:[2,-4],size:.75},
 update_site_shape:{op:'update_site_shape',list:'hardscape',id:'path',points:[[16,0],[18,15]]},
 update_site_shape_bed:{op:'update_site_shape',list:'beds',id:'bed',polygon:square(30,30,4)},
 move_site_item:{op:'move_site_item',list:'furniture',id:'chair',by:[1,0]},
 batch:{op:'batch',ops:[{op:'move_hosted',building:'a',id:'door',at:5},{op:'update_porch_post',building:'a',porch:'porch',post:'post:porch:0',at:[2,-4]}]},
};
const handled=[...readFileSync(input.root+'/static/twin/editor/local_ops.js','utf8').matchAll(/operation\.op === '([^']+)'/g)].map(m=>m[1]);
for(const op of [...handled,'batch'])assert.ok(Object.values(cases).some(c=>c.op===op),'missing corpus op '+op);
// Explicit observations: changes here require reviewing the printed cold/live diffs.
const expected={
  "add_porch_stair": true,
  "update_porch_stair": true,
  "update_porch_stair_kept": true,
  "delete_porch_stair": true,
  "add_porch_post": true,
  "delete_porch_post": true,
  "add_porch_post_screened": true,
  "delete_porch_post_screened": true,
  "update_porch_post_screened": true,
  "update_porch_post_screened_kept": true,
  "move_hosted_opening": true,
  "move_hosted_opening_kept": true,
  "move_hosted_item": true,
  "move_hosted_item_kept": true,
  "move_hosted_anchor": true,
  "move_hosted_anchor_kept": true,
  "move_joint": true,
  "move_joint_kept": false,
  "move_joints": true,
  "move_room": true,
  "move_room_kept": false,
  "move_wall": true,
  "move_wall_kept": false,
  "resize_opening": true,
  "resize_opening_kept": true,
  "set_object": true,
  "set_object_kept": true,
  "set_object_rotate": true,
  "set_object_rotate_kept": true,
  "set_object_site": true,
  "set_object_site_kept": true,
  "move_hosted_roof": true,
  "move_hosted_roof_kept": true,
  "update_site_shape_bed": true,
  "set_room_kind": true,
  "set_yard_look": true,
  "split_wall": true,
  "update_effect_fixture": true,
  "update_light_fixture": true,
  "update_pad": true,
  "update_pool_feature": true,
  "update_porch_post": true,
  "update_porch_post_kept": true,
  "update_site_shape": true,
  "move_site_item": true,
  "batch": true
};
const keptOps=new Set(['move_wall','move_joint','move_room','move_hosted','resize_opening','update_porch_post','update_porch_stair','set_object']);
const variants=Object.entries(cases).flatMap(([name,operation])=>(keptOps.has(operation.op)?[false,true]:[false]).map(kept=>({id:name+(kept?'_kept':''),operation,kept})));
assert.deepEqual(variants.map(v=>v.id).sort(),Object.keys(expected).sort(),'explicit table covers every variant exactly');
if(input.list){console.log('CASES '+JSON.stringify(variants.map(v=>v.id)));process.exit(0);}
const rows=[];
const yardIdle=async v=>{while(v.yardSettling)await new Promise(r=>setTimeout(r,5));if(v.yardError)throw v.yardError;};
function assertScreenedCoverage(scene){
 const pieces=new Map(),before=fingerprintScene(scene);
 scene.traverseVisible(o=>{
  if(!o.isMesh || o.layers.isEnabled(31))return;
  const g=o.geometry,p=g.attributes.position;
  for(const r of o.userData.snapRanges || [{...o.userData,start:0,count:g.index?.count ?? p.count}]){
   let label=r.part==='screen'?'screen':r.kind==='porch_post'?'post':null;
   // The untagged gable beam is the wide box between plate-.65 and plate.
   if(r.pieceId==='porch-roof' && o.material.name==='trim'){
    const vertices=Array.from({length:r.count},(_,i)=>g.index?g.index.getX(r.start+i):r.start+i);
    const xs=vertices.map(i=>p.getX(i)),ys=vertices.map(i=>p.getY(i));
    if(Math.max(...xs)-Math.min(...xs)>12 && Math.abs(Math.min(...ys)-7.35)<1e-4 && Math.abs(Math.max(...ys)-8)<1e-4)label='beam';
   }
   if(label && !pieces.has(label))pieces.set(label,{g,index:g.index?g.index.getX(r.start):r.start});
  }
 });
 for(const label of ['screen','beam','post']){
  assert.ok(pieces.has(label),'screened fixture draws '+label);
  const {g,index}=pieces.get(label);
  for(const name of ['position','weatherOpen']){
   const attr=g.attributes[name];assert.ok(attr,label+' has '+name);
   const value=attr.getX(index);attr.setX(index,value+.25);
   try{assert.notDeepEqual(fingerprintScene(scene),before,label+' '+name+' reaches fingerprint');}
   finally{attr.setX(index,value);}
  }
 }
 assert.deepEqual(fingerprintScene(scene),before,'coverage probes restore geometry and weather');
}
for(const {id,operation,kept} of variants.filter(v=>v.id===input.case)){
 const start=performance.now();let v;
 console.log('CASE '+id);
 try{
  location.search='?test=1';const shell=new Element(),host=new Element();shell.className='editor-shell';shell.append(host);
  const plan=corpusFixture();v=await mountTwin(host,{plan,kit,tier:'low',bake:false});await v.setEditableLevel('a:L1');
  assert.equal((await v.verifyParity()).ok,true,'fixture cold parity');
  for(const owner of ['a:item','a:roof-item']) {
   assert.ok([...fingerprintScene(v.scene).values()].some(r=>r.owner===owner),'fixture draws '+owner);
  }
  if(id.includes('_porch_stair'))assert.ok([...fingerprintScene(v.scene).values()].some(r=>r.owner==='a:pstair:porch:0'),'fixture draws stairs');
  if(id.includes('_porch_post_screened'))assertScreenedCoverage(v.scene);
  const local=applyLocal(plan,operation);assert.ok(local,'local case '+id);assert.notDeepEqual(local.plan,plan,'case must edit '+id);
  const previewStart=performance.now();
  const retainedLevel=v.groups.levels['a:L1'],retainedBuilding=v.groups.levels['b:L1'];
  if(kept && local.building)v.rebuildLevel(local.building,local.level||'L1',local.plan,
   operation.op==='update_porch_post'?{columns:[operation.post]}:
    operation.op==='update_porch_stair'?{porch_stairs:[operation.stair]}:local.touched,
   operation.op==='update_porch_post'?{postPreview:true}:{});
  const preview_ms=performance.now()-previewStart,releaseStart=performance.now();
  // Mirror the editor: post previews install the plan but leave screens and
  // rain cover pending, so release settles while the view reports that.
  const settled=planContentKey(v.plan)===planContentKey(local.plan) && !v.hasPendingPreview()?{path:'installed'}:
   await v.settle(local.plan,{op:operation.op,buildingId:local.building,levelId:local.level,touched:local.touched});
  await yardIdle(v);const release_ms=performance.now()-releaseStart;
  if(['set_object_kept','set_object_rotate_kept'].includes(id)){
   assert.equal(settled.path,'installed','object transforms finish in the preview');
   assert.ok(v.groups.levels['a:L1']===retainedLevel,'transform retains the edited level');
   assert.ok(v.groups.levels['b:L1']===retainedBuilding,'transform retains the neighbour');
  }
  const result=await v.verifyParity();
  assert.notEqual(result.ok,null,id+' must settle');
  let refresh_ms=null;
  if(!result.ok){
   console.log('DIFF '+id+' '+JSON.stringify(result.diffs));const t=performance.now();
   const other=v.groups.levels['b:L1'],yard=v.scene.getObjectByName('yard');
   const expectedYard=yardKey(local.plan,kit,'low',{viewing:false,stage:v.stage});
   const yardCurrent=yard.userData.yardKey===expectedYard;
   await v.refreshBuildings(local.building?[local.building]:[]);await yardIdle(v);
   refresh_ms=performance.now()-t;const repaired=await v.verifyParity();assert.equal(repaired.ok,true,'refresh '+id+' '+JSON.stringify(repaired.diffs));
   // Compare identities as booleans: dumping a differing Three.js graph in
   // assert.equal's error formatter can exhaust Node's buffer allocation.
   assert.ok(v.groups.levels['b:L1']===other,'refresh retains the untouched building');
   const refreshedYard=v.scene.getObjectByName('yard');
   assert.ok(yardCurrent?refreshedYard===yard:refreshedYard!==yard,
    yardCurrent?'refresh retains the settled yard':'refresh replaces the stale kept-preview yard');
   assert.equal(refreshedYard.userData.yardKey,expectedYard,'refresh installs the final yard');
  }
  rows.push({case:id,op:operation.op,ok:result.ok,path:settled.path,owners:[...new Set(result.diffs.map(d=>d.owner))],ms:performance.now()-start,preview_ms,release_ms,refresh_ms});
 }finally{v?.dispose();}
}
console.log('CORPUS '+JSON.stringify(rows));
assert.equal(rows.length,1,'one Node process per case');
assert.equal(rows[0].ok,expected[rows[0].case],rows[0].case+' observed parity');
process.exit(0);
"""

def run_case(case):
    started = time.perf_counter()
    code, out = run_node(DRIVER, {'root': ROOT.as_posix(), 'case': case}, timeout=120)
    return case, code, out, time.perf_counter() - started


if __name__ == '__main__':
    started = time.perf_counter()
    code, out = run_node(DRIVER, {'root': ROOT.as_posix(), 'list': True}, timeout=45)
    if code or 'CASES ' not in out:
        print(out)
        sys.exit(code or 1)
    cases = json.loads(next(line[6:] for line in out.splitlines() if line.startswith('CASES ')))
    rows, failed = [], False
    for case, code, out, elapsed in run_cases(run_case, cases):
        print(f'{case}: {elapsed:.2f}s')
        # Keep cold/live diffs in the report, including newly observed variants.
        print(out)
        failed |= bool(code)
        rows.extend(json.loads(line[7:]) for line in out.splitlines() if line.startswith('CORPUS '))
    rows = [r for group in rows for r in group]
    print('| case | parity | path | diff owners | total ms | preview ms | release ms | refresh ms |')
    print('|---|---|---|---|---:|---:|---:|---:|')
    for r in rows:
        refresh = '-' if r['refresh_ms'] is None else f"{r['refresh_ms']:.1f}"
        print(f"| {r['case']} | {'pass' if r['ok'] else 'fail'} | {r['path']} | {', '.join(r['owners']) or '-'} | {r['ms']:.1f} | {r['preview_ms']:.1f} | {r['release_ms']:.1f} | {refresh} |")
    proven = sorted(op for op in {r['op'] for r in rows} if all(r['ok'] for r in rows if r['op'] == op))
    # Exact membership is derived across every variant, never a single happy path.
    source = (ROOT / 'static/twin/scene_parity.js').read_text(encoding='utf-8')
    declared = json.loads(re.search(r'PARITY_PROVEN = new Set\((\[.*?\])\)', source).group(1))
    if sorted(declared) != proven:
        failed = True
        print('PROVEN mismatch: declared', sorted(declared), 'observed', proven)
    print(f'{len(rows)}/{len(cases)} observations; corpus wall time {time.perf_counter()-started:.2f}s')
    sys.exit(bool(failed))
