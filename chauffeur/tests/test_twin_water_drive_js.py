"""Execute drive math, real yard material partitioning, shader and bake contracts."""
import sys
from test_twin_untouched_house_js import COMMON
from twin_editor_dom import run_node

DRIVER = COMMON.replace("String(error?.message || error)", "String(error?.stack || error)") + r"""
const D=await import(file('static/twin/effects/water_drive.js'));
const Y=await import(file('static/twin/twin_yard.js'));
const L=await import(file('static/twin/yard_look.js'));
const {authoredGeometry}=await import(file('static/twin/bake/geometry_key.js'));
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
const link={entity:'switch.pool',sensor:'sensor.rpm',sensor_min:1000,sensor_max:3000};
const states=(value='2000',state='on')=>({'switch.pool':{state},'sensor.rpm':{state:value}});
await test('blend, defaults, inversion, switch, stale, unavailable and Level',()=>{
 const blend=D.driveGains({waves:.2,caustics:.4},{waves_max:1,caustics_max:0},.5);near(blend.waves,1.2);near(blend.caustics,.4);
 for(const [drive,rows,stale,t] of [[link,states(),false,.5],[link,states('2000','off'),false,0],
  [link,states(),true,0],[link,{},false,0],[link,states('unavailable'),false,1],
  [link,states('unknown'),false,1],[link,{'switch.pool':{state:'on'}},false,1],
  [{sensor:'sensor.rpm',sensor_min:1000,sensor_max:3000},states('unavailable'),false,0],
  [link,states('2000','unavailable'),false,0],
  [{...link,sensor_min:3000,sensor_max:1000},states('1500'),false,.75],
  [{strength:.3},{},false,.3],[{entity:'switch.pool',strength:.4},states(),false,.4],
  [link,states('nonnumeric'),false,1]]){
   near(D.createWaterDrive(drive,{low:true}).update(rows,stale,0),t);
 }
 const d=D.createWaterDrive(link);near(d.update(states('1000'),false,0),0);
 near(d.update(states('3000'),false,1),0);near(d.update(states('3000'),false,1.5),.5);near(d.update(states('3000'),false,2),1);
 const low=D.createWaterDrive(link,{low:true});low.update(states('1000'),false,0);near(low.update(states('3000'),false,.01),1);
});
const plan=()=>({units:'ft',materials:{},buildings:[],site:{lot:square(-5,-5,50),look:{water:{waves:.2,caustics:.3,gusts:true}},
 pool:{id:'pool',polygon:square(0,0,30,20),depth:5,coping:1,elevation:.12,features:[
 {id:'spa1',kind:'spa',mode:'flush',polygon:square(2,2,6),spillover:false},
 {id:'spa2',kind:'spa',mode:'flush',polygon:square(20,2,6),spillover:false}]}}});
const compile=m=>{const s={uniforms:{},vertexShader:THREE.ShaderLib.standard.vertexShader,fragmentShader:THREE.ShaderLib.standard.fragmentShader};m.onBeforeCompile(s,{});return s;};
await test('material split, raw stores, GPU getters, program and shader budgets, bake identity and cost',async()=>{
 const p=plan(),base=await Y.buildYard(p,kit(),'medium'),bake=authoredGeometry(p),keys=Y.yardPartKeys(p,kit(),'medium');
 assert.equal(base.group.userData.water.surfaces.length,1);
 p.site.pool.drive={...link,waves_max:1,caustics_max:.9};
 assert.equal(authoredGeometry(p),bake);assert.notEqual(Y.yardPartKeys(p,kit(),'medium').pool,keys.pool);
 const driven=await Y.buildYard(p,kit(),'medium'),water=driven.group.userData.water;
 assert.equal(water.surfaces.length,2);assert.ok(water.submerged.length>base.group.userData.water.submerged.length);
 assert.deepEqual(D.waterDrives(p).map(r=>r.bodyId),['pool']);
 L.applyYardLook(driven.group,p);water.setLook(p.site.look.water);
 water.update([],0,{states:states('3000'),stale:false,weather:{windMps:10}});
 const surface=water.surfaces.find(r=>r.bodyId==='pool'),floor=water.submerged.find(r=>r.bodyId==='pool');
 near(surface.uniforms.waterLookB.value.x,.4);near(floor.uniforms.waterLookA.value.w,.6);
 assert.ok(surface.uniforms.waterLookWave.value.x>=2);
 near(compile(floor.material).uniforms.waterLookA.value.w,1.8);
 const oldTime=floor.uniforms.waterTime;
 floor.uniforms.waterTime={value:42};
 floor.uniforms.lateUniform={value:7};
 const recompiled=compile(floor.material);
 assert.equal(recompiled.uniforms.waterTime,floor.uniforms.waterTime);
 assert.equal(recompiled.uniforms.lateUniform,floor.uniforms.lateUniform);
 floor.uniforms.waterTime=oldTime;delete floor.uniforms.lateUniform;
 near(floor.uniforms.waterLookA.value.w,.6);
 for(const [rows,old] of [[water.surfaces,base.group.userData.water.surfaces],[water.submerged,base.group.userData.water.submerged]]){
  const oldKeys=new Set(old.map(r=>r.material.customProgramCacheKey()));
  for(const r of rows){assert.ok(oldKeys.has(r.material.customProgramCacheKey()));
   const a=compile(r.material),b=compile(old.find(o=>o.material.customProgramCacheKey()===r.material.customProgramCacheKey()).material);
   assert.equal(a.fragmentShader,b.fragmentShader);assert.equal(a.vertexShader,b.vertexShader);
  }
 }
 const before=Y.yardPartKeys(p,kit(),'medium').pool;
 p.site.pool.drive={strength:.25,waves_max:.8,caustics_max:0};
 assert.equal(Y.yardPartKeys(p,kit(),'medium').pool,before);assert.equal(authoredGeometry(p),bake);
 const next=structuredClone(p),reused=await Y.buildYard(next,kit(),'medium',{previous:driven.group});
 assert.equal(reused.group.userData.water,water,'value changes reuse the pool');
 water.update([],2,{plan:next,states:{},stale:false});water.update([],3,{plan:next,states:{},stale:false});
 const undriven=water.surfaces.find(r=>r.bodyId!=='pool');
 near(surface.uniforms.waterLookWave.value.x/undriven.uniforms.waterLookWave.value.x,(.2+.25*(.8-.2))/.2);
 near(compile(floor.material).uniforms.waterLookA.value.w,.45);
 const cleared=structuredClone(next);delete cleared.site.pool.drive;
 water.update([],4,{plan:cleared,states:{},stale:false});
 near(compile(floor.material).uniforms.waterLookA.value.w,.6);
 near(surface.uniforms.waterLookWave.value.x/undriven.uniforms.waterLookWave.value.x,1);
 p.site.pool.features[0].drive={strength:.5};assert.equal(authoredGeometry(p),bake);
 assert.deepEqual(D.waterDrives(p).map(r=>r.bodyId),['pool','spa1']);
 delete p.site.pool.drive;delete p.site.pool.features[0].drive;assert.equal(authoredGeometry(p),bake);
 const cost=g=>{let draws=0,triangles=0;const programs=new Set();g.traverse(o=>{if(!o.isMesh)return;draws++;triangles+=(o.geometry.index?.count||o.geometry.attributes.position.count)/3;programs.add(o.material.customProgramCacheKey());});return {draws,triangles,programs:programs.size};};
 console.log('COST',JSON.stringify({base:cost(base.group),driven:cost(driven.group)}));
 assert.equal(cost(base.group).triangles,cost(driven.group).triangles);assert.equal(cost(base.group).programs,cost(driven.group).programs);
});
await test('independent pool and spa gains, all tiers, sources and unlit clones',async()=>{
 const {createUnlit}=await import(file('static/twin/unlit.js'));
 for(const tier of ['low','medium','high','max'])for(const sourced of [false,true]){
  const p=plan();if(sourced)p.effect_fixtures=[{id:'f',type:'fountain',shape:'point',ref:'absolute',at:[15,10,0]}];
  const base=await Y.buildYard(p,kit(),tier),bake=authoredGeometry(p);
  p.site.pool.drive={entity:'switch.pool',waves_max:1,caustics_max:1};
  p.site.pool.features[0].drive={strength:.5,waves_max:.6,caustics_max:.7};
  const yard=await Y.buildYard(p,kit(),tier),w=yard.group.userData.water;
  L.applyYardLook(yard.group,p);w.setLook(p.site.look.water);w.update([],0,{states:states(),stale:false});
  assert.equal(authoredGeometry(p),bake);
  for(const [id,waves,caustics] of [['pool',2,2],['spa1',.8,1], [null,.4,.6]]){
   const surface=w.surfaces.find(r=>r.bodyId===id);assert.ok(surface);
   near(surface.uniforms.waterLookWave.value.x,waves);
   for(const row of w.submerged.filter(r=>r.bodyId===id))near(compile(row.material).uniforms.waterLookA.value.w,caustics);
  }
  for(const [current,old] of [[w.surfaces,base.group.userData.water.surfaces],[w.submerged,base.group.userData.water.submerged]]){
   const shaders=old.map(r=>[r.material.customProgramCacheKey(),compile(r.material).fragmentShader]);
   for(const r of current){assert.ok(shaders.some(([key,shader])=>key===r.material.customProgramCacheKey()&&shader===compile(r.material).fragmentShader));}
  }
  const clone=w.submerged.find(r=>r.bodyId==='pool').material.clone();near(compile(clone).uniforms.waterLookA.value.w,2);
  const unlit=createUnlit();try{unlit.apply(yard.group);const r=w.submerged.find(r=>r.bodyId==='spa1');
   const shader={uniforms:{},vertexShader:THREE.ShaderLib.matcap.vertexShader,fragmentShader:THREE.ShaderLib.matcap.fragmentShader};
   r.material.userData.waterUnlit.hook(shader,{});near(shader.uniforms.waterLookA.value.w,1);
  }finally{unlit.dispose();}
  if(tier==='low'){w.update([],1,{states:states('3000','off'),stale:false});near(w.surfaces.find(r=>r.bodyId==='pool').uniforms.waterLookWave.value.x,.4);}
 }
});
await test('mounted frame loop reads live states and current plan without rebuilding',async()=>{
 const {mountTwin}=await import(file('static/twin/twin_view.js'));
 location.search='?test=1&tier=low';const p=plan();p.site.pool.drive={entity:'switch.pool',waves_max:1,caustics_max:1};
 const view=await mountTwin(new Element(),{plan:p,kit:kit(),tier:'low',bake:false});
 try{
  let on=true;view.live={draw:()=>{},closeRoom:()=>{},peek:()=>states('3000',on?'on':'off'),stale:()=>false};view.render();
  const w=view.scene.getObjectByName('yard').userData.water,s=w.surfaces.find(r=>r.bodyId==='pool');near(s.uniforms.waterLookWave.value.x,2);
  on=false;view.render();near(s.uniforms.waterLookWave.value.x,.4);
  on=true;const next=structuredClone(p);next.site.pool.drive.waves_max=.6;
  const frames=setInterval(tick,1);try{await view.rebuild(next);}finally{clearInterval(frames);}
  view.render();assert.equal(view.scene.getObjectByName('yard').userData.water,w);near(s.uniforms.waterLookWave.value.x,1.2);
  view.live.stale=()=>true;view.render();near(s.uniforms.waterLookWave.value.x,.4);
 }finally{view.live=null;view.dispose();}
});
await test('drive edit during initial refresh waits for the complete state subscription',async()=>{
 const {mountTwin}=await import(file('static/twin/twin_view.js'));
 const {mountLive}=await import(file('static/twin/live/live.js'));
 const sources=[];globalThis.EventSource=class {constructor(url){if(String(url).includes('api/ha/stream'))sources.push(this);}close(){this.closed=true;}};
 const host=new Element(),p=plan();p.site.pool.drive=link;
 location.search='?test=1&tier=low';const view=await mountTwin(host,{plan:p,kit:kit(),tier:'low',bake:false});
 let live,release,requested;
 const pending=new Promise(resolve=>release=resolve),reading=new Promise(resolve=>requested=resolve);
 const frames=setInterval(tick,1);
 try{
  const api=async path=>{
   if(path.startsWith('api/ha/card/states')){requested();await pending;return {ok:true,json:async()=>({states:{'sensor.initial':{state:'1'}},reachable:true})};}
   return {ok:true,json:async()=>path==='api/house/live'?{available:true,markers:[],devices:[],rooms:[]}:{}};
  };
  const mounting=mountLive(view,{api});await reading;
  view.plan=structuredClone(p);view.plan.site.pool.drive.sensor='number.other';
  host.dispatchEvent(new Event('twinyardrebuilt'));
  assert.equal(sources.length,0,'rebuild must wait for the initial state response');
  release();live=await mounting;
  assert.equal(sources.length,1,'mount opens one stream');
  for(const entity_id of ['sensor.initial','number.other']){
   sources[0].onmessage({data:JSON.stringify({entity_id,state:{state:'2'}})});
   assert.equal(live.peek()[entity_id].state,'2');
  }
  host.dispatchEvent(new Event('twinyardrebuilt'));assert.equal(sources.length,1);
 }finally{release();clearInterval(frames);live?.stop();view.dispose();delete globalThis.EventSource;}
});
await test('drive-only stream opens, accepts missed initial states, and reconnects for edited links',async()=>{
 const {mountTwin}=await import(file('static/twin/twin_view.js'));
 const {mountLive}=await import(file('static/twin/live/live.js'));
 const sources=[];globalThis.EventSource=class {constructor(url){if(String(url).includes('api/ha/stream'))sources.push(this);}close(){this.closed=true;}};
 const host=new Element(),p=plan();p.site.pool.drive=link;
 location.search='?test=1&tier=low';const view=await mountTwin(host,{plan:p,kit:kit(),tier:'low',bake:false});
 let live;try{
  const api=async path=>({ok:true,json:async()=>path==='api/house/live'?{available:true,markers:[],devices:[],rooms:[]}:{states:{},reachable:true}});
  const frames=setInterval(tick,1);try{live=await mountLive(view,{api});}finally{clearInterval(frames);}assert.ok(live);assert.equal(sources.filter(s=>!s.closed).length,1);const stream=sources.at(-1),count=sources.length;
  for(const [entity_id,state] of [['switch.pool','on'],['sensor.rpm','2500']])stream.onmessage({data:JSON.stringify({entity_id,state:{state,attributes:{}}})});
  assert.equal(live.peek()['sensor.rpm'].state,'2500');tick();
  view.plan=structuredClone(p);view.plan.site.pool.drive.sensor='number.other';host.dispatchEvent(new Event('twinyardrebuilt'));
  assert.equal(stream.closed,true);assert.equal(sources.length,count+1);
  sources.at(-1).onmessage({data:JSON.stringify({entity_id:'number.other',state:{state:'2000'}})});
  assert.equal(live.peek()['number.other'].state,'2000');
 }finally{live?.stop();view.dispose();delete globalThis.EventSource;}
});
finish();
"""

if __name__ == '__main__':
    from pathlib import Path
    code, output = run_node(DRIVER, {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(output); sys.exit(code or 0)
