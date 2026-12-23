// Roof geometry in plan feet, with z up. No renderer or browser dependencies.
import { isSupported, roofPoint } from './roof_supports.js';
import { ROOF_THICKNESS, FASCIA } from './trim_dims.js';

const EPS = 1e-9;
const AREA_EPS = 1e-10;
const valueAt = (plane, x, y) => plane[0] * x + plane[1] * y + plane[2];
// Rebuild-local derived cuts. Never add transient geometry to the saved plan.
const tuckCuts = new WeakMap();
export const roofTuckPolygons = section => tuckCuts.get(section)?.polygons || [];
const inCutBounds = (b, x, y) => x >= b[0] - EPS && x <= b[2] + EPS
  && y >= b[1] - EPS && y <= b[3] + EPS;
const clippedByCuts = (cuts, x, y) => inCutBounds(cuts.bounds, x, y)
  && cuts.rows.some(row => inCutBounds(row.bounds, x, y) && insidePolygon(row.polygon, x, y)
    && (!row.line || valueAt(row.line, x, y) > EPS
      || (Math.abs(valueAt(row.line, x, y)) <= EPS && row.ties)));
export const roofClippedAt = (section, x, y) => {
  const cuts = tuckCuts.get(section);
  return cuts ? clippedByCuts(cuts, x, y) : false;
};

// Indexed choices and their outline must always come from the same record.
// Plane form/heights remain derived from the partition section.
export function authoredRoofShape(record, section) {
  return record?.area ? { ...record, ...section, area: record.area,
    host: record.host, ends: record.ends, edges: record.edges, underside: record.underside } : section;
}

// Port of twin_model_roofs._rectangle_edge_indices: longest positive overlap,
// with the lower authored edge index breaking ties. Do not infer from winding.
export function rectangleEdgeIndices(area, rect) {
  const [x0, y0, x1, y1] = rect, points = [[x0,y0],[x1,y0],[x1,y1],[x0,y1]];
  const edge = (a, b) => {
    const axis = Math.abs(a[0] - b[0]) <= 1e-8 ? 0 : 1;
    return [axis, a[axis], Math.min(a[1-axis], b[1-axis]), Math.max(a[1-axis], b[1-axis])];
  };
  return Object.fromEntries(['y0','x1','y1','x0'].map((side, j) => {
    const [axis, line, start, end] = edge(points[j], points[(j+1)%4]);
    let best = null, length = 1e-8;
    area.forEach((p, i) => {
      const [other, value, lo, hi] = edge(p, area[(i+1)%area.length]);
      const overlap = Math.min(end, hi) - Math.max(start, lo);
      if (axis === other && Math.abs(value-line) <= 1e-8 && overlap > length) { best = i; length = overlap; }
    });
    return [side, best];
  }));
}

export function roofBounds(section) {
  if (section.roof_frame) {
    const r=roofBounds({...section,roof_frame:null});
    const p=[[r[0],r[1]],[r[2],r[1]],[r[2],r[3]],[r[0],r[3]]].map(p=>roofPoint(section,p));
    return [Math.min(...p.map(p=>p[0])),Math.min(...p.map(p=>p[1])),Math.max(...p.map(p=>p[0])),Math.max(...p.map(p=>p[1]))];
  }
  const [x0, y0, x1, y1] = section.rect;
  const overhang = section.overhang ?? 0;
  if (!section.edges) return [x0 - overhang, y0 - overhang, x1 + overhang, y1 + overhang];
  const edge = index => section.edges?.[index]?.overhang_ft ?? overhang;
  return [x0 - edge(3), y0 - edge(0), x1 + edge(1), y1 + edge(2)];
}
const bounds = roofBounds;

function covers(rect, x, y) {
  return x >= rect[0] && y >= rect[1] && x <= rect[2] && y <= rect[3];
}

/** Effective ridge-end style; omitted ends inherit the section's form. */
export function endKind(section, end) {
  if (!['gable', 'hip'].includes(section.kind)) return null;
  return section.ends?.[end] ?? section.kind;
}

// A section is the minimum of its side planes, restricted to its footprint.
// Distances are signed: extending a plane past the plate lowers the eave.
export function planes(section) {
  if (section.roof_frame) return planes({...section,roof_frame:null}).map(p=>rotatePlane(section,p));
  const [x0, y0, x1, y1] = section.rect;
  const plate = section.plate;
  const side = name => (section.pitches?.[name] ?? section.pitch) / 12;
  const edges = {
    x0: () => { const s = side('x0'); return [s, 0, plate - s * x0]; },
    x1: () => { const s = side('x1'); return [-s, 0, plate + s * x1]; },
    y0: () => { const s = side('y0'); return [0, s, plate - s * y0]; },
    y1: () => { const s = side('y1'); return [0, -s, plate + s * y1]; },
  };
  const label = (plane, side) => Object.defineProperties(plane, {
    side:{value:side}, edge:{value:(section.plane_edges || {y0:0,x1:1,y1:2,x0:3})[side] ?? null},
  });
  if (section.kind === 'flat') return [label([0, 0, plate], null)];
  if (section.kind === 'shed') return [label(edges[section.low_side](), section.low_side)];
  let sides = section.kind === 'gable'
    ? (section.ridge === 'y' ? ['x0', 'x1'] : ['y0', 'y1'])
    : ['x0', 'x1', 'y0', 'y1'];
  const ends = section.ridge === 'y' ? ['y0', 'y1'] : ['x0', 'x1'];
  sides = sides.filter(name => !ends.includes(name) || endKind(section, name) !== 'gable');
  for (const end of ends) if (endKind(section, end) !== 'gable' && !sides.includes(end)) sides.push(end);
  const across = section.ridge === 'y' ? ['x0', 'x1'] : ['y0', 'y1'];
  const width = section.ridge === 'y' ? x1 - x0 : y1 - y0;
  const a = side(across[0]), b = side(across[1]);
  const rise = a + b > EPS ? width * a * b / (a + b) : 0;
  return sides.flatMap(name => {
    const plane = edges[name]();
    if (ends.includes(name) && endKind(section, name) === 'clip') plane[2] += rise * 2 / 3;
    if (section.kind === 'gable' && section.gambrel && across.includes(name)) {
      const lower = section.gambrel.lower_pitch / 12, upper = side(name);
      if (!(upper > EPS && lower > EPS)) return [label(plane, name)];
      const lowerPlane = plane.map((v, i) => i < 2 ? v * lower / upper : v);
      const origin = name[0] === 'x' ? (name === 'x0' ? x0 : x1) : (name === 'y0' ? y0 : y1);
      lowerPlane[2] = plate - (lowerPlane[0] || lowerPlane[1]) * origin;
      // Both planes meet at break_ft / lower from the wall line. Their
      // minimum is the convex profile, including signed-slope overhangs.
      plane[2] += section.gambrel.break_ft * (1 - upper / lower);
      return [label(plane, name), label(lowerPlane, name)];
    }
    return [label(plane, name)];
  });
}

/** Height of one section, including its signed-slope overhang. */
export function sectionHeight(section, x, y) {
  const cuts = tuckCuts.get(section);
  if (cuts && clippedByCuts(cuts, x, y)) return null;
  return uncutSectionHeight(section, x, y);
}

function uncutSectionHeight(section, x, y) {
  const local=section.roof_frame?roofPoint(section,[x,y],true):[x,y];
  if (!covers(section.roof_frame?bounds({...section,roof_frame:null}):bounds(section), ...local)) return null;
  return Math.min(...planes(section).map(plane => valueAt(plane, x, y)));
}

// A generation-local sampler: planes and bounds are constant while one cold
// build emits its many wall strips. Callers create a new query for each build,
// so editing a section in place can never reuse an older plan's coefficients.
export function createRoofHeightQuery() {
  const prepared = new WeakMap();
  return (sections, x, y) => {
    let height = null;
    for (const section of sections) {
      let row = prepared.get(section);
      if (!row) {
        row = {bounds: bounds(section.roof_frame ? {...section, roof_frame: null} : section), planes: planes(section)};
        prepared.set(section, row);
      }
      const local = section.roof_frame ? roofPoint(section, [x, y], true) : [x, y];
      if (!covers(row.bounds, ...local) || roofClippedAt(section, x, y)) continue;
      let z = Infinity;
      for (const plane of row.planes) z = Math.min(z, valueAt(plane, x, y));
      if (height === null || z > height) height = z;
    }
    return height;
  };
}

/** Upper envelope, including overhangs. */
export function heightAt(sections, x, y) {
  let height = null;
  for (const section of sections) {
    const z = sectionHeight(section, x, y);
    if (z !== null && (height === null || z > height)) height = z;
  }
  return height;
}

/** Nearest roof above a floor, rather than the uppermost roof in the building. */
export function lowestRoofAbove(sections, x, y, floor) {
  let height = null;
  for (const section of sections) {
    const z = sectionHeight(section, x, y);
    if (z !== null && z > floor + EPS && (height === null || z < height)) height = z;
  }
  return height;
}

/** Storeys whose occupied volume or floor structure reaches this roof slab.
 * The caller supplies its actual outlines (triangulated for roofMesh). */
export function supportedRoofCutters(section, levels, polygons, thickness = 0.25) {
  const heights = sectionFaces(section, 0).flatMap(face =>
    face.polygon.map(p => valueAt(face.plane, ...p)));
  if (!heights.length) return [];
  const low = Math.min(...heights) - thickness, high = Math.max(...heights);
  return levels.filter(level => level.elevation - 0.8 <= high + EPS
    && level.elevation + level.ceiling >= low - EPS).flatMap(level => polygons.get(level.id) || []);
}

function insidePolygon(polygon, x, y) {
  let inside = false;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
    const a = polygon[j], b = polygon[i], dx = b[0] - a[0], dy = b[1] - a[1];
    if (Math.abs(dx * (y - a[1]) - dy * (x - a[0])) <= EPS
        && x >= Math.min(a[0], b[0]) - EPS && x <= Math.max(a[0], b[0]) + EPS
        && y >= Math.min(a[1], b[1]) - EPS && y <= Math.max(a[1], b[1]) + EPS) return true;
    if ((a[1] > y) !== (b[1] > y) && x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]) inside = !inside;
  }
  return inside;
}

/** Optional support cap, restricted to the same cut footprint as drawing. */
export function supportedRoofAbove(sections, x, y, floor, ceiling = Infinity,
  { cuts = () => [], thickness = 0.25, underside = false, ceilingAt = () => null } = {}) {
  let height = null;
  sections.forEach((section, index) => {
    if (!isSupported(section) || ['ghost', 'proposal'].includes(section.state)) return;
    const z = sectionHeight(section, x, y);
    const depth = section.thickness_ft ?? thickness;
    const flat = underside ? ceilingAt(section, index) : null;
    const result = underside ? Math.min(z - depth, flat ?? Infinity) : z;
    if (z === null || result <= floor + EPS || (flat === null ? z : result) >= ceiling - EPS
        || cuts(section, index).some(poly => insidePolygon(poly, x, y))) return;
    if (height === null || result < height) height = result;
  });
  return height;
}

function rectangle([x0, y0, x1, y1]) {
  return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
}

function area(polygon) {
  let twice = 0;
  // Use a local origin to avoid cancellation for small, translated pieces.
  for (let i = 1; i + 1 < polygon.length; i++) {
    const a = polygon[0], b = polygon[i], c = polygon[i + 1];
    twice += (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
  }
  return twice / 2;
}

// Keep a*x + b*y + c >= 0. Works in plan coordinates or local (u,z).
function clip(polygon, line) {
  if (!polygon.length) return [];
  const scale = Math.hypot(line[0], line[1]);
  if (scale === 0) return line[2] >= 0 ? polygon : [];
  const distance = point => {
    const d = valueAt(line, ...point) / scale;
    return Math.abs(d) < EPS ? 0 : d;
  };
  const result = [];
  let previous = polygon[polygon.length - 1], dp = distance(previous);
  for (const current of polygon) {
    const dc = distance(current);
    if ((dp < 0) !== (dc < 0)) {
      const t = dp / (dp - dc);
      result.push([previous[0] + t * (current[0] - previous[0]),
                   previous[1] + t * (current[1] - previous[1])]);
    }
    if (dc >= 0) result.push(current);
    previous = current;
    dp = dc;
  }
  // Boundary intersections can coincide with a retained endpoint.
  const clean = result.filter((p, i) => {
    const q = result[(i + result.length - 1) % result.length];
    return Math.hypot(p[0] - q[0], p[1] - q[1]) > EPS;
  });
  return area(clean) > AREA_EPS ? clean : [];
}

const opposite = line => line.map(v => -v);
const difference = (a, b) => a.map((v, i) => v - b[i]);
const samePlane = (a, b) => a.every((v, i) => Math.abs(v - b[i]) < EPS);

/** Occupied storey outlines for each walled cutter, in convex CCW pieces. */
export function roofInteriors(levels, polygons) {
  return section => isSupported(section) ? [] : levels.filter(level => roofInStorey(section, level))
    .flatMap(level => polygons.get(level.id) || []);
}

export const roofInStorey = (section, level) => level.elevation + .5 < section.plate
  && section.plate <= level.elevation + level.ceiling + 2;

/** A lower walled roof stops inside the authored footprint of a higher roof
 * carried by the same storey. Keep these cuts on the sections shared by wall,
 * mesh and water queries; high-edge growth does not move the cutter outline.
 * Walled area roofs arrive as authored rectangular partitions from the bridge. */
export function tuckedSections(sections, levels, authored = sections) {
  if (globalThis.__roofJoinDisabledForTests === true || sections.length < 2) return sections;
  // Plate windows overlap: the lowest matching level owns the section once.
  const {sameRoof} = mitrePlan(sections);
  const ordered = [...levels].sort((a, b) => a.elevation - b.elevation);
  const rects = sections.map(bounds), memberships = sections.map(s =>
    isSupported(s) ? null : ordered.find(l => roofInStorey(s, l)));
  const faces = new Map(), getFaces = s => {
    if (!faces.has(s)) faces.set(s, sectionFaces(s, 0));
    return faces.get(s);
  };
  let result = sections;
  sections.forEach((section, i) => {
    const cuts = [];
    sections.forEach((other, j) => {
      if (i === j || !boundsOverlap(rects[i], rects[j]) || isDormerOf(other, section)) return;
      const dormerClip = isDormerOf(section, other);
      if (!dormerClip && (!memberships[i] || sameRoof(section, other)
        || memberships[i].elevation !== memberships[j]?.elevation)) return;
      const outline = dormerClip ? null : rectangle(authored[j].rect).map(p => roofPoint(authored[j], p));
      // A junction shed's discarded high edge cannot cover the higher roof
      // or become a tuck cutter, even where its extrapolated top is higher.
      const highCuts = other.kind === 'shed'
        ? shedRakeHighCuts(other, section, gableRakeClipFaces(section, sections), false) : [];
      for (const face of getFaces(section)) for (const upper of getFaces(other)) {
        const delta = difference(upper.plane, face.plane);
        // Equal surfaces retain the existing coplanar ownership rule.
        delta[2] -= EPS;
        let polygon = clip(face.polygon, delta);
        for (const line of [...insideEdges(upper.polygon), ...(outline ? insideEdges(outline) : [])]) polygon = clip(polygon, line);
        let retained = polygon.length ? [polygon] : [];
        for (const cut of highCuts) retained = retained.flatMap(piece => subtract(piece, cut));
        for (const polygon of retained) cuts.push({polygon, bounds: polygonBounds(polygon),
          cover: dormerClip ? null : roofSource(other)});
      }
    });
    if (cuts.length) {
      if (result === sections) result = [...sections];
      result[i] = roofCopy(section);
      registerCuts(result[i], section, cuts);
    }
  });
  return shareMitrePlan(sections, result);
}

const recordOwner = section => section.roof || section.id;
/** True when section is a dormer hosted on other. */
export function isDormerOf(section, other) {
  if (!section || !other || section === other || other.dormer_of) return false;
  if (section.dormer_of) {
    if (section.roof) return recordOwner(other) === section.roof;
    return Array.isArray(section.dormer_of) && Array.isArray(other.rect)
      && section.dormer_of.every((v, i) => Math.abs(v - other.rect[i]) <= 1e-3);
  }
  // Shared record ids also label ordinary roof partitions and lower sheds.
  // The bridge's inferred dormer form is a cross gable; other forms need the
  // explicit dormer_of marker before they may be clipped by a parent.
  return !!(section.kind === 'gable' && section.roof && section.roof !== section.id && other.id === section.roof
    && !isSupported(section) && !isSupported(other));
}
/** Build a single per-building dormer -> parent[] lookup. Returns null when
 * no section in the building is a dormer, keeping ordinary buildings allocation-free. */
export function dormerParentsMap(sections) {
  let map = null, ids = null;
  for (let i = 0; i < sections.length; i++) {
    const section = sections[i];
    if (!section.dormer_of) {
      // Split partitions share a roof id no section carries; only a section
      // whose roof names another section can be a shared-record dormer.
      if (section.kind !== 'gable' || !section.roof || section.roof === section.id || isSupported(section)) continue;
      if (!ids) ids = new Set(sections.map(s => s.id));
      if (!ids.has(section.roof)) continue;
    }
    for (let j = 0; j < sections.length; j++) {
      if (i === j) continue;
      const other = sections[j];
      if (!isDormerOf(section, other)) continue;
      if (!map) map = new Map();
      let parents = map.get(section);
      if (!parents) { parents = []; map.set(section, parents); }
      parents.push(other);
    }
  }
  return map;
}

/** Convex cells of the wall opening, in building coordinates. The parent's
 * top and the dormer's surviving-above-parent footprint define the cut. */
export function dormerOpeningPolygons(section, parents, { floorZ = -Infinity, ceilingZ = Infinity, masks = null, exclude = [] } = {}) {
  const bearing=rectangle(section.rect).map(p=>roofPoint(section,p)), result=[];
  const counterclockwise=poly=>area(poly)<0?[...poly].reverse():poly;
  masks=masks?.map(counterclockwise);exclude=exclude.map(counterclockwise);
  for (const parent of parents || []) for (const lower of sectionFaces(parent))
    for (const upper of sectionFaces(section)) {
      let polygon=clip(upper.polygon,difference(upper.plane,lower.plane));
      for (const edge of [...insideEdges(lower.polygon),...insideEdges(bearing)]) polygon=clip(polygon,edge);
      // A flat room only reaches the opening where the parent's underside
      // is below its set ceiling. The remainder belongs to the attic.
      if(Number.isFinite(ceilingZ))polygon=clip(polygon,[-lower.plane[0],-lower.plane[1],
        ceilingZ-lower.plane[2]+ROOF_THICKNESS*Math.hypot(lower.plane[0],lower.plane[1],1)+.02]);
      if(Number.isFinite(floorZ))polygon=clip(polygon,[upper.plane[0],upper.plane[1],upper.plane[2]-floorZ]);
      let pieces=polygon.length?[polygon]:[];
      if(masks)pieces=masks.map(mask=>{
        let part=polygon;for(const edge of insideEdges(mask))part=clip(part,edge);return part;
      }).filter(p=>p.length);
      for(const cut of exclude)pieces=pieces.flatMap(p=>subtract(p,cut));
      result.push(...pieces.filter(p=>area(p)>1e-6));
    }
  return result;
}
const mitrePlans = new WeakMap(), derivedMitrePlans = new WeakMap(), roofSources = new WeakMap();
const roofSource = section => roofSources.get(section) || section;
function roofCopy(section, fields = {}) {
  const copy = {...section, ...fields};roofSources.set(copy, roofSource(section));return copy;
}
// Each geometry pass decides eligible pairs once. Copies and filtered cutter
// lists reuse that decision; group membership alone never suppresses a join.
// Every consumer array has its own plan or consists entirely of sections from
// one shared plan, including mixed authored/grown cutter lists.
// Joined passes that bind pair decisions own copies of every section:
// interleaved calls on raw records must never replace a yielded pass's plan.
function mitrePlan(sections, ordinary = null) {
  if (!ordinary && mitrePlans.has(sections)) return mitrePlans.get(sections);
  const shared = !ordinary && sections.length && derivedMitrePlans.get(sections[0]);
  if (shared && sections.every(s => derivedMitrePlans.get(s) === shared)) {
    // Mesh groups contain a subset of the already prepared building list.
    const indices = new Map(sections.map((s,i) => [roofSource(s),i]));
    const additions = sections.map(s => (shared.rows.get(roofSource(s)) || [])
      .filter(row => indices.has(row.partnerSource))
      .map(row => ({...row, partnerIndex:indices.get(row.partnerSource)})));
    const plan = {...shared, additions};mitrePlans.set(sections,plan);return plan;
  }
  const additions = mitreAdditions(sections, ordinary), partners = new Map();
  additions.forEach((rows, i) => partners.set(roofSource(sections[i]),
    new Set(rows.map(row => roofSource(sections[row.partnerIndex])))));
  const sameRoof = (a,b) => recordOwner(a) === recordOwner(b)
    || !!partners.get(roofSource(a))?.has(roofSource(b));
  const rows = new Map(sections.map((s,i) => [roofSource(s), additions[i].map(row =>
    ({...row, partnerSource:roofSource(sections[row.partnerIndex])}))]));
  const plan = {additions, sameRoof, rows};mitrePlans.set(sections, plan);return plan;
}
function shareMitrePlan(source, result) {
  if (mitrePlans.has(source)) {
    const plan = mitrePlans.get(source);
    // A no-mitre/tuck pass may still contain authored records. Only copies
    // belong to this pass; binding raw objects would leak its decisions into
    // later passes on a fresh array after an in-place authored edit.
    if (result.every(s => roofSources.has(s))) mitrePlans.set(result, plan);
    result.forEach(s => { if (roofSources.has(s)) derivedMitrePlans.set(s,plan); });
  }
  return result;
}
const polygonBounds = polygon => [Math.min(...polygon.map(p=>p[0])), Math.min(...polygon.map(p=>p[1])),
  Math.max(...polygon.map(p=>p[0])), Math.max(...polygon.map(p=>p[1]))];
const boundsOverlap = (a, b) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];

function registerCuts(copy, source, additions) {
  const rows = [...(tuckCuts.get(source)?.rows || []), ...additions];
  tuckCuts.set(copy, {polygons: rows.map(r => r.polygon), rows, bounds: [
    Math.min(...rows.map(r => r.bounds[0])), Math.min(...rows.map(r => r.bounds[1])),
    Math.max(...rows.map(r => r.bounds[2])), Math.max(...rows.map(r => r.bounds[3]))]});
}

/** Outside-corner shed legs keep the lower plane in their shared square.
 * Derived cuts share the tuck store, including its height and shell consumers.
 * With source (the same sections after joining/mitring), reuse its pair decisions
 * and clip its cuts to both legs' authored bounds for supported ceilings and ends. */
export function mitredSections(sections, { source = null } = {}) {
  if (globalThis.__roofJoinDisabledForTests === true || sections.length < 2) return sections;
  const rects = sections.map(bounds);
  if (source) {
    let result = sections;
    sections.forEach((section, i) => {
      const rows = (tuckCuts.get(source[i])?.rows || []).filter(row => row.line).flatMap(row => {
        let polygon = row.polygon;
        for (const index of [i, row.partnerIndex])
          for (const edge of insideEdges(rectangle(rects[index]))) polygon = clip(polygon, edge);
        return polygon.length ? [{...row, polygon, bounds: polygonBounds(polygon)}] : [];
      });
      if (!rows.length) return;
      if (result === sections) result = [...sections];
      result[i] = roofCopy(section);registerCuts(result[i], section, rows);
    });
    if (mitrePlans.has(source))
      result = result.map((s, i) => s === sections[i] ? roofCopy(s) : s);
    return shareMitrePlan(source, result);
  }
  const {additions} = mitrePlan(sections);
  if (!additions.some(rows => rows.length)) return sections;
  return shareMitrePlan(sections, sections.map((s, i) => {
    const copy = roofCopy(s);
    if (additions[i].length) registerCuts(copy, s, additions[i]);
    return copy;
  }));
}

function mitreAdditions(sections, ordinary = null) {
  const rects = sections.map(bounds), additions = sections.map(() => []);
  for (let i = 0; i < sections.length; i++) for (let j = i + 1; j < sections.length; j++) {
    const a = sections[i], b = sections[j];
    if (ordinary?.get(roofSource(a))?.has(roofSource(b))) continue;
    // Rotated footprints need local polygon intersections, not world AABBs.
    // Leave them unchanged until that case has its own wraparound fixtures.
    if (a.roof_frame || b.roof_frame || a.kind !== 'shed' || b.kind !== 'shed'
        || (a.roof_group || recordOwner(a)) !== (b.roof_group || recordOwner(b)) || !a.low_side || !b.low_side
        || a.low_side[0] === b.low_side[0] || !boundsOverlap(rects[i], rects[j])) continue;
    const overlap = [Math.max(rects[i][0], rects[j][0]), Math.max(rects[i][1], rects[j][1]),
      Math.min(rects[i][2], rects[j][2]), Math.min(rects[i][3], rects[j][3])];
    const delta = difference(planes(a)[0], planes(b)[0]), scale = Math.hypot(delta[0], delta[1]);
    if (scale <= EPS) continue;
    const line = delta.map(v => v / scale), polygon = rectangle(overlap);
    const cuts = [clip(polygon, line), clip(polygon, opposite(line))];
    if (!cuts.every(p => p.length)) continue;
    // A hip cut leaves the eave and the connection to the rest of each leg.
    // In a valley the above-plane region instead cuts that continuation on
    // the wall side. Compare the planes at these edges; side names alone
    // cannot distinguish an inside corner from a mirrored outside corner.
    // The shared overlap's connection edges must reach the same wall-line
    // height on both legs; otherwise this corner keeps the ordinary join.
    const keepsLeg = (s, r, comparison, shared) => {
      const axis = s.low_side[0] === 'x' ? 0 : 1, across = 1 - axis;
      const edges = [];
      const eave = axis + (s.low_side[1] === '1' ? 2 : 0);
      if (Math.abs(shared[eave] - r[eave]) <= EPS) edges.push([axis, r[eave]]);
      const high = axis + (s.low_side[1] === '1' ? 0 : 2);
      if (Math.abs(shared[high] - r[high]) > EPS) edges.push([axis, shared[high]]);
      for (const end of [across, across + 2])
        if (Math.abs(shared[end] - r[end]) > EPS) edges.push([across, shared[end]]);
      return edges.every(([fixed, at]) => [shared[1-fixed], shared[3-fixed]].every(u => {
        const p = [0,0];p[fixed] = at;p[1-fixed] = u;
        return valueAt(comparison, ...p) <= EPS;
      }));
    };
    // Wall-line agreement is measured at the bearing rectangles. Unequal
    // pitches extend different distances vertically over the same overhang;
    // those extensions must not turn a valid authored hip into a valley.
    // Legacy sections retain their existing overhang-based eligibility.
    const [ra,rb] = a.roof_group && b.roof_group ? [a.rect,b.rect] : [rects[i],rects[j]];
    const bearing = [Math.max(ra[0],rb[0]),Math.max(ra[1],rb[1]),
      Math.min(ra[2],rb[2]),Math.min(ra[3],rb[3])];
    if (bearing[0] >= bearing[2] || bearing[1] >= bearing[3]
        || !keepsLeg(a, ra, line, bearing) || !keepsLeg(b, rb, opposite(line), bearing)) continue;
    for (const [index, polygon, comparison, ties, partnerIndex] of [[i,cuts[0],line,false,j],[j,cuts[1],opposite(line),true,i]])
      additions[index].push({polygon, bounds: polygonBounds(polygon), line: comparison, ties,
        partnerIndex});
  }
  return additions;
}

/** Grow only the uphill footprint, leaving the low-edge anchored plane alone.
 * Probe authored sections so joins never depend on section iteration order. */
export function joinedSections(sections) {
  if (globalThis.__roofJoinDisabledForTests === true || sections.length < 2
      || !sections.some(s => s.kind === 'shed')) return sections;
  // Compute afresh on a pass-owned array, bypassing any input section cache.
  // Never clear or rebind an input's plan while another consumer may use it.
  sections = [...sections];
  const ordinary = new Map(), initial = mitrePlan(sections, ordinary);
  const sameRoof = (a,b) => initial.sameRoof(a,b) && !ordinary.get(roofSource(a))?.has(roofSource(b));
  let result;
  for (;;) {
    result = growJoinedSections(sections, sameRoof);
    // Once demoted, a pair is never re-mitred within the same join.
    const grown = mitrePlan(result, ordinary).additions;
    let retry = false;
    initial.additions.forEach((rows,i) => rows.forEach(({partnerIndex:j}) => {
      if (j <= i || recordOwner(sections[i]) === recordOwner(sections[j])
          || ordinary.get(roofSource(sections[i]))?.has(roofSource(sections[j]))
          || grown[i].some(row => row.partnerIndex === j)) return;
      // Uphill growth invalidated this hip. Probe its ordinary join as well;
      // no pair may skip joining unless it still mitres on the grown bounds.
      for (const [a,b] of [[sections[i],sections[j]],[sections[j],sections[i]]]) {
        const source = roofSource(a);
        if (!ordinary.has(source)) ordinary.set(source,new Set());
        ordinary.get(source).add(roofSource(b));
      }
      retry = true;
    }));
    if (!retry) break;
  }
  // Ordinary joins need no shared pair decisions and retain their old identities.
  // A mitre (including a demoted retry) owns every section it binds, even an
  // untouched house roof, so another caller on raw records cannot replace it.
  const plan = mitrePlans.get(result);
  if (!initial.additions.some(rows => rows.length) && !plan.additions.some(rows => rows.length)) return result;
  return shareMitrePlan(result, result.map(s => roofCopy(s)));
}

function growJoinedSections(sections, sameRoof) {
  let result = sections;
  const rects = sections.map(bounds), faceCache = new Map();
  for (let index = 0; index < sections.length; index++) {
    const section = sections[index];
    if (section.kind !== 'shed' || !section.low_side) continue;
    const axis = section.low_side[0] === 'x' ? 0 : 1, across = 1-axis;
    const sign = section.low_side[1] === '0' ? 1 : -1;
    const local = section.roof_frame ? {...section, roof_frame:null} : section;
    const r = bounds(local), edge = axis + (sign > 0 ? 2 : 0);
    const ends = [r[across], r[across+2]].map(u => {
      const p = [0,0];p[axis]=r[edge];p[across]=u;return roofPoint(section,p);
    });
    const highBounds = polygonBounds(ends);
    // Unrelated roofs never create planes, faces or shell repair work.
    const nearby = sections.filter((other,j) => j !== index && !isDormerOf(other, section) && !sameRoof(other, section)
      && (isSupported(section) || !isSupported(other))
      && rects[j][0] <= highBounds[2]+3 && rects[j][2] >= highBounds[0]-3
      && rects[j][1] <= highBounds[3]+3 && rects[j][3] >= highBounds[1]-3);
    if (!nearby.length) continue;
    const plane = planes(section)[0], origin = roofPoint(section,[0,0]);
    const step = [0,0];step[axis]=sign;
    const direction = roofPoint(section,step).map((v,i)=>v-origin[i]);
    const rise = plane[0]*direction[0]+plane[1]*direction[1];
    if (rise <= EPS) continue;
    const thickness = isSupported(section) ? section.thickness_ft ?? ROOF_THICKNESS : ROOF_THICKNESS;
    let distance = 0;
    for (const other of nearby) {
      // Exact segment-to-footprint distance after the cheap world bounds test.
      const otherLocal = other.roof_frame ? {...other,roof_frame:null} : other;
      const footprint = rectangle(bounds(otherLocal)).map(p=>roofPoint(other,p));
      if (!nearRoofEdge(ends, footprint, 3)) continue;
      const samples=[ends[0],ends[0].map((v,i)=>(v+ends[1][i])/2),ends[1]];
      // An awning already tucked beneath a house eave keeps its authored wall
      // connection, including slightly skewed wall frames from migration.
      if (isSupported(section) && !isSupported(other) && samples.every(p=>{
        const z=sectionHeight(other,...p);
        return z!==null && valueAt(plane,...p)-thickness<=z+EPS;
      })) continue;
      if (!faceCache.has(other)) faceCache.set(other,sectionFaces(other,0));
      for (const p of samples) {
        const top = [], soffit = [];
        for (const face of faceCache.get(other)) {
          if (valueAt(plane,...p) < valueAt(face.plane,...p) - EPS) continue;
          const slope = rise-face.plane[0]*direction[0]-face.plane[1]*direction[1];
          if (Math.abs(slope)<=EPS) continue;
          for (const [depth,hits] of [[0,top],[thickness,soffit]]) {
            const d=(valueAt(face.plane,...p)-valueAt(plane,...p)+depth)/slope;
            if (d < -EPS || d > 6+EPS) continue;
            const q=p.map((v,i)=>v+direction[i]*d);
            if (insidePolygon(face.polygon,...q)) hits.push(Math.max(0,d));
          }
        }
        // If the authored slab already straddles the other top, its soffit
        // contact is behind the edge; only the forward top contact is needed.
        const start=sectionHeight(other,...p),own=valueAt(plane,...p);
        if (!soffit.length && start!==null && own>=start-EPS && own-thickness<=start+EPS) soffit.push(0);
        if (top.length && soffit.length) {
          const needed=Math.max(Math.min(...top),Math.min(...soffit));
          if (needed>EPS && needed<=6+EPS) distance=Math.max(distance,needed);
        }
      }
    }
    if (distance>EPS) {
      if (result===sections) result=[...sections];
      const rect=[...section.rect];rect[edge]+=sign*distance;
      result[index]=roofCopy(section,{rect});
    }
  }
  return result;
}

function nearRoofEdge([p,q], polygon, distance) {
  if ([p,q].some(v=>insidePolygon(polygon,...v))) return true;
  const pointDistance = (v,a,b) => {
    const dx=b[0]-a[0],dy=b[1]-a[1],length=dx*dx+dy*dy;
    const t=length ? Math.max(0,Math.min(1,((v[0]-a[0])*dx+(v[1]-a[1])*dy)/length)) : 0;
    return Math.hypot(v[0]-a[0]-t*dx,v[1]-a[1]-t*dy);
  };
  const cross=(a,b,v)=>(b[0]-a[0])*(v[1]-a[1])-(b[1]-a[1])*(v[0]-a[0]);
  return polygon.some((a,j)=>{
    const b=polygon[(j+1)%polygon.length];
    const intersects=cross(p,q,a)*cross(p,q,b)<=0 && cross(a,b,p)*cross(a,b,q)<=0
      && Math.max(Math.min(a[0],b[0]),Math.min(p[0],q[0]))<=Math.min(Math.max(a[0],b[0]),Math.max(p[0],q[0]))
      && Math.max(Math.min(a[1],b[1]),Math.min(p[1],q[1]))<=Math.min(Math.max(a[1],b[1]),Math.max(p[1],q[1]));
    return intersects || Math.min(pointDistance(p,a,b),pointDistance(q,a,b),
      pointDistance(a,p,q),pointDistance(b,p,q))<=distance+EPS;
  });
}

/** One clipping rule for skins, shells and plan-only rain/gutter consumers.
 * Different roofs keep their top or pass below the other slab outside walls.
 * Authored partitions of the same roof keep roofMesh's envelope ownership. */
export function roofSolids(sections, { cutters = sections, interior = () => [], thickness = 0.25, openDormers = true, ...options } = {}) {
  if (globalThis.__roofJoinDisabledForTests === true) return roofMesh(sections, {...options,openDormers});
  const {sameRoof} = mitrePlan(cutters);
  const rects = cutters.map(bounds), candidates = new Map();
  for (const section of sections) {
    const rect = bounds(section), supported = isSupported(section);
    const others = cutters.filter((other, i) => section !== other
      && boundsOverlap(rect, rects[i])
      && (openDormers || !isDormerOf(other,section))
      && (!sameRoof(section, other) || isDormerOf(section, other) || isDormerOf(other, section))
      && (supported || !isSupported(other)));
    if (others.length) candidates.set(section, others);
  }
  // Preserve the old geometry and skip all join/face work for unrelated roofs.
  return roofMesh(sections, { ...options, openDormers, rakeCutters: cutters, join: candidates.size ? { candidates, interior, thickness, sameRoof } : null });
}

/** Lower roofs approaching a gable wall own the space below their tops on
 * its outside. Restrict the cut to that end's overhang, never the house skin
 * inside the wall. The underside-only interior variant follows the overlap
 * through the slab so an open cut cannot reveal uncut soffit farther inside.
 * Use surviving faces when called from the generator. */
const rakeContactsByList=new WeakMap();
export function gableRakeClipFaces(section, others, facesFor = sectionFaces, interior = false) {
  if (interior) return gableRakeInteriorFaces(section,gableRakeClipFaces(section,others,facesFor));
  if (facesFor!==sectionFaces) return rakeContacts(section,others,facesFor);
  let cache=rakeContactsByList.get(others);
  if (!cache) { cache=new Map();rakeContactsByList.set(others,cache); }
  if (!cache.has(section)) cache.set(section,rakeContacts(section,others,facesFor));
  return cache.get(section);
}

/** The same contact, extended only through the cut's slab depth. */
export function gableRakeInteriorFaces(section, contacts) {
  return contacts.flatMap(face => {
    const across = 1 - face.axis, lo = section.rect[across], hi = section.rect[across + 2];
    const wall = section.rect[face.axis + (face.sign > 0 ? 2 : 0)];
    const polygon = face.polygon.map(p => roofPoint(section, p, true));
    const lower = [0, 0, -lo], upper = [0, 0, hi];
    lower[across] = 1; upper[across] = -1;
    // Only the bearing span needs the slab-depth continuation. Split at its
    // ends so the exterior eave soffit and closing edge still reach the wall.
    // An aligned shed now stops at this wall on its entire width. There is
    // no lower skin inside it to follow; retain the higher underside there.
    const stoppedShed = shedRakeHighCuts(face.section, section, [face], false).length > 0;
    const shifted = (poly, interior) => poly.map(p => {
      const q = [...p];
      // The clipper admits 1e-5 ft outside a face. Put the exterior cut just
      // beyond that tolerance so a vertical band ON the wall is not erased.
      if (Math.abs(q[face.axis] - wall) < 1e-6)
        q[face.axis] += face.sign * (interior && !stoppedShed ? -(ROOF_THICKNESS + FASCIA.proudFt) : 1e-4);
      return q;
    });
    const inside = shifted(clip(clip(polygon, lower), upper), true);
    return [shifted(clip(polygon, opposite(lower)), false), inside, shifted(clip(polygon, opposite(upper)), false)]
      .filter(p => p.length).map(polygon => ({...face, polygon: polygon.map(p => roofPoint(section, p))}));
  });
}

function rakeContacts(section, others, facesFor) {
  if (!['gable','hip'].includes(section.kind)) return [];
  const axis=section.ridge==='y'?1:0, across=1-axis, result=[];
  const ownBounds=bounds(section), {sameRoof}=mitrePlan(others);
  const rawCache=new Map(),survivingCache=new Map();
  const rawFaces=s=>{if(!rawCache.has(s))rawCache.set(s,sectionFaces(s));return rawCache.get(s);};
  const surviving=s=>{if(!survivingCache.has(s))survivingCache.set(s,facesFor===sectionFaces?rawFaces(s):facesFor(s));return survivingCache.get(s);};
  const ownPlanes=planes(section);
  let ownFaces;
  for (const other of others) {
    if (other===section || isDormerOf(other,section) || isDormerOf(section,other)
        || sameRoof(section,other) || (!isSupported(section)&&isSupported(other))
        || !boundsOverlap(ownBounds,bounds(other))) continue;
    const source=roofSource(other);
    const approach=rectangle(bounds({...source,roof_frame:null})).map(p=>roofPoint(source,p));
    const local=approach.map(p=>roofPoint(section,p,true));
    let otherFaces;
    for (const end of [0,1]) {
      if (!['gable','clip'].includes(endKind(section,`${'xy'[axis]}${end}`))) continue;
      const wall=section.rect[axis+end*2], sign=end?1:-1;
      const distances=local.map(p=>sign*(p[axis]-wall));
      if (!distances.some(d=>d>EPS) || !distances.some(d=>d<=EPS)) continue;
      // A gable wing running deep into the bearing area forms a valley.
      // An end contact can penetrate only the rake/slab connection zone.
      if (['gable','hip'].includes(other.kind)) {
        const bearing=rectangle(source.rect).map(p=>roofPoint(section,roofPoint(source,p),true));
        const depth=Math.max(...bearing.map(p=>-sign*(p[axis]-wall)));
        if (depth>(section.overhang||0)+(other.overhang||0)+ROOF_THICKNESS+FASCIA.depthFt+EPS) continue;
      }
      ownFaces ||= rawFaces(section);
      otherFaces ||= surviving(other);
      const ownPeak=Math.max(...ownFaces.flatMap(f=>f.polygon.map(p=>valueAt(f.plane,...p))));
      const otherSkin=rawFaces(other),otherPeak=Math.max(...otherSkin.flatMap(f=>f.polygon.map(p=>valueAt(f.plane,...p))));
      if (ownPeak<=otherPeak+.05) continue;
      // A valley wing's ridge enters the bearing area above this roof. It is
      // not a lower roof dying into an end wall. Test finite ridge vertices,
      // including hip ridges, instead of extrapolating its planes.
      if (['gable','hip'].includes(other.kind)) {
        const peak=otherPeak;
        const bearing=rectangle(section.rect).map(p=>roofPoint(section,p));
        const vertices=otherSkin.flatMap(f=>{
          let poly=f.polygon;
          for (const edge of insideEdges(bearing)) poly=clip(poly,edge);
          return poly.map(p=>[...p,valueAt(f.plane,...p)]);
        });
        if (vertices.some(p=>p[2]>peak-.001 && (()=>{
          const q=roofPoint(section,p,true);
          return covers(section.rect,...q) && Math.min(...ownPlanes.map(pl=>valueAt(pl,...p)))<p[2]-.05;
        })())) continue;
      }
      const line=[0,0,0];line[axis]=sign;line[2]=-sign*wall;
      const outside=section.roof_frame?rotatePlane(section,line):line;
      // Classify only within the approaching roof's finite footprint. The
      // skin can have moved to the exact surface intersection. A small
      // tolerance admits that boundary, without extrapolating toward the ridge.
      const upper=ownFaces.some(own=>otherSkin.some(face=>{
        let overlap=clip(own.polygon,outside);
        for (const edge of insideEdges(face.polygon)) overlap=clip(overlap,edge);
        const delta=difference(own.plane,face.plane);delta[2]+=other.kind==='shed'?.001:-.05;
        return clip(overlap,delta).length>0;
      }));
      if (!upper) continue;
      const outer=bounds({...section,roof_frame:null})[axis+end*2]+sign*FASCIA.proudFt;
      // Only the slab cut immediately behind the end wall needs an interior
      // continuation; the wall closes the attic beyond it.
      const inner=wall;
      const at=(u,v)=>roofPoint(section,axis===0?[v,u]:[u,v]);
      // Pure eave/valley contacts never enter the gable above its plate.
      // Decide for the whole approaching roof, keeping all of a hip's facets.
      const abovePlate=otherSkin.some(face=>{
        const points=face.polygon.map(p=>roofPoint(section,p,true)),hits=[];
        for(let i=0;i<points.length;i++){
          const a=points[i],b=points[(i+1)%points.length],da=a[axis]-wall,db=b[axis]-wall;
          if(Math.abs(da)<=EPS)hits.push(a[across]);
          if((da<0)!==(db<0))hits.push(a[across]+da/(da-db)*(b[across]-a[across]));
        }
        if(hits.length<2)return false;
        const lo=Math.max(section.rect[across],Math.min(...hits)),hi=Math.min(section.rect[across+2],Math.max(...hits));
        return hi>lo+EPS&&Math.max(...[lo,hi].map(u=>valueAt(face.plane,...at(u,wall))))>section.plate+.05;
      });
      if(!abovePlate)continue;
      for (const face of otherFaces) {
        const faceLocal=face.polygon.map(p=>roofPoint(section,p,true)),hits=[];
        for (let i=0;i<faceLocal.length;i++) {
          const a=faceLocal[i],b=faceLocal[(i+1)%faceLocal.length];
          const da=a[axis]-wall,db=b[axis]-wall;
          if (Math.abs(da)<=EPS) hits.push(a[across]);
          if ((da<0)!==(db<0)) hits.push(a[across]+da/(da-db)*(b[across]-a[across]));
        }
        if (hits.length<2 || Math.max(...hits)-Math.min(...hits)<=EPS) continue;
        let lo=Math.min(...hits),hi=Math.max(...hits);
        // Continue only through the thickness/depth band beside the surviving
        // lower skin. Expanding to the ridge erases unrelated interior soffit.
        const contactLo=lo,contactHi=hi;
        for (const own of ownFaces) {
          const span=own.polygon.map(p=>roofPoint(section,p,true)[across]);
          const flankLo=Math.min(...span),flankHi=Math.max(...span);
          if (flankHi<contactLo-EPS || flankLo>contactHi+EPS) continue;
          const pa=at(contactLo,wall),pb=at(contactHi,wall);
          const delta=difference(own.plane,face.plane);
          const slope=Math.abs(valueAt(delta,...pb)-valueAt(delta,...pa))/(contactHi-contactLo);
          if (slope>EPS) {
            const reach=(ROOF_THICKNESS+FASCIA.depthFt)/slope;
            lo=Math.min(lo,Math.max(flankLo-FASCIA.proudFt,contactLo-reach));
            hi=Math.max(hi,Math.min(flankHi+FASCIA.proudFt,contactHi+reach));
          }
        }
        if (other.kind!=='shed') {
          const span=otherSkin.filter(f=>samePlane(f.plane,face.plane))
            .flatMap(f=>f.polygon.map(p=>roofPoint(section,p,true)[across]));
          if(!span.length)continue;
          lo=Math.max(lo,Math.min(...span));hi=Math.min(hi,Math.max(...span));
        }
        const strip=[at(lo,inner),at(hi,inner),at(hi,outer),at(lo,outer)];
        if (area(strip)<0) strip.reverse();
        const touches=ownFaces.some(own=>{
          let overlap=strip;
          for (const edge of insideEdges(own.polygon)) overlap=clip(overlap,edge);
          const delta=difference(face.plane,own.plane);delta[2]+=FASCIA.depthFt;
          let exposed=[clip(overlap,delta)].filter(p=>p.length);
          // An end underneath a third roof is an interior join, not an
          // exposed gable wall. It must not release walls below that roof.
          for (const cover of others) {
            if (cover===section||cover===other||sameRoof(cover,other)
                ||(!isSupported(section)&&isSupported(cover))||isDormerOf(cover,section)) continue;
            for (const f of surviving(cover)) {
              const above=difference(f.plane,own.plane);above[2]-=.001;
              const cutter=clip(f.polygon,above);
              exposed=exposed.flatMap(p=>subtract(p,cutter));
            }
            if (!exposed.length) break;
          }
          return exposed.length>0;
        });
        if (touches && sign*(outer-wall)>EPS) result.push({plane:face.plane,section:other,polygon:strip,axis,sign});
      }
    }
  }
  return result;
}

/** Close the cut through a rake slab on the approaching roof's top plane.
 * The top and underside meet that plane at different places: clipping their
 * triangles alone leaves an open wedge through which the interior soffit shows. */
export function gableRakeCaps(section, others, thickness = ROOF_THICKNESS, facesFor = sectionFaces, contacts = null) {
  const positions=[],emitted=[];
  contacts ??= gableRakeClipFaces(section,others,facesFor,true);
  for (const contact of contacts) for (const face of facesFor(section)) {
    let polygon=face.polygon;
    for (const line of insideEdges(contact.polygon)) polygon=clip(polygon,line);
    polygon=clip(polygon,difference(face.plane,contact.plane));
    const bottom=difference(contact.plane,face.plane);bottom[2]+=thickness;
    polygon=clip(polygon,bottom);
    if (!polygon.length) continue;
    let pieces=[polygon];
    // The approaching skin already closes its own part of this plane.
    // Cap only the remaining opening, avoiding coplanar trim over roofing.
    for (const cover of facesFor(contact.section)) if (samePlane(cover.plane,contact.plane))
      pieces=pieces.flatMap(p=>subtract(p,cover.polygon));
    for (const previous of emitted) if (samePlane(previous.plane,contact.plane))
      pieces=pieces.flatMap(p=>subtract(p,previous.polygon));
    for (const piece of pieces) {
      emitted.push({plane:contact.plane,polygon:piece});
      const cap=[];triangulate(piece,p=>[...p,valueAt(contact.plane,...p)],cap);
      // The retained solid is above this cut: its closing face looks down.
      for (let i=0;i<cap.length;i+=9) positions.push(...cap.slice(i,i+3),...cap.slice(i+6,i+9),...cap.slice(i+3,i+6));
    }
  }
  return positions;
}

/** Positive spans where an approach crosses a finite exterior bearing wall.
 * Occupied cutters are triangulated cells: only their union's inside/open
 * transition is a wall, never a shared diagonal or an opposite-side floor. */
function wallApproachSpans(approach, footprint, a, b, line, occupied) {
  const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
  if (length <= EPS) return [];
  const tx = (b[0] - a[0]) / length, ty = (b[1] - a[1]) / length;
  const scale = Math.hypot(line[0], line[1]), nx = line[0] / scale, ny = line[1] / scale;
  const along = p => (p[0] - a[0]) * tx + (p[1] - a[1]) * ty;
  const crossings = polygon => polygon.flatMap((p, i) => {
    const q = polygon[(i + 1) % polygon.length], dp = valueAt(line, ...p), dq = valueAt(line, ...q);
    const hits = Math.abs(dp) / scale <= EPS ? [along(p)] : [];
    if ((dp < 0) !== (dq < 0)) {
      const t = dp / (dp - dq);
      hits.push(along(p.map((v, k) => v + t * (q[k] - v))));
    }
    return hits;
  });
  const hits = crossings(approach);
  if (!hits.length) return [];
  const approachLo = Math.max(0, Math.min(...hits)), approachHi = Math.min(length, Math.max(...hits));
  const probe = 1e-4;
  if (approachHi - approachLo <= probe) return [];
  const outer = crossings(footprint);
  if (!outer.length) return [];
  const lo = Math.max(0, Math.min(...outer)), hi = Math.min(length, Math.max(...outer));
  if (hi - lo <= probe) return [];
  const cuts = [lo, ...occupied.flatMap(crossings).filter(t => t > lo && t < hi), hi].sort((a,b) => a-b);
  const spans = [];
  for (let i = 1; i < cuts.length; i++) {
    const start = cuts[i-1], end = cuts[i];
    if (end - start <= probe) continue;
    const mid = (start + end) / 2, x = a[0] + tx * mid, y = a[1] + ty * mid;
    if (!occupied.some(poly => insidePolygon(poly, x + probe * nx, y + probe * ny))
        || occupied.some(poly => insidePolygon(poly, x - probe * nx, y - probe * ny))) continue;
    if (spans.length && start - spans.at(-1)[1] <= probe + EPS) spans.at(-1)[1] = end;
    else spans.push([start, end]);
  }
  // Side overhangs share a continuous wall, but corner-only contact with the
  // authored bearing rectangle must never turn an open edge into a wall.
  return spans.filter(([start, end]) => Math.min(end, approachHi) - Math.max(start, approachLo) > probe).map(([start, end]) => [
    [tx, ty, -tx * a[0] - ty * a[1] - start],
    [-tx, -ty, tx * a[0] + ty * a[1] + end],
  ]);
}

/** Face-independent exterior-wall strips, computed once per section pair. */
function roofWallApproaches(section, cutterSection, occupied) {
  const authored = roofSource(section), authoredLocal = {...authored, roof_frame: null};
  const approach = rectangle(authored.rect).map(p => roofPoint(authored, p));
  const footprint = rectangle(bounds(authoredLocal)).map(p => roofPoint(authored, p));
  const bearing = rectangle(cutterSection.rect).map(p => roofPoint(cutterSection, p));
  const bearingEdges = insideEdges(bearing), strips = [];
  const keepWallStrip = i => {
    const line = bearingEdges[i];
    for (const span of wallApproachSpans(approach, footprint, bearing[i], bearing[(i+1)%bearing.length], line, occupied))
      strips.push([opposite(line), ...span]);
  };
  if (section.kind === 'shed') {
    // A shed must project outward from its high edge across the bearing wall.
    const highAxis = section.low_side[0] === 'x' ? 0 : 1;
    const high = [(authored.rect[0] + authored.rect[2]) / 2, (authored.rect[1] + authored.rect[3]) / 2];
    const low = [...high], lowEnd = section.low_side[1] === '0' ? 0 : 2;
    high[highAxis] = authored.rect[highAxis + 2 - lowEnd];
    low[highAxis] = authored.rect[highAxis + lowEnd];
    const highPoint = roofPoint(authored, high), lowPoint = roofPoint(authored, low);
    if (insidePolygon(bearing, ...highPoint))
      for (const [i, line] of bearingEdges.entries())
        if (valueAt(line, ...lowPoint) < -EPS && valueAt(line, ...highPoint) >= -EPS) keepWallStrip(i);
  } else {
    for (const [i, line] of bearingEdges.entries()) {
      const distances = approach.map(p => valueAt(line, ...p));
      if (distances.some(d => d < -EPS) && distances.some(d => d >= -EPS)) keepWallStrip(i);
    }
  }
  return {approach, strips};
}

// A shed's high edge dies into an aligned higher gable wall. The higher
// eave's outside strip is not occupied floor, but cannot grow a shed stub.
export function shedRakeHighCuts(section, higher, contacts, eavesOnly = true) {
  if (section.kind!=='shed' || isSupported(section)) return [];
  const highAxis=section.low_side?.[0]==='x'?0:1,sign=section.low_side?.[1]==='0'?1:-1;
  const r=bounds({...section,roof_frame:null}),mid=[(r[0]+r[2])/2,(r[1]+r[3])/2];
  mid[highAxis]=r[highAxis+(sign>0?2:0)];
  const p=roofPoint(higher,roofPoint(section,mid),true);
  const q=roofPoint(higher,roofPoint(section,mid.map((v,k)=>v+(k===highAxis?sign:0))),true);
  const hb=bounds({...higher,roof_frame:null}),cuts=[];
  for (const contact of contacts) {
    if (contact.section!==section) continue;
    const {axis,sign:endSign}=contact,across=1-axis,wall=higher.rect[axis+(endSign>0?2:0)];
    if ((q[axis]-p[axis])*endSign>-.99 || endSign*(p[axis]-wall)>EPS) continue;
    const a=hb[axis],b=hb[axis+2],lo=endSign>0?a:wall,hi=endSign>0?wall:b;
    const approach=rectangle(r).map(p=>roofPoint(higher,roofPoint(section,p),true)[across]);
    const spans=eavesOnly ? [[hb[across],higher.rect[across]],[higher.rect[across+2],hb[across+2]]]
      : [[Math.min(hb[across],...approach),Math.max(hb[across+2],...approach)]];
    for (const [u,v] of spans) if (v>u+EPS) {
      const poly=axis===0?rectangle([lo,u,hi,v]):rectangle([u,lo,v,hi]);
      cuts.push(poly.map(p=>roofPoint(higher,p)));
    }
  }
  return cuts;
}

function solidPieces(face, section, pieces, faces, { interior, thickness, sameRoof, wallApproaches, rakeApproaches }, removed) {
  const rect = polygonBounds(face.polygon);
  // Use only the surviving cutter footprint. A removed shed high overhang
  // must never notch the higher roof, its soffit, or its wall height query.
  const cutters = faces.flatMap(other => {
    if (other.owner.kind !== 'shed') return [other];
    const cuts = shedRakeHighCuts(other.owner, section, rakeApproaches(section, other.owner), false);
    if (!cuts.length) return [other];
    let polygons = [other.polygon];
    for (const cut of cuts) polygons = polygons.flatMap(piece => subtract(piece, cut));
    return polygons.map(polygon => ({...other, polygon, bounds: polygonBounds(polygon)}));
  });
  for (const other of cutters) {
    const cutterSection = other.owner;
    const dormerClip = isDormerOf(section, cutterSection);
    if (isDormerOf(cutterSection, section)) {
      // The opening is the bearing rectangle, never the roof overhang. Keep
      // the ordinary solid subtraction/removed registry for every shell face.
      let opening=clip(other.polygon,difference(other.plane,face.plane));
      for (const edge of insideEdges(rectangle(cutterSection.rect).map(p=>roofPoint(cutterSection,p))))
        opening=clip(opening,edge);
      if (opening.length) pieces=pieces.flatMap(piece=>subtract(piece,opening,removed));
      continue;
    }
    if (section === cutterSection
        || (!dormerClip && sameRoof(section, cutterSection))
        || (!isSupported(section) && isSupported(cutterSection))) continue;
    if (!boundsOverlap(rect, other.bounds)) continue;
    for (const cut of shedRakeHighCuts(section,cutterSection,rakeApproaches(cutterSection,section),false))
      pieces=pieces.flatMap(piece=>subtract(piece,cut,removed));
    if (!pieces.length) break;
    const delta = difference(other.plane, face.plane);
    // Equal tops are allowed; legacy coplanar ownership still resolves seams.
    if (samePlane(other.plane, face.plane)) continue;
    const below = clip(other.polygon, delta);
    if (!below.length) continue;
    if (dormerClip) {
      // Nothing of a dormer survives below its parent roof's top surface
      // (inside walls, in the slab, or under the parent's overhang).
      pieces = pieces.flatMap(piece => subtract(piece, below, removed));
      if (!pieces.length) break;
      continue;
    }
    if (tuckCuts.get(section)?.rows.some(row => row.cover === roofSource(cutterSection))) {
      // A same-storey cover stops the whole lower shell, including the end
      // overhang bands missed by the authored tuck. A carried gable closes at
      // its wall, so keep the approaching roof beneath that rake until then.
      let stops = [below];
      const {approach, strips} = wallApproaches(section, cutterSection);
      for (const edges of strips) {
        // Exempt only the outside strip along an actual finite wall span.
        let strip = below;
        for (const edge of edges) strip = clip(strip, edge);
        if (strip.length) stops = stops.flatMap(stop => subtract(stop, strip));
      }
      const axis = cutterSection.ridge === 'y' ? 1 : 0;
      const localApproach = approach.map(p => roofPoint(cutterSection, p, true));
      for (const end of [0, 1]) if (['gable', 'clip'].includes(endKind(cutterSection, `${'xy'[axis]}${end}`))) {
        const line = [0, 0, 0], sign = end ? -1 : 1;
        const wallLine = cutterSection.rect[axis + end * 2];
        if (!localApproach.some(p => sign * (p[axis] - wallLine) < -EPS)) continue;
        line[axis] = sign; line[2] = -sign * wallLine;
        if (cutterSection.roof_frame) {
          const rotated = rotatePlane(cutterSection, line);
          stops = stops.map(stop => clip(stop, rotated)).filter(p => p.length);
        } else stops = stops.map(stop => clip(stop, line)).filter(p => p.length);
      }
      for (const stop of stops) pieces = pieces.flatMap(piece => subtract(piece, stop, removed));
      if (!pieces.length) break;
    }
    const depth = isSupported(cutterSection) ? cutterSection.thickness_ft ?? thickness : thickness;
    const slabLine = [-delta[0], -delta[1], depth - delta[2]];
    // A whole face exactly on the soffit passes fully below it.
    const slab = Math.hypot(slabLine[0], slabLine[1]) < EPS && slabLine[2] <= EPS
      ? [] : clip(below, slabLine);
    // A storey's outline can extend beyond this roof (a bay, for example).
    // Only the part inside this section's bearing walls is occupied by it;
    // open air under its overhang must leave a lower roof intact.
    const bearing = rectangle(cutterSection.rect).map(p => roofPoint(cutterSection, p));
    let interiorBelow = below;
    for (const line of insideEdges(bearing)) interiorBelow = clip(interiorBelow, line);
    for (const outline of interior(cutterSection)) {
      let occupied = interiorBelow;
      for (const line of insideEdges(outline)) occupied = clip(occupied, line);
      if (occupied.length) pieces = pieces.flatMap(piece => subtract(piece, occupied, removed));
    }
    // Wall-hung awnings keep their connection under the house eave outside walls.
    if (slab.length && !(isSupported(section) && !isSupported(cutterSection))) {
      // At a gable-end junction the approaching lower skin stays continuous
      // outside the wall. The higher rake is cut to it, rather than biting a
      // slab-thickness V into the lower roof at their surface intersection.
      let slabs=[slab];
      for (const contact of rakeApproaches(cutterSection,section))
        slabs=slabs.flatMap(piece=>subtract(piece,contact.polygon));
      for (const cut of slabs) pieces=pieces.flatMap(piece=>subtract(piece,cut,removed));
    }
    if (!pieces.length) break;
  }
  return pieces;
}

/** A roof contact (valley or mitred hip) has no exposed vertical shell.
 * sections must use the same array/indices the section's mitre plan was computed
 * on: cut rows look up their partner by index in this array. */
export function roofValleyEdge(section, a, b, sections, inset = 0) {
  const {sameRoof} = mitrePlan(sections);
  const mid = a.map((v, i) => (v + b[i]) / 2);
  return sections.some((other, index) => other !== section
    && !isDormerOf(other, section)
    && (!sameRoof(other, section) || isDormerOf(section, other)
      || tuckCuts.get(section)?.rows.some(row => row.line && row.partnerIndex === index))
    && (isSupported(section) || !isSupported(other))
    && covers(bounds(other), mid[0], mid[1])
    && [a, mid, b].every(p => {
      // Float32 mesh corners can land a few ulps outside a rotated footprint.
      const q=inset ? p.map((v,i)=>v+(mid[i]-v)*inset) : p;
      // One section owns boundary queries, but both mitred slabs meet here.
      const z = sameRoof(other, section) && !isDormerOf(section, other)
        ? uncutSectionHeight(other, q[0], q[1]) : sectionHeight(other, q[0], q[1]);
      return z !== null && Math.abs(z - q[2]) < 1e-3;
    }));
}

// A wall span is immutable during generation; all its small panels share the
// same bearing-footprint projection. Weak keys do not retain rebuilt walls.
const wallSpanClipLines = new WeakMap();

/** Build a reusable clipper that removes 3D triangle regions below any covering
 * section's top surface, or inside its slab when thickness is supplied
 * (building-local plan feet). Returns null if unchanged, or surviving (u, v) polygons. */
export function createSectionClipper(covers, { thickness = null, keep = 'above', tuck = .05, faces = null, solid = false, baseZ = null, forceSupport = null, wallSpan = null } = {}) {
  if (!covers?.length) return null;
  const sourceFaces = faces || covers.flatMap(s => (solid ? solidClipFaces(s) : sectionFaces(s)).map(f=>({...f,section:s})));
  const spanBounds = new Map();
  if (wallSpan && keep === 'below') for (const f of sourceFaces) {
    if (f.spanBounds) { spanBounds.set(f.section,f.spanBounds); continue; }
    let bounds=spanBounds.get(f.section);
    if (!bounds) { bounds=[Infinity,Infinity,-Infinity,-Infinity];spanBounds.set(f.section,bounds); }
    for (const p of f.polygon) {
      const q=roofPoint(f.section,p,true);
      bounds[0]=Math.min(bounds[0],q[0]);bounds[1]=Math.min(bounds[1],q[1]);
      bounds[2]=Math.max(bounds[2],q[0]);bounds[3]=Math.max(bounds[3],q[1]);
    }
  }
  const coverFaces = sourceFaces.map(f => {
    let spanLines = null;
    if (wallSpan && keep === 'below') {
      let cached = wallSpanClipLines.get(wallSpan);
      if (!cached) { cached = new Map(); wallSpanClipLines.set(wallSpan,cached); }
      const bounds=spanBounds.get(f.section), previous=cached.get(f.section);
      spanLines=previous?.bounds===bounds ? previous.lines : null;
      if (!spanLines) {
        spanLines = insideEdges(rectangle(bounds).map(p=>roofPoint(f.section,p))).map(line => {
          const len=Math.hypot(line[0],line[1]);
          if (len <= EPS) return [0,0,0];
          const n=wallSpan.normal, dot=(line[0]*n[0]+line[1]*n[1])/len;
          return [line[0]/len-dot*n[0],line[1]/len-dot*n[1],
            line[2]/len+dot*(wallSpan.from[0]*n[0]+wallSpan.from[1]*n[1])-Math.abs(dot)*wallSpan.half];
        });
        cached.set(f.section,{bounds,lines:spanLines});
      }
    }
    return {...f, bounds:f.bounds || polygonBounds(f.polygon),
      edges:f.edges || insideEdges(f.polygon).map(line=>[line,Math.hypot(line[0],line[1])]), spanLines};
  });
  if (!coverFaces.length) return null;
  const allBounds = [
    Math.min(...coverFaces.map(f => f.bounds[0])), Math.min(...coverFaces.map(f => f.bounds[1])),
    Math.max(...coverFaces.map(f => f.bounds[2])), Math.max(...coverFaces.map(f => f.bounds[3])),
  ];
  const overlapTol = (a, b) => a[0] <= b[2] + 1e-6 && b[0] <= a[2] + 1e-6
    && a[1] <= b[3] + 1e-6 && b[1] <= a[3] + 1e-6;
  return (a, b, c) => {
    const tb = [Math.min(a[0], b[0], c[0]), Math.min(a[1], b[1], c[1]),
      Math.max(a[0], b[0], c[0]), Math.max(a[1], b[1], c[1])];
    if (!overlapTol(tb, allBounds)) return null;
    let pieces = null;
    for (const face of coverFaces) {
      if (!overlapTol(tb, face.bounds)) continue;
      // Positive means the region to REMOVE. Both solid directions use this
      // same barycentric face walk, including vertical/zero-plan-area faces.
      const pl = face.plane, direction = keep === 'below' ? -1 : 1;
      const offset = keep === 'below' ? (thickness ?? ROOF_THICKNESS) - tuck : 0;
      const za = valueAt(pl,a[0],a[1]), zb = valueAt(pl,b[0],b[1]), zc = valueAt(pl,c[0],c[1]);
      const ea = direction*(za-a[2])+offset, eb = direction*(zb-b[2])+offset, ec = direction*(zc-c[2])+offset;

      if (ea <= 1e-6 && eb <= 1e-6 && ec <= 1e-6) continue;
      // Whole triangles above a roof cap (especially cutaway wall caps)
      // need no barycentric polygons or interpolation buffers.
      const classified = baseZ === null || forceSupport?.has(face.section)
        || (keep === 'below' ? Math.min(za,zb,zc) >= baseZ+.05 : Math.max(za,zb,zc) <= baseZ+.05);
      if (Math.min(ea,eb,ec) > 1e-6 && classified
          && (thickness === null || keep === 'below' || Math.max(ea,eb,ec) <= thickness)
          && face.edges.every(([line,len]) => Math.min(valueAt(line,a[0],a[1]),valueAt(line,b[0],b[1]),valueAt(line,c[0],c[1])) >= -1e-6*len)
          && (!face.spanLines || face.spanLines.every(line => Math.min(valueAt(line,a[0],a[1]),valueAt(line,b[0],b[1]),valueAt(line,c[0],c[1])) >= -1e-6))) return [];
      let below = [[0, 0], [1, 0], [0, 1]];
      for (const [line, edgeLen] of face.edges) {
        const lu = line[0] * (b[0] - a[0]) + line[1] * (b[1] - a[1]);
        const lv = line[0] * (c[0] - a[0]) + line[1] * (c[1] - a[1]);
        const lc = valueAt(line, a[0], a[1]);
        if (Math.hypot(lu, lv) < EPS) {
          if (lc < -1e-6 * edgeLen) { below = []; break; }
        } else {
          below = clip(below, [lu, lv, lc + (solid || faces ? 1e-5 : 1e-7) * edgeLen]);
          if (!below.length) break;
        }
      }
      if (!below.length) continue;
      // Classification belongs to the point, not the section's plate or storey.
      // Parent dormers already have a fitted, sloping bearing line.
      if (baseZ !== null && !forceSupport?.has(face.section)) {
        const pl = face.plane, sign = keep === 'below' ? 1 : -1;
        const line = [sign*(pl[0]*(b[0]-a[0])+pl[1]*(b[1]-a[1])),
          sign*(pl[0]*(c[0]-a[0])+pl[1]*(c[1]-a[1])),
          sign*(valueAt(pl,a[0],a[1])-baseZ-.05)];
        below = clip(below,line);
      }
      // An abutting tuck must span BOTH sides of the wall before it can cap it.
      if (below.length && wallSpan && keep === 'below') {
        for (const line of face.spanLines) {
          const va = valueAt(line,a[0],a[1]);
          const lu=valueAt(line,b[0],b[1])-va, lv=valueAt(line,c[0],c[1])-va;
          if (Math.hypot(lu,lv)<EPS) {
            if (va < -1e-6) below=[];
          } else below=clip(below,[lu,lv,va+1e-6]);
          if(!below.length)break;
        }
      }
      if (!below.length) continue;
      const pu = eb - ea, pv = ec - ea;
      if (Math.hypot(pu, pv) < EPS) {
        if (ea <= EPS) below = [];
      } else {
        below = clip(below, [pu, pv, ea]);
      }
      // Decorative trim can pass under a slab, but must not intersect its solid.
      if (below.length && thickness !== null && keep !== 'below') below = clip(below, [-pu, -pv, thickness - ea]);
      if (below.length) {
        pieces ??= [[[0,0],[1,0],[0,1]]];
        pieces = pieces.flatMap(piece => subtract(piece, below));
      }
      if (pieces && !pieces.length) break;
    }
    return pieces;
  };
}

/** Clip 3D triangle positions (flat x,y,z array in building-local feet) so
 * nothing remains below any covering section's top surface. Preserves winding. */
export function clipTrianglesAboveSections(positions, covers) {
  return clipSectionTriangles(positions, covers);
}

/** Roof solids cap supported geometry at their underside, not one sample. */
export function clipTrianglesBelowRoofs(positions, covers, { thickness = ROOF_THICKNESS, tuck = .05 } = {}) {
  return clipSectionTriangles(positions, covers, { keep: 'below', thickness, tuck, solid:true });
}

export function clipTrianglesAboveRoofTops(positions, supports) {
  return clipSectionTriangles(positions, supports, { solid:true });
}

function solidClipFaces(section) {
  return sectionFaces(section).flatMap(face => {
    let pieces=[face.polygon];
    for (const row of tuckCuts.get(section)?.rows || []) {
      const cut=row.line ? clip(row.polygon,row.line) : row.polygon;
      pieces=pieces.flatMap(p=>subtract(p,cut));
    }
    return pieces.map(polygon=>({...face,polygon}));
  });
}

// Test the actual overlap with each face rather than the piece's centre (or
// just an AABB). This also handles rotated supported roofs and narrow eaves.
function footprintHeights(section, footprint) {
  if (!footprint?.length) return [];
  if (typeof footprint[0] === 'number') footprint=rectangle(footprint);
  const box = polygonBounds(footprint);
  // Siding and trim can be vertical faces with a line as their plan bounds.
  // Give only those zero-width axes a query tolerance, never discard them.
  if (Math.abs(area(footprint)) <= AREA_EPS) footprint=rectangle([
    box[0]-1e-6,box[1]-1e-6,box[2]+1e-6,box[3]+1e-6]);
  if (!boundsOverlap(box, bounds(section))) return [];
  const edges = insideEdges(area(footprint) < 0 ? [...footprint].reverse() : footprint);
  return solidClipFaces(section).flatMap(face => {
    let polygon = face.polygon;
    for (const line of edges) polygon = clip(polygon, line);
    return polygon.map(p => valueAt(face.plane, ...p));
  });
}

/** Covers start above the base; a lower storey's slope is a support instead. */
export function roofsOver(sections, footprint, baseZ) {
  return sections.filter(s => footprintHeights(s, footprint).some(z => z > baseZ + .05));
}

export function roofsUnder(sections, footprint, baseZ, topZ) {
  return sections.filter(s => footprintHeights(s, footprint).some(z => z <= baseZ + .05 && z <= topZ + EPS));
}

/** Painted roof trim may pass below another roof, but never through its slab. */
export function clipTrianglesOutsideSlabs(positions, covers, thickness = .25, faces = null) {
  return clipSectionTriangles(positions, covers, { thickness, faces });
}

function clipSectionTriangles(positions, covers, options) {
  if (!positions.length || !covers?.length) return positions;
  const clipTri = createSectionClipper(covers, options);
  if (!clipTri) return positions;
  const output = [];
  for (let i = 0; i < positions.length; i += 9) {
    const a = [positions[i], positions[i + 1], positions[i + 2]];
    const b = [positions[i + 3], positions[i + 4], positions[i + 5]];
    const c = [positions[i + 6], positions[i + 7], positions[i + 8]];
    const pieces = clipTri(a, b, c);
    if (pieces === null) { output.push(...a, ...b, ...c); continue; }
    const pointAt = ([u, v]) => [
      a[0] + u * (b[0] - a[0]) + v * (c[0] - a[0]),
      a[1] + u * (b[1] - a[1]) + v * (c[1] - a[1]),
      a[2] + u * (b[2] - a[2]) + v * (c[2] - a[2]),
    ];
    for (const poly of pieces) for (let j = 1; j + 1 < poly.length; j++) {
      if (area([poly[0], poly[j], poly[j + 1]]) <= AREA_EPS) continue;
      output.push(...pointAt(poly[0]), ...pointAt(poly[j]), ...pointAt(poly[j + 1]));
    }
  }
  return output;
}

/** Per-record ceilings share their mitred slab's ownership in the corner.
 * Partitions of one authored record still have one complete shared ceiling. */
export function roofCeilingMitreCuts(sections, context = sections) {
  return sections.flatMap(section => (tuckCuts.get(section)?.rows || [])
    .filter(row => row.line && section.roof_group
      && recordOwner(section) !== recordOwner(context[row.partnerIndex] || {}))
    .map(row => row.polygon));
}

/** Area removed by other roofs/tucks, derived from the actual trimmed mesh.
 * Box ceilings and end panels share these cuts. A mitre only assigns slab
 * ownership inside one roof, so it must never cut anything below that roof. */
export function roofRemovedPolygons(sections, mesh) {
  if (!mesh.removed) throw new Error('Roof cuts must come from the solid join mesh');
  return mesh.removed.flat();
}

/** Clip any 3D triangle in its own barycentric plane. This also handles
 * vertical end panels, whose plan projection has zero area. Returned points
 * are weights of the second/third vertices; the first weight is 1-u-v.
 * When supplied, removed collects the non-overlapping cut pieces. */
export function roofTrianglePieces(triangle, cutters, inside = false, removed = null) {
  const [a,b,c] = triangle;
  let pieces = [[[0,0],[1,0],[0,1]]];
  for (const cutter of cutters) {
    let overlap = [[0,0],[1,0],[0,1]];
    for (const line of insideEdges(cutter)) {
      const mapped=[line[0]*(b[0]-a[0])+line[1]*(b[1]-a[1]),
        line[0]*(c[0]-a[0])+line[1]*(c[1]-a[1]),valueAt(line,a[0],a[1])];
      // A vertical wall on the mask boundary has a constant plan distance.
      // Use the same edge tolerance as the section clipper; cancellation on
      // a rotated/shared boundary must not discard a whole interior wall.
      if(inside && Math.hypot(mapped[0],mapped[1])<EPS){
        if(mapped[2]<-1e-6*Math.hypot(line[0],line[1]))overlap=[];
      } else overlap=clip(overlap,mapped);
    }
    if (inside) return overlap.length ? [overlap] : [];
    if (overlap.length) pieces = pieces.flatMap(piece=>subtract(piece,overlap,removed));
    if (!pieces.length) break;
  }
  return pieces;
}

function insideEdges(polygon) {
  return polygon.map((p, i) => {
    const q = polygon[(i + 1) % polygon.length];
    return [p[1] - q[1], q[0] - p[0], q[1] * p[0] - q[0] * p[1]];
  });
}

// The visible mesh is immutable during a rebuild. Share its plan triangles
// across step candidates instead of copying/scanning the whole mesh per probe.
const visibleTriangles = new WeakMap();
export function visibleRoofAt(mesh, section, point) {
  let groups = visibleTriangles.get(mesh);
  if (!groups) {
    groups = new Map();
    for (let t = 0; t < mesh.section.length; t++) {
      const index = mesh.section[t], triangle = [0,3,6].map(i =>
        [mesh.positions[t*9+i], mesh.positions[t*9+i+1]]);
      if (!groups.has(index)) groups.set(index, []);
      groups.get(index).push({ triangle, bounds: polygonBounds(triangle) });
    }
    visibleTriangles.set(mesh, groups);
  }
  return (groups.get(section) || []).some(row => covers(row.bounds, ...point)
    && insidePolygon(row.triangle, ...point));
}

// Convex minus convex: each outside slice is final, while the inside remainder
// proceeds to the next edge. The resulting convex pieces have disjoint interiors.
function subtract(polygon, cutter, removed = null) {
  if (!cutter.length) return [polygon];
  const edges = insideEdges(cutter);
  let overlap = polygon;
  for (const edge of edges) overlap = clip(overlap, edge);
  if (!overlap.length) return [polygon];
  if (removed) removed.push(overlap);
  const pieces = [];
  let remainder = polygon;
  for (const edge of edges) {
    const outside = clip(remainder, opposite(edge));
    if (outside.length) pieces.push(outside);
    remainder = clip(remainder, edge);
    if (!remainder.length) break;
  }
  return pieces;
}

function rotatePlane(section, plane) {
  const {origin,angle}=section.roof_frame,c=Math.cos(angle),s=Math.sin(angle);
  const a=c*plane[0]-s*plane[1],b=s*plane[0]+c*plane[1];
  return Object.defineProperties([a,b,plane[2]+(plane[0]-a)*origin[0]+(plane[1]-b)*origin[1]],
    {side:{value:plane.side},edge:{value:plane.edge}});
}

export function sectionFaces(section, index = 0) {
  if (section.roof_frame) return sectionFaces({...section,roof_frame:null},index).map(face=>
    ({...face,polygon:face.polygon.map(p=>roofPoint(section,p)),plane:rotatePlane(section,face.plane)}));
  const all = planes(section);
  const faces = [];
  for (let i = 0; i < all.length; i++) {
    if (all.slice(0, i).some(p => samePlane(p, all[i]))) continue;
    let polygon = rectangle(bounds(section));
    for (const plane of all) polygon = clip(polygon, difference(plane, all[i]));
    if (polygon.length) faces.push({ polygon, plane: all[i], section: index, side: all[i].side, edge: all[i].edge });
  }
  return faces;
}

function triangulate(polygon, pointAt, output, labels, section) {
  for (let i = 1; i + 1 < polygon.length; i++) {
    const triangle = [polygon[0], polygon[i], polygon[i + 1]];
    if (area(triangle) <= AREA_EPS) continue;
    for (const p of triangle) output.push(...pointAt(p));
    if (labels) labels.push(section);
  }
}

// The generator can carry a gable down to a lower roof below its plate.
// Roof meshes keep the original plate-only ends unless a floor is supplied.
export function gableEnds(sections, index, floor = null) {
  const section = sections[index];
  // Build against neighbours in this end's frame, regardless of unrelated
  // frames elsewhere in the building. Every caller receives world vertices.
  const frame=section.roof_frame;
  if (frame || sections.some(s=>s.roof_frame)) {
    const same=s=>frame ? s.roof_frame?.angle===frame.angle
      && s.roof_frame.origin.every((v,k)=>v===frame.origin[k]) : !s.roof_frame;
    const peers=sections.filter(same),different=sections.filter(s=>!same(s)&&!isSupported(s)&&!isDormerOf(s,section));
    const local=gableEnds(peers.map(s=>({...s,roof_frame:null})),peers.indexOf(section),floor);
    const world=Array.from({length:local.length/3},(_,i)=>roofPoint(section,local.slice(i*3,i*3+3))).flat();
    return clipTrianglesAboveRoofTops(world,different);
  }
  const [x0, y0, x1, y1] = section.rect;
  const alongX = section.ridge !== 'y';
  const start = alongX ? y0 : x0;
  const width = alongX ? y1 - y0 : x1 - x0;
  const slope0 = (section.pitches?.[alongX ? 'y0' : 'x0'] ?? section.pitch) / 12;
  const slope1 = (section.pitches?.[alongX ? 'y1' : 'x1'] ?? section.pitch) / 12;
  if (slope0 <= 0 || slope1 <= 0) return [];
  const apex = width * slope1 / (slope0 + slope1);
  const plate = section.plate;
  const positions = [];
  for (const [i, end] of (alongX ? [x0, x1] : [y0, y1]).entries()) {
    if (endKind(section, `${alongX ? 'x' : 'y'}${i}`) === 'hip') continue;
    const xy = u => alongX ? [end, start + u] : [start + u, end];
    // Start above every possible profile and clip by all planes below. This
    // produces a pentagon for a gambrel and retains the floor-carry union.
    const ceiling = Math.max(...planes(section).flatMap(p => [valueAt(p, ...xy(0)), valueAt(p, ...xy(width))]));
    let pieces = section.gambrel
      ? [[[0, plate], [width, plate], [width, ceiling], [0, ceiling]]]
      : [[[0, plate], [width, plate], [apex, plate + apex * slope0]]];
    if (floor !== null) for (let j = 0; j < sections.length; j++) {
      if (j === index || isSupported(sections[j])) continue;
      const other = sections[j], rect = bounds(other);
      if (end < rect[alongX ? 0 : 1] || end > rect[alongX ? 2 : 3]) continue;
      let low = Math.max(0, rect[alongX ? 1 : 0] - start);
      let high = Math.min(width, rect[alongX ? 3 : 2] - start);
      if (high <= low || isDormerOf(other, section)) continue;
      // Carry only along the part of the contact roof at or above this floor.
      // Its height is the minimum of these planes, so every plane must qualify.
      for (const plane of planes(other)) {
        const slope = alongX ? plane[1] : plane[0], z = valueAt(plane, ...xy(0));
        if (Math.abs(slope) <= EPS) { if (z < floor) high = low; }
        else if (slope > 0) low = Math.max(low, (floor - z) / slope);
        else high = Math.min(high, (floor - z) / slope);
      }
      if (high <= low) continue;
      // At an authored tuck boundary the lower roof still approaches this
      // plane from outside. Carry to that contact, including below the plate.
      const heights = [low, high].map(u => uncutSectionHeight(other, ...xy(u)));
      if (heights.some(z => z === null)) continue;
      const bottom = Math.max(floor, Math.min(...heights));
      if (bottom >= plate) continue;
      // Union the below-plate rectangles before the usual roof-solid cuts.
      // Those cuts give the carry its exact sloping lower edge, without
      // overlapping siding where several lower roofs cover the same end.
      let strips = [[[low, bottom], [high, bottom], [high, plate], [low, plate]]];
      for (const plane of planes(other)) strips = strips.map(strip => clip(strip,
        [alongX ? plane[1] : plane[0], 0, valueAt(plane, ...xy(0)) - floor])).filter(strip => strip.length);
      for (const piece of pieces) strips = strips.flatMap(strip => subtract(strip, piece));
      pieces.push(...strips);
    }
    for (const plane of planes(section)) {
      pieces = pieces.map(piece => clip(piece,
        [alongX ? plane[1] : plane[0], -1, valueAt(plane, ...xy(0))])).filter(piece => piece.length);
    }
    for (let j = 0; j < sections.length; j++) {
      if (j === index || isSupported(sections[j])) continue;
      const other = sections[j], rect = bounds(other);
      const fixedMin = alongX ? rect[0] : rect[1];
      const fixedMax = alongX ? rect[2] : rect[3];
      if (end < fixedMin || end > fixedMax) continue;
      const low = (alongX ? rect[1] : rect[0]) - start;
      const high = (alongX ? rect[3] : rect[2]) - start;
      if (high <= 0 || low >= width || isDormerOf(other, section)) continue;
      const cutters = [[1, 0, -low], [-1, 0, high]];
      // Solid below the other roof: z <= every side plane at this wall.
      for (const plane of planes(other)) {
        cutters.push([alongX ? plane[1] : plane[0], -1, valueAt(plane, ...xy(0))]);
      }
      const rakeContact=gableRakeClipFaces(section,sections).some(face=>face.section===other
        && face.axis===(alongX?0:1) && face.sign===(i?1:-1));
      // Where the higher skin removes the approaching roof, its gable still
      // owns the wall below that skin. A shed end fill stops at surviving skin
      // and cannot close this part of the higher attic for it.
      const domains=rakeContact ? planes(section).map(own=>planes(other).map(plane=>[
        (alongX?plane[1]-own[1]:plane[0]-own[0]),0,valueAt(plane,...xy(0))-valueAt(own,...xy(0))])) : [[]];
      for (const domain of domains) pieces = pieces.flatMap(piece => {
        let cutter = piece;
        for (const line of [...cutters,...domain]) cutter = clip(cutter, line);
        return subtract(piece, cutter);
      });
    }
    for (const piece of pieces) {
      const local = [];
      triangulate(piece, ([u, z]) => [...xy(u), z], local);
      // Local (u,z) orientation points out of opposite ends differently.
      const reverse = alongX ? end === x0 : end === y1;
      for (let i = 0; i < local.length; i += 9) {
        positions.push(...local.slice(i, i + 3));
        positions.push(...local.slice(i + (reverse ? 6 : 3), i + (reverse ? 9 : 6)));
        positions.push(...local.slice(i + (reverse ? 3 : 6), i + (reverse ? 6 : 9)));
      }
    }
  }
  return positions;
}

/** Vertical drops of the upper envelope, facing the lower roof. Free edges
 * have no lower roof and are left to the roof shell. Convex exclusions use
 * the same per-section convention as roofMesh (occupied upper floors). */
export function stepFaces(sections, { section: only = null, exclude = [], wallCover = () => [], skirtRuns = () => null, visible = null, rakeContacts = null, endOffset = () => 0, storey = null } = {}) {
  if (sections.some(isSupported)) {
    const indices = sections.flatMap((s, i) => isSupported(s) ? [] : [i]);
    if (only !== null && !indices.includes(only)) return new Float32Array();
    const remapped=visible && { ...visible, section: Array.from(visible.section, i => indices.indexOf(i)) };
    if (remapped) for (const key of ['removed','mitreRemoved']) if (visible[key])
      Object.defineProperty(remapped,key,{value:indices.map(i=>visible[key][i]||[]),enumerable:false});
    return stepFaces(indices.map(i => sections[i]), {
      section: only === null ? null : indices.indexOf(only), exclude: indices.map(i => exclude[i] || []),
      wallCover: (i, ...args) => wallCover(indices[i], ...args),
      skirtRuns: (i, ...args) => skirtRuns(indices[i], ...args),
      visible: remapped,
      rakeContacts, endOffset: (i, ...args) => endOffset(indices[i], ...args),
      storey: storey && (i => storey(indices[i])) });
  }
  const rects = sections.map(bounds), allPlanes = sections.map(planes), positions = [];
  sections.forEach((section, index) => {
    if (only !== null && only !== index) return;
    // A shed meeting a gable wall also needs its two triangular end fills.
    // Their extent comes from the surviving skin at the bearing line, so the
    // high edge dies at the house wall and no skirt grows at an overhang corner.
    const junctions=section.kind==='shed' && visible ? sections.filter(other=>
      other!==section && (rakeContacts?.get(other) ?? gableRakeClipFaces(other,sections))
        .some(face=>face.section===section)) : [];
    if (junctions.length) {
      const axis=section.low_side[0]==='x'?1:0, along=1-axis;
      for (const sign of [-1,1]) {
        const side=`${'xy'[axis]}${sign>0?1:0}`;
        // Porch framing owns a closed bearing triangle. Its high overhang
        // can still leave a slot inside the higher gable, outside that fill.
        if (section.gable_ends?.[side]==='open') continue;
        const closed=!!section.gable_ends?.[side];
        const end=section.rect[axis+(sign>0?2:0)], runs=[];
        const endContacts=junctions.flatMap(other=>(rakeContacts?.get(other)??gableRakeClipFaces(other,sections))
          .filter(f=>f.section===section)).filter(f=>{
            const span=f.polygon.map(p=>roofPoint(section,p,true)[axis]);
            return Math.min(...span)<=end+EPS&&Math.max(...span)>=end-EPS;
          });
        if (!endContacts.length) continue;
        const high=section.low_side[1]==='1'?0:1;
        const wallCovers=wallCover(index,axis,sign,end);
        const bearing=junctions.flatMap(other=>rectangle(other.rect).map(p=>roofPoint(section,roofPoint(other,p),true)[along]));
        const limit=high===0?Math.min(section.rect[along],...bearing):Math.max(section.rect[along+2],...bearing);
        for (let t=0;t<visible.section.length;t++) if (visible.section[t]===index) {
          const tri=[0,3,6].map(k=>roofPoint(section,
            Array.from(visible.positions.slice(t*9+k,t*9+k+3)),true));
          const hits=[];
          for (let i=0;i<3;i++) {
            const a=tri[i],b=tri[(i+1)%3],da=a[axis]-end,db=b[axis]-end;
            if (Math.abs(da)<1e-6) hits.push(a[along]);
            if ((da<0)!==(db<0)) hits.push(a[along]+da/(da-db)*(b[along]-a[along]));
          }
          if (hits.length>=2) {
            const roofBounds=bounds({...section,roof_frame:null});
            const lo=high===0?Math.max(limit,roofBounds[along],Math.min(...hits)):Math.max(section.rect[along],Math.min(...hits));
            const hi=high===1?Math.min(limit,roofBounds[along+2],Math.max(...hits)):Math.min(section.rect[along+2],Math.max(...hits));
            const a=closed&&high===1?Math.max(lo,section.rect[along+2]):lo;
            const b=closed&&high===0?Math.min(hi,section.rect[along]):hi;
            if (b>a+EPS) runs.push([a,b]);
          }
        }
        runs.sort((a,b)=>a[0]-b[0]);const merged=[];
        for (const run of runs) {
          const last=merged.at(-1);
          if (last && run[0]<=last[1]+1e-6) last[1]=Math.max(last[1],run[1]);
          else merged.push(run.slice());
        }
        const faceEnd=end+endOffset(index,axis,sign,end);
        const xy=u=>roofPoint(section,axis===0?[faceEnd,u]:[u,faceEnd]);
        const top=u=>Math.min(...allPlanes[index].map(p=>valueAt(p,...xy(u))));
        for (const [a,b] of merged) {
          const poly=clip([[a,section.plate],[b,section.plate],[b,top(b)],[a,top(a)]],[0,1,-section.plate]);
          let pieces=[poly];
          for (const cutter of exclude[index]||[]) {
            const origin=xy(0),direction=xy(1).map((v,k)=>v-origin[k]);
            const lines=insideEdges(cutter).map(p=>[p[0]*direction[0]+p[1]*direction[1],0,valueAt(p,...origin)]);
            pieces=pieces.flatMap(piece=>{
              let overlap=piece;
              for (const line of lines) overlap=clip(overlap,line);
              return subtract(piece,overlap);
            });
          }
          for (const cutter of wallCovers)
            pieces=pieces.flatMap(piece=>subtract(piece,cutter));
          const local=[];
          for (const piece of pieces) triangulate(piece,([u,z])=>[...xy(u),z],local);
          const reverse=axis===0?sign<0:sign>0;
          for (let t=0;t<local.length;t+=9) positions.push(...local.slice(t,t+3),
            ...local.slice(t+(reverse?6:3),t+(reverse?9:6)),
            ...local.slice(t+(reverse?3:6),t+(reverse?6:9)));
        }
      }
    }
    const rect = rects[index];
    for (let axis = 0; axis < 2; axis++) for (const sign of [-1, 1]) {
      // Rake ends are closed at the wall line by gableEnds, beneath their
      // overhang. Do not put another gable out at the roof's outer edge.
      if (axis === (section.ridge === 'y' ? 1 : 0)
          && ['gable', 'clip'].includes(endKind(section, `${axis === 0 ? 'x' : 'y'}${sign > 0 ? 1 : 0}`))) continue;
      const along = 1 - axis, end = rect[axis + (sign > 0 ? 2 : 0)];
      const lo = rect[along], hi = rect[along + 2];
      const xy = u => axis === 0 ? [end, u] : [u, end];
      // On each interval every covering side-plane and envelope winner is
      // fixed. Include all plane exchanges, not just the section corners.
      const lines = allPlanes.flat().map(p => [p[along], p[axis] * end + p[2]]);
      const cuts = [lo, hi, ...rects.flatMap(r => [r[along], r[along + 2]])];
      for (let i = 0; i < lines.length; i++) for (let j = 0; j < i; j++) {
        const slope = lines[i][0] - lines[j][0];
        if (Math.abs(slope) > EPS) cuts.push((lines[j][1] - lines[i][1]) / slope);
      }
      const sorted = [...new Set(cuts.filter(u => u >= lo && u <= hi))].sort((a, b) => a - b);
      const winner = (u, outward, sameStorey = false) => {
        let best = null;
        rects.forEach((r, j) => {
          if (sameStorey && storey(j) !== storey(index)) return;
          if (u <= r[along] || u >= r[along + 2] || end < r[axis] || end > r[axis + 2]) return;
          const direction = outward ? sign : -sign;
          if ((direction < 0 && end <= r[axis]) || (direction > 0 && end >= r[axis + 2])) return;
          const z = Math.min(...allPlanes[j].map(p => valueAt(p, ...xy(u))));
          if (!best || z > best.z + EPS) best = { index: j, z };
        });
        return best;
      };
      for (let i = 0; i + 1 < sorted.length; i++) {
        let a = sorted[i], b = sorted[i + 1];
        if (b - a < EPS) continue;
        const mid = (a + b) / 2;
        let upper = winner(mid, false), lower = winner(mid, true);
        // A retained lower shed can join a roof under a higher storey's
        // eave. The overall envelope winner hides neither retained slab.
        const retainedRake = storey && visible && upper?.index !== index && section.kind==='shed'
          && axis !== (section.low_side[0]==='x'?0:1);
        if (retainedRake) {
          upper = winner(mid, false, true);
          lower = winner(mid, true, true);
        }
        if (upper?.index !== index || !lower) continue;
        // A traced street has a wall and floor rim between storeys. A drop
        // from its upper eave to a lower roof is open air outside that wall,
        // not an elevated roof step to fill at the edge of the overhang.
        if (storey && storey(index) !== storey(lower.index)) continue;
        const height = (j, u) => Math.min(...allPlanes[j].map(p => valueAt(p, ...xy(u))));
        const gap = u => height(index, u) - height(lower.index, u);
        // Retain only the portion whose drop exceeds the step tolerance.
        const ga = gap(a), gb = gap(b);
        if (Math.max(ga, gb) <= 0.05) continue;
        if (ga < 0.05) a += (b - a) * (0.05 - ga) / (gb - ga);
        else if (gb < 0.05) b = a + (b - a) * (ga - 0.05) / (ga - gb);
        if (visible && (retainedRake || [index, lower.index].some(i => visible.removed?.[i]?.length || visible.mitreRemoved?.[i]?.length))) {
          const point = xy((a+b)/2), inside = [...point], outside = [...point];
          inside[axis] -= sign * 1e-4; outside[axis] += sign * 1e-4;
          if (!visibleRoofAt(visible, index, inside) || !visibleRoofAt(visible, lower.index, outside)) continue;
        }
        let pieces = [[[a, height(lower.index, a)], [b, height(lower.index, b)],
          [b, height(index, b)], [a, height(index, a)]]];
        for (const cutter of exclude[index] || []) {
          // Restrict the plan cutter to this vertical boundary plane.
          const lines = insideEdges(cutter).map(p => [p[along], 0, p[axis] * end + p[2]]);
          pieces = pieces.flatMap(piece => {
            let overlap = piece;
            for (const line of lines) overlap = clip(overlap, line);
            return subtract(piece, overlap);
          });
        }
        // Existing supporting walls (including their windows) own these
        // spans. Their overhang stays open below the soffit, not curtained
        // off by siding projected forward from the wall.
        for (const cutter of wallCover(index, axis, sign, end)) {
          pieces = pieces.flatMap(piece => subtract(piece, cutter));
        }
        // A vertical step closes the storey, not the rake-overhang corner.
        // Project the edge onto its own wall line; explicit walls are optional.
        const runs = skirtRuns(index, axis, sign);
        if (runs) pieces = pieces.flatMap(piece => runs.map(([lo, hi]) =>
          clip(clip(piece, [1, 0, -lo]), [-1, 0, hi])).filter(poly => poly.length));
        for (const piece of pieces) {
          const local = [];
          triangulate(piece, ([u, z]) => [...xy(u), z], local);
          const reverse = axis === 0 ? sign < 0 : sign > 0;
          for (let t = 0; t < local.length; t += 9) {
            positions.push(...local.slice(t, t + 3),
              ...local.slice(t + (reverse ? 6 : 3), t + (reverse ? 9 : 6)),
              ...local.slice(t + (reverse ? 3 : 6), t + (reverse ? 6 : 9)));
          }
        }
      }
    }
  });
  return new Float32Array(positions);
}

/** Upper envelope and gable ends; optionally retain lower roofs. Per-section
 * convex exclusions cut retained lower pieces, or every piece with cutAll. */
export function roofMesh(sections, { retainLower = false, exclude = [], materialKey = null, cutAll = false, join = null, rakeCutters = sections, openDormers = true } = {}) {
  const solidFaces = new Map(), removed = sections.map(() => []), mitreRemoved = sections.map(() => []);
  // A removed upper plane must not hide the surviving lower half of a hip.
  const cutFaces = (section, index, mitreRemoved) => sectionFaces(section, index).flatMap(face => {
    let pieces = [face.polygon];
    for (const row of tuckCuts.get(section)?.rows || []) if (row.line)
      pieces = pieces.flatMap(piece => subtract(piece, row.polygon, mitreRemoved));
    return pieces.map(polygon => ({...face, polygon, bounds: polygonBounds(polygon)}));
  });
  const faces = sections.flatMap((s,i) => cutFaces(s,i,mitreRemoved[i]));
  const rakeFaces = sections.map(s=>gableRakeClipFaces(s,rakeCutters));
  if (join) {
    const bySection = new Map(sections.map((s, i) => [s, faces.filter(f => f.section === i)]));
    const interiors = new Map(), wallApproachPairs = new Map(), rakeApproachPairs = new Map();
    const interior = join.interior;
    join = {...join, interior: section => {
      if (!interiors.has(section)) interiors.set(section, interior(section));
      return interiors.get(section);
    }};
    join.wallApproaches = (section, cutterSection) => {
      if (!wallApproachPairs.has(section)) wallApproachPairs.set(section, new Map());
      const pairs = wallApproachPairs.get(section);
      if (!pairs.has(cutterSection)) pairs.set(cutterSection,
        roofWallApproaches(section, cutterSection, join.interior(cutterSection)));
      return pairs.get(cutterSection);
    };
    join.rakeApproaches = (section, other) => {
      if (!rakeApproachPairs.has(section)) rakeApproachPairs.set(section,new Map());
      const pairs=rakeApproachPairs.get(section);
      if (!pairs.has(other)) {
        const index=sections.indexOf(section);
        pairs.set(other,(index<0?gableRakeClipFaces(section,rakeCutters):rakeFaces[index]).filter(f=>f.section===other));
      }
      return pairs.get(other);
    };
    for (const [section, candidates] of join.candidates) solidFaces.set(section, candidates.flatMap(other => {
      if (!bySection.has(other)) bySection.set(other, cutFaces(other, 0));
      return bySection.get(other).map(face => ({...face, owner: other}));
    }));
  }
  const positions = [], labels = [], sides = [], edges = [], gables = [];
  for (const face of faces) {
    const partitioned = materialKey && faces.some(other => other.section !== face.section
      && samePlane(other.plane, face.plane) && materialKey(other) !== materialKey(face));
    let pieces = [face.polygon];
    for (const other of faces) {
      if (other.section === face.section || !boundsOverlap(face.bounds, other.bounds)) continue;
      let cutter;
      if (samePlane(other.plane, face.plane)) {
        if (isDormerOf(sections[other.section], sections[face.section])) continue;
        if (isDormerOf(sections[face.section], sections[other.section])) {
          cutter = other.polygon;
        } else if (!partitioned) {
          // Deterministic ownership of coincident surfaces prevents z-fighting.
          if (other.section > face.section) continue;
          cutter = other.polygon;
        } else {
          // Different finishes retain their own section's territory. Partition
          // a shared plane by section centres, rather than painting all of the
          // overlap with the lower index. Both owners use the same boundary.
          const rawCentre = i => { const r = sections[i].rect; return roofPoint(sections[i],[(r[0]+r[2])/2,(r[1]+r[3])/2]); };
          const centre = i => {
            const c = rawCentre(i);
            const tied = faces.filter(f => samePlane(f.plane,face.plane)
              && rawCentre(f.section).every((v,k)=>Math.abs(v-c[k])<EPS))
              .sort((a,b)=>String(sections[a.section].id || a.section).localeCompare(String(sections[b.section].id || b.section)));
            if (tied.length > 1) {
              // Coincident footprints still need territory for both finishes.
              // Stable IDs spread their ownership sites across the common
              // width, instead of silently giving all of it to index zero.
              const width = Math.max(EPS,Math.min(...tied.map(f=>sections[f.section].rect[2]-sections[f.section].rect[0])));
              c[0] += width*.5*((tied.findIndex(f=>f.section===i)+1)/(tied.length+1)-.5);
            }
            return c;
          };
          const a = centre(face.section), b = centre(other.section);
          const line = [2*(b[0]-a[0]), 2*(b[1]-a[1]), a[0]*a[0]+a[1]*a[1]-b[0]*b[0]-b[1]*b[1]];
          if (Math.hypot(line[0], line[1]) < EPS) {
            if (other.section > face.section) continue;
            cutter = other.polygon;
          } else cutter = clip(other.polygon, line);
        }
      } else {
        // A dormer's overhang shelters the parent; only its wall outline
        // opens the parent, through the solid cut below (also in envelopes).
        if (openDormers && isDormerOf(sections[other.section],sections[face.section])) continue;
        if (retainLower) continue;
        cutter = clip(other.polygon, difference(other.plane, face.plane));
      }
      if (cutter.length) pieces = pieces.flatMap(piece => subtract(piece, cutter));
      if (!pieces.length) break;
    }
    const cutters = exclude[face.section] || [];
    if (cutAll) {
      for (const cutter of cutters) pieces = pieces.flatMap(piece => subtract(piece, cutter));
    } else if (retainLower && cutters.length) {
      // Coplanar ownership is already resolved. Apply the normal envelope
      // cut to find the visible pieces, which occupied floors must not erase.
      let envelopePieces = pieces;
      for (const other of faces) {
        if (other.section === face.section || !boundsOverlap(face.bounds, other.bounds) || samePlane(other.plane, face.plane)) continue;
        const cutter = clip(other.polygon, difference(other.plane, face.plane));
        if (cutter.length) envelopePieces = envelopePieces.flatMap(piece => subtract(piece, cutter));
        if (!envelopePieces.length) break;
      }
      let remainder = pieces;
      for (const piece of envelopePieces) {
        remainder = remainder.flatMap(lower => subtract(lower, piece));
      }
      for (const cutter of cutters) {
        remainder = remainder.flatMap(piece => subtract(piece, cutter));
      }
      pieces = [...envelopePieces, ...remainder];
    }
    const candidates = solidFaces.get(sections[face.section]);
    if (candidates) pieces = solidPieces(face, sections[face.section], pieces, candidates, join, removed[face.section]);
    for (const other of rakeFaces[face.section]) {
      // Coplanar skins already have a single owner. Cutting that owner's
      // rake to the coincident plane would remove the only skin at the join.
      if (samePlane(other.plane, face.plane)) continue;
      const cutter=clip(other.polygon,difference(other.plane,face.plane));
      if (cutter.length) pieces=pieces.flatMap(piece=>subtract(piece,cutter,removed[face.section]));
    }
    // Preserve legacy tuck ordering/buffers; only mitres must precede the
    // upper envelope. Only non-mitre cuts remove area beneath this roof.
    for (const row of tuckCuts.get(sections[face.section])?.rows || []) if (!row.line)
      pieces = pieces.flatMap(piece => subtract(piece, row.polygon, removed[face.section]));
    for (const piece of pieces) {
      const start = labels.length;
      triangulate(piece, ([x, y]) => [x, y, valueAt(face.plane, x, y)], positions, labels, face.section);
      for (let t = start; t < labels.length; t++) { sides.push(face.side); edges.push(face.edge ?? -1); }
    }
  }
  sections.forEach((section, index) => {
    if (isSupported(section)) return;
    if (!['gable', 'hip'].includes(section.kind)) return;
    const ends = gableEnds(sections, index);
    if (ends.length) gables.push({ section: index, positions: new Float32Array(ends) });
  });
  // Non-enumerable on purpose: consumer snapshots use the clipped triangles.
  // Shell repair sees both cut kinds; shared ceilings/ends see only removed.
  return Object.defineProperties({ positions: new Float32Array(positions), section: new Int32Array(labels),
    side: sides, edge: new Int32Array(edges), gables }, {
    removed: {value: removed}, mitreRemoved: {value: mitreRemoved},
  });
}

/** Independent envelopes; section labels are local to each group's input. */
export function roofEnvelope(sections, options) {
  return {
    walled: roofSolids(sections.some(isSupported)?sections.filter(section => !isSupported(section)):sections, options),
    supported: roofSolids(sections.filter(isSupported), { ...options, cutters: sections }),
  };
}

/** Consumer mesh with independent support groups and original section labels.
 * Concave sections of one authored supported roof still share an envelope. */
export function roofMeshGroups(sections, options = {}) {
  if (!sections.some(isSupported)) return roofSolids(sections, options);
  const groups = new Map([['walled', []]]);
  sections.forEach((section, index) => {
    const key = isSupported(section) ? `supported:${section.roof || section.id || index}` : 'walled';
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(index);
  });
  const meshes = [...groups.values()].map(indices => {
    const mesh = roofSolids(indices.map(i => sections[i]), { ...options, cutters: sections,
      exclude: indices.map(i => options.exclude?.[i] || []),
      materialKey: options.materialKey ? face => options.materialKey({ ...face, section: indices[face.section] }) : null });
    return { ...mesh, section: Int32Array.from(mesh.section, i => indices[i]),
      gables: mesh.gables.map(g => ({ ...g, section: indices[g.section] })) };
  });
  return { positions: new Float32Array(meshes.flatMap(m => Array.from(m.positions))),
    section: new Int32Array(meshes.flatMap(m => Array.from(m.section))),
    side: meshes.flatMap(m => m.side), edge: new Int32Array(meshes.flatMap(m => Array.from(m.edge))),
    gables: meshes.flatMap(m => m.gables) };
}
