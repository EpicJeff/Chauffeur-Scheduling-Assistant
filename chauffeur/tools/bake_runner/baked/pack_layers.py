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


def repair_readback(rgb, coverage, bad_alpha=None):
    """Replace invalid channels from nearby finite, covered pixels."""
    bad_pixels = []
    count = values = 0
    for index, (page, covered) in enumerate(zip(rgb, coverage)):
        finite = np.isfinite(page)
        values += finite.size - int(np.count_nonzero(finite))
        bad = covered & ~finite.all(axis=-1)
        np.copyto(page, 0, where=~covered[..., None])
        if bad_alpha is not None:
            values += int(np.count_nonzero(bad_alpha[index]))
            bad |= covered & bad_alpha[index]
        rows, columns = np.nonzero(bad)
        bad_pixels.append((page, covered, bad, rows, columns))
        count += len(rows)
    if count and count > np.count_nonzero(coverage) * .001:
        raise ValueError(f'{count} covered texels were non-finite, above the 0.1% limit.')
    for page, covered, bad, rows, columns in bad_pixels:
        if not len(rows):
            continue
        good = covered & ~bad
        for y, x in zip(rows, columns):
            # Most repairs use a 3x3 neighborhood. Expand only for clusters.
            radius = 1
            height, width = covered.shape
            while True:
                y0, x0 = max(0, y - radius), max(0, x - radius)
                nearby = good[y0:y+radius+1, x0:x+radius+1]
                yy, xx = np.nonzero(nearby)
                if len(yy):
                    distance = (yy + y0 - y)**2 + (xx + x0 - x)**2
                    nearest = distance.argmin()
                    if distance[nearest] <= radius**2 or radius >= max(height, width):
                        donor = page[yy[nearest] + y0, xx[nearest] + x0]
                        current = page[y, x]
                        current[:] = np.where(np.isfinite(current), current, donor)
                        break
                elif radius >= max(height, width):
                    raise ValueError('A non-finite texel has no covered finite neighbour.')
                radius *= 2
    return count, values


def pack_layer(rgb, *, cap=None):
    pages, height, width, channels = rgb.shape
    if not width or not height or width % TILE or height % TILE or channels != 3:
        raise ValueError('The layer needs RGB pages with dimensions divisible by 64.')
    if any(not np.isfinite(values).all() for values in rgb):
        raise ValueError('Cannot pack a layer with non-finite light values.')
    scale = float(np.max(rgb, initial=0))
    if cap is not None:
        scale = min(scale, float(np.asarray(cap, dtype=rgb.dtype)))
    kept, tiles = [], []
    if scale == 0:
        return scale, tiles, 0, None
    across, down = width // TILE, height // TILE
    for page, values in enumerate(rgb):
        blocks = values.reshape(down, TILE, across, TILE, 3).transpose(0, 2, 1, 3, 4)
        positive = blocks.max(axis=(2, 3, 4)) > 0
        normalized = blocks[positive].astype(np.float64)
        np.clip(normalized, 0, scale, out=normalized)
        normalized /= scale
        encoded = np.floor(255 * np.sqrt(normalized) + .5).astype(np.uint8)
        lit = encoded.any(axis=(1, 2, 3))
        tiles.extend((np.flatnonzero(positive)[lit] + page * down * across).tolist())
        kept.extend(encoded[lit])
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
            raise ValueError('The bake output folder must be empty. It may contain a failed bake.')
        self.manifest = {name: scene[name] for name in
                         ('inputs', 'layout', 'page', 'pages', 'vertexPages', 'models', 'points')}
        self.manifest.update(version=1, key=uuid4().hex, layers=[])
        if scene['points'] is not None:
            source_points = Path(source) / 'points.bin'
            if source_points.stat().st_size != scene['points']['bytes'] or source_points.stat().st_size > MAX_UPLOAD:
                raise ValueError('Exported points.bin does not match the declared size.')
            shutil.copyfile(source_points, self.target / 'points.bin')

    def add(self, layer, kind, rgb, *, cap=None, **fields):
        page = self.manifest['page']
        pages = self.manifest['pages']
        size = 2 * page if kind == 'detail' else page
        count = pages if kind == 'detail' else pages + self.manifest['vertexPages']
        if rgb.shape != (count, size, size, 3):
            raise ValueError(f'{layer} does not match the declared page layout.')
        scale, tiles, columns, image = pack_layer(rgb, cap=cap)
        byte_count = 0
        if image is not None:
            data = rgb_png(image)
            byte_count = len(data)
            if byte_count > MAX_UPLOAD:
                raise ValueError(f'{layer}.png exceeds the 64 MiB upload limit.')
            (self.target / f'{layer}.png').write_bytes(data)
        self.manifest['layers'].append(dict(id=layer, kind=kind, scale=scale, tiles=tiles,
                                            columns=columns, bytes=byte_count, **fields))

    def add_empty(self, layer, kind, **fields):
        self.manifest['layers'].append(dict(id=layer, kind=kind, scale=0, tiles=[],
                                            columns=0, bytes=0, **fields))

    def finish(self):
        pending = self.target / '.baked.json.tmp'
        pending.write_text(json.dumps(self.manifest, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')
        pending.replace(self.target / 'baked.json')
        return self.manifest


GUTTER_OFFSETS = sorted((x*x + y*y, x, y) for x in range(-2, 3) for y in range(-2, 3)
                        if 0 < x*x + y*y <= 4)


def gutter_map(coverage, charts, factor=1):
    """Dilate from covered texels into their own rect and the gap around it."""
    _, page_height, page_width = coverage.shape
    by_page = {}
    for chart in charts:
        by_page.setdefault(chart['page'], []).append(tuple(int(v * factor) for v in chart['rect']))
    source_pixels, destination_pixels = [], []
    for page, rects in by_page.items():
        owners = np.zeros((page_height, page_width), np.int32)
        for owner, (x, y, width, height) in enumerate(rects, 1):
            owners[y:y + height, x:x + width] = owner
        covered = coverage[page]
        filled = covered.copy()
        for _, dx, dy in GUTTER_OFFSETS:
            dest = np.s_[max(0, -dy):min(page_height, page_height - dy),
                         max(0, -dx):min(page_width, page_width - dx)]
            source = np.s_[max(0, dy):min(page_height, page_height + dy),
                           max(0, dx):min(page_width, page_width + dx)]
            src_owner, dst_owner = owners[source], owners[dest]
            use = covered[source] & ~filled[dest] & (src_owner != 0) & ((dst_owner == 0) | (dst_owner == src_owner))
            rows, columns = np.nonzero(use)
            if len(rows):
                destination = ((page * page_height + rows + dest[0].start) * page_width
                               + columns + dest[1].start)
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


def correct_surface(denoised, raw, covered, factor=1, *, charts=None):
    """Match raw energy with gains and chroma estimated inside each chart."""
    radius = 8 * factor
    if charts is None:
        height, width = covered.shape[1:]
        charts = [dict(page=page, rect=[0, 0, width // factor, height // factor])
                  for page in range(len(covered))]
    count = int(np.count_nonzero(covered))
    stats = dict(raw=0., corrected=0., brightestRaw=0., brightestCorrected=0.,
                 residualBefore=0., gain=1., lowLimitShare=0., highLimitShare=0.,
                 largestChartResidual=0., largestResidualChartRaw=0., peakGain=None)
    if not raw.any() and not denoised.any():
        return stats

    regions = []
    for chart in charts:
        x, y, w, h = (int(v * factor) for v in chart['rect'])
        rect = np.s_[chart['page'], y:y+h, x:x+w]
        clean, source, mask = denoised[rect], raw[rect], covered[rect]
        lit = mask & (np.any(source, axis=2) | np.any(clean, axis=2))
        rows, columns = np.flatnonzero(lit.any(axis=1)), np.flatnonzero(lit.any(axis=0))
        if not len(rows):
            continue
        # Restrict convolution to the light's footprint and its blur margin.
        bounds = np.s_[max(0, rows[0]-radius):rows[-1]+radius+1,
                       max(0, columns[0]-radius):columns[-1]+radius+1]
        clean, source, mask = clean[bounds], source[bounds], mask[bounds]
        raw_levels, clean_levels = source @ LUMA, clean @ LUMA
        raw_sum = raw_levels.sum(dtype=np.float64)
        clean_sum = clean_levels.sum(dtype=np.float64)
        regions.append((clean, source, mask, raw_levels, clean_levels, raw_sum, clean_sum))

    raw_total = sum(region[-2] for region in regions)
    clean_total = sum(region[-1] for region in regions)
    overall = raw_total / clean_total if clean_total else 1.
    before_total = 0.
    low_limited = high_limited = 0
    chart_totals, highlights = [], []
    for clean, source, mask, raw_levels, clean_levels, raw_sum, clean_sum in regions:
        pixels = np.count_nonzero(mask)
        if pixels <= (2 * radius + 1)**2:
            # A prior equivalent to 64 covered texels at the same sample
            # count suppresses the gain of tiny charts with noisy sums.
            weight = pixels / (pixels + 64)
            local = raw_sum / clean_sum if clean_sum else overall
            gain = np.full(mask.shape, overall + weight * (local - overall), np.float32)
            chroma = source.sum(axis=(0, 1), dtype=np.float64)
            luma = chroma @ LUMA
            ratio = chroma / luma if luma > 1e-10 else np.ones(3)
        else:
            wide_raw = box_blur(raw_levels, radius)
            wide_clean = box_blur(clean_levels, radius)
            gain = np.divide(wide_raw, wide_clean, out=np.full_like(wide_raw, overall), where=wide_clean > 1e-10)
            chroma = box_blur(source, 2 * factor)
            luma = chroma @ LUMA
            ratio = np.divide(chroma, luma[..., None], out=np.ones_like(chroma), where=luma[..., None] > 1e-10)
        low_limited += int(np.count_nonzero(mask & (gain <= .5)))
        high_limited += int(np.count_nonzero(mask & (gain >= 2)))
        fixed = clean_levels * np.clip(gain, .5, 2)
        # If denoising erased a signal, recover it from a local covered mean.
        # This path never puts individual raw samples back into the image.
        if np.any((clean_levels <= 0) & (raw_levels > 0)):
            density = box_blur(mask.astype(np.float32), radius)
            estimate = np.divide(box_blur(raw_levels, radius), density,
                                 out=np.zeros_like(raw_levels), where=density > 0)
            missing = (clean_levels <= 0) & mask
            fixed[missing] = estimate[missing]
        fixed[~mask] = 0
        clean[:] = ratio * fixed[..., None]
        fixed_sum = fixed.sum(dtype=np.float64)
        before_total += fixed_sum
        chart_totals.append((raw_sum, fixed_sum))
        highlights.append((clean_levels[mask], raw_levels[mask], fixed[mask]))

    gain = raw_total / before_total if before_total else 1.
    overall_gain = gain
    peak_gain = None
    brightest_raw = brightest_fixed = 0.
    if highlights:
        levels, reference, fixed = (np.concatenate(parts) for parts in zip(*highlights))
        n = min(len(levels), max(1, math.ceil(count * .01)))
        best = np.argpartition(levels, -n)[-n:]
        cutoff = levels[best].min()
        brightest_raw = reference[best].sum(dtype=np.float64)
        peak_sum = fixed[best].sum(dtype=np.float64)
        brightest_fixed = peak_sum * gain
        if cutoff > 0 and brightest_raw > 0 and peak_sum > 0 and abs(brightest_fixed / brightest_raw - 1) > .03:
            # Choose the peak and its fade in the original denoised image.
            # Widen the raw estimate for a peak with few samples, using the
            # same smooth rank, so a noisy texel cannot set the peak gain.
            def peak_weight(values):
                weight = np.clip((values / cutoff - .75) * 4, 0, 1)
                return weight * weight * (3 - 2 * weight)

            target = brightest_raw
            if n < 64:
                target = reference[levels >= .98 * cutoff].mean(dtype=np.float64) * n
            candidate = float(np.clip(target / peak_sum, .5 * gain, 2 * gain))
            peak_energy = np.sum(fixed * peak_weight(levels), dtype=np.float64)
            other_energy = before_total - peak_energy
            if other_energy > before_total * .01 and candidate * peak_energy < raw_total:
                peak_gain = candidate
                overall_gain = (raw_total - peak_gain * peak_energy) / other_energy
                brightest_fixed = peak_sum * peak_gain
                for i, (clean, _, mask, _, clean_rank, raw_sum, _) in enumerate(regions):
                    weight = peak_weight(clean_rank)
                    clean *= (overall_gain + weight * (peak_gain - overall_gain))[..., None]
                    chart_totals[i] = raw_sum, float((clean @ LUMA)[mask].sum(dtype=np.float64))
    if peak_gain is None:
        for clean, *_ in regions:
            clean *= gain
        chart_totals = [(ref, fixed * gain) for ref, fixed in chart_totals]
    corrected = sum(fixed for _, fixed in chart_totals)
    largest_residual, chart_reference = max(((abs(fixed / ref - 1), ref)
                                             for ref, fixed in chart_totals if ref > 0), default=(0., 0.))
    return dict(raw=float(raw_total), corrected=float(corrected),
                brightestRaw=float(brightest_raw), brightestCorrected=float(brightest_fixed),
                residualBefore=float(before_total / raw_total - 1) if raw_total else 0.,
                gain=float(overall_gain), peakGain=peak_gain, lowLimitShare=low_limited / max(count, 1),
                highLimitShare=high_limited / max(count, 1),
                largestChartResidual=float(largest_residual), largestResidualChartRaw=float(chart_reference))


def detail_ratio(high, low, coverage, charts, *, clamp=True):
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
        multiplier = np.clip(multiplier, 0, 2 if clamp else None)
        output[rect] = (multiplier * coverage[rect])[..., None]
    return output
