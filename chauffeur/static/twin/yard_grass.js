import * as THREE from 'three';
import { windVector } from './sky/wind.js';
import { groundAt, buildingFootprint } from './twin_ground.js';
import { allPorches } from './twin_generator.js';
import { pathBoundaries, pathSurfacePolygons } from './path_shapes.js';
import { paverSettings } from './paver_layout.js';
import { yardPaverLayout } from './paver_path.js';
import { firePitOutline } from './fire_pits.js';
import { yardFireplaceOutline } from './yard_fireplaces.js';
import { TIERS } from './twin_tiers.js';
import { manifest } from './twin_library.js';
import { materialGrass } from './material_rules.js';
import { doorwaySteps } from './twin_stairs.js';
import { buildPadEdge } from './pad_edge_geometry.js';
import { retainingWallGeometry } from './twin_retaining_wall.js';
import { GRASS_SPECIES, grassSpecies, coverageBlades, bladeLayout, clumpTriangles, speciesTop } from './yard_grass_species.js';
import { resolvedLook, lawnLookVector, registerLawnLook } from './yard_look.js';
import { BLOCK_CELLS, FIELD_MAX_WIDEN, lawnDensity, lawnWidthMm, lawnRadii, widthGain, fieldLayout, levelBlocks, GRASS_FIELD_GLSL } from './grass_field.js';
import { rasterLawn, lawnTexture, lawnTextureTransform, sampleLawn } from './grass_lawn_texture.js';
import { mowCutUniforms } from './live/mow_cut.js';

export const CUT_HEIGHT = 0.35, CUT_LEAN = 0.55;
export const CUT_TINT = [0.86, 1.10, 0.80], CUT_SHEEN = 0.55;

// Project the actual pad-edge solids rather than guessing a stair run from the
// pad height. The builder accounts for lower layered ground and tread noses.
function footprint(points) {
  points.sort((a,b)=>a[0]-b[0] || a[1]-b[1]);
  const cross=(a,b,c)=>(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
  const half=list=>{const h=[];for(const p of list){while(h.length>1&&cross(h.at(-2),h.at(-1),p)<=0)h.pop();h.push(p);}return h.slice(0,-1);};
  return [...half(points),...half([...points].reverse())];
}

// An empty lawn role (including a tint-only override) remains grass.
export function grassLawn(kit) {
  const ref = kit.materials?.lawn || {}, id = ref.id || ref.asset;
  return !id || materialGrass(manifest(kit)[id], id);
}

export function grassCovers(plan, outline = p => p) {
  const site = plan.site || {}, covers = [];
  const add = (polygon, margin = .4) => { if (polygon?.length >= 3) covers.push({polygon, margin}); };
  for (const b of plan.buildings || []) {
    const a = (b.rotation || 0) * Math.PI / 180, c = Math.cos(a), s = Math.sin(a), pos = b.position || [0, 0];
    const world = poly => poly?.map(([x, y]) => [pos[0] + x*c - y*s, pos[1] + x*s + y*c]);
    add(world(outline(buildingFootprint(b))));
    for (const p of allPorches(b)) add(world(outline(p.polygon)));
    for (const r of b.rooms || []) if (r.kind === 'porch') add(world(outline(r.polygon)));
    for (const s of b.stairs || []) {
      const dx=s.to[0]-s.from[0], dy=s.to[1]-s.from[1], length=Math.hypot(dx,dy);
      if (!length) continue;
      const x=-dy/length*s.width/2, y=dx/length*s.width/2;
      add(world([s.from.map((v,i)=>v+[x,y][i]),s.to.map((v,i)=>v+[x,y][i]),
        s.to.map((v,i)=>v-[x,y][i]),s.from.map((v,i)=>v-[x,y][i])]));
    }
    for (const opening of b.openings || []) for (const step of doorwaySteps(b,opening)) add(world(step.polygon));
  }
  // Pads are the lawn at another height. Only beds and pad-edge solids clear it.
  for (const p of site.beds || []) add(p.polygon);
  for (const pad of site.terraces || []) for (let i=0;i<pad.polygon.length;i++) {
    if (pad.edges?.[i]?.edge !== 'sharp') continue;
    const points=[];
    const project=(g,part)=>{
      if (part !== 'rail') {const a=g.attributes.position;for(let j=0;j<a.count;j++)points.push([a.getX(j),-a.getZ(j)]);}
      g.dispose();
    };
    if (pad.edges[i].wall) project(retainingWallGeometry(plan,pad,i),'wall');
    buildPadEdge(plan,pad,i,project);
    // The pad no longer clears its high side for us. A wall or a stair stands
    // up out of the lawn, so its margin grows with a coarser tier's wider clump
    // (`reach`) and a blade never comes out through a face, in still air or gust.
    if (points.length) covers.push({polygon: footprint(points), margin: .4, reach: true});
  }
  for (const h of site.hardscape || []) {
    if (h.kind === 'path') {
      const layout = paverSettings(h)?.joint === 'grass' ? yardPaverLayout(h) : null;
      if (layout) {
        for (const p of layout.pavers) covers.push({polygon:p.polygon, margin:0, paver:true});
        if (h.edging === 'curb') {
          const inner=pathBoundaries(h), outer=pathBoundaries(h,.5);
          for (const side of ['left','right']) for (let i=1;i<inner[side].length;i++)
            add([inner[side][i-1],inner[side][i],outer[side][i],outer[side][i-1]]);
        }
      }
      else for (const p of pathSurfacePolygons(h)) add(p, h.edging === 'curb' ? .9 : .4);
    }
    else add(h.polygon);
  }
  const pool = site.pool;
  add(pool?.polygon, Math.max(0, pool?.coping ?? 1) + .4);
  for (const f of pool?.features || []) if (f.kind === 'spa') add(f.polygon, Math.max(0, pool.coping ?? 1) + .4);
  const pits = Array.isArray(site.fire_pit) ? site.fire_pit : site.fire_pit ? [site.fire_pit] : [];
  for (const f of pits) add(firePitOutline(f));
  for (const fp of site.fireplaces || []) if (!['ghost','proposal'].includes(fp.state)) add(yardFireplaceOutline(fp));
  // An edge polygon draws only a narrow closed strip, never its entire interior.
  for (const e of site.edges || []) if (e.polygon?.length >= 3)
    for (const p of pathSurfacePolygons({points:[...e.polygon, e.polygon[0]], width:.5})) add(p);
  return covers;
}

// Scalar prepared polygons avoid allocating vectors/edge arrays per candidate.
export function prepared(polygon, margin) {
  const len = polygon.length;
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  const ax = new Float64Array(len), ay = new Float64Array(len), bx = new Float64Array(len), by = new Float64Array(len);
  const dx = new Float64Array(len), dy = new Float64Array(len), lenSq = new Float64Array(len);
  let rectangle = len === 4;
  for (let i = 0, j = len - 1; i < len; j = i++) {
    const a = polygon[j], b = polygon[i];
    if (b[0] < x0) x0 = b[0]; if (b[0] > x1) x1 = b[0];
    if (b[1] < y0) y0 = b[1]; if (b[1] > y1) y1 = b[1];
    if (rectangle && a[0] !== b[0] && a[1] !== b[1]) rectangle = false;
    ax[i] = a[0]; ay[i] = a[1]; bx[i] = b[0]; by[i] = b[1];
    const ex = b[0] - a[0], ey = b[1] - a[1];
    dx[i] = ex; dy[i] = ey; lenSq[i] = ex * ex + ey * ey || 1;
  }
  return {polygon, len, ax, ay, bx, by, dx, dy, lenSq, margin, marginSq: margin*margin, rectangle,
    x0: x0 - margin, x1: x1 + margin, y0: y0 - margin, y1: y1 + margin};
}
export function contains(p, x, y, border = true) {
  if (x < p.x0 || x > p.x1 || y < p.y0 || y > p.y1) return false;
  if (p.rectangle && border) return true;
  let inside = false;
  const len = p.len, ax = p.ax, ay = p.ay, by = p.by, dx = p.dx, dy = p.dy, lenSq = p.lenSq;
  const checkMargin = border && p.margin > 0, mSq = p.marginSq;
  for (let i = 0; i < len; i++) {
    const a0 = ax[i], a1 = ay[i], ex = dx[i], ey = dy[i];
    if (checkMargin) {
      let t = ((x - a0) * ex + (y - a1) * ey) / lenSq[i];
      if (t < 0) t = 0; else if (t > 1) t = 1;
      const qx = x - a0 - t * ex, qy = y - a1 - t * ey;
      if (qx * qx + qy * qy < mSq) return true;
    }
    if ((a1 > y) !== (by[i] > y) && x < ex * (y - a1) / ey + a0) inside = !inside;
  }
  return inside;
}
// Bound the bent ribbons, not just their root offsets, for squeezed joints.
const JOINT_REACH = .36;
// Feet a lawn root keeps from a paver's edge.
export const PAVER_ROOT_MARGIN = .04;
// Feet of shortening lawn past the lot line.
export const SKIRT = 4;
const BLOCK_CELLS_SQ = BLOCK_CELLS * BLOCK_CELLS;
export const GRASS_MAIN_TRIANGLE_BUDGET = 1_000_000, GRASS_TRIANGLES_PER_CLUMP = 15;
// Far colour-blend band (metres) kept as legacy export; field & joint blades use bladeFarBlend.
export const GRASS_FULL_METRES = 12, GRASS_THIN_METRES = 60, GRASS_FAR_KEEP = .15, GRASS_MAX_WIDEN = 2.6;

// Shared blade & ground lawn shading constants so ground lawn matches the blades' mean colour,
// patch variation and upper-canopy tip lightening with zero drift and zero extra samplers.
export const LAWN_SHADE_CONSTANTS = Object.freeze({
  patchLo: [0.90, 1.00, 0.84],
  patchHi: [1.10, 1.02, 0.82],
  patchMean: [1.00, 1.01, 0.83],
  bladeLo: [0.88, 1.00, 0.90],
  bladeHi: [1.12, 1.04, 0.80],
  bladeMean: [1.00, 1.02, 0.85],
  tipLo: [0.30, 0.30, 0.30],
  tipHi: [1.42, 1.36, 1.00],
  tipMean: [0.86, 0.83, 0.65],
  // Upper-canopy visibility weight: lit tips sit above shaded roots, lifting the ground
  // target slightly toward tipHi so bare ground matches the blade canopy seamlessly.
  tipLift: 0.14,
  farBlendStartFactor: 2.6,
  farBlendEndFrac: 0.92,
});

export function lawnPatchWave(x, z) {
  return 0.5 + 0.5 * Math.sin(x * 0.037 + Math.sin(z * 0.041) * 2.0);
}

export function bladeFarBlend(distance, near, far) {
  const start = Math.min(near * LAWN_SHADE_CONSTANTS.farBlendStartFactor, far * 0.5);
  const end = far * LAWN_SHADE_CONSTANTS.farBlendEndFrac;
  const t = Math.max(0, Math.min(1, (distance - start) / Math.max(end - start, 1e-6)));
  return t * t * (3 - 2 * t);
}

export function groundLawnFactor(patchWave, variation = 1) {
  const C = LAWN_SHADE_CONSTANTS;
  const v = Math.max(0, Number.isFinite(variation) ? variation : 1);
  const fade = Math.min(v, 1);
  const out = [0, 0, 0];
  for (let i = 0; i < 3; i++) {
    const pRaw = C.patchLo[i] + (C.patchHi[i] - C.patchLo[i]) * patchWave;
    const p = 1 + (Math.max(0.25, C.patchMean[i] + (pRaw - C.patchMean[i]) * v) - 1) * fade;
    const b = 1 + (C.bladeMean[i] - 1) * fade;
    const tGround = C.tipMean[i] + (C.tipHi[i] - C.tipMean[i]) * C.tipLift;
    const t = 1 + (tGround - 1) * fade;
    out[i] = p * b * t;
  }
  return out;
}

export function bladeMeanFactor(patchWave, variation = 1) {
  return groundLawnFactor(patchWave, variation);
}

const glslVec3 = a => `vec3(${a.map(n => n.toFixed(4)).join(',')})`;
const groundTipColor = () => LAWN_SHADE_CONSTANTS.tipMean.map((m, i) => m + (LAWN_SHADE_CONSTANTS.tipHi[i] - m) * LAWN_SHADE_CONSTANTS.tipLift);

const roughnessMapGreenCache = new WeakMap();

export function roughnessMapMeanGreen(texture) {
  const image = texture?.image;
  if (!image) return null;
  if (roughnessMapGreenCache.has(image)) return roughnessMapGreenCache.get(image);
  if (image.data && Number.isFinite(image.width) && Number.isFinite(image.height) && image.width > 0 && image.height > 0) {
    const data = image.data;
    const pixels = image.width * image.height;
    const stride = Math.floor(data.length / pixels);
    if (stride >= 1) {
      const greenOffset = stride >= 2 ? 1 : 0;
      const isHalf = texture.type === THREE.HalfFloatType && data instanceof Uint16Array;
      const isFloat = data instanceof Float32Array;
      const scale = isFloat || isHalf ? 1 : data instanceof Uint16Array ? 1 / 65535 : 1 / 255;
      let sum = 0;
      for (let i = 0; i < pixels; i++) {
        const raw = data[i * stride + greenOffset];
        sum += isHalf ? decodeHalf(raw) : raw * scale;
      }
      const mean = Math.max(0, Math.min(1, sum / pixels));
      roughnessMapGreenCache.set(image, mean);
      return mean;
    }
  }
  if ('complete' in image && !image.complete) return null;
  const imgW = image.naturalWidth || image.width || 0;
  const imgH = image.naturalHeight || image.height || 0;
  if (imgW <= 0 || imgH <= 0) return null;
  try {
    const w = Math.min(64, imgW), h = Math.min(64, imgH);
    const canvas = typeof OffscreenCanvas === 'function'
      ? new OffscreenCanvas(w, h)
      : typeof document !== 'undefined' && typeof document.createElement === 'function'
        ? Object.assign(document.createElement('canvas'), { width: w, height: h })
        : null;
    if (!canvas) return null;
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    if (!ctx) return null;
    ctx.drawImage(image, 0, 0, w, h);
    const pixels = ctx.getImageData(0, 0, w, h).data;
    if (!pixels?.length) return null;
    let sum = 0;
    const count = pixels.length / 4;
    for (let i = 1; i < pixels.length; i += 4) sum += pixels[i];
    const mean = Math.max(0, Math.min(1, sum / (count * 255)));
    roughnessMapGreenCache.set(image, mean);
    return mean;
  } catch {
    return null;
  }
}

export function effectiveGroundRoughness(source) {
  const scalar = Number.isFinite(source?.roughness) ? source.roughness : 0.85;
  const mapMean = source?.roughnessMap ? roughnessMapMeanGreen(source.roughnessMap) : null;
  const effective = mapMean === null ? scalar : scalar * mapMean;
  return Math.max(0, Math.min(1, effective));
}

// Deterministic per-root seed for CPU paver-joint clumps.
const FROUND = Math.fround, SEED_X = FROUND(12.9898), SEED_Z = FROUND(78.233), SEED_M = FROUND(43758.5453);
export function grassSeed(x,z) {
  const n=FROUND(FROUND(Math.sin(FROUND(FROUND(FROUND(x)*SEED_X)+FROUND(FROUND(z)*SEED_Z))))*SEED_M);
  return FROUND(n-Math.floor(n));
}

// Mix the look seed into the lot-polygon hash as a uint32 salt for the GPU lattice.
export function lawnSalt(polygon, lookSeed = 0) {
  let seed = 0;
  for (const p of polygon || []) for (const n of p) seed = (Math.imul(seed, 31) + Math.round(n * 100)) | 0;
  const s = lookSeed | 0;
  if (s) seed = (Math.imul(seed, 31) ^ Math.imul(s, 0x9e3779b1)) | 0;
  return seed >>> 0;
}

function decodeHalf(h) {
  const sign = h & 0x8000 ? -1 : 1, e = (h >>> 10) & 31, m = h & 1023;
  return e === 0 ? sign * m * 2 ** -24 : e === 31 ? (m ? NaN : sign * Infinity) : sign * (1 + m / 1024) * 2 ** (e - 15);
}
function rasterGroundRange(raster) {
  const data = raster.data;
  let min = Infinity, max = -Infinity;
  for (let k = 1; k < data.length; k += 4) {
    const g = decodeHalf(data[k]);
    if (g < min) min = g;
    if (g > max) max = g;
  }
  return Number.isFinite(min) ? { min, max } : { min: 0, max: 0 };
}

// Guaranteed upper bound on the blocks level L can emit at any camera position.
// Sloped ground can eliminate the inner skip hole, so reserve the full disk.
function ringMaxBlocks(layout, levelIndex) {
  const level = layout.levels[levelIndex];
  const span = BLOCK_CELLS * level.stride;
  const lotCap = Math.max(1, Math.ceil(layout.cells[0] / span) * Math.ceil(layout.cells[1] / span));
  const diag = level.block * Math.SQRT2;
  const rOut = level.outer + diag;
  const ringAreaCap = Math.ceil(Math.PI * rOut * rOut / (level.block * level.block)) + 4;
  return Math.max(1, Math.min(lotCap, ringAreaCap));
}

function clumpTopHeight(species, lookVector) {
  const rawX = Array.isArray(lookVector) ? lookVector[0] : lookVector?.x;
  const rawZ = Array.isArray(lookVector) ? lookVector[2] : lookVector?.z;
  const heightGain = Number.isFinite(rawX) ? Math.max(0, rawX) : 1;
  const extraFuzz = Math.max(0, (Number.isFinite(rawZ) ? Math.max(0, rawZ) : 1) - 1);
  return Math.max(BASE_GRASS_TOP, speciesTop(species) * 1.10 * heightGain * (1 + .12 * extraFuzz) + .15);
}

// Conservative pre-widen horizontal reach of any vertex in the clump geometry
// under the field vertex shader's width, lean and fuzz deformations.
function clumpHorizontalReach(geometry, lookVector) {
  const rawX = Array.isArray(lookVector) ? lookVector[0] : lookVector?.x;
  const rawY = Array.isArray(lookVector) ? lookVector[1] : lookVector?.y;
  const rawZ = Array.isArray(lookVector) ? lookVector[2] : lookVector?.z;
  const heightGain = Number.isFinite(rawX) ? Math.max(0, rawX) : 1;
  const widthScale = Number.isFinite(rawY) ? Math.max(0, rawY) : 1;
  const fuzzGain = Number.isFinite(rawZ) ? Math.max(0, rawZ) : 1;
  const extraFuzz = Math.max(0, fuzzGain - 1);
  const fuzzScale = .20 * extraFuzz * (.6 + .4 * Math.min(heightGain, 2.5));
  const pos = geometry?.attributes?.position;
  const shape = geometry?.attributes?.grassShape;
  const roots = geometry?.attributes?.grassBladeRoot;
  if (!pos || !shape || !roots) return geometry?.userData?.grassRadius ?? .35;
  let maxR = 0;
  for (let j = 0; j < pos.count; j++) {
    const px = pos.getX(j), pz = pos.getZ(j);
    const t = shape.getX(j), a = shape.getZ(j), baseLeanAttr = shape.getW(j);
    const ox = roots.getX(j), oz = roots.getY(j);
    const baseLean = baseLeanAttr * t * t;
    const sa = Math.sin(a), ca = Math.cos(a);
    const x = px + (px - ox - sa * baseLean) * (widthScale - 1) + sa * baseLean * (fuzzGain - 1);
    const z = pz + (pz - oz - ca * baseLean) * (widthScale - 1) + ca * baseLean * (fuzzGain - 1);
    const r = Math.hypot(x, z) + fuzzScale * t * t;
    if (r > maxR) maxR = r;
  }
  return maxR;
}

function windSwayBound(lookVector, wind = null) {
  const rawX = Array.isArray(lookVector) ? lookVector[0] : lookVector?.x;
  const heightGain = Number.isFinite(rawX) ? Math.max(0, rawX) : 1;
  const windHeight = heightGain <= 2 ? heightGain : 2 + (heightGain - 2) * .5;
  const mag = wind ? Math.max(1, Math.hypot(wind.x, wind.y)) : 1;
  return .28 * 1.4 * windHeight * mag;
}

function cutLeanBound(species, heightGain) {
  const windHeight = heightGain <= 2 ? heightGain : 2 + (heightGain - 2) * .5;
  return CUT_LEAN * speciesTop(species) * 1.10 * windHeight;
}

// Shared across fields and previews. Tile disposal releases the currently attached
// geometry; a generic scene disposer may also call dispose, so guard live users.
const bladeGeometries = new Map();
const geometryUsers = new WeakMap();
export function bladeGeometry(species = grassSpecies(), blades = species.blades) {
  const type = Object.keys(GRASS_SPECIES).find(id => GRASS_SPECIES[id] === species);
  const key = `${type}|${blades}`;
  if (type && bladeGeometries.has(key)) return bladeGeometries.get(key);
  const positions = [], normals = [], shape = [], roots = [], indices = [];
  for (const [b, blade] of bladeLayout(species, blades).entries()) {
    const {angle:a, ox, oz, height, lean:baseLean} = blade, c = Math.cos(a), s = Math.sin(a);
    let previous = null;
    for (const [t, width] of species.rows) {
      const start = positions.length / 3, count = width ? 2 : 1, lean = baseLean*t*t;
      for (let side = 0; side < count; side++) {
        const x = side ? width : -width;
        positions.push(ox+c*x+s*lean, t*height, oz-s*x+c*lean);
        const n = new THREE.Vector3(s*.32, .95, c*.32).normalize(); normals.push(...n.toArray());
        shape.push(t, b/blades, a, baseLean); roots.push(ox, oz);
      }
      if (previous) {
        const p = previous.start;
        indices.push(p, p+1, start);
        if (count === 2) indices.push(p+1, start+1, start);
      }
      previous = {start, count};
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(positions,3));
  g.setAttribute('normal', new THREE.Float32BufferAttribute(normals,3));
  g.setAttribute('grassShape', new THREE.Float32BufferAttribute(shape,4));
  g.setAttribute('grassBladeRoot', new THREE.Float32BufferAttribute(roots,2));
  g.setIndex(indices); g.userData.bakeExcluded = true;
  g.userData.grassGeometry = {type:type || 'custom', blades, triangles:clumpTriangles(species, blades)};
  g.userData.grassRadius = Math.max(...positions.filter((_, i) => i % 3 === 0).map((x, i) => Math.hypot(x, positions[i*3+2])));
  const users = new Set(); geometryUsers.set(g, users);
  const dispose = g.dispose.bind(g); let disposed = false;
  g.dispose = () => {
    if (users.size || disposed) return;
    disposed = true; if (type) bladeGeometries.delete(key); dispose();
  };
  if (type) bladeGeometries.set(key,g);
  return g;
}
function releaseBladeGeometry(tile, geometry = tile.geometry) {
  const users = geometryUsers.get(geometry);
  if (users?.delete(tile) && !users.size) geometry.dispose();
}
function useBladeGeometry(tile, geometry) {
  const old = tile.geometry;
  if (old === geometry && geometryUsers.get(geometry)?.has(tile)) return;
  geometryUsers.get(geometry).add(tile); tile.geometry = geometry;
  if (old !== geometry) releaseBladeGeometry(tile, old);
}

// Per-level geometry shell sharing the species blade buffers while owning its
// own instanced `grassBlock` attribute (divisor BLOCK_CELLS^2).
function makeFieldGeometry(baseGeometry, grassBlock) {
  const shell = new THREE.BufferGeometry();
  for (const name of ['position', 'normal', 'grassShape', 'grassBladeRoot']) {
    shell.setAttribute(name, baseGeometry.attributes[name]);
  }
  shell.setIndex(baseGeometry.index);
  shell.setAttribute('grassBlock', grassBlock);
  shell.userData.bakeExcluded = true;
  shell.userData.grassGeometry = baseGeometry.userData.grassGeometry;
  shell.userData.grassRadius = baseGeometry.userData.grassRadius;
  shell.userData.grassBaseGeometry = baseGeometry;
  const rawDispose = shell.dispose.bind(shell);
  let disposed = false;
  shell.dispose = (keepGrassBlock = false) => {
    if (disposed) return;
    disposed = true;
    const base = shell.userData.grassBaseGeometry;
    const users = geometryUsers.get(base);
    const lastBaseUser = users ? (users.delete(shell), users.size === 0) : false;
    if (!lastBaseUser) {
      for (const name of ['position', 'normal', 'grassShape', 'grassBladeRoot']) delete shell.attributes[name];
      shell.index = null;
    }
    if (keepGrassBlock) delete shell.attributes.grassBlock;
    rawDispose();
    if (lastBaseUser) base.dispose();
  };
  geometryUsers.get(baseGeometry)?.add(shell);
  return shell;
}
function swapFieldBaseGeometry(tile, nextBaseGeometry) {
  const oldShell = tile.geometry;
  if (oldShell?.userData?.grassBaseGeometry === nextBaseGeometry) return;
  const grassBlock = oldShell.attributes.grassBlock;
  tile.geometry = makeFieldGeometry(nextBaseGeometry, grassBlock);
  oldShell.dispose(true);
}

// three multiplies vColor by instanceColor; the grass tiles use that attribute as data
// (exposure, seed, joint), never as a tint. Fail loudly if three renames the line.
function withoutInstanceColor() {
  const line = 'vColor.rgb *= instanceColor.rgb;';
  if (!THREE.ShaderChunk.color_vertex.includes(line)) throw new Error('Grass shader anchor missing: ' + line);
  return THREE.ShaderChunk.color_vertex.replace(line, '');
}
export function grassReplace(shader, stage, anchor, replacement) {
  if (!shader[stage].includes(anchor)) throw new Error('Grass shader missing anchor: ' + anchor);
  shader[stage] = shader[stage].replace(anchor, replacement);
}
const VARYING = 'varying vec4 vGrass; varying vec4 vGrassUv; varying vec2 vGrassCut;\n';
const CUT_VERTEX = `uniform sampler2D mowCut; uniform vec4 mowCutXform; uniform float mowCutFade;
// xy = model-space pass direction, zw = cut amount and view sheen.
vec4 grassCutAt(vec3 grassRoot, vec3 grassWorld) {
  if (mowCutFade <= 0.0) return vec4(0.0);
  vec2 uv = (vec2(grassRoot.x, -grassRoot.z) - mowCutXform.xy) * mowCutXform.zw;
  if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0)))) return vec4(0.0);
  float cut = texture(mowCut, uv).r;
  ivec2 size = textureSize(mowCut, 0);
  // The inclusive upper UV edge must still fetch the final texel.
  ivec2 texel = clamp(ivec2(uv * vec2(size)), ivec2(0), size - ivec2(1));
  vec2 nearest = texelFetch(mowCut, texel, 0).rg;
  float angle = nearest.g * 6.28318530718;
  vec2 dirModel = vec2(cos(angle), -sin(angle));
  vec2 dirWorld = (modelMatrix * vec4(dirModel.x, 0.0, dirModel.y, 0.0)).xz;
  vec2 toCamera = cameraPosition.xz - grassWorld.xz;
  float sheen = -dot(normalize(dirWorld), toCamera) / max(length(cameraPosition - grassWorld), 1e-6);
  float headingCut = step(0.5, nearest.r);
  return vec4(dirModel * headingCut, cut * mowCutFade, sheen * headingCut);
}
`;
const lawnBaseColors = new WeakMap();
const grassTintHooks = new WeakMap();
const scratchLawnTint = new THREE.Color();

function applyFlatLawnTint(material, state) {
  if (!material.color.equals(state.applied)) {
    state.base.copy(material.color);
  }
  if (state.tintHex && state.tintAmount > 0) {
    scratchLawnTint.set(state.tintHex);
    material.color.copy(state.base).lerp(scratchLawnTint, state.tintAmount);
  } else {
    material.color.copy(state.base);
  }
  state.applied.copy(material.color);
}

function lawnBaseState(material) {
  let state = lawnBaseColors.get(material);
  if (!state) {
    state = { base: material.color.clone(), applied: material.color.clone(), tintHex: null, tintAmount: 0 };
    const onParamsChange = () => applyFlatLawnTint(material, state);
    const onDispose = () => {
      material.removeEventListener('materialparamschange', onParamsChange);
      material.removeEventListener('dispose', onDispose);
      lawnBaseColors.delete(material);
    };
    material.addEventListener('materialparamschange', onParamsChange);
    material.addEventListener('dispose', onDispose);
    lawnBaseColors.set(material, state);
  } else if (!material.color.equals(state.applied)) {
    state.base.copy(material.color);
    state.applied.copy(material.color);
  }
  return state;
}

const BASE_GRASS_PAD = 2.2, BASE_GRASS_TOP = .7, BASE_GRASS_BOTTOM = .1;

export function fitGrassBounds(tiles, lookVector = [1, 1, 1, 1], species = grassSpecies()) {
  const rawX = Array.isArray(lookVector) ? lookVector[0] : lookVector?.x;
  const rawY = Array.isArray(lookVector) ? lookVector[1] : lookVector?.y;
  const rawZ = Array.isArray(lookVector) ? lookVector[2] : lookVector?.z;
  const heightGain = Number.isFinite(rawX) ? Math.max(0, rawX) : 1;
  const scaleGain = Number.isFinite(rawY) ? Math.max(0, rawY) : 1;
  const fuzzGain = Number.isFinite(rawZ) ? Math.max(0, rawZ) : 1;
  const extraFuzz = Math.max(0, fuzzGain - 1);
  const lean = species.lean + species.leanSpread;
  const width = Math.max(...species.rows.map(row => row[1]));
  // Keep today's bluegrass envelope as a lower bound. The geometry's measured
  // radius includes root placement and lean; only additional width scales.
  const oldRadius = (.29 + extraFuzz * (.164 + .20 * (.6 + .4 * Math.min(heightGain, 2.5)))) * scaleGain;
  const windHeight = heightGain <= 2 ? heightGain : 2 + (heightGain - 2) * .5;
  const windPad = .28 * 1.4 * windHeight;
  const top = Math.max(BASE_GRASS_TOP, speciesTop(species) * 1.10 * heightGain * (1 + .12 * extraFuzz) + .15);
  for (const tile of tiles || []) {
    const fp = tile?.userData?.grassFootprint;
    if (!fp) continue;
    const spread = Number.isFinite(tile.userData.grassSpread) ? tile.userData.grassSpread : 1;
    const radius = tile.geometry?.userData.grassRadius ?? species.reach + lean + width;
    const localRadius = Math.max(oldRadius, Math.max(radius, species.reach + width) + width * Math.max(0, scaleGain-1)
      + extraFuzz * (lean + .20 * (.6 + .4 * Math.min(heightGain, 2.5))));
    const pad = Math.max(BASE_GRASS_PAD, localRadius * GRASS_MAX_WIDEN * spread + windPad + cutLeanBound(species, heightGain));
    if (!tile.boundingBox) tile.boundingBox = new THREE.Box3();
    tile.boundingBox.min.set(fp.x0 - pad, fp.y0 - BASE_GRASS_BOTTOM, fp.z0 - pad);
    tile.boundingBox.max.set(fp.x1 + pad, fp.y1 + top, fp.z1 + pad);
    if (!tile.boundingSphere) tile.boundingSphere = new THREE.Sphere();
    tile.boundingBox.getBoundingSphere(tile.boundingSphere);
  }
}

export function applyLawnLook(root, lawnLook) {
  const look = resolvedLook('lawn', Array.isArray(lawnLook) ? {} : lawnLook);
  const lookVector = Array.isArray(lawnLook) ? lawnLook : lawnLookVector(look);
  const species = grassSpecies(look.type), blades = coverageBlades(species, widthGain(species, lawnWidthMm(look)));
  const tintHex = typeof lawnLook?.tint === 'string' && /^#[0-9a-f]{6}$/i.test(lawnLook.tint) ? lawnLook.tint : null;
  const amount = Number.isFinite(lawnLook?.tint_amount) ? Math.max(0, Math.min(1, lawnLook.tint_amount)) : 0;
  const active = Boolean(tintHex && amount > 0);
  const seen = new Set();
  const tiles = [];
  root?.traverse?.(object => {
    if (typeof object.userData?.applyLawnLook === 'function') {
      object.userData.applyLawnLook(look, species, blades, lookVector);
    }
    if (object.userData?.grassFootprint) {
      if (!object.userData.grassField) useBladeGeometry(object, bladeGeometry(species, blades));
      tiles.push(object);
    }
    for (const raw of [object.material].flat()) {
      const material = raw?.userData?.unlitSource || raw;
      if (!material) continue;
      if (!seen.has(material)) {
        seen.add(material);
        const uniforms = material.userData?.grassUniforms;
        uniforms?.grassSpecies?.value.set(...species.colour);
        const hook = uniforms && grassTintHooks.get(uniforms);
        if (hook) {
          hook(tintHex, amount);
          continue;
        }
        const groundUniforms = material.userData?.lawnGroundUniforms;
        if (groundUniforms) {
          groundUniforms.lawnGround.value.set(species.colour[0], species.colour[1], species.colour[2], look.variation);
        }
        if (material.userData?.seasonLawn && material.color?.isColor && (active || lawnBaseColors.has(material))) {
          const state = lawnBaseState(material);
          state.tintHex = active ? tintHex : null;
          state.tintAmount = active ? amount : 0;
          applyFlatLawnTint(material, state);
        }
      }
      if (raw !== material && material.userData?.seasonLawn && !material.userData?.grassUniforms
          && raw?.color?.isColor && material.color?.isColor) {
        raw.color.copy(material.color);
      }
    }
  });
  if (tiles.length) fitGrassBounds(tiles, lookVector, species);
}
registerLawnLook(applyLawnLook);

// Attach the ground lawn colour/patch match hook to a terrain/outer lawn material.
// Adds zero texture samplers and runs at #include <color_fragment> so season dormancy
// (#include <alphamap_fragment>) and weather wetness/snow (#include <normal_fragment_maps>)
// transform the matched ground identically to the blades.
export function installGroundLawnMaterial(material, lawnLook = null) {
  if (!material) return material;
  const look = resolvedLook('lawn', lawnLook);
  const species = grassSpecies(look.type);
  const existing = material.userData?.lawnGroundUniforms;
  if (existing) {
    existing.lawnGround.value.set(species.colour[0], species.colour[1], species.colour[2], look.variation);
    return material;
  }
  const uniforms = {
    lawnGround: { value: new THREE.Vector4(species.colour[0], species.colour[1], species.colour[2], look.variation) },
  };
  const prevCompile = material.onBeforeCompile;
  const hasPrev = prevCompile && prevCompile !== THREE.Material.prototype.onBeforeCompile;
  const prevKey = material.customProgramCacheKey !== THREE.Material.prototype.customProgramCacheKey
    ? material.customProgramCacheKey : null;
  const C = LAWN_SHADE_CONSTANTS;
  const tipGround = groundTipColor();
  const patchGroundShader = shader => {
    Object.assign(shader.uniforms, uniforms);
    if (!shader.vertexShader.includes('varying vec2 vLawnPlan;')) {
      shader.vertexShader = 'varying vec2 vLawnPlan;\n' + shader.vertexShader;
      grassReplace(shader, 'vertexShader', '#include <begin_vertex>',
        '#include <begin_vertex>\nvLawnPlan = transformed.xz;');
    }
    if (!shader.fragmentShader.includes('uniform vec4 lawnGround;')) {
      shader.fragmentShader = 'varying vec2 vLawnPlan;\nuniform vec4 lawnGround;\n' + shader.fragmentShader;
      grassReplace(shader, 'fragmentShader', '#include <color_fragment>', `#include <color_fragment>
{
  float lawnWave = .5 + .5 * sin(vLawnPlan.x * .037 + sin(vLawnPlan.y * .041) * 2.0);
  vec3 lawnPatch = mix(${glslVec3(C.patchLo)}, ${glslVec3(C.patchHi)}, lawnWave);
  float lawnVar = max(0.0, lawnGround.w);
  float lawnVarFade = min(lawnVar, 1.0);
  vec3 lawnPatchMean = ${glslVec3(C.patchMean)};
  lawnPatch = mix(vec3(1.0), max(vec3(.25), lawnPatchMean + (lawnPatch - lawnPatchMean) * lawnVar), lawnVarFade);
  vec3 lawnBlade = mix(vec3(1.0), ${glslVec3(C.bladeMean)}, lawnVarFade);
  vec3 lawnTip = mix(vec3(1.0), ${glslVec3(tipGround)}, lawnVarFade);
  diffuseColor.rgb *= lawnGround.rgb * lawnPatch * lawnBlade * lawnTip;
}`);
    }
  };
  const programKey = () => (prevKey ? prevKey.call(material) + '|' : '') + 'lawn-ground-1';
  const unlitHook = { hook: patchGroundShader, key: () => programKey() + '|matcap' };
  const onCompile = function(shader, renderer) {
    if (hasPrev) prevCompile.call(this, shader, renderer);
    patchGroundShader(shader);
  };
  const attach = target => {
    target.onBeforeCompile = onCompile;
    target.customProgramCacheKey = programKey;
    Object.defineProperty(target.userData, 'lawnGroundUniforms', { value: uniforms });
    Object.defineProperty(target.userData, 'unlitHook', { value: unlitHook });
  };
  attach(material);
  const rawClone = material.clone;
  material.clone = function() {
    const target = rawClone.call(this);
    target.clone = this.clone;
    attach(target);
    return target;
  };
  return material;
}

export function grassMaterial(source, { field = true, shared = null, ring = null } = {}) {
  const material = new THREE.MeshStandardMaterial({name:'yard blades', side:THREE.DoubleSide, roughness:.9});
  material.userData.seasonLawn = true;
  material.userData.grassField = field;
  const baseUniforms = shared || {
    grassTime:{value:0}, grassWind:{value:new THREE.Vector2(.18,0)}, grassTint:{value:source.color}, grassMap:{value:null},
    grassSpecies:{value:new THREE.Vector3(1,1,1)}, grassHasMap:{value:0}, grassUvMatrix:{value:new THREE.Matrix3()}, grassLook:{value:new THREE.Vector4(1,1,1,1)},
    grassLawn:{value:null}, grassLawnXform:{value:new THREE.Vector4(0,0,1,1)},
    grassSalt:{value:0}, grassCell0:{value:.15}, grassOrigin:{value:new THREE.Vector2()},
    grassNear:{value:10}, grassFar:{value:130}, grassGroundRoughness:{value:effectiveGroundRoughness(source)},
  };

  const uniforms = field
    ? { ...baseUniforms, grassRing: { value: ring ? new THREE.Vector2(ring[0], ring[1]) : new THREE.Vector2(0, 20) } }
    : baseUniforms;
  if (!shared) {
    const tinted = new THREE.Color(), tintColor = new THREE.Color();
    const watchedImages = new WeakSet();
    let tintHex = null, tintAmount = 0, disposed = false;
    const syncRoughness = () => {
      const img = source.roughnessMap?.image;
      if (img && 'complete' in img && !img.complete && typeof img.addEventListener === 'function' && !watchedImages.has(img)) {
        watchedImages.add(img);
        img.addEventListener('load', () => { if (!disposed) syncRoughness(); }, { once: true });
      }
      baseUniforms.grassGroundRoughness.value = effectiveGroundRoughness(source);
    };
    const applyTint = (hex = tintHex, amount = tintAmount) => {
      tintHex = hex; tintAmount = amount;
      const base = lawnBaseColors.has(source) ? lawnBaseState(source).base : source.color;
      if (tintHex && tintAmount > 0) {
        tintColor.set(tintHex);
        tinted.copy(base).lerp(tintColor, tintAmount);
        baseUniforms.grassTint.value = tinted;
      } else {
        baseUniforms.grassTint.value = lawnBaseColors.has(source) && !source.color.equals(base) ? base : source.color;
      }
      syncRoughness();
    };
    grassTintHooks.set(baseUniforms, applyTint);
    const sync = () => {
      baseUniforms.grassMap.value = source.map; baseUniforms.grassHasMap.value = source.map ? 1 : 0;
      if (source.map) { source.map.updateMatrix(); baseUniforms.grassUvMatrix.value.copy(source.map.matrix); }
      applyTint();
    };
    sync(); source.addEventListener('materialparamschange', sync);
    source.addEventListener('texturesattached', syncRoughness);
    // Kit textures resolve asynchronously without materialparamschange.
    Promise.resolve(source.userData.ready).then(() => { if (!disposed) sync(); });
    material.addEventListener('dispose', () => {
      disposed = true;
      source.removeEventListener('materialparamschange', sync);
      source.removeEventListener('texturesattached', syncRoughness);
    });
  }
  const tintHook = grassTintHooks.get(baseUniforms);
  if (tintHook && uniforms !== baseUniforms) grassTintHooks.set(uniforms, tintHook);
  const compileVertex = shader => {
    Object.assign(shader.uniforms, uniforms, mowCutUniforms);
    if (field) {
      shader.vertexShader = '#undef USE_INSTANCING\n' + VARYING +
        'attribute vec4 grassShape; attribute vec2 grassBladeRoot; attribute vec3 grassBlock;\n' +
        'uniform float grassTime; uniform vec2 grassWind; uniform mat3 grassUvMatrix; uniform vec4 grassLook;\n' +
        'uniform sampler2D grassLawn; uniform vec4 grassLawnXform;\n' +
        'uniform uint grassSalt; uniform float grassCell0; uniform vec2 grassOrigin;\n' +
        'uniform float grassNear; uniform float grassFar; uniform vec2 grassRing;\n' +
        GRASS_FIELD_GLSL + '\n' + CUT_VERTEX + shader.vertexShader;
      grassReplace(shader, 'vertexShader', '#include <color_vertex>', withoutInstanceColor());
      // Place the clump at the top of main: MeshBasicMaterial (Wireframe) only
      // includes beginnormal_vertex with an env map or skinning.
      grassReplace(shader, 'vertexShader', 'void main() {', `void main() {
uvec2 grassCellId = grassCell(grassBlock, gl_InstanceID);
float grassSeed = grassCellSeed(grassCellId, grassSalt);
vec2 grassPlan = grassCellRoot(grassCellId, grassSalt, grassOrigin, grassCell0);
vec4 grassSample = texture2D(grassLawn, (grassPlan - grassLawnXform.xy) * grassLawnXform.zw);
vec3 grassRoot = vec3(grassPlan.x, grassSample.g - 0.04, -grassPlan.y);
vec3 grassWorld = (modelMatrix * vec4(grassRoot, 1.0)).xyz;
vec4 grassCut = grassCutAt(grassRoot, grassWorld);
vGrassCut = grassCut.zw;
float grassBladeHeight = position.y / max(grassShape.x, 1e-4);
float grassDistanceWorld = distance(cameraPosition, grassWorld);
float grassDistance = grassDistanceWorld / max(length(modelMatrix[0].xyz), 1e-6);
float grassFarBlend = smoothstep(min(grassNear * ${LAWN_SHADE_CONSTANTS.farBlendStartFactor.toFixed(2)}, grassFar * 0.5), grassFar * ${LAWN_SHADE_CONSTANTS.farBlendEndFrac.toFixed(2)}, grassDistance);
float grassExposure = grassSample.b;
float grassTurn = grassCellHash(grassCellId, grassSalt, 3u) * 6.2831853;
float grassHeight = (0.68 + 0.42 * grassCellHash(grassCellId, grassSalt, 4u)) * grassSample.a;
float grassCos = cos(grassTurn), grassSin = sin(grassTurn);`);
      grassReplace(shader, 'vertexShader', '#include <beginnormal_vertex>', `#include <beginnormal_vertex>
objectNormal.y /= max(grassHeight, 1e-4);
objectNormal.xz = vec2(grassCos * objectNormal.x + grassSin * objectNormal.z, -grassSin * objectNormal.x + grassCos * objectNormal.z);
objectNormal = normalize(mix(normalize(objectNormal), normalize(vec3(grassCut.x, 1.0, grassCut.y)), grassCut.z * ${CUT_LEAN.toFixed(2)}));
objectNormal = normalize(mix(normalize(objectNormal), vec3(0.0, 1.0, 0.0), grassFarBlend));`);
      grassReplace(shader, 'vertexShader', '#include <begin_vertex>', `#include <begin_vertex>
float grassJoint = 0.0;
float grassKeep = grassDistance <= grassNear ? 1.0 : (grassNear / grassDistance) * (grassNear / grassDistance);
float grassScale = grassClumpScale(grassSeed, grassDistance, grassNear, grassFar)
  * grassRingOwns(grassDistance, grassRing.x, grassRing.y)
  * (grassSample.r > 0.0 && grassSample.a > 0.0 ? 1.0 : 0.0);
float grassBladeA = grassShape.z;
float grassBaseLean = grassShape.w * grassShape.x * grassShape.x;
float grassWidth = mix(grassLook.y, min(grassLook.y, 1.0), grassJoint);
// Add only the width delta, so Scale 1 leaves the original position untouched.
transformed.x += (transformed.x - grassBladeRoot.x - sin(grassBladeA)*grassBaseLean) * (grassWidth - 1.0);
transformed.z += (transformed.z - grassBladeRoot.y - cos(grassBladeA)*grassBaseLean) * (grassWidth - 1.0);
float grassExtraFuzz = max(0.0, grassLook.z - 1.0);
float grassFuzzAngle = fract(grassSeed * 17.3 + grassShape.y * 5.7) * 6.2831853;
float grassFuzzMag = (.06 + .14 * fract(grassSeed * 31.7 + grassShape.y * 11.3)) * grassShape.x * grassShape.x;
transformed.xz += vec2(sin(grassBladeA), cos(grassBladeA)) * grassBaseLean * mix(grassLook.z - 1.0, min(grassLook.z - 1.0, 0.0), grassJoint);
transformed.xz += vec2(cos(grassFuzzAngle), sin(grassFuzzAngle)) * grassFuzzMag * grassExtraFuzz * (.6 + .4 * min(grassLook.x, 2.5)) * (1.0 - grassJoint);
transformed.y *= grassLook.x * (1.0 + (fract(grassSeed * 13.1 + grassShape.y * 7.3) - .5) * .24 * grassExtraFuzz);
transformed.xz *= 1.0 + (min(${FIELD_MAX_WIDEN.toFixed(1)}, inversesqrt(max(grassKeep, 1e-8))) - 1.0)*(1.0-grassJoint);
transformed *= grassScale;
transformed.y *= grassHeight;
transformed.y *= mix(1.0, ${CUT_HEIGHT.toFixed(2)}, grassCut.z);
transformed.xz = vec2(grassCos * transformed.x + grassSin * transformed.z, -grassSin * transformed.x + grassCos * transformed.z);
float gust = sin(grassRoot.x*.11 + grassRoot.z*.07 + grassTime*.8)
  + .4*sin(grassRoot.z*.23 - grassRoot.x*.09 - grassTime*.57);
// Keep wind sway linear with blade height up to 2x and gentler past 2x.
float grassWindHeight = grassLook.x <= 2.0 ? grassLook.x : 2.0 + (grassLook.x - 2.0) * .5;
vec2 wind = grassWind * .28 * gust * grassShape.x*grassShape.x * grassWindHeight * grassScale*(1.0-grassJoint);
transformed.xz += wind;
transformed.xz += grassCut.xy * ${CUT_LEAN.toFixed(2)} * grassShape.x * grassShape.x * grassBladeHeight * grassWindHeight * grassHeight * grassScale * grassCut.z;
transformed += grassRoot;
vGrass = vec4(grassShape.xy, grassSeed, .5+.5*sin(grassRoot.x*.037+sin(grassRoot.z*.041)*2.0));
vGrassUv = vec4((grassUvMatrix * vec3(grassRoot.x, grassRoot.z, 1.0)).xy, grassFarBlend, grassLook.w);`);
    } else {
      shader.vertexShader = VARYING +
        'attribute vec4 grassShape; attribute vec2 grassBladeRoot;\n' +
        'uniform float grassTime; uniform vec2 grassWind; uniform mat3 grassUvMatrix; uniform vec4 grassLook;\n' +
        'uniform float grassNear; uniform float grassFar;\n' +
        GRASS_FIELD_GLSL + '\n' + CUT_VERTEX + shader.vertexShader;
      grassReplace(shader,'vertexShader','#include <color_vertex>', withoutInstanceColor());
      grassReplace(shader, 'vertexShader', 'void main() {', `void main() {
vec3 grassRoot = instanceMatrix[3].xyz;
vec3 grassWorld = (modelMatrix * vec4(grassRoot, 1.0)).xyz;
vec4 grassCut = grassCutAt(grassRoot, grassWorld);
vGrassCut = grassCut.zw;
float grassBladeHeight = position.y / max(grassShape.x, 1e-4);`);
      grassReplace(shader, 'vertexShader', '#include <beginnormal_vertex>', `#include <beginnormal_vertex>
// Three applies the instance inverse-transpose later. Bring the target normal
// back with the transpose, including the joint clumps' unequal axis scales.
vec3 grassCutNormal = transpose(mat3(instanceMatrix)) * vec3(grassCut.x, 1.0, grassCut.y);
objectNormal = normalize(mix(normalize(objectNormal), normalize(grassCutNormal), grassCut.z * ${CUT_LEAN.toFixed(2)}));`);
      grassReplace(shader, 'vertexShader', '#include <begin_vertex>', `#include <begin_vertex>
float grassJoint = 1.0-instanceColor.b;
float grassDistanceWorld = distance(cameraPosition, grassWorld);
float grassDistance = grassDistanceWorld / max(length(modelMatrix[0].xyz), 1e-6);
float grassFarBlend = smoothstep(min(grassNear * ${LAWN_SHADE_CONSTANTS.farBlendStartFactor.toFixed(2)}, grassFar * 0.5), grassFar * ${LAWN_SHADE_CONSTANTS.farBlendEndFrac.toFixed(2)}, grassDistance);
float grassSeed = instanceColor.g;
float grassKeep = grassDistance <= grassNear ? 1.0 : (grassNear / grassDistance) * (grassNear / grassDistance);
float grassScale = grassClumpScale(grassSeed, grassDistance, grassNear, grassFar);
float grassBladeA = grassShape.z;
float grassBaseLean = grassShape.w * grassShape.x * grassShape.x;
float grassWidth = mix(grassLook.y, min(grassLook.y, 1.0), grassJoint);
transformed.x += (transformed.x - grassBladeRoot.x - sin(grassBladeA)*grassBaseLean) * (grassWidth - 1.0);
transformed.z += (transformed.z - grassBladeRoot.y - cos(grassBladeA)*grassBaseLean) * (grassWidth - 1.0);
float grassExtraFuzz = max(0.0, grassLook.z - 1.0);
float grassFuzzAngle = fract(grassSeed * 17.3 + grassShape.y * 5.7) * 6.2831853;
float grassFuzzMag = (.06 + .14 * fract(grassSeed * 31.7 + grassShape.y * 11.3)) * grassShape.x * grassShape.x;
transformed.xz += vec2(sin(grassBladeA), cos(grassBladeA)) * grassBaseLean * mix(grassLook.z - 1.0, min(grassLook.z - 1.0, 0.0), grassJoint);
transformed.xz += vec2(cos(grassFuzzAngle), sin(grassFuzzAngle)) * grassFuzzMag * grassExtraFuzz * (.6 + .4 * min(grassLook.x, 2.5)) * (1.0 - grassJoint);
transformed.y *= grassLook.x * (1.0 + (fract(grassSeed * 13.1 + grassShape.y * 7.3) - .5) * .24 * grassExtraFuzz);
transformed.xz *= 1.0 + (min(${FIELD_MAX_WIDEN.toFixed(1)}, inversesqrt(max(grassKeep, 1e-8))) - 1.0)*(1.0-grassJoint);
transformed *= grassScale;
transformed.y *= mix(1.0, ${CUT_HEIGHT.toFixed(2)}, grassCut.z);
float gust = sin(grassRoot.x*.11 + grassRoot.z*.07 + grassTime*.8)
  + .4*sin(grassRoot.z*.23 - grassRoot.x*.09 - grassTime*.57);
float grassWindHeight = grassLook.x <= 2.0 ? grassLook.x : 2.0 + (grassLook.x - 2.0) * .5;
vec2 wind = grassWind * .28 * gust * grassShape.x*grassShape.x * grassWindHeight * grassScale*(1.0-grassJoint);
transformed.xz += vec2(dot(instanceMatrix[0].xz, wind), dot(instanceMatrix[2].xz, wind)) / max(dot(instanceMatrix[0].xz, instanceMatrix[0].xz),1e-6);
vec2 grassCutLean = grassCut.xy * ${CUT_LEAN.toFixed(2)} * grassShape.x * grassShape.x * grassBladeHeight * grassWindHeight * instanceMatrix[1].y * grassScale * grassCut.z;
// begin_vertex precedes Three's clump turn and root translation. Undo each
// horizontal axis scale separately so the resulting lean follows the plan pass.
transformed.xz += vec2(dot(instanceMatrix[0].xz, grassCutLean) / max(dot(instanceMatrix[0].xz, instanceMatrix[0].xz), 1e-6),
                       dot(instanceMatrix[2].xz, grassCutLean) / max(dot(instanceMatrix[2].xz, instanceMatrix[2].xz), 1e-6));
vGrass = vec4(grassShape.xy, grassSeed, .5+.5*sin(grassRoot.x*.037+sin(grassRoot.z*.041)*2.0));

vGrassUv = vec4((grassUvMatrix * vec3(grassRoot.x, grassRoot.z, 1.0)).xy, grassFarBlend, grassLook.w);`);
    }
  };
  const compile = (shader, unlit = false) => {
    compileVertex(shader);
    const C = LAWN_SHADE_CONSTANTS;
    const tipGround = groundTipColor();
    shader.fragmentShader = VARYING + 'uniform vec3 grassSpecies; uniform vec3 grassTint; uniform sampler2D grassMap; uniform float grassHasMap;' +
      (unlit ? '\n' : ' uniform float grassGroundRoughness;\n') + shader.fragmentShader;
    grassReplace(shader, 'fragmentShader', '#include <color_fragment>', `#include <color_fragment>
vec3 lawn = grassTint;
if (grassHasMap > .5) lawn *= texture2D(grassMap, vGrassUv.xy).rgb;
lawn *= grassSpecies;
// "patch" is a reserved word in GLSL ES 3.
vec3 lawnPatch = mix(${glslVec3(C.patchLo)}, ${glslVec3(C.patchHi)}, vGrass.w);
vec3 lawnBlade = mix(${glslVec3(C.bladeLo)}, ${glslVec3(C.bladeHi)}, fract(vGrass.z*7.0+vGrass.y*3.3));
// Shaded at the root, lit and a little yellow at the tip: the tips sit above the
// lawn colour under them, which is what gives the field its depth.
// The canopy shades its own floor: deep at the root, so what shows between the
// tips reads as more grass, not as ground.
vec3 lawnTip = mix(${glslVec3(C.tipLo)}, ${glslVec3(C.tipHi)}, smoothstep(0.0, 1.0, vGrass.x));
float lawnVar = max(0.0, vGrassUv.w);
float lawnVarFade = min(lawnVar, 1.0);
vec3 lawnPatchMean = ${glslVec3(C.patchMean)}, lawnBladeMean = ${glslVec3(C.bladeMean)}, lawnTipMean = ${glslVec3(C.tipMean)};
lawnPatch = mix(vec3(1.0), max(vec3(.25), lawnPatchMean + (lawnPatch - lawnPatchMean) * lawnVar), lawnVarFade);
vec3 lawnBladeGround = mix(vec3(1.0), lawnBladeMean, lawnVarFade);
vec3 lawnTipGround = mix(vec3(1.0), ${glslVec3(tipGround)}, lawnVarFade);
lawnBlade = mix(vec3(1.0), max(vec3(.25), lawnBladeMean + (lawnBlade - lawnBladeMean) * lawnVar), lawnVarFade);
lawnTip = mix(vec3(1.0), max(vec3(.08), lawnTipMean + (lawnTip - lawnTipMean) * lawnVar), lawnVarFade);
vec3 lawnGroundCol = lawnPatch * lawnBladeGround * lawnTipGround;
vec3 lawnUncut = lawn;
lawn *= mix(vec3(1.0), ${glslVec3(CUT_TINT)} * (1.0 + ${CUT_SHEEN.toFixed(2)} * vGrassCut.y), vGrassCut.x);
diffuseColor.rgb *= mix(lawn * lawnPatch * lawnBlade * lawnTip, lawnUncut * lawnGroundCol, vGrassUv.z);`);
    grassReplace(shader, 'fragmentShader', '#include <normal_fragment_begin>',
      '#include <normal_fragment_begin>\nnormal *= gl_FrontFacing ? 1.0 : -1.0;');
    if (!unlit) grassReplace(shader, 'fragmentShader', '#include <roughnessmap_fragment>',
      '#include <roughnessmap_fragment>\nroughnessFactor = mix(mix(.96, .53, vGrass.x), grassGroundRoughness, vGrassUv.z);');
  };
  const programKey = field ? 'yard-grass-field-1' : 'yard-grass-joint-1';
  material.onBeforeCompile = shader => compile(shader);

  material.customProgramCacheKey = () => programKey;
  const unlitHook = {hook:shader => compile(shader,true), key:() => programKey + '|matcap'};
  const clayHook = {hook:shader => {
    compileVertex(shader);
    grassReplace(shader, 'fragmentShader', '#include <normal_fragment_begin>',
      '#include <normal_fragment_begin>\nnormal *= gl_FrontFacing ? 1.0 : -1.0;');
  }, key:() => programKey + '|clay'};
  const wireHook = {hook:shader => compileVertex(shader), key:() => programKey + '|wire'};
  const attach = target => {
    target.userData.seasonLawn = true;
    target.userData.grassField = field;
    Object.defineProperty(target.userData,'grassUniforms',{value:uniforms});
    Object.defineProperty(target.userData,'unlitHook',{value:unlitHook});
    Object.defineProperty(target.userData,'clayHook',{value:clayHook});
    Object.defineProperty(target.userData,'wireHook',{value:wireHook});
  };
  attach(material);
  const clone = material.clone;
  material.clone = function() {
    const target = clone.call(this); target.onBeforeCompile = this.onBeforeCompile;
    target.customProgramCacheKey = this.customProgramCacheKey; target.clone = this.clone; attach(target); return target;
  };
  return material;
}

export function jointClumps(plan, spread, budget = TIERS.max.lawnBlades, raw = grassCovers(plan), species = grassSpecies()) {
  const jointReach = Math.max(JOINT_REACH, species.reach + species.lean + species.leanSpread + Math.max(...species.rows.map(row => row[1])));
  const lot = plan.site?.lot;
  const paths = (plan.site?.hardscape || []).filter(h => h.kind === 'path' && paverSettings(h)?.joint === 'grass');
  if (!lot?.length || !budget || !paths.length) return new Float32Array();
  const boundary = prepared(lot,0), covers = raw.map(p => ({...prepared(p.polygon,p.margin), paver:p.paver}));
  // A local lookup bounds the work even for thousands of stones on a long path.
  const bins = new Map(), wide = [], size = Math.max(2, spread*jointReach*2);
  for (const p of covers) {
    const x0=Math.floor((p.x0-jointReach*spread)/size), x1=Math.floor((p.x1+jointReach*spread)/size);
    const y0=Math.floor((p.y0-jointReach*spread)/size), y1=Math.floor((p.y1+jointReach*spread)/size);
    if ((x1-x0+1)*(y1-y0+1)>256) { wide.push(p); continue; }
    for (let x=x0;x<=x1;x++) for (let y=y0;y<=y1;y++) {
      const k=x+','+y;if(!bins.has(k))bins.set(k,[]);bins.get(k).push(p);
    }
  }
  const matrices = [];
  for (const h of paths) {
    const layout = yardPaverLayout(h);
    if (!layout || layout.jointWidth < .5/12) continue;
    for (const [a,b] of layout.joints) {
      const dx=b[0]-a[0], dy=b[1]-a[1], length=Math.hypot(dx,dy), ux=dx/length, uy=dy/length;
      for (let d=.075;d<length;d+=.15) {
        if (matrices.length/16 >= budget) return new Float32Array(matrices);
        const x=a[0]+ux*d, y=a[1]+uy*d;
        if (!contains(boundary,x,y,false)) continue;
        const nearby=[...(bins.get(Math.floor(x/size)+','+Math.floor(y/size)) || []), ...wide];
        if (nearby.some(p=>contains(p,x,y))) continue;
        let clearance=layout.jointWidth/2;
        for (const p of nearby) if (p.paver) for (let i=0;i<p.polygon.length;i++) {
          const v=p.polygon[i],w=p.polygon[(i+1)%p.polygon.length],ex=w[0]-v[0],ey=w[1]-v[1];
          const t=Math.max(0,Math.min(1,((x-v[0])*ex+(y-v[1])*ey)/(ex*ex+ey*ey||1)));
          clearance=Math.min(clearance,Math.hypot(x-v[0]-t*ex,y-v[1]-t*ey));
        }
        const across=Math.min(spread,clearance/jointReach);
        let along=spread;
        if (across < .001) continue;
        // Preserve length along straight joints. At fanned corners shorten only
        // until the clump's rectangle clears every neighbouring convex stone.
        const clear = p => p.polygon.some((v,i) => {
          const w=p.polygon[(i+1)%p.polygon.length], ex=w[0]-v[0], ey=w[1]-v[1], len=Math.hypot(ex,ey);
          const outside=(ey*(x-v[0])-ex*(y-v[1]))/len;
          const reach=jointReach*(Math.abs(ey*uy+ex*ux)*across+Math.abs(ey*ux-ex*uy)*along)/len;
          return outside >= reach-1e-8;
        });
        while (along >= .001 && nearby.some(p=>p.paver&&!clear(p))) along *= .5;
        if (along < .001) continue;
        // Local x runs across the joint, z along it; species reach bounds both.
        matrices.push(-uy*across,0,-ux*across,0, 0,.6,0,0, ux*along,0,-uy*along,0,
          x,groundAt(plan,x,y)-.04,-y,1);
      }
    }
  }
  return new Float32Array(matrices);
}

function createEmptyGrassResult(tier, growsGrass, blades, triangles) {
  let fringeExtra = 0;
  return {
    tier, growsGrass, jointInstances: 0, draws: 0, regions: 0, animated: false, limited: false,
    mesh: null, tiles: [], levels: [], jointMesh: null, layout: null, raster: null, salt: 0,
    groundRange: { min: 0, max: 0 }, clumpHeight: BASE_GRASS_TOP, spread: 1,
    get instances() { return fringeExtra; },
    set instances(v) { fringeExtra = Math.max(0, v); },
    get bladesPerClump() { return blades; },
    get trianglesPerClump() { return triangles; },
    placedClumps() { return 0; },
    update() {},
    reraster() { return null; },
    setHiddenPads() {},
    setSkyCover() {},
  };
}

function buildGrassFieldHost(plan, kit, tier, source, raster, joints, { cover = null, hiddenPads = [] } = {}) {
  const lawnLook = resolvedLook('lawn', plan.site?.look?.lawn);
  const lookVector = lawnLookVector(lawnLook);
  const species = grassSpecies(lawnLook.type);
  const blades = coverageBlades(species, widthGain(species, lawnWidthMm(lawnLook)));
  const polygon = plan.site?.lot;
  const lot = prepared(polygon, SKIRT);
  const box = { x0: lot.x0, y0: lot.y0, x1: lot.x1, y1: lot.y1 };
  let radii = lawnRadii(lawnLook, tier);
  let layout = fieldLayout({ box, density: lawnDensity(lawnLook), bladesPerClump: blades, tier, ...radii });
  const baseGeometry = bladeGeometry(species, blades);
  const texture = lawnTexture(raster);
  let groundRange = rasterGroundRange(raster);
  let clumpHeight = clumpTopHeight(species, lookVector);
  let salt = lawnSalt(polygon, lawnLook.seed);
  let currentPlan = plan;
  let currentRaster = raster;
  let currentSpecies = species;
  let currentBlades = blades;
  let currentBaseGeometry = baseGeometry;
  let currentLookSeed = lawnLook.seed;
  let currentDensity = lawnDensity(lawnLook);
  let currentCover = cover;
  let currentCoverKey = cover?.key ?? null;
  let currentHiddenPads = [...new Set(hiddenPads)].sort();
  let currentHiddenKey = currentHiddenPads.join('\0');
  let currentTexture = texture;
  let fringeExtra = 0;

  const baseMaterial = grassMaterial(source, { field: true, ring: [layout.levels[0].inner, layout.levels[0].outer] });
  const sharedUniforms = baseMaterial.userData.grassUniforms;
  sharedUniforms.grassSpecies.value.set(...species.colour);
  sharedUniforms.grassLook.value.set(...lookVector);
  sharedUniforms.grassLawn.value = texture;
  sharedUniforms.grassLawnXform.value.set(...lawnTextureTransform(raster));
  sharedUniforms.grassSalt.value = salt;
  sharedUniforms.grassCell0.value = layout.cell0;
  sharedUniforms.grassOrigin.value.set(layout.origin[0], layout.origin[1]);
  sharedUniforms.grassNear.value = layout.near;
  sharedUniforms.grassFar.value = layout.far;

  const mesh = new THREE.Group();
  mesh.name = 'lawn tiles';
  mesh.userData.yardGrass = true;
  mesh.userData.noOcclusion = true;
  mesh.userData.reflectionExclude = true;

  const levels = [];
  // Level zero stays alive as rings grow/shrink, retaining the texture and program.
  const liveMats = new Set();
  const ownMaterial = m => {
    liveMats.add(m);
    m.addEventListener('dispose', () => {
      liveMats.delete(m);
      if (!liveMats.size && currentTexture) {
        currentTexture.dispose();
        currentTexture = null;
      }
    });
  };
  // Reserve block capacity for the smallest species clump (3 blades) at this density
  // so switching species or blade width never reallocates grassBlock buffers.
  const createLevel = (L, reserveLayout = layout) => {
    const level = layout.levels[L];
    const maxBlocks = Math.max(ringMaxBlocks(layout, L), ringMaxBlocks(reserveLayout, L));
    const grassBlock = new THREE.InstancedBufferAttribute(new Float32Array(maxBlocks * 3), 3, false, BLOCK_CELLS_SQ);
    grassBlock.setUsage(THREE.DynamicDrawUsage);
    const shell = makeFieldGeometry(currentBaseGeometry, grassBlock);
    const levelMat = L === 0 ? baseMaterial : grassMaterial(source, { field: true, shared: sharedUniforms, ring: [level.inner, level.outer] });
    ownMaterial(levelMat);
    const tile = new THREE.InstancedMesh(shell, levelMat, 1);
    tile.count = 0;
    tile.receiveShadow = true;
    tile.castShadow = false;
    tile.raycast = () => {};
    tile.frustumCulled = false;
    tile.userData.noOcclusion = true;
    tile.userData.yardGrass = true;
    tile.userData.reflectionExclude = true;
    tile.userData.grassField = true;
    tile.userData.grassLevel = L;
    tile.userData.grassFootprint = { x0: box.x0, y0: groundRange.min - .04, z0: -box.y1, x1: box.x1, y1: groundRange.max - .04, z1: -box.y0 };
    tile.userData.grassSpread = 1;
    mesh.add(tile);
    levels.push(tile);
  };
  const minClumpLayout = fieldLayout({ box, density: lawnDensity(lawnLook), bladesPerClump: Math.min(blades, 3), tier, ...radii });
  for (let L = 0; L < layout.levels.length; L++) createLevel(L, minClumpLayout);

  const createJointMesh = (jointArr, sampleRaster) => {
    const count = jointArr.length / 16;
    if (count <= 0) return null;
    const jointMat = grassMaterial(source, { field: false, shared: sharedUniforms });
    const flags = new Float32Array(count * 3);
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity, z0 = Infinity, z1 = -Infinity;
    for (let j = 0; j < count; j++) {
      const x = jointArr[j * 16 + 12], y = jointArr[j * 16 + 13], z = jointArr[j * 16 + 14];
      flags[j * 3] = sampleLawn(sampleRaster, x, -z)[2];
      flags[j * 3 + 1] = grassSeed(x, z);
      flags[j * 3 + 2] = 0;
      if (x < x0) x0 = x; if (x > x1) x1 = x;
      if (y < y0) y0 = y; if (y > y1) y1 = y;
      if (z < z0) z0 = z; if (z > z1) z1 = z;
    }
    const jm = new THREE.InstancedMesh(currentBaseGeometry, jointMat, 0);
    useBladeGeometry(jm, currentBaseGeometry);
    jm.addEventListener('dispose', () => releaseBladeGeometry(jm));
    jm.instanceMatrix = new THREE.InstancedBufferAttribute(jointArr, 16);
    jm.count = count;
    jm.instanceColor = new THREE.InstancedBufferAttribute(flags, 3);
    jm.receiveShadow = true;
    jm.castShadow = false;
    jm.raycast = () => {};
    jm.frustumCulled = true;
    jm.userData.noOcclusion = true;
    jm.userData.yardGrass = true;
    jm.userData.reflectionExclude = true;
    jm.userData.weatherInstanceColor = true;
    jm.userData.grassJointMesh = true;
    jm.userData.grassFootprint = { x0, y0, z0, x1, y1, z1 };
    jm.userData.grassSpread = 1;
    return jm;
  };

  let jointMesh = createJointMesh(joints, raster);
  let jointCount = jointMesh ? jointMesh.count : 0;
  if (jointMesh) mesh.add(jointMesh);

  let tiles = jointMesh ? [...levels, jointMesh] : [...levels];
  fitGrassBounds(tiles, lookVector, species);

  // Conservative per-level horizontal culling expansion: pre-widen clump reach
  // under current species + look, scaled by the level's max widening (outer / near,
  // capped at FIELD_MAX_WIDEN), plus wind sway and full-cut lean. Reserve the
  // latter even without a job so painting never needs a bounds rebuild.
  let levelPads = new Float64Array(layout.levels.length);
  const updateLevelPads = (lv = sharedUniforms.grassLook.value) => {
    const reach = clumpHorizontalReach(currentBaseGeometry, lv);
    const windPad = windSwayBound(lv, sharedUniforms.grassWind.value);
    const cutPad = cutLeanBound(currentSpecies, Array.isArray(lv) ? lv[0] : lv.x);
    for (let L = 0; L < layout.levels.length; L++) {
      const widen = Math.min(FIELD_MAX_WIDEN, Math.max(1, layout.levels[L].outer / layout.near));
      levelPads[L] = reach * widen + windPad + cutPad;
    }
  };
  updateLevelPads(lookVector);

  // Pre-allocated scratch for zero-allocation per-frame updates.
  const cameraPosition = new THREE.Vector3();
  const invWorld = new THREE.Matrix4();
  const camLocal = new THREE.Vector3();
  const projScreen = new THREE.Matrix4();
  const frustum = new THREE.Frustum();
  const blockBox = new THREE.Box3();
  const camPlan = { x: (box.x0 + box.x1) * .5, y: (box.y0 + box.y1) * .5, lift: 0, liftMax: 0 };
  let blockScratch = new Int32Array(Math.max(1, ...levels.map(t => t.geometry.attributes.grassBlock.count)) * 2);
  let currentLevelPad = 0;
  const alwaysInView = () => true;
  const frustumInView = (x0, y0, x1, y1) => {
    const p = currentLevelPad;
    blockBox.min.set(x0 - p, groundRange.min - .04, -y1 - p);
    blockBox.max.set(x1 + p, groundRange.max - .04 + clumpHeight, -y0 + p);
    blockBox.applyMatrix4(mesh.matrixWorld);
    return frustum.intersectsBox(blockBox);
  };
  let lastUsedFrustum = false;

  const ensureBlockCapacity = () => {
    let maxCap = blockScratch.length >> 1;
    for (let L = 0; L < levels.length; L++) {
      const needed = ringMaxBlocks(layout, L);
      const attr = levels[L].geometry.attributes.grassBlock;
      if (needed > attr.count) {
        const nextAttr = new THREE.InstancedBufferAttribute(new Float32Array(needed * 3), 3, false, BLOCK_CELLS_SQ);
        nextAttr.setUsage(THREE.DynamicDrawUsage);
        levels[L].geometry.setAttribute('grassBlock', nextAttr);
      }
      const cap = levels[L].geometry.attributes.grassBlock.count;
      if (cap > maxCap) maxCap = cap;
    }
    if (maxCap * 2 > blockScratch.length) blockScratch = new Int32Array(maxCap * 2);
  };

  const fillBlocks = inView => {
    for (let L = 0; L < levels.length; L++) {
      const tile = levels[L];
      const stride = layout.levels[L].stride;
      currentLevelPad = levelPads[L];
      const attr = tile.geometry.attributes.grassBlock;
      const blocks = Math.min(levelBlocks(layout, L, camPlan, inView, blockScratch), attr.count);
      const arr = attr.array;
      for (let i = 0; i < blocks; i++) {
        const o = i * 3;
        arr[o] = blockScratch[i * 2];
        arr[o + 1] = blockScratch[i * 2 + 1];
        arr[o + 2] = stride;
      }
      if (blocks > 0) attr.needsUpdate = true;
      tile.count = blocks * BLOCK_CELLS_SQ;
    }
  };

  // Seed initial block counts at the lot centre so stats and counts are live before the first render.
  fillBlocks(alwaysInView);

  const applyRaster = (nextPlan, nextRaster, nextCover, nextHidden) => {
    currentPlan = nextPlan;
    currentRaster = nextRaster;
    currentCover = nextCover;
    currentCoverKey = nextCover?.key ?? null;
    currentHiddenPads = nextHidden;
    currentHiddenKey = nextHidden.join('\0');
    groundRange = rasterGroundRange(nextRaster);
    if (currentTexture && currentTexture.image.width === nextRaster.width && currentTexture.image.height === nextRaster.height) {
      currentTexture.image.data = nextRaster.data;
      currentTexture.needsUpdate = true;
    } else {
      const prev = currentTexture;
      currentTexture = lawnTexture(nextRaster);
      sharedUniforms.grassLawn.value = currentTexture;
      if (prev) prev.dispose();
    }
    sharedUniforms.grassLawnXform.value.set(...lawnTextureTransform(nextRaster));
    const nextPoly = nextPlan.site?.lot;
    if (nextPoly?.length >= 3) {
      const nextSalt = lawnSalt(nextPoly, currentLookSeed);
      if (nextSalt !== salt) {
        salt = nextSalt;
        sharedUniforms.grassSalt.value = salt;
      }
      const nextLot = prepared(nextPoly, SKIRT);
      if (nextLot.x0 !== box.x0 || nextLot.y0 !== box.y0 || nextLot.x1 !== box.x1 || nextLot.y1 !== box.y1) {
        box.x0 = nextLot.x0; box.y0 = nextLot.y0; box.x1 = nextLot.x1; box.y1 = nextLot.y1;
        layout = fieldLayout({ box, density: currentDensity, bladesPerClump: currentBlades, tier, ...radii });
        sharedUniforms.grassOrigin.value.set(layout.origin[0], layout.origin[1]);
        sharedUniforms.grassCell0.value = layout.cell0;
        ensureBlockCapacity();
        updateLevelPads();
        fillBlocks(lastUsedFrustum ? frustumInView : alwaysInView);
      }
    }
    for (const tile of levels) {
      tile.userData.grassFootprint = { x0: box.x0, y0: groundRange.min - .04, z0: -box.y1, x1: box.x1, y1: groundRange.max - .04, z1: -box.y0 };
    }
    fitGrassBounds(levels, sharedUniforms.grassLook.value, currentSpecies);
    mesh.userData.padIds = (nextPlan.site?.terraces || []).map(p => p.id).filter(Boolean);
    return nextRaster;
  };

  const reraster = (nextPlan = currentPlan, { cover: nextCover = currentCover, hiddenPads: nextHidden = currentHiddenPads, raster: precomputed = null, rasterHiddenPads = null, channels = null } = {}) => {
    const pads = [...new Set(nextHidden || [])].sort();
    let nextRaster = precomputed;
    if (nextRaster && rasterHiddenPads !== null) {
      const stagedKey = [...new Set(rasterHiddenPads || [])].sort().join('\0');
      if (stagedKey !== pads.join('\0')) {
        nextRaster = rasterLawn(nextPlan, {
          cover: nextCover, hiddenPads: pads, reachSpread: 1,
          previous: nextRaster,
        });
      }
    }
    if (!nextRaster) {
      nextRaster = rasterLawn(nextPlan, {
        cover: nextCover, hiddenPads: pads, reachSpread: 1,
        previous: currentRaster, channels,
      });
    }
    return applyRaster(nextPlan, nextRaster, nextCover, pads);
  };

  const setHiddenPads = (ids = []) => {
    const pads = [...new Set(ids || [])].sort();
    const nextKey = pads.join('\0');
    if (nextKey === currentHiddenKey) return;
    reraster(currentPlan, { cover: currentCover, hiddenPads: pads });
  };

  const setSkyCover = nextCover => {
    if (nextCover && typeof nextCover.open !== 'function') return;
    if (nextCover === currentCover || (nextCover?.key && nextCover.key === currentCoverKey)) return;
    reraster(currentPlan, { cover: nextCover, hiddenPads: currentHiddenPads, channels: ['b'] });
  };

  const buildJointMesh = (nextPlan = currentPlan, sampleRaster = currentRaster) => {
    const hasPaverJoints = (nextPlan.site?.hardscape || []).some(h => h.kind === 'path' && paverSettings(h)?.joint === 'grass');
    const nextJoints = hasPaverJoints ? jointClumps(nextPlan, 1, TIERS[tier].lawnBlades, grassCovers(nextPlan), currentSpecies) : new Float32Array();
    return createJointMesh(nextJoints, sampleRaster);
  };

  const replaceJointMesh = nextJointMesh => {
    if (jointMesh === nextJointMesh) return;
    if (jointMesh) {
      const retired = jointMesh;
      mesh.remove(retired);
      retired.userData.disposed = true;
      retired.dispose();
    }
    jointMesh = nextJointMesh || null;
    jointCount = jointMesh ? jointMesh.count : 0;
    if (jointMesh) {
      mesh.add(jointMesh);
      fitGrassBounds([jointMesh], sharedUniforms.grassLook.value, currentSpecies);
    }
    tiles = jointMesh ? [...levels, jointMesh] : [...levels];
    result.tiles = tiles;
    result.jointMesh = jointMesh;
    result.jointInstances = jointCount;
    result.draws = tiles.length + (fringeExtra ? 1 : 0);
  };

  mesh.userData.padIds = (plan.site?.terraces || []).map(p => p.id).filter(Boolean);
  mesh.userData.setHiddenPads = setHiddenPads;
  mesh.userData.setSkyCover = setSkyCover;
  mesh.userData.reraster = reraster;
  mesh.userData.applyLawnLook = (nextLook, nextSpecies, nextBlades, nextLookVector) => {
    const nextDensity = lawnDensity(nextLook);
    const nextRadii = lawnRadii(nextLook, tier);
    const radiiChanged = nextRadii.near !== radii.near || nextRadii.far !== radii.far;
    currentLookSeed = nextLook.seed;
    const nextSalt = lawnSalt(currentPlan.site?.lot, nextLook.seed);
    clumpHeight = clumpTopHeight(nextSpecies, nextLookVector);
    if (nextSalt !== salt) {
      salt = nextSalt;
      sharedUniforms.grassSalt.value = salt;
    }
    const geometryChanged = nextSpecies !== currentSpecies || nextBlades !== currentBlades;
    if (geometryChanged) {
      currentSpecies = nextSpecies;
      currentBlades = nextBlades;
      currentBaseGeometry = bladeGeometry(nextSpecies, nextBlades);
      for (const tile of levels) swapFieldBaseGeometry(tile, currentBaseGeometry);
    }
    updateLevelPads(nextLookVector);
    if (geometryChanged || nextDensity !== currentDensity || radiiChanged) {
      currentDensity = nextDensity;
      radii = nextRadii;
      layout = fieldLayout({ box, density: currentDensity, bladesPerClump: currentBlades, tier, ...radii });
      sharedUniforms.grassCell0.value = layout.cell0;
      sharedUniforms.grassNear.value = layout.near;
      sharedUniforms.grassFar.value = layout.far;
      while (levels.length > layout.levels.length) {
        const retired = levels.pop();
        mesh.remove(retired);
        retired.dispose(); retired.geometry.dispose(); retired.material.dispose();
      }
      while (levels.length < layout.levels.length) createLevel(levels.length);
      for (const [L, tile] of levels.entries()) {
        const ring = layout.levels[L];
        tile.material.userData.grassUniforms.grassRing.value.set(ring.inner, ring.outer);
      }
      tiles = jointMesh ? [...levels, jointMesh] : [...levels];
      result.tiles = tiles;
      result.draws = tiles.length + (fringeExtra ? 1 : 0);
      if (levelPads.length !== levels.length) levelPads = new Float64Array(levels.length);
      fitGrassBounds(levels, nextLookVector, nextSpecies);
      ensureBlockCapacity();
      updateLevelPads(nextLookVector);
      fillBlocks(lastUsedFrustum ? frustumInView : alwaysInView);
    }
  };

  const result = {
    tier, growsGrass: true, jointInstances: jointCount, draws: tiles.length, regions: 1,
    animated: true, limited: false, mesh, tiles, levels, jointMesh, spread: 1,
    get instances() {
      let total = fringeExtra;
      for (let i = 0; i < tiles.length; i++) total += tiles[i].count;
      return total;
    },
    set instances(v) {
      let tileTotal = 0;
      for (let i = 0; i < tiles.length; i++) tileTotal += tiles[i].count;
      fringeExtra = Math.max(0, v - tileTotal);
    },
    setFringe(count) {
      fringeExtra = Math.max(0, count);
      result.draws = tiles.length + (fringeExtra ? 1 : 0);
    },
    get bladesPerClump() { return this.tiles[0]?.geometry?.userData?.grassGeometry?.blades ?? currentBlades; },
    get trianglesPerClump() { return this.tiles[0]?.geometry?.userData?.grassGeometry?.triangles ?? clumpTriangles(currentSpecies, currentBlades); },
    get layout() { return layout; },
    get raster() { return currentRaster; },
    get salt() { return salt; },
    get groundRange() { return groundRange; },
    get clumpHeight() { return clumpHeight; },
    get hiddenPads() { return currentHiddenPads.slice(); },
    blockPad(level) { return levelPads[level] || 0; },
    placedClumps() {
      let total = jointCount;
      for (let L = 0; L < layout.levels.length; L++) {
        total += levelBlocks(layout, L, camPlan, alwaysInView, blockScratch) * BLOCK_CELLS_SQ;
      }
      return total;
    },
    update(seconds, weather, bearing, camera) {
      sharedUniforms.grassTime.value = seconds;
      if (weather) {
        const w = windVector(weather, bearing, { grass: true });
        sharedUniforms.grassWind.value.set(w[0], w[1]);
        if (w[0] * w[0] + w[1] * w[1] > 1) updateLevelPads();
      }
      if (camera) {
        camera.getWorldPosition(cameraPosition);
        mesh.updateWorldMatrix(true, true);
        invWorld.copy(mesh.matrixWorld).invert();
        camLocal.copy(cameraPosition).applyMatrix4(invWorld);
        camPlan.x = camLocal.x;
        camPlan.y = -camLocal.z;
        // Roots sit .04 ft below sampled ground, in the same local frame.
        const lo = groundRange.min - .04, hi = groundRange.max - .04, y = camLocal.y;
        camPlan.lift = Math.max(0, y - hi, lo - y);
        camPlan.liftMax = Math.max(Math.abs(y - lo), Math.abs(y - hi));
        if (camera.projectionMatrix && camera.matrixWorldInverse) {
          if (typeof camera.updateMatrixWorld === 'function') camera.updateMatrixWorld();
          projScreen.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse);
          frustum.setFromProjectionMatrix(projScreen);
          lastUsedFrustum = true;
          fillBlocks(frustumInView);
        } else {
          lastUsedFrustum = false;
          fillBlocks(alwaysInView);
        }
      }
    },
    reraster,
    setHiddenPads,
    setSkyCover,
    buildJointMesh,
    replaceJointMesh,
  };
  return result;
}

export function buildGrass(plan, kit, tier, source, fringeCount = 0, { cover = null, hiddenPads = [], raster = null } = {}) {
  const lawnLook = resolvedLook('lawn', plan.site?.look?.lawn);
  const species = grassSpecies(lawnLook.type), blades = coverageBlades(species, widthGain(species, lawnWidthMm(lawnLook)));
  const triangles = clumpTriangles(species, blades);
  const growsGrass = grassLawn(kit), polygon = plan.site?.lot;
  if (!lawnRadii(lawnLook, tier) || !TIERS[tier]?.lawnBlades || !growsGrass || !polygon?.length) {
    return createEmptyGrassResult(tier, growsGrass, blades, triangles);
  }
  const builtRaster = raster || rasterLawn(plan, { cover, hiddenPads, reachSpread: 1 });
  const hasPaverJoints = (plan.site?.hardscape || []).some(h => h.kind === 'path' && paverSettings(h)?.joint === 'grass');
  const joints = hasPaverJoints ? jointClumps(plan, 1, TIERS[tier].lawnBlades, grassCovers(plan), species) : new Float32Array();
  return buildGrassFieldHost(plan, kit, tier, source, builtRaster, joints, { cover, hiddenPads });
}

export async function buildGrassAsync(plan, kit, tier, source, fringeCount = 0, { budgetMs = 16, cover = null, hiddenPads = [], raster = null } = {}) {
  const yieldSlice = () => new Promise(resolve => setTimeout(resolve, 0));
  let sliceStart = performance.now();
  const lawnLook = resolvedLook('lawn', plan.site?.look?.lawn);
  const species = grassSpecies(lawnLook.type), blades = coverageBlades(species, widthGain(species, lawnWidthMm(lawnLook)));
  const triangles = clumpTriangles(species, blades);
  const growsGrass = grassLawn(kit), polygon = plan.site?.lot;
  if (!lawnRadii(lawnLook, tier) || !TIERS[tier]?.lawnBlades || !growsGrass || !polygon?.length) {
    return createEmptyGrassResult(tier, growsGrass, blades, triangles);
  }
  const builtRaster = raster || rasterLawn(plan, { cover, hiddenPads, reachSpread: 1 });
  if (performance.now() - sliceStart >= budgetMs) { await yieldSlice(); sliceStart = performance.now(); }
  const hasPaverJoints = (plan.site?.hardscape || []).some(h => h.kind === 'path' && paverSettings(h)?.joint === 'grass');
  const joints = hasPaverJoints ? jointClumps(plan, 1, TIERS[tier].lawnBlades, grassCovers(plan), species) : new Float32Array();
  if (performance.now() - sliceStart >= budgetMs) { await yieldSlice(); }
  return buildGrassFieldHost(plan, kit, tier, source, builtRaster, joints, { cover, hiddenPads });
}
