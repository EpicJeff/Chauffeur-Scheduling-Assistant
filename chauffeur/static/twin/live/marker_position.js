import { groundAt, buildingGround } from '../twin_ground.js';
import { hostPoint } from '../twin_hosts.js';
import { pieceFrame, pieceVector } from '../piece_frames.js';
import { yardSeat } from '../piece_host_reseat.js';

// Layout marker coordinates already include the building's horizontal transform
// and base/level height. Only the terrain datum remains, shared by icon + sound.
export function markerLotPoint(plan, marker) {
  const device=marker.yard&&plan.site?.devices?.find(d=>d.device===marker.device_id),h=device?.host;
  if(h?.piece?.site===true){
    try{
      const seated=yardSeat(plan,h.piece,h.at,h.normal);
      if(seated){const normal=pieceVector(pieceFrame(plan,h.piece),h.normal);return seated.point.map((v,i)=>v+normal[i]*(device.offset || 0));}
      return hostPoint(plan,h,device.offset || 0);
    }catch{/* Keep the last valid layout marker when its host is unavailable. */}
  }
  const building = plan.buildings?.find(b => b.id === marker.building);
  const ground = marker.fire_pit || marker.yard ? groundAt(plan, ...marker.at) : buildingGround(plan, building);
  return [marker.at[0], marker.at[1], marker.at[2] + ground];
}
