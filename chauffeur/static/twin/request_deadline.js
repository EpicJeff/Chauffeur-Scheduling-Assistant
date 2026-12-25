export function requestDeadline(timeout, parent, message = 'The request timed out') {
  if (typeof AbortSignal.timeout === 'function' && (!parent || typeof AbortSignal.any === 'function')) {
    const deadline = AbortSignal.timeout(timeout);
    return {signal: parent ? AbortSignal.any([parent, deadline]) : deadline, dispose() {}};
  }
  const request = new AbortController();
  const abort = () => request.abort(parent.reason);
  if (parent?.aborted) abort();
  else parent?.addEventListener('abort', abort, {once:true});
  const timer = setTimeout(() => request.abort(new DOMException(message, 'TimeoutError')), timeout);
  return {signal:request.signal, dispose() {
    clearTimeout(timer);
    parent?.removeEventListener('abort', abort);
  }};
}
