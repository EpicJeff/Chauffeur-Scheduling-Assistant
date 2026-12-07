import { settledPorch } from '../gutter_presence.js';
import { roomSide, sideHandleEdges } from '../porch_stairs.js';

// The card hint and + handles share one eligibility rule and graph match.
export function porchInsertWall(building, room, edge) {
  if (!settledPorch(building, room) || !room.joints?.length
      || !sideHandleEdges(building, room).includes(edge)) return null;
  const side = roomSide(room, edge);
  if (!side || side.length < 4) return null;
  return building.walls.find(w => w.level === room.level && !['ghost', 'proposal'].includes(w.state)
    && w.joints?.length === 2 && w.joints.every(id => room.joints.includes(id))
    && [side.a, side.b].every(p => w.joints.some(id => {
      const joint = building.joints.find(j => j.id === id);
      return joint && Math.hypot(...p.map((v, i) => v - joint.at[i])) < 1e-6;
    }))) || null;
}
