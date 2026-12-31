import {QUALITY_CHOICES, QUALITY_STORAGE, viewerQuality} from './twin_tiers.js';
import {clearBakedCrash} from './baked_recovery.js';
export function mountTierMenu(tier, stored) {
  const toggle = document.getElementById('twin-tier');
  const menu = document.getElementById('twin-quality-menu');
  if (!toggle || !menu) return () => {};
  const search = new URLSearchParams(location.search);
  const active = viewerQuality(search, stored) ?? 'automatic';
  const label = value => value[0].toUpperCase() + value.slice(1);
  toggle.textContent = active === 'automatic' ? `Automatic · ${label(tier)}` : label(tier);
  toggle.disabled = false;
  toggle.setAttribute('aria-label', `Render quality, ${toggle.textContent}`);
  const events = new AbortController(), options = {signal: events.signal};
  const open = expanded => {
    menu.hidden = !expanded;
    toggle.setAttribute('aria-expanded', String(expanded));
    if (expanded) menu.querySelector('[aria-pressed="true"]')?.focus();
  };
  for (const value of tier === 'max' ? [...QUALITY_CHOICES, 'max'] : QUALITY_CHOICES) {
    const button = document.createElement('button');
    button.type = 'button'; button.textContent = label(value);
    button.setAttribute('aria-pressed', String(active === value));
    button.addEventListener('click', () => {
      if (value === 'max') { open(false); toggle.focus(); return; }
      if (value === 'baked' || value === 'cooked') clearBakedCrash();
      try { localStorage.setItem(QUALITY_STORAGE, value); }
      catch {
        const url = new URL(location.href);
        url.searchParams.delete('twincrash'); url.searchParams.delete('panelcrash');
        if (value === 'automatic') url.searchParams.delete('tier');
        else url.searchParams.set('tier', value);
        location.assign(url);
        return;
      }
      const url = new URL(location.href);
      url.searchParams.delete('twincrash'); url.searchParams.delete('panelcrash');
      url.searchParams.delete('tier');
      if (url.href === location.href) location.reload();
      else location.assign(url);
    }, options);
    menu.append(button);
  }
  toggle.addEventListener('click', () => open(menu.hidden), options);
  document.addEventListener('pointerdown', event => {
    if (!menu.hidden && !menu.contains(event.target) && !toggle.contains(event.target)) open(false);
  }, options);
  document.addEventListener('keydown', event => {
    if (menu.hidden || !menu.contains(document.activeElement) && document.activeElement !== toggle) return;
    if (event.key === 'Escape') { event.preventDefault(); open(false); toggle.focus(); }
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      const buttons = [...menu.querySelectorAll('button')];
      const at = buttons.indexOf(document.activeElement), delta = event.key === 'ArrowDown' ? 1 : -1;
      buttons[(at + delta + buttons.length) % buttons.length].focus();
    }
  }, options);
  return () => events.abort();
}
