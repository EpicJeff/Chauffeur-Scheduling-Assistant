"""Model-driven cabinet openings, on invented metadata and GLBs only."""
import json
import base64
from pathlib import Path
import sys

from twin_live_node_rig import run

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r"""
const {mergeGeometries}=await import('three/addons/utils/BufferGeometryUtils.js');
const {buildKitchenRuns}=await import(file('static/twin/kitchen_run_geometry.js'));
const {runModelRecordPlacement,runModelFitMessages}=await import(file('static/twin/run_model_fit.js'));
const {rememberImport}=await import(file('static/twin/twin_library.js'));
const {runError}=await import(file('static/twin/kitchen_runs.js'));
const {keyInputs}=await import(file('static/twin/bake/key_inputs.js'));
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-5,`${a} != ${b}`);
function plan(type='oven_tower',id='short',extra={}) {
 const outline=[[0,0],[32,0],[32,28],[0,28]];
 return {units:'ft',site:{terraces:[]},materials:{},buildings:[{id:'b',position:[0,0],base:0,materials:{},
  levels:[{id:'L',elevation:0,ceiling:9,outline}],rooms:[{id:'room',level:'L',polygon:outline}],
  walls:[{id:'south',level:'L',from:[0,0],to:[32,0],height:9,thickness:.5}],
  openings:[],items:[],fixtures:[],stairs:[],roof:{sections:[]},
  runs:[{id:'run:0',host:{wall:'south',side:'left'},at:20,style:{door:'slab',hardware:'none'},
   elements:[type==='microwave'?{type:'range',width_in:30,upper:{type,model:id}}:
    {type,width_in:30,model:id,upper:{type:'none'},...extra}]}]}]};
}
const records={};
// Huge shrinks by 5/6 into the 73.25 inch slot; its 3.75 inch stiles are
// exactly representable in float32, keeping the existing bounds tolerance.
for(const [id,inches] of Object.entries({short:[27,40,24],tall:[29,72,24],fractional:[29,72.3,24],wide:[60,100,24],huge:[27,87.9,24],narrow:[18,40,24],rail:[27,63,24],micro:[24,15,16],microRail:[24,33,16],microBoundary:[24,32,16],microHuge:[24,48,16],wine:[24,60,24],wineRail:[27,87,24],wineHuge:[27,100,24],none:null})){
 const r={id,kind:'model',model:'fixture.glb',files:{'fixture.glb':{}},...(inches?{size:inches.map(v=>v*.0254)}:{})};records[id]=r;rememberImport(r);
}
function draw(p,tier='low',probeOnly=false){
 const b=p.buildings[0],r=b.runs[0],parts=[],calls=[],finish=new THREE.MeshStandardMaterial();
 assert.equal(runError(b,r),null);
 const ctx={THREE,boxGeometry:(...v)=>new THREE.BoxGeometry(...v),
  bakeMatrix(g,m){g.computeBoundingBox();g.userData.localBounds ||= g.boundingBox.clone();return g.applyMatrix4(m);},
  mergeParts(gs){const ni=gs.map(g=>g.index?g.toNonIndexed():g),out=mergeGeometries(ni);out.userData.bounds=gs.map(g=>g.userData.localBounds);return out;},
  mesh(parent,g,m,_a,_b,_c,slot){parts.push({slot:slot.replace('kitchen-run-',''),bounds:g.userData.bounds,g});const o=new THREE.Mesh(g,m);parent.add(o);return o;},
  tagPart:o=>o,mat:()=>finish,kindMat:()=>finish,kindRef:()=>null,surfaceRef:()=>null,use(){},batch(){},dark:finish,glass:finish,red:()=>finish,
  buildApplianceModel(slot){if(!slot.measureOnly){calls.push(slot);if(probeOnly)return;}return runModelRecordPlacement(records[slot.element.model],slot);}};
 buildKitchenRuns(ctx,{building:b,runs:b.runs,level:b.levels[0],group:new THREE.Group(),tier});
 const boxes=parts.flatMap(p=>p.bounds.map(v=>({slot:p.slot,x0:v.min.x,x1:v.max.x,y0:v.min.y,y1:v.max.y,z0:v.min.z,z1:v.max.z})));
 const hash=createHash('sha256');for(const p of parts){hash.update(p.slot);for(const a of Object.values(p.g.attributes))hash.update(Buffer.from(a.array.buffer));if(p.g.index)hash.update(Buffer.from(p.g.index.array.buffer));}
 return {boxes,calls,parts,hash:hash.digest('hex'),triangles:parts.reduce((n,p)=>n+(p.g.index?.count??p.g.attributes.position.count)/3,0),draws:parts.length};
}
const legacyPins={};
for(const tier of ['high','low'])for(const type of ['oven_tower','wine_column','microwave']){
 const o=draw(plan(type,'none'),tier);legacyPins[tier+':'+type]=o.hash;
}
console.log('NO_SIZE_HASHES '+JSON.stringify(legacyPins));
assert.deepEqual(legacyPins,config.legacyPins,'no-size geometry remains byte identical');
for(const tier of ['high','low']){
 for(const variant of ['oven_micro','double_oven'])for(const id of ['short','narrow','rail','tall','huge']){
  const p=plan('oven_tower',id,{variant}),o=draw(p,tier),c=o.calls[0],fit=runModelRecordPlacement(records[id],c);
  const low=id==='tall'?17.25:id==='huge'?16:24,H=Math.min(records[id].size[1]/.0254,89.25-low);
  near(c.matrix.elements[13]*12,low);near(fit.size.y*fit.scale*.3048,H);
  const hi=low+H,side=(30-fit.size.x*fit.scale*.3048)/2;
  const stiles=o.boxes.filter(b=>b.slot==='doors'&&Math.abs(b.y0*12-low)<1e-5&&Math.abs(b.y1*12-hi)<1e-5);
  assert.equal(stiles.length,2);for(const s of stiles){near((s.x1-s.x0)*12,side);near(s.z0*12,23.25);near(s.z1*12,24);}
  assert.equal(o.boxes.filter(b=>b.slot==='box'&&Math.abs(b.y0*12-4)<1e-5&&Math.abs(b.y1*12-90)<1e-5).length,3,'continuous gables and back');
  for(const [y0,y1] of [[low-.75,low],[hi,Math.min(hi+.75,90)]])
   assert.ok(o.boxes.some(b=>b.slot==='box'&&Math.abs(b.y0*12-y0)<1e-5&&Math.abs(b.y1*12-y1)<1e-5),'model support shelf');
  assert.ok(hi<=89.25+1e-5,'model stays below top panel');
  assert.ok(o.boxes.some(b=>b.slot==='box'&&Math.abs(b.y0*12-89.25)<1e-5&&Math.abs(b.y1*12-90)<1e-5),'top panel remains above model');
  const upper=o.boxes.filter(b=>b.slot==='doors'&&b.y0*12>=hi-1e-5&&b.y1*12<=90+1e-5);
  if(90-hi>0)assert.ok(upper.length,'closed above model');
  if(id==='rail')assert.ok(upper.some(b=>Math.abs(b.y0*12-hi)<1e-5&&Math.abs(b.y1*12-90)<1e-5),'under four inches is a rail');
  if(id==='short')assert.equal(upper.length,2,'space above has two doors');
  const notes=runModelFitMessages(p.buildings[0],p.buildings[0].runs[0],config.kit);
  if(low<24)assert.ok(notes.includes(`Oven tower lower cabinet drops to ${Math.round(low*2)/2} in for the oven model.`));
  else assert.deepEqual(notes,[]);
  assert.equal(notes.some(n=>n.includes('shrunk to')),id==='huge');
 }
 for(const [type,id,low,H] of [['wine_column','wine',0,60],['wine_column','wineRail',0,87],['microwave','micro',54,15],['microwave','microRail',54,33],['microwave','microBoundary',54,32]]){
  const p=plan(type,id),o=draw(p,tier),c=o.calls.find(c=>c.element.model===id);near(c.matrix.elements[13]*12,low);
  assert.ok(o.boxes.some(b=>b.slot==='doors'&&Math.abs(b.y0*12-low)<1e-5&&Math.abs(b.y1*12-low-H)<1e-5),'side stiles follow model');
  assert.equal(o.boxes.filter(b=>b.slot==='box'&&Math.abs(b.y0*12-low)<1e-5&&Math.abs(b.y1*12-90)<1e-5).length,3,'continuous upper carcass');
  if(type==='microwave')assert.ok(o.boxes.filter(b=>['box','doors'].includes(b.slot)).every(b=>b.y0*12>=low-1e-5),'microwave cabinet never hangs below the upper bottom');
  const above=o.boxes.filter(b=>b.slot==='doors'&&b.y0*12>=low+H-1e-5&&b.y1*12<=90+1e-5);
  assert.ok(above.length);
  if(id.endsWith('Rail'))assert.ok(above.some(b=>Math.abs(b.y0*12-low-H)<1e-5&&Math.abs(b.y1*12-90)<1e-5),'short band is a rail');
  else assert.equal(above.length,2,'four inches or more has two doors');
  assert.deepEqual(runModelFitMessages(p.buildings[0],p.buildings[0].runs[0],config.kit),[]);
 }
 for(const [type,id,low] of [['wine_column','wineHuge',0],['microwave','microHuge',54]]){
  const p=plan(type,id),o=draw(p,tier),c=o.calls[0],fit=runModelRecordPlacement(records[id],c);
  near(c.matrix.elements[13]*12+fit.fittedSize.y*12,89.25);
  assert.ok(o.boxes.some(b=>b.slot==='box'&&Math.abs(b.y0*12-89.25)<1e-5&&Math.abs(b.y1*12-90)<1e-5),'cap shelf closes above a full-height model');
  assert.ok(o.boxes.filter(b=>['box','doors'].includes(b.slot)).every(b=>b.y0*12>=low-1e-5),'carcass stays inside cabinet bounds');
 }
 for(const type of ['oven_tower','wine_column','microwave']){
  const p=plan(type,type==='microwave'?'micro':type==='wine_column'?'wine':'short');
  assert.equal(draw(p,tier,true).hash,draw(p,tier).hash,'draw provider may omit its return after a valid probe');
 }
 const almost=structuredClone(records.short);almost.id='almost';almost.size[0]=29.9*.0254;records.almost=almost;
 assert.equal(draw(plan('oven_tower','almost'),tier).boxes.filter(b=>b.slot==='doors'&&Math.abs(b.y0*12-24)<1e-5&&Math.abs(b.y1*12-64)<1e-5).length,0,'skip stiles below 1/16 inch');
 const stacked=plan('oven_tower','tall',{upper:{type:'stacked'}}),so=draw(stacked,tier);
 near(so.calls[0].matrix.elements[13]*12,17.25);near(so.calls[0].height*12,72);
 assert.deepEqual(runModelFitMessages(stacked.buildings[0],stacked.buildings[0].runs[0],config.kit),['Oven tower lower cabinet drops to 17.5 in for the oven model.']);
 for(const type of ['oven_tower','wine_column','microwave']){
  records.invalid={id:'invalid',size:[1,0,1]};
  assert.equal(draw(plan(type,'invalid'),tier).hash,legacyPins[tier+':'+type]);
 }
 assert.equal(draw(plan('oven_tower','short',{variant:'double_oven'}),tier).hash,
  draw(plan('oven_tower','short',{variant:'oven_micro'}),tier).hash,'sized models ignore the procedural variant');
 const noToe=plan('oven_tower','huge');noToe.buildings[0].runs[0].style.toe_kick=false;
 near(draw(noToe,tier).calls[0].matrix.elements[13]*12,12);
 const fractional=plan('oven_tower','fractional');
 assert.deepEqual(runModelFitMessages(fractional.buildings[0],fractional.buildings[0].runs[0],config.kit),['Oven tower lower cabinet drops to 17 in for the oven model.']);
 const wide=plan('oven_tower','wide');near(draw(wide,tier).calls[0].matrix.elements[13]*12,24);
 assert.deepEqual(runModelFitMessages(wide.buildings[0],wide.buildings[0].runs[0],config.kit),['Oven tower model is 60 in wide; shrunk to the 30 in slot.']);
}
const stamp=p=>keyInputs({plan:p}).generator.includes('+opening-fit-1');
for(const type of ['oven_tower','wine_column','microwave']){
 const p=plan(type);assert.equal(stamp(p),true);
 for(const state of ['ghost','proposal']){p.buildings[0].runs[0].state=state;assert.equal(stamp(p),false);}
 delete p.buildings[0].runs[0].state;p.buildings[0].runs[0].host.wall='missing';assert.equal(stamp(p),false);
}
assert.equal(stamp(plan('range')),false);
console.log('PASS model openings, fit messages, legacy buffers and bake marker');
"""

COST_DRIVER = r"""
const {buildTwin,boxGeometry}=await import(file('static/twin/twin_generator.js'));
const {createRunDrag}=await import(file('static/twin/run_drag.js'));
const {forgetImport,cachedModelRecord,disposeObject}=await import(file('static/twin/twin_library.js'));
const {bakeSource}=await import(file('static/twin/bake/source.js'));
const {kitchenStats}=await import(file('static/twin/kitchen_cost.js'));
const {runFrame}=await import(file('static/twin/kitchen_runs.js'));
window.chfBase='http://localhost/';
globalThis.ProgressEvent ||= class extends Event {constructor(t,o={}){super(t,o);Object.assign(this,o);}};
const originalFetch=globalThis.fetch,seen=new Set();
const records=[];
for(const [key,inches] of [['short',[27,40,24]],['tall',[29,54,24]]])records.push({
 id:'import-demo-oven-'+key,kind:'model',model:'fixture.glb',files:{'fixture.glb':{}},
 size:[inches[2],inches[1],inches[0]].map(v=>v*.0254),fix:{turn:270}});
globalThis.fetch=async input=>{
 const url=typeof input==='string'?input:input.url;
 if(url.startsWith('data:'))return originalFetch(input);
 if(url.endsWith('/twin/imports'))return new Response(JSON.stringify(records));
 for(const key of ['short','tall'])if(url.includes('import-demo-oven-'+key+'/')){
  seen.add(key);return new Response(Buffer.from(config.glbs[key],'base64'),{headers:{'content-type':'model/gltf-binary'}});
 }
 throw new Error('Unexpected oven fixture fetch '+url);
};
for(const tier of ['high','low'])for(const neighbours of [false,true]){
 for(const record of records)forgetImport(record.id);
 seen.clear();
 const p=structuredClone(config.demo),b=p.buildings[0];if(!neighbours)b.runs=b.runs.slice(0,1);
 const r=b.runs[0],f=runFrame(b,r);
 assert.ok(records.every(r=>!cachedModelRecord(r.id,config.kit)),'demo imports start cold');
 const o=buildTwin(p,config.kit,tier,{editableLevel:'synth-house:L1'});await o.ready;
 assert.deepEqual([...seen].sort(),['short','tall'],'both real GLBs were loaded');
 const parts=(o.pickObjects.get('synth-house:'+r.id)?.userData.partObjects||[]).map(r=>r.object);
 const imported=parts.filter(o=>o.userData.bakePart==='kitchen-run-model');
 assert.ok(imported.length>=2,'production entry point emitted both models');
 // The coloured front faces the room and retains the recorded height.
 for(const [index,H] of [[0,40],[1,54]]){
  const model=imported,s=f.elements[index];
  const ys=[],frontDepth=[];
  for(const mesh of model){mesh.updateWorldMatrix(true,false);const a=mesh.geometry.attributes.position;
   for(let i=0;i<a.count;i++){
    const v=new THREE.Vector3().fromBufferAttribute(a,i).applyMatrix4(mesh.matrixWorld).divideScalar(.3048);
    const along=r.at+(v.x-f.face[0])*f.along[0]+(-v.z-f.face[1])*f.along[1];
    if(along<s.lo_ft-1e-4||along>s.hi_ft+1e-4)continue;
    ys.push(v.y-f.floor);
    if(mesh.material.name==='Front door')frontDepth.push((v.x-f.face[0])*f.inward[0]+(-v.z-f.face[1])*f.inward[1]);
   }
  }
  assert.ok(Math.abs((Math.max(...ys)-Math.min(...ys))*12-H)<1e-3,'full model height through production build');
  assert.ok(frontDepth.length&&Math.min(...frontDepth)>22/12,'invented front faces the room');
 }
 const cost=kitchenStats(o.root,{tier});
 if(!neighbours)assert.deepEqual(cost,{triangles:tier==='high'?1464:984,draws:tier==='high'?8:7,tier});
 else assert.deepEqual(cost,{triangles:tier==='high'?1992:1152,draws:tier==='high'?10:9,tier});
 console.log('OVEN_MODELS_DEMO_COST '+JSON.stringify({neighbours,...cost}));
 const warm=buildTwin(p,config.kit,tier,{editableLevel:'synth-house:L1'});await warm.ready;
 const bakeCounts=o=>{const root=bakeSource(o.root);let meshes=0,triangles=0;root.traverse(m=>{if(m.isMesh&&!m.layers.isEnabled(31)){meshes++;triangles+=(m.geometry.index?.count??m.geometry.attributes.position.count)/3;}});return {meshes,triangles};};
 assert.deepEqual(cost,kitchenStats(warm.root,{tier}),'cold demo matches warm render cost');
 assert.deepEqual(bakeCounts(o),bakeCounts(warm),'cold demo matches warm bake counts');
 disposeObject(warm.root);
 // Keep the original drag parity check scoped to the two-tower fixture;
 // the capture scene's abutting bases also join the drag fallback group.
 if(neighbours){disposeObject(o.root);continue;}
 const partsFor=id=>(o.pickObjects.get('synth-house:'+id)?.userData.partObjects||[]).map(r=>r.object);
 const drag=createRunDrag({building:b,run:r,parent:o.groups.levels['synth-house:L1'],parts,partsFor,boxGeometry,tier});
 assert.ok(drag);drag.preview(b);
 for(const slot of ['box','doors']){
  const ys=meshes=>meshes.filter(m=>m.userData.bakePart==='kitchen-run-'+slot)
   .flatMap(m=>Array.from(m.geometry.attributes.position.array).filter((_,i)=>i%3===1)).sort((a,b)=>a-b);
  const fallback=[];drag.group.traverse(m=>{if(m.isMesh)fallback.push(m);});
  assert.deepEqual(ys(fallback),ys(parts),'drag fallback preserves fitted '+slot);
 }
 drag.dispose();
 disposeObject(o.root);
}
"""


def demo_config():
    sys.path.insert(0, str(ROOT))
    from tools.demo_seed import kitchen_oven_models_demo_model, demo_kitchen_model_glb
    from services.twin_model_bridge import flatten
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    return {'kit': kit, 'demo': flatten(kitchen_oven_models_demo_model()),
            'glbs': {key: base64.b64encode(demo_kitchen_model_glb(size, 90)).decode('ascii')
                     for key, size in [('short', (27, 40, 24)), ('tall', (29, 54, 24))]}}


if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {}
    result = run(DRIVER, {'kit': kit, 'legacyPins': {'high:oven_tower': 'b8cbc8ff1e8aa13f58e44d606bd9a761a401ffe8f6ffd6ab8d3a989ef7975df6', 'high:wine_column': 'ff1aeddcbd981e1351eff9c662b20894c1fc2f07da13292f2aff428dfca15226', 'high:microwave': '85e4f9ed3a3e65851c3336aa92425f715dc45004f96c501919703c631e48c80f', 'low:oven_tower': 'c74bbb03fa58499fcfedb6c050f0c38a75e9b331fe8c0a23fb2d2731ef301028', 'low:wine_column': '055be03ff97f098f3301a68bbe80694603db37b80ae7dd797e902ef804a9c049', 'low:microwave': '531cdab2f65f192c6b76b62138d93d05ad9b495803046ce7bf4fa3c259918724'}})
    if result:
        sys.exit(result)
    sys.exit(run(COST_DRIVER, demo_config()))
