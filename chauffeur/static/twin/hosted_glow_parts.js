// These bindings are derived from the plan, never saved into model records.
const hostKey = host => JSON.stringify([host.kind, host.id, host.building || null]);
export function hostedGlowPartsByHost(plan) {
  const index = new Map();
  for (const rows of Object.values(plan?.light_fixtures || {})) for (const f of rows) {
    const host = f.anchor?.host;
    if (f.shape !== 'area' || !f.glow_part || !host) continue;
    const key = hostKey(host);
    if (!index.has(key)) index.set(key, []);
    index.get(key).push({part:f.glow_part, emitter:f.id});
  }
  return index;
}
export function hostedGlowParts(plan, host, index = hostedGlowPartsByHost(plan)) {
  return index.get(hostKey(host)) || [];
}
