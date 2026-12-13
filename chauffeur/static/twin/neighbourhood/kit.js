// Style kits: the one spec every neighbour house is built from (design
// revision 4). A kit is plain JSON. Library kits live in ./kits/<id>.json; the
// style read and photo reads produce the same shape. houseFromKit turns a kit
// plus one map footprint and a seed into a resolved house spec that types.js
// (task 24) turns into a twin plan. Feet throughout. The spec's frame is the
// footprint's front-aligned bounding box centred on 0: x along the street,
// the street at -y (front = y0), back = y1.
//
// Picks:   [[value, weight], ...], weights >= 0 with a positive sum.
// Ranges:  [min, max] with min <= max.
// Chances: a number in 0..1.
// palette.jitter: the largest lightness change per colour, 0..0.2 (0.06 = 6%).
// Version 2 (design revision 5) replaces main + parts with compositions of
// volumes; version 1 kits still validate and upgradeKit turns them into v2.
export const KIT_VERSION = 2;
export const KIT_SOURCES = ['library', 'street', 'house', 'plan'];
export const ROOF_FORMS = ['gable', 'hip', 'shed', 'flat', 'gambrel', 'saltbox'];
export const PART_ROLES = ['wing', 'garage', 'ell', 'projection', 'porch', 'bay', 'dormer'];
// Where a part sits on the main block's bounding box.
export const PART_SIDES = ['left', 'right', 'front', 'back', 'front-left', 'front-right', 'back-left', 'back-right'];
// Kit material keys. types.js maps each to a library material id; a key whose
// library entry is missing falls back to WALL_FALLBACK / ROOF_FALLBACK.
export const WALL_MATERIALS = ['brick', 'stone', 'stucco', 'lap_siding', 'board_and_batten', 'shingle_siding', 'plaster'];
export const ROOF_MATERIALS = ['asphalt_shingle', 'clay_tile', 'standing_seam', 'slate'];
export const WALL_FALLBACK = 'plaster';
export const ROOF_FALLBACK = 'standing_seam';
export const SPLITS = ['none', 'sill', 'storey'];
export const GRIDS = ['none', 'two_over_two', 'six_over_six', 'prairie', 'top_only'];
export const SHUTTER_STYLES = ['louvred', 'panel'];
export const DOOR_PLACES = ['centre', 'offset', 'side'];
export const DOOR_STYLES = ['panel', 'glass', 'craftsman', 'flush'];
export const GARAGE_STYLES = ['panel', 'carriage', 'flush'];
export const CHIMNEY_PLACES = ['ridge', 'end_wall', 'side_wall'];
export const PORCH_KINDS = ['stoop', 'shed', 'full_width', 'wrap', 'portico'];
export const DORMER_FORMS = ['gable', 'shed', 'hip'];
export const MAX_PARTS = 3;
// Kit v2 volumes. A composition is a row of FRONT volumes left to right along
// the street (relative widths, normalised to the frontage after the roll) plus
// up to 2 BACK volumes, each attached behind one front volume. Volumes never
// overlap by construction. Exactly one front volume is the main.
export const VOLUME_ROLES = ['main', 'wing', 'garage', 'ell', 'projection', 'connector'];
export const BACK_ALIGNS = ['left', 'right', 'centre'];
export const MAX_VOLUMES = 4;
export const MAX_COMPOSITIONS = 4;
// How far a volume may stand forward of the main face or past the footprint's
// back, in feet: min(STEP_OUT_FT, STEP_OUT_DEPTH * footprint depth).
export const STEP_OUT_FT = 8;
export const STEP_OUT_DEPTH = 0.2;
// A fitted house keeps the footprint's area within this fraction.
export const AREA_TOLERANCE = 0.15;

const finite = v => typeof v === 'number' && Number.isFinite(v);
const hex = v => typeof v === 'string' && /^#[0-9a-f]{6}$/i.test(v);
const chance = v => finite(v) && v >= 0 && v <= 1;
const range = (r, lo = 0, hi = Infinity) => Array.isArray(r) && r.length === 2 && r.every(finite)
  && r[0] <= r[1] && r[0] >= lo && r[1] <= hi;
const pick = (p, valid) => Array.isArray(p) && p.length > 0
  && p.every(e => Array.isArray(e) && e.length === 2 && valid(e[0]) && finite(e[1]) && e[1] >= 0)
  && p.reduce((n, e) => n + e[1], 0) > 0;
const oneOf = list => v => list.includes(v);
const storeys = v => [1, 1.5, 2, 2.5, 3].includes(v);

function roofProblems(r, where, bad) {
  if (!r || typeof r !== 'object') return bad(where + '.roof');
  if (!pick(r.form, oneOf(ROOF_FORMS))) bad(where + '.roof.form');
  if (!pick(r.ridge, oneOf(['along', 'across']))) bad(where + '.roof.ridge');
  if (!range(r.pitch, 0, 24)) bad(where + '.roof.pitch');
  if (!range(r.eave_ft, 0, 4)) bad(where + '.roof.eave_ft');
}

// The names of a kit's broken parts (empty when valid).
export function kitProblems(kit) {
  const errors = [], bad = m => errors.push(m);
  if (!kit || typeof kit !== 'object') return ['not an object'];
  if (kit.version !== 1 && kit.version !== KIT_VERSION) bad('version');
  if (typeof kit.id !== 'string' || !/^[a-z0-9_-]{1,48}$/.test(kit.id)) bad('id');
  if (typeof kit.name !== 'string' || !kit.name.trim() || kit.name.length > 60) bad('name');
  if (!kit.source || !KIT_SOURCES.includes(kit.source.kind)) bad('source');
  if (kit.version === KIT_VERSION) compositionProblems(kit.compositions, bad);
  else v1Problems(kit, bad);
  sharedProblems(kit, bad);
  return errors;
}

// Kit v2 composition:
// {weight > 0, mirror: chance (flip left/right per lot),
//  front: [{role, chance (main: 1), width: [0.05..1] relative, setback_ft:
//           [-16..40] behind the main face (main: [0, 0]; negative = forward),
//           depth: [0.1..1] of the footprint depth, storeys, floor_ft: [0..6],
//           roof, side_entry: chance (garage only, optional)}],
//  back:  [{role, chance, behind: front index, align: pick of BACK_ALIGNS,
//           width: [0.2..1] of that front volume, depth: [0.1..1], storeys,
//           floor_ft, roof}]}   (back optional, at most 2; 4 volumes in all)
function volumeProblems(v, where, bad, back) {
  if (!v || typeof v !== 'object' || !VOLUME_ROLES.includes(v.role)) return bad(where + '.role');
  if (!chance(v.chance)) bad(where + '.chance');
  if (!range(v.depth, 0.1, 1)) bad(where + '.depth');
  if (!pick(v.storeys, storeys)) bad(where + '.storeys');
  if (!range(v.floor_ft ?? [0, 0], 0, 6)) bad(where + '.floor_ft');
  roofProblems(v.roof, where, bad);
  if (back) {
    if (!pick(v.align, oneOf(BACK_ALIGNS))) bad(where + '.align');
    if (!range(v.width, 0.2, 1)) bad(where + '.width');
  } else {
    if (!range(v.width, 0.05, 1)) bad(where + '.width');
    if (!range(v.setback_ft, -16, 40)) bad(where + '.setback_ft');
    if (v.side_entry !== undefined && (!chance(v.side_entry) || v.role !== 'garage')) bad(where + '.side_entry');
  }
}
function compositionProblems(list, bad) {
  if (!Array.isArray(list) || !list.length || list.length > MAX_COMPOSITIONS) return bad('compositions');
  list.forEach((c, i) => {
    const w = 'compositions.' + i;
    if (!c || !finite(c.weight) || c.weight <= 0) bad(w + '.weight');
    if (!chance(c?.mirror)) bad(w + '.mirror');
    const front = c?.front, back = c?.back ?? [];
    if (!Array.isArray(front) || !front.length || !Array.isArray(back) || back.length > 2
        || front.length + back.length > MAX_VOLUMES) return bad(w + '.volumes');
    front.forEach((v, j) => volumeProblems(v, w + '.front.' + j, bad, false));
    back.forEach((v, j) => {
      volumeProblems(v, w + '.back.' + j, bad, true);
      if (!Number.isInteger(v?.behind) || !front[v.behind]) bad(w + '.back.' + j + '.behind');
      if (v?.role === 'main') bad(w + '.back.' + j + '.role');
    });
    const mains = front.filter(v => v?.role === 'main');
    if (mains.length !== 1 || mains[0].chance !== 1
        || !(mains[0].setback_ft?.[0] === 0 && mains[0].setback_ft?.[1] === 0)) bad(w + '.main');
  });
}

function v1Problems(kit, bad) {
  const m = kit.main;
  if (!m || typeof m !== 'object') bad('main');
  else {
    if (!pick(m.storeys, storeys)) bad('main.storeys');
    roofProblems(m.roof, 'main', bad);
  }
  if (!Array.isArray(kit.parts) || kit.parts.length > 8) bad('parts');
  else kit.parts.forEach((p, i) => {
    const w = 'parts.' + i;
    if (!PART_ROLES.includes(p?.role)) return bad(w + '.role');
    if (!chance(p.chance)) bad(w + '.chance');
    if (!pick(p.side, oneOf(PART_SIDES))) bad(w + '.side');
    // Fractions of the footprint's width (along the street) and depth.
    if (!range(p.width, 0.05, 1) || !range(p.depth, 0.05, 1)) bad(w + '.size');
    if (!pick(p.storeys, storeys)) bad(w + '.storeys');
    if (p.role !== 'porch') roofProblems(p.roof, w, bad);
  });
}

function sharedProblems(kit, bad) {
  const c = kit.cladding;
  if (!c || !pick(c.lower, oneOf(WALL_MATERIALS)) || !pick(c.split, oneOf(SPLITS))
      || (c.upper !== null && !pick(c.upper, oneOf(WALL_MATERIALS))) || !chance(c.front_only)) bad('cladding');
  if (!pick(kit.roof_material, oneOf(ROOF_MATERIALS))) bad('roof_material');
  const o = kit.openings, win = o?.window, door = o?.door, gar = o?.garage;
  if (!win || !range(win.width_ft, 1, 8) || !range(win.height_ft, 1, 8) || !range(win.spacing_ft, 3, 30)
      || !pick(win.grid, oneOf(GRIDS)) || !chance(win.shutters) || !pick(win.shutter_style, oneOf(SHUTTER_STYLES))
      || !chance(win.paired)) bad('openings.window');
  if (!door || !pick(door.place, oneOf(DOOR_PLACES)) || !pick(door.style, oneOf(DOOR_STYLES))) bad('openings.door');
  if (!gar || !chance(gar.chance) || !pick(gar.doors, v => [1, 2, 3].includes(v)) || !range(gar.width_ft, 8, 20)
      || !pick(gar.style, oneOf(GARAGE_STYLES))) bad('openings.garage');
  const f = kit.features, ch = f?.chimney, po = f?.porch, dm = f?.dormers;
  if (!ch || !chance(ch.chance) || !pick(ch.place, oneOf(CHIMNEY_PLACES)) || !pick(ch.material, oneOf(WALL_MATERIALS))) bad('features.chimney');
  if (!po || !chance(po.chance) || !pick(po.kind, oneOf(PORCH_KINDS)) || !range(po.depth_ft, 3, 12)) bad('features.porch');
  if (!dm || !chance(dm.chance) || !range(dm.count, 1, 5) || !pick(dm.form, oneOf(DORMER_FORMS))) bad('features.dormers');
  const pal = kit.palette;
  if (!pal || !Array.isArray(pal.walls) || pal.walls.length < 1 || pal.walls.length > 6 || !pal.walls.every(hex)
      || !['trim', 'door', 'roof'].every(k => Array.isArray(pal[k]) && pal[k].length >= 1 && pal[k].every(hex))
      || !finite(pal.jitter) || pal.jitter < 0 || pal.jitter > 0.2) bad('palette');
}

// A version 1 kit as one version 2 composition (a copy; other versions come
// back unchanged). Side parts become front volumes beside the main (set back
// 2-6 ft unless at least 0.6 deep), front parts stand forward (garage 2-6 ft,
// others 3-8 ft), back parts become back volumes behind the main, and porch
// parts fold into features.porch. Parts offered on both sides give mirror 0.5.
export function upgradeKit(kit) {
  if (!kit || kit.version !== 1) return kit;
  const out = structuredClone(kit), parts = (kit.parts || []).slice(0, MAX_PARTS);
  delete out.main; delete out.parts; out.version = KIT_VERSION;
  const main = {role: 'main', chance: 1, width: [1, 1], setback_ft: [0, 0], depth: [1, 1],
    storeys: kit.main.storeys, floor_ft: [0, 0], roof: kit.main.roof};
  const left = [], right = [], back = [], floor = r => [Math.max(0.1, r[0]), Math.max(0.1, r[1])];
  let either = false;
  for (const p of parts) {
    const sides = p.side.filter(e => e[1] > 0).map(e => e[0]);
    if (p.role === 'porch') {
      out.features.porch = {...out.features.porch, chance: Math.max(out.features.porch.chance, p.chance)};
      continue;
    }
    const role = VOLUME_ROLES.includes(p.role) ? p.role : 'wing';
    if (sides.some(x => x.startsWith('back'))) {
      const align = [...new Set(sides.map(x => x.includes('left') ? 'left' : x.includes('right') ? 'right' : 'centre'))];
      back.push({role, chance: p.chance, behind: 0, align: align.map(a => [a, 1]),
        width: [Math.max(0.2, p.width[0]), Math.max(0.2, p.width[1])], depth: floor(p.depth),
        storeys: p.storeys, floor_ft: [0, 0], roof: p.roof});
      continue;
    }
    const isLeft = sides.some(x => x.includes('left')), isRight = sides.some(x => x.includes('right'));
    either ||= isLeft && isRight;
    const forward = sides.some(x => x.startsWith('front'));
    const v = {role, chance: p.chance, width: p.width,
      setback_ft: forward ? (role === 'garage' ? [-6, -2] : [-8, -3]) : p.depth[0] >= 0.6 ? [0, 0] : [2, 6],
      depth: floor(p.depth), storeys: p.storeys, floor_ft: [0, 0], roof: p.roof};
    if (role === 'garage') v.side_entry = 0;
    (isLeft && !isRight ? left : right).push(v);
  }
  const front = [...left, main, ...right];
  back.forEach(b => { b.behind = left.length; });
  out.compositions = [{weight: 1, mirror: either ? 0.5 : 0, front,
    back: back.slice(0, Math.max(0, MAX_VOLUMES - front.length))}];
  return out;
}

// A kit mix: [{kit: id, weight}] with weights > 0. ids must name known kits.
export function mixProblems(mix, knownIds) {
  if (!Array.isArray(mix) || !mix.length) return ['empty'];
  const errors = [], seen = new Set();
  mix.forEach((e, i) => {
    if (!knownIds.includes(e?.kit)) errors.push('kit ' + i);
    else if (seen.has(e.kit)) errors.push('duplicate ' + i);
    seen.add(e?.kit);
    if (!finite(e?.weight) || e.weight <= 0) errors.push('weight ' + i);
  });
  return errors;
}

// Deterministic 0..1 from a key: FNV-1a, then the murmur3 finaliser, because
// plain FNV skews weighted picks over keys that differ only in their tail.
export function roll(key) {
  let h = 2166136261;
  for (const c of String(key)) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619); }
  h ^= h >>> 16; h = Math.imul(h, 0x85ebca6b); h ^= h >>> 13; h = Math.imul(h, 0xc2b2ae35); h ^= h >>> 16;
  return (h >>> 0) / 4294967296;
}
export function choose(p, key) {
  let v = roll(key) * p.reduce((n, e) => n + e[1], 0);
  for (const [value, weight] of p) if (weight > 0 && (v -= weight) < 0) return value;
  return p.filter(e => e[1] > 0).at(-1)[0];
}
const within = ([a, b], key) => a + (b - a) * roll(key);
const round = (v, step = 0.5) => Math.round(v / step) * step;

// The kit a lot draws from a mix.
export function kitForLot(mix, seed) {
  return choose(mix.map(e => [e.kit, e.weight]), `${seed}|mix`);
}

function jitter(colour, amount, key) {
  if (!amount) return colour.toLowerCase();
  const k = 1 + (roll(key) * 2 - 1) * amount;
  return '#' + [1, 3, 5].map(i => Math.max(0, Math.min(255, Math.round(parseInt(colour.slice(i, i + 2), 16) * k)))
    .toString(16).padStart(2, '0')).join('');
}

function roofFor(spec, key) {
  return {form: choose(spec.form, key + 'form'), ridge: choose(spec.ridge, key + 'ridge'),
    pitch: round(within(spec.pitch, key + 'pitch')), eave_ft: round(within(spec.eave_ft, key + 'eave'), 0.25)};
}

// Part rect on the footprint box [x0, y0, x1, y1], the street at y0.
function placePart(side, w, d, [x0, y0, x1, y1]) {
  const left = side.includes('left'), right = side.includes('right');
  const front = side.startsWith('front'), back = side.startsWith('back');
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
  const px = left ? [x0, x0 + w] : right ? [x1 - w, x1] : [cx - w / 2, cx + w / 2];
  const py = front ? [y0, y0 + d] : back ? [y1 - d, y1] : [cy - d / 2, cy + d / 2];
  return [px[0], py[0], px[1], py[1]];
}

const solidPart = p => !['porch', 'bay', 'dormer'].includes(p.role);
const rectOverlap = (a,b) => Math.max(0,Math.min(a[2],b[2])-Math.max(a[0],b[0]))
  * Math.max(0,Math.min(a[3],b[3])-Math.max(a[1],b[1]));

// Resolve rectangle massing once for both garage eligibility and plan blocks.
// Input specs retain the map box; returned blocks carry their original index.
export function carvedParts(parts) {
  const resolved=parts.map((p,index)=>({...p,rect:p.rect.slice(),index}));
  const main=resolved[0],box=main.rect.slice(),W=box[2]-box[0],D=box[3]-box[1],kept=[main];
  const strip=side=>Math.min(.35*D,...resolved.slice(1).filter(p=>solidPart(p)&&p.side?.startsWith(side)).map(p=>p.rect[3]-p.rect[1]));
  const frontDepth=strip('front'),backDepth=strip('back');
  for(const p of resolved.slice(1)){
    if(!solidPart(p)||!PART_SIDES.includes(p.side)){kept.push(p);continue;}
    const next=main.rect.slice(),front=p.side.startsWith('front'),back=p.side.startsWith('back');
    if(front||back){
      const depth=front?frontDepth:backDepth;
      if(front){p.rect[3]=box[1]+depth;next[1]=Math.max(next[1],p.rect[3]);}
      else {p.rect[1]=box[3]-depth;next[3]=Math.min(next[3],p.rect[1]);}
    }else if(p.rect[3]-p.rect[1]>=.6*D){
      // Side wings/garages reach the street, exposing their own front wall.
      const depth=p.rect[3]-p.rect[1];p.rect[1]=box[1];p.rect[3]=box[1]+depth;
      if(p.side==='left')next[0]=Math.max(next[0],p.rect[2]);
      else next[2]=Math.min(next[2],p.rect[0]);
    }else continue;
    if(next[2]-next[0]<.5*W-1e-6||next[3]-next[1]<.5*D-1e-6)continue;
    main.rect=next;kept.push(p);
  }
  // Parts on one facade share its shallowest depth (at most 35%), keeping
  // every projection attached without expanding any part's requested area.
  return kept;
}

// footprint: {width_ft, depth_ft} of the front-aligned bounding box.
// Returns the resolved house spec (HOUSE_SPEC_FIELDS) or null for a footprint
// too small to hold a house (under 12 x 12 ft).
export function houseFromKit(kit, footprint, seed) {
  const W = footprint.width_ft, D = footprint.depth_ft;
  if (!(W >= 12 && D >= 12)) return null;
  const key = `${seed}|${kit.id}|`;
  const box = [-W / 2, -D / 2, W / 2, D / 2];
  const main = {role: 'main', rect: box.slice(), storeys: choose(kit.main.storeys, key + 'storeys'),
    roof: roofFor(kit.main.roof, key + 'main.')};
  const parts = [], taken = new Set();
  kit.parts.forEach((p, i) => {
    if (parts.length >= MAX_PARTS || roll(key + 'part' + i) >= p.chance) return;
    const side = choose(p.side, key + 'side' + i);
    // One part per side, and a porch only on a front side.
    if (taken.has(side) || (p.role === 'porch' && !side.startsWith('front'))) return;
    const w = round(within(p.width, key + 'w' + i) * W), d = round(within(p.depth, key + 'd' + i) * D);
    if (w < 6 || d < 4) return;
    taken.add(side);
    const rect = placePart(side, w, d, box);
    if(p.role!=='porch'&&parts.some(q=>q.role!=='porch'&&rectOverlap(q.rect,rect)>.01*Math.min(
      (q.rect[2]-q.rect[0])*(q.rect[3]-q.rect[1]),w*d)))return;
    parts.push({role: p.role, side, rect, storeys: Math.min(choose(p.storeys, key + 'ps' + i), main.storeys),
      roof: p.role === 'porch' ? null : roofFor(p.roof, key + 'part' + i + '.')});
  });
  // Garage doors (width_ft each, 2 ft piers) sit in a garage part (garage.part
  // indexes the spec's parts, main first), or in a
  // main block wide enough to hold them; otherwise the house has none.
  const fitted=carvedParts([main,...parts]),g = kit.openings.garage, garagePart = fitted.find(p => p.role === 'garage');
  const doors = choose(g.doors, key + 'gdoors'), gw = round(within(g.width_ft, key + 'gwidth'));
  const garage = (garagePart || roll(key + 'garage') < g.chance) && (garagePart
    ? garagePart.rect[2] - garagePart.rect[0] : fitted[0].rect[2]-fitted[0].rect[0]) >= doors * gw + (doors + 1) * 2
    ? {doors, width_ft: gw, style: choose(g.style, key + 'gstyle'), part: garagePart ? garagePart.index : null}
    : null;
  const c = kit.cladding, lower = choose(c.lower, key + 'lower');
  const split = choose(c.split, key + 'split');
  const win = kit.openings.window, ch = kit.features.chimney, po = kit.features.porch, dm = kit.features.dormers;
  const pal = kit.palette, colour = (list, role) => jitter(list[Math.floor(roll(key + role) * list.length)], pal.jitter, key + role + 'j');
  return {
    kit: kit.id, seed: String(seed), width_ft: W, depth_ft: D,
    parts: [main, ...parts],
    cladding: {lower, upper: split === 'none' || c.upper === null ? lower : choose(c.upper, key + 'upper'),
      split, front_only: roll(key + 'front_only') < c.front_only},
    roof_material: choose(kit.roof_material, key + 'roofmat'),
    windows: {width_ft: round(within(win.width_ft, key + 'ww'), 0.25), height_ft: round(within(win.height_ft, key + 'wh'), 0.25),
      spacing_ft: round(within(win.spacing_ft, key + 'wsp')), grid: choose(win.grid, key + 'grid'),
      shutters: roll(key + 'shutters') < win.shutters ? choose(win.shutter_style, key + 'sstyle') : null,
      paired: roll(key + 'paired') < win.paired},
    door: {place: choose(kit.openings.door.place, key + 'dplace'), style: choose(kit.openings.door.style, key + 'dstyle')},
    garage,
    chimney: roll(key + 'chimney') < ch.chance ? {place: choose(ch.place, key + 'cplace'), material: choose(ch.material, key + 'cmat')} : null,
    porch: !parts.some(p => p.role === 'porch') && roll(key + 'porch') < po.chance
      ? {kind: choose(po.kind, key + 'pkind'), depth_ft: round(within(po.depth_ft, key + 'pdepth'))} : null,
    dormers: main.storeys % 1 === 0.5 || roll(key + 'dormers') < dm.chance
      ? {count: Math.round(within(dm.count, key + 'dcount')), form: choose(dm.form, key + 'dform')} : null,
    colours: {wall: colour(pal.walls, 'wall'), trim: colour(pal.trim, 'trim'), door: colour(pal.door, 'door'), roof: colour(pal.roof, 'roof')},
  };
}

export const HOUSE_SPEC_FIELDS = ['kit', 'seed', 'width_ft', 'depth_ft', 'parts', 'cladding', 'roof_material', 'windows',
  'door', 'garage', 'chimney', 'porch', 'dormers', 'colours'];

// The names of a resolved spec's broken parts. types.js asserts this before building.
export function houseSpecProblems(s) {
  const errors = [], bad = m => errors.push(m);
  if (!s || typeof s !== 'object') return ['not an object'];
  if (typeof s.kit !== 'string' || !(s.width_ft >= 12) || !(s.depth_ft >= 12)) bad('shape');
  const box = [-s.width_ft / 2 - 1e-6, -s.depth_ft / 2 - 1e-6, s.width_ft / 2 + 1e-6, s.depth_ft / 2 + 1e-6];
  if (!Array.isArray(s.parts) || !s.parts.length || s.parts[0].role !== 'main' || s.parts.length > MAX_PARTS + 1
      || s.parts.some((p, i) => (i > 0 && !PART_ROLES.includes(p.role)) || !Array.isArray(p.rect) || !p.rect.every(finite)
        || !(p.rect[2] > p.rect[0] && p.rect[3] > p.rect[1]) || p.rect[0] < box[0] || p.rect[1] < box[1]
        || p.rect[2] > box[2] || p.rect[3] > box[3] || !storeys(p.storeys)
        || (p.role === 'porch' ? p.roof !== null : !p.roof || !ROOF_FORMS.includes(p.roof.form)
          || !['along', 'across'].includes(p.roof.ridge) || !(p.roof.pitch >= 0 && p.roof.pitch <= 24)))) bad('parts');
  if(Array.isArray(s.parts))for(let i=1;i<s.parts.length;i++)for(let j=1;j<i;j++){
    const a=s.parts[i],b=s.parts[j];
    if(a.role==='porch'||b.role==='porch'||!Array.isArray(a.rect)||!Array.isArray(b.rect))continue;
    if(rectOverlap(a.rect,b.rect)>.01*Math.min((a.rect[2]-a.rect[0])*(a.rect[3]-a.rect[1]),
      (b.rect[2]-b.rect[0])*(b.rect[3]-b.rect[1])))bad('parts overlap');
  }
  const c = s.cladding;
  if (!c || !WALL_MATERIALS.includes(c.lower) || !WALL_MATERIALS.includes(c.upper) || !SPLITS.includes(c.split)
      || typeof c.front_only !== 'boolean') bad('cladding');
  if (!ROOF_MATERIALS.includes(s.roof_material)) bad('roof_material');
  const w = s.windows;
  if (!w || !(w.width_ft > 0) || !(w.height_ft > 0) || !(w.spacing_ft > 0) || !GRIDS.includes(w.grid)
      || !(w.shutters === null || SHUTTER_STYLES.includes(w.shutters)) || typeof w.paired !== 'boolean') bad('windows');
  if (!s.door || !DOOR_PLACES.includes(s.door.place) || !DOOR_STYLES.includes(s.door.style)) bad('door');
  if (s.garage !== null && (!s.garage || ![1, 2, 3].includes(s.garage.doors) || !(s.garage.width_ft > 0)
      || !GARAGE_STYLES.includes(s.garage.style) || !(s.garage.part === null || s.parts[s.garage.part]?.role === 'garage'))) bad('garage');
  if (s.chimney !== null && (!CHIMNEY_PLACES.includes(s.chimney?.place) || !WALL_MATERIALS.includes(s.chimney.material))) bad('chimney');
  if (s.porch !== null && (!PORCH_KINDS.includes(s.porch?.kind) || !(s.porch.depth_ft > 0))) bad('porch');
  if (s.dormers !== null && (!(s.dormers?.count >= 1) || !DORMER_FORMS.includes(s.dormers.form))) bad('dormers');
  if (!s.colours || !['wall', 'trim', 'door', 'roof'].every(k => hex(s.colours[k]))) bad('colours');
  return errors;
}
