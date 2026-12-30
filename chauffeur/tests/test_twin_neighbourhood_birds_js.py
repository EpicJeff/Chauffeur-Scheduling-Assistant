"""Bird geometry, deterministic paths, lifecycle and weather under real THREE."""
from pathlib import Path
from twin_editor_dom import run_node
from test_twin_neighbourhood_geometry_js import DRIVER as GEOMETRY_DRIVER

ROOT = Path(__file__).resolve().parents[1]
DRIVER = GEOMETRY_DRIVER.split("const {groundLawnFactor")[0] + r"""
const THREE=await import('three');
const {birdGeometry,birdPlan,birdPose,mountBirds,ridgePerches}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/birds.js').href);
const options={seed:61,tier:'high',lotRect:[-50,-50,50,50],centre:[0,0],radiusFt:450,height:()=>0,
 perches:Array.from({length:10},(_,i)=>({x:160+i*8,y:20,z:150,ridge:'r'+Math.floor(i/3)}))};
const g=birdGeometry();assert.ok(g.attributes.position.count/3<=60);g.computeBoundingBox();assert.equal(g.boundingBox.max.x-g.boundingBox.min.x,3);assert.equal(g.boundingBox.max.z-g.boundingBox.min.z,1.5);
const a=birdPlan(options),b=birdPlan(options),out=new Float64Array(8),other=new Float64Array(8),previous=new Float64Array(a.count*8);
assert.equal(a.count,14);assert.equal(birdPlan({...options,tier:'medium'}).count,10);
for(let tick=0;tick<=24000;tick++){
 const occupied=new Set();
 for(let i=0;i<a.count;i++){
  birdPose(a,i,tick*.05,out);birdPose(b,i,tick*.05,other);assert.deepEqual(out,other);
  const [x,y,z]=out;assert.ok(!(x>=-50&&x<=50&&z>=-50&&z<=50));assert.ok(y>=0);assert.ok(Math.hypot(x,z)<=450.001);
  if(tick)assert.ok(Math.hypot(x-previous[i*8],y-previous[i*8+1],z-previous[i*8+2])<=2.25,'continuous speed <=45 ft/s');
  if(tick){assert.ok(Math.abs(Math.atan2(Math.sin(out[3]-previous[i*8+3]),Math.cos(out[3]-previous[i*8+3])))<=12*Math.PI/180,'heading');assert.ok(Math.abs(out[4]-previous[i*8+4])<=10*Math.PI/180,'bank');assert.ok(Math.abs(out[7]*(1-out[6])-previous[i*8+7]*(1-previous[i*8+6]))*.45<=25*Math.PI/180,'wing strength');}
  previous.set(out,i*8);
  if(out[6]===1){const k=x+':'+z;assert.ok(!occupied.has(k));occupied.add(k);assert.equal(y,20);}
 }
}
const start=performance.now();for(let k=0;k<10000;k++)for(let i=0;i<14;i++)birdPose(a,i,k*.016,out);
console.log('14 bird poses CPU ms:',(performance.now()-start)/10000,'triangles:',g.attributes.position.count/3);
const root=new THREE.Group(),c=mountBirds(root,{...options});
const dry={precip:'none',rate:0},rain={precip:'rain',rate:1};
c.update(0,dry,90);assert.equal(c.mesh.count,14);
c.update(.1,rain,90);c.update(14.2,rain,90);assert.equal(c.mesh.visible,false);
c.update(15,dry,90);c.update(74,dry,90);assert.equal(c.mesh.visible,false);
c.update(95,dry,90);assert.equal(c.mesh.count,14);
c.update(96,dry,0);c.update(111,dry,0);assert.equal(c.mesh.visible,false);
c.update(1000,rain,90);assert.equal(c.mesh.visible,false,'clock jump in rain');
const reduced=mountBirds(root,{...options,reducedMotion:true});reduced.update(0,dry,90);assert.ok(reduced.mesh.count>0&&reduced.mesh.count<14);
const matrices=reduced.mesh.instanceMatrix.array.slice();reduced.update(100,dry,90);assert.deepEqual(reduced.mesh.instanceMatrix.array,matrices);reduced.update(101,rain,90);assert.equal(reduced.mesh.visible,false);
assert.equal(mountBirds(root,{...options,editor:true}),null);
let disposed=0;for(const o of [c.mesh.geometry,c.mesh.material,c.mesh])o.addEventListener('dispose',()=>disposed++);c.dispose();c.dispose();assert.equal(disposed,3);assert.equal(c.mesh.parent,null);reduced.dispose();g.dispose();


const litScene=new THREE.Scene();litScene.add(root);
const {installStageHaze}=await import(pathToFileURL(input.root+'/static/twin/sky/stage_haze.js').href);
const {installCloudShadow}=await import(pathToFileURL(input.root+'/static/twin/sky/cloud_shadow.js').href);
const {createCloudUniforms}=await import(pathToFileURL(input.root+'/static/twin/sky/clouds.js').href);
const {installWeatherSurface}=await import(pathToFileURL(input.root+'/static/twin/sky/weather_surface.js').href);
const shade=mountBirds(root,options),haze=installStageHaze(litScene,{}),cloud=installCloudShadow(litScene,{uniforms:createCloudUniforms()}),weatherHook=installWeatherSurface(litScene);
haze.prepare();cloud.prepare();weatherHook.prepare();const shader={vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader,uniforms:{}};shade.mesh.material.onBeforeCompile(shader);
const expand=s=>s.replace(/#include <([^>]+)>/g,(_,key)=>expand(THREE.ShaderChunk[key]||''));
const reserved=new Set(('attribute const uniform varying layout centroid noperspective break continue do for while switch case default if else in out inout float double int void bool true false invariant discard return mat2 mat3 mat4 dmat2 dmat3 dmat4 mat2x2 mat2x3 mat2x4 mat3x2 mat3x3 mat3x4 mat4x2 mat4x3 mat4x4 vec2 vec3 vec4 ivec2 ivec3 ivec4 bvec2 bvec3 bvec4 uint uvec2 uvec3 uvec4 lowp mediump highp precision sampler2D sampler3D samplerCube sampler2DShadow samplerCubeShadow sampler2DArray sampler2DArrayShadow isampler2D isampler3D isamplerCube isampler2DArray usampler2D usampler3D usamplerCube usampler2DArray struct common partition active asm class union enum typedef template this packed goto inline noinline volatile public static extern external interface long short half fixed unsigned superp input output hvec2 hvec3 hvec4 fvec2 fvec3 fvec4 sampler3DRect filter sizeof cast namespace using row_major sample patch subroutine smooth flat').split(' '));
const scopes=[new Set()];
for(const token of shader.vertexShader.matchAll(/([{}])|\b(?:float|vec[234]|mat[234])\s+([^;]+)/g)){
 if(token[1]==='{')scopes.push(new Set());else if(token[1]==='}')scopes.pop();else{for(const declaration of token[2].split(/,(?![^()]*\))/)){const name=declaration.trim().match(/^([A-Za-z_]\w*)/)?.[1];if(!name)continue;assert.ok(!reserved.has(name),'reserved '+name);assert.ok(!scopes.at(-1).has(name),'duplicate '+name);scopes.at(-1).add(name);}}
}
assert.match(shader.vertexShader,/birdMotion/);assert.match(expand(shader.fragmentShader),/stageRing/);assert.match(expand(shader.fragmentShader),/cloud/);assert.doesNotMatch(shader.fragmentShader,/weatherSurface/);assert.equal(shade.mesh.material.roughness,.9);
shade.dispose();haze.dispose();cloud.dispose();weatherHook.dispose();
const source=readFileSync(input.root+'/static/twin/twin_view.js','utf8');
// Execute the actual lighting functions in their lexical dependencies.
const lights=source.slice(source.indexOf('  function applyLights() {'),source.indexOf("  if (new URLSearchParams(location.search).get('test')",source.indexOf('  function applyLights() {')));
for(const bakedViewer of [null,{displayed:false},{displayed:true,needsLowLight:true},{displayed:true,needsLowLight:false}]){
 let got;const neighbourhood={setBakedLight(v){got=v;},setNightGlow(){},setWireframe(){}},twin={roomLights:[],root:new THREE.Group()};
 const fn=new Function('neighbourhood','bakedViewer','twin','state','timeLook','view','applyEveningLights',lights+';applyLights();');
 fn(neighbourhood,bakedViewer,twin,{unlit:false},{},{emitterGain:1},()=>{});assert.equal(got,!!bakedViewer?.displayed&&!bakedViewer.needsLowLight);
 const body=source.slice(source.indexOf('    function neighbourhoodChanged(handle) {'),source.indexOf('    const materialCaches = new WeakMap();'));
 const changed=new Function('neighbourhood','bakedViewer','disposed','state','timeLook','view','syncStage','plan','yardGroup','twin','reflections','el','CustomEvent','autoReadStyle','render',body+';neighbourhoodChanged(neighbourhood);');
 neighbourhood.group={parent:{}};changed(neighbourhood,bakedViewer,false,{viewMode:'normal'},{},{looping:true},()=>{},{},null,null,{}, {dispatchEvent(){}},class {},()=>{},()=>{});
 assert.equal(got,!!bakedViewer?.displayed&&!bakedViewer.needsLowLight);
}
// Extract a ridge from the real neighbourhood house builder, including rotation/grade.
const {houseParts}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/houses.js').href);
const h={id:'ridge',outline:[[140,140],[180,140],[180,170],[140,170]],local:{origin:[160,155],angle_deg:0},height_ft:20,storeys:1,plate_ft:10,sections:[{kind:'gable',ridge:'x',rect:[-20,-15,20,15],pitch:6,plate:10,overhang:1}],front:0,openings:[],stoop:null,finish:{cladding:'siding',wall:'#aabbcc',roof_material:'roof',roof:'#445566',trim:'#ffffff'},shrubs:[],trees:[]};
const steps=houseParts({radius_ft:450,houses:[h]},()=>3,{rect:[-50,-50,50,50],centre:[0,0]});let next;do{next=steps.next();}while(!next.done);
let hits=0;for(const [key,p] of next.value.parts)if(key.startsWith('roof:')){const geo=new THREE.BufferGeometry().setAttribute('position',new THREE.Float32BufferAttribute(p.positions,3));geo.setIndex(p.indices);const pts=ridgePerches(geo,new THREE.Matrix4(),'ridge');for(const q of pts){assert.ok(Math.abs(q.y-20.5)<.15);assert.ok(q.z===-155);hits++;}geo.dispose();}assert.ok(hits>0);
const preview=mountBirds(root,options);preview.update(0,rain,90);assert.equal(preview.mesh.visible,false);preview.update(1,dry,90);preview.update(61,dry,90);assert.equal(preview.mesh.count,1);preview.update(71,dry,90);assert.ok(preview.mesh.count>1&&preview.mesh.count<14);preview.update(81,dry,90);assert.equal(preview.mesh.count,14);
const heapMatrix=preview.mesh.instanceMatrix.array,heapMotion=preview.mesh.geometry.attributes.birdMotion.array;
const cpu=performance.now();for(let i=0;i<10000;i++)preview.update(100+i*.016,dry,90);console.log('14 birds poses/matrices/attributes CPU ms:',(performance.now()-cpu)/10000);

const names=['Array','Float32Array','Float64Array'],originals=names.map(n=>globalThis[n]);let allocations=0;
try{names.forEach((name,i)=>{globalThis[name]=new Proxy(originals[i],{construct(target,args){allocations++;return Reflect.construct(target,args);},apply(target,self,args){allocations++;return Reflect.apply(target,self,args);}});});for(let i=0;i<100;i++)preview.update(260+i*.016,dry,90);}
finally{names.forEach((name,i)=>globalThis[name]=originals[i]);}
assert.equal(allocations,0,'frame path reuses numeric storage');assert.doesNotMatch(preview.update.toString(),/\bnew\s|\[\s*\]/);
assert.equal(preview.mesh.instanceMatrix.array,heapMatrix);assert.equal(preview.mesh.geometry.attributes.birdMotion.array,heapMotion);
preview.reset();preview.update(0,{precip:'none',rate:0,snowDepth:1},90,true,true);assert.equal(preview.mesh.count,7);preview.dispose();
for(const weather of [{precip:'mix',rate:1},{precip:'hail',rate:1},{precip:'snow',rate:.5},{precip:'none',rate:0,clouds:{lightning:true}}]){const fx=mountBirds(root,options);fx.update(0,weather,90);assert.equal(fx.mesh.visible,false);fx.dispose();}
const pause=mountBirds(root,options);pause.update(0,dry,90);pause.update(1,dry,90);const held=pause.mesh.instanceMatrix.array.slice();pause.update(1,dry,90);assert.deepEqual(pause.mesh.instanceMatrix.array,held);pause.update(2,dry,0);pause.update(16,dry,0);assert.equal(pause.mesh.visible,false);pause.update(17,dry,90);assert.equal(pause.mesh.count,1);pause.update(37,dry,90);assert.equal(pause.mesh.count,14);pause.dispose();
// Exercise actual matrices through rain start/stop and all staggered arrivals.
const flight=mountBirds(root,options),prev=new Float64Array(14*8),seen=new Uint8Array(14),mat=new THREE.Matrix4(),pos=new THREE.Vector3(),quat=new THREE.Quaternion(),scale=new THREE.Vector3(),angles=new THREE.Euler(0,0,0,'YXZ');
for(let tick=0;tick<24000;tick++){
 const t=tick*.05,wet=t>=100&&t<140||t>=700&&t<750;flight.update(t,wet?rain:dry,90);
 for(let i=0;i<flight.mesh.count;i++){
  flight.mesh.getMatrixAt(i,mat);mat.decompose(pos,quat,scale);angles.setFromQuaternion(quat,'YXZ');const k=i*8;
  if(seen[i]){assert.ok(Math.hypot(pos.x-prev[k],pos.y-prev[k+1],pos.z-prev[k+2])<=2.251,'weather speed');assert.ok(Math.abs(Math.atan2(Math.sin(angles.y-prev[k+3]),Math.cos(angles.y-prev[k+3])))<=12*Math.PI/180+.001,'weather heading '+t+' bird '+i+' now '+angles.y+' prev '+prev[k+3]);assert.ok(Math.abs(angles.z-prev[k+4])<=10*Math.PI/180+.001,'weather bank');}
  const motion=flight.mesh.geometry.attributes.birdMotion,beat=motion.getX(i),strength=motion.getY(i),fold=motion.getZ(i);
  for(const lag of [0,.35]){const angle=.45*Math.sin(beat-lag)*strength*(1-fold);const slot=k+6+(lag?1:0);if(seen[i])assert.ok(Math.abs(angle-prev[slot])<=.45*18*.05+25*Math.PI/180,'weather wing jump beyond normal beat');prev[slot]=angle;}
  assert.ok(!(pos.x>=-50&&pos.x<=50&&pos.z>=-50&&pos.z<=50),'weather lot');assert.ok(pos.y>=0,'weather ground');
  prev[k]=pos.x;prev[k+1]=pos.y;prev[k+2]=pos.z;prev[k+3]=angles.y;prev[k+4]=angles.z;seen[i]=1;
 }
 for(let i=flight.mesh.count;i<14;i++)seen[i]=0;
}
flight.dispose();
console.log('birds passed');
"""

if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(out)
    raise SystemExit(1 if code is None else code)
