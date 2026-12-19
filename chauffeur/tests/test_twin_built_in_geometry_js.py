"""Opening widths and single laundry through the real built-in part builder."""
import sys
from twin_live_node_rig import run
from test_twin_runs_contract import joined_building

DRIVER = r"""
const {buildBuiltInParts}=await import(file('static/twin/built_in_parts.js'));
const {kitchenRun,runFrame,runFit}=await import(file('static/twin/kitchen_runs.js'));
const {keyInputs}=await import(file('static/twin/bake/key_inputs.js'));
const {runModelPlacement}=await import(file('static/twin/run_model_fit.js'));
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
for(const high of [true,false])for(const panels of ['both','left','right','none'])for(const variant of ['side_by_side','stacked','single']){
 const width=variant==='side_by_side'?60:27;
 const e={type:'laundry',variant,width_in:width,panels,upper:{type:variant==='stacked'?'none':'cabinet'}};
 const r={id:'run:0',kind:'built_in',host:{wall:'south',side:'left'},at:10,elements:[e]},b=structuredClone(config.building);b.runs=[r];
 const p=kitchenRun(r),f=runFrame(b,r),s=f.elements[0],boxes=[],curves=[],models=[];
 const ctx={THREE,box:(...v)=>boxes.push(v),route:(g,slot)=>{g.computeBoundingBox();curves.push({g,slot});},front(){},doors(){},bakeMatrix:(g,m)=>g.applyMatrix4(m)};
 const args={building:b,run:r,p,f,top:9,high,frame:new THREE.Matrix4(),container:new THREE.Group()};
 buildBuiltInParts(ctx,args);
 const bodies=boxes.filter(v=>v[0]==='appliance'&&v[5]===0);
 assert.equal(bodies.length,variant==='single'?1:2,'one machine for single');
 const left=['both','left'].includes(panels)?.75/12:0,right=['both','right'].includes(panels)?.75/12:0;
 near((s.hi_ft-s.lo_ft-left-right)*12,width);
 if(variant==='single'){
  const body=bodies[0];near((body[1]+body[2])/2,(s.lo_ft+left+s.hi_ft-right)/2);
  near((body[2]-body[1])*12,26);near(body[3],0);near(body[4]*12,38);
  assert.equal(curves.filter(v=>v.slot==='appliance').length,1,'one round door');
  assert.equal(curves.filter(v=>v.slot==='dark').length,1,'one dark drum');
  assert.equal(boxes.filter(v=>v[0]==='dark').length,1,'one control strip');
  assert.ok(boxes.some(v=>v[0]==='back'&&Math.abs(v[3]-40/12)<1e-6),'same closed-upper back as side by side');
 }
 assert.equal(boxes.filter(v=>v[0]==='top').length,variant==='stacked'?0:1);
 curves.forEach(v=>v.g.dispose());
 p.elements[0].model='invented-machine';
 buildBuiltInParts({...ctx,box(){},route:g=>g.dispose(),buildApplianceModel:v=>models.push(v)},args);
 assert.equal(models.length,1);near(models[0].width*12,width);
 near(models[0].matrix.elements[12],(s.lo_ft+left+s.hi_ft-right)/2);
 const stamp=()=>keyInputs({plan:{buildings:[b]}}).generator;
 assert.equal(stamp().includes('+laundry-single-1'),variant==='single');
 assert.equal(stamp().includes('+panels-outside-1'),panels!=='none');
 for(const state of ['ghost','proposal']){r.state=state;assert.ok(!stamp().includes('+laundry-single-1'));assert.ok(!stamp().includes('+panels-outside-1'));}delete r.state;
 r.host.wall='missing';assert.ok(!stamp().includes('+laundry-single-1'));
}
// Fit warnings for auto widths measure the opening, including each variant's minimum.
for(const [variant,min] of [['side_by_side',54],['stacked',27],['single',24]]){
 const b=structuredClone(config.building),r={id:'run:0',kind:'built_in',fill:true,host:{wall:'south',side:'left'},at:10,elements:[{type:'laundry',variant},{type:'filler',width_in:96},{type:'filler',width_in:96}]};
 b.runs=[r];const f=runFrame(b,r),actual=(f.elements[0].hi_ft-f.elements[0].lo_ft)*12-1.5;
 const issue=runFit(b,r).find(v=>v.element===0&&v.message.includes('minimum'));
 assert.ok(issue);near(issue.overrun_in,Math.round((min-actual)*10)/10);
}
// A real-size 24 x 34.5 in dishwasher fills its model slot without uniform shrink.
const box=new THREE.Box3(new THREE.Vector3(-.3048,0,0),new THREE.Vector3(.3048,34.5/12*.3048,.6));
const fit=runModelPlacement(box,{}, {width:24/12,height:34.5/12,depth:2});
near(fit.scale*.3048,1);near(fit.position.y+box.max.y*fit.scale,34.5/12);
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
for(const tier of ['high','low']){
 const costs={};
 for(const variant of ['side_by_side','single']){
  const o=buildTwin(config.demos[variant],config.kit,tier);await o.ready;
  costs[variant]=kitchenStats(o.root,{tier});
  console.log('LAUNDRY_DEMO_COST '+JSON.stringify({variant,...costs[variant]}));
 }
 assert.equal(costs.single.draws,costs.side_by_side.draws,'single adds no material draws');
 assert.ok(costs.single.triangles<costs.side_by_side.triangles,'one machine costs less');
}
console.log('PASS built-in laundry High/Low: openings, single body/door/controls, model slots, fill minima and bake markers');
"""

if __name__ == '__main__':
    import json
    from pathlib import Path
    from tools.demo_seed import laundry_demo_model
    from services.twin_model_bridge import flatten
    kit=json.loads((Path(__file__).resolve().parents[1]/'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest']={}
    sys.exit(run(DRIVER,dict(building=joined_building(),kit=kit,
        demos={v:flatten(laundry_demo_model(v)) for v in ('single','side_by_side')})))
