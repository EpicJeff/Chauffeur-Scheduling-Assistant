// Porch-only obstacle setup. The body and bake freshness key share these gaps,
// measured in feet from each side face within the actual projection's band.
import { PORCH_FIREPLACE } from './porch_fireplaces.js';
import { PORCH_SIDES, porchSides, sideRuns } from './porch_sides.js';
import { fireplaceEnds } from './fireplace_body.js';
import { isHouseSide } from './porch_stairs.js';

const EPS = 1e-7;

export function porchFireplaceObstacles(building, room, porch, frame, parsed) {
  const result = { mantel: [], hearth: [] };
  if(parsed.mantel?.style==='full')result.legs=[];
  const xAxis = [-frame.inward[1], frame.inward[0]];
  const local = p => {
    const dx = p[0] - frame.face[0], dy = p[1] - frame.face[1];
    return [dx * xAxis[0] + dy * xAxis[1], dx * frame.inward[0] + dy * frame.inward[1]];
  };
  // Clip a polygon or line to the front projection's depth interval before
  // measuring x: a post behind the mantel must not shorten its ends.
  const inBand = (points, depth) => {
    let poly = points.map(local);
    for (const [sign, bound] of [[-1, 0], [1, depth]]) {
      const out = [];
      let prev = poly.at(-1);
      for (const cur of poly) {
        const a = sign * prev[1] - bound, b = sign * cur[1] - bound;
        if ((a <= EPS) !== (b <= EPS)) {
          const t = a / (a - b);
          out.push(prev.map((v, i) => v + (cur[i] - v) * t));
        }
        if (b <= EPS) out.push(cur);
        prev = cur;
      }
      poly = out;
      if (!poly.length) break;
    }
    // Touching either depth boundary from outside is not penetration. Keep
    // lines within the band: they represent adjacent porch/house boundaries.
    const zs = poly.map(p => p[1]);
    return Math.max(...zs) > EPS && Math.min(...zs) < depth - EPS ? poly : [];
  };
  const add = (bucket, points, halfW, depth) => {
    const poly = inBand(points, depth);
    if (!poly.length) return;
    const lo = Math.min(...poly.map(p => p[0])), hi = Math.max(...poly.map(p => p[0]));
    // A solid straddling a side leaves zero room for an overhang there.
    if (lo <= -halfW + EPS) bucket.push({ side: 'left', gap: -halfW - hi });
    if (hi >= halfW - EPS) bucket.push({ side: 'right', gap: lo - halfW });
  };
  const sides = porchSides(porch);
  const runs = sides.type === 'open' ? [] : sideRuns(building, room, porch);
  // Projection and knee-wall heights are relative to the same porch floor.
  // Using both ends of each band distinguishes the low mantel/raised hearth
  // from projections wholly above or below the deeper knee wall.
  for (const [slot, config, halfW, depth, [bottom, top]] of [
    ['mantel', parsed.mantel, frame.length / 2, (parsed.mantel?.depth_in || 0) / 12,
      [((parsed.mantel?.height_in || 0) - (parsed.mantel?.thick_in || 0)) / 12,
        (parsed.mantel?.height_in || 0) / 12]],
    ...(parsed.mantel?.style==='full' ? [['legs', parsed.mantel, frame.length / 2, 2/12,
      // A hearth clipped by a low rail/knee wall leaves the leg on the floor.
      [0,
        (parsed.mantel.height_in-parsed.mantel.thick_in)/12]]] : []),
    ['hearth', parsed.hearth, frame.firebox.width_ft / 2, (parsed.hearth?.depth_in || 0) / 12,
      [0, Math.max(1.5, parsed.hearth?.raise_in || 0) / 12]],
  ]) {
    if (!config) continue;
    const bucket = result[slot];
    for (const post of porch.columns || []) {
      if (post.state === 'ghost' || !post.at || !(post.size > 0)) continue;
      const h = post.size / 2, [x, y] = post.at;
      add(bucket, [[x-h,y-h],[x+h,y-h],[x+h,y+h],[x-h,y+h]], halfW, depth);
    }
    // Open polygon edges constrain inset bodies; house walls constrain either
    // placement. A bump-out may still overhang an adjacent open edge.
    for (let i=0; i<room.polygon.length; i++) {
      if (i === frame.edge || (frame.placement !== 'inset' && !isHouseSide(building, room, i))) continue;
      add(bucket, [room.polygon[i], room.polygon[(i+1)%room.polygon.length]], halfW, depth);
    }
    for (const run of runs) {
      if (run.edge === frame.edge || (sides.type === 'railing' && bottom > sides.rail_in / 12)) continue;
      const knee = sides.type === 'screened' && sides.lower === 'knee_wall'
        && top > PORCH_SIDES.frameFaceFt + EPS && bottom < sides.rail_in / 12 - PORCH_SIDES.frameFaceFt - EPS;
      const { side, from, to } = run, h = (knee ? PORCH_SIDES.kneeDepthFt : PORCH_SIDES.frameDepthFt) / 2;
      const point = (u, d) => side.a.map((v,i)=>v + side.axis[i]*u + side.out[i]*d);
      add(bucket, [point(from,-h),point(to,-h),point(to,h),point(from,h)], halfW, depth);
    }
  }
  return result;
}

export function hasCutFireplaceEnds(frame, parsed, obstacles) {
  return [['mantel', PORCH_FIREPLACE.mantelOverhangFt], ['hearth', PORCH_FIREPLACE.hearthOverhangFt]]
    .some(([slot, overhang]) => {
      if (!parsed[slot]) return false;
      const halfW = slot === 'mantel' ? frame.length / 2 : frame.firebox.width_ft / 2;
      const ends = fireplaceEnds(halfW, overhang, obstacles[slot]);
      return ends.left < overhang || ends.right < overhang;
    });
}
