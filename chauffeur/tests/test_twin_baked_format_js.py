"""Run the baked light format in Node using the shared manifest examples."""
import subprocess

SCRIPT = r"""
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {BAKED_VERSION, TILE, packLayer, unpackLayer, tilePlace, tileSource, validateBaked}
    from './static/twin/baked/format.js';

assert.equal(BAKED_VERSION, 1);
assert.equal(TILE, 64);
const shape = {width: 128, height: 128, pages: 3};
const rgb = new Float32Array(shape.width * shape.height * shape.pages * 3);
const offset = (page, x, y) => ((page * shape.height + y) * shape.width + x) * 3;
rgb.set([4, 1, 0.065], offset(0, 65, 7));
rgb.set([0.000022, NaN, Infinity], offset(1, 35, 90));
rgb.set([0.39, -0.2, -Infinity], offset(2, 77, 78));
rgb[offset(0, 5, 90)] = 1e-12;
const packed = packLayer({...shape, rgb});
assert.deepEqual(packed.tiles, [1, 6, 11]);
assert.equal(packed.scale, 4);
assert.equal(packed.pixels.length, packed.columns * packed.rows * 64 * 64 * 3);
assert.deepEqual(tilePlace(6, shape), {page: 1, x: 0, y: 64});
assert.deepEqual(tilePlace(11, shape), {page: 2, x: 64, y: 64});
assert.deepEqual(tileSource(32, 32), {x: 0, y: 64});
assert.deepEqual(tileSource(34, 32), {x: 128, y: 64});
const decoded = unpackLayer({...shape, ...packed});
for (let i = 0; i < rgb.length; i++) {
    const expected = Number.isFinite(rgb[i]) ? Math.max(0, rgb[i]) : 0;
    assert.ok(Math.abs(Math.sqrt(decoded[i] / 4) - Math.sqrt(expected / 4)) <= 0.5 / 255 + 1e-7);
}
assert.ok(decoded[offset(1, 35, 90)] > 0);

rgb.fill(0);
rgb.set([NaN, Infinity, -1]);
const black = packLayer({...shape, rgb});
assert.equal(black.scale, 0);
assert.deepEqual(black.tiles, []);
assert.equal(black.pixels.length, 0);
assert.ok(unpackLayer({...shape, ...black}).every(value => value === 0));
for (const size of [{width: 63}, {height: 65}, {width: 0}]) {
    assert.throws(() => packLayer({...shape, ...size, rgb}));
    assert.throws(() => unpackLayer({...shape, ...size, ...packed}));
    assert.throws(() => tilePlace(0, {...shape, ...size}));
}

const detail = {width: 64 * 34, height: 128, pages: 1};
const lit = new Float32Array(detail.width * detail.height * 3);
for (let i = 0; i < 34; i++) lit[i * 64 * 3] = 1;
const wide = packLayer({...detail, rgb: lit});
assert.equal(wide.columns, 32);
assert.equal(wide.rows, 2);
assert.deepEqual(unpackLayer({...detail, ...wide}), lit);
const padding = (64 * 32 * 64 + 2 * 64) * 3;
assert.ok(wide.pixels.slice(padding, padding + 64 * 3).every(byte => byte === 0));

const examples = JSON.parse(readFileSync('tests/twin_baked_examples.json', 'utf8'));
for (const point of [{}, {pointRule:1}]) {
    for (const fill of [{}, {fillRule:1}]) {
        const value = {...structuredClone(examples.base), ...point, ...fill};
        assert.equal(validateBaked(value), value);
    }
    for (const fillRule of [0, 2, true, '1', null, 1.5])
        assert.throws(() => validateBaked({...structuredClone(examples.base), ...point, fillRule}));
    assert.throws(()=>validateBaked({...structuredClone(examples.base),...point,unknown:1}));
}
function example(change) {
    const result = structuredClone(examples.base);
    if ('layer' in change) Object.assign(result.layers[change.layer], change.set);
    else if ('model' in change) Object.assign(result.models[change.model], change.set);
    else Object.assign(result, change);
    if (change.repeatGlow) {
        const {field, count} = change.repeatGlow;
        const glow = result.layers[change.layer].glow;
        glow[field] = Array(count).fill(glow[field][0]);
    }
    if (change.reverse) result.models.reverse();
    return result;
}
for (const change of [{}, ...examples.good]) {
    const manifest = example(change);
    assert.equal(validateBaked(manifest), manifest);
}
for (const change of examples.bad) assert.throws(() => validateBaked(example(change)), undefined, JSON.stringify(change));
assert.throws(() => validateBaked(example({models: [], points: {bytes: 24, raw: 24}})),
    {message: 'Baked model points require at least one model.'});
"""


if __name__ == '__main__':
    subprocess.run(['node', '--input-type=module', '-'], input=SCRIPT, text=True, check=True)
    print('Baked layer format passed.')
