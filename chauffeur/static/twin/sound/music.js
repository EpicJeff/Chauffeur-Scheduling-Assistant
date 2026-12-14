// One leased Sendspin copy per device. Its muted element NEVER feeds speakers:
// the MediaStream is connected only to voices routed by the shared sound engine.
const PLAYER_KEY = 'chf.twin.musicPlayerId';
const REASONS = Object.freeze({no_item: "TV sound can't be mirrored", no_match: 'No match for this track',
  not_ma: "This speaker isn't in Music Assistant", no_token: 'Needs the Music Assistant token', refused: "Couldn't play this here"});
export function musicStatus(status = {}) {
  if (status.state === 'pending' || status.reason === 'reconnect') return ['Starting…', status.title].filter(Boolean).join(' · ');
  return REASONS[status.reason] || [status.title, status.artist].filter(Boolean).join(' · ');
}
export function musicIdentity(logic, storage) {
  let id;
  try { storage ??= globalThis.localStorage; id = storage?.getItem(PLAYER_KEY); } catch { /* Device storage may be denied. */ }
  if (!/^chauffeur-twin-[A-Za-z0-9_-]+$/.test(id || '')) {
    id = 'chauffeur-twin-' + logic.deviceId();
    try { storage?.setItem(PLAYER_KEY, id); } catch { /* This tab retains its identity. */ }
  }
  return {id, name: 'Chauffeur twin ' + id.slice('chauffeur-twin-'.length, 'chauffeur-twin-'.length + 4)};
}

export function createMusicMirror({context, onStatus = () => {},
  logic = async () => { await import('../../music_logic.js'); return globalThis.MusicLogic; },
  send = (...args) => (window.chfControlFetch || fetch)(...args)} = {}) {
  let enabled = false, disposed = false, selected = null, selectedVersion, selectedEntity, pending = false, worker = null;
  let player, socket, audio, identity, helpers, stream, streamNode, loading, warned = false, timer, beaconUrl;
  let lastRequested = false, epoch = 0, unloaded = false, wasEnabled = false;
  let notMaEntity = null, graceTimer = null;
  let established = false, reconnectAttempts = 0, retryTimer, retryResolve, watchdog, rebuildRequested = false;
  let lastWatchdogRebuild = -Infinity;
  const voices = new Set(), releases = new Map();
  const base = () => window.chfBase || '/';
  const permitted = () => enabled && !disposed && !document.hidden;
  function status(value) { onStatus(musicStatus(value), value); }
  function mute() {
    for (const voice of voices) voice.set({t: 0});
  }
  function warn(message) {
    if (!warned) { warned = true; console.warn(message); }
  }
  function connectVoice(voice) {
    try { streamNode.connect(voice.output); }
    catch { streamNode?.disconnect(); streamNode = null; warn('[twin-music] MediaStream tap failed; music stays silent.'); }
  }
  function tap(ready = false) {
    const ctx = context();
    if (!ctx || !audio) return;
    if (!(globalThis.MediaStream && audio.srcObject instanceof globalThis.MediaStream)) {
      if (ready) warn('[twin-music] Sendspin has no MediaStream; music stays silent.');
      return;
    }
    if (stream === audio.srcObject) return;
    streamNode?.disconnect(); streamNode = null; stream = audio.srcObject;
    try {
      streamNode = ctx.createMediaStreamSource(stream);
      for (const voice of voices) if (!voice.stopped && streamNode) connectVoice(voice);
    } catch { streamNode?.disconnect(); streamNode = null; warn('[twin-music] MediaStream tap failed; music stays silent.'); }
  }
  const tapReady = () => tap(true);
  function clearWatchdog() { clearInterval(watchdog); watchdog = null; }
  function watchAudio(token) {
    if (watchdog || !selected || !permitted() || graceTimer) return;
    let silentSince = Date.now(), wasPlaying = player?.isPlaying;
    watchdog = setInterval(() => {
      if (token !== epoch || !selected || !permitted() || graceTimer) { clearWatchdog(); return; }
      const playing = player?.isPlaying, scheduler = player?.scheduler;
      const queued = scheduler?.audioBufferQueue?.length, scheduled = scheduler?.scheduledSources?.length;
      const hasPlaying = typeof playing === 'boolean';
      const hasBuffers = typeof queued === 'number' && typeof scheduled === 'number';
      if (!hasPlaying && !hasBuffers) {
        silentSince = null; return;
      }
      const now = Date.now(), started = playing && wasPlaying === false;
      wasPlaying = playing;
      const silent = hasPlaying && !playing || hasBuffers && queued === 0 && scheduled === 0;
      if (started || !silent) {
        silentSince = started ? now : null; return;
      }
      silentSince ??= now;
      if (now - silentSince < 8000 || now - lastWatchdogRebuild < 60000) return;
      lastWatchdogRebuild = now;
      clearWatchdog();
      rebuildRequested = true;
      schedule();
    }, 2000);
  }
  function cancelRetry() {
    clearTimeout(retryTimer); retryTimer = null;
    retryResolve?.(); retryResolve = null;
  }
  function backoff(ms) {
    return new Promise(resolve => {
      retryResolve = resolve;
      retryTimer = setTimeout(() => { retryTimer = null; retryResolve = null; resolve(); }, ms);
    });
  }
  async function ensurePlayer() {
    if (!loading && established && socket && socket.readyState !== 1) await releasePlayer();
    if (player) return;
    if (loading) return loading;
    loading = (async () => {
      helpers = await logic();
      if (!permitted() || !selected) return;
      identity ??= musicIdentity(helpers);
      beaconUrl = helpers.authUrl(base() + 'api/house/sound/stop');
      const Player = await helpers.loadSendspin();
      if (!Player || !permitted() || !selected) return;
      audio = document.createElement('audio'); audio.muted = true; audio.hidden = true;
      audio.addEventListener('canplay', tapReady); audio.addEventListener('playing', tapReady);
      document.body.append(audio);
      socket = helpers.sendspinSocket({apiBase: base()}).socket;
      player = new Player({playerId: identity.id, clientName: identity.name, baseUrl: location.origin,
        webSocket: socket, correctionMode: 'quality-local', outputMode: 'media-element', audioElement: audio});
      try {
        // Match the music card's decoder unlock. The twin's own context was
        // already resumed synchronously by the enabling gesture.
        try { await player.unlock?.(); } catch { /* A reconnect may have no gesture. */ }
        await player.connect();
        // connect() can resolve before the adopted socket's handshake. Wait for it
        // before asking MA to address this player's queue.
        if (socket.readyState === 0) await new Promise((resolve, reject) => {
          const finish = error => { clearTimeout(timeout); socket.removeEventListener('open', open);
            socket.removeEventListener('close', close); error ? reject(error) : resolve(); };
          const open = () => finish(), close = () => finish(new Error('Audio connection closed'));
          const timeout = setTimeout(() => finish(new Error('Audio connection timed out')), 5000);
          socket.addEventListener('open', open, {once: true}); socket.addEventListener('close', close, {once: true});
        });
        if (socket.readyState !== 1) throw new Error('Audio connection closed');
        established = true;
        player.setVolume?.(100);
        tap();
      } catch (error) { await releasePlayer(); throw error; }
    })().finally(() => { loading = null; });
    return loading;
  }
  async function releasePlayer() {
    clearWatchdog();
    const oldPlayer = player, oldSocket = socket, oldNode = streamNode, oldAudio = audio;
    player = socket = streamNode = stream = audio = null; established = false;
    try { await oldPlayer?.disconnect?.(); } catch { /* Already disconnected. */ }
    oldSocket?.close(); oldNode?.disconnect();
    oldAudio?.removeEventListener('canplay', tapReady); oldAudio?.removeEventListener('playing', tapReady);
    oldAudio?.remove();
  }
  async function post(path, body) {
    const response = await send(base() + 'api/house/sound/' + path, {method: 'POST',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
      signal: globalThis.AbortSignal?.timeout?.(30000)});
    if (!response.ok) throw new Error('Music request refused');
    return response.json();
  }
  function schedule() {
    pending = true;
    if (worker) return worker;
    reconnectAttempts = 0;
    worker = (async () => {
      while (pending) {
        pending = false;
        const source = permitted() ? selected : null, token = epoch;
        try {
          if (source) {
            if (rebuildRequested) { rebuildRequested = false; await releasePlayer(); }
            if (token !== epoch || !permitted()) continue;
            await ensurePlayer();
            if (!player || token !== epoch || !permitted()) continue;
            lastRequested = true;
            const entityId = source.entity_id;
            const result = await post('listen', {room: source.room, entity_id: entityId, twin_player_id: identity.id});
            if (token === epoch && permitted()) {
              if (result.reason === 'reconnect') {
                status(result);
                await releasePlayer();
                if (token !== epoch || !permitted()) continue;
                if (++reconnectAttempts >= 4) {
                  pending = false;
                  status({state: 'unavailable', reason: 'refused'});
                  continue;
                }
                await backoff(1000 * 2 ** (reconnectAttempts - 1));
                if (token === epoch && permitted()) pending = true;
                continue;
              }
              if (result.state === 'playing') { reconnectAttempts = 0; watchAudio(token); }
              else clearWatchdog();
              // Keep only an empty/idle reply from erasing this entity's
              // diagnosis. Renewals still discover integrations that recover.
              const empty = !result.reason && (result.state === 'idle' || !result.state && !result.title && !result.artist);
              if (notMaEntity !== entityId || !empty) {
                notMaEntity = result.reason === 'not_ma' ? entityId : null;
                status(result);
              }
              tap(true);
            }
          } else if (identity && lastRequested && !graceTimer) {
            await post('stop', {twin_player_id: identity.id}); lastRequested = false;
          }
        } catch {
          if (token === epoch && permitted()) { notMaEntity = null; status({state: 'unavailable', reason: 'refused'}); }
        }
      }
    })().finally(() => { worker = null; });
    return worker;
  }
  function clearSelection() {
    clearWatchdog(); cancelRetry(); rebuildRequested = false;
    clearTimeout(graceTimer); graceTimer = null;
    ++epoch; selected = null; selectedVersion = undefined; selectedEntity = undefined; notMaEntity = null;
    clearInterval(timer); timer = null; mute(); status({});
    return schedule();
  }
  function visibility() {
    if (!document.hidden || (!selected && !lastRequested && !voices.size)) return;
    clearWatchdog(); cancelRetry(); rebuildRequested = false;
    if (!lastRequested) return clearSelection();
    // A quick tab switch keeps the leased copy; stop only if still hidden after the grace.
    mute(); graceTimer ??= setTimeout(() => { graceTimer = null; if (document.hidden) clearSelection(); else schedule(); }, 30000);
  }
  function unload() {
    if (unloaded) return;
    unloaded = true;
    clearWatchdog(); cancelRetry(); rebuildRequested = false;
    wasEnabled = enabled;
    enabled = false; ++epoch; pending = false; clearInterval(timer); mute();
    clearTimeout(graceTimer); graceTimer = null;
    if (identity && lastRequested && beaconUrl) navigator.sendBeacon?.(beaconUrl,
      new Blob([JSON.stringify({twin_player_id: identity.id})], {type: 'application/json'}));
    lastRequested = false; selected = null; selectedVersion = undefined; selectedEntity = undefined; notMaEntity = null;
  }
  function pageshow(event) {
    if (!event.persisted || disposed) return;
    unloaded = false;
    mirror.setEnabled(wasEnabled);
  }
  document.addEventListener('visibilitychange', visibility);
  window.addEventListener('pagehide', unload); window.addEventListener('beforeunload', unload);
  window.addEventListener('pageshow', pageshow);
  const mirror = {
    createVoice(ctx, source) {
      const output = ctx.createGain(); output.gain.value = 0;
      let level = 0;
      const voice = {output, stopped: false,
        set({t = 1}, when = ctx.currentTime) {
          const next = permitted() ? t : 0;
          if (!voice.stopped && level !== next) { output.gain.setTargetAtTime(next, when, .3); level = next; }
        },
        stop(when = ctx.currentTime) {
          if (voice.stopped) return;
          voice.stopped = true; voices.delete(voice); output.gain.setTargetAtTime(0, when, .3);
          const release = () => { if (streamNode) { try { streamNode.disconnect(output); } catch {} }
            output.disconnect(); releases.delete(voice); };
          releases.set(voice, {release, timer: setTimeout(release, 1500)});
        }};
      voices.add(voice); if (streamNode) connectVoice(voice);
      return voice;
    },
    setEnabled(value) {
      if (enabled === !!value) return;
      enabled = !!value;
      if (!enabled) clearSelection();
    },
    select(source) {
      rebuildRequested = false;
      if (!permitted()) source = null;
      if (source) { clearTimeout(graceTimer); graceTimer = null; }
      if (selected?.id === source?.id && selectedVersion === source?.version && selectedEntity === source?.entity_id) return worker;
      if (notMaEntity !== source?.entity_id) notMaEntity = null;
      clearWatchdog(); cancelRetry(); reconnectAttempts = 0;
      ++epoch; selected = source; selectedVersion = source?.version; selectedEntity = source?.entity_id;
      clearInterval(timer); timer = null;
      if (!source) {
        mute(); status({});
        if (permitted()) {
          graceTimer ??= setTimeout(() => { graceTimer = null; schedule(); }, 30000);
          return worker;
        }
      }
      else timer = setInterval(() => mirror.renew(), 10000);
      return schedule();
    },
    renew() { return selected && permitted() ? schedule() : Promise.resolve(); },
    stop: clearSelection,
    settled: () => worker || Promise.resolve(),
    async dispose() {
      if (disposed) return;
      enabled = false; await clearSelection(); disposed = true;
      document.removeEventListener('visibilitychange', visibility);
      window.removeEventListener('pagehide', unload); window.removeEventListener('beforeunload', unload);
      window.removeEventListener('pageshow', pageshow);
      await releasePlayer();
      for (const voice of voices) voice.output.disconnect(); voices.clear();
      for (const {release, timer} of releases.values()) { clearTimeout(timer); release(); }
    },
  };
  return mirror;
}
