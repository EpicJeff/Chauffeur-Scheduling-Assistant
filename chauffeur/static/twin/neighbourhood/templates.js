import {outlineRects} from './kit.js';
import {DOOR_STYLES} from '../door_styles.js';
// Template plans (design revision 6). A style is its kit (palette, materials,
// opening styles) plus 3 to 5 ordinary chauffeur.twin.plan/2 plans traced
// from real houses. The neighbourhood only picks, stretches, mirrors and
// recolours them; buildTwin takes the plan with no special case.
// Frame: feet, street face y0 (the street is -Y), footprint centred on 0,0.

export const TEMPLATE_VERSION = 1;
export const TEMPLATE_CLASSES = ['rectangle', 'L', 'T', 'U'];
export const SOURCE_KINDS = ['osm', 'commons', 'government', 'plan_book', 'habs', 'owner'];
export const STRETCH_LIMIT = .25;   // each axis within ±25% of the authored size
export const AREA_TOLERANCE = .15;  // legacy tolerance retained for importing consumers
const EPS = 1e-6;
const fixedAxis = (t, axis) => Array.isArray(t.fixed_axes) && t.fixed_axes.includes(axis);
export const axisLimit = (t, axis) => fixedAxis(t, axis) ? 0 : (t.max_stretch ?? STRETCH_LIMIT);

const signedArea = p => p.reduce((a, v, i) => a + v[0]*p[(i+1)%p.length][1] - v[1]*p[(i+1)%p.length][0], 0)/2;
const area = p => Math.abs(signedArea(p));
const bounds = p => [Math.min(...p.map(v=>v[0])), Math.min(...p.map(v=>v[1])), Math.max(...p.map(v=>v[0])), Math.max(...p.map(v=>v[1]))];
const num = v => typeof v === 'number' && Number.isFinite(v);
const point = v => Array.isArray(v) && v.length === 2 && v.every(num);
const contains = (poly, p) => {
  let inside = false;
  for (let i=0,j=poly.length-1;i<poly.length;j=i++) {
    const a=poly[j], b=poly[i], dx=b[0]-a[0], dy=b[1]-a[1];
    if (Math.abs((p[0]-a[0])*dy-(p[1]-a[1])*dx)<EPS
      && p[0]>=Math.min(a[0],b[0])-EPS && p[0]<=Math.max(a[0],b[0])+EPS
      && p[1]>=Math.min(a[1],b[1])-EPS && p[1]<=Math.max(a[1],b[1])+EPS) return true;
    if ((a[1]>p[1])!==(b[1]>p[1]) && p[0]<a[0]+dx*(p[1]-a[1])/dy) inside=!inside;
  }
  return inside;
};

// Vertices alone miss an edge crossing a notch in a concave fitting proxy.
// Split at every proxy coordinate so each tested span has constant coverage.
export function outlineContains(outer, inner) {
  return inner.every((a,i)=>{
    const b=inner[(i+1)%inner.length],cuts=[0,1];
    for(const p of outer)for(const k of [0,1])if(Math.abs(b[k]-a[k])>EPS){
      const t=(p[k]-a[k])/(b[k]-a[k]);if(t>0&&t<1)cuts.push(t);
    }
    cuts.sort((a,b)=>a-b);
    return contains(outer,a)&&cuts.slice(1).every((t,j)=>contains(outer,a.map((v,k)=>v+(b[k]-v)*(t+cuts[j])/2)));
  });
}

// A split-level house can carry its complete wall footprint explicitly;
// otherwise use the ground level's outline as before. Never use the roof or
// porch perimeter for frontage, area or fitting.
export function templateFootprint(t) {
  const b = t?.plan?.buildings?.[0], level = b?.levels?.find(l => Math.abs(l.elevation||0) < EPS) || b?.levels?.[0];
  return b?.footprint || level?.outline || null;
}

// Rectangle, L, T or U describe gross massing: collapse steps shallower than
// 3 ft, then drop points within 1 ft of a straight run. Inside corners: none, one, or
// two. A U's two share the notch floor. Opposite-facing concavities describe
// two offset legs (also L); a T's concavities face the same bar. An otherwise
// unclassified detailed outline gets one bounded secondary-offset retry.
export function outlineClass(outline) {
  return classifyOutline(outline);
}
function classifyOutline(outline) {
  const shallow = 3;
  if (!Array.isArray(outline) || outline.length < 4 || !outline.every(point)) return null;
  const p = outline.map(v => [...v]);
  if (p.length > 1 && p[0].every((n, k) => Math.abs(n - p.at(-1)[k]) < EPS)) p.pop();
  for (let changed = true; changed && p.length > 4;) {
    changed = false;
    for (let i = 0; i < p.length; i++) {
      const a=p[(i+p.length-1)%p.length], v=p[i], b=p[(i+1)%p.length];
      if (Math.abs((v[0]-a[0])*(b[1]-v[1])-(v[1]-a[1])*(b[0]-v[0])) < EPS) {
        p.splice(i,1); changed=true; break;
      }
    }
    if (changed) continue;
    // Remove complete bays/notches first: otherwise their two shallow
    // shoulders could be accumulated into a deeper, artificial step.
    for (let i = 0; i < p.length; i++) {
      const [a,b,c,d] = [0,1,2,3].map(j => p[(i+j)%p.length]);
      const axis = Math.abs(a[0]-b[0]) < EPS ? 1 : 0, along = 1-axis;
      if (Math.abs(a[axis]-b[axis]) >= shallow-EPS || Math.abs(a[along]-b[along]) > EPS
        || Math.abs(b[axis]-c[axis]) > EPS || Math.abs(c[along]-d[along]) > EPS
        || Math.abs(a[axis]-d[axis]) > EPS) continue;
      for (const j of [(i+1)%p.length,(i+2)%p.length].sort((a,b)=>b-a)) p.splice(j,1);
      changed = true; break;
    }
    if (changed) continue;
    for (let i = 0; i < p.length; i++) {
      const a = p[(i+p.length-1)%p.length], b = p[i], c = p[(i+1)%p.length], d = p[(i+2)%p.length];
      const axis = Math.abs(c[0]-b[0]) < EPS ? 1 : 0, along = 1-axis;
      const depth = Math.abs(c[axis]-b[axis]);
      // Same-direction parallel runs form a shallow offset. Opposing runs
      // bound a notch's width, which says nothing about its depth.
      if (depth >= shallow-EPS || Math.abs(a[axis]-b[axis]) > EPS || Math.abs(c[axis]-d[axis]) > EPS
        || (b[along]-a[along])*(d[along]-c[along]) <= 0) continue;
      if (Math.abs(b[along]-a[along]) <= Math.abs(d[along]-c[along])) a[axis] = b[axis] = c[axis];
      else c[axis] = d[axis] = b[axis];
      // The contracted connector now has coincident ends. Its neighbours
      // remain axis aligned, including at the wrap around the first vertex.
      p.splice(i,1); changed = true; break;
    }
  }
  for (let changed = true; changed && p.length > 4;) {
    changed = false;
    for (let i = 0; i < p.length; i++) {
      const a = p[(i+p.length-1)%p.length], v = p[i], b = p[(i+1)%p.length], len = Math.hypot(b[0]-a[0], b[1]-a[1]);
      if (len && Math.abs((b[0]-a[0])*(v[1]-a[1]) - (b[1]-a[1])*(v[0]-a[0]))/len <= 1) { p.splice(i, 1); changed = true; break; }
    }
  }
  return classifyCorners(p);
}
function classifyCorners(p, secondary = true) {
  const shallow = 3;
  if (!outlineRects(p)) return null;
  const sign = Math.sign(signedArea(p)), inner = p.flatMap((v, i) => {
    const a = p[(i+p.length-1)%p.length], b = p[(i+1)%p.length];
    return sign*((v[0]-a[0])*(b[1]-v[1]) - (v[1]-a[1])*(b[0]-v[0])) < 0 ? [i] : [];
  });
  if (inner.length === 0) return 'rectangle';
  if (inner.length === 1) return 'L';
  if (inner.length !== 2) {
    // Permit one secondary offset, never a notch or a series of offsets.
    // The fixed feet bound also survives compression of the main massing.
    if (!secondary || inner.length !== 3) return null;
    const offsets = [], innerSet = new Set(inner);
    for (let i=0; i<p.length; i++) {
      // Neither shoulder of a notch is a secondary massing offset.
      if ((innerSet.has((i+p.length-1)%p.length) && innerSet.has(i))
        || (innerSet.has((i+1)%p.length) && innerSet.has((i+2)%p.length))) continue;
      const a=p[(i+p.length-1)%p.length], b=p[i], c=p[(i+1)%p.length], d=p[(i+2)%p.length];
      const axis=Math.abs(c[0]-b[0])<EPS?1:0, along=1-axis, depth=Math.abs(c[axis]-b[axis]);
      if (depth < shallow-EPS || depth > 4+EPS || Math.abs(a[axis]-b[axis])>EPS
        || Math.abs(c[axis]-d[axis])>EPS || (b[along]-a[along])*(d[along]-c[along])<=0) continue;
      offsets.push({i,axis,along});
    }
    if (offsets.length !== 1) return null;
    const {i,axis,along}=offsets[0], q=p.map(v=>[...v]);
    const a=q[(i+q.length-1)%q.length], b=q[i], c=q[(i+1)%q.length], d=q[(i+2)%q.length];
    if (Math.abs(b[along]-a[along])<=Math.abs(d[along]-c[along])) a[axis]=b[axis]=c[axis];
    else c[axis]=d[axis]=b[axis];
    q.splice(i,1);
    // Only remove collinear vertices after this one collapse. Running the
    // shallow-step pass again can erase a newly shortened notch shoulder.
    for (let changed=true; changed && q.length>4;) {
      changed=false;
      for (let j=0; j<q.length; j++) {
        const a=q[(j+q.length-1)%q.length], v=q[j], b=q[(j+1)%q.length];
        if (Math.abs((v[0]-a[0])*(b[1]-v[1])-(v[1]-a[1])*(b[0]-v[0]))<EPS) {
          q.splice(j,1); changed=true; break;
        }
      }
    }
    return classifyCorners(q, false);
  }
  if (Math.abs(inner[0] - inner[1]) === 1 || Math.abs(inner[0] - inner[1]) === p.length - 1) return 'U';
  const facing = inner.map(i => {
    const v=p[i], a=p[(i+p.length-1)%p.length], b=p[(i+1)%p.length];
    return v.map((n,k)=>Math.sign(a[k]-n)+Math.sign(b[k]-n));
  });
  return facing[0].every((v,k)=>v === -facing[1][k]) ? 'L' : 'T';
}

export function templateProblems(t) {
  const errors = [], bad = m => errors.push(m);
  if (!t || typeof t !== 'object') return ['template'];
  if (t.version !== TEMPLATE_VERSION) bad('version');
  if (typeof t.id !== 'string' || !/^[a-z0-9_-]{1,48}$/.test(t.id)) bad('id');
  if (!TEMPLATE_CLASSES.includes(t.class)) bad('class');
  if ('max_stretch' in t && (!num(t.max_stretch) || t.max_stretch <= 0 || t.max_stretch > STRETCH_LIMIT)) bad('max_stretch');
  if ('fixed_axes' in t && (!Array.isArray(t.fixed_axes) || t.fixed_axes.length < 1 || t.fixed_axes.length > 2
    || new Set(t.fixed_axes).size !== t.fixed_axes.length || t.fixed_axes.some(k=>!['x','y'].includes(k)))) bad('fixed_axes');
  if (t.fixed_axes?.length === 2 && 'max_stretch' in t) bad('max_stretch');
  const s = t.source;
  if (!s || !SOURCE_KINDS.includes(s.kind) || typeof s.licence !== 'string' || !s.licence
    || (s.kind !== 'owner' && (typeof s.url !== 'string' || !/^https:\/\//.test(s.url)))
    || !Number.isInteger(s.era) || s.era < 1880 || s.era > 2035) bad('source');
  const plan = t.plan;
  if (plan?.schema !== 'chauffeur.twin.plan/2' || plan.units !== 'ft' || plan.buildings?.length !== 1) bad('plan');
  if ('street_slab' in t && (t.street_slab?.id !== 'painted_trim' ||
      typeof t.street_slab.color !== 'string' || !/^#[\da-f]{6}$/i.test(t.street_slab.color) ||
      !plan?.buildings?.[0]?.foundation)) bad('street_slab');
  if ('accent_finishes' in t) {
    if (!Array.isArray(t.accent_finishes)) bad('accent_finishes must be an array of finish paths');
    else for (const [i, path] of t.accent_finishes.entries()) {
      if (!Array.isArray(path) || !path.length ||
          !path.every(key => typeof key === 'string' || Number.isInteger(key))) {
        bad('accent_finishes[' + i + '] must be a nonempty finish path');
        continue;
      }
      const finish = path.reduce((value, key) => value && Object.hasOwn(value, key) ? value[key] : undefined, plan);
      if (typeof finish?.color !== 'string') bad('accent_finishes ' + path.join('.') + ' must point to a finish with a string color');
    }
  }
  if ('natural_bricks' in t && (!t.natural_bricks || typeof t.natural_bricks !== 'object' || Array.isArray(t.natural_bricks)
    || !Object.values(t.natural_bricks).every(list => Array.isArray(list) && list.every(c => typeof c === 'string' && /^#[\da-f]{6}$/.test(c))))) bad('natural_bricks');
  const foot = templateFootprint(t);
  if (!Array.isArray(foot) || foot.length < 4 || !foot.every(point)) { bad('footprint'); return errors; }
  const [x0, y0, x1, y1] = bounds(foot);
  if (Math.abs(x0 + x1) > .5 || Math.abs(y0 + y1) > .5) bad('footprint centre');
  if (!num(t.frontage_ft) || Math.abs(t.frontage_ft - (x1 - x0)) > .5) bad('frontage_ft');
  if (!num(t.depth_ft) || Math.abs(t.depth_ft - (y1 - y0)) > .5) bad('depth_ft');
  let fitting = foot;
  if ('fit_outline' in t) {
    const proxy=t.fit_outline;
    if (!Array.isArray(proxy) || proxy.length<4 || !proxy.every(point) || !outlineRects(proxy)
      || proxy.some((p,i)=>{const q=proxy[(i+1)%proxy.length];return Math.abs(p[0]-q[0])>EPS && Math.abs(p[1]-q[1])>EPS;})) bad('fit_outline');
    else {
      fitting=proxy;
      if (!outlineContains(proxy,foot)) bad('fit_outline containment');
      if (bounds(proxy).some((v,i)=>Math.abs(v-[x0,y0,x1,y1][i])>.5)) bad('fit_outline bounds');
      if (area(proxy)>1.15*area(foot)+EPS) bad('fit_outline area');
    }
  }
  if (outlineClass(fitting) !== t.class) bad('class does not match footprint');
  for (const axis of ['x', 'y']) {
    const lines = t.stretch?.[axis], [lo, hi] = axis === 'x' ? [x0, x1] : [y0, y1];
    if (fixedAxis(t,axis)) {
      for (const kind of ['stretch','elastic']) if (t[kind]?.[axis] !== undefined
        && (!Array.isArray(t[kind][axis]) || t[kind][axis].length)) bad(kind+'.'+axis);
      continue;
    }
    if ('elastic' in t) {
      const zones = t.elastic?.[axis];
      if (!validZones(zones) || zones.some(([a,b])=>a < lo+1-EPS || b > hi-1+EPS)) bad('elastic.'+axis);
      else if (zones.reduce((n,[a,b])=>n+b-a,0) <= axisLimit(t,axis)*(hi-lo)+EPS) bad('elastic.'+axis);
    } else if (!Array.isArray(lines) || lines.length < 1 || lines.length > 4 || !lines.every(num)
      || lines.some(v => v <= lo + 1 || v >= hi - 1) || new Set(lines).size !== lines.length) bad('stretch.' + axis);
  }
  const building = plan.buildings[0];
  for (const wall of Array.isArray(building.walls) ? building.walls : []) {
    const faces = wall?.outside_faces;
    if (faces !== undefined && (wall.exterior !== true || !Array.isArray(faces) || faces.length < 1 || faces.length > 2
      || new Set(faces).size !== faces.length || faces.some(f => !['left','right'].includes(f)))) bad('outside_faces: '+wall.id);
  }
  for (const opening of Array.isArray(building.openings) ? building.openings : []) {
    if (opening && Object.hasOwn(opening,'door_style') && !DOOR_STYLES.includes(opening.door_style))
      bad('door_style: '+opening.id);
  }
  const ids = new Set([...Object.values(building).filter(Array.isArray).flat(),
    ...(building.roof?.sections || []), ...(building.roof?.extensions || [])].map(r => r?.id).filter(Boolean));
  if (!Array.isArray(t.optional) || t.optional.some(o => typeof o?.id !== 'string' || !num(o.chance) || o.chance < 0 || o.chance > 1
    || !Array.isArray(o.records) || !o.records.length || o.records.some(id => !ids.has(id)))) bad('optional');
  return errors;
}

// Elastic intervals share delta by their lengths: the map is continuous and
// linear inside each zone, with rigid translations outside. Numeric arrays
// retain the legacy equal-share cut map exactly.
const validZones = zones => Array.isArray(zones) && zones.length > 0 && zones.every((z,i)=>
  point(z) && z[0] < z[1] && (!i || z[0] >= zones[i-1][1]));
const mapping = spec => spec?.elastic ?? spec?.stretch ?? spec;
const emptyAxis = lines => lines === undefined || Array.isArray(lines) && lines.length === 0;
export function stretchValue(v, lines, total) {
  if (emptyAxis(lines)) {
    if (total !== 0) throw new Error('stretchValue: nonzero delta on fixed or empty axis');
    return v;
  }
  if (Array.isArray(lines[0])) {
    const length = lines.reduce((n,[a,b])=>n+b-a,0);
    if (total <= -length + EPS) throw new Error('stretchValue: elastic compression would collapse or invert a zone');
    return v + total*lines.reduce((n,[a,b])=>n+Math.max(0,Math.min(v,b)-a),0)/length-total/2;
  }
  const share = total / lines.length;
  return v + lines.reduce((n, line) => n + (v > line + EPS ? share : 0), 0) - total / 2;
}
export function stretchPoints(points, stretch, [dx, dy]) {
  if (stretch?.fixed_axes?.some(k=>(k==='x'?dx:dy)!==0)) throw new Error('stretchPoints: nonzero fixed axis delta');
  stretch = mapping(stretch);
  return points.map(([x, y]) => [stretchValue(x, stretch?.x, dx), stretchValue(y, stretch?.y, dy)]);
}

// Best fit for a front-aligned outline: rank overflow (oversized counts twice),
// then class, stretch plus area error, and id; clamp each axis to its own limit.
// Exclude only lots over 10% below compression limits; null if all are excluded.
export function pickTemplate(templates, outline, key) {
  const [x0, y0, x1, y1] = bounds(outline), want = [x1 - x0, y1 - y0], target = area(outline), cls = outlineClass(outline) || 'rectangle';
  const fits = templates.flatMap(t => {
    const size = [t.frontage_ft, t.depth_ft], limits = ['x','y'].map(k=>axisLimit(t,k));
    if (size.some((s, i) => want[i] < (1 - limits[i]) * s * .9)) return [];
    const need = size.map((s, i) => (want[i] - s) / s);
    const overflow = need.reduce((n, v, i) => n + Math.max(0, Math.abs(v) - limits[i]), 0);
    // Clamp in feet to preserve exact in-range deltas without a divide/multiply round trip.
    const delta = size.map((s, i) => limits[i]===0 ? 0 : Math.max(-limits[i] * s, Math.min(limits[i] * s, want[i] - s)));
    const oversized = need.some((v,i) => v < -limits[i] - EPS), classMatch = t.class === cls;
    const areaError = area(stretchPoints(t.fit_outline ?? templateFootprint(t), t, delta)) / target - 1;
    return [{id: t.id, delta, classMatch, areaError, clamped: overflow > EPS, overflow,
      rank: [overflow + (oversized ? overflow : 0), classMatch ? 0 : 1,
        Math.max(...need.map(Math.abs)) + Math.abs(areaError)]}];
  });
  fits.sort((a, b) => {
    for (let i = 0; i < 3; i++) {
      const difference = a.rank[i] - b.rank[i];
      if (Math.abs(difference) > (i === 1 ? 0 : EPS)) return difference;
    }
    return a.id.localeCompare(b.id);
  });
  if (!fits.length) return null;
  const {rank, ...pick} = fits[0];
  return pick;
}

// Shrink only the footprint, after exhausting ordinary fits in every style.
// Keep the existing compression tolerance: scale just enough to reach it.
export function pickShrunkTemplate(templates, outline, key) {
  const [x0,y0,x1,y1]=bounds(outline),want=[x1-x0,y1-y0];
  const fits=templates.flatMap(t=>{
    const size=[t.frontage_ft,t.depth_ft],scale=size.map((s,i)=>Math.min(1,want[i]/(s*(1-axisLimit(t,i?'y':'x'))*.9)));
    if(scale.some(s=>s<.8-EPS))return [];
    const safe=scale.map(s=>Math.max(.8,s));
    const pick=pickTemplate([t],outline.map(p=>p.map((v,i)=>v/safe[i])),key);
    if(!pick)return [];
    const need=size.map((v,i)=>(want[i]/safe[i]-v)/v),oversized=need.some((v,i)=>v < -axisLimit(t,i?'y':'x')-EPS);
    return [{...pick,scale:safe,shrink:2-safe[0]-safe[1],rank:[pick.overflow*(oversized?2:1),pick.classMatch?0:1,Math.max(...need.map(Math.abs))+Math.abs(pick.areaError)]}];
  });
  fits.sort((a,b)=>{
    if(Math.abs(a.shrink-b.shrink)>EPS)return a.shrink-b.shrink;
    for(let i=0;i<3;i++)if(Math.abs(a.rank[i]-b.rank[i])>(i===1?0:EPS))return a.rank[i]-b.rank[i];
    return a.id.localeCompare(b.id);
  });
  if(!fits.length)return null;
  const {rank,...pick}=fits[0];return pick;
}

// stretchPlan(plan, stretch, [dx, dy]) -> a new plan with every coordinate of
// the one building stretched (task 36). Walls, footprints, level outlines,
// opening `at` re-measured from the moved wall start, roof section rects and
// dormer_of, porches and their columns and stairs, chimneys, fixtures, lights.
// Dormer records and outside fireplaces are measured again along their edge.
// Unknown coordinate fields throw, so a new editor record is never left behind.
export function stretchPlan(plan, stretch, delta, translation = null) {
  if (stretch?.fixed_axes?.some((k)=>delta?.[k==='x'?0:1]!==0)) throw new Error('stretchPlan: nonzero fixed axis delta');
  stretch = mapping(stretch);
  const elastic = ['x','y'].some(k=>Array.isArray(stretch?.[k]?.[0]));
  if (plan?.schema !== 'chauffeur.twin.plan/2' || plan.buildings?.length !== 1
    || !point(delta) || !['x','y'].every((k,i) => emptyAxis(stretch?.[k]) ? delta[i]===0 : elastic ? validZones(stretch?.[k]) :
      Array.isArray(stretch?.[k]) && stretch[k].length && stretch[k].every(num))) {
    throw new Error('stretchPlan: expected one plan/2 building, stretch lines or elastic zones and finite deltas');
  }
  if (elastic && ['x','y'].some((k,i)=>stretch[k]?.length && delta[i] <= -stretch[k].reduce((n,[a,b])=>n+b-a,0)+EPS)) {
    throw new Error('stretchPlan: elastic compression would collapse or invert a zone');
  }
  const move = p => translation ? p.map((v,k)=>v+translation[k]) : stretchPoints([p], stretch, delta)[0];
  const axis = (v, k) => translation ? v+translation[k==='x'?0:1] : stretchValue(v, stretch?.[k], delta[k === 'x' ? 0 : 1]);
  const rect = r => [...move(r.slice(0, 2)), ...move(r.slice(2, 4))];
  const fixedRect = (r, centre=[(r[0]+r[2])/2,(r[1]+r[3])/2]) => {
    const p=move(centre);return r.map((v,k)=>v+p[k%2]-centre[k%2]);
  };
  const sections=plan.buildings[0].roof?.sections||[], dormerCentres=new Map();
  if(elastic)for(const s of sections.filter(s=>s.dormer_of||/dormer/.test(s.roof_group||s.id||''))){
    const key=s.roof_group||s.id,group=sections.filter(v=>(v.roof_group||v.id)===key);
    if(key)dormerCentres.set(key,[0,1].map(k=>(Math.min(...group.map(v=>v.rect[k]))+Math.max(...group.map(v=>v.rect[k+2])))/2));
  }
  // Explicit field vocabulary. Unknown data is inspected even for [0,0]: an
  // identity request must not hide a coordinate which a later fit would lose.
  // Non-coordinate metadata is opaque; dimensions/vectors keep their units.
  const opaque = new Set(['src','materials','material','floor_material','faces','plane_materials','cladding_split',
    'foundation','shutters','style','styles','gambrel','pitches','ends','gutters','downspouts',
    'gutter_ack','plane_edges','flags','choices','confidence','why','name','id','state',
    'kind','level','wall','section','roof','roof_group','device','entity','room','gable',
    'exterior','outside_faces','thickness','height','width','depth','length','size','size_ft','base_size','base_height',
    'top_ft','cap','floor','floor_offset_ft','elevation','ceiling','half','base','rotation',
    'pitch','plate','overhang','overhang_ft','pitch_source','ridge','low_side','sill','head','screened',
    'flat_ceiling','porch_beam','gutter','porch','rail','railing','rail_height','risers','rise_to',
    'width_ft','riser_in','tread_in','rail_height_ft','rail_style','rail_sides','z0','z','scale',
    'surface','power','intensity','color','distance','decay','angle','penumbra','offset','offset_ft',
    'normal','direction','up','uv','type','asset','closed','edge','side','fraction','at_fraction',
    'lower','rail_in','floor','wall_offset','inset_ft','spacing_ft','count','roll','scale_axes',
    'mirror_x','mirror_y','tint','casts_shadow','visible_in','model_materials','texture_density','keep_materials','normal_maps','object_kind',
    'hinge','swing','lites','split','panels','window_type','door_style','grille','grille_rows','grille_cols','thickness_ft','fascia','gable_beam','gable_ends',
    'underside','wall_attachments','setting','open','eave','brackets','part','text','piece',
    // Sizes, looks and heights the house editor writes on the same records.
    // wall_along_offset (a roof corner's distance along its wall) is not measured
    // again after a stretch. Harmless today: only the server's model code and the
    // editor read it, the street never draws from it, and a saved copy is only moved.
    'shape','treads','height_in','surround_ft','band_in','firebox','mantel','hearth','placement','model','fire',
    'plate_offset','floor_reference_ft','step_down_ft','wall_along_offset','wall_material','ceiling_material',
    'unit_widths','unit_types','transom','glass','depth_ft','clip']);
  const pts = new Set(['from','to','at','position','point','centre','center','origin']);
  const polys = new Set(['footprint','outline','polygon','points','polyline','skip','area']);
  const rects = new Set(['rect','block_rect','dormer_of']);
  const collections = new Set(['levels','walls','openings','rooms','stairs','porches','columns',
    'chimneys','fixtures','lights','items','anchors','sections','extensions','roofs','dormers',
    'joints','edges','sides','porches_detail','host','support','solar_zones','doors','fireplaces']);
  // Distances along a wall or a roof edge, measured again below.
  const alongs = new Set(['openings','dormers','fireplaces']);
  function walk(value, path, context) {
    if (!value || typeof value !== 'object') return value;
    if (Array.isArray(value)) return value.map((v,i)=>walk(v,`${path}[${i}]`,context));
    const out = {};
    for (const [key,v] of Object.entries(value)) {
      const where = `${path}.${key}`;
      if (key === 'position' && context === 'building') out[key] = structuredClone(v);
      else if (key === 'at' && context === 'support' && v && typeof v === 'object' && !Array.isArray(v)) {
        out[key] = Object.fromEntries(Object.entries(v).map(([id,p])=>{
          if (!point(p)) throw new Error(`stretchPlan: unknown coordinate ${where}.${id}`);
          return [id,move(p)];
        }));
      }
      else if (pts.has(key) && point(v)) out[key] = move(v);
      else if (elastic && context === 'walls' && key === 'footprint' && Array.isArray(v) && v.every(point)) {
        out[key] = v.map(p=>{
          const e = Math.hypot(...p.map((n,k)=>n-value.from[k])) <= Math.hypot(...p.map((n,k)=>n-value.to[k])) ? value.from : value.to;
          return move(e).map((n,k)=>n+p[k]-e[k]);
        });
      }
      else if (polys.has(key) && Array.isArray(v) && v.every(point)) out[key] = v.map(move);
      else if (rects.has(key) && Array.isArray(v) && v.length === 4 && v.every(num)) {
        const centre=dormerCentres.get(value.roof_group||value.id);
        out[key] = elastic && key !== 'dormer_of' && (centre || value.dormer_of || ['chimneys','fixtures','lights','dormers'].includes(context))
          ? fixedRect(v,centre) : rect(v);
      }
      else if (['x','x0','x1','to_x'].includes(key) && num(v)) out[key] = axis(v,'x');
      else if (['y','y0','y1','to_y'].includes(key) && num(v)) out[key] = axis(v,'y');
      else if (key === 'at' && num(v) && alongs.has(context)) out[key] = v; // remeasure below
      else if (key === 'roof_frame') {
        // A rotated local roof rect cannot be stretched on world X/Y and
        // remain a rect in that frame. Refuse it rather than silently drift.
        if (!v || v.angle !== 0 || !point(v.origin) || Object.keys(v).some(k=>!['angle','origin'].includes(k))) {
          throw new Error(`stretchPlan: unsupported coordinate frame ${where}`);
        }
        out[key] = {angle:0,origin:move(v.origin)};
      }
      else if (key === 'roof' && context === 'building') out[key] = walk(v,where,'roof');
      else if (key === 'porch' && context === 'building' && v && typeof v === 'object') out[key] = walk(v,where,'porches');
      else if (key === 'flags' || key === 'choices') out[key] = walk(v,where,key);
      else if (collections.has(key)) out[key] = walk(v,where,key);
      else if (opaque.has(key)) out[key] = structuredClone(v);
      else throw new Error(`stretchPlan: unknown field ${where}`);
    }
    return out;
  }
  const result = structuredClone(plan), old = plan.buildings[0];
  const b = result.buildings[0] = walk(old,'building','building');
  // Translation preserves each opening's distance along its wall exactly.
  if (translation) return result;
  if (delta.every(v=>v === 0)) return structuredClone(plan);
  for (const opening of b.openings || []) {
    if (!opening.wall) continue;
    const before = old.openings.find(o=>o.id === opening.id);
    const w = old.walls.find(w=>w.id === opening.wall), moved = b.walls.find(w=>w.id === opening.wall);
    if (!w || !moved) throw new Error(`stretchPlan: unknown opening wall ${opening.wall}`);
    const length = Math.hypot(w.to[0]-w.from[0],w.to[1]-w.from[1]);
    const p = move(w.from.map((v,k)=>v+(w.to[k]-v)*before.at/length));
    const dx = moved.to[0]-moved.from[0], dy = moved.to[1]-moved.from[1], nextLength = Math.hypot(dx,dy);
    if (!nextLength) throw new Error('stretchPlan: collapsed wall');
    opening.at = ((p[0]-moved.from[0])*dx+(p[1]-moved.from[1])*dy)/nextLength;
  }
  // A distance from one moved end of a line to a moved point beside it.
  const along = (at, [a,z], [from,to], point) => {
    const length = Math.hypot(z[0]-a[0],z[1]-a[1]), next = Math.hypot(to[0]-from[0],to[1]-from[1]);
    if (!length || !next) throw new Error('stretchPlan: collapsed edge');
    const p = point || move(a.map((v,k)=>v+(z[k]-v)*at/length));
    return p.reduce((n,v,k)=>n+(v-from[k])*(to[k]-from[k]),0)/next;
  };
  for (const fire of b.fireplaces || []) {
    const w = old.walls.find(w=>w.id === fire.host?.wall), moved = b.walls.find(w=>w.id === fire.host?.wall);
    if (!w || !num(fire.at)) throw new Error(`stretchPlan: unknown fireplace wall ${fire.host?.wall}`);
    fire.at = along(fire.at, [w.from,w.to], [moved.from,moved.to]);
  }
  for (const dormer of b.dormers || []) {
    const edge = body => {const p=body.roofs?.find(r=>r.id === dormer.roof)?.area;return p?.[dormer.edge] && [p[dormer.edge],p[(dormer.edge+1)%p.length]];};
    const section = b.roof?.sections?.find(s=>s.id === dormer.id);
    // A dormer that lost its roof is not drawn; it keeps its number.
    if (!num(dormer.at) || !edge(old)) continue;
    dormer.at = along(dormer.at, edge(old), edge(b), section && [0,1].map(k=>(section.rect[k]+section.rect[k+2])/2));
  }
  return result;
}

// Translation uses the same strict coordinate vocabulary as stretching.
export function translatePlan(plan, offset) {
  if (!point(offset)) throw new Error('The house position must use two finite numbers.');
  return stretchPlan(plan, {x:[],y:[]}, [0,0], offset);
}
