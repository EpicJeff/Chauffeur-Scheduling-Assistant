// Lot bounds in plan feet, without terrain padding or grade-mark reach.
export function lotRect(plan) {
  const lot = plan.site?.lot || [];
  if (lot.length < 3) return null;
  const xs = lot.map(p => p[0]), ys = lot.map(p => p[1]);
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}

// Position, rectangle and fallback centre must all use the same coordinate frame.
export function distanceFromLot([x,y], rect, centre) {
  return rect ? Math.hypot(Math.max(rect[0]-x,0,x-rect[2]), Math.max(rect[1]-y,0,y-rect[3]))
    : Math.hypot(x-centre[0],y-centre[1]);
}

// Shared sampled terrain rectangle, in plan feet. Grade marks can extend it.
export function yardRect(plan) {
  const rect = lotRect(plan);
  if (!rect) return null;
  const reach = Math.max(50, ...(plan.site.grade_marks || []).flatMap(m => m.blends || []));
  return [rect[0]-reach, rect[1]-reach, rect[2]+reach, rect[3]+reach];
}
