"""Viewer level acceptance on the mounted view; no browser or GPU."""
from pathlib import Path
import sys
from twin_editor_dom import PRELUDE, run_node
ROOT = Path(__file__).resolve().parents[1]
DRIVER = PRELUDE + r"""
const T = await import('three');
const {mountTwin} = await import(file('static/twin/twin_view.js'));
const {LEVEL_TUNING:C, orbitGroundPolar, deviceAtLevel} = await import(file('static/twin/levels.js'));
const {eyePoint,roomLinks,yardLinks}=await import(file('static/twin/room_links.js'));
const {roomFloor}=await import(file('static/twin/twin_floors.js'));
const {buildingGround}=await import(file('static/twin/twin_ground.js'));
const {groundAt} = await import(file('static/twin/twin_ground.js'));
let clock=1000;Object.defineProperty(performance,'now',{value:()=>clock});
const settle=v=>{clock+=401;tick();v.render();clock+=401;tick();v.render();};
const rect=(x,y,w,h)=>[[x,y],[x+w,y],[x+w,y+h],[x,y+h]];
const outline=rect(0,0,30,20);
function building(id,position=[0,0],two=true){
 const levels=[{id:'L1',name:'1st floor',elevation:0,ceiling:10,outline},...(two?[{id:'L2',name:'2nd floor',elevation:10,ceiling:10,outline}]:[])];
 return {id,name:id==='main'?'Main House':id,position,levels,
 walls:[...levels.flatMap(l=>outline.map((p,i)=>({id:l.id+'w'+i,level:l.id,from:p,to:outline[(i+1)%4],height:10,thickness:.5,exterior:true}))),{id:'shared',level:'L1',from:[15,0],to:[15,20],height:10,thickness:.5}],
 rooms:[{id:'kitchen',name:'Kitchen',level:'L1',polygon:rect(15,0,15,20)},{id:'hall',name:'Hall',level:'L1',polygon:rect(0,0,15,20)},
 ...(two?[{id:'bed',name:'Bedroom',level:'L2',polygon:outline}]:[])],openings:[{id:'door',wall:'shared',kind:'door',at:10,width:3,sill:0,head:7}],lights:[],
 roof:{sections:[{id:'roof',rect:[0,0,30,20],plate:two?20:10,pitch:8,kind:'gable',ridge:'x',overhang:0}]}};
}
async function mounted(list=[building('main'),building('annex',[50,0],false)],site={}){
 const host=new Element();document.body.append(host);
 return mountTwin(host,{plan:{buildings:list,site,materials:{}},kit:{materials:{}},tier:'low',bake:false});
}
const pose=v=>({position:v.camera.position.toArray(),target:v.controls.target.toArray(),state:v.levels.snapshot()});
await test('boolean arrow rays reject bounds and stop at the first triangle hit',async()=>{
 const {createArrowOcclusion}=await import(file('static/twin/arrow_occlusion.js'));
 const any=createArrowOcclusion(), caster=new T.Raycaster(new T.Vector3(0,0,5),new T.Vector3(0,0,-1),0,10);
 const box=new T.Mesh(new T.BoxGeometry(),new T.MeshBasicMaterial());box.updateMatrixWorld(true);
 const expected=caster.intersectObjects([box],false).length>0;
 const original=T.Ray.prototype.intersectTriangle;let triangles=0;
 T.Ray.prototype.intersectTriangle=function(...args){triangles++;return original.apply(this,args);};
 try {
  assert.equal(any(caster,[box]),expected);assert.ok(triangles<12,'first hit exits triangle loop');
  triangles=0;box.position.x=100;box.updateMatrixWorld(true);assert.equal(any(caster,[box]),false);assert.equal(triangles,0,'sphere rejects before triangles');
  box.position.x=0;box.updateMatrixWorld(true);caster.far=1;assert.equal(any(caster,[box]),false);
  caster.far=10;
  const instances=new T.InstancedMesh(box.geometry,box.material,2), matrix=new T.Matrix4();
  instances.setMatrixAt(0,matrix.makeTranslation(100,0,0));instances.setMatrixAt(1,matrix.identity());instances.updateMatrixWorld(true);
  triangles=0;assert.equal(any(caster,[instances]),true);assert.ok(triangles<12,'instances also exit on the first hit');
 }finally{T.Ray.prototype.intersectTriangle=original;box.geometry.dispose();box.material.dispose();}
});
await test('multiple arrows wait for rest and use a two ms frame budget',async()=>{
 const b=building('main');b.rooms.find(r=>r.id==='hall').polygon=rect(0,0,15,10);
 b.rooms.push({id:'hall2',level:'L1',polygon:rect(0,10,15,10)});b.openings=[{id:'d1',wall:'shared',kind:'door',at:5,width:3,sill:0,head:7},{id:'d2',wall:'shared',kind:'door',at:15,width:3,sill:0,head:7}];
 const v=await mounted([b]), original=T.Raycaster.prototype.set, directions=[], beforeClock=clock;
 try {
  v.levels.go({building:'main',room:'kitchen'},{immediate:true,face:[-1,0]});
  const arrows=v.scene.getObjectByName('level-targets').children.filter(o=>o.isSprite&&o.material.depthTest);
  assert.ok(arrows.length>=2);
  v.scene.updateMatrixWorld(true);
  T.Raycaster.prototype.set=function(origin,direction){directions.push(direction.clone());return original.call(this,origin,direction);};
  for(let i=0;i<20;i++){v.camera.position.z+=.001;tick();v.levels.draw();}
  assert.equal(directions.length,0,'walking never casts');
  const render=v.render;let extra=0;v.render=(...a)=>{extra++;return render?.apply(v,a);};
  for(let i=0;i<20;i++){tick();v.camera.position.z+=.001;v.levels.draw();v.levels.draw();}
  assert.equal(directions.length,0,'a second draw of a walking frame never casts');
  assert.equal(extra,0,'arrow tests never ask for another draw');v.render=render;
  const nearest=arrows.slice().sort((a,b)=>a.position.distanceToSquared(v.camera.position)-b.position.distanceToSquared(v.camera.position))[0];
  tick();v.levels.draw();assert.equal(directions.length,arrows.length,'cheap tests fill the same frame budget');
  assert.ok(directions[0].distanceTo(nearest.position.clone().sub(v.camera.position).normalize())<1e-10);
  v.levels.draw();assert.equal(directions.length,arrows.length,'settled answers do not repeat');
  T.Raycaster.prototype.set=function(origin,direction){clock+=2.1;directions.push(direction.clone());return original.call(this,origin,direction);};
  v.camera.position.z+=.001;v.levels.draw();tick();v.levels.draw();assert.equal(directions.length,arrows.length+1,'at least one expensive test');
  tick();v.levels.draw();assert.equal(directions.length,arrows.length+2,'the very next frame tests again');
  directions.splice(0,arrows.length);
  for(let i=0;i<20;i++){tick();v.levels.draw();}assert.equal(directions.length,arrows.length);
 }finally{T.Raycaster.prototype.set=original;v.dispose();clock=beforeClock;}
});
await test('scene-only arrow refresh keeps old buttons until their new answer is ready',async()=>{
 const b=building('main');b.rooms.find(r=>r.id==='hall').polygon=rect(0,0,15,10);
 b.rooms.push({id:'hall2',level:'L1',polygon:rect(0,10,15,10)});
 b.openings=[{id:'d1',wall:'shared',kind:'door',at:5,width:3,sill:0,head:7},{id:'d2',wall:'shared',kind:'door',at:15,width:3,sill:0,head:7}];
 const v=await mounted([b]),set=T.Raycaster.prototype.set,triangle=T.Ray.prototype.intersectTriangle,beforeClock=clock;
 try{
  T.Ray.prototype.intersectTriangle=()=>null;
  v.levels.go({building:'main',room:'kitchen'},{immediate:true,face:[-1,0]});v.scene.updateMatrixWorld(true);
  for(let i=0;i<8;i++){tick();v.levels.draw();}
  const buttons=[...document.querySelectorAll('[data-level-link]')].filter(b=>!b.hidden);assert(buttons.length>=2);
  T.Raycaster.prototype.set=function(...args){clock+=3;return set.apply(this,args);};
  v.renderer3.domElement.parentElement.dispatchEvent(new CustomEvent('twinlevelrebuilt'));
  tick();v.levels.draw();assert(buttons.every(b=>!b.hidden),'unrefreshed answers remain tappable');
  v.camera.position.z+=.001;v.levels.draw();assert(buttons.every(b=>b.hidden),'eye movement hides stale answers');
 }finally{T.Raycaster.prototype.set=set;T.Ray.prototype.intersectTriangle=triangle;v.dispose();clock=beforeClock;}
});
await test('ground polar solves eye height, clamps acos and caps the ceiling',()=>{
 assert.equal(C.eyeFeet,5.33);assert.equal(C.tiltMaxDeg,70);assert.equal(C.orbitPolarCeiling,Math.PI*.95);
 assert.equal(C.orbitPolarMin,Math.PI*.22);assert.equal(C.orbitPolarDefault,Math.PI*.36);
 assert.ok(Math.abs(orbitGroundPolar(10,30,0,5.33)-Math.acos((5.33-10)/30))<1e-12);
 assert.ok(orbitGroundPolar(10,30,0,5.33)>Math.PI/2);
 assert.ok(orbitGroundPolar(0,30,0,5.33)<Math.PI/2);
 assert.equal(orbitGroundPolar(0,1,100,5.33),0);
 assert.equal(orbitGroundPolar(100,1,0,5.33),C.orbitPolarCeiling);
 assert.equal(orbitGroundPolar(100,30,0,5.33),C.orbitPolarCeiling);
});
await test('House reaches eye height and stays above flat and sloped ground after zoom and frames',async()=>{
 const v=await mounted();try{
  const c=v.controls,cam=v.camera,FT=.3048;
  assert.ok(c.maxPolarAngle>Math.PI*.46);
  const clear=()=>assert.ok(cam.position.y/FT>=groundAt(v.plan,cam.position.x/FT,-cam.position.z/FT)+C.eyeFeet-.01);
  const force=()=>{const s=new T.Spherical().setFromVector3(cam.position.clone().sub(c.target));s.phi=c.maxPolarAngle;
   cam.position.copy(c.target).add(new T.Vector3().setFromSpherical(s));c.update();v.render();clear();};
  force();
  // Put the current camera on the blended slope of an invented terrace.
  const x=cam.position.x/FT,y=-cam.position.z/FT;
  v.plan.site.terraces=[{polygon:rect(x+5,y-100,100,200),height:20,blend:20}];
  c.dispatchEvent({type:'change'});clear();assert.ok(groundAt(v.plan,x,y)>0);
  for(const factor of [.5,1.5,.6]){
   cam.position.sub(c.target).multiplyScalar(factor).add(c.target);c.update();c.dispatchEvent({type:'change'});v.render();clear();
   const ground=groundAt(v.plan,cam.position.x/FT,-cam.position.z/FT)*FT;
   assert.ok(Math.abs(c.maxPolarAngle-orbitGroundPolar(c.target.y,cam.position.distanceTo(c.target),ground,C.eyeFeet*FT))<1e-9);
  }
  force();
 }finally{v.dispose();}
});
await test('tilt survives controls updates, pitches up without accumulating, and resets on navigation',async()=>{
 const v=await mounted();try{
  const l=v.levels,cam=v.camera,c=v.controls,forward=()=>cam.getWorldDirection(new T.Vector3());
  l.setTilt(1);assert.equal(l.tilt(),1);l.setTilt(2);assert.equal(l.tilt(),70*Math.PI/180);
  l.setTilt(-1);assert.equal(l.tilt(),0);
  const before=forward().y;l.setTilt(.5);c.update();v.render();assert.ok(forward().y>before);
  const tilted=forward().clone();for(let i=0;i<4;i++){c.update();v.render();assert.ok(forward().distanceTo(tilted)<1e-10);}
  assert.equal('tilt' in l.save(),false);
  l.go({level:'house'},{immediate:true});assert.equal(l.tilt(),0);
  l.setTilt(.5);l.restore(l.save());assert.equal(l.tilt(),0);
  l.setTilt(.5);l.go({level:'house'},{immediate:true,idle:true});assert.equal(l.tilt(),0);
  l.go({building:'main',floor:'L1'},{immediate:true});l.setTilt(.5);assert.equal(l.tilt(),0);
 }finally{v.dispose();}
});
await test('yard-room swipe leaves its orbit pose and room unchanged',async()=>{
 const site={yard_rooms:[{id:'yard',polygon:rect(0,30,20,20)},{id:'next',polygon:rect(20,30,20,20)}]};
 const v=await mounted(undefined,site);try{
  v.levels.go({room:'yard'},{immediate:true});assert.equal(v.controls.enableRotate,true);
  assert.equal(v.levels.swipe,undefined);assert.equal(v.levels.snapshot().room,'yard');
 }finally{v.dispose();}
});
await test('a camera transition draws through the running loop, not a second render per step',async()=>{
 // Owner trace 2026-11-20: animateCamera rendered every eased step while the twin's own
 // loop rendered the same frame (levels.js step ~10% of the frame while moving).
 const {animateCamera}=await import(file('static/twin/levels.js'));
 const camera=new T.PerspectiveCamera(),controls={target:new T.Vector3()};camera.position.set(10,10,10);
 for(const looping of [true,false]){
  let renders=0,done=0;const view={camera,controls,looping,render(){renders++;}};
  animateCamera(view,new T.Vector3(1,0,1),5,1,()=>{done++;});
  for(let i=0;i<4;i++){clock+=C.easeMs/3;tick();}
  assert.equal(done,1,'the ease lands');assert.equal(view.cameraTransition,false);
  if(looping)assert.equal(renders,0,'the loop draws each step');else assert.ok(renders>=2,'without a loop each step renders, as before: '+renders);
 }
});
await test('mounted transitions both directions and top-down blends inside the ease',async()=>{
 const v=await mounted();try{
  const l=v.levels;assert.equal(l.snapshot().level,'house');assert.equal(v.controls.enablePan,false);
  l.go({building:'main'});settle(v);assert.equal(l.snapshot().level,'building');assert.equal(v.controls.enableRotate,true);
  const start=v.camera.position.clone();l.go({building:'main',floor:'L1'});clock+=200;tick();
  assert.ok(start.distanceTo(v.camera.position)>.1);assert.equal(v.cameraTransition,true);
  settle(v);assert.equal(l.snapshot().level,'floor');assert.equal(v.controls.enableRotate,false);
  const axis=v.camera.position.clone().sub(v.controls.target).normalize();assert.ok(axis.y>.9999);
  assert.equal(v.groups.levels['main:L2'].visible,false);assert.equal(v.groups.levels['annex:L1'].visible,true);
  l.go({building:'main',room:'kitchen'});settle(v);assert.equal(l.snapshot().room,'kitchen');
  l.up();settle(v);assert.equal(l.snapshot().level,'floor');l.up();settle(v);assert.equal(l.snapshot().level,'building');
  l.up();settle(v);assert.equal(l.snapshot().level,'house');assert.equal(v.groups.roof.visible,true);
 }finally{v.dispose();}
});
await test('one building omits House, one floor skips icons but every room remains reachable',async()=>{
 const v=await mounted([building('only',[0,0],false)]);try{
  assert.equal(v.levels.snapshot().level,'floor');assert.deepEqual(v.levels.path().map(p=>p.text),['only','1st floor']);
  assert.equal(document.querySelectorAll('.twin-level-targets button').filter(b=>shown(b)).length,0);
  v.levels.go({building:'only',room:'kitchen'});settle(v);v.levels.up();settle(v);
  assert.equal(v.levels.snapshot().level,'floor');assert.equal(v.levels.up(),false);
 }finally{v.dispose();}
 const w=await mounted([building('only')]);try{assert.equal(w.levels.snapshot().level,'building');w.levels.down();settle(w);assert.equal(w.levels.snapshot().floor,'L1');}finally{w.dispose();}
});
await test('zoom commit, bounded zoom, spring-back and no room at pinch centre',async()=>{
 const v=await mounted();try{
  const l=v.levels;assert.equal(l.zoomEnd(.95),'stay');assert.equal(l.zoomEnd(.75),'spring');settle(v);
  assert.equal(l.snapshot().level,'house');assert.equal(l.zoomEnd(.65),'down');settle(v);
  l.go({building:'main'},{immediate:true});assert.equal(l.zoomEnd(.65),'down');settle(v);assert.equal(l.snapshot().level,'floor');
  const oldPick=v.pick,oldFloor=v.floorAt;v.pick=()=>null;v.floorAt=()=>[100,100];
  assert.equal(l.zoomEnd(.6,[700,450]),'spring');settle(v);assert.equal(l.snapshot().level,'floor');
  v.pick=()=>({kind:'room',building:'main',id:'kitchen'});assert.equal(l.zoomEnd(.6,[700,450]),'down');settle(v);
  assert.equal(l.snapshot().room,'kitchen');v.camera.fov=100;assert.equal(l.zoomEnd(),'up');settle(v);assert.equal(l.snapshot().level,'floor');
  assert.equal(l.zoomEnd(1.5),'up');settle(v);assert.equal(l.snapshot().level,'building');
  v.pick=oldPick;v.floorAt=oldFloor;
 }finally{v.dispose();}
});
await test('first person replaces swipe API and restores orbit projection on exit',async()=>{
 const exports=await import(file('static/twin/levels.js'));assert.equal(exports.roomNeighbour,undefined);
 const b=building('main');b.rotation=90;b.base=2;b.rooms[0].floor_offset_ft=-1.5;
 const v=await mounted([b],{terraces:[{polygon:rect(-30,-10,60,60),height:4,blend:0}]});try{
  const l=v.levels;assert.equal(l.swipe,undefined);l.go({building:b.id,room:'kitchen'},{immediate:true});
  const eye=eyePoint(b.rooms[0].polygon),a=Math.PI/2,FT=.3048;
  assert.ok(Math.abs(v.camera.position.x/FT-(Math.cos(a)*eye[0]-Math.sin(a)*eye[1]))<.01);
  assert.ok(Math.abs(-v.camera.position.z/FT-(Math.sin(a)*eye[0]+Math.cos(a)*eye[1]))<.01);
  assert.ok(Math.abs(v.camera.position.y/FT-(b.base+roomFloor(b.levels[0],b.rooms[0])+buildingGround(v.plan,b)+5.33))<.01);
  assert.equal(v.camera.fov,60);assert.equal(v.camera.near,.05);assert.equal(v.controls.enableRotate,false);assert.equal(v.controls.enableZoom,false);
  assert.equal(v.state.camera,'orbit');assert.equal(v.state.view,'ext');assert.equal(v.groups.roof.visible,true);
  const saved=l.save();l.go({building:b.id,floor:'L1'},{immediate:true});
  assert.equal(v.camera.fov,38);assert.equal(v.camera.near,.1);assert.ok(v.camera.position.clone().sub(v.controls.target).normalize().y>.9999);
  l.restore(saved);assert.equal(v.camera.fov,60);assert.equal(l.snapshot().room,'kitchen');assert.equal(v.cameraTransition,false);
 }finally{v.dispose();}
});
await test('door buttons glide to the next room and clear at every parent level',async()=>{
 const v=await mounted();try{
  const l=v.levels;l.go({building:'main',room:'kitchen'},{immediate:true});
  const button=document.querySelector('[data-level-link]');assert.ok(button);assert.equal(button.textContent,'Hall');assert.equal(button.getAttribute('aria-label'),'Go to Hall');
  await click(button);clock+=1000;tick();v.render();assert.equal(l.snapshot().room,'hall');assert.equal(v.camera.fov,60);
  const dir=v.camera.getWorldDirection(new T.Vector3());assert.ok(dir.x<-.7,'faces through door');
  for(const next of [{building:'main',floor:'L1'},{building:'main'},{level:'house'}]){
   l.go(next,{immediate:true});assert.equal(document.querySelectorAll('[data-level-link]').length,0);
  }
 }finally{v.dispose();}
});
await test('indoor arrows sit between 3 ft and 15 degrees below the eye, so near ones stay in view',async()=>{
 const v=await mounted();try{
  v.levels.go({building:'main',room:'kitchen'},{immediate:true});
  const eye=v.camera.position.clone(),floor=eye.y/.3048-5.33;
  const arrows=v.scene.getObjectByName('level-targets').children.filter(o=>o.isSprite&&o.material.depthTest);assert.ok(arrows.length);
  for(const a of arrows){
   const d=Math.hypot(a.position.x-eye.x,a.position.z-eye.z),drop=Math.atan2(eye.y-a.position.y,d)*180/Math.PI;
   assert.ok(drop<=15.001,'at most 15 degrees below the eye: '+drop);assert.ok(a.position.y/.3048>=floor+3-1e-6,'never under 3 ft');
   assert.ok(Math.abs(drop-15)<.001||Math.abs(a.position.y/.3048-floor-3)<1e-6,'3 ft unless that falls past 15 degrees');
  }
 }finally{v.dispose();}
});
await test('yard outside door enters first person, cancellation commits the destination',async()=>{
 const b=building('main');b.openings.push({id:'outside',wall:'L1w0',kind:'door',at:22,width:3,sill:0,head:7});
 const v=await mounted([b],{yard_rooms:[{id:'yard',name:'Yard',polygon:rect(0,-20,30,20)}]});try{
  v.levels.go({room:'yard'},{immediate:true});const button=document.querySelector('[data-level-link]');assert.ok(button);assert.equal(button.textContent,'Kitchen');
  await click(button);v.cancelCameraMotion();assert.equal(v.levels.snapshot().room,'kitchen');assert.equal(v.camera.fov,60);assert.equal(v.camera.near,.05);
  const forward=v.camera.getWorldDirection(new T.Vector3());assert.ok(forward.z<-.7);
 }finally{v.dispose();}
});
await test('yard glide starts at the orbit camera and eases FOV before landing the near plane',async()=>{
 const b=building('main');b.openings.push({id:'outside',wall:'L1w0',kind:'door',at:22,width:3,sill:0,head:7});
 const v=await mounted([b],{yard_rooms:[{id:'yard',polygon:rect(0,-20,30,20)}]});try{
  v.levels.go({room:'yard'},{immediate:true});const before=v.camera.position.clone(),fov=v.camera.fov,near=v.camera.near;
  await click(document.querySelector('[data-level-link]'));clock+=1;tick();v.render();
  assert.ok(v.camera.position.distanceTo(before)<.03,'first frame stays within 3 cm of the orbit eye');
  clock+=299;tick();v.render();assert.ok(v.camera.fov>fov&&v.camera.fov<60);assert.equal(v.camera.near,near);
  clock+=1000;tick();v.render();assert.equal(v.camera.fov,60);assert.equal(v.camera.near,C.fpNear);
 }finally{v.dispose();}
});
await test('fp zoom-out keeps the effective FOV continuous and lands at the orbit projection',async()=>{
 const v=await mounted();try{
  const l=v.levels;l.go({building:'main',room:'kitchen'},{immediate:true});v.camera.fov=89;v.camera.updateProjectionMatrix();
  assert.equal(l.zoomEnd(),'up');clock+=1;tick();
  const effective=2*Math.atan(Math.tan(v.camera.fov*Math.PI/360)/v.camera.zoom)*180/Math.PI;
  assert.ok(Math.abs(effective-89)<.5,'first exit frame retains fp effective FOV: '+effective);
  settle(v);assert.equal(v.camera.zoom,1);assert.equal(v.camera.fov,38);assert.equal(v.camera.near,.1);
 }finally{v.dispose();}
});
for(const interruption of ['wheel','controls start'])await test(`cancelled fp exit restores orbit zoom after ${interruption}`,async()=>{
 const v=await mounted();try{
  const l=v.levels;l.go({building:'main',room:'kitchen'},{immediate:true});
  l.go({building:'main',floor:'L1'});clock+=100;tick();
  assert.ok(v.camera.zoom<1,'exit is still easing its zoom');
  if(interruption==='wheel')await fire(v.renderer3.domElement,'wheel',{clientX:500,clientY:400,deltaY:1});
  else v.controls.dispatchEvent({type:'start'});
  assert.equal(v.cameraTransition,false);settle(v);
  assert.equal(v.camera.zoom,1);assert.equal(v.camera.fov,38);assert.equal(v.camera.near,.1);
  const projected=new T.PerspectiveCamera(38,v.camera.aspect,.1,v.camera.far);
  assert.ok(v.camera.projectionMatrix.equals(projected.projectionMatrix),'cancel updates the projection matrix');
 }finally{v.dispose();}
});
const effectiveFov=cam=>2*Math.atan(Math.tan(cam.fov*Math.PI/360)/cam.zoom)*180/Math.PI;
for(const replacement of ['House','flight'])await test(`${replacement} replaces an fp exit continuously and settles at orbit zoom`,async()=>{
 const v=await mounted();try{
  const l=v.levels,cam=v.camera;
  l.go({building:'main',room:'kitchen'},{immediate:true});
  l.go({building:'main',floor:'L1'});clock+=100;tick();
  const before=effectiveFov(cam),position=cam.position.clone();assert.ok(cam.zoom<1);
  if(replacement==='House')l.go({level:'house'});
  else {
   const {animateCamera}=await import(file('static/twin/levels.js'));
   animateCamera(v,v.controls.target.clone(),cam.position.distanceTo(v.controls.target));
  }
  assert.ok(Math.abs(effectiveFov(cam)-before)<.5,'replacement preserves effective FOV');
  assert.ok(cam.position.distanceTo(position)<1e-8,'replacement preserves position');
  clock+=1;tick();assert.ok(Math.abs(effectiveFov(cam)-before)<.5,'first frame stays continuous');
  settle(v);assert.equal(cam.fov,38);assert.equal(cam.near,.1);assert.equal(cam.zoom,1);
  if(replacement==='House')assert.equal(l.snapshot().level,'house');
 }finally{v.dispose();}
});
await test('stop during an fp exit restores orbit zoom and projection',async()=>{
 const v=await mounted();try{
  v.levels.go({building:'main',room:'kitchen'},{immediate:true});
  v.levels.go({building:'main',floor:'L1'});clock+=100;tick();assert.ok(v.camera.zoom<1);
  v.levels.stop();settle(v);
  assert.equal(v.camera.fov,38);assert.equal(v.camera.near,.1);assert.equal(v.camera.zoom,1);
  assert.ok(v.camera.projectionMatrix.equals(new T.PerspectiveCamera(38,v.camera.aspect,.1,v.camera.far).projectionMatrix));
 }finally{v.dispose();}
});
await test('path chip during Floor-to-room entry preserves position and effective FOV',async()=>{
 const v=await mounted();try{
  const l=v.levels,cam=v.camera;l.go({building:'main',floor:'L1'},{immediate:true});
  l.go({building:'main',room:'kitchen'});clock+=100;tick();
  const position=cam.position.clone(),before=effectiveFov(cam);
  await click(document.querySelector('[data-path-level="floor"]'));
  assert.ok(cam.position.distanceTo(position)<1e-8,'replaced entry must not land at the room eye');
  assert.ok(Math.abs(effectiveFov(cam)-before)<.5);
  settle(v);assert.equal(l.snapshot().level,'floor');assert.equal(l.snapshot().floor,'L1');
  assert.equal(cam.fov,38);assert.equal(cam.near,.1);assert.equal(cam.zoom,1);
 }finally{v.dispose();}
});
await test('room click during an exit folds zoom into FOV without a hand-off jump',async()=>{
 const v=await mounted();try{
  const l=v.levels,cam=v.camera;l.go({building:'main',room:'kitchen'},{immediate:true});
  l.go({building:'main',floor:'L1'});clock+=100;tick();
  const before=effectiveFov(cam),position=cam.position.clone();assert.ok(cam.zoom<1);
  const pick=v.pick;v.pick=()=>({kind:'room',building:'main',id:'hall'});
  assert.equal(l.tap({clientX:500,clientY:400}),true);v.pick=pick;
  assert.ok(Math.abs(effectiveFov(cam)-before)<.5,'room re-entry preserves effective FOV');
  assert.ok(cam.position.distanceTo(position)<1e-8);assert.equal(cam.zoom,1);
  clock+=1;tick();assert.ok(Math.abs(effectiveFov(cam)-before)<.5);
  settle(v);assert.equal(l.snapshot().room,'hall');assert.equal(cam.fov,60);assert.equal(cam.near,C.fpNear);assert.equal(cam.zoom,1);
 }finally{v.dispose();}
});
await test('House navigation during a yard glide restores orbit projection with one level event',async()=>{
 const b=building('main');b.openings.push({id:'outside',wall:'L1w0',kind:'door',at:22,width:3,sill:0,head:7});
 const v=await mounted([b],{yard_rooms:[{id:'yard',polygon:rect(0,-20,30,20)}]});try{
  v.levels.go({room:'yard'},{immediate:true});
  let changes=0;v.renderer3.domElement.parentElement.addEventListener('twinlevelchange',()=>changes++);
  await click(document.querySelector('[data-level-link]'));clock+=300;tick();
  const fromFov=v.camera.fov;assert.ok(fromFov>38&&fromFov<60);
  v.levels.go({level:'house'});
  assert.equal(v.camera.fov,38);assert.equal(v.camera.near,.1);
  const effective=2*Math.atan(Math.tan(v.camera.fov*Math.PI/360)/v.camera.zoom)*180/Math.PI;
  assert.ok(Math.abs(effective-fromFov)<1e-8,'replacing the glide preserves effective FOV');
  settle(v);assert.equal(v.camera.fov,38);assert.equal(v.camera.zoom,1);assert.equal(v.camera.near,.1);
  assert.equal(v.levels.snapshot().level,'house');assert.equal(changes,1);
 }finally{v.dispose();}
});
await test('stale arrow clicks cannot restart a glide or emit a second room event',async()=>{
 const v=await mounted();try{
  const l=v.levels;l.go({building:'main',room:'kitchen'},{immediate:true,face:[-1,0]});l.draw();tick();l.draw();
  const button=document.querySelector('[data-level-link]');assert.equal(button.hidden,false);
  let changes=0;v.renderer3.domElement.parentElement.addEventListener('twinlevelchange',()=>changes++);
  await click(button);l.draw();assert.equal(button.hidden,true,'buttons hide as soon as motion starts');
  clock+=200;tick();l.draw();
  await click(button);const landed=v.camera.position.clone();clock+=1000;tick();v.render();
  assert.equal(changes,1);assert.equal(l.snapshot().room,'hall');assert.ok(v.camera.position.distanceTo(landed)<1e-8);
 }finally{v.dispose();}
});
await test('path-chip navigation replaces an arrow glide with exactly one level event',async()=>{
 const v=await mounted();try{
  v.levels.go({building:'main',room:'kitchen'},{immediate:true});
  await click(document.querySelector('[data-level-link]'));clock+=200;tick();
  let changes=0;v.renderer3.domElement.parentElement.addEventListener('twinlevelchange',()=>changes++);
  await click(document.querySelector('[data-path-level="floor"]'));settle(v);
  assert.equal(changes,1);assert.equal(v.levels.snapshot().level,'floor');
 }finally{v.dispose();}
});
await test('fp save and restore retain the dragged look and selected FOV on the next draw',async()=>{
 const v=await mounted();try{
  const l=v.levels,canvas=v.renderer3.domElement;v.controls.rotateSpeed=1;
  l.go({building:'main',room:'kitchen'},{immediate:true});
  await fire(canvas,'pointerdown',{button:0,pointerId:1,pointerType:'mouse',clientX:500,clientY:400});
  await fire(canvas,'pointermove',{pointerId:1,pointerType:'mouse',clientX:580,clientY:440});
  await fire(canvas,'pointerup',{pointerId:1,pointerType:'mouse',clientX:580,clientY:440});
  await fire(canvas,'wheel',{clientX:580,clientY:440,deltaY:100});l.zoomEnd();
  const saved=l.save(),look=v.camera.quaternion.clone(),fov=v.camera.fov;
  assert.ok(Number.isFinite(saved.yaw)&&Number.isFinite(saved.pitch));assert.equal(saved.fov,fov);
  l.go({building:'main',floor:'L1'},{immediate:true});l.restore(saved);v.controls.update();l.draw();
  assert.ok(v.camera.quaternion.angleTo(look)<1e-7);assert.equal(v.camera.fov,fov);
  assert.equal(l.save().yaw,saved.yaw);assert.equal(l.save().pitch,saved.pitch);
 }finally{v.dispose();}
});
await test('fp save and restore clamp an overshot FOV to its normal range',async()=>{
 const v=await mounted();try{
  const l=v.levels;
  for(const [fov,expected] of [[85,75],[20,30]]){
   l.go({building:'main',room:'kitchen'},{immediate:true});v.camera.fov=fov;v.camera.updateProjectionMatrix();
   const saved=l.save();l.go({building:'main',floor:'L1'},{immediate:true});l.restore(saved);l.draw();
   assert.equal(v.camera.fov,expected);assert.equal(l.snapshot().room,'kitchen');
  }
 }finally{v.dispose();}
});
await test('Floor to room entry preserves the top-down pitch on its first frame',async()=>{
 const v=await mounted();try{
  const l=v.levels;l.go({building:'main',floor:'L1'},{immediate:true});
  const before=new T.Euler().setFromQuaternion(v.camera.quaternion,'YXZ').x;
  assert.ok(before<-89*Math.PI/180,'starts from the top view');
  l.go({building:'main',room:'kitchen'});clock+=17;tick();v.render();
  const first=new T.Euler().setFromQuaternion(v.camera.quaternion,'YXZ').x;
  assert.ok(Math.abs(first-before)<Math.PI/180,'first frame stays within one degree of the top view');
  settle(v);assert.ok(Math.abs(new T.Euler().setFromQuaternion(v.camera.quaternion,'YXZ').x)<1e-8);
 }finally{v.dispose();}
});
await test('entry keeps orbit near until landing and cancellation clamps a top-down look',async()=>{
 const v=await mounted();try{
  const l=v.levels;l.go({building:'main',floor:'L1'},{immediate:true});
  l.go({building:'main',room:'kitchen'});assert.equal(v.camera.near,.1);
  clock+=1;tick();assert.equal(v.camera.near,.1);v.cancelCameraMotion();l.draw();
  const e=new T.Euler().setFromQuaternion(v.camera.quaternion,'YXZ');
  assert.ok(Math.abs(e.x)<=85*Math.PI/180+1e-10);assert.equal(v.camera.near,C.fpNear);
 }finally{v.dispose();}
});
await test('right, middle and disabled orbit pointerdowns preserve camera motion; fp input still cancels',async()=>{
 const v=await mounted();try{
  const l=v.levels,canvas=v.renderer3.domElement;
  for(const [button,enabled] of [[1,true],[2,true],[0,false]]){
   l.go({building:'main'});v.controls.enabled=enabled;
   await fire(canvas,'pointerdown',{button,pointerId:1,pointerType:'mouse',clientX:500,clientY:400});
   assert.equal(v.cameraTransition,true);v.controls.enabled=true;settle(v);
  }
  l.go({building:'main',room:'kitchen'});assert.equal(v.cameraTransition,true);
  await fire(canvas,'pointerdown',{button:0,pointerId:2,pointerType:'mouse',clientX:500,clientY:400});
  assert.equal(v.cameraTransition,false);assert.equal(l.snapshot().room,'kitchen');
  await fire(canvas,'pointerup',{pointerId:2,pointerType:'mouse',clientX:520,clientY:400});
 }finally{v.dispose();}
});
await test('door waypoint uses its source floor offset, including levels without elevation',async()=>{
 for(const missing of [false,true]){
  const b=building('main');
  b.rooms.find(r=>r.id==='hall').floor_offset_ft=-2;
  const v=await mounted([b]);try{
   // Exercise path lookup without rebuilding unrelated geometry with an omitted elevation.
   if(missing)delete v.plan.buildings[0].levels[0].elevation;
   v.levels.go({building:'main',room:'hall'},{immediate:true});
   await click(document.querySelector('[data-level-link]'));clock+=300;tick();
   assert.ok(Math.abs(v.camera.position.y/.3048-(C.eyeFeet-2))<1e-8,'source offset lasts until the doorway');
   clock+=1000;tick();assert.equal(v.levels.snapshot().room,'kitchen');
   assert.ok(Math.abs(v.camera.position.y/.3048-C.eyeFeet)<1e-8);
  }finally{v.dispose();}
 }
});
await test('arrow commit renders once with the preserved FOV, with or without a running loop',async()=>{
 for(const looping of [true,false]){
  const v=await mounted();try{
   v.levels.go({building:'main',room:'kitchen'},{immediate:true});v.camera.fov=70;
   await click(document.querySelector('[data-level-link]'));
   v.looping=looping;const render=v.render,seen=[];v.render=()=>{seen.push(v.camera.fov);};
   clock+=1000;tick();v.render=render;
   assert.deepEqual(seen,[70]);assert.equal(v.levels.snapshot().room,'hall');
  }finally{v.dispose();}
 }
});
await test('stop mid-glide neither commits a level nor rebuilds arrows during teardown',async()=>{
 const v=await mounted();try{
  const l=v.levels;l.go({building:'main',room:'kitchen'},{immediate:true});
  await click(document.querySelector('[data-level-link]'));clock+=200;tick();
  const root=v.scene.getObjectByName('level-targets'),add=root.add;let adds=0,changes=0;
  root.add=function(...items){adds+=items.length;return add.apply(this,items);};
  v.renderer3.domElement.parentElement.addEventListener('twinlevelchange',()=>changes++);
  l.stop();settle(v);
  assert.equal(changes,0);assert.equal(adds,0);assert.equal(l.snapshot().room,'kitchen');
  assert.equal(v.cameraTransition,false);assert.equal(document.querySelectorAll('[data-level-link]').length,0);
 }finally{v.dispose();}
});
await test('entry uses a quaternion glide; cancellation lands inside and preserves the current look',async()=>{
 const v=await mounted();try{
  const l=v.levels,from=v.camera.position.clone(),q=v.camera.quaternion.clone();
  l.go({building:'main',room:'kitchen'});clock+=300;tick();v.render();
  assert.equal(v.cameraTransition,true);assert.ok(v.camera.position.distanceTo(from)>.1);assert.ok(v.camera.fov>38&&v.camera.fov<60);
  const current=v.camera.quaternion.clone();v.cancelCameraMotion();
  assert.equal(v.cameraTransition,false);assert.equal(v.camera.fov,60);
  assert.ok(v.camera.quaternion.angleTo(current)<1e-7);assert.ok(Math.abs(v.camera.position.y/.3048-5.33)<.01);
  const at=v.camera.position.clone();v.controls.update();l.draw();assert.ok(at.distanceTo(v.camera.position)<1e-8);
  assert.ok(Math.abs(v.camera.position.distanceTo(v.controls.target)-1)<1e-8);
 }finally{v.dispose();}
});
await test('stair arrows use level heights, keep FOV on a room glide, and reverse down',async()=>{
 const b=building('main');b.base=3;b.stairs=[{id:'stair',level:'L1',to_level:'L2',from:[20,5],to:[20,15],width:3,rise_to:10,risers:16,style:'solid'}];
 const v=await mounted([b]);try{
  v.levels.go({building:b.id,room:'kitchen'},{immediate:true});v.camera.fov=70;
  const button=document.querySelector('[aria-label="Up to Bedroom"]');assert.ok(button);
  await click(button);clock+=1000;tick();v.render();assert.equal(v.levels.snapshot().room,'bed');assert.equal(v.camera.fov,70);
  assert.ok(Math.abs(v.camera.position.y/.3048-(13+5.33))<.01);
  const down=document.querySelector('[aria-label="Down to Kitchen"]');assert.ok(down);await click(down);v.cancelCameraMotion();
  assert.equal(v.levels.snapshot().room,'kitchen');assert.ok(Math.abs(v.camera.position.y/.3048-(3+5.33))<.01);
 }finally{v.dispose();}
});
await test('arrow labels are depth occluded and settled frames never repeat occlusion rays',async()=>{
 const v=await mounted();const original=T.Raycaster.prototype.set;let rays=0;
 try{
  v.levels.go({building:'main',room:'kitchen'},{immediate:true,face:[-1,0]});v.scene.updateMatrixWorld(true);v.levels.draw();tick();v.levels.draw();
  const button=document.querySelector('[data-level-link]');assert.equal(button.hidden,false);
  T.Raycaster.prototype.set=function(...args){rays++;return original.apply(this,args);};
  for(let i=0;i<60;i++){v.controls.update();v.levels.draw();}assert.equal(rays,0);
  const arrow=v.scene.getObjectByName('level-targets').children.find(o=>o.material.depthTest);
  assert.equal(arrow.material.depthWrite,false);assert.equal(arrow.material.fog,false);assert.equal(arrow.renderOrder,21);
  const blocker=new T.Mesh(new T.BoxGeometry(.3,2,2),new T.MeshBasicMaterial());
  blocker.position.copy(v.camera.position).lerp(arrow.position,.5);v.groups.levels['main:L1'].worldToLocal(blocker.position);v.groups.levels['main:L1'].add(blocker);v.scene.updateMatrixWorld(true);
  v.camera.position.z+=.001;v.levels.draw();assert.equal(rays,0,'no rays on a moving frame');assert.equal(button.hidden,true,'untested button hidden');tick();v.levels.draw();assert.equal(rays,1);assert.equal(button.hidden,true,'blocker hides HTML button');assert.equal(arrow.visible,true,'sprite keeps depth testing');
  const n=rays;v.levels.draw();assert.equal(rays,n);
  blocker.removeFromParent();blocker.geometry.dispose();blocker.material.dispose();
 }finally{T.Raycaster.prototype.set=original;v.dispose();}
});
await test('look drags and FOV changes issue no occlusion rays; translating the eye does',async()=>{
 const v=await mounted(),original=T.Raycaster.prototype.set;let rays=0;
 try{
  v.controls.rotateSpeed=1;const l=v.levels,canvas=v.renderer3.domElement;
  l.go({building:'main',room:'kitchen'},{immediate:true,face:[-1,0]});v.scene.updateMatrixWorld(true);l.draw();tick();l.draw();
  T.Raycaster.prototype.set=function(...args){rays++;return original.apply(this,args);};
  const position=v.camera.position.clone(),look=v.camera.quaternion.clone();
  await fire(canvas,'pointerdown',{button:0,pointerId:1,pointerType:'mouse',clientX:500,clientY:400});
  for(let i=1;i<=30;i++){
   await fire(canvas,'pointermove',{pointerId:1,pointerType:'mouse',clientX:500+i,clientY:400+i});l.draw();
  }
  await fire(canvas,'pointerup',{pointerId:1,pointerType:'mouse',clientX:530,clientY:430});
  assert.ok(v.camera.quaternion.angleTo(look)>.01);assert.ok(v.camera.position.equals(position));
  assert.equal(rays,0,'look drags issue no occlusion rays');
  for(let i=0;i<30;i++){v.camera.fov=40+i;v.camera.updateProjectionMatrix();l.draw();}
  assert.equal(rays,0,'FOV changes issue no occlusion rays');
  v.camera.position.z+=.001;l.draw();assert.equal(rays,0,'translation defers rays');tick();l.draw();assert.equal(rays,1,'one settled ray');
  for(let i=0;i<20;i++){tick();l.draw();}const n=rays;
  v.renderer3.domElement.parentElement.dispatchEvent(new CustomEvent('twinlevelrebuilt'));
  tick();l.draw();assert.equal(rays,n+1,'scene change retests');
 }finally{T.Raycaster.prototype.set=original;v.dispose();}
});
await test('attention is visible at every level; ordinary devices only inside the selected room',()=>{
 const row={building:'main',room:'kitchen',look:'off'};
 for(const level of ['house','building','floor','room']){
  const s={level,building:'main',floor:'L1',room:'kitchen'};
  assert.equal(deviceAtLevel(s,row),level==='room');assert.equal(deviceAtLevel(s,{...row,look:'attention'}),true);
  assert.equal(deviceAtLevel(s,{...row,building:'annex'}),false);
 }
});
await test('path chip text and actual button jumps',async()=>{
 const v=await mounted();try{
  v.levels.go({building:'main',room:'bed'},{immediate:true});
  assert.equal(textOf(document.getElementById('twin-path')),'House \u203a Main House \u203a 2nd floor \u203a Bedroom');
  await click(document.querySelector('[data-path-level="floor"]'));settle(v);assert.equal(v.levels.snapshot().floor,'L2');
  await click(document.querySelector('[data-path-level="building"]'));settle(v);assert.equal(v.levels.snapshot().level,'building');
  await click(document.querySelector('[data-path-level="house"]'));settle(v);assert.equal(v.levels.snapshot().level,'house');
 }finally{v.dispose();}
});
await test('actual building and floor icon buttons navigate without HA; textures are cached',async()=>{
 const v=await mounted();try{
  await click(document.querySelector('[data-level-building="main"]:not([data-level-floor])'));settle(v);
  assert.equal(v.levels.snapshot().level,'building');
  await click(document.querySelector('[data-level-building="main"][data-level-floor="L1"]'));settle(v);
  assert.equal(v.levels.snapshot().level,'floor');
  const sprites=v.scene.getObjectByName('level-targets').children;const floor=sprites.filter(o=>o.material.map===sprites[1].material.map);
  assert.ok(floor.length>=3,'all floors share the cached texture');
 }finally{v.dispose();}
});
await test('level round trips retain every geometry and material identity',async()=>{
 const v=await mounted();try{
  const before=[];v.scene.traverse(o=>{if(o.geometry||o.material)before.push([o,o.geometry,o.material]);});
  for(let i=0;i<2;i++)for(const state of [{building:'main'},{building:'main',floor:'L1'},{building:'main',room:'kitchen'},{building:'main',floor:'L2'},{level:'house'}]){v.levels.go(state);settle(v);}
  before.forEach(([o,g,m])=>{assert.equal(o.geometry,g);assert.equal(o.material,m);});
 }finally{v.dispose();}
});
await test('world-space ground probe supplies the camera required by building sprites',async()=>{
 const v=await mounted();try{
  v.scene.updateMatrixWorld(true);v.camera.updateMatrixWorld(true);
  const ray=new T.Raycaster();ray.camera=v.camera;
  ray.set(new T.Vector3(200*.3048,200,0),new T.Vector3(0,-1,0));
  assert.doesNotThrow(()=>ray.intersectObject(v.scene,true));
 }finally{v.dispose();}
});
finish();
"""
BOOT = PRELUDE + r"""
// A wall template has session-only preview controls. Execute the actual
// swallowed-exception entry point, not merely mountTwin or a source search.
for(const id of ['twin-canvas','twin-status','twin-tier','twin-glance-home','twin-controls','twin-idle','twin-idle-clock','twin-idle-next','twin-idle-weather','twin-time-preview','twin-preview-gear']){
 const node=new Element();node.id=id;node.style.setProperty=()=>{};document.body.append(node);
}
document.getElementById=id=>document.querySelector('#'+id);
const previews=[];
window.chfOpenSettings=(...args)=>previews.push(args);
for(const time of ['now','day','night']){const b=new Element('button');b.dataset.time=time;document.getElementById('twin-time-preview').append(b);}
location.search='?test=1&tier=low&panel=true&kiosk=true';
const outline=[[0,0],[30,0],[30,20],[0,20]],b={id:'b',name:'House',position:[0,0],levels:[{id:'L1',elevation:0,ceiling:8,outline}],
 rooms:[{id:'r',name:'Room',level:'L1',polygon:outline}],walls:[],openings:[],lights:[],roof:{sections:[]}};
globalThis.fetch=async path=>String(path).endsWith('api/house/twin/plants')?new Response(JSON.stringify({revision:0,species:{}}))
 :String(path).endsWith('api/house/twin')?{ok:true,json:async()=>({plan:{buildings:[b],site:{},materials:{}},kit_id:'kit'})}
 :String(path).includes('api/house/twin/kit/')?{ok:true,json:async()=>({materials:{}})}:{ok:false,status:503,json:async()=>({available:false})};
await import(file('static/twin/twin_view.js'));
await new Promise(resolve=>setTimeout(resolve,50));
await test('actual wall boot survives absent HA and starts idle/glance/navigation',()=>{
 assert.equal(document.getElementById('twin-status').hidden,true,document.getElementById('twin-status').textContent);
 assert.equal(window.__twin?.ready,true);assert.ok(window.__twin.idle);assert.ok(window.__twin.glance);
 assert.equal(window.__twin.levels.snapshot().level,'floor');
});
await test('wall preview opener and all three controls run without HA',async()=>{
 await click(document.getElementById('twin-preview-gear'));assert.deepEqual(previews,[['twin','twin-time-preview']]);
 for(const time of ['day','night','now']){
  await click(document.querySelector(`[data-time="${time}"]`));assert.equal(window.__twin.state.time,time);
  for(const button of document.querySelectorAll('[data-time]'))assert.equal(button.getAttribute('aria-pressed'),String(button.dataset.time===time));
 }
});
window.dispatchEvent(new Event('pagehide'));finish();
"""
GESTURES = r"""
const {OrbitControls} = await import('three/addons/controls/OrbitControls.js');
const {createLevels,LEVEL_TUNING:C} = await import(file('static/twin/levels.js'));
const t=await rig({devices:[{device_id:'a',name:'Lamp',kind:'light',entity_id:'light.a',state:'off',at:[0,0,2]}]});
const outline=[[-40,-10],[40,-10],[40,20],[-40,20]];
t.view.plan.buildings[0].levels.push({id:'L2',elevation:10,ceiling:9,outline});
t.view.plan.buildings[0].levels[0].outline=outline;
t.view.plan.buildings[0].rooms=[{id:'r',level:'L1',polygon:[[0,-10],[40,-10],[40,20],[0,20]]},{id:'left',level:'L1',polygon:[[-40,-10],[0,-10],[0,20],[-40,20]]}];
t.view.plan.buildings.push({...structuredClone(t.view.plan.buildings[0]),id:'annex',position:[100,0]});
t.camera.up.set(0,1,0);t.view.state={view:'ext'};
t.view.controls=new OrbitControls(t.camera,t.canvas);
t.view.levels=createLevels(t.view,{host:t.host,visibility:key=>{t.view.state.view=key;}});
const l=t.view.levels, controls=t.view.controls;
let passed=0,total=0;
async function check(name,fn){total++;try{await fn();passed++;console.log('  ok   '+name);}catch(e){console.error('  FAIL '+name,e);}}
const wheel=deltaY=>t.canvas.dispatchEvent(new MouseEvent('wheel',{bubbles:true,cancelable:true,clientX:700,clientY:500,deltaY,deltaMode:0}));
const pointer=(type,id,x,y)=>t.canvas.dispatchEvent(new PointerEvent(type,{bubbles:true,cancelable:true,pointerId:id,pointerType:'touch',isPrimary:id===1,clientX:x,clientY:y,pageX:x,pageY:y,button:0}));
await check('real OrbitControls wheel springs below threshold then commits down and up',async()=>{
 l.go({building:'b'},{immediate:true});const fitted=l.distance();
 wheel(-400);await wait(650);assert.equal(l.snapshot().level,'building');
 assert.ok(Math.abs(t.camera.position.distanceTo(controls.target)/fitted-.85)<.001);
 l.go({building:'b'},{immediate:true});wheel(-1000);await wait(650);assert.equal(l.snapshot().level,'floor');
 wheel(1000);await wait(650);assert.equal(l.snapshot().level,'building');
});
await check('real touch pinch commits once at gesture end and retains OrbitControls',async()=>{
 l.go({building:'b'},{immediate:true});
 pointer('pointerdown',1,650,500);pointer('pointerdown',2,750,500);
 pointer('pointermove',1,580,500);pointer('pointermove',2,820,500);
 assert.equal(l.snapshot().level,'building');
 pointer('pointerup',2,820,500);pointer('pointerup',1,580,500);await wait(450);
 assert.equal(l.snapshot().level,'floor');assert.equal(t.view.controls,controls);assert.equal(controls.enablePan,false);
});
await check('House drag orbits without pan and Floor drag leaves the pose unchanged',async()=>{
 l.go({level:'house'},{immediate:true});const start=t.camera.position.clone(),target=controls.target.clone();
 const mouse=(type,x,y)=>t.canvas.dispatchEvent(new PointerEvent(type,{bubbles:true,cancelable:true,pointerType:'mouse',pointerId:8,clientX:x,clientY:y,pageX:x,pageY:y,button:0}));
 mouse('pointerdown',700,500);mouse('pointermove',800,520);mouse('pointerup',800,520);
 assert.ok(start.distanceTo(t.camera.position)>.01);assert.ok(target.equals(controls.target));
 l.go({building:'b',floor:'L1'},{immediate:true});const before=t.camera.position.clone();
 mouse('pointerdown',700,500);mouse('pointermove',800,520);mouse('pointerup',800,520);
 assert.ok(before.equals(t.camera.position));assert.equal(l.snapshot().level,'floor');
});
await check('real mouse and touch route ground overflow to tilt and unwind before raising the orbit',async()=>{
 for(const pointerType of ['mouse','touch']){
  l.go({level:'house'},{immediate:true});
  const s=new THREE.Spherical().setFromVector3(t.camera.position.clone().sub(controls.target));
  s.phi=controls.maxPolarAngle-.1;t.camera.position.copy(controls.target).add(new THREE.Vector3().setFromSpherical(s));controls.update();
  const send=(type,x,y)=>t.canvas.dispatchEvent(new PointerEvent(type,{bubbles:true,cancelable:true,pointerType,pointerId:9,
   isPrimary:true,clientX:x,clientY:y,pageX:x,pageY:y,button:0}));
  const rate=2*Math.PI/t.canvas.clientHeight*controls.rotateSpeed;
  let observed=0;const observe=()=>observed++;t.canvas.addEventListener('pointermove',observe);
  const yaw=controls.getAzimuthalAngle();
  send('pointerdown',700,500);send('pointermove',720,500-.3/rate);
  assert.equal(observed,1,'canvas listeners still see drags and can cancel marker holds');
  t.canvas.removeEventListener('pointermove',observe);
  assert.ok(Math.abs(controls.getAzimuthalAngle()-yaw+20*rate)<1e-8,'horizontal orbit moves exactly once');
  assert.ok(Math.abs(l.tilt()-.2)<1e-8,'only the .2 rad overflow tilts: '+l.tilt());
  const grounded=t.camera.position.clone();
  send('pointermove',720,500-.2/rate);
  assert.ok(Math.abs(l.tilt()-.1)<1e-8);assert.ok(t.camera.position.distanceTo(grounded)<1e-8,'reverse unwinds in place');
  send('pointermove',720,500);
  assert.equal(l.tilt(),0);assert.ok(controls.getPolarAngle()<controls.maxPolarAngle-.09,'remainder raises orbit');
  send('pointermove',720,-1000);assert.equal(l.tilt(),70*Math.PI/180);
  send('pointerup',720,-1000);
  const before=t.camera.getWorldDirection(new THREE.Vector3());l.draw();const tilted=t.camera.getWorldDirection(new THREE.Vector3());
  assert.ok(tilted.y>before.y);
  let changes=0;const changed=()=>changes++;controls.addEventListener('change',changed);
  for(let i=0;i<10;i++){controls.update();l.draw();}
  assert.equal(changes,0,'a settled tilted view must not keep restarting the bake idle timer');
  controls.removeEventListener('change',changed);
 }
});
await check('multiple real pointer moves between frames preserve all ground overflow',()=>{
 for(const pointerType of ['mouse','touch']){
  l.go({level:'house'},{immediate:true});
  const s=new THREE.Spherical().setFromVector3(t.camera.position.clone().sub(controls.target));
  s.phi=controls.maxPolarAngle-.1;t.camera.position.copy(controls.target).add(new THREE.Vector3().setFromSpherical(s));controls.update();
  const rate=2*Math.PI/t.canvas.clientHeight*controls.rotateSpeed;
  const send=(type,y)=>t.canvas.dispatchEvent(new PointerEvent(type,{bubbles:true,cancelable:true,pointerType,pointerId:9,
   isPrimary:true,clientX:700,clientY:y,pageX:700,pageY:y,button:0}));
  // Synchronous events: no animation frame or draw/update from the test between moves.
  send('pointerdown',500);
  for(const angle of [.2,.4,.6])send('pointermove',500-angle/rate);
  const expected=.6-.1;
  assert.ok(expected<C.tiltMaxDeg*Math.PI/180);
  assert.ok(Math.abs(l.tilt()-expected)<1e-6,`${pointerType}: total overflow ${expected}, got ${l.tilt()}`);
  send('pointerup',500-.6/rate);
 }
});
await check('real controls keep eye clearance after a ground-level zoom',()=>{
 l.go({level:'house'},{immediate:true});
 const s=new THREE.Spherical().setFromVector3(t.camera.position.clone().sub(controls.target));s.phi=controls.maxPolarAngle;
 t.camera.position.copy(controls.target).add(new THREE.Vector3().setFromSpherical(s));controls.update();
 // Zooming out at a below-horizon polar would lower the camera through flat ground.
 controls.dollyOut(1.3);l.draw();assert.ok(t.camera.position.y/.3048>=C.eyeFeet-.01);
});
await check('adding a pinch finger after orbiting starts from the current touch positions',()=>{
 l.go({building:'b'},{immediate:true});
 pointer('pointerdown',1,650,500);pointer('pointermove',1,550,500);
 const distance=t.camera.position.distanceTo(controls.target);
 pointer('pointerdown',2,750,500);
 pointer('pointermove',1,550,500);pointer('pointermove',2,750,500);
 const after=t.camera.position.distanceTo(controls.target);
 pointer('pointerup',2,750,500);pointer('pointerup',1,550,500);
 assert.ok(Math.abs(after-distance)<1e-8,'stationary fingers must not zoom when the second finger lands');
});
await check('first-person mouse and touch drag look without translation or neighbour navigation',async()=>{
 for(const pointerType of ['mouse','touch']){
  l.go({building:'b',room:'r'},{immediate:true});const before=t.camera.position.clone(),forward=t.camera.getWorldDirection(new THREE.Vector3());
  const send=(type,x,y)=>t.canvas.dispatchEvent(new PointerEvent(type,{bubbles:true,cancelable:true,pointerType,pointerId:9,isPrimary:true,clientX:x,clientY:y,button:0}));
  send('pointerdown',700,500);send('pointermove',800,500);l.draw();
  assert.ok(before.equals(t.camera.position));assert.ok(forward.distanceTo(t.camera.getWorldDirection(new THREE.Vector3()))>.1);
  send('pointermove',800,10000);l.draw();assert.ok(Math.abs(t.camera.getWorldDirection(new THREE.Vector3()).y-Math.sin(85*Math.PI/180))<1e-8);
  send('pointermove',800,-10000);l.draw();assert.ok(Math.abs(t.camera.getWorldDirection(new THREE.Vector3()).y+Math.sin(85*Math.PI/180))<1e-8);
  send('pointerup',800,-10000);assert.equal(l.snapshot().room,'r');assert.ok(before.equals(t.camera.position));
  assert.ok(Math.abs(t.camera.position.distanceTo(controls.target)-1)<1e-8);
 }
});
await check('fp wheel clamps the FOV then commits beyond the zoom-out margin',async()=>{
 l.go({building:'b',room:'r'},{immediate:true});const before=t.camera.position.clone();
 wheel(300);await wait(250);assert.equal(t.camera.fov,75);assert.equal(l.snapshot().room,'r');assert.ok(before.equals(t.camera.position));
 wheel(250);await wait(650);assert.equal(l.snapshot().level,'floor');assert.equal(t.camera.fov,38);
 assert.equal(t.camera.near,.1);
});
await check('fp real two-finger pinch changes FOV and commits up once',async()=>{
 l.go({building:'b',room:'r'},{immediate:true});
 pointer('pointerdown',1,600,500);pointer('pointerdown',2,800,500);
 pointer('pointermove',1,680,500);pointer('pointermove',2,720,500);
 const fromFov=t.camera.fov;
 assert.equal(l.snapshot().level,'room');pointer('pointerup',2,720,500);pointer('pointerup',1,680,500);
 const effective=2*Math.atan(Math.tan(t.camera.fov*Math.PI/360)/t.camera.zoom)*180/Math.PI;
 assert.ok(Math.abs(effective-fromFov)<.5,'real pinch exit preserves its starting effective FOV');
 await wait(450);assert.equal(l.snapshot().level,'floor');
 assert.equal(t.camera.zoom,1);assert.equal(t.camera.fov,38);assert.equal(t.camera.near,.1);
});
await check('focused room markers retain pixel size, tap and hold controls in first person',async()=>{
 t.view.live=t.live;l.go({building:'b',room:'r'},{immediate:true,face:[-20,-5]});l.draw();t.live.draw();
 const sprite=t.sprite('a');assert.ok(sprite.visible);const at=t.screenOf('a');
 assert.ok(at[0]>0&&at[0]<1400&&at[1]>0&&at[1]<1000);
 const pos=t.camera.position.clone();await t.tap('a');assert.equal(t.calls.at(-1).service,'toggle');assert.ok(pos.equals(t.camera.position));
 await t.hold('a');assert.ok(document.querySelector('[data-ring]:not([hidden])'),'hold opens the existing device controls');
});
await check('settled level frames emit no camera changes or rebuilds that could restart or pause baking',async()=>{
 l.go({building:'b',floor:'L1'},{immediate:true});await wait(450);
 let changes=0,rebuilt=0;const changed=()=>changes++,rebuild=()=>rebuilt++;
 controls.addEventListener('change',changed);t.host.addEventListener('twinrebuilt',rebuild);
 const plan=t.view.plan,pose=t.camera.position.clone();
 for(let i=0;i<240;i++){controls.update();t.view.render();l.draw();}
 assert.equal(changes,0);assert.equal(rebuilt,0);assert.equal(t.view.plan,plan);assert.ok(t.camera.position.equals(pose));
 controls.removeEventListener('change',changed);t.host.removeEventListener('twinrebuilt',rebuild);
});
l.stop();controls.dispose();t.cleanup();assert.deepEqual(domErrors,[]);assert.deepEqual(escaped,[]);
console.log(`${passed}/${total} real-control gesture checks passed`);process.exit(passed===total?0:1);
"""
if __name__ == '__main__':
    from twin_live_node_rig import run
    code,out=run_node(DRIVER,{'root':ROOT.as_posix()},timeout=280)
    print(out)
    boot_code,boot_out=run_node(BOOT,{'root':ROOT.as_posix()},timeout=280)
    print(boot_out)
    assert 'Plant species read failed' not in out + boot_out, 'mounted fixture must serve the species catalogue'
    gestures=run(GESTURES, prefix='chauffeur_levels_gestures_',timeout=280)
    sys.exit(code or boot_code or gestures or 0)
