"""Pack surface charts and budget a second, independent Cycles sample."""
from dataclasses import dataclass
import math

import numpy as np

from pack_layers import box_sum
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
    """Return sample passes and the count of charts that missed their target tier."""
    tiers = (512, 2048, 8192)
    floor = tiers[0]
    # Aim below use_pooled's RMS limit so ordinary peaks also have room under
    # its per-texel grain limit (three times the RMS limit).
    target = (.75 * MIN_DISPLAY_ERROR)**2
    # Keep the setup and dispatch allowances in texel samples. Fixed costs
    # keep the same scene on the same tiers regardless of wall-clock timing.
    budget = int((24 - .75) * 90_000_000)
    per_pass = int(1.75 * 90_000_000)
    groups = {samples: set() for samples in tiers}
    floor_ids = groups[floor]
    order = sorted(candidates, key=lambda row: (-row.error * row.texels, row.id))
    for row in order:
        cost = floor * row.bake_texels + row.setup_cost
        if not floor_ids:
            cost += per_pass
        if cost <= budget:
            floor_ids.add(row.id)
            budget -= cost

    over_budget = len(order) - len(floor_ids)

    def can_show(row):
        # use_pooled takes the samples of the smallest charts at any noise.
        return (row.texels <= TINY_CHART_TEXELS
                or row.error * BASE_SAMPLES / (BASE_SAMPLES + tiers[-1]) <= MIN_DISPLAY_ERROR**2)

    # The others keep their denoised light even at the top tier. More samples
    # only improve its level, so they rise with what is left.
    for row in sorted(order, key=can_show, reverse=True):
        if row.id not in floor_ids:
            continue
        # Independent samples reduce the variance of the pooled mean in
        # proportion to the total sample count, including the base pass.
        desired = next((samples for samples in tiers
                        if row.error * BASE_SAMPLES / (BASE_SAMPLES + samples) <= target), tiers[-1])
        assigned = floor
        for samples in reversed(tiers[1:]):
            if samples > desired:
                continue
            # Moving the chart replaces its floor work and reuses its setup.
            cost = (samples - floor) * row.bake_texels
            if not groups[samples]:
                cost += per_pass
            if len(floor_ids) == 1:
                cost -= per_pass
            if cost <= budget:
                floor_ids.remove(row.id)
                groups[samples].add(row.id)
                budget -= cost
                assigned = samples
                break
        over_budget += assigned != desired
    return [(samples, sorted(ids)) for samples, ids in groups.items() if ids], over_budget


def point_batches(luma, noise):
    """Choose sample passes for noisy points: (samples, positions in the input).

    Every point gets the first tier. Then points rise to the tier their own
    noise needs, noisiest first, while a fixed budget lasts. The same scene
    must get the same samples, so no measured time enters here.
    """
    tiers = (1024, 4096, 16384)
    # In texel samples: 16 seconds at the compact rate, with an allowance for
    # setup and dispatch of each pass.
    budget = 16 * 90_000_000
    per_pass = int(1.5 * 90_000_000)
    # The viewer's display response is about a square root.
    level = np.sqrt(np.maximum(luma, DISPLAY_FLOOR))
    # Three significant digits, as summation order on the GPU changes the last bits.
    digits, scale = np.frexp(noise)
    error = np.square(np.sqrt(level**2 + np.ldexp(np.round(digits, 3), scale)) - level)
    need = 256 * (error / (.75 * MIN_DISPLAY_ERROR)**2 - 1)
    order = np.argsort(-error, kind='stable')
    # If even the first tier does not fit, the noisiest points take it.
    order = order[:(budget - per_pass) // tiers[0]]
    wanted = np.searchsorted(tiers[:-1], need[order])
    budget -= per_pass + tiers[0] * len(order) + per_pass * len(np.unique(wanted[wanted > 0]))
    cost = np.cumsum(np.take(tiers, wanted) - tiers[0])
    wanted[cost > budget] = 0
    return [(samples, np.sort(order[wanted == i])) for i, samples in enumerate(tiers) if (wanted == i).any()]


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
    # Light from few paths leaves single bright texels, which the trim drops,
    # among texels that got nothing although the denoiser puts light there.
    bright = interior & (clean[1:-1, 1:-1] @ LUMA > DISPLAY_FLOOR)
    missed = bright & (raw[1:-1, 1:-1].max(axis=-1) <= 0)
    if np.count_nonzero(missed) > .2 * np.count_nonzero(bright):
        error = max(error, float(np.square(residual[1:-1, 1:-1][interior]).mean()))
    # Rounded, as summation order on the GPU changes the last bits.
    return float(f'{error:.3g}') if error > MIN_DISPLAY_ERROR**2 else 0.


def bounce_batches(candidates, *, indirect):
    """Choose the sample count and charts that remove the most visible noise from one target."""
    minimum, cap, step = 256, 512, 64
    # Eight seconds at the compact raw rate, less 2.75 s for target setup,
    # operator dispatch and readback. Denoised passes cost about half again.
    # Reserve the direct pair when needed, and one albedo sample either way.
    budget = int((8 - 2.75) * 90_000_000)
    fixed = (0 if indirect else 5 * BASE_SAMPLES // 2) + 1
    order = sorted((row for row in candidates if row.error > 0), key=lambda row: (-row.error, row.id))
    best, result = 0, (0, [])
    for samples in range(cap, minimum - 1, -step):
        left, gain, chosen = budget, 0, []
        for row in order:
            cost = (5 * samples // 2 + fixed) * row.bake_texels + row.setup_cost
            if cost <= left:
                chosen.append(row.id)
                left -= cost
                # The variance the extra samples take away, over the chart's area.
                gain += row.error * row.texels * (1 - BASE_SAMPLES / samples)
        if gain > best:
            best, result = gain, (samples, sorted(chosen))
    return result


def unlit_area(lit, covered):
    """Covered texels in areas too empty to be chance.

    `lit` texels got light from the samples. Where only some texels did, nearby
    empty ones may have had no luck: the fewer were lit, the larger an empty
    square must be before it counts as unlit.
    """
    reach, size = 8, box_sum(covered, 1)
    lit = lit.astype(np.float64)
    near = covered & (box_sum(lit, 2) > 0)
    share = lit * box_sum(lit, reach) / np.maximum(box_sum(near, reach), 1)
    count = box_sum(lit, reach)
    # The mean share around the lit texels in reach. With none, nothing is lit here.
    share = np.divide(box_sum(share, reach), count, out=np.ones_like(count), where=count > .5)
    surprise = -np.log1p(-np.clip(share, 0, .99))
    unlit = np.zeros_like(covered)
    for radius in range(1, reach):
        if radius > 1:
            size = box_sum(covered, radius)
        # Fewer than one false area in 100,000 texels.
        empty = (box_sum(lit, radius) < .5) & (size * surprise > 11.5)
        if empty.any():
            unlit |= box_sum(empty, radius) > .5
    return covered & unlit


def rim_level(clean, raw, covered):
    """Set the denoised level along the chart's two-texel lit rim from the samples.

    The denoiser mixes in the black beside a rim. A texel without light in an
    otherwise lit area only had no luck with its samples, so it counts as lit.
    """
    clean_level = clean @ LUMA
    raw_level = raw @ LUMA
    unlit = unlit_area(covered & (raw_level > 0), covered)
    lit = covered & ~unlit
    clean[unlit] = 0
    if not lit.any():
        return
    h, w = lit.shape
    horizontal = np.pad(lit, ((0, 0), (2, 2)))
    deep = np.logical_and.reduce([horizontal[:, x:x+w] for x in range(5)])
    vertical = np.pad(deep, ((2, 2), (0, 0)))
    rim = lit & ~np.logical_and.reduce([vertical[y:y+h] for y in range(5)])

    # The same Gaussian weight normalises both lit-only blurs and cancels in
    # their ratio. Blur luma directly, since luma is linear in RGB. One stray
    # path must not lift its surroundings: the cap is that of correct_color.
    levels = np.stack((np.minimum(raw_level, 8 * clean_level), clean_level), axis=-1)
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
    ratio = np.divide(up, down, out=np.ones_like(up), where=down > 0)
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
