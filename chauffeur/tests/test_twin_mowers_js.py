"""Mounted mower paths with real Three and the shared cars DOM rig."""
import sys
from twin_live_node_rig import run

DRIVER = r"""
const {mountMowers}=await import(file('static/twin/live/mowers.js'));
const checks=[],check=(n,f)=>checks.push([n,f]);
async function hostItem(t,object,at){
 const {itemOperation}=await import(file('static/twin/editor/library.js'));
 const b=t.view.plan.buildings[0],room={id:'garage',level:'L1',polygon:[[0,0],[20,0],[20,20],[0,20]]};b.rooms=[room];
 const op=itemOperation({building:b,piece:room,kind:'room',point:[...at,0],surface:'floor'},
  {id:object.asset||'builtin-mower',object_kind:object.object_kind});
 delete object.at;Object.assign(object,{host:op.host,src:'library',state:'existing'});
 assert.deepEqual(object.host,{floor:'garage',u:at[0]/20,v:at[1]/20});
}
async function fixture(parent=true,initialStale=false,{prepare=()=>{},edit}={}){
 const t=await rig({devices:[]});t.clock=1000;t.ops=[];t.listeners=new Set();
 t.mower={id:'m',object_kind:'mower',name:'Yard mower',at:[9,9],rotation:14,mower_entity:'lawn_mower.yard',dock:'d',gps_anchor:{lat:40,lon:-75}};
 t.dock={id:'d',object_kind:'mower_dock',at:[2,3],rotation:65};
 t.view.plan.site={furniture:[t.mower,t.dock]};t.view.site={front_bearing_deg:180};
 t.node=new THREE.Group();t.node.userData.pieceId='m';t.node.add(new THREE.Mesh(new THREE.BoxGeometry(1,1,1),new THREE.MeshBasicMaterial()));
 t.view.scene.add(t.node);
 t.states={'lawn_mower.yard':{state:'docked',last_changed:new Date(t.clock).toISOString(),attributes:{supported_features:7}},'device_tracker.yard':{state:'home',last_updated:new Date(t.clock).toISOString(),attributes:{latitude:40,longitude:-75}},'sensor.battery':{state:'78'},'sensor.progress':{state:'31'}};
 t.layout={available:true,can_edit_house:parent,devices:[{entity_id:'lawn_mower.yard',offered:true}],mower_sources:{m:{mower:'lawn_mower.yard',position:'device_tracker.yard',battery:'sensor.battery',progress:'sensor.progress'}}};
 t.current={peek:()=>t.states,layout:()=>structuredClone(t.layout),stale:()=>initialStale,subscribe:f=>{t.listeners.add(f);return()=>t.listeners.delete(f);},control:async(...args)=>{t.calls.push(args);return true;}};
 const targets=[t.canvas,t.host,document,window],counts=targets.map(o=>(o.__listeners||[]).length);
 prepare(t);
 t.layer=mountMowers({view:t.view,live:()=>t.current,now:()=>t.clock,edit:async op=>{t.ops.push(op);return edit?edit(op):{};}});
 // HA replaces state records on push; explicit layer.update handles layout edits.
 t.update=()=>{t.states=structuredClone(t.states);for(const f of t.listeners)f();t.layer.draw();};t.update();
 t.open=()=>press(document.querySelector('[data-mower-label="m"]'));
 t.button=name=>document.querySelector('[data-mower-card="m"]').querySelectorAll('button').find(b=>b.textContent===name);
 t.dispose=()=>{t.layer.stop();assert.deepEqual(targets.map(o=>(o.__listeners||[]).length),counts,'all mower listeners removed');t.cleanup();};return t;
}
check('mower taps release document controls and open the card without a scene tap',async()=>{
 const t=await fixture(),events=new AbortController();let releases=0,sceneTaps=0,claimed=false;
 try{
 document.addEventListener('pointerup',e=>{if(e.target===t.canvas){releases++;claimed=e.defaultPrevented;}},{signal:events.signal});
 t.canvas.addEventListener('pointerup',e=>{if(!e.defaultPrevented)sceneTaps++;},{signal:events.signal});
 const p=t.node.position.clone().project(t.camera);await t.tapAt([(p.x+1)*700,(1-p.y)*500]);
 assert.equal(releases,1,'mower pointerup must bubble to document controls');assert.equal(claimed,true);
 assert.ok(!document.querySelector('[data-mower-card="m"]').hidden);assert.equal(sceneTaps,0);
 }finally{events.abort();t.dispose();}
});
check('sound points reuse rows and follow the live node and machine state',async()=>{
 const {worldToLot}=await import(file('static/twin/model_anchors.js'));
 const t=await fixture();try{
  const points=t.layer.soundPoints(),row=points[0],at=row.at;
  assert.equal(row.id,'mower:m');assert.equal(row.type,'mower');assert.equal(row.t,0);
  for(const [state,level] of [['mowing',1],['returning',.7],['paused',0],['docked',0]]){
   t.states['lawn_mower.yard'].state=state;t.update();
   assert.equal(t.layer.soundPoints(),points);assert.equal(points[0],row);assert.equal(row.at,at);assert.equal(row.t,level);
   assert.deepEqual(row.at,worldToLot(t.node.getWorldPosition(new THREE.Vector3())));
  }
  t.states['lawn_mower.yard'].state='mowing';t.update();t.clock+=121000;t.layer.draw();assert.equal(t.layer.soundPoints()[0].t,0,'old fix is stale');
  t.clock=2000;t.states['device_tracker.yard'].last_updated=new Date(2000).toISOString();t.update();
  t.current.stale=()=>true;t.layer.draw();assert.equal(t.layer.soundPoints()[0].t,0,'stale controller');
  t.current.stale=()=>false;t.node.removeFromParent();t.layer.draw();assert.equal(t.layer.soundPoints()[0].t,0,'missing node');
  t.layer.stop();assert.equal(t.layer.soundPoints().length,0);
 }finally{t.dispose();}
});
check('first docked GPS auto-pins only once across updates',async()=>{
 const t=await fixture(true,false,{prepare:t=>{t.mower.gps_anchor=null;t.states['device_tracker.yard'].attributes={latitude:40.123,longitude:-75.456};}});
 try{
 for(let i=0;i<3;i++){t.layer.update();t.update();await wait(0);}
 assert.deepEqual(t.ops,[{op:'pin_mower_gps',id:'m',auto:true,lat:40.123,lon:-75.456}]);
 }finally{t.dispose();}
});
check('auto-pin waits for a post-dock tracker fix without consuming the attempt',async()=>{
 const t=await fixture(true,false,{prepare:t=>{t.mower.gps_anchor=null;t.states['lawn_mower.yard'].last_changed=new Date(2000).toISOString();}});
 try{
 await wait(0);t.layer.update();assert.deepEqual(t.ops,[],'approach fix must not anchor');
 t.states['device_tracker.yard'].last_updated=new Date(2000).toISOString();t.states['device_tracker.yard'].attributes.latitude=40.001;t.update();await wait(0);
 assert.equal(t.ops.length,1,'equal timestamp is fresh enough');assert.equal(t.ops[0].auto,true);assert.equal(t.ops[0].lat,40.001,'pin uses the fresh fix');
 t.states['device_tracker.yard'].last_updated=new Date(3000).toISOString();t.update();await wait(0);
 assert.equal(t.ops.length,1,'later fixes do not repeat the pin');
 }finally{t.dispose();}
});
check('auto-pin falls back to the last fix after two minutes docked',async()=>{
 const t=await fixture(true,false,{prepare:t=>{t.mower.gps_anchor=null;t.states['lawn_mower.yard'].last_changed=new Date(2000).toISOString();}});
 try{
 await wait(0);t.layer.update();assert.deepEqual(t.ops,[],'approach fix must not anchor at once');
 t.clock=2000+119999;t.update();await wait(0);assert.deepEqual(t.ops,[],'not before two minutes');
 t.clock=2000+120000;t.update();await wait(0);
 assert.equal(t.ops.length,1,'settled dock pins the last fix');assert.equal(t.ops[0].auto,true);
 t.clock+=60000;t.update();await wait(0);assert.equal(t.ops.length,1,'once');
 }finally{t.dispose();}
});
check('settle wake pins a silent docked mower, stays clamped and is cleared on stop',async()=>{
 const realSet=globalThis.setTimeout,realClear=globalThis.clearTimeout,armed=[],cleared=[];
 globalThis.setTimeout=(f,ms,...a)=>{if(String(f).includes('settleTimer')){const h={f,ms};armed.push(h);return h;}return realSet(f,ms,...a);};
 globalThis.clearTimeout=h=>{if(h&&h.f){cleared.push(h);return;}return realClear(h);};
 try{
  let t=await fixture(true,false,{prepare:t=>{t.mower.gps_anchor=null;t.states['lawn_mower.yard'].last_changed=new Date(2000).toISOString();}});
  try{
   await wait(0);t.layer.update();await wait(0);
   assert.deepEqual(t.ops,[],'pre-dock fix does not pin at once');
   assert.equal(armed.length,1,'one wake armed');assert.equal(armed[0].ms,Math.min(2000+120000-t.clock,120000),'wake at the end of the settle, at most the settle away');
   t.layer.update();await wait(0);assert.equal(armed.length,1,'no second wake while one is armed');
   t.clock=2000+120000;armed[0].f();await wait(0);
   assert.equal(t.ops.length,1,'wake alone pins');assert.equal(t.ops[0].auto,true);
  }finally{t.dispose();}
  armed.length=0;cleared.length=0;
  t=await fixture(true,false,{prepare:t=>{t.mower.gps_anchor=null;t.states['lawn_mower.yard'].last_changed=new Date(t.clock+40*86400000).toISOString();}});
  try{
   await wait(0);t.layer.update();await wait(0);
   assert.equal(armed.length,1);assert.ok(armed[0].ms<=120000,'far-future HA clock is clamped to the settle');
   t.layer.stop();assert.ok(cleared.includes(armed[0]),'stop clears the wake');
   armed[0].f();await wait(0);assert.deepEqual(t.ops,[],'late wake after stop does nothing');
  }finally{t.dispose();}
 }finally{globalThis.setTimeout=realSet;globalThis.clearTimeout=realClear;}
});
check('auto-pin requires valid timestamps',async()=>{
 for(const [entity,key] of [['lawn_mower.yard','last_changed'],['device_tracker.yard','last_updated']]){
  const t=await fixture(true,false,{prepare:t=>{t.mower.gps_anchor=null;delete t.states[entity][key];}});
  try{await wait(0);assert.deepEqual(t.ops,[]);}finally{t.dispose();}
 }
});
check('card promises auto-pin only with a linked dock and an unused attempt',async()=>{
 for(const noDock of [false,true]){
 const t=await fixture(true,false,{prepare:t=>{t.mower.gps_anchor=null;t.states['lawn_mower.yard'].state='mowing';if(noDock)t.mower.dock=null;}});
 try{
 await t.open();const sheet=document.querySelector('[data-mower-card="m"]');
 assert.equal(sheet.textContent.includes('Pins itself the next time it reports docked.'),!noDock);
 if(noDock)assert.match(sheet.textContent,/Pin to dock while it is docked to show it moving\./);
 else {
  t.states['lawn_mower.yard'].state='docked';t.update();await wait(0);
  assert.equal(t.ops.length,1);assert.doesNotMatch(sheet.textContent,/Pins itself/);
  assert.match(sheet.textContent,/Pin to dock while it is docked to show it moving\./);
 }
 }finally{t.dispose();}
 }
});
check('auto-pin requires no anchor, docked state, dock, edit rights, GPS and connection',async()=>{
 const cases=[
  ['anchor present',()=>{}],
  ['mowing',t=>{t.mower.gps_anchor=null;t.states['lawn_mower.yard'].state='mowing';}],
  ['no dock',t=>{t.mower.gps_anchor=null;t.view.plan.site.furniture=[t.mower];}],
  ['read only',t=>{t.mower.gps_anchor=null;t.layout.can_edit_house=false;}],
  ['no GPS',t=>{t.mower.gps_anchor=null;delete t.states['device_tracker.yard'];}],
  ['offline',t=>{t.mower.gps_anchor=null;t.layout.available=false;}],
  ['unlinked',t=>{t.mower.gps_anchor=null;t.mower.mower_entity=null;}],
 ];
 for(const [name,prepare]of cases){const t=await fixture(true,false,{prepare});try{
  t.layer.update();t.update();await wait(0);assert.deepEqual(t.ops,[],name);
 }finally{t.dispose();}}
 const stale=await fixture(true,true,{prepare:t=>{t.mower.gps_anchor=null;}});
 try{await wait(0);assert.deepEqual(stale.ops,[],'stale connection');}finally{stale.dispose();}
});
check('failed auto-pin stays attempted per dock and manual re-pin remains available',async()=>{
 const t=await fixture(true,false,{prepare:t=>{t.mower.gps_anchor=null;},edit:async()=>{throw Error('Could not pin');}});
 try{
 await wait(0);for(let i=0;i<3;i++){t.layer.update();t.update();await wait(0);}
 assert.equal(t.ops.length,1);assert.deepEqual(t.alerts,['Could not pin']);
 await t.open();assert.match(document.querySelector('[data-mower-card="m"]').textContent,/Pin to dock while it is docked to show it moving\./);
 const dock={...t.dock,id:'second-dock'};t.view.plan.site.furniture.push(dock);t.mower.dock=dock.id;
 t.layer.update();await wait(0);assert.equal(t.ops.length,2,'new dock gets one attempt');
 t.mower.dock=t.dock.id;t.layer.update();await wait(0);assert.equal(t.ops.length,2,'returning to the first dock does not retry');
 await t.open();assert.equal(t.button('Pin to dock').disabled,false);await press(t.button('Pin to dock'));
 assert.equal(t.ops.length,3,'manual pin can retry after an automatic failure');
 }finally{t.dispose();}
});
check('accepted fixes, shared plan projection and progress hooks',async()=>{
 const t=await fixture(),fixes=[],accept=e=>fixes.push(e.detail);t.host.addEventListener('twinmowerfix',accept);
 try{
 assert.equal(t.view.mowerPlanPoint('missing',{lat:40,lon:-75}),null);
 t.states['lawn_mower.yard'].state='mowing';t.update();assert.equal(fixes.length,1);
 const p=t.view.mowerPlanPoint('m',t.states['device_tracker.yard'].attributes.latitude===40?{lat:40,lon:-75}:null);
 assert.deepEqual({x:fixes[0].x,y:fixes[0].y},p);assert.equal(fixes[0].state,'mowing');assert.equal(fixes[0].id,'m');
 t.update();assert.equal(fixes.length,1,'same position snapshot is not accepted twice');
 const source=t.states['device_tracker.yard'];source.last_updated=new Date(1).toISOString();source.attributes.latitude+=.00001;
 t.update();assert.equal(fixes.length,1,'out-of-order fixes rejected by the track do not paint coverage');
 t.view.setMowerJobProgress('m',63);assert.match(document.querySelector('[data-mower-label="m"]').textContent,/· 63%/);
 await t.open();assert.match(document.querySelector('[data-mower-card="m"]').textContent,/This job: 63% cut/);
 assert.doesNotMatch(document.querySelector('[data-mower-card="m"]').textContent,/Progress:/);
 t.view.setMowerJobProgress('m',null);assert.doesNotMatch(document.querySelector('[data-mower-label="m"]').textContent,/63%/);
 assert.match(document.querySelector('[data-mower-card="m"]').textContent,/Progress: 31%/);
 const before=t.view.mowerPlanPoint('m',{lat:40,lon:-75});
 t.view.plan=structuredClone(t.view.plan);t.view.plan.site.furniture[0].gps_anchor.lat+=.0001;
 const after=t.view.mowerPlanPoint('m',{lat:40,lon:-75});
 assert.ok(Math.hypot(after.x-before.x,after.y-before.y)>30,'history projection uses the rebuilt plan before the next frame');
 }finally{t.host.removeEventListener('twinmowerfix',accept);t.dispose();}
 assert.equal(t.view.mowerPlanPoint,undefined);assert.equal(t.view.setMowerJobProgress,undefined);
});
check('dock fallbacks, tracking, stale, rebuild and authored plan preserved',async()=>{
 const t=await fixture();try{
 const docked=()=>{assert.ok(Math.abs(t.node.position.x-2*.3048)<1e-6);assert.ok(Math.abs(t.node.position.z+3*.3048)<1e-6);assert.ok(Math.abs(t.node.rotation.y-65*Math.PI/180)<1e-6);};docked();
 for(const field of ['mower_entity','gps_anchor']){const old=t.mower[field];t.mower[field]=null;t.layer.update();docked();t.mower[field]=old;}
 const source=t.layout.mower_sources.m.position;t.layout.mower_sources.m.position=null;t.layer.update();docked();t.layout.mower_sources.m.position=source;
 t.current=null;t.layer.draw();docked();t.current={peek:()=>t.states,layout:()=>t.layout,stale:()=>false,subscribe:f=>{t.listeners.add(f);return()=>t.listeners.delete(f);}};
 t.states['lawn_mower.yard'].state='mowing';t.update();
 t.clock=3000;t.states['device_tracker.yard'].attributes.latitude+=10/3.28084/110540;t.states['device_tracker.yard'].last_updated=new Date(t.clock).toISOString();t.update();
 t.clock=4000;t.layer.draw();assert.ok(Math.abs(t.node.position.z+8*.3048)<1e-5);assert.ok(Math.abs(t.node.rotation.y)<1e-5);
 t.clock=124001;t.layer.draw();assert.match(document.querySelector('[data-mower-label="m"]').textContent,/Position stale/);
 const replacement=t.node.clone();t.node.removeFromParent();t.view.scene.add(replacement);t.host.dispatchEvent(new CustomEvent('twinyardrebuilt'));t.layer.draw();assert.ok(Math.abs(replacement.position.z+13*.3048)<1e-5);
 assert.deepEqual(t.mower.at,[9,9]);assert.equal(t.mower.rotation,14);
 }finally{t.dispose();}
});
check('sheet metrics, service controls, pin gating and rotation tap',async()=>{
 const t=await fixture();try{
 await t.open();let sheet=document.querySelector('[data-mower-card="m"]');assert.match(sheet.textContent,/Battery: 78%/);assert.match(sheet.textContent,/Progress: 31%/);
 await press(t.button('Start'));assert.deepEqual(t.calls.at(-1),['lawn_mower.yard','start_mowing',{}]);
 await press(t.button('Pin to dock'));assert.deepEqual(t.ops[0],{op:'pin_mower_gps',id:'m',lat:40,lon:-75});
 t.states['lawn_mower.yard'].state='mowing';t.states['device_tracker.yard'].attributes.latitude+=10/3.28084/110540;t.update();
 assert.equal(t.button('Pin to dock').disabled,true);await press(t.button('Pin to dock'));assert.equal(t.ops.length,1);
 await press(t.button('Fix rotation'));key(document,'Escape');assert.equal(t.ops.length,1);
 await press(t.button('Fix rotation'));await press(t.button('Cancel rotation'));assert.equal(t.ops.length,1);
 // Observed is dock + [0,10]; actual dock + [-10,0], a +90 degree yaw.
 t.view.pick=()=>({kind:'terrain',point:[-8*.3048,0,-3*.3048]});
 await press(t.button('Fix rotation'));await t.tapAt([500,500]);assert.ok(Math.abs(t.ops.at(-1).properties.bearing_fix_deg-90)<1e-5);
 assert.equal(t.ops.at(-1).op,'set_object');assert.equal(t.ops.at(-1).list,'furniture');
 t.mower.gps_anchor=null;t.layer.update();assert.match(sheet.textContent,/Pins itself the next time it reports docked\./);
 }finally{t.dispose();}
});
check('non-parent and teardown',async()=>{
 const t=await fixture(false);await t.open();assert.equal(t.button('Pin to dock'),undefined);assert.equal(t.button('Fix rotation'),undefined);
 t.mower.gps_anchor=null;t.layer.update();assert.match(document.querySelector('[data-mower-card="m"]').textContent,/Pin to dock while it is docked to show it moving\./);
 t.dispose();assert.equal(t.listeners.size,0);assert.equal(document.querySelector('[data-mower-card]'),null);assert.equal(document.querySelector('[data-mower-label]'),null);
 assert.deepEqual(domErrors,[]);
});
check('model tap, ground raycast, permissions, missing readings and missing model',async()=>{
 const t=await fixture();try{
 const pixels=p=>{const v=p.clone().project(t.camera);return[(v.x+1)*700,(1-v.y)*500];};
 await t.tapAt(pixels(t.node.position));assert.ok(!document.querySelector('[data-mower-card="m"]').hidden);
 t.states['lawn_mower.yard'].state='mowing';t.states['device_tracker.yard'].attributes.latitude+=10/3.28084/110540;t.update();
 const ground=new THREE.Mesh(new THREE.PlaneGeometry(60,60).rotateX(-Math.PI/2),new THREE.MeshBasicMaterial());ground.userData.terrain=true;t.view.scene.add(ground);t.view.pick=()=>null;
 await press(t.button('Fix rotation'));await t.tapAt(pixels(new THREE.Vector3(-8*.3048,0,-3*.3048)));
 assert.ok(Math.abs(t.ops.at(-1).properties.bearing_fix_deg-90)<1e-4);
 t.layout.devices[0].offered=false;t.layer.update();assert.equal(t.button('Start'),undefined);
 delete t.states['device_tracker.yard'].attributes.latitude;t.update();assert.equal(t.button('Fix rotation').disabled,true);
 assert.ok(Math.abs(t.node.position.x-2*.3048)<1e-6);
 t.node.removeFromParent();t.host.dispatchEvent(new CustomEvent('twinyardrebuilt'));t.layer.draw();
 assert.equal(document.querySelector('[data-mower-label="m"]').hidden,false,'a missing model keeps the hand path');
 }finally{t.dispose();}
});
check('moving a building item respects its parent and samples graded ground without touching its authored pose',async()=>{
 const t=await fixture();try{
 t.view.plan.site.furniture=[];t.view.plan.buildings[0].items=[t.mower,t.dock];
 await hostItem(t,t.mower,[9,9]);await hostItem(t,t.dock,[2,3]);
 const parent=new THREE.Group();parent.position.set(5,2,7);parent.rotation.y=Math.PI/3;parent.scale.setScalar(.3048);t.view.scene.add(parent);parent.add(t.node);
 const dockNode=new THREE.Group();dockNode.userData.pieceId='d';parent.add(dockNode);
 t.layer.update();t.node.updateWorldMatrix(true,true);const world=t.node.getWorldPosition(new THREE.Vector3());assert.ok(Math.abs(world.x-2*.3048)<1e-6);assert.ok(Math.abs(world.z+3*.3048)<1e-6);
 assert.ok(document.querySelector('[data-mower-label="m"]'),'hosted mower has a row and label');
 assert.ok(Math.abs(world.y-2.04)<1e-6,'hosted mower parks above its authored slab');
 const yaw=new THREE.Euler().setFromQuaternion(t.node.getWorldQuaternion(new THREE.Quaternion()),'YXZ').y;
 assert.ok(Math.abs(yaw-65*Math.PI/180)<1e-6);
 t.view.plan.site.terraces=[{polygon:[[-20,-20],[20,-20],[20,20],[-20,20]],height:4,blend:0}];
 t.states['lawn_mower.yard'].state='mowing';t.update();assert.ok(Math.abs(t.node.getWorldPosition(world).y-4*.3048)<1e-6,'tracking samples graded ground');
 const traverse=t.view.scene.traverse;t.view.scene.traverse=()=>{throw Error('no scene walk per frame');};
 t.layer.draw();t.layer.draw();t.view.scene.traverse=traverse;
 assert.deepEqual(t.mower.host,{floor:'garage',u:.45,v:.45});assert.equal(t.mower.at,undefined);
 }finally{t.dispose();}
});
check('dock model park transforms and imported fallback',async()=>{
 const t=await fixture();try{
 const {rememberImport}=await import(file('static/twin/twin_library.js'));
 const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-6,`${a} != ${b}`);
 t.dock.asset='builtin-mower-dock';t.dock.scale=1.5;t.dock.elevation=2;
 for(const yaw of [0,90]){
  t.dock.rotation=yaw;t.layer.update();const a=yaw*Math.PI/180;
  near(t.node.position.x,2*.3048-.3*Math.sin(a));near(t.node.position.z,-3*.3048-.3*Math.cos(a));
  near(t.node.position.y,2*.3048+.06);near(t.node.rotation.y,(yaw+180)*Math.PI/180);
 }
 t.dock.scale_axes=[2,3,4];t.dock.mirror_y=true;t.dock.rotation=90;t.layer.update();
 near(t.node.position.x,2*.3048+1.2);near(t.node.position.y,2*.3048+.18);
 const nose=new THREE.Vector3(0,0,-1).applyQuaternion(t.node.quaternion),tower=new THREE.Vector3(2*.3048,0,-3*.3048).sub(t.node.position);tower.y=0;
 assert.ok(nose.dot(tower)>0,'mirror_y mower nose faces the tower');
 rememberImport({id:'import-dock',revision:1,parts:[]});t.dock.asset='import-dock';t.dock.scale_axes=[1,1,1];t.layer.update();
 near(t.node.position.x,2*.3048);near(t.node.position.z,-3*.3048);near(t.node.position.y,2*.3048+.06);near(t.node.rotation.y,3*Math.PI/2);
 // Pinned GPS is the parked mower's point, including its transformed offset.
 t.dock.asset='builtin-mower-dock';t.dock.mirror_y=false;t.states['lawn_mower.yard'].state='mowing';t.layer.update();
 near(t.node.position.x,2*.3048-.3);near(t.node.position.z,-3*.3048);
 t.states['lawn_mower.yard'].state='docked';t.dock.rotation=0;
 t.view.plan.site.terraces=[{polygon:[[1.5,3.5],[2.5,3.5],[2.5,4.5],[1.5,4.5]],height:4,blend:0}];t.layer.update();
 near(t.node.position.y,6*.3048+.06,'terrain is sampled at park, not dock centre');
 t.view.plan.site.terraces=[];
 rememberImport({id:'import-custom-dock',revision:1,parts:[],park:{at:[.1,.05,-.3],turn_deg:90}});
 Object.assign(t.dock,{asset:'import-custom-dock',scale_axes:[2,3,4],mirror_x:true,mirror_y:true,rotation:90});t.layer.update();
 near(t.node.position.x,2*.3048+1.8);near(t.node.position.z,-3*.3048+.3);near(t.node.position.y,2*.3048+.225);near((t.node.rotation.y%(2*Math.PI)+2*Math.PI)%(2*Math.PI),0);
 }finally{t.dispose();}
});
check('unrelated pushes skip state updates and scene traversal',async()=>{
 const t=await fixture();try{
 let walks=0,labels=0;const traverse=t.view.scene.traverse.bind(t.view.scene);t.view.scene.traverse=f=>{walks++;traverse(f);};
 const label=document.querySelector('[data-mower-label="m"]');Object.defineProperty(label,'textContent',{get:()=>'',set:()=>labels++});
 t.states['sensor.unrelated']={state:'42'};for(const f of t.listeners)f();t.layer.draw();
 assert.equal(walks,0);assert.equal(labels,0,'update did not run');
 t.states['lawn_mower.yard']={...t.states['lawn_mower.yard'],state:'paused'};for(const f of t.listeners)f();t.layer.draw();
 assert.equal(walks,0);assert.equal(labels,1,'source reference change runs update');
 t.node.removeFromParent();const replacement=new THREE.Group();replacement.userData.pieceId='m';t.view.scene.add(replacement);t.layer.draw();assert.ok(walks>0);
 }finally{t.dispose();}
});
check('stale uses receive time after first fix and only mowing ages out',async()=>{
 for(const state of ['mowing','paused']){
  const t=await fixture();try{
   t.clock=300000;t.states['lawn_mower.yard'].state=state;
   // First snapshot of a session opened on the lawn still carries its HA age.
   t.layer.stop();t.layer=mountMowers({view:t.view,live:()=>t.current,now:()=>t.clock});t.update();
   assert.equal(/Position stale/.test(document.querySelector('[data-mower-label="m"]').textContent),state==='mowing');
   // A new fix on a panel five minutes fast starts gliding locally and is fresh.
   t.states['device_tracker.yard'].last_updated=new Date(3000).toISOString();t.states['device_tracker.yard'].attributes.latitude+=10/3.28084/110540;t.update();
   assert.doesNotMatch(document.querySelector('[data-mower-label="m"]').textContent,/Position stale/);
   t.clock+=1000;t.layer.draw();assert.ok(Math.abs(t.node.position.z+8*.3048)<1e-5);
  }finally{t.dispose();}
 }
});
check('building mower parked at a site dock takes dock ground and elevation',async()=>{
 const t=await fixture();try{
 t.view.plan.site.furniture=[t.dock];t.view.plan.buildings[0].items=[t.mower];
 await hostItem(t,t.mower,[9,9]);t.node.position.y=7;
 t.dock.asset='builtin-mower-dock';t.dock.elevation=2;
 t.view.plan.site.terraces=[{polygon:[[-10,-10],[20,-10],[20,20],[-10,20]],height:4,blend:0}];
 t.layer.update();const world=t.node.getWorldPosition(new THREE.Vector3());
 assert.ok(Math.abs(world.y-(6*.3048+.04))<1e-6,'site dock uses ground + dock elevation + park lift, not mower slab');
 }finally{t.dispose();}
});
check('building dock plate uses authored slab height for site mower',async()=>{
 const t=await fixture();try{
 t.dock.asset='builtin-mower-dock';t.view.plan.site.furniture=[t.mower];t.view.plan.buildings[0].items=[t.dock];
 await hostItem(t,t.dock,[2,3]);
 const dockNode=new THREE.Group();dockNode.userData.pieceId='d';dockNode.position.y=2.5;t.view.scene.add(dockNode);
 t.layer.update();assert.ok(Math.abs(t.node.position.y-2.54)<1e-6);
 }finally{t.dispose();}
});
check('held docked pose keeps its normal label during an HA blip',async()=>{
 const t=await fixture();try{
 const label=document.querySelector('[data-mower-label="m"]'),before=label.textContent,position=t.node.position.clone();
 t.current.stale=()=>true;t.layer.draw();assert.ok(t.node.position.equals(position));assert.equal(label.textContent,before);assert.equal(label.style.opacity,'1');
 }finally{t.dispose();}
});
check('live remount gap holds lawn pose without a stale flash',async()=>{
 const t=await fixture();try{
 t.states['lawn_mower.yard'].state='mowing';t.update();const position=t.node.position.clone(),controller=t.current;
 t.current=null;t.layer.draw();assert.ok(t.node.position.equals(position));assert.doesNotMatch(document.querySelector('[data-mower-label="m"]').textContent,/Position stale/);
 t.current=controller;t.layer.draw();assert.ok(t.node.position.equals(position));
 }finally{t.dispose();}
});
check('docked time does not age the first mowing fix or a later restart',async()=>{
 const t=await fixture();try{
 for(let i=0;i<2;i++){
  t.clock+=300000;t.states['lawn_mower.yard'].state='mowing';t.update();
  assert.doesNotMatch(document.querySelector('[data-mower-label="m"]').textContent,/Position stale/);
  t.clock+=120001;t.layer.draw();assert.match(document.querySelector('[data-mower-label="m"]').textContent,/Position stale/);
  t.states['lawn_mower.yard'].state='docked';t.update();
 }
 }finally{t.dispose();}
});
check('hosted garage dock supplies transformed park, GPS origin and rotation pivot',async()=>{
 const t=await fixture();try{
 const b=t.view.plan.buildings[0];b.position=[10,20];b.rotation=90;b.items=[t.dock];t.view.plan.site.furniture=[t.mower];
 t.dock.asset='builtin-mower-dock';t.dock.rotation=0;await hostItem(t,t.dock,[2,3]);
 const dockNode=new THREE.Group();dockNode.userData.pieceId='d';dockNode.position.y=2.5;t.view.scene.add(dockNode);
 const origin=[7-.2/.3048,22],near=(a,b)=>assert.ok(Math.abs(a-b)<1e-5,`${a} != ${b}`);
 t.layer.update();near(t.node.position.x,origin[0]*.3048);near(t.node.position.z,-origin[1]*.3048);near(t.node.position.y,2.54);
 t.states['lawn_mower.yard'].state='mowing';t.update();near(t.node.position.x,origin[0]*.3048);near(t.node.position.z,-origin[1]*.3048);
 t.states['device_tracker.yard'].attributes.latitude+=10/3.28084/110540;t.update();
 await t.open();assert.equal(t.button('Fix rotation').disabled,false);
 t.view.pick=()=>({kind:'terrain',point:[(origin[0]-10)*.3048,0,-origin[1]*.3048]});
 await press(t.button('Fix rotation'));await t.tapAt([500,500]);near(t.ops.at(-1).properties.bearing_fix_deg,90);
 // A free building object uses position; an orphaned host cannot break the layer.
 delete t.dock.host;t.dock.position=[2,3,0];b.items.push({id:'orphan',object_kind:'mower',host:{floor:'missing',u:0,v:0}});
 t.states['lawn_mower.yard'].state='docked';t.layer.update();near(t.node.position.x,origin[0]*.3048);
 assert.equal(document.querySelector('[data-mower-label="orphan"]'),null);
 }finally{t.dispose();}
});
check('HA blip holds last lawn pose and unavailable first open parks',async()=>{
 const t=await fixture();try{
 t.states['lawn_mower.yard'].state='mowing';t.states['device_tracker.yard'].attributes.latitude+=10/3.28084/110540;t.update();
 const position=t.node.position.clone();t.current.stale=()=>true;for(const f of t.listeners)f();t.layer.draw();
 assert.ok(t.node.position.equals(position));assert.match(document.querySelector('[data-mower-label="m"]').textContent,/Position stale/);
 t.current.stale=()=>false;t.update();assert.doesNotMatch(document.querySelector('[data-mower-label="m"]').textContent,/Position stale/);
 }finally{t.dispose();}
 const offline=await fixture(true,true);try{
 offline.states['lawn_mower.yard'].state='mowing';offline.states['device_tracker.yard'].attributes.latitude+=10/3.28084/110540;offline.update();
 assert.ok(Math.abs(offline.node.position.x-2*.3048)<1e-6);assert.ok(Math.abs(offline.node.position.z+3*.3048)<1e-6);
 assert.doesNotMatch(document.querySelector('[data-mower-label="m"]').textContent,/Position stale/);
 }finally{offline.dispose();}
});
check('rotation correction wraps sum and pivots about park point',async()=>{
 const t=await fixture();try{
 t.dock.asset='builtin-mower-dock';t.dock.rotation=0;t.mower.bearing_fix_deg=170;
 t.states['lawn_mower.yard'].state='mowing';t.states['device_tracker.yard'].attributes.latitude+=10/3.28084/110540;t.layer.update();await t.open();
 const a=170*Math.PI/180,origin=[2,3+.2/.3048];
 t.view.pick=()=>({kind:'terrain',point:[(origin[0]-10*Math.cos(a))*.3048,0,-(origin[1]-10*Math.sin(a))*.3048]});
 await press(t.button('Fix rotation'));await t.tapAt([500,500]);assert.ok(Math.abs(t.ops.at(-1).properties.bearing_fix_deg+100)<1e-5);
 }finally{t.dispose();}
});
check('live keeper mounts offline mowers and stops them with cars',async()=>{
 const {keepLive}=await import(file('static/twin/live/live.js'));
 const t=await rig({devices:[]});t.live.stop();t.view.live=null;t.view.plan.site={furniture:[{id:'m',object_kind:'mower',at:[1,2]}]};
 const keeper=keepLive(t.view,{api:async()=>({ok:true,json:async()=>({available:false})})});
 try{await keeper.check();assert.ok(t.view.mowers);t.view.mowers.draw();assert.ok(document.querySelector('[data-mower-label="m"]'));}
 finally{keeper.stop();assert.equal(t.view.mowers,null);assert.equal(document.querySelector('[data-mower-label="m"]'),null);t.cleanup();}
});
let passed=0;for(const [n,f]of checks){try{await f();passed++;console.log('  ok '+n);}catch(e){console.error('FAIL '+n,e.stack);}}
assert.equal(passed,checks.length);assert.deepEqual(domErrors,[]);
"""

def rendered_models():
    from pathlib import Path
    from test_twin_yard_reuse_js import PREFIX
    from twin_editor_dom import run_node
    driver = PREFIX + r"""
const T=await import('three');
const {buildTwin,mergeStatic}=await import(file('static/twin/twin_generator.js'));
const {buildYard}=await import(file('static/twin/twin_yard.js'));
const {rememberImport}=await import(file('static/twin/twin_library.js'));
globalThis.ProgressEvent=class {constructor(type,values){Object.assign(this,values);}};
window.location={href:'http://house.test/house/twin'};
const asset='import-'+'43'.repeat(16),vertices=new Float32Array([-1,0,-.1,1,0,-.1,0,1,.1]);
const gltf={asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0}],meshes:[{primitives:[{attributes:{POSITION:0}}]}],
 buffers:[{uri:'mesh.bin',byteLength:36}],bufferViews:[{buffer:0,byteLength:36}],accessors:[{bufferView:0,componentType:5126,count:3,type:'VEC3',min:[-1,0,-.1],max:[1,1,.1]}]};
rememberImport({id:asset,model:'model.gltf',files:{'model.gltf':true,'mesh.bin':true}});
globalThis.fetch=async input=>new Response((typeof input==='string'?input:input.url).includes('mesh.bin')?Buffer.from(vertices.buffer):JSON.stringify(gltf));
const mower={id:'robot',asset,object_kind:'mower',at:[5,6],rotation:37};
for(const viewing of [false,true]){
 const yard=(await buildYard({buildings:[],site:{furniture:[mower]}},{materials:{}},'low',{viewing})).group;
 let node;yard.traverse(o=>{if(o.userData.twinMower)node=o;});
 assert.equal(!!node,viewing,'only viewer keeps a movable model');
 if(viewing){assert.equal(node.userData.pieceId,'robot');const mesh=node.children[0];const old=mesh.matrixWorld.clone();node.position.x+=10;yard.updateMatrixWorld(true);assert.notDeepEqual(mesh.matrixWorld,old);}
 const b={id:'b',position:[2,3],base:0,rotation:30,levels:[{id:'L1',elevation:0,ceiling:9,outline:[[0,0],[20,0],[20,20],[0,20]]}],
  joints:[],walls:[],rooms:[],openings:[],items:[{...mower,level:'L1'}],roof:{sections:[]}};
 const model=buildTwin({units:'ft',buildings:[b],site:{},materials:{}},{materials:{}},'low',{viewing});await model.ready;
 node=null;model.root.traverse(o=>{if(o.userData.twinMower)node=o;});assert.equal(!!node,viewing,'building models stay movable only in viewer');
 if(viewing){assert.equal(node.userData.pieceId,'robot');assert.ok(model.pieces.get('b:robot').length);}
}
console.log('real yard/building models survive batching; editor rendering stays authored');
"""
    code, output = run_node(driver, {'root': Path(__file__).resolve().parents[1].as_posix()})
    print(output)
    return code or 0


if __name__ == '__main__':
    first = run(DRIVER)
    second = rendered_models()
    sys.exit(first or second)
