import { controls, title } from './shared.js';
import { mowerSupports } from './lawn_mower_features.js';

export function lawnMowerControls(options) {
  const c = controls(options);
  c.text('state', s => c.ring ? title(s?.state || 'unavailable') : s?.state || 'unavailable', 'stack');
  const pills = c.place('pills');
  for (const [bit, name, label, service] of [[1, 'start', 'Start', 'start_mowing'],
    [2, 'pause', 'Pause', 'pause'], [4, 'dock', 'Dock', 'dock']]) {
    if (mowerSupports(options.state, bit)) c.button(name, label, service, {}, pills);
  }
  return c.finish();
}
