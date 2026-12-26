import {TILE, isFillKind} from './format.js';

const ZERO = [0, 0, 0];
const cosine = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const duplicateCosine = Math.cos(1e-4);

function unit(direction) {
    if (!direction) return null;
    const values = Array.isArray(direction) || ArrayBuffer.isView(direction)
        ? direction : [direction.x, direction.y, direction.z];
    const length = Math.hypot(values[0], values[1], values[2]);
    return length > 0 && Number.isFinite(length) ? Array.from(values, v => v / length) : null;
}

export function sunWeights(direction, layers) {
    const point = unit(direction);
    if (!point) return [];
    const distinct = [];
    for (const {id, direction} of layers) {
        const at = unit(direction);
        if (!at || distinct.some(layer => cosine(at, layer.at) >= duplicateCosine)) continue;
        const cross = Math.hypot(point[1] * at[2] - point[2] * at[1],
            point[2] * at[0] - point[0] * at[2], point[0] * at[1] - point[1] * at[0]);
        const distance = Math.atan2(cross, cosine(point, at));
        if (distance <= 1e-12) return [{id, weight: 1}];
        distinct.push({id, at, distance});
    }
    if (!distinct.length) return [];
    distinct.sort((a, b) => a.distance - b.distance);
    const radius = distinct[3]?.distance;
    const nearest = distinct.slice(0, 3);
    // Scale all raw weights by the same factor to avoid overflow close to a sample.
    const closest = nearest[0].distance;
    const weights = nearest.map(({distance}) => (closest / distance
        * (radius === undefined ? 1 : (radius - distance) / radius)) ** 2);
    const total = weights.reduce((sum, weight) => sum + weight, 0);
    return nearest.map(({id}, i) => ({id, weight: total > 0 ? weights[i] / total : 1 / nearest.length}));
}

export function mix({lamps, sky, sun, fill}, {layers}) {
    const result = new Map();
    const weights = sun?.rgb?.some(value => value > 0)
        ? new Map(sunWeights(sun.direction, layers.filter(layer => layer.kind === 'sun'))
            .map(({id, weight}) => [id, weight]))
        : new Map();
    const hasEnvLayer = layers.some(layer => layer.kind === 'fill-env');
    for (const {id, lamp, kind, scale} of layers) {
        if (!scale) continue;
        const color = kind === 'lamp' ? (lamps instanceof Map ? lamps.get(lamp) : lamps?.[lamp])
            : kind === 'sky' ? sky : isFillKind(kind) && fill ? fillColors(fill, kind, hasEnvLayer)
            : kind === 'sun' && weights.has(id) ? sun.rgb : null;
        if (!color) continue;
        const factor = kind === 'sun' ? scale * weights.get(id) : scale;
        const multiplier = Array.from(color, value => value * factor);
        if (multiplier.some(value => value !== 0)) result.set(id, multiplier);
    }
    return result;
}

function fillColors({hemi, env}, kind, hasEnvLayer) {
    if (kind === 'fill-env') return [...env.up, ...env.side, ...env.down];
    const colors = [...hemi.up, ...hemi.side, ...hemi.down];
    if (hasEnvLayer) return colors;
    // Old bakes apply both palettes through their single set of weights.
    const environment = [...env.up, ...env.side, ...env.down];
    return colors.map((value, i) => value + environment[i]);
}

export function multiplierChanged(before = ZERO, after = ZERO, threshold = 0.005) {
    if (before === after) return false;
    const length = Math.max(before.length, after.length);
    for (let c = 0; c < length; c++) {
        const a = before[c] ?? 0, b = after[c] ?? 0;
        if (a !== b && (a === 0 || b === 0 || Math.abs(a - b) > Math.max(Math.abs(a), Math.abs(b)) * threshold)) {
            return true;
        }
    }
    return false;
}

export function changedTiles(before, after, {layers}) {
    const dirty = new Set();
    for (const {id, kind, tiles} of layers) {
        if (kind === 'detail' || !multiplierChanged(before.get(id), after.get(id))) continue;
        for (const tile of tiles) dirty.add(tile);
    }
    return Uint32Array.from(dirty).sort();
}

export function tileLayers({page, pages, vertexPages = 0, layers}) {
    const count = (page / TILE) ** 2 * (pages + vertexPages);
    const lit = layers.filter(layer => layer.kind !== 'detail' && layer.scale !== 0);
    const sizes = new Uint32Array(count);
    for (const {tiles} of lit) for (let i = 0; i < tiles.length; i++) sizes[tiles[i]]++;
    const index = new Array(count);
    for (let tile = 0; tile < count; tile++) index[tile] = new Array(sizes[tile]);
    sizes.fill(0);
    for (const layer of lit) {
        const {tiles} = layer;
        for (let i = 0; i < tiles.length; i++) {
            const tile = tiles[i];
            index[tile][sizes[tile]++] = layer;
        }
    }
    return index;
}
