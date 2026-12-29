"""Plain-Python round trip through the browser and server bake formats."""
from base64 import b64encode
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
import zlib

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from services import twin_baked, twin_store
from test_twin_baked_layout_js import PREFIX, run
from twin_editor_dom import run_node
from tools.bake_runner.baked.pack_layers import (
    BakeFolder, LUMA, boundary_batches, box_sum, clip_layer, copy_receivers, correct_surface,
    detail_ratio, with_copies, fill_gutter, pack_layer, receiver_copy_map, repair_points, rgb_png,
)


def pixels(path):
    data = path.read_bytes()
    twin_baked._check_png(data)
    width, height = struct.unpack_from('>II', data, 16)
    offset, chunks = 8, []
    while offset < len(data):
        size, kind = struct.unpack_from('>I4s', data, offset)
        if kind == b'IDAT':
            chunks.append(data[offset + 8:offset + 8 + size])
        offset += size + 12
    return np.frombuffer(zlib.decompress(b''.join(chunks)), np.uint8).reshape(height, width * 3 + 1)[:, 1:]


def test_fill_rule():
    with TemporaryDirectory() as directory:
        root = Path(directory)
        info = dict(fillRule=1, pointRule=1, page=64, pages=1, vertexPages=0,
                    layout='fixture', inputs='a' * 32, models=[], points=None)
        bake = BakeFolder(root, root / 'out', info)
        bake.add_empty('sky', 'sky')
        result = bake.finish()
        assert result['fillRule'] == 1
        assert len(result['key']) == 32
        assert result['key'] != BakeFolder(root, root / 'other', info).manifest['key']
        assert result['inputs'] == 'a' * 32
        assert twin_baked.validate_baked(result) == result
        for point in ({}, {'pointRule': 1}):
            for fill in ({}, {'fillRule': 1}):
                scene = {k: v for k, v in info.items() if k not in ('pointRule', 'fillRule')}
                scene.update(point, **fill)
                folder = BakeFolder(root, root / f'matrix-{len(point)}{len(fill)}', scene)
                folder.add_empty('sky', 'sky')
                packed = folder.finish()
                assert twin_baked.validate_baked(packed) == packed
                for invalid in ({'fillRule': 0}, {'fillRule': 2}, {'fillRule': True}, {'fillRule': None}, {'fillRule': '1'}, {'unknown': 1}):
                    try:
                        twin_baked.validate_baked({**packed, **invalid})
                    except ValueError:
                        pass
                    else:
                        raise AssertionError(invalid)


def test_folder():
    with TemporaryDirectory() as directory, patch.object(twin_store, 'DATA_DIR', directory):
        root = Path(directory)
        scene = root / 'scene'
        scene.mkdir()
        point_bytes = zlib.compress(b'BPT1' + bytes(20))
        (scene / 'points.bin').write_bytes(point_bytes)
        info = dict(pointRule=1, page=64, pages=1, vertexPages=1, layout='fixture', inputs='a' * 32,
                    models=[dict(id='model', first=0, count=1)], points=dict(bytes=len(point_bytes), raw=24))
        out = root / 'out'
        bake = BakeFolder(scene, out, info)
        rgb = np.zeros((2, 64, 64, 3), np.float32)
        rgb[0, 0, 0] = [1, .1, .3]
        rgb[0, 63, 0] = [.25, .5, .75]
        rgb[1, 0, 0] = [.005, .004, .003]
        bake.add('sky', 'sky', rgb)
        fill = np.zeros_like(rgb)
        fill[0, 0, :3] = np.eye(3, dtype=np.float32)
        fill[1, 0, 0] = [.1, .2, .3]
        bake.add('fill', 'fill', fill)
        env = np.zeros_like(fill)
        env[1, 0, 0] = [.3, 0, 0]
        bake.add('fill-env', 'fill-env', env)
        bake.add('sun-00', 'sun', np.zeros_like(rgb), direction=[0, 1, 0])
        assert not (out / 'baked.json').exists()
        manifest = bake.finish()
        assert manifest['pointRule'] == 1
        assert json.loads((out / 'baked.json').read_text()) == twin_baked.validate_baked(manifest)
        key = manifest['key']
        assert not (out / 'sun-00.png').exists()
        twin_baked.save_layer(key, 'sky', (out / 'sky.png').read_bytes())
        twin_baked.save_layer(key, 'fill', (out / 'fill.png').read_bytes())
        twin_baked.save_layer(key, 'fill-env', (out / 'fill-env.png').read_bytes())
        twin_baked.save_points(key, (out / 'points.bin').read_bytes())
        (out / 'bake-details.json').write_text('{"problems":[]}', encoding='utf-8')
        (twin_baked._root() / key / 'bake-details.json').write_bytes((out / 'bake-details.json').read_bytes())
        twin_baked.save_manifest(key, manifest)
        run(r"""
const {packLayer, unpackLayer, validateBaked} = await baked('format');
const manifest = validateBaked(input.manifest);
const {scale, tiles, columns} = manifest.layers[0];
const width = manifest.page, height = width, pages = manifest.pages + manifest.vertexPages;
const rgb = new Float32Array(width * height * pages * 3);
for (const [at, values] of input.samples) rgb.set(values, at);
const pixels = Uint8Array.from(Buffer.from(input.pixels, 'base64'));
const expected = packLayer({width, height, pages, rgb});
assert.deepEqual({scale, tiles, columns, pixels},
    {scale: expected.scale, tiles: expected.tiles, columns: expected.columns, pixels: expected.pixels});
const decoded = unpackLayer({width, height, pages, scale, tiles, columns, pixels});
assert(decoded.every((value, i) => Math.abs(Math.sqrt(value) - Math.sqrt(rgb[i])) <= 1 / 255));
const fill = manifest.layers[1];
assert.equal(fill.kind, 'fill');
assert.equal(fill.scale, 1);
assert.deepEqual(fill.tiles, [0, 1]);
const fillPixels = Uint8Array.from(Buffer.from(input.fillPixels, 'base64'));
const weights = unpackLayer({width, height, pages, ...fill, pixels: fillPixels});
assert.deepEqual([...weights.slice(0, 9)], [1, 0, 0, 0, 1, 0, 0, 0, 1]);
assert(Math.abs(weights[64 * 64 * 3 + 2] - .3) < .005);
const env = manifest.layers[2];
assert.equal(env.kind, 'fill-env');
assert.deepEqual(env.tiles, [1]);
const envPixels = Uint8Array.from(Buffer.from(input.envPixels, 'base64'));
const envWeights = unpackLayer({width, height, pages, ...env, pixels: envPixels});
assert(Math.abs(envWeights[64 * 64 * 3] - .3) < .005);
assert.throws(() => validateBaked({...input.manifest, layers: input.manifest.layers.map(layer =>
    layer.kind === 'fill-env' ? {...layer, id: 'other'} : layer)}), /identifier fill-env/);
""", {'manifest': manifest, 'samples': [[i, rgb.reshape(-1)[i:i+3].tolist()]
                                             for i in [0, 63 * 64 * 3, 64 * 64 * 3]],
      'pixels': b64encode(pixels(out / 'sky.png').tobytes()).decode(),
      'fillPixels': b64encode(pixels(out / 'fill.png').tobytes()).decode(),
      'envPixels': b64encode(pixels(out / 'fill-env.png').tobytes()).decode()})


def test_dim_lamp_tiles():
    with TemporaryDirectory() as directory, patch.object(twin_store, 'DATA_DIR', directory):
        root = Path(directory)
        points = zlib.compress(b'BPT1' + bytes(20))
        (root / 'points.bin').write_bytes(points)
        info = dict(page=64, pages=2, vertexPages=2, layout='fixture', inputs='a' * 32,
                    models=[dict(id='model', first=0, count=1)], points=dict(bytes=len(points), raw=24))
        out = root / 'out'
        bake = BakeFolder(root, out, info)
        rgb = np.zeros((4, 64, 64, 3), np.float64)
        rgb[:, 0, 0, 2] = [9.99e-5, .1, 9.99e-5, 1e-4]
        scale, tiles, columns, image = pack_layer(rgb, 5, dither=True)
        assert (scale, tiles, columns) == (.1, [0, 1, 2, 3], 4)
        bake.add('lamp-mixed', 'lamp', rgb, power=5, lamp='light.mixed')
        bake.add('lamp-dark', 'lamp', np.minimum(rgb, 9.99e-5), power=5, lamp='light.dark')

        for kind, layer, fields in [('sky', 'sky', {}), ('fill', 'fill', {}),
                                    ('fill-env', 'fill-env', {}), ('sun', 'sun-00', {'direction': [0, 1, 0]}),
                                    ('detail', 'detail', {})]:
            values = rgb if kind != 'detail' else np.tile(rgb[:2], (1, 2, 2, 1))
            baseline = pack_layer(values, dither=False)
            bake.add(layer, kind, values, **fields)
            assert (out / f'{layer}.png').read_bytes() == rgb_png(baseline[3])

        manifest = bake.finish()
        assert 'pointRule' not in manifest
        mixed, dark = manifest['layers'][:2]
        assert (mixed['scale'], mixed['tiles'], mixed['columns']) == (scale, [1, 3], 2)
        np.testing.assert_array_equal(pixels(out / 'lamp-mixed.png').reshape(64, 128, 3),
                                      np.concatenate([image[:, 64:128], image[:, 192:256]], axis=1))
        assert (dark['scale'], dark['tiles'], dark['columns'], dark['bytes']) == (0, [], 0, 0)
        assert not (out / 'lamp-dark.png').exists()
        key = manifest['key']
        for layer in manifest['layers']:
            if layer['bytes']:
                twin_baked.save_layer(key, layer['id'], (out / (layer['id'] + '.png')).read_bytes())
        twin_baked.save_points(key, points)
        twin_baked.save_manifest(key, manifest)
        run("""
const {validateBaked} = await baked('format');
const lamp = validateBaked(input.manifest).layers.find(layer => layer.id === 'lamp-dark');
assert.deepEqual([lamp.scale, lamp.tiles, lamp.columns, lamp.bytes], [0, [], 0, 0]);
""", {'manifest': twin_baked.current()})


def test_receiver_copy_hairline():
    charts = [dict(id=0, page=0, rect=[4, 4, 4, 4]), dict(id=1, page=1, rect=[20, 4, 4, 2])]
    # The first resolution sees a row at 4.5. At double size the nearby
    # centres land at 4.25 and 4.75, just outside the same geometry.
    source = np.array([[4, 4], [4, 6], [8, 4]]) / 64
    target = np.array([[20, 4.26], [20, 4.74], [24, 4.26]]) / 64
    rows = [[1, 0, target.ravel(), source.ravel(), .3]]
    for factor in (1, 2):
        size = 64 * factor
        coverage = np.zeros((2, size, size), bool)
        coverage[0, 4*factor:8*factor, 4*factor:8*factor] = True
        rgb = np.zeros((*coverage.shape, 3), np.float32)
        rgb[coverage] = [.1, .2, .3]
        covered, mapping = receiver_copy_map(rows, charts, coverage, factor, keep_env_shares=factor == 1)
        copy_receivers(rgb, mapping)
        if factor == 1:
            np.testing.assert_allclose(mapping[3], .3)
        assert covered[1].any()
        np.testing.assert_allclose(rgb[1][covered[1]], np.tile([.1, .2, .3], (covered[1].sum(), 1)))


def test_gutter_and_points():
    rgb = np.zeros((1, 8, 8, 3), np.float32)
    mask = np.zeros(rgb.shape[:-1], bool)
    rgb[0, 2, 1] = 1
    rgb[0, 2, 5] = 2
    mask[0, 2, [1, 5]] = True
    charts = [dict(page=0, rect=[0, 0, 4, 7]), dict(page=0, rect=[4, 0, 4, 7])]
    fill_gutter(rgb, mask, charts)
    assert np.all(rgb[0, 2, :4] == 1) and np.all(rgb[0, 2, 4:] == 2)
    assert not rgb[0, 5].any() and not rgb[0, 0, 3].any()
    light = np.repeat(np.array([[2], [0], [4], [.1], [.2]], np.float32), 3, axis=1)
    repair_points(light, np.array([[0, 1, 2], [1, 2, 0], [3, 4, 4]]),
                  np.array([False, True, False, True, True]))
    np.testing.assert_allclose(light[:, 0], [2, 3, 4, .1, .2])


def test_tight_rects():
    status, output = run_node(PREFIX + r"""
const {bakedAtlas} = await baked('layout');
const root = new THREE.Group();
for (const x of [8, 16]) {
    const geometry = new THREE.PlaneGeometry(4, 4).rotateX(-Math.PI / 2).translate(x, 0, -5);
    const mesh = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial());
    mesh.userData = {merged: true, part: 'floor'};
    root.add(mesh);
}
const {room} = bakedAtlas(root, {buildings: []});
const rows = room.charts.map(({page, rect: {x, y, w, h}}) => ({page, rect: [x, y, w, h]}));
console.log(JSON.stringify(rows.sort((a, b) => a.rect[1] - b.rect[1])));
""", {'root': ROOT.as_posix()})
    assert status == 0, output
    charts = json.loads(output)
    assert len(charts) == 2 and charts[0]['page'] == charts[1]['page'] == 0, charts
    if charts[0]['rect'][1] == charts[1]['rect'][1]:
        # Packed side by side. Turn the page so that the gap lies between rows.
        charts = sorted((dict(page=0, rect=[y, x, h, w]) for x, y, w, h in (row['rect'] for row in charts)),
                        key=lambda row: row['rect'][1])
    x, y, _, h = charts[0]['rect']
    other_x, below, *_ = charts[1]['rect']
    assert x == other_x and below - (y + h) == 2, charts
    for factor in (1, 2):
        rgb = np.zeros((1, 128, 128, 3), np.float32)
        mask = np.zeros(rgb.shape[:-1], bool)
        column = x * factor
        for row, value in [((y + h) * factor - 1, 1), (below * factor, 2)]:
            rgb[0, row, column] = value
            mask[0, row, column] = True
        fill_gutter(rgb, mask, charts, factor)
        assert rgb[0, (y + h) * factor, column, 0] == 1
        assert rgb[0, below * factor - 1, column, 0] == 2
        assert not rgb[0, below * factor + 3].any()

    # The left chart is closer, but may never fill a texel of the right chart.
    charts[1]['rect'][1] = y + h
    rgb.fill(0)
    mask.fill(False)
    rgb[0, y + h - 1, x] = 1
    mask[0, y + h - 1, x] = True
    fill_gutter(rgb, mask, charts)
    assert not rgb[0, y + h:, :].any()


def test_energy():
    rng = np.random.default_rng(814)
    smooth = np.ones((1, 64, 64, 3), np.float32)
    smooth[0, 16:48, 16:48] = 4
    mask = np.ones(smooth.shape[:-1], bool)
    rect = [dict(page=0, rect=[0, 0, 64, 64])]
    for noise in (.05, .10, .20, .40):
        raw = smooth * (1 + noise * rng.choice([-1, 1], size=mask.shape))[..., None]
        clean = smooth.copy()
        stats = correct_surface(clean, raw.astype(np.float32), mask, charts=rect)
        # Remove slow gain variation before measuring reinstated sample noise.
        patch = (clean / smooth)[0, 20:44, 20:44, 0]
        high_frequency = np.diff(patch, axis=0).std() / np.sqrt(2)
        assert high_frequency <= .01, (noise, high_frequency)
        assert abs(clean[0, 20:44, 20:44].mean() / 4 - 1) <= .03
        assert all(key in stats for key in ('residualBefore', 'gain', 'lowLimitShare',
                                            'highLimitShare', 'largestChartResidual'))

    packed = np.ones((1, 64, 64, 3), np.float32)
    packed_raw = packed.copy()
    packed_raw[:, :, :32] *= .8
    packed_raw[:, :, 32:] *= 1.4
    charts = [dict(page=0, rect=[0, 0, 32, 64]), dict(page=0, rect=[32, 0, 32, 64])]
    correct_surface(packed, packed_raw, mask, charts=charts)
    split = np.zeros((2, 64, 64, 3), np.float32)
    split_mask = np.zeros(split.shape[:-1], bool)
    split_mask[0, :, 32:] = split_mask[1, :, :32] = True
    split[split_mask] = 1
    split_raw = split.copy()
    split_raw[0, :, 32:] *= .8
    split_raw[1, :, :32] *= 1.4
    correct_surface(split, split_raw, split_mask,
                    charts=[dict(page=1, rect=[0, 0, 32, 64]), dict(page=0, rect=[32, 0, 32, 64])])
    np.testing.assert_allclose(packed[0, :, :32], split[0, :, 32:], atol=1e-6)
    np.testing.assert_allclose(packed[0, :, 32:], split[1, :, :32], atol=1e-6)
    np.testing.assert_allclose(packed[:, :, :32], .8, atol=.01)

    tiny = np.ones((1, 32, 32, 3), np.float32)
    covered = np.zeros(tiny.shape[:-1], bool)
    covered[0, :, :24] = covered[0, :4, 28:] = True
    tiny[~covered] = 0
    noisy = tiny.copy()
    noisy[0, :4, 28:] *= np.array([.7, 1.5, .7, 1.5])[None, :, None]
    correct_surface(tiny, noisy, covered,
                    charts=[dict(page=0, rect=[0, 0, 24, 32]), dict(page=0, rect=[28, 0, 4, 4])])
    np.testing.assert_allclose(tiny[0, :4, 28:], 1, atol=.01)


def test_small_chart_peak():
    # OIDN can leave a broad artificial hot spot on a tiny, evenly lit chart.
    # The layer mean alone cannot distinguish it from the right answer.
    yy, xx = np.indices((12, 12))
    bump = np.exp(-((yy - 6)**2 + (xx - 6)**2) / 8)
    uneven = np.broadcast_to((1 + .3 * (bump - bump.mean()))[None, ..., None], (1, 12, 12, 3)).copy()
    uniform = np.ones_like(uneven)
    stats = correct_surface(uneven, uniform, np.ones((1, 12, 12), bool),
                            charts=[dict(page=0, rect=[0, 0, 12, 12])])
    assert abs(stats['brightestCorrected'] / stats['brightestRaw'] - 1) <= .03
    np.testing.assert_allclose(uneven.mean(), 1, atol=1e-6)

    raw = uniform * (1 + .2 * np.random.default_rng(7).choice([-1, 1], size=uniform.shape[:-1]))[..., None]
    uneven[:] = (1 + .6 * bump)[None, ..., None]
    correct_surface(uneven, raw, np.ones(raw.shape[:-1], bool))
    assert uneven.max() < 1.12, uneven.max()


def test_small_chart_shadow_edge():
    raw = np.ones((1, 12, 24, 3), np.float32)
    raw[:, :, 6:12] = .001
    raw[:, :, 12:] = 0
    clean = raw * 1.1
    clean[:, :, 12:] = .03
    raw *= (1 + .05 * np.random.default_rng(7).choice([-1, 1], size=raw.shape[:-1]))[..., None]
    correct_surface(clean, raw, np.ones(raw.shape[:-1], bool),
                    charts=[dict(page=0, rect=[0, 0, 12, 12]), dict(page=0, rect=[12, 0, 12, 12])])
    np.testing.assert_allclose(clean[:, :, 6:12], .001, atol=.00005)
    assert not clean[:, :, 12:].any()


def test_chart_isolation():
    clean = np.zeros((1, 64, 144, 3), np.float32)
    raw = clean.copy()
    mask = np.zeros(clean.shape[:-1], bool)
    charts = []
    for i, level in enumerate((1., .3, .1)):
        x = 48 * i
        charts.append(dict(page=0, rect=[x, 0, 48, 32]))
        clean[0, :32, x:x+48] = raw[0, :32, x:x+48] = level
        mask[0, :32, x:x+48] = True
    for i in range(60):
        x, y = 4 * (i % 20), 32 + 4 * (i // 20)
        charts.append(dict(page=0, rect=[x, y, 4, 4]))
        clean[0, y:y+4, x:x+4] = 1.05
        raw[0, y:y+4, x:x+4] = .5
        mask[0, y:y+4, x:x+4] = True
    correct_surface(clean, raw, mask, charts=charts)
    np.testing.assert_allclose(clean[0, :32], raw[0, :32], rtol=.01)

    raw = np.ones((1, 64, 128, 3), np.float32)
    raw[:, :, 64:] = .3
    clean = raw.copy()
    yy, xx = np.indices((64, 64))
    residue = np.exp(-((xx - 32)**2 + (yy - 32)**2) / 8)
    clean[0, :, :64] += (.02 * residue / residue.mean())[..., None]
    stats = correct_surface(clean, raw, np.ones(raw.shape[:-1], bool),
                            charts=[dict(page=0, rect=[0, 0, 64, 64]), dict(page=0, rect=[64, 0, 64, 64])])
    np.testing.assert_allclose(clean[:, :, 64:], .3, rtol=.02)
    top = np.sort(clean[..., 0].ravel())[-82:]
    np.testing.assert_allclose(stats['brightestCorrected'], top.sum(), rtol=1e-6)


def test_shadow_refill():
    clean = np.zeros((1, 32, 32, 3), np.float32)
    clean[:, :, :16] = 1
    raw = clean.copy()
    raw[0, 16, 24] = .0001
    correct_surface(clean, raw, np.ones(raw.shape[:-1], bool))
    assert np.count_nonzero(clean[:, :, 16:, 0]) == 1
    assert 0 < clean[0, 16, 24, 0] < .0001


def seam_rms(noise):
    rng = np.random.default_rng(814)
    charts = [dict(page=0, rect=[0, 0, 64, 512]), dict(page=0, rect=[64, 0, 64, 512])]
    clean = np.ones((1, 512, 128, 3), np.float32)
    raw = clean * (1 + noise * rng.choice([-1, 1], size=clean.shape[:-1]))[..., None]
    correct_surface(clean, raw.astype(np.float32), np.ones(raw.shape[:-1], bool), charts=charts)
    return np.sqrt(np.mean((clean[0, :, 63, 0] - clean[0, :, 64, 0])**2))


def test_noisy_seam():
    assert seam_rms(.2) <= .01


def test_energy_diagnostics():
    raw = np.ones((1, 32, 64, 3), np.float32)
    clean = raw.copy()
    raw[:, :, 30:31] = .7
    raw[:, :, 31:32] = 1e-10
    clean[:, :, 30:31] = 2
    clean[:, :, 31:32] = 1e-6
    charts = [dict(page=0, rect=[x, 0, w, 32]) for x, w in ((0, 30), (30, 1), (31, 1), (32, 32))]
    stats = correct_surface(clean, raw, np.ones(raw.shape[:-1], bool), charts=charts)
    assert .02 < stats['lowLimitShare'] < .04, stats
    assert stats['gain'] == 1.
    np.testing.assert_allclose(stats['residualBefore'], stats['corrected'] / stats['raw'] - 1)
    np.testing.assert_allclose(stats['largestResidualChartRaw'], 32 * .7)
    chart_residual = abs(clean[:, :, 30].sum(dtype=np.float64) - raw[:, :, 30].sum(dtype=np.float64))
    np.testing.assert_allclose(stats['largestChartResidual'], chart_residual / raw.sum(dtype=np.float64), rtol=1e-5)


def test_precision_and_detail():
    values = np.zeros((2, 64, 64, 3), np.float32)
    cd = 7
    wall = cd / (np.pi * 9)
    values[0, 0, 0] = wall
    values[1, 0, 0] = cd / (np.pi * .05**2)
    cap = cd / (np.pi * .25)
    assert clip_layer(values, cap) == 1
    scale, _, _, pixels = pack_layer(values)
    assert scale == np.float32(cap)
    assert abs((int(pixels[0, 0, 0]) / 255)**2 * scale / wall - 1) < .03
    values[0, 0, 0, 0] = np.nan
    with np.testing.assert_raises(ValueError):
        pack_layer(values)

    coarse = np.repeat(np.array([[[[0.], [0.], [1.], [1.]]]], np.float32), 3, axis=3)
    fine = np.full((1, 2, 8, 3), .5, np.float32)
    fine[0, 1, 7] = 3
    coverage = np.ones(fine.shape[:-1], bool)
    coverage[0, 1, 6] = False
    charts = [dict(page=0, rect=[0, 0, 2, 1]), dict(page=0, rect=[2, 0, 2, 1])]
    ratio = detail_ratio(fine, coarse, coverage, charts)
    np.testing.assert_allclose(ratio[0, 0, :, 0], [1, 1, 1, 1, .5, .5, .5, .5])
    assert not ratio[0, 1, 6].any()
    np.testing.assert_allclose(ratio[0, 1, 7], 2)
    np.testing.assert_allclose(detail_ratio(fine, coarse, coverage, charts, clamp=False)[0, 1, 7], 3)
    # With better coarse light in a chart, keep the pattern but not the level.
    for i, chart in enumerate(charts):
        chart['id'] = i
    plain, level = (detail_ratio(fine, coarse, coverage, charts, clamp=False, level=ids) for ids in ((), {1}))
    np.testing.assert_array_equal(level[:, :, :4], plain[:, :, :4])
    np.testing.assert_allclose(level[:, :, 4:], plain[:, :, 4:] * 7 / 6, rtol=1e-6)
    np.testing.assert_allclose(level[:, :, 4:][coverage[:, :, 4:]].mean(), 1, rtol=1e-6)
    # Too little sky to compare: such texels stay neutral, at any level.
    half = np.repeat(np.array([[[[.004]] * 4 + [[.02]] * 4]], np.float32).reshape(1, 1, 8, 1), 3, axis=3)
    dim = np.full((1, 2, 16, 3), .002, np.float32)
    chart, seen = [dict(id=1, page=0, rect=[0, 0, 8, 1])], np.ones((1, 2, 16), bool)
    level = detail_ratio(dim, half, seen, chart, clamp=False, level={1})
    np.testing.assert_array_equal(level[:, :, :7], 1)
    # Two texels on the edge between the halves take a little of the light.
    np.testing.assert_allclose(level[:, :, 9:], .1 * .164 / .018, rtol=1e-5)
    np.testing.assert_array_equal(detail_ratio(dim * 0, half, seen, chart, clamp=False, level={1}), 1)
    # A chart that shows another's light shares its level.
    assert with_copies({1, 5}, [[2, 1, []], [3, 4, []], [1, 6, []]]) == {1, 2, 5}


def test_readback():
    from tools.bake_runner.baked.pack_layers import repair_readback

    rgb = np.full((1, 64, 64, 3), .25, np.float32)
    coverage = np.ones(rgb.shape[:-1], bool)
    rgb[0, 30, 30] = [np.nan, np.inf, .5]
    coverage[0, 0, 0] = False
    rgb[0, 0, 0] = np.nan
    assert repair_readback(rgb, coverage) == (1, 5)
    np.testing.assert_allclose(rgb[0, 30, 30], [.25, .25, .5])
    assert not rgb[0, 0, 0].any()
    rgb[0, 30, 30:35] = np.nan
    with np.testing.assert_raises_regex(ValueError, '5.*non-finite'):
        repair_readback(rgb, coverage)

    charts = [dict(page=0, rect=[30, 29, 2, 3])]
    # Only one donor belongs to this chart, farther away than the bright neighbour.
    large = np.full((1, 128, 128, 3), 5., np.float32)
    large[0, 29:32, 30:32] = np.nan
    large[0, 29, 30] = .05
    repair_readback(large, np.ones(large.shape[:-1], bool), charts=charts)
    np.testing.assert_allclose(large[0, 29:32, 30:32], .05)


def test_degenerate_receiver_copies():
    charts = [dict(id=0, page=0, rect=[0, 0, 40, 12]),
              dict(id=1, page=1, rect=[0, 4, 34, 2]),
              dict(id=2, page=1, rect=[40, 4, 3, 2])]
    source = np.array([[3.5, 4.5], [4.5, 4.5], [4.5, 4.5]])
    targets = [np.array([[3, 4.5], [33, 4.5], [33, 4.5]]),
               np.array([[42.8, 4.497], [42.6, 4.498], [42.6, 4.498]])]
    copies = [[i, 0, target.ravel() / 64, source.ravel() / 64]
              for i, target in enumerate(targets, 1)]
    for factor in (1, 2):
        coverage = np.zeros((2, 64 * factor, 64 * factor), bool)
        coverage[0, 4*factor:5*factor, 3*factor:5*factor] = True
        assigned, _ = receiver_copy_map(copies, charts, coverage, factor)
        assert assigned[1, :, :34*factor].any()
        assert assigned[1, :, 40*factor:].any()
        coverage[0] = False
        coverage[0, 4*factor, 12*factor] = True
        assigned, _ = receiver_copy_map(copies, charts, coverage, factor)
        assert not assigned[1].any(), 'copies cannot borrow light from far-away texels'


def test_lamp_dither():
    codes = np.tile(np.linspace(12.125, 13.125, 64), (64, 1))
    rgb = np.zeros((3, 64, 64, 3), np.float32)
    rgb[0, ..., :] = ((codes / 255)**5)[..., None]
    rgb[0, 1, 1] = [1, 1, 0]
    rgb[1, 0, 0] = (.51 / 255)**5
    _, tiles, _, image = pack_layer(rgb, 5)
    assert 1 in tiles and 2 not in tiles
    assert tuple(image[1, 1]) == (255, 255, 0)
    assert np.array_equal(image[..., 0], image[..., 1])
    assert np.unique(image[:, 32, 0]).tolist() == [12, 13]
    assert np.array_equal(image, pack_layer(rgb, 5)[3])
    assert np.unique(pack_layer(rgb, 5, dither=False)[3][:, 32, 0]).size == 1


def test_boundary_brightness():
    for factor in (1, 2):
        for width in (2, 3, 4, 5, 6, 25):
            for dark in (False, True):
                w, h = width * factor, 40 * factor
                mask = np.zeros((1, h + 4, w + 4), bool)
                mask[:, 2:-2, 2:-2] = True
                raw = np.zeros((*mask.shape, 3), np.float32)
                clean = raw.copy()
                source, denoised = raw[:, 2:-2, 2:-2], clean[:, 2:-2, 2:-2]
                source[:] = denoised[:] = 1.
                n = min(w, 6)
                source[:] *= np.array(([1.] * (w - n)) + [.937, 1., 1., .954, .972, 1.][-n:])[None, None, :, None]
                denoised[:] *= np.array(([1.] * (w - n)) + [.986, .975, .960, .976, 1.029, .531][-n:])[None, None, :, None]
                if dark:
                    source[:, :, -1] = .05
                    denoised[:, :, -1] = .05
                correct_surface(clean, raw, mask, factor=factor)
                np.testing.assert_allclose(denoised[0, 8:-8, -1].mean(), source[0, 8:-8, -1].mean(),
                                           rtol=.03, err_msg=f'{factor=} {width=} {dark=}')


def test_boundary_corners():
    for factor in (1, 2):
        mask = np.ones((1, 40 * factor, 320 * factor), bool)
        raw = np.ones((*mask.shape, 3), np.float32)
        clean = raw.copy()
        clean[:, [0, -1]] = .53
        clean[:, :, [0, -1]] = .53
        correct_surface(clean, raw, mask, factor=factor)
        np.testing.assert_allclose(clean[0, [0, 0, -1, -1], [0, -1, 0, -1]], 1, rtol=.03)


def boundary_reference_fixture(factor):
    charts = [dict(page=page, rect=rect) for page, rect in (
        (0, [0, 0, 7, 6]), (0, [7, 0, 8, 5]), (0, [2, 6, 1, 1]),
        (1, [0, 0, 7, 6]), (1, [0, 6, 26, 20]))]
    mask = np.zeros((2, 26 * factor, 26 * factor), bool)
    raw = np.zeros((*mask.shape, 3), np.float32)
    clean = np.zeros_like(raw)
    truth = np.zeros_like(raw)
    probes = []
    chroma = np.array([1., .7, .3], np.float32)
    for i, chart in enumerate(charts):
        page = chart['page']
        x, y, w, h = (v * factor for v in chart['rect'])
        yy, xx = np.indices((h, w))
        covered = np.ones((h, w), bool)
        if i == 1:
            covered &= xx + yy < w + h // 3
        if i in (3, 4):
            covered &= (xx != w // 2) | (yy != h // 2)
        padded = np.pad(covered, 1)
        interior = covered & padded[:-2, 1:-1] & padded[2:, 1:-1] & padded[1:-1, :-2] & padded[1:-1, 2:]
        rect = np.s_[page, y:y+h, x:x+w]
        mask[rect] = covered
        light = (.3 + .3 * i) * (1. + .012 * xx + .009 * yy)
        truth[rect] = (light * covered)[..., None] * chroma
        raw[rect] = (light * (1. + .04 * ((xx + 2 * yy) % 5 - 2)) * covered)[..., None] * chroma
        clean[rect] = (light * np.where(interior, 1., .55) * covered)[..., None] * chroma
        for j, k in ((0, 0), (1, w - 1), (h // 2, w // 2), (h - 1, w // 2)):
            if j < h:
                probes.append((page, y + j, x + k))
    return clean, raw, truth, mask, charts, tuple(zip(*probes)), chroma


def test_batched_boundary_reference():
    # Edge-only values captured before changing the surface correction.
    expected_edge = {
        1: [0.28865975, 0.31485531, 0.31889999, 0.31165946,
            0.58429414, 0.66265225, 0.63959998, 0.65040004,
            0.495, 0.495, 0.495,
            1.15463901, 1.25942123, 0., 1.24663782,
            1.47944522, 1.9373033, 0., 1.97502172],
        2: [0.29353723, 0.34246635, 0.3414, 0.35021058,
            0.58881092, 0.68479192, 0.6846, 0.69371307,
            0.495, 0.505395, 0.505395, 0.505395,
            1.17414892, 1.36986542, 0., 1.40084231,
            1.47146142, 2.38756895, 0., 2.46897984],
    }
    for factor in (1, 2):
        clean, raw, truth, mask, charts, probes, chroma = boundary_reference_fixture(factor)
        rects = []
        for chart in charts:
            x, y, w, h = (v * factor for v in chart['rect'])
            rects.append(np.s_[chart['page'], y:y+h, x:x+w])
        boundary = clean.copy()
        for _ in boundary_batches(boundary, raw, mask, rects, 8 * factor):
            pass
        np.testing.assert_allclose(boundary[probes], np.array(expected_edge[factor])[:, None] * chroma,
                                   rtol=1e-5)
        correct_surface(clean, raw, mask, factor, charts=charts)
        assert not clean[~mask].any()
        for rect in rects:
            covered = mask[rect]
            measured = clean[rect][covered]
            expected = truth[rect][covered]
            np.testing.assert_allclose(measured.mean(axis=0), expected.mean(axis=0), rtol=.1)
            rms = np.sqrt(np.mean(np.square(measured[:, 0] / expected[:, 0] - 1)))
            assert rms < .12, (factor, rect, rms)


def test_surface_noise_and_missing_light():
    y, x = np.indices((40, 58))
    truth = ((1 + y * .002 + x * .003)[None, ..., None] * [1.1, 1., .75]).astype(np.float32)
    clean = (truth * (1 + .01 * np.sin(x / 4) * np.cos(y / 6))[None, ..., None]
             * [1.01, .995, 1.01]).astype(np.float32)
    mask = np.ones(truth.shape[:-1], bool)
    loss = np.s_[0, 11:28, 20:37]
    truth_luma = truth[0] @ LUMA
    truth_chroma = truth[0] / truth_luma[..., None]
    counts = box_sum(mask[0], 2)

    def score(rgb):
        luma = rgb[0] @ LUMA
        blotch = box_sum(luma - truth_luma, 2) / counts
        color = rgb[0] / luma[..., None] - truth_chroma
        return np.sqrt([np.mean(blotch**2), np.mean(color**2)])

    smooth_scores, restored_light, restored_color = [], [], []
    for seed in range(64):
        rng = np.random.default_rng(seed)
        # Positive 40% rms luma noise plus independent RGB sampling noise.
        intensity = rng.gamma(6.25, .16, mask.shape)
        chroma = rng.gamma(100, .01, truth.shape)
        raw = (truth * intensity[..., None] * chroma).astype(np.float32)
        smooth = clean.copy()
        correct_surface(smooth, raw, mask)
        smooth_scores.append(score(smooth))

        damaged = clean.copy()
        damaged[loss] *= .8
        missing = np.sum((truth[loss] - damaged[loss]) @ LUMA)
        correct_surface(damaged, raw, mask)
        restored_light.append(1 - np.sum((truth[loss] - damaged[loss]) @ LUMA) / missing)

        shifted = clean * np.array([.8, 1., 1.2], np.float32)
        before_color = score(shifted)[1]
        correct_surface(shifted, raw, mask)
        restored_color.append(1 - score(shifted)[1] / before_color)

    before = score(clean)
    after = np.percentile(smooth_scores, [50, 95], axis=0)
    print(f'Smooth wall error ratios (median and p95): {after / before}; '
          f'median light restored: {np.median(restored_light):.1%}; '
          f'median colour error removed: {np.median(restored_color):.1%}')
    assert (after <= 1.1 * before).all()
    assert np.median(restored_light) >= .8
    assert np.median(restored_color) >= .8


def test_surface_refill_color():
    clean = np.zeros((1, 24, 24, 3), np.float32)
    raw = clean.copy()
    raw[0, 12, 12] = [.0001, .0003, .0007]
    correct_surface(clean, raw, np.ones(raw.shape[:-1], bool))
    assert np.count_nonzero(clean[..., 0]) == 1
    np.testing.assert_allclose(clean[0, 12, 12], raw[0, 12, 12] / 25, rtol=1e-6)


def test_nearly_uniform_raw_color():
    raw = np.ones((1, 24, 24, 3), np.float32)
    mask = np.ones(raw.shape[:-1], bool)
    tint = np.array([1., 0., -LUMA[0] / LUMA[2]], np.float32)
    clean = raw + np.linspace(-.04, .04, 24, dtype=np.float32)[None, None, :, None] * tint
    exact = clean.copy()
    correct_surface(exact, raw, mask)
    raw[0, 12, 12, 0] += 1e-5
    correct_surface(clean, raw, mask)
    np.testing.assert_allclose(clean, exact, rtol=0, atol=1e-4)
    np.testing.assert_allclose(clean, 1, rtol=0, atol=.005)


def test_surface_chroma_drift():
    height, width = 72, 96
    x = np.arange(width, dtype=np.float32)
    tint = np.array([1., -(.2126 + .0722) / .7152, 1.], np.float32)
    white = np.ones((1, height, width, 3), np.float32)
    edge = white.copy()
    edge[:, :, width // 2:] += .3 * tint
    mask = np.ones(white.shape[:-1], bool)

    def chroma(rgb):
        return rgb / (rgb @ LUMA)[..., None]

    drift_ratios, clean_errors, edge_errors = [], [], []
    for seed, period in enumerate(np.linspace(20, 40, 8, dtype=np.float32)):
        drift = .04 * np.sin(2 * np.pi * x / period)
        shifted = white + drift[None, None, :, None] * tint
        np.testing.assert_allclose(shifted @ LUMA, white @ LUMA, atol=1e-7)
        rng = np.random.default_rng(seed)
        # Independent sample noise projected to zero luma. Both signs are
        # equally likely, so the raw reference has no systematic tint.
        noise = rng.choice(np.array([-.42, .42], np.float32), white.shape)
        noise -= (noise @ LUMA)[..., None]
        raw = white + noise
        corrected_white = white.copy()
        corrected_drift = shifted.copy()
        corrected_edge = edge.copy()
        correct_surface(corrected_white, raw, mask)
        correct_surface(corrected_drift, raw, mask)
        correct_surface(corrected_edge, edge + noise, mask)
        np.testing.assert_allclose(corrected_drift @ LUMA, corrected_white @ LUMA, atol=5e-7)

        drift_ratios.append(np.linalg.norm(chroma(corrected_drift) - white) /
                            np.linalg.norm(chroma(shifted) - white))
        clean_errors.append(np.sqrt(np.mean((chroma(corrected_white) - white)**2)))
        away_from_edge = (x < width // 2 - 3) | (x >= width // 2 + 3)
        edge_errors.append(np.sqrt(np.mean((chroma(corrected_edge) - edge)[:, :, away_from_edge]**2)))

    print(f'White chroma drift remaining: {max(drift_ratios):.1%}; '
          f'clean white error: {max(clean_errors):.2%}; edge error: {max(edge_errors):.2%}')
    assert max(drift_ratios) <= .5, drift_ratios
    assert max(clean_errors) <= .01, clean_errors
    assert max(edge_errors) <= .02, edge_errors


def test_surface_chroma_spot():
    truth = np.ones((1, 128, 128, 3), np.float32)
    spot = np.s_[0, 56:72, 56:72]
    color = np.array([1.6, .95, .5], np.float32)
    color /= color @ LUMA
    truth[spot] = color
    tint = color - 1
    mask = np.ones(truth.shape[:-1], bool)
    retained = []
    for seed in range(8):
        rng = np.random.default_rng(seed)
        raw = np.maximum(truth + rng.normal(0, .4, truth.shape), 0).astype(np.float32)
        clean = truth.copy()
        correct_surface(clean, raw, mask)
        rgb = clean[spot]
        chroma = rgb / (rgb @ LUMA)[..., None]
        retained.append((chroma.mean(axis=(0, 1)) - 1) @ tint / (tint @ tint))
    print(f'Coloured spot retention: {min(retained):.1%} to {max(retained):.1%}')
    assert min(retained) >= .85, retained


def test_surface_chroma_firefly():
    color = np.array([1.6, .95, .5], np.float32)
    color /= color @ LUMA
    errors = {}
    for size in (12, 24, 64):
        center = size // 2
        for strength in (100, 300, 3000):
            clean = np.ones((1, size, size, 3), np.float32)
            raw = clean.copy()
            raw[0, center, center] = strength * color
            correct_surface(clean, raw, np.ones(clean.shape[:-1], bool))
            rgb = clean[0, center - 2:center + 3, center - 2:center + 3]
            chroma = rgb / (rgb @ LUMA)[..., None]
            errors[size, strength] = np.abs(chroma - 1).mean()
    print(f'Firefly mean chroma errors: {errors}')
    assert max(errors.values()) <= .02, errors


def test_surface_chroma_thin_strip():
    raw = np.ones((1, 2, 40, 3), np.float32)
    tint = np.array([1., -(.2126 + .0722) / .7152, 1.], np.float32)
    clean = raw + .15 * tint
    rng = np.random.default_rng(0)
    noise = rng.choice(np.array([-.3, .3], np.float32), raw.shape)
    noise -= (noise @ LUMA)[..., None]
    correct_surface(clean, raw + noise, np.ones(raw.shape[:-1], bool))
    chroma = clean / (clean @ LUMA)[..., None]
    retained = (chroma.mean(axis=(0, 1, 2)) - 1) @ tint / (.15 * (tint @ tint))
    print(f'Thin strip tint remaining: {retained:.1%}')
    assert abs(retained) <= .4, retained


def test_surface_chroma_isolation():
    raw = np.ones((1, 24, 48, 3), np.float32)
    mask = np.ones(raw.shape[:-1], bool)
    mask[0, 5:19, 5:19] = False
    charts = [dict(page=0, rect=[0, 0, 24, 24]), dict(page=0, rect=[24, 0, 24, 24])]
    clean = raw.copy()
    clean[:, :, :24] *= [.86, 1., 1.14]
    clean[0, 4, 12] = 0

    reference = clean.copy()
    correct_surface(reference, raw, mask, charts=charts)
    raw[~mask] = [0., 0., 1 / LUMA[2]]
    raw[:, :, 24:] = [2., 1., .1]
    correct_surface(clean, raw, mask, charts=charts)
    np.testing.assert_allclose(clean[:, :, :24], reference[:, :, :24], atol=5e-7, rtol=0)


def test_uniform_chart_loss():
    clean = np.full((1, 40, 100, 3), .9, np.float32)
    mask = np.ones(clean.shape[:-1], bool)
    charts = [dict(page=0, rect=[0, 0, 60, 40]), dict(page=0, rect=[60, 0, 40, 40])]
    blotch, seams = [], []
    for seed in range(24):
        rng = np.random.default_rng(seed)
        raw = np.repeat(rng.gamma(6.25, .16, (*mask.shape, 1)).astype(np.float32), 3, axis=-1)
        fixed = clean.copy()
        correct_surface(fixed, raw, mask, charts=charts)
        left, right = fixed[0, :, :60, 0], fixed[0, :, 60:, 0]
        blotch.append(max(left.std(), right.std()))
        seams.append(np.sqrt(np.mean((left[:, -1] - right[:, 0])**2)))
    assert max(blotch) <= .01, max(blotch)
    assert np.median(seams) <= .015, np.median(seams)


def test_surface_gain_transition():
    for contrast in (.15, .5):
        changes = []
        for seed in range(24):
            rng = np.random.default_rng(seed)
            light = rng.gamma(6.25, .16, (1, 17, 18, 1)).astype(np.float32)
            raw = np.repeat(light, 3, axis=-1)
            clean = np.broadcast_to(1 + contrast * np.linspace(-1, 1, 17, dtype=np.float32)[None, :, None, None],
                                    raw.shape).copy()
            small = clean[:, :, :17].copy()
            correct_surface(small, raw[:, :, :17], np.ones(small.shape[:-1], bool))
            correct_surface(clean, raw, np.ones(clean.shape[:-1], bool))
            changes.append(np.sqrt(np.mean((small - clean[:, :, :17])**2)))
        rms_change = np.sqrt(np.mean(np.square(changes)))
        assert rms_change <= .025, (contrast, rms_change)


def test_surface_rare_samples():
    clean = np.ones((1, 96, 96, 3), np.float32)
    mask = np.ones(clean.shape[:-1], bool)
    for noise in (4, 8):
        for seed in range(8):
            rng = np.random.default_rng(seed)
            raw = np.repeat(rng.gamma(1 / noise**2, noise**2, (*mask.shape, 1)).astype(np.float32),
                            3, axis=-1)
            fixed = clean.copy()
            correct_surface(fixed, raw, mask)
            error = np.sqrt(np.mean((fixed - clean)**2))
            assert error <= .01, (noise, seed, error)


def test_boundary_noise_and_steps():
    for level, noise in ((.53, .25), (.53, .43), (.53, .75),
                         (.89, 0), (.92, 0), (.95, 0),
                         (.4, .05), (.4, .20), (.4, .50)):
        rng = np.random.default_rng(7)
        truth = .4 if level == .4 else 1.
        mask = np.ones((1, 48, 420), bool)
        clean = np.ones((*mask.shape, 3), np.float32)
        clean[:, 0] = level
        raw = np.maximum(0, rng.normal(1, noise, mask.shape)).astype(np.float32)
        raw[:, 0] *= truth
        correct_surface(clean, np.repeat(raw[..., None], 3, axis=-1), mask)
        edge = clean[0, 0, :, 0]
        if level == .53:
            if noise < .75:
                assert edge.min() >= .7, (noise, edge.min())
            else:
                print(f'75% edge noise: mean {edge.mean():.3f}, minimum {edge.min():.3f}, '
                      f'{np.mean(edge < .7):.1%} below .7')
        elif noise:
            np.testing.assert_allclose(edge.mean(), truth, rtol=.03, err_msg=f'{level=} {noise=}')
        else:
            np.testing.assert_allclose(edge, truth, rtol=.03, err_msg=f'{level=}')


def point_grid(height, width):
    from tools.bake_runner.baked.point_light import planar_point_edges

    yy, xx = np.indices((height, width))
    xyz = np.column_stack((xx.ravel(), yy.ravel(), np.zeros(xx.size))) * .3048
    ids = np.arange(xx.size).reshape(xx.shape)[:-1, :-1].ravel()
    tris = np.concatenate([np.column_stack([ids, ids + 1, ids + width + 1]),
                           np.column_stack([ids, ids + width + 1, ids + width])])
    normals = np.tile([0., 0., 1.], (len(xyz), 1))
    return planar_point_edges(tris, xyz[tris], xyz, normals, np.zeros(len(xyz), bool))


def test_measured_point_noise():
    from tools.bake_runner.baked.point_light import filter_point_light

    def lamp(height, width, distance):
        y, x = np.indices((height, width))
        radius2 = ((x - (width - 1) / 2)**2 + (y - (height - 1) / 2)**2) * .3048**2
        return distance / (distance**2 + radius2)**1.5

    door = np.ones((8, 4))
    door_row = door.copy()
    door_row[-1] = .8
    table = np.ones((4, 7))
    table[1:3, 2:5] = .75
    top = np.ones((12, 12))
    top[4:7, 4:7] = .75
    wall = np.ones((12, 12))
    wall[-1] = .75
    shadow = np.ones((16, 16))
    shadow[6:8, 6:9] = .76
    cases = {
        'even door': door, 'door at wall': door_row, '2 m lamp': lamp(8, 4, 2),
        '1 m lamp': lamp(8, 4, 1), 'table shadow': table, 'pendant': lamp(4, 7, .8),
        'top shadow': top, 'top at wall': wall, 'six-point shadow': shadow,
    }
    for name, light in cases.items():
        edges = point_grid(*light.shape)
        truth = light.ravel()
        for noise in (0, .025, .1):
            rng = np.random.default_rng(42)
            halves = truth * rng.normal(1, noise * np.sqrt(2), (2, len(truth)))
            raw = halves.mean(axis=0)
            rgb = np.repeat(raw[:, None], 3, axis=1)
            # Each half contributes equally to the RGB average.
            error = np.repeat(((halves[0] - halves[1]) / 2)[:, None], 3, axis=1)
            filter_point_light(rgb, edges, error)
            after = rgb[:, 0]
            if not noise:
                np.testing.assert_allclose(after, truth, rtol=.005, err_msg=name)
                continue
            before_rms = np.sqrt(np.mean((raw / truth - 1)**2))
            after_rms = np.sqrt(np.mean((after / truth - 1)**2))
            limit = .5 if name == 'even door' else 1.
            assert after_rms <= limit * before_rms, (name, noise, before_rms, after_rms)
            if name == 'six-point shadow':
                depth = after[truth == 1].mean() - after[truth < 1].mean()
                assert depth >= .8 * .24, (noise, depth)


def test_resample_noisy_points():
    from tools.bake_runner.baked.point_light import filter_point_light, noisy_points, point_noise

    width = 32
    edges = point_grid(width, width)
    means = []
    for seed in range(24):
        rng = np.random.default_rng(seed)
        # At 256 rays, a Poisson mean of one hit has 100% relative noise.
        halves = rng.poisson(.5, (2, width**2))
        level = halves.sum(axis=0).astype(np.float32)
        raw = np.repeat(level[:, None], 3, axis=1)
        error = np.repeat((halves[0] - halves[1])[:, None].astype(np.float32), 3, axis=1)
        noise = point_noise(level, edges, error)
        ids = noisy_points(level, edges, noise, scale=16., power=2)
        assert (level[ids] == 0).any()
        raw[ids] = (level[ids] + rng.poisson(7, len(ids)))[:, None] / 8
        noise[ids] /= np.sqrt(8)
        filter_point_light(raw, edges, error, noise=noise)
        means.append(raw.mean())
    assert abs(np.mean(means) - 1) <= .05, means


def test_point_batches():
    # Blender runs the baker as scripts, which import each other by bare name.
    baker = str(ROOT / 'tools/bake_runner/baked')
    with patch.object(sys, 'path', [baker, *sys.path]):
        from surface_samples import MIN_DISPLAY_ERROR, point_batches

    def noise(light, levels):
        # The noise that moves this light by so many display levels.
        return (np.sqrt(light) + levels / 255)**2 - light

    target = .75 * MIN_DISPLAY_ERROR * 255
    light = np.full(6, .1)
    # From 256 samples a point needs its squared error over the target's.
    levels = target * np.sqrt([1., 4.9, 5.1, 16.9, 17.1, 200.])
    passes = point_batches(light, noise(light, levels))
    assert [(samples, ids.tolist()) for samples, ids in passes] == [(1024, [0, 1]), (4096, [2, 3]), (16384, [4, 5])]
    # The same error in display levels asks for the same samples in any light.
    bright = np.linspace(.01, 4, 50)
    assert [(samples, len(ids)) for samples, ids in point_batches(bright, noise(bright, 3 * target))] == [(4096, 50)]
    assert point_batches(np.zeros(0), np.zeros(0)) == []

    rng = np.random.default_rng(3)
    for count in (20_000, 200_000, 1_200_000, 1_600_000):
        light = rng.uniform(.001, .3, count)
        wild = noise(light, rng.uniform(0, 12, count) * target)
        passes = point_batches(light, wild)
        ids = np.concatenate([ids for _, ids in passes])
        assert len(np.unique(ids)) == len(ids)
        cost = sum(samples * len(ids) for samples, ids in passes)
        assert cost <= (16 - 1.5 * len(passes)) * 90_000_000, (count, cost)
        if count <= 1_200_000:
            assert len(ids) == count
        # A point only stays behind a quieter one if it needs no more itself.
        error = np.sqrt(light + wild) - np.sqrt(light)
        if count == 200_000:
            assert error[passes[-1][1]].min() > np.median(error)
        order = rng.permutation(count)
        shuffled = point_batches(light[order], wild[order])
        assert [(s, np.sort(order[i]).tolist()) for s, i in shuffled] == [(s, i.tolist()) for s, i in passes]


def test_filter_points():
    from tools.bake_runner.baked.point_light import planar_point_edges, filter_point_light

    yy, xx = np.indices((16, 16))
    xyz = np.column_stack((xx.ravel(), yy.ravel(), np.zeros(xx.size)))
    ids = np.arange(xx.size).reshape(xx.shape)[:-1, :-1].ravel()
    tris = np.concatenate([np.column_stack([ids, ids + 1, ids + 17]),
                           np.column_stack([ids, ids + 17, ids + 16])])
    normals = np.tile([0., 0., 1.], (len(xyz), 1))
    buried = np.zeros(len(xyz), bool)
    edges = planar_point_edges(tris, xyz[tris], xyz, normals, buried)
    rng = np.random.default_rng(7)
    for light, noise, limit in ((np.ones(len(xyz)), .1, .03),
                                (1. + xyz[:, 0] * .04 + xyz[:, 1] * .01, 0, .001),
                                (np.where(xyz[:, 0] < 8, .15, 1.), .02, .03)):
        raw = light * (1 + noise * rng.choice([-1, 1], len(light)))
        values = np.repeat(raw[:, None], 3, axis=1)
        error = np.repeat((light * noise)[:, None], 3, axis=1)
        filter_point_light(values, edges, error)
        np.testing.assert_allclose(values[:, 0], light, rtol=limit, atol=0)

    # The folds share indices, but their point normals face the first panel.
    # The second panel has separate lighting all the way to its edge.
    corner_xyz = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1], [0, 1, 1]], float)
    corner_normals = np.array([[0, 0, 1]] * 3 + [[1, 0, 0]] * 2, float)
    corner_tris = np.array([[0, 1, 2], [0, 2, 4], [0, 4, 3]])
    edges = planar_point_edges(corner_tris, corner_xyz[corner_tris], corner_xyz, corner_normals,
                               np.zeros(5, bool))
    light = np.repeat(np.array([1., 1., 1., 1.2, 1.2])[:, None], 3, axis=1)
    filter_point_light(light, edges, np.ones_like(light) * .01)
    np.testing.assert_array_equal(light[:, 0], [1., 1., 1., 1.2, 1.2])


def test_flat_point_inset():
    from tools.bake_runner.baked.point_samples import boundary_inset, legacy_inset, unit

    def offsets(vertices, triangles, groups=None):
        vertices = np.array(vertices, np.float32)
        triangles = np.array(triangles, np.int32)
        faces = vertices[triangles]
        plane = unit(np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0]))
        point, first = np.unique(triangles.ravel(), return_index=True)
        np.testing.assert_array_equal(point, np.arange(len(vertices)))
        normals = plane[first // 3]
        original = legacy_inset(vertices, faces[first // 3])
        if groups is None:
            groups = np.zeros(len(vertices), int)
        return boundary_inset(vertices, normals, normals, faces, triangles,
                              groups, original, .03), original

    # The centre lies on a split UV seam, with duplicate IDs at both ends.
    xyz = [[x, y, 0] for y in range(3) for x in range(3)]
    triangles = [[0, 1, 4], [0, 4, 3], [3, 4, 7], [3, 7, 6],
                 [9, 2, 5], [9, 5, 10], [10, 5, 8], [10, 8, 11]]
    xyz += [xyz[i].copy() for i in [1, 4, 7]]
    moved, _ = offsets(xyz, triangles)
    np.testing.assert_allclose(np.linalg.norm(moved[0]), .03, atol=1e-7)
    assert (moved[0, :2] > 0).all()
    np.testing.assert_array_equal(moved[[4, 10]], 0)
    np.testing.assert_array_equal(moved[[1, 7]], moved[[9, 11]])
    for duplicate in (9, 10, 11):
        xyz[duplicate][0] += .001
    moved, _ = offsets(xyz, triangles)
    np.testing.assert_allclose(moved[[4, 10], 0], [-.03, .03], atol=1e-7)

    strip = np.array([[0, 0, 0], [1, 0, 0], [0, .008, 0], [1, .008, 0]])
    moved, _ = offsets(strip, [[0, 1, 3], [0, 3, 2]])
    np.testing.assert_array_less(0, moved[:2, 1])
    np.testing.assert_array_less(moved[2:, 1], 0)
    assert np.max(np.abs(moved[:, 1])) <= .00200001

    # A shared ID at a crease retains its original nudge.
    moved, original = offsets([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]],
                              [[0, 1, 2], [0, 3, 1]])
    np.testing.assert_array_equal(moved[:2], original[:2])

    # Coincident back-facing points have their own fan, including at the
    # perimeter where the front and back half-edges have opposite normals.
    door = np.array([[x * .29, y * .3, 0] for y in range(8) for x in range(4)])
    cells = np.arange(32).reshape(8, 4)[:-1, :-1].ravel()
    faces = np.concatenate([np.stack([cells, cells + 1, cells + 5], axis=1),
                            np.stack([cells, cells + 5, cells + 4], axis=1)])
    single, _ = offsets(door, faces)
    doubled = np.concatenate([door, door])
    back = np.concatenate([faces, faces[:, ::-1] + len(door)])
    moved, _ = offsets(doubled, back)
    np.testing.assert_allclose(moved, np.concatenate([single, single]), atol=1e-7)
    duplicate = np.concatenate([faces, faces + len(door)])
    moved, original = offsets(doubled, duplicate)
    np.testing.assert_array_equal(moved, original)

    # Three panels use the same left edge. Each uses separate shading IDs.
    side = door.copy()
    side[:, [0, 2]] = side[:, [2, 0]]
    xyz = np.concatenate([door, side, side * [1, 1, -1]])
    moved, original = offsets(xyz, np.concatenate([faces, faces + 32, faces + 64]))
    np.testing.assert_array_equal(moved[::4], original[::4])
    np.testing.assert_allclose(moved[3:32:4], single[3::4], atol=1e-7)


if __name__ == '__main__':
    test_fill_rule()
    test_folder()
    test_dim_lamp_tiles()
    test_degenerate_receiver_copies()
    test_lamp_dither()
    test_measured_point_noise()
    test_resample_noisy_points()
    test_point_batches()
    test_filter_points()
    test_flat_point_inset()
    test_boundary_corners()
    test_batched_boundary_reference()
    test_surface_noise_and_missing_light()
    test_uniform_chart_loss()
    test_surface_gain_transition()
    test_surface_rare_samples()
    test_surface_refill_color()
    test_nearly_uniform_raw_color()
    test_surface_chroma_drift()
    test_surface_chroma_spot()
    test_surface_chroma_firefly()
    test_surface_chroma_thin_strip()
    test_surface_chroma_isolation()
    test_boundary_noise_and_steps()
    test_boundary_brightness()
    test_receiver_copy_hairline()
    test_gutter_and_points()
    test_tight_rects()
    test_energy()
    test_small_chart_shadow_edge()
    test_small_chart_peak()
    test_chart_isolation()
    test_shadow_refill()
    test_noisy_seam()
    test_energy_diagnostics()
    test_precision_and_detail()
    test_readback()
    print('Python packing, browser decoding, storage, gutters and buried neighbours passed.')
