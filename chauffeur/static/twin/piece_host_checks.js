// Render-derived checks belong to the plan's renderer cache, never its records.
const checks = new WeakMap();
export function copyPieceHostChecks(before, after) {
  if(before && checks.has(before)) {
    const items=after.items?new Set(after.items.filter(i=>i.host?.piece).map(i=>i.id)):null;
    checks.set(after,new Map([...checks.get(before)].filter(([id])=>!items||items.has(id))));
  }
}
export function clearPieceHostChecks(plan, building) {
  const b=building==null?plan.site:plan.buildings?.find(b=>b.id===building);
  if(b)checks.set(b,new Map());
}
export function setPieceHostCheck(plan, building, item, frame, point, miss) {
  const b=building==null?plan.site:plan.buildings?.find(b=>b.id===building);
  if(!b)return;
  if(!checks.has(b))checks.set(b,new Map());
  const rows=checks.get(b);
  if(!miss){rows.delete(item.id);return;}
  rows.set(item.id,{kind:'piece_host',building,id:item.id,level:frame.level,
    at:point.slice(0,2),text:`${item.name || item.id || 'Item'} is off its surface`});
}
export function pieceHostChecks(plan) {
  return [...(plan?.buildings || []),...(plan?.site?[plan.site]:[])].flatMap(b=>[...(checks.get(b)?.values() || [])]);
}
