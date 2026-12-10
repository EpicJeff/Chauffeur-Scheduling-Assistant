import { openFeed, handOver } from './camera_feed.js';
import { modeShows } from './mode_state.js';
import { safeArea } from './safe_area.js';
import { base } from '../twin_library.js';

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
  const events = new AbortController();
  let enabled = false, stopped = false, lastKey = '';
  const rows = cameras.filter(c => c.marker.kind === 'camera' || c.marker.entity_id?.startsWith('camera.')).map(entry => {
    const line = make('div', 'twin-security-card-line', layer); line.hidden = true;
    const card = make('button', 'twin-security-card', layer); card.type = 'button'; card.hidden = true;
    card.dataset.entityId = entry.marker.entity_id;
    const media = make('div', 'twin-security-card-media', card);
    const header = make('div', 'twin-security-card-header', card);
    const name = make('b', 'twin-security-card-name', header); name.textContent = entry.marker.name || 'Camera';
    const badge = make('span', 'twin-security-card-badge', header); badge.hidden = true;
    const copy = make('div', 'twin-security-card-copy', card); copy.setAttribute('role', 'status'); copy.hidden = true;
    const row = {entry, card, line, media, badge, copy, feed:null, loan:null, offTimer:null, fadeTimer:null, visible:false};
    card.addEventListener('click', event => {
      event.stopPropagation();
      if (row.loan && !row.loan.stopped) return;
      const marker = entry.marker, current = live.marker?.(marker.device_id) || marker;
      if (view.tier !== 'low' && row.feed) {
        row.loan = row.feed; row.feed = null;
        handOver(marker.entity_id, row.loan);
        row.loan.setOnState(() => {});
        // The ring moves the live element. Keep the camera's existing poster here.
        const poster = make('img', 'twin-security-card-poster'); poster.alt = name.textContent;
        const still = row.still;
        if (still) poster.src = still;
        media.replaceChildren(poster); badge.hidden = true; copy.hidden = true;
        card.dataset.state = 'handed-over';
      }
      live.openRing({...marker, ...current});
    }, {signal:events.signal});
    return row;
  });

  function close(row) { row.feed?.stop(); row.feed = null; }
  function open(row) {
    if (row.feed || row.loan && !row.loan.stopped || !row.visible || !enabled) return;
    row.loan = null; row.media.replaceChildren();
    const marker = row.entry.marker, current = live.marker?.(marker.device_id) || marker;
    if (current.offered === false) {
      row.card.dataset.state = 'refused'; row.copy.textContent = 'This camera is not available here.'; row.copy.hidden = false; return;
    }
    const path = base() + 'api/house/camera/' + encodeURIComponent(marker.entity_id);
    row.still = current.still || (window.chfAuthUrl ? window.chfAuthUrl(path) : path);
    row.feed = openFeed({entityId:marker.entity_id, name:marker.name, host:row.media, still:row.still,
      stillOnly:view.tier === 'low', onState:(state, copy) => {
        assign(row.card.dataset, 'state', state);
        const badge = state === 'still' ? (view.tier === 'low' ? 'STILL · tap for live' : 'STILL') : ['webrtc', 'mjpeg'].includes(state) ? 'LIVE' : '';
        assign(row.badge, 'textContent', badge); assign(row.badge, 'hidden', !badge);
        assign(row.copy, 'textContent', copy || ''); assign(row.copy, 'hidden', !copy);
        lastKey = ''; // A changed copy line can change the card's measured height.
      }});
  }
  function visibility(row, visible) {
    if (row.visible === visible) return;
    row.visible = visible;
    if (visible) {
      clearTimeout(row.offTimer); clearTimeout(row.fadeTimer); row.offTimer = row.fadeTimer = null;
      assign(row.card, 'hidden', false); assign(row.line, 'hidden', false);
      style(row.card, 'opacity', '1'); style(row.line, 'opacity', '1');
    } else {
      style(row.card, 'opacity', '0'); style(row.line, 'opacity', '0');
      row.fadeTimer = setTimeout(() => { row.card.hidden = row.line.hidden = true; }, 200);
      row.offTimer = setTimeout(() => { close(row); row.offTimer = null; }, 5000);
    }
  }
  function deactivate() {
    for (const row of rows) {
      clearTimeout(row.offTimer); clearTimeout(row.fadeTimer); row.offTimer = row.fadeTimer = null;
      if (row.loan?.pendingHandOver) row.loan.stop();
      close(row); row.visible = false; row.card.hidden = row.line.hidden = true;
    }
    layer.hidden = true; lastKey = '';
  }
  return {
    draw(mode) {
      if (stopped) return;
      const next = modeShows(mode, 'security');
      if (!next) { if (enabled) { enabled = false; deactivate(); } return; }
      if (!enabled) { enabled = true; layer.hidden = false; }
      const camera = view.camera;
      if (!camera) return;
      const rect = view.renderer3.domElement.getBoundingClientRect(), safe = safeArea();
      safe.top = Math.max(safe.top, safe.bar);
      safe.left = Math.max(safe.left, rect.left); safe.top = Math.max(safe.top, rect.top);
      safe.right = Math.min(safe.right, rect.left + rect.width); safe.bottom = Math.min(safe.bottom, rect.top + rect.height);
      const ring = document.querySelector('[data-ring]');
      const ringBox = ring && !ring.hidden ? ring.getBoundingClientRect() : null;
      const key = JSON.stringify([camera.uuid, camera.matrixWorld.elements, camera.projectionMatrix.elements,
        rect.left, rect.top, rect.width, rect.height, view.levels?.snapshot(), view.tier, safe,
        ringBox && [ringBox.left, ringBox.top, ringBox.width, ringBox.height],
        rows.map(r => { const s = r.entry.spec; return s && [s.origin.toArray(), s.axis.toArray(), s.length]; })]);
      if (key === lastKey) { for (const row of rows) if (row.loan?.stopped) open(row); return; }
      lastKey = key;
      const visible = [], boxes = [];
      for (const row of rows) {
        const spec = row.entry.spec;
        if (!spec) continue;
        const anchor = cardAnchor(spec), point = anchor.clone().project(camera);
        const front = anchor.clone().applyMatrix4(camera.matrixWorldInverse).z < 0;
        const shown = front && point.z >= -1 && point.z <= 1 && Math.abs(point.x) <= 1 && Math.abs(point.y) <= 1;
        visibility(row, shown);
        if (!shown) continue;
        const width = Math.min(cardWidth(camera.position.distanceTo(anchor)), Math.max(1, safe.right - safe.left));
        style(row.card, 'width', `${width}px`);
        style(row.card, 'maxHeight', `${Math.max(1, safe.bottom - safe.top)}px`);
        open(row);
        const height = row.card.offsetHeight || width * 9 / 16 + 40;
        const marker = spec.origin.clone().project(camera);
        row.marker = {x:rect.left + (marker.x + 1) * rect.width / 2, y:rect.top + (1 - marker.y) * rect.height / 2};
        boxes.push({x:rect.left + (point.x + 1) * rect.width / 2 - width / 2,
          y:rect.top + (1 - point.y) * rect.height / 2 - height / 2, width, height});
        visible.push(row);
      }
      if (ringBox?.width) boxes.push({x:ringBox.left, y:ringBox.top, width:ringBox.width, height:ringBox.height, fixed:true});
      const placed = relaxCards(boxes, safe);
      visible.forEach((row, i) => {
        const box = placed[i]; style(row.card, 'left', `${box.x}px`); style(row.card, 'top', `${box.y}px`);
        const {x, y} = row.marker;
        const edges = [{x:box.x,y:box.y+box.height/2}, {x:box.x+box.width,y:box.y+box.height/2},
          {x:box.x+box.width/2,y:box.y}, {x:box.x+box.width/2,y:box.y+box.height}];
        const edge = edges.sort((a,b) => Math.hypot(a.x-x,a.y-y)-Math.hypot(b.x-x,b.y-y))[0];
        style(row.line, 'left', `${edge.x}px`); style(row.line, 'top', `${edge.y}px`);
        style(row.line, 'width', `${Math.hypot(x-edge.x,y-edge.y)}px`);
        style(row.line, 'transform', `rotate(${Math.atan2(y-edge.y,x-edge.x)}rad)`);
      });
    },
    stop() { if (stopped) return; stopped = true; enabled = false; events.abort(); deactivate(); layer.remove(); },
  };
}
