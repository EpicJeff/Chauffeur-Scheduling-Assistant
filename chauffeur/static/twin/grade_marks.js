// Edits must replace the grade_marks array, or call gradeMarksChanged after an in-place edit.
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

// Shared reach boxes for the sampler and raster spatial bins.
export function gradeMarkBounds(mark) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity, reach = 0;
  for (let i = 0; i < mark.points.length; i++) {
    const p = mark.points[i];
    x0 = Math.min(x0, p[0]); x1 = Math.max(x1, p[0]);
    y0 = Math.min(y0, p[1]); y1 = Math.max(y1, p[1]); reach = Math.max(reach, mark.blends[i]);
  }
  return { x0: x0 - reach, x1: x1 + reach, y0: y0 - reach, y1: y1 + reach };
}

const reachIndices = new WeakMap();
export const gradeMarksChanged = marks => reachIndices.delete(marks);
function reachIndex(marks) {
  const boxes = new Float64Array(marks.length * 4), lines = new Array(marks.length).fill(null);
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  marks.forEach((mark, i) => {
    const b = gradeMarkBounds(mark);
    boxes.set([b.x0, b.y0, b.x1, b.y1], i * 4);
    x0 = Math.min(x0, b.x0); y0 = Math.min(y0, b.y0); x1 = Math.max(x1, b.x1); y1 = Math.max(y1, b.y1);
    if (mark.kind === 'line') {
      const segments = lines[i] = new Float64Array((mark.points.length - 1) * 9);
      for (let j = 1; j < mark.points.length; j++) {
        const a = mark.points[j - 1], b = mark.points[j], dx = b[0] - a[0], dy = b[1] - a[1];
        segments.set([a[0], a[1], dx, dy, dx * dx + dy * dy, mark.heights[j - 1],
          mark.heights[j] - mark.heights[j - 1], mark.blends[j - 1], mark.blends[j] - mark.blends[j - 1]], (j - 1) * 9);
      }
    }
  });
  // Finite coordinates can still have an overflowing span. A single coarse
  // cell preserves the sampler's behaviour without an unbounded allocation.
  if (!Number.isFinite(x1 - x0) || !Number.isFinite(y1 - y0)) {
    const index = { boxes, lines, x0, y0, x1, y1, invStep: 0, cols: 1, cells: [marks.map((_, i) => i)] };
    reachIndices.set(marks, index); return index;
  }
  // Bound index memory even for very long survey lines; ordinary yards use 4 ft cells.
  const step = Math.max(4, (x1 - x0) / 64, (y1 - y0) / 64);
  const invStep = 1 / step, cols = Math.floor((x1 - x0) * invStep) + 1;
  const cells = new Array(cols * (Math.floor((y1 - y0) * invStep) + 1)).fill(null);
  for (let i = 0; i < marks.length; i++) {
    const k = i * 4;
    for (let x = Math.floor((boxes[k] - x0) * invStep); x <= Math.floor((boxes[k + 2] - x0) * invStep); x++)
      for (let y = Math.floor((boxes[k + 1] - y0) * invStep); y <= Math.floor((boxes[k + 3] - y0) * invStep); y++) {
        const key = y * cols + x;
        let list = cells[key]; if (!list) cells[key] = list = [];
        list.push(i);
      }
  }
  const index = { boxes, lines, x0, y0, x1, y1, invStep, cols, cells };
  reachIndices.set(marks, index); return index;
}

export function applyGradeMarks(marks, x, y, height) {
  if (!marks?.length) return height;
  const index = reachIndices.get(marks) || reachIndex(marks);
  if (y < index.y0 || y > index.y1 || x < index.x0 || x > index.x1) return height;
  const list = index.cells[((y - index.y0) * index.invStep | 0) * index.cols + ((x - index.x0) * index.invStep | 0)];
  if (!list) return height;
  return applyIndexed(marks, list, index.boxes, index.lines, x, y, height);
}

// Keep the union rejection small enough for hot groundAt callers to inline.
function applyIndexed(marks, list, boxes, lines, x, y, height) {
  for (let j = 0; j < list.length; j++) {
    const k = list[j], box = k * 4;
    if (x < boxes[box] || x > boxes[box + 2] || y < boxes[box + 1] || y > boxes[box + 3]) continue;
    const mark = marks[k], points = mark.points, heights = mark.heights, blends = mark.blends;
    if (mark.kind === 'point') {
      const dx = x - points[0][0], dy = y - points[0][1], width = blends[0];
      // Conservative squared screen avoids hypot outside the circular reach.
      // The margin leaves boundary rounding to the original exact calculation.
      if (dx * dx + dy * dy > width * width * (1 + 1e-14)) continue;
      const d = Math.hypot(dx, dy);
      if (d < width) height += smooth(1 - d / width) * (heights[0] - height);
      continue;
    }
    let band = 0, total = 0, weighted = 0, boundary = Infinity, boundaryHeight = 0;
    const segments = lines[k];
    for (let i = 0; i < segments.length; i += 9) {
      const ax = segments[i], ay = segments[i + 1], dx = segments[i + 2], dy = segments[i + 3], length2 = segments[i + 4];
      const t = length2 ? Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / length2)) : 0;
      const qx = x - ax - t * dx, qy = y - ay - t * dy, width = segments[i + 7] + t * segments[i + 8];
      if (qx * qx + qy * qy > width * width * (1 + 1e-14)) continue;
      const d = Math.hypot(qx, qy);
      if (d >= width) continue;
      const h = segments[i + 5] + t * segments[i + 6], w = smooth(1 - d / width);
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
