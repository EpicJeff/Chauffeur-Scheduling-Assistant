"""Demo fireplace light: opening-plane falloff, real rig and shared bake source."""
import json
import os
from pathlib import Path
import sys
import tempfile

import twin_live_node_rig as rig

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DRIVER = r"""
const {buildTwin}=await import(file('static/twin/twin_generator.js'));
const {porchFireplace,porchFireplaceFrame,builtInFireRow}=await import(file('static/twin/porch_fireplaces.js'));
const {porchFireplaceEffectFixtures,fireplaceModelPlacement}=await import(file('static/twin/effects/fireplace_fixtures.js'));
const {fireEffectEmitters,resolveEmitters,emitterSignature}=await import(file('static/twin/live/emitters.js'));
const {mountModes}=await import(file('static/twin/live/modes.js'));
const {bakeLights}=await import(file('static/twin/bake/runtime.js'));
const {emitterSamples,reachWindow}=await import(file('static/twin/bake/fixture_terms.js'));
const {buildingBase}=await import(file('static/twin/twin_ground.js'));
const close=(a,b)=>assert.ok(Math.abs(a-b)<1e-7,`${a} != ${b}`);
const world=p=>new THREE.Vector3(p[0]*FT,p[2]*FT,-p[1]*FT);
const plan=config.plan,b=plan.buildings.find(b=>b.id==='synth-house');
const po=b.porches.find(p=>p.id==='front-porch'),fp=po.fireplaces[0];
const room=b.rooms.find(r=>r.id===po.id),frame=porchFireplaceFrame(b,room,fp),parsed=porchFireplace(fp);
const floor=(po.floor??b.levels.find(l=>l.id===room.level).elevation)+(room.floor_offset_ft||0);
const toLot=([x,y,z])=>{
 const a=(b.rotation||0)*Math.PI/180,c=Math.cos(a),s=Math.sin(a);
 return [b.position[0]+x*c-y*s,b.position[1]+x*s+y*c,buildingBase(plan,b)+floor+z];
};
const out=buildTwin(plan,config.kit,'high');await out.ready;
const fixture=porchFireplaceEffectFixtures(plan)[0];
const emitter=fireEffectEmitters(plan).find(e=>e.fire_effect===fixture.id);
assert.ok(emitter,'demo built-in fire owns a light');
const row=builtInFireRow(frame,fp),centre=row.from.map((v,i)=>(v+row.to[i])/2);
const oldAt=toLot([centre[0],centre[1],centre[2]+fixture.size_max+.25]);
const opening=world(toLot([...frame.face,0]));
const normal=world(toLot([frame.face[0]+frame.inward[0],frame.face[1]+frame.inward[1],0])).sub(opening).normalize();
const lightPos=new THREE.Vector3(...emitter.position);
close(lightPos.clone().sub(opening).dot(normal),0);
close(emitter.at[2],toLot([0,0,centre[2]+fixture.size_max/2])[2]);
const bottom=parsed.hearth?Math.max(1.5,parsed.hearth.raise_in)/12:0;
const wallPoints=[-1,1].map(sign=>world(toLot([
 frame.face[0]+frame.out[0]*frame.firebox.depth_ft/2+sign*frame.axis[0]*frame.firebox.width_ft/2,
 frame.face[1]+frame.out[1]*frame.firebox.depth_ft/2+sign*frame.axis[1]*frame.firebox.width_ft/2,
 bottom+frame.firebox.height_ft/2])));
const porchPoint=world(toLot([frame.face[0]+frame.inward[0]*3,frame.face[1]+frame.inward[1]*3,0]));
// Match three r187 getDistanceAttenuation: decay=2, .01 denominator floor,
// and the smooth distance cutoff. Surface cosine is deliberately excluded.
const irradiance=(position,point,cd,range)=>{
 const d=position.distanceTo(point);
 return cd/Math.max(d*d,.01)*reachWindow(d,range);
};
const ratio=position=>Math.max(...wallPoints.map(p=>irradiance(position,p,emitter.cd,18*FT)))
 /irradiance(position,porchPoint,emitter.cd,18*FT);
const before=ratio(world(oldAt)),after=ratio(lightPos);
console.log(JSON.stringify({before,after,oldAt,at:emitter.at,world:emitter.position,
 cd:emitter.cd,distance:emitter.range*FT,decay:2,
 porchBefore:irradiance(world(oldAt),porchPoint,emitter.cd,18*FT),
 porchAfter:irradiance(lightPos,porchPoint,emitter.cd,18*FT)}));
assert.ok(before>4,'fixture demonstrates the original near-field excess');
assert.ok(after<=4,`nearest side-wall/porch irradiance ${after} exceeds 4`);
assert.ok(irradiance(lightPos,porchPoint,emitter.cd,18*FT)>=irradiance(world(oldAt),porchPoint,emitter.cd,18*FT));
close(emitter.cd,503*.5/(4*Math.PI));close(emitter.intensityScale,.5);

// Execute the production live entry point, through the actual THREE.PointLight.
const scene=new THREE.Scene();scene.add(out.root);
const view={tier:'high',scene,plan,renderer3:{domElement:document.createElement('canvas')},
 camera:new THREE.PerspectiveCamera(),groups:{levels:{}},controls:{target:lightPos.clone()},
 setLiveLamps(){},bake:{fresh:()=>[],light(){}}};
const live={layout:()=>({rooms:[],devices:[],markers:[]}),peek:()=>({}),stale:()=>false,subscribe:()=>()=>{},looks:()=>({})};
const mode=mountModes(view,live);mode.setMode('lights');
const lamp=scene.children.find(o=>o.isPointLight&&o.intensity>0&&o.position.distanceTo(lightPos)<1e-7);
assert.ok(lamp,'real fire light reaches three.js');
close(lamp.distance,18*FT);close(lamp.decay,2);
assert.ok(lamp.intensity>=emitter.cd*.75&&lamp.intensity<=emitter.cd*1.1);
mode.stop();

// Bake transport and its signature consume the same moved emitter position.
const baked=bakeLights({},out.root,plan).find(l=>l.entity===emitter.entity_id);
assert.deepEqual(baked.emitters[0].position,emitter.position);
for(const sample of emitterSamples(baked.emitters))assert.ok(sample.origin.distanceTo(lightPos)<1e-7);
assert.notEqual(emitterSignature([emitter]),emitterSignature([{...emitter,at:oldAt,position:world(oldAt).toArray()}]));

// Both fitted-model resolution paths, including translated/rotated houses and
// a diagonal anchor with several samples, must project every light to the face.
for(const rotation of [0,37,90])for(const placement of ['inset','bump_out']){
 const p=structuredClone(plan),house=p.buildings.find(x=>x.id===b.id);
 house.rotation=rotation;house.position=[13,-9];house.base=2;
 const porch=house.porches.find(x=>x.id===po.id),fire=porch.fireplaces[0];
 fire.model='test-insert';fire.placement=placement;fire.firebox={...fire.firebox,width_in:72};
 const r=house.rooms.find(x=>x.id===porch.id),f=porchFireplaceFrame(house,r,fire);
 const model={size:[1,.8,.4],anchors:[{id:'logs',kind:'effect',effect:'fire',at:[-.4,.15,-.1],to:[.4,.15,.1]}]};
 const placed=fireplaceModelPlacement(house,buildingBase(p,house),floor,f,porchFireplace(fire),model);
 const kit={manifest:{'test-insert':model}};
 const fallback=porchFireplaceEffectFixtures(p,{kit});
 const loaded=porchFireplaceEffectFixtures(p,{modelFrames:new Map([[`${house.id}:${fire.id}`,{frame:model,transform:placed.world}]])});
 assert.equal(fallback.length,1);assert.deepEqual(loaded,fallback);
 const rows=fallback.map(fixture=>({fixture,active:true,opacity:1,t:1}));
 const modelEmitters=fireEffectEmitters(p,{},false,rows).filter(e=>e.fire_effect===fallback[0].id);
 assert.ok(modelEmitters.length>1,'diagonal model row exercises projection of each sample');
 for(const e of modelEmitters){
  const {face,inward}=fallback[0].fireplace_light;
  close((e.at[0]-face[0])*inward[0]+(e.at[1]-face[1])*inward[1],0);
 }
}
const {roomFireplaceEffectFixtures}=await import(file('static/twin/effects/fireplace_fixtures.js'));
const {roomFireplaceBodyFrame,roomFireplace}=await import(file('static/twin/room_fireplaces.js'));
for(const rotation of [0,37,90])for(const placement of ['breast','flush'])for(const useModel of [false,true]){
 const house={id:'indoor',position:[13,-9],rotation,base:2,
  levels:[{id:'L',elevation:3,ceiling:9}],rooms:[{id:'r',level:'L',floor_offset_ft:.5,polygon:[[0,0],[20,0],[20,16],[0,16]]}],
  walls:[{id:'wall',level:'L',from:[0,0],to:[20,0],height:9,thickness:.5,exterior:true}],
  fireplaces:[{id:'fire:0',host:{wall:'wall',side:'left'},at:10,placement,fire:{on:true},...(useModel?{model:'test-room-insert'}:{})}]};
 const p={site:{},buildings:[house]},fire=house.fireplaces[0],f=roomFireplaceBodyFrame(house,fire);
 const model={size:[1,.8,.4],anchors:[{id:'logs',kind:'effect',effect:'fire',at:[-.4,.15,-.1],to:[.4,.15,.1]}]};
 const placed=fireplaceModelPlacement(house,buildingBase(p,house),3.5,f,roomFireplace(fire),model);
 const fallback=roomFireplaceEffectFixtures(p,{kit:{manifest:{'test-room-insert':model}}});
 const loaded=roomFireplaceEffectFixtures(p,{modelFrames:new Map([['indoor:fire:0',{frame:model,transform:placed.world}]])});
 assert.equal(fallback.length,1);assert.deepEqual(loaded,fallback);
 const rows=fallback.map(fixture=>({fixture,active:true,opacity:1,t:1}));
 for(const e of fireEffectEmitters(p,{},false,rows)){
  const {face,inward}=fallback[0].fireplace_light;
  close((e.at[0]-face[0])*inward[0]+(e.at[1]-face[1])*inward[1],0);
 }
 assert.ok(fallback.every(f=>f.type==='fire'),'no indoor smoke fixture');
}
// Authored effect lines and object pits keep their former placement/photometry.
const authored=plan.effect_fixtures.find(f=>f.type==='fire');
const authoredEmitter=fireEffectEmitters(plan).find(e=>e.fire_effect===authored.id);
const plain=fireEffectEmitters({effect_fixtures:[authored]})[0];
assert.deepEqual(authoredEmitter,plain);
const pits=resolveEmitters({}, {},plan).filter(e=>e.device_id?.startsWith('object:fire_pit:'));
assert.deepEqual(pits,resolveEmitters({}, {},{site:plan.site}).filter(e=>e.device_id?.startsWith('object:fire_pit:')));
console.log('PASS: opening-plane ratio, real rig, bake source, fitted models, rotation and unaffected pits/effect lines');
"""

if __name__ == '__main__':
    os.environ.pop('HA_BASE_URL', None)
    with tempfile.TemporaryDirectory(prefix='chauffeur_fireplace_light_') as scratch:
        os.environ['CHAUFFEUR_DATA_DIR'] = scratch
        from tools.demo_seed import fire_lookdev_demo_model
        from services.twin_model_bridge import flatten
        plan = flatten(fire_lookdev_demo_model())
        kit = json.loads((ROOT / 'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'))
        kit['manifest'] = {}
        sys.exit(rig.run(DRIVER, {'plan': plan, 'kit': kit}))
