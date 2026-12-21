// Mirror ids and optional switch entities are parallel; old mirrors share one switch.
export function lightEntity(lights,i){return lights.entities?.[i]??lights.entity;}

import { PENDANT_FRAME } from './vanity_lamp_data.js';

export function lampModelError(lamp, style) {
  if (!lamp || ![lamp.kind,lamp.category,lamp.object_kind].includes('lamp') || !lamp.anchors?.some(a=>a.kind==='light')) return 'Choose a lamp model with a light point.';
  const mount=lamp.anchors.find(a=>a.kind==='mount'),dir=mount?(mount.dir||[0,-1,0]):[0,0,1];
  const ceiling=dir[1]>Math.max(Math.abs(dir[0]),Math.abs(dir[2]));
  const wall=Math.abs(dir[1])<=Math.max(Math.abs(dir[0]),Math.abs(dir[2]));
  if(!(style==='pendants'?mount&&ceiling:wall))return style==='pendants'?'Choose a ceiling lamp for pendants.':'Choose a wall lamp for sconces or a bar.';
  return null;
}

export function pendantMinDrop() {
  const mount=PENDANT_FRAME.anchors.find(a=>a.kind==='mount');
  return (PENDANT_FRAME.cord.shade_height+mount.at[1]-PENDANT_FRAME.cord.top)/.3048+1/12;
}
