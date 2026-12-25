import { fixScale, fixTurnRadians } from './model_parts.js';

export const METRES_PER_FOOT = .3048;

export function objectScale(piece) {
  const [x, y, z] = piece.scale_axes || [1, 1, 1], scale = piece.scale ?? 1;
  return [x * scale * (piece.mirror_x ? -1 : 1), y * scale, z * scale * (piece.mirror_y ? -1 : 1)];
}

export const fixtureScale = fixture => (fixture.scale_axes || [1, 1, 1]).map(axis => axis * (fixture.scale ?? 1));

export function openingScale(width, height, size) {
  const x = width / size[0], y = height / size[1];
  return [x, y, (x + y) / 2];
}

export function bedModelScale([width, depth, height], size) {
  return [width, height, depth].map((feet, i) => feet / Math.max(.01, size[i]));
}

// Size recorded by the library is in the original, unturned authoring frame.
export function fixedModelSize(record) {
  const size = record?.size;
  if (!Array.isArray(size) || size.length !== 3 || !size.every(axis => Number.isFinite(axis) && axis >= 0)) return null;
  const scale = fixScale(record.fix, size);
  const swap = [90, 270].includes(record.fix?.turn);
  return [size[swap ? 2 : 0] * scale, size[1] * scale, size[swap ? 0 : 2] * scale];
}

export function fireboxHeight(parsed, firebox) {
  const raised = parsed.hearth ? Math.max(1.5, parsed.hearth.raise_in) / 12 : 0;
  return Math.max(0, Math.min(parsed.surround_ft - raised, firebox.height_ft));
}

export function yardFireboxDimensions(piece, parsed, defaults) {
  const clamp = (n,lo,hi,fallback) => Number.isFinite(n) ? Math.min(hi,Math.max(lo,n)) : fallback;
  const height = clamp(piece.height_ft,4,12,7), depth = clamp(piece.depth_ft,2,6,3);
  const {fireboxMarginFt:margin,fireboxDepthFt,backFt} = defaults;
  return {height,depth,firebox:{
    width_ft:Math.min(parsed.firebox.width_in/12,parsed.width_ft-2*margin),
    height_ft:Math.min(parsed.firebox.height_in/12,height-margin),
    depth_ft:Math.min(fireboxDepthFt,depth-backFt),
  }};
}

export function fireboxScale(widthFt, heightFt, depthFt, size, [width, height, depth]) {
  const scale = [];
  scale[width] = widthFt / size[width];
  scale[height] = heightFt / size[height];
  scale[depth] = Math.min(scale[width], scale[height], depthFt / Math.max(1e-5, size[depth]));
  return scale;
}

const dot = (a,b) => a[0]*b[0] + a[1]*b[1] + a[2]*b[2];
const cross = (a,b) => [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]];
const unit = v => { const length = Math.hypot(...v) || 1; return v.map(n => n / length); };

// Same shortest rotation as mountTransform before applying the fitted scale.
export function fireboxAxes(frame, record) {
  const mount = record?.anchors?.find(anchor => anchor.kind === 'mount');
  const turn = fixTurnRadians(record?.fix), c = Math.cos(turn), s = Math.sin(turn);
  const [x,y,z] = mount ? mount.dir : [0,0,-1];
  const from = mount ? unit([x*c+z*s,y,z*c-x*s]) : [0,0,-1];
  const to = unit([-frame.inward[0],0,frame.inward[1]]);
  let w = 1 + dot(from,to), vector = cross(from,to);
  if (w < 1e-8) {
    w = 0;
    vector = Math.abs(from[0]) > Math.abs(from[2]) ? [-from[1],from[0],0] : [0,-from[2],from[1]];
  }
  const length = Math.hypot(w,...vector);
  const q = vector.map(n => n / length);
  w /= length;
  const openings = [unit([frame.axis[0],0,-frame.axis[1]]),[0,1,0],to];
  const alignments = [[1,0,0],[0,1,0],[0,0,1]].flatMap((axis,copy) => {
    const twice = cross(q,axis).map(n => 2*n);
    const correction = cross(q,twice);
    const rotated = axis.map((n,i) => n + w*twice[i] + correction[i]);
    return openings.map((opening,index) => ({copy,index,score:Math.abs(dot(rotated,opening))}));
  }).sort((a,b) => b.score-a.score);
  const axes = [];
  for (const {copy,index} of alignments) if (axes[index] == null && !axes.includes(copy)) axes[index] = copy;
  return axes;
}
