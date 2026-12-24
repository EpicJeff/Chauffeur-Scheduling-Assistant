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
 const bodyPoints=meshes.filter(o=>['yard-fireplace-surround','yard-fireplace-outside'].includes(o.userData.bakePart)).flatMap(o=>Array.from(o.geometry.attributes.position.array).filter((_,i)=>i%3===1));
 assert.ok(Math.abs(Math.min(...bodyPoints)-frame.bottom)<1e-4);
 if(rotation===0||rotation===90){
  const [bottom,floor]=rotation===0?[1.7,2.3]:[1.85,2.15];
  assert.ok(Math.abs(frame.bottom-bottom)<1e-8);assert.ok(Math.abs(frame.floor-floor)<1e-8);
  assert.ok(Math.abs(Math.min(...bodyPoints)-bottom)<1e-4);
  const hearth=meshes.find(o=>o.userData.bakePart==='yard-fireplace-hearth').geometry.attributes.position;
  const ys=Array.from({length:hearth.count},(_,i)=>hearth.getY(i));
  const lowGround=Math.min(...Array.from({length:hearth.count},(_,i)=>hearth.getX(i)/10));
  assert.ok(Math.abs(Math.max(...ys)-(floor+1.5/12))<1e-4,'hearth top stays above the high body corner');
  assert.ok(Math.abs(Math.min(...ys)-lowGround)<1e-4,'hearth reaches the ground under its own low corner');
 }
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

// Upper owns no vertical front on the body, with or without the stone band.
for(const band_in of [0,4]){
 const fp={id:'yard_fire:0',at:[20,30],band_in,mantel:{style:'full'},hearth:{}};
 const group=new THREE.Group();await buildYardFireplaces(group,{site:{fireplaces:[fp]},buildings:[],materials:{}},kit,'high');
 const frontArea=part=>{let area=0;group.traverse(o=>{
  if(!o.isMesh||o.userData.bakePart!==part)return;
  const g=o.geometry.index?o.geometry.toNonIndexed():o.geometry,p=g.attributes.position;
  for(let i=0;i<p.count;i+=3){const v=[0,1,2].map(j=>new THREE.Vector3().fromBufferAttribute(p,i+j));
   if(v.every(p=>Math.abs(p.z+31.5)<1e-4&&p.y<=7.0001))area+=new THREE.Vector3().subVectors(v[1],v[0]).cross(new THREE.Vector3().subVectors(v[2],v[0])).length()/2;
  }
 });return area;};
 assert.ok(Math.abs(frontArea('yard-fireplace-surround')-34.5)<1e-4,'entire front minus the firebox belongs to Surround');
 assert.equal(frontArea('yard-fireplace-upper'),0,'Upper owns top, stack and cap only');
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
 const far=JSON.parse(gltf);far.nodes[0].scale=[3,2,4];
 globalThis.fetch=async url=>{const text=typeof url==='string'?url:url?.url||String(url);if(text.includes('yard-insert')){await gate;return new Response(text.includes('lod2.glb')?JSON.stringify(far):gltf,{headers:{'content-type':'model/gltf+json'}});}if(text.startsWith('data:'))return savedFetch(url);throw new Error('Unexpected model test fetch '+text);};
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
  const id='import-yard-insert';
  rememberImport({...kit.manifest['yard-insert'], id, model:'yard-insert.gltf', kind:'furniture',
    files:{'yard-insert.gltf':{},'lod1.glb':{},'lod2.glb':{}},
    lods:[{name:'lod1.glb'},{name:'lod2.glb'}]});
  const fit = async bakeOnly => {
    const group = new THREE.Group();
    await buildYardFireplaces(group,{...plan,site:{fireplaces:[{...fp,model:id}]}},{...kit,bakeOnly},'high',{viewing:true});
    const model=group.children.find(o=>o.userData.bakePart==='yard-fireplace-model');
    assert.ok(model, 'the fixture loaded the real LOD model');
    const lod=model.children[0].children[0];
    assert.equal(lod.levels.length,bakeOnly?2:3);
    return model.scale.toArray();
  };
  assert.deepEqual(await fit(false),await fit(true),'skipping the oversized far level does not change the fitted scale');
  console.log('PASS yard Library insert late installation, fire anchors and separate model bake source');
 }finally{release();globalThis.fetch=savedFetch;globalThis.setTimeout=nativeTimeout;window.chfBase=savedBase;geo.dispose();}
}
'''
if __name__=='__main__':
    kit=json.loads((ROOT/'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'));kit['manifest']={}
    sys.exit(run(DRIVER,dict(kit=kit)))
