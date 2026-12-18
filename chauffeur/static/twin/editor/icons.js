// Editor tools share one 24px, currentColor SVG vocabulary. No font or runtime package.
const paths = {
  'outdoor-fireplace': 'M8 3h8v5h3v13H5V8h3ZM9 21v-7a3 3 0 0 1 6 0v7M7 3h10M4 8h16',
  menu: 'M4 6h16M4 12h16M4 18h16',
  select: 'm5 3 14 9-7 1-3 7Z',
  move: 'M12 3v18M3 12h18m-12-6 3-3 3 3m-6 12 3 3 3-3M6 9l-3 3 3 3m12-6 3 3-3 3',
  rotate: 'M4 10a8 8 0 1 1 1 8M4 4v6h6',
  scale: 'M4 14v6h6m4-16h6v6M4 20l7-7m2-2 7-7',
  space: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18ZM3.6 9h16.8M3.6 15h16.8M12 3a13.5 13.5 0 0 1 0 18M12 3a13.5 13.5 0 0 0 0 18',
  'draw-wall': 'M4 4h16v16H4ZM4 12h16M12 4v8M8 12v8m8-8v8',
  'draw-room': 'M4 4h16v16H4ZM4 15h5v5',
  'add-porch': 'M3 11 12 4l9 7M5 11v9m14-9v9M3 20h18M9 14h6m-3-3v6',
  'split-room': 'M4 4h16v16H4ZM12 4v16',
  'add-door': 'M5 21V4l10-2v19Zm10-17h4v17M11 12h.01',
  'add-run': 'M3 10h18v11H3ZM3 14h18M9 14v7m6-7v7M5 10V5h5m0 0v3',
  'add-bath': 'M5 3h14v9H5z M3 15h18v3H3z M5 18v4 M19 18v4 M10 14v-2h4v2',
  'add-built-in': 'M4 3h16v18H4ZM4 9h16M4 15h16M12 15v6',
  'add-table': 'M3 7h18v3H3ZM5 10v11m14-11v11M5 13h14',
  'add-bath-floor': 'M3 11h18v3a5 5 0 0 1-5 5H8a5 5 0 0 1-5-5Zm2 8v2m14-2v2M5 11V5a2 2 0 0 1 4 0v2',
  'add-island': 'M3 7h18v4H3ZM5 11v10m14-10v10M5 17h14M9 11v6m6-6v6',
  'add-fireplace': 'M4 21V8h16v13M2 8h20M7 21v-7a5 5 0 0 1 10 0v7M9 5V2h6v3',
  'add-window': 'M4 4h16v16H4ZM12 4v16M4 12h16',
  'add-stair': 'M3 20h5v-5h5v-5h5V5h3',
  'add-level': 'm3 8 9-5 9 5-9 5Zm0 8 9 5 9-5M3 12l9 5 9-5',
  roof: 'm2 12 10-9 10 9M5 10v10h14V10',
  chevron: 'm6 9 6 6 6-6',
  'add-solar-zone': 'M5 4h14l3 14H2Zm7 0v14M4 11h16M8 22h8m-4-4v4',
  ground: 'm2 19 6-9 5 5 4-11 5 15ZM3 22h18',
  'add-effect': 'M12 3c0 6 7 7 7 12a7 7 0 0 1-14 0c0-3 2-5 4-6-1 4 3 4 3 1Z',
  'add-anchor': 'M9 3v6m6-6v6M6 9h12v4a6 6 0 0 1-12 0Zm6 10v3',
  equipment: 'M4 4h16v16H4ZM8 8h8M8 12h3m-3 4h8',
  'add-meter': 'M4 4h16v16H4ZM7 13a5 5 0 0 1 10 0m-5 0 3-4',
  'add-electric-panel': 'M5 2h14v20H5Zm8 4-4 6h6l-4 6',
  'add-charger': 'M5 3h10v18H5ZM8 7h4m3 2h3l3 3v6a2 2 0 0 1-4 0v-3h-2',
  'add-parking': 'M5 3h14v18H5Zm5 14V7h3a3 3 0 0 1 0 6h-3',
  'add-robot-vacuum': 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M10 7h4m-9 7h14',
  'add-robot-mop': 'M4 4h16v8a8 8 0 0 1-16 0ZM10 8h4',
  'add-cleaner-dock': 'M4 20h16M6 20V5h12v15M9 9h6',
  'add-mower': 'M5 10h14l2 7H3ZM7 10V7h10v3M6 17v3m12-3v3M9 13h6',
  'add-mower-dock': 'M4 20h16M6 20V5h12v15M9 9h6m-6 4h6m-6 4h6',
  measure: 'm3 16 13-13 5 5L8 21Zm4-4 3 3m1-7 3 3m1-7 3 3',
  delete: 'M3 6h18M8 6V3h8v3M5 6l1 15h12l1-15M10 10v7m4-7v7',
  copy: 'M9 9h12v12H9ZM15 9V3H3v12h6',
  paste: 'M9 4H5v18h14V4h-4M9 2h6v5H9Z',
  undo: 'M3 10h11a6 6 0 0 1 0 12M3 10l6-6m-6 6 6 6',
  redo: 'M21 10H10a6 6 0 0 0 0 12m11-12-6-6m6 6-6 6',
  sheet: 'M5 2h10l4 4v16H5Zm10 0v5h4M8 11h8m-8 4h8m-8 4h5',
  library: 'M2 3h5v18H2Zm7 0h5v18H9Zm7 1 4-1 3 17-4 1Z',
  floor: 'm3 7 9-4 9 4-9 4Zm0 5 9 4 9-4M3 17l9 4 9-4',
  view: 'm12 2 9 5v10l-9 5-9-5V7Zm0 10 9-5m-9 5L3 7m9 5v10',
  eye: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
  'eye-off': 'm3 3 18 18M10 5a11 11 0 0 1 12 7s-1 2-3 4M6 6a17 17 0 0 0-4 6s4 7 10 7c2 0 4-1 5-2M10 10a3 3 0 0 0 4 4',
  lock: 'M6 10h12v11H6ZM8 10V6a4 4 0 0 1 8 0v4M12 14v3',
  unlock: 'M6 10h12v11H6ZM8 10V6a4 4 0 0 1 8 0M12 14v3',
};

export function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  for (const [key, value] of Object.entries({ viewBox: '0 0 24 24', width: '20', height: '20', fill: 'none',
    stroke: 'currentColor', 'stroke-width': '1.75', 'stroke-linecap': 'round', 'stroke-linejoin': 'round',
    'aria-hidden': 'true', focusable: 'false' })) svg.setAttribute(key, value);
  const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  path.setAttribute('d', paths[name] || paths.select); svg.append(path); return svg;
}

export function mountIcons(host) {
  host?.querySelectorAll('[data-editor-icon]').forEach(node => {
    if (!node.querySelector('svg')) node.prepend(icon(node.dataset.editorIcon));
  });
}
