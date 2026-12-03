"""Every local operation, including the kept gesture path, against a cold build."""
from pathlib import Path
import sys
from twin_editor_dom import run_node
from test_twin_scene_parity_js import PREFIX

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PREFIX + r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
const {PARITY_PROVEN}=await import(file('static/twin/scene_parity.js'));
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
 b.anchors=[{id:'anchor',kind:'outlet',host:{wall:'w3',at:5,height:2},position:[0,7,2]}];
 b.porches=[{id:'porch',level:'L1',polygon:[[0,-5],[12,-5],[12,0],[0,0]],floor:0,screened:false,
  columns:[{id:'post:porch:0',at:[1,-4],size:.5},{id:'post:porch:1',at:[11,-4],size:.5}]}];
 p.light_fixtures={'light.test':[{id:'lamp',shape:'point',ref:'ceiling',building:'a',level:'L1',at:[6,6,0]}]};
 p.effect_fixtures=[{id:'effect',type:'fountain',shape:'point',ref:'ground',at:[25,25,0]}];
 p.site={lot:square(-10,-10,80),terraces:[{id:'pad',polygon:square(18,0,6),height:.5,blend:0}],
  hardscape:[{id:'path',kind:'path',points:[[16,0],[16,15]],width:2}],pool:{polygon:square(20,20,10),depth:5,
   features:[{id:'ledge',kind:'ledge',polygon:square(20,20,2),depth_in:10}]},
  furniture:[{id:'chair',asset:'test-chair',at:[30,0]}],look:{lawn:{tint:'#224422',amount:.2}}};
 return p;
}
const cases={
 add_porch_post:{op:'add_porch_post',building:'a',porch:'porch',at:[6,-4],size:.5},
 delete_porch_post:{op:'delete_porch_post',building:'a',porch:'porch',post:'post:porch:0'},
 move_hosted_opening:{op:'move_hosted',building:'a',id:'door',at:5},
 move_hosted_item:{op:'move_hosted',building:'a',id:'item',host:{wall:'w2',at:6,height:4}},
 move_hosted_anchor:{op:'move_hosted',building:'a',id:'anchor',host:{wall:'w3',at:7,height:2}},
 move_joint:{op:'move_joint',building:'a',joint:'j2',to:[13,13]},
 move_joints:{op:'move_joints',building:'a',joints:[{joint:'j2',to:[13,12]}]},
 move_room:{op:'move_room',building:'a',room:'room',by:[1,0]},
 move_wall:{op:'move_wall',building:'a',wall:'w1',by:-1},
 resize_opening:{op:'resize_opening',building:'a',id:'door',width:4},
 set_object:{op:'set_object',building:'a',id:'item',properties:{scale:1.2}},
 set_room_kind:{op:'set_room_kind',building:'a',room:'room',kind:'porch'},
 set_yard_look:{op:'set_yard_look',part:'lawn',values:{tint:'#335533'}},
 split_wall:{op:'split_wall',building:'a',wall:'w2',at:6},
 update_effect_fixture:{op:'update_effect_fixture',id:'effect',change:{at:[26,25,0]}},
 update_light_fixture:{op:'update_light_fixture',entity_id:'light.test',id:'lamp',change:{at:[7,6,0]}},
 update_pad:{op:'update_pad',id:'pad',height:1},
 update_pool_feature:{op:'update_pool_feature',id:'ledge',depth_in:20},
 update_porch_post:{op:'update_porch_post',building:'a',porch:'porch',post:'post:porch:0',at:[2,-4],size:.75},
 update_site_shape:{op:'update_site_shape',list:'hardscape',id:'path',points:[[16,0],[18,15]]},
 move_site_item:{op:'move_site_item',list:'furniture',id:'chair',by:[1,0]},
 batch:{op:'batch',ops:[{op:'move_hosted',building:'a',id:'door',at:5},{op:'update_porch_post',building:'a',porch:'porch',post:'post:porch:0',at:[2,-4]}]},
};
const handled=[...readFileSync(input.root+'/static/twin/editor/local_ops.js','utf8').matchAll(/operation\.op === '([^']+)'/g)].map(m=>m[1]);
for(const op of [...handled,'batch'])assert.ok(Object.values(cases).some(c=>c.op===op),'missing corpus op '+op);
// Explicit observations: changes here require reviewing the printed cold/live diffs.
const expected={
  "add_porch_post": true,
  "delete_porch_post": true,
  "move_hosted_opening": false,
  "move_hosted_opening_kept": false,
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
  "resize_opening": false,
  "resize_opening_kept": false,
  "set_object": true,
  "set_room_kind": true,
  "set_yard_look": true,
  "split_wall": true,
  "update_effect_fixture": false,
  "update_light_fixture": false,
  "update_pad": false,
  "update_pool_feature": true,
  "update_porch_post": true,
  "update_porch_post_kept": true,
  "update_site_shape": true,
  "move_site_item": true,
  "batch": false
};
const keptOps=new Set(['move_wall','move_joint','move_room','move_hosted','resize_opening','update_porch_post']);
const rows=[];
const yardIdle=async v=>{while(v.yardSettling)await new Promise(r=>setTimeout(r,5));if(v.yardError)throw v.yardError;};
for(const [name,operation] of Object.entries(cases))for(const kept of keptOps.has(operation.op)?[false,true]:[false]){
 const id=name+(kept?'_kept':''),start=performance.now();let v;
 console.log('CASE '+id);
 try{
  location.search='?test=1';const shell=new Element(),host=new Element();shell.className='editor-shell';shell.append(host);
  const plan=corpusFixture();v=await mountTwin(host,{plan,kit,tier:'low',bake:false});await v.setEditableLevel('a:L1');
  assert.equal((await v.verifyParity()).ok,true,'fixture cold parity');
  const local=applyLocal(plan,operation);assert.ok(local,'local case '+id);assert.notDeepEqual(local.plan,plan,'case must edit '+id);
  if(kept)v.rebuildLevel(local.building,local.level||'L1',local.plan,
   operation.op==='update_porch_post'?{columns:[operation.post]}:local.touched,
   operation.op==='update_porch_post'?{postPreview:true}:{});
  const settled=await v.settle(local.plan,{op:operation.op,buildingId:local.building,levelId:local.level,touched:local.touched});
  await yardIdle(v);const result=await v.verifyParity();
  assert.notEqual(result.ok,null,id+' must settle');
  let refresh_ms=null;
  if(!result.ok){
   console.log('DIFF '+id+' '+JSON.stringify(result.diffs));const t=performance.now();
   const other=v.groups.levels['b:L1'],yard=v.scene.getObjectByName('yard');
   await v.refreshBuildings(local.building?[local.building]:v.plan.buildings.map(b=>b.id));await yardIdle(v);
   refresh_ms=performance.now()-t;const repaired=await v.verifyParity();assert.equal(repaired.ok,true,'refresh '+id+' '+JSON.stringify(repaired.diffs));
   if(local.building==='a')assert.equal(v.groups.levels['b:L1'],other,'refresh retains the untouched building');
   assert.equal(v.scene.getObjectByName('yard'),yard,'refresh retains the settled yard');
  }
  rows.push({case:id,op:operation.op,ok:result.ok,path:settled.path,owners:[...new Set(result.diffs.map(d=>d.owner))],ms:performance.now()-start,refresh_ms});
 }finally{v?.dispose();}
}
console.log('CORPUS '+JSON.stringify(rows));
assert.deepEqual(Object.fromEntries(rows.map(r=>[r.case,r.ok])),expected);
const proven=new Set(Object.values(cases).map(c=>c.op).filter(op=>rows.filter(r=>r.op===op).every(r=>r.ok)));
assert.deepEqual([...PARITY_PROVEN].sort(),[...proven].sort());
console.log(`${rows.length}/${rows.length} corpus observations matched; every failing case repaired by refresh`);
process.exit(0);
"""

if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=600)
    print(out)
    sys.exit(code or 0)
