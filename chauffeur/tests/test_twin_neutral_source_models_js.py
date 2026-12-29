"""The neutral house behind baked light loads no imported models on a tier that cannot bake.

It is built at High detail for its surfaces only. Its models were read at full detail and kept for the
life of the page: on Low that was about half of the page's memory. Invented houses only."""
from pathlib import Path
import sys
from twin_editor_dom import PRELUDE, run_node

ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const T=await import('three');
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const {bakeSource,releaseBakeSource}=await import(file('static/twin/bake/source.js'));
const {rememberImport}=await import(file('static/twin/twin_library.js'));
const {GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js');
window.location={href:'http://house.test/house'};
globalThis.fetch=async()=>new Response('',{status:404});
const wait=ms=>new Promise(r=>setTimeout(r,ms)),reads=[];
GLTFLoader.prototype.loadAsync=async url=>{reads.push(decodeURIComponent(url));return {scene:new T.Group().add(new T.Mesh(new T.BoxGeometry(1,2,.1),new T.MeshStandardMaterial({name:'invented-frame'})))};};
const square=[[0,0],[12,0],[12,12],[0,12]];
const plan=asset=>({materials:{exterior_wall:'invented-finish'},site:{},light_fixtures:{'light.invented':[{id:'lamp',shape:'model',model:asset,building:'a',level:'L1',at:[5,5,7],state:'settled'}]},buildings:[{id:'a',position:[0,0],base:0,
 levels:[{id:'L1',elevation:0,ceiling:8,outline:square}],
 walls:square.map((from,i)=>({id:'w'+i,level:'L1',from,to:square[(i+1)%4],height:8,thickness:.5,exterior:true,state:'settled'})),
 rooms:[{id:'r',level:'L1',polygon:square,state:'settled'}],
 openings:['window','door'].map((kind,i)=>({id:'o'+i,model:asset,kind,wall:'w0',level:'L1',at:2+i*5,width:3,sill:kind==='door'?0:2,head:7,state:'settled'})),
 items:[{id:'chair',asset,level:'L1',at:[6,6],state:'settled'}],anchors:[],roof:{sections:[],flags:[]}}]});
const surfaces=source=>{const rows=[];source.traverse(o=>{if(o.isMesh&&!o.userData.pendingImport)rows.push([o.userData.part,Array.from(o.geometry.attributes.position.array),o.geometry.userData.snapRanges]);});return JSON.stringify(rows);};
const count=(root,want)=>{let n=0;root.traverse(o=>{if(o.isMesh&&want(o))n++;});return n;};
const seen={};
for(const tier of ['low','medium','baked','high','max'])await test('neutral_house_'+tier,async()=>{
 const asset='import-invented-neutral-'+tier;
 rememberImport({id:asset,model:'original.glb',files:{'original.glb':true},parts:[],size:[1,2,.1],triangles:12,
  lods:[{name:'lod1.glb',triangles:6,revision:1},{name:'lod2.glb',triangles:3,revision:1}]});
 const twin=buildTwin(plan(asset),{materials:{},manifest:{}},tier,{viewing:true});await twin.ready;
 try{
  reads.length=0;
  const source=bakeSource(twin.root,true); // The canonical one: High's plain source is a copy of the drawn house.
  assert.notEqual(source,twin.root);seen[tier]=surfaces(source);
  assert(count(source,o=>o.userData.pendingImport),'the surfaces are taken while the openings are slabs');
  await wait(400);
  const slabs=count(source,o=>o.userData.pendingImport);
  if(['high','max'].includes(tier))assert.equal(slabs,0,'High bakes, so its hidden house keeps the real models as shadow casters');
  else{
   assert.deepEqual(reads,[],'nothing is read for a house nobody sees');
   assert(slabs>0);
   assert.equal(count(source,o=>o.parent?.name==='fixture-models'||o.userData.fixtureModel),0,'no hidden lamp mesh');
   assert.equal(surfaces(source),seen[tier],'no model or stand-in arrives later');
  }
 }finally{releaseBakeSource(twin.root);}
});
await test('surfaces_are_the_same_on_every_tier',async()=>{assert.equal(seen.low,seen.high);assert.equal(seen.medium,seen.high);});
await test('fixture_model_does_not_change_bake_layout_or_receivers',async()=>{
 const {bakedAtlas,captureBakedReceivers,storedLayoutKey}=await import(file('static/twin/baked/layout.js'));
 const p=plan('import-invented-neutral-high'),kit={materials:{},manifest:{}};
 const full=buildTwin(p,kit,'high',{viewing:true,bakeSource:true});await full.ready;
 const lean=buildTwin(p,kit,'high',{viewing:true,bakeSource:true,sourceModels:false});await lean.ready;
 const stamp=async root=>{
  root.updateMatrixWorld(true);const atlas=bakedAtlas(root,p),receivers=await captureBakedReceivers(root);
  return [atlas.key,storedLayoutKey(atlas,receivers),[...receivers].map(([id,rows])=>[id,rows.map(r=>r.shape.key)])];
 };
 assert.deepEqual(await stamp(lean.root),await stamp(full.root));
 const {disposeObject}=await import(file('static/twin/twin_library.js'));
 disposeObject(full.root);disposeObject(lean.root);
});
finish();
"""
if __name__ == '__main__':
    code, output = run_node(DRIVER, {'root': ROOT.as_posix()}, timeout=120)
    print(output)
    sys.exit(code)
