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
export const WALL_MATERIALS = ['brick', 'stone', 'stucco', 'lap_siding', 'board_and_batten', 'shingle_siding', 'plaster', 'brick_brown', 'brick_buff', 'painted_brick', 'lap_siding_smooth', 'dutch_lap'];
export const ROOF_MATERIALS = ['asphalt_shingle', 'clay_tile', 'standing_seam', 'slate', 'three_tab', 'cedar_shake'];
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
  if (kit.templates !== undefined && (!Array.isArray(kit.templates) || kit.templates.length < 1 || kit.templates.length > 8
      || kit.templates.some(id => typeof id !== 'string' || !/^[a-z0-9_-]{1,48}$/.test(id))
      || new Set(kit.templates).size !== kit.templates.length)) bad('templates');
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

export function jitter(colour, amount, key) {
  if (!amount) return colour.toLowerCase();
  const k = 1 + (roll(key) * 2 - 1) * amount;
  return '#' + [1, 3, 5].map(i => Math.max(0, Math.min(255, Math.round(parseInt(colour.slice(i, i + 2), 16) * k)))
    .toString(16).padStart(2, '0')).join('');
}

// The same per-lot palette for template plans and volume specs.
export function kitColours(kit, seed) {
  const key = `${seed}|${kit.id}|`;
  const pal = kit.palette, colour = (list, role) => jitter(list[Math.floor(roll(key + role) * list.length)], pal.jitter, key + role + 'j');
  return {wall: colour(pal.walls, 'wall'), trim: colour(pal.trim, 'trim'), door: colour(pal.door, 'door'), roof: colour(pal.roof, 'roof')};
}

function roofFor(spec, key) {
  return {form: choose(spec.form, key + 'form'), ridge: choose(spec.ridge, key + 'ridge'),
    pitch: round(within(spec.pitch, key + 'pitch')), eave_ft: round(within(spec.eave_ft, key + 'eave'), 0.25)};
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

// Rectangle partition of a simplified canonical map outline. Search the vertex
// grid for the largest remaining rectangle, remove its cells and repeat. This
// makes the first rectangle the largest inscribed rectangle, without overlaps.
export function outlineRects(outline) {
  let p=outline.map(v=>v.map(n=>round(n,.01)));
  if(p.length>1&&p[0].every((n,k)=>n===p.at(-1)[k]))p.pop();
  let changed=true;
  while(changed&&p.length>4){changed=false;
    for(let i=0;i<p.length;i++){
      const a=p[(i+p.length-1)%p.length],v=p[i],b=p[(i+1)%p.length];
      const dx=b[0]-a[0],dy=b[1]-a[1],len=Math.hypot(dx,dy);
      if(len&&Math.abs(dx*(v[1]-a[1])-dy*(v[0]-a[0]))/len<=1){p.splice(i,1);changed=true;break;}
    }
  }
  if(p.length<4||p.length>12)return null;
  const vertical=[];
  for(let i=0;i<p.length;i++){
    const a=p[i],b=p[(i+1)%p.length],dx=Math.abs(b[0]-a[0]),dy=Math.abs(b[1]-a[1]);
    if(!Math.max(dx,dy)||Math.min(dx,dy)/Math.max(dx,dy)>Math.tan(Math.PI/360))return null;
    vertical.push(dx<dy);
  }
  // Accepted sub-half-degree survey noise shares one coordinate per edge.
  // Union-find joins the endpoints of edges parallel to each axis.
  // Averaging each connected group removes tilt without moving its seams apart.
  for(const axis of [0,1]){
    const groups=p.map((_,i)=>i),root=i=>groups[i]===i?i:(groups[i]=root(groups[i]));
    for(let i=0;i<p.length;i++)if(vertical[i]===(axis===0))groups[root(i)]=root((i+1)%p.length);
    const values=new Map();p.forEach((v,i)=>{const g=root(i);if(!values.has(g))values.set(g,[]);values.get(g).push(v[axis]);});
    p.forEach((v,i)=>{const a=values.get(root(i));v[axis]=round(a.reduce((n,v)=>n+v,0)/a.length,.01);});
  }
  const inside=(x,y)=>{let yes=false;for(let i=0,j=p.length-1;i<p.length;j=i++)
    if((p[i][1]>y)!==(p[j][1]>y)&&x<(p[j][0]-p[i][0])*(y-p[i][1])/(p[j][1]-p[i][1])+p[i][0])yes=!yes;return yes;};
  const xs=[...new Set(p.map(v=>v[0]))].sort((a,b)=>a-b),ys=[...new Set(p.map(v=>v[1]))].sort((a,b)=>a-b);
  const cells=xs.slice(1).map((_,i)=>ys.slice(1).map((_,j)=>inside((xs[i]+xs[i+1])/2,(ys[j]+ys[j+1])/2))),out=[];
  while(cells.some(row=>row.some(Boolean))){
    if(out.length===MAX_VOLUMES)return null;
    let best=null,bestArea=0;
    for(let a=0;a<xs.length-1;a++)for(let b=a+1;b<xs.length;b++)for(let c=0;c<ys.length-1;c++)for(let d=c+1;d<ys.length;d++){
      const area=(xs[b]-xs[a])*(ys[d]-ys[c]);if(area<=bestArea)continue;
      let ok=true;for(let i=a;i<b&&ok;i++)for(let j=c;j<d;j++)if(!cells[i][j]){ok=false;break;}
      if(ok){best=[a,b,c,d];bestArea=area;}
    }
    if(!best)return null;
    const [a,b,c,d]=best;out.push([xs[a],ys[c],xs[b],ys[d]]);
    for(let i=a;i<b;i++)for(let j=c;j<d;j++)cells[i][j]=false;
  }
  return out;
}

const edgeAttached=(a,b)=>((Math.abs(a[0]-b[2])<1e-6||Math.abs(a[2]-b[0])<1e-6)&&Math.min(a[3],b[3])-Math.max(a[1],b[1])>=4-1e-6)
  ||((Math.abs(a[1]-b[3])<1e-6||Math.abs(a[3]-b[1])<1e-6)&&Math.min(a[2],b[2])-Math.max(a[0],b[0])>=4-1e-6);

function volumesFor(kit,outline,key,box) {
  const composition=choose(kit.compositions.map((c,i)=>[i,c.weight]),key+'comp'),c=kit.compositions[composition];
  const mirror=roll(key+'mirror')<c.mirror,mainIndex=c.front.findIndex(v=>v.role==='main'),W=box[2]-box[0],D=box[3]-box[1];
  const L=Math.min(STEP_OUT_FT,STEP_OUT_DEPTH*D),mainStoreys=choose(c.front[mainIndex].storeys,key+'storeys');
  const resolve=(v,id,place)=>({role:v.role,place,rect:null,storeys:v.role==='main'?mainStoreys:Math.min(mainStoreys,choose(v.storeys,key+id+'storeys')),
    floor_ft:round(within(v.floor_ft??[0,0],key+id+'floor')),roof:roofFor(v.roof,key+id+'.'),
    side_entry:v.role==='garage'&&roll(key+id+'side')<(v.side_entry??0)});
  const templates=c.front.map((v,i)=>({...resolve(v,'front'+i,'front'),source:i,
    weight:within(v.width,key+'w'+i),depth:within(v.depth,key+'d'+i)*D,setback:i===mainIndex?0:round(within(v.setback_ft,key+'setback'+i)),
    keep:roll(key+'front'+i)<v.chance}));
  const partition=outlineRects(outline);
  let parts;
  if(partition?.length>1){
    const extremes=[Math.min(...partition.map(r=>r[0])),Math.min(...partition.map(r=>r[1])),Math.max(...partition.map(r=>r[2])),Math.max(...partition.map(r=>r[3]))];
    // Restore raw survey bounds after snapping; shared interior seams stay put.
    for(const rect of partition)for(let i=0;i<4;i++){
      const axis=i%2;
      rect[i]=rect[i]===extremes[axis]?box[axis]:rect[i]===extremes[axis+2]?box[axis+2]:Math.max(box[axis],Math.min(box[axis+2],rect[i]));
    }
    const mainRect=partition[0],main={...templates[mainIndex],place:'map',rect:mainRect};
    parts=[main];
    for(const rect of partition.slice(1)){
      const side=rect[2]<=mainRect[0]+.01?'left':rect[0]>=mainRect[2]-.01?'right':rect[1]>=mainRect[3]-.01?'back':'front';
      const physical=c.front.map((v,i)=>({v,i})).filter(({i})=>i!==mainIndex&&
        (side==='left'?(mirror?i>mainIndex:i<mainIndex):side==='right'?(mirror?i<mainIndex:i>mainIndex):side==='front'&&templates[i].setback<0));
      // Match spatially within the eligible side, including the two arms
      // in front of a U's main bar. Mirroring moves the template centres too.
      const weights=templates.reduce((n,v)=>n+v.weight,0),spans=[];let x=box[0];
      for(const v of templates){const width=W*v.weight/weights;spans.push([x,x+width]);x+=width;}
      const centre=i=>{const r=spans[i],x=(r[0]+r[1])/2;return mirror?box[0]+box[2]-x:x;};
      const target=(rect[0]+rect[2])/2;
      physical.sort((a,b)=>Math.abs(centre(a.i)-target)-Math.abs(centre(b.i)-target));
      const back=(c.back??[]).map((v,i)=>{
        let align=choose(v.align,key+'back'+i+'align');if(mirror)align=align==='left'?'right':align==='right'?'left':align;
        const r=spans[v.behind],span=r[1]-r[0],width=span*within(v.width,key+'back'+i+'width'),cx=centre(v.behind);
        return {v,i,x:cx+(align==='left'?-(span-width)/2:align==='right'?(span-width)/2:0)};
      }).sort((a,b)=>Math.abs(a.x-target)-Math.abs(b.x-target));
      const candidate=side==='back'?back[0]:physical[0];
      const volume=candidate?resolve(candidate.v,(side==='back'?'back':'front')+candidate.i,'map'):
        {...resolve(c.front[mainIndex],'fallback'+parts.length,'map'),role:'wing',storeys:Math.max(1,mainStoreys-1),floor_ft:0,side_entry:false,
          roof:{...main.roof,ridge:rect[2]-rect[0]>=rect[3]-rect[1]?'along':'across'}};
      parts.push({...volume,rect});
    }
  }else{
    let front=templates.filter(v=>v.keep);
    // Drop clamped shallow parts before allocating frontage, so their share
    // goes toward the main rather than leaving an unbuilt gap.
    for(let i=0;i<front.length;){const v=front[i],y=Math.max(box[1]-L,box[1]+v.setback);
      const toward=front[i+(v.source<mainIndex?1:-1)],ty=toward?Math.max(box[1]-L,box[1]+toward.setback):box[1];
      if(v.role!=='main'&&(Math.min(box[3]+L,y+v.depth)-y<6||Math.min(box[3]+L,y+v.depth,ty+(toward?.depth??D))-Math.max(y,ty)<4)){
        const neighbour=front[i+(v.source<mainIndex?1:-1)];if(neighbour)neighbour.weight+=v.weight;front.splice(i,1);
      }else i++;
    }
    const total=front.reduce((n,v)=>n+v.weight,0);
    front.forEach(v=>{v.width=round(W*v.weight/total);});
    front.find(v=>v.role==='main').width+=W-front.reduce((n,v)=>n+v.width,0);
    if(mirror)front.reverse();let x=box[0];
    for(const v of front){const y=Math.max(box[1]-L,box[1]+v.setback);v.rect=[x,y,x+v.width,Math.min(box[3]+L,y+v.depth)];x+=v.width;}
    const back=[];
    for(const [i,v] of (c.back??[]).entries()){
      if(roll(key+'back'+i)>=v.chance)continue;
      const behind=front.find(p=>p.source===v.behind);if(!behind)continue;
      let align=choose(v.align,key+'back'+i+'align');if(mirror)align=align==='left'?'right':align==='right'?'left':align;
      const span=behind.rect[2]-behind.rect[0],w=within(v.width,key+'back'+i+'width')*span;
      const x=align==='left'?behind.rect[0]:align==='right'?behind.rect[2]-w:(behind.rect[0]+behind.rect[2]-w)/2,y=behind.rect[3];
      const rect=[x,y,x+w,Math.min(box[3]+L,y+within(v.depth,key+'back'+i+'depth')*D)];
      if(w<8||rect[3]-y<6||back.some(p=>rectOverlap(p.rect,rect)>.01))continue;
      back.push({...resolve(v,'back'+i,'back'),rect,behind});
    }
    parts=[...front,...back];
    const target=Math.abs(outline.reduce((n,a,i)=>{const b=outline[(i+1)%outline.length];return n+a[0]*b[1]-a[1]*b[0];},0)/2);
    for(let pass=0;pass<2;pass++){
      const area=parts.reduce((n,v)=>n+(v.rect[2]-v.rect[0])*(v.rect[3]-v.rect[1]),0);
      if(Math.abs(area-target)<=AREA_TOLERANCE*target)break;
      const factor=target/area,depths=parts.map(v=>(v.rect[3]-v.rect[1])*factor);
      front.forEach(v=>{v.rect[3]=Math.min(box[3]+L,v.rect[1]+depths[parts.indexOf(v)]);});
      back.forEach(v=>{v.rect[1]=v.behind.rect[3];v.rect[3]=Math.min(box[3]+L,v.rect[1]+depths[parts.indexOf(v)]);});
    }
    const main=parts.find(v=>v.role==='main');parts=[main,...parts.filter(v=>v!==main&&v.rect[3]-v.rect[1]>=6)];
    const attached=[main],pending=parts.slice(1);
    let change=true;while(change){change=false;for(let i=0;i<pending.length;i++)if(attached.some(p=>edgeAttached(p.rect,pending[i].rect))&&!attached.some(p=>rectOverlap(p.rect,pending[i].rect)>.01)){
      attached.push(pending.splice(i--,1)[0]);change=true;}}
    parts=attached;
  }
  return {composition,mirror,parts:parts.map(({role,place,rect,storeys,floor_ft,roof,side_entry})=>({role,place,rect,storeys,floor_ft,roof,side_entry}))};
}

// The old box object remains accepted; new callers pass the canonical outline.
export function houseFromKit(kit, footprint, seed) {
  kit=upgradeKit(kit);
  const outline=Array.isArray(footprint)?footprint:[[-footprint.width_ft/2,-footprint.depth_ft/2],[footprint.width_ft/2,-footprint.depth_ft/2],
    [footprint.width_ft/2,footprint.depth_ft/2],[-footprint.width_ft/2,footprint.depth_ft/2]];
  const box=[Math.min(...outline.map(v=>v[0])),Math.min(...outline.map(v=>v[1])),Math.max(...outline.map(v=>v[0])),Math.max(...outline.map(v=>v[1]))];
  const W=box[2]-box[0],D=box[3]-box[1];
  if (!(W >= 12 && D >= 12)) return null;
  const key = `${seed}|${kit.id}|`;
  const {parts,composition,mirror}=volumesFor(kit,outline,key,box),main=parts[0];
  const g=kit.openings.garage,garagePart=parts.findIndex(p=>p.role==='garage');
  const doors=choose(g.doors,key+'gdoors'),gw=round(within(g.width_ft,key+'gwidth'));
  // Reserve the mitred wall's half-foot end allowance as well as its piers.
  const garageVolume=parts[garagePart],required=doors*gw+(doors+1)*2+.5;
  const away=garageVolume&&(garageVolume.rect[0]+garageVolume.rect[2]>=main.rect[0]+main.rect[2]?2:0);
  const sideClear=garageVolume&&!parts.some(p=>p!==garageVolume&&Math.abs(p.rect[2-away]-garageVolume.rect[away])<1e-6
    &&Math.min(p.rect[3],garageVolume.rect[3])-Math.max(p.rect[1],garageVolume.rect[1])>1e-6);
  const garage=garageVolume&&Math.max(garageVolume.rect[2]-garageVolume.rect[0],garageVolume.side_entry&&sideClear?garageVolume.rect[3]-garageVolume.rect[1]:0)>=required
    ? {doors,width_ft:gw,style:choose(g.style,key+'gstyle'),part:garagePart}:null;
  const c = kit.cladding, lower = choose(c.lower, key + 'lower');
  const split = choose(c.split, key + 'split');
  const win = kit.openings.window, ch = kit.features.chimney, po = kit.features.porch, dm = kit.features.dormers;
  return {
    kit: kit.id, seed: String(seed), width_ft: W, depth_ft: D,
    parts, composition, mirror,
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
    porch: roll(key + 'porch') < po.chance
      ? {kind: choose(po.kind, key + 'pkind'), depth_ft: round(within(po.depth_ft, key + 'pdepth'))} : null,
    dormers: main.storeys % 1 === 0.5 || roll(key + 'dormers') < dm.chance
      ? {count: Math.round(within(dm.count, key + 'dcount')), form: choose(dm.form, key + 'dform')} : null,
    colours: kitColours(kit, seed),
  };
}

export const HOUSE_SPEC_FIELDS = ['kit', 'composition', 'mirror', 'seed', 'width_ft', 'depth_ft', 'parts', 'cladding', 'roof_material', 'windows',
  'door', 'garage', 'chimney', 'porch', 'dormers', 'colours'];

// The names of a resolved spec's broken parts. types.js asserts this before building.
export function houseSpecProblems(s) {
  const errors = [], bad = m => errors.push(m);
  if (!s || typeof s !== 'object') return ['not an object'];
  if (typeof s.kit !== 'string' || !(s.width_ft >= 12) || !(s.depth_ft >= 12)) bad('shape');
  const L=Math.min(STEP_OUT_FT,STEP_OUT_DEPTH*s.depth_ft);
  const box = [-s.width_ft / 2 - 1e-6, -s.depth_ft / 2 - L - 1e-6, s.width_ft / 2 + 1e-6, s.depth_ft / 2 + L + 1e-6];
  if (!Array.isArray(s.parts) || !s.parts.length || s.parts[0].role !== 'main' || s.parts.length > MAX_PARTS + 1
      || s.parts.some((p, i) => (i > 0 && !VOLUME_ROLES.includes(p.role)) || !Array.isArray(p.rect) || !p.rect.every(finite)
        || !(p.rect[2] > p.rect[0] && p.rect[3] > p.rect[1]) || p.rect[0] < box[0] || p.rect[1] < box[1]
        || p.rect[2] > box[2] || p.rect[3] > box[3] || !storeys(p.storeys) || !finite(p.floor_ft) || !(p.floor_ft >= 0 && p.floor_ft <= 6)
        || typeof p.side_entry !== 'boolean' || (p.side_entry && p.role !== 'garage')
        || (p.role === 'porch' ? p.roof !== null : !p.roof || !ROOF_FORMS.includes(p.roof.form)
          || !['along', 'across'].includes(p.roof.ridge) || !(p.roof.pitch >= 0 && p.roof.pitch <= 24)))) bad('parts');
  if(Array.isArray(s.parts))for(let i=1;i<s.parts.length;i++)for(let j=0;j<i;j++){
    const a=s.parts[i],b=s.parts[j];
    if(a.role==='porch'||b.role==='porch'||!Array.isArray(a.rect)||!Array.isArray(b.rect))continue;
    if(rectOverlap(a.rect,b.rect)>.01)bad('parts overlap');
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
