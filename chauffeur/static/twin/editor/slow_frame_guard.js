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

const countLabel = (value, precision = 2) => {
  const n = Number(Number(value || 0).toPrecision(precision));
  const unit = n >= 1e6 ? 1e6 : n >= 1e3 ? 1e3 : 1;
  return `${Number((n / unit).toPrecision(precision))}${unit === 1e6 ? 'M' : unit === 1e3 ? 'k' : ''}`;
};
// Sources qualify by whichever visible cost binds, including Low-tier cards.
export function costShare(cost, stats) {
  return Math.max(0, stats?.triangles > 0 ? (cost?.triangles || 0) / stats.triangles : 0,
    stats?.drawCalls > 0 ? (cost?.draws || 0) / stats.drawCalls : 0);
}
export function estimatePlantFill({frameMs, plantTriangles, totalTriangles = 0, plantDraws = 0, totalDrawCalls = 0, fill, targetMs = 1000 / 30}) {
  if (![frameMs, plantTriangles, totalTriangles, plantDraws, totalDrawCalls, fill, targetMs].every(Number.isFinite)
      || frameMs <= targetMs || targetMs <= 0 || fill <= .1) return null;
  const share = Math.min(1, costShare({triangles:plantTriangles, draws:plantDraws}, {triangles:totalTriangles, drawCalls:totalDrawCalls}));
  if (share < .25) return null;
  const estimate = fill * (targetMs / frameMs - (1 - share)) / share;
  const next = Math.max(.1, Math.round(estimate * 20) / 20);
  return next <= fill * .9 ? next : null;
}

export function lawnSource({grass, stats, look, tier, frameMs}) {
  if (!(grass?.drawnNow > 0)) return null;
  const density = estimateLawnDensity({frameMs, lawnTriangles:grass.triangles, totalTriangles:stats?.triangles, density:lawnDensity(look)});
  return {id:'lawn', label:'Lawn', share:costShare(grass, stats), draws:grass.draws || 0,
    detail:`${countLabel(grass.drawnNow)} blades in view`, key:`lawn:${lawnCostKey(look, tier)}`,
    fixes:[...(density === null ? [] : [{label:`Lower lawn density to ${density}`, op:{op:'set_yard_look', part:'lawn', values:{blades_per_sqft:density}}}]),
      {label:'Open lawn card', select:'lawn'}]};
}
export function kitchenSource({kitchens, stats}) {
  return kitchens?.draws > 0 ? {id:'kitchens', label:'Kitchens and built-ins', share:costShare(kitchens, stats), draws:kitchens.draws,
    detail:`${kitchens.draws} draws, ${countLabel(kitchens.triangles)} triangles`, fixes:[]} : null;
}
export function plantsSource({plants, plantGroups = [], stats, frameMs, tier}) {
  if (!(plants?.draws > 0)) return null;
  const groups = new Map();
  for (const group of plantGroups) {
    if (!(group.draws > 0)) continue;
    const key = group.kind === 'beds' ? `bed:${group.id}` : `look:${group.look || group.id}`;
    if (!groups.has(key)) groups.set(key, {...group, triangles:0, draws:0, reducibleTriangles:0, reducibleDraws:0, select:[]});
    const cost = groups.get(key); cost.triangles += group.triangles; cost.draws += group.draws;
    cost.reducible ||= group.reducible;
    const reducibleTriangles = group.reducibleTriangles ?? (group.reducible ? group.triangles : 0);
    cost.reducibleTriangles += reducibleTriangles;
    // Pinned plants survive fill changes, so only the thinnable fraction counts.
    cost.reducibleDraws += group.draws * (group.triangles > 0 ? reducibleTriangles / group.triangles : group.reducible ? 1 : 0);
    if (!cost.select.some(ref => ref.pieceId === group.id)) cost.select.push({kind:group.kind === 'beds' ? 'beds' : 'planting', pieceId:group.id});
  }
  const ranked = [...groups.values()].sort((a,b) => costShare(b, stats)-costShare(a, stats) || b.triangles-a.triangles || b.draws-a.draws);
  const reducibleShare = g => costShare({triangles:g.reducibleTriangles, draws:g.reducibleDraws}, stats);
  const bed = ranked.filter(g => g.kind === 'beds' && g.reducible).sort((a,b) => reducibleShare(b)-reducibleShare(a))[0];
  const fill = bed ? estimatePlantFill({frameMs, plantTriangles:bed.reducibleTriangles, totalTriangles:stats?.triangles ?? 0,
    plantDraws:bed.reducibleDraws, totalDrawCalls:stats?.drawCalls ?? 0, fill:bed.fill}) : null;
  const fixes = [];
  if (fill !== null) fixes.push({label:`Lower fill on ${bed.label} to ${Math.round(fill*100)}%`, op:{op:'set_bed_plants', list:'beds', id:bed.id, plants:{fill}}});
  for (const group of ranked.slice(0,3)) fixes.push({label:`Select ${group.label}`, select:group.select});
  const authoredTriangles = plantGroups.reduce((n,g) => n+(g.authoredTriangles || 0),0) || plants.triangles;
  const bucket = authoredTriangles > 0 ? Math.round(Math.log(authoredTriangles) / Math.log(1.1)) : 0;
  const drawQualified = stats?.drawCalls > 0 && plants.draws / stats.drawCalls >= .25;
  return {id:'plants', label:'Plants', share:costShare(plants, stats), draws:plants.draws,
    detail:drawQualified ? `${(plants.draws || 0).toLocaleString('en-US')} draws · ${(plants.placed || 0).toLocaleString('en-US')} placed · ${countLabel(plants.triangles, 3)} triangles`
      : `${countLabel(plants.placed)} placed, ${countLabel(plants.drawnNow)} drawn now, ${countLabel(plants.triangles)} triangles, ${plants.draws} draws`,
    key:`plants:${tier}:${plants.placed}:${plants.hand}:${plants.bed}:${bucket}:${JSON.stringify(plantGroups.map(g => [g.id,g.fill,g.placed]).sort((a,b) => String(a[0]).localeCompare(String(b[0]))))}`, fixes};
}
export function sceneSource({stats, tier}) {
  const bucket = stats?.triangles > 0 ? Math.round(Math.log(stats.triangles) / Math.log(1.1)) : 0;
  return {id:'scene', label:'Scene', share:0, draws:stats?.drawCalls || 0,
    detail:`${stats?.drawCalls || 0} draws, ${countLabel(stats?.triangles)} triangles`, key:`scene:${tier}:${bucket}`, fixes:[]};
}
export const costSources = [lawnSource, plantsSource, kitchenSource, sceneSource];
export function rankCosts(builders, context = {}) {
  // Compatibility for existing callers of the original pure cost helper.
  if (!Array.isArray(builders)) return rankCosts(costSources, builders).map(({id,label,detail}) => ({id,label,detail}));
  const costs = builders.map(build => build(context)).filter(Boolean);
  return [...costs.filter(c => c.id !== 'scene' && c.share >= .25)
    .sort((a,b) => b.share-a.share || (b.draws || 0)-(a.draws || 0)), ...costs.filter(c => c.id === 'scene')];
}

// Uses the editor-page and editor-actions vocabulary; placement is scoped to
// the scene, with no backdrop or modal focus trap. Rendering still works on edits.
export function mountSlowFrameGuard({ view, getPlan, op, openLawnCard, select = target => target === 'lawn' && openLawnCard?.(), canEdit, signal, sources = costSources }) {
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
    const costs = rankCosts(sources, {view, plan:getPlan(), grass, plants:view.plantStats?.(), plantGroups:view.plantCostGroups?.(),
      kitchens:view.kitchenStats?.(null,null,{visibleOnly:true}), stats, look, tier:view.tier, frameMs:detector.frameMs});
    key = costs.find(cost => cost.key)?.key;
    if (dismissed.has(key)) { detector.reset(); return; }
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
    const fixes = costs.flatMap(cost => cost.fixes || []);
    for (const fix of fixes.filter(fix => fix.op)) if (canEdit()) button(fix.label, async event => {
      if (saving || !canEdit()) return;
      const control = event.currentTarget;
      saving = true; control.disabled = true;
      try { await op(fix.op); resume(); }
      catch (failure) { if (panel) error.textContent = failure.message || `Could not apply ${fix.label}.`; }
      finally { saving = false; control.disabled = false; }
    });
    const resumeButton = button('Resume', () => resume(true));
    for (const fix of fixes.filter(fix => fix.select)) if (canEdit()) button(fix.label, () => {
      resume(true);
      select(fix.select);
    });
    panel.append(text, list, actions, error);
    for (const name of ['pointerdown', 'pointerup', 'click']) panel.addEventListener(name, event => event.stopPropagation());
    returnFocus = document.activeElement; host.append(panel); view.pauseRendering(); resumeButton.focus();
  });
  const dispose = () => { off(); document.removeEventListener('keydown', escape, true); resume(); };
  signal?.addEventListener('abort', dispose, { once: true });
  return { dispose };
}
