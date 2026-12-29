// Shared plan-footprint action. Height is deliberately absent: shrinking a
// footprint never changes storeys, foundations or opening heights.
export function fitPoint(p,fit={}) {
  const x=p[0]*(fit.mirror?-1:1)*(fit.scale?.[0]??1),y=p[1]*(fit.scale?.[1]??1);
  const r=fit.rotation||0,c=Math.cos(r),s=Math.sin(r),o=fit.position||[0,0];
  return [o[0]+c*x-s*y,o[1]+s*x+c*y];
}
export const fitScale=fit=>[fit.scale?.[0]??1,1,fit.scale?.[1]??1];
