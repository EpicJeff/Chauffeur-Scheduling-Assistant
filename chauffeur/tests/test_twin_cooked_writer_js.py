"""Shown triangles survive cooking; hidden/collapsed rows never reach the file."""
from test_twin_baked_layout_js import run
from test_twin_baked_loading_js import _setup

VIEWER_HOOK = _setup.replace(
    'createReflections:()=>({apply(){},step:()=>false,dispose(){}})',
    'createReflections:()=>({settled:true,apply(){},step:()=>false,dispose(){}})',
).replace('hasState:()=>true,', 'hasState:()=>true,cookSource(){return {identity:frame};},') + r"""
const h=harness();assert.equal(h.viewer.cookSource(),null);
await h.viewer.rebuild({root:h.root,plan:{},round:23});await h.tick();
const source=h.viewer.cookSource();assert(source);assert.equal(source.round,23);
assert.equal(source.baked,'invented-bake');assert.equal(source.frame.identity,h.frames[0]);assert(source.current());
h.viewer.light({look:{}});await h.tick();assert(!source.current());
h.viewer.dispose();assert.equal(h.viewer.cookSource(),null);
console.log('PASS real viewer cook readiness, metadata, light invalidation and disposal');
"""

SCRIPT = r"""
const {unpackPack}=await import(file('tests/cooked_helpers.js'));
const {writeCookedScene} = await import(file('static/twin/cooked/writer.js'));
const {readArray} = await import(file('static/twin/cooked/format.js'));
const {bakedMaterial} = await baked('frame_material');
const root=new THREE.Scene(), group=new THREE.Group();root.add(group);group.position.x=7;
const geo=new THREE.BufferGeometry();
geo.setAttribute('position',new THREE.Float32BufferAttribute([0,0,0,1,0,0,0,1,0,2,0,0,3,0,0,2,1,0,99,99,99],3));
for(const [n,size] of [['normal',3],['uv3',2],['lmLightPage',1],['bakedPoint',2],['bakedPlace',1],['bakedGlow',3]])geo.setAttribute(n,new THREE.Float32BufferAttribute(Array.from({length:7*size},(_,i)=>i/10),size));
geo.setAttribute('bakedPoint',new THREE.Int32BufferAttribute(Array.from({length:14},(_,i)=>i),2));geo.attributes.bakedPoint.gpuType=THREE.IntType;
const saved=new Uint16Array([0,1,2,3,4,5]),working=saved.slice();geo.setIndex(new THREE.BufferAttribute(working,1));
const src=new THREE.MeshStandardMaterial(),sum={texture:null},manifest={page:128,pages:1};
const opaque=bakedMaterial(src,{sum,manifest,kind:'surface',vertexGlow:true});
const clipped=bakedMaterial(src,{sum,manifest,kind:'surface',vertexGlow:true});clipped.opacity=.4;clipped.transparent=true;
const mesh=new THREE.Mesh(geo,opaque);group.add(mesh);
const rows=[{start:0,end:3,shown:true},{start:3,end:6,shown:true}],batch={mesh,saved,rows};
const depthMesh=new THREE.Mesh(geo,new THREE.MeshBasicMaterial({colorWrite:false}));group.add(depthMesh);
const depth={mesh:depthMesh,saved,rows};
const plain=new THREE.Mesh(new THREE.PlaneGeometry(),new THREE.MeshBasicMaterial());plain.name='plain';root.add(plain);
const lit=new THREE.Mesh(new THREE.PlaneGeometry(),new THREE.MeshStandardMaterial());lit.name='lit';root.add(lit);
const skin=new THREE.SkinnedMesh(new THREE.PlaneGeometry(),new THREE.MeshBasicMaterial());skin.name='skin';root.add(skin);
const lines=new THREE.LineSegments(new THREE.BufferGeometry().setAttribute('position',new THREE.Float32BufferAttribute(new Float32Array(18),3)),new THREE.LineBasicMaterial());lines.name='lines';root.add(lines);
const plantGeo=new THREE.PlaneGeometry();plantGeo.setAttribute('plantSunShade',new THREE.InstancedBufferAttribute(new Float32Array([.2,.3,.4,.5,.6,.7,9,9,9]),3));
const plant=new THREE.InstancedMesh(plantGeo,new THREE.MeshBasicMaterial(),3);plant.count=2;plant.name='plant';root.add(plant);
plant.setMatrixAt(0,new THREE.Matrix4().makeTranslation(1,0,0));plant.setMatrixAt(1,new THREE.Matrix4().makeTranslation(2,0,0));
let replaced=false,beforeCalls=0;
const token={},frame={color:[batch],depth:[depth],plantNodes:[plant],nodes:[plain,lit,skin,lines],records:[],low:{},missing:[],identity:token};
const source={frame,baked:'a'.repeat(32),round:1,beforeRender(){root.updateMatrixWorld(true);beforeCalls++;},current:()=>!replaced};
const camera={position:[0,4,9],target:[0,0,0],up:[0,1,0],fov:40,near:.1,far:100};
const views=[{name:'overview',camera,limits:{},async show(){rows[1].shown=false;working.set([3,3,3],3);}},
 {name:'inside',camera,limits:{},async show(){rows[0].shown=false;rows[1].shown=true;mesh.material=clipped;working.set([0,0,0],0);working.set([3,4,5],3);}},
 {name:'hidden',camera,limits:{},async show(){group.visible=false;}}];
const expected=()=>({positions:[...geo.attributes.position.array],saved:[...saved],working:[...working],visible:group.visible,material:mesh.material,key:mesh.material.customProgramCacheKey()});
let finalState;
const show=views[2].show;views[2].show=async()=>{await show();finalState=expected();};
let pauses=0;const {scene,packer}=await writeCookedScene({source,views,readTexture:async()=>{throw Error('unexpected texture');},pause:async()=>{pauses++;}});
assert.deepEqual(expected(),finalState,'cook does not modify the live scene after show');assert.equal(beforeCalls,3);assert(pauses>0);
const {cook,files}=await unpackPack(await packer.finish(scene,{baked:source.baked,round:source.round}));
const draws=scene.draws.filter(d=>d.pass==='color');assert.equal(draws.length,1);const draw=draws[0];
const positions=readArray(scene.geometries[draw.geometry].attributes.position,files);
assert.equal(scene.geometries[draw.geometry].gpuTypes.bakedPoint,THREE.IntType);
assert.equal(positions.length,18,'unused vertex dropped across views');assert.equal(draw.show[2],null);
const world=(values,index,matrix)=>Array.from(index,i=>new THREE.Vector3().fromArray(values,i*3).applyMatrix4(new THREE.Matrix4().fromArray(matrix)).toArray());
for(const [v,indices] of [[0,[0,1,2]],[1,[3,4,5]]]) {
 const cookedIndex=readArray(draw.show[v].index,files);assert(cookedIndex instanceof Uint16Array);
 const compare=index=>assert.deepEqual(world(positions,index,draw.matrix),world(geo.attributes.position.array,indices,mesh.matrixWorld.toArray()));
 compare(cookedIndex);const bad=cookedIndex.slice();bad[0]=bad[1];assert.throws(()=>compare(bad),'wrong-index mutation is detected');
 for(const name of ['normal','uv3','lmLightPage','bakedPoint','bakedPlace','bakedGlow']) {
  const a=geo.attributes[name],b=readArray(scene.geometries[draw.geometry].attributes[name],files);
  assert.deepEqual(Array.from(cookedIndex,i=>[...b.slice(i*a.itemSize,(i+1)*a.itemSize)]),indices.map(i=>[...a.array.slice(i*a.itemSize,(i+1)*a.itemSize)]));
 }
 const dd=scene.draws.find(d=>d.pass==='depth');assert.deepEqual(world(readArray(scene.geometries[dd.geometry].attributes.position,files),readArray(dd.show[v].index,files),dd.matrix),world(geo.attributes.position.array,indices,mesh.matrixWorld.toArray()));
}
const pd=scene.draws.find(d=>d.pass==='plant');assert.equal(readArray(pd.instances.matrix,files).length,32);
assert.deepEqual(readArray(pd.instances.plantSunShade,files),plantGeo.attributes.plantSunShade.array.slice(0,6));
for(const report of scene.report) {assert.deepEqual(report.left.map(l=>l.name).sort(),['lines','lit','skin']);assert(report.left.every(l=>l.reason));assert.equal(report.left.find(l=>l.name==='lines').triangles,0);}
assert.equal(scene.materials[draw.show[1].material].params.opacity,.4);
group.visible=true;await assert.rejects(()=>writeCookedScene({source,views:[{...views[0],async show(){replaced=true;}}]}),/replaced/);
console.log('PASS shown world triangles, attributes, depth, copies, nothing lost, no mutation, replacement and finish');

// The real frame and plant builders, including publication identity and the
// normalized normals/packed pages they actually publish.
const {createBakedFrame}=await baked('frame');
const {plantCardPlane}=await import(file('static/twin/plant_card_geometry.js'));
const live=new THREE.Scene(),house=new THREE.Group();live.add(house);
const floors=[new THREE.Group(),new THREE.Group()];house.add(...floors);
const walls=[];
for(let i=0;i<4;i++){
 const g=new THREE.PlaneGeometry(2,2);g.setAttribute('uv3',g.attributes.uv.clone());g.setAttribute('lmLightPage',new THREE.Float32BufferAttribute([0,0,0,0],1));
 const n=new THREE.Mesh(g,new THREE.MeshStandardMaterial());n.position.x=i*3;n.name=`wall ${i}`;floors[i%2].add(n);walls.push(n);
}
const pixels=new THREE.DataTexture(new Uint8Array([30,50,90,255]),1,1);
for(const instanced of [false,true]){
 const material=new THREE.MeshBasicMaterial({map:pixels,alphaTest:.4});material.userData={seasonFoliage:'card'};material.defines=instanced?{PLANT_CARD_INSTANCING:1}:{};
 const g=plantCardPlane(1,2,0),n=instanced?new THREE.InstancedMesh(g,material,3):new THREE.Mesh(g,material);n.name=instanced?'copies':'merged';
 if(instanced){n.count=2;n.setMatrixAt(0,new THREE.Matrix4());n.setMatrixAt(1,new THREE.Matrix4().makeTranslation(3,0,0));n.instanceColor=new THREE.InstancedBufferAttribute(new Float32Array([1,.5,.2,.3,.4,.5,9,9,9]),3);}
 live.add(n);
}
const real=createBakedFrame({renderer:{},scene:live,plan:{},manifest,sum:{texture:null}});
assert.equal(real.cookSource(),null);await real.apply();real.beforeRender();
const published=real.cookSource();assert(published.current());
const expectedViews=[],states=[];
function liveState(){return [...published.color,...published.depth].map(b=>({position:[...b.mesh.geometry.attributes.position.array],index:[...b.index.array],visible:b.mesh.visible,material:b.mesh.material,key:b.mesh.material.customProgramCacheKey()}));}
const realViews=[{name:'overview',show(){walls[1].visible=false;}},{name:'floor',show(){floors[1].visible=false;}},{name:'hidden-building',show(){house.visible=false;}}].map(v=>({...v,camera,limits:{},async show(){v.show();real.beforeRender();live.updateMatrixWorld(true);
 expectedViews.push([...published.color,...published.depth].filter(b=>{for(let n=b.mesh;n;n=n.parent)if(!n.visible)return false;return !!(b.mesh.layers.mask&1);}).map(b=>({pass:published.depth.includes(b)?'depth':'color',positions:world(b.mesh.geometry.attributes.position.array,b.rows.filter(r=>r.shown).flatMap(r=>[...b.saved.slice(r.start,r.end)]),b.mesh.matrixWorld.toArray())})));
 states.push(liveState());}}));
const cooked=await writeCookedScene({source:published,views:realViews,readTexture:async t=>({data:t.image.data,width:1,height:1}),pause:async()=>{}});
assert.deepEqual(liveState(),states.at(-1));
const complete=await unpackPack(await cooked.packer.finish(cooked.scene,{baked:'a'.repeat(32),round:1}));
for(let v=0;v<realViews.length;v++){
 const got=cooked.scene.draws.filter(d=>['color','depth'].includes(d.pass)&&d.show[v]).map(d=>({pass:d.pass,positions:world(readArray(cooked.scene.geometries[d.geometry].attributes.position,complete.files),readArray(d.show[v].index,complete.files),d.matrix)}));
 assert.deepEqual(got,expectedViews[v]);
}
for(const n of published.plantNodes){const d=cooked.scene.draws.find(d=>d.name===n.name);assert(d);const g=cooked.scene.geometries[d.geometry];
 const index=readArray(d.show[0].index,complete.files),sourceIndex=n.geometry.index.array;
 const expanded=(values,indices,size)=>Array.from(indices,i=>[...values.slice(i*size,(i+1)*size)]);
 assert.deepEqual(expanded(readArray(g.attributes.plantCardNormal,complete.files),index,3),expanded(n.geometry.attributes.plantCardNormal.array,sourceIndex,3));
 if(n.isInstancedMesh){assert.deepEqual(readArray(d.instances.instanceColor,complete.files),n.instanceColor.array.slice(0,6));assert.deepEqual(readArray(d.instances.plantSunShade,complete.files),n.geometry.attributes.plantSunShade.array.slice(0,6));}
 else assert.deepEqual(expanded(readArray(g.attributes.plantSunShade,complete.files),index,3),expanded(n.geometry.attributes.plantSunShade.array,sourceIndex,3));
}
real.removeModels(new Set([walls[0]]));assert(!published.current(),'structural retirement also invalidates a snapshot');
real.restore();assert(!published.current());assert.equal(real.cookSource(),null);real.dispose();
console.log('PASS real published frame: floor cuts, hidden building, real merged/instanced cards, normalized arrays and read-only hooks');

// A moving-door batch is frozen at the drawn pose; no skeleton is needed in
// the cooked viewer and the live bones/materials are untouched.
const posedScene=new THREE.Scene(),pg=new THREE.PlaneGeometry();
pg.setAttribute('skinIndex',new THREE.Uint16BufferAttribute(new Uint16Array(16),4));
pg.setAttribute('skinWeight',new THREE.Float32BufferAttribute([1,0,0,0,1,0,0,0,1,0,0,0,1,0,0,0],4));
const pm=new THREE.SkinnedMesh(pg,opaque),bone=new THREE.Bone();pm.add(bone);posedScene.add(pm);
pm.bind(new THREE.Skeleton([bone],[new THREE.Matrix4()]),new THREE.Matrix4());bone.position.set(2,1,0);bone.rotation.y=.7;posedScene.updateMatrixWorld(true);
const pb={mesh:pm,saved:pg.index.array,rows:[{shown:true,start:0,end:pg.index.count}]};
const ps={color:[pb],depth:[],plantNodes:[],nodes:[],identity:{}};
const posed=await writeCookedScene({source:ps,views:[{name:'pose',camera,async show(){}}],pause:async()=>{}});
const pf=await unpackPack(await posed.packer.finish(posed.scene,{baked:'a'.repeat(32),round:1})),pd2=posed.scene.draws[0],pgeom=posed.scene.geometries[pd2.geometry];
const pi=readArray(pd2.show[0].index,pf.files),pp=readArray(pgeom.attributes.position,pf.files),pn=readArray(pgeom.attributes.normal,pf.files);
for(let i=0;i<pi.length;i++){
 const old=pg.index.getX(i),p=pm.getVertexPosition(old,new THREE.Vector3());
 assert.deepEqual([...pp.slice(pi[i]*3,pi[i]*3+3)],Array.from(new Float32Array(p.toArray())));
 const n=new THREE.Vector3().fromBufferAttribute(pg.attributes.normal,old),v=pm.applyBoneTransform(old,new THREE.Vector4(n.x,n.y,n.z,0));
 assert.deepEqual([...pn.slice(pi[i]*3,pi[i]*3+3)],Array.from(new Float32Array([v.x,v.y,v.z])));
}
assert(!pgeom.attributes.skinWeight);assert.equal(bone.position.x,2);assert.equal(pm.material,opaque);

const {browserReadTexture}=await import(file('static/twin/cooked/writer.js'));
const imageTex=new THREE.Texture({src:'http://localhost/static/test.png',width:2,height:1});globalThis.location=new URL('http://localhost/house/twin');
const bytes=new Uint8Array([1,2,3,4]);let fetched;
const browserReader=browserReadTexture({fetch:async url=>{fetched=url;return new Response(bytes,{headers:{'content-type':'image/png'}});}});
assert.deepEqual((await browserReader(imageTex)).bytes,bytes);assert.equal(fetched,'http://localhost/static/test.png');
const target=new THREE.WebGLRenderTarget(2,1),renderer={properties:{get:t=>({__renderTarget:target})},async readRenderTargetPixelsAsync(rt,x,y,w,h,out){assert.equal(rt,target);out.fill(37);}};
assert.deepEqual((await browserReadTexture({renderer})(target.texture)).data,new Uint8Array(8).fill(37));
const savedCanvas=globalThis.OffscreenCanvas;globalThis.OffscreenCanvas=class {getContext(){return {drawImage(){},getImageData(){return {data:new Uint8ClampedArray([7,8,9,10])};}};}};
assert.deepEqual((await browserReader(new THREE.Texture({width:1,height:1}))).data,new Uint8Array([7,8,9,10]));globalThis.OffscreenCanvas=savedCanvas;
console.log('PASS posed batches and browser adapter doubles: original file bytes, exact canvas pixels, renderer target readback');

// Index width is chosen per view, even when the shared geometry's union needs
// more than 16-bit indices. The small first view must still use Uint16Array.
const wide=new THREE.BufferGeometry();wide.setAttribute('position',new THREE.Float32BufferAttribute(new Float32Array(65538*3),3));
const wideIndex=Uint32Array.from({length:65538},(_,i)=>i);wide.setIndex(new THREE.BufferAttribute(wideIndex,1));
const wideMesh=new THREE.Mesh(wide,new THREE.MeshBasicMaterial()),wideRows=[{shown:true,start:0,end:3},{shown:false,start:3,end:65538}];
const wideSource={color:[{mesh:wideMesh,saved:wideIndex,rows:wideRows}],depth:[],plantNodes:[],nodes:[]};
const wideCook=await writeCookedScene({source:wideSource,pause:async()=>{},views:[
 {name:'tiny',camera,async show(){wideRows[0].shown=true;wideRows[1].shown=false;}},
 {name:'rest',camera,async show(){wideRows[0].shown=false;wideRows[1].shown=true;}}]});
const wideFiles=await unpackPack(await wideCook.packer.finish(wideCook.scene,{baked:'a'.repeat(32),round:1}));
assert(readArray(wideCook.scene.draws[0].show[0].index,wideFiles.files) instanceof Uint16Array);
assert(readArray(wideCook.scene.draws[0].show[1].index,wideFiles.files) instanceof Uint32Array);
console.log('PASS per-view 16/32-bit index boundary over one shared 65,538-vertex geometry');

// Finding 7: cookHouse settle wait yields with a 16 ms timer every turn even under loadingPause, and checks cancel.
const {cookHouse}=await import(file('static/twin/cooked/cook.js'));
const {loadingPause}=await import(file('static/twin/loading_budget.js'));
const nativeTimeout=globalThis.setTimeout;
let timerDelays=[], settleSteps=0, turns=0, released=0;
globalThis.setTimeout=(fn,ms)=>{timerDelays.push(ms);return nativeTimeout(fn,0);};
try {
 const settleViewer={holdLight:()=>()=>{released++;},settled:async()=>++turns>=9,
  cookSource:()=>{if(turns===0){turns=1;return null;}return {frame:{color:[],depth:[],plantNodes:[],nodes:[]},baked:'a'.repeat(32),round:1,beforeRender(){},look:{sun:{direction:[0,1,0],rgb:[0,0,0]},sky:[0,0,0]},renderer:{toneMapping:0,exposure:1,outputColorSpace:'srgb',backgroundIntensity:1,environmentIntensity:1}};}};
 await assert.rejects(()=>cookHouse({viewer:settleViewer,views:[],round:1,
  pause:loadingPause(),
  onStep(step){if(step==='source'){settleSteps++;if(settleSteps>=8)throw Error('cancelled');}}
 }),/cancelled/);
 assert.equal(timerDelays.filter(d=>d===16).length,3,'settle wait yields with a 16 ms timer on every turn');
 assert.equal(released,1,'holdLight released on cancel');
} finally {globalThis.setTimeout=nativeTimeout;}
console.log('PASS cookHouse settle wait yields with 16 ms timer and checks cancel every turn');
"""

if __name__ == '__main__':
    run(SCRIPT)
    run(VIEWER_HOOK)
