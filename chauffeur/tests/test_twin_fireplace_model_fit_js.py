"""Opening-fitted firebox models: copy-facing, oriented fit and fire anchors."""
import os
from pathlib import Path
import sys
import tempfile

import twin_live_node_rig as rig

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DRIVER = r"""
const {porchFireplace,porchFireplaceFrame}=await import(file('static/twin/porch_fireplaces.js'));
const {fireplaceModelPlacement,fireplaceOpeningBase,porchFireplaceEffectFixtures}=await import(file('static/twin/effects/fireplace_fixtures.js'));
const {modelFirePoints,lotToWorld}=await import(file('static/twin/model_anchors.js'));
const {buildingBase}=await import(file('static/twin/twin_ground.js'));
const close=(a,b,label)=>assert.ok(Math.abs(a-b)<1e-6,`${label}: ${a} != ${b}`);
const direction=v=>new THREE.Vector3(v[0],0,-v[1]);
const up=new THREE.Vector3(0,1,0);
const failures=[];
let passed=0;
const check=(label,fn)=>{
 try{fn();passed++;}catch(e){failures.push(`${label}: ${e.message}`);}
};
function context(rotation=0,placement='inset'){
 const plan=structuredClone(config.plan),b=plan.buildings.find(b=>b.id==='synth-house');
 b.rotation=rotation;b.position=[13,-9];b.base=2;
 const porch=b.porches.find(p=>p.id==='front-porch'),fp=porch.fireplaces[0];
 fp.model='test-insert';fp.placement=placement;
 const room=b.rooms.find(r=>r.id===porch.id),parsed=porchFireplace(fp);
 const floor=(porch.floor??b.levels.find(l=>l.id===room.level).elevation)+(room.floor_offset_ft||0);
 return {plan,b,porch,fp,floor,parsed,base:buildingBase(plan,b),frame:porchFireplaceFrame(b,room,fp)};
}
const frontModel=(turn,mount=false)=>({size:[.4,.8,1],fix:{turn},anchors:[
 {id:'logs',kind:'effect',effect:'fire',at:[.18,.15,-.4],to:[.18,.15,.4]},
 ...(mount?[{id:'back',kind:'mount',at:[-.2,.4,0],dir:[-1,0,0]}]:[]),
]});
function copySize(model){
 const s=model.fix?.height_m?model.fix.height_m/model.size[1]:1;
 const swap=[90,270].includes(model.fix?.turn);
 return [model.size[swap?2:0]*s,model.size[1]*s,model.size[swap?0:2]*s];
}
function place(c,model,options={}){
 const placed=fireplaceModelPlacement(c.b,c.base,c.floor,c.frame,c.parsed,model,options);
 assert.ok(placed,'valid model places');
 return placed;
}
function opening(c,options={}){
 const bottom=fireplaceOpeningBase(c.floor,c.parsed),f=c.frame;
 const height=options.fbHeightFt??Math.max(0,Math.min(c.floor+c.parsed.surround_ft,bottom+f.firebox.height_ft)-bottom);
 return {bottom,width:f.firebox.width_ft,height,depth:f.firebox.depth_ft,
  face:lotToWorld([...f.face,bottom]).divideScalar(FT),
  axes:[direction(f.axis),up,direction(f.inward)]};
}
function boxCorners(model,placed){
 const size=copySize(model),points=[];
 for(const x of [-size[0]/2,size[0]/2])for(const y of [0,size[1]])for(const z of [-size[2]/2,size[2]/2]){
  points.push(new THREE.Vector3(x,y,z).multiply(new THREE.Vector3(...placed.feetScale))
   .applyQuaternion(placed.local.quaternion).add(placed.feetPosition));
 }
 return points;
}
function assertBox(c,model,placed,options={}){
 const o=opening(c,options),points=boxCorners(model,placed);
 const ranges=o.axes.map(axis=>{
  const p=points.map(v=>v.clone().sub(o.face).dot(axis));return [Math.min(...p),Math.max(...p)];
 });
 close(ranges[0][0],-o.width/2,'opening left');close(ranges[0][1],o.width/2,'opening right');
 close(ranges[1][0],0,'opening bottom');close(ranges[1][1],o.height,'opening top');
 close(ranges[2][0],-o.depth,'back plane');
 assert.ok(ranges[2][1]<=1e-6,'front stays inside opening depth');
 assert.ok(ranges[2][1]-ranges[2][0]>0,'nonzero depth');
 for(let i=0;i<3;i++)close(placed.local.scale[i],placed.feetScale[i]*FT,'unitless scale');
 assert.ok(placed.local.position.clone().divideScalar(FT).distanceTo(placed.feetPosition)<1e-7);
}
function assertFire(c,model,placed,options={}){
 const o=opening(c,options),buildingQ=new THREE.Quaternion().setFromAxisAngle(up,c.b.rotation*Math.PI/180);
 const origin=lotToWorld([...c.b.position,c.base]);
 const rows=modelFirePoints(model,placed.world);assert.equal(rows.length,1);
 for(const row of rows)for(const p of [row.from,row.to]){
  const local=p.clone().sub(origin).applyQuaternion(buildingQ.clone().invert()).divideScalar(FT).sub(o.face);
  const [w,h,d]=o.axes.map(axis=>local.dot(axis));
  assert.ok(Math.abs(w)<=o.width/2+1e-6,`fire width ${w}`);
  assert.ok(h>=-1e-6&&h<=o.height+1e-6,`fire height ${h}`);
  assert.ok(d>=-o.depth-1e-6&&d<=1e-6,`fire depth ${d}`);
 }
}
function assertFixtures(c,model,placed){
 const kit={manifest:{'test-insert':model}};
 const fallback=porchFireplaceEffectFixtures(c.plan,{kit});
 const loaded=porchFireplaceEffectFixtures(c.plan,{modelFrames:new Map([
  [`${c.b.id}:${c.fp.id}`,{frame:model,transform:placed.world}],
 ])});
 assert.equal(fallback.length,1);assert.deepEqual(fallback,loaded,'loaded and metadata fire paths agree');
}

for(const rotation of [0,37,90])for(const placement of ['inset','bump_out']){
 const c=context(rotation,placement);
 for(const mounted of [false,true])for(const turn of [0,90,180,270]){
  const model=frontModel(turn,mounted),label=`house ${rotation} ${placement}, mount ${mounted}, turn ${turn}`;
  const placed=place(c,model);
  check(`${label} facing`,()=>{
   // Without a mount the COPY's +Z is its front; explicit mounts retain the author's +X front.
   const front=mounted?new THREE.Vector3(1,0,0).applyAxisAngle(up,turn*Math.PI/180):new THREE.Vector3(0,0,1);
   close(front.applyQuaternion(placed.local.quaternion).dot(direction(c.frame.inward)),1,'front faces porch');
  });
  check(`${label} box`,()=>assertBox(c,model,placed));
  check(`${label} fire`,()=>{assertFire(c,model,placed);assertFixtures(c,model,placed);});
  // The loaded-copy path supplies measured bounds, including library size fixes and clipped height.
  const fixed={...model,fix:{turn,height_m:1.6}};
  const options={copySizeMeters:copySize(fixed),fbHeightFt:opening(c).height*.7};
  check(`${label} measured copy`,()=>{
   const loaded=place(c,fixed,options);assertBox(c,fixed,loaded,options);
   assertFire(c,fixed,loaded,options);
  });
 }
}
check('copy height can map to opening depth',()=>{
 const c=context(),model={size:[.4,.8,1],anchors:[{id:'bottom',kind:'mount',at:[0,0,0],dir:[0,-1,0]}]};
 assertBox(c,model,place(c,model));
});
check('opening axes can be diagonal in building coordinates',()=>{
 const c=context(),angle=37*Math.PI/180,rotate=([x,y])=>[x*Math.cos(angle)-y*Math.sin(angle),x*Math.sin(angle)+y*Math.cos(angle)];
 c.frame={...c.frame,...Object.fromEntries(['face','axis','out','inward'].map(key=>[key,rotate(c.frame[key])]))};
 const model=frontModel(0,true),placed=place(c,model);
 assertBox(c,model,placed);assertFire(c,model,placed);
});
check('library turn changes authored orientation',()=>{
 const c=context(),total=turn=>place(c,frontModel(turn)).local.quaternion.clone()
  .multiply(new THREE.Quaternion().setFromAxisAngle(up,turn*Math.PI/180));
 assert.ok(total(0).angleTo(total(90))>1,'placement no longer cancels the library turn');
});
check('turn-0 +Z model retains analytic legacy placement',()=>{
 const c=context(),model={size:[1,.8,.4]},o=opening(c),placed=place(c,model);
 const scales=[o.width,o.height/.8,Math.min(o.width,o.height/.8,o.depth/.4)];
 scales.forEach((s,i)=>close(placed.feetScale[i],s,'legacy scale'));
 const q=new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0,0,-1),direction(c.frame.inward).negate());
 close(placed.local.quaternion.angleTo(q),0,'legacy quaternion');
 const back=lotToWorld([c.frame.face[0]+c.frame.out[0]*o.depth,c.frame.face[1]+c.frame.out[1]*o.depth,o.bottom+o.height/2]);
 const expected=back.sub(new THREE.Vector3(0,.4,-.2).multiply(new THREE.Vector3(...scales.map(s=>s*FT))).applyQuaternion(q));
 assert.ok(placed.local.position.distanceTo(expected)<1e-7,'legacy position');
 assertBox(c,model,placed);
});
console.log(`${passed} checks passed; ${failures.length} failed`);
for(const failure of failures)console.error(failure);
assert.equal(failures.length,0,'fireplace model fit regressions');
"""

if __name__ == '__main__':
    os.environ.pop('HA_BASE_URL', None)
    with tempfile.TemporaryDirectory(prefix='chauffeur_fireplace_fit_') as scratch:
        os.environ['CHAUFFEUR_DATA_DIR'] = scratch
        from tools.demo_seed import fire_lookdev_demo_model
        from services.twin_model_bridge import flatten
        plan = flatten(fire_lookdev_demo_model())
        sys.exit(rig.run(DRIVER, {'plan': plan}))
