// Shared sampled terrain rectangle, in plan feet. Grade marks can extend it.
export function yardRect(plan) {
  const site = plan.site || {}, lot = site.lot || [];
  if (lot.length < 3) return null;
  const reach = Math.max(50, ...(site.grade_marks || []).flatMap(m => m.blends || []));
  const xs = lot.map(p => p[0]), ys = lot.map(p => p[1]);
  return [Math.min(...xs)-reach, Math.min(...ys)-reach, Math.max(...xs)+reach, Math.max(...ys)+reach];
}
