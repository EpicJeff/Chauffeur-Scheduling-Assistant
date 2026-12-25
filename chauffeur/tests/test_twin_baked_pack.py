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
from test_twin_baked_layout_js import run
from tools.bake_runner.baked.pack_layers import BakeFolder, fill_gutter, repair_points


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


if __name__ == '__main__':
    test_folder()
    test_gutter_and_points()
    print('Python packing, browser decoding, storage, gutters and buried neighbours passed.')
