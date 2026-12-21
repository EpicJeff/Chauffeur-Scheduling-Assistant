"""Remaining model-driven appliance openings; invented records and GLBs only."""
import base64
import json
import sys
from pathlib import Path

from twin_live_node_rig import run
from test_twin_run_opening_fit_js import DRIVER as PIECE_ONE_DRIVER

ROOT = Path(__file__).resolve().parents[1]
# Float32 buffers at a 20 ft wall origin resolve to about 0.00002 inches.
PREFIX = PIECE_ONE_DRIVER.split('const legacyPins={}')[0].replace('Math.abs(a-b)<1e-5', 'Math.abs(a-b)<1e-4')
# Include placement even when an unsized model generates no cabinet parts.
PREFIX = PREFIX.replace(' return {boxes,calls,parts,hash:', r"""
 hash.update(JSON.stringify(calls.map(({width,height,depth,frontMin,matrix})=>
  ({width,height,depth,frontMin,matrix:matrix.elements}))));
 return {boxes,calls,parts,hash:""")
CASES = r"""
const cases=[['bare','fridge',{variant:'bare',panels:'none'}],['barePanels','fridge',{variant:'bare'}],
 ['alcove','fridge',{variant:'bare',alcove:true,upper:{type:'cabinet'}}],
 ['bareUpper','fridge',{variant:'bare',upper:{type:'cabinet'}}],
 ['bareStack','fridge',{variant:'bare',upper:{type:'stacked'}}],
 ['panel','fridge',{variant:'panel'}],['panelStack','fridge',{variant:'panel',upper:{type:'stacked'}}],
 ['dishwasher','dishwasher',{}],['beverage_fridge','beverage_fridge',{}]];
const appliance=(type,id,extra={})=>plan(type,id,{width_in:type==='fridge'?36:24,...extra});
for(const [id,inches] of Object.entries({fridge:[33,68,26],fridgeRail:[33,87,26],fridgeFull:[36,100,26],
 fridgeTall:[33,80,26],fridgeColumn:[30,120,30],washer:[22.5,33,24],drink:[23,32,23],
 slotWide:[24,33,24],almostWide:[23.875,33,24],tooTall:[22.5,40,24],tooWide:[48,32,24]})){
 records[id]={id,size:inches.map(v=>v*.0254)};rememberImport(records[id]);
}
"""
DRIVER = PREFIX + CASES + r"""
const pins={};
for(const tier of ['high','low'])for(const [name,type,extra] of cases){
 const p=appliance(type,'none',extra);pins[tier+':'+name]=draw(p,tier).hash;
 records.invalid={id:'invalid',size:[1,0,1]};
 assert.equal(draw(appliance(type,'invalid',extra),tier).hash,pins[tier+':'+name]);
}
assert.deepEqual(pins,config.legacyPins,'unsized/invalid records preserve legacy buffers and placement');
const band=(o,slot,y0,y1)=>o.boxes.filter(b=>b.slot===slot&&Math.abs(b.y0*12-y0)<1e-4&&Math.abs(b.y1*12-y1)<1e-4);
function clearance(o,c,record){
 const fit=runModelRecordPlacement(record,c),s=fit.fittedSize,front=Math.max(c.frontMin??c.depth,s.z),eps=1e-4;
 const volume=new THREE.Box3(new THREE.Vector3(-s.x/2,fit.bottom,front-s.z),new THREE.Vector3(s.x/2,fit.bottom+s.y,front)).applyMatrix4(c.matrix);
 volume.min.addScalar(eps);volume.max.addScalar(-eps);
 for(const part of o.parts){
  const g=part.g,a=g.attributes.position,idx=g.index,n=idx?.count??a.count;
  for(let i=0;i<n;i+=3){
   const tri=new THREE.Triangle(...[0,1,2].map(j=>new THREE.Vector3().fromBufferAttribute(a,idx?idx.getX(i+j):i+j)));
   assert.ok(!volume.intersectsTriangle(tri),part.slot+' clears appliance volume');
  }
 }
}
for(const tier of ['high','low']){
 for(const type of ['dishwasher','beverage_fridge'])for(const id of [type==='dishwasher'?'washer':'drink','tooTall','tooWide']){
  const p=appliance(type,id),o=draw(p,tier),c=o.calls[0],fit=runModelRecordPlacement(records[id],c);
  near((c.matrix.elements[13]+fit.bottom+fit.fittedSize.y)*12,34.5);
  const bottom=34.5-fit.fittedSize.y*12,side=(24-fit.fittedSize.x*12)/2;
  const stiles=band(o,'doors',4,34.5).filter(b=>Math.abs(b.z0*12-23.25)<1e-4);assert.equal(stiles.length,side>=1/16?2:0);
  for(const b of stiles){near((b.x1-b.x0)*12,side);near(b.z0*12,23.25);near(b.z1*12,24);}
  const toe=band(o,'box',0,bottom).filter(b=>Math.abs(b.z1*12-21)<1e-4);
  assert.equal(toe.length,bottom>1e-4?1:0,'toe panel closes down to floor at setback');
  if(toe.length){near((toe[0].z1-toe[0].z0)*12,.75);near((toe[0].x1-toe[0].x0)*12,fit.fittedSize.x*12);}
  const feet=band(o,'box',0,4).filter(b=>Math.abs(b.z1*12-21)<1e-4);
  assert.equal(feet.length,side>=1/16?2:0,'toe closes below the stiles');
  for(const b of feet)near((b.x1-b.x0)*12,side);
  assert.equal(band(o,'box',4,34.5).length,0,'side panels need no duplicate gables');
  assert.ok(!o.boxes.some(b=>b.slot==='box'&&b.z0===0&&Math.abs(b.z1*12-.75)<1e-4),'no under-counter back');
  clearance(o,c,records[id]);
  assert.ok(o.boxes.some(b=>b.slot==='counter'&&Math.abs(b.y0*12-34.5)<1e-4),'counter underside seats model');
  const notes=runModelFitMessages(p.buildings[0],p.buildings[0].runs[0],config.kit);
  assert.equal(notes.some(n=>n.includes('shrunk to')),id.startsWith('too'));
  assert.equal(draw(p,tier,true).hash,o.hash,'valid probe with void draw result');
 }
 for(const [name,type,extra] of cases.filter(c=>c[1]==='fridge'))for(const id of ['fridge','fridgeRail','fridgeFull']){
  const p=appliance(type,id,extra),o=draw(p,tier),c=o.calls[0],fit=runModelRecordPlacement(records[id],c);
  near(c.matrix.elements[13]*12+fit.bottom*12,0);
  const height=fit.fittedSize.y*12,side=(36-fit.fittedSize.x*12)/2;
  // A freestanding fridge leaves its sides open; panelled/side-panelled slots close them.
  const stiles=band(o,'doors',name.startsWith('panel')?4:0,height).filter(b=>Math.abs(b.z0*12-23.25)<1e-4);
  assert.equal(stiles.length,name==='bare'||side<1/16?0:2,name+' stiles');
  for(const b of stiles)near((b.x1-b.x0)*12,side);
  const upper=o.boxes.filter(b=>b.slot==='doors'&&b.y0*12>=height-1e-4&&b.y1*12<=108+1e-4);
  if(['bare','barePanels'].includes(name))assert.equal(upper.length,0,'no new cabinet without an upper');
  else{
   assert.ok(upper.length,name+' closes above');
   assert.ok(o.boxes.some(b=>b.slot==='box'&&b.z0*12<1e-4&&Math.abs(b.z1*12-.75)<1e-4&&b.y0*12<=height+1e-4&&b.y1*12>=height+1e-4),'back closes band at model top');
   if(id==='fridgeRail'&&!name.endsWith('Stack'))assert.ok(band(o,'doors',height,90).length,'short gap uses a rail');
  }
  if(name==='panel'){
   assert.equal(band(o,'box',4,90).length,2,'panelled fridge gables start at toe');
   assert.equal(band(o,'box',0,90).length,1,'panelled fridge retains full back');
  }
  if(id==='fridge')near(height,68);
  assert.equal(draw(p,tier,true).hash,o.hash);
  clearance(o,c,records[id]);
 }
 // Slot-deep and nearly full-width models clear every cabinet triangle,
 // including the retained gables when external panels are absent.
 for(const type of ['dishwasher','beverage_fridge'])for(const panels of ['both','none','left','right'])
 for(const id of ['slotWide','almostWide'])for(const toeKick of [true,false]){
  const p=appliance(type,id,{panels});p.buildings[0].runs[0].style.toe_kick=toeKick;
  const o=draw(p,tier),c=o.calls[0],fit=runModelRecordPlacement(records[id],c),toe=toeKick?4:0;
  near(c.width*12,24-(panels==='none'?1.5:panels==='both'?0:.75));
  near(fit.fittedSize.x*12,panels==='both'?records[id].size[0]/.0254:c.width*12);
  assert.equal(band(o,'box',toe,34.5).filter(b=>b.z0===0).length,panels==='none'?2:panels==='both'?0:1,'only missing sides need gables');
  const stiles=band(o,'doors',toe,34.5).filter(b=>Math.abs(b.z1*12-24)<1e-4);
  for(const b of stiles)assert.ok(o.boxes.some(t=>t.slot==='box'&&Math.abs(t.x0-b.x0)<1e-4&&Math.abs(t.x1-b.x1)<1e-4&&Math.abs(t.y1*12-toe)<1e-4&&Math.abs(t.z1*12-21)<1e-4)||!toeKick);
  const bottom=34.5-fit.fittedSize.y*12,front=toeKick?21:24;
  assert.equal(band(o,'box',0,bottom).filter(b=>Math.abs(b.z1*12-front)<1e-4).length,bottom>1e-4?1:0,'toe follows style face plane');
  clearance(o,c,records[id]);
 }
 for(const toeKick of [true,false]){
  const p=appliance('fridge','fridge',{variant:'panel'});p.buildings[0].runs[0].style.toe_kick=toeKick;
  const o=draw(p,tier),c=o.calls[0],toe=toeKick?4:0;
  assert.equal(band(o,'doors',toe,68).length,2,'panelled fridge stiles follow toe line');
  assert.equal(band(o,'box',toe,90).filter(b=>b.z0===0&&b.z1*12>20).length,2,'panelled fridge gables follow toe line');
  assert.equal(band(o,'box',0,4).filter(b=>Math.abs(b.z1*12-21)<1e-4).length,toeKick?2:0,'panelled fridge toe closes beneath stiles');
  near(c.depth*12,23.25); // Slot starts in front of the back panel.
  clearance(o,c,records.fridge);
 }
 for(const panels of ['left','right','both','none']){
  const o=draw(appliance('fridge','fridge',{variant:'bare',panels}),tier);
  assert.equal(band(o,'doors',0,68).length,panels==='none'?0:panels==='both'?2:1,'stiles only at selected panel boundaries');
 }
 const free=appliance('fridge','fridgeTall',{variant:'bare',panels:'none'});
 near(runModelRecordPlacement(records.fridgeTall,draw(free,tier).calls[0]).fittedSize.y*12,80);
 assert.deepEqual(runModelFitMessages(free.buildings[0],free.buildings[0].runs[0],config.kit),[]);
 for(const panels of ['both','left','right','none'])for(const panelTop of [84,60]){
  const p=appliance('fridge','fridgeColumn',{variant:'bare',panels}),r=p.buildings[0].runs[0];
  r.uppers={bottom_in:30,height_in:panelTop-30};
  const o=draw(p,tier),fit=runModelRecordPlacement(records.fridgeColumn,o.calls[0]),cap=panels==='none'?108:Math.max(panelTop,70);
  near(fit.fittedSize.y*12,cap);
  assert.ok(o.boxes.every(b=>b.y1*12<=cap+1e-4),'stiles stay below panels');
  assert.ok(runModelFitMessages(p.buildings[0],r,config.kit).some(n=>n.includes(`shrunk to the ${cap} in slot`)));
 }
 const small=appliance('fridge','fridgeFull',{variant:'panel'});small.buildings[0].runs[0].uppers={bottom_in:54,height_in:30};
 assert.ok(runModelFitMessages(small.buildings[0],small.buildings[0].runs[0],config.kit).some(n=>n.includes('shrunk to')));
 for(const variant of ['panel','bare']){
  const p=appliance('fridge','fridge',{variant,upper:{type:'stacked',glass:'top'}});
  p.buildings[0].runs[0].style.crown=true;const o=draw(p,tier);
  assert.ok(o.boxes.every(b=>b.y1*12<=108+1e-4),'stacked fridge and crown stay inside ceiling');
  assert.ok(band(o,'box',105,108).length,'stacked crown spans within ceiling');
 }
 // Both shared lower builders must seat appliances identically on islands.
 for(const type of ['dishwasher','beverage_fridge']){
  const p=appliance(type,'washer'),r=p.buildings[0].runs[0];r.kind='island';r.host={floor:'room'};r.at=[10,10];
  const c=draw(p,tier).calls[0],fit=runModelRecordPlacement(records.washer,c);
  near((c.matrix.elements[13]+fit.bottom+fit.fittedSize.y)*12,34.5);
 }
 const fullOven=draw(plan('oven_tower','huge'),tier);
 assert.equal(band(fullOven,'box',89.25,90).length,1,'full-height oven has one top panel, no coincident shelf');
}
const stamp=p=>keyInputs({plan:p}).generator;
for(const type of ['fridge','dishwasher','beverage_fridge']){
 const p=appliance(type,'fridge');assert.ok(stamp(p).includes('+opening-fit-2'));assert.ok(!stamp(p).includes('+opening-fit-1'));
 for(const state of ['ghost','proposal']){p.buildings[0].runs[0].state=state;assert.ok(!stamp(p).includes('+opening-fit-2'));}
 delete p.buildings[0].runs[0].state;p.buildings[0].runs[0].host.wall='missing';assert.ok(!stamp(p).includes('+opening-fit-2'));
 const noModel=appliance(type,null);assert.ok(!stamp(noModel).includes('+opening-fit-2'));
}
assert.ok(!stamp(plan('oven_tower')).includes('+opening-fit-2'));
console.log('PASS appliance openings, legacy buffers, seating, fit notes and marker');
"""

LEGACY_PINS = {
    'high:bare': '5e0c719b914e39e52df6a9aa779229d07aac1c6dceae14914b1066731422cbf8',
    'high:barePanels': 'ca98c07b2ed5d4af4235b0f5f46a8684fdc43568d723b1d2417e7474803b04e9',
    'high:alcove': '09d8e0dacda0ff320a5ddb51ddf1149bfb0c70f7357f751be6fb0b84a410f816',
    'high:bareUpper': '3df41046554498a3dc237828bb87cdc43fdaf6a518df668b0251ec64683eb205',
    'high:bareStack': 'f104b13813f2328963684753d9b9235a677ce1907a840ba2e47dd5300c83fb1c',
    'high:panel': '8b22114249e8ac6800d37625c0e8ba9dc9c0bdca180c1fbd045955911e5adb23',
    'high:panelStack': '8b22114249e8ac6800d37625c0e8ba9dc9c0bdca180c1fbd045955911e5adb23',
    'high:dishwasher': 'ea9e06aff41f31fa4d4da3e91b867fd966c52ff6388a50eeb29a4ad5fbdbe36b',
    'high:beverage_fridge': 'ea9e06aff41f31fa4d4da3e91b867fd966c52ff6388a50eeb29a4ad5fbdbe36b',
    'low:bare': '5e0c719b914e39e52df6a9aa779229d07aac1c6dceae14914b1066731422cbf8',
    'low:barePanels': 'ca98c07b2ed5d4af4235b0f5f46a8684fdc43568d723b1d2417e7474803b04e9',
    'low:alcove': '148176ad5436cff43aa8bbf36c22edc885008c46073669bd4322ee93447c3955',
    'low:bareUpper': '68590e2d08ce7760ab76e91ab0a5f1262d975ec5f4e7744e2a8fb94db0355d50',
    'low:bareStack': '0c72e58bbf5fbd34cfede6626429a444452990568c33da6f329420107f556611',
    'low:panel': '8b22114249e8ac6800d37625c0e8ba9dc9c0bdca180c1fbd045955911e5adb23',
    'low:panelStack': '8b22114249e8ac6800d37625c0e8ba9dc9c0bdca180c1fbd045955911e5adb23',
    'low:dishwasher': 'ea9e06aff41f31fa4d4da3e91b867fd966c52ff6388a50eeb29a4ad5fbdbe36b',
    'low:beverage_fridge': 'ea9e06aff41f31fa4d4da3e91b867fd966c52ff6388a50eeb29a4ad5fbdbe36b',
}


COST_PINS = r"""
// Measured against c5398841 using these same invented demo records.
const applianceClosureCost={low:{fridge:132,dishwasher:60,beverage_fridge:60},
 high:{fridge:252,dishwasher:60,beverage_fridge:60}};
const applianceDemoBase={low:{triangles:1220,draws:12},high:{triangles:1580,draws:13}};
"""

CLOSURE_COST_DRIVER = PREFIX + CASES + COST_PINS + r"""
for(const [key,inches] of Object.entries({fridge:[33,68,26],dishwasher:[22.5,33,24],beverage:[23,32,23]})){
 const id='import-demo-appliance-'+key;records[id]={id,size:inches.map(v=>v*.0254)};rememberImport(records[id]);
}
for(const tier of ['low','high'])for(const type of ['fridge','dishwasher','beverage_fridge']){
 const p=structuredClone(config.demo),b=p.buildings[0],r=b.runs[0];b.runs=[r];r.elements=r.elements.filter(e=>e.type===type);
 const o=draw(p,tier),legacy=type==='fridge'?0:48; // Existing side panels and counter.
 assert.equal(o.triangles-legacy,applianceClosureCost[tier][type],type+' closure cost');
 console.log('APPLIANCE_CLOSURE_COST '+JSON.stringify({tier,type,triangles:o.triangles-legacy}));
}
"""

COST_DRIVER = COST_PINS + r"""
const {buildTwin,boxGeometry}=await import(file('static/twin/twin_generator.js'));
const {forgetImport,cachedModelRecord,disposeObject}=await import(file('static/twin/twin_library.js'));
const {bakeSource}=await import(file('static/twin/bake/source.js'));
const {createRunDrag}=await import(file('static/twin/run_drag.js'));
const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
const {runFrame}=await import(file('static/twin/kitchen_runs.js'));
window.chfBase='http://localhost/';
globalThis.ProgressEvent ||= class extends Event {constructor(t,o={}){super(t,o);Object.assign(this,o);}};
const originalFetch=globalThis.fetch,seen=new Set();
const records=Object.entries({fridge:[33,68,26],dishwasher:[22.5,33,24],beverage:[23,32,23],oven:[27,40,24]})
 .map(([key,inches])=>({id:key==='oven'?'demo-builtin-oven':'import-demo-appliance-'+key,kind:'model',model:'fixture.glb',files:{'fixture.glb':{}},
  size:[inches[2],inches[1],inches[0]].map(v=>v*.0254),fix:{turn:270}}));
globalThis.fetch=async input=>{
 const url=typeof input==='string'?input:input.url;
 if(url.startsWith('data:'))return originalFetch(input);
 if(url.endsWith('/twin/imports'))return new Response(JSON.stringify(records.filter(r=>r.id.startsWith('import-'))));
 for(const r of records){
  if(url.endsWith('/models/'+r.id))return new Response(JSON.stringify({...r,revision:1,parts:[],materials:{},extra:'not a placement input'}));
  if(url.includes(r.id+'/')){const key=r.id.split('-').at(-1);seen.add(key);return new Response(Buffer.from(config.glbs[key],'base64'),{headers:{'content-type':'model/gltf-binary'}});}
 }
 throw new Error('Unexpected appliance fixture fetch '+url);
};
const geometryHash=o=>{
 const h=createHash('sha256');const root=bakeSource(o.root);
 root.traverse(m=>{if(!m.isMesh||m.layers.isEnabled(31))return;h.update(m.userData.bakePart||'');
  for(const a of Object.values(m.geometry.attributes))h.update(Buffer.from(a.array.buffer));
  if(m.geometry.index)h.update(Buffer.from(m.geometry.index.array.buffer));});return h.digest('hex');
};
for(const tier of ['high','low']){
 for(const r of records)forgetImport(r.id);seen.clear();
 const p=structuredClone(config.demo),b=p.buildings[0],r=b.runs[0];
 assert.ok(records.slice(0,3).every(r=>!cachedModelRecord(r.id,config.kit)),'imports start cold');
 const o=buildTwin(p,config.kit,tier,{editableLevel:'synth-house:L1'}),before=o.buildings.get('synth-house').model;await o.ready;
 assert.deepEqual([...seen].sort(),['beverage','dishwasher','fridge']);
 const cost=kitchenStats(o.root,{tier});console.log('APPLIANCE_MODELS_DEMO_COST '+JSON.stringify(cost));
 if(!config.baseline){
  const base=applianceDemoBase[tier],closure=Object.values(applianceClosureCost[tier]).reduce((a,b)=>a+b,0);
  assert.deepEqual(cost,{triangles:base.triangles+closure,draws:base.draws,tier});
  assert.notEqual(o.buildings.get('synth-house').model,before,'cold records rebuild fitted cabinet');
  const parts=(o.pickObjects.get('synth-house:'+r.id)?.userData.partObjects||[]).map(r=>r.object);
  const imported=parts.filter(m=>m.userData.bakePart==='kitchen-run-model'),f=runFrame(b,r);
  for(const [index,H,bottom] of [[1,68,0],[2,33,1.5],[3,32,2.5]]){
   const ys=[],frontDepth=[],s=f.elements[index];
   for(const mesh of imported){mesh.updateWorldMatrix(true,false);const a=mesh.geometry.attributes.position;
    for(let i=0;i<a.count;i++){
     const v=new THREE.Vector3().fromBufferAttribute(a,i).applyMatrix4(mesh.matrixWorld).divideScalar(.3048);
     const along=r.at+(v.x-f.face[0])*f.along[0]+(-v.z-f.face[1])*f.along[1];
     if(along<s.lo_ft-1e-4||along>s.hi_ft+1e-4)continue;
     ys.push(v.y-f.floor);
     if(mesh.material.name==='Front door')frontDepth.push((v.x-f.face[0])*f.inward[0]+(-v.z-f.face[1])*f.inward[1]);
    }
   }
   assert.ok(Math.abs((Math.max(...ys)-Math.min(...ys))*12-H)<1e-3,'natural appliance height');
   assert.ok(Math.abs(Math.min(...ys)*12-bottom)<1e-3,'floor / under-counter seating');
   assert.ok(frontDepth.length&&Math.min(...frontDepth)>22/12,'invented front faces room');
  }
  const warm=buildTwin(p,config.kit,tier,{editableLevel:'synth-house:L1'});await warm.ready;
  assert.deepEqual(cost,kitchenStats(warm.root,{tier}));assert.equal(geometryHash(o),geometryHash(warm),'cold/warm bake geometry identical');
  const partsFor=id=>(o.pickObjects.get('synth-house:'+id)?.userData.partObjects||[]).map(r=>r.object);
  const drag=createRunDrag({building:b,run:r,parent:o.groups.levels['synth-house:L1'],parts,partsFor,boxGeometry,tier});
  assert.ok(drag);drag.preview(b);const fallback=[];drag.group.traverse(m=>{if(m.isMesh)fallback.push(m);});
  for(const slot of ['box','doors']){
   const ys=meshes=>meshes.filter(m=>m.userData.bakePart==='kitchen-run-'+slot).flatMap(m=>Array.from(m.geometry.attributes.position.array).filter((_,i)=>i%3===1)).sort((a,b)=>a-b);
   assert.deepEqual(ys(fallback),ys(parts),'drag parity '+slot);
  }
  drag.dispose();disposeObject(warm.root);
 }
 disposeObject(o.root);
}
if(!config.baseline){
 // Isolate each new cold slot: either alone must trigger the cabinet rebuild.
 for(const [type,variant] of [['fridge','panel'],['fridge','bare'],['dishwasher'],['beverage_fridge']]){
  for(const r of records)forgetImport(r.id);
  const p=structuredClone(config.demo),b=p.buildings[0];b.runs[0].elements=b.runs[0].elements.filter(e=>e.type===type);
  if(variant)b.runs[0].elements[0].variant=variant;
  const o=buildTwin(p,config.kit,'low'),before=o.buildings.get('synth-house').model;await o.ready;
  assert.notEqual(o.buildings.get('synth-house').model,before,type+' cold import rebuilds');disposeObject(o.root);
 }
 forgetImport('demo-builtin-oven');
 const kit=structuredClone(config.kit),rec=records.at(-1);kit.manifest[rec.id]=rec;
 const p=structuredClone(config.demo),b=p.buildings[0];b.runs[0].elements=[{type:'oven_tower',width_in:30,model:rec.id,upper:{type:'none'}}];
 const first=buildTwin(p,kit,'low'),before=first.buildings.get('synth-house').model;await first.ready;
 assert.equal(first.buildings.get('synth-house').model,before,'extra API record fields do not rebuild a manifest-sized oven');disposeObject(first.root);
 console.log('PASS cold/warm appliance geometry, production seating, drag and manifest rebuild key');
}
"""


def config():
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    return {'kit': kit, 'legacyPins': LEGACY_PINS}


def demo_config():
    sys.path.insert(0, str(ROOT))
    from tools.demo_seed import kitchen_appliance_models_demo_model, demo_kitchen_model_glb
    from services.twin_model_bridge import flatten
    return {**config(), 'demo': flatten(kitchen_appliance_models_demo_model()),
            'glbs': {key: base64.b64encode(demo_kitchen_model_glb(size, 90)).decode('ascii')
                     for key, size in [('fridge', (33, 68, 26)), ('dishwasher', (22.5, 33, 24)),
                                       ('beverage', (23, 32, 23)), ('oven', (27, 40, 24))]}}


if __name__ == '__main__':
    result = run(DRIVER, config())
    if result:
        sys.exit(result)
    demo = demo_config()
    result = run(CLOSURE_COST_DRIVER, demo)
    if result:
        sys.exit(result)
    sys.exit(run(COST_DRIVER, demo))
