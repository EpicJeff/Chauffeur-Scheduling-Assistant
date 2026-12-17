// A card action is one multi-field opening edit, including its dependent data.
export function scaledUnitWidths(piece, width) {
  if (!piece.unit_widths) return null;
  const scaled = piece.unit_widths.map(w => w * width / piece.width);
  if (scaled.some(w => w < 1)) return null;
  const result = scaled.map(w => Math.round(w * 100) / 100);
  result[result.length - 1] = Number((width - result.slice(0, -1).reduce((a, b) => a + b, 0)).toPrecision(14));
  return result.some(w => w < 1) ? null : result;
}

export function openingPatch(piece, changes) {
  const patch = { ...changes };
  if ('panels' in patch && patch.panels !== (piece.panels || 1)) {
    patch.unit_widths = null; patch.unit_types = null;
  } else if ('width' in patch && piece.unit_widths && !('unit_widths' in patch)) {
    patch.unit_widths = scaledUnitWidths(piece, patch.width);
  }
  if (Array.isArray(patch.unit_types) && patch.unit_types.every(v => v === null)) patch.unit_types = null;
  return patch;
}

export function transomPatch(piece, transom) {
  return { head: piece.head + (transom?.height_ft || 0) - (piece.transom?.height_ft || 0), transom };
}

export function wideCentre(piece) {
  const widths = piece.unit_widths, n = piece.panels || 1, mid = Math.floor(n / 2);
  if (n < 3 || n % 2 === 0 || widths?.length !== n) return false;
  const sides = widths.filter((_, i) => i !== mid);
  return Math.max(...sides) - Math.min(...sides) <= .006 * (n - 1) + .005;
}

export function centreWidths(piece, centre) {
  const n = piece.panels, max = piece.width - (n - 1);
  if (max < 1) throw new Error(`Make the window at least ${n} ft wide; each unit needs at least 1 ft.`);
  if (!Number.isFinite(centre) || centre < 1 || centre > max)
    throw new Error(`Choose a centre width from 1 to ${max} ft; each side unit needs at least 1 ft.`);
  const widths = Array.from({ length: n }, (_, i) => i === Math.floor(n / 2) ? centre : (piece.width - centre) / (n - 1));
  const rounded = widths.map(w => Math.round(w * 100) / 100);
  rounded[n - 1] = Number((piece.width - rounded.slice(0, -1).reduce((a, b) => a + b, 0)).toPrecision(14));
  return rounded;
}
