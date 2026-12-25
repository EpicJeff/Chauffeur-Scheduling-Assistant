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
    BakeFolder, correct_surface, detail_ratio, fill_gutter, pack_layer, repair_points,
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


def test_folder():
    with TemporaryDirectory() as directory, patch.object(twin_store, 'DATA_DIR', directory):
        root = Path(directory)
        scene = root / 'scene'
        scene.mkdir()
        point_bytes = zlib.compress(b'BPT1' + bytes(20))
        (scene / 'points.bin').write_bytes(point_bytes)
        info = dict(page=64, pages=1, vertexPages=1, layout='fixture', inputs='a' * 32,
                    models=[dict(id='model', first=0, count=1)], points=dict(bytes=len(point_bytes), raw=24))
        out = root / 'out'
        bake = BakeFolder(scene, out, info)
        rgb = np.zeros((2, 64, 64, 3), np.float32)
        rgb[0, 0, 0] = [1, .1, .3]
        rgb[0, 63, 0] = [.25, .5, .75]
        rgb[1, 0, 0] = [.005, .004, .003]
        bake.add('sky', 'sky', rgb)
        bake.add('sun-00', 'sun', np.zeros_like(rgb), direction=[0, 1, 0])
        assert not (out / 'baked.json').exists()
        manifest = bake.finish()
        assert json.loads((out / 'baked.json').read_text()) == twin_baked.validate_baked(manifest)
        key = manifest['key']
        assert not (out / 'sun-00.png').exists()
        twin_baked.save_layer(key, 'sky', (out / 'sky.png').read_bytes())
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
""", {'manifest': manifest, 'samples': [[i, rgb.reshape(-1)[i:i+3].tolist()]
                                             for i in [0, 63 * 64 * 3, 64 * 64 * 3]],
      'pixels': b64encode(pixels(out / 'sky.png').tobytes()).decode()})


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
    noisy[0, :4, 28:] *= 1.8
    correct_surface(tiny, noisy, covered,
                    charts=[dict(page=0, rect=[0, 0, 24, 32]), dict(page=0, rect=[28, 0, 4, 4])])
    assert 1 <= tiny[0, 0, 28, 0] < 1.25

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


def test_precision_and_detail():
    values = np.zeros((2, 64, 64, 3), np.float32)
    cd = 7
    wall = cd / (np.pi * 9)
    values[0, 0, 0] = wall
    values[1, 0, 0] = cd / (np.pi * .05**2)
    cap = cd / (np.pi * .25)
    scale, _, _, pixels = pack_layer(values, cap=cap)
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


if __name__ == '__main__':
    test_folder()
    test_gutter_and_points()
    test_tight_rects()
    test_energy()
    test_precision_and_detail()
    test_readback()
    print('Python packing, browser decoding, storage, gutters and buried neighbours passed.')
