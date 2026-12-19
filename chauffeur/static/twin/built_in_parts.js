// Built-in run part builders; called from kitchen_run_geometry.js in wall-local feet.
import { panelInsets, elementSpec, elementDepthIn, upperDepthIn, upperBottom, runUpperCuts, SIZES, HOOK_RAIL_BAND_IN } from './kitchen_runs.js';

const EPS = 1e-6, I = 1 / 12, T = .75 * I, TOP_THK = 1.5 * I;

// Both kitchen and built-in stacked uppers use this same two-tier division.
export const stackedSplit = (bottom, top) => top - Math.min(18 * I, (top - bottom) / 3);

export function buildBuiltInParts(ctx, { building, run, p, f, top, high, frame, container, seed, bakePrefix }) {
  const { THREE, box, route, front, doors, bakeMatrix, buildApplianceModel } = ctx;
  if (f.width_ft <= EPS || top <= EPS) return;

  const toe = p.style.toe_kick ? SIZES.toe_kick_height_in * I : 0;
  const toeRecess = SIZES.toe_kick_depth_in * I;
  const crownH = p.style.crown ? SIZES.crown_in * I : 0;
  const colTop = Math.max(0, top - crownH);
  const ff = !!p.style.face_frame;
  const railH = ff ? 1.5 * I : 0;
  const isCeiling = typeof run.top !== 'object' || run.top === null;
  const ceilingTopPanel = (a, b, minY, uTopY, bd) => {
    if (!isCeiling) return colTop - T;
    const bot = Math.min(top - 2.25 * I, uTopY);
    if (bot < colTop - T - EPS && bot > minY + T) {
      box('box', a + T, b - T, bot, colTop - T, T, bd);
      return bot;
    }
    return colTop - T;
  };

  const ordered = f.elements
    .map(s => ({ s, e: p.elements[s.index] }))
    .filter(({ s }) => s.hi_ft - s.lo_ft > EPS)
    .sort((a, b) => a.s.lo_ft - b.s.lo_ft);
  if (!ordered.length) return;

  const upperCuts = runUpperCuts(building, run);

  const elementStileSpans = (j, side) => {
    const { s, e } = ordered[j];
    const specE = elementSpec(p, e);
    const d = elementDepthIn(p, e) * I;
    const spans = [];
    if (e.type === 'tall' || e.type === 'bookcase') {
      const hTop = colTop - railH;
      if (hTop > toe + EPS) spans.push({ y0: toe, y1: hTop, d });
    } else if (e.type === 'cabinet' || e.type === 'shelves' || e.type === 'media') {
      const lt = Math.min(top, specE.top_in * I), boxTop = Math.max(toe, lt - TOP_THK);
      if (boxTop > toe + EPS) spans.push({ y0: toe, y1: boxTop, d });
    } else if (e.type === 'desk') {
      const lt = Math.min(top, specE.top_in * I), boxTop = Math.max(toe, lt - TOP_THK);
      if (boxTop > EPS) spans.push({ y0: 0, y1: boxTop, d });
    } else if (e.type === 'seat') {
      const lt = Math.min(top, specE.top_in * I), boxTop = Math.max(toe, lt - TOP_THK);
      const y0 = e.variant === 'open' ? 0 : toe;
      if (boxTop > y0 + EPS) spans.push({ y0, y1: boxTop, d });
    }
    const ut = e.upper.type;
    if (ut !== 'none' && ut !== 'hooks') {
      const uBot = upperBottom(p, e) * I, uTop = colTop - railH;
      const okH = colTop > uBot + 2 * T && (ut !== 'stacked' || uTop - uBot > 4 * T) && uTop > uBot + EPS;
      if (okH) {
        const touches = upperCuts.some(c => c.element === s.index && c.hi_ft - c.lo_ft > EPS && (
          side === 'left' ? Math.abs(c.lo_ft - s.lo_ft) < 1e-4 : Math.abs(c.hi_ft - s.hi_ft) < 1e-4
        ));
        if (touches) spans.push({ y0: uBot, y1: uTop, d: upperDepthIn(e) * I });
      }
    }
    return spans;
  };

  // A joint stile is shared (0.75 in each side) only over height ranges where
  // the touching neighbour draws a stile in the same front plane; elsewhere it
  // is the full 1.5 in, split into frameStiles segments as needed.
  const stileSegments = (k, a, b, y0, y1, d, cutLeft = false, cutRight = false) => {
    if (!ff || y1 <= y0 + EPS) return [];
    const w = b - a;
    const leftSpans = !cutLeft && k > 0 && Math.abs(ordered[k - 1].s.hi_ft - ordered[k].s.lo_ft) < 1e-4
      ? elementStileSpans(k - 1, 'right').filter(sp => Math.abs(sp.d - d) < 1e-4) : [];
    const rightSpans = !cutRight && k + 1 < ordered.length && Math.abs(ordered[k + 1].s.lo_ft - ordered[k].s.hi_ft) < 1e-4
      ? elementStileSpans(k + 1, 'left').filter(sp => Math.abs(sp.d - d) < 1e-4) : [];
    const pts = [y0, y1];
    for (const sp of [...leftSpans, ...rightSpans]) {
      if (sp.y0 > y0 + EPS && sp.y0 < y1 - EPS) pts.push(sp.y0);
      if (sp.y1 > y0 + EPS && sp.y1 < y1 - EPS) pts.push(sp.y1);
    }
    pts.sort((u, v) => u - v);
    const ys = [pts[0]];
    for (let i = 1; i < pts.length; i++) if (pts[i] - ys[ys.length - 1] > EPS) ys.push(pts[i]);
    const segs = [];
    for (let i = 0; i + 1 < ys.length; i++) {
      const sy0 = ys[i], sy1 = ys[i + 1], ym = (sy0 + sy1) / 2;
      const hasLeft = leftSpans.some(sp => ym > sp.y0 + EPS && ym < sp.y1 - EPS);
      const hasRight = rightSpans.some(sp => ym > sp.y0 + EPS && ym < sp.y1 - EPS);
      let ls = hasLeft ? .75 * I : 1.5 * I;
      let rs = hasRight ? .75 * I : 1.5 * I;
      if (ls + rs > w * .45) {
        const scale = (w * .45) / (ls + rs);
        ls *= scale; rs *= scale;
      }
      const prev = segs[segs.length - 1];
      if (prev && Math.abs(prev.ls - ls) < EPS && Math.abs(prev.rs - rs) < EPS) prev.y1 = sy1;
      else segs.push({ y0: sy0, y1: sy1, ls, rs });
    }
    return segs;
  };

  const stileInset = (segs, y0, y1) => {
    let ls = 0, rs = 0;
    for (const sg of segs) {
      if (sg.y1 > y0 + EPS && sg.y0 < y1 - EPS) {
        if (sg.ls > ls) ls = sg.ls;
        if (sg.rs > rs) rs = sg.rs;
      }
    }
    return [ls, rs];
  };

  const tierStileSegments = (segs, tiers) => {
    if (!ff) return [];
    const out = [];
    for (const [y0, y1] of tiers) {
      if (y1 <= y0 + EPS) continue;
      const [ls, rs] = stileInset(segs, y0, y1);
      const prev = out[out.length - 1];
      if (prev && Math.abs(prev.y1 - y0) < EPS && Math.abs(prev.ls - ls) < EPS && Math.abs(prev.rs - rs) < EPS) prev.y1 = y1;
      else out.push({ y0, y1, ls, rs });
    }
    return out;
  };

  // Built-in crown ends cleanly at `top`: scribe crown (no gap) on ceiling-height
  // runs, and matching `runFit`'s ceiling check on fixed-top runs.
  const builtInCrown = (a, b, z) => {
    if (!p.style.crown || b - a <= EPS || top - colTop <= EPS) return;
    box('box', a, b, colTop, top, 0, z);
    if (high) box('box', a, b, Math.max(colTop, top - I), top, z, z + .5 * I);
  };

  const frameStiles = (a, b, ls, rs, y0, y1, d) => {
    if (!ff || y1 <= y0 + EPS) return;
    if (ls > EPS) box('doors', a, a + ls, y0, y1, d - T, d);
    if (rs > EPS) box('doors', b - rs, b, y0, y1, d - T, d);
  };

  const drawFrameStiles = (a, b, segs, d) => {
    for (const sg of segs) frameStiles(a, b, sg.ls, sg.rs, sg.y0, sg.y1, d);
  };

  const topRail = (a, b, d) => {
    if (!ff || colTop <= railH + EPS) return;
    box('doors', a, b, colTop - railH, colTop, d - T, d);
  };

  const multiDoors = (a, b, y0, y1, z, upper = false, style = p.style.door) => {
    const w = b - a;
    if (w <= EPS || y1 <= y0 + EPS) return;
    if (ff && w > 48 * I + EPS) {
      const pairs = Math.max(2, Math.ceil(Math.ceil(w / (21 * I) - EPS) / 2));
      const mw = 1.5 * I;
      const pairW = (w - (pairs - 1) * mw) / pairs;
      if (pairW > 2 * I) {
        for (let q = 0; q < pairs; q++) {
          const pa = a + q * (pairW + mw), pm = pa + pairW / 2, pb = pa + pairW;
          front(pa, pm, y0, y1, z, false, upper, style, 1);
          front(pm, pb, y0, y1, z, false, upper, style, -1);
          if (q + 1 < pairs) box('doors', pb, pb + mw, y0, y1, z - T, z);
        }
        return;
      }
    }
    const n = Math.max(1, Math.ceil(w / (21 * I) - EPS));
    for (let j = 0; j < n; j++) {
      front(a + w * j / n, a + w * (j + 1) / n, y0, y1, z, false, upper, style, j % 2 === 0 ? 1 : -1);
    }
  };

  // Closed uppers and the laundry bridge use the same carcass and door fronts.
  const upperCabinet = (a, b, uBot, ud, ls, rs, glass = false) => {
    const bd = ud - T, uTop = colTop - railH;
    box('box', a, b, uBot, uBot + T, 0, bd);
    box('box', a, b, colTop - T, colTop, 0, bd);
    ceilingTopPanel(a, b, uBot + T, uTop, bd);
    box('box', a, a + T, uBot, colTop, 0, bd);
    box('box', b - T, b, uBot, colTop, 0, bd);
    box('back', a + T, b - T, uBot + T, colTop - T, 0, T);
    if (glass) {
      for (let y = uBot + 12 * I; y + T < uTop - 4 * I; y += 12 * I) {
        box('box', a + T, b - T, y, y + T, T, bd);
      }
    }
    frameStiles(a, b, ls, rs, uBot, uTop, ud);
    topRail(a, b, ud);
    multiDoors(a + ls, b - rs, uBot, uTop, ud, true, glass ? 'glass' : p.style.door);
  };

  const hookRail = (ra, rb, zBase, minY = 0, maxY = top, centerIn = (HOOK_RAIL_BAND_IN[0] + HOOK_RAIL_BAND_IN[1]) / 2, boardDepth = I) => {
    if (rb <= ra + EPS) return;
    const half = (HOOK_RAIL_BAND_IN[1] - HOOK_RAIL_BAND_IN[0]) / 2;
    let y1 = Math.min(maxY, (centerIn + half) * I);
    let y0 = Math.max(minY, y1 - (HOOK_RAIL_BAND_IN[1] - HOOK_RAIL_BAND_IN[0]) * I);
    if (y1 <= y0 + EPS) return;
    const zFront = zBase + boardDepth;
    box('box', ra, rb, y0, y1, zBase, zFront);
    if (!high) return;
    const span = rb - ra, step = 8 * I;
    const count = Math.max(1, Math.floor((span - 6 * I) / step + EPS) + 1);
    const startX = (ra + rb) / 2 - (count - 1) * step / 2;
    const hy = (y0 + y1) / 2;
    for (let j = 0; j < count; j++) {
      const hx = startX + j * step;
      box('hardware', hx - .35 * I, hx + .35 * I, hy - 1 * I, hy + .5 * I, zFront, zFront + .35 * I);
      box('hardware', hx - .25 * I, hx + .25 * I, hy - .5 * I, hy, zFront + .35 * I, zFront + 2 * I);
      box('hardware', hx - .25 * I, hx + .25 * I, hy, hy + .9 * I, zFront + 1.65 * I, zFront + 2 * I);
    }
  };

  const frontLoader = (ma, mb, y0, y1, md) => {
    const mw = mb - ma, mh = y1 - y0;
    if (mw <= 2 * I || mh <= 6 * I) return;
    box('appliance', ma, mb, y0, y1, 0, md - T);
    const ctrlH = Math.min(5 * I, mh * .16);
    box('appliance', ma + .5 * I, mb - .5 * I, y1 - ctrlH, y1 - .4 * I, md - T, md - .15 * I);
    box('dark', ma + 2 * I, mb - 2 * I, y1 - ctrlH + 1 * I, y1 - 1.4 * I, md - .15 * I, md);
    if (high) {
      const cx = (ma + mb) / 2, cy = y1 - ctrlH / 2 - .2 * I;
      box('hardware', cx - .75 * I, cx + .75 * I, cy - .75 * I, cy + .75 * I, md - .15 * I, md + .35 * I);
    }
    const cx = (ma + mb) / 2, cy = y0 + (mh - ctrlH) * .52;
    const r = Math.min(mw * .36, (mh - ctrlH) * .38);
    if (r > I) {
      const segs = high ? 16 : 10;
      const ring = new THREE.CylinderGeometry(r, r, .65 * I, segs);
      ring.rotateX(Math.PI / 2).translate(cx, cy, md - .425 * I);
      route(ring, 'appliance');
      const drum = new THREE.CylinderGeometry(r * .72, r * .72, .15 * I, segs);
      drum.rotateX(Math.PI / 2).translate(cx, cy, md - .075 * I);
      route(drum, 'dark');
    }
  };

  const indexToOrder = new Map(ordered.map((row, k) => [row.s.index, k]));

  for (let k = 0; k < ordered.length; k++) {
    const { s, e } = ordered[k];
    const a = s.lo_ft, b = s.hi_ft, w = b - a;
    const d = elementDepthIn(p, e) * I;
    const specE = elementSpec(p, e);

    if (e.type === 'hook_rail') {
      hookRail(a, b, 0, 0, top, undefined, d);
      continue;
    }

    if (e.type === 'filler') {
      box('box', a, b, 0, toe, 0, Math.max(T, d - toeRecess));
      box('doors', a, b, toe, colTop, d - T, d);
      builtInCrown(a, b, d);
      continue;
    }

    if (e.type === 'tall') {
      const hTop = colTop - railH;
      const segs = stileSegments(k, a, b, toe, hTop, d);
      box('box', a, b, 0, toe, 0, Math.max(T, d - toeRecess));
      box('box', a, b, toe, colTop, 0, d - T);
      topRail(a, b, d);
      if (hTop - toe > 48 * I) {
        const mid = Math.min(hTop - 18 * I, Math.max(toe + 18 * I, 36 * I));
        const [ls0, rs0] = stileInset(segs, toe, mid);
        const [ls1, rs1] = stileInset(segs, mid, hTop);
        drawFrameStiles(a, b, tierStileSegments(segs, [[toe, mid], [mid, hTop]]), d);
        multiDoors(a + ls0, b - rs0, toe, mid, d, false);
        multiDoors(a + ls1, b - rs1, mid, hTop, d, true);
      } else {
        const [ls0, rs0] = stileInset(segs, toe, hTop);
        frameStiles(a, b, ls0, rs0, toe, hTop, d);
        multiDoors(a + ls0, b - rs0, toe, hTop, d, false);
      }
      builtInCrown(a, b, d);
      continue;
    }

    if (e.type === 'bookcase') {
      const hTop = colTop - railH, bd = d - (ff ? T : 0);
      const segs = stileSegments(k, a, b, toe, hTop, d);
      box('box', a, b, 0, toe, 0, Math.max(T, d - toeRecess));
      box('box', a, b, toe, toe + T, 0, bd);
      box('box', a, b, colTop - T, colTop, 0, bd);
      ceilingTopPanel(a, b, toe + T, hTop, bd);
      box('box', a, a + T, toe, colTop, 0, bd);
      box('box', b - T, b, toe, colTop, 0, bd);
      box('back', a + T, b - T, toe + T, colTop - T, 0, T);
      for (let y = toe + 12 * I; y + T < hTop - 4 * I; y += 12 * I) {
        box('box', a + T, b - T, y, y + T, T, bd);
      }
      drawFrameStiles(a, b, segs, d);
      topRail(a, b, d);
      builtInCrown(a, b, d);
      continue;
    }

    if (e.type === 'cabinet') {
      const lt = Math.min(top, specE.top_in * I), boxTop = Math.max(toe, lt - TOP_THK);
      const segs = stileSegments(k, a, b, toe, boxTop, d);
      const [ls, rs] = stileInset(segs, toe, boxTop);
      const ia = a + ls, ib = b - rs;
      box('box', a, b, 0, toe, 0, Math.max(T, d - toeRecess));
      box('box', a, b, toe, boxTop, 0, d - T);
      frameStiles(a, b, ls, rs, toe, boxTop, d);
      if (e.variant === 'drawers') {
        const avail = boxTop - toe;
        const h0 = Math.min(6 * I, avail / 3), hRest = (avail - h0) / 2;
        front(ia, ib, boxTop - h0, boxTop, d, true);
        front(ia, ib, boxTop - h0 - hRest, boxTop - h0, d, true);
        front(ia, ib, toe, toe + hRest, d, true);
      } else {
        multiDoors(ia, ib, toe, boxTop, d, false);
      }
      box('top', a, b, boxTop, lt, 0, d);
      continue;
    }

    if (e.type === 'shelves') {
      const lt = Math.min(top, specE.top_in * I), boxTop = Math.max(toe, lt - TOP_THK);
      const bd = d - (ff ? T : 0);
      const segs = stileSegments(k, a, b, toe, boxTop, d);
      box('box', a, b, 0, toe, 0, Math.max(T, d - toeRecess));
      box('box', a, b, toe, toe + T, 0, bd);
      box('box', a, a + T, toe, boxTop, 0, bd);
      box('box', b - T, b, toe, boxTop, 0, bd);
      box('back', a + T, b - T, toe + T, boxTop, 0, T);
      for (let y = toe + 12 * I; y + T < boxTop - 4 * I; y += 12 * I) {
        box('box', a + T, b - T, y, y + T, T, bd);
      }
      drawFrameStiles(a, b, segs, d);
      box('top', a, b, boxTop, lt, 0, d);
      continue;
    }

    if (e.type === 'desk') {
      const lt = Math.min(top, specE.top_in * I), boxTop = Math.max(toe, lt - TOP_THK);
      const apronBot = Math.max(toe, boxTop - 5 * I);
      const segs = stileSegments(k, a, b, 0, boxTop, d);
      const [ls, rs] = stileInset(segs, apronBot, boxTop);
      box('box', a, a + T, 0, boxTop, 0, d - T);
      box('box', b - T, b, 0, boxTop, 0, d - T);
      box('box', a + T, b - T, apronBot, boxTop, 0, d - T);
      box('back', a + T, b - T, toe, apronBot, 0, T);
      drawFrameStiles(a, b, tierStileSegments(segs, [[0, apronBot], [apronBot, boxTop]]), d);
      front(a + ls, b - rs, apronBot, boxTop, d, true);
      box('top', a, b, boxTop, lt, 0, d);
      continue;
    }

    if (e.type === 'seat') {
      const lt = Math.min(top, specE.top_in * I), boxTop = Math.max(toe, lt - TOP_THK);
      box('seat', a, b, boxTop, lt, 0, d);
      if (e.variant === 'open') {
        const legW = Math.min(1.5 * I, w / 6);
        const segs = stileSegments(k, a, b, 0, boxTop, d);
        box('box', a, a + legW, 0, boxTop, 0, d - T);
        box('box', b - legW, b, 0, boxTop, 0, d - T);
        box('box', a + legW, b - legW, Math.max(0, boxTop - 3 * I), boxTop, d - 1.5 * I, d - T);
        box('back', a + legW, b - legW, Math.max(0, boxTop - 3 * I), boxTop, 0, T);
        drawFrameStiles(a, b, segs, d);
      } else {
        const segs = stileSegments(k, a, b, toe, boxTop, d);
        const [ls, rs] = stileInset(segs, toe, boxTop);
        const ia = a + ls, ib = b - rs;
        if (e.variant === 'cubbies') {
          const bd = d - (ff ? T : 0);
          box('box', a, b, 0, toe, 0, Math.max(T, d - toeRecess));
          box('box', a, b, toe, toe + T, 0, bd);
          box('box', a, a + T, toe, boxTop, 0, bd);
          box('box', b - T, b, toe, boxTop, 0, bd);
          box('back', a + T, b - T, toe + T, boxTop, 0, T);
          const cols = Math.max(1, Math.round((ib - ia) / (16 * I)));
          for (let c = 1; c < cols; c++) {
            const x = ia + (ib - ia) * c / cols;
            box('box', x - T / 2, x + T / 2, toe + T, boxTop, T, bd);
          }
          drawFrameStiles(a, b, segs, d);
        } else if (e.variant === 'drawers') {
          box('box', a, b, 0, toe, 0, Math.max(T, d - toeRecess));
          box('box', a, b, toe, boxTop, 0, d - T);
          frameStiles(a, b, ls, rs, toe, boxTop, d);
          const cols = Math.max(1, Math.round((ib - ia) / (24 * I)));
          for (let c = 0; c < cols; c++) {
            front(ia + (ib - ia) * c / cols, ia + (ib - ia) * (c + 1) / cols, toe, boxTop, d, true);
          }
        } else {
          // doors
          box('box', a, b, 0, toe, 0, Math.max(T, d - toeRecess));
          box('box', a, b, toe, boxTop, 0, d - T);
          frameStiles(a, b, ls, rs, toe, boxTop, d);
          multiDoors(ia, ib, toe, boxTop, d, false);
        }
      }
      continue;
    }

    if (e.type === 'media') {
      const lt = Math.min(top, specE.top_in * I), boxTop = Math.max(toe, lt - TOP_THK);
      const segs = stileSegments(k, a, b, toe, boxTop, d);
      const [ls, rs] = stileInset(segs, toe, boxTop);
      const ia = a + ls, ib = b - rs;
      box('box', a, b, 0, toe, 0, Math.max(T, d - toeRecess));
      box('top', a, b, boxTop, lt, 0, d);
      if (e.variant === 'open') {
        const bd = d - (ff ? T : 0);
        box('box', a, b, toe, toe + T, 0, bd);
        box('box', a, a + T, toe, boxTop, 0, bd);
        box('box', b - T, b, toe, boxTop, 0, bd);
        box('back', a + T, b - T, toe + T, boxTop, 0, T);
        const midY = (toe + boxTop) / 2;
        box('box', a + T, b - T, midY - T / 2, midY + T / 2, T, bd);
        if (ib - ia > 36 * I) {
          const midX = (ia + ib) / 2;
          box('box', midX - T / 2, midX + T / 2, toe + T, boxTop, T, bd);
        }
        drawFrameStiles(a, b, segs, d);
      } else {
        box('box', a, b, toe, boxTop, 0, d - T);
        frameStiles(a, b, ls, rs, toe, boxTop, d);
        multiDoors(ia, ib, toe, boxTop, d, false);
      }
      continue;
    }

    if (e.type === 'laundry') {
      const stacked = e.variant === 'stacked', single = e.variant === 'single';
      const lt = Math.min(top, specE.top_in * I);
      const bayH = stacked ? lt : Math.max(0, lt - TOP_THK);
      const [left,right]=panelInsets(e),bayA=a+left,bayB=b-right,panelH=stacked?colTop:bayH;
      if(left)box('doors',a,a+left,0,panelH,0,d);
      if(right)box('doors',b-right,b,0,panelH,0,d);
      if(stacked){
        const uBot=lt+I,uTop=colTop-railH;
        const bridge=colTop>uBot+2*T&&uTop>uBot+EPS;
        if(bridge){
          const segs=stileSegments(k,bayA,bayB,uBot,uTop,d,true,true),[ls,rs]=stileInset(segs,uBot,uTop);
          upperCabinet(bayA,bayB,uBot,d,ls,rs);
        }
        if(bridge||left&&right)builtInCrown(a,b,d);
      }
      if(!stacked)box('top',a,b,bayH,lt,0,d);
      if (e.model && buildApplianceModel) {
        const inward = new THREE.Vector3(f.inward[0], 0, -f.inward[1]), up = new THREE.Vector3(0, 1, 0);
        const matrix = new THREE.Matrix4().makeBasis(new THREE.Vector3().crossVectors(up, inward), up, inward);
        const center = new THREE.Vector3((bayA + bayB) / 2, 0, 0).applyMatrix4(frame);
        matrix.setPosition(center);
        buildApplianceModel({
          element: e, index: s.index, run, frame: f,
          width: Math.max(EPS, bayB - bayA), height: bayH, depth: d,
          matrix, group: container, seed, bakePrefix,
          routeGeometry: (g, emit) => { bakeMatrix(g, frame.clone().invert()); route(g, 'appliance', emit); },
        });
      } else if (stacked) {
        const midY = bayH / 2;
        frontLoader(bayA + .5 * I, bayB - .5 * I, 0, midY - .25 * I, d);
        frontLoader(bayA + .5 * I, bayB - .5 * I, midY + .25 * I, bayH, d);
      } else if (single) {
        frontLoader(bayA + .5 * I, bayB - .5 * I, 0, bayH - .5 * I, d);
      } else {
        const midX = (bayA + bayB) / 2;
        frontLoader(bayA + .5 * I, midX - .5 * I, 0, bayH - .5 * I, d);
        frontLoader(midX + .5 * I, bayB - .5 * I, 0, bayH - .5 * I, d);
      }
    }
  }

  for (const cut of upperCuts) {
    const k = indexToOrder.get(cut.element);
    if (k == null) continue;
    const { s, e } = ordered[k];
    const type = e.upper.type;
    if (type === 'none') continue;
    const a = cut.lo_ft, b = cut.hi_ft;
    if (b - a <= EPS) continue;

    const specE = elementSpec(p, e);
    const lowerTop = Math.min(top, (specE.top_in || 0) * I);
    const uBot = upperBottom(p, e) * I;

    // Closed uppers over a seat or under-counter laundry get a back panel filling the 18 in gap.
    if ((e.type === 'seat' || (e.type === 'laundry' && e.variant !== 'stacked')) && ['cabinet', 'glass', 'stacked'].includes(type)) {
      const gapTop = Math.min(uBot, top);
      if (gapTop > lowerTop + EPS) box('back', a, b, lowerTop, gapTop, 0, T);
    }

    if (type === 'hooks') {
      const hTop = Math.min(top, 72 * I);
      if (hTop <= uBot + EPS) continue;
      box('back', a, b, uBot, hTop, 0, T);
      hookRail(a, b, e.upper.depth_in!=null?upperDepthIn(e)*I-I:T, uBot, hTop);
      continue;
    }

    const ud = upperDepthIn(e) * I;
    const cutLeft = Math.abs(a - s.lo_ft) > 1e-4;
    const cutRight = Math.abs(b - s.hi_ft) > 1e-4;
    const uTop = colTop - railH;
    if (colTop <= uBot + 2 * T) continue;
    const segs = stileSegments(k, a, b, uBot, uTop, ud, cutLeft, cutRight);
    const [ls, rs] = stileInset(segs, uBot, uTop);
    const ua = a + ls, ub2 = b - rs;

    if (type === 'cabinet' || type === 'glass') {
      upperCabinet(a, b, uBot, ud, ls, rs, type === 'glass');
      builtInCrown(a, b, ud);
      continue;
    }

    if (type === 'stacked') {
      const availH = uTop - uBot;
      if (availH <= 4 * T) continue;
      const splitY = stackedSplit(uBot, uTop),solidStyle=p.style.door==='glass'?'shaker':p.style.door;
      const glassChoice=e.upper.glass??(p.style.door==='glass'?'both':'solid');
      const bd = ud - T;
      box('box', a, b, uBot, uBot + T, 0, bd);
      box('box', a, b, splitY - T / 2, splitY + T / 2, 0, bd);
      box('box', a, b, colTop - T, colTop, 0, bd);
      ceilingTopPanel(a, b, splitY + T / 2, uTop, bd);
      box('box', a, a + T, uBot, colTop, 0, bd);
      box('box', b - T, b, uBot, colTop, 0, bd);
      box('back', a + T, b - T, uBot + T, colTop - T, 0, T);
      drawFrameStiles(a, b, tierStileSegments(segs, [[uBot, splitY], [splitY, uTop]]), ud);
      topRail(a, b, ud);
      const [ls0, rs0] = stileInset(segs, uBot, splitY);
      const [ls1, rs1] = stileInset(segs, splitY, uTop);
      multiDoors(a + ls0, b - rs0, uBot, splitY, ud, true, ['lower','both'].includes(glassChoice)?'stacked-glass':solidStyle);
      multiDoors(a + ls1, b - rs1, splitY, uTop, ud, true, ['top','both'].includes(glassChoice)?'stacked-glass':solidStyle);
      builtInCrown(a, b, ud);
      continue;
    }

    if (type === 'shelf') {
      const bd = ud - (ff ? T : 0);
      box('box', a, a + T, uBot, colTop, 0, bd);
      box('box', b - T, b, uBot, colTop, 0, bd);
      box('box', a, b, colTop - T, colTop, 0, bd);
      ceilingTopPanel(a, b, uBot, uTop, bd);
      box('back', a + T, b - T, uBot, colTop - T, 0, T);
      for (let y = uBot + 12 * I; y + T < uTop - 4 * I; y += 12 * I) {
        box('box', a + T, b - T, y, y + T, T, bd);
      }
      drawFrameStiles(a, b, segs, ud);
      topRail(a, b, ud);
      builtInCrown(a, b, ud);
      continue;
    }

    if (type === 'panel') {
      const bd = ud - (ff ? T : 0);
      box('box', a, a + T, uBot, colTop, 0, bd);
      box('box', b - T, b, uBot, colTop, 0, bd);
      box('box', a, b, colTop - T, colTop, 0, bd);
      const capY = ceilingTopPanel(a, b, uBot, uTop, bd);
      box('back', a + T, b - T, uBot, colTop - T, 0, T);
      if (high && b - a > 8 * I && capY - uBot > 8 * I) {
        const bw = 2 * I;
        box('back', a + T, a + T + bw, uBot, capY, T, T + .25 * I);
        box('back', b - T - bw, b - T, uBot, capY, T, T + .25 * I);
        box('back', a + T + bw, b - T - bw, uBot, uBot + bw, T, T + .25 * I);
        box('back', a + T + bw, b - T - bw, capY - bw, capY, T, T + .25 * I);
      }
      drawFrameStiles(a, b, segs, ud);
      topRail(a, b, ud);
      builtInCrown(a, b, ud);
      continue;
    }

    if (type === 'cubbies') {
      const bd = ud - (ff ? T : 0);
      box('box', a, b, uBot, uBot + T, 0, bd);
      box('box', a, b, colTop - T, colTop, 0, bd);
      const capY = ceilingTopPanel(a, b, uBot + T, uTop, bd);
      box('box', a, a + T, uBot, colTop, 0, bd);
      box('box', b - T, b, uBot, colTop, 0, bd);
      box('back', a + T, b - T, uBot + T, colTop - T, 0, T);
      const cols = Math.max(1, Math.round((ub2 - ua) / (15 * I)));
      const rows = Math.max(1, Math.round((uTop - uBot) / (15 * I)));
      for (let c = 1; c < cols; c++) {
        const x = ua + (ub2 - ua) * c / cols;
        box('box', x - T / 2, x + T / 2, uBot + T, capY, T, bd);
      }
      for (let r = 1; r < rows; r++) {
        const y = uBot + (uTop - uBot) * r / rows;
        box('box', a + T, b - T, y - T / 2, y + T / 2, T, bd);
      }
      drawFrameStiles(a, b, segs, ud);
      topRail(a, b, ud);
      builtInCrown(a, b, ud);
      continue;
    }

    if (type === 'lockers') {
      const bd = ud - (ff ? T : 0);
      box('box', a, a + T, uBot, colTop, 0, bd);
      box('box', b - T, b, uBot, colTop, 0, bd);
      box('box', a, b, colTop - T, colTop, 0, bd);
      const capY = ceilingTopPanel(a, b, uBot, uTop, bd);
      box('back', a + T, b - T, uBot, colTop - T, 0, T);
      const cols = Math.max(1, Math.round((ub2 - ua) / (16 * I)));
      const shelfY = uTop - Math.min(14 * I, (uTop - uBot) * .28);
      if (shelfY > uBot + 8 * I) {
        box('box', a + T, b - T, shelfY, shelfY + T, T, bd);
      }
      for (let c = 1; c < cols; c++) {
        const x = ua + (ub2 - ua) * c / cols;
        box('box', x - T / 2, x + T / 2, uBot, capY, T, bd);
      }
      const railMaxY = shelfY > uBot + 8 * I ? shelfY - 1 * I : uTop - 1 * I;
      for (let c = 0; c < cols; c++) {
        const ba = (c === 0 ? a + T : ua + (ub2 - ua) * c / cols + T / 2);
        const bb = (c === cols - 1 ? b - T : ua + (ub2 - ua) * (c + 1) / cols - T / 2);
        hookRail(ba, bb, T, uBot + 1 * I, railMaxY);
      }
      drawFrameStiles(a, b, segs, ud);
      topRail(a, b, ud);
      builtInCrown(a, b, ud);
    }
  }
}
