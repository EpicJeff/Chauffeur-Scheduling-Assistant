import { base } from './twin_library.js';

// Timers belong to the page, so several consumers still dispatch once per burst.
const pages = new WeakMap();
export function shareServerStream({ doc = document, panel = new URLSearchParams(location.search).get('panel') === 'true' } = {}) {
  if (panel || typeof EventSource !== 'function') return () => {};
  let page = pages.get(doc);
  if (!page) { page = { users: 0, timers: {} }; pages.set(doc, page); }
  page.users++;
  const halt = new AbortController();
  let stream = null, channel = null;
  const pushed = data => {
    if (!page.users || !['update', 'twin'].includes(data)) return;
    clearTimeout(page.timers[data]);
    page.timers[data] = setTimeout(() => doc.dispatchEvent(new CustomEvent(
      data === 'twin' ? 'chf-twin-update' : 'chf-server-update')), data === 'twin' ? 400 : 1500);
  };
  const open = () => {
    if (halt.signal.aborted) return;
    try {
      const url = base() + 'api/stream';
      stream = new EventSource(window.chfAuthUrl ? window.chfAuthUrl(url) : url);
      stream.onmessage = event => {
        pushed(event.data);
        if (!['update', 'twin'].includes(event.data)) return;
        try { channel?.postMessage(event.data); } catch { /* closed during stop */ }
      };
    } catch (error) { console.error('Server update stream failed:', error); }
  };
  // Keep the established lock/channel name, including while older tabs are open.
  if (typeof BroadcastChannel === 'function' && globalThis.navigator?.locks?.request) {
    channel = new BroadcastChannel('chf-material-stream');
    channel.onmessage = event => pushed(event.data);
    navigator.locks.request('chf-material-stream', { signal: halt.signal }, () => {
      open();
      return new Promise(resolve => {
        if (halt.signal.aborted) resolve();
        else halt.signal.addEventListener('abort', resolve, { once: true });
      });
    }).catch(error => { if (!halt.signal.aborted) console.error('Server update stream failed:', error); });
  } else {
    // Browsers without Web Locks still share within the page.
    if (!page.fallback) { open(); page.fallback = stream; }
  }
  return () => {
    if (halt.signal.aborted) return;
    halt.abort(); channel?.close();
    if (channel) stream?.close();
    if (--page.users === 0) {
      page.fallback?.close();
      for (const timer of Object.values(page.timers)) clearTimeout(timer);
      pages.delete(doc);
    }
  };
}
