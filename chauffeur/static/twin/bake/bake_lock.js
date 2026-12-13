// Ruling B17: one desk bakes a key at a time, through a server-side lease (60 s,
// renewed while a step works). It replaces the browser-only lock: two machines, or two
// tabs of one browser, take turns, so a read-modify-write of a two-channel page never
// loses the other light's channel.
import { sleep, every } from './bake_clock.js';

const RENEW_MS = 20000, LOST_MS = 40000, SAFE_MS = 50000, WAIT_MS = 1000;
const lapsedError = () => Object.assign(new Error('The bake lease lapsed; restarting the step.'), { status: 409, lapsed: true });

export function bakeHTTPError(message, status) {
  return Object.assign(new Error(`${message} (HTTP ${status}).`), { status });
}

function ask(api, path, owner, action) {
  return api(`${path}/lease`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
    ...(globalThis.AbortSignal?.timeout ? { signal: AbortSignal.timeout(15000) } : {}),
    body: JSON.stringify({ owner, action }) });
}

// Whether this person may bake here at all (a parent): a child's view is refused (M4).
export async function mayBake(api, path, owner) {
  try {
    const r = await ask(api, path, owner, 'check');
    if (r.status === 401) throw bakeHTTPError('Could not check the bake lease', r.status);
    return r.ok;
  } catch (error) { if (error.status === 401) throw error; return false; }
}

export async function withBakeLease(api, path, owner, valid, work) {
  let renewedAt;
  for (;;) {
    if (!valid()) return null;
    const sentAt = Date.now();
    const r = await ask(api, path, owner, 'acquire');
    if (r.ok) { renewedAt = sentAt; break; }
    if (r.status !== 409) throw bakeHTTPError('Could not take the bake lease', r.status);
    if (!valid()) return null;
    await sleep(WAIT_MS);
    if (!valid()) return null;
  }
  let failure = null, renewing = null, nextAttemptAt = 0, retryDelay = 2000;
  const check = () => {
    if (failure) throw failure;
  };
  const renew = (overdue = false) => {
    const sentAt = Date.now();
    return ask(api, path, owner, 'acquire').then(async r => {
      if (!r.ok) throw bakeHTTPError(r.status === 409 ? 'Lost the bake lease' : 'Could not renew the bake lease', r.status);
      const held = await r.json();
      if (held.held === false || held.owner && held.owner !== owner) throw bakeHTTPError('Lost the bake lease', 409);
      // Older servers can extend a timely heartbeat, but cannot prove an overdue lease.
      if (!(held.continued === true || !overdue && held.continued === undefined && sentAt - renewedAt < SAFE_MS)) throw lapsedError();
      renewedAt = sentAt; nextAttemptAt = 0; retryDelay = 2000;
    }).catch(error => {
      nextAttemptAt = Date.now() + retryDelay;
      retryDelay = Math.min(retryDelay * 2, 10000);
      if ([401, 409].includes(error.status)) failure = error;
    });
  };
  const heartbeat = every(RENEW_MS, () => {
    if (renewing || failure || Date.now() < nextAttemptAt) return;
    renewing = renew().finally(() => { renewing = null; });
  });
  // Await an in-flight renewal at each safe point as well as observing its error.
  const checkpoint = async () => {
    await renewing; check();
    if (Date.now() - renewedAt >= LOST_MS) {
      // Only a continued grant proves no other desk wrote after our manifest read.
      if (Date.now() >= nextAttemptAt) {
        renewing ||= renew(true).finally(() => { renewing = null; });
        await renewing; check();
      }
      if (Date.now() - renewedAt >= SAFE_MS) { failure = lapsedError(); check(); }
    }
  };
  try { await checkpoint(); return await work(checkpoint); } finally {
    heartbeat();
    await renewing;
    const released = await ask(api, path, owner, 'release').catch(() => null);
    if (released?.status === 401) failure = bakeHTTPError('Could not release the bake lease', 401);
    check();
  }
}
