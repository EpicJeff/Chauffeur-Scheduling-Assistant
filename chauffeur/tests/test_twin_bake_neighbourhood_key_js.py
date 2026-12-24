"""Neighbourhood presentation leaves the neutral atlas and lamp addresses alone."""
import sys
from twin_editor_dom import run_node
from test_twin_bake_tier_key_js import DRIVER, ROOT, fixture


CHECK = DRIVER.split('const tiers=[];')[0] + r"""
const {defaultStage}=await import(file('static/twin/stage_settings.js'));
const {bakeLayout}=await import(file('static/twin/bake/baker.js'));
const {reachLights}=await import(file('static/twin/bake/reach.js'));
const {keyInputs}=await import(file('static/twin/bake/key_inputs.js'));
const lights=[{device:'lot-edge',absolute:true,at:[24*.3048,2*.3048,-20*.3048],kind:0,range:20}];
async function snapshot(tier, override, on) {
 const out=buildTwin(plan,kit,tier,{viewing:true});await out.ready;
 const stage={...defaultStage(plan,on?{status:'ready',radius_ft:900}:null,override),neighbourhood:on===true};
 const yard=await buildYard(plan,kit,tier,{viewing:true,stage,materials:new Map(cards),skyCover:out.skyCover});
 out.groups.site.add(yard.group);
 try{
  assert.equal(yard.group.children.some(o=>o.userData.distantGround),on!==true);
  const atlas=buildAtlas(out.root,plan,layout), packed=bakeLayout(atlas,layout,lights);
  const outside=atlas.room.charts.filter(c=>c.mesh.userData.distantGround);
  assert.ok(outside.length,'each bake includes outside ground');
  assert.ok(outside.every(c=>on===true ? c.receivers?.length===0 : materialParts(c).length>0));
  assert.ok(atlas.room.charts.some(c=>!c.mesh.userData.distantGround&&materialParts(c).length));
  assert.ok(packed.entries['lot-edge'],'fixture lamp reaches bake charts');
  const skirtLamp={device:'skirt',absolute:true,at:[74,20,4],kind:0,range:20};
  const [reached]=reachLights(atlas.room,[skirtLamp]);
  assert.ok(outside.some(c=>reached.receivingCharts.includes(c.id)),'the outer fixture reaches the detached ground');
  const skirtKey=bakeLayout(atlas,layout,[skirtLamp]).entries.skirt?.key;
  assert.ok(skirtKey);
  return [atlas.key,charts(atlas),packed.entries['lot-edge'].key,keyInputs({plan,stage}).stage,skirtKey];
 }finally{releaseBakeSource(out.root);disposeObject(out.root);}
}
if(input.baseline){console.log(JSON.stringify(await snapshot('high',null,false)));process.exit(0);}
for(const override of [null,185]) for(const tier of ['low','medium','high']) {
 const off=await snapshot(tier,override,false);
 assert.deepEqual(await snapshot(tier,override,true),off,`${tier} switch on`);
 assert.deepEqual(await snapshot(tier,override,null),off,`${tier} switch loading`);
 if(override===null){
  assert.equal(off[0],input.oldKey);
  if(tier==='high')assert.deepEqual(off.slice(1,3),[
   'fec18c3a252af7511fdadb05a87d885b4b3586d47935d497312437055a40f3fd','33f5412e90993d3ef508be482b102e1a']);
 }
}
assert.notEqual((await snapshot('high',185,false))[0],input.oldKey,'radius still changes the key');
console.log('Neighbourhood parity passed');
"""

if __name__ == '__main__':
    code, output = run_node(CHECK, {'root': ROOT.as_posix(), 'plan': fixture(),
                                    'baseline': '--baseline' in sys.argv,
                                    'oldKey': '87628201e20fd4c73c9e8b57bfb9fb67'}, timeout=240)
    print(output)
    sys.exit(code or 0)
