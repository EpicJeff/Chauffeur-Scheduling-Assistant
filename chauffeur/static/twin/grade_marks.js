// Natural-ground layers, mirrored by services/twin_grade_marks.py.
const finite = v => typeof v === 'number' && Number.isFinite(v);
const smooth = t => { t = Math.max(0, Math.min(1, t)); return t * t * (3 - 2 * t); };

export function gradeMarkError(mark) {
  if (!mark || !['point', 'line'].includes(mark.kind)) return 'Choose an elevation point or line.';
  const points = mark.points;
  if (!Array.isArray(points) || (mark.kind === 'point' ? points.length !== 1 : points.length < 2 || points.length > 50))
    return 'Use one point for an elevation point or 2 to 50 points for an elevation line.';
  if (points.some(p => !Array.isArray(p) || p.length !== 2 || !p.every(finite))) return 'Use finite lot coordinates for each elevation point.';
  if (!Array.isArray(mark.heights) || !Array.isArray(mark.blends) || mark.heights.length !== points.length || mark.blends.length !== points.length)
    return 'Give each elevation point one height and one blend distance.';
  if (mark.heights.some(h => !finite(h) || h < -50 || h > 50)) return 'Choose elevation heights from -50 to 50 feet.';
  if (mark.blends.some(w => !finite(w) || w < .5 || w > 100)) return 'Choose elevation blends from 0.5 to 100 feet.';
  return '';
}

// Preparation for raster spatial bins. Sampling below remains allocation-free
// and reads current values, including in-place preview point/width edits.
export function gradeMarkBounds(mark) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity, reach = 0;
  for (let i = 0; i < mark.points.length; i++) {
    const p = mark.points[i];
    x0 = Math.min(x0, p[0]); x1 = Math.max(x1, p[0]);
    y0 = Math.min(y0, p[1]); y1 = Math.max(y1, p[1]); reach = Math.max(reach, mark.blends[i]);
  }
  return { x0: x0 - reach, x1: x1 + reach, y0: y0 - reach, y1: y1 + reach };
}

export function applyGradeMarks(marks, x, y, height) {
  if (!marks?.length) return height;
  for (let k = 0; k < marks.length; k++) {
    const mark = marks[k], points = mark.points, heights = mark.heights, blends = mark.blends;
    if (mark.kind === 'point') {
      const dx = x - points[0][0], dy = y - points[0][1], width = blends[0];
      if (dx < -width || dx > width || dy < -width || dy > width) continue;
      const d = Math.hypot(dx, dy);
      if (d < width) height += smooth(1 - d / width) * (heights[0] - height);
      continue;
    }
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity, reach = 0;
    for (let i = 0; i < points.length; i++) {
      const p = points[i];
      x0 = Math.min(x0, p[0]); x1 = Math.max(x1, p[0]);
      y0 = Math.min(y0, p[1]); y1 = Math.max(y1, p[1]); reach = Math.max(reach, blends[i]);
    }
    if (x < x0 - reach || x > x1 + reach || y < y0 - reach || y > y1 + reach) continue;
    let band = 0, total = 0, weighted = 0, boundary = Infinity, boundaryHeight = 0;
    for (let i = 0; i + 1 < points.length; i++) {
      const a = points[i], b = points[i + 1], dx = b[0] - a[0], dy = b[1] - a[1], length2 = dx * dx + dy * dy;
      const t = length2 ? Math.max(0, Math.min(1, ((x - a[0]) * dx + (y - a[1]) * dy) / length2)) : 0;
      const d = Math.hypot(x - a[0] - t * dx, y - a[1] - t * dy), width = blends[i] + t * (blends[i + 1] - blends[i]);
      if (d >= width) continue;
      const h = heights[i] + t * (heights[i + 1] - heights[i]), w = smooth(1 - d / width);
      band = Math.max(band, w);
      if (d < 1e-9) {
        if (d < boundary) { boundary = d; boundaryHeight = h; }
      } else {
        const u = (w / d) ** 2; total += u; weighted += u * h;
      }
    }
    if (band) height += band * ((boundary < Infinity ? boundaryHeight : weighted / total) - height);
  }
  return height;
}
