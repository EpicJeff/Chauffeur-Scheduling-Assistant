export const NEIGHBOURHOOD_KEY = 'chf.twin.neighbourhood';

// A mount returns its handle immediately and exposes async work via ready.
// Retiring that handle cancels its work; generation guards keep its completion
// from publishing into a later mount. Cancelled callers settle even if a read stalls.
export function createNeighbourhoodSwitch({storage = () => globalThis.localStorage,
  search = globalThis.location?.search || '', mount, dispose = handle => handle.dispose(),
  afterChange = () => {}} = {}) {
  const override = new URLSearchParams(search).get('neighbourhood');
  const forced = override === '1' || override === '0';
  let initial = false;
  try { initial = (typeof storage === 'function' ? storage() : storage)?.getItem(NEIGHBOURHOOD_KEY) === 'on'; } catch { /* Private storage defaults off. */ }
  if (forced) initial = override === '1';
  let enabled = false, busy = false, handle = null, generation = 0, stopped = false;
  let flight = Promise.resolve(), cancel = null;
  const listeners = new Set();
  const notify = () => { for (const listener of listeners) listener(); };
  function setEnabled(on, {persist = true} = {}) {
    on = !!on;
    if (stopped) return Promise.resolve();
    if (on === enabled) return flight;
    const token = ++generation;
    cancel?.(); cancel = null;
    enabled = on; busy = true;
    const save = value => {
      if (persist && !forced) try {
        (typeof storage === 'function' ? storage() : storage)?.setItem(NEIGHBOURHOOD_KEY, value ? 'on' : 'off');
      } catch { /* The control still works without storage. */ }
    };
    save(on);
    notify();
    try {
      if (!on) {
        const retired = handle; handle = null;
        if (retired) dispose(retired);
        afterChange(null);
        busy = false; notify();
        return flight = Promise.resolve();
      }
      handle = mount();
      const mounted = handle;
      const cancelled = new Promise(resolve => { cancel = resolve; });
      flight = Promise.race([Promise.resolve(mounted.ready), cancelled]).then(() => {
        if (token === generation) { busy = false; afterChange(mounted); }
      }).catch(error => {
        if (token !== generation) return;
        handle = null; enabled = false; flight = Promise.resolve(); save(false);
        dispose(mounted); afterChange(null);
        throw error;
      }).finally(() => {
        if (token === generation) { busy = false; cancel = null; notify(); }
      });
    } catch (error) {
      enabled = false; busy = false; save(false); flight = Promise.resolve(); notify();
      return Promise.reject(error);
    }
    return flight;
  }
  const ready = initial ? setEnabled(true, {persist: false}) : flight;
  return {ready, setEnabled,
    get enabled() { return enabled; }, get busy() { return busy; }, get handle() { return handle; },
    subscribe(listener) { listeners.add(listener); listener(); return () => listeners.delete(listener); },
    stop() {
      if (stopped) return Promise.resolve();
      const done = setEnabled(false, {persist: false}); stopped = true; listeners.clear(); return done;
    }};
}
