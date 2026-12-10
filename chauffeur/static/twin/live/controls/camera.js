import { openFeed } from '../camera_feed.js';
import { element } from './shared.js';

// Accessory controls are composed by device.js on both surfaces.
export function cameraControls({row, compact = false}) {
  const root = element('div'); root.className = 'twin-device-actions';
  root.update = () => {};
  if (compact) return root;
  const message = element('p'); message.setAttribute('role', 'status'); root.append(message);
  if (!row.offered) {
    message.textContent = 'This camera is not available here.'; return root;
  }
  const host = element('div'); host.className = 'twin-camera-media'; root.append(host);
  const badge = element('span'); badge.className = 'twin-camera-badge'; badge.hidden = true;
  badge.setAttribute('data-ring-part', 'badge'); root.append(badge);
  const expand = element('button', 'Expand'); expand.type = 'button'; expand.className = 'twin-camera-expand';
  expand.setAttribute('data-ring-part', 'expand'); root.append(expand);
  let dialog = null, fullMessage = null, previousFocus = null;
  const feed = openFeed({entityId:row.entity_id, name:row.name || 'Camera', host, still:row.still, onState:(state, copy) => {
    root.dataset.state = state;
    badge.textContent = state === 'webrtc' || state === 'mjpeg' ? 'LIVE' : state === 'still' ? 'STILL' : '';
    badge.hidden = !badge.textContent;
    badge.style.display = badge.hidden ? 'none' : '';
    message.textContent = copy || '';
    if (fullMessage) fullMessage.textContent = copy || '';
    root.toggleAttribute('data-missing', state === 'refused' || state === 'unavailable');
  }});
  function close() {
    if (!dialog) return;
    feed.moveTo(host); dialog.remove(); dialog = null; fullMessage = null;
    document.removeEventListener('keydown', keydown, true);
    previousFocus?.focus?.(); previousFocus = null;
  }
  function keydown(event) {
    if (event.key === 'Escape') { event.preventDefault(); event.stopImmediatePropagation(); close(); }
    // Keep keyboard focus within the expanded camera while it is open.
    if (event.key === 'Tab') { event.preventDefault(); dialog?.querySelector('button')?.focus?.(); }
  }
  expand.addEventListener('click', () => {
    if (dialog) return;
    previousFocus = document.activeElement;
    dialog = element('div'); dialog.className = 'twin-camera-full';
    dialog.setAttribute('role', 'dialog'); dialog.setAttribute('aria-modal', 'true'); dialog.setAttribute('aria-label', row.name || 'Camera');
    const content = element('div'); content.className = 'twin-camera-full-media';
    const exit = element('button', 'Close'); exit.type = 'button'; exit.className = 'twin-camera-close';
    exit.addEventListener('click', close);
    fullMessage = element('p', message.textContent); fullMessage.setAttribute('role', 'status');
    dialog.append(content, fullMessage, exit); document.body.append(dialog); feed.moveTo(content);
    dialog.addEventListener('click', event => { if (event.target === dialog) close(); });
    document.addEventListener('keydown', keydown, true); exit.focus?.();
  });
  root.stop = () => { close(); feed.stop(); };
  return root;
}
