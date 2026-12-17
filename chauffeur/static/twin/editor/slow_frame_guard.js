import { lawnDensity, lawnRadii, lawnWidthMm, migrateLawnLook } from '../grass_field.js';
import { resolvedLook } from '../yard_look.js';

// No DOM, timer or wall clock: animation frames own the detector's clock.
export function createSlowFrameDetector({ fps = 10, windowMs = 3000 } = {}) {
  const smoothingMs = 750;
  const times = new Float64Array(Math.max(1024, Math.ceil(fps * windowMs / 250) + 2));
  let first, count, last, slowSince, fired, blocked, graceUntil, frameMs, smoothed;
  function clearWindow() { first = count = 0; last = slowSince = null; fired = smoothed = false; frameMs = 0; }
  function reset() { clearWindow(); blocked = false; graceUntil = -Infinity; }
  reset();
  return {
    reset,
    get frameMs() { return frameMs; },
    frame(now, { busy, visible }) {
      if (busy || !visible) { reset(); blocked = true; return false; }
      if (blocked) { blocked = false; graceUntil = now + 1000; }
      if (now < graceUntil) return false;
      if (last !== null && (now - last > 5000 || now <= last)) clearWindow();
      const previous = last; last = now;
      if (count === times.length) { first = (first + 1) % times.length; --count; }
      times[(first + count++) % times.length] = now;
      while (count > 2 && times[(first + 1) % times.length] <= now - smoothingMs) {
        first = (first + 1) % times.length; --count;
      }
      if (count < 2 || now - times[first] < smoothingMs) return false;
      frameMs = (now - times[first]) / (count - 1);
      if (1000 / frameMs >= fps) slowSince = null;
      // The first full span already supplies slow time from a fresh start.
      // Later drops start at the newly observed slow interval, so old fast
      // samples cannot count toward the continuous three-second hold.
      else if (slowSince === null) slowSince = smoothed ? previous : times[first];
      smoothed = true;
      if (!fired && slowSince !== null && now - slowSince >= windowMs) { fired = true; return true; }
      return false;
    },
  };
}

export function lawnCostKey(look, tier) {
  look = migrateLawnLook(look);
  const radii = lawnRadii(look, tier);
  return `${tier}:${resolvedLook('lawn', look).type}:${lawnDensity(look)}:${lawnWidthMm(look)}:${radii?.near ?? 0}:${radii?.far ?? 0}`;
}

export function estimateLawnDensity({ frameMs, lawnTriangles, totalTriangles, density, targetMs = 1000 / 30 }) {
  if (![frameMs, lawnTriangles, totalTriangles, density, targetMs].every(Number.isFinite)
      || frameMs <= 0 || totalTriangles <= 0 || density <= 25 || targetMs <= 0) return null;
  const share = Math.min(1, lawnTriangles / totalTriangles);
  if (share < .25) return null;
  const estimate = density * (targetMs / frameMs - (1 - share)) / share;
  const next = Math.max(25, Number(Math.max(25, estimate).toPrecision(2)));
  return next <= density * .9 ? next : null;
}

const countLabel = value => {
  const n = Number(Number(value || 0).toPrecision(2));
  const unit = n >= 1e6 ? 1e6 : n >= 1e3 ? 1e3 : 1;
  return `${Number((n / unit).toPrecision(2))}${unit === 1e6 ? 'M' : unit === 1e3 ? 'k' : ''}`;
};
export function rankCosts({ grass, kitchens, stats }) {
  const costs = [];
  if (grass?.drawnNow > 0 && stats?.triangles > 0 && grass.triangles / stats.triangles >= .25)
    costs.push({ id: 'lawn', label: 'Lawn', detail: `${countLabel(grass.drawnNow)} blades in view` });
  if (kitchens?.draws > 0 && stats?.triangles > 0 && kitchens.triangles / stats.triangles >= .25)
    costs.push({ id: 'kitchens', label: 'Kitchens', detail: `${kitchens.draws} draws, ${countLabel(kitchens.triangles)} triangles` });
  const shares={lawn:grass?.triangles||0,kitchens:kitchens?.triangles||0};
  costs.sort((a,b)=>shares[b.id]-shares[a.id]);
  costs.push({ id: 'scene', label: 'Scene', detail: `${stats?.drawCalls || 0} draws, ${countLabel(stats?.triangles)} triangles` });
  return costs;
}

// Uses the editor-page and editor-actions vocabulary; placement is scoped to
// the scene, with no backdrop or modal focus trap. Rendering still works on edits.
export function mountSlowFrameGuard({ view, getPlan, op, openLawnCard, canEdit, signal }) {
  const host = view.renderer3.domElement.parentElement, detector = createSlowFrameDetector();
  const dismissed = new Set();
  let panel = null, key = null, returnFocus = null, saving = false;
  function resume(remember = false) {
    if (remember && key) dismissed.add(key);
    panel?.remove(); panel = null; detector.reset(); view.resumeRendering();
    if (returnFocus?.isConnected) returnFocus.focus();
    returnFocus = null;
  }
  const escape = event => {
    if (panel && event.key === 'Escape') { event.preventDefault(); event.stopImmediatePropagation(); resume(true); }
  };
  document.addEventListener('keydown', escape, true);
  const off = view.onFrameTiming((now, flags) => {
    if (panel || !detector.frame(now, flags)) return;
    const look = migrateLawnLook(getPlan()?.site?.look?.lawn), grass = view.grassStats(), stats = view.stats();
    const costs = rankCosts({ grass, kitchens:view.kitchenStats?.(null,null,{visibleOnly:true}), stats }), lawn = costs.some(cost => cost.id === 'lawn');
    // Geometric buckets remain ten percent apart at every scene size.
    const sceneBucket = stats.triangles > 0 ? Math.round(Math.log(stats.triangles) / Math.log(1.1)) : 0;
    key = lawn ? `lawn:${lawnCostKey(look, view.tier)}`
      : `scene:${view.tier}:${sceneBucket}`;
    if (dismissed.has(key)) { detector.reset(); return; }
    const density = lawn ? estimateLawnDensity({ frameMs: detector.frameMs, lawnTriangles: grass.triangles,
      totalTriangles: stats.triangles, density: lawnDensity(look) }) : null;
    panel = document.createElement('section'); panel.className = 'editor-page editor-slow-frame';
    panel.setAttribute('aria-label', 'Drawing paused');
    const text = document.createElement('p'); text.setAttribute('role', 'status');
    text.textContent = 'The picture dropped under 10 frames a second, so drawing is paused.';
    const list = document.createElement('ul'), actions = document.createElement('div'); actions.className = 'editor-actions';
    for (const cost of costs) {
      const row = document.createElement('li'); row.textContent = `${cost.label}: ${cost.detail}`; list.append(row);
    }
    const error = document.createElement('p'); error.setAttribute('role', 'status');
    const button = (label, action) => {
      const node = document.createElement('button'); node.type = 'button'; node.textContent = label;
      node.addEventListener('click', action); actions.append(node); return node;
    };
    if (canEdit() && density !== null) button(`Lower lawn density to ${density}`, async event => {
      if (saving || !canEdit()) return;
      const control = event.currentTarget;
      saving = true; control.disabled = true;
      try {
        await op({ op: 'set_yard_look', part: 'lawn', values: { blades_per_sqft: density } });
        resume();
      } catch (failure) { if (panel) error.textContent = failure.message || 'Could not lower lawn density.'; }
      finally { saving = false; control.disabled = false; }
    });
    const resumeButton = button('Resume', () => resume(true));
    if (canEdit() && lawn) button('Open lawn card', () => { resume(true); openLawnCard(); });
    panel.append(text, list, actions, error);
    for (const name of ['pointerdown', 'pointerup', 'click']) panel.addEventListener(name, event => event.stopPropagation());
    returnFocus = document.activeElement; host.append(panel); view.pauseRendering(); resumeButton.focus();
  });
  const dispose = () => { off(); document.removeEventListener('keydown', escape, true); resume(); };
  signal?.addEventListener('abort', dispose, { once: true });
  return { dispose };
}
