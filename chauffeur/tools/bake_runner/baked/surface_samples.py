"""Pack surface charts and budget a second, independent Cycles sample."""
from dataclasses import dataclass
import math

import numpy as np

from point_light import LUMA

BASE_SAMPLES = 64
MAX_CHART_TEXELS = 1200
TINY_CHART_TEXELS = 36
DISPLAY_FLOOR = .003
MIN_DISPLAY_ERROR = 2 / 255
# Squared, so three times the grain.
GRAIN_LIMIT = 9
STRAY_SHARE = .02
# Of 0 to 1: how far two passes disagree for their light. Noise stays far below.
STRAY_DIFFERENCE = .1


@dataclass(frozen=True)
class ChartCandidate:
    id: int
    texels: int
    bake_texels: int
    error: float
    setup_cost: int


def rect_slice(chart):
    x, y, w, h = chart['rect']
    return np.s_[chart['page'], y:y+h, x:x+w]


def pack_rects(charts, page_size):
    """Pack whole chart rects, in input order on return, without rotating.

    Chart edges lie on texel edges, where rounding can cover one row more. An
    empty texel between the rects keeps that row off the neighbour's light.
    """
    extent = max(max(chart['rect'][2:]) for chart in charts)
    area = sum((chart['rect'][2] + 1) * (chart['rect'][3] + 1) for chart in charts)
    # Power-of-two targets preserve fractional UV precision for binary atlases.
    side = max(64, 1 << (math.ceil(max(extent, math.sqrt(area))) - 1).bit_length())
    side = min(side, page_size) if extent <= page_size else side
    order = sorted(range(len(charts)), key=lambda i: (-charts[i]['rect'][3], -charts[i]['rect'][2], i))
    packed = [None] * len(charts)
    page = x = y = row_height = 0
    for i in order:
        w, h = charts[i]['rect'][2:]
        if x + w > side:
            x, y, row_height = 0, y + row_height + 1, 0
        if y + h > side:
            page, x, y, row_height = page + 1, 0, 0, 0
        packed[i] = dict(id=charts[i]['id'], page=page, rect=(x, y, w, h))
        x += w + 1
        row_height = max(row_height, h)
    return side, packed


def display(rgb):
    # Approximate the viewer's display response to linear light. Darkness
    # below the floor contributes no error, even if the denoiser halos there.
    return np.maximum(np.sqrt(np.maximum(rgb, 0)) - math.sqrt(DISPLAY_FLOOR), 0)


def display_error(a, b):
    return float(np.mean(np.square(display(a) - display(b))))


def chart_batches(candidates):
    """Allocate deterministic sample counts from the measured house profile."""
    groups = (
        (640, 1536, [row for row in candidates if row.texels <= TINY_CHART_TEXELS]),
        (128, 512, [row for row in candidates if row.texels > TINY_CHART_TEXELS]),
    )
    groups = [(minimum, cap, rows) for minimum, cap, rows in groups if rows]
    # 7.1M texels * (1024 - 64) samples / (81 - 13) s, discounted
    # for compact targets. Reserve CPU time and setup for each invocation.
    # A constant, not this scene's own timings, as those would change the
    # sample counts and so the baked bytes from run to run.
    budget = int((6 - .75 - 1.75 * len(groups)) * 90_000_000)
    for index, (minimum, cap, rows) in enumerate(groups):
        allowance = int(.7 * budget) if index + 1 < len(groups) else budget
        # Keep the most visible differences if the group's minimum will not fit.
        chosen = []
        texels = overhead = 0
        for row in sorted(rows, key=lambda row: -row.error):
            if minimum * (texels + row.bake_texels) + overhead + row.setup_cost <= allowance:
                chosen.append(row.id)
                texels += row.bake_texels
                overhead += row.setup_cost
        if chosen:
            samples = min(cap, 64 * ((allowance - overhead) // (64 * texels)))
            yield samples, sorted(chosen)
            budget -= samples * texels + overhead


def bounce_visibility(raw, clean, covered):
    """Estimate spatially widespread grain from the existing 64-sample passes."""
    if min(covered.shape) < 3 or raw.max(initial=0) <= DISPLAY_FLOOR:
        return 0.
    interior = (covered[1:-1, 1:-1] & covered[:-2, 1:-1] & covered[2:, 1:-1]
                & covered[1:-1, :-2] & covered[1:-1, 2:])
    if not interior.any():
        return 0.
    # Direct gradients and straight shadow edges have little variation in one
    # of these directions. Trim the strongest changes near corners and edges.
    residual = display(raw) - display(clean)
    center = 2 * residual[1:-1, 1:-1]
    across = residual[1:-1, :-2] + residual[1:-1, 2:] - center
    down = residual[:-2, 1:-1] + residual[2:, 1:-1] - center
    grain = np.minimum(np.square(across).mean(axis=-1), np.square(down).mean(axis=-1))[interior]
    typical = max(1, int(.9 * len(grain)))
    error = float(np.partition(grain, typical - 1)[:typical].mean()) / 6
    return error if error > MIN_DISPLAY_ERROR**2 else 0.


def bounce_batches(candidates, *, indirect):
    """Fit the most visible large charts in one compact target."""
    minimum, cap, step = 256, 512, 64
    # Eight seconds at the compact raw rate, less 2.75 s for target setup,
    # operator dispatch and readback. Denoised passes cost about half again.
    # Reserve the direct pair when needed, and one albedo sample either way.
    budget = int((8 - 2.75) * 90_000_000)
    fixed = (0 if indirect else 5 * BASE_SAMPLES // 2) + 1

    def cost(row, samples):
        return (5 * samples // 2 + fixed) * row.bake_texels + row.setup_cost

    order = sorted((row for row in candidates if row.error > 0 and cost(row, minimum) <= budget),
                   key=lambda row: (-row.error, row.id))
    if not order:
        return 0, []
    first = order[0]
    samples = min(cap, step * ((budget - first.setup_cost - fixed * first.bake_texels)
                               // (step * 5 * first.bake_texels // 2)))
    chosen = []
    for row in order:
        amount = cost(row, samples)
        if amount <= budget:
            chosen.append(row.id)
            budget -= amount
    return samples, sorted(chosen)


def bounce_rim(clean, raw, covered):
    """Set the denoised bounce level along the chart's two-texel lit rim."""
    raw_level = raw @ LUMA
    lit = covered & (raw_level > 0)
    clean[covered & ~lit] = 0
    if not lit.any():
        return
    h, w = lit.shape
    horizontal = np.pad(lit, ((0, 0), (2, 2)))
    deep = np.logical_and.reduce([horizontal[:, x:x+w] for x in range(5)])
    vertical = np.pad(deep, ((2, 2), (0, 0)))
    rim = lit & ~np.logical_and.reduce([vertical[y:y+h] for y in range(5)])

    # The same Gaussian weight normalises both lit-only blurs and cancels in
    # their ratio. Blur luma directly, since luma is linear in RGB.
    levels = np.stack((raw_level, clean @ LUMA), axis=-1)
    levels[~lit] = 0
    radius = 6  # Four standard deviations at sigma 1.5.
    weights = np.exp(-.5 * (np.arange(-radius, radius + 1) / 1.5)**2).astype(levels.dtype)
    for axis in (0, 1):
        padding = [(0, 0)] * levels.ndim
        padding[axis] = (radius, radius)
        padded = np.pad(levels, padding)
        levels.fill(0)
        for index, weight in enumerate(weights):
            section = [slice(None)] * levels.ndim
            section[axis] = slice(index, index + levels.shape[axis])
            levels += weight * padded[tuple(section)]
    up, down = levels[rim].T
    ratio = np.divide(up, down, out=np.full_like(up, 4), where=down > 0)
    clean[rim] *= np.clip(ratio, .5, 4)[:, None]


def use_pooled(clean, raw, extra, samples):
    """Compare errors against the independent extra pass, in display levels.

    On all but the smallest charts, visible grain is worse than a slightly
    wrong level of the smooth, denoised light, which the energy correction can
    set. Use the samples there only if the denoised light stays far off at the
    best level the correction can give it, as with a smeared shadow edge.
    """
    total = BASE_SAMPLES + samples
    # E[(raw - extra)^2] = var(raw) + var(extra). With independent draws,
    # the variance of the sample-count weighted average is that sum times
    # n_raw * n_extra / (n_raw + n_extra)^2.
    disagreement = display_error(raw, extra)
    pooled_error = disagreement * BASE_SAMPLES * samples / total**2
    denoised_error = display_error(clean, extra) - disagreement * BASE_SAMPLES / total
    grain = np.square(display(raw) - display(extra)).mean(axis=-1) * BASE_SAMPLES * samples / total**2
    if len(clean) > TINY_CHART_TEXELS and (pooled_error > MIN_DISPLAY_ERROR**2
                                           or grain.max() > GRAIN_LIMIT * MIN_DISPLAY_ERROR**2):
        # One stray bright path is no proof against the denoised light. It is
        # in one pass only, unlike a small real light, so judge without the
        # few texels where the two passes differ most for their light, as
        # brighter texels are noisier too. On a black wall any lit texel comes
        # first in that order, so they must also really differ.
        difference = (np.square(display(raw) - display(extra)).sum(axis=-1)
                      / np.maximum(raw + extra, DISPLAY_FLOOR).sum(axis=-1))
        typical = difference < STRAY_DIFFERENCE
        typical[np.argsort(difference, kind='stable')[:-math.ceil(len(clean) * STRAY_SHARE)]] = True
        light = max(float(clean[typical].sum(dtype=np.float64)), 1e-9)
        samples_light = float((BASE_SAMPLES * raw + samples * extra)[typical].sum(dtype=np.float64)) / total
        gain = min(max(samples_light / light, .5), 2)
        disagreement = display_error(raw[typical], extra[typical])
        shape_error = display_error((clean * gain)[typical], extra[typical]) - disagreement * BASE_SAMPLES / total
        grain = disagreement * BASE_SAMPLES * samples / total**2
        return shape_error > GRAIN_LIMIT * max(grain, MIN_DISPLAY_ERROR**2)
    return pooled_error <= denoised_error


def stabilize_pool(values):
    # OptiX can sum paths in a different order on successive runs. Keep
    # eleven significant binary digits in newly pooled light, enough for
    # the 8-bit display encoding, without limiting the exponent range.
    fraction, exponent = np.frexp(values)
    rounded = np.ldexp(np.rint(fraction * 2048) / 2048, exponent)
    return np.minimum(rounded, np.finfo(np.float32).max)
