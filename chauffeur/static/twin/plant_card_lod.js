import { TIERS } from './twin_tiers.js';

const FT = .3048;
const DEFAULT_FOV = 38;
const MIN_DISTANCE = 120 * FT;
const MIN_FRAME_HEIGHT = 2 * MIN_DISTANCE * Math.tan(DEFAULT_FOV * Math.PI / 360);
const HYSTERESIS = .1;
export const plantCardDistance = (height, share, fov) => height / (2 * share * Math.tan(fov * Math.PI / 360));
export const handPlantHeight = p => Math.abs(p.height * (p.scale ?? 1) * (p.scale_axes?.[1] ?? 1));

export function addPlantCardLevels(lod, meshes, cards, heights, tier) {
  const height = Math.max(0, ...heights) * FT;
  const share = TIERS[tier].plantCardScreenHeight;
  const distanceFor = fov => Math.max(MIN_DISTANCE, plantCardDistance(height, share, fov));
  const frameHeight = Math.max(MIN_FRAME_HEIGHT, height / share);
  lod.addLevel(meshes, 0);
  lod.addLevel(cards, distanceFor(DEFAULT_FOV), HYSTERESIS);
  cards.visible = false;
  const update = lod.update;
  lod.update = function(camera) {
    if (camera.isOrthographicCamera) {
      const visibleHeight = (camera.top - camera.bottom) / camera.zoom;
      const limit = cards.visible ? frameHeight * (1 - HYSTERESIS) : frameHeight;
      this.levels[1].distance = visibleHeight >= limit ? 0 : Number.MAX_VALUE;
    } else {
      // Three divides world distance by camera.zoom, which already accounts for
      // zoom in the screen height. Use the live, unzoomed vertical FOV here.
      this.levels[1].distance = distanceFor(camera.fov ?? DEFAULT_FOV);
    }
    update.call(this, camera);
  };
}

export function handPlantLodGroups(plants) {
  const tallest = plants.reduce((height, entry) => Math.max(height, handPlantHeight(entry.p)), 0);
  const tall = [], short = [];
  let total = 0, saved = 0;
  for (const entry of plants) {
    const triangles = entry.meshes.reduce((n, {geometry}) =>
      n + (geometry.index?.count ?? geometry.attributes.position.count) / 3, 0);
    total += triangles;
    // Keep similarly sized plants batched. This gap also leaves a useful
    // distance interval where only the tall group needs full geometry.
    if (handPlantHeight(entry.p) <= tallest / 2) {
      short.push(entry);
      saved += Math.max(0, triangles - 4);
    } else tall.push(entry);
  }
  return tall.length && saved > total * .2 ? [tall, short] : [plants];
}
