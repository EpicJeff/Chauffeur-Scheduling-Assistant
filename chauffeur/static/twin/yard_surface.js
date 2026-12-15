import { groundAt, inPolygon } from './twin_ground.js';
import { pathSurfacePolygons, pathBoundaries, pathCentreline } from './path_shapes.js';
import { paverSettings } from './paver_layout.js';
import { yardPaverLayout } from './paver_path.js';
import { paverProfile } from './paver_profile.js';
import { BED_SLAB_TOP_FT, EDGE_SLAB_TOP_FT, EDGE_STRIP_WIDTH_FT,
  HARDSCAPE_SLAB_TOP_FT, PATH_CURB_TOP_FT, PATH_CURB_WIDTH_FT,
  PAVER_TOP_FT, PAVER_JOINT_TOP_FT } from './yard_surface_constants.js';

// Reject boxes before testing edges. No cached plan-derived heights: editor
// previews may mutate elevations, paths and grading in place.
function withinBounds(poly, x, y, reach = 0) {
  if (!poly?.length) return false;
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const p of poly) {
    x0 = Math.min(x0, p[0]); x1 = Math.max(x1, p[0]);
    y0 = Math.min(y0, p[1]); y1 = Math.max(y1, p[1]);
  }
  return x >= x0 - reach && x <= x1 + reach && y >= y0 - reach && y <= y1 + reach;
}
const covers = (poly, x, y) => poly?.length >= 3 && withinBounds(poly, x, y) && inPolygon(poly, x, y);

function triangleHeight(a, b, c, x, y) {
  const den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1]);
  if (Math.abs(den) < 1e-12) return null;
  const u = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / den;
  const v = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / den;
  return u >= -1e-9 && v >= -1e-9 && u + v <= 1 + 1e-9 ? u * a[2] + v * b[2] + (1 - u - v) * c[2] : null;
}

// Match the paving builder's water cutouts, including spas which reach out
// of the main pool. Water itself never supplies a slab top.
export function yardPavingHoles(site, poly, includePool = false) {
  const pool = site.pool?.polygon;
  const inside = (p, outline) => {
    let value = false;
    for (let i = 0, j = outline.length - 1; i < outline.length; j = i++)
      if ((outline[i][1] > p[1]) !== (outline[j][1] > p[1]) && p[0] <
        (outline[j][0] - outline[i][0]) * (p[1] - outline[i][1]) / (outline[j][1] - outline[i][1]) + outline[i][0]) value = !value;
    return value;
  };
  const spas = (site.pool?.features || []).filter(f => f.kind === 'spa').map(f => f.polygon).filter(spa => {
    const centre = spa[0].map((_, k) => spa.reduce((s, p) => s + p[k], 0) / spa.length);
    return spa.flatMap((p, i) => [p, p.map((v, k) => (v + spa[(i + 1) % spa.length][k]) / 2)]).some(p => {
      const length = Math.hypot(centre[0] - p[0], centre[1] - p[1]) || 1;
      const q = p.map((v, k) => v + (centre[k] - v) * .05 / length);
      return inside(q, poly) && !(pool && inside(q, pool));
    });
  });
  return [...(includePool && pool && pool.every(p => inside(p, poly)) ? [pool] : []), ...spas];
}

// Highest solid yard surface at a lot-foot point; null leaves bare lawn alone.
// Pools/water are never surfaces to stand a ground lens on.
export function yardSurfaceTopAt(plan, x, y) {
  const site = plan?.site || {}, ground = groundAt(plan, x, y);
  let top = null;
  const keep = height => { if (height !== null) top = top === null ? height : Math.max(top, height); };
  const slab = (poly, elevation, thickness, holes = []) => {
    if (covers(poly, x, y) && !holes.some(h => covers(h, x, y))) keep(ground + (elevation || 0) + thickness);
  };
  for (const bed of site.beds || []) slab(bed.polygon, bed.elevation, BED_SLAB_TOP_FT);
  for (const edge of site.edges || []) if (edge.polygon?.length >= 3 && withinBounds(edge.polygon, x, y, EDGE_STRIP_WIDTH_FT))
    for (const poly of pathSurfacePolygons({points:[...edge.polygon, edge.polygon[0]], width:EDGE_STRIP_WIDTH_FT}))
      slab(poly, edge.elevation, EDGE_SLAB_TOP_FT);
  for (const h of site.hardscape || []) {
    if (h.kind !== 'path') {
      if (h.polygon?.length >= 3 && covers(h.polygon, x, y))
        slab(h.polygon, h.elevation, HARDSCAPE_SLAB_TOP_FT, yardPavingHoles(site, h.polygon, true));
      continue;
    }
    const settings = paverSettings(h);
    // Whole stones may extend beyond a narrow centreline strip. Include their
    // diagonal before rejecting, without generating a distant paver layout.
    const reach = Math.max(h.width ?? 3, ...(h.widths || []).map(w => w ?? h.width ?? 3))
      + (settings ? Math.hypot(settings.length_in, settings.width_in) / 12 : 0) + (h.edging === 'curb' ? 2 * PATH_CURB_WIDTH_FT : 0);
    if (!withinBounds(pathCentreline(h), x, y, reach)) continue;
    const polys = pathSurfacePolygons(h), layout = yardPaverLayout(h);
    if (!layout) {
      for (const poly of polys) if (covers(poly, x, y))
        slab(poly, h.elevation, HARDSCAPE_SLAB_TOP_FT, yardPavingHoles(site, poly));
    } else {
      if (['sand', 'gravel'].includes(settings.joint))
        for (const poly of polys) slab(poly, h.elevation, PAVER_JOINT_TOP_FT);
      for (const stone of layout.pavers) {
        const poly = stone.polygon;
        if (!covers(poly, x, y)) continue;
        const {bevel, inset} = paverProfile(poly);
        const flat = settings.lay === 'level' ? groundAt(plan, ...stone.centre) : null;
        const vertex = (q, drop = 0) => [...q, (flat ?? groundAt(plan, ...q)) + (h.elevation || 0) + PAVER_TOP_FT - drop];
        const upper = inset.map(q => vertex(q));
        for (let i = 1; i < poly.length - 1; i++) keep(triangleHeight(upper[0], upper[i], upper[i + 1], x, y));
        for (let i = 0; i < poly.length; i++) {
          const j = (i + 1) % poly.length, a = vertex(poly[i], bevel), b = vertex(poly[j], bevel);
          keep(triangleHeight(a, b, upper[j], x, y)); keep(triangleHeight(a, upper[j], upper[i], x, y));
        }
      }
    }
    if (h.edging === 'curb') {
      const inner = pathBoundaries(h), outer = pathBoundaries(h, PATH_CURB_WIDTH_FT);
      for (const side of ['left', 'right']) for (let i = 1; i < inner[side].length; i++) {
        const poly = [inner[side][i - 1], inner[side][i], outer[side][i], outer[side][i - 1]];
        if (covers(poly, x, y)) slab(poly, h.elevation, PATH_CURB_TOP_FT, yardPavingHoles(site, poly));
      }
    }
  }
  return top;
}
