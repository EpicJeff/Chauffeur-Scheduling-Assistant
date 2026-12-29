"""Process linear light arrays and write the Baked viewer's version 1 format."""
from functools import lru_cache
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
# Keep imperceptible lamp tails from exhausting the viewer's decoded tile store.
LAMP_TILE_MIN_PEAK = 1e-4


def check_readback_limit(count, coverage):
    if count and count > np.count_nonzero(coverage) * .001:
        raise ValueError(f'{count} covered texels were non-finite, above the 0.1% limit.')


def repair_readback(rgb, coverage, bad_alpha=None, *, charts=(), factor=1, check_limit=True):
    """Replace invalid channels, preferring finite, covered pixels in the same chart."""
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
    if check_limit:
        check_readback_limit(count, coverage)
    for index, (page, covered, bad, rows, columns) in enumerate(bad_pixels):
        if not len(rows):
            continue
        good = covered & ~bad
        height, width = covered.shape
        rects = [tuple(int(v * factor) for v in chart['rect']) for chart in charts if chart['page'] == index]
        for y, x in zip(rows, columns):
            own_chart = next(((left, top, left + w, top + h) for left, top, w, h in rects
                              if left <= x < left + w and top <= y < top + h), None)
            donor = nearest_donor(page, good, y, x, own_chart) if own_chart is not None else None
            if donor is None:
                donor = nearest_donor(page, good, y, x, (0, 0, width, height))
            if donor is None:
                raise ValueError('A non-finite texel has no covered finite neighbour.')
            current = page[y, x]
            current[:] = np.where(np.isfinite(current), current, donor)
    return count, values


def nearest_donor(page, good, y, x, bounds):
    left, top, right, bottom = bounds
    radius = 1
    limit = max(right - left, bottom - top)
    # Most repairs use a 3x3 neighborhood. Expand only for clusters.
    while True:
        y0, x0 = max(top, y - radius), max(left, x - radius)
        nearby = good[y0:min(bottom, y + radius + 1), x0:min(right, x + radius + 1)]
        yy, xx = np.nonzero(nearby)
        if len(yy):
            distance = (yy + y0 - y)**2 + (xx + x0 - x)**2
            nearest = distance.argmin()
            if distance[nearest] <= radius**2 or radius >= limit:
                coords = yy[nearest] + y0, xx[nearest] + x0
                return coords if page is None else page[coords]
        if radius >= limit:
            return None
        radius *= 2


def clip_layer(rgb, cap):
    clipped = 0
    for page in rgb:
        clipped += int(np.count_nonzero(np.max(page, axis=-1) > cap))
        np.minimum(page, cap, out=page)
    return clipped


def pack_layer(rgb, power=2, *, dither=None, min_peak=None):
    if dither is None:
        dither = power != 2
    rng = np.random.default_rng(0) if dither else None
    pages, height, width, channels = rgb.shape
    if not width or not height or width % TILE or height % TILE or channels != 3:
        raise ValueError('The layer needs RGB pages with dimensions divisible by 64.')
    if any(not np.isfinite(values).all() for values in rgb):
        raise ValueError('Cannot pack a layer with non-finite light values.')
    scale = float(np.max(rgb, initial=0))
    kept, tiles = [], []
    if scale == 0:
        return scale, tiles, 0, None
    across, down = width // TILE, height // TILE
    for page, values in enumerate(rgb):
        blocks = values.reshape(down, TILE, across, TILE, 3).transpose(0, 2, 1, 3, 4)
        peaks = blocks.max(axis=(2, 3, 4))
        positive = peaks > 0
        normalized = blocks[positive].astype(np.float64)
        np.clip(normalized, 0, scale, out=normalized)
        normalized /= scale
        codes = 255 * (np.sqrt(normalized) if power == 2 else normalized**(1 / power))
        offset = rng.random((*codes.shape[:-1], 1)) if rng is not None else .5
        encoded = np.floor(codes + offset).astype(np.uint8)
        if rng is not None:
            # Keep a tile that ordinary rounding would retain. Use the same
            # offset for all channels, including at its brightest texel.
            for block in np.flatnonzero(~encoded.any(axis=(1, 2, 3)) & (codes.max(axis=(1, 2, 3)) >= .5)):
                peak = np.unravel_index(codes[block].argmax(), codes[block].shape)[:2]
                encoded[(block, *peak)] = np.floor(codes[(block, *peak)] + .5)
        lit = encoded.any(axis=(1, 2, 3))
        if min_peak is not None:
            # Consume the same dither stream even for tiles we will discard.
            lit &= peaks[positive] >= min_peak
        tiles.extend((np.flatnonzero(positive)[lit] + page * down * across).tolist())
        kept.extend(encoded[lit])
    if not tiles:
        return 0, tiles, 0, None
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
        if 'pointRule' in scene:
            self.manifest['pointRule'] = scene['pointRule']
        if 'fillRule' in scene:
            self.manifest['fillRule'] = scene['fillRule']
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
        scale, tiles, columns, image = pack_layer(rgb, fields.get('power', 2), dither='power' in fields,
                                                   min_peak=LAMP_TILE_MIN_PEAK if kind == 'lamp' else None)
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


def uv_double_area(triangles):
    triangles = np.asarray(triangles)
    ab, ac = np.moveaxis(triangles[..., 1:, :] - triangles[..., :1, :], -2, 0)
    return np.abs(ab[..., 0] * ac[..., 1] - ab[..., 1] * ac[..., 0])


def receiver_copy_map(copies, charts, coverage, factor, *, keep_env_shares=False):
    """Map destination texel centres to covered source texels at the same location."""
    if not copies:
        return coverage, None
    size = coverage.shape[1]
    assigned = coverage.copy()
    by_id = {chart['id']: chart for chart in charts}
    destinations, sources, weights, shares = [], [], [], []

    def transfers():
        yield from ((row, False) for row in copies)
        empty = set()
        for target_id in {row[0] for row in copies}:
            chart = by_id[target_id]
            x, y, w, h = (int(v * factor) for v in chart['rect'])
            if not assigned[chart['page'], y:y+h, x:x+w].any():
                empty.add(target_id)
        # A seeded hairline can straddle two fine texel centres. Give only
        # otherwise empty charts edge samples within the texel's footprint.
        yield from ((row, True) for row in copies if row[0] in empty)

    for (target_id, source_id, target_uv, source_uv, *env_share), seed in transfers():
        target, source = by_id[target_id], by_id[source_id]
        target_uv, source_uv = (np.array(uv).reshape(3, 2) * size for uv in (target_uv, source_uv))
        a, b, c = target_uv
        matrix = np.stack([b-a, c-a], axis=1)
        has_area = uv_double_area(target_uv) >= 1e-9
        if not has_area and not seed:
            continue
        lower = np.array(target['rect'][:2]) * factor
        upper = lower + np.array(target['rect'][2:]) * factor
        first = np.maximum(lower, np.ceil(target_uv.min(axis=0) - (.999999 if seed else .5)).astype(int))
        stop = np.minimum(upper, np.floor(target_uv.max(axis=0) - (0 if seed else .5)).astype(int) + 1)
        if np.any(first >= stop):
            continue
        y, x = np.mgrid[first[1]:stop[1], first[0]:stop[0]].reshape(2, -1)
        centers = np.column_stack([x, y]) + .5
        if has_area:
            uv = (centers - a) @ np.linalg.inv(matrix).T
            barycentric = np.column_stack([1 - uv.sum(axis=1), uv])
            inside = (barycentric >= -1e-6).all(axis=1)
        else:
            barycentric = np.zeros((len(centers), 3))
            inside = np.zeros(len(centers), bool)
        if seed:
            nearest = np.where(inside, 0., np.inf)
            for i, j in ((0, 1), (1, 2), (2, 0)):
                start = target_uv[i]
                edge = target_uv[j] - start
                length_squared = edge @ edge
                along = (np.clip((centers - start) @ edge / length_squared, 0, 1)
                         if length_squared > 0 else np.zeros(len(centers)))
                distance = np.square(centers - start - along[:, None] * edge).sum(axis=1)
                closer = distance < nearest
                nearest[closer] = distance[closer]
                barycentric[closer] = 0
                barycentric[closer, i] = 1 - along[closer]
                barycentric[closer, j] = along[closer]
            inside = nearest <= .5
        keep = inside & ~assigned[target['page'], y, x]
        x, y = x[keep], y[keep]
        if not len(x):
            continue
        sample = barycentric[keep] @ source_uv - .5
        base = np.floor(sample).astype(int)
        u, v = (sample - base).T
        sx, sy = (base[:, None, :] + [[0, 0], [1, 0], [0, 1], [1, 1]]).transpose(2, 0, 1)
        weight = np.column_stack([(1-u)*(1-v), u*(1-v), (1-u)*v, u*v])
        left, bottom, width, height = (int(v * factor) for v in source['rect'])
        right, top = left + width, bottom + height
        sx = np.clip(sx, left, right - 1)
        sy = np.clip(sy, bottom, top - 1)
        source_page = source['page']
        weight *= coverage[source_page, sy, sx]
        for row in np.flatnonzero(weight.sum(axis=1) == 0):
            px, py = sample[row]
            x0, y0 = max(left, math.ceil(px - 4)), max(bottom, math.ceil(py - 4))
            x1, y1 = min(right, math.floor(px + 4) + 1), min(top, math.floor(py + 4) + 1)
            yy, xx = np.nonzero(coverage[source_page, y0:max(y0, y1), x0:max(x0, x1)])
            if len(yy):
                distances = (xx + x0 - px)**2 + (yy + y0 - py)**2
                nearest = distances.argmin()
                if distances[nearest] <= 16:
                    sy[row, 0], sx[row, 0] = yy[nearest] + y0, xx[nearest] + x0
                    weight[row, 0] = 1
        total = weight.sum(axis=1)
        valid = total > 0
        x, y = x[valid], y[valid]
        assigned[target['page'], y, x] = True
        destinations.append((target['page'] * size + y) * size + x)
        sources.append((source_page * size + sy[valid]) * size + sx[valid])
        weights.append((weight[valid] / total[valid, None]).astype(np.float32))
        if keep_env_shares:
            shares.append(np.full(len(x), env_share[0] if env_share else 1, dtype=np.float32))
    mapping = tuple(np.concatenate(rows) for rows in (destinations, sources, weights)) if destinations else None
    if mapping is not None and shares:
        mapping += (np.concatenate(shares),)
    return assigned, mapping


def copy_receivers(rgb, mapping):
    if mapping is not None:
        destination, source, weights = mapping[:3]
        flat = rgb.reshape(-1, 3)
        flat[destination] = np.einsum('ijk,ij->ik', flat[source], weights)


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


@lru_cache(maxsize=256)
def window_edges(length, radius):
    centers = np.arange(length)
    return np.maximum(centers - radius, 0), np.minimum(centers + radius + 1, length)


def sum_along(image, radius, axis):
    rows = np.swapaxes(image, 0, axis)
    length = len(rows)
    if length <= radius + 1:
        sums = np.broadcast_to(rows.sum(axis=0, dtype=np.float64), rows.shape)
    else:
        running = np.empty((length + 1, *rows.shape[1:]), np.float64)
        running[0] = 0
        np.cumsum(rows, axis=0, dtype=np.float64, out=running[1:])
        sums = np.empty_like(running[1:])
        full = length - radius - 1
        sums[:full] = running[radius + 1:length]
        sums[full:] = running[length]
        sums[radius + 1:] -= running[1:length - radius]
    return np.swapaxes(sums, 0, axis)


def box_sum(image, radius):
    return sum_along(sum_along(image, radius, 0), radius, 1)


def edge_sums(moments, lines, offsets, radii):
    running = np.empty((moments.shape[0], moments.shape[1] + 1, moments.shape[2]), np.float64)
    running[:, 0] = 0
    np.cumsum(moments, axis=1, dtype=np.float64, out=running[:, 1:])
    sums = []
    for radius in radii:
        first, stop = window_edges(moments.shape[1], radius)
        sums.append(running[lines, stop[offsets]] - running[lines, first[offsets]])
    return sums


def correct_boundary(clean, raw, mask, radius):
    """Correct a batch of equal-sized charts, keeping each side's sums separate."""
    raw_levels, clean_levels = raw @ LUMA, clean @ LUMA
    # Empty charts cannot have a depressed edge or a positive raw residual.
    # Skip their strips while returning the same luma arrays to the caller.
    lit_charts = raw_levels.any(axis=(1, 2)) & clean_levels.any(axis=(1, 2))
    if not lit_charts.any():
        return raw_levels, clean_levels, lit_charts
    mask = mask & lit_charts[:, None, None]
    chart_padding = ((0, 0), (1, 1), (1, 1))
    padded = np.pad(mask, chart_padding)
    residual = raw_levels - clean_levels
    corrections = np.zeros_like(clean_levels)
    levels = np.pad(clean_levels, chart_padding)
    interior = np.pad(mask & padded[:, :-2, 1:-1] & padded[:, 2:, 1:-1]
                      & padded[:, 1:-1, :-2] & padded[:, 1:-1, 2:], chart_padding)
    for adjacent, dy, dx in ((padded[:, :-2, 1:-1], 1, 0),
                             (padded[:, 2:, 1:-1], -1, 0),
                             (padded[:, 1:-1, :-2], 0, 1),
                             (padded[:, 1:-1, 2:], 0, -1)):
        edge = mask & ~adjacent
        chart, yy, xx = np.nonzero(edge)
        iy, ix = yy + 1 + dy, xx + 1 + dx
        inward = levels[chart, iy, ix]
        # At a corner, prefer the darker of any interior diagonal neighbours
        # when the straight inward neighbour is still on the border.
        left = (chart, iy - dx, ix - dy)
        right = (chart, iy + dx, ix + dy)
        diagonals = np.minimum(np.where(interior[left], levels[left], np.inf),
                               np.where(interior[right], levels[right], np.inf))
        inward = np.where(~interior[chart, iy, ix] & np.isfinite(diagonals), diagonals, inward)
        depressed = clean_levels[chart, yy, xx] < .97 * inward
        chart, yy, xx = chart[depressed], yy[depressed], xx[depressed]
        if not len(chart):
            continue

        # Each strip is one row or column of one chart. Prefix sums start
        # afresh on every strip, including where atlas rectangles touch.
        rows, offsets = (yy, xx) if dy else (xx, yy)
        length = mask.shape[1 if dy else 2]
        lines = chart * length + rows
        unique, index = np.unique(lines, return_inverse=True)
        owners, across = np.divmod(unique, length)
        strip = (owners, across, slice(None)) if dy else (owners, slice(None), across)
        border = edge[strip]
        values = residual[strip]
        raw_edge, clean_edge = raw_levels[strip], clean_levels[strip]
        moments = np.stack((values, values**2, raw_edge, clean_edge, border, clean_edge**2, raw_edge**2),
                           axis=-1) * border[..., None]
        near, wide, short = edge_sums(moments, index, offsets, (radius, 4 * radius, 2))
        wide_clean, wide_count, wide_square = wide[:, 3:6].T
        # Pool more raw samples along a level edge. Keep the short window
        # where the wider one would pool across changes in the denoised light.
        flat = wide_square * wide_count <= 1.0025 * wide_clean**2
        delta, square, incoming, outgoing, count = np.where(flat[:, None], wide, near)[:, :5].T
        count = np.maximum(count, 1)
        error = np.sqrt(np.maximum(0, square - delta**2 / count))
        missing = np.maximum(0, delta - error)
        # Require a clear systematic loss. Use local denoised contrast when
        # scaling, and leave raw-dark pixels on the shadow side of an edge.
        raw_mean, clean_mean = incoming / count, outgoing / count
        short_raw, short_count, short_square = short[:, [2, 4, 6]].T
        short_error = np.sqrt(np.maximum(0, short_square - short_raw**2 / np.maximum(short_count, 1)))
        affected = (missing > .03 * incoming) & (short_raw + 2 * short_error >= .4 * raw_mean * short_count)
        pixels = (chart, yy, xx)
        strength = np.divide(clean_levels[pixels], clean_mean, out=np.ones_like(clean_mean),
                             where=clean_mean > 1e-10)
        gain = np.where(affected, missing / count * np.clip(strength, .5, 2.), 0)
        corrections[pixels] = np.maximum(corrections[pixels], gain)

    changed = corrections.any(axis=(1, 2))
    if changed.any():
        # Preserve the original chroma round trip on the whole changed chart.
        raw_luma = raw_levels[changed, ..., None]
        clean_luma = clean_levels[changed, ..., None]
        source = raw[changed]
        ratio = np.divide(source, raw_luma, out=np.ones_like(source), where=raw_luma > 0)
        np.divide(clean[changed], clean_luma, out=ratio, where=clean_luma > 0)
        clean[changed] = (clean_luma + corrections[changed, ..., None]) * ratio
        clean_levels += corrections
    return raw_levels, clean_levels, changed


def boundary_batches(denoised, raw, covered, rects, radius):
    by_page = {}
    for index, (page, y, x) in enumerate(rects):
        by_page.setdefault(page, []).append((index, y, x))

    sizes = {}
    for page, regions in by_page.items():
        occupied = np.zeros_like(covered[page])
        overlap = False
        for _, y, x in regions:
            section = occupied[y, x]
            overlap |= section.any()
            section[:] = True

        if overlap:
            # Keep sequential updates for callers with overlapping rectangles.
            for index, y, x in regions:
                rect = np.s_[page:page + 1, y, x]
                incoming, outgoing, _ = correct_boundary(denoised[rect], raw[rect], covered[rect], radius)
                yield index, incoming[0], outgoing[0]
            continue

        for index, y, x in regions:
            height, width = occupied[y, x].shape
            if height and width:
                # Padding with uncovered texels combines uncommon chart sizes
                # into a handful of batches without joining their strips.
                shape = 1 << (height - 1).bit_length(), 1 << (width - 1).bit_length()
                sizes.setdefault(shape, []).append((index, page, y.start, x.start, height, width))

    for (height, width), group in sizes.items():
        # Bound the working arrays for large groups and doubled layouts.
        batch = max(1, 262144 // (height * width))
        rows, columns = np.arange(height)[None, :, None], np.arange(width)[None, None, :]
        for start in range(0, len(group), batch):
            indices, pages, tops, lefts, heights, widths = np.array(group[start:start + batch]).T
            yy = np.minimum(tops[:, None, None] + rows, covered.shape[1] - 1)
            xx = np.minimum(lefts[:, None, None] + columns, covered.shape[2] - 1)
            pages = pages[:, None, None]
            inside = (rows < heights[:, None, None]) & (columns < widths[:, None, None])
            clean, source = denoised[pages, yy, xx], raw[pages, yy, xx]
            clean[~inside] = source[~inside] = 0
            incoming, outgoing, changed = correct_boundary(clean, source, inside & covered[pages, yy, xx], radius)
            chart, y, x = np.nonzero(inside & changed[:, None, None])
            denoised[pages[chart, 0, 0], yy[chart, y, 0], xx[chart, 0, x]] = clean[chart, y, x]
            for index, h, w, src, dst in zip(indices, heights, widths, incoming, outgoing):
                yield index, src[:h, :w], dst[:h, :w]


def supported_delta(delta, error, threshold=2):
    """Fade in a correction over two standard errors above the evidence threshold."""
    scale = np.maximum(error, 1e-12)
    weight = np.clip((np.abs(delta) / scale - threshold) / 2, 0, 1)
    return delta * weight**2 * (3 - 2 * weight)


def supported_total(delta, error):
    weight = min(1., max(0., (abs(delta) / max(error, 1e-12) - 2) / 2))
    return delta * weight**2 * (3 - 2 * weight)


def whole_chart_gain(clean, residual, clean_sum, delta, variance, count):
    """Use an energy gain, with a contrast fit where the chart supports one."""
    if clean_sum <= 1e-10:
        return np.ones_like(clean)
    mean = clean_sum / count
    contrast = max(0., np.einsum('ij,ij->', clean, clean, dtype=np.float64) - clean_sum * mean)
    slope_delta = 0.
    has_contrast = contrast > 1e-6 * clean_sum * mean
    if has_contrast:
        covariance = np.einsum('ij,ij->', residual, clean, dtype=np.float64) - delta * mean
        scatter = max(0., variance - covariance**2 / contrast)
        error = math.sqrt(scatter * contrast / max(count - 2, 1))
        # Compare the fitted slope with the proportional energy change. The
        # contrast term has zero sum, so it cannot change the chart's total.
        slope_delta = supported_total(covariance - delta / clean_sum * contrast, error) / contrast
        slope = slope_delta + delta / clean_sum
        variance = max(0., variance - slope * (2 * covariance - slope * contrast))
    gain = np.full_like(clean, 1 + supported_total(delta, math.sqrt(variance)) / clean_sum)
    if slope_delta:
        offset = np.where(clean > 0, clean - mean, 0)
        gain += np.divide(slope_delta * offset, clean, out=np.zeros_like(clean), where=clean > 0)
    if has_contrast:
        # A dark strip can carry a different residual from the bright chart.
        dark = (clean > 0) & (clean < .25 * mean)
        if dark.any():
            dark_clean, dark_residual = clean[dark], residual[dark]
            dark_delta = dark_residual.sum(dtype=np.float64)
            error = math.sqrt(max(0., dark_residual @ dark_residual - dark_delta**2 / len(dark_clean)))
            dark_gain = 1 + supported_total(dark_delta, error) / dark_clean.sum(dtype=np.float64)
            weight = np.clip(2 - 8 * dark_clean / mean, 0, 1)
            gain[dark] += weight**2 * (3 - 2 * weight) * (dark_gain - gain[dark])
    return gain


def window_gain(residual, clean_levels, mask, radius, relative_variance):
    """Estimate the local luma gain, allowing the window to span a light or shadow edge."""
    moments = np.stack((residual, residual**2, clean_levels, clean_levels**2,
                        residual * clean_levels, mask), axis=-1)
    lit = mask & (clean_levels > 1e-10)
    levels = clean_levels[lit]
    delta, square, clean, clean_square, cross, count = box_sum(moments, radius)[lit].T
    count = np.maximum(count, 1)
    window_variance = np.maximum(0, square - delta**2 / count)
    contrast = np.maximum(0, clean_square - clean**2 / count)
    covariance = cross - delta * clean / count
    has_contrast = contrast > 1e-6 * clean_square
    slope = np.divide(covariance, contrast, out=np.zeros_like(covariance), where=has_contrast)
    # An unlucky window can miss rare bright samples and appear both dark
    # and quiet. Use the chart's relative noise as a floor at its local light.
    noise_floor = relative_variance * clean_square
    degrees = np.maximum(count - 2, 1)
    scatter = np.maximum(noise_floor, window_variance - slope * covariance)
    slope_error = np.sqrt(scatter * contrast / degrees)
    slope = np.divide(supported_delta(covariance, slope_error, 2.75), contrast,
                      out=np.zeros_like(slope), where=has_contrast)

    offset = levels - clean / count
    scatter = np.maximum(noise_floor, window_variance - slope * covariance)
    error = np.sqrt(scatter / (degrees * count))
    correction = supported_delta(delta / count + slope * offset, error, 2.75)
    gain = np.ones_like(clean_levels)
    gain[lit] += correction / levels
    return gain


def surface_gain(raw_levels, clean_levels, mask, radius, small_weight, raw_sum, clean_sum, pixels):
    """Blend the chart fit with a window fit on the remaining chart residual."""
    residual = raw_levels - clean_levels
    delta = raw_sum - clean_sum
    variance = max(0., np.einsum('ij,ij->', residual, residual, dtype=np.float64) - delta**2 / pixels)
    if small_weight:
        whole_gain = whole_chart_gain(clean_levels, residual, clean_sum, delta, variance, pixels)
        if small_weight == 1:
            return whole_gain
    chart_delta = supported_total(delta, math.sqrt(variance)) if clean_sum > 1e-10 else 0.
    chart_gain = 1 + chart_delta / clean_sum if chart_delta else 1.
    scaled = clean_levels
    if chart_gain != 1:
        scaled = clean_levels * chart_gain
        residual = raw_levels - scaled
    clean_square_sum = np.einsum('ij,ij->', scaled, scaled, dtype=np.float64)
    relative_variance = variance / clean_square_sum if clean_square_sum > 0 else 0.
    gain = window_gain(residual, scaled, mask, radius, relative_variance)
    if chart_gain != 1:
        # Keep a supported chart total from being counted again where the
        # residual window fit is asymmetric (for example along a chart rim).
        window_delta = np.einsum('ij,ij->', scaled, gain, dtype=np.float64) - clean_sum * chart_gain
        total_weight = chart_delta / delta
        gain -= total_weight * window_delta / (clean_sum * chart_gain)
    gain *= chart_gain
    if small_weight:
        gain += small_weight * (whole_gain - gain)
    return gain


def correct_color(clean, source, clean_levels, raw_levels, mask, fixed, gain):
    """Correct chroma in place at the luma set by the surface gain."""
    lit = mask & (clean_levels > 0)
    if lit.any():
        # Centre the raw first and second moments on the chart chroma to
        # avoid cancellation on nearly uniform charts.
        color_levels = np.where(mask, raw_levels, 0)
        raw_rgb = np.where(mask[..., None], source, 0)
        # The cap of 8 was tuned on bright coloured outliers. Keep uncapped
        # raw light available for the refill of missing denoised texels.
        cap = 8 * clean_levels
        outliers = np.nonzero(lit & (color_levels > cap))
        if outliers[0].size:
            outlier_levels = color_levels[outliers]
            capped = np.minimum(outlier_levels, cap[outliers])
            raw_rgb[outliers] *= (capped / outlier_levels)[:, None]
            color_levels[outliers] = capped
        raw_energy = color_levels.sum(dtype=np.float64)
        center = (raw_rgb.sum(axis=(0, 1), dtype=np.float64) / max(raw_energy, 1e-30)).astype(source.dtype)
        raw_delta = raw_rgb - color_levels[..., None] * center
        square = np.einsum('ijc,ijc->ij', raw_delta, raw_delta)
        square = np.divide(square, color_levels, out=square, where=color_levels > 0)
        moments = np.dstack((raw_delta, square, color_levels, color_levels**2))
        local = box_sum(moments, 2)
        energy = local[..., 4]
        supported = lit & (energy > 0)
        local = local[supported]
        local_energy = local[:, 4]
        raw_offset = local[:, :3] / local_energy[:, None]
        offset_square = np.einsum('ij,ij->i', raw_offset, raw_offset)
        scatter = np.maximum(0, local[:, 3] / local_energy - offset_square)
        # The weighted mean has fewer effective samples when a few bright
        # paths carry most of the light in the window.
        samples = np.divide(local_energy**2, local[:, 5], out=np.ones_like(local_energy), where=local[:, 5] > 0)
        raw_error = scatter / np.maximum(samples - 1, 1)

        # Pool the 5 x 5 estimates when their differences are explained by
        # sampling noise. Keep detail where the data resolves spatial chroma.
        # The 1.25 noise allowance, bias factor 3 and blend allowance 8 were
        # tuned on noisy colour spots, edges, white drift and reference bakes.
        spatial_scatter = np.sum(offset_square * local_energy, dtype=np.float64)
        spatial_noise = np.sum(raw_error * local_energy, dtype=np.float64)
        detail = max(0., spatial_scatter - 1.25 * spatial_noise) / max(spatial_scatter, 1e-30)
        raw_chroma = center + detail * raw_offset
        chart_error = spatial_noise / max(np.sum(local_energy, dtype=np.float64), 1e-30)
        if len(local_energy):
            mean_count = box_sum(mask, 2)[supported].mean()
            chart_error *= mean_count / max(mean_count, len(local_energy))
        pooled_error = chart_error + np.maximum(0, offset_square - 3 * raw_error)
        raw_error = detail**2 * raw_error + (1 - detail)**2 * pooled_error

        delta = raw_chroma - clean[supported] / clean_levels[supported, None]
        disagreement = np.einsum('ij,ij->i', delta, delta)
        # Allow for noise-estimate fluctuations in a single window.
        denoised_error = np.maximum(0, disagreement - 8 * raw_error)
        weight = denoised_error / np.maximum(denoised_error + raw_error, 1e-12)
        clean *= np.where(lit, gain, 0)[..., None]
        clean[supported] += (fixed[supported] * weight)[:, None] * delta
    else:
        clean.fill(0)

    missing = mask & ~lit & (raw_levels > 0)
    if missing.any():
        rgb = box_sum(np.where(mask[..., None], source, 0), 2)[missing]
        density = box_sum(mask, 2)[missing]
        fixed[missing] = (rgb @ LUMA) / density
        clean[missing] = rgb / density[:, None]


def correct_surface(denoised, raw, covered, factor=1, *, charts=None):
    """Correct statistically supported differences in energy and colour within charts."""
    radius = 8 * factor
    window_area = (2 * radius + 1)**2
    if charts is None:
        height, width = covered.shape[1:]
        charts = [dict(page=page, rect=[0, 0, width // factor, height // factor])
                  for page in range(len(covered))]

    rects, areas = [], []
    for chart in charts:
        x, y, w, h = (int(v * factor) for v in chart['rect'])
        rects.append(np.s_[chart['page'], y:y+h, x:x+w])
        areas.append(w * h)
    ordered = [None] * len(rects)
    for index, raw_levels, clean_levels in boundary_batches(denoised, raw, covered, rects, radius):
        rect = rects[index]
        clean, source, mask = denoised[rect], raw[rect], covered[rect]
        if areas[index] > window_area:
            lit = mask & ((raw_levels != 0) | (clean_levels != 0))
            rows, columns = np.flatnonzero(lit.any(axis=1)), np.flatnonzero(lit.any(axis=0))
            if not len(rows):
                continue
            # Restrict convolution to the light's footprint and its blur margin.
            bounds = np.s_[max(0, rows[0]-radius):rows[-1]+radius+1,
                           max(0, columns[0]-radius):columns[-1]+radius+1]
            clean, source, mask = clean[bounds], source[bounds], mask[bounds]
            raw_levels, clean_levels = raw_levels[bounds], clean_levels[bounds]
        raw_sum = raw_levels.sum(dtype=np.float64)
        clean_sum = clean_levels.sum(dtype=np.float64)
        if raw_sum == clean_sum == 0:
            continue
        # Keep only lit regions' luma, so later passes do not retain padded batches.
        ordered[index] = (clean, source, mask, raw_levels.copy(), clean_levels.copy(), raw_sum, clean_sum)

    regions = [region for region in ordered if region is not None]

    raw_total = sum(region[-2] for region in regions)
    clean_total = sum(region[-1] for region in regions)
    corrected_total = low_energy = high_energy = low_max = 0.
    low_count = 0
    chart_totals, highlights = [], []
    for clean, source, mask, raw_levels, clean_levels, raw_sum, clean_sum in regions:
        if raw_sum <= 0:
            clean.fill(0)
            continue
        pixels = np.count_nonzero(mask)
        small_weight = min(1., max(0., 2 - pixels / window_area))
        gain = surface_gain(raw_levels, clean_levels, mask, radius, small_weight, raw_sum, clean_sum, pixels)
        limited_gain = np.clip(gain, .5, 2)
        fixed = clean_levels * limited_gain
        low = mask & (gain <= .5)
        low_pixels = np.count_nonzero(low)
        if low_pixels:
            low_count += low_pixels
            low_energy += clean_levels[low].sum(dtype=np.float64)
            low_max = max(low_max, np.max(clean_levels, where=low, initial=0))
        high_energy += np.sum(clean_levels, where=mask & (gain >= 2), dtype=np.float64)
        correct_color(clean, source, clean_levels, raw_levels, mask, fixed, limited_gain)
        fixed_sum = fixed.sum(dtype=np.float64)
        corrected_total += fixed_sum
        chart_totals.append((abs(fixed_sum - raw_sum), raw_sum))
        highlights.append((raw_levels[mask], fixed[mask]))

    brightest_raw = brightest_fixed = 0.
    covered_count = int(np.count_nonzero(covered))
    if highlights:
        reference, fixed = (np.concatenate(parts) for parts in zip(*highlights))
        n = min(len(fixed), max(1, math.ceil(covered_count * .01)))
        best = np.argpartition(fixed, -n)[-n:]
        brightest_raw = reference[best].sum(dtype=np.float64)
        brightest_fixed = fixed[best].sum(dtype=np.float64)
    largest_difference, chart_reference = max(chart_totals, default=(0., 0.))
    return dict(raw=float(raw_total), corrected=float(corrected_total),
                brightestRaw=float(brightest_raw), brightestCorrected=float(brightest_fixed),
                residualBefore=float(corrected_total / raw_total - 1) if raw_total else 0.,
                gain=1., lowLimitShare=float(low_energy / clean_total) if clean_total else 0.,
                highLimitShare=float(high_energy / clean_total) if clean_total else 0.,
                lowLimitTexelShare=float(low_count / max(covered_count, 1)), lowLimitMax=float(low_max),
                largestChartResidual=float(largest_difference / raw_total) if raw_total else 0.,
                largestResidualChartRaw=float(chart_reference))


def with_copies(charts, copies):
    """Add the charts that show light copied from any of these charts."""
    return set(charts) | {row[0] for row in copies if row[1] in charts}


def detail_ratio(high, low, coverage, charts, *, clamp=True, level=()):
    """Compare against the coarse texels sampled at the same UV, within each chart.

    Charts named in `level` have better coarse light than fine light. There the
    ratio only carries the pattern: it is scaled to leave their total light alone,
    except for what the caller clips.
    """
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
        lit = reference > .005
        multiplier = np.divide(fine, reference, out=np.ones_like(fine), where=lit)
        if level and chart['id'] in level:
            weight = reference * (coverage[rect] & lit)
            total = float((multiplier * weight).sum(dtype=np.float64))
            # Without any fine light there is no pattern to carry.
            multiplier[lit] = multiplier[lit] * float(weight.sum(dtype=np.float64)) / total if total > 0 else 1
        multiplier = np.clip(multiplier, 0, 2 if clamp else None)
        output[rect] = (multiplier * coverage[rect])[..., None]
    return output
