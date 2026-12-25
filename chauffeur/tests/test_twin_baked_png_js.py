"""Exercise filter decoding, tile order and row streaming with invented images."""
import io
import os
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory
import zlib

from PIL import Image

PACK = r"""
import {packLayer, tileSource} from './static/twin/baked/format.js';
const rgb = Float32Array.from({length: 40 * 64 * 64 * 3}, (_, i) => (i * 7 % 251) ** 2);
const layer = packLayer({width: 64 * 8, height: 64 * 5, pages: 1, rgb});
const width = layer.columns * 64, height = layer.rows * 64;
"""
SCRIPT = PACK + r"""
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {decodeTiles} from './static/twin/baked/png_tiles.js';

assert.equal(layer.tiles.length, 40);
const expected = new Uint8Array(rgb.length);
for (let i = 0; i < 40; i++) {
    const {x, y} = tileSource(i, layer.columns);
    for (let row = 0; row < 64; row++) {
        const start = ((y + row) * width + x) * 3;
        expected.set(layer.pixels.subarray(start, start + 192), (i * 64 + row) * 192);
    }
}
const png = mode => readFileSync(join(process.argv[2], mode + '.png'));

for (const mode of ['0', '1', '2', '3', '4', 'pillow']) {
    const bytes = png(mode);
    assert.deepEqual(await decodeTiles(bytes, layer), expected);
    await assert.rejects(decodeTiles(bytes.subarray(0, -15), layer), /truncat/i);
}
await assert.rejects(decodeTiles(png('wrong-size'), layer), /size/i);
await assert.rejects(decodeTiles(png('5'), layer), /filter/i);
await assert.rejects(decodeTiles(png('short'), layer), /truncat/i);
const corrupt = png('0');
corrupt[42] ^= 1;
await assert.rejects(decodeTiles(corrupt, layer), /CRC|checksum/i);

const large = {columns: 32, tiles: Array.from({length: 5000}, (_, i) => i)};
const largePng = png('large');
const start = performance.now();
const bytes = await decodeTiles(largePng, large);
assert.equal(bytes.length, 5000 * 64 * 64 * 3);
assert.equal(bytes.at(-1), 63);
console.log(`5,000-tile PNG decode: ${(performance.now() - start).toFixed(1)} ms (${bytes.length} RGB bytes)`);
"""


def chunk(kind, data):
    return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))


def paeth(left, above, corner):
    prediction = left + above - corner
    return min((left, above, corner), key=lambda value: abs(value - prediction))


def encode(mode, width, height, pixels=b''):
    stride = width * 3
    if mode == 'large':
        row = bytes([63]) * stride
        payload = zlib.compress((b'\0' + row) * height, level=1)
    else:
        pixels = pixels[:stride * height]
        if mode == 'pillow':
            out = io.BytesIO()
            Image.frombytes('RGB', (width, height), pixels).save(out, format='PNG')
            return out.getvalue()
        kind = 0 if mode == 'short' else int(mode)
        rows = bytearray()
        previous = bytes(stride)
        for y in range(height - (mode == 'short')):
            row = pixels[y * stride:(y + 1) * stride]
            rows.append(kind)
            for x, value in enumerate(row):
                left = row[x - 3] if x >= 3 else 0
                above = previous[x]
                corner = previous[x - 3] if x >= 3 else 0
                predictor = (0, left, above, (left + above) // 2, paeth(left, above, corner), 0)[kind]
                rows.append((value - predictor) % 256)
            previous = row
        payload = zlib.compress(rows)
    header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    cuts = [0, len(payload) // 3, len(payload) * 2 // 3, len(payload)]
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header)
            + b''.join(chunk(b'IDAT', payload[a:b]) for a, b in zip(cuts, cuts[1:]))
            + chunk(b'IEND', b''))


if __name__ == '__main__':
    command = ['node', '--input-type=module', '-']
    pixels = subprocess.run(command, input=(PACK + 'process.stdout.write(layer.pixels);').encode(),
                            stdout=subprocess.PIPE, check=True, timeout=10).stdout
    with TemporaryDirectory(prefix='chauffeur-baked-png-', dir=os.environ.get('TEMP')) as temp:
        root = Path(temp)
        for mode in ['0', '1', '2', '3', '4', '5', 'pillow', 'short']:
            (root / f'{mode}.png').write_bytes(encode(mode, 2048, 128, pixels))
        (root / 'wrong-size.png').write_bytes(encode('0', 2048, 64, pixels))
        (root / 'large.png').write_bytes(encode('large', 2048, ((5000 + 31) // 32) * 64))
        subprocess.run([*command, temp], input=SCRIPT, text=True, check=True, timeout=45)
