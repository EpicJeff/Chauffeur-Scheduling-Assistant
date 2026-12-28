import { openFeed, handOver, registerLender } from './camera_feed.js';
import { modeShows } from './mode_state.js';
import { safeArea } from './safe_area.js';

export const LIVE_CARDS = 4;
export const cardAnchor = spec => spec.origin.clone().addScaledVector(spec.axis, .4 * spec.length);
export const cardWidth = distanceM => Math.max(160, Math.min(280, 280 - (distanceM - 6) * 5));

// Rectangles use their top-left corner. Fixed rectangles reserve the open ring.
export function relaxCards(rects, safe, iterations = 6) {
  const rows = rects.map(r => ({...r}));
  const clamp = r => {
    if (r.fixed) return;
    r.x = Math.max(safe.left, Math.min(safe.right - r.width, r.x));
    r.y = Math.max(safe.top, Math.min(safe.bottom - r.height, r.y));
  };
  rows.forEach(clamp);
  for (let pass = 0; pass < Math.min(6, iterations); pass++) {
    for (let i = 0; i < rows.length; i++) for (let j = i + 1; j < rows.length; j++) {
      const a = rows[i], b = rows[j];
      if (a.fixed && b.fixed) continue;
      const dx = Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x);
      const dy = Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y);
      if (dx <= 0 || dy <= 0) continue;
      // Choose the shortest separation with enough room on its two sides.
      // Trying both axes also lets cards escape a ring against a safe-area edge.
      const choices = [];
      for (const [key, size, low, high] of [['x', 'width', 'left', 'right'], ['y', 'height', 'top', 'bottom']]) {
        for (const sign of [-1, 1]) {
          const push = (sign < 0 ? a[key] + a[size] - b[key] : b[key] + b[size] - a[key]) + 2;
          const roomA = a.fixed ? 0 : Math.max(0, sign < 0 ? a[key] - safe[low] : safe[high] - a[key] - a[size]);
          const roomB = b.fixed ? 0 : Math.max(0, sign < 0 ? safe[high] - b[key] - b[size] : b[key] - safe[low]);
          if (roomA + roomB >= push) choices.push({key, sign, push, roomA, roomB});
        }
      }
      const best = choices.sort((a, b) => a.push - b.push)[0];
      if (!best) continue; // More cards than the available screen can hold.
      const {key, sign, push, roomA, roomB} = best;
      let moveA = Math.min(roomA, push / 2), moveB = Math.min(roomB, push - moveA);
      moveA += Math.min(roomA - moveA, push - moveA - moveB);
      a[key] += sign * moveA; b[key] -= sign * moveB;
    }
  }
  return rows;
}

const make = (tag, cls, parent) => {
  const node = document.createElement(tag); node.className = cls; parent?.append(node); return node;
};
const assign = (node, property, value) => { if (node[property] !== value) node[property] = value; };
const style = (node, property, value) => { if (node.style[property] !== value) node.style[property] = value; };

export function mountSecurityCards({view, live, cameras}) {
  const layer = make('div', 'twin-security-cards'); layer.hidden = true; document.body.append(layer);
  const canvas = view.renderer3.domElement, events = new AbortController();
  let enabled = false, stopped = false, dirty = true, geometryDirty = true, ringDirty = true, rankDirty = true, rankTimer;
  let lastRankAt = -Infinity;
  let rect, safe, ringBox, ringDevice = null, lastCamera, lastTier, lastLevel, lastBuilding, lastFloor, lastRoom;
  const matrices = new Float64Array(32); matrices.fill(NaN);
  const rows = cameras.filter(c => c.marker.kind === 'camera' || c.marker.entity_id?.startsWith('camera.')).map(entry => {
    const line = make('div', 'twin-security-card-line', layer); line.hidden = true;
    const card = make('button', 'twin-security-card', layer); card.type = 'button'; card.hidden = true;
    card.dataset.entityId = entry.marker.entity_id;
    const media = make('span', 'twin-security-card-media', card);
    const header = make('span', 'twin-security-card-header', card);
    const name = make('span', 'twin-security-card-name', header); name.textContent = entry.marker.name || 'Camera';
    const badge = make('span', 'twin-security-card-badge', header); badge.hidden = true;
    const copy = make('span', 'twin-security-card-copy', card); copy.setAttribute('role', 'status'); copy.hidden = true;
    const row = {entry, card, line, media, header, name, badge, copy, feed:null, loan:null,
      offTimer:null, fadeTimer:null, visible:false, liveSlot:false, suspended:false,
      metricsDirty:true, textHeight:40, specValues:new Float64Array(7).fill(NaN)};
    card.addEventListener('click', event => {
      event.stopPropagation();
      if (row.loan && !row.loan.stopped || row.suspended) return;
      const marker = entry.marker, current = live.marker?.(marker.device_id) || marker;
      if (row.feed && !row.stillOnly) handOver(marker.entity_id, lend(row));
      else suspend(row);
      live.openRing({...marker, ...current});
    }, {signal:events.signal});
    card.addEventListener('wheel', event => {
      event.preventDefault(); event.stopPropagation();
      canvas.dispatchEvent(new WheelEvent('wheel', {
        deltaX:event.deltaX, deltaY:event.deltaY, deltaZ:event.deltaZ, deltaMode:event.deltaMode,
        clientX:event.clientX, clientY:event.clientY, ctrlKey:event.ctrlKey, shiftKey:event.shiftKey,
        altKey:event.altKey, metaKey:event.metaKey, bubbles:true, cancelable:true,
      }));
    }, {signal:events.signal, passive:false});
    return row;
  });
  function text(row, badge, copy) {
    if (row.badge.textContent !== badge || row.copy.textContent !== copy) { row.metricsDirty = true; dirty = true; }
    assign(row.badge, 'textContent', badge); assign(row.badge, 'hidden', !badge);
    assign(row.copy, 'textContent', copy); assign(row.copy, 'hidden', !copy);
  }
  function close(row) { row.feed?.stop(); row.feed = null; }
  function suspend(row) {
    close(row); row.suspended = true;
    if (row.media.childNodes.length) row.media.replaceChildren();
    text(row, '', ''); assign(row.card.dataset, 'state', 'handed-over');
  }
  function lend(row) {
    const feed = row.feed;
    if (!feed) return null;
    // Capture pixels, never a still URL (including when video is not ready yet).
    let poster = null;
    try {
      const source = feed.element, video = source?.localName === 'video';
      const width = video ? source.videoWidth : source?.naturalWidth;
      const height = video ? source.videoHeight : source?.naturalHeight;
      if (width > 0 && height > 0 && (!video || source.readyState >= 2)) {
        const shot = document.createElement('canvas'); shot.className = 'twin-security-card-poster';
        const dpr = Math.min(2, window.devicePixelRatio || 1), boxWidth = row.width || 280;
        shot.width = Math.max(1, Math.round(boxWidth * dpr)); shot.height = Math.max(1, Math.round(boxWidth * 9 / 16 * dpr));
        const scale = Math.min(shot.width / width, shot.height / height), dw = width * scale, dh = height * scale;
        // Transparent letterboxing shows the same media background as the live contain view.
        shot.getContext('2d').drawImage(source, (shot.width - dw) / 2, (shot.height - dh) / 2, dw, dh); poster = shot;
      }
    } catch { /* An unready frame leaves an empty media box. */ }
    row.feed = null; row.loan = feed; row.liveSlot = false; rankDirty = true; feed.setOnState(() => {});
    row.media.replaceChildren(...(poster ? [poster] : [])); text(row, '', '');
    assign(row.card.dataset, 'state', 'handed-over');
    return feed;
  }
  const unregister = registerLender(entityId => {
    if (!enabled || stopped) return null;
    const row = rows.find(r => r.entry.marker.entity_id === entityId);
    if (!row || !row.feed) return null;
    if (row.stillOnly) { suspend(row); return null; }
    return lend(row);
  });
  function open(row) {
    if (row.feed || row.loan && !row.loan.stopped || row.suspended || !row.visible || !enabled) return;
    row.loan = null;
    const marker = row.entry.marker, current = live.marker?.(marker.device_id) || marker;
    if (ringDevice === marker.device_id) return;
    if (current.offered === false) {
      if (row.media.childNodes.length) row.media.replaceChildren();
      assign(row.card.dataset, 'state', 'refused'); text(row, '', 'This camera is not available here.'); return;
    }
    if (row.media.childNodes.length) row.media.replaceChildren();
    row.still = current.still;
    row.openTier = view.tier; row.stillOnly = (view.renderTier ?? view.tier) === 'low' || !row.liveSlot;
    row.feed = openFeed({entityId:marker.entity_id, name:marker.name, host:row.media, still:row.still,
      stillOnly:row.stillOnly, onState:(state, copy) => {
        assign(row.card.dataset, 'state', state);
        text(row, state === 'still' ? (row.stillOnly ? 'STILL \u00b7 tap for live' : 'STILL')
          : ['webrtc', 'mjpeg'].includes(state) ? 'LIVE' : '', copy || '');
      }});
  }
  function visibility(row, visible) {
    if (row.visible === visible) return;
    row.visible = visible;
    if (visible) {
      clearTimeout(row.offTimer); clearTimeout(row.fadeTimer); row.offTimer = row.fadeTimer = null;
      assign(row.card, 'hidden', false);
      style(row.card, 'opacity', '1'); style(row.line, 'opacity', '1');
    } else {
      style(row.card, 'opacity', '0'); style(row.line, 'opacity', '0');
      row.fadeTimer = setTimeout(() => { row.card.hidden = row.line.hidden = true; }, 200);
      row.offTimer = setTimeout(() => { close(row); row.liveSlot = false; row.offTimer = null; rankDirty = dirty = true; }, 5000);
    }
  }
  function invalidate() { geometryDirty = dirty = true; }
  window.addEventListener('resize', invalidate, {signal:events.signal});
  document.addEventListener('twinringmoved', event => {
    ringDevice = event.detail?.deviceId || null;
    ringDirty = true;
  }, {signal:events.signal});
  const observer = typeof ResizeObserver === 'function' ? new ResizeObserver(invalidate) : null;
  observer?.observe(canvas);
  for (const id of ['twin-controls', 'panel-shelf', 'panel-fade', 'chat-overlay-container', 'twin-modes']) {
    const node = document.getElementById(id); if (node) observer?.observe(node);
  }
  const chat = document.getElementById('chat-overlay-container');
  const chatObserver = chat && typeof MutationObserver === 'function' ? new MutationObserver(invalidate) : null;
  if (chatObserver) chatObserver.observe(chat, {attributes:true, attributeFilter:['class', 'style']});
  // The panel chat bar animates transform and visibility; measure again once it has finished.
  chat?.addEventListener('transitionend', event => { if (event.target === chat) invalidate(); }, {signal:events.signal});
  function geometry() {
    rect = canvas.getBoundingClientRect(); safe = safeArea();
    safe.left = Math.max(safe.left, rect.left); safe.top = Math.max(safe.top, safe.bar, rect.top);
    safe.right = Math.min(safe.right, rect.left + rect.width); safe.bottom = Math.min(safe.bottom, rect.top + rect.height);
    geometryDirty = false; ringDirty = true;
  }
  function ringGeometry() {
    const ring = document.querySelector('[data-ring]'); ringBox = null;
    if (ring && !ring.hidden) {
      const a = ring.getBoundingClientRect();
      let left = a.left, top = a.top, right = a.right, bottom = a.bottom;
      // A side card protrudes beyond the root's own border box.
      for (const node of ring.querySelectorAll('.twin-ring-side')) {
        const b = node.getBoundingClientRect();
        left = Math.min(left,b.left); top = Math.min(top,b.top); right = Math.max(right,b.right); bottom = Math.max(bottom,b.bottom);
      }
      ringBox = {x:left,y:top,width:right-left,height:bottom-top,fixed:true};
    }
    ringDirty = false;
  }
  function changed(camera) {
    let moved = camera !== lastCamera || view.tier !== lastTier;
    lastCamera = camera; lastTier = view.tier;
    for (let i=0;i<32;i++) {
      const value = i < 16 ? camera.matrixWorld.elements[i] : camera.projectionMatrix.elements[i-16];
      if (matrices[i] !== value) { matrices[i] = value; moved = true; }
    }
    const at = view.levels?.snapshot();
    if (at?.level !== lastLevel || at?.building !== lastBuilding || at?.floor !== lastFloor || at?.room !== lastRoom) moved = true;
    lastLevel = at?.level; lastBuilding = at?.building; lastFloor = at?.floor; lastRoom = at?.room;
    for (const row of rows) {
      const s = row.entry.spec; if (!s) continue;
      for (let i=0;i<7;i++) {
        const value = i===6 ? s.length : i<3 ? s.origin.getComponent(i) : s.axis.getComponent(i-3);
        if (row.specValues[i] !== value) { row.specValues[i] = value; moved = true; }
      }
    }
    return moved;
  }
  function rank() {
    const candidates = rows.filter(r => r.visible && !r.loan && !r.suspended);
    const reserved = rows.filter(r => !r.visible && r.liveSlot && r.feed);
    const slots = [...reserved, ...candidates.filter(r => r.liveSlot).sort((a,b) => a.distance-b.distance)].slice(0,LIVE_CARDS);
    for (const row of candidates.sort((a,b) => a.distance-b.distance)) {
      if (slots.includes(row)) continue;
      if (slots.length < LIVE_CARDS) slots.push(row);
      else {
        const replaceable = slots.filter(r => r.visible);
        const far = replaceable.reduce((a,b) => !a || b.distance>a.distance?b:a, null);
        if (far && row.distance < far.distance * .85) slots[slots.indexOf(far)] = row;
      }
    }
    for (const row of rows) {
      const next = slots.includes(row);
      if (row.liveSlot !== next) { row.liveSlot = next; close(row); }
    }
    rankDirty = false;
    lastRankAt = performance.now();
  }
  function deactivate() {
    clearTimeout(rankTimer);
    for (const row of rows) {
      clearTimeout(row.offTimer); clearTimeout(row.fadeTimer); row.offTimer = row.fadeTimer = null;
      if (row.loan?.pendingHandOver) row.loan.stop();
      close(row); row.visible = false; row.suspended = false; row.liveSlot = false; row.card.hidden = row.line.hidden = true;
    }
    layer.hidden = true; dirty = geometryDirty = rankDirty = true;
  }
  return {
    draw(mode) {
      if (stopped) return;
      if (!modeShows(mode, 'security')) { if (enabled) { enabled = false; deactivate(); } return; }
      if (!enabled) { enabled = true; layer.hidden = false; }
      const camera = view.camera; if (!camera) return;
      const moved = changed(camera);
      if (moved) {
        clearTimeout(rankTimer);
        rankTimer = setTimeout(() => { geometryDirty = rankDirty = dirty = true; }, 150);
        // Long drags and idle orbits still admit newly visible cameras; hysteresis limits churn.
        if (performance.now() - lastRankAt >= 2000) rankDirty = true;
      }
      for (const row of rows) {
        if (row.loan?.stopped) { row.loan = null; dirty = rankDirty = true; }
        if (row.suspended && ringDevice !== row.entry.marker.device_id) { row.suspended = false; dirty = true; }
        if (row.feed && row.openTier !== view.tier) { close(row); dirty = true; }
      }
      if (!moved && !dirty && !geometryDirty && !ringDirty && !rankDirty) return;
      if (geometryDirty) geometry();
      if (ringDirty) ringGeometry();
      // All layout reads precede the card/line writes. Text metrics only change with text.
      for (const row of rows) if (row.metricsDirty && !row.card.hidden) {
        row.textHeight = (row.header.offsetHeight || 34) + (row.copy.hidden ? 0 : row.copy.offsetHeight || 26) + 2;
        row.metricsDirty = false;
      }
      dirty = false; assign(layer.dataset, 'tier', view.renderTier ?? view.tier);
      const visible = [], boxes = [];
      for (const row of rows) {
        const spec = row.entry.spec; if (!spec) continue;
        const anchor = cardAnchor(spec), point = anchor.clone().project(camera);
        const front = anchor.clone().applyMatrix4(camera.matrixWorldInverse).z < 0;
        const shown = front && point.z >= -1 && point.z <= 1 && Math.abs(point.x) <= 1 && Math.abs(point.y) <= 1;
        visibility(row, shown); if (!shown) continue;
        row.distance = camera.position.distanceTo(anchor);
        const width = Math.min(Math.round(cardWidth(row.distance)/4)*4, Math.max(1,safe.right-safe.left)); row.width = width;
        const height = width * 9 / 16 + row.textHeight;
        const marker = spec.origin.clone().project(camera);
        row.originFront = spec.origin.clone().applyMatrix4(camera.matrixWorldInverse).z < 0;
        row.marker = {x:rect.left+(marker.x+1)*rect.width/2,y:rect.top+(1-marker.y)*rect.height/2};
        boxes.push({x:rect.left+(point.x+1)*rect.width/2-width/2,y:rect.top+(1-point.y)*rect.height/2-height/2,width,height});
        visible.push(row);
      }
      if (rankDirty) rank();
      // Downgrades happen before upgrades, so the page never exceeds the live budget.
      for (const row of rows) if (row.feed && row.stillOnly !== ((view.renderTier ?? view.tier) === 'low' || !row.liveSlot)) close(row);
      for (const row of visible) open(row);
      if (ringBox?.width) boxes.push(ringBox);
      const placed = relaxCards(boxes,safe);
      visible.forEach((row,i) => {
        const box=placed[i];
        style(row.card,'width',`${box.width}px`); style(row.card,'maxHeight',`${Math.max(1,safe.bottom-safe.top)}px`);
        style(row.card,'transform',`translate3d(${box.x}px, ${box.y}px, 0)`);
        assign(row.line,'hidden',!row.originFront);
        if (!row.originFront) return;
        const {x,y}=row.marker;
        const edges=[{x:box.x,y:box.y+box.height/2},{x:box.x+box.width,y:box.y+box.height/2},
          {x:box.x+box.width/2,y:box.y},{x:box.x+box.width/2,y:box.y+box.height}];
        const edge=edges.sort((a,b)=>Math.hypot(a.x-x,a.y-y)-Math.hypot(b.x-x,b.y-y))[0];
        style(row.line,'width',`${Math.round(Math.hypot(x-edge.x,y-edge.y))}px`);
        style(row.line,'transform',`translate3d(${edge.x}px, ${edge.y}px, 0) rotate(${Math.atan2(y-edge.y,x-edge.x)}rad)`);
      });
    },
    stop() {
      if (stopped) return; stopped=true; enabled=false;
      unregister(); observer?.disconnect(); chatObserver?.disconnect(); events.abort(); deactivate(); layer.remove();
    },
  };
}
