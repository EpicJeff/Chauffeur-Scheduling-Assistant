// Lawn species: the blade each lawn type grows (docs/design/grass-blade-types.md).
// A type is a blade shape and a base colour, never slider values. Every number is
// in plan feet at today's default Cut; Cut and Scale still apply on top.
//
// rows: [t, half width] from root (t 0) to tip (t 1). A row with width 0 is a
// single tip vertex. Between two 2-vertex rows sit 2 triangles, before a tip 1.
// height + heightSpread * b / blades is blade b's height; lean + leanSpread *
// ((b * k) % blades) / blades its lean at the tip; reach the root circle radius.
// colour multiplies the lawn colour before the tint (one vec3 uniform).
export const GRASS_SPECIES = {
  // Today's clump exactly: 5 broad two-segment ribbons, 15 triangles.
  kentucky_bluegrass: {blades: 5, rows: [[0, .046], [.6, .038], [1, 0]],
    height: .29, heightSpread: .0875, lean: .1, leanSpread: .08, reach: .13, colour: [1, 1, 1]},
  perennial_ryegrass: {blades: 7, rows: [[0, .027], [.5, .02], [1, 0]],
    height: .29, heightSpread: .06, lean: .045, leanSpread: .045, reach: .125, colour: [.8, 1.04, .88]},
  fine_fescue: {blades: 12, rows: [[0, .011], [1, 0]],
    height: .3, heightSpread: .095, lean: .23, leanSpread: .16, reach: .145, colour: [1.02, 1.1, .94]},
  tall_fescue: {blades: 4, rows: [[0, .072], [.66, .058], [1, 0]],
    height: .34, heightSpread: .058, lean: .035, leanSpread: .035, reach: .115, colour: [.8, .9, 1.09]},
  bermuda: {blades: 8, rows: [[0, .02], [1, .0045]],
    height: .175, heightSpread: .042, lean: .21, leanSpread: .085, reach: .14, colour: [.86, .98, .92]},
  zoysia: {blades: 8, rows: [[0, .026], [.62, .02], [1, 0]],
    height: .185, heightSpread: .03, lean: .055, leanSpread: .035, reach: .13, colour: [.92, 1.06, .88]},
  st_augustine: {blades: 3, rows: [[0, .08], [.76, .074], [1, .042]],
    height: .19, heightSpread: .045, lean: .24, leanSpread: .08, reach: .125, colour: [.8, .92, .94]},
  centipede: {blades: 5, rows: [[0, .046], [.86, .04], [1, 0]],
    height: .21, heightSpread: .045, lean: .15, leanSpread: .07, reach: .135, colour: [1.1, 1.09, .8]},
};
export const DEFAULT_SPECIES = 'kentucky_bluegrass';
// Thin blades close the canopy with more of them, up to this many times the species count.
export const MAX_COVERAGE_GAIN = 3;

export function grassSpecies(type) {
  return GRASS_SPECIES[type] || GRASS_SPECIES[DEFAULT_SPECIES];
}

// Blades per clump that keep the species' canopy cover at this Scale (blade width).
export function coverageBlades(species, scale = 1) {
  const s = Number.isFinite(scale) && scale > 0 ? scale : 1;
  if (s >= 1) return species.blades;
  return Math.min(species.blades * MAX_COVERAGE_GAIN, Math.ceil(species.blades / s - 1e-9));
}

export function bladeTriangles(species) {
  let n = 0;
  for (let i = 1; i < species.rows.length; i++) n += species.rows[i][1] ? 2 : 1;
  return n;
}
export const clumpTriangles = (species, blades = species.blades) => bladeTriangles(species) * blades;

const gcd = (a, b) => b ? gcd(b, a % b) : a;
// The smallest step from 3 up that visits every blade once: 3 for 5 blades, as today.
export function leanStep(blades) {
  let k = 3;
  while (blades > 1 && gcd(k, blades) !== 1) k++;
  return k;
}

// Per-blade placement in the clump. For Kentucky bluegrass at 5 blades this is
// today's bladeGeometry() exactly: angle b * 2.39996, roots at reach *
// sqrt((b + .5) / n) turned 1.1 rad, height .29 + .0175 b, lean .1 + .08 ((3b) % 5) / 5.
export function bladeLayout(species, blades = species.blades) {
  const k = leanStep(blades), out = [];
  for (let b = 0; b < blades; b++) {
    const angle = b * 2.39996, reach = species.reach * Math.sqrt((b + .5) / blades);
    out.push({
      angle,
      ox: Math.cos(angle + 1.1) * reach,
      oz: Math.sin(angle + 1.1) * reach,
      height: species.height + species.heightSpread * b / blades,
      lean: species.lean + species.leanSpread * ((b * k) % blades) / blades,
    });
  }
  return out;
}

// Bounds every blade in the clump at any blade count (feet, before Cut).
export const speciesTop = species => species.height + species.heightSpread;
