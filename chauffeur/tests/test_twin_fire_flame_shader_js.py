"""Build production wood, gas and effect flames with real Three.js in Node.

CPU/material contracts only; the manager owns GPU compile/cost and look checks.
The shared Node rig writes its scratch files under TEMP.
"""
import sys

from twin_live_node_rig import run

DRIVER = r"""
const {fireFlameMaterial,buildFirePit,firePitLayout}=await import(file('static/twin/fire_pits.js'));
const {buildFire}=await import(file('static/twin/effects/fire.js'));
const {firePhase,FIRE_FLICKER_GLSL}=await import(file('static/twin/effects/fire_flicker.js'));
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-5,`${a} != ${b}`);
const materials=[];
for(const fuel of ['wood','gas']){
 const group=new THREE.Group(),id='pit:'+fuel;
 const pit=buildFirePit(group,{id:'authored',at:[0,0],radius:2,fuel,entity:'switch.fire'},0,{
  id,mat:()=>new THREE.MeshStandardMaterial(),
  plain:(name,color,extra={})=>extra.fireShader?fireFlameMaterial():new THREE.MeshStandardMaterial({color})});
 materials.push(pit.flame.material);
 near(pit.flame.material.uniforms.firePhase.value,firePhase(id));
 const flames=group.children.filter(m=>m.userData.fireFlame);
 assert.equal(flames.length,fuel==='wood'?2:1,'unchanged flame draw count');
 if(fuel==='wood'){
  assert.notEqual(flames[0].geometry.attributes.fireData.getX(0),flames[1].geometry.attributes.fireData.getX(0));
  const radius=firePitLayout({at:[0,0],radius:2}).radius;
  for(const flame of flames){
   const g=flame.geometry;g.computeBoundingBox();
   near(g.boundingBox.max.y,Math.min(3.0,radius*2.4));
   near(g.boundingBox.max.x-g.boundingBox.min.x,radius*1.5);
   assert.equal(g.attributes.fireData.getY(0),-1,'wood has an explicit shared-shader kind');
  }
 }
 else{
  const kinds=new Set(pit.flame.geometry.attributes.fireData.array.filter((_,i)=>i%3===1));
  assert.deepEqual([...kinds].sort(),[0,1,2],'gas retains tongues, burner strip and floor glow');
 }
}
// Also cover the radius-dependent branch below the three-foot cap.
{
 const authored={at:[0,0],radius:.9,fuel:'wood',entity:'switch.fire'},group=new THREE.Group();
 const pit=buildFirePit(group,authored,0,{id:'small',mat:()=>new THREE.MeshStandardMaterial(),
  plain:(name,color,extra={})=>extra.fireShader?fireFlameMaterial():new THREE.MeshStandardMaterial({color})});
 const radius=firePitLayout(authored).radius,g=pit.flame.geometry;g.computeBoundingBox();
 near(g.boundingBox.max.y,Math.min(3.0,radius*2.4));
 near(g.boundingBox.max.x-g.boundingBox.min.x,radius*1.5);
}
for(const fixture of [{id:'point'}, {id:'row',path:[[0,0,2],[4,0,3],[4,4,4]]},
 {id:'reversed',path:[[4,4,4],[4,0,3],[0,0,2]]}, {id:'duplicates',path:[[0,0,0],[0,0,0],[4,0,0]]}]){
 const fire=buildFire(fixture),meshes=fire.group.children;
 assert.equal(meshes.length,2,'ember bed adds no draw');
 const ids=meshes.map(m=>m.geometry.uuid);
 let emberCount=0;const phases=new Set();
 for(const mesh of meshes){
  const g=mesh.geometry,d=g.attributes.fireData,a=g.attributes.effectAnchor,p=g.attributes.position;
  materials.push(mesh.material);near(mesh.material.uniforms.firePhase.value,firePhase(fixture.id));
  for(let i=0;i<d.count;i++){
   if(d.getY(i)===3){emberCount++;near(p.getY(i)-a.getY(i),g.attributes.uv.getY(i));}
   else {
    phases.add(d.getX(i));
    // Whole-strip progress is continuous across cards, corners and slopes;
    // it is independent of tongue phase and height (not each card's UV).
    if(fixture.path){
     let travelled=0,expected;
     const lengths=fixture.path.slice(1).map((b,j)=>Math.hypot(...b.map((v,k)=>v-fixture.path[j][k])));
     const total=lengths.reduce((s,v)=>s+v,0);
     for(let j=0;j<lengths.length;j++){
      const start=fixture.path[j],end=fixture.path[j+1],dx=end[0]-start[0],dy=end[1]-start[1],horizontal=dx*dx+dy*dy;
      if(!horizontal){
       if(lengths[j]===0&&Math.hypot(a.getX(i)-start[0],-a.getZ(i)-start[1],a.getY(i)-start[2])<1e-5){expected=travelled/total;break;}
       travelled+=lengths[j];continue;
      }
      const t=((a.getX(i)-start[0])*dx+(-a.getZ(i)-start[1])*dy)/horizontal;
      if(t>=0&&t<=1&&Math.abs(a.getY(i)-start[2]-t*(end[2]-start[2]))<1e-5&&
       Math.hypot(a.getX(i)-start[0]-t*dx,-a.getZ(i)-start[1]-t*dy)<1e-5){
       expected=(travelled+((p.getX(i)-start[0])*dx+(-p.getZ(i)-start[1])*dy)/horizontal*lengths[j])/total;break;
      }
      travelled+=lengths[j];
     }
     near(d.getZ(i),expected);
    }else near(d.getZ(i),g.attributes.uv.getX(i));
   }
  }
 }
 assert.ok(emberCount>=4);assert.ok(phases.size>=2);
 for(const size of [.5,1,5]){
  fire.pose(size);
  for(const mesh of meshes){
   near(mesh.scale.y,size);near(mesh.material.uniforms.height.value,size);near(mesh.material.uniforms.width.value,.5+size*.5);
   const a=mesh.geometry.attributes.effectAnchor,p=mesh.geometry.attributes.position;
   // Execute the shared vertex support transform: a sloped support never scales.
   for(let i=0;i<p.count;i++)near((p.getY(i)-a.getY(i)*(1-1/size))*mesh.scale.y,
     a.getY(i)+(p.getY(i)-a.getY(i))*size);
  }
 }
 assert.deepEqual(meshes.map(m=>m.geometry.uuid),ids);
}
for(const m of materials){
 assert.ok(m.fragmentShader.includes(FIRE_FLICKER_GLSL));
 assert.match(m.fragmentShader,/fireFlicker\(time,firePhase\)/);
 assert.doesNotMatch(m.fragmentShader,/\bsampler\w*\b/);
 for(const key of ['firePhase','time','height','width','opacity','fireNight'])assert.ok(m.uniforms[key]);
 assert.equal(m.blending,THREE.AdditiveBlending);assert.equal(m.toneMapped,false);assert.equal(m.depthWrite,false);
 m.onBeforeRender({toneMappingExposure:1});near(m.uniforms.fireNight.value,0);
 m.onBeforeRender({toneMappingExposure:1.2});near(m.uniforms.fireNight.value,1);
 m.onBeforeRender({toneMappingExposure:1});near(m.uniforms.fireNight.value,0);
 assert.match(m.vertexShader,/normalMatrix\*normal/);
 assert.ok(m.fragmentShader.trim().split('\n').length<=106,'fragment source at most 2x 53-line proxy');
}
const shader=materials[0].fragmentShader;
assert.match(shader,/WOOD_BODY=1.25/);
assert.match(shader,/WOOD_ALPHA_FLOOR=\.9/);
assert.match(shader,/WOOD_TONGUES=4\./);
assert.match(shader,/WOOD_SPLIT_Y=vec2\(\.45,\.55\)/);
assert.doesNotMatch(shader,/WOOD_CORE_RADII|ellipse/,'wood heat is inside the body, not a separate ellipse');
assert.match(shader,/mask=min\(1\.,mask\*WOOD_BODY\*/);
assert.match(shader,/smoothstep\(WOOD_SPLIT_Y.x,WOOD_SPLIT_Y.y,y\)/,'lower 45% wood body stays solid');
assert.match(shader,/mask\*=\(wood\?1\.:smoothstep/,'wood starts at y=0 without a lifted alpha edge');
const bottomCap=shader.match(/if\(gas<\.5&&!wood\)temp=([^;]+);/)[1];
const effectBaseTemp=new Function('temp','y','smoothstep','mix','const min=Math.min,RAMP_YELLOW=.72;return '+bottomCap+';');
const strip=shader.match(/\}else\{\s*(float band=[^}]+)\}/)[1];
assert.match(strip,/STRIP_CORE_Y/);
assert.match(strip,/core=band\*/);
assert.match(strip,/noise21\(vSupport\.xz/,'joined support coordinate, not a card phase');
assert.match(strip,/smoothstep\(0\.,STRIP_END_FADE,vFire.z\)\*\(1\.-smoothstep\(1\.-STRIP_END_FADE,1\.,vFire.z\)\)/);
assert.doesNotMatch(strip.replaceAll('vFire.z','stripProgress'),/(?<!\.)\bx\b|\b(?:phase|vUv|vFire)\b|abs\s*\(/,'strip core has no per-card radial mask');
assert.match(shader,/mix\(baseColor,mix\(RAMP_HOT,RAMP_CORE,wood\?core:0\.\),core\)/,'only wood retains the direct white-core blend');
assert.doesNotMatch(strip,/vec3\(1\.?\)/,'no pure white constant in the band');
assert.doesNotMatch(shader,/vec3\(1\.?\)/,'no pure white colour shortcut after the band');
assert.match(materials[0].vertexShader,/vSupport=p/);
// Execute production scalar GLSL, with a supplied noise sample. This checks
// profiles and bloom response without starting a browser or claiming GPU proof.
const smoothstep=(a,b,x)=>{const t=Math.max(0,Math.min(1,(x-a)/(b-a)));return t*t*(3-2*t);};
const mix=(a,b,t)=>a+(b-a)*t,clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
near(effectBaseTemp(1,0,smoothstep,mix),.68);
assert.ok(effectBaseTemp(1,.01,smoothstep,mix)<.72,'lowest effect rows stay body/yellow coloured');
const scalar=source=>source.replace(/\bfloat\b/g,'let');
const pair=name=>Object.fromEntries(['x','y'].map((key,i)=>[key,Number(shader.match(new RegExp(name+'=vec2\\(([^)]+)\\)'))[1].split(',')[i])]));
const stripProfile=new Function('y','vFire','noise','alongNoise','smoothstep','STRIP_CORE_Y','STRIP_END_FADE',
 'let core;'+scalar(strip).replace(/noise21\(vSupport.xz\*\.75\+vec2\(0\.,time\*\.3\)\)/,'noise')
 .replace(/noise21\(vec2\(vFire.z\*18\.,time\*\.18\)\)/,'alongNoise')+';return core;');
const band=(y,along,noise=1,alongNoise=1)=>stripProfile(y,{z:along},noise,alongNoise,smoothstep,pair('STRIP_CORE_Y'),.05);
near(band(.08,.5),.5);
assert.ok(band(.025,.5)<.2,'bottom band fades in without a floor line');
assert.ok(band(.05,.5)<band(.08,.5),'band peaks above the floor');near(band(0,.5),0);near(band(.22,.5),0);
near(band(.08,0),0);near(band(.08,1),0);near(band(.08,.025),.25);near(band(.08,.975),.25);
assert.ok(band(.16,.5)>0&&band(.16,.5)<band(.10,.5),'soft upper band fades into the body');
near(band(.08,.5,.4),0);assert.ok(band(.08,.5,.6)<1,'cooler patches stay below peak');
near(band(.08,.5,1,.5),0,'along-strip noise makes full gaps even with maximum support heat');
for(let y=.03;y<=.120001;y+=.001)for(let n=0;n<=1.00001;n+=.05){
 const raw=clamp(1-y*.9+(n-.5)*.35,0,1);
 assert.ok(effectBaseTemp(raw,y,smoothstep,mix)<=.720001,'entire effect hot band capped at RAMP_YELLOW');
}
// Sample the actual along-strip noise domain at several times, rather than
// merely assigning low noise everywhere. Same value-noise math as the shader.
const fract=x=>x-Math.floor(x);
const hash21=([x,y])=>{
 let q=[x,y,x].map(v=>fract(v*.1031));
 const d=q[0]*(q[1]+33.33)+q[1]*(q[2]+33.33)+q[2]*(q[0]+33.33);
 q=q.map(v=>v+d);return fract((q[0]+q[1])*q[2]);
};
const noise21=([x,y])=>{
 const i=[Math.floor(x),Math.floor(y)],f=[fract(x),fract(y)].map(v=>v*v*(3-2*v));
 return mix(mix(hash21(i),hash21([i[0]+1,i[1]]),f[0]),
  mix(hash21([i[0],i[1]+1]),hash21([i[0]+1,i[1]+1]),f[0]),f[1]);
};
const alongDomain=new Function('vFire','time','return ['+strip.match(/noise21\(vec2\(([^)]+)\)\)/)[1]+'];');
for(const time of [0,2,7,15]){
 let gaps=0,spots=0;
 for(let z=.05;z<.95;z+=.005){
  const c=band(.08,z,1,noise21(alongDomain({z},time)));
  if(c===0)gaps++;if(c>.2)spots++;
 }
 assert.ok(gaps>20&&spots>5,`patches and gaps along the fire at time ${time}: ${spots}/${gaps}`);
}
const woodProfile=shader.match(/if\(wood\)\{([^}]+)\}/)[1];
const woodMask=new Function('y','body','vUv','warp','n','smoothstep','mix',
 'const sin=Math.sin,pow=Math.pow,min=Math.min,WOOD_TONGUES=4,WOOD_BODY=1.25,WOOD_ALPHA_FLOOR=.9,WOOD_SPLIT_Y={x:.45,y:.55};let mask;'+scalar(woodProfile)+';return mask;');
for(const y of [0,.1,.3,.45])for(const u of [.1,.3,.5,.7,.9])for(const n of [0,.5,1])
 near(woodMask(y,1,{x:u},n,n,smoothstep,mix),1);
const woodHeat=shader.match(/else if\(wood\)\{([^}]+)\}/)[1];
const heat=new Function('y','x','n','smoothstep','clamp',
 'const pow=Math.pow,max=Math.max,min=Math.min,abs=Math.abs,mix=(a,b,t)=>a+(b-a)*t,WOOD_CORE_HEIGHT=.45,RAMP_YELLOW=.72;let core,temp;'+scalar(woodHeat)+';return {core,temp};');
near(heat(0,0,1,smoothstep,clamp).core,0);
near(heat(.08,0,1,smoothstep,clamp).core,0);
assert.ok(heat(.16,0,1,smoothstep,clamp).core>0,'wood core starts above the logs');
for(let y=0;y<=.1;y+=.005)for(let n=0;n<=1;n+=.05)
 assert.ok(heat(y,0,n,smoothstep,clamp).temp<=.720001,'base heat capped at yellow');
near(heat(.45,0,1,smoothstep,clamp).core,0);near(heat(0,.32,1,smoothstep,clamp).core,0);
near(heat(0,0,.5,smoothstep,clamp).core,0);
assert.ok(heat(.1,0,.8,smoothstep,clamp).temp>heat(.1,0,.5,smoothstep,clamp).temp,'heat raises body temperature');
// Execute the height branch from the production shader: supports stay pinned,
// heights vary by phase, and each peak breathes by exactly +/-15%.
const heightBranch=materials[0].vertexShader.match(/if\(gas<\.5&&fireData.y>-.5&&fireData.y<\.5\)\{([^}]+)\}/)[1];
const progressAssignment=heightBranch.match(/vFire.z=[^;]+;/)[0];
const poseProgress=new Function('stripCenter','fireData','width','let vFire={};'+progressAssignment+';return vFire.z;');
near(poseProgress(.25,{z:.3},3),.4);near(poseProgress(.75,{z:.7},3),.6);
near(poseProgress(.5,{z:.5},3),.5);
const tongueHeight=new Function('time','fireData','effectAnchor','p',
 'const fract=x=>x-Math.floor(x),sin=Math.sin,vFire={},stripCenter=0,width=1;'+heightBranch.replace(/\bfloat\b/g,'let')+';return p.y;');
const peaks=[];
for(const phase of [0,2.39996,4.79992,7.19988]){
 const h=Math.sin(phase*127.1+31.7)*43758.5453;
 const scale=.7+.5*(h-Math.floor(h)),anchor={y:3},data={x:phase};
 near(tongueHeight(0,data,anchor,{y:3}),3);
 near(tongueHeight((Math.PI/2-phase)/1.7,data,anchor,{y:4})-3,scale*1.15);
 near(tongueHeight((-Math.PI/2-phase)/1.7,data,anchor,{y:4})-3,scale*.85);
 peaks.push(tongueHeight(0,data,anchor,{y:4}));
}
assert.ok(Math.max(...peaks)-Math.min(...peaks)>.1,'tongue peaks differ');
const constant=name=>Number(shader.match(new RegExp('\\b'+name+'=([0-9.]+)'))[1]);
const core=shader.match(/RAMP_CORE=vec3\(([^)]+)\)/)[1].split(',').map(Number);
const luminance=core.reduce((s,v,i)=>s+v*[.299,.587,.114][i],0);
const nightRatio=luminance*constant('CORE_PEAK')*1.1/(1.6/1.2);
assert.ok(nightRatio>=2.5&&nightRatio<=3,`peak core / night bloom threshold = ${nightRatio}`);
assert.ok(luminance*constant('CORE_DAY')*1.1<1.6,'day core stays below bloom');
assert.ok(luminance*constant('BODY_BRIGHTNESS')*1.1<1.6/1.2,'body stays below night bloom');
const ramp=name=>shader.match(new RegExp(name+'=vec3\\(([^)]+)\\)'))[1].split(',').map(Number);
const colorMix=(a,b,t)=>Array.isArray(a)?a.map((v,i)=>mix(v,b[i],t)):mix(a,b,t);
const colorBody=shader.match(/vec3 blackbody\(float t\)\{([^}]+)\}/)[1].replace(/\bvec3\b/g,'let');
const blackbody=new Function('t','mix','smoothstep','RAMP_RED','RAMP_BODY','RAMP_HOT','RAMP_CORE',
 'const RAMP_ORANGE=.35,RAMP_YELLOW=.72,RAMP_WHITE=.94;'+colorBody);
const bodyColor=t=>blackbody(t,colorMix,smoothstep,...['RAMP_RED','RAMP_BODY','RAMP_HOT','RAMP_CORE'].map(ramp));
const colorSource=shader.match(/vec3 baseColor=blackbody\(temp\);([\s\S]+?)if\(gas>\.5\)color=/)[0].split('if(gas>.5)')[0];
const flameColor=new Function('temp','core','fireNight','wood','blackbody','mix','scale','RAMP_HOT','RAMP_CORE',
 'const gas=0,BODY_BRIGHTNESS=.85,CORE_DAY=1.05,CORE_PEAK=3.8;'+colorSource.replace(/\bvec3\b/g,'let')
 .replace(/baseColor\*mix\(([^;]+)\);/,'scale(baseColor,mix($1));')+'return color;');
const luma=rgb=>rgb.reduce((s,v,i)=>s+v*[.299,.587,.114][i],0);
const brightness=c=>luma(flameColor(.72,c,1,false,bodyColor,colorMix,(rgb,s)=>rgb.map(v=>v*s),ramp('RAMP_HOT'),ramp('RAMP_CORE')))*1.1;
let bandAverage=0,peakSamples=0;
for(let i=0;i<1000;i++){
 if(band(.08,.5,i/999)>.45)peakSamples++;
 for(let j=0;j<50;j++)bandAverage+=brightness(band(.22*j/49,.5,i/999))/50000;
}
assert.ok(peakSamples/1000>.25&&peakSamples/1000<.4,'only about a third of noise range reaches the hot peak');
assert.ok(bandAverage<1.6/1.2,`band average ${bandAverage} stays below night bloom even at peak flicker`);
assert.ok(brightness(band(.08,.5,.4))<1.6/1.2&&brightness(band(.08,.5))>1.6/1.2,'only hot patches bloom');
// Every effect colour/brightness component only decreases from the old path,
// including the fireplace; wood evaluates the same blend as before.
for(const wood of [false,true])for(const night of [0,.5,1])for(let c=0;c<=1;c+=.05){
 const args=[bodyColor,colorMix,(rgb,s)=>rgb.map(v=>v*s),ramp('RAMP_HOT'),ramp('RAMP_CORE')];
 const before=colorMix(bodyColor(.8),colorMix(ramp('RAMP_HOT'),ramp('RAMP_CORE'),c),c)
  .map(v=>v*mix(.85,mix(1.05,3.8,night),c));
 const after=flameColor(wood?.8:.72,wood?c:c*.5,night,wood,...args);
 after.forEach((v,i)=>wood?near(v,before[i]):assert.ok(v<=before[i]+1e-6,'fireplace never brighter'));
}
let hotArea=0,totalArea=0;
for(let y=0;y<1;y+=.01)for(let x=-.5;x<.5;x+=.01){
 if(heat(y,x,1,smoothstep,clamp).core>.9)hotArea++;totalArea++;
}
assert.ok(hotArea/totalArea<.02,'even with maximum noise wood peak heat covers a small area');
assert.doesNotMatch(readFileSync(new URL(file('static/twin/effects/fire.js')),'utf8'),/\.replace\s*\(/);
console.log('PASS wood/gas/effect builds, shared flicker, phase, zero samplers, two effect draws, ember supports, pose, exposure, source budget');
console.log(`Shader source lines: vertex ${materials[0].vertexShader.trim().split('\n').length}, fragment ${materials[0].fragmentShader.trim().split('\n').length}`);
"""


if __name__ == '__main__':
    sys.exit(run(DRIVER))
