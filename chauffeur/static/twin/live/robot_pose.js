import { dockPark } from './mower_models.js';
const FT=.3048,RAD=Math.PI/180;

export function dockPose(dock, record) {
    if (!dock) return null;
    const o = dock.object, park = dockPark(record);
    const scale = o.scale ?? 1, axes = o.scale_axes || [1, 1, 1];
    const x = park.at[0] * scale * axes[0] * (o.mirror_x ? -1 : 1) / FT;
    const y = -park.at[2] * scale * axes[2] * (o.mirror_y ? -1 : 1) / FT;
    const a = dock.yaw * RAD;
    let turn = park.turn_deg;
    if (o.mirror_x) turn = -turn;
    if (o.mirror_y) turn = 180 - turn;
    return {at: [dock.at[0] + x * Math.cos(a) - y * Math.sin(a),
      dock.at[1] + x * Math.sin(a) + y * Math.cos(a)],
      lift: park.at[1] * scale * axes[1], yaw: dock.yaw + turn};
  }
