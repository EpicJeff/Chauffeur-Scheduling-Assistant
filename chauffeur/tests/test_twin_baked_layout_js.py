"""Exercise the Baked layout with the invented demo house and oversized floors."""
import os
from base64 import b64encode
from pathlib import Path
import sys

from twin_editor_dom import run_node

ROOT = Path(__file__).resolve().parents[1]
PREFIX = r"""
import assert from 'node:assert/strict';
import {registerHooks} from 'node:module';
import {pathToFileURL} from 'node:url';
import {readFileSync} from 'node:fs';
const input = JSON.parse(readFileSync(process.argv[2]));
const file = path => pathToFileURL(input.root + '/' + path).href;
registerHooks({
    resolve(spec, ctx, next) {
        if (spec === 'three') return {url: file('static/vendor/three-r187/three.module.js'), shortCircuit: true};
        if (spec.startsWith('three/addons/')) return {url: file('static/vendor/three-r187/addons/' + spec.slice(13)), shortCircuit: true};
        return next(spec, ctx);
    },
    load(url, ctx, next) {
        return url.startsWith('file:') && url.endsWith('.js')
            ? {...next(url, {...ctx, format: 'module'}), format: 'module'} : next(url, ctx);
    }
});
globalThis.window = {location: new URL('http://localhost/')};
const THREE = await import('three');
const baked = name => import(file('static/twin/baked/' + name + '.js'));
"""


def run(script, payload=None):
    code, output = run_node(PREFIX + script, {'root': ROOT.as_posix(), **(payload or {})}, timeout=55)
    print(output, end='')
    assert code == 0


SCRIPT = r"""
const {readPoints} = await baked('point_reader');
const {buildTwin} = await import(file('static/twin/twin_generator.js'));
const {buildAtlas} = await import(file('static/twin/bake/atlas.js'));
const {BAKED_ROOM, bakedAtlas, layoutReport} = await baked('layout');
const {modelCopies, placePoints} = await baked('model_points');
const {exportScene} = await baked('scene_export');
const {packPoints} = await baked('point_map');
assert.deepEqual(BAKED_ROOM, {density: 4, page: 1024, gutter: 2});
const demo = buildTwin(input.plan, input.kit, 'low');
await demo.ready;
const shadow = demo.root.clone(true);
shadow.traverse(node => { if (node.geometry) node.geometry = node.geometry.clone(); });
const shadowAtlas = buildAtlas(shadow, input.plan);
const attrs = ['uv3', 'lmRoom', 'lmLightPage'];
const saved = new Map();
shadow.traverse(node => {
    if (node.geometry?.attributes.uv3) saved.set(node, attrs.map(attr => node.geometry.attributes[attr]));
});
assert.ok(saved.size);
const atlas = bakedAtlas(demo.root, input.plan);
const report = layoutReport(atlas);
assert.notEqual(atlas.key, shadowAtlas.key);
assert.deepEqual(report, layoutReport(bakedAtlas(demo.root, input.plan)));
assert.ok(report.charts > 0 && report.fill > 0 && report.fill <= 1);
assert.equal(report.thin, 0);
for (const [mesh, previous] of saved) {
    attrs.forEach((attr, i) => assert.equal(mesh.geometry.attributes[attr], previous[i]));
}
assert.equal(buildAtlas(shadow, input.plan).key, shadowAtlas.key);
console.log('Demo layout', JSON.stringify(report));
// Mount the demo's invented furniture bytes locally without a server.
const {GLTFLoader} = await import('three/addons/loaders/GLTFLoader.js');
const furnished = structuredClone(input.plan);
const living = furnished.buildings[0];
living.items ||= [];
const seats = [[13, 18.2], [13, 12.6], [6.8, 11.4], [7, 17.5]];
for (const [i, [asset, bytes]] of Object.entries(input.furniture).entries()) {
    const {scene} = await new GLTFLoader().parseAsync(Uint8Array.from(Buffer.from(bytes, 'base64')).buffer, '');
    scene.userData = {kind: 'item', buildingId: living.id, pieceId: asset};
    scene.scale.setScalar(1 / .3048);
    scene.position.set(seats[i][0], .02, -seats[i][1]);
    living.items.push({id: asset, asset, host: {floor: 'rm1', u: seats[i][0] / 36, v: seats[i][1] / 22}});
    scene.traverse(node => { if (node.geometry) node.geometry.userData.bakeExcluded = true; });
    demo.root.add(scene);
}
const copies = await modelCopies(demo.root, furnished);
assert.equal(copies.filter(copy => copy.id.startsWith('item:')).length, 4);
assert.ok(copies.some(copy => copy.id.startsWith('opening:')));
const points = placePoints(copies, {page: 1024, pages: report.pages});
console.log('Demo models', JSON.stringify({points: points.total,
    addedTriangles: copies.reduce((sum, copy) => sum + copy.addedTriangles, 0)}));
const demoExport = await exportScene({root: demo.root, atlas, copies, points, lamps: [], plan: furnished});
assert.ok(demoExport.scene.groups[0].count > 0);
assert.ok(demoExport.buffers.uv.every(Number.isFinite));
assert.equal((await readPoints(demoExport.pointFile, demoExport.scene.points.raw)).size, copies.length);
console.log('Demo points file', JSON.stringify({raw: packPoints(copies, points).byteLength,
    compressed: demoExport.pointFile.byteLength}));
console.log('Demo export triangles', JSON.stringify(demoExport.scene.groups));

function floor(buildingId) {
    const root = new THREE.Group();
    root.scale.setScalar(.3048);
    const geometry = new THREE.PlaneGeometry(300, 4);
    geometry.rotateX(-Math.PI / 2).translate(150, 0, -2);
    const mesh = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial());
    mesh.userData = {merged: true, buildingId, levelId: 'L1', part: 'floor'};
    root.add(mesh);
    return root;
}
const outdoor = bakedAtlas(floor(), {buildings: []});
assert.ok(outdoor.room.charts.length > 0);
assert.ok(outdoor.room.charts.every(chart => chart.rect.w <= 1024 && chart.rect.h <= 1024));
console.log('Oversized outdoor floor', JSON.stringify(outdoor.room.charts.map(({density, rect}) => [density, rect.w, rect.h])));
const plan = {buildings: [{id: 'hall', levels: [{id: 'L1', elevation: 0, ceiling: 8}],
    rooms: [{id: 'hall-floor', level: 'L1', polygon: [[0, 0], [300, 0], [300, 4], [0, 4]]}]}]};
assert.throws(() => bakedAtlas(floor('hall'), plan), /exceeds.*page/i);
console.log('Oversized floor: outdoor fits; 300 ft indoor hall exceeds a page.');
"""

if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
    os.environ.pop('HA_BASE_URL', None)
    from tools.demo_seed import demo_furniture_glbs, demo_plan
    from services.twin_library import kit

    furniture = {key: b64encode(data).decode('ascii') for key, (_, _, data) in demo_furniture_glbs().items()}
    run(SCRIPT, {'plan': demo_plan(), 'kit': {**kit('modern_farmhouse'), 'manifest': {}}, 'furniture': furniture})
