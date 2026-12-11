import { suggestKind } from './objects.js';

// The kind and size check for a model found online. Pure, shared by the
// editor's Online tab and the Library page. Words beat categories, categories
// beat the search, and size (`suggestKind`) is the last resort.
const FT = .3048, IN = .0254;

// First match wins, so the more specific words come first.
const WORDS = [
  ['mower', /\b(lawn ?mower|robot ?mower|mower)\b/],
  ['door', /\b(doors?|doorway|french ?doors?|barn ?doors?|front ?doors?)\b/],
  ['window', /\b(windows?|casement|skylight|sash)\b/],
  ['lamp', /\b(lamps?|lights?|sconces?|chandeliers?|pendants?|lanterns?|lighting)\b/],
  ['plant', /\b(plants?|trees?|shrubs?|bush(es)?|flowers?|pot ?plants?|houseplants?|fern|succulent)\b/],
  ['car', /\b(cars?|vehicles?|trucks?|suv|sedan|pickup)\b/],
];

// Sketchfab category slugs and Poly Haven category names (any level of the path).
const CATEGORIES = {
  'furniture-home': 'furniture', furniture: 'furniture', seating: 'furniture', tables: 'furniture',
  plants: 'plant', nature: 'plant', 'nature-plants': 'plant',
  decorative: 'decor', decor: 'decor', props: 'decor',
  'cars-vehicles': 'car', vehicles: 'car',
};

// Quick chips in the panel: their word steers the kind when nothing else does.
export const CHIPS = { Doors: 'door', Windows: 'window', Furniture: 'furniture', Lamps: 'lamp', Plants: 'plant' };

function words(value) {
  return String(value ?? '').toLowerCase().replace(/[_\-./]+/g, ' ');
}

function byWords(text) {
  for (const [kind, pattern] of WORDS) if (pattern.test(text)) return kind;
  return null;
}

/**
 * The kind for an online model and why.
 * @param {{query?: string, chip?: string, name?: string, tags?: string[], categories?: string[], size?: number[]}} found
 *   `size` is width, height, depth in metres once the model has loaded.
 * @returns {{kind: string, from: 'name'|'tags'|'category'|'search'|'size'}}
 */
export function onlineKind({ query = '', chip = null, name = '', tags = [], categories = [], size = null } = {}) {
  let kind = byWords(words(name));
  if (kind) return { kind, from: 'name' };
  kind = byWords(tags.map(words).join(' '));
  if (kind) return { kind, from: 'tags' };
  for (const category of categories)
    for (const part of words(category).split(' ').concat(String(category).toLowerCase()))
      if (CATEGORIES[part]) return { kind: CATEGORIES[part], from: 'category' };
  kind = (chip && CHIPS[chip]) || byWords(words(query));
  if (kind) return { kind, from: 'search' };
  if (size) return { kind: suggestKind(size), from: 'size' };
  return { kind: 'furniture', from: 'size' };
}

// Plausible heights in metres per kind; kinds not listed are not checked.
const HEIGHTS = {
  door: [5 * FT, 9 * FT],
  window: [1 * FT, 9 * FT],
  furniture: [1 * IN, 15 * FT],
  decor: [.25 * IN, 15 * FT],
  lamp: [1 * IN, 10 * FT],
  plant: [1 * IN, 60 * FT],
  car: [3 * FT, 12 * FT],
};
const DOOR_HEIGHT = 80 * IN;

/**
 * A one-tap size fix when an online model's height is implausible for its kind.
 * @param {string} kind
 * @param {number[]} size width, height, depth in metres
 * @returns {null | {height: number, fixes: {label: string, scale: number}[]}}
 *   `null` when the size is plausible. Otherwise the fixes whose result is
 *   plausible, in order: a door's standard height, centimetres, inches, millimetres.
 */
export function sizeCheck(kind, size) {
  const range = HEIGHTS[kind], height = size?.[1];
  if (!range || !(height > 0)) return null;
  const fits = h => h >= range[0] && h <= range[1];
  if (fits(height)) return null;
  const fixes = [];
  if (kind === 'door') fixes.push({ label: 'Scale to 6 ft 8 in', scale: DOOR_HEIGHT / height });
  for (const [label, scale] of [['Model is in centimetres', .01], ['Model is in inches', IN], ['Model is in millimetres', .001]])
    if (fits(height * scale)) fixes.push({ label, scale });
  return { height, fixes };
}
