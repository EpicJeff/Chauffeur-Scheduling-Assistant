"""Exercise the baked light multipliers and sparse tile index in Node."""
import subprocess

SCRIPT = r"""
import assert from 'node:assert/strict';
import {sunWeights, mix, changedTiles, tileLayers} from './static/twin/baked/light_mix.js';

const suns = Array.from({length: 12}, (_, i) => {
    const angle = i * 2 * Math.PI / 12;
    return {id: `sun-${i}`, kind: 'sun', direction: [Math.cos(angle), 0, Math.sin(angle)], scale: 1, tiles: [i]};
});
let before;
for (let i = 0; i < 12000; i++) {
    const angle = i * 2 * Math.PI / 12000;
    const weights = new Map(sunWeights([Math.cos(angle), 0, Math.sin(angle)], suns).map(({id, weight}) => [id, weight]));
    assert.ok(Math.abs([...weights.values()].reduce((a, b) => a + b, 0) - 1) < 1e-10);
    if (before) for (const {id} of suns) assert.ok(Math.abs((before.get(id) ?? 0) - (weights.get(id) ?? 0)) < 0.02);
    before = weights;
}
assert.deepEqual(sunWeights(suns[4].direction, suns), [{id: 'sun-4', weight: 1}]);
assert.equal(sunWeights([0, 1, 0], suns.slice(0, 3)).length, 3);
assert.equal(sunWeights([0, 1, 0], [suns[0], {...suns[0], id: 'duplicate', direction: [1, 0, 0.00002]}, suns[1]]).length, 2);
assert.deepEqual(sunWeights([0, 0, 0], suns), []);
const manifest = {page: 256, pages: 1, vertexPages: 0, layers: [
    ...suns, {kind: 'lamp', id: 'lamp-a', lamp: 'switch', scale: 2, tiles: [0, 5]},
    {kind: 'lamp', id: 'lamp-b', lamp: 'switch', scale: 3, tiles: [5, 10]},
    {kind: 'lamp', id: 'off', lamp: 'off', scale: 1, tiles: [12]},
    {kind: 'sky', id: 'sky', scale: 0, tiles: []},
    {kind: 'detail', id: 'detail', scale: 1, tiles: [15]},
]};
const start = mix({lamps: new Map([['switch', [1, 0, 2]]]), sky: [1, 1, 1]}, manifest);
assert.deepEqual([...start], [['lamp-a', [2, 0, 4]], ['lamp-b', [3, 0, 6]]]);
assert.deepEqual(changedTiles(start, new Map([['lamp-a', [2.005, 0, 4]]]), manifest), Uint32Array.of(5, 10));
assert.deepEqual(changedTiles(start, new Map([['lamp-a', [2, 1e-8, 4]], ['lamp-b', [3, 0, 6]]]), manifest), Uint32Array.of(0, 5));
assert.deepEqual(tileLayers(manifest)[5].map(layer => layer.id), ['sun-5', 'lamp-a', 'lamp-b']);
assert.deepEqual(tileLayers(manifest)[15], []);

const withFill = {...manifest, layers: [...manifest.layers, {kind: 'fill', id: 'fill', scale: 2, tiles: [14]}]};
const hemi = {up: [1, 0, 0], side: [0, 1, 0], down: [0, 0, 1]};
const env = {up: [0, .5, 0], side: [.5, 0, 0], down: [.5, 0, 0]};
const fill = {hemi, env};
const daylight = mix({fill}, withFill);
assert.deepEqual(daylight.get('fill'), [2, 1, 0, 1, 2, 0, 1, 0, 2]);
assert.deepEqual(changedTiles(daylight, mix({fill: {hemi: {...hemi, down: [0, 0, 1.004]}, env}}, withFill), withFill),
    Uint32Array.of());
assert.deepEqual(changedTiles(daylight, mix({fill: {hemi: {...hemi, down: [0, 0, 1.006]}, env}}, withFill), withFill),
    Uint32Array.of(14));
assert.deepEqual(changedTiles(daylight, mix({fill: null}, withFill), withFill), Uint32Array.of(14));
assert.deepEqual([...mix({fill}, manifest)], []);
const withEnv = {...withFill, layers: [...withFill.layers, {kind: 'fill-env', id: 'fill-env', scale: 1, tiles: [15]}]};
const split = mix({fill}, withEnv);
assert.deepEqual(split.get('fill'), [2, 0, 0, 0, 2, 0, 0, 0, 2]);
assert.deepEqual(split.get('fill-env'), [0, .5, 0, .5, 0, 0, .5, 0, 0]);
assert.deepEqual(changedTiles(split, mix({fill: {hemi, env: {...env, up: [0, 0, .5]}}}, withEnv), withEnv),
    Uint32Array.of(15));

const tiles = Array.from({length: 5000}, (_, i) => i);
const large = {page: 1024, pages: 20, vertexPages: 0, layers: suns.concat(
    Array.from({length: 30}, (_, i) => ({kind: 'lamp', id: `lamp-${i}`, tiles})),
).map(layer => ({...layer, tiles}))};
// Best of five: a single run also measures whatever else the machine is doing.
let index, ms = Infinity;
for (let i = 0; i < 5; i++) {
    const t0 = performance.now();
    index = tileLayers(large);
    ms = Math.min(ms, performance.now() - t0);
}
assert.equal(index[4999].length, 42);
assert.ok(ms < 20, `Building the tile index took ${ms.toFixed(1)} ms`);
console.log(`42 x 5,000 tile index: ${ms.toFixed(1)} ms`);
"""

if __name__ == '__main__':
    subprocess.run(['node', '--input-type=module', '-'], input=SCRIPT, text=True, check=True, timeout=55)
