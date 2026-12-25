"""Process linear light arrays and write the Baked viewer's version 1 format."""
import json
import math
from pathlib import Path
import shutil
import struct
from uuid import uuid4
import zlib

import numpy as np

TILE = 64
LUMA = np.array([.2126, .7152, .0722], dtype=np.float32)
MAX_UPLOAD = 64 * 1024 ** 2


def pack_layer(rgb):
    pages, height, width, channels = rgb.shape
    if not width or not height or width % TILE or height % TILE or channels != 3:
        raise ValueError('The layer needs RGB pages with dimensions divisible by 64.')
    scale = float(np.max(rgb, where=np.isfinite(rgb), initial=0))
    kept, tiles = [], []
    if scale == 0:
        return scale, tiles, 0, None
    across, down = width // TILE, height // TILE
    for page, values in enumerate(rgb):
        valid = np.isfinite(values) & (values > 0)
        normalized = np.divide(values, scale, out=np.zeros(values.shape, np.float64), where=valid, dtype=np.float64)
        encoded = np.floor(255 * np.sqrt(normalized) + .5).astype(np.uint8)
        blocks = encoded.reshape(down, TILE, across, TILE, 3).transpose(0, 2, 1, 3, 4)
        lit = blocks.any(axis=(2, 3, 4))
        tiles.extend((np.flatnonzero(lit) + page * down * across).tolist())
        kept.extend(blocks[lit])
    columns = min(len(tiles), 32)
    rows = math.ceil(len(tiles) / columns)
    image = np.zeros((rows * TILE, columns * TILE, 3), np.uint8)
    for index, block in enumerate(kept):
        y, x = divmod(index, columns)
        image[y * TILE:(y + 1) * TILE, x * TILE:(x + 1) * TILE] = block
    return scale, tiles, columns, image


def rgb_png(image):
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))

    height, width, _ = image.shape
    header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    rows = np.zeros((height, width * 3 + 1), np.uint8)
    rows[:, 1:] = image.reshape(height, width * 3)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header)
            + chunk(b'IDAT', zlib.compress(rows, level=3)) + chunk(b'IEND', b''))


class BakeFolder:
    def __init__(self, source, target, scene):
        self.target = Path(target)
        self.target.mkdir(parents=True, exist_ok=True)
        if any(self.target.iterdir()):
            raise ValueError('The bake output folder must be empty.')
        self.manifest = {name: scene[name] for name in
                         ('inputs', 'layout', 'page', 'pages', 'vertexPages', 'models', 'points')}
        self.manifest.update(version=1, key=uuid4().hex, layers=[])
        if scene['points'] is not None:
            source_points = Path(source) / 'points.bin'
            if source_points.stat().st_size != scene['points']['bytes'] or source_points.stat().st_size > MAX_UPLOAD:
                raise ValueError('Exported points.bin does not match the declared size.')
            shutil.copyfile(source_points, self.target / 'points.bin')

    def add(self, layer, kind, rgb, **fields):
        page = self.manifest['page']
        pages = self.manifest['pages']
        size = 2 * page if kind == 'detail' else page
        count = pages if kind == 'detail' else pages + self.manifest['vertexPages']
        if rgb.shape != (count, size, size, 3):
            raise ValueError(f'{layer} does not match the declared page layout.')
        scale, tiles, columns, image = pack_layer(rgb)
        byte_count = 0
        if image is not None:
            data = rgb_png(image)
            byte_count = len(data)
            if byte_count > MAX_UPLOAD:
                raise ValueError(f'{layer}.png exceeds the 64 MiB upload limit.')
            (self.target / f'{layer}.png').write_bytes(data)
        self.manifest['layers'].append(dict(id=layer, kind=kind, scale=scale, tiles=tiles,
                                            columns=columns, bytes=byte_count, **fields))

    def finish(self):
        pending = self.target / '.baked.json.tmp'
        pending.write_text(json.dumps(self.manifest, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')
        pending.replace(self.target / 'baked.json')
        return self.manifest


GUTTER_OFFSETS = sorted((x*x + y*y, x, y) for x in range(-2, 3) for y in range(-2, 3)
                        if 0 < x*x + y*y <= 4)


def gutter_map(coverage, charts, factor=1):
    """Find the nearest covered texel within each chart, up to two texels away."""
    _, page_height, page_width = coverage.shape
    source_pixels, destination_pixels = [], []
    for chart in charts:
        x, y, width, height = (int(v * factor) for v in chart['rect'])
        page = chart['page']
        covered = coverage[page, y:y + height, x:x + width]
        height, width = covered.shape
        filled = covered.copy()
        base = page * page_height * page_width + y * page_width + x
        for _, dx, dy in GUTTER_OFFSETS:
            if abs(dx) >= width or abs(dy) >= height:
                continue
            dest = np.s_[max(0, -dy):min(height, height - dy), max(0, -dx):min(width, width - dx)]
            source = np.s_[max(0, dy):min(height, height + dy), max(0, dx):min(width, width + dx)]
            use = covered[source] & ~filled[dest]
            rows, columns = np.nonzero(use)
            if len(rows):
                destination = base + (rows + dest[0].start) * page_width + columns + dest[1].start
                destination_pixels.append(destination)
                source_pixels.append(destination + dy * page_width + dx)
            filled[dest] |= use
    if not source_pixels:
        return np.empty(0, dtype=np.intp), np.empty(0, dtype=np.intp)
    return np.concatenate(destination_pixels), np.concatenate(source_pixels)


def fill_gutter(rgb, coverage, charts, factor=1, *, mapping=None):
    dest, source = gutter_map(coverage, charts, factor) if mapping is None else mapping
    pixels = rgb.reshape(-1, 3)
    pixels[dest] = pixels[source]


def buried_edges(triangles, buried):
    if not buried.any():
        return np.empty((0, 2), np.int64)
    edges = triangles[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
    edges = edges[np.all(edges >= 0, axis=1)]
    one_buried = buried[edges[:, 0]] != buried[edges[:, 1]]
    edges = edges[one_buried].copy()
    swap = buried[edges[:, 1]]
    edges[swap] = edges[swap, ::-1]
    return np.unique(edges, axis=0)


def repair_points(rgb, triangles, buried, *, edges=None):
    if edges is None:
        edges = buried_edges(triangles, buried)
    if len(edges):
        destinations, inverse, counts = np.unique(edges[:, 0], return_inverse=True, return_counts=True)
        sums = np.zeros((len(destinations), 3), np.float32)
        np.add.at(sums, inverse, rgb[edges[:, 1]])
        rgb[destinations] = sums / counts[:, None]


def box_blur(image, radius):
    for axis in (0, 1):
        pad = [(0, 0)] * image.ndim
        pad[axis] = (radius + 1, radius)
        running = np.cumsum(np.pad(image, pad), axis=axis, dtype=np.float64)
        head = [slice(None)] * image.ndim
        tail = head.copy()
        head[axis], tail[axis] = slice(2 * radius + 1, None), slice(None, -2 * radius - 1)
        image = ((running[tuple(head)] - running[tuple(tail)]) / (2 * radius + 1)).astype(np.float32)
    return image


def correct_surface(denoised, raw, covered, factor=1):
    """Keep denoised luminance, borrow raw chroma, and match the raw energy."""
    total_raw = total_fixed = 0.
    raw_levels, fixed_levels, regions = [], [], []
    for clean, source, mask in zip(denoised, raw, covered):
        clean[~mask] = 0
        source[~mask] = 0
        lit = source.any(axis=2) | clean.any(axis=2)
        rows, columns = np.flatnonzero(lit.any(axis=1)), np.flatnonzero(lit.any(axis=0))
        if not len(rows):
            continue
        # Zero-valued areas neither contribute energy nor need convolution.
        # Keep the blur's largest radius around the light for coverage weights.
        margin = 8 * factor
        region = np.s_[max(0, rows[0] - margin):rows[-1] + margin + 1,
                       max(0, columns[0] - margin):columns[-1] + margin + 1]
        clean, source, mask = clean[region], source[region], mask[region]
        regions.append((clean, mask))
        raw_luma = np.einsum('...c,c->...', source, LUMA)
        clean_luma = np.einsum('...c,c->...', clean, LUMA)
        diffuse = box_blur(source, 2 * factor)
        diffuse_luma = np.einsum('...c,c->...', diffuse, LUMA)
        ratio = np.divide(diffuse, diffuse_luma[..., None], out=np.ones_like(diffuse),
                          where=diffuse_luma[..., None] > 1e-10)
        wide_raw = box_blur(raw_luma, 8 * factor)
        wide_clean = box_blur(clean_luma, 8 * factor)
        gain = np.divide(wide_raw, wide_clean, out=np.ones_like(wide_raw), where=wide_clean > 1e-10)
        fixed = clean_luma * np.clip(gain, .5, 2)
        # On a locally flat raw patch, sampling noise is already negligible.
        # Keep that signal so OIDN cannot create a gradient at a chart edge.
        weight = box_blur(mask.astype(np.float32), factor)
        mean = np.divide(box_blur(raw_luma, factor), weight, out=np.zeros_like(weight), where=weight > 0)
        mean_square = np.divide(box_blur(raw_luma ** 2, factor), weight,
                                out=np.zeros_like(weight), where=weight > 0)
        variance = np.maximum(mean_square - mean ** 2, 0)
        trust_raw = np.clip(1 - variance / np.maximum(mean ** 2 * .01 ** 2, 1e-20), 0, 1)
        fixed = np.where(mask, np.where(clean_luma > 0, fixed + trust_raw * (raw_luma - fixed), raw_luma), 0)
        clean[:] = ratio * fixed[..., None]
        raw_levels.append(raw_luma[mask])
        fixed_levels.append(fixed[mask])
        total_raw += raw_levels[-1].sum(dtype=np.float64)
        total_fixed += fixed_levels[-1].sum(dtype=np.float64)
    peak_gain = None
    normalization = total_raw / total_fixed if total_fixed else 1.
    if raw_levels:
        raw_values, fixed_values = np.concatenate(raw_levels), np.concatenate(fixed_levels)
        count = min(raw_values.size, max(1, math.ceil(np.count_nonzero(covered) * .01)))
        brightest = np.argpartition(raw_values, -count)[-count:]
        top_raw = raw_values[brightest].sum(dtype=np.float64)
        top_fixed = fixed_values[brightest].sum(dtype=np.float64)
        cutoff = raw_values[brightest].min()
        if cutoff > 0 and top_fixed > 0 and abs(top_fixed * normalization / top_raw - 1) > .02:
            # Restore the bright region only when the wide pass still misses it.
            # Fade the gain through the values just below the percentile, and
            # account for that energy before scaling the rest of the layer.
            candidate = float(np.clip(top_raw / top_fixed, .5 * normalization, 2 * normalization))

            def highlights(values):
                weight = np.clip((values / cutoff - .75) * 4, 0, 1)
                return weight * weight * (3 - 2 * weight)

            peak_energy = np.sum(fixed_values * highlights(raw_values), dtype=np.float64)
            other_energy = total_fixed - peak_energy
            if other_energy > 0 and candidate * peak_energy < total_raw:
                peak_gain = candidate
                normalization = (total_raw - peak_gain * peak_energy) / other_energy
                for (image, mask), levels in zip(regions, raw_levels):
                    gain = normalization + highlights(levels) * (peak_gain - normalization)
                    image[mask] *= gain[:, None]
                total_fixed = total_raw
                top_fixed *= peak_gain
        if peak_gain is None:
            denoised *= normalization
            total_fixed *= normalization
            top_fixed *= normalization
    else:
        top_raw = top_fixed = 0.
    return dict(raw=float(total_raw), corrected=float(total_fixed), brightestRaw=float(top_raw),
                brightestCorrected=float(top_fixed), gain=float(normalization), peakGain=peak_gain)


def detail_ratio(high, low, coverage, charts):
    """Compare against the coarse texels sampled at the same UV, within each chart."""
    output = np.zeros_like(high)
    for chart in charts:
        page = chart['page']
        x, y, width, height = map(int, chart['rect'])
        coarse = low[page, y:y + height, x:x + width] @ LUMA
        rect = np.s_[page, 2*y:2*(y + height), 2*x:2*(x + width)]
        fine = high[rect] @ LUMA
        xx = np.clip(np.arange(2 * width) * .5 - .25, 0, width - 1)
        yy = np.clip(np.arange(2 * height) * .5 - .25, 0, height - 1)
        i, j = xx.astype(int), yy.astype(int)
        u, v = xx - i, (yy - j)[:, None]
        x1, y1 = np.minimum(i + 1, width - 1), np.minimum(j + 1, height - 1)
        coarse_x = coarse[:, i] * (1 - u) + coarse[:, x1] * u
        reference = coarse_x[j] * (1 - v) + coarse_x[y1] * v
        multiplier = np.divide(fine, reference, out=np.ones_like(fine), where=reference > .005)
        output[rect] = (np.clip(multiplier, 0, 2) * coverage[rect])[..., None]
    return output
