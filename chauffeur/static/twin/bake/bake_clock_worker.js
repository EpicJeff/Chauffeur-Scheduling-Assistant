const timers = new Map();
self.postMessage({ ready: true });
self.onmessage = ({ data: { kind, id, ms } }) => {
  if (kind === 'stop') { clearInterval(timers.get(id)); timers.delete(id); return; }
  const tick = () => {
    if (kind === 'sleep') timers.delete(id);
    self.postMessage({ id });
  };
  timers.set(id, kind === 'every' ? setInterval(tick, ms) : setTimeout(tick, ms));
};
