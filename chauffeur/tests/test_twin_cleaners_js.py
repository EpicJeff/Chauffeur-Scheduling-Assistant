"""Exercise cleaner scene, cards, requests and lifetime in the live Node rig."""
from twin_live_node_rig import run
DRIVER = r"""
const {mountCleaners}=await import(file('static/twin/live/cleaners.js'));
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
 await press(button('Clean 2 rooms next'));
 assert.deepEqual(requests.find(r=>r.path.includes('/clean') && !r.path.includes('/rooms')).body,{rooms:[['b','r'],['b','h']]});
 await press(button('Pause'));assert.deepEqual(requests.filter(r=>r.path==='api/ha/card/service').at(-1),{path:'api/ha/card/service',body:{domain:'vacuum',service:'pause',data:{entity_id:'vacuum.demo'}}});
 await press(button('Dock'));assert.equal(requests.filter(r=>r.path==='api/ha/card/service').at(-1).body.service,'return_to_base');
 t.states['vacuum.demo']={state:'cleaning',attributes:{supported_features:0}};await t.live.refresh();controller.update(new Set());await wait(0);
 assert.equal(timers.size,1);assert.equal(button('Pause'),undefined);assert.equal(button('Dock'),undefined);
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

// The actual modes and HTTP client share the already-created washes and labels.
const u=await rig({devices:[]});u.live.stop();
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
 u.layout.cleaner_sources={v:{vacuum:'vacuum.demo',battery:'sensor.charge'}};
 u.live=await liveModule.mountLive(u.view,{api:u.api});
 assert.ok(document.querySelector('[data-mode="cleaning"]'));
 assert.ok(stream);stream.onmessage({data:JSON.stringify({entity_id:'sensor.charge',state:{state:'87',attributes:{}}})});await wait(0);
 assert.equal(u.live.peek()['sensor.charge'].state,'87');
 u.live.setMode('cleaning');await wait(0);u.view.render();
 const washes=[];u.view.scene.traverse(o=>{if(o.userData.lightWash)washes.push(o);});
 assert.equal(washes.length,1);const geometry=washes[0].geometry,material=washes[0].material;
 assert.equal(material.color.getHexString(),'34d399');assert.ok(washes[0].parent.visible);
 assert.ok(document.querySelector('.twin-climate-labels').textContent.includes('Kitchen'));
 let prevented=false;const up=e=>{prevented=e.defaultPrevented;};u.canvas.addEventListener('pointerup',up);
 await u.tapAt([100,100]);assert.ok(prevented);assert.ok(document.querySelector('[data-cleaner-room][aria-pressed="true"]'));
 u.canvas.removeEventListener('pointerup',up);
 let card=document.querySelector('[data-cleaner-card="v"]');
 await press([...card.querySelectorAll('button')].find(n=>n.textContent==='Clean Kitchen next'));
 assert.ok(card.textContent.includes('The robot is busy.'));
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
"""
if __name__ == '__main__': raise SystemExit(run(DRIVER))
