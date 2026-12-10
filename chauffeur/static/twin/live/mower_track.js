// Plan feet; world Z = -plan Y. These axes match sky/look.modelDirection.
const RAD = Math.PI / 180, FT = 3.28084;
const normal = degrees => ((degrees % 360) + 360) % 360;
const short = degrees => { const n = normal(degrees); return n > 180 ? n - 360 : n; };

export function gpsToPlan({lat, lon}, anchor, dockAt, frontBearingDeg = 180, bearingFixDeg = 0) {
  const east = (lon - anchor.lon) * Math.cos(anchor.lat * RAD) * 111320 * FT;
  const north = (lat - anchor.lat) * 110540 * FT;
  const a = frontBearingDeg * RAD, fix = bearingFixDeg * RAD;
  const x = -east * Math.cos(a) + north * Math.sin(a);
  const y = -east * Math.sin(a) - north * Math.cos(a);
  return {x: dockAt[0] + x * Math.cos(fix) - y * Math.sin(fix),
    y: dockAt[1] + x * Math.sin(fix) + y * Math.cos(fix)};
}

export function bearingFix(observed, actual, dockAt) {
  const ox = observed.x - dockAt[0], oy = observed.y - dockAt[1];
  const ax = actual.x - dockAt[0], ay = actual.y - dockAt[1];
  if (!Math.hypot(ox, oy) || !Math.hypot(ax, ay)) return 0;
  return short(Math.atan2(ox * ay - oy * ax, ox * ax + oy * ay) / RAD);
}

export function createTrack({minStepFt = 0.5, staleMs = 120000, maxGlideMs = 10000, ageInitialFix = true} = {}) {
  let ready = false, newestT = 0, fromX = 0, fromY = 0, x = 0, y = 0, start = 0, duration = 0;
  let headingFrom = 0, headingTo = 0, turnAt = 0, received = 0;
  // A borrowed result: reading a moving track never allocates a pose per frame.
  const result = {x: 0, y: 0, heading: 0, moving: false, stale: true};
  function pose(now) {
    const f = duration ? Math.max(0, Math.min(1, (now - start) / duration)) : 1;
    const h = Math.max(0, Math.min(1, (now - turnAt) / 400));
    result.x = fromX + (x - fromX) * f; result.y = fromY + (y - fromY) * f;
    result.heading = normal(headingFrom + short(headingTo - headingFrom) * h);
    result.stale = !ready || now - received > staleMs;
    result.moving = ready && !result.stale && (f < 1 || h < 1 && headingFrom !== headingTo);
    return result;
  }
  return {pose, push(fix, receivedAt = fix.t) {
    if (![fix.x, fix.y, fix.t].every(Number.isFinite) || ready && fix.t < newestT) return;
    if (!ready) {
      // Only the initial snapshot carries its pre-open age. Subsequent fixes
      // use receipt time, so panel/server clock skew cannot stop the glide.
      // A reset within an observed session disables that initial age too.
      received = receivedAt - (ageInitialFix ? Math.max(0, receivedAt - fix.t) : 0);
      ready = true; fromX = x = fix.x; fromY = y = fix.y; newestT = fix.t; start = receivedAt; return;
    }
    const gap = fix.t - newestT; newestT = fix.t; received = receivedAt;
    if (fix.x === x && fix.y === y) return; // Freshness only; preserve the in-flight segment.
    const dx = fix.x - x, dy = fix.y - y;
    const previousHeading = pose(receivedAt).heading;
    fromX = x; fromY = y; x = fix.x; y = fix.y;
    start = receivedAt; duration = Math.min(maxGlideMs, Math.max(0, gap));
    if (Math.hypot(dx, dy) > minStepFt) {
      headingFrom = previousHeading; headingTo = normal(Math.atan2(-dx, dy) / RAD); turnAt = receivedAt;
    }
  }};
}
