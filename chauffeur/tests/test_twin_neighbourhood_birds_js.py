"""Bird geometry, deterministic paths, lifecycle and weather under real THREE."""
from pathlib import Path
from twin_editor_dom import run_node
from test_twin_neighbourhood_geometry_js import DRIVER as GEOMETRY_DRIVER

ROOT = Path(__file__).resolve().parents[1]
DRIVER = GEOMETRY_DRIVER.split("const {groundLawnFactor")[0] + r"""
const THREE=await import('three');
const {birdGeometry,birdPlan,birdPlanSteps,birdPose,mountBirds,ridgePerches}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/birds.js').href);
const options={seed:61,tier:'high',lotRect:[-50,-50,50,50],centre:[0,0],radiusFt:450,height:()=>0,
 perches:Array.from({length:10},(_,i)=>({x:160+i*8,y:20,z:150,ridge:'r'+Math.floor(i/3)}))};
const g=birdGeometry();
const triCount=g.attributes.position.count/3;
assert.ok(triCount<=60,'triangle limit 60, got '+triCount);
g.computeBoundingBox();
assert.equal(g.boundingBox.max.x-g.boundingBox.min.x,3);
assert.equal(g.boundingBox.max.z-g.boundingBox.min.z,1.5);
assert.equal(g.boundingBox.min.y,0,'feet at Y=0');

// Normals right on both sides, and body (beak through tail) is one connected closed shape.
{
 const pos=g.attributes.position,nor=g.attributes.normal,bw=g.attributes.birdWing;
 const bodyAdj=new Map(),bodyVerts=new Set();
 let signedVol=0,wingLeft=0,wingRight=0,bodyMinZ=Infinity,bodyMaxZ=-Infinity;
 const keyOf=i=>pos.getX(i).toFixed(4)+','+pos.getY(i).toFixed(4)+','+pos.getZ(i).toFixed(4);
 for(let t=0;t<triCount;t++){
  const i0=t*3,i1=i0+1,i2=i0+2;
  const side=bw.getX(i0),seg=bw.getY(i0);
  if(side!==0){
   for(const i of [i0,i1,i2])assert.ok(nor.getY(i)>0.5,'wing normal +Y side '+side);
   if(side<0)wingLeft++;else wingRight++;
  }else if(seg<1.5){
   const ax=pos.getX(i0),ay=pos.getY(i0),az=pos.getZ(i0);
   const bx=pos.getX(i1),by=pos.getY(i1),bz=pos.getZ(i1);
   const cx=pos.getX(i2),cy=pos.getY(i2),cz=pos.getZ(i2);
   signedVol+=(ax*(by*cz-bz*cy)+ay*(bz*cx-bx*cz)+az*(bx*cy-by*cx))/6;
   const ks=[keyOf(i0),keyOf(i1),keyOf(i2)];
   for(const i of [i0,i1,i2]){bodyMinZ=Math.min(bodyMinZ,pos.getZ(i));bodyMaxZ=Math.max(bodyMaxZ,pos.getZ(i));}
   for(const k of ks){bodyVerts.add(k);if(!bodyAdj.has(k))bodyAdj.set(k,new Set());}
   for(let e=0;e<3;e++){const u=ks[e],v=ks[(e+1)%3];bodyAdj.get(u).add(v);bodyAdj.get(v).add(u);}
  }
 }
 assert.ok(wingLeft>0&&wingRight===wingLeft,'symmetric wings');
 assert.ok(signedVol>0,'closed body has outward winding');
 assert.equal(bodyMinZ,-0.75,'body includes beak tip');
 assert.equal(bodyMaxZ,0.75,'body includes tail tip');
 const seenB=new Set(),q=[bodyVerts.values().next().value];seenB.add(q[0]);
 while(q.length){const u=q.pop();for(const v of bodyAdj.get(u))if(!seenB.has(v)){seenB.add(v);q.push(v);}}
 assert.equal(seenB.size,bodyVerts.size,'body including beak and tail is one connected shape');
 // Perched pose (fold=1, pitch=0.61 rad around y=0.28): nothing sinks more than 0.1 ft below ridge Y=0.
 const cp=Math.cos(0.61),sp=Math.sin(0.61);
 for(let i=0;i<pos.count;i++){
  const side=bw.getX(i),seg=bw.getY(i),py=pos.getY(i),pz=pos.getZ(i);
  let y=py;
  if(side!==0){
   const u=Math.max(0,Math.min(1,(Math.abs(pos.getX(i))-0.13)/1.37));
   const v=Math.max(0,Math.min(1,(pz+0.30)/0.52));
   const hh=0.095*Math.sin(u*2.5+0.55)*(1-0.68*u)+0.015;
   const fy=0.425+(0.462-0.425)*u+(v-0.5)*2*hh,fz=-0.23+0.80*u*(0.42+0.58*u)+(v-0.5)*0.04*(1-u);
   y=0.28+(fy-0.28)*cp-fz*sp;
  }else if(seg>1.5){y=py;}
  else if(seg>0.5){y=py+(0.28+0.15*cp+0.34*sp-0.43);}
  else{y=0.28+(py-0.28)*cp-pz*sp;}
  assert.ok(y>=-0.1,'perched vertex sinks <=0.1 ft, got '+y);
 }
}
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
  flight.mesh.getMatrixAt(i,mat);mat.decompose(pos,quat,scale);angles.setFromQuaternion(quat,'YXZ');const id=flight.mesh.userData.birdIds[i],k=id*8;
  if(seen[id]){assert.ok(Math.hypot(pos.x-prev[k],pos.y-prev[k+1],pos.z-prev[k+2])<=2.251,'weather speed');assert.ok(Math.abs(Math.atan2(Math.sin(angles.y-prev[k+3]),Math.cos(angles.y-prev[k+3])))<=12*Math.PI/180+.001,'weather heading '+t+' bird '+i+' now '+angles.y+' prev '+prev[k+3]);assert.ok(Math.abs(angles.z-prev[k+4])<=10*Math.PI/180+.001,'weather bank');}
  const motion=flight.mesh.geometry.attributes.birdMotion,beat=motion.getX(i),strength=motion.getY(i),fold=motion.getZ(i);
  for(const lag of [0,.35]){const angle=.45*Math.sin(beat-lag)*strength*(1-fold);const slot=k+6+(lag?1:0);if(seen[id])assert.ok(Math.abs(angle-prev[slot])<=.45*18*.05+25*Math.PI/180,'weather wing jump beyond normal beat');prev[slot]=angle;}
  assert.ok(!(pos.x>=-50&&pos.x<=50&&pos.z>=-50&&pos.z<=50),'weather lot');assert.ok(pos.y>=0,'weather ground');
  prev[k]=pos.x;prev[k+1]=pos.y;prev[k+2]=pos.z;prev[k+3]=angles.y;prev[k+4]=angles.z;seen[id]=1;
 }
 for(let id=0;id<14;id++)if(!flight.mesh.userData.birdIds.slice(0,flight.mesh.count).includes(id))seen[id]=0;
}
flight.dispose();

// Bank sign: bird leans INTO its turn (never out of it) for circling, perch loop and perch-to-perch.
{
 const bOpts={...options,perches:[{x:160,y:20,z:150,ridge:'solo'},{x:220,y:20,z:150,ridge:'pairA'},{x:260,y:22,z:190,ridge:'pairB'}]};
 const bp=birdPlan(bOpts),p0=new Float64Array(8),p1=new Float64Array(8),p2=new Float64Array(8);
 const dt=0.05,q=new THREE.Quaternion(),eu=new THREE.Euler(0,0,0,'YXZ'),up=new THREE.Vector3();
 let circleChecks=0,perchChecks=0;
 for(let i=0;i<bp.count;i++){
  const isPerch=!!bp.birds[i].perch;
  for(let k=1;k<4000;k++){
   const t=k*dt;
   birdPose(bp,i,t-dt,p0);birdPose(bp,i,t,p1);birdPose(bp,i,t+dt,p2);
   if(p1[6]>0.5||Math.abs(p1[4])<0.01)continue;
   const vx=(p2[0]-p0[0])/(2*dt),vz=(p2[2]-p0[2])/(2*dt),sp=Math.hypot(vx,vz);
   if(sp<0.5)continue;
   const ax=(p2[0]-2*p1[0]+p0[0])/(dt*dt),az=(p2[2]-2*p1[2]+p0[2])/(dt*dt);
   const vhx=vx/sp,vhz=vz/sp,at=ax*vhx+az*vhz,apx=ax-at*vhx,apz=az-at*vhz;
   if(Math.hypot(apx,apz)<0.05)continue;
   eu.set(0,p1[3],p1[4]);q.setFromEuler(eu);up.set(0,1,0).applyQuaternion(q);
   const leanInto=up.x*apx+up.z*apz;
   assert.ok(leanInto>0,'bird '+i+' t='+t.toFixed(2)+' leans out of turn: bank='+p1[4]+' dot='+leanInto);
   if(isPerch)perchChecks++;else circleChecks++;
  }
 }
 assert.ok(circleChecks>1000,'verified circling bank sign: '+circleChecks);
 assert.ok(perchChecks>100,'verified perch loop/flight bank sign: '+perchChecks);
}

// Tree-top clearance along circling paths over 20 simulated minutes with trees up to 95 ft.
{
 const forest=[];
 for(let gx=-380;gx<=380;gx+=18)for(let gz=-380;gz<=380;gz+=18){
  if(Math.hypot(gx,gz)>420||(gx>=-65&&gx<=65&&gz>=-65&&gz<=65))continue;
  const h=40+55*(((Math.sin(gx*.037)*Math.cos(gz*.041))+1)*.5);
  forest.push({x:gx,y:h,z:gz,tree:true,ridge:'t'+forest.length});
 }
 // Add explicit 95 ft trees scattered through the woods.
 for(let k=0;k<40;k++){const a=k/40*Math.PI*2;forest.push({x:Math.cos(a)*220,y:95,z:Math.sin(a)*220,tree:true,ridge:'tall'+k});}
 const tStart=performance.now();
 const fp=birdPlan({...options,treeTops:forest});
 const planMs=performance.now()-tStart;
 console.log('birdPlan with',forest.length,'trees ms:',planMs.toFixed(2));
 assert.ok(fp.circling>0,'has circling birds');
 const pathMax=new Float64Array(fp.circling).fill(-Infinity);
 const samples=2400; // 20 simulated minutes at 0.5 s step
 const pOut=new Float64Array(8);
 for(let step=0;step<=samples;step++){
  const t=step*0.5;
  for(let i=0;i<fp.circling;i++){
   birdPose(fp,i,t,pOut);
   const [x,y,z]=pOut;
   let localTop=-Infinity;
   for(let j=0;j<forest.length;j++){const tr=forest[j];if(Math.hypot(tr.x-x,tr.z-z)<=15&&tr.y>localTop)localTop=tr.y;}
   if(localTop>pathMax[i])pathMax[i]=localTop;
   assert.ok(y>=45-0.05,'circling >=45 ft above ground, got '+y);
   if(localTop>-Infinity)assert.ok(y>=localTop+12-0.05,'circling bird '+i+' t='+t+' y='+y+' localTop='+localTop);
   assert.ok(!(x>=-50&&x<=50&&z>=-50&&z<=50),'circling outside lot');
   assert.ok(Math.hypot(x,z)<=450.001,'circling inside stage');
  }
 }
 // Verify upper bound (<= 45 ft above tallest tree under each bird's own path).
 for(let i=0;i<fp.circling;i++){
  assert.ok(pathMax[i]>=85,'path actually passes over tall trees: '+pathMax[i]);
  for(let step=0;step<=samples;step+=10){
   birdPose(fp,i,step*0.5,pOut);
   assert.ok(pOut[1]<=pathMax[i]+45+0.05,'circling bird '+i+' y='+pOut[1]+' too high above pathMax='+pathMax[i]);
  }
 }
}

// Storm exit, dry return and perch-to-perch flights clear roofs and tall trees (up to 95 ft).
{
 const perches=[
  {x:160,y:20,z:150,ridge:'rA'},
  {x:220,y:20,z:150,ridge:'rB'},
  {x:190,y:34,z:150,ridge:'rMidRoof'}, // taller roof right between rA and rB
 ];
 // Put 95 ft trees right along perch-to-perch, storm exit and dry return corridors!
 const tallTrees=[];
 for(let d=190;d<=430;d+=20){
  for(let off=-30;off<=30;off+=15){
   const ang=Math.atan2(150,190),cx=Math.cos(ang)*d-Math.sin(ang)*off,cz=Math.sin(ang)*d+Math.cos(ang)*off;
   if(Math.hypot(cx,cz)<=440&&Math.hypot(cx-160,cz-150)>10&&Math.hypot(cx-220,cz-150)>10)tallTrees.push({x:cx,y:95,z:cz});
  }
 }
 // Also surround the circling orbit with 95 ft trees.
 for(let k=0;k<48;k++){const a=k/48*Math.PI*2;tallTrees.push({x:Math.cos(a)*240,y:95,z:Math.sin(a)*240});}
 const obsRoot=new THREE.Group();
 const obsFlight=mountBirds(obsRoot,{...options,perches,treeTops:tallTrees});
 const prev2=new Float64Array(14*8),seen2=new Uint8Array(14);
 const m2=new THREE.Matrix4(),p2=new THREE.Vector3(),q2=new THREE.Quaternion(),s2=new THREE.Vector3(),e2=new THREE.Euler(0,0,0,'YXZ');
 let exitChecks=0,retChecks=0,perchFlyChecks=0;
 // Run through perched flight, rain exit (100..120), dry wait (120..180), dry return (180..220).
 for(let tick=0;tick<4800;tick++){
  const t=tick*0.05,wet=t>=100&&t<120;
  obsFlight.update(t,wet?rain:dry,90);
  const motion=obsFlight.mesh.geometry.attributes.birdMotion;
  for(let i=0;i<obsFlight.mesh.count;i++){
   obsFlight.mesh.getMatrixAt(i,m2);m2.decompose(p2,q2,s2);e2.setFromQuaternion(q2,'YXZ');
   const fold=motion.getZ(i),id=obsFlight.mesh.userData.birdIds[i],k=id*8;
   if(seen2[id]){
    assert.ok(Math.hypot(p2.x-prev2[k],p2.y-prev2[k+1],p2.z-prev2[k+2])<=2.251,'obstacle speed at t='+t.toFixed(2)+' bird '+i);
    assert.ok(Math.abs(Math.atan2(Math.sin(e2.y-prev2[k+3]),Math.cos(e2.y-prev2[k+3])))<=12*Math.PI/180+.001,'obstacle heading at t='+t.toFixed(2));
    assert.ok(Math.abs(e2.z-prev2[k+4])<=10*Math.PI/180+.001,'obstacle bank at t='+t.toFixed(2));
   }
   assert.ok(!(p2.x>=-50&&p2.x<=50&&p2.z>=-50&&p2.z<=50),'obstacle lot');
   assert.ok(p2.y>=0,'obstacle ground');
   // Check obstacle clearance whenever flying away from a perch endpoint.
   const nearPerch=perches.some(pr=>Math.hypot(p2.x-pr.x,p2.z-pr.z)<6);
   if(fold<0.95&&!nearPerch){
    for(const tr of tallTrees)if(Math.hypot(tr.x-p2.x,tr.z-p2.z)<=10){
     assert.ok(p2.y>tr.y,'bird '+i+' t='+t.toFixed(2)+' hit tree y='+p2.y.toFixed(1)+' <= '+tr.y);
    }
    for(const rf of perches)if(Math.hypot(rf.x-p2.x,rf.z-p2.z)<=14){
     assert.ok(p2.y>rf.y,'bird '+i+' t='+t.toFixed(2)+' hit roof y='+p2.y.toFixed(1)+' <= '+rf.y);
    }
    if(wet)exitChecks++;else if(t>=180&&t<=215)retChecks++;else perchFlyChecks++;
   }
   prev2[k]=p2.x;prev2[k+1]=p2.y;prev2[k+2]=p2.z;prev2[k+3]=e2.y;prev2[k+4]=e2.z;seen2[id]=1;
  }
  for(let id=0;id<14;id++)if(!obsFlight.mesh.userData.birdIds.slice(0,obsFlight.mesh.count).includes(id))seen2[id]=0;
 }
 assert.ok(exitChecks>500,'checked storm exit obstacle clearance: '+exitChecks);
 assert.ok(retChecks>500,'checked dry return obstacle clearance: '+retChecks);
 assert.ok(perchFlyChecks>500,'checked perch/circling obstacle clearance: '+perchFlyChecks);
 obsFlight.dispose();
}

// Repeated weather, dusk and winter changes preserve identity and drawn continuity.
for(const scenario of ['control','early','return5','return12','return25','dusk','clear5','clearRestart','toggle','winter','winterUndo','duskUndo']){
 const f=mountBirds(root,options),previous=new Map();let maxStep=0;
 for(let tick=0;tick<=8400;tick++){
  const t=tick*.05;let wet=t>=100&&t<140,alt=90,winter=false;
  if(scenario==='early')wet=wet||t>=170;
  if(scenario.startsWith('return'))wet=wet||t>=200+Number(scenario.slice(6));
  if(scenario==='dusk'&&t>=205)alt=0;
  if(scenario==='clear5')wet=t>=100&&t<105;
  if(scenario==='clearRestart')wet=t>=100&&t<105||t>=108;
  if(scenario==='toggle')wet=t>=100&&t<400&&Math.floor((t-100)/7)%2===0;
  if(scenario==='winter'){wet=false;winter=t>=100&&t<140;}
  if(scenario==='winterUndo'){wet=false;winter=t>=100&&t<105;}
  if(scenario==='duskUndo'){wet=false;alt=t>=100&&t<105?0:90;}
  f.update(t,wet?rain:dry,alt,true,winter);
  const current=new Map(),ids=f.mesh.userData.birdIds;
  for(let j=0;j<f.mesh.count;j++){
   f.mesh.getMatrixAt(j,mat);mat.decompose(pos,quat,scale);angles.setFromQuaternion(quat,'YXZ');
   const id=ids?ids[j]:j,old=previous.get(id),v=[pos.x,pos.y,pos.z,angles.y,angles.z];
   const motion=f.mesh.geometry.attributes.birdMotion,beat=motion.getX(j),strength=motion.getY(j),fold=motion.getZ(j);
   for(const lag of [0,.35])v.push(.45*Math.sin(beat-lag)*strength*(1-fold));
   current.set(id,v);
   if(old){const d=Math.hypot(v[0]-old[0],v[1]-old[1],v[2]-old[2]);maxStep=Math.max(maxStep,d);assert.ok(d<=2.251,scenario+' jump '+t+' bird '+id+' '+d);assert.ok(Math.abs(Math.atan2(Math.sin(v[3]-old[3]),Math.cos(v[3]-old[3])))<=12*Math.PI/180+.001,scenario+' heading');assert.ok(Math.abs(v[4]-old[4])<=10*Math.PI/180+.001,scenario+' bank');for(let k=5;k<7;k++)assert.ok(Math.abs(v[k]-old[k])<=.45*18*.05+25*Math.PI/180,scenario+' wings');}
   else if(t>0)assert.ok(Math.hypot(Math.max(Math.abs(pos.x)-50,0),Math.max(Math.abs(pos.z)-50,0))>=199.9,scenario+' appears near lot');
  }
  for(const [id,v] of previous)if(!current.has(id)){assert.ok(Math.hypot(v[0],v[2])>=447,scenario+' vanishes inside stage '+t);assert.ok(Math.hypot(Math.max(Math.abs(v[0])-50,0),Math.max(Math.abs(v[2])-50,0))>=200,scenario+' vanishes near lot');}
  previous.clear();for(const [id,v] of current)previous.set(id,v);
 }
 f.dispose();
}



// Calm mode must restart the dry minute and must remove winter birds immediately.
{
 const opts={...options,reducedMotion:true},f=mountBirds(root,opts);
 for(let tick=0;tick<=5600;tick++){
  const t=tick*.05,wet=t>=100&&t<200&&(t-100)%30<10;
  f.update(t,wet?rain:dry,90);
  if(t>=100&&t<250)assert.equal(f.mesh.count,0,'calm shower dry minute '+t);
 }
 f.dispose();
 const calm=mountBirds(root,opts);calm.update(0,dry,90);calm.update(.05,dry,90,true,true);
 assert.ok(Array.from(calm.mesh.userData.birdIds.slice(0,calm.mesh.count)).every(i=>i%2===1),'calm winter immediate');
 calm.update(.1,rain,90);opts.reducedMotion=false;calm.update(.15,rain,90);assert.equal(calm.mesh.count,0,'live calm switch in rain');calm.dispose();
}
// Turning a returning bird around must not leave it hovering near the edge.
for(const delay of Array.from({length:24},(_,i)=>(i+1)*.5)){
 const f=mountBirds(root,options),previous=new Map(),slow=new Map();
 for(let tick=0;tick<4600;tick++){
  const t=tick*.05,restart=200+delay,wet=t>=100&&t<140||t>=restart;
  f.update(t,wet?rain:dry,90);
  const current=new Map();
  for(let j=0;j<f.mesh.count;j++){
   const id=f.mesh.userData.birdIds[j];f.mesh.getMatrixAt(j,mat);pos.setFromMatrixPosition(mat);
   const v=[pos.x,pos.y,pos.z],old=previous.get(id);current.set(id,v);
   if(old&&t>restart&&t<restart+14&&!options.perches.some(p=>Math.hypot(p.x-pos.x,p.z-pos.z)<6)){
    const speed=Math.hypot(...v.map((x,k)=>x-old[k]))/.05;
    slow.set(id,speed<5?(slow.get(id)||0)+.05:0);
    assert.ok(slow.get(id)<=1.001,'return hover delay '+delay+' bird '+id+' at '+t);
   }
  }
  previous.clear();for(const [id,v] of current)previous.set(id,v);
 }
 f.dispose();
}

// Planning is resumable and agrees exactly with the synchronous test wrapper.
{
 const trees=Array.from({length:6000},(_,i)=>({x:-420+(i%80)*10.5,z:-390+Math.floor(i/80)*10.5,y:45+i%51,tree:true,ridge:'t'+i}));
 const roofs=Array.from({length:450},(_,i)=>({x:-390+i%30*26,z:-360+Math.floor(i/30)*48,y:20+i%12,ridge:'r'+i}));
 const opts={...options,treeTops:trees,perches:[...roofs,...trees]};
 const iterator=birdPlanSteps(opts),start=performance.now();let next,longest=0,cpu=0,slices=0;
 do{const began=performance.now();do{next=iterator.next();}while(!next.done&&performance.now()-began<3);const elapsed=performance.now()-began;longest=Math.max(longest,elapsed);cpu+=elapsed;slices++;if(!next.done)await new Promise(r=>setTimeout(r,0));}while(!next.done);
 const total=performance.now()-start;
 assert.deepEqual(JSON.parse(JSON.stringify(next.value)),JSON.parse(JSON.stringify(birdPlan(opts))));assert.ok(slices>1);
 console.log('BIRD_PLAN_6000_450 longest slice ms',longest.toFixed(3),'CPU ms',cpu.toFixed(3),'total ms',total.toFixed(3));
}
console.log('birds passed');
"""

if __name__ == '__main__':
    code, out = run_node(DRIVER, {'root': ROOT.as_posix()})
    print(out)
    raise SystemExit(1 if code is None else code)
