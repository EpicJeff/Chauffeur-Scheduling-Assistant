"""Run yard-room navigation and live controls through the mounted JS paths."""
from pathlib import Path
import sys

from twin_editor_dom import PRELUDE, run_node
from twin_live_node_rig import run as run_live

ROOT = Path(__file__).resolve().parents[1]

NAVIGATION = PRELUDE + r"""
const {mountTwin} = await import(file('static/twin/twin_view.js'));
const {deviceAtLevel} = await import(file('static/twin/levels.js'));
const rect = (x,y) => [[x,y],[x+10,y],[x+10,y+10],[x,y+10]];
const b = {id:'b',position:[0,0],levels:[{id:'L1',elevation:0,ceiling:8,outline:rect(0,0)}],
 rooms:[{id:'inside',level:'L1',polygon:rect(0,0)}],walls:[],openings:[],lights:[],roof:{sections:[]}};
const host = new Element(); document.body.append(host);
const v = await mountTwin(host,{plan:{buildings:[b],site:{
 terraces:[{polygon:[[15,-5],[55,-5],[55,15],[15,15]],height:4,blend:0}],
 yard_rooms:[{id:'pool',name:'Pool deck',polygon:rect(20,0)},{id:'grill',name:'Grill',polygon:rect(40,0)}]},materials:{}},
 kit:{materials:{}},tier:'low',bake:false});
await test('yard House target, orbit framing, no room outline, back and orbit-only drags',()=>{
 const l = v.levels; assert.equal(l.snapshot().level,'house'); l.draw();
 const button = host.querySelector('[data-level-room="pool"]'); assert.ok(button); assert.equal(button.hidden,false); click(button);
 assert.deepEqual(l.snapshot(),{level:'room',building:null,floor:null,room:'pool'});
 l.go({room:'pool'},{immediate:true});
 // User, 2026-11-14: "Orbiting instead of top down is fine" - outside rooms orbit.
 assert.equal(v.controls.enableRotate,true); assert.equal(v.state.view,'ext'); assert.equal(v.state.camera,'orbit');
 assert.ok(Math.abs(v.controls.target.x - 25 * .3048) < 1e-6);
 assert.ok(Math.abs(v.controls.target.y - 4 * .3048) < 1e-6);
 assert.ok(Math.abs(v.controls.target.z + 5 * .3048) < 1e-6);
 assert.ok(v.camera.position.clone().sub(v.controls.target).normalize().y < .99,'an angle, not straight down');
 // User, 2026-11-17: the outline of an open yard room is dropped on the view page.
 let outlines = 0; v.scene.traverse(o => { if (o.isLine && String(o.name).startsWith('yard-room-outline')) outlines++; });
 assert.equal(outlines,0,'no yard room outline in the scene');
 assert.equal(textOf(document.getElementById('twin-path')),'House \u203a Pool deck');
 const before=v.camera.position.clone();
 assert.equal(l.swipe,undefined); assert.equal(l.snapshot().room,'pool');
 assert.ok(v.camera.position.equals(before),'yard swipe leaves the camera unchanged');
 assert.ok(l.up()); assert.equal(l.snapshot().level,'house');
 l.go({building:'b',room:'inside'},{immediate:true});
 assert.equal(l.swipe,undefined); assert.equal(l.snapshot().room,'inside'); assert.equal(v.camera.fov,60);
});
await test('yard attention markers are limited to House and their own room',()=>{
 const row = {yard:true,building:null,room:'pool',look:'attention'};
 for (const level of ['floor','building']) assert.equal(deviceAtLevel({level,building:'b'},row),false);
 assert.ok(deviceAtLevel({level:'house'},row));
 assert.ok(deviceAtLevel({level:'room',building:null,room:'pool'},row));
 assert.equal(deviceAtLevel({level:'room',building:null,room:'grill'},row),false);
});
await test('level navigation frames yard rooms to fill the screen and enters indoor rooms at eye height',async()=>{
 const THREE=await import('three'),sizes=[];
 for(const outdoor of [false,true]){
  v.levels.go({building:outdoor?null:'b',room:outdoor?'pool':'inside'},{immediate:true});
  v.camera.updateMatrixWorld(true);
  if(!outdoor){assert.equal(v.camera.fov,60);assert.equal(v.camera.near,.05);assert.ok(Math.abs(v.camera.position.y/.3048-5.33)<.01);continue;}
  const points=rect(outdoor?20:0,0).map(([x,y])=>new THREE.Vector3(x*.3048,(outdoor?4:0)*.3048,-y*.3048).project(v.camera));
  assert.ok(points.every(p=>Math.abs(p.x)<1&&Math.abs(p.y)<1&&Math.abs(p.z)<1));
  const size=[(Math.max(...points.map(p=>p.x))-Math.min(...points.map(p=>p.x)))*v.camera.aspect/2,
    (Math.max(...points.map(p=>p.y))-Math.min(...points.map(p=>p.y)))/2];
  const short=Math.min(v.camera.aspect,1);assert.ok(Math.min(...size)/short>=.5);
  sizes.push(size);
 }
 // The yard room still fits in orbit; the indoor room uses a fixed eye point.
});
await test('editor yard selection outline uses lot feet once and clears on deselection',async()=>{
 const THREE = await import('three');
 const shell = new Element(); shell.className = 'editor-shell';
 const editorHost = new Element(); shell.append(editorHost); document.body.append(shell);
 const editor = await mountTwin(editorHost,{plan:structuredClone(v.plan),kit:{materials:{}},tier:'low',bake:false});
 const selectionLines = () => { const found = []; editor.scene.traverse(o=>{
   if (o.isLine && o.userData.isHover === false) found.push(o);
 }); return found; };
 try {
  editor.setSelection({selected:{kind:'yard_rooms',id:'pool',building:null},hover:null,room:null});
  editor.scene.updateMatrixWorld(true);
  const lines = selectionLines(); assert.equal(lines.length,1);
  const first = new THREE.Vector3().fromBufferAttribute(lines[0].geometry.attributes.position,0).applyMatrix4(lines[0].matrixWorld);
  assert.ok(Math.abs(first.x - 20 * .3048) < 1e-6,'lot x receives only the scene feet scale');
  assert.ok(Math.abs(first.y - (4 + .06) * .3048) < 1e-6,'outline rests above local ground');
  assert.ok(Math.abs(first.z) < 1e-6);
  editor.setSelection({selected:null,hover:null,room:null});
  assert.equal(selectionLines().length,0,'deselection removes the editor outline');
 } finally { editor.dispose(); shell.remove(); }
});
v.dispose(); finish();
"""

LIVE = r"""
const {roomFacts} = await import(file('static/twin/live/room_cards.js'));
const {groundAt} = await import(file('static/twin/twin_ground.js'));
const checks = [], check = (name, fn) => checks.push([name,fn]);
const yard = {building:null,level:null,room:'patio',yard:true,name:'Patio',area_id:'patio',lights:[],
 polygon_world:[[-10,-10],[10,-10],[10,10],[-10,10]]};
const t = await rig({rooms:[yard],devices:[
 {device_id:'explicit',name:'Moved lamp',kind:'light',entity_id:'light.moved',state:'on',area_id:'garage',at:[0,0,2],attributes:{brightness:128}},
 {device_id:'area',name:'Patio plug',kind:'switch',entity_id:'switch.patio',state:'on',area_id:'patio'},
]});
t.live.stop();
Object.assign(t.layout.devices[0],{building:null,room:'patio',yard:true});
t.layout.markers = [{...t.layout.devices[0],building:null,level:null,room:'patio',yard:true,at:[0,0,2],placed:true}];
t.view.plan.site = {yard_rooms:[{id:'patio',name:'Patio',polygon:yard.polygon_world}],
 terraces:[{polygon:yard.polygon_world,height:6,blend:0}]};
let navigation = {level:'house',building:null,floor:null,room:null};
t.view.levels = {snapshot:()=>({...navigation}),tap:()=>false};
t.live = await liveModule.mountLive(t.view,{api:t.api}); assert.ok(t.live,'yard live layer mounts');
check('mounted yard marker uses terrain plus offset and shows only in its own yard room',()=>{
 const sprite = t.sprite('explicit'); assert.ok(sprite);
 assert.ok(Math.abs(sprite.position.y - (groundAt(t.view.plan,0,0) + 2) * FT) < 1e-6);
 // Hidden at House until its yard room is focused (user, 2026-11-14).
 t.live.draw(); assert.equal(sprite.visible,false);
 navigation = {level:'floor',building:'b',floor:'L1',room:null}; t.live.draw(); assert.equal(sprite.visible,false);
 navigation = {level:'room',building:null,floor:null,room:'patio'}; t.live.draw(); assert.equal(sprite.visible,true);
 navigation = {level:'room',building:null,floor:null,room:'other'}; t.live.draw(); assert.equal(sprite.visible,false);
});
check('yard card and room panel include explicit devices outside the HA area',async()=>{
 const facts = roomFacts(yard,t.layout.devices,t.states);
 assert.ok(facts.some(f=>f.text==='1 on'),'outside-area placed light contributes to the shared facts');
 const card = t.host.querySelector('[data-room-card]'); assert.ok(card); assert.match(card.textContent,/Patio/); assert.match(card.textContent,/1 on/);
 assert.deepEqual(t.live.devices('patio',yard).map(d=>d.device_id).sort(),['area','explicit']);
 t.live.openRoom(null,'patio');
 const panel = document.getElementById('twin-room-panel'); assert.equal(panel.hidden,false);
 const nodes = panel.querySelectorAll('[data-device-id]'); assert.equal(nodes.length,2);
 const explicit = nodes.find(node=>node.dataset.deviceId==='explicit'); assert.ok(explicit);
 const toggle = explicit.querySelector('button[role="switch"]'); assert.ok(toggle); assert.equal(toggle.getAttribute('aria-checked'),'true');
 await press(toggle); assert.equal(t.calls.at(-1).data.entity_id,'light.moved'); assert.equal(t.calls.at(-1).service,'toggle');
 assert.equal(t.states['light.moved'].state,'off');
});
check('small yard and indoor room cards fill the viewport without clipping',async()=>{
 const {LEVEL_TUNING}=await import(file('static/twin/levels.js'));
 const results={};
 for(const outdoor of [false,true]){
  const polygon=[[20,0],[26,0],[26,6],[20,6]],row={building:outdoor?null:'b',room:'r',level:outdoor?null:'L1',
    yard:outdoor,name:outdoor?'Pool deck':'Inside',area_id:'kitchen',lights:['light.test'],polygon_world:polygon};
  const t=await rig({rooms:[row],devices:[{device_id:'lamp',name:'Lamp',kind:'light',entity_id:'light.test',state:'on'}]});
  try{
   t.view.plan.buildings[0].rooms[0].polygon=polygon;
   t.view.plan.site={yard_rooms:outdoor?[{id:'r',name:'Pool deck',polygon}]:[],terraces:[]};
   const target=new THREE.Vector3(23*FT,0,-3*FT);
   const axis=outdoor?new THREE.Vector3(Math.sin(LEVEL_TUNING.orbitYawDefault)*Math.sin(LEVEL_TUNING.orbitPolarDefault),
     Math.cos(LEVEL_TUNING.orbitPolarDefault),Math.cos(LEVEL_TUNING.orbitYawDefault)*Math.sin(LEVEL_TUNING.orbitPolarDefault)):new THREE.Vector3(0,1,0);
   t.view.controls.target.copy(target);t.camera.up.set(0,outdoor?1:0,outdoor?0:-1);
   t.camera.position.copy(target).addScaledVector(axis,100);t.camera.lookAt(target);t.live.draw();
   const card=t.host.querySelector('[data-room-card]');assert.ok(card&&!card.hidden);
   await press(card);await wait(550);t.camera.updateMatrixWorld(true);
   const projected=polygon.map(([x,y])=>new THREE.Vector3(x*FT,0,-y*FT).project(t.camera));
   const width=(Math.max(...projected.map(p=>p.x))-Math.min(...projected.map(p=>p.x)))*1400/2;
   const height=(Math.max(...projected.map(p=>p.y))-Math.min(...projected.map(p=>p.y)))*1000/2;
   const distance=t.camera.position.distanceTo(t.view.controls.target);
   results[outdoor?'yard':'indoor']={width:width/1000,height:height/1000,distance};
   console.log(`framing ${outdoor?'yard':'indoor'}: ${JSON.stringify(results[outdoor?'yard':'indoor'])}`);
   assert.ok(projected.every(p=>Math.abs(p.x)<1&&Math.abs(p.y)<1&&Math.abs(p.z)<1),'all corners stay inside the real camera frustum');
   assert.ok(Math.min(width,height)>=500,`${row.name}: both projected dimensions span at least half the shorter viewport side`);
   if(!outdoor){
    const oldDistance=6*FT*.75/Math.tan(t.camera.fov*Math.PI/360);
    assert.ok(Math.abs(distance-oldDistance)<1e-6,'indoor framing distance stays unchanged');
   }
  }finally{t.cleanup();}
 }
 assert.ok(Math.min(results.yard.width,results.yard.height)>=Math.min(results.indoor.width,results.indoor.height)*.75,'comparable footprint on screen');
});
check('House cluster tap resets look-up tilt before retargeting the camera',async()=>{
 const {OrbitControls}=await import('three/addons/controls/OrbitControls.js');
 const {createLevels}=await import(file('static/twin/levels.js'));
 const t=await rig({devices:['a','b'].map(id=>({device_id:id,name:id,kind:'light',entity_id:`light.${id}`,state:'on',at:[20,10,4]}))});
 try{
  t.live.stop();
  // House shows fire-pit fixtures even before a room is focused.
  t.layout.markers.forEach(marker=>marker.fire_pit=true);
  t.camera.up.set(0,1,0);t.view.state={view:'ext'};t.view.pick=()=>null;
  t.view.controls=new OrbitControls(t.camera,t.canvas);
  t.view.levels=createLevels(t.view,{host:t.host,visibility:()=>{}});
  t.view.levels.go({level:'house'},{immediate:true,idle:true});
  t.view.levels.setTilt(.3);assert.equal(t.view.levels.tilt(),.3);
  t.live=await liveModule.mountLive(t.view,{api:t.api});t.view.live=t.live;t.live.draw();
  let cluster;t.view.scene.traverse(o=>{if(o.visible&&o.userData.cluster?.length===2)cluster=o;});
  assert.ok(cluster,'two overlapping House markers form a tappable cluster');
  cluster.updateMatrixWorld(true);t.camera.updateMatrixWorld(true);
  const p=cluster.getWorldPosition(new THREE.Vector3()).project(t.camera);
  await t.tapAt([(p.x+1)*1400/2,(1-p.y)*1000/2]);
  assert.equal(t.view.levels.tilt(),0,'cluster framing clears the previous look-up tilt');
  assert.equal(t.view.cameraTransition,true,'the tap starts camera framing');
 }finally{t.view.cancelCameraMotion?.();t.view.levels?.stop();t.view.controls.dispose();t.cleanup();}
});
let failed = 0;
try { for (const [name,fn] of checks) { try { await fn(); console.log('  ok  ',name); } catch(error) {failed++;console.error('  FAIL',name,error.stack);} } }
finally { t.cleanup(); }
assert.deepEqual(domErrors,[]); assert.deepEqual(escaped,[]);
console.log(`${checks.length-failed}/${checks.length} yard live checks passed`); process.exit(failed?1:0);
"""


if __name__ == '__main__':
    code, output = run_node(NAVIGATION, {'root': ROOT.as_posix()})
    print(output)
    live_code = run_live(LIVE, prefix='chauffeur_yard_rooms_')
    sys.exit(code or live_code or 0)
