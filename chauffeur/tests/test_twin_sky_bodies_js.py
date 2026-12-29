"""Sun, textured lunar terminator and catalogue stars under real three r187; no browser."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
from twin_editor_dom import PRELUDE, run_node

DRIVER = PRELUDE + r"""
const THREE=await import('three');
const {createBodies,discDiameterDeg}=await import(file('static/twin/sky/bodies.js'));
const {createStars,starDirection}=await import(file('static/twin/sky/stars.js'));
const catalogue=JSON.parse(readFileSync(new URL(file('static/twin/sky/assets/stars.json')),'utf8'));
const {transmittance,createSky}=await import(file('static/twin/sky/atmosphere.js'));
registerHooks({load(url,ctx,next){
  if(url.endsWith('three.module.js?body-keys'))return {format:'module',shortCircuit:true,source:readFileSync(new URL(url),'utf8')+'\nexport {WebGLPrograms};'};
  return next(url,ctx);
}});
const {WebGLPrograms}=await import(file('static/vendor/three-r187/three.module.js')+'?body-keys');
await test('cloud coverage and daylight compositing never darken the sky; High night is unchanged',()=>{
  const bodies=createBodies({cloudAttenuate:true}), moon=bodies.object.children[1];
  // Execute the production compositing tail in scalar JS, with identity tone
  // mapping (a monotonic tone curve preserves these inequalities).
  let tail=moon.material.fragmentShader.split('  float transmission=').at(-1);
  tail='let transmission='+tail;
  tail=tail.replace(/float /g,'let ').replace(/vec3\(0\.0,2\.0,0\.0\)/g,'[0,2,0]')
    .replace(/max\(/g,'Math.max(').replace(/vec4\(([^;]+)\);/g,'[$1];')
    .replace(/#include <[^>]+>/g,'').replace('gl_FragColor.rgb*=coverage;','gl_FragColor=gl_FragColor.map((v,i)=>i<3?v*coverage:v);')
    .replace(/}\s*$/,'');
  const composite=new Function('cloudAttenuate','daylight','cloudTransmittance','result','sky',
    'let edge=1,enabled=1,cloudRay=[0,1,0],gl_FragColor; const held=v=>Math.max(0,Math.min(v,4096));'+tail+
    ';return gl_FragColor.map((v,i)=>i<3?v+sky[i]*(1-gl_FragColor[3]):v);');
  for(const day of [false,true])for(const transmission of [0,.3,1])for(const brightness of [0,.001,.5,16]) {
    const sky=day?[.6,.8,1]:[.009,.012,.022];
    const pixel=composite(1,day?1:0,()=>transmission,{r:brightness,g:brightness,b:brightness},sky);
    for(let i=0;i<3;i++)assert(pixel[i]>=sky[i],JSON.stringify({day,transmission,brightness,pixel}));
    if(transmission===0)assert.deepEqual(pixel.slice(0,3),sky);
    const dayHigh=composite(0,1,()=>transmission,{r:brightness,g:brightness,b:brightness},sky);
    for(let i=0;i<3;i++)assert(dayHigh[i]>=sky[i]);
  }
  const nightHigh=composite(0,0,()=>1,{r:.5,g:.4,b:.3},[.01,.02,.03]);
  assert.deepEqual(nightHigh,[.5,.4,.3,1],'opaque High night retains the old blend');
  bodies.update({sunDir:[0,1,0]});assert.equal(moon.material.uniforms.daylight.value,1);
  bodies.update({sunDir:[0,-1,0]});assert.equal(moon.material.uniforms.daylight.value,0);
  assert.equal(moon.material.blendSrc,THREE.OneFactor);
  assert.equal(moon.material.blendDst,THREE.OneMinusSrcAlphaFactor);
  const stars=createStars(null,{cloudAttenuate:true});
  stars.update({moonDir:[0,1,0],sunAltDeg:-30});
  const u=stars.object.material.uniforms;
  assert.equal(u.moonMask.value,1);
  // Evaluate the same lunar projection used on the star's fragment ray.
  const ray=u.moonDirection.value.clone(), forward=ray.dot(u.moonDirection.value);
  const x=ray.dot(u.moonRight.value)/(forward*u.moonRadius.value);
  const y=ray.dot(u.moonUp.value)/(forward*u.moonRadius.value*u.moonFlatten.value);
  assert.equal(x*x+y*y,0,'the moon centre removes all starlight, independent of its phase and clouds');
  assert(stars.object.material.fragmentShader.includes('edge*=smoothstep(1.0-width,1.0+width,limb)'));
  stars.dispose();bodies.dispose();
});
await test('eye-sized discs, distance and horizon refraction',()=>{
  assert.equal(discDiameterDeg('moon',60),2.2);
  assert.ok(Math.abs(discDiameterDeg('moon',0)-2.2*1.6)<1e-12);
  assert.equal(discDiameterDeg('sun',60),2);
  assert.ok(discDiameterDeg('moon',60,356500)>discDiameterDeg('moon',60,406700));
  const bodies=createBodies({moonMap:new THREE.Texture()});
  bodies.update({sunDir:[1,0,0],moonDir:[0,0,1],sunAltDeg:0,moonAltDeg:0,transmittance});
  const sun=bodies.object.getObjectByName('sky-sun'),moon=bodies.object.getObjectByName('sky-moon');
  assert.equal(sun.material.uniforms.flatten.value,.85);
  assert.ok(sun.material.uniforms.extinction.value.x>sun.material.uniforms.extinction.value.z,'red horizon');
  assert.ok(sun.material.uniforms.extinction.value.x<1,'dim horizon');
  assert.equal(moon.material.uniforms.flatten.value,.85);
  bodies.dispose();
});
await test('lunar surface normal and real sunlight give both quarters and full/new',()=>{
  { const b=createBodies({moonMap:new THREE.Texture()}),m=b.object.getObjectByName('sky-moon');
  b.update({sunDir:[0,-.5,.866],moonDir:[0,.5,.866],sunAltDeg:-30,moonAltDeg:30,transmittance:()=>[1,1,1]});const night=m.material.uniforms.strength.value;
  b.update({sunDir:[0,.7,.714],moonDir:[0,.5,.866],sunAltDeg:45,moonAltDeg:30,transmittance:()=>[1,1,1]});const day=m.material.uniforms.strength.value;
  assert.ok(Math.abs(night-1)<1e-9,'full moon strength at night');assert.ok(Math.abs(day-.15)<1e-6,'pale moon by day');
  assert.ok(/result=6\.0\*result\/\(vec3\(6\.0\)\+result\)/.test(m.material.fragmentShader),'moon disc peak is soft-capped');
  console.log('  ok the moon is pale by day and its disc peak is soft-capped'); }
const bodies=createBodies({moonMap:new THREE.Texture()}),moon=bodies.object.getObjectByName('sky-moon');
  for(const sunDir of [[1,0,0],[-1,0,0],[0,0,-1],[0,0,1],[.3,.7,-.2]]) {
    bodies.update({sunDir,moonDir:[0,0,1],moonPhase:.25,moonDistanceKm:384400,sunAltDeg:40,moonAltDeg:40,transmittance:()=>[1,1,1]});
    const u=moon.material.uniforms,light=u.lightDirection.value;
    const world=u.right.value.clone().multiplyScalar(light.x).addScaledVector(u.up.value,light.y).addScaledVector(u.direction.value,-light.z);
    assert.ok(world.dot(new THREE.Vector3(...sunDir).normalize())>.999,'lit hemisphere faces the real sun');
    if(sunDir[2]===-1) assert.ok(light.z>.999,'full faces observer');
    if(sunDir[2]===1) assert.ok(light.z<-.999,'new faces away');
  }
  assert.ok(moon.material.fragmentShader.includes('texture2D(moonMap'));
  assert.ok(moon.material.fragmentShader.includes('dot(normal,lightDirection)'));
  assert.ok(moon.material.fragmentShader.includes('0.025'),'earthshine');
  bodies.dispose();
});
await test('5080 magnitude-coloured quads, pole altitude and clock rotation',()=>{
  assert.equal(catalogue.stars.length,5080);
  // Polaris HR 424: J2000 RA 2h31m49s, Dec +89d15m51s; locate by coordinates.
  const polaris=catalogue.stars.find(([ra,dec])=>Math.abs(ra-.6624)<.002 && dec>1.557);
  assert.ok(polaris);
  for(const latitude of [0,40,75]) for(const lst of [0,1,4]) {
    const d=starDirection(polaris[0],polaris[1],lst,latitude*Math.PI/180);
    assert.ok(Math.abs(Math.asin(d[1])*180/Math.PI-latitude)<1);
  }
  const stars=createStars(catalogue);
  assert.ok(stars.object.isMesh);assert.equal(stars.object.geometry.attributes.position.count,5080*4);
  const u=stars.object.material.uniforms;
  stars.update({siderealTime:0,latitudeRad:.7,sunAltDeg:0,moonFraction:0,overcast:0});assert.equal(u.opacity.value,0);
  stars.update({siderealTime:1,latitudeRad:.7,sunAltDeg:-15,moonFraction:0,overcast:0});assert.equal(u.opacity.value,1);
  stars.update({siderealTime:2,latitudeRad:.7,sunAltDeg:-15,moonFraction:1,overcast:0});assert.ok(u.opacity.value<1);
  stars.update({sunAltDeg:-15,overcast:1});assert.equal(u.opacity.value,0);
  const colours=stars.object.geometry.attributes.starColor.array;
  assert.ok(Math.max(...colours)>Math.min(...colours));stars.dispose();
});
await test('time and weather retain objects, visibility, programs and finite uniforms',()=>{
  const bodies=createBodies({moonMap:new THREE.Texture()}),stars=createStars(catalogue);
  const meshes=[...bodies.object.children,stars.object];
  const keys=meshes.map(o=>[o.material.customProgramCacheKey(),o.material.version,o.visible]);
  for(const alt of [-90,-20,-12,-4,0,2,60,90]) for(const c of [0,.4,1]) {
    const dir=[Math.cos(alt*Math.PI/180),Math.sin(alt*Math.PI/180),0];
    bodies.update({sunDir:dir,moonDir:dir,sunAltDeg:alt,moonAltDeg:alt,overcast:c,transmittance});
    stars.update({siderealTime:alt,latitudeRad:Math.PI/2,sunAltDeg:alt,moonFraction:1,overcast:c});
    meshes.forEach((o,i)=>{
      assert.ok(o.isMesh&&!o.isPoints&&!o.isSprite);assert.equal(o.material.depthTest,true);assert.equal(o.material.depthWrite,false);
      assert.deepEqual([o.material.customProgramCacheKey(),o.material.version,o.visible],keys[i]);
      for(const {value} of Object.values(o.material.uniforms)) for(const n of value?.isVector3?value.toArray():typeof value==='number'?[value]:[]) assert.ok(Number.isFinite(n));
      assert.ok(o.material.vertexShader.includes('cameraPosition'),'capture camera centres itself');
    });
  }
  bodies.dispose();stars.dispose();
});
await test('vendored r187 program keys stay fixed across all clock/weather uniforms',()=>{
  const renderer=new Renderer();renderer.state={buffers:{depth:{getReversed:()=>false}}};
  const cache=WebGLPrograms(renderer,{get:t=>t},{has:()=>false},{precision:'highp',getMaxPrecision:()=> 'highp'},{},{numPlanes:0,numIntersection:0});
  const lights=Object.fromEntries(['sun','directional','point','spot','spotLightMap','rectArea','hemi','sunShadowMap','directionalShadowMap','pointShadowMap','spotShadowMap'].map(k=>[k,[]]));
  lights.numSpotLightShadowsWithMaps=0;lights.numLightProbes=0;
  const scene=new THREE.Scene(),bodies=createBodies(),stars=createStars(catalogue);
  const meshes=[...bodies.object.children,stars.object];scene.add(bodies.object,stars.object);
  const key=o=>cache.getProgramCacheKey(cache.getParameters(o.material,lights,[],scene,o,[]));
  const keys=meshes.map(key);
  for(const alt of [60,0,-6,-20])for(const overcast of [0,1]) {
    bodies.update({sunDir:[1,alt/90,0],moonDir:[0,1,1],overcast,transmittance});
    stars.update({siderealTime:alt,latitudeRad:.7,sunAltDeg:alt,overcast});
    meshes.forEach((o,i)=>assert.equal(key(o),keys[i]));
  }
  const texture=new THREE.Texture();bodies.setMap(texture);stars.setCatalogue({stars:catalogue.stars.slice(0,3)});
  meshes.forEach((o,i)=>assert.equal(key(o),keys[i],'asset arrivals keep keys'));
  bodies.dispose();stars.dispose();texture.dispose();
});
await test('cloudy background excludes live bodies while reflection and High keep their paths',async()=>{
  const {createCloudUniforms}=await import(file('static/twin/sky/clouds.js'));
  for(const screen of [false,true]) {
    const renderer=new Renderer(),draws=[];
    const clouds={screen,active:false,uniforms:createCloudUniforms()};
    renderer.render=function(scene){scene.updateMatrixWorld(true);if(scene.name==='twin-atmosphere')draws.push({
      texture:this.getRenderTarget().texture,face:this.getActiveCubeFace(),
      bodies:scene.children.slice(1).map(o=>o.visible),cloud:scene.children[0].material.uniforms.cloudViewEnabled.value,
      sun:scene.children[0].material.uniforms.sunDir.value.toArray()});};
    const sky=createSky(renderer,{tier:screen?'high':'low',clouds});
    assert.notEqual(sky.clearCube,sky.cube);const background=sky.clearCube;
    const check=()=>{
      const bg=draws.filter(d=>d.texture===background),env=draws.filter(d=>d.texture===sky.cube);
      assert.equal(bg.length,6);assert.equal(env.length,6);
      assert(bg.every(d=>d.bodies.every(v=>!v)&&d.cloud===(screen?0:1)));
      assert(env.every(d=>d.bodies.every(Boolean)&&d.cloud===1));
      assert.deepEqual(bg.map(d=>d.sun),env.map(d=>d.sun));draws.length=0;
    };
    check();sky.update({sunDir:[1,1,0],force:true});check();
    clouds.active=true;sky.update({sunDir:[0,1,1],force:true});
    for(let face=0;face<6;face++)sky.frame(face/60);
    check();
    for(let face=0;face<6;face++)sky.frame(5+face/60);
    if(!screen)check();else {assert.equal(draws.filter(d=>d.texture===background).length,0,'High clear capture remains unchanged');draws.length=0;}
    sky.setEnabled(false);if(!screen)assert.equal(sky.clearCube,sky.cube,'plain view retains its original background');
    sky.setEnabled(true);assert.equal(sky.clearCube,background);
    sky.dispose();
  }
});
await test('cube draws the same bodies/stars and refreshes on catalogue arrival',()=>{
  const renderer=new Renderer(),draws=[],render=renderer.render;
  renderer.render=function(s,c){draws.push(s);return render.call(this,s,c);};
  const sky=createSky(renderer,{tier:'low'}),env=sky.environment,cube=sky.cube;
  sky.setAssets({moonMap:new THREE.Texture(),catalogue});
  const scene=draws.find(s=>s.name==='twin-atmosphere');
  for(const name of ['sky-sun','sky-moon','sky-stars'])assert.ok(scene.getObjectByName(name),name+' in reflections');
  assert.ok(sky.object.getObjectByName('sky-sun'));assert.ok(sky.object.getObjectByName('sky-stars'));
  sky.update({sunDir:[0,-1,0],moonDir:[0,1,0],siderealTime:1,latitude:.7,force:true});
  assert.equal(sky.environment,env);assert.equal(sky.cube,cube);
  assert.equal(sky.update({sunDir:[0,-1,0],moonDir:[0,1,0],siderealTime:1,overcast:.04}),false);
  assert.equal(sky.object.getObjectByName('sky-sun').material.uniforms.strength.value,1,'cloud transmittance replaces the interim scalar disc dimmer');
  sky.setEnabled(false);
  sky.object.traverse(o=>{if(o.isMesh)assert.equal(o.material.uniforms.enabled.value,0);});
  sky.dispose();
});
await test('real mounted clock, north, lunar distance and Unlit reach the mesh uniforms',async()=>{
  const {mountTwin}=await import(file('static/twin/twin_view.js'));
  const {moonPosition,localSiderealTime}=await import(file('static/twin/sky/ephemeris.js'));
  const {modelDirection}=await import(file('static/twin/sky/look.js'));
  const host=new Element();host.className='editor-shell';
  const view=await mountTwin(host,{plan:input.plan,kit:{materials:{}},tier:'low',bake:false,
    site:{lat:40,lon:-75,front_bearing_deg:90,source:'home_location'}});
  try {
    view.setTime('now');view.setClock('2026-11-18T03:00:00Z');
    const moon=view.scene.getObjectByName('sky-moon'),sun=view.scene.getObjectByName('sky-sun'),stars=view.scene.getObjectByName('sky-stars');
    const lunar=moonPosition('2026-11-18T03:00:00Z',40,-75),u=moon.material.uniforms;
    modelDirection(lunar.azimuth,lunar.altitude,90).forEach((v,i)=>assert.ok(Math.abs(v-u.direction.value.toArray()[i])<1e-12));
    assert.ok(Math.abs(u.radius.value-Math.tan(discDiameterDeg('moon',lunar.altitude*180/Math.PI,lunar.distance)*Math.PI/360))<1e-12);
    assert.equal(stars.material.uniforms.siderealTime.value,localSiderealTime('2026-11-18T03:00:00Z',-75));
    assert.equal(stars.material.uniforms.latitudeRad.value,40*Math.PI/180);
    assert.equal(stars.material.uniforms.bearing.value,Math.PI/2);
    const version=sun.material.version;view.setUnlit(true);
    for(const o of [sun,moon,stars]){assert.equal(o.visible,true);assert.equal(o.material.uniforms.enabled.value,0);}
    view.setUnlit(false);assert.equal(sun.material.uniforms.enabled.value,1);assert.equal(sun.material.version,version);
  } finally {view.dispose();}
});
await test('asset loading succeeds once, degrades separately and releases late textures',async()=>{
  const oldLoad=THREE.TextureLoader.prototype.loadAsync,oldFetch=globalThis.fetch;
  const urls=[];let delivered,loads=0,changed=0;
  try {
    THREE.TextureLoader.prototype.loadAsync=async url=>{urls.push(url);loads++;return delivered=new THREE.Texture();};
    globalThis.fetch=async url=>{urls.push(url);return {ok:true,json:async()=>catalogue};};
    const sky=createSky(new Renderer()),promise=sky.loadAssets(()=>changed++);
    assert.equal(sky.loadAssets(),promise);await promise;
    assert.equal(loads,1);assert.equal(changed,2);
    assert.equal(delivered.colorSpace,THREE.SRGBColorSpace);
    assert.equal(sky.object.getObjectByName('sky-moon').material.uniforms.moonMap.value,delivered);
    assert.equal(sky.object.getObjectByName('sky-stars').geometry.attributes.position.count,5080*4);
    for(const url of urls) assert.ok(url.startsWith(file('static/twin/sky/assets/')),'relative module URL retains ingress directory');
    let releases=0;delivered.addEventListener('dispose',()=>releases++);sky.dispose();sky.dispose();assert.equal(releases,1);
    THREE.TextureLoader.prototype.loadAsync=async()=>{throw Error('offline');};
    const partial=createSky(new Renderer());const result=await partial.loadAssets();
    assert.equal(result[0].status,'rejected');assert.equal(result[1].status,'fulfilled');
    assert.equal(partial.object.getObjectByName('sky-stars').geometry.attributes.position.count,5080*4);partial.dispose();
    THREE.TextureLoader.prototype.loadAsync=async()=>new THREE.Texture();
    globalThis.fetch=async()=>({ok:false,status:404});
    const missingStars=createSky(new Renderer()),missingResult=await missingStars.loadAssets();
    assert.equal(missingResult[0].status,'fulfilled');assert.equal(missingResult[1].status,'rejected');
    assert.equal(missingStars.object.getObjectByName('sky-stars').geometry.attributes.position.count,0);missingStars.dispose();
    let finishMoon;
    THREE.TextureLoader.prototype.loadAsync=()=>new Promise(resolve=>finishMoon=resolve);
    const late=createSky(new Renderer()),pending=late.loadAssets();late.dispose();
    const texture=new THREE.Texture();let lateReleased=0;texture.addEventListener('dispose',()=>lateReleased++);finishMoon(texture);
    await pending;assert.equal(lateReleased,1);
  } finally {THREE.TextureLoader.prototype.loadAsync=oldLoad;globalThis.fetch=oldFetch;}
});
finish();
"""

if __name__ == '__main__':
    plan = json.loads((ROOT / 'tests/fixtures/twin_poolhouse.plan.json').read_text(encoding='utf-8'))
    code, out = run_node(DRIVER, {'root': ROOT.as_posix(), 'plan': plan})
    print(out)
    sys.exit(code or 0)
