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
CASES = r"""
const cases=[['bare','fridge',{variant:'bare',panels:'none'}],['barePanels','fridge',{variant:'bare'}],
 ['alcove','fridge',{variant:'bare',alcove:true,upper:{type:'cabinet'}}],
 ['bareUpper','fridge',{variant:'bare',upper:{type:'cabinet'}}],
 ['bareStack','fridge',{variant:'bare',upper:{type:'stacked'}}],
 ['panel','fridge',{variant:'panel'}],['panelStack','fridge',{variant:'panel',upper:{type:'stacked'}}],
 ['dishwasher','dishwasher',{}],['beverage_fridge','beverage_fridge',{}]];
const appliance=(type,id,extra={})=>plan(type,id,{width_in:type==='fridge'?36:24,...extra});
for(const [id,inches] of Object.entries({fridge:[33,68,26],fridgeRail:[33,87,26],fridgeFull:[36,100,26],
 fridgeTall:[33,80,26],washer:[22.5,33,24],drink:[23,32,23],tooTall:[22.5,40,24],tooWide:[48,32,24]})){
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
assert.deepEqual(pins,config.legacyPins,'unsized/invalid records preserve legacy buffers');
const band=(o,slot,y0,y1)=>o.boxes.filter(b=>b.slot===slot&&Math.abs(b.y0*12-y0)<1e-4&&Math.abs(b.y1*12-y1)<1e-4);
for(const tier of ['high','low']){
 for(const type of ['dishwasher','beverage_fridge'])for(const id of [type==='dishwasher'?'washer':'drink','tooTall','tooWide']){
  const p=appliance(type,id),o=draw(p,tier),c=o.calls[0],fit=runModelRecordPlacement(records[id],c);
  near((c.matrix.elements[13]+fit.bottom+fit.fittedSize.y)*12,34.5);
  const bottom=34.5-fit.fittedSize.y*12,side=(24-fit.fittedSize.x*12)/2;
  const stiles=band(o,'doors',0,34.5).filter(b=>Math.abs(b.z0*12-23.25)<1e-4);assert.equal(stiles.length,side>=1/16?2:0);
  for(const b of stiles){near((b.x1-b.x0)*12,side);near(b.z0*12,23.25);near(b.z1*12,24);}
  const toe=band(o,'box',0,bottom).filter(b=>Math.abs(b.z1*12-21)<1e-4);
  assert.equal(toe.length,bottom>1e-4?1:0,'toe panel closes down to floor at setback');
  if(toe.length)near((toe[0].z1-toe[0].z0)*12,.75);
  assert.equal(band(o,'box',0,34.5).length,3,'continuous carcass and back');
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
  const stiles=band(o,'doors',0,height);
  assert.equal(stiles.length,name==='bare'||side<1/16?0:2,name+' stiles');
  for(const b of stiles)near((b.x1-b.x0)*12,side);
  const upper=o.boxes.filter(b=>b.slot==='doors'&&b.y0*12>=height-1e-4&&b.y1*12<=108+1e-4);
  if(['bare','barePanels'].includes(name))assert.equal(upper.length,0,'no new cabinet without an upper');
  else{
   assert.ok(upper.length,name+' closes above');
   assert.ok(o.boxes.some(b=>b.slot==='box'&&b.z0*12<1e-4&&Math.abs(b.z1*12-.75)<1e-4&&b.y0*12<=height+1e-4&&b.y1*12>=height+1e-4),'back closes band at model top');
   if(id==='fridgeRail'&&!name.endsWith('Stack'))assert.ok(band(o,'doors',height,90).length,'short gap uses a rail');
  }
  if(name==='panel')assert.equal(band(o,'box',0,90).length,3,'panelled fridge gables and back');
  if(id==='fridge')near(height,68);
  assert.equal(draw(p,tier,true).hash,o.hash);
 }
 for(const panels of ['left','right','both','none']){
  const o=draw(appliance('fridge','fridge',{variant:'bare',panels}),tier);
  assert.equal(band(o,'doors',0,68).length,panels==='none'?0:panels==='both'?2:1,'stiles only at selected panel boundaries');
 }
 const free=appliance('fridge','fridgeTall',{variant:'bare',panels:'none'});
 near(runModelRecordPlacement(records.fridgeTall,draw(free,tier).calls[0]).fittedSize.y*12,80);
 assert.deepEqual(runModelFitMessages(free.buildings[0],free.buildings[0].runs[0],config.kit),[]);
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
    'high:bare': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
    'high:barePanels': '6c6a4643fa0c429ec325d75bcadd71148978ad59b27e9cb9668bd73bd63552a4',
    'high:alcove': '86ab26caaf271f111f1574b7d78762b526474391e409ab342f3e3b8890f1f720',
    'high:bareUpper': '0dd8b2a869aa7cb45202e134bd41b8b3ae1d377d97790f9b973ee0bc43b4c72e',
    'high:bareStack': '9d28e7609c8c0d27d9d3a40eeadf08ec3c868654d3de48bc5b976d3aaea77ff3',
    'high:panel': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
    'high:panelStack': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
    'high:dishwasher': 'b779fa453bffd438f179d4f061ab2cc14e96cd67f5880c1ec0a18d03101f863b',
    'high:beverage_fridge': 'b779fa453bffd438f179d4f061ab2cc14e96cd67f5880c1ec0a18d03101f863b',
    'low:bare': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
    'low:barePanels': '6c6a4643fa0c429ec325d75bcadd71148978ad59b27e9cb9668bd73bd63552a4',
    'low:alcove': '5a8e281691ea486925a989f62c1d0142b3064bd03d84e9a24ac540f55b43194c',
    'low:bareUpper': 'fc97650316be025e7560901654cd8cc20ebbd7f71faa75d173919f3d4bbd3ac9',
    'low:bareStack': 'd2bd512a8db1d33faaeb60bcbfee490f187183b8ab73bbd1e8124b601b3dbbe7',
    'low:panel': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
    'low:panelStack': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
    'low:dishwasher': 'b779fa453bffd438f179d4f061ab2cc14e96cd67f5880c1ec0a18d03101f863b',
    'low:beverage_fridge': 'b779fa453bffd438f179d4f061ab2cc14e96cd67f5880c1ec0a18d03101f863b',
}


COST_DRIVER = r"""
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
  assert.deepEqual(cost,{triangles:tier==='high'?1952:1472,draws:tier==='high'?13:12,tier});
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
    sys.exit(run(COST_DRIVER, demo_config()))
