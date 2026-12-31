"""The cooked house format in Node, checked against the server's twin of it."""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from services import twin_cooked_format as cooked  # noqa: E402

SCRIPT = r"""
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import * as F from './static/twin/cooked/format.js';

import {unpackPack} from './tests/cooked_helpers.js';
const node = bytes => createHash('sha256').update(bytes).digest('hex');
for (const n of [0, 1, 3, 55, 56, 63, 64, 65, 119, 120, 1000, 70001]) {
    const bytes = Uint8Array.from({length: n}, (_, i) => i * 31 + 7);
    assert.equal(F.sha256(bytes), node(bytes), `sha256 of ${n} bytes`);
}

const BAKED = 'a'.repeat(32);
const camera = {position: [0, 5, 9], target: [0, 0, 0], up: [0, 1, 0], fov: 38, near: .1, far: 1000};
const matrix = [1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1];
function house(pack = F.createPacker()) {
    const position = new Float32Array([0,0,0, 1,0,0, 0,1,0, 1,1,0]);
    const one = new Uint16Array([0,1,2]), two = new Uint16Array([0,1,2, 2,1,3]);
    const scene = {
        version: 2,
        views: [{name: 'overview', camera, limits: {}}, {name: 'kitchen', camera, limits: {}}],
        geometries: [{attributes: {position: pack.array(position, {itemSize: 3}),
            weatherOpen: pack.array(new Uint8Array([255,0,1,2]), {normalized: true})}}],
        textures: [{source: {file: pack.file(new Uint8Array([9,8,7])), mime: 'image/png'}, width: 4, height: 4, depth: 1, params: {}},
            {source: pack.array(new Uint8Array(12), {itemSize: 4}), width: 3, height: 1, depth: 1, params: {}}],
        materials: [{type: 'baked', params: {}, maps: {map: 0}, options: {kind: 'surface'}, bindings: ['haze']},
            {type: 'plant', params: {}, maps: {map: 1}, options: {}, bindings: []}],
        draws: [{name: 'wall', pass: 'color', geometry: 0, matrix, renderOrder: 0, layers: 1, instances: null,
                show: [{index: pack.array(two), material: 0}, {index: pack.array(one), material: 0}]},
            {name: 'shrub', pass: 'plant', geometry: 0, matrix, renderOrder: 0, layers: 1,
                instances: {matrix: pack.array(new Float32Array(32), {itemSize: 16})},
                show: [{index: pack.array(one), material: 1}, null]}],
        bindings: {haze: {amount: .2}}, light: {},
        report: [{draws: 2, triangles: 4, left: []}, {draws: 1, triangles: 1, left: [{name: 'robot', reason: 'moves', triangles: 12}]}],
    };
    return {pack, scene, position, two};
}
const made = house();
const {cook, files:stored} = await made.pack.finish(made.scene, {baked: BAKED, round: 7});
assert.equal(cook.files.length, stored.size);
for (const {id, bytes} of cook.files) { assert.equal(node(stored.get(id)), id); assert.equal(stored.get(id).length, bytes); }
const {files} = await unpackPack({cook, files:stored});
assert(cook.files.some(f=>f.gzip));assert.equal(cook.files.find(f=>f.id===made.scene.textures[0].source.file).gzip,false);
const scene = JSON.parse(new TextDecoder().decode(files.get(cook.scene)));
F.validateScene(scene, F.validateCook(JSON.parse(JSON.stringify(cook))));

// Arrays come back equal, as views into the loaded file, at an address their type allows.
const {position, weatherOpen} = scene.geometries[0].attributes;
assert.deepEqual(F.readArray(position, files), made.position);
assert.deepEqual(F.readArray(weatherOpen, files), new Uint8Array([255,0,1,2]));
assert.deepEqual(F.readArray(scene.draws[0].show[0].index, files), made.two);
assert.equal(F.readArray(position, files).buffer, files.get(position.file).buffer);
assert.deepEqual(scene.draws[0].show[1].index, scene.draws[1].show[0].index, 'a shared array is stored once');

// The same house gives the same key; any change gives another.
const again = house(); assert.equal((await again.pack.finish(again.scene, {baked: BAKED, round: 7})).cook.key, cook.key);
const moved = house(); moved.scene.draws[0].matrix = [...matrix]; moved.scene.draws[0].matrix[12] = 1;
assert.notEqual((await moved.pack.finish(moved.scene, {baked: BAKED, round: 7})).cook.key, cook.key);

// Arrays are copied when added, not when the cook is finished.
const early = F.createPacker(), live = new Float32Array([1,2,3]);
const kept = early.array(live, {itemSize: 3}); live.fill(5);
const rewritten = early.array(live, {itemSize: 3});
assert.notEqual(rewritten, kept, 'a rewritten buffer is another array');
assert.equal(early.array(new Float32Array([1,2,3]), {itemSize: 3}), kept, 'equal contents are stored once');
const h = house(early); const out = await unpackPack(await early.finish(h.scene, {baked: BAKED, round: 7}));
assert.deepEqual(F.readArray(kept, out.files), new Float32Array([1,2,3]));
assert.deepEqual(F.readArray(rewritten, out.files), new Float32Array([5,5,5]));

// Large scenes are split over files; nothing larger than one upload is accepted.
const small = F.createPacker({chunkBytes: 64, maxBytes: 4096}), s = house(small);
assert.ok((await small.finish(s.scene, {baked: BAKED, round: 7})).cook.files.length > cook.files.length);
assert.throws(() => F.createPacker({maxBytes: 8}).array(new Float32Array(3)), /larger than one upload/);
assert.throws(() => F.createPacker().array(new Float64Array(3)), /cannot store/);
assert.throws(() => F.createPacker().array(new Float32Array(4), {itemSize: 3}), /whole items/);

const broken = (change, message) => { const copy = structuredClone(scene); change(copy); assert.throws(() => F.validateScene(copy, cook), message); };
broken(s => { s.draws[0].geometry = 5; }, /points to nothing/);
broken(s => { s.materials[0].maps.map = 9; }, /points to nothing/);
broken(s => { s.materials[0].bindings = ['snow']; }, /missing values snow/);
broken(s => { s.geometries[0].attributes.position.length = 3000; }, /runs past its file/);
broken(s => { s.geometries[0].attributes.position.file = 'b'.repeat(64); }, /does not list/);
broken(s => { s.geometries[0].attributes.weatherOpen.length = 3; }, /different lengths/);
broken(s => { s.geometries[0].gpuTypes = {missing: 1013}; }, /invalid GPU types/);
broken(s => { s.geometries[0].gpuTypes = {position: 0}; }, /invalid GPU types/);
broken(s => { s.draws[0].show.pop(); }, /incomplete/);
broken(s => { s.draws[0].matrix[0] = null; }, /incomplete/);
broken(s => { s.draws[1].instances.matrix.itemSize = 8; }, /invalid copies/);
broken(s => { s.draws[1].instanceGpuTypes = {missing: 1013}; }, /invalid instance GPU types/);
broken(s => { s.report[0].triangles = 3; }, /report does not match/);
broken(s => { s.report[1].left[0].reason = ''; }, /report does not match/);
broken(s => { s.views[1].name = 'overview'; }, /own names/);
broken(s => { s.extra = 1; }, /version 2 cooked scene/);
for (const change of [c => { c.key = 'c'.repeat(32); }, c => { c.files.pop(); }, c => { c.files.push(c.files[0]); },
    c => { c.files[0].bytes = 0; }, c => { c.files[0].bytes = F.MAX_FILE_BYTES + 1; }, c => { c.round = -1; }, c => { c.note = 'x'; }]) {
    const copy = structuredClone(cook); change(copy); assert.throws(() => F.validateCook(copy));
}

// Completed light checks are strict; {} above remains valid during geometry writing.
const palette={up:[1,2,3],side:[.1,.2,.3],down:[0,0,0]};
const lit=structuredClone(scene);
lit.light={sum:{baked:BAKED,sky:[0,0,0],fill:{hemi:palette,env:palette},sun:{direction:null,rgb:[0,0,0]}},sun:null,reflections:null,lamps:[],sky:null,background:null,glow:{items:[],bulbs:[]},renderer:{toneMapping:4,exposure:1,outputColorSpace:'srgb',backgroundIntensity:1,environmentIntensity:1},time:null};
F.validateScene(lit,cook);
for(const change of [l=>delete l.sum,l=>l.sum.fill.hemi.up=[1,2],l=>l.sum.sun.rgb=[NaN,0,0],l=>l.renderer.exposure=-1,l=>l.renderer.extra=1,l=>l.time='bad',l=>l.lamps=[{id:'bad'}],l=>l.sun={},l=>l.reflections={}]){
 const bad=structuredClone(lit);change(bad.light);assert.throws(()=>F.validateScene(bad,cook),/light/);
}
const big = new Uint8Array(32 * 1024 ** 2), start = performance.now(); F.sha256(big);
console.error(`sha256: ${Math.round(32000 / (performance.now() - start))} MB/s`);
console.log(JSON.stringify(cook));
"""


def main():
    run = subprocess.run(['node', '--input-type=module', '-'], input=SCRIPT, cwd=ROOT,
                         capture_output=True, text=True, encoding='utf-8', timeout=120)
    if run.returncode:
        raise SystemExit(run.stdout + run.stderr)
    cook = json.loads(run.stdout.strip().splitlines()[-1])
    assert cooked.validate_cook(cook) == cook
    assert cooked.cook_key(cook) == cook['key']
    print(run.stderr.strip())
    print('PASS cooked house format')


if __name__ == '__main__':
    main()
