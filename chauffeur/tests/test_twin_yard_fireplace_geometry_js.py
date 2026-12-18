"""Execute the shared body via the yard renderer at both tiers."""
import json
import sys
from pathlib import Path
from twin_live_node_rig import run
ROOT=Path(__file__).resolve().parents[1]
DRIVER=r'''
const {buildYardFireplaces,yardFireplaceFrame}=await import(file('static/twin/yard_fireplaces.js'));
const {allEffectFixtures}=await import(file('static/twin/effects/fireplace_fixtures.js'));
const {fireEffectEmitters}=await import(file('static/twin/live/emitters.js'));
const {grassCovers}=await import(file('static/twin/yard_grass.js'));
const kit=config.kit;
for(const tier of ['high','low'])for(const rotation of [0,90,37])for(const height of [0,5]){
 const fp={id:'yard_fire:0',at:[20,30],rotation,chimney:{height_ft:height},mantel:{style:'full'},hearth:{},band_in:4,fire:{on:true}};
 const plan={site:{fireplaces:[fp]},buildings:[],materials:{}};
 const group=new THREE.Group(),mats=new Map();
 await buildYardFireplaces(group,plan,kit,tier,{materials:mats,ground:(x,y)=>x/10});
 const meshes=[];group.traverse(o=>{if(o.isMesh)meshes.push(o);});assert.ok(meshes.length);
 const points=meshes.flatMap(o=>{const p=o.geometry.attributes.position;return Array.from({length:p.count},(_,i)=>[p.getX(i),p.getY(i),p.getZ(i)]);});
 const frame=yardFireplaceFrame(fp,(x,y)=>x/10);
 assert.ok(Math.abs(Math.min(...points.map(p=>p[1]))-frame.bottom)<1e-4);
 assert.ok(Math.abs(Math.max(...points.map(p=>p[1]))-(frame.floor+7+height+(height?4/12+.01:0)))<1e-4);
 assert.ok(meshes.every(o=>o.userData.kind==='fireplaces'&&o.userData.pieceId===fp.id));
 const outside=meshes.filter(o=>o.userData.bakePart==='yard-fireplace-outside');assert.ok(outside.length,'closed back');
 const back=outside.flatMap(o=>{const g=o.geometry.index?o.geometry.toNonIndexed():o.geometry,p=g.attributes.position,rows=[];
   for(let i=0;i<p.count;i+=3)rows.push([0,1,2].map(j=>[p.getX(i+j),-p.getZ(i+j),p.getY(i+j)]));return rows;
 }).filter(t=>t.every(p=>Math.abs((p[0]-frame.face[0])*frame.inward[0]+(p[1]-frame.face[1])*frame.inward[1]+3)<1e-4));
 assert.ok(back.length>=2,'outside material closes the rear');
 const tri=meshes.reduce((n,o)=>n+(o.geometry.index?.count||o.geometry.attributes.position.count)/3,0);
 console.log(`YARD_COST ${tier} rotation=${rotation} chimney=${height} draws=${meshes.length} triangles=${tri}`);
 const effects=allEffectFixtures(plan);assert.equal(effects.length,1);assert.match(effects[0].id,/yard_fire:0/);
 assert.equal(grassCovers(plan).length,1,'the masonry and hearth clear lawn blades');
 const emitter=fireEffectEmitters(plan).find(e=>e.fire_effect===effects[0].id);assert.ok(emitter);assert.ok(emitter.cd>0);
}

// A real glTF that arrives after the optional-model deadline still installs and
// supplies the same fitted fire anchors as a room fireplace.
{
 const savedFetch=globalThis.fetch,nativeTimeout=globalThis.setTimeout,savedBase=window.chfBase;
 globalThis.ProgressEvent ||= class ProgressEvent extends Event {constructor(type,init={}){super(type,init);Object.assign(this,init);}};
 const geo=new THREE.BoxGeometry(1,.8,.4).translate(0,.4,0).toNonIndexed(),buf=Buffer.from(geo.attributes.position.array.buffer);
 const gltf=JSON.stringify({asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{attributes:{POSITION:0}}]}],
  buffers:[{uri:'data:application/octet-stream;base64,'+buf.toString('base64'),byteLength:buf.byteLength}],bufferViews:[{buffer:0,byteLength:buf.byteLength}],
  accessors:[{bufferView:0,componentType:5126,count:geo.attributes.position.count,type:'VEC3',min:[-.5,0,-.2],max:[.5,.8,.2]}]});
 let release;const gate=new Promise(r=>release=r);
 globalThis.fetch=async url=>{const text=typeof url==='string'?url:url?.url||String(url);if(text.includes('yard-insert')){await gate;return new Response(gltf,{headers:{'content-type':'model/gltf+json'}});}if(text.startsWith('data:'))return savedFetch(url);throw new Error('Unexpected model test fetch '+text);};
 window.chfBase='http://localhost/';globalThis.setTimeout=(fn,ms,...args)=>nativeTimeout(fn,ms===15000?15:ms,...args);
 try{
  const fp={id:'yard_fire:0',at:[20,30],rotation:37,model:'yard-insert',fire:{on:true},hearth:{}};
  const plan={site:{fireplaces:[fp]},buildings:[],materials:{}};
  kit.manifest['yard-insert']={kind:'model',files:{'yard-insert.gltf':{}},size:[1,.8,.4],anchors:[{id:'logs',kind:'effect',effect:'fire',at:[-.25,.15,0],to:[.25,.15,0]}]};
  const {rememberImport}=await import(file('static/twin/twin_library.js'));rememberImport({id:'yard-insert',...kit.manifest['yard-insert']});
  const group=new THREE.Group(),frames=new Map();let notified=0;
  await buildYardFireplaces(group,plan,kit,'high',{notify:()=>notified++,onFireplaceModelLoaded:(id,data)=>frames.set(id,data)});release();
  for(let i=0;i<100&&!group.children.some(o=>o.userData.bakePart==='yard-fireplace-model');i++)await new Promise(r=>nativeTimeout(r,10));
  const fitted=group.children.find(o=>o.userData.bakePart==='yard-fireplace-model');assert.ok(fitted);assert.equal(notified,1);
  assert.equal(fitted.userData.pieceId,'yard_fire:0');
  const effects=allEffectFixtures(plan,{kit,modelFrames:frames});assert.equal(effects.length,1);assert.equal(effects[0].id,'yard_fire:0#logs');
  assert.ok(effects[0].path.every(p=>p.every(Number.isFinite)));
  fp.at[0]+=10;const moved=allEffectFixtures(plan,{kit,modelFrames:frames});assert.ok(Math.abs(moved[0].path[0][0]-effects[0].path[0][0]-10)<1e-4,'stale model frame cannot hold a moved fire in the old place');
  const source=new THREE.Group();await buildYardFireplaces(source,plan,kit,'high',{modelsOnly:true});
  assert.ok(source.children.length);assert.ok(source.children.every(o=>o.userData.bakePart==='yard-fireplace-model'));
  console.log('PASS yard Library insert late installation, fire anchors and separate model bake source');
 }finally{release();globalThis.fetch=savedFetch;globalThis.setTimeout=nativeTimeout;window.chfBase=savedBase;geo.dispose();}
}
'''
if __name__=='__main__':
    kit=json.loads((ROOT/'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'));kit['manifest']={}
    sys.exit(run(DRIVER,dict(kit=kit)))
