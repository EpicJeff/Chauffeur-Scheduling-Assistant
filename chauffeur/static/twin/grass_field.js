// Camera-centred lawn: the shared contract (docs/design/grass-camera-lod.md).
// Pure numbers, no three.js. The CPU side (block culling, stats, tests) and the
// vertex shader (GRASS_FIELD_GLSL) must agree exactly, so every hash here is
// uint32 arithmetic that GLSL ES 3.00 reproduces bit for bit.
//
// Units are plan feet in the yard's local frame: x east, y north (three's z is -y).
//
// The lattice: level-0 cells of size cell0 = sqrt(bladesPerClump / density), indexed
// from the field origin so indices are never negative. Each cell holds one clump
// with a seed in [0, 1). A clump draws while seed < keep(d), keep = min(1, (near/d)^2),
// so clumps per area fall as 1/d^2 past `near` and the survivors widen by
// 1/sqrt(keep) to hold the cover. Seeds are hierarchical: a cell whose indices are
// both multiples of 2^k (and not 2^(k+1)) gets a seed in [4^-(k+1), 4^-k), so the
// clumps alive at d are exactly a lattice of spacing 2^level(d) and level L only has
// to walk every 2^L-th cell. Membership switches only where the clump's scale is
// already zero, so ring boundaries never pop.

// Blades per sq ft at the camera.
export const LAWN_DENSITY_DEFAULT = 600, LAWN_DENSITY_MIN = 25, LAWN_DENSITY_MAX = 5000;
// Blade width in millimetres; the slider is logarithmic between these.
export const WIDTH_MM_MIN = .5, WIDTH_MM_MAX = 12;
// Each type's natural blade width (mm), the default when width_mm is unset.
export const SPECIES_WIDTH_MM = {
  kentucky_bluegrass: 3, perennial_ryegrass: 3, fine_fescue: 1, tall_fescue: 6,
  bermuda: 2, zoysia: 3, st_augustine: 9, centipede: 4,
};
export const WARM_SEASON_SPECIES = ['bermuda', 'zoysia', 'st_augustine', 'centipede'];
// Radii per tier (plan feet): full density inside `near`, no blades past `far`.
// The tier never caps near density.
export const FIELD_TIERS = {
  medium: {near: 8, far: 90},
  high: {near: 12, far: 140},
  max: {near: 16, far: 200},
};
// Cells per block side; a level draws whole blocks, CPU-culled each frame.
export const BLOCK_CELLS = 16;
// Deepest lattice level; the seed hierarchy stops here.
export const LEVEL_MAX = 7;
// Survivors never widen past this (tuned in the look pass).
export const FIELD_MAX_WIDEN = 6;
// Scale fades from 0 at keep = seed to 1 at keep = seed * FADE_RATIO.
export const FADE_RATIO = 1.3;
// Blades shrink to nothing over the last share of `far`.
export const FAR_FADE = .15;
const FT_MM = 304.8;

// --- Look values -----------------------------------------------------------

const finite = v => typeof v === 'number' && Number.isFinite(v);
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

// Old stored lawn looks used density (share 0.25..1 of the tier grid) and scale
// (blade width gain 0.5..2). Returns the values with those replaced by
// blades_per_sqft and width_mm; values already in the new units win.
export function migrateLawnLook(values) {
  if (!values || typeof values !== 'object' || Array.isArray(values)) return values;
  const out = {...values};
  if (finite(out.density) && !finite(out.blades_per_sqft))
    out.blades_per_sqft = clamp(Math.round(out.density * LAWN_DENSITY_DEFAULT), LAWN_DENSITY_MIN, LAWN_DENSITY_MAX);
  if (finite(out.scale) && !finite(out.width_mm))
    out.width_mm = clamp(Math.round(out.scale * speciesWidthMm(out.type) * 100) / 100, WIDTH_MM_MIN, WIDTH_MM_MAX);
  delete out.density; delete out.scale;
  return out;
}

// Old preset names still stored on some plans (yard_look_fields.json aliases).
const LEGACY_TYPES = { lawn: 'kentucky_bluegrass', fine: 'fine_fescue', thick: 'st_augustine', meadow: 'perennial_ryegrass', tall: 'tall_fescue' };
export function speciesWidthMm(type) {
  return SPECIES_WIDTH_MM[LEGACY_TYPES[type] ?? type] ?? SPECIES_WIDTH_MM.kentucky_bluegrass;
}
export function lawnDensity(look) {
  return finite(look?.blades_per_sqft) ? clamp(look.blades_per_sqft, LAWN_DENSITY_MIN, LAWN_DENSITY_MAX) : LAWN_DENSITY_DEFAULT;
}
// Auto follows the device tier; low never draws blades. Tolerant stored reads
// fall back per handle, while the save contract requires an explicit pair.
export function lawnRadii(look, tier) {
  const defaults = FIELD_TIERS[tier];
  if (!defaults) return null;
  const near = finite(look?.blades_near_ft) ? Math.round(clamp(look.blades_near_ft, 2, 200) * 10) / 10 : defaults.near;
  const far = finite(look?.blades_far_ft) ? Math.round(clamp(look.blades_far_ft, 10, 1000) * 10) / 10 : defaults.far;
  // Round the minimum gap outward; epsilon avoids raising exact decimal steps.
  return {near, far: Math.max(far, Math.ceil(near * 15 - 1e-9) / 10)};
}
export function lawnWidthMm(look) {
  return finite(look?.width_mm) ? clamp(look.width_mm, WIDTH_MM_MIN, WIDTH_MM_MAX) : speciesWidthMm(look?.type);
}
// The species clump's drawn blade width (mm) at width gain 1: its widest row, both sides.
export function speciesNativeWidthMm(species) {
  return Math.max(...species.rows.map(row => row[1])) * 2 * FT_MM;
}
// The width gain the shader applies (grassLook.y) so blades draw at widthMm.
export function widthGain(species, widthMm) {
  return widthMm / speciesNativeWidthMm(species);
}
// Log slider position 0..1 <-> value, for density and width alike.
export const toSlider = (value, min, max) => Math.log(clamp(value, min, max) / min) / Math.log(max / min);
export const fromSlider = (t, min, max) => min * Math.pow(max / min, clamp(t, 0, 1));

// --- Lattice ---------------------------------------------------------------

// Level-0 cell size (feet) holding one clump of bladesPerClump at this density.
export function cellSize(density, bladesPerClump) {
  return Math.sqrt(bladesPerClump / clamp(density, LAWN_DENSITY_MIN, LAWN_DENSITY_MAX));
}

// box: the field's plan extent {x0, y0, x1, y1} (lot plus skirt), feet.
// Returns everything both sides need for a build; levels cover [inner, outer).
export function fieldLayout({box, density, bladesPerClump, tier, near: nearOverride, far: farOverride}) {
  const radii = lawnRadii({blades_near_ft: nearOverride, blades_far_ft: farOverride}, tier);
  if (!radii) return null;
  const cell0 = cellSize(density, bladesPerClump), {near, far} = radii;
  const levels = [];
  for (let L = 0; L <= LEVEL_MAX; L++) {
    const inner = L ? near * 2 ** L : 0;
    if (inner >= far) break;
    const outer = L === LEVEL_MAX ? far : Math.min(far, near * 2 ** (L + 1));
    const stride = 2 ** L, block = BLOCK_CELLS * stride * cell0;
    levels.push({level: L, stride, cell: cell0 * stride, block, inner, outer});
  }
  return {origin: [box.x0, box.y0], cells: [Math.ceil((box.x1 - box.x0) / cell0), Math.ceil((box.y1 - box.y0) / cell0)],
    cell0, near, far, bladesPerClump, levels};
}

const u32 = n => n >>> 0;
export function mix32(x) {
  x = u32(x); x ^= x >>> 16; x = u32(Math.imul(x, 0x7feb352d));
  x ^= x >>> 15; x = u32(Math.imul(x, 0x846ca68b)); x ^= x >>> 16;
  return x;
}
// 24 bits to a float in [0, 1): exact in float32, so the shader agrees.
const unit = h => (h >>> 8) / 16777216;
// Per-cell hash; `channel` picks independent streams (seed, jitter x, jitter y, turn, height).
export function cellHash(ix, iy, salt, channel) {
  return unit(mix32(u32(Math.imul(ix, 0x8da6b343)) ^ mix32(u32(Math.imul(iy, 0xd8163841)) ^ mix32(u32(salt) + channel))));
}
// How many times both indices divide by 2, capped at LEVEL_MAX.
export function cellLevel(ix, iy) {
  const both = u32(ix | iy);
  let k = 0;
  while (k < LEVEL_MAX && !((both >>> k) & 1)) k++;
  return k;
}
export function cellSeed(ix, iy, salt) {
  const k = cellLevel(ix, iy), u = cellHash(ix, iy, salt, 0);
  return k === LEVEL_MAX ? u * 4 ** -LEVEL_MAX : 4 ** -(k + 1) * (1 + 3 * u);
}
// Clump root in plan feet, jittered inside its level-0 cell (as today's .2 + .6r).
export function cellRoot(layout, ix, iy, salt) {
  return [layout.origin[0] + (ix + .2 + .6 * cellHash(ix, iy, salt, 1)) * layout.cell0,
    layout.origin[1] + (iy + .2 + .6 * cellHash(ix, iy, salt, 2)) * layout.cell0];
}
// Clump yaw (radians) and height gain (today's .68 + .42s).
export function cellTurn(ix, iy, salt) { return cellHash(ix, iy, salt, 3) * Math.PI * 2; }
export function cellHeight(ix, iy, salt) { return .68 + .42 * cellHash(ix, iy, salt, 4); }

export function keepAt(distance, near) {
  return distance <= near ? 1 : (near / distance) ** 2;
}
export function widenAt(keep) {
  return Math.min(FIELD_MAX_WIDEN, 1 / Math.sqrt(keep));
}
export function levelAt(distance, near) {
  return distance < near ? 0 : Math.min(LEVEL_MAX, Math.floor(Math.log2(distance / near)));
}
const smooth = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
// Clump scale 0..1 at this 3D distance (feet); the shader computes the same.
export function clumpScale(seed, distance, near, far) {
  const keep = keepAt(distance, near);
  return smooth(seed, Math.max(seed * FADE_RATIO, seed + 1e-6), keep) * (1 - smooth(far * (1 - FAR_FADE), far, distance));
}
// Each clump is drawn by exactly one level: the one whose ring holds its distance.
export const ringOwns = (ring, distance) => distance >= ring.inner && distance < ring.outer;
// Whether level L walks this cell at all.
export const inLevel = (ix, iy, level) => cellLevel(ix, iy) >= level;

// Visible blocks of one level. cam: {x, y} plan feet, `lift`, the smallest
// camera-to-root vertical offset for outer reach, and optional `liftMax`, the
// largest offset for inner skips (defaults to lift). inView(x0, y0, x1, y1)
// is the caller's frustum test on the block's plan rectangle. When `out`
// (Int32Array or Float32Array) is given, writes [ix0, iy0, ...] pairs into it
// and returns the pair count without allocating; otherwise returns a new array.
export function levelBlocks(layout, level, cam, inView = () => true, out = null) {
  const {origin, cells, cell0} = layout, {stride, block, inner, outer} = layout.levels[level];
  const span = BLOCK_CELLS * stride;
  const typed = out instanceof Int32Array || out instanceof Float32Array;
  const res = typed ? null : [];
  const maxPairs = typed ? (out.length >> 1) : 0;
  let count = 0;
  const lift = Math.max(0, cam.lift || 0), lift2 = lift ** 2;
  const liftMax2 = Math.max(lift, cam.liftMax ?? lift) ** 2;
  if (lift2 >= outer * outer) return typed ? 0 : res;
  const reach = Math.sqrt(outer * outer - lift2);
  const bx0 = Math.max(0, Math.floor((cam.x - reach - origin[0]) / block)), bx1 = Math.min(Math.ceil(cells[0] / span) - 1, Math.floor((cam.x + reach - origin[0]) / block));
  const by0 = Math.max(0, Math.floor((cam.y - reach - origin[1]) / block)), by1 = Math.min(Math.ceil(cells[1] / span) - 1, Math.floor((cam.y + reach - origin[1]) / block));
  for (let bx = bx0; bx <= bx1; bx++) for (let by = by0; by <= by1; by++) {
    const x0 = origin[0] + bx * block, y0 = origin[1] + by * block, x1 = x0 + block, y1 = y0 + block;
    const dx = Math.max(x0 - cam.x, 0, cam.x - x1), dy = Math.max(y0 - cam.y, 0, cam.y - y1);
    const near2 = dx * dx + dy * dy + lift2;
    if (near2 >= outer * outer) continue;
    // Farthest corner inside the inner radius: every cell belongs to a finer level.
    const fx = Math.max(cam.x - x0, x1 - cam.x), fy = Math.max(cam.y - y0, y1 - cam.y);
    if (inner && fx * fx + fy * fy + liftMax2 < inner * inner) continue;
    if (!inView(x0, y0, x1, y1)) continue;
    if (typed) {
      if (count < maxPairs) {
        out[count * 2] = bx * span;
        out[count * 2 + 1] = by * span;
        count++;
      }
    } else {
      res.push(bx * span, by * span);
    }
  }
  return typed ? count : res;
}

// The shader side of the same contract. Inputs: the block corner and stride
// (level-0 cells) from the per-block attribute, gl_InstanceID, the salt, cell0
// and origin uniforms. Mirrors cellHash/cellLevel/cellSeed/cellRoot/clumpScale.
export const GRASS_FIELD_GLSL = `
uint grassMix(uint x){x^=x>>16u;x*=0x7feb352du;x^=x>>15u;x*=0x846ca68bu;x^=x>>16u;return x;}
float grassUnit(uint h){return float(h>>8u)/16777216.0;}
float grassCellHash(uvec2 c,uint salt,uint channel){
  return grassUnit(grassMix((c.x*0x8da6b343u)^grassMix((c.y*0xd8163841u)^grassMix(salt+channel))));
}
int grassCellLevel(uvec2 c){
  uint both=c.x|c.y;int k=0;
  for(int i=0;i<${LEVEL_MAX};i++){if(((both>>uint(i))&1u)!=0u)break;k++;}
  return k;
}
float grassCellSeed(uvec2 c,uint salt){
  int k=grassCellLevel(c);float u=grassCellHash(c,salt,0u);
  return k==${LEVEL_MAX}?u*pow(4.0,-${LEVEL_MAX}.0):pow(4.0,-float(k+1))*(1.0+3.0*u);
}
// Level-0 cell of this instance: block corner + (local x, local y) * stride.
uvec2 grassCell(vec3 block,int instance){
  int local=instance%${BLOCK_CELLS * BLOCK_CELLS};
  return uvec2(uint(block.x)+uint(local%${BLOCK_CELLS})*uint(block.z),uint(block.y)+uint(local/${BLOCK_CELLS})*uint(block.z));
}
vec2 grassCellRoot(uvec2 c,uint salt,vec2 origin,float cell0){
  return origin+(vec2(c)+.2+.6*vec2(grassCellHash(c,salt,1u),grassCellHash(c,salt,2u)))*cell0;
}
float grassClumpScale(float seed,float distance,float near,float far){
  float keep=distance<=near?1.0:(near/distance)*(near/distance);
  return smoothstep(seed,max(seed*${FADE_RATIO.toFixed(2)},seed+1e-6),keep)*(1.0-smoothstep(far*${(1 - FAR_FADE).toFixed(2)},far,distance));
}
// This level's ring owns the clump: [inner, outer), so a boundary clump draws once.
float grassRingOwns(float distance,float inner,float outer){return step(inner,distance)*(1.0-step(outer,distance));}
`;
