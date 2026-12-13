// The editor template marks its body before modules mount. The viewer opts in
// through its Preview URL. This is the single page-mode test for all readers.
export function draftMode() {
  return !!globalThis.document?.querySelector?.('[data-twin-editor]')
    || new URLSearchParams(globalThis.location?.search || '').get('draft') === '1';
}
export function withDraft(path) {
  if (!draftMode()) return path;
  const [url, hash] = path.split('#', 2);
  if (new URLSearchParams(url.split('?')[1] || '').get('draft') === '1') return path;
  return url + (url.includes('?') ? '&' : '?') + 'draft=1' + (hash === undefined ? '' : '#' + hash);
}
