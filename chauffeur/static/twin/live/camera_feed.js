import { base } from '../twin_library.js';

const PHONE = 'Open this camera on your phone to see it.';
const UNAVAILABLE = 'Camera unavailable';
const LIMITED = 'Too many live cameras open · showing still';
const EVERY_MS = 2000, FRAME_MS = 8000;
const handovers = new Map();
const lenders = new Set();

export function registerLender(fn) {
  lenders.add(fn);
  return () => lenders.delete(fn);
}

// A pending transfer owns the feed until a ring takes it. Failed/abandoned
// opens close it after two seconds instead of leaving a decoder/session behind.
export function handOver(entityId, feed) {
  const previous = handovers.get(entityId);
  if (previous) { clearTimeout(previous.timer); if (previous.feed !== feed) previous.feed.stop(); }
  const pending = {feed, expiresAt:Date.now() + 2000};
  pending.timer = setTimeout(() => {
    if (handovers.get(entityId) !== pending) return;
    handovers.delete(entityId); feed.stop();
  }, 2000);
  handovers.set(entityId, pending);
}

// Keep the person's identity in headers, including an empty device header so
// nav's fetch wrapper does not add the panel identity to a person's request.
function identity() {
  let person = '';
  try { person = window.chfPersonToken?.() || ''; } catch { person = ''; }
  return person ? {'X-Member-Token': person, 'X-Device-Token': ''} : {};
}

export function openFeed({entityId, host, still, name = 'Camera', onState = () => {}, stillOnly = false}) {
  const pending = !stillOnly && handovers.get(entityId);
  if (pending) {
    handovers.delete(entityId); clearTimeout(pending.timer);
    if (!pending.feed.stopped && Date.now() < pending.expiresAt) {
      pending.feed.moveTo(host); pending.feed.setOnState(onState); return pending.feed;
    }
    pending.feed.stop();
  }
  if (!stillOnly) for (const lend of lenders) {
    const feed = lend(entityId);
    if (feed && !feed.stopped) {
      feed.moveTo(host); feed.setOnState(onState); return feed;
    }
  }
  const url = base() + 'api/house/camera/' + encodeURIComponent(entityId);
  let state = 'connecting', copyLine = '', media = null, stopped = false, current = null;
  const alive = run => !stopped && current === run && !run.closed;
  function say(next, copy = '') { state = next; copyLine = copy; onState(next, copy); }
  function picture(tag, run) {
    if (run.media && run.imgError) run.media.removeEventListener('error', run.imgError);
    run.imgError = null;
    if (media) { media.removeAttribute('src'); media.src = ''; media.srcObject = null; media.remove(); }
    media = document.createElement(tag);
    media.className = 'twin-camera-still'; media.setAttribute('data-ring-part', 'still');
    if (tag === 'img') { media.alt = name; if (still) media.src = still; }
    else {
      media.autoplay = true; media.muted = true; media.playsInline = true;
      media.setAttribute('playsinline', ''); if (still) media.poster = still;
    }
    host.append(media); run.media = media;
    return media;
  }
  function later(run, fn, ms) {
    const id = setTimeout(() => { run.timers.delete(id); if (alive(run)) fn(); }, ms);
    run.timers.add(id); return id;
  }
  async function request(run, path, options = {}, deadline = FRAME_MS, settleOnDispose = false) {
    const controller = new AbortController();
    if (!settleOnDispose) run.requests.add(controller);
    const limit = setTimeout(() => controller.abort(), deadline);
    try {
      return await fetch(path, {cache:'no-store', credentials:'same-origin', ...options,
        headers:{...identity(), ...options.headers}, signal:controller.signal});
    } finally { clearTimeout(limit); run.requests.delete(controller); }
  }
  async function deleteSession(run, id) {
    if (!id || run.deleted.has(id)) return;
    run.deleted.add(id);
    const controller = new AbortController();
    const limit = setTimeout(() => controller.abort(), 2000);
    try {
      const response = await fetch(url + '/webrtc/' + encodeURIComponent(id), {
        method:'DELETE', credentials:'same-origin', headers:identity(), keepalive:true, signal:controller.signal});
      if (alive(run) && response.status === 403) await refusal(run, response);
    } catch { /* The server's heartbeat expiry closes an unreachable session. */ }
    finally { clearTimeout(limit); }
  }
  function disconnect(run) {
    clearTimeout(run.keep); run.keep = null;
    if (run.peer) { run.peer.ontrack = null; run.peer.close(); run.peer = null; }
    if (run.stream) { for (const track of run.stream.getTracks()) track.stop(); run.stream = null; }
    const id = run.session; run.session = null;
    return deleteSession(run, id);
  }
  function dispose(run) {
    if (!run || run.closed) return;
    run.closed = true;
    for (const id of run.timers) clearTimeout(id);
    run.timers.clear();
    for (const cancel of [...run.cancels]) cancel();
    for (const controller of run.requests) controller.abort();
    run.requests.clear();
    void disconnect(run);
    if (run.media) { if (run.imgError) run.media.removeEventListener('error', run.imgError);
      run.media.removeAttribute('src'); run.media.src = ''; run.media.srcObject = null; }
    if (run.shown) { URL.revokeObjectURL?.(run.shown); run.shown = null; }
  }
  async function refusal(run, response) {
    const detail = (await response.json().catch(() => ({}))).detail;
    if (!alive(run)) return;
    say('refused', typeof detail === 'string' && detail ? detail : PHONE);
    dispose(run);
  }
  // Resolve waits on stop as well as on the browser event/timeout; no dangling
  // ICE listener or promise can resurrect a feed after a visibility change.
  function waitFor(run, peer, event, test, ms) {
    return new Promise(resolve => {
      let timer;
      const finish = () => {
        clearTimeout(timer); run.timers.delete(timer); run.cancels.delete(finish);
        peer.removeEventListener(event, changed); resolve(alive(run) && test());
      };
      const changed = () => { if (test() || peer.connectionState === 'failed') finish(); };
      run.cancels.add(finish); peer.addEventListener(event, changed);
      timer = setTimeout(finish, ms); run.timers.add(timer); changed();
    });
  }
  function stillLoop(run, copy = '') {
    if (!alive(run)) return;
    picture('img', run); say('still', copy);
    // One frame at a time, exactly 2 s after the last answer, with an 8 s
    // deadline. Object URLs are replaced only after the next frame arrives.
    async function refresh() {
      if (!alive(run)) return;
      const controller = new AbortController(); run.requests.add(controller);
      const limit = setTimeout(() => controller.abort(), FRAME_MS);
      let refused = null;
      try {
        const response = await fetch(url + '?t=' + Date.now(), {cache:'no-store', credentials:'same-origin',
          headers:identity(), signal:controller.signal});
        if (response.ok) {
          const frame = await response.blob();
          if (alive(run)) {
            const previous = run.shown; run.shown = URL.createObjectURL(frame); media.src = run.shown;
            if (previous) URL.revokeObjectURL?.(previous);
            say('still', copy);
          }
        } else if (response.status === 403) {
          const detail = (await response.json().catch(() => ({}))).detail;
          refused = typeof detail === 'string' && detail ? detail : PHONE;
        } else if (response.status === 429) {
          copy = LIMITED; if (alive(run)) say('still', copy);
        } else if (alive(run)) say('unavailable', UNAVAILABLE);
      } catch { if (alive(run)) say('unavailable', UNAVAILABLE); }
      finally { clearTimeout(limit); run.requests.delete(controller); }
      if (!alive(run)) return;
      if (refused) { say('refused', refused); dispose(run); return; }
      later(run, refresh, EVERY_MS);
    }
    void refresh();
  }
  function mjpeg(run) {
    if (!alive(run)) return;
    const img = picture('img', run);
    const path = base() + 'api/camera_proxy_stream/' + encodeURIComponent(entityId);
    let failed = false;
    run.imgError = async () => {
      if (failed || !alive(run)) return;
      failed = true; img.src = '';
      // An img does not expose HTTP status. Probe only a failed stream's
      // headers, then cancel its body, so a grid refusal stops the ladder.
      try {
        const response = await request(run, path);
        if (!alive(run)) { void response.body?.cancel().catch(() => {}); return; }
        if (response.status === 403) { await refusal(run, response); return; }
        void response.body?.cancel().catch(() => {});
        if (response.status === 429) { stillLoop(run, LIMITED); return; }
      } catch { /* A broken stream still gets the bounded still loop. */ }
      stillLoop(run);
    };
    img.addEventListener('error', run.imgError, {once:true});
    img.src = window.chfAuthUrl ? window.chfAuthUrl(path) : path;
    say('mjpeg');
  }
  async function fallback(run) {
    await disconnect(run);
    if (alive(run)) mjpeg(run);
  }
  async function keep(run) {
    if (!alive(run) || !run.session) return;
    let failed = false;
    try {
      const response = await request(run, url + '/webrtc/' + encodeURIComponent(run.session) + '/keep', {method:'POST'});
      if (!alive(run)) return;
      if (response.status === 403) { await refusal(run, response); return; }
      if (response.status === 404) { await fallback(run); return; }
      failed = !response.ok;
    } catch { failed = true; }
    if (!alive(run)) return;
    run.keepFailures = failed ? (run.keepFailures || 0) + 1 : 0;
    if (run.keepFailures >= 2) { await fallback(run); return; }
    if (alive(run)) run.keep = later(run, () => void keep(run), failed ? 1000 : 10000);
  }
  async function start() {
    if (stopped || document.hidden) return;
    const run = {timers:new Set(), requests:new Set(), cancels:new Set(), deleted:new Set()}; current = run;
    if (stillOnly) { stillLoop(run); return; }
    picture('img', run); say('connecting');
    try {
      const response = await request(run, url + '/webrtc/config');
      if (!alive(run)) return;
      if (response.status === 403) { await refusal(run, response); return; }
      if (response.status === 429) { stillLoop(run, LIMITED); return; }
      if (!response.ok) { mjpeg(run); return; }
      const config = await response.json();
      if (!alive(run)) return;
      if (!config.stream_types?.includes('web_rtc') || typeof RTCPeerConnection === 'undefined') { mjpeg(run); return; }
      const peer = new RTCPeerConnection({iceServers:config.ice_servers || []}); run.peer = peer;
      const video = picture('video', run);
      peer.addTransceiver('video', {direction:'recvonly'}); peer.addTransceiver('audio', {direction:'recvonly'});
      peer.ontrack = event => {
        if (!alive(run)) return;
        // HA may send audio and video without an associated stream. Preserve
        // both tracks when the second ontrack arrives instead of replacing video.
        run.stream ||= new MediaStream(); run.stream.addTrack(event.track); video.srcObject = run.stream;
      };
      await peer.setLocalDescription(await peer.createOffer());
      if (!alive(run)) return;
      await waitFor(run, peer, 'icegatheringstatechange', () => peer.iceGatheringState === 'complete', 2000);
      if (!alive(run)) return;
      // The relay may spend 8 s awaiting HA plus 1.5 s folding candidates.
      // Let the server own that deadline instead of the still's 8 s deadline.
      // Disposal lets this POST settle so the late-session path can DELETE it.
      const answerResponse = await request(run, url + '/webrtc', {method:'POST',
        headers:{'Content-Type':'application/json'}, body:JSON.stringify({offer:peer.localDescription.sdp})}, 12000, true);
      if (answerResponse.status === 403) { if (alive(run)) await refusal(run, answerResponse); return; }
      if (answerResponse.status === 429) { await disconnect(run); if (alive(run)) stillLoop(run, LIMITED); return; }
      if (!answerResponse.ok) throw new Error('Camera unavailable');
      const answer = await answerResponse.json();
      if (!alive(run)) { void deleteSession(run, answer.session); return; }
      if (!answer.session || !answer.answer) throw new Error('Camera unavailable');
      run.session = answer.session;
      const connected = waitFor(run, peer, 'connectionstatechange', () => peer.connectionState === 'connected', 6000);
      await peer.setRemoteDescription({type:'answer', sdp:answer.answer});
      if (!await connected || !alive(run)) { if (alive(run)) await fallback(run); return; }
      say('webrtc');
      peer.addEventListener('connectionstatechange', () => {
        if (alive(run) && run.peer === peer && peer.connectionState === 'failed') void fallback(run);
      });
      run.keep = later(run, () => void keep(run), 10000);
    } catch { if (alive(run)) await fallback(run); }
  }
  function visibility() {
    if (document.hidden) dispose(current);
    else if (!stopped && (!current || current.closed)) void start();
  }
  document.addEventListener('visibilitychange', visibility);
  void start();
  return {
    get state() { return state; }, get element() { return media; },
    get stopped() { return stopped; },
    get pendingHandOver() { return handovers.get(entityId)?.feed === this; },
    setOnState(next) { onState = next; onState(state, copyLine); },
    moveTo(newHost) { host = newHost; if (media) host.append(media); },
    stop() {
      if (stopped) return; stopped = true;
      const pending = handovers.get(entityId);
      if (pending?.feed === this) { clearTimeout(pending.timer); handovers.delete(entityId); }
      document.removeEventListener('visibilitychange', visibility); dispose(current);
    },
  };
}
