"""Feed ladder and card lifecycle, executed in Node with fake clock/DOM/HA."""
import sys
import twin_live_node_rig as R

DRIVER = r"""
const {openFeed, handOver, registerLender} = await import(file('static/twin/live/camera_feed.js'));
const {cameraControls} = await import(file('static/twin/live/controls/camera.js'));
const {mountRing} = await import(file('static/twin/live/ring.js'));
let now = 0, serial = 0;
const timers = new Map();
globalThis.setTimeout = (fn, ms = 0) => { const id = ++serial; timers.set(id, {fn, at:now + ms}); return id; };
globalThis.clearTimeout = id => timers.delete(id);
globalThis.setInterval = (fn, ms) => { const id = ++serial; timers.set(id, {fn, at:now + ms, interval:ms}); return id; };
globalThis.clearInterval = globalThis.clearTimeout;
const flush = async () => { for (let i=0; i<60; i++) await Promise.resolve(); };
async function advance(ms) {
  const until = now + ms;
  for (;;) {
    const next = [...timers].filter(([,v]) => v.at <= until).sort((a,b) => a[1].at-b[1].at)[0];
    if (!next) break;
    const [id, timer] = next; now = timer.at; timers.delete(id);
    if (timer.interval) timers.set(id, {...timer, at:now + timer.interval});
    timer.fn(); await flush();
  }
  now = until; await flush();
}
let calls, pcs, configStatus, offerStatus, streams, stall, gather;
class Peer extends EventTarget {
  constructor(options) { super(); this.options = options; this.iceGatheringState = gather; this.connectionState = 'new'; this.transceivers=[]; pcs.push(this); }
  addTransceiver(kind, options) { this.transceivers.push([kind, options]); }
  async createOffer() { return {type:'offer', sdp:'v=0'}; }
  async setLocalDescription(offer) { this.localDescription = offer; }
  async setRemoteDescription(answer) { this.answer=answer; if (!stall) { this.connectionState='connected'; this.dispatchEvent(new Event('connectionstatechange')); } }
  close() { this.closed=true; }
}
globalThis.RTCPeerConnection = Peer;
globalThis.MediaStream = class {
  constructor() { this.tracks=[]; }
  addTrack(track) { this.tracks.push(track); }
  getTracks() { return this.tracks; }
};
let revoked = [], made = [];
URL.createObjectURL = () => { const url='blob:frame-'+made.length; made.push(url); return url; };
URL.revokeObjectURL = url => revoked.push(url);
window.chfPersonToken = () => 'fake-person';
window.chfAuthUrl = url => url + '?device_token=fake';
function reset() {
  calls=[]; pcs=[]; configStatus=200; offerStatus=200; streams=['web_rtc']; stall=false; gather='complete';
  document.hidden=false; timers.clear();
  globalThis.fetch = async (url, options={}) => {
    options.signal?.throwIfAborted();
    calls.push({url:String(url), ...options});
    const status = String(url).endsWith('/config') ? configStatus : options.method === 'POST' && String(url).endsWith('/webrtc') ? offerStatus : 200;
    return {ok:status===200, status, json:async () => status===403 ? {detail:'Camera refused by grid'} : status!==200 ? {} :
      String(url).endsWith('/config') ? {ice_servers:[{urls:'stun:fake'}], stream_types:streams} : {session:'viewer-'+calls.length, answer:'v=0'},
      blob:async () => new Blob(['frame'])};
  };
}
const host = () => { const h=document.createElement('div'); document.body.append(h); return h; };
const deletes = () => calls.filter(c=>c.method==='DELETE');
const offers = () => calls.filter(c=>c.method==='POST' && c.url.endsWith('/webrtc'));
const checks=[]; const check=(name,fn)=>checks.push([name,fn]);
check('handover_moves_replays_once_and_expires_after_two_seconds', async () => {
  const f=openFeed({entityId:'camera.transfer',host:host()}); await flush();
  handOver('camera.transfer',f); const target=host(), states=[];
  const taken=openFeed({entityId:'camera.transfer',host:target,onState:(...s)=>states.push(s)});
  assert.equal(taken,f); assert.equal(f.element.parentNode,target); assert.deepEqual(states,[['webrtc','']]);
  assert.equal(pcs.length,1); assert.equal(offers().length,1);
  const second=openFeed({entityId:'camera.transfer',host:host()}); await flush(); assert.notEqual(second,f);
  f.stop(); second.stop();
  const expired=openFeed({entityId:'camera.expired',host:host()}); await flush();
  handOver('camera.expired',expired); await advance(1999); assert.equal(expired.stopped,false);
  await advance(1); assert.equal(expired.stopped,true);
  const fresh=openFeed({entityId:'camera.expired',host:host()}); assert.notEqual(fresh,expired); fresh.stop();
  // Browser timers can be throttled: an overdue transfer must expire on take too.
  const late=openFeed({entityId:'camera.late',host:host()}); await flush(); handOver('camera.late',late);
  const dateNow=Date.now;let newer;
  try { const time=dateNow();Date.now=()=>time+2001;newer=openFeed({entityId:'camera.late',host:host()}); }
  finally {Date.now=dateNow;}
  assert.notEqual(newer,late);assert.equal(late.stopped,true);newer.stop();
});
check('lender_is_live_only_replays_state_and_unregisters', async () => {
 const f=openFeed({entityId:'camera.lender',host:host()});await flush();
 let asks=0;const unregister=registerLender(entity=>{asks++;return entity==='camera.lender'?f:null;});
 const still=openFeed({entityId:'camera.lender',host:host(),stillOnly:true});await flush();
 assert.equal(asks,0);still.stop();
 const target=host(),states=[];
 const borrowed=openFeed({entityId:'camera.lender',host:target,onState:(...s)=>states.push(s)});
 assert.equal(borrowed,f);assert.equal(f.element.parentNode,target);assert.deepEqual(states,[['webrtc','']]);
 assert.equal(pcs.length,1);assert.equal(offers().length,1);
 unregister();f.stop();
 const fresh=openFeed({entityId:'camera.lender',host:host()});await flush();
 assert.equal(asks,1);assert.notEqual(fresh,f);fresh.stop();
});
check('still_only_skips_config_peer_and_mjpeg_and_resumes_as_still', async () => {
  const f=openFeed({entityId:'camera.low',host:host(),stillOnly:true}); await flush();
  assert.equal(f.state,'still'); assert.equal(pcs.length,0); assert.equal(calls.length,1);
  assert.ok(calls.every(c=>c.url.includes('camera.low?t=')));
  await advance(2000); assert.equal(calls.length,2);
  document.hidden=true; document.dispatchEvent(new Event('visibilitychange')); await advance(3000); assert.equal(calls.length,2);
  document.hidden=false; document.dispatchEvent(new Event('visibilitychange')); await flush();
  assert.equal(f.state,'still'); assert.ok(calls.every(c=>c.url.includes('camera.low?t='))); f.stop();
});
check('webrtc_keep_stop_and_move', async () => {
  const a=host(), b=host(); const f=openFeed({entityId:'camera.porch',host:a,still:'poster.jpg'});
  await flush(); assert.equal(f.state,'webrtc'); assert.equal(f.element.localName,'video');
  assert.ok(f.element.muted && f.element.autoplay && f.element.playsInline);
  assert.deepEqual(pcs[0].options,{iceServers:[{urls:'stun:fake'}]});
  assert.deepEqual(pcs[0].transceivers,[['video',{direction:'recvonly'}],['audio',{direction:'recvonly'}]]);
  const tracks = ['video','audio'].map(kind=>({kind,stop(){this.stopped=true;}}));
  for(const track of tracks) pcs[0].ontrack({track,streams:[]});
  assert.deepEqual(f.element.srcObject.getTracks(),tracks);
  const media=f.element; f.moveTo(b); assert.equal(media.parentNode,b); assert.equal(offers().length,1);
  await advance(10000); assert.equal(calls.filter(c=>c.url.endsWith('/keep')).length,1);
  f.stop(); f.stop(); await flush(); assert.equal(deletes().length,1); assert.ok(pcs[0].closed);
  assert.ok(tracks.every(track=>track.stopped));
  await advance(20000); assert.equal(calls.filter(c=>c.url.endsWith('/keep')).length,1);
});
check('mjpeg_then_still_and_identity', async () => {
  streams=[]; const f=openFeed({entityId:'camera.porch',host:host()}); await flush();
  assert.equal(f.state,'mjpeg'); assert.ok(f.element.src.includes('api/camera_proxy_stream/camera.porch?device_token=fake'));
  f.element.dispatchEvent(new Event('error')); await flush(); assert.equal(f.state,'still');
  const frame=calls.find(c=>c.url.includes('?t=')); assert.equal(frame.headers['X-Member-Token'],'fake-person');
  assert.equal(frame.headers['X-Device-Token'],''); assert.ok(frame.signal); assert.ok(f.element.src.startsWith('blob:'));
  const before=calls.length; await advance(2000); assert.equal(calls.length,before+1);
  const url=f.element.src; f.stop(); assert.ok(revoked.includes(url)); assert.equal(f.element.src,'');
});
check('ice_gather_and_connect_deadlines', async () => {
  stall=true; gather='gathering'; const f=openFeed({entityId:'camera.porch',host:host()}); await flush();
  assert.equal(offers().length,0); await advance(2000); assert.equal(offers().length,1);
  await advance(5999); assert.equal(f.state,'connecting'); await advance(1);
  assert.equal(f.state,'mjpeg'); assert.equal(deletes().length,1); f.stop();
});
check('failed_peer_falls_back', async () => {
  const f=openFeed({entityId:'camera.porch',host:host()}); await flush();
  pcs[0].connectionState='failed'; pcs[0].dispatchEvent(new Event('connectionstatechange')); await flush();
  assert.equal(f.state,'mjpeg'); assert.equal(deletes().length,1); f.stop();
});
check('keep_retries_transient_failures_and_resets_on_success', async () => {
  for (const failure of ['5xx','throw','429']) {
    reset(); const f=openFeed({entityId:'camera.porch',host:host()}); await flush();
    const inner=fetch; let attempts=0;
    globalThis.fetch=async (url,opt) => {
      if (String(url).endsWith('/keep') && ++attempts % 2 === 1) {
        if (failure==='throw') throw new TypeError('network');
        return {ok:false,status:failure==='429' ? 429 : 503};
      }
      return inner(url,opt);
    };
    await advance(10000); assert.equal(f.state,'webrtc',failure); assert.equal(deletes().length,0);
    await advance(1000); assert.equal(attempts,2); assert.equal(f.state,'webrtc');
    await advance(10000); assert.equal(attempts,3); assert.equal(f.state,'webrtc','a successful keep resets the failure count');
    await advance(1000); assert.equal(attempts,4); assert.equal(f.state,'webrtc');
    f.stop(); await flush();
  }
});
check('keep_404_or_two_consecutive_failures_fall_back', async () => {
  for (const status of [404,503,'throw']) {
    reset(); const f=openFeed({entityId:'camera.porch',host:host()}); await flush();
    const inner=fetch;
    globalThis.fetch=async (url,opt) => {
      if (!String(url).endsWith('/keep')) return inner(url,opt);
      if (status==='throw') throw new TypeError('network');
      return {ok:false,status};
    };
    await advance(10000);
    if (status!==404) { assert.equal(f.state,'webrtc'); await advance(1000); }
    assert.equal(f.state,'mjpeg'); assert.equal(deletes().length,1); f.stop();
  }
});
check('refusal_stops_ladder_at_config_offer_keep_and_still', async () => {
  for (const step of ['config','offer','keep','still']) {
    reset(); let copy='';
    if(step==='config') configStatus=403;
    if(step==='offer') offerStatus=403;
    if(step==='still') streams=[];
    const f=openFeed({entityId:'camera.porch',host:host(),onState:(state,text)=>{copy=text;}}); await flush();
    if(step==='keep') { const inner=fetch; globalThis.fetch=async (url,opt) => String(url).endsWith('/keep') ? {ok:false,status:403,json:async()=>({detail:'Camera refused by grid'})} : inner(url,opt); await advance(10000); }
    if(step==='still') { globalThis.fetch=async()=>({ok:false,status:403,json:async()=>({detail:'Camera refused by grid'})}); f.element.dispatchEvent(new Event('error')); await flush(); }
    assert.equal(f.state,'refused',step); assert.equal(copy,'Camera refused by grid');
    const before=calls.length; await advance(20000); assert.equal(calls.length,before); f.stop();
  }
});
check('limit_goes_directly_to_still_with_copy', async () => {
  offerStatus=429; let copy=''; const f=openFeed({entityId:'camera.porch',host:host(),onState:(state,text)=>{copy=text;}});
  await flush(); assert.equal(f.state,'still'); assert.equal(copy,'Too many live cameras open · showing still');
  assert.ok(f.element.src.startsWith('blob:')); f.stop();
});
check('stream_refusal_and_limit_are_visible', async () => {
  streams=[]; let copy=''; const f=openFeed({entityId:'camera.porch',host:host(),onState:(state,text)=>{copy=text;}});
  await flush(); globalThis.fetch=async()=>({ok:false,status:403,json:async()=>({detail:'Stream refused'})});
  f.element.dispatchEvent(new Event('error')); await flush(); assert.equal(f.state,'refused'); assert.equal(copy,'Stream refused'); f.stop();
  reset(); streams=[]; const g=openFeed({entityId:'camera.porch',host:host(),onState:(state,text)=>{copy=text;}}); await flush();
  const inner=fetch; globalThis.fetch=async(url,opt)=>String(url).includes('?t=') ? {ok:false,status:429} : inner(url,opt);
  g.element.dispatchEvent(new Event('error')); await flush(); assert.equal(g.state,'still'); assert.equal(copy,'Too many live cameras open · showing still'); g.stop();
});
check('visibility_reopens_and_stop_during_offer_deletes_late_session', async () => {
  const f=openFeed({entityId:'camera.porch',host:host()}); await flush();
  document.hidden=true; document.dispatchEvent(new Event('visibilitychange')); await flush(); assert.equal(deletes().length,1);
  document.hidden=false; document.dispatchEvent(new Event('visibilitychange')); await flush(); assert.equal(offers().length,2);
  f.stop(); await flush(); const count=calls.length;
  document.dispatchEvent(new Event('visibilitychange')); await flush(); assert.equal(calls.length,count);
  reset(); const inner=fetch; let release;
  let offerSignal;
  globalThis.fetch=(url,opt)=>opt?.method==='POST' && String(url).endsWith('/webrtc') ? new Promise((resolve,reject)=>{
    offerSignal=opt.signal;
    const abort=()=>reject(new DOMException('Aborted','AbortError'));
    if (offerSignal.aborted) { abort(); return; }
    offerSignal.addEventListener('abort',abort,{once:true});
    release=response=>{offerSignal.removeEventListener('abort',abort); resolve(response);};
  }) : inner(url,opt);
  const late=openFeed({entityId:'camera.porch',host:host()}); await flush(); late.stop();
  assert.equal(offerSignal.aborted,false,'dispose lets the offer settle so its session can be deleted');
  release({ok:true,status:200,json:async()=>({session:'late',answer:'v=0'})}); await flush();
  assert.equal(deletes().length,1); assert.ok(deletes()[0].url.endsWith('/late'));
});
check('camera_name_and_badge_follow_feed_state', async () => {
  const root=cameraControls({row:{offered:true,entity_id:'camera.porch',name:'Porch'}});
  const badge=root.querySelector('[data-ring-part="badge"]');
  assert.equal(root.querySelector('img').alt,'Porch'); assert.equal(badge.hidden,true); assert.equal(badge.style.display,'none'); assert.equal(badge.textContent,'');
  await flush(); assert.equal(badge.hidden,false); assert.equal(badge.style.display,''); assert.equal(badge.textContent,'LIVE'); root.stop(); await flush();
  reset(); streams=[];
  const stillRoot=cameraControls({row:{offered:true,entity_id:'camera.porch',name:'Side yard'}}); await flush();
  const stillBadge=stillRoot.querySelector('[data-ring-part="badge"]');
  assert.equal(stillBadge.textContent,'LIVE'); assert.equal(stillRoot.querySelector('img').alt,'Side yard');
  stillRoot.querySelector('img').dispatchEvent(new Event('error')); await flush();
  assert.equal(stillBadge.hidden,false); assert.equal(stillBadge.textContent,'STILL'); assert.equal(stillRoot.querySelector('img').alt,'Side yard');
  globalThis.fetch=async()=>({ok:false,status:503}); await advance(2000);
  assert.equal(stillBadge.hidden,true); assert.equal(stillBadge.textContent,''); stillRoot.stop();
  reset(); configStatus=403;
  const refused=cameraControls({row:{offered:true,entity_id:'camera.porch',name:'Porch'}}); await flush();
  const refusedBadge=refused.querySelector('[data-ring-part="badge"]');
  assert.equal(refusedBadge.hidden,true); assert.equal(refusedBadge.textContent,''); refused.stop();
});
check('expand_same_media_escape_close_backdrop_and_stop', async () => {
  const root=cameraControls({row:{offered:true,entity_id:'camera.porch',name:'Porch'}}); document.body.append(root); await flush();
  const media=root.querySelector('[data-ring-part="still"]'); const button=root.querySelector('[data-ring-part="expand"]');
  assert.equal(button.localName,'button'); button.dispatchEvent(new MouseEvent('click',{bubbles:true}));
  let dialog=document.querySelector('.twin-camera-full'); assert.equal(dialog.getAttribute('role'),'dialog'); assert.ok(dialog.contains(media)); assert.equal(offers().length,1);
  key(document,'Escape'); assert.ok(root.contains(media)); assert.equal(document.querySelector('.twin-camera-full'),null);
  button.dispatchEvent(new MouseEvent('click')); dialog=document.querySelector('.twin-camera-full'); dialog.dispatchEvent(new MouseEvent('click')); assert.ok(root.contains(media));
  button.dispatchEvent(new MouseEvent('click')); root.stop(); assert.equal(document.querySelector('.twin-camera-full'),null); await flush(); assert.equal(deletes().length,1);
});
check('expanded_dialog_does_not_dismiss_its_mounted_ring', async () => {
  const canvas=document.createElement('canvas'); document.body.append(canvas);
  const live={state:()=>({state:'idle',attributes:{}}),subscribe:()=>()=>{},marker:()=>({})};
  const ring=mountRing({renderer3:{domElement:canvas}},live,{hit:()=>null,position:()=>({x:400,y:400}),tap:()=>{},scene:()=>{},dismiss:()=>{}});
  ring.open({device_id:'porch',entity_id:'camera.porch',name:'Porch',kind:'camera',offered:true}); await flush();
  const card=document.querySelector('[data-ring]');
  const expand=card.querySelector('[data-ring-part="expand"]'); expand.dispatchEvent(new MouseEvent('click',{bubbles:true}));
  const media=document.querySelector('.twin-camera-full [data-ring-part="still"]');
  media.dispatchEvent(new MouseEvent('click',{bubbles:true})); assert.ok(ring.current()); assert.equal(deletes().length,0);
  // Keyboard events originate at the focused Close button, so the dialog's
  // document capture handler runs before the ring's document bubble handler.
  key(document.querySelector('.twin-camera-full button'),'Escape'); assert.ok(ring.current()); assert.ok(card.contains(media)); assert.equal(deletes().length,0);
  expand.dispatchEvent(new MouseEvent('click',{bubbles:true}));
  document.querySelector('.twin-camera-full button').dispatchEvent(new MouseEvent('click',{bubbles:true}));
  assert.ok(ring.current()); assert.ok(card.contains(media)); assert.equal(offers().length,1);
  ring.stop(); await flush(); assert.equal(deletes().length,1);
});
let failed=0;
for(const [name,fn] of checks) { reset(); try { await fn(); console.log('ok '+name); } catch(e) { failed++; console.error('FAIL '+name, e); } }
assert.deepEqual(domErrors,[]); process.exit(failed ? 1 : 0);
"""

if __name__ == '__main__':
    sys.exit(R.run(DRIVER, prefix='chauffeur_camera_feed_'))
