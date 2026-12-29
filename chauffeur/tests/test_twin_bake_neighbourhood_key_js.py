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
async function snapshot(tier, override, on, history=[], priorPlan=plan, bakedHouse=false) {
 const out=buildTwin(plan,kit,tier,{viewing:true});await out.ready;
 const stage={...defaultStage(plan,on?{status:'ready',radius_ft:900}:null,override),neighbourhood:on===true};
 const build=(p,s,previous)=>buildYard(p,kit,tier,{viewing:true,stage:s,materials:new Map(cards),skyCover:out.skyCover,previous,bakedHouse,bakedPlantCards:bakedHouse});
 let previous,previousDisposals;
 const disposePrevious=()=>{
  if(!previous)return;
  disposeObject(previous);
  assert.ok(previousDisposals.every(count=>count===1),'each old receiver geometry is disposed once');
  assert.deepEqual(bakeReceiverRoots(previous),[previous],'a disposed yard supplies no detached receivers');
 };
 for(const enabled of history){
  const s={...defaultStage(plan,enabled?{status:'ready',radius_ft:900}:null,override),neighbourhood:enabled};
  const prior=await build(priorPlan,s,previous);
  prior.group.userData.adoptParts();
  disposePrevious();
  previous=prior.group;
  previousDisposals=[];
  for(const root of bakeReceiverRoots(previous).slice(1))for(const mesh of root.children){
   const index=previousDisposals.push(0)-1;
   mesh.geometry.addEventListener('dispose',()=>previousDisposals[index]++);
  }
 }
 const yard=await build(plan,stage,previous);
 yard.group.userData.adoptParts();
 // The viewer shows the street again on every yard it adopts.
 yard.group.userData.showNeighbourhood?.(on===true);
 disposePrevious();
 out.groups.site.add(yard.group);
 try{
  let distantShown=false;yard.group.traverse(o=>{if(!o.userData.distantGround)return;
   for(let p=o;p;p=p.parent)if(!p.visible)return;distantShown=true;});
  assert.equal(distantShown,on!==true);
  const atlas=buildAtlas(out.root,plan,layout), packed=bakeLayout(atlas,layout,lights);
  const outside=atlas.room.charts.filter(c=>c.mesh.userData.distantGround);
  if(override===null)assert.equal(outside.length,52,'each bake includes outside ground');
  assert.equal(outside.filter(c=>materialParts(c).length).length,outside.length,'every outside chart has a receiver');
  assert.ok(outside.every(c=>on===true && !bakedHouse ? c.receivers?.length===0 : materialParts(c).length>0));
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
// Baked draws the same receiver as the unchanged neutral bake, even when a
// small authored radius cuts the sampled rectangle and scenery arrives later.
const {drawnBakedReceivers}=await import(file('static/twin/baked/layout.js'));
const bytes=g=>Object.fromEntries([...Object.entries(g.attributes),['index',g.index]].filter(([,a])=>a)
 .map(([k,a])=>[k,Buffer.from(a.array.buffer,a.array.byteOffset,a.array.byteLength)]));
let receiverBytes;
for(const on of [false,true]){
 const stage={...defaultStage(plan,on?{status:'ready',radius_ft:900}:null,31.3),neighbourhood:on};
 if(on)stage.radius=900;
 const yard=await buildYard(plan,kit,'low',{viewing:true,stage,bakedHouse:true,bakedPlantCards:true});
 try{
  const mesh=drawnBakedReceivers(yard.group).find(m=>m.geometry.userData.bakeHeightfield);
  assert(mesh);const actual=bytes(mesh.geometry);
  if(on)assert(yard.group.children.some(o=>o.userData.yardPart==='outskirts'),'Baked covers the rectangle outside the baked disc');
  if(receiverBytes)assert.deepEqual(actual,receiverBytes,'Baked on/off ground is byte-identical');else receiverBytes=actual;
  // Compare with a direct neutral yard at the drawn grid's Low tier.
  const low=await buildYard(plan,kit,'low',{viewing:true,stage,bakeSource:true});
  try{let expected;low.group.traverse(o=>{if(o.geometry?.userData.bakeHeightfield)expected=o;});
   assert.deepEqual(actual,bytes(expected.geometry),'drawn ground matches the bake shape');
  }finally{disposeObject(low.group);}
 }finally{disposeObject(yard.group);}
}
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
const fresh=await snapshot('medium',null,true);
for(const override of [null,185]){
 const expected=await snapshot('low',override,false);
 for(const on of [false,true])assert.deepEqual(await snapshot('low',override,on,[],plan,true),expected,'Baked keeps the neutral key and layout byte-identical');
 assert.deepEqual(await snapshot('low',override,true,[false,true,false],plan,true),expected,'Baked reuse keeps the neutral source byte-identical');
}
assert.deepEqual(await snapshot('medium',null,true,[false]),fresh,'off to on reuses terrain');
assert.deepEqual(await snapshot('medium',null,true,[true,false]),fresh,'on, off, on reuses terrain');
const beforeFenceEdit=structuredClone(plan);
plan.site.fence[0].height+=.25;
const edited=await snapshot('medium',null,true);
assert.deepEqual(await snapshot('medium',null,true,[true],beforeFenceEdit),edited,'fence edit reuses terrain');
console.log('Neighbourhood parity passed');
"""

if __name__ == '__main__':
    code, output = run_node(CHECK, {'root': ROOT.as_posix(), 'plan': fixture(),
                                    'baseline': '--baseline' in sys.argv,
                                    'oldKey': '87628201e20fd4c73c9e8b57bfb9fb67'}, timeout=240)
    print(output)
    sys.exit(code or 0)
