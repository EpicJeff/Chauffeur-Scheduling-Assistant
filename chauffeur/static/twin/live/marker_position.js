import { groundAt, buildingGround } from '../twin_ground.js';

// Layout marker coordinates already include the building's horizontal transform
// and base/level height. Only the terrain datum remains, shared by icon + sound.
export function markerLotPoint(plan, marker) {
  const building = plan.buildings?.find(b => b.id === marker.building);
  const ground = marker.fire_pit || marker.yard ? groundAt(plan, ...marker.at) : buildingGround(plan, building);
  return [marker.at[0], marker.at[1], marker.at[2] + ground];
}
