"""Production smoke builds and live frame gates, using real Three.js under Node."""
import sys
from twin_live_node_rig import run
from test_twin_untouched_house_js import COMMON, ROOT
from twin_editor_dom import run_node

DRIVER = r"""
const {buildFirePit,fireFlameMaterial,fireSmokeMaterial}=await import(file('static/twin/fire_pits.js'));
const {mergeStatic}=await import(file('static/twin/twin_generator.js'));
const {mountModes}=await import(file('static/twin/live/modes.js'));
const material=fireSmokeMaterial(),fragment=material.fragmentShader,vertex=material.vertexShader;
assert.match(fragment,/#include <tonemapping_fragment>/);
assert.match(fragment,/#include <colorspace_fragment>/);
const smoothstep=(a,b,x)=>{const t=Math.max(0,Math.min(1,(x-a)/(b-a)));return t*t*(3-2*t);};
// Execute the production puff density across its radius, life and noise ranges.
const densitySource=fragment.match(/float edge=([\s\S]+?)vec3 color=/)[0].split('vec3 color=')[0];
const density=new Function('vCorner','vHeight','n','smoothstep',
 'const length=v=>Math.hypot(v.x,v.y);'+densitySource.replace(/\bfloat\b/g,'let')+'return alpha;');
let peak=0;
for(let h=0;h<=1.00001;h+=.01)for(let x=-1;x<=1.00001;x+=.05)for(const n of [0,.3,.6,1]){
 const a=density({x,y:0},h,n,smoothstep);assert.ok(a>=0&&a<=.220001,'per-puff alpha cap .22');peak=Math.max(peak,a);
}
assert.ok(peak>.219,'puffs retain visible density');
for(const h of [.15,.3,.5])assert.equal(density({x:0,y:0},h,1,smoothstep),.22,'full alpha between fade-in and fade-out');
for(const h of [0,1])assert.equal(density({x:0,y:0},h,1,smoothstep),0,'recycle endpoints vanish');
assert.ok(density({x:0,y:0},.075,1,smoothstep)<density({x:0,y:0},.15,1,smoothstep),'first 15% fades in');
assert.ok(density({x:0,y:0},.75,1,smoothstep)<density({x:0,y:0},.5,1,smoothstep),'last 50% fades out');
for(const h of [1e-7,1-1e-7])assert.ok(density({x:0,y:0},h,1,smoothstep)<1e-10,'no recycle pop');
for(const corner of [{x:1,y:0},{x:0,y:1},{x:.8,y:.8}])
 assert.equal(density(corner,.3,1,smoothstep),0,'round puff edges disappear');
const fireMix=new Function('vHeight','fireNight','smoothstep','return '+
 fragment.match(/color=mix\(color,smokeFire,([^;]+)\);/)[1]+';');
for(const h of [0,.2,.4])assert.equal(fireMix(h,1,smoothstep),.75,'bottom 40% is firelit');
assert.ok(fireMix(.5,1,smoothstep)>0&&fireMix(.5,1,smoothstep)<.75);
assert.equal(fireMix(.6,1,smoothstep),0,'firelight fades out by 60%');
assert.equal(fireMix(.2,0,smoothstep),0,'day smoke keeps ambient grey');
// Translate only GLSL vector constructors/matrix operations; all production scalar
// expansion, motion, scale and camera-facing expressions execute unchanged in Node.
const expansion=vertex.split('void main(){')[1].split('gl_Position=')[0]
 .replace(/\b(?:float|vec[234])\s+(?=[a-zA-Z_])/g,'let ')
 .replace('p=position','p=position.clone()')
 .replace('world=modelMatrix*vec4(p,1.)','world=new THREE.Vector4(p.x,p.y,p.z,1).applyMatrix4(modelMatrix)')
 .replace('vec2(dz,-dx)','new THREE.Vector2(dz,-dx)')
 .replace('dot(right,right)','right.lengthSq()')
 .replace('vec2(viewMatrix[0][0],viewMatrix[2][0])','new THREE.Vector2(viewMatrix.elements[0],viewMatrix.elements[8])')
 .replace('normalize(right)','right.clone().normalize()')
 .replace('length(modelMatrix[0].xyz)','Math.hypot(...modelMatrix.elements.slice(0,3))');
const expand=new Function('THREE','position','smokeCorner','smokePuff','smokeHeight','time','cameraPosition','modelMatrix','viewMatrix',
 'const fract=x=>x-Math.floor(x),mix=(a,b,t)=>a+(b-a)*t,clamp=(x,a,b)=>Math.max(a,Math.min(b,x)),sin=Math.sin,cos=Math.cos;let vCorner,vPhase,vHeight;'+
 expansion+'return {world:new THREE.Vector3(world.x,world.y,world.z),h,size};');
let seconds=10;
Object.defineProperty(globalThis,'performance',{value:{now:()=>seconds*1000},configurable:true});
for(const tier of ['high','medium','low']){
 const scene=new THREE.Scene(),cache=new Map(),pits=[];
 const plain=(name,color,extra={})=>{
  if(!cache.has(name))cache.set(name,extra.fireShader?fireFlameMaterial():new THREE.MeshStandardMaterial({name,color,...extra}));
  return cache.get(name);
 };
 const built=[];
 for(const [i,fuel] of ['wood','wood','gas'].entries()){
  const pit={id:'pit'+i,at:[i*8,0],radius:i===0?2:.9,fuel,entity:'switch.pit'+i};pits.push(pit);
  built.push(buildFirePit(scene,pit,0,{id:'fire_pit:'+pit.id,tier,plain,mat:()=>new THREE.MeshStandardMaterial()}));
 }
 assert.ok(!built[2].smoke,'gas never builds smoke');
 const smokes=scene.children.filter(m=>m.userData.fireSmoke);
 assert.equal(smokes.length,tier==='low'?0:2);
 for(const [i,m] of smokes.entries()){
  assert.equal(m,built[i].smoke);assert.equal(m.visible,false);
  assert.equal(m.material.blending,THREE.NormalBlending);assert.equal(m.material.transparent,true);
  assert.equal(m.material.depthWrite,false);assert.equal(m.material.forceSinglePass,true);
  assert.equal(m.geometry.userData.bakeExcluded,true);assert.ok(m.renderOrder>built[i].flame.renderOrder);
  assert.doesNotMatch(m.material.vertexShader+m.material.fragmentShader,/\bsampler\w*\b/);
  assert.equal((m.material.fragmentShader.split('void main(){')[1].match(/noise21\(/g)||[]).length,2);
  for(const [name,hex] of [['smokeDark',0x7d736a],['smokeLight',0xa39a90],['smokeFire',0xc0703a]])
   assert.equal(m.material.uniforms[name].value.getHex(),hex);
  const {position,smokeCorner,smokePuff,smokeHeight}=m.geometry.attributes;
  assert.equal(smokeCorner.itemSize,2);assert.equal(smokePuff.itemSize,4);
  assert.equal(position.count,30,'five merged two-triangle quads');assert.equal(m.geometry.groups.length,0,'one draw');
  built[i].flame.geometry.computeBoundingBox();const h=built[i].flame.geometry.boundingBox.max.y;
  const width=built[i].flame.geometry.parameters.width;
  assert.equal(new Set(Array.from({length:5},(_,p)=>smokePuff.getZ(p*6))).size,5,'five staggered puffs');
  for(const scale of [1,.3048]){
   const transform=new THREE.Matrix4().compose(m.position,new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0,1,0),.4),new THREE.Vector3().setScalar(scale));
   const base=new THREE.Vector3().setFromMatrixPosition(transform);
   for(const angle of [0,Math.PI/2,Math.PI,3*Math.PI/2]){
    const camera=new THREE.PerspectiveCamera(40,1,.01,1000);
    camera.position.copy(base).add(new THREE.Vector3(Math.sin(angle)*30*scale,5*scale,Math.cos(angle)*30*scale));
    camera.lookAt(base.clone().add(new THREE.Vector3(0,h*1.6*scale,0)));camera.updateMatrixWorld();
    for(const time of [0,.1,1,3,5,9.257,20,100])for(let puff=0;puff<5;puff++){
     const points=[];let expectedSize;
     for(let j=puff*6;j<(puff+1)*6;j++){
      const corner={x:smokeCorner.getX(j),y:smokeCorner.getY(j)};
      const data={x:smokePuff.getX(j),y:smokePuff.getY(j),z:smokePuff.getZ(j),w:smokePuff.getW(j)};
      const out=expand(THREE,new THREE.Vector3().fromBufferAttribute(position,j),corner,data,smokeHeight.getX(j),time,camera.position,transform,camera.matrixWorldInverse);
      assert.ok(out.world.y<=base.y+2.5*h*scale+1e-6,'expanded plume top never exceeds 2.5 flame heights');
      assert.ok(out.world.y>=base.y+.7*h*scale-1e-6,'plume starts at .7 flame heights');
      assert.ok(out.size>=.6*width-1e-6&&out.size<=1.8*width+1e-6,'puffs grow from .6 to 1.8 flame widths');
      const local=out.world.clone().applyMatrix4(transform.clone().invert());
      assert.ok(m.geometry.boundingSphere.containsPoint(local),'CPU culling sphere encloses expanded billboard');
      points.push(out.world.applyMatrix4(camera.matrixWorldInverse));expectedSize=out.size*scale;
     }
     const projectedWidth=Math.max(...points.map(p=>p.x))-Math.min(...points.map(p=>p.x));
     assert.ok(projectedWidth>=expectedSize*.5,'camera-space quad width never collapses at any orbit angle');
     const screen=points.map(p=>p.clone().applyMatrix4(camera.projectionMatrix));
     const expectedScreen=expectedSize*camera.projectionMatrix.elements[0]/(-points.reduce((sum,p)=>sum+p.z,0)/points.length);
     assert.ok(Math.max(...screen.map(p=>p.x))-Math.min(...screen.map(p=>p.x))>=expectedScreen*.5,'perspective-projected width stays above 50%');
    }
   }
  }
  const data={x:smokePuff.getX(0),y:smokePuff.getY(0),z:smokePuff.getZ(0),w:smokePuff.getW(0)};
  const sample=t=>expand(THREE,new THREE.Vector3().fromBufferAttribute(position,0),{x:0,y:0},data,h,t,new THREE.Vector3(0,5,30),new THREE.Matrix4(),new THREE.Matrix4());
  assert.ok(Math.abs((sample(.01).h-sample(0).h)*1.8/.01-.35)<1e-6,'rise is .35 flame heights/s');
  m.material.onBeforeRender({toneMappingExposure:1.2});assert.equal(m.material.uniforms.fireNight.value,1);
  m.material.onBeforeRender({toneMappingExposure:1});assert.equal(m.material.uniforms.fireNight.value,0);
 }
 if(smokes.length)assert.equal(smokes[0].material,smokes[1].material,'all pits share smoke material');
 mergeStatic(scene);
 assert.equal(scene.children.filter(m=>m.userData.fireSmoke).length,smokes.length,'batching preserves pit gates');
 const states=Object.fromEntries(pits.map(p=>[p.entity,{state:'on',attributes:{}}]));let stale=false;
 const view={tier,scene,plan:{buildings:[],site:{fire_pit:pits}},renderer3:{domElement:document.createElement('canvas')},
  camera:new THREE.PerspectiveCamera(),groups:{levels:{}},controls:{target:new THREE.Vector3()},setLiveLamps(){}};
 const live={layout:()=>({rooms:[],devices:[],markers:[]}),peek:()=>states,stale:()=>stale,subscribe:()=>()=>{},looks:()=>({})};
 const mode=mountModes(view,live);mode.setMode('lights');
 const draws=()=>scene.children.filter(m=>m.userData.fireSmoke&&m.visible).length;
 assert.equal(draws(),tier==='low'?0:2,'one draw per lit wood pit');
 if(tier!=='low'){
  view.tier='low';mode.update();assert.equal(draws(),0,'live Low also gates smoke built on High');
  view.tier=tier;mode.update();assert.equal(draws(),2);
 }
 seconds=11;mode.draw();for(const m of smokes)assert.equal(m.material.uniforms.time.value,seconds);
 seconds=12;mode.draw();for(const m of smokes)assert.equal(m.material.uniforms.time.value,seconds);
 states[pits[0].entity].state='off';mode.update();assert.equal(draws(),tier==='low'?0:1);
 stale=true;mode.update();assert.equal(draws(),0);
 stale=false;states[pits[0].entity].state='on';states[pits[1].entity].state='unavailable';mode.update();
 assert.equal(draws(),tier==='low'?0:1);
 mode.stop();assert.equal(draws(),0);
}
console.log('PASS smoke: five merged cylindrical billboard puffs, one shared material, one draw per on wood pit, no gas/Low, off/stale gates, shared clock');
"""

YARD_DRIVER = COMMON + r"""
const {buildYard}=await import(file('static/twin/twin_yard.js'));
const plan={buildings:[],site:{fire_pit:[
 {id:'wood-a',at:[0,0],radius:2,fuel:'wood',entity:'switch.a'},
 {id:'wood-b',at:[8,0],radius:2,fuel:'wood',entity:'switch.b'},
 {id:'gas',at:[16,0],radius:2,fuel:'gas',entity:'switch.gas'}]}};
for(const tier of ['low','high']){
 const out=await buildYard(plan,kit(),tier,{bakeSource:true});
 const smokes=[];out.group.traverse(m=>{if(m.userData.fireSmoke)smokes.push(m);});
 assert.equal(smokes.length,tier==='low'?0:2,'yard forwards tier through the real fire build and batching');
 if(smokes.length)assert.equal(smokes[0].material,smokes[1].material);
}
console.log('PASS real yard build forwards Low/High and retains independent smoke meshes');
"""

if __name__ == '__main__':
    code = run(DRIVER)
    if code:
        sys.exit(code)
    code, output = run_node(YARD_DRIVER, {'root': ROOT.as_posix()}, timeout=90)
    print(output)
    sys.exit(code or 0)
