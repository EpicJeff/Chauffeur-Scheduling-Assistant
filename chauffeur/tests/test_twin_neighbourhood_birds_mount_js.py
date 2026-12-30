"""Real neighbourhood build exits and optional bird failure isolation."""
from pathlib import Path
import json
from twin_editor_dom import run_node
from test_twin_neighbourhood_view_js import DRIVER as VIEW
ROOT=Path(__file__).resolve().parents[1]
DRIVER=VIEW.split('// VIEW_CHECKS:')[0].replace(" if(spec==='./plants.js'", """ if(spec==='./birds.js'&&ctx.parentURL.endsWith('/neighbourhood/view.js'))return {url:'data:text/javascript,'+encodeURIComponent(`
 export * from '${pathToFileURL(input.root+'/static/twin/neighbourhood/birds.js').href}';
 import {birdPerchSteps as steps} from '${pathToFileURL(input.root+'/static/twin/neighbourhood/birds.js').href}';
 export function* birdPerchSteps(root){globalThis.birdCalls++;while(globalThis.holdBirds)yield;if(globalThis.failBirds)throw Error('perch failed');return yield* steps(root);}`),shortCircuit:true};
 if(spec==='./plants.js'""") + r"""
async function waitBirds(v){for(let i=0;i<5000&&!v.settled;i++)await new Promise(r=>setTimeout(r,5));assert.equal(v.settled,true);}
for(const mode of ['low','baked','missing kit','empty','failure']){
 globalThis.birdCalls=0;globalThis.failBirds=mode==='failure';
 const d=fixture();d.houses=mode==='empty'?[]:[house(0,-100,'gable',0,40,32)];d.mix=libraryMix;
 const opts={viewer:true,kit:input.kit,tier:mode==='baked'?'baked':'low'};
 if(mode==='missing kit')opts.fetchKitJson=async()=>{throw Error('offline');};
 const v=mount(d,opts);assert.equal(await v.ready,true,mode);await waitBirds(v);assert.ok(globalThis.birdCalls>0,mode+' bird step');
 assert.ok(v.metrics.firstViewMs>=0);assert.ok(v.data);assert.ok(v.group.children.length>0);
 if(mode==='failure'){assert.match(v.metrics.birdsError,/perch failed/);assert.ok(!v.group.getObjectByName('neighbourhood-birds'));}
 else assert.ok(v.group.getObjectByName('neighbourhood-birds'),mode);
 v.dispose();
}
// Slow optional work leaves street timing published and permits a new build.
globalThis.failBirds=false;globalThis.holdBirds=true;globalThis.birdCalls=0;
const pending=mount(fixture(),{viewer:true,tier:'low'});
for(let i=0;i<2000&&!globalThis.birdCalls;i++)await new Promise(r=>setTimeout(r,5));
assert.ok(globalThis.birdCalls);assert.ok(pending.metrics.firstViewMs>0);assert.equal(pending.settled,false);assert.ok(pending.group.children.length);
assert.equal(await pending.ready,true,'held bird step does not hold ready');
const original=pending.ready;const replacement=pending.setStage({...stage,radius:400});globalThis.holdBirds=false;
assert.equal(await original,true,'street ready independently of birds');assert.equal(await replacement,true);await waitBirds(pending);assert.equal(pending.group.children.filter(o=>o.userData.birds).length,1);pending.dispose();

// Full list of woods tree tops reaches birdPlan through view.js and lifts circling birds above tall trees.
{
 const d=fixture();d.houses=[];d.cover=[{kind:'wood',rings:[[[-380,-380],[380,-380],[380,380],[-380,380]]]}];
 const v=mount(d,{viewer:true,tier:'low'});
 assert.equal(await v.ready,true,'tall woods mount');await waitBirds(v);
 const woods=v.group.getObjectByName('neighbourhood-woods'),birdsMesh=v.group.getObjectByName('neighbourhood-birds');
 assert.ok(woods&&birdsMesh,'woods and birds mounted');
 const wp=woods.userData.woodPlants;
 if(wp&&wp.count){
  let maxTop=0;for(let i=0;i<wp.count;i++)if(!wp.shrubs?.[i])maxTop=Math.max(maxTop,wp.offsets[i*3+1]+wp.heights[i]);
  v.updateBirds(10,{precip:'none',rate:0},90,true,false);
  assert.ok(birdsMesh.visible&&birdsMesh.count>0,'birds visible over woods');
  const m=new THREE.Matrix4(),p=new THREE.Vector3(),motion=birdsMesh.geometry.attributes.birdMotion;
  for(let i=0;i<birdsMesh.count;i++){
   if(motion.getZ(i)>0.5)continue;
   birdsMesh.getMatrixAt(i,m);p.setFromMatrixPosition(m);
   let localTop=-Infinity;
   for(let j=0;j<wp.count;j++)if(!wp.shrubs?.[j]&&Math.hypot(wp.offsets[j*3]-p.x,wp.offsets[j*3+2]-p.z)<=15)localTop=Math.max(localTop,wp.offsets[j*3+1]+wp.heights[j]);
   if(localTop>-Infinity)assert.ok(p.y>=localTop+11.9,'mounted circling bird clears woods tree top: y='+p.y+' top='+localTop);
  }
 }
 v.dispose();
}
// An undone edit must not cancel optional work on the unchanged street.
globalThis.holdBirds=true;globalThis.birdCalls=0;
const undo=mount(fixture(),{viewer:true,tier:'low'});assert.equal(await undo.ready,true);
for(let i=0;i<2000&&!globalThis.birdCalls;i++)await new Promise(r=>setTimeout(r,5));
const changed=undo.setStage({...stage,radius:400}),undone=undo.setStage(stage);
globalThis.holdBirds=false;await Promise.all([changed,undone]);await waitBirds(undo);
assert.equal(undo.group.children.filter(o=>o.userData.birds).length,1);undo.dispose();

// Held woods do not keep the actual switch busy, and disposal settles optional work.
{
 let release;const gate=new Promise(r=>release=r);
 const {createNeighbourhoodSwitch}=await import(pathToFileURL(input.root+'/static/twin/neighbourhood/switch.js').href);
 const sw=createNeighbourhoodSwitch({storage:null,mount:()=>mount(fixture(),{viewer:true,tier:'low',acquireWoods:()=>({ready:gate,release(){}})})});
 await sw.setEnabled(true);assert.equal(sw.busy,false);assert.equal(sw.handle.settled,false);
 const v=sw.handle;await sw.setEnabled(false);release(testAtlas);await new Promise(r=>setTimeout(r,30));assert.equal(v.settled,true);assert.equal(v.group.children.length,0);await sw.stop();
}
// A failed atlas can mount birds without woods; a later atlas replaces the plan.
{
 const clock=Date.now;let now=clock(),fail=true;Date.now=()=>now;
 const v=mount(fixture(),{viewer:true,tier:'low',acquireWoods:()=>({ready:Promise.resolve(fail?null:testAtlas),error:fail?'offline':null,release(){}})});
 try{
  await v.ready;for(let i=0;i<2000&&!v.group.getObjectByName('neighbourhood-birds');i++)await new Promise(r=>setTimeout(r,5));
  const old=v.group.getObjectByName('neighbourhood-birds');assert.ok(old);fail=false;now+=31000;await v.reload();await waitBirds(v);
  assert.ok(v.group.getObjectByName('neighbourhood-woods'));assert.notEqual(v.group.getObjectByName('neighbourhood-birds'),old);
 }finally{v.dispose();Date.now=clock;}
}
// A recovered light file triggers an unchanged follow-up while birds are pending.
{
 const clock=Date.now;let now=clock(),fail=true;Date.now=()=>now;
 const d=fixture();d.cover=[];d.houses=[house(0,-100,'gable',0,40,32)];d.houses[0].trees=[];d.houses[0].shrubs=[];d.mix=libraryMix;
 globalThis.holdBirds=true;
 const v=mount(d,{viewer:true,tier:'low',kit:input.kit,fetchLightBytes:async url=>{if(fail)throw Error('offline');return readFileSync(url);}});
 try{await v.ready;fail=false;now+=31000;await v.reload();globalThis.holdBirds=false;await waitBirds(v);assert.equal(v.group.children.filter(o=>o.userData.birds).length,1);}
 finally{globalThis.holdBirds=false;v.dispose();Date.now=clock;}
}



// Sweep idle boundaries while a woods retry reuses the street during bird work.
for(let offset=0;offset<24;offset++){
 const clock=Date.now,idle=globalThis.requestIdleCallback;let now=clock(),remaining=-1,rebuild=null,v;
 Date.now=()=>now;globalThis.holdBirds=true;globalThis.birdCalls=0;
 globalThis.requestIdleCallback=fn=>idle(()=>{fn();if(remaining>=0&&remaining--===0){now+=31000;rebuild=v.reload();}});
 try{
  v=mount(fixture(),{viewer:true,tier:'low',acquireWoods:()=>({ready:Promise.resolve(null),error:'offline',release(){}})});
  await v.ready;for(let i=0;i<2000&&!globalThis.birdCalls;i++)await new Promise(r=>setTimeout(r,5));
  assert.ok(globalThis.birdCalls);remaining=offset;globalThis.holdBirds=false;
  let pumps=0;const pump=()=>{if(pumps++<30)globalThis.requestIdleCallback(pump);};globalThis.requestIdleCallback(pump);
  // Let all swept callbacks and any retry finish before checking the final parent.
  for(let i=0;i<2000&&remaining>=0;i++)await new Promise(r=>setTimeout(r,5));
  if(!rebuild){now+=31000;rebuild=v.reload();}
  await rebuild;await waitBirds(v);
  assert.equal(v.group.children.filter(o=>o.userData.birds).length,1,'retry idle boundary '+offset);
 }finally{globalThis.holdBirds=false;v?.dispose();Date.now=clock;globalThis.requestIdleCallback=idle;}
}
// Near trees finish while a changed street is superseded by its original stage.
{
 let release,held=false;const gate=new Promise(r=>release=r);
 const v=mount(fixture(),{viewer:true,tier:'high',buildNearTree:async look=>{held=true;await gate;return {triangles:12,parts:[{geometry:new THREE.BoxGeometry(),material:new THREE.MeshStandardMaterial({name:look.id})}]};}});
 try{
  await v.ready;for(let i=0;i<2000&&!held;i++)await new Promise(r=>setTimeout(r,5));assert.ok(held);
  const changed=v.setStage({...stage,radius:400});release();
  const undone=v.setStage(stage);await Promise.all([changed,undone]);await waitBirds(v);
  assert.equal(v.group.children.filter(o=>o.userData.birds).length,1,'near tree undo');
 }finally{release();v.dispose();}
}

// A shader warm-up may never resolve; mounting still settles the street.
{
 let warm=false;
 const v=mount(fixture(),{viewer:true,tier:'low',warmBirds:()=>{warm=true;return new Promise(()=>{});}});
 await v.ready;
 for(let i=0;i<2000&&!warm;i++)await new Promise(r=>setTimeout(r,5));
 assert.ok(warm);assert.equal(v.settled,true,'warm-up does not hold settled');
 const mesh=v.group.getObjectByName('neighbourhood-birds');assert.ok(mesh);
 v.updateBirds(1,{precip:'none',rate:0},90,true,false);assert.equal(mesh.visible,false,'hidden until warm');v.dispose();
}
// Dense Low street: report optional extraction + plan work without timing assertions.
{
 const d=fixture();d.mix=libraryMix;d.houses=Array.from({length:60},(_,i)=>house(-310+(i%10)*68,-280+Math.floor(i/10)*100,'gable',0,40,32));
 const v=mount(d,{viewer:true,tier:'low',kit:input.kit});const start=performance.now();
 try{await v.ready;await waitBirds(v);assert.ok(v.group.getObjectByName('neighbourhood-birds'));console.log('BIRD_DENSE_LOW',JSON.stringify({houses:v.metrics.light_lots,trees:v.metrics.woodsPlants,longestStepMs:v.metrics.birdsLongestStepMs,longestSliceMs:v.metrics.birdsLongestSliceMs,cpuMs:v.metrics.birdsCpuMs,totalStreetMs:performance.now()-start}));}finally{v.dispose();}
}
console.log('mounted birds passed');
"""
if __name__=='__main__':
 kit=json.loads((ROOT/'twin_kits/modern_farmhouse.json').read_text(encoding='utf-8'));manifest=json.loads((ROOT/'twin_library/manifest.json').read_text(encoding='utf-8'));kit['manifest']={k:{**v,'files':{}} for k,v in manifest.items()}
 code,out=run_node(DRIVER,{'root':ROOT.as_posix(),'kit':kit});print(out);raise SystemExit(1 if code is None else code)
