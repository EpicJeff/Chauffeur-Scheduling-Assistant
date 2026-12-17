// Built-in run part builders; called from kitchen_run_geometry.js in wall-local feet.
import { elementSpec, upperBottom, runUpperCuts, SIZES, HOOK_RAIL_BAND_IN } from './kitchen_runs.js';

const EPS = 1e-6, I = 1 / 12, T = .75 * I, TOP_THK = 1.5 * I;

function elementDepthIn(p, ordered, k) {
  const s = elementSpec(p, ordered[k].e);
  if (s.depth_in != null) return s.depth_in;
  let left = 0, right = 0;
  for (let j = k - 1; j >= 0; j--) {
    const d = elementSpec(p, ordered[j].e).depth_in;
    if (d != null) { left = d; break; }
  }
  for (let j = k + 1; j < ordered.length; j++) {
    const d = elementSpec(p, ordered[j].e).depth_in;
    if (d != null) { right = d; break; }
  }
  return Math.max(left, right) || 15;
}

export function buildBuiltInParts(ctx, { building, run, p, f, top, high, frame, container, seed, bakePrefix }) {
  const { THREE, box, route, front, doors, bakeMatrix, buildApplianceModel } = ctx;
  if (f.width_ft <= EPS || top <= EPS) return;

  const toe = p.style.toe_kick ? SIZES.toe_kick_height_in * I : 0;
  const toeRecess = SIZES.toe_kick_depth_in * I;
  const crownH = p.style.crown ? SIZES.crown_in * I : 0;
  const colTop = Math.max(0, top - crownH);
  const ff = !!p.style.face_frame;
  const railH = ff ? 1.5 * I : 0;

  const ordered = f.elements
    .map(s => ({ s, e: p.elements[s.index] }))
    .filter(({ s }) => s.hi_ft - s.lo_ft > EPS)
    .sort((a, b) => a.s.lo_ft - b.s.lo_ft);
  if (!ordered.length) return;

  const stileWidths = (k, a, b, cutLeft = false, cutRight = false) => {
    if (!ff) return [0, 0];
    const w = b - a;
    const hasLeft = !cutLeft && k > 0 && ordered[k - 1].e.type !== 'hook_rail'
      && Math.abs(ordered[k - 1].s.hi_ft - ordered[k].s.lo_ft) < 1e-4;
    const hasRight = !cutRight && k + 1 < ordered.length && ordered[k + 1].e.type !== 'hook_rail'
      && Math.abs(ordered[k + 1].s.lo_ft - ordered[k].s.hi_ft) < 1e-4;
    let ls = hasLeft ? .75 * I : 1.5 * I;
    let rs = hasRight ? .75 * I : 1.5 * I;
    if (ls + rs > w * .45) {
      const scale = (w * .45) / (ls + rs);
      ls *= scale; rs *= scale;
    }
    return [ls, rs];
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

  const topRail = (a, b, d) => {
    if (!ff || colTop <= railH + EPS) return;
    box('doors', a, b, colTop - railH, colTop, d - T, d);
  };

  const multiDoors = (a, b, y0, y1, z, upper = false, style = p.style.door) => {
    if (b <= a + EPS || y1 <= y0 + EPS) return;
    const n = Math.max(1, Math.ceil((b - a) / (21 * I) - EPS));
    for (let j = 0; j < n; j++) {
      front(a + (b - a) * j / n, a + (b - a) * (j + 1) / n, y0, y1, z, false, upper, style, j % 2 === 0 ? 1 : -1);
    }
  };

  const hookRail = (ra, rb, zBase, minY = 0, maxY = top, centerIn = (HOOK_RAIL_BAND_IN[0] + HOOK_RAIL_BAND_IN[1]) / 2) => {
    if (rb <= ra + EPS) return;
    const half = (HOOK_RAIL_BAND_IN[1] - HOOK_RAIL_BAND_IN[0]) / 2;
    let y1 = Math.min(maxY, (centerIn + half) * I);
    let y0 = Math.max(minY, y1 - (HOOK_RAIL_BAND_IN[1] - HOOK_RAIL_BAND_IN[0]) * I);
    if (y1 <= y0 + EPS) return;
    const zFront = zBase + 1 * I;
    box('box', ra, rb, y0, y1, zBase, zFront);
    if (!high) return;
    const span = rb - ra, step = 8 * I;
    const count = span < 4 * I ? 1 : Math.max(1, Math.floor((span - 4 * I) / step + EPS) + 1);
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
    const d = elementDepthIn(p, ordered, k) * I;
    const specE = elementSpec(p, e);
    const [ls, rs] = stileWidths(k, a, b);
    const ia = a + ls, ib = b - rs;

    if (e.type === 'hook_rail') {
      hookRail(a, b, 0, 0, top);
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
      box('box', a, b, 0, toe, 0, Math.max(T, d - toeRecess));
      box('box', a, b, toe, colTop, 0, d - T);
      frameStiles(a, b, ls, rs, toe, hTop, d);
      topRail(a, b, d);
      if (hTop - toe > 48 * I) {
        const mid = Math.min(hTop - 18 * I, Math.max(toe + 18 * I, 36 * I));
        multiDoors(ia, ib, toe, mid, d, false);
        multiDoors(ia, ib, mid, hTop, d, true);
      } else {
        multiDoors(ia, ib, toe, hTop, d, false);
      }
      builtInCrown(a, b, d);
      continue;
    }

    if (e.type === 'bookcase') {
      const hTop = colTop - railH, bd = d - (ff ? T : 0);
      box('box', a, b, 0, toe, 0, Math.max(T, d - toeRecess));
      box('box', a, b, toe, toe + T, 0, bd);
      box('box', a, b, colTop - T, colTop, 0, bd);
      box('box', a, a + T, toe, colTop, 0, bd);
      box('box', b - T, b, toe, colTop, 0, bd);
      box('back', a + T, b - T, toe + T, colTop - T, 0, T);
      for (let y = toe + 12 * I; y + T < hTop - 4 * I; y += 12 * I) {
        box('box', a + T, b - T, y, y + T, T, bd);
      }
      frameStiles(a, b, ls, rs, toe, hTop, d);
      topRail(a, b, d);
      builtInCrown(a, b, d);
      continue;
    }

    if (e.type === 'cabinet') {
      const lt = Math.min(top, specE.top_in * I), boxTop = Math.max(toe, lt - TOP_THK);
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
      box('box', a, b, 0, toe, 0, Math.max(T, d - toeRecess));
      box('box', a, b, toe, toe + T, 0, bd);
      box('box', a, a + T, toe, boxTop, 0, bd);
      box('box', b - T, b, toe, boxTop, 0, bd);
      box('back', a + T, b - T, toe + T, boxTop, 0, T);
      for (let y = toe + 12 * I; y + T < boxTop - 4 * I; y += 12 * I) {
        box('box', a + T, b - T, y, y + T, T, bd);
      }
      frameStiles(a, b, ls, rs, toe, boxTop, d);
      box('top', a, b, boxTop, lt, 0, d);
      continue;
    }

    if (e.type === 'desk') {
      const lt = Math.min(top, specE.top_in * I), boxTop = Math.max(toe, lt - TOP_THK);
      const apronBot = Math.max(toe, boxTop - 5 * I);
      box('box', a, a + T, 0, boxTop, 0, d - T);
      box('box', b - T, b, 0, boxTop, 0, d - T);
      box('box', a + T, b - T, apronBot, boxTop, 0, d - T);
      box('back', a + T, b - T, toe, apronBot, 0, T);
      frameStiles(a, b, ls, rs, 0, boxTop, d);
      front(ia, ib, apronBot, boxTop, d, true);
      box('top', a, b, boxTop, lt, 0, d);
      continue;
    }

    if (e.type === 'seat') {
      const lt = Math.min(top, specE.top_in * I), boxTop = Math.max(toe, lt - TOP_THK);
      box('seat', a, b, boxTop, lt, 0, d);
      if (e.variant === 'open') {
        const legW = Math.min(1.5 * I, w / 6);
        box('box', a, a + legW, 0, boxTop, 0, d - T);
        box('box', b - legW, b, 0, boxTop, 0, d - T);
        box('box', a + legW, b - legW, Math.max(0, boxTop - 3 * I), boxTop, d - 1.5 * I, d - T);
        box('back', a + legW, b - legW, Math.max(0, boxTop - 3 * I), boxTop, 0, T);
        frameStiles(a, b, ls, rs, 0, boxTop, d);
      } else if (e.variant === 'cubbies') {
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
        frameStiles(a, b, ls, rs, toe, boxTop, d);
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
      continue;
    }

    if (e.type === 'media') {
      const lt = Math.min(top, specE.top_in * I), boxTop = Math.max(toe, lt - TOP_THK);
      box('box', a, b, 0, toe, 0, Math.max(T, d - toeRecess));
      box('top', a, b, boxTop, lt, 0, d);
      frameStiles(a, b, ls, rs, toe, boxTop, d);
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
      } else {
        box('box', a, b, toe, boxTop, 0, d - T);
        multiDoors(ia, ib, toe, boxTop, d, false);
      }
      continue;
    }

    if (e.type === 'laundry') {
      const stacked = e.variant === 'stacked';
      const lt = Math.min(top, specE.top_in * I);
      const bayH = stacked ? lt : Math.max(0, lt - TOP_THK);
      const bayA = stacked ? a : a + T, bayB = stacked ? b : b - T;
      if (!stacked) {
        box('box', a, a + T, 0, bayH, 0, d - T);
        box('box', b - T, b, 0, bayH, 0, d - T);
        box('top', a, b, bayH, lt, 0, d);
      }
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
      } else {
        const midX = (bayA + bayB) / 2;
        frontLoader(bayA + .5 * I, midX - .5 * I, 0, bayH - .5 * I, d);
        frontLoader(midX + .5 * I, bayB - .5 * I, 0, bayH - .5 * I, d);
      }
    }
  }

  for (const cut of runUpperCuts(building, run)) {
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

    // Closed uppers over a seat get a nook back panel filling the 18 in gap.
    if (e.type === 'seat' && ['cabinet', 'glass', 'stacked'].includes(type)) {
      const gapTop = Math.min(uBot, top);
      if (gapTop > lowerTop + EPS) box('back', a, b, lowerTop, gapTop, 0, T);
    }

    if (type === 'hooks') {
      const hTop = Math.min(top, 72 * I);
      if (hTop <= uBot + EPS) continue;
      box('back', a, b, uBot, hTop, 0, T);
      hookRail(a, b, T, uBot, hTop);
      continue;
    }

    const ud = (type === 'lockers' ? 15 : 12) * I;
    const cutLeft = Math.abs(a - s.lo_ft) > 1e-4;
    const cutRight = Math.abs(b - s.hi_ft) > 1e-4;
    const [ls, rs] = stileWidths(k, a, b, cutLeft, cutRight);
    const ua = a + ls, ub2 = b - rs;
    const uTop = colTop - railH;
    if (colTop <= uBot + 2 * T) continue;

    if (type === 'cabinet' || type === 'glass') {
      const bd = ud - T;
      box('box', a, b, uBot, uBot + T, 0, bd);
      box('box', a, b, colTop - T, colTop, 0, bd);
      box('box', a, a + T, uBot, colTop, 0, bd);
      box('box', b - T, b, uBot, colTop, 0, bd);
      box('back', a + T, b - T, uBot + T, colTop - T, 0, T);
      if (type === 'glass') {
        for (let y = uBot + 12 * I; y + T < uTop - 4 * I; y += 12 * I) {
          box('box', a + T, b - T, y, y + T, T, bd);
        }
      }
      frameStiles(a, b, ls, rs, uBot, uTop, ud);
      topRail(a, b, ud);
      multiDoors(ua, ub2, uBot, uTop, ud, true, type === 'glass' ? 'glass' : p.style.door);
      builtInCrown(a, b, ud);
      continue;
    }

    if (type === 'stacked') {
      const availH = uTop - uBot;
      if (availH <= 4 * T) continue;
      const topTierH = Math.min(18 * I, availH / 3);
      const splitY = uTop - topTierH;
      const bd = ud - T;
      box('box', a, b, uBot, uBot + T, 0, bd);
      box('box', a, b, splitY - T / 2, splitY + T / 2, 0, bd);
      box('box', a, b, colTop - T, colTop, 0, bd);
      box('box', a, a + T, uBot, colTop, 0, bd);
      box('box', b - T, b, uBot, colTop, 0, bd);
      box('back', a + T, b - T, uBot + T, colTop - T, 0, T);
      frameStiles(a, b, ls, rs, uBot, uTop, ud);
      topRail(a, b, ud);
      multiDoors(ua, ub2, uBot, splitY, ud, true, p.style.door);
      multiDoors(ua, ub2, splitY, uTop, ud, true, p.style.door);
      builtInCrown(a, b, ud);
      continue;
    }

    if (type === 'shelf') {
      const bd = ud - (ff ? T : 0);
      box('box', a, a + T, uBot, colTop, 0, bd);
      box('box', b - T, b, uBot, colTop, 0, bd);
      box('box', a, b, colTop - T, colTop, 0, bd);
      box('back', a + T, b - T, uBot, colTop - T, 0, T);
      for (let y = uBot + 12 * I; y + T < uTop - 4 * I; y += 12 * I) {
        box('box', a + T, b - T, y, y + T, T, bd);
      }
      frameStiles(a, b, ls, rs, uBot, uTop, ud);
      topRail(a, b, ud);
      builtInCrown(a, b, ud);
      continue;
    }

    if (type === 'panel') {
      const bd = ud - (ff ? T : 0);
      box('box', a, a + T, uBot, colTop, 0, bd);
      box('box', b - T, b, uBot, colTop, 0, bd);
      box('box', a, b, colTop - T, colTop, 0, bd);
      box('back', a + T, b - T, uBot, colTop - T, 0, T);
      if (high && b - a > 8 * I && uTop - uBot > 8 * I) {
        const bw = 2 * I;
        box('back', a + T, a + T + bw, uBot, colTop - T, T, T + .25 * I);
        box('back', b - T - bw, b - T, uBot, colTop - T, T, T + .25 * I);
        box('back', a + T + bw, b - T - bw, uBot, uBot + bw, T, T + .25 * I);
        box('back', a + T + bw, b - T - bw, colTop - T - bw, colTop - T, T, T + .25 * I);
      }
      frameStiles(a, b, ls, rs, uBot, uTop, ud);
      topRail(a, b, ud);
      builtInCrown(a, b, ud);
      continue;
    }

    if (type === 'cubbies') {
      const bd = ud - (ff ? T : 0);
      box('box', a, b, uBot, uBot + T, 0, bd);
      box('box', a, b, colTop - T, colTop, 0, bd);
      box('box', a, a + T, uBot, colTop, 0, bd);
      box('box', b - T, b, uBot, colTop, 0, bd);
      box('back', a + T, b - T, uBot + T, colTop - T, 0, T);
      const cols = Math.max(1, Math.round((ub2 - ua) / (15 * I)));
      const rows = Math.max(1, Math.round((uTop - uBot) / (15 * I)));
      for (let c = 1; c < cols; c++) {
        const x = ua + (ub2 - ua) * c / cols;
        box('box', x - T / 2, x + T / 2, uBot + T, colTop - T, T, bd);
      }
      for (let r = 1; r < rows; r++) {
        const y = uBot + (uTop - uBot) * r / rows;
        box('box', a + T, b - T, y - T / 2, y + T / 2, T, bd);
      }
      frameStiles(a, b, ls, rs, uBot, uTop, ud);
      topRail(a, b, ud);
      builtInCrown(a, b, ud);
      continue;
    }

    if (type === 'lockers') {
      const bd = ud - (ff ? T : 0);
      box('box', a, a + T, uBot, colTop, 0, bd);
      box('box', b - T, b, uBot, colTop, 0, bd);
      box('box', a, b, colTop - T, colTop, 0, bd);
      box('back', a + T, b - T, uBot, colTop - T, 0, T);
      const cols = Math.max(1, Math.round((ub2 - ua) / (16 * I)));
      const shelfY = uTop - Math.min(14 * I, (uTop - uBot) * .28);
      if (shelfY > uBot + 8 * I) {
        box('box', a + T, b - T, shelfY, shelfY + T, T, bd);
      }
      for (let c = 1; c < cols; c++) {
        const x = ua + (ub2 - ua) * c / cols;
        box('box', x - T / 2, x + T / 2, uBot, colTop - T, T, bd);
      }
      const railMaxY = shelfY > uBot + 8 * I ? shelfY - 1 * I : uTop - 1 * I;
      for (let c = 0; c < cols; c++) {
        const ba = (c === 0 ? a + T : ua + (ub2 - ua) * c / cols + T / 2);
        const bb = (c === cols - 1 ? b - T : ua + (ub2 - ua) * (c + 1) / cols - T / 2);
        hookRail(ba, bb, T, uBot + 1 * I, railMaxY);
      }
      frameStiles(a, b, ls, rs, uBot, uTop, ud);
      topRail(a, b, ud);
      builtInCrown(a, b, ud);
    }
  }
}
