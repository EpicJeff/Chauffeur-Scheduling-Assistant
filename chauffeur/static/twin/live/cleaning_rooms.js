import { cleanedToday, cleaningNow } from '../palette.js';

export const roomKey = room => JSON.stringify([room.building,room.room]);
export const roomTint = state => ({done:cleanedToday,now:cleaningNow}[state] || null);
// Floor summaries combine all serving robots; card routing stays per robot.
export function roomSummary(infos, building, room) {
  const entries=[...infos.values()].flatMap(info=>(info.rooms || []).filter(r=>r.building===building && r.room===room));
  const timestamp=r=>{const t=Date.parse(r.at);return Number.isFinite(t) ? t : -Infinity;};
  return entries.find(r=>r.state==='now') || entries.filter(r=>r.state==='done').sort((a,b)=>(timestamp(a)===timestamp(b)?0:timestamp(b)-timestamp(a)))[0] || entries[0] || null;
}
export function roomLabel(room) {
  const name=room.name || 'Room';
  if(room.state === 'now')return `${name} \u00b7 cleaning now`;
  if(room.state !== 'done')return `${name} \u00b7 not yet`;
  const date=new Date(room.at),clock=room.at && Number.isFinite(date.getTime()) ? `${date.getHours()}:${String(date.getMinutes()).padStart(2,'0')}` : null;
  return `${name} \u00b7 cleaned ${clock || 'today'}`;
}
export function statusLine(kind,state,rooms=[]) {
  if(state?.state === 'cleaning') {
    const verb=kind === 'robot_mop' ? 'Mopping' : 'Vacuuming',room=rooms.find(r=>r.state === 'now');
    return verb + (room ? ` the ${room.name || 'room'}` : '');
  }
  return {docked:'Docked',returning:'Returning to dock',paused:'Paused',error:'Error'}[state?.state] || 'Idle';
}
export const doneLine = info => `${info?.done ?? 0} of ${info?.of ?? info?.rooms?.length ?? 0} rooms done today`;
export function roomRobot(infos,building,room,selected) {
  const ids=[...infos].filter(([,info])=>info.rooms?.some(r=>r.building===building && r.room===room)).map(([id])=>id);
  return ids.length === 1 ? ids[0] : ids.includes(selected) ? selected : null;
}
export function toggleRoom(picked,room) {
  const pair=[room.building,room.room],has=picked.some(p=>p[0]===pair[0] && p[1]===pair[1]);
  return has ? picked.filter(p=>p[0]!==pair[0] || p[1]!==pair[1]) : [...picked,pair];
}
export function cleanLabel(picked,rooms=[]) {
  if(!picked.length)return 'Clean rooms next';
  const room=rooms.find(r=>r.building===picked[0][0] && r.room===picked[0][1]);
  return picked.length === 1 ? `Clean ${room?.name || 'room'} next` : `Clean ${picked.length} rooms next`;
}
export function disabledReason(info,picked) {
  if(info?.ha === false)return 'Home Assistant is not connected.';
  if(!info)return 'Loading rooms...';
  if(!info.supported)return info.reason || "This robot's integration can't clean by room.";
  if(!picked.length)return 'Choose one or more rooms.';
  for(const [building,room] of picked) {
    const entry=info.rooms?.find(r=>r.building===building && r.room===room);
    if(!entry)return 'This robot does not serve that room.';
    if(!entry.can_clean)return entry.why || info.reason || 'This room cannot be cleaned.';
  }
  return '';
}
export const supports = (state,bit) => (Number(state?.attributes?.supported_features) & bit) !== 0;

export function mergePathDone(rooms, coverage, threshold=.6, at) {
  return rooms.map(room=>room.state==='not_yet' && (coverage[roomKey(room)] || 0)>=threshold
    ? {...room,state:'done',at} : room);
}
