"""Invented two-part mirrors through the real loader, run router and patch adoption."""
import json
from pathlib import Path
import sys
from twin_live_node_rig import run

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r'''
const {buildOpeningPatch,buildTwin}=await import(file('static/twin/twin_generator.js'));
const {createReflectionProbes}=await import(file('static/twin/reflection_probes.js'));
const {installOpeningPatch}=await import(file('static/twin/opening_patch.js'));
const lib=await import(file('static/twin/twin_library.js'));
const {BUILTIN_LOOKS,builtinAlphaMode}=await import(file('static/twin/surface_kinds.js'));
const {materialCastsShadow,occluderInputs}=await import(file('static/twin/model_parts.js'));
const {keyInputs}=await import(file('static/twin/bake/key_inputs.js'));
assert.deepEqual(BUILTIN_LOOKS.mirror,{color:'#fafbfc',opacity:1,roughness:.03,metalness:1});
assert.equal(builtinAlphaMode('mirror'),'opaque');assert.ok(materialCastsShadow(null,'mirror'));
globalThis.ProgressEvent ||= class extends Event {constructor(t,o={}){super(t,o);Object.assign(this,o);}};
window.chfBase='http://localhost/';
const nativeFetch=globalThis.fetch,fixtures=new Map();
function fixture(id,lod,look='mirror'){
 const g=new THREE.BoxGeometry(.5,1,.001).translate(0,.5,0).toNonIndexed(),pos=g.attributes.position.array;
 const data=Buffer.from(pos.buffer).toString('base64');
 const gltf=JSON.stringify({asset:{version:'2.0'},scene:0,scenes:[{nodes:[0,1]}],nodes:[{mesh:0},{mesh:1,translation:[.27,0,0]}],
  materials:[{name:'Pane'},{name:'Frame',pbrMetallicRoughness:{baseColorFactor:[.2,.1,.05,1],roughnessFactor:.8}}],
  meshes:[0,1].map(material=>({primitives:[{attributes:{POSITION:0},material}]})),
  buffers:[{uri:'data:application/octet-stream;base64,'+data,byteLength:pos.byteLength}],bufferViews:[{buffer:0,byteLength:pos.byteLength}],
  accessors:[{bufferView:0,componentType:5126,count:pos.length/3,type:'VEC3',min:[-.25,0,-.0005],max:[.25,1,.0005]}]});
 const record={id,kind:'model',model:'original.gltf',files:{'original.gltf':{},...(lod?{'lod1.glb':{},'lod2.glb':{}}:{})},
  ...(lod?{lods:[{name:'lod1.glb',revision:1},{name:'lod2.glb',revision:1}]}:{}),
  parts:[{key:'Pane',has_uv:false,opaque:false},{key:'Frame',has_uv:false,opaque:true}],materials:look?{Pane:{material:look}}:{}};
 fixtures.set(id,gltf);lib.rememberImport(record);g.dispose();return record;
}
globalThis.fetch=async input=>{
 const url=typeof input==='string'?input:input?.url||String(input);
 if(url.startsWith('data:'))return nativeFetch(input);
 for(const [id,data] of fixtures)if(url.includes(id+'/'))return new Response(data,{headers:{'content-type':'model/gltf+json'}});
 throw Error('Unexpected mirror test fetch '+url);
};
const records=[fixture('import-mirror-plain',false),fixture('import-mirror-lod',true),fixture('import-mirror-original',false,null),fixture('import-mirror-original-lod',true,null)];
const meshes=root=>{const rows=[];root.traverse(o=>{if(o.isMesh)rows.push(o);});return rows;};
const standalone=await lib.loadModel(records[0].id,config.kit,undefined,{editor:true});
const pane=meshes(standalone).find(o=>o.userData.partKey==='Pane');assert.ok(pane);
assert.equal(pane.material.userData.bakeMaterialId,'mirror');assert.equal(pane.material.metalness,1);assert.equal(pane.material.roughness,.03);
assert.equal(pane.material.userData.reflection,undefined,'ordinary room copies keep environment-lit builtin');
assert.equal(JSON.parse(occluderInputs(records[0])).shadow,'11','transparent authored pane becomes opaque');
assert.equal(occluderInputs({...records[0],materials:{}}),'','untouched source keeps key');
function plan(id,type='mirror',own=false){
 const outline=[[0,0],[40,0],[40,30],[0,30]];
 return {units:'ft',site:{terraces:[]},materials:{},buildings:[{id:'b',position:[0,0],rotation:0,base:0,materials:{},
 levels:[{id:'L',elevation:0,ceiling:10,outline}],rooms:[{id:'room',level:'L',polygon:outline}],
 walls:[{id:'wall',level:'L',from:[0,0],to:[40,0],height:10,thickness:.5}],openings:[],items:[],fixtures:[],stairs:[],roof:{sections:[]},
 runs:[{id:'run:0',kind:'bath',host:{wall:'wall',side:'left'},at:10,...(own?{materials:{mirror:{id:'owner-mirror'}}}:{}),
 elements:[{type:'vanity',width_in:36,upper:{type,model:id}},{type:'vanity',width_in:36,upper:{type:'mirror'}}]}]}]};
}
function build(p,tier){return buildOpeningPatch(p,p.buildings[0],['wall'],config.kit,tier,{viewing:true,editableLevel:'b:L'});}
function parts(out){return (out.pickObjects.get('b:run:0')?.userData.partObjects||[]).map(r=>r.object);}
function cost(out){let draws=0,tris=0;out.root.updateMatrixWorld(true);
 // Count one active detail level, as the renderer does after LOD.update().
 out.root.traverse(o=>{if(o.isLOD)o.levels.forEach((l,i)=>{l.object.visible=i===0;});});
 out.root.traverseVisible(o=>{
 if(o.isMesh&&!o.layers.isEnabled(31)){draws+=o.geometry.groups.length||1;tris+=(o.geometry.index?.count??o.geometry.attributes.position.count)/3;}
 });return {draws,tris};}
const costs=[];
for(const tier of ['high','medium','low'])for(const spec of records)for(const adopted of [false,true])for(const type of ['mirror','medicine'])for(const own of [false,true]){
 const p=plan(spec.id,type,own);let live;
 if(adopted){const empty=structuredClone(p);delete empty.buildings[0].runs[0].elements[0].upper.model;live=build(empty,tier);await live.ready;}
 const out=build(p,tier);
 if(adopted){assert.equal(out.pendingFireplaceModels.size,1);installOpeningPatch(live,out,new Set(['b:run:0']));}
 await out.ready;
 const all=parts(live||out),plate=all.find(o=>o.userData.bakePart==='kitchen-run-mirror');assert.ok(plate,'builtin comparison plate '+JSON.stringify({tier,id:spec.id,adopted,type,own,parts:all.map(o=>[o.userData.bakePart,o.userData.partKey])}));
 const model=all.filter(o=>o.userData.partKey==='Pane'),frame=all.filter(o=>o.userData.partKey==='Frame');
 assert.ok(model.length&&frame.length,'both authored parts survive');
 for(const o of model){
  if(spec.materials.Pane){assert.equal(o.material,plate.material,`${tier} ${spec.id} ${adopted}: exact slot finish`);
   assert.equal(o.material.userData.reflection?.kind,tier==='low'?undefined:'mirror');
   if(tier!=='low')assert.equal(o.material.userData.reflection.owner,'b:room');
   if(own)assert.equal(o.material.color.getHexString(),'e1e2e3');
  }else{assert.equal(o.material.name,'Pane');assert.notEqual(o.material,plate.material,'no mirror part is unchanged');}
 }
 for(const o of frame){assert.equal(o.material.name,'Frame');assert.notEqual(o.material,plate.material);}
 if(spec.materials.Pane&&!adopted&&!own){
  // The custom model alone must discover and bind the room probe. No plate
  // exists in this root, so registration cannot pass on the plate's behalf.
  const root=new THREE.Group(),scene=new THREE.Scene();root.add(new THREE.Mesh(model[0].geometry,model[0].material));scene.add(root);
  const probes=createReflectionProbes({scene,renderer:{},tier});probes.rebuild(p,root);
  if(tier==='low')assert.equal(probes.info().probes.length,0);
  else {const binding=model[0].material.userData.reflection;assert.ok(binding.objects.size);assert.equal(binding.probe.kind,'mirror');
   assert.equal(binding.probe.owner,'b:room');assert.equal(binding.probe.target.width,tier==='high'?128:64);}
  probes.dispose();
 }
 if(own&&tier!=='low'&&spec.materials.Pane){
  const source=[...out.materials.values()].find(m=>m.userData?.materialId==='owner-mirror'&&!m.userData.reflection);
  assert.ok(source,'shared Library source remains plain');source.roughness=.27;source.dispatchEvent({type:'materialparamschange'});
  assert.equal(model[0].material.roughness,.27);assert.equal(source.userData.reflection,undefined);
 }
 const stamp=keyInputs({plan:p,kit:config.kit}).generator;
 assert.equal(stamp.includes('+model-mirror-part-1'),!!spec.materials.Pane);
 if(!adopted&&type==='mirror'&&!own)costs.push({tier,id:spec.id,...cost(out)});
 lib.disposeObject(out.root);if(live)lib.disposeObject(live.root);
}
for(const tier of ['high','medium','low'])for(const lod of [false,true]){
 const changed=costs.find(c=>c.tier===tier&&c.id===`import-mirror-${lod?'lod':'plain'}`);
 const before=costs.find(c=>c.tier===tier&&c.id===`import-mirror-original${lod?'-lod':''}`);
 assert.deepEqual([changed.draws,changed.tris],[before.draws,before.tris],'mirror replacement adds zero draws/triangles');
}
for(const tier of ['high','medium','low']){
 const p=plan(records[0].id);p.buildings[0].runs=[];
 p.buildings[0].items=[{id:'room-mirror',asset:records[0].id,object_kind:'furniture',host:{floor:'room',u:.5,v:.5}}];
 const out=buildTwin(p,config.kit,tier,{viewing:true});await out.ready;
 assert.ok(meshes(out.root).some(o=>o.material?.userData.bakeMaterialId==='mirror'),'room item receives builtin mirror');
 assert.ok(!meshes(out.root).some(o=>o.material?.userData.reflection?.kind==='mirror'),'ordinary item uses environment only');lib.disposeObject(out.root);
}
const p=plan(records[0].id);p.buildings[0].runs[0].state='ghost';
assert.ok(!keyInputs({plan:p,kit:config.kit}).generator.includes('+model-mirror-part-1'));
delete p.buildings[0].runs[0].state;
p.buildings[0].runs[0].model_materials={Pane:{material:'original'}};
assert.ok(!keyInputs({plan:p,kit:config.kit}).generator.includes('+model-mirror-part-1'),'copy original overrides model mirror');
delete p.buildings[0].runs[0].model_materials;
const before=keyInputs({plan:p,kit:config.kit});
lib.rememberImport({...records[0],revision:2,parts:records[0].parts.map(part=>({...part,opaque:true}))});
assert.notEqual(keyInputs({plan:p,kit:config.kit}).materials,before.materials,'opaque source change follows occluderInputs');
console.log('COST '+JSON.stringify(costs));
console.log('PASS mirror builtin, standalone, bath slot, medicine, cold/adopted/LOD, owner finish/reload, bake marker and unchanged original');
'''

if __name__ == '__main__':
    kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
    kit['manifest'] = {'owner-mirror': {'id': 'owner-mirror', 'kind': 'material', 'household': True,
                                      'params': {'tint': '#e1e2e3', 'roughness': .08, 'metalness': 1}, 'maps': {}}}
    sys.exit(run(DRIVER, {'kit': kit}))
