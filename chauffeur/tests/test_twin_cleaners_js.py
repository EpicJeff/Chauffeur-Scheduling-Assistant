"""Exercise cleaner scene, cards, requests and lifetime in the live Node rig."""
from twin_live_node_rig import run
DRIVER = r"""
globalThis.coverageRooms=[];globalThis.coverageBuilds=0;globalThis.coverageAppends=0;
registerHooks({load(url,ctx,next){
 const result=next(url,ctx);
 if(url.endsWith('/cleaner_track.js'))return {...result,source:String(result.source).replace("export function createRoomCoverage(rooms, radiusFt=.55, cellFt=1) {", "export function createRoomCoverage(rooms, radiusFt=.55, cellFt=1) {globalThis.coverageRooms.push(rooms);").replace("if(!Number.isFinite(cellFt)","globalThis.coverageBuilds++;if(!Number.isFinite(cellFt)").replace('for(const b of points){','globalThis.coverageAppends+=points.length;for(const b of points){')};
 return result;
}});
const {mountCleaners}=await import(file('static/twin/live/cleaners.js'));
for(const dockKind of ['none','missing','detached']){
 const h=await rig({devices:[]});h.live.stop();let c;
 try{
  const b=h.view.plan.buildings[0];b.rooms[0].level='L1';
  b.items=[{id:'v',object_kind:'robot_vacuum',host:{floor:'r',u:0,v:0}}];
  if(dockKind!=='none'){b.items[0].dock='d';b.items.push({id:'d',object_kind:'cleaner_dock',host:{floor:'r',u:0,v:0}});}
  const robot=new THREE.Group(),level=new THREE.Group(),ancestor=new THREE.Group(),dock=new THREE.Group();
  robot.userData.pieceId='v';dock.userData.pieceId='d';h.view.scene.add(robot,ancestor);ancestor.add(level);
  h.view.groups={levels:{'b:L1':level}};
  if(dockKind==='detached')level.add(dock);
  c=mountCleaners({view:h.view,live:{layout:()=>({available:false}),peek:()=>({}),stale:()=>true}});
  c.draw(new Set(['cleaning']));
  if(dockKind==='detached'){dock.removeFromParent();c.draw(new Set(['cleaning']));}
  for(const masked of [level,ancestor]){
   masked.visible=false;c.draw(new Set(['cleaning']));assert.equal(robot.visible,false,dockKind);
   assert.equal(document.querySelector('[data-cleaner-label="v"]').hidden,true);
   masked.visible=true;c.draw(new Set(['cleaning']));assert.equal(robot.visible,true,dockKind);
  }
 }finally{c?.stop();h.cleanup();}
}
{
 const h=await rig({devices:[]});h.live.stop();let c,gets=0;
 try{
  const b=h.view.plan.buildings[0];b.rooms[0].level='L1';
  b.items=[{id:'v',object_kind:'robot_vacuum',dock:'d',host:{floor:'r',u:0,v:0}},
   {id:'d',object_kind:'cleaner_dock',host:{floor:'r',u:0,v:0}}];
  const robot=new THREE.Group();robot.userData.pieceId='v';h.view.scene.add(robot);
  c=mountCleaners({view:h.view,live:{layout:()=>({available:true}),peek:()=>({}),stale:()=>false},
   request:async()=>{gets++;return {ha:true,rooms:[],floor:{dock:'d',by:'home'}};}});
  c.draw(new Set(['cleaning']));await wait(0);const before=gets;
  b.items.push({id:'new-dock',object_kind:'cleaner_dock',robot:'v',level:'L2',at:[0,0]});
  h.host.dispatchEvent(new Event('twinrebuilt'));c.draw(new Set(['cleaning']));await wait(0);
  assert.equal(gets,before+1,'adding a dock alone reloads floor/rooms');
  b.items.pop();h.host.dispatchEvent(new Event('twinrebuilt'));c.draw(new Set(['cleaning']));await wait(0);
  assert.equal(gets,before+2,'removing a dock alone reloads floor/rooms');
  delete b.items[1].host;b.items[1].level='L2';b.items[1].at=[0,0];
  h.host.dispatchEvent(new Event('twinrebuilt'));c.draw(new Set(['cleaning']));await wait(0);
  assert.equal(gets,before+3,'moving the same dock to another floor reloads floor/rooms');
  const dock=b.items.pop();h.view.plan.buildings.push({id:'other',levels:[{id:'L2'}],items:[dock]});
  h.host.dispatchEvent(new Event('twinrebuilt'));c.draw(new Set(['cleaning']));await wait(0);
  assert.equal(gets,before+4,'moving the same dock to another building reloads floor/rooms');
 }finally{c?.stop();h.cleanup();}
}
for(const activeFloor of ['upstairs','site']){
 const h=await rig({devices:[]});h.live.stop();let c;
 try{
  const b=h.view.plan.buildings[0];b.rooms[0].level='L1';
  b.levels=[{id:'L1'},{id:'L2'}];b.rooms.push({id:'upper',level:'L2',polygon:[[0,0],[20,0],[20,20],[0,20]]});
  b.items=[{id:'v',object_kind:'robot_vacuum',dock:'home',host:{floor:'r',u:0,v:0}},
   {id:'home',object_kind:'cleaner_dock',host:{floor:'r',u:0,v:0}}];
  const dock={id:'active',object_kind:'cleaner_dock',robot:'v',host:{floor:'upper',u:0,v:0}};
  if(activeFloor==='site'){delete dock.host;dock.at=[0,0];h.view.plan.site={furniture:[dock]};}else b.items.push(dock);
  const robot=new THREE.Group(),lower=new THREE.Group(),upper=new THREE.Group(),site=new THREE.Group(),ancestor=new THREE.Group();
  robot.userData.pieceId='v';h.view.scene.add(robot,lower,ancestor);ancestor.add(upper,site);
  h.view.groups={levels:{'b:L1':lower,'b:L2':upper},site};
  c=mountCleaners({view:h.view,live:{layout:()=>({available:true}),peek:()=>({}),stale:()=>false},
   request:async()=>({ha:true,rooms:[],floor:{dock:'active',by:'picked'}})});
  c.draw(new Set(['cleaning']));await wait(0);c.draw(new Set(['cleaning']));
  lower.visible=false;c.draw(new Set(['cleaning']));assert.equal(robot.visible,true,activeFloor+' ignores authored floor mask');
  const active=activeFloor==='site'?site:upper;
  for(const masked of [active,ancestor]){
   masked.visible=false;c.draw(new Set(['cleaning']));assert.equal(robot.visible,false,activeFloor+' follows active dock floor');
   assert.equal(document.querySelector('[data-cleaner-label="v"]').hidden,true);
   masked.visible=true;c.draw(new Set(['cleaning']));assert.equal(robot.visible,true);
  }
 }finally{c?.stop();h.cleanup();}
}
// Two-floor correction is a household control, and each dock owns its frame.
const floorsRig=await rig({devices:[]});floorsRig.live.stop();
try{
 const b=floorsRig.view.plan.buildings[0];b.rooms[0].level='L1';
 b.levels=[{id:'L1',name:'Ground'},{id:'L2',name:'Upstairs'}];
 b.rooms.push({id:'upper',level:'L2',polygon:[[0,0],[20,0],[20,20],[0,20]]});
 b.items=[{id:'v',object_kind:'robot_vacuum',vacuum_entity:'vacuum.v',dock:'home',host:{floor:'r',u:0,v:0},map_anchor:{x:999,y:999}},
  {id:'first',object_kind:'cleaner_dock',robot:'v',host:{floor:'r',u:0,v:0}},
  {id:'home',object_kind:'cleaner_dock',host:{floor:'r',u:0,v:0},map_anchor:{x:0,y:0},map_rotation_deg:0,map_mirror:false},
  {id:'upperdock',object_kind:'cleaner_dock',robot:'v',host:{floor:'upper',u:0,v:0},map_anchor:{x:10,y:0},map_rotation_deg:0,map_mirror:false}];
 const {robotDocks}=await import(file('static/twin/live/cleaners.js'));
 assert.deepEqual(robotDocks(floorsRig.view.plan,b.items[0]).map(d=>d.dock),['home','upperdock']);
 const labelsPlan=structuredClone(floorsRig.view.plan);labelsPlan.buildings[0].name='House';
 labelsPlan.site={furniture:[{id:'outside',object_kind:'cleaner_dock',robot:'v'},{object_kind:'cleaner_dock'}]};
 labelsPlan.buildings[0].items.push({object_kind:'cleaner_dock',robot:'v'});
 assert.equal(robotDocks(labelsPlan,b.items[0]).at(-1).label,'Outside');
 assert.ok(robotDocks(labelsPlan,b.items[0])[0].label.startsWith('House'));
 assert.deepEqual(robotDocks(labelsPlan,{}),[]);assert.deepEqual(robotDocks(labelsPlan,{id:'',dock:''}),[]);
 const robot=new THREE.Group(),home=new THREE.Group(),upper=new THREE.Group(),level=new THREE.Group();
 robot.userData.pieceId='v';home.userData.pieceId='home';upper.userData.pieceId='upperdock';
 floorsRig.view.scene.add(robot,home,level);level.add(upper);upper.position.y=3;
 const parent=robot.parent,time=Date.now(),at=new Date(time-2000).toISOString();
 let picked='upperdock',online=true,editable=false,fail=false,posts=[],edits=[];
 let snapshot={'vacuum.v':{state:'cleaning'},'device_tracker.p':{attributes:{x_mm:11000,y_mm:0},last_updated:new Date(time).toISOString()}};
 const live={layout:()=>({available:true,can_edit_house:editable,cleaner_sources:{v:{position:{entity:'device_tracker.p',x:['x_mm'],y:['y_mm'],unit_m:.001,mirror:false}}}}),peek:()=>snapshot,stale:()=>!online};
 const request=async(path,body)=>{
  if(body){posts.push({path,body});if(fail)throw Error('Floor refused');picked=body.dock;return {floor:{dock:picked}};}
  if(path.includes('/path'))return {points:[[time-3000,0,0],[time-1000,10,0],[time,11,0]]};
  return {ha:true,rooms:[{building:'b',room:'r'},{building:'b',room:'upper'}],floor:{dock:picked,since:at,by:'picked'}};
 };
 let c=mountCleaners({view:floorsRig.view,live,request,now:()=>time,edit:async op=>edits.push(op)});
 try{
  c.draw(new Set(['cleaning']));c.open('v');await wait(0);c.draw(new Set(['cleaning']));
  assert.equal(robot.parent,parent);assert.equal(robot.getWorldPosition(new THREE.Vector3()).y,3);
  assert.equal(c.pose('v').tracking,true);assert.ok(c.pose('v').x<10,'upper calibration used instead of robot legacy anchor');
  const line=floorsRig.view.scene.children.find(n=>n.userData.cleanerPath==='v');assert.equal(line.geometry.drawRange.count,2,'path excludes fixes before arrival');
  let card=document.querySelector('[data-cleaner-card="v"]');
  assert.equal(card.querySelectorAll('[data-cleaner-floor]').length,2);
  assert.equal(card.querySelector('[data-cleaner-floor="upperdock"]').getAttribute('aria-pressed'),'true');
  assert.ok(card.querySelector('[aria-label="It\'s on"]'));
  await press(card.querySelector('[data-cleaner-floor="home"]'));await wait(0);c.draw(new Set(['cleaning']));
  assert.deepEqual(posts.at(-1).body,{dock:'home'});assert.ok(posts.at(-1).path.endsWith('/floor'));
  assert.equal(card.querySelector('[data-cleaner-floor="home"]').getAttribute('aria-pressed'),'true');
  assert.equal(robot.getWorldPosition(new THREE.Vector3()).y,0,'rooms reload switches the floor');
  picked='upperdock';c.open('v');await wait(0);c.draw(new Set(['cleaning']));
  level.visible=false;c.draw(new Set(['cleaning']));assert.equal(robot.visible,false);assert.equal(line.visible,false);assert.equal(document.querySelector('[data-cleaner-label="v"]').hidden,true);
  level.visible=true;c.draw(new Set(['cleaning']));assert.equal(robot.visible,true);assert.equal(robot.parent,parent);
  online=false;c.update(new Set(['cleaning']));c.draw(new Set(['cleaning']));
  assert.ok(Math.abs(robot.getWorldPosition(new THREE.Vector3()).y-.04)<1e-6,'offline parks at Home with dock lift');
  assert.ok(card.querySelectorAll('[data-cleaner-floor]').every(n=>n.disabled));
  online=true;c.open('v');await wait(0);fail=true;await press(card.querySelector('[data-cleaner-floor="home"]'));await wait(0);
  assert.ok(card.textContent.includes('Floor refused'));assert.ok(card.querySelectorAll('[data-cleaner-floor]').every(n=>!n.disabled));
 }finally{c.stop();}
 // Editing operations use the current dock id and its building.
 editable=true;picked='upperdock';fail=false;
 c=mountCleaners({view:floorsRig.view,live,request,now:()=>time,edit:async op=>edits.push(op)});
 try{
  c.draw(new Set(['cleaning']));c.open('v');await wait(0);c.draw(new Set(['cleaning']));
  let card=document.querySelector('[data-cleaner-card="v"]'),button=text=>card.querySelectorAll('button').find(n=>n.textContent===text);
  await press(button('Flip map'));await wait(0);assert.equal(edits.at(-1).id,'upperdock');assert.equal(edits.at(-1).building,'b');
  snapshot={...snapshot,'vacuum.v':{state:'docked',last_changed:new Date(time-180000).toISOString()}};c.update(new Set(['cleaning']));await wait(0);
  await press(button('Pin to dock'));await wait(0);assert.equal(edits.at(-1).dock,'upperdock');assert.equal(edits.at(-1).id,'v');
 }finally{c.stop();}
 assert.deepEqual(domErrors,[]);console.log('ok multiple floors, manual control, dock calibration, path cutoff, hidden dock and offline Home');
}finally{floorsRig.cleanup();}
const t=await rig({devices:[],layoutExtra:{cleaner_sources:{v:{vacuum:'vacuum.demo',battery:'sensor.battery'}}},extraStates:{'vacuum.demo':{state:'docked',attributes:{supported_features:20}},'sensor.battery':{state:'83'}}});
let controller;
try{
 const b=t.view.plan.buildings[0];b.rooms[0].name='Kitchen';
 b.items=[{id:'v',name:'Vacuum',object_kind:'robot_vacuum',asset:'builtin-robot-vacuum',vacuum_entity:'vacuum.demo',dock:'d',host:{floor:'r',u:.1,v:.1}}, {id:'d',object_kind:'cleaner_dock',asset:'builtin-cleaner-dock',host:{floor:'r',u:.5,v:.5}}];
 const parent=new THREE.Group();parent.position.set(2,3,4);parent.rotation.y=.4;t.view.scene.add(parent);
 const robot=new THREE.Group();robot.userData.pieceId='v';parent.add(robot);robot.position.set(1,0,2);
 const dock=new THREE.Group();dock.userData.pieceId='d';parent.add(dock);dock.position.set(3,.5,4);
 const authored=robot.position.clone();
 const kitchen={building:'b',room:'r',name:'Kitchen',state:'now',can_clean:true};
 let payload={ha:true,supported:true,rooms:[kitchen,{...kitchen,room:'h',name:'Hall',state:'done'}],care:[{label:'Bin',value:'Full',warn:true}],done:1,of:2};
 const requests=[],timers=new Map();let timerId=0;
 controller=mountCleaners({view:t.view,live:t.live,request:async(path,body)=>{requests.push({path,body});return structuredClone(payload);},schedule:fn=>{timers.set(++timerId,fn);return timerId;},cancel:id=>timers.delete(id)});
 controller.draw(new Set());assert.notDeepEqual(robot.position.toArray(),authored.toArray(),'parks even with cleaning off');
 const {dockPose}=await import(file('static/twin/live/robot_pose.js'));
 const {cleanerRecord}=await import(file('static/twin/live/cleaner_models.js'));
 const park=dockPose({object:b.items[1],at:[0,5],yaw:0},cleanerRecord('builtin-cleaner-dock'));
 const world=robot.getWorldPosition(new THREE.Vector3());assert.ok(Math.abs(world.x-park.at[0]*FT)<1e-6);assert.ok(Math.abs(world.z+park.at[1]*FT)<1e-6);
 assert.equal(requests.length,0);controller.open('v');await wait(0);
 let card=document.querySelector('[data-cleaner-card="v"]');assert.ok(card);assert.ok(card.textContent.includes('Battery: 83%'));assert.ok(card.textContent.includes('1 of 2 rooms done today'));
 assert.ok(card.querySelector('[data-care-warn]'));assert.equal(timers.size,0,'docked has no refresh timer');
 const button=text=>[...card.querySelectorAll('button')].find(n=>n.textContent===text);
 assert.ok(button('Pause'));assert.ok(button('Dock'));await press(button('Kitchen'));await press(button('Hall'));
 assert.equal(card.querySelectorAll('[data-cleaner-floor]').length,0,'one floor needs no picker');
 await press(button('Clean 2 rooms next'));
 assert.deepEqual(requests.find(r=>r.path.includes('/clean') && !r.path.includes('/rooms')).body,{rooms:[['b','r'],['b','h']]});
 await press(button('Pause'));assert.deepEqual(requests.filter(r=>r.path==='api/ha/card/service').at(-1),{path:'api/ha/card/service',body:{domain:'vacuum',service:'pause',data:{entity_id:'vacuum.demo'}}});
 await press(button('Dock'));assert.equal(requests.filter(r=>r.path==='api/ha/card/service').at(-1).body.service,'return_to_base');
 t.states['vacuum.demo']={state:'cleaning',attributes:{supported_features:0}};await t.live.refresh();controller.update(new Set());await wait(0);
 assert.equal(timers.size,1);assert.equal(button('Pause'),undefined);assert.equal(button('Dock'),undefined);
 controller.draw(new Set());
 assert.ok(document.querySelector('[data-cleaner-label="v"]').textContent.endsWith('Vacuuming'),'scene status omits the room name kept in the card');
 const before=requests.length;const tick=[...timers.values()][0];timers.clear();tick();await wait(0);assert.ok(requests.length>before);assert.equal(timers.size,1);
 controller.close();assert.equal(timers.size,0);
 controller.draw(new Set(['cleaning']));await wait(0);assert.equal(timers.size,1);controller.draw(new Set());assert.equal(timers.size,0);
 payload={...payload,ha:false,supported:false,rooms:payload.rooms.map(r=>({...r,state:'not_yet',can_clean:false,why:'Home Assistant is not connected.'}))};t.live.stale=()=>true;
 controller.open('v');await wait(0);controller.update(new Set());card=document.querySelector('[data-cleaner-card="v"]');
 assert.ok(card.textContent.includes('Home Assistant is not connected.'));assert.ok(button('Clean rooms next').disabled);assert.equal(timers.size,0);
 controller.stop();controller=null;assert.deepEqual(robot.position.toArray(),authored.toArray());
 const source=readFileSync(root+'/static/twin/live/cleaners.js','utf8');assert.ok(source.includes('base() + path'));assert.ok(!source.includes("fetch('/api"));
 assert.deepEqual(domErrors,[]);console.log('ok cleaner lifecycle, parking, controls and requests');
}finally{controller?.stop();t.cleanup();}

// The served set scopes floor geometry by building and room, and the hint is one line.
const mappedRig=await rig({devices:[],extraStates:{'vacuum.map':{state:'docked'}}});
try{
 const b=mappedRig.view.plan.buildings[0];b.rooms[0].level='L1';
 b.rooms.push({id:'miss',name:'Laundry',level:'L1',polygon:[[20,0],[30,0],[30,10],[20,10]]});
 b.items=[{id:'mapbot',object_kind:'robot_vacuum',vacuum_entity:'vacuum.map',dock:'mapdock',skip_rooms:['r'],host:{floor:'r',u:.5,v:.5}},{id:'mapdock',object_kind:'cleaner_dock',map_rotation_deg:0,host:{floor:'r',u:.5,v:.5}}];
 const node=new THREE.Group();node.userData.pieceId='mapbot';mappedRig.view.scene.add(node);
 const why="Not on this robot's map. Map it in Home Assistant.";
 let rooms=[{building:'other',room:'r',name:'Other building'},{building:'b',room:'upper',name:'Upstairs'}];
 const mapped=mountCleaners({view:mappedRig.view,live:mappedRig.live,request:async()=>({ha:true,rooms,unmapped:[{building:'b',room:'miss',name:'Laundry',why}]})});
 try{
  mapped.open('mapbot');await wait(0);
  assert.deepEqual(coverageRooms.at(-1),[],'same room id in another building and upper floor are excluded');
  let card=document.querySelector('[data-cleaner-card="mapbot"]');
  const hints=card.querySelectorAll('p').filter(n=>n.textContent.startsWith('Not on its map:'));
  assert.equal(hints.length,1);assert.equal(hints[0].textContent,'Not on its map: Laundry');assert.equal(hints[0].title,why);
  rooms=[{building:'b',room:'r',name:'Kitchen'}];mapped.open('mapbot');await wait(0);
  assert.deepEqual(coverageRooms.at(-1).map(r=>r.room),['r'],'served room on this level supplies coverage');
  mappedRig.live.stale=()=>true;mapped.update(new Set());
  assert.deepEqual(coverageRooms.at(-1).map(r=>r.room),['r','miss'],'offline uses all dock-floor rooms despite stale skip list');
  card=document.querySelector('[data-cleaner-card="mapbot"]');assert.ok(!card.textContent.includes('Not on its map:'));
 }finally{mapped.stop();}
}finally{mappedRig.cleanup();}

// The actual modes and HTTP client share the already-created washes and labels.
const u=await rig({devices:[
 {device_id:'thermo',entity_id:'climate.k',kind:'climate',name:'Thermostat',state:'heat',attributes:{current_temperature:68,temperature:71,hvac_action:'heating'}},
 {device_id:'smoke',entity_id:'binary_sensor.smoke',kind:'sensor',name:'Smoke alarm',at:[-20,-5,2],state:'on',attributes:{device_class:'smoke'}}]});u.live.stop();
try {
 const b=u.view.plan.buildings[0];b.rooms[0].name='Kitchen';
 b.items=[{id:'v',object_kind:'robot_vacuum',asset:'builtin-robot-vacuum',name:'Vacuum',vacuum_entity:'vacuum.demo',host:{floor:'r',u:.5,v:.5}}];
 u.states['vacuum.demo']={state:'docked',attributes:{supported_features:20}};
 const info={ha:true,supported:true,rooms:[{building:'b',room:'r',name:'Kitchen',state:'done',at:'2026-12-14T09:42:00',can_clean:true}],done:1,of:1,care:[]};
 const calls=[];let stream;
 globalThis.EventSource=class {constructor(){stream=this;}close(){}};
 window.chfBase='/ingress/demo/';
 const api=async(url,opts)=>{calls.push({url,opts});return {ok:!opts?.body,json:async()=>opts?.body ? {detail:'The robot is busy.'} : info};};
 globalThis.fetch=window.chfControlFetch=api;
 u.layout.cleaner_sources={v:{vacuum:'vacuum.demo',battery:'sensor.charge',position:{entity:'device_tracker.hidden_pose',x:['x_mm'],y:['y_mm'],unit_m:.001,mirror:null}}};
 u.view.levels={snapshot:()=>({level:'floor',building:'b',floor:'L1'}),tap:()=>{}};
 u.layout.rooms[0].polygon_world=b.rooms[0].polygon;
 u.live=await liveModule.mountLive(u.view,{api:u.api});
 assert.ok(document.querySelector('[data-mode="cleaning"]'));
 assert.ok(stream);stream.onmessage({data:JSON.stringify({entity_id:'sensor.charge',state:{state:'87',attributes:{}}})});await wait(0);
 assert.equal(u.live.peek()['sensor.charge'].state,'87');
 stream.onmessage({data:JSON.stringify({entity_id:'device_tracker.hidden_pose',state:{state:'not_home',attributes:{x_mm:1,y_mm:2}}})});await wait(0);
 assert.equal(u.live.peek()['device_tracker.hidden_pose'].attributes.x_mm,1,'descriptor entity absent from devices and first snapshot accepts SSE');
 u.live.setMode('all');await wait(0);u.view.render();
 assert.ok(document.querySelector('.twin-climate-labels').textContent.includes('Heating'),'All keeps the climate label');
 const washes=[];u.view.scene.traverse(o=>{if(o.userData.lightWash)washes.push(o);});
 assert.equal(washes.length,1);const geometry=washes[0].geometry,material=washes[0].material;
 const {climateColors}=await import(file('static/twin/live/climate.js'));
 const heat=new THREE.Color().setRGB(...climateColors.heat.map(v=>v/255),THREE.SRGBColorSpace);
 assert.equal(material.color.getHexString(),heat.getHexString(),'All keeps the active Climate wash');
 const clock=performance.now;let frame=0;performance.now=()=>frame;
 try{u.view.render();assert.equal(material.opacity,.65);frame=750;u.view.render();assert.equal(material.opacity,.8,'All Climate wash keeps breathing');}
 finally{performance.now=clock;}
 assert.ok(!document.querySelector('[data-cleaning-bar]') || document.querySelector('[data-cleaning-bar]').hidden,'All has no Cleaning bar');
 let allPrevented;const observeAll=e=>{allPrevented=e.defaultPrevented;};u.canvas.addEventListener('pointerup',observeAll);
 await u.tapAt([100,100]);assert.equal(allPrevented,false,'All preserves ordinary room navigation');
 u.canvas.removeEventListener('pointerup',observeAll);
 u.live.setMode('cleaning');await wait(0);u.view.render();
 assert.equal(material.color.getHexString(),'80a895');assert.equal(material.opacity,.22);assert.ok(washes[0].parent.visible);
 assert.ok(document.querySelector('.twin-climate-labels').textContent.includes('Kitchen'));
 const label=document.querySelector('.twin-climate-labels span'),wash=washes[0];
 const roomPoint=new THREE.Vector3(0,.1,-5);wash.parent.localToWorld(roomPoint).project(u.camera);
 const roomCard=document.querySelector('[data-room-card]');assert.ok(roomCard && !roomCard.hidden);
 assert.ok(Math.abs(parseFloat(roomCard.style.top)-(1-roomPoint.y)*500)>20,'device card is off the room centroid');
 assert.equal(parseFloat(label.style.top),parseFloat(roomCard.style.top)+31+8,'label starts 8px below actual card bottom');
 assert.equal(label.style.transform,'translate(-50%, 0)');
 // Move the marker: the same frame must use the newly placed card bottom.
 const marker=u.sprite('smoke');assert.ok(marker);
 marker.position.z-=3;u.camera.position.z+=1;u.camera.lookAt(0,0,0);u.view.render();
 assert.equal(parseFloat(label.style.top),parseFloat(roomCard.style.top)+31+8,'label follows card placement without a frame delay');
 u.view.levels.snapshot=()=>({level:'room',building:'b',floor:'L1',room:'r'});u.view.render();
 assert.ok(roomCard.hidden);
 const centred=wash.parent.localToWorld(new THREE.Vector3(0,.1,-5)).project(u.camera);
 assert.ok(Math.abs(parseFloat(label.style.top)-(1-centred.y)*500)<1e-6,'without a room card label is centred');
 assert.equal(label.style.transform,'translate(-50%, -50%)');
 let prevented=false;const up=e=>{prevented=e.defaultPrevented;};u.canvas.addEventListener('pointerup',up);
 await u.tapAt([100,100]);assert.ok(prevented);assert.ok(document.querySelector('[data-cleaner-room][aria-pressed="true"]'));
 u.canvas.removeEventListener('pointerup',up);
 let card=document.querySelector('[data-cleaner-card="v"]');
 await press([...card.querySelectorAll('button')].find(n=>n.textContent==='Clean Kitchen next'));
 assert.ok(card.textContent.includes('The robot is busy.'));
 const goodFetch=window.chfControlFetch;
 window.chfControlFetch=async()=>({ok:false,json:async()=>{throw new SyntaxError('Unexpected token <');}});
 await press([...card.querySelectorAll('button')].find(n=>n.textContent==='Clean Kitchen next'));
 assert.ok(card.textContent.includes('The robot could not finish that request.'));
 assert.ok(!card.textContent.includes('Unexpected token'),'non-JSON proxy failures use plain words');
 window.chfControlFetch=goodFetch;
 const clean=calls.find(c=>c.opts?.body && c.url.includes('/cleaners/'));
 assert.equal(clean.url,'/ingress/demo/api/house/twin/cleaners/v/clean');assert.deepEqual(JSON.parse(clean.opts.body),{rooms:[['b','r']]});
 assert.ok(calls.some(c=>c.url==='/ingress/demo/api/house/twin/cleaners/v/rooms'));
 u.live.setMode('climate');assert.equal(washes[0].geometry,geometry);assert.equal(washes[0].material,material);
 u.live.stop();u.live=await liveModule.mountLive(u.view,{api:async()=>({ok:true,json:async()=>({available:false})})});
 assert.ok(u.live,'offline cleaner still mounts modes');u.live.setMode('cleaning');u.view.render();
 assert.ok(document.querySelector('.twin-climate-labels').textContent.includes('not yet'));
 u.view.cleaners.open('v');card=document.querySelector('[data-cleaner-card="v"]');assert.ok(card.textContent.includes('Home Assistant is not connected.'));
 assert.ok([...card.querySelectorAll('button')].find(n=>n.textContent==='Clean rooms next').disabled);
 assert.deepEqual(domErrors,[]);
 console.log('ok actual cleaning mode, shared washes, floor tap, ingress API, errors, stream and offline fallback');
}finally{u.cleanup();delete globalThis.EventSource;window.chfBase='../';}

// Multiple robots: strict tap routing, union washes, timers and update costs.
const m=await rig({devices:[],extraStates:{'vacuum.a':{state:'cleaning'},'vacuum.b':{state:'docked'}}});
let multi;
try {
 const b=m.view.plan.buildings[0];b.items=[
  {id:'a',object_kind:'robot_vacuum',vacuum_entity:'vacuum.a',host:{floor:'r',u:.2,v:.2}},
  {id:'b',object_kind:'robot_mop',vacuum_entity:'vacuum.b',host:{floor:'r',u:.8,v:.8}},
  {id:'c',object_kind:'robot_vacuum',vacuum_entity:'vacuum.c',host:{floor:'r',u:.7,v:.8}}];
 const timers=new Map(),calls=[];let next=0,renders=0;
 m.view.render=()=>{renders++;};
 const data={a:{rooms:[{building:'b',room:'r',name:'Kitchen',state:'not_yet'}]},
  b:{rooms:[{building:'b',room:'r',name:'Kitchen',state:'done',at:'2026-12-14T07:42:00'},
    {building:'b',room:'only-b',name:'Study',state:'now'},
    {building:'b',room:'up',name:'Landing',state:'done',at:'2026-12-14T07:42:00'}]},
  c:{rooms:[{building:'b',room:'up',name:'Landing',state:'not_yet'}]}};
 multi=mountCleaners({view:m.view,live:m.live,modeIds:['climate','cleaning'],
  schedule:fn=>{timers.set(++next,fn);return next;},cancel:id=>timers.delete(id),
  request:async path=>{calls.push(path);return structuredClone(data[path.includes('/a/')?'a':path.includes('/b/')?'b':'c']);}});
 const off=new Set();multi.update(off);multi.open('a');await wait(0);assert.equal(timers.size,1);
 const count=calls.length;multi.open('b');await wait(0);assert.equal(timers.size,0,'switching cards immediately cancels old timer');
 assert.ok(calls.length>count);assert.ok(renders>0);
 multi.open('a');await wait(0);const beforeSwitch=calls.length;
 multi.pickRoom('b','only-b');await wait(0);
 assert.equal(document.querySelector('[data-cleaner-card]').dataset.cleanerCard,'b');
 assert.ok(calls.length>beforeSwitch,'room switch reloads the new robot');assert.equal(timers.size,0);
 multi.close();const all=new Set(['climate','cleaning']);multi.update(all);await wait(0);
 assert.ok(!document.querySelector('[data-cleaning-bar]') || document.querySelector('[data-cleaning-bar]').hidden);
 const cleaning=new Set(['cleaning']);multi.update(cleaning);await wait(0);
 assert.ok(!document.querySelector('[data-cleaning-bar]').hidden);
 assert.equal(multi.room({building:'b',room:'r'}).label,'Kitchen \u00b7 cleaned 7:42','union beats selected robot not_yet');
 assert.equal(multi.room({building:'b',room:'skipped'}),null);assert.equal(multi.room({building:'other',room:'r'}),null);
 const before=calls.length;
 m.states['vacuum.a']={state:'cleaning',attributes:{battery_level:55,pose:[1,2]}};await m.live.refresh();multi.update(cleaning);await wait(0);
 assert.equal(calls.length,before,'attribute-only state push never refetches rooms');
 let strings=0;const stringify=JSON.stringify;JSON.stringify=(...args)=>{strings++;return stringify(...args);};
 try{for(let i=0;i<120;i++)multi.draw(cleaning);}finally{JSON.stringify=stringify;}
 assert.equal(strings,0,'stable frames do not serialize state or card data');
 m.states['vacuum.a']={state:'returning'};await m.live.refresh();multi.update(cleaning);await wait(0);
 assert.equal(calls.length,before+1,'vacuum state transition refetches once');
 // Two serving robots upstairs, neither selected: summary must still be done/now.
 multi.open('a');await wait(0);assert.ok(multi.room({building:'b',room:'up'}).label.includes('cleaned 7:42'));
 strings=0;JSON.stringify=(...args)=>{strings++;return stringify(...args);};
 try{for(let i=0;i<120;i++)multi.draw(cleaning);}finally{JSON.stringify=stringify;}
 assert.equal(strings,0,'an open card also avoids per-frame serialization');
 m.view.pick=()=>({kind:'room',building:'b',id:'skipped'});
 let prevented;const observer=e=>{prevented=e.defaultPrevented;};m.canvas.addEventListener('pointerup',observer);
 await m.tapAt([100,100]);assert.equal(prevented,false,'skipped floor tap is not consumed');
 // An authored proxy hit must resolve the floor below the moved robot.
 m.view.pick=(x,y,options)=>options?.skipIds?.includes('a')?{kind:'room',building:'b',id:'r'}:{kind:'item',building:'b',id:'a'};
 m.view.pickAll=()=>[{kind:'item',building:'b',id:'a'},{kind:'room',building:'b',id:'r'}];
 multi.close();await m.tapAt([100,100]);
 assert.equal(prevented,true,'stale proxy falls through to room selection');
 assert.ok(document.querySelector('[data-cleaner-room][aria-pressed="true"]'));
 assert.ok(document.querySelector('[data-cleaner-card="a"]'));
 m.view.pick=(x,y,options)=>options?.skipIds?.includes('a')?{kind:'ground'}:{kind:'item',building:'b',id:'a'};
 await m.tapAt([100,100]);assert.ok(document.querySelector('[data-cleaner-card="a"]').hidden,'stale proxy falls through to close over ground');
 m.canvas.removeEventListener('pointerup',observer);
 assert.deepEqual(domErrors,[]);console.log('ok mode gating, unions, robot switching, timers and allocation-free stable frames');
}finally{multi?.stop();m.cleanup();}

// Execute the real viewer generator, static merge and matrix freeze, not hand-built robot nodes.
const {buildTwin,mergeStatic}=await import(file('static/twin/twin_generator.js'));
const {freezeViewerMatrices,assertStaticMatrices}=await import(file('static/twin/static_matrices.js'));
const {rememberImport}=await import(file('static/twin/twin_library.js'));
const {GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js');
const originalLoad=GLTFLoader.prototype.loadAsync;
GLTFLoader.prototype.loadAsync=async()=>({scene:new THREE.Group().add(new THREE.Mesh(new THREE.BoxGeometry(.34,.09,.34).translate(0,.045,0),new THREE.MeshStandardMaterial()))});
const custom='import-cleaner-retained';rememberImport({id:custom,revision:1,model:'robot.glb',files:{'robot.glb':true},parts:[],materials:{}});
try {
 for(const elevation of [0,11])for(const asset of ['builtin-robot-vacuum','builtin-robot-mop',custom]){
  const r=await rig({devices:[]});r.live.stop();let c;
  try {
   const b={id:'b',position:[2,3],rotation:30,base:1,levels:[{id:'L1',elevation,ceiling:9,outline:[[0,0],[20,0],[20,20],[0,20]]}],
    rooms:[{id:'r',level:'L1',floor_offset_ft:.5,polygon:[[0,0],[20,0],[20,20],[0,20]]}],walls:[],joints:[],openings:[],roof:{sections:[]},items:[
      {id:'v',object_kind:asset==='builtin-robot-mop'?'robot_mop':'robot_vacuum',asset,dock:'d',host:{floor:'r',u:.2,v:.3},rotation:53},
      {id:'d',object_kind:'cleaner_dock',asset:'builtin-cleaner-dock',host:{floor:'r',u:.6,v:.7},rotation:25}]};
   const plan={units:'ft',buildings:[b],site:{},materials:{}},model=buildTwin(plan,{materials:{}},'low',{viewing:true});await model.ready;
   mergeStatic(model.root);model.root.updateMatrixWorld(true);
   freezeViewerMatrices({...model,buildings:new Map()});
   r.view.plan=plan;r.view.scene.clear();r.view.scene.add(model.root);
   c=mountCleaners({view:r.view,live:{layout:()=>({available:false}),peek:()=>({}),stale:()=>true}});
   const nodes={};model.root.traverse(o=>{if(o.userData.twinRobot)nodes[o.userData.pieceId]=o;});
   assert.ok(nodes.v && nodes.d,'built-in and custom models keep piece identity after merge');
   assert.equal(nodes.v.matrixAutoUpdate,true,'robot is exempt from freezing');
   const {dockPose}=await import(file('static/twin/live/robot_pose.js'));
   const {hostPoint}=await import(file('static/twin/twin_hosts.js'));
   const local=hostPoint(b,b.items[1].host,0),a=b.rotation*Math.PI/180;
   const dock={object:b.items[1],at:[2+local[0]*Math.cos(a)-local[1]*Math.sin(a),3+local[0]*Math.sin(a)+local[1]*Math.cos(a)],yaw:55};
   const {cleanerRecord}=await import(file('static/twin/live/cleaner_models.js'));
   const pose=dockPose(dock,cleanerRecord('builtin-cleaner-dock'));
   const box=new THREE.Box3().setFromObject(nodes.v),center=box.getCenter(new THREE.Vector3()),dockY=nodes.d.getWorldPosition(new THREE.Vector3()).y;
   assert.ok(Math.abs(center.x-pose.at[0]*FT)<1e-5 && Math.abs(center.z+pose.at[1]*FT)<1e-5,'rendered bbox is at park pose');
   assert.ok(Math.abs(box.min.y-dockY)<1e-5,'parked model rests on dock floor');
   assert.ok(dockY>=(elevation+1+.5)*FT-1e-5,'upper and raised floor world Y is retained');
   assertStaticMatrices(model.root);
   c.draw(new Set());const label=document.querySelector('[data-cleaner-label="v"]');
   assert.ok(label.textContent.endsWith('Idle'));assert.equal(label.style.transform,'translate(-50%, -100%)');
   let minY=Infinity;r.camera.updateMatrixWorld(true);
   for(const x of [box.min.x,box.max.x])for(const y of [box.min.y,box.max.y])for(const z of [box.min.z,box.max.z]){
    const p=new THREE.Vector3(x,y,z).project(r.camera);minY=Math.min(minY,(1-p.y)*500);
   }
   assert.ok(parseFloat(label.style.top)<=minY-7.9,'label bottom stays above the projected robot');
   // A stale authored proxy cannot open the card; the rendered robot can.
   r.view.pick=()=>({kind:'item',building:'b',id:'v'});
   await r.tapAt([10,10]);assert.equal(document.querySelector('[data-cleaner-card]'),null);
   const p=center.clone().project(r.camera);await r.tapAt([(p.x+1)*700,(1-p.y)*500]);
   assert.ok(document.querySelector('[data-cleaner-card="v"]'),'visible mesh owns moved robot tap');
   c.close();c.draw(new Set(['cleaning']));
   assert.equal(model.pickObjects.has('b:v'),false,'mobile cleaners have no authored static pick proxy');
   const bounds=model.pieceBounds.get('b:v');
   const authoredPoint=bounds.box.clone().applyMatrix4(bounds.group.matrixWorld).getCenter(new THREE.Vector3()).project(r.camera);
   const authoredPixel=[(authoredPoint.x+1)*700,(1-authoredPoint.y)*500];
   const proxyRay=new THREE.Raycaster();proxyRay.layers.enableAll();
   r.view.pickAll=(x,y)=>{
    proxyRay.setFromCamera(new THREE.Vector2(x/700-1,1-y/500),r.camera);
    return proxyRay.intersectObjects([...model.pickObjects.values()],false).map(hit=>{
     const d=hit.object.userData;return {kind:d.kind,building:d.buildingId,id:d.pieceId};
    });
   };
   // Like the viewer's floorSlabDist pass, prefer an item over the room's enclosing box.
   r.view.pick=(x,y,options)=>{const hits=r.view.pickAll(x,y).filter(h=>!options?.skipIds?.includes(h.id));return hits.find(h=>h.kind==='item') || hits[0];};
   assert.notEqual(r.view.pick(...authoredPixel)?.id,'v','hidden mobile robot cannot block the room pick');
   await r.tapAt(authoredPixel);
   assert.ok(document.querySelector('[data-cleaner-room][aria-pressed="true"]'),'authored proxy area selects the real floor below');
   c.stop();c=null;
   b.items[1].state='ghost';r.host.dispatchEvent(new Event('twinrebuilt'));
   c=mountCleaners({view:r.view,live:{layout:()=>({available:false}),peek:()=>({}),stale:()=>true}});
   const authored=nodes.v.getWorldPosition(new THREE.Vector3());
   assert.ok(Math.abs(authored.x-pose.at[0]*FT)>.1,'ghost dock leaves robot at its authored pose');
   console.log('ok actual viewer parking, upper floor, custom retention, labels, taps and ghost dock',asset,elevation);
  }finally{c?.stop();r.cleanup();}
 }
}finally{GLTFLoader.prototype.loadAsync=originalLoad;}

// Position controller: live movement, fixed/guessed coverage, pin and floor fix.
const v=await rig({devices:[],layoutExtra:{can_edit_house:true,cleaner_sources:{v:{position:{entity:'device_tracker.p',x:['x_mm'],y:['y_mm'],unit_m:.001,mirror:false}}}},extraStates:{'vacuum.v':{state:'docked',last_changed:new Date(Date.now()-180000).toISOString()},'device_tracker.p':{attributes:{x_mm:0,y_mm:0},last_updated:new Date().toISOString()}}});
let moving;
try{
 const b=v.view.plan.buildings[0];b.items=[{id:'v',object_kind:'robot_vacuum',vacuum_entity:'vacuum.v',dock:'d',host:{floor:'r',u:.1,v:.1}}, {id:'d',object_kind:'cleaner_dock',asset:'builtin-cleaner-dock',map_anchor:{x:0,y:0},map_rotation_deg:170,host:{floor:'r',u:.5,v:.5}}];
 const robot=new THREE.Group(),dock=new THREE.Group();robot.userData.pieceId='v';dock.userData.pieceId='d';dock.position.y=4;v.view.scene.add(robot,dock);
 let time=Date.now(),edits=[],pathCalls=0;const timers=new Map();let n=0;
 const request=async path=>{if(path.includes('/path')){pathCalls++;return {points:[]};}return {ha:true,supported:true,rooms:[{building:'b',room:'r',name:'Room',state:'not_yet'}]};};
 moving=mountCleaners({view:v.view,live:v.live,now:()=>time,request,edit:async op=>{edits.push(op);return {};},schedule:(fn,ms)=>{timers.set(++n,{fn,ms});return n;},cancel:id=>timers.delete(id)});
 moving.draw(new Set());await wait(0);assert.ok(pathCalls>0,'fetches path on mount even with mode off');
 const park=robot.getWorldPosition(new THREE.Vector3()).clone();
 v.states['vacuum.v']={state:'cleaning'};v.states['device_tracker.p']={attributes:{x_mm:1000,y_mm:0},last_updated:new Date(time).toISOString()};await v.live.refresh();moving.update(new Set());moving.draw(new Set());await wait(0);
 assert.equal(moving.pose('v').tracking,true);assert.ok(Math.abs(robot.getWorldPosition(new THREE.Vector3()).y-4)<1e-6,'tracking uses floor, never terrain');
 const first=robot.getWorldPosition(new THREE.Vector3()).clone();time+=1000;
 v.states['device_tracker.p']={attributes:{x_mm:2000,y_mm:0},last_updated:new Date(time).toISOString()};await v.live.refresh();moving.update(new Set());moving.draw(new Set());time+=500;moving.draw(new Set());
 const halfway=robot.getWorldPosition(new THREE.Vector3());assert.ok(Math.abs(halfway.x-(first.x+Math.cos(170*Math.PI/180)*.5))<1e-5,'glides half the metre step');
 const heading=robot.rotation.y,bufferBefore= v.view.scene.children.find(o=>o.userData.cleanerPath==='v').geometry.attributes.position.array,buildsBefore=coverageBuilds;
 const tick=[...timers.entries()].find(([,t])=>t.ms===60000);timers.delete(tick[0]);tick[1].fn();await wait(0);moving.draw(new Set());
 assert.ok(robot.getWorldPosition(new THREE.Vector3()).distanceTo(halfway)<1e-6,'60s reload preserves in-flight glide');assert.equal(robot.rotation.y,heading,'60s reload preserves heading');
 assert.equal(coverageBuilds,buildsBefore,'unchanged reload never rebuilds coverage');
 assert.equal(v.view.scene.children.find(o=>o.userData.cleanerPath==='v').geometry.attributes.position.array,bufferBefore);
 time+=500;moving.draw(new Set());
 const line=v.view.scene.children.find(o=>o.userData.cleanerPath==='v');assert.ok(line);assert.equal(line.visible,false);
 moving.draw(new Set(['cleaning']));assert.equal(line.visible,true);assert.ok(line.geometry.drawRange.count>0);
 moving.open('v');await wait(0);let card=document.querySelector('[data-cleaner-card="v"]');
 const button=text=>[...card.querySelectorAll('button')].find(n=>n.textContent===text);
 assert.ok(button('Fix position'));assert.ok(!button('Fix position').disabled);
 const revisionBefore=moving.revision,chipBefore=card.querySelector('[data-cleaner-room]');
 time+=1000;v.states['device_tracker.p']={attributes:{x_mm:2050,y_mm:0},last_updated:new Date(time).toISOString()};await v.live.refresh();moving.update(new Set(['cleaning']));moving.draw(new Set(['cleaning']));
 assert.equal(moving.revision,revisionBefore,'position-only fix leaves revision intact');assert.equal(card.querySelector('[data-cleaner-room]'),chipBefore,'position-only fix preserves card DOM');
 const observed=robot.getWorldPosition(new THREE.Vector3()),origin={x:park.x/FT,y:-park.z/FT};
 const dx=observed.x/FT-origin.x,dy=-observed.z/FT-origin.y;
 let wrong=true;v.view.pick=(x,y,options)=>{if(!options?.skip)assert.ok(options?.skipIds?.includes('v'));return {kind:'room',building:'b',id:'r',part:'floor',point:[(origin.x-dy)*FT,wrong?8:4,-(origin.y+dx)*FT]};};
 await press(button('Fix position'));await v.tapAt([100,100]);assert.equal(edits.length,0,'upper floor tap refused');
 wrong=false;await v.tapAt([100,100]);await wait(0);assert.equal(edits.at(-1).op,'set_object');assert.ok(Math.abs(edits.at(-1).properties.map_rotation_deg+100)<1e-5,'170+90 wraps to -100');assert.equal(edits.at(-1).properties.map_mirror,false);
 const initialBuffer=line.geometry.attributes.position.array;
 for(let i=0;i<260;i++){time+=1000;v.states['device_tracker.p']={attributes:{x_mm:2100+i*100,y_mm:0},last_updated:new Date(time).toISOString()};await v.live.refresh();moving.update(new Set(['cleaning']));moving.draw(new Set(['cleaning']));if(i===0)assert.equal(line.geometry.attributes.position.array,initialBuffer,'append reuses buffer while capacity remains');}
 assert.equal(line.geometry.attributes.position.count,512,'full buffer doubles once');assert.ok(line.geometry.drawRange.count>256);
 moving.draw(new Set(['cleaning']));time+=120001;moving.draw(new Set(['cleaning']));card=document.querySelector('[data-cleaner-card="v"]');assert.ok(card.textContent.includes('Position stale'));
 v.states['vacuum.v']={state:'paused'};await v.live.refresh();moving.update(new Set(['cleaning']));await wait(0);moving.draw(new Set(['cleaning']));
 card=document.querySelector('[data-cleaner-card="v"]');
 v.states['vacuum.v']={state:'cleaning'};await v.live.refresh();moving.update(new Set(['cleaning']));await wait(0);moving.draw(new Set(['cleaning']));
 assert.ok(card.textContent.includes('Position stale'),'history reload never refreshes an old live fix');
 v.states['vacuum.v']={state:'docked',last_changed:new Date(time-180000).toISOString()};await v.live.refresh();moving.update(new Set());moving.draw(new Set());assert.equal(moving.pose('v').tracking,false);assert.ok(robot.getWorldPosition(new THREE.Vector3()).distanceTo(park)<1e-5);
 const parkedMode=new Set();moving.draw(parkedMode);
 const label=document.querySelector('[data-cleaner-label="v"]'),style=label.style;let writes=0,transforms=0;
 label.style=new Proxy(style,{set(target,key,value){writes++;target[key]=value;return true;}});
 const updateMatrix=robot.updateMatrix;robot.updateMatrix=function(){transforms++;return updateMatrix.call(this);};
 for(let i=0;i<120;i++)moving.draw(parkedMode);
 assert.equal(writes,0,'parked stable frames never project labels or write DOM styles');assert.equal(transforms,0,'parked stable frames do not place the model again');
 robot.updateMatrix=updateMatrix;label.style=style;
 const nextDay=new Date(time);nextDay.setHours(24,0,0,1);time=nextDay.getTime();moving.draw(parkedMode);await wait(0);assert.equal(line.geometry.drawRange.count,0,'path clears at local midnight');

 moving.stop();moving=null;assert.ok(!line.parent);
 // Automatic pin attempts survive failed saves, and a child cannot pin.
 delete b.items[1].map_anchor;delete b.items[1].map_rotation_deg;edits=[];
 moving=mountCleaners({view:v.view,live:v.live,now:()=>time,request,edit:async op=>{edits.push(op);throw new Error('retry by hand');},schedule:(fn,ms)=>{timers.set(++n,{fn,ms});return n;},cancel:id=>timers.delete(id)});
 moving.update(new Set());await wait(0);moving.update(new Set());await wait(0);assert.equal(edits.length,1);assert.equal(edits[0].op,'pin_cleaner_map');assert.equal(edits[0].auto,true);
 moving.open('v');await wait(0);card=document.querySelector('[data-cleaner-card="v"]');assert.ok(card.textContent.includes('Position not fixed yet'));

 moving.stop();moving=null;
 // A parent waits for an older pre-dock position to settle; read-only viewers never pin.
 const child={layout:()=>({...v.live.layout(),can_edit_house:false}),peek:()=>v.live.peek(),stale:()=>false};edits=[];
 moving=mountCleaners({view:v.view,live:child,now:()=>time,request,edit:async op=>edits.push(op)});moving.update(new Set());await wait(0);moving.open('v');await wait(0);
 card=document.querySelector('[data-cleaner-card="v"]');assert.equal([...card.querySelectorAll('button')].some(n=>['Pin to dock','Flip map','Fix position'].includes(n.textContent)),false);assert.equal(edits.length,0);moving.stop();moving=null;
 v.states['vacuum.v']={state:'docked',last_changed:new Date(time).toISOString()};v.states['device_tracker.p']={attributes:{x_mm:0,y_mm:0},last_updated:new Date(time-5000).toISOString()};await v.live.refresh();timers.clear();
 moving=mountCleaners({view:v.view,live:v.live,now:()=>time,request,edit:async op=>{edits.push(op);throw new Error('keep failed attempt');},schedule:(fn,ms)=>{timers.set(++n,{fn,ms});return n;},cancel:id=>timers.delete(id)});
 moving.update(new Set());await wait(0);assert.equal(edits.length,0);const settle=[...timers.values()].find(t=>t.ms===120000);assert.ok(settle);time+=120001;timers.clear();settle.fn();await wait(0);moving.update(new Set());assert.equal(edits.length,1);
 assert.deepEqual(domErrors,[]);console.log('ok live glide, floor height, buffer growth, mode, stale, midnight, parent settle pin and wrapped fix');
}finally{moving?.stop();v.cleanup();}

// Hosted level resolution, mirror controls, frame invalidation and ordered paths.
for(const hostKind of ['floor','ceiling','wall','roof','site']){
 const h=await rig({devices:[],layoutExtra:{can_edit_house:true,cleaner_sources:{v:{position:{entity:'device_tracker.h',x:['x_mm'],y:['y_mm'],unit_m:.001,mirror:null}}}}});h.live.stop();let c;
 try{
  const b=h.view.plan.buildings[0];b.rooms[0].level='L1';b.rooms[0].polygon=[[0,0],[20,0],[20,20],[0,20]];
  b.walls=[{id:'w',level:'L1',from:[0,0],to:[20,0]}];b.roofs=[{id:'roof',level:'L1',area:[[0,0],[20,0],[20,20],[0,20]]}];
  const dockHost=hostKind==='wall'?{wall:'w',at:0,z:0}:hostKind==='roof'?{roof:'roof',edge:0,at:0}:{[hostKind]:'r',u:0,v:0};
  b.items=[{id:'v',object_kind:'robot_vacuum',vacuum_entity:'vacuum.h',dock:'d',host:{floor:'r',u:0,v:0}},{id:'d',object_kind:'cleaner_dock',map_anchor:{x:0,y:0},map_rotation_deg:0,host:dockHost}];
  if(hostKind==='site'){const d=b.items.pop();delete d.host;d.at=[0,0];h.view.plan.site={furniture:[d]};delete b.rooms[0].level;}
  const robot=new THREE.Group(),dock=new THREE.Group();robot.userData.pieceId='v';dock.userData.pieceId='d';h.view.scene.add(robot,dock);
  let time=Date.now(),history=[],fail=false,pending=[],edits=[];
  let snapshot={'vacuum.h':{state:'cleaning'},'device_tracker.h':{attributes:{x_mm:0,y_mm:0},last_updated:new Date(time).toISOString()}};
  const layout={available:true,can_edit_house:true,cleaner_sources:h.layout.cleaner_sources};
  const live={layout:()=>layout,peek:()=>snapshot,stale:()=>false};
  const request=async path=>{if(path.includes('/path')){if(fail)throw Error('Path offline');return {points:history};}return {ha:true,rooms:[{building:'b',room:'r',name:'Room',state:'not_yet'}]};};
  const calibration=hostKind==='site'?h.view.plan.site.furniture[0]:b.items[1];
  const edit=async op=>{edits.push(op);if(op.properties)Object.assign(calibration,op.properties);h.host.dispatchEvent(new Event('twinrebuilt'));return {};};
  c=mountCleaners({view:h.view,live,now:()=>time,request,edit,schedule:fn=>{pending.push(fn);return fn;},cancel:fn=>pending=pending.filter(f=>f!==fn)});
  const mode=new Set(['cleaning']);c.draw(mode);await wait(0);c.open('v');await wait(0);c.draw(mode);
  assert.equal(robot.getWorldPosition(new THREE.Vector3()).y,0,'moving height excludes generic dock lift');
  const initialLine=h.view.scene.children.find(o=>o.userData.cleanerPath==='v'),version=initialLine.geometry.attributes.position.version;
  assert.equal(initialLine.geometry.drawRange.count,1);assert.equal(initialLine.visible,false,'one-point line is hidden');
  for(let i=0;i<120;i++)c.draw(mode);assert.equal(initialLine.geometry.attributes.position.version,version,'stationary tracking does not upload the path again');
  const card=document.querySelector('[data-cleaner-card="v"]'),button=text=>[...card.querySelectorAll('button')].find(n=>n.textContent===text);
  assert.ok(card.textContent.includes('Position not fixed yet'),'guessed mirror remains unfixed');assert.ok(!button('Flip map').disabled);
  assert.equal(c.room({building:'b',room:'r'}).label,'Room \u00b7 not yet',hostKind+' serves its hosted level');
  await press(button('Flip map'));await wait(0);assert.deepEqual(edits.at(-1).properties,{map_mirror:true,map_rotation_deg:0});
  await press(button('Flip map'));await wait(0);assert.deepEqual(edits.at(-1).properties,{map_mirror:false,map_rotation_deg:0});
  // Rebuild followed by open immediately resumes tracking, before a new poll.
  h.host.dispatchEvent(new Event('twinlevelrebuilt'));c.open('v');assert.equal(c.pose('v').tracking,true);
  await wait(0);await press(button('Fix position'));
  const origin=robot.getWorldPosition(new THREE.Vector3());
  h.view.pick=()=>({kind:'room',building:'b',id:'r',surface:'floor',point:[origin.x+2,0,origin.z]});
  const saved=edits.length;await h.tapAt([100,100]);assert.equal(edits.length,saved,'observed position at dock refuses calibration');
  assert.ok(card.textContent.includes('Move the robot away from its dock before fixing its position.'));assert.ok(button('Cancel'),'refusal stays in fixing mode');
  // Move away; a tap at the dock still refuses, then a valid tap succeeds.
  time+=1000;snapshot={...snapshot,'device_tracker.h':{attributes:{x_mm:2000,y_mm:0},last_updated:new Date(time).toISOString()}};c.draw(mode);time+=1000;c.draw(mode);
  h.view.pick=()=>({kind:'room',building:'b',id:'r',surface:'floor',point:origin.toArray()});await h.tapAt([100,100]);assert.equal(edits.length,saved);
  h.view.pick=()=>({kind:'room',building:'b',id:'r',surface:'floor',point:[origin.x+2,0,origin.z]});await h.tapAt([100,100]);await wait(0);assert.equal(edits.length,saved+1,hostKind+' accepts same-level floor fix');
  assert.equal(edits.at(-1).properties.map_mirror,false);
  assert.equal(edits.at(-1).id,'d');
  if(hostKind==='site'){assert.equal(edits.at(-1).list,'furniture');assert.ok(!('building' in edits.at(-1)));
   assert.ok(edits.filter(op=>op.properties?.map_mirror!=null).every(op=>op.list==='furniture'&&!('building' in op)));}
  // No grid creation or append is allowed while rotation is a guess.
  calibration.map_rotation_deg=null;h.host.dispatchEvent(new Event('twinrebuilt'));const builds=coverageBuilds,appends=coverageAppends;c.draw(mode);await wait(0);
  time+=1000;snapshot={...snapshot,'device_tracker.h':{attributes:{x_mm:3000,y_mm:0},last_updated:new Date(time).toISOString()}};c.draw(mode);
  assert.equal(coverageBuilds,builds);assert.equal(coverageAppends,appends);
  const line=h.view.scene.children.find(o=>o.userData.cleanerPath==='v');
  const assertTail=()=>{const pose=c.pose('v'),attr=line.geometry.attributes.position,i=line.geometry.drawRange.count-1;assert.ok(Math.abs(attr.getX(i)/FT-pose.x)<1e-5 && Math.abs(-attr.getZ(i)/FT-pose.y)<1e-5,'tail follows glided robot');};
  c.draw(mode);assertTail();time+=500;c.draw(mode);assertTail();
  // History can arrive after live fixes; merge by time and preserve the live tail.
  const refresh=async()=>{const fn=pending.shift();assert.ok(fn);fn();await wait(0);c.draw(mode);};
  history=[[time-3500,0,0],[time-2500,1,0],[time-1500,2,0]];await refresh();assert.equal(line.geometry.drawRange.count,4);assertTail();
  const attr=line.geometry.attributes.position;assert.ok(attr.getX(1)>attr.getX(0),'history points ordered before live tail');
  fail=true;await refresh();assert.ok(card.textContent.includes('Path offline'));
  fail=false;await refresh();assert.ok(!card.textContent.includes('Path offline'),'successful path read clears stale error');
  history[1][1]=1.5;await refresh();assert.ok(Math.abs(line.geometry.attributes.position.getX(1)-1.5)<1e-5,'changed earlier history rebuilds geometry');
  const currentBuilds=coverageBuilds,currentBuffer=line.geometry.attributes.position.array;
  history.push([time+500,4,0]);await refresh();assert.equal(line.geometry.drawRange.count,5);assertTail();assert.equal(line.geometry.attributes.position.array,currentBuffer);assert.equal(coverageBuilds,currentBuilds,'tail-only history appends without frame rebuild');
  // Empty and one-point paths are never visible draws.
  const nextDay=new Date(time);nextDay.setHours(24,0,0,1);time=nextDay.getTime();history=[];c.draw(mode);await wait(0);c.draw(mode);assert.equal(line.visible,false);
  assert.deepEqual(domErrors,[]);console.log('ok hosted '+hostKind+', mirror, dock refusal, rebuild/open, coverage gating, ordered live tail and errors');
 }finally{c?.stop();h.cleanup();}
}

"""
if __name__ == '__main__':
    import twin_live_node_rig
    # live.js imports the cleaner modules, so install instrumentation before
    # that import rather than after the rig has already cached those modules.
    start = DRIVER.index('const {mountCleaners}')
    twin_live_node_rig.PRELUDE = twin_live_node_rig.PRELUDE.replace(
        'const liveModule =', DRIVER[:start] + '\nconst liveModule =')
    raise SystemExit(run(DRIVER[start:]))
