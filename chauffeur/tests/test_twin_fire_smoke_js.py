"""Production smoke builds and live frame gates, using real Three.js under Node."""
import sys
from twin_live_node_rig import run
from test_twin_untouched_house_js import COMMON, ROOT
from twin_editor_dom import run_node

DRIVER = r"""
const {buildFirePit,fireFlameMaterial,fireSmokeMaterial}=await import(file('static/twin/fire_pits.js'));
const {mergeStatic}=await import(file('static/twin/twin_generator.js'));
const {mountModes}=await import(file('static/twin/live/modes.js'));
const fragment=fireSmokeMaterial().fragmentShader;
assert.match(fragment,/#include <tonemapping_fragment>/);
assert.match(fragment,/#include <colorspace_fragment>/);
const smoothstep=(a,b,x)=>{const t=Math.max(0,Math.min(1,(x-a)/(b-a)));return t*t*(3-2*t);};
// Run production edge/density expressions over the entire card/noise range.
const densitySource=fragment.match(/float edge=([\s\S]+?)vec3 color=/)[0].split('vec3 color=')[0];
const density=new Function('vUv','n','smoothstep',
 'const abs=Math.abs;'+densitySource.replace(/\bfloat\b/g,'let')+'return alpha;');
let peak=0,peakY=0;
for(let y=0;y<=1.00001;y+=.01)for(let x=0;x<=1.00001;x+=.05)for(const n of [0,.3,.6,1]){
 const a=density({x,y},n,smoothstep);assert.ok(a>=0&&a<=.200001,'per-card alpha cap .20');
 if(a>peak){peak=a;peakY=y;}
}
assert.ok(peak>.199&&peakY>=.0999&&peakY<=.3501,'densest smoke overlaps just above the flame tips');
assert.ok(1-Math.pow(1-peak,4)>.55&&1-Math.pow(1-peak,4)<.60,'four-card composite remains wispy');
for(const y of [0,1])assert.equal(density({x:.5,y},1,smoothstep),0,'bottom/top vanish');
const fireMix=new Function('vUv','fireNight','smoothstep','return '+
 fragment.match(/color=mix\(color,smokeFire,([^;]+)\);/)[1]+';');
for(const y of [0,.2,.4])assert.equal(fireMix({y},1,smoothstep),.75,'bottom 40% is firelit');
assert.ok(fireMix({y:.5},1,smoothstep)>0&&fireMix({y:.5},1,smoothstep)<.75);
assert.equal(fireMix({y:.6},1,smoothstep),0,'firelight fades out by 60%');
assert.equal(fireMix({y:.2},0,smoothstep),0,'day smoke keeps ambient grey');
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
  assert.equal(new Set(m.geometry.attributes.smokePhase.array).size,4,'four cards in one mesh');
  m.geometry.computeBoundingBox();built[i].flame.geometry.computeBoundingBox();
  const h=built[i].flame.geometry.boundingBox.max.y;
  assert.ok(Math.abs(m.position.y+m.geometry.boundingBox.min.y-built[i].flame.position.y-.7*h)<1e-5);
  assert.ok(Math.abs(m.position.y+m.geometry.boundingBox.max.y-built[i].flame.position.y-2.5*h)<1e-5);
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
console.log('PASS smoke: four merged cards, one shared material, one draw per on wood pit, no gas/Low, off/stale gates, shared clock');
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
