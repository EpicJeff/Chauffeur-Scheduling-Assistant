// Viewer-only recovery. Query state survives reload when sessionStorage is blocked.
const KEY = 'chauffeur.twin.baked-crash';
export const crashMessage = 'Baked lighting ran out of graphics resources, so this screen shows Low. Choose Baked in the quality menu to try again.';
export const refusedMessage = 'The graphics chip is restarting. This page will try again in 2 minutes.';
export const stoppedMessage = 'The panel test stopped when the graphics crashed. The numbers up to that point are saved.';
export function clearBakedCrash(storage = () => globalThis.sessionStorage) {
  try { storage()?.removeItem(KEY); } catch {}
}
export function createBakedRecovery({enabled, standalone = false, choice, location = globalThis.location,
  storage = () => globalThis.sessionStorage, status = () => {}, setTimer = setTimeout, clearTimer = clearTimeout}) {
  // Editor hosts and embedders may have no full address; recovery must never stop the house from opening.
  const url = new URL(location?.href || 'about:blank');
  let record = {};
  if (enabled) { try { record = JSON.parse(storage()?.getItem(KEY) || '{}') || {}; } catch {} }
  const freshTest = enabled && url.searchParams.get('paneltest') === '1' && (choice === 'baked' || choice === 'cooked');
  if (freshTest) { clearBakedCrash(storage); record = {}; url.searchParams.delete('twincrash'); url.searchParams.delete('panelcrash'); }
  let crashed = enabled && !freshTest && (!!record.crashed || url.searchParams.has('twincrash'));
  let retries = Math.max(Number(record.retries) || 0, Number(url.searchParams.get('twincrash')) || 0);
  let panelStopped = enabled && !freshTest && (!!record.panel || url.searchParams.has('panelcrash'));
  let handled = false, timer, deadline, disposed = false, reloaded = false;
  const persist = () => { try { storage()?.setItem(KEY, JSON.stringify({crashed, retries, panel:panelStopped})); } catch {} };
  function reload() {
    if (disposed || reloaded) return;
    reloaded = true;
    url.searchParams.set('twincrash', String(retries));
    if (panelStopped) url.searchParams.set('panelcrash', '1');
    url.searchParams.delete('paneltest');
    location.assign(url.href);
  }
  return {
    get blocked() { return crashed; }, get panelStopped() { return panelStopped; },
    lost({baked, save, panel = false, release = () => {}}) {
      if (!enabled || !baked || handled) return false;
      handled = crashed = true; retries = 0; panelStopped = panel; persist();
      let saved = false, minimum = false;
      Promise.resolve().then(() => save?.()).catch(() => {}).finally(() => { saved = true; if (minimum && standalone) { clearTimer(deadline); reload(); } });
      if (standalone) {
        timer = setTimer(() => { minimum = true; if (saved) { clearTimer(deadline); reload(); } }, 3000);
        deadline = setTimer(() => { clearTimer(timer); reload(); }, 15000);
      }
      release(); status(crashMessage); return true;
    },
    refused() {
      if (!enabled || !standalone || !crashed) return false;
      status(refusedMessage);
      if (retries < 3) { retries++; persist(); timer = setTimer(reload, 130000); }
      return true;
    },
    announce() { if (crashed && choice === 'baked') status(crashMessage); },
    dispose() { disposed = true; clearTimer(timer); clearTimer(deadline); },
  };
}
