"""Pinned cameras: real feed lifecycle and screen-space layout in the Node DOM rig."""
import sys
import twin_live_node_rig as R
from test_twin_camera_feed_js import DRIVER as FEED_DRIVER

DRIVER = FEED_DRIVER.split('const checks=[];')[0] + r"""
const {mountSecurityCards,cardAnchor,cardWidth,relaxCards,LIVE_CARDS}=await import(file('static/twin/live/security_cards.js'));
const checks=[],check=(n,f)=>checks.push([n,f]);
function setup(tier='high',count=1,realRing=false) {
 const canvas=document.createElement('canvas'); document.body.append(canvas);
 canvas.getBoundingClientRect=()=>({left:0,top:0,width:1200,height:800,right:1200,bottom:800});
 const camera=new THREE.PerspectiveCamera(60,1.5,.1,200); camera.position.set(0,0,12);camera.lookAt(0,0,0);camera.updateMatrixWorld(true);
 const cameras=Array.from({length:count},(_,i)=>({marker:{kind:i===1?'sensor':'camera',entity_id:'camera.card'+i,device_id:'card'+i,name:'Porch',offered:true},
 spec:{origin:new THREE.Vector3(i,0,0),axis:new THREE.Vector3(1,0,0),length:2}}));
 cameras.push({marker:{kind:'light',entity_id:'light.skip'}});
 const view={tier,camera,renderer3:{domElement:canvas},levels:{snapshot:()=>({level:'house'})}};
 let taken=null;
 let ringHandle=null;
 const live={state:()=>({state:'idle',attributes:{}}),subscribe:()=>()=>{},marker:id=>cameras.find(c=>c.marker.device_id===id)?.marker,openRing:row=>{
   if(realRing){ringHandle.open(row);return;}
   taken=cameraControls({row});document.body.append(taken);
 }};
 if(realRing)ringHandle=mountRing(view,live,{hit:()=>null,position:()=>({x:600,y:400}),tap:()=>{},scene:()=>{},dismiss:()=>{}});
 const layer=mountSecurityCards({view,live,cameras});
 return {layer,view,live,cameras,ringHandle,card:()=>document.querySelector('.twin-security-card'),ring:()=>taken,
 cleanup(){ringHandle?.stop();taken?.stop();taken?.remove();layer.stop();canvas.remove();}};
}
// Instrument browser layout APIs, including the canvas's own rect implementation.
function countReads() {
 const counts={rect:0,css:0,height:0},undo=[];
 for(const node of document.querySelectorAll('*')) {
   const ownRect=Object.getOwnPropertyDescriptor(node,'getBoundingClientRect'),rect=node.getBoundingClientRect;
   node.getBoundingClientRect=function(){counts.rect++;return rect.call(this);};
   undo.push(()=>{if(ownRect)Object.defineProperty(node,'getBoundingClientRect',ownRect);else delete node.getBoundingClientRect;});
   const ownHeight=Object.getOwnPropertyDescriptor(node,'offsetHeight'),height=node.offsetHeight;
   Object.defineProperty(node,'offsetHeight',{configurable:true,get(){counts.height++;return height;}});
   undo.push(()=>{if(ownHeight)Object.defineProperty(node,'offsetHeight',ownHeight);else delete node.offsetHeight;});
 }
 const css=globalThis.getComputedStyle;
 globalThis.getComputedStyle=(...args)=>{counts.css++;return css(...args);};
 undo.push(()=>{globalThis.getComputedStyle=css;});
 counts.rect=counts.css=counts.height=0;
 return {counts,stop(){undo.forEach(fn=>fn());}};
}
function noTokenInCards() {
 for(const node of document.querySelectorAll('.twin-security-cards img, .twin-security-cards video, .twin-security-card-poster')) {
   assert.doesNotMatch(String(node.src||''),/device_token|token=/);
   assert.doesNotMatch(String(node.poster||''),/device_token|token=/);
 }
}
check('one_card_per_camera_and_anchor_width_math',()=>{
 const t=setup('high',2);try{
 assert.equal(document.querySelectorAll('.twin-security-card').length,2);
 assert.deepEqual(cardAnchor({origin:new THREE.Vector3(1,2,3),axis:new THREE.Vector3(0,1,0),length:10}).toArray(),[1,6,3]);
 assert.equal(cardWidth(1),280);assert.equal(cardWidth(6),280);assert.equal(cardWidth(18),220);assert.equal(cardWidth(30),160);assert.equal(cardWidth(60),160);
 }finally{t.cleanup();}
});
check('relaxation_separates_and_clamps',()=>{
 const safe={left:8,top:8,right:700,bottom:700};
 const rects=relaxCards([{x:100,y:100,width:240,height:170},{x:100,y:100,width:240,height:170}],safe);
 const [a,b]=rects;
 assert.ok(a.x+a.width<=b.x||b.x+b.width<=a.x||a.y+a.height<=b.y||b.y+b.height<=a.y);
 for(const r of rects){assert.ok(r.x>=8&&r.y>=8&&r.x+r.width<=700&&r.y+r.height<=700);}
 const [card,ring]=relaxCards([{x:450,y:8,width:240,height:170},{x:200,y:8,width:400,height:400,fixed:true}],safe);
 assert.ok(card.x+card.width<=ring.x||card.x>=ring.x+ring.width||card.y>=ring.y+ring.height);
 assert.deepEqual(ring,{x:200,y:8,width:400,height:400,fixed:true});
});
check('settled_frames_have_no_dom_writes',async()=>{
 const t=setup();try{t.layer.draw('security');await flush();t.layer.draw('security');
 let writes=0;const nodes=[...document.querySelectorAll('.twin-security-cards *'),document.querySelector('.twin-security-cards')];
 for(const node of nodes){node.style=new Proxy(node.style,{set(o,k,v){writes++;o[k]=v;return true;}});
 for(const prop of ['hidden','textContent']){let value=node[prop];Object.defineProperty(node,prop,{configurable:true,get:()=>value,set:v=>{writes++;value=v;}});}}
 const reads=countReads();
 for(let i=0;i<20;i++)t.layer.draw('security');assert.equal(writes,0);
 reads.stop();assert.deepEqual(reads.counts,{rect:0,css:0,height:0});
 }finally{t.cleanup();}
});
check('orbit_has_no_per_frame_height_or_style_reads',async()=>{
 const t=setup();try{
 t.layer.draw('security');await flush();t.layer.draw('security');
 const reads=countReads();
 for(let i=0;i<20;i++){t.view.camera.position.x+=.01;t.view.camera.updateMatrixWorld(true);t.layer.draw('security');}
 reads.stop();assert.equal(reads.counts.height,0);assert.equal(reads.counts.css,0);assert.equal(reads.counts.rect,0);
 }finally{t.cleanup();}
});
check('motion_settle_refreshes_geometry_once',async()=>{
 const t=setup();try{
 t.layer.draw('security');await flush();t.layer.draw('security');
 t.view.camera.position.x+=.01;t.view.camera.updateMatrixWorld(true);t.layer.draw('security');
 await advance(150);
 const reads=countReads();t.layer.draw('security');
 const refresh={...reads.counts};assert.ok(refresh.rect>0);
 for(let i=0;i<20;i++)t.layer.draw('security');
 reads.stop();assert.deepEqual(reads.counts,refresh);
 }finally{t.cleanup();}
});
check('safe_area_observers_track_chat_class_and_disconnect',async()=>{
 const oldResize=globalThis.ResizeObserver,oldMutation=globalThis.MutationObserver;
 const nodes=['panel-shelf','panel-fade','chat-overlay-container','twin-modes'].map(id=>{
   const node=document.createElement('div');node.id=id;document.body.append(node);return node;
 });
 const chat=nodes[2];chat.style.visibility='hidden';
 chat.getBoundingClientRect=()=>({left:0,top:450,right:1200,bottom:800,width:1200,height:350});
 let resize,mutation;
 globalThis.ResizeObserver=class{
   constructor(fn){this.fn=fn;this.nodes=[];resize=this;}
   observe(node){this.nodes.push(node);}disconnect(){this.disconnected=true;}
 };
 // Deliver attribute records at a microtask boundary, as a browser observer does.
 globalThis.MutationObserver=class{
   constructor(fn){this.fn=fn;mutation=this;}
   observe(node,options){
     this.node=node;this.options=options;
     let value=node.className;
     Object.defineProperty(node,'className',{configurable:true,get:()=>value,set:next=>{
       value=next;queueMicrotask(()=>{if(!this.disconnected)this.fn([{target:node,attributeName:'class'}]);});
     }});
   }
   disconnect(){this.disconnected=true;}
 };
 const t=setup();try{
 assert.ok(nodes.every(node=>resize.nodes.includes(node)));
 assert.equal(mutation.node,chat);
 assert.deepEqual(mutation.options,{attributes:true,attributeFilter:['class','style']});
 t.layer.draw('security');await flush();t.layer.draw('security');
 const before=t.card().style.transform;
 const reads=countReads();
 chat.classList.toggle('open');chat.style.visibility='visible';await flush();
 t.layer.draw('security');
 const refresh={...reads.counts};assert.equal(refresh.css,3);
 assert.notEqual(t.card().style.transform,before,'the opened chat changes the safe bottom');
 for(let i=0;i<20;i++)t.layer.draw('security');
 reads.stop();assert.deepEqual(reads.counts,refresh,'one geometry refresh after the mutation');
 const button=document.createElement('button');chat.append(button);
 const child=countReads();
 button.dispatchEvent(new Event('transitionend',{bubbles:true}));
 for(let i=0;i<5;i++)t.layer.draw('security');
 child.stop();assert.equal(child.counts.css||0,0,'a child transition does not re-measure');
 const settled=countReads();
 chat.dispatchEvent(new Event('transitionend'));
 for(let i=0;i<20;i++)t.layer.draw('security');
 settled.stop();assert.equal(settled.counts.css,3,'one geometry refresh after the chat transition ends');
 }finally{
 t.cleanup();assert.equal(resize.disconnected,true);assert.equal(mutation.disconnected,true);
 nodes.forEach(node=>node.remove());globalThis.ResizeObserver=oldResize;globalThis.MutationObserver=oldMutation;
 }
});
check('poster_contains_video_and_image_at_capped_device_resolution',async()=>{
 const oldDpr=window.devicePixelRatio;
 try{window.devicePixelRatio=3;
 for(const kind of ['video','img']){
 const t=setup();if(kind==='img')streams=[];
 const proto=Object.getPrototypeOf(t.view.renderer3.domElement),getContext=proto.getContext,draws=[];
 try{
 t.layer.draw('security');await flush();t.layer.draw('security');
 const source=t.card().querySelector(kind);assert.ok(source);
 Object.assign(source,kind==='video'?{videoWidth:640,videoHeight:480,readyState:2}:{naturalWidth:640,naturalHeight:480});
 proto.getContext=()=>({drawImage(...args){draws.push(args);}});
 const width=parseFloat(t.card().style.width);
 t.card().dispatchEvent(new MouseEvent('click',{bubbles:true}));await flush();
 const shot=t.card().querySelector('canvas');assert.ok(shot);
 assert.equal(shot.width,Math.round(width*2));assert.equal(shot.height,Math.round(width*9/16*2));
 assert.equal(draws.length,1);
 const [media,x,y,dw,dh]=draws[0];assert.equal(media,source);
 assert.equal(dw/dh,4/3);assert.ok(x>0);assert.equal(y,0);
 assert.equal(x*2+dw,shot.width);assert.equal(dh,shot.height);
 assert.equal(t.ring().querySelector(kind),source,'handover still moves the same feed');
 }finally{proto.getContext=getContext;t.cleanup();}
 }
 }finally{window.devicePixelRatio=oldDpr;}
});
check('unready_or_zero_size_sources_never_draw_a_poster',async()=>{
 for(const state of ['connecting','zero-video','unready-video','zero-image']){
 const t=setup();if(state==='zero-image')streams=[];
 const proto=Object.getPrototypeOf(t.view.renderer3.domElement),getContext=proto.getContext;
 let draws=0;
 try{
 t.layer.draw('security');
 if(state!=='connecting')await flush();
 const source=t.card().querySelector(state==='zero-image'||state==='connecting'?'img':'video');assert.ok(source);
 Object.assign(source,state==='zero-image'||state==='connecting'?{naturalWidth:0,naturalHeight:0}:
   {videoWidth:state==='zero-video'?0:640,videoHeight:480,readyState:state==='unready-video'?1:2});
 proto.getContext=()=>({drawImage(){draws++;}});
 t.card().dispatchEvent(new MouseEvent('click',{bubbles:true}));await flush();
 assert.equal(draws,0,state);assert.equal(t.card().querySelector('.twin-security-card-media').childNodes.length,0,state);
 }finally{proto.getContext=getContext;t.cleanup();}
 }
});
check('high_low_and_handover_have_no_token_posters',async()=>{
 for(const tier of ['high','low']) {
 const t=setup(tier,1,true);try{
 t.layer.draw('security');await flush();t.layer.draw('security');noTokenInCards();
 t.card().dispatchEvent(new MouseEvent('click',{bubbles:true}));await flush();noTokenInCards();
 assert.equal(t.card().querySelector('img'),null);
 if(tier==='high')assert.equal(t.card().dataset.state,'handed-over');
 }finally{t.cleanup();}
 }
});
check('marker_open_borrows_live_card_without_a_second_peer_or_offer',async()=>{
 const t=setup('high',1,true);try{
 t.layer.draw('security');await flush();const media=t.card().querySelector('video');
 t.live.openRing(t.cameras[0].marker);await flush();
 assert.equal(pcs.length,1);assert.equal(offers().length,1);
 assert.ok(document.querySelector('[data-ring]').contains(media));assert.equal(t.card().dataset.state,'handed-over');
 assert.equal(t.card().querySelector('img'),null);noTokenInCards();
 }finally{t.cleanup();}
});
check('low_card_and_marker_taps_pause_stills_until_ring_close',async()=>{
 for(const markerTap of [false,true]) {
 const t=setup('low',1,true);try{
 t.layer.draw('security');await flush();
 const before=calls.filter(c=>c.url.includes('?t=')).length;
 if(markerTap)t.live.openRing(t.cameras[0].marker);
 else t.card().dispatchEvent(new MouseEvent('click',{bubbles:true}));
 await flush();t.layer.draw('security');await advance(3000);t.layer.draw('security');
 assert.equal(calls.filter(c=>c.url.includes('?t=')).length,before);
 t.ringHandle.close();t.layer.draw('security');await flush();
 assert.equal(calls.filter(c=>c.url.includes('?t=')).length,before+1);
 }finally{t.cleanup();}
 }
});
check('four_nearest_live_slots_hysteresis_and_no_orbit_churn',async()=>{
 const t=setup('high',6);try{
 assert.equal(LIVE_CARDS,4);
 t.cameras.slice(0,6).forEach((c,i)=>c.spec.origin.set(0,0,-i*3));
 t.layer.draw('security');await flush();
 assert.equal(offers().length,4);assert.equal(pcs.filter(p=>!p.closed).length,4);
 assert.equal(document.querySelectorAll('.twin-security-card-badge').filter(n=>n.textContent==='STILL \u00b7 tap for live').length,2);
 const initial=offers().length;
 for(let i=0;i<20;i++){t.view.camera.position.x+=.01;t.view.camera.updateMatrixWorld(true);t.layer.draw('security');await advance(16);}
 assert.equal(offers().length,initial);assert.equal(deletes().length,0);
 // A challenger only a little nearer cannot evict an incumbent.
 t.cameras[4].spec.origin.z=-8;t.layer.draw('security');await advance(150);t.layer.draw('security');await flush();
 assert.equal(offers().length,initial);
 t.cameras[5].spec.origin.z=2;t.layer.draw('security');await advance(150);t.layer.draw('security');await flush();
 assert.equal(offers().length,initial+1);assert.equal(deletes().length,1);assert.equal(pcs.filter(p=>!p.closed).length,4);
 }finally{t.cleanup();}
});
check('continuous_motion_ranks_at_most_every_two_seconds',async()=>{
 const oldNow=performance.now;
 performance.now=()=>now;
 const t=setup('high',5);try{
 t.cameras[4].spec.origin.x=100;
 t.layer.draw('security');await flush();t.layer.draw('security');
 assert.equal(offers().length,4);
 t.cameras[4].spec.origin.set(0,0,4);
 for(let i=0;i<125;i++){
 t.view.camera.position.x+=.001;t.view.camera.updateMatrixWorld(true);t.layer.draw('security');await advance(20);
 if(i<100)assert.equal(offers().length,4,'no ranking before two seconds');
 }
 const cards=document.querySelectorAll('.twin-security-card');
 assert.equal(cards[4].dataset.state,'webrtc');assert.equal(offers().length,5);
 assert.equal(pcs.filter(p=>!p.closed).length,4);
 // Another challenger waits for the next slow cadence, even though motion continues.
 const challenger=cards.findIndex(card=>card.dataset.state==='still');
 t.cameras[challenger].spec.origin.set(0,0,6);
 for(let i=0;i<85;i++){
 t.view.camera.position.x+=.001;t.view.camera.updateMatrixWorld(true);t.layer.draw('security');await advance(20);
 if(i<75)assert.equal(offers().length,5);
 }
 assert.equal(cards[challenger].dataset.state,'webrtc');assert.equal(offers().length,6);
 assert.equal(pcs.filter(p=>!p.closed).length,4);
 }finally{t.cleanup();performance.now=oldNow;}
});
check('lending_releases_a_slot_for_the_fifth_card_on_the_next_draw',async()=>{
 for(const markerTap of [false,true]){
 reset();
 const t=setup('high',5,true);try{
 t.layer.draw('security');await flush();t.layer.draw('security');
 const cards=document.querySelectorAll('.twin-security-card');assert.equal(cards[4].dataset.state,'still');
 if(markerTap)t.live.openRing(t.cameras[0].marker);
 else t.card().dispatchEvent(new MouseEvent('click',{bubbles:true}));
 await flush();assert.equal(offers().length,4,'the ring borrows without opening another feed');
 t.layer.draw('security');await flush();
 assert.equal(cards[4].dataset.state,'webrtc');assert.equal(offers().length,5);
 assert.equal(cards.filter(card=>card.dataset.state==='webrtc').length,4);
 assert.equal(pcs.filter(p=>!p.closed).length,5,'four cards plus the borrowed ring feed');
 }finally{t.cleanup();}
 }
});
check('tier_changes_reopen_feeds_and_low_is_opaque',async()=>{
 const t=setup();try{
 t.layer.draw('security');await flush();t.view.tier='low';t.layer.draw('security');await flush();
 assert.equal(deletes().length,1);assert.equal(t.card().dataset.state,'still');
 assert.equal(document.querySelector('.twin-security-cards').dataset.tier,'low');
 noTokenInCards();t.view.tier='high';t.layer.draw('security');await flush();assert.equal(offers().length,2);
 t.view.tier='medium';t.layer.draw('security');await flush();assert.equal(offers().length,3);
 const css=readFileSync(root+'/templates/house_twin.html','utf8');
 assert.match(css,/data-tier="low"[^}]+background:var\(--twinSelectedText\); backdrop-filter:none/);
 }finally{t.cleanup();}
});
check('refused_cards_are_stable_and_use_only_phrasing_children',async()=>{
 const t=setup();try{
 t.cameras[0].marker.offered=false;t.layer.draw('security');await flush();t.layer.draw('security');
 let replacements=0;const media=t.card().querySelector('.twin-security-card-media');
 const replace=media.replaceChildren;media.replaceChildren=function(...args){replacements++;return replace.apply(this,args);};
 for(let i=0;i<20;i++){t.view.camera.position.x+=.01;t.view.camera.updateMatrixWorld(true);t.layer.draw('security');}
 assert.equal(replacements,0);assert.equal(t.card().querySelector('div, b'),null);assert.equal(calls.length,0);
 }finally{t.cleanup();}
});
check('leader_hidden_when_origin_is_behind_but_anchor_is_visible',async()=>{
 const t=setup();try{
 t.cameras[0].spec={origin:new THREE.Vector3(0,0,13),axis:new THREE.Vector3(0,0,-1),length:20};
 t.layer.draw('security');await flush();assert.equal(t.card().hidden,false);
 assert.equal(document.querySelector('.twin-security-card-line').hidden,true);
 }finally{t.cleanup();}
});
check('wheel_is_forwarded_to_canvas_and_failed_snapshot_stays_empty',async()=>{
 const t=setup('high',1,true),oldWheel=globalThis.WheelEvent;try{
 globalThis.WheelEvent=class extends MouseEvent {};
 let received;const canvas=t.view.renderer3.domElement;canvas.addEventListener('wheel',e=>{received=e;});
 const event=new WheelEvent('wheel',{deltaX:2,deltaY:17,deltaMode:1,clientX:200,clientY:100,ctrlKey:true,bubbles:true,cancelable:true});
 t.card().dispatchEvent(event);assert.ok(event.defaultPrevented);assert.equal(received.deltaY,17);assert.equal(received.ctrlKey,true);
 t.layer.draw('security');await flush();
 Object.assign(t.card().querySelector('video'),{videoWidth:640,videoHeight:480,readyState:2});
 const proto=Object.getPrototypeOf(canvas),getContext=proto.getContext;
 try{
 proto.getContext=()=>({drawImage(){throw new Error('frame not ready');}});
 t.card().dispatchEvent(new MouseEvent('click',{bubbles:true}));await flush();
 assert.equal(t.card().querySelector('.twin-security-card-media').childNodes.length,0);
 assert.equal(offers().length,1);
 }finally{proto.getContext=getContext;}
 }finally{globalThis.WheelEvent=oldWheel;t.cleanup();}
});
check('ring_side_union_and_resize_events_refresh_cached_bounds',async()=>{
 const t=setup();let observer,disconnected=false;
 const OldObserver=globalThis.ResizeObserver;
 // A fresh layer observes the canvas and controls, and disconnects on stop.
 t.layer.stop();
 globalThis.ResizeObserver=class{constructor(fn){this.fn=fn;observer=this;this.nodes=[];}observe(node){this.nodes.push(node);}disconnect(){disconnected=true;}};
 const controls=document.getElementById('twin-controls');
 const chat=document.createElement('div');chat.id='chat-overlay-container';document.body.append(chat);
 const ring=document.createElement('aside');ring.setAttribute('data-ring','');document.body.append(ring);
 const side=document.createElement('span');side.className='twin-ring-side';ring.append(side);
 ring.getBoundingClientRect=()=>({left:400,top:300,right:500,bottom:400,width:100,height:100});
 side.getBoundingClientRect=()=>({left:500,top:300,right:850,bottom:650,width:350,height:350});
 const layer=mountSecurityCards({view:t.view,live:t.live,cameras:t.cameras});
 try{
 assert.ok(observer.nodes.includes(controls));assert.ok(observer.nodes.includes(t.view.renderer3.domElement));
 layer.draw('security');await flush();layer.draw('security');
 const card=t.card(),xy=card.style.transform.match(/translate3d\(([-.\d]+)px, ([-.\d]+)px/).slice(1).map(Number);
 const width=parseFloat(card.style.width),height=width*9/16+36;
 assert.ok(xy[0]+width<=400||xy[0]>=850||xy[1]+height<=300||xy[1]>=650,'avoid the entire ring plus side card');
 for(const signal of ['window','observer','ring']){
 const reads=countReads();
 if(signal==='window')window.dispatchEvent(new Event('resize'));
 if(signal==='observer')observer.fn();
 if(signal==='ring')document.dispatchEvent(new CustomEvent('twinringmoved',{detail:{deviceId:null}}));
 layer.draw('security');reads.stop();assert.ok(reads.counts.rect>0,signal);
 if(signal==='ring'){
 assert.equal(reads.counts.css,0,'ring motion keeps the safe area cached');
 assert.equal(reads.counts.rect,2,'only the ring and side card rectangles are refreshed');
 }
 }
 }finally{layer.stop();assert.equal(disconnected,true);ring.remove();chat.remove();globalThis.ResizeObserver=OldObserver;t.cleanup();}
});
check('leader_width_is_integer_and_only_changes_at_pixel_boundaries',async()=>{
 const t=setup();try{
 t.layer.draw('security');await flush();t.layer.draw('security');
 const line=document.querySelector('.twin-security-card-line');let widthWrites=0;
 line.style=new Proxy(line.style,{set(o,k,v){if(k==='width'){widthWrites++;assert.notEqual(v,o[k]);}o[k]=v;return true;}});
 for(let i=0;i<20;i++){
 t.view.camera.position.x+=.00001;t.view.camera.updateMatrixWorld(true);t.layer.draw('security');
 assert.match(line.style.width,/^\d+px$/);
 }
 assert.ok(widthWrites<20);
 }finally{t.cleanup();}
});
check('reopening_a_borrowed_camera_does_not_restart_the_pin_until_ring_closes',async()=>{
 const t=setup('high',1,true);try{
 t.layer.draw('security');await flush();t.live.openRing(t.cameras[0].marker);await flush();
 t.live.openRing(t.cameras[0].marker);await flush();t.layer.draw('security');await flush();
 assert.equal(offers().length,2);assert.equal(pcs.filter(p=>!p.closed).length,1);
 t.ringHandle.close();t.layer.draw('security');await flush();assert.equal(offers().length,3);
 }finally{t.cleanup();}
});
check('offscreen_fades_stops_at_five_seconds_and_reopens',async()=>{
 const t=setup();try{t.layer.draw('security');await flush();assert.equal(offers().length,1);
 t.view.camera.position.x=100;t.view.camera.updateMatrixWorld(true);t.layer.draw('security');
 assert.equal(t.card().style.opacity,'0');await advance(4999);assert.equal(deletes().length,0);
 await advance(1);assert.equal(deletes().length,1);assert.equal(t.card().hidden,true);
 t.view.camera.position.x=0;t.view.camera.updateMatrixWorld(true);t.layer.draw('security');await flush();
 assert.equal(offers().length,2);assert.equal(t.card().hidden,false);
 // Anchor behind the camera must also disappear.
 t.cameras[0].spec.origin.z=20;t.layer.draw('security');assert.equal(t.card().style.opacity,'0');
 }finally{t.cleanup();}
});
check('low_tier_is_still_only_and_tap_goes_live',async()=>{
 const t=setup('low');try{t.layer.draw('security');await flush();
 assert.equal(t.card().dataset.state,'still');assert.match(t.card().textContent,/STILL · tap for live/);
 assert.equal(pcs.length,0);assert.ok(calls.every(c=>c.url.includes('?t=')));
 t.card().dispatchEvent(new MouseEvent('click',{bubbles:true}));await flush();assert.equal(pcs.length,1);
 }finally{t.cleanup();}
});
check('tap_transfers_same_feed_until_ring_closes_then_reopens',async()=>{
 const t=setup();try{t.layer.draw('security');await flush();const media=t.card().querySelector('video');
 t.card().dispatchEvent(new MouseEvent('click',{bubbles:true}));await flush();assert.ok(t.ring().contains(media));
 assert.equal(offers().length,1);assert.equal(pcs.length,1);assert.equal(t.card().querySelector('.twin-security-card-badge').hidden,true);
 t.layer.draw('security');await flush();assert.equal(offers().length,1);
 t.ring().stop();t.layer.draw('security');await flush();assert.equal(offers().length,2);
 }finally{t.cleanup();}
});
check('mounted_ring_keeps_the_transferred_feed_on_repeat_card_taps_and_mode_leave',async()=>{
 const t=setup('high',1,true);try{t.layer.draw('security');await flush();const media=t.card().querySelector('video');
 t.card().dispatchEvent(new MouseEvent('click',{bubbles:true}));await flush();
 assert.ok(document.querySelector('[data-ring]').contains(media));assert.equal(offers().length,1);
 t.card().dispatchEvent(new MouseEvent('click',{bubbles:true}));await flush();t.layer.draw('security');
 assert.ok(t.ringHandle.current());assert.equal(offers().length,1);
 t.layer.draw('lights');await flush();assert.equal(deletes().length,0,'the ring owns the transferred feed');
 t.ringHandle.close();await flush();assert.equal(deletes().length,1);
 }finally{t.cleanup();}
});
check('abandoned_handover_is_closed_on_mode_leave',async()=>{
 const t=setup();try{t.layer.draw('security');await flush();
 t.live.openRing=()=>{};t.card().dispatchEvent(new MouseEvent('click',{bubbles:true}));await flush();
 assert.equal(deletes().length,0);t.layer.draw('lights');await flush();assert.equal(deletes().length,1);
 }finally{t.cleanup();}
});
check('mode_leave_reenter_and_stop_close_every_session',async()=>{
 const t=setup('high',2);try{t.layer.draw('security');await flush();assert.equal(offers().length,2);
 t.layer.draw('lights');await flush();assert.equal(deletes().length,2);
 t.layer.draw('security');await flush();assert.equal(offers().length,4);
 t.layer.stop();await flush();assert.equal(deletes().length,4);
 }finally{t.cleanup();}
});
let failed=0;for(const[n,f]of checks){reset();try{await f();console.log('ok '+n);}catch(e){failed++;console.error('FAIL '+n,e);}}
assert.deepEqual(domErrors,[]);process.exit(failed?1:0);
"""

if __name__ == '__main__':
    sys.exit(R.run(DRIVER, prefix='chauffeur_security_cards_'))
