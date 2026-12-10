"""Pinned cameras: real feed lifecycle and screen-space layout in the Node DOM rig."""
import sys
import twin_live_node_rig as R
from test_twin_camera_feed_js import DRIVER as FEED_DRIVER

DRIVER = FEED_DRIVER.split('const checks=[];')[0] + r"""
const {mountSecurityCards,cardAnchor,cardWidth,relaxCards}=await import(file('static/twin/live/security_cards.js'));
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
 const t=setup();try{t.layer.draw('security');await flush();
 let writes=0;const nodes=[...document.querySelectorAll('.twin-security-cards *'),document.querySelector('.twin-security-cards')];
 for(const node of nodes){node.style=new Proxy(node.style,{set(o,k,v){writes++;o[k]=v;return true;}});
 for(const prop of ['hidden','textContent']){let value=node[prop];Object.defineProperty(node,prop,{configurable:true,get:()=>value,set:v=>{writes++;value=v;}});}}
 for(let i=0;i<20;i++)t.layer.draw('security');assert.equal(writes,0);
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
