"""Shower 4b geometry, placement and bake regression tests on invented data."""
from pathlib import Path
from twin_live_node_rig import run
ROOT=Path(__file__).resolve().parents[1]
DRIVER=r"""
const {buildBathParts}=await import(file('static/twin/bath_parts.js'));
const {kitchenRun,showerLayout}=await import(file('static/twin/kitchen_runs.js'));
const {keyInputs}=await import(file('static/twin/bake/key_inputs.js'));
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
function draw(e,high=true,walls=[true,true],ceiling=108){
 const p=kitchenRun({kind:'bath',elements:[{type:'shower',width_in:60,depth_in:48,trim:'none',...e}]}),w=5;
 const f={elements:[{index:0,lo_ft:0,hi_ft:w}],line:{start:walls[0]?0:-1,end:walls[1]?w:w+1}},boxes=[],curves=[],models=[];
 buildBathParts({THREE,box:(...b)=>boxes.push(b),route:(g,slot)=>{g.computeBoundingBox();curves.push({slot,b:g.boundingBox.clone()});g.dispose();},front(){},doors(){},fitted:(...a)=>models.push(a),cutCounter:()=>[],faucet(){}},{p,f,high,counts:{counters:0},wetTop:ceiling});
 return {boxes,curves,models,p,f};
}
for(const high of [true,false]){
 for(const wall of ['back','left','right'])for(const trim of ['none','metal','bullnose']){
  const base=draw({fixtures:[],trim},high),o=draw({fixtures:[],trim,bench:{wall}},high),extra=o.boxes.slice(base.boxes.length);
  assert.ok(extra.some(b=>b[0]==='tile'&&Math.abs(b[4]-18/12)<1e-6),'bench top at 18 in');
  const tile=extra.filter(b=>b[0]==='tile');assert.equal(tile.length,2,'tile front and top');
  if(wall==='back'){near(tile[0][1],.5/12);near(tile[0][2],59.5/12);near(Math.max(...tile.map(b=>b[6])),15.5/12);}
  else {near(tile[0][5],.5/12);near(tile[0][6],(48-.375-1)/12);near((Math.max(...tile.map(b=>b[2]))-Math.min(...tile.map(b=>b[1])))*12,15);}
  assert.equal(extra.filter(b=>b[0]==='frame').length,trim==='metal'?2:0);
  assert.equal(o.curves.length-base.curves.length,trim==='bullnose'?1:0);
 }
 for(const wall of ['left','right']){
  const walls=wall==='left'?[false,true]:[true,false];
  const plain=draw({fixtures:[]},high,walls),bench=draw({fixtures:[],bench:{wall}},high,walls);assert.deepEqual(plain.boxes,bench.boxes,'glass bench not drawn');assert.deepEqual(plain.curves,bench.curves);
  const empty=draw({fixtures:[]},high,walls),blocked=draw({fixtures:[{kind:'head',wall}]},high,walls);
  assert.deepEqual(blocked.boxes,empty.boxes);assert.deepEqual(blocked.curves,empty.curves);
 }
 for(const wall of ['back','left','right']){
  const o=draw({fixtures:[{kind:'head',wall,at_in:0}]},high),layout=showerLayout(o.p.elements[0],o.f.elements[0],o.f),v=layout.fixtures[0];
  near(v.at,4);const hw=o.boxes.filter(b=>b[0]==='hardware');assert.ok(hw.some(b=>Math.abs(b[3]-79.5/12)<1e-6),'arm at 80 in');
  if(high)assert.ok(o.curves.some(c=>c.slot==='hardware'&&Math.abs(c.b.min.y-44.5/12)<1e-6),'valve at 48');
  else assert.ok(hw.some(b=>Math.abs(b[3]-44.5/12)<1e-6));
  const model=draw({fixtures:[{kind:'head',wall,model:'demo-head'}]},high).models[0];assert.equal(model[10],'hardware');
  assert.equal(!!model[11],wall!=='back','side models have a local turn');
 }
 const rain=draw({fixtures:[{kind:'rain',wall:'ceiling'}]},high,[true,true],84);
 assert.ok(rain.boxes.some(b=>b[0]==='hardware'&&Math.abs(b[4]-78/12)<1e-6&&Math.abs(b[2]-b[1]-1)<1e-6),'low ceiling rain at 78');
 for(const kind of ['handheld','body_spray','valve']){
  const o=draw({fixtures:[{kind,wall:'back'}]},high);
  const points=[...o.boxes.filter(b=>b[0]==='hardware').flatMap(b=>[b[3],b[4]]),...o.curves.filter(c=>c.slot==='hardware').flatMap(c=>[c.b.min.y,c.b.max.y])];
  for(const height of kind==='handheld'?[36,66]:kind==='body_spray'?[35,37,43,45,51,53]:[44.5,51.5])assert.ok(points.some(v=>Math.abs(v-height/12)<1e-6),kind+' height '+height);
 }
 const e={fixtures:[{kind:'head',wall:'back',at_in:20},{kind:'handheld',wall:'back',at_in:28}]},o=draw(e,high),l=showerLayout(o.p.elements[0],o.f.elements[0],o.f);
 assert.equal(l.valves.length,1);assert.equal(showerLayout({...o.p.elements[0],fixtures:[...e.fixtures,{kind:'valve',wall:'back',at_in:20}]},o.f.elements[0],o.f).valves.length,2,'standalone control retained');assert.equal(showerLayout({...o.p.elements[0],fixtures:[...e.fixtures.slice(0,1),{kind:'handheld',wall:'back',at_in:28.01}]},o.f.elements[0],o.f).valves.length,2);
}
// An absent field keeps the legacy head and valve path; explicit [] removes both.
for(const high of [true,false]){const old=draw({},high),empty=draw({fixtures:[]},high);assert.ok(old.boxes.length>empty.boxes.length);}
// Execute the real fitted(...) path, including the side-wall rotation and the
// shared Library fit rules, instead of only observing the part-builder call.
const {buildKitchenRuns}=await import(file('static/twin/kitchen_run_geometry.js'));
const {runFrame}=await import(file('static/twin/kitchen_runs.js'));
const {buildingKey}=await import(file('static/twin/twin_generator.js'));
const {runModelPlacement,runModelFitMessages}=await import(file('static/twin/run_model_fit.js'));
for(const tier of ['high','low']){
 const b={id:'b',levels:[{id:'L',elevation:0,ceiling:7}],rooms:[{id:'room',level:'L',polygon:[[0,0],[5,0],[5,8],[0,8]]}],
 walls:[{id:'south',level:'L',from:[0,0],to:[5,0],height:7,thickness:.5},{id:'west',level:'L',from:[0,8],to:[0,0],height:7,thickness:.5},{id:'east',level:'L',from:[5,0],to:[5,8],height:7,thickness:.5}],runs:[],openings:[],fireplaces:[]};
 const fixtures=[{kind:'head',wall:'left'},{kind:'head',wall:'right'},{kind:'handheld',wall:'back',at_in:10},{kind:'rain',wall:'ceiling'},{kind:'body_spray',wall:'back',at_in:35},{kind:'valve',wall:'back',at_in:40}].map((v,i)=>({...v,model:'fixture-'+i}));
 const r={id:'run:0',kind:'bath',host:{wall:'south',side:'left'},at:4.75,elements:[{type:'shower',width_in:54,depth_in:48,fixtures}]};b.runs=[r];
 const f=runFrame(b,r),calls=[];
 buildKitchenRuns({THREE,modelSlotsOnly:true,boxGeometry:(...a)=>new THREE.BoxGeometry(...a),bakeMatrix:(g,m)=>g.applyMatrix4(m),use(){},buildApplianceModel:slot=>calls.push(slot)},
  {building:b,runs:[r],level:b.levels[0],group:new THREE.Group(),tier});
 assert.equal(calls.length,6);
 for(const c of calls){
  near(c.matrix.determinant(),1);const v=fixtures[Number(c.index.split(':fixture:')[1])],dir=new THREE.Vector3(0,0,1).transformDirection(c.matrix);
  const expected=v.wall==='left'?[f.along[0],0,-f.along[1]]:v.wall==='right'?[-f.along[0],0,f.along[1]]:[f.inward[0],0,-f.inward[1]];
  expected.forEach((value,i)=>near(dir.getComponent(i),value));
  const copy=new THREE.Box3(new THREE.Vector3(-.1,0,-.4),new THREE.Vector3(.1,.2,.4));
  const fit=runModelPlacement(copy,{},c);assert.ok(fit.scale>0);assert.ok(copy.min.z*fit.scale+fit.position.z>=-1e-6,'model back stays inside its wall box');
 }
 const manifest=Object.fromEntries(fixtures.map(v=>[v.model,{kind:'model',size:[12,12,12].map(n=>n*.0254)}]));
 const warnings=runModelFitMessages(b,r,{manifest});assert.ok(warnings.some(w=>w.startsWith('Head model')),'fixture models participate in the shared fit warnings');
 const kit={materials:{},manifest};const plan={units:'ft',site:{},buildings:[b]},key=buildingKey(plan,b,kit,tier);manifest['fixture-0'].revision=2;assert.notEqual(buildingKey(plan,b,kit,tier),key,'fixture asset revision invalidates retained geometry');
}
console.log('PASS shower fixtures, bench, trim, models and ceiling at High/Low');
"""
if __name__=='__main__':
    code=run(DRIVER,dict(root=str(ROOT)))
    if code:raise SystemExit(code)
    from twin_editor_dom import run_node
    from test_twin_scene_parity_js import PREFIX
    live=PREFIX+r"""
const {applyLocal}=await import(file('static/twin/editor/local_ops.js'));
location.search='?test=1';const v=await mountTwin(new Element(),{plan:fixture(),kit,tier:'low',bake:false});
try{
 for(const [i,e] of [
  {type:'shower',width_in:60,depth_in:42,bench:{wall:'back'},trim:'metal',fixtures:[{kind:'rain',wall:'ceiling'},{kind:'head',wall:'back',at_in:10},{kind:'handheld',wall:'back',at_in:30}]},
  {type:'shower',bench:{wall:'left'},fixtures:[{kind:'head',wall:'left'},{kind:'head',wall:'back'},{kind:'body_spray',wall:'back'}]},
  {type:'shower',fixtures:[]},
  {type:'shower'}].entries()){
  const operation=i===0?{op:'add_run',building:'a',wall:'w0',side:'left',at:8,kind:'bath',elements:[e]}:{op:'update_run',building:'a',run:'run:0',elements:[e]};
  const local=applyLocal(v.plan,operation);assert.ok(local);await v.settle(local.plan);
  while(v.yardSettling||v.houseSettling)await new Promise(r=>setTimeout(r,5));
  const parity=await v.verifyParity();assert.equal(parity.ok,true,JSON.stringify(parity));
 }
 console.log('PASS shower fixture and bench edits match cold builds; legacy corpus unchanged');
}finally{v.dispose();}
"""
    code,out=run_node(live,dict(root=ROOT.as_posix()),timeout=60)
    print(out)
    raise SystemExit(code)

