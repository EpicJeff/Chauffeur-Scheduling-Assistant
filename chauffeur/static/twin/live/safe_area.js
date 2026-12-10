// Shared viewport, shelf and toolbar limits for floating twin controls.
const EDGE = 8;
export function safeArea() {
  const width = window.innerWidth || 0, height = window.innerHeight || 0;
  let bottom = height - EDGE;
  // The chat bar counts too: a tall side card must not end underneath it. A wall panel keeps
  // the bar laid out but hidden, and a hidden bar is no edge.
  for (const id of ['panel-fade', 'panel-shelf', 'chat-overlay-container']) {
    const node = document.getElementById?.(id);
    if (!node || globalThis.getComputedStyle?.(node)?.visibility === 'hidden') continue;
    const box = node.getBoundingClientRect?.();
    if (box?.height > 0 && box.top > 0) bottom = Math.min(bottom, box.top - EDGE);
  }
  // The floor and mode pickers: the dial may cover them (it sits on the light), the side card
  // keeps below them whenever it fits.
  let bar = EDGE;
  for (const node of document.querySelectorAll?.('#twin-controls > *') || []) {
    const box = node.getBoundingClientRect?.();
    if (box?.height > 0) bar = Math.max(bar, box.bottom + EDGE);
  }
  return {left: EDGE, top: EDGE, right: width - EDGE, bottom, bar};
}
