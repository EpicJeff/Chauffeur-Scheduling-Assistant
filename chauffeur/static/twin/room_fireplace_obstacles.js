// Walls touching the host on the room face constrain mantel/hearth projections.
import { roomFireplaceFrame } from './room_fireplaces.js';

export function clipRoomFireplacePoly(poly, nx, ny, d) {
  const out = [];
  if (!poly.length) return out;
  let prev = poly.at(-1), a = nx * prev[0] + ny * prev[1] - d;
  for (const cur of poly) {
    const b = nx * cur[0] + ny * cur[1] - d;
    if ((a <= 1e-7) !== (b <= 1e-7)) {
      const t = a / (a - b);
      out.push(prev.map((v, i) => v + (cur[i] - v) * t));
    }
    if (b <= 1e-7) out.push(cur);
    prev = cur; a = b;
  }
  return out;
}

export function roomFireplaceObstacles(building, frame, parsed) {
  const result = { mantel: [], hearth: [] };
  if(parsed.mantel?.style==='full')result.legs=[];
  const axis = [-frame.inward[1], frame.inward[0]];
  const local = p => [0, 1].map(k => (p[0] - frame.face[0]) * [axis, frame.inward][k][0]
    + (p[1] - frame.face[1]) * [axis, frame.inward][k][1]);
  const joints = new Map((building.joints || []).map(j => [j.id, j.at]));
  for (const wall of building.walls || []) {
    if (wall.id === frame.wall.id || wall.level !== frame.wall.level || wall.kind === 'separator'
        || ['ghost', 'proposal'].includes(wall.state)) continue;
    const [a, b] = wall.joints?.length === 2 ? wall.joints.map(j => joints.get(j)) : [wall.from, wall.to];
    if (!a || !b) continue;
    const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (length < 1e-6) continue;
    // Both corners and T joints may touch anywhere along the host, not just its ends.
    const centre = frame.face.map((v,i)=>v-frame.inward[i]*(frame.depth_ft+(frame.wall.thickness||0)/2));
    const signed = p => (p[0] - centre[0]) * frame.inward[0] + (p[1] - centre[1]) * frame.inward[1];
    const da = signed(a), db = signed(b);
    if (Math.min(da, db) > (frame.wall.thickness || 0) / 2 + 1e-6
        || Math.max(da, db) < -(frame.wall.thickness || 0) / 2 - 1e-6) continue;
    const n = [-(b[1] - a[1]) / length, (b[0] - a[0]) / length], half = (wall.thickness || 0) / 2;
    const wallFrame = roomFireplaceFrame(building, {host:{wall:wall.id,side:'left'},at:length/2});
    const offset = wallFrame ? wallFrame.face.map((v,i)=>v-wallFrame.inward[i]*half-(a[i]+b[i])/2) : [0,0];
    const point = (p,sign) => p.map((v,i)=>v+offset[i]+sign*n[i]*half);
    const poly = wall.footprint || [point(a,1),point(b,1),point(b,-1),point(a,-1)];
    for (const [slot, halfWidth] of [['mantel', frame.length / 2], ['hearth', frame.firebox.width_ft / 2], ...(parsed.mantel?.style==='full' ? [['legs',frame.length/2]] : [])]) {
      const config = parsed[slot==='legs'?'mantel':slot];
      if (!config) continue;
      // Legs can reach the floor when this wall clips their hearth support.
      // Include low walls too; the body resolves each leg's supported bottom.
      const bottom = slot === 'mantel' ? (config.height_in - config.thick_in) / 12 : 0;
      if (Number.isFinite(wall.height) && (frame.level?.elevation || 0) + wall.height <= frame.floor + bottom) continue;
      const depth = slot==='legs' ? 2/12 : config.depth_in / 12;
      let clipped = clipRoomFireplacePoly(poly.map(local), 0, -1, 0);
      clipped = clipRoomFireplacePoly(clipped, 0, 1, depth);
      if (clipped.length < 3 || Math.max(...clipped.map(p=>p[1])) < 1e-6) continue;
      const lo = Math.min(...clipped.map(p=>p[0])), hi = Math.max(...clipped.map(p=>p[0]));
      if (lo <= -halfWidth + 1e-6) result[slot].push({side:'left', gap:-halfWidth-hi});
      if (hi >= halfWidth - 1e-6) result[slot].push({side:'right', gap:lo-halfWidth});
    }
  }
  return result;
}
